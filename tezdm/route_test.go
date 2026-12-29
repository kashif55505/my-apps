package main

import (
	"bytes"
	"io"
	"math/rand"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// With a proxy (VPN) on in Windows: a site the normal internet can reach downloads
// direct (full speed); a site blocked without the VPN goes through the proxy.
func TestDirectOrProxyRoute(t *testing.T) {
	data := make([]byte, 6<<20)
	rand.New(rand.NewSource(3)).Read(data)
	var blocked atomic.Bool
	site := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if blocked.Load() && r.Header.Get("X-Via") != "proxy" {
			w.Header().Set("Content-Type", "text/html")
			io.WriteString(w, "<html>This website is not accessible in your country</html>")
			return
		}
		http.ServeContent(w, r, "big.zip", time.Now(), bytes.NewReader(data))
	}))
	defer site.Close()
	var viaProxy atomic.Int64
	proxy := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		viaProxy.Add(1)
		out, _ := http.NewRequest(r.Method, r.URL.String(), nil)
		out.Header = r.Header.Clone()
		out.Header.Set("X-Via", "proxy")
		resp, err := http.DefaultTransport.RoundTrip(out)
		if err != nil {
			http.Error(w, err.Error(), 502)
			return
		}
		defer resp.Body.Close()
		for k, v := range resp.Header {
			w.Header()[k] = v
		}
		w.WriteHeader(resp.StatusCode)
		io.Copy(w, resp.Body)
	}))
	defer proxy.Close()

	oldRead, oldEnv := readSystemProxy, envProxy
	defer func() {
		readSystemProxy, envProxy, proxyLoopbackForTests = oldRead, oldEnv, false
		spAt = time.Time{}
	}()
	envProxy = func(*http.Request) (*url.URL, error) { return nil, nil }
	proxyLoopbackForTests = true
	readSystemProxy = func() sysProxy {
		return sysProxy{Enable: true, Server: strings.TrimPrefix(proxy.URL, "http://")}
	}
	spAt = time.Time{}
	httpClient.Transport.(*http.Transport).CloseIdleConnections()

	for _, c := range []struct {
		name    string
		blocked bool
		route   string
	}{{"site works without VPN", false, "direct"}, {"site needs the VPN", true, "proxy"}} {
		blocked.Store(c.blocked)
		viaProxy.Store(0)
		m := NewManager(t.TempDir())
		m.SetSettings(Settings{DownloadDir: t.TempDir(), Connections: 8, MaxParallel: 3})
		task := m.Add(site.URL+"/big.zip", "big.zip", nil, "file", "", "", true)
		waitDone(t, task, 30*time.Second)
		got, _ := os.ReadFile(task.FullPath())
		if !bytes.Equal(got, data) {
			t.Fatalf("%s: file differs (%d bytes)", c.name, len(got))
		}
		if task.View().Route != c.route {
			t.Fatalf("%s: route %q, want %q", c.name, task.View().Route, c.route)
		}
		n := viaProxy.Load()
		if c.route == "direct" && n > 1 { // only the first check went through the proxy
			t.Fatalf("%s: %d requests through the proxy", c.name, n)
		}
		if c.route == "proxy" && n < 2 {
			t.Fatalf("%s: download did not use the proxy (%d)", c.name, n)
		}
		t.Logf("%s: route %s, %d requests through the proxy", c.name, c.route, n)
	}
}
