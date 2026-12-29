//go:build windows

package main

import (
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

func init() {
	readSystemProxy = readIEProxy
	pacLookup = winhttpPAC
}

func regString(h syscall.Handle, name string) (string, uint32) {
	var typ, n uint32
	p, _ := syscall.UTF16PtrFromString(name)
	if syscall.RegQueryValueEx(h, p, nil, &typ, nil, &n) != nil || n == 0 {
		return "", 0
	}
	buf := make([]byte, n)
	if syscall.RegQueryValueEx(h, p, nil, &typ, &buf[0], &n) != nil {
		return "", 0
	}
	switch typ {
	case syscall.REG_DWORD:
		if n >= 4 {
			return "", *(*uint32)(unsafe.Pointer(&buf[0]))
		}
	case syscall.REG_SZ, syscall.REG_EXPAND_SZ:
		u := unsafe.Slice((*uint16)(unsafe.Pointer(&buf[0])), n/2)
		return syscall.UTF16ToString(u), 0
	}
	return "", 0
}

// Settings > Network & Internet > Proxy (the same values Chrome, IDM and Python read)
func readIEProxy() sysProxy {
	var h syscall.Handle
	key, _ := syscall.UTF16PtrFromString(`Software\Microsoft\Windows\CurrentVersion\Internet Settings`)
	if syscall.RegOpenKeyEx(syscall.HKEY_CURRENT_USER, key, 0, syscall.KEY_READ, &h) != nil {
		return sysProxy{}
	}
	defer syscall.RegCloseKey(h)
	_, enable := regString(h, "ProxyEnable")
	server, _ := regString(h, "ProxyServer")
	override, _ := regString(h, "ProxyOverride")
	pac, _ := regString(h, "AutoConfigURL")
	return sysProxy{Enable: enable != 0, Server: server, Override: override, PAC: strings.TrimSpace(pac)}
}

var (
	winhttp                = syscall.NewLazyDLL("winhttp.dll")
	pWinHttpOpen           = winhttp.NewProc("WinHttpOpen")
	pWinHttpGetProxyForUrl = winhttp.NewProc("WinHttpGetProxyForUrl")
	pWinHttpCloseHandle    = winhttp.NewProc("WinHttpCloseHandle")
	pGlobalFree            = syscall.NewLazyDLL("kernel32.dll").NewProc("GlobalFree")
	pacMu                  sync.Mutex
	pacCache               = map[string]pacEntry{}
)

type pacEntry struct {
	list string
	at   time.Time
}

type autoProxyOptions struct {
	Flags           uint32
	AutoDetectFlags uint32
	AutoConfigURL   *uint16
	Reserved        uintptr
	Reserved2       uint32
	AutoLogon       int32
}

type proxyInfo struct {
	AccessType uint32
	Proxy      *uint16
	Bypass     *uint16
}

// winhttpPAC: the proxy a setup script (PAC) picks for this address ("" = direct)
func winhttpPAC(pac, target string) string {
	key := pac + "\x00" + target
	if i := strings.Index(target, "://"); i >= 0 { // one answer per site is enough
		rest := target[i+3:]
		if j := strings.IndexAny(rest, "/?#"); j >= 0 {
			rest = rest[:j]
		}
		key = pac + "\x00" + target[:i+3] + rest
	}
	pacMu.Lock()
	if e, ok := pacCache[key]; ok && time.Since(e.at) < time.Minute {
		pacMu.Unlock()
		return e.list
	}
	pacMu.Unlock()
	list := ""
	ua, _ := syscall.UTF16PtrFromString("TezDM")
	s, _, _ := pWinHttpOpen.Call(uintptr(unsafe.Pointer(ua)), 1 /* no proxy */, 0, 0, 0)
	if s != 0 {
		defer pWinHttpCloseHandle.Call(s)
		pu, _ := syscall.UTF16PtrFromString(pac)
		tu, _ := syscall.UTF16PtrFromString(target)
		opt := autoProxyOptions{Flags: 2 /* config URL */, AutoConfigURL: pu, AutoLogon: 1}
		var info proxyInfo
		if ok, _, _ := pWinHttpGetProxyForUrl.Call(s, uintptr(unsafe.Pointer(tu)), uintptr(unsafe.Pointer(&opt)), uintptr(unsafe.Pointer(&info))); ok != 0 {
			if info.AccessType == 3 /* named proxy */ && info.Proxy != nil {
				list = syscall.UTF16ToString(unsafe.Slice(info.Proxy, 4096))
			}
			if info.Proxy != nil {
				pGlobalFree.Call(uintptr(unsafe.Pointer(info.Proxy)))
			}
			if info.Bypass != nil {
				pGlobalFree.Call(uintptr(unsafe.Pointer(info.Bypass)))
			}
		}
	}
	pacMu.Lock()
	pacCache[key] = pacEntry{list, time.Now()}
	pacMu.Unlock()
	return list
}
