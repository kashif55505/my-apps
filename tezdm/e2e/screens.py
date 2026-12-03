"""Screenshots of the real installer and TezDM windows on Windows, so their look
(sharp text, sizes, layout) can be checked. Part 1 (before TezDM is installed):
python e2e/screens.py setup OUT   Part 2 (TezDM installed and running): python e2e/screens.py app OUT"""
import ctypes, ctypes.wintypes as W, json, os, subprocess, sys, time, urllib.request
from PIL import ImageGrab

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels
u32 = ctypes.windll.user32
mode, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)

def windows():
    found = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)
    def cb(h, _):
        if u32.IsWindowVisible(h):
            n = u32.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(n + 1); u32.GetWindowTextW(h, b, n + 1)
            if b.value: found.append((h, b.value))
        return True
    u32.EnumWindows(cb, 0)
    return found

def find(part, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        for h, t in windows():
            if part.lower() in t.lower():
                return h
        time.sleep(0.3)
    raise SystemExit("window not found: %s (open: %s)" % (part, [t for _, t in windows()]))

def shot(h, name):
    u32.ShowWindow(h, 9); u32.SetForegroundWindow(h); time.sleep(0.8)
    r = W.RECT(); u32.GetWindowRect(h, ctypes.byref(r))
    ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom), all_screens=True).save(os.path.join(OUT, name + ".png"))
    print("saved", name, r.right - r.left, "x", r.bottom - r.top)

def key(vk):
    u32.keybd_event(vk, 0, 0, 0); u32.keybd_event(vk, 0, 2, 0)

if mode == "setup":
    p = subprocess.Popen([os.path.join("dist", "TezDM_Setup.exe")])
    h = find("TezDM")
    time.sleep(1.5); shot(h, "1_setup_welcome")
    key(0x0D)  # Next / Install
    end = time.time() + 60
    while time.time() < end:  # wait for the Finish page
        time.sleep(1)
        if os.path.exists(os.path.join(os.environ["LOCALAPPDATA"], "Programs", "TezDM", "uninstall.exe")):
            break
    time.sleep(3); shot(h, "2_setup_finish")
    key(0x20)  # untick "Run TezDM" (no extension guide during the tests)
    key(0x0D)  # Finish
    p.wait(30)
else:
    API = "http://127.0.0.1:47615"
    def call(path, body=None, ext=False):
        req = urllib.request.Request(API + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-TezDM-Ext" if ext else "X-TezDM": "1", "Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=10))
    call("/show", ext=True)
    shot(find("TezDM - Fast Download Manager"), "3_main_window")
    # a download from a local server, with its Download File Info and complete windows
    import functools, http.server, threading
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory="dist"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    call("/api/add", {"url": "http://127.0.0.1:%d/TezDM_Setup.exe" % srv.server_address[1]})
    pend = None
    for _ in range(50):
        pend = call("/api/state")["pending"]
        if pend: break
        time.sleep(0.2)
    h = find("Download File Info")
    time.sleep(1); shot(h, "4_download_file_info")
    key(0x0D)  # Start Download (the window has focus)
    for _ in range(300):
        done = [t for t in call("/api/state")["tasks"] or [] if t["url"].endswith("/TezDM_Setup.exe") and t["status"] == "completed"]
        if done: break
        time.sleep(0.3)
    time.sleep(2)
    if not any("Download complete" in t for _, t in windows()):
        call("/api/action", {"ids": [done[0]["id"]], "action": "progress"})  # opened from the list
    h = find("Download complete", 60)
    shot(h, "5_download_complete")
