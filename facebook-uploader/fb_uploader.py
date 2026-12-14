"""
FB Reels & Video & Photo Uploader — SINGLE FILE
================================================
Aapki apni group IDs se Facebook par Reels, Videos aur Photos automatic
post karne ka tool. Har page ke apne hashtags save hote hain, sessions
save rehte hain (2FA baar baar nahi), browser saamne khulta hai.

INSTALL (aik dafa):
    pip install playwright
    python -m playwright install chromium

CHALANA:
    python fb_uploader.py

ISTEMAAL:
    1. Accounts tab: har ID ka naam, email, password, page ka naam -> Save ID
    2. Hashtags tab: page chunein, hashtags likhein -> Save (aik dafa)
    3. Reels / Videos / Photos tab: ID chunein -> files add -> POST karein
    4. 2FA aaye to code browser mein daalein, phir 'Resume' dabayein

ZAROORI:
    - Passwords data/accounts.json mein plain save hote hain. Computer secure rakhein.
    - Facebook automation ko pakar sakta hai; tool har post ke baad 40-90 sec rukta hai.
      Aik din mein bohat zyada post na karein.
    - Agar koi button na mile to log batayega aur browser khula rahega; aakhri step
      (jaise Publish) khud daba kar Resume dabayein. Selectors neeche SELECTORS/methods
      mein hain, zaroorat par wahin theek karein.
"""

import os
import sys
import json
import time
import random
import threading
import queue
import subprocess
import importlib
import shutil

# Windows par background subprocess ki khali cmd window na khule
_NOWIN = {}
if sys.platform.startswith("win"):
    try:
        _NOWIN = {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    except Exception:
        _NOWIN = {}
    # Global: har subprocess (jaise pytesseract) ki window bhi chhup jaye
    try:
        _si = subprocess.STARTUPINFO()
        _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        _orig_popen = subprocess.Popen

        class _QuietPopen(_orig_popen):
            def __init__(self, *a, **kw):
                if "startupinfo" not in kw or kw["startupinfo"] is None:
                    kw["startupinfo"] = _si
                if "creationflags" not in kw:
                    kw["creationflags"] = 0x08000000
                super().__init__(*a, **kw)
        subprocess.Popen = _QuietPopen
    except Exception:
        pass


# ============================================================
# VERSION + AUTO-UPDATE (GitHub se)
# ============================================================
APP_VERSION = "2.040"
# CORE_VERSION: exe ke andar ki cheezein (Python packages, browser). Jab tak yeh same hai, update sirf
# chhoti code file (~0.5 MB) se hota hai. Koi naya package / bara badlaav ho to +1 -> poora exe update.
CORE_VERSION = 1


def _dk_code_boot():
    """Chhota update: AppData\\Facebook Uploader\\code\\fb_uploader.py naya ho (aur core same) to wahi chalao.
    Pichli dafa woh khul na saka ho (starting.flag reh gaya) to usay chhor kar exe wala code."""
    if not getattr(sys, "frozen", False) or os.environ.get("DK_CODE_RUNNING"):
        return
    os.environ["DK_EXE_CORE"] = str(CORE_VERSION); os.environ["DK_EXE_VERSION"] = APP_VERSION
    try:
        import re as _re
        d = os.path.join(os.environ.get("APPDATA") or os.path.dirname(sys.executable), "Facebook Uploader", "code")
        f = os.path.join(d, "fb_uploader.py"); flag = os.path.join(d, "starting.flag")
        if not os.path.isfile(f):
            return
        if os.path.exists(flag):
            try:
                os.replace(f, f + ".bad"); os.remove(flag)
            except Exception:
                pass
            return
        txt = open(f, encoding="utf-8").read()
        mv = _re.search(r'^APP_VERSION = "([^"]+)"', txt, _re.M)
        mc = _re.search(r'^CORE_VERSION = (\d+)', txt, _re.M)
        vt = lambda v: tuple(int(x) for x in v.split("."))
        if not mv or not mc or int(mc.group(1)) != CORE_VERSION or vt(mv.group(1)) <= vt(APP_VERSION):
            return
        open(flag, "w").write(mv.group(1))
        os.environ["DK_CODE_RUNNING"] = "1"
        import runpy
        runpy.run_path(f, run_name="__main__")
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        return


_dk_code_boot()
# Apni GitHub repo (update isi se aayega)
GITHUB_OWNER = "kashif55505"
GITHUB_REPO = "my-apps"
_SUBDIR = "facebook-uploader"
VERSION_URL = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/main/{_SUBDIR}/version.txt"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
RAW_PY_URL = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/main/{_SUBDIR}/fb_uploader.py"


def _ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("v").split("."))
    except Exception:
        return (0,)


def _latest_release_version():
    """Releases me se Facebook Uploader ka newest tag (fbu-v...) ka version."""
    import urllib.request
    listing = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
    try:
        req = urllib.request.Request(listing, headers={"User-Agent": "fbuploader"})
        rels = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
        # GitHub ki tarteeb par bharosa nahi — sab fbu tags mein se sab se bara version
        vers = [rel.get("tag_name", "")[len("fbu-v"):] for rel in rels
                if rel.get("tag_name", "").startswith("fbu-v") and not rel.get("draft")]
        if vers:
            return max(vers, key=_ver_tuple)
    except Exception:
        pass               # GitHub API ki had (60/ghanta, VPN par jaldi) — version.txt se
    return ""


def check_update():
    """GitHub se latest version check karo. Return (has_update, latest, notes)."""
    try:
        latest = _latest_release_version()
        if not latest:
            # fallback: version.txt
            import urllib.request
            req = urllib.request.Request(VERSION_URL + f"?t={int(time.time())}", headers={"User-Agent": "fbuploader"})
            latest = urllib.request.urlopen(req, timeout=15).read().decode().strip().split()[0]
        has = _ver_tuple(latest) > _ver_tuple(APP_VERSION)
        return has, latest, ""
    except Exception as e:
        return False, "", str(e)


def _download_resume(url, dest, log=print, tries=8):
    """Bari file download — internet toote to wahin se resume (Range)."""
    import urllib.request
    total = None
    for attempt in range(1, tries + 1):
        have = os.path.getsize(dest) if os.path.exists(dest) else 0
        headers = {"User-Agent": "dkfbu"}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                if have and r.status != 206:      # server ne resume nahi kiya
                    have = 0
                    mode = "wb"
                else:
                    mode = "ab" if have else "wb"
                cl = r.headers.get("Content-Length")
                if cl:
                    total = have + int(cl)
                t_start = time.time(); last_pct = -1; got0 = have
                with open(dest, mode) as f:
                    while True:
                        ch = r.read(1024 * 256)
                        if not ch:
                            break
                        f.write(ch)
                        if total:
                            cur_sz = f.tell()
                            pct = int(cur_sz * 100 / total) // 10 * 10
                            if pct != last_pct and pct > 0:
                                last_pct = pct
                                spd = (cur_sz - got0) / max(1.0, time.time() - t_start) / 1048576
                                left = (total - cur_sz) / max(1.0, spd * 1048576)
                                log(f"Update: {pct}% ({cur_sz // 1048576}/{total // 1048576} MB, {spd:.1f} MB/s, ~{int(left // 60)}m{int(left % 60)}s left)")
            if total is None or os.path.getsize(dest) >= total:
                return dest
        except Exception as e:
            log(f"Update: download toota ({e.__class__.__name__}) — dobara koshish {attempt}/{tries}...")
            time.sleep(3)
    raise RuntimeError("download incomplete after retries")


_UPDATE_LOCK = threading.Lock()


_UPDATE_STAGED = {"done": False}


def do_update(log=print):
    """Ek waqt mein sirf ek update (manual + auto dono ek saath chalen to exe kharab hoti thi)."""
    if _UPDATE_STAGED["done"]:
        # nayi version pehle hi tayyar rakhi hai (sirf restart baaqi) — dobara download KABHI nahi
        log(T("Update already downloaded — just restart the app.", "Update pehle hi download ho chuka — bas app restart karein."))
        return "restart_exe" if getattr(sys, "frozen", False) else False
    if not _UPDATE_LOCK.acquire(blocking=False):
        log("Update: pehle se update chal raha hai — intezaar karein.")
        return False
    try:
        return _do_update(log)
    finally:
        _UPDATE_LOCK.release()


def _do_update(log=print):
    """Nayi version download kar ke apply karo.
    - Source (.py) mode: naya fb_uploader.py replace, restart bolo.
    - Frozen (.exe) mode: latest release se .exe download, helper se swap + restart."""
    import urllib.request
    try:
        if getattr(sys, "frozen", False):
            # .exe mode -> releases me se Facebook Uploader ka .exe dhoondo
            listing = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
            try:
                req = urllib.request.Request(listing, headers={"User-Agent": "fbuploader"})
                rels = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
            except Exception:
                rels = []
            if not rels:
                # API band (had poori) -> version.txt + seedha download link
                try:
                    req = urllib.request.Request(VERSION_URL + f"?t={int(time.time())}", headers={"User-Agent": "fbuploader"})
                    v_ = urllib.request.urlopen(req, timeout=15).read().decode().strip().split()[0]
                    u_ = (f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/fbu-v{v_}/"
                          f"Facebook_Uploader-v{v_}.exe")
                    sz = 0
                    try:
                        hr = urllib.request.Request(u_, method="HEAD", headers={"User-Agent": "fbuploader"})
                        sz = int(urllib.request.urlopen(hr, timeout=30).headers.get("Content-Length") or 0)
                    except Exception:
                        pass
                    rels = [{"assets": [{"name": f"Facebook_Uploader-v{v_}.exe", "browser_download_url": u_, "size": sz}]}]
                except Exception:
                    rels = []
            # --- chhota update (sirf code, ~0.5 MB) agar exe ka core wahi hai ---
            try:
                import re as _re
                exe_core = int(os.environ.get("DK_EXE_CORE") or CORE_VERSION)
                fbu = [r for r in rels if str(r.get("tag_name", "")).startswith("fbu-v")]
                if fbu:
                    top = max(fbu, key=lambda r: _ver_tuple(r["tag_name"][5:]))
                    rels = [top] + [r for r in rels if r is not top]
                    topv = top["tag_name"][5:]
                    cd = os.path.join(DATA_DIR, "code")
                    bad = os.path.join(cd, "fb_uploader.py.bad")
                    bad_v = ""
                    if os.path.exists(bad):
                        m_ = _re.search(r'^APP_VERSION = "([^"]+)"', open(bad, encoding="utf-8", errors="ignore").read(), _re.M)
                        bad_v = m_.group(1) if m_ else ""
                    for a in top.get("assets", []):
                        m = _re.fullmatch(r"fb_uploader-core(\d+)-v[\d.]+\.py", a.get("name", ""))
                        if m and int(m.group(1)) == exe_core and bad_v != topv:
                            log(T("Update: small update (code only)...", "Update: chhota update (sirf code)..."))
                            os.makedirs(cd, exist_ok=True)
                            part = os.path.join(cd, "fb_uploader.py.download")
                            if os.path.exists(part):
                                os.remove(part)
                            _download_resume(a["browser_download_url"], part, log)
                            src = open(part, encoding="utf-8").read()
                            compile(src, "fb_uploader.py", "exec")          # kharab file kabhi nahi lagegi
                            if f'APP_VERSION = "{topv}"' not in src:
                                raise RuntimeError("version mismatch")
                            os.replace(part, os.path.join(cd, "fb_uploader.py"))
                            for x in (os.path.join(cd, "starting.flag"), bad):
                                try:
                                    os.remove(x)
                                except Exception:
                                    pass
                            _UPDATE_STAGED["done"] = True
                            cur = sys.executable
                            bat = os.path.join(cd, "_restart.bat")
                            with open(bat, "w", encoding="utf-8") as f:
                                # purani app poori band hone tak ruko (max ~3 min), phir nayi kholo
                                f.write("@echo off\r\nset n=0\r\n:w\r\ntimeout /t 2 /nobreak >nul\r\n")
                                f.write(f'tasklist /FI "PID eq {os.getpid()}" | find "{os.getpid()}" >nul\r\n')
                                f.write("if not errorlevel 1 (set /a n+=1 & if %n% LSS 90 goto w)\r\n")
                                f.write("timeout /t 2 /nobreak >nul\r\n")
                                f.write(f'start "" "{cur}"\r\ndel "%~f0"\r\n')
                            env = {k: v for k, v in os.environ.items()
                                   if not k.upper().startswith(("_MEI", "_PYI", "PYINSTALLER", "DK_"))}
                            env.pop("TCL_LIBRARY", None); env.pop("TK_LIBRARY", None)
                            subprocess.Popen(["cmd", "/c", bat], env=env, **_NOWIN)
                            log(T(f"Update {topv} ready (small) — the app will restart.", f"Update {topv} tayyar (chhota) — app dobara khulega."))
                            return "restart_exe"
            except Exception as e:
                log(f"Update: chhota update nahi chala ({e}) — poora update...")
            url = None
            want_size = 0
            for rel in rels:   # newest first
                for a in rel.get("assets", []):
                    nm = a.get("name", "").lower()
                    if nm.endswith(".exe") and "setup" not in nm and \
                       ("facebook" in nm or "fb_uploader" in nm or "fbu" in nm):
                        url = a["browser_download_url"]; want_size = int(a.get("size") or 0); break
                if url:
                    break
            if not url:
                log("Update: release me Facebook Uploader .exe nahi mila.")
                return False
            cur = sys.executable
            new = cur + ".new"
            part = cur + ".download"          # download pehle yahan; poori + check ke baad hi .new
            log("Update: naya version download ho raha hai...")
            try:
                if os.path.exists(part):
                    os.remove(part)
            except Exception:
                pass
            _download_resume(url, part, log)
            # poori aur sahi file? (size + exe header) — warna install mat karo
            got = os.path.getsize(part) if os.path.exists(part) else 0
            with open(part, "rb") as _f:
                head = _f.read(2)
            if head != b"MZ" or (want_size and got != want_size):
                log(f"Update: download kharab ({got}/{want_size} bytes) — install nahi kiya, baad mein dobara.")
                try:
                    os.remove(part)
                except Exception:
                    pass
                return False
            try:
                if os.path.exists(new):
                    os.remove(new)
            except Exception:
                pass
            os.replace(part, new)             # ek jhatke mein — adhoori .new kabhi nahi
            _UPDATE_STAGED["done"] = True
            # helper bat: app band hone ka intezaar, swap, relaunch
            bat = os.path.join(os.path.dirname(cur), "_update.bat")
            with open(bat, "w", encoding="utf-8") as f:
                f.write("@echo off\r\nset n=0\r\n:loop\r\n")
                f.write("timeout /t 2 /nobreak >nul\r\n")
                # purani exe band hone tak baar baar koshish (onefile exe der se band hoti hai)
                f.write(f'move /Y "{new}" "{cur}" >nul 2>&1\r\n')
                f.write(f'if not exist "{new}" goto done\r\n')
                f.write("set /a n+=1\r\nif %n% LSS 300 goto loop\r\n:done\r\n")
                f.write(f'start "" "{cur}"\r\n')
                f.write('del "%~f0"\r\n')
            # PyInstaller ke andar wale env vars hata do, warna nayi exe purane
            # (delete ho chuke) temp folder ko dhoondti hai -> "python311.dll" error
            env = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(("_MEI", "_PYI", "PYINSTALLER"))}
            env.pop("TCL_LIBRARY", None); env.pop("TK_LIBRARY", None)
            subprocess.Popen(["cmd", "/c", bat], env=env, **_NOWIN)
            log("Update tayyar — app band ho kar nayi version se khulega.")
            return "restart_exe"
        else:
            # source mode -> naya fb_uploader.py
            here = os.path.abspath(__file__)
            req = urllib.request.Request(RAW_PY_URL, headers={"User-Agent": "fbuploader"})
            code = urllib.request.urlopen(req, timeout=20).read()
            if b"APP_VERSION" not in code:
                log("Update: file theek nahi mili.")
                return False
            with open(here + ".new", "wb") as f:
                f.write(code)
            os.replace(here + ".new", here)
            log("Update ho gaya — app dobara chalayein (restart).")
            return "restart_py"
    except Exception as e:
        log(f"Update error: {e}")
        return False


def _run(cmd, **kw):
    kw.update(_NOWIN)
    return subprocess.check_call(cmd, **kw)
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
# Har table ki heading usi column ki cheez ke bilkul upar (baayen se) — sab tables mein
_orig_tv_heading = ttk.Treeview.heading


def _tv_heading(self, column, option=None, **kw):
    if option is None and "text" in kw and "anchor" not in kw and column != "#0":
        kw["anchor"] = "w"
    return _orig_tv_heading(self, column, option, **kw)


ttk.Treeview.heading = _tv_heading

# --- .exe ke andar bundled Chromium ka raasta set karein (playwright import se PEHLE) ---
# PyInstaller --onefile chalne par files sys._MEIPASS mein khulti hain.
if getattr(sys, "frozen", False):
    _bundled_browsers = os.path.join(getattr(sys, "_MEIPASS", ""), "ms-playwright")
    if os.path.isdir(_bundled_browsers):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = _bundled_browsers

# Playwright optional import — taake GUI bina install ke bhi khul jaye aur
# post dabane par saaf message mile.
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    PLAYWRIGHT_OK = True
except Exception:
    PLAYWRIGHT_OK = False

# ============================================================
# STORAGE
# ============================================================
# Data writable jagah par: .exe mode mein AppData (Program Files me install ho to bhi chale),
# warna script ke paas "data" folder.
if getattr(sys, "frozen", False):
    _appdata = os.environ.get("APPDATA") or os.path.dirname(os.path.abspath(sys.executable))
    DATA_DIR = os.path.join(_appdata, "Facebook Uploader")
    BASE_DIR = DATA_DIR
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = os.path.join(BASE_DIR, "data")
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
HASHTAGS_FILE = os.path.join(DATA_DIR, "hashtags.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
PAGE_SETTINGS_FILE = os.path.join(DATA_DIR, "page_settings.json")
UPLOADED_FILE = os.path.join(DATA_DIR, "uploaded.json")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")


def _ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(SESSIONS_DIR, exist_ok=True)


def _load(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


_SAVE_LOCK = threading.Lock()


def _save(path, data):
    """File save — Windows file pakde ('Access is denied') to thora ruk kar dobara (8 dafa)."""
    _ensure_dirs()
    with _SAVE_LOCK:
        tmp = path + f".{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        for k in range(8):
            try:
                os.replace(tmp, path); return
            except PermissionError:
                time.sleep(0.25 * (k + 1))
        try:
            with open(path, "w", encoding="utf-8") as f:      # aakhri koshish: seedha likho
                json.dump(data, f, indent=2, ensure_ascii=False)
        finally:
            try:
                os.remove(tmp)
            except Exception:
                pass


def _pro_key(a):
    import re as _re
    m = _re.fullmatch(r"[Pp]0*(\d+)", str((a or {}).get("profile", "") or "").strip()) if isinstance(a, dict) else None
    return (0, int(m.group(1))) if m else (1, 0)


def load_accounts():
    accs = _load(ACCOUNTS_FILE, [])
    try:
        accs = sorted(accs, key=_pro_key)          # hamesha PRO tarteeb (01, 02, 03 …)
    except Exception:
        pass
    for a in accs:
        # naam abhi Facebook se nahi aaya: logs mein pehchan ke liye email dikhao (save nahi hota)
        if isinstance(a, dict) and not a.get("empty") and not (a.get("name") or "").strip():
            a["name"] = a.get("email") or a.get("uid") or a.get("id", "")
            a["_noname"] = True
    return accs


def save_accounts(accounts):
    # ek PRO = ek hi ID: agar kisi PRO par asli ID hai to usi PRO ki khaali (Empty) line hata do
    used = {(a.get("profile") or "").strip() for a in accounts
            if isinstance(a, dict) and not a.get("empty") and (a.get("profile") or "").strip()}
    seen_empty = set()
    clean = []
    for a in accounts:
        if isinstance(a, dict) and a.get("empty"):
            pr = (a.get("profile") or "").strip()
            if pr in used or pr in seen_empty:
                continue
            seen_empty.add(pr)
        clean.append(a)
    accounts = clean
    # hamesha PRO number ki tarteeb: 01, 02, 03 … (bina PRO wali IDs aakhir mein, apni tarteeb mein)
    import re as _re

    def _pk(a):
        m = _re.fullmatch(r"[Pp]0*(\d+)", str((a or {}).get("profile", "") or "").strip()) if isinstance(a, dict) else None
        return (0, int(m.group(1))) if m else (1, 0)
    accounts = sorted(accounts, key=_pk)
    out = []
    for a in accounts:
        if isinstance(a, dict) and a.get("_noname"):
            a = dict(a); a.pop("_noname", None)
            if a.get("name") in (a.get("email"), a.get("uid"), a.get("id")):
                a["name"] = ""
        out.append(a)
    _save(ACCOUNTS_FILE, out)


def add_account(name, email, password, page_name, proxy="", ix_profile="", folder="", twofa="", ld_index=""):
    accounts = load_accounts()
    acc_id = email.strip().lower()
    old = next((a for a in accounts if a.get("id") == acc_id), {})
    pos = next((i for i, a in enumerate(accounts) if a.get("id") == acc_id), None)   # apni jagah par rahe
    accounts = [a for a in accounts if a.get("id") != acc_id]
    if not old and acc_id:
        # pehle se bani khaali browser row ho to nayi ID usi mein (usi jagah, usi profile ke sath)
        k = next((i for i, a in enumerate(accounts) if a.get("empty")), None)
        if k is not None:
            blank = accounts.pop(k)
            pos = k
            old = {"profile": blank.get("profile", "")}
    ix_profile = ix_profile or old.get("ix_profile", "")
    rec = {
        "id": acc_id,
        "name": name.strip() or old.get("name", ""),     # import par apna naam na banao (Danish)
        "email": email.strip(),
        "password": password,
        "page_name": page_name.strip(),
        "proxy": (proxy or "").strip(),
        "ix_profile": (ix_profile or "").strip(),
        "folder": (folder or "").strip(),
        "twofa": (twofa or "").strip(),
        "ld_index": str(ld_index or "").strip(),
    }
    for _k, _v in old.items():           # baqi saari maloomat (UID, group, status, pages...) mehfooz
        if _k not in rec:
            rec[_k] = _v
    if old.get("ix_key"):
        rec["ix_key"] = old["ix_key"]    # ixBrowser free-mode link mehfooz
    if pos is None:
        accounts.append(rec)
    else:
        accounts.insert(pos, rec)        # tarteeb na badle (tick/edit se ID neeche na jaye)
    save_accounts(accounts)
    return acc_id


_ACC_LOCK = threading.RLock()


def update_account(acc_id, **fields):
    """Account ke kuch fields update karo (baqi waise hi). Lock: kai browsers ek saath likhein to
    kisi ka likha gum na ho (pehle IP location isi wajah se kabhi kabhi nahi badalta tha)."""
    with _ACC_LOCK:
        accounts = load_accounts()
        for a in accounts:
            if a.get("id") == acc_id:
                a.update(fields)
        save_accounts(accounts)


def get_account(acc_id):
    for a in load_accounts():
        if a.get("id") == acc_id:
            return a
    return None


def set_account_pages(acc_id, pages):
    """Detect kiye hue pages save karo — pehle se enabled pages ka tick yaad rakho."""
    acc = get_account(acc_id) or {}
    old = {p.get("url") or p.get("name"): p.get("enabled", False) for p in acc.get("pages", [])}
    out = []
    for p in pages:
        key = p.get("url") or p.get("name")
        out.append({"name": p.get("name", ""), "url": p.get("url", ""),
                    "enabled": old.get(key, False)})
    update_account(acc_id, pages=out)
    return out


def set_page_enabled(acc_id, key, enabled):
    acc = get_account(acc_id)
    if not acc:
        return
    pages = acc.get("pages", [])
    for p in pages:
        if (p.get("url") or p.get("name")) == key:
            p["enabled"] = bool(enabled)
    update_account(acc_id, pages=pages)


# ============================================================
# VPN TUNNELS — Surfshark (ya koi bhi) WireGuard .conf se har browser ka ALAG IP
# Har tunnel ek chhota "wireproxy" process: WireGuard -> local SOCKS5 (127.0.0.1:port)
# ============================================================
TUNNEL_DIR = os.path.join(DATA_DIR, "tunnels")
_WG_PROCS = {}          # name -> Popen
_WG_LOCK = threading.Lock()


def wg_list():
    return load_settings().get("wg_tunnels", [])


def wg_save(lst):
    save_settings({"wg_tunnels": lst})


def wg_import_files(paths):
    """WireGuard .conf files add karo. Return kitne add hue."""
    lst = wg_list()
    have = {t["name"] for t in lst}
    used_ports = {t["port"] for t in lst}
    port = 41000
    n = 0
    for p in paths:
        try:
            txt = open(p, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        if "[Interface]" not in txt or "[Peer]" not in txt:
            continue
        name = os.path.basename(p)
        for _ext in (".txt", ".conf"):                 # WhatsApp "us-mia.conf.txt" -> "us-mia"
            if name.lower().endswith(_ext):
                name = name[:-len(_ext)]
        name = name[:40]
        base, k = name, 2
        while name in have:
            name = f"{base}-{k}"; k += 1
        while port in used_ports:
            port += 1
        ep = ""
        for line in txt.splitlines():
            if line.strip().lower().startswith("endpoint"):
                ep = line.split("=", 1)[1].strip()
        lst.append({"name": name, "conf": txt, "port": port, "endpoint": ep})
        have.add(name); used_ports.add(port); n += 1
    wg_save(lst)
    return n


def _wireproxy_exe(log=print):
    """wireproxy.exe dhoondo; na ho to GitHub se 1 dafa download."""
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(os.path.join(getattr(sys, "_MEIPASS", ""), "wireproxy.exe"))
        cands.append(os.path.join(os.path.dirname(sys.executable), "wireproxy.exe"))
    bindir = os.path.join(DATA_DIR, "bin")
    cands.append(os.path.join(bindir, "wireproxy.exe" if os.name == "nt" else "wireproxy"))
    for c in cands:
        if os.path.isfile(c):
            if getattr(sys, "frozen", False) and c.startswith(getattr(sys, "_MEIPASS", "\0")):
                # exe ke temp folder se mat chalao (band hote waqt 'Failed to remove temporary directory')
                try:
                    os.makedirs(bindir, exist_ok=True)
                    dst = os.path.join(bindir, "wireproxy.exe")
                    if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(c):
                        shutil.copy2(c, dst)
                    return dst
                except Exception:
                    pass
            return c
    import urllib.request, tarfile, io
    log(T("Downloading tunnel engine (wireproxy, one time)...", "Tunnel engine (wireproxy) download ho raha hai (sirf 1 dafa)..."))
    want = "windows_amd64" if os.name == "nt" else "linux_amd64"
    url = None
    for repo in ("whyvl/wireproxy", "pufferffish/wireproxy"):
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                         headers={"User-Agent": "dkfbu"})
            rel = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
            for a in rel.get("assets", []):
                if want in a["name"] and a["name"].endswith((".tar.gz", ".zip")):
                    url = a["browser_download_url"]; break
            if url:
                break
        except Exception:
            continue
    if not url:
        raise RuntimeError("wireproxy download link not found")
    data = urllib.request.urlopen(url, timeout=120).read()
    os.makedirs(bindir, exist_ok=True)
    target = cands[-1]
    if url.endswith(".zip"):
        import zipfile
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for m in z.namelist():
                if os.path.basename(m).startswith("wireproxy"):
                    open(target, "wb").write(z.read(m)); break
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            for m in tf.getmembers():
                if os.path.basename(m.name).startswith("wireproxy") and m.isfile():
                    open(target, "wb").write(tf.extractfile(m).read()); break
    if os.name != "nt":
        os.chmod(target, 0o755)
    log(T("Tunnel engine ready.", "Tunnel engine tayyar."))
    return target


def _port_open(port, timeout=1.0):
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def wg_ensure(name, log=print):
    """Tunnel chalao (agar band hai). Return local port."""
    t = next((x for x in wg_list() if x["name"] == name), None)
    if not t:
        raise RuntimeError(f"tunnel '{name}' not found")
    with _WG_LOCK:
        pr = _WG_PROCS.get(name)
        if pr and pr.poll() is None and _port_open(t["port"]):
            return t["port"]
        if _port_open(t["port"]) and not _WG_PROCS:
            # app ka koi tunnel nahi chal raha phir bhi port band: purana (pichli app ka) tunnel — band karo
            _kill_orphan_wireproxy()
            time.sleep(1.0)
        exe = _wireproxy_exe(log)
        os.makedirs(TUNNEL_DIR, exist_ok=True)
        cfg = os.path.join(TUNNEL_DIR, f"{name}.conf")
        conf = "\n".join(l for l in t["conf"].splitlines()
                         if not l.strip().lower().startswith(("postup", "postdown", "predown", "preup", "table", "saveconfig")))
        body = conf.strip() + f"\n\n[Socks5]\nBindAddress = 127.0.0.1:{t['port']}\n"
        try:
            with open(cfg, "w", encoding="utf-8") as f:
                f.write(body)
        except PermissionError:
            cfg = os.path.join(TUNNEL_DIR, f"{name}.{int(time.time())}.conf")   # purani file pakdi hui — nayi
            with open(cfg, "w", encoding="utf-8") as f:
                f.write(body)
        _WG_PROCS[name] = subprocess.Popen([exe, "-c", cfg], **_NOWIN)
    for _ in range(30):
        if _port_open(t["port"]):
            log(T(f"VPN tunnel '{name}' up (127.0.0.1:{t['port']}).", f"VPN tunnel '{name}' chal gaya."))
            return t["port"]
        time.sleep(0.5)
    raise RuntimeError(f"tunnel '{name}' did not start (check the .conf file)")


def _kill_orphan_wireproxy():
    """App ke bahar reh gaye purane wireproxy (update / zabardasti band hone ke baad) band karo.
    Apne chalte hue tunnels bhi band honge — woh zaroorat par khud dobara chal jate hain."""
    if not sys.platform.startswith("win"):
        return
    try:
        subprocess.run(["taskkill", "/F", "/IM", "wireproxy.exe"], capture_output=True, timeout=15, **_NOWIN)
    except Exception:
        pass
    _WG_PROCS.clear()


def wg_restart(name, log=print):
    """Ek tunnel band kar ke dobara (wahi server) — 'Reconnect'."""
    with _WG_LOCK:
        pr = _WG_PROCS.pop(name, None)
        if pr:
            try:
                pr.terminate(); pr.wait(timeout=5)
            except Exception:
                pass
    time.sleep(0.5)
    return wg_ensure(name, log)


def wg_heal(acc, log=print):
    """Login se pehle: ID ka tunnel chal raha hai? Nahi to dobara jodo; phir bhi nahi to
    kisi chalte (kam istemal wale) tunnel par shift karo. Return (acc, note)."""
    px = str(acc.get("proxy", "") or "").strip()
    if not px.lower().startswith("wg:"):
        return acc, ""
    cur = px[3:].strip()
    try:
        quick_ip_check(acc, timeout=20)
        return acc, ""
    except Exception:
        pass
    log(T(f"[{acc.get('name') or acc.get('email')}] VPN '{cur}' not working — looking for a working tunnel…",
          f"[{acc.get('name') or acc.get('email')}] VPN '{cur}' nahi chal raha — chalta tunnel dhoond raha hoon…"))
    use = {}
    for a0 in load_accounts():
        p0 = str(a0.get("proxy", "") or "")
        if p0.lower().startswith("wg:"):
            use[p0[3:]] = use.get(p0[3:], 0) + 1
    cands = sorted([t["name"] for t in wg_list() if t["name"] != cur], key=lambda n: use.get(n, 0))
    for n in cands[:8]:
        try:
            info = socks_ipinfo(wg_ensure(n, log), timeout=20)
            if info.get("status") != "success":
                continue
        except Exception:
            continue
        update_account(acc["id"], proxy="wg:" + n, geo=None, ip_info=None)
        acc = dict(acc, proxy="wg:" + n, geo=None, ip_info=None)
        note = f"VPN {cur} dead → moved to {n}"
        log(f"[{acc.get('name') or acc.get('email')}] {note}")
        return acc, note
    return acc, f"VPN {cur} dead (no working tunnel found)"


def quick_ip_check(acc, timeout=20):
    """ID ka IP browser ke bina: WireGuard tunnel -> SOCKS se; http proxy -> urllib; kuch nahi -> seedha."""
    import urllib.request
    px = str(acc.get("proxy", "") or "").strip()
    url = "http://ip-api.com/json/?fields=status,query,city,regionName,country,countryCode,timezone,lat,lon,isp"
    if px.lower().startswith("wg:"):
        last = None
        for attempt in range(2):
            try:
                port = (wg_ensure if attempt == 0 else wg_restart)(px[3:].strip())
                return socks_ipinfo(port, timeout=timeout if attempt == 0 else timeout + 10)
            except Exception as e:
                last = e
        raise last
    if px:
        pp = parse_proxy(px) or {}
        srv = str(pp.get("server", ""))
        if srv.startswith("http"):
            hostport = srv.split("://", 1)[1]
            auth = f"{pp['username']}:{pp.get('password', '')}@" if pp.get("username") else ""
            prox = f"http://{auth}{hostport}"
            op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": prox, "https": prox}))
            return json.loads(op.open(url, timeout=timeout).read().decode())
        raise RuntimeError("socks proxy with password — use Open in Browser")
    return json.loads(urllib.request.urlopen(url, timeout=timeout).read().decode())


def wg_stop_all():
    for p in list(_WG_PROCS.values()):
        try:
            p.terminate()
        except Exception:
            pass
    _WG_PROCS.clear()


import atexit as _atexit
_atexit.register(wg_stop_all)


def socks_ipinfo(port, timeout=15):
    """Local SOCKS5 (no auth) ke zariye ip-api.com se IP/city/timezone."""
    import socket, struct
    s = socket.create_connection(("127.0.0.1", int(port)), timeout=timeout)
    try:
        s.sendall(b"\x05\x01\x00")
        if s.recv(2) != b"\x05\x00":
            raise RuntimeError("socks handshake failed")
        host = b"ip-api.com"
        s.sendall(b"\x05\x01\x00\x03" + bytes([len(host)]) + host + struct.pack(">H", 80))
        rep = s.recv(10)
        if len(rep) < 2 or rep[1] != 0:
            raise RuntimeError("socks connect failed")
        s.sendall(b"GET /json/?fields=status,query,city,regionName,country,countryCode,timezone,lat,lon,isp "
                  b"HTTP/1.0\r\nHost: ip-api.com\r\n\r\n")
        data = b""
        while True:
            ch = s.recv(4096)
            if not ch:
                break
            data += ch
        body = data.split(b"\r\n\r\n", 1)[-1]
        return json.loads(body.decode("utf-8", "ignore"))
    finally:
        s.close()


# ============================================================
# FB BROWSER — apna built-in anti-detect browser (ixBrowser ki zaroorat nahi)
# Har ID: alag profile folder, alag fingerprint (screen, CPU, RAM, WebGL,
# canvas/audio noise), proxy ke hisaab se timezone + language, WebRTC leak band.
# ============================================================
_GPUS = [
    ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce GTX 1650 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce GTX 1060 6GB Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (Intel)", "ANGLE (Intel, Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (Intel)", "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (Intel)", "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (AMD)", "ANGLE (AMD, AMD Radeon(TM) Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)"),
    ("Google Inc. (AMD)", "ANGLE (AMD, AMD Radeon RX 580 Series Direct3D11 vs_5_0 ps_5_0, D3D11)"),
]
_SCREENS = [(1920, 1080), (1366, 768), (1536, 864), (1440, 900), (1600, 900), (1280, 720), (1680, 1050)]


def make_fingerprint(acc_id):
    """Har ID ka apna pakka (hamesha same) fingerprint."""
    import random as _r, hashlib as _h
    rnd = _r.Random(int(_h.md5(str(acc_id).encode()).hexdigest()[:12], 16))
    w, h = rnd.choice(_SCREENS)
    vendor, renderer = rnd.choice(_GPUS)
    return {"screen_w": w, "screen_h": h, "cpu": rnd.choice([4, 6, 8, 8, 12, 16]),
            "ram": rnd.choice([4, 8, 8, 16]), "webgl_vendor": vendor, "webgl_renderer": renderer,
            "noise": rnd.randint(1, 10 ** 6)}


def _geo_for_proxy(proxy):
    """Proxy ke IP se timezone / language / location. Na mile to None."""
    import urllib.request
    try:
        handlers = []
        if proxy and proxy.get("server", "").startswith("http"):
            srv = proxy["server"]
            if proxy.get("username"):
                scheme, rest = srv.split("://", 1)
                srv = f"{scheme}://{proxy['username']}:{proxy.get('password', '')}@{rest}"
            handlers.append(urllib.request.ProxyHandler({"http": srv, "https": srv}))
        elif proxy and proxy.get("server", "").startswith("socks5://127.0.0.1:") and not proxy.get("username"):
            j = socks_ipinfo(proxy["server"].rsplit(":", 1)[1])
            return j if j.get("status") == "success" else None
        elif proxy:
            return None      # socks: python se check nahi; local settings
        op = urllib.request.build_opener(*handlers)
        j = json.loads(op.open("http://ip-api.com/json/?fields=status,countryCode,timezone,lat,lon,query",
                               timeout=12).read().decode())
        if j.get("status") == "success":
            return j
    except Exception:
        pass
    return None


_CC_LANG = {"US": "en-US", "GB": "en-GB", "CA": "en-CA", "AU": "en-AU", "IN": "en-IN", "PK": "en-US",
            "DE": "de-DE", "FR": "fr-FR", "ES": "es-ES", "IT": "it-IT", "BR": "pt-BR", "TR": "tr-TR",
            "AE": "en-US", "SA": "en-US", "NL": "nl-NL", "PL": "pl-PL", "RU": "ru-RU", "JP": "ja-JP"}


def _stealth_js(fp, lang):
    langs = json.dumps([lang, lang.split("-")[0]] if "-" in lang else [lang])
    return """
(() => {
  const fp = %s;
  const def = (o, k, v) => { try { Object.defineProperty(o, k, {get: () => v, configurable: true}); } catch (e) {} };
  def(Navigator.prototype, 'webdriver', false);
  def(Navigator.prototype, 'hardwareConcurrency', fp.cpu);
  def(Navigator.prototype, 'deviceMemory', fp.ram);
  def(Navigator.prototype, 'languages', %s);
  def(Navigator.prototype, 'platform', 'Win32');
  def(Screen.prototype, 'width', fp.screen_w); def(Screen.prototype, 'height', fp.screen_h);
  def(Screen.prototype, 'availWidth', fp.screen_w); def(Screen.prototype, 'availHeight', fp.screen_h - 40);
  if (!window.chrome) { window.chrome = {runtime: {}}; }
  for (const P of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    if (!P) continue;
    const gp = P.prototype.getParameter;
    P.prototype.getParameter = function (p) {
      if (p === 37445) return fp.webgl_vendor;
      if (p === 37446) return fp.webgl_renderer;
      return gp.apply(this, arguments);
    };
  }
  // canvas noise (har ID ka apna)
  const seed = fp.noise;
  const tdu = HTMLCanvasElement.prototype.toDataURL;
  HTMLCanvasElement.prototype.toDataURL = function () {
    try {
      const c = this.getContext('2d');
      if (c && this.width && this.height) {
        const x = seed %% this.width, y = (seed >> 3) %% this.height;
        const d = c.getImageData(x, y, 1, 1); d.data[0] = (d.data[0] + (seed %% 3) + 1) %% 255;
        c.putImageData(d, x, y);
      }
    } catch (e) {}
    return tdu.apply(this, arguments);
  };
  const gcd = AudioBuffer.prototype.getChannelData;
  AudioBuffer.prototype.getChannelData = function () {
    const r = gcd.apply(this, arguments);
    try { for (let i = 0; i < r.length; i += 100) r[i] += ((seed %% 7) + 1) * 1e-7; } catch (e) {}
    return r;
  };
  const oq = window.navigator.permissions && window.navigator.permissions.query;
  if (oq) window.navigator.permissions.query = (p) =>
    p && p.name === 'notifications' ? Promise.resolve({state: Notification.permission}) : oq(p);
})();
""" % (json.dumps(fp), langs)


_TILE_N = 4          # kitne browser ek sath khulenge (pool set karta hai)


def set_tile_count(n):
    global _TILE_N
    try:
        _TILE_N = max(1, int(n))
    except Exception:
        pass


def _work_area_dip():
    """Screen ka kaam wala hissa (taskbar ke bagair), Chrome ke DIP units mein: (x, y, w, h)."""
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
        except Exception:
            dpi = 96
        k = 96.0 / (dpi or 96)
        return int(r.left * k), int(r.top * k), int((r.right - r.left) * k), int((r.bottom - r.top) * k)
    except Exception:
        return 0, 0, 1600, 860


def _tile_rect(slot, n):
    """n browsers ko poori screen mein barabar baanto. Har browser ka (x, y, w, h)."""
    import math
    X, Y, W, H = _work_area_dip()
    n = max(1, n)
    # mobile jitne patle browser, baayein taraf ek line mein (jagah na ho to doosri line neeche)
    try:
        if load_settings().get("fbb_mobile_strip", True):
            # mobile jaisa: patla aur chhota (poori screen ki lambai nahi) — Danish
            bw = 440                                  # zoom 0.8 par FB ko 550px milte hain (layout theek)
            per_row = max(1, W // bw)
            rows = max(1, math.ceil(n / per_row))
            bh = max(420, min(int(H * 0.8), 760, int(H / rows)))
            i = slot % (per_row * rows)
            c, r = i % per_row, i // per_row
            return X + c * bw, Y + r * bh, bw, bh
    except Exception:
        pass
    if n == 1:
        # akela browser poori screen cover na kare — fix size, upar baayen
        return X, Y, int(min(max(W * 0.5, 900), 1200, W)), int(min(H, 1000))
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        w, h = W / cols, H / rows
        score = abs((w / h) - 0.9)            # browser ka shape thora lamba (portrait/square) behtar
        score += (cols * rows - n) * 0.35     # khali khane kam
        if w < 420:
            score += 2 + (420 - w) / 100      # bohot patla na ho
        if h < 380:
            score += 2 + (380 - h) / 100      # bohot chhota na ho
        if best is None or score < best[0]:
            best = (score, cols, rows)
    _, cols, rows = best
    i = slot % (cols * rows)
    c, r = i % cols, i // cols
    w, h = int(W / cols), int(H / rows)
    w = min(w, 1200)                          # bohot chaura bhi na ho
    return X + c * w, Y + r * h, max(w, 420), max(h, 360)


# ============================================================
# BROWSERS SHOW / HIDE — bot ke browser peeche chalte rahein, screen + taskbar se gayab
# Sirf ISI app ke khole hue Chrome (is process ke bachche) — aap ka apna Chrome kabhi nahi.
# ============================================================
_BR_HIDDEN = {"on": False}
_BR_HWNDS = set()


def kill_my_browsers():
    """STOP: is app ke khole hue SAARE browser foran band (aap ka apna Chrome nahi — woh is app ka bachcha nahi)."""
    n = 0
    try:
        import ctypes
        names = _my_child_pids(with_names=True)
        k32 = ctypes.windll.kernel32
        for pid, nm in names.items():
            if (nm or "").lower() in ("chrome.exe", "msedge.exe", "chromium.exe", "headless_shell.exe", "chrome-headless-shell.exe"):
                h = k32.OpenProcess(0x0001, False, pid)          # PROCESS_TERMINATE
                if h:
                    if k32.TerminateProcess(h, 1):
                        n += 1
                    k32.CloseHandle(h)
    except Exception:
        pass
    _BR_HWNDS.clear()
    return n


def _my_child_pids(with_names=False):
    """Is app ke saare descendant processes (Windows Toolhelp snapshot)."""
    try:
        import ctypes
        from ctypes import wintypes

        class PE(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]
        k32 = ctypes.windll.kernel32
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        pe = PE(); pe.dwSize = ctypes.sizeof(PE)
        kids = {}; exe = {}
        ok = k32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            kids.setdefault(pe.th32ParentProcessID, []).append(pe.th32ProcessID)
            exe[pe.th32ProcessID] = pe.szExeFile
            ok = k32.Process32NextW(snap, ctypes.byref(pe))
        k32.CloseHandle(snap)
        out, todo = set(), [os.getpid()]
        while todo:
            pid = todo.pop()
            for c in kids.get(pid, []):
                if c not in out and c != pid:
                    out.add(c); todo.append(c)
        return {p_: exe.get(p_, "") for p_ in out} if with_names else out
    except Exception:
        return {} if with_names else set()


def _my_browser_windows(visible_only=True):
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        pids = _my_child_pids()
        if not pids:
            return []
        res = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, lp):
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in pids and (not visible_only or u32.IsWindowVisible(h)):
                buf = ctypes.create_unicode_buffer(64)
                u32.GetClassNameW(h, buf, 64)
                if buf.value.startswith("Chrome_WidgetWin") and u32.GetWindowTextLengthW(h) > 0:
                    res.append(h)
            return True
        u32.EnumWindows(cb, 0)
        return res
    except Exception:
        return []


def browsers_set_hidden(hide):
    """ON = browser nazar aayen, OFF = chhup jayen (kaam chalta rahe)."""
    _BR_HIDDEN["on"] = bool(hide)
    try:
        import ctypes
        u32 = ctypes.windll.user32
        if hide:
            for h in _my_browser_windows(True):
                u32.ShowWindow(h, 0)            # SW_HIDE — screen + taskbar se gayab
                _BR_HWNDS.add(h)
        else:
            for h in list(_BR_HWNDS):
                if u32.IsWindow(h):
                    u32.ShowWindow(h, 4)        # SW_SHOWNOACTIVATE
            _BR_HWNDS.clear()
    except Exception:
        pass


def _browsers_hide_loop():
    """Chhupane ka switch OFF ho to naye khulne wale browser bhi khud chhupte rahein."""
    while True:
        try:
            if _BR_HIDDEN["on"]:
                browsers_set_hidden(True)
        except Exception:
            pass
        time.sleep(1.5)


_MEDIA_LOCK = threading.Lock()
_MEDIA_TAKEN = set()          # is run mein jo photo/video kisi ID ne le li (doosri ID ko alag mile)
_GRID_LOCK = threading.Lock()
_GRID_USED = set()


def _grid_slot():
    with _GRID_LOCK:
        i = 0
        while i in _GRID_USED:
            i += 1
        _GRID_USED.add(i)
        return i


def _grid_free(i):
    with _GRID_LOCK:
        _GRID_USED.discard(i)


def _fbb_prepare_profile(user_dir):
    """Chrome ka password manager / 'Sign in to facebook.com' dabba band karo, saved passwords mitao
    (bot khud login karta hai — ye dabbe bot ko rokte hain)."""
    d = os.path.join(user_dir, "Default")
    os.makedirs(d, exist_ok=True)
    for fn in ("Login Data", "Login Data-journal", "Login Data For Account", "Login Data For Account-journal"):
        try:
            fp = os.path.join(d, fn)
            if os.path.exists(fp):
                os.remove(fp)
        except Exception:
            pass
    for sd in ("Sessions", os.path.join("Default", "Sessions")):        # pichhle tabs ka record hatao
        try:
            sp = os.path.join(d, sd)
            if os.path.isdir(sp):
                shutil.rmtree(sp, ignore_errors=True)
        except Exception:
            pass
    pf = os.path.join(d, "Preferences")
    try:
        prefs = json.load(open(pf, encoding="utf-8")) if os.path.exists(pf) else {}
    except Exception:
        prefs = {}
    prefs["credentials_enable_service"] = False
    prefs.setdefault("session", {})["restore_on_startup"] = 5          # purane tabs wapas NA khulen
    prefs.setdefault("profile", {})["exit_type"] = "Normal"           # "Restore pages?" na pooche
    prefs["profile"]["exited_cleanly"] = True
    prefs.setdefault("ntp", {})["shortcust_visible"] = False      # new tab par shortcuts na dikhen (Chrome ka asli spelling)
    prefs["ntp"]["shortcuts_visible"] = False
    prefs["credentials_enable_autosignin"] = False
    prefs.setdefault("profile", {})["password_manager_enabled"] = False
    prefs["profile"]["password_manager_leak_detection"] = False
    prefs.setdefault("autofill", {})["profile_enabled"] = False
    prefs["autofill"]["credit_card_enabled"] = False
    try:
        with open(pf, "w", encoding="utf-8") as f:
            json.dump(prefs, f)
    except Exception:
        pass


COUNTRIES = [tuple(x.split(":", 1)) for x in """AF:Afghanistan;AL:Albania;DZ:Algeria;AS:American Samoa;AD:Andorra;AO:Angola;AI:Anguilla;AQ:Antarctica;AG:Antigua and Barbuda;AR:Argentina;AM:Armenia;AW:Aruba;AU:Australia;AT:Austria;AZ:Azerbaijan;BS:Bahamas;BH:Bahrain;BD:Bangladesh;BB:Barbados;BY:Belarus;BE:Belgium;BZ:Belize;BJ:Benin;BM:Bermuda;BT:Bhutan;BO:Bolivia;BQ:Bonaire, Sint Eustatius and Saba;BA:Bosnia and Herzegovina;BW:Botswana;BV:Bouvet Island;BR:Brazil;IO:British Indian Ocean Territory;BN:Brunei Darussalam;BG:Bulgaria;BF:Burkina Faso;BI:Burundi;CV:Cabo Verde;KH:Cambodia;CM:Cameroon;CA:Canada;KY:Cayman Islands;CF:Central African Republic;TD:Chad;CL:Chile;CN:China;CX:Christmas Island;CC:Cocos (Keeling) Islands;CO:Colombia;KM:Comoros;CG:Congo;CD:Congo, The Democratic Republic of the;CK:Cook Islands;CR:Costa Rica;HR:Croatia;CU:Cuba;CW:Curaçao;CY:Cyprus;CZ:Czechia;CI:Côte d'Ivoire;DK:Denmark;DJ:Djibouti;DM:Dominica;DO:Dominican Republic;EC:Ecuador;EG:Egypt;SV:El Salvador;GQ:Equatorial Guinea;ER:Eritrea;EE:Estonia;SZ:Eswatini;ET:Ethiopia;FK:Falkland Islands (Malvinas);FO:Faroe Islands;FJ:Fiji;FI:Finland;FR:France;GF:French Guiana;PF:French Polynesia;TF:French Southern Territories;GA:Gabon;GM:Gambia;GE:Georgia;DE:Germany;GH:Ghana;GI:Gibraltar;GR:Greece;GL:Greenland;GD:Grenada;GP:Guadeloupe;GU:Guam;GT:Guatemala;GG:Guernsey;GN:Guinea;GW:Guinea-Bissau;GY:Guyana;HT:Haiti;HM:Heard Island and McDonald Islands;VA:Holy See (Vatican City State);HN:Honduras;HK:Hong Kong;HU:Hungary;IS:Iceland;IN:India;ID:Indonesia;IR:Iran;IQ:Iraq;IE:Ireland;IM:Isle of Man;IL:Israel;IT:Italy;JM:Jamaica;JP:Japan;JE:Jersey;JO:Jordan;KZ:Kazakhstan;KE:Kenya;KI:Kiribati;KW:Kuwait;KG:Kyrgyzstan;LA:Laos;LV:Latvia;LB:Lebanon;LS:Lesotho;LR:Liberia;LY:Libya;LI:Liechtenstein;LT:Lithuania;LU:Luxembourg;MO:Macao;MG:Madagascar;MW:Malawi;MY:Malaysia;MV:Maldives;ML:Mali;MT:Malta;MH:Marshall Islands;MQ:Martinique;MR:Mauritania;MU:Mauritius;YT:Mayotte;MX:Mexico;FM:Micronesia, Federated States of;MD:Moldova;MC:Monaco;MN:Mongolia;ME:Montenegro;MS:Montserrat;MA:Morocco;MZ:Mozambique;MM:Myanmar;NA:Namibia;NR:Nauru;NP:Nepal;NL:Netherlands;NC:New Caledonia;NZ:New Zealand;NI:Nicaragua;NE:Niger;NG:Nigeria;NU:Niue;NF:Norfolk Island;KP:North Korea;MK:North Macedonia;MP:Northern Mariana Islands;NO:Norway;OM:Oman;PK:Pakistan;PW:Palau;PS:Palestine, State of;PA:Panama;PG:Papua New Guinea;PY:Paraguay;PE:Peru;PH:Philippines;PN:Pitcairn;PL:Poland;PT:Portugal;PR:Puerto Rico;QA:Qatar;RO:Romania;RU:Russia;RW:Rwanda;RE:Réunion;BL:Saint Barthélemy;SH:Saint Helena, Ascension and Tristan da Cunha;KN:Saint Kitts and Nevis;LC:Saint Lucia;MF:Saint Martin (French part);PM:Saint Pierre and Miquelon;VC:Saint Vincent and the Grenadines;WS:Samoa;SM:San Marino;ST:Sao Tome and Principe;SA:Saudi Arabia;SN:Senegal;RS:Serbia;SC:Seychelles;SL:Sierra Leone;SG:Singapore;SX:Sint Maarten (Dutch part);SK:Slovakia;SI:Slovenia;SB:Solomon Islands;SO:Somalia;ZA:South Africa;GS:South Georgia and the South Sandwich Islands;KR:South Korea;SS:South Sudan;ES:Spain;LK:Sri Lanka;SD:Sudan;SR:Suriname;SJ:Svalbard and Jan Mayen;SE:Sweden;CH:Switzerland;SY:Syria;TW:Taiwan;TJ:Tajikistan;TZ:Tanzania;TH:Thailand;TL:Timor-Leste;TG:Togo;TK:Tokelau;TO:Tonga;TT:Trinidad and Tobago;TN:Tunisia;TM:Turkmenistan;TC:Turks and Caicos Islands;TV:Tuvalu;TR:Türkiye;UG:Uganda;UA:Ukraine;AE:United Arab Emirates;GB:United Kingdom;US:United States;UM:United States Minor Outlying Islands;UY:Uruguay;UZ:Uzbekistan;VU:Vanuatu;VE:Venezuela;VN:Vietnam;VG:Virgin Islands, British;VI:Virgin Islands, U.S.;WF:Wallis and Futuna;EH:Western Sahara;YE:Yemen;ZM:Zambia;ZW:Zimbabwe;AX:Åland Islands""".split(";")]   # (code, naam)


def ip_filter_verdict(cc, cfg=None):
    """Block IP / Allow IP (Bob Prime jaisa). Return '' = chalne do, warna wajah."""
    cfg = cfg or load_settings()
    cc = (cc or "").upper()
    if cfg.get("ipf_on") is None:            # kabhi set nahi kiya -> shuru mein Pakistan BLOCK
        return "blocked" if cc == "PK" else ""
    if not cfg.get("ipf_on"):
        return ""
    lst = [c.upper() for c in (cfg.get("ipf_list") or [])]
    if not lst:
        return ""
    if cfg.get("ipf_mode", "block") == "allow":
        return "" if cc in lst else "not in Allow list"
    return "blocked" if cc in lst else ""


def _browser_ip_check(pg, log=print, who=""):
    """Browser ke andar se IP check — 3 alag services, har ek 2 dafa (tunnel pehli dafa der se judta hai).
    Sab ka jawab ip-api jaisa: status/query/city/regionName/country/countryCode/timezone/isp."""
    def _ipapi(j):
        return j
    def _ipwho(j):
        if not j.get("success"):
            return {}
        return {"status": "success", "query": j.get("ip"), "city": j.get("city"), "regionName": j.get("region"),
                "country": j.get("country"), "countryCode": j.get("country_code"),
                "timezone": (j.get("timezone") or {}).get("id"), "isp": (j.get("connection") or {}).get("isp", "")}
    def _ipinfo2(j):
        if not j.get("ip"):
            return {}
        cc = (j.get("country") or "").upper()
        name = dict(COUNTRIES).get(cc, cc)
        return {"status": "success", "query": j.get("ip"), "city": j.get("city"), "regionName": j.get("region"),
                "country": name, "countryCode": cc, "timezone": j.get("timezone"), "isp": j.get("org", "")}
    svcs = [("http://ip-api.com/json/?fields=status,query,city,regionName,country,countryCode,timezone,isp", _ipapi),
            ("https://ipwho.is/", _ipwho),
            ("https://ipinfo.io/json", _ipinfo2)]
    last = ""
    for rnd in range(2):
        for url, conv in svcs:
            try:
                pg.goto(url, timeout=20000 if rnd == 0 else 30000)
                j = json.loads(pg.inner_text("body"))
                out = conv(j) or {}
                if out.get("status") == "success" and out.get("query"):
                    return out
                last = "bad answer"
            except Exception as e:
                last = e.__class__.__name__
        if rnd == 0:
            log(T(f"[{who}] IP check slow ({last}) — trying again...", f"[{who}] IP check slow ({last}) — dobara koshish..."))
            time.sleep(4)
    raise RuntimeError(last or "ip check failed")


def fb_browser_launch(pw, account, cfg, headless=False, log=print):
    """Apna browser kholo. Return (context, slot)."""
    acc = get_account(account["id"]) or account
    fp = acc.get("fingerprint")
    if not fp:
        fp = make_fingerprint(acc.get("fp_seed") or acc["id"])   # har ID ka apna device (fingerprint ID ke saath save)
        update_account(acc["id"], fingerprint=fp)
    proxy = parse_proxy(acc.get("proxy", ""))
    if acc.get("proxy", "").strip() and not proxy:
        # asli IP se kabhi na kholo — ID bachao
        raise RuntimeError(T(f"Proxy/VPN '{acc['proxy']}' is not working — browser NOT opened (to protect the ID).",
                             f"Proxy/VPN '{acc['proxy']}' kaam nahi kar raha — ID bachane ke liye browser NAHI khola."))
    geo = acc.get("geo") if acc.get("geo_proxy") == acc.get("proxy", "") else None
    if not geo:
        geo = _geo_for_proxy(proxy)
        if geo:
            update_account(acc["id"], geo=geo, geo_proxy=acc.get("proxy", ""))
    lang = cfg.get("fbb_lang") or (_CC_LANG.get((geo or {}).get("countryCode", ""), "en-US"))
    tz = (geo or {}).get("timezone") or None
    per_row = max(1, int(cfg.get("fbb_per_row", 4) or 4))
    ww, wh = int(cfg.get("fbb_w", 900) or 900), int(cfg.get("fbb_h", 800) or 800)
    slot = _grid_slot()
    if cfg.get("fbb_auto_tile", True):
        x, y, ww, wh = _tile_rect(slot, _TILE_N)     # khud poori screen mein fit
    else:
        x, y = (slot % per_row) * (ww // 2), (slot // per_row % 3) * 60
    _ud = session_dir_for(acc["id"])
    _own = profile_owner(_ud)
    if _own.get("id") and _own.get("id") != acc["id"] and not cfg.get("_manual_open"):
        # Danish: purane browser mein NAYI ID — pehle purana data saaf
        wipe_profile_browser(_ud, log, T(f"it had {_own.get('email') or _own.get('id')}, now {acc.get('email')}",
                                         f"pehle {_own.get('email') or _own.get('id')} thi, ab {acc.get('email')}"))
    _fbb_prepare_profile(_ud)
    args = ["--no-first-run",
            "--no-default-browser-check", f"--lang={lang}",
            "--disable-save-password-bubble",
            "--disable-features=PasswordManagerOnboarding,PasswordLeakDetection,AutofillServerCommunication,"
            "FedCm,FedCmAutoReauthn,PasswordGenerationExperiment,Translate",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--webrtc-ip-handling-policy=disable_non_proxied_udp",
            f"--window-position={x},{y}", f"--window-size={ww},{wh}"]
    try:
        # chhote (patle) browser mein poora Facebook nazar aaye — zoom-out (Danish)
        zf = float(cfg.get("fbb_zoom2", 0.8) or 1)      # 0.67 bohot chhota tha -> 0.8
        if cfg.get("fbb_mobile_strip", True) and cfg.get("fbb_auto_tile", True) and 0.3 < zf < 1:
            try:
                import ctypes
                ss = ctypes.windll.user32.GetDpiForSystem() / 96.0
            except Exception:
                ss = 1.0
            k = ss / zf                                # usi jagah aur usi naap par rahe
            args[-2:] = [f"--window-position={int(x * k)},{int(y * k)}", f"--window-size={int(ww * k)},{int(wh * k)}"]
            args.append(f"--force-device-scale-factor={zf}")
    except Exception:
        pass
    if cfg.get("fbb_mute", True):
        args.append("--mute-audio")
    kw = dict(user_data_dir=session_dir_for(acc["id"]), headless=headless, args=args,
              no_viewport=True, locale=lang, chromium_sandbox=True,
              ignore_default_args=["--enable-automation", "--no-sandbox"])
    if tz:
        kw["timezone_id"] = tz
    if geo and geo.get("lat") is not None:
        kw["geolocation"] = {"latitude": geo["lat"], "longitude": geo["lon"]}
        kw["permissions"] = ["geolocation"]
    if proxy:
        if str(proxy.get("server", "")).lower().startswith("socks5://") and not proxy.get("username"):
            # Playwright socks par "--host-resolver-rules" lagata hai -> Chrome peela warning dikhata hai.
            # Seedha Chrome ko proxy do (Chrome SOCKS5 par DNS bhi proxy se karta hai — leak nahi).
            args.append(f"--proxy-server={proxy['server']}")
        else:
            kw["proxy"] = proxy
    eng = cfg.get("fbb_engine", "chrome")      # asli Chrome = zyada natural
    if eng == "chrome":
        kw["channel"] = "chrome"
    elif eng == "msedge":
        kw["channel"] = "msedge"
    try:
        try:
            ctx = pw.chromium.launch_persistent_context(**kw)
        except Exception as e:
            if kw.pop("channel", None):
                log(T(f"[{acc['name']}] Chrome not found — using built-in Chromium.",
                      f"[{acc['name']}] Chrome nahi mila — built-in Chromium use ho raha hai."))
            try:
                ctx = pw.chromium.launch_persistent_context(**kw)
            except Exception as e2:
                if "Executable doesn't exist" in str(e2) or "playwright install" in str(e2):
                    _pw_install_chromium(log)
                    ctx = pw.chromium.launch_persistent_context(**kw)
                else:
                    raise
    except Exception:
        _grid_free(slot)
        raise
    ctx.add_init_script(_stealth_js(fp, lang))
    for i_, _pg in enumerate(list(ctx.pages)):     # sirf ek khaali tab rakho (purane tabs band)
        try:
            if i_ == 0:
                _pg.goto("about:blank")
            else:
                _pg.close()
        except Exception:
            pass
    # ---- CHECK IP (Bob Prime jaisa): browser khulte hi IP + city + country ----
    block_msg = ""
    ip_ok = False
    try:
        _pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        info = _browser_ip_check(_pg, log=log, who=acc["name"])
        if info.get("status") == "success":
            ip_ok = True
            update_account(acc["id"], ip_info=info, last_ip=info.get("query"))
            try:     # Accounts / Account Manager ka "IP location" foran badle
                APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
            except Exception:
                pass
            log(T(f"[{acc['name']}] CHECK IP: {info.get('query')} — {info.get('city')}, {info.get('regionName')}, "
                  f"{info.get('country')} ({info.get('isp', '')})",
                  f"[{acc['name']}] CHECK IP: {info.get('query')} — {info.get('city')}, {info.get('regionName')}, "
                  f"{info.get('country')} ({info.get('isp', '')})"))
            try:
                APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
            except Exception:
                pass
            if tz and info.get("timezone") and info["timezone"] != tz:
                update_account(acc["id"], geo=None)   # agli dafa sahi timezone
            why = ip_filter_verdict(info.get("countryCode"), cfg)
            if why:
                msg = T(f"[{acc['name']}] BLOCK IP: {info.get('country')} IP ({why}) — nothing will run on this ID "
                        f"(no login / upload / active). Turn on the VPN / set a tunnel.",
                        f"[{acc['name']}] BLOCK IP: {info.get('country')} ka IP ({why}) — is ID par kuch nahi chalega "
                        f"(na login / upload / active). VPN on karein / tunnel lagayein.")
                log(msg)
                block_msg = msg
                if cfg.get("_manual_open"):
                    # manual: doosri sites chalen, Facebook domains band
                    def _block(route):
                        try:
                            route.abort()
                        except Exception:
                            pass
                    for pat in ("**/*facebook.com/**", "**/*facebook.net/**", "**/*fbcdn.net/**",
                                "**/*fb.com/**", "**/*messenger.com/**"):
                        ctx.route(pat, _block)
        _pg.goto("about:blank")
    except Exception as e:
        log(T(f"[{acc['name']}] CHECK IP failed: {str(e)[:80]} — the tunnel/VPN of this ID may not be working "
              f"(Proxy Management → Check tunnels).",
              f"[{acc['name']}] CHECK IP nahi hua ({str(e)[:80]}) — is ID ka tunnel/VPN shayad nahi chal raha "
              f"(Proxy Management → Check tunnels)."))
        try:
            time.sleep(1)
            (ctx.pages[0] if ctx.pages else ctx.new_page()).goto("about:blank")
        except Exception:
            pass
    if not ip_ok and cfg.get("ipf_on", True) and not cfg.get("_manual_open"):
        block_msg = T(f"[{acc['name']}] BLOCK IP is ON but the IP could not be checked — not opening Facebook (safety).",
                      f"[{acc['name']}] BLOCK IP ON hai magar IP check nahi hua — hifazat ke liye Facebook nahi khola.")
        log(block_msg)
    if block_msg and not cfg.get("_manual_open"):
        try:
            ctx.close()
        except Exception:
            pass
        _grid_free(slot)
        raise RuntimeError(block_msg)
    _vpn = str(acc.get("proxy", "") or "")
    _vpn = ("VPN " + _vpn[3:]) if _vpn.lower().startswith("wg:") else ("proxy" if _vpn else T("NO VPN", "VPN NAHI"))
    log(T(f"[{acc['name']}] Browser opened ({_vpn}).", f"[{acc['name']}] Browser khula ({_vpn})."))
    return ctx, slot


def _pw_install_chromium(log=print):
    """Playwright ka Chromium download (exe mode mein bhi)."""
    log(T("Downloading built-in Chromium (one time, please wait)...",
          "Built-in Chromium download ho raha hai (sirf 1 dafa, intezaar karein)..."))
    try:
        from playwright._impl._driver import compute_driver_executable, get_driver_env
        exe = compute_driver_executable()
        cmd = list(exe) if isinstance(exe, (tuple, list)) else [str(exe)]
        subprocess.run(cmd + ["install", "chromium"], env=get_driver_env(), check=True, **_NOWIN)
    except Exception:
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True, **_NOWIN)
    log(T("Chromium ready.", "Chromium tayyar."))


def check_proxy(text, timeout=12):
    """Proxy check: return (ok, latency_ms, ip/country or error)."""
    import urllib.request
    p = parse_proxy(text)
    if not p:
        return False, 0, "invalid"
    if p["server"].startswith("socks5://127.0.0.1:"):
        t0 = time.time()
        try:
            j = socks_ipinfo(p["server"].rsplit(":", 1)[1])
            return True, int((time.time() - t0) * 1000), f"{j.get('query')} {j.get('countryCode')} {j.get('city', '')}"
        except Exception as e:
            return False, 0, str(e)[:80]
    if not p["server"].startswith("http"):
        return None, 0, "socks (check in browser)"
    srv = p["server"]
    if p.get("username"):
        scheme, rest = srv.split("://", 1)
        srv = f"{scheme}://{p['username']}:{p.get('password', '')}@{rest}"
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": srv, "https": srv}))
    t0 = time.time()
    try:
        j = json.loads(op.open("http://ip-api.com/json/?fields=status,countryCode,query", timeout=timeout).read().decode())
        return True, int((time.time() - t0) * 1000), f"{j.get('query')} {j.get('countryCode')}"
    except Exception as e:
        return False, 0, str(e)[:80]


# ============ ixBrowser FREE mode (bina Local API) ============
# ixBrowser profile ko jab aap khud kholte ho, to uski poori launch command
# (fingerprint settings samet) Windows process se parh kar save kar lete hain.
# Baad mein app wahi command + debugging port laga kar profile khud kholti hai.
def _ix_api_up(port=53200):
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=1.5):
            return True
    except Exception:
        return False


def _split_cmdline(cl):
    try:
        import ctypes
        from ctypes import wintypes
        f = ctypes.windll.shell32.CommandLineToArgvW
        f.restype = ctypes.POINTER(wintypes.LPWSTR)
        f.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
        n = ctypes.c_int()
        ptr = f(cl, ctypes.byref(n))
        args = [ptr[i] for i in range(n.value)]
        ctypes.windll.kernel32.LocalFree(ptr)
        return args
    except Exception:
        import shlex
        return shlex.split(cl, posix=False)


def _argval(argv, name):
    for a in argv:
        if a.startswith(name + "="):
            return a.split("=", 1)[1].strip('"')
    return ""


def _ix_udd_key(udd):
    return os.path.basename(os.path.normpath(udd.replace("\\\\", "\\"))).lower()


def _ix_profile_fb_user(udd):
    """Profile folder ki choti files mein 'name,url,username,password' wali list hoti hai."""
    try:
        d = udd.replace("\\\\", "\\")
        for fn in os.listdir(d):
            fp = os.path.join(d, fn)
            if not os.path.isfile(fp) or os.path.getsize(fp) > 5000:
                continue
            with open(fp, "r", encoding="utf-8", errors="ignore") as fh:
                txt = fh.read()
            if not txt.startswith("name,url,username,password"):
                continue
            for line in txt.splitlines()[1:]:
                parts = line.split(",")
                if len(parts) >= 3 and "facebook" in (parts[0] + parts[1]).lower() and parts[2].strip():
                    return parts[2].strip()
    except Exception:
        pass
    return ""


def ix_running_profiles():
    """Abhi khule ixBrowser profiles: [{pid, argv, key, fb_user}]"""
    if os.name != "nt":
        return []
    try:
        cmd = ("Get-CimInstance Win32_Process -Filter \"name='chrome.exe'\" | "
               "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                             text=True, timeout=40, creationflags=0x08000000).stdout.strip()
        rows = json.loads(out) if out else []
        if isinstance(rows, dict):
            rows = [rows]
    except Exception:
        return []
    res = []
    for r in rows:
        cl = (r or {}).get("CommandLine") or ""
        if "ixbrowser" not in cl.lower() or "--type=" in cl or "--user-data-dir" not in cl:
            continue
        argv = _split_cmdline(cl)
        udd = _argval(argv, "--user-data-dir")
        if not udd:
            continue
        res.append({"pid": r.get("ProcessId"), "argv": argv, "key": _ix_udd_key(udd),
                    "fb_user": _ix_profile_fb_user(udd)})
    return res


def ix_saved_cmds():
    return load_settings().get("ix_cmds", {})


def ix_save_cmd(key, argv):
    s = load_settings()
    s.setdefault("ix_cmds", {})[key] = argv
    save_settings(s)


def ix_capture_open_profiles():
    """Khule profiles ki command save karo aur email se IDs ke sath jor do.
    Return (matched[(acc_name, key)], unmatched[profile dict])"""
    accs = load_accounts()
    matched, unmatched = [], []
    for pr in ix_running_profiles():
        ix_save_cmd(pr["key"], pr["argv"])
        acc = None
        fu = (pr["fb_user"] or "").lower()
        for a in accs:
            if a.get("ix_key") == pr["key"] or (fu and a.get("email", "").strip().lower() == fu):
                acc = a; break
        if acc:
            update_account(acc["id"], ix_key=pr["key"])
            matched.append((acc["name"], pr["key"]))
        else:
            unmatched.append(pr)
    return matched, unmatched


def _kill_pid_tree(pid):
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       timeout=20, creationflags=0x08000000)
    except Exception:
        pass


def _free_port():
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def profiles_list():
    return load_settings().get("profiles", [])


def profiles_create(n):
    lst = profiles_list()
    k = len(lst)
    for _ in range(max(0, int(n))):
        k += 1
        name = f"P{k:02d}"
        while name in lst:
            k += 1; name = f"P{k:02d}"
        lst.append(name)
    save_settings({"profiles": lst})
    return lst


def profiles_auto_assign(acc_ids=None, per_profile=1):
    """Jin IDs ka profile nahi, unhein khali profiles do (tarteeb se). Kam pade to naye bana do."""
    accs = load_accounts()
    used = {}
    for a in accs:
        if a.get("profile"):
            used[a["profile"]] = used.get(a["profile"], 0) + 1
    need = [a for a in accs if not a.get("profile") and (acc_ids is None or a["id"] in acc_ids)]
    profs = profiles_list()
    free = [p for p in profs if used.get(p, 0) < per_profile]
    if len(free) * per_profile < len(need):
        profiles_create(-(-(len(need) - len(free) * per_profile) // per_profile))
        profs = profiles_list()
        free = [p for p in profs if used.get(p, 0) < per_profile]
    n = 0
    for a in need:
        while free and used.get(free[0], 0) >= per_profile:
            free.pop(0)
        if not free:
            break
        p = free[0]
        a["profile"] = p; used[p] = used.get(p, 0) + 1; n += 1
    save_accounts(accs)
    return n


ACCOUNT_FIELDS = [("no", "No", 50), ("profile", "PRO", 60), ("name", "Name", 150), ("uid", "UID", 150),
                  ("email", "Email", 230), ("password", "Pass", 120), ("twofa", "2FA", 210),
                  ("status", "Status", 130), ("primary_loc", "Primary location", 150), ("ip", "IP location", 170),
                  ("country", "Country", 110), ("pages", "Pages (ticked)", 170), ("created", "Creation date", 120),
                  ("last_update", "Last update", 140), ("group", "Group", 110), ("dob", "DOB", 100), ("gender", "Gender", 80)]


def account_row(a, i):
    ii = a.get("ip_info") or {}
    # IP location: sirf mulk + shehar (e.g. "US New York") — IP number nahi
    ip = " ".join(x for x in (ii.get("countryCode", ""), ii.get("city", "")) if x)
    pg = a.get("pages") or []
    on = [p["name"] for p in pg if p.get("enabled")]
    pages = f"{len(on)}/{len(pg)}" + (f" ✔ {on[0]}" if on else "") if pg else (a.get("page_name") or "-")
    vals = {"no": i, "ip": ip or "-", "pages": pages, "profile": prof_disp(a.get("profile"))}
    if a.get("_noname"):
        vals["name"] = ""                      # asli naam login par aayega
    return [vals.get(k, a.get(k, "")) for k, _, _ in ACCOUNT_FIELDS]


EN_CAPTIONS = [
    "Coffee and quiet mornings ☕", "Grateful for today 🙏", "Weekend vibes 🌿", "Small moments, big smiles 😊",
    "Fresh air and good thoughts 🌤️", "Simple things make life beautiful ✨", "Sunday reset 🌸", "Golden hour glow 🌅",
    "Taking it one day at a time", "Good food, good mood 🍽️", "Little walks, big thoughts 🚶", "Peace looks like this 🍃",
    "Chasing sunsets 🌇", "Happy place 💛", "Slow days are the best days", "New week, new goals 💪",
    "Rainy day feels 🌧️", "Making memories 📸", "Nature never disappoints 🌳", "Choose joy today 🌼",
    "Cozy evening in 🕯️", "Here for the good vibes", "Blessed and thankful", "Breathe in, breathe out 🌊",
]


def ai_text(prompt, max_tokens=60, image_path=None, timeout=30):
    """Settings wale AI (Claude ya OpenAI-jaisa) se chhota text. Claude ho to photo bhi dikha sakte hain."""
    import urllib.request, json as _json, base64
    s = load_settings()
    key = (s.get("ai_key") or "").strip()
    if not key:
        return ""
    model = s.get("ai_model", "") or "llama-3.1-8b-instant"
    base = (s.get("ai_base") or "https://api.openai.com/v1").rstrip("/")
    img_b64 = ""
    if image_path:
        try:
            from PIL import Image
            im = Image.open(image_path).convert("RGB"); im.thumbnail((512, 512))
            import io as _io
            buf = _io.BytesIO(); im.save(buf, "JPEG", quality=80)
            img_b64 = base64.b64encode(buf.getvalue()).decode()
        except Exception:
            img_b64 = ""
    if "anthropic.com" in base or model.startswith("claude"):
        content = [{"type": "text", "text": prompt}]
        if img_b64:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64}})
        body = _json.dumps({"model": model if model.startswith("claude") else "claude-haiku-5-5",
                            "max_tokens": max_tokens, "messages": [{"role": "user", "content": content}]}).encode()
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body,
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                              "content-type": "application/json"})
        out = _json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
        return "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text").strip()
    body = _json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                        "temperature": 1.0, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    out = _json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
    return out["choices"][0]["message"]["content"].strip()


CAPTION_STYLES = [
    "a short first-person line (use 'I' or 'my')",
    "a short line WITHOUT the words I/me/my",
    "a casual question to friends",
    "just 2-4 words plus one emoji",
    "a short line with no emoji at all",
    "a short line ending with one emoji",
    "a lowercase, relaxed line",
]


def ai_caption(city="", photo=None, log=print):
    """Har post ka alag English caption (AI se). Pehle lage hue captions dobara nahi. AI na chale -> list."""
    used_f = os.path.join(DATA_DIR, "used_captions.json")
    used = set(_load(used_f, []))
    for _ in range(3):
        style = random.choice(CAPTION_STYLES)
        where = f" The post is a check-in in {city}; you may mention {city} naturally (or not)." if city and random.random() < 0.6 else ""
        prompt = ("Write ONE caption for an everyday Facebook post with a photo. English only, max 12 words, "
                  f"style: {style}.{where} Base it on what is in the photo (flowers, coffee, nature, food, city...). "
                  "Keep it generic and friendly. No hashtags, no quotes, output only the caption.")
        try:
            c = ai_text(prompt, max_tokens=50, image_path=photo).strip().strip('"').strip()
        except Exception as e:
            log(f"    AI caption: {str(e)[:80]} (using list)")
            break
        c = c.splitlines()[0].strip() if c else ""
        if c and c.lower() not in used and len(c) <= 120:
            used.add(c.lower())
            _save(used_f, sorted(used)[-2000:])
            return c
    left = [c for c in EN_CAPTIONS if c.lower() not in used] or EN_CAPTIONS
    c = random.choice(left)
    used.add(c.lower()); _save(used_f, sorted(used)[-2000:])
    return c


def vary_photo(path):
    """Photo ki halki si alag copy: 2-7% crop, roshni/rang thora badla, EXIF hata — har ID ki file alag."""
    try:
        from PIL import Image, ImageEnhance
        im = Image.open(path).convert("RGB")
        w, h = im.size
        cx, cy = int(w * random.uniform(0.02, 0.07)), int(h * random.uniform(0.02, 0.07))
        ox, oy = random.randint(0, cx), random.randint(0, cy)
        im = im.crop((ox, oy, w - (cx - ox), h - (cy - oy)))
        im = ImageEnhance.Brightness(im).enhance(random.uniform(0.93, 1.08))
        im = ImageEnhance.Contrast(im).enhance(random.uniform(0.94, 1.07))
        im = ImageEnhance.Color(im).enhance(random.uniform(0.92, 1.10))
        if random.random() < 0.5:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        out_dir = os.path.join(DATA_DIR, "tmp"); os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, f"IMG_{time.strftime('%Y%m%d')}_{random.randint(100000, 999999)}.jpg")
        im.save(out, "JPEG", quality=random.randint(86, 94))
        return out
    except Exception:
        return path


def default_photo_dir():
    """Photos ka default folder: Downloads\\USA."""
    return os.path.join(os.path.expanduser("~"), "Downloads", "USA")


def _phone_name(folder, ts=None):
    """Phone camera jaisa naam: IMG_20261128_173045.jpg (pichle 60 din ka koi waqt), jo folder mein pehle na ho."""
    import datetime as _dt
    for _ in range(50):
        t = ts or (_dt.datetime.now() - _dt.timedelta(seconds=random.randint(600, 60 * 86400)))
        n = f"IMG_{t.strftime('%Y%m%d_%H%M%S')}.jpg"
        if not os.path.exists(os.path.join(folder, n)):
            return n
        ts = None
    return f"IMG_{time.strftime('%Y%m%d')}_{random.randint(100000, 999999)}.jpg"


def rename_photos_phone_style(folder, log=print):
    """Folder ki photos ke naam IMG_YYYYMMDD_HHMMSS.jpg jaise (jo pehle se aise nahi)."""
    import re as _re
    n = 0
    try:
        for f in os.listdir(folder):
            fp = os.path.join(folder, f)
            if not os.path.isfile(fp) or not f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                continue
            if _re.fullmatch(r"IMG_\d{8}_\d{6}\.(jpg|jpeg|png|webp)", f, _re.I):
                continue
            ext = os.path.splitext(f)[1].lower()
            new = _phone_name(folder)
            if ext != ".jpg":
                new = new[:-4] + ext
            try:
                os.rename(fp, os.path.join(folder, new)); n += 1
            except Exception:
                pass
    except Exception:
        pass
    if n:
        log(T(f"    {n} photo name(s) changed to phone style (IMG_...).", f"    {n} photos ke naam phone jaise (IMG_...)."))
    return n


def ensure_photos(folder, log=print, min_new=5, get=12):
    """Folder mein photos kam hon to muft photos (picsum.photos, koi key nahi) download kar ke wahi daal do."""
    import urllib.request
    os.makedirs(folder, exist_ok=True)
    rename_photos_phone_style(folder, log)
    have = list_media_in_folder(folder, "photo")
    if len(have) >= min_new:
        return 0
    log(T(f"    Folder has only {len(have)} photo(s) - downloading {get} free photos...",
          f"    Folder mein sirf {len(have)} photo - {get} muft photos download ho rahi hain..."))
    n = 0
    for k in range(get):
        try:
            req = urllib.request.Request(f"https://picsum.photos/1080/1080?random={random.randint(1, 10 ** 9)}",
                                         headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=30).read()
            if len(data) > 20000:
                with open(os.path.join(folder, _phone_name(folder)), "wb") as f:
                    f.write(data)
                n += 1
        except Exception:
            continue
    log(T(f"    {n} photo(s) downloaded.", f"    {n} photos download ho gayin."))
    return n


def login_issue(bot):
    """Login fail ki saaf wajah: (status, issue). 'Die' sirf jab ID sach mein mojood na ho."""
    if getattr(bot, "uid_mismatch", ""):
        return "Wrong ID in browser", f"Another ID (UID {bot.uid_mismatch}) is logged in this browser — clean browser"
    try:
        if bot._human_check():
            return "Suspended (checkpoint)", "Suspended (checkpoint) — 'confirm you're human'"
    except Exception:
        pass
    st = "Not login"
    try:
        st = bot.account_state()
    except Exception:
        pass
    txt = ""
    try:
        txt = bot._page_text().lower()
    except Exception:
        pass
    if any(k in txt for k in ("password you've entered is incorrect", "password you’ve entered is incorrect",
                              "wrong password", "incorrect password", "password that you've entered is incorrect",
                              "forgot password?" if "the password" in txt else "\0")):
        return "Wrong password", "Wrong password"
    if st == "Disabled":
        return "Disabled", "Disabled — Facebook ne ID band kar di"
    if st.startswith("Suspended"):
        return st, st
    if any(k in txt for k in ("enter the code", "two-factor", "login code", "authentication app", "approve from another device",
                              "check your notifications on another device", "go to your authentication")):
        return "2FA / code", "2FA / code — Facebook code ya doosre device se approve maang raha hai"
    if st == "Verification":
        return "Checkpoint", "Checkpoint — verification maang raha hai"
    if st == "Die":
        return "Die", "Die — account mojood nahi"
    return "Not login", "Not login — wajah pata nahi chali"


def _safe_call(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def _login_hist(bot):
    """ID History: sirf asli login (password se) likho. Purana login sirf khula -> kuch nahi (baar baar 'login ok' nahi)."""
    return "OK"


def prof_disp(p):
    """Table mein browser profile sirf number: 'P01' -> '01', 'P20' -> '20' (andar ka naam wahi rehta hai)."""
    import re as _re
    m = _re.fullmatch(r"[Pp]0*(\d+)", str(p or "").strip())
    return f"{int(m.group(1)):02d}" if m else (p or "")


def export_accounts(path, accs, mode="full"):
    """mode: full (CSV/Excel), txt (email|pass|2fa), uid (sirf UID)."""
    import csv
    if mode == "uid":
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(a.get("uid", "") for a in accs if a.get("uid")) + "\n")
    elif mode == "txt":
        with open(path, "w", encoding="utf-8") as f:
            for a in accs:
                f.write("|".join([a.get("email", ""), a.get("password", ""), a.get("twofa", ""),
                                  a.get("uid", ""), a.get("name", "")]) + "\n")
    else:
        keys = [k for k, _, _ in ACCOUNT_FIELDS if k not in ("no", "pages")] + ["proxy", "page_name"]
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow([dict((k, h) for k, h, _ in ACCOUNT_FIELDS).get(k, k) for k in keys])
            for a in accs:
                row = account_row(a, 0)
                d = dict(zip([k for k, _, _ in ACCOUNT_FIELDS], row))
                w.writerow([d.get(k, a.get(k, "")) for k in keys])
    # har ID ki asli DP bhi saath wale folder mein (Bob Prime jaisa)
    try:
        dps = [a for a in accs if a.get("dp") and os.path.isfile(a["dp"])]
        if dps:
            dd = os.path.splitext(path)[0] + "_DP"
            os.makedirs(dd, exist_ok=True)
            for a in dps:
                nm = (a.get("uid") or a.get("email") or a.get("id", "id")).replace("@", "_")
                shutil.copy2(a["dp"], os.path.join(dd, f"{nm}.jpg"))
    except Exception:
        pass
    return len(accs)


IMPORT_SLOTS = ["Email", "Pass", "2FA", "UID", "Email2", "Name", "Skip"]
IMPORT_SLOTS_UI = ["Email", "UID", "Pass", "2FA"]       # form mein sirf ye (UID pehle khaane mein bhi chal jata hai)


def parse_with_format(line, fmt):
    """fmt jaise ["UID","Pass","2FA","Email","Email2"]. Separator: | , ; tab ya :"""
    import re as _re
    line = (line or "").strip().lstrip("\ufeff")
    if not line or line.startswith("#"):
        return None
    parts = [p.strip() for p in _re.split(r"[|;,\t]+", line)] if _re.search(r"[|;,\t]", line) else line.split(":")
    d = {}
    for slot, val in zip(fmt, parts):
        if slot != "Skip" and val:
            d[slot] = val.replace(" ", "") if slot == "2FA" else val
    return d


def parse_account_line(line):
    """Ek line se (login, password, twofa, extra[]) nikalo.
    Formats: email|pass|2FA , email:pass:2FA , email pass 2FA (2FA me spaces bhi chal jaate hain)."""
    import re as _re
    line = (line or "").strip().lstrip("\ufeff")
    if not line or line.startswith("#"):
        return None
    if _re.search(r"[|;,\t]", line):
        parts = [p.strip() for p in _re.split(r"[|;,\t]+", line) if p.strip()]
    elif ":" in line and " " not in line:
        parts = [p for p in line.split(":") if p]
    else:
        parts = line.split()
    if len(parts) < 2:
        return None
    if "@" in parts[0] or _re.match(r"^\+?[\d\s-]{7,}$", parts[0]):
        li = 0                              # pehla token hi email/phone hai
    else:
        li = next((i for i, p in enumerate(parts) if "@" in p), 0)
    login = parts[li]
    rest = parts[:li] + parts[li + 1:]
    password = rest.pop(0) if rest else ""
    b32 = _re.compile(r"^[A-Za-z2-7]+$")
    twofa = ""
    for i, p in enumerate(rest):            # poora secret ek token me
        q = p.replace(" ", "")
        if len(q) >= 16 and b32.match(q):
            twofa = q.upper(); rest.pop(i); break
    if not twofa:                           # "ABCD EFGH IJKL MNOP" (4-4 ke group)
        i = 0
        while i < len(rest):
            j = i
            while j < len(rest) and len(rest[j]) == 4 and b32.match(rest[j]):
                j += 1
            if j - i >= 4:
                twofa = "".join(rest[i:j]).upper(); del rest[i:j]; break
            i = j + 1 if j == i else j
    return login, password, twofa, rest


def posting_targets(acc):
    """Is ID ke wo pages jin par posting ON hai. Koi tick nahi to purana 'page_name'."""
    on = [p for p in acc.get("pages", []) if p.get("enabled")]
    if on:
        return on
    if acc.get("page_name"):
        return [{"name": acc["page_name"], "url": ""}]
    return [{"name": "", "url": ""}]   # apni profile/feed par


# Folder se media files nikalna (kind ke hisaab se)
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def list_media_in_folder(folder, kind):
    folder = (folder or "").strip()
    if not folder or not os.path.isdir(folder):
        return []
    exts = IMAGE_EXT if kind == "photo" else VIDEO_EXT
    out = []
    for fn in sorted(os.listdir(folder)):
        low = fn.lower()
        # adhoori / download ho rahi file kabhi post na ho
        if low.startswith("_dl_") or low.endswith((".part", ".ytdl", ".tmp")) or ".part-frag" in low:
            continue
        if low.endswith(exts):
            out.append(os.path.join(folder, fn))
    return out


def parse_proxy(text):
    """Flexible proxy -> Playwright dict. Return None agar khali/galat.
    Accepts:
      host:port
      host:port:user:pass
      http://host:port   |  http://user:pass@host:port
      socks5://host:port |  socks5://user:pass@host:port
    """
    s = (text or "").strip()
    if not s:
        return None
    if s.lower().startswith("wg:"):          # Surfshark/WireGuard tunnel
        try:
            port = wg_ensure(s[3:].strip())
            return {"server": f"socks5://127.0.0.1:{port}"}
        except Exception as e:
            try:
                APP_INSTANCE.log_q.put(T(f"[VPN] Tunnel '{s[3:].strip()}' did not start ({e}) — this browser gets NO internet "
                                         f"(your real IP is never used). Proxy Management → Check tunnels.",
                                         f"[VPN] Tunnel '{s[3:].strip()}' nahi chala ({e}) — is browser ko internet NAHI milega "
                                         f"(asli IP kabhi bahar nahi jayega). Proxy Management → Check tunnels."))
            except Exception:
                pass
            return {"server": "socks5://127.0.0.1:9"}      # band raasta: asli IP leak NAHI
    scheme = "http"
    if "://" in s:
        scheme, s = s.split("://", 1)
    user = pwd = None
    if "@" in s:
        cred, s = s.rsplit("@", 1)
        if ":" in cred:
            user, pwd = cred.split(":", 1)
        else:
            user = cred
    parts = s.split(":")
    if len(parts) == 4 and user is None:   # host:port:user:pass
        host, port, user, pwd = parts
    elif len(parts) >= 2:
        host, port = parts[0], parts[1]
    else:
        return None
    proxy = {"server": f"{scheme}://{host}:{port}"}
    if user:
        proxy["username"] = user
    if pwd:
        proxy["password"] = pwd
    return proxy


def _prof_session_path(prof):
    return os.path.join(SESSIONS_DIR, "".join(c if c.isalnum() else "_" for c in "profile_" + prof))


_OWNER_F = ".dk_owner.json"


def profile_owner(user_dir):
    """Is browser folder mein kis ID ka login hai (app ka nishaan). {} agar pata nahi."""
    try:
        return _load(os.path.join(user_dir, _OWNER_F), {}) or {}
    except Exception:
        return {}


def set_profile_owner(user_dir, acc, uid=""):
    try:
        if os.path.isdir(user_dir):
            _save(os.path.join(user_dir, _OWNER_F), {"id": acc.get("id", ""), "email": acc.get("email", ""),
                                                      "uid": uid or acc.get("uid", ""), "time": _now_str()})
    except Exception:
        pass


def wipe_profile_browser(user_dir, log=print, why=""):
    """Browser folder ka saara purana data (login, cookies, cache) hatao — folder _old mein chala jata hai
    (mitaya nahi jata, zaroorat ho to wapas). Naya khaali browser banega."""
    if not os.path.isdir(user_dir):
        return ""
    dst = os.path.join(SESSIONS_DIR, "_old", f"{os.path.basename(user_dir)}__{time.strftime('%Y%m%d_%H%M%S')}")
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(user_dir, dst)
        log(T(f"🧹 Browser {os.path.basename(user_dir)} cleaned (old login/cache removed){' — ' + why if why else ''}.",
              f"🧹 Browser {os.path.basename(user_dir)} saaf (purana login/cache hata){' — ' + why if why else ''}."))
        return dst
    except Exception as e:
        log(f"🧹 {e}")
        return ""


def move_profile_browser(oldp, newp, log=print):
    """PRO number badla: browser folder (login, cookies, fingerprint) bhi naye number par.
    Naye number par koi bacha hua folder ho (kisi ID ka nahi) to woh _old mein."""
    try:
        if newp not in profiles_list():
            save_settings({"profiles": profiles_list() + [newp]})
        if not oldp:
            return True
        src, dst = _prof_session_path(oldp), _prof_session_path(newp)
        if os.path.isdir(dst):
            wipe_profile_browser(dst, log, T("unused folder", "bekaar folder"))
        if os.path.isdir(src):
            shutil.move(src, dst)
        log(T(f"Browser {prof_disp(oldp)} moved to {prof_disp(newp)} (login, cookies and fingerprint go with it).",
              f"Browser {prof_disp(oldp)} → {prof_disp(newp)} (login, cookies, fingerprint sab saath)."))
        return True
    except Exception as e:
        log(f"move browser: {e}")
        return False


def clear_browser_login(acc_id, log=print):
    """Right-click 'Browser saaf karo': is ID ke browser se login/cache hatao, galat UID/naam/cookies bhi saaf
    (agli login par sahi ID ka naam/UID aayega)."""
    a = get_account(acc_id) or {}
    prof = (a.get("profile") or "").strip()
    d = _prof_session_path(prof) if prof else ""
    out = wipe_profile_browser(d, log, T("by you", "aap ne kaha")) if d else ""
    try:
        f = _cookie_file(acc_id)
        if os.path.exists(f):
            os.remove(f)
    except Exception:
        pass
    update_account(acc_id, uid="", name="", status="Not login", _noname=False, dob="", gender="", primary_loc="")
    return out


def _empty_row(prof):
    return {"id": f"empty:{prof}", "empty": True, "name": "", "email": "", "password": "", "page_name": "",
            "proxy": "", "ix_profile": "", "folder": "", "twofa": "", "ld_index": "", "profile": prof,
            "status": "Empty", "created": _now_str()[:16]}


COOKIES_DIR = os.path.join(DATA_DIR, "cookies")


def _cookie_file(acc_id):
    return os.path.join(COOKIES_DIR, _safe_fname(str(acc_id), 80) + ".json")


def save_login_cookies(ctx, acc):
    """Browser band hote waqt Facebook login (cookies) alag file mein — backup se naye PC par login wapas."""
    if not ctx or not acc or acc.get("empty"):
        return
    ck = [c for c in ctx.cookies() if "facebook.com" in (c.get("domain") or "")]
    if not any(c.get("name") == "c_user" for c in ck):
        return
    os.makedirs(COOKIES_DIR, exist_ok=True)
    _save(_cookie_file(acc["id"]), ck)


def restore_login_cookies(ctx, acc, log=print):
    """Browser mein login nahi (naya PC / restore) aur saved login maujood -> wahi daal do (password nahi)."""
    try:
        if not acc or any(c.get("name") == "c_user" for c in ctx.cookies("https://www.facebook.com")):
            return
        f = _cookie_file(acc["id"])
        if not os.path.exists(f):
            return
        ck = _load(f, [])
        cu = next((c.get("value") for c in ck if c.get("name") == "c_user"), "")
        saved = str((get_account(acc.get("id")) or acc).get("uid") or "")
        if saved and cu and cu != saved:          # file mein kisi aur ID ka login — mat daalo
            log(T(f"[{acc['name']}] Saved login belongs to another ID (UID {cu}) — not used.",
                  f"[{acc['name']}] Saved login kisi aur ID ka hai (UID {cu}) — istemal nahi kiya."))
            return
        if ck:
            ctx.add_cookies(ck)
            log(T(f"[{acc['name']}] Saved login restored (from backup).", f"[{acc['name']}] Saved login wapas lag gaya (backup se)."))
    except Exception:
        pass


# ---------- Backup / Restore (Google Drive folder) ----------
_BACKUP_SKIP = {"sessions", "media", "bin", "dp", "logs", ".chromium_ok", "owner.key", "tmp", "_deleted"}


def gdrive_folder():
    """Google Drive for Desktop ka folder dhoondo (G:\\My Drive waghera). Na mile to ''."""
    cands = []
    for d in "GHIJKLMNOPQRSTUVWXYZDEF":
        for nm in ("My Drive", "Meri Drive", "Mi unidad", "Google Drive"):
            cands.append(f"{d}:\\{nm}")
    home = os.path.expanduser("~")
    cands += [os.path.join(home, "Google Drive"), os.path.join(home, "My Drive"),
              os.path.join(home, "Google Drive", "My Drive")]
    for c in cands:
        if os.path.isdir(c):
            return c
    return ""


def backup_dir():
    d = (load_settings().get("backup_dir") or "").strip()
    if not d:
        g = gdrive_folder()
        d = os.path.join(g, "DK Facebook Uploader Backup") if g else ""
    return d


def backup_dir2():
    """Doosri jagah: PC ka folder (Documents\\DK Facebook Uploader Backup, ya jo chuna ho)."""
    d = (load_settings().get("backup_dir2") or "").strip()
    if d:
        return d
    for drv in "DEFGH":                      # Windows udey to bhi bache: C ke ilawa drive
        if os.path.isdir(f"{drv}:\\"):
            return f"{drv}:\\DK Facebook Uploader Backup"
    return os.path.join(os.path.expanduser("~"), "Documents", "DK Facebook Uploader Backup")


def _write_backup_zip(path):
    """DATA_DIR ki zaroori files (videos/browser folders nahi) ek .zip mein. Files ki ginti wapas."""
    import zipfile
    n = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(DATA_DIR):
            rel = os.path.relpath(root, DATA_DIR)
            top = rel.split(os.sep)[0]
            if top in _BACKUP_SKIP:
                dirs[:] = []; continue
            dirs[:] = [x for x in dirs if not (rel == "." and x in _BACKUP_SKIP)]
            for fn in files:
                if rel == "." and fn in _BACKUP_SKIP:
                    continue
                if fn.endswith((".tmp", ".part", ".lock")) or fn in ("used_captions.json",):
                    continue
                fp = os.path.join(root, fn)
                try:
                    z.write(fp, os.path.relpath(fp, DATA_DIR)); n += 1
                except Exception:
                    pass
    return n


# ---------- Online account (email + password) — Firebase (Danish ka project) ----------
FB_CLOUD_KEY = "AIzaSyD50lwZOO1NVLPa8YuawFpuCKw2RzbjySI"
FB_CLOUD_PROJECT = "danish-downloder"
_CLOUD_COL = "fbu_users"              # Danish Downloader 'users' se alag
_CLOUD_ERR = {
    "EMAIL_EXISTS": "This email already has an account — use Sign In.",
    "EMAIL_NOT_FOUND": "No account with this email — use Sign Up first.",
    "INVALID_PASSWORD": "Wrong password.",
    "INVALID_LOGIN_CREDENTIALS": "Wrong email or password.",
    "INVALID_EMAIL": "This email address is not valid.",
    "USER_DISABLED": "This account is disabled.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many tries — wait a few minutes.",
    "MISSING_PASSWORD": "Enter a password.",
    "WEAK_PASSWORD": "Password must be at least 6 characters.",
    "OPERATION_NOT_ALLOWED": "Email/Password sign-in is not switched on in Firebase (Authentication → Sign-in method).",
}


def _cloud_req(url, body=None, method=None, token=None, timeout=60):
    import urllib.request, urllib.error
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=h, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t = r.read().decode()
            return json.loads(t) if t.strip() else {}
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode())["error"]["message"]
        except Exception:
            msg = f"HTTP {e.code}"
        if e.code == 404:
            raise FileNotFoundError(msg)
        key = msg.split(" ")[0].split(":")[0]
        if e.code == 403 and "PERMISSION" in msg.upper():
            raise RuntimeError("Firebase blocked the save — Firestore Rules need the 'fbu_users' part (see Claude's message).")
        raise RuntimeError(_CLOUD_ERR.get(key, msg))


def cloud_auth(action, email, password):
    """action: signUp / signInWithPassword -> {'email','uid','refresh'}"""
    r = _cloud_req(f"https://identitytoolkit.googleapis.com/v1/accounts:{action}?key={FB_CLOUD_KEY}",
                   {"email": email.strip(), "password": password, "returnSecureToken": True})
    return {"email": r.get("email", email.strip()), "uid": r["localId"], "refresh": r["refreshToken"]}


def cloud_reset_password(email):
    _cloud_req(f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={FB_CLOUD_KEY}",
               {"requestType": "PASSWORD_RESET", "email": email.strip()})


def _cloud_token(acc):
    import urllib.request, urllib.parse
    body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": acc["refresh"]}).encode()
    req = urllib.request.Request(f"https://securetoken.googleapis.com/v1/token?key={FB_CLOUD_KEY}", data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())["id_token"]


def _cloud_doc(acc, sub=""):
    return (f"https://firestore.googleapis.com/v1/projects/{FB_CLOUD_PROJECT}/databases/(default)/documents/"
            f"{_CLOUD_COL}/{acc['uid']}" + (f"/parts/{sub}" if sub else ""))


def cloud_upload(acc, log=print):
    """Backup .zip bana kar online (Firestore) — bade ho to 700KB ke hisson mein."""
    import base64, socket
    tmp = os.path.join(DATA_DIR, "tmp"); os.makedirs(tmp, exist_ok=True)
    zp = os.path.join(tmp, "cloud_backup.zip")
    n = _write_backup_zip(zp)
    raw = open(zp, "rb").read()
    try:
        os.remove(zp)
    except Exception:
        pass
    b64 = base64.b64encode(raw).decode()
    CH = 700 * 1024
    parts = [b64[i:i + CH] for i in range(0, len(b64), CH)] or [""]
    tok = _cloud_token(acc)
    for i, ptxt in enumerate(parts):
        _cloud_req(_cloud_doc(acc, f"p{i}"), {"fields": {"data": {"stringValue": ptxt}}}, method="PATCH", token=tok)
    _cloud_req(_cloud_doc(acc), {"fields": {
        "parts": {"integerValue": str(len(parts))},
        "files": {"integerValue": str(n)},
        "bytes": {"integerValue": str(len(raw))},
        "updated": {"stringValue": time.strftime("%Y-%m-%d %H:%M")},
        "machine": {"stringValue": socket.gethostname()},
        "email": {"stringValue": acc.get("email", "")}}}, method="PATCH", token=tok)
    log(T(f"[Account] Saved online: {n} files ({len(raw) // 1024} KB).", f"[Account] Online save: {n} files ({len(raw) // 1024} KB)."))
    return n


def cloud_info(acc):
    """Online backup ki maloomat (dict) ya None."""
    try:
        d = _cloud_req(_cloud_doc(acc), token=_cloud_token(acc))
    except FileNotFoundError:
        return None
    f = d.get("fields", {})
    g = lambda k: list((f.get(k) or {}).values())[0] if f.get(k) else ""
    return {"parts": int(g("parts") or 0), "files": g("files"), "updated": g("updated"), "machine": g("machine")}


def cloud_restore(acc, log=print):
    """Online backup is PC par lagao (restore_backup jaisa). True agar kuch laga."""
    import base64
    info = cloud_info(acc)
    if not info or not info["parts"]:
        return False
    tok = _cloud_token(acc)
    b64 = "".join(_cloud_req(_cloud_doc(acc, f"p{i}"), token=tok)["fields"]["data"]["stringValue"]
                  for i in range(info["parts"]))
    tmp = os.path.join(DATA_DIR, "tmp"); os.makedirs(tmp, exist_ok=True)
    zp = os.path.join(tmp, "cloud_restore.zip")
    with open(zp, "wb") as f:
        f.write(base64.b64decode(b64))
    keep = (load_settings() or {}).get("cloud")
    restore_backup(zp, log)
    if keep:
        save_settings({"cloud": keep})        # is PC ka sign-in wahi rahe
    try:
        os.remove(zp)
    except Exception:
        pass
    return True


def make_backup(log=print):
    """IDs, logins, pages, settings, tunnels, posted record — .zip do jagah: Google Drive + PC folder (videos nahi)."""
    import zipfile
    dirs = [x for x in (backup_dir(), backup_dir2()) if x]
    dirs = list(dict.fromkeys(dirs))
    d = dirs[0]
    os.makedirs(d, exist_ok=True)
    # khule browsers ka login bhi abhi save ho (jo band hain un ka pehle se file mein hai)
    out = os.path.join(d, time.strftime("FB_Uploader_backup_%Y-%m-%d_%H%M.zip"))
    n = _write_backup_zip(out + ".part")
    os.replace(out + ".part", out)
    outs = [out]
    for d2 in dirs[1:]:
        try:
            os.makedirs(d2, exist_ok=True)
            o2 = os.path.join(d2, os.path.basename(out)); shutil.copy2(out, o2); outs.append(o2)
        except Exception as e:
            log(f"[Backup] {d2}: {e}")
    for dd in dirs:
        try:
            olds = sorted(x for x in os.listdir(dd) if x.startswith("FB_Uploader_backup_") and x.endswith(".zip"))
        except Exception:
            continue
        for x in olds[:-7]:                                   # aakhri 7 backup rakho
            try:
                os.remove(os.path.join(dd, x))
            except Exception:
                pass
    save_settings({"backup_last": time.time()})
    log(T(f"[Backup] Saved {n} files → " + "  +  ".join(outs), f"[Backup] {n} files save → " + "  +  ".join(outs)))
    return "\n".join(outs)


def restore_backup(zpath, log=print):
    """Backup .zip se sab wapas. Videos ke purane folders na milein to un ka record hata do (app dobara banayega)."""
    import zipfile
    with zipfile.ZipFile(zpath) as z:
        for m in z.namelist():
            if m.startswith(("/", "\\")) or ".." in m.replace("\\", "/").split("/") or m == "owner.key":
                continue
            z.extract(m, DATA_DIR)
    try:
        st = load_settings()
        pf = {k: v for k, v in (st.get("page_folders") or {}).items() if v and os.path.isdir(v)}
        upd = {"page_folders": pf}
        if st.get("media_root") and not os.path.isdir(st.get("media_root")):
            upd["media_root"] = ""
        save_settings(upd)
    except Exception:
        pass
    log(T("[Backup] Restored. Restart the app.", "[Backup] Restore ho gaya. App dobara kholein."))


def remove_account(acc_id, delete_profile=False):
    """ID hatao. Browser profile (PRO) wahi rehta hai — khaali row ban jati hai, nayi ID usi mein aayegi.
    Purani ID ki cookies/login alag rakh di jati hain (nayi ID mein purani login na aaye; Ctrl+Z par waps).
    delete_profile=True ho tabhi profile bhi khatam."""
    accs = load_accounts()
    out = []
    for a in accs:
        if a.get("id") != acc_id:
            out.append(a); continue
        prof = (a.get("profile") or "").strip()
        if prof and not a.get("empty"):
            src = _prof_session_path(prof)
            if os.path.isdir(src):
                try:
                    dst = os.path.join(SESSIONS_DIR, "_deleted", f"{os.path.basename(src)}__{_safe_fname(acc_id, 40)}")
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if os.path.exists(dst):
                        shutil.rmtree(dst, ignore_errors=True)
                    shutil.move(src, dst)
                except Exception:
                    pass
        if prof and not delete_profile:
            out.append(a if a.get("empty") else _empty_row(prof))   # profile ki line wahi, usi jagah
        elif prof and delete_profile:
            try:
                save_settings({"profiles": [x for x in profiles_list() if x != prof]})
            except Exception:
                pass
    save_accounts(out)


def restore_account(acc):
    """Delete ki hui ID waps (Ctrl+Z) — apni khaali profile line mein, login (cookies) samet."""
    accounts = load_accounts()
    if any(a.get("id") == acc.get("id") for a in accounts):
        return
    prof = (acc.get("profile") or "").strip()
    k = next((i for i, a in enumerate(accounts) if a.get("empty") and prof and a.get("profile") == prof), None)
    if k is not None:
        accounts[k] = acc
    else:
        accounts.append(acc)
        if prof and prof not in profiles_list():
            save_settings({"profiles": profiles_list() + [prof]})
    save_accounts(accounts)
    if prof:
        src = os.path.join(SESSIONS_DIR, "_deleted",
                           f"{os.path.basename(_prof_session_path(prof))}__{_safe_fname(acc.get('id', ''), 40)}")
        dst = _prof_session_path(prof)
        if os.path.isdir(src) and not os.path.exists(dst):
            try:
                shutil.move(src, dst)
            except Exception:
                pass


ACTIVE_FILE = os.path.join(DATA_DIR, "active_settings.json")
IX_USAGE_FILE = os.path.join(DATA_DIR, "ix_usage.json")


def _today_str():
    import datetime
    return datetime.date.today().isoformat()


def _ix_usage():
    u = _load(IX_USAGE_FILE, {})
    if u.get("date") != _today_str():
        u = {"date": _today_str(), "count": 0, "last_run": u.get("last_run", {})}
    u.setdefault("last_run", {})
    u.setdefault("count", 0)
    return u


def ix_remaining_today(max_per_day):
    return max(0, int(max_per_day) - _ix_usage().get("count", 0))


def ix_mark_open(acc_id):
    import time as _t
    u = _ix_usage()
    u["count"] = u.get("count", 0) + 1
    u["last_run"][acc_id] = _t.time()
    _save(IX_USAGE_FILE, u)


def ix_order_accounts(accounts):
    """Jo sab se pehle nahi chali / sab se purani — woh pehle (rotation)."""
    last = _ix_usage().get("last_run", {})
    return sorted(accounts, key=lambda a: last.get(a["id"], 0))


# ---------- Active: gandi posts pehchanne ke lafz + naam se gender ----------
UNSAFE_WORDS = ("nude", "nudity", "naked", "xxx", "porn", "18+", "onlyfans", "only fans", "sexy", "hot girl", "hot video",
                "bikini", "lingerie", "leaked", "mms", "boobs", "nsfw", "adult video", "erotic", "seduct", "bra ",
                "panty", "hookup", "escort", " sex ", "milf", "thirst trap", "viral video girl", "uncensored",
                "desi bhabhi", "bhabhi", "hot dance", "mujra")

_MALE_NAMES = set("""muhammad mohammad mohammed muhammed m syed sayed ali ahmad ahmed hassan hasan hussain husain usman umar omar
abdul abdullah bilal hamza zain zaid danish kashif imran irfan asif arif adnan faisal fahad farhan rizwan rehan rehman rahman
salman sohail suhail shahid shoaib tariq tahir talha waqas waseem wasim yasir yousaf yusuf zubair zeeshan junaid jawad kamran
khalid nadeem naveed nasir noman nouman qasim raza saad sajid saqib shahzad shakeel sharjeel shehzad sufyan taimoor taimur umair
uzair waleed walid adil akram altaf amir aamir anwar arsalan asad awais babar daniyal ehsan fawad haris haroon ibrahim ijaz ilyas
ishaq jamal javed khurram mansoor mubashir mudassar muneeb mustafa nabeel naeem obaid owais rashid rauf sami samiullah sarmad
shan sheraz tanveer usama yasin zafar zahid zia ghulam malik rana ch chaudhry chaudhary hafiz mian sheikh raja sardar
john james robert michael william david richard joseph thomas charles christopher daniel matthew anthony mark donald steven paul
andrew joshua kenneth kevin brian george timothy ronald edward jason jeffrey ryan jacob gary nicholas eric jonathan stephen larry
justin scott brandon benjamin samuel gregory alexander frank patrick raymond jack dennis jerry tyler aaron jose adam nathan henry
douglas zachary peter kyle ethan walter noah jeremy christian keith roger terry gerald harold sean austin carl arthur lawrence
dylan jesse jordan bryan billy joe bruce gabriel logan albert willie alan juan wayne elijah randy roy vincent ralph eugene russell
bobby mason philip louis mike chris dave steve tom tony jim bob bill rick matt josh nick alex ben sam jake luke liam lucas oliver
raj rahul amit vijay sanjay suresh ramesh rakesh manoj deepak ravi arjun rohit sachin sunil anil ajay akash vikas vivek
""".split())
_FEMALE_NAMES = set("""ayesha aisha fatima fatma zainab maryam mariam khadija sana sara sarah hina hira iqra amna aqsa asma
bushra farah fiza huma kiran laiba maira mahnoor mehwish nadia naila nimra noor nida rabia rida saba sadia saima samina sobia
sumaira sundas tayyaba uzma zara zoya anum alina aliza areeba arooj ayza dua eman emaan hafsa hania hareem javeria komal
kinza mahira mehak minahil momina nazia rimsha rubina sehrish shazia sidra sumbal tahira tooba urooj yasmin zubaida bibi begum
mary patricia jennifer linda elizabeth barbara susan jessica karen nancy lisa betty margaret sandra ashley kimberly emily donna
michelle carol amanda dorothy melissa deborah stephanie rebecca sharon laura cynthia kathleen amy angela shirley anna brenda
pamela emma nicole helen samantha katherine christine debra rachel carolyn janet catherine heather diane ruth julie olivia
joyce virginia victoria kelly lauren christina joan evelyn judith megan andrea cheryl hannah jacqueline martha gloria teresa
ann madison frances kathryn janice jean abigail alice judy sophia grace denise amber doris marilyn danielle beverly isabella
theresa diana natalie brittany charlotte marie kayla alexis lori jenny kate katie sophie mia ella chloe lily zoe ava
priya pooja neha anjali sunita kavita rekha meena deepika anita riya simran kaur
""".split())


def guess_gender(full_name):
    """Naam se andaza: 'male' / 'female' / '' (pakka nahi). Pakka na ho to friend request NAHI."""
    import re as _re
    toks = [t for t in _re.split(r"[^a-z]+", (full_name or "").lower()) if t]
    if not toks:
        return ""
    if any(t in ("bibi", "begum", "kaur", "khatoon", "bano", "parveen", "sultana") for t in toks):
        return "female"
    first = toks[0]
    if first in ("muhammad", "mohammad", "m", "syed", "malik", "rana", "ch", "hafiz", "mian", "raja", "sardar", "sheikh") and len(toks) > 1:
        return "male" if toks[1] not in _FEMALE_NAMES else "female"
    if first in _FEMALE_NAMES:
        return "female"
    if first in _MALE_NAMES:
        return "male"
    return ""


def load_active_settings():
    return _load(ACTIVE_FILE, {})


def save_active_settings(s):
    _save(ACTIVE_FILE, s)


def load_settings():
    return _load(SETTINGS_FILE, {"browser": "fbbrowser", "browser_path": "",
                                 "use_ixbrowser": False, "ix_max_per_day": 10,
                                 "ix_limit_on": False, "daily_auto": False,
                                 "daily_time": "20:00", "daily_kind": "reel",
                                 "daily_threads": 5, "autostart": False,
                                 "daily_active": False, "daily_active_time": "10:00",
                                 "language": "en", "captcha_key": "",
                                 "local_ocr": True, "api_keys": [], "api_port": 8700,
                                 "tg_token": "", "tg_chat": "", "tunnel_on": False,
                                 "captcha_compat80": False, "ld_console_path": "",
                                 "ldw_folder": "", "ldw_page": "", "ldw_action": "reel",
                                 "ai_key": "", "ai_model": "llama-3.1-8b-instant",
                                 "ai_base": "https://api.groq.com/openai/v1"})


def save_settings(s):
    cur = _load(SETTINGS_FILE, {})
    if isinstance(cur, dict):
        cur.update(s)
        s = cur
    _save(SETTINGS_FILE, s)


# ---------- Per-page limit (kitni videos aik run mein) ----------
def load_page_settings():
    return _load(PAGE_SETTINGS_FILE, {})


def get_page_limit(page_name):
    """0 ka matlab koi limit nahi."""
    try:
        return int(load_page_settings().get(page_name.strip(), {}).get("max_per_run", 0))
    except Exception:
        return 0


def set_page_limit(page_name, n):
    data = load_page_settings()
    data.setdefault(page_name.strip(), {})["max_per_run"] = int(n)
    _save(PAGE_SETTINGS_FILE, data)


def get_page_daily_limit(page_name):
    """Is page par roz max kitni videos (0 = unlimited)."""
    try:
        return int(load_page_settings().get(page_name.strip(), {}).get("daily_limit", 0))
    except Exception:
        return 0


def set_page_daily_limit(page_name, n):
    data = load_page_settings()
    data.setdefault(page_name.strip(), {})["daily_limit"] = int(n)
    _save(PAGE_SETTINGS_FILE, data)


PAGE_DAILY_FILE = os.path.join(DATA_DIR, "page_daily.json")


def _page_daily():
    d = _load(PAGE_DAILY_FILE, {})
    if d.get("date") != _today_str():
        d = {"date": _today_str(), "counts": {}}
    d.setdefault("counts", {})
    return d


def page_posted_today(page_name):
    return int(_page_daily().get("counts", {}).get(page_name.strip(), 0))


def inc_page_posted(page_name):
    d = _page_daily()
    d["counts"][page_name.strip()] = d["counts"].get(page_name.strip(), 0) + 1
    _save(PAGE_DAILY_FILE, d)


def page_daily_remaining(page_name):
    limit = get_page_daily_limit(page_name)
    if limit <= 0:
        return 10 ** 9
    return max(0, limit - page_posted_today(page_name))


# ---------- History (per page + per id) ----------
PAGE_HISTORY_FILE = os.path.join(DATA_DIR, "page_history.json")
ID_HISTORY_FILE = os.path.join(DATA_DIR, "id_history.json")


def _now_str():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ============================================================
# LICENSE (malik = Danish). Key har PC ki Machine ID se bandhi, RSA se signed — sirf malik bana sakta hai.
# Cancel (revoke) list GitHub par: koi key cancel ho to us PC par app band.
# ============================================================
LIC_N = int("23865847406916263419611540106437989866924156495821584680249183874285501448269043955563420687110555944714907474639275490018179532216331020459998737893362850467263349748894376167727566575465505139937693164376448891836031126700850106402320369894294254743875140102179023762571758946399923157544232251435063575188716620452289053160152925418619627195280136537747202619582541205148866147974037044104671227314820883778912596218830637055091416954478342377550898632660484191460876810133026582382692986622842677916970364468474883891069781537105864157956727632285337385114605455818382743466460444022248926201114937855738122253861")
LIC_E = 65537
LIC_REVOKE_URL = "https://raw.githubusercontent.com/kashif55505/my-apps/main/facebook-uploader/licenses_revoked.json"
LIC_REVOKE_API = "repos/kashif55505/my-apps/contents/facebook-uploader/licenses_revoked.json"
_LIC = {"ok": None, "owner": False, "info": {}, "why": ""}


def machine_id():
    import hashlib
    raw = ""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                           winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0))
        raw = winreg.QueryValueEx(k, "MachineGuid")[0]
    except Exception:
        import uuid
        raw = str(uuid.getnode())
    h = hashlib.sha256(("DK|" + raw + "|" + os.environ.get("COMPUTERNAME", "")).encode()).hexdigest().upper()[:16]
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def _b64u(b):
    import base64
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64u_dec(s_):
    import base64
    return base64.urlsafe_b64decode(s_ + "=" * (-len(s_) % 4))


def _lic_hash(payload_b):
    import hashlib
    return int.from_bytes(hashlib.sha256(payload_b).digest(), "big")


def owner_key_path():
    return os.path.join(DATA_DIR, "owner.key")


def owner_key():
    try:
        k = json.load(open(owner_key_path(), encoding="utf-8"))
        if int(k["n"]) == LIC_N:
            return k
    except Exception:
        pass
    return None


def owner_key_import(path):
    k = json.load(open(path, encoding="utf-8"))
    if int(k["n"]) != LIC_N:
        raise ValueError("This is not the owner key of this app.")
    os.makedirs(DATA_DIR, exist_ok=True)
    shutil.copy2(path, owner_key_path())
    return True


def make_license(name, mid, days=0):
    """Sirf malik: student ke naam + Machine ID se key."""
    import secrets
    k = owner_key()
    if not k:
        raise RuntimeError("Owner key missing")
    exp = time.strftime("%Y-%m-%d", time.localtime(time.time() + days * 86400)) if days else ""
    pl = {"m": mid.strip().upper(), "n": name.strip(), "e": exp, "k": secrets.token_hex(4)}
    pb = json.dumps(pl, separators=(",", ":")).encode()
    sig = pow(_lic_hash(pb), int(k["d"]), LIC_N)
    key = "DK1." + _b64u(pb) + "." + _b64u(sig.to_bytes((LIC_N.bit_length() + 7) // 8, "big"))
    return key, pl


def parse_license(key):
    """Key sahi hai? -> payload dict, warna None."""
    try:
        key = "".join((key or "").split())
        tag, p, sg = key.split(".")
        if tag != "DK1":
            return None
        pb = _b64u_dec(p)
        sig = int.from_bytes(_b64u_dec(sg), "big")
        if pow(sig, LIC_E, LIC_N) != _lic_hash(pb) % LIC_N:
            return None
        return json.loads(pb.decode())
    except Exception:
        return None


def lic_revoked_list(force=False):
    cache = os.path.join(DATA_DIR, "lic_revoked_cache.json")
    try:
        c = json.load(open(cache, encoding="utf-8"))
    except Exception:
        c = {"t": 0, "ids": []}
    if force or time.time() - c.get("t", 0) > 3 * 3600:
        try:
            import urllib.request
            r = urllib.request.urlopen(LIC_REVOKE_URL + f"?t={int(time.time())}", timeout=15)
            j = json.loads(r.read().decode())
            c = {"t": time.time(), "ids": list(j.get("revoked", []))}
            json.dump(c, open(cache, "w", encoding="utf-8"))
        except Exception:
            pass
    return set(c.get("ids", []))


def license_check(force=False):
    """_LIC bharo: owner? license sahi? (machine, expiry, cancel)."""
    if not owner_key():
        for cand in (os.path.join(os.path.expanduser("~"), "Downloads", "DK_owner.key"),
                     os.path.join(os.path.expanduser("~"), "Desktop", "DK_owner.key")):
            try:
                if os.path.isfile(cand):
                    owner_key_import(cand)
                    break
            except Exception:
                pass
    if owner_key():
        _LIC.update(ok=True, owner=True, info={"n": "Owner"}, why="")
        return _LIC
    key = load_settings().get("license_key", "")
    pl = parse_license(key)
    why = ""
    if not key:
        why = T("No license key.", "License key nahi hai.")
    elif not pl:
        why = T("License key is not valid.", "License key ghalat hai.")
    elif pl.get("m") != machine_id():
        why = T("This key belongs to another computer.", "Ye key kisi aur computer ki hai.")
    elif pl.get("e") and time.strftime("%Y-%m-%d") > pl["e"]:
        why = T(f"License expired on {pl['e']}.", f"License {pl['e']} ko khatam ho gaya.")
    elif pl.get("k") in lic_revoked_list(force):
        why = T("This license was cancelled by the owner.", "Ye license malik ne cancel kar diya hai.")
    _LIC.update(ok=not why, owner=False, info=pl or {}, why=why)
    return _LIC


def license_ok():
    if _LIC["ok"] is None:
        license_check()
    return bool(_LIC["ok"])


def lic_issued_path():
    return os.path.join(DATA_DIR, "licenses_issued.json")


def lic_issued_load():
    try:
        return json.load(open(lic_issued_path(), encoding="utf-8"))
    except Exception:
        return []


def lic_issued_save(lst):
    json.dump(lst, open(lic_issued_path(), "w", encoding="utf-8"), indent=1)


def lic_push_revoked(ids, gh_token):
    """Cancel list GitHub par likho (malik ka GitHub token)."""
    import urllib.request, base64
    hdr = {"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json",
           "User-Agent": "DK-Uploader"}
    url = "https://api.github.com/" + LIC_REVOKE_API
    sha = None
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=20)
        sha = json.loads(r.read().decode()).get("sha")
    except Exception:
        pass
    body = {"message": "Update revoked licenses",
            "content": base64.b64encode(json.dumps({"revoked": sorted(set(ids))}, indent=1).encode()).decode()}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=dict(hdr, **{"Content-Type": "application/json"}),
                                 method="PUT")
    urllib.request.urlopen(req, timeout=30).read()
    return True


# ---------- POST LOG (Logs Viewer) + PAGE STATS (Page Manager) ----------
_PLOG_LOCK = threading.Lock()


def _plog_path():
    return os.path.join(DATA_DIR, "post_log.json")


def post_log_load():
    try:
        return json.load(open(_plog_path(), encoding="utf-8"))
    except Exception:
        return []


def acc_number(acc_id):
    for i, a in enumerate(load_accounts(), 1):
        if a.get("id") == acc_id:
            return i
    return ""


def acc_city(acc_id):
    """'New York, US' jaisa (Bob jaisa)."""
    a = get_account(acc_id) or {}
    ii = a.get("ip_info") or {}
    city, cc = ii.get("city") or "", ii.get("countryCode") or ""
    if city and cc:
        return f"{city}, {cc}"
    return city or cc or ""


def count_unposted(page, paths):
    """Folder mein kitni videos abhi post nahi hui (Logs Viewer ka 'Files')."""
    n = 0
    for pth in paths or []:
        try:
            if os.path.exists(pth) and not is_uploaded(page, file_hash(pth)):
                n += 1
        except Exception:
            pass
    return n


def parse_count(tok):
    """'1.2K' -> 1200, '3,456' -> 3456, '2M' -> 2000000."""
    import re as _re
    t = str(tok or "").strip().replace(",", "").replace(" ", "")
    m = _re.match(r"^(\d+(?:\.\d+)?)([KkMmBb]?)$", t)
    if not m:
        return None
    v = float(m.group(1))
    mul = {"k": 1e3, "m": 1e6, "b": 1e9}.get(m.group(2).lower(), 1)
    return int(round(v * mul))


def page_metric(text, labels):
    """Dashboard ke text mein label ke paas wala number (jaise 'Reach\n12.3K')."""
    import re as _re
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    num_re = _re.compile(r"^[\d.,]+\s*[KkMmBb]?$")
    for lab in labels:
        ll = lab.lower()
        for i, l in enumerate(lines):
            lo = l.lower()
            if lo == ll or lo.startswith(ll + " ") or lo.startswith(ll + ":"):
                m = _re.search(r"([\d.,]+\s*[KkMmBb]?)\s*$", l[len(lab):])
                if m and parse_count(m.group(1)) is not None:
                    return parse_count(m.group(1))
                for j in list(range(i + 1, min(i + 4, len(lines)))) + list(range(max(0, i - 2), i)):
                    if num_re.match(lines[j]):
                        v = parse_count(lines[j])
                        if v is not None:
                            return v
    return None


CUR_BATCH = {"id": ""}
BUSY_ACCS = set()          # jin IDs ka browser abhi posting mein laga hai (schedule inhein dobara na khole)
SCHED_STARTING = {}        # acc_id -> kab schedule ne chalaya (dobara na chale)


def new_log_batch(prefix="B"):
    """Har START = naya run (batch). Logs Viewer mein dropdown se chuna ja sakta hai."""
    import datetime as _dt
    CUR_BATCH["id"] = f"{prefix}-" + _dt.datetime.now().strftime("%Y-%m-%d-%H-%M-%S-%f")
    CUR_BATCH["parent"] = ""
    return CUR_BATCH["id"]


def post_log_add(page, ok, posted="", files="", err="", acc_id="", via="", city="", activity="", batch=None, acc_no=None):
    """Har run (batch) mein har page ki EK line — har post par wahi line update hoti hai (Posted 2|3 -> 3|3)."""
    try:
        if batch is None:
            batch = CUR_BATCH.get("id") or ""
            if not batch:
                batch = new_log_batch("A" if via == "API" else "B")
        if not activity:
            activity = "Post (API)" if via == "API" else "Post"
        if acc_no is None:
            acc_no = acc_number(acc_id) if acc_id else ""
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with _PLOG_LOCK:
            lst = post_log_load()
            prev = None
            for k, x in enumerate(lst[:400]):
                if x.get("batch") == batch and x.get("page") == page and str(x.get("acc", "")) == str(acc_no) \
                        and x.get("via") == via:
                    prev = lst.pop(k)
                    break
            e = {"id": f"{batch}|{acc_no}|{page}|{via}", "batch": batch, "parent": CUR_BATCH.get("parent", "") if batch == CUR_BATCH.get("id") else "",
                 "acc_id": acc_id or "", "t": now, "acc": acc_no, "page": page,
                 "ip": city or (acc_city(acc_id) if acc_id else ""), "ok": bool(ok), "posted": posted,
                 "files": files, "err": str(err or "")[:200], "via": via, "activity": activity,
                 "n_ok": (prev or {}).get("n_ok", 0) + (1 if ok else 0),
                 "n_fail": (prev or {}).get("n_fail", 0) + (0 if ok else 1)}
            if prev:
                e["start"] = prev.get("start", prev.get("t"))
                if ok and not err and prev.get("err"):
                    e["err"] = prev["err"]            # pehle wali galti dikhti rahe
                e["ok"] = e["n_ok"] > 0
            else:
                e["start"] = now
            lst.insert(0, e)
            json.dump(lst[:5000], open(_plog_path(), "w", encoding="utf-8"))
    except Exception:
        pass


_PSTAT_LOCK = threading.Lock()


def _pstat_path():
    return os.path.join(DATA_DIR, "page_stats.json")


def page_stats_load():
    try:
        return json.load(open(_pstat_path(), encoding="utf-8"))
    except Exception:
        return {}


def page_stats_set(name, **kw):
    """Page ka data (followers / reach / posts / monetization / status). Key = page ka naam."""
    if not name:
        return
    with _PSTAT_LOCK:
        d = page_stats_load()
        cur = d.setdefault(name, {})
        cur.update({k: v for k, v in kw.items() if v not in (None, "")})
        cur["updated"] = time.strftime("%Y-%m-%d")
        json.dump(d, open(_pstat_path(), "w", encoding="utf-8"))


def short_num(n):
    try:
        n = float(n)
    except Exception:
        return str(n or "")
    for div, suf in ((1e6, "M"), (1e3, "K")):
        if n >= div:
            v = n / div
            return (f"{v:.1f}".rstrip("0").rstrip(".")) + suf
    return str(int(n))


def short_status(flags_text):
    """Lamba status -> chhota: 'Good' ya asal masla (jaise 'Recommendation suspended')."""
    t = (flags_text or "").lower()
    if not t or t.startswith("ok") or "good" in t:
        return "Good"
    if "not recommended" in t or "recommend" in t:
        return "Recommendation suspended"
    for k, lab in (("verify", "Verify required"), ("restricted", "Restricted"), ("copyright", "Copyright issue"),
                   ("violat", "Violation"), ("flagged", "Flagged"), ("unpublished", "Unpublished"),
                   ("at risk", "At risk"), ("not eligible", "Not eligible")):
        if k in t:
            return lab
    return "Unknown" if "unknown" in t else flags_text[:40]


def short_monet(money_text):
    """Sirf 'Stars setup' / 'CM setup' / 'Unlock CM' (jo mile)."""
    t = (money_text or "").lower()
    out = []
    if "star" in t:
        out.append("Stars setup")
    if "content monetization" in t or "in-stream" in t or "reels ads" in t or " cm " in f" {t} ":
        out.append("Unlock CM" if ("unlock" in t or "not yet" in t or "requirement" in t) else "CM setup")
    return ", ".join(out)


def api_page_stats(pid, page):
    """API se followers / reach (28 din) / posts — Page Manager ke liye."""
    tok = page.get("token")
    if not tok:
        return {}
    out = {}
    try:
        j = graph_get(pid, tok, fields="followers_count,fan_count")
        out["followers"] = j.get("followers_count") or j.get("fan_count") or 0
    except Exception:
        pass
    try:
        j = graph_get(f"{pid}/insights", tok, metric="page_impressions_unique", period="days_28")
        vals = ((j.get("data") or [{}])[0].get("values") or [])
        if vals:
            out["reach"] = vals[-1].get("value", 0)
    except Exception:
        pass
    try:
        j = graph_get(f"{pid}/insights", tok, metric="page_post_engagements", period="days_28")
        vals = ((j.get("data") or [{}])[0].get("values") or [])
        if vals:
            out["engage"] = vals[-1].get("value", 0)
    except Exception:
        pass
    try:
        j = graph_get(f"{pid}/published_posts", tok, summary="total_count", limit=1)
        out["posts"] = (j.get("summary") or {}).get("total_count")
    except Exception:
        pass
    if out:
        page_stats_set(page.get("name", pid), page_id=pid, owner=page.get("owner", ""),
                       **{k: v for k, v in out.items() if v is not None})
    return out


def add_page_history(page_name, video, status, issue=""):
    d = _load(PAGE_HISTORY_FILE, {})
    d.setdefault(page_name.strip(), []).append(
        {"time": _now_str(), "video": os.path.basename(str(video)), "status": status, "issue": issue})
    _save(PAGE_HISTORY_FILE, d)


def get_page_history(page_name):
    return _load(PAGE_HISTORY_FILE, {}).get(page_name.strip(), [])


def all_page_history():
    return _load(PAGE_HISTORY_FILE, {})


_ID_RUN = {"id": "", "label": ""}


def id_hist_new_run(label="Login"):
    """Naya 'run' (Login / Posting / Active dabane par) — ID History mein har run alag chuna ja sakta hai."""
    import datetime as _dt
    now = _dt.datetime.now()
    _ID_RUN["id"] = now.strftime("%Y%m%d%H%M%S%f")
    _ID_RUN["label"] = f"{label}  {now.strftime('%Y-%m-%d  %I:%M %p')}"
    return _ID_RUN["id"]


def _id_result(event):
    """Purane event naam -> sirf 3 nateeje: OK / All done / Error."""
    ev = str(event or "").strip().lower()
    if ev == "all done":
        return "All done"
    if any(w in ev for w in ("fail", "error", "suspend", "checkpoint", "die", "not done", "wrong", "disabled")):
        return "Error"
    return "OK"


def add_id_history(acc_id, event, issue=""):
    """ID History — har run mein har ID ki SIRF EK line: aakhri nateeja (OK / All done / Error + wajah)
    aur us waqt ki ID ki haalat (IP, location, status...). Koshishon ki ginti nahi likhi jati."""
    if not _ID_RUN["id"]:
        id_hist_new_run("Run")
    res = "OK" if event is None else _id_result(event)
    a = get_account(acc_id) or {}
    ii = a.get("ip_info") or {}
    snap = {"name": "" if a.get("_noname") else a.get("name", ""), "email": a.get("email", ""),
            "ip": ", ".join(x for x in (ii.get("city", ""), ii.get("countryCode", "")) if x),
            "primary_loc": a.get("primary_loc", ""), "created": a.get("created", ""), "status": a.get("status", ""),
            "group": a.get("group", ""), "country": a.get("country", ""), "dob": a.get("dob", ""),
            "gender": a.get("gender", ""), "uid": a.get("uid", ""),
            "vpn": str(a.get("proxy", ""))[3:] if str(a.get("proxy", "")).lower().startswith("wg:") else ""}
    with _ACC_LOCK:
        d = _load(ID_HISTORY_FILE, {})
        lst = d.setdefault(acc_id, [])
        rec = next((r for r in reversed(lst) if r.get("run") == _ID_RUN["id"]), None)
        if rec is None:
            rec = {"run": _ID_RUN["id"], "run_label": _ID_RUN["label"]}
            lst.append(rec)
        prev = rec.get("result", "")
        # "All done" ke baad ek aur "OK" aaye to "All done" hi rahe
        if not (prev == "All done" and res == "OK"):
            rec["result"] = res
            rec["issue"] = issue if res == "Error" else ""
        rec["event"] = rec["result"]
        rec["time"] = _now_str()
        rec.update(snap)
        if len(lst) > 300:
            del lst[:-300]
        _save(ID_HISTORY_FILE, d)


def all_id_history():
    return _load(ID_HISTORY_FILE, {})


def get_page_gap(page_name):
    """Do posts ke beech gap, SECONDS mein. 0 = default (random 40-90s)."""
    try:
        return int(load_page_settings().get(page_name.strip(), {}).get("gap_seconds", 0))
    except Exception:
        return 0


def set_page_gap(page_name, seconds):
    data = load_page_settings()
    data.setdefault(page_name.strip(), {})["gap_seconds"] = int(seconds)
    _save(PAGE_SETTINGS_FILE, data)


# ---------- Duplicate detection (file content ka hash) ----------
def file_hash(path):
    """Tez hash: file size + pehle 1MB. Same file = same hash."""
    import hashlib
    h = hashlib.md5()
    try:
        size = os.path.getsize(path)
        h.update(str(size).encode())
        with open(path, "rb") as f:
            h.update(f.read(1024 * 1024))
        return h.hexdigest()
    except Exception:
        return None


def load_uploaded():
    return _load(UPLOADED_FILE, {})


def is_uploaded(page_name, fhash):
    return fhash in load_uploaded().get(page_name.strip(), [])


def mark_uploaded(page_name, fhash):
    data = load_uploaded()
    lst = data.setdefault(page_name.strip(), [])
    if fhash not in lst:
        lst.append(fhash)
    _save(UPLOADED_FILE, data)


def clear_uploaded(page_name):
    data = load_uploaded()
    data[page_name.strip()] = []
    _save(UPLOADED_FILE, data)


def ensure_runtime(log=print):
    """Pehli dafa Playwright + Chromium khud install karein. Return True agar tayyar."""
    global sync_playwright, PWTimeout, PLAYWRIGHT_OK
    # .exe mode mein sab bundled hota hai — install ki zaroorat nahi
    if getattr(sys, "frozen", False):
        return PLAYWRIGHT_OK
    _s = load_settings()
    use_ix = bool(_s.get("use_ixbrowser") or _s.get("browser") == "ixbrowser")
    try:
        if not PLAYWRIGHT_OK:
            log(T("First-time setup: installing Playwright... (please wait)", "Pehli dafa setup: Playwright install ho raha hai... (thoda intezaar)"))
            _run([sys.executable, "-m", "pip", "install", "playwright"])
            mod = importlib.import_module("playwright.sync_api")
            sync_playwright = mod.sync_playwright
            PWTimeout = mod.TimeoutError
            PLAYWRIGHT_OK = True
            log(T("Playwright installed.", "Playwright install ho gaya."))
        _ensure_dirs()
        if use_ix:
            # ixBrowser mode: uska API package chahiye; Chromium download ki zaroorat nahi
            try:
                importlib.import_module("ixbrowser_local_api")
            except Exception:
                log(T("First-time setup: installing ixBrowser API package...", "Pehli dafa setup: ixBrowser API package install ho raha hai..."))
                _run([sys.executable, "-m", "pip", "install", "ixbrowser-local-api"])
                log(T("ixBrowser API ready.", "ixBrowser API tayyar."))
        else:
            marker = os.path.join(DATA_DIR, ".chromium_ok")
            if not os.path.exists(marker):
                log(T("First-time setup: downloading Chromium browser... (one time, takes a while)", "Pehli dafa setup: Chromium browser download ho raha hai... (1 dafa, time lagega)"))
                _run([sys.executable, "-m", "playwright", "install", "chromium"])
                with open(marker, "w") as f:
                    f.write("ok")
                log(T("Chromium ready. It will run directly from now on.", "Chromium tayyar. Ab aage se seedha chalega."))
        return True
    except Exception as e:
        log(T(f"Setup problem: {e}", f"Setup mein masla: {e}"))
        log(T("If it gets stuck, run once: pip install playwright  &&  python -m playwright install chromium", "Agar ruk jaye to aik dafa khud chalayein: pip install playwright  &&  python -m playwright install chromium"))
        return False


def profile_of(acc_id):
    try:
        a = get_account(acc_id) or {}
        return (a.get("profile") or "").strip()
    except Exception:
        return ""


def session_dir_for(acc_id):
    _ensure_dirs()
    prof = profile_of(acc_id)
    if not prof:
        # profile nahi -> khud do (table mein nazar aaye). Purana session folder sath le jao (login na tootay)
        try:
            profiles_auto_assign([acc_id])
            prof = profile_of(acc_id)
            if prof:
                old = os.path.join(SESSIONS_DIR, "".join(c if c.isalnum() else "_" for c in acc_id))
                new = os.path.join(SESSIONS_DIR, "".join(c if c.isalnum() else "_" for c in "profile_" + prof))
                if os.path.isdir(old) and not os.path.exists(new):
                    os.rename(old, new)
                try:
                    APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
                except Exception:
                    pass
        except Exception:
            pass
    key = ("profile_" + prof) if prof else acc_id     # browser profile (Bob Prime ke LD jaisa)
    safe = "".join(c if c.isalnum() else "_" for c in key)
    path = os.path.join(SESSIONS_DIR, safe)
    os.makedirs(path, exist_ok=True)
    return path


def load_hashtags():
    return _load(HASHTAGS_FILE, {})


def save_hashtags(mapping):
    _save(HASHTAGS_FILE, mapping)


def get_hashtags_for_page(page_name):
    return load_hashtags().get(page_name.strip(), "")


def set_hashtags_for_page(page_name, text):
    mapping = load_hashtags()
    mapping[page_name.strip()] = text.strip()
    save_hashtags(mapping)


# ============================================================
# AUTOMATION (Playwright)
# ============================================================
FB_HOME = "https://www.facebook.com/"

# ===================== Language =====================
_LANG = "en"   # "en" (default) ya "ur" (roman urdu)


def T(en, ur):
    """English default; Roman Urdu tab jab language 'ur' ho."""
    return en if _LANG == "en" else ur


def apply_language():
    global _LANG
    try:
        _LANG = load_settings().get("language", "en")
    except Exception:
        _LANG = "en"


def gen_api_key():
    import secrets
    return "fbu_" + secrets.token_hex(16)


def get_api_keys():
    return load_settings().get("api_keys", [])


def add_api_key():
    s = load_settings()
    keys = s.get("api_keys", [])
    k = gen_api_key()
    keys.append(k)
    s["api_keys"] = keys
    save_settings(s)
    return k


def remove_api_key(k):
    s = load_settings()
    s["api_keys"] = [x for x in s.get("api_keys", []) if x != k]
    save_settings(s)


def _configure_tesseract():
    """Tesseract exe ko dhoondo: PATH, bundled folder, ya standard install path."""
    try:
        import pytesseract
    except Exception:
        return False
    import shutil as _sh
    candidates = []
    # bundled (exe ke paas tesseract\ folder)
    base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    candidates.append(os.path.join(base, "tesseract", "tesseract.exe"))
    candidates.append(os.path.join(base, "tesseract.exe"))
    # standard Windows installs
    candidates.append(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    candidates.append(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe")
    found = _sh.which("tesseract")
    if found:
        return True
    for c in candidates:
        if os.path.exists(c):
            pytesseract.pytesseract.tesseract_cmd = c
            return True
    return False


def _ocr_bytes(png_bytes):
    """Standalone OCR (API server ke liye) — Automation ke bina."""
    try:
        from PIL import Image, ImageOps, ImageFilter
        import io, re
        import pytesseract
    except Exception:
        return ""
    _configure_tesseract()
    try:
        img = Image.open(io.BytesIO(png_bytes)).convert("L")
        w, h = img.size
        img = img.resize((w * 3, h * 3), Image.LANCZOS)
        img = ImageOps.autocontrast(img)
        img = img.point(lambda p: 0 if p < 110 else 255)
        img = img.filter(ImageFilter.MedianFilter(size=3))
        cfg = "--psm 7 -c tessedit_char_whitelist=ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz0123456789"
        raw = pytesseract.image_to_string(img, config=cfg)
        return re.sub(r"[^A-Za-z0-9]", "", raw).strip()
    except Exception:
        return ""


TWOCAP_JOBS = {}   # 2captcha-compatible job results


def start_api_server(log=print):
    """Local HTTP API: POST /solve  (header X-API-Key, body = image bytes ya base64)
    -> JSON {status, text}. Taake ye OCR doosre software bhi use kar sakein."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json as _json
    import base64

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            body = _json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _auth(self):
            return self.headers.get("X-API-Key", "") in get_api_keys()

        def _text(self, s):
            body = s.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        # ---- 2captcha-compatible (in.php / res.php) ----
        def _twocaptcha_in(self, qs, formbody):
            import urllib.parse, base64
            p = urllib.parse.parse_qs(qs)
            fb = urllib.parse.parse_qs(formbody) if formbody else {}
            def g(k, d=""):
                return (fb.get(k, p.get(k, [d])) or [d])[0]
            key = g("key")
            if key not in get_api_keys():
                self._text("ERROR_WRONG_USER_KEY"); return
            b64 = g("body")
            if not b64:
                self._text("ERROR_ZERO_CAPTCHA_FILESIZE"); return
            try:
                raw = base64.b64decode(b64)
            except Exception:
                self._text("ERROR_ZERO_CAPTCHA_FILESIZE"); return
            text = _ocr_bytes(raw)
            import time as _t, random as _r
            cid = str(int(_t.time() * 1000) + _r.randint(0, 999))
            TWOCAP_JOBS[cid] = text or ""
            if g("json") == "1":
                self._send(200, {"status": 1, "request": cid})
            else:
                self._text(f"OK|{cid}")

        def _twocaptcha_res(self, qs):
            import urllib.parse
            p = urllib.parse.parse_qs(qs)
            def g(k, d=""):
                return (p.get(k, [d]) or [d])[0]
            key = g("key")
            if key not in get_api_keys():
                self._text("ERROR_WRONG_USER_KEY"); return
            cid = g("id")
            txt = TWOCAP_JOBS.get(cid)
            if txt is None:
                self._text("ERROR_NO_SUCH_CAPCHA_ID"); return
            if txt == "":
                self._text("ERROR_CAPTCHA_UNSOLVABLE"); return
            if g("json") == "1":
                self._send(200, {"status": 1, "request": txt})
            else:
                self._text(f"OK|{txt}")

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            qs = self.path.split("?", 1)[1] if "?" in self.path else ""
            if path.endswith("/in.php"):
                self._twocaptcha_in(qs, "")
                return
            if path.endswith("/res.php"):
                self._twocaptcha_res(qs)
                return
            if self.path.startswith("/ping"):
                self._send(200, {"status": "ok", "service": "fbuploader"})
                return
            if not self._auth():
                self._send(401, {"status": "error", "error": "invalid api key"})
                return
            app = globals().get("APP_INSTANCE")
            if self.path.startswith("/accounts"):
                self._send(200, {"status": "ok", "accounts": app.api_list_accounts() if app else []})
            elif self.path.startswith("/status"):
                self._send(200, {"status": "ok", "data": app.api_status() if app else {}})
            elif self.path.startswith("/log"):
                self._send(200, {"status": "ok", "log": app.api_log() if app else []})
            else:
                self._send(404, {"status": "error", "error": "not found"})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            qs = self.path.split("?", 1)[1] if "?" in self.path else ""
            # 2captcha-compatible POST (Bomb Prime etc.)
            if path.endswith("/in.php"):
                ln = int(self.headers.get("Content-Length", "0"))
                formbody = self.rfile.read(ln).decode("utf-8", "ignore") if ln else ""
                self._twocaptcha_in(qs, formbody)
                return
            if path.endswith("/res.php"):
                self._twocaptcha_res(qs)
                return

            if not self._auth():
                self._send(401, {"status": "error", "error": "invalid api key"})
                return
            try:
                ln = int(self.headers.get("Content-Length", "0"))
                data = self.rfile.read(ln)
                ctype = self.headers.get("Content-Type", "")
                app = globals().get("APP_INSTANCE")

                # OCR solve
                if self.path.startswith("/solve"):
                    if "json" in ctype:
                        obj = _json.loads(data.decode())
                        raw = base64.b64decode(obj.get("image", "").split(",")[-1])
                    else:
                        try:
                            raw = base64.b64decode(data)
                        except Exception:
                            raw = data
                    text = _ocr_bytes(raw)
                    self._send(200, {"status": "ok" if text else "empty", "text": text})
                    return

                body = {}
                if data:
                    try:
                        body = _json.loads(data.decode())
                    except Exception:
                        body = {}

                if self.path.startswith("/post"):
                    ids = body.get("ids", [])
                    kind = body.get("kind", "reel")
                    threads = int(body.get("threads", 5) or 5)
                    r = app.api_start_post(ids, kind, threads) if app else {"ok": False}
                    self._send(200, {"status": "ok", "result": r})
                elif self.path.startswith("/active"):
                    ids = body.get("ids", [])
                    threads = int(body.get("threads", 5) or 5)
                    r = app.api_start_active(ids, threads) if app else {"ok": False}
                    self._send(200, {"status": "ok", "result": r})
                elif self.path.startswith("/stop"):
                    if app:
                        app.api_stop()
                    self._send(200, {"status": "ok"})
                else:
                    self._send(404, {"status": "error", "error": "not found"})
            except Exception as e:
                self._send(400, {"status": "error", "error": str(e)})

    def run():
        try:
            port = int(load_settings().get("api_port", 8700))
        except Exception:
            port = 8700
        try:
            # 0.0.0.0 = same-WiFi phone bhi PC ke IP se connect kar sake (API key se protected)
            srv = ThreadingHTTPServer(("0.0.0.0", port), H)
            ip = "127.0.0.1"
            try:
                import socket
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close()
            except Exception:
                pass
            log(T(f"API server running. Phone (same WiFi): http://{ip}:{port}",
                  f"API server chal raha hai. Phone (same WiFi): http://{ip}:{port}"))
            srv.serve_forever()
        except Exception as e:
            log(f"API server error: {e}")

    def run80():
        # Port 80 par bhi 2captcha-compatible (Bomb Prime -> hosts file -> 2captcha.com)
        try:
            srv80 = ThreadingHTTPServer(("0.0.0.0", 80), H)
            log(T("2captcha-compatible server on port 80 (for Bomb Prime via hosts file).",
                  "2captcha-compatible server port 80 par (Bomb Prime ke liye, hosts file se)."))
            srv80.serve_forever()
        except Exception as e:
            log(T(f"Port 80 bind failed ({e}). Run the app as administrator for Bomb Prime captcha.",
                  f"Port 80 nahi mila ({e}). Bomb Prime captcha ke liye app ko administrator se chalayein."))

    threading.Thread(target=run, daemon=True).start()
    if load_settings().get("captcha_compat80"):
        threading.Thread(target=run80, daemon=True).start()


# ===================== LDPlayer (Android emulator) control =====================
class LD:
    """LDPlayer instances ko control karta hai (ldconsole + adb ke zariye).
    Har account aik LD instance (index) par kaam kar sakta hai."""

    FB_PKG = "com.facebook.katana"
    FB_LITE_PKG = "com.facebook.lite"

    @staticmethod
    def find_console():
        import shutil as _sh
        for name in ("ldconsole", "dnconsole"):
            w = _sh.which(name)
            if w:
                return w
        cands = [
            r"C:\LDPlayer\LDPlayer9\ldconsole.exe",
            r"C:\LDPlayer\LDPlayer64\ldconsole.exe",
            r"C:\LDPlayer\LDPlayer4.0\ldconsole.exe",
            r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\LDPlayer\ldconsole.exe",
            r"C:\LDPlayer\ldconsole.exe",
            r"D:\LDPlayer\LDPlayer9\ldconsole.exe",
        ]
        s = load_settings()
        if s.get("ld_console_path"):
            cands.insert(0, s["ld_console_path"])
        _ldd = ((s.get("ld") or {}).get("ld_dir") or "").strip()
        if _ldd:
            cands.insert(0, os.path.join(_ldd, "ldconsole.exe"))
        cands += [r"C:\leidian\LDPlayer9\ldconsole.exe", r"D:\leidian\LDPlayer9\ldconsole.exe"]
        for c in cands:
            if c and os.path.exists(c):
                return c
        return None

    @staticmethod
    def _run(args, timeout=60):
        console = LD.find_console()
        if not console:
            return None
        try:
            out = subprocess.run([console] + args, capture_output=True, text=True,
                                 timeout=timeout, **_NOWIN)
            return out.stdout
        except Exception:
            return None

    @staticmethod
    def list_instances():
        """Return list of {index, title, running}."""
        out = LD._run(["list2"])
        res = []
        if not out:
            return res
        for line in out.splitlines():
            parts = line.split(",")
            if len(parts) >= 6 and parts[0].strip().isdigit():
                idx = int(parts[0])
                title = parts[1]
                running = parts[4].strip() not in ("0", "", "-1")  # android started flag
                res.append({"index": idx, "title": title, "running": running})
        return res

    @staticmethod
    def launch(index):
        LD._run(["launch", "--index", str(index)])

    @staticmethod
    def quit(index):
        LD._run(["quit", "--index", str(index)])

    @staticmethod
    def adb(index, command, timeout=60):
        """ldconsole adb passthrough — adb port yaad rakhne ki zaroorat nahi."""
        return LD._run(["adb", "--index", str(index), "--command", command], timeout=timeout)

    @staticmethod
    def run_app(index, package):
        LD._run(["runapp", "--index", str(index), "--packagename", package])

    @staticmethod
    def open_facebook(index, lite=False):
        LD.run_app(index, LD.FB_LITE_PKG if lite else LD.FB_PKG)

    @staticmethod
    def tap(index, x, y):
        LD.adb(index, f"shell input tap {x} {y}")

    @staticmethod
    def screen_size(index):
        out = LD._run(["adb", "--index", str(index), "--command", "shell wm size"], timeout=20) or ""
        import re
        m = re.search(r"(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
        return (720, 1280)

    @staticmethod
    def tap_frac(index, fx, fy):
        """Screen ke fraction par tap (resolution se independent)."""
        w, h = LD.screen_size(index)
        LD.tap(index, int(w * fx), int(h * fy))

    @staticmethod
    def swipe(index, x1, y1, x2, y2, ms=300):
        LD.adb(index, f"shell input swipe {x1} {y1} {x2} {y2} {ms}")

    @staticmethod
    def type_text(index, text):
        safe = text.replace(" ", "%s").replace("'", "")
        LD.adb(index, f"shell input text {safe}")

    @staticmethod
    def keyevent(index, code):
        LD.adb(index, f"shell input keyevent {code}")

    @staticmethod
    def back(index):
        LD.keyevent(index, 4)

    @staticmethod
    def home(index):
        LD.keyevent(index, 3)

    @staticmethod
    def screenshot(index, out_path):
        """Screenshot le kar out_path par save karo (PNG)."""
        console = LD.find_console()
        if not console:
            return False
        try:
            r = subprocess.run([console, "adb", "--index", str(index),
                                "--command", "exec-out screencap -p"],
                               capture_output=True, timeout=60, **_NOWIN)
            data = r.stdout
            # kuch adb builds \r\n ko normalize kar dete hain; raw rakhein
            if data[:8] != b"\x89PNG\r\n\x1a\n" and b"\x89PNG" in data[:40]:
                data = data[data.index(b"\x89PNG"):]
            if data[:4] == b"\x89PNG":
                with open(out_path, "wb") as f:
                    f.write(data)
                return True
        except Exception:
            pass
        return False

    @staticmethod
    def push_file(index, local, remote=None):
        """Local video/photo ko emulator ki gallery me daalo (FB ise dekh sake)."""
        ext = os.path.splitext(local)[1] or ".mp4"
        base = os.path.basename(local)
        # DCIM/Camera me daalein (gallery yahan se scan karti hai)
        remote = remote or f"/sdcard/DCIM/Camera/{base}"
        LD.adb(index, "shell mkdir -p /sdcard/DCIM/Camera")
        LD._run(["adb", "--index", str(index), "--command", f"push \"{local}\" {remote}"])
        # media scan — poore DCIM par (taake gallery turant dekhe)
        LD.adb(index, f"shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{remote}")
        LD.adb(index, "shell am broadcast -a android.intent.action.MEDIA_MOUNTED -d file:///sdcard")
        time.sleep(2)
        return remote

    @staticmethod
    def open_url(index, url):
        """FB app me deep-link se page/post seedha kholo (menu dhoondne se behtar)."""
        LD.adb(index, f"shell am start -a android.intent.action.VIEW -d \"{url}\" {LD.FB_PKG}")

    # ---------- UIAutomator: screen ka UI-tree parh kar button text se dhoondo ----------
    @staticmethod
    def ui_xml(index):
        """Current screen ka UI dump (XML text)."""
        LD.adb(index, "shell uiautomator dump /sdcard/ui.xml", timeout=30)
        out = LD._run(["adb", "--index", str(index), "--command", "shell cat /sdcard/ui.xml"], timeout=30)
        return out or ""

    @staticmethod
    def _nodes(xml, text=None, desc=None, rid=None, contains=True):
        """XML me se matching nodes ke center coordinates nikaalo."""
        import re
        res = []
        for m in re.finditer(r"<node[^>]*>", xml):
            tag = m.group(0)
            def attr(name):
                mm = re.search(name + r'="([^"]*)"', tag)
                return mm.group(1) if mm else ""
            t = attr("text"); d = attr("content-desc"); r = attr("resource-id")
            ok = True
            if text is not None:
                ok = ok and (text.lower() in t.lower() if contains else t.lower() == text.lower())
            if desc is not None:
                ok = ok and (desc.lower() in d.lower())
            if rid is not None:
                ok = ok and (rid.lower() in r.lower())
            if ok and (text or desc or rid):
                b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
                if b:
                    x1, y1, x2, y2 = map(int, b.groups())
                    res.append(((x1 + x2) // 2, (y1 + y2) // 2, t or d or r))
        return res

    @staticmethod
    def find(index, text=None, desc=None, rid=None):
        xml = LD.ui_xml(index)
        n = LD._nodes(xml, text=text, desc=desc, rid=rid)
        return n[0] if n else None

    @staticmethod
    def tap_text(index, text=None, desc=None, rid=None, log=None):
        n = LD.find(index, text=text, desc=desc, rid=rid)
        if n:
            LD.tap(index, n[0], n[1])
            if log:
                log(f"  tapped: {n[2]}")
            return True
        if log:
            log(f"  not found: {text or desc or rid}")
        return False

    @staticmethod
    def wait_text(index, text=None, desc=None, rid=None, timeout=30, log=None):
        import time as _t
        end = _t.time() + timeout
        while _t.time() < end:
            if LD.find(index, text=text, desc=desc, rid=rid):
                return True
            _t.sleep(2)
        if log:
            log(f"  timeout waiting: {text or desc or rid}")
        return False

    # ---------- Facebook app flows (UIAutomator, text-based) ----------
    @staticmethod
    def fb_post(index, local_file, kind, caption, log=print, page=None):
        """FB app me post. kind=reel -> reel to page; video/photo -> normal post.
        page = page ka naam ya ID/URL (reel ke liye zaroori)."""
        import time as _t
        try:
            log(f"LD[{index}] push file to gallery...")
            LD.push_file(index, local_file)

            if kind == "reel":
                return LD.fb_post_reel(index, caption, log=log, page=page)

            # ---- normal video/photo post (profile ya page) ----
            if page:
                LD.open_url(index, LD._page_url(page)); _t.sleep(6)
            else:
                LD.open_facebook(index); _t.sleep(6)
            if not LD.tap_text(index, text="What's on your mind", log=log):
                LD.tap_text(index, desc="What's on your mind", log=log) or LD.tap_text(index, text="Create post", log=log)
            _t.sleep(3)
            LD.tap_text(index, text="Photo/video", log=log) or LD.tap_text(index, text="Photo", log=log) \
                or LD.tap_text(index, desc="Photo", log=log)
            _t.sleep(3)
            LD.tap(index, 180, 520)   # gallery pehla thumbnail
            _t.sleep(2)
            LD.tap_text(index, text="Done", log=log) or LD.tap_text(index, text="Next", log=log)
            _t.sleep(2)
            if caption:
                LD.type_text(index, caption); _t.sleep(1)
            ok = LD.tap_text(index, text="Post", log=log) or LD.tap_text(index, desc="Post", log=log)
            _t.sleep(4)
            log(f"LD[{index}] post sent ({'ok' if ok else 'check'}).")
            return ok
        except Exception as e:
            log(f"LD[{index}] fb_post error: {e}")
            return False

    @staticmethod
    def _page_url(page):
        p = str(page).strip()
        if p.startswith("http") or p.startswith("fb://"):
            return p
        return f"https://www.facebook.com/{p}"

    @staticmethod
    def fb_post_reel(index, caption, log=print, page=None):
        """Reel ko PAGE par post karo (asli screenshots ke mutabiq exact flow)."""
        import time as _t
        try:
            # 1) Page kholo (deep link)
            if page:
                log(f"LD[{index}] open page: {page}")
                LD.open_url(index, LD._page_url(page)); _t.sleep(7)
                # Bob ka 'Auto Switch Profile': page ki profile par switch (warna reel ID par chali jati hai)
                for t_ in ("Switch now", "Switch to", "Switch Profile", "Switch profile"):
                    if LD.tap_text(index, text=t_, log=log):
                        _t.sleep(8)
                        LD.tap_text(index, text="Switch", log=log)      # confirm dialog
                        _t.sleep(6)
                        LD.open_url(index, LD._page_url(page)); _t.sleep(7)
                        break
            else:
                LD.open_facebook(index); _t.sleep(6)
            # 2) Create reel shuru — "Create reel" / "+ Create" -> "Reel" / Reels tab -> "Create reel"
            if not LD.tap_text(index, text="Create reel", log=log):
                if LD.tap_text(index, text="Create", log=log):
                    _t.sleep(2); LD.tap_text(index, text="Reel", log=log)
                elif LD.tap_text(index, text="Reels", log=log):
                    _t.sleep(2); LD.tap_text(index, text="Create reel", log=log)
            _t.sleep(4)
            # 3) Create reel screen: upar-baayein gallery thumbnail (nai push video)
            if not LD.wait_text(index, text="Create reel", timeout=10, log=log):
                LD.wait_text(index, text="Gallery", timeout=5, log=log)
            LD.tap_frac(index, 0.22, 0.46)   # top-left video thumbnail
            _t.sleep(4)
            # 4) Editor: neeche-daayein neela "Next"
            LD.wait_text(index, text="Next", timeout=15, log=log)
            if not LD.tap_text(index, text="Next", log=log):
                LD.tap_frac(index, 0.90, 0.93)   # blue arrow bottom-right
            _t.sleep(4)
            # 5) Reel Settings: caption "Describe your reel" + Share now
            LD.wait_text(index, text="Reel Settings", timeout=20, log=log) or \
                LD.wait_text(index, text="Describe your reel", timeout=5, log=log)
            if caption:
                if LD.tap_text(index, text="Describe your reel", log=log):
                    _t.sleep(1)
                    LD.type_text(index, caption); _t.sleep(1)
            # 6) Share now
            ok = LD.tap_text(index, text="Share now", log=log) or LD.tap_text(index, text="Share", log=log) \
                or LD.tap_text(index, text="Publish", log=log)
            if not ok:
                LD.tap_frac(index, 0.5, 0.96)   # bottom full-width Share now
                ok = True
            _t.sleep(6)
            log(f"LD[{index}] reel share command sent.")
            return ok
        except Exception as e:
            log(f"LD[{index}] reel error: {e}")
            return False

    # ================= Bob Prime jaisa reel flow (14-Dec-2026 dekh kar banaya) =================
    REEL_ALBUM = "DKVIDEO"

    @staticmethod
    def has_pkg(index, pkg):
        out = LD.adb(index, f"shell pm list packages {pkg}", timeout=20) or ""
        return ("package:" + pkg) in out

    @staticmethod
    def type_unicode(index, text):
        """Caption likho — ADB Keyboard ho to emoji/Urdu/Spanish sab (Bob ki tarah), warna simple text."""
        import base64 as _b64
        ime = "com.android.adbkeyboard/.AdbIME"
        if LD.has_pkg(index, "com.android.adbkeyboard"):
            LD.adb(index, f"shell ime enable {ime}", timeout=15)
            LD.adb(index, f"shell ime set {ime}", timeout=15)
            time.sleep(1)
            for line_no, line in enumerate(text.split("\n")):
                if line_no:
                    LD.adb(index, "shell input keyevent 66")   # Enter (nayi line)
                if line:
                    b = _b64.b64encode(line.encode("utf-8")).decode()
                    LD.adb(index, f"shell am broadcast -a ADB_INPUT_B64 --es msg {b}", timeout=20)
                    time.sleep(0.6)
            return True
        LD.type_text(index, "".join(ch for ch in text if ord(ch) < 128).replace("\n", " "))
        return False

    @staticmethod
    def push_reel_video(index, local):
        """Video ko alag album (DKVIDEO) mein daalo — gallery mein sirf yehi aik video dikhe (Bob: BOBVIDEO)."""
        alb = f"/sdcard/{LD.REEL_ALBUM}"
        LD.adb(index, f"shell rm -rf {alb}", timeout=30)
        LD.adb(index, f"shell mkdir -p {alb}")
        ext = os.path.splitext(local)[1].lower() or ".mp4"
        remote = f"{alb}/VID_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
        LD._run(["adb", "--index", str(index), "--command", f'push "{local}" {remote}'], timeout=600)
        LD.adb(index, f"shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{remote}")
        LD.adb(index, "shell content call --method scan_volume --uri content://media --arg external_primary", timeout=30)
        time.sleep(3)
        return remote

    @staticmethod
    def fb_wait_home(index, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            x = LD.ui_xml(index)
            if ("What's on your mind" in x or 'content-desc="Home' in x or "Create story" in x):
                return x
            # beech mein aane wale popups band
            for t_ in ("Not now", "NOT NOW", "Skip", "Close", "OK"):
                n = LD._nodes(x, text=t_, contains=False)
                if n:
                    LD.tap(index, n[0][0], n[0][1]); break
            time.sleep(3)
        return ""

    @staticmethod
    def fb_switch_page(index, page_name, page_url=None, log=print):
        """Bob: 'Check profile' -> 'Scaning for <page>' -> 'Switching to <page>'."""
        pn = (page_name or "").strip()
        if not pn:
            return True
        # 1) Menu / profile tab kholo
        x = LD.ui_xml(index)
        for d in ("Menu", "Profile", "Your profile"):
            n = LD._nodes(x, desc=d)
            if n:
                LD.tap(index, n[0][0], n[0][1]); time.sleep(4); break
        x = LD.ui_xml(index)
        # pehle hi page par ho? (menu mein upar page ka naam)
        # 2) profile switcher kholo (neeche teer / 'See all profiles' / 'Switch profile')
        opened = False
        for kw in (dict(desc="Switch profile"), dict(desc="See all profiles"), dict(text="See all profiles"),
                   dict(desc="profile switcher"), dict(desc="Show profiles"), dict(desc="Switch")):
            n = LD._nodes(x, **kw)
            if n:
                LD.tap(index, n[0][0], n[0][1]); time.sleep(4); opened = True; break
        log(f"  scanning for {pn}")
        for _ in range(4):
            x = LD.ui_xml(index)
            n = LD._nodes(x, text=pn) or LD._nodes(x, desc=pn)
            if n:
                LD.save_dump(index, f"switcher_{pn}")
                LD.tap(index, n[-1][0], n[-1][1])
                log(f"  switching to {pn}")
                time.sleep(6)
                x2 = LD.ui_xml(index)
                if "Go to Meta Account settings" in x2 or "notifications" in x2:
                    # sheet abhi bhi khula = ye page pehle se chuna hua tha
                    log(f"  {pn} was already selected — closing list")
                    LD.back(index); time.sleep(2)
                    return True
                x = LD.ui_xml(index)
                for t_ in ("Switch", "Switch now", "Continue", "OK"):
                    m = LD._nodes(x, text=t_, contains=False)
                    if m:
                        LD.tap(index, m[0][0], m[0][1]); time.sleep(8); break
                LD.fb_wait_home(index, 40)
                return True
            if not opened:
                break
            W, H = LD.screen_size(index)
            LD.swipe(index, W // 2, int(H * 0.75), W // 2, int(H * 0.35), 400); time.sleep(2)
        # 3) fallback: page deep link + 'Switch now'
        LD.back(index); time.sleep(2)
        if page_url:
            LD.open_url(index, page_url); time.sleep(8)
            for t_ in ("Switch now", "Switch to", "Switch Profile", "Switch profile"):
                if LD.tap_text(index, text=t_, log=log):
                    time.sleep(8); LD.tap_text(index, text="Switch", log=log); time.sleep(8)
                    LD.open_facebook(index); LD.fb_wait_home(index, 40)
                    return True
        log(f"  could not switch to {pn}")
        return False

    @staticmethod
    def _node_list(xml):
        """Har node: (text, desc, x, y, enabled)"""
        import re
        out = []
        for m in re.finditer(r"<node[^>]*>", xml):
            tag = m.group(0)
            def a(n):
                mm = re.search(n + r'="([^"]*)"', tag)
                return mm.group(1) if mm else ""
            b = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
            if not b:
                continue
            x1, y1, x2, y2 = map(int, b.groups())
            out.append((a("text"), a("content-desc"), (x1 + x2) // 2, (y1 + y2) // 2, a("enabled") != "false"))
        return out

    @staticmethod
    def save_dump(index, tag):
        """Screen ki XML + screenshot PC par save (Claude/Danish dekh sakein ke button asal mein kya hain)."""
        import re
        try:
            d = os.path.join(DATA_DIR, "ld_dumps"); os.makedirs(d, exist_ok=True)
            base = os.path.join(d, f"{time.strftime('%Y%m%d-%H%M%S')}_LD{index}_{re.sub(r'[^A-Za-z0-9]+', '_', tag)[:40]}")
            open(base + ".xml", "w", encoding="utf-8").write(LD.ui_xml(index) or "")
            LD.adb(index, "shell screencap -p /sdcard/dk_shot.png", timeout=20)
            LD._run(["adb", "--index", str(index), "--command", f'pull /sdcard/dk_shot.png "{base}.png"'], timeout=60)
            # sirf aakhri 80 dumps rakho
            fs = sorted(os.listdir(d))
            for f in fs[:-160]:
                try:
                    os.remove(os.path.join(d, f))
                except Exception:
                    pass
        except Exception:
            pass

    @staticmethod
    def fb_on_page(index, page_name, log=print):
        """Pakka check: apni profile kholo (jo bhi abhi active hai) aur dekho upar page ka naam hai ya nahi."""
        pn = (page_name or "").strip().lower()
        if not pn:
            return True
        LD.open_url(index, "fb://profile"); time.sleep(7)
        x = LD.ui_xml(index)
        H = LD.screen_size(index)[1]
        def _m(v):
            v = (v or "").strip().lower()
            return v == pn or (v.startswith(pn) and len(v) <= len(pn) + 30)
        ok = any((_m(t) or _m(d)) and y < H * 0.6 for t, d, _x, y, _e in LD._node_list(x))
        LD.save_dump(index, f"profile_check_{page_name}")
        LD.back(index); time.sleep(2)
        log(f"  active profile is page '{page_name}': {'YES' if ok else 'NO'}")
        return ok

    @staticmethod
    def fb_post_reel_bob(index, local_file, caption, log=print, page_name="", page_url=None, set_act=None, stop=None,
                         title=None):
        """Bob ke EXACT kadam (14-Dec dobara dekh kar): FB home -> page pakka -> video DKVIDEO album ->
        Home 'Reels' tab -> 'Create reel' -> album DKVIDEO -> video -> neela teer 'Next' -> Reel Settings
        (Share now neela hona chahiye) -> Title + Description -> Share now -> 'Your reel is published/uploaded'.
        Koi bhi kadam atke to wahin ruk jao (retry/force-stop nahi). Return (ok, message)."""
        act = set_act or (lambda t: None)
        stop = stop or (lambda: False)
        W, H = LD.screen_size(index)

        def wait_for(pred, secs, step=2):
            end = time.time() + secs
            while time.time() < end and not stop():
                x_ = LD.ui_xml(index)
                if pred(x_):
                    return x_
                time.sleep(step)
            return ""

        def nodes(x_):
            return LD._node_list(x_)

        try:
            act("Open Facebook")
            LD.adb(index, f"shell am force-stop {LD.FB_PKG}")     # purani adhoori screen (story editor waghaira) saaf
            time.sleep(2)
            LD.open_facebook(index)
            act("Facebook home")
            if not LD.fb_wait_home(index, 70):
                return False, "Facebook home not loaded (logged out / checkpoint?)"
            if page_name:
                act("Check profile")
                if not LD.fb_on_page(index, page_name, log):
                    act(f"Switching to {page_name}")
                    LD.fb_switch_page(index, page_name, page_url, log=log)
                    if not LD.fb_on_page(index, page_name, log):
                        return False, f"Could not switch to page {page_name} (stopped, nothing posted)"
                LD.open_facebook(index); LD.fb_wait_home(index, 40)
            if stop():
                return False, "stopped"
            act("Loading files")
            LD.push_reel_video(index, local_file)
            # Home -> 'Reels' sub-tab (Stories | Reels) -> 'Create reel'
            act("Check reel button")
            x = LD.ui_xml(index)
            direct = [(xx, y) for t, d, xx, y, _e in nodes(x) if (t.strip() == "Create reel" or d.strip() == "Create reel") and y < H * 0.6]
            mind = [y for t, d, _x, y, _e in nodes(x) if "What's on your mind" in t or "What's on your mind" in d]
            y_min = mind[0] if mind else 0
            def _is_reels(t, d):
                t, d = t.strip().lower(), d.strip().lower()
                return t == "reels" or d == "reels" or d.startswith("reels,") or d.startswith("reels tab")
            tab = [(xx, y) for t, d, xx, y, _e in nodes(x) if _is_reels(t, d) and max(y_min, H * 0.12) < y < H * 0.6]
            if direct:
                tab = []
            elif not tab:
                LD.swipe(index, W // 2, int(H * 0.35), W // 2, int(H * 0.8), 300); time.sleep(3)
                x = LD.ui_xml(index)
                tab = [(xx, y) for t, d, xx, y, _e in nodes(x) if _is_reels(t, d) and H * 0.12 < y < H * 0.6]
            if not tab and not direct:
                LD.save_dump(index, "home_no_reels_tab")
                return False, "Home 'Reels' tab not found (screen saved in ld_dumps)"
            if tab:
                LD.tap(index, tab[0][0], tab[0][1]); time.sleep(3)
            x = wait_for(lambda x_: "Create reel" in x_, 15)
            cr = [(xx, y) for t, d, xx, y, _e in nodes(x) if t.strip() == "Create reel" or d.strip() == "Create reel"]
            if not cr:
                return False, "'Create reel' tile not found"
            LD.tap(index, cr[0][0], cr[0][1]); time.sleep(4)
            x = wait_for(lambda x_: "Select multiple" in x_ or "Gallery" in x_, 20)
            if not x:
                return False, "Create reel screen not opened"
            act("Selecting folder")
            # album dropdown = node desc "Select album, Gallery" (14-Dec dump)
            g = [(xx, y) for t, d, xx, y, _e in nodes(x) if d.startswith("Select album") or t.strip() in ("Gallery", "Recents")]
            found = False
            if g:
                LD.tap(index, g[0][0], g[0][1]); time.sleep(3)
                LD.save_dump(index, "album_list")
                x = LD.ui_xml(index)
                a = [(xx, y) for t, d, xx, y, _e in nodes(x)
                     if t.strip() == LD.REEL_ALBUM or d.strip() in (LD.REEL_ALBUM, "Select album, " + LD.REEL_ALBUM)]
                if a:
                    LD.tap(index, a[0][0], a[0][1]); time.sleep(3); found = True
                if not found:
                    # DKVIDEO list mein nahi: 'Videos' album (sab videos, nayi sab se upar) — phir time check
                    v_ = [(xx, y) for t, d, xx, y, _e in nodes(x) if d.strip() == "Select album, Videos" or t.strip() == "Videos"]
                    if v_:
                        LD.tap(index, v_[0][0], v_[0][1]); time.sleep(3)
                    else:
                        LD.save_dump(index, "album_list_no_videos")
                        return False, "Album list without 'Videos' (screen saved)"
            x = LD.ui_xml(index)
            vids = [(xx, y, d) for t, d, xx, y, _e in nodes(x) if d.startswith("Create reel with Video, item 1,")]
            if not vids:
                vids = [(xx, y, d) for t, d, xx, y, _e in nodes(x) if d.startswith("Create reel with Video")]
            if not vids:
                LD.save_dump(index, "no_video_in_gallery")
                return False, "Our video not found in gallery (screen saved)"
            log(f"  album {'DKVIDEO' if found else 'Gallery'} -> {vids[0][2][:70]}")
            if not found:
                # Album na mila: sirf tab chuno jab item 1 abhi abhi (10 min) wali video ho — ghalat video post na ho
                import re as _re, datetime as _dt
                m_ = _re.search(r"taken on (\w{3} \d{2}, \d{4} \d{1,2}:\d{2})", vids[0][2])
                now_ = (LD.adb(index, "shell date +%Y-%m-%dT%H:%M", timeout=10) or "").strip()
                ok_ = False
                try:
                    t_ = _dt.datetime.strptime(m_.group(1), "%b %d, %Y %H:%M")
                    n_ = _dt.datetime.strptime(now_[:16], "%Y-%m-%dT%H:%M")
                    ok_ = abs((n_ - t_).total_seconds()) <= 600
                except Exception:
                    ok_ = False
                if not ok_:
                    LD.save_dump(index, "gallery_item1_not_ours")
                    return False, "DKVIDEO album not found and newest gallery video is not ours — stopped (screen saved)"
            act("Select a video file")
            LD.tap(index, vids[0][0], vids[0][1])
            # Editor: Audio / Edit / Effects / Text / Stickers + neela teer 'Next'
            x = wait_for(lambda x_: "Stickers" in x_ or "Effects" in x_, 30)
            if not x:
                return False, "Video editor did not open"
            act("Next")
            for _try in range(3):
                nx = [(xx, y) for t, d, xx, y, _e in nodes(x) if d.strip() == "Next"]
                lab = [(xx, y) for t, d, xx, y, _e in nodes(x) if t.strip() == "Next"]
                if nx:
                    LD.tap(index, nx[0][0], nx[0][1])
                elif lab:
                    LD.tap(index, lab[0][0], lab[0][1] - int(H * 0.035))    # label ke upar gol teer
                else:
                    LD.tap(index, int(W * 0.91), int(H * 0.93))
                x2 = wait_for(lambda x_: "Reel Settings" in x_ or "Share now" in x_, 12)
                if x2:
                    x = x2; break
                x = LD.ui_xml(index)
            else:
                return False, "'Next' did not open Reel Settings"
            act("Describe and hashtags")
            time.sleep(2)
            x = LD.ui_xml(index)
            sh = [(xx, y, en) for t, d, xx, y, en in nodes(x) if t.strip() == "Share now"]
            if not sh:
                return False, "'Share now' button not found"
            ttl = (title if title is not None else os.path.splitext(os.path.basename(local_file))[0])
            ttl = ttl.split("#")[0].strip(" -_|@") or ttl.strip()          # title mein hashtags nahi
            ttl = ttl[:90]
            # Title (upar) + Description (neeche) — Bob dono likhta hai
            for field, text in (("Add title", ttl), ("Describe your reel", caption or ttl)):
                if not text or stop():
                    continue
                x = LD.ui_xml(index)
                f = [(xx, y) for t, d, xx, y, _e in nodes(x) if t.startswith(field) or d.startswith(field)]
                if not f:
                    log(f"  field not found: {field}")
                    continue
                LD.tap(index, f[0][0], f[0][1]); time.sleep(1.5)
                LD.type_unicode(index, text); time.sleep(1.5)
            LD.adb(index, "shell input keyevent 111"); time.sleep(1.5)     # keyboard band
            x = LD.ui_xml(index)
            sh = [(xx, y, en) for t, d, xx, y, en in nodes(x) if t.strip() == "Share now"]
            if not sh:
                return False, "'Share now' button not found after caption"
            act("Share reel")
            LD.tap(index, sh[0][0], sh[0][1])
            left = wait_for(lambda x_: "Reel Settings" not in x_, 15)
            if not left:
                return False, "'Share now' did not work (button disabled?) — stopped, nothing posted"
            act("Uploading reel")
            # Bob: upload ke dauran page ki profile kholta hai, phir home — is se FB upload/scan aage badhta hai
            time.sleep(5)
            LD.open_url(index, "fb://profile"); time.sleep(15)
            LD.back(index); time.sleep(3)
            seen_up, end = False, time.time() + 600
            last_kick = time.time()
            while time.time() < end and not stop():
                time.sleep(4)
                lx = LD.ui_xml(index).lower()
                if "reel is published" in lx or "reel is uploaded" in lx or "your reel is live" in lx:
                    return True, "published"
                if "couldn't upload" in lx or "upload failed" in lx or "couldn't post" in lx:
                    return False, "Facebook upload failed"
                if "uploading reel" in lx or "copyright scan" in lx or "keep facebook open" in lx or "finishing reel" in lx:
                    seen_up = True
                    if time.time() - last_kick > 90:          # atka lage to Bob ki tarah profile -> home
                        LD.open_url(index, "fb://profile"); time.sleep(12); LD.back(index); time.sleep(3)
                        last_kick = time.time()
                elif seen_up:
                    return True, "uploaded (upload bar finished)"
            if stop():
                return False, "stopped"
            return (True, "sent (no confirm message seen)") if seen_up else (False, "Upload did not start")
        except Exception as e:
            return False, f"reel error: {e}"
        finally:
            try:
                LD.save_dump(index, "reel_end")
            except Exception:
                pass
            try:
                LD.adb(index, f"shell rm -rf /sdcard/{LD.REEL_ALBUM}", timeout=20)
            except Exception:
                pass

    @staticmethod
    def fb_active(index, settings, log=print):
        """FB app me warm-up: feed scroll + thori der."""
        import time as _t, random as _r
        try:
            LD.open_facebook(index)
            _t.sleep(6)
            feed = settings.get("scroll_feed", {})
            mins = _r.uniform(float(feed.get("min", 2)), float(feed.get("max", 3))) if feed.get("on", True) else 1
            end = _t.time() + mins * 60
            log(f"LD[{index}] feed scroll ~{round(mins,1)} min")
            while _t.time() < end:
                LD.swipe(index, 360, 900, 360, 300, 400)
                _t.sleep(_r.uniform(2, 5))
            log(f"LD[{index}] active done.")
            return True
        except Exception as e:
            log(f"LD[{index}] fb_active error: {e}")
            return False


# ======================================================================
#  LDPLAYER MODE (Bob Prime jaisa) — sirf us PC par jahan LDPlayer installed ho
# ======================================================================
LD_ACC_FILE = os.path.join(DATA_DIR, "ld_accounts.json")
LD_PAGE_FILE = os.path.join(DATA_DIR, "ld_pages.json")
LD_REPORT_FILE = os.path.join(DATA_DIR, "ld_report.json")
LD_DEFAULTS = {
    "ld_dir": "C:/leidian/LDPlayer9", "bob_dir": "C:/Bob Prime Pro",
    "running": 8, "wait_boot": 20, "between": 20, "between_on": True,
    "check_ip": True, "block_ip": True, "close_after": True, "close_all_stop": False,
    "adv": True, "cpu": 3, "ram": 3072, "arrange": True, "perrow": 6,
    "clear_cache_n": 200, "runs": 0, "groups": [],
    "active": {"notif": [True, 3], "feed": [True, 2, 3], "stories": [True, 1, 1], "videos": [True, 2, 4],
               "reels": [True, 1, 3], "confirm": [True, 20], "add": [True, 2], "react": [True, 2],
               "delay": [20, 35], "loop": 1},
    "schedule_on": False, "post_when_run": False,
}


def ld_cfg():
    s = dict(LD_DEFAULTS)
    s.update(load_settings().get("ld") or {})
    a = dict(LD_DEFAULTS["active"]); a.update(s.get("active") or {}); s["active"] = a
    return s


def ld_save_cfg(**kw):
    s = ld_cfg(); s.update(kw)
    save_settings({"ld": s})
    return s


def ld_available():
    """LDPlayer is PC par hai? (nahi to LDPlayer wala hissa chhupa rahega — halke PC par kuch nahi chalta)"""
    try:
        return bool(LD.find_console())
    except Exception:
        return False


def ld_accounts():
    return _load(LD_ACC_FILE, {}) or {}


def ld_save_accounts(d):
    _save(LD_ACC_FILE, d)


def ld_update_acc(idx, **kw):
    with _ACC_LOCK:
        d = ld_accounts()
        a = d.setdefault(str(idx), {"index": int(idx)})
        a.update(kw)
        ld_save_accounts(d)


def ld_pages():
    return _load(LD_PAGE_FILE, []) or []


def ld_save_pages(lst):
    _save(LD_PAGE_FILE, lst)


LD_BATCH = {"id": ""}


def ld_new_batch():
    import datetime as _dt
    LD_BATCH["id"] = "L-" + _dt.datetime.now().strftime("%Y-%m-%d-%H-%M-%S-%f")
    return LD_BATCH["id"]


def ld_report_add(row):
    try:
        if not LD_BATCH["id"]:
            ld_new_batch()
        ok = str(row.get("status", "")) == "OK"
        post_log_add(str(row.get("account", "") or ""), ok, posted=str(row.get("posted", "") or ""),
                     files=str(row.get("files", "") if row.get("files", "") != "" else ""),
                     err=str(row.get("error", "") or ""), via="LDPlayer", city=str(row.get("ip", "") or ""),
                     activity=str(row.get("activity", "") or ""), batch=LD_BATCH["id"], acc_no=str(row.get("ld", "")))
    except Exception:
        pass
    with _ACC_LOCK:
        r = _load(LD_REPORT_FILE, []) or []
        row = dict(row); row.setdefault("time", _now_str())
        r.append(row)
        _save(LD_REPORT_FILE, r[-3000:])


def _bob_range(name):
    import re as _re
    m = _re.search(r"(\d+)\s*-\s*(\d+)", name or "")
    return list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else []


def bob_import(bob_dir, log=print):
    """Bob Prime ka data (IDs, pages, schedule, groups, settings) hamare LDPlayer mode mein. Bob ko chhedta nahi."""
    import sqlite3, glob
    sysd = os.path.join(bob_dir, "Bob System")
    if not os.path.isdir(sysd):
        raise RuntimeError(f"Bob System folder not found in {bob_dir}")
    cfg = ld_cfg()
    _old_pages = {x.get("id"): x for x in (ld_pages() or [])}
    # 1) settings
    try:
        app = json.load(open(os.path.join(bob_dir, "app.config"), encoding="utf-8"))
        if os.path.isdir(app.get("LD_DIR", "")):
            cfg["ld_dir"] = app["LD_DIR"]
        L = (app.get("OP") or {}).get("LD") or {}
        cfg["running"] = int(L.get("ACTIVE_LD", cfg["running"]))
        cfg["wait_boot"] = int(L.get("WAIT_AFTER_BOOT", cfg["wait_boot"]))
        adv = L.get("Advanced") or {}
        cfg["adv"] = bool(adv.get("enable", True))
        try:
            cfg["cpu"] = int(str(adv.get("CPU", "3")).split()[0]); cfg["ram"] = int(str(adv.get("RAM", "3072")).rstrip("M"))
        except Exception:
            pass
        ar = L.get("Arrange") or {}
        cfg["arrange"] = bool(ar.get("enable", True)); cfg["perrow"] = int(ar.get("perrow", 6))
        cfg["clear_cache_n"] = int((L.get("ClearCache") or {}).get("number", 200))
        ci = L.get("CheckInternet") or {}
        cfg["check_ip"] = bool(ci.get("enable", True))
        A = (app.get("OP") or {}).get("ACTIVE") or {}
        def rng(k, a, b):
            x = A.get(k) or {}
            return [bool(x.get("enable")), int(x.get("from", a)), int(x.get("to", b))]
        def num(k, n):
            x = A.get(k) or {}
            return [bool(x.get("enable")), int(x.get("number", n))]
        cfg["active"] = {"notif": num("NOTIFICATION", 3), "feed": rng("SCROLL_FEED", 2, 3), "stories": rng("SCROLL_STORY", 1, 1),
                         "videos": rng("SCROLL_VIDEOS", 2, 4), "reels": rng("SCROLL_REELS", 1, 3),
                         "confirm": num("CONFIRM_FRI", 20), "add": num("ADD_FRI", 2), "react": num("REACTION", 2),
                         "delay": [int((A.get("DELAY") or {}).get("from", 20)), int((A.get("DELAY") or {}).get("to", 35))],
                         "loop": int(A.get("LOOP", 1) or 1)}
    except Exception as e:
        log(f"[Bob] settings: {e}")
    # 2) groups
    try:
        bc = json.load(open(os.path.join(sysd, "bob.config"), encoding="utf-8"))
        gl = []
        for g in (bc.get("device_groups") or {}).values():
            ids = [int(k) for k, v in (g.get("id") or {}).items() if v]
            gl.append({"name": g.get("name", ""), "ids": ids or _bob_range(g.get("name", ""))})
        cfg["groups"] = gl
    except Exception as e:
        log(f"[Bob] groups: {e}")
    cfg["bob_dir"] = bob_dir
    save_settings({"ld": cfg})
    # 3) IDs (har LD ki Facebook ID)
    accs = ld_accounts()
    n_acc = 0
    for f in glob.glob(os.path.join(sysd, ".data", "accounts", "acc_*.config")):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        for pkg, a in d.items():
            if not isinstance(a, dict):
                continue
            try:
                idx = int(a.get("id") if str(a.get("id", "")).isdigit() else os.path.basename(f)[4:-7])
            except Exception:
                continue
            row = accs.get(str(idx), {"index": idx})
            for k_src, k_dst in (("name", "name"), ("uid", "uid"), ("mail", "email"), ("mail2", "email2"), ("pass", "password"),
                                 ("2fa", "twofa"), ("ip_location", "ip_loc"), ("primary_location", "primary_loc"),
                                 ("creation_date", "created"), ("birthday", "dob"), ("sex", "gender"), ("followers", "followers"),
                                 ("group", "group"), ("ld_name", "ld_name"), ("status", "status"), ("update", "last_update"),
                                 ("primary_email", "primary_email"), ("location_prediction", "country"),
                                 ("profile_pic_url", "pf"), ("audience_mode", "audience")):
                v = a.get(k_src)
                if v not in (None, "") and not row.get(k_dst + "_edited"):
                    row[k_dst] = str(v)
            row["app"] = a.get("app") or pkg
            try:
                dv_ = a.get("device")
                dv_ = json.loads(dv_) if isinstance(dv_, str) and dv_.strip().startswith("{") else (dv_ or {})
                if isinstance(dv_, dict) and dv_:
                    row["device"] = f"{dv_.get('manufacturer', '')} {dv_.get('model', '')}".strip()
            except Exception:
                pass
            row["index"] = idx
            accs[str(idx)] = row; n_acc += 1
    # status / location Bob ki database se (zyada taaza)
    db = os.path.join(sysd, ".data", "bob.db")
    pages = []
    if os.path.exists(db):
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            for (i, st, pl, cr, ipl, grp) in con.execute(
                    "select id,status,primary_location,creation_date,ip_location,acc_group from ACC_ACTIVE"):
                if str(i).isdigit() and str(i) in accs:
                    r = accs[str(i)]
                    for k, v in (("status", st), ("primary_loc", pl), ("created", cr), ("ip_loc", ipl), ("group", grp)):
                        if v:
                            r[k] = v
        except Exception as e:
            log(f"[Bob] ACC_ACTIVE: {e}")
        # 4) pages + schedule  (Bob ka 'Enable Post' page_N.config mein)
        en_map, dash_map = {}, {}
        for f in glob.glob(os.path.join(sysd, ".data", "pages", "page_*.config")):
            try:
                pc_ = json.load(open(f, encoding="utf-8"))
                for nm_, v_ in (pc_.get("reels") or {}).items():
                    if isinstance(v_, dict):
                        en_map[(int(pc_.get("id", -1) if str(pc_.get("id", "")).isdigit() else -1), nm_)] = bool(v_.get("post_enable"))
                        dash_map[(int(pc_.get("id", -1) if str(pc_.get("id", "")).isdigit() else -1), nm_)] = v_.get("dashboard") or {}
            except Exception:
                pass
        try:
            old = {(p.get("ld"), p.get("uid") or p.get("name")): p for p in ld_pages()}
            for (i, uid, name, st, flags, ptime, reel_dir, photo_dir, video_dir, story_dir, rcfg, wcfg) in con.execute(
                    "select id,uid,name,status,post_flags,post_time,post_reel_folder,post_photo_folder,post_video_folder,"
                    "post_story_folder,post_reel_config,post_weekly_config from PAGE_POST"):
                try:
                    times = [f"{int(h):02d}:{int(m):02d}" for h, m in json.loads(ptime or "[]")]
                except Exception:
                    times = []
                try:
                    fl = json.loads(flags or "[]")
                except Exception:
                    fl = []
                kinds = []
                for row_f in fl:
                    kinds.append([k for k, on in zip(("reel", "photo", "story", "video", "text"), row_f) if on])
                try:
                    rc = json.loads(rcfg or "{}")
                except Exception:
                    rc = {}
                try:
                    wk = json.loads(wcfg or "{}")
                except Exception:
                    wk = {}
                fix = lambda p_: "" if (p_ or "").strip() in ("", "E") else p_
                p = old.get((int(i), uid or name), {})
                p.update({"ld": int(i), "uid": uid or "", "name": name or "", "status": st or "",
                          "reel_dir": fix(reel_dir), "photo_dir": fix(photo_dir), "video_dir": fix(video_dir),
                          "story_dir": fix(story_dir),
                          "slots": [{"time": t, "kinds": (kinds[n] if n < len(kinds) else ["reel"])} for n, t in enumerate(times)],
                          "post_num": int(rc.get("post_num", 1) or 1), "upload_wait": int(rc.get("upload_wait", 30) or 30),
                          "delete": bool(rc.get("delete_after_post")), "caption": rc.get("caption", ""),
                          "caption_file": bool(rc.get("caption_file_only")), "hashtag": rc.get("hashtag", ""),
                          "days": [bool(wk.get(d, True)) for d in ("monday", "tuesday", "wednesday", "thursday",
                                                                    "friday", "saturday", "sunday")]})
                d_ = dash_map.get((int(i), name)) or {}
                if d_:
                    p.update({"followers": d_.get("follower", ""), "reach": d_.get("reach", ""), "engage": d_.get("engage", ""),
                              "monet": d_.get("monetize", ""), "page_status": d_.get("status", ""),
                              "posts_count": d_.get("posts_count", ""), "earning": d_.get("earning", ""),
                              "last_update": d_.get("update", ""), "ip_loc": d_.get("ip_location", "")})
                if d_ and name:
                    try:
                        _ps = page_stats_load().get(name, {})
                        if not _ps.get("followers"):
                            page_stats_set(name, followers=d_.get("follower"), reach=d_.get("reach"), engage=d_.get("engage"),
                                           monetization=d_.get("monetize"), status=d_.get("status"))
                    except Exception:
                        pass
                if (int(i), name) in en_map:
                    p["enabled"] = en_map[(int(i), name)] and bool(p.get("reel_dir"))
                else:
                    p.setdefault("enabled", False)
                p.setdefault("id", f"{i}-{uid or name}")
                old_ = _old_pages.get(p.get("id"))
                if old_ and old_.get("user_edited"):
                    # Danish ne hamare app mein badla tha — wo cheezein Bob import se wapas na badlein
                    for k_ in ("post_num", "upload_wait", "slots", "days", "delete", "reel_dir", "caption", "hashtag",
                               "caption_file", "enabled", "user_edited"):
                        if k_ in old_:
                            p[k_] = old_[k_]
                pages.append(p)
        except Exception as e:
            log(f"[Bob] pages: {e}")
        con.close()
    ld_save_accounts(accs)
    if pages:
        ld_save_pages(pages)
    log(T(f"[Bob] Imported: {n_acc} IDs, {len(pages)} pages, {len(cfg.get('groups', []))} groups.",
          f"[Bob] Import ho gaya: {n_acc} IDs, {len(pages)} pages, {len(cfg.get('groups', []))} groups."))
    return n_acc, len(pages), len(cfg.get("groups", []))


# ---------- LD runtime helpers ----------
def ld_wait_boot(idx, timeout=180, stop=None):
    end = time.time() + timeout
    while time.time() < end:
        if stop and stop():
            return False
        out = LD.adb(idx, "shell getprop sys.boot_completed", timeout=15) or ""
        if out.strip().endswith("1"):
            return True
        time.sleep(3)
    return False


def _ld_bobip(idx):
    """Bob ki BobIP app LD mein ho to (curl nahi hota) us se IP lo — /sdcard/Download/bob_ip.txt"""
    import re as _re
    try:
        out = LD.adb(idx, "shell pm list packages bob", timeout=20) or ""
        pk = [l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("package:") and "ip" in l.lower()]
        if not pk:
            return None
        LD.adb(idx, "shell rm -f /sdcard/Download/bob_ip.txt")
        LD.adb(idx, f"shell monkey -p {pk[0]} -c android.intent.category.LAUNCHER 1", timeout=20)
        txt = ""
        for _ in range(8):
            time.sleep(2)
            txt = LD.adb(idx, "shell cat /sdcard/Download/bob_ip.txt", timeout=15) or ""
            if "No such file" not in txt and len(txt.strip()) > 5:
                break
        LD.adb(idx, f"shell am force-stop {pk[0]}")
        def g(*keys):
            for k in keys:
                m = _re.search(r'"?' + k + r'"?\s*[:=]\s*"?([^",\n}]+)', txt, _re.I)
                if m:
                    return m.group(1).strip()
            return ""
        ip = g("query", "ip") or (_re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", txt) or [""])[0]
        cc = g("countryCode", "country_code", "cc")
        if not cc:
            c = g("country")
            cc = c[:2].upper() if c else ""
        if ip or cc:
            return {"cc": cc.upper()[:2], "city": g("city"), "ip": ip}
    except Exception:
        pass
    return None


def ld_ip_country(idx):
    """LD ke andar se IP ka mulk (curl/wget, jo mile; warna Bob ki BobIP app)."""
    r = _ld_ip_country_net(idx)
    return r or _ld_bobip(idx)


def _ld_ip_country_net(idx):
    for cmd in ('shell curl -s -m 12 "http://ip-api.com/line/?fields=countryCode,city,query"',
                'shell wget -q -T 12 -O - "http://ip-api.com/line/?fields=countryCode,city,query"'):
        out = (LD.adb(idx, cmd, timeout=25) or "").strip().splitlines()
        out = [x.strip() for x in out if x.strip()]
        if len(out) >= 2 and len(out[0]) == 2:
            return {"cc": out[0], "city": out[1] if len(out) > 2 else "", "ip": out[-1]}
    return None


def ld_apply_hw(idx, cfg):
    try:
        LD._run(["modify", "--index", str(idx), "--cpu", str(cfg.get("cpu", 3)), "--memory", str(cfg.get("ram", 3072)),
                 "--resolution", "540,960,240"], timeout=30)
    except Exception:
        pass


def ld_arrange(cfg=None):
    """Bob jaisa size: har LD khidki screen ki aadhi unchai (2 qataar), chaurai 9:16 ke hisaab se,
    upar-left se ek ke baad ek (har qataar mein 'per row' tak)."""
    cfg = cfg or ld_cfg()
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        rect = wintypes.RECT()
        u.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)          # SPI_GETWORKAREA (taskbar ke baghair)
        wa_w, wa_h = rect.right - rect.left, rect.bottom - rect.top
        h = max(400, wa_h // 2)
        w = int(h * 0.61)                                                 # 9:16 screen + LD ki side toolbar
        per = max(1, int(cfg.get("perrow", 6)))
        out = LD._run(["list2"]) or ""
        slot = 0
        for line in out.splitlines():
            parts = line.split(",")
            if len(parts) < 5 or not parts[0].strip().isdigit():
                continue
            if parts[4].strip() in ("0", "", "-1"):
                continue
            try:
                hwnd = int(parts[2])
            except Exception:
                continue
            if not hwnd:
                continue
            col, row = slot % per, (slot // per) % 2
            u.MoveWindow(hwnd, rect.left + col * w, rect.top + row * h, w, h, True)
            slot += 1
        return
    except Exception:
        pass
    LD._run(["sortWnd"], timeout=20)


def _ld_video_files(folder):
    if not folder or not os.path.isdir(folder):
        return []
    ex = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm")
    return sorted([os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(ex)])


def ld_caption_for(page, path):
    """Bob jaisa: 'caption from file' = video ke naam wali .txt; warna caption box (spintax) + hashtags."""
    cap = ""
    if page.get("caption_file"):
        txt = os.path.splitext(path)[0] + ".txt"
        if os.path.exists(txt):
            try:
                cap = open(txt, encoding="utf-8", errors="ignore").read().strip()
            except Exception:
                cap = ""
        if not cap:
            cap = os.path.splitext(os.path.basename(path))[0].replace("_", " ").strip()
    if not cap and page.get("caption"):
        cap = spin(page["caption"])
    if page.get("hashtag"):
        cap = (cap + " " + spin(page["hashtag"])).strip()
    return cap[:2000]


class LDRunner:
    """Bob ka Play button: N LD ek saath, har LD par kaam (post / active), report."""

    def __init__(self, app, log):
        self.app, self.log = app, log
        self.stop = threading.Event()
        self.running = {}            # idx -> activity text
        self.started = None

    def is_stopped(self):
        return self.stop.is_set() or getattr(self.app, "stop_flag", threading.Event()).is_set()

    def set_act(self, idx, text):
        self.running[idx] = text
        try:
            self.app.after(0, self.app._ldp_running_refresh)
        except Exception:
            pass

    def run(self, jobs):
        """jobs: list of (idx, [tasks]) — task = ("post", page) / ("active", None)"""
        cfg = ld_cfg()
        self.started = time.time()
        ld_new_batch()
        limit = max(1, int(cfg.get("running", 8)))
        pending = list(jobs)
        threads = []
        self.log(T(f"=== LDPlayer START: {len(jobs)} LD, {limit} at once ===", f"=== LDPlayer START: {len(jobs)} LD, {limit} ek saath ==="))
        while (pending or threads) and not self.is_stopped():
            threads = [t for t in threads if t.is_alive()]
            while pending and len(threads) < limit and not self.is_stopped():
                idx, tasks = pending.pop(0)
                t = threading.Thread(target=self._one, args=(idx, tasks, cfg), daemon=True)
                t.start(); threads.append(t)
                if cfg.get("between_on", True):
                    self.stop.wait(max(0, int(cfg.get("between", 20))))
            time.sleep(1)
        for t in threads:
            t.join(timeout=5)
        if cfg.get("close_all_stop") and self.is_stopped():
            LD._run(["quitall"], timeout=60)
        self.log(T("=== LDPlayer finished ===", "=== LDPlayer khatam ==="))
        try:
            self.app.after(0, self.app._ldp_done)
        except Exception:
            pass

    def _one(self, idx, tasks, cfg):
        acc = ld_accounts().get(str(idx), {})
        nm = acc.get("name") or f"LD-{idx}"
        tag = f"[LD {idx} {nm}]"
        try:
            self.set_act(idx, T("Starting…", "Shuru…"))
            if cfg.get("adv"):
                ld_apply_hw(idx, cfg)
            LD.launch(idx)
            if not ld_wait_boot(idx, 240, self.is_stopped):
                self.log(f"{tag} " + T("did not boot", "boot nahi hua"))
                ld_report_add({"ld": idx, "account": nm, "activity": "Start", "status": "-", "error": "Boot timeout"})
                return
            if cfg.get("arrange"):
                ld_arrange(cfg)
            self.set_act(idx, T("Waiting after boot", "Boot ke baad intezaar"))
            self.stop.wait(int(cfg.get("wait_boot", 20)))
            ipinfo = None
            if cfg.get("check_ip"):
                ipinfo = ld_ip_country(idx)
                if ipinfo:
                    ld_update_acc(idx, ip_loc=f"{ipinfo['city']}, {ipinfo['cc']}".strip(", "))
                    self.log(f"{tag} IP: {ipinfo.get('ip')} {ipinfo.get('city')}, {ipinfo.get('cc')}")
                if cfg.get("block_ip") and ipinfo and ipinfo.get("cc") == "PK":
                    self.log(f"{tag} ⛔ " + T("Pakistan IP — skipped (VPN off?)", "Pakistan IP — chhor diya (VPN band?)"))
                    ld_report_add({"ld": idx, "account": nm, "ip": "PK", "activity": "Check IP", "status": "-",
                                   "error": "Blocked IP (PK)"})
                    return
            iploc = (f"{ipinfo['city']}, {ipinfo['cc']}" if ipinfo else acc.get("ip_loc", ""))
            for kind, obj in tasks:
                if self.is_stopped():
                    break
                if kind == "post":
                    self._post_page(idx, obj, tag, iploc)
                elif kind in ("dashboard", "delete_posts", "join_group"):
                    p_, extra_ = obj
                    self.set_act(idx, f"{kind} ({p_.get('name')})")
                    ok, msg = ld_page_task(idx, p_, kind, extra_, lambda m: self.log(f"{tag} {m}"), self.is_stopped)
                    ld_report_add({"ld": idx, "account": p_.get("name"), "ip": iploc,
                                   "activity": {"dashboard": "Check Dashboard", "delete_posts": "Delete Posts",
                                                "join_group": "Join Group"}[kind],
                                   "status": "OK" if ok else "-", "error": "" if ok else msg, "posted": msg if ok else ""})
                    try:
                        self.app.after(0, self.app._ldp_pm_refresh)
                    except Exception:
                        pass
                elif kind == "active":
                    self.set_act(idx, "Active")
                    ok = ld_active(idx, cfg.get("active") or {}, self.log, self.is_stopped)
                    ld_report_add({"ld": idx, "account": nm, "ip": iploc, "activity": "Active",
                                   "status": "OK" if ok else "-", "error": "" if ok else "see log"})
            n = int(cfg.get("runs", 0)) + 1
            ld_save_cfg(runs=n)
            if cfg.get("clear_cache_n") and n % int(cfg["clear_cache_n"]) == 0:
                LD.adb(idx, "shell pm trim-caches 999G", timeout=60)
        except Exception as e:
            self.log(f"{tag} error: {e}")
            ld_report_add({"ld": idx, "account": nm, "activity": "Error", "status": "-", "error": str(e)[:150]})
        finally:
            self.running.pop(idx, None)
            try:
                self.app.after(0, self.app._ldp_running_refresh)
            except Exception:
                pass
            if cfg.get("close_after", True):
                LD.quit(idx)

    def _post_page(self, idx, page, tag, iploc):
        pname = page.get("name", "")
        folder = page.get("reel_dir", "")
        files = _ld_video_files(folder)
        want = max(1, int(page.get("post_num", 1)))
        done = 0
        if not files:
            self.log(f"{tag} {pname}: " + T(f"no files in {folder}", f"{folder} mein files nahi"))
            ld_report_add({"ld": idx, "account": pname, "ip": iploc, "activity": "Reel Post", "status": "-",
                           "error": f"No files: {folder}", "posted": f"0|{want}"})
            return
        todo = []
        for f in files:
            h = file_hash(f)
            if is_uploaded(pname, h):
                continue
            todo.append((f, h))
            if len(todo) >= want:
                break
        if not todo:
            ld_report_add({"ld": idx, "account": pname, "ip": iploc, "activity": "Reel Post", "status": "-",
                           "error": "Duplicate reel video (all files already posted)", "posted": f"0|{want}",
                           "files": len(files)})
            return
        err = ""
        for f, h in todo:
            if self.is_stopped():
                break
            self.set_act(idx, f"Reel → {pname} ({done + 1}/{len(todo)})")
            cap = ld_caption_for(page, f)
            purl = (f"fb://page/{page['uid']}" if page.get("uid") else None)
            ok, msg = LD.fb_post_reel_bob(idx, f, cap, log=lambda m: self.log(f"{tag} {m}"), page_name=pname,
                                          page_url=purl, set_act=lambda t: self.set_act(idx, f"{t} ({pname})"),
                                          stop=self.is_stopped)
            self.log(f"{tag} {pname}: {os.path.basename(f)} → {'OK' if ok else 'ERROR'} — {msg}")
            if not ok:
                err = msg
                add_page_history(pname, f, "fail", msg)
                break        # Danish: koi kadam atke to page wahin ruk jaye — agli video try nahi
            if ok:
                done += 1
                mark_uploaded(pname, h)
                add_page_history(pname, f, "success", "")
                if page.get("delete"):
                    try:
                        os.remove(f)
                        t_ = os.path.splitext(f)[0] + ".txt"
                        if os.path.exists(t_):
                            os.remove(t_)
                    except Exception:
                        pass
                self.stop.wait(max(5, int(page.get("upload_wait", 30))))
        if done and not self.is_stopped():
            try:
                self.set_act(idx, f"Load dashboard ({pname})")
                ld_read_dashboard(idx, page, lambda m: self.log(f"{tag} {m}"))
            except Exception as e_:
                self.log(f"{tag} dashboard: {e_}")
        ld_report_add({"ld": idx, "account": pname, "ip": iploc, "activity": "Reel Post", "status": "OK" if done else "-",
                       "error": err, "posted": f"{done}|{len(todo)}", "files": len(files) - done})
        LD.adb(idx, f"shell am force-stop {LD.FB_PKG}")
        self.log(f"{tag} {pname}: reel {done}/{len(todo)}")


def ld_read_dashboard(idx, page, log=print):
    """Bob: 'Load dashboard' + 'Load monetize' — page par switch ho chuka ho. Followers/Reach/Engage/Monetize."""
    import re as _re
    LD.open_url(idx, "fb://professional_dashboard"); time.sleep(8)
    x = LD.ui_xml(idx)
    if "Dashboard" not in x:
        LD.open_facebook(idx); LD.fb_wait_home(idx, 30)
        LD.tap_text(idx, desc="Professional dashboard") or LD.tap_text(idx, text="Professional dashboard"); time.sleep(8)
        x = LD.ui_xml(idx)
    texts = [t for t in _re.findall(r'(?:text|content-desc)="([^"]+)"', x) if t.strip()]
    blob = " | ".join(texts)
    res = {}
    m = _re.search(r"([\d.,]+[KM]?)\s+followers", blob, _re.I)
    if m:
        res["followers"] = m.group(1)
    for key, lab_ in (("reach", "Views|Reach"), ("engage", "Engagement|Interactions")):
        mm = _re.search(r"(?:" + lab_ + r")\s*\|\s*([\d.,]+[KM]?)", blob, _re.I) or \
             _re.search(r"([\d.,]+[KM]?)\s*\|\s*(?:" + lab_ + r")", blob, _re.I)
        if mm:
            res[key] = mm.group(1)
    LD.open_url(idx, "fb://professional_dashboard/monetization"); time.sleep(7)
    mx = LD.ui_xml(idx).lower()
    if "how do you want to earn" in mx or "where to start" in mx:
        res["monet"] = "[Setup]"
    for nm_, key_ in (("stars", "Star"), ("subscriptions", "Subscriptions"), ("content monetization", "Content Monetization"),
                      ("in-stream", "In-stream ads")):
        if nm_ in mx and ("onboarded" in mx or "eligible" in mx or "earning" in mx):
            res["monet"] = key_
    res["last_update"] = time.strftime("%Y-%m-%d")
    lst = ld_pages()
    for p in lst:
        if p.get("id") == page.get("id"):
            p.update(res)
    ld_save_pages(lst)
    page_stats_set(page.get("name", ""), followers=res.get("followers"), reach=res.get("reach"),
                   engage=res.get("engage"), monetization=res.get("monet"))
    return res


def ld_page_task(idx, page, kind, extra, log=print, stop=None):
    """Page Manager 'Run Page' kaam (LD par): Check Dashboard / Delete posts / Join group. Return (ok, msg)."""
    import re as _re
    stop = stop or (lambda: False)
    pname = page.get("name", ""); purl = f"fb://page/{page['uid']}" if page.get("uid") else None
    W, H = LD.screen_size(idx)
    LD.adb(idx, f"shell am force-stop {LD.FB_PKG}"); LD.open_facebook(idx)
    if not LD.fb_wait_home(idx, 70):
        return False, "Facebook home not loaded"
    if not LD.fb_switch_page(idx, pname, purl, log=log):
        return False, f"Could not switch to {pname}"
    if kind == "dashboard":
        res = ld_read_dashboard(idx, page, log)
        return True, ", ".join(f"{k}={v}" for k, v in res.items() if k != "last_update") or "opened"
    if kind == "join_group":
        ok_n = 0
        for g in [g.strip() for g in str(extra or "").replace("\n", ",").split(",") if g.strip()]:
            if stop():
                break
            gid = _re.search(r"groups/([^/?#]+)", g)
            url = f"fb://group/{gid.group(1) if gid else g}"
            LD.open_url(idx, url); time.sleep(8)
            if LD.tap_text(idx, text="Join group", log=log) or LD.tap_text(idx, text="Join", log=log):
                ok_n += 1; time.sleep(4)
                LD.tap_text(idx, text="Submit"); LD.tap_text(idx, text="Not now")
            time.sleep(6)
        return ok_n > 0, f"joined {ok_n}"
    if kind == "delete_posts":
        want = int(extra or 0); done = 0; miss = 0          # want 0 = SAARI posts
        if purl:
            LD.open_url(idx, purl); time.sleep(8)
        for _ in range(want * 3 if want else 6000):
            if stop() or (want and done >= want) or miss >= 8:
                break
            x = LD.ui_xml(idx)
            more = LD._nodes(x, desc="More options") or LD._nodes(x, desc="Actions for this post")
            more = [n for n in more if n[1] > H * 0.25]
            if not more:
                miss += 1
                LD.swipe(idx, W // 2, int(H * 0.8), W // 2, int(H * 0.35), 400); time.sleep(3); continue
            miss = 0
            LD.tap(idx, more[0][0], more[0][1]); time.sleep(3)
            x = LD.ui_xml(idx)
            d = LD._nodes(x, text="Move to trash") or LD._nodes(x, text="Delete post") or LD._nodes(x, text="Delete")
            if not d:
                LD.back(idx); time.sleep(2)
                LD.swipe(idx, W // 2, int(H * 0.8), W // 2, int(H * 0.45), 400); time.sleep(3); continue
            LD.tap(idx, d[0][0], d[0][1]); time.sleep(3)
            x = LD.ui_xml(idx)
            c = LD._nodes(x, text="Move", contains=False) or LD._nodes(x, text="Delete", contains=False) \
                or LD._nodes(x, text="MOVE", contains=False) or LD._nodes(x, text="DELETE", contains=False)
            if c:
                LD.tap(idx, c[-1][0], c[-1][1]); done += 1; log(f"  deleted post {done}/{want}"); time.sleep(5)
        return done > 0, f"deleted {done}/{want or 'all'}"
    return False, "unknown task"


def ld_active(idx, a, log=print, stop=None):
    """Bob 'Active' (LD par): notifications, feed, stories, videos, reels, friends, reactions — insaan ki tarah waqfe."""
    import random as _r
    stop = stop or (lambda: False)
    tag = f"[LD {idx}]"
    W, H = LD.screen_size(idx)
    def pause():
        d = a.get("delay") or [20, 35]
        end = time.time() + _r.uniform(min(d), max(d)) / 4
        while time.time() < end and not stop():
            time.sleep(1)
    def scroll_for(minutes):
        end = time.time() + minutes * 60
        while time.time() < end and not stop():
            LD.swipe(idx, W // 2, int(H * 0.78), W // 2, int(H * 0.28), _r.randint(250, 600))
            time.sleep(_r.uniform(2.5, 7))
    def mins(v):
        return _r.uniform(float(v[1]), float(v[2] if len(v) > 2 else v[1]))
    try:
        loops = max(1, int(a.get("loop", 1)))
        for lp in range(loops):
            LD.open_facebook(idx); time.sleep(8)
            if a.get("notif", [0])[0] and not stop():
                log(f"{tag} notifications")
                LD.tap_text(idx, desc="Notifications") or LD.tap_text(idx, text="Notifications")
                time.sleep(4); scroll_for(0.3); LD.back(idx); pause()
            if a.get("feed", [0])[0] and not stop():
                m = mins(a["feed"]); log(f"{tag} feed {m:.1f} min")
                LD.tap_text(idx, desc="Home") ; time.sleep(3)
                n_react = int(a.get("react", [0, 0])[1]) if a.get("react", [0])[0] else 0
                end = time.time() + m * 60
                while time.time() < end and not stop():
                    LD.swipe(idx, W // 2, int(H * 0.78), W // 2, int(H * 0.30), _r.randint(250, 600))
                    time.sleep(_r.uniform(3, 7))
                    if n_react and _r.random() < 0.25 and LD.tap_text(idx, desc="Like"):
                        n_react -= 1; log(f"{tag} like")
                pause()
            if a.get("stories", [0])[0] and not stop():
                log(f"{tag} stories")
                if LD.tap_text(idx, desc="story"):
                    end = time.time() + mins(a["stories"]) * 60
                    while time.time() < end and not stop():
                        time.sleep(_r.uniform(4, 8)); LD.tap(idx, int(W * 0.9), H // 2)
                    LD.back(idx)
                pause()
            if a.get("videos", [0])[0] and not stop():
                log(f"{tag} videos")
                if LD.tap_text(idx, desc="Video") or LD.tap_text(idx, desc="Watch"):
                    time.sleep(4); scroll_for(mins(a["videos"])); LD.back(idx)
                pause()
            if a.get("reels", [0])[0] and not stop():
                log(f"{tag} reels")
                if LD.tap_text(idx, desc="Reels") or LD.tap_text(idx, text="Reels"):
                    end = time.time() + mins(a["reels"]) * 60
                    while time.time() < end and not stop():
                        time.sleep(_r.uniform(6, 15)); LD.swipe(idx, W // 2, int(H * 0.8), W // 2, int(H * 0.2), 300)
                    LD.back(idx)
                pause()
            if (a.get("confirm", [0])[0] or a.get("add", [0])[0]) and not stop():
                LD.open_url(idx, "fb://friends"); time.sleep(6)
                n = int(a.get("confirm", [0, 0])[1]) if a.get("confirm", [0])[0] else 0
                c = 0
                while c < n and not stop() and LD.tap_text(idx, text="Confirm"):
                    c += 1; time.sleep(_r.uniform(2, 5))
                if c:
                    log(f"{tag} confirmed {c} friend request(s)")
                n = int(a.get("add", [0, 0])[1]) if a.get("add", [0])[0] else 0
                c = 0
                tries = 0
                while c < n and tries < 6 and not stop():
                    if LD.tap_text(idx, text="Add friend"):
                        c += 1; time.sleep(_r.uniform(4, 9))
                    else:
                        LD.swipe(idx, W // 2, int(H * 0.75), W // 2, int(H * 0.35), 400); time.sleep(2); tries += 1
                if c:
                    log(f"{tag} sent {c} friend request(s)")
                pause()
        LD.home(idx)
        return True
    except Exception as e:
        log(f"{tag} active error: {e}")
        return False



def totp_now(secret, digits=6, period=30):
    """2FA secret key se abhi ka 6-digit OTP banao (TOTP, Google Authenticator jaisa).
    Koi internet/2fa.live ki zaroorat nahi."""
    import base64, hmac, hashlib, struct, time as _t
    s = (secret or "").strip().replace(" ", "").replace("-", "").upper()
    if not s:
        return ""
    # base32 padding
    s += "=" * ((8 - len(s) % 8) % 8)
    try:
        key = base64.b32decode(s, casefold=True)
    except Exception:
        return ""
    counter = int(_t.time()) // period
    msg = struct.pack(">Q", counter)
    h = hmac.new(key, msg, hashlib.sha1).digest()
    off = h[-1] & 0x0F
    code = (struct.unpack(">I", h[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def spin(text):
    """Spintax: {Hi|Hey|Holla} me se random choose. Nested bhi chalega."""
    import re
    if not text:
        return ""
    pattern = re.compile(r"\{([^{}]*)\}")
    while True:
        m = pattern.search(text)
        if not m:
            break
        choice = random.choice(m.group(1).split("|"))
        text = text[:m.start()] + choice + text[m.end():]
    return text


_NOT_NAMES = {"facebook", "notifications", "chats", "home", "manage profile", "edit profile", "your profile", "profile",
              "friends", "menu", "watch", "video", "reels", "marketplace", "groups", "gaming", "see all", "create",
              "messenger", "feeds", "pages", "news feed", "log in", "log into facebook", "welcome", "settings",
              "settings & privacy", "account", "accounts center", "professional dashboard", "meta",
              # profile page ke hisson ke naam — kabhi insaan ka naam nahi (Danish: "Post", "Personal details")
              "post", "posts", "personal details", "details", "about", "intro", "photos", "videos", "more",
              "overview", "work and education", "places lived", "contact and basic info", "contact info",
              "basic info", "family and relationships", "details about you", "life events", "featured",
              "highlights", "stories", "mentions", "check-ins", "followers", "following", "likes", "all",
              "create post", "manage posts", "list view", "grid view", "filters", "photo", "reel", "live video",
              "links", "hobbies", "music", "sports", "travel", "events", "reviews", "about you", "your posts",
              "people you may know", "suggested for you", "sponsored", "privacy", "search", "explore", "memories",
              "saved", "feeds", "edit", "add to story", "message", "follow", "add friend", "notifications"}
_NOT_NAME_WORDS = ("details", "posts", "privacy", "settings", "dashboard", "profile", "friends", "photos",
                   "videos", "notifications", "story", "stories", "marketplace", "messenger", "followers")


def valid_fb_name(t, acc=None):
    """Asli insaani naam hai? 'Facebook', menu ke lafz, email, numbers wagaira — NAHI."""
    import re as _re
    if not t:
        return ""
    t = _re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", str(t)).split("\n")[0].strip()
    t = _re.sub(r"^\(\d+\)\s*", "", t)
    t = t.split("|")[0].strip()
    t = _re.sub(r"\s*[-–·]\s*facebook$", "", t, flags=_re.I).strip()
    low = " ".join(t.lower().split())
    if not low or len(low) < 2 or len(low) > 60:
        return ""
    if low in _NOT_NAMES or "facebook" in low or "@" in low or "http" in low or "/" in low:
        return ""
    if low.startswith(("log in", "sign up", "welcome", "see more", "what's on your mind", "create ", "personal ",
                       "edit ", "add ", "see all", "manage ")):
        return ""
    if any(w in low.split() for w in _NOT_NAME_WORDS):
        return ""
    if sum(ch.isdigit() for ch in low) > 2:
        return ""
    if acc:
        em = (acc.get("email") or "").lower().split("@")[0]
        if em and low.replace(" ", "") == em and " " not in low:
            return ""          # email ka hissa — naam nahi
    if not any(ch.isalpha() for ch in low):
        return ""
    return t


class Automation:
    def __init__(self, log=print, headless=False, browser_cfg=None):
        self._raw_log = log
        self.log = self._log_pref
        self.headless = headless
        self.browser_cfg = browser_cfg or {"browser": "chromium", "browser_path": ""}
        self._pw = None
        self.context = None
        self.page = None
        self.current_acc = None
        self.upload_wait = None   # (min,max) seconds; None = default
        self.last_error = ""
        self.target_page = None   # {name,url} — jis page par post karni hai

    def _log_pref(self, msg):
        """Har line ke aage ID ka naam — 3 IDs ek sath chalein to pata chale kaun si line kis ki hai."""
        try:
            acc = getattr(self, "current_acc", None)
            if acc and isinstance(msg, str):
                st = msg.lstrip()
                if st and not st.startswith("[") and not st.startswith("==="):
                    msg = f"[{acc.get('name', '')}] " + st
        except Exception:
            pass
        self._raw_log(msg)

    def _goto(self, url, **kw):
        """page.goto — Facebook ka apna redirect (?_ps=dest_url waghera) beech mein aaye to error na bane."""
        kw.setdefault("wait_until", "domcontentloaded")
        for attempt in range(3):
            try:
                return self.page.goto(url, **kw)
            except Exception as e:
                msg = str(e)
                if "interrupted by another navigation" in msg or "ERR_ABORTED" in msg or "frame was detached" in msg:
                    time.sleep(3)
                    try:
                        self.page.wait_for_load_state("domcontentloaded", timeout=20000)
                    except Exception:
                        pass
                    if attempt == 0 and "interrupted by another navigation" in msg:
                        return None            # FB ne khud redirect kar diya — page khul chuka
                    continue
                if attempt < 1 and ("Timeout" in msg or "timeout" in msg):
                    continue
                raise
        return None

    def start(self, account):
        self.current_acc = account
        self._pw = sync_playwright().start()

        # ---- ixBrowser mode: profile ixBrowser kholega (apna IP + fingerprint) ----
        cfg = self.browser_cfg or {}
        if cfg.get("use_ixbrowser") or cfg.get("browser") == "ixbrowser":
            api_ok = _ix_api_up()
            if api_ok and self._start_ixbrowser(account):
                return
            if self._start_ix_free(account):
                return
            if not api_ok:
                self.log(T(f"[{account['name']}] ixBrowser API is off (free plan). Open this ID's profile once in ixBrowser, "
                           f"then press 'Capture open ixBrowser profiles' in Accounts.",
                           f"[{account['name']}] ixBrowser API band hai (free plan). Is ID ka profile ek dafa ixBrowser mein kholein, "
                           f"phir Accounts mein 'Capture open ixBrowser profiles' dabayein."))
            self.log(T(f"[{account['name']}] Could not connect to ixBrowser — using normal browser.", f"[{account['name']}] ixBrowser se connect nahi hua — normal browser par chal rahe hain."))

        b0 = cfg.get("browser", "fbbrowser")
        if b0 in ("fbbrowser", "chromium", "") or b0 is None:
            self.context, self._grid_slot = fb_browser_launch(self._pw, account, cfg, self.headless, self.log)
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
            restore_login_cookies(self.context, account, self.log)
            return

        user_dir = session_dir_for(account["id"])

        launch_kwargs = dict(
            user_data_dir=user_dir,
            headless=self.headless,
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        # Har ID ka apna proxy (alag IP) — account safe rakhne ke liye
        proxy = parse_proxy(account.get("proxy", ""))
        if proxy:
            launch_kwargs["proxy"] = proxy
            self.log(T(f"[{account['name']}] Using proxy: {proxy['server']}", f"[{account['name']}] Proxy use ho raha hai: {proxy['server']}"))
        # Browser choice: bundled chromium (default), Chrome, Edge, ya custom path
        b = (self.browser_cfg or {}).get("browser", "chromium")
        path = (self.browser_cfg or {}).get("browser_path", "")
        if b == "chrome":
            launch_kwargs["channel"] = "chrome"
        elif b == "msedge":
            launch_kwargs["channel"] = "msedge"
        elif b == "custom" and path:
            launch_kwargs["executable_path"] = path
        try:
            self.context = self._pw.chromium.launch_persistent_context(**launch_kwargs)
        except Exception as e:
            self.log(T(f"[{account['name']}] '{b}' browser did not open ({e}). Falling back to default Chromium.", f"[{account['name']}] '{b}' browser nahi khula ({e}). Default Chromium par chal rahe hain."))
            launch_kwargs.pop("channel", None)
            launch_kwargs.pop("executable_path", None)
            self.context = self._pw.chromium.launch_persistent_context(**launch_kwargs)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.log(T(f"[{account['name']}] Browser opened.", f"[{account['name']}] Browser khul gaya."))

    def _resolve_ix_profile(self, client, value):
        """value ID (number) ho to wahi; warna profile NAME se ID dhoondo."""
        value = str(value).strip()
        if value.isdigit():
            return value
        # naam se match — saari profiles list karke dekho
        try:
            page = 1
            while True:
                lst = client.get_profile_list(page=page, limit=100)
                if not lst:
                    break
                for p in lst:
                    nm = str(p.get("name", p.get("title", ""))).strip()
                    if nm.lower() == value.lower():
                        return str(p.get("profile_id", p.get("id", "")))
                if len(lst) < 100:
                    break
                page += 1
        except Exception as e:
            self.log(T(f"Could not get profile list: {e}", f"Profile list nahi mili: {e}"))
        return None

    def _ix_auto_create(self, account):
        """ixBrowser me is ID ke naam se naya profile banao aur uska ID save karo."""
        try:
            from ixbrowser_local_api.entities import Profile
            name = account.get("name") or account.get("email")
            # Pehle se isi naam ka profile ho to wahi use karo
            existing = self._resolve_ix_profile(self._ix_client, name)
            if existing:
                update_account(account["id"], ix_profile=str(existing))
                return str(existing)
            p = Profile()
            p.name = name
            p.site_url = "https://www.facebook.com/"
            p.username = account.get("email", "")
            p.password = account.get("password", "")
            if account.get("twofa"):
                p.tfa_secret = account.get("twofa")
            res = self._ix_client.create_profile(p)
            pid = None
            if isinstance(res, dict):
                pid = res.get("profile_id") or res.get("id")
            elif res:
                pid = res
            if pid:
                update_account(account["id"], ix_profile=str(pid))
                account["ix_profile"] = str(pid)
                self.log(T(f"[{account['name']}] New ixBrowser profile created: {pid}",
                           f"[{account['name']}] Naya ixBrowser profile bana: {pid}"))
                return str(pid)
            msg = getattr(self._ix_client, "message", "")
            self.log(f"ixBrowser create_profile: {msg}")
        except Exception as e:
            self.log(f"ixBrowser create error: {e}")
        return None

    def _start_ixbrowser(self, account):
        """ixBrowser local API se profile kholo aur CDP par connect karo."""
        pid = account.get("ix_profile", "").strip()
        try:
            from ixbrowser_local_api import IXBrowserClient
        except Exception:
            self.log(T("ixbrowser-local-api package not found. (should have auto-installed)", "ixbrowser-local-api package nahi mila. (auto-install hona chahiye tha)"))
            return False
        try:
            self._ix_client = IXBrowserClient()
            if not pid:
                # Profile set nahi — is ID ke liye ixBrowser me khud naya profile banao
                pid = self._ix_auto_create(account)
                if not pid:
                    self.log(T(f"[{account['name']}] Could not create an ixBrowser profile automatically.",
                               f"[{account['name']}] ixBrowser profile khud nahi ban saka."))
                    return False
            resolved = self._resolve_ix_profile(self._ix_client, pid)
            if not resolved:
                self.log(T(f"[{account['name']}] No ixBrowser profile found with name/ID '{pid}'.", f"[{account['name']}] ixBrowser mein '{pid}' naam/ID ki profile nahi mili."))
                return False
            pid = resolved
            self.log(T(f"[{account['name']}] Opening ixBrowser profile {pid}...", f"[{account['name']}] ixBrowser profile {pid} khol rahe hain..."))
            r = self._ix_client.open_profile(pid, load_profile_info_page=False)
            if not r:
                self.log(T(f"[{account['name']}] ixBrowser open failed: {getattr(self._ix_client,'message','')}", f"[{account['name']}] ixBrowser open fail: {getattr(self._ix_client,'message','')}"))
                return False
            ws = r.get("ws") or r.get("webSocketDebuggerUrl")
            if not ws:
                port = r.get("debugging_port") or r.get("debuggingPort")
                if port:
                    ws = f"http://127.0.0.1:{port}"
            if not ws:
                self.log(T(f"[{account['name']}] ixBrowser did not return a connection endpoint.", f"[{account['name']}] ixBrowser ne connection endpoint nahi diya."))
                return False
            browser = self._pw.chromium.connect_over_cdp(ws)
            self._ix_browser = browser
            self._ix_profile_id = pid
            self.context = browser.contexts[0] if browser.contexts else browser.new_context()
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
            ix_mark_open(account["id"])   # roz ki limit/rotation ke liye ginti
            self.log(T(f"[{account['name']}] Connected to ixBrowser profile.", f"[{account['name']}] ixBrowser profile se connect ho gaya."))
            return True
        except Exception as e:
            self.log(T(f"[{account['name']}] ixBrowser error: {e}", f"[{account['name']}] ixBrowser error: {e}"))
            return False

    def _start_ix_free(self, account):
        """Free plan: saved launch command + debugging port se profile khud kholo."""
        key = (account.get("ix_key") or "").strip()
        running = ix_running_profiles()
        if not key:
            fu = account.get("email", "").strip().lower()
            for pr in running:
                if fu and pr["fb_user"].lower() == fu:
                    key = pr["key"]; ix_save_cmd(key, pr["argv"])
                    update_account(account["id"], ix_key=key); break
        if not key:
            return False
        argv = None
        for pr in running:
            if pr["key"] == key:
                argv = pr["argv"]; ix_save_cmd(key, argv)
                self.log(T(f"[{account['name']}] Profile is open in ixBrowser — reopening it with control...",
                           f"[{account['name']}] Profile ixBrowser mein khula hai — control ke sath dobara khol rahe hain..."))
                _kill_pid_tree(pr["pid"]); time.sleep(3)
                break
        if argv is None:
            argv = ix_saved_cmds().get(key)
        if not argv:
            return False
        port = _free_port()
        new = [a for a in argv if not a.startswith("--remote-debugging-port")
               and not a.startswith("--remote-allow-origins")]
        new = [(f"--protected-starttime={int(time.time())}" if a.startswith("--protected-starttime=") else a) for a in new]
        new += [f"--remote-debugging-port={port}", "--remote-allow-origins=*"]
        try:
            si = None
            if os.name == "nt":
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 1          # SW_SHOWNORMAL — browser nazar aaye
            self._ix_proc = subprocess.Popen(new, startupinfo=si, creationflags=0)
        except Exception as e:
            self.log(f"[{account['name']}] ixBrowser (free) launch error: {e}")
            return False
        import urllib.request
        ok = False
        for _ in range(40):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).read()
                ok = True; break
            except Exception:
                time.sleep(1)
        if not ok:
            self.log(T(f"[{account['name']}] ixBrowser profile opened but control port did not answer.",
                       f"[{account['name']}] ixBrowser profile khula lekin control port ne jawab nahi diya."))
            return False
        browser = self._pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        self._ix_browser = browser
        self.context = browser.contexts[0] if browser.contexts else browser.new_context()
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        ix_mark_open(account["id"])
        self.log(T(f"[{account['name']}] Connected to ixBrowser profile (free mode).",
                   f"[{account['name']}] ixBrowser profile se connect (free mode)."))
        return True

    def stop(self):
        try:
            # ixBrowser free mode: apna khola hua process band karo
            if getattr(self, "_ix_proc", None):
                try:
                    if self._ix_browser:
                        self._ix_browser.close()
                except Exception:
                    pass
                self._ix_browser = None
                _kill_pid_tree(self._ix_proc.pid)
                self._ix_proc = None
            # ixBrowser mode: profile band karo
            if getattr(self, "_ix_profile_id", None) and getattr(self, "_ix_client", None):
                try:
                    self._ix_client.close_profile(self._ix_profile_id)
                except Exception:
                    pass
                self._ix_profile_id = None
            if getattr(self, "_ix_browser", None):
                try:
                    self._ix_browser.close()
                except Exception:
                    pass
                self._ix_browser = None
            elif self.context:
                try:
                    save_login_cookies(self.context, self.current_acc)   # backup / naye PC ke liye login
                except Exception:
                    pass
                self.context.close()
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        if getattr(self, "_grid_slot", None) is not None:
            _grid_free(self._grid_slot); self._grid_slot = None
        self.context = self.page = self._pw = None

    # ---------- Login ----------
    def _fb_uid(self):
        """Logged-in Facebook ka user id (c_user cookie). Na ho to ''."""
        try:
            for c in self.context.cookies("https://www.facebook.com"):
                if c.get("name") == "c_user" and c.get("value"):
                    return c["value"]
        except Exception:
            pass
        return ""

    def account_state(self):
        """Login na ho to wajah: Disabled / Suspended / Verification / Not login.
        'Die' sirf tab jab account sach mein mojood na ho."""
        try:
            url = (self.page.url or "").lower()
            txt = self._page_text().lower() if hasattr(self, "_page_text") else ""
        except Exception:
            return "Not login"
        if "download your information" in txt or "we disabled your account" in txt \
                or "account has been disabled" in txt or "your account has been disabled" in txt:
            return "Disabled"
        if self._human_check():
            return "Suspended (checkpoint)"
        if "suspended" in txt:
            return "Suspended"
        if "checkpoint" in url or "confirm your identity" in txt or "we suspect" in txt \
                or "verify your identity" in txt or "upload a photo of yourself" in txt or "verification" in txt:
            return "Verification"
        if "account doesn't exist" in txt or "no account found" in txt or "isn't connected to an account" in txt \
                or "account no longer exists" in txt:
            return "Die"
        return "Not login"

    def _human_check(self):
        """Facebook ka 'confirm that you're human to use your profile' (Continue) wala page?"""
        try:
            url = (self.page.url or "").lower()
            if "/1501092823525282" in url:
                return True
            if "/checkpoint" in url:
                txt = self._page_text().lower() if hasattr(self, "_page_text") else ""
                return "confirm that you're human" in txt or "confirm that you’re human" in txt or "confirm you're human" in txt
        except Exception:
            pass
        return False

    def is_logged_in(self):
        self._goto(FB_HOME, wait_until="domcontentloaded")
        for _ in range(8):
            time.sleep(1.5)
            url = self.page.url
            if "login" in url or "/checkpoint" in url:
                return False
            try:
                # Login form nazar aa raha hai = logged in NAHI (zaban koi bhi ho)
                if self.page.query_selector("input[name='pass']") or \
                   self.page.query_selector("form[action*='login']"):
                    return False
            except Exception:
                pass
            uid = self._fb_uid()
            if uid:
                return self._uid_ok(uid)
        uid = self._fb_uid()
        return self._uid_ok(uid) if uid else False

    def _uid_ok(self, uid):
        """Browser mein jo ID login hai, kya wahi hai jo table mein? Nahi to ruk jao (naam/UID nahi badlega)."""
        self.uid_mismatch = ""
        try:
            a = get_account(self.current_acc["id"]) or {}
        except Exception:
            a = {}
        saved = str(a.get("uid") or "").strip()
        ud = ""
        try:
            ud = session_dir_for(self.current_acc["id"])
        except Exception:
            pass
        own = profile_owner(ud) if ud else {}
        if saved:
            if uid != saved:
                self.uid_mismatch = uid
                return False
        elif own.get("id") and own.get("id") != self.current_acc["id"]:
            self.uid_mismatch = uid
            return False
        elif not own.get("id") and getattr(self, "login_kind", "session") == "session":
            # nayi ID (UID nahi) aur browser mein pehle se koi login — kis ka hai pata nahi
            self.uid_mismatch = uid
            return False
        if not saved:
            update_account(self.current_acc["id"], uid=uid)
        if ud:
            set_profile_owner(ud, self.current_acc, uid)
        return True

    def _find_login_inputs(self):
        e = self.page.query_selector("input[name='email']") or \
            self.page.query_selector("input[type='email']") or \
            self.page.query_selector("input[autocomplete='username']")
        p = self.page.query_selector("input[name='pass']") or \
            self.page.query_selector("input[type='password']")
        return e, p

    def _fill_login_form(self, acc):
        """Login form bharo. 'Saved account' wali screen ho to doosre tareeqe aazmao."""
        for attempt in range(4):
            e, p = self._find_login_inputs()
            if not e and not p:
                if attempt == 0:
                    # saved-profile screen: "Use another profile / Log into another account"
                    self._click_button(["Use another profile", "Log into another account",
                                        "Log in to another account", "Not you?", "Switch account"])
                elif attempt == 1:
                    self._goto("https://www.facebook.com/login/", wait_until="domcontentloaded")
                else:
                    self._goto("https://www.facebook.com/login.php?login_attempt=1", wait_until="domcontentloaded")
                time.sleep(3)
                continue
            try:
                if e:
                    e.click(); e.fill(""); e.type(acc["email"], delay=40)
                    time.sleep(0.5)
                if not p:
                    # do-step login: pehle email, phir Next/Continue
                    self._click_button(["Continue", "Next"]); time.sleep(3)
                    _, p = self._find_login_inputs()
                if p:
                    p.click(); p.fill(""); p.type(acc["password"], delay=40)
                    time.sleep(0.5)
                    if not self._click_css("button[name='login']"):
                        p.press("Enter")
                    return True
            except Exception as ex:
                self.log(f"[{acc['name']}] login form: {ex}")
            time.sleep(2)
        return False

    def api_connect_flow(self, app_id, timeout=150):
        """Is ID ke browser mein: tester invite accept -> OAuth Continue/Allow -> token (URL se)."""
        import urllib.parse as _up
        try:
            self._goto("https://developers.facebook.com/requests/", wait_until="domcontentloaded")
            time.sleep(random.uniform(4, 6))
            self.log("    requests page: " + " ".join(self._page_text().split())[:160])
            for _ in range(3):
                if not self._click_exact(["Confirm", "Accept"]):
                    break
                time.sleep(2)
        except Exception:
            pass
        url = (f"https://www.facebook.com/{_gv()}/dialog/oauth?client_id={app_id}"
               f"&redirect_uri={_up.quote(api_redirect(), safe='')}&response_type=token&scope={API_SCOPE}")
        self._goto(url, wait_until="domcontentloaded")
        t0 = time.time()
        while time.time() - t0 < timeout:
            u = self.page.url or ""
            if "access_token=" in u:
                frag = u.split("#", 1)[-1] if "#" in u else u.split("?", 1)[-1]
                tok = _up.parse_qs(frag).get("access_token", [""])[0]
                if tok:
                    return tok
            txt = self._page_text().lower()
            if "url blocked" in txt or "can't load url" in txt or "invalid app id" in txt or "app not active" in txt:
                self.log("    Facebook says: " + " ".join(self._page_text().split())[:260])
                if "app not active" in txt:
                    self.log(T("    → 'App not active' = this ID's tester invite is not accepted yet (Pending). It must be accepted "
                               "at developers.facebook.com/requests (needs this ID registered as a Meta developer).",
                               "    → 'App not active' = is ID ka tester invite abhi accept nahi hua (Pending). Ye "
                               "developers.facebook.com/requests par accept hota hai (is ID ka Meta developer register hona zaroori)."))
                    return ""
                self.log(T("App setting needed: developers.facebook.com → your app → Facebook Login for Business → Settings: "
                           f"add {api_redirect()} to 'Valid OAuth Redirect URIs', turn ON 'Client OAuth login' + 'Web OAuth login', Save.",
                           "App setting chahiye: developers.facebook.com → app → Facebook Login for Business → Settings: "
                           f"{api_redirect()} ko 'Valid OAuth Redirect URIs' mein daalein, 'Client OAuth login' + 'Web OAuth login' ON, Save."))
                return ""
            try:   # saare (current + future) pages chuno
                for el in self.page.query_selector_all("[role='radio']:has-text('current and future'), "
                                                       "label:has-text('current and future')"):
                    if el.is_visible() and (el.get_attribute("aria-checked") or "") != "true":
                        el.click(timeout=3000); time.sleep(1); break
            except Exception:
                pass
            if not self._click_button(["Continue", "Save", "Allow", "Got it", "OK", "Next", "Done"]):
                try:
                    for el in self.page.query_selector_all("[role='button']:has-text('Continue as'), button:has-text('Continue as')"):
                        if el.is_visible():
                            el.click(timeout=3000); break
                except Exception:
                    pass
            time.sleep(2.5)
        return ""

    def api_explorer_flow(self, app_id, timeout=150):
        """Graph API Explorer se token (app mein Login setting ki zaroorat nahi):
        explorer (isi app ke saath) -> permissions -> Generate Access Token -> popup Continue/Save -> token."""
        import re as _re
        perms = [p_.strip() for p_ in API_SCOPE.split(",") if p_.strip()]
        ctx = self.page.context
        url = (f"https://developers.facebook.com/tools/explorer/{app_id}/"
               f"?method=GET&path=me%2Faccounts&version={_gv()}")
        self.log(T("    → Graph API Explorer: getting token...", "    → Graph API Explorer: token le rahe hain..."))
        try:
            self._goto(url, wait_until="domcontentloaded")
        except Exception:
            pass
        time.sleep(random.uniform(5, 7))

        def read_tok():
            try:
                return self.page.evaluate("""() => {
                    for (const e of document.querySelectorAll('input, textarea')) {
                        const v = (e.value || '').trim();
                        if (/^EAA[A-Za-z0-9]{60,}$/.test(v)) return v;
                    }
                    return '';
                }""") or ""
            except Exception:
                return ""
        txt = self._page_text().lower()
        if "register" in txt and ("developer" in txt) and "generate access token" not in txt:
            self.log(T("    This ID is not registered as a Meta developer — open developers.facebook.com in this browser and press "
                       "'Get Started' once, then CONNECT again.",
                       "    Ye ID Meta developer registered nahi — is browser mein developers.facebook.com khol kar ek dafa "
                       "'Get Started' karein, phir CONNECT dobara."))
        # 1) permissions daalo
        for pm in perms:
            try:
                box = None
                for el in self.page.query_selector_all("input"):
                    ph = ((el.get_attribute("placeholder") or "") + " " + (el.get_attribute("aria-label") or "")).lower()
                    if "permission" in ph and el.is_visible():
                        box = el; break
                if not box:
                    break
                box.click(); box.fill(""); box.type(pm, delay=25); time.sleep(0.9)
                picked = False
                for opt in self.page.query_selector_all("[role='option'], li[role='option'], [role='listbox'] *"):
                    try:
                        if opt.is_visible() and (opt.inner_text() or "").strip().lower() == pm:
                            opt.click(); picked = True; break
                    except Exception:
                        continue
                if not picked:
                    box.press("Enter")
                time.sleep(0.5)
            except Exception:
                continue
        # 2) Generate Access Token -> popup
        popup = None
        try:
            with ctx.expect_page(timeout=15000) as pinfo:
                if not self._click_button(["Generate Access Token", "Get Access Token", "Get User Access Token"]):
                    raise RuntimeError("no generate button")
            popup = pinfo.value
        except Exception:
            popup = None
        t0 = time.time()
        while time.time() - t0 < timeout:
            tok = read_tok()
            if tok and (popup is None or popup.is_closed()):
                self.log(T("    → token received from Graph API Explorer ✔", "    → Graph API Explorer se token mil gaya ✔"))
                return tok
            if popup is not None and not popup.is_closed():
                try:
                    old = self.page
                    self.page = popup
                    try:
                        for el in popup.query_selector_all("[role='radio']:has-text('current and future'), "
                                                           "label:has-text('current and future')"):
                            if el.is_visible() and (el.get_attribute("aria-checked") or "") != "true":
                                el.click(timeout=3000); time.sleep(1); break
                    except Exception:
                        pass
                    if not self._click_button(["Continue", "Save", "Allow", "Got it", "OK", "Next", "Done"]):
                        try:
                            for el in popup.query_selector_all("[role='button']:has-text('Continue as'), button:has-text('Continue as')"):
                                if el.is_visible():
                                    el.click(timeout=3000); break
                        except Exception:
                            pass
                finally:
                    self.page = old
            elif not tok and time.time() - t0 > 25:
                # popup nahi aaya / band ho gaya magar token nahi -> button dobara
                try:
                    with ctx.expect_page(timeout=10000) as pinfo:
                        self._click_button(["Generate Access Token", "Get Access Token"])
                    popup = pinfo.value
                except Exception:
                    popup = None
                t0 = min(t0 + 20, time.time())
            time.sleep(2)
        tok = read_tok()
        if not tok:
            self.log(T("    Graph API Explorer: token not found on the page.", "    Graph API Explorer: page par token nahi mila."))
        return tok

    def _clear_browser_data(self):
        """Is browser ka cache + cookies + storage saaf karo (fresh session jaisa)."""
        try:
            cdp = self.page.context.new_cdp_session(self.page)
            cdp.send("Network.clearBrowserCache")
            cdp.send("Network.clearBrowserCookies")
            try:
                cdp.send("Storage.clearDataForOrigin", {"origin": "https://www.facebook.com", "storageTypes": "all"})
            except Exception:
                pass
            cdp.detach()
        except Exception:
            pass
        try:
            self.page.context.clear_cookies()
        except Exception:
            pass
        try:
            self.page.evaluate("() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }")
        except Exception:
            pass

    def _choose_auth_app_in_dialog(self):
        """FB ka 'Choose a way to confirm it's you' dialog: usi dialog ke andar 'Authentication app' chuno + Continue."""
        try:
            dlg = None
            for d in self.page.query_selector_all("[role='dialog']"):
                try:
                    if d.is_visible() and "authentication app" in (d.inner_text() or "").lower():
                        dlg = d
                except Exception:
                    continue
            if not dlg:
                return False
            opt = None
            for sel in ("[role='radio']:has-text('Authentication app')", "label:has-text('Authentication app')",
                        "[role='button']:has-text('Authentication app')", "text=/^\\s*Authentication app\\s*$/i",
                        "text=/authentication app/i"):
                try:
                    opt = dlg.query_selector(sel)
                    if opt and opt.is_visible():
                        break
                    opt = None
                except Exception:
                    opt = None
            if not opt:
                return False
            opt.click()
            time.sleep(0.8)
            # radio sach mein laga? warna radio input khud dabao
            try:
                r = dlg.query_selector("input[type='radio'][value*='totp' i], input[type='radio'][value*='app' i]")
                if r and not r.is_checked():
                    r.check(force=True)
            except Exception:
                pass
            cont = None
            for sel in ("[role='button']:has-text('Continue')", "button:has-text('Continue')",
                        "[role='button']:has-text('Next')", "button:has-text('Next')"):
                try:
                    cont = dlg.query_selector(sel)
                    if cont and cont.is_visible():
                        break
                    cont = None
                except Exception:
                    cont = None
            if cont:
                cont.click()
                return True
        except Exception:
            pass
        return False

    def _click_css(self, sel):
        try:
            el = self.page.query_selector(sel)
            if el:
                el.click(); return True
        except Exception:
            pass
        return False

    def login(self, wait_for_2fa_callback=None):
        acc = self.current_acc
        self.login_kind = "session"
        self.uid_mismatch = ""
        if self.is_logged_in():
            self.log(T(f"[{acc['name']}] Already logged in (saved session) — no password typed.",
                       f"[{acc['name']}] Pehle se logged in (saved session) — password nahi dala."))
            return True
        if getattr(self, "uid_mismatch", ""):
            self.last_error = T(f"Wrong ID in browser: another Facebook ID (UID {self.uid_mismatch}) is logged in here. "
                                f"Right-click → 'Clean browser (remove login)' and log in again.",
                                f"Browser mein galat ID: yahan doosri Facebook ID (UID {self.uid_mismatch}) login hai. "
                                f"Right-click → 'Browser saaf karo (login hatao)' phir dobara login.")
            self.log(f"[{acc['name']}] ⛔ {self.last_error}")
            return False
        self.login_kind = "password"
        if self._human_check():
            # Danish: is page par foran browser band + 'Suspended (checkpoint)' — aage kuch na karo
            self.last_error = T("Suspended (checkpoint): Facebook asks 'confirm you're human' — open it yourself and press Continue",
                                "Suspended (checkpoint): Facebook 'confirm you're human' maang raha hai — khud khol kar Continue karein")
            self.log(f"[{acc['name']}] ⛔ {self.last_error}")
            try:
                update_account(acc["id"], status="Suspended (checkpoint)")
            except Exception:
                pass
            return False

        self.log(T(f"[{acc['name']}] Logging in...", f"[{acc['name']}] Login kar rahe hain..."))
        try:
            self.page.bring_to_front()
        except Exception:
            pass
        self._goto(FB_HOME, wait_until="domcontentloaded")
        time.sleep(3)
        if not self._fill_login_form(acc):
            self.log(T(f"[{acc['name']}] Login form not found. Please log in manually in the browser.", f"[{acc['name']}] Login form nahi mila. Browser mein khud login karein."))
            if wait_for_2fa_callback:
                wait_for_2fa_callback(acc)
            return self.is_logged_in()

        ok = self._login_flow(acc, wait_for_2fa_callback)
        if ok:
            self.log(T(f"[{acc['name']}] Login successful. Session saved.", f"[{acc['name']}] Login kamyab. Session save ho gaya."))
            self.is_logged_in()          # UID save
            return True
        self.last_error = T("Login not confirmed (wrong password / checkpoint / 2FA).", "Login confirm nahi hua (galat password / checkpoint / 2FA).")
        self.log(T(f"[{acc['name']}] {self.last_error}", f"[{acc['name']}] {self.last_error}"))
        return False

    def _frames_text(self):
        """Main page ke ilawa saare (iframe) frames ka text — Meta ka captcha page frame ke andar hota hai."""
        out = []
        try:
            for fr in self.page.frames:
                if fr == self.page.main_frame:
                    continue
                fu = (fr.url or "").lower()
                if not fu or fu.startswith("about:") or "google.com/recaptcha" in fu:
                    continue
                try:
                    t = fr.evaluate("() => document.body ? document.body.innerText : ''")
                    if t:
                        out.append(t.lower()[:3000])
                except Exception:
                    continue
        except Exception:
            pass
        return " ".join(out)

    def _ptext(self):
        try:
            return (self.page.inner_text("body") or "").lower()
        except Exception:
            return ""

    def _login_flow(self, acc, wait_cb=None, max_secs=420):
        """Login ke baad har 2 sec page dekho aur jo saamne ho wahi karo:
        captcha -> solve, 'check notifications / another device' -> Try another way -> Authentication app,
        code box -> TOTP, 'Trust this device / Save browser' -> Continue. Logged in -> done."""
        t0 = time.time()
        done_2fa_codes = set()
        captcha_tries = 0
        other_way_tries = 0
        told_user = False
        last_state = ""
        relogins = 0
        last_fill = time.time()
        uid_since = 0
        busy_since = 0
        busy_told = False
        empty_cap_since = 0
        cap_reloads = 0
        while time.time() - t0 < max_secs:
            if getattr(self, "stop_event", None) and self.stop_event.is_set():
                return False
            txt = self._ptext()
            url = (self.page.url or "").lower()

            # 0) "Running security checks / Please wait / Verifying" — Facebook khud check kar raha hai:
            #    kuch mat chhero (na relogin, na page badlo), bas intezaar (2 min tak, phir 1 dafa reload)
            if any(k in txt for k in ("running security check", "security checks", "please wait",
                                      "verifying", "just a moment", "checking your browser")) \
                    and len(txt) < 1500 and "code" not in txt and "password" not in txt:
                busy_since = busy_since or time.time()
                if not busy_told:
                    busy_told = True
                    self.log(T(f"[{acc['name']}] Facebook is running security checks — waiting patiently...",
                               f"[{acc['name']}] Facebook security check chala raha hai — sabr se intezaar..."))
                if time.time() - busy_since < 120:
                    last_fill = time.time()          # is dauran relogin bilkul nahi
                    time.sleep(3); continue
                try:
                    self.log(T(f"[{acc['name']}] Security check stuck for 2 min — reloading the page once.",
                               f"[{acc['name']}] Security check 2 min se atka — page 1 dafa reload."))
                    self.page.reload(wait_until="domcontentloaded")
                except Exception:
                    pass
                busy_since = time.time() - 60       # agli dafa 1 min baad
                time.sleep(5); continue
            busy_since = 0

            if self._fb_uid():
                if "checkpoint" not in url and "two_step" not in url and "two_factor" not in url:
                    return True
                # login ho chuka (cookie mil gayi) magar koi beech ka page atka.
                # 2FA / captcha / code wala page ho to BILKUL na chhoro — pehle use poora karo.
                actionable = ("two_step" in url or "two_factor" in url or "code" in txt
                              or "authentication" in txt or "recaptcha" in txt or "robot" in txt
                              or self._has_captcha())
                uid_since = uid_since or time.time()
                if not actionable and time.time() - uid_since > 8:
                    self.log(T(f"[{acc['name']}] Logged in — skipping the leftover screen.",
                               f"[{acc['name']}] Login ho gaya — bacha hua page chhor kar aage."))
                    try:
                        self._goto(FB_HOME, wait_until="domcontentloaded"); time.sleep(3)
                    except Exception:
                        pass
                    u2 = (self.page.url or "").lower()
                    if self._fb_uid() and "checkpoint" not in u2 and "two_step" not in u2 and "two_factor" not in u2:
                        return True
                    uid_since = time.time()

            # 0b) Meta ka reCAPTCHA page khula magar "I'm not a robot" ka dabba load hi nahi hua
            #     (khaali page) -> 12 sec intezaar, phir page reload (5 dafa tak), dabba aate hi hal karo
            ftxt = self._frames_text()
            cap_page = any(k in (txt + " " + ftxt) for k in (
                "recaptcha enterprise", "combat harmful conduct", "i'm not a robot", "i am not a robot"))
            if not cap_page:
                try:
                    cap_page = any("captcha" in (fr.url or "").lower() and "about:blank" not in (fr.url or "")
                                   for fr in self.page.frames if fr != self.page.main_frame) \
                               and len(txt.strip()) < 400
                except Exception:
                    pass
            if cap_page:
                a_el, _b = self._find_iframe_el("anchor")
                c_el, _b2 = self._find_iframe_el("challenge")
                if not a_el and not c_el:
                    empty_cap_since = empty_cap_since or time.time()
                    last_fill = time.time()
                    if time.time() - empty_cap_since > 12:
                        if cap_reloads < 5:
                            cap_reloads += 1
                            self.log(T(f"[{acc['name']}] Captcha box did not load — reloading page ({cap_reloads}/5)...",
                                       f"[{acc['name']}] Captcha ka dabba load nahi hua — page reload ({cap_reloads}/5)..."))
                            try:
                                self.page.reload(wait_until="domcontentloaded")
                            except Exception:
                                pass
                            empty_cap_since = time.time()
                            captcha_tries = min(captcha_tries, 2)
                            time.sleep(6); continue
                        elif cap_reloads == 5:
                            cap_reloads += 1
                            try:
                                self.page.bring_to_front()
                            except Exception:
                                pass
                            self.log(T(f"[{acc['name']}] Captcha box still not loading after 5 reloads — please tick it in the browser if it shows (I keep watching).",
                                       f"[{acc['name']}] 5 reload ke baad bhi captcha ka dabba nahi aaya — aaye to browser mein tick kar dein (main dekh raha hoon)."))
                    time.sleep(2); continue
                empty_cap_since = 0
                if captcha_tries >= 6 and cap_reloads < 5:
                    # 6 koshishen ho chukin — fresh captcha ke liye reload, phir dobara
                    cap_reloads += 1
                    self.log(T(f"[{acc['name']}] Fresh captcha — reloading ({cap_reloads}/5)...",
                               f"[{acc['name']}] Naya captcha — reload ({cap_reloads}/5)..."))
                    try:
                        self.page.reload(wait_until="domcontentloaded")
                    except Exception:
                        pass
                    captcha_tries = 2
                    time.sleep(6); continue
            else:
                empty_cap_since = 0

            # 1) Text captcha (free OCR) / reCAPTCHA (2captcha)
            if captcha_tries < 3 and self._has_text_captcha():
                captcha_tries += 1
                self.log(T(f"[{acc['name']}] Text captcha — solving (free OCR)...", f"[{acc['name']}] Text captcha — OCR se hal..."))
                self._solve_text_captcha(); time.sleep(3); continue
            if captcha_tries < 6 and self._has_captcha():
                captcha_tries += 1
                self.log(T(f"[{acc['name']}] Captcha — solving with 2Captcha...", f"[{acc['name']}] Captcha — 2Captcha se hal..."))
                if self._solve_captcha():
                    time.sleep(3); continue

            # 2) Code box -> TOTP
            code_box = None
            for sel in ("input[name='approvals_code']", "input[autocomplete='one-time-code']",
                        "input[type='text'][maxlength='6']", "input[inputmode='numeric']", "input[type='tel']",
                        "input[aria-label*='code' i]", "input[placeholder*='code' i]"):
                try:
                    el = self.page.query_selector(sel)
                    if el and el.is_visible():
                        code_box = el; break
                except Exception:
                    continue
            auth_page = (("authentication app" in txt or "6-digit" in txt or "login code" in txt)
                         and "code" in txt and "choose a way to confirm" not in txt)
            if not code_box and auth_page:
                # FB ka naya 2FA page: saada text input (koi khaas attribute nahi)
                for sel in ("input[type='text']", "input[type='number']", "input:not([type])"):
                    try:
                        for el in self.page.query_selector_all(sel):
                            if el.is_visible() and el.is_enabled():
                                code_box = el; break
                    except Exception:
                        pass
                    if code_box:
                        break
            if code_box and acc.get("twofa"):
                code = totp_now(acc.get("twofa", ""))
                if code and code not in done_2fa_codes:
                    done_2fa_codes.add(code)
                    self.log(T(f"[{acc['name']}] 2FA code: {code}", f"[{acc['name']}] 2FA code: {code}"))
                    try:
                        code_box.click(); code_box.fill(""); code_box.type(code, delay=60)
                        time.sleep(0.4)
                        if not self._click_button(["Continue", "Submit", "Submit code", "Next", "Confirm", "Log in", "Log In"]):
                            self.page.keyboard.press("Enter")
                    except Exception as e:
                        self.log(f"2FA: {e}")
                    time.sleep(3); continue

            # 3) "Check your notifications" / "another device" -> Try another way -> (dialog) Authentication app -> Continue
            if acc.get("twofa") and not auth_page and other_way_tries < 5:
                if self._choose_auth_app_in_dialog():
                    other_way_tries += 1
                    self.log(T(f"[{acc['name']}] 2FA: chose 'Authentication app'", f"[{acc['name']}] 2FA: 'Authentication app' chuna"))
                    time.sleep(3); continue
                if any(k in txt for k in (
                        "check your notifications", "another device", "approve from", "approve this login",
                        "waiting for approval", "go to your facebook app", "check your other device",
                        "we sent a notification", "approve on another", "try another way")):
                    if self._click_button(["Try another way", "Try Another Way", "Use another way", "Choose another option"]):
                        other_way_tries += 1
                        self.log(T(f"[{acc['name']}] 'Try another way' → Authentication app", f"[{acc['name']}] 'Try another way' → Authentication app"))
                        for _ in range(6):
                            time.sleep(1)
                            if self._choose_auth_app_in_dialog():
                                break
                        time.sleep(3); continue

            # 4) Trust device / save browser / continue screens
            if any(k in txt for k in ("trust this device", "save browser", "remember browser", "save your login info",
                                      "review recent login", "this was me", "continue as")):
                if self._click_button(["Trust this device", "Save Browser", "Save browser", "This was me",
                                       "Continue", "OK", "Not now", "Don't save"]):
                    time.sleep(3); continue

            # 4b) Captcha ke baad FB aksar wapas login form dikhata hai ("login information incorrect")
            #     -> email/password dobara bharo (2 dafa tak)
            if relogins < 3 and time.time() - last_fill > 10 and not any(
                    k in url for k in ("two_step", "two_factor", "checkpoint")):
                try:
                    e_in, p_in = self._find_login_inputs()
                    # captcha screen par neeche password box dikhta hai — tab dobara login NAHI (pehle captcha)
                    if p_in and p_in.is_visible() and not self._has_captcha():
                        relogins += 1
                        last_fill = time.time()
                        self.log(T(f"[{acc['name']}] Login form shown again — clearing browser cache/cookies and retrying fresh ({relogins}/3)...",
                                   f"[{acc['name']}] Login form dobara aaya — browser cache/cookies saaf kar ke fresh dobara ({relogins}/3)..."))
                        if relogins > 1:
                            time.sleep(random.uniform(15, 30))      # thora ruk kar (Facebook ka shak kam)
                        self._clear_browser_data()
                        try:
                            self._goto(FB_HOME, wait_until="domcontentloaded")
                        except Exception:
                            pass
                        time.sleep(random.uniform(4, 7))
                        e_in, p_in = self._find_login_inputs()
                        if not p_in:
                            continue
                        if e_in and e_in.is_visible():
                            self._fill_login_form(acc)
                        else:
                            p_in.click(); p_in.fill(""); p_in.type(acc["password"], delay=40)
                            if not self._click_css("button[name='login']"):
                                p_in.press("Enter")
                        captcha_tries = min(captcha_tries, 1)
                        time.sleep(4); continue
                except Exception:
                    pass

            # 5) kuch samajh nahi aaya -> user ko batao (ek dafa), lekin chalte raho
            state = url.split("?")[0][-60:]
            if not told_user and time.time() - t0 > 25:
                told_user = True
                try:
                    self.page.bring_to_front()
                except Exception:
                    pass
                self.log(T(f"[{acc['name']}] Waiting on Facebook check — if you see something I can't do, finish it in the browser "
                           f"(I keep watching and continue by myself).",
                           f"[{acc['name']}] Facebook check par ruke hain — jo main na kar sakun browser mein kar dein "
                           f"(main dekh raha hoon, khud aage barhunga)."))
            last_state = state
            time.sleep(2)
        return bool(self._fb_uid())

    def _looks_like_2fa(self):
        try:
            txt = self.page.content().lower()
            return any(k in txt for k in ["two-factor", "login code", "authentication code", "code we sent"])
        except Exception:
            return False

    def _auto_2fa(self, acc):
        """Secret key se OTP bana kar 2FA box me daalo aur Continue."""
        code = totp_now(acc.get("twofa", ""))
        if not code:
            return False
        self.log(T(f"[{acc['name']}] Auto 2FA code: {code}", f"[{acc['name']}] Auto 2FA code: {code}"))
        selectors = [
            "input[name='approvals_code']",
            "input[autocomplete='one-time-code']",
            "input[inputmode='numeric']",
            "input[type='text'][maxlength='6']",
            "input[type='tel']",
            "input[aria-label*='code' i]",
        ]
        box = None
        for sel in selectors:
            box = self.page.query_selector(sel)
            if box:
                break
        if not box:
            return False
        try:
            box.click()
            box.fill("")
            box.type(code, delay=80)
            time.sleep(0.5)
            if not self._click_button(["Continue", "Submit", "Next", "Confirm", "Log In", "Log in"]):
                self.page.keyboard.press("Enter")
            time.sleep(3)
            # kabhi "trust this device" / "continue" aata hai
            self._click_button(["Continue", "Trust this device", "Don't save", "OK"])
            return True
        except Exception as e:
            self.log(f"2FA auto error: {e}")
            return False

    # ---------- Text captcha ("Enter the characters you see") — FREE local OCR ----------
    def _has_text_captcha(self):
        try:
            txt = self.page.content().lower()
            if "enter the characters you see" in txt or "characters you see" in txt:
                return True
            # input placeholder 'Enter characters'
            if self.page.query_selector("input[placeholder*='characters' i]"):
                return True
        except Exception:
            pass
        return False

    def _find_captcha_image_bytes(self):
        """Captcha ki tasveer (img) ko bytes me nikalo."""
        try:
            # sab se bara img jo captcha jaisa ho
            imgs = self.page.query_selector_all("img")
            best = None; best_area = 0
            for im in imgs:
                try:
                    box = im.bounding_box()
                    if not box:
                        continue
                    area = box["width"] * box["height"]
                    # captcha images chaudi-si hoti hain
                    if box["width"] >= 120 and 0.15 < (box["height"] / max(1, box["width"])) < 0.9 and area > best_area:
                        best = im; best_area = area
                except Exception:
                    continue
            if best is None:
                return None
            return best.screenshot()
        except Exception:
            return None

    def solve_text_image(self, png_bytes):
        """OCR engine: distorted text/number captcha ko parho. Return string ya ''."""
        try:
            from PIL import Image, ImageOps, ImageFilter
            import io
            import pytesseract
        except Exception:
            self.log(T("Local OCR needs pytesseract+Tesseract (installer adds it).",
                       "Local OCR ke liye pytesseract+Tesseract chahiye (installer add karta hai)."))
            return ""
        if not _configure_tesseract():
            self.log(T("Tesseract not found. Install it free from UB Mannheim, or use 2captcha.",
                       "Tesseract nahi mila. UB Mannheim se free install karein, ya 2captcha use karein."))
            return ""
        try:
            import io
            img = Image.open(io.BytesIO(png_bytes)).convert("L")
            # upscale
            w, h = img.size
            img = img.resize((w * 3, h * 3), Image.LANCZOS)
            # contrast + threshold
            img = ImageOps.autocontrast(img)
            img = img.point(lambda p: 0 if p < 110 else 255)
            # strike-through lines halka karne ke liye median filter
            img = img.filter(ImageFilter.MedianFilter(size=3))
            cfg = "--psm 7 -c tessedit_char_whitelist=ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz0123456789"
            raw = pytesseract.image_to_string(img, config=cfg)
            import re
            out = re.sub(r"[^A-Za-z0-9]", "", raw).strip()
            return out
        except Exception as e:
            self.log(f"OCR error: {e}")
            return ""

    def _solve_text_captcha(self, max_tries=4):
        if not load_settings().get("local_ocr", True):
            return False
        for attempt in range(1, max_tries + 1):
            png = self._find_captcha_image_bytes()
            if not png:
                self.log(T("Captcha image not found.", "Captcha image nahi mili."))
                return False
            text = self.solve_text_image(png)
            self.log(T(f"OCR read: '{text}' (try {attempt})", f"OCR ne parha: '{text}' (koshish {attempt})"))
            if 4 <= len(text) <= 10:
                box = (self.page.query_selector("input[placeholder*='characters' i]")
                       or self.page.query_selector("input[type='text']")
                       or self.page.query_selector("input[name='captcha_response']"))
                if not box:
                    return False
                try:
                    box.click(); box.fill("")
                    box.type(text, delay=60)
                    time.sleep(0.5)
                    # Continue dabao
                    if not self._click_button(["Continue", "Submit", "Confirm"]):
                        self.page.keyboard.press("Enter")
                    time.sleep(4)
                    # agar captcha gaya to kamyab
                    if not self._has_text_captcha():
                        self.log(T("Text captcha solved (free).", "Text captcha solve ho gaya (free)."))
                        return True
                except Exception:
                    pass
            # galat/na-mila: naya captcha generate karke dobara
            try:
                gen = self.page.query_selector("a:has-text('Generate new'), [role='button']:has-text('Generate new')")
                if gen:
                    gen.click(); time.sleep(2)
            except Exception:
                pass
        self.log(T("Could not auto-solve captcha — please solve it manually, then Resume.",
                   "Captcha auto solve nahi hua — khud solve karein, phir Resume."))
        return False

    # ---------- Captcha (2captcha.com) ----------
    def _has_captcha(self):
        try:
            # sab frames ke URL dekho (Facebook ka recaptcha frame ke andar frame mein hota hai)
            for fr in self.page.frames:
                fu = (fr.url or "").lower()
                if ("recaptcha" in fu or "hcaptcha" in fu or "/captcha/" in fu) and "about:blank" not in fu:
                    return True
            for fr in self.page.frames:
                try:
                    if fr.query_selector("iframe[title*='reCAPTCHA' i], iframe[src*='captcha' i], [data-sitekey]"):
                        return True
                except Exception:
                    continue
            if self.page.query_selector("iframe[src*='recaptcha'], iframe[title*='recaptcha' i]"):
                return True
            if self.page.query_selector("iframe[src*='hcaptcha'], iframe[title*='hcaptcha' i]"):
                return True
            # sirf asli nazar aane wala captcha (script ke andar ka lafz nahi — 2Captcha ke paise zaya na hon)
            if self.page.query_selector("iframe[src*='captcha' i]") or self.page.query_selector(".g-recaptcha, .h-captcha"):
                return True
            vis = (self.page.inner_text("body") or "").lower()
            return ("i'm not a robot" in vis or "security check" in vis) and "captcha" in self.page.content().lower()
        except Exception:
            return False

    # ----- reCAPTCHA: apne browser mein checkbox click + image challenge 2Captcha (grid) se -----
    # Token wala tareeqa (worker kisi aur IP se solve kare) Facebook reject kar deta hai
    # ("login information incorrect"). Is liye pehle asli browser mein khud click karo —
    # token isi browser/IP ka banta hai aur FB accept karta hai.
    def _cap_frames(self):
        anchor = bframe = None
        for fr in self.page.frames:
            fu = (fr.url or "").lower()
            if "recaptcha" in fu and "/anchor" in fu:
                anchor = fr
            elif "recaptcha" in fu and "/bframe" in fu:
                bframe = fr
        return anchor, bframe

    def _anchor_checked(self, anchor):
        try:
            return (anchor.get_attribute("#recaptcha-anchor", "aria-checked", timeout=2000) or "") == "true"
        except Exception:
            return False

    def _human_click(self, frame, el):
        try:
            box = el.bounding_box()
            if box:
                x = box["x"] + box["width"] * random.uniform(0.3, 0.7)
                y = box["y"] + box["height"] * random.uniform(0.3, 0.7)
                self.page.mouse.move(x - random.randint(40, 120), y - random.randint(20, 60), steps=8)
                time.sleep(random.uniform(0.1, 0.3))
                self.page.mouse.move(x, y, steps=random.randint(6, 14))
                time.sleep(random.uniform(0.05, 0.2))
                self.page.mouse.click(x, y)
                return True
        except Exception:
            pass
        try:
            el.click(); return True
        except Exception:
            return False

    def _twocap(self, key, fields, wait_secs=150):
        """2Captcha: POST job, poll answer. Return answer string ya None."""
        import urllib.request, urllib.parse, json as _json
        body = dict(fields); body.update({"key": key, "json": 1})
        r = urllib.request.urlopen("https://2captcha.com/in.php",
                                   data=urllib.parse.urlencode(body).encode(), timeout=40)
        d = _json.loads(r.read().decode())
        if str(d.get("status")) != "1":
            self.log(f"2captcha submit error: {d.get('request')}")
            return None
        cid = d["request"]
        self._last_cap_id = cid
        t0 = time.time()
        time.sleep(4)
        while time.time() - t0 < wait_secs:
            time.sleep(3)
            rr = urllib.request.urlopen(
                f"https://2captcha.com/res.php?key={key}&action=get&id={cid}&json=1", timeout=30)
            rd = _json.loads(rr.read().decode())
            if str(rd.get("status")) == "1":
                return str(rd.get("request") or "")
            if rd.get("request") != "CAPCHA_NOT_READY":
                self.log(f"2captcha: {rd.get('request')}")
                return None
        self.log("2captcha timeout.")
        return None

    def _twocap_bad(self, key):
        """Ghalat jawab 2Captcha ko report (paise wapas + worker ki rating kam)."""
        cid = getattr(self, "_last_cap_id", None)
        if not cid:
            return
        self._last_cap_id = None
        try:
            import urllib.request
            urllib.request.urlopen(f"https://2captcha.com/res.php?key={key}&action=reportbad&id={cid}", timeout=15)
        except Exception:
            pass

    def _grid_solve_in_frame(self, key, bframe, rounds_max=8):
        """Google challenge frame tak rasai ho to: asli hidayat + tasveeron ka grid 2Captcha ko
        (recaptcha=1 grid method — coordinates se zyada sahi), phir sahi tiles par click."""
        import base64
        for rnd in range(rounds_max):
            try:
                tbl = bframe.query_selector("table[class*='rc-imageselect-table']")
            except Exception:
                return None
            if not tbl or not tbl.is_visible():
                return None if rnd == 0 else "done"
            inst_el = bframe.query_selector(".rc-imageselect-desc-wrapper, .rc-imageselect-instructions")
            inst = " ".join((inst_el.inner_text() if inst_el else "").split())
            rows = tbl.query_selector_all("tr")
            n_rows = len(rows) or 3
            n_cols = len(rows[0].query_selector_all("td")) if rows else 3
            time.sleep(1.5)                      # tasveerein poori load hon (adhuri tasveer = ghalat jawab)
            png = tbl.screenshot(scale="css")
            dynamic = "none left" in inst.lower()
            self.log(T(f"Captcha images ({n_rows}x{n_cols}): '{inst[:60]}' → 2Captcha...",
                       f"Captcha tasveerein ({n_rows}x{n_cols}): '{inst[:60]}' → 2Captcha..."))
            ans = self._twocap(key, {"method": "base64", "body": base64.b64encode(png).decode(),
                                     "recaptcha": 1, "textinstructions": inst or "Select all matching images",
                                     "recaptcharows": n_rows, "recaptchacols": n_cols,
                                     "can_no_answer": 1}, wait_secs=100)
            if ans is None:
                try:
                    bframe.click("#recaptcha-reload-button", timeout=3000)
                except Exception:
                    pass
                time.sleep(3); continue
            tiles = tbl.query_selector_all("td")
            picks = []
            if ans.lower().startswith("click:"):
                for part in ans.split(":", 1)[1].split("/"):
                    try:
                        picks.append(int(part.strip()))
                    except Exception:
                        pass
            for n in picks:
                if 1 <= n <= len(tiles):
                    self._human_click(bframe, tiles[n - 1])
                    time.sleep(random.uniform(0.3, 0.7))
            if dynamic and picks:
                time.sleep(4.5)                  # nayi tasveerein aane do, phir dobara
                continue
            time.sleep(0.8)
            try:
                vb = bframe.query_selector("#recaptcha-verify-button")
                if vb:
                    self._human_click(bframe, vb)
            except Exception:
                pass
            time.sleep(3)
            try:
                err = bframe.query_selector(".rc-imageselect-incorrect-response, .rc-imageselect-error-select-more, "
                                            ".rc-imageselect-error-dynamic-more, .rc-imageselect-error-select-something")
                if err and err.is_visible():
                    self.log(T("Captcha: wrong answer — reported to 2Captcha, trying again.",
                               "Captcha: ghalat jawab — 2Captcha ko report, dobara."))
                    self._twocap_bad(key)
            except Exception:
                pass
        return "done"

    def _find_iframe_el(self, kinds):
        """Sab frames mein captcha iframe ELEMENT dhoondo (frame khud list na ho tab bhi)."""
        sels = {"anchor": ["iframe[src*='anchor']", "iframe[title='reCAPTCHA' i]",
                           "iframe[title*='reCAPTCHA' i]:not([title*='challenge' i])"],
                "challenge": ["iframe[src*='bframe']", "iframe[title*='challenge' i]"]}[kinds]
        for fr in self.page.frames:
            for s in sels:
                try:
                    for el in fr.query_selector_all(s):
                        b = el.bounding_box()
                        if b and b["width"] > 50 and b["height"] > 40 and b["y"] > -50 and b["x"] > -50 \
                                and el.is_visible():
                            try:      # chhupa hua challenge (visibility:hidden parent) ignore
                                hidden = el.evaluate("e => { let n = e; while (n) { const cs = getComputedStyle(n); "
                                                     "if (cs.visibility === 'hidden' || cs.display === 'none' || "
                                                     "parseFloat(cs.opacity) === 0) return true; n = n.parentElement; } return false; }")
                            except Exception:
                                hidden = False
                            if not hidden:
                                return el, b
                except Exception:
                    continue
        return None, None

    def _click_xy(self, x, y):
        self.page.mouse.move(x - random.randint(30, 90), y - random.randint(15, 45), steps=8)
        time.sleep(random.uniform(0.1, 0.3))
        self.page.mouse.move(x, y, steps=random.randint(6, 12))
        time.sleep(random.uniform(0.05, 0.2))
        self.page.mouse.click(x, y)

    def _anchor_ticked(self, el):
        """reCAPTCHA box mein hara tick hai? (frame list na ho tab bhi — tasveer ke rang se)"""
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(el.screenshot(scale="css"))).convert("RGB")
            w, h = im.size
            im = im.crop((0, 0, min(80, w), h))
            green = sum(1 for (r, g, b) in im.getdata() if g > 120 and r < 90 and b < 90)
            return green > 25
        except Exception:
            return False

    def _solve_recaptcha_by_position(self, key):
        """Google frame list na ho to: iframe ki jagah par click + tasveerein 2Captcha (coordinates)."""
        import base64
        import re
        el, b = self._find_iframe_el("anchor")
        if not el:
            self.log(T("Captcha box not found on screen.", "Captcha box screen par nahi mila."))
            return False
        if self._anchor_ticked(el):
            return True
        clicks = 0
        rounds = 0
        while clicks < 3 and rounds < 8:
            el, b = self._find_iframe_el("anchor")
            if el and self._anchor_ticked(el):
                self.log(T("Captcha ticked ✔", "Captcha tick ho gaya ✔"))
                return True
            ch, cb = self._find_iframe_el("challenge")
            if not ch:
                if not el:
                    return not self._has_captcha()
                clicks += 1
                self.log(T(f"Captcha: clicking 'I'm not a robot' ({clicks})...",
                           f"Captcha: 'I'm not a robot' click ({clicks})..."))
                self._click_xy(b["x"] + min(30, b["width"] * 0.1), b["y"] + b["height"] / 2)
                # tasveerein ya tick aane ka intezaar (12 sec tak)
                for _ in range(12):
                    time.sleep(1)
                    if self._find_iframe_el("challenge")[0]:
                        break
                    e2, _b2 = self._find_iframe_el("anchor")
                    if e2 and self._anchor_ticked(e2):
                        self.log(T("Captcha ticked ✔", "Captcha tick ho gaya ✔"))
                        return True
                continue
            # tasveerein aayi hain -> pehle asli grid tareeqa (frame tak rasai ho to), warna coordinates
            rounds += 1
            time.sleep(1.2)                       # tasveerein poori load hon
            ch, cb = self._find_iframe_el("challenge")
            if not ch:
                continue
            if not getattr(self, "_grid_failed", False):
                try:
                    bf = ch.content_frame()
                except Exception:
                    bf = None
                if bf:
                    r = self._grid_solve_in_frame(key, bf)
                    if r == "done":
                        time.sleep(2)
                        el, b = self._find_iframe_el("anchor")
                        if el and self._anchor_ticked(el):
                            self.log(T("Captcha ticked ✔", "Captcha tick ho gaya ✔"))
                            return True
                        continue
                    self._grid_failed = True       # frame andar se nahi parha ja saka — coordinates
            prev_png = None
            if rounds in (3, 6):
                # 2 dafa ghalat — naya (aasaan) challenge lo
                self.log(T("Captcha: taking a new challenge...", "Captcha: naya challenge le rahe hain..."))
                self._click_xy(cb["x"] + 28, cb["y"] + cb["height"] - 28)
                time.sleep(3)
                ch, cb = self._find_iframe_el("challenge")
                if not ch:
                    continue
            try:
                png = ch.screenshot(scale="css")
            except Exception:
                time.sleep(1); continue
            self.log(T(f"Captcha images → 2Captcha (round {rounds})...",
                       f"Captcha tasveerein → 2Captcha (round {rounds})..."))
            ans = self._twocap(key, {"method": "base64", "body": base64.b64encode(png).decode(),
                                     "coordinatescaptcha": 1,
                                     "textinstructions": "Read the BLUE header. Click the CENTER of EVERY image tile that "
                                                         "matches (check each tile carefully, include partial matches for 4x4). "
                                                         "Do NOT click the header or buttons."},
                               wait_secs=90)
            ch, cb = self._find_iframe_el("challenge")
            if not ch:
                continue
            if ans is None:
                # naya challenge lo (reload button: neeche baayen)
                self._click_xy(cb["x"] + 28, cb["y"] + cb["height"] - 28)
                time.sleep(3); continue
            pts = [(xs, ys) for xs, ys in re.findall(r"x=(\d+),y=(\d+)", ans)
                   if int(ys) > 90 and int(ys) < cb["height"] - 60]   # header/buttons par click nahi
            for xs, ys in pts:
                self._click_xy(cb["x"] + int(xs), cb["y"] + int(ys))
                time.sleep(random.uniform(0.25, 0.6))
            time.sleep(1.2)
            ch2, cb2 = self._find_iframe_el("challenge")
            if ch2:     # Verify / Skip (neeche daayen)
                self._click_xy(cb2["x"] + cb2["width"] - 50, cb2["y"] + cb2["height"] - 28)
            time.sleep(4)
            ch3, _cb3 = self._find_iframe_el("challenge")
            e3, _b3 = self._find_iframe_el("anchor")
            if ch3 and pts and not (e3 and self._anchor_ticked(e3)):
                self._twocap_bad(key)            # ghalat tiles — report (agla worker behtar)
        el, b = self._find_iframe_el("anchor")
        return bool(el and self._anchor_ticked(el))

    def _solve_recaptcha_click(self, key):
        import base64
        anchor, bframe = self._cap_frames()
        if not anchor:
            return self._solve_recaptcha_by_position(key)
        try:
            cb = anchor.wait_for_selector("#recaptcha-anchor", timeout=8000)
        except Exception:
            cb = None
        if not cb:
            return False
        if not self._anchor_checked(anchor):
            self.log(T("Captcha: clicking 'I'm not a robot' in the browser...",
                       "Captcha: browser mein 'I'm not a robot' click..."))
            self._human_click(anchor, cb)
            time.sleep(4)
        for rnd in range(10):
            if self._anchor_checked(anchor):
                self.log(T("Captcha passed in the browser.", "Captcha browser mein pass ho gaya."))
                return True
            anchor, bframe = self._cap_frames()
            if not bframe:
                time.sleep(2)
                if anchor and self._anchor_checked(anchor):
                    continue
                return False
            try:
                tbl = bframe.query_selector("table[class*='rc-imageselect-table']")
                if not tbl or not tbl.is_visible():
                    time.sleep(2)
                    if rnd >= 2:
                        return self._anchor_checked(anchor)
                    continue
                inst_el = bframe.query_selector(".rc-imageselect-desc-wrapper, .rc-imageselect-instructions")
                inst = " ".join((inst_el.inner_text() if inst_el else "").split())
                rows = tbl.query_selector_all("tr")
                n_rows = len(rows) or 3
                n_cols = len(rows[0].query_selector_all("td")) if rows else 3
                png = tbl.screenshot(scale="css")
                dynamic = "none left" in inst.lower()
                self.log(T(f"Captcha images ({n_rows}x{n_cols}): '{inst[:60]}' → 2Captcha...",
                           f"Captcha tasveerein ({n_rows}x{n_cols}): '{inst[:60]}' → 2Captcha..."))
                ans = self._twocap(key, {"method": "base64", "body": base64.b64encode(png).decode(),
                                         "recaptcha": 1, "textinstructions": inst or "Select all matching images",
                                         "recaptcharows": n_rows, "recaptchacols": n_cols,
                                         "can_no_answer": 1}, wait_secs=120)
                if ans is None:
                    # na hal hua — naya challenge (reload) le kar dobara
                    try:
                        bframe.click("#recaptcha-reload-button", timeout=3000)
                    except Exception:
                        pass
                    time.sleep(3); continue
                tiles = tbl.query_selector_all("td")
                picks = []
                if ans.lower().startswith("click:"):
                    for part in ans.split(":", 1)[1].split("/"):
                        try:
                            picks.append(int(part.strip()))
                        except Exception:
                            pass
                for n in picks:
                    if 1 <= n <= len(tiles):
                        self._human_click(bframe, tiles[n - 1])
                        time.sleep(random.uniform(0.3, 0.8))
                if dynamic and picks:
                    time.sleep(5)            # nayi tasveerein aane do, phir dobara dekho
                    continue
                time.sleep(1)
                try:
                    vb = bframe.query_selector("#recaptcha-verify-button")
                    if vb:
                        self._human_click(bframe, vb)
                except Exception:
                    pass
                time.sleep(4)
            except Exception as e:
                self.log(f"captcha click-solve: {e}")
                time.sleep(2)
        return self._anchor_checked(anchor) if anchor else False

    def _solve_captcha(self):
        """reCAPTCHA: pehle browser mein khud (click + image grid via 2Captcha);
        na ho to purana token tareeqa."""
        key = (load_settings().get("captcha_key") or "").strip()
        if key:
            anchor, _ = self._cap_frames()
            if anchor or self._find_iframe_el("anchor")[0]:
                try:
                    if self._solve_recaptcha_click(key):
                        time.sleep(2)
                        for lbl in ["Continue", "Submit", "Next"]:
                            b = self.page.query_selector(f"button:has-text('{lbl}'), [role='button']:has-text('{lbl}')")
                            if b:
                                try:
                                    b.click(); break
                                except Exception:
                                    pass
                        return True
                except Exception as e:
                    self.log(f"captcha click-solve error: {e}")
                self.log(T("Captcha not solved this round — trying again...",
                           "Captcha is round mein hal nahi hua — dobara koshish..."))
                return False        # token tareeqa Facebook reject karta hai — browser mein hi dobara
        return self._solve_captcha_token()

    def _solve_captcha_token(self):
        """2captcha.com se reCAPTCHA/hCaptcha solve kare. Key settings se."""
        key = (load_settings().get("captcha_key") or "").strip()
        if not key:
            self.log(T("No 2captcha API key set (Settings). Captcha must be solved manually.",
                       "2captcha API key nahi di (Settings). Captcha khud solve karna hoga."))
            return False
        try:
            import urllib.request, urllib.parse, json as _json
        except Exception:
            return False
        try:
            # sitekey + type dhoondo — Facebook ka captcha frame ke andar frame mein hota hai,
            # is liye SAARE frames dekho (main page + fbsbx iframe + google iframe)
            import re as _re
            sitekey = captype = None
            host_frame = None            # jis frame mein widget laga hai (token yahin jayega)
            for fr in self.page.frames:
                furl = fr.url or ""
                m = _re.search(r"(?:recaptcha|hcaptcha)[^?]*/(?:api2|enterprise)?/?anchor.*?[?&]k=([^&]+)", furl) \
                    or _re.search(r"recaptcha/(?:api2|enterprise)/anchor\?.*?k=([^&]+)", furl)
                if m:
                    sitekey = m.group(1); captype = "recaptcha"
                    host_frame = fr.parent_frame or self.page.main_frame
                    if "enterprise" in furl:
                        captype = "recaptcha_ent"
                    break
                if "hcaptcha.com" in furl and "sitekey=" in furl:
                    m = _re.search(r"sitekey=([^&#]+)", furl)
                    if m:
                        sitekey = m.group(1); captype = "hcaptcha"
                        host_frame = fr.parent_frame or self.page.main_frame
                        break
            if not sitekey:
                for fr in self.page.frames:
                    try:
                        el = fr.query_selector("[data-sitekey]")
                        if el and el.get_attribute("data-sitekey"):
                            sitekey = el.get_attribute("data-sitekey")
                            cls = (el.get_attribute("class") or "")
                            captype = "hcaptcha" if "h-captcha" in cls else "recaptcha"
                            host_frame = fr
                            break
                    except Exception:
                        continue
            if not sitekey:
                self.log(T("Captcha sitekey not found — solve manually.",
                           "Captcha sitekey nahi mili — khud solve karein."))
                return False
            self.log(f"Captcha: {captype}, key {sitekey[:12]}…")
            method = "hcaptcha" if captype == "hcaptcha" else "userrecaptcha"
            page_url = (host_frame.url if host_frame and (host_frame.url or "").startswith("http") else self.page.url)
            # 1) submit job
            q = {"key": key, "method": method,
                 ("sitekey" if method == "hcaptcha" else "googlekey"): sitekey,
                 "pageurl": page_url, "json": 1}
            if captype == "recaptcha_ent":
                q["enterprise"] = 1
            params = urllib.parse.urlencode(q)
            r = urllib.request.urlopen(f"https://2captcha.com/in.php?{params}", timeout=30)
            data = _json.loads(r.read().decode())
            if str(data.get("status")) != "1":
                self.log(f"2captcha submit error: {data.get('request')}")
                return False
            cap_id = data["request"]
            self.log(T("Captcha sent to 2captcha, waiting for solution...",
                       "Captcha 2captcha ko bheja, hal ka intezaar..."))
            # 2) poll result
            token = None
            for _ in range(24):   # ~2 min
                time.sleep(5)
                res = urllib.request.urlopen(
                    f"https://2captcha.com/res.php?key={key}&action=get&id={cap_id}&json=1", timeout=30)
                rd = _json.loads(res.read().decode())
                if str(rd.get("status")) == "1":
                    token = rd["request"]; break
                if rd.get("request") != "CAPCHA_NOT_READY":
                    self.log(f"2captcha error: {rd.get('request')}")
                    return False
            if not token:
                self.log(T("2captcha timeout.", "2captcha timeout."))
                return False
            # 3) token us frame me daalo jahan widget hai + callback (sab frames try)
            _js = """(tok) => {
                document.querySelectorAll('textarea[name="g-recaptcha-response"], textarea#g-recaptcha-response, textarea[name="h-captcha-response"]')
                    .forEach(t => { t.style.display = 'block'; t.value = tok; t.innerHTML = tok; });
                let called = 0;
                const walk = (o, d) => {
                    if (!o || d > 5 || typeof o !== 'object') return;
                    for (const k in o) {
                        try {
                            const v = o[k];
                            if (k === 'callback' && typeof v === 'function') { v(tok); called++; }
                            else if (k === 'callback' && typeof v === 'string' && typeof window[v] === 'function') { window[v](tok); called++; }
                            else if (v && typeof v === 'object') walk(v, d + 1);
                        } catch (e) {}
                    }
                };
                try { if (typeof ___grecaptcha_cfg !== 'undefined') walk(___grecaptcha_cfg.clients, 0); } catch (e) {}
                return called;
            }"""
            frames = ([host_frame] if host_frame else []) + [f for f in self.page.frames if f is not host_frame]
            for fr in frames:
                try:
                    fr.evaluate(_js, token)
                except Exception:
                    pass
            self.log(T("Captcha solved.", "Captcha hal ho gaya."))
            time.sleep(2)
            # agar koi submit/continue button ho to dabao
            for lbl in ["Continue", "Submit", "Log In", "Log in"]:
                b = self.page.query_selector(f"button:has-text('{lbl}'), [role='button']:has-text('{lbl}')")
                if b:
                    try:
                        b.click(); break
                    except Exception:
                        pass
            return True
        except Exception as e:
            self.log(f"2captcha solve error: {e}")
            return False

    # ---------- Active / warm-up actions ----------
    def _scroll_for(self, seconds, label=""):
        end = time.time() + seconds
        while time.time() < end:
            try:
                delta = random.randint(300, 900)
                if random.random() < 0.2:
                    delta = -random.randint(200, 500)
                self.page.mouse.wheel(0, delta)
            except Exception:
                pass
            time.sleep(min(random.uniform(2, 6), max(0, end - time.time())))

    def act_check_notification(self, count):
        self.log("  • Notifications check...")
        try:
            self._nav("notifications")
            time.sleep(random.uniform(3, 6))
            self._scroll_for(random.uniform(4, 8))
        except Exception as e:
            self.log(T(f"    notification skipped: {e}", f"    notification skip: {e}"))

    # ---------- insaan jaisi harkat ----------
    # ---------- insaan ki tarah navigation (seedha link nahi, Facebook ke andar click) ----------
    _NAV = {
        "home": (["a[aria-label='Facebook']", "a[aria-label='Home']", "[role='navigation'] a[href='/']"], "https://www.facebook.com/"),
        "notifications": (["[role='navigation'] a[href*='/notifications']", "div[aria-label='Notifications'][role='button']",
                           "a[aria-label='Notifications']"], "https://www.facebook.com/notifications"),
        "messages": (["[role='navigation'] a[href*='/messages']", "div[aria-label='Messenger'][role='button']",
                      "a[aria-label='Messenger']"], "https://www.facebook.com/messages/t/"),
        "friends": (["a[href$='/friends/']", "a[href$='/friends']", "a[aria-label='Friends']"], "https://www.facebook.com/friends"),
        "watch": (["a[href*='/watch']", "a[aria-label='Video']", "a[aria-label='Watch']"], "https://www.facebook.com/watch/"),
        "reels": (["a[href*='/reel/']", "a[href$='/reels/']", "a[aria-label='Reels']"], "https://www.facebook.com/reel/"),
        "me": (["a[aria-label='Your profile']", "[role='navigation'] a[href*='/me/']",
                "[role='navigation'] a[href*='profile.php']"], "https://www.facebook.com/me"),
    }

    def _nav(self, key):
        """Facebook ke andar button/link par click kar ke jao; na mile to aakhir mein seedha khol do."""
        try:
            if "facebook.com" not in (self.page.url or ""):
                self._goto("https://www.facebook.com/", wait_until="domcontentloaded")
                time.sleep(random.uniform(3, 5))
            if key in ("friend_requests", "friend_suggestions"):
                self._nav("friends")
                sub = "/friends/requests" if key == "friend_requests" else "/friends/suggestions"
                for el in self.page.query_selector_all(f"a[href*='{sub}']"):
                    if el.is_visible():
                        self._human_click(None, el); time.sleep(random.uniform(3, 5)); return
                self._goto("https://www.facebook.com" + sub, wait_until="domcontentloaded"); time.sleep(3)
                return
            sels, fallback = self._NAV[key]
            for sel in sels:
                for el in self.page.query_selector_all(sel):
                    try:
                        if not el.is_visible():
                            continue
                        self._human_click(None, el)
                        time.sleep(random.uniform(2.5, 4))
                        if key in ("notifications", "messages") and "role" in sel:
                            # dropdown khula — 'See all' se poora page
                            for a in self.page.query_selector_all(
                                    "a[href*='/notifications']" if key == "notifications" else "a[href*='/messages/t']"):
                                if a.is_visible():
                                    self._human_click(None, a); time.sleep(random.uniform(2.5, 4)); break
                        return
                    except Exception:
                        continue
            self._goto(fallback, wait_until="domcontentloaded"); time.sleep(random.uniform(3, 5))
        except Exception:
            try:
                self._goto(self._NAV.get(key, (None, "https://www.facebook.com/"))[1], wait_until="domcontentloaded")
            except Exception:
                pass

    def _unsafe_text(self, txt):
        t = (txt or "").lower()
        return any(w in t for w in UNSAFE_WORDS)

    def _visible_posts(self):
        """Screen par nazar aane wali posts (article)."""
        out = []
        try:
            vh = self.page.viewport_size["height"] if self.page.viewport_size else 900
        except Exception:
            vh = 900
        try:
            for el in self.page.query_selector_all("div[role='article'], div[aria-posinset]"):
                try:
                    b = el.bounding_box()
                    if b and b["y"] < vh * 0.7 and b["y"] + b["height"] > vh * 0.25 and b["height"] > 120:
                        out.append(el)
                except Exception:
                    continue
        except Exception:
            pass
        return out

    def _like_visible_post(self):
        """Saamne wali (saaf) post ko Like. Gandi / nudity wali skip."""
        for post in self._visible_posts():
            try:
                if self._unsafe_text(post.inner_text()):
                    continue
                btn = None
                for b in post.query_selector_all("div[aria-label='Like'][role='button'], span[aria-label='Like'][role='button']"):
                    if b.is_visible():
                        btn = b; break
                if not btn:
                    continue
                self._human_click(None, btn)
                time.sleep(random.uniform(1, 2.5))
                return True
            except Exception:
                continue
        return False

    def _comment_visible_post(self, text):
        for post in self._visible_posts():
            try:
                if self._unsafe_text(post.inner_text()):
                    continue
                box = post.query_selector("div[contenteditable='true'][role='textbox']")
                if not box:
                    cb = post.query_selector("div[aria-label='Leave a comment'][role='button'], div[aria-label='Comment'][role='button']")
                    if cb:
                        cb.click(); time.sleep(random.uniform(1.5, 3))
                    box = self.page.query_selector("div[contenteditable='true'][role='textbox'][aria-label*='comment' i]")
                if not box:
                    continue
                box.click(); time.sleep(random.uniform(0.6, 1.5))
                box.type(spin(text), delay=random.randint(40, 110))
                time.sleep(random.uniform(0.5, 1.2))
                self.page.keyboard.press("Enter")
                time.sleep(random.uniform(2, 4))
                try:
                    self.page.keyboard.press("Escape")
                except Exception:
                    pass
                return True
            except Exception:
                continue
        return False

    def _human_feed(self, seconds, like_max=0, comment_max=0, comment_text=""):
        """Feed insaan ki tarah: thora scroll, kabhi ruk kar parhna, kabhi upar, kabhi like/comment."""
        end = time.time() + seconds
        likes = comments = 0
        while time.time() < end:
            try:
                if random.random() < 0.12:
                    self.page.mouse.wheel(0, -random.randint(150, 400))       # thora wapas
                else:
                    self.page.mouse.wheel(0, random.randint(300, 750))
            except Exception:
                pass
            time.sleep(random.uniform(1.2, 3.5))
            if random.random() < 0.25:
                time.sleep(random.uniform(3, 9))                                # post parh raha hai
            if likes < like_max and random.random() < 0.35:
                if self._like_visible_post():
                    likes += 1
                    self.log(f"    like {likes}/{like_max}")
            if comments < comment_max and comment_text and random.random() < 0.25:
                if self._comment_visible_post(comment_text):
                    comments += 1
                    self.log(f"    comment {comments}/{comment_max}")
        return likes, comments

    def _scroll_for(self, seconds, label=""):
        self._human_feed(seconds)

    def act_scroll_feed(self, minutes):
        secs = int(minutes * 60)
        self.log(T(f"  • Scrolling feed ~{minutes:.1f} min (1-2 likes)...", f"  • Feed scroll ~{minutes:.1f} min (1-2 like)..."))
        try:
            self._nav("home")
            time.sleep(random.uniform(2, 4))
            self._human_feed(secs, like_max=random.randint(1, 2))
        except Exception as e:
            self.log(T(f"    feed skipped: {e}", f"    feed skip: {e}"))

    def act_check_stories(self, minutes):
        secs = int(minutes * 60)
        self.log(T(f"  • Watching stories ~{minutes:.1f} min...", f"  • Stories dekh rahe ~{minutes:.1f} min..."))
        try:
            self._nav("home")
            time.sleep(random.uniform(3, 5))
            st = None
            for el in self.page.query_selector_all("a[href*='/stories/']"):
                try:
                    if el.is_visible() and "create" not in (el.get_attribute("href") or ""):
                        st = el; break
                except Exception:
                    continue
            if not st:
                self._human_feed(min(secs, 20)); return
            st.click(); time.sleep(random.uniform(2, 4))
            end = time.time() + secs
            while time.time() < end:
                time.sleep(random.uniform(3, 9))                 # story dekho
                if random.random() < 0.3:
                    self.page.keyboard.press("ArrowRight")       # kabhi agli par
            self.page.keyboard.press("Escape")
        except Exception as e:
            self.log(T(f"    stories skipped: {e}", f"    stories skip: {e}"))

    def _watch_secs(self, short=False):
        r = random.random()
        if short:                    # reels
            return random.uniform(2, 7) if r < 0.6 else (random.uniform(10, 25) if r < 0.92 else random.uniform(30, 60))
        return random.uniform(3, 12) if r < 0.55 else (random.uniform(20, 60) if r < 0.88 else random.uniform(60, 150))

    def _media_watch(self, secs, reels):
        """Videos/Reels insaan ki tarah: koi skip, koi lambi, achhi par kabhi like (max 2), gandi foran skip."""
        end = time.time() + secs
        likes, like_max = 0, random.randint(1, 2)
        while time.time() < end:
            try:
                main = self.page.query_selector("[role='main']")
                txt = (main.inner_text() if main else "")[:1500]
            except Exception:
                txt = ""
            if self._unsafe_text(txt):
                time.sleep(random.uniform(0.5, 1.5))              # gandi — foran aage
            else:
                w = min(self._watch_secs(short=reels), max(1, end - time.time()))
                time.sleep(w)
                if likes < like_max and w > 12 and random.random() < 0.4:
                    try:
                        for b in self.page.query_selector_all("div[aria-label='Like'][role='button']"):
                            if b.is_visible():
                                self._human_click(None, b); likes += 1
                                self.log(f"    like {likes}"); time.sleep(random.uniform(1, 2)); break
                    except Exception:
                        pass
            try:
                if reels:
                    self.page.keyboard.press("ArrowDown")
                else:
                    self.page.mouse.wheel(0, random.randint(550, 900))
            except Exception:
                pass
            time.sleep(random.uniform(1, 2.5))

    def act_scroll_videos(self, minutes):
        secs = int(minutes * 60)
        self.log(T(f"  • Watching videos ~{minutes:.1f} min...", f"  • Videos dekh rahe ~{minutes:.1f} min..."))
        try:
            self._nav("watch")
            time.sleep(random.uniform(3, 5))
            self._media_watch(secs, reels=False)
        except Exception as e:
            self.log(T(f"    videos skipped: {e}", f"    videos skip: {e}"))

    def act_scroll_reels(self, minutes):
        secs = int(minutes * 60)
        self.log(T(f"  • Watching reels ~{minutes:.1f} min...", f"  • Reels dekh rahe ~{minutes:.1f} min..."))
        try:
            self._nav("reels")
            time.sleep(random.uniform(3, 5))
            self._media_watch(secs, reels=True)
        except Exception as e:
            self.log(T(f"    reels skipped: {e}", f"    reels skip: {e}"))

    def act_reactions(self, count):
        self.log(T(f"  • Liking {count} posts (clean posts only)...", f"  • {count} post like (sirf saaf posts)..."))
        try:
            self._nav("home")
            time.sleep(random.uniform(3, 5))
            done = 0
            for _ in range(count * 8):
                if done >= count:
                    break
                self.page.mouse.wheel(0, random.randint(400, 900))
                time.sleep(random.uniform(1.5, 4))
                if random.random() < 0.5 and self._like_visible_post():     # har post nahi — kuch chhor ke
                    done += 1
                    self.log(T(f"    Like {done}/{count}", f"    Like {done}/{count}"))
                    time.sleep(random.uniform(2, 5))
        except Exception as e:
            self.log(T(f"    reaction skipped: {e}", f"    reaction skip: {e}"))

    def act_comments(self, count, text):
        self.log(T(f"  • Commenting on {count} posts...", f"  • {count} post par comment..."))
        try:
            self._nav("home")
            time.sleep(random.uniform(3, 5))
            done = 0
            for _ in range(count * 8):
                if done >= count:
                    break
                self.page.mouse.wheel(0, random.randint(500, 1000))
                time.sleep(random.uniform(2, 4))
                if random.random() < 0.45 and self._comment_visible_post(text):
                    done += 1
                    self.log(T(f"    Comment {done}/{count}", f"    Comment {done}/{count}"))
        except Exception as e:
            self.log(T(f"    comment skipped: {e}", f"    comment skip: {e}"))

    def _msg_today(self, add=0):
        acc = get_account(self.current_acc["id"]) or {}
        d = acc.get("msg_daily") or {}
        today = time.strftime("%Y-%m-%d")
        n = d.get("n", 0) if d.get("date") == today else 0
        if add:
            n += add
            update_account(self.current_acc["id"], msg_daily={"date": today, "n": n})
        return n

    def act_messages_reply(self, count, reply_on, text):
        """Naye messages hon to un mein se (max 2) ka jawab. Na hon to kisi friend ko halka sa message
        (din mein 1-2 se zyada nahi). Friends hi na hon to pehle 2 naye friends add."""
        self.log(T(f"  • Checking messages...", f"  • Messages check..."))
        text = text or "{Hi|Hey|Hello} {how are you?|kaise ho?|🙂}"
        try:
            self._nav("messages")
            time.sleep(random.uniform(4, 6))
            unread = self.page.evaluate("""() => {
                const out = [];
                document.querySelectorAll("a[href*='/messages/t/']").forEach((a, i) => {
                    const spans = Array.from(a.querySelectorAll('span')).filter(s => s.children.length === 0 && s.innerText.trim());
                    if (spans.length < 2) return;
                    const last = spans[spans.length - 1];
                    const w = parseInt(getComputedStyle(last).fontWeight || '400');
                    if (w >= 600 || /unread/i.test(a.getAttribute('aria-label') || '')) out.push(a.getAttribute('href'));
                });
                return out;
            }""") or []
            replied = 0
            if unread and reply_on:
                for href in unread[:min(max(1, count), 2)]:
                    try:
                        self._goto("https://www.facebook.com" + href if href.startswith("/") else href,
                                       wait_until="domcontentloaded")
                        time.sleep(random.uniform(3, 6))           # message parho
                        box = self.page.query_selector("div[aria-label*='Message' i][contenteditable='true']")
                        if box:
                            box.click(); box.type(spin(text), delay=random.randint(50, 120))
                            time.sleep(random.uniform(0.5, 1.5)); self.page.keyboard.press("Enter")
                            replied += 1
                            self.log(T(f"    Reply {replied}", f"    Reply {replied}"))
                            time.sleep(random.uniform(3, 6))
                    except Exception:
                        continue
                return
            if not unread:
                self._scroll_for(random.uniform(3, 6))
            if not reply_on or self._msg_today() >= 2:
                return
            # kisi friend ko halka message
            self._goto("https://www.facebook.com/me/friends", wait_until="domcontentloaded")
            time.sleep(random.uniform(4, 6))
            links = self.page.evaluate("""() => Array.from(document.querySelectorAll("[role='main'] a[href]"))
                .map(a => a.href).filter(h => /facebook\\.com\\/(profile\\.php\\?id=\\d+|[A-Za-z0-9.]+)$/.test(h.split('&')[0])
                    && !/\\/(friends|me|photos|videos|about)/.test(h))""") or []
            links = list(dict.fromkeys(links))
            if not links:
                self.log(T("    no friends yet — adding 2 new friends first", "    abhi friends nahi — pehle 2 naye friends add"))
                self.act_add_friends_suggest(2)
                return
            target = random.choice(links[:30])
            self._goto(target, wait_until="domcontentloaded"); time.sleep(random.uniform(4, 7))
            if self._click_button(["Message"]):
                time.sleep(random.uniform(3, 5))
                box = self.page.query_selector("div[aria-label*='Message' i][contenteditable='true']")
                if box:
                    box.click(); box.type(spin(text), delay=random.randint(50, 120))
                    time.sleep(random.uniform(0.5, 1.2)); self.page.keyboard.press("Enter")
                    self._msg_today(add=1)
                    self.log(T("    sent a friendly message to a friend", "    ek friend ko message bheja"))
                    time.sleep(random.uniform(2, 4))
                    try:
                        self.page.keyboard.press("Escape")
                    except Exception:
                        pass
        except Exception as e:
            self.log(T(f"    message skipped: {e}", f"    message skip: {e}"))

    def act_confirm_friends(self, count):
        self.log(T(f"  • Confirming friend requests ({count})...", f"  • Friend requests confirm ({count})..."))
        try:
            self._nav("friend_requests")
            time.sleep(4)
            done = 0
            btns = self.page.query_selector_all("div[aria-label='Confirm'][role='button']")
            for b in btns:
                if done >= count:
                    break
                try:
                    b.click()
                    done += 1
                    self.log(T(f"    Confirm {done}/{count}", f"    Confirm {done}/{count}"))
                    time.sleep(random.uniform(2, 4))
                except Exception:
                    continue
        except Exception as e:
            self.log(T(f"    confirm skipped: {e}", f"    confirm skip: {e}"))

    # ================= Bob Prime jaise naye Active kaam =================
    def _read_list(self, path_or_text):
        """File path ho to file ki lines, warna text ki lines/commas."""
        src = (path_or_text or "").strip()
        if src and os.path.isfile(src):
            try:
                src = open(src, encoding="utf-8", errors="ignore").read()
            except Exception:
                src = ""
        out = []
        for part in src.replace(",", "\n").splitlines():
            part = part.strip()
            if part and not part.startswith("#"):
                out.append(part)
        return out

    def _done_set(self, key):
        acc = get_account(self.current_acc["id"]) or {}
        return set(acc.get(key, []))

    def _mark_done(self, key, val):
        acc = get_account(self.current_acc["id"]) or {}
        lst = list(acc.get(key, []))
        if val not in lst:
            lst.append(val)
        update_account(self.current_acc["id"], **{key: lst[-2000:]})

    def act_add_friends_group_members(self, count):
        """Apne join kiye kisi group ke members mein se sirf larkon ko friend request."""
        import re as _re
        try:
            self._goto("https://www.facebook.com/groups/joins/?nav_source=tab", wait_until="domcontentloaded")
            time.sleep(random.uniform(4, 6))
            hrefs = self.page.evaluate("() => Array.from(document.querySelectorAll('a[href*=\"/groups/\"]')).map(a => a.href)") or []
            ids = []
            for h in hrefs:
                m = _re.search(r"/groups/([A-Za-z0-9._]+)/?(?:$|\?)", h)
                if m and m.group(1) not in ("joins", "feed", "discover", "create", "notifications") and m.group(1) not in ids:
                    ids.append(m.group(1))
            if not ids:
                self.log(T("  • No joined group — adding friends from suggestions instead.",
                           "  • Koi group join nahi — suggestions se friends add."))
                return self.act_add_friends_suggest(count)
            gid = random.choice(ids[:8])
            self._goto(f"https://www.facebook.com/groups/{gid}/members", wait_until="domcontentloaded")
            time.sleep(random.uniform(4, 7))
            return self.act_add_friends_suggest(count, here=True)
        except Exception as e:
            self.log(f"  • group members: {e}")
            return False

    def act_add_friends_new_id(self, count):
        """Nayi ID: pehle Friends page ki suggestions, kam milein to Home feed ('People you may know'),
        phir bhi kam to aakhir mein join kiye groups ke members. Sirf larke."""
        done = int(self.act_add_friends_suggest(count) or 0)
        if done < count:
            try:
                self.log(T("  • Not enough in Friends — trying Home feed suggestions...",
                           "  • Friends mein kam mile — Home feed ki suggestions..."))
                self._goto(FB_HOME, wait_until="domcontentloaded")
                time.sleep(random.uniform(3, 5))
                self._scroll_for(random.uniform(3, 6))
                done += int(self.act_add_friends_suggest(count - done, here=True) or 0)
            except Exception as e:
                self.log(f"  • home feed: {e}")
        if done < count:
            import re as _re
            try:
                self._goto("https://www.facebook.com/groups/joins/?nav_source=tab", wait_until="domcontentloaded")
                time.sleep(random.uniform(4, 6))
                hrefs = self.page.evaluate("() => Array.from(document.querySelectorAll('a[href*=\"/groups/\"]')).map(a => a.href)") or []
                ids = []
                for h in hrefs:
                    m = _re.search(r"/groups/([A-Za-z0-9._]+)/?(?:$|\?)", h)
                    if m and m.group(1) not in ("joins", "feed", "discover", "create", "notifications") and m.group(1) not in ids:
                        ids.append(m.group(1))
                if ids:
                    self.log(T("  • Trying group members...", "  • Group members se..."))
                    self._goto(f"https://www.facebook.com/groups/{random.choice(ids[:8])}/members", wait_until="domcontentloaded")
                    time.sleep(random.uniform(4, 7))
                    done += int(self.act_add_friends_suggest(count - done, here=True) or 0)
            except Exception as e:
                self.log(f"  • group members: {e}")
        self.log(T(f"  • Friend requests sent: {done}/{count}", f"  • Friend requests gayin: {done}/{count}"))
        return done

    def act_add_friends_suggest(self, count, here=False):
        """People You May Know se friend requests — SIRF larkon ko (naam se pehchaan; shak ho to skip),
        har dafa alag tarteeb (kabhi pehla, kabhi chautha...)."""
        self.log(T(f"  • Adding friends from suggestions — boys only ({count})...",
                   f"  • Suggestions se friends add — sirf larke ({count})..."))
        done = 0
        seen = set()
        try:
            if not here:
                self._nav("friend_suggestions")
                time.sleep(random.uniform(4, 6))
            for _ in range(count * 6):
                if done >= count:
                    break
                cards = self.page.evaluate("""() => {
                    const out = [];
                    document.querySelectorAll("div[aria-label='Add friend'][role='button'], div[aria-label='Add Friend'][role='button']")
                      .forEach((b, i) => {
                        let n = b, name = '';
                        for (let k = 0; k < 8 && n; k++) {
                            n = n.parentElement;
                            if (!n) break;
                            const a = n.querySelector("a[href*='facebook.com/'] span, a[role='link'] span");
                            if (a && a.innerText.trim()) { name = a.innerText.trim().split('\\n')[0]; break; }
                        }
                        const r = b.getBoundingClientRect();
                        out.push({i, name, vis: r.width > 0 && r.top > 0 && r.top < innerHeight});
                      });
                    return out;
                }""") or []
                btns = self.page.query_selector_all("div[aria-label='Add friend'][role='button'], div[aria-label='Add Friend'][role='button']")
                picked = None
                for c in cards:
                    if not c.get("vis") or c["name"] in seen:
                        continue
                    seen.add(c["name"])
                    g = guess_gender(c["name"])
                    if g != "male":
                        self.log(f"    skip ({'girl' if g == 'female' else 'not sure'}): {c['name']}")
                        continue
                    if random.random() < 0.4:             # kuch chhor ke (har dafa alag tarteeb)
                        continue
                    picked = c; break
                if picked and picked["i"] < len(btns):
                    try:
                        b = btns[picked["i"]]
                        b.scroll_into_view_if_needed(); time.sleep(random.uniform(0.8, 2))
                        self._human_click(None, b); done += 1
                        self.log(f"    add friend {done}/{count}: {picked['name']}")
                        time.sleep(random.uniform(3, 7))
                        continue
                    except Exception:
                        pass
                self.page.mouse.wheel(0, random.randint(400, 800)); time.sleep(random.uniform(1.5, 3))
        except Exception as e:
            self.log(T(f"    add friends skipped: {e}", f"    add friends skip: {e}"))
        return done

    def act_add_friends_uid(self, count, src):
        """UID / profile link list se friend request (jo pehle bheji, dobara nahi)."""
        lst = self._read_list(src)
        sent = self._done_set("friend_sent")
        todo = [u for u in lst if u not in sent]
        random.shuffle(todo)
        self.log(T(f"  • Add friends from UID list ({min(count, len(todo))})...",
                   f"  • UID list se friends add ({min(count, len(todo))})..."))
        done = 0
        for u in todo:
            if done >= count:
                break
            try:
                self._goto(self._norm_target(u), wait_until="domcontentloaded")
                time.sleep(random.uniform(4, 7))
                self._scroll_for(random.uniform(2, 5))
                self.page.mouse.wheel(0, -3000); time.sleep(1)
                if self._click_button(["Add friend", "Add Friend"]):
                    done += 1
                    self.log(f"    request sent {done}/{count}: {u}")
                self._mark_done("friend_sent", u)
                time.sleep(random.uniform(6, 14))
            except Exception as e:
                self.log(f"    {u}: {e}")
        return done

    def act_follow_pages(self, count, src):
        """Page / profile list ko follow ya like karo (jo pehle kiye, dobara nahi)."""
        lst = self._read_list(src)
        dn = self._done_set("followed")
        todo = [u for u in lst if u not in dn]
        random.shuffle(todo)
        self.log(T(f"  • Following pages ({min(count, len(todo))})...", f"  • Pages follow ({min(count, len(todo))})..."))
        done = 0
        for u in todo:
            if done >= count:
                break
            try:
                self._goto(self._norm_target(u), wait_until="domcontentloaded")
                time.sleep(random.uniform(4, 7))
                self._scroll_for(random.uniform(3, 8))
                self.page.mouse.wheel(0, -4000); time.sleep(1)
                if self._click_button(["Follow", "Like"]):
                    done += 1
                    self.log(f"    followed {done}/{count}: {u}")
                self._mark_done("followed", u)
                time.sleep(random.uniform(5, 12))
            except Exception as e:
                self.log(f"    {u}: {e}")
        return done

    # ---------- Page status / copyright / monetization ----------
    _STATUS_URLS = ["https://www.facebook.com/professional_dashboard/account_status/",
                    "https://www.facebook.com/professional_dashboard/",
                    "https://www.facebook.com/accountquality/"]
    _MON_URLS = ["https://www.facebook.com/professional_dashboard/monetization/",
                 "https://www.facebook.com/professional_dashboard/monetization_overview/"]

    def _page_text(self):
        try:
            return (self.page.inner_text("[role='main']") or "")
        except Exception:
            try:
                return self.page.inner_text("body")
            except Exception:
                return ""

    @staticmethod
    def _status_from_text(low):
        """Account status page ka text -> 'Good' / 'Recommendation suspended' / 'Restricted' ... (asal check)."""
        for k in ("no restrictions or violations", "no restrictions", "no violations"):
            low = low.replace(k, " ")
        checks = (
            (("not recommended", "isn't recommended", "can't be recommended", "cannot be recommended",
              "not eligible to be recommended", "isn't eligible to be recommended", "recommendations are limited",
              "limited distribution", "less likely to be recommended"), "Recommendation suspended"),
            (("page is restricted", "has been restricted", "is restricted", "restricted from", "has restrictions",
              "temporarily restricted"), "Restricted"),
            (("unpublished",), "Unpublished"),
            (("at risk",), "At risk"),
            (("removed for copyright", "intellectual property violation", "copyright violation", "copyright strike"),
             "Copyright issue"),
            (("went against our community standards", "violated our", "community standards violation"), "Violation"),
        )
        found = [lab for keys, lab in checks if any(k in low for k in keys)]
        if found:
            return ", ".join(dict.fromkeys(found))
        if any(k in low for k in ("you're all set", "you are all set", "can be recommended", "no issues",
                                  "eligible to be recommended", "everything looks good", "in good standing")):
            return "Good"
        return "Good" if low.strip() and ("account status" in low or "page status" in low) else "Unknown"

    @staticmethod
    def _monet_from_text(t):
        """Monetization page ka text -> Bob jaisa: 'Star [Setup]' / 'Star' / 'CM [Setup]' / 'Not eligible' / 'No'."""
        t = (t or "").lower()
        if not t.strip():
            return "Unknown"
        out = []
        setup = any(k in t for k in ("set up", "setup", "get started", "onboard", "finish setting", "complete setup"))
        if "star" in t:
            out.append("Star [Setup]" if setup and not any(k in t for k in ("stars received", "you've received")) else "Star")
        if "content monetization" in t or "in-stream" in t or "reels ads" in t or "performance bonus" in t:
            if "unlock" in t or "not yet" in t or "requirement" in t:
                out.append("Unlock CM")
            else:
                out.append("CM [Setup]" if setup else "CM")
        if out:
            return ", ".join(out)
        if any(k in t for k in ("not eligible", "isn't eligible", "not yet eligible", "doesn't meet", "don't meet")):
            return "Not eligible"
        return "No"

    def check_page_health(self, name):
        """Post ke baad (insaan ki tarah) page ki haalat dekho: followers, reach, engagement, monetize, status.
        Sab Logs Viewer mein jata hai. Zero ho to zero hi likha jata hai."""
        tgt = getattr(self, "target_page", None) or {}
        if not tgt:
            return {}
        if not self._ensure_acting_as_page():
            return {}
        self.log(T(f"Checking page: {name} — status, monetize, reach, followers, engagement…",
                   f"Page check: {name} — status, monetize, reach, followers, engagement…"))
        res = {}
        # 1) page khol kar followers
        try:
            if tgt.get("url"):
                self._goto(tgt["url"]); time.sleep(random.uniform(4, 7))
                try:
                    self.page.mouse.wheel(0, random.randint(300, 700)); time.sleep(random.uniform(1.5, 3))
                except Exception:
                    pass
                import re as _re
                bt = self._body_snip(6000)
                m = _re.search(r"([\d.,]+\s*[KkMm]?)\s+followers", bt, _re.I)
                if m and parse_count(m.group(1).replace(" ", "")) is not None:
                    res["followers"] = parse_count(m.group(1).replace(" ", ""))
                elif _re.search(r"\bfollowers\b", bt, _re.I) is None and "likes" in bt.lower():
                    pass
        except Exception:
            pass
        # 2) dashboard / insights: reach + engagement (+ followers)
        for u in ("https://www.facebook.com/professional_dashboard/insights/",
                  "https://www.facebook.com/professional_dashboard/"):
            try:
                self._goto(u); time.sleep(random.uniform(6, 9))
                t = self._page_text()
                r = page_metric(t, ["Reach", "Viewers", "Accounts reached", "Post reach"])
                e = page_metric(t, ["Content interactions", "Engagement", "Post engagements", "Engagements", "Interactions"])
                fo = page_metric(t, ["Followers", "Total followers"])
                if r is not None and "reach" not in res:
                    res["reach"] = r
                if e is not None and "engage" not in res:
                    res["engage"] = e
                if fo is not None and "followers" not in res:
                    res["followers"] = fo
                if "reach" in res and "engage" in res:
                    break
            except Exception:
                pass
        # 3) status (recommendation / restrictions)
        st_txt = ""
        for u in ("https://www.facebook.com/professional_dashboard/account_status/",
                  "https://www.facebook.com/accountquality/"):
            try:
                self._goto(u); time.sleep(random.uniform(5, 8))
                st_txt = self._page_text()
                if st_txt and len(st_txt) > 80:
                    break
            except Exception:
                pass
        res["status"] = self._status_from_text(st_txt.lower())
        # 4) monetization
        mt = ""
        for u in self._MON_URLS:
            try:
                self._goto(u); time.sleep(random.uniform(5, 8))
                mt = self._page_text()
                if mt and len(mt) > 80:
                    break
            except Exception:
                pass
        res["monetization"] = self._monet_from_text(mt)
        # dashboard par mile na mile — number na mila to 0 (Danish: zero ho to zero likho)
        for k in ("followers", "reach", "engage"):
            res.setdefault(k, 0)
        res["checked"] = time.strftime("%Y-%m-%d %H:%M")
        page_stats_set(name, **res)
        self.log(T(f"Page check: {name} → Status: {res['status']} | Monetize: {res['monetization']} | "
                   f"Reach: {res['reach']:,} | Followers: {res['followers']:,} | Engage: {res['engage']:,}",
                   f"Page check: {name} → Status: {res['status']} | Monetize: {res['monetization']} | "
                   f"Reach: {res['reach']:,} | Followers: {res['followers']:,} | Engage: {res['engage']:,}"))
        return res

    def check_page_status(self, delete_copyright=False):
        """Har tick kiye page par: Flagged / Not recommended / restrictions + monetization maloomat.
        delete_copyright=True ho to copyright wali flagged videos delete."""
        acc = self.current_acc
        targets = [{"name": f"ID: {acc['name']}", "url": "", "_profile": True}] + \
            [p for p in (get_account(acc["id"]) or {}).get("pages", []) if p.get("enabled")]
        report = {}
        for tgt in targets:
            name = tgt.get("name") or tgt.get("url") or "profile"
            self.log(T(f"  • Page status: {name}", f"  • Page status: {name}"))
            try:
                self.target_page = tgt if tgt.get("url") else None
                if tgt.get("url"):
                    self._go_to_page()
                elif tgt.get("_profile"):
                    self._switch_to_profile()
                txt = ""
                for u in self._STATUS_URLS:
                    try:
                        self._goto(u, wait_until="domcontentloaded"); time.sleep(random.uniform(5, 8))
                        txt += "\n" + self._page_text()
                    except Exception:
                        pass
                low = txt.lower()
                flags = []
                for k, lab in (("not recommended", "Not Recommended"), ("isn't recommended", "Not Recommended"),
                               ("not eligible", "Not eligible"), ("restricted", "Restricted"),
                               ("flagged", "Flagged"), ("copyright", "Copyright issue"),
                               ("intellectual property", "Copyright issue"), ("violat", "Violation"),
                               ("at risk", "At risk"), ("unpublished", "Unpublished")):
                    if k in low and lab not in flags:
                        flags.append(lab)
                ok_words = ("no restrictions" in low or "you're all set" in low or "no issues" in low
                            or "can be recommended" in low)
                status = ", ".join(flags) if flags else ("OK" if ok_words else "Unknown")
                removed = 0
                if delete_copyright and ("copyright" in low or "intellectual property" in low):
                    removed = self._delete_copyright_items()
                money = ""
                for u in self._MON_URLS:
                    try:
                        self._goto(u, wait_until="domcontentloaded"); time.sleep(random.uniform(5, 8))
                        mt = self._page_text()
                        lines = [l.strip() for l in mt.splitlines() if l.strip()]
                        keep = [l for l in lines if any(w in l.lower() for w in
                                ("$", "earning", "eligib", "monetiz", "payout", "estimated", "in-stream", "reels",
                                 "bonus", "followers", "minutes viewed", "requirement"))]
                        if keep:
                            money = " | ".join(keep[:10])[:600]
                            break
                    except Exception:
                        pass
                ml = money.lower()
                if any(k in ml for k in ("not eligible", "isn't eligible", "not yet eligible", "doesn't meet",
                                         "don't meet", "not meet")):
                    mon = "Monetization: NOT eligible"
                elif any(k in ml for k in ("you're eligible", "you are eligible", "eligible to", "get started",
                                           "start earning", "earnings", "onboard", "payout")):
                    mon = "Monetization: ELIGIBLE / active"
                else:
                    mon = "Monetization: unknown"
                status = f"{status} | {mon}"
                report[name] = {"time": time.strftime("%Y-%m-%d %H:%M"), "status": status,
                                "monetization": money, "copyright_removed": removed}
                if not tgt.get("_profile"):
                    page_stats_set(name, status=short_status(", ".join(flags) if flags else ("OK" if ok_words else "Unknown")),
                                   monetization=short_monet(money), acc_id=acc["id"])
                self.log(T(f"    → {name}: {status}" + (f" | removed {removed} copyright item(s)" if removed else ""),
                           f"    → {name}: {status}" + (f" | {removed} copyright item delete" if removed else "")))
                if money:
                    self.log(f"    $ {money[:200]}")
                add_page_history(name, "-", "status", status)
            except Exception as e:
                self.log(f"    status error: {e}")
        self.target_page = None
        if report:
            old = (get_account(acc["id"]) or {}).get("page_status", {})
            old.update(report)
            update_account(acc["id"], page_status=old)
            # pages list mein bhi status dikhao
            a2 = get_account(acc["id"]) or {}
            pg = a2.get("pages") or []
            for p in pg:
                r = report.get(p.get("name") or p.get("url"))
                if r:
                    p["status"] = r["status"]
            if pg:
                update_account(acc["id"], pages=pg)
        return report

    def _switch_to_profile(self):
        """Agar page ke taur par switched hain to wapas apni profile par."""
        try:
            self._nav("home"); time.sleep(3)
            if self._click_button(["Your profile", "Account controls and settings"]):
                time.sleep(2)
                self._click_button(["Switch to " + self.current_acc.get("name", ""), "See all profiles"])
                time.sleep(3)
        except Exception:
            pass

    def detect_profile_info(self):
        """Facebook se khud: naam, DOB, gender, city/country. Account mein save."""
        import re as _re
        acc = self.current_acc
        self.log(T("  • Detecting profile info (name, DOB, gender, location)...",
                   "  • Profile info dhoondh rahe hain (naam, DOB, gender, location)..."))
        upd = {}
        try:
            self._nav("me"); time.sleep(random.uniform(2.5, 4))
            u0 = self._fb_uid()
            cur = (self.page.url or "").lower()
            if u0 and not ("/me" in cur or u0 in cur or "profile.php" in cur or
                           self.page.query_selector("a[href*='/friends'][href*='sk=friends'], [aria-label='Edit profile']")):
                self._goto(f"https://www.facebook.com/profile.php?id={u0}", wait_until="domcontentloaded")
                time.sleep(random.uniform(2.5, 4))
            nm = ""
            # 1) profile ke andar asli h1 (naam) — saare h1 dekho, pehla sahi naam lo
            for _try in range(3):
                try:
                    cands = self.page.evaluate("""() => {
                        // sab se pakka: tab ka title "Naam | Facebook" aur og:title, phir sirf h1 (h2 = "Posts", "Intro" wagaira)
                        const out = [];
                        out.push(document.title || '');
                        const og = document.querySelector('meta[property="og:title"]');
                        if (og) out.push(og.content || '');
                        const main = document.querySelector('[role="main"]');
                        for (const h of (main || document).querySelectorAll('h1')) {
                            const r = h.getBoundingClientRect();
                            if (r.width > 0 && r.height > 0) out.push(h.innerText || '');
                        }
                        return out;
                    }""") or []
                except Exception:
                    cands = []
                for c in cands:
                    v = valid_fb_name(c, acc)
                    if v:
                        nm = v; break
                if nm:
                    break
                time.sleep(2)
            # 2) Home ke baayen menu mein apni profile ka link (naam ke saath)
            if not nm and u0:
                try:
                    self._goto(FB_HOME, wait_until="domcontentloaded"); time.sleep(random.uniform(2.5, 4))
                    cands = self.page.evaluate("""(uid) => {
                        const out = [];
                        for (const a of document.querySelectorAll('a[href*="' + uid + '"], [role="navigation"] a[href*="/me"]')) {
                            const t = (a.innerText || a.getAttribute('aria-label') || '').trim();
                            if (t) out.push(t);
                        }
                        return out;
                    }""", u0) or []
                    for c in cands:
                        v = valid_fb_name(c, acc)
                        if v:
                            nm = v; break
                    self._goto(f"https://www.facebook.com/profile.php?id={u0}", wait_until="domcontentloaded")
                    time.sleep(random.uniform(2, 3.5))
                except Exception:
                    pass
            if not nm:
                self.log(T("    (real profile name not found this time — will try again next login; email name NOT used)",
                           "    (asli profile naam is dafa nahi mila — agli login par dobara; email wala naam NAHI lagaya)"))
            if nm:
                upd["name"] = nm
                upd["name_ok"] = True
            # asli DP (profile picture) save — export ke waqt folder mein copy hogi
            try:
                dp_url = self.page.evaluate("""() => {
                    const m = document.querySelector('[role="main"]') || document;
                    const im = m.querySelector('svg[aria-label] image, a[href*="photo"] svg image');
                    if (im) return im.getAttribute('xlink:href') || im.getAttribute('href');
                    const og = document.querySelector('meta[property="og:image"]');
                    return og ? og.content : '';
                }""") or ""
                if dp_url.startswith("http"):
                    body = self.page.request.get(dp_url, timeout=20000).body()
                    if body and len(body) > 2000:
                        dd = os.path.join(DATA_DIR, "dp"); os.makedirs(dd, exist_ok=True)
                        key = (self._fb_uid() or acc.get("id", "x")).replace("@", "_")
                        fp = os.path.join(dd, key + ".jpg")
                        with open(fp, "wb") as f:
                            f.write(body)
                        upd["dp"] = fp
            except Exception:
                pass
            uid = self._fb_uid()
            if uid:
                upd["uid"] = uid
            for slug in ("about_contact_and_basic_info", "about_places", "about_overview", "about_profile_transparency"):
                try:
                    if uid:
                        self._goto(f"https://www.facebook.com/profile.php?id={uid}&sk={slug}", wait_until="domcontentloaded")
                    else:
                        self._goto(f"https://www.facebook.com/me/{slug}", wait_until="domcontentloaded")
                    time.sleep(random.uniform(2, 3.5))
                    lines = [l.strip() for l in self._page_text().splitlines() if l.strip()]
                except Exception:
                    continue
                for i, l in enumerate(lines):
                    low = l.lower()
                    nxt = lines[i + 1] if i + 1 < len(lines) else ""
                    prv = lines[i - 1] if i > 0 else ""
                    if low in ("birth date", "birthday", "date of birth") and "dob" not in upd:
                        v = prv if prv and not prv.lower().startswith(("basic info", "contact")) else nxt
                        if v and _re.search(r"\d", v):
                            upd["dob"] = v
                    elif low == "birth year" and prv:
                        upd["dob"] = (upd.get("dob", "") + " " + prv).strip()
                    elif low == "gender" and prv in ("Male", "Female", "Non-binary", "Custom"):
                        upd["gender"] = prv
                    elif low in ("current city", "lives in") and prv and "city" not in upd:
                        upd["city"] = prv
                    elif low.startswith("lives in "):
                        upd["city"] = l[9:].strip()
                    elif low == "hometown" and prv and "hometown" not in upd:
                        upd["hometown"] = prv
                    if (low.startswith(("joined facebook", "joined on", "joined ")) or low in ("date created", "account created", "created")) \
                            and "created" not in upd:
                        m = _re.search(r"(\w+ \d{1,2}, \d{4}|\w+ \d{4}|\d{4})", l + " " + (nxt if low in ("date created", "account created", "created") else ""))
                        if m:
                            upd["created"] = m.group(1)
            if "created" not in upd:
                # profile ke Intro mein aksar "Joined June 2020" likha hota hai
                for url in ([f"https://www.facebook.com/profile.php?id={uid}"] if uid else []) + \
                           ([f"https://www.facebook.com/profile.php?id={uid}&sk=about_profile_transparency"] if uid else []):
                    try:
                        self._goto(url, wait_until="domcontentloaded"); time.sleep(random.uniform(3, 4.5))
                        m = _re.search(r"(?:Joined|Date joined|Joined Facebook)\s*(?:on|in)?\s*:?\s*"
                                       r"((?:January|February|March|April|May|June|July|August|September|October|November|December)"
                                       r"(?:\s+\d{1,2},)?\s+\d{4})", self._page_text())
                        if m:
                            upd["created"] = m.group(1); break
                    except Exception:
                        continue
            if upd.get("created"):
                upd["fb_created"] = upd["created"]       # Facebook wali asli creation date
            if upd.get("city") and not upd.get("country"):
                parts = [x.strip() for x in upd["city"].split(",")]
                if len(parts) >= 2:
                    upd["country"] = parts[-1]
            # IP location (isi browser ke IP/VPN se)
            try:
                if not (get_account(acc["id"]) or {}).get("ip_info"):
                    r = self.page.request.get("http://ip-api.com/json/?fields=status,country,countryCode,regionName,city,query",
                                              timeout=15000)
                    jj = r.json()
                    if jj.get("status") == "success":
                        update_account(acc["id"], ip_info=jj)
            except Exception:
                pass
            if not upd.get("country"):
                ii = (get_account(acc["id"]) or {}).get("ip_info") or {}
                if ii.get("country"):
                    upd.setdefault("country", ii["country"])
        except Exception as e:
            self.log(f"    profile info error: {e}")
        if upd:
            upd["last_update"] = _now_str()[:16]
            update_account(acc["id"], **upd)
            self.log("    → " + ", ".join(f"{k}: {v}" for k, v in upd.items() if k != "last_update"))
            try:
                APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
            except Exception:
                pass
        return upd

    def check_primary_location(self):
        """Account ki PRIMARY LOCATION (Facebook jo mulk maanta hai)."""
        acc = self.current_acc
        self.log(T("  • Checking primary location...", "  • Primary location check..."))
        urls = [u for u in [load_settings().get("primary_loc_url", "").strip()] if u] + [
            "https://www.facebook.com/primary_location/info",
            "https://accountscenter.facebook.com/info_and_permissions",
            "https://www.facebook.com/professional_dashboard/account_status/",
            "https://www.facebook.com/settings?tab=account_status"]
        found = ""
        for u in urls:
            try:
                self._goto(u, wait_until="domcontentloaded"); time.sleep(random.uniform(5, 7))
                full = self._page_text()
                import re as _re
                m = _re.search(r"primary (?:location|country)[^\n]*?\b(?:is|:)\s*([A-Z][A-Za-z .,'-]{2,50})", full)
                if m:
                    found = m.group(1).strip().rstrip("."); break
                lines = [l.strip() for l in full.splitlines() if l.strip()]
                for i, l in enumerate(lines):
                    if "primary location" in l.lower() or "primary country" in l.lower():
                        cand = [x for x in lines[i + 1:i + 4] if 1 < len(x) < 60]
                        if cand:
                            found = cand[0]; break
                if found:
                    break
            except Exception:
                continue
        if found:
            update_account(acc["id"], primary_loc=found, last_update=_now_str()[:16])
            self.log(T(f"    → Primary location: {found}", f"    → Primary location: {found}"))
            try:
                APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
            except Exception:
                pass
        else:
            update_account(acc["id"], primary_loc="Unknown", last_update=_now_str()[:16])
            self.log(T("    primary location not shown by Facebook → Unknown",
                       "    Facebook ne primary location nahi dikhayi → Unknown"))
        return found

    def act_professional_mode(self):
        """ID par Professional mode ON."""
        self.log(T("  • Turning on Professional mode...", "  • Professional mode ON kar rahe hain..."))
        try:
            self._nav("me"); time.sleep(random.uniform(5, 7))
            txt = self._page_text().lower()
            if "professional dashboard" in txt or "turn off professional mode" in txt:
                self.log(T("    already ON ✔", "    pehle se ON ✔"))
                update_account(self.current_acc["id"], pro_mode=True)
                return True
            opened = self._click_button(["Profile settings see more options", "See more options", "More"])
            time.sleep(2)
            if not self._click_button(["Turn on professional mode", "Turn on Professional mode"]):
                if not opened:
                    self.log(T("    option not found", "    option nahi mila")); return False
                self.log(T("    'Turn on professional mode' not found", "    'Turn on professional mode' nahi mila"))
                return False
            time.sleep(3)
            for _ in range(3):
                if self._click_button(["Turn on", "Continue", "Next", "Done"]):
                    time.sleep(3)
            update_account(self.current_acc["id"], pro_mode=True)
            self.log(T("    Professional mode ON ✔", "    Professional mode ON ✔"))
            return True
        except Exception as e:
            self.log(f"    professional mode error: {e}")
            return False

    def act_professional_mode_off(self):
        """ID par Professional mode OFF."""
        self.log(T("  • Turning OFF Professional mode...", "  • Professional mode OFF kar rahe hain..."))
        try:
            self._nav("me"); time.sleep(random.uniform(5, 7))
            txt = self._page_text().lower()
            if "turn on professional mode" in txt:
                self.log(T("    already OFF ✔", "    pehle se OFF ✔"))
                update_account(self.current_acc["id"], pro_mode=False)
                return True
            self._click_button(["Profile settings see more options", "See more options", "More"])
            time.sleep(2)
            if not self._click_button(["Turn off professional mode", "Turn off Professional mode"]):
                self.log(T("    'Turn off professional mode' not found", "    'Turn off professional mode' nahi mila"))
                return False
            time.sleep(3)
            for _ in range(3):
                if self._click_button(["Turn off", "Confirm", "Continue", "Done"]):
                    time.sleep(3)
            update_account(self.current_acc["id"], pro_mode=False)
            self.log(T("    Professional mode OFF ✔", "    Professional mode OFF ✔"))
            return True
        except Exception as e:
            self.log(f"    professional mode off error: {e}")
            return False

    def act_enable_2fa(self):
        """2FA ON (Authentication app) — key nikaal kar code daalta hai aur key account mein save karta hai."""
        import re as _re
        acc = self.current_acc
        self.log(T("  • Enabling 2FA (authentication app)...", "  • 2FA ON kar rahe hain (authentication app)..."))
        try:
            self._goto("https://accountscenter.facebook.com/password_and_security/two_factor"); time.sleep(random.uniform(6, 8))
            bt = self._body_snip(3000).lower()
            if "two-factor authentication is on" in bt or "authentication is on" in bt:
                self.log(T("    2FA is already ON", "    2FA pehle se ON hai")); return True
            # account chuno (pehla account card)
            try:
                loc = self.page.get_by_role("button", name=_re.compile(r"Facebook", _re.I))
                if loc.count():
                    loc.first.click(); time.sleep(4)
            except Exception:
                pass
            # password dobara mange to
            try:
                pw = self.page.query_selector("input[type='password']")
                if pw and pw.is_visible() and acc.get("password"):
                    pw.fill(acc["password"]); time.sleep(1)
                    self._click_button(["Continue", "Submit", "Next"]); time.sleep(5)
            except Exception:
                pass
            self._click_button(["Authentication app", "Authentication App"]); time.sleep(2)
            self._click_button(["Next", "Continue"]); time.sleep(5)
            txt = self._body_snip(5000)
            m = _re.search(r"\b([A-Z2-7]{4}(?:\s?[A-Z2-7]{4}){3,7})\b", txt)
            if not m:
                self.log(T("    2FA key not found on the page", "    2FA key page par nahi mili")); return False
            secret = m.group(1).replace(" ", "")
            self._click_button(["Next", "Continue"]); time.sleep(4)
            code = totp_now(secret)
            box = None
            for sel in ("input[type='text']", "input[inputmode='numeric']", "input"):
                for el in self.page.query_selector_all(sel):
                    if el.is_visible():
                        box = el; break
                if box:
                    break
            if not box:
                self.log(T("    code box not found", "    code wala khana nahi mila")); return False
            box.fill(code); time.sleep(1)
            self._click_button(["Next", "Continue", "Submit", "Confirm"]); time.sleep(6)
            self._click_button(["Done", "Close"])
            update_account(acc["id"], twofa=secret)
            self.log(T(f"    2FA ON ✔ — key saved to account ({secret[:4]}…)", f"    2FA ON ✔ — key account mein save ({secret[:4]}…)"))
            try:
                APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
            except Exception:
                pass
            return True
        except Exception as e:
            self.log(f"    2FA error: {e}")
            return False

    def act_create_page(self, name, category="Digital creator", bio=""):
        """Naya Facebook Page banao (personal profile se)."""
        acc = self.current_acc
        self.log(T(f"  • Creating page: {name} ({category})", f"  • Page bana rahe hain: {name} ({category})"))
        try:
            pname = acc.get("fb_name") or acc.get("name") or ""
            aid, aname = self._acting_info()
            if aname and pname and not self._name_matches(aname, pname):
                self._switch_via_menu(pname)
            self._goto("https://www.facebook.com/pages/creation/"); time.sleep(random.uniform(6, 8))
            filled = False
            for sel in ("input[aria-label*='Page name' i]", "label:has-text('Page name') input", "input[type='text']"):
                try:
                    el = self.page.query_selector(sel)
                    if el and el.is_visible():
                        el.click(); time.sleep(0.5); el.fill("")
                        self.page.keyboard.type(name, delay=random.randint(60, 120)); filled = True; break
                except Exception:
                    pass
            if not filled:
                self.log(T("    'Page name' box not found", "    'Page name' khana nahi mila")); return False
            time.sleep(1.5)
            for sel in ("input[aria-label*='Category' i]", "label:has-text('Category') input"):
                try:
                    el = self.page.query_selector(sel)
                    if el and el.is_visible():
                        el.click(); time.sleep(0.5)
                        self.page.keyboard.type(category, delay=random.randint(60, 120)); time.sleep(3)
                        opt = self.page.query_selector("[role='option']")
                        if opt:
                            opt.click()
                        else:
                            self.page.keyboard.press("ArrowDown"); self.page.keyboard.press("Enter")
                        break
                except Exception:
                    pass
            time.sleep(1.5)
            if bio:
                try:
                    ta = self.page.query_selector("textarea")
                    if ta and ta.is_visible():
                        ta.fill(bio)
                except Exception:
                    pass
            if not self._click_button(["Create Page", "Create page", "Create"]):
                self.log(T("    'Create Page' button not found", "    'Create Page' button nahi mila")); return False
            time.sleep(random.uniform(9, 12))
            for _ in range(6):
                if not self._click_button(["Next", "Skip", "Not now", "Done", "Continue"]):
                    break
                time.sleep(3)
            url = self.page.url or ""
            import re as _re
            m = _re.search(r"profile\.php\?id=(\d+)", url) or _re.search(r"facebook\.com/(\d{8,})", url)
            page_url = f"https://www.facebook.com/profile.php?id={m.group(1)}" if m else ""
            a2 = get_account(acc["id"]) or {}
            pg = a2.get("pages") or []
            if not any((p.get("name") or "").strip().lower() == name.strip().lower() for p in pg):
                pg.append({"name": name, "url": page_url, "enabled": False})
                update_account(acc["id"], pages=pg)
            self.log(T(f"    Page created ✔ {name} {page_url}", f"    Page ban gaya ✔ {name} {page_url}"))
            try:
                APP_INSTANCE.after(0, APP_INSTANCE._refresh_all_panels)
            except Exception:
                pass
            if pname:
                self._switch_via_menu(pname)
            return True
        except Exception as e:
            self.log(f"    create page error: {e}")
            return False

    def _delete_copyright_items(self):
        """Account status / support inbox mein copyright wale items ke 'Delete/Remove' dabao."""
        removed = 0
        for u in ["https://www.facebook.com/professional_dashboard/account_status/",
                  "https://www.facebook.com/support/"]:
            try:
                self._goto(u, wait_until="domcontentloaded"); time.sleep(6)
                for _ in range(10):
                    items = self.page.query_selector_all("[role='main'] [role='listitem'], [role='main'] [role='row'], "
                                                         "[role='main'] div[role='button']")
                    hit = None
                    for it in items:
                        try:
                            t = (it.inner_text() or "").lower()
                        except Exception:
                            continue
                        if "copyright" in t or "intellectual property" in t:
                            hit = it; break
                    if not hit:
                        break
                    hit.click(); time.sleep(4)
                    if self._click_button(["Delete video", "Remove video", "Delete post", "Remove post",
                                           "Delete", "Remove"]):
                        time.sleep(2)
                        self._click_button(["Delete", "Remove", "Confirm"])
                        removed += 1
                        self.log(f"    copyright item removed ({removed})")
                        time.sleep(4)
                        self._goto(u, wait_until="domcontentloaded"); time.sleep(5)
                    else:
                        break
            except Exception as e:
                self.log(f"    copyright cleanup: {e}")
        return removed

    def act_checkin_post(self, caption="", photo_folder="", with_photo=False, do_checkin=True):
        """Profile par post: CHECK-IN (IP wali city) aur/ya photo + caption.
        do_checkin=False -> sirf photo post (folder se, har ID ki alag photo)."""
        acc = get_account(self.current_acc["id"]) or self.current_acc
        info = acc.get("ip_info") or {}
        city = info.get("city") or "" if do_checkin else ""
        place = ", ".join(x for x in (city, info.get("regionName", "")) if x) if do_checkin else ""
        photo = ""
        upload = ""
        if with_photo and photo_folder:
            try:
                ensure_photos(photo_folder, self.log)          # folder khaali/kam -> khud photos download
            except Exception as e:
                self.log(f"    photos download: {e}")
            if os.path.isdir(photo_folder):
                photo = self._pick_media(photo_folder, "checkin_photos", "photo")
            if photo:
                upload = vary_photo(photo)                    # har ID ke liye thori badli hui (crop/roshni/rang)
        if not caption:
            caption = ai_caption(city if do_checkin else "", photo or None, self.log)   # har dafa alag, English
        self._last_post_photo = bool(photo)
        if not do_checkin and not photo:
            self.log(T("  • Photo post: no unused photo in folder — skipped.", "  • Photo post: folder mein nayi photo nahi — skip."))
            return False
        self.log(T((f"  • Check-in post: {place or '(no IP city)'}" if do_checkin else "  • Photo post") + (f" + photo {os.path.basename(photo)}" if photo else ""),
                   (f"  • Check-in post: {place or '(IP city nahi)'}" if do_checkin else "  • Photo post") + (f" + photo {os.path.basename(photo)}" if photo else "")))
        try:
            self._nav("home"); time.sleep(random.uniform(4, 7))
            if not self._click_button(["What's on your mind", "Create a post", "Create post"]):
                el = self.page.query_selector("div[role='button']:has-text(\"What's on your mind\")")
                if el:
                    el.click()
            time.sleep(3)
            if photo:
                fi = self._find_file_input(media="image")
                if not fi:
                    self._click_button(["Photo/video", "Photo/Video"]); time.sleep(2)
                    fi = self._find_file_input(media="image")
                if fi:
                    fi.set_input_files(upload or photo); time.sleep(6)
            if place:
                if self._click_button(["Check in", "Check In", "Check-in"]):
                    time.sleep(3)
                    box = self.page.query_selector("input[placeholder*='Where are you' i]") or \
                        self.page.query_selector("input[aria-label*='Search' i][type='search']") or \
                        self.page.query_selector("[role='dialog'] input[type='text']")
                    if box:
                        box.click(); box.type(city or place, delay=60); time.sleep(4)
                        opt = self.page.query_selector("[role='dialog'] [role='listbox'] [role='option'], "
                                                       "[role='dialog'] ul [role='button']")
                        if opt:
                            opt.click(); time.sleep(3)
                        else:
                            self.page.keyboard.press("Enter"); time.sleep(3)
            if caption:
                self._fill_caption(spin(caption))
            time.sleep(2)
            ok = self._click_button(["Post", "Share now", "Share"])
            time.sleep(6)
            if ok and photo:
                self._mark_done("checkin_photos", os.path.basename(photo))
            self.log(T(f"    check-in post {'done ✔' if ok else 'not confirmed'}",
                       f"    check-in post {'ho gayi ✔' if ok else 'confirm nahi hui'}"))
            return ok
        except Exception as e:
            self.log(f"    check-in error: {e}")
            return False

    def _pick_media(self, folder, done_key, kind):
        """Folder se ek file jo is ID par pehle use nahi hui (har ID ki alag). kind: photo / video / any."""
        if not folder or not os.path.isdir(folder):
            return ""
        used = self._done_set(done_key)
        files = []
        for k in (("photo", "video") if kind == "any" else (kind,)):
            try:
                files += list_media_in_folder(folder, k)
            except Exception:
                pass
        fresh = [p for p in files if os.path.basename(p) not in used]
        # doosri IDs ne jo abhi isi run mein li, woh bhi kam se kam chuno
        with _MEDIA_LOCK:
            pool = [p for p in fresh if p not in _MEDIA_TAKEN] or fresh
            if not pool:
                return ""
            p = random.choice(pool)
            _MEDIA_TAKEN.add(p)
        return p

    def post_story_file(self, path):
        """Reel ke baad wahi video page ki story par (jis page ki taraf se chal rahe hain)."""
        self.log(T(f"  • Story (same video): {os.path.basename(path)}", f"  • Story (wahi video): {os.path.basename(path)}"))
        try:
            self._goto("https://www.facebook.com/stories/create"); time.sleep(random.uniform(4, 6))
            fi = self.page.query_selector("input[type='file']")
            if not fi:
                self._click_button(["Create a photo story", "Create a Photo Story", "Create photo story"]); time.sleep(2)
                fi = self.page.query_selector("input[type='file']")
            if not fi:
                self.log(T("    story upload box not found", "    story upload box nahi mila")); return False
            fi.set_input_files(path)
            time.sleep(random.uniform(10, 16))
            ok = self._click_button(["Share to story", "Share to Story", "Share"])
            time.sleep(random.uniform(6, 9))
            self.log(T("    story shared ✔", "    story lag gayi ✔") if ok else T("    story: Share button not found", "    story: Share button nahi mila"))
            return ok
        except Exception as e:
            self.log(f"    story error: {e}")
            return False

    def act_create_story(self, folder, count=1):
        """Story lagao: folder se photo ya video (har ID ki alag)."""
        done = 0
        for _ in range(max(1, int(count or 1))):
            media = self._pick_media(folder, "story_media", "any")
            if not media:
                self.log(T("  • Story: no unused photo/video in folder — skipped.", "  • Story: folder mein nayi photo/video nahi — skip."))
                break
            self.log(T(f"  • Creating story: {os.path.basename(media)}", f"  • Story laga rahe hain: {os.path.basename(media)}"))
            try:
                self._goto("https://www.facebook.com/stories/create", wait_until="domcontentloaded")
                time.sleep(random.uniform(4, 6))
                fi = None
                for el in self.page.query_selector_all("input[type='file']"):
                    fi = el; break
                if not fi:
                    self._click_button(["Create a photo story", "Create a Photo Story", "Create photo story"])
                    time.sleep(2)
                    fi = self.page.query_selector("input[type='file']")
                if not fi:
                    self.log(T("    story upload box not found", "    story upload box nahi mila")); break
                fi.set_input_files(media)
                time.sleep(random.uniform(8, 14) if media.lower().endswith((".mp4", ".mov", ".m4v", ".webm")) else random.uniform(5, 8))
                ok = self._click_button(["Share to story", "Share to Story", "Share"])
                time.sleep(random.uniform(5, 8))
                if ok:
                    done += 1
                    self._mark_done("story_media", os.path.basename(media))
                    self.log(T("    story shared ✔", "    story lag gayi ✔"))
            except Exception as e:
                self.log(f"    story error: {e}")
        return done

    def run_active(self, s, stop_check=None):
        """Warm-up / Active. Har ID (har browser) ka apna RANDOM plan:
        kaamon ki tarteeb, ginti aur waqfe sab alag — taake insaan jaisa lage."""
        acc = self.current_acc
        rnd = random.Random(f"{acc.get('id')}-{time.time()}")
        loops = max(1, int(s.get("loops", 1)))

        def cnt(c):
            c = max(1, int(c or 1))
            return rnd.randint(max(1, int(round(c * 0.6))), c)

        for lp in range(1, loops + 1):
            if stop_check and stop_check():
                break
            tasks = []
            if s.get("check_notification", {}).get("on"):
                tasks.append(("notifications", lambda: self.act_check_notification(cnt(s["check_notification"].get("count", 1)))))
            if s.get("scroll_feed", {}).get("on"):
                tasks.append(("feed", lambda: self.act_scroll_feed(self._rng(s["scroll_feed"]))))
            if s.get("check_stories", {}).get("on"):
                tasks.append(("stories", lambda: self.act_check_stories(self._rng(s["check_stories"]))))
            if s.get("scroll_videos", {}).get("on"):
                tasks.append(("videos", lambda: self.act_scroll_videos(self._rng(s["scroll_videos"]))))
            if s.get("scroll_reels", {}).get("on"):
                tasks.append(("reels", lambda: self.act_scroll_reels(self._rng(s["scroll_reels"]))))
            if s.get("confirm_friends", {}).get("on"):
                tasks.append(("friends", lambda: self.act_confirm_friends(cnt(s["confirm_friends"].get("count", 1)))))
            if s.get("reaction", {}).get("on"):
                tasks.append(("likes", lambda: self.act_reactions(cnt(s["reaction"].get("count", 1)))))
            if s.get("check_message", {}).get("on"):
                cm = s["check_message"]
                tasks.append(("messages", lambda: self.act_messages_reply(cnt(cm.get("count", 1)), cm.get("reply_on", False),
                                                                           cm.get("reply_text", ""))))
            if s.get("comments", {}).get("on"):
                tasks.append(("comments", lambda: self.act_comments(cnt(s["comments"].get("count", 1)),
                                                                     s["comments"].get("text", ""))))
            if s.get("detect_info", {}).get("on", True) and lp == 1:
                tasks.append(("profile info", self.detect_profile_info))
            if s.get("primary_loc", {}).get("on") and lp == 1:
                tasks.append(("primary location", self.check_primary_location))
            if s.get("pro_mode", {}).get("on"):          # har dafa check — ON ho to kuch nahi chhedta
                tasks.append(("professional mode", self.act_professional_mode))
            if s.get("checkin", {}).get("on"):
                ck = s["checkin"]
                tasks.append(("check-in post", lambda: self.act_checkin_post(ck.get("caption", ""),
                                                                            ck.get("folder", "") or s.get("photo_post", {}).get("folder", ""),
                                                                            bool(ck.get("photo")))))
            if s.get("photo_post", {}).get("on"):
                pp = s["photo_post"]
                tasks.append(("photo post", lambda: self.act_checkin_post(pp.get("caption", ""), pp.get("folder", ""),
                                                                         True, do_checkin=False)))
            if s.get("story", {}).get("on"):
                sy = s["story"]
                tasks.append(("story", lambda: self.act_create_story(sy.get("folder", ""), cnt(sy.get("count", 1)))))
            if s.get("add_friends", {}).get("on"):
                tasks.append(("add friends", lambda: self.act_add_friends_suggest(cnt(s["add_friends"].get("count", 3)))))
            if s.get("add_friends_uid", {}).get("on"):
                fu = s["add_friends_uid"]
                tasks.append(("add friends (UID list)", lambda: self.act_add_friends_uid(cnt(fu.get("count", 3)), fu.get("src", ""))))
            if s.get("follow_pages", {}).get("on"):
                fp = s["follow_pages"]
                tasks.append(("follow pages", lambda: self.act_follow_pages(cnt(fp.get("count", 3)), fp.get("src", ""))))
            if s.get("group_join", {}).get("on"):
                if (s["group_join"].get("file") or "").strip():
                    tasks.append(("join groups (list)", lambda: self.join_groups_list(s["group_join"]["file"],
                                                                                     cnt(s["group_join"].get("count", 5)))))
                else:
                    tasks.append(("join groups", lambda: self.join_trending_groups(cnt(s["group_join"].get("count", 5)))))
            gp = s.get("group_post", {})
            gp_text = gp.get("text", "") if gp.get("on") else ""
            gp_folder = (gp.get("photo_folder", "") or "").strip() if gp.get("on") else ""
            ga = s.get("group_active", {})
            if ga.get("on") or gp_text or gp_folder:
                tasks.append(("groups", lambda: self.groups_active(ga.get("min", 3) if ga.get("on") else 0,
                                                                   ga.get("like", True), ga.get("comment", True), gp_text, gp_folder)))
            rnd.shuffle(tasks)
            # page status / copyright / monetization — loop ke aakhir mein (har loop nahi, sirf pehle)
            if lp == 1 and s.get("page_status", {}).get("on"):
                tasks.append(("page status", lambda: self.check_page_status(
                    bool(s["page_status"].get("delete_copyright")))))
            # jo tick kiya woh har dafa hoga (koi kaam skip nahi) — sirf tarteeb random
            self.log(T(f"[{acc['name']}] Active loop {lp}/{loops} — plan: " + " → ".join(t[0] for t in tasks),
                       f"[{acc['name']}] Active loop {lp}/{loops} — plan: " + " → ".join(t[0] for t in tasks)))
            for name, fn in tasks:
                if stop_check and stop_check():
                    break
                try:
                    fn()
                except Exception as e:
                    self.log(f"[{acc['name']}] {name}: {e}")
                # insaani waqfa (har ID ka alag) — chhota, taake kaam jaldi ho
                time.sleep(rnd.uniform(3, 10))
        self.log(T(f"[{acc['name']}] Active session complete.", f"[{acc['name']}] Active session mukammal."))

    @staticmethod
    def _rng(d):
        lo = float(d.get("min", 1))
        hi = float(d.get("max", lo))
        if hi < lo:
            hi = lo
        return random.uniform(lo, hi)

    # ---------- Warm-up / active rakhna (post gap scroll) ----------
    # ---------- Bomb Prime jaise extra features (web) ----------
    def _norm_target(self, s):
        s = s.strip()
        if not s:
            return ""
        if s.startswith("http"):
            return s
        if s.isdigit():
            return f"https://www.facebook.com/{s}"
        return f"https://www.facebook.com/{s}"

    def join_group(self, group):
        acc = self.current_acc
        url = self._norm_target(group)
        self.log(f"[{acc['name']}] Join group: {url}")
        try:
            self._goto(url, wait_until="domcontentloaded")
            time.sleep(4)
            ok = self._click_button(["Join group", "Join Group", "Join", "Request to join"])
            time.sleep(2)
            return ok
        except Exception as e:
            self.log(f"  join error: {e}")
            return False

    def post_to_group(self, group, text, image_path=None):
        acc = self.current_acc
        url = self._norm_target(group)
        self.log(f"[{acc['name']}] Post to group: {url}")
        try:
            self._goto(url, wait_until="domcontentloaded")
            time.sleep(4)
            # composer kholo
            self._click_button(["Write something", "Discussion", "Anything on your mind", "Create post", "Write"])
            time.sleep(2)
            if image_path and os.path.exists(image_path):
                fi = self._find_file_input(media="image")
                if fi:
                    fi.set_input_files(image_path); time.sleep(5)
            self._fill_caption(spin(text))
            ok = self._click_button(["Post", "Publish", "Share"])
            time.sleep(3)
            return ok
        except Exception as e:
            self.log(f"  group post error: {e}")
            return False

    def comment_on_post(self, post, text):
        acc = self.current_acc
        url = self._norm_target(post)
        self.log(f"[{acc['name']}] Comment on: {url}")
        try:
            self._goto(url, wait_until="domcontentloaded")
            time.sleep(4)
            box = self.page.query_selector("div[aria-label*='Comment' i][contenteditable='true']") \
                or self.page.query_selector("div[contenteditable='true'][role='textbox']")
            if not box:
                self.log("  comment box not found")
                return False
            box.click(); time.sleep(1)
            box.type(spin(text), delay=20)
            self.page.keyboard.press("Enter")
            time.sleep(2)
            return True
        except Exception as e:
            self.log(f"  comment error: {e}")
            return False

    def react_on_post(self, post, reaction="Like"):
        acc = self.current_acc
        url = self._norm_target(post)
        self.log(f"[{acc['name']}] React on: {url}")
        try:
            self._goto(url, wait_until="domcontentloaded")
            time.sleep(4)
            return self._click_button([reaction, "Like"])
        except Exception as e:
            self.log(f"  react error: {e}")
            return False

    # ---------- AI: relevant comment + hate/nudity check ----------
    def ai_decide(self, post_text):
        """Return (skip, comment). skip=True agar hate/nudity/unsafe.
        AI key ho to post parh kar relevant comment; warna basic."""
        s = load_settings()
        key = (s.get("ai_key") or "").strip()
        text = (post_text or "").strip()[:1200]
        # Basic bina-AI fallback: keyword hate skip + generic comment
        bad = ["nude", "nudity", "sex", "porn", "xxx", "kill", "hate", "racist", "abuse",
               "fuck", "bitch", "nigger", "terrorist", "gaali"]
        if not key:
            if any(b in text.lower() for b in bad):
                return True, ""
            generic = ["Nice post!", "Great share 👍", "Love this!", "Amazing 🔥", "Well said!"]
            return False, random.choice(generic)
        # AI (OpenAI-compatible)
        try:
            import urllib.request, json as _json
            prompt = ("You are a friendly Facebook commenter. Read the post. "
                      "If it contains hate speech, nudity, sexual, violent or abusive content, "
                      "respond EXACTLY with SKIP. Otherwise write ONE short, positive, relevant "
                      "comment (max 12 words, you may add 1 emoji). Post:\n\n" + text)
            body = _json.dumps({
                "model": s.get("ai_model", "llama-3.1-8b-instant"),
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7, "max_tokens": 40,
            }).encode()
            _base = s.get("ai_base", "https://api.openai.com/v1").rstrip("/")
            if "anthropic.com" in _base or (s.get("ai_model", "").startswith("claude")):
                # Claude (Anthropic Messages API)
                body = _json.dumps({"model": s.get("ai_model", "claude-haiku-5-5"), "max_tokens": 60,
                                    "messages": [{"role": "user", "content": prompt}]}).encode()
                req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body,
                                             headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                                      "content-type": "application/json"})
                r = urllib.request.urlopen(req, timeout=30)
                out = _json.loads(r.read().decode())
                msg = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text").strip()
            else:
                req = urllib.request.Request(
                    _base + "/chat/completions",
                    data=body, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
                r = urllib.request.urlopen(req, timeout=30)
                out = _json.loads(r.read().decode())
                msg = out["choices"][0]["message"]["content"].strip()
            if msg.upper().startswith("SKIP") or "SKIP" == msg.upper():
                return True, ""
            return False, msg.strip().strip('"')
        except Exception as e:
            self.log(f"  AI error: {e} (using generic)")
            return (any(b in text.lower() for b in bad)), "Nice post! 👍"

    # ---------- Simple auto groups: join trending + active + optional post ----------
    def join_groups_list(self, path, count=5):
        """File ke group links (har line ek) — jo pehle join nahi kiye, un mein 'Join'."""
        acc = self.current_acc
        try:
            links = [x.strip() for x in open(path, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
        except Exception as e:
            self.log(f"[{acc['name']}] groups file: {e}"); return 0
        done = set((get_account(acc["id"]) or {}).get("groups_joined", []))
        todo = [u for u in links if u not in done]
        random.shuffle(todo)
        joined = 0
        self.log(f"[{acc['name']}] Joining groups from list ({len(todo)} new, up to {count})...")
        for u in todo:
            if joined >= count:
                break
            try:
                url = u if u.startswith("http") else f"https://www.facebook.com/groups/{u}"
                self._goto(url); time.sleep(random.uniform(5, 8))
                if self._click_button(["Join group", "Join Group", "Join"]):
                    joined += 1; self.log(f"    joined {joined}/{count}: {url}")
                    time.sleep(random.uniform(3, 6))
                    self._click_button(["Not now", "Close"])
                done.add(u)
            except Exception as e:
                self.log(f"    join error: {e}")
        update_account(acc["id"], groups_joined=sorted(done))
        return joined

    def join_trending_groups(self, count=5):
        acc = self.current_acc
        self.log(f"[{acc['name']}] Joining trending groups (up to {count})...")
        joined = 0
        try:
            for disc in ["https://www.facebook.com/groups/discover/",
                         "https://www.facebook.com/groups/"]:
                self._goto(disc, wait_until="domcontentloaded")
                time.sleep(5)
                for _ in range(count * 3):
                    if joined >= count:
                        break
                    btn = self.page.query_selector("div[aria-label='Join'][role='button']") \
                        or self.page.query_selector("div[aria-label='Join group'][role='button']")
                    if btn:
                        try:
                            btn.click(); joined += 1
                            self.log(f"    joined {joined}/{count}")
                            time.sleep(random.uniform(3, 6))
                        except Exception:
                            pass
                    self.page.mouse.wheel(0, random.randint(700, 1100))
                    time.sleep(random.uniform(2, 4))
                if joined >= count:
                    break
        except Exception as e:
            self.log(f"  join trending error: {e}")
        return joined

    def groups_active(self, minutes=3, do_like=True, do_comment=True, post_text="", photo_folder=""):
        """Groups feed me scroll + relevant like/comment (hate/nudity skip). Post optional."""
        acc = self.current_acc
        self.log(f"[{acc['name']}] Active in groups ~{minutes} min...")
        try:
            self._goto("https://www.facebook.com/groups/feed/", wait_until="domcontentloaded")
            time.sleep(5)
        except Exception:
            pass
        end = time.time() + minutes * 60
        done_c = 0
        while time.time() < end:
            # aik post ka text parho (visible article)
            post_text_read = ""
            try:
                art = self.page.query_selector("div[role='article']")
                if art:
                    post_text_read = (art.inner_text() or "")[:800]
            except Exception:
                pass
            skip, comment = self.ai_decide(post_text_read)
            if skip:
                self.log("    skipped (hate/nudity/unsafe)")
            else:
                if do_like:
                    b = self.page.query_selector("div[aria-label='Like'][role='button']")
                    if b:
                        try: b.click()
                        except Exception: pass
                if do_comment and comment and done_c < 20:
                    box = self.page.query_selector("div[aria-label*='Comment' i][contenteditable='true']")
                    if box:
                        try:
                            box.click(); time.sleep(0.6)
                            box.type(comment, delay=20)
                            self.page.keyboard.press("Enter")
                            done_c += 1
                            self.log(f"    commented: {comment[:30]}")
                        except Exception:
                            pass
            self.page.mouse.wheel(0, random.randint(800, 1300))
            time.sleep(random.uniform(3, 7))
        # optional: group me post
        photo = ""
        if photo_folder and os.path.isdir(photo_folder):
            try: photo = self._pick_media(photo_folder, "group_photos", "photo")
            except Exception: photo = ""
        if post_text or photo:
            try:
                self._goto("https://www.facebook.com/groups/feed/", wait_until="domcontentloaded")
                time.sleep(4)
                self._click_button(["Write something", "Discussion", "Create post", "Anything on your mind"])
                time.sleep(2)
                if post_text:
                    self._fill_caption(spin(post_text))
                if photo:
                    fi = self._find_file_input(media="image")
                    if not fi:
                        self._click_button(["Photo/video", "Photo/Video"]); time.sleep(2)
                        fi = self._find_file_input(media="image")
                    if fi:
                        fi.set_input_files(photo); time.sleep(6)
                        self.log(f"    + photo {os.path.basename(photo)}")
                self._click_button(["Post", "Publish", "Share"])
                self.log("    posted in group.")
            except Exception as e:
                self.log(f"  group post error: {e}")
        return True

    def warm_scroll(self, seconds):
        """Diye gaye waqt tak feed par neeche-upar scroll kar ke ID ko active dikhaye."""
        acc = self.current_acc
        self.log(T(f"[{acc['name']}] {seconds} sec: scrolling feed to stay active...", f"[{acc['name']}] {seconds} sec: feed scroll kar ke active rakh rahe hain..."))
        end = time.time() + seconds
        try:
            self._goto(FB_HOME, wait_until="domcontentloaded")
            time.sleep(2)
        except Exception:
            pass
        while time.time() < end:
            try:
                # zyada tar neeche, kabhi kabhi upar — insani lagta hai
                delta = random.randint(300, 900)
                if random.random() < 0.25:
                    delta = -random.randint(200, 600)
                self.page.mouse.wheel(0, delta)
            except Exception:
                pass
            # chhoti random thehrav
            time.sleep(min(random.uniform(3, 8), max(0, end - time.time())))
        self.log(T(f"[{acc['name']}] Scrolling done.", f"[{acc['name']}] Scroll khatam."))

    def _wait_after_upload(self, default=8):
        if self.upload_wait:
            lo, hi = self.upload_wait
            time.sleep(random.uniform(lo, hi))
        else:
            time.sleep(default)

    # ---------- Pages: auto-detect ----------
    def detect_pages(self):
        """Is ID ke saare Facebook pages khud dhoondo. Return [{name,url}]."""
        acc = self.current_acc
        self.log(T(f"[{acc['name']}] Detecting your Facebook pages...",
                   f"[{acc['name']}] Aapke Facebook pages dhoond rahe hain..."))
        if not self._fb_uid():
            self.log(T(f"[{acc['name']}] Not logged in — cannot detect pages.",
                       f"[{acc['name']}] Login nahi — pages nahi dhoond sakte."))
            return []
        import re as _re
        cands = {}            # url -> [naam ke umeedwar]
        bad_url = ("/pages/", "/recover", "/r.php", "/reg/", "/signup", "/login", "/groups", "/events", "/watch",
                   "/marketplace", "/gaming", "/settings", "/help", "/privacy", "/policies", "/notifications",
                   "/messages", "/friends", "/bookmarks", "/saved", "/reel", "/stories", "/ads", "/ad_center",
                   "adsmanager", "/business", "/latest", "/memories", "/hashtag", "/photo", "/search",
                   "/professional_dashboard", "/insights", "/boost", "/promote", "/create", "/inbox", "/l.php",
                   "/sharer", "/dialog", "/composer", "/videos", "/live", "/meta", "/policy")
        junk = ("see all", "create new page", "create", "invites", "your pages", "pages", "discover", "liked pages",
                "followed pages", "promote", "create ad", "boost", "boost post", "messages", "notifications",
                "insights", "manage", "switch", "switch now", "posts", "post", "more", "verified", "edit",
                "ad center", "meta business suite", "professional dashboard", "followers", "likes")

        def _clean(t):
            t = (t or "").split("\n")[0].strip()
            t = _re.sub(r"^(profile picture (for|of)\s+)", "", t, flags=_re.I)
            t = _re.sub(r"('s)?\s*profile picture$", "", t, flags=_re.I).strip()
            t = t.strip(" ·•✓✔")
            if not t or len(t) > 80 or t.lower() in junk or _re.fullmatch(r"[\d\s.,kKmM+]+", t):
                return ""
            if any(w in t.lower() for w in ("promote", "create ad", "boost", "ad center")):
                return ""
            return t

        for url in ["https://www.facebook.com/pages/?category=your_pages",
                    "https://www.facebook.com/bookmarks/pages/"]:
            try:
                self._goto(url, wait_until="domcontentloaded")
                time.sleep(5)
                for _ in range(3):
                    self.page.mouse.wheel(0, 900); time.sleep(1.5)
                links = self.page.evaluate("""() => {
                    const root = document.querySelector('[role="main"]') || document.body;
                    return Array.from(root.querySelectorAll('a[href]')).map(a => [
                        a.href, (a.innerText || '').trim(), (a.getAttribute('aria-label') || '').trim(),
                        (a.querySelector('svg image, img') && a.innerText.trim() === '') ? 1 : 0]);
                }""")
                for href, text, aria, is_pic in links:
                    if not href or "facebook.com" not in href:
                        continue
                    if "profile.php" in href:
                        m = _re.search(r"[?&]id=(\d+)", href)
                        if not m:
                            continue
                        h = "https://www.facebook.com/profile.php?id=" + m.group(1)
                    else:
                        h = href.split("?")[0].split("#")[0].rstrip("/")
                        path = h.split("facebook.com", 1)[-1].strip("/")
                        if not path or "/" in path:      # page ka link ek hi hissa hota hai (facebook.com/NaamPage)
                            continue
                        if any(b in "/" + path.lower() for b in bad_url):
                            continue
                    if any(b in href.lower() for b in ("ad_center", "adsmanager", "/promote", "boost")):
                        continue
                    for t in (text, aria):
                        c = _clean(t)
                        if c:
                            cands.setdefault(h, []).append((1 if t is text else 0, c))
            except Exception as e:
                self.log(f"  page detect error: {e}")
            if cands:
                break
        found = {}
        for h, lst in cands.items():
            # text wala naam behtar (aria 'Profile picture for X' se bhi X hi aata hai)
            lst.sort(key=lambda x: (-x[0], len(x[1])))
            found[h] = lst[0][1]
        pages = [{"name": n, "url": u} for u, n in found.items()]
        self.log(T(f"[{acc['name']}] Found {len(pages)} page(s).",
                   f"[{acc['name']}] {len(pages)} page mile."))
        return pages

    # ---------- Page identity (i_user cookie = jis page ki taraf se chal rahe hain) ----------
    def _acting_id(self):
        """Is waqt kis ki taraf se chal rahe hain (page ki ID) — '' = apni personal ID."""
        import re as _re
        try:
            for c in self.page.context.cookies(["https://www.facebook.com", "https://facebook.com"]):
                if c.get("name") == "i_user" and c.get("value"):
                    return c["value"]
        except Exception:
            pass
        # Facebook page ke andar: "USER_ID" = jis ki taraf se chal rahe hain, "ACCOUNT_ID" = asli ID
        try:
            html = self.page.content()
            me = self._fb_uid() or ""
            for pat in (r'"USER_ID":"(\d+)"', r'"actorID":"(\d+)"', r'"ACTOR_ID":"(\d+)"'):
                for m in _re.finditer(pat, html):
                    v = m.group(1)
                    if v and v != "0" and v != me:
                        return v
        except Exception:
            pass
        return ""

    def _target_ids(self, exclude=()):
        """Target page ki IDs. URL wali (profile.php?id=) pakki; page ke andar se sirf page-wale khaane —
        apni ID aur ABHI jis page ki taraf se chal rahe hain, us ki ID kabhi shamil nahi (ghalat match se bachao)."""
        import re as _re
        tgt = getattr(self, "target_page", None) or {}
        url = tgt.get("url") or ""
        ids = set()
        m = _re.search(r"[?&]id=(\d+)", url) or _re.search(r"facebook\.com/(\d{6,})", url)
        if m:
            ids.add(m.group(1))
        if tgt.get("_acting"):
            ids.add(tgt["_acting"])                 # pehle pakka ho chuka switch
        if url and not m:
            try:
                if (self.page.url or "").split("?")[0].rstrip("/") != url.split("?")[0].rstrip("/"):
                    self._goto(url, wait_until="domcontentloaded"); time.sleep(3)
                html = self.page.content()
                bad = {self._fb_uid() or ""} | set(x for x in exclude if x)
                for pat in (r'"pageID":"(\d+)"', r'fb://page/(\d+)', r'fb://profile/(\d+)', r'"delegate_page_id":"(\d+)"',
                            r'"associated_page_id":"?(\d+)'):
                    for mm in _re.finditer(pat, html):
                        v = mm.group(1)
                        if v and len(v) >= 8 and v not in bad:
                            ids.add(v)
            except Exception:
                pass
        return ids

    def _target_page_id(self):
        ids = self._target_ids()
        return sorted(ids)[0] if ids else ""

    def _switch_button_visible(self):
        try:
            for lab in ("Switch now", "Switch Now", "Switch profile"):
                for el in self.page.query_selector_all(f"[role='button']:has-text('{lab}'), button:has-text('{lab}')"):
                    if el.is_visible():
                        return True
        except Exception:
            pass
        return False

    @staticmethod
    def _norm_name(s):
        import re as _re, unicodedata as _ud
        s = _ud.normalize("NFKC", s or "").casefold()
        return _re.sub(r"[^0-9a-z\u00c0-\uffff]+", "", s)

    def _acting_info(self):
        """(id, name) jis profile/page ki taraf se is waqt chal rahe hain — CurrentUserInitialData se."""
        import re as _re, json as _json
        aid, aname = "", ""
        try:
            html = self.page.content()
            for m in _re.finditer(r'"USER_ID":"(\d+)"', html):
                chunk = html[m.end():m.end() + 400]
                n = _re.search(r'"NAME":"((?:[^"\\]|\\.)*)"', chunk)
                if n:
                    aid = m.group(1)
                    try:
                        aname = _json.loads('"' + n.group(1) + '"')
                    except Exception:
                        aname = n.group(1)
                    break
        except Exception:
            pass
        if not aid:
            aid = self._acting_id()
        else:
            try:
                for c in self.page.context.cookies(["https://www.facebook.com"]):
                    if c.get("name") == "i_user" and c.get("value") and c["value"] != aid:
                        aname = ""            # cookie aur page alag keh rahe — naam par bharosa nahi
                        aid = c["value"]
            except Exception:
                pass
        return aid, aname

    def _name_matches(self, a, b):
        a, b = self._norm_name(a), self._norm_name(b)
        if not a or not b:
            return False
        return a == b or (len(a) >= 5 and len(b) >= 5 and (a in b or b in a))

    def _is_acting_as_target(self, ids, name):
        aid, aname = self._acting_info()
        me = self._fb_uid() or ""
        if not aid or aid == me:
            return False, aid, aname
        if aname:
            return self._name_matches(aname, name), aid, aname
        return (aid in ids), aid, aname

    def _menu_text(self):
        try:
            return (self.page.evaluate("""() => {
                const ds=[...document.querySelectorAll('[role=dialog],[role=menu]')].filter(d=>d.offsetParent!==null);
                const d=ds[ds.length-1]; return d? d.innerText : '';
            }""") or "").replace("\n", " | ")[:260]
        except Exception:
            return ""

    def _click_name_in_menu(self, name):
        import re as _re
        rx = _re.compile(_re.escape(name.strip()), _re.I)
        scope = self.page
        try:
            dl = self.page.locator("[role='dialog']:visible, [role='menu']:visible")
            if dl.count():
                scope = dl.last
        except Exception:
            pass
        cands = []
        for role in ("radio", "menuitemradio", "button", "menuitem", "option", "link", "listitem"):
            try:
                loc = scope.get_by_role(role, name=rx)
                for i in range(min(loc.count(), 6)):
                    el = loc.nth(i)
                    if el.is_visible():
                        cands.append(el)
            except Exception:
                pass
        if not cands:
            try:
                loc = scope.get_by_text(rx)
                for i in range(min(loc.count(), 6)):
                    el = loc.nth(i)
                    if el.is_visible():
                        cands.append(el)
            except Exception:
                pass
        for el in cands[:2]:
            try:
                el.click(timeout=4000)
                return True
            except Exception:
                try:
                    el.click(force=True, timeout=3000)
                    return True
                except Exception:
                    pass
        return False

    def _open_profile_menu(self):
        self._goto(FB_HOME, wait_until="domcontentloaded"); time.sleep(5)
        for sel in ("[aria-label='Your profile'][role='button']", "[aria-label='Your profile']",
                    "[aria-label='Account controls and settings']", "[aria-label='Account Controls and Settings']"):
            try:
                loc = self.page.locator(sel)
                for i in range(min(loc.count(), 3)):
                    el = loc.nth(i)
                    if el.is_visible():
                        el.click(); time.sleep(3)
                        return True
            except Exception:
                pass
        return False

    def _switch_via_menu(self, name):
        """Upar wale profile menu se: avatar -> (See all profiles) -> naam par click."""
        try:
            if not self._open_profile_menu():
                self.log("    switch: profile menu button not found")
                return False
            self.log(f"    menu: {self._menu_text()}")
            if self._click_name_in_menu(name):
                time.sleep(8); return True
            if self._click_button(["See all profiles", "See all Profiles", "See all profiles and Pages"]):
                time.sleep(3)
                self.log(f"    all profiles: {self._menu_text()}")
                if self._click_name_in_menu(name):
                    time.sleep(8); return True
            if self._click_button(["See all Pages", "See all pages"]):
                time.sleep(6)
                self.log(f"    all pages: {self.page.url} | {self._body_snip(160)}")
                if self._click_name_in_menu(name):
                    time.sleep(8); return True
            self.log(f"    switch: '{name}' not found in the profile menu")
            try:
                self.page.keyboard.press("Escape")
            except Exception:
                pass
            return False
        except Exception as e:
            self.log(f"    switch menu error: {e}")
            return False

    def _body_snip(self, n=220):
        try:
            return (self.page.evaluate("() => document.body ? document.body.innerText : ''") or "").replace("\n", " | ")[:n]
        except Exception:
            return ""

    def _switch_from_pages_list(self, name):
        """facebook.com/pages (Your Pages) list mein page dhoond kar us ka 'Switch' dabao."""
        js = """(nm)=>{
          nm=nm.trim().toLowerCase();
          const bt=(document.body.innerText||'').toLowerCase();
          const di=bt.indexOf('deactivated');
          if(di>=0 && bt.indexOf(nm, di)>=0 && bt.indexOf(nm, di) - di < 1500) return 'deactivated';
          const els=[...document.querySelectorAll('span,a,div,h2,h3,strong')].filter(e=>e.childElementCount===0 && (e.textContent||'').trim().toLowerCase()===nm && e.offsetParent!==null);
          for(const e of els){ let p=e; for(let i=0;i<6&&p;i++){ p=p.parentElement; if(!p) break;
            const b=[...p.querySelectorAll('[role=button],button,a')].find(x=>/switch/i.test((x.innerText||'')+' '+(x.getAttribute('aria-label')||'')));
            if(b){ b.scrollIntoView(); b.click(); return 'clicked'; } } }
          return els.length ? 'name-found-no-switch' : 'name-not-found'; }"""
        for u in ("https://www.facebook.com/pages/?category=your_pages",
                  "https://www.facebook.com/bookmarks/pages"):
            try:
                self._goto(u, wait_until="domcontentloaded"); time.sleep(7)
                r = self.page.evaluate(js, name)
                self.log(f"    pages list ({u.split('/')[3]}): {r} | {self._body_snip(160)}")
                if r == "deactivated":
                    return "deactivated"
                if r == "clicked":
                    time.sleep(4)
                    self._click_button(["Switch", "Switch now", "Continue"])
                    time.sleep(7)
                    return True
            except Exception as e:
                self.log(f"    pages list error: {e}")
        return False

    def _ensure_acting_as_page(self):
        """PAKKA target page ki taraf se — page ka NAAM (CurrentUserInitialData) target se milna chahiye."""
        tgt = getattr(self, "target_page", None) or {}
        name = tgt.get("name") or ""
        url = tgt.get("url") or ""
        ids = self._target_ids()
        # 1) jo khula hai wahi check karo
        ok, aid, aname = self._is_acting_as_target(ids, name)
        if ok:
            tgt["_acting"] = aid
            self.log(T(f"Acting as page: {name} ✔ (now: {aname or '?'}, id {aid})",
                       f"Page ki taraf se: {name} ✔ (abhi: {aname or '?'}, id {aid})"))
            return True
        self.log(T(f"Now acting as: {aname or 'personal'} (id {aid or '-'}) — switching to {name}…",
                   f"Abhi: {aname or 'personal'} (id {aid or '-'}) — {name} par switch…"))
        if tgt.get("_deactivated"):
            self.log(T(f"⚠ Page '{name}' is DEACTIVATED on Facebook — skipped (reactivate it: Pages → Deactivated pages).",
                       f"⚠ Page '{name}' Facebook par DEACTIVATED hai — skip (Pages → Deactivated pages se activate karein)."))
            self.last_switch_reason = "deactivated"
            return False
        steps = []
        if url:
            steps.append("url")
        steps.append("pageslist")
        steps.append("menu")
        if url:
            steps.append("personal+url")
        for how in steps:
            if how == "pageslist":
                if self._switch_from_pages_list(name) == "deactivated":
                    tgt["_deactivated"] = True
                    page_stats_set(name, status="Deactivated", checked=time.strftime("%Y-%m-%d %H:%M"))
                    self.last_switch_reason = "deactivated"
                    self.log(T(f"⚠ Page '{name}' is DEACTIVATED on Facebook — NOT posted. Reactivate it: facebook.com/pages → 'Deactivated pages' → Activate.",
                               f"⚠ Page '{name}' Facebook par DEACTIVATED hai — post NAHI ki. facebook.com/pages → 'Deactivated pages' → Activate karein."))
                    return False
                if url:
                    self._goto(url, wait_until="domcontentloaded"); time.sleep(4)
                ok, aid, aname = self._is_acting_as_target(ids, name)
                if ok:
                    tgt["_acting"] = aid
                    self.log(T(f"Acting as page: {name} ✔ (switched via pages list; id {aid})",
                               f"Page ki taraf se: {name} ✔ (pages list se; id {aid})"))
                    return True
                continue
            if how == "personal+url":
                acc = getattr(self, "current_acc", None) or {}
                pname = acc.get("fb_name") or acc.get("name") or ""
                if pname and self._switch_via_menu(pname):
                    self.log(f"    back to personal ({pname}) — now opening the page")
                self._goto(url, wait_until="domcontentloaded"); time.sleep(5)
                self.log(f"    page as personal: {self._body_snip(200)}")
                if self._click_button(["Switch now", "Switch Now", f"Switch to {name}", "Switch profile", "Switch"]):
                    time.sleep(3)
                    self._click_button(["Switch", "Switch now", "Continue"])
                    time.sleep(7)
                    self._goto(url, wait_until="domcontentloaded"); time.sleep(4)
            elif how == "url":
                self._goto(url, wait_until="domcontentloaded"); time.sleep(4)
                bt = self._body_snip(3000).lower()
                if "reactivate page" in bt or "deactivated a facebook page" in bt:
                    tgt["_deactivated"] = True
                    page_stats_set(name, status="Deactivated", checked=time.strftime("%Y-%m-%d %H:%M"))
                    self.last_switch_reason = "deactivated"
                    self.log(T(f"⚠ Page '{name}' is DEACTIVATED on Facebook — NOT posted. Reactivate it: open the page → 'Reactivate Page'.",
                               f"⚠ Page '{name}' Facebook par DEACTIVATED hai — post NAHI ki. Page khol kar 'Reactivate Page' dabayein."))
                    return False
                if self._click_button(["Switch now", "Switch Now", "Switch profile", f"Switch to {name}", "Switch"]):
                    time.sleep(3)
                    self._click_button(["Switch", "Switch now", "Continue"])
                    time.sleep(6)
                    self._goto(url, wait_until="domcontentloaded"); time.sleep(4)
            else:
                self._switch_via_menu(name)
                if url:
                    self._goto(url, wait_until="domcontentloaded"); time.sleep(4)
            ok, aid, aname = self._is_acting_as_target(ids, name)
            if ok:
                tgt["_acting"] = aid
                self.log(T(f"Acting as page: {name} ✔ (switched via {how}; now: {aname or '?'}, id {aid})",
                           f"Page ki taraf se: {name} ✔ ({how} se switch; abhi: {aname or '?'}, id {aid})"))
                return True
        self.log(T(f"    switch FAILED: target={name} ids={','.join(sorted(ids)) or '?'} now={aname or 'personal'} (id {aid or '-'})",
                   f"    switch NAKAAM: target={name} ids={','.join(sorted(ids)) or '?'} abhi={aname or 'personal'} (id {aid or '-'})"))
        return False

    # ---------- Navigation ----------
    def _go_to_page(self, page_name=None):
        """Target page kholo aur us page par switch karo (taake post page ki taraf se ho)."""
        tgt = getattr(self, "target_page", None) or {}
        url = tgt.get("url") or ""
        name = tgt.get("name") or page_name or ""
        if not url and name:
            url = name if name.startswith("http") else ""
        if not url:
            self._goto(FB_HOME, wait_until="domcontentloaded")
            time.sleep(2)
            return
        self.log(T(f"Opening page: {name or url}", f"Page khol rahe hain: {name or url}"))
        self._goto(url, wait_until="domcontentloaded")
        time.sleep(4)
        # Page par switch (admin ke taur par)
        if self._click_button(["Switch now", "Switch Now", "Switch", "Switch profile"]):
            time.sleep(3)
            self._click_button(["Switch", "Switch now", "Continue"])
            time.sleep(4)
            self._goto(url, wait_until="domcontentloaded")
            time.sleep(4)

    # ---------- Public upload methods ----------
    def upload_reel(self, video_path, caption):
        return self._upload_video(video_path, caption, is_reel=True)

    def upload_video(self, video_path, caption):
        return self._upload_video(video_path, caption, is_reel=False)

    def upload_photo(self, image_path, caption):
        acc = self.current_acc
        self.log(T(f"[{acc['name']}] Photo upload started: {image_path}", f"[{acc['name']}] Photo upload shuru: {image_path}"))
        try:
            self._go_to_page(acc.get("page_name", ""))
            time.sleep(3)
            self._click_button(["Photo/video", "Photo/Video", "Create post", "What's on your mind"])
            time.sleep(2)
            file_input = self._find_file_input(media="image")
            if not file_input:
                self._click_button(["Photo/video", "Photo/Video", "Add photos/videos"])
                time.sleep(2)
                file_input = self._find_file_input(media="image")
            if not file_input:
                self.log(T(f"[{acc['name']}] Photo box not found. Choose the file in the browser, then Resume.", f"[{acc['name']}] Photo box nahi mila. Browser mein khud choose karein, phir Resume."))
                return False
            file_input.set_input_files(image_path)
            self.log(T(f"[{acc['name']}] Image selected, processing...", f"[{acc['name']}] Tasveer choose ho gayi, process ho rahi hai..."))
            self._wait_after_upload(5)
            self._fill_caption(caption)
            if not self._click_button(["Post", "Publish", "Share"]):
                self._click_through_publish()
            self.log(T(f"[{acc['name']}] Photo post command sent. Check the browser to confirm.", f"[{acc['name']}] Photo post command bhej di. Browser mein confirm dekhein."))
            return True
        except Exception as e:
            self.log(f"[{acc['name']}] Error: {e}")
            return False

    def _upload_video(self, video_path, caption, is_reel):
        acc = self.current_acc
        kind = "Reel" if is_reel else "Video"
        self._caption_done = False
        self.log(T(f"[{acc['name']}] {kind} upload started: {video_path}", f"[{acc['name']}] {kind} upload shuru: {video_path}"))
        try:
            if getattr(self, "target_page", None):
                # PAKKA page ki taraf se — switch na ho sake to post NAHI (warna ID ki wall par chali jati)
                self.last_switch_reason = ""
                if not self._ensure_acting_as_page():
                    if getattr(self, "last_switch_reason", "") == "deactivated":
                        self.last_error = T("Page is DEACTIVATED on Facebook — NOT posted (reactivate it in facebook.com/pages)",
                                            "Page Facebook par DEACTIVATED hai — post NAHI ki (facebook.com/pages se activate karein)")
                    else:
                        self.last_error = T("Could not switch to the page — NOT posted (would have gone to the wrong page/profile)",
                                            "Page par switch nahi ho saka — post NAHI ki (warna ghalat page/profile par jati)")
                    self.last_post_state = "noswitch"
                    self.log(f"[{acc['name']}] {self.last_error}")
                    return False
            if is_reel:
                self._goto("https://www.facebook.com/reels/create/", wait_until="domcontentloaded")
            else:
                self._go_to_page(acc.get("page_name", ""))
            time.sleep(4)
            file_input = self._find_file_input(media="video")
            if not file_input:
                self.log(T(f"[{acc['name']}] Upload box not found. Choose the file in the browser, then Resume.", f"[{acc['name']}] Upload box nahi mila. Browser mein khud choose karein, phir Resume."))
                return False
            file_input.set_input_files(video_path)
            self.log(T(f"[{acc['name']}] Video selected, processing...", f"[{acc['name']}] Video choose ho gayi, process ho rahi hai..."))
            self._wait_after_upload(8)
            filled = self._fill_caption(caption)
            if not self._click_through_publish(caption if not filled else ""):
                self.last_error = T("Publish button not found", "Publish button nahi mila")
                self.last_post_state = "failed"
                return False
            st = self._verify_posted(timeout=75)
            self.last_post_state = st
            if st == "ok":
                self.log(T(f"[{acc['name']}] {kind} PUBLISHED ✔", f"[{acc['name']}] {kind} PUBLISH ho gayi ✔"))
                return True
            self.last_error = {"scheduled": T("Facebook SCHEDULED it instead of publishing", "Facebook ne publish ki jagah SCHEDULE kar di"),
                               "failed": T("Facebook showed an error", "Facebook ne error diya"),
                               }.get(st, T("Not confirmed — publish message not seen", "Confirm nahi hui — publish ka message nahi aaya"))
            self.log(f"[{acc['name']}] {kind}: {self.last_error}")
            return False
        except Exception as e:
            self.log(f"[{acc['name']}] Error: {e}")
            return False

    # ---------- Helpers ----------
    def _find_file_input(self, media="video"):
        if media == "image":
            sels = ["input[type='file'][accept*='image']", "input[type='file']"]
        else:
            sels = ["input[type='file'][accept*='video']", "input[type='file']"]
        for sel in sels:
            el = self.page.query_selector(sel)
            if el:
                return el
        return None

    def _fill_caption(self, caption):
        """Caption SIRF EK DAFA: khaana saaf -> poora text ek saath (insert) -> check. Dobara kabhi nahi."""
        if not caption:
            return True
        if getattr(self, "_caption_done", False):
            return True
        if len(caption) > 600:                         # bohot lamba TikTok text — pehle hisse + hashtags
            import re as _re
            tags = " ".join(_re.findall(r"#\w+", caption)[:4])
            body = _re.sub(r"#\w+", "", caption).strip()
            caption = (body[:500].rsplit(" ", 1)[0] + "…" + (" " + tags if tags else "")).strip()
        selectors = [
            "div[aria-label*='description' i][contenteditable='true']",
            "div[aria-label*='caption' i][contenteditable='true']",
            "div[aria-label*='Describe your reel' i][contenteditable='true']",
            "div[contenteditable='true'][role='textbox']",
        ]
        for sel in selectors:
            for el in self.page.query_selector_all(sel):
                try:
                    if not el.is_visible():
                        continue
                    if "comment" in (el.get_attribute("aria-label") or "").lower():
                        continue
                    el.click()
                    time.sleep(0.4)
                    try:
                        self.page.keyboard.press("Control+A"); self.page.keyboard.press("Backspace")
                    except Exception:
                        pass
                    time.sleep(0.3)
                    self.page.keyboard.insert_text(caption)          # ek hi dafa, foran (type nahi)
                    time.sleep(1.2)
                    try:                                             # #/@ ka suggestion dabba band
                        self.page.keyboard.press("Escape")
                    except Exception:
                        pass
                    self._caption_done = True                       # likh diya — ab dobara nahi
                    self.log(T("Caption/hashtags written (once).", "Caption/hashtags likh diye (ek dafa)."))
                    return True
                except Exception:
                    continue
        return False

    def _click_exact(self, labels):
        """Sirf usi naam ka button (poora naam) — 'Schedule' wale kabhi nahi."""
        for label in labels:
            lab = label.replace("'", "\\'")
            for sel in (f"[role='button'][aria-label='{lab}']", f"button:text-is('{lab}')",
                        f"[role='button']:text-is('{lab}')", f"div[role='button'] span:text-is('{lab}')"):
                try:
                    els = self.page.query_selector_all(sel)
                except Exception:
                    continue
                for el in reversed(els):
                    try:
                        if not el.is_visible():
                            continue
                        if "schedul" in (el.inner_text() or "").lower():
                            continue
                        if (el.get_attribute("aria-disabled") or "") == "true":
                            continue
                        el.click(timeout=4000)
                        self.log(T(f"Clicked '{label}'.", f"'{label}' dabaya."))
                        time.sleep(2)
                        return True
                    except Exception:
                        continue
        return False

    def _ensure_publish_now(self):
        """Agar 'Scheduling options' mein schedule chuna ho to 'Publish now / Share now' chuno."""
        for lbl in ("Publish now", "Share now", "Post now", "Now"):
            try:
                for el in self.page.query_selector_all(f"[role='radio']:has-text('{lbl}'), label:has-text('{lbl}'), "
                                                       f"[role='menuitemradio']:has-text('{lbl}')"):
                    if el.is_visible() and (el.get_attribute("aria-checked") or "") != "true":
                        el.click(timeout=3000); time.sleep(1)
                        self.log(T(f"Selected '{lbl}' (not schedule).", f"'{lbl}' chuna (schedule nahi)."))
                        return
            except Exception:
                continue

    def _click_through_publish(self, caption=""):
        for _ in range(7):
            if caption and self._fill_caption(caption):
                caption = ""
            self._ensure_publish_now()
            if self._click_exact(["Publish", "Share", "Post", "Share now", "Publish now", "Post now"]):
                return True
            if not self._click_exact(["Next"]):
                break
            time.sleep(2.5)
        self._ensure_publish_now()
        return self._click_exact(["Publish", "Share", "Post", "Share now", "Publish now"])

    def _verify_posted(self, timeout=150):
        """Publish ke baad pakka karo: 'ok' / 'scheduled' / 'failed' / 'unconfirmed'."""
        ok_words = ("is now published", "has been published", "your reel is published", "reel published",
                    "is being processed", "we'll let you know when", "we'll notify you when", "your reel is live",
                    "your video is live", "post is live", "shared to your", "has been shared", "reel shared",
                    "your post is now published")
        sched_words = ("scheduled for", "your post is scheduled", "reel is scheduled", "will be published on",
                       "has been scheduled")
        err_words = ("something went wrong", "couldn't upload", "couldn't post", "upload failed",
                     "couldn't publish", "can't upload", "try again later", "video couldn't be")
        t0 = time.time()
        gone_since = 0
        while time.time() - t0 < timeout:
            try:
                txt = self._page_text().lower()
            except Exception:
                txt = ""
            if any(w in txt for w in sched_words):
                return "scheduled"
            if any(w in txt for w in err_words):
                return "failed"
            if any(w in txt for w in ok_words):
                return "ok"
            # Facebook aksar koi message nahi dikhata — post hone par "Create reel" wala dabba hi band ho jata hai
            # aur page reel / profile par chala jata hai. Ye bhi kamyabi hai.
            try:
                url = (self.page.url or "").lower()
                composer = ("create reel" in txt or "reel settings" in txt or "post settings" in txt
                            or "uploading" in txt or "describe your reel" in txt)
                pub_btn = False
                for el in self.page.query_selector_all("[role='button'][aria-label='Publish'], div[role='button']:text-is('Publish'), "
                                                       "[role='button'][aria-label='Post'], div[role='button']:text-is('Post')"):
                    if el.is_visible():
                        pub_btn = True; break
                if not composer and not pub_btn and time.time() - t0 > 6:
                    gone_since = gone_since or time.time()
                    if time.time() - gone_since > 5:
                        self.log(T(f"Composer closed after Publish → posted ({url[:60]})",
                                   f"Publish ke baad dabba band ho gaya → post ho gayi ({url[:60]})"))
                        return "ok"
                else:
                    gone_since = 0
            except Exception:
                pass
            time.sleep(2)
        return "unconfirmed"

    def _click_button(self, labels):
        """Asli BUTTON dabao (heading/paragraph mein wahi lafz hon to unhe nahi).
        Har selector ke sab matches mein se sab se andar wala (aakhri) nazar aane wala button."""
        for label in labels:
            lab = label.replace("'", "\\'")
            for sel in [
                f"[role='button'][aria-label='{lab}']",
                f"button:text-is('{lab}')",
                f"[role='button']:text-is('{lab}')",
                f"button:has-text('{lab}')",
                f"[role='button']:has-text('{lab}')",
                f"span:text-is('{lab}')",
            ]:
                try:
                    els = self.page.query_selector_all(sel)
                except Exception:
                    continue
                for el in reversed(els):
                    try:
                        if not el.is_visible():
                            continue
                        el.click(timeout=4000)
                        self.log(T(f"Clicked '{label}'.", f"'{label}' dabaya."))
                        time.sleep(2)
                        return True
                    except Exception:
                        continue
        return False


# ============================================================
# GUI (Tkinter)
# ============================================================
class DurationRange:
    UNITS = {"sec": 1, "min": 60, "hour": 3600}
    def __init__(self, parent, label, dmin, dmax, unit="sec", width=30, font=None, pady=3):
        row = ttk.Frame(parent); row.pack(fill="x", padx=8, pady=pady)
        if font:
            ttk.Label(row, text=label, width=width, font=font).pack(side="left")
        else:
            ttk.Label(row, text=label, width=width).pack(side="left")
        self.vmin = tk.StringVar(value=str(dmin)); self.vmax = tk.StringVar(value=str(dmax))
        kw = {"font": font} if font else {}
        tk.Spinbox(row, from_=0, to=100000, textvariable=self.vmin, width=6, **kw).pack(side="left")
        ttk.Label(row, text="to", **kw).pack(side="left", padx=5)
        tk.Spinbox(row, from_=0, to=100000, textvariable=self.vmax, width=6, **kw).pack(side="left")
        self.unit = tk.StringVar(value=unit)
        ttk.Combobox(row, textvariable=self.unit, values=["sec", "min", "hour"],
                     width=5, state="readonly", **kw).pack(side="left", padx=6)

    def seconds(self):
        f = self.UNITS.get(self.unit.get(), 1)
        def iv(s):
            try: return float(s)
            except Exception: return 0
        lo = int(iv(self.vmin.get()) * f); hi = int(iv(self.vmax.get()) * f)
        if hi < lo: hi = lo
        return (lo, hi)


class DurationSingle:
    UNITS = {"sec": 1, "min": 60, "hour": 3600}
    def __init__(self, parent, label, default, unit="min", width=30):
        row = ttk.Frame(parent); row.pack(fill="x", padx=8, pady=3)
        ttk.Label(row, text=label, width=width).pack(side="left")
        self.val = tk.StringVar(value=str(default))
        tk.Spinbox(row, from_=0, to=100000, textvariable=self.val, width=6).pack(side="left")
        self.unit = tk.StringVar(value=unit)
        ttk.Combobox(row, textvariable=self.unit, values=["sec", "min", "hour"],
                     width=5, state="readonly").pack(side="left", padx=5)

    def seconds(self):
        try: v = float(self.val.get())
        except Exception: v = 0
        return int(v * self.UNITS.get(self.unit.get(), 1))


class TimePicker:
    def __init__(self, parent, default_h=8, default_m=0, default_ap="PM"):
        self.frame = ttk.Frame(parent)
        self.h = tk.StringVar(value=str(default_h))
        self.m = tk.StringVar(value=f"{default_m:02d}")
        self.ap = tk.StringVar(value=default_ap)
        tk.Spinbox(self.frame, from_=1, to=12, textvariable=self.h, width=3).pack(side="left")
        ttk.Label(self.frame, text=":").pack(side="left")
        tk.Spinbox(self.frame, from_=0, to=59, textvariable=self.m, width=3, format="%02.0f").pack(side="left")
        ttk.Combobox(self.frame, textvariable=self.ap, values=["AM", "PM"], width=4, state="readonly").pack(side="left", padx=4)

    def pack(self, **k): self.frame.pack(**k)

    def hhmm24(self):
        try:
            h = int(self.h.get()); m = int(self.m.get()); ap = self.ap.get()
        except Exception:
            return "20:00"
        if ap == "PM" and h != 12: h += 12
        if ap == "AM" and h == 12: h = 0
        return f"{h:02d}:{m:02d}"


class AccountPanel:
    """Account table: checkbox select + Total + buttons (configurable)."""
    def __init__(self, parent, app, on_start=None, start_label="START",
                 show_startstop=True, show_delete=False, on_pick=None, show_pages=True, detail=False, persist_key=None):
        self.app = app
        self.persist_key = persist_key
        self.detail = detail
        self.filter_group = tk.StringVar(value="All")
        self.filter_text = tk.StringVar()
        self.show_pages = show_pages
        self.cur_acc_id = None
        self.on_start = on_start
        self.on_pick = on_pick
        self.checked = set()
        if persist_key:
            try:
                self.checked = set(load_settings().get("ticked_" + persist_key, []))
            except Exception:
                self.checked = set()
        self.status = {}

        wrap = ttk.LabelFrame(parent, text=T("ACCOUNTS", "ACCOUNTS"))
        wrap.pack(side="right", fill="both", expand=True, padx=6, pady=6)

        head = ttk.Frame(wrap); head.pack(fill="x", padx=6, pady=4)
        self.lbl_total = ttk.Label(head, text="Total 0  |  Selected 0")
        self.lbl_total.pack(side="left", padx=6)
        ttk.Button(head, text="Select all", command=self._select_all).pack(side="left", padx=2)
        ttk.Button(head, text="Unselect all", command=self._unselect_all).pack(side="left", padx=2)
        if show_pages:
            # Bob jaisa: ID par click karte hi us ke pages ki list (dropdown)
            self.pl_lbl = ttk.Label(head, text=T("Page List", "Page List"), font=("Segoe UI", 11, "bold"))
            self.pl_lbl.pack(side="left", padx=(16, 4))
            self.pl_var = tk.StringVar(value="")
            self.pl_cb = ttk.Combobox(head, textvariable=self.pl_var, width=26, state="readonly", font=("Segoe UI", 11))
            self.pl_cb.pack(side="left", padx=2)
            _no_wheel(self.pl_cb)
            self.pl_cb.bind("<<ComboboxSelected>>", self._pv_pick)
        if show_delete:
            ttk.Button(head, text="Delete selected", command=self.app._delete_checked).pack(side="left", padx=2)
        if detail:
            tk.Button(head, text="👤⟳", command=self.app._account_manager, bg="#18a058", fg="white",
                      activebackground="#1fbf6a", relief="flat", font=("Segoe UI", 13, "bold"), padx=8,
                      cursor="hand2").pack(side="left", padx=4)
        if detail:
            ttk.Label(head, text="  Group:").pack(side="left")
            self.group_cb = ttk.Combobox(head, textvariable=self.filter_group, width=12, state="readonly")
            self.group_cb.pack(side="left", padx=2)
            self.group_cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
            ttk.Label(head, text="  Search:").pack(side="left")
            se = ttk.Entry(head, textvariable=self.filter_text, width=16); se.pack(side="left", padx=2)
            se.bind("<KeyRelease>", lambda e: self.refresh())
            mb = ttk.Menubutton(head, text=T("Export ▾", "Export ▾"))
            em = tk.Menu(mb, tearoff=0)
            em.add_command(label=T("Export FULL (Excel/CSV) — ticked or all", "Export FULL (Excel/CSV)"),
                           command=lambda: self.app._export_accounts("full"))
            em.add_command(label="Export TXT  (email|pass|2fa|uid|name)", command=lambda: self.app._export_accounts("txt"))
            em.add_command(label="Export UID", command=lambda: self.app._export_accounts("uid"))
            mb["menu"] = em; mb.pack(side="right", padx=2)
        if on_start:
            ttk.Button(head, text=start_label, command=self._start).pack(side="right", padx=4)
            if show_startstop:
                ttk.Button(head, text="STOP", command=self.app._stop_all).pack(side="right", padx=2)

        k = ui_px(app) * 0.8
        if detail:
            cols = tuple(c for c, _, _ in ACCOUNT_FIELDS)
            widths = {c: w for c, _, w in ACCOUNT_FIELDS}
            heads = {c: h for c, h, _ in ACCOUNT_FIELDS}
        else:
            cols = ("no", "name", "email", "page", "mode", "status") if show_pages else ("no", "name", "email", "mode", "status")
            widths = {"no": 60, "name": 200, "email": 280, "page": 400, "mode": 170, "status": 120}
            heads = {"no": "No", "name": "Account", "email": "Email",
                     "page": "Pages (ticked)", "mode": "IP city", "status": "Status"}
        self._pw = ttk.PanedWindow(wrap, orient="vertical")
        self._pw.pack(fill="both", expand=True, padx=6, pady=4)
        tf = ttk.Frame(self._pw)
        self._pw.add(tf, weight=3)
        try:
            _st = ttk.Style()
            _st.configure("Acc.Treeview", rowheight=int(30 * max(1.0, k)), font=("Segoe UI", 11))
            _st.configure("Acc.Treeview.Heading", font=("Segoe UI", 11, "bold"), padding=(4, 6))
            _st.map("Acc.Treeview", background=[("selected", "#1f8a3a")], foreground=[("selected", "white")])
            _st.configure("AccBig.Treeview", rowheight=int(36 * max(1.0, k)), font=("Segoe UI", 13))
            _st.configure("AccBig.Treeview.Heading", font=("Segoe UI", 13, "bold"), padding=(4, 7))
            _st.map("AccBig.Treeview", background=[("selected", "#1f8a3a")], foreground=[("selected", "white")])
        except Exception:
            pass
        _big = (not show_pages and not detail)
        self.tree = ttk.Treeview(tf, columns=cols, show="tree headings", style=("AccBig.Treeview" if _big else "Acc.Treeview"),
                                 height=(7 if show_pages else 14), selectmode="extended")
        self.tree.column("#0", width=int(48 * k), minwidth=int(40 * k), anchor="center", stretch=False)
        self.tree.heading("#0", text="✔")
        for c in cols:
            ctr = c in ("no", "mode", "status", "acc_no", "pass", "twofa", "created", "ip", "last", "group", "profile")
            self.tree.heading(c, text=heads[c], anchor=("center" if ctr else "w"))
            self.tree.column(c, width=int(widths[c] * k), minwidth=int(40 * k), anchor=("center" if ctr else "w"),
                             stretch=(not detail or c in ("name", "email", "email2", "page", "primary_loc", "ip", "status")))
        xs = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew"); ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        tf.grid_rowconfigure(0, weight=1); tf.grid_columnconfigure(0, weight=1)
        if detail:
            self.tree.bind("<Button-3>", self._row_menu)
            self.tree.bind("<Double-1>", lambda e: (lambda r: r and self.on_pick and get_account(r) and
                                                    self.on_pick(get_account(r)))(self.tree.identify_row(e.y)))
        self.tree.bind("<Button-1>", self._on_click)
        # Bob jaisi table: column ke beech khari lakeerein + rows halki dhaari (har row alag nazar aaye)
        self._vlines = []
        if detail:
            self.tree.tag_configure("r0", background="#2b2f3b")
            self.tree.tag_configure("r1", background="#252935")
            self.tree.bind("<Configure>", lambda e: _debounce(self.tree, self._grid_lines), add="+")
            self.tree.bind("<ButtonRelease-1>", lambda e: self.tree.after(30, self._grid_lines), add="+")
            _xs_set = xs.set

            def _xs(*a):
                _xs_set(*a); self.tree.after_idle(self._grid_lines)
            self.tree.configure(xscrollcommand=_xs)
        # mouse daba kar kheencho = kai rows green (select); phir right-click → Select = sab par tick
        self._drag_anchor = None
        self.tree.bind("<ButtonPress-1>", lambda e: setattr(self, "_drag_anchor", self.tree.identify_row(e.y)), add="+")
        self.tree.bind("<B1-Motion>", self._drag_select)
        self.tree.bind("<Button-3>", self._rc_any, add="+") if not detail else None

        if show_pages:
            pb = ttk.LabelFrame(self._pw, text=T("PAGES OF CLICKED ID  (✔ = post on this page)  — drag the bar above to resize",
                                                 "CLICK KI GAYI ID KE PAGES  (✔ = is page par post)  — upar wali patti kheench kar bada karein"))
            self._pw.add(pb, weight=2)
            ph = ttk.Frame(pb); ph.pack(fill="x", padx=4, pady=2)
            self.lbl_pages = ttk.Label(ph, text=T("Click an ID row above to see its pages.",
                                                  "Upar kisi ID ki row par click karein, pages yahan aayenge."))
            self.lbl_pages.pack(side="left")
            ttk.Button(ph, text=T("Detect pages", "Pages dhoondo"), command=self._detect_cur).pack(side="right", padx=2)
            ttk.Button(ph, text=T("Untick all", "Sab untick"), command=lambda: self._tick_all_pages(False)).pack(side="right", padx=2)
            ttk.Button(ph, text=T("Tick all", "Sab tick"), command=lambda: self._tick_all_pages(True)).pack(side="right", padx=2)
            self.ptree = ttk.Treeview(pb, columns=("pname", "pvid", "ppro", "pacc", "purl"), show="tree headings", height=3, selectmode="none")
            self.ptree.column("#0", width=66, anchor="center", stretch=False)
            self.ptree.heading("#0", text="Post", anchor="center")
            self.ptree.heading("pname", text=T("Page name", "Page ka naam"), anchor="w")
            self.ptree.heading("purl", text="Link", anchor="w")
            self.ptree.heading("pvid", text=T("Videos", "Videos"), anchor="center")
            self.ptree.heading("pacc", text="ID", anchor="w")
            self.ptree.heading("ppro", text="PRO", anchor="center")
            # ✔ | Page name | Videos | ID | PRO | Link — sab mil kar poori chaurai bharein (Danish)
            # ✔ | Page name | Videos | PRO | ID | Link — kam aur barabar faasla, bachi jagah Link ko
            self.ptree.column("pname", width=240, minwidth=160, anchor="w", stretch=False)
            self.ptree.column("pvid", width=110, minwidth=90, anchor="center", stretch=False)
            self.ptree.column("ppro", width=80, minwidth=60, anchor="center", stretch=False)
            self.ptree.column("pacc", width=190, minwidth=120, anchor="w", stretch=False)
            self.ptree.column("purl", width=420, minwidth=200, anchor="w", stretch=True)
            pys = ttk.Scrollbar(pb, orient="vertical", command=self.ptree.yview)
            self.ptree.configure(yscrollcommand=pys.set)
            pys.pack(side="right", fill="y")
            self.ptree.pack(fill="both", expand=True, padx=4, pady=2)
            # table aur pages ke beech aadha aadha
            self.tree.after(600, lambda: self._pw.sashpos(0, int(self._pw.winfo_height() * 0.5))
                            if self._pw.winfo_height() > 50 else None)
            self.ptree.bind("<Button-1>", self._on_page_click)

        self.app._panels.append(self)
        self.refresh()

    def _edit_selected(self):
        ids = [i for i in self.checked] or ([self.cur_acc_id] if self.cur_acc_id else [])
        if not ids:
            messagebox.showwarning(T("Edit", "Edit"), T("Click or tick one ID, then press Edit.",
                                                       "Kisi ID par click ya tick karein, phir Edit dabayein."))
            return
        a = get_account(ids[0])
        if a and self.on_pick:
            self.on_pick(a)

    def _pv_name(self):
        v = (self.pl_var.get() or "").replace("✔", "").strip()
        a = get_account(self.cur_acc_id) if self.cur_acc_id else None
        if not a or v == a.get("name", ""):
            return None
        return v if any(p.get("name") == v for p in (a.get("pages") or [])) else None

    def _pv_pick(self, _e=None):
        """Page List se page chuna → baayein Configure Post mein us page ki video ginti."""
        try:
            cb = getattr(self.app, "_page_pick", None)
            if cb:
                cb(self, self._pv_name())
        except Exception:
            pass

    def _drag_select(self, e):
        a = self._drag_anchor
        b = self.tree.identify_row(e.y)
        if not a or not b:
            return
        ids = list(self.tree.get_children())
        try:
            i, j = sorted((ids.index(a), ids.index(b)))
        except ValueError:
            return
        self.tree.selection_set(ids[i:j + 1])

    def _sel_rows(self, row=None):
        sel = list(self.tree.selection())
        if row and row not in sel:
            return [row]
        return sel or ([row] if row else [])

    def _rc_any(self, e):
        """Posting / Active / Schedule ki table: right-click → Select / Unselect (green rows)."""
        row = self.tree.identify_row(e.y)
        if not row:
            return
        m = tk.Menu(self.tree, tearoff=0)
        m.add_command(label="✔  Select", command=lambda: (self.checked.update(self._sel_rows(row)), self.refresh()))
        m.add_command(label="☐  Unselect", command=lambda: ([self.checked.discard(x) for x in self._sel_rows(row)], self.refresh()))
        m.add_command(label="✔✔  " + T("Select all", "Sab select"), command=self._select_all)
        m.add_command(label="☐☐  " + T("Unselect all", "Sab unselect"), command=self._unselect_all)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _row_menu(self, e):
        row = self.tree.identify_row(e.y)
        if not row:
            return
        a = get_account(row)
        if not a:
            return
        app = self.app
        F = ("Segoe UI", 11)

        def mk(parent=None):
            return tk.Menu(parent or self.tree, tearoff=0, font=F, bg="#ffffff", fg="#111111",
                           activebackground="#2d7de0", activeforeground="white")
        m = mk()

        def targets():
            ch = self.checked_accounts()
            return ch if (ch and row in self.checked) else ([a] if not ch else ch)
        m.add_command(label="🌐  " + T("Open Facebook ID in browser", "Facebook ID browser mein kholo"), command=lambda: app._open_browser_for(a))
        m.add_command(label="🧭  " + T("Open browser (no Facebook)", "Sirf browser kholo"), command=lambda: app._open_browser_blank(a))
        m.add_command(label="🧹  " + T("Clean browser (remove login)", "Browser saaf karo (login hatao)"),
                      command=lambda: app._clean_browser([a]))
        def _edit_targets():
            ids = set(self.checked) | set(self.tree.selection()) | {row}
            return [x for x in load_accounts() if x["id"] in ids]
        m.add_command(label="✔  Select", command=lambda: (self.checked.update(self._sel_rows(row)), self.refresh()))
        m.add_command(label="☐  Unselect", command=lambda: ([self.checked.discard(x) for x in self._sel_rows(row)], self.refresh()))
        m.add_command(label="✎  " + T("Edit", "Edit"), command=lambda: app._edit_popup(a, _edit_targets()))
        _ms_pos = m.index("end") + 1          # Multiple select yahan (5wen number) aayega
        _tl = wg_list()
        if _tl:
            vm = tk.Menu(m, tearoff=0)
            _st = getattr(app, "_wg_status", {}) or {}
            _cur = str(a.get("proxy", ""))[3:] if str(a.get("proxy", "")).lower().startswith("wg:") else ""
            for t_ in _tl:
                nm_ = t_["name"]
                city = str(_st.get(nm_, "") or "")
                lab = ("✔ " if nm_ == _cur else "    ") + nm_ + (f"   ({city[:40]})" if city and city != "-" else "")
                vm.add_command(label=lab, command=lambda nm_=nm_: app._wg_give(nm_, _edit_targets()))
            vm.add_separator()
            vm.add_command(label=T("No VPN (remove)", "VPN hatao"), command=lambda: app._wg_give("", _edit_targets()))
            m.add_cascade(label="🛡  " + T("VPN tunnel (city)", "VPN tunnel (city)"), menu=vm)
        m.add_separator()

        def sel_to():
            ids = [i for i in self.tree.get_children()]
            if row in ids:
                for i in ids[:ids.index(row) + 1]:
                    self.checked.add(i)
            self.refresh()
        m.add_command(label="»  " + T("Select to here", "Yahan tak select"), command=sel_to)
        groups = (("All", lambda x: True), ("Live", lambda x: "live" in x),
                  ("Suspended / Checkpoint", lambda x: any(k in x for k in ("suspend", "checkpoint", "disabled", "locked", "confirm", "verify"))),
                  ("Not login", lambda x: "not login" in x or not x),
                  ("Error", lambda x: "error" in x or "fail" in x))

        def bulk(fn, add):
            for acc in load_accounts():
                st = str(self.status.get(acc["id"]) or acc.get("status") or "").lower()
                if fn(st):
                    (self.checked.add if add else self.checked.discard)(acc["id"])
            self.refresh()
        ms, mu = mk(m), mk(m)
        for lab, fn in groups:
            ms.add_command(label=lab, command=lambda f=fn: bulk(f, True))
            mu.add_command(label=lab, command=lambda f=fn: bulk(f, False))
        m.insert_cascade(_ms_pos, label="✔✔  " + T("Multiple select", "Multiple select"), menu=ms)
        m.insert_cascade(_ms_pos + 1, label="☐☐  " + T("Multiple unselect", "Multiple unselect"), menu=mu)
        m.add_separator()
        mi = mk(m)
        mi.add_command(label=T("Export → Text file (.txt)", "Export → Text file (.txt)"), command=lambda: app._acc_export(targets(), "txt"))
        mi.add_command(label=T("Export → Excel file", "Export → Excel file"), command=lambda: app._acc_export(targets(), "full"))
        mi.add_command(label=T("Export → UID only", "Export → sirf UID"), command=lambda: app._acc_export(targets(), "uid"))
        mi.add_separator()
        mi.add_command(label=T("Set group…", "Group lagao…"), command=app._set_group_ticked)
        m.add_cascade(label="👤  " + T("Account info", "Account info"), menu=mi)
        mc = mk(m)
        for lab, fn in (("UID", lambda x: x.get("uid", "")), ("Email", lambda x: x.get("email", "")),
                        ("Password", lambda x: x.get("password", "")), ("2FA", lambda x: x.get("twofa", "")),
                        ("UID|Password|2FA", lambda x: "|".join([x.get("uid", ""), x.get("password", ""), x.get("twofa", "")])),
                        ("Full info", lambda x: "|".join([x.get("uid", ""), x.get("email", ""), x.get("password", ""),
                                                          x.get("twofa", ""), x.get("name", ""), x.get("proxy", "")])),
                        ("Profile picture link", lambda x: f"https://graph.facebook.com/{x.get('uid', '')}/picture?type=large"
                         if x.get("uid") else "")):
            mc.add_command(label=lab, command=lambda f=fn: app._copy_text("\n".join(f(x) for x in targets())))
        m.add_cascade(label="📋  " + T("Copy info", "Copy info"), menu=mc)
        m.add_separator()
        mr = mk(m)

        def citem(menu, label, cmd, color):
            menu.add_command(label=label, command=cmd, foreground=color, activebackground=color, activeforeground="white")
        citem(mr, "🟢  " + T("Check live", "Check live"), lambda: app._acc_action(targets(), "check_live"), "#128a3e")
        citem(mr, "🔵  " + T("Login", "Login"), lambda: app._start_login_job(targets()), "#1667d9")
        citem(mr, "🔐  " + T("Enable 2FA", "2FA ON"), lambda: app._acc_action(targets(), "enable_2fa"), "#7b3fd0")
        citem(mr, "📰  " + T("View posts", "Posts dekho"), lambda: app._acc_action(targets(), "view_posts"), "#0e8fa3")
        citem(mr, "❤  " + T("Active (start)", "Active (shuru)"), lambda: app._start_active_batch(targets()), "#d0336b")
        mp = mk(mr)
        citem(mp, "✅  " + T("Turn ON", "ON karo"), lambda: app._acc_action(targets(), "pro_on"), "#128a3e")
        citem(mp, "⛔  " + T("Turn OFF", "OFF karo"), lambda: app._acc_action(targets(), "pro_off"), "#c0392b")
        mr.add_cascade(label="💼  " + T("Professional dashboard", "Professional dashboard"), menu=mp, foreground="#b8860b")
        mpg = mk(mr)
        citem(mpg, "➕  " + T("Create pages…", "Pages banao…"), lambda: app._create_pages_window(targets()), "#1667d9")
        mr.add_cascade(label="🚩  " + T("Pages", "Pages"), menu=mpg, foreground="#e67e22")
        citem(mr, "📍  " + T("Check primary location", "Primary location check"), lambda: app._acc_action(targets(), "primary_loc"), "#16a085")
        m.add_cascade(label="▶  " + T("Action run", "Action run"), menu=mr)
        m.add_separator()
        m.add_command(label="✖  " + T("Close browser", "Browser band karo"), command=lambda: app._close_browsers_for(targets()))
        def _del_ids():
            ids = set(self.checked) | set(self.tree.selection()) | {row}
            return [x for x in ids if not str(x).startswith("empty:")] or list(ids)
        m.add_command(label="🗑  " + T("Delete ID (keep PRO)", "ID delete (PRO rahe)"),
                      command=lambda: app._delete_checked(ids=_del_ids()))
        m.add_command(label="🗑  " + T("Delete ID + PRO profile too", "ID delete + PRO profile bhi"),
                      command=lambda: app._delete_checked(delete_profile=True, ids=_del_ids()))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        if self.detail:
            accs = load_accounts()
            groups = sorted({a.get("group", "") for a in accs if a.get("group")})
            try:
                self.group_cb.config(values=["All"] + groups)
            except Exception:
                pass
            fg, ft = self.filter_group.get(), self.filter_text.get().strip().lower()
            for i, a in enumerate(accs, 1):
                if fg not in ("All", "") and a.get("group", "") != fg:
                    continue
                if ft and ft not in " ".join(str(v) for v in (a.get("name"), a.get("email"), a.get("uid"),
                                                              a.get("profile"), a.get("status"))).lower():
                    continue
                img = self.app.img_check if a["id"] in self.checked else self.app.img_empty
                row = account_row(a, i)
                live = self.status.get(a["id"])
                if live:
                    row[[c for c, _, _ in ACCOUNT_FIELDS].index("status")] = live
                self.tree.insert("", "end", iid=a["id"], image=img, values=row, tags=("r0" if i % 2 else "r1",))
            self.tree.after_idle(self._grid_lines)
            self.lbl_total.config(text=f"Total {len(accs)}  |  Selected {len(self.checked)}"); self._persist()
            if self.show_pages:
                self._render_pages()
            return
        for i, a in enumerate(load_accounts(), 1):
            _ii = a.get("ip_info") or {}
            mode = _ii.get("city") or ("VPN " + a.get("proxy", "")[3:] if a.get("proxy", "").lower().startswith("wg:")
                                       else ("proxy" if a.get("proxy") else "-"))   # sirf shehar (jaise New York)
            img = self.app.img_check if a["id"] in self.checked else self.app.img_empty
            self.tree.insert("", "end", iid=a["id"], image=img,
                             values=((i, a["name"], a["email"], self._pages_summary(a)) if self.show_pages
                                     else (i, a["name"], a["email"])) +
                                    (mode, self.status.get(a["id"], "") or a.get("status", "")))
        accs = load_accounts()
        self.lbl_total.config(text=f"Total {len(accs)}  |  Selected {len(self.checked)}"); self._persist()
        if self.show_pages:
            self._render_pages()

    @staticmethod
    def _pages_summary(a):
        pg = a.get("pages") or []
        if pg:
            on = [p["name"] for p in pg if p.get("enabled")]
            return f"{len(on)}/{len(pg)} ✔" + ((": " + ", ".join(on)) if on else "")
        return a.get("page_name", "") or T("(auto)", "(auto)")

    def _render_pages(self):
        self.ptree.delete(*self.ptree.get_children())
        a = get_account(self.cur_acc_id) if self.cur_acc_id else None
        if not a:
            return
        pg = a.get("pages") or []
        try:
            vals = [a.get("name", "")] + [("✔ " if p.get("enabled") else "    ") + p.get("name", "") for p in pg]
            self.pl_cb.config(values=vals)
            self.pl_var.set(vals[0])
            self.pl_lbl.config(text=f"{len(pg)} Page List")
            self._pv_pick()
        except Exception:
            pass
        if not pg:
            self.lbl_pages.config(text=T(f"{a['name']}: no pages yet — press 'Detect pages' (or LOGIN with detect on).",
                                         f"{a['name']}: abhi pages nahi — 'Pages dhoondo' dabayein (ya LOGIN detect ke sath)."))
            return
        on = sum(1 for p in pg if p.get("enabled"))
        self.lbl_pages.config(text=T(f"{a['name']}: {len(pg)} pages, {on} ticked",
                                     f"{a['name']}: {len(pg)} pages, {on} tick"))
        for i, p in enumerate(pg):
            img = self.app.img_check if p.get("enabled") else self.app.img_empty
            nm = p.get("name", "") + (f"   [{p['status']}]" if p.get("status") else "")
            self.ptree.insert("", "end", iid=str(i), image=img,
                              values=("  " + nm, self._vid_count(p.get("name", ""), self.ptree, str(i)),
                                      prof_disp(a.get("profile")), "" if a.get("_noname") else a.get("name", ""),
                                      "  " + p.get("url", "")))

    _VID_CACHE = {}

    @staticmethod
    def _vid_count_now(page):
        try:
            fs = page_files(page, "reel")
            if not fs:
                return "0"
            return f"{count_unposted(page, fs)} / {len(fs)}"
        except Exception:
            return "-"

    @classmethod
    def _vid_count(cls, page, tree=None, iid=None):
        """Videos ki ginti peeche (thread) mein — ID par click se app na atke. 2 minute yaad rakhte hain."""
        hit = cls._VID_CACHE.get(page)
        if hit and time.time() - hit[0] < 120:
            return hit[1]
        if tree is None:
            v = cls._vid_count_now(page); cls._VID_CACHE[page] = (time.time(), v); return v

        def work():
            v = cls._vid_count_now(page)
            cls._VID_CACHE[page] = (time.time(), v)
            try:
                tree.after(0, lambda: tree.exists(iid) and tree.set(iid, "pvid", v))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()
        return hit[1] if hit else "…"

    def _grid_lines(self):
        """Treeview mein column ke beech patli lakeerein (Bob Prime jaisi)."""
        try:
            pool = list(self._vlines); self._vlines = []
            cols = ["#0"] + list(self.tree["displaycolumns"] if self.tree["displaycolumns"] != ("#all",) else self.tree["columns"])
            widths = [int(self.tree.column(c, "width")) for c in cols]
            total = sum(widths)
            off = int((self.tree.xview()[0] or 0) * total)
            h = self.tree.winfo_height()
            x = 0
            for w in widths[:-1]:
                x += w
                xx = x - off
                if 0 < xx < self.tree.winfo_width():
                    if pool:
                        ln = pool.pop(0)             # purani lakeer dobara istemal (nayi banane se screen nahi jhapakti)
                    else:
                        ln = tk.Frame(self.tree, bg="#4a5163", width=1, height=h)
                        ln.bind("<Button-1>", lambda e: "break")
                    ln.place(x=xx - 1, y=0, width=1, relheight=1.0)
                    self._vlines.append(ln)
            for ln in pool:
                ln.destroy()
        except Exception:
            pass

    def _persist(self):
        """Tick kiye IDs yaad rakho (app band/khulne ke baad bhi) — jab tak khud na hatayein."""
        if not self.persist_key:
            return
        try:
            cur = sorted(self.checked)
            if getattr(self, "_last_saved", None) != cur:
                self._last_saved = cur
                save_settings({"ticked_" + self.persist_key: cur})
        except Exception:
            pass

    def show_pages_of(self, acc_id):
        if self.show_pages:
            self.cur_acc_id = acc_id
            self._render_pages()

    def _on_page_click(self, e):
        row = self.ptree.identify_row(e.y)
        a = get_account(self.cur_acc_id) if self.cur_acc_id else None
        if not row or not a:
            return
        pg = a.get("pages") or []
        i = int(row)
        if i >= len(pg):
            return
        p = pg[i]
        set_page_enabled(a["id"], p.get("url") or p.get("name"), not p.get("enabled"))
        self.app._refresh_all_panels()

    def _tick_all_pages(self, val):
        a = get_account(self.cur_acc_id) if self.cur_acc_id else None
        if not a or not a.get("pages"):
            return
        for p in a["pages"]:
            p["enabled"] = val
        update_account(a["id"], pages=a["pages"])
        self.app._refresh_all_panels()

    def _detect_cur(self):
        a = get_account(self.cur_acc_id) if self.cur_acc_id else None
        if not a:
            messagebox.showwarning(T("Wait", "Ruko"), T("Click an ID row first.", "Pehle kisi ID ki row par click karein."))
            return
        self.app._start_login_job([a], threads=1, detect=True)

    def _on_click(self, e):
        row = self.tree.identify_row(e.y); col = self.tree.identify_column(e.x)
        if not row:
            return
        self.show_pages_of(row)
        if col == "#0":
            self.checked.discard(row) if row in self.checked else self.checked.add(row)
            self.tree.item(row, image=(self.app.img_check if row in self.checked else self.app.img_empty))
            accs = load_accounts()
            self.lbl_total.config(text=f"Total {len(accs)}  |  Selected {len(self.checked)}"); self._persist()
        elif self.on_pick:
            for a in load_accounts():
                if a["id"] == row:
                    self.on_pick(a); break

    def _select_all(self):
        self.checked = {a["id"] for a in load_accounts()}; self.refresh()

    def _unselect_all(self):
        self.checked.clear(); self.refresh()

    def set_status(self, acc_id, text):
        self.status[acc_id] = text
        if text and text not in ("Login...", "LD"):
            try:
                update_account(acc_id, status=text, last_update=_now_str()[:16])
            except Exception:
                pass
        try:
            self.app.api_status_map[acc_id] = text
        except Exception:
            pass
        try:
            if self.tree.exists(acc_id):
                self.tree.set(acc_id, "status", text)
        except Exception:
            pass

    def checked_accounts(self):
        by_id = {a["id"]: a for a in load_accounts() if not a.get("empty")}
        return [by_id[i] for i in self.checked if i in by_id]

    def _start(self):
        chosen = self.checked_accounts()
        if not chosen:
            messagebox.showwarning(T("Wait", "Ruko"), T("Select IDs with ✔ in the table.", "Table mein ✔ se IDs chunein."))
            return
        self.on_start(chosen)


# ============================================================
# API PAGES — official Facebook Graph API se page posting
# (browser / login / captcha / 2FA ki zaroorat nahi)
# ============================================================
API_FILE = os.path.join(DATA_DIR, "api_pages.json")
GRAPH = "https://graph.facebook.com"
GRAPH_VIDEO = "https://graph-video.facebook.com"
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


APP_TESTER_LIMIT = 48        # Facebook ~50 tester per app (bina business verification) — 2 ki gunjaish


def api_load():
    d = _load(API_FILE, {})
    d.setdefault("tokens", [])
    d.setdefault("pages", {})
    d.setdefault("history", [])
    d.setdefault("graph_version", "v22.0")
    apps = d.setdefault("apps", [])
    if not apps and d.get("app_id"):
        apps.append({"id": d.get("app_id", ""), "secret": d.get("app_secret", "")})
    return d


def api_apps(d=None):
    d = d or api_load()
    return [a for a in d.get("apps", []) if a.get("id") and a.get("secret")]


def api_app_secret(app_id, d=None):
    for a in api_apps(d):
        if a["id"] == app_id:
            return a["secret"]
    d = d or api_load()
    return d.get("app_secret", "") if d.get("app_id") == app_id else ""


def api_app_users(app_id):
    """Is app mein kitni IDs (testers) lag chuki hain."""
    return [a["id"] for a in load_accounts() if a.get("api_app") == app_id]


def api_pick_app(acc, d=None):
    """ID ke liye app: pehle se jis app mein hai wahi; warna pehli app jis mein jagah ho (50 se kam)."""
    apps = api_apps(d)
    if not apps:
        return None
    cur = acc.get("api_app")
    for a in apps:
        if a["id"] == cur:
            return a
    for a in apps:
        if a.get("full"):
            continue
        if len(api_app_users(a["id"])) < APP_TESTER_LIMIT:
            return a
    return None


def api_save(d):
    _save(API_FILE, d)


_API_LOCK = threading.Lock()


def api_update_page(pid, **fields):
    with _API_LOCK:
        d = api_load()
        d["pages"].setdefault(pid, {}).update(fields)
        api_save(d)


def api_add_history(pid, name, kind, file, ok, info, prog=""):
    with _API_LOCK:
        d = api_load()
        d["history"].insert(0, {"time": time.strftime("%Y-%m-%d %H:%M"), "page_id": pid, "page": name,
                                "kind": kind, "file": file, "ok": bool(ok), "info": str(info)[:300], "prog": prog})
        d["history"] = d["history"][:300]
        api_save(d)


def _gv():
    return api_load().get("graph_version") or "v22.0"


def _http(url, data=None, headers=None, method=None, timeout=600):
    import urllib.request, urllib.error
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "ignore")
    try:
        j = json.loads(txt)
    except Exception:
        j = {"raw": txt}
    if isinstance(j, dict) and j.get("error"):
        err = j["error"]
        raise RuntimeError(f"{err.get('message')} (code {err.get('code')})")
    return j


def _form(fields):
    import urllib.parse
    return urllib.parse.urlencode(fields).encode()


def graph_get(path, token, **params):
    import urllib.parse
    params["access_token"] = token
    return _http(f"{GRAPH}/{_gv()}/{path}?{urllib.parse.urlencode(params)}")


def graph_post(path, token, base=None, **fields):
    fields["access_token"] = token
    return _http(f"{base or GRAPH}/{_gv()}/{path}", data=_form(fields), method="POST")


def _multipart(fields, file_field, file_path):
    import uuid, mimetypes
    b = "----fbu" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    mt = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
    fn = os.path.basename(file_path).replace('"', "")
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{fn}"\r\n'
                 f'Content-Type: {mt}\r\n\r\n'.encode())
    with open(file_path, "rb") as f:
        parts.append(f.read())
    parts.append(f"\r\n--{b}--\r\n".encode())
    return b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={b}"}


def api_fetch_pages(token):
    """Token se saare pages + page tokens. Return [{id,name,token}]"""
    out, url = [], None
    j = graph_get("me/accounts", token, fields="id,name,access_token", limit=100)
    while True:
        for p in j.get("data", []):
            if p.get("access_token"):
                out.append({"id": p["id"], "name": p.get("name", p["id"]), "token": p["access_token"]})
        url = (j.get("paging") or {}).get("next")
        if not url:
            break
        j = _http(url)
    return out


API_SCOPE = "business_management,pages_show_list,pages_read_engagement,pages_manage_posts,pages_manage_metadata,read_insights"
# Facebook apna (facebook.com) link Redirect URI mein nahi lene deta — apni (muft) website ka link.
# Token URL ke '#' hisse mein aata hai (server tak jata hi nahi) — bot browser ke address bar se padhta hai.
API_REDIRECT_DEFAULT = "https://kashif55505.github.io/dk-callback/"
API_REDIRECT = API_REDIRECT_DEFAULT


def api_redirect():
    try:
        return (api_load().get("redirect") or API_REDIRECT_DEFAULT).strip()
    except Exception:
        return API_REDIRECT_DEFAULT


def api_long_token(app_id, secret, short):
    """Chhota (1-2 ghante) user token -> lamba (~60 din)."""
    j = _http(f"{GRAPH}/{_gv()}/oauth/access_token?grant_type=fb_exchange_token&client_id={app_id}"
              f"&client_secret={secret}&fb_exchange_token={short}")
    return j.get("access_token") or short


def api_add_tester(app_id, secret, uid):
    """App ke Roles mein ID ko Tester banao. Pehle app token; Facebook mana kare (business app)
    to app ke ADMIN (developer ID, jaise Kashif Iqbal) ke apne token se."""
    errs = []
    try:
        return graph_post(f"{app_id}/roles", f"{app_id}|{secret}", user=uid, role="testers")
    except Exception as e:
        errs.append(str(e))
    d = api_load()
    toks = []
    for t_ in d.get("tokens", []):           # admin (developer) ka token pehle, phir baaqi
        tk_ = t_.get("token")
        if tk_ and tk_ not in toks:
            if t_.get("admin") or not t_.get("owner"):
                toks.insert(0, tk_)
            else:
                toks.append(tk_)
    for tk_ in toks[:12]:
        try:
            r = graph_post(f"{app_id}/roles", tk_, user=uid, role="testers")
            with _API_LOCK:                      # jis token se chala woh admin hai — yaad rakho
                d2 = api_load()
                for t2 in d2.get("tokens", []):
                    if t2.get("token") == tk_:
                        t2["admin"] = True
                api_save(d2)
            return r
        except Exception as e:
            em = str(e).lower()
            if "already" in em:
                return {"success": True}
            errs.append(str(e))
    raise RuntimeError(errs[-1] if errs else "tester add failed")


def api_merge_pages(pages, owner_acc_id="", token=""):
    with _API_LOCK:
        d = api_load()
        for p in pages:
            cur = d["pages"].setdefault(p["id"], {"enabled": False, "kind": "reel", "times": "",
                                                  "days": list(range(7)), "folders": [],
                                                  "rotation": "order", "caption_mode": "auto"})
            cur["name"], cur["token"] = p["name"], p["token"]
            if owner_acc_id:
                cur["owner"] = owner_acc_id
        if token and token not in [t.get("token") for t in d["tokens"]]:
            d["tokens"].append({"token": token, "added": time.strftime("%Y-%m-%d"), "owner": owner_acc_id})
        api_save(d)


def api_publish(page, file_path, caption, kind):
    """Ek file page par post. Return post/video id."""
    pid, tok = page["id"], page["token"]
    if kind == "text":
        return graph_post(f"{pid}/feed", tok, message=caption).get("id")
    if kind == "photo":
        body, hdr = _multipart({"message": caption, "access_token": tok}, "source", file_path)
        return _http(f"{GRAPH}/{_gv()}/{pid}/photos", data=body, headers=hdr, method="POST").get("post_id") or "ok"
    if kind == "video":
        title = os.path.splitext(os.path.basename(file_path))[0][:250]
        body, hdr = _multipart({"description": caption, "title": title, "access_token": tok}, "source", file_path)
        return _http(f"{GRAPH_VIDEO}/{_gv()}/{pid}/videos", data=body, headers=hdr, method="POST").get("id")
    # reel (3 step)
    st = graph_post(f"{pid}/video_reels", tok, upload_phase="start")
    vid = st.get("video_id")
    up_url = st.get("upload_url") or f"https://rupload.facebook.com/video-upload/{_gv()}/{vid}"
    size = os.path.getsize(file_path)
    with open(file_path, "rb") as f:
        data = f.read()
    _http(up_url, data=data, method="POST",
          headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)})
    graph_post(f"{pid}/video_reels", tok, upload_phase="finish", video_id=vid,
               video_state="PUBLISHED", description=caption)
    return vid


def api_caption_for(page, file_path):
    """Caption: same-name .txt  >  captions file (random line)  >  filename  >  fallback. + page hashtags."""
    import random as _r
    cap = ""
    mode = page.get("caption_mode", "auto")
    side = os.path.splitext(file_path)[0] + ".txt" if file_path else ""
    if mode in ("auto", "txt") and file_path:
        sc = sidecar_caption(file_path)       # apni .txt ya folder ki captions.txt
        cap = sc or ""
    if not cap and mode in ("auto", "captions_file") and page.get("captions_file") and \
            os.path.isfile(page["captions_file"]):
        try:
            lines = [l.strip() for l in open(page["captions_file"], encoding="utf-8", errors="ignore") if l.strip()]
            if lines:
                cap = _r.choice(lines)
        except Exception:
            pass
    if not cap and mode in ("auto", "filename") and file_path:
        cap = os.path.splitext(os.path.basename(file_path))[0].replace("_", " ").strip()
    from_side = bool(cap)
    if not cap:
        cap = page.get("fallback", "")
    tags = "" if from_side else get_hashtags_for_page(page.get("name", ""))
    if tags:
        cap = (cap + "\n\n" + tags).strip()
    return cap


def api_fresh_files(page):
    """Is page ke folders ki wo files jo abhi post nahi huin (captions.txt ki tarteeb = nayi pehle)."""
    kind = page.get("kind", "reel")
    files = []
    fos = list(page.get("folders", []))
    pfo = page_media_folder(page.get("name", ""))
    if pfo and pfo not in fos:
        fos.append(pfo)
    for fo in fos:
        fl = list_media_in_folder(fo, "photo" if kind == "photo" else "video")
        order = list(captions_load(fo).keys())
        if order:
            pos = {n: i for i, n in enumerate(order)}
            fl.sort(key=lambda p: (pos.get(os.path.basename(p), 10 ** 6), os.path.basename(p)))
        files += fl
    key = "API:" + page["id"]
    return [f for f in files if not is_uploaded(key, file_hash(f) or f)]


def api_next_file(page):
    """Rotation ke hisaab se agli file jo is page par pehle post nahi hui."""
    import random as _r
    fresh = api_fresh_files(page)
    if not fresh:
        return None
    if page.get("rotation") == "random":
        return _r.choice(fresh)
    if page.get("rotation") == "newest":
        return max(fresh, key=lambda f: os.path.getmtime(f))
    return fresh[0]


def api_run_page(pid, log=print, file_path=None, prog=""):
    page = dict(api_load()["pages"].get(pid) or {})
    if not page:
        return False
    page["id"] = pid
    kind = page.get("kind", "reel")
    if kind != "text":
        file_path = file_path or api_next_file(page)
        if not file_path:
            log(T(f"[API] {page.get('name')}: no new file in folders.",
                  f"[API] {page.get('name')}: folders mein koi nayi file nahi."))
            api_update_page(pid, status="No new file")
            post_log_add(page.get("name"), False, prog, 0, T("No video left in folder", "Folder mein video nahi bachi"),
                         page.get("owner", ""), "API")
            return False
    cap = api_caption_for(page, file_path)
    prog_ok = prog
    try:      # prog = "pehle se ho chuki|kul" -> kamyabi par +1
        a_, b_ = prog.split("|"); prog_ok = f"{int(a_) + 1}|{b_}"
    except Exception:
        pass
    log(T(f"[API] {page.get('name')}: posting {kind} {os.path.basename(file_path or '')}...",
          f"[API] {page.get('name')}: {kind} post ho rahi hai {os.path.basename(file_path or '')}..."))
    api_update_page(pid, status="Posting...")
    try:
        rid = api_publish(page, file_path, cap, kind)
        if file_path:
            mark_uploaded("API:" + pid, file_hash(file_path) or file_path)
        api_add_history(pid, page.get("name"), kind, file_path or "", True, rid, prog_ok)
        api_update_page(pid, status="Posted " + time.strftime("%H:%M"))
        try:
            _left = len(api_fresh_files(page))
        except Exception:
            _left = ""
        post_log_add(page.get("name"), True, prog_ok, _left, "", page.get("owner", ""), "API", activity=f"{kind.title()} Post (API)")
        log(T(f"[API] {page.get('name')}: done ✔ ({rid})", f"[API] {page.get('name')}: ho gaya ✔ ({rid})"))
        if file_path and page.get("delete_after"):
            try:
                os.remove(file_path)
                captions_remove(os.path.dirname(file_path), os.path.basename(file_path))
            except Exception:
                pass
        return True
    except Exception as e:
        api_add_history(pid, page.get("name"), kind, file_path or "", False, e, prog)
        api_update_page(pid, status="Error")
        post_log_add(page.get("name"), False, prog, "", e, page.get("owner", ""), "API", activity=f"{kind.title()} Post (API)")
        log(T(f"[API] {page.get('name')}: FAILED — {e}", f"[API] {page.get('name')}: FAIL — {e}"))
        return False


def api_token_watch(log):
    """Din mein ek dafa: jis token ki muddat 7 din se kam reh gayi, us ID ko khud dobara CONNECT."""
    d = api_load()
    if not api_apps(d):
        return
    due = []
    for t_ in d.get("tokens", []):
        exp = t_.get("expires")
        if not exp:
            try:     # Facebook se poochho kab khatam hoga
                aid = t_.get("app_id") or api_apps(d)[0]["id"]
                j = _http(f"{GRAPH}/{_gv()}/debug_token?input_token={t_['token']}&access_token={aid}|{api_app_secret(aid, d)}")
                exp = (j.get("data") or {}).get("data_access_expires_at") or (j.get("data") or {}).get("expires_at") or 0
                if exp:
                    t_["expires"] = exp
            except Exception:
                continue
        if exp and exp - time.time() < 7 * 86400:
            if t_.get("owner"):
                due.append(t_["owner"])
            else:
                log(T("[API] A token expires in < 7 days and has no linked ID — make a new token (Graph API Explorer).",
                      "[API] Ek token 7 din mein khatam — is ki ID maloom nahi, naya token banayein (Graph API Explorer)."))
    with _API_LOCK:
        cur = api_load(); cur["tokens"] = d.get("tokens", []); api_save(cur)
    if due:
        accs = [a for a in load_accounts() if a["id"] in due]
        log(T(f"[API] Renewing tokens for {len(accs)} ID(s) (expire in < 7 days)...",
              f"[API] {len(accs)} ID ke token naye kar rahe hain (7 din se kam baqi)..."))
        try:
            APP_INSTANCE.after(0, lambda: APP_INSTANCE._api_connect_ids(accs, silent=True))
        except Exception:
            pass


def api_scheduler_loop(log, stop_event):
    """Har 20 second: jis page ka waqt + din aa gaya, us par post. Din mein ek dafa token check."""
    busy = set()
    last_watch = 0
    while not stop_event.is_set():
        if not license_ok():
            time.sleep(30); continue
        if time.time() - last_watch > 24 * 3600:
            last_watch = time.time()
            try:
                api_token_watch(log)
            except Exception:
                pass
        try:
            now = time.localtime()
            hm = time.strftime("%H:%M", now)
            stamp = time.strftime("%Y-%m-%d ", now) + hm
            d = api_load()
            for pid, p in d["pages"].items():
                if not p.get("enabled") or p.get("paused") or pid in busy:
                    continue
                days = p.get("days", list(range(7)))
                if now.tm_wday not in days:
                    continue
                times = [t.strip().zfill(5) for t in (p.get("times") or "").replace(";", ",").split(",") if t.strip()]
                if hm not in times or p.get("last_slot") == stamp:
                    continue
                api_update_page(pid, last_slot=stamp)
                busy.add(pid)

                def work(pid=pid):
                    try:
                        api_run_page(pid, log)
                    finally:
                        busy.discard(pid)
                threading.Thread(target=work, daemon=True).start()
        except Exception as e:
            log(f"[API] scheduler error: {e}")
        stop_event.wait(20)


API_HELP = """HOW TO CONNECT (one time):
1. Open business.facebook.com → Settings → Users → System users → Add (Admin).
2. Click "Assign assets" → choose your Pages → Full control.
3. Click "Generate token" → pick your App → tick: pages_show_list, pages_manage_posts,
   pages_read_engagement, publish_video, business_management → Never expire.
4. Paste the token here and press "Fetch pages". (A normal user token from Graph API
   Explorer with the same permissions also works, but expires.)"""


class ApiPagesMixin:
    """API PAGES tab (Pages Automation + Tasks + Recovery)."""

    def _build_api_page(self):
        f = self.pages["API"]
        top = ttk.LabelFrame(f, text=T("CONNECT (official Facebook API — no browser, no captcha)",
                                       "CONNECT (official Facebook API — browser/captcha nahi)"))
        top.pack(fill="x", padx=8, pady=6)
        r = ttk.Frame(top); r.pack(fill="x", padx=6, pady=4)
        ttk.Label(r, text="Access token:").pack(side="left")
        self.api_tok = tk.StringVar()
        ttk.Entry(r, textvariable=self.api_tok, show="•", width=70).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(r, text=T("Fetch pages", "Pages lao"), command=self._api_fetch).pack(side="left", padx=4)
        ttk.Label(r, text="Graph:").pack(side="left")
        self.api_gv = tk.StringVar(value=api_load().get("graph_version", "v22.0"))
        ttk.Entry(r, textvariable=self.api_gv, width=7).pack(side="left", padx=2)
        ttk.Button(r, text=T("How to get token?", "Token kaise milega?"),
                   command=lambda: messagebox.showinfo("API", API_HELP)).pack(side="left", padx=4)

        # ---- saari IDs ko app se khud jodo ----
        con = ttk.LabelFrame(f, text=T("CONNECT ALL IDs TO YOUR APP (bot does it in each ID's own browser)",
                                       "SAARI IDs APP SE JODO (bot har ID ke apne browser mein khud karta hai)"))
        con.pack(fill="x", padx=8, pady=(0, 6))
        cr = ttk.Frame(con); cr.pack(fill="x", padx=6, pady=4)
        dd = api_load()
        ttk.Label(cr, text="App:").pack(side="left")
        self.api_app_idx = 0
        self.api_app_cb = ttk.Combobox(cr, state="readonly", width=24)
        self.api_app_cb.pack(side="left", padx=(2, 2))
        self.api_app_cb.bind("<<ComboboxSelected>>", lambda e: self._api_app_select(self.api_app_cb.current()))
        ttk.Button(cr, text=T("+ New app", "+ Nayi app"), command=self._api_app_new).pack(side="left", padx=2)
        ttk.Button(cr, text=T("Delete app", "App hatao"), command=self._api_app_del).pack(side="left", padx=(2, 8))
        ttk.Label(cr, text="App ID:").pack(side="left")
        a0 = (dd.get("apps") or [{}])[0]
        self.api_appid = tk.StringVar(value=a0.get("id", ""))
        ttk.Entry(cr, textvariable=self.api_appid, width=18).pack(side="left", padx=4)
        ttk.Label(cr, text="App Secret:").pack(side="left")
        self.api_secret = tk.StringVar(value=a0.get("secret", ""))
        ttk.Entry(cr, textvariable=self.api_secret, show="•", width=30).pack(side="left", padx=4)
        self._api_app_loading = False
        self.api_appid.trace_add("write", lambda *_: self._api_app_autosave())
        self.api_secret.trace_add("write", lambda *_: self._api_app_autosave())
        self.after(300, self._api_app_list)
        ttk.Button(cr, text=T("CONNECT ticked IDs", "Ticked IDs JODO"), style="Accent.TButton",
                   command=self._api_connect_ids).pack(side="left", padx=6)
        ttk.Button(cr, text="Export", command=self._api_export_app).pack(side="left", padx=2)
        ttk.Button(cr, text="Pages", style="Green.TButton", command=self._page_manager).pack(side="right", padx=6)
        ttk.Button(cr, text="Import", command=self._api_import_app).pack(side="left", padx=2)
        rr = ttk.Frame(con); rr.pack(fill="x", padx=8, pady=(2, 2))
        ttk.Label(rr, text="OAuth Redirect URI:").pack(side="left")
        self.api_redir = tk.StringVar(value=api_redirect())
        ttk.Entry(rr, textvariable=self.api_redir, width=46).pack(side="left", padx=4)

        def _copy(v):
            self.clipboard_clear(); self.clipboard_append(v)
            self.log_q.put(T("Copied: ", "Copy ho gaya: ") + v)
        ttk.Button(rr, text="⧉ Copy", command=lambda: _copy(self.api_redir.get().strip())).pack(side="left", padx=(0, 10))
        ttk.Label(rr, text="Permissions / scopes:").pack(side="left")
        sc = tk.StringVar(value=API_SCOPE)
        ttk.Entry(rr, textvariable=sc, width=60, state="readonly").pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(rr, text="⧉ Copy", command=lambda: _copy(API_SCOPE)).pack(side="left")

        def _save_redir(*_):
            v = self.api_redir.get().strip()
            if v.startswith("https://"):
                with _API_LOCK:
                    d_ = api_load(); d_["redirect"] = v; api_save(d_)
        self.api_redir.trace_add("write", _save_redir)

        body = ttk.Frame(f); body.pack(fill="both", expand=True, padx=8)
        left = ttk.LabelFrame(body, text=T("PAGES AUTOMATION  (✔ = automation ON)", "PAGES AUTOMATION  (✔ = automation ON)"))
        left.pack(side="left", fill="both", expand=True)
        cols = ("name", "kind", "times", "files", "status")
        self.api_tree = ttk.Treeview(left, columns=cols, show="tree headings", height=6, selectmode="extended")
        self.api_tree.column("#0", width=50, anchor="center", stretch=False); self.api_tree.heading("#0", text="On")
        for c, t, w in (("name", "Page", 220), ("kind", "Type", 70), ("times", "Times", 140),
                        ("files", "New files", 80), ("status", "Status", 140)):
            self.api_tree.heading(c, text=t); self.api_tree.column(c, width=w, anchor="w")
        self.api_tree.pack(fill="x", padx=4, pady=4)
        self.api_tree.bind("<Button-1>", self._api_tree_click)
        bb = ttk.Frame(left); bb.pack(fill="x", padx=4, pady=4)
        ttk.Button(bb, text=T("POST NOW (selected pages)", "ABHI POST (selected pages)"), command=self._api_post_now).pack(side="left")
        ttk.Label(bb, text=T(" videos per page:", " har page par videos:")).pack(side="left")
        self.api_pn_count = tk.StringVar(value=str(load_settings().get("api_pn_count", 3)))
        tk.Spinbox(bb, from_=1, to=20, textvariable=self.api_pn_count, width=4).pack(side="left")
        ttk.Label(bb, text=T(" gap (sec):", " gap (sec):")).pack(side="left")
        self.api_pn_gap = tk.StringVar(value=str(load_settings().get("api_pn_gap", 30)))
        tk.Spinbox(bb, from_=0, to=3600, textvariable=self.api_pn_gap, width=5).pack(side="left", padx=(0, 6))
        ttk.Button(bb, text=T("Remove page", "Page hatao"), command=self._api_remove).pack(side="left", padx=4)
        ttk.Button(bb, text=T("Refresh", "Refresh"), command=self._api_refresh).pack(side="left")

        edwrap = self._scroll_area(body, width=520)
        ed = ttk.LabelFrame(edwrap, text=T("PAGE SETTINGS (click a page)", "PAGE SETTINGS (page par click karein)"))
        ed.pack(fill="both", expand=True)
        self.api_cur = None
        self.api_lbl = ttk.Label(ed, text="-", font=("Segoe UI", 12, "bold")); self.api_lbl.pack(anchor="w", padx=6, pady=4)
        g = ttk.Frame(ed); g.pack(fill="x", padx=6)
        self.api_kind = tk.StringVar(value="reel")
        self.api_times = tk.StringVar(); self.api_rot = tk.StringVar(value="order")
        self.api_capmode = tk.StringVar(value="auto"); self.api_capfile = tk.StringVar()
        self.api_fallback = tk.StringVar(); self.api_del = tk.IntVar(); self.api_pause = tk.IntVar()
        rows = [(T("Post type:", "Post type:"), ttk.Combobox(g, textvariable=self.api_kind, state="readonly", width=18,
                                                       values=("reel", "video", "photo", "text"))),
                (T("Times (HH:MM, comma):", "Waqt (HH:MM, comma):"), ttk.Entry(g, textvariable=self.api_times, width=22)),
                (T("Rotation:", "Rotation:"), ttk.Combobox(g, textvariable=self.api_rot, state="readonly", width=18,
                                                     values=("order", "random", "newest"))),
                (T("Caption from:", "Caption kahan se:"), ttk.Combobox(g, textvariable=self.api_capmode, state="readonly", width=18,
                                                               values=("auto", "txt", "captions_file", "filename", "fallback")))]
        for i, (lab, w) in enumerate(rows):
            ttk.Label(g, text=lab).grid(row=i, column=0, sticky="w", pady=2); w.grid(row=i, column=1, sticky="w", pady=2)
        dfr = ttk.Frame(ed); dfr.pack(fill="x", padx=6, pady=2)
        ttk.Label(dfr, text=T("Days:", "Din:")).pack(side="left")
        self.api_days = []
        for i, dn in enumerate(DAY_NAMES):
            v = tk.IntVar(value=1); self.api_days.append(v)
            ttk.Checkbutton(dfr, text=dn, variable=v).pack(side="left")
        ttk.Label(ed, text=T("Source folders:", "Source folders:")).pack(anchor="w", padx=6)
        self.api_folders = tk.Listbox(ed, height=3, width=48); self.api_folders.pack(padx=6, fill="x")
        fb = ttk.Frame(ed); fb.pack(fill="x", padx=6, pady=2)
        ttk.Button(fb, text=T("Add folder", "Folder add"), command=self._api_add_folder).pack(side="left")
        ttk.Button(fb, text=T("Remove folder", "Folder hatao"), command=lambda: [self.api_folders.delete(i) for i in self.api_folders.curselection()[::-1]]).pack(side="left", padx=4)
        cf = ttk.Frame(ed); cf.pack(fill="x", padx=6, pady=2)
        ttk.Label(cf, text=T("Captions file:", "Captions file:")).pack(side="left")
        ttk.Entry(cf, textvariable=self.api_capfile, width=28).pack(side="left", padx=3)
        ttk.Button(cf, text="...", width=3, command=lambda: self.api_capfile.set(
            filedialog.askopenfilename(filetypes=[("Text", "*.txt")]) or self.api_capfile.get())).pack(side="left")
        ff = ttk.Frame(ed); ff.pack(fill="x", padx=6, pady=2)
        ttk.Label(ff, text=T("Fallback caption:", "Fallback caption:")).pack(side="left")
        ttk.Entry(ff, textvariable=self.api_fallback, width=32).pack(side="left", padx=3)
        ttk.Checkbutton(ed, text=T("Delete file after successful post", "Post ke baad file delete"), variable=self.api_del).pack(anchor="w", padx=6)
        ttk.Checkbutton(ed, text=T("Pause this page", "Is page ko pause"), variable=self.api_pause).pack(anchor="w", padx=6)
        ttk.Button(ed, text=T("SAVE PAGE SETTINGS", "PAGE SETTINGS SAVE"), command=self._api_save_page).pack(anchor="w", padx=6, pady=6)

        hist = ttk.LabelFrame(left, text=T("PUBLISHING TASKS / RECOVERY (last 300)", "PUBLISHING TASKS / RECOVERY (aakhri 300)"))
        hist.pack(fill="both", expand=True, padx=4, pady=4)
        self.api_hist = ttk.Treeview(hist, columns=("time", "page", "kind", "posted", "file", "res"), show="headings", height=4)
        for c, t, w in (("time", "Time", 130), ("page", "Page", 150), ("kind", "Type", 50), ("posted", "Posted", 70),
                        ("file", "File", 170), ("res", "Result", 300)):
            self.api_hist.heading(c, text=t); self.api_hist.column(c, width=w, anchor="w")
        self.api_hist.pack(fill="both", expand=True, padx=4, pady=4)
        hb = ttk.Frame(hist); hb.pack(fill="x", padx=4, pady=2)
        ttk.Button(hb, text=T("Retry selected failed", "Fail wali dobara"), command=self._api_retry).pack(side="left")
        self._api_refresh()
        self._api_stop = threading.Event()
        threading.Thread(target=api_scheduler_loop, args=(lambda m: self.log_q.put(m), self._api_stop),
                         daemon=True).start()
        self.after(30000, self._api_tick)

    def _api_tick(self):
        try:
            self._api_refresh()
        finally:
            self.after(30000, self._api_tick)

    def _api_refresh(self):
        d = api_load()
        sel = self.api_cur
        self.api_tree.delete(*self.api_tree.get_children())
        for pid, p in d["pages"].items():
            pp = dict(p); pp["id"] = pid
            n = 0
            if pp.get("kind") != "text":
                kind = "photo" if pp.get("kind") == "photo" else "video"
                key = "API:" + pid
                for fo in pp.get("folders", []):
                    n += sum(1 for f in list_media_in_folder(fo, kind) if not is_uploaded(key, file_hash(f) or f))
            img = self.img_check if p.get("enabled") else self.img_empty
            self.api_tree.insert("", "end", iid=pid, image=img,
                                 values=(p.get("name", pid), p.get("kind", "reel"), p.get("times", ""),
                                         "-" if pp.get("kind") == "text" else n,
                                         ("PAUSED " if p.get("paused") else "") + p.get("status", "")))
        if sel and self.api_tree.exists(sel):
            self.api_tree.selection_set(sel)
        self.api_hist.delete(*self.api_hist.get_children())
        for i, h in enumerate(d["history"]):
            self.api_hist.insert("", "end", iid=str(i), values=(
                h["time"], h["page"], h["kind"], h.get("prog", ""), os.path.basename(h["file"]),
                ("✔ " if h["ok"] else "✖ ") + h["info"]))

    def _api_fetch(self):
        tok = self.api_tok.get().strip()
        if not tok:
            messagebox.showwarning("API", T("Paste the access token first.", "Pehle access token paste karein."))
            return
        d = api_load(); d["graph_version"] = self.api_gv.get().strip() or "v22.0"; api_save(d)
        self.log_q.put(T("[API] Fetching your pages...", "[API] Aapke pages la rahe hain..."))

        def work():
            try:
                pages = api_fetch_pages(tok)
                with _API_LOCK:
                    d = api_load()
                    for p in pages:
                        cur = d["pages"].setdefault(p["id"], {"enabled": False, "kind": "reel", "times": "",
                                                              "days": list(range(7)), "folders": [],
                                                              "rotation": "order", "caption_mode": "auto"})
                        cur["name"], cur["token"] = p["name"], p["token"]
                    if tok not in [t.get("token") for t in d["tokens"]]:
                        d["tokens"].append({"token": tok, "added": time.strftime("%Y-%m-%d")})
                    api_save(d)
                self.log_q.put(T(f"[API] {len(pages)} page(s) connected.", f"[API] {len(pages)} page jur gaye."))
                self.after(0, self._api_refresh)
                self.after(0, lambda: self.api_tok.set(""))
            except Exception as e:
                self.log_q.put(f"[API] Fetch failed: {e}")
                self.after(0, lambda m=str(e): messagebox.showerror("API", m))
        threading.Thread(target=work, daemon=True).start()

    def _api_tree_click(self, e):
        row = self.api_tree.identify_row(e.y)
        if not row:
            return
        if self.api_tree.identify_column(e.x) == "#0":
            p = api_load()["pages"].get(row, {})
            api_update_page(row, enabled=not p.get("enabled"))
        self.api_cur = row
        self._api_load_editor(row)
        self._api_refresh()

    def _api_load_editor(self, pid):
        p = api_load()["pages"].get(pid, {})
        self.api_lbl.config(text=p.get("name", pid))
        self.api_kind.set(p.get("kind", "reel")); self.api_times.set(p.get("times", ""))
        self.api_rot.set(p.get("rotation", "order")); self.api_capmode.set(p.get("caption_mode", "auto"))
        self.api_capfile.set(p.get("captions_file", "")); self.api_fallback.set(p.get("fallback", ""))
        self.api_del.set(1 if p.get("delete_after") else 0); self.api_pause.set(1 if p.get("paused") else 0)
        days = p.get("days", list(range(7)))
        for i, v in enumerate(self.api_days):
            v.set(1 if i in days else 0)
        self.api_folders.delete(0, "end")
        for fo in p.get("folders", []):
            self.api_folders.insert("end", fo)

    def _api_add_folder(self):
        d = filedialog.askdirectory()
        if d:
            self.api_folders.insert("end", d)

    def _api_save_page(self):
        if not self.api_cur:
            messagebox.showwarning("API", T("Click a page first.", "Pehle page par click karein."))
            return
        import re as _re
        times = []
        for t in self.api_times.get().replace(";", ",").split(","):
            t = t.strip()
            if _re.match(r"^\d{1,2}:\d{2}$", t):
                h, m = t.split(":")
                if int(h) < 24 and int(m) < 60:
                    times.append(f"{int(h):02d}:{m}")
        api_update_page(self.api_cur, kind=self.api_kind.get(), times=", ".join(times),
                        rotation=self.api_rot.get(), caption_mode=self.api_capmode.get(),
                        captions_file=self.api_capfile.get().strip(), fallback=self.api_fallback.get(),
                        delete_after=bool(self.api_del.get()), paused=bool(self.api_pause.get()),
                        days=[i for i, v in enumerate(self.api_days) if v.get()],
                        folders=list(self.api_folders.get(0, "end")))
        self.log_q.put(T("[API] Page settings saved.", "[API] Page settings save ho gayi."))
        self._api_load_editor(self.api_cur)
        self._api_refresh()

    def _api_post_now(self):
        pids = list(self.api_tree.selection()) or ([self.api_cur] if self.api_cur else [])
        if not pids:
            messagebox.showwarning("API", T("Select page(s) first (Ctrl+click for many).",
                                            "Pehle page(s) chunein (zyada ke liye Ctrl+click)."))
            return
        try:
            n = max(1, int(self.api_pn_count.get() or 1)); gap = max(0, int(self.api_pn_gap.get() or 0))
        except ValueError:
            n, gap = 1, 30
        save_settings({"api_pn_count": n, "api_pn_gap": gap})
        log = lambda m: self.log_q.put(m)
        log(T(f"[API] POST NOW: {len(pids)} page(s) × {n} video(s), gap {gap}s.",
              f"[API] ABHI POST: {len(pids)} page × {n} video, gap {gap}s."))

        def one_page(pid):
            done = 0
            for k in range(n):
                ok = api_run_page(pid, log, prog=f"{done}|{n}")
                done += 1 if ok else 0
                self.after(0, self._api_refresh)
                if not ok and api_load()["pages"].get(pid, {}).get("status") == "No new file":
                    break
                if k < n - 1:
                    time.sleep(gap + random.randint(0, max(1, gap // 4)))

        def run_all():
            ths = []
            for pid in pids:
                while len([t for t in ths if t.is_alive()]) >= 4:
                    time.sleep(1)
                t = threading.Thread(target=one_page, args=(pid,), daemon=True); t.start(); ths.append(t)
                time.sleep(random.uniform(2, 5))
            for t in ths:
                t.join()
            log(T("[API] POST NOW finished.", "[API] ABHI POST mukammal."))
        threading.Thread(target=run_all, daemon=True).start()

    # ---------- kai apps ----------
    def _api_app_list(self):
        d = api_load(); apps = d.get("apps", [])
        if not apps:
            apps = [{"id": "", "secret": ""}]
        vals = []
        for i, a in enumerate(apps, 1):
            n = len(api_app_users(a.get("id"))) if a.get("id") else 0
            full = " FULL" if (a.get("full") or n >= APP_TESTER_LIMIT) else ""
            vals.append(f"App {i} · {(a.get('id') or 'empty')[:10]} ({n}/50){full}")
        self.api_app_cb.config(values=vals)
        self.api_app_idx = min(self.api_app_idx, len(vals) - 1)
        self.api_app_cb.current(self.api_app_idx)

    def _api_app_select(self, i):
        d = api_load(); apps = d.get("apps", [])
        if i < 0 or i >= len(apps):
            return
        self.api_app_idx = i
        self._api_app_loading = True
        self.api_appid.set(apps[i].get("id", "")); self.api_secret.set(apps[i].get("secret", ""))
        self._api_app_loading = False

    def _api_app_autosave(self):
        """App ID / Secret type karte hi save (restart / update ke baad bhi rahe)."""
        if self._api_app_loading:
            return
        with _API_LOCK:
            d = api_load(); apps = d.setdefault("apps", [])
            while len(apps) <= self.api_app_idx:
                apps.append({"id": "", "secret": ""})
            apps[self.api_app_idx]["id"] = self.api_appid.get().strip()
            apps[self.api_app_idx]["secret"] = self.api_secret.get().strip()
            apps[self.api_app_idx].pop("full", None)
            if apps:                        # purani jagah (pehli app) bhi bhari rahe
                d["app_id"], d["app_secret"] = apps[0].get("id", ""), apps[0].get("secret", "")
            api_save(d)
        try:
            self.after_idle(self._api_app_list)
        except Exception:
            pass

    def _api_app_new(self):
        with _API_LOCK:
            d = api_load(); apps = d.setdefault("apps", [])
            if apps and not (apps[-1].get("id") and apps[-1].get("secret")):
                self.api_app_idx = len(apps) - 1
            else:
                apps.append({"id": "", "secret": ""}); self.api_app_idx = len(apps) - 1
            api_save(d)
        self._api_app_list(); self._api_app_select(self.api_app_idx)
        messagebox.showinfo("API", T(f"App {self.api_app_idx + 1}: paste its App ID and App Secret (saved automatically).",
                                     f"App {self.api_app_idx + 1}: is ka App ID aur App Secret daalein (khud save hoga)."))

    def _api_app_del(self):
        d = api_load(); apps = d.get("apps", [])
        if not apps:
            return
        i = self.api_app_idx
        if not messagebox.askyesno("API", T(f"Remove App {i + 1} from the list?", f"App {i + 1} list se hatayein?")):
            return
        with _API_LOCK:
            d = api_load(); apps = d.get("apps", [])
            if i < len(apps):
                apps.pop(i)
            d["app_id"], d["app_secret"] = (apps[0].get("id", ""), apps[0].get("secret", "")) if apps else ("", "")
            api_save(d)
        self.api_app_idx = 0
        self._api_app_list(); self._api_app_select(0)

    def _api_export_app(self):
        """Sirf App ID + App Secret ek file mein (doosre PC ke liye). Token / pages NAHI."""
        app_id = self.api_appid.get().strip(); secret = self.api_secret.get().strip()
        if not app_id or not secret:
            messagebox.showwarning("API", T("Enter App ID and App Secret first.", "Pehle App ID aur App Secret daalein."))
            return
        p = filedialog.asksaveasfilename(defaultextension=".dkapp", initialfile="DK_app_settings.dkapp",
                                         filetypes=[("DK app settings", "*.dkapp")])
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"dk_app": 1, "app_id": app_id, "app_secret": secret,
                       "apps": [{"id": a["id"], "secret": a["secret"]} for a in api_apps()]}, f)
        messagebox.showinfo("API", T("Saved. Only App ID + Secret are in this file (no token, no pages).\n"
                                     "Keep it private — it is like a password.",
                                     "Save ho gaya. Is file mein sirf App ID + Secret hain (token / pages nahi).\n"
                                     "Ise sambhal kar rakhein — ye password jaisi hai."))

    def _api_import_app(self):
        p = filedialog.askopenfilename(filetypes=[("DK app settings", "*.dkapp"), ("All", "*.*")])
        if not p:
            return
        try:
            j = json.load(open(p, encoding="utf-8"))
            apps_in = j.get("apps") or [{"id": j.get("app_id", ""), "secret": j.get("app_secret", "")}]
            with _API_LOCK:
                d = api_load(); have = {a.get("id") for a in d.get("apps", [])}
                d["apps"] = [a for a in d.get("apps", []) if a.get("id")]
                for a in apps_in:
                    if a.get("id") and a["id"] not in have:
                        d["apps"].append({"id": a["id"], "secret": a.get("secret", "")})
                if d["apps"]:
                    d["app_id"], d["app_secret"] = d["apps"][0]["id"], d["apps"][0]["secret"]
                api_save(d)
            self.api_app_idx = 0; self._api_app_list(); self._api_app_select(0)
            messagebox.showinfo("API", T("App ID + Secret loaded. Now tick IDs in Accounts and press CONNECT.",
                                         "App ID + Secret lag gaye. Ab Accounts mein IDs tick kar ke CONNECT dabayein."))
        except Exception as e:
            messagebox.showerror("API", str(e))

    def _api_connect_ids(self, accs=None, silent=False):
        self._api_app_autosave() if hasattr(self, "api_app_cb") else None
        if not api_apps():
            if not silent:
                messagebox.showwarning("API", T("Enter App ID and App Secret first.", "Pehle App ID aur App Secret daalein."))
            return
        if accs is None:
            accs = self.acc_table.checked_accounts() if hasattr(self, "acc_table") else []
        if not accs:
            if not silent:
                messagebox.showwarning("API", T("Tick IDs (✔) in Accounts first.", "Pehle Accounts mein IDs ✔ karein."))
            return
        log = lambda m: self.log_q.put(m)
        _pick_lock = threading.Lock()
        log(T(f"[API] CONNECT: {len(accs)} ID(s)...", f"[API] CONNECT: {len(accs)} ID..."))
        self.stop_flag.clear()

        def one(acc):
            with _pick_lock:
                app = api_pick_app(get_account(acc["id"]) or acc)
                if not app:
                    log(T(f"[API] {acc['name']}: all apps are full (50 IDs each) — add a new app (+ New app) and press CONNECT again.",
                          f"[API] {acc['name']}: saari apps bhar gayin (50-50 IDs) — '+ Nayi app' se nayi app daal kar dobara CONNECT."))
                    return
                update_account(acc["id"], api_app=app["id"])      # jagah pakki (doosra thread isi ko na le)
            app_id, secret = app["id"], app["secret"]
            log(T(f"[API] {acc['name']}: using app {app_id}", f"[API] {acc['name']}: app {app_id} use ho rahi hai"))
            bot = Automation(log=log, headless=False, browser_cfg=load_settings())
            try:
                bot.start(acc)
                if not bot.login(wait_for_2fa_callback=self._wait_2fa):
                    log(f"[API] {acc['name']}: login failed — skipped."); return
                uid = bot._fb_uid()
                if uid:
                    try:
                        api_add_tester(app_id, secret, uid)
                        log(T(f"[API] {acc['name']}: added as Tester.", f"[API] {acc['name']}: Tester ban gayi."))
                    except Exception as e:
                        em = str(e).lower()
                        log(f"[API] {acc['name']}: tester: {str(e)[:120]}")
                        if "limit" in em or "maximum" in em or "too many" in em:
                            # ye app bhar gayi — agli app par
                            with _API_LOCK:
                                d3 = api_load()
                                for a3 in d3.get("apps", []):
                                    if a3.get("id") == app_id:
                                        a3["full"] = True
                                api_save(d3)
                            update_account(acc["id"], api_app="")
                            with _pick_lock:
                                app2 = api_pick_app(get_account(acc["id"]) or acc)
                                if app2:
                                    update_account(acc["id"], api_app=app2["id"])
                            if not app2:
                                log(T(f"[API] {acc['name']}: all apps full — add a new app.",
                                      f"[API] {acc['name']}: saari apps bhar gayin — nayi app daalein."))
                                return
                            app_id, secret = app2["id"], app2["secret"]
                            log(T(f"[API] {acc['name']}: app full → next app {app_id}",
                                  f"[API] {acc['name']}: app bhar gayi → agli app {app_id}"))
                            try:
                                api_add_tester(app_id, secret, uid)
                            except Exception as e2:
                                log(f"[API] {acc['name']}: tester: {str(e2)[:120]}")
                short = bot.api_connect_flow(app_id, timeout=40)
                if not short:
                    short = bot.api_explorer_flow(app_id)
                if not short:
                    log(T(f"[API] {acc['name']}: token NOT received (see browser).",
                          f"[API] {acc['name']}: token NAHI mila (browser dekhein).")); return
                tok = api_long_token(app_id, secret, short)
                pages = api_fetch_pages(tok)
                api_merge_pages(pages, acc["id"], tok)
                with _API_LOCK:
                    d2 = api_load()
                    for t_ in d2["tokens"]:
                        if t_.get("token") == tok:
                            t_["expires"] = time.time() + 59 * 86400
                            t_["app_id"] = app_id
                    # isi ID ke purane tokens hata do
                    d2["tokens"] = [t_ for t_ in d2["tokens"] if t_.get("owner") != acc["id"] or t_.get("token") == tok]
                    api_save(d2)
                update_account(acc["id"], api_connected=time.strftime("%Y-%m-%d"))
                log(T(f"[API] {acc['name']}: connected ✔ — {len(pages)} page(s).",
                      f"[API] {acc['name']}: jur gayi ✔ — {len(pages)} page."))
                self.after(0, self._api_refresh)
                self.after(0, self._api_app_list)
            except Exception as e:
                log(f"[API] {acc['name']}: {str(e)[:160]}")
            finally:
                try:
                    bot.stop()
                except Exception:
                    pass

        def run():
            set_tile_count(min(3, len(accs)))
            ths = []
            for a in accs:
                if self.stop_flag.is_set():
                    break
                while len([t for t in ths if t.is_alive()]) >= 3:
                    time.sleep(2)
                t = threading.Thread(target=one, args=(a,), daemon=True); t.start(); ths.append(t)
                time.sleep(random.uniform(3, 6))
            for t in ths:
                t.join()
            log(T("[API] CONNECT finished.", "[API] CONNECT mukammal."))
        threading.Thread(target=run, daemon=True).start()

    def _api_remove(self):
        pid = self.api_cur
        if pid and messagebox.askyesno("API", T("Remove this page from API list?", "Ye page API list se hatayein?")):
            with _API_LOCK:
                d = api_load(); d["pages"].pop(pid, None); api_save(d)
            self.api_cur = None
            self._api_refresh()

    def _api_retry(self):
        sel = self.api_hist.selection()
        if not sel:
            return
        h = api_load()["history"][int(sel[0])]
        if h.get("ok"):
            messagebox.showinfo("API", T("This one already posted.", "Ye pehle hi post ho chuki hai."))
            return
        fp = h.get("file") or None
        if fp and not os.path.isfile(fp):
            messagebox.showwarning("API", T("File not found anymore.", "File ab mojood nahi."))
            return
        threading.Thread(target=lambda: (api_run_page(h["page_id"], lambda m: self.log_q.put(m), fp),
                                         self.after(0, self._api_refresh)), daemon=True).start()


# ============================================================
# PRO DARK UI — sidebar, header, dashboard, proxy manager, logs
# ============================================================
def ui_zoom():
    """Text/screen size (Settings → Text size). 1.0 = 100%."""
    try:
        z = float(load_settings().get("ui_zoom", 1.5))
        return min(2.5, max(0.8, z))
    except Exception:
        return 1.5


PAL = {"bg": "#24272d", "side": "#1b1d22", "panel": "#2b2e35", "panel2": "#343841", "border": "#41464f",
       "text": "#eceff4", "muted": "#a3abb8", "accent": "#22c3e6", "accent2": "#1aa6c6",
       "ok": "#34d399", "warn": "#fbbf24", "bad": "#f87171", "field": "#1f2126"}      # gray (Danish)


def ui_px(root):
    """Pixel multiplier = Text size x screen DPI."""
    try:
        d = root.winfo_fpixels("1i") / 96.0
    except Exception:
        d = 1.0
    return ui_zoom() * d


def apply_dark_theme(root, style):
    P = PAL
    try:
        style.theme_use("clam")
    except Exception:
        pass
    F = ("Segoe UI", 11, "bold")
    root.configure(bg=P["bg"])
    for k, v in {"*Font": F, "*Background": P["bg"], "*Foreground": P["text"],
                 "*Listbox.background": P["field"], "*Listbox.foreground": P["text"],
                 "*Listbox.selectBackground": P["accent2"], "*Text.background": P["field"],
                 "*Text.foreground": P["text"], "*Text.insertBackground": P["text"],
                 "*Spinbox.background": P["field"], "*Spinbox.foreground": P["text"],
                 "*Spinbox.buttonBackground": P["panel2"], "*Entry.background": P["field"],
                 "*Entry.foreground": P["text"], "*TCombobox*Listbox.background": P["field"],
                 "*TCombobox*Listbox.foreground": P["text"], "*TCombobox*Listbox.font": F,
                 "*Menu.background": P["panel"], "*Menu.foreground": P["text"],
                 "*Button.background": P["panel2"], "*Button.foreground": P["text"],
                 "*Label.background": P["bg"], "*Label.foreground": P["text"],
                 "*Checkbutton.background": P["bg"], "*Radiobutton.background": P["bg"]}.items():
        root.option_add(k, v)
    style.configure(".", background=P["bg"], foreground=P["text"], fieldbackground=P["field"],
                    bordercolor=P["border"], lightcolor=P["panel"], darkcolor=P["bg"],
                    troughcolor=P["panel"], focuscolor=P["accent"], font=F,
                    selectbackground=P["accent2"], selectforeground="#ffffff", insertcolor=P["text"])
    style.configure("TFrame", background=P["bg"])
    style.configure("Card.TFrame", background=P["panel"])
    style.configure("TLabel", background=P["bg"], foreground=P["text"], font=F)
    style.configure("Muted.TLabel", foreground=P["muted"], font=("Segoe UI", 10, "bold"))
    style.configure("TLabelframe", background=P["bg"], bordercolor=P["border"], relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=P["bg"], foreground=P["accent"], font=("Segoe UI", 11, "bold"))
    style.configure("TButton", background=P["panel2"], foreground=P["text"], bordercolor=P["border"],
                    padding=(12, 6), font=F, relief="flat")
    style.map("TButton", background=[("pressed", P["accent2"]), ("active", "#3a3f48")],
              foreground=[("disabled", P["muted"])])
    style.configure("Accent.TButton", background=P["accent2"], foreground="#ffffff")
    style.map("Accent.TButton", background=[("active", P["accent"])])
    style.configure("Green.TButton", background="#16803c", foreground="#ffffff")
    style.map("Green.TButton", background=[("active", "#1fa34f")])
    for w in ("TCheckbutton", "TRadiobutton"):
        style.configure(w, background=P["bg"], foreground=P["text"], font=F, indicatorcolor=P["field"],
                        indicatorbackground=P["field"])
        style.map(w, background=[("active", P["bg"])],
                  indicatorcolor=[("selected", P["accent2"]), ("pressed", P["accent"])])
    style.configure("TEntry", fieldbackground=P["field"], foreground=P["text"], bordercolor=P["border"],
                    insertcolor=P["text"], padding=5)
    style.configure("TCombobox", fieldbackground=P["field"], background=P["panel2"], foreground=P["text"],
                    arrowcolor=P["text"], bordercolor=P["border"], padding=4)
    style.map("TCombobox", fieldbackground=[("readonly", P["field"])], foreground=[("readonly", P["text"])],
              selectbackground=[("readonly", P["field"])])
    style.configure("Treeview", background=P["panel"], fieldbackground=P["panel"], foreground=P["text"],
                    rowheight=int(24 * ui_px(root)), font=("Segoe UI", 11), bordercolor=P["border"])
    style.map("Treeview", background=[("selected", "#3d5a80")], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=P["panel2"], foreground=P["muted"],
                    font=("Segoe UI", 10, "bold"), relief="flat", padding=6)
    style.map("Treeview.Heading", background=[("active", P["panel2"])])
    style.configure("Vertical.TScrollbar", background=P["panel2"], troughcolor=P["bg"], arrowcolor=P["muted"],
                    bordercolor=P["bg"])
    style.configure("TNotebook", background=P["bg"], bordercolor=P["border"])
    style.configure("TNotebook.Tab", background=P["panel"], foreground=P["muted"], padding=(14, 6))
    style.map("TNotebook.Tab", background=[("selected", P["panel2"])], foreground=[("selected", P["text"])])
    style.configure("TSpinbox", fieldbackground=P["field"], foreground=P["text"], arrowcolor=P["text"])


NAV = [("WORKSPACE", [("Dashboard", "Dashboard", "▦"), ("Accounts", "Accounts", "👤"),
                      ("Proxy", "Proxy Management", "⇄")]),
       ("AUTOMATION", [("Sources", "Content Sources", "⬇"), ("Post", "Posting (browser)", "⚡"), ("API", "API Pages", "☁"),
                       ("Interact", "Active & Groups", "♥"), ("Schedule", "Schedule", "⏱")]),
       ("LDPLAYER", [("LDPlayer", "LDPlayer (Bob mode)", "📱")]),     # sirf jahan LDPlayer installed ho
       ("SYSTEM", [("Logs", "Logs", "≡"), ("Settings", "System Settings", "⚙"), ("License", "License", "🔑"),
                   ("Guide", "Guide", "?")])]

WG_HELP = """SURFSHARK — different IP for every browser (one time setup):
1. Log in at my.surfshark.com → VPN → Manual setup → Desktop or mobile → WireGuard.
2. "I don't have a key pair" → Generate a new key pair (save it).
3. Choose a location (e.g. United States – Dallas) → Download. Repeat for many
   US cities/servers (one file = one IP). 10 IDs → ~10 files.
4. Here: Import .conf files → Check tunnels → tick IDs in Accounts →
   Assign tunnels to ticked IDs. Each browser now opens through its own tunnel.
No Surfshark app / ExpressVPN needs to be running for this."""

TITLES = {k: (sec, lab) for sec, items in NAV for k, lab, _ in items}


class ProUIMixin:
    def _build_sidebar(self):
        P = PAL
        try:
            _dpi = self.winfo_fpixels("1i") / 96.0
        except Exception:
            _dpi = 1.0
        side = tk.Frame(self, bg=P["side"], width=int(178 * ui_zoom() * _dpi))
        side.pack(side="left", fill="y"); side.pack_propagate(False)
        brand = tk.Frame(side, bg=P["side"]); brand.pack(fill="x", padx=16, pady=(16, 10))
        tk.Label(brand, text="DK", bg=P["accent2"], fg="white", font=("Segoe UI", 15, "bold"),
                 width=3).pack(side="left")
        bt = tk.Frame(brand, bg=P["side"]); bt.pack(side="left", padx=10)
        tk.Label(bt, text="DK Facebook Uploader", bg=P["side"], fg=P["text"],
                 font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(bt, text=f"FACEBOOK SUITE  ·  v{APP_VERSION}", bg=P["side"], fg=P["accent"],
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self._nav_items = {}
        for sec, items in NAV:
            if sec == "LDPLAYER" and not ld_available():
                continue                     # halke PC par (LDPlayer nahi) yeh hissa nazar hi nahi aata
            tk.Label(side, text=sec, bg=P["side"], fg=P["muted"], font=("Segoe UI", 10, "bold")).pack(
                anchor="w", padx=18, pady=(16, 5))
            for key, label, icon in items:
                it = tk.Label(side, text=f"  {icon}   {label}", anchor="w", bg=P["side"], fg="#c9d6ea",
                              font=("Segoe UI", 12, "bold"), padx=12, pady=9, cursor="hand2")
                it.pack(fill="x", padx=10, pady=2)
                it.bind("<Button-1>", lambda e, k=key: self._show(k))
                it.bind("<Enter>", lambda e, w=it, k=key: w.config(bg="#343841") if self._cur_page != k else None)
                it.bind("<Leave>", lambda e, w=it, k=key: w.config(bg=P["side"]) if self._cur_page != k else None)
                self._nav_items[key] = it
        foot = tk.Frame(side, bg=P["side"]); foot.pack(side="bottom", fill="x", padx=14, pady=12)
        self._side_foot = tk.Label(foot, text="", bg=P["side"], fg=P["muted"], font=("Segoe UI", 9, "bold"),
                                   justify="left", anchor="w")
        self._side_foot.pack(fill="x")
        self.right = tk.Frame(self, bg=P["bg"]); self.right.pack(side="left", fill="both", expand=True)
        hdr = tk.Frame(self.right, bg=P["bg"])      # upar ka bada title hata diya (Danish) — jagah neeche ke liye
        tk.Frame(self.right, bg=P["bg"], height=6).pack(fill="x")
        self._hdr_crumb = tk.Label(hdr, text="", bg=P["bg"], fg=P["muted"], font=("Segoe UI", 9, "bold"))
        self._hdr_crumb.pack(anchor="w")
        self._hdr_title = tk.Label(hdr, text="", bg=P["bg"], fg=P["text"], font=("Segoe UI", 20, "bold"))
        self._hdr_title.pack(anchor="w")
        self._cur_page = None

    def _show(self, name):
        if name not in self.pages:
            return
        self.pages[name].tkraise()
        self._cur_page = name
        P = PAL
        for k, w in getattr(self, "_nav_items", {}).items():
            if k == name:
                w.config(bg="#3a3f48", fg="#ffffff")
            else:
                w.config(bg=P["side"], fg="#c9d6ea")
        sec, lab = TITLES.get(name, ("", name))
        try:
            self._hdr_crumb.config(text=f"{sec} / {lab.upper()}")
            self._hdr_title.config(text=lab)
        except Exception:
            pass
        if name == "Dashboard":
            self._dash_refresh()
        elif name == "Proxy":
            self._proxy_refresh()
        elif name == "Logs":
            self._logs_refresh()
        elif name == "Sources":
            self._src_refresh()

    def _build_statusbar(self):
        P = PAL
        sb = tk.Frame(self.right, bg=P["side"]); sb.pack(side="bottom", fill="x")
        self._status_lbl = tk.Label(sb, text="", bg=P["side"], fg=P["muted"], font=("Segoe UI", 9, "bold"), anchor="w")
        self._status_lbl.pack(side="left", padx=12, pady=4)
        self.after(1500, self._status_tick)

    def _status_tick(self):
        try:
            accs = load_accounts()
            accs = [a for a in accs if not a.get("empty")]          # khaali PRO lines ID nahi
            live = sum(1 for a in accs if str(self.api_status_map.get(a["id"], "") or a.get("status", "")).lower().startswith("live"))
            br = {"fbbrowser": "FB Browser", "ixbrowser": "ixBrowser", "chrome": "Chrome", "custom": "Custom"}.get(
                load_settings().get("browser", "fbbrowser"), "FB Browser")
            self._status_lbl.config(text=f"●  Ready   ·   {len(accs)} profiles   ·   {live} live   ·   {br}")
            self._side_foot.config(text=f"Workspace\n{len(accs)} IDs  ·  {br}")
        except Exception:
            pass
        self.after(5000, self._status_tick)

    # ---------- Dashboard ----------
    def _card(self, parent, title, icon="", key=None):
        P = PAL
        c = tk.Frame(parent, bg=P["panel"], highlightbackground=P["border"], highlightthickness=1)
        tk.Label(c, text=f"{icon}  {title}", bg=P["panel"], fg=P["muted"], font=("Segoe UI", 10, "bold")).pack(
            anchor="w", padx=16, pady=(14, 2))
        v = tk.Label(c, text="0", bg=P["panel"], fg=P["text"], font=("Segoe UI", 26, "bold"))
        v.pack(anchor="w", padx=16)
        lk = tk.Label(c, text="Open workspace  ↗", bg=P["panel"], fg=P["accent"], font=("Segoe UI", 9, "bold"),
                      cursor="hand2")
        lk.pack(anchor="w", padx=16, pady=(2, 14))
        if key:
            lk.bind("<Button-1>", lambda e: self._show(key))
        return c, v

    def _build_dashboard_page(self):
        P = PAL
        f = self.pages["Dashboard"]
        f.configure(style="TFrame")
        row = tk.Frame(f, bg=P["bg"]); row.pack(fill="x", padx=14, pady=(6, 10))
        self._dash_vals = {}
        for i, (k, t, ic, go) in enumerate([("acc", "Accounts", "👤", "Accounts"), ("live", "Live IDs", "●", "Accounts"),
                                            ("pages", "Pages (ticked)", "⚑", "Accounts"),
                                            ("api", "API pages ON", "☁", "API"),
                                            ("today", "Posted today", "✔", "Logs"),
                                            ("fail", "Failed today", "✖", "Logs")]):
            c, v = self._card(row, t, ic, go)
            c.grid(row=0, column=i, sticky="nsew", padx=6)
            row.grid_columnconfigure(i, weight=1)
            self._dash_vals[k] = v
        low = tk.Frame(f, bg=P["bg"]); low.pack(fill="both", expand=True, padx=20, pady=4)
        nm = tk.Frame(low, bg=P["panel"], highlightbackground=P["border"], highlightthickness=1)
        nm.pack(side="left", fill="both", expand=True, padx=(0, 8))
        tk.Label(nm, text="Your next move", bg=P["panel"], fg=P["text"], font=("Segoe UI", 13, "bold")).pack(
            anchor="w", padx=16, pady=(14, 2))
        tk.Label(nm, text="Add IDs, login, pick pages, then let the scheduler post.", bg=P["panel"],
                 fg=P["muted"], font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(0, 8))
        for t, sub, k in [("Manage accounts", "Import .txt, login with 2FA, FB Browser profiles", "Accounts"),
                          ("Schedule page posts (API)", "Official API · no browser · no captcha", "API"),
                          ("Post with browser", "Reels / video / photo to ticked pages", "Post"),
                          ("Keep IDs active", "Warm-up, groups, comments", "Interact"),
                          ("Proxies", "Check speed, assign to IDs", "Proxy")]:
            b = tk.Frame(nm, bg=P["panel2"], cursor="hand2"); b.pack(fill="x", padx=14, pady=4)
            l1 = tk.Label(b, text=t, bg=P["panel2"], fg=P["text"], font=("Segoe UI", 11, "bold"), cursor="hand2")
            l1.pack(anchor="w", padx=12, pady=(8, 0))
            l2 = tk.Label(b, text=sub, bg=P["panel2"], fg=P["muted"], font=("Segoe UI", 9, "bold"), cursor="hand2")
            l2.pack(anchor="w", padx=12, pady=(0, 8))
            for w in (b, l1, l2):
                w.bind("<Button-1>", lambda e, k=k: self._show(k))
        ra = tk.Frame(low, bg=P["panel"], highlightbackground=P["border"], highlightthickness=1)
        ra.pack(side="left", fill="both", expand=True, padx=(8, 0))
        hr = tk.Frame(ra, bg=P["panel"]); hr.pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(hr, text="Recent activity", bg=P["panel"], fg=P["text"], font=("Segoe UI", 13, "bold")).pack(side="left")
        vl = tk.Label(hr, text="View logs ↗", bg=P["panel"], fg=P["accent"], font=("Segoe UI", 9, "bold"), cursor="hand2")
        vl.pack(side="right"); vl.bind("<Button-1>", lambda e: self._show("Logs"))
        self._dash_recent = tk.Frame(ra, bg=P["panel"]); self._dash_recent.pack(fill="both", expand=True, padx=12)

    def _all_post_events(self):
        """API history + browser post history ek list mein: [(time, ok, title, sub)]"""
        ev = []
        try:
            for h in api_load().get("history", []):
                ev.append((h["time"], h["ok"], f"{h['kind'].title()} {'posted' if h['ok'] else 'failed'}",
                           f"{h['page']} · API"))
        except Exception:
            pass
        try:
            for pg, lst in all_page_history().items():
                for h in lst[-200:]:
                    ok = h.get("status") == "success"
                    ev.append((h.get("time", "")[:16], ok, f"Post {'published' if ok else 'failed'}",
                               f"{pg} · {h.get('video', '')}" + ("" if ok else f" · {h.get('issue', '')}")))
        except Exception:
            pass
        ev.sort(key=lambda x: str(x[0]), reverse=True)
        return ev

    def _dash_refresh(self):
        P = PAL
        try:
            accs = load_accounts()
            accs = [a for a in accs if not a.get("empty")]          # khaali PRO lines ID nahi
            live = sum(1 for a in accs if str(self.api_status_map.get(a["id"], "") or a.get("status", "")).lower().startswith("live"))
            pages = sum(1 for a in accs for p in (a.get("pages") or []) if p.get("enabled"))
            api_on = sum(1 for p in api_load()["pages"].values() if p.get("enabled"))
            today = time.strftime("%Y-%m-%d")
            ev = self._all_post_events()
            ok_t = sum(1 for e in ev if str(e[0]).startswith(today) and e[1])
            bad_t = sum(1 for e in ev if str(e[0]).startswith(today) and not e[1])
            for k, v in (("acc", len(accs)), ("live", live), ("pages", pages), ("api", api_on),
                         ("today", ok_t), ("fail", bad_t)):
                self._dash_vals[k].config(text=f"{v:02d}")
            for w in self._dash_recent.winfo_children():
                w.destroy()
            if not ev:
                tk.Label(self._dash_recent, text="No activity yet.", bg=P["panel"], fg=P["muted"]).pack(anchor="w", pady=8)
            for t, ok, title, sub in ev[:7]:
                r = tk.Frame(self._dash_recent, bg=P["panel"]); r.pack(fill="x", pady=3)
                tk.Label(r, text="✔" if ok else "✖", bg=P["panel"], fg=P["ok"] if ok else P["bad"],
                         font=("Segoe UI", 12, "bold")).pack(side="left", padx=(4, 10))
                tx = tk.Frame(r, bg=P["panel"]); tx.pack(side="left", fill="x", expand=True)
                tk.Label(tx, text=title, bg=P["panel"], fg=P["text"], font=("Segoe UI", 10, "bold")).pack(anchor="w")
                tk.Label(tx, text=sub, bg=P["panel"], fg=P["muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w")
                tk.Label(r, text=str(t)[-5:], bg=P["panel"], fg=P["muted"], font=("Segoe UI", 9, "bold")).pack(side="right")
        except Exception as e:
            self.log_q.put(f"dashboard: {e}")

    # ---------- Proxy Management ----------
    def _build_proxy_page(self):
        f = self.pages["Proxy"]
        top = ttk.Frame(f); top.pack(fill="x", padx=20, pady=6)
        ttk.Label(top, text=T("Add proxies (one per line: host:port or host:port:user:pass or http://user:pass@host:port)",
                              "Proxies daalo (har line mein: host:port ya host:port:user:pass)"),
                  style="Muted.TLabel").pack(anchor="w")
        self.px_text = tk.Text(top, height=3, font=("Consolas", 11), relief="flat")
        self.px_text.pack(fill="x", pady=4)
        bb = ttk.Frame(top); bb.pack(fill="x")
        ttk.Button(bb, text=T("Add to pool", "Pool mein daalo"), command=self._proxy_add).pack(side="left")
        ttk.Button(bb, text=T("Check selected", "Selected check"), command=lambda: self._proxy_check(True)).pack(side="left", padx=4)
        ttk.Button(bb, text=T("Check all", "Sab check"), command=lambda: self._proxy_check(False)).pack(side="left")
        ttk.Button(bb, text=T("Assign to ticked IDs (1 each)", "Tick IDs ko do (1-1)"), style="Accent.TButton",
                   command=self._proxy_assign).pack(side="left", padx=4)
        ttk.Button(bb, text=T("Remove selected", "Selected hatao"), command=self._proxy_remove).pack(side="left")
        cols = ("proxy", "type", "status", "lat", "ip", "used")
        # ---- VPN tunnels (Surfshark WireGuard) ----
        wg = ttk.LabelFrame(f, text=T("VPN TUNNELS — Surfshark / WireGuard (different IP for every browser)",
                                      "VPN TUNNELS — Surfshark / WireGuard (har browser ka alag IP)"))
        wg.pack(fill="x", padx=20, pady=(4, 6))
        wb = ttk.Frame(wg); wb.pack(fill="x", padx=6, pady=4)
        ttk.Button(wb, text=T("Import .conf files", ".conf files daalo"), command=self._wg_import).pack(side="left")
        ttk.Button(wb, text=T("Check tunnels (IP/city)", "Tunnels check (IP/city)"), command=self._wg_check).pack(side="left", padx=4)
        ttk.Button(wb, text=T("Assign tunnels to ticked IDs", "Tick IDs ko tunnels do"), style="Accent.TButton",
                   command=self._wg_assign).pack(side="left")
        ttk.Button(wb, text=T("Selected tunnel → ticked IDs", "Chuna tunnel → tick IDs"),
                   command=lambda: self._wg_give(None)).pack(side="left", padx=4)
        ttk.Button(wb, text=T("Remove selected", "Selected hatao"), command=self._wg_remove).pack(side="left", padx=4)
        ttk.Button(wb, text=T("How to get Surfshark files?", "Surfshark files kaise?"),
                   command=lambda: messagebox.showinfo("Surfshark", WG_HELP)).pack(side="left")
        self.wg_tree = ttk.Treeview(wg, columns=("name", "ep", "port", "ip", "used"), show="headings", height=4)
        for c, t_, w in (("name", "Tunnel", 180), ("ep", "Server", 260), ("port", "Local port", 100),
                         ("ip", "IP / City", 280), ("used", "Used by", 260)):
            self.wg_tree.heading(c, text=t_); self.wg_tree.column(c, width=w, anchor="w")
        self.wg_tree.pack(fill="x", padx=6, pady=4)

        def _wg_menu(e):
            iid = self.wg_tree.identify_row(e.y)
            if not iid:
                return
            self.wg_tree.selection_set(iid)
            m = tk.Menu(self, tearoff=0)
            m.add_command(label="🔄  " + T(f"Reconnect '{iid}' (same server)", f"'{iid}' dobara jodo (wahi server)"),
                          command=lambda: self._wg_reconnect(iid))
            m.add_command(label="➡  " + T("Move its IDs to working tunnels", "Is ki IDs chalte tunnels par bhejo"),
                          command=lambda: self._wg_move_ids(iid))
            m.add_separator()
            m.add_command(label=T(f"Give '{iid}' to ticked IDs", f"'{iid}' tick IDs ko do"), command=lambda: self._wg_give(iid))
            accs = [a for a in load_accounts() if not a.get("empty")]
            sm = tk.Menu(m, tearoff=0)
            for a in accs[:60]:
                cur = str(a.get("proxy", ""))[3:] if str(a.get("proxy", "")).lower().startswith("wg:") else ""
                sm.add_command(label=f"{prof_disp(a.get('profile'))}  {a['name']}" + (f"   (now: {cur})" if cur else ""),
                               command=lambda a=a: self._wg_give(iid, [a]))
            m.add_cascade(label=T("Give to one ID…", "Ek ID ko do…"), menu=sm)
            try:
                m.tk_popup(e.x_root, e.y_root)
            finally:
                m.grab_release()
        self.wg_tree.bind("<Button-3>", _wg_menu)
        self.wg_tree.bind("<Control-a>", lambda e: (self.wg_tree.selection_set(self.wg_tree.get_children()), "break")[1])
        self.wg_tree.bind("<Control-A>", lambda e: (self.wg_tree.selection_set(self.wg_tree.get_children()), "break")[1])
        self.px_tree = ttk.Treeview(f, columns=cols, show="headings", height=8)
        for c, t, w in (("proxy", "Proxy", 300), ("type", "Protocol", 90), ("status", "Status", 110),
                        ("lat", "Latency", 90), ("ip", "IP / Country", 200), ("used", "Used by", 260)):
            self.px_tree.heading(c, text=t); self.px_tree.column(c, width=w, anchor="w")
        self.px_tree.pack(fill="both", expand=True, padx=20, pady=8)
        self.px_tree.bind("<Control-a>", lambda e: (self.px_tree.selection_set(self.px_tree.get_children()), "break")[1])

    def _proxy_pool(self):
        s = load_settings()
        pool = s.get("proxy_pool", [])
        for a in load_accounts():
            if a.get("proxy") and not a["proxy"].lower().startswith("wg:") and a["proxy"] not in [p["proxy"] for p in pool]:
                pool.append({"proxy": a["proxy"]})
        return pool

    def _wg_refresh(self):
        if not hasattr(self, "_wg_status"):           # pichla IP/City (app band/update ke baad bhi)
            self._wg_status = dict(load_settings().get("wg_status") or {})
        try:
            keep = {k: v for k, v in self._wg_status.items() if v and "…" not in str(v)}
            if keep != (load_settings().get("wg_status") or {}):
                save_settings({"wg_status": keep})
        except Exception:
            pass
        used = {}
        for a in load_accounts():
            if str(a.get("proxy", "")).lower().startswith("wg:"):     # chhoti screen: sirf PRO number
                used.setdefault(a["proxy"][3:], []).append(prof_disp(a.get("profile", "")) or a.get("name", ""))
        st = getattr(self, "_wg_status", {})
        self.wg_tree.delete(*self.wg_tree.get_children())
        for t_ in wg_list():
            self.wg_tree.insert("", "end", iid=t_["name"], values=(t_["name"], t_.get("endpoint", ""), t_["port"],
                                st.get(t_["name"], "-"),
                                (f"{len(used[t_['name']])} ID: " + ", ".join(sorted(used[t_["name"]]))) if used.get(t_["name"]) else "-"))

    def _wg_import(self):
        paths = filedialog.askopenfilenames(title="WireGuard .conf", filetypes=[("WireGuard (.conf / WhatsApp .txt)", "*.conf *.txt"), ("All", "*.*")])
        if paths:
            n = wg_import_files(paths)
            self.log_q.put(T(f"[VPN] {n} tunnel(s) added.", f"[VPN] {n} tunnel add hue."))
            self._wg_refresh()

    def _wg_check(self):
        if not hasattr(self, "_wg_status"):
            self._wg_status = dict(load_settings().get("wg_status") or {})
        names = list(self.wg_tree.selection()) or [t_["name"] for t_ in wg_list()]

        def work():
            for n in names:
                self._wg_status[n] = T("checking…", "check ho raha…"); self.after(0, self._wg_refresh)
                for attempt in range(2):
                    try:
                        port = (wg_ensure if attempt == 0 else wg_restart)(n, lambda m: self.log_q.put(m))
                        j = socks_ipinfo(port, timeout=25 if attempt == 0 else 35)
                        self._wg_status[n] = f"{j.get('query')} · {j.get('city')}, {j.get('countryCode')}  ({time.strftime('%m-%d %H:%M')})"
                        break
                    except Exception as e:
                        self._wg_status[n] = f"✖ {str(e)[:60]}"        # pehli dafa fail -> dobara jod kar ek aur koshish
                self.after(0, self._wg_refresh)
            self.log_q.put(T("[VPN] Tunnel check finished.", "[VPN] Tunnel check khatam."))
        threading.Thread(target=work, daemon=True).start()

    def _wg_assign(self):
        accs = self.acc_table.checked_accounts()
        tl = [t_["name"] for t_ in wg_list()]
        if not accs or not tl:
            messagebox.showwarning("VPN", T("Tick IDs in Accounts and import tunnels first.",
                                            "Pehle Accounts mein IDs tick karein aur tunnels daalein."))
            return
        st = getattr(self, "_wg_status", {}) or {}
        bad = {n for n in tl if str(st.get(n, "")).startswith("✖")}
        good = [n for n in tl if n not in bad] or tl
        use = {n: 0 for n in good}
        for a0 in load_accounts():
            px = str(a0.get("proxy", "") or "")
            if px.lower().startswith("wg:") and px[3:] in use:
                use[px[3:]] += 1
        kept = moved = 0
        for a in accs:
            px = str(a.get("proxy", "") or "")
            cur = px[3:] if px.lower().startswith("wg:") else ""
            if cur and cur in use:
                kept += 1; continue                        # pehle se chalte tunnel par — wahin rahe (IP na badle)
            n = min(good, key=lambda x: (use[x], good.index(x)))
            if cur in use:
                use[cur] -= 1
            update_account(a["id"], proxy="wg:" + n, geo=None, ip_info=None)
            use[n] += 1; moved += 1
        self.log_q.put(T(f"[VPN] {kept} ID(s) kept their tunnel, {moved} got a tunnel.",
                         f"[VPN] {kept} IDs apne tunnel par rahin, {moved} ko tunnel mila."))
        if len(accs) > len(tl):
            messagebox.showinfo("VPN", T(f"{len(accs)} IDs but only {len(tl)} tunnels — some IDs share a tunnel (same IP). "
                                         "Import more locations for a unique IP each.",
                                         f"{len(accs)} IDs aur sirf {len(tl)} tunnels — kuch IDs ka IP same hoga. "
                                         "Har ID ka alag IP chahiye to aur locations ki files daalein."))
        self.log_q.put(T(f"[VPN] Tunnels assigned to {len(accs)} ID(s).", f"[VPN] {len(accs)} IDs ko tunnels mil gaye."))
        self._refresh_all_panels(); self._wg_refresh()

    def _wg_reconnect(self, name):
        if not hasattr(self, "_wg_status"):
            self._wg_status = dict(load_settings().get("wg_status") or {})
        self._wg_status[name] = T("reconnecting…", "dobara jud raha…"); self._wg_refresh()

        def work():
            try:
                port = wg_restart(name, lambda m: self.log_q.put(m))
                j = socks_ipinfo(port, timeout=25)
                self._wg_status[name] = f"{j.get('query')} · {j.get('city')}, {j.get('countryCode')}  ({time.strftime('%m-%d %H:%M')})"
                self.log_q.put(f"[VPN] {name}: {self._wg_status[name]}")
            except Exception as e:
                self._wg_status[name] = f"✖ {str(e)[:60]}"
                self.log_q.put(T(f"[VPN] {name} still not working: {e}", f"[VPN] {name} abhi bhi nahi chala: {e}"))
            self.after(0, self._wg_refresh)
        threading.Thread(target=work, daemon=True).start()

    def _wg_move_ids(self, name):
        st = getattr(self, "_wg_status", {}) or {}
        good = [t_["name"] for t_ in wg_list() if t_["name"] != name and not str(st.get(t_["name"], "")).startswith("✖")]
        accs = [a for a in load_accounts() if str(a.get("proxy", "")).lower() == "wg:" + name.lower()]
        if not accs or not good:
            messagebox.showinfo("VPN", T("Nothing to move (no IDs, or no working tunnel).",
                                         "Bhejne ko kuch nahi (IDs nahi, ya koi chalta tunnel nahi)."))
            return
        use = {n: 0 for n in good}
        for a0 in load_accounts():
            px = str(a0.get("proxy", "") or "")
            if px.lower().startswith("wg:") and px[3:] in use:
                use[px[3:]] += 1
        for a in accs:
            n = min(good, key=lambda x: (use[x], good.index(x)))
            update_account(a["id"], proxy="wg:" + n, geo=None, ip_info=None); use[n] += 1
            self.log_q.put(f"[VPN] {a['name']}: {name} → {n}")
        self._refresh_all_panels(); self._wg_refresh()

    def _wg_give(self, tunnel=None, accs=None):
        """Apni marzi: ek tunnel (city) chuni hui ID(s) ko — baaqi IDs ko nahi chhedta. tunnel='' = VPN hatao."""
        if tunnel is None:
            sel = list(getattr(self, "wg_tree", None).selection()) if getattr(self, "wg_tree", None) else []
            if not sel:
                messagebox.showwarning("VPN", T("Select a tunnel in the list first.", "Pehle list mein tunnel chunein."))
                return
            tunnel = sel[0]
        accs = accs if accs is not None else self.acc_table.checked_accounts()
        accs = [a for a in accs if not a.get("empty")]
        if not accs:
            messagebox.showwarning("VPN", T("Tick ID(s) in Accounts first.", "Pehle Accounts mein ID(s) tick karein."))
            return
        for a in accs:
            update_account(a["id"], proxy=("wg:" + tunnel) if tunnel else "", geo=None, ip_info=None)
        names = ", ".join(a["name"] for a in accs[:5]) + ("…" if len(accs) > 5 else "")
        self.log_q.put(T(f"[VPN] {names} → {tunnel or 'no VPN'}", f"[VPN] {names} → {tunnel or 'VPN hata diya'}"))
        self._refresh_all_panels()
        try:
            self._wg_refresh()
        except Exception:
            pass

    def _wg_remove(self):
        sel = set(self.wg_tree.selection())
        wg_save([t_ for t_ in wg_list() if t_["name"] not in sel])
        self._wg_refresh()

    def _proxy_refresh(self):
        self._wg_refresh()
        pool = self._proxy_pool()
        used = {}
        for a in load_accounts():
            if a.get("proxy"):
                used.setdefault(a["proxy"], []).append(a["name"])
        self.px_tree.delete(*self.px_tree.get_children())
        for i, p in enumerate(pool):
            pr = parse_proxy(p["proxy"]) or {}
            typ = (pr.get("server", "").split("://")[0] or "?").upper()
            st = p.get("status", "Unchecked")
            self.px_tree.insert("", "end", iid=str(i), values=(p["proxy"], typ, st,
                                f"{p['lat']} ms" if p.get("lat") else "-", p.get("ip", ""),
                                ", ".join(used.get(p["proxy"], [])) or "-"))

    def _proxy_save_pool(self, pool):
        save_settings({"proxy_pool": pool})

    def _proxy_add(self):
        pool = self._proxy_pool()
        have = {p["proxy"] for p in pool}
        n = 0
        for line in self.px_text.get("1.0", "end").splitlines():
            line = line.strip()
            if line and line not in have and parse_proxy(line):
                pool.append({"proxy": line}); have.add(line); n += 1
        self._proxy_save_pool(pool)
        self.px_text.delete("1.0", "end")
        self.log_q.put(T(f"[Proxy] {n} added.", f"[Proxy] {n} add hue."))
        self._proxy_refresh()

    def _proxy_check(self, only_sel):
        pool = self._proxy_pool()
        idx = [int(i) for i in self.px_tree.selection()] if only_sel else list(range(len(pool)))

        def work():
            for i in idx:
                ok, lat, info = check_proxy(pool[i]["proxy"])
                pool[i].update(status="Ready" if ok else ("Unknown" if ok is None else "Dead"),
                               lat=lat or None, ip=info)
                self._proxy_save_pool(pool)
                self.after(0, self._proxy_refresh)
            self.log_q.put(T("[Proxy] Check finished.", "[Proxy] Check khatam."))
        threading.Thread(target=work, daemon=True).start()

    def _proxy_assign(self):
        accs = self.acc_table.checked_accounts()
        pool = [p for p in self._proxy_pool() if p.get("status") != "Dead"]
        if not accs or not pool:
            messagebox.showwarning("Proxy", T("Tick IDs in Accounts and add proxies first.",
                                              "Pehle Accounts mein IDs tick karein aur proxies daalein."))
            return
        used = {a.get("proxy") for a in load_accounts() if a.get("proxy")}
        free = [p["proxy"] for p in pool if p["proxy"] not in used] or [p["proxy"] for p in pool]
        for k, a in enumerate(accs):
            update_account(a["id"], proxy=free[k % len(free)])
        self.log_q.put(T(f"[Proxy] Assigned to {len(accs)} ID(s).", f"[Proxy] {len(accs)} IDs ko de diye."))
        self._refresh_all_panels(); self._proxy_refresh()

    def _proxy_remove(self):
        pool = self._proxy_pool()
        sel = {int(i) for i in self.px_tree.selection()}
        self._proxy_save_pool([p for i, p in enumerate(pool) if i not in sel])
        self._proxy_refresh()

    # ---------- Logs ----------
    def _build_logs_page(self):
        f = self.pages["Logs"]
        nb = ttk.Notebook(f); nb.pack(fill="both", expand=True, padx=12, pady=6)
        lv = ttk.Frame(nb)
        nb.add(lv, text="  Logs Viewer  ")
        self._lv_views = []
        self._lv_checked = set()
        self._lg_err_top = False
        self._lv_build(lv, popup=False)
        self.lg_act = tk.Text(nb, font=("Consolas", 10), relief="flat")
        nb.add(self.lg_act, text="  Activity Log  ")
        self._lv_mtime = 0

        def _tick():
            try:
                m = os.path.getmtime(_plog_path()) if os.path.exists(_plog_path()) else 0
                if m != self._lv_mtime:
                    self._lv_mtime = m
                    vis = any(v.get("popup") for v in self._lv_views) or getattr(self, "_cur_page", "") == "Logs"
                    if vis:
                        self._logs_refresh()
            except Exception:
                pass
            self.after(4000, _tick)
        self.after(4000, _tick)

    # ---- Logs Viewer (Bob jaisa): run dropdown, checkbox, delete, export, folder, pop-out ----
    _LV_COLS = (("no", "No.", 5), ("acc", "ID", 4), ("t", "Timestamp", 19), ("page", "Account/Page", 20),
                ("ip", "IP Location", 14), ("act", "Activity", 13), ("st", "Status", 8), ("err", "Error", 24),
                ("posted", "Posted", 7), ("files", "Files", 6), ("mon", "Monetize", 14), ("reach", "Reach", 9),
                ("fol", "Followers", 9), ("eng", "Engage", 9), ("pst", "Page Status", 12))

    def _lv_style(self):
        try:
            st = ttk.Style()
            st.configure("LV.Treeview", rowheight=30, font=("Segoe UI", 11),
                         background="#262a36", fieldbackground="#262a36", foreground="#e8edf7", borderwidth=0)
            st.configure("LV.Treeview.Heading", font=("Segoe UI", 11, "bold"), background="#2b2e35",
                         foreground="#e8edf7", relief="flat", padding=(4, 8))
            st.map("LV.Treeview", background=[("selected", "#2d7de0")], foreground=[("selected", "white")])
        except Exception:
            pass

    def _lv_build(self, parent, popup=False, via=None):
        self._lv_style()
        v = {"popup": popup, "via": via}
        tb = tk.Frame(parent, bg="#23272f"); tb.pack(fill="x", padx=0, pady=0)
        v["q"] = tk.StringVar()
        ent = tk.Entry(tb, textvariable=v["q"], width=20, font=("Segoe UI", 12), bg="#e9edf5", fg="#555",
                       relief="flat", insertbackground="#222")
        ent.pack(side="left", padx=(10, 8), pady=10, ipady=5)
        ph = "Search ..."
        ent.insert(0, ph)

        def _fin(_e):
            if ent.get() == ph:
                ent.delete(0, "end"); ent.config(fg="#111")

        def _fout(_e):
            if not ent.get():
                ent.insert(0, ph); ent.config(fg="#555")
        ent.bind("<FocusIn>", _fin); ent.bind("<FocusOut>", _fout)
        v["ph"] = ph
        v["q"].trace_add("write", lambda *_: self._logs_refresh())
        v["batch"] = tk.StringVar(value="Latest run")
        cb = ttk.Combobox(tb, textvariable=v["batch"], width=27, state="readonly", font=("Segoe UI", 11))
        cb.pack(side="left", padx=4, pady=10, ipady=3)
        cb.bind("<<ComboboxSelected>>", lambda e: self._logs_refresh())
        _no_wheel(cb)
        v["batch_cb"] = cb

        def btn(txt, cmd, bg="#2d7de0", tip=None):
            b = tk.Button(tb, text=txt, command=cmd, bg=bg, fg="white", activebackground="#1f5fb0",
                          activeforeground="white", relief="flat", font=("Segoe UI", 12, "bold"),
                          padx=10, pady=3, cursor="hand2")
            return b
        btn("🗑", lambda: self._lv_delete(v)).pack(side="left", padx=(8, 3))
        btn("➦", lambda: self._lv_export(v)).pack(side="left", padx=3)
        btn("⟳", self._logs_refresh, bg="#3a4258").pack(side="left", padx=3)
        if not popup:
            btn("⇱", self._lv_popout, bg="#3a4258").pack(side="right", padx=(3, 10))
            btn("Pages", self._page_manager, bg="#18a058").pack(side="right", padx=3)
        btn("📁 Logs Folder", self._lv_folder).pack(side="right", padx=(3, 10 if popup else 3))
        v["count"] = tk.Label(tb, text="", bg="#23272f", fg="#9fb0cc", font=("Segoe UI", 10))
        v["count"].pack(side="left", padx=10)

        cols = [(c, t) for c, t, _w in self._LV_COLS]

        def _chk(sel):
            self._lv_checked = set(sel)
            for vv in self._lv_views:
                try:
                    vv["tv"].checked = self._lv_checked
                except Exception:
                    pass
        tv = LVTable(parent, cols, on_check=_chk,
                     on_double=lambda row, *a: self._page_detail(row[1][3]) if len(row[1]) > 3 else None,
                     font_size=12, on_sort=lambda k: (v.__setitem__("sort", k), self._logs_refresh()),
                     on_menu=lambda row, e: self._lv_menu(v, row, e))
        tv.checked = self._lv_checked
        tv.pack(fill="both", expand=True)
        tv.bind("<Configure>", lambda e, t=tv: _debounce(t, lambda: t.set_rows(t.rows)) if t.rows else None)
        v["tv"] = tv
        self._lv_views.append(v)
        if not popup:
            self.lg_posts = tv
        return v

    def _lv_fit(self, tv, shown):
        """Har column ki chaurai us ke text ke mutabiq (Bob jaisa — kuch kata hua na ho)."""
        try:
            import tkinter.font as tkfont
            fb = tkfont.Font(family="Segoe UI", size=11, weight="bold")
            fn = tkfont.Font(family="Segoe UI", size=11)
            caps = {"err": 420, "page": 300, "mon": 220, "pst": 200, "ip": 200}
            for ci, (c, t, _w) in enumerate(self._LV_COLS):
                w = fb.measure(t) + 28
                for k, (_e, vals) in enumerate(shown[:300]):
                    txt = str(k + 1) if c == "no" else str(vals[ci - 1])
                    w = max(w, fn.measure(txt) + 24)
                tv.column(c, width=min(w, caps.get(c, 260)))
        except Exception:
            pass

    def _lv_popout(self):
        for v in list(self._lv_views):
            if v.get("popup") and v.get("win") and v["win"].winfo_exists():
                v["win"].deiconify(); v["win"].lift(); return
        w = tk.Toplevel(self)
        w.title("Logs Viewer")
        w.configure(bg="#2b2e35")
        try:
            w.geometry(f"{min(1600, self.winfo_screenwidth() - 80)}x{min(800, self.winfo_screenheight() - 120)}+40+40")
        except Exception:
            pass
        hdr = tk.Label(w, text="  📊  Logs Viewer", bg="#16497a", fg="#ffd34d", font=("Segoe UI", 16, "bold"), anchor="w")
        hdr.pack(fill="x", ipady=8)
        v = self._lv_build(w, popup=True)
        v["win"] = w

        def _close():
            try:
                self._lv_views.remove(v)
            except ValueError:
                pass
            w.destroy()
        w.protocol("WM_DELETE_WINDOW", _close)
        self._logs_refresh()

    def _lv_folder(self):
        d = os.path.join(DATA_DIR, "logs")
        os.makedirs(d, exist_ok=True)
        try:
            os.startfile(d)
        except Exception as e:
            messagebox.showinfo("Logs", d + "\n" + str(e))

    def _lv_shown_rows(self, v):
        return getattr(self, "_lv_rows_cache", {}).get(id(v), [])

    def _lv_export(self, v):
        rows = self._lv_shown_rows(v)
        if not rows:
            messagebox.showinfo("Logs", T("Nothing to export.", "Export ke liye kuch nahi.")); return
        d = os.path.join(DATA_DIR, "logs"); os.makedirs(d, exist_ok=True)
        b = v["batch"].get().replace(" ", "_") or "logs"
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(parent=v.get("win") or self, initialdir=d, initialfile=f"{b}.csv",
                                            defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        import csv
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            wr = csv.writer(fh)
            wr.writerow([t for _, t, _ in self._LV_COLS])
            for i, (_e, vals) in enumerate(rows, 1):
                wr.writerow([i] + list(vals))
        self.log_q.put(T(f"[Logs] Exported {len(rows)} rows → {path}", f"[Logs] {len(rows)} lines export → {path}"))
        try:
            os.startfile(os.path.dirname(path))
        except Exception:
            pass

    def _lv_delete(self, v):
        lst = post_log_load()
        if v.get("via"):
            other = [e for e in lst if e.get("via") != v["via"]]
            lst = [e for e in lst if e.get("via") == v["via"]]
        else:
            other = []
        if self._lv_checked:
            ids = set(self._lv_checked)
            if not messagebox.askyesno("Logs", T(f"Delete {len(ids)} ticked row(s)?", f"{len(ids)} tick lines delete karein?"),
                                       parent=v.get("win") or self):
                return
            keep = [e for e in lst if self._lv_key(e) not in ids]
            self._lv_checked.clear()
        else:
            b = self._lv_cur_batch(v, lst)
            if b == "__all__":
                if not messagebox.askyesno("Logs", T("Delete ALL logs?", "SAARE logs delete karein?"), parent=v.get("win") or self):
                    return
                keep = []
            else:
                if not messagebox.askyesno("Logs", T(f"Delete run {b}?", f"Run {b} delete karein?"), parent=v.get("win") or self):
                    return
                keep = [e for e in lst if (e.get("batch") or "") != b]
        with _PLOG_LOCK:
            json.dump(keep + other, open(_plog_path(), "w", encoding="utf-8"))
        self._logs_refresh()

    @staticmethod
    def _lv_key(e):
        return e.get("id") or f"{e.get('t')}|{e.get('acc')}|{e.get('page')}|{e.get('via')}"

    @staticmethod
    def _lv_batches(lst):
        seen, out = set(), []
        for e in sorted(lst, key=lambda x: x.get("t", ""), reverse=True):
            b = e.get("batch") or ""
            if b and b not in seen:
                seen.add(b); out.append(b)
        return out

    def _lv_cur_batch(self, v, lst):
        sel = v["batch"].get()
        if sel in ("All runs", ""):
            return "__all__"
        if sel == "Latest run":
            bs = self._lv_batches(lst)
            if not bs:
                return "__all__"
            par = next((x.get("parent") for x in lst if x.get("batch") == bs[0] and x.get("parent")), "")
            return par or bs[0]            # Run again ho to us ka asal run (patti ke saath)
        return sel

    @staticmethod
    def _lv_vals(e, ps):
        via = e.get("via", "")
        act = e.get("activity") or ("Post (API)" if via == "API" else "Post")

        def f(k):
            x = ps.get(k, "")
            return f"{int(x):,}" if str(x).isdigit() else (x if x not in (None,) else "")
        return [e.get("acc", ""), e.get("t", ""), e.get("page", ""), e.get("ip", ""), act,
                "OK" if e.get("ok") else "FAIL", e.get("err", ""), e.get("posted", ""), e.get("files", ""),
                ps.get("monetization", ""), f("reach"), f("followers"), f("engage"), ps.get("status", "")]

    def _lv_entry_acc(self, e):
        a = get_account(e.get("acc_id")) if e.get("acc_id") else None
        if not a and str(e.get("acc", "")).isdigit():
            accs = load_accounts(); i = int(e["acc"]) - 1
            if 0 <= i < len(accs):
                a = accs[i]
        return a

    def _lv_menu(self, v, row, ev):
        lst = post_log_load()
        by_key = {self._lv_key(x): x for x in lst}
        e = by_key.get(row[0])
        if not e:
            return
        tv = v["tv"]
        F = ("Segoe UI", 11)
        m = tk.Menu(tv, tearoff=0, font=F, bg="#ffffff", fg="#111111", activebackground="#2d7de0", activeforeground="white")

        def sel(on):
            (self._lv_checked.add if on else self._lv_checked.discard)(row[0]); self._logs_refresh()

        def sel_fail(on):
            for k, _vals, tag, *_ in tv.rows:
                if tag == "fail":
                    (self._lv_checked.add if on else self._lv_checked.discard)(k)
            self._logs_refresh()

        def picked():
            ks = self._lv_checked if (self._lv_checked and row[0] in self._lv_checked) else {row[0]}
            return [by_key[k] for k in ks if k in by_key]
        m.add_command(label="✔  Select", command=lambda: sel(True))
        m.add_command(label="☐  Unselect", command=lambda: sel(False))
        m.add_command(label="✔✔  " + T("Select all FAIL rows", "Saari FAIL rows select"), command=lambda: sel_fail(True))
        m.add_command(label="☐☐  " + T("Unselect all", "Sab unselect"), command=lambda: (self._lv_checked.clear(), self._logs_refresh()))
        m.add_separator()

        def open_br():
            a = self._lv_entry_acc(e)
            if not a:
                messagebox.showwarning("Logs", T("ID not found.", "ID nahi mili.")); return
            url = next((p.get("url") for p in (a.get("pages") or []) if p.get("name") == e.get("page") and p.get("url")), None)
            self._open_browser_for(a, url=url)
        m.add_command(label="🌐  " + T("Open browser (this page's ID)", "Browser kholo (is page ki ID)"), command=open_br)
        m.add_command(label="▶  " + T("Run again (post now)", "Run again (dobara post)"), command=lambda: self._lv_run_again(picked()))
        m.add_separator()
        m.add_command(label="📄  " + T("Page details", "Page details"), command=lambda: self._page_detail(e.get("page", "")))
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    def _lv_run_again(self, entries):
        """Chuni hui rows ke pages par dobara posting — naya run, pehle wale run ke neeche alag patti mein."""
        only, accs = {}, {}
        parent = ""
        for e in entries:
            a = self._lv_entry_acc(e)
            if not a or not e.get("page"):
                continue
            only.setdefault(a["id"], set()).add(e["page"]); accs[a["id"]] = a
            parent = parent or (e.get("parent") or e.get("batch") or "")
        if not accs:
            messagebox.showwarning("Logs", T("Nothing to run (ID not found).", "Chalane ko kuch nahi (ID nahi mili)."))
            return
        if not messagebox.askyesno("Run again", T(f"Post again on {sum(len(x) for x in only.values())} page(s)?",
                                                  f"{sum(len(x) for x in only.values())} page(s) par dobara post karein?")):
            return
        self._start_post_batch(list(accs.values()), only_pages=only, parent_batch=parent)
        self._logs_refresh()

    def _logs_toggle_err(self):
        self._lg_err_top = not self._lg_err_top
        self._logs_refresh()

    def _logs_clear(self):
        if messagebox.askyesno("Logs", T("Clear the Logs Viewer list?", "Logs Viewer ki list saaf karein?")):
            with _PLOG_LOCK:
                json.dump([], open(_plog_path(), "w", encoding="utf-8"))
            self._logs_refresh()

    def _logs_refresh(self):
        lst_all = post_log_load()
        stats = page_stats_load()
        if not hasattr(self, "_lv_rows_cache"):
            self._lv_rows_cache = {}
        for v in list(getattr(self, "_lv_views", [])):
            try:
                tv = v["tv"]
                if not tv.winfo_exists():
                    continue
            except Exception:
                continue
            lst = [e for e in lst_all if not v.get("via") or e.get("via") == v["via"]]
            batches = self._lv_batches(lst)
            try:
                v["batch_cb"].config(values=["Latest run", "All runs"] + batches)
            except Exception:
                pass
            b = self._lv_cur_batch(v, lst)
            q = v["q"].get().strip().lower()
            if q == v["ph"].lower():
                q = ""
            rows = []
            for e in lst:
                if b != "__all__" and (e.get("batch") or "") != b:
                    continue
                ps = stats.get(e.get("page", ""), {})
                vals = self._lv_vals(e, ps)
                if q and q not in " ".join(str(x) for x in vals).lower():
                    continue
                rows.append((e, ps, vals))
            rows.sort(key=lambda r: r[0].get("start") or r[0].get("t", ""))   # run ki tarteeb, pehla page upar
            if b == "__all__":
                rows.sort(key=lambda r: r[0].get("t", ""), reverse=True)
            sk = v.get("sort")
            if sk:
                ci = [c for c, _t, _w in self._LV_COLS].index(sk) - 1      # vals mein index (No. nahi)

                def num(x):
                    try:
                        return float(str(x).split("|")[0].replace(",", "") or 0)
                    except Exception:
                        return -1
                bad = ("", "No", "Unknown", "Not eligible")
                if sk in ("reach", "fol", "eng", "files", "posted"):
                    rows.sort(key=lambda r: num(r[2][ci]), reverse=True)
                elif sk == "err":
                    rows.sort(key=lambda r: 0 if (r[2][ci] or not r[0].get("ok")) else 1)
                elif sk == "mon":
                    rows.sort(key=lambda r: 0 if str(r[2][ci]) not in bad else 1)
                elif sk == "st":
                    rows.sort(key=lambda r: 0 if r[0].get("ok") else 1)
                elif sk == "pst":
                    rows.sort(key=lambda r: 0 if str(r[2][ci]) not in ("", "Good", "Unknown", "OK") else 1)
                elif sk != "no":
                    rows.sort(key=lambda r: str(r[2][ci]).lower())
            # Run again wale (child) runs — alag patti ke neeche
            kids = []
            if b != "__all__" and not sk:
                for cb in sorted({x.get("batch") for x in lst if x.get("parent") == b and x.get("batch")}):
                    kr = [x for x in lst if x.get("batch") == cb]
                    kr.sort(key=lambda x: x.get("start") or x.get("t", ""))
                    kids.append((cb, kr))
            shown, trows = [], []
            n = 0

            def add_row(e, ps, vals):
                nonlocal n
                n += 1
                pst = str(ps.get("status") or "")
                bad_st = pst and pst not in ("Good", "Unknown", "OK")
                tag = "ok"
                if not e.get("ok"):
                    tag = "fail"
                elif ps.get("monetization") and ps.get("monetization") not in ("No", "Unknown", "Not eligible"):
                    tag = "mon"
                cellfg = {13: "#ffb020"} if bad_st and tag != "fail" else ({13: "#ffe0a0"} if bad_st else {})
                if pst == "Good":
                    cellfg = {13: "#7dff9a"} if tag == "ok" else {}
                try:
                    if str(vals[8]).isdigit() and int(vals[8]) < (self._iv(load_settings().get("low_min", 3)) or 3):
                        cellfg = dict(cellfg); cellfg[8] = "#ffb020"      # Files kam (low content)
                except Exception:
                    pass
                trows.append((self._lv_key(e), [n] + list(vals), tag, {k + 1: c for k, c in cellfg.items()}))
                shown.append((e, vals))
            for e, ps, vals in rows[:3000]:
                add_row(e, ps, vals)
            for cb, kr in kids:
                tm = cb[2:].split("-")
                lab = f"— Run again  {tm[3]}:{tm[4]}:{tm[5]}  —" if len(tm) >= 6 else "— Run again —"
                trows.append(("sep|" + cb, [lab] + [""] * 14, "sep"))
                for e in kr:
                    ps = stats.get(e.get("page", ""), {})
                    add_row(e, ps, self._lv_vals(e, ps))
            tv.checked = self._lv_checked
            tv.set_rows(trows)
            self._lv_rows_cache[id(v)] = shown
            n_ok = sum(1 for e, _ in shown if e.get("ok"))
            try:
                v["count"].config(text=f"{len(shown)} rows  ·  ✔ {n_ok}  ✘ {len(shown) - n_ok}")
            except Exception:
                pass
        try:
            self.lg_act.delete("1.0", "end")
            self.lg_act.insert("end", "\n".join(self.log_buffer[-300:]))
        except Exception:
            pass

    # ---------- PAGE MANAGER (Bob Prime jaisa) ----------
    def _pm_rows(self):
        import re as _re
        stats = page_stats_load()
        rows, seen = [], set()
        accs = load_accounts()
        api_pages = api_load().get("pages", {})
        owner_of = {}
        for pid, p in api_pages.items():
            owner_of[p.get("name", "")] = (pid, p.get("owner", ""))
        for i, a in enumerate(accs, 1):
            for p in a.get("pages") or []:
                nm = p.get("name", "")
                if not nm or nm in seen:
                    continue
                seen.add(nm)
                m = _re.search(r"id=(\d+)", p.get("url", ""))
                pid = (stats.get(nm, {}).get("page_id") or (m.group(1) if m else "") or owner_of.get(nm, ("", ""))[0])
                rows.append({"no": i, "acc_id": a["id"], "name": nm, "pid": pid, "group": a.get("group", ""),
                             "st": stats.get(nm, {})})
        for pid, p in api_pages.items():
            nm = p.get("name", "")
            if not nm or nm in seen:
                continue
            seen.add(nm)
            ow = p.get("owner", "")
            no = next((i for i, a in enumerate(accs, 1) if a["id"] == ow), "")
            grp = next((a.get("group", "") for a in accs if a["id"] == ow), "")
            rows.append({"no": no, "acc_id": ow, "name": nm, "pid": pid, "group": grp, "st": stats.get(nm, {})})
        return rows

    def _page_manager(self):
        w = tk.Toplevel(self); w.title("Page Manager"); w.configure(bg=PAL["bg"]); w.transient(self)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        ww, wh = min(1500, int(sw * 0.85)), min(800, int(sh * 0.85))
        w.geometry(f"{ww}x{wh}+{max(0, (sw - ww) // 2)}+{max(0, (sh - wh) // 4)}")
        hdr = tk.Frame(w, bg="#0d2a4f"); hdr.pack(fill="x")
        tk.Label(hdr, text="  Page Manager", bg="#0d2a4f", fg="#ffd34d", font=("Segoe UI", 16, "bold")).pack(side="left", pady=8)
        tb = ttk.Frame(w); tb.pack(fill="x", padx=8, pady=6)
        sort_v = tk.StringVar(value="Sort by ID"); grp_v = tk.StringVar(value="All Groups"); q_v = tk.StringVar()
        ttk.Combobox(tb, textvariable=sort_v, state="readonly", width=16,
                     values=["Sort by ID", "Sort by Name", "Sort by Followers", "Sort by Reach", "Sort by Posts"]).pack(side="left")
        groups = sorted({a.get("group", "") for a in load_accounts() if a.get("group")})
        ttk.Combobox(tb, textvariable=grp_v, state="readonly", width=16, values=["All Groups"] + groups).pack(side="left", padx=6)
        ttk.Entry(tb, textvariable=q_v, width=24).pack(side="left", padx=6)
        ttk.Label(tb, text="← search").pack(side="left")
        cols = (("no", "ID", 4), ("name", "Page Name", 16), ("pid", "Page ID", 11), ("fol", "Followers", 6),
                ("mon", "Monetization", 10), ("reach", "Reach", 6), ("st", "Status", 13), ("upd", "Last Update", 9),
                ("grp", "Group", 8), ("posts", "Posts", 5))
        tf = ttk.Frame(w); tf.pack(fill="both", expand=True, padx=8, pady=4)
        tv = ttk.Treeview(tf, columns=[c for c, _, _ in cols], show="headings", selectmode="extended")
        for c, t, wd in cols:
            tv.heading(c, text=t)
            tv.column(c, width=wd * 12, minwidth=36, anchor=("center" if c in ("no", "fol", "reach", "posts", "upd") else "w"),
                      stretch=False)
        fit_tree_columns(tv, {c: wd for c, _, wd in cols},
                         {"no": 3, "name": 18, "pid": 15, "fol": 5, "mon": 10, "reach": 5, "st": 12, "upd": 10,
                          "grp": 6, "posts": 4})
        ys = ttk.Scrollbar(tf, orient="vertical", command=tv.yview); tv.configure(yscrollcommand=ys.set)
        tv.pack(side="left", fill="both", expand=True); ys.pack(side="right", fill="y")
        tv.tag_configure("mon", background="#0f7a3a", foreground="white")
        tv.tag_configure("issue", background="#7a6a00", foreground="white")
        info = ttk.Label(w, text="", style="Muted.TLabel"); info.pack(anchor="w", padx=10)

        def num(v):
            try:
                return float(v)
            except Exception:
                return -1

        def draw(*_):
            rows = self._pm_rows()
            if grp_v.get() not in ("", "All Groups"):
                rows = [r for r in rows if r["group"] == grp_v.get()]
            q = q_v.get().strip().lower()
            if q:
                rows = [r for r in rows if q in (r["name"] + " " + str(r["pid"])).lower()]
            sk = sort_v.get()
            if sk == "Sort by Name":
                rows.sort(key=lambda r: r["name"].lower())
            elif sk == "Sort by Followers":
                rows.sort(key=lambda r: -num(r["st"].get("followers")))
            elif sk == "Sort by Reach":
                rows.sort(key=lambda r: -num(r["st"].get("reach")))
            elif sk == "Sort by Posts":
                rows.sort(key=lambda r: -num(r["st"].get("posts")))
            else:
                rows.sort(key=lambda r: (r["no"] if isinstance(r["no"], int) else 10 ** 6, r["name"].lower()))
            tv.delete(*tv.get_children())
            for k, r in enumerate(rows):
                st = r["st"]
                tag = ("issue",) if st.get("status") not in (None, "", "Good", "Unknown") else (("mon",) if st.get("monetization") else ())
                tv.insert("", "end", iid=f"r{k}", tags=tag, values=(
                    r["no"], r["name"], r["pid"],
                    short_num(st["followers"]) if st.get("followers") not in (None, "") else "",
                    st.get("monetization", ""),
                    f"{int(st['reach']):,}" if str(st.get("reach", "")).isdigit() else st.get("reach", ""),
                    st.get("status", ""), st.get("updated", ""), r["group"],
                    st.get("posts", "") if st.get("posts") is not None else ""))
            tv._rows = rows
            info.config(text=T(f"{len(rows)} page(s).  Followers / Reach / Posts come from the API.  "
                               f"Monetization + Status: tick IDs and press 'Check status (browser)'.",
                               f"{len(rows)} page.  Followers / Reach / Posts API se.  "
                               f"Monetization + Status: 'Check status (browser)' dabayein."))
        for v in (sort_v, grp_v, q_v):
            v.trace_add("write", draw)

        def refresh_api():
            pages = api_load().get("pages", {})
            if not pages:
                messagebox.showinfo("Pages", T("No API pages yet (API Pages → Fetch / CONNECT).",
                                               "Abhi koi API page nahi (API Pages → Fetch / CONNECT)."), parent=w)
                return
            self.log_q.put(T(f"[Pages] Updating {len(pages)} page(s) from API...", f"[Pages] {len(pages)} page API se update..."))

            def work():
                for pid, p in pages.items():
                    p = dict(p); p["id"] = pid
                    api_page_stats(pid, p)
                self.log_q.put(T("[Pages] Updated.", "[Pages] Update ho gaye."))
                try:
                    w.after(0, draw)
                except Exception:
                    pass
            threading.Thread(target=work, daemon=True).start()

        def check_browser():
            sel = [tv._rows[int(i[1:])] for i in tv.selection()] if getattr(tv, "_rows", None) else []
            ids = list(dict.fromkeys(r["acc_id"] for r in sel if r.get("acc_id")))
            if not ids:
                messagebox.showinfo("Pages", T("Select page rows (Ctrl+click), then press this button.",
                                               "Page rows chunein (Ctrl+click), phir ye button dabayein."), parent=w)
                return
            accs = [a for a in load_accounts() if a["id"] in ids]
            self._status_selected(False, accs)
        ttk.Button(tb, text=T("⟳ Refresh (API)", "⟳ Refresh (API)"), command=refresh_api).pack(side="right", padx=4)
        ttk.Button(tb, text=T("Check status (browser)", "Status check (browser)"), command=check_browser).pack(side="right", padx=4)
        tv.bind("<Double-1>", lambda e: (lambda r: r and self._page_detail(tv.set(r, "name")))(tv.identify_row(e.y)))
        draw()

    def _page_detail(self, name):
        if not name:
            return
        st = page_stats_load().get(name, {})
        lines = [f"{k}: {v}" for k, v in st.items()]
        hist = [e for e in post_log_load() if e.get("page") == name][:15]
        lines += ["", T("Last posts:", "Aakhri posts:")] + [
            f"{e['t']}  {'✔' if e.get('ok') else '✘'}  {e.get('posted', '')}  {e.get('err', '')}" for e in hist]
        messagebox.showinfo(name, "\n".join(lines) or name)


# ============================================================
# CONTENT SOURCES — page ke naam wale folders + TikTok creator se HD videos
# ============================================================
def _norm_name(s):
    import re as _re
    return _re.sub(r"[^a-z0-9]", "", (s or "").lower())


def media_root():
    return (load_settings().get("media_root") or "").strip()


def page_media_folder(page_name):
    """Page ka folder: (1) khud chuna hua mapping, (2) media root mein page ke naam wala folder."""
    mp = load_settings().get("page_folders", {})
    if page_name in mp and os.path.isdir(mp[page_name]):
        return mp[page_name]
    root = media_root()
    if root and os.path.isdir(root) and page_name:
        want = _norm_name(page_name)
        try:
            subs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
        except Exception:
            subs = []
        for d in subs:
            if _norm_name(d) == want:
                return os.path.join(root, d)
        for d in subs:                         # thora sa farq bhi chal jaye
            nd = _norm_name(d)
            if nd and (nd in want or want in nd):
                return os.path.join(root, d)
    return ""


def ensure_page_folder(page_name):
    """Page ka folder dhoondo — na ho to bana do aur yaad rakho (posting wahin se uthayegi)."""
    fo = page_media_folder(page_name)
    if fo:
        return fo
    root = media_root() or os.path.join(DATA_DIR, "media")
    fo = os.path.join(root, _safe_fname(page_name, 60) or "downloads")
    try:
        os.makedirs(fo, exist_ok=True)
        mp = dict(load_settings().get("page_folders", {}) or {})
        mp[page_name] = fo
        save_settings({"page_folders": mp})
    except Exception:
        pass
    return fo


CAPTIONS_FILE = "captions.txt"      # ek hi file: har line = video file naam <TAB> caption (tarteeb = post ki tarteeb)


def captions_load(folder):
    out = {}
    try:
        fp = os.path.join(folder, CAPTIONS_FILE)
        if os.path.isfile(fp):
            for ln in open(fp, encoding="utf-8", errors="ignore"):
                ln = ln.rstrip("\n")
                if "\t" in ln:
                    f_, c_ = ln.split("\t", 1)
                    out[f_] = c_.replace("\\n", "\n")
    except Exception:
        pass
    return out


def captions_save(folder, mp):
    try:
        with open(os.path.join(folder, CAPTIONS_FILE), "w", encoding="utf-8") as f:
            for k, v in mp.items():
                f.write(k + "\t" + (v or "").replace("\r", "").replace("\n", "\\n") + "\n")
    except Exception:
        pass


def captions_add(folder, fname, cap, front=False):
    mp = captions_load(folder)
    mp.pop(fname, None)
    if front:
        mp = dict([(fname, cap)] + list(mp.items()))
    else:
        mp[fname] = cap
    captions_save(folder, mp)


def captions_remove(folder, fname):
    mp = captions_load(folder)
    if fname in mp:
        cap = mp.pop(fname); captions_save(folder, mp); return cap
    return None


def page_files(page_name, kind):
    fo = page_media_folder(page_name)
    files = list_media_in_folder(fo, "photo" if kind == "photo" else "video") if fo else []
    order = list(captions_load(fo).keys()) if fo else []
    if order:
        pos = {n: i for i, n in enumerate(order)}
        files.sort(key=lambda p: (pos.get(os.path.basename(p), 10 ** 6), os.path.basename(p)))
    return files


def sidecar_caption(path):
    """Caption: video ki apni .txt (purana tareeqa) ya folder ki captions.txt. None = koi record nahi."""
    try:
        side = os.path.splitext(path)[0] + ".txt"
        if os.path.isfile(side):
            return open(side, encoding="utf-8", errors="ignore").read().strip()
        mp = captions_load(os.path.dirname(path))
        if os.path.basename(path) in mp:
            return mp[os.path.basename(path)]
    except Exception:
        pass
    return None


def clean_caption(text, max_tags=4):
    """Caption: text wahi, hashtags zyada se zyada max_tags (pehle wale)."""
    import re as _re
    text = text or ""
    tags = []
    for t in _re.findall(r"#[^\s#]+", text):
        if t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    body = _re.sub(r"#[^\s#]+", "", text)
    body = _re.sub(r"[ \t]+", " ", body).strip()
    return (body + ("\n\n" if body and tags else "") + " ".join(tags[:max_tags])).strip()


def clean_page_label(name):
    """Purani version ke ghalat page naam saaf: 'Profile picture for X' -> 'X'. Ad/Promote -> '' (hata do)."""
    import re as _re
    t = (name or "").split("\n")[0].strip()
    t = _re.sub(r"^(profile picture (for|of)\s+)", "", t, flags=_re.I)
    t = _re.sub(r"('s)?\s*profile picture$", "", t, flags=_re.I).strip(" ·•✓✔")
    if t.lower() in ("promote", "create ad", "boost", "boost post", "ad center", "see all", "posts", "create new page"):
        return ""
    return t


def migrate_profile_names():
    """P001 -> P01 (naam aur session folder dono)."""
    import re as _re
    try:
        profs = profiles_list()
        mp = {}
        for p in profs:
            m = _re.fullmatch(r"P0*(\d+)", p)
            if m and p != f"P{int(m.group(1)):02d}":
                mp[p] = f"P{int(m.group(1)):02d}"
        if not mp:
            return
        save_settings({"profiles": [mp.get(p, p) for p in profs]})
        accs = load_accounts()
        for a in accs:
            if a.get("profile") in mp:
                a["profile"] = mp[a["profile"]]
        save_accounts(accs)
        for o, n in mp.items():
            od = os.path.join(SESSIONS_DIR, "profile_" + o); nd = os.path.join(SESSIONS_DIR, "profile_" + n)
            if os.path.isdir(od) and not os.path.exists(nd):
                try:
                    os.rename(od, nd)
                except Exception:
                    pass
    except Exception:
        pass


def migrate_page_names():
    """Ek dafa: accounts ke pages, content sources aur page_folders ke naam saaf karo."""
    try:
        accs = load_accounts(); ch = False
        for a in accs:
            pg = a.get("pages") or []
            out = []
            for p in pg:
                u = (p.get("url") or "").lower()
                if any(b in u for b in ("ad_center", "adsmanager", "/promote", "boost")):
                    ch = True; continue
                nm = clean_page_label(p.get("name", ""))
                if not nm:
                    ch = True; continue
                if nm != p.get("name"):
                    p["name"] = nm; ch = True
                out.append(p)
            if ch:
                a["pages"] = out
        if ch:
            save_accounts(accs)
        st = load_settings()
        srcs = st.get("content_sources", []); ch2 = False
        for x in srcs:
            nm = clean_page_label(x.get("page", ""))
            if nm and nm != x.get("page"):
                x["page"] = nm; ch2 = True
        pf = st.get("page_folders", {}); npf = {}
        for k, v in pf.items():
            nk = clean_page_label(k) or k
            npf[nk] = v; ch2 = ch2 or nk != k
        if ch2:
            save_settings({"content_sources": srcs, "page_folders": npf})
    except Exception:
        pass


def sources_list():
    return load_settings().get("content_sources", [])


def sources_save(lst):
    save_settings({"content_sources": lst})


def _safe_fname(text, n=70):
    import re as _re
    t = _re.sub(r"#[^\s#]+", "", text or "")
    t = _re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", t)
    t = _re.sub(r"\s+", " ", t).strip(" .")
    return t[:n].strip() or "video"


def _tt_id(url):
    import re as _re
    m = _re.search(r"/video/(\d+)", url or "") or _re.search(r"(\d{15,})", url or "")
    return m.group(1) if m else ""


_FETCH_LOCK = threading.Lock()


def fetch_tiktok(src, log=print, stop=None):
    """TikTok creator se videos HD (bina watermark) page ke folder mein.
    Tarteeb: pehle sab se NAYI (upar wali) jo abhi nahi lagi, phir purani wahin se jahan ruke the.
    Koi video do dafa nahi. Har video ka naam = TikTok caption, saath .txt (caption + max 4 hashtags).
    'last_link' diya ho to us video tak (aur us se upar ki) sab 'ho chuki' maan li jati hain."""
    try:
        import yt_dlp
    except Exception:
        log(T("Installing video downloader (yt-dlp)...", "Video downloader (yt-dlp) install ho raha hai..."))
        subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp"], check=False, **_NOWIN)
        import yt_dlp
    page = src.get("page", "")
    folder = page_media_folder(page) or src.get("folder") or ""
    if not folder or not os.path.isdir(folder):
        folder = ensure_page_folder(page)
    max_n = int(src.get("max", 10) or 10)
    max_tags = int(src.get("max_tags", 4) or 4)
    done = list(src.get("done") or [])
    # purani version ki archive file bhi parh lo (phir hata do)
    old_arc = os.path.join(folder, ".downloaded.txt")
    if os.path.isfile(old_arc):
        try:
            for ln in open(old_arc, encoding="utf-8", errors="ignore"):
                p_ = ln.split()
                if len(p_) >= 2 and p_[1] not in done:
                    done.append(p_[1])
            os.remove(old_arc)
        except Exception:
            pass
    done_set = set(done)
    url = src.get("url", "")
    log(T(f"[Source] {page}: fetch started — reading creator's video list...",
          f"[Source] {page}: fetch shuru — creator ki video list parh rahe hain..."))
    t0 = time.time()

    def _imp(o):
        """TikTok asli Chrome jaisa request maangta hai (curl_cffi impersonate) — warna 'Unexpected response'."""
        try:
            from yt_dlp.networking.impersonate import ImpersonateTarget
            o["impersonate"] = ImpersonateTarget("chrome")
        except Exception:
            pass
        return o

    def list_ids_ytdlp(limit):
        o = _imp({"extract_flat": "in_playlist", "playlistend": limit, "quiet": True, "no_warnings": True,
                  "ignoreerrors": True, "skip_download": True, "socket_timeout": 25, "extractor_retries": 3})
        with yt_dlp.YoutubeDL(o) as y:
            inf = y.extract_info(url, download=False) or {}
        ents = inf.get("entries") or ([inf] if inf.get("id") else [])
        out = []
        for e in ents:
            if e and e.get("id"):
                out.append((str(e["id"]), e.get("url") or e.get("webpage_url") or
                            f"https://www.tiktok.com/@{(inf.get('uploader_id') or inf.get('uploader') or 'x')}/video/{e['id']}"))
        return out

    def list_ids_browser(limit):
        """yt-dlp list na de (TikTok rok de) -> asli Chrome mein profile khol kar videos ke links."""
        if not PLAYWRIGHT_OK:
            return []
        out, seen = [], set()
        log(T(f"[Source] {page}: TikTok refused the quick list — reading it in a browser instead...",
              f"[Source] {page}: TikTok ne list nahi di — browser se list parh rahe hain..."))
        try:
            with sync_playwright() as pw:
                br = None
                for ch in ("chrome", "msedge", None):
                    try:
                        kw = {"headless": False, "args": ["--window-position=-3000,0", "--window-size=1100,900",
                                                          "--mute-audio", "--disable-blink-features=AutomationControlled"]}
                        if ch:
                            kw["channel"] = ch
                        br = pw.chromium.launch(**kw); break
                    except Exception:
                        continue
                if not br:
                    return []
                pg = br.new_page()
                pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                time.sleep(5)
                still = 0
                for _ in range(max(3, limit // 12 + 2)):
                    hrefs = pg.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/video/"]'))
                                              .map(a => a.href)""") or []
                    n0 = len(out)
                    for h in hrefs:
                        vid = _tt_id(h)
                        if vid and vid not in seen:
                            seen.add(vid); out.append((vid, h.split("?")[0]))
                    if len(out) >= limit:
                        break
                    still = still + 1 if len(out) == n0 else 0
                    if still >= 3:
                        break
                    pg.mouse.wheel(0, 2500); time.sleep(2.2)
                br.close()
        except Exception as e:
            log(f"[Source] {page}: browser list: {str(e)[:120]}")
        return out[:limit]

    def list_ids(limit):
        """List — 2 koshishen yt-dlp, phir browser. Kabhi lamba atakna nahi."""
        try:
            r = list_ids_ytdlp(limit)
            if r:
                return r
        except Exception as e:
            log(f"[Source] {page}: list: {str(e)[:120]}")
        if stop and stop():
            return []
        return list_ids_browser(limit)      # foran browser (intezaar nahi)

    st = {"seq": int(src.get("seq", 0) or 0), "n": 0}

    def run_dl(todo, top_new):
        seq = st["seq"]; n_new = 0
        dl_opts = _imp({"format": "best[vcodec^=h264][ext=mp4]/best[ext=mp4]/best", "quiet": True, "no_warnings": True,
                        "noprogress": True, "retries": 3, "ignoreerrors": False, "extractor_retries": 3})
        failed = []
        def one_dl(k, vid, vurl):
            tmpl = os.path.join(folder, f"_dl_{vid}.%(ext)s")
            with yt_dlp.YoutubeDL(dict(dl_opts, outtmpl=tmpl)) as y:
                info = y.extract_info(vurl, download=True) or {}
                fn = (info.get("requested_downloads") or [{}])[0].get("filepath") or y.prepare_filename(info)
            if not fn or not os.path.isfile(fn):
                cand = [os.path.join(folder, f) for f in os.listdir(folder)
                        if f.startswith(f"_dl_{vid}.") and not f.endswith(".part")]
                fn = cand[0] if cand else ""
            if not fn:
                raise RuntimeError("file not saved")
            raw = info.get("description") or ""
            if raw.strip().lower() in ("", (info.get("title") or "").strip().lower()) and not raw.strip():
                raw = ""
            return fn, raw
        # ek saath 4 downloads (tez) — magar folder / caption mein tarteeb wahi (nayi pehle)
        from concurrent.futures import ThreadPoolExecutor
        results = {}
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {}
            for k, (vid, vurl) in enumerate(todo, 1):
                if stop and stop():
                    break
                futs[ex.submit(one_dl, k, vid, vurl)] = (k, vid, vurl)
            for fu, (k, vid, vurl) in futs.items():
                try:
                    results[k] = (vid, fu.result())
                except Exception as e:
                    log(f"[Source] {page}: {k}/{len(todo)} downloader refused ({vid}): {str(e)[:90]} — will try via browser")
                    failed.append((k, vid, vurl))
        for k in sorted(results):
            vid, (fn, raw) = results[k]
            try:
                seq += 1
                n_new += save_one(vid, fn, raw, top_new, k, len(todo))
            except Exception as e:
                log(f"[Source] {page}: {k}/{len(todo)} skip ({vid}): {str(e)[:120]}")
        if failed and not (stop and stop()):
            n_new += browser_dl(failed, top_new, len(todo))
        st["seq"] = seq; st["n"] += n_new

    def save_one(vid, fn, raw, top_new, k, total):
        if True:
            if True:
                cap = clean_caption(raw, max_tags)          # hashtags na hon to koi nahi lagenge
                body = _safe_fname(cap) if _safe_fname(cap) != "video" else ""
                if not body:                                  # naam hi nahi -> page ka naam
                    cap = cap or page
                    body = _safe_fname(page, 60) or "video"
                ext = os.path.splitext(fn)[1]
                final = os.path.join(folder, body + ext); k2 = 2
                while os.path.exists(final):
                    final = os.path.join(folder, f"{body} ({k2}){ext}"); k2 += 1
                os.replace(fn, final)
                captions_add(folder, os.path.basename(final), cap, front=vid in top_new)
                done.append(vid); done_set.add(vid)
                src["seq"] = int(src.get("seq", 0) or 0) + 1
                log(T(f"[Source] {page}: {k}/{total} downloaded — {os.path.basename(final)}",
                      f"[Source] {page}: {k}/{total} download — {os.path.basename(final)}"))
                return 1

    def browser_dl(failed, top_new, total):
        """Downloader ko TikTok mana kare -> chhupe Chrome mein video page khol kar wahin se video file lo."""
        if not PLAYWRIGHT_OK:
            return 0
        got = 0
        try:
            with sync_playwright() as pw:
                br = None
                for ch in ("chrome", "msedge", None):
                    try:
                        kw = {"headless": False, "args": ["--window-position=-3000,0", "--window-size=1100,900",
                                                          "--mute-audio", "--autoplay-policy=no-user-gesture-required",
                                                          "--disable-blink-features=AutomationControlled"]}
                        if ch:
                            kw["channel"] = ch
                        br = pw.chromium.launch(**kw); break
                    except Exception:
                        continue
                if not br:
                    return 0
                ctx = br.new_context()
                pg = ctx.new_page()
                for k, vid, vurl in failed:
                    if stop and stop():
                        break
                    try:
                        urls = []

                        def on_resp(r, urls=urls):
                            try:
                                ct = (r.headers or {}).get("content-type", "")
                                if ("video/mp4" in ct or "/video/tos/" in r.url) and r.request.resource_type in ("media", "fetch", "xhr", "other"):
                                    urls.append(r.url)
                            except Exception:
                                pass
                        pg.on("response", on_resp)
                        pg.goto(vurl, wait_until="domcontentloaded", timeout=45000)
                        for _w in range(16):                       # video milte hi aage (max ~8s)
                            time.sleep(0.5)
                            if urls or pg.evaluate("() => { const v=document.querySelector('video'); return !!(v && (v.currentSrc||'').startsWith('http')); }"):
                                break
                        src_ = pg.evaluate("""() => { const v = document.querySelector('video');
                            if (!v) return ''; return v.currentSrc || (v.querySelector('source') || {}).src || ''; }""") or ""
                        desc = pg.evaluate("""() => { const e = document.querySelector('[data-e2e="browse-video-desc"], [data-e2e="video-desc"]');
                            if (e) return e.innerText;
                            const m = document.querySelector('meta[property="og:description"], meta[name="description"]');
                            return m ? m.content : ''; }""") or ""
                        try:
                            pg.remove_listener("response", on_resp)
                        except Exception:
                            pass
                        cands = [u for u in ([src_] + urls) if u and u.startswith("http")]
                        data = b""
                        for cu in cands:
                            try:
                                r = ctx.request.get(cu, headers={"Referer": "https://www.tiktok.com/"}, timeout=90000)
                                if r.ok:
                                    data = r.body()
                                    if len(data) > 50000:
                                        break
                            except Exception:
                                continue
                        if len(data) <= 50000:
                            raise RuntimeError("video file not reachable in browser")
                        fn = os.path.join(folder, f"_dl_{vid}.mp4")
                        with open(fn, "wb") as fh:
                            fh.write(data)
                        got += save_one(vid, fn, desc, top_new, k, total)
                    except Exception as e:
                        log(f"[Source] {page}: {k}/{total} skip ({vid}): {str(e)[:120]}")
                br.close()
        except Exception as e:
            log(f"[Source] {page}: browser download: {str(e)[:120]}")
        return got

    pending_cut = src.get("last_link") and not src.get("cut_applied")
    cut_id = _tt_id(src.get("last_link", "")) if pending_cut else ""          # aakhri (sab se purani) lagi hui
    first_id = _tt_id(src.get("first_link", "")) if pending_cut else ""       # pehli (sab se nayi) lagi hui
    # 1) JALDI: pehle sirf thodi si (sab se nayi) list — foran download shuru
    quick_n = max(30, max_n * 3) if pending_cut else max(30, len(done_set) + max_n * 2)
    ids = list_ids(min(quick_n, 400) if pending_cut else quick_n)
    if not ids:
        log(T(f"[Source] {page}: no videos found — the link may be wrong/private, or TikTok is blocking for a while "
              f"(try again in 15 min).",
              f"[Source] {page}: koi video nahi mili — link ghalat/private ho sakta hai, ya TikTok thodi der rok raha hai "
              f"(15 min baad dobara)."))
        src["last"] = time.strftime("%Y-%m-%d %H:%M"); src["last_new"] = 0
        return 0
    quick_ids = [i for i, _ in ids]
    newer = []
    if pending_cut and first_id:
        # First (pehli lagi hui) se upar wali = creator ki NAYI -> sab se pehle
        top = quick_ids.index(first_id) if first_id in quick_ids else len(quick_ids)
        newer = [(i, u) for i, u in ids[:top] if i not in done_set]
        if first_id in quick_ids:
            log(T(f"[Source] {page}: {top} new video(s) above 'First' — downloading these first.",
                  f"[Source] {page}: 'First' se upar {top} nayi video(s) — pehle yehi download."))
    deep_needed = pending_cut and (len(newer) < max_n)
    if newer and deep_needed and cut_id:
        # nayi wali FORAN (lambi list ka intezaar nahi)
        log(T(f"[Source] {page}: downloading {len(newer)} newest video(s) first...",
              f"[Source] {page}: pehle {len(newer)} sab se nayi video(s) download..."))
        run_dl(newer[:max_n], {i for i, _ in newer})
        newer = []
    if deep_needed and cut_id:
        # 2) zaroorat ho tab hi lambi list (First→Last skip karne ke liye) — pehle nayi download ho chuki hongi
        lst_ids = quick_ids
        if cut_id not in lst_ids:
            log(T(f"[Source] {page}: looking further back for the 'Last' video (may take a minute)...",
                  f"[Source] {page}: 'Last' video ke liye list peeche tak dekh rahe hain (ek minute lag sakta hai)..."))
            for lim in (150, 400, 900, 1500):
                if stop and stop():
                    break
                more = list_ids(lim)
                if more:
                    ids = more; lst_ids = [i for i, _ in ids]
                if cut_id in lst_ids or len(lst_ids) < lim:
                    break
        if cut_id in lst_ids:
            ci = lst_ids.index(cut_id)
            fi = lst_ids.index(first_id) if (first_id and first_id in lst_ids and lst_ids.index(first_id) <= ci) else -1
            rng = lst_ids[fi:ci + 1] if fi >= 0 else lst_ids[:ci + 1]
            if fi >= 0:
                log(T(f"[Source] {page}: First→Last = {len(rng)} video(s) already uploaded (skipped); newer ones first, "
                      f"then older ones below Last.",
                      f"[Source] {page}: First→Last = {len(rng)} video(s) pehle lag chuki (skip); pehle nayi, phir Last se neeche purani."))
            else:
                log(T(f"[Source] {page}: marked {len(rng)} already-uploaded video(s) as done.",
                      f"[Source] {page}: {len(rng)} pehle se lagi videos 'done' kar di."))
            for i in rng:
                if i not in done_set:
                    done.append(i); done_set.add(i)
            src["cut_applied"] = True
            if len(lst_ids) < ci + 1 + max_n and len(lst_ids) >= 30:
                more = list_ids(ci + 1 + max_n * 2)
                if more:
                    ids = more
        else:
            log(T(f"[Source] {page}: 'Last' video not found in the list — continuing with newest.",
                  f"[Source] {page}: 'Last' video list mein nahi mili — nayi se jaari."))
    elif pending_cut and not cut_id:
        src["cut_applied"] = True
    left = max(0, max_n - st["n"])
    if pending_cut and first_id and not src.get("cut_applied"):
        todo = newer[:left]                               # sirf First se upar wali (purani abhi nahi)
    else:
        todo = [(i, u) for i, u in ids if i not in done_set][:left]
    # creator ne naye daale (pichhli sab se upar wali se upar) -> post mein sab se aage
    prev_top = src.get("top_id", "")
    lst_all = [i for i, _ in ids]
    top_new = set(lst_all[:lst_all.index(prev_top)]) if prev_top in lst_all else set()
    if lst_all:
        src["top_id"] = lst_all[0]
    log(T(f"[Source] {page}: list ready ({len(ids)} videos, {int(time.time() - t0)}s). Downloading {len(todo)} new...",
          f"[Source] {page}: list tayyar ({len(ids)} videos, {int(time.time() - t0)}s). {len(todo)} nayi download..."))
    run_dl(todo, top_new)
    n_new = st["n"]
    src["done"] = done[-5000:]
    src["last"] = time.strftime("%Y-%m-%d %H:%M"); src["last_new"] = n_new; src["folder"] = folder
    log(T(f"[Source] {page}: finished — {n_new} new video(s) → {folder}",
          f"[Source] {page}: mukammal — {n_new} nayi video(s) → {folder}"))
    return n_new


def sources_auto_loop(log, stop_event):
    """Har X ghante TikTok sources se nayi videos."""
    while not stop_event.is_set():
        try:
            s = load_settings()
            hrs = float(s.get("sources_every_h", 0) or 0)
            if hrs > 0:
                lst = sources_list(); changed = False
                for src in lst:
                    last = src.get("last_ts", 0)
                    if time.time() - last >= hrs * 3600 and not _FETCH_LOCK.locked():
                        with _FETCH_LOCK:
                            fetch_tiktok(src, log)
                        src["last_ts"] = time.time(); changed = True
                if changed:
                    sources_save(lst)
        except Exception as e:
            log(f"[Source] auto: {e}")
        stop_event.wait(300)


class SourcesMixin:
    def _build_sources_page(self):
        f = self._scroll_area(self.pages["Sources"], full=True)
        top = ttk.LabelFrame(f, text=T("PAGE FOLDERS — one main folder, inside it a folder for each page (same name as the page)",
                                       "PAGE FOLDERS — ek main folder, andar har page ke naam ka folder"))
        top.pack(fill="x", padx=12, pady=6)
        r = ttk.Frame(top); r.pack(fill="x", padx=6, pady=8)
        ttk.Label(r, text=T("Main media folder:", "Main media folder:"), font=("Segoe UI", 12, "bold")).pack(side="left")
        self.src_root = tk.StringVar(value=media_root())
        ttk.Entry(r, textvariable=self.src_root, width=60).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(r, text="...", width=3, command=self._src_pick_root).pack(side="left")
        ttk.Button(r, text=T("Match folders to pages", "Folders pages se milao"), style="Accent.TButton",
                   command=self._src_match).pack(side="left", padx=4)
        self.src_map = ttk.Treeview(top, columns=("page", "id", "folder", "files"), show="headings", height=8, style="Acc.Treeview")
        for c, t_, w in (("page", "Page", 260), ("id", "ID (No · Name)", 200), ("folder", "Folder (auto)", 460),
                         ("files", "Videos", 80)):
            self.src_map.heading(c, text=t_, anchor="w"); self.src_map.column(c, width=w, anchor="w")
        self.src_map.pack(fill="x", padx=6, pady=4)
        self.src_map.bind("<<TreeviewSelect>>", lambda e: self._src_map_pick(), add="+")

        mb = ttk.Frame(top); mb.pack(fill="x", padx=6, pady=(0, 4))
        ttk.Button(mb, text=T("Set folder for selected page", "Selected page ka folder chuno"),
                   command=self._src_set_folder).pack(side="left")

        tk_ = ttk.LabelFrame(f, text=T("TIKTOK CREATORS → download HD → upload with caption (max 4 hashtags)",
                                       "TIKTOK CREATORS → HD download → caption ke sath upload (max 4 hashtags)"))
        tk_.pack(fill="x", padx=12, pady=6)
        a = ttk.Frame(tk_); a.pack(fill="x", padx=6, pady=8)
        ttk.Label(a, text=T("Page:", "Page:")).pack(side="left")
        self.src_page = tk.StringVar()
        self.src_page_cb = ttk.Combobox(a, textvariable=self.src_page, width=26)
        self.src_page_cb.pack(side="left", padx=4)
        ttk.Label(a, text=T("TikTok link:", "TikTok link:")).pack(side="left")
        self.src_url = tk.StringVar()
        self.src_url_e = ttk.Entry(a, textvariable=self.src_url, width=40)
        self.src_url_e.pack(side="left", padx=4, fill="x", expand=True)
        ttk.Label(a, text=T("Max/fetch:", "Max/fetch:")).pack(side="left")
        self.src_max = tk.StringVar(value="10")
        tk.Spinbox(a, from_=1, to=100, textvariable=self.src_max, width=4).pack(side="left", padx=3)
        ttk.Button(a, text=T("Add", "Add"), command=self._src_add).pack(side="left", padx=4)
        a2 = ttk.Frame(tk_); a2.pack(fill="x", padx=6, pady=(0, 8))
        ttk.Label(a2, text=T("First uploaded video link:", "Pehli lagi hui video ka link:")).pack(side="left")
        self.src_first = tk.StringVar()
        ttk.Entry(a2, textvariable=self.src_first, width=34).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Label(a2, text=T("Last uploaded video link:", "Aakhri lagi hui video ka link:")).pack(side="left")
        self.src_last = tk.StringVar()
        ttk.Entry(a2, textvariable=self.src_last, width=34).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(a2, text=T("Set for ticked rows", "Tick wali rows par lagao"), command=self._src_set_last).pack(side="left", padx=4)
        self.src_tree = ttk.Treeview(tk_, columns=("tick", "page", "id", "url", "max", "done", "last", "new"),
                                     show="headings", height=12, selectmode="extended", style="Acc.Treeview")
        for c, t_, w in (("tick", "☐", 44), ("page", "Page", 220), ("id", "ID", 170), ("url", "TikTok link", 340),
                         ("max", "Max", 55), ("done", "Done", 65), ("last", "Last fetch", 140), ("new", "New", 55)):
            self.src_tree.heading(c, text=t_, anchor="center" if c == "tick" else "w")
            self.src_tree.column(c, width=w, anchor="center" if c == "tick" else "w", stretch=(c != "tick"))
        self.src_tree.heading("tick", text="☐", command=self._src_tick_all)
        self.src_tree.tag_configure("ticked", foreground="#3ee07a")
        self.src_tree.bind("<Button-1>", self._src_tree_click, add="+")
        self.src_tree.bind("<Double-1>", self._src_edit_row, add="+")
        self.src_page_cb.bind("<<ComboboxSelected>>", lambda e: self._src_pick_page(self.src_page.get()), add="+")
        self._src_ticked = set()
        self.src_tree.pack(fill="both", expand=True, padx=6, pady=4)
        b = ttk.Frame(tk_); b.pack(fill="x", padx=6, pady=4)
        ttk.Button(b, text=T("Tick all", "Sab tick"), command=self._src_tick_all).pack(side="left", padx=(0, 4))
        ttk.Button(b, text=T("Fetch ticked now", "Tick wali abhi lao"), style="Accent.TButton",
                   command=lambda: self._src_fetch(True)).pack(side="left")
        ttk.Button(b, text=T("Fetch all now (new first)", "Sab abhi lao (nayi pehle)"),
                   command=lambda: self._src_fetch(False)).pack(side="left", padx=4)
        ttk.Button(b, text=T("Remove", "Hatao"), command=self._src_remove).pack(side="left")
        ttk.Label(b, text=T("   Auto fetch every", "   Har")).pack(side="left")
        self.src_every = tk.StringVar(value=str(load_settings().get("sources_every_h", 0)))
        tk.Spinbox(b, from_=0, to=72, textvariable=self.src_every, width=4,
                   command=lambda: save_settings({"sources_every_h": self._iv(self.src_every.get())})).pack(side="left", padx=3)
        ttk.Label(b, text=T("hours (0 = off)", "ghante (0 = band)")).pack(side="left")

        def _save_every(*_):
            try:
                save_settings({"sources_every_h": float(self.src_every.get() or 0)})
            except Exception:
                pass
        self.src_every.trace_add("write", _save_every)
        ttk.Label(tk_, text=T("Use only your own creator accounts / content you have rights to.",
                              "Sirf apne creator accounts / apna content use karein."), style="Muted.TLabel").pack(anchor="w", padx=8)
        self._src_stop = threading.Event()
        threading.Thread(target=sources_auto_loop, args=(lambda m: self.log_q.put(m), self._src_stop), daemon=True).start()

    def _all_page_names(self, only_ticked=True):
        """Content Sources ke pages: sirf ✔ wale pages (Accounts / Posting mein page ka tick) —
        IDs tick hon to sirf unhi IDs ke. Koi page ✔ na ho to sab (khaali na rahe)."""
        try:
            ticked = set(self.acc_table.checked) if hasattr(self, "acc_table") else set()
        except Exception:
            ticked = set()
        accs = load_accounts()
        api_pages = list(api_load().get("pages", {}).values())

        def collect(only_on):
            names = []
            for a in accs:
                if ticked and a["id"] not in ticked:
                    continue
                for p in a.get("pages") or []:
                    if only_on and not p.get("enabled"):
                        continue
                    if p.get("name") and p["name"] not in names:
                        names.append(p["name"])
                if not only_on and a.get("page_name") and a["page_name"] not in names:
                    names.append(a["page_name"])
            for p in api_pages:
                if ticked and (not p.get("owner") or p["owner"] not in ticked):
                    continue
                if only_on and not p.get("enabled"):
                    continue
                if p.get("name") and p["name"] not in names:
                    names.append(p["name"])
            return names
        if only_ticked:
            on = collect(True)
            if on:
                self._src_showing_ticked = True
                return on
        self._src_showing_ticked = False
        return collect(False)

    def _page_owner_map(self):
        """Page naam -> '15 · Kashif Iqbal' (kis ID mein page para hai)."""
        out = {}
        try:
            accs = load_accounts()
            nums = {a["id"]: i for i, a in enumerate(accs, 1)}
            for a in accs:
                nm = (a.get("name") or "").strip()
                if len(nm) > 18:
                    nm = nm[:17] + "…"
                lab = f"{nums[a['id']]} · {nm}" if nm else str(nums[a["id"]])
                for p in a.get("pages") or []:
                    if p.get("name"):
                        out.setdefault(p["name"], [])
                        if lab not in out[p["name"]]:
                            out[p["name"]].append(lab)
                if a.get("page_name"):
                    out.setdefault(a["page_name"], [])
                    if lab not in out[a["page_name"]]:
                        out[a["page_name"]].append(lab)
            for p in api_load().get("pages", {}).values():
                ow = p.get("owner")
                if ow in nums and p.get("name"):
                    a = next((x for x in accs if x["id"] == ow), {})
                    nm = (a.get("name") or "").strip()
                    if len(nm) > 18:
                        nm = nm[:17] + "…"
                    lab = f"{nums[ow]} · {nm}" if nm else str(nums[ow])
                    out.setdefault(p["name"], [])
                    if lab not in out[p["name"]]:
                        out[p["name"]].append(lab)
        except Exception:
            pass
        return {k: ", ".join(v) for k, v in out.items()}

    def _src_refresh(self):
        names = self._all_page_names()
        owners = self._page_owner_map()
        self.src_page_cb.config(values=names)
        self.src_map.delete(*self.src_map.get_children())
        jobs = []
        for i, n in enumerate(names):
            fo = page_media_folder(n)
            self.src_map.insert("", "end", iid=f"p{i}", values=(n, owners.get(n, "—"), fo or "—", "…" if fo else 0))
            if fo:
                jobs.append((f"p{i}", fo))
        tok = object(); self._src_count_tok = tok

        def count():           # folders ki ginti peeche (page foran khule, atke nahi)
            for iid, fo in jobs:
                if getattr(self, "_src_count_tok", None) is not tok:
                    return
                try:
                    c = len(list_media_in_folder(fo, "video"))
                except Exception:
                    c = "?"
                self.after(0, lambda iid=iid, c=c: self.src_map.exists(iid) and self.src_map.set(iid, "files", c))
        if jobs:
            threading.Thread(target=count, daemon=True).start()
        self.src_tree.delete(*self.src_tree.get_children())
        lst = sources_list()
        self._src_ticked = {t for t in getattr(self, "_src_ticked", set()) if t.isdigit() and int(t) < len(lst)}
        for i, s_ in enumerate(lst):
            on = str(i) in self._src_ticked
            self.src_tree.insert("", "end", iid=str(i), tags=("ticked",) if on else (),
                                 values=("☑" if on else "☐", s_.get("page"), owners.get(s_.get("page"), "—"),
                                         s_.get("url"), s_.get("max", 10), len(s_.get("done") or []),
                                         s_.get("last", "-"), s_.get("last_new", "-")))
        self._src_tick_head()

    def _src_map_pick(self):
        """Upar page chuna -> neeche TikTok wale hisse mein wahi page + us ka link (agar laga ho)."""
        sel = self.src_map.selection()
        if not sel:
            return
        self._src_pick_page(self.src_map.set(sel[0], "page"))

    def _src_edit_row(self, ev):
        """TikTok row par double-click: Max (aur link) badlo."""
        from tkinter import simpledialog
        iid = self.src_tree.identify_row(ev.y)
        if not iid or self.src_tree.identify_column(ev.x) == "#1":
            return
        lst = sources_list(); i = int(iid)
        if i >= len(lst):
            return
        s_ = lst[i]
        v = simpledialog.askinteger(T("Edit", "Badlo"),
                                    T(f"{s_.get('page')}: how many videos per Fetch (Max)?",
                                      f"{s_.get('page')}: har Fetch par kitni videos (Max)?"),
                                    initialvalue=int(s_.get("max", 10) or 10), minvalue=1, maxvalue=500, parent=self)
        if v is None:
            return
        u = simpledialog.askstring(T("Edit", "Badlo"), T("TikTok link (leave as is to keep):", "TikTok link (waisa hi rehne dein to wahi):"),
                                   initialvalue=s_.get("url", ""), parent=self)
        lst = sources_list()
        lst[i]["max"] = v
        if u and u.strip() and u.strip() != lst[i].get("url"):
            lst[i]["url"] = u.strip(); lst[i]["done"] = []; lst[i].pop("top_id", None)
        sources_save(lst); self._src_refresh()
        self.log_q.put(T(f"[Source] {s_.get('page')}: Max = {v}", f"[Source] {s_.get('page')}: Max = {v}"))

    def _src_pick_page(self, page):
        if not page:
            return
        self.src_page.set(page)
        lst = sources_list()
        mine = [str(i) for i, s_ in enumerate(lst) if s_.get("page") == page]
        if mine:
            s0 = lst[int(mine[0])]
            self.src_url.set(s0.get("url", ""))
            try:
                self.src_tree.selection_set(mine); self.src_tree.see(mine[0])
            except Exception:
                pass
            self.log_q.put(T(f"[Source] {page}: link already set → {s0.get('url', '')}",
                             f"[Source] {page}: link pehle se laga hai → {s0.get('url', '')}"))
        else:
            self.src_url.set("")
            try:
                self.src_tree.selection_remove(self.src_tree.selection())
                self.src_url_e.focus_set()
            except Exception:
                pass
            self.log_q.put(T(f"[Source] {page}: no TikTok link yet — paste the link and press Add.",
                             f"[Source] {page}: abhi TikTok link nahi laga — link paste kar ke Add dabayein."))

    def _src_tick_head(self):
        try:
            n = len(self.src_tree.get_children())
            self.src_tree.heading("tick", text="☑" if n and len(self._src_ticked) == n else "☐")
        except Exception:
            pass

    def _src_set_tick(self, iid, on):
        if on:
            self._src_ticked.add(iid)
        else:
            self._src_ticked.discard(iid)
        self.src_tree.set(iid, "tick", "☑" if on else "☐")
        self.src_tree.item(iid, tags=("ticked",) if on else ())

    def _src_tree_click(self, ev):
        if self.src_tree.identify_region(ev.x, ev.y) != "cell":
            return
        iid = self.src_tree.identify_row(ev.y)
        if not iid:
            return
        if self.src_tree.identify_column(ev.x) == "#1":       # tick wala khaana
            self._src_set_tick(iid, iid not in self._src_ticked)
            self._src_tick_head()
            return "break"

    def _src_tick_all(self):
        kids = list(self.src_tree.get_children())
        on = len(self._src_ticked) != len(kids)
        for iid in kids:
            self._src_set_tick(iid, on)
        self._src_tick_head()

    def _src_chosen(self):
        """Tick wali rows (na hon to click/select ki hui)."""
        ids = sorted({int(i) for i in self._src_ticked} | {int(i) for i in self.src_tree.selection()})
        return ids

    def _src_pick_root(self):
        d = filedialog.askdirectory()
        if d:
            self.src_root.set(d); save_settings({"media_root": d}); self._src_refresh()

    def _src_match(self):
        save_settings({"media_root": self.src_root.get().strip()})
        # API pages ke folders bhi bhar do (agar khali)
        n = 0
        with _API_LOCK:
            d = api_load()
            for pid, p in d["pages"].items():
                fo = page_media_folder(p.get("name", ""))
                if fo and fo not in p.get("folders", []):
                    p["folders"] = [fo] + list(p.get("folders", [])); n += 1
            api_save(d)
        self._src_refresh()
        self.log_q.put(T(f"[Source] Folders matched. API pages updated: {n}", f"[Source] Folders mil gaye. API pages update: {n}"))

    def _src_set_folder(self):
        sel = self.src_map.selection()
        if not sel:
            return
        page = self.src_map.set(sel[0], "page")
        d = filedialog.askdirectory()
        if d:
            mp = load_settings().get("page_folders", {}); mp[page] = d
            save_settings({"page_folders": mp}); self._src_refresh()

    def _src_add(self):
        page, url = self.src_page.get().strip(), self.src_url.get().strip()
        if not page or not url.startswith("http"):
            messagebox.showwarning("Source", T("Choose a page and paste a TikTok link.", "Page chuno aur TikTok link daalo."))
            return
        lst = sources_list()
        for i, s_ in enumerate(lst):
            if s_.get("page") == page and s_.get("url") == url:
                messagebox.showinfo("Source", T("This page already has this link.", "Is page par ye link pehle se laga hai."))
                return
        lst.append({"page": page, "url": url, "max": self._iv(self.src_max.get()) or 10, "max_tags": 4,
                    "last_link": self.src_last.get().strip(), "first_link": self.src_first.get().strip(),
                    "added_ts": time.time()})
        sources_save(lst); self.src_url.set(""); self.src_last.set(""); self.src_first.set("")
        self._src_ticked.add(str(len(lst) - 1))           # naya link khud tick
        fo = ensure_page_folder(page)                      # page ka folder khud banao
        self._src_refresh()
        self.log_q.put(T(f"[Source] Added: {page} ← {url}. Folder: {fo}. Downloading now...",
                         f"[Source] Add ho gaya: {page} ← {url}. Folder: {fo}. Download abhi shuru..."))
        new_i = len(lst) - 1

        def work():
            with _FETCH_LOCK:
                cur = sources_list()
                if new_i < len(cur):
                    fetch_tiktok(cur[new_i], lambda m: self.log_q.put(m)); cur[new_i]["last_ts"] = time.time()
                    sources_save(cur)
            try:
                self.after(0, self._src_refresh)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _src_set_last(self):
        sel = self._src_chosen()
        link = self.src_last.get().strip()
        first = self.src_first.get().strip()
        if not sel or not link:
            messagebox.showwarning("Source", T("Tick a row and paste the Last uploaded video link (First is optional).",
                                               "Row tick karein aur Aakhri lagi hui video ka link daalein (Pehli optional)."))
            return
        lst = sources_list()
        for i in sel:
            if i < len(lst):
                lst[i]["last_link"] = link
                lst[i]["first_link"] = first
                lst[i]["cut_applied"] = False
        sources_save(lst); self.src_last.set(""); self.src_first.set(""); self._src_refresh()
        self.log_q.put(T("[Source] Last uploaded link saved — applied on next fetch.",
                         "[Source] Aakhri link save — agli fetch par lagega."))

    def _src_remove(self):
        sel = set(self._src_chosen())
        if not sel:
            return
        sources_save([s_ for i, s_ in enumerate(sources_list()) if i not in sel])
        self._src_ticked = set(); self._src_refresh()

    def _src_fetch(self, only_sel):
        lst = sources_list()
        if not lst:
            messagebox.showinfo("Source", T("Add a TikTok link first.", "Pehle TikTok link add karein."))
            return
        if only_sel:
            idx = self._src_chosen()
            if not idx and len(lst) == 1:
                idx = [0]
            if not idx:
                messagebox.showinfo("Source", T("Tick the rows (box before the page name) first, then 'Fetch ticked now'.",
                                                "Pehle rows tick karein (page ke naam se pehle wala dabba), phir 'Fetch ticked now'."))
                return
        else:
            idx = list(range(len(lst)))
        # naye add kiye (kabhi fetch nahi hue) pehle, phir baaqi
        idx.sort(key=lambda i: (1 if lst[i].get("last_ts") or lst[i].get("last") not in (None, "", "-") else 0,
                                -(lst[i].get("added_ts") or 0)))
        if _FETCH_LOCK.locked():
            self.log_q.put(T("[Source] A fetch is already running — please wait.", "[Source] Fetch pehle se chal raha hai — intezaar karein."))
            return
        self.log_q.put(T(f"[Source] Fetch started for {len(idx)} source(s)...", f"[Source] {len(idx)} source ka fetch shuru..."))

        def work():
            with _FETCH_LOCK:
                for i in idx:
                    cur = sources_list()
                    if i >= len(cur):
                        continue
                    fetch_tiktok(cur[i], lambda m: self.log_q.put(m)); cur[i]["last_ts"] = time.time()
                    sources_save(cur); self.after(0, self._src_refresh)
        threading.Thread(target=work, daemon=True).start()


def _no_wheel(w):
    """Mouse scroll se Combobox / Spinbox ki value na badle (ghalti se profile badalna band)."""
    try:
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            w.bind(ev, lambda e: "break")
    except Exception:
        pass


def fit_tree_columns(tv, weights, min_chars=None):
    """Columns poori chaurai mein phailao: pehle har column ko us ke likhe hue jitni zaroori jagah,
    phir bachi hui jagah weights ke hisaab se — window chhoti/bari ho to bhi."""
    tot = float(sum(weights.values())) or 1.0
    min_chars = min_chars or {}

    def on_size(ev=None):
        try:
            import tkinter.font as _tf
            try:
                hf = _tf.nametofont("TkHeadingFont")
            except Exception:
                hf = None
            try:
                cf = _tf.nametofont("TkDefaultFont")
                zero = cf.measure("0")
            except Exception:
                zero = 9
            W = max(300, tv.winfo_width() - 4)
            needs = {}
            for c in weights:
                hn = (hf.measure(str(tv.heading(c, "text"))) + 18) if hf else 36
                needs[c] = max(hn, int(min_chars.get(c, 0) * zero) + 14)
            extra = W - sum(needs.values())
            for c, w in weights.items():
                add = int(extra * w / tot) if extra > 0 else 0
                tv.column(c, width=needs[c] + add, stretch=False)
        except Exception:
            pass
    tv.bind("<Configure>", lambda e=None: _debounce(tv, on_size), add="+")
    tv.after(200, on_size)


def _debounce(widget, fn, ms=150):
    """Window bari/chhoti karte waqt bohat 'Configure' aate hain — sirf aakhri par ek dafa kaam (screen khaali na ho)."""
    try:
        old = getattr(widget, "_dk_deb", None)
        if old:
            widget.after_cancel(old)
        widget._dk_deb = widget.after(ms, fn)
    except Exception:
        pass


class LVTable(tk.Frame):
    """Bob jaisa Logs table: bade saaf font, har cell ke beech lines, poori row ka rang (green = monetized)."""
    BG = "#2b2f3b"; LINE = "#1b1e26"; HEAD_BG = "#2b2f3b"; FG = "#ffffff"
    COLORS = {"ok": ("#2b2f3b", "#ffffff"), "mon": ("#008000", "#ffffff"),
              "fail": ("#8b1e2a", "#ffffff"), "issue": ("#9a6a00", "#ffffff")}

    def __init__(self, parent, cols, on_check=None, on_double=None, font_size=12, on_sort=None, on_menu=None, checkbox=True,
                 select=False, align="center", widths=None, fixed=(), on_select=None, row_scale=2.1):
        super().__init__(parent, bg=self.BG)
        self.select, self.align, self.fixed_w, self.fixed = select, align, dict(widths or {}), set(fixed)
        self.on_select = on_select
        self.selected, self._anchor = set(), None
        import tkinter.font as tkfont
        self.cols = cols                       # [(key, title)]
        self.f = tkfont.Font(family="Segoe UI", size=font_size)
        self.fb = tkfont.Font(family="Segoe UI", size=font_size, weight="bold")
        self.rh = int(self.f.metrics("linespace") * row_scale)
        self.hh = int(self.fb.metrics("linespace") * 2.3)
        self.on_check, self.on_double = on_check, on_double
        self.on_sort, self.on_menu, self.checkbox = on_sort, on_menu, checkbox
        self.sort_key = None
        self.rows, self.widths, self.checked = [], [], set()
        self.head = tk.Canvas(self, bg=self.HEAD_BG, height=self.hh, highlightthickness=0)
        self.body = tk.Canvas(self, bg=self.BG, highlightthickness=0)
        self.ys = ttk.Scrollbar(self, orient="vertical", command=self.body.yview)
        self.xs = ttk.Scrollbar(self, orient="horizontal", command=self._xview)
        self.body.configure(yscrollcommand=self.ys.set, xscrollcommand=self.xs.set)
        self.head.configure(xscrollcommand=lambda *a: None)
        self.head.grid(row=0, column=0, sticky="ew")
        self.body.grid(row=1, column=0, sticky="nsew"); self.ys.grid(row=1, column=1, sticky="ns")
        self.xs.grid(row=2, column=0, sticky="ew")
        self.grid_rowconfigure(1, weight=1); self.grid_columnconfigure(0, weight=1)
        self.body.bind("<Button-1>", self._click)
        self.body.bind("<Double-1>", self._dbl)
        self.body.bind("<B1-Motion>", self._drag)
        self.body.bind("<Button-3>", self._rclick)
        self.head.bind("<Button-1>", self._hclick)
        for w in (self.body, self.head):
            w.bind("<MouseWheel>", lambda e: (self.body.yview_scroll(int(-e.delta / 120) * 2, "units"), "break")[1])
            w.bind("<Shift-MouseWheel>", lambda e: (self._xview("scroll", int(-e.delta / 120) * 3, "units"), "break")[1])
            w.bind("<Button-4>", lambda e: self.body.yview_scroll(-2, "units"))
            w.bind("<Button-5>", lambda e: self.body.yview_scroll(2, "units"))
        self.body.configure(yscrollincrement=self.rh // 2, xscrollincrement=20)
        self.head.configure(xscrollincrement=20)
        self._lw, self._rs_job = 0, None
        self.body.bind("<Configure>", self._on_resize, add="+")

    def _on_resize(self, e):
        """Khidki/tab ka size badle to khane dobara poori chaurai mein phail jayen."""
        if abs(e.width - self._lw) < 15 or not self.rows:
            self._lw = e.width; return
        self._lw = e.width
        if self._rs_job:
            try:
                self.after_cancel(self._rs_job)
            except Exception:
                pass
        self._rs_job = self.after(200, lambda: self.set_rows(self.rows))

    def _xview(self, *a):
        self.body.xview(*a); self.head.xview(*a)

    def _fit(self, txt, w, font):
        txt = str(txt)
        if font.measure(txt) <= w:
            return txt
        while txt and font.measure(txt + "...") > w:
            txt = txt[:-1]
        return txt + "..."

    def set_rows(self, rows):
        """rows = [(key, [values...], tag)]  — values ka pehla = No."""
        self.rows = rows
        caps = {"err": 460, "email": 420, "page": 300, "ip": 220, "mon": 240, "pst": 280, "t": 320}
        ws = [44 if self.checkbox else 0]
        for ci, (k, title) in enumerate(self.cols):
            if k in self.fixed_w:
                sc = max(1.0, self.f.measure("0000000000") / 85.0)      # bade text size par khane bhi bade
                ws.append(max(int(self.fixed_w[k] * sc), self.fb.measure(title) + 24)); continue
            w = self.fb.measure(title + " ▼") + 30
            for rw in rows[:400]:
                if rw[2] == "sep":
                    continue
                w = max(w, self.f.measure(str(rw[1][ci])) + 30)
            ws.append(min(w, caps.get(k, 280)))
        # bachi jagah baant do (table poori chaurai bhare) — 'fixed' columns (No., PRO) patle hi rahen
        try:
            avail = self.body.winfo_width()
            grow = [i for i, (k, _) in enumerate(self.cols, 1) if k not in self.fixed]
            if avail > 50 and sum(ws) < avail and grow:
                extra = (avail - sum(ws)) // len(grow)
                ws = [w + (extra if i in grow else 0) for i, w in enumerate(ws)]
        except Exception:
            pass
        self.widths = ws
        self._draw()

    def _draw(self):
        ypos = self.body.yview()[0] if self.rows else 0
        xpos = self.body.xview()[0]
        b, h = self.body, self.head
        b.delete("all"); h.delete("all")
        total_w = sum(self.widths); rh, hh = self.rh, self.hh
        x = 0
        titles = [""] + [t + (" ▼" if self.sort_key == k else "") for k, t in self.cols]
        for i, w in enumerate(self.widths):
            if w <= 0:
                continue
            hot = i > 0 and self.sort_key == self.cols[i - 1][0]
            h.create_rectangle(x, 0, x + w, hh, fill="#3a4258" if hot else self.HEAD_BG, outline=self.LINE, width=2)
            h.create_text(x + w / 2, hh / 2, text=self._fit(titles[i], w - 10, self.fb), font=self.fb,
                          fill="#ffd34d" if hot else "#e9edf5")
            x += w
        for r, row in enumerate(self.rows):
            key, vals, tag = row[0], row[1], row[2]
            cellfg = row[3] if len(row) > 3 else {}
            y0 = r * rh
            if tag == "sep":
                b.create_rectangle(0, y0, total_w, y0 + rh, fill="#16497a", outline="")
                b.create_text(16, y0 + rh / 2, text=str(vals[0] if vals else ""), font=self.fb, fill="#ffd34d", anchor="w")
                b.create_line(0, y0 + rh, total_w, y0 + rh, fill=self.LINE, width=2)
                continue
            bg, fg = self.COLORS.get(tag, self.COLORS["ok"])
            if key in self.selected:
                bg = "#1f5fae"
            b.create_rectangle(0, y0, total_w, y0 + rh, fill=bg, outline="")
            x = 0
            if self.checkbox:
                # checkbox (Bob jaisa safaid dabba)
                cx, cy = x + self.widths[0] / 2, y0 + rh / 2
                on = key in self.checked
                b.create_rectangle(cx - 10, cy - 10, cx + 10, cy + 10, fill="#2d7de0" if on else "#ffffff",
                                   outline="#cfd6e4", width=1)
                if on:
                    b.create_text(cx, cy, text="✔", fill="white", font=("Segoe UI", 11, "bold"))
            x += self.widths[0]
            for ci, v in enumerate(vals):
                w = self.widths[ci + 1]
                if self.align == "w" and ci > 0:
                    b.create_text(x + 8, y0 + rh / 2, text=self._fit(v, w - 14, self.f), font=self.f,
                                  fill=cellfg.get(ci, fg), anchor="w")
                else:
                    b.create_text(x + w / 2, y0 + rh / 2, text=self._fit(v, w - 12, self.f), font=self.f,
                                  fill=cellfg.get(ci, fg))
                x += w
            b.create_line(0, y0 + rh, total_w, y0 + rh, fill=self.LINE, width=2)
        x = 0
        n = len(self.rows)
        for w in self.widths:
            x += w
            b.create_line(x, 0, x, n * rh, fill=self.LINE, width=2)
        b.configure(scrollregion=(0, 0, total_w, max(n * rh, 1)))
        h.configure(scrollregion=(0, 0, total_w, hh))
        try:
            b.yview_moveto(ypos); self._xview("moveto", xpos)
        except Exception:
            pass

    def _row_at(self, e):
        y = self.body.canvasy(e.y); x = self.body.canvasx(e.x)
        r = int(y // self.rh)
        if 0 <= r < len(self.rows):
            return r, x
        return None, x

    def _col_at(self, x):
        acc = 0
        for i, w in enumerate(self.widths):
            if acc <= x < acc + w:
                return i - 1                    # -1 = checkbox
            acc += w
        return None

    def _hclick(self, e):
        ci = self._col_at(self.head.canvasx(e.x))
        if ci is None or ci < 0 or not self.on_sort:
            return
        k = self.cols[ci][0]
        self.sort_key = None if self.sort_key == k else k       # dobara click = pehle jaisa
        self.on_sort(self.sort_key)

    def _rclick(self, e):
        r, x = self._row_at(e)
        if r is None or not self.on_menu or self.rows[r][2] == "sep":
            return
        self.on_menu(self.rows[r], e)

    def _sel_set(self, keys):
        self.selected = set(keys)
        self._draw()
        if self.on_select:
            self.on_select(self.selected)

    def _drag(self, e):
        if not self.select or self._anchor is None:
            return
        r, x = self._row_at(e)
        if r is None:
            return
        i0, i1 = sorted((self._anchor, r))
        self._sel_set([self.rows[i][0] for i in range(i0, i1 + 1) if self.rows[i][2] != "sep"])

    def _click(self, e):
        r, x = self._row_at(e)
        if self.select and r is not None and self.rows[r][2] != "sep" and (not self.checkbox or x > self.widths[0]):
            key = self.rows[r][0]
            if e.state & 0x0004:                      # Ctrl: ek aur jodo / hatao
                self._sel_set(self.selected ^ {key}); self._anchor = r
            elif e.state & 0x0001 and self._anchor is not None:   # Shift: range
                i0, i1 = sorted((self._anchor, r))
                self._sel_set([self.rows[i][0] for i in range(i0, i1 + 1) if self.rows[i][2] != "sep"])
            else:
                self._anchor = r
                self._sel_set([key])
            return
        if r is None or not self.checkbox or not self.widths or x > self.widths[0] or self.rows[r][2] == "sep":
            return
        key = self.rows[r][0]
        if key in self.checked:
            self.checked.discard(key)
        else:
            self.checked.add(key)
        if self.on_check:
            self.on_check(self.checked)
        self._draw()

    def _dbl(self, e):
        r, x = self._row_at(e)
        if r is not None and self.widths and x > self.widths[0] and self.on_double and self.rows[r][2] != "sep":
            ci = self._col_at(x)
            try:
                self.on_double(self.rows[r], self.cols[ci][0] if ci is not None and ci >= 0 else None, e)
            except TypeError:
                self.on_double(self.rows[r])

    def cell_box(self, r, colkey):
        """(x, y, w, h) — canvas par cell ki jagah (edit box ke liye)."""
        ci = [k for k, _ in self.cols].index(colkey) + 1
        x = sum(self.widths[:ci]) - self.body.canvasx(0)
        y = r * self.rh - self.body.canvasy(0)
        return int(x), int(y), int(self.widths[ci]), int(self.rh)


class EditMenuMixin:
    def _install_edit_menu(self):
        """Har khaane mein right-click: Cut / Copy / Paste / Select all (Ctrl+V ki zaroorat nahi)."""
        m = tk.Menu(self, tearoff=0, bg="#ffffff", fg="#111111", activebackground="#2d7de0",
                    activeforeground="white", font=("Segoe UI", 11))
        self._edit_menu = m
        self._edit_target = None

        def do(ev_name):
            w = self._edit_target
            if not w:
                return
            try:
                w.focus_set()
                if ev_name == "selectall":
                    if isinstance(w, tk.Text):
                        w.tag_add("sel", "1.0", "end-1c")
                    else:
                        w.selection_range(0, "end"); w.icursor("end")
                elif ev_name == "<<Paste>>":
                    try:      # pehle select hua text hatao (Windows jaisa)
                        if isinstance(w, tk.Text):
                            w.delete("sel.first", "sel.last")
                        elif w.selection_present():
                            w.delete("sel.first", "sel.last")
                    except Exception:
                        pass
                    w.event_generate("<<Paste>>")
                else:
                    w.event_generate(ev_name)
            except Exception:
                pass
        m.add_command(label="✂  Cut", command=lambda: do("<<Cut>>"))
        m.add_command(label="⧉  Copy", command=lambda: do("<<Copy>>"))
        m.add_command(label="📋  Paste", command=lambda: do("<<Paste>>"))
        m.add_separator()
        m.add_command(label="Select all", command=lambda: do("selectall"))

        def popup(ev):
            self._edit_target = ev.widget
            try:
                st = str(ev.widget.cget("state"))
            except Exception:
                st = "normal"
            ro = st in ("disabled", "readonly")
            for i, lab in ((0, "cut"), (2, "paste")):
                try:
                    m.entryconfig(i, state="disabled" if ro else "normal")
                except Exception:
                    pass
            try:
                m.tk_popup(ev.x_root, ev.y_root)
            finally:
                m.grab_release()
            return "break"
        for cls in ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox"):
            try:
                self.bind_class(cls, "<Button-3>", popup, add="+")
            except Exception:
                pass


class App(EditMenuMixin, SourcesMixin, ProUIMixin, ApiPagesMixin, tk.Tk):
    def __init__(self):
        super().__init__()
        # Bob jaisa: har right-click menu safaid, saaf aur professional
        for k, v_ in (("*Menu.background", "#ffffff"), ("*Menu.foreground", "#111111"),
                      ("*Menu.activeBackground", "#2d7de0"), ("*Menu.activeForeground", "#ffffff"),
                      ("*Menu.font", "{Segoe UI} 11"), ("*Menu.relief", "flat"), ("*Menu.borderWidth", "1"),
                      ("*Menu.activeBorderWidth", "0")):
            try:
                self.option_add(k, v_)
            except Exception:
                pass
        self.title("DK Facebook Uploader")
        self.geometry("1240x720")
        try:
            self.state("zoomed")          # poori screen par khule
        except Exception:
            pass
        self.minsize(1000, 600)
        try:
            self.iconphoto(True, self._make_logo(48, "#ffffff"))
        except Exception:
            pass
        try:
            # DPI ke hisaab se + user ka Text size
            dpi = self.winfo_fpixels("1i")
            self.tk.call("tk", "scaling", (dpi / 72.0) * ui_zoom())
        except Exception:
            pass
        style = ttk.Style(self)
        apply_dark_theme(self, style)

        self.log_q = queue.Queue()
        self._install_edit_menu()
        migrate_page_names()
        migrate_profile_names()
        self.resume_events = {}
        self.workers = []
        self.stop_flag = threading.Event()
        self.ld_stop = threading.Event()     # LD working ka apna stop (web se alag)
        self._panels = []
        self._undo_stack = []
        self.log_buffer = []        # remote app ke liye recent log
        self.api_status_map = {}    # acc_id -> status text
        globals()["APP_INSTANCE"] = self
        self.img_check, self.img_empty = self._make_check_icons()
        # Checkbox par asli TICK (cross nahi) — apni image wala indicator
        try:
            style.element_create("tick.indicator", "image", self.img_empty, ("selected", self.img_check),
                                 sticky="w", width=int(26 * max(1, round(ui_px(self) * 0.75))))
            style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
                ("tick.indicator", {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"})]})]})])
        except Exception:
            pass
        try:
            def _circ(fill, dot):
                n = 18
                im = tk.PhotoImage(width=n, height=n)
                for yy in range(n):
                    for xx in range(n):
                        d = ((xx - 8.5) ** 2 + (yy - 8.5) ** 2) ** 0.5
                        if d <= 8.5:
                            c = "#4b5d7d" if d > 7.3 else (dot if (dot and d <= 4.2) else fill)
                            im.put(c, (xx, yy))
                return im
            self.img_r0, self.img_r1 = _circ("#1f2126", None), _circ("#1f2126", "#22c3e6")
            _f = max(1, int(round(ui_px(self) * 0.75)))
            if _f > 1:
                self.img_r0, self.img_r1 = self.img_r0.zoom(_f, _f), self.img_r1.zoom(_f, _f)
            style.element_create("dot.indicator", "image", self.img_r0, ("selected", self.img_r1),
                                 sticky="w", width=int(26 * max(1, round(ui_px(self) * 0.75))))
            style.layout("TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
                ("dot.indicator", {"side": "left", "sticky": ""}),
                ("Radiobutton.focus", {"side": "left", "sticky": "w", "children": [
                    ("Radiobutton.label", {"sticky": "nswe"})]})]})])
        except Exception:
            pass

        self._build_sidebar()
        self._build_statusbar()
        self.container = ttk.Frame(self.right)
        self.container.pack(fill="both", expand=True)
        self.pages = {}
        for name in ("Dashboard", "Accounts", "Proxy", "Sources", "Post", "API", "Interact", "LDPlayer", "Schedule",
                     "Logs", "Settings", "License", "Guide"):
            fr = ttk.Frame(self.container)
            fr.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[name] = fr
        self._build_dashboard_page()
        self._build_accounts_page()
        self._build_proxy_page()
        self._build_sources_page()
        self._build_logs_page()
        self._build_post_page()
        self._build_api_page()
        self._build_interact_page()
        self._build_ldwork_page()      # LDPlayer tab (list + working merged)
        self._build_schedule_page()
        self._build_settings_page()
        self._build_guide_page()
        self._build_license_page()
        self._build_logbar()
        self._show("Dashboard")
        self.after(400, self._license_gate)
        self.after(60 * 1000, self._auto_update_tick)      # khud update (default ON)
        self.after(300, lambda: self.state("zoomed") if os.name == "nt" else None)   # hamesha poori screen
        self.bind_all("<Control-z>", lambda e: self._undo_delete())

        if not PLAYWRIGHT_OK:
            self.log_q.put(T("NOTE: On the first START, required components will auto-install (internet needed).", "NOTE: Pehli dafa START par zaroori cheezein khud install hongi (internet chahiye)."))
        self._start_daily_watcher()
        self._setup_tray()
        try:
            if get_api_keys() or load_settings().get("captcha_compat80"):
                start_api_server(log=lambda m: self.log_q.put(m))
        except Exception:
            pass
        self._start_telegram()
        self._start_tunnel()
        self.after(200, self._drain_log)

    # ---------- Logo + icons ----------
    def _make_logo(self, size=34, bg="#2b2e35"):
        """Blue rounded square with white 'f' — clean Facebook-style logo.
        bg = corners ka color (jahan logo lagega us ka background)."""
        img = tk.PhotoImage(width=size, height=size)
        blue = "#1877f2"
        r = size * 0.22
        grid = []
        for y in range(size):
            row = []
            for x in range(size):
                corner_ok = True
                for cx, cy in [(r, r), (size - 1 - r, r), (r, size - 1 - r), (size - 1 - r, size - 1 - r)]:
                    if ((x < r and y < r) or (x > size - 1 - r and y < r) or
                            (x < r and y > size - 1 - r) or (x > size - 1 - r and y > size - 1 - r)):
                        if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
                            corner_ok = False
                row.append(blue if corner_ok else bg)
            grid.append(row)

        def setpx(x, y):
            if 0 <= x < size and 0 <= y < size:
                grid[y][x] = "#ffffff"
        # clean 'f': vertical stem + top hook + middle bar
        stem = int(size * 0.46)
        th = max(2, int(size * 0.09))
        for y in range(int(size * 0.26), int(size * 0.80)):
            for t in range(th):
                setpx(stem + t, y)
        for x in range(stem, int(size * 0.66)):            # top hook
            for t in range(th):
                setpx(x, int(size * 0.26) + t)
        for x in range(int(size * 0.32), int(size * 0.64)):  # middle bar
            for t in range(th):
                setpx(x, int(size * 0.47) + t)
        try:
            img.put(" ".join("{" + " ".join(r) + "}" for r in grid))
        except Exception:
            pass
        return img

    def _make_check_icons(self):
        """Checkbox ke liye asli image (font glyph ka masla khatam)."""
        size = 18
        def blank(border):
            g = [["#1f2126"] * size for _ in range(size)]
            for i in range(size):
                g[0][i] = g[size - 1][i] = border
                g[i][0] = g[i][size - 1] = border
            return g
        def to_img(g):
            im = tk.PhotoImage(width=size, height=size)
            try:
                im.put(" ".join("{" + " ".join(r) + "}" for r in g))
            except Exception:
                pass
            return im
        empty = to_img(blank("#4b5d7d"))
        g = blank("#22c3e6")
        green = "#34d399"
        pts = []
        for k in range(4):
            pts += [(4 + k, 8 + k), (4 + k, 9 + k)]
        for k in range(7):
            pts += [(7 + k, 11 - k), (7 + k, 12 - k)]
        for (x, y) in pts:
            if 0 <= x < size and 0 <= y < size:
                g[y][x] = green
        checked = to_img(g)
        f = max(1, int(round(ui_px(self) * 0.75)))
        if f > 1:
            checked, empty = checked.zoom(f, f), empty.zoom(f, f)
        return checked, empty

    # ---------- Top tabs ----------
    def _build_topbar(self):
        bar = tk.Frame(self, bg="#2b2e35"); bar.pack(fill="x")
        self._tab_btns = {}
        tabs = [("Accounts", "ACCOUNT MANAGEMENT"), ("Post", "POST (REELS/VIDEO/PHOTO)"),
                ("API", "API PAGES"),
                ("Interact", "INTERACT / GROUPS"),
                ("Schedule", "SCHEDULE"), ("Settings", "SETTINGS"), ("Guide", "GUIDE")]
        for key, label in tabs:
            b = tk.Button(bar, text=label, relief="flat", padx=18, pady=12, bd=0,
                          bg="#2b2e35", fg="#cfe0ff", activebackground="#2d7de0",
                          font=("Segoe UI", 12, "bold"), command=lambda k=key: self._show(k))
            b.pack(side="left")
            self._tab_btns[key] = b

    def _show_old(self, name):
        self.pages[name].tkraise()
        for k, b in self._tab_btns.items():
            if k == name:
                b.config(bg="#2d7de0", fg="white")
            else:
                b.config(bg="#2b2e35", fg="#cfe0ff")

    # ---------- Accounts page ----------
    def _build_accounts_page(self):
        f = self.pages["Accounts"]
        left = self._scroll_area(f, width=490)          # laal line tak (Danish) — table ko zyada jagah
        lg = ttk.LabelFrame(left, text=T("LOGIN SELECTED IDs", "LOGIN SELECTED IDs"))
        lg.pack(fill="x", pady=(0, 6))
        lr = ttk.Frame(lg); lr.pack(fill="x", padx=8, pady=3)
        ttk.Label(lr, text=T("Open at once:", "Aik waqt khulein:")).pack(side="left")
        self.login_threads = tk.StringVar(value="5")
        ttk.Combobox(lr, textvariable=self.login_threads, values=("1", "2", "3", "5", "10", "15", "20"),
                     width=5).pack(side="left", padx=4)
        self.login_detect = tk.IntVar(value=1)
        ttk.Checkbutton(lr, text=T("Detect pages", "Pages dhoondo"),
                        variable=self.login_detect).pack(side="left", padx=6)
        self.login_newid = tk.IntVar(value=0)
        ttk.Checkbutton(lr, text=T("New IDs", "New IDs"), variable=self.login_newid).pack(side="left", padx=6)
        lb = ttk.Frame(lg); lb.pack(fill="x", padx=8, pady=(8, 4))
        tk.Button(lb, text="▶  " + T("LOGIN selected IDs", "LOGIN selected IDs"), command=self._login_selected, bg="#1667d9",
                  fg="white", relief="flat", font=("Segoe UI", 12, "bold"), padx=8, pady=5, cursor="hand2").pack(side="left")
        tk.Button(lb, text="■  STOP", command=self._stop_all, bg="#8b1e2a", fg="white", relief="flat",
                  font=("Segoe UI", 12, "bold"), padx=8, pady=5, cursor="hand2").pack(side="left", padx=6)
        tk.Button(lb, text="📄  Pages", command=self._page_manager, bg="#18a058", fg="white", relief="flat",
                  font=("Segoe UI", 12, "bold"), padx=8, pady=5, cursor="hand2").pack(side="left")
        lb2 = ttk.Frame(lg); lb2.pack(fill="x", padx=8, pady=(4, 8))
        self._build_ipf_controls(lb2)
        ttk.Label(lb2, text="   ").pack(side="left")
        self._build_show_browser_controls(lb2)

        form = ttk.LabelFrame(left, text=T("Add / edit ID", "ID add / edit karein"))
        self.a_form = form
        form.pack(fill="x", anchor="w")

        self.a_name = self._row(form, T("Name:", "Name:"))
        self.a_email = self._row(form, T("Email / Phone:", "Email / Phone:"))
        self.a_pass = self._row(form, T("Password:", "Password:"), show=None)
        # Page name / ixBrowser / LDPlayer khaane hata diye (purana data mehfooz — sirf nazar nahi aate)
        self.a_page = tk.StringVar(); self.a_ix = tk.StringVar(); self.a_ld = tk.StringVar()
        _hidp = ttk.Frame(form)        # chhupa — proxy ka kaam Proxy Management mein (Danish)
        self.a_proxy = self._row(_hidp, T("Proxy (optional):", "Proxy (optional):"))
        self.a_twofa = self._row(form, T("2FA key:", "2FA key:"))
        self.a_uid = self._row(form, "UID:")
        pr_ = ttk.Frame(form)          # chhupa — profile table mein nazar aata hai (Danish)
        ttk.Label(pr_, text=T("Browser profile:", "Browser profile:"), width=18).pack(side="left")
        self.a_profile = tk.StringVar()
        self.a_profile_cb = ttk.Combobox(pr_, textvariable=self.a_profile, width=24, state="readonly")
        self.a_profile_cb.pack(side="left", fill="x", expand=True)
        _no_wheel(self.a_profile_cb)
        # Email2 / Group / Creation date / Country / DOB / Gender — table mein nazar aate hain; form se hata diye
        _hid = ttk.Frame(form)                                       # chhupa (pack nahi) — purana data mehfooz
        self.a_email2 = self._row(_hid, "e2"); self.a_group = self._row(_hid, "g")
        self.a_primary = self._row(_hid, "p"); self.a_created = self._row(_hid, "c")
        self.a_country = self._row(_hid, "co"); self.a_dob = self._row(_hid, "d"); self.a_gender = self._row(_hid, "ge")

        # Videos folder / Hashtags hata diye: videos page ke folder (Content Sources) se, caption + hashtags video ke saath
        self.a_folder = tk.StringVar()
        self.a_video_list = tk.Listbox(form, height=1, width=1)        # chhupa (pack nahi)

        dr = ttk.Frame(form)           # chhupa — daily videos Posting mein set hoti hain (Danish)
        ttk.Label(dr, text=T("DAILY max videos for this page (0=unlimited):", "Is page par DAILY max videos (0=unlimited):")).pack(side="left")
        self.a_daily = tk.StringVar(value="0")
        tk.Spinbox(dr, from_=0, to=1000, textvariable=self.a_daily, width=6).pack(side="left", padx=4)

        self.a_hash = tk.Text(form, height=1, width=1)                 # chhupa (pack nahi)

        btns = ttk.Frame(form); btns.pack(fill="x", padx=6, pady=6)
        self.a_save_btn = ttk.Button(btns, text=T("Save Changes", "Save Changes"), style="Accent.TButton", command=self._save_account)
        self.a_save_btn.pack(side="left")
        ttk.Button(btns, text=T("New / Clear", "New / Clear"), command=self._clear_form).pack(side="left", padx=3)
        ttk.Button(btns, text=T("ID History", "ID History"), command=self._show_id_history).pack(side="left", padx=3)
        ttk.Button(btns, text=T("IP check", "IP check"), command=self._check_ip_selected).pack(side="left", padx=3)

        # ---- ADD ACCOUNTS (Bob Prime jaisa: format khud chuno) ----
        imf = ttk.LabelFrame(left, text=T("ADD ACCOUNTS (.txt import — choose the column order)",
                                          "ADD ACCOUNTS (.txt import — columns ki tarteeb chuno)"))
        imf.pack(fill="x", pady=8, before=form)
        fr1 = ttk.Frame(imf); fr1.pack(fill="x", padx=8, pady=6)
        ttk.Label(fr1, text=T("Format:", "Format:")).pack(side="left")
        saved_fmt = [x for x in load_settings().get("import_fmt", ["Email", "Pass", "2FA"]) if x in IMPORT_SLOTS_UI][:3]
        if len(saved_fmt) < 3:
            saved_fmt = ["Email", "Pass", "2FA"]
        self.imp_fmt = []
        for k_ in range(3):
            v_ = tk.StringVar(value=saved_fmt[k_])
            cb_ = ttk.Combobox(fr1, textvariable=v_, values=IMPORT_SLOTS_UI, width=7, state="readonly")
            cb_.pack(side="left", padx=2); _no_wheel(cb_)
            self.imp_fmt.append(v_)
        fr2 = ttk.Frame(imf); fr2.pack(fill="x", padx=8, pady=6)
        self.imp_auto = tk.IntVar(value=1 if load_settings().get("import_auto", True) else 0)
        ttk.Checkbutton(fr2, text=T("Auto-detect format", "Format khud pehchano"), variable=self.imp_auto).pack(side="left")
        self.imp_profiles = tk.IntVar(value=1)
        ttk.Checkbutton(fr2, text=T("Own PRO per ID", "Har ID ka apna PRO"),
                        variable=self.imp_profiles).pack(side="left", padx=6)
        fr3 = ttk.Frame(imf); fr3.pack(fill="x", padx=8, pady=8)
        self.imp_group = tk.StringVar()          # Group box hata diya (Danish) — groups ab Active & Groups mein
        tk.Button(fr3, text="📄  " + T("Choose .txt & ADD NOW", ".txt chuno aur ADD NOW"), bg="#1667d9", fg="white",
                  relief="flat", font=("Segoe UI", 12, "bold"), padx=16, pady=5, cursor="hand2",
                  command=self._import_accounts_file).pack(side="left")
        fr4 = ttk.Frame(imf); fr4.pack(fill="x", padx=8, pady=6)
        ttk.Label(fr4, text=T("PRO profiles:", "PRO profiles:")).pack(side="left")
        self.prof_n = tk.StringVar(value="10")
        tk.Spinbox(fr4, from_=1, to=500, textvariable=self.prof_n, width=5).pack(side="left", padx=3)
        ttk.Button(fr4, text=T("Create profiles", "Profiles banao"), command=self._create_profiles).pack(side="left")

        self.acc_table = AccountPanel(f, self, on_start=None, show_delete=True, on_pick=self._load_account_into_form,
                                      detail=True)
        self._refresh_profiles_cb()

    def _scroll_area(self, parent, width=470, full=False):
        try:
            _dpi = self.winfo_fpixels("1i") / 96.0
        except Exception:
            _dpi = 1.0
        width = int(width * ui_zoom() * _dpi / 1.25)
        """Left side ko scroll wala banao (chhoti screen par sab nazar aaye)."""
        outer = ttk.Frame(parent)
        if full:
            outer.pack(fill="both", expand=True, padx=8, pady=4)
        else:
            outer.pack(side="left", fill="y", padx=8, pady=8)
        cv = tk.Canvas(outer, width=width, highlightthickness=0, bd=0, bg=PAL["bg"])
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        if full:
            cv.pack(side="left", fill="both", expand=True)
        else:
            cv.pack(side="left", fill="y", expand=False)
        def _wheel(e):
            step = int(-e.delta / 120) or (-1 if e.delta > 0 else 1)
            # mouse kisi table / text / list ke upar hai aur us mein scroll ki jagah hai -> sirf wahi scroll
            try:
                w = self.winfo_containing(e.x_root, e.y_root)
            except Exception:
                w = None
            while w is not None and w is not cv:
                if isinstance(w, (ttk.Treeview, tk.Text, tk.Listbox)):
                    try:
                        a, b = w.yview()
                        if a > 0.0 or b < 1.0:
                            return "break"          # table khud scroll karti hai (Tk), page nahi
                    except Exception:
                        pass
                    break
                try:
                    w = w.master
                except Exception:
                    break
            try:
                cv.yview_scroll(step, "units")
            except Exception:
                pass
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>", _wheel))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))
        return inner

    # ---------- Login selected IDs (pool) ----------
    def _login_selected(self):
        accs = self.acc_table.checked_accounts()
        if not accs:
            messagebox.showwarning(T("Wait", "Ruko"), T("Select IDs with ✔ in the table.", "Table mein ✔ se IDs chunein."))
            return
        try:
            n = max(1, int(self.login_threads.get().strip() or "5"))
        except ValueError:
            n = 5
        self._start_login_job(accs, n, bool(self.login_detect.get()))

    def _start_login_job(self, accs, threads=5, detect=True):
        self.stop_flag.clear()
        id_hist_new_run("Login")
        self.log_q.put(T(f"=== LOGIN START: {len(accs)} IDs, {threads} at once ===",
                         f"=== LOGIN START: {len(accs)} IDs, aik waqt {threads} ==="))
        mgr = threading.Thread(target=self._run_login_pool, args=(list(accs), threads, detect), daemon=True)
        mgr.start(); self.workers.append(mgr)

    def _ix_capture_click(self):
        self.log_q.put(T("Reading open ixBrowser profiles...", "Khule ixBrowser profiles parh rahe hain..."))
        def work():
            matched, unmatched = ix_capture_open_profiles()
            self.after(0, lambda: self._ix_capture_done(matched, unmatched))
        threading.Thread(target=work, daemon=True).start()

    def _ix_capture_done(self, matched, unmatched):
        for name, key in matched:
            self.log_q.put(T(f"ixBrowser profile linked: {name}", f"ixBrowser profile jur gaya: {name}"))
        if not matched and not unmatched:
            messagebox.showinfo("ixBrowser", T(
                "No open ixBrowser profile found.\nOpen the profiles in ixBrowser first (Open / Open in Batches), then press Capture again.",
                "Koi khula ixBrowser profile nahi mila.\nPehle ixBrowser mein profiles kholein (Open / Open in Batches), phir dobara Capture dabayein."))
            return
        if unmatched:
            self._ix_assign_dialog(unmatched)
        else:
            messagebox.showinfo("ixBrowser", T(f"{len(matched)} profile(s) linked. You can close them now — the app will open them itself.",
                                               f"{len(matched)} profile jur gaye. Ab inhe band kar sakte ho — app khud kholegi."))
        self._refresh_all_panels()

    def _ix_assign_dialog(self, unmatched):
        accs = load_accounts()
        names = [f"{a['name']}  <{a['email']}>" for a in accs]
        win = tk.Toplevel(self); win.title(T("Link ixBrowser profiles", "ixBrowser profiles jorein"))
        ttk.Label(win, text=T("These open profiles have no matching email. Choose the ID for each:",
                              "In khule profiles ka email match nahi hua. Har ek ke liye ID chunein:")).pack(anchor="w", padx=10, pady=8)
        vars_ = []
        for pr in unmatched:
            row = ttk.Frame(win); row.pack(fill="x", padx=10, pady=3)
            lbl = pr["fb_user"] or T("(no username saved in profile)", "(profile mein username nahi)")
            ttk.Label(row, text=f"{pr['key'][:8]}…  {lbl}", width=42).pack(side="left")
            v = tk.StringVar(); vars_.append((pr, v))
            ttk.Combobox(row, textvariable=v, values=names, width=40, state="readonly").pack(side="left", padx=4)
        def save():
            n = 0
            for pr, v in vars_:
                if v.get() in names:
                    a = accs[names.index(v.get())]
                    update_account(a["id"], ix_key=pr["key"]); n += 1
            win.destroy(); self._refresh_all_panels()
            self.log_q.put(T(f"{n} ixBrowser profile(s) linked.", f"{n} ixBrowser profile jur gaye."))
        ttk.Button(win, text=T("Save", "Save"), command=save).pack(pady=10)

    def _status_selected(self, pro, accs=None):
        accs = accs if accs is not None else self.acc_table.checked_accounts()
        if not accs:
            messagebox.showwarning(T("Wait", "Ruko"), T("Select IDs with ✔ in the table.", "Table mein ✔ se IDs chunein."))
            return
        try:
            n = max(1, int(self.login_threads.get().strip() or "3"))
        except ValueError:
            n = 3
        self.stop_flag.clear()
        what = "PROFESSIONAL MODE" if pro else "STATUS CHECK"
        self.log_q.put(f"=== {what}: {len(accs)} IDs ===")

        def one(acc):
            log = lambda m: self.log_q.put(m)
            bot = Automation(log=log, headless=False, browser_cfg=load_settings())
            try:
                bot.start(acc)
                if not bot.login(wait_for_2fa_callback=self._wait_2fa):
                    _st = bot.account_state()
                    self.after(0, lambda: self._set_status_all(acc["id"], _st)); return
                self.after(0, lambda: self._set_status_all(acc["id"], "Live"))
                if pro:
                    bot.act_professional_mode()
                else:
                    bot.check_page_status(False)
                self.after(0, self._refresh_all_panels)
            except Exception as e:
                log(f"[{acc['name']}] {e}")
            finally:
                time.sleep(2); bot.stop()

        def pool():
            if not ensure_runtime(log=lambda m: self.log_q.put(m)):
                return
            set_tile_count(min(n, len(accs)))
            act, pend = [], list(accs)
            while (pend or act) and not self.stop_flag.is_set():
                act = [t for t in act if t.is_alive()]
                while pend and len(act) < n and not self.stop_flag.is_set():
                    t = threading.Thread(target=one, args=(pend.pop(0),), daemon=True); t.start(); act.append(t)
                    self.stop_flag.wait(random.uniform(4, 10))
                time.sleep(2)
            self.log_q.put(f"=== {what} finished ===")
        threading.Thread(target=pool, daemon=True).start()

    def _set_status_all(self, acc_id, text):
        for p in self._panels:
            try:
                p.set_status(acc_id, text)
            except Exception:
                pass

    def _new_id_tasks(self, bot, acc):
        """Nayi ID (Login par 'New IDs' tick): photo ke saath check-in post, bina photo check-in post,
        groups ke members mein se 4 larkon ko friend request."""
        log = lambda m: self.log_q.put(m)
        st = load_active_settings() or {}
        folder = ((st.get("checkin") or {}).get("folder") or (st.get("photo_post") or {}).get("folder") or "").strip()
        if not folder:
            folder = default_photo_dir()        # folder set nahi — Downloads\\USA (muft photos khud aayengi)
        log(T(f"[{acc['name']}] New ID tasks...", f"[{acc['name']}] Nayi ID ke kaam..."))
        steps = [("photo check-in", lambda: (bot.act_checkin_post(photo_folder=folder, with_photo=bool(folder), do_checkin=True)
                                                  and getattr(bot, "_last_post_photo", False))),
                 ("check-in", lambda: bot.act_checkin_post(do_checkin=True, with_photo=False)),
                 ("friend requests", lambda: bot.act_add_friends_new_id(4))]
        missed = []
        for name, fn in steps:
            if self.stop_flag.is_set():
                missed.append(name + " (stopped)"); continue
            try:
                ok = fn()
                if ok is False or ok == 0:
                    missed.append(name)
            except Exception as e:
                missed.append(f"{name}: {str(e)[:60]}")
            time.sleep(random.uniform(20, 45))         # insaan ki tarah kaamon ke beech waqfa
        if missed:
            add_id_history(acc["id"], "Error", "Not done: " + ", ".join(missed))
            log(T(f"[{acc['name']}] New ID: not done — {', '.join(missed)}", f"[{acc['name']}] New ID: nahi hua — {', '.join(missed)}"))
        else:
            add_id_history(acc["id"], "All done")
            log(T(f"[{acc['name']}] New ID: ALL DONE ✔ (photo check-in, check-in, friend requests)",
                  f"[{acc['name']}] New ID: ALL DONE ✔"))

    def _run_login_pool(self, accs, limit, detect):
        log = lambda m: self.log_q.put(m)
        set_tile_count(min(limit, len(accs)))
        if not ensure_runtime(log=log):
            return
        active, pending = [], list(accs)
        while (pending or active) and not self.stop_flag.is_set():
            active = [t for t in active if t.is_alive()]
            while pending and len(active) < limit and not self.stop_flag.is_set():
                acc = pending.pop(0)
                t = threading.Thread(target=self._run_login_one, args=(acc, detect), daemon=True)
                t.start(); active.append(t); self.workers.append(t)
                time.sleep(2)
            time.sleep(2)
        log(T("=== LOGIN finished ===", "=== LOGIN khatam ==="))
        self.after(0, self._refresh_all_panels)

    def _run_login_one(self, acc, detect):
        log = lambda m: self.log_q.put(m)
        bot = Automation(log=log, headless=False, browser_cfg=load_settings())
        self.after(0, lambda: self._set_status_all(acc["id"], "Login..."))
        vpn_note = ""
        try:
            acc, vpn_note = wg_heal(acc, log)
            if vpn_note:
                self.after(0, self._refresh_all_panels)
            bot.start(acc)
            if not bot.login(wait_for_2fa_callback=self._wait_2fa):
                st, issue = login_issue(bot)
                self.after(0, lambda: self._set_status_all(acc["id"], st))
                update_account(acc["id"], status=st)
                add_id_history(acc["id"], "Login failed", issue)
                return
            self.after(0, lambda: self._set_status_all(acc["id"], "Live"))
            try:
                _uid = bot._fb_uid()
                if _uid:
                    update_account(acc["id"], uid=_uid, status="Live")
            except Exception:
                pass
            add_id_history(acc["id"], _login_hist(bot), ""); _safe_call(save_login_cookies, bot.context, acc)
            if not self.stop_flag.is_set():
                try:      # insaan ki tarah thora feed scroll, phir details
                    bot.page.goto(FB_HOME, wait_until="domcontentloaded")
                    time.sleep(random.uniform(1.5, 3))
                    bot._scroll_for(random.uniform(4, 8))
                except Exception:
                    pass
                try:
                    bot.detect_profile_info()
                except Exception:
                    pass
                a2 = get_account(acc["id"]) or {}
                if (a2.get("_noname") or not str(a2.get("name", "")).strip() or not a2.get("uid")) and not self.stop_flag.is_set():
                    # naam / UID nahi mila — isi browser mein dobara (ID dobara chalani na pare)
                    log(T(f"[{acc['name']}] Name/UID missing — reading the profile again...",
                          f"[{acc['name']}] Naam/UID nahi mila — profile dobara parh raha hoon..."))
                    try:
                        _u = bot._fb_uid()
                        if _u and not a2.get("uid"):
                            update_account(acc["id"], uid=_u)
                        time.sleep(random.uniform(3, 5))
                        bot.detect_profile_info()
                    except Exception:
                        pass
                try:
                    bot.check_primary_location()
                except Exception:
                    pass
                self.after(0, self._refresh_all_panels)
            if detect and not self.stop_flag.is_set():
                pages = bot.detect_pages()
                if pages:
                    set_account_pages(acc["id"], pages)
                self.after(0, self._refresh_all_panels)
            if getattr(self, "login_newid", None) is not None and self.login_newid.get() and not self.stop_flag.is_set():
                self._new_id_tasks(bot, acc)
        except Exception as e:
            log(T(f"[{acc['name']}] Login error: {e}", f"[{acc['name']}] Login error: {e}"))
            es = str(e)
            if "could not be checked" in es or "check nahi hua" in es:
                st, issue = "VPN error", (vpn_note or "VPN/IP check failed") + " — Facebook not opened"
            elif "BLOCK IP" in es:
                st, issue = "Blocked IP", "Blocked country IP — Facebook not opened"
            else:
                st, issue = "Error", es[:120]
            self.after(0, lambda: self._set_status_all(acc["id"], st))
            _safe_call(lambda: update_account(acc["id"], status=st))
            _safe_call(add_id_history, acc["id"], "Login failed", issue)
        finally:
            time.sleep(3); bot.stop()

    def _pick_account_folder(self):
        d = filedialog.askdirectory(title=T("Videos folder", "Videos folder"))
        if d:
            self.a_folder.set(d); self._refresh_folder_videos()

    def _refresh_folder_videos(self):
        self.a_video_list.delete(0, tk.END)
        folder = self.a_folder.get().strip()
        vids = list_media_in_folder(folder, "video") + list_media_in_folder(folder, "photo")
        for p in vids:
            self.a_video_list.insert(tk.END, os.path.basename(p))
        if not vids and folder:
            self.a_video_list.insert(tk.END, T("(folder empty or invalid path)", "(folder khali ya galat path)"))

    def _edit_popup(self, a, many=None):
        """Bob jaisa 'Edit Account': chuni hui IDs / khaali browsers ki table, .txt import ya paste, Add Now."""
        lst = [x for x in (many or []) if x] or ([a] if a else [])
        allacc = load_accounts()
        if not lst:
            lst = [x for x in allacc if x.get("empty")]
        w = tk.Toplevel(self); w.title("Edit Account"); w.configure(bg="#23272f")
        try:
            w.geometry("900x600+80+60"); w.minsize(640, 360)
        except Exception:
            pass
        tk.Label(w, text="  ✚  Edit Account", bg="#0b5cb8", fg="white", font=("Segoe UI", 16), anchor="w").pack(fill="x", ipady=8)
        tb = tk.Frame(w, bg="#23272f"); tb.pack(fill="x", padx=12, pady=10)
        F = ("Segoe UI", 12); FB = ("Segoe UI", 12, "bold")
        rows = []
        for x in lst:
            prof = str(x.get("profile", "") or "")
            rows.append({"acc": x, "browser": prof[1:] if prof[:1].upper() == "P" else prof,
                         "uid": x.get("uid", "") or "", "email": "" if x.get("empty") else (x.get("email", "") or ""),
                         "password": x.get("password", "") or "", "twofa": x.get("twofa", "") or "", "dirty": False})
        sepv = tk.StringVar(value="|")
        fmt = [tk.StringVar(value="Email"), tk.StringVar(value="Pass"), tk.StringVar(value="2FA")]
        cols = [("no", "No."), ("browser", "Browser"), ("uid", "UID"), ("email", "Email"), ("password", "Pass"), ("twofa", "2FA")]
        status = tk.Label(w, text="", bg="#23272f", fg="#9fb0cc", font=("Segoe UI", 10), anchor="w")

        def draw():
            tbl.selected = {k for k in tbl.selected if k.startswith("r") and int(k[1:]) < len(rows)}
            tbl.set_rows([(f"r{i}", [i + 1, r["browser"] or "—", r["uid"], r["email"], r["password"], r["twofa"]], "ok",
                           ({k_: "#7dff9a" for k_ in range(6)} if r["dirty"] else {}))
                          for i, r in enumerate(rows)])
            upd_status()

        def upd_status(*_):
            status.config(text=T(f"{len(rows)} row(s) · {len(tbl.selected)} selected · "
                                 f"{sum(1 for r in rows if r['dirty'])} changed — press Add Now to save",
                                 f"{len(rows)} rows · {len(tbl.selected)} select · "
                                 f"{sum(1 for r in rows if r['dirty'])} badli — Add Now se save"))

        def parse_lines(text):
            import re as _re
            sp = sepv.get()
            out = []
            for ln in text.splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                if sp == "Tab":
                    parts = ln.split("\t")
                elif sp == "Space":
                    parts = _re.split(r"\s+", ln)
                else:
                    parts = ln.split(sp)
                parts = [p_.strip() for p_ in parts]
                rec = {}
                for k_, fv in enumerate(fmt):
                    key = {"Email": "email", "UID": "uid", "Pass": "password", "2FA": "twofa"}.get(fv.get())
                    if key and k_ < len(parts):
                        rec[key] = parts[k_]
                if rec.get("email", "").isdigit() and not rec.get("uid"):
                    rec["uid"] = rec["email"]; rec["email"] = ""     # UID email ki jagah diya
                out.append(rec)
            return out

        def sel_idx():
            return sorted(int(x[1:]) for x in tbl.selected)

        def new_row():
            return {"acc": None, "browser": "", "uid": "", "email": "", "password": "", "twofa": "", "dirty": False}

        def fill(recs):
            """Pehle chuni hui rows (upar se), warna khaali rows, phir nayi rows."""
            si = sel_idx()
            if si:
                order = [rows[i] for i in range(si[0], len(rows))]
            else:
                order = [r for r in rows if not (r["email"] or r["uid"])]
            i = 0
            for rec in recs:
                if i < len(order):
                    r = order[i]
                else:
                    r = new_row(); rows.append(r)
                for k_, v_ in rec.items():
                    r[k_] = v_
                r["dirty"] = True; i += 1
            draw()

        def paste_field(key):
            try:
                vals = [x.strip() for x in w.clipboard_get().splitlines() if x.strip()]
            except Exception:
                vals = []
            si = sel_idx() or [0]
            start = si[0]
            for k_, v_ in enumerate(vals):
                j = start + k_
                while j >= len(rows):
                    rows.append(new_row())
                rows[j][key] = v_; rows[j]["dirty"] = True
            draw()

        def add_rows(n):
            for _ in range(n):
                rows.append(new_row())
            draw()
            tbl.body.yview_moveto(1.0)

        def remove_rows():
            for i in reversed(sel_idx()):
                rows.pop(i)
            tbl.selected = set(); draw()

        def clear_field(key):
            for i in sel_idx():
                r = rows[i]
                for k_ in (("uid", "email", "password", "twofa") if key == "all" else (key,)):
                    r[k_] = ""
                r["dirty"] = True
            draw()

        def do_import():
            path = filedialog.askopenfilename(parent=w, filetypes=[("Text", "*.txt"), ("All", "*.*")])
            if path:
                try:
                    fill(parse_lines(open(path, encoding="utf-8", errors="ignore").read()))
                except Exception as e:
                    messagebox.showerror("Import", str(e), parent=w)

        def do_paste(_e=None):
            try:
                fill(parse_lines(w.clipboard_get()))
            except Exception:
                pass
            return "break"

        def add_now():
            accs = load_accounts(); by_id = {x["id"]: x for x in accs}; n = 0
            for r in rows:
                if not r["dirty"]:
                    continue
                email = (r["email"] or "").strip(); uid = (r["uid"] or "").strip()
                if not (email or uid):
                    continue
                a0 = r["acc"]
                if a0 and a0["id"] in by_id:
                    rec = by_id[a0["id"]]
                    if rec.get("empty"):
                        new_id = (email or uid).lower()
                        if new_id in by_id and by_id[new_id] is not rec:
                            continue                     # ye ID pehle se kisi aur row mein hai
                        rec.pop("empty", None)
                        rec["id"] = new_id; rec["status"] = ""
                        rec["name"] = ""                  # naam login par Facebook se aayega (Danish)
                    rec["email"] = email; rec["uid"] = uid
                    rec["password"] = r["password"]; rec["twofa"] = (r["twofa"] or "").replace(" ", "")
                    if r["browser"]:
                        newp = r["browser"] if not r["browser"].isdigit() else f"P{int(r['browser']):02d}"
                        other = next((x for x in accs if x is not rec and not x.get("empty")
                                      and (x.get("profile") or "") == newp), None)
                        if other:
                            messagebox.showwarning("Edit Account", T(
                                f"PRO {prof_disp(newp)} already belongs to {other.get('name') or other.get('email')}. "
                                f"{rec.get('email')} keeps PRO {prof_disp(rec.get('profile'))}.",
                                f"PRO {prof_disp(newp)} pehle se {other.get('name') or other.get('email')} ka hai. "
                                f"{rec.get('email')} apne PRO {prof_disp(rec.get('profile'))} par hi rahegi."), parent=w)
                        elif newp != (rec.get("profile") or ""):
                            oldp = rec.get("profile") or ""
                            if move_profile_browser(oldp, newp, lambda m: self.log_q.put(m)):
                                rec["profile"] = newp
                                if oldp and not any((x.get("profile") or "") == oldp for x in accs if x is not rec):
                                    accs.append(_empty_row(oldp))        # purana number khaali line ban kar rahe
                            else:
                                messagebox.showwarning("Edit Account", T(
                                    f"Could not move browser {prof_disp(oldp)} → {prof_disp(newp)} (close its browser first).",
                                    f"Browser {prof_disp(oldp)} → {prof_disp(newp)} nahi gaya (pehle us ka browser band karein)."), parent=w)
                    n += 1
                else:
                    save_accounts(accs)
                    add_account("", email or uid, r["password"], "",
                                twofa=(r["twofa"] or "").replace(" ", ""))
                    if uid:
                        update_account((email or uid).lower(), uid=uid)
                    accs = load_accounts(); by_id = {x["id"]: x for x in accs}; n += 1
            save_accounts(accs)
            self._refresh_all_panels()
            self.log_q.put(T(f"[Edit Account] {n} ID(s) saved.", f"[Edit Account] {n} IDs save ho gayin."))
            for r in rows:
                r["dirty"] = False
            draw()
            messagebox.showinfo("Edit Account", T(f"{n} ID(s) added / saved.", f"{n} IDs add / save ho gayin."), parent=w)

        def btn(parent, text, cmd, bg="#1667d9"):
            return tk.Button(parent, text=text, command=cmd, bg=bg, fg="white", relief="flat", font=FB, padx=12, pady=3,
                             cursor="hand2", activebackground="#0f4fa8", activeforeground="white")
        btn(tb, "⬇ Add Now", add_now).pack(side="right")     # pehle pack — chhoti khidki mein bhi nazar aaye
        btn(tb, "📄 Import .txt", do_import).pack(side="left")
        sc = ttk.Combobox(tb, textvariable=sepv, values=["|", ":", ";", ",", "Tab", "Space"], width=5, state="readonly", font=F)
        sc.pack(side="left", padx=8); _no_wheel(sc)
        tk.Label(tb, text=T("Format:", "Format:"), bg="#23272f", fg="white", font=F).pack(side="left", padx=(8, 4))
        for k_, fv in enumerate(fmt):
            cb_ = ttk.Combobox(tb, textvariable=fv, values=["Email", "UID", "Pass", "2FA", "—"], width=6, state="readonly", font=F)
            cb_.pack(side="left"); _no_wheel(cb_)
            if k_ < 2:
                tk.Label(tb, text=" | ", bg="#23272f", fg="white", font=FB).pack(side="left")
        tk.Label(w, text=T("Ctrl+V pastes lines · double-click a cell to edit · right-click for more · drag / Shift / Ctrl to select",
                           "Ctrl+V se lines paste · khane par double-click se badlein · right-click se aur options · drag / Shift / Ctrl se select"),
                 bg="#23272f", fg="#9fb0cc", font=("Segoe UI", 10), wraplength=860, justify="left").pack(anchor="w", padx=12)

        # --- table: Bob jaisi — har khane ke beech lines; No. aur PRO patle aur saath saath, UID thore faasle par ---
        tf = tk.Frame(w, bg="#23272f"); tf.pack(fill="both", expand=True, padx=10, pady=(6, 4))
        ekeys = ["no", "browser", "uid", "email", "password", "twofa"]
        tbl = LVTable(tf, [("no", "No."), ("browser", "PRO"), ("uid", "UID"), ("email", "Email"), ("password", "Pass"),
                           ("twofa", "2FA")], checkbox=False, select=True, align="w", font_size=11, row_scale=1.75,
                      widths={"no": 52, "browser": 56, "uid": 165, "email": 250, "password": 165, "twofa": 260},
                      fixed=("no", "browser", "uid"), on_select=upd_status)
        tbl.pack(fill="both", expand=True)

        active = {"save": None}

        def edit(row, key, e=None):
            if active["save"]:
                active["save"]()
            if not key or key == "no":
                return
            i = int(row[0][1:]); r = rows[i]
            x, y, cw, chh = tbl.cell_box(i, key)
            var = tk.StringVar(value=r[key])
            ent = tk.Entry(tbl.body, textvariable=var, font=("Segoe UI", 12))
            def save(_e=None):
                if active["save"] is not save:
                    return
                active["save"] = None
                if var.get().strip() != r[key]:
                    r[key] = var.get().strip(); r["dirty"] = True
                try:
                    ent.destroy()
                except Exception:
                    pass
                draw()
            active["save"] = save
            ent.bind("<Return>", save); ent.bind("<FocusOut>", save)
            ent.bind("<Escape>", lambda _e: (active.update(save=None), ent.destroy()))
            ent.place(x=x, y=y, width=cw, height=chh); ent.focus_set(); ent.select_range(0, "end")
        tbl.on_double = edit

        def menu(row, e):
            if row[0] not in tbl.selected:
                tbl._sel_set([row[0]])
            m = tk.Menu(w, tearoff=0, font=("Segoe UI", 11))
            m.add_command(label="📋  Paste Clipboard", command=do_paste)
            pm = tk.Menu(m, tearoff=0, font=("Segoe UI", 11))
            for lab, k_ in (("UID", "uid"), ("Email", "email"), ("Password", "password"), ("2FA", "twofa")):
                pm.add_command(label=lab, command=lambda k_=k_: paste_field(k_))
            m.add_cascade(label="📋  Paste", menu=pm)
            m.add_separator()
            am = tk.Menu(m, tearoff=0, font=("Segoe UI", 11))
            for n_ in (1, 5, 10, 20):
                am.add_command(label=f"{n_} row(s)", command=lambda n_=n_: add_rows(n_))
            m.add_cascade(label="➕  Add", menu=am)
            m.add_command(label="⊖  Remove", command=remove_rows)
            cm = tk.Menu(m, tearoff=0, font=("Segoe UI", 11))
            for lab, k_ in (("UID", "uid"), ("Email", "email"), ("Password", "password"), ("2FA", "twofa"), ("All", "all")):
                cm.add_command(label=lab, command=lambda k_=k_: clear_field(k_))
            m.add_cascade(label="🗑  Clear", menu=cm)
            m.add_separator()
            m.add_command(label=T("Select all", "Sab select"), command=lambda: tbl._sel_set([f"r{i}" for i in range(len(rows))]))
            try:
                m.tk_popup(e.x_root, e.y_root)
            finally:
                m.grab_release()
        tbl.on_menu = menu
        status.pack(fill="x", padx=12, pady=(0, 8))
        w.bind("<Control-v>", do_paste); w.bind("<Control-V>", do_paste)
        w.bind("<Control-a>", lambda e: (tbl._sel_set([f"r{i}" for i in range(len(rows))]), "break")[1])
        # kahin aur click -> khula edit khana band + save
        tbl.body.bind("<Button-1>", lambda e: active["save"] and active["save"](), add="+")
        tbl.head.bind("<Button-1>", lambda e: active["save"] and active["save"](), add="+")
        # window bari/chhoti karte hi table saath saath phaile
        tbl.body.bind("<Configure>", lambda e: tbl.rows and _debounce(tbl.body, lambda: tbl.set_rows(tbl.rows)), add="+")
        draw()
        # khulte hi: No. se 2FA tak poora nazar aaye, aur ~14 IDs
        try:
            w.update_idletasks()
            _sc = max(1.0, tbl.f.measure("0000000000") / 85.0)
            ww = int(sum(tbl.fixed_w.values()) * _sc) + 60       # sirf zaroorat jitni chaurai
            hh = tbl.hh + tbl.rh * 14 + tb.winfo_reqheight() + 150
            sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
            w.geometry(f"{min(ww, sw - 40)}x{min(hh, sh - 80)}+{max(10, (sw - ww) // 2)}+40")
        except Exception:
            pass

    def _auto_row(self, parent, label):
        """Sirf dikhane ke liye — bot khud bharta hai."""
        row = ttk.Frame(parent); row.pack(fill="x", padx=8, pady=2)
        ttk.Label(row, text=label, width=18).pack(side="left")
        var = tk.StringVar()
        ttk.Entry(row, textvariable=var, width=26, state="readonly").pack(side="left", fill="x", expand=True)
        ttk.Label(row, text=" auto", style="Muted.TLabel").pack(side="left")
        return var

    def _row(self, parent, label, show=None):
        row = ttk.Frame(parent); row.pack(fill="x", padx=8, pady=3)
        ttk.Label(row, text=label, width=12).pack(side="left")
        var = tk.StringVar()
        ttk.Entry(row, textvariable=var, show=show, width=22).pack(side="left", fill="x", expand=True)
        return var

    def _clear_form(self):
        for v in (self.a_name, self.a_email, self.a_pass, self.a_page, self.a_ix, self.a_proxy, self.a_twofa, self.a_ld, self.a_folder, self.a_daily,
                  self.a_uid, self.a_email2, self.a_profile, self.a_group, self.a_primary, self.a_created,
                  self.a_country, self.a_dob, self.a_gender):
            v.set("")
        self.a_daily.set("0")
        self._editing_id = None
        try:
            self.a_form.config(text=T("Add / edit ID", "ID add / edit karein"))
            self.a_save_btn.config(text=T("Save ID", "Save ID"))
        except Exception:
            pass
        self.a_hash.delete("1.0", tk.END)
        self.a_video_list.delete(0, tk.END)

    def _load_account_into_form(self, a):
        self._editing_id = a.get("id")
        try:
            self.a_form.config(text=T(f"✎ EDITING: {(a.get('name') or a.get('email') or '')[:28]}",
                                      f"✎ EDIT: {(a.get('name') or a.get('email') or '')[:28]}"))
            self.a_save_btn.config(text=T("SAVE CHANGES", "SAVE CHANGES"))
            self._show("Accounts")
        except Exception:
            pass
        self.a_name.set(a.get("name", "")); self.a_email.set(a.get("email", ""))
        self.a_pass.set(a.get("password", "")); self.a_page.set(a.get("page_name", ""))
        self.a_ix.set(a.get("ix_profile", "")); self.a_proxy.set(a.get("proxy", ""))
        self.a_twofa.set(a.get("twofa", "")); self.a_ld.set(a.get("ld_index", ""))
        self.a_folder.set(a.get("folder", ""))
        for var, key in ((self.a_uid, "uid"), (self.a_email2, "email2"), (self.a_profile, "profile"),
                         (self.a_group, "group"), (self.a_primary, "primary_loc"), (self.a_created, "created"),
                         (self.a_country, "country"), (self.a_dob, "dob"), (self.a_gender, "gender")):
            var.set(a.get(key, ""))
        self.a_daily.set(str(get_page_daily_limit(a.get("page_name", ""))))
        self.a_hash.delete("1.0", tk.END)
        self.a_hash.insert("1.0", get_hashtags_for_page(a.get("page_name", "")))
        self._refresh_folder_videos()

    def _save_account(self):
        if not self.a_email.get().strip() or not self.a_pass.get().strip():
            messagebox.showwarning(T("Wait", "Ruko"), T("Email and password are required.", "Email aur password zaroori hain."))
            return
        # ek browser profile sirf EK ID ka — doosri ID ka profile ho to rok do (cookies mil jayengi)
        prof = self.a_profile.get().strip()
        me = getattr(self, "_editing_id", None) or self.a_email.get().strip().lower()
        if prof:
            other = next((x for x in load_accounts() if x.get("profile") == prof and x.get("id") != me), None)
            if other:
                messagebox.showerror(T("Profile in use", "Profile pehle se istemaal mein"),
                                     T(f"Browser profile {prof} already belongs to {other.get('name') or other.get('email')}.\n"
                                       f"One profile = one ID only. Choose a free profile.",
                                       f"Browser profile {prof} pehle se {other.get('name') or other.get('email')} ka hai.\n"
                                       f"Ek profile = sirf ek ID. Koi khaali profile chunein."))
                return
        page = self.a_page.get().strip()
        old_id = getattr(self, "_editing_id", None)
        new_id = self.a_email.get().strip().lower()
        if old_id and old_id != new_id:
            # email badli: purani entry ki saari maloomat (pages, status, profile...) nayi ID par le jao
            old = get_account(old_id) or {}
            accs = [x for x in load_accounts() if x.get("id") != old_id]
            save_accounts(accs)
            carry = {k: v for k, v in old.items() if k not in ("id", "email")}
        else:
            carry = {}
        aid = add_account(self.a_name.get(), self.a_email.get(),
                          self.a_pass.get(), page, self.a_proxy.get(), self.a_ix.get(),
                          self.a_folder.get(), self.a_twofa.get(), self.a_ld.get())
        _upd = {"email2": self.a_email2.get().strip(), "last_update": _now_str()[:16]}
        if self.a_uid.get().strip().isdigit():
            _upd["uid"] = self.a_uid.get().strip()
        if self.a_profile.get().strip():
            _upd["profile"] = self.a_profile.get().strip()
        update_account(aid, **_upd)
        if not (get_account(aid) or {}).get("profile"):
            profiles_auto_assign({aid})
        if carry:
            keep = {k: v for k, v in carry.items() if k not in (
                "name", "password", "page_name", "proxy", "ix_profile", "folder", "twofa", "ld_index", "email2",
                "last_update")}
            update_account(aid, **keep)
        self.log_q.put(T(f"ID saved: {self.a_name.get() or self.a_email.get()}", f"ID save ho gayi: {self.a_name.get() or self.a_email.get()}"))
        if page:
            set_hashtags_for_page(page, self.a_hash.get("1.0", tk.END))
            try:
                set_page_daily_limit(page, int(self.a_daily.get().strip() or "0"))
            except ValueError:
                pass
        self._clear_form()
        self._refresh_all_panels()

    def _busy(self):
        """Koi kaam (posting/active/login) chal raha hai?"""
        try:
            return any(t.is_alive() for t in self.workers)
        except Exception:
            return False

    def _auto_update_tick(self):
        """Har 15 min: nayi version ho aur koi kaam na chal raha ho to KHUD update + restart."""
        def work():
            try:
                if not load_settings().get("auto_update", True) or not getattr(sys, "frozen", False):
                    return
                has, latest, _ = check_update()
                if not has:
                    return
                if self._busy():
                    self.log_q.put(T(f"Update {latest} ready — will install when current work finishes.",
                                     f"Update {latest} tayyar — kaam khatam hote hi lagegi."))
                    return
                self.log_q.put(T(f"Auto-update: installing {latest}...", f"Auto-update: {latest} lag rahi hai..."))
                res = do_update(log=lambda m: self.log_q.put(m))
                if res == "restart_exe":
                    self.after(0, lambda: (wg_stop_all(), self.destroy(), os._exit(0)))
            except Exception as e:
                self.log_q.put(f"auto-update: {e}")
        threading.Thread(target=work, daemon=True).start()
        self.after(15 * 60 * 1000, self._auto_update_tick)

    def _restart_app(self):
        """App band kar ke khud dobara kholo."""
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("_MEI", "_PYI", "PYINSTALLER"))}
        env.pop("TCL_LIBRARY", None); env.pop("TK_LIBRARY", None)
        if getattr(sys, "frozen", False):
            cmd = f'timeout /t 3 /nobreak >nul & start "" "{sys.executable}"'
        else:
            cmd = f'timeout /t 3 /nobreak >nul & start "" "{sys.executable}" "{os.path.abspath(__file__)}"'
        try:
            subprocess.Popen(["cmd", "/c", cmd], env=env, **_NOWIN)
        except Exception:
            pass
        try:
            self.destroy()
        finally:
            os._exit(0)

    def _refresh_profiles_cb(self):
        try:
            self.a_profile_cb.config(values=[""] + profiles_list())
        except Exception:
            pass

    def _create_profiles(self):
        """Khaali browser profiles = Accounts mein khaali rows (ID baad mein import par khud inhi mein bharti hai)."""
        n = self._iv(self.prof_n.get()) or 1
        before = set(profiles_list())
        profiles_create(n); self._refresh_profiles_cb()
        new = [p for p in profiles_list() if p not in before]
        accs = load_accounts()
        used = {a.get("profile") for a in accs if a.get("profile")}
        for pname in new:
            if pname in used:
                continue
            accs.append({"id": f"empty:{pname}", "empty": True, "name": "", "email": "", "password": "",
                         "page_name": "", "proxy": "", "ix_profile": "", "folder": "", "twofa": "", "ld_index": "",
                         "profile": pname, "status": "Empty", "created": _now_str()[:16]})
        save_accounts(accs)
        self._refresh_all_panels()
        self.log_q.put(T(f"{n} browser profile(s) created. Total: {len(profiles_list())}",
                         f"{n} browser profile ban gaye. Kul: {len(profiles_list())}"))

    def _assign_profiles(self):
        ids = set(self.acc_table.checked) or None
        n = profiles_auto_assign(ids)
        self._refresh_profiles_cb(); self._refresh_all_panels()
        self.log_q.put(T(f"{n} ID(s) placed into browser profiles.", f"{n} IDs browser profiles mein chali gayin."))

    def _export_accounts(self, mode):
        accs = self.acc_table.checked_accounts() or load_accounts()
        ext = {"full": ".csv", "txt": ".txt", "uid": ".txt"}[mode]
        path = filedialog.asksaveasfilename(defaultextension=ext, initialfile=f"accounts_{mode}_{_today_str()}{ext}",
                                            filetypes=[("CSV / Excel", "*.csv"), ("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        n = export_accounts(path, accs, mode)
        self.log_q.put(T(f"Exported {n} ID(s) → {path}", f"{n} IDs export → {path}"))
        messagebox.showinfo("Export", T(f"{n} ID(s) saved:\n{path}", f"{n} IDs save ho gayin:\n{path}"))

    def _set_group_ticked(self):
        accs = self.acc_table.checked_accounts()
        if not accs:
            messagebox.showwarning(T("Wait", "Ruko"), T("Tick IDs first.", "Pehle IDs tick karein.")); return
        win = tk.Toplevel(self); win.title("Group")
        ttk.Label(win, text=T("Group name for ticked IDs:", "Tick IDs ka group naam:")).pack(padx=12, pady=8)
        v = tk.StringVar(); ttk.Entry(win, textvariable=v, width=24).pack(padx=12)
        def ok():
            for a in accs:
                update_account(a["id"], group=v.get().strip())
            win.destroy(); self._refresh_all_panels()
        ttk.Button(win, text="OK", command=ok).pack(pady=10)

    def _open_browser_for(self, acc, url=None):
        """'Open Facebook ID in browser': Facebook kholo — bot KHUD login nahi karta (pehle se login ho to logged in khulti hai)."""
        return self._open_browser_manual2(acc, go_fb=True, url=url)

    def _clean_browser(self, accs):
        """Chuni IDs ke browser se purana login/cache hatao (folder _old mein — mitaya nahi)."""
        accs = [a for a in accs if a and not a.get("empty")]
        if not accs:
            return
        names = ", ".join(f"{prof_disp(a.get('profile', ''))} {a.get('email', '')}" for a in accs[:6])
        if not messagebox.askyesno("Clean browser", T(
                f"Remove the Facebook login and cache from these browsers?\n\n{names}\n\n"
                "Whoever is logged in there will be logged out (folder is kept in sessions\\_old). "
                "The ID's name/UID will be read again at the next login.",
                f"In browsers se Facebook login aur cache hata dein?\n\n{names}\n\n"
                "Jo bhi ID wahan login hai woh nikal jayegi (folder sessions\\_old mein rakha jayega). "
                "Agli login par ID ka naam/UID dobara parha jayega.")):
            return
        bots = getattr(self, "_acc_bots", {})
        for a in accs:
            b = bots.get(a["id"])
            if b:
                try:
                    b._close_req = True; b.stop()
                except Exception:
                    pass
        time.sleep(1.5)
        for a in accs:
            clear_browser_login(a["id"], lambda m: self.log_q.put(m))
        self._refresh_all_panels()

    def _open_browser_blank(self, acc):
        """'Open browser': sirf is ID ka browser (profile + VPN), Facebook nahi khulta — aap jo chahein kholein."""
        return self._open_browser_manual2(acc, go_fb=False)

    def _close_browsers_for(self, accs):
        n = 0
        for a in accs:
            b = getattr(self, "_acc_bots", {}).get(a["id"])
            if b:
                b._close_req = True; n += 1
        self.log_q.put(T(f"Closing {n} browser(s)…", f"{n} browser band ho rahe hain…") if n else
                       T("No browser opened from the menu for these IDs.", "In IDs ka menu se khula browser nahi."))

    def _copy_text(self, txt):
        try:
            self.clipboard_clear(); self.clipboard_append(txt)
            self.log_q.put(T(f"Copied ({len(txt.splitlines())} line(s)).", f"Copy ho gaya ({len(txt.splitlines())} line)."))
        except Exception:
            pass

    def _acc_export(self, accs, mode):
        if not accs:
            return
        ext = {"full": ".csv", "txt": ".txt", "uid": ".txt"}[mode]
        path = filedialog.asksaveasfilename(defaultextension=ext, initialfile=f"accounts_{mode}_{_today_str()}{ext}",
                                            filetypes=[("Excel (CSV)", "*.csv"), ("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        n = export_accounts(path, accs, mode)
        self.log_q.put(T(f"Exported {n} ID(s) → {path}", f"{n} IDs export → {path}"))
        messagebox.showinfo("Export", T(f"{n} ID(s) saved:\n{path}", f"{n} IDs save ho gayin:\n{path}"))

    def _acc_action(self, accs, action, **kw):
        """Right-click 'Action run' — tick IDs par ek kaam (3 IDs ek sath)."""
        if not accs:
            return
        names = {"check_live": "Check live", "enable_2fa": "Enable 2FA", "view_posts": "View posts",
                 "pro_on": "Professional ON", "pro_off": "Professional OFF", "primary_loc": "Primary location",
                 "create_pages": "Create pages"}
        self.log_q.put(f"=== {names.get(action, action)}: {len(accs)} ID(s) ===")
        sem = threading.Semaphore(3)

        def work(acc):
            log = lambda m: self.log_q.put(m)
            with sem:
                if not ensure_runtime(log=log):
                    return
                bot = Automation(log=log, headless=False, browser_cfg=load_settings())
                self._acc_bots = getattr(self, "_acc_bots", {})
                self._acc_bots[acc["id"]] = bot
                keep = False
                try:
                    bot.start(acc)
                    ok = bot.login(wait_for_2fa_callback=self._wait_2fa)
                    st = "Live" if ok else (bot.account_state() or "Not login")
                    self.after(0, lambda: self._set_status_all(acc["id"], st))
                    try:
                        update_account(acc["id"], status=st, last_update=_now_str()[:16])
                    except Exception:
                        pass
                    if not ok:
                        log(f"[{acc['name']}] {st}"); return
                    if action == "check_live":
                        log(f"[{acc['name']}] Live ✔")
                    elif action == "enable_2fa":
                        bot.act_enable_2fa()
                    elif action == "pro_on":
                        bot.act_professional_mode()
                    elif action == "pro_off":
                        bot.act_professional_mode_off()
                    elif action == "primary_loc":
                        bot.check_primary_location()
                    elif action == "view_posts":
                        bot._goto("https://www.facebook.com/me"); keep = True
                    elif action == "create_pages":
                        for (nm, cat) in kw.get("plan", {}).get(acc["id"], []):
                            if getattr(bot, "_close_req", False) or self.stop_flag.is_set():
                                break
                            okp = bot.act_create_page(nm, cat)
                            cb = kw.get("on_done")
                            if cb:
                                self.after(0, lambda a_=acc["id"], n_=nm, o_=okp: cb(a_, n_, o_))
                            time.sleep(random.uniform(20, 40))
                    if keep:
                        log(T(f"[{acc['name']}] Browser is open — close it when done.", f"[{acc['name']}] Browser khula hai — kaam ke baad band karein."))
                        while bot.context and bot.context.pages and not getattr(bot, "_close_req", False):
                            time.sleep(2)
                except Exception as e:
                    log(f"[{acc['name']}] {e}")
                finally:
                    bot.stop()
                    if self._acc_bots.get(acc["id"]) is bot:
                        self._acc_bots.pop(acc["id"], None)
        for a in accs:
            threading.Thread(target=work, args=(a,), daemon=True).start()

    def _create_pages_window(self, accs):
        """Bob jaisa 'Create Pages': tick IDs neeche, naam file se ya khud likho, category upar likho to neeche aa jaye."""
        accs = [a for a in (accs or []) if a] or self.acc_table.checked_accounts()
        if not accs:
            messagebox.showwarning("Create Pages", T("Tick IDs in Accounts first.", "Pehle Accounts mein IDs tick karein."))
            return
        w = tk.Toplevel(self); w.title("Create Pages"); w.configure(bg="#23272f")
        try:
            w.geometry("1250x700+60+60")
        except Exception:
            pass
        tk.Label(w, text="  🚩  Create Pages", bg="#082c55", fg="#ffd34d", font=("Segoe UI", 16, "bold"),
                 anchor="w").pack(fill="x", ipady=8)
        top = tk.Frame(w, bg="#23272f"); top.pack(fill="x", padx=12, pady=10)
        F = ("Segoe UI", 12); FB = ("Segoe UI", 12, "bold")
        fvar = tk.StringVar(value=T("Select text file", "Text file chunein"))
        l1 = tk.Frame(top, bg="#23272f"); l1.pack(side="left", anchor="n")
        r1 = tk.Frame(l1, bg="#23272f"); r1.pack(anchor="w")
        tk.Entry(r1, textvariable=fvar, width=28, font=F, bg="#2b2f3b", fg="#c9d2e3", insertbackground="white",
                 relief="solid", bd=1).pack(side="left", ipady=4)
        names = []

        def pick():
            path = filedialog.askopenfilename(parent=w, filetypes=[("Text", "*.txt"), ("All", "*.*")])
            if path:
                fvar.set(path)
                try:
                    names[:] = [x.strip() for x in open(path, encoding="utf-8", errors="ignore").read().splitlines() if x.strip()]
                except Exception:
                    names[:] = []
                k = 0
                for r in rows:
                    if k < len(names):
                        r["name"] = names[k]; k += 1
                draw()
        tk.Button(r1, text="...", command=pick, bg="#2d7de0", fg="white", relief="flat", font=FB, padx=12,
                  cursor="hand2").pack(side="left", padx=8)
        r2 = tk.Frame(l1, bg="#23272f"); r2.pack(anchor="w", pady=(12, 0))
        tk.Label(r2, text=T("Number of page per account", "Har ID par kitne pages"), bg="#23272f", fg="white", font=F).pack(side="left")
        nvar = tk.StringVar(value="1")
        tk.Spinbox(r2, from_=1, to=20, textvariable=nvar, width=4, font=F, command=lambda: rebuild()).pack(side="left", padx=8)
        right = tk.Frame(top, bg="#23272f"); right.pack(side="right", anchor="n")
        tk.Button(right, text="✔  Apply", command=lambda: apply(), bg="#1667d9", fg="white", relief="flat",
                  font=("Segoe UI", 14, "bold"), padx=20, pady=4, cursor="hand2").pack(side="right", padx=6)
        cats = tk.Text(top, width=30, height=4, font=F, bg="#2b2f3b", fg="white", insertbackground="white", relief="solid", bd=1)
        cats.insert("1.0", load_settings().get("page_categories", "Digital Creator, Reel Creator"))
        cats.pack(side="left", padx=14, fill="x", expand=True)
        tk.Label(w, text=T("Double-click 'Page Name' to type a name · double-click 'Category' to choose",
                           "'Page Name' par double-click karke naam likhein · 'Category' par double-click karke chunein"),
                 bg="#23272f", fg="#9fb0cc", font=("Segoe UI", 10)).pack(anchor="w", padx=14)
        cols = [("no", "No."), ("idn", "ID"), ("acc", "Account Name"), ("page", "Page Name"), ("cat", "Category"), ("st", "Status")]
        num = {x["id"]: i for i, x in enumerate(load_accounts(), 1)}
        rows = []

        def cat_list():
            return [c.strip() for c in cats.get("1.0", "end").replace("\n", ",").split(",") if c.strip()] or ["Digital Creator"]

        def rebuild():
            try:
                n = max(1, int(nvar.get()))
            except Exception:
                n = 1
            old = {(r["acc"]["id"], r["j"]): r for r in rows}
            rows.clear(); k = 0
            for acc in accs:
                for j in range(n):
                    r = old.get((acc["id"], j)) or {"acc": acc, "j": j, "name": names[k] if k < len(names) else "",
                                                    "cat": "", "st": ""}
                    k += 1
                    rows.append(r)
            sync_cats()

        def sync_cats(_e=None):
            cl = cat_list()
            for r in rows:
                if not r.get("cat_manual") or r["cat"] not in cl:
                    r["cat"] = cl[0]; r["cat_manual"] = False
            draw()

        def draw():
            tbl.set_rows([(f"r{i}", [i + 1, num.get(r["acc"]["id"], ""), r["acc"].get("name", ""), r["name"] or "—",
                                     r["cat"], r["st"]],
                           "mon" if r["st"].startswith("Created") else ("fail" if r["st"].startswith("Fail") else "ok"))
                          for i, r in enumerate(rows)])

        def edit(row, col, e=None):
            i = int(row[0][1:]); r = rows[i]
            if col not in ("page", "cat"):
                return
            x, y, cw, chh = tbl.cell_box(i, col)
            if col == "page":
                var = tk.StringVar(value=r["name"])
                ent = tk.Entry(tbl.body, textvariable=var, font=F, justify="center")

                def save(_e=None):
                    r["name"] = var.get().strip(); ent.destroy(); draw()
                ent.bind("<Return>", save); ent.bind("<FocusOut>", save); ent.bind("<Escape>", lambda _e: ent.destroy())
            else:
                var = tk.StringVar(value=r["cat"])
                ent = ttk.Combobox(tbl.body, textvariable=var, values=cat_list(), font=F, state="readonly")

                def save(_e=None):
                    r["cat"] = var.get(); r["cat_manual"] = True; ent.destroy(); draw()
                ent.bind("<<ComboboxSelected>>", save); ent.bind("<FocusOut>", lambda _e: (ent.destroy(), draw()))
            ent.place(x=x + 2, y=y + 2, width=cw - 4, height=chh - 4); ent.focus_set()
            try:
                ent.select_range(0, "end")
            except Exception:
                pass

        tbl = LVTable(w, cols, font_size=12, on_double=edit, checkbox=False)
        tbl.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        cats.bind("<KeyRelease>", sync_cats)

        state = {"left": 0, "shutdown": False}

        def done(acc_id, nm, ok):
            for r in rows:
                if r["acc"]["id"] == acc_id and r["name"] == nm:
                    r["st"] = "Created ✔" if ok else "Failed ✘"
            draw()
            state["left"] -= 1
            if state["left"] <= 0 and state["shutdown"]:
                self.log_q.put(T("All pages done — PC will shut down in 60 s (run 'shutdown /a' to cancel).",
                                 "Saare pages ho gaye — PC 60 second mein band hoga ('shutdown /a' se rok sakte hain)."))
                try:
                    os.system("shutdown /s /t 60")
                except Exception:
                    pass

        def apply():
            todo = [r for r in rows if r["name"]]
            if not todo:
                messagebox.showwarning("Create Pages", T("Give page names: select a text file (one name per line) or double-click 'Page Name'.",
                                                         "Page names dein: text file chunein (har line ek naam) ya 'Page Name' par double-click karein."), parent=w)
                return
            # Bob jaisa confirm: "Are you sure to create N pages?" + Shutdown PC
            dlg = tk.Toplevel(w); dlg.title("Create pages"); dlg.configure(bg="white"); dlg.transient(w)
            dlg.resizable(False, False)
            tk.Label(dlg, text=T(f"Are you sure to create {len(todo)} pages?", f"Kya {len(todo)} pages banane hain?"),
                     bg="white", font=("Segoe UI", 13)).pack(padx=40, pady=(22, 8), anchor="w")
            sd = tk.IntVar(value=0)
            tk.Checkbutton(dlg, text="Shutdown PC", variable=sd, bg="white", font=("Segoe UI", 12),
                           activebackground="white").pack(padx=40, anchor="w")
            bf = tk.Frame(dlg, bg="#f0f0f0"); bf.pack(fill="x", pady=(16, 0))
            ans = {"ok": False}
            tk.Button(bf, text="Cancel", width=10, font=("Segoe UI", 12), command=dlg.destroy).pack(side="right", padx=(6, 16), pady=12)
            tk.Button(bf, text="Yes", width=10, font=("Segoe UI", 12),
                      command=lambda: (ans.__setitem__("ok", True), dlg.destroy())).pack(side="right", pady=12)
            try:
                dlg.grab_set()
            except Exception:
                pass
            w.wait_window(dlg)
            if not ans["ok"]:
                return
            state["left"] = len(todo); state["shutdown"] = bool(sd.get())
            save_settings({"page_categories": cats.get("1.0", "end").strip()})
            plan, uniq = {}, []
            for r in todo:
                r["st"] = "Working…"
                if r["acc"]["id"] not in plan:
                    uniq.append(r["acc"])
                plan.setdefault(r["acc"]["id"], []).append((r["name"], r["cat"]))
            draw()
            self._acc_action(uniq, "create_pages", plan=plan, on_done=done)
        rebuild()

    # ---------- LICENSE ----------
    def _license_gate(self):
        st = license_check()
        if st["ok"]:
            try:
                self._lic_refresh()
            except Exception:
                pass
            self.after(3 * 3600 * 1000, self._license_recheck)
            return
        self.withdraw()
        w = tk.Toplevel(self); w.title("DK Facebook Uploader — License"); w.configure(bg=PAL["bg"])
        w.geometry("720x460"); w.protocol("WM_DELETE_WINDOW", lambda: (w.destroy(), self._quit_app()))
        tk.Label(w, text="  🔑  License", bg="#0d2a4f", fg="#ffd34d", font=("Segoe UI", 16, "bold"),
                 anchor="w").pack(fill="x", ipady=8)
        ttk.Label(w, text=st["why"] or "", foreground="#ff8080").pack(anchor="w", padx=12, pady=(10, 2))
        ttk.Label(w, text=T("1) Send this Machine ID to the owner (Danish):", "1) Ye Machine ID malik (Danish) ko bhejein:")
                  ).pack(anchor="w", padx=12, pady=(8, 2))
        mr = ttk.Frame(w); mr.pack(fill="x", padx=12)
        mid = machine_id()
        mv = tk.StringVar(value=mid)
        ttk.Entry(mr, textvariable=mv, width=30, state="readonly", font=("Consolas", 13)).pack(side="left")
        ttk.Button(mr, text=T("Copy", "Copy"), command=lambda: (self.clipboard_clear(), self.clipboard_append(mid))
                   ).pack(side="left", padx=6)
        ttk.Label(w, text=T("2) Paste the license key you receive:", "2) Jo license key mile woh yahan paste karein:")
                  ).pack(anchor="w", padx=12, pady=(14, 2))
        kt = tk.Text(w, height=5, font=("Consolas", 10)); kt.pack(fill="x", padx=12)

        def activate():
            key = "".join(kt.get("1.0", "end").split())
            save_settings({"license_key": key})
            r = license_check(force=True)
            if r["ok"]:
                messagebox.showinfo("License", T(f"Activated ✔ — licensed to {r['info'].get('n', '')}",
                                                 f"Activate ho gaya ✔ — {r['info'].get('n', '')} ke naam"), parent=w)
                w.destroy(); self.deiconify(); self._lic_refresh()
                self.after(3 * 3600 * 1000, self._license_recheck)
            else:
                messagebox.showerror("License", r["why"], parent=w)

        def owner_file():
            p = filedialog.askopenfilename(parent=w, filetypes=[("Owner key", "*.key"), ("All", "*.*")])
            if not p:
                return
            try:
                owner_key_import(p); license_check(force=True)
                w.destroy(); self.deiconify(); self._lic_refresh()
            except Exception as e:
                messagebox.showerror("License", str(e), parent=w)
        br = ttk.Frame(w); br.pack(fill="x", padx=12, pady=12)
        ttk.Button(br, text=T("ACTIVATE", "ACTIVATE"), style="Accent.TButton", command=activate).pack(side="left")
        ttk.Button(br, text=T("I am the owner — load key file", "Main malik hoon — key file"), command=owner_file).pack(side="left", padx=8)
        ttk.Button(br, text=T("Exit", "Band"), command=lambda: (w.destroy(), self._quit_app())).pack(side="right")

    def _quit_app(self):
        try:
            self.stop_flag.set()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
        os._exit(0)

    def _license_recheck(self):
        r = license_check(force=True)
        if not r["ok"]:
            try:
                self.stop_flag.set()
            except Exception:
                pass
            messagebox.showerror("License", r["why"])
            self._license_gate()
            return
        self.after(3 * 3600 * 1000, self._license_recheck)

    def _build_license_page(self):
        f = self.pages["License"]
        self._lic_box = ttk.Frame(f); self._lic_box.pack(fill="both", expand=True, padx=16, pady=10)
        self._lic_refresh()

    def _lic_refresh(self):
        box = getattr(self, "_lic_box", None)
        if box is None:
            return
        for c in box.winfo_children():
            c.destroy()
        st = _LIC if _LIC["ok"] is not None else license_check()
        if not st.get("owner"):
            info = st.get("info") or {}
            ttk.Label(box, text=T("This copy is licensed ✔", "Ye copy licensed hai ✔") if st.get("ok") else st.get("why", ""),
                      font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=4)
            ttk.Label(box, text=f"Name: {info.get('n', '')}    Expiry: {info.get('e') or 'lifetime'}    "
                                f"Machine ID: {machine_id()}").pack(anchor="w")
            return
        # ---- MALIK (owner) ----
        ttk.Label(box, text=T("OWNER — make and cancel licenses for your students",
                              "MALIK — students ke liye license banao / cancel karo"),
                  font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 6))
        g = ttk.LabelFrame(box, text=T("New license", "Naya license")); g.pack(fill="x", pady=4)
        r1 = ttk.Frame(g); r1.pack(fill="x", padx=8, pady=5)
        ttk.Label(r1, text=T("Student name:", "Student ka naam:"), width=16).pack(side="left")
        nm = tk.StringVar(); ttk.Entry(r1, textvariable=nm, width=24).pack(side="left")
        ttk.Label(r1, text="  Machine ID:").pack(side="left")
        mi = tk.StringVar(); ttk.Entry(r1, textvariable=mi, width=24, font=("Consolas", 11)).pack(side="left")
        ttk.Label(r1, text=T("  Days (0 = lifetime):", "  Din (0 = hamesha):")).pack(side="left")
        dv = tk.StringVar(value="0"); tk.Spinbox(r1, from_=0, to=3650, textvariable=dv, width=6).pack(side="left")
        out = tk.Text(g, height=4, font=("Consolas", 10)); out.pack(fill="x", padx=8, pady=4)

        def gen():
            if not nm.get().strip() or len(mi.get().strip()) < 10:
                messagebox.showwarning("License", T("Enter name and the student's Machine ID.",
                                                    "Naam aur student ki Machine ID daalein."))
                return
            try:
                days = int(dv.get() or 0)
            except ValueError:
                days = 0
            key, pl = make_license(nm.get(), mi.get(), days)
            lst = lic_issued_load()
            lst.insert(0, {"id": pl["k"], "name": pl["n"], "machine": pl["m"], "exp": pl["e"] or "lifetime",
                           "made": time.strftime("%Y-%m-%d"), "status": "active", "key": key})
            lic_issued_save(lst)
            out.delete("1.0", "end"); out.insert("1.0", key)
            self.clipboard_clear(); self.clipboard_append(key)
            self.log_q.put(T(f"[License] Made for {pl['n']} (copied — send it to the student).",
                             f"[License] {pl['n']} ke liye bana (copy ho gaya — student ko bhej dein)."))
            draw()
        ttk.Button(g, text=T("MAKE LICENSE KEY (copies it)", "LICENSE KEY BANAO (copy ho jayegi)"), style="Accent.TButton",
                   command=gen).pack(anchor="w", padx=8, pady=(0, 6))
        lf = ttk.LabelFrame(box, text=T("Issued licenses", "Diye gaye licenses")); lf.pack(fill="both", expand=True, pady=6)
        tv = ttk.Treeview(lf, columns=("id", "name", "machine", "exp", "made", "status"), show="headings", height=8)
        for c, t, w_ in (("id", "Key ID", 90), ("name", "Student", 180), ("machine", "Machine ID", 200),
                         ("exp", "Expiry", 100), ("made", "Made", 100), ("status", "Status", 100)):
            tv.heading(c, text=t); tv.column(c, width=w_, anchor="w")
        tv.pack(fill="both", expand=True, padx=6, pady=4)
        tv.tag_configure("rev", foreground="#ff8080")

        def draw():
            tv.delete(*tv.get_children())
            for x in lic_issued_load():
                tv.insert("", "end", iid=x["id"], values=(x["id"], x["name"], x["machine"], x["exp"], x["made"], x["status"]),
                          tags=(("rev",) if x["status"] != "active" else ()))
        tr = ttk.Frame(box); tr.pack(fill="x")
        ttk.Label(tr, text=T("GitHub token (to publish cancels):", "GitHub token (cancel bhejne ke liye):")).pack(side="left")
        gt = tk.StringVar(value=load_settings().get("lic_gh_token", ""))
        ttk.Entry(tr, textvariable=gt, show="•", width=34).pack(side="left", padx=4)

        def set_status(new):
            sel = list(tv.selection())
            if not sel:
                messagebox.showinfo("License", T("Select a license row.", "License ki row chunein."))
                return
            lst = lic_issued_load()
            for x in lst:
                if x["id"] in sel:
                    x["status"] = new
            lic_issued_save(lst); draw()
            ids = [x["id"] for x in lst if x["status"] != "active"]
            tok = gt.get().strip()
            save_settings({"lic_gh_token": tok})
            if not tok:
                messagebox.showinfo("License", T("Saved here. To make it take effect on the student's PC, a GitHub token is "
                                                 "needed (or tell Claude: 'cancel license " + ", ".join(sel) + "').",
                                                 "Yahan save ho gaya. Student ke PC par asar ke liye GitHub token chahiye "
                                                 "(ya Claude ko kahein: 'license cancel " + ", ".join(sel) + "')."))
                return
            try:
                lic_push_revoked(ids, tok)
                messagebox.showinfo("License", T("Done ✔ — the student's app stops within 3 hours (or on next start).",
                                                 "Ho gaya ✔ — student ki app 3 ghante mein (ya agli dafa khulne par) band."))
            except Exception as e:
                messagebox.showerror("License", f"GitHub: {e}")
        ttk.Button(tr, text=T("CANCEL selected", "Selected CANCEL"), command=lambda: set_status("cancelled")).pack(side="left", padx=6)
        ttk.Button(tr, text=T("Re-activate selected", "Selected dobara chalu"), command=lambda: set_status("active")).pack(side="left")
        draw()

    # ---------- BLOCK IP (Bob Prime jaisa) ----------
    def _build_show_browser_controls(self, parent):
        """Browsers: ON = nazar aayen, OFF = chhup kar peeche chalte rahein."""
        if not hasattr(self, "_show_br_var"):
            self._show_br_var = tk.IntVar(value=0 if load_settings().get("browsers_hidden") else 1)
            self._show_br_btns = []
            browsers_set_hidden(not self._show_br_var.get())
            if not getattr(self, "_hide_loop_started", False):
                self._hide_loop_started = True
                threading.Thread(target=_browsers_hide_loop, daemon=True).start()

        def paint():
            on = bool(self._show_br_var.get())
            for b in self._show_br_btns:
                try:
                    b.config(text=("👁  Browsers: ON" if on else "🙈  Browsers: OFF"),
                             bg=("#1f8f4e" if on else "#5b6472"))
                except Exception:
                    pass

        def toggle():
            self._show_br_var.set(0 if self._show_br_var.get() else 1)
            on = bool(self._show_br_var.get())
            save_settings({"browsers_hidden": not on})
            threading.Thread(target=browsers_set_hidden, args=(not on,), daemon=True).start()
            self.log_q.put(T("Browsers shown." if on else "Browsers hidden — they keep working in the background.",
                             "Browsers nazar aa rahe hain." if on else "Browsers chhup gaye — peeche kaam chalta rahega."))
            paint()
        b = tk.Button(parent, relief="flat", bd=0, fg="white", activeforeground="white", cursor="hand2",
                      font=("Segoe UI", 10, "bold"), padx=10, pady=3, command=toggle)
        b.pack(side="left", padx=(8, 0))
        self._show_br_btns.append(b)
        paint()

    def _build_ipf_controls(self, parent):
        st = load_settings()
        var = tk.IntVar(value=1 if st.get("ipf_on", True) else 0)
        self._ipf_vars = getattr(self, "_ipf_vars", []) + [var]

        def toggle():
            v = var.get()
            for x in self._ipf_vars:
                if x is not var:
                    x.set(v)
            cur = load_settings()
            upd = {"ipf_on": bool(v)}
            if cur.get("ipf_on") is None:            # pehli dafa: default list sath save
                upd.update(ipf_mode="block", ipf_list=["PK"])
            save_settings(upd)
            self.log_q.put(T(f"BLOCK IP {'ON' if v else 'OFF'}.", f"BLOCK IP {'ON' if v else 'OFF'}."))
        ttk.Checkbutton(parent, variable=var, command=toggle).pack(side="left")
        ttk.Button(parent, text="Block IP", command=self._ipf_dialog).pack(side="left", padx=(2, 0))

    def _ipf_dialog(self):
        st = load_settings()
        names = {c: n for c, n in COUNTRIES}
        sel = list(st.get("ipf_list") if st.get("ipf_on") is not None else ["PK"]) or []
        w = tk.Toplevel(self); w.title("Block IP Settings"); w.configure(bg=PAL["bg"]); w.transient(self)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        ww, wh = min(760, int(sw * 0.6)), min(760, int(sh * 0.85))
        w.geometry(f"{ww}x{wh}+{max(0, (sw - ww) // 2)}+{max(0, (sh - wh) // 3)}")
        w.minsize(520, 520)
        hdr = tk.Frame(w, bg="#1565c0"); hdr.pack(fill="x")
        tk.Label(hdr, text="  Block IP Settings", bg="#1565c0", fg="white", font=("Segoe UI", 15, "bold")).pack(side="left", pady=8)
        top = ttk.Frame(w); top.pack(fill="x", padx=8, pady=8)
        mode = tk.StringVar(value=st.get("ipf_mode", "block"))
        ttk.Radiobutton(top, text="Block", value="block", variable=mode).pack(side="left")
        ttk.Radiobutton(top, text="Allow", value="allow", variable=mode).pack(side="left", padx=8)
        q = tk.StringVar()
        ent = ttk.Entry(top, textvariable=q, width=22); ent.pack(side="left", padx=6, fill="x", expand=True)
        ent.insert(0, ""); ent.focus_set()
        info = ttk.Label(w, text=T("Type to search → double-click a country to add it. Double-click in the list below to remove.\n"
                                   "Block = these countries' IPs are stopped.  Allow = ONLY these countries run.",
                                   "Search mein likho → mulk par double-click se add. Neeche list mein double-click se hatao.\n"
                                   "Block = in mulkon ke IP band.  Allow = SIRF yehi mulk chalenge."),
                         style="Muted.TLabel", justify="left")
        info.pack(anchor="w", padx=8)
        res = tk.Listbox(w, height=8, bg=PAL.get("field", "#1b2740"), fg=PAL.get("text", "white"),
                         selectbackground="#1565c0", font=("Segoe UI", 11))
        res.pack(fill="x", padx=8, pady=4)
        tv = ttk.Treeview(w, columns=("no", "country"), show="headings", height=8)
        tv.heading("no", text="No."); tv.heading("country", text="Country")
        tv.column("no", width=60, anchor="center", stretch=False); tv.column("country", width=300, anchor="w")
        tv.pack(fill="both", expand=True, padx=8, pady=4)

        def redraw():
            tv.delete(*tv.get_children())
            for i, c in enumerate(sel, 1):
                tv.insert("", "end", iid=c, values=(i, f"{names.get(c, c)} ({c})"))

        def search(*_):
            t = q.get().strip().lower()
            res.delete(0, "end")
            for c, n in COUNTRIES:
                if not t or t in n.lower() or t == c.lower():
                    res.insert("end", f"{n} ({c})")
        q.trace_add("write", search)

        def add(_e=None):
            for i in res.curselection():
                c = res.get(i).rsplit("(", 1)[-1].rstrip(")")
                if c not in sel:
                    sel.append(c)
            redraw()

        def remove(_e=None):
            for c in tv.selection():
                if c in sel:
                    sel.remove(c)
            redraw()
        res.bind("<Double-Button-1>", add); res.bind("<Return>", add)
        tv.bind("<Double-Button-1>", remove); tv.bind("<Delete>", remove)

        def save():
            save_settings({"ipf_mode": mode.get(), "ipf_list": list(sel),
                           "ipf_on": bool(load_settings().get("ipf_on", True))})
            self.log_q.put(T(f"BLOCK IP saved: {mode.get().upper()} — {', '.join(names.get(c, c) for c in sel) or '(empty)'}",
                             f"BLOCK IP save: {mode.get().upper()} — {', '.join(names.get(c, c) for c in sel) or '(khaali)'}"))
            w.destroy()
        ttk.Button(top, text="Save", style="Accent.TButton", command=save).pack(side="left")
        bot_ = ttk.Frame(w); bot_.pack(fill="x", side="bottom", padx=8, pady=8)
        ttk.Button(bot_, text=T("Add selected ↓", "Chuna hua add ↓"), command=add).pack(side="left")
        ttk.Button(bot_, text=T("Remove selected", "Chuna hua hatao"), command=remove).pack(side="left", padx=6)
        ttk.Button(bot_, text="Save", style="Accent.TButton", command=save).pack(side="right")
        search(); redraw()

    def _open_browser_manual(self, acc):
        """(neeche) — browser_cfg mein _manual_open=True: non-US IP par sirf Facebook band, baqi sites chalengi."""
        return self._open_browser_manual2(acc)

    def _open_browser_manual2(self, acc, go_fb=False, url=None):
        """Is ID ka FB Browser (apni profile + proxy/VPN + fingerprint) kholo, bot login NAHI karega.
        Aap khud login karein; login hote hi bot UID save karke ID 'Live' kar dega."""
        if getattr(self, "_show_br_var", None) is not None and not self._show_br_var.get():
            # haath se kholne wala browser nazar aana chahiye — Browsers ON
            for b in self._show_br_btns[:1]:
                b.invoke()
        def work():
            log = lambda m: self.log_q.put(m)
            if not ensure_runtime(log=log):
                return
            cfg_m = dict(load_settings()); cfg_m["_manual_open"] = True
            bot = Automation(log=log, headless=False, browser_cfg=cfg_m)
            self._acc_bots = getattr(self, "_acc_bots", {})
            self._acc_bots[acc["id"]] = bot
            try:
                bot.start(acc)
                try:
                    if go_fb:       # Facebook kholo — login khud NAHI (pehle se login ho to logged in khulegi)
                        bot.page.goto(url or FB_HOME, wait_until="domcontentloaded")
                    elif "facebook.com" in (bot.page.url or "") or "ip" in (bot.page.url or ""):
                        bot.page.goto("about:blank")      # khaali tab — aap jo chahein kholein
                except Exception:
                    pass
                log(T(f"[{acc['name']}] Browser open — the app will NOT log in by itself. Log in yourself if needed; "
                      f"I'll save it when you're in. Close the window when done.",
                      f"[{acc['name']}] Browser khul gaya — app khud login nahi karega. Zaroorat ho to khud login karein; "
                      f"login hote hi main save kar dunga. Kaam ke baad window band kar dein."))
                marked = False
                while bot.context and bot.context.pages and not getattr(bot, "_close_req", False):
                    time.sleep(4)
                    if not marked:
                        try:
                            uid = bot._fb_uid()
                            url = (bot.page.url or "").lower()
                            if uid and "checkpoint" not in url and "two_step" not in url:
                                marked = True
                                # page ko haath nahi lagana (aap jo khol rahe hain wahi rahe) — sirf cookie se UID
                                saved = str((get_account(acc["id"]) or {}).get("uid") or "")
                                if saved and saved != uid:
                                    log(T(f"[{acc['name']}] ⚠ This browser has ANOTHER Facebook ID (UID {uid}), not this one "
                                          f"(UID {saved}). Nothing saved. Log out there, or right-click → 'Clean browser'.",
                                          f"[{acc['name']}] ⚠ Is browser mein DOOSRI Facebook ID (UID {uid}) hai, yeh wali "
                                          f"(UID {saved}) nahi. Kuch save nahi kiya. Wahan log out karein, ya right-click → 'Browser saaf karo'."))
                                else:
                                    if not saved:
                                        update_account(acc["id"], uid=uid)
                                    set_profile_owner(session_dir_for(acc["id"]), acc, uid)
                                    self.after(0, lambda: self._set_status_all(acc["id"], "Live"))
                                    log(T(f"[{acc['name']}] Logged in (manual) — session saved.",
                                          f"[{acc['name']}] Login ho gaya (manual) — session save."))
                        except Exception:
                            pass
            except Exception as e:
                log(f"[{acc['name']}] {e}")
            finally:
                bot.stop()
                if getattr(self, "_acc_bots", {}).get(acc["id"]) is bot:
                    self._acc_bots.pop(acc["id"], None)
        threading.Thread(target=work, daemon=True).start()

    def _account_manager(self):
        """Bob jaisa 'Account Manager': saari IDs ki poori maloomat ek khidki mein — tick, select, right-click, search."""
        if getattr(self, "_am_win", None) is not None:
            try:
                self._am_win.deiconify(); self._am_win.lift(); self._am_win._reload(); return
            except Exception:
                self._am_win = None
        w = tk.Toplevel(self); w.title("Account Manager"); w.configure(bg="#1e2229")
        self._am_win = w
        try:
            w.geometry("1500x760+40+40"); w.minsize(800, 400)
        except Exception:
            pass
        w.protocol("WM_DELETE_WINDOW", lambda: (setattr(self, "_am_win", None), w.destroy()))
        F = ("Segoe UI", 11); FB = ("Segoe UI", 11, "bold")
        hdr = tk.Frame(w, bg="#14171c"); hdr.pack(fill="x")
        tk.Label(hdr, text="  👤  Account Manager", bg="#14171c", fg="#f5c518", font=("Segoe UI", 16, "bold")).pack(side="left", pady=8)
        bar = tk.Frame(w, bg="#1e2229"); bar.pack(fill="x", padx=10, pady=8)
        q = tk.StringVar(); grp = tk.StringVar(value="All Groups"); sortv = tk.StringVar(value="Sort by PRO")
        ticked = set()

        def tb(text, cmd, bg="#1667d9"):
            b = tk.Button(bar, text=text, command=cmd, bg=bg, fg="white", relief="flat", font=FB, padx=10, pady=3,
                          cursor="hand2", activebackground="#0f4fa8", activeforeground="white")
            b.pack(side="left", padx=3); return b
        tb("✚", lambda: self._edit_popup(None, []))
        tb("🗑", lambda: delete(False), "#8b1e2a")
        tb("▶ Login", lambda: login())
        tb("⟳", lambda: reload())
        se = tk.Entry(bar, textvariable=q, font=("Segoe UI", 12), width=24, bg="#e8edf5")
        se.pack(side="right", padx=4, ipady=3)
        tk.Label(bar, text="🔎", bg="#1e2229", fg="white", font=F).pack(side="right")
        sc = ttk.Combobox(bar, textvariable=sortv, state="readonly", width=16, font=F,
                          values=["Sort by PRO", "Sort by Name", "Sort by Status", "Sort by Last update", "Sort by IP location"])
        sc.pack(side="right", padx=6)
        gc = ttk.Combobox(bar, textvariable=grp, state="readonly", width=16, font=F)
        gc.pack(side="right", padx=6)

        cols = [("no", "No.", 52), ("pro", "PRO", 56), ("name", "Name", 120), ("uid", "UID", 110), ("email", "Email", 160),
                ("password", "Pass", 110), ("twofa", "2FA", 120), ("primary_loc", "Primary Location", 170),
                ("created", "Creation Date", 150), ("ip", "IP Location", 140), ("status", "Status", 110),
                ("last_update", "Last Update", 150), ("dob", "DOB", 120), ("gender", "Gender", 90),
                ("country", "Country", 110), ("group", "Group", 110)]
        tf = tk.Frame(w, bg="#1e2229"); tf.pack(fill="both", expand=True, padx=10)
        tbl = LVTable(tf, [(c, h) for c, h, _ in cols], checkbox=True, select=True, align="center", font_size=12,
                      widths={c: wd for c, _, wd in cols}, fixed=tuple(c for c, _, _ in cols), row_scale=2.3)
        tbl.COLORS = dict(LVTable.COLORS, cp=("#2b2f3b", "#ff8a8a"), live=("#2b2f3b", "#8dffa8"), empty=("#2b2f3b", "#7c879a"))
        tbl.pack(fill="both", expand=True)
        foot = tk.Label(w, text="", bg="#1e2229", fg="#e8edf5", font=("Segoe UI", 12), anchor="w")
        foot.pack(fill="x", padx=14, pady=6)
        shown = {}
        ticked = tbl.checked

        def ip_txt(a):
            ii = a.get("ip_info") or {}
            return ", ".join(x for x in (ii.get("city", ""), ii.get("countryCode", "")) if x) or "-"

        def reload():
            accs = load_accounts()
            groups = sorted({(a.get("group") or "").strip() for a in accs if (a.get("group") or "").strip()})
            gc.config(values=["All Groups"] + groups)
            needle = q.get().strip().lower()
            rows = []
            for i, a in enumerate(accs, 1):
                if grp.get() not in ("", "All Groups") and (a.get("group") or "") != grp.get():
                    continue
                vals = {"no": i, "pro": prof_disp(a.get("profile")), "name": "" if a.get("_noname") else a.get("name", ""),
                        "ip": ip_txt(a), "email": "" if a.get("empty") else a.get("email", "")}
                row = [vals.get(c, a.get(c, "") or "") for c, _, _ in cols]
                if needle and needle not in " ".join(str(x) for x in row).lower():
                    continue
                rows.append((a, row))
            key = sortv.get()
            if key == "Sort by Name":
                rows.sort(key=lambda r: str(r[1][2]).lower())
            elif key == "Sort by Status":
                rows.sort(key=lambda r: str(r[1][10]).lower())
            elif key == "Sort by Last update":
                rows.sort(key=lambda r: str(r[1][11]), reverse=True)
            elif key == "Sort by IP location":
                rows.sort(key=lambda r: str(r[1][9]))
            shown.clear()
            out = []
            for a, row in rows:
                st = str(a.get("status", "")).lower()
                tag = "empty" if a.get("empty") else ("cp" if any(k in st for k in ("checkpoint", "die", "lock", "disabled", "suspend"))
                                                      else ("live" if st == "live" else "ok"))
                out.append((a["id"], row, tag)); shown[a["id"]] = a
            tbl.checked.intersection_update(shown); tbl.selected.intersection_update(shown)
            tbl.set_rows(out)
            count()
        w._reload = reload

        def count(*_):
            accs = list(shown.values())
            cp = sum(1 for a in accs if any(k in str(a.get("status", "")).lower() for k in ("checkpoint", "die", "lock", "disabled", "suspend")))
            lv = sum(1 for a in accs if str(a.get("status", "")).lower() == "live")
            foot.config(text=f"Total: {len([a for a in accs if not a.get('empty')])}      Selected: {len(ticked)}      "
                             f"Checkpoint: {cp}      Live: {lv}      Empty PRO: {sum(1 for a in accs if a.get('empty'))}")
        tbl.on_check = count

        def set_tick(ids, on):
            for i in ids:
                if i in shown:
                    (ticked.add if on else ticked.discard)(i)
            tbl._draw(); count()

        def sel_accounts():
            ids = (ticked | tbl.selected)
            return [a for a in load_accounts() if a["id"] in ids]

        tbl.on_double = lambda row, key=None, e=None: self._edit_popup(None, sel_accounts() or [shown.get(row[0])])

        def delete(prof):
            ids = [a["id"] for a in sel_accounts()]
            if ids:
                self._delete_checked(delete_profile=prof, ids=ids)
                ticked.difference_update(ids); reload()

        def login():
            accs = [a for a in sel_accounts() if not a.get("empty")]
            if not accs:
                messagebox.showwarning("Account Manager", T("Tick or select IDs first.", "Pehle IDs tick ya select karein."), parent=w)
                return
            try:
                n = max(1, int(self.login_threads.get().strip() or "5"))
            except Exception:
                n = 5
            self._start_login_job(accs, n, bool(self.login_detect.get()))

        def copy(fmt):
            out = []
            for a in sel_accounts():
                if a.get("empty"):
                    continue
                out.append({"full": f"{a.get('email','')}|{a.get('password','')}|{a.get('twofa','')}",
                            "uid": a.get("uid", "") or "", "email": a.get("email", "")}[fmt])
            w.clipboard_clear(); w.clipboard_append("\n".join(out))

        def menu(row, e):
            if row[0] not in tbl.selected:
                tbl._sel_set([row[0]])
            m = tk.Menu(w, tearoff=0, font=F)
            selids = list(tbl.selected)
            allids = list(shown)
            m.add_command(label="☑  " + T("Tick selected", "Select (tick)"), command=lambda: set_tick(selids, True))
            m.add_command(label="☐  " + T("Untick selected", "Unselect"), command=lambda: set_tick(selids, False))
            sm = tk.Menu(m, tearoff=0, font=F)
            sm.add_command(label=T("All", "Sab"), command=lambda: set_tick(allids, True))
            sm.add_command(label="Live", command=lambda: set_tick([i for i in allids if str(shown[i].get("status", "")).lower() == "live"], True))
            sm.add_command(label="Checkpoint", command=lambda: set_tick([i for i in allids if any(
                k in str(shown[i].get("status", "")).lower() for k in ("checkpoint", "die", "lock", "disabled", "suspend"))], True))
            sm.add_command(label=T("Not logged in", "Login nahi"), command=lambda: set_tick([i for i in allids
                           if not shown[i].get("empty") and str(shown[i].get("status", "")).lower() in ("", "not login")], True))
            sm.add_command(label=T("Invert", "Ulta"), command=lambda: [set_tick([i], i not in ticked) for i in allids])
            sm.add_command(label=T("None", "Koi nahi"), command=lambda: set_tick(list(ticked), False))
            m.add_cascade(label="✔  " + T("Select…", "Select…"), menu=sm)
            m.add_separator()
            m.add_command(label="🌐  " + T("Open Facebook ID in browser", "Facebook ID browser mein kholo"),
                          command=lambda: [self._open_browser_for(a) for a in sel_accounts()[:5] if not a.get("empty")])
            m.add_command(label="🧭  " + T("Open browser (no Facebook)", "Sirf browser kholo"),
                          command=lambda: [self._open_browser_blank(a) for a in sel_accounts()[:5] if not a.get("empty")])
            m.add_command(label="🧹  " + T("Clean browser (remove login)", "Browser saaf karo (login hatao)"),
                          command=lambda: self._clean_browser([a for a in sel_accounts() if not a.get("empty")]))
            m.add_command(label="▶  " + T("Login", "Login"), command=login)
            m.add_command(label="✎  Edit", command=lambda: self._edit_popup(None, sel_accounts()))
            cm = tk.Menu(m, tearoff=0, font=F)
            cm.add_command(label="Email|Pass|2FA", command=lambda: copy("full"))
            cm.add_command(label="UID", command=lambda: copy("uid"))
            cm.add_command(label="Email", command=lambda: copy("email"))
            m.add_cascade(label="📋  Copy", menu=cm)
            m.add_separator()
            m.add_command(label="🗑  " + T("Delete ID (keep PRO)", "ID delete (PRO rahe)"), command=lambda: delete(False))
            m.add_command(label="🗑  " + T("Delete ID + PRO profile too", "ID delete + PRO profile bhi"), command=lambda: delete(True))
            try:
                m.tk_popup(e.x_root, e.y_root)
            finally:
                m.grab_release()
        tbl.on_menu = menu
        q.trace_add("write", lambda *_: reload())
        gc.bind("<<ComboboxSelected>>", lambda e: reload()); sc.bind("<<ComboboxSelected>>", lambda e: reload())
        w.bind("<Control-a>", lambda e: (set_tick(list(shown), True), "break")[1])
        reload()

    def _delete_checked(self, delete_profile=False, ids=None):
        ids = list(ids or self.acc_table.checked)
        if not ids:
            messagebox.showwarning(T("Wait", "Ruko"), T("Select ID(s) with ✔ in the table.", "Table mein ✔ se ID(s) chunein."))
            return
        q = (T(f"Delete {len(ids)} ID(s) AND their browser profiles (PRO)? (Ctrl+Z restores the IDs)",
               f"{len(ids)} ID(s) aur un ke browser profile (PRO) bhi delete karein? (Ctrl+Z se IDs waps)")
             if delete_profile else
             T(f"Delete {len(ids)} ID(s)? The browser profiles (PRO) stay as empty rows for new IDs. (Ctrl+Z to undo)",
               f"{len(ids)} ID(s) delete karein? Browser profile (PRO) khaali line ban kar rahenge, nayi ID unhi mein. (Ctrl+Z se undo)"))
        if not messagebox.askyesno(T("Confirm", "Confirm"), q):
            return
        by_id = {a["id"]: a for a in load_accounts()}
        removed = []
        for i in ids:
            if i in by_id:
                a0 = dict(by_id[i]); a0.pop("_noname", None)
                if a0.get("name") in (a0.get("email"), a0.get("uid")):
                    a0["name"] = ""
                removed.append(a0); remove_account(i, delete_profile=delete_profile)
        if removed:
            self._undo_stack.append(removed)
        self.acc_table.checked.clear()
        self._refresh_all_panels()
        self.log_q.put(T(f"{len(removed)} ID(s) deleted. (Ctrl+Z to undo)", f"{len(removed)} ID delete. (Ctrl+Z se undo)"))

    def _undo_delete(self):
        if not self._undo_stack:
            return
        batch = self._undo_stack.pop()
        for a in batch:
            restore_account(a)
        self._refresh_all_panels()
        self.log_q.put(T(f"{len(batch)} ID(s) restored (undo).", f"{len(batch)} ID waps aa gayi (undo)."))

    def _import_accounts_file(self):
        path = filedialog.askopenfilename(title=T("Accounts text file", "Accounts text file"),
                                          filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                lines = fh.readlines()
        except Exception as e:
            messagebox.showerror("Error", T(f"Could not open file: {e}", f"File nahi khuli: {e}"))
            return
        added = 0; skipped = 0
        fmt = [v.get() for v in getattr(self, "imp_fmt", [])]
        auto = bool(getattr(self, "imp_auto", None) is None or self.imp_auto.get())
        save_settings({"import_fmt": fmt, "import_auto": auto})
        group = (getattr(self, "imp_group", None) and self.imp_group.get().strip()) or \
            os.path.splitext(os.path.basename(path))[0][:30]
        new_ids = []
        for raw in lines:
            extra = {}
            if auto or not fmt:
                r = parse_account_line(raw)
                if not r or not r[1]:
                    if raw.strip():
                        skipped += 1
                    continue
                email, password, twofa, rest = r
                name = valid_fb_name(rest[0]) if rest else ""      # naam login par Facebook se aayega
                page = rest[1] if len(rest) > 1 else ""
                ixp = rest[2] if len(rest) > 2 else ""
                proxy = rest[3] if len(rest) > 3 else ""
            else:
                d = parse_with_format(raw, fmt)
                if not d:
                    continue
                email = d.get("Email") or d.get("UID") or ""
                password = d.get("Pass", "")
                if not email or not password:
                    skipped += 1; continue
                twofa = d.get("2FA", "")
                name = d.get("Name") or ""
                page = ixp = proxy = ""
                if d.get("UID"):
                    extra["uid"] = d["UID"]
                if d.get("Email2"):
                    extra["email2"] = d["Email2"]
            aid = add_account(name, email, password, page, proxy, ixp, "", twofa)
            extra["last_update"] = _now_str()[:16]
            if group:
                extra["group"] = group
            update_account(aid, **extra)
            new_ids.append(aid)
            added += 1
        if new_ids and getattr(self, "imp_profiles", None) and self.imp_profiles.get():
            profiles_auto_assign(set(new_ids))
            self._refresh_profiles_cb()
        self._refresh_all_panels()
        messagebox.showinfo(T("Import", "Import"), T(f"{added} IDs added, {skipped} skipped (no email/password).", f"{added} IDs add hui, {skipped} skip (email/password nahi mili)."))
        self.log_q.put(T(f"Bulk import: {added} added, {skipped} skipped.", f"Bulk import: {added} added, {skipped} skipped."))

    def _check_ip_selected(self):
        """Tez IP check: browser khole bina, seedha har ID ke tunnel/proxy se — kai IDs ek saath."""
        accs = [a for a in self.acc_table.checked_accounts() if not a.get("empty")]
        if not accs:
            messagebox.showwarning(T("Wait", "Ruko"), T("Tick ID(s) with ✔.", "ID(s) ✔ karein."))
            return
        self.log_q.put(T(f"[IP] Checking {len(accs)} ID(s)...", f"[IP] {len(accs)} IDs check ho rahi hain..."))

        def one(a):
            try:
                j = quick_ip_check(a)
                update_account(a["id"], ip_info=j, last_ip=j.get("query"))
                vpn = str(a.get("proxy", "") or "")
                vpn = vpn[3:] if vpn.lower().startswith("wg:") else ("proxy" if vpn else T("NO VPN", "VPN NAHI"))
                flag = "  ⚠ PAKISTAN" if str(j.get("countryCode", "")).upper() == "PK" else ""
                self.log_q.put(f"[IP] {a['name']}: {j.get('query')} — {j.get('city')}, {j.get('countryCode')}  ({vpn}){flag}")
            except Exception as e:
                self.log_q.put(T(f"[IP] {a['name']}: FAILED ({str(e)[:70]}) — tunnel not working?",
                                 f"[IP] {a['name']}: NAHI HUA ({str(e)[:70]}) — tunnel nahi chal raha?"))

        def work():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=6) as ex:
                list(ex.map(one, accs))
            self.log_q.put(T("[IP] Done — see the IP location column.", "[IP] Ho gaya — IP location column dekhein."))
            self.after(0, self._refresh_all_panels)
        threading.Thread(target=work, daemon=True).start()

    def _refresh_all_panels(self):
        for p in self._panels:
            p.refresh()
        w = getattr(self, "_am_win", None)
        if w is not None:
            try:
                w._reload()
            except Exception:
                self._am_win = None

    # ---------- History windows ----------
    def _show_page_history(self):
        self._history_window(T("Page History", "Page History"), all_page_history(),
                             ("Page", "Time", "Video", "Status", "Issue"),
                             lambda page, rec: (page, rec["time"], rec.get("video", ""), rec.get("status", ""), rec.get("issue", "")))

    def _show_id_history(self):
        """ID History — Pages ke Logs jaisi: upar run chunein (Latest run / pichle runs), har ID ki ek line,
        Result = OK / All done / Error (+ wajah). Right-click: Login again, Open browser, Select / Unselect."""
        import datetime as _dt

        def t12(t):
            try:
                d0 = _dt.datetime.strptime(str(t)[:19], "%Y-%m-%d %H:%M:%S")
                return d0.strftime("%Y-%m-%d  %I:%M %p")
            except Exception:
                return str(t)
        cols = [("no", "No."), ("t", "Time"), ("id", "ID"), ("ev", "Result"), ("issue", "Issue"), ("uid", "UID"),
                ("ip", "IP Location"), ("pl", "Primary Location"), ("cr", "Creation Date"), ("st", "Status"),
                ("vpn", "VPN"), ("gr", "Group"), ("co", "Country"), ("dob", "DOB"), ("ge", "Gender")]
        OLD = T("Old history (before runs)", "Purani history")
        ALL = T("All runs", "Saare runs")
        LATEST = T("Latest run", "Latest run")
        win = tk.Toplevel(self); win.title("ID History"); win.configure(bg="#1e2229")
        try:
            win.geometry("1500x700+40+40"); win.minsize(900, 400)
            win.after(50, lambda: win.state("zoomed"))     # poori screen par khule
        except Exception:
            pass
        hdr = tk.Frame(win, bg="#14171c"); hdr.pack(fill="x")
        tk.Label(hdr, text="  🪪  ID History", bg="#14171c", fg="#f5c518", font=("Segoe UI", 16, "bold"),
                 anchor="w").pack(side="left", ipady=6)
        runv = tk.StringVar(value=LATEST)
        cb = ttk.Combobox(hdr, textvariable=runv, state="readonly", width=34, font=("Segoe UI", 11))
        cb.pack(side="left", padx=14)
        cntl = tk.Label(hdr, text="", bg="#14171c", fg="#cfd6e4", font=("Segoe UI", 11)); cntl.pack(side="left", padx=6)
        ttk.Button(hdr, text="⟳", width=3, command=lambda: load()).pack(side="left")
        tf = tk.Frame(win, bg="#1e2229"); tf.pack(fill="both", expand=True, padx=10, pady=8)
        tbl = LVTable(tf, cols, checkbox=True, select=True, align="center", font_size=11, row_scale=1.9,
                      widths={"no": 50, "t": 175, "id": 190, "ev": 110, "issue": 300, "uid": 160, "ip": 150, "pl": 160,
                              "cr": 130, "st": 100, "vpn": 90, "gr": 100, "co": 120, "dob": 110, "ge": 80},
                      fixed=tuple(k for k, _ in cols))
        tbl.pack(fill="both", expand=True)
        st_ = {"out": [], "rows": [], "keymap": {}}

        def load(*_):
            accs = {a["id"]: a for a in load_accounts()}
            data = all_id_history()
            runs = {}
            for lst in data.values():
                for r in lst:
                    if r.get("run"):
                        runs[r["run"]] = r.get("run_label") or r["run"]
            order = sorted(runs, reverse=True)
            vals = [LATEST] + [runs[k] for k in order] + [OLD, ALL]
            cb["values"] = vals
            pick = runv.get()
            if pick not in vals:
                pick = LATEST; runv.set(LATEST)
            if pick == LATEST:
                want = order[0] if order else ""          # abhi koi run nahi -> purani history
            elif pick == OLD:
                want = ""
            elif pick == ALL:
                want = "*"
            else:
                want = next((k for k in order if runs[k] == pick), None)
            recs = []
            for k, lst in data.items():
                for r in lst:
                    rr = r.get("run", "")
                    if want == "*" or rr == want:
                        recs.append((str(r.get("time", "")), k, accs.get(k, {}), r))
            recs.sort(key=lambda x: x[0], reverse=True)
            out, rows, keymap = [], [], {}
            for i, (t, k, a, r) in enumerate(recs, 1):
                g = lambda key, akey=None: r.get(key) or a.get(akey or key, "") or ""
                who = r.get("name") or ("" if a.get("_noname") else a.get("name", "")) or r.get("email") or a.get("email") or k
                if r.get("result"):
                    ev = r["result"]
                else:                                   # purani line — jaisi thi
                    ev = str(r.get("event", "")) + (f"  ×{r['count']}" if int(r.get("count", 1)) > 1 else "")
                ii = a.get("ip_info") or {}
                ipt = r.get("ip") or ", ".join(x for x in (ii.get("city", ""), ii.get("countryCode", "")) if x)
                v = [i, t12(t), who, ev, r.get("issue", ""), g("uid"), ipt or "-", g("primary_loc"), g("created"),
                     g("status"), r.get("vpn", ""), g("group"), g("country"), g("dob"), g("gender")]
                evl = ev.lower()
                tag = "fail" if (evl.startswith("error") or (" ok" not in f" {evl}" and "done" not in evl and any(
                    w in evl for w in ("fail", "error", "suspend", "checkpoint")))) else ("mon" if ev == "All done" else "ok")
                key = f"h{i}"
                out.append((key, v, tag)); rows.append(v); keymap[key] = k
            st_.update(out=out, rows=rows, keymap=keymap)
            tbl.checked.clear(); tbl.selected.clear()
            tbl.set_rows(out)
            ok = sum(1 for _, _, tg in out if tg != "fail")
            cntl.config(text=T(f"{len(out)} ID(s)  ·  ✔ {ok}  ✖ {len(out) - ok}", f"{len(out)} IDs  ·  ✔ {ok}  ✖ {len(out) - ok}"))
        cb.bind("<<ComboboxSelected>>", load)

        def picked():
            keys = set(tbl.checked) or set(tbl.selected)
            ids = []
            for kk in keys:
                i = st_["keymap"].get(kk)
                if i and i not in ids:
                    ids.append(i)
            return ids

        def accs_of(ids):
            return [x for x in load_accounts() if x["id"] in ids and not x.get("empty")]

        def relogin(ids):
            accs2 = accs_of(ids)
            if not accs2:
                return
            try:
                n = max(1, int(self.login_threads.get().strip() or "5"))
            except Exception:
                n = 5
            self.log_q.put(T(f"[ID History] Logging in again: {len(accs2)} ID(s)", f"[ID History] Dobara login: {len(accs2)} IDs"))
            self._start_login_job(accs2, n, bool(self.login_detect.get()))

        def tick(keys, on):
            for kk in keys:
                (tbl.checked.add if on else tbl.checked.discard)(kk)
            tbl._draw()

        def hmenu(row, e):
            if row[0] not in tbl.selected and row[0] not in tbl.checked:
                tbl._sel_set([row[0]])
            ids = picked()
            here = set(tbl.selected) | {row[0]}
            m = tk.Menu(win, tearoff=0, font=("Segoe UI", 11))
            m.add_command(label="▶  " + T(f"Login again ({len(ids)} ID)", f"Dobara login ({len(ids)} ID)"), command=lambda: relogin(ids))
            m.add_command(label="🧭  " + T("Open browser (log in yourself)", "Browser kholo (khud login)"),
                          command=lambda: [self._open_browser_blank(a) for a in accs_of(ids)[:5]])
            m.add_command(label="🌐  " + T("Open Facebook ID in browser", "Facebook ID browser mein kholo"),
                          command=lambda: [self._open_browser_for(a) for a in accs_of(ids)[:5]])
            m.add_separator()
            m.add_command(label="✔  Select", command=lambda: tick(here, True))
            m.add_command(label="☐  Unselect", command=lambda: tick(here, False))
            m.add_command(label="✔✔  " + T("Select all failed", "Sab failed select"),
                          command=lambda: tick([k for k, v, tg in st_["out"] if tg == "fail"], True))
            m.add_command(label="✔✔  " + T("Select all", "Sab select"), command=lambda: tick([k for k, _, _ in st_["out"]], True))
            m.add_command(label="☐☐  " + T("Unselect all", "Sab unselect"), command=lambda: (tbl.checked.clear(), tbl._draw()))
            try:
                m.tk_popup(e.x_root, e.y_root)
            finally:
                m.grab_release()
        tbl.on_menu = hmenu
        bar = tk.Frame(win, bg="#1e2229"); bar.pack(fill="x", pady=6)
        ttk.Button(bar, text=T("Export CSV", "CSV export"),
                   command=lambda: self._export_csv([h for _, h in cols], st_["rows"], "ID History")).pack(side="left", padx=10)
        ttk.Button(bar, text="Close", command=win.destroy).pack(side="right", padx=10)
        load()

    def _history_window(self, title, data, cols, rowfn):
        win = tk.Toplevel(self); win.title(title); win.geometry("820x440")
        tv = ttk.Treeview(win, columns=cols, show="headings")
        for c in cols:
            tv.heading(c, text=c)
            tv.column(c, width=160 if c in ("Issue", "Time") else 120, anchor="w")
        tv.pack(fill="both", expand=True)
        rows = []
        for key, recs in data.items():
            for rec in recs:
                r = rowfn(key, rec)
                rows.append(r)
                tv.insert("", "end", values=r)
        bar = ttk.Frame(win); bar.pack(fill="x", pady=4)
        ttk.Button(bar, text=T("Export CSV", "CSV export"),
                   command=lambda: self._export_csv(cols, rows, title)).pack(side="left", padx=6)
        ttk.Button(bar, text="Close", command=win.destroy).pack(side="right", padx=6)

    def _export_csv(self, cols, rows, title):
        import csv
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            initialfile=f"{title.replace(' ', '_')}.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(cols)
                for r in rows:
                    w.writerow(r)
            messagebox.showinfo(T("Export", "Export"), T(f"Saved: {path}", f"Save ho gaya: {path}"))
        except Exception as e:
            messagebox.showerror("Error", str(e))

    # ---------- Post page ----------
    def _build_post_page(self):
        f = self.pages["Post"]
        side = tk.Frame(f, bg=PAL["panel"], width=190); side.pack(side="left", fill="y"); side.pack_propagate(False)
        tk.Label(side, text="POST", bg=PAL["panel"], fg="white", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=14, pady=(14, 10))
        self.post_kind = tk.StringVar(value="reel")
        self._side_btns = {}
        for key, label in [("reel", "Post Reels"), ("video", "Post Video"), ("photo", "Post Photo")]:
            b = tk.Button(side, text=label, anchor="w", relief="flat", bd=0,
                          font=("Segoe UI", 13, "bold"), padx=14, pady=10,
                          command=lambda k=key: self._select_post_kind(k))
            b.pack(fill="x", padx=8, pady=3)
            self._side_btns[key] = b
        self._select_post_kind("reel")

        cfg = ttk.LabelFrame(f, text=T("CONFIGURE POST", "CONFIGURE POST")); cfg.pack(side="left", fill="y", padx=8, pady=8)
        BIG = ("Segoe UI", 13, "bold"); MID = ("Segoe UI", 12)
        brow = ttk.Frame(cfg); brow.pack(fill="x", padx=8, pady=(18, 14))
        ttk.Label(brow, text=T("Show browsers while working:", "Kaam ke waqt browser dikhayein:"), font=BIG).pack(side="left")
        self._build_show_browser_controls(brow)

        def big_spin(label, var, lo, hi, note=""):
            row = ttk.Frame(cfg); row.pack(fill="x", padx=8, pady=14)
            ttk.Label(row, text=label, width=28, font=BIG).pack(side="left")
            sp = tk.Spinbox(row, from_=lo, to=hi, textvariable=var, width=6, font=BIG, justify="center")
            sp.pack(side="left", padx=6, ipady=2); _no_wheel(sp)
            if note:
                ttk.Label(row, text=note, style="Muted.TLabel", font=("Segoe UI", 10)).pack(side="left", padx=4)
        self.p_threads = tk.StringVar(value=str(load_settings().get("post_threads", 5)))
        big_spin(T("Number of running:", "Number of running:"), self.p_threads, 1, 100,
                 T("browsers at the same time", "ek waqt mein kitne browser"))
        self.p_per_page = tk.StringVar(value="3")       # default: har page par 3 (page ki apni ginti na ho to)
        pgr = ttk.Frame(cfg); pgr.pack(fill="x", padx=8, pady=(4, 14))
        self.pp_lbl = ttk.Label(pgr, text="Page reels: —", width=28, font=BIG)
        self.pp_lbl.pack(side="left")
        self.pp_var = tk.StringVar(value="")
        self.pp_sp = tk.Spinbox(pgr, from_=0, to=100, textvariable=self.pp_var, width=6, font=BIG, justify="center",
                                state="disabled")
        self.pp_sp.pack(side="left", padx=6, ipady=2); _no_wheel(self.pp_sp)
        self.pp_note = ttk.Label(pgr, text="", style="Muted.TLabel", font=("Segoe UI", 10)); self.pp_note.pack(side="left", padx=4)
        self._pp_page = None
        _iv_saved = load_settings().get("post_interval") or [40, 90, "sec"]
        self.p_interval = DurationRange(cfg, T("Interval between 2 posts:", "Do posts ke beech waqfa:"),
                                        _iv_saved[0], _iv_saved[1], _iv_saved[2] if len(_iv_saved) > 2 else "sec",
                                        width=28, font=BIG, pady=14)
        ttk.Separator(cfg).pack(fill="x", padx=8, pady=16)
        self.p_story_after = tk.IntVar(value=1 if load_settings().get("post_story_after") else 0)
        self.p_scroll_between = tk.IntVar(value=0)
        self.p_allow_dup = tk.IntVar(value=0)
        self.p_delete_after = tk.IntVar(value=0)
        for var, txt in ((self.p_story_after, T("After a reel, also put the same video on the page story", "Reel ke baad wahi video page ki story par bhi")),
                         (self.p_scroll_between, T("Keep the ID active between posts (scroll feed)", "Posts ke beech ID active rakhein (feed scroll)")),
                         (self.p_allow_dup, T("Allow duplicate video posting", "Same video dobara lagane dein")),
                         (self.p_delete_after, T("Delete posted video from device", "Post hui video PC se delete karein"))):
            tk.Checkbutton(cfg, text=txt, variable=var, font=MID, bg=PAL["bg"], fg="#e8edf7", selectcolor=PAL["panel2"],
                           activebackground=PAL["bg"], activeforeground="white", anchor="w", bd=0, highlightthickness=0
                           ).pack(anchor="w", padx=8, pady=12)
        # rotation hata diya (Danish) — andar se sirf 1 round
        self.p_rotation_on = tk.IntVar(value=0)
        self.p_rotation = tk.StringVar(value="1")

        class _Zero:
            def seconds(self):
                return 0
        self.p_rot_gap = _Zero()
        ttk.Separator(cfg).pack(fill="x", padx=8, pady=16)
        brow2 = ttk.Frame(cfg); brow2.pack(fill="x", padx=8, pady=12)
        tk.Button(brow2, text="💾  " + T("Save settings", "Save settings"), command=self._post_save_settings, bg="#18a058",
                  fg="white", activebackground="#128047", activeforeground="white", relief="flat", font=BIG, padx=16,
                  pady=6, cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(brow2, text="📊  " + T("Logs", "Logs"), command=self._lv_popout, bg="#2d7de0", fg="white",
                  activebackground="#1f5fb0", activeforeground="white", relief="flat", font=BIG, padx=16, pady=6,
                  cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(brow2, text="🕘  " + T("Page history", "Page history"), command=self._show_page_history, bg="#3a4258",
                  fg="white", activebackground="#3a3f48", activeforeground="white", relief="flat", font=BIG,
                  padx=16, pady=6, cursor="hand2").pack(side="left")

        self.post_panel = AccountPanel(f, self, on_start=self._start_post_batch, start_label="START", persist_key="post")

    def _select_post_kind(self, k):
        self.post_kind.set(k)
        try:
            self._page_pick(self.post_panel, getattr(self, "_pp_page", None))
        except Exception:
            pass
        for key, b in self._side_btns.items():
            if key == k:
                b.config(bg="#2d7de0", fg="white")
            else:
                b.config(bg=PAL["panel2"], fg="#cfe0ff")

    def _page_pick(self, panel, page):
        """Posting: Page List se page chuna — is page ki apni video ginti (na ho to default)."""
        if panel is not getattr(self, "post_panel", None) or not hasattr(self, "pp_lbl"):
            return
        self._pp_page = page
        if not page:
            self.pp_lbl.config(text={"reel": "Page reels: —", "video": "Page videos: —", "photo": "Page photos: —"}.get(
                self.post_kind.get(), "Page videos: —"))
            self.pp_var.set(""); self.pp_sp.config(state="disabled")
            self.pp_note.config(text=T("choose a page in Page List →", "Page List se page chunein →"))
            return
        ov = (load_settings().get("page_videos", {}) or {}).get(page)
        kn = {"reel": "Reels", "video": "Videos", "photo": "Photos"}.get(self.post_kind.get(), "Videos")
        self.pp_lbl.config(text=f"{page[:22]} — {kn}:")
        self.pp_sp.config(state="normal")
        self.pp_var.set(str(ov if ov is not None else (self._iv(self.p_per_page.get()) or 3)))
        self.pp_note.config(text=T("own" if ov is not None else "default — change it and press Save",
                                   "apni" if ov is not None else "default — badal kar Save dabayein"))

    def _post_save_settings(self):
        st = {"post_per_page": 3, "post_threads": self._iv(self.p_threads.get()) or 5,
              "post_story_after": bool(self.p_story_after.get()),
              "post_interval": [self.p_interval.vmin.get(), self.p_interval.vmax.get(), self.p_interval.unit.get()]}
        msg = T("Posting settings saved.", "Posting settings save ho gayin.")
        pg = getattr(self, "_pp_page", None)
        if pg and str(self.pp_var.get()).strip().isdigit():
            d = load_settings().get("page_videos", {}) or {}
            n = int(self.pp_var.get())
            if n == st["post_per_page"]:
                d.pop(pg, None); msg += T(f"  {pg}: default ({n}).", f"  {pg}: default ({n}).")
            else:
                d[pg] = n; msg += T(f"  {pg}: {n} video(s).", f"  {pg}: {n} video.")
            st["page_videos"] = d
        save_settings(st)
        self.log_q.put(msg)
        if pg:
            self._page_pick(self.post_panel, pg)
        messagebox.showinfo("Posting", msg)

    def _start_post_batch(self, accounts, only_pages=None, parent_batch=None, kind=None, per_page=None,
                          quiet=False, prefix=None):
        """START se pehle: har chune hue page ke folder mein videos kafi hain? Kam hon to pehle
        Content Source se download, phir posting (Danish: koi page khaali na rahe)."""
        kind_ = kind or self.post_kind.get()
        args = (accounts, only_pages, parent_batch, kind, per_page, quiet, prefix)
        if kind_ == "photo" or getattr(self, "_prefill_busy", False):
            return self._start_post_batch_now(*args)
        try:
            dflt = per_page if per_page is not None else (self._iv(self.p_per_page.get()) or 3)
            ov = load_settings().get("page_videos", {}) or {}
            srcs = sources_list()
            src_pages = {(x.get("page") or "").strip().lower() for x in srcs}
            low = []
            for a in accounts:
                for t in posting_targets(a):
                    pg = (t.get("name") or "").strip()
                    if not pg or pg.lower() not in src_pages or pg in low:
                        continue
                    if only_pages and a["id"] in only_pages and pg not in only_pages[a["id"]]:
                        continue
                    need = dflt if per_page is not None else (self._iv(ov.get(pg)) or dflt)
                    if count_unposted(pg, page_files(pg, kind_)) < need:
                        low.append(pg)
        except Exception as e:
            self.log_q.put(f"[Pre-check] {e}"); low = []
        if not low:
            return self._start_post_batch_now(*args)
        self._prefill_busy = True
        self.log_q.put(T(f"⬇ Before posting: {len(low)} page(s) have too few videos → downloading first: {', '.join(low)}",
                         f"⬇ Posting se pehle: {len(low)} page ke folder mein videos kam → pehle download: {', '.join(low)}"))

        def work():
            try:
                with _FETCH_LOCK:
                    allsrc = sources_list()
                    for pg in low:
                        if self.stop_flag.is_set():
                            break
                        for src in allsrc:
                            if (src.get("page") or "").strip().lower() == pg.lower():
                                try:
                                    fetch_tiktok(src, lambda m: self.log_q.put(m), stop=self.stop_flag.is_set)
                                except Exception as e:
                                    self.log_q.put(f"[Source] {pg}: {e}")
                                src["last_ts"] = time.time()
                    sources_save(allsrc)
            finally:
                self._prefill_busy = False

            def go():
                try:
                    self._src_refresh()
                except Exception:
                    pass
                if not self.stop_flag.is_set():
                    self._start_post_batch_now(*args)
            self.after(0, go)
        self.stop_flag.clear()
        threading.Thread(target=work, daemon=True).start()

    def _start_post_batch_now(self, accounts, only_pages=None, parent_batch=None, kind=None, per_page=None,
                              quiet=False, prefix=None):
        id_hist_new_run("Posting")
        kind = kind or self.post_kind.get()
        cfg = {
            "interval": self.p_interval.seconds(),
            "upload_wait": None,
            "rotation": (max(1, self._iv(self.p_rotation.get())) if self.p_rotation_on.get() else 1),
            "rot_gap": self.p_rot_gap.seconds(),
            "allow_dup": bool(self.p_allow_dup.get()),
            "scroll_between": bool(self.p_scroll_between.get()),
            "delete_after": bool(self.p_delete_after.get()),
            "per_page": max(0, self._iv(self.p_per_page.get())),
            "story_after": bool(self.p_story_after.get()),
        }
        if per_page is not None:
            cfg["per_page"] = per_page
            cfg["force_per_page"] = True
        if not quiet:
            save_settings({"post_per_page": cfg["per_page"], "post_threads": self._iv(self.p_threads.get()) or 5,
                           "post_interval": [self.p_interval.vmin.get(), self.p_interval.vmax.get(), self.p_interval.unit.get()]})
        jobs = []
        for a in accounts:
            files = list_media_in_folder(a.get("folder", ""), kind)
            has_page_folder = any(page_files(t.get("name") or "", kind) for t in posting_targets(a))
            if files or has_page_folder:
                jobs.append((a, files))
            else:
                self.log_q.put(T(f"[{a['name']}] folder not set/empty — skipped.", f"[{a['name']}] folder set/khali nahi — skip."))
        if not jobs:
            if quiet:
                self.log_q.put(T("[Schedule] page folder empty — nothing to post.", "[Schedule] page ka folder khaali — post ko kuch nahi."))
            else:
                messagebox.showwarning(T("Wait", "Ruko"), T("IDs have no folder set or it's empty (set a folder in Accounts).", "IDs ke folder set nahi ya khali hain (Accounts mein folder dein)."))
            return
        ready = self._apply_ix_daily_limit([a for a, _ in jobs])
        rid = {a["id"] for a in ready}
        jobs = [(a, fl) for a, fl in jobs if a["id"] in rid]
        if not jobs:
            return
        limit = self._iv(self.p_threads.get()) or 1
        self.stop_flag.clear()
        bid = new_log_batch(prefix or ("R" if parent_batch else "B"))
        CUR_BATCH["parent"] = parent_batch or ""
        if only_pages:
            cfg["only_pages"] = {k: set(v) for k, v in only_pages.items()}
        cfg["activity"] = {"reel": "Reel Post", "video": "Video Post", "photo": "Photo Post"}.get(kind, "Post")
        self.log_q.put(T(f"=== POST START: {len(jobs)} IDs, threads {limit}, {kind} — run {bid} ===",
                         f"=== POST START: {len(jobs)} IDs, threads {limit}, {kind} — run {bid} ==="))
        mgr = threading.Thread(target=self._run_pool, args=(jobs, kind, None, limit, cfg), daemon=True)
        mgr.start(); self.workers.append(mgr)

    # ---------- Interact page ----------
    def _pw_split(self, pw, frac=0.58):
        """PanedWindow ka divider shuru mein frac par (baayein hissa bada)."""
        def go(n=0):
            try:
                W = pw.winfo_width()
                if W < 200 and n < 20:
                    return self.after(200, lambda: go(n + 1))
                pw.sashpos(0, int(W * frac))
            except Exception:
                pass
        pw.bind("<Map>", lambda e: self.after(150, go), add="+")
        self.after(600, go)

    def _build_interact_page(self):
        f = self.pages["Interact"]
        pw = ttk.PanedWindow(f, orient="horizontal"); pw.pack(fill="both", expand=True)
        body = ttk.Frame(pw); pw.add(body, weight=3)
        rightf = ttk.Frame(pw); pw.add(rightf, weight=2)
        self._build_active_config(body)
        self.interact_panel = AccountPanel(rightf, self, on_start=self._start_active_batch,
                                           start_label="START", show_pages=False)
        self._pw_split(pw, 0.62)

    def _build_active_config(self, f):
        """Activities — do hisson mein, bade aur khule (Danish)."""
        try:
            stl = ttk.Style()
            stl.configure("Big.TCheckbutton", font=("Segoe UI", 12))
            stl.configure("BigB.TCheckbutton", font=("Segoe UI", 12, "bold"))
        except Exception:
            pass
        F = ("Segoe UI", 12)
        _sc = self._scroll_area(f, width=500, full=True)
        grid = ttk.LabelFrame(_sc, text=T("ACTIVITIES", "ACTIVITIES")); grid.pack(fill="both", expand=True, padx=4, pady=4)
        self._active_grid = grid
        cols = ttk.Frame(grid); cols.pack(fill="both", expand=True, padx=4, pady=6)
        cols.columnconfigure(0, weight=0); cols.columnconfigure(1, weight=1)
        L = ttk.Frame(cols); L.grid(row=0, column=0, sticky="nw", padx=(2, 6))
        R = ttk.Frame(cols); R.grid(row=0, column=1, sticky="nw", padx=(6, 2))
        self.active_vars = {}
        saved = load_active_settings()
        CW = 14
        RW = 12

        def sp(parent, var, lo=0, hi=100, w=5):
            x = tk.Spinbox(parent, from_=lo, to=hi, textvariable=var, width=w, font=F, justify="center")
            x.pack(side="left", padx=2); _no_wheel(x)
            return x

        def chk(parent, text, var, w=CW):
            ttk.Checkbutton(parent, text=text, variable=var, width=w, style="Big.TCheckbutton").pack(side="left")

        def rowf(parent):
            r = ttk.Frame(parent); r.pack(fill="x", padx=4, pady=6)
            return r

        def count_row(parent, key, label, d_on, d_c):
            d = saved.get(key, {})
            row = rowf(parent)
            onv = tk.IntVar(value=1 if d.get("on", d_on) else 0)
            cnt = tk.StringVar(value=str(d.get("count", d_c)))
            chk(row, label, onv); sp(row, cnt)
            self.active_vars[key] = {"on": onv, "count": cnt}

        def range_row(parent, key, label, d_on, dmn, dmx):
            d = saved.get(key, {})
            row = rowf(parent)
            onv = tk.IntVar(value=1 if d.get("on", d_on) else 0)
            vmn = tk.StringVar(value=str(d.get("min", dmn))); vmx = tk.StringVar(value=str(d.get("max", dmx)))
            chk(row, label, onv); sp(row, vmn, 0, 120, 4)
            ttk.Label(row, text="to", font=F).pack(side="left", padx=4)
            sp(row, vmx, 0, 120, 4)
            ttk.Label(row, text="min", font=F).pack(side="left", padx=4)
            self.active_vars[key] = {"on": onv, "min": vmn, "max": vmx}

        def head(parent, txt):
            ttk.Label(parent, text=txt, font=("Segoe UI", 12, "bold"), foreground="#22c3e6").pack(anchor="w", padx=4, pady=(8, 2))

        # ---------------- LEFT: roz ka kaam ----------------
        head(L, T("Daily activity", "Roz ka kaam"))
        count_row(L, "check_notification", "Check Notification", True, 3)
        range_row(L, "scroll_feed", "Scroll New Feed", True, 2, 3)
        range_row(L, "check_stories", "Check Stories", True, 1, 1)
        range_row(L, "scroll_videos", "Scroll Videos", True, 2, 3)
        range_row(L, "scroll_reels", "Scroll Reels", True, 1, 3)
        count_row(L, "confirm_friends", "Confirm Friends", True, 4)
        count_row(L, "add_friends", "Add Friends", False, 3)
        count_row(L, "reaction", "Reaction on Post", True, 2)
        d = saved.get("check_message", {})
        mrow = rowf(L)
        self._m_on = tk.IntVar(value=1 if d.get("on", True) else 0)
        self._m_cnt = tk.StringVar(value=str(d.get("count", 2)))
        self._m_rep = tk.IntVar(value=1 if d.get("reply_on", True) else 0)
        self._m_txt = tk.StringVar(value=d.get("reply_text", "{Hi|Hey|Holla}{\U0001F642|\U0001F60D}"))
        chk(mrow, "Check message", self._m_on); sp(mrow, self._m_cnt)
        ttk.Checkbutton(mrow, text="Reply", variable=self._m_rep, style="Big.TCheckbutton").pack(side="left", padx=2)
        tk.Entry(mrow, textvariable=self._m_txt, width=7, font=("Segoe UI", 10)).pack(side="left", padx=2, ipady=4)
        d = saved.get("comments", {})
        crow = rowf(L)
        self._c_on = tk.IntVar(value=1 if d.get("on", True) else 0)
        self._c_cnt = tk.StringVar(value=str(d.get("count", 1)))
        self._c_txt = tk.StringVar(value=d.get("text", "good, I agree with you"))
        chk(crow, "Comments on Post", self._c_on); sp(crow, self._c_cnt)
        tk.Entry(crow, textvariable=self._c_txt, width=14, font=("Segoe UI", 10)).pack(side="left", padx=2, ipady=4)
        head(L, T("ID info", "ID ki maloomat"))
        di = saved.get("detect_info", {"on": True})
        self._di_on = tk.IntVar(value=1 if di.get("on", True) else 0)
        r_ = rowf(L); chk(r_, T("Detect name, DOB, gender, location", "Naam, DOB, gender, location khud lao"), self._di_on, 0)
        pl = saved.get("primary_loc", {})
        self._pl_on = tk.IntVar(value=1 if pl.get("on") else 0)
        r_ = rowf(L); chk(r_, T("Check primary location", "Primary location check"), self._pl_on, 0)
        pm = saved.get("pro_mode", {})
        self._pm_on = tk.IntVar(value=1 if pm.get("on") else 0)
        r_ = rowf(L); chk(r_, T("Turn ON Professional mode (ID)", "Professional mode ON (ID)"), self._pm_on, 0)

        # hata diye (Danish): add friends / follow pages; status+copyright ab posting ke baad khud
        for key in ("add_friends_uid", "follow_pages"):
            self.active_vars[key] = {"on": tk.IntVar(value=0), "count": tk.StringVar(value="0"), "src": tk.StringVar(value="")}
        self._ps_on = tk.IntVar(value=0); self._ps_del = tk.IntVar(value=0)

        # ---------------- RIGHT: posts, story, groups ----------------
        head(R, T("Posts & story", "Posts aur story"))
        ck = saved.get("checkin", {})
        self._ck_on = tk.IntVar(value=1 if ck.get("on") else 0)
        self._ck_photo = tk.IntVar(value=1 if ck.get("photo") else 0)
        self._ck_cap = tk.StringVar(value=ck.get("caption", ""))
        self._ck_folder = tk.StringVar(value=ck.get("folder", "") or default_photo_dir())
        def dots(parent, var, kind="dir"):
            def pick():
                if kind == "dir":
                    v = filedialog.askdirectory(title=T("Choose folder", "Folder chuno"))
                else:
                    v = filedialog.askopenfilename(filetypes=[("Text", "*.txt"), ("All", "*.*")])
                if v:
                    var.set(v)
                    try:            # chuna hua folder foran save — dobara chunna na pare
                        save_active_settings(self._collect_active_settings())
                    except Exception:
                        pass
            tk.Button(parent, text="...", command=pick, bg="#1667d9", fg="white", relief="flat",
                      font=("Segoe UI", 10, "bold"), padx=5, cursor="hand2").pack(side="left", padx=2)

        def small(parent, var, w=14):
            tk.Entry(parent, textvariable=var, width=w, font=("Segoe UI", 10)).pack(side="left", padx=2, ipady=4)

        # Check-in: caption + ☑ Photo + folder + [...] — sab ek line
        ckr = rowf(R)
        chk(ckr, T("Check-in post", "Check-in post"), self._ck_on, RW)
        ttk.Checkbutton(ckr, text="Photo", variable=self._ck_photo, style="Big.TCheckbutton").pack(side="left", padx=(0, 2))
        small(ckr, self._ck_folder, 4); dots(ckr, self._ck_folder)
        pp = saved.get("photo_post", {})
        self._pp_on = tk.IntVar(value=1 if pp.get("on") else 0)
        self._pp_cap = tk.StringVar(value=pp.get("caption", ""))
        if not self._ck_folder.get():
            self._ck_folder.set(pp.get("folder", ""))
        self._pp_folder = tk.StringVar(value=pp.get("folder", ""))
        ppr = rowf(R)
        chk(ppr, T("Photo post", "Photo post"), self._pp_on, RW)
        small(ppr, self._pp_folder, 12); dots(ppr, self._pp_folder)
        sy = saved.get("story", {})
        self._sy_on = tk.IntVar(value=1 if sy.get("on") else 0)
        self._sy_cnt = tk.StringVar(value=str(sy.get("count", 1)))
        self._sy_folder = tk.StringVar(value=sy.get("folder", ""))
        syr = rowf(R)
        chk(syr, T("Create story", "Story lagao"), self._sy_on, RW); sp(syr, self._sy_cnt, 1, 10, 4)
        small(syr, self._sy_folder, 8); dots(syr, self._sy_folder)

        head(R, T("Groups", "Groups"))
        gj = saved.get("group_join", {})
        self._gj_on = tk.IntVar(value=1 if gj.get("on") else 0)
        self._gj_cnt = tk.StringVar(value=str(gj.get("count", 5)))
        self._gj_file = tk.StringVar(value=gj.get("file", ""))
        jr = rowf(R)
        chk(jr, T("Join groups", "Groups join"), self._gj_on, RW); sp(jr, self._gj_cnt, 1, 50, 4)
        small(jr, self._gj_file, 8); dots(jr, self._gj_file, kind="file")
        ga = saved.get("group_active", {})
        self._ga_on = tk.IntVar(value=1 if ga.get("on") else 0)
        self._ga_min = tk.StringVar(value=str(ga.get("min", 3)))
        self._ga_like = tk.IntVar(value=1 if ga.get("like", True) else 0)
        self._ga_comment = tk.IntVar(value=1 if ga.get("comment", True) else 0)
        gar = rowf(R)
        chk(gar, T("Active in groups", "Groups me active"), self._ga_on, RW); sp(gar, self._ga_min, 1, 120, 3)
        ttk.Checkbutton(gar, text="👍", variable=self._ga_like, style="Big.TCheckbutton").pack(side="left", padx=2)
        ttk.Checkbutton(gar, text="💬", variable=self._ga_comment, style="Big.TCheckbutton").pack(side="left")
        gp = saved.get("group_post", {})
        self._gp_on = tk.IntVar(value=1 if gp.get("on") else 0)
        self._gp_txt = tk.StringVar(value=gp.get("text", ""))
        gpr = rowf(R)
        chk(gpr, T("Post in groups", "Groups me post"), self._gp_on, RW)
        tk.Entry(gpr, textvariable=self._gp_txt, width=7, font=("Segoe UI", 10)).pack(side="left", padx=2, ipady=4)
        self._gp_folder = tk.StringVar(value=gp.get("photo_folder", ""))
        small(gpr, self._gp_folder, 4); dots(gpr, self._gp_folder)

        bottom = ttk.Frame(grid); bottom.pack(fill="x", padx=8, pady=(10, 8))
        self.active_loops = tk.StringVar(value="1")   # Loops hata diya (Danish)
        ttk.Label(bottom, text=T("Number of running:", "Number of running:"), font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 2))
        self.active_threads = tk.StringVar(value="5")
        sp(bottom, self.active_threads, 1, 50)
        tk.Button(bottom, text="💾  " + T("Save settings", "Save settings"), command=self._save_active_settings,
                  bg="#18a058", fg="white", relief="flat", font=("Segoe UI", 12, "bold"), padx=14, pady=4,
                  cursor="hand2").pack(side="right")

    def _collect_active_settings(self):
        v = self.active_vars
        def iv(x): return self._iv(x)
        return {
            "check_notification": {"on": bool(v["check_notification"]["on"].get()), "count": iv(v["check_notification"]["count"].get())},
            "scroll_feed": {"on": bool(v["scroll_feed"]["on"].get()), "min": iv(v["scroll_feed"]["min"].get()), "max": iv(v["scroll_feed"]["max"].get())},
            "check_stories": {"on": bool(v["check_stories"]["on"].get()), "min": iv(v["check_stories"]["min"].get()), "max": iv(v["check_stories"]["max"].get())},
            "scroll_videos": {"on": bool(v["scroll_videos"]["on"].get()), "min": iv(v["scroll_videos"]["min"].get()), "max": iv(v["scroll_videos"]["max"].get())},
            "scroll_reels": {"on": bool(v["scroll_reels"]["on"].get()), "min": iv(v["scroll_reels"]["min"].get()), "max": iv(v["scroll_reels"]["max"].get())},
            "confirm_friends": {"on": bool(v["confirm_friends"]["on"].get()), "count": iv(v["confirm_friends"]["count"].get())},
            "reaction": {"on": bool(v["reaction"]["on"].get()), "count": iv(v["reaction"]["count"].get())},
            "check_message": {"on": bool(self._m_on.get()), "count": iv(self._m_cnt.get()),
                               "reply_on": bool(self._m_rep.get()), "reply_text": self._m_txt.get()},
            "comments": {"on": bool(self._c_on.get()), "count": iv(self._c_cnt.get()), "text": self._c_txt.get()},
            "group_join": {"on": bool(self._gj_on.get()), "count": iv(self._gj_cnt.get()) or 5,
                           "file": self._gj_file.get().strip()},
            "group_active": {"on": bool(self._ga_on.get()), "min": iv(self._ga_min.get()) or 3,
                             "like": bool(self._ga_like.get()), "comment": bool(self._ga_comment.get())},
            "group_post": {"on": bool(self._gp_on.get()), "text": self._gp_txt.get(),
                           "photo_folder": self._gp_folder.get().strip()},
            "add_friends": {"on": bool(v["add_friends"]["on"].get()), "count": iv(v["add_friends"]["count"].get())},
            "add_friends_uid": {"on": bool(v["add_friends_uid"]["on"].get()), "count": iv(v["add_friends_uid"]["count"].get()),
                                "src": v["add_friends_uid"]["src"].get().strip()},
            "follow_pages": {"on": bool(v["follow_pages"]["on"].get()), "count": iv(v["follow_pages"]["count"].get()),
                             "src": v["follow_pages"]["src"].get().strip()},
            "page_status": {"on": bool(self._ps_on.get()), "delete_copyright": bool(self._ps_del.get())},
            "pro_mode": {"on": bool(self._pm_on.get())},
            "detect_info": {"on": bool(self._di_on.get())},
            "primary_loc": {"on": bool(self._pl_on.get())},
            "checkin": {"on": bool(self._ck_on.get()), "photo": bool(self._ck_photo.get()),
                        "caption": self._ck_cap.get(), "folder": self._ck_folder.get().strip()},
            "photo_post": {"on": bool(self._pp_on.get()), "caption": self._pp_cap.get(),
                           "folder": self._pp_folder.get().strip() or self._ck_folder.get().strip()},
            "story": {"on": bool(self._sy_on.get()), "count": iv(self._sy_cnt.get()) or 1,
                      "folder": self._sy_folder.get().strip()},
            "loops": iv(self.active_loops.get()) or 1,
        }

    def _save_active_settings(self):
        save_active_settings(self._collect_active_settings())
        messagebox.showinfo(T("Done", "Done"), T("Active settings saved.", "Active settings save ho gayin."))

    def _start_active_batch(self, accounts):
        s = self._collect_active_settings(); save_active_settings(s)
        ready = self._apply_ix_daily_limit(accounts)
        if not ready:
            return
        limit = self._iv(self.active_threads.get()) or 1
        self.stop_flag.clear()
        self.log_q.put(T(f"=== ACTIVE START: {len(ready)} IDs, threads {limit} ===", f"=== ACTIVE START: {len(ready)} IDs, threads {limit} ==="))
        id_hist_new_run("Active")
        mgr = threading.Thread(target=self._run_active_pool, args=(ready, s, limit), daemon=True)
        mgr.start(); self.workers.append(mgr)

    # ---------- LDPLAYER (Bob Prime jaisa) ----------
    def _build_ldwork_page(self):
        f = self.pages["LDPlayer"]
        B = {"bg": "#1c1f2b", "panel": "#252938", "panel2": "#2d3244", "line": "#3a4058", "blue": "#1a73e8",
             "blue2": "#1565c0", "text": "#e8ebf2", "muted": "#9aa4b8", "green": "#16a34a", "red": "#c62828"}
        self._B = B
        root = tk.Frame(f, bg=B["bg"]); root.pack(fill="both", expand=True)
        FS = ("Segoe UI", 10); FB = ("Segoe UI", 10, "bold")

        def btn(parent, text, cmd, bg=None, w=None):
            b = tk.Button(parent, text=text, command=cmd, bg=bg or B["blue"], fg="white", activebackground=B["blue2"],
                          activeforeground="white", relief="flat", bd=0, font=FB, padx=12, pady=4, cursor="hand2")
            if w:
                b.config(width=w)
            return b

        self._ldp_ck_imgs()

        def chk(parent, text, var, bg=None):
            bg = bg or B["panel"]
            return tk.Checkbutton(parent, text="  " + text, variable=var, bg=bg, fg=B["text"], selectcolor=bg,
                                  activebackground=bg, activeforeground=B["text"], font=("Segoe UI", 11), anchor="w",
                                  image=self._ldp_ck_off, selectimage=self._ldp_ck_on, compound="left", indicatoron=False,
                                  highlightthickness=0, bd=0, relief="flat", offrelief="flat", overrelief="flat", cursor="hand2")

        def spin(parent, var, lo=0, hi=9999, w=5):
            return tk.Spinbox(parent, from_=lo, to=hi, textvariable=var, width=w, bg=B["panel2"], fg=B["text"],
                              buttonbackground=B["panel2"], relief="flat", insertbackground="white", font=FS, justify="center")

        def lab(parent, text, fg=None, font=None, bg=None):
            return tk.Label(parent, text=text, bg=bg or B["panel"], fg=fg or B["text"], font=font or FS)

        self._ldp_btn, self._ldp_chk, self._ldp_spin, self._ldp_lab = btn, chk, spin, lab
        cfg = ld_cfg()
        # ---- top bar: Play / Stop / timer (Bob jaisa) ----
        top = tk.Frame(root, bg=B["bg"]); top.pack(fill="x", padx=10, pady=(8, 4))
        self._ldp_play = tk.Button(top, text="▶", command=self._ldp_play_click, bg=B["blue"], fg="white", relief="flat",
                                   font=("Segoe UI", 18, "bold"), width=3, cursor="hand2", activebackground=B["blue2"])
        self._ldp_play.pack(side="left")
        tk.Button(top, text="■", command=self._ldp_stop, bg=B["blue"], fg="white", relief="flat",
                  font=("Segoe UI", 18, "bold"), width=3, cursor="hand2", activebackground=B["blue2"]).pack(side="left", padx=6)
        self._ldp_timer = tk.Label(top, text="00:00:00", bg=B["bg"], fg=B["text"], font=("Segoe UI", 26, "bold"))
        self._ldp_timer.pack(side="left", padx=14)
        btn(top, "💾 Save", self._ldp_save_all).pack(side="right")
        btn(top, "🚩 Pages", self._ldp_show_pages, bg=B["red"]).pack(side="right", padx=4)
        btn(top, "👤 Accounts", lambda: (self._ldp_tab("am"), self._ldp_am_refresh()), bg=B["green"]).pack(side="right", padx=4)
        self._ldp_find = tk.StringVar()
        e = tk.Entry(top, textvariable=self._ldp_find, bg=B["panel2"], fg=B["text"], insertbackground="white",
                     relief="flat", font=FS, width=22)
        e.pack(side="right", padx=8, ipady=4)
        e.bind("<KeyRelease>", lambda ev: self._ldp_refresh())
        tk.Label(top, text="🔎", bg=B["bg"], fg=B["muted"], font=FS).pack(side="right")
        # ---- body: left running list + right tabs ----
        body = tk.Frame(root, bg=B["bg"]); body.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        import tkinter.font as _tkf
        left = tk.Frame(body, bg=B["panel"], width=_tkf.Font(family="Segoe UI", size=10).measure("x" * 52) + 20); left.pack(side="left", fill="y"); left.pack_propagate(False)
        lab(left, "  Running Devices", font=FB).pack(anchor="w", pady=(8, 4))
        self._ldp_run_tbl = LVTable(left, [("no", "No."), ("ld", "LD"), ("nm", "Name"), ("act", "Activity")],
                                    checkbox=False, font_size=10, row_scale=1.9,
                                    widths={"no": 34, "ld": 40, "nm": 120, "act": 260}, fixed=("no", "ld"))
        self._ldp_run_tbl.pack(fill="both", expand=True, padx=4, pady=4)
        right = tk.Frame(body, bg=B["bg"]); right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        tabs = tk.Frame(right, bg=B["bg"]); tabs.pack(fill="x")
        self._ldp_tabs, self._ldp_tabbtn = {}, {}
        holder = tk.Frame(right, bg=B["panel"]); holder.pack(fill="both", expand=True)
        for key, title in (("dev", "Devices"), ("act", "Active"), ("post", "Auto Post"), ("am", "Accounts"), ("pm", "Page Manager"),
                           ("rep", "Report")):
            fr = tk.Frame(holder, bg=B["panel"]); fr.place(relx=0, rely=0, relwidth=1, relheight=1)
            self._ldp_tabs[key] = fr
            b = tk.Label(tabs, text=f"   {title}   ", bg=B["bg"], fg=B["text"], font=("Segoe UI", 11, "bold"),
                         padx=10, pady=7, cursor="hand2")
            b.pack(side="left", padx=(0, 2))
            b.bind("<Button-1>", lambda ev, k=key: self._ldp_tab(k))
            self._ldp_tabbtn[key] = b
        self._ldp_build_devices(self._ldp_tabs["dev"], cfg)
        self._ldp_build_active(self._ldp_tabs["act"], cfg)
        self._ldp_build_post(self._ldp_tabs["post"], cfg)
        self._ldp_build_report(self._ldp_tabs["rep"])
        self._ldp_build_pm(self._ldp_tabs["pm"])
        self._ldp_build_am(self._ldp_tabs["am"])
        self._ldp_tab("dev")
        self._ldp_runner = None
        self._ldp_sched_done = set()
        self.after(3000, self._ldp_refresh)
        self.after(20000, self._ldp_sched_tick)

    def _ldp_ck_imgs(self):
        """Checkbox ki tasveerein: khali dabba (safed border) aur bhara (neela + mota safed tick)."""
        if getattr(self, "_ldp_ck_on", None):
            return
        n = max(18, int(18 * ui_zoom()))
        off = tk.PhotoImage(width=n, height=n); on = tk.PhotoImage(width=n, height=n)
        bgc, edge, blue = "#2d3244", "#d8dde8", "#1a73e8"
        off.put(bgc, to=(0, 0, n, n)); on.put(blue, to=(0, 0, n, n))
        for im, ec in ((off, edge), (on, "#ffffff")):
            im.put(ec, to=(0, 0, n, 2)); im.put(ec, to=(0, n - 2, n, n)); im.put(ec, to=(0, 0, 2, n)); im.put(ec, to=(n - 2, 0, n, n))
        t = max(2, n // 7)
        pts = []
        for i in range(n // 3):                    # tick ka chhota hissa
            pts.append((int(n * 0.22) + i, int(n * 0.50) + i))
        x0, y0 = pts[-1]
        for i in range(int(n * 0.45)):             # tick ka lamba hissa
            pts.append((x0 + i, y0 - i))
        for x, y in pts:
            on.put("#ffffff", to=(max(0, x), max(0, y - t // 2), min(n, x + t), min(n, y + t)))
        self._ldp_ck_off, self._ldp_ck_on = off, on

    def _ldp_tab(self, key):
        B = self._B
        self._ldp_tabs[key].tkraise()
        for k, b in self._ldp_tabbtn.items():
            b.config(bg=B["blue"] if k == key else B["bg"])
        self._ldp_cur = key
        if key == "rep":
            self._ldp_report_refresh()

    def _ldp_show_devices(self):
        self._ldp_tab("dev")

    def _ldp_show_pages(self):
        self._ldp_tab("pm"); self._ldp_pm_refresh()

    # ----- Devices tab -----
    def _ldp_build_devices(self, f, cfg):
        B = self._B; btn, chk, spin, lab = self._ldp_btn, self._ldp_chk, self._ldp_spin, self._ldp_lab
        r1 = tk.Frame(f, bg=B["panel"]); r1.pack(fill="x", padx=10, pady=(10, 2))
        lab(r1, "LDPlayer Location").pack(side="left")
        self._ldp_dir = tk.StringVar(value=cfg["ld_dir"])
        tk.Entry(r1, textvariable=self._ldp_dir, bg=B["panel2"], fg=B["text"], relief="flat", font=("Segoe UI", 10),
                 width=34, insertbackground="white").pack(side="left", padx=6, ipady=3)
        btn(r1, "Browse", lambda: self._ldp_browse(self._ldp_dir)).pack(side="left")
        r1 = tk.Frame(f, bg=B["panel"]); r1.pack(fill="x", padx=10, pady=2)
        lab(r1, "Bob Prime folder").pack(side="left")
        self._ldp_bob = tk.StringVar(value=cfg["bob_dir"])
        tk.Entry(r1, textvariable=self._ldp_bob, bg=B["panel2"], fg=B["text"], relief="flat", font=("Segoe UI", 10),
                 width=18, insertbackground="white").pack(side="left", padx=6, ipady=3)
        btn(r1, "⬇ Import from Bob", self._ldp_import, bg=B["green"]).pack(side="left", padx=4)
        btn(r1, "⟳ Load Devices", self._ldp_load_devices).pack(side="left", padx=4)
        r2 = tk.Frame(f, bg=B["panel"]); r2.pack(fill="x", padx=10, pady=4)
        self._ldp_v = {}
        def iv(k, v):
            self._ldp_v[k] = tk.IntVar(value=int(v)); return self._ldp_v[k]
        def bv(k, v):
            self._ldp_v[k] = tk.BooleanVar(value=bool(v)); return self._ldp_v[k]
        lab(r2, "Number of running").pack(side="left"); spin(r2, iv("running", cfg["running"]), 1, 64).pack(side="left", padx=6)
        lab(r2, "   Wait after Boot").pack(side="left"); spin(r2, iv("wait_boot", cfg["wait_boot"]), 0, 600).pack(side="left", padx=6)
        chk(r2, "Between Start", bv("between_on", cfg["between_on"])).pack(side="left", padx=(12, 0))
        spin(r2, iv("between", cfg["between"]), 0, 600).pack(side="left", padx=6)
        lab(r2, "   Group").pack(side="left")
        self._ldp_group = tk.StringVar(value="All Groups")
        self._ldp_gcb = ttk.Combobox(r2, textvariable=self._ldp_group, state="readonly", width=22,
                                     values=["All Groups"] + [g["name"] for g in cfg.get("groups", [])])
        self._ldp_gcb.pack(side="left", padx=6)
        self._ldp_gcb.bind("<<ComboboxSelected>>", lambda e: self._ldp_refresh())
        mid = tk.Frame(f, bg=B["panel"]); mid.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        cols = self._LDP_ACC_COLS
        self._ldp_tbl = LVTable(mid, cols, checkbox=True, select=True, font_size=10, row_scale=1.9,
                                widths=self._LDP_ACC_W, fixed=("ld", "pg", "run", "pf", "gen", "ctry"), on_menu=self._ldp_dev_menu,
                                on_double=lambda row: self._ldp_edit_acc(int(row[0])))
        import tkinter.font as _tkf
        side = tk.Frame(mid, bg=B["panel2"], width=_tkf.Font(family="Segoe UI", size=11).measure("Auto Advanced Config (540x960)") + 90)
        side.pack(side="right", fill="y", padx=(10, 34)); side.pack_propagate(False)
        self._ldp_tbl.pack(side="left", fill="both", expand=True)
        tk.Label(side, text=" Emulator Setting", bg=B["panel2"], fg=B["text"], font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(10, 8))
        def sc(text, k, default):
            c = chk(side, text, bv(k, default), bg=B["panel2"])
            c.pack(fill="x", padx=10, pady=3); return c
        sc("Check IP", "check_ip", cfg["check_ip"]); sc("Block IP (Pakistan)", "block_ip", cfg["block_ip"])
        sc("Auto Advanced Config (540x960)", "adv", cfg["adv"])
        rr = tk.Frame(side, bg=B["panel2"]); rr.pack(fill="x", padx=26)
        tk.Label(rr, text="CPU", bg=B["panel2"], fg=B["muted"]).pack(side="left"); spin(rr, iv("cpu", cfg["cpu"]), 1, 8, 3).pack(side="left", padx=4)
        tk.Label(rr, text="RAM", bg=B["panel2"], fg=B["muted"]).pack(side="left"); spin(rr, iv("ram", cfg["ram"]), 1024, 8192, 6).pack(side="left", padx=4)
        sc("Arrange LDPlayer", "arrange", cfg["arrange"])
        rr = tk.Frame(side, bg=B["panel2"]); rr.pack(fill="x", padx=26)
        tk.Label(rr, text="per row", bg=B["panel2"], fg=B["muted"]).pack(side="left"); spin(rr, iv("perrow", cfg["perrow"]), 1, 20, 3).pack(side="left", padx=4)
        rr = tk.Frame(side, bg=B["panel2"]); rr.pack(fill="x", padx=8, pady=3)
        tk.Label(rr, text="Clear cache every", bg=B["panel2"], fg=B["text"]).pack(side="left")
        spin(rr, iv("clear_cache_n", cfg["clear_cache_n"]), 0, 9999, 5).pack(side="left", padx=4)
        tk.Label(rr, text="runs", bg=B["panel2"], fg=B["muted"]).pack(side="left")
        sc("Close LDPlayer after its work", "close_after", cfg["close_after"])
        sc("Close all emulators when stop", "close_all_stop", cfg["close_all_stop"])
        tk.Frame(side, bg=B["panel2"], height=10).pack()
        btn(side, "▦ Arrange now", lambda: threading.Thread(target=ld_arrange, daemon=True).start()).pack(fill="x", padx=8, pady=2)
        btn(side, "✖ Close all LDPlayer", lambda: threading.Thread(target=lambda: LD._run(["quitall"]), daemon=True).start(),
            bg=B["red"]).pack(fill="x", padx=8, pady=2)
        self._ldp_foot = tk.Label(f, text="", bg=B["panel"], fg=B["muted"], font=("Segoe UI", 10), anchor="w")
        self._ldp_foot.pack(fill="x", padx=12, pady=(0, 6))

    def _ldp_browse(self, var):
        d = filedialog.askdirectory(title="Folder")
        if d:
            var.set(d)

    def _ldp_collect(self):
        kw = {k: v.get() for k, v in self._ldp_v.items()}
        kw["ld_dir"] = self._ldp_dir.get().strip(); kw["bob_dir"] = self._ldp_bob.get().strip()
        a = {}
        for k, vs in self._ldp_av.items():
            a[k] = [v.get() for v in vs]
        a["delay"] = [self._ldp_delay[0].get(), self._ldp_delay[1].get()]
        a["loop"] = self._ldp_loop.get()
        kw["active"] = a
        kw["schedule_on"] = self._ldp_sched.get(); kw["post_when_run"] = self._ldp_pwr.get()
        kw["active_on"] = self._ldp_act_on.get()
        return kw

    def _ldp_save_all(self, quiet=False):
        try:
            ld_save_cfg(**self._ldp_collect())
            if not quiet:
                self.log_q.put(T("[LDPlayer] Settings saved.", "[LDPlayer] Settings save."))
        except Exception as e:
            self.log_q.put(f"[LDPlayer] save: {e}")

    def _ldp_import(self):
        d = self._ldp_bob.get().strip()
        def work():
            try:
                n = bob_import(d, lambda m: self.log_q.put(m))
                def fin():
                    c = ld_cfg()
                    self._ldp_dir.set(c["ld_dir"])
                    for k, v in self._ldp_v.items():
                        if k in c:
                            try:
                                v.set(c[k])
                            except Exception:
                                pass
                    self._ldp_gcb["values"] = ["All Groups"] + [g["name"] for g in c.get("groups", [])]
                    self._ldp_refresh(); self._ldp_post_refresh()
                    messagebox.showinfo("Bob Prime", T(f"Imported {n[0]} IDs, {n[1]} pages, {n[2]} groups.",
                                                       f"{n[0]} IDs, {n[1]} pages, {n[2]} groups import ho gaye."))
                self.after(0, fin)
            except Exception as e:
                self.after(0, lambda m=str(e): messagebox.showerror("Bob Prime", m))
        threading.Thread(target=work, daemon=True).start()

    def _ldp_load_devices(self):
        def work():
            self._ldp_save_all(quiet=True)
            inst = LD.list_instances()
            d = ld_accounts()
            for it in inst:
                a = d.setdefault(str(it["index"]), {"index": it["index"]})
                a["ld_name"] = it["title"]
            ld_save_accounts(d)
            self._ldp_live = {it["index"]: it["running"] for it in inst}
            self.log_q.put(T(f"[LDPlayer] {len(inst)} LDPlayer found.", f"[LDPlayer] {len(inst)} LDPlayer mile."))
            self.after(0, self._ldp_refresh)
        threading.Thread(target=work, daemon=True).start()

    def _ldp_group_ids(self):
        g = self._ldp_group.get()
        if not g or g == "All Groups":
            return None
        for x in ld_cfg().get("groups", []):
            if x["name"] == g:
                return set(x.get("ids") or [])
        return None

    def _ldp_refresh(self):
        try:
            accs = ld_accounts()
        except Exception:
            return
        pages = ld_pages()
        pc = {}
        for p in pages:
            pc[p.get("ld")] = pc.get(p.get("ld"), 0) + 1
        gid = self._ldp_group_ids()
        q = (self._ldp_find.get() or "").strip().lower()
        live = getattr(self, "_ldp_live", {})
        gname = {}
        for g in ld_cfg().get("groups", []):
            for i in g.get("ids") or []:
                gname.setdefault(i, g["name"])
        rows = []
        for k in sorted(accs, key=lambda x: int(x)):
            a = accs[k]; i = int(k)
            if gid is not None and i not in gid:
                continue
            vals = self._ldp_acc_vals(i, a, gname, pc, live)
            if q and q not in " ".join(str(x).lower() for x in vals):
                continue
            st = str(a.get("status", "")).lower()
            tag = "fail" if any(w in st for w in ("checkpoint", "suspend", "die", "lock", "disabled")) else "ok"
            rows.append((k, vals, tag))
        self._ldp_tbl.set_rows(rows)
        n_bad = sum(1 for r in rows if r[2] == "fail")
        self._ldp_foot.config(text=f"  Total: {len(rows)}     Selected: {len(self._ldp_tbl.checked)}     "
                                   f"Checkpoint/Suspended: {n_bad}     Pages: {len(pages)}")

    def _ldp_ticked(self):
        return sorted(int(k) for k in (self._ldp_tbl.checked or self._ldp_tbl.selected))

    def _ldp_dev_menu(self, row, e):
        k = row[0]
        idxs = sorted(int(x) for x in self._ldp_scope(self._ldp_tbl, k))
        a = ld_accounts().get(str(k), {})
        m = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        m.add_command(label="📱  Open LDPlayer", command=lambda: [threading.Thread(target=LD.launch, args=(i,), daemon=True).start() for i in idxs])
        m.add_command(label="✖  Close LDPlayer", command=lambda: [threading.Thread(target=LD.quit, args=(i,), daemon=True).start() for i in idxs])
        m.add_command(label="⟳  Restart", command=lambda: [threading.Thread(target=lambda i=i: LD._run(["reboot", "--index", str(i)]), daemon=True).start() for i in idxs])
        m.add_separator()
        m.add_command(label="✔  Select", command=lambda: (self._ldp_tbl.checked.update(str(i) for i in idxs), self._ldp_refresh()))
        m.add_command(label="☐  Unselect", command=lambda: ([self._ldp_tbl.checked.discard(str(i)) for i in idxs], self._ldp_refresh()))
        gm = tk.Menu(m, tearoff=0)
        for g in ld_cfg().get("groups", []):
            gm.add_command(label=g["name"], command=lambda g=g: (self._ldp_tbl.checked.update(str(i) for i in g.get("ids") or []),
                                                               self._ldp_refresh()))
        m.add_cascade(label="⧉  Select group", menu=gm)
        sm = tk.Menu(m, tearoff=0)
        for nm_, test in (("Checkpoint / Suspended", lambda s: any(w in s for w in ("checkpoint", "suspend"))),
                          ("Live / Good", lambda s: s in ("", "live", "good", "-")), ):
            sm.add_command(label=nm_, command=lambda t=test: (self._ldp_tbl.checked.update(
                kk for kk, aa in ld_accounts().items() if t(str(aa.get("status", "")).lower())), self._ldp_refresh()))
        m.add_cascade(label="✔✔  Multiple select", menu=sm)
        m.add_separator()
        m.add_command(label="▶  Run Active now", command=lambda: self._ldp_start([(i, [("active", None)]) for i in idxs]))
        m.add_command(label="🎬  Run its pages' posts now", command=lambda: self._ldp_start(
            [(i, [("post", p) for p in ld_pages() if p.get("ld") == i and p.get("reel_dir")]) for i in idxs]))
        cm = tk.Menu(m, tearoff=0)
        for lbl, key in (("UID", "uid"), ("Email", "email"), ("Password", "password"), ("2FA", "twofa")):
            cm.add_command(label=lbl, command=lambda key=key: (self.clipboard_clear(), self.clipboard_append(
                "\n".join(str(ld_accounts().get(str(i), {}).get(key, "")) for i in idxs))))
        cm.add_command(label="Full info", command=lambda: (self.clipboard_clear(), self.clipboard_append("\n".join(
            "|".join(str(ld_accounts().get(str(i), {}).get(x, "")) for x in ("uid", "email", "password", "twofa", "name"))
            for i in idxs))))
        m.add_cascade(label="📋  Copy info", menu=cm)
        m.add_command(label="✏  Edit", command=lambda: self._ldp_edit_acc(int(k)))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _ldp_edit_acc(self, idx):
        a = ld_accounts().get(str(idx), {})
        w = tk.Toplevel(self); w.title(f"LD {idx}"); w.configure(bg=self._B["panel"]); w.transient(self)
        ents = {}
        for r, (k, t) in enumerate((("name", "Name"), ("uid", "UID"), ("email", "Email"), ("password", "Password"),
                                    ("twofa", "2FA"), ("status", "Status"), ("group", "Group"))):
            tk.Label(w, text=t, bg=self._B["panel"], fg=self._B["text"], font=("Segoe UI", 10)).grid(row=r, column=0, sticky="w", padx=10, pady=3)
            v = tk.StringVar(value=a.get(k, "")); ents[k] = v
            tk.Entry(w, textvariable=v, width=40, bg=self._B["panel2"], fg="white", insertbackground="white",
                     relief="flat").grid(row=r, column=1, padx=10, pady=3, ipady=3)
        def save():
            ld_update_acc(idx, **{k: v.get().strip() for k, v in ents.items()})
            w.destroy(); self._ldp_refresh()
        self._ldp_btn(w, "Save", save).grid(row=9, column=1, sticky="e", padx=10, pady=8)

    # ----- Active tab -----
    def _ldp_build_active(self, f, cfg):
        B = self._B; chk, spin, lab, btn = self._ldp_chk, self._ldp_spin, self._ldp_lab, self._ldp_btn
        a = cfg["active"]
        box = tk.Frame(f, bg=B["panel"]); box.pack(fill="both", expand=True, padx=30, pady=20)
        self._ldp_av = {}
        def row(r, key, title, kind, unit=""):
            v = a.get(key) or [False, 1, 1]
            on = tk.BooleanVar(value=bool(v[0])); vs = [on]
            chk(box, title, on).grid(row=r, column=0, sticky="w", pady=6, ipadx=4)
            n1 = tk.IntVar(value=int(v[1] if len(v) > 1 else 1)); vs.append(n1)
            spin(box, n1, 0, 999).grid(row=r, column=1, padx=6)
            if kind == "range":
                lab(box, "To").grid(row=r, column=2)
                n2 = tk.IntVar(value=int(v[2] if len(v) > 2 else v[1])); vs.append(n2)
                spin(box, n2, 0, 999).grid(row=r, column=3, padx=6)
                lab(box, unit or "Minutes", fg=B["muted"]).grid(row=r, column=4, sticky="w")
            self._ldp_av[key] = vs
        row(0, "notif", "Check Notification", "num")
        row(1, "feed", "Scroll New Feed", "range")
        row(2, "stories", "Check Stories", "range")
        row(3, "videos", "Scroll Videos", "range")
        row(4, "reels", "Scroll Reels", "range")
        row(5, "confirm", "Confirm Friends", "num")
        row(6, "add", "Add Friends", "num")
        row(7, "react", "Reaction on Post", "num")
        lab(box, "Delay between tasks (sec)").grid(row=8, column=0, sticky="w", pady=(10, 3))
        self._ldp_delay = [tk.IntVar(value=a["delay"][0]), tk.IntVar(value=a["delay"][1])]
        spin(box, self._ldp_delay[0], 0, 999).grid(row=8, column=1, padx=6, pady=(10, 3))
        lab(box, "To").grid(row=8, column=2, pady=(10, 3))
        spin(box, self._ldp_delay[1], 0, 999).grid(row=8, column=3, padx=6, pady=(10, 3))
        lab(box, "Number of Active Loop").grid(row=9, column=0, sticky="w", pady=3)
        self._ldp_loop = tk.IntVar(value=a.get("loop", 1))
        spin(box, self._ldp_loop, 1, 99).grid(row=9, column=1, padx=6)
        self._ldp_act_on = tk.BooleanVar(value=cfg.get("active_on", True))
        chk(box, "Enable Active when ▶ Play (ticked LDs in Devices)", self._ldp_act_on).grid(row=10, column=0, columnspan=4, sticky="w", pady=(14, 3))
        btn(box, "▶ Run Active on ticked LDs now", lambda: self._ldp_start([(i, [("active", None)]) for i in self._ldp_ticked()]),
            bg=B["green"]).grid(row=11, column=0, columnspan=3, sticky="w", pady=8)
        lab(box, T("Check-in with photo, story and primary location — next update.",
                   "Check-in photo ke saath, story aur primary location — agle update mein."), fg=B["muted"]).grid(
            row=12, column=0, columnspan=5, sticky="w", pady=(16, 0))

    # ----- Auto Post tab (Post Table) -----
    def _ldp_build_post(self, f, cfg):
        B = self._B; chk, spin, lab, btn = self._ldp_chk, self._ldp_spin, self._ldp_lab, self._ldp_btn
        top = tk.Frame(f, bg=B["panel"]); top.pack(fill="x", padx=10, pady=(10, 4))
        self._ldp_sched = tk.BooleanVar(value=cfg.get("schedule_on", False))
        self._ldp_pwr = tk.BooleanVar(value=cfg.get("post_when_run", False))
        chk(top, "Enable Schedule Post", self._ldp_sched).pack(side="left")
        chk(top, "Enable Post When Run (▶)", self._ldp_pwr).pack(side="left", padx=12)
        btn(top, "▶ Post ticked pages now", lambda: self._ldp_post_now(self._ldp_post_ticked()), bg=B["green"]).pack(side="right")
        self._ldp_pfoot = lab(top, "", fg=B["muted"]); self._ldp_pfoot.pack(side="right", padx=12)
        cols = [("ld", "LD"), ("pg", "Page Name"), ("st", "Status"), ("tm", "Time"), ("fl", "Reels Folder"), ("fc", "Files"),
                ("pn", "Posts"), ("wt", "Wait"), ("dl", "Delete"), ("dy", "Days"), ("en", "Enabled"), ("last", "Last post")]
        self._ldp_ptbl = LVTable(f, cols, checkbox=True, select=True, font_size=10, row_scale=1.9,
                                 widths={"ld": 46, "pg": 170, "st": 70, "tm": 110, "fl": 260, "fc": 60, "pn": 56, "wt": 56,
                                         "dl": 60, "dy": 120, "en": 70, "last": 150},
                                 fixed=("ld", "fc", "pn", "wt", "dl", "en"), on_menu=self._ldp_post_menu,
                                 on_double=lambda row: self._ldp_edit_page(row[0]))
        self._ldp_ptbl.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._ldp_post_refresh()

    def _ldp_post_ticked(self):
        keys = set(self._ldp_ptbl.checked) or set(self._ldp_ptbl.selected)
        return [p for p in ld_pages() if p.get("id") in keys]

    def _ldp_post_refresh(self):
        pages = ld_pages()
        hist = {}
        try:
            for p_name, lst in (_load(PAGE_HISTORY_FILE, {}) or {}).items():
                ok = [x for x in lst if x.get("status") == "success"]
                if ok:
                    hist[p_name] = ok[-1].get("time", "")
        except Exception:
            pass
        rows = []
        dn = "MTWTFSS"
        for p in sorted(pages, key=lambda x: (x.get("ld", 0), x.get("name", ""))):
            files = len(_ld_video_files(p.get("reel_dir", ""))) if p.get("reel_dir") else 0
            days = "".join(dn[i] if d else "·" for i, d in enumerate(p.get("days") or [True] * 7))
            vals = [p.get("ld"), p.get("name", ""), p.get("status", ""), ", ".join(s["time"] for s in p.get("slots", [])),
                    p.get("reel_dir", "") or "—", files, p.get("post_num", 1), p.get("upload_wait", 30),
                    "✔" if p.get("delete") else "", days, "✔" if p.get("enabled") else "", hist.get(p.get("name"), "")]
            tag = "mon" if p.get("enabled") else ("issue" if not p.get("reel_dir") else "ok")
            rows.append((p["id"], vals, tag))
        self._ldp_ptbl.set_rows(rows)
        self._ldp_pfoot.config(text=f"Total: {len(pages)}   Enabled: {sum(1 for p in pages if p.get('enabled'))}   "
                                    f"No folder: {sum(1 for p in pages if not p.get('reel_dir'))}")

    def _ldp_set_pages(self, ids, **kw):
        lst = ld_pages()
        for p in lst:
            if p.get("id") in ids:
                p.update(kw); p["user_edited"] = True
        ld_save_pages(lst); self._ldp_post_refresh()

    def _ldp_post_menu(self, row, e):
        k = row[0]
        ids = self._ldp_scope(self._ldp_ptbl, k)
        sel = [p for p in ld_pages() if p.get("id") in ids]
        m = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        m.add_command(label="▶  Run post now", command=lambda: self._ldp_post_now(sel))
        m.add_command(label="✏  Edit page", command=lambda: self._ldp_edit_page(k))
        m.add_separator()
        m.add_command(label="✔  Select", command=lambda: (self._ldp_ptbl.checked.update(ids), self._ldp_ptbl._draw()))
        m.add_command(label="☐  Unselect", command=lambda: ([self._ldp_ptbl.checked.discard(x) for x in ids], self._ldp_ptbl._draw()))
        m.add_command(label="🟢  Enable post", command=lambda: self._ldp_set_pages(ids, enabled=True))
        m.add_command(label="⚪  Disable post", command=lambda: self._ldp_set_pages(ids, enabled=False))
        m.add_separator()
        m.add_command(label="📂  Open folder", command=lambda: [os.startfile(p["reel_dir"]) for p in sel
                                                                if p.get("reel_dir") and os.path.isdir(p["reel_dir"])])
        def pick():
            d = filedialog.askdirectory(title="Reels folder")
            if d:
                self._ldp_set_pages(ids, reel_dir=d)
        m.add_command(label="📁  Select folder…", command=pick)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _ldp_edit_page(self, pid):
        p = next((x for x in ld_pages() if x.get("id") == pid), None)
        if not p:
            return
        B = self._B
        w = tk.Toplevel(self); w.title(f"Page Setup — {p.get('name')}"); w.configure(bg=B["panel"]); w.transient(self)
        v = {}
        def ent(r, key, title, val, width=44):
            tk.Label(w, text=title, bg=B["panel"], fg=B["text"], font=("Segoe UI", 10)).grid(row=r, column=0, sticky="w", padx=10, pady=3)
            v[key] = tk.StringVar(value=str(val)); tk.Entry(w, textvariable=v[key], width=width, bg=B["panel2"], fg="white",
                                                            insertbackground="white", relief="flat").grid(row=r, column=1, sticky="w", padx=10, pady=3, ipady=3)
        ent(0, "name", "Page Name", p.get("name", ""))
        ent(1, "uid", "Page ID", p.get("uid", ""))
        ent(2, "reel_dir", "Reels folder", p.get("reel_dir", ""))
        self._ldp_btn(w, "…", lambda: v["reel_dir"].set(filedialog.askdirectory() or v["reel_dir"].get())).grid(row=2, column=2)
        ent(3, "times", "Times (HH:MM, comma)", ", ".join(s["time"] for s in p.get("slots", [])))
        ent(4, "post_num", "Posts per time", p.get("post_num", 1), 8)
        ent(5, "upload_wait", "Wait after upload (s)", p.get("upload_wait", 30), 8)
        ent(6, "caption", "Caption {a|b}", p.get("caption", ""))
        ent(7, "hashtag", "Hashtags", p.get("hashtag", ""))
        bv = {k: tk.BooleanVar(value=bool(p.get(k))) for k in ("caption_file", "delete", "enabled")}
        rr = tk.Frame(w, bg=B["panel"]); rr.grid(row=8, column=0, columnspan=3, sticky="w", padx=6)
        for k, t in (("caption_file", "Caption from file"), ("delete", "Delete after post"), ("enabled", "Enable post")):
            self._ldp_chk(rr, t, bv[k]).pack(side="left", padx=4)
        dv = [tk.BooleanVar(value=d) for d in (p.get("days") or [True] * 7)]
        rr = tk.Frame(w, bg=B["panel"]); rr.grid(row=9, column=0, columnspan=3, sticky="w", padx=6)
        for i, t in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            self._ldp_chk(rr, t, dv[i]).pack(side="left")
        def save():
            import re as _re
            times = [t.strip() for t in v["times"].get().replace(";", ",").split(",") if _re.fullmatch(r"\d{1,2}:\d{2}", t.strip())]
            lst = ld_pages()
            for x in lst:
                if x.get("id") == pid:
                    x.update(name=v["name"].get().strip(), uid=v["uid"].get().strip(), reel_dir=v["reel_dir"].get().strip(),
                             slots=[{"time": f"{int(t.split(':')[0]):02d}:{t.split(':')[1]}", "kinds": ["reel"]} for t in times],
                             post_num=int(v["post_num"].get() or 1), upload_wait=int(v["upload_wait"].get() or 30),
                             caption=v["caption"].get(), hashtag=v["hashtag"].get(),
                             days=[d.get() for d in dv], user_edited=True, **{k: b.get() for k, b in bv.items()})
            ld_save_pages(lst); w.destroy(); self._ldp_post_refresh()
        self._ldp_btn(w, "💾 Save", save).grid(row=10, column=1, sticky="e", padx=10, pady=10)

    def _ldp_post_now(self, pages):
        by = {}
        for p in pages:
            if p.get("reel_dir"):
                by.setdefault(int(p["ld"]), []).append(("post", p))
        if not by:
            messagebox.showwarning("LDPlayer", T("Tick pages that have a Reels folder.", "Reels folder wale pages tick karein."))
            return
        self._ldp_start(sorted(by.items()))

    _LDP_ACC_COLS = [("ld", "LD"), ("nm", "Name"), ("uid", "UID"), ("em", "Email"), ("pw", "Password"), ("fa", "2FA"),
                     ("pl", "Primary Location"), ("cr", "Creation Date"), ("ip", "IP Location"), ("st", "Status"),
                     ("lu", "Last Update"), ("gr", "Group"), ("pf", "PF"), ("ctry", "Ctry"), ("fol", "Followers"),
                     ("dob", "DOB"), ("gen", "Sex"), ("dev", "Device"), ("pg", "Pages"), ("run", "Run")]
    _LDP_ACC_W = {"ld": 46, "nm": 150, "uid": 140, "em": 230, "pw": 120, "fa": 150, "pl": 170, "cr": 120, "ip": 130,
                  "st": 100, "lu": 100, "gr": 120, "pf": 40, "ctry": 50, "fol": 80, "dob": 110, "gen": 60, "dev": 130,
                  "pg": 56, "run": 46}

    def _ldp_acc_vals(self, i, a, gname, pc, live):
        run = self._ldp_runner.running if getattr(self, "_ldp_runner", None) else {}
        g = (a.get("gender") or "").upper()
        return [i, a.get("name", ""), a.get("uid", ""), a.get("email", ""), a.get("password", ""), a.get("twofa", ""),
                a.get("primary_loc", ""), a.get("created", ""), a.get("ip_loc", ""), a.get("status", "") or "-",
                a.get("last_update", ""), a.get("group") or gname.get(i, ""), "✔" if a.get("pf") else "",
                a.get("country", ""), a.get("followers", ""), a.get("dob", ""), {"FEMALE": "F", "MALE": "M"}.get(g, g[:1]),
                a.get("device", ""), pc.get(i, 0) or "", "▶" if live.get(i) or i in run else ""]

    @staticmethod
    def _ldp_scope(tbl, k):
        """Danish ka usool: jo select nahi kiya wo kaam mein nahi. Right-click wali line ticked ho to sab ticked;
        warna sirf wo line (+ jo lines saath mein highlight ki hon)."""
        if k in tbl.checked:
            return set(tbl.checked)
        if k not in tbl.selected:
            tbl._sel_set([k])
        return set(tbl.selected) | {k}

    # ----- Account Manager (Bob ka hara 👤 Accounts window) -----
    def _ldp_build_am(self, f):
        B = self._B; lab, btn = self._ldp_lab, self._ldp_btn
        top = tk.Frame(f, bg=B["panel"]); top.pack(fill="x", padx=10, pady=(10, 4))
        lab(top, "Group:").pack(side="left")
        self._ldp_am_grp = tk.StringVar(value="All")
        self._ldp_am_grpcb = ttk.Combobox(top, textvariable=self._ldp_am_grp, width=18, state="readonly")
        self._ldp_am_grpcb.pack(side="left", padx=6)
        self._ldp_am_grpcb.bind("<<ComboboxSelected>>", lambda e: self._ldp_am_refresh())
        self._ldp_am_q = tk.StringVar()
        lab(top, "  Search:").pack(side="left")
        en = tk.Entry(top, textvariable=self._ldp_am_q, bg=B["panel2"], fg=B["text"], insertbackground="white", relief="flat", width=24)
        en.pack(side="left", padx=6, ipady=3); en.bind("<KeyRelease>", lambda e: self._ldp_am_refresh())
        btn(top, "⟳ Refresh", self._ldp_am_refresh).pack(side="left", padx=6)
        self._ldp_am_foot = lab(top, "", fg=B["muted"]); self._ldp_am_foot.pack(side="right")
        self._ldp_am = LVTable(f, self._LDP_ACC_COLS, checkbox=True, select=True, font_size=10, row_scale=1.9,
                               widths=self._LDP_ACC_W, fixed=("ld", "pg", "run", "pf", "gen", "ctry"),
                               on_menu=self._ldp_am_menu, on_double=lambda row: self._ldp_edit_acc(int(row[0])))
        self._ldp_am.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._ldp_am_refresh()

    def _ldp_am_refresh(self):
        accs = ld_accounts(); pages = ld_pages()
        pc = {}
        for p in pages:
            pc[p.get("ld")] = pc.get(p.get("ld"), 0) + 1
        gname = {}
        for g in ld_cfg().get("groups", []):
            for i in g.get("ids") or []:
                gname.setdefault(i, g["name"])
        groups = sorted({a.get("group") or gname.get(int(k), "") for k, a in accs.items()} - {""})
        try:
            self._ldp_am_grpcb.config(values=["All"] + groups)
        except Exception:
            pass
        g = self._ldp_am_grp.get(); q = self._ldp_am_q.get().strip().lower()
        live = getattr(self, "_ldp_live", {})
        rows, bad = [], 0
        for k in sorted(accs, key=lambda x: int(x)):
            a = accs[k]; i = int(k)
            vals = self._ldp_acc_vals(i, a, gname, pc, live)
            if g not in ("", "All") and vals[11] != g:
                continue
            if q and q not in " ".join(str(x).lower() for x in vals):
                continue
            st = str(a.get("status", "")).lower()
            tag = "fail" if any(w in st for w in ("checkpoint", "suspend", "die", "lock", "disabled")) else "ok"
            bad += tag == "fail"
            rows.append((k, vals, tag))
        self._ldp_am.set_rows(rows)
        self._ldp_am_foot.config(text=f"Total: {len(rows)}    Checkpoint/Suspended: {bad}    Selected: {len(self._ldp_am.checked)}")

    def _ldp_am_menu(self, row, e):
        tbl = self._ldp_am; k = row[0]
        keys = self._ldp_scope(tbl, k)
        idxs = sorted(int(x) for x in keys)
        m = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        m.add_command(label="📱  Open LDPlayer", command=lambda: [threading.Thread(target=LD.launch, args=(i,), daemon=True).start() for i in idxs])
        m.add_command(label="✖  Close LDPlayer", command=lambda: [threading.Thread(target=LD.quit, args=(i,), daemon=True).start() for i in idxs])
        m.add_separator()
        m.add_command(label="✔  Select", command=lambda: (tbl.checked.update(keys), self._ldp_am_refresh()))
        m.add_command(label="☐  Unselect", command=lambda: ([tbl.checked.discard(x) for x in keys], self._ldp_am_refresh()))
        m.add_command(label="☑  Select all", command=lambda: (tbl.checked.update(r[0] for r in tbl.rows), self._ldp_am_refresh()))
        m.add_command(label="☐  Unselect all", command=lambda: (tbl.checked.clear(), self._ldp_am_refresh()))
        gm = tk.Menu(m, tearoff=0)
        for g in ld_cfg().get("groups", []):
            gm.add_command(label=g["name"], command=lambda g=g: (tbl.checked.update(str(i) for i in g.get("ids") or []), self._ldp_am_refresh()))
        m.add_cascade(label="☑  Multiple select ▸ By group", menu=gm)
        def add_group():
            from tkinter import simpledialog
            gn = simpledialog.askstring("Group", T("Group name:", "Group ka naam:"), parent=self)
            if gn is not None:
                for i in idxs:
                    ld_update_acc(i, group=gn.strip())
                self._ldp_am_refresh(); self._ldp_refresh()
        m.add_command(label="➕  Add to group…", command=add_group)
        def export(all_=False):
            import csv
            fp = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")], initialfile="ld_ids.csv")
            if not fp:
                return
            ac = ld_accounts(); ks = sorted(ac, key=int) if all_ else [str(i) for i in idxs]
            with open(fp, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh); w.writerow([t for _, t in self._LDP_ACC_COLS])
                for kk in ks:
                    w.writerow(self._ldp_acc_vals(int(kk), ac.get(kk, {}), {}, {}, {}))
        me = tk.Menu(m, tearoff=0)
        me.add_command(label="Selected", command=lambda: export(False)); me.add_command(label="Full", command=lambda: export(True))
        m.add_cascade(label="⤓  Export", menu=me)
        cm = tk.Menu(m, tearoff=0)
        for lbl, key in (("UID", "uid"), ("Email", "email"), ("Password", "password"), ("2FA", "twofa"), ("Name", "name")):
            cm.add_command(label=lbl, command=lambda key=key: (self.clipboard_clear(), self.clipboard_append(
                "\n".join(str(ld_accounts().get(str(i), {}).get(key, "")) for i in idxs))))
        cm.add_command(label="Full info", command=lambda: (self.clipboard_clear(), self.clipboard_append("\n".join(
            "|".join(str(ld_accounts().get(str(i), {}).get(x, "")) for x in ("uid", "email", "password", "twofa", "name"))
            for i in idxs))))
        m.add_cascade(label="📋  Copy info", menu=cm)
        m.add_command(label="🌐  View profile (in LDPlayer)", command=lambda: [threading.Thread(target=lambda i=i: (
            LD.launch(i), ld_wait_boot(i, 180) and (time.sleep(5), LD.open_url(i, f"fb://profile/{ld_accounts().get(str(i), {}).get('uid', '')}"))),
            daemon=True).start() for i in idxs[:4]])
        m.add_separator()
        m.add_command(label="▶  Run Active now", command=lambda: self._ldp_start([(i, [("active", None)]) for i in idxs]))
        m.add_command(label="🎬  Run its pages' posts now", command=lambda: self._ldp_start(
            [(i, [("post", p) for p in ld_pages() if p.get("ld") == i and p.get("reel_dir")]) for i in idxs]))
        m.add_command(label="✏  Edit", command=lambda: self._ldp_edit_acc(int(k)))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    # ----- Page Manager (Bob ka laal 🚩 Pages window) -----
    def _ldp_build_pm(self, f):
        B = self._B; lab, btn = self._ldp_lab, self._ldp_btn
        top = tk.Frame(f, bg=B["panel"]); top.pack(fill="x", padx=10, pady=(10, 4))
        lab(top, "Group:").pack(side="left")
        self._ldp_pm_grp = tk.StringVar(value="All")
        self._ldp_pm_grpcb = ttk.Combobox(top, textvariable=self._ldp_pm_grp, width=16, state="readonly")
        self._ldp_pm_grpcb.pack(side="left", padx=6)
        self._ldp_pm_grpcb.bind("<<ComboboxSelected>>", lambda e: self._ldp_pm_refresh())
        self._ldp_pm_q = tk.StringVar()
        lab(top, "  Search:").pack(side="left")
        en = tk.Entry(top, textvariable=self._ldp_pm_q, bg=B["panel2"], fg=B["text"], insertbackground="white", relief="flat", width=22)
        en.pack(side="left", padx=6, ipady=3); en.bind("<KeyRelease>", lambda e: self._ldp_pm_refresh())
        btn(top, "⟳ Refresh", self._ldp_pm_refresh).pack(side="left", padx=6)
        self._ldp_pm_foot = lab(top, "", fg=B["muted"]); self._ldp_pm_foot.pack(side="right")
        cols = [("no", "No."), ("ld", "LD"), ("pg", "Page Name"), ("uid", "ID"), ("fol", "Followers"), ("mon", "Monetization"),
                ("rch", "Reach"), ("eng", "Engage"), ("pc", "Posts"), ("st", "Status"), ("upd", "Last Update"), ("grp", "Group")]
        self._ldp_pm = LVTable(f, cols, checkbox=True, select=True, font_size=10, row_scale=1.9,
                               widths={"no": 44, "ld": 46, "pg": 190, "uid": 150, "fol": 80, "mon": 150, "rch": 90, "eng": 70,
                                       "pc": 60, "st": 80, "upd": 100, "grp": 110},
                               fixed=("no", "ld", "pc"), on_menu=self._ldp_pm_menu,
                               on_double=lambda row: self._ldp_pm_view([row[0]]))
        self._ldp_pm.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self._ldp_pm_refresh()

    def _ldp_pm_refresh(self):
        pages = ld_pages()
        grps = sorted({p.get("group") for p in pages if p.get("group")})
        try:
            self._ldp_pm_grpcb.config(values=["All"] + grps)
        except Exception:
            pass
        g = self._ldp_pm_grp.get(); q = self._ldp_pm_q.get().strip().lower()
        rows, n_iss, n_mon = [], 0, 0
        for i, p in enumerate(sorted(pages, key=lambda x: (int(x.get("ld", 0)), x.get("name", ""))), 1):
            if g not in ("", "All") and p.get("group") != g:
                continue
            if q and q not in (p.get("name", "") + " " + str(p.get("uid", "")) + " " + str(p.get("ld"))).lower():
                continue
            st = p.get("page_status") or p.get("status") or ""
            mon = p.get("monet") or ""
            iss = st and st.lower() not in ("good", "ok", "live")
            n_iss += 1 if iss else 0; n_mon += 1 if mon and mon.strip() not in ("", "-") else 0
            vals = [i, p.get("ld"), p.get("name", ""), p.get("uid", ""), p.get("followers", ""), mon, p.get("reach", ""),
                    p.get("engage", ""), p.get("posts_count", ""), st, p.get("last_update", ""), p.get("group", "")]
            rows.append((p["id"], vals, "issue" if iss else ("mon" if mon and "setup" not in mon.lower() else "ok")))
        self._ldp_pm.set_rows(rows)
        self._ldp_pm_foot.config(text=f"Total: {len(pages)}    Issues: {n_iss}    Monetize: {n_mon}")

    def _ldp_pm_sel(self, k=None):
        ids = set(self._ldp_pm.checked) | set(self._ldp_pm.selected)
        if k:
            ids.add(k)
        return [p for p in ld_pages() if p.get("id") in ids]

    def _ldp_pm_menu(self, row, e):
        k = row[0]
        ids = self._ldp_scope(self._ldp_pm, k)
        sel = [p for p in ld_pages() if p.get("id") in ids]
        tbl = self._ldp_pm
        m = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        m.add_command(label="📱  Open LDPlayer", command=lambda: [threading.Thread(target=LD.launch, args=(int(p["ld"]),), daemon=True).start()
                                                                  for p in {int(x["ld"]): x for x in sel}.values()])
        m.add_separator()
        m.add_command(label="✔  Select", command=lambda: (tbl.checked.update(ids), tbl._draw()))
        m.add_command(label="☐  Unselect", command=lambda: ([tbl.checked.discard(x) for x in ids], tbl._draw()))
        def select_to():
            keys = [r[0] for r in tbl.rows] if hasattr(tbl, "rows") else []
            if k in keys and tbl.checked:
                idxs = [keys.index(x) for x in tbl.checked if x in keys] + [keys.index(k)]
                tbl.checked.update(keys[min(idxs):max(idxs) + 1]); tbl._draw()
        m.add_command(label="⇣  Select to here", command=select_to)
        mg = tk.Menu(m, tearoff=0)
        for g in sorted({p.get("group") for p in ld_pages() if p.get("group")}):
            mg.add_command(label=g, command=lambda g=g: (tbl.checked.update(p["id"] for p in ld_pages() if p.get("group") == g), tbl._draw()))
        m.add_cascade(label="☑  Multiple select ▸ By group", menu=mg)
        m.add_command(label="➕  Add to group…", command=lambda: self._ldp_pm_group(ids))
        me = tk.Menu(m, tearoff=0)
        me.add_command(label="Selected", command=lambda: self._ldp_pm_export(sel))
        me.add_command(label="Full", command=lambda: self._ldp_pm_export(ld_pages()))
        m.add_cascade(label="⤓  Export", menu=me)
        m.add_command(label="⧉  Copy info", command=lambda: self._ldp_pm_copy(sel))
        m.add_command(label="🌐  View Page (in LDPlayer)", command=lambda: self._ldp_pm_view(list(ids)))
        mr = tk.Menu(m, tearoff=0)
        mr.add_command(label="Page from list", command=lambda: self._ldp_pm_remove(ids))
        mr.add_command(label="Page UID", command=lambda: self._ldp_pm_set(ids, uid=""))
        mr.add_command(label="Monetize status", command=lambda: self._ldp_pm_set(ids, monet=""))
        mr.add_command(label="Status", command=lambda: self._ldp_pm_set(ids, page_status="", status=""))
        m.add_cascade(label="🗑  Remove", menu=mr)
        mrun = tk.Menu(m, tearoff=0)
        mrun.add_command(label="Check Dashboard", command=lambda: self._ldp_pm_run(sel, "dashboard"))
        mrun.add_command(label="Delete All Posts…", command=lambda: self._ldp_pm_run(sel, "delete_posts"))
        mrun.add_command(label="Join Group by ID / Link…", command=lambda: self._ldp_pm_run(sel, "join_group"))
        mrun.add_command(label="Run post now", command=lambda: self._ldp_post_now(sel))
        m.add_cascade(label="▶  Run Page", menu=mrun)
        m.add_separator()
        m.add_command(label="⏹  Close LDPlayer", command=lambda: [threading.Thread(target=LD.quit, args=(int(p["ld"]),), daemon=True).start()
                                                                  for p in {int(x["ld"]): x for x in sel}.values()])
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _ldp_pm_set(self, ids, **kw):
        lst = ld_pages()
        for p in lst:
            if p.get("id") in ids:
                p.update(kw)
        ld_save_pages(lst); self._ldp_pm_refresh()

    def _ldp_pm_group(self, ids):
        from tkinter import simpledialog
        g = simpledialog.askstring("Group", T("Group name:", "Group ka naam:"), parent=self)
        if g is not None:
            self._ldp_pm_set(ids, group=g.strip())

    def _ldp_pm_remove(self, ids):
        if not messagebox.askyesno("Page Manager", T(f"Remove {len(ids)} page(s) from the list? (Facebook is not touched)",
                                                     f"{len(ids)} page list se hatayein? (Facebook ko kuch nahi hota)")):
            return
        ld_save_pages([p for p in ld_pages() if p.get("id") not in ids]); self._ldp_pm_refresh(); self._ldp_post_refresh()

    def _ldp_pm_export(self, pages):
        import csv
        fp = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")], initialfile="pages.csv")
        if not fp:
            return
        keys = ["ld", "name", "uid", "followers", "monet", "reach", "engage", "posts_count", "page_status", "last_update", "group", "reel_dir"]
        with open(fp, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh); w.writerow(keys)
            for p in pages:
                w.writerow([p.get(k, "") for k in keys])
        self.log(f"[Pages] exported {len(pages)} → {fp}")

    def _ldp_pm_copy(self, pages):
        txt = "\n".join(f"{p.get('ld')}\t{p.get('name','')}\t{p.get('uid','')}\t{p.get('followers','')}\t{p.get('monet','')}" for p in pages)
        self.clipboard_clear(); self.clipboard_append(txt)

    def _ldp_pm_view(self, ids):
        for p in [x for x in ld_pages() if x.get("id") in ids][:4]:
            def go(p=p):
                i = int(p["ld"]); LD.launch(i)
                if ld_wait_boot(i, 180):
                    time.sleep(5)
                    LD.open_url(i, f"fb://page/{p['uid']}" if p.get("uid") else LD._page_url(p.get("name", "")))
            threading.Thread(target=go, daemon=True).start()

    def _ldp_pm_run(self, pages, what):
        if not pages:
            return
        extra = None
        if what == "delete_posts":
            from tkinter import simpledialog
            names = ", ".join(p.get("name", "") for p in pages[:6]) + (" …" if len(pages) > 6 else "")
            a = messagebox.askyesnocancel("Delete Posts", T(
                f"Pages ({len(pages)}): {names}\n\nThis DELETES posts on Facebook and cannot be undone.\n\n"
                f"YES = delete ALL posts\nNO = choose how many latest posts\nCANCEL = stop",
                f"Pages ({len(pages)}): {names}\n\nYe Facebook se posts DELETE karega, wapas nahi aayengi.\n\n"
                f"YES = SAARI posts delete\nNO = kitni nayi posts, wo chuno\nCANCEL = ruk jao"), parent=self)
            if a is None:
                return
            if a:
                n = 0
            else:
                n = simpledialog.askinteger("Delete Posts", T("How many latest posts per page?", "Har page ki kitni nayi posts?"),
                                            parent=self, minvalue=1, maxvalue=5000, initialvalue=10)
                if not n:
                    return
            if not messagebox.askyesno("Delete Posts", T(f"Sure? {'ALL' if n == 0 else n} posts × {len(pages)} page(s): {names}",
                                                          f"Pakka? {'SAARI' if n == 0 else n} posts × {len(pages)} page(s): {names}"),
                                       parent=self):
                return
            extra = n
        elif what == "join_group":
            from tkinter import simpledialog
            extra = simpledialog.askstring("Join Group", T("Group IDs or links (comma separated):",
                                                           "Group IDs ya links (comma se alag):"), parent=self)
            if not extra:
                return
        by = {}
        for p in pages:
            by.setdefault(int(p["ld"]), []).append((what, (p, extra)))
        self._ldp_start(sorted(by.items()))

    # ----- Report tab (Bob ke Logs jaisa) -----
    def _ldp_build_report(self, f):
        """Report = bilkul Logs Viewer jaisa (search, runs dropdown, delete, export, folder, green monetize) — sirf LDPlayer runs."""
        self._ldp_rep_view = self._lv_build(f, popup=True, via="LDPlayer")

    def _ldp_report_refresh(self):
        self._logs_refresh()

    # ----- run control -----
    def _ldp_play_click(self):
        self._ldp_save_all(quiet=True)
        cfg = ld_cfg()
        jobs = {}
        if cfg.get("post_when_run"):
            for p in ld_pages():
                if p.get("enabled") and p.get("reel_dir"):
                    jobs.setdefault(int(p["ld"]), []).append(("post", p))
        if cfg.get("active_on"):
            for i in self._ldp_ticked():
                jobs.setdefault(i, []).append(("active", None))
        if not jobs:
            messagebox.showwarning("LDPlayer", T("Nothing to run: tick LDs in Devices (Active) or turn on 'Post When Run'.",
                                                 "Kuch nahi: Devices mein LD tick karein (Active) ya 'Post When Run' on karein."))
            return
        self._ldp_start(sorted(jobs.items()))

    def _ldp_start(self, jobs):
        jobs = [(i, t) for i, t in jobs if t]
        if not jobs:
            return
        if not ld_available():
            messagebox.showerror("LDPlayer", T("ldconsole.exe not found — set LDPlayer Location.", "ldconsole.exe nahi mila — LDPlayer Location dein."))
            return
        if self._ldp_runner and any(t.is_alive() for t in getattr(self, "_ldp_threads", [])):
            # chalte kaam ke baad karo
            self._ldp_queue = getattr(self, "_ldp_queue", []) + jobs
            self.log_q.put(T(f"[LDPlayer] Queued {len(jobs)} LD job(s).", f"[LDPlayer] {len(jobs)} LD kaam qatar mein."))
            return
        self._ldp_save_all(quiet=True)
        self.stop_flag.clear()
        self._ldp_runner = LDRunner(self, lambda m: self.log_q.put(m))
        t = threading.Thread(target=self._ldp_runner.run, args=(jobs,), daemon=True)
        t.start(); self._ldp_threads = [t]
        self._ldp_play.config(bg=self._B["green"])
        self._ldp_tick()

    def _ldp_stop(self):
        if self._ldp_runner:
            self._ldp_runner.stop.set()
            ids = list(self._ldp_runner.running.keys())
            def _close(ids=ids):
                for i in ids:
                    try:
                        LD.adb(i, f"shell am force-stop {LD.FB_PKG}", timeout=10)
                    except Exception:
                        pass
                    LD.quit(i)
            threading.Thread(target=_close, daemon=True).start()
        self._ldp_queue = []
        self.log_q.put(T("[LDPlayer] Stopping…", "[LDPlayer] Ruk raha hai…"))

    def _ldp_done(self):
        q = getattr(self, "_ldp_queue", [])
        self._ldp_play.config(bg=self._B["blue"])
        self._ldp_report_refresh(); self._ldp_post_refresh(); self._ldp_refresh()
        if q and not (self._ldp_runner and self._ldp_runner.stop.is_set()):
            self._ldp_queue = []
            self._ldp_runner = None
            self._ldp_start(q)

    def _ldp_tick(self):
        r = self._ldp_runner
        if r and r.started and any(t.is_alive() for t in getattr(self, "_ldp_threads", [])):
            s = int(time.time() - r.started)
            self._ldp_timer.config(text=f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}")
            self.after(1000, self._ldp_tick)

    def _ldp_running_refresh(self):
        r = self._ldp_runner
        if not r:
            return
        acc = ld_accounts()
        rows = [(str(i), [n, i, acc.get(str(i), {}).get("name", ""), act], "ok") for n, (i, act) in enumerate(sorted(r.running.items()), 1)]
        self._ldp_run_tbl.set_rows(rows)
        if getattr(self, "_ldp_cur", "") == "rep":
            self._ldp_report_refresh()

    def _ldp_sched_tick(self):
        """Har minute: 'Enable Schedule Post' on ho to jin pages ka waqt aa gaya unhein chalao."""
        try:
            cfg = ld_cfg()
            if cfg.get("schedule_on"):
                import datetime as _dt
                now = _dt.datetime.now()
                hm = now.strftime("%H:%M"); day = now.weekday(); dkey = now.strftime("%Y-%m-%d")
                due = {}
                for p in ld_pages():
                    if not (p.get("enabled") and p.get("reel_dir")) or not (p.get("days") or [True] * 7)[day]:
                        continue
                    for s_ in p.get("slots", []):
                        k = (dkey, p["id"], s_["time"])
                        if s_["time"] == hm and k not in self._ldp_sched_done:
                            self._ldp_sched_done.add(k)
                            due.setdefault(int(p["ld"]), []).append(("post", p))
                if due:
                    self.log_q.put(T(f"[LDPlayer] Schedule {hm}: {len(due)} LD", f"[LDPlayer] Schedule {hm}: {len(due)} LD"))
                    self._ldp_start(sorted(due.items()))
        except Exception as e:
            self.log_q.put(f"[LDPlayer] schedule: {e}")
        self.after(30000, self._ldp_sched_tick)


    # ---------- Schedule page ----------
    # ---------- SCHEDULE (har page ka apna time, 7 din ek saath) ----------
    def _build_schedule_page(self):
        f0 = self.pages["Schedule"]
        BIG = ("Segoe UI", 13, "bold"); MID = ("Segoe UI", 12)
        pw = ttk.PanedWindow(f0, orient="horizontal"); pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw); pw.add(left, weight=3)
        f = ttk.Frame(pw); pw.add(f, weight=2)
        self._pw_split(pw, 0.55)
        cfg = ttk.LabelFrame(left, text=T("SCHEDULE — each page posts by itself at its times", "SCHEDULE — har page apne time par khud post")); cfg.pack(fill="x")
        st = load_settings()
        r0 = ttk.Frame(cfg); r0.pack(fill="x", padx=10, pady=(12, 8))
        self.sch_on_btn = tk.Button(r0, font=BIG, relief="flat", padx=18, pady=6, cursor="hand2", fg="white",
                                    command=self._sch_toggle)
        self.sch_on_btn.pack(side="left")
        self.sch_status = ttk.Label(r0, text="", font=("Segoe UI", 11)); self.sch_status.pack(side="left", padx=12)
        self._sch_paint()
        r1 = ttk.Frame(cfg); r1.pack(fill="x", padx=10, pady=8)
        ttk.Label(r1, text=T("Times every day:", "Roz ke times:"), width=20, font=BIG).pack(side="left")
        self.sch_times = tk.StringVar(value=st.get("sch_times", "21:00, 21:30"))
        tk.Entry(r1, textvariable=self.sch_times, font=BIG, width=22).pack(side="left", ipady=3)
        ttk.Label(r1, text=T("  (24h, comma: 09:30, 21:00)", "  (24 ghante, comma: 09:30, 21:00)"), style="Muted.TLabel").pack(side="left")
        r2 = ttk.Frame(cfg); r2.pack(fill="x", padx=10, pady=8)
        ttk.Label(r2, text=T("For how many days:", "Kitne din:"), width=20, font=BIG).pack(side="left")
        self.sch_days = tk.StringVar(value=str(st.get("sch_days", 7)))
        sp = tk.Spinbox(r2, from_=1, to=60, textvariable=self.sch_days, width=5, font=BIG, justify="center",
                        command=self._sch_upd_until)
        sp.pack(side="left"); _no_wheel(sp)
        self.sch_until_lbl = ttk.Label(r2, text="", font=MID); self.sch_until_lbl.pack(side="left", padx=10)
        self.sch_days.trace_add("write", lambda *_: self._sch_upd_until())
        r3 = ttk.Frame(cfg); r3.pack(fill="x", padx=10, pady=8)
        ttk.Label(r3, text=T("Post kind:", "Kya post ho:"), width=20, font=BIG).pack(side="left")
        self.sch_kind = tk.StringVar(value=st.get("sch_kind", "reel"))
        for v_, t_ in (("reel", "Reels"), ("video", "Video")):
            tk.Radiobutton(r3, text=t_, value=v_, variable=self.sch_kind, font=MID, bg=PAL["bg"], fg="#e8edf7",
                           selectcolor=PAL["panel2"], activebackground=PAL["bg"]).pack(side="left", padx=6)
        r4 = ttk.Frame(cfg); r4.pack(fill="x", padx=10, pady=8)
        ttk.Label(r4, text=T("Low content:", "Low content:"), width=20, font=BIG).pack(side="left")
        ttk.Label(r4, text=T("auto-fetch new videos when fewer than", "jab videos is se kam hon to khud Fetch:"), font=MID).pack(side="left")
        self.low_min = tk.StringVar(value=str(st.get("low_min", 3)))
        sp2 = tk.Spinbox(r4, from_=1, to=50, textvariable=self.low_min, width=4, font=BIG, justify="center")
        sp2.pack(side="left", padx=6); _no_wheel(sp2)
        self.low_min.trace_add("write", lambda *_: save_settings({"low_min": self._iv(self.low_min.get()) or 3}))
        r5 = ttk.Frame(cfg); r5.pack(fill="x", padx=10, pady=(10, 14))
        tk.Button(r5, text="✔  " + T("Apply to ticked pages", "Tick pages par lagao"), command=self._sch_apply,
                  bg="#1667d9", fg="white", relief="flat", font=BIG, padx=16, pady=6, cursor="hand2").pack(side="left")
        tk.Button(r5, text="✖  " + T("Remove ticked pages", "Tick pages hatao"), command=self._sch_remove_ticked,
                  bg="#8b1e2a", fg="white", relief="flat", font=BIG, padx=16, pady=6, cursor="hand2").pack(side="left", padx=8)
        ttk.Label(left, text=T("Scheduled pages  (double-click 'Times' to change · right-click for more)",
                               "Schedule wale pages  ('Times' par double-click se badlein · right-click se aur)"),
                  font=BIG).pack(anchor="w", pady=(12, 4))
        cols = [("no", "No."), ("idn", "ID"), ("acc", "Account"), ("page", "Page"), ("times", "Times"),
                ("until", "Until"), ("next", "Next post"), ("last", "Last result"), ("left", "Videos left")]
        self.sch_tbl = LVTable(left, cols, font_size=12, checkbox=False, on_double=self._sch_edit,
                               on_menu=self._sch_menu)
        self.sch_tbl.pack(fill="both", expand=True)
        self.schedule_panel = AccountPanel(f, self, on_start=None, show_startstop=False)
        self._sch_upd_until()
        self.after(1500, self._sch_refresh)
        threading.Thread(target=self._sch_loop, daemon=True).start()
        self.after(90 * 1000, self._backup_auto_loop)      # roz ka backup (Google Drive)
        self.after(3 * 60 * 1000, self._cloud_loop)         # online account: har 15 minute save
        _kill_orphan_wireproxy()          # purane (pichli dafa / update se pehle ke) tunnels band — naye saaf chalenge

        def _code_ok():          # chhota update wala code theek khul gaya -> nishan hatao
            try:
                os.remove(os.path.join(DATA_DIR, "code", "starting.flag"))
            except Exception:
                pass
        self.after(5000, _code_ok)

    def _sch_data(self):
        return load_settings().get("page_sched", {}) or {}

    def _sch_save(self, d):
        save_settings({"page_sched": d})

    def _sch_paint(self):
        on = bool(load_settings().get("sch_on", False))
        self.sch_on_btn.config(text=("⏰  Schedule: ON" if on else "⏸  Schedule: OFF"),
                               bg=("#18a058" if on else "#5a6274"), activebackground=("#128047" if on else "#454c5c"))
        self.sch_status.config(text=T("Keep the PC and this app ON — posts go at their times.",
                                      "PC aur app ON rakhein — posts apne time par khud jayengi.") if on else
                               T("OFF — nothing will post by itself.", "OFF — khud kuch post nahi hoga."))

    def _sch_toggle(self):
        save_settings({"sch_on": not bool(load_settings().get("sch_on", False))})
        self._sch_paint()
        self.log_q.put("[Schedule] " + ("ON" if load_settings().get("sch_on") else "OFF"))

    def _sch_upd_until(self):
        import datetime as _dt
        try:
            n = max(1, int(self.sch_days.get()))
        except Exception:
            n = 7
        until = (_dt.date.today() + _dt.timedelta(days=n - 1)).strftime("%a %d %b")
        try:
            self.sch_until_lbl.config(text=T(f"today → {until}", f"aaj se → {until}"))
        except Exception:
            pass

    @staticmethod
    def _sch_parse_times(txt):
        import re as _re
        out = []
        for part in _re.split(r"[,;\s]+", txt or ""):
            m = _re.match(r"^(\d{1,2})[:.](\d{2})$", part.strip())
            if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
                out.append(f"{int(m.group(1)):02d}:{m.group(2)}")
        return sorted(set(out))

    def _sch_apply(self):
        import datetime as _dt
        times = self._sch_parse_times(self.sch_times.get())
        if not times:
            messagebox.showwarning("Schedule", T("Write times like 21:00, 21:30", "Times aise likhein: 21:00, 21:30")); return
        accs = self.schedule_panel.checked_accounts()
        if not accs:
            messagebox.showwarning("Schedule", T("Tick IDs on the right (their ticked pages get the schedule).",
                                                 "Daayein IDs tick karein (un ke tick pages par schedule lagega).")); return
        try:
            n = max(1, int(self.sch_days.get()))
        except Exception:
            n = 7
        today = _dt.date.today()
        d = self._sch_data(); cnt = 0
        for a in accs:
            for p_ in [p for p in (a.get("pages") or []) if p.get("enabled")]:
                old = d.get(p_["name"], {})
                d[p_["name"]] = {"acc_id": a["id"], "times": times, "kind": self.sch_kind.get(),
                                 "from": today.isoformat(), "until": (today + _dt.timedelta(days=n - 1)).isoformat(),
                                 "done": old.get("done", {}), "last": old.get("last", "")}
                cnt += 1
        self._sch_save(d)
        save_settings({"sch_times": self.sch_times.get(), "sch_days": n, "sch_kind": self.sch_kind.get()})
        if cnt == 0:
            messagebox.showwarning("Schedule", T("The ticked IDs have no ticked pages.", "Tick IDs ke koi page tick nahi."))
        else:
            if not load_settings().get("sch_on"):
                save_settings({"sch_on": True}); self._sch_paint()
            self.log_q.put(T(f"[Schedule] {cnt} page(s): {', '.join(times)} daily for {n} day(s).",
                             f"[Schedule] {cnt} page: roz {', '.join(times)} — {n} din."))
        self._sch_refresh()

    def _sch_remove_ticked(self):
        d = self._sch_data(); n = 0
        for a in self.schedule_panel.checked_accounts():
            for p_ in (a.get("pages") or []):
                if p_.get("enabled") and p_["name"] in d:
                    d.pop(p_["name"]); n += 1
        self._sch_save(d); self._sch_refresh()
        self.log_q.put(T(f"[Schedule] removed {n} page(s).", f"[Schedule] {n} page hataye."))

    def _sch_next(self, sc):
        import datetime as _dt
        now = _dt.datetime.now()
        try:
            d0 = max(_dt.date.fromisoformat(sc["from"]), now.date()); d1 = _dt.date.fromisoformat(sc["until"])
        except Exception:
            return ""
        day = d0
        while day <= d1:
            for t in sc.get("times", []):
                slot = f"{day.isoformat()} {t}"
                dt = _dt.datetime.fromisoformat(slot)
                if dt >= now - _dt.timedelta(minutes=1) and slot not in sc.get("done", {}):
                    return dt.strftime("%a %H:%M")
            day += _dt.timedelta(days=1)
        return T("finished", "khatam")

    def _sch_refresh(self):
        try:
            d = self._sch_data()
            num = {a["id"]: i for i, a in enumerate(load_accounts(), 1)}
            rows = []
            for i, (pg, sc) in enumerate(sorted(d.items()), 1):
                a = get_account(sc.get("acc_id")) or {}
                left = count_unposted(pg, page_files(pg, sc.get("kind", "reel")))
                lm = self._iv(load_settings().get("low_min", 3)) or 3
                tag = "fail" if str(sc.get("last", "")).startswith(("Fail", "Missed")) else "ok"
                rows.append((pg, [i, num.get(sc.get("acc_id"), ""), a.get("name", "?"), pg, ", ".join(sc.get("times", [])),
                                  sc.get("until", ""), self._sch_next(sc), sc.get("last", ""), left], tag,
                             {8: "#ffb020"} if left < lm else {}))
            self.sch_tbl.set_rows(rows)
        except Exception:
            pass
        self.after(30000, self._sch_refresh)

    def _sch_edit(self, row, col=None, e=None):
        pg = row[0]
        if col != "times":
            return
        from tkinter import simpledialog
        d = self._sch_data(); sc = d.get(pg)
        if not sc:
            return
        v = simpledialog.askstring("Schedule", T(f"Times for {pg} (e.g. 21:00, 21:30):", f"{pg} ke times (jaise 21:00, 21:30):"),
                                   initialvalue=", ".join(sc.get("times", [])), parent=self)
        if v is None:
            return
        t = self._sch_parse_times(v)
        if t:
            sc["times"] = t; self._sch_save(d); self._sch_refresh()

    def _sch_menu(self, row, e):
        pg = row[0]
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="▶  " + T("Post now (1 video)", "Abhi post karo (1 video)"), command=lambda: self._sch_fire(pg, manual=True))
        m.add_command(label="⏰  " + T("Change times…", "Times badlo…"), command=lambda: self._sch_edit(row, "times"))
        m.add_command(label="⬇  " + T("Fetch new videos now", "Abhi nayi videos Fetch"), command=lambda: self._low_content(pg, force=True))
        m.add_separator()
        m.add_command(label="✖  " + T("Remove from schedule", "Schedule se hatao"),
                      command=lambda: (self._sch_save({k: v for k, v in self._sch_data().items() if k != pg}), self._sch_refresh()))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _sch_fire(self, pages_by_acc, manual=False):
        """pages_by_acc = {acc_id: set(pages)} ya ek page ka naam."""
        if isinstance(pages_by_acc, str):
            sc = self._sch_data().get(pages_by_acc, {})
            pages_by_acc = {sc.get("acc_id"): {pages_by_acc}}
        kind = "reel"
        d = self._sch_data()
        for acc_id, pgs in pages_by_acc.items():
            a = get_account(acc_id)
            if not a:
                continue
            kind = d.get(next(iter(pgs)), {}).get("kind", "reel")
            SCHED_STARTING[acc_id] = time.time()
            self._start_post_batch([a], only_pages={acc_id: set(pgs)}, kind=kind, per_page=1, quiet=True, prefix="S")

    def _sch_loop(self):
        """Har 30 second: jis page ka time aa gaya, us par 1 video post (PC + app on hon)."""
        import datetime as _dt
        last_low = 0
        while True:
            try:
                st = load_settings()
                if st.get("sch_on"):
                    now = _dt.datetime.now(); today = now.date().isoformat()
                    d = st.get("page_sched", {}) or {}
                    due, changed = {}, False
                    for pg, sc in d.items():
                        if not (sc.get("from", "") <= today <= sc.get("until", "")):
                            continue
                        for t in sc.get("times", []):
                            slot = f"{today} {t}"
                            if slot in sc.setdefault("done", {}):
                                continue
                            dt = _dt.datetime.fromisoformat(slot)
                            late = (now - dt).total_seconds()
                            if late < 0:
                                continue
                            if late > 45 * 60:
                                sc["done"][slot] = "missed"; sc["last"] = T(f"Missed {t} (PC/app was off)", f"Missed {t} (PC/app band tha)")
                                changed = True
                                continue
                            acc_id = sc.get("acc_id")
                            if acc_id in BUSY_ACCS or time.time() - SCHED_STARTING.get(acc_id, 0) < 120:
                                continue                     # ID abhi kaam mein — agle chakkar mein
                            due.setdefault(acc_id, set()).add(pg)
                            sc["done"][slot] = "started"; sc["last"] = T(f"Posting {t}…", f"Post ho rahi {t}…")
                            changed = True
                    for sc in d.values():                     # purane din ka hisaab saaf
                        for k in [k for k in sc.get("done", {}) if k[:10] < (now.date() - _dt.timedelta(days=3)).isoformat()]:
                            sc["done"].pop(k, None); changed = True
                    if changed:
                        save_settings({"page_sched": d})
                    if due:
                        self.log_q.put(T(f"[Schedule] time reached → posting on {sum(len(v) for v in due.values())} page(s)",
                                         f"[Schedule] time aa gaya → {sum(len(v) for v in due.values())} page par post"))
                        self.after(0, lambda dd=due: self._sch_fire(dd))
                    if time.time() - last_low > 3600:        # ghante mein ek dafa low content check
                        last_low = time.time()
                        for pg, sc in d.items():
                            if sc.get("from", "") <= today <= sc.get("until", ""):
                                self._low_content(pg, kind=sc.get("kind", "reel"))
            except Exception as e:
                self.log_q.put(f"[Schedule] {e}")
            time.sleep(30)

    def _low_content(self, page, kind="reel", force=False):
        """Folder mein nayi videos kam hon to Content Sources se khud Fetch."""
        try:
            n = count_unposted(page, page_files(page, kind))
            lm = self._iv(load_settings().get("low_min", 3)) or 3
            if n >= lm and not force:
                return n
            srcs = [x for x in sources_list() if (x.get("page") or "").strip().lower() == page.strip().lower()]
            if not srcs:
                self.log_q.put(T(f"⚠ Low content: {page} — only {n} new video(s) left. No Content Source set for this page (add it in Content Sources).",
                                 f"⚠ Low content: {page} — sirf {n} nayi video bachi. Is page ka Content Source set nahi (Content Sources mein add karein)."))
                return n
            if _FETCH_LOCK.locked():
                self.log_q.put(T(f"Low content: {page} ({n} left) — a fetch is running, will retry.",
                                 f"Low content: {page} ({n} bachi) — fetch chal raha hai, baad mein."))
                return n
            self.log_q.put(T(f"⬇ Low content: {page} — only {n} new video(s) left → fetching new videos…",
                             f"⬇ Low content: {page} — sirf {n} nayi video → nayi videos Fetch ho rahi hain…"))

            def work():
                with _FETCH_LOCK:
                    allsrc = sources_list()
                    for src in allsrc:
                        if (src.get("page") or "").strip().lower() == page.strip().lower():
                            fetch_tiktok(src, lambda m: self.log_q.put(m)); src["last_ts"] = time.time()
                    sources_save(allsrc)
                try:
                    self.after(0, self._src_refresh)
                except Exception:
                    pass
            threading.Thread(target=work, daemon=True).start()
            return n
        except Exception as e:
            self.log_q.put(f"[Low content] {e}")
            return None

    # ---------- Guide page (in-app help, English) ----------
    GUIDE_TEXT = """
ACCOUNTS (Bob Prime style):
 - Table columns: No, Profile, Name, UID, Email, Email2, Pass, 2FA, Primary
   location, Creation date, IP location, Status (Live / Checkpoint / Disabled /
   Suspended / Die), Last update, Group, Country, DOB, Gender, Pages.
 - Right-click a row: Open browser, Edit, Select/Unselect, Set group, Export,
   Delete. Group filter + Search at the top. Export ▾ = FULL (Excel/CSV),
   TXT (email|pass|2fa|uid|name) or UID — of ticked IDs (or all).
 - ADD ACCOUNTS: choose the column order (e.g. UID | Pass | 2FA | Email |
   Email2) or Auto-detect, optional Group → "Choose .txt & ADD NOW".
   Each ID goes into its own browser profile (P001, P002 …).
 - Browser profiles: "Create profiles" (e.g. 10), "Auto-assign IDs → profiles".
 - UID is saved automatically after login. Edit any field in "Add / edit ID".

CONTENT SOURCES (sidebar):
 - Main media folder: make one folder, inside it one folder per page with the
   page's name (e.g. "Funny Cats Page"). "Match folders to pages" — Posting and
   API Pages then take each page's videos from its own folder automatically.
 - TikTok creators: choose a page + paste YOUR TikTok profile link → Add →
   Fetch. Videos download in HD into that page's folder, each with a .txt
   caption (original caption, max 4 hashtags) which is used when posting.
   Auto fetch every X hours.
ACTIVE → Check-in post: posts on the profile with the location = the city of
 the ID's IP (e.g. Dallas, Texas), your caption, + a photo from a folder.

SURFSHARK — different IP for every browser (no proxies to buy):
 Proxy Management → "How to get Surfshark files?" → download WireGuard .conf
 files for many US cities → Import .conf files → Check tunnels → tick IDs →
 "Assign tunnels to ticked IDs". Each browser shows CHECK IP (IP, city,
 country) when it opens. If a tunnel fails, that ID's browser is NOT opened.

ACTIVE (Bob Prime style) — every browser does a different random plan:
 notifications, feed, stories, videos, reels, likes, comments, inbox + reply,
 confirm friends, add friends (suggestions), add friends from a UID list,
 follow pages from a list, groups join/active/post, page status
 (Flagged / Not Recommended / restrictions) + monetization info, optional
 auto-delete of copyright-flagged items. Lists = .txt, one link/UID per line;
 already-done entries are skipped next time.

NEW LOOK: left sidebar → Dashboard (cards + recent activity), Accounts,
Proxy Management, Posting, API Pages, Active & Groups, Schedule, LDPlayer,
Logs, System Settings, Guide.

FB BROWSER (built-in, no ixBrowser needed) — System Settings → Browser:
 - Every ID gets its own profile folder + its own fingerprint (screen size,
   CPU, RAM, graphics card, canvas/audio noise) that stays the same always.
 - With a proxy, timezone + language + location follow the proxy's country.
   WebRTC IP leak is blocked. Engine: chrome (your installed Chrome, most
   natural) / chromium (built-in, downloads once) / msedge.
 - Per row + Window W x H: browsers open side by side in a grid. Mute audio.

PROXY MANAGEMENT: paste proxies → Add to pool → Check all (shows Ready/Dead,
latency, IP + country) → tick IDs in Accounts → "Assign to ticked IDs".

LOGS: Post Logs (every post, browser + API, OK/Failed) and Activity Log.

API PAGES tab (official Facebook API — safest, no browser/captcha/2FA):
 1. "How to get token?" shows the steps: Business Manager → System user →
    assign your Pages → Generate token (pages_show_list, pages_manage_posts,
    pages_read_engagement, publish_video, business_management, Never expire).
 2. Paste token → Fetch pages. All your pages appear in the list.
 3. Click a page → set Post type (reel/video/photo/text), Times (e.g.
    10:00, 18:30), Days, Rotation (order/random/newest), source folders,
    caption rule → SAVE PAGE SETTINGS. Tick ✔ in "On" to turn automation on.
 4. Caption: same-name .txt next to the video > captions file (random line)
    > file name > fallback caption. Page hashtags are added at the end.
 5. Same file never posts twice on a page. POST NOW posts immediately.
    Failed ones show ✖ in Tasks — select and "Retry selected failed".
 (Keep the app open — it checks the times every 20 seconds.)
FACEBOOK UPLOADER — FEATURES & HOW TO USE
==========================================================

This app posts to Facebook from many accounts (Reels / Video / Photo),
keeps accounts active (warm-up), works in Groups, controls LDPlayer
emulators, solves captchas, handles 2FA, and can be controlled remotely.

----------------------------------------------------------
GETTING STARTED
----------------------------------------------------------
1. ixBrowser (recommended): install ixBrowser, turn ON its Local API,
   and create one profile per account (remember each profile NAME).
   ixBrowser gives each profile its own IP + fingerprint — no proxy needed.
2. Best practice: log in to each account once, by hand, inside its
   ixBrowser profile. This clears captcha/2FA once; the app then skips login.

----------------------------------------------------------
1) ACCOUNTS (Account Management tab)
----------------------------------------------------------
Add / edit IDs on the left form:
 - Name: a label for the ID.
 - Email / Phone, Password: Facebook login.
 - Page name (optional): not needed — pages are detected automatically.
 - ixBrowser Profile: optional. Leave empty and the app CREATES a separate
   ixBrowser profile for this ID by itself (email, password, 2FA saved in it).
 - Proxy: leave empty in ixBrowser mode.
 - 2FA secret key: if 2-factor is ON, paste the secret key (same one you
   put in Google Authenticator / 2fa.live). The app makes the OTP itself —
   no website needed, works offline.
 - LDPlayer index: set only if this ID runs inside an LDPlayer emulator.
 - Videos folder: pick once — the folder where this ID's videos are.
   The folder's videos show below. Daily max: max videos/day for this page.
 - Hashtags: write once; they attach to every post automatically.

Buttons:
 - Save ID, New/clear form.
 - Bulk import from file (.txt): one ID per line:
       email|password|2FA secret
   (also works with : , ; space or tab; 2FA optional; a 2FA secret with
   spaces like "ABCD EFGH IJKL MNOP" is fine; phone number instead of email ok).
 - IP check (selected): shows that ID's real IP (confirm proxy/profile).
 - Page History / ID History: every post (date/time, video, success/fail +
   reason) and every login/error. Export to CSV from the window.

Table (right): tick the ✔ box to select. Select all / Unselect all.
 Delete selected (Ctrl+Z restores a deleted ID). Status shows Live / Die.

LOGIN SELECTED IDs (top-left box):
 1. Import your .txt, tick the IDs in the table (or Select all).
 2. "Open at once": how many browsers open together (5 or 10 etc.).
 3. Press LOGIN selected IDs. Each ID opens in its OWN ixBrowser profile
    (created automatically if missing), logs in, types the 2FA code itself.
 FREE ixBrowser plan (no API): open the profiles in ixBrowser yourself
    (Open in Batches), press "Capture open ixBrowser profiles". Profiles whose
    saved username = ID email link automatically; others you pick in a list.
    After that the app opens those profiles itself (same fingerprint).
 4. With "Detect pages after login" ON, the app finds all Facebook pages
    of that ID and saves them. STOP stops the queue.

PAGES (under the table, also on the POST tab):
 - Click any ID row → its pages appear below.
 - Tick ✔ the pages you want to post on (Tick all / Untick all).
 - Posting goes ONLY to the ticked pages of the ticked IDs. Nothing is
   posted to unticked IDs or unticked pages.
 - "Detect pages" refreshes the page list of the clicked ID (your ticks stay).
 - No page ticked → old behaviour (Page name field, else the profile itself).

----------------------------------------------------------
2) POST (Reels / Video / Photo)
----------------------------------------------------------
Left sidebar: pick Post Reels / Video / Photo.
Options:
 - Concurrent threads: how many IDs run at the same time.
 - Interval between 2 posts: wait between videos (sec/min/hour).
 - During the gap, keep the ID active (scroll feed): looks human.
 - Rotation: repeat all videos N times.
 - Allow duplicate: by default already-posted / duplicate files are skipped.
 - Delete posted video from device: removes only successfully posted files.
Videos come from each ID's own folder (set in Accounts). Caption = that
page's hashtags. Tick IDs in the table, then START. STOP ends after the
current post.

----------------------------------------------------------
3) INTERACT / GROUPS
----------------------------------------------------------
Tick the activities on the right, then START. These IDs will NOT post on
your wall — they only stay active / work in groups.
Activities: Check Notification, Scroll Feed/Stories/Videos/Reels,
Confirm Friends, Reaction (Like), Check message + Reply (spintax
{Hi|Hey} picks one at random), Comments on Post.
Group activities (also here):
 - Join trending groups (count): bot auto-joins suggested/trending groups.
 - Active in groups (min) + Like + Comment: scrolls group feed, likes and
   writes a RELEVANT comment, and SKIPS hate speech / nudity posts.
 - Post in groups (text): also posts your text in groups.
Loops: repeat all activities N times. Threads: how many IDs at once.

----------------------------------------------------------
4) LDPLAYER (Android emulator)
----------------------------------------------------------
Detect instances (auto). Tick the players (Select all / Unselect all).
Controls: Start / Stop / Open Facebook / Screenshot.
Working: choose action (Reel/Video/Photo/Active), a Videos folder (saved),
a Page (for reels), caption, and how many at once. START (work) runs them;
it is independent from the web Post tab, so both can run together.
Videos auto-push into each emulator's gallery and auto-select.

----------------------------------------------------------
5) SCHEDULE
----------------------------------------------------------
Pick action (Post or Active), kind, and a time (with AM/PM). Use the same
time for all IDs, or tick "different time per ID" and set each. Threads sets
how many at once. SCHEDULE START waits for the time, then runs.

----------------------------------------------------------
6) SETTINGS
----------------------------------------------------------
 - Update: "Check for updates" — one click updates the app from GitHub,
   no re-download/reinstall.
 - Language: English (default) or Roman Urdu (applies after restart).
 - Browser: ixBrowser (recommended), Chrome, or custom. ixBrowser daily
   limit optional.
 - AI (smart comments + skip hate/nudity): pick a FREE provider (Groq or
   Google Gemini), paste its free key. Used by Groups mode.
   Groq keys: console.groq.com/keys  |  Gemini: aistudio.google.com/apikey
 - Captcha: free local OCR solves the "Enter the characters" captcha (needs
   Tesseract OCR installed once, free). 2captcha key = backup for reCAPTCHA.
   Your own OCR API keys let other software use this solver.
 - Daily auto-upload / Daily active: run automatically every day at a time.
 - Auto-start with Windows: opens in the tray on boot.
 - Remote access: Telegram bot (control + alerts from anywhere) and a public
   tunnel for the phone app. LDPlayer path if not auto-found.

----------------------------------------------------------
LOGIN / SESSIONS
----------------------------------------------------------
After the first login the app does NOT log in again — each account's
session is saved in its profile, so next time it starts work directly.
You can also log in yourself beforehand (safest). If 2FA appears and a
secret key is set, the app enters the code automatically.

----------------------------------------------------------
STAYING SAFE
----------------------------------------------------------
Don't post too fast from too many IDs at once. Use gaps + warm-up. Keep
one profile/IP per ID. Warm up new IDs for a few days before posting.

----------------------------------------------------------
UPDATES
----------------------------------------------------------
Settings -> Update -> Check for updates. If a newer version exists it
downloads and replaces itself, then restarts. No manual download needed.
"""

    def _build_guide_page(self):
        f = self.pages["Guide"]
        bar = ttk.Frame(f); bar.pack(fill="x", padx=10, pady=(8, 0))
        ttk.Label(bar, text="GUIDE — how everything works",
                  font=("Segoe UI", 13, "bold")).pack(side="left")
        wrap = ttk.Frame(f); wrap.pack(fill="both", expand=True, padx=10, pady=8)
        sb = ttk.Scrollbar(wrap)
        sb.pack(side="right", fill="y")
        txt = tk.Text(wrap, wrap="word", yscrollcommand=sb.set,
                      font=("Consolas", 11), bg=PAL["field"], fg=PAL["text"], relief="flat", padx=10, pady=8)
        txt.pack(side="left", fill="both", expand=True)
        sb.config(command=txt.yview)
        txt.insert("1.0", self.GUIDE_TEXT)
        txt.config(state="disabled")

    # ---------- Settings page ----------
    def _build_settings_page(self):
        f = self._scroll_area(self.pages["Settings"], full=True)
        s = load_settings()
        _two = ttk.Frame(f); _two.pack(fill="both", expand=True)
        _two.columnconfigure(0, weight=1, uniform="setcols"); _two.columnconfigure(1, weight=1, uniform="setcols")
        colL = ttk.Frame(_two); colL.grid(row=0, column=0, sticky="nsew")
        colR = ttk.Frame(_two); colR.grid(row=0, column=1, sticky="nsew")

        # Update section (sab se upar)
        upd = ttk.LabelFrame(colL, text=T("Update", "Update"))
        upd.pack(fill="x", padx=12, pady=(12, 0))
        ur = ttk.Frame(upd); ur.pack(fill="x", padx=10, pady=6)
        ttk.Label(ur, text=T(f"Current version: {APP_VERSION}", f"Mojooda version: {APP_VERSION}"),
                  font=("Segoe UI", 11, "bold")).pack(side="left")
        ttk.Button(ur, text=T("Check for updates", "Update check karein"),
                   command=self._check_update_click).pack(side="left", padx=10)
        self.update_lbl = ttk.Label(ur, text="", foreground="#06c")
        self.update_lbl.pack(side="left", padx=6)
        self.set_auto_upd = tk.IntVar(value=1 if s.get("auto_update", True) else 0)
        ttk.Checkbutton(ur, text=T("Auto-update", "Auto-update"),
                        variable=self.set_auto_upd,
                        command=lambda: save_settings({"auto_update": bool(self.set_auto_upd.get())})).pack(side="left", padx=12)
        ttk.Label(upd, text=T("One click checks GitHub and updates — no need to re-download.",
                              "Aik click GitHub se check kar ke update kar deta hai — dobara download nahi."),
                  foreground="#8ea0bd").pack(anchor="w", padx=10, pady=(0, 6))

        lang = ttk.LabelFrame(colL, text="Language")
        lang.pack(fill="x", padx=12, pady=(12, 0))
        lr0 = ttk.Frame(lang); lr0.pack(fill="x", padx=10, pady=6)
        ttk.Label(lr0, text="Language:").pack(side="left")
        self.set_lang_disp = tk.StringVar(value=("English" if s.get("language", "en") == "en" else "Roman Urdu"))
        ttk.Combobox(lr0, textvariable=self.set_lang_disp, values=["English", "Roman Urdu"],
                     width=14, state="readonly").pack(side="left", padx=6)
        ttk.Label(lr0, text=T("(applies after restart)", "(tabdeeli restart ke baad)"),
                  foreground="#8ea0bd").pack(side="left")
        ttk.Label(lr0, text=T("   Text size:", "   Text size:")).pack(side="left")
        self.set_zoom = tk.StringVar(value=f"{int(round(ui_zoom() * 100))}%")
        zc = ttk.Combobox(lr0, textvariable=self.set_zoom, width=6, state="readonly",
                          values=("100%", "125%", "150%", "175%", "200%", "225%"))
        zc.pack(side="left", padx=4)
        def _zoom_now(e=None):
            try:
                save_settings({"ui_zoom": int(self.set_zoom.get().rstrip("%")) / 100.0})
                if messagebox.askyesno("Text size", T("Saved. Restart the app now to apply the new size?",
                                                      "Save ho gaya. Naya size lagane ke liye app abhi restart karein?")):
                    self._restart_app()
            except Exception:
                pass
        zc.bind("<<ComboboxSelected>>", _zoom_now)

        # --- bade font (Danish: settings saaf aur bade nazar aayen) ---
        try:
            _st = ttk.Style()
            _st.configure("Set.TLabel", font=("Segoe UI", 13))
            _st.configure("SetM.TLabel", font=("Segoe UI", 12), foreground="#8ea0bd")
            _st.configure("Set.TCheckbutton", font=("Segoe UI", 13))
            _st.configure("Set.TLabelframe.Label", font=("Segoe UI", 14, "bold"))
        except Exception:
            pass
        SF = ("Segoe UI", 13)
        def L(parent, text, **kw):
            return ttk.Label(parent, text=text, style="Set.TLabel", **kw)
        def C(parent, text, var):
            return ttk.Checkbutton(parent, text=text, variable=var, style="Set.TCheckbutton")
        def E(parent, var, w, show=None):
            e = tk.Entry(parent, textvariable=var, width=w, font=SF, show=show or "")
            e.pack(side="left", padx=6, ipady=3); return e
        for _lf in (upd, lang):
            try: _lf.configure(style="Set.TLabelframe")
            except Exception: pass

        # Browser — sirf FB Browser (Chrome / ixBrowser / custom path / W x H / ix limit hata diye)
        box = ttk.LabelFrame(colL, text=T("Browser — FB Browser (built-in anti-detect)", "Browser — FB Browser (built-in anti-detect)"),
                             style="Set.TLabelframe")
        box.pack(fill="x", padx=12, pady=12)
        self.set_browser = tk.StringVar(value="fbbrowser")
        self.set_path = tk.StringVar(value=s.get("browser_path", ""))
        self.set_fbb_w = tk.StringVar(value=str(s.get("fbb_w", 900)))
        self.set_fbb_h = tk.StringVar(value=str(s.get("fbb_h", 800)))
        self.set_ix_limit_on = tk.IntVar(value=0)
        self.set_ix_max = tk.StringVar(value=str(s.get("ix_max_per_day", 10)))
        L(box, T("Each ID gets its own fingerprint, IP and timezone.", "Har ID ka apna fingerprint, IP aur timezone."),
          ).pack(anchor="w", padx=12, pady=(6, 2))
        fr = ttk.Frame(box); fr.pack(fill="x", padx=12, pady=6)
        L(fr, T("Engine:", "Engine:")).pack(side="left")
        self.set_fbb_engine = tk.StringVar(value=s.get("fbb_engine", "chrome"))
        ttk.Combobox(fr, textvariable=self.set_fbb_engine, values=("chrome", "chromium", "msedge"),
                     width=9, state="readonly", font=SF).pack(side="left", padx=6)
        L(fr, T("Per row:", "Ek line mein:")).pack(side="left", padx=(14, 0))
        self.set_fbb_row = tk.StringVar(value=str(s.get("fbb_per_row", 4)))
        tk.Spinbox(fr, from_=1, to=10, textvariable=self.set_fbb_row, width=3, font=SF).pack(side="left", padx=6)
        fr2 = ttk.Frame(box); fr2.pack(fill="x", padx=12, pady=6)
        self.set_fbb_tile = tk.IntVar(value=1 if s.get("fbb_auto_tile", True) else 0)
        C(fr2, T("Auto-fit all browsers on screen", "Sab browsers screen par khud fit"), self.set_fbb_tile).pack(side="left")
        self.set_fbb_mute = tk.IntVar(value=1 if s.get("fbb_mute", True) else 0)
        C(fr2, T("Mute audio", "Awaz band"), self.set_fbb_mute).pack(side="left", padx=14)
        fr3 = ttk.Frame(box); fr3.pack(fill="x", padx=12, pady=6)
        L(fr3, T("Language (empty = from proxy):", "Zaban (khali = proxy se):")).pack(side="left")
        self.set_fbb_lang = tk.StringVar(value=s.get("fbb_lang", ""))
        E(fr3, self.set_fbb_lang, 7)
        ipr = ttk.Frame(box); ipr.pack(fill="x", padx=12, pady=(2, 8))
        self._build_ipf_controls(ipr)
        self._build_show_browser_controls(ipr)

        # AI (relevant comments + hate/nudity skip)
        aib = ttk.LabelFrame(colR, text=T("AI (smart comments + skip hate/nudity)",
                                       "AI (smart comments + hate/nudity skip)"), style="Set.TLabelframe")
        self._ai_presets = {
            "Claude": ("https://api.anthropic.com/v1", "claude-haiku-5-5"),
            "Groq (FREE)": ("https://api.groq.com/openai/v1", "llama-3.1-8b-instant"),
            "Google Gemini (FREE)": ("https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-2.0-flash"),
            "OpenRouter (free models)": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.1-8b-instruct:free"),
            "OpenAI (paid)": ("https://api.openai.com/v1", "gpt-4o-mini"),
        }
        pr0 = ttk.Frame(aib); pr0.pack(fill="x", padx=10, pady=(8, 4))
        L(pr0, T("Provider:", "Provider:"), width=9).pack(side="left")
        self.set_ai_provider = ttk.Combobox(pr0, values=list(self._ai_presets.keys()), state="readonly", width=22, font=SF)
        self.set_ai_provider.pack(side="left", padx=6)
        _cur_base = s.get("ai_base", "") or "https://api.groq.com/openai/v1"
        for _n, (_b, _m) in self._ai_presets.items():
            if _cur_base and _cur_base.rstrip("/") == _b.rstrip("/"):
                self.set_ai_provider.set(_n); break
        self.set_ai_provider.bind("<<ComboboxSelected>>", lambda e: self._ai_apply_preset())
        ar = ttk.Frame(aib); ar.pack(fill="x", padx=10, pady=4)
        L(ar, T("API key:", "API key:"), width=9).pack(side="left")
        self.set_ai_key = tk.StringVar(value=s.get("ai_key", ""))
        E(ar, self.set_ai_key, 20, show="•")
        ar2 = ttk.Frame(aib); ar2.pack(fill="x", padx=10, pady=(4, 10))
        L(ar2, T("Model:", "Model:"), width=9).pack(side="left")
        self.set_ai_model = tk.StringVar(value=s.get("ai_model", "llama-3.1-8b-instant"))
        E(ar2, self.set_ai_model, 20)
        self.set_ai_base = tk.StringVar(value=s.get("ai_base", "https://api.groq.com/openai/v1"))

        # Captcha solver
        cap = ttk.LabelFrame(colR, text=T("Captcha solver", "Captcha solver"), style="Set.TLabelframe")
        cap.pack(fill="x", padx=12, pady=(12, 10))
        aib.pack(fill="x", padx=12, pady=10, after=cap)
        self.set_local_ocr = tk.IntVar(value=1 if s.get("local_ocr", True) else 0)
        C(cap, T("Solve text captcha locally for FREE (OCR)", "Text captcha locally FREE solve karein (OCR)"),
          self.set_local_ocr).pack(anchor="w", padx=10, pady=(8, 4))
        cr = ttk.Frame(cap); cr.pack(fill="x", padx=10, pady=(4, 10))
        L(cr, T("2captcha API key:", "2captcha API key:")).pack(side="left")
        self.set_captcha_key = tk.StringVar(value=s.get("captcha_key", ""))
        E(cr, self.set_captcha_key, 20)
        # OCR API keys / 2captcha-compatible / Remote access / LDPlayer — UI se hata diye (values mehfooz)
        self.set_compat80 = tk.IntVar(value=0)
        self.set_tg_token = tk.StringVar(value=s.get("tg_token", ""))
        self.set_tg_chat = tk.StringVar(value=s.get("tg_chat", ""))
        self.set_tunnel_on = tk.IntVar(value=1 if s.get("tunnel_on") else 0)
        self.set_ld_path = tk.StringVar(value=s.get("ld_console_path", ""))

        # Backup (Google Drive) — naye PC par sab wapas
        bk = ttk.LabelFrame(colR, text=T("Backup — Google Drive (IDs, logins, pages, tunnels, settings)",
                                         "Backup — Google Drive (IDs, login, pages, tunnels, settings)"), style="Set.TLabelframe")
        bk.pack(fill="x", padx=12, pady=10)
        self.set_backup_dir = tk.StringVar(value=backup_dir())
        br = ttk.Frame(bk); br.pack(fill="x", padx=10, pady=(8, 4))
        L(br, T("Google Drive:", "Google Drive:")).pack(side="left")
        E(br, self.set_backup_dir, 26)
        def _pick_bk():
            d = filedialog.askdirectory(title="Backup folder (Google Drive)")
            if d:
                self.set_backup_dir.set(d)
                save_settings({"backup_dir": d})
        ttk.Button(br, text="...", width=3, command=_pick_bk).pack(side="left")
        br2 = ttk.Frame(bk); br2.pack(fill="x", padx=10, pady=(2, 4))
        L(br2, T("PC folder:", "PC folder:")).pack(side="left")
        self.set_backup_dir2 = tk.StringVar(value=backup_dir2())
        E(br2, self.set_backup_dir2, 24)
        def _pick_bk2():
            d = filedialog.askdirectory(title="Backup folder (PC)")
            if d:
                self.set_backup_dir2.set(d); save_settings({"backup_dir2": d})
        ttk.Button(br2, text="...", width=3, command=_pick_bk2).pack(side="left")
        self.set_backup_auto = tk.IntVar(value=1 if s.get("backup_auto", True) else 0)
        C(bk, T("Automatic backup every day", "Har roz khud backup"), self.set_backup_auto).pack(anchor="w", padx=10, pady=2)
        bb = ttk.Frame(bk); bb.pack(fill="x", padx=10, pady=(4, 6))
        tk.Button(bb, text=T("⬆ Backup now", "⬆ Abhi backup"), command=self._backup_now, bg="#1667d9", fg="white",
                  relief="flat", font=("Segoe UI", 12, "bold"), padx=12, pady=3, cursor="hand2").pack(side="left")
        tk.Button(bb, text=T("⬇ Restore from backup", "⬇ Backup se wapas"), command=self._restore_now, bg="#8a5a12",
                  fg="white", relief="flat", font=("Segoe UI", 12, "bold"), padx=12, pady=3, cursor="hand2").pack(side="left", padx=8)
        _ca = (s.get("cloud") or {}).get("email")
        self._cloud_btn = tk.Button(bb, text=("☁ " + _ca) if _ca else T("☁ Account (Sign In)", "☁ Account (Sign In)"),
                                    command=self._cloud_dialog, bg="#16a34a", fg="white", relief="flat",
                                    font=("Segoe UI", 12, "bold"), padx=12, pady=3, cursor="hand2")
        self._cloud_btn.pack(side="left")
        _bl = s.get("backup_last")
        self._bk_lbl = ttk.Label(bk, text=(T("Last backup: ", "Aakhri backup: ") + time.strftime("%Y-%m-%d %H:%M", time.localtime(_bl)))
                                 if _bl else T("No backup yet.", "Abhi koi backup nahi."), style="SetM.TLabel")
        self._bk_lbl.pack(anchor="w", padx=10, pady=(0, 2))
        ttk.Label(bk, text=T("Saved in both places. Google Drive needs 'Google Drive for Desktop' on this PC. "
                             "Videos are not backed up — they download again from TikTok links.",
                             "Dono jagah save hota hai. Google Drive ke liye is PC par 'Google Drive for Desktop' chahiye. "
                             "Videos backup nahi hoti — TikTok links se dobara download hongi."),
                  style="SetM.TLabel", wraplength=600, justify="left").pack(anchor="w", padx=10, pady=(0, 8))

        # Daily auto-upload
        da = ttk.LabelFrame(colR, text=T("Daily auto-upload (runs automatically at this time)", "Daily auto-upload (roz isi time khud chale)"),
                            style="Set.TLabelframe")
        da.pack(fill="x", padx=12, pady=10)
        self.set_daily_auto = tk.IntVar(value=1 if s.get("daily_auto") else 0)
        C(da, T("Auto-upload on all IDs every day at this time", "Har roz isi waqt sab IDs par auto-upload karein"),
          self.set_daily_auto).pack(anchor="w", padx=10, pady=(8, 4))
        tr = ttk.Frame(da); tr.pack(fill="x", padx=10, pady=4)
        L(tr, T("Time:", "Time:")).pack(side="left")
        dt = s.get("daily_time", "20:00")
        try:
            dh, dm = [int(x) for x in dt.split(":")]
        except Exception:
            dh, dm = 20, 0
        ap = "AM" if dh < 12 else "PM"
        h12 = dh % 12 or 12
        self.set_daily_time = TimePicker(tr, h12, dm, ap)
        self.set_daily_time.pack(side="left", padx=6)
        L(tr, T("Kind:", "Kind:")).pack(side="left", padx=(12, 2))
        self.set_daily_kind = tk.StringVar(value=s.get("daily_kind", "reel"))
        ttk.Combobox(tr, textvariable=self.set_daily_kind, values=["reel", "video", "photo"],
                     width=7, state="readonly", font=SF).pack(side="left")
        ar = ttk.Frame(da); ar.pack(fill="x", padx=10, pady=4)
        self.set_daily_active = tk.IntVar(value=1 if s.get("daily_active") else 0)
        C(ar, T("Daily ACTIVE (warm-up) auto — time:", "Daily ACTIVE (warm-up) auto — time:"), self.set_daily_active).pack(side="left")
        at = s.get("daily_active_time", "10:00")
        try:
            ah, am = [int(x) for x in at.split(":")]
        except Exception:
            ah, am = 10, 0
        aap = "AM" if ah < 12 else "PM"
        self.set_daily_active_time = TimePicker(ar, ah % 12 or 12, am, aap)
        self.set_daily_active_time.pack(side="left", padx=6)
        self.set_autostart = tk.IntVar(value=1 if s.get("autostart") else 0)
        C(da, T("Auto-start with Windows (opens in tray on boot)", "Windows ke saath software auto-start (boot par tray me khule)"),
          self.set_autostart).pack(anchor="w", padx=10, pady=4)
        ttk.Label(da, text=T("Note: Auto-upload works while the software is open. With auto-start on, "
                             "it opens on PC startup, then starts at the set time.",
                             "Note: Auto-upload tab chalega jab software khula ho. Auto-start on karne se "
                             "PC on hote hi khud khul jayega, phir time par kaam shuru."),
                  style="SetM.TLabel", wraplength=620, justify="left").pack(anchor="w", padx=10, pady=(2, 10))

        sv = tk.Button(colL, text=T("💾  Save settings", "💾  Settings save"), command=self._save_settings,
                       bg="#1f8a3a", fg="white", activebackground="#25a046", activeforeground="white",
                       relief="flat", font=("Segoe UI", 13, "bold"), padx=18, pady=6, cursor="hand2")
        sv.pack(anchor="w", padx=14, pady=14)

    def _backup_now(self, quiet=False):
        try:
            d = (getattr(self, "set_backup_dir", None).get().strip() if getattr(self, "set_backup_dir", None) else "")
            if d:
                save_settings({"backup_dir": d})
            d2 = (self.set_backup_dir2.get().strip() if getattr(self, "set_backup_dir2", None) else "")
            if d2:
                save_settings({"backup_dir2": d2})
        except Exception:
            pass

        def work():
            try:
                out = make_backup(lambda m: self.log_q.put(m))
                def ok():
                    try:
                        self._bk_lbl.config(text=T("Last backup: ", "Aakhri backup: ") + time.strftime("%Y-%m-%d %H:%M"))
                    except Exception:
                        pass
                    if not quiet:
                        messagebox.showinfo("Backup", T(f"Backup saved:\n{out}", f"Backup save ho gaya:\n{out}"))
                self.after(0, ok)
            except Exception as e:
                self.log_q.put(f"[Backup] {e}")
                if not quiet:
                    self.after(0, lambda m=str(e): messagebox.showerror("Backup", m))
        threading.Thread(target=work, daemon=True).start()

    def _restore_now(self):
        z = filedialog.askopenfilename(title=T("Choose backup .zip", "Backup .zip chunein"), initialdir=backup_dir() or backup_dir2(),
                                       filetypes=[("Backup", "FB_Uploader_backup_*.zip"), ("Zip", "*.zip")])
        if not z:
            return
        if not messagebox.askyesno("Restore", T("Restore this backup? Current IDs/settings on this PC will be replaced by the backup.",
                                                 "Yeh backup lagayein? Is PC ki IDs/settings backup wali se badal jayengi.")):
            return
        try:
            restore_backup(z, lambda m: self.log_q.put(m))
            messagebox.showinfo("Restore", T("Done. The app will close now — open it again.",
                                             "Ho gaya. App ab band hoga — dobara kholein."))
            self.after(300, lambda: os._exit(0))
        except Exception as e:
            messagebox.showerror("Restore", str(e))

    # ---------- Online account ----------
    def _cloud_set_btn(self):
        try:
            em = (load_settings().get("cloud") or {}).get("email")
            self._cloud_btn.config(text=("☁ " + em) if em else "☁ Account (Sign In)")
        except Exception:
            pass

    def _cloud_save(self, quiet=True, done=None):
        acc = load_settings().get("cloud")
        if not acc or getattr(self, "_cloud_busy", False):
            return
        self._cloud_busy = True
        def work():
            msg = ""
            try:
                cloud_upload(acc, lambda m: self.log_q.put(m))
                a2 = dict(acc, last_sync=time.strftime("%Y-%m-%d %H:%M")); save_settings({"cloud": a2})
                msg = T("Saved online.", "Online save ho gaya.")
            except Exception as e:
                msg = f"✗ {e}"
                self.log_q.put(f"[Account] {e}")
            finally:
                self._cloud_busy = False
            if done:
                self.after(0, lambda: done(msg))
            elif not quiet:
                self.after(0, lambda: messagebox.showinfo("Account", msg))
        threading.Thread(target=work, daemon=True).start()

    def _cloud_loop(self):
        """Sign in ho to har 15 minute online save (chupke se)."""
        try:
            if load_settings().get("cloud"):
                self._cloud_save(quiet=True)
        except Exception:
            pass
        self.after(15 * 60 * 1000, self._cloud_loop)

    def _cloud_dialog(self):
        win = tk.Toplevel(self); win.title("Account"); win.configure(bg="#1e2229")
        win.transient(self)
        try:                                   # screen ke hisaab se size (choti na khule)
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            ww, wh = max(620, int(sw * 0.32)), max(520, int(sh * 0.48))
            win.geometry(f"{ww}x{wh}+{(sw - ww) // 2}+{(sh - wh) // 3}"); win.minsize(560, 480)
        except Exception:
            pass
        body = tk.Frame(win, bg="#1e2229"); body.pack(fill="both", expand=True, padx=24, pady=18)
        F = ("Segoe UI", 12)

        def lab(t, size=12, bold=False, fg="#e6e9ef"):
            w = tk.Label(body, text=t, bg="#1e2229", fg=fg, font=("Segoe UI", size, "bold" if bold else "normal"),
                         wraplength=max(480, win.winfo_width() - 60), justify="left", anchor="w")
            w.pack(anchor="w", fill="x"); return w

        def bt(parent, t, cmd, bg):
            return tk.Button(parent, text=t, command=cmd, bg=bg, fg="white", relief="flat", font=("Segoe UI", 12, "bold"),
                             padx=12, pady=4, cursor="hand2")

        def build():
            for w in body.winfo_children():
                w.destroy()
            acc = load_settings().get("cloud")
            if acc:
                lab("☁  Signed in", 18, True)
                lab(acc.get("email", ""), 14, True, "#22c55e")
                lab(T(f"Last saved online: {acc.get('last_sync') or '—'}", f"Aakhri online save: {acc.get('last_sync') or '—'}"), 11, fg="#9aa4b5")
                lab(T("IDs, passwords, 2FA, logins (cookies), pages, tunnels, history and settings are saved online "
                      "every 15 minutes. On a new PC: install the app, Sign In with this email — everything comes back. "
                      "Videos and browser folders are not uploaded.",
                      "IDs, password, 2FA, login (cookies), pages, tunnels, history aur settings har 15 minute online save "
                      "hote hain. Naye PC par: app install karo, isi email se Sign In — sab wapas. Videos aur browser "
                      "folders upload nahi hote."), 11).pack_configure(pady=12)
                msg = lab("", 11, fg="#22c55e")
                bar = tk.Frame(body, bg="#1e2229"); bar.pack(fill="x", side="bottom")
                def save_now():
                    msg.config(text=T("Saving…", "Save ho raha hai…"))
                    self._cloud_save(done=lambda m: (msg.winfo_exists() and msg.config(text=m), build() if "✗" not in m and msg.winfo_exists() else None))
                def restore():
                    if not messagebox.askyesno("Account", T("Bring the ONLINE data to this PC? This PC's IDs/settings will be replaced.",
                                                            "ONLINE wala data is PC par lagayein? Is PC ki IDs/settings badal jayengi."), parent=win):
                        return
                    self._cloud_restore_now(acc, win)
                def logout():
                    if not messagebox.askyesno("Account", T("Sign out on this PC? (Online data stays safe.)",
                                                            "Is PC se Sign out? (Online data mehfooz rahega.)"), parent=win):
                        return
                    save_settings({"cloud": None}); self._cloud_set_btn(); build()
                bt(bar, T("☁ Save now", "☁ Abhi save"), save_now, "#16a34a").pack(side="left")
                bt(bar, T("⬇ Restore online data", "⬇ Online data wapas"), restore, "#8a5a12").pack(side="left", padx=8)
                bt(bar, "Logout", logout, "#b91c1c").pack(side="left")
                return
            lab("☁  Sign Up / Sign In", 18, True)
            lab(T("Make an account once with your email. Your IDs, logins, pages and settings are saved online — "
                  "on any new PC just Sign In and everything comes back.",
                  "Ek dafa email se account banao. IDs, login, pages aur settings online save hongi — naye PC par "
                  "bas Sign In, sab wapas."), 11, fg="#9aa4b5").pack_configure(pady=(4, 12))
            lab("Email", 12, True)
            em = tk.Entry(body, font=F, bg="#2a2f38", fg="white", insertbackground="white", relief="flat"); em.pack(fill="x", ipady=5, pady=(2, 10))
            lab(T("Password (6+ characters)", "Password (kam az kam 6)"), 12, True)
            pw = tk.Entry(body, font=F, bg="#2a2f38", fg="white", insertbackground="white", relief="flat", show="•"); pw.pack(fill="x", ipady=5, pady=(2, 6))
            sv = tk.IntVar(value=0)
            tk.Checkbutton(body, text="Show", variable=sv, command=lambda: pw.config(show="" if sv.get() else "•"),
                           bg="#1e2229", fg="#e6e9ef", selectcolor="#2a2f38", activebackground="#1e2229").pack(anchor="w")
            msg = lab("", 11, fg="#f87171")
            bar = tk.Frame(body, bg="#1e2229"); bar.pack(fill="x", side="bottom")

            def go(action):
                e, p = em.get().strip(), pw.get()
                if "@" not in e or len(p) < 6:
                    msg.config(text=T("Enter email and a 6+ character password.", "Email aur 6+ password likhein.")); return
                msg.config(text=T("Please wait…", "Ruko…"), fg="#9aa4b5")
                def work():
                    try:
                        acc = cloud_auth(action, e, p)
                        save_settings({"cloud": acc})
                        info = None
                        try:
                            info = cloud_info(acc)
                        except Exception:
                            pass
                        def after_ok():
                            self._cloud_set_btn()
                            if info and info.get("parts"):
                                if messagebox.askyesno("Account", T(
                                        f"Online data found (saved {info.get('updated')} from {info.get('machine')}).\n\n"
                                        "Bring it to this PC? This PC's IDs/settings will be replaced.\n"
                                        "Choose No to keep this PC's data (it will be saved online instead).",
                                        f"Online data mila ({info.get('updated')}, {info.get('machine')} se).\n\n"
                                        "Is PC par lagayein? Is PC ki IDs/settings badal jayengi.\n"
                                        "No dabayein to is PC ka data rahega (aur online save hoga)."), parent=win):
                                    self._cloud_restore_now(acc, win); return
                            self._cloud_save(quiet=True)
                            if win.winfo_exists():
                                build()
                        self.after(0, after_ok)
                    except Exception as ex:
                        self.after(0, lambda m=str(ex): msg.winfo_exists() and msg.config(text="✗ " + m, fg="#f87171"))
                threading.Thread(target=work, daemon=True).start()

            def forgot():
                e = em.get().strip()
                if "@" not in e:
                    msg.config(text=T("Write your email first.", "Pehle email likhein.")); return
                def work():
                    try:
                        cloud_reset_password(e)
                        self.after(0, lambda: msg.config(text=T("Reset link sent to your email.", "Email par reset link bhej diya."), fg="#22c55e"))
                    except Exception as ex:
                        self.after(0, lambda m=str(ex): msg.config(text="✗ " + m, fg="#f87171"))
                threading.Thread(target=work, daemon=True).start()
            bt(bar, "Sign In", lambda: go("signInWithPassword"), "#1667d9").pack(side="left")
            bt(bar, "Sign Up", lambda: go("signUp"), "#16a34a").pack(side="left", padx=8)
            tk.Button(bar, text=T("Forgot password?", "Password bhool gaye?"), command=forgot, bg="#1e2229", fg="#9aa4b5",
                      relief="flat", font=("Segoe UI", 10, "underline"), cursor="hand2").pack(side="right")
        build()

    def _cloud_restore_now(self, acc, win=None):
        def work():
            try:
                ok = cloud_restore(acc, lambda m: self.log_q.put(m))
                def fin():
                    if ok:
                        messagebox.showinfo("Account", T("Online data restored. The app will close now — open it again.",
                                                         "Online data lag gaya. App ab band hoga — dobara kholein."))
                        self.after(300, lambda: os._exit(0))
                    else:
                        messagebox.showinfo("Account", T("No online data yet.", "Abhi online koi data nahi."))
                self.after(0, fin)
            except Exception as e:
                self.after(0, lambda m=str(e): messagebox.showerror("Account", m))
        threading.Thread(target=work, daemon=True).start()

    def _backup_auto_loop(self):
        """Har 6 ghante dekho: 24 ghante se backup nahi hua aur auto on -> chupke se backup."""
        try:
            st = load_settings()
            if st.get("backup_auto", True) and time.time() - float(st.get("backup_last") or 0) > 24 * 3600:
                self._backup_now(quiet=True)
        except Exception:
            pass
        self.after(6 * 3600 * 1000, self._backup_auto_loop)

    def _ai_apply_preset(self):
        name = self.set_ai_provider.get()
        if name in self._ai_presets:
            base, model = self._ai_presets[name]
            self.set_ai_base.set(base)
            self.set_ai_model.set(model)

    def _refresh_api_keys(self):
        try:
            self.api_keys_list.delete(0, tk.END)
            for k in get_api_keys():
                self.api_keys_list.insert(tk.END, k)
        except Exception:
            pass

    def _gen_api_key(self):
        k = add_api_key()
        self._refresh_api_keys()
        try:
            self.clipboard_clear(); self.clipboard_append(k)
        except Exception:
            pass
        messagebox.showinfo(T("API key", "API key"),
                            T(f"New key (copied):\n{k}\n\nRestart the app once so the local API server starts.",
                              f"Nayi key (copy ho gayi):\n{k}\n\nAik dafa app restart karein taake API server chalu ho."))

    def _copy_api_key(self):
        sel = self.api_keys_list.curselection()
        if not sel:
            return
        k = self.api_keys_list.get(sel[0])
        try:
            self.clipboard_clear(); self.clipboard_append(k)
            messagebox.showinfo(T("Copied", "Copy"), T("Key copied to clipboard.", "Key clipboard me copy ho gayi."))
        except Exception:
            pass

    def _del_api_key(self):
        sel = self.api_keys_list.curselection()
        if not sel:
            return
        remove_api_key(self.api_keys_list.get(sel[0]))
        self._refresh_api_keys()

    def _pick_browser_path(self):
        p = filedialog.askopenfilename(title=T("Browser exe", "Browser exe"), filetypes=[("Programs", "*.exe"), ("All", "*.*")])
        if p:
            self.set_path.set(p)

    def _pick_ld_path(self):
        p = filedialog.askopenfilename(title="ldconsole.exe", filetypes=[("ldconsole", "ldconsole.exe"), ("Programs", "*.exe"), ("All", "*.*")])
        if p:
            self.set_ld_path.set(p)

    def _check_update_click(self):
        self.update_lbl.config(text=T("Checking...", "Check ho raha..."))
        threading.Thread(target=self._run_update_check, daemon=True).start()

    def _run_update_check(self):
        has, latest, err = check_update()
        if err:
            self.after(0, lambda: self.update_lbl.config(
                text=T(f"Check failed: {err[:40]}", f"Check fail: {err[:40]}")))
            return
        if not has:
            self.after(0, lambda: self.update_lbl.config(
                text=T("You have the latest version.", "Aap ke paas latest version hai.")))
            return
        def ask():
            if messagebox.askyesno(T("Update", "Update"),
                                   T(f"New version {latest} available. Update now?",
                                     f"Nayi version {latest} mojood hai. Abhi update karein?")):
                self.update_lbl.config(text=T("Updating...", "Update ho raha..."))
                threading.Thread(target=self._do_update_thread, daemon=True).start()
        self.after(0, ask)

    def _do_update_thread(self):
        res = do_update(log=lambda m: self.log_q.put(m))
        def done():
            if res == "restart_exe":
                messagebox.showinfo(T("Update", "Update"),
                                    T("Updated! The app will restart.", "Update ho gaya! App dobara khulega."))
                try:
                    wg_stop_all(); self.destroy()
                except Exception:
                    pass
                os._exit(0)   # tray/server threads samet poori tarah band (taake exe swap ho sake)
            elif res == "restart_py":
                messagebox.showinfo(T("Update", "Update"),
                                    T("Updated! Please close and reopen the app.",
                                      "Update ho gaya! App band kar ke dobara kholein."))
            else:
                self.update_lbl.config(text=T("Update failed (see log).", "Update fail (log dekhein)."))
        self.after(0, done)

    def _save_settings(self):
        try:
            ix_max = int(self.set_ix_max.get().strip() or "10")
        except ValueError:
            ix_max = 10
        br = self.set_browser.get()
        autostart = bool(self.set_autostart.get())
        def _int(v, d):
            try:
                return int(str(v).strip())
            except Exception:
                return d
        save_settings({"fbb_engine": self.set_fbb_engine.get(), "fbb_per_row": _int(self.set_fbb_row.get(), 4),
                       "fbb_w": _int(self.set_fbb_w.get(), 900), "fbb_h": _int(self.set_fbb_h.get(), 800),
                       "fbb_mute": bool(self.set_fbb_mute.get()), "fbb_auto_tile": bool(self.set_fbb_tile.get()), "fbb_lang": self.set_fbb_lang.get().strip()})
        save_settings({"browser": br, "browser_path": self.set_path.get().strip(),
                       "use_ixbrowser": br == "ixbrowser", "ix_max_per_day": ix_max,
                       "ix_limit_on": bool(self.set_ix_limit_on.get()),
                       "daily_auto": bool(self.set_daily_auto.get()),
                       "backup_auto": bool(self.set_backup_auto.get()),
                       "backup_dir": self.set_backup_dir.get().strip(),
                       "backup_dir2": self.set_backup_dir2.get().strip(),
                       "daily_time": self.set_daily_time.hhmm24(),
                       "daily_kind": self.set_daily_kind.get(),
                       "daily_threads": 5,
                       "daily_active": bool(self.set_daily_active.get()),
                       "daily_active_time": self.set_daily_active_time.hhmm24(),
                       "language": ("en" if self.set_lang_disp.get() == "English" else "ur"),
                       "captcha_key": self.set_captcha_key.get().strip(),
                       "local_ocr": bool(self.set_local_ocr.get()),
                       "api_keys": get_api_keys(),
                       "api_port": load_settings().get("api_port", 8700),
                       "tg_token": self.set_tg_token.get().strip(),
                       "tg_chat": self.set_tg_chat.get().strip(),
                       "tunnel_on": bool(self.set_tunnel_on.get()),
                       "captcha_compat80": bool(self.set_compat80.get()),
                       "ld_console_path": self.set_ld_path.get().strip(),
                       "ai_key": self.set_ai_key.get().strip(),
                       "ai_model": self.set_ai_model.get().strip() or "llama-3.1-8b-instant",
                       "ai_base": self.set_ai_base.get().strip() or "https://api.groq.com/openai/v1",
                       "ldw_folder": load_settings().get("ldw_folder", ""),
                       "ldw_page": load_settings().get("ldw_page", ""),
                       "ldw_action": load_settings().get("ldw_action", "reel"),
                       "autostart": autostart})
        apply_language()
        self._apply_autostart(autostart)
        messagebox.showinfo(T("Done", "Done"), T(f"Settings saved (browser: {br}).", f"Settings save (browser: {br})."))

    # ---------- helpers ----------
    def _spin_row(self, parent, label, default, lo, hi):
        row = ttk.Frame(parent); row.pack(fill="x", padx=8, pady=3)
        ttk.Label(row, text=label, width=30).pack(side="left")
        var = tk.StringVar(value=str(default))
        tk.Spinbox(row, from_=lo, to=hi, textvariable=var, width=6).pack(side="left")
        return var

    @staticmethod
    def _iv(x):
        try:
            return int(float(str(x)))
        except Exception:
            return 0

    def _stop_all(self):
        """STOP = FORAN: kaam ruk jaye aur bot ke saare browser band (intezaar nahi)."""
        self.stop_flag.set()
        self.log_q.put(T("STOP pressed — stopping now and closing all bot browsers...",
                         "STOP dabaya — sab foran ruk raha hai, bot ke saare browser band ho rahe hain..."))

        def kill():
            time.sleep(1.0)
            n = kill_my_browsers()
            self.log_q.put(T(f"STOPPED — {n} browser process(es) closed.", f"RUK GAYA — {n} browser band kiye."))
        threading.Thread(target=kill, daemon=True).start()

    # ---------- System tray (wifi/clock ke paas) ----------
    def _setup_tray(self):
        self._tray = None
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception:
            # pystray/Pillow nahi — window close par bas chhupa dein
            try:
                self.protocol("WM_DELETE_WINDOW", self.withdraw)
            except Exception:
                pass
            return
        try:
            img = Image.new("RGBA", (64, 64), (24, 119, 242, 255))
            d = ImageDraw.Draw(img)
            d.rectangle([28, 16, 34, 50], fill="white")
            d.rectangle([22, 28, 42, 34], fill="white")
            menu = pystray.Menu(
                pystray.MenuItem("Open", self._tray_show),
                pystray.MenuItem("Quit", self._tray_quit),
            )
            self._tray = pystray.Icon("fbuploader", img, "DK Facebook Uploader", menu)
            threading.Thread(target=self._tray.run, daemon=True).start()
            self.protocol("WM_DELETE_WINDOW", self._tray_hide)
            if load_settings().get("autostart"):
                self.after(300, self.withdraw)  # boot par tray me chhupa shuru
        except Exception:
            pass

    def _tray_hide(self):
        try:
            self.withdraw()
            self.log_q.put(T("Minimized to tray (icon near wifi/clock). Click the icon to open.", "Tray me chhupa diya (wifi/clock ke paas icon). Open karne ke liye icon par click."))
        except Exception:
            pass

    def _tray_show(self, *a):
        try:
            self.after(0, self.deiconify)
        except Exception:
            pass

    def _tray_quit(self, *a):
        try:
            if self._tray:
                self._tray.stop()
        except Exception:
            pass
        try:
            self.after(0, self.destroy)
        except Exception:
            pass

    # ---------- Autostart (Windows startup) ----------
    def _apply_autostart(self, enable):
        try:
            if not sys.platform.startswith("win"):
                return
            startup = os.path.join(os.environ.get("APPDATA", ""),
                                   "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
            if not os.path.isdir(startup):
                return
            launcher = os.path.join(startup, "FBUploader.bat")
            if enable:
                if getattr(sys, "frozen", False):
                    cmd = f'start "" "{sys.executable}"'
                else:
                    cmd = f'start "" pythonw "{os.path.abspath(__file__)}"'
                with open(launcher, "w", encoding="utf-8") as fh:
                    fh.write("@echo off\r\n" + cmd + "\r\n")
                self.log_q.put(T("Auto-start on: software will open on PC boot.", "Auto-start on: PC boot par software khud khulega."))
            else:
                if os.path.exists(launcher):
                    os.remove(launcher)
                self.log_q.put(T("Auto-start off.", "Auto-start off."))
        except Exception as e:
            self.log_q.put(T(f"Could not set auto-start: {e}", f"Auto-start set nahi hua: {e}"))

    # ---------- Daily auto-upload watcher ----------
    def _start_daily_watcher(self):
        self._last_daily_run = ""
        self._last_active_run = ""
        threading.Thread(target=self._daily_loop, daemon=True).start()

    def _daily_loop(self):
        import datetime
        while True:
            try:
                s = load_settings()
                now = datetime.datetime.now().strftime("%H:%M")
                today = datetime.date.today().isoformat()
                if s.get("daily_auto") and now == s.get("daily_time", "20:00") and self._last_daily_run != today:
                    self._last_daily_run = today
                    self._run_daily_now(s.get("daily_kind", "reel"), int(s.get("daily_threads", 5) or 5))
                if s.get("daily_active") and now == s.get("daily_active_time", "10:00") and self._last_active_run != today:
                    self._last_active_run = today
                    self._run_daily_active(int(s.get("daily_threads", 5) or 5))
            except Exception:
                pass
            time.sleep(20)

    def _run_daily_active(self, threads):
        log = lambda m: self.log_q.put(m)
        accounts = load_accounts()
        ready = self._apply_ix_daily_limit(accounts)
        if not ready:
            return
        s = load_active_settings() or self._collect_active_settings()
        self.stop_flag.clear()
        log(T(f"=== DAILY ACTIVE START: {len(ready)} IDs ===", f"=== DAILY ACTIVE START: {len(ready)} IDs ==="))
        id_hist_new_run("Active")
        mgr = threading.Thread(target=self._run_active_pool, args=(ready, s, threads), daemon=True)
        mgr.start(); self.workers.append(mgr)

    def _run_daily_now(self, kind, threads):
        log = lambda m: self.log_q.put(m)
        accounts = load_accounts()
        jobs = []
        for a in accounts:
            files = list_media_in_folder(a.get("folder", ""), kind)
            if files:
                jobs.append((a, files))
        if not jobs:
            log(T("Daily auto: no ID has a folder set / all empty.", "Daily auto: kisi ID ka folder set/khali nahi."))
            return
        ready = self._apply_ix_daily_limit([a for a, _ in jobs])
        rid = {a["id"] for a in ready}
        jobs = [(a, fl) for a, fl in jobs if a["id"] in rid]
        if not jobs:
            return
        cfg = {"interval": (40, 90), "upload_wait": None, "rotation": 1, "rot_gap": 0,
               "allow_dup": False, "scroll_between": False, "delete_after": False}
        self.stop_flag.clear()
        log(T(f"=== DAILY AUTO START: {len(jobs)} IDs, {kind} ===", f"=== DAILY AUTO START: {len(jobs)} IDs, {kind} ==="))
        mgr = threading.Thread(target=self._run_pool, args=(jobs, kind, None, threads, cfg), daemon=True)
        mgr.start(); self.workers.append(mgr)

    # ---------- 2FA ----------
    def _resume_event_for(self, acc_id):
        ev = self.resume_events.get(acc_id)
        if ev is None:
            ev = threading.Event(); self.resume_events[acc_id] = ev
        return ev

    def _wait_2fa(self, account):
        ev = self._resume_event_for(account["id"]); ev.clear()
        self.log_q.put(T(f"[{account['name']}] Enter 2FA code in the browser (60s auto-resume)...", f"[{account['name']}] 2FA code browser mein daalein (60s auto-resume)..."))
        ev.wait(timeout=60); ev.clear()

    # ---------- daily limit ----------
    def _apply_ix_daily_limit(self, accounts):
        s = load_settings()
        if not (s.get("use_ixbrowser") or s.get("browser") == "ixbrowser") or not s.get("ix_limit_on"):
            return accounts
        maxpd = int(s.get("ix_max_per_day", 10))
        remaining = ix_remaining_today(maxpd)
        ordered = ix_order_accounts(accounts)
        if remaining <= 0:
            self.log_q.put(T(f"ixBrowser: today's limit ({maxpd}) reached.", f"ixBrowser: aaj ki limit ({maxpd}) poori."))
            return []
        if len(ordered) > remaining:
            self.log_q.put(T(f"ixBrowser: {remaining} IDs will run today.", f"ixBrowser: aaj {remaining} IDs chalengi."))
        return ordered[:remaining]

    def _wait_until(self, hhmm, account, log):
        import datetime
        try:
            hh, mm = [int(x) for x in str(hhmm).split(":")]
        except Exception:
            return
        now = datetime.datetime.now()
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= now:
            target += datetime.timedelta(days=1)
        log(T(f"[{account['name']}] Waiting for {hhmm}...", f"[{account['name']}] {hhmm} ka intezaar..."))
        while datetime.datetime.now() < target:
            if self.stop_flag.is_set():
                return
            time.sleep(min(20, (target - datetime.datetime.now()).total_seconds()))

    # ---------- posting ----------
    def _run_pool(self, jobs, kind, start_at, limit, cfg):
        log = lambda m: self.log_q.put(m)
        set_tile_count(min(limit, len(jobs)))
        active, pending = [], list(jobs)
        while (pending or active) and not self.stop_flag.is_set():
            active = [t for t in active if t.is_alive()]
            while pending and len(active) < limit and not self.stop_flag.is_set():
                acc, files = pending.pop(0)
                t = threading.Thread(target=self._run_post, args=(acc, files, kind, start_at, cfg), daemon=True)
                t.start(); active.append(t); self.workers.append(t)
                log(T(f"Opened: {acc['name']} (running {len(active)}, queued {len(pending)})", f"Khuli: {acc['name']} (chal rahi {len(active)}, qatar {len(pending)})"))
            time.sleep(2)
        log(T("=== POST pool finished ===", "=== POST pool khatam ==="))

    def _run_post(self, account, files, kind, start_at, cfg):
        log = lambda m: self.log_q.put(m)
        if self.stop_flag.is_set():
            return
        if start_at:
            self._wait_until(start_at, account, log)
        # LDPlayer engine (agar is account ka ld_index set hai)
        ld = (account.get("ld_index") or "").strip()
        if ld.isdigit():
            self._run_post_ld(account, files, kind, cfg, int(ld), log)
            return
        if not ensure_runtime(log=log):
            return
        bot = Automation(log=log, headless=False, browser_cfg=load_settings())
        if cfg.get("upload_wait"):
            bot.upload_wait = cfg["upload_wait"]
        panel = getattr(self, "post_panel", None)
        page = account.get("page_name", "")
        BUSY_ACCS.add(account["id"])
        try:
            bot.start(account)
            if not bot.login(wait_for_2fa_callback=self._wait_2fa):
                if panel: panel.set_status(account["id"], bot.account_state())
                add_id_history(account["id"], "Login failed", login_issue(bot)[1])
                return
            if panel: panel.set_status(account["id"], "Live")
            add_id_history(account["id"], _login_hist(bot), ""); _safe_call(save_login_cookies, bot.context, account)
            targets = posting_targets(account)
            if cfg.get("only_pages") is not None:
                want = cfg["only_pages"].get(account["id"], set())
                allp = (get_account(account["id"]) or {}).get("pages") or []
                targets = [p for p in allp if p.get("name") in want] or [t for t in targets if t.get("name") in want]
                if not targets:
                    log(f"[{account['name']}] Run again: page not found — skipped")
                    return
            if len(targets) > 1 or targets[0].get("url"):
                log(T(f"[{account['name']}] Posting to {len(targets)} ticked page(s).",
                      f"[{account['name']}] {len(targets)} tick kiye pages par post hogi."))
            for tgt in targets:
                if self.stop_flag.is_set():
                    break
                bot.target_page = tgt if (tgt.get("url") or tgt.get("name")) else None
                page = tgt.get("name") or tgt.get("url") or account.get("page_name", "")
                tags = get_hashtags_for_page(page) or get_hashtags_for_page(account.get("page_name", ""))
                if tgt.get("name"):
                    log(T(f"[{account['name']}] >>> Page: {tgt['name']}", f"[{account['name']}] >>> Page: {tgt['name']}"))
                allow_dup = cfg.get("allow_dup")
                remaining_daily = page_daily_remaining(page)
                seen, todo = set(), []
                pf = page_files(page, kind)
                if pf:
                    log(T(f"[{account['name']}] Using page folder: {page_media_folder(page)}",
                          f"[{account['name']}] Page ka folder: {page_media_folder(page)}"))
                elif tgt.get("name"):
                    # page ka apna folder nahi / khaali -> kisi aur ki video NAHI lagani
                    log(T(f"[{account['name']}] {page}: page folder missing or empty — skipped (no other videos used).",
                          f"[{account['name']}] {page}: page ka folder nahi / khaali — skip (doosri videos NAHI lagayi)."))
                    continue
                if remaining_daily <= 0:
                    lim = get_page_daily_limit(page)
                    msg = T(f"Daily limit reached ({lim}/day already posted today) — skipped",
                            f"Daily limit poori ({lim}/din aaj post ho chuki) — skip")
                    log(f"[{account['name']}] {page}: {msg}")
                    post_log_add(page, False, "0|0", count_unposted(page, pf), msg, account["id"], "Browser", activity=cfg.get("activity", ""))
                    self._page_check_after(bot, tgt, page, account, log)
                    continue
                n_total, n_done = 0, 0
                for path in (pf if tgt.get("name") else (pf or files)):
                    if not os.path.exists(path):
                        continue
                    n_total += 1
                    h = file_hash(path)
                    if not allow_dup and (is_uploaded(page, h) or h in seen):
                        n_done += 1
                        continue
                    seen.add(h); todo.append((path, h))
                    _pp = cfg.get("per_page")
                    if not cfg.get("force_per_page"):
                        _ov = (load_settings().get("page_videos", {}) or {}).get(page)
                        if _ov is not None:
                            _pp = _ov                          # is page ki apni ginti (Page List se)
                    if _pp and len(todo) >= _pp:
                        break                                  # har page par sirf itni videos
                    if len(todo) >= remaining_daily:
                        log(T(f"[{account['name']}] page daily limit reached.", f"[{account['name']}] page daily limit poori."))
                        break
                if not todo:
                    msg = T(f"No new video — all {n_total} video(s) in the folder are already posted. Fetch new videos (Content Sources).",
                            f"Koi nayi video nahi — folder ki saari {n_total} video(s) pehle post ho chuki. Content Sources se nayi videos Fetch karein.")
                    log(f"[{account['name']}] {page}: {msg}")
                    post_log_add(page, False, "0|0", 0, msg, account["id"], "Browser", activity=cfg.get("activity", ""))
                    self._page_check_after(bot, tgt, page, account, log)
                    continue

                rotation = max(1, cfg.get("rotation", 1))
                imn, imx = cfg.get("interval", (40, 90))
                for lp in range(1, rotation + 1):
                    if self.stop_flag.is_set():
                        break
                    n_ok_pg = 0
                    for i, (path, h) in enumerate(todo, 1):
                        if self.stop_flag.is_set():
                            break
                        t_post = time.time()
                        log(T(f"[{account['name']}] {i}/{len(todo)}: {os.path.basename(path)}", f"[{account['name']}] {i}/{len(todo)}: {os.path.basename(path)}"))
                        try:
                            sc = sidecar_caption(path)
                            # video ka apna caption (TikTok) — jaisa hai waisa (hashtags na hon to nahi); warna page hashtags
                            cap = clean_caption(sc if sc is not None else tags, 4)
                            if kind == "reel":
                                ok = bot.upload_reel(path, cap)
                            elif kind == "photo":
                                ok = bot.upload_photo(path, cap)
                            else:
                                ok = bot.upload_video(path, cap)
                        except Exception as e:
                            ok = False; bot.last_error = str(e)
                        if self.stop_flag.is_set() and not ok:
                            break                                   # STOP — file ko Failed mein mat daalo
                        if not ok and getattr(bot, "last_post_state", "") == "noswitch":
                            # video bilkul theek hai — sirf page switch nahi hua: file wahin rahe, is page ko chhoro
                            add_page_history(page, path, "fail", bot.last_error or "")
                            post_log_add(page, False, f"{n_ok_pg}|{len(todo)}", count_unposted(page, pf), bot.last_error or "", account["id"], "Browser", activity=cfg.get("activity", ""))
                            break
                        if ok:
                            if not allow_dup:
                                mark_uploaded(page, h)
                            inc_page_posted(page)
                            add_page_history(page, path, "success", "")
                            n_ok_pg += 1
                            post_log_add(page, True, f"{n_ok_pg}|{len(todo)}", count_unposted(page, pf), "", account["id"], "Browser", activity=cfg.get("activity", ""))
                            if kind == "reel" and cfg.get("story_after") and not self.stop_flag.is_set():
                                try:
                                    bot.post_story_file(path)
                                except Exception:
                                    pass
                            if cfg.get("delete_after") and tgt is targets[-1]:
                                try:
                                    os.remove(path); log(T(f"[{account['name']}] deleted from device: {os.path.basename(path)}", f"[{account['name']}] device se delete: {os.path.basename(path)}"))
                                    side = os.path.splitext(path)[0] + ".txt"
                                    if os.path.exists(side):
                                        os.remove(side)
                                    captions_remove(os.path.dirname(path), os.path.basename(path))
                                except Exception as e:
                                    log(T(f"delete failed: {e}", f"delete fail: {e}"))
                        else:
                            add_page_history(page, path, "fail", bot.last_error or T("post did not happen", "post nahi hui"))
                            post_log_add(page, False, f"{n_ok_pg}|{len(todo)}",
                                         count_unposted(page, pf), bot.last_error or "", account["id"], "Browser",
                                         activity=cfg.get("activity", ""))
                            # fail -> delete NAHI, page folder ke andar 'Failed' folder mein
                            # ('confirm nahi hui' wali shayad lag chuki ho — usay 'Unconfirmed' folder mein, dobara na lage)
                            if getattr(bot, "last_post_state", "") == "unconfirmed" and not allow_dup:
                                mark_uploaded(page, h)
                            if tgt is targets[-1] and os.path.exists(path):
                                try:
                                    fdir = os.path.join(os.path.dirname(path),
                                                        "Unconfirmed" if getattr(bot, "last_post_state", "") == "unconfirmed" else "Failed")
                                    os.makedirs(fdir, exist_ok=True)
                                    shutil.move(path, os.path.join(fdir, os.path.basename(path)))
                                    side = os.path.splitext(path)[0] + ".txt"
                                    if os.path.exists(side):
                                        shutil.move(side, os.path.join(fdir, os.path.basename(side)))
                                    c_ = captions_remove(os.path.dirname(path), os.path.basename(path))
                                    if c_ is not None:
                                        captions_add(fdir, os.path.basename(path), c_)
                                    log(T(f"[{account['name']}] moved to 'Failed' folder (kept, not deleted): {os.path.basename(path)}",
                                          f"[{account['name']}] 'Failed' folder mein rakh di (delete nahi): {os.path.basename(path)}"))
                                except Exception as e:
                                    log(f"move to Failed: {e}")
                        if i < len(todo) and not self.stop_flag.is_set():
                            # waqfa = ek post SHURU hone se agli post shuru hone tak (jo likha hai wahi).
                            # upload mein jitna waqt laga woh isi mein se katega.
                            gap = random.randint(min(imn, imx), max(imn, imx)) if (imn or imx) else random.randint(40, 90)
                            left = max(3, int(gap - (time.time() - t_post)))
                            log(T(f"[{account['name']}] next video in {left}s (interval {gap}s, upload took {int(time.time() - t_post)}s)",
                                  f"[{account['name']}] agli video {left}s mein (waqfa {gap}s, upload mein {int(time.time() - t_post)}s lage)"))
                            if cfg.get("scroll_between") and left > 20:
                                bot.warm_scroll(left)
                            else:
                                self.stop_flag.wait(left)
                    if lp < rotation and not self.stop_flag.is_set():
                        self.stop_flag.wait(max(0, cfg.get("rot_gap", 0)))
                self._page_check_after(bot, tgt, page, account, log)
            log(T(f"[{account['name']}] Done.", f"[{account['name']}] Ho gaya."))
        except Exception as e:
            log(T(f"[{account['name']}] Error: {e}", f"[{account['name']}] Error: {e}"))
            add_id_history(account["id"], "error", str(e))
            if panel: panel.set_status(account["id"], "Error")
        finally:
            time.sleep(3); bot.stop()
            BUSY_ACCS.discard(account["id"])

    def _page_check_after(self, bot, tgt, page, account, log):
        """Har page ke baad uski haalat check (status / monetize / reach / followers / engage) — Logs Viewer bharta hai."""
        try:
            # schedule wale page ka 'Last result' + low content (videos kam hon to khud Fetch)
            d = load_settings().get("page_sched", {}) or {}
            if page in d:
                e = next((x for x in post_log_load() if x.get("page") == page), None)
                if e:
                    d[page]["last"] = (f"Posted ✔ {e.get('t', '')[11:16]}" if e.get("ok")
                                       else f"Failed: {str(e.get('err', ''))[:50]}")
                    save_settings({"page_sched": d})
            if tgt.get("name") and not tgt.get("_deactivated"):
                self._low_content(page, kind=d.get(page, {}).get("kind", "reel"))
        except Exception:
            pass
        if self.stop_flag.is_set() or not tgt.get("name") or tgt.get("_deactivated"):
            return
        try:
            bot.target_page = tgt
            bot.check_page_health(page)
            try:
                self._lv_mtime = 0          # Logs Viewer foran taaza
            except Exception:
                pass
        except Exception as e:
            log(f"[{account['name']}] page check error: {e}")

    # ---------- active ----------
    def _run_active_pool(self, accounts, settings, limit, start_at=None):
        log = lambda m: self.log_q.put(m)
        set_tile_count(min(limit, len(accounts)))
        active, pending = [], list(accounts)
        while (pending or active) and not self.stop_flag.is_set():
            active = [t for t in active if t.is_alive()]
            while pending and len(active) < limit and not self.stop_flag.is_set():
                acc = pending.pop(0)
                t = threading.Thread(target=self._run_active, args=(acc, settings, start_at), daemon=True)
                t.start(); active.append(t); self.workers.append(t)
                log(T(f"Active: {acc['name']} (running {len(active)}, queued {len(pending)})", f"Active: {acc['name']} (chal rahi {len(active)}, qatar {len(pending)})"))
                # har browser alag waqt par khule (sab ek sath nahi)
                self.stop_flag.wait(random.uniform(6, 20))
            time.sleep(2)
        log(T("=== ACTIVE pool finished ===", "=== ACTIVE pool khatam ==="))

    def _run_post_ld(self, account, files, kind, cfg, index, log):
        panel = getattr(self, "post_panel", None)
        page = account.get("page_name", "")
        try:
            if panel: panel.set_status(account["id"], "LD")
            LD.launch(index)
            time.sleep(3)
            tags = get_hashtags_for_page(page)
            allow_dup = cfg.get("allow_dup")
            seen, todo = set(), []
            rem = page_daily_remaining(page)
            for path in files:
                if not os.path.exists(path):
                    continue
                h = file_hash(path)
                if not allow_dup and (is_uploaded(page, h) or h in seen):
                    continue
                seen.add(h); todo.append((path, h))
                if len(todo) >= rem:
                    break
            if not todo:
                log(T(f"[{account['name']}] no new file / daily limit.", f"[{account['name']}] koi nayi file nahi / daily limit."))
                return
            imn, imx = cfg.get("interval", (40, 90))
            for i, (path, h) in enumerate(todo, 1):
                if self.stop_flag.is_set():
                    break
                log(f"[{account['name']}] LD {i}/{len(todo)}: {os.path.basename(path)}")
                ok = LD.fb_post(index, path, kind, tags, log=log, page=account.get("page_name",""))
                if ok:
                    if not allow_dup:
                        mark_uploaded(page, h)
                    inc_page_posted(page)
                    add_page_history(page, path, "success", "")
                    if cfg.get("delete_after"):
                        try: os.remove(path)
                        except Exception: pass
                else:
                    add_page_history(page, path, "fail", "LD post not confirmed")
                if i < len(todo):
                    time.sleep(random.randint(min(imn, imx), max(imn, imx)))
            log(f"[{account['name']}] LD done.")
        except Exception as e:
            log(f"[{account['name']}] LD error: {e}")
            if panel: panel.set_status(account["id"], "Error")

    def _run_active(self, account, settings, start_at=None):
        log = lambda m: self.log_q.put(m)
        if self.stop_flag.is_set():
            return
        if start_at:
            self._wait_until(start_at, account, log)
        ld = (account.get("ld_index") or "").strip()
        if ld.isdigit():
            panel = getattr(self, "interact_panel", None)
            try:
                if panel: panel.set_status(account["id"], "LD")
                LD.launch(int(ld)); time.sleep(3)
                LD.fb_active(int(ld), settings, log=log)
            except Exception as e:
                log(f"[{account['name']}] LD active error: {e}")
            return
        if not ensure_runtime(log=log):
            return
        bot = Automation(log=log, headless=False, browser_cfg=load_settings())
        panel = getattr(self, "interact_panel", None)
        def set_st(st):
            # Danish: Active mein jo pata chale woh Accounts table mein bhi foran
            _safe_call(lambda: update_account(account["id"], status=st, last_update=_now_str()[:16]))
            if panel:
                panel.set_status(account["id"], st)
            self.after(0, lambda: self._set_status_all(account["id"], st))
        try:
            bot.start(account)
            if not bot.login(wait_for_2fa_callback=self._wait_2fa):
                st, issue = login_issue(bot)
                set_st(st)
                add_id_history(account["id"], "Error", issue)
                return
            set_st("Live")
            add_id_history(account["id"], "OK")
            a0 = get_account(account["id"]) or {}
            if not self.stop_flag.is_set() and a0.get("info_try") != time.strftime("%Y-%m-%d") and (
                    a0.get("_noname") or not a0.get("name") or not a0.get("dob") or not a0.get("gender") or not a0.get("fb_created")):
                _safe_call(lambda: update_account(account["id"], info_try=time.strftime("%Y-%m-%d")))   # din mein ek dafa
                _safe_call(bot.detect_profile_info)        # jo khaali hai (naam, DOB, gender, creation date) woh bharo
            bot.run_active(settings, stop_check=self.stop_flag.is_set)
            # aakhir mein: ID abhi bhi theek hai? (Active ke dauran suspend / checkpoint / logout)
            bad = ""
            try:
                if bot._human_check():
                    bad = "Suspended (checkpoint)"
                else:
                    bot.login_kind = "session"
                    if not bot.is_logged_in():
                        bad = login_issue(bot)[0]
            except Exception:
                pass
            if bad:
                set_st(bad)
                add_id_history(account["id"], "Error", f"{bad} — during Active")
                log(T(f"[{account['name']}] ⛔ {bad} (during Active)", f"[{account['name']}] ⛔ {bad} (Active ke dauran)"))
            else:
                set_st("Live")
                add_id_history(account["id"], "All done")
            self.after(0, self._refresh_all_panels)
        except Exception as e:
            log(T(f"[{account['name']}] Active error: {e}", f"[{account['name']}] Active error: {e}"))
            st = ""
            try:
                if bot._human_check():
                    st = "Suspended (checkpoint)"
            except Exception:
                pass
            if st:
                set_st(st)
            add_id_history(account["id"], "Error", (st + " — " if st else "") + str(e)[:120])
        finally:
            time.sleep(3); bot.stop()

    # ---------- IP check ----------
    def _run_ip_check(self, account):
        log = lambda m: self.log_q.put(m)
        if not ensure_runtime(log=log):
            return
        bot = Automation(log=log, headless=True, browser_cfg=load_settings())
        try:
            bot.start(account)          # browser khulte hi CHECK IP khud hota hai (IP + city) — alag line ki zaroorat nahi
        except Exception as e:
            log(T(f"[{account['name']}] IP check failed: {e}", f"[{account['name']}] IP check fail: {e}"))
        finally:
            bot.stop()

    # ---------- Log ----------
    def _build_logbar(self):
        lh = tk.Frame(self.right, bg=PAL["bg"]); lh.pack(fill="x", padx=16)
        self._log_open = load_settings().get("log_open", True)
        self._log_btn = tk.Label(lh, text="", bg=PAL["bg"], fg=PAL["accent"], font=("Segoe UI", 10, "bold"), cursor="hand2")
        self._log_btn.pack(side="left")
        lf = ttk.Frame(self.right); self._log_frame = lf
        def _toggle(e=None, init=False):
            if not init:
                self._log_open = not self._log_open
                save_settings({"log_open": self._log_open})
            if self._log_open:
                lf.pack(fill="x", padx=16, pady=(0, 6), after=lh)
                self._log_btn.config(text="▾ Live log  (click to hide)")
            else:
                lf.pack_forget()
                self._log_btn.config(text="▸ Live log  (click to show)")
        self._log_btn.bind("<Button-1>", _toggle)
        self.after(50, lambda: _toggle(init=True))
        # filter: sirf API / Login / Download / Post wali lines
        tk.Label(lh, text="   Show:", bg=PAL["bg"], fg="#9fb3d1", font=("Segoe UI", 10)).pack(side="left")
        self._log_filter = tk.StringVar(value="All")
        self._log_all = []
        fcb = ttk.Combobox(lh, textvariable=self._log_filter, state="readonly", width=10,
                           values=["All", "API", "Login", "Download", "Post", "Errors"])
        fcb.pack(side="left", padx=4)
        fcb.bind("<<ComboboxSelected>>", lambda e: self._log_rerender())
        self.log_text = tk.Text(lf, height=5, state="disabled", bg="#17191d", fg="#5eead4", font=("Consolas", 10, "bold"),
                                relief="flat", highlightthickness=0)
        self.log_text.pack(fill="both", expand=True, padx=4, pady=4)

    def _log_match(self, m):
        f = self._log_filter.get() if hasattr(self, "_log_filter") else "All"
        low = m.lower()
        if f == "All":
            return True
        if f == "API":
            return low.startswith("[api]") or "graph api" in low or "token" in low
        if f == "Download":
            return low.startswith("[source]")
        if f == "Post":
            return any(k in low for k in ("post", "upload", "reel", "publish")) and not low.startswith("[source]")
        if f == "Errors":
            return any(k in low for k in ("error", "fail", "nahi mila", "not received", "not found", "skip"))
        if f == "Login":
            return any(k in low for k in ("login", "2fa", "captcha", "checkpoint", "security check", "browser opened"))
        return True

    def _log_rerender(self):
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", tk.END)
        for m in self._log_all[-1500:]:
            if self._log_match(m):
                self.log_text.insert(tk.END, m + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state="disabled")

    def _drain_log(self):
        try:
            while True:
                msg = self.log_q.get_nowait()
                if hasattr(self, "_log_all"):
                    self._log_all.append(str(msg))
                    if len(self._log_all) > 3000:
                        self._log_all = self._log_all[-2000:]
                if self._log_match(str(msg)):
                    self.log_text.config(state="normal")
                    self.log_text.insert(tk.END, str(msg) + "\n")
                    self.log_text.see(tk.END)
                    self.log_text.config(state="disabled")
                sm = str(msg)
                self.log_buffer.append(sm)
                if len(self.log_buffer) > 300:
                    self.log_buffer = self.log_buffer[-300:]
                # ahem events Telegram par bhejo
                if sm.startswith("===") or "finished" in sm or "khatam" in sm or "Error" in sm:
                    try:
                        self.tg_notify(sm)
                    except Exception:
                        pass
        except queue.Empty:
            pass
        self.after(200, self._drain_log)

    # ---------- Remote API methods (mobile app ke liye) ----------
    def api_list_accounts(self):
        out = []
        for a in load_accounts():
            out.append({"id": a["id"], "name": a.get("name", ""), "email": a.get("email", ""),
                        "page": a.get("page_name", ""), "status": self.api_status_map.get(a["id"], "")})
        return out

    def api_log(self):
        return self.log_buffer[-120:]

    def api_status(self):
        running = any(w.is_alive() for w in self.workers)
        return {"running": running, "statuses": self.api_status_map}

    def _accounts_by_ids(self, ids):
        by = {a["id"]: a for a in load_accounts()}
        return [by[i] for i in ids if i in by]

    def api_start_post(self, ids, kind, threads):
        accs = self._accounts_by_ids(ids)
        jobs = []
        for a in accs:
            files = list_media_in_folder(a.get("folder", ""), kind)
            if files:
                jobs.append((a, files))
        if not jobs:
            return {"ok": False, "msg": "no files/folder for selected IDs"}
        jobs = [(a, fl) for a, fl in jobs if a["id"] in {x["id"] for x in self._apply_ix_daily_limit([j[0] for j in jobs])}]
        if not jobs:
            return {"ok": False, "msg": "daily limit"}
        cfg = {"interval": (40, 90), "upload_wait": None, "rotation": 1, "rot_gap": 0,
               "allow_dup": False, "scroll_between": False, "delete_after": False}
        self.stop_flag.clear()
        mgr = threading.Thread(target=self._run_pool, args=(jobs, kind, None, max(1, threads), cfg), daemon=True)
        mgr.start(); self.workers.append(mgr)
        return {"ok": True, "count": len(jobs)}

    def api_start_active(self, ids, threads):
        accs = self._apply_ix_daily_limit(self._accounts_by_ids(ids))
        if not accs:
            return {"ok": False, "msg": "no IDs"}
        s = load_active_settings() or {}
        self.stop_flag.clear()
        id_hist_new_run("Active")
        mgr = threading.Thread(target=self._run_active_pool, args=(accs, s, max(1, threads)), daemon=True)
        mgr.start(); self.workers.append(mgr)
        return {"ok": True, "count": len(accs)}

    def api_stop(self):
        self.stop_flag.set()
        return {"ok": True}

    # ---------- Telegram bot (kahin se control + notifications) ----------
    def _tg(self, method, params):
        import urllib.request, urllib.parse, json as _json
        s = load_settings()
        token = (s.get("tg_token") or "").strip()
        if not token:
            return None
        try:
            url = f"https://api.telegram.org/bot{token}/{method}"
            data = urllib.parse.urlencode(params).encode()
            r = urllib.request.urlopen(url, data=data, timeout=35)
            return _json.loads(r.read().decode())
        except Exception:
            return None

    def tg_notify(self, text):
        s = load_settings()
        chat = (s.get("tg_chat") or "").strip()
        if not chat or not (s.get("tg_token") or "").strip():
            return
        self._tg("sendMessage", {"chat_id": chat, "text": text[:3900]})

    def _start_telegram(self):
        s = load_settings()
        if not (s.get("tg_token") or "").strip():
            return
        threading.Thread(target=self._tg_loop, daemon=True).start()
        self.log_q.put(T("Telegram bot started. Send /start to your bot.",
                         "Telegram bot chal raha hai. Apne bot ko /start bhejein."))

    def _tg_loop(self):
        offset = 0
        while True:
            try:
                if not (load_settings().get("tg_token") or "").strip():
                    time.sleep(10); continue
                res = self._tg("getUpdates", {"offset": offset, "timeout": 30})
                if not res or not res.get("ok"):
                    time.sleep(3); continue
                for upd in res.get("result", []):
                    offset = upd["update_id"] + 1
                    msg = upd.get("message") or upd.get("channel_post")
                    if not msg:
                        continue
                    chat_id = str(msg.get("chat", {}).get("id", ""))
                    text = (msg.get("text") or "").strip()
                    self._tg_handle(chat_id, text)
            except Exception:
                time.sleep(5)

    def _tg_handle(self, chat_id, text):
        s = load_settings()
        allowed = (s.get("tg_chat") or "").strip()
        # pehli dafa: /start -> is chat ko bind kar dein agar koi chat set nahi
        if text.startswith("/start"):
            if not allowed:
                s["tg_chat"] = chat_id; save_settings(s)
                self._tg("sendMessage", {"chat_id": chat_id,
                    "text": "Linked! Ab aap commands bhej sakte hain.\n"
                            "/status  /log  /accounts\n"
                            "/post all reel 5\n/active all 5\n/stop"})
            else:
                self._tg("sendMessage", {"chat_id": chat_id, "text": "Already linked. /status /log /post /active /stop"})
            return
        if allowed and chat_id != allowed:
            return  # sirf bound chat
        reply = self._tg_command(text)
        if reply:
            self._tg("sendMessage", {"chat_id": chat_id, "text": reply[:3900]})

    def _tg_command(self, text):
        parts = text.split()
        if not parts:
            return None
        cmd = parts[0].lower().lstrip("/")
        if cmd == "status":
            st = self.api_status()
            lines = [f"Running: {st['running']}"]
            for k, v in st["statuses"].items():
                lines.append(f"  {k}: {v}")
            return "\n".join(lines) or "No status."
        if cmd == "log":
            return "\n".join(self.api_log()[-25:]) or "No log."
        if cmd == "accounts":
            return "\n".join(f"{a['name']} ({a['page']}) {a['status']}" for a in self.api_list_accounts()) or "No accounts."
        if cmd == "stop":
            self.api_stop(); return "STOP sent."
        if cmd in ("post", "active"):
            # /post all reel 5   ya  /post name1,name2 reel 5
            who = parts[1] if len(parts) > 1 else "all"
            accs = self.api_list_accounts()
            if who == "all":
                ids = [a["id"] for a in accs]
            else:
                wanted = [w.lower() for w in who.split(",")]
                ids = [a["id"] for a in accs if a["name"].lower() in wanted or a["email"].lower() in wanted]
            if cmd == "post":
                kind = parts[2] if len(parts) > 2 else "reel"
                threads = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 5
                r = self.api_start_post(ids, kind, threads)
                return f"POST: {r}"
            else:
                threads = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 5
                r = self.api_start_active(ids, threads)
                return f"ACTIVE: {r}"
        return "Commands: /status /log /accounts /post all reel 5 /active all 5 /stop"

    # ---------- Tunnel (public link via cloudflared, free) ----------
    def _start_tunnel(self):
        if not load_settings().get("tunnel_on"):
            return
        threading.Thread(target=self._tunnel_run, daemon=True).start()

    def _tunnel_run(self):
        import shutil, subprocess, re
        exe = shutil.which("cloudflared")
        if not exe:
            base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
            for c in [os.path.join(base, "cloudflared.exe"), os.path.join(base, "cloudflared")]:
                if os.path.exists(c):
                    exe = c; break
        if not exe:
            self.log_q.put(T("Tunnel: cloudflared not found. Put cloudflared.exe next to the app.",
                             "Tunnel: cloudflared nahi mila. cloudflared.exe app ke paas rakhein."))
            return
        try:
            port = int(load_settings().get("api_port", 8700))
            p = subprocess.Popen([exe, "tunnel", "--url", f"http://localhost:{port}"],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **_NOWIN)
            for line in p.stdout:
                m = re.search(r"https://[-\w]+\.trycloudflare\.com", line)
                if m:
                    url = m.group(0)
                    self.log_q.put(T(f"Public tunnel URL: {url}  (use this in the phone app, from anywhere)",
                                     f"Public tunnel URL: {url}  (phone app me kahin se bhi ye daalein)"))
                    self.tg_notify(f"Tunnel URL: {url}")
        except Exception as e:
            self.log_q.put(f"Tunnel error: {e}")


def _single_instance_lock():
    """Aik hi copy chale. Dobara khulne par False return (phir exit)."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        s.bind(("127.0.0.1", 50573))   # app-specific lock port
        s.listen(1)
        globals()["_INSTANCE_LOCK"] = s   # ref rakho taake close na ho
        return True
    except Exception:
        return False


def main():
    # Pehle se chal rahi ho to dubara na khule (tray me kai icon na aayein)
    if sys.platform.startswith("win") and not _single_instance_lock():
        try:      # doosri copy khulne ki koshish crash nahi — chhote update ka nishan hatao
            os.remove(os.path.join(DATA_DIR, "code", "starting.flag"))
        except Exception:
            pass
        try:
            from ctypes import windll
            # purani window saamne lao
            hwnd = windll.user32.FindWindowW(None, "DK Facebook Uploader")
            if hwnd:
                windll.user32.ShowWindow(hwnd, 9)   # SW_RESTORE
                windll.user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        return
    # Blur/DPI fix (Windows) — text sharp karega
    try:
        from ctypes import windll
        try:
            windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            windll.user32.SetProcessDPIAware()
    except Exception:
        pass
    apply_language()
    try:
        App().mainloop()
    except Exception:
        import traceback
        err = traceback.format_exc()
        # Error ko file mein likho taake nazar aaye
        try:
            with open(os.path.join(BASE_DIR, "error_log.txt"), "w", encoding="utf-8") as f:
                f.write(err)
        except Exception:
            pass
        # Messagebox mein dikhao
        try:
            import tkinter.messagebox as _mb
            _mb.showerror("App Error", err[-1800:])
        except Exception:
            print(err)
        # Console khula rakho (double-click par turant band na ho)
        try:
            input(T("\nAn error occurred. See error_log.txt. Press Enter to close...",
                    "\nError aaya. error_log.txt dekhein. Band karne ke liye Enter dabayein..."))
        except Exception:
            pass


if __name__ == "__main__":
    main()
