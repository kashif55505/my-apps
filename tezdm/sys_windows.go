//go:build windows

package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unsafe"
)

const createNoWindow = 0x08000000

func hideWindow(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: createNoWindow}
}

func dataDir() string {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		return filepath.Join(d, "TezDM")
	}
	h, _ := os.UserHomeDir()
	return filepath.Join(h, "AppData", "Local", "TezDM")
}

func defaultDownloadDir() string {
	h, _ := os.UserHomeDir()
	return filepath.Join(h, "Downloads", "TezDM")
}

func findBrowser() (string, bool) {
	var chromes, edges []string
	for _, env := range []string{"ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"} {
		if b := os.Getenv(env); b != "" {
			chromes = append(chromes, filepath.Join(b, "Google", "Chrome", "Application", "chrome.exe"))
			edges = append(edges, filepath.Join(b, "Microsoft", "Edge", "Application", "msedge.exe"))
		}
	}
	for _, p := range chromes {
		if exists(p) {
			return p, true
		}
	}
	for _, p := range edges {
		if exists(p) {
			return p, false
		}
	}
	return "", false
}

func run(name string, args ...string) error {
	cmd := exec.Command(name, args...)
	hideWindow(cmd)
	return cmd.Start()
}

// Open the app as its own window (no address bar)
func openAppWindow(url string, w, h int) {
	if b, _ := findBrowser(); b != "" {
		exec.Command(b, "--app="+url, "--window-size="+itoa(w)+","+itoa(h)).Start()
		return
	}
	openURL(url)
}

func openInChrome(url string) {
	if b, isChrome := findBrowser(); b != "" && isChrome {
		exec.Command(b, url).Start()
		return
	}
	openURL(url)
}

var (
	shell32            = syscall.NewLazyDLL("shell32.dll")
	ole32              = syscall.NewLazyDLL("ole32.dll")
	procShellExecuteW  = shell32.NewProc("ShellExecuteW")
	procCoInitializeEx = ole32.NewProc("CoInitializeEx")
)

// shellOpen opens a file or link with its default program, like a double-click.
// It uses the Unicode Windows API, so names in any language (Urdu, emoji, ...) work;
// the old "rundll32 url.dll" way silently failed on such names.
func shellOpen(target string) error {
	done := make(chan error, 1)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		procCoInitializeEx.Call(0, 0x2|0x4) // apartment threaded, no OLE1 DDE
		verb, _ := syscall.UTF16PtrFromString("open")
		file, err := syscall.UTF16PtrFromString(target)
		if err != nil {
			done <- err
			return
		}
		var dir *uint16
		if exists(target) {
			dir, _ = syscall.UTF16PtrFromString(filepath.Dir(target))
		}
		r, _, _ := procShellExecuteW.Call(0, uintptr(unsafe.Pointer(verb)), uintptr(unsafe.Pointer(file)),
			0, uintptr(unsafe.Pointer(dir)), 1 /* SW_SHOWNORMAL */)
		switch {
		case r > 32:
			done <- nil
		case r == 31: // SE_ERR_NOASSOC
			done <- errors.New("Windows has no program to open this kind of file")
		case r == 2 || r == 3:
			done <- errors.New("the file was not found")
		default:
			done <- fmt.Errorf("Windows could not open it (code %d)", r)
		}
	}()
	return <-done
}

func openURL(u string) {
	if shellOpen(u) != nil {
		run("rundll32", "url.dll,FileProtocolHandler", u)
	}
}

func openFile(p string) error { return shellOpen(p) }

// Explorer needs the exact text /select,"path" (Go's own quoting breaks it for some names)
func showInFolder(p string) {
	cmd := exec.Command("explorer.exe")
	if exists(p) {
		cmd.SysProcAttr = &syscall.SysProcAttr{CmdLine: `explorer.exe /select,"` + p + `"`}
	} else {
		cmd.SysProcAttr = &syscall.SysProcAttr{CmdLine: `explorer.exe "` + filepath.Dir(p) + `"`}
	}
	cmd.Start()
}

func openFolder(p string) {
	os.MkdirAll(p, 0o755)
	exec.Command("explorer", p).Start()
}

const runKey = `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`

func getAutostart() bool {
	cmd := exec.Command("reg", "query", runKey, "/v", "TezDM")
	hideWindow(cmd)
	return cmd.Run() == nil
}

func setAutostart(on bool) {
	exe, _ := os.Executable()
	var cmd *exec.Cmd
	if on {
		cmd = exec.Command("reg", "add", runKey, "/v", "TezDM", "/t", "REG_SZ", "/d", `"`+exe+`" --minimized`, "/f")
	} else {
		cmd = exec.Command("reg", "delete", runKey, "/v", "TezDM", "/f")
	}
	hideWindow(cmd)
	cmd.Run()
}

func psQuote(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }

func setClipboard(s string) {
	cmd := exec.Command("powershell", "-NoProfile", "-Command", "Set-Clipboard -Value "+psQuote(s))
	hideWindow(cmd)
	cmd.Run()
}

// Drive letters that exist (C:\, D:\, ...)
func drives() []string {
	var out []string
	for c := 'A'; c <= 'Z'; c++ {
		d := string(c) + `:\`
		if _, err := os.Stat(d); err == nil {
			out = append(out, d)
		}
	}
	return out
}

// Kill a process and all its children (yt-dlp.exe runs a child process)
func killTree(cmd *exec.Cmd) error {
	if cmd.Process == nil {
		return nil
	}
	k := exec.Command("taskkill", "/T", "/F", "/PID", itoa(cmd.Process.Pid))
	hideWindow(k)
	if k.Run() != nil {
		return cmd.Process.Kill()
	}
	return nil
}

// Start a program that keeps running after TezDM exits (used for the update installer)
func startDetached(path string, args ...string) error {
	const detached, newGroup, breakaway = 0x00000008, 0x00000200, 0x01000000
	cmd := exec.Command(path, args...)
	cmd.Dir = filepath.Dir(path)
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: detached | newGroup | breakaway}
	if err := cmd.Start(); err != nil {
		cmd = exec.Command(path, args...) // breakaway not allowed: start normally
		cmd.Dir = filepath.Dir(path)
		cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: detached | newGroup}
		if err := cmd.Start(); err != nil {
			return err
		}
	}
	return cmd.Process.Release()
}
