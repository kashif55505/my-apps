# -*- coding: utf-8 -*-
"""
Danish Downloader - core engine (GUI ke baghair).
Saara download, naam rakhne, stock check aur "kahan tak download hua" yaad rakhne ka kaam yahan hota hai.
"""
import os
import queue
import subprocess
import re
import sys
import json
import time
import uuid
import shutil
import threading
import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

import yt_dlp
import danish_ai
from yt_dlp.utils import DownloadCancelled

# YouTube ke liye JavaScript runtime (Deno) — pip package "deno"
try:
    import deno as _deno
    DENO_PATH = _deno.find_deno_bin()
except Exception:
    DENO_PATH = shutil.which("deno")

# Browser jaisa dikhna (TikTok / TikWM programs ko rokte hain). curl_cffi ho to istemal karo.
try:
    from curl_cffi import requests as _cffi
    from yt_dlp.networking.impersonate import ImpersonateTarget as _IT
    IMPERSONATE = _IT.from_str("chrome")
except Exception:
    _cffi = None
    IMPERSONATE = None

try:
    import imageio_ffmpeg
    FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG_PATH = shutil.which("ffmpeg")

APP_NAME = "Danish Downloader"
VERSION = "2.03"
# Update ab nayi PRIVATE repo se (GitHub token zaroori); token na ho to purani public repo se.
GITHUB_USER = "daaniim073"
OLD_GITHUB_USER = "kashif55505"
GITHUB_REPO = "my-apps"
GITHUB_FOLDER = "danish-downloader"
UPDATE_BASES = [f"https://raw.githubusercontent.com/{OLD_GITHUB_USER}/{GITHUB_REPO}/{b}/{GITHUB_FOLDER}/" for b in ("main", "master")]

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_FILE = os.path.join(BASE_DIR, "danish_data.json")
UPDATE_TOKEN_FILE = os.path.join(BASE_DIR, "update_token.txt")


def update_token():
    """Private repo ka GitHub token (update_token.txt app ke folder mein)."""
    try:
        t = open(UPDATE_TOKEN_FILE, encoding="utf-8").read().strip()
        if t:
            return t
    except Exception:
        pass
    return os.environ.get("DK_UPDATE_TOKEN", "").strip()


def update_sources():
    """[(owner, token)] — nayi private repo pehle (token ho to), phir purani public."""
    t = update_token()
    return ([(GITHUB_USER, t)] if t else []) + [(OLD_GITHUB_USER, "")]
LOG_FILE = os.path.join(BASE_DIR, "danish_log.txt")
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"}
TEMP_DIR_NAME = ".danish_temp"
PHOTOS_DIR = "Photos"
MAX_TAGS = 4
MAX_NAME_LEN = 150
MAX_FAILS = 3  # itni baar fail ho to video chhor di jaye (maslan TikTok photo post)

DEFAULT_SETTINGS = {
    "check_hours": 3,
    "parallel": 4,
    "auto": True,
    "cookies_browser": "none",
    "cookies_file": "",
    "auto_update": True,
    "quality": "1080p",
    "ai_names": False,
    "ai_key": "",
    "ai_provider": "Gemini",
    "claude_key": "",
    "claude_model": "claude-haiku-5-5",
    "ai_language": "Auto (Spanish creator → Spanish, others → English)",
    "ai_style": "",
    "ai_model": "",
    "ai_paid": False,
    "max_mb": 40,
    "photos": True,
    "show_browser": True,
    "chrome_profile": "",
}

PRIORITY_DAYS = 3          # kai folders ek saath: pehle har ek mein itne din
PRIORITY_LEVELS = (3, 7)
NEW_CHECK_EVERY = 20 * 3600   # saved links wale creator: nayi videos din mein ek dafa dekho (Auto/Check All)   # phir itne din; aakhir mein poora stock

DEFAULT_SOURCE = {
    "url": "",
    "folder": "",
    "per_day": 3,
    "stock_days": 15,
    "refill_days": 3,
    "skip_top": 0,
    "start_link": "",
    "end_link": "",
    "sample_link": "",
    "tiktok_secuid": "",
    "initialized": False,
    "enabled": True,
    "done_ids": [],
    "fail_counts": {},
    "last_check": "",
    "last_result": "",
}

HASHTAG_RE = re.compile(r"#[^\s#]+")
ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
GENERIC_TITLE_RE = re.compile(
    r"^(tiktok video #?\d+|video by .+|instagram (video|post|reel).*|"
    r"facebook( video| reel)?.*|#?\d{8,}|untitled)$",
    re.I,
)
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}

ID_PATTERNS = [
    r"tiktok\.com/.*?/(?:video|photo)/(\d+)",
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})",
    r"instagram\.com/(?:[^/]+/)?(?:reel|reels|p|tv)/([\w-]+)",
    r"facebook\.com/.*?/videos/(?:[^/]+/)?(\d+)",
    r"facebook\.com/reel/(\d+)",
    r"facebook\.com/watch/?\?(?:.*&)?v=(\d+)",
    r"fb\.watch/([\w-]+)",
    r"snapchat\.com/spotlight/([\w-]+)",
]


class EmptyList(Exception):
    pass


# ----------------------------------------------------------------- helpers

def now_str():
    return datetime.datetime.now().strftime("%d-%m-%Y %I:%M %p")


def id_from_url(url):
    if not url:
        return ""
    for p in ID_PATTERNS:
        m = re.search(p, url, re.I)
        if m:
            return m.group(1)
    return ""


def platform_of(url):
    u = (url or "").lower()
    for key, name in (("tiktok", "TikTok"), ("youtu", "YouTube"), ("instagram", "Instagram"),
                      ("facebook", "Facebook"), ("fb.watch", "Facebook"), ("snapchat", "Snapchat"),
                      ("twitter", "X / Twitter"), ("x.com", "X / Twitter")):
        if key in u:
            return name
    return "Doosra"


def normalize_source_url(url):
    """YouTube channel ka link ho to /videos laga do, warna yt-dlp tabs ki list deta hai."""
    url = url.strip()
    m = re.match(r"^(https?://(?:www\.|m\.)?youtube\.com/(?:@[^/?#]+|channel/[^/?#]+|c/[^/?#]+|user/[^/?#]+))/?$", url, re.I)
    if m:
        return m.group(1) + "/videos"
    return url


def count_videos(folder):
    try:
        with os.scandir(folder) as it:
            return sum(1 for e in it
                       if os.path.splitext(e.name)[1].lower() in VIDEO_EXTS and e.is_file())
    except OSError:
        return 0


def caption_of(info):
    """Video ka asli caption/naam nikalna. Na mile to khaali string."""
    ek = (info.get("extractor_key") or info.get("extractor") or "").lower()
    title = (info.get("title") or "").strip()
    desc = (info.get("description") or "").strip()
    text = title if "youtube" in ek else (desc or title)
    vid = str(info.get("id") or "")
    if not text or GENERIC_TITLE_RE.match(text) or text == vid:
        return ""
    return text


def video_codec(path):
    """ffmpeg se video ka codec (h264 / hevc ...) aur pixel format."""
    if not FFMPEG_PATH:
        return "", ""
    try:
        r = subprocess.run([FFMPEG_PATH, "-hide_banner", "-i", path], capture_output=True, text=True,
                           timeout=30, errors="ignore",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        m = re.search(r"Video: (\w+)[^,\n]*, (\w+)", r.stderr or "")
        return (m.group(1).lower(), m.group(2).lower()) if m else ("", "")
    except Exception:
        return "", ""


def video_quality(path):
    """Video ka chhota side (576 / 720 / 1080...) - 0 agar pata na chale."""
    if not FFMPEG_PATH:
        return 0
    try:
        r = subprocess.run([FFMPEG_PATH, "-hide_banner", "-i", path], capture_output=True, text=True,
                           timeout=30, errors="ignore",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        m = re.search(r"Video: [^\n]*?, (\d{2,5})x(\d{2,5})", r.stderr or "")
        return min(int(m.group(1)), int(m.group(2))) if m else 0
    except Exception:
        return 0


def needs_h264(path):
    codec, pix = video_codec(path)
    return bool(codec) and (codec != "h264" or "10" in pix or pix not in ("yuv420p", "yuvj420p"))


_ENC = None


def best_h264_encoder():
    """Graphics card ka encoder ho (NVIDIA/Intel/AMD) to woh - kai guna tez. Warna CPU (libx264 superfast)."""
    global _ENC
    if _ENC is not None:
        return _ENC
    _ENC = "libx264"
    for enc in ("h264_nvenc", "h264_qsv", "h264_amf"):
        try:
            r = subprocess.run([FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                "testsrc=size=640x360:rate=25", "-t", "1", "-c:v", enc, "-f", "null", "-"],
                               capture_output=True, timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                _ENC = enc
                break
        except Exception:
            pass
    return _ENC


def to_h264(path, log=None, enc=None):
    """Video ko H.264 (yuv420p) mein badlo - naam aur waqt wahi rahe. LDPlayer/phone/Facebook sab mein chale."""
    tmp = path + ".h264.mp4"
    enc = enc or best_h264_encoder()
    if enc == "libx264":
        vopt = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "21", "-threads", "1"]
    elif enc == "h264_nvenc":
        vopt = ["-c:v", enc, "-preset", "p1", "-cq", "21", "-b:v", "0"]
    elif enc == "h264_qsv":
        vopt = ["-c:v", enc, "-global_quality", "21"]
    else:
        vopt = ["-c:v", enc, "-quality", "speed", "-rc", "cqp", "-qp_i", "21", "-qp_p", "21"]
    hw = ["-hwaccel", "auto"] if enc != "libx264" else []     # padhna bhi graphics card se (tez)
    cmd = [FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error", *hw, "-i", path, "-map", "0:v:0", "-map", "0:a?",
           *vopt, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="ignore", timeout=3600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if (r.returncode != 0 or not os.path.exists(tmp)) and enc != "libx264":
        cmd = [c for c in cmd]                       # graphics card ne mana kiya: CPU se
        i = cmd.index(vopt[0])
        cmd[i:i + len(vopt)] = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "21", "-threads", "1"]
        r = subprocess.run(cmd, capture_output=True, text=True, errors="ignore", timeout=3600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise RuntimeError((r.stderr or "ffmpeg failed").strip().splitlines()[-1][:150] if r.stderr else "ffmpeg failed")
    st = os.stat(path)
    os.replace(tmp, path)
    try:
        os.utime(path, (st.st_atime, st.st_mtime))
    except OSError:
        pass
    return True


def _find_item(o, depth=0):
    """JSON ke andar wo hissa dhoondo jo TikTok post ho (itemStruct / imagePost / video)."""
    if depth > 8:
        return None
    if isinstance(o, dict):
        if isinstance(o.get("itemStruct"), dict):
            return o["itemStruct"]
        if "imagePost" in o and "id" in o:
            return o
        if isinstance(o.get("video"), dict) and "id" in o and "author" in o:
            return o
        for v in o.values():
            r = _find_item(v, depth + 1)
            if r:
                return r
    elif isinstance(o, list):
        for v in o[:50]:
            r = _find_item(v, depth + 1)
            if r:
                return r
    return None


MENTION_RE = re.compile(r"(?<![\w@])@[\w.]+")


def clean_caption(text, max_tags=MAX_TAGS, max_len=MAX_NAME_LEN):
    """Caption ko Windows file name bana do: zyada se zyada 4 hashtags, ghalat nishaan hata do."""
    text = re.sub(r"[\r\n\t]+", " ", text or "")
    text = MENTION_RE.sub("", text)                  # @mentions naam mein nahi
    kept = []

    def _tag(m):
        if len(kept) < max_tags:
            kept.append(m.group(0))
            return m.group(0)
        return ""

    text = HASHTAG_RE.sub(_tag, text)
    text = ILLEGAL_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(". ")

    if len(text) > max_len:
        tags = " ".join(ILLEGAL_RE.sub("", t) for t in kept).strip()
        main = re.sub(r"\s+", " ", HASHTAG_RE.sub("", text)).strip()
        room = max(max_len - len(tags) - 1, 30)
        if len(main) > room:
            cut = main[:room]
            sp = cut.rfind(" ")
            main = cut[:sp] if sp > room // 2 else cut
        text = (main.rstrip() + " " + tags).strip()[:max_len].rstrip(". ")

    if text.upper() in RESERVED_NAMES:
        text = "_" + text
    return text


def is_hashtag_only(text):
    """Caption mein sirf hashtags (ya kuch bhi nahi) — tab AI naam banayega."""
    t = HASHTAG_RE.sub("", MENTION_RE.sub("", text or ""))
    t = re.sub(r"\(\d+\)\s*$", "", t)
    return not re.search(r"[^\W_]", t)


def is_numbered_name(stem, folder):
    fname = os.path.basename(os.path.normpath(folder))
    return bool(re.fullmatch(r"\d+ " + re.escape(fname) + r"( \(\d+\))?", stem.strip(), re.I))


def _name_words(stem):
    t = re.sub(r"\(\d+\)\s*$", "", stem)            # " (2)" hatao
    t = HASHTAG_RE.sub(" ", t).lower()
    return re.findall(r"[^\W_]+", t)


def name_taken(folder, stem):
    """Is folder mein pehle se aisa naam (ya shuru ke 3 lafz ek jaise) hai?"""
    w = _name_words(stem)
    if not w:
        return False
    try:
        names = [os.path.splitext(f)[0] for f in os.listdir(folder)
                 if os.path.splitext(f)[1].lower() in VIDEO_EXTS]
    except OSError:
        return False
    for n in names:
        nw = _name_words(n)
        if nw == w or (len(w) >= 3 and len(nw) >= 3 and nw[:3] == w[:3]):
            return True
    return False


def tidy_stem(stem):
    """Bina AI: @mentions hatao, 4 se zyada hashtags kam karo."""
    return clean_caption(stem)


def duplicate_names(folder, files):
    """Ek jaisa naam, ya shuru ke 3-4 lafz ek jaise: har group mein sab se purani rehne do, baqi lautao."""
    groups = {}
    for f in files:
        w = _name_words(os.path.splitext(f)[0])
        if not w:
            continue
        keys = {"full:" + " ".join(w)}
        if len(w) >= 3:
            keys.add("start:" + " ".join(w[:min(4, len(w))]))
            keys.add("start3:" + " ".join(w[:3]))
        for k in keys:
            groups.setdefault(k, []).append(f)
    out = set()
    for k, fs in groups.items():
        fs = sorted(set(fs), key=lambda x: os.path.getmtime(os.path.join(folder, x)))
        if len(fs) > 1:
            out.update(fs[1:])                      # pehli (purani) waisi hi
    keep = set()
    for k, fs in groups.items():                     # har group ki pehli kabhi na badle
        fs = sorted(set(fs), key=lambda x: os.path.getmtime(os.path.join(folder, x)))
        if len(fs) > 1 and not (set(fs) & keep):
            keep.add(fs[0])
    return sorted(out - keep)


def unique_path(folder, name, ext):
    path = os.path.join(folder, name + ext)
    i = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{name} ({i}){ext}")
        i += 1
    return path


def numbered_name(folder):
    """Jis video ka naam na ho: '1 Kashif', '2 Kashif' ..."""
    fname = os.path.basename(os.path.normpath(folder)) or "Video"
    fname = ILLEGAL_RE.sub("", fname).strip() or "Video"
    try:
        stems = {os.path.splitext(f)[0].lower() for f in os.listdir(folder)}
    except OSError:
        stems = set()
    n = 1
    while f"{n} {fname}".lower() in stems:
        n += 1
    return f"{n} {fname}"


# ------------------------------------------------------------------- store

class Store:
    def __init__(self, path=DATA_FILE):
        self.path = path
        self.lock = threading.RLock()
        self.data = {"settings": dict(DEFAULT_SETTINGS), "sources": []}
        self.load()

    def load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.data["settings"].update(d.get("settings", {}))
            self.data["sources"] = d.get("sources", [])
        except Exception:
            shutil.copy(self.path, self.path + ".kharab_backup")
        st = self.data["settings"]
        if not st.get("_lang_auto_v19"):
            st["ai_language"] = DEFAULT_SETTINGS["ai_language"]
            st["_lang_auto_v19"] = True
        for s in self.data["sources"]:
            for k, v in DEFAULT_SOURCE.items():
                s.setdefault(k, v if not isinstance(v, (list, dict)) else type(v)())
            s.setdefault("id", uuid.uuid4().hex[:10])

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)

    @property
    def settings(self):
        return self.data["settings"]

    @property
    def sources(self):
        return self.data["sources"]

    def get(self, sid):
        for s in self.sources:
            if s["id"] == sid:
                return s
        return None

    def add_source(self, **kw):
        s = {k: (v if not isinstance(v, (list, dict)) else type(v)()) for k, v in DEFAULT_SOURCE.items()}
        s.update(kw)
        s["id"] = uuid.uuid4().hex[:10]
        s["added_at"] = time.time()                 # is waqt ke baad ka delete hi isay hataye
        with self.lock:
            if s.get("url"):
                import danish_cloud
                k = danish_cloud._key(s["url"])
                self.settings["_deleted"] = [x for x in self.settings.get("_deleted", []) if x != k]
                self.settings.get("_deleted_at", {}).pop(k, None)
            self.sources.append(s)
            self.save()
        return s

    def remove_source(self, sid):
        with self.lock:
            s0 = self.get(sid)
            if s0 and s0.get("url"):                    # account mein bhi delete yaad rahe
                import danish_cloud
                d = self.settings.setdefault("_deleted", [])
                k = danish_cloud._key(s0["url"])
                if k not in d:
                    d.append(k)
                self.settings.setdefault("_deleted_at", {})[k] = time.time()
            self.data["sources"] = [s for s in self.sources if s["id"] != sid]
            self.save()

    def mark_done(self, src, *ids):
        with self.lock:
            done = src["done_ids"]
            seen = set(done)
            for i in ids:
                i = str(i or "")
                if i and i not in seen:
                    done.append(i)
                    seen.add(i)
            self.save()

    def add_old_links(self, src, text):
        """Purane links (Link Grabber wale) paste kiye hon to unko 'ho chuki' mark kar do."""
        ids = []
        for line in re.split(r"[\s,]+", text or ""):
            line = line.strip()
            if line.startswith("http"):
                ids.append(id_from_url(line) or line)
        if ids:
            self.mark_done(src, *ids)
        return len(ids)


# ------------------------------------------------------------------ engine

class Engine:
    def __init__(self, store, log=print, on_change=lambda: None):
        self.store = store
        self.log = log
        self.on_change = on_change
        self.stop_event = threading.Event()
        self.run_lock = threading.Lock()
        self.name_lock = threading.Lock()
        self.status = {}          # source id -> live status text
        self.last_auto = 0.0
        self.running = False
        self._recent = {}
        self._plocks = {}
        self.notify = lambda kind, msg: None
        self.item_factory = None      # GUI isay set karta hai (awaaz + popup)

    def _recent_names(self, folder):
        try:
            names = [os.path.splitext(f)[0] for f in os.listdir(folder)
                     if os.path.splitext(f)[1].lower() in VIDEO_EXTS]
        except OSError:
            names = []
        return (names + self._recent.get(folder, []))[-40:]

    # ---- yt-dlp options
    def base_opts(self):
        s = self.store.settings
        o = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "retries": 5,
            "fragment_retries": 5,
            "extractor_retries": 1,
            "socket_timeout": 15,
            "noplaylist": True,
        }
        if IMPERSONATE is not None:
            o["impersonate"] = IMPERSONATE
        if DENO_PATH:
            o["js_runtimes"] = {"deno": {"path": DENO_PATH}}
        b = (s.get("cookies_browser") or "none").lower()
        if b != "none":
            o["cookiesfrombrowser"] = (b,)
        cf = s.get("cookies_file") or ""
        if cf and os.path.isfile(cf):
            o["cookiefile"] = cf
        return o

    def download_opts(self, outdir):
        o = self.base_opts()
        if os.path.basename(o.get("cookiefile") or "") == "tiktok_cookies.txt":
            o.pop("cookiefile")                 # login cookies sirf list ke liye; video download bina login
        o.update({
            "format": "bestvideo*+bestaudio/best",
            # 'res' = chhoti side (1080x1920 TikTok = 1080p). Quality setting tak, us se upar nahi.
            "format_sort": self._format_sort(),
            "merge_output_format": "mp4",
            "outtmpl": os.path.join(outdir, "%(id)s.%(ext)s"),
            "concurrent_fragment_downloads": 8,   # ek video ke tukre ek saath (tez speed)
            "progress_hooks": [self._hook],
            "overwrites": True,
            "writethumbnail": False,
        })
        if FFMPEG_PATH:
            o["ffmpeg_location"] = FFMPEG_PATH
        return o

    def _format_sort(self):
        q = str(self.store.settings.get("quality") or "1080p").lower()
        cap = {"1080p": "res:1080", "720p": "res:720", "480p": "res:480"}.get(q, "res")
        # Pehle poori quality (1080p) - agar woh H.265 ho to download ke baad khud H.264 ban jati hai (LDPlayer)
        return [cap, "fps", "vcodec:h264", "acodec:aac"]

    @staticmethod
    def _is_photo_post(info, url):
        if "/photo/" in (url or ""):
            return True
        fmts = info.get("formats") or []
        return "tiktok" in (info.get("extractor_key") or "").lower() and bool(fmts) and \
            all((f.get("vcodec") or "") == "none" for f in fmts)

    def _download_photos(self, ydl, src, entry, info):
        """TikTok photo post: saari tasveerein  <folder>/Photos/  mein."""
        vid = str(info.get("id") or entry["id"])
        if not self.store.settings.get("photos", True):
            self.store.mark_done(src, vid, entry["id"])
            self.log(f"   ⏭ Photo post skipped (photos OFF): {entry['url']}")
            return "photo"
        folder = os.path.join(src["folder"], PHOTOS_DIR)
        os.makedirs(folder, exist_ok=True)
        ie = ydl.get_info_extractor("TikTok")
        user = info.get("uploader") or (re.search(r"@([\w.-]+)", entry["url"]) or [None, "_"])[1]
        page = f"https://www.tiktok.com/@{user}/photo/{vid}"
        data, status = ie._extract_web_data_and_status(page, vid)
        imgs = []
        for im in ((data or {}).get("imagePost") or {}).get("images") or []:
            urls = (im.get("imageURL") or {}).get("urlList") or []
            if urls:
                imgs.append(urls)
        if not imgs:                                     # TikTok ne web data nahi diya: Chrome se page parho
            try:
                item = self._browser_video(page, "", mode="item")
                data = item
                for im in (item.get("imagePost") or {}).get("images") or []:
                    urls = (im.get("imageURL") or {}).get("urlList") or []
                    if urls:
                        imgs.append(urls)
            except Exception as e:
                self.log(f"   ✗ Photo post via Chrome: {str(e)[:120]}")
        if not imgs:
            raise RuntimeError("Photo post: no images found")
        cap = caption_of(info) or ((data or {}).get("desc") or "").strip()
        title = None
        st = self.store.settings
        if st.get("ai_names") and danish_ai.has_key(st) and is_hashtag_only(cap):
            try:
                first = ydl.urlopen(imgs[0][0]).read()
                profile = self.get_profile(src, info) if src.get("id") != "_links_" else ""
                title = danish_ai.make_title(st, cap, first, self._recent_names(src["folder"]),
                                             log=self.log, profile=profile)
            except Exception as e:
                self.log(f"   ⚠ AI name error: {e}")
        base = clean_caption(title, max_tags=0) if title else clean_caption(cap)
        saved = 0
        with self.name_lock:
            if not base:
                base = numbered_name(folder).replace(PHOTOS_DIR, os.path.basename(os.path.normpath(src["folder"])))
            stem = base
            k = 2
            while any(os.path.exists(os.path.join(folder, f"{stem} {i}.jpg")) for i in (1,)) or \
                    os.path.exists(os.path.join(folder, stem + ".jpg")):
                stem = f"{base} ({k})"
                k += 1
            multi = len(imgs) > 1
            for i, urls in enumerate(imgs, 1):
                raw = None
                for u in urls:
                    try:
                        raw = ydl.urlopen(u).read()
                        break
                    except Exception:
                        continue
                if not raw:
                    continue
                out = os.path.join(folder, f"{stem} {i}.jpg" if multi else f"{stem}.jpg")
                if raw[:4] == b"RIFF" or raw[:4] == b"\x00\x00\x00\x1c" or raw[4:8] == b"ftyp":
                    tmp = out + ".src"
                    with open(tmp, "wb") as f:
                        f.write(raw)
                    try:
                        import subprocess
                        subprocess.run([FFMPEG_PATH, "-y", "-loglevel", "error", "-i", tmp, out], capture_output=True,
                                       timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    finally:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    if not os.path.exists(out):
                        continue
                else:
                    with open(out, "wb") as f:
                        f.write(raw)
                saved += 1
            self._recent.setdefault(src["folder"], []).append(stem)
        self.store.mark_done(src, vid, entry["id"])
        self.log(f"   🖼 {stem}  [{saved} photo{'s' if saved != 1 else ''} → {PHOTOS_DIR}]")
        if entry.get("_cb"):
            entry["_cb"]("skipped", f"🖼 Photo post — {saved} photo(s) saved in {PHOTOS_DIR}")
        return "photo"

    @staticmethod
    def _chosen_size(info):
        fmts = info.get("requested_formats") or [info]
        tot = 0
        for f in fmts:
            sz = f.get("filesize") or f.get("filesize_approx")
            if not sz:
                return 0
            tot += sz
        return tot

    def get_profile(self, src, info=None):
        """Creator ki samajh (bio + videos ki tasveerein + naam). Ek baar bana kar yaad rakho."""
        st = self.store.settings
        folder = src["folder"]
        lock = self._plocks.setdefault(src["id"], threading.Lock())
        with lock:
            have = count_videos(folder)
            auto = (st.get("ai_language") or "Auto").startswith("Auto")
            has_lang = bool(danish_ai.profile_language(src.get("ai_profile", "")))
            if src.get("ai_profile") and (src.get("ai_profile_n", 0) >= 3 or have < 3):
                return src["ai_profile"]
            files = sorted((f for f in os.listdir(folder) if os.path.splitext(f)[1].lower() in VIDEO_EXTS),
                           key=lambda f: os.path.getmtime(os.path.join(folder, f)), reverse=True)
            pick = files[:: max(1, len(files) // 4)][:4]
            frames = [danish_ai.grab_frame(os.path.join(folder, f), FFMPEG_PATH) for f in pick]
            frames = [f for f in frames if f]
            caps = [os.path.splitext(f)[0] for f in files[:20]]
            if info is not None and caption_of(info):
                caps.insert(0, caption_of(info))
            handle = (info or {}).get("uploader") or (info or {}).get("channel") or \
                (re.search(r"@([\w.-]+)", src.get("url", "")) or [None, ""])[1]
            bio = src.get("bio") or self._fetch_bio(src.get("url", ""))
            if bio:
                src["bio"] = bio
            self.log(f"   ✨ Studying creator '{handle}' ({len(frames)} videos{', bio' if bio else ''})...")
            prof = danish_ai.build_profile(st, handle, bio, caps, frames, log=self.log)
            if prof:
                src["ai_profile"] = prof
                src["ai_profile_n"] = len(frames)
                self.store.save()
                lang = danish_ai.pick_language(st, prof)
                self.log("   ✨ Creator understood: " + prof.replace("\n", " ")[:140] + f"...  → names in {lang}")
            return prof

    @staticmethod
    def _fetch_bio(url):
        if "tiktok.com/@" not in (url or ""):
            return ""
        try:
            import urllib.request, html
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                         "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
            page = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
            m = re.search(r'"signature":"(.*?)(?<!\\)"', page)
            if m:
                return html.unescape(json.loads('"' + m.group(1) + '"'))[:400]
        except Exception:
            pass
        return ""

    def _hook(self, d):
        if self.stop_event.is_set():
            raise DownloadCancelled("Stopped")

    def set_status(self, src, text):
        self.status[src["id"]] = text
        self.on_change()

    # ---- list videos of a creator (newest first), STREAMING: pehli videos foran milti hain
    @staticmethod
    def _norm_entry(e):
        vurl = e.get("webpage_url") or e.get("url") or ""
        vid = str(e.get("id") or id_from_url(vurl) or "")
        if vurl and not vurl.startswith("http"):
            if "youtube" in (e.get("ie_key") or e.get("extractor_key") or "").lower() or len(vurl) == 11:
                vurl = "https://www.youtube.com/watch?v=" + vurl
            else:
                return None
        return {"id": vid, "url": vurl} if vurl else None

    def _tiktok_secuid_entries(self, sec_uid):
        """yt-dlp ka 'tiktokuser:' rasta pehle hafte mein video na mile to ghalat 'login' error deta hai.
        Yahan wahi list khud mangwate hain, bina us jaanch ke (purane hafte bhi dekhta hai)."""
        o = self.base_opts()
        with yt_dlp.YoutubeDL(o) as ydl:
            ie = ydl.get_info_extractor("TikTokUser")
            for r in ie._entries(sec_uid, None, fail_early=False):
                n = self._norm_entry(r or {})
                if n:
                    yield n

    def iter_entries(self, url, _depth=0):
        if url.startswith("tiktokuser:"):
            try:
                yield from self._tiktok_secuid_entries(url.split(":", 1)[1])
                return
            except TypeError:
                pass                      # yt-dlp ka andaaz badal gaya ho to purana rasta
        o = self.base_opts()
        o.update({"extract_flat": "in_playlist", "noplaylist": False, "lazy_playlist": True})
        with yt_dlp.YoutubeDL(o) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
            if not info:
                return
            t = info.get("_type") or "video"
            if t in ("url", "url_transparent") and _depth < 3 and info.get("url") and info["url"] != url:
                yield from self.iter_entries(info["url"], _depth + 1)
                return
            if t not in ("playlist", "multi_video"):
                yield {"id": str(info.get("id") or id_from_url(url)), "url": info.get("webpage_url") or url}
                return
            ents = info.get("entries") or []
            if hasattr(ents, "getslice"):          # yt-dlp PagedList
                ents = ents.getslice()
            for e in ents:
                if e:
                    n = self._norm_entry(e)
                    if n:
                        yield n

    def list_entries(self, url, limit):
        out = []
        for e in self.iter_entries(url):
            out.append(e)
            if limit and len(out) >= limit:
                break
        return out

    def _open(self, url):
        """Iterator kholo aur pehli video tak pahuncho (error yahin pakda jaye)."""
        it = iter(self.iter_entries(url))
        first = next(it, None)
        if first is None:
            raise EmptyList("empty list")

        def chain():
            if first is not None:
                yield first
            yield from it
        return chain()

    @staticmethod
    def is_done(entry, done):
        return (entry["id"] and entry["id"] in done) or entry["url"] in done or \
               (id_from_url(entry["url"]) in done if id_from_url(entry["url"]) else False)

    def _secuid_from_video(self, link):
        """Video se creator ID (secUid). Website mana kare to TikTok app wala rasta."""
        import random as _r
        base = self.base_opts()
        fast = dict(base)
        fast.pop("impersonate", None)
        app = dict(fast)
        app["extractor_args"] = {"tiktok": {"device_id": [str(_r.randint(7250000000000000000, 7325099899999994577))]}}
        last = None
        for o in (fast, base, app):
            try:
                with yt_dlp.YoutubeDL(o) as ydl:
                    info = ydl.extract_info(link, download=False)
                sid = info.get("channel_id") or ""
                if sid.startswith("MS4w"):
                    return sid
            except Exception as e:
                last = e
        if last:
            raise last
        return ""

    _tikwm_lock = threading.Lock()
    _tikwm_last = [0.0]

    def _tikwm_entries(self, user):
        """Backup list (TikWM, bina login). Newest first, 35 per page, 1 request/second."""
        import urllib.request
        cursor = 0
        seen = set()
        while True:
            q = f"https://www.tikwm.com/api/user/posts?unique_id=@{user}&count=35&cursor={cursor}"
            data = None
            for attempt in range(3):
                with self._tikwm_lock:
                    wait = 1.2 - (time.time() - self._tikwm_last[0])
                    if wait > 0:
                        time.sleep(wait)
                    self._tikwm_last[0] = time.time()
                req = urllib.request.Request(q, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                         "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                                                         "Accept": "application/json, text/plain, */*",
                                                         "Referer": "https://www.tikwm.com/"})
                try:
                    if _cffi is not None:
                        raw = _cffi.get(q, impersonate="chrome", timeout=20,
                                        headers={"Referer": "https://www.tikwm.com/"}).text
                    else:
                        raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        data = {"code": -1, "msg": "not JSON (blocked?): " + raw[:80].replace("\n", " ")}
                except Exception as e:
                    data = {"code": -1, "msg": str(e)}
                if data.get("code") == 0:
                    break
                time.sleep(1.5 * (attempt + 1))
            if not data or data.get("code") != 0:
                raise RuntimeError(f"TikWM: {(data or {}).get('msg', 'no answer')}")
            d = data.get("data") or {}
            for v in d.get("videos") or []:
                vid = str(v.get("video_id") or v.get("aweme_id") or v.get("id") or "")
                if vid and vid not in seen:
                    seen.add(vid)
                    yield {"id": vid, "url": f"https://www.tiktok.com/@{user}/video/{vid}"}
            if not d.get("hasMore") or not d.get("cursor") or str(d.get("cursor")) == str(cursor):
                return
            cursor = d.get("cursor")

    def _timed(self, gen_fn, secs, label):
        """Generator ko alag thread mein chalao; pehli video 'secs' second mein na aaye to chhor do."""
        q = queue.Queue(maxsize=100)
        stop = threading.Event()
        self._list_stop = stop

        def pump():
            try:
                for x in gen_fn():
                    if stop.is_set():
                        return
                    q.put(("item", x))
                q.put(("end", None))
            except Exception as e:
                q.put(("err", e))
        threading.Thread(target=pump, daemon=True).start()
        try:
            kind, val = q.get(timeout=secs)
        except queue.Empty:
            stop.set()
            raise TimeoutError(f"no answer in {secs}s")
        if kind == "err":
            raise val
        if kind == "end":
            raise EmptyList("returned no videos")

        def chain():
            try:
                yield val
                while True:
                    k, v = q.get()
                    if k == "item":
                        yield v
                    elif k == "err":
                        raise v
                    else:
                        return
            finally:
                stop.set()                  # kaam poora: peeche wala thread (browser) band ho jaye
                try:
                    while True:
                        q.get_nowait()
                except queue.Empty:
                    pass
        return chain()

    @staticmethod
    def chrome_user_data():
        return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data")

    @classmethod
    def chrome_profiles(cls):
        """{'Danish00': 'Profile 3', ...} — Chrome ki profiles (naam -> folder)."""
        try:
            with open(os.path.join(cls.chrome_user_data(), "Local State"), "r", encoding="utf-8") as f:
                cache = json.load(f).get("profile", {}).get("info_cache", {})
            return {v.get("name") or k: k for k, v in cache.items()}
        except Exception:
            return {}

    _SKIP = {"Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache", "GrShaderCache",
             "ShaderCache", "Service Worker", "File System", "IndexedDB", "blob_storage", "optimization_guide_model_store",
             "Download Service", "VideoDecodeStats", "WebStorage", "Crashpad", "component_crx_cache", "Extensions",
             "Extension State", "Local Extension Settings"}

    def _sync_chrome_profile(self, name):
        """Asli Chrome profile (login/cookies) ki copy BASE_DIR/chrome_copy mein. (folder_name, user_data_dir)."""
        profs = self.chrome_profiles()
        pdir = profs.get(name) or next((d for n, d in profs.items() if n.lower() == name.lower()), None)
        if not pdir:   # "Danish00" -> "00" jaisi profile (naam ka aakhri hissa)
            cands = [(n, d) for n, d in profs.items() if n and name.lower().endswith(n.lower())]
            if cands:
                n, pdir = max(cands, key=lambda x: len(x[0]))
                self.store.settings["chrome_profile"] = n
                self.store.save()
        if not pdir:
            raise RuntimeError(f"Chrome profile '{name}' not found. Profiles: {', '.join(profs) or 'none'}")
        src_root = self.chrome_user_data()
        dst_root = os.path.join(BASE_DIR, "chrome_copy")
        src, dst = os.path.join(src_root, pdir), os.path.join(dst_root, pdir)
        os.makedirs(dst, exist_ok=True)
        locked = []
        try:
            shutil.copy2(os.path.join(src_root, "Local State"), os.path.join(dst_root, "Local State"))
        except OSError:
            locked.append("Local State")
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in self._SKIP]
            rel = os.path.relpath(root, src)
            out = os.path.join(dst, rel)
            os.makedirs(out, exist_ok=True)
            for fn in files:
                if fn.endswith(("-journal", ".lock", "LOCK")) or fn == "SingletonLock":
                    continue
                try:
                    shutil.copy2(os.path.join(root, fn), os.path.join(out, fn))
                except OSError:
                    if fn in ("Cookies", "Login Data", "Preferences"):
                        locked.append(fn)
        have_cookies = os.path.exists(os.path.join(dst, "Network", "Cookies")) or os.path.exists(os.path.join(dst, "Cookies"))
        if "Cookies" in locked:
            if have_cookies:
                self.log("   ℹ Chrome is open, so I used the last copy of your TikTok login (that's fine).")
            else:
                raise RuntimeError("Chrome is open — CLOSE Chrome completely once, then try again "
                                   "(I need to copy your TikTok login one time).")
        return pdir, dst_root

    TT_COOKIES = os.path.join(BASE_DIR, "tiktok_cookies.txt")

    @staticmethod
    def _write_cookies(cookies, path):
        lines = ["# Netscape HTTP Cookie File"]
        for c in cookies:
            dom = c.get("domain", "")
            if "tiktok" not in dom:
                continue
            exp = int(c.get("expires") or 0)
            lines.append("\t".join([dom, "TRUE" if dom.startswith(".") else "FALSE", c.get("path", "/"),
                                    "TRUE" if c.get("secure") else "FALSE", str(max(exp, 0)), c["name"], c["value"]]))
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def _close_stale_chrome(self, prof):
        """Sirf wo Chrome/Edge band karo jo isi app ke profile folder par chal rahe hon (pichhli dafa ke atke hue)."""
        if os.name != "nt" or not os.path.abspath(prof).lower().startswith(os.path.abspath(BASE_DIR).lower()):
            return
        self.log("   ↻ An old Danish Chrome window was still open — closing it and trying again...")
        p = os.path.abspath(prof).replace("'", "''")
        ps = ("Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'chrome.exe' -or $_.Name -eq 'msedge.exe')"
              f" -and $_.CommandLine -like '*{p}*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}")
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        time.sleep(3)

    def _launch_own(self, pw, show=True):
        prof = os.path.join(BASE_DIR, "browser_profile")
        args = ["--disable-blink-features=AutomationControlled", "--mute-audio", "--window-size=1100,900"]
        if not show:
            args.append("--window-position=-2400,0")
        err = None
        for ch in ("chrome", "msedge"):
            try:
                return pw.chromium.launch_persistent_context(prof, channel=ch, headless=False, args=args, locale="en-US",
                                                             viewport={"width": 1100, "height": 850},
                                                             ignore_default_args=["--enable-automation"])
            except Exception as e:
                err = e
        raise RuntimeError(f"Chrome/Edge could not start: {str(err)[:120]}")

    # ---- TikTok video browser ke zariye (jab yt-dlp ko 403 / IP block mile)
    def _browser_video(self, url, outdir, timeout=180, mode="video"):
        """Ek hi browser-thread saari videos sambhalta hai (Playwright ek thread ka hota hai)."""
        if getattr(self, "_bv_block_until", 0) > time.time():
            raise RuntimeError("Chrome way paused after a TikTok puzzle — will try again later")
        with self.name_lock:
            if not getattr(self, "_bv_thread", None) or not self._bv_thread.is_alive():
                self._bv_q = queue.Queue()
                self._bv_thread = threading.Thread(target=self._bv_loop, daemon=True)
                self._bv_thread.start()
        box = {"ev": threading.Event(), "mode": mode}
        self._bv_q.put((url, outdir, box))
        t0 = time.time()
        while not box["ev"].wait(1):
            if self.stop_event.is_set():
                raise DownloadCancelled()
            if time.time() - t0 > timeout + 150:            # puzzle ka waqt bhi shamil
                raise RuntimeError("browser took too long")
        if box.get("err"):
            raise RuntimeError(box["err"])
        return box["info"]

    def _bv_loop(self):
        from playwright.sync_api import sync_playwright
        show = bool(self.store.settings.get("show_browser", True))
        with sync_playwright() as pw:
            ctx = None
            try:
                if True:
                    # Alag profile: list wala Chrome khula ho to usi profile se dobara kholne par
                    # Chrome us mein khaali (about:blank) tabs khol deta hai
                    prof = os.path.join(BASE_DIR, "browser_dl_profile")
                    args = ["--disable-blink-features=AutomationControlled", "--mute-audio",
                            "--window-size=1100,900", "--window-position=-2400,0"]
                    ctx = None
                    for ch in ("chrome", "msedge"):
                        try:
                            ctx = pw.chromium.launch_persistent_context(prof, channel=ch, headless=False, args=args,
                                                                        locale="en-US",
                                                                        ignore_default_args=["--enable-automation"])
                            break
                        except Exception:
                            pass
                    if ctx is None:
                        raise RuntimeError("Chrome/Edge could not start")
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                self.log("   🌐 TikTok refused the normal way — downloading through Chrome instead (slower).")
                idle = 0
                while idle < 60 and not self.stop_event.is_set():
                    try:
                        url, outdir, box = self._bv_q.get(timeout=1)
                    except queue.Empty:
                        idle += 1
                        continue
                    idle = 0
                    try:
                        box["info"] = self._bv_one(ctx, page, url, outdir, show, box.get("mode", "video"))
                    except Exception as e:
                        box["err"] = f"Chrome way failed too: {str(e)[:150]}"
                    box["ev"].set()
            except Exception as e:
                while True:                                  # jo intezar mein hain unhein jawab do
                    try:
                        _, _, box = self._bv_q.get_nowait()
                        box["err"] = f"Chrome way failed: {str(e)[:150]}"
                        box["ev"].set()
                    except queue.Empty:
                        break
            finally:
                self._bv_thread = None
                try:
                    if ctx:
                        ctx.close()
                except Exception:
                    pass

    def _bv_one(self, ctx, page, url, outdir, show, mode="video"):
        seen, api = [], []
        def on_resp(r):
            try:
                if "video/mp4" in (r.headers.get("content-type") or "") and "tiktok" in r.url:
                    seen.append(r.url)
                elif "/api/item/detail" in r.url or "/api/reflow/item/detail" in r.url:
                    api.append(r)
            except Exception:
                pass
        page.on("response", on_resp)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            if self._captcha_on(page):
                # Download ke waqt puzzle: aapko tang na karo, Chrome wala rasta 10 min band
                self._bv_block_until = time.time() + 600
                raise RuntimeError("TikTok showed a puzzle — Chrome way paused for 10 min (no need to solve it)")
            raw = None
            for _ in range(4):                      # page dheere bane to thora aur ruko
                raw = page.evaluate("""() => { const e = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
                                               return e ? e.textContent : null; }""")
                if (raw and '"itemStruct"' in raw) or seen:
                    break
                page.wait_for_timeout(2500)
        finally:
            try:
                page.remove_listener("response", on_resp)
            except Exception:
                pass
        item = {}
        if raw:
            try:
                d = json.loads(raw)["__DEFAULT_SCOPE__"]["webapp.video-detail"]
                item = (d.get("itemInfo") or {}).get("itemStruct") or {}
                if not item and d.get("statusCode"):
                    raise RuntimeError(f"TikTok says status {d.get('statusCode')} ({d.get('statusMsg') or 'not available'})")
            except (KeyError, ValueError, TypeError):
                item = {}
            if not item:                              # TikTok ne data kisi aur jagah rakha ho: poora JSON dhoondo
                try:
                    item = _find_item(json.loads(raw)) or {}
                except ValueError:
                    pass
        if not item:
            for r in api:                             # page ne khud jo API maangi, us ka jawab
                try:
                    j = r.json()
                    item = (j.get("itemInfo") or {}).get("itemStruct") or _find_item(j) or {}
                    if item:
                        break
                except Exception:
                    pass
        if mode == "item":
            if not (item or {}).get("imagePost"):     # aakhri koshish: page par dikhi tasveerein
                try:
                    srcs = page.evaluate("""() => [...document.querySelectorAll('img')].map(i => i.src)
                                             .filter(s => s && s.includes('photomode'))""")
                    srcs = list(dict.fromkeys(srcs or []))
                    if srcs:
                        item = dict(item or {})
                        item["imagePost"] = {"images": [{"imageURL": {"urlList": [u]}} for u in srcs]}
                except Exception:
                    pass
            if not item:
                raise RuntimeError("TikTok page gave no data")
            return item
        v = item.get("video") or {}
        cap = {"1080p": 1080, "720p": 720, "480p": 480}.get(str(self.store.settings.get("quality") or "1080p").lower(),
                                                               4320)
        cands = []
        for b in v.get("bitrateInfo") or []:
            pa = b.get("PlayAddr") or {}
            w, h = pa.get("Width") or 0, pa.get("Height") or 0
            q = min(w, h) if w and h else h
            for u in pa.get("UrlList") or []:
                cands.append((q <= cap, (b.get("CodecType") or "").startswith("h264"), q, u, w, h))
        cands.sort(key=lambda c: (c[0], c[1], c[2]), reverse=True)
        urls = [(c[3], c[4], c[5]) for c in cands]
        for k in ("playAddr", "downloadAddr"):
            if v.get(k):
                urls.append((v[k], v.get("width"), v.get("height")))
        urls += [(u, None, None) for u in seen]
        if not urls:
            raise RuntimeError("no video found on the page (maybe a photo post, deleted, or login needed)")
        m = re.search(r"/(?:video|photo)/(\d+)", url) or re.search(r"(\d{15,})", url)
        vid = str(item.get("id") or (m.group(1) if m else "video"))
        last = None
        for u, w, h in urls:
            try:
                r = ctx.request.get(u, headers={"Referer": "https://www.tiktok.com/"}, timeout=120000)
                if not r.ok:
                    last = f"HTTP {r.status}"
                    continue
                body = r.body()
                if len(body) < 50000:
                    last = "tiny file"
                    continue
                path = os.path.join(outdir, f"{vid}.mp4")
                with open(path, "wb") as f:
                    f.write(body)
                desc = item.get("desc") or ""
                auth = item.get("author") or {}
                return {"id": vid, "title": desc, "description": desc, "extractor_key": "TikTok",
                        "width": w, "height": h, "uploader": auth.get("uniqueId"),
                        "channel_id": auth.get("secUid"), "_browser": True,
                        "requested_downloads": [{"filepath": path}]}
            except Exception as e:
                last = str(e)[:100]
        raise RuntimeError(f"video file download failed ({last})")

    def tiktok_login(self):
        """Ek dafa ka TikTok login (software ki apni Chrome profile). Login yaad rehta hai."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.log("✗ Browser-mode not installed yet — restart the app once and try again.")
            return False
        self.log("🔐 A Chrome window is opening — log in to TikTok there (QR code with your phone is easiest). "
                 "I'll wait up to 10 minutes.")
        try:
            with sync_playwright() as pw:
                ctx = self._launch_own(pw, show=True)
                try:
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    page.goto("https://www.tiktok.com/login", wait_until="domcontentloaded", timeout=60000)
                    t0 = time.time()
                    while time.time() - t0 < 600:
                        ck = ctx.cookies("https://www.tiktok.com")
                        if any(c["name"] == "sessionid" and c["value"] for c in ck):
                            page.wait_for_timeout(3000)
                            self._write_cookies(ctx.cookies(), self.TT_COOKIES)
                            st = self.store.settings
                            st["cookies_file"] = self.TT_COOKIES
                            st["chrome_profile"] = ""          # ab software ki apni (logged-in) profile
                            st["tiktok_logged_in"] = True
                            self.store.save()
                            self.log("✓ TikTok login saved! All creators will use it from now on.")
                            return True
                        try:
                            page.wait_for_timeout(2000)
                        except Exception:
                            break                                # window band kar di
                    self.log("✗ Login not finished (window closed or 10 minutes passed).")
                    return False
                finally:
                    try:
                        ctx.close()
                    except Exception:
                        pass
        except Exception as e:
            self.log(f"✗ TikTok login: {str(e)[:160]}")
            return False

    _CAPTCHA_SEL = ('[id*="captcha" i], [class*="captcha" i], iframe[src*="captcha" i], '
                    '[class*="secsdk" i], [id*="verify-bar" i]')

    def _captcha_on(self, page):
        try:
            return any(el.is_visible() for el in page.query_selector_all(self._CAPTCHA_SEL)[:20])
        except Exception:
            return False

    def _wait_captcha(self, ctx, page):
        """TikTok ka puzzle: window saamne lao, awaaz/popup do, insaan ke hal karne ka intezar karo."""
        try:
            cdp = ctx.new_cdp_session(page)
            win = cdp.send("Browser.getWindowForTarget")
            cdp.send("Browser.setWindowBounds", {"windowId": win["windowId"], "bounds": {"windowState": "normal"}})
            cdp.send("Browser.setWindowBounds", {"windowId": win["windowId"],
                                                 "bounds": {"left": 120, "top": 80, "width": 1100, "height": 900}})
            page.bring_to_front()
        except Exception:
            pass
        self.log("   🧩 TikTok is showing a puzzle — please solve it in the Chrome window (waiting 2 minutes, "
                 "then I'll skip this creator).")
        self.notify("captcha", "TikTok puzzle — solve it in the Chrome window")
        t0 = time.time()
        while time.time() - t0 < 120:
            if self.stop_event.is_set():
                self.notify("captcha_done", "")
                raise RuntimeError("Stopped.")
            page.wait_for_timeout(2000)
            if not self._captcha_on(page):
                self.log("   ✓ Puzzle solved — continuing.")
                self.notify("captcha_done", "")
                page.wait_for_timeout(2500)
                return
        self.notify("captcha_done", "")
        raise RuntimeError("TikTok puzzle was not solved in 2 minutes — skipped this creator for now.")

    def _browser_entries(self, handle):
        """Asli Chrome/Edge mein profile kholo, scroll karo, video links jama karo (Link Grabber ki tarah).
        Browser ki apni profile (cookies) BASE_DIR/browser_profile mein rehti hai."""
        from playwright.sync_api import sync_playwright
        url = f"https://www.tiktok.com/@{handle}"
        show = bool(self.store.settings.get("show_browser", True))
        prof = os.path.join(BASE_DIR, "browser_profile")
        pname = (self.store.settings.get("chrome_profile") or "").strip()
        pdir = None
        if pname and os.name == "nt":
            pdir, prof = self._sync_chrome_profile(pname)
            self.log(f"   ℹ Using your Chrome profile '{pname}' (with your TikTok login).")
        seen = set()
        with sync_playwright() as pw:
            ctx = None
            err = None
            args = ["--disable-blink-features=AutomationControlled", "--mute-audio", "--window-size=1100,900"]
            if pdir:
                args.append(f"--profile-directory={pdir}")
            if not show:
                args.append("--window-position=-2400,0")
            if self.store.settings.get("tiktok_logged_in") and not pdir:
                show = bool(self.store.settings.get("show_browser", False)) and show
            for attempt in range(2):
                for ch in (("chrome",) if pdir else ("chrome", "msedge")):
                    try:
                        ctx = pw.chromium.launch_persistent_context(prof, channel=ch, headless=False, args=args,
                                                                    locale="en-US",
                                                                    viewport={"width": 1100, "height": 850},
                                                                    ignore_default_args=["--enable-automation"])
                        break
                    except Exception as e:
                        err = e
                if ctx is not None or attempt or "existing browser session" not in str(err):
                    break
                self._close_stale_chrome(prof)              # pichhli dafa ka atka hua app wala Chrome
            if ctx is None:
                raise RuntimeError(f"Chrome/Edge could not start: {str(err)[:120]}")
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                if show:
                    self.log("   ℹ A Chrome window opened. If TikTok shows a captcha or 'Continue', solve it there.")
                idle = 0
                t0 = time.time()
                import random
                while time.time() - t0 < 1500:
                    if self.stop_event.is_set() or getattr(self, "_list_stop", threading.Event()).is_set():
                        return                                                   # Stop / kaam poora: browser band
                    page.wait_for_timeout(int(random.uniform(1800, 3200)))      # insaan jaisa, aahista
                    if self._captcha_on(page):
                        if getattr(self, "_quick_check", False):   # saved list maujood: puzzle ka intezar nahi
                            raise RuntimeError("TikTok showed a puzzle")
                        self._wait_captcha(ctx, page)
                        t0 = time.time() - 5                                     # puzzle ka waqt na gino
                    try:
                        page.keyboard.press("Escape")         # login popup band
                    except Exception:
                        pass
                    hrefs = page.eval_on_selector_all('a[href*="/video/"], a[href*="/photo/"]',
                                                      "els => els.map(e => e.href)")
                    new = 0
                    for h in hrefs:
                        m = re.search(r"/(?:video|photo)/(\d+)", h)
                        if m and m.group(1) not in seen:
                            seen.add(m.group(1))
                            new += 1
                            yield {"id": m.group(1), "url": h.split("?")[0]}
                    if seen:
                        idle = 0 if new else idle + 1
                        if idle >= 20:                          # neeche tak pahunch gaye (~30s kuch naya nahi)
                            return
                    elif time.time() - t0 > (150 if show else 45):
                        self.notify("need_login", "TikTok is asking for a login to show this creator's videos.")
                        raise RuntimeError("TikTok page showed no videos (login / captcha).")
                    try:
                        page.mouse.move(550, 600)
                        page.mouse.wheel(0, 3000)
                        page.evaluate("window.scrollBy(0, Math.max(2500, window.innerHeight * 2))")
                        page.keyboard.press("End")
                    except Exception:
                        pass
            finally:
                try:
                    if not pdir and self.store.settings.get("tiktok_logged_in"):
                        self._write_cookies(ctx.cookies(), self.TT_COOKIES)   # login taaza rakho
                except Exception:
                    pass
                try:
                    ctx.close()
                except Exception:
                    pass

    def _iter_with_fallback(self, src, url):
        """TikTok list ke raste: (1) TikTok profile, (2) TikWM backup (bina login),
        (3) creator ID se TikTok list. Har raste ki waqt ki had; har nateeja log mein."""
        is_tt = "tiktok.com/@" in url.lower()
        if not is_tt:
            return self._open(url)
        user = (re.search(r"tiktok\.com/@([\w.-]+)", url) or [None, ""])[1]
        handles = [user]
        for k in ("start_link", "end_link", "sample_link"):
            m = re.search(r"tiktok\.com/@([\w.-]+)/", src.get(k) or "")
            if m and m.group(1) not in handles and not m.group(1).startswith("MS4w"):
                handles.append(m.group(1))
        if len(handles) > 1:
            self.log(f"   ℹ Your links use @{handles[1]} but the profile link is @{user} — trying both.")

        def via_profile():
            return self._timed(lambda: self.iter_entries(url), 60, "TikTok profile")

        def via_tikwm():
            err = None
            for h in handles:
                try:
                    it = self._timed(lambda h=h: self._tikwm_entries(h), 60, f"TikWM @{h}")
                    if h != user:
                        self.log(f"   ℹ Found the creator as @{h} — consider fixing the profile link.")
                    return it
                except Exception as e:
                    err = e
                    self.log(f"   ✗ TikWM @{h}: {str(e)[:150]}")
            raise err

        def via_secuid():
            sid = src.get("tiktok_secuid")
            if not sid:                                   # saved links mein @MS4w... ho to wahi creator ID hai
                for _k, u in (src.get("link_cache") or [])[:50]:
                    m = re.search(r"tiktok\.com/@(MS4w[^/]+)/", u or "")
                    if m:
                        sid = m.group(1)
                        break
            if not sid:
                links = [src.get("sample_link"), src.get("start_link"), src.get("end_link")]
                for l in [l.strip() for l in links if l and "/video/" in l]:
                    try:
                        sid = self._secuid_from_video(l)
                    except Exception as e:
                        self.log(f"   ✗ Creator ID from video: {str(e)[:120]}")
                        sid = ""
                    if sid:
                        with self.store.lock:
                            src["tiktok_secuid"] = sid
                        self.store.save()
                        break
            if not sid:
                raise EmptyList("no video link to find the creator ID (add Start/Last link)")
            return self._timed(lambda: self.iter_entries("tiktokuser:" + sid), 120, "Creator ID list")

        def via_browser():
            try:
                import playwright  # noqa
            except ImportError:
                raise RuntimeError("browser-mode not installed yet (restart the app)")
            h = handles[-1] if len(handles) > 1 else user
            return self._timed(lambda: self._browser_entries(h), 300, "Browser")

        ways = {"profile": via_profile, "browser": via_browser, "tikwm": via_tikwm, "secuid": via_secuid}
        names = {"profile": "TikTok profile", "browser": "your Chrome/Edge", "tikwm": "TikWM (backup)",
                 "secuid": "creator ID"}
        order = ["profile", "browser", "secuid", "tikwm"]     # TikWM aksar band: sab se aakhir mein
        prefs = [src.get("list_via")]
        if time.time() - float(self.store.settings.get("last_list_at") or 0) < 1800:
            prefs.insert(0, self.store.settings.get("last_list_via"))   # abhi abhi jo chala, wahi sab se pehle
        for pref in reversed([p for p in prefs if p]):
            if pref in order:
                order.remove(pref)
                order.insert(0, pref)
        avoid = src.get("_avoid_way")
        if avoid in order:                          # is dafa doosre raste pehle
            order.remove(avoid)
            order.append(avoid)
        last = None
        for w in order:
            self.set_status(src, f"Fetching list via {names[w]}...")
            try:
                it = ways[w]()
                if w != "profile":
                    self.log(f"   ✓ Got the video list via {names[w]}.")
                src["list_via"] = w
                self.store.settings["last_list_via"] = w
                self.store.settings["last_list_at"] = time.time()
                self.store.save()
                return it
            except Exception as e:
                last = e
                msg = str(e).replace("ERROR: ", "").strip().splitlines()[0][:150] if str(e) else type(e).__name__
                if w != "tikwm":
                    self.log(f"   ✗ {names[w]}: {msg}")
        raise last

    @staticmethod
    def _match(e, link):
        lid = id_from_url(link) or ""
        clean = link.strip().split("?")[0].rstrip("/")
        return bool((lid and (e["id"] == lid or id_from_url(e["url"]) == lid)) or
                    e["url"].split("?")[0].rstrip("/") == clean)

    @staticmethod
    def _find(entries, link):
        lid = id_from_url(link) or ""
        clean = link.strip().split("?")[0].rstrip("/")
        for i, e in enumerate(entries):
            if (lid and e["id"] == lid) or (lid and id_from_url(e["url"]) == lid) or \
               e["url"].split("?")[0].rstrip("/") == clean:
                return i
        return -1

    def _mark_range(self, src, entries):
        """Pehla link (jahan se shuru kiya) se aakhri link (jahan tak pahunche) tak sab 'ho chuki'.
        Pehle link se UPAR wali (nayi) aur aakhri se NEECHE wali baqi rahengi."""
        sl = (src.get("start_link") or "").strip()
        el = (src.get("end_link") or "").strip()
        i = self._find(entries, sl) if sl else 0
        j = self._find(entries, el) if el else i
        if i < 0 or j < 0:
            bad = sl if i < 0 else el
            self.log(f"   ✗ Link not found in this creator's video list: {bad}")
            self.log("     Make sure the link belongs to this creator and the video was not deleted.")
            return False
        if i > j:
            i, j = j, i
        rng = entries[i:j + 1]
        self.store.mark_done(src, *[e["id"] or e["url"] for e in rng])
        self.log(f"   {len(rng)} videos (first link → last link) marked as already downloaded. "
                 f"{i} newer above, {len(entries) - j - 1} older below remaining.")
        return True

    # ---- one video
    def _tt_wait(self):
        """TikTok ne roka ho (403) to sab TikTok downloads saath ruk jayein."""
        while not self.stop_event.is_set():
            left = getattr(self, "_tt_until", 0) - time.time()
            if left <= 0:
                return
            time.sleep(min(left, 2))

    def _tt_blocked(self):
        with self.name_lock:
            now = time.time()
            if getattr(self, "_tt_until", 0) > now:
                return
            n = getattr(self, "_tt_hits", 0) + 1
            self._tt_hits = n
            secs = min(60 * n, 300)                      # 1, 2, 3 ... max 5 minute
            self._tt_until = now + secs
        self.log(f"   ⏸ TikTok is refusing requests (403) — pausing TikTok downloads for {secs // 60} min, "
                 f"then retrying the same videos...")

    def download_one(self, src, entry, prog=None):
        tiktok = "tiktok" in entry.get("url", "").lower()
        if tiktok and "/@MS4w" in entry.get("url", ""):
            # secUid wala link TikTok page par nahi khulta - creator ka @naam lagao
            m = re.search(r"tiktok\.com/@([^/?#]+)", src.get("url") or "")
            handle = m.group(1) if m and not m.group(1).startswith("MS4w") else "i"
            entry["url"] = re.sub(r"/@MS4w[^/]+/", f"/@{handle}/", entry["url"])
        res = False
        for attempt in range(3):
            if tiktok:
                self._tt_wait()
            if self.stop_event.is_set():
                break
            giving_up = getattr(self, "_tt_hits", 0) >= 4    # ~10 min ruk kar bhi mana -> is dafa chhor do
            entry["_quiet403"] = tiktok and attempt < 2 and not giving_up
            entry.pop("_err", None)
            res = self._download_one(src, entry)
            err = entry.get("_err") or ""
            if res or not (tiktok and ("403" in err or "Forbidden" in err)) or attempt == 2 or giving_up:
                if res and tiktok:
                    self._tt_hits = 0
                break
            self._tt_blocked()
        entry.pop("_quiet403", None)
        if res == "photo":
            if prog is not None:
                with prog["lock"]:
                    prog["finished"] += 1
                    prog["photos"] = prog.get("photos", 0) + 1
            return False
        ok = res
        if prog is not None:
            with prog["lock"]:
                prog["finished"] += 1
                prog["ok"] += int(ok)
                k, tot = prog["ok"], prog["submitted"]
                active = prog["submitted"] - prog["finished"]
            if ok:
                self.log(f"     ↳ {k}/{prog['need']} downloaded")
            if src.get("id") != "_links_":
                self.set_status(src, f"⬇ {k}/{prog['need']} downloaded • {active} active")
        return ok

    def _download_one(self, src, entry):
        if self.stop_event.is_set():
            return False
        folder = src["folder"]
        temp = os.path.join(folder, TEMP_DIR_NAME)
        os.makedirs(temp, exist_ok=True)
        t0 = time.time()
        try:
            max_mb = float(self.store.settings.get("max_mb") or 0)
            opts = self.download_opts(temp)
            if max_mb > 0:
                opts["max_filesize"] = int(max_mb * 1048576)
            cb = entry.get("_cb")
            if not cb and getattr(self, "item_factory", None):
                try:
                    cb = self.item_factory(src, entry)          # Downloads screen par line
                    entry["_cb"] = cb
                except Exception:
                    cb = None
            if cb:                                         # screen par % / MB / speed dikhane ke liye
                opts["progress_hooks"] = list(opts["progress_hooks"]) + [lambda d: cb("progress", d)]
            if "tiktok" not in entry["url"].lower():
                opts.pop("impersonate", None)              # browser-mode sirf TikTok ke liye (YouTube dheema hota hai)
            fast = dict(opts)
            fast.pop("impersonate", None)                  # pehle tez tareeqa (browser-mode TikTok ko dheema karta hai)
            fast.pop("cookiefile", None)
            fast["_v"] = "fast"
            variants = [fast]
            if opts.get("impersonate"):
                slow = dict(opts)
                slow.pop("cookiefile", None)
                slow["_v"] = "browser-mode"
                variants.append(slow)                      # TikTok mana kare to browser-mode
            site = "tiktok" if "tiktok" in entry["url"].lower() else "other"
            ycl = getattr(self, "_yt_client", None)
            if ycl and "youtu" in entry["url"].lower():   # jo YouTube client pichhli dafa chala, wahi pehle
                yv = dict(fast)
                yv.update({"_yt": ycl, "_v": "yt-" + ycl, "extractor_args": {"youtube": {"player_client": [ycl]}}})
                variants.insert(0, yv)
            best = getattr(self, "_best_v", {}).get(site)   # jo tareeqa pichhli dafa chala, wahi pehle (waqt bachao)
            st = getattr(self, "_vstat", {}).get(site, {})
            if site == "tiktok" and st:
                # sab se tez tareeqa pehle (har 8vi video par doosra bhi aazma lo, shayad woh ab tez ho)
                self._vn = getattr(self, "_vn", 0) + 1
                ranked = sorted(("fast", "browser-mode", "app"), key=lambda v: st.get(v, 4.0))
                untried = [v for v in ranked if v not in st]
                best = (untried[0] if untried else ranked[1]) if self._vn % 8 == 0 else ranked[0]
            if best == "app":
                import random as _r
                a = dict(fast)
                a.update({"_v": "app", "_app": True,
                          "extractor_args": {"tiktok": {"device_id": [str(_r.randint(7250000000000000000,
                                                                                     7325099899999994577))]}}})
                variants.insert(0, a)
            elif best:
                variants.sort(key=lambda v: v.get("_v") != best)
            info = None
            for vi, vopts in enumerate(variants):
                try:
                    with yt_dlp.YoutubeDL(vopts) as ydl:
                        if "/photo/" in entry["url"]:       # yt-dlp photo link nahi pehchanta: seedha tasveerein
                            pid = re.search(r"/photo/(\d+)", entry["url"]).group(1)
                            if cb:
                                cb("info", {"title": "Photo post", "id": pid})
                            return self._download_photos(ydl, src, entry, {"id": pid})
                        t_i = time.time()
                        info = ydl.extract_info(entry["url"], download=False)
                        info_secs = time.time() - t_i
                        if cb:
                            cb("info", info)
                        if self._is_photo_post(info, entry["url"]):
                            return self._download_photos(ydl, src, entry, info)
                        size = self._chosen_size(info)
                        if max_mb > 0 and size and size > max_mb * 1048576:
                            self.store.mark_done(src, str(info.get("id") or entry["id"]), entry["id"])
                            self.log(f"   ⏭ Skipped (too big: {size / 1048576:.0f} MB > {max_mb:.0f} MB): {entry['url']}")
                            if cb:
                                cb("skipped", f"Skipped — too big ({size / 1048576:.0f} MB > {max_mb:.0f} MB)")
                            return False
                        mq = int(self.store.settings.get("min_q", 720) or 0)
                        if mq and src.get("id") != "_links_":
                            tops = [min(f.get("width") or 0, f.get("height") or 0) or (f.get("height") or 0)
                                    for f in info.get("formats") or [] if (f.get("vcodec") or "") != "none"]
                            top = max(tops or [0])
                            if 0 < top < mq:             # TikTok par is video ki 720p/1080p hai hi nahi
                                self.store.mark_done(src, str(info.get("id") or entry["id"]), entry["id"])
                                self.log(f"   ⏭ Skipped (only {top}p, low quality): {entry['url']}")
                                if cb:
                                    cb("skipped", f"Skipped — only {top}p (low quality)")
                                return False
                        info = ydl.process_ie_result(info, download=True)
                    break
                except DownloadCancelled:
                    raise
                except Exception as e:
                    if "not a bot" in str(e) and "youtu" in entry["url"].lower() and not vopts.get("_yt"):
                        # YouTube ne bot samjha: YouTube ke doosre "client" try karo (TV, mobile, Safari)
                        for cl in ("tv", "mweb", "web_safari", "tv_simply"):
                            yv = dict(fast)
                            yv.update({"_yt": cl, "_v": "yt-" + cl,
                                       "extractor_args": {"youtube": {"player_client": [cl]}}})
                            variants.append(yv)
                        continue
                    if ("Log in for access" in str(e) or "not be comfortable" in str(e)) and \
                            not os.path.exists(self.TT_COOKIES):
                        self.notify("need_login", "Some TikTok videos are 18+/sensitive and need a TikTok login.")
                    if ("Log in for access" in str(e) or "not be comfortable" in str(e)) and \
                            not vopts.get("_login") and os.path.exists(self.TT_COOKIES):
                        lg = dict(fast)                      # 18+/sensitive post: TikTok Login wali cookies se
                        lg.update({"_login": True, "_v": "login", "cookiefile": self.TT_COOKIES})
                        variants.append(lg)
                        continue
                    if vopts.get("_v") in ("fast", "browser-mode", "app"):
                        _vs = getattr(self, "_vstat", {})
                        self._vstat = _vs
                        _d = _vs.setdefault("tiktok" if "tiktok" in entry["url"].lower() else "other", {})
                        _d[vopts["_v"]] = (_d.get(vopts["_v"]) or 4.0) + 20     # fail: is tareeqe ko peeche karo
                    tt403 = "tiktok" in entry["url"].lower() and ("403" in str(e) or "Forbidden" in str(e))
                    blocked = "IP address is blocked" in str(e) or "status code 10204" in str(e)
                    if tt403 and vi < len(variants) - 1:
                        continue
                    if (tt403 or blocked) and not vopts.get("_app"):   # TikTok mobile-app wala rasta
                        import random as _r
                        app = dict(fast)
                        app["_app"] = True
                        app["_v"] = "app"
                        app["extractor_args"] = {"tiktok": {"device_id": [str(_r.randint(7250000000000000000,
                                                                                     7325099899999994577))]}}
                        variants.append(app)
                        continue
                    if tt403 or blocked:                     # aakhri rasta: asli Chrome se video
                        try:
                            info = self._browser_video(entry["url"], temp)
                        except DownloadCancelled:
                            raise
                        except Exception as be:
                            self.log(f"   ✗ {entry['url']} — {be}")
                            if blocked:
                                raise RuntimeError("TikTok blocks this video for your country/IP (website, app "
                                                   "and Chrome) — connect a VPN (e.g. USA) and paste again")
                            raise e
                        if cb:
                            cb("info", info)
                        fp = info["requested_downloads"][0]["filepath"]
                        if max_mb > 0 and os.path.getsize(fp) > max_mb * 1048576:
                            mb = os.path.getsize(fp) / 1048576
                            os.remove(fp)
                            self.store.mark_done(src, str(info.get("id") or entry["id"]), entry["id"])
                            self.log(f"   ⏭ Skipped (too big: {mb:.0f} MB > {max_mb:.0f} MB): {entry['url']}")
                            if cb:
                                cb("skipped", f"Skipped — too big ({mb:.0f} MB > {max_mb:.0f} MB)")
                            return False
                        break
                    if vi < len(variants) - 1 and not isinstance(e, DownloadCancelled) and \
                            "Requested format" not in str(e):
                        continue
                    if "Requested format is not available" in str(e) and not vopts.get("_fb"):
                        fb = dict(vopts)
                        fb.update({"format": "bv*+ba/b/best", "_fb": True})
                        fb.pop("format_sort", None)
                        variants.append(fb)                  # koi bhi chalne wala format
                        continue
                    raise
            vid = str(info.get("id") or entry["id"])
            path = None
            for rd in info.get("requested_downloads") or []:
                if rd.get("filepath") and os.path.exists(rd["filepath"]):
                    path = rd["filepath"]
            if not path:
                for fn in os.listdir(temp):
                    if fn.startswith(vid + ".") and os.path.splitext(fn)[1].lower() in VIDEO_EXTS:
                        path = os.path.join(temp, fn)
            if not path:
                if max_mb > 0:
                    self.store.mark_done(src, vid, entry["id"])
                    self.log(f"   ⏭ Skipped (bigger than {max_mb:.0f} MB or not a video): {entry['url']}")
                    if cb:
                        cb("skipped", f"Skipped — bigger than {max_mb:.0f} MB or not a video")
                    return False
                raise RuntimeError("Output file not found (maybe a photo post, not a video)")
            mq = int(self.store.settings.get("min_q", 720) or 0)
            if mq and src.get("id") != "_links_":
                qv = video_quality(path)
                if 0 < qv < mq:                            # low quality (576p) folder mein nahi aayegi
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                    self.store.mark_done(src, vid, entry["id"], id_from_url(entry["url"]))
                    self.log(f"   ⏭ Skipped (only {qv}p, low quality): {entry['url']}")
                    if cb:
                        cb("skipped", f"Skipped — only {qv}p (low quality)")
                    return False
            dl_secs = time.time() - t0
            ext = os.path.splitext(path)[1].lower()
            cap = caption_of(info)
            title = None
            st = self.store.settings
            dup = bool(cap) and not is_hashtag_only(cap) and name_taken(folder, clean_caption(cap))
            if st.get("ai_names") and danish_ai.has_key(st) and (is_hashtag_only(cap) or dup):
                try:
                    if dup:
                        self.log("   ✨ Same name already in folder — making a different name with AI...")
                    frame = danish_ai.grab_frame(path, FFMPEG_PATH)
                    profile = self.get_profile(src, info) if src.get("id") != "_links_" else ""
                    avoid = self._recent_names(folder)
                    title = danish_ai.make_title(st, cap, frame, avoid, log=self.log, profile=profile)
                except Exception as e:
                    self.log(f"   ⚠ AI name error: {e}")
            with self.name_lock:
                name = clean_caption(title, max_tags=0) if title else clean_caption(cap)
                if not name:
                    name = numbered_name(folder)
                final = unique_path(folder, name, ext)
            if st.get("h264", True) and ext.lower() in (".mp4", ".mov", ".mkv", ".webm") and needs_h264(path):
                try:                                        # sirf H.265 mili: H.264 bana do (LDPlayer mein chale)
                    t0 = time.time()
                    to_h264(path)
                    self.log(f"   🎞 Converted to H.264 ({time.time() - t0:.0f}s) so it plays everywhere.")
                except Exception as e:
                    self.log(f"   ⚠ H.264 convert failed: {e}")
            with self.name_lock:
                final = unique_path(folder, name, ext)
                shutil.move(path, final)
                self._recent.setdefault(folder, []).append(os.path.splitext(os.path.basename(final))[0])
            if title and src.get("id") != "_links_":
                with self.store.lock:
                    src.setdefault("ai_renamed", []).append(os.path.basename(final))
            if src.get("id") != "_links_":
                self._touched = getattr(self, "_touched", set())
                self._touched.add(src["id"])
            self.store.mark_done(src, vid, entry["id"], id_from_url(entry["url"]))
            cid = str(info.get("channel_id") or "")
            if src.get("id") != "_links_" and cid.startswith("MS4w") and not src.get("tiktok_secuid"):
                src["tiktok_secuid"] = cid
                self.store.save()
            w, h = info.get("width"), info.get("height")
            q = min(w, h) if w and h else h
            mb = os.path.getsize(final) / 1048576
            spd = mb / dl_secs if dl_secs > 0 else 0
            try:
                info_part = f"info {info_secs:.0f}s + " if not info.get("_browser") else "via Chrome, "
                if vopts.get("_yt"):
                    self._yt_client = vopts["_yt"]
                    info_part = f"YouTube {vopts['_yt']}, "
                if vopts.get("_v") and vopts["_v"] != "login" and not vopts.get("_yt") and not info.get("_browser"):
                    self._best_v = getattr(self, "_best_v", {})
                    self._best_v[site] = vopts["_v"]
                    vs = getattr(self, "_vstat", {}).setdefault(site, {})
                    self._vstat = getattr(self, "_vstat", {}) or {site: vs}
                    self._vstat[site] = vs
                    old_t = vs.get(vopts["_v"])
                    vs[vopts["_v"]] = info_secs if old_t is None else old_t * 0.6 + info_secs * 0.4
                    if vopts["_v"] != "fast":
                        info_part = f"{vopts['_v']}, " + info_part
            except NameError:
                info_part = ""
            meta = (f"{q}p, " if q else "") + f"{mb:.1f} MB, {info_part}total {dl_secs:.0f}s" + (", AI name" if title else "")
            self.log(f"   ✓ {os.path.basename(final)}  [{meta}]")
            if cb:
                cb("done", {"path": final, "mb": mb, "q": q, "secs": dl_secs})
            return True
        except DownloadCancelled:
            return False
        except Exception as e:
            msg = str(e).replace("ERROR: ", "").strip().splitlines()[0][:160]
            entry["_err"] = msg
            if entry.get("_quiet403") and "tiktok" in entry["url"].lower() and ("403" in msg or "Forbidden" in msg):
                return False                               # wrapper thori der ruk kar dobara koshish karega
            if entry.get("_cb"):
                entry["_cb"]("error", msg)
            key = entry["id"] or entry["url"]
            with self.store.lock:
                fc = src.setdefault("fail_counts", {})
                if not any(c in msg for c in ("403", "429", "Forbidden", "timed out")):
                    fc[key] = fc.get(key, 0) + 1
                gave_up = fc.get(key, 0) >= MAX_FAILS
            if gave_up:
                self.store.mark_done(src, key)
                self.log(f"   ✗ {entry['url']} — failed {MAX_FAILS} times, skipped. ({msg})")
            else:
                self.store.save()
                self.log(f"   ✗ {entry['url']} — {msg}")
            return False

    def _clean_temp(self, folder):
        t = os.path.join(folder, TEMP_DIR_NAME)
        if os.path.isdir(t):
            shutil.rmtree(t, ignore_errors=True)

    # ---- one creator/folder
    @staticmethod
    def _recording(it, rec):
        for e in it:
            rec.append([str(e.get("id") or e["url"]), e["url"]])
            yield e

    def _cached_iter(self, src, live, name):
        """Saved list hai: browser sirf upar dekhe (nayi videos), lamba scroll nahi."""
        cache = src.get("link_cache") or []
        known = {c[0] for c in cache}
        new, streak, n = [], 0, 0
        if not getattr(self, "_skip_new_now", False):
            self.log(f"   📋 Using saved list of {len(cache)} videos — checking only for NEW uploads...")
        try:
            for e in live:
                n += 1
                k = str(e.get("id") or e["url"])
                if k in known:
                    streak += 1
                    if streak >= 6:
                        break
                    continue
                streak = 0
                new.append([k, e["url"]])
                known.add(k)
                if n >= 400:
                    break
        except Exception as ex:
            self.log(f"   ⚠ New-video check stopped: {str(ex)[:120]} — using saved list.")
        finally:
            self._quick_check = False
            try:
                live.close()
            except Exception:
                pass
        if new:
            src["link_cache"] = new + cache
            self.store.save()
            self.log(f"   ✓ {len(new)} new upload(s) found.")
        for k, u in list(src["link_cache"]):
            yield {"id": k, "url": u}

    def check_source(self, src, force=False, _round=0, cap_days=None):
        folder = src["folder"]
        name = os.path.basename(os.path.normpath(folder))
        os.makedirs(folder, exist_ok=True)
        self._clean_temp(folder)
        per_day = max(int(src.get("per_day") or 1), 1)
        days = max(int(src.get("stock_days") or 1), 1)
        if cap_days:
            days = min(days, cap_days)                  # pehla daur: sab folders mein pehle X din
        target = per_day * days
        threshold = per_day * max(int(src.get("refill_days") or 0), 0)
        have = count_videos(folder)
        src["last_check"] = now_str()

        if not force and have > threshold:
            src["last_result"] = f"Stock OK ({have}/{target})"
            self.set_status(src, src["last_result"])
            self.store.save()
            return 0
        need = target - have
        if need <= 0:
            src["last_result"] = f"Folder full ({have}/{target})"
            self.set_status(src, src["last_result"])
            self.store.save()
            return 0

        self.log(f"▶ {name}: {have} videos in folder, target {target} → need {need}")
        self.set_status(src, "Fetching video list...")
        url = normalize_source_url(src["url"])
        has_cache = bool(src.get("cache_full") and src.get("link_cache"))
        recent = time.time() - float(src.get("new_checked_at") or 0) < NEW_CHECK_EVERY
        skip_new = has_cache and (getattr(self, "_links_only", False) or recent) and _round == 0
        self._quick_check = has_cache
        self._skip_new_now = skip_new
        if skip_new:
            # Links pehle se hain: TikTok/YouTube se poochay bina seedha download (tez)
            why = "Fill Selected" if getattr(self, "_links_only", False) else "checked less than a day ago"
            self.log(f"   ⚡ Using saved links — new-upload check skipped ({why}).")
            it = iter(())
            err0 = None
        else:
            try:
                it = self._iter_with_fallback(src, url)
                src["new_checked_at"] = time.time()
                err0 = None
            except Exception as e:
                if has_cache:                     # TikTok ne roka: chup chaap saved links se download
                    self.log(f"   ⚠ TikTok refused the new-video check ({str(e)[:80]}) — using saved links.")
                    it = iter(())
                else:
                    it = None
                err0 = e
        if skip_new:
            self._quick_check = False
        if not has_cache or err0 is not None:
            self._quick_check = False
        if it is None:
            e = err0
            msg = str(e).replace("ERROR: ", "").strip().splitlines()[0][:200]
            self.log(f"   ✗ Could not get creator's video list: {msg}")
            low = msg.lower()
            has_link = any("/video/" in (src.get(k) or "") for k in ("sample_link", "start_link", "end_link"))
            if "tiktok" in url.lower() and ("private" in low or "log in" in low or "login" in low):
                self.log("   ℹ TikTok wants a LOGIN to show this creator's videos. Fix: open Firefox, log in to "
                         "TikTok, then set Cookies = firefox below (or load a cookies.txt). Then try again.")
            elif "tiktok" in url.lower() and not has_link:
                self.log("   ℹ Fix: Edit this creator and paste any one video link of this creator "
                         "(Start Link, Last Link or 'Any Video Link').")
            if "instagram" in url.lower():
                self.log("   ℹ yt-dlp currently cannot list full Instagram profiles. "
                         "Use 'Download from Links' for Instagram reels.")
            src["last_result"] = "Error — see log"
            self.set_status(src, src["last_result"])
            self.store.save()
            return 0

        # --- pehli baar: Start/Last link (ya 'upar se N') wali videos ko 'ho chuki' mark karna,
        #     list aate aate hi (poori list ka intezar nahi)
        init = not src.get("initialized")
        sl = (src.get("start_link") or "").strip() if init else ""
        el = (src.get("end_link") or "").strip() if init else ""
        links = [l for l in (sl, el) if l]
        skip_top = int(src.get("skip_top") or 0) if init and not links else 0
        zone = bool(el and not sl)          # sirf Last link: upar se us tak sab ho chuki
        found = set()
        to_mark = []
        if init and not links and not skip_top:
            src["initialized"] = True
            self.store.save()
            init = False

        cached = bool(src.get("cache_full") and src.get("link_cache"))
        rec = None
        if cached:
            it = self._cached_iter(src, it, name)       # sirf upar nayi videos dekho, baqi saved list se
        elif cap_days:
            pass                                        # jaldi wala daur: poori list baad mein
        else:
            rec = []
            it = self._recording(it, rec)               # pehli dafa: poori list yaad kar lo
        done = set(src.get("done_ids", []))
        par = max(1, min(int(self.store.settings.get("parallel") or 4), 16))
        if "tiktok" not in (src.get("url") or "").lower():
            par = max(par, 6)                           # YouTube waghaira itni jaldi nahi rokte: zyada ek saath
        prog = {"lock": threading.Lock(), "submitted": 0, "finished": 0, "ok": 0, "need": need}
        keys = set()
        futs = []
        scanned = 0
        list_err = None
        self.log(f"   Downloads start as soon as videos are found ({par} at a time)...")
        ex = ThreadPoolExecutor(max_workers=par)
        try:
            for e in it:
                if self.stop_event.is_set():
                    break
                scanned += 1
                key = e["id"] or e["url"]
                if init:
                    hit = [l for l in links if l not in found and self._match(e, l)]
                    if hit:
                        found.update(hit)
                        to_mark.append(key)
                        zone = (len(links) == 2 and len(found) == 1)
                        if len(found) == len(links):
                            self.store.mark_done(src, *to_mark)
                            to_mark = []
                            src["initialized"] = True
                            self.store.save()
                            init = False
                            self.log(f"   ✓ Found your link(s) after {scanned} videos — older videos continue from here.")
                        continue
                    if zone or (skip_top and scanned <= skip_top):
                        to_mark.append(key)
                        if skip_top and scanned == skip_top:
                            self.store.mark_done(src, *to_mark)
                            to_mark = []
                            src["initialized"] = True
                            self.store.save()
                            init = False
                            self.log(f"   Top {skip_top} videos marked as already downloaded.")
                        continue
                if self.is_done(e, done) or key in keys:
                    continue
                if prog["submitted"] >= need:
                    break
                keys.add(key)
                with prog["lock"]:
                    prog["submitted"] += 1
                futs.append(ex.submit(self.download_one, src, e, prog))
                if prog["submitted"] >= need:
                    break
                if scanned % 15 == 0:
                    self.set_status(src, f"⬇ {prog['ok']}/{need} downloaded • scanned {scanned}")
        except Exception as e:
            list_err = str(e).replace("ERROR: ", "").strip().splitlines()[0][:200]
        if rec is not None and not list_err and not self.stop_event.is_set():
            # downloads chalte rahein, saath saath baqi list bhi ek dafa save kar lo
            if prog["submitted"] >= need:
                self.log(f"   📋 Saving {name}'s full video list once (next time no long scrolling)...")
            try:
                for e in it:
                    if self.stop_event.is_set() or len(rec) > 6000:
                        break
                    if init:
                        hit = [l for l in links if l not in found and self._match(e, l)]
                        if hit or zone:
                            found.update(hit)
                            to_mark.append(e["id"] or e["url"])
                            zone = (len(links) == 2 and len(found) == 1)
                            if len(found) == len(links):
                                init = False
                                src["initialized"] = True
            except Exception as e:
                list_err = str(e).replace("ERROR: ", "").strip().splitlines()[0][:200]
            if not list_err and not self.stop_event.is_set() and rec:
                src["link_cache"] = rec
                src["cache_full"] = True
                self.store.save()
                self.log(f"   📋 {name}: {len(rec)} video links saved.")
        if to_mark:
            self.store.mark_done(src, *to_mark)
        if init and links and len(found) < len(links) and prog["submitted"] < need:   # poori list dekhi, phir bhi nahi mila
            missing = [l for l in links if l not in found]
            self.log(f"   ✗ Link not found in this creator's list: {missing[0]}")
            self.log("     Check the link belongs to this creator (and wasn't deleted). Newer videos were still downloaded.")
        if list_err:
            self.log(f"   ⚠ Video list stopped early: {list_err}")
        if not futs and need > 0 and _round == 0 and (cached or rec is not None) and \
                not self.stop_event.is_set() and (src.get("link_cache") or rec) and \
                ((init and links and len(found) < len(links)) or
                 time.time() - float(src.get("rescan_at") or 0) > 3 * 86400):
            src["rescan_at"] = time.time()
            # Saved/mili hui list ki sab videos ho chuki - list adhoori ho sakti hai: doosre raste se poori list
            ex.shutdown(wait=True)
            self.log("   🔄 All videos in this list are already downloaded — the list may be incomplete. "
                     "Getting the full list another way...")
            src["cache_full"] = False
            src["_avoid_way"] = src.get("list_via")
            self.store.save()
            try:
                return self.check_source(src, force=True, _round=1, cap_days=cap_days)
            finally:
                src.pop("_avoid_way", None)
        if not futs:
            ex.shutdown(wait=True)
            if scanned == 0 and not list_err:
                self.log("   ⚠ TikTok returned an empty list for this creator. If the profile is public, try again later "
                         "or set Cookies = firefox (logged in to TikTok).")
            src["last_result"] = f"No new videos ({have}/{target})"
            self.log("   No videos left that haven't been downloaded already.")
            self.set_status(src, src["last_result"])
            self.store.save()
            return 0
        self.log(f"   List done ({scanned} scanned) — {len(futs)} videos queued, finishing downloads...")
        ex.shutdown(wait=True)
        ok = prog["ok"]
        self._clean_temp(folder)
        src["last_result"] = f"✓ {ok} new videos ({count_videos(folder)}/{target})"
        if self.stop_event.is_set():
            src["last_result"] += " — stopped"
        self.set_status(src, src["last_result"])
        self.store.save()
        ph = prog.get("photos", 0)
        self.log(f"■ {name}: {ok} videos downloaded" + (f", {ph} photo posts saved in {PHOTOS_DIR}." if ph else "."))
        if ph and _round < 3 and not self.stop_event.is_set() and count_videos(folder) < target:
            self.log("   Photo posts used some slots — getting more videos to fill the folder...")
            return ok + self.check_source(src, force=True, _round=_round + 1, cap_days=cap_days)
        return ok

    # ---- paste links mode
    def download_links(self, links, folder):
        src = {"id": "_links_", "folder": folder, "url": "", "done_ids": [], "fail_counts": {}}
        os.makedirs(folder, exist_ok=True)
        par = max(1, min(int(self.store.settings.get("parallel") or 4), 16))
        entries = [{"id": id_from_url(l), "url": l} for l in links]
        self.log(f"▶ Downloading {len(entries)} links → {folder}")
        ok = 0
        with ThreadPoolExecutor(max_workers=par) as ex:
            for f in as_completed([ex.submit(self.download_one, src, e) for e in entries]):
                ok += bool(f.result())
        self._clean_temp(folder)
        self.log(f"■ Links: {ok}/{len(entries)} videos downloaded.")
        return ok

    # ---- pehle se padi videos ke naam AI se badalna
    def fix_videos(self, srcs):
        """Folders ki purani H.265 / 10-bit videos ko H.264 mein badlo (LDPlayer mein 00:00 wala masla).
        Saare folders ki videos ek saath ek hi qataar mein - jitna PC sambhal sake utni ek waqt mein."""
        from concurrent.futures import ThreadPoolExecutor
        self.running = True
        self.current_job = None                      # rukne ke baad koi purana kaam khud dobara na chale
        self.stop_event.clear()
        self.on_change()
        try:
            jobs, per_page = [], []
            for src in srcs:
                folder = src["folder"]
                name = os.path.basename(os.path.normpath(folder))
                try:
                    files = [f for f in sorted(os.listdir(folder)) if os.path.splitext(f)[1].lower() in VIDEO_EXTS]
                except OSError:
                    continue
                with ThreadPoolExecutor(max_workers=12) as ex:   # check bhi ek saath (tez)
                    flags = list(ex.map(lambda f: needs_h264(os.path.join(folder, f)), files))
                bad = [os.path.join(folder, f) for f, b in zip(files, flags) if b]
                bad.sort(key=lambda x: os.path.getmtime(x))    # purani pehle (jo pehle upload hongi)
                self.log(f"🎞 {name}: {len(files)} videos checked — {len(bad)} need converting.")
                per_page.append(bad)
                if self.stop_event.is_set():
                    break
            # Bari bari: har page ki 1st video, phir har page ki 2nd... -> har page jaldi upload ke qabil
            i = 0
            while any(i < len(b) for b in per_page):
                jobs += [b[i] for b in per_page if i < len(b)]
                i += 1
            if not jobs:
                self.log("■ Fix videos: nothing to convert — all videos already play in LDPlayer.")
                return
            enc = best_h264_encoder()
            cores = os.cpu_count() or 2
            gpu_n = 8 if enc != "libx264" else 0          # graphics card (aam card 8 tak) + CPU dono ek saath
            cpu_n = max(4, min(48, cores * 2))             # taqatwar PC (i9, 24 threads) par 48 tak ek saath
            workers = gpu_n + cpu_n
            gpu_sem = threading.Semaphore(gpu_n) if gpu_n else None
            self.log(f"⚙ Converting {len(jobs)} videos — {workers} at a time"
                     + (f" ({gpu_n} on graphics card {enc} + {cpu_n} on CPU)" if gpu_n else " on CPU") + "...")
            lk = threading.Lock()
            cnt = [0, 0]
            t_all = time.time()

            def conv(path):
                if self.stop_event.is_set():
                    return
                t0 = time.time()
                use_gpu = bool(gpu_sem) and gpu_sem.acquire(blocking=False)
                try:
                    to_h264(path, enc=enc if use_gpu else "libx264")
                    with lk:
                        cnt[0] += 1
                        self.log(f"   ✓ ({cnt[0]}/{len(jobs)}) {os.path.basename(path)}  [{time.time() - t0:.0f}s]")
                except Exception as e:
                    with lk:
                        cnt[1] += 1
                    self.log(f"   ✗ {os.path.basename(path)}: {e}")
                finally:
                    if use_gpu:
                        gpu_sem.release()
            with ThreadPoolExecutor(max_workers=workers) as ex:
                list(ex.map(conv, jobs))
            self.log(f"■ Fix videos done: {cnt[0]}/{len(jobs)} converted in {(time.time() - t_all) / 60:.1f} min. "
                     "They now play in LDPlayer.")
        finally:
            self.running = False
            self.on_change()

    def move_low_quality(self, srcs, min_q=720):
        """Kam quality (720p se neeche) wali videos '_low_quality' folder mein (delete nahi) -
        phir Fill unki jagah nayi videos poori quality (1080p) mein laata hai."""
        from concurrent.futures import ThreadPoolExecutor
        total = 0
        for src in srcs:
            folder = src["folder"]
            name = os.path.basename(os.path.normpath(folder))
            try:
                files = [f for f in sorted(os.listdir(folder)) if os.path.splitext(f)[1].lower() in VIDEO_EXTS]
            except OSError:
                continue
            with ThreadPoolExecutor(max_workers=12) as ex:
                qs = list(ex.map(lambda f: video_quality(os.path.join(folder, f)), files))
            low = [(f, q) for f, q in zip(files, qs) if 0 < q < min_q]
            if low:
                dest = os.path.join(folder, "_low_quality")
                os.makedirs(dest, exist_ok=True)
                for f, q in low:
                    try:
                        shutil.move(os.path.join(folder, f), unique_path(dest, os.path.splitext(f)[0],
                                                                         os.path.splitext(f)[1]))
                    except Exception as e:
                        self.log(f"   ✗ {f}: {e}")
            total += len(low)
            self.log(f"📉 {name}: {len(files)} videos checked — {len(low)} below {min_q}p moved to "
                     f"'_low_quality' folder" + (" (nayi 1080p videos unki jagah aayengi)." if low else "."))
        return total

    def import_link_file(self, path, root):
        """Notepad file (naam = page/folder): upar ki links (khaali line tak) ho chuki, neeche wali baqi.
        Creator khud ban jata hai: folder, creator link, Start/Last link, aur poori link list."""
        try:
            data = open(path, "rb").read()
        except OSError as e:
            raise RuntimeError(f"cannot read file: {e}")
        if data[:2] in (b"\xff\xfe", b"\xfe\xff") or data[1:200:2].count(0) > 50:
            raw = data.decode("utf-16", errors="ignore")     # Notepad "Unicode" wali file
        else:
            raw = data.decode("utf-8-sig", errors="ignore")
        lines = raw.splitlines()
        items, gap_after = [], None                 # gap_after = khaali line se pehle kitni links thin
        pending_gap = False
        url_re = re.compile(r"(?:https?://)?(?:[\w-]+\.)*(?:tiktok\.com|youtube\.com|youtu\.be|instagram\.com|"
                            r"facebook\.com|fb\.watch|snapchat\.com)/[^\s\"'<>]+", re.I)
        for ln in lines:
            m = url_re.search(ln)
            vid = id_from_url(m.group(0)) if m else ""
            if not vid:
                if not ln.strip() and items:
                    pending_gap = True
                continue
            if pending_gap:
                gap_after = len(items)              # aakhri khaali jagah hi hadd hai
                pending_gap = False
            url = m.group(0).rstrip("/.,")
            if not url.lower().startswith("http"):
                url = "https://" + url
            if "tiktok.com" in url.lower():
                url = url.split("?")[0]
            if vid not in {i[0] for i in items[-3:]}:
                items.append((vid, url))
        if not items:
            raise RuntimeError("no video links found in the file")
        handle, creator = None, None
        if "tiktok.com" in items[0][1].lower():
            for _, u in items:
                hm = re.search(r"tiktok\.com/@([^/?#]+)", u)
                if hm and not hm.group(1).startswith("MS4w"):
                    handle = hm.group(1)
                    break
            if not handle:
                raise RuntimeError("could not find the creator @name in the links")
            creator = f"https://www.tiktok.com/@{handle}"
        name = re.sub(r'[<>:"/\\|?*]', "", os.path.splitext(os.path.basename(path))[0]).strip() or handle or "Page"
        folder = os.path.join(root, name)
        existed = os.path.isdir(folder)
        os.makedirs(folder, exist_ok=True)
        done_n = gap_after if gap_after is not None else 0
        # Har file = alag page: sirf usi FOLDER wala creator update ho (same creator ke do pages bhi chal sakte)
        src = next((x for x in self.store.sources
                    if os.path.normcase(os.path.normpath(x.get("folder") or "")) == os.path.normcase(folder)), None)
        if not creator:                             # YouTube waghaira: channel link
            if src and src.get("url"):
                creator = src["url"]
            else:
                o = dict(self.base_opts())
                o.update({"skip_download": True, "quiet": True})
                last = None
                for _v, u in items[:10]:           # pehli video delete ho to agli (10 tak) se channel lo
                    try:
                        with yt_dlp.YoutubeDL(o) as ydl:
                            inf = ydl.extract_info(u, download=False, process=False)
                    except Exception as e:
                        last = e
                        continue
                    creator = inf.get("channel_url") or inf.get("uploader_url") or ""
                    uid = str(inf.get("channel_id") or inf.get("uploader_id") or "")
                    if not creator and uid:
                        if "youtu" in u and uid.startswith("UC"):
                            creator = f"https://www.youtube.com/channel/{uid}"
                        elif "youtu" in u:
                            creator = f"https://www.youtube.com/{uid if uid.startswith('@') else '@' + uid}"
                        elif "instagram.com" in u:
                            creator = f"https://www.instagram.com/{uid.lstrip('@')}/"
                        elif "facebook.com" in u or "fb.watch" in u:
                            creator = f"https://www.facebook.com/{uid}"
                    if creator:
                        break
                if not creator:
                    # Channel nahi mila: phir bhi import karo - file ki links se download hoga
                    creator = items[0][1]
                    self.log(f"   ⚠ {os.path.basename(path)}: channel link not found — only the links in the file "
                             "will be downloaded. Add the channel link later with ✎ Edit to also get new uploads.")
            handle = creator.rstrip("/").split("/")[-1]
        new = src is None
        if new:
            src = self.store.add_source(url=creator, folder=folder)
        with self.store.lock:
            src["url"], src["folder"] = creator, folder
            src["start_link"] = items[0][1]
            src["end_link"] = items[done_n - 1][1] if done_n else ""
            src["sample_link"] = items[0][1]
            src["initialized"] = True
            src["link_cache"] = [[v, u] for v, u in items]
            src["cache_full"] = True
            src["rescan_at"] = time.time()          # file ki list poori maan lo; 3 din baad TikTok se bhi milao
        with self.store.lock:                       # ek hi dafa save (file bari hai)
            seen = set(src.setdefault("done_ids", []))
            src["done_ids"].extend(v for v, _ in items[:done_n] if v not in seen)
        self.store.save()
        return {"name": name, "folder": folder, "existed": existed, "new": new, "handle": handle,
                "total": len(items), "done": done_n, "left": len(items) - done_n}

    def rename_folder(self, src):
        folder = src["folder"]
        name = os.path.basename(os.path.normpath(folder))
        st = self.store.settings
        files = sorted(f for f in os.listdir(folder)
                       if os.path.splitext(f)[1].lower() in VIDEO_EXTS and os.path.isfile(os.path.join(folder, f)))
        fixed = 0                                      # bina AI: @mentions / 4 se zyada hashtags
        for f in list(files):
            stem, ext = os.path.splitext(f)
            new = tidy_stem(stem)
            if new and new != stem and not is_hashtag_only(new):
                with self.name_lock:
                    final = unique_path(folder, new, ext)
                    try:
                        os.rename(os.path.join(folder, f), final)
                        files[files.index(f)] = os.path.basename(final)
                        fixed += 1
                    except OSError:
                        pass
        if fixed:
            self.log(f"   ✓ {fixed} name(s) cleaned (@mentions removed / max 4 hashtags).")
        done_set = set(src.get("ai_renamed", []))
        base = [f for f in files if f not in done_set and
                (is_hashtag_only(os.path.splitext(f)[0]) or is_numbered_name(os.path.splitext(f)[0], folder))]
        dups = duplicate_names(folder, [f for f in files if f not in base])
        todo = base + [f for f in dups if f not in base]
        self.log(f"▶ {name}: {len(base)} hashtag-only + {len(todo) - len(base)} duplicate-name videos to rename "
                 f"({len(files) - len(todo)} kept as they are).")
        if not todo:
            src["last_result"] = "Nothing to rename"
            self.set_status(src, src["last_result"])
            return
        profile = self.get_profile(src)
        cnt = {"ok": 0, "n": 0}
        lk = threading.Lock()

        def one(fn):
            if self.stop_event.is_set():
                return
            path = os.path.join(folder, fn)
            stem, ext = os.path.splitext(fn)
            frame = danish_ai.grab_frame(path, FFMPEG_PATH)
            title = danish_ai.make_title(st, stem, frame, self._recent_names(folder), log=self.log, profile=profile)
            with lk:
                cnt["n"] += 1
            if not title:
                return
            with self.name_lock:
                new = clean_caption(title, max_tags=0)
                if not new or new == stem:
                    return
                final = unique_path(folder, new, ext)
                try:
                    os.rename(path, final)
                except OSError as e:
                    self.log(f"   ✗ {fn}: {e} (file open in another program?)")
                    return
                self._recent.setdefault(folder, []).append(os.path.splitext(os.path.basename(final))[0])
            with self.store.lock:
                src.setdefault("ai_renamed", []).append(os.path.basename(final))
            self.store.save()
            with lk:
                cnt["ok"] += 1
                k = cnt["ok"]
            self.log(f"   ✓ {fn}  →  {os.path.basename(final)}   ({k}/{len(todo)})")
            self.set_status(src, f"✨ Renamed {k}/{len(todo)}")

        workers = 6 if st.get("ai_paid") else 1
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(one, todo))
        src["last_result"] = f"✨ {cnt['ok']} videos renamed"
        self.set_status(src, src["last_result"])
        self.store.save()
        self.log(f"■ {name}: {cnt['ok']}/{len(todo)} videos renamed.")

    # ---- run all / some
    def run(self, ids=None, force=False, links=None, links_folder=None, rename=False):
        if getattr(self, "locked", False):
            self.log("🔒 License not active — downloads are locked.")
            return
        if not self.run_lock.acquire(blocking=False):
            self.log("⏳ A job is already running, please wait.")
            return
        self.running = True
        self.current_job = {"ids": ids, "force": force, "links": links, "links_folder": links_folder, "rename": rename}
        self.stop_event.clear()
        self._tt_hits, self._tt_until = 0, 0
        self._links_only = bool(ids and force)        # Fill Selected: saved links se foran, nayi videos baad mein
        self.on_change()
        try:
            if links:
                self.download_links(links, links_folder)
                return
            if rename:
                for sid in ids or []:
                    s = self.store.get(sid)
                    if s and not self.stop_event.is_set():
                        self.rename_folder(s)
                return
            srcs = [s for s in self.store.sources if (ids is None and s.get("enabled", True)) or (ids and s["id"] in ids)]
            if not srcs:
                self.log("No creators in the list.")
            def days_of(x):
                return count_videos(x["folder"]) / max(int(x.get("per_day") or 1), 1)

            if len(srcs) > 1:
                # Seedhi chadhai: pehle sab ko 3 din, phir 7 din, phir poora stock - har daur mein sab se khaali pehle
                for level in PRIORITY_LEVELS:
                    if self.stop_event.is_set():
                        break
                    low = [x for x in srcs if days_of(x) < min(level, max(int(x.get("stock_days") or 1), 1))]
                    if not low:
                        continue
                    low.sort(key=days_of)
                    self.log(f"⚡ Filling {len(low)} folder(s) up to {level} days each, emptiest first...")
                    for x in low:
                        if self.stop_event.is_set():
                            break
                        self.check_source(x, force=True, cap_days=level)
                if not self.stop_event.is_set():
                    self.log("⚡ Now filling every folder to its full stock, emptiest first...")
                srcs = sorted(srcs, key=days_of)
            for s in srcs:
                if self.stop_event.is_set():
                    break
                self.check_source(s, force=force)
            # Downloads ke baad: naye folders ke naam saaf karo (duplicate / sirf hashtags / zyada hashtags)
            touched = [x for x in srcs if x["id"] in getattr(self, "_touched", set())]
            self._touched = set()
            st_ = self.store.settings
            if touched and st_.get("ai_names") and danish_ai.has_key(st_) and not self.stop_event.is_set():
                self.log(f"✨ Tidying names in {len(touched)} folder(s)...")
                for x in touched:
                    if self.stop_event.is_set():
                        break
                    try:
                        self.rename_folder(x)
                    except Exception as e:
                        self.log(f"   ⚠ Rename {os.path.basename(x['folder'])}: {e}")
            self.log(f"✔ Check complete — {now_str()}")
        except Exception as e:
            self.log(f"✗ Error: {e}")
        finally:
            self.running = False
            self.run_lock.release()
            self.on_change()

    def run_async(self, **kw):
        threading.Thread(target=self.run, kwargs=kw, daemon=True).start()

    def stop(self):
        self.stop_event.set()
        self.log("■ Stopping... (cancelling active downloads)")

    # ---- automatic checks
    def scheduler_loop(self):
        time.sleep(15)
        while True:
            s = self.store.settings
            hours = max(float(s.get("check_hours") or 3), 0.25)
            if s.get("auto", False) and not self.running and not getattr(self, "locked", False) \
                    and time.time() - self.last_auto >= hours * 3600:
                self.last_auto = time.time()
                self.log(f"⟳ Auto check started — {now_str()}")
                self.run(force=False)
            time.sleep(30)

    def start_scheduler(self):
        threading.Thread(target=self.scheduler_loop, daemon=True).start()
