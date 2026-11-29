package main

import (
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// The final video file is named differently from what TezDM remembered
// (merge to mp4, characters replaced, Urdu/emoji in the title): Open must still find it.
func TestResolvePathFindsRenamedVideo(t *testing.T) {
	dir := t.TempDir()
	real := filepath.Join(dir, "Song ｜ Name 🎵 گانا.mp4") // yt-dlp's replacement for "|"
	os.WriteFile(real, []byte("video"), 0o644)
	os.WriteFile(filepath.Join(dir, "Other video.mp4"), []byte("x"), 0o644)
	old := filepath.Join(dir, "Song ｜ Name 🎵 گانا (old).mp4")
	os.WriteFile(old, []byte("old"), 0o644)
	past := time.Now().Add(-2 * time.Hour)
	os.Chtimes(old, past, past) // made before this download started: must be ignored

	task := &Task{Kind: "video", Dir: dir, Filename: "Song _ Name 🎵 گانا.webm", Title: "Song | Name 🎵 گانا",
		LastTry: time.Now().Add(-time.Minute).UnixMilli()}
	if got := task.ResolvePath(); got != real {
		t.Fatalf("ResolvePath = %q, want %q", got, real)
	}
	if task.Filename != filepath.Base(real) {
		t.Fatalf("remembered name not fixed: %q", task.Filename)
	}
	// normal files are never guessed
	f := &Task{Kind: "file", Dir: dir, Filename: "missing.zip"}
	if got := f.ResolvePath(); got != filepath.Join(dir, "missing.zip") {
		t.Fatalf("file task guessed %q", got)
	}
}

// Open on a file that is gone must say so (it used to do nothing at all)
func TestOpenMissingFileReportsError(t *testing.T) {
	dir := t.TempDir()
	s := &Server{m: NewManager(filepath.Join(t.TempDir(), "data"))}
	task := s.m.Add("https://example.com/a.zip", "a.zip", nil, "file", dir, "", false)
	task.mu.Lock()
	task.Status = "completed"
	task.mu.Unlock()
	req := httptest.NewRequest("POST", "/api/action", strings.NewReader(`{"IDs":["`+task.ID+`"],"Action":"open"}`))
	req.Header.Set("X-TezDM", "1")
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	if rec.Code != 400 || !strings.Contains(rec.Body.String(), "not found") {
		t.Fatalf("got HTTP %d %s", rec.Code, rec.Body.String())
	}
}
