"""
TezDM end-to-end test on a real Windows machine.

Runs against the INSTALLED TezDM (installer /S starts it in the background) through
the same local API the TezDM window and the Chrome extension use, and checks every
main feature for real. Any failure -> exit code 1 -> no release.

  python e2e.py <marker.exe> <work folder>
"""
import hashlib, http.server, json, os, random, re, shutil, socketserver, sys, threading, time, urllib.request

API = "http://127.0.0.1:47615"
MARKER, WORK = sys.argv[1], sys.argv[2]
SERVE, OUT = os.path.join(WORK, "serve"), os.path.join(WORK, "downloads ⚡ تجربہ")  # Unicode folder on purpose
os.makedirs(SERVE, exist_ok=True)
os.makedirs(OUT, exist_ok=True)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
results = []


def call(path, body=None, ext=False, expect=200):
    h = {"X-TezDM-Ext": "1"} if ext else {"X-TezDM": "1"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(API + path, data=data, headers=h)
    try:
        with opener.open(req, timeout=120) as r:
            code, txt = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        code, txt = e.code, e.read().decode()
    if expect is not None and code != expect:
        raise AssertionError(f"{path}: HTTP {code} {txt[:300]}")
    return code, (json.loads(txt) if txt.strip().startswith(("{", "[")) else txt)


def check(name, fn):
    t0 = time.time()
    try:
        detail = fn() or ""
        results.append((True, name, f"{time.time()-t0:.1f}s {detail}"))
        print(f"PASS  {name}  {detail}", flush=True)
    except Exception as e:  # noqa
        results.append((False, name, str(e)))
        print(f"FAIL  {name}: {e}", flush=True)


# ---------- local download server with ranges (and optional speed limit) ----------
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def translate_path(self, path):
        return os.path.join(SERVE, urllib.request.unquote(path.split("?")[0].lstrip("/")))
    def do_GET(self):
        p = self.translate_path(self.path)
        if not os.path.isfile(p):
            return self.send_error(404)
        data = open(p, "rb").read()
        n = len(data)
        a, b = 0, n - 1
        m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        self.send_response(206 if m else 200)
        if m:
            a, b = int(m.group(1)), int(m.group(2) or n - 1)
            self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("ETag", '"%s"' % hashlib.md5(data).hexdigest())
        self.end_headers()
        slow = "slow" in self.path
        try:
            for i in range(a, b + 1, 65536):
                self.wfile.write(data[i:min(i + 65536, b + 1)])
                if slow:
                    time.sleep(0.08)
        except Exception:
            pass


class TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


srv = TS(("127.0.0.1", 8907), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:8907/"


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def put(name, data):
    open(os.path.join(SERVE, name), "wb").write(data)
    return name


def tasks():
    return call("/api/state")[1]["tasks"] or []


def wait_task(url_part, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        for t in tasks():
            if (t["url"].endswith("/" + url_part) or t["url"].endswith(url_part)) and t["status"] in ("completed", "error"):
                if t["status"] == "error":
                    raise AssertionError("download failed: " + t["error"])
                return t
        time.sleep(0.3)
    raise AssertionError("download did not finish in %ds" % timeout)


def add(url, name=None, kind="file"):
    call("/add", {"url": url, "filename": name or "", "kind": kind}, ext=True)


# ---------- tests ----------
def t_running():
    end = time.time() + 60
    while time.time() < end:
        try:
            _, j = call("/ping", ext=True)
            return "TezDM %s, extension files %s" % (j["version"], j["ext_version"])
        except Exception:
            time.sleep(1)
    raise AssertionError("TezDM is not running after install")


def t_settings():
    call("/api/settings", {"settings": {"download_dir": OUT, "connections": 16, "max_parallel": 3,
                                        "confirm_dialog": False, "show_progress": False}, "autostart": True})
    s = call("/api/state")[1]
    assert s["settings"]["download_dir"] == OUT, s["settings"]
    assert s["autostart"] is True, "autostart (Run key) not set"
    return "folder + autostart saved"


def t_pages():
    for p in ("/", "/progress.html", "/confirm.html", "/guide.html", "/app.js", "/style.css"):
        code, _ = call(p, expect=None)
        assert code == 200, f"{p} -> {code}"
    return "all UI pages load"


def downloaded_exe_opens(name):
    def run():
        shutil.copy(MARKER, os.path.join(SERVE, name))
        add(BASE + urllib.request.quote(name), name)
        t = wait_task(urllib.request.quote(name))
        path = os.path.join(OUT, t["name"])
        assert sha(path) == sha(MARKER), "downloaded exe differs from the original"
        call("/api/action", {"ids": [t["id"]], "action": "open"})
        end = time.time() + 20
        while time.time() < end:
            if os.path.exists(path + ".ran"):
                return "Open started the program"
            time.sleep(0.3)
        raise AssertionError("Open did not start the downloaded .exe")
    return run


def t_zip_integrity():
    data = os.urandom(24 * 1024 * 1024 + 123)
    put("archive.zip", data)
    add(BASE + "archive.zip")
    t = wait_task("archive.zip")
    assert hashlib.sha256(data).hexdigest() == sha(os.path.join(OUT, t["name"])), "zip corrupted"
    return "24 MB identical, %s" % t["name"]


def t_pause_resume():
    data = os.urandom(40 * 1024 * 1024)
    put("slow_big.bin", data)
    add(BASE + "slow_big.bin")
    end = time.time() + 60
    tid = None
    while time.time() < end:
        for t in tasks():
            if "slow_big.bin" in t["url"]:
                tid = t["id"]
                if t["progress"] > 15:
                    break
        else:
            time.sleep(0.2)
            continue
        break
    assert tid, "download did not start"
    call("/api/action", {"ids": [tid], "action": "pause"})
    time.sleep(1.5)
    st = [t for t in tasks() if t["id"] == tid][0]
    assert st["status"] == "paused", st["status"]
    p1 = st["progress"]
    call("/api/action", {"ids": [tid], "action": "resume"})
    t = wait_task("slow_big.bin", 240)
    assert hashlib.sha256(data).hexdigest() == sha(os.path.join(OUT, t["name"])), "corrupted after pause/resume"
    return "paused at %.0f%%, resumed, identical" % p1


def t_missing_open():
    put("gone.txt", b"bye")
    add(BASE + "gone.txt")
    t = wait_task("gone.txt")
    os.remove(os.path.join(OUT, t["name"]))
    code, j = call("/api/action", {"ids": [t["id"]], "action": "open"}, expect=None)
    assert code == 400 and "not found" in json.dumps(j), (code, j)
    return "clear message"


def t_folder_actions():
    t = [t for t in tasks() if "archive.zip" in t["url"]][0]
    call("/api/action", {"ids": [t["id"]], "action": "folder"})
    return "Open folder accepted"


def t_folder_browser():
    _, root = call("/api/dirs")
    assert any(d.upper().startswith("C:") for d in root["drives"]), root["drives"]
    _, d = call("/api/dirs?path=" + urllib.request.quote(OUT))
    _, m = call("/api/mkdir", {"Path": OUT, "Name": "New folder ✓"})
    assert os.path.isdir(m["path"]), m
    return "drives %s, mkdir ok" % ",".join(root["drives"])


def t_update_check():
    _, j = call("/api/update/check", {})
    assert j.get("latest"), "no version from the public update file: %s" % j
    return "latest published version %s" % j["latest"]


def t_video():
    # video tools (yt-dlp, ffmpeg, Deno) download on first run
    end = time.time() + 600
    while time.time() < end:
        s = call("/api/state")[1]
        if s["tools"] == "ready":
            break
        time.sleep(3)
    assert s["tools"] == "ready", "video tools not ready: %s" % s.get("toolsDetail")
    put("clip_video.mp4", os.urandom(3 * 1024 * 1024))
    add(BASE + "clip_video.mp4", kind="video")
    t = wait_task("clip_video.mp4", 300)
    assert t["name"] and os.path.exists(os.path.join(OUT, t["name"])), "video file missing: %s" % t["name"]
    code, j = call("/api/action", {"ids": [t["id"]], "action": "open"}, expect=None)
    assert code == 200 or "no program" in json.dumps(j), (code, j)  # servers may have no video player
    return "%s (%s)" % (t["name"], "opened" if code == 200 else "no video player on this machine")


TYPES = {
    "Documents": "pdf docx xlsx pptx doc xls txt csv rtf epub odt json xml",
    "Audio": "mp3 m4a aac wav flac ogg opus wma amr mid",
    "Video": "mp4 mkv webm avi mov wmv flv 3gp mpg",
    "Images": "jpg png gif webp bmp svg tiff heic",
    "Archives": "zip rar 7z tar gz iso",
}


def t_all_types(group):
    def run():
        exts = TYPES[group].split()
        sent = {}
        for e in exts:
            name = f"sample {group.lower()} ✓.{e}"
            data = os.urandom(random.randint(300_000, 3_000_000))
            put(name, data)
            sent[name] = hashlib.sha256(data).hexdigest()
            add(BASE + urllib.request.quote(name), name)
        opened, problems = 0, []
        for name, digest in sent.items():
            t = wait_task(urllib.request.quote(name))
            got = os.path.join(OUT, t["name"])
            if sha(got) != digest:
                problems.append(name + ": file differs")
                continue
            # Open: a program for the type, or Windows' "Open with" list when none is set
            code, j = call("/api/action", {"ids": [t["id"]], "action": "open"}, expect=None)
            if code == 200:
                opened += 1
            else:
                problems.append(f"{name}: Open -> {j}")
        assert not problems, "; ".join(problems)
        return "%d types (%s): identical, all opened" % (len(exts), " ".join(exts))
    return run


def t_system_proxy():
    """Windows' proxy setting (manual, then a setup script) is used like Chrome and IDM do"""
    import socket, select, threading, winreg
    seen = []

    def tunnel(c):
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                d = c.recv(4096)
                if not d:
                    return
                head += d
            line = head.split(b"\r\n")[0].decode()
            method, target = line.split()[:2]
            seen.append(target)
            if method != "CONNECT":
                c.sendall(b"HTTP/1.1 405 x\r\n\r\n"); return
            host, port = target.rsplit(":", 1)
            u = socket.create_connection((host, int(port)), timeout=30)
            c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            socks = [c, u]
            while True:
                r, _, _ = select.select(socks, [], [], 60)
                if not r:
                    break
                for s_ in r:
                    d = s_.recv(65536)
                    if not d:
                        return
                    (u if s_ is c else c).sendall(d)
        except Exception:
            pass
        finally:
            c.close()

    ls = socket.socket(); ls.bind(("127.0.0.1", 0)); ls.listen(50)
    pport = ls.getsockname()[1]
    threading.Thread(target=lambda: [threading.Thread(target=tunnel, args=(ls.accept()[0],), daemon=True).start() for _ in iter(int, 1)], daemon=True).start()
    put("proxy.pac", ('function FindProxyForURL(url, host) { if (shExpMatch(host, "*githubusercontent.com") || host == "github.com") return "PROXY 127.0.0.1:%d"; return "DIRECT"; }' % pport).encode())
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings", 0, winreg.KEY_ALL_ACCESS)
    def setv(name, typ, val):
        if val is None:
            try: winreg.DeleteValue(key, name)
            except OSError: pass
        else:
            winreg.SetValueEx(key, name, 0, typ, val)
    out = []
    try:
        for mode in ("manual", "setup script"):
            seen.clear()
            if mode == "manual":
                setv("ProxyEnable", winreg.REG_DWORD, 1); setv("ProxyServer", winreg.REG_SZ, "127.0.0.1:%d" % pport)
                setv("ProxyOverride", winreg.REG_SZ, "<local>")
            else:
                setv("ProxyEnable", winreg.REG_DWORD, 0); setv("AutoConfigURL", winreg.REG_SZ, BASE + "proxy.pac")
            time.sleep(11)  # TezDM reads the setting again every 10 s
            name = "proxy-%s.json" % mode.replace(" ", "-")
            url = "https://github.com/kashif55505/tezdm/raw/main/version.json?" + name
            add(url, name)
            t = wait_task(name, 90)
            assert any("github" in x for x in seen), "%s proxy not used (proxy saw %s)" % (mode, seen)
            # the normal internet works here, so the download itself goes direct (full speed)
            assert t.get("route") == "direct", "route %r, want direct" % t.get("route")
            body = json.load(open(os.path.join(t["dir"], t["name"]), encoding="utf-8"))
            assert body.get("version"), "bad file through the proxy"
            out.append("%s: %s" % (mode, ", ".join(sorted(set(seen)))))
    finally:
        setv("ProxyEnable", winreg.REG_DWORD, 0); setv("ProxyServer", winreg.REG_SZ, None); setv("AutoConfigURL", winreg.REG_SZ, None)
        winreg.CloseKey(key)
        time.sleep(11)
    return "; ".join(out)


def procs(pattern):
    """Running processes whose name matches: [(pid, command line)]"""
    import subprocess
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -like '%s' } | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }" % pattern)
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return [tuple(l.split("\t", 1)) for l in out.splitlines() if "\t" in l]


def ping_ok():
    try:
        call("/ping", ext=True)
        return True
    except Exception:
        return False


def main_windows():
    """Visible TezDM main windows (Chrome app windows)"""
    import ctypes, ctypes.wintypes as W
    u32, n = ctypes.windll.user32, []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)
    def cb(h, _):
        if u32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(256); u32.GetWindowTextW(h, b, 256)
            if b.value.startswith("TezDM - Fast Download Manager"):
                n.append(b.value)
        return True
    u32.EnumWindows(cb, 0)
    return n


def t_self_update():
    """The real Update button flow: download, verify, install silently, restart. No setup screens."""
    import subprocess
    app = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "TezDM", "TezDM.exe")
    os.makedirs(os.path.join(SERVE, "upd"), exist_ok=True)
    inst = os.path.join(SERVE, "upd", "TezDM_Setup.exe")
    shutil.copy(os.path.join("dist", "TezDM_Setup.exe"), inst)
    json.dump({"version": "99.0.0", "url": BASE + "upd/TezDM_Setup.exe", "sha256": sha(inst),
               "size": os.path.getsize(inst), "notes": "e2e"}, open(os.path.join(SERVE, "upd", "version.json"), "w"))
    # restart TezDM so it reads updates from the local test server
    subprocess.run(["taskkill", "/f", "/im", "TezDM.exe"], capture_output=True)
    time.sleep(1)
    env = dict(os.environ, TEZDM_UPDATE_URL=BASE + "upd/version.json")
    subprocess.Popen([app, "--minimized"], env=env, creationflags=0x00000008 | 0x00000200)
    end = time.time() + 30
    while not ping_ok():
        assert time.time() < end, "TezDM did not start again"
        time.sleep(0.5)
    call("/show", ext=True)  # the TezDM window is open while updating, like for a user
    end = time.time() + 20
    while not main_windows():
        assert time.time() < end, "main window did not open"
        time.sleep(0.5)
    old_pids = {p for p, _ in procs("TezDM.exe")}
    # the installer keeps the files' build times, so remove one installed file: the update must put it back
    icon = os.path.join(os.path.dirname(app), "icon.ico")
    os.remove(icon)
    _, j = call("/api/update/check", {})
    assert j.get("latest") == "99.0.0" and j.get("updateAvailable"), "update not offered: %s" % j
    call("/api/update/start", {})
    seen, listed = set(), False
    end = time.time() + 180
    while time.time() < end:
        try:
            st = call("/api/state")[1]
            seen.add((st.get("updateStatus") or "") + ": " + (st.get("updateDetail") or ""))
            listed = listed or any("TezDM_Setup" in (t.get("name") or "") for t in st["tasks"] or [])
        except Exception:
            pass
        new = [(p, c) for p, c in procs("TezDM.exe") if p not in old_pids]
        if new and ping_ok():
            break
        time.sleep(0.3)
    else:
        raise AssertionError("TezDM did not come back after the update; seen: %s; setup processes: %s"
                             % (sorted(seen), procs("TezDM_Setup*")))
    assert "--updated" in new[0][1], "new TezDM not started by the update: %s" % new[0][1]
    time.sleep(6)
    running = procs("TezDM.exe")
    assert len(running) == 1, "%d copies of TezDM running after the update: %s" % (len(running), running)
    wins = main_windows()
    assert len(wins) == 1, "%d TezDM windows after the update (want the one that was open): %s" % (len(wins), wins)
    assert os.path.exists(icon), "the update did not install the files"
    assert not listed, "the update was listed as a normal download"
    time.sleep(3)
    left = procs("TezDM_Setup*")
    assert not left, "installer still running (waiting for a click?): %s" % left
    assert not os.path.exists(os.path.join(os.environ["LOCALAPPDATA"], "TezDM", "updates")), "downloaded installer not cleaned up"
    assert not any("TezDM_Setup" in (t.get("name") or "") for t in tasks()), "update entry left in the list"
    shown = [x for x in seen if "%" in x]
    return "installed silently and restarted (progress shown: %s)" % (shown[-1] if shown else sorted(seen))


check("TezDM runs after install", t_running)
check("Options are saved (folder, autostart)", t_settings)
check("Window pages load", t_pages)
for g in TYPES:
    check(f"All {g.lower()} types download and open", t_all_types(g))
check("Download .exe and Open starts it", downloaded_exe_opens("setup.exe"))
check("Unicode-named .exe (Urdu/emoji) download and Open", downloaded_exe_opens("My Setup ⚡ تجربہ.exe"))
check("ZIP download is byte-identical", t_zip_integrity)
check("Pause and resume keep the file intact", t_pause_resume)
check("Open on a deleted file gives a clear message", t_missing_open)
check("Open folder", t_folder_actions)
check("Folder browser (drives, new folder)", t_folder_browser)
check("Update check from the public repository", t_update_check)
check("Windows proxy (VPN) is used, and skipped when not needed", t_system_proxy)
check("Video download (yt-dlp) and Open", t_video)
check("Update button: installs silently and restarts by itself", t_self_update)  # last: restarts TezDM

print("\n===== TezDM end-to-end on Windows =====")
for ok, name, d in results:
    print(("PASS " if ok else "FAIL ") + name + "  -  " + d)
failed = [r for r in results if not r[0]]
print("\n%d passed, %d failed" % (len(results) - len(failed), len(failed)))
sys.exit(1 if failed else 0)
