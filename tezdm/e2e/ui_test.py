"""Clicks every button in every TezDM window (main, Options, Update, Add URL,
Download File Info, progress, Download complete) in a real Chrome and checks
that each one does its job. Linux/CI: python3 e2e/ui_test.py ./tezdm-binary
Opening files/folders is recorded by a fake xdg-open (Windows itself is
covered by e2e.py)."""
import http.server, json, os, socketserver, subprocess, sys, tempfile, threading, time, urllib.request
from playwright.sync_api import sync_playwright

BIN = os.path.abspath(sys.argv[1])
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
work = tempfile.mkdtemp(prefix="tezdm-ui-")
opened_log = os.path.join(work, "opened.log")
fake = os.path.join(work, "bin"); os.makedirs(fake)
with open(os.path.join(fake, "xdg-open"), "w") as f:
    f.write('#!/bin/sh\necho "$1" >> "%s"\n' % opened_log)
os.chmod(os.path.join(fake, "xdg-open"), 0o755)

SLOW = 100 * 1024 * 1024
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        slow = "slow" in self.path
        size = SLOW if slow else 2_000_000
        start = 0
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a); end = int(b) if b else size - 1
            self.send_response(206); self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        else:
            end = size - 1; self.send_response(200)
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Content-Type", "application/octet-stream"); self.end_headers()
        try:
            left = end - start + 1
            while left > 0:
                n = min(65536, left); self.wfile.write(b"\0" * n); left -= n
                if slow: time.sleep(0.3)
        except Exception:
            pass
    def log_message(self, *a): pass
class TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
srv = TS(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
FILES = "http://127.0.0.1:%d/" % srv.server_address[1]

env = dict(os.environ, TEZDM_DATA=os.path.join(work, "data"), HOME=work, PATH=fake + os.pathsep + os.environ["PATH"])
app = subprocess.Popen([BIN, "--minimized"], env=env)
APP = "http://127.0.0.1:47615"

def call(path, body=None):
    req = urllib.request.Request(APP + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-TezDM": "1", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))

for _ in range(50):
    try: call("/api/state"); break
    except Exception: time.sleep(0.2)

def state(): return call("/api/state")
def tasks(): return state()["tasks"] or []
def task(name): return next((t for t in tasks() if t["name"] == name), None)
pump = time.sleep  # replaced by the browser's own wait once it runs, so its events keep coming
def wait(cond, what, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v: return v
        pump(0.2)
    raise AssertionError("timed out: %s (tasks %s, pending %s)" % (what, [(t["name"], t["status"]) for t in tasks()], state()["pending"]))
def opened(): return open(opened_log).read() if os.path.exists(opened_log) else ""

results, problems = [], []
def check(name, fn):
    try:
        fn(); results.append(("PASS", name))
    except Exception as e:
        results.append(("FAIL", name + ": " + str(e)))

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 920, "height": 540})
    dialogs = []
    def watch(pg):
        pg.on("pageerror", lambda e: problems.append("JS error on %s: %s" % (pg.url, e)))
        def on_dialog(d):
            dialogs.append(d.message); d.accept()
        pg.on("dialog", on_dialog)
    ctx.on("page", watch)
    main = ctx.new_page(); main.goto(APP + "/"); main.wait_for_timeout(800)
    pump = lambda sec: main.wait_for_timeout(sec * 1000)
    def win(path, w=None, h=None):
        with ctx.expect_page() as pi:
            main.evaluate("u => window.open(u, '_blank', 'popup')", APP + path)
        pg = pi.value
        if w: pg.set_viewport_size({"width": w, "height": h})
        pg.wait_for_load_state()
        return pg

    def add_url():
        main.click("#bAdd"); main.fill("#aUrl", FILES + "report.pdf"); main.click("#aOk")
        pend = wait(lambda: state()["pending"], "Download File Info")
        conf = win("/confirm.html?id=" + pend[0])
        conf.wait_for_function("document.querySelector('#dir').value !== ''")
        conf.click("#pick"); conf.wait_for_selector("dialog[open]")
        conf.keyboard.press("Escape")
        conf.click("#start")
        wait(lambda: (task("report.pdf") or {}).get("status") == "completed", "report.pdf downloaded")
    check("Add URL + Download File Info: Start Download", add_url)

    def later_cancel():
        for action, want in (("later", "paused"), ("cancel", None)):
            main.click("#bAdd"); main.fill("#aUrl", FILES + action + ".zip"); main.keyboard.press("Enter")
            pend = wait(lambda: state()["pending"], "pending")
            conf = win("/confirm.html?id=" + pend[0]); conf.wait_for_timeout(400)
            conf.click("#" + action); wait(lambda: conf.is_closed(), action + " closes the window", 5)
            time.sleep(0.6)
            t = task(action + ".zip")
            assert (t and t["status"]) == want if want else t is None, "%s -> %s (tasks %s)" % (action, t and t["status"], [(t["name"], t["status"]) for t in tasks()])
    check("Download Later and Cancel", later_cancel)

    def toolbar():
        main.click("#bAdd"); main.click("#aCancel")
        assert not main.is_visible("#dAdd")
        call("/api/add", {"url": FILES + "slow.bin"})
        call("/api/pending", {"id": wait(lambda: state()["pending"], "pending")[0], "action": "start"})
        wait(lambda: task("slow.bin") and task("slow.bin")["running"], "slow download running")
        main.wait_for_timeout(900)
        main.click("tr[data-id='%s']" % task("slow.bin")["id"])
        main.click("[data-act=pause]"); wait(lambda: task("slow.bin")["status"] == "paused", "Stop")
        main.click("[data-act=resume]"); wait(lambda: task("slow.bin")["running"], "Resume")
        main.click("[data-act=pauseall]"); wait(lambda: not task("slow.bin")["running"], "Stop all")
        main.click("[data-act=resumeall]"); wait(lambda: task("slow.bin")["running"], "Start all")
        main.click("tr[data-id='%s']" % task("report.pdf")["id"])
        n = opened().count("report.pdf")
        main.click("[data-act=open]"); wait(lambda: opened().count("report.pdf") > n, "Open file")
        before = opened()
        main.click("[data-act=folder]"); wait(lambda: opened() != before, "Open folder")
        main.click("tr[data-id='%s']" % task("report.pdf")["id"], button="right")
        assert main.is_visible("#menu"), "right-click menu"
        main.click("#menu [data-act=progress]")
        main.click("#mFile"); main.click("#mHelp")
        assert any("TezDM" in d for d in dialogs), "Help"
    check("Toolbar: Add/Stop/Resume/Stop all/Start all/Open/Open folder, menu, Help", toolbar)

    def options():
        main.click("#bSettings"); main.wait_for_selector("#dSet[open]")
        main.fill("#sConn", "8"); main.uncheck("#sDone"); main.click("#sPick")
        main.wait_for_selector(".fp, dialog[open] >> nth=1", timeout=3000); main.keyboard.press("Escape")
        main.click("#sSave"); main.wait_for_timeout(500)
        s = state()["settings"]
        assert s["connections"] == 8 and s["hide_complete"], s
        main.click("#bSettings"); main.check("#sDone"); main.fill("#sConn", "16"); main.click("#sSave"); main.wait_for_timeout(500)
        s = state()["settings"]
        assert s["connections"] == 16 and not s["hide_complete"], s
        main.click("#bSettings"); main.click("#sCancel"); assert not main.is_visible("#dSet")
    check("Options: change, folder button, Save, Cancel", options)

    def update():
        main.click("#bUpdate"); main.wait_for_selector("#dUpd[open]")
        main.click("#uCheck"); main.wait_for_timeout(1500)
        assert main.inner_text("#uMsg").strip() or main.inner_text("#uLatest").strip(), "no update status"
        main.click("#uClose"); assert not main.is_visible("#dUpd")
    check("Update dialog: Check, Close", update)

    def progress_window():
        t = task("slow.bin")
        pw = win("/progress.html?id=" + t["id"], 438, 253); pw.wait_for_timeout(1200)
        assert "Receiving" in pw.inner_text("#status") or "Connecting" in pw.inner_text("#status"), pw.inner_text("#status")
        pw.click("#toggle"); assert pw.is_visible("#segs"), "Show details"
        pw.click("#toggle"); assert not pw.is_visible("#segs"), "Hide details"
        pw.click("#pause"); wait(lambda: not task("slow.bin")["running"], "Pause")
        pw.wait_for_timeout(700); assert pw.inner_text("#pause") == "Resume", pw.inner_text("#pause")
        pw.click("#pause"); wait(lambda: task("slow.bin")["running"], "Resume")
        pw.click("#cancel"); wait(lambda: not task("slow.bin")["running"], "Cancel")
        wait(lambda: pw.is_closed(), "Cancel closes the window", 5)
    check("Progress window: details, Pause, Resume, Cancel", progress_window)

    def complete_window():
        t = task("report.pdf")
        cw = win("/progress.html?id=" + t["id"], 518, 230); cw.wait_for_selector("#complete:not(.hidden)")
        assert cw.input_value("#cpath").endswith("report.pdf") and "PDF" in cw.inner_text("#fext")
        for btn in ("#open", "#openwith", "#folder"):
            n = len(opened()); before = dialogs[:]
            cw.click(btn); wait(lambda: len(opened()) > n, btn)
            assert dialogs == before, "%s showed: %s" % (btn, dialogs[len(before):])
            wait(lambda: cw.is_closed(), btn + " closes the window", 5)
            cw = win("/progress.html?id=" + t["id"], 518, 230); cw.wait_for_selector("#complete:not(.hidden)")
        cw.check("#noshow"); wait(lambda: state()["settings"]["hide_complete"], "Don't show this again")
        cw.uncheck("#noshow"); wait(lambda: not state()["settings"]["hide_complete"], "show again")
        cw.click("#close"); wait(lambda: cw.is_closed(), "Close", 5)
    check("Download complete: Open, Open with, Open folder, Don't show again, Close", complete_window)

    def delete_done():
        main.click("#bDelDone"); wait(lambda: task("report.pdf") is None, "Delete completed")
    check("Delete completed", delete_done)

    def exit_btn():
        main.click("#bExit"); wait(lambda: app.poll() is not None, "Exit", 10)
    check("Exit", exit_btn)
    b.close()

if app.poll() is None: app.kill()
for e in problems: results.append(("FAIL", e))
for r in results: print(*r)
bad = [r for r in results if r[0] == "FAIL"]
print("\n%d passed, %d failed" % (len(results) - len(bad), len(bad)))
sys.exit(1 if bad else 0)
