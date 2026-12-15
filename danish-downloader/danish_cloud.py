"""Danish Downloader - Account (email + password) aur online data save (Firebase).

Sign Up / Sign In karte hi creators, links, download record aur settings online save hote hain.
Kisi bhi naye PC par wahi email/password daalo -> sab wapas. Logout -> is PC se data saaf, online mehfooz.
"""
import base64
import datetime
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import zlib

# Firebase project (Google ka free). Ye do cheezein public hoti hain, secret nahi.
FIREBASE_API_KEY = "AIzaSyD50lwZOO1NVLPa8YuawFpuCKw2RzbjySI"
FIREBASE_PROJECT = "danish-downloder"

# Ye settings har PC ki apni hain - cloud mein nahi jaati
LOCAL_ONLY = {"cloud", "license_key", "lic_ok_until", "owner_token", "owner_machine", "chrome_profile",
              "cookies_file", "cookies_browser", "tiktok_logged_in", "app_size", "text_size", "resume_job",
              "shortcut_v3", "shortcut_sig", "links_folder", "auto_off_v142", "_deleted", "_deleted_at", "last_list_via", "last_list_at", "import_root", "import_files_dir", "import_failed"}

ERRORS = {
    "EMAIL_EXISTS": "This email already has an account — use Sign In.",
    "EMAIL_NOT_FOUND": "No account with this email — use Sign Up first.",
    "INVALID_PASSWORD": "Wrong password.",
    "INVALID_LOGIN_CREDENTIALS": "Wrong email or password.",
    "INVALID_EMAIL": "This email address is not valid.",
    "USER_DISABLED": "This account is disabled.",
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Too many tries — wait a few minutes.",
    "MISSING_PASSWORD": "Enter a password.",
}


def ready():
    return bool(FIREBASE_API_KEY and FIREBASE_PROJECT)


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode())["error"]["message"]
        except Exception:
            msg = f"HTTP {e.code}"
        key = msg.split(" ")[0].split(":")[0]
        if key.startswith("WEAK_PASSWORD"):
            raise RuntimeError("Password must be at least 6 characters.")
        raise RuntimeError(ERRORS.get(key, msg))
    except urllib.error.URLError as e:
        raise RuntimeError(f"No internet / cannot reach server ({e.reason})")


def _auth(action, email, password):
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:{action}?key={FIREBASE_API_KEY}"
    r = _post(url, {"email": email.strip(), "password": password, "returnSecureToken": True})
    return {"email": r.get("email", email.strip()), "uid": r["localId"], "refresh": r["refreshToken"],
            "id_token": r["idToken"], "exp": time.time() + int(r.get("expiresIn", 3600)) - 120}


def sign_up(email, password):
    return _auth("signUp", email, password)


def sign_in(email, password):
    return _auth("signInWithPassword", email, password)


def reset_password(email):
    _post(f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={FIREBASE_API_KEY}",
          {"requestType": "PASSWORD_RESET", "email": email.strip()})


def _token(acc):
    if acc.get("id_token") and acc.get("exp", 0) > time.time():
        return acc["id_token"]
    req = urllib.request.Request(f"https://securetoken.googleapis.com/v1/token?key={FIREBASE_API_KEY}",
                                 data=f"grant_type=refresh_token&refresh_token={acc['refresh']}".encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode())
    except urllib.error.HTTPError:
        raise RuntimeError("Login expired — Sign In again.")
    acc["id_token"], acc["refresh"] = d["id_token"], d["refresh_token"]
    acc["exp"] = time.time() + int(d.get("expires_in", 3600)) - 120
    return acc["id_token"]


def _doc_url(acc):
    return (f"https://firestore.googleapis.com/v1/projects/{FIREBASE_PROJECT}/databases/(default)/documents/"
            f"users/{acc['uid']}")


def download(acc):
    """Online data (dict) ya None agar abhi kuch save nahi."""
    req = urllib.request.Request(_doc_url(acc), headers={"Authorization": f"Bearer {_token(acc)}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            doc = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise RuntimeError(f"Cloud read failed (HTTP {e.code})")
    blob = doc.get("fields", {}).get("blob", {}).get("bytesValue")
    if not blob:
        return None
    return json.loads(zlib.decompress(base64.b64decode(blob)).decode("utf-8"))


def upload(acc, data, machine=""):
    raw = base64.b64encode(zlib.compress(json.dumps(data, ensure_ascii=False).encode("utf-8"), 9)).decode()
    body = {"fields": {"blob": {"bytesValue": raw},
                       "updated": {"timestampValue": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")},
                       "machine": {"stringValue": machine},
                       "email": {"stringValue": acc.get("email", "")}}}
    req = urllib.request.Request(_doc_url(acc), data=json.dumps(body).encode(), method="PATCH",
                                 headers={"Authorization": f"Bearer {_token(acc)}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Cloud save failed (HTTP {e.code})")


# ---------------------------------------------------------------- data milana
def _key(url):
    u = (url or "").strip().lower().split("?")[0].rstrip("/")
    return re.sub(r"^https?://(www\.|m\.)?", "", u)


def snapshot(store):
    with store.lock:
        st = {k: v for k, v in store.settings.items() if k not in LOCAL_ONLY}
        srcs = [{k: v for k, v in x.items() if k not in ("link_cache", "cache_full", "rescan_at", "new_checked_at")} for x in store.sources]
        return json.loads(json.dumps({"settings": st, "sources": srcs,
                                      "deleted": store.settings.get("_deleted", []),
                                      "deleted_at": store.settings.get("_deleted_at", {})}))


def merge(store, remote, take_settings=False, root=None):
    """Online + is PC ka data jor do. Kuch zaya nahi hota: creators milte hain, download record jurta hai."""
    if not remote:
        return 0
    added = 0
    with store.lock:
        st = store.settings
        # Delete kab hua: purani list (bina waqt) = 0. Creator dobara add ho (added_at baad mein) to woh rahe.
        when = {}
        for d in list(st.get("_deleted", [])) + list(remote.get("deleted") or []):
            when.setdefault(d, 0.0)
        for src_map in (st.get("_deleted_at") or {}, remote.get("deleted_at") or {}):
            for d, t in src_map.items():
                when[d] = max(when.get(d, 0.0), float(t or 0))
        st["_deleted_at"] = {d: t for d, t in when.items() if t}
        st["_deleted"] = sorted(when)[-2000:]

        def gone(x):
            k = _key(x.get("url"))
            return k in when and when[k] >= float(x.get("added_at") or 0)
        deleted = set(when)
        if take_settings:
            for k, v in (remote.get("settings") or {}).items():
                if k not in LOCAL_ONLY:
                    st[k] = v
        local = {_key(s.get("url")): s for s in store.sources}
        for rs in remote.get("sources") or []:
            k = _key(rs.get("url"))
            ls = local.get(k)
            if not k or (ls is None and gone(rs)):
                continue
            if ls is None:
                rs = dict(rs)
                if root and not os.path.isdir(rs.get("folder") or ""):
                    name = re.split(r"[\\/]", (rs.get("folder") or "").rstrip("\\/"))[-1] or "Creator"
                    rs["folder"] = os.path.join(root, name)
                    os.makedirs(rs["folder"], exist_ok=True)
                store.sources.append(rs)
                local[k] = rs
                added += 1
                continue
            seen = set(ls.get("done_ids") or [])
            for i in rs.get("done_ids") or []:
                if i not in seen:
                    ls.setdefault("done_ids", []).append(i)
                    seen.add(i)
            for f in ("start_link", "end_link", "sample_link", "tiktok_secuid"):
                if not ls.get(f) and rs.get(f):
                    ls[f] = rs[f]
            if rs.get("initialized"):
                ls["initialized"] = True
        store.data["sources"] = [s for s in store.sources if not gone(s)]
        # dobara add hue creators ka purana delete bhool jao
        for s in store.data["sources"]:
            k = _key(s.get("url"))
            if k in when:
                st["_deleted"] = [x for x in st["_deleted"] if x != k]
                st["_deleted_at"].pop(k, None)
    return added


def missing_folders(store):
    return [s for s in store.sources if not os.path.isdir(s.get("folder") or "")]


class Syncer:
    """Peeche har 2 minute: online se milao, phir apna save karo."""
    def __init__(self, store, log, machine=""):
        self.store, self.log, self.machine = store, log, machine
        self.lock = threading.Lock()
        self._last = None
        self.on_change = lambda: None
        threading.Thread(target=self._loop, daemon=True).start()

    @property
    def acc(self):
        return self.store.settings.get("cloud")

    def sync(self, quiet=True):
        acc = self.acc
        if not (ready() and acc):
            return False
        with self.lock:
            try:
                remote = download(acc)
                n = merge(self.store, remote)
                snap = snapshot(self.store)
                sig = json.dumps(snap, sort_keys=True)
                if sig != self._last or remote is None:
                    upload(acc, snap, self.machine)
                    self._last = sig
                acc["last_sync"] = time.strftime("%d-%m-%Y %I:%M %p")
                self.store.save()
                if n:
                    self.log(f"☁ {n} creator(s) came from your account.")
                    self.on_change()
                if not quiet:
                    self.log(f"☁ Saved online ({acc.get('email')}).")
                return True
            except Exception as e:
                if not quiet:
                    self.log(f"⚠ Online save failed: {e}")
                return False

    def _loop(self):
        time.sleep(20)
        while True:
            self.sync()
            time.sleep(120)
