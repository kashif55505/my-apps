package main

import (
	"context"
	"net"
	"net/http"
	"net/url"
	"path"
	"strings"
	"sync"
	"time"
)

// Windows' own proxy setting (Settings > Network > Proxy, also set by VPN/proxy apps
// such as Psiphon). Chrome and IDM use it; TezDM does too, so a site that only opens
// through that proxy downloads here as well.
type sysProxy struct {
	Enable   bool   // "Use a proxy server"
	Server   string // "host:port" or "http=h:p;https=h:p;socks=h:p"
	Override string // bypass list: "<local>;*.example.com;192.168.*"
	PAC      string // "Use setup script" address
}

var (
	envProxy        = http.ProxyFromEnvironment             // HTTPS_PROXY etc. still win
	readSystemProxy = func() sysProxy { return sysProxy{} } // replaced on Windows
	pacLookup       = func(pac, target string) string { return "" }
	spMu            sync.Mutex
	spCache         sysProxy
	spAt            time.Time
)

func currentSystemProxy() sysProxy {
	spMu.Lock()
	defer spMu.Unlock()
	if time.Since(spAt) > 10*time.Second { // proxy apps switch it on and off
		spCache, spAt = readSystemProxy(), time.Now()
	}
	return spCache
}

var proxyLoopbackForTests = false

type routeKey struct{}

// withRoute marks requests: "direct" skips Windows' proxy for this download
func withRoute(ctx context.Context, route string) context.Context {
	if route == "" {
		return ctx
	}
	return context.WithValue(ctx, routeKey{}, route)
}

// proxyApplies: Windows' proxy would be used for this address
func proxyApplies(u string) bool {
	req, err := http.NewRequest("GET", u, nil)
	if err != nil {
		return false
	}
	if pu, _ := envProxy(req); pu != nil {
		return false // a proxy set on purpose (HTTPS_PROXY): always used
	}
	pu, _ := systemProxyFor(req)
	return pu != nil
}

func proxyFor(req *http.Request) (*url.URL, error) {
	if u, err := envProxy(req); u != nil || err != nil {
		return u, err
	}
	if r, _ := req.Context().Value(routeKey{}).(string); r == "direct" {
		return nil, nil
	}
	return systemProxyFor(req)
}

func systemProxyFor(req *http.Request) (*url.URL, error) {
	host := req.URL.Hostname()
	if isLoopbackHost(host) && !proxyLoopbackForTests {
		return nil, nil
	}
	sp := currentSystemProxy()
	if sp.PAC != "" {
		if list := pacLookup(sp.PAC, req.URL.String()); list != "" {
			return pickProxy(list, req.URL.Scheme), nil
		}
	}
	if !sp.Enable || strings.TrimSpace(sp.Server) == "" || proxyBypassed(host, sp.Override) {
		return nil, nil
	}
	return pickProxy(sp.Server, req.URL.Scheme), nil
}

func isLoopbackHost(h string) bool {
	if strings.EqualFold(h, "localhost") {
		return true
	}
	ip := net.ParseIP(h)
	return ip != nil && ip.IsLoopback()
}

// pickProxy reads a Windows proxy list for one request:
// "h:p", "http=h:p;https=h2:p2;socks=h3:p3", or a setup script's "h:p; h2:p2" / "DIRECT"
func pickProxy(list, scheme string) *url.URL {
	byScheme := map[string]string{}
	var plain []string
	for _, it := range strings.FieldsFunc(list, func(r rune) bool { return r == ';' || r == ' ' || r == '\t' }) {
		if k, v, ok := strings.Cut(it, "="); ok {
			byScheme[strings.ToLower(k)] = v
		} else if !strings.EqualFold(it, "PROXY") {
			plain = append(plain, it)
		}
	}
	mk := func(v, def string) *url.URL {
		if strings.EqualFold(v, "DIRECT") || v == "" {
			return nil
		}
		if !strings.Contains(v, "://") {
			v = def + "://" + v
		}
		u, err := url.Parse(v)
		if err != nil || u.Host == "" {
			return nil
		}
		return u
	}
	if len(plain) > 0 && len(byScheme) == 0 {
		return mk(plain[0], "http")
	}
	if v, ok := byScheme[strings.ToLower(scheme)]; ok {
		return mk(v, "http")
	}
	if v, ok := byScheme["http"]; ok && scheme == "http" {
		return mk(v, "http")
	}
	if v, ok := byScheme["socks"]; ok {
		return mk(v, "socks5")
	}
	return nil
}

// proxyBypassed: Windows' "Don't use the proxy server for addresses beginning with" list
func proxyBypassed(host, override string) bool {
	host = strings.ToLower(host)
	for _, e := range strings.FieldsFunc(strings.ToLower(override), func(r rune) bool { return r == ';' || r == ' ' }) {
		if e == "<local>" {
			if !strings.Contains(host, ".") {
				return true
			}
			continue
		}
		e = strings.TrimPrefix(strings.TrimPrefix(e, "https://"), "http://")
		if ok, _ := path.Match(e, host); ok || e == host {
			return true
		}
	}
	return false
}
