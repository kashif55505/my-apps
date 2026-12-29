package main

import (
	"net/http"
	"net/url"
	"testing"
)

func TestPickProxy(t *testing.T) {
	for _, c := range []struct{ list, scheme, want string }{
		{"127.0.0.1:8080", "https", "http://127.0.0.1:8080"},
		{"http=10.0.0.1:80;https=10.0.0.2:443", "https", "http://10.0.0.2:443"},
		{"http=10.0.0.1:80;https=10.0.0.2:443", "http", "http://10.0.0.1:80"},
		{"socks=127.0.0.1:1080", "https", "socks5://127.0.0.1:1080"},
		{"http=10.0.0.1:80;socks=127.0.0.1:1080", "https", "socks5://127.0.0.1:1080"},
		{"PROXY 10.1.1.1:3128; DIRECT", "https", "http://10.1.1.1:3128"},
		{"proxy.corp:8080 proxy2:8080", "http", "http://proxy.corp:8080"},
		{"DIRECT", "https", ""},
	} {
		got := ""
		if u := pickProxy(c.list, c.scheme); u != nil {
			got = u.String()
		}
		if got != c.want {
			t.Errorf("pickProxy(%q, %s) = %q, want %q", c.list, c.scheme, got, c.want)
		}
	}
}

func TestSystemProxyUsed(t *testing.T) {
	old, oldEnv := readSystemProxy, envProxy
	defer func() { readSystemProxy, envProxy = old, oldEnv; spAt = spAt.AddDate(-1, 0, 0) }()
	envProxy = func(*http.Request) (*url.URL, error) { return nil, nil }
	readSystemProxy = func() sysProxy {
		return sysProxy{Enable: true, Server: "127.0.0.1:9999", Override: "<local>;*.lan;192.168.*"}
	}
	spAt = spAt.AddDate(-1, 0, 0)
	for u, want := range map[string]string{
		"https://es.punjab-zameen.gov.pk/x": "http://127.0.0.1:9999",
		"http://nas.lan/file.zip":           "",
		"http://printer/x":                  "",
		"http://192.168.0.5/x":              "",
		"http://127.0.0.1:47615/api/state":  "", // TezDM itself, test servers
	} {
		req, _ := http.NewRequest("GET", u, nil)
		pu, _ := proxyFor(req)
		got := ""
		if pu != nil {
			got = pu.String()
		}
		if got != want {
			t.Errorf("%s: proxy %q, want %q", u, got, want)
		}
	}
}
