package main

import (
	"net/url"
	"strings"
	"testing"
)

func TestClientForGoogle(t *testing.T) {
	for u, h2 := range map[string]bool{
		"https://drive.usercontent.google.com/download?id=x": true,
		"https://doc-0s-1c-docs.googleusercontent.com/docs/x": true,
		"https://storage.googleapis.com/b/f.zip":             true,
		"https://github.com/a/b/releases/download/v1/f.zip":  false,
		"https://notgoogle.com/f.zip":                        false,
		"http://drive.google.com/x":                          false,
	} {
		if got := clientFor(u) == httpClientH2; got != h2 {
			t.Errorf("%s: HTTP/2 client = %v, want %v", u, got, h2)
		}
	}
}

func TestDriveVirusPage(t *testing.T) {
	page := `<html><body><p>Google Drive can't scan this file for viruses.</p>
<form id="download-form" action="https://drive.usercontent.google.com/download" method="get">
<input type="submit" id="uc-download-link" class="goog-inline-block jfk-button" value="Download anyway"/>
<input type="hidden" name="id" value="1AbC"><input type="hidden" name="export" value="download">
<input type="hidden" name="confirm" value="t"><input type="hidden" name="uuid" value="u-1&amp;2"></form></body></html>`
	got := driveConfirmURL(page)
	u, err := url.Parse(got)
	if err != nil || u.Host != "drive.usercontent.google.com" {
		t.Fatalf("bad url %q", got)
	}
	q := u.Query()
	if q.Get("id") != "1AbC" || q.Get("confirm") != "t" || q.Get("export") != "download" || q.Get("uuid") != "u-1&2" {
		t.Fatalf("bad query %v", q)
	}
	// A form pointing anywhere else is never followed
	if driveConfirmURL(strings.Replace(page, "drive.usercontent.google.com", "evil.example", 1)) != "" {
		t.Fatal("followed a non-Drive form")
	}
	if driveConfirmURL("<html>Quota exceeded</html>") != "" {
		t.Fatal("limit page has no download form")
	}
}
