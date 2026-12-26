"""
Desktop UI for the audio / video downloader (dowloader.py): Spotify, YouTube or any other link.

Run:  python gui.py
"""

import os
import queue
import random
import shutil
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import dowloader as dl
import organizer

BG = "#121212"
PANEL = "#1e1e1e"
FG = "#ffffff"
MUTED = "#b3b3b3"
GREEN = "#1db954"
RED = "#e05656"
YELLOW = "#e0b356"
BLUE = "#4fa3ff"

SEARCH_OPTIONS = ["YouTube Music → YouTube", "YouTube → YouTube Music"]
SOURCES = {"spotify": "Spotify", "youtube": "YouTube", "other": "Other link"}
KINDS = {"audio": "Audio", "video": "Video"}
HINTS = {
    "spotify": "Finds every song of a Spotify playlist, album or track on YouTube Music / YouTube "
               "and saves it as an audio file.",
    "youtube": "Downloads a YouTube video, playlist or channel as audio or video.",
    "other": "Downloads audio or video from a link on almost any site (SoundCloud, Vimeo, TikTok, "
             "X, Instagram, Facebook, direct file links…).",
}
PLACEHOLDERS = {
    "spotify": "Paste a Spotify playlist, album or track link to start.",
    "youtube": "Paste a YouTube video, playlist or channel link to start.",
    "other": "Paste a link from any site to start.",
}
STATUS_COLORS = {"weak": YELLOW, "ok": GREEN, "skipped": MUTED, "downloading": "#4fa3ff", "failed": RED, "waiting": MUTED}


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Media Downloader")
        self.geometry("1100x640")
        self.minsize(720, 480)
        self.configure(bg=BG)

        self.events: queue.Queue = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker: threading.Thread | None = None
        self.out_dir = ""

        self.link_var = tk.StringVar()
        self.folder_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Downloads", "Media Downloader"))
        self.source_var = tk.StringVar(value="spotify")
        self.kind_var = tk.StringVar(value="audio")
        self.format_var = tk.StringVar(value="mp3")
        self.quality_var = tk.StringVar(value="320")
        self.search_var = tk.StringVar(value=SEARCH_OPTIONS[0])
        self.status_var = tk.StringVar()
        self.hint_var = tk.StringVar()
        self.labels: list[str] = []
        self.noun = "songs"
        # the format / quality picked for each type, so switching back keeps them
        self.choice = {"audio": ("mp3", "320"), "video": ("mp4", "Best")}
        self.shown_kind = "audio"

        self._style()
        self._build()
        self._update_mode()
        self.after(100, self._poll_events)

    # ------------------------------------------------------------------ UI --
    def _style(self) -> None:
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10))
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Title.TLabel", font=("Segoe UI Semibold", 18))
        s.configure("Warn.TLabel", foreground=YELLOW)
        s.configure("Good.TLabel", foreground=GREEN)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("Panel.TLabel", background=PANEL, foreground=FG)
        s.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG, bordercolor="#333", padding=6)
        s.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG, arrowcolor=FG, padding=4)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        self.option_add("*TCombobox*Listbox.background", PANEL)
        self.option_add("*TCombobox*Listbox.foreground", FG)

        s.configure("TButton", background="#2a2a2a", foreground=FG, borderwidth=0, padding=(12, 6))
        s.map("TButton", background=[("active", "#3a3a3a"), ("disabled", "#1a1a1a")], foreground=[("disabled", "#555")])
        s.configure("Accent.TButton", background=GREEN, foreground="#000", font=("Segoe UI Semibold", 10))
        s.map("Accent.TButton", background=[("active", "#1ed760"), ("disabled", "#14532d")])
        # Segmented choice (Spotify | YouTube | Other link): radio buttons drawn as buttons
        s.configure("Seg.Toolbutton", background="#2a2a2a", foreground=FG, borderwidth=0, padding=(14, 6),
                    anchor="center")
        s.map("Seg.Toolbutton",
              background=[("disabled", "#1a1a1a"), ("selected", GREEN), ("active", "#3a3a3a")],
              foreground=[("disabled", "#555"), ("selected", "#000")])

        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=26, borderwidth=0)
        s.configure("Treeview.Heading", background="#2a2a2a", foreground=MUTED, borderwidth=0, font=("Segoe UI", 9))
        s.map("Treeview", background=[("selected", "#333")])
        s.configure("Horizontal.TProgressbar", background=GREEN, troughcolor=PANEL, borderwidth=0, thickness=8)
        s.configure("Item.Horizontal.TProgressbar", background=BLUE, troughcolor=PANEL, borderwidth=0, thickness=8)
        s.configure("Small.TLabel", foreground=MUTED, font=("Segoe UI", 9))
        for name in ("Opt.TRadiobutton", "Opt.TCheckbutton"):   # plain radio / check boxes on the dark theme
            s.configure(name, background=BG, foreground=FG, indicatorbackground=PANEL, indicatorforeground=GREEN,
                        focuscolor=BG)
            s.map(name, background=[("active", BG)], foreground=[("disabled", "#555")],
                  indicatorbackground=[("selected", PANEL), ("active", "#2a2a2a")])

    def _build(self) -> None:
        root = ttk.Frame(self, padding=20)
        root.pack(fill="both", expand=True)

        header = ttk.Frame(root)
        header.pack(fill="x")
        ttk.Label(header, text="Media Downloader", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text="YouTube login…", command=self._open_youtube_login).pack(side="right")
        self.yt_label = ttk.Label(header)
        self.yt_label.pack(side="right", padx=(10, 10))
        self._refresh_youtube_label()
        self.api_box = ttk.Frame(header)   # only shown for Spotify
        ttk.Button(self.api_box, text="Spotify API…", command=self._open_api_settings).pack(side="right")
        self.api_label = ttk.Label(self.api_box)
        self.api_label.pack(side="right", padx=10)
        self._refresh_api_label()
        ttk.Label(root, textvariable=self.hint_var, style="Muted.TLabel").pack(anchor="w", pady=(0, 14))

        # What to download: source + audio / video
        row = ttk.Frame(root)
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text="Source", width=8).pack(side="left")
        self.source_btns = []
        for key, text in SOURCES.items():
            b = ttk.Radiobutton(row, text=text, value=key, variable=self.source_var, style="Seg.Toolbutton",
                                command=self._update_mode, width=10)
            b.pack(side="left", padx=(0, 2))
            self.source_btns.append(b)
        ttk.Label(row, text="Type").pack(side="left", padx=(24, 6))
        self.kind_btns = {}
        for key, text in KINDS.items():
            b = ttk.Radiobutton(row, text=text, value=key, variable=self.kind_var, style="Seg.Toolbutton",
                                command=self._update_mode, width=8)
            b.pack(side="left", padx=(0, 2))
            self.kind_btns[key] = b
        self.kind_note = ttk.Label(row, style="Muted.TLabel")
        self.kind_note.pack(side="left", padx=(10, 0))

        # Link row
        row = ttk.Frame(root)
        row.pack(fill="x")
        ttk.Label(row, text="Link", width=8).pack(side="left")
        self.link_entry = ttk.Entry(row, textvariable=self.link_var)
        self.link_entry.pack(side="left", fill="x", expand=True)
        self.link_entry.bind("<Return>", lambda _: self.start())
        ttk.Button(row, text="Paste", command=self._paste).pack(side="left", padx=(8, 0))

        # Folder row
        row = ttk.Frame(root)
        row.pack(fill="x", pady=8)
        ttk.Label(row, text="Save to", width=8).pack(side="left")
        ttk.Entry(row, textvariable=self.folder_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self._browse).pack(side="left", padx=(8, 0))
        self.organize_btn = ttk.Button(row, text="Organize songs…", command=self._open_organizer)
        self.organize_btn.pack(side="left", padx=(8, 0))

        # Options + actions row
        row = ttk.Frame(root)
        row.pack(fill="x", pady=(0, 12))
        ttk.Label(row, text="Format", width=8).pack(side="left")
        self.format_box = ttk.Combobox(row, textvariable=self.format_var, state="readonly", width=7)
        self.format_box.pack(side="left")
        ttk.Label(row, text="Quality").pack(side="left", padx=(16, 6))
        self.quality_box = ttk.Combobox(row, textvariable=self.quality_var, state="readonly", width=6)
        self.quality_box.pack(side="left")
        self.unit_label = ttk.Label(row, style="Muted.TLabel")
        self.unit_label.pack(side="left", padx=(4, 0))
        self.search_box = ttk.Frame(row)   # only shown for Spotify
        ttk.Label(self.search_box, text="Search").pack(side="left", padx=(16, 6))
        ttk.Combobox(self.search_box, textvariable=self.search_var, values=SEARCH_OPTIONS,
                     state="readonly", width=24).pack(side="left")

        self.open_btn = ttk.Button(row, text="Open folder", command=self._open_folder, state="disabled")
        self.open_btn.pack(side="right")
        self.stop_btn = ttk.Button(row, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="right", padx=8)
        self.start_btn = ttk.Button(row, text="Download", style="Accent.TButton", command=self.start)
        self.start_btn.pack(side="right")

        # Progress + status (packed at the bottom first so they always stay visible):
        #   Current  [=====       ]  45% · 15.2 MB of 25.2 MB · 590 KB/s · 0:16 left   <- the file downloading now
        #   Overall  [=========== ]  12 of 535                                         <- the whole playlist
        ttk.Label(root, textvariable=self.status_var, style="Muted.TLabel").pack(side="bottom", anchor="w")
        bars = ttk.Frame(root)
        bars.pack(side="bottom", fill="x", pady=(12, 6))
        bars.columnconfigure(1, weight=1)
        ttk.Label(bars, text="Current", width=8).grid(row=0, column=0, sticky="w")
        self.item_bar = ttk.Progressbar(bars, mode="determinate", maximum=100,
                                        style="Item.Horizontal.TProgressbar")
        self.item_bar.grid(row=0, column=1, sticky="we")
        self.item_text = ttk.Label(bars, style="Small.TLabel", width=52)
        self.item_text.grid(row=0, column=2, sticky="w", padx=(10, 0))
        ttk.Label(bars, text="Overall", width=8).grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.progress = ttk.Progressbar(bars, mode="determinate")
        self.progress.grid(row=1, column=1, sticky="we", pady=(6, 0))
        self.overall_text = ttk.Label(bars, style="Small.TLabel", width=52)
        self.overall_text.grid(row=1, column=2, sticky="w", padx=(10, 0), pady=(6, 0))
        self.item_busy = False   # the bar is sliding back and forth: size not known yet

        # Warning banner (hidden until needed)
        self.notice = ttk.Label(root, style="Warn.TLabel", wraplength=1000, justify="left")

        # Track table
        table = ttk.Frame(root)
        table.pack(fill="both", expand=True)
        self.table = table
        cols = ("n", "title", "artist", "status")
        self.tree = ttk.Treeview(table, columns=cols, show="headings", selectmode="browse")
        for col, text, width, stretch in (("n", "#", 40, False), ("title", "Title", 320, True),
                                          ("artist", "Artist", 240, True), ("status", "Status", 230, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        for tag, color in STATUS_COLORS.items():
            self.tree.tag_configure(tag, foreground=color)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")


    # ------------------------------------------------------------- actions --
    def _paste(self) -> None:
        try:
            self.link_var.set(self.clipboard_get().strip())
        except tk.TclError:
            pass

    def _browse(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.folder_var.get() or os.path.expanduser("~"))
        if folder:
            self.folder_var.set(folder)

    def _open_folder(self) -> None:
        path = self.out_dir or self.folder_var.get()
        if os.path.isdir(path):
            os.startfile(path)

    def _open_organizer(self) -> None:
        Organizer(self)

    def _set_running(self, running: bool) -> None:
        self.organize_btn.configure(state="disabled" if running else "normal")   # don't rename files in use
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.link_entry.configure(state="disabled" if running else "normal")
        for b in self.source_btns:
            b.configure(state="disabled" if running else "normal")
        if running:
            for b in self.kind_btns.values():
                b.configure(state="disabled")
        else:
            self._update_mode()

    def _update_mode(self) -> None:
        """Show the options that fit the chosen source and type."""
        source = self.source_var.get()
        if source == "spotify":
            self.kind_var.set("audio")   # Spotify songs are found on YouTube Music as audio
        kind = self.kind_var.get()
        self.kind_btns["video"].configure(state="disabled" if source == "spotify" else "normal")
        self.kind_btns["audio"].configure(state="normal")
        self.kind_note.configure(text="Spotify: audio only" if source == "spotify" else "")

        if kind != self.shown_kind:   # remember the old type's choice, bring back this one's
            self.choice[self.shown_kind] = (self.format_var.get(), self.quality_var.get())
            self.shown_kind = kind
            self.format_var.set(self.choice[kind][0])
            self.quality_var.set(self.choice[kind][1])
        if kind == "video":
            self.format_box.configure(values=dl.VIDEO_FORMATS)
            self.quality_box.configure(values=["Best"] + [f"{q}p" for q in dl.VIDEO_QUALITIES[1:]])
            self.unit_label.configure(text="")
        else:
            self.format_box.configure(values=dl.AUDIO_FORMATS)
            self.quality_box.configure(values=dl.AUDIO_QUALITIES)
            self.unit_label.configure(text="kbps")

        if source == "spotify":
            self.search_box.pack(side="left")
            self.api_box.pack(side="right")
        else:
            self.search_box.pack_forget()
            self.api_box.pack_forget()
        self.hint_var.set(HINTS[source])
        self.tree.heading("artist", text="Artist" if source == "spotify" else "Channel / uploader")
        if not (self.worker and self.worker.is_alive()) and not self.tree.get_children():
            self.status_var.set(PLACEHOLDERS[source])

    def _check_link(self, source: str, link: str) -> str | None:
        """A message when the link doesn't fit the chosen source."""
        if source == "spotify" and not dl.is_spotify_link(link):
            if dl.is_youtube_link(link):
                return "This is a YouTube link. Choose \u201cYouTube\u201d as the source."
            return "This isn't a Spotify link. Choose \u201cOther link\u201d for links from other sites."
        if source != "spotify" and dl.is_spotify_link(link):
            return "This is a Spotify link. Choose \u201cSpotify\u201d as the source."
        if source == "youtube" and not dl.is_youtube_link(link):
            return "This isn't a YouTube link. Choose \u201cOther link\u201d for links from other sites."
        return None

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        link = self.link_var.get().strip()
        source, kind = self.source_var.get(), self.kind_var.get()
        if not link:
            messagebox.showwarning("Missing link", "Paste a link first.")
            return
        problem = self._check_link(source, link)
        if problem:
            messagebox.showwarning("Wrong source", problem)
            return
        quality = self.quality_var.get().lower().removesuffix("p")   # "1080p" -> "1080", "Best" -> "best"
        if not shutil.which("ffmpeg"):
            messagebox.showerror("ffmpeg missing", "ffmpeg was not found on PATH.\nInstall it with: winget install ffmpeg")
            return

        self.tree.delete(*self.tree.get_children())
        self._show_notice("")
        self.progress.configure(value=0, maximum=1)
        self._item_progress(0, "")
        self.overall_text.configure(text="")
        self.stop_flag.clear()
        self._set_running(True)
        self.status_var.set("Reading the playlist from Spotify…" if source == "spotify" else "Reading the link…")
        self.worker = threading.Thread(
            target=self._run,
            args=(source, link, self.folder_var.get(), kind, self.format_var.get(), quality,
                  ["ytmusic", "youtube"] if self.search_var.get() == SEARCH_OPTIONS[0] else ["youtube", "ytmusic"]),
            daemon=True,
        )
        self.worker.start()

    def stop(self) -> None:
        self.stop_flag.set()
        self.stop_btn.configure(state="disabled")
        self.status_var.set("Stopping after the current download…")

    def _show_notice(self, text: str) -> None:
        if text:
            self.notice.configure(text=text, wraplength=max(self.winfo_width() - 60, 400))
            self.notice.pack(fill="x", pady=(0, 8), before=self.table)
        else:
            self.notice.pack_forget()

    def _refresh_api_label(self) -> None:
        if dl.get_credentials() and dl.is_logged_in():
            user = dl.load_config().get("user_name", "Spotify")
            self.api_label.configure(text=f"✓ Spotify: {user}", style="Good.TLabel")
        elif dl.get_credentials():
            self.api_label.configure(text="Spotify: log in for over 100 songs", style="Warn.TLabel")
        else:
            self.api_label.configure(text=f"Spotify: max {dl.EMBED_LIMIT} songs", style="Muted.TLabel")

    def _open_api_settings(self) -> None:
        ApiSettings(self)

    def _refresh_youtube_label(self) -> None:
        login = dl.youtube_login()
        if login:
            how = dl.BROWSERS.get(login.get("browser"), "cookies.txt")
            self.yt_label.configure(text=f"✓ YouTube: logged in ({how})", style="Good.TLabel")
        else:
            self.yt_label.configure(text="YouTube: not logged in", style="Muted.TLabel")

    def _open_youtube_login(self) -> None:
        YouTubeLogin(self)

    # -------------------------------------------------- background worker --
    def _run(self, source: str, link: str, folder: str, kind: str, fmt: str, quality: str,
             order: list[str]) -> None:
        """Runs in a thread; talks to the UI only through self.events."""
        info = lambda m: self.events.put(("info", m))
        warning = dl.refresh_youtube_login()   # newest cookies from the browser, if logged in that way
        if warning:
            self.events.put(("warn", warning))
        try:
            if source == "spotify":
                name, tracks = dl.get_tracks(link, log=info, warn=lambda m: self.events.put(("warn", m)))
                playlist = True
            else:
                name, tracks, playlist = dl.get_media(link, log=info)
        except dl.DownloaderError as e:
            self.events.put(("error", str(e)))
            return
        except Exception as e:
            self.events.put(("error", f"Could not read the link:\n{e}"))
            return
        if not tracks:
            self.events.put(("error", "Nothing to download was found at this link."))
            return

        # A playlist / album / channel gets its own folder; a single video goes straight into the folder.
        out_dir = os.path.join(folder, dl.INVALID_CHARS.sub("_", name).strip(" .")) if playlist else folder
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            self.events.put(("error", f"Could not create the folder {out_dir}:\n{e}"))
            return
        noun = "songs" if source == "spotify" else ("videos" if kind == "video" else "items")
        self.events.put(("tracks", name, out_dir, tracks, noun))

        ok = 0
        failed: list[tuple] = []   # (song or video, why it wasn't downloaded)

        def finish(stopped: bool) -> None:
            path = None
            if failed or not stopped:  # a stopped run keeps the old list of the songs it didn't reach
                try:
                    path = dl.save_failed(out_dir, failed)
                except OSError:
                    pass
            self.events.put(("done", ok, failed, stopped, path))

        # Downloads that go through YouTube: pause a little between them, YouTube blocks
        # computers that download one video right after the other for long.
        uses_youtube = source == "spotify" or dl.is_youtube_link(link)
        pause = uses_youtube and len(tracks) > 1 and dl.load_config().get("pause_between", True)
        blocked = 0            # YouTube "not a bot" errors in a row
        downloaded_last = False

        for i, track in enumerate(tracks):
            if pause and downloaded_last:
                wait = random.uniform(3, 7)
                self.events.put(("progress", i, 0, f"Waiting {wait:.0f} s before the next download…"))
                end = time.monotonic() + wait
                while time.monotonic() < end and not self.stop_flag.is_set():
                    time.sleep(0.1)
            if self.stop_flag.is_set():
                finish(True)
                return
            self.events.put(("status", i, "downloading", "Downloading…"))
            log = lambda msg, i=i: self.events.put(("status", i, "downloading", msg.strip().capitalize()))
            progress = lambda frac, text, i=i: self.events.put(("progress", i, frac, text))
            try:
                if source == "spotify":
                    result = dl.download_track(track, out_dir, fmt, quality, order, log=log, progress=progress)
                else:
                    result = dl.download_media(track, out_dir, kind, fmt, quality, log=log, progress=progress)
            except Exception as e:
                result = f"error: {dl._error_text(e)}"
            downloaded_last = result.startswith("ok")
            if result.startswith("ok"):
                ok += 1
                blocked = 0
                where = result[4:-1]  # "ok (YouTube Music)" -> "YouTube Music"
                self.events.put(("status", i, "ok", f"Done · {where}"))
            elif result.startswith("skipped"):
                ok += 1
                self.events.put(("status", i, "skipped", "Already exists"))
            else:
                why = result[0].upper() + result[1:]
                failed.append((track, why))
                self.events.put(("status", i, "failed", why))
                blocked = blocked + 1 if dl.is_bot_block(why) else 0
                if blocked >= 3:   # the rest would fail the same way: stop, so they can be tried later
                    self.events.put(("blocked", bool(dl.youtube_login())))
                    finish(True)
                    return
        finish(False)

    def _item_progress(self, frac: float | None, text: str) -> None:
        """Bar of the file downloading now: frac 0..1, or None to slide while the size is unknown."""
        if frac is None:
            if not self.item_busy:
                self.item_bar.configure(mode="indeterminate")
                self.item_bar.start(12)
                self.item_busy = True
        else:
            if self.item_busy:
                self.item_bar.stop()
                self.item_bar.configure(mode="determinate")
                self.item_busy = False
            self.item_bar.configure(value=frac * 100)
        self.item_text.configure(text=text)

    def _poll_events(self) -> None:
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def _handle(self, event: tuple) -> None:
        kind = event[0]
        if kind == "info":
            self.status_var.set(event[1])

        elif kind == "blocked":
            logged_in = event[1]
            text = ("YouTube has blocked downloads from this computer for now (\u201cconfirm you're not a "
                    "bot\u201d), so the download was stopped. ")
            if logged_in:
                text += ("Wait an hour or two and press Download again: what was already downloaded is "
                         "skipped. If it keeps happening, log in again with \u201cYouTube login…\u201d.")
            else:
                text += ("Log in with \u201cYouTube login…\u201d (top right) and press Download again: "
                         "what was already downloaded is skipped.")
            self._show_notice("⚠  " + text)

        elif kind == "warn":
            self._show_notice("⚠  " + event[1])

        elif kind == "error":
            self._set_running(False)
            self.status_var.set("Something went wrong.")
            messagebox.showerror("Error", event[1])

        elif kind == "tracks":
            _, name, out_dir, tracks, self.noun = event
            self.out_dir = out_dir
            self.open_btn.configure(state="normal")
            self.total = len(tracks)
            self.labels = [t.label for t in tracks]
            self.progress.configure(maximum=self.total, value=0)
            self.overall_text.configure(text=f"0 of {self.total} {self.noun}" if self.total > 1 else "0 of 1")
            for i, t in enumerate(tracks):
                self.tree.insert("", "end", iid=str(i), values=(i + 1, t.title, t.artist, "Waiting"), tags=("waiting",))
            self.status_var.set(f"{name} — {self.total} {self.noun}" if self.total > 1 else name)

        elif kind == "status":
            _, i, tag, text = event
            values = list(self.tree.item(str(i), "values"))
            values[3] = text
            self.tree.item(str(i), values=values, tags=(tag,))
            if tag == "downloading" and text == "Downloading…":
                self.tree.see(str(i))
                self.status_var.set(f"Downloading {i + 1} of {self.total}: {self.labels[i]}")
                self._item_progress(0, "Searching…" if self.noun == "songs" else "Starting…")
            elif tag != "downloading":
                # step() wraps back to 0 when full, so set the value directly
                self.progress.configure(value=float(self.progress["value"]) + 1)
                done = int(float(self.progress["value"]))
                self.overall_text.configure(text=f"{done} of {self.total} {self.noun}" if self.total > 1
                                            else f"{done} of 1")
                if tag == "failed":
                    self._item_progress(0, "Not downloaded")
                else:
                    self._item_progress(1, "Done" if tag == "ok" else "Already exists")

        elif kind == "progress":
            _, i, frac, text = event
            self._item_progress(frac, text)
            # the table row shows the percentage too
            values = list(self.tree.item(str(i), "values"))
            first = text.split(" · ")[0]
            pct = first if first.endswith("%") else ""
            values[3] = f"Downloading {pct}" if pct else text
            self.tree.item(str(i), values=values, tags=("downloading",))

        elif kind == "done":
            _, ok, failed, stopped, path = event
            self._set_running(False)
            msg = f"{'Stopped' if stopped else 'Finished'}: {ok} downloaded"
            if failed:
                msg += f", {len(failed)} not downloaded"
            self.status_var.set(msg + ".")
            if failed:
                FailedDialog(self, failed, path, self.noun)


class FailedDialog(tk.Toplevel):
    """Everything that wasn't downloaded, so the user can copy each one and look for it by hand."""

    def __init__(self, app: "App", failed: list, path: str | None, noun: str = "songs") -> None:
        super().__init__(app)
        self.title(f"{noun.capitalize()} not downloaded")
        self.configure(bg=BG)
        self.geometry(f"900x520+{app.winfo_rootx() + 60}+{app.winfo_rooty() + 50}")
        self.minsize(520, 300)
        self.transient(app)
        self.lines = [t.label for t, _ in failed]         # shown
        self.copies = [t.copy_text for t, _ in failed]    # copied: 'Artist - Title', or the link
        self.searches = [t.search_text for t, _ in failed]
        links = any(c != line for c, line in zip(self.copies, self.lines))

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=f"{len(failed)} {noun if len(failed) > 1 else noun.rstrip('s')} not downloaded",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text="Double-click a row (or select it and press Ctrl+C) to copy " +
                          ("its link." if links else "it, then paste it into YouTube."),
                  style="Muted.TLabel", justify="left").pack(anchor="w", pady=(4, 10))

        buttons = ttk.Frame(f)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        if path:
            ttk.Label(f, text=f"The list is also saved in {path}", style="Muted.TLabel",
                      font=("Segoe UI", 8), wraplength=840, justify="left").pack(side="bottom", anchor="w",
                                                                                  pady=(8, 0))

        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("n", "song", "why"), show="headings", selectmode="extended")
        for col, text, width, stretch in (("n", "#", 40, False), ("song", "Title", 420, True),
                                          ("why", "Reason", 360, True)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("copied", foreground=MUTED)
        for i, (line, (_, why)) in enumerate(zip(self.lines, failed)):
            self.tree.insert("", "end", iid=str(i), values=(i + 1, line, why))
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-Button-1>", lambda _: self._copy_selected())
        self.tree.bind("<Control-c>", lambda _: self._copy_selected())
        if self.lines:
            self.tree.selection_set("0")
            self.tree.focus("0")
        self.tree.focus_set()

        ttk.Button(buttons, text="Copy", style="Accent.TButton", command=self._copy_selected).pack(side="left")
        ttk.Button(buttons, text="Copy all", command=self._copy_all).pack(side="left", padx=8)
        ttk.Button(buttons, text="Search on YouTube", command=lambda: self._search("youtube")).pack(side="left")
        ttk.Button(buttons, text="Search on YouTube Music",
                   command=lambda: self._search("ytmusic")).pack(side="left", padx=8)
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="right")
        self.copied = ttk.Label(buttons, style="Good.TLabel")
        self.copied.pack(side="right", padx=8)
        self.bind("<Escape>", lambda _: self.destroy())

    def _selected(self) -> list[int]:
        return sorted(int(iid) for iid in self.tree.selection())

    def _set_clipboard(self, text: str, note: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.copied.configure(text=note)

    def _copy_selected(self) -> None:
        rows = self._selected()
        if not rows:
            return
        self._set_clipboard("\n".join(self.copies[i] for i in rows),
                            f"Copied: {self.copies[rows[0]][:60]}" if len(rows) == 1 else f"Copied {len(rows)}")
        for i in rows:  # grey out what was already copied, so it's easy to see where you are
            self.tree.item(str(i), tags=("copied",))

    def _copy_all(self) -> None:
        self._set_clipboard("\n".join(self.copies), f"Copied all {len(self.copies)}")

    def _search(self, site: str) -> None:
        from urllib.parse import quote_plus

        base = {"youtube": "https://www.youtube.com/results?search_query=",
                "ytmusic": "https://music.youtube.com/search?q="}[site]
        for i in self._selected()[:10]:  # don't open dozens of tabs by accident
            webbrowser.open(base + quote_plus(self.searches[i]))


class Organizer(tk.Toplevel):
    """Order the songs of some folders by the date they were added and name them by title only."""

    def __init__(self, app: "App") -> None:
        super().__init__(app)
        self.title("Organize songs")
        self.configure(bg=BG)
        self.geometry(f"1000x620+{app.winfo_rootx() + 40}+{app.winfo_rooty() + 20}")
        self.minsize(700, 460)
        self.transient(app)
        self.grab_set()

        self.folders: list[str] = []
        self.songs: list[organizer.Song] = []
        self.changes: list[tuple[str, str]] = []   # (old path, new path) shown in the preview
        self.undo_pairs: list[tuple[str, str]] = []
        self.scan_id = 0                           # only the newest scan's result is shown
        self.sub_var = tk.BooleanVar(value=True)
        self.number_var = tk.BooleanVar(value=True)

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Organize songs", style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text="Sorts the songs of each folder by the date and time they were added, oldest first, and "
                          "renames them to their title, without the artist.",
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 10))

        row = ttk.Frame(f)
        row.pack(fill="x")
        self.folder_list = tk.Listbox(row, height=4, bg=PANEL, fg=FG, selectbackground="#333", selectforeground=FG,
                                      borderwidth=0, highlightthickness=0, font=("Segoe UI", 10),
                                      selectmode="extended")
        self.folder_list.pack(side="left", fill="both", expand=True)
        side = ttk.Frame(row)
        side.pack(side="left", padx=(8, 0), anchor="n")
        self.add_btn = ttk.Button(side, text="Add folder…", command=self._add)
        self.add_btn.pack(fill="x")
        self.remove_btn = ttk.Button(side, text="Remove", command=self._remove)
        self.remove_btn.pack(fill="x", pady=(6, 0))

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 8))
        ttk.Checkbutton(row, text="Include subfolders", variable=self.sub_var, style="Opt.TCheckbutton",
                        command=self._scan).pack(side="left")
        ttk.Checkbutton(row, text="Number in front of the title (keeps the order in the folder)",
                        variable=self.number_var, style="Opt.TCheckbutton",
                        command=self._preview).pack(side="left", padx=(20, 0))

        buttons = ttk.Frame(f)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        self.apply_btn = ttk.Button(buttons, text="Rename", style="Accent.TButton", command=self._apply)
        self.apply_btn.pack(side="left")
        self.undo_btn = ttk.Button(buttons, text="Undo", command=self._undo, state="disabled")
        self.undo_btn.pack(side="left", padx=8)
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="right")
        self.msg = ttk.Label(buttons, style="Muted.TLabel")
        self.msg.pack(side="left", padx=8)

        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("added", "old", "new", "folder"), show="headings",
                                 selectmode="browse")
        for col, text, width, stretch in (("added", "Added", 140, False), ("old", "Name now", 320, True),
                                          ("new", "New name", 300, True), ("folder", "Folder", 160, True)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("same", foreground=MUTED)
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.bind("<Escape>", lambda _: self.destroy())
        if app.out_dir and os.path.isdir(app.out_dir):   # what was just downloaded
            self._add_folder(app.out_dir)
        self._scan()

    def _add_folder(self, folder: str) -> None:
        folder = os.path.normpath(folder)
        if folder not in self.folders:
            self.folders.append(folder)
            self.folder_list.insert("end", folder)

    def _add(self) -> None:
        start = self.folders[-1] if self.folders else self.master.folder_var.get()
        folder = filedialog.askdirectory(parent=self, title="Choose a folder with songs", initialdir=start)
        if folder:
            self._add_folder(folder)
            self._scan()

    def _remove(self) -> None:
        for i in reversed(self.folder_list.curselection()):
            self.folder_list.delete(i)
            del self.folders[i]
        self._scan()

    def _scan(self, note: str = "") -> None:
        """Read the songs in a thread (big folders take a while), then show the preview."""
        self.scan_id += 1
        scan_id = self.scan_id
        self.songs = []
        self._preview()
        if not self.folders:
            self.msg.configure(text=note or "Add a folder to start.")
            return
        self.msg.configure(text="Reading the songs…")
        folders, sub, result = list(self.folders), self.sub_var.get(), {}

        def work() -> None:
            try:
                result["songs"] = organizer.scan(folders, sub)
            except Exception as e:
                result["error"] = str(e) or type(e).__name__

        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def check() -> None:
            if not self.winfo_exists() or scan_id != self.scan_id:
                return
            if thread.is_alive():
                self.after(100, check)
                return
            if "error" in result:
                self.msg.configure(text=f"Could not read the songs: {result['error']}")
                return
            self.songs = result["songs"]
            self._preview(note)

        check()

    def _preview(self, note: str = "") -> None:
        self.tree.delete(*self.tree.get_children())
        self.changes = []
        try:
            planned = organizer.plan(self.songs, self.number_var.get())
        except OSError as e:   # a folder was deleted or unplugged after it was read
            planned = []
            note = f"Could not read the folder: {e.strerror or e}"
        for song, new in planned:
            added = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(song.added))
            same = new == song.name
            self.tree.insert("", "end", values=(added, song.name, "No change" if same else new,
                                                os.path.basename(song.folder)), tags=("same",) if same else ())
            if not same:
                self.changes.append((song.path, os.path.join(song.folder, new)))
        self.apply_btn.configure(state="normal" if self.changes else "disabled")
        self.msg.configure(text=note or f"{len(planned)} songs, {len(self.changes)} to rename")

    def _apply(self) -> None:
        done, errors = organizer.rename_all(self.changes)
        if done:
            self.undo_pairs = done
            self.undo_btn.configure(state="normal")
        self._finish(f"✓ {len(done)} songs renamed", errors)

    def _undo(self) -> None:
        pairs = [(new, old) for old, new in reversed(self.undo_pairs)]
        done, errors = organizer.rename_all(pairs)
        undone = {new for new, _ in done}
        self.undo_pairs = [(old, new) for old, new in self.undo_pairs if new not in undone]
        self.undo_btn.configure(state="normal" if self.undo_pairs else "disabled")
        self._finish(f"✓ {len(done)} songs have their old name again", errors)

    def _finish(self, note: str, errors: list[str]) -> None:
        self._scan(note + (f", {len(errors)} failed" if errors else ""))
        if errors:
            more = f"\n… and {len(errors) - 10} more" if len(errors) > 10 else ""
            messagebox.showwarning("Some songs were not renamed", "\n".join(errors[:10]) + more, parent=self)


class ApiSettings(tk.Toplevel):
    """Dialog for entering and testing Spotify API keys."""

    STEPS = (
        "Without this, Spotify only shows the first 100 songs of a playlist.\n"
        "With API keys + a Spotify login, every song of your own playlists is read.\n\n"
        "1.  Open the Spotify developer dashboard and log in with your Spotify account.\n"
        "2.  Click \u201cCreate app\u201d. Any name and description work. For Redirect URI enter\n"
        "     http://127.0.0.1:8888/callback and tick \u201cWeb API\u201d.\n"
        "3.  Open the app\u2019s Settings, copy the Client ID and Client Secret below, click Test & Save.\n"
        "4.  Click \u201cLog in with Spotify\u201d and approve in the browser."
    )

    def __init__(self, app: "App") -> None:
        super().__init__(app)
        self.app = app
        self.title("Spotify API keys")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app)
        self.grab_set()

        cfg = dl.load_config()
        self.id_var = tk.StringVar(value=cfg.get("client_id", ""))
        self.secret_var = tk.StringVar(value=cfg.get("client_secret", ""))
        self.msg_var = tk.StringVar()

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Spotify API keys", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=self.STEPS, style="Muted.TLabel", justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(6, 10))
        ttk.Button(f, text="Open Spotify dashboard",
                   command=lambda: webbrowser.open(dl.DASHBOARD_URL)).grid(row=2, column=0, columnspan=3, sticky="w")

        fields = ttk.Frame(f)
        fields.grid(row=3, column=0, columnspan=3, sticky="we", pady=(16, 0))
        fields.columnconfigure(1, weight=1)
        ttk.Label(fields, text="Client ID").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=(0, 6))
        ttk.Entry(fields, textvariable=self.id_var).grid(row=0, column=1, sticky="we", pady=(0, 6))
        ttk.Label(fields, text="Client Secret").grid(row=1, column=0, sticky="w", padx=(0, 12))
        self.secret_entry = ttk.Entry(fields, textvariable=self.secret_var, show="•")
        self.secret_entry.grid(row=1, column=1, sticky="we")
        self.show_btn = ttk.Button(fields, text="Show", width=6, command=self._toggle_secret)
        self.show_btn.grid(row=1, column=2, padx=(8, 0))

        self.msg = ttk.Label(f, textvariable=self.msg_var, wraplength=520, justify="left")
        self.msg.grid(row=5, column=0, columnspan=3, sticky="w", pady=(12, 0))

        buttons = ttk.Frame(f)
        buttons.grid(row=6, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="Remove keys", command=self._remove).pack(side="left")
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="left", padx=8)
        ttk.Button(buttons, text="Test & Save", style="Accent.TButton", command=self._save).pack(side="left")

        # Login section
        ttk.Separator(f).grid(row=8, column=0, columnspan=3, sticky="we", pady=16)
        login_row = ttk.Frame(f)
        login_row.grid(row=9, column=0, columnspan=3, sticky="we")
        self.login_label = ttk.Label(login_row, wraplength=380, justify="left")
        self.login_label.pack(side="left")
        self.logout_btn = ttk.Button(login_row, text="Log out", command=self._logout)
        self.logout_btn.pack(side="right")
        self.login_btn = ttk.Button(login_row, text="Log in with Spotify", style="Accent.TButton",
                                    command=self._login)
        self.login_btn.pack(side="right", padx=8)
        self._refresh_login()
        ttk.Label(f, text=f"Saved on this computer in {dl.CONFIG_PATH}", style="Muted.TLabel",
                  font=("Segoe UI", 8)).grid(row=7, column=0, columnspan=3, sticky="w", pady=(12, 0))

        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{app.winfo_rootx() + 80}+{app.winfo_rooty() + 60}")

    def _toggle_secret(self) -> None:
        hidden = self.secret_entry.cget("show") == "•"
        self.secret_entry.configure(show="" if hidden else "•")
        self.show_btn.configure(text="Hide" if hidden else "Show")

    def _save(self) -> None:
        cid, secret = self.id_var.get().strip(), self.secret_var.get().strip()
        if not cid or not secret:
            self._message("Enter both the Client ID and the Client Secret.", "Warn.TLabel")
            return
        self._message("Testing the keys with Spotify…", "Muted.TLabel")
        self.update_idletasks()
        error = dl.test_credentials(cid, secret)
        if error:
            self._message(error, "Warn.TLabel")
            return
        if (cid, secret) != dl.get_credentials():
            dl.logout()  # a login belongs to the old keys
        dl.save_config({**dl.load_config(), "client_id": cid, "client_secret": secret})
        self.app._refresh_api_label()
        self._message("✓ Keys work and are saved. Now log in with Spotify below.", "Good.TLabel")
        self._refresh_login()

    def _refresh_login(self) -> None:
        has_keys = dl.get_credentials() is not None
        if has_keys and dl.is_logged_in():
            user = dl.load_config().get("user_name", "Spotify")
            self.login_label.configure(text=f"✓ Logged in as {user}", style="Good.TLabel")
        elif has_keys:
            self.login_label.configure(text="Not logged in. Needed to read more than 100 songs.",
                                       style="Warn.TLabel")
        else:
            self.login_label.configure(text="Save your keys first, then log in.", style="Muted.TLabel")
        self.login_btn.configure(state="normal" if has_keys else "disabled")
        self.logout_btn.configure(state="normal" if dl.is_logged_in() else "disabled")

    def _login(self) -> None:
        creds = dl.get_credentials()
        if not creds:
            return
        self.login_btn.configure(state="disabled")
        self.login_label.configure(text="Waiting for you to approve in the browser…", style="Muted.TLabel")
        result: dict = {}

        def work() -> None:
            try:
                result["name"] = dl.login(*creds)
            except Exception as e:
                result["error"] = str(e).splitlines()[0][:200] if str(e) else type(e).__name__

        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def check() -> None:
            if not self.winfo_exists():
                return
            if thread.is_alive():
                self.after(300, check)
                return
            self._refresh_login()
            if "error" in result:
                self.login_label.configure(text=f"Login failed: {result['error']}", style="Warn.TLabel")
            self.app._refresh_api_label()

        check()

    def _logout(self) -> None:
        dl.logout()
        self._refresh_login()
        self.app._refresh_api_label()

    def _remove(self) -> None:
        cfg = dl.load_config()
        cfg.pop("client_id", None)
        cfg.pop("client_secret", None)
        dl.save_config(cfg)
        dl.logout()
        self.app._refresh_api_label()
        self.destroy()

    def _message(self, text: str, style: str) -> None:
        self.msg_var.set(text)
        self.msg.configure(style=style)


class YouTubeLogin(tk.Toplevel):
    """Log in to YouTube with the cookies of a browser or of a cookies.txt file."""

    INTRO = (
        "When one computer downloads a lot, YouTube blocks it for a while (\u201cSign in to confirm you're\n"
        "not a bot\u201d). Downloading as a logged-in user makes that much rarer. Your password is never\n"
        "used: the app uses the login of a browser where you are logged in to youtube.com."
    )
    FILE_STEPS = (
        "1.  Install the \u201cGet cookies.txt LOCALLY\u201d extension in Chrome / Edge / Brave.\n"
        "2.  Open youtube.com and make sure you are logged in.\n"
        "3.  Click the extension, then \u201cExport\u201d: it saves a youtube.com cookies.txt file.\n"
        "4.  Choose that file below and click Test & Save. (Then you can delete the exported file.)"
    )

    def __init__(self, app: "App") -> None:
        super().__init__(app)
        self.app = app
        self.title("YouTube login")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app)
        self.grab_set()

        login = dl.youtube_login() or dl.load_config().get("youtube") or {}
        browsers = dl.installed_browsers()
        self.mode_var = tk.StringVar(value="browser" if login.get("browser") else "file")
        self.browser_var = tk.StringVar(value=dl.BROWSERS[login.get("browser") or browsers[0]])
        self.file_var = tk.StringVar(value=login.get("file", ""))
        self.pause_var = tk.BooleanVar(value=dl.load_config().get("pause_between", True))
        self.msg_var = tk.StringVar()

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="YouTube login", style="Title.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=self.INTRO, style="Muted.TLabel", justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(6, 14))

        # Option 1: cookies.txt (works with every browser)
        ttk.Radiobutton(f, text="Use a cookies.txt file (works with every browser, recommended)",
                        value="file", variable=self.mode_var, style="Opt.TRadiobutton",
                        command=self._mode_changed).grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=self.FILE_STEPS, style="Muted.TLabel", justify="left").grid(
            row=3, column=0, columnspan=3, sticky="w", padx=(24, 0), pady=(4, 6))
        file_row = ttk.Frame(f)
        file_row.grid(row=4, column=0, columnspan=3, sticky="we", padx=(24, 0))
        self.file_entry = ttk.Entry(file_row, textvariable=self.file_var, width=60)
        self.file_entry.pack(side="left", fill="x", expand=True)
        self.file_btn = ttk.Button(file_row, text="Browse…", command=self._browse)
        self.file_btn.pack(side="left", padx=(8, 0))
        self.ext_btn = ttk.Button(file_row, text="Get the extension", command=lambda: webbrowser.open(
            "https://chromewebstore.google.com/search/Get%20cookies.txt%20LOCALLY"))
        self.ext_btn.pack(side="left", padx=(8, 0))

        # Option 2: straight from a browser
        ttk.Radiobutton(f, text="Use the login of my browser", value="browser", variable=self.mode_var,
                        style="Opt.TRadiobutton", command=self._mode_changed).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(16, 0))
        browser_row = ttk.Frame(f)
        browser_row.grid(row=6, column=0, columnspan=3, sticky="we", padx=(24, 0), pady=(4, 0))
        self.browser_box = ttk.Combobox(browser_row, textvariable=self.browser_var, state="readonly", width=14,
                                        values=[dl.BROWSERS[b] for b in browsers])
        self.browser_box.pack(side="left")
        ttk.Label(browser_row, style="Muted.TLabel", justify="left",
                  text="Firefox works best. Chrome, Edge, Brave and Opera lock and encrypt their\n"
                       "cookies on Windows, so this usually fails with them: then use a cookies.txt file."
                  ).pack(side="left", padx=(12, 0))

        ttk.Separator(f).grid(row=7, column=0, columnspan=3, sticky="we", pady=16)
        ttk.Checkbutton(f, text="Wait a few seconds between downloads from YouTube (recommended: "
                                "makes blocks much rarer)",
                        variable=self.pause_var, style="Opt.TCheckbutton", command=self._save_pause).grid(
            row=8, column=0, columnspan=3, sticky="w")
        ttk.Label(f, style="Muted.TLabel", justify="left",
                  text="Even logged in, YouTube still limits how much one account downloads, so very big "
                       "playlists may\nneed a break now and then. Downloading a lot can get an account "
                       "flagged: a second Google account\nis the safest choice.").grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.msg = ttk.Label(f, textvariable=self.msg_var, wraplength=620, justify="left")
        self.msg.grid(row=10, column=0, columnspan=3, sticky="w", pady=(12, 0))

        buttons = ttk.Frame(f)
        buttons.grid(row=11, column=0, columnspan=3, sticky="e", pady=(16, 0))
        self.logout_btn = ttk.Button(buttons, text="Log out", command=self._logout)
        self.logout_btn.pack(side="left")
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="left", padx=8)
        self.save_btn = ttk.Button(buttons, text="Test & Save", style="Accent.TButton", command=self._save)
        self.save_btn.pack(side="left")

        ttk.Label(f, text=f"The login is kept on this computer only, in {dl.YT_COOKIES_PATH}",
                  style="Muted.TLabel", font=("Segoe UI", 8)).grid(row=12, column=0, columnspan=3, sticky="w",
                                                                   pady=(12, 0))
        self._mode_changed()
        if dl.youtube_login():
            self._message("✓ You are logged in. Test & Save again if downloads start failing.", "Good.TLabel")
        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{app.winfo_rootx() + 60}+{app.winfo_rooty() + 40}")

    def _mode_changed(self) -> None:
        file_mode = self.mode_var.get() == "file"
        for w in (self.file_entry, self.file_btn, self.ext_btn):
            w.configure(state="normal" if file_mode else "disabled")
        self.browser_box.configure(state="disabled" if file_mode else "readonly")
        self.logout_btn.configure(state="normal" if dl.youtube_login() else "disabled")

    def _browse(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Choose the exported cookies.txt",
                                          filetypes=[("Cookies file", "*.txt"), ("All files", "*.*")],
                                          initialdir=os.path.join(os.path.expanduser("~"), "Downloads"))
        if path:
            self.file_var.set(path)

    def _save_pause(self) -> None:
        dl.save_config({**dl.load_config(), "pause_between": bool(self.pause_var.get())})

    def _save(self) -> None:
        if self.mode_var.get() == "file":
            path = self.file_var.get().strip()
            if not path:
                self._message("Choose the cookies.txt file first.", "Warn.TLabel")
                return
            login = {"file": path}
        else:
            key = next(k for k, v in dl.BROWSERS.items() if v == self.browser_var.get())
            login = {"browser": key}
        self.save_btn.configure(state="disabled")
        self._message("Checking…", "Muted.TLabel")
        result: dict = {}

        def work() -> None:
            try:
                dl.save_youtube_login(login)
            except dl.DownloaderError as e:
                result["error"] = str(e)
            except Exception as e:
                result["error"] = dl._error_text(e)

        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def check() -> None:
            if not self.winfo_exists():
                return
            if thread.is_alive():
                self.after(200, check)
                return
            self.save_btn.configure(state="normal")
            if "error" in result:
                self._message(result["error"], "Warn.TLabel")
            else:
                self._message("✓ Logged in to YouTube. Downloads now use this login.", "Good.TLabel")
            self._mode_changed()
            self.app._refresh_youtube_label()

        check()

    def _logout(self) -> None:
        dl.youtube_logout()
        self._message("Logged out of YouTube.", "Muted.TLabel")
        self._mode_changed()
        self.app._refresh_youtube_label()

    def _message(self, text: str, style: str) -> None:
        self.msg_var.set(text)
        self.msg.configure(style=style)


if __name__ == "__main__":
    try:  # crisp text on high-DPI Windows screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App().mainloop()
