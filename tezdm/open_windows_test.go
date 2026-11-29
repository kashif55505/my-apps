//go:build windows

package main

import (
	"path/filepath"
	"strings"
	"testing"
)

// The Unicode Windows API must receive names in any language unchanged:
// a missing file with an Urdu/emoji name is reported as "not found"
func TestShellOpenUnicodeName(t *testing.T) {
	p := filepath.Join(t.TempDir(), "گانا 🎵 missing.mp4")
	err := shellOpen(p)
	if err == nil || !strings.Contains(err.Error(), "not found") {
		t.Fatalf("shellOpen(%q) = %v, want not found", p, err)
	}
}
