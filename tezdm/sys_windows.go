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
	"time"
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
	shell32                      = syscall.NewLazyDLL("shell32.dll")
	ole32                        = syscall.NewLazyDLL("ole32.dll")
	user32                       = syscall.NewLazyDLL("user32.dll")
	kernel32                     = syscall.NewLazyDLL("kernel32.dll")
	procShellExecuteExW          = shell32.NewProc("ShellExecuteExW")
	procCoInitializeEx           = ole32.NewProc("CoInitializeEx")
	procGetForegroundWindow      = user32.NewProc("GetForegroundWindow")
	procGetWindowThreadProcessId = user32.NewProc("GetWindowThreadProcessId")
	procAttachThreadInput        = user32.NewProc("AttachThreadInput")
	procAllowSetForegroundWindow = user32.NewProc("AllowSetForegroundWindow")
	procGetCurrentThreadId       = kernel32.NewProc("GetCurrentThreadId")
)

// SHELLEXECUTEINFOW (64-bit layout)
type shellExecuteInfo struct {
	cbSize       uint32
	fMask        uint32
	hwnd         uintptr
	lpVerb       *uint16
	lpFile       *uint16
	lpParameters *uint16
	lpDirectory  *uint16
	nShow        int32
	hInstApp     uintptr
	lpIDList     uintptr
	lpClass      *uint16
	hkeyClass    uintptr
	dwHotKey     uint32
	hIcon        uintptr
	hProcess     uintptr
}

const (
	seeMaskNoAsync   = 0x00000100 // finish before returning (our thread ends right after)
	seeMaskFlagNoUI  = 0x00000400 // no Windows error boxes: TezDM shows its own message
	swShowNormal     = 1
	errorCancelled   = 1223 // the user said "No" to the administrator (UAC) question
	errorNoAssoc     = 1155
	errorFileMissing = 2
	errorPathMissing = 3
	errorAccess      = 5
)

// borrowForeground lets the program we start come to the front. TezDM runs in the
// background, and Windows keeps windows started by background programs behind the
// others (and an installer's administrator question only blinks in the taskbar),
// so a launched program looked like "nothing happened". Joining the input of the
// window the user just clicked in gives TezDM the right to pass the front on.
func borrowForeground() (release func()) {
	release = func() {}
	fg, _, _ := procGetForegroundWindow.Call()
	if fg == 0 {
		return
	}
	fgThread, _, _ := procGetWindowThreadProcessId.Call(fg, 0)
	me, _, _ := procGetCurrentThreadId.Call()
	if fgThread != 0 && fgThread != me {
		if ok, _, _ := procAttachThreadInput.Call(me, fgThread, 1); ok != 0 {
			release = func() { procAttachThreadInput.Call(me, fgThread, 0) }
		}
	}
	procAllowSetForegroundWindow.Call(^uintptr(0)) // ASFW_ANY
	return
}

// shellOpen opens a file or link with its default program, exactly like a
// double-click: programs (.exe) start, installers ask for administrator rights,
// videos open in the player. Unicode API, so names in any language work.
func isErrno(err error, code uintptr) bool {
	en, ok := err.(syscall.Errno)
	return ok && uintptr(en) == code
}

func shellOpen(target string) error { return shellVerb(target, "open") }

// openWith shows Windows' "How do you want to open this file?" list
func openWith(p string) error {
	res := make(chan error, 1)
	go func() { res <- shellVerb(p, "openas") }()
	select {
	case err := <-res:
		return err
	case <-time.After(4 * time.Second):
		return nil // the list is open, waiting for the user
	}
}

func shellVerb(target, firstVerb string) error {
	done := make(chan error, 1)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		procCoInitializeEx.Call(0, 0x2|0x4) // apartment threaded, no OLE1 DDE
		file, err := syscall.UTF16PtrFromString(target)
		if err != nil {
			done <- err
			return
		}
		run := func(verbName string) (uintptr, error) {
			verb, _ := syscall.UTF16PtrFromString(verbName)
			info := shellExecuteInfo{fMask: seeMaskNoAsync | seeMaskFlagNoUI, lpVerb: verb, lpFile: file, nShow: swShowNormal}
			info.cbSize = uint32(unsafe.Sizeof(info))
			if exists(target) {
				info.lpDirectory, _ = syscall.UTF16PtrFromString(filepath.Dir(target))
			}
			release := borrowForeground()
			ok, _, e := procShellExecuteExW.Call(uintptr(unsafe.Pointer(&info)))
			release()
			return ok, e
		}
		ok, callErr := run(firstVerb)
		if ok == 0 && firstVerb == "open" && isErrno(callErr, errorNoAssoc) {
			// no program is set for this kind of file: show Windows' "How do you want
			// to open this file?" list, exactly what a double-click does
			ok, callErr = run("openas")
		}
		if ok != 0 {
			done <- nil
			return
		}
		code := uintptr(0)
		if en, isErrno := callErr.(syscall.Errno); isErrno {
			code = uintptr(en)
		}
		switch code {
		case errorCancelled:
			done <- errors.New("it was cancelled (the administrator question was answered No)")
		case errorNoAssoc:
			done <- errors.New("Windows has no program to open this kind of file")
		case errorFileMissing, errorPathMissing:
			done <- errors.New("the file was not found")
		case errorAccess:
			done <- errors.New("Windows or the antivirus blocked it (access denied)")
		default:
			done <- fmt.Errorf("Windows could not open it (%v)", callErr)
		}
	}()
	return <-done
}

func openURL(u string) {
	if shellOpen(u) != nil {
		run("rundll32", "url.dll,FileProtocolHandler", u)
	}
}

// errNoProgram: nothing on this PC can open the type, so the file was shown in its folder
var errNoProgram = errors.New("no program")

// openFile opens a file like a double-click. Windows may show a window and wait for the
// user (the "Open with" list, or the administrator question for an installer); only an
// answer that comes back quickly is an error, otherwise Windows is busy asking the user.
func openFile(p string) error {
	res := make(chan error, 1)
	go func() { res <- shellOpen(p) }()
	select {
	case err := <-res:
		if err != nil && strings.Contains(err.Error(), "no program") {
			showInFolder(p) // at least show the file, selected in its folder
			return errNoProgram
		}
		return err
	case <-time.After(4 * time.Second):
		return nil // a window is open and waiting for the user
	}
}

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
