# -*- coding: utf-8 -*-
"""Danish Downloader - Windows desktop app (GUI)."""
import os
import re
import sys
import json
import time
import queue
import shutil
import subprocess
import threading
import datetime
import urllib.request
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import customtkinter as ctk

import danish_core as core
import danish_license as lic
import danish_cloud as cloud

# ---- colors (theme: Light green)
BG = "#F3FAF6"
PANEL = "#FFFFFF"
PANEL2 = "#ECF7F1"        # input fields
SEC = "#D1F0DF"           # secondary buttons
SEC_H = "#B7E4CB"
SEC_TEXT = "#065F46"
ACCENT = "#047857"
ACCENT_H = "#065F46"
PINK = "#0EA5E9"          # highlight action (sky blue)
PINK_H = "#0284C7"
GREEN = "#10B981"
GREEN_H = "#059669"
RED = "#DC2626"
RED_H = "#B91C1C"
TEXT = "#0F1F17"
MUTED = "#5B7A6A"
HEAD = "#065F46"
BORDER = "#D1F0DF"
FONT = "Segoe UI"

APP_UPDATE_EVERY = 3600          # check GitHub for a new app version every hour
YTDLP_UPDATE_EVERY = 24 * 3600   # update yt-dlp once a day
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

ctk.set_appearance_mode("light")
ICON = os.path.join(core.BASE_DIR, "danish.ico")
SINGLE_PORT = 47613
SIZE_CHOICES = ["Auto", "60%", "70%", "80%", "90%", "100%", "110%", "125%", "140%"]
try:   # taskbar par apna logo (Python ka nahi)
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Danish.Downloader")
except Exception:
    pass


def btn(parent, text, cmd, color=ACCENT, hover=ACCENT_H, width=150):
    # Chhote buttons (Danish): kam jagah, saaf look
    tc = SEC_TEXT if color == SEC else "#FFFFFF"
    return ctk.CTkButton(parent, text=text, command=cmd, fg_color=color, hover_color=hover, text_color=tc,
                         corner_radius=8, height=30, width=max(60, int(width * 0.78)), font=(FONT, 12, "bold"))


class SourceDialog(ctk.CTkToplevel):
    def __init__(self, app, src=None):
        super().__init__(app)
        self.app, self.src = app, src
        self.title("Edit Creator" if src else "Add Creator")
        self.geometry("640x800")
        self.configure(fg_color=PANEL)
        self.resizable(False, True)
        self.transient(app)
        self.after(100, self.grab_set)

        f = ctk.CTkScrollableFrame(self, fg_color=PANEL)
        f.pack(fill="both", expand=True, padx=18, pady=(18, 6))

        def label(t, sub=None):
            ctk.CTkLabel(f, text=t, font=(FONT, 13, "bold"), text_color=TEXT, anchor="w").pack(fill="x", pady=(10, 0))
            if sub:
                ctk.CTkLabel(f, text=sub, font=(FONT, 11), text_color=MUTED, anchor="w",
                             justify="left", wraplength=560).pack(fill="x")

        def entry(val=""):
            e = ctk.CTkEntry(f, height=36, fg_color=PANEL2, border_color=BORDER, font=(FONT, 12))
            e.pack(fill="x", pady=(4, 0))
            if val != "":
                e.insert(0, str(val))
            return e

        s = src or {}
        label("Creator Profile Link", "TikTok / YouTube / Facebook profile, e.g. https://www.tiktok.com/@danish")
        self.e_url = entry(s.get("url", ""))

        label("Save Folder", "The Facebook page folder. Type a new name and it will be created.")
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", pady=(4, 0))
        self.e_folder = ctk.CTkEntry(row, height=36, fg_color=PANEL2, border_color=BORDER, font=(FONT, 12))
        self.e_folder.pack(side="left", fill="x", expand=True)
        if s.get("folder"):
            self.e_folder.insert(0, s["folder"])
        btn(row, "Browse", self.browse, width=90).pack(side="left", padx=(8, 0))

        label("Videos Per Day")
        self.e_day = entry(s.get("per_day", 3))
        label("Stock Days", "e.g. 3 videos × 15 days = keep 45 videos in the folder.")
        self.e_days = entry(s.get("stock_days", 15))
        label("Refill When Days Left", "e.g. 3 = refill to full when only 9 videos are left.")
        self.e_refill = entry(s.get("refill_days", 3))

        label("Start Link (optional)", "The video you STARTED downloading from. Newer videos above it are downloaded first.")
        self.e_start = entry(s.get("start_link", ""))
        label("Last Downloaded Link (optional)",
              "The video you downloaded UP TO. Everything between the two links is skipped; "
              "older videos below it come next. Leave both empty for a new creator.")
        self.e_end = entry(s.get("end_link", ""))
        label("Any Video Link (TikTok fix, optional)",
              "Any one video of this creator. Used only if TikTok refuses the profile list.")
        self.e_sample = entry(s.get("sample_link", ""))
        if src:
            ctk.CTkLabel(f, text=f"Downloaded so far: {len(s.get('done_ids', []))} videos",
                         font=(FONT, 12), text_color=GREEN, anchor="w").pack(fill="x", pady=(10, 0))

        label("Already Downloaded Links (optional)",
              "Paste old links (e.g. from Link Grabber) — these will never be downloaded again.")
        self.t_links = ctk.CTkTextbox(f, height=90, fg_color=PANEL2, border_color=BORDER, border_width=2, font=(FONT, 11))
        self.t_links.pack(fill="x", pady=(4, 0))

        self.v_enabled = tk.BooleanVar(value=s.get("enabled", True))
        ctk.CTkSwitch(f, text="Include in Auto Check", variable=self.v_enabled, progress_color=GREEN,
                      font=(FONT, 12)).pack(anchor="w", pady=(12, 0))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=18, pady=12)
        btn(bar, "Save", self.save, color=GREEN, hover=GREEN_H, width=110).pack(side="right")
        btn(bar, "Cancel", self.destroy, color=SEC, hover=SEC_H, width=100).pack(side="right", padx=8)

    def browse(self):
        d = filedialog.askdirectory(parent=self, title="Select the Facebook page folder")
        if d:
            self.e_folder.delete(0, "end")
            self.e_folder.insert(0, os.path.normpath(d))

    def save(self):
        url = self.e_url.get().strip()
        folder = self.e_folder.get().strip()
        if not url.startswith("http"):
            return messagebox.showerror(core.APP_NAME, "Enter a valid profile link (starting with http).", parent=self)
        if not folder:
            return messagebox.showerror(core.APP_NAME, "Select or type a folder.", parent=self)
        if not os.path.isabs(folder):
            root = self.app.store.settings.get("root_folder") or os.path.join(os.path.expanduser("~"), "Videos", "Danish Downloader")
            folder = os.path.join(root, folder)
        try:
            per_day = int(self.e_day.get())
            days = int(self.e_days.get())
            refill = int(self.e_refill.get())
            assert per_day > 0 and days > 0 and refill >= 0
        except Exception:
            return messagebox.showerror(core.APP_NAME, "Please enter numbers only in the number fields.", parent=self)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            return messagebox.showerror(core.APP_NAME, f"Could not create folder:\n{e}", parent=self)
        start = self.e_start.get().strip()
        end = self.e_end.get().strip()
        sample = self.e_sample.get().strip()
        for l in (start, end, sample):
            if l and not l.startswith("http"):
                return messagebox.showerror(core.APP_NAME, "Start/Last link must start with http.", parent=self)

        st = self.app.store
        if self.src:
            with st.lock:
                if url != self.src.get("url"):
                    self.src["tiktok_secuid"] = ""
                if (start, end) != (self.src.get("start_link", ""), self.src.get("end_link", "")) and (start or end):
                    self.src["initialized"] = False   # new links: recalculate on next check
                self.src.update(url=url, folder=folder, per_day=per_day, stock_days=days, refill_days=refill,
                                start_link=start, end_link=end, sample_link=sample,
                                enabled=self.v_enabled.get())
            st.save()
            src = self.src
        else:
            src = st.add_source(url=url, folder=folder, per_day=per_day, stock_days=days, refill_days=refill,
                                start_link=start, end_link=end, sample_link=sample,
                                enabled=self.v_enabled.get())
        n = st.add_old_links(src, self.t_links.get("1.0", "end"))
        if n:
            self.app.log(f"{os.path.basename(folder)}: {n} old links marked as downloaded.")
        self.app.refresh()
        self.destroy()


def _fmt_dur(sec):
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return ""
    h, r = divmod(sec, 3600)
    m, s_ = divmod(r, 60)
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m:02d}:{s_:02d}"


def _mb(b):
    return f"{(b or 0) / 1048576:.1f} MB"


class _RowProxy:
    """Row banne se pehle aaye events rakh lo, row bante hi de do."""
    def __init__(self):
        self.row, self.pending, self.lock = None, [], threading.Lock()

    def attach(self, row):
        with self.lock:
            self.row = row
            pend, self.pending = self.pending, []
        for k, d in pend:
            row.callback(k, d)

    def callback(self, kind, d):
        with self.lock:
            if self.row is None:
                if kind != "progress" or d.get("status") != "downloading":
                    self.pending.append((kind, d))
                return
        self.row.callback(kind, d)


class LinkRow(ctk.CTkFrame):
    """4K Downloader jaisi line: thumbnail, naam, %, MB, waqt, speed, Show in Folder."""
    def __init__(self, parent, dlg, link, folder, label=""):
        super().__init__(parent, fg_color=PANEL, corner_radius=10, border_width=1, border_color=BORDER)
        self.dlg, self.link, self.folder, self.path = dlg, link, folder, None
        self.finished, self.ok, self.label = False, False, label
        self._last = 0.0
        self.thumb = ctk.CTkLabel(self, text="⏳", width=128, height=72, fg_color=PANEL2, corner_radius=8,
                                  font=(FONT, 20))
        self.thumb.grid(row=0, column=0, rowspan=3, padx=10, pady=10)
        self.title = ctk.CTkLabel(self, text=link, font=(FONT, 14, "bold"), text_color=TEXT, anchor="w")
        self.title.grid(row=0, column=1, sticky="we", padx=(0, 10), pady=(10, 0))
        self.sub = ctk.CTkLabel(self, text="retrieving information...", font=(FONT, 12), text_color=MUTED, anchor="w")
        self.sub.grid(row=1, column=1, sticky="we", padx=(0, 10))
        self.bar = ctk.CTkProgressBar(self, height=6, progress_color=GREEN, fg_color=PANEL2)
        self.bar.set(0)
        self.bar.grid(row=2, column=1, sticky="we", padx=(0, 10), pady=(4, 10))
        self.bf = ctk.CTkButton(self, text="📂", width=44, height=36, fg_color=SEC, hover_color=SEC_H, text_color=SEC_TEXT,
                                font=(FONT, 16), command=self.show, state="disabled")
        self.bf.grid(row=0, column=2, rowspan=3, padx=10)
        if label:
            ctk.CTkLabel(self, text=label, font=(FONT, 11, "bold"), text_color=SEC_TEXT, fg_color=SEC,
                         corner_radius=6).grid(row=0, column=3, rowspan=3, padx=(0, 10))
        self.grid_columnconfigure(1, weight=1)
        self.meta = ""

    # worker thread se aata hai -> UI thread
    def callback(self, kind, d):
        if kind == "progress" and d.get("status") == "downloading":
            now = time.time()
            if now - self._last < 0.3:
                return
            self._last = now
        try:
            self.dlg.after(0, lambda: self._update(kind, d))
        except Exception:
            pass
        if kind == "info" and d.get("thumbnail"):
            threading.Thread(target=self._load_thumb, args=(d["thumbnail"],), daemon=True).start()

    def _load_thumb(self, url):
        try:
            from PIL import Image
            import io
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.tiktok.com/"})
            im = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=20).read())).convert("RGB")
            w, h = im.size
            tw, th = 128, 72
            k = max(tw / w, th / h)
            im = im.resize((max(1, int(w * k)), max(1, int(h * k))))
            l, t = (im.width - tw) // 2, (im.height - th) // 2
            im = im.crop((l, t, l + tw, t + th))
            cimg = ctk.CTkImage(light_image=im, dark_image=im, size=(tw, th))
            self.dlg.after(0, lambda: self.thumb.configure(image=cimg, text=""))
        except Exception:
            pass

    def _update(self, kind, d):
        if not self.winfo_exists():
            return
        if kind == "info":
            t = (d.get("title") or d.get("description") or self.link).replace("\n", " ")
            self.title.configure(text=t[:90])
            hgt, wid = d.get("height"), d.get("width")
            q = min(hgt, wid) if hgt and wid else hgt
            size = d.get("filesize") or d.get("filesize_approx")
            parts = [_fmt_dur(d.get("duration")), _mb(size) if size else "", "MP4", f"{q}p" if q else "",
                     f"{int(d['fps'])}fps" if d.get("fps") else ""]
            self.meta = " · ".join(p for p in parts if p)
            self.sub.configure(text=self.meta + "  — starting...", text_color=MUTED)
        elif kind == "progress":
            st = d.get("status")
            if st == "downloading":
                tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                got = d.get("downloaded_bytes") or 0
                pct = got / tot if tot else 0
                self.bar.set(pct)
                spd = d.get("speed") or 0
                eta = d.get("eta")
                txt = f"{pct * 100:.0f}% downloaded · {_mb(got)} of {_mb(tot)}" if tot else f"{_mb(got)} downloaded"
                if eta is not None:
                    txt += f" · {int(eta)} second(s) left"
                if spd:
                    txt += f" · {spd * 8 / 1e6:.0f} Mbps"
                self.sub.configure(text=txt, text_color=ACCENT)
            elif st == "finished":
                self.bar.set(1)
                self.sub.configure(text="Processing...", text_color=ACCENT)
        elif kind == "done":
            self.path = d.get("path")
            self.bar.set(1)
            self.title.configure(text=os.path.splitext(os.path.basename(self.path))[0][:90])
            parts = [p for p in self.meta.split(" · ") if not p.endswith("MB")] if self.meta else []
            q = f"{d.get('q')}p" if d.get("q") else ""
            info = " · ".join([x for x in (parts[:1] + [f"{d.get('mb', 0):.1f} MB", "MP4", q]) if x])
            self.sub.configure(text=f"✓ {info}", text_color=GREEN_H)
            self.bf.configure(state="normal")
            self.finished, self.ok = True, True
        elif kind == "error":
            self.bar.configure(progress_color=RED)
            self.sub.configure(text=f"✗ {str(d)[:110]}", text_color=RED)
            self.finished = True
        elif kind == "skipped":
            self.sub.configure(text=f"⏭ {str(d)[:110]}", text_color=MUTED)
            self.finished = True

    def show(self):
        try:
            if self.path and os.path.exists(self.path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(self.path)])
            else:
                os.startfile(self.folder)
        except Exception:
            pass


class LinksDialog(ctk.CTkToplevel):
    """4K Downloader jaisa: link paste karo -> foran download (folder pehle chuno)."""
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Download from Links")
        self.geometry("980x820")
        self.configure(fg_color=PANEL)
        self.transient(app)
        self.started = set()
        par = max(1, min(int(app.store.settings.get("parallel") or 4), 16))
        from concurrent.futures import ThreadPoolExecutor
        self.pool = ThreadPoolExecutor(max_workers=par)
        self.n_ok = 0
        self.n_done = 0
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(16, 0))
        ctk.CTkLabel(row, text="1. Folder:", font=(FONT, 13, "bold"), text_color=TEXT).pack(side="left", padx=(0, 8))
        self.e_folder = ctk.CTkEntry(row, height=36, fg_color=PANEL2, border_color=BORDER,
                                     placeholder_text="Save to folder (click Browse)")
        self.e_folder.pack(side="left", fill="x", expand=True)
        last = app.store.settings.get("links_folder", "")
        if last:
            self.e_folder.insert(0, last)
        btn(row, "Browse", self.browse, width=90).pack(side="left", padx=(8, 0))
        ctk.CTkLabel(self, text="2. Paste links — each link starts downloading right away (Ctrl+V, a new line is added "
                     "automatically).", font=(FONT, 12), text_color=MUTED, wraplength=700, justify="left").pack(
            anchor="w", padx=18, pady=(12, 0))
        self.t = ctk.CTkTextbox(self, height=110, fg_color=PANEL2, border_color=BORDER, border_width=2, font=(FONT, 12))
        self.t.pack(fill="x", padx=18, pady=8)
        self.t._textbox.bind("<<Paste>>", self.on_paste)
        self.t._textbox.bind("<Control-KeyPress>", self.on_ctrl, add="+")
        self.l = ctk.CTkLabel(self, text="", font=(FONT, 13, "bold"), text_color=ACCENT, anchor="w")
        self.l.pack(fill="x", padx=18)
        self.rows_box = ctk.CTkScrollableFrame(self, height=330, fg_color=BG, corner_radius=12)
        self.rows_box.pack(fill="both", expand=True, padx=18, pady=(4, 0))
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=18, pady=12)
        btn(bar, "⬇  Download all links", self.go, color=PINK, hover=PINK_H, width=200).pack(side="right")
        btn(bar, "Close", self.close, color=SEC, hover=SEC_H, width=90).pack(side="right", padx=8)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(150, self.t.focus_set)

    def browse(self):
        d = filedialog.askdirectory(parent=self)
        if d:
            self.e_folder.delete(0, "end")
            self.e_folder.insert(0, os.path.normpath(d))
            self.app.store.settings["links_folder"] = os.path.normpath(d)
            self.app.store.save()
            self.go()                                   # pehle se paste hue links bhi shuru

    def on_ctrl(self, e):
        if e.keycode == 86:                             # Ctrl+V (har keyboard layout)
            return self.on_paste(e)

    def on_paste(self, e=None):
        try:
            txt = self.clipboard_get()
        except Exception:
            return "break"
        tb = self.t._textbox
        cur = tb.get("1.0", "end-1c")
        if cur and not cur.endswith("\n"):
            tb.insert("end", "\n")
        tb.insert("end", txt.strip() + "\n")           # paste + khud Enter
        tb.see("end")
        tb.mark_set("insert", "end")
        self.go(quiet=True)
        return "break"

    def _links(self):
        return [l.strip() for l in self.t.get("1.0", "end").split() if l.strip().startswith("http")]

    def go(self, quiet=False):
        folder = self.e_folder.get().strip()
        links = [l for l in self._links() if l not in self.started]
        if not links:
            if self.started:
                self._status()                          # sab pehle se shuru: haal dikhao
            elif not quiet:
                self.l.configure(text="Paste a link first.")
            return
        if not folder:
            self.l.configure(text="⚠ Choose a folder first (Browse) — then the links start by themselves.", text_color=RED)
            return
        self.app.store.settings["links_folder"] = folder
        os.makedirs(folder, exist_ok=True)
        src = {"id": "_links_", "folder": folder, "url": "", "done_ids": [], "fail_counts": {}}
        for l in links:
            self.started.add(l)
            self.app.log(f"▶ Link: {l}")
            row = LinkRow(self.rows_box, self, l, folder)
            row.pack(fill="x", pady=4, padx=4)
            entry = {"id": core.id_from_url(l), "url": l, "_cb": row.callback}
            fut = self.pool.submit(self.app.engine.download_one, src, entry)
            fut.add_done_callback(lambda f, l=l: self._done(f, l))
        self._status()

    def _line(self, text):
        try:
            self.res.configure(state="normal")
            self.res.insert("end", text + "\n")
            self.res.see("end")
            self.res.configure(state="disabled")
        except Exception:
            pass

    def _done(self, fut, link=""):
        try:
            ok = fut.result()
        except Exception:
            ok = False
        self.n_done += 1
        self.n_ok += bool(ok)
        try:
            self.after(0, self._status)
        except Exception:
            pass

    def _status(self):
        if self.winfo_exists():
            run = len(self.started) - self.n_done
            done = "✓ All done! " if run == 0 else ""
            self.l.configure(text=f"{done}⬇ {self.n_ok} downloaded • {run} in progress • {self.n_done - self.n_ok} failed",
                             text_color=GREEN_H if run == 0 and self.n_done == self.n_ok else ACCENT)

    def close(self):
        self.pool.shutdown(wait=False)                   # chalti downloads poori hongi
        self.destroy()


class AIDialog(ctk.CTkToplevel):
    """Gemini se naye naam (hashtags ke baghair)."""
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        s = app.store.settings
        self.title("AI Names")
        self.geometry("640x760")
        self.configure(fg_color=PANEL)
        self.transient(app)
        self.after(100, self.grab_set)
        f = ctk.CTkScrollableFrame(self, fg_color=PANEL)
        f.pack(fill="both", expand=True, padx=18, pady=14)

        def label(t, sub=None, parent=None):
            parent = parent or f
            ctk.CTkLabel(parent, text=t, font=(FONT, 13, "bold"), text_color=TEXT, anchor="w").pack(fill="x", pady=(10, 0))
            if sub:
                ctk.CTkLabel(parent, text=sub, font=(FONT, 11), text_color=MUTED, anchor="w",
                             justify="left", wraplength=540).pack(fill="x")

        self.v_on = tk.BooleanVar(value=s.get("ai_names", False))
        ctk.CTkSwitch(f, text="Use AI to name videos (no hashtags, every name different)", variable=self.v_on,
                      progress_color=GREEN, font=(FONT, 13, "bold")).pack(anchor="w")
        ctk.CTkLabel(f, text="Only videos whose caption is just hashtags (or empty) get an AI name. The AI first studies "
                     "the creator (bio, a few videos and their captions), then names each video.", font=(FONT, 11),
                     text_color=MUTED, anchor="w", justify="left", wraplength=540).pack(fill="x", pady=(4, 0))
        label("AI Provider")
        self.o_prov = ctk.CTkSegmentedButton(f, values=["Claude", "Gemini"], command=self._show,
                                             selected_color=GREEN, selected_hover_color=GREEN_H, font=(FONT, 13, "bold"))
        self.o_prov.set(core.danish_ai.provider(s))
        self.o_prov.pack(anchor="w", pady=(4, 0))

        # --- Claude
        self.fc = ctk.CTkFrame(f, fg_color=BG, corner_radius=12)
        label("Claude API Key", "platform.claude.com → API Keys → Create Key → copy (starts with sk-ant-).", self.fc)
        row = ctk.CTkFrame(self.fc, fg_color="transparent")
        row.pack(fill="x", pady=(4, 0), padx=2)
        self.e_ckey = ctk.CTkEntry(row, height=36, fg_color=PANEL, border_color=BORDER, show="•")
        self.e_ckey.pack(side="left", fill="x", expand=True)
        self.e_ckey.insert(0, s.get("claude_key", ""))
        btn(row, "Get Key", lambda: __import__("webbrowser").open("https://platform.claude.com/settings/keys"),
            color=SEC, hover=SEC_H, width=90).pack(side="left", padx=(8, 0))
        label("Claude Model", "Haiku = fast and cheap (recommended). Sonnet/Opus = smarter, costs more.", self.fc)
        self.o_cmodel = ctk.CTkComboBox(self.fc, values=core.danish_ai.CLAUDE_MODELS, width=260, fg_color=PANEL,
                                        border_color=BORDER, button_color=ACCENT, button_hover_color=ACCENT_H)
        self.o_cmodel.set(s.get("claude_model") or core.danish_ai.CLAUDE_MODELS[0])
        self.o_cmodel.pack(anchor="w", pady=(4, 12))

        # --- Gemini
        self.fg = ctk.CTkFrame(f, fg_color=BG, corner_radius=12)
        label("Gemini API Key", "aistudio.google.com/apikey → Create API key → copy and paste here.", self.fg)
        row = ctk.CTkFrame(self.fg, fg_color="transparent")
        row.pack(fill="x", pady=(4, 0), padx=2)
        self.e_key = ctk.CTkEntry(row, height=36, fg_color=PANEL, border_color=BORDER, show="•")
        self.e_key.pack(side="left", fill="x", expand=True)
        self.e_key.insert(0, s.get("ai_key", ""))
        btn(row, "Get Key", lambda: __import__("webbrowser").open("https://aistudio.google.com/apikey"),
            color=SEC, hover=SEC_H, width=90).pack(side="left", padx=(8, 0))
        self.v_paid = tk.BooleanVar(value=s.get("ai_paid", False))
        ctk.CTkSwitch(self.fg, text="Paid key (fast — no waiting, many names at once)", variable=self.v_paid,
                      progress_color=GREEN, font=(FONT, 12)).pack(anchor="w", pady=(8, 0))
        label("Gemini Model", "Auto uses Gemini Flash. Choose a Pro model if your key has it.", self.fg)
        self.o_model = ctk.CTkComboBox(self.fg, values=core.danish_ai.MODEL_CHOICES, width=260, fg_color=PANEL,
                                       border_color=BORDER, button_color=ACCENT, button_hover_color=ACCENT_H)
        self.o_model.set(s.get("ai_model") or "Auto (Flash)")
        self.o_model.pack(anchor="w", pady=(4, 12))

        self.anchor = ctk.CTkFrame(f, fg_color="transparent", height=1)
        self.anchor.pack(fill="x")
        label("Name Language")
        self.o_lang = ctk.CTkOptionMenu(f, values=[core.danish_ai.AUTO_LANG, "English", "Roman Urdu", "Urdu", "Hindi",
                                                   "Spanish", "Portuguese", "Arabic", "Same as original caption"],
                                        fg_color=SEC, button_color=ACCENT, button_hover_color=ACCENT_H, text_color=SEC_TEXT)
        self.o_lang.set(s.get("ai_language") or core.danish_ai.AUTO_LANG)
        self.o_lang.pack(anchor="w", pady=(4, 0))
        label("Extra instruction (optional)", "Leave empty — the AI decides the style from the creator.")
        self.e_style = ctk.CTkEntry(f, height=36, fg_color=PANEL2, border_color=BORDER)
        self.e_style.pack(fill="x", pady=(4, 0))
        self.e_style.insert(0, s.get("ai_style", ""))
        self.l_test = ctk.CTkLabel(f, text="", font=(FONT, 12), text_color=ACCENT, anchor="w", wraplength=540, justify="left")
        self.l_test.pack(fill="x", pady=(10, 0))
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=18, pady=12)
        btn(bar, "Save", self.save, color=GREEN, hover=GREEN_H, width=110).pack(side="right")
        btn(bar, "Test Key", self.test, color=SEC, hover=SEC_H, width=110).pack(side="right", padx=8)
        self._show(self.o_prov.get())

    def _show(self, prov):
        self.fc.pack_forget()
        self.fg.pack_forget()
        (self.fc if prov == "Claude" else self.fg).pack(fill="x", pady=(10, 0), before=self.anchor, ipadx=10)

    def _collect(self):
        return {"ai_names": bool(self.v_on.get()), "ai_provider": self.o_prov.get(),
                "claude_key": self.e_ckey.get().strip(), "claude_model": self.o_cmodel.get().strip(),
                "ai_key": self.e_key.get().strip(),
                "ai_language": self.o_lang.get(), "ai_style": self.e_style.get().strip(),
                "ai_model": self.o_model.get().strip(), "ai_paid": bool(self.v_paid.get())}

    def test(self):
        cfg = dict(self.app.store.settings)
        cfg.update(self._collect())
        if not core.danish_ai.has_key(cfg):
            return self.l_test.configure(text="Paste your API key first.", text_color=RED)
        self.l_test.configure(text="Testing...", text_color=ACCENT)

        def work():
            try:
                t = core.danish_ai.test_key(cfg)
                msg, col = (f"✓ Working! Example name: {t}", GREEN_H) if t else ("✗ Key not working (see Activity Log).", RED)
            except Exception as e:
                msg, col = (f"✗ {e}", RED)
            self.after(0, lambda: self.l_test.configure(text=msg, text_color=col))
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        self.app.store.settings.update(self._collect())
        self.app.store.save()
        on = self.app.store.settings["ai_names"]
        st = self.app.store.settings
        self.app.log(f"AI Names: {'ON' if on else 'OFF'} — {core.danish_ai.provider(st)} ({st['ai_language']})")
        self.app.b_ai.configure(text="✨ AI Names: ON" if on else "✨ AI Names")
        self.destroy()


class LockWindow(ctk.CTkToplevel):
    """License na ho to ye screen: Machine ID dikhao, owner login."""
    def __init__(self, app, message):
        super().__init__(app)
        self.app = app
        self.title("Activate Danish Downloader")
        self.geometry("600x520")
        self.resizable(False, False)
        self.configure(fg_color=PANEL)
        self.protocol("WM_DELETE_WINDOW", app.destroy)
        self.transient(app)
        self.after(100, self.grab_set)
        self.mid = lic.machine_id()
        f = ctk.CTkFrame(self, fg_color=PANEL)
        f.pack(fill="both", expand=True, padx=26, pady=20)
        ctk.CTkLabel(f, text="🔒  Activation needed", font=(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w")
        self.l_msg = ctk.CTkLabel(f, text=message, font=(FONT, 13), text_color=RED, anchor="w", justify="left",
                                  wraplength=500)
        self.l_msg.pack(fill="x", pady=(6, 14))
        ctk.CTkLabel(f, text="Your Machine ID — send it to your teacher (WhatsApp):", font=(FONT, 13),
                     text_color=MUTED, anchor="w").pack(fill="x")
        row = ctk.CTkFrame(f, fg_color=SEC, corner_radius=12)
        row.pack(fill="x", pady=(6, 4))
        ctk.CTkLabel(row, text=self.mid, font=("Consolas", 24, "bold"), text_color=SEC_TEXT).pack(side="left", padx=16, pady=14)
        btn(row, "Copy", self.copy, width=80).pack(side="right", padx=12)
        ctk.CTkLabel(f, text="Your teacher will send you a License Key. Paste it here:", font=(FONT, 13),
                     text_color=MUTED, anchor="w").pack(fill="x", pady=(14, 0))
        krow = ctk.CTkFrame(f, fg_color="transparent")
        krow.pack(fill="x", pady=(6, 14))
        self.e_key = ctk.CTkEntry(krow, height=38, fg_color=PANEL2, border_color=BORDER, placeholder_text="DDK-...")
        self.e_key.pack(side="left", fill="x", expand=True)
        btn(krow, "Paste", self.paste, color=SEC, hover=SEC_H, width=70).pack(side="left", padx=6)
        btn(krow, "Activate", self.activate, color=GREEN, hover=GREEN_H, width=100).pack(side="left")
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x")
        btn(bar, "⟳  Check now", self.check_now, color=GREEN, hover=GREEN_H, width=140).pack(side="left")
        btn(bar, "Owner login", self.owner, color=SEC, hover=SEC_H, width=120).pack(side="right")
        self.after(90000, self.auto)

    def paste(self):
        try:
            self.e_key.delete(0, "end")
            self.e_key.insert(0, self.clipboard_get().strip())
        except Exception:
            pass

    def activate(self):
        key = self.e_key.get().strip()
        info, why = lic.parse_key(key)
        if not info:
            return self.l_msg.configure(text=why, text_color=RED)
        if info["mid"] != self.mid:
            return self.l_msg.configure(text="This key was made for another PC. Send your Machine ID to your teacher again.",
                                        text_color=RED)
        self.app.store.settings["license_key"] = info["key"]
        self.app.store.save()
        self.check_now()

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.mid)
        self.l_msg.configure(text="Machine ID copied ✓  Paste it in WhatsApp to your teacher.", text_color=GREEN_H)

    def auto(self):
        if self.winfo_exists():
            self.check_now()
            self.after(90000, self.auto)

    def check_now(self):
        self.l_msg.configure(text="Checking...", text_color=ACCENT)
        threading.Thread(target=lambda: self.app.license_check(from_lock=True), daemon=True).start()

    def owner(self):
        d = ctk.CTkInputDialog(text="Owner only: paste your GitHub token", title="Owner login")
        tok = (d.get_input() or "").strip()
        if not tok:
            return
        ok, why = lic.check_owner_token(tok)
        if not ok:
            return self.l_msg.configure(text=why, text_color=RED)
        s = self.app.store.settings
        s["owner_token"], s["owner_machine"] = tok, self.mid
        self.app.store.save()
        self.app.unlock("Owner")


class LicensesDialog(ctk.CTkToplevel):
    """Owner panel: license key banao, copy karo, cancel / reactivate."""
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.st = app.store.settings
        self.title("Licenses")
        self.geometry("1000x760")
        self.configure(fg_color=PANEL)
        self.transient(app)
        self.after(100, self.grab_set)

        # owner secret (ek dafa)
        self.fs = ctk.CTkFrame(self, fg_color="#FEF3C7", corner_radius=12)
        if not lic.parse_owner_secret(self.st.get("owner_secret", "")):
            self.fs.pack(fill="x", padx=16, pady=(14, 0))
            ctk.CTkLabel(self.fs, text="One-time setup: paste your Owner Secret (DDOWNER-...)", font=(FONT, 12, "bold"),
                         text_color="#92400E").pack(side="left", padx=12, pady=10)
            self.e_sec = ctk.CTkEntry(self.fs, width=380, fg_color=PANEL, border_color=BORDER, show="•")
            self.e_sec.pack(side="left")
            btn(self.fs, "Save", self.save_secret, color=GREEN, hover=GREEN_H, width=80).pack(side="left", padx=8)

        mk = ctk.CTkFrame(self, fg_color=BG, corner_radius=12)
        mk.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(mk, text="Make License Key", font=(FONT, 15, "bold"), text_color=TEXT).grid(
            row=0, column=0, columnspan=6, sticky="w", padx=14, pady=(12, 6))
        for i, t in enumerate(["Student Name", "Machine ID", "Days (0 = lifetime)"]):
            ctk.CTkLabel(mk, text=t, font=(FONT, 12), text_color=MUTED).grid(row=1, column=i, sticky="w", padx=(14, 4))
        self.e_name = ctk.CTkEntry(mk, width=200, fg_color=PANEL, border_color=BORDER, placeholder_text="Ali Khan")
        self.e_name.grid(row=2, column=0, padx=(14, 6), pady=(2, 10))
        self.e_mid = ctk.CTkEntry(mk, width=220, fg_color=PANEL, border_color=BORDER, placeholder_text="DD-XXXX-XXXX-XXXX")
        self.e_mid.grid(row=2, column=1, padx=6, pady=(2, 10))
        self.e_days = ctk.CTkEntry(mk, width=120, fg_color=PANEL, border_color=BORDER)
        self.e_days.insert(0, "30")
        self.e_days.grid(row=2, column=2, padx=6, pady=(2, 10))
        btn(mk, "🔑 Make License Key", self.make, color=GREEN, hover=GREEN_H, width=170).grid(row=2, column=3, padx=6, pady=(2, 10))
        self.t_key = ctk.CTkTextbox(mk, height=58, fg_color=PANEL, border_color=BORDER, border_width=1,
                                    font=("Consolas", 12), wrap="char")
        self.t_key.grid(row=3, column=0, columnspan=4, sticky="we", padx=14, pady=(0, 12))
        btn(mk, "📋 Copy Key", self.copy_new, color=PINK, hover=PINK_H, width=130).grid(row=3, column=4, padx=(0, 14), pady=(0, 12))

        ctk.CTkLabel(self, text="Issued Licenses", font=(FONT, 14, "bold"), text_color=TEXT).pack(anchor="w", padx=18)
        tf = ctk.CTkFrame(self, fg_color=PANEL)
        tf.pack(fill="both", expand=True, padx=16, pady=(4, 0))
        cols = ("name", "mid", "expires", "status", "issued", "kid")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", style="D.Treeview", height=8)
        for c, t, w in (("name", "Student", 180), ("mid", "Machine ID", 190), ("expires", "Expires", 110),
                        ("status", "Status", 100), ("issued", "Issued", 110), ("kid", "Key ID", 130)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c == "name" else "center")
        self.tree.tag_configure("bad", foreground=RED)
        self.tree.pack(fill="both", expand=True)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=8)
        btn(bar, "📋 Copy Key", self.copy_sel, color=SEC, hover=SEC_H, width=120).pack(side="left")
        btn(bar, "⛔ Cancel Selected", lambda: self.revoke(True), color=RED, hover=RED_H, width=160).pack(side="left", padx=6)
        btn(bar, "✓ Reactivate Selected", lambda: self.revoke(False), color=GREEN, hover=GREEN_H, width=180).pack(side="left")
        btn(bar, "Remove from list", self.remove, color=SEC, hover=SEC_H, width=140).pack(side="left", padx=6)
        btn(bar, "⟳ Refresh", self.refresh, color=SEC, hover=SEC_H, width=100).pack(side="right")

        tk_row = ctk.CTkFrame(self, fg_color=BG, corner_radius=12)
        tk_row.pack(fill="x", padx=16, pady=(0, 6))
        ctk.CTkLabel(tk_row, text="GitHub token (only needed to publish Cancel / Reactivate):", font=(FONT, 12),
                     text_color=MUTED).pack(side="left", padx=12, pady=8)
        self.e_tok = ctk.CTkEntry(tk_row, width=330, fg_color=PANEL, border_color=BORDER, show="•")
        self.e_tok.insert(0, self.st.get("owner_token", ""))
        self.e_tok.pack(side="left")
        btn(tk_row, "Save", self.save_token, color=SEC, hover=SEC_H, width=70).pack(side="left", padx=8)

        self.t_log = ctk.CTkTextbox(self, height=90, fg_color="#F7FCF9", text_color=ACCENT_H, font=("Consolas", 11),
                                    border_width=1, border_color=BORDER)
        self.t_log.pack(fill="x", padx=16, pady=(0, 14))
        self.revoked = []
        self.refresh()

    # --- helpers
    def L(self, msg):
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.t_log.insert("end", f"[{stamp}] {msg}\n")
        self.t_log.see("end")

    def issued(self):
        return self.st.setdefault("issued", [])

    def save_secret(self):
        t = self.e_sec.get().strip()
        if not lic.parse_owner_secret(t):
            return self.L("✗ That Owner Secret is not correct.")
        self.st["owner_secret"] = t
        self.app.store.save()
        self.fs.pack_forget()
        self.L("✓ Owner Secret saved. You can make keys now.")

    def save_token(self):
        tok = self.e_tok.get().strip()
        if tok:
            ok, why = lic.check_owner_token(tok)
            if not ok:
                return self.L("✗ " + why)
        self.st["owner_token"] = tok
        self.app.store.save()
        self.L("✓ GitHub token saved." if tok else "Token removed.")

    def make(self):
        name = self.e_name.get().strip()
        mid = self.e_mid.get().strip().upper()
        try:
            days = int(self.e_days.get().strip() or "0")
            assert days >= 0
        except Exception:
            return self.L("✗ Days must be a number (0 = lifetime).")
        if not name:
            return self.L("✗ Enter the student name.")
        if not lic.valid_mid(mid):
            return self.L("✗ Machine ID looks wrong. It should look like DD-1A2B-3C4D-5E6F.")
        try:
            key, kid, exp = lic.make_key(self.st.get("owner_secret", ""), mid, name, days)
        except Exception as e:
            return self.L(f"✗ {e}")
        self.issued().append({"name": name, "mid": mid, "expires": exp, "id": kid, "key": key,
                              "issued": datetime.date.today().isoformat()})
        self.app.store.save()
        self.t_key.delete("1.0", "end")
        self.t_key.insert("1.0", key)
        self.copy_text(key)
        self.L(f"✓ Key made for {name} ({mid}) — " + (f"until {exp}" if exp else "lifetime") + ". Copied — send it on WhatsApp.")
        self.e_name.delete(0, "end")
        self.e_mid.delete(0, "end")
        self.fill()

    def copy_text(self, t):
        self.clipboard_clear()
        self.clipboard_append(t)

    def copy_new(self):
        t = self.t_key.get("1.0", "end").strip()
        if t:
            self.copy_text(t)
            self.L("📋 Key copied.")

    def copy_sel(self):
        sel = self.tree.selection()
        for e in self.issued():
            if sel and e["id"] == sel[0]:
                self.copy_text(e["key"])
                return self.L(f"📋 Key of {e['name']} copied.")
        self.L("Select a license first.")

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        today = datetime.date.today()
        for e in reversed(self.issued()):
            info = {"id": e["id"], "expires": e.get("expires", "")}
            st = lic.key_state(info, today, self.revoked)
            self.tree.insert("", "end", iid=e["id"], tags=("bad",) if st != "ok" else (), values=(
                e["name"], e["mid"], e.get("expires") or "lifetime",
                {"ok": "Active", "cancelled": "Cancelled", "expired": "Expired"}[st], e.get("issued", ""), e["id"]))

    def refresh(self):
        def work():
            try:
                data, _, _ = lic.fetch_list(self.st.get("owner_token") or None)
                rv = data.get("revoked") or []
                self.after(0, lambda: (setattr(self, "revoked", rv), self.fill(),
                                       self.L(f"⟳ {len(self.issued())} licenses, {len(rv)} cancelled on GitHub.")))
            except Exception as e:
                self.after(0, lambda: (self.fill(), self.L(f"⚠ Could not read GitHub: {e}")))
        threading.Thread(target=work, daemon=True).start()

    def revoke(self, cancel):
        sel = list(self.tree.selection())
        if not sel:
            return self.L("Select a license first.")
        tok = self.st.get("owner_token", "")
        if not tok:
            return self.L("✗ To cancel/reactivate, save your GitHub token below first (one time).")
        names = [e["name"] for e in self.issued() if e["id"] in sel]
        self.L(("Cancelling " if cancel else "Reactivating ") + ", ".join(names) + " ...")

        def work():
            try:
                data, sha, _ = lic.fetch_list(tok)
                rv = data.setdefault("revoked", [])
                for kid in sel:
                    if cancel and kid not in rv:
                        rv.append(kid)
                    if not cancel and kid in rv:
                        rv.remove(kid)
                lic.save_list(tok, data, sha, ("License cancel: " if cancel else "License reactivate: ") + ", ".join(names))
                self.after(0, lambda: (setattr(self, "revoked", rv), self.fill(),
                                       self.L(("⛔ Cancelled. " if cancel else "✓ Reactivated. ") +
                                              "The student's PC will update within an hour (or on restart).")))
            except Exception as e:
                self.after(0, lambda: self.L(f"✗ GitHub error: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def remove(self):
        sel = set(self.tree.selection())
        if not sel:
            return self.L("Select a license first.")
        if not messagebox.askyesno(core.APP_NAME, "Remove from this list? (Does NOT cancel the key — use Cancel for that.)",
                                   parent=self):
            return
        self.st["issued"] = [e for e in self.issued() if e["id"] not in sel]
        self.app.store.save()
        self.fill()
        self.L("Removed from list.")


class AccountDialog(ctk.CTkToplevel):
    """Email + password account: data online save, kisi bhi PC par wapas."""
    def __init__(self, app, first=False):
        super().__init__(app)
        self.app = app
        self.title("Your Account")
        self.geometry("560x470")
        self.resizable(False, False)
        self.configure(fg_color=PANEL)
        self.transient(app)
        self.after(100, self.grab_set)
        self.f = ctk.CTkFrame(self, fg_color=PANEL)
        self.f.pack(fill="both", expand=True, padx=26, pady=20)
        self.first = first
        self.build()

    def build(self):
        for w in self.f.winfo_children():
            w.destroy()
        f = self.f
        acc = self.app.store.settings.get("cloud")
        if not cloud.ready():
            ctk.CTkLabel(f, text="☁  Account", font=(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w")
            ctk.CTkLabel(f, text="Online account is not switched on yet. It will work after the next update.",
                         font=(FONT, 13), text_color=MUTED, wraplength=500, justify="left").pack(anchor="w", pady=10)
            btn(f, "Close", self.destroy, color=SEC, hover=SEC_H, width=100).pack(anchor="e", pady=20)
            return
        if acc:
            ctk.CTkLabel(f, text="☁  Signed in", font=(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w")
            ctk.CTkLabel(f, text=acc.get("email", ""), font=(FONT, 16, "bold"), text_color=GREEN).pack(anchor="w",
                                                                                                    pady=(6, 2))
            ctk.CTkLabel(f, text=f"Last saved online: {acc.get('last_sync') or '—'}", font=(FONT, 13),
                         text_color=MUTED).pack(anchor="w")
            ctk.CTkLabel(f, text="Your creators, links, download record and settings are saved online every "
                                 "2 minutes. On a new PC: install the app, Sign In with this email, and everything "
                                 "comes back.\n\nLogout = data is saved online, then removed from THIS PC "
                                 "(your video files stay).", font=(FONT, 13), text_color=TEXT, wraplength=500,
                         justify="left").pack(anchor="w", pady=14)
            self.l_msg = ctk.CTkLabel(f, text="", font=(FONT, 13), text_color=GREEN, wraplength=500, justify="left")
            self.l_msg.pack(anchor="w")
            bar = ctk.CTkFrame(f, fg_color="transparent")
            bar.pack(fill="x", side="bottom")
            btn(bar, "☁  Save now", self.save_now, color=GREEN, hover=GREEN_H, width=130).pack(side="left")
            btn(bar, "Logout", self.logout, color=RED, hover=RED_H, width=100).pack(side="left", padx=10)
            btn(bar, "Close", self.destroy, color=SEC, hover=SEC_H, width=90).pack(side="right")
            return
        ctk.CTkLabel(f, text="☁  Sign Up / Sign In", font=(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(f, text="Make an account once with your email. Your creators and download record are saved "
                             "online — on any new PC just Sign In and everything comes back.",
                     font=(FONT, 13), text_color=MUTED, wraplength=500, justify="left").pack(anchor="w", pady=(4, 12))
        ctk.CTkLabel(f, text="Email", font=(FONT, 13, "bold"), text_color=TEXT).pack(anchor="w")
        self.e_mail = ctk.CTkEntry(f, height=38, fg_color=PANEL2, border_color=BORDER, placeholder_text="you@gmail.com")
        self.e_mail.pack(fill="x", pady=(2, 10))
        ctk.CTkLabel(f, text="Password (6+ characters)", font=(FONT, 13, "bold"), text_color=TEXT).pack(anchor="w")
        prow = ctk.CTkFrame(f, fg_color="transparent")
        prow.pack(fill="x", pady=(2, 6))
        self.e_pw = ctk.CTkEntry(prow, height=38, fg_color=PANEL2, border_color=BORDER, show="•")
        self.e_pw.pack(side="left", fill="x", expand=True)
        self.v_show = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(prow, text="Show", variable=self.v_show, width=60, fg_color=GREEN,
                        command=lambda: self.e_pw.configure(show="" if self.v_show.get() else "•")).pack(side="left",
                                                                                                         padx=8)
        self.l_msg = ctk.CTkLabel(f, text="", font=(FONT, 13), text_color=RED, wraplength=500, justify="left")
        self.l_msg.pack(anchor="w", pady=4)
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x", side="bottom")
        btn(bar, "Sign In", lambda: self.go("in"), color=GREEN, hover=GREEN_H, width=110).pack(side="left")
        btn(bar, "Sign Up (new)", lambda: self.go("up"), color=PINK, hover=PINK_H, width=130).pack(side="left", padx=8)
        btn(bar, "Forgot password", self.forgot, color=SEC, hover=SEC_H, width=140).pack(side="left")
        btn(bar, "Later", self.destroy, color=SEC, hover=SEC_H, width=70).pack(side="right")
        self.e_pw.bind("<Return>", lambda e: self.go("in"))

    def msg(self, text, ok=False):
        if self.winfo_exists():
            self.l_msg.configure(text=text, text_color=GREEN if ok else RED)

    def go(self, mode):
        email, pw = self.e_mail.get().strip(), self.e_pw.get()
        if "@" not in email:
            return self.msg("Enter your email.")
        self.msg("Please wait...", ok=True)

        def work():
            try:
                acc = cloud.sign_up(email, pw) if mode == "up" else cloud.sign_in(email, pw)
                remote = cloud.download(acc)
            except Exception as e:
                return self.after(0, lambda: self.msg(str(e)))
            self.after(0, lambda: self.done(acc, remote, mode))
        threading.Thread(target=work, daemon=True).start()

    def done(self, acc, remote, mode):
        app = self.app
        root = None
        if remote and any(not os.path.isdir(s.get("folder") or "") for s in remote.get("sources") or []
                          if cloud._key(s.get("url")) not in {cloud._key(x.get("url")) for x in app.store.sources}):
            messagebox.showinfo("Choose videos folder",
                                "Your creators are coming back.\nChoose the main folder on THIS PC where the creator "
                                "folders should be (e.g. D:\\Videos). Folders that already exist there are used.",
                                parent=self)
            root = filedialog.askdirectory(parent=self, title="Main folder for creator folders") or \
                os.path.join(os.path.expanduser("~"), "Videos", "Danish Downloader")
            root = os.path.normpath(root)
        n = cloud.merge(app.store, remote, take_settings=True, root=root)
        app.store.settings["cloud"] = acc
        app.store.save()
        app.refresh()
        app._refresh_account()
        app.log(f"☁ Signed in as {acc['email']}" + (f" — {n} creator(s) restored." if n else "."))
        threading.Thread(target=lambda: app.syncer.sync(quiet=False), daemon=True).start()
        self.build()
        self.msg((f"{n} creator(s) restored. " if n else "") + "Everything will be saved online.", ok=True)

    def forgot(self):
        email = self.e_mail.get().strip()
        if "@" not in email:
            return self.msg("Write your email first, then press Forgot password.")

        def work():
            try:
                cloud.reset_password(email)
                self.after(0, lambda: self.msg("Password reset email sent — check your inbox (and spam).", ok=True))
            except Exception as e:
                self.after(0, lambda: self.msg(str(e)))
        threading.Thread(target=work, daemon=True).start()

    def save_now(self):
        self.msg("Saving...", ok=True)

        def work():
            ok = self.app.syncer.sync(quiet=False)
            self.after(0, lambda: (self.build(), self.msg("Saved online ✓" if ok else "Could not save — check "
                                                                                     "internet.", ok=ok)))
        threading.Thread(target=work, daemon=True).start()

    def logout(self):
        app = self.app
        if app.engine.running:
            return self.msg("Stop the downloads first, then Logout.")
        if not messagebox.askyesno("Logout", "Your data will be saved online, then removed from this PC.\n"
                                             "Video files are NOT deleted.\n\nLogout now?", parent=self):
            return
        self.msg("Saving online before logout...", ok=True)

        def work():
            ok = app.syncer.sync(quiet=False)
            self.after(0, lambda: self._finish_logout(ok))
        threading.Thread(target=work, daemon=True).start()

    def _finish_logout(self, ok):
        app = self.app
        if not ok:
            return self.msg("Could not save online (internet?) — logout cancelled so nothing is lost.")
        st = app.store.settings
        with app.store.lock:
            for k in list(st.keys()):
                if k not in cloud.LOCAL_ONLY or k in ("cloud", "_deleted", "_deleted_at", "links_folder", "resume_job"):
                    st.pop(k, None)
            for k, v in core.DEFAULT_SETTINGS.items():
                st.setdefault(k, v)
            app.store.data["sources"] = []
            app.store.save()
        app.checked = set()
        app.refresh()
        app._refresh_account()
        app.log("☁ Logged out — data removed from this PC (saved in your account).")
        self.build()


class ImportDialog(ctk.CTkToplevel):
    """Do alag qadam: 1) main folder  2) link files  ->  Import."""
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.files = []
        self.title("Import Links from Notepad files")
        self.geometry("640x400")
        self.resizable(False, False)
        self.configure(fg_color=PANEL)
        self.transient(app)
        self.after(100, self.grab_set)
        f = ctk.CTkFrame(self, fg_color=PANEL)
        f.pack(fill="both", expand=True, padx=24, pady=18)
        ctk.CTkLabel(f, text="📄  Import Links", font=(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(f, text="Each file = one page. File name = folder name. Links above the empty line = already "
                             "downloaded.", font=(FONT, 12), text_color=MUTED, wraplength=590,
                     justify="left").pack(anchor="w", pady=(2, 14))

        ctk.CTkLabel(f, text="Step 1 — Main FOLDER (where your page folders are)", font=(FONT, 14, "bold"),
                     text_color=TEXT).pack(anchor="w")
        r1 = ctk.CTkFrame(f, fg_color="transparent")
        r1.pack(fill="x", pady=(4, 14))
        self.e_root = ctk.CTkEntry(r1, height=36, fg_color=PANEL2, border_color=BORDER)
        self.e_root.pack(side="left", fill="x", expand=True)
        self.e_root.insert(0, app.store.settings.get("import_root") or "")
        btn(r1, "📂  Choose Folder", self.pick_root, color=SEC, hover=SEC_H, width=150).pack(side="left", padx=(8, 0))

        ctk.CTkLabel(f, text="Step 2 — Link FILES (.txt) — you can pick many", font=(FONT, 14, "bold"),
                     text_color=TEXT).pack(anchor="w")
        r2 = ctk.CTkFrame(f, fg_color="transparent")
        r2.pack(fill="x", pady=(4, 6))
        self.l_files = ctk.CTkLabel(r2, text="No files chosen", font=(FONT, 13), text_color=MUTED, anchor="w")
        self.l_files.pack(side="left", fill="x", expand=True)
        btn(r2, "📄  Choose Files", self.pick_files, color=SEC, hover=SEC_H, width=150).pack(side="left", padx=(8, 0))

        self.l_msg = ctk.CTkLabel(f, text="", font=(FONT, 13), text_color=RED)
        self.l_msg.pack(anchor="w", pady=6)
        prev = [x for x in app.store.settings.get("import_failed") or [] if os.path.exists(x)]
        if prev:                                     # pichhli dafa jo reh gayi thin, wahi pehle se chuni hui
            self.files = prev
            names = ", ".join(os.path.splitext(os.path.basename(x))[0] for x in prev[:4])
            self.l_files.configure(text=f"{len(prev)} file(s) not imported last time: {names}", text_color=TEXT)
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x", side="bottom")
        btn(bar, "✓  Import", self.go, color=GREEN, hover=GREEN_H, width=130).pack(side="left")
        btn(bar, "Cancel", self.destroy, color=SEC, hover=SEC_H, width=90).pack(side="right")

    def pick_root(self):
        d = filedialog.askdirectory(parent=self, title="Step 1: main FOLDER where your page folders are",
                                    initialdir=self.e_root.get() or None)
        if d:
            self.e_root.delete(0, "end")
            self.e_root.insert(0, os.path.normpath(d))

    def pick_files(self):
        fs = filedialog.askopenfilenames(parent=self, title="Step 2: link FILES (.txt)",
                                         initialdir=self.app.store.settings.get("import_files_dir") or None,
                                         filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if fs:
            self.files = list(fs)
            self.app.store.settings["import_files_dir"] = os.path.dirname(fs[0])
            names = ", ".join(os.path.splitext(os.path.basename(x))[0] for x in self.files[:4])
            more = f" +{len(self.files) - 4} more" if len(self.files) > 4 else ""
            self.l_files.configure(text=f"{len(self.files)} file(s): {names}{more}", text_color=TEXT)

    def go(self):
        root = self.e_root.get().strip()
        if not root or not os.path.isdir(root):
            return self.l_msg.configure(text="Step 1: choose the main folder first.")
        if not self.files:
            return self.l_msg.configure(text="Step 2: choose the link files.")
        self.app.store.settings["import_root"] = root
        self.app.store.save()
        self.app.run_import(self.files, root)
        self.destroy()


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"{core.APP_NAME}  v{core.VERSION}")
        self.geometry("1400x800")
        self.minsize(1100, 640)
        try:
            self.after(50, lambda: self.state("zoomed"))   # poori screen par khule
        except Exception:
            pass
        self.configure(fg_color=BG)
        self._set_icon()
        self.after(300, self._set_icon)
        self._install_clipboard_menus()      # customtkinter apna icon baad mein lagata hai, us ke baad dobara

        self.logq = queue.Queue()
        self.store = core.Store()
        if not self.store.settings.get("auto_off_v142"):      # Kashif: khud check na kare, sirf Check All par
            self.store.settings["auto"] = False
            self.store.settings["auto_off_v142"] = True
            self.store.save()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._tray = None
        threading.Thread(target=self._single_instance_server, daemon=True).start()
        self.engine = core.Engine(self.store, log=self.log, on_change=lambda: None)
        self.updating = False
        self._upd_lock = threading.Lock()
        self.restart_pending = None

        self.small = self._small_screen()
        self.ui_scale = self._scale_value(self.store.settings.get("app_size", "Auto"))
        try:
            ctk.set_widget_scaling(self.ui_scale)
        except Exception:
            pass
        self._build()
        self._counts, self._rowvals, self._logfq = {}, {}, queue.Queue()
        self.refresh()
        threading.Thread(target=self._count_loop, daemon=True).start()
        self.syncer = cloud.Syncer(self.store, self.log, lic.machine_id())
        self.syncer.on_change = lambda: self.after(0, self.refresh)
        self._refresh_account()
        threading.Thread(target=self._logfile_loop, daemon=True).start()
        self.after(200, self._drain_log)
        self.after(1500, self._tick)
        self._hb = time.time()
        self.after(500, self._beat)
        threading.Thread(target=self._freeze_watch, daemon=True).start()
        self.engine.notify = lambda kind, msg: self.after(0, lambda: self._notify(kind, msg))
        self._toast = None
        self.engine.locked = True
        self.lock_win = None
        self.lic_text = ""
        threading.Thread(target=self.license_check, daemon=True).start()
        self.engine.start_scheduler()
        threading.Thread(target=self._auto_update_loop, daemon=True).start()
        threading.Thread(target=self.make_shortcut, daemon=True).start()
        if not core.FFMPEG_PATH:
            self.log("⚠ FFmpeg not found — needed for 1080p/4K. Run 1_Install again.")
        self.log(f"Danish Downloader v{core.VERSION} started — {core.now_str()}. "
                 f"Auto check every {self.store.settings.get('check_hours')} hours.")

    # ------------------------------------------------------------ layout
    def _build(self):
        head = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, height=78, border_width=1, border_color=BORDER)
        head.pack(fill="x")
        head.pack_propagate(False)
        ctk.CTkLabel(head, text="⬇", font=(FONT, 34, "bold"), text_color=GREEN).pack(side="left", padx=(22, 8))
        tbox = ctk.CTkFrame(head, fg_color="transparent")
        tbox.pack(side="left")
        ctk.CTkLabel(tbox, text="Danish Downloader", font=(FONT, 24, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(tbox, text="TikTok • YouTube • Instagram • Facebook • Snapchat — best quality, fully automatic",
                     font=(FONT, 12), text_color=MUTED).pack(anchor="w")
        btn(head, "⬆  Check for Updates", self.do_update, color=SEC, hover=SEC_H, width=170).pack(side="right", padx=(0, 22))
        btn(head, "🔐  Update Token", self._set_update_token, color=SEC, hover=SEC_H, width=150).pack(side="right", padx=(0, 10))
        self.b_acc = btn(head, "👤  Sign In", lambda: AccountDialog(self), color=GREEN, hover=GREEN_H, width=150)
        self.b_acc.pack(side="right", padx=(0, 10))
        self.b_lic = btn(head, "🔑  Licenses", lambda: LicensesDialog(self), color=PINK, hover=PINK_H, width=130)
        # (sirf owner PC par nazar aata hai)
        self.v_autoupd = tk.BooleanVar(value=self.store.settings.get("auto_update", True))
        ctk.CTkSwitch(head, text="Auto Update", variable=self.v_autoupd, progress_color=GREEN,
                      font=(FONT, 12, "bold"), command=self.save_settings).pack(side="right", padx=12)
        # App size: har PC ka apna (bari / chhoti screen)
        self.o_size = ctk.CTkOptionMenu(head, values=SIZE_CHOICES, width=110, fg_color=SEC,
                                        button_color=ACCENT, button_hover_color=ACCENT_H, text_color=SEC_TEXT,
                                        command=self.set_app_size)
        self.o_size.set(self.store.settings.get("app_size", "Auto"))
        self.o_size.pack(side="right", padx=(0, 4))
        ctk.CTkLabel(head, text="Size", font=(FONT, 12, "bold"), text_color=MUTED).pack(side="right", padx=(8, 6))
        for k in ("<Control-equal>", "<Control-plus>", "<Control-KP_Add>"):
            self.bind_all(k, lambda e: self._step_size(+1))
        for k in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.bind_all(k, lambda e: self._step_size(-1))
        self.bind_all("<Control-0>", lambda e: self.set_app_size("100%"))
        self.l_state = ctk.CTkLabel(head, text="● Ready", font=(FONT, 14, "bold"), text_color=GREEN)
        self.l_state.pack(side="right", padx=16)

        tools = ctk.CTkFrame(self, fg_color="transparent")
        tools.pack(fill="x", padx=18, pady=(14, 6))
        btn(tools, "📄  Import Links", self.import_files, color=GREEN, hover=GREEN_H, width=140).pack(side="left")
        btn(tools, "✎  Edit", self.edit_src, width=90).pack(side="left", padx=6)
        # TikTok Login button chhupa: zaroorat padi to app khud poochegi (right-click menu mein bhi hai)
        self.b_ttl = btn(tools, "🔐  TikTok Login", self.tt_login, color=SEC, hover=SEC_H, width=150)
        btn(tools, "✨  Rename with AI", self.rename_ai, color=PINK, hover=PINK_H, width=160).pack(side="left", padx=6)
        btn(tools, "■  Stop", self.engine.stop, color=RED, hover=RED_H, width=90).pack(side="right")
        btn(tools, "⚡  Fill Selected", self.fill_selected, color=PINK, hover=PINK_H, width=150).pack(side="right", padx=6)
        btn(tools, "⟳  Check All", self.check_all, width=130).pack(side="right")

        # screens: Creators / Downloads
        sw = ctk.CTkFrame(self, fg_color="transparent")
        sw.pack(fill="x", padx=18, pady=(2, 0))
        self.screen = ctk.CTkSegmentedButton(sw, values=["📋  Creators", "⬇  Downloads"], command=self._show_screen,
                                             selected_color=GREEN, selected_hover_color=GREEN_H, font=(FONT, 14, "bold"),
                                             height=38)
        self.screen.set("📋  Creators")
        self.screen.pack(side="left")
        self.l_dl = ctk.CTkLabel(sw, text="", font=(FONT, 13), text_color=MUTED)
        self.l_dl.pack(side="left", padx=14)
        self.screens_holder = ctk.CTkFrame(self, fg_color="transparent")
        self.screens_holder.pack(fill="both", expand=True, padx=18, pady=6)
        tf = ctk.CTkFrame(self.screens_holder, fg_color=PANEL, corner_radius=14)
        tf.pack(fill="both", expand=True)
        self.tf = tf
        self.dl_frame = ctk.CTkFrame(self.screens_holder, fg_color=PANEL, corner_radius=14)
        pbar = ctk.CTkFrame(self.dl_frame, fg_color="transparent")
        pbar.pack(fill="x", padx=10, pady=(12, 0))
        ctk.CTkButton(pbar, text="📋  Paste Link", command=self.paste_links, fg_color="#22C55E", hover_color="#16A34A",
                      text_color="#FFFFFF", font=(FONT, 16, "bold"), width=200, height=48, corner_radius=8).pack(side="left")
        ctk.CTkLabel(pbar, text="Save to:", font=(FONT, 13, "bold"), text_color=TEXT).pack(side="left", padx=(18, 6))
        self.e_dlfolder = ctk.CTkEntry(pbar, height=40, fg_color=PANEL2, border_color=BORDER, font=(FONT, 13),
                                       placeholder_text="Choose a folder (Browse)")
        self.e_dlfolder.pack(side="left", fill="x", expand=True)
        if self.store.settings.get("links_folder"):
            self.e_dlfolder.insert(0, self.store.settings["links_folder"])
        btn(pbar, "📁 Browse", self.browse_dlfolder, width=110).pack(side="left", padx=(8, 0))
        dbar = ctk.CTkFrame(self.dl_frame, fg_color="transparent")
        dbar.pack(fill="x", padx=10, pady=(10, 0))
        ctk.CTkLabel(dbar, text="All downloads (newest on top) — copy links, then click Paste Link (or Ctrl+V here)",
                     font=(FONT, 13), text_color=MUTED).pack(side="left")
        btn(dbar, "Clear finished", self._clear_finished, color=SEC, hover=SEC_H, width=130).pack(side="right")
        self.dl_box = ctk.CTkScrollableFrame(self.dl_frame, fg_color=BG, corner_radius=12)
        self.dl_box.pack(fill="both", expand=True, padx=10, pady=10)
        self.dl_rows = []
        self.engine.item_factory = self._new_dl_item
        self.bind_all("<Control-KeyPress>", self._global_ctrl_v, add="+")
        st = ttk.Style(self)
        st.theme_use("clam")
        self._style = st
        self._apply_text_size(int(self.store.settings.get("text_size", 15)))
        st.map("D.Treeview", background=[("selected", GREEN)], foreground=[("selected", "white")])
        st.map("D.Treeview.Heading", background=[("active", SEC_H)])
        self.checked = set()
        cols = ("chk", "num", "folder", "platform", "stock", "status", "done", "last", "link")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", style="D.Treeview", selectmode="extended",
                                 height=3)
        self.tree.heading("chk", text="☐", command=self._toggle_all)
        self.tree.column("chk", width=46, anchor="center", stretch=False)
        self.tree.heading("num", text="#")
        self.tree.column("num", width=36, anchor="center", stretch=False)
        for c, t, w in (("folder", "Pages", 160), ("platform", "Platform", 80),
                        ("stock", "In Folder / Target", 150), ("status", "Status", 300),
                        ("done", "Total Done", 90), ("last", "Last Check", 150), ("link", "Creator Link", 260)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("folder", "link", "status") else "center")
        self._apply_text_size(int(self.store.settings.get("text_size", 15)))
        self.tree.tag_configure("low", foreground=RED)
        self.tree.tag_configure("off", foreground="#9CA3AF")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        sb.pack(side="right", fill="y", pady=10, padx=(0, 6))
        self.tree.bind("<Configure>", self._fit_columns, add="+")
        self.tree.bind("<Double-1>", self._tree_double)
        self.tree.bind("<Button-3>", self._tree_menu)
        self.tree.bind("<ButtonPress-1>", self._tree_press, add="+")
        self.tree.bind("<B1-Motion>", self._tree_drag, add="+")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_checks(), add="+")

        # settings
        self._log_anchor = ctk.CTkFrame(self, fg_color="transparent", height=0)
        sf = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=14)
        sf.pack(fill="x", padx=18, pady=6)
        self._log_anchor.pack(fill="x")
        s = self.store.settings

        def lab(t):
            ctk.CTkLabel(sf, text=t, font=(FONT, 12), text_color=MUTED).pack(side="left", padx=(14, 6), pady=12)

        self.v_auto = tk.BooleanVar(value=s.get("auto", False))
        ctk.CTkSwitch(sf, text="Auto Check", variable=self.v_auto, progress_color=GREEN, font=(FONT, 12, "bold"),
                      command=self.save_settings).pack(side="left", padx=14)
        lab("Every")
        self.e_hours = ctk.CTkEntry(sf, width=50, fg_color=PANEL2, border_color=BORDER)
        self.e_hours.insert(0, str(s.get("check_hours", 3)))
        self.e_hours.pack(side="left")
        lab("hours   |   Parallel")
        self.o_par = ctk.CTkOptionMenu(sf, values=[str(i) for i in (1, 2, 3, 4, 6, 8, 10, 12)], width=70,
                                       fg_color=SEC, button_color=ACCENT, button_hover_color=ACCENT_H, text_color=SEC_TEXT,
                                       command=lambda v: self.save_settings())
        self.o_par.set(str(s.get("parallel", 4)))
        self.o_par.pack(side="left")
        lab("|   Quality")
        self.o_q = ctk.CTkOptionMenu(sf, values=["1080p", "720p", "Best"], width=90,
                                     fg_color=SEC, button_color=ACCENT, button_hover_color=ACCENT_H, text_color=SEC_TEXT,
                                     command=lambda v: self.save_settings())
        self.o_q.set(s.get("quality", "1080p"))
        self.o_q.pack(side="left")
        lab("|   Max MB")
        self.e_mb = ctk.CTkEntry(sf, width=50, fg_color=PANEL2, border_color=BORDER)
        self.e_mb.insert(0, str(s.get("max_mb", 40)))
        self.e_mb.pack(side="left")
        sf = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=14)      # doosri line
        sf.pack(fill="x", padx=18, pady=(0, 6), before=self._log_anchor)
        self.v_photos = tk.BooleanVar(value=s.get("photos", True))
        ctk.CTkSwitch(sf, text="Photos", variable=self.v_photos, progress_color=GREEN, font=(FONT, 12),
                      width=60, command=self.save_settings).pack(side="left", padx=(12, 0))
        self.v_showbr = tk.BooleanVar(value=s.get("show_browser", True))
        ctk.CTkSwitch(sf, text="Show browser", variable=self.v_showbr, progress_color=GREEN, font=(FONT, 12),
                      width=60, command=self.save_settings).pack(side="left", padx=(12, 0))
        lab("|   Text size")
        self.o_ts = ctk.CTkOptionMenu(sf, values=["12", "14", "15", "17", "20", "24"], width=70, fg_color=SEC,
                                      button_color=ACCENT, button_hover_color=ACCENT_H, text_color=SEC_TEXT,
                                      command=lambda v: (self._apply_text_size(int(v)), self.save_settings()))
        self.o_ts.set(str(s.get("text_size", 15)))
        self.o_ts.pack(side="left")
        # Chrome profile / Cookies: chhupe hue (kaam ke nahi), settings wahi rehti hain
        profs = ["(app's own)"] + sorted(core.Engine.chrome_profiles().keys())
        self.o_prof = ctk.CTkComboBox(sf, values=profs, width=140, fg_color=PANEL2, border_color=BORDER,
                                      button_color=ACCENT, button_hover_color=ACCENT_H,
                                      command=lambda v: self.save_settings())
        self.o_prof.set(s.get("chrome_profile") or "(app's own)")
        self.o_ck = ctk.CTkOptionMenu(sf, values=["none", "firefox", "edge", "chrome", "brave", "opera"], width=100,
                                      fg_color=SEC, button_color=ACCENT, button_hover_color=ACCENT_H, text_color=SEC_TEXT,
                                      command=lambda v: self.save_settings())
        self.o_ck.set(s.get("cookies_browser", "none"))
        lab("|")
        self.b_ai = btn(sf, "✨ AI Names: ON" if s.get("ai_names") else "✨ AI Names", lambda: AIDialog(self),
                        color=PINK, hover=PINK_H, width=140)
        self.b_ai.pack(side="left", padx=4)
        btn(sf, "Save Settings", self.save_settings, width=120).pack(side="right", padx=14)

        # log
        lf = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=14)
        lf.pack(fill="both", padx=18, pady=(6, 16))
        ctk.CTkLabel(lf, text="Activity Log", font=(FONT, 12, "bold"), text_color=HEAD).pack(anchor="w", padx=14, pady=(8, 0))
        self.t_log = ctk.CTkTextbox(lf, height=90 if self.small else 170, fg_color="#F7FCF9", text_color=ACCENT_H, border_width=1, border_color=BORDER,
                                    font=("Consolas", 11), corner_radius=10)
        self.t_log.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        self.t_log.configure(state="disabled")

    # ------------------------------------------------------------ license
    def license_check(self, from_lock=False):
        ok, msg, info = lic.check(self.store.settings)
        self.store.save()
        self.after(0, lambda: self.unlock(msg) if ok else self.lock(msg))
        if not getattr(self, "_lic_loop", False):
            self._lic_loop = True
            threading.Thread(target=self._license_loop, daemon=True).start()

    def _license_loop(self):
        while True:
            time.sleep(3600)
            ok, msg, _ = lic.check(self.store.settings)
            self.store.save()
            if not ok:
                self.after(0, lambda m=msg: self.lock(m))

    def lock(self, msg):
        self.engine.locked = True
        if self.engine.running:
            self.engine.stop()
        if self.lock_win is not None and self.lock_win.winfo_exists():
            self.lock_win.l_msg.configure(text=msg, text_color=RED)
        else:
            self.lock_win = LockWindow(self, msg)
        self.log(f"🔒 {msg}  Machine ID: {lic.machine_id()}")

    def unlock(self, msg):
        was = self.engine.locked
        self.engine.locked = False
        if self.lock_win is not None and self.lock_win.winfo_exists():
            self.lock_win.grab_release()
            self.lock_win.destroy()
        self.lock_win = None
        if msg == "Owner":
            self.b_lic.pack(side="right", padx=(0, 10))
        if cloud.ready() and not self.store.settings.get("cloud") and not getattr(self, "_acc_asked", False):
            self._acc_asked = True
            self.after(1500, lambda: AccountDialog(self, first=True))
        job = self.store.settings.pop("resume_job", None)
        if job:
            self.store.save()
            self.log("▶ Continuing the work from before the update...")
            self.after(3000, lambda: self.engine.run_async(**job))
        if was:
            self.log(f"🔓 {msg}")

    def _notify(self, kind, msg):
        """Puzzle aaye to awaaz + upar rehne wala popup; hal hone par khud band."""
        if kind == "need_login":                     # TikTok login maang raha hai: ek dafa poocho
            if getattr(self, "_login_asked", False):
                return
            self._login_asked = True
            try:
                self.bell()
            except Exception:
                pass
            if messagebox.askyesno(core.APP_NAME, f"{msg}\n\nLog in to TikTok now? (one time — a Chrome window "
                                                  "opens, easiest is 'Use QR code' with your phone)", parent=self):
                self.tt_login(ask=False)
            return
        if kind == "captcha_done":
            if self._toast is not None and self._toast.winfo_exists():
                self._toast.destroy()
            self._toast = None
            return
        try:
            import winsound
            for _ in range(3):
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            self.bell()
        if self._toast is not None and self._toast.winfo_exists():
            return
        t = ctk.CTkToplevel(self)
        t.title("Danish Downloader")
        t.geometry("460x170+60+60")
        t.configure(fg_color="#FEF3C7")
        t.attributes("-topmost", True)
        ctk.CTkLabel(t, text="🧩  TikTok puzzle", font=(FONT, 20, "bold"), text_color="#92400E").pack(pady=(20, 6))
        ctk.CTkLabel(t, text="Please solve the puzzle in the Chrome window.\nDownloading continues by itself after that.",
                     font=(FONT, 13), text_color="#78350F").pack()
        self._toast = t

    def _small_screen(self):
        try:
            self.update_idletasks()
            k = ctk.ScalingTracker.get_window_dpi_scaling(self) or 1.0
        except Exception:
            k = 1.0
        h = self.winfo_screenheight() / k
        w = self.winfo_screenwidth() / k
        return h < 900 or w < 1500

    def _refresh_account(self):
        acc = self.store.settings.get("cloud")
        if hasattr(self, "b_acc"):
            t = acc.get("email", "") if acc else ""
            self.b_acc.configure(text=("👤  " + (t if len(t) <= 18 else t[:16] + "…")) if acc else "👤  Sign In")

    def _scale_value(self, v):
        if v == "Auto" or not v:
            return 0.85 if self.small else 1.0
        try:
            return max(0.5, min(1.6, int(str(v).rstrip("%")) / 100))
        except ValueError:
            return 1.0

    def set_app_size(self, v):
        self.ui_scale = self._scale_value(v)
        self.store.settings["app_size"] = v
        self.store.save()
        if self.o_size.get() != v:
            self.o_size.set(v)
        try:
            ctk.set_widget_scaling(self.ui_scale)
        except Exception:
            pass
        self._apply_text_size(int(self.store.settings.get("text_size", 15)))
        self.log(f"App size: {v}" + (f" ({int(self.ui_scale*100)}%)" if v == "Auto" else "") +
                 "  — shortcut: Ctrl + / Ctrl - / Ctrl 0")

    def _step_size(self, d):
        steps = [x for x in SIZE_CHOICES if x != "Auto"]
        cur = int(self.ui_scale * 100)
        vals = [int(x.rstrip("%")) for x in steps]
        i = min(range(len(vals)), key=lambda j: abs(vals[j] - cur))
        i = max(0, min(len(vals) - 1, i + d))
        self.set_app_size(steps[i])

    def _fit_columns(self, e=None):
        """Saare columns table ki chaurai mein fit (kuch bahar na kate)."""
        if not hasattr(self, "tree"):
            return
        total = (e.width if e else self.tree.winfo_width()) - 4
        if total < 200:
            return
        size = getattr(self, "_tsize", 12)
        chk = int(46 * size / 11)
        weights = (("num", 38), ("folder", 160), ("platform", 80), ("stock", 150), ("status", 300),
                   ("done", 90), ("last", 150), ("link", 260))
        if getattr(self, "_last_fit", None) == (total, size):
            return
        self._last_fit = (total, size)
        rest = max(total - chk, 300)
        tw = sum(w for _, w in weights)
        self.tree.column("chk", width=chk, minwidth=20)
        for c, w in weights:
            self.tree.column(c, width=int(rest * w / tw), minwidth=30, stretch=False)

    def _apply_text_size(self, size):
        """Creator list ka text size (dur se nazar aaye)."""
        st = self._style
        size = max(8, round(size * getattr(self, "ui_scale", 1.0)))
        self._tsize = size
        st.configure("D.Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                     rowheight=int(size * 2.6), borderwidth=0, font=(FONT, size))
        st.configure("D.Treeview.Heading", background="#DCFCE7", foreground=HEAD,
                     font=(FONT, size, "bold"), relief="flat", padding=8)
        self._last_fit = None
        self._fit_columns()

    # ------------------------------------------------------------ right-click / copy-paste everywhere
    def _install_clipboard_menus(self):
        m = tk.Menu(self, tearoff=0, font=(FONT, 11))
        self._cm = m

        def popup(e):
            w = e.widget
            w.focus_set()
            m.delete(0, "end")
            ro = str(w.cget("state")) == "disabled" if "state" in w.keys() else False
            if not ro:
                m.add_command(label="Cut", command=lambda: w.event_generate("<<Cut>>"))
            m.add_command(label="Copy", command=lambda: w.event_generate("<<Copy>>"))
            if not ro:
                m.add_command(label="Paste", command=lambda: w.event_generate("<<Paste>>"))
            m.add_separator()
            m.add_command(label="Select All", command=lambda: self._select_all(w))
            m.tk_popup(e.x_root, e.y_root)
            return "break"

        for cls in ("Entry", "Text"):
            self.bind_class(cls, "<Button-3>", popup, add="+")
            # Ctrl+C/V/X/A har keyboard layout par (Urdu layout mein bhi)
            self.bind_class(cls, "<Control-KeyPress>", self._ctrl_keys, add="+")

    @staticmethod
    def _select_all(w):
        try:
            if isinstance(w, tk.Text):
                w.tag_add("sel", "1.0", "end-1c")
            else:
                w.select_range(0, "end")
                w.icursor("end")
        except Exception:
            pass

    def _ctrl_keys(self, e):
        k = e.keycode
        if e.keysym.lower() in ("c", "v", "x", "a"):
            if e.keysym.lower() == "a":
                self._select_all(e.widget)
                return "break"
            return None                                  # English layout: tk khud sambhal leta hai
        ev = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>"}.get(k)
        if ev:
            e.widget.event_generate(ev)
            return "break"
        if k == 65:
            self._select_all(e.widget)
            return "break"

    # ---- Downloads screen
    def _global_ctrl_v(self, e):
        if e.keycode != 86 or not self.dl_frame.winfo_ismapped():
            return
        if isinstance(e.widget, (tk.Entry, tk.Text)):     # khaane mein paste hai to normal paste
            return
        return self.paste_links()

    def _show_screen(self, v):
        if v.startswith("⬇"):
            self.tf.pack_forget()
            self.dl_frame.pack(fill="both", expand=True)
        else:
            self.dl_frame.pack_forget()
            self.tf.pack(fill="both", expand=True)

    def _new_dl_item(self, src, entry):
        """Worker thread se: har video ki line Downloads screen par. Callback foran milta hai."""
        proxy = _RowProxy()
        folder = src.get("folder", "")
        name = os.path.basename(os.path.normpath(folder)) if folder else ""

        def make():
            try:
                kids = self.dl_box.winfo_children()
                row = LinkRow(self.dl_box, self, entry["url"], folder, label=name)
                if kids:
                    row.pack(fill="x", pady=4, padx=4, before=kids[0])     # nayi upar
                else:
                    row.pack(fill="x", pady=4, padx=4)
                self.dl_rows.insert(0, row)
                for old in self.dl_rows[300:]:                              # zyada purani hata do
                    old.destroy()
                del self.dl_rows[300:]
                proxy.attach(row)
            except Exception:
                pass
        self.after(0, make)
        return proxy.callback

    def browse_dlfolder(self):
        d = filedialog.askdirectory(title="Where should pasted links be saved?")
        if d:
            self.e_dlfolder.delete(0, "end")
            self.e_dlfolder.insert(0, os.path.normpath(d))
            self.store.settings["links_folder"] = os.path.normpath(d)
            self.store.save()

    def paste_links(self, e=None):
        """4K Downloader jaisa: clipboard ke saare links foran download."""
        try:
            txt = self.clipboard_get()
        except Exception:
            txt = ""
        links = []
        for w in re.split(r"\s+", txt or ""):
            w = w.strip().strip('"\'<>()[]')
            if w.startswith("http") and w not in links:
                links.append(w)
        if not links:
            return messagebox.showinfo(core.APP_NAME, "Copy a video link first, then click Paste Link.")
        folder = self.e_dlfolder.get().strip()
        if not folder:
            self.browse_dlfolder()
            folder = self.e_dlfolder.get().strip()
            if not folder:
                return
        self.store.settings["links_folder"] = folder
        self.store.save()
        os.makedirs(folder, exist_ok=True)
        if not hasattr(self, "_link_pool"):
            from concurrent.futures import ThreadPoolExecutor
            self._link_pool = ThreadPoolExecutor(max_workers=max(1, min(int(self.store.settings.get("parallel") or 4), 16)))
        src = {"id": "_links_", "folder": folder, "url": "", "done_ids": [], "fail_counts": {}}
        for l in links:
            self.log(f"▶ Link: {l}")
            self._link_pool.submit(self.engine.download_one, src, {"id": core.id_from_url(l), "url": l})
        self.screen.set("⬇  Downloads")
        self._show_screen("⬇  Downloads")
        return "break"

    def _clear_finished(self):
        keep = []
        for r in self.dl_rows:
            if r.finished:
                r.destroy()
            else:
                keep.append(r)
        self.dl_rows = keep

    def _dl_counts(self):
        act = sum(1 for r in self.dl_rows if not r.finished)
        ok = sum(1 for r in self.dl_rows if r.finished and r.ok)
        txt = f"⬇ {act} downloading • ✓ {ok} done" if self.dl_rows else ""
        self.l_dl.configure(text=txt)

    # ---- checkbox / drag select (tick = selection; click kabhi purane tick nahi mitata)
    def _apply_checks(self):
        items = self.tree.get_children()
        self.checked &= set(items)
        if set(self.tree.selection()) != self.checked:    # badla ho tabhi (warna event ka chakkar = hang)
            self._syncing = True
            self.tree.selection_set(list(self.checked))
            self.after_idle(lambda: setattr(self, "_syncing", False))
        for i in items:
            want = "☑" if i in self.checked else "☐"
            if self.tree.set(i, "chk") != want:
                self.tree.set(i, "chk", want)
        self.tree.heading("chk", text="☑" if items and len(self.checked) == len(items) else "☐")

    def _update_checks(self):
        if getattr(self, "_syncing", False):
            return
        sel = set(self.tree.selection())               # keyboard (Shift+arrows) se select kiya ho
        if sel == self.checked:
            return
        self.checked = sel
        self._apply_checks()

    def _toggle_all(self):
        items = set(self.tree.get_children())
        self.checked = set() if items and self.checked >= items else set(items)
        self._apply_checks()

    def _tree_press(self, e):
        self._drag = None
        if self.tree.identify_region(e.x, e.y) not in ("cell", "tree"):
            return
        row = self.tree.identify_row(e.y)
        if not row:
            return "break"
        base = set(self.checked)
        self.checked ^= {row}                           # sirf isi row ka tick on/off
        self._drag = (row, base, row not in base)       # ghaseetne par: tick lagao (ya hatao)
        self._apply_checks()
        return "break"

    def _tree_drag(self, e):
        d = getattr(self, "_drag", None)
        if not d:
            return
        anchor, base, adding = d
        h = self.tree.winfo_height()
        if e.y > h - 25:
            self.tree.yview_scroll(1, "units")
        elif e.y < 25:
            self.tree.yview_scroll(-1, "units")
        row = self.tree.identify_row(max(5, min(e.y, h - 5)))
        if not row or row == anchor:
            return "break"
        items = list(self.tree.get_children())
        i, j = items.index(anchor), items.index(row)
        rng = set(items[min(i, j):max(i, j) + 1])
        self.checked = (base | rng) if adding else (base - rng)
        self._apply_checks()
        return "break"

    def _tree_double(self, e):
        row = self.tree.identify_row(e.y)
        if row and self.tree.identify_column(e.x) != "#1":
            self.checked ^= {row}                         # double-click ke doosre click ka tick wapas
            self._apply_checks()
            self._only = [row]
            try:
                self.edit_src()
            finally:
                self._only = None
        return "break"

    def selected(self):
        only = getattr(self, "_only", None)
        ids = only if only else [i for i in self.tree.get_children() if i in self.checked]
        return [self.store.get(i) for i in ids if self.store.get(i)]

    def _tree_menu(self, e):
        row = self.tree.identify_row(e.y)
        if not row:                                  # khaali jagah: sirf "creator add karo"
            m0 = tk.Menu(self, tearoff=0, font=(FONT, 11))
            m0.add_command(label="📄  Import Links", command=self.import_files)
            m0.add_command(label="+  Add one creator by hand", command=self.add_src)
            m0.add_command(label="🔐  TikTok Login", command=self.tt_login)
            try:
                m0.tk_popup(e.x_root, e.y_root)
            finally:
                m0.grab_release()
            return
        def on_row(cmd):            # right-click: tick wali row par sab tick wale, warna sirf yehi row (tick na badlo)
            def f():
                self._only = None if row in self.checked else [row]
                try:
                    cmd()
                finally:
                    self._only = None
            return f

        def chk(fn):
            def f():
                fn()
                self._apply_checks()
            return f
        src = self.store.get(row)
        m = tk.Menu(self, tearoff=0, font=(FONT, 11))
        items = self.tree.get_children()
        m.add_command(label="☑  Select", command=chk(lambda: self.checked.add(row)))
        m.add_command(label="☐  Unselect", command=chk(lambda: self.checked.discard(row)))
        m.add_command(label="☑  Select All", command=chk(lambda: self.checked.update(items)))
        m.add_command(label="☐  Unselect All", command=chk(lambda: self.checked.clear()))
        m.add_command(label="⇄  Invert selection", command=chk(lambda: setattr(self, "checked", set(items) - self.checked)))
        m.add_separator()
        m.add_command(label="📋  Copy creator link", command=lambda: (self.clipboard_clear(), self.clipboard_append(src["url"])))
        m.add_command(label="📋  Copy folder path", command=lambda: (self.clipboard_clear(), self.clipboard_append(src["folder"])))
        m.add_separator()
        m.add_command(label="📂  Open Folder", command=on_row(self.open_folder))
        m.add_command(label="✎  Edit", command=on_row(self.edit_src))
        m.add_command(label="⚡  Fill Selected", command=on_row(self.fill_selected))
        m.add_command(label="✨  Rename with AI", command=on_row(self.rename_ai))
        m.add_command(label="📤  Export links (.txt)", command=on_row(self.export_links))
        m.add_separator()
        m.add_command(label="+  Add one creator by hand", command=self.add_src)
        m.add_command(label="🔐  TikTok Login", command=self.tt_login)
        m.add_command(label="🎞  Fix videos for LDPlayer (H.265 → H.264)", command=on_row(self.fix_videos))
        m.add_command(label="📈  Replace low quality videos with 1080p", command=on_row(self.redo_low_quality))
        m.add_separator()
        m.add_command(label="🗑  Delete from list", command=on_row(self.del_src))
        m.tk_popup(e.x_root, e.y_root)

    def _set_icon(self):
        try:
            if os.path.exists(ICON):
                self.iconbitmap(ICON)
        except Exception:
            pass

    def make_shortcut(self, force=False):
        """Desktop par 'Danish Downloader' shortcut, apne logo ke saath. Icon ek pakki jagah copy hota hai
        (update usay nahi chhedta), aur Python / folder badle to shortcut khud dobara banta hai."""
        st = self.store.settings
        if getattr(sys, "frozen", False) or os.name != "nt" or not os.path.exists(ICON):
            return
        py = sys.executable
        if py.lower().endswith("python.exe"):
            alt = py[:-10] + "pythonw.exe"
            py = alt if os.path.exists(alt) else py
        script = os.path.join(core.BASE_DIR, "danish_downloader.py")
        icon_dir = os.path.join(os.environ.get("LOCALAPPDATA") or core.BASE_DIR, "DanishDownloader")
        icon = os.path.join(icon_dir, "danish_kd.ico")
        try:
            os.makedirs(icon_dir, exist_ok=True)
            if not os.path.exists(icon) or os.path.getsize(icon) != os.path.getsize(ICON):
                shutil.copy(ICON, icon)
        except OSError:
            icon = ICON
        sig = f"{py}|{script}|{icon}"
        desk = os.path.join(os.path.expanduser("~"), "Desktop", "Danish Downloader.lnk")
        if st.get("shortcut_sig") == sig and not force and (not os.path.isdir(os.path.dirname(desk))
                                                            or os.path.exists(desk)):
            return
        q = lambda x: x.replace("'", "''")
        ps = ("$d=[Environment]::GetFolderPath('Desktop');"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Danish Downloader.lnk'));"
              f"$s.TargetPath='{q(py)}';$s.Arguments='\"{q(script)}\"';"
              f"$s.WorkingDirectory='{q(core.BASE_DIR)}';$s.IconLocation='{q(icon)},0';"
              "$s.Description='Danish Downloader';$s.Save()")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                               capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
            if r.returncode == 0:
                st["shortcut_sig"] = sig
                st["shortcut_v3"] = True
                self.store.save()
                try:                                         # Windows ka icon cache taaza karo
                    subprocess.run(["ie4uinit.exe", "-show"], capture_output=True, timeout=15,
                                   creationflags=NO_WINDOW)
                except Exception:
                    pass
                self.log("✓ Desktop shortcut 'Danish Downloader' (KD logo) is ready.")
            else:
                self.log("⚠ Could not create desktop shortcut: " + (r.stderr or "").strip()[:150])
        except Exception as e:
            self.log(f"⚠ Could not create desktop shortcut: {e}")

    # ------------------------------------------------------------ helpers
    def log(self, msg):
        self.logq.put(msg)

    def _drain_log(self):
        lines = []
        try:
            while True:
                lines.append(self.logq.get_nowait())
        except queue.Empty:
            pass
        if lines:
            stamp = datetime.datetime.now().strftime("%H:%M:%S")
            text = "".join(f"[{stamp}] {l}\n" for l in lines)
            self.t_log.configure(state="normal")
            self.t_log.insert("end", text)
            if int(self.t_log.index("end-1c").split(".")[0]) > 3000:
                self.t_log.delete("1.0", "1000.0")
            self.t_log.see("end")
            self.t_log.configure(state="disabled")
            self._logfq.put(text)
        self.after(200, self._drain_log)

    # ---- atakne ki jaanch: screen 3 sec se zyada ruke to wajah danish_freeze.txt mein
    def _beat(self):
        self._hb = time.time()
        self.after(500, self._beat)

    def _freeze_watch(self):
        import traceback
        main = threading.main_thread().ident
        dumped = False
        while True:
            time.sleep(1)
            stuck = time.time() - self._hb
            if stuck > 3 and not dumped:
                dumped = True
                fr = sys._current_frames().get(main)
                st = "".join(traceback.format_stack(fr)[-12:]) if fr else "?"
                try:
                    with open(os.path.join(core.BASE_DIR, "danish_freeze.txt"), "a", encoding="utf-8") as f:
                        f.write(f"==== v{core.VERSION} {datetime.datetime.now():%d-%m %H:%M:%S} stuck {stuck:.0f}s\n{st}\n")
                except OSError:
                    pass
            elif stuck < 2:
                dumped = False

    # disk ka kaam GUI thread se bahar - warna "Not Responding" aata hai
    def _logfile_loop(self):
        while True:
            text = self._logfq.get()
            try:
                while True:
                    text += self._logfq.get_nowait()
            except queue.Empty:
                pass
            try:
                with open(core.LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(text)
            except OSError:
                pass

    def _count_loop(self):
        while True:
            for s in list(self.store.sources):
                try:
                    self._counts[s["folder"]] = core.count_videos(s["folder"])
                except Exception:
                    pass
            time.sleep(4)

    def _tick(self):
        self.refresh()
        try:
            self._dl_counts()
        except Exception:
            pass
        # an auto update finished while a job was running -> restart as soon as idle
        if self.restart_pending and not self.engine.running:
            v, self.restart_pending = self.restart_pending, None
            self.log(f"⟳ Restarting (v{v})...")
            self.after(1500, self._restart)
        self.after(1500, self._tick)

    def refresh(self):
        ids = {s["id"] for s in self.store.sources}
        for i in self.tree.get_children():
            if i not in ids:
                self.tree.delete(i)
        for n_row, s in enumerate(self.store.sources, 1):
            have = self._counts.get(s["folder"], 0)
            target = int(s["per_day"]) * int(s["stock_days"])
            low = have <= int(s["per_day"]) * int(s["refill_days"])
            tags = ("off",) if not s.get("enabled", True) else (("low",) if low else ())
            status = self.engine.status.get(s["id"]) or s.get("last_result") or "—"
            days_left = have / max(int(s["per_day"]), 1)
            vals = ("☑" if s["id"] in self.checked else "☐", n_row, os.path.basename(os.path.normpath(s["folder"])), core.platform_of(s["url"]),
                    f"{have} / {target}  ({days_left:.0f} days)", status, len(s.get("done_ids", [])),
                    s.get("last_check") or "—", s["url"])
            if self.tree.exists(s["id"]):
                if self._rowvals.get(s["id"]) != (vals, tags):
                    self.tree.item(s["id"], values=vals, tags=tags)
            else:
                self.tree.insert("", "end", iid=s["id"], tags=tags, values=vals)
            self._rowvals[s["id"]] = (vals, tags)
        live = [v for v in self.engine.status.values() if v.startswith("⬇")]
        if self.updating:
            self.l_state.configure(text="● " + (getattr(self, "_upd_text", "") or "Updating..."),
                                   text_color=ACCENT)
        elif self.engine.running:
            self.l_state.configure(text="● " + (live[0] if live else "Working..."), text_color=PINK)
        else:
            self.l_state.configure(text="● Ready", text_color=GREEN)


    # ------------------------------------------------------------ actions
    def add_src(self):
        SourceDialog(self)

    def import_files(self):
        ImportDialog(self)

    def run_import(self, files, root):
        """Notepad link files -> creators (folder = file ka naam, upar khaali line tak ki links ho chuki)."""
        def work():
            self.log(f"📄 Importing {len(files)} link file(s) into {root} ...")
            ok, upd, bad, failed = 0, 0, [], []
            from concurrent.futures import ThreadPoolExecutor
            lk = threading.Lock()

            def one(f):                              # kai files ek saath (YouTube channel dhoondne mein waqt lagta hai)
                nonlocal ok, upd
                try:
                    r = self.engine.import_link_file(f, root)
                    with lk:
                        ok += 1
                        upd += 0 if r["new"] else 1
                    self.after(0, self.refresh)
                    self.log(f"   ✓ {r['name']}  ({'' if str(r['handle']).startswith('@') else '@'}{r['handle']}) — {r['total']} links: {r['done']} already downloaded, "
                             f"{r['left']} left" + ("" if r["existed"] else "  [new folder made]") +
                             ("" if r["new"] else "  [creator updated]"))
                except Exception as e:
                    self.log(f"   ✗ {os.path.basename(f)}: {e}")
                    with lk:
                        bad.append((os.path.basename(f), str(e)[:140]))
                        failed.append(f)
            with ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(one, files))
            self.log(f"■ Import done: {ok}/{len(files)} file(s). Select them and press Fill Selected to start.")
            msg = f"Imported {ok} of {len(files)} file(s)." + (f" ({upd} were already in the list and were updated.)"
                                                              if upd else "")
            self.store.settings["import_failed"] = failed      # agli dafa khud chune hue milein
            self.store.save()
            if bad:
                msg += "\n\nNot imported:\n" + "\n".join(f"• {n}: {why}" for n, why in bad[:15])
                msg += f"\n\nTry these {len(failed)} file(s) again now?"

            def show():
                self.refresh()
                if failed:
                    if messagebox.askyesno("Import Links", msg, parent=self):
                        self.run_import(list(failed), root)
                else:
                    messagebox.showinfo("Import Links", msg, parent=self)
            self.after(0, show)
        threading.Thread(target=work, daemon=True).start()

    def fix_videos(self):
        srcs = self.selected()
        if not srcs:
            return messagebox.showinfo(core.APP_NAME, "Select pages first (tick or right-click a row).")
        names = [os.path.basename(os.path.normpath(x["folder"])) for x in srcs]
        shown = "\n".join("• " + n for n in names[:12]) + (f"\n… and {len(names) - 12} more" if len(names) > 12 else "")
        if not messagebox.askyesno("Fix videos", f"Fix videos in these {len(srcs)} page(s)?\n\n{shown}\n\n"
                                   "Only videos that don't play in LDPlayer are converted. Names stay the same.\n"
                                   "(To fix only some pages: untick the others first.)", parent=self):
            return
        self._user_task(lambda: self.engine.fix_videos(srcs), "Fix videos")

    def redo_low_quality(self):
        srcs = self.selected()
        if not srcs:
            return messagebox.showinfo(core.APP_NAME, "Select pages first (tick or right-click a row).")
        names = [os.path.basename(os.path.normpath(x["folder"])) for x in srcs]
        shown = "\n".join("• " + n for n in names[:12]) + (f"\n… and {len(names) - 12} more" if len(names) > 12 else "")
        if not messagebox.askyesno("Replace low quality", f"Pages:\n\n{shown}\n\n"
                                   "Videos below 720p (e.g. 576p) will be moved to a '_low_quality' folder inside "
                                   "the page folder (not deleted).\nThen the folder is filled again with new videos "
                                   "in full quality (1080p).\n\nContinue?", parent=self):
            return
        ids = [x["id"] for x in srcs]

        def job():
            if self.engine.move_low_quality(srcs):
                self.engine.run(ids=ids, force=True)
        self._user_task(job, "Replace low quality")

    def export_links(self):
        """Har page ki links Notepad file mein: upar download ho chuki, khaali line, neeche baqi (Import wala format)."""
        srcs = self.selected()
        if not srcs:
            return messagebox.showinfo(core.APP_NAME, "Select pages first (tick or right-click a row).")
        d = filedialog.askdirectory(parent=self, title="Folder to save the link files (.txt)",
                                    initialdir=self.store.settings.get("import_files_dir") or None)
        if not d:
            return
        n_ok, empty = 0, []
        for s in srcs:
            cache = s.get("link_cache") or []
            if not cache:
                empty.append(os.path.basename(os.path.normpath(s["folder"])))
                continue
            done = set(map(str, s.get("done_ids") or []))
            got = [u for k, u in cache if str(k) in done]
            left = [u for k, u in cache if str(k) not in done]
            name = os.path.basename(os.path.normpath(s["folder"])) or "page"
            try:
                with open(os.path.join(d, name + ".txt"), "w", encoding="utf-8") as f:      # Import wala format
                    f.write("\n".join(got) + "\n\n" + "\n".join(left) + "\n")
                with open(os.path.join(d, name + " - downloaded.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join(got) + "\n")                                      # sirf jo lag chuki
                with open(os.path.join(d, name + " - remaining.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join(left) + "\n")                                     # sirf jo baqi hain
                n_ok += 1
                self.log(f"📤 {name}.txt — {len(got)} downloaded + {len(left)} left")
            except OSError as e:
                self.log(f"✗ {name}: {e}")
        msg = (f"Saved links of {n_ok} page(s) in:\n{d}\n\nFor each page 3 files:\n"
               "• Name.txt — all links (downloaded on top, empty line, then the rest)\n"
               "• Name - downloaded.txt — only links already downloaded\n"
               "• Name - remaining.txt — only links not downloaded yet")
        if empty:
            msg += ("\n\nNo saved link list yet (check/fill them once first):\n" + ", ".join(empty[:10]))
        messagebox.showinfo("Export links", msg, parent=self)

    def edit_src(self):
        s = self.selected()
        if not s:
            return messagebox.showinfo(core.APP_NAME, "Select a creator from the list first.")
        SourceDialog(self, s[0])

    def del_src(self):
        s = self.selected()
        if not s:
            return
        names = ", ".join(os.path.basename(x["folder"]) for x in s)
        if messagebox.askyesno(core.APP_NAME, f"Remove from list?\n{names}\n\n(Folders and videos will NOT be deleted.)"):
            for x in s:
                self.store.remove_source(x["id"])
            self.refresh()

    def open_folder(self):
        s = self.selected()
        if s and os.path.isdir(s[0]["folder"]):
            os.startfile(s[0]["folder"])

    def _user_task(self, fn, label):
        """Aap ka hukum pehle: chalta kaam roko, aap ka kaam karo, phir pehla kaam wahin se dobara."""
        def worker():
            resume = None
            if self.engine.running:
                resume = {k: v for k, v in (getattr(self.engine, "current_job", None) or {}).items() if v}
                self.log(f"⏸ Pausing current work for: {label} (it will continue after).")
                self.engine.stop()
                t = time.time()
                while self.engine.running and time.time() - t < 120:
                    time.sleep(0.5)
            try:
                fn()
            finally:
                if resume and not self.engine.locked and not self.restart_pending:
                    self.log("▶ Continuing the earlier work...")
                    self.engine.run(**resume)
                elif resume and self.restart_pending:
                    self.store.settings["resume_job"] = resume
                    self.store.save()
        threading.Thread(target=worker, daemon=True).start()

    def check_all(self):
        self._user_task(lambda: self.engine.run(force=True), "Check All")   # hath se: sab ko poore stock tak

    def fill_selected(self):
        s = self.selected()
        if not s:
            return messagebox.showinfo(core.APP_NAME, "Select creators first (hold Ctrl to select multiple).")
        ids = [x["id"] for x in s]
        self._user_task(lambda: self.engine.run(ids=ids, force=True), "Fill Selected")

    def tt_login(self, ask=True):
        if ask and not messagebox.askyesno(core.APP_NAME, "A Chrome window will open on the TikTok login page.\n\n"
                                   "Log in once (easiest: 'Use QR code' and scan with the TikTok app on your phone).\n"
                                   "You can use any TikTok account — it is only used to see creators' video lists.\n\n"
                                   "Continue?"):
            return

        def work():
            ok = self.engine.tiktok_login()
            self.after(0, lambda: (self.log("✓ TikTok login saved." if ok else "✗ TikTok login not finished."),
                                   self._sync_prof_box()))
        self._user_task(work, "TikTok Login")

    def _sync_prof_box(self):
        try:
            self.o_prof.set(self.store.settings.get("chrome_profile") or "(app's own)")
        except Exception:
            pass

    def rename_ai(self):
        st = self.store.settings
        if not core.danish_ai.has_key(st):
            messagebox.showinfo(core.APP_NAME, "First set up AI Names (paste your Claude or Gemini key).")
            return AIDialog(self)
        s = self.selected()
        if not s:
            return messagebox.showinfo(core.APP_NAME, "Select creators first (hold Ctrl to select multiple).")
        names = ", ".join(os.path.basename(x["folder"]) for x in s)
        if messagebox.askyesno(core.APP_NAME, f"Give new AI names to the videos already in:\n{names}\n\n"
                               f"Only videos whose name is just hashtags (or a number) will be renamed.\n"
                               f"Videos with real names stay the same."):
            ids = [x["id"] for x in s]
            self._user_task(lambda: self.engine.run(ids=ids, rename=True), "Rename with AI")

    # ------------------------------------------------------------ updates
    def _set_update_token(self):
        """Private repo ka GitHub token — har PC par aik dafa."""
        from tkinter import simpledialog
        has = bool(core.update_token())
        t = simpledialog.askstring(
            core.APP_NAME,
            "Paste the GitHub token for updates (private repo).\n"
            + ("A token is already set. Leave empty to remove it." if has else "No token set yet."),
            show="*", parent=self)
        if t is None:
            return
        t = t.strip()
        try:
            if t:
                with open(core.UPDATE_TOKEN_FILE, "w", encoding="utf-8") as f:
                    f.write(t)
            elif os.path.exists(core.UPDATE_TOKEN_FILE):
                os.remove(core.UPDATE_TOKEN_FILE)
        except Exception as e:
            return messagebox.showerror(core.APP_NAME, str(e), parent=self)
        if not t:
            return self.log("🔐 Update token removed.")
        self.log("🔐 Testing update token...")

        def test():
            try:
                req = urllib.request.Request(
                    f"https://api.github.com/repos/{core.GITHUB_USER}/{core.GITHUB_REPO}",
                    headers={"User-Agent": "DanishDownloader", "Authorization": f"Bearer {t}"})
                urllib.request.urlopen(req, timeout=15).read()
                self.log("   ✓ Token OK — updates now come from the private repo.")
            except Exception as e:
                self.log(f"   ✗ Token not working: {e}")
        threading.Thread(target=test, daemon=True).start()

    def do_update(self):
        if self.updating:
            return
        self.log("⬆ Checking for updates...")
        self._user_task(lambda: self._update_worker(manual=True), "Check for Updates")

    def _ensure_cffi(self):
        """TikTok ke liye 'browser jaisa' banne wali library (ek dafa khud install)."""
        try:
            import playwright  # noqa
            has_pw = True
        except ImportError:
            has_pw = False
        if (core.IMPERSONATE is not None and has_pw and core.DENO_PATH) or getattr(sys, "frozen", False):
            return
        self.log("⬇ Installing helpers for TikTok + YouTube (one time, 1-3 minutes)...")
        try:
            r = subprocess.run([self._python(), "-m", "pip", "install", "--upgrade", "yt-dlp[default,curl-cffi]",
                                "playwright", "deno", "pillow"],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
            if r.returncode == 0:
                self.log("✓ Browser-mode installed. Restarting to use it...")
                self.restart_pending = core.VERSION
            else:
                self.log("✗ Browser-mode install failed: " + (r.stderr or "").strip()[-150:])
        except Exception as e:
            self.log(f"✗ Browser-mode install failed: {e}")

    def _auto_update_loop(self):
        self._ensure_cffi()
        time.sleep(20)
        last_app = 0.0
        while True:
            s = self.store.settings
            if s.get("auto_update", True) and not self.engine.running and not self.updating \
                    and time.time() - last_app >= APP_UPDATE_EVERY:
                last_app = time.time()
                self._update_worker(manual=False)
            time.sleep(300)

    def _python(self):
        py = sys.executable
        if py.lower().endswith("pythonw.exe"):
            alt = py[:-11] + "python.exe"
            if os.path.exists(alt):
                return alt
        return py

    def _update_ytdlp(self, manual):
        if getattr(sys, "frozen", False):
            return
        s = self.store.settings
        if not manual and time.time() - float(s.get("last_ytdlp_update", 0)) < YTDLP_UPDATE_EVERY:
            return
        self._upd_text = "Updating video engine (yt-dlp)..."
        try:
            r = subprocess.run([self._python(), "-m", "pip", "install", "--upgrade", "yt-dlp[default,curl-cffi]"],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
            if r.returncode == 0:
                s["last_ytdlp_update"] = time.time()
                self.store.save()
                if manual or "Successfully installed" in r.stdout:
                    self.log("   ✓ yt-dlp is up to date.")
            else:
                self.log("   ✗ yt-dlp update failed (check internet).")
        except Exception as e:
            self.log(f"   ✗ yt-dlp update: {e}")

    def _fetch(self, name, on_bytes=None, src=None):
        """Pehle GitHub API (foran taaza, cache nahi), phir raw. on_bytes(n) = itne bytes aur aa gaye."""
        def read(resp):
            out = bytearray()
            while True:
                chunk = resp.read(16384)
                if not chunk:
                    return bytes(out)
                out += chunk
                if on_bytes:
                    on_bytes(len(chunk))
        last = None
        # src = jis repo se version.json aaya — baqi files bhi usi se (versions mix na hon)
        for owner, tok in ([src] if src else core.update_sources()):
            try:
                api = (f"https://api.github.com/repos/{owner}/{core.GITHUB_REPO}/contents/"
                       f"{core.GITHUB_FOLDER}/{name}?ref=main")
                h = {"User-Agent": "DanishDownloader", "Accept": "application/vnd.github.raw"}
                if tok:
                    h["Authorization"] = f"Bearer {tok}"
                data = read(urllib.request.urlopen(urllib.request.Request(api, headers=h), timeout=40))
                self._upd_src = (owner, tok)
                return data
            except Exception as e:
                last = e
            if not tok and owner == core.OLD_GITHUB_USER:
                for base in core.UPDATE_BASES:
                    try:
                        data = read(urllib.request.urlopen(f"{base}{name}?t={int(time.time())}", timeout=40))
                        self._upd_src = (owner, tok)
                        return data
                    except Exception as e:
                        last = e
        raise last or RuntimeError("no update source")

    def _update_worker(self, manual=False):
        with self._upd_lock:                 # do update ek saath na chalein
            if self.updating:
                return
            self.updating = True
        try:
            self._update_ytdlp(manual)
            self._upd_text = "Checking for updates..."
            try:
                info = json.loads(self._fetch("version.json").decode("utf-8"))
                src = getattr(self, "_upd_src", None)
            except Exception as e:
                if manual:
                    self.log(f"   ✗ Could not reach GitHub update ({e}). Are the files uploaded to "
                             f"{core.GITHUB_USER}/{core.GITHUB_REPO}/{core.GITHUB_FOLDER}?")
                return
            remote = str(info.get("version", "0"))
            if self._ver(remote) <= self._ver(core.VERSION):
                if manual:
                    self.log(f"   ✓ You have the latest version (v{core.VERSION}).")
                return
            if getattr(sys, "frozen", False):
                self.log(f"   ℹ New version v{remote} available. Rebuild the EXE to get it.")
                return
            self.log(f"   New version v{remote} found, downloading...")
            self._upd_logged, self._upd_pct = set(), -1
            new = {}
            try:
                files = info.get("files", ["danish_core.py", "danish_downloader.py"])
                sizes = info.get("sizes") or {}
                total = sum(int(sizes.get(f, 30000)) for f in files) or 1
                got = [0]

                def on_bytes(n):
                    got[0] += n
                    self._upd_prog(remote, min(got[0], total), total)
                for fn in files:
                    data = self._fetch(fn, on_bytes, src)
                    if fn.endswith(".py"):
                        compile(data, fn, "exec")   # refuse a broken file
                    new[fn] = data
            except Exception as e:
                self.log(f"   ✗ Update download failed: {e}")
                return
            self._upd_prog(remote, 1, 1)
            for fn, data in new.items():
                path = os.path.join(core.BASE_DIR, os.path.basename(fn))
                try:
                    with open(path, "rb") as f:
                        if f.read() == data:
                            continue                 # same file: mat chhedo (icon blank nahi hoga)
                except OSError:
                    pass
                if os.path.exists(path):
                    shutil.copy(path, path + ".old")
                with open(path + ".new", "wb") as f:
                    f.write(data)
                os.replace(path + ".new", path)
            self.log(f"   ✓ Version v{remote} installed. {info.get('notes', '')}")
            self.restart_pending = remote        # restart jab koi kaam na chal raha ho (pehla kaam restart ke baad)
            if manual:
                self.log("⟳ Restarting in a few seconds to use the new version...")
        finally:
            self.updating = False
            self._upd_text = ""
            self._upd_logged = set()

    def _upd_prog(self, remote, done, total):
        """Update kitna hua: upar status mein % (har lamha), log mein har 10% par ek line."""
        pct = int(done * 100 / max(total, 1))
        if pct == getattr(self, "_upd_pct", -1):
            return
        self._upd_pct = pct
        self._upd_text = f"Updating v{remote}... {pct}%"
        logged = getattr(self, "_upd_logged", set())
        step = pct // 10 * 10
        if step and step not in logged:
            logged.add(step)
            self.log(f"   ↓ Downloading update v{remote}: {step}%")
        self._upd_logged = logged
        self.after(0, lambda t=self._upd_text: self.l_state.configure(text="● " + t, text_color=ACCENT))

    @staticmethod
    def _ver(v):
        try:
            return tuple(int(x) for x in str(v).split("."))
        except ValueError:
            return (0,)

    def _ask_restart(self, remote):
        if messagebox.askyesno(core.APP_NAME, f"Updated to v{remote}!\nRestart now?"):
            self._restart()

    # ---- band karne par downloads chalte rahein (4K Downloader ki tarah tray mein)
    def _busy(self):
        return self.engine.running or any(not r.finished for r in getattr(self, "dl_rows", []))

    def on_close(self):
        if not self._busy():
            return self._quit()
        self.withdraw()
        self.log("▾ Window closed — downloads continue in the background (tray icon near the clock).")
        if not self._tray_start():
            self.deiconify()
            self.iconify()

    def _tray_start(self):
        if self._tray:
            return True
        try:
            import pystray
            from PIL import Image as _Im
        except ImportError:
            threading.Thread(target=lambda: subprocess.run([self._python(), "-m", "pip", "install", "pystray"],
                             capture_output=True, creationflags=NO_WINDOW), daemon=True).start()
            return False
        try:
            img = _Im.open(ICON) if os.path.exists(ICON) else _Im.new("RGB", (64, 64), (60, 180, 120))
            menu = pystray.Menu(pystray.MenuItem("Open Danish Downloader", lambda *a: self.after(0, self.show_window),
                                                 default=True),
                                pystray.MenuItem("Quit (stop downloads)", lambda *a: self.after(0, self._quit)))
            self._tray = pystray.Icon("DanishDownloader", img, core.APP_NAME, menu)
            threading.Thread(target=self._tray.run, daemon=True).start()
            self.after(3000, self._tray_watch)
            return True
        except Exception as e:
            self.log(f"⚠ Tray icon failed: {e}")
            self._tray = None
            return False

    def _tray_watch(self):
        """Sab downloads khatam aur window chhupi hui -> app khud band."""
        if not self._tray:
            return
        if self.state() == "withdrawn" and not self._busy():
            self.log("✓ All downloads finished — closing.")
            return self._quit()
        if self._tray:
            self._tray.title = f"{core.APP_NAME} — {self.l_dl.cget('text') or 'working...'}"
        self.after(3000, self._tray_watch)

    def show_window(self):
        if self._tray:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        self.deiconify()
        try:
            self.state("zoomed")
        except Exception:
            pass
        self.lift()
        self.focus_force()

    def _quit(self):
        if self._tray:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        try:
            self.engine.stop_event.set()
        except Exception:
            pass
        self.destroy()
        os._exit(0)

    def _single_instance_server(self):
        import socket
        try:                                # pystray pehle se tayyar rahe (tray ke liye)
            import pystray  # noqa
        except ImportError:
            if not getattr(sys, "frozen", False):
                subprocess.run([self._python(), "-m", "pip", "install", "pystray"],
                               capture_output=True, creationflags=NO_WINDOW)
        srv = None
        for _ in range(20):                 # restart ke waqt purani app abhi band ho rahi hoti hai
            try:
                srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv.bind(("127.0.0.1", SINGLE_PORT))
                srv.listen(2)
                break
            except OSError:
                srv = None
                time.sleep(1)
        if not srv:
            return
        while True:
            try:
                c, _ = srv.accept()
                if c.recv(16) == b"show":
                    self.after(0, self.show_window)
                c.close()
            except Exception:
                pass

    def _restart(self):
        if self._tray:
            try:
                self._tray.stop()
            except Exception:
                pass
        subprocess.Popen([sys.executable, os.path.join(core.BASE_DIR, "danish_downloader.py")], cwd=core.BASE_DIR,
                         env=dict(os.environ, DD_RESTART="1"))
        self.destroy()

    # ------------------------------------------------------------ settings
    def pick_cookies(self):
        f = filedialog.askopenfilename(title="Select cookies.txt", filetypes=[("Text", "*.txt"), ("All", "*.*")])
        self.store.settings["cookies_file"] = f or ""
        self.store.save()
        self.log("cookies.txt " + ("set: " + f if f else "removed"))

    def save_settings(self):
        s = self.store.settings
        try:
            s["check_hours"] = max(float(self.e_hours.get()), 0.25)
        except ValueError:
            pass
        s["parallel"] = int(self.o_par.get())
        s["cookies_browser"] = self.o_ck.get()
        s["quality"] = self.o_q.get()
        s["photos"] = bool(self.v_photos.get())
        try:
            s["text_size"] = int(self.o_ts.get())
        except Exception:
            pass
        s["show_browser"] = bool(self.v_showbr.get())
        pv = self.o_prof.get().strip()
        s["chrome_profile"] = "" if pv.startswith("(") else pv
        try:
            s["max_mb"] = max(float(self.e_mb.get()), 0)
        except ValueError:
            pass
        s["auto"] = bool(self.v_auto.get())
        s["auto_update"] = bool(self.v_autoupd.get())
        self.store.save()
        self.log(f"Settings saved: check every {s['check_hours']} h, {s['parallel']} parallel, "
                 f"quality: {s['quality']}, max {s['max_mb']:.0f} MB, cookies: {s['cookies_browser']}, auto check: {'ON' if s['auto'] else 'OFF'}, "
                 f"auto update: {'ON' if s['auto_update'] else 'OFF'}")


if __name__ == "__main__":
    import socket as _so
    try:                                    # pehle se chal rahi ho
        if os.environ.pop("DD_RESTART", None):
            raise OSError                   # (tray mein) to wahi khol do
        _c = _so.create_connection(("127.0.0.1", SINGLE_PORT), timeout=1)
        _c.sendall(b"show")
        _c.close()
        sys.exit(0)
    except OSError:
        pass
    App().mainloop()
