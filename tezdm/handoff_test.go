package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// Chrome's download waits while TezDM checks the link: TezDM only takes links it can
// really download; the rest stay with Chrome.
func TestChromeHandoff(t *testing.T) {
	pdf := bytes.Repeat([]byte("%PDF-1.4 "), 5000)
	site := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/challan.pdf": // a generated PDF that needs the site's cookie
			if c, _ := r.Cookie("session"); c == nil || c.Value != "ok" {
				w.Header().Set("Content-Type", "text/html")
				fmt.Fprint(w, "<html>Please sign in</html>")
				return
			}
			w.Header().Set("Content-Type", "application/pdf")
			w.Write(pdf)
		case "/gone.zip":
			http.Error(w, "expired", 403)
		}
	}))
	defer site.Close()
	s := &Server{m: NewManager(t.TempDir())}
	h := s.routes()
	add := func(body map[string]any) map[string]any {
		var buf bytes.Buffer
		json.NewEncoder(&buf).Encode(body)
		req := httptest.NewRequest("POST", "/add", &buf)
		req.Header.Set("X-TezDM-Ext", "1")
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, req)
		var out map[string]any
		json.Unmarshal(rec.Body.Bytes(), &out)
		return out
	}
	pending := func() int {
		s.m.mu.Lock()
		defer s.m.mu.Unlock()
		return len(s.m.pending)
	}
	openWindow = func(string, int, int) {}
	for _, c := range []struct {
		name, url, cookies string
		take               bool
	}{
		{"signed in", site.URL + "/challan.pdf", "session=ok", true},
		{"needs sign-in (web page)", site.URL + "/challan.pdf", "", false},
		{"expired link", site.URL + "/gone.zip", "", false},
	} {
		before := pending()
		out := add(map[string]any{"url": c.url, "filename": filepath.Base(c.url), "cookies": c.cookies, "kind": "file", "check": true})
		if out["take"] != c.take {
			t.Errorf("%s: take = %v, want %v (%v)", c.name, out["take"], c.take, out)
		}
		if got := pending() > before; got != c.take {
			t.Errorf("%s: asked the user = %v, want %v", c.name, got, c.take)
		}
	}
	// older extensions (no check) keep working as before
	if out := add(map[string]any{"url": site.URL + "/gone.zip", "kind": "file"}); out["ok"] != true {
		t.Errorf("old extension: %v", out)
	}
}

// Sites that fail when asked for a part of a generated file still download (one connection)
func TestRangeRefusingServer(t *testing.T) {
	data := bytes.Repeat([]byte("challan "), 300000)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Range") != "" {
			http.Error(w, "error", 500)
			return
		}
		w.Header().Set("Content-Type", "application/pdf")
		w.Header().Set("Content-Disposition", `attachment; filename="Challan.pdf"`)
		w.Write(data)
	}))
	defer srv.Close()
	m := NewManager(t.TempDir())
	m.SetSettings(Settings{DownloadDir: t.TempDir(), Connections: 16, MaxParallel: 3})
	task := m.Add(srv.URL+"/GeneratePDF/Challan/2026427F", "", nil, "file", "", "", true)
	waitDone(t, task, 20*time.Second)
	got, _ := os.ReadFile(task.FullPath())
	if !bytes.Equal(got, data) || task.Filename != "Challan.pdf" {
		t.Fatalf("got %d bytes as %q", len(got), task.Filename)
	}
}

// A file the server marks as attachment is downloaded even when it is labelled HTML
func TestAttachmentHTMLIsAFile(t *testing.T) {
	resp := &http.Response{Header: http.Header{"Content-Type": {"text/html"}, "Content-Disposition": {`attachment; filename="report.xls"`}}}
	if looksLikeErrorPage(resp, "report.xls") {
		t.Fatal("attachment treated as an error page")
	}
	resp.Header.Del("Content-Disposition")
	if !looksLikeErrorPage(resp, "report.xls") {
		t.Fatal("web page instead of report.xls not detected")
	}
}
