"""
Desktop UI for the audio / video downloader (dowloader.py): Spotify, YouTube or any other link.

Run:  python gui.py
"""

import itertools
import os
import queue
import random
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, ttk

import dialogs as messagebox
import dowloader as dl
import history
import i18n
import organizer
import theme
import updater
from i18n import tr, trn
from theme import BG, BLUE, CONTROL, FG, GREEN_TEXT, HOVER, MUTED, PANEL, RED, SELECTED, YELLOW, px

SEARCH_OPTIONS = ["YouTube Music → YouTube", "YouTube → YouTube Music"]
SOURCES = {"spotify": "Spotify", "youtube": "YouTube", "other": "Other link"}
# These and the texts below are translated with tr() where they are shown
KINDS = {"audio": "Audio", "video": "Video", "file": "File"}
SOURCE_KINDS = {"spotify": ("audio",), "youtube": ("audio", "video"), "other": ("audio", "video", "file")}
AS_IS = "—"   # format and quality of the type File: it is saved as it is
HINTS = {
    "spotify": "Finds every song of a Spotify playlist, album or track on YouTube Music / YouTube "
               "and saves it as an audio file.",
    "youtube": "Downloads a YouTube video, playlist or channel as audio or video.",
    "other": "Downloads audio or video from a link on almost any site (SoundCloud, Vimeo, TikTok, "
             "X, Instagram, Facebook, direct file links…). Other pages are searched for audio and video files. "
             "For programs and other files choose the type File.",
}
PLACEHOLDERS = {
    "spotify": "Paste a Spotify playlist, album or track link to start.",
    "youtube": "Paste a YouTube video, playlist or channel link to start.",
    "other": "Paste a link from any site to start.",
}
STATUS_COLORS = {"weak": YELLOW, "ok": GREEN_TEXT, "skipped": MUTED, "downloading": BLUE, "failed": RED,
                 "waiting": MUTED}


def kind_options(kind: str) -> tuple[list[str], list[str], str]:
    """(formats, qualities as shown, unit after the quality) of audio / video / file."""
    if kind == "file":
        return [AS_IS], [AS_IS], ""
    if kind == "video":
        return list(dl.VIDEO_FORMATS), [tr("Best")] + [f"{q}p" for q in dl.VIDEO_QUALITIES[1:]], ""
    return list(dl.AUDIO_FORMATS), list(dl.AUDIO_QUALITIES), "kbps"


def show_in_folder(path: str, parent: tk.Misc) -> None:
    """Open the folder of a downloaded file with the file selected. The file itself is never opened."""
    folder = os.path.dirname(path)
    if os.path.isfile(path):
        # a text and not a list: Explorer wants the quotes only around the path
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    elif os.path.isdir(folder):
        messagebox.showinfo(tr("Show in folder"), tr("The file is no longer there; it was moved, renamed or deleted. "
                                                     "Its folder will open."), parent=parent)
        os.startfile(folder)
    else:
        messagebox.showwarning(tr("Show in folder"), tr("This folder no longer exists:\n{0}", folder), parent=parent)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Media Downloader")
        i18n.set_language(dl.load_config().get("language") or i18n.system_language())
        room = self.winfo_screenwidth() - 40, self.winfo_screenheight() - 120   # beside the taskbar
        for set_size, size in ((self.minsize, (880, 620)), (lambda w, h: self.geometry(f"{w}x{h}"), (1080, 720))):
            set_size(*(min(px(self, n), most) for n, most in zip(size, room)))

        self.events: queue.Queue = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker: threading.Thread | None = None
        self.out_dir = ""
        self.queue_rows: list[dict] = []      # the entries shown in the queue table, row by row
        self.queue: list[dict] = []           # links waiting to be downloaded, see _entries()
        self.current: dict = {}               # the queue entry downloading now
        self.unreadable: list[dict] = []      # entries of this run whose link could not be read
        self.finished = 0                     # entries of this run that are over
        self.ok_total = 0                     # files downloaded in this run
        self.running = False                  # a download or a retry is going on
        self.waiting = False                  # the queue waits until the user has chosen the songs of a link
        self.queue_running = False            # go on with the next link when the current one is done
        self.row_job: dict[int, dict] = {}    # table row -> settings it was downloaded with, for "Retry failed"
        self.downloaded_last = False          # YouTube limits, kept from one link of the queue to the next:
        self.blocked = 0                      # pause after a download, "not a bot" errors in a row
        self.failed: list[tuple] = []         # (table row, song or video, why it wasn't downloaded)
        self.position: dict[int, int] = {}    # table row -> its place in the current run
        self.failed_dialog: "FailedDialog | None" = None
        self.settings: "Settings | None" = None
        self.history_window: "History | None" = None
        self.retry_prefix = ""                # 'Retry 1 of 2: My playlist · ' while retrying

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
        self.choice = {"audio": ("mp3", "320"), "video": ("mp4", tr("Best")), "file": (AS_IS, AS_IS)}
        self.shown_kind = "audio"
        self.paths: dict[int, str] = {}       # table row -> its file
        self.closing = False
        self.restart = False                  # start the app again after it closes
        self.updating = False                 # yt-dlp is being replaced: nothing can be downloaded
        self.login_thread: threading.Thread | None = None   # waits for the answer of the browser
        self._load_choices()

        theme.apply(self)
        theme.fix_text_fields(self)
        self._build()
        self._update_mode()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(100, self._poll_events)

    # ------------------------------------------- what was chosen last time --
    def _load_choices(self) -> None:
        saved = dl.load_config().get("choices")
        if not isinstance(saved, dict):
            return
        for kind, value in (saved.get("formats") or {}).items():
            if kind in ("audio", "video"):
                formats, qualities, _ = kind_options(kind)
                fmt, quality = value
                quality = tr("Best") if quality == "best" else quality
                if fmt in formats and quality in qualities:
                    self.choice[kind] = (fmt, quality)
        if saved.get("source") in SOURCES:
            self.source_var.set(saved["source"])
        if saved.get("kind") in KINDS:
            self.kind_var.set(saved["kind"])
            self.shown_kind = saved["kind"]
        self.format_var.set(self.choice[self.shown_kind][0])
        self.quality_var.set(self.choice[self.shown_kind][1])
        if saved.get("search") in SEARCH_OPTIONS:
            self.search_var.set(saved["search"])
        if saved.get("folder"):
            self.folder_var.set(saved["folder"])

    def _save_choices(self) -> None:
        formats = {kind: [fmt, "best" if quality == tr("Best") else quality]
                   for kind, (fmt, quality) in self._choices().items()}
        choices = {"source": self.source_var.get(), "kind": self.kind_var.get(), "formats": formats,
                   "search": self.search_var.get(), "folder": self.folder_var.get()}
        try:
            config = dl.load_config()
            if config.get("choices") != choices:
                dl.save_config({**config, "choices": choices})
        except OSError:   # not worth stopping a download
            pass

    def _close(self) -> None:
        """Close the app, but not by accident in the middle of something."""
        if self.closing:
            return
        if self._busy():
            question = tr("A download is in progress. Stop it and close?")
        elif self.queue:
            question = trn(len(self.queue), "There is {0} link in the queue that was not downloaded. Close anyway?",
                           "There are {0} links in the queue that were not downloaded. Close anyway?")
        else:
            question = ""
        if self.updating:
            messagebox.showinfo(tr("Close"), tr("yt-dlp is being updated. Wait until it has finished."), parent=self)
            return
        if question and not messagebox.askyesno(tr("Close"), question, parent=self):
            self.restart = False
            return
        self.closing = True
        self._save_choices()
        self.stop_flag.set()
        self.status_var.set(tr("Stopping…"))
        end = time.monotonic() + 6

        def wait() -> None:   # gives the download the time to remove its unfinished files
            if self.worker and self.worker.is_alive() and time.monotonic() < end:
                self.after(100, wait)
            else:
                self.destroy()

        wait()

    # ------------------------------------------------------------------ UI --
    def _build(self) -> None:
        root = ttk.Frame(self, padding=(24, 18))
        # the texts in front of the fields are as wide as the longest of them
        side = max(8, *(len(tr(t)) + 1 for t in ("Source", "Link", "Save to", "Format", "Current", "Overall")))
        root.pack(fill="both", expand=True)

        header = ttk.Frame(root)
        header.pack(fill="x")
        ttk.Label(header, text="Media Downloader", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text=tr("Settings…"), command=self._open_settings).pack(side="right")
        ttk.Button(header, text=tr("History"), command=self._open_history).pack(side="right", padx=(0, 8))
        # whether the logins work; a click opens their settings
        self.yt_label = ttk.Label(header, cursor="hand2")
        self.yt_label.pack(side="right", padx=(0, 16))
        self.yt_label.bind("<Button-1>", lambda _: self._open_settings("youtube"))
        self._refresh_youtube_label()
        self.api_label = ttk.Label(header, cursor="hand2")   # only shown for Spotify
        self.api_label.bind("<Button-1>", lambda _: self._open_settings("spotify"))
        self._refresh_api_label()
        row = ttk.Frame(root)
        row.pack(fill="x", pady=(2, 18))
        hint = ttk.Label(row, textvariable=self.hint_var, style="Muted.TLabel", justify="left")
        hint.pack(side="left", fill="x", expand=True)
        hint.bind("<Configure>", lambda e: hint.configure(wraplength=e.width))

        # What to download: source + audio / video
        row = ttk.Frame(root)
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text=tr("Source"), width=side).pack(side="left")
        for key, text in SOURCES.items():
            b = ttk.Radiobutton(row, text=tr(text), value=key, variable=self.source_var, style="Seg.Toolbutton",
                                command=self._update_mode, width=10)
            b.pack(side="left", padx=(0, 4))
        ttk.Label(row, text=tr("Type")).pack(side="left", padx=(24, 6))
        self.kind_btns = {}
        for key, text in KINDS.items():
            b = ttk.Radiobutton(row, text=tr(text), value=key, variable=self.kind_var, style="Seg.Toolbutton",
                                command=self._kind_clicked, width=8)
            b.pack(side="left", padx=(0, 4))
            self.kind_btns[key] = b
        self.kind_note = ttk.Label(row, style="Muted.TLabel")
        self.kind_note.pack(side="left", padx=(10, 0))

        # Link row
        row = ttk.Frame(root)
        row.pack(fill="x")
        ttk.Label(row, text=tr("Link"), width=side).pack(side="left")
        self.link_entry = ttk.Entry(row, textvariable=self.link_var)
        self.link_entry.pack(side="left", fill="x", expand=True)
        self.link_entry.bind("<Return>", lambda _: self.add_to_queue() if self._busy() else self.start())
        ttk.Button(row, text=tr("Paste"), command=self._paste).pack(side="left", padx=(8, 0))
        ttk.Button(row, text=tr("Add to queue"), command=self.add_to_queue).pack(side="left", padx=(8, 0))

        # Folder row
        row = ttk.Frame(root)
        row.pack(fill="x", pady=10)
        ttk.Label(row, text=tr("Save to"), width=side).pack(side="left")
        ttk.Entry(row, textvariable=self.folder_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text=tr("Browse…"), command=self._browse).pack(side="left", padx=(8, 0))
        self.open_btn = ttk.Button(row, text=tr("Open folder"), command=self._open_folder)
        self.open_btn.pack(side="left", padx=(8, 0))
        self.organize_btn = ttk.Button(row, text=tr("Organize songs…"), command=self._open_organizer)
        self.organize_btn.pack(side="left", padx=(8, 0))

        # Options + actions row
        row = ttk.Frame(root)
        row.pack(fill="x", pady=(0, 18))
        ttk.Label(row, text=tr("Format"), width=side).pack(side="left")
        self.format_box = ttk.Combobox(row, textvariable=self.format_var, state="readonly", width=7)
        self.format_box.pack(side="left")
        self.format_box.bind("<<ComboboxSelected>>", lambda _: self._settings_changed("fmt"))
        ttk.Label(row, text=tr("Quality")).pack(side="left", padx=(16, 6))
        self.quality_box = ttk.Combobox(row, textvariable=self.quality_var, state="readonly", width=6)
        self.quality_box.pack(side="left")
        self.quality_box.bind("<<ComboboxSelected>>", lambda _: self._settings_changed("quality"))
        self.unit_label = ttk.Label(row, style="Muted.TLabel")
        self.unit_label.pack(side="left", padx=(4, 0))
        self.search_box = ttk.Frame(row)   # only shown for Spotify
        ttk.Label(self.search_box, text=tr("Search")).pack(side="left", padx=(16, 6))
        box = ttk.Combobox(self.search_box, textvariable=self.search_var, values=SEARCH_OPTIONS,
                           state="readonly", width=24)
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda _: self._settings_changed("order"))

        self.stop_btn = ttk.Button(row, text=tr("Stop"), command=self.stop, state="disabled")
        self.stop_btn.pack(side="right", padx=(8, 0))
        self.start_btn = ttk.Button(row, text=tr("Download"), style="Accent.TButton", command=self.start)
        self.start_btn.pack(side="right")

        # Progress + status (packed at the bottom first so they always stay visible):
        #   Current  [=====       ]  45% · 15.2 MB of 25.2 MB · 590 KB/s · 0:16 left   <- the file downloading now
        #   Overall  [=========== ]  12 of 535                                         <- the whole playlist
        bottom = ttk.Frame(root)
        bottom.pack(side="bottom", fill="x")
        self.retry_btn = ttk.Button(bottom, command=self._retry_clicked)   # only shown when something failed
        ttk.Label(bottom, textvariable=self.status_var, style="Muted.TLabel").pack(side="left")
        bars = ttk.Frame(root)
        bars.pack(side="bottom", fill="x", pady=(16, 8))
        bars.columnconfigure(1, weight=1)
        ttk.Label(bars, text=tr("Current"), width=side).grid(row=0, column=0, sticky="w")
        self.item_bar = ttk.Progressbar(bars, mode="determinate", maximum=100,
                                        style="Item.Horizontal.TProgressbar")
        self.item_bar.grid(row=0, column=1, sticky="we")
        self.item_text = ttk.Label(bars, style="Small.TLabel", width=52)
        self.item_text.grid(row=0, column=2, sticky="w", padx=(10, 0))
        ttk.Label(bars, text=tr("Overall"), width=side).grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.progress = ttk.Progressbar(bars, mode="determinate")
        self.progress.grid(row=1, column=1, sticky="we", pady=(8, 0))
        self.overall_text = ttk.Label(bars, style="Small.TLabel", width=52)
        self.overall_text.grid(row=1, column=2, sticky="w", padx=(10, 0), pady=(8, 0))
        self.item_busy = False   # the bar is sliding back and forth: size not known yet

        # Warning banner (hidden until needed)
        self.notice = ttk.Label(root, style="Notice.TLabel", wraplength=1000, justify="left")

        # Links waiting to be downloaded (hidden while there are none)
        self.queue_box = ttk.Frame(root)
        queue_btns = ttk.Frame(self.queue_box)
        queue_btns.pack(side="right", anchor="n", padx=(8, 0))
        ttk.Button(queue_btns, text=tr("Choose what…"), command=self._choose_queued).pack(fill="x", pady=(0, 6))
        ttk.Button(queue_btns, text=tr("Remove"), command=self._remove_queued).pack(fill="x")
        ttk.Button(queue_btns, text=tr("Clear queue"), command=self._clear_queue).pack(fill="x", pady=(6, 0))
        self.queue_tree = ttk.Treeview(self.queue_box, columns=("link", "type", "folder", "status"),
                                       show="headings", selectmode="extended", height=3)
        for col, width, stretch in (("link", 380, True), ("type", 130, False), ("folder", 240, True),
                                    ("status", 200, True)):
            self.queue_tree.column(col, width=width, stretch=stretch, anchor="w")
        for col, text in (("type", tr("Type")), ("folder", tr("Save to")), ("status", tr("Status"))):
            self.queue_tree.heading(col, text=text, anchor="w")
        self.queue_tree.tag_configure("failed", foreground=RED)
        scroll = ttk.Scrollbar(self.queue_box, orient="vertical", command=self.queue_tree.yview)
        self.queue_tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.queue_tree.pack(side="left", fill="both", expand=True)
        self.queue_tree.bind("<Double-Button-1>", lambda _: self._choose_queued())
        self.queue_tree.bind("<Button-1>", self._queue_clicked)
        self.queue_tree.bind("<Delete>", lambda _: self._remove_queued())

        # Track table
        table = ttk.Frame(root)
        table.pack(fill="both", expand=True)
        self.table = table
        cols = ("n", "title", "artist", "status")
        self.tree = ttk.Treeview(table, columns=cols, show="headings", selectmode="browse")
        for col, text, width, stretch in (("n", "#", 40, False), ("title", tr("Title"), 320, True),
                                          ("artist", tr("Artist"), 240, True), ("status", tr("Status"), 230, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        for tag, color in STATUS_COLORS.items():
            self.tree.tag_configure(tag, foreground=color)
        self.tree.tag_configure("header", background=CONTROL, font=("Segoe UI Semibold", 10))
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-Button-1>", self._show_row)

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
            selected = self._selected_queued()   # only these: links in the queue often go to different folders
            for e in selected:
                e["folder"] = folder
            self._settings_applied(len(selected))

    def _open_folder(self) -> None:
        path = self.out_dir if os.path.isdir(self.out_dir or "") else self.folder_var.get()
        if os.path.isdir(path):
            os.startfile(path)
        else:
            self.status_var.set(tr("This folder will be created with the first download."))

    def _show_row(self, event: tk.Event) -> None:
        """Double click on a downloaded row: show its file."""
        iid = self.tree.identify_row(event.y)
        if iid.isdigit() and int(iid) in self.paths:
            show_in_folder(self.paths[int(iid)], self)

    def _open_organizer(self) -> None:
        Organizer(self)

    def _open_history(self) -> None:
        if self.history_window and self.history_window.winfo_exists():
            self.history_window.deiconify()
            self.history_window.lift()
            self.history_window.focus_set()
        else:
            self.history_window = History(self)

    def _set_running(self, running: bool) -> None:
        self.running = running
        if self.settings and self.settings.winfo_exists():
            self.settings.running_changed()
        self.organize_btn.configure(state="disabled" if running else "normal")   # don't rename files in use
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        if running or not self.failed:
            self.retry_btn.pack_forget()
        else:
            self.retry_btn.configure(text=tr("Retry failed ({0})", len(self.failed)))
            self.retry_btn.pack(side="right")
        if running and self.failed_dialog and self.failed_dialog.winfo_exists():
            for b in self.failed_dialog.retry_btns:   # its list is about to be outdated
                b.configure(state="disabled")

    def _update_mode(self) -> None:
        """Show the options that fit the chosen source and type."""
        source = self.source_var.get()
        if self.kind_var.get() not in SOURCE_KINDS[source]:
            self.kind_var.set("audio")   # Spotify songs are found on YouTube Music as audio
        kind = self.kind_var.get()
        for key, b in self.kind_btns.items():
            b.configure(state="normal" if key in SOURCE_KINDS[source] else "disabled")
        self.kind_note.configure(text=tr("Spotify: audio only") if source == "spotify" else "")

        if kind != self.shown_kind:   # remember the old type's choice, bring back this one's
            self.choice[self.shown_kind] = (self.format_var.get(), self.quality_var.get())
            self.shown_kind = kind
            self.format_var.set(self.choice[kind][0])
            self.quality_var.set(self.choice[kind][1])
        formats, qualities, unit = kind_options(kind)
        state = "disabled" if kind == "file" else "readonly"
        self.format_box.configure(values=formats, state=state)
        self.quality_box.configure(values=qualities, state=state)
        self.unit_label.configure(text=unit)

        if source == "spotify":
            self.search_box.pack(side="left")
            self.api_label.pack(side="right", padx=(0, 20))
        else:
            self.search_box.pack_forget()
            self.api_label.pack_forget()
        self.hint_var.set(tr(HINTS[source]))
        if not self._busy() and not self.tree.get_children():
            self._set_artist_heading(source)
            if not self.queue:
                self.status_var.set(tr(PLACEHOLDERS[source]))

    def _set_artist_heading(self, source: str) -> None:
        self.tree.heading("artist", text=tr("Artist") if source == "spotify" else tr("Channel / uploader"))

    def _busy(self) -> bool:
        return self.running   # not worker.is_alive(): its last events may still have to be handled

    def _sort_links(self, links: list[str]) -> dict[str, str] | None:
        """
        {link: the source it really belongs to}. When that isn't the chosen source the user is asked
        first, and Yes switches to the right one. None: don't go on.
        """
        sources = {link: dl.link_source(link) for link in links}
        for link, source in sources.items():
            if source is None:
                messagebox.showwarning(tr("Not a link"), tr("This doesn't look like a link:\n"
                                                        "{0}", link), parent=self)
                return None
        chosen = self.source_var.get()
        wrong = [link for link in links if sources[link] != chosen]
        if not wrong:
            return sources

        found = list(dict.fromkeys(sources.values()))
        if len(found) == 1:
            name = tr(SOURCES[found[0]])
            what = tr("This link belongs") if len(links) == 1 else tr("These links belong")
            text = (tr("{0} to \u201c{1}\u201d, but you are in \u201c{2}\u201d.\n"
                       "The download will be done as \u201c{3}\u201d.\n\n"
                       "Yes: go to \u201c{4}\u201d automatically and continue.\n"
                       "No: don't continue. You can go to \u201c{5}\u201d yourself and put the link there.", what, name, tr(SOURCES[chosen]), name, name, name))
        else:
            lines = "\n".join(f"{tr(SOURCES[sources[link]])}:  {link}" for link in wrong[:8])
            more = tr("\n"
                      "… and {0} more", len(wrong) - 8) if len(wrong) > 8 else ""
            text = (tr("Some links don't belong to \u201c{0}\u201d:\n\n"
                       "{1}{2}\n\n"
                       "Yes: continue, each link is downloaded as what it really is. You can check the settings "
                       "of each source first.\n"
                       "No: don't continue. You can put each link in the right place yourself.", tr(SOURCES[chosen]), lines, more))
        if "spotify" in found and self.kind_var.get() == "video":
            text += tr("\n\nSpotify links are downloaded as audio only.")
        if self.kind_var.get() == "file" and set(found) != {"other"}:
            text += tr("\n\nThe type “File” is only for “Other link”. Spotify and YouTube links are downloaded as audio.")
        if not messagebox.askyesno(tr("Link from another source"), text, parent=self):
            return None
        if len(found) == 1:
            self.source_var.set(found[0])
            self._update_mode()
        return sources

    def _entries(self) -> list[dict] | None:
        """The links in the link box with the options chosen now, or None (with a message) if one is wrong."""
        links = list(dict.fromkeys(self.link_var.get().split()))   # several links can be pasted together
        folder = os.path.expandvars(self.folder_var.get().strip().strip('"'))
        if links and not os.path.isabs(folder):
            messagebox.showwarning(tr("Save to"), tr("Choose the folder where the files will be saved."), parent=self)
            return None
        self.folder_var.set(folder)
        sources = self._sort_links(links)
        if sources is None:
            return None

        def options(source: str) -> dict:
            kind = self.kind_var.get() if self.kind_var.get() in SOURCE_KINDS[source] else "audio"
            fmt, quality = self._choices()[kind]
            return self._to_entry({"kind": kind, "fmt": fmt, "quality": quality, "search": self.search_var.get()})

        return [{
            "source": sources[link], **options(sources[link]), "link": link, "folder": self.folder_var.get(),
            "subfolder": None,   # new folder for a playlist: True / False, None = ask once its name is known
            "direct": False,     # started with Download, without being in the queue
            "media": None,       # (name, songs or videos, is it a playlist?) once the link has been read
            "picked": None,      # which of them to download (indexes), None = all
            "choosing": False,   # the user is choosing them now
            "confirmed": False,  # its settings were shown before downloading, see _confirm_settings()
            "error": "",         # why the link could not be read the last time
        } for link in links]

    def _choices(self) -> dict[str, tuple[str, str]]:
        """The format and quality chosen for each type."""
        return {**self.choice, self.shown_kind: (self.format_var.get(), self.quality_var.get())}

    @staticmethod
    def _to_entry(shown: dict) -> dict:
        """Settings as shown on the screen -> as kept in a queue entry."""
        return {"kind": shown["kind"], "fmt": shown["fmt"],
                "quality": "best" if shown["quality"] == tr("Best") else shown["quality"].removesuffix("p"),
                "order": ["ytmusic", "youtube"] if shown["search"] == SEARCH_OPTIONS[0] else ["youtube", "ytmusic"]}

    @staticmethod
    def _to_shown(entry: dict) -> dict:
        """The opposite of _to_entry()."""
        quality = entry["quality"]
        if entry["kind"] == "video":
            quality = f"{quality}p" if quality.isdigit() else tr("Best")
        return {"kind": entry["kind"], "fmt": entry["fmt"], "quality": quality,
                "search": SEARCH_OPTIONS[0 if entry["order"][0] == "ytmusic" else 1]}

    @staticmethod
    def _change_entry(entry: dict, settings: dict) -> None:
        """New settings for a link of the queue."""
        if (entry["kind"] == "file") != (settings.get("kind", entry["kind"]) == "file"):
            entry.update(media=None, picked=None, error="")   # its page has to be searched for something else
        entry.update(settings)

    def _confirm_settings(self, entries: list[dict]) -> bool:
        """Show the settings of these entries, source by source, to check or change. False if cancelled."""
        groups = {source: [e for e in entries if e["source"] == source] for source in SOURCES}
        groups = {source: group for source, group in groups.items() if group}
        before = {source: self._to_shown(group[0]) for source, group in groups.items()}
        mixed = {source for source, group in groups.items()
                 if any(self._to_shown(e) != before[source] for e in group)}
        after = SourceSettings(self, before, self._choices(), {k: len(g) for k, g in groups.items()}, mixed).ask()
        if after is None:
            return False
        for source, group in groups.items():
            for e in group:
                if after[source] != before[source]:   # not changed: links with settings of their own keep them
                    self._change_entry(e, self._to_entry(after[source]))
                e["confirmed"] = True
        return True

    def _kind_clicked(self) -> None:
        changed = self.kind_var.get() != self.shown_kind
        self._update_mode()
        if changed:
            self._settings_changed("kind")

    def _settings_changed(self, field: str) -> None:
        """
        The user changed a setting in the main window: use it for the waiting links too. For the ones
        selected in the queue, or else for all the links of the source that is open.
        """
        source = self.source_var.get()
        entries = self._selected_queued() or [e for e in self.queue if e["source"] == source]
        new = self._to_entry({"kind": self.kind_var.get(), "fmt": self.format_var.get(),
                              "quality": self.quality_var.get(), "search": self.search_var.get()})
        if field == "order":
            entries = [e for e in entries if e["source"] == "spotify"]
        else:
            entries = [e for e in entries if new["kind"] in SOURCE_KINDS[e["source"]]]   # Spotify: audio only
        for e in entries:
            if field == "order" or (field != "kind" and e["kind"] == new["kind"]):
                e[field] = new[field]
            else:   # another type: its format and quality don't fit this one
                self._change_entry(e, {key: new[key] for key in ("kind", "fmt", "quality")})
        self._settings_applied(len(entries))

    def _settings_applied(self, count: int) -> None:
        if count:
            self._refresh_queue()
            if not self._busy():
                self.status_var.set(trn(count, "Changed for {0} link in the queue.", "Changed for {0} links in the queue."))

    def _selected_queued(self) -> list[dict]:
        return [self.queue_rows[int(iid)] for iid in self.queue_tree.selection()]

    def _queue_clicked(self, event: tk.Event) -> None:
        if not self.queue_tree.identify_row(event.y):   # empty space: select nothing
            self.queue_tree.selection_set(())

    def add_to_queue(self, entries: list[dict] | None = None) -> bool:
        """Put the links of the link box at the end of the queue. False if nothing was added."""
        if entries is None:
            entries = self._entries()
        if entries is None:
            return False
        if not entries:
            messagebox.showwarning(tr("Missing link"), tr("Paste a link first."))
            return False
        same = lambda a, b: all(a[k] == b[k] for k in ("link", "folder", "kind", "fmt", "quality"))
        new = [e for e in entries if not any(same(e, q) for q in self.queue)]
        for e in new:
            if e["kind"] == "file":   # there are no playlists of files: they go in the chosen folder
                e["subfolder"] = False
        ask = [e for e in new if e["kind"] != "file"]
        if any(not dl.is_single_video(e["link"]) for e in ask):
            # asked now, so that the queue never stops to wait for an answer
            create = messagebox.askyesnocancel(
                tr("Create a new folder?"),
                tr("Create a new folder for each playlist inside:\n"
                   "{0}\n\n"
                   "Yes: save the files of each playlist in its own new folder.\n"
                   "No: save the files directly in the folder you chose.", self.folder_var.get()), parent=self)
            if create is None:
                return False
            for e in ask:
                e["subfolder"] = create
        if self._busy() and len(new) > 1 and not self._confirm_settings(new):
            return False   # (when nothing is downloading, the settings are shown by start())
        self.queue.extend(new)
        self.link_var.set("")
        self._refresh_queue()
        if not self._busy():
            self.status_var.set(tr("Added to the queue. Press Download to start.") if new else tr("Already in the queue."))
        return True

    def _refresh_queue(self) -> None:
        selected = self._selected_queued()
        self.queue_tree.delete(*self.queue_tree.get_children())
        self.queue_rows = list(self.queue)
        for i, e in enumerate(self.queue):
            quality = e["quality"] + (" kbps" if e["kind"] == "audio" else "p" if e["quality"].isdigit() else "")
            what = tr("File") if e["kind"] == "file" else f"{e['fmt']} · {quality}"
            self.queue_tree.insert("", "end", iid=str(i), tags=("failed",) if e["error"] else (), values=(
                f"{e['media'][0]} · {e['link']}" if e["media"] else e["link"], what, e["folder"] + (tr(" (new folder)") if e["subfolder"] else ""),
                self._queue_status(e)))
        self.queue_tree.selection_set([str(i) for i, e in enumerate(self.queue) if any(e is x for x in selected)])
        self.queue_tree.heading("link", text=tr("Queue ({0})", len(self.queue)), anchor="w")
        if self.queue:
            self.queue_box.pack(fill="x", pady=(0, 14), before=self.table)
        else:
            self.queue_box.pack_forget()

    @staticmethod
    def _queue_status(entry: dict) -> str:
        if entry["choosing"]:
            return tr("Choosing…") if entry["media"] else tr("Reading the link…")
        if entry["error"]:
            return " ".join(entry["error"].split())
        if entry["picked"] is not None:
            return tr("Waiting · {0} of {1} chosen", len(entry['picked']), len(entry['media'][1]))
        return tr("Waiting")

    def _choose_queued(self) -> None:
        """Choose which songs or files of the selected link in the queue to download."""
        selected = self.queue_tree.selection()
        if not selected:
            self.status_var.set(tr("Select a link in the queue first."))
            return
        entry = self.queue[int(selected[0])]
        if entry["choosing"]:
            return
        entry["choosing"] = True   # the queue doesn't start this link in the meantime
        asked = dict(entry)        # its type can change while it is being read
        self._refresh_queue()

        def work() -> None:
            error = ""
            try:
                if not entry["media"]:
                    media = self._read_media(asked, log=lambda m: None, warn=lambda m: None)
                    if (asked["kind"] == "file") == (entry["kind"] == "file"):
                        entry["media"] = media
            except dl.DownloaderError as e:
                error = str(e)
            self.events.put(("queue_read", entry, error))

        threading.Thread(target=work, daemon=True).start()

    def _queue_read(self, entry: dict, error: str) -> None:
        """The link of _choose_queued() has been read: show its songs."""
        def done(picked: list[int] | None) -> None:
            entry["choosing"] = False
            if picked is not None:
                # (all the files of a page are downloaded only if the user has checked them, see _run)
                everything = len(picked) == len(entry["media"][1]) and entry["kind"] != "file"
                entry["picked"] = None if everything else picked
                entry["error"] = ""
            self._refresh_queue()
            if self.waiting:
                self.waiting = False
                self._start_next()

        entry["error"] = error
        if not any(e is entry for e in self.queue):   # removed while it was being read
            done(None)
        elif error:
            done(None)
            messagebox.showerror(tr("Error"), error, parent=self)
        elif not entry["media"]:   # the type was changed in the meantime
            done(None)
        elif len(entry["media"][1]) < 2:
            done(None)
            messagebox.showinfo(tr("Nothing to choose"), tr("There is only one file at this link."), parent=self)
        else:
            self._refresh_queue()
            name, tracks, _ = entry["media"]
            picked = [] if entry["picked"] is None and entry["kind"] == "file" else entry["picked"]
            SongPicker(self, name, tracks, picked, tr("Save"), done)

    def _remove_queued(self) -> None:
        for i in sorted((int(iid) for iid in self.queue_tree.selection()), reverse=True):
            del self.queue[i]
        self._refresh_queue()

    def _clear_queue(self) -> None:
        self.queue.clear()
        self._refresh_queue()

    def start(self) -> None:
        """Download the link of the link box, or the whole queue if there is one."""
        if self._busy():
            return
        if self.updating:
            self.status_var.set(tr("yt-dlp is being updated. Wait until it has finished."))
            return
        if not self.queue and not self.link_var.get().strip():
            messagebox.showwarning(tr("Missing link"), tr("Paste a link first."))
            return
        kinds = {e["kind"] for e in self.queue}
        if self.link_var.get().strip():
            kinds.add(self.kind_var.get())
        if kinds != {"file"} and not shutil.which("ffmpeg"):   # files are saved as they are
            messagebox.showerror(tr("ffmpeg missing"), tr("ffmpeg was not found on PATH.\nInstall it with: winget install ffmpeg"))
            return
        if not self.queue:
            entries = self._entries()
            if entries is None:
                return
            if len(entries) == 1:
                entries[0]["direct"] = True
                self.queue = entries
            elif not self.add_to_queue(entries):
                return
        elif self.link_var.get().strip() and not self.add_to_queue():
            return
        if any(not e["confirmed"] and not e["direct"] for e in self.queue):
            if not self._confirm_settings(self.queue):
                self.status_var.set(tr("The links are in the queue. Press Download to start."))
                return

        self._save_choices()
        self.paths = {}
        self.tree.delete(*self.tree.get_children())
        self._show_notice("")
        self.overall_text.configure(text="")
        self.stop_flag.clear()
        self.failed, self.labels, self.row_job, self.unreadable = [], [], {}, []
        self.finished = self.ok_total = self.blocked = 0
        self.downloaded_last = False
        self.queue_running = True
        self._set_running(True)
        self._start_next()

    def _start_next(self) -> None:
        """Start the first link of the queue, but not one whose songs are being chosen now."""
        ready = [i for i, e in enumerate(self.queue) if not e["choosing"]]
        if not ready:
            if self.queue:
                self.waiting = True   # goes on from _queue_read()
                self.status_var.set(tr("Waiting for you to choose what to download from the next link…"))
            else:   # the last link was removed
                self._finish_queue(False)
            return
        self.current = self.queue.pop(ready[0])
        self.current["error"] = ""
        self._refresh_queue()
        self.progress.configure(value=0, maximum=1)
        self._item_progress(0, "")
        self.overall_text.configure(text="")
        self.status_var.set(self._queue_prefix() + (
            tr("Reading the playlist from Spotify…") if self.current["source"] == "spotify" else tr("Reading the link…")))
        self.worker = threading.Thread(target=self._run, args=(self.current, len(self.labels)), daemon=True)
        self.worker.start()

    def _queue_prefix(self) -> str:
        """'Link 2 of 5 · ' while a queue is downloading."""
        total = self.finished + 1 + len(self.queue)
        if not self.queue_running:
            return self.retry_prefix
        return tr("Link {0} of {1} · ", self.finished + 1, total) if total > 1 else ""

    def _entry_over(self, stopped: bool) -> None:
        """The current link is done (or could not be read): go on with the queue, or end the run."""
        in_queue = not self.current["direct"] or self.finished or self.queue
        if stopped and in_queue:   # not complete: Download goes on from here, what exists is skipped
            self.current["direct"] = False
            self.queue.insert(0, self.current)
        self.finished += 1
        if self.queue and not stopped and not self.stop_flag.is_set():
            self._start_next()
            return
        self._finish_queue(stopped)

    def _finish_queue(self, stopped: bool) -> None:
        self.queue += self.unreadable   # kept, so they can be tried again or removed
        self._refresh_queue()
        self._end_run(tr("Stopped") if stopped or self.stop_flag.is_set() else tr("Finished"), self.ok_total)

    def _end_run(self, word: str, ok: int) -> None:
        self.queue_running = False
        self._set_running(False)
        msg = tr("{0}: {1} downloaded", word, ok)
        if self.failed:
            msg += tr(", {0} not downloaded", len(self.failed))
        if self.unreadable:
            n = len(self.unreadable)
            msg += trn(n, ", {0} link could not be read (see the queue)",
                       ", {0} links could not be read (see the queue)")
        waiting = len(self.queue) - len(self.unreadable)
        if waiting > 0:
            msg += tr(". {0} in the queue, press Download to continue", waiting)
        self.unreadable = []
        self.status_var.set(msg + ".")
        self.title("Media Downloader")
        if self.closing:
            return
        theme.call_attention(self)
        if self.failed:
            self.failed_dialog = FailedDialog(self, self._failed_groups(), self._noun_of(self.failed))

    def _noun_of(self, items: list[tuple]) -> str:
        nouns = {self.row_job[row]["noun"] for row, _, _ in items}
        return nouns.pop() if len(nouns) == 1 else "items"

    def _failed_groups(self) -> dict[str, tuple[str, list[tuple]]]:
        """
        What failed, playlist by playlist: {file with its list: (playlist name, items)}.
        Links that are a single video or song share one group per folder.
        """
        groups: dict[str, tuple[str, list[tuple]]] = {}
        for item in self.failed:
            job = self.row_job[item[0]]
            groups.setdefault(job["failed_file"], (job["playlist"] or tr("Single files"), []))[1].append(item)
        return groups

    def _save_failed_list(self, job: dict) -> None:
        """Write the 'not downloaded' file of this playlist, or delete it if nothing is missing."""
        items = self._failed_groups().get(job["failed_file"], ("", []))[1]
        try:
            dl.save_failed(job["out_dir"], [(t, why) for _, t, why in items], job["playlist"])
            old = dl.failed_path(job["out_dir"])
            if job["own_folder"] and os.path.exists(old):
                os.remove(old)   # list of an earlier version, without the playlist's name
        except OSError:
            pass

    def _retry_clicked(self) -> None:
        """Retry at once, or let the user choose the playlist when several have failures."""
        groups = self._failed_groups()
        if len(groups) < 2:
            self.retry_failed()
            return
        menu = tk.Menu(self, tearoff=False, bg=PANEL, fg=FG, activebackground=HOVER, activeforeground=FG)
        for key, (name, items) in groups.items():
            menu.add_command(label=f"{name} ({len(items)})", command=lambda key=key: self.retry_failed([key]))
        menu.add_separator()
        menu.add_command(label=tr("All playlists, one by one ({0})", len(self.failed)), command=self.retry_failed)
        menu.tk_popup(self.retry_btn.winfo_rootx(), self.retry_btn.winfo_rooty())

    def retry_failed(self, only: list[str] | None = None) -> None:
        """
        Download again only what failed, with the same settings and into the same folder. Every
        playlist is a separate attempt; only = keys of _failed_groups() to try, all when None.
        """
        if self._busy():
            return
        if self.updating:
            self.status_var.set(tr("yt-dlp is being updated. Wait until it has finished."))
            return
        groups = [group for key, group in self._failed_groups().items() if only is None or key in only]
        if not groups:
            return
        self.blocked = 0
        self.downloaded_last = False
        self._show_notice("")
        self.stop_flag.clear()
        self._set_running(True)
        if self.failed_dialog and self.failed_dialog.winfo_exists():
            self.failed_dialog.destroy()
        self.retry_prefix = ""
        self.status_var.set(tr("Trying again what was not downloaded…"))
        self.worker = threading.Thread(target=self._retry, args=(groups,), daemon=True)
        self.worker.start()

    def _start_progress(self, rows: list[int]) -> None:
        """Reset the bars for a run that downloads these table rows."""
        self.total = len(rows)
        self.position = {row: n for n, row in enumerate(rows, 1)}
        self.progress.configure(maximum=self.total, value=0)
        self._item_progress(0, "")
        self.overall_text.configure(text=tr("0 of {0} {1}", self.total, tr(self.noun)) if self.total > 1 else tr("0 of 1"))

    def stop(self) -> None:
        self.stop_flag.set()
        self.stop_btn.configure(state="disabled")
        if self.waiting:   # nothing is downloading
            self.waiting = False
            self._finish_queue(True)
            return
        self.status_var.set(tr("Stopping…"))

    def _show_notice(self, text: str) -> None:
        if text:
            self.notice.configure(text=text, wraplength=max(self.winfo_width() - 60, 400))
            self.notice.pack(fill="x", pady=(0, 12), before=self.table)
        else:
            self.notice.pack_forget()

    def _refresh_api_label(self) -> None:
        if dl.get_credentials() and dl.is_logged_in():
            user = dl.load_config().get("user_name", "Spotify")
            self.api_label.configure(text=tr("✓ Spotify: {0}", user), style="Good.TLabel")
        elif dl.get_credentials():
            self.api_label.configure(text=tr("Spotify: log in for over 100 songs"), style="Warn.TLabel")
        else:
            self.api_label.configure(text=tr("Spotify: max {0} songs", dl.EMBED_LIMIT), style="Muted.TLabel")

    def _change_language(self, code: str) -> None:
        """Build the window again in another language; what was chosen, the queue and the table stay."""
        best = tr("Best")
        rows = [(iid, self.tree.item(iid, "values"), self.tree.item(iid, "tags")) for iid in self.tree.get_children()]
        open_state = str(self.open_btn["state"])
        i18n.set_language(code)
        if self.quality_var.get() == best:
            self.quality_var.set(tr("Best"))
        self.choice = {kind: (fmt, tr("Best") if quality == best else quality)
                       for kind, (fmt, quality) in self.choice.items()}
        for child in self.winfo_children():
            child.destroy()
        self.queue_rows = []
        self._build()
        for iid, values, tags in rows:
            self.tree.insert("", "end", iid=iid, values=values, tags=tags)
        self.open_btn.configure(state=open_state)
        self._set_running(False)
        self._update_mode()
        self._refresh_queue()
        if rows or self.queue:
            self.status_var.set("")

    def _open_settings(self, tab: str = "youtube") -> None:
        self.settings = Settings(self, tab)

    def _refresh_youtube_label(self) -> None:
        login = dl.youtube_login()
        if login:
            how = dl.BROWSERS.get(login.get("browser"), "cookies.txt")
            self.yt_label.configure(text=tr("✓ YouTube: logged in ({0})", how), style="Good.TLabel")
        else:
            self.yt_label.configure(text=tr("YouTube: not logged in"), style="Muted.TLabel")

    # -------------------------------------------------- background worker --
    def _run(self, entry: dict, first_row: int) -> None:
        """Runs in a thread; talks to the UI only through self.events."""
        try:
            self._run_entry(entry, first_row)
        except Exception as e:   # anything unexpected: without this the window would wait for ever
            self.events.put(("error", tr("Something went wrong.") + f"\n{type(e).__name__}: {e}"))

    def _run_entry(self, entry: dict, first_row: int) -> None:
        source, link, folder, kind = entry["source"], entry["link"], entry["folder"], entry["kind"]
        info = lambda m: self.events.put(("info", m))
        self._refresh_login()
        warn = lambda m: self.events.put(("warn", m))
        try:
            name, tracks, playlist = entry["media"] or self._read_media(entry, info, warn)
        except dl.DownloaderError as e:
            self.events.put(("error", str(e)))
            return

        if self.stop_flag.is_set():   # stopped while the link was being read
            self.events.put(("stopped",))
            return
        entry["media"] = (name, tracks, playlist)
        if kind == "file" and not entry["direct"] and entry["picked"] is None and len(tracks) > 1:
            # a page can link to dozens of files for every system, and the queue doesn't stop to ask
            self.events.put(("error", tr("Choose files first: this page has {0} files. Select the link in the queue "
                                         "and press “Choose what…”.", len(tracks))))
            return
        if entry["direct"] and entry["picked"] is None and len(tracks) > 1:
            chosen: queue.Queue = queue.Queue()
            self.events.put(("ask_songs", name, tracks, chosen))
            entry["picked"] = chosen.get()   # waits here until the user has chosen
            if entry["picked"] is None:
                self.events.put(("cancelled",))
                return
        if entry["picked"] is not None:
            tracks = [tracks[i] for i in entry["picked"] if i < len(tracks)]

        # A playlist / album / channel can get its own folder (the user is asked every time, for the
        # queue when the link is added);
        # a single video goes straight into the chosen folder.
        out_dir = folder
        if playlist:
            subfolder = dl.INVALID_CHARS.sub("_", name).strip(" .")[:150].strip(" .") or "Playlist"
            create = entry["subfolder"]
            if create is None:
                answer: queue.Queue = queue.Queue()
                self.events.put(("ask_folder", subfolder, folder, answer))
                create = answer.get()   # waits here until the user answers
                if create is None:
                    self.events.put(("cancelled",))
                    return
            if create:
                out_dir = os.path.join(folder, subfolder)
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            self.events.put(("error", tr("Could not create the folder {0}:\n"
                                         "{1}", out_dir, e)))
            return
        noun = "songs" if source == "spotify" else {"video": "videos", "file": "files"}.get(kind, "items")
        job = {"source": source, "link": link, "out_dir": out_dir, "kind": kind, "fmt": entry["fmt"],
               "quality": entry["quality"], "order": entry["order"], "noun": noun,
               "playlist": (name.strip() or "Playlist") if playlist else "", "own_folder": out_dir != folder}
        job["failed_file"] = os.path.normcase(dl.failed_path(out_dir, job["playlist"]))
        self.events.put(("tracks", name, job, tracks))
        self.events.put(("done", job, *self._download(job, [(i, t, "") for i, t in enumerate(tracks, first_row)])))

    @staticmethod
    def _read_media(entry: dict, log, warn) -> tuple[str, list, bool]:
        """(name, songs or videos, is it a playlist?) of a link. Raises DownloaderError with a message."""
        try:
            if entry["source"] == "spotify":
                media = (*dl.get_tracks(entry["link"], log=log, warn=warn), True)
            elif entry["kind"] == "file":
                media = dl.get_files(entry["link"], log=log)
            else:
                media = dl.get_media(entry["link"], log=log)
        except dl.DownloaderError:
            raise
        except Exception as e:
            raise dl.DownloaderError(tr("Could not read the link:\n"
                                        "{0}", e)) from e
        if not media[1]:
            raise dl.DownloaderError(tr("Nothing to download was found at this link."))
        return media

    def _refresh_login(self) -> None:
        try:
            warning = dl.refresh_youtube_login()   # newest cookies from the browser, if logged in that way
        except OSError as e:   # the ones saved last time are used
            warning = tr("Using the YouTube login saved earlier: {0}", e.strerror or e)
        if warning:
            self.events.put(("warn", warning))

    def _retry(self, groups: list[tuple[str, list]]) -> None:
        """Runs in a thread, like _run, but the songs or videos are already known."""
        try:
            self._retry_groups(groups)
        except Exception as e:   # see _run
            self.events.put(("warn", tr("Something went wrong.") + f" {type(e).__name__}: {e}"))
            self.events.put(("retry_done", 0, True))

    def _retry_groups(self, groups: list[tuple[str, list]]) -> None:
        self._refresh_login()
        total, stopped = 0, False
        for n, (name, items) in enumerate(groups, 1):
            prefix = tr("Retry {0} of {1}: {2} · ", n, len(groups), name) if len(groups) > 1 else tr("Retry: {0} · ", name)
            self.events.put(("retry_start", prefix, items))
            # a group of single files can hold links with different settings
            for _, part in itertools.groupby(items, key=lambda item: id(self.row_job[item[0]])):
                part = list(part)
                job = self.row_job[part[0][0]]
                ok, failed, stopped = self._download(job, part)
                total += ok
                self.events.put(("retried", job, {row for row, _, _ in part}, failed))
                if stopped:   # what was not reached simply stays in self.failed
                    break
            if stopped:
                break
        self.events.put(("retry_done", total, stopped))

    def _download(self, job: dict, items: list[tuple]) -> tuple[int, list[tuple], bool]:
        """
        Download the items: (table row, song or video, why it failed the last time or "").
        Part of the thread of _run / _retry. Returns (how many are downloaded, what failed, stopped?).
        """
        source, link, out_dir = job["source"], job["link"], job["out_dir"]
        kind, fmt, quality, order = job["kind"], job["fmt"], job["quality"], job["order"]
        ok = 0
        reached = 0
        failed: list[tuple] = []   # (table row, song or video, why it wasn't downloaded)

        def finish(stopped: bool) -> tuple[int, list[tuple], bool]:
            # a retry that was stopped: what it didn't reach is still not downloaded
            return ok, failed + [item for item in items[reached:] if item[2]], stopped

        # Downloads that go through YouTube: pause a little between them, YouTube blocks
        # computers that download one video right after the other for long.
        uses_youtube = source == "spotify" or dl.is_youtube_link(link)
        pause = uses_youtube and dl.load_config().get("pause_between", True)

        for i, track, _ in items:
            if pause and self.downloaded_last:
                wait = random.uniform(3, 7)
                self.events.put(("progress", i, 0, tr("Waiting {0:.0f} s before the next download…", wait)))
                end = time.monotonic() + wait
                while time.monotonic() < end and not self.stop_flag.is_set():
                    time.sleep(0.1)
            if self.stop_flag.is_set():
                return finish(True)
            reached += 1
            self.events.put(("status", i, "downloading", tr("Downloading…")))
            log = lambda msg, i=i: self.events.put(("status", i, "downloading", msg.strip().capitalize()))
            progress = lambda frac, text, i=i: self.events.put(("progress", i, frac, text))
            stop = self.stop_flag.is_set
            try:
                if source == "spotify":
                    result = dl.download_track(track, out_dir, fmt, quality, order, log=log, progress=progress,
                                               stop=stop)
                elif track.file:
                    result = dl.download_file(track, out_dir, progress=progress, stop=stop)
                else:
                    result = dl.download_media(track, out_dir, kind, fmt, quality, log=log, progress=progress,
                                               stop=stop)
            except Exception as e:
                result = f"error: {dl._error_text(e)}"
            if result == "stopped":   # in the middle of a file: it counts as not reached
                reached -= 1
                self.events.put(("status", i, "waiting", tr("Waiting")))
                return finish(True)
            if uses_youtube:
                self.downloaded_last = result.startswith("ok")
            path = track.path or os.path.join(out_dir, f"{track.filename}.{fmt}")
            if result.startswith(("ok", "skipped")):
                self.events.put(("path", i, path))
            if result.startswith("ok"):
                ok += 1
                self.blocked = 0
                saved = history.add(path, "file" if getattr(track, "file", False) else kind)
                if saved:
                    self.events.put(("saved", saved))
                where = result[4:-1]  # "ok (YouTube Music)" -> "YouTube Music"
                self.events.put(("status", i, "ok", tr("Done · {0}", where)))
            elif result.startswith("skipped"):
                ok += 1
                self.events.put(("status", i, "skipped", tr("Already exists")))
            else:
                why = self._explain(result)
                failed.append((i, track, why))
                self.events.put(("status", i, "failed", why))
                self.blocked = self.blocked + 1 if dl.is_bot_block(result) else 0
                if self.blocked >= 3:   # the rest would fail the same way: stop, so they can be tried later
                    self.events.put(("blocked", bool(dl.youtube_login())))
                    return finish(True)
        return finish(False)

    @staticmethod
    def _explain(result: str) -> str:
        """Why something wasn't downloaded, from the result of dl.download_track / download_media."""
        kind, _, detail = result.partition(": ")
        if kind == "error" and detail:
            return tr("Error: {0}", detail)
        return tr(result[0].upper() + result[1:])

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
        finally:   # also after an unexpected error, or the window would never be updated again
            try:
                self.after(100, self._poll_events)
            except (tk.TclError, RuntimeError):   # the app was closed
                pass

    def _handle(self, event: tuple) -> None:
        kind = event[0]
        if kind == "info":
            self.status_var.set(self._queue_prefix() + event[1])

        elif kind == "blocked":
            logged_in = event[1]
            text = (tr("YouTube has blocked downloads from this computer for now (\u201cconfirm you're not a "
                    "bot\u201d), so the download was stopped. "))
            if logged_in:
                text += (tr("Wait an hour or two and press Download again: what was already downloaded is "
                         "skipped. If it keeps happening, log in to YouTube again in the Settings."))
            else:
                text += (tr("Log in to YouTube in the Settings (top right) and press Download again: "
                         "what was already downloaded is skipped."))
            self._show_notice("⚠  " + text)

        elif kind == "warn":
            self._show_notice("⚠  " + event[1])

        elif kind == "error":
            if self.current["direct"] and not self.finished and not self.queue:
                self.queue_running = False
                self._set_running(False)
                self.status_var.set(tr("Something went wrong."))
                messagebox.showerror(tr("Error"), event[1])
            else:   # don't hold up the rest of the queue
                self.current["direct"] = False
                self.current["error"] = event[1]
                self.unreadable.append(self.current)
                self._entry_over(False)

        elif kind == "ask_folder":
            _, subfolder, folder, answer = event
            create = True   # if the question can't be shown, the worker must still get an answer
            try:
                create = messagebox.askyesnocancel(
                    tr("Create a new folder?"),
                    tr("Create a new folder \u201c{0}\u201d inside:\n"
                       "{1}\n\n"
                       "Yes: save the files in the new folder.\n"
                       "No: save the files directly in the folder you chose.\n"
                       "Cancel: don't download this link.", subfolder, folder), parent=self)
            finally:
                self.current["subfolder"] = create   # not asked again if it is stopped and continued
                answer.put(create)

        elif kind == "ask_songs":
            _, name, tracks, chosen = event
            self.status_var.set(tr("Choose what to download…"))
            SongPicker(self, name, tracks, [] if self.current["kind"] == "file" else None, tr("Download"), chosen.put)

        elif kind == "path":
            self.paths[event[1]] = event[2]

        elif kind == "saved":
            if self.history_window and self.history_window.winfo_exists():
                self.history_window.add(event[1])

        elif kind == "queue_read":
            self._queue_read(event[1], event[2])

        elif kind == "stopped":
            self._entry_over(True)

        elif kind == "cancelled":   # nothing was created or downloaded; the rest of the queue goes on
            self._entry_over(False)
            if not self._busy() and self.finished == 1:
                self.status_var.set(tr("Cancelled."))

        elif kind == "tracks":
            _, name, job, tracks = event
            self.out_dir = job["out_dir"]
            self.noun = job["noun"]
            self.open_btn.configure(state="normal")
            self._set_artist_heading(job["source"])
            first = len(self.labels)   # the rows of the queue's earlier links stay in the table
            rows = range(first, first + len(tracks))
            self.labels += [t.label for t in tracks]
            self.row_job.update(dict.fromkeys(rows, job))
            self._start_progress(list(rows))
            if first or self.queue or not self.current["direct"]:
                self.tree.insert("", "end", values=("", name, "", f"{len(tracks)} {tr(self.noun)}" if len(tracks) > 1 else ""),
                                 tags=("header",))
            for n, (row, t) in enumerate(zip(rows, tracks), 1):
                self.tree.insert("", "end", iid=str(row), values=(n, t.title, t.artist, tr("Waiting")), tags=("waiting",))
            self.status_var.set(self._queue_prefix() + (f"{name} — {self.total} {tr(self.noun)}" if self.total > 1 else name))

        elif kind == "status":
            _, i, tag, text = event
            self.tree.set(str(i), "status", text)
            self.tree.item(str(i), tags=(tag,))
            if tag == "downloading" and text == tr("Downloading…"):
                self.tree.see(str(i))
                self.status_var.set(tr("{0}Downloading {1} of {2}: {3}", self._queue_prefix(), self.position[i], self.total, self.labels[i]))
                self._item_progress(0, tr("Searching…") if self.row_job[i]["source"] == "spotify" else tr("Starting…"))
            elif tag == "waiting":   # stopped before it was complete
                self._item_progress(0, "")
            elif tag != "downloading":
                # step() wraps back to 0 when full, so set the value directly
                self.progress.configure(value=float(self.progress["value"]) + 1)
                done = int(float(self.progress["value"]))
                self.overall_text.configure(text=tr("{0} of {1} {2}", done, self.total, tr(self.noun)) if self.total > 1
                                            else tr("{0} of 1", done))
                if self.total > 1:   # also seen in the taskbar when the window is minimized
                    self.title(f"{done}/{self.total} · Media Downloader")
                if tag == "failed":
                    self._item_progress(0, tr("Not downloaded"))
                else:
                    self._item_progress(1, tr("Done") if tag == "ok" else tr("Already exists"))

        elif kind == "progress":
            _, i, frac, text = event
            self._item_progress(frac, text)
            # the table row shows the percentage too
            first = text.split(" · ")[0]
            self.tree.set(str(i), "status", tr("Downloading {0}", first) if first.endswith("%") else text)
            self.tree.item(str(i), tags=("downloading",))

        elif kind == "done":
            _, job, ok, failed, stopped = event
            self.ok_total += ok
            self.failed = self.failed + failed
            if failed or not stopped:  # a stopped run keeps the old list of the songs it didn't reach
                self._save_failed_list(job)
            self._entry_over(stopped)

        elif kind == "retry_start":
            _, self.retry_prefix, items = event
            self.noun = self._noun_of(items)
            self._start_progress([row for row, _, _ in items])

        elif kind == "retried":
            _, job, rows, failed = event
            self.failed = sorted([f for f in self.failed if f[0] not in rows] + failed, key=lambda f: f[0])
            self._save_failed_list(job)

        elif kind == "retry_done":
            _, ok, stopped = event
            self._end_run(tr("Stopped") if stopped else tr("Finished"), ok)


class SourceSettings(tk.Toplevel):
    """Type, format and quality for each source, when links of several sources are added together."""

    def __init__(self, app: "App", settings: dict[str, dict], choice: dict[str, tuple[str, str]],
                 counts: dict[str, int], mixed: set[str]) -> None:
        """
        settings: {source: {"kind", "fmt", "quality", "search"}} shown at first; choice: the format and
        quality to start with when the type is changed; counts: links of each source; mixed: the
        sources whose links don't all have the same settings.
        """
        super().__init__(app)
        self.title(tr("Download settings"))
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app)
        self.result: dict[str, dict] | None = None
        self.vars: dict[str, dict[str, tk.StringVar]] = {}

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=tr("Download settings"), style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=tr("Change what you want for each kind of link, or just press Continue."),
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 14))
        for source, values in settings.items():
            self._section(f, source, counts[source], values, dict(choice), source in mixed)

        buttons = ttk.Frame(f)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text=tr("Continue"), style="Accent.TButton", command=self._ok).pack(side="right")
        ttk.Button(buttons, text=tr("Cancel"), command=self.destroy).pack(side="right", padx=8)
        self.bind("<Return>", lambda _: self._ok())
        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{app.winfo_rootx() + 80}+{app.winfo_rooty() + 60}")

    def _section(self, parent: ttk.Frame, source: str, count: int, values: dict,
                 choice: dict[str, tuple[str, str]], mixed: bool) -> None:
        v = self.vars[source] = {key: tk.StringVar(self, value) for key, value in values.items()}
        ttk.Label(parent, text=trn(count, "{1} ({0} link)", "{1} ({0} links)", tr(SOURCES[source])),
                  font=("Segoe UI Semibold", 11)).pack(anchor="w")
        if mixed:
            ttk.Label(parent, text=tr("These links have different settings. If you change something here, "
                                   "all of them get the settings below."), style="Small.TLabel").pack(anchor="w")
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(6, 16))
        shown = v["kind"].get()

        def kind_changed() -> None:
            nonlocal shown
            kind = v["kind"].get()
            if kind != shown:   # remember the old type's choice, bring back this one's
                choice[shown] = (v["fmt"].get(), v["quality"].get())
                shown = kind
                v["fmt"].set(choice[kind][0])
                v["quality"].set(choice[kind][1])
            formats, qualities, unit_text = kind_options(kind)
            state = "disabled" if kind == "file" else "readonly"
            format_box.configure(values=formats, state=state)
            quality_box.configure(values=qualities, state=state)
            unit.configure(text=unit_text)

        for key, text in KINDS.items():
            if key == "file" and source != "other":
                continue
            b = ttk.Radiobutton(row, text=tr(text), value=key, variable=v["kind"], style="Seg.Toolbutton",
                                command=kind_changed, width=8)
            b.pack(side="left", padx=(0, 2))
            if key not in SOURCE_KINDS[source]:   # Spotify: audio only
                b.configure(state="disabled")
        ttk.Label(row, text=tr("Format")).pack(side="left", padx=(16, 6))
        format_box = ttk.Combobox(row, textvariable=v["fmt"], state="readonly", width=7)
        format_box.pack(side="left")
        ttk.Label(row, text=tr("Quality")).pack(side="left", padx=(16, 6))
        quality_box = ttk.Combobox(row, textvariable=v["quality"], state="readonly", width=6)
        quality_box.pack(side="left")
        unit = ttk.Label(row, style="Muted.TLabel", width=5)
        unit.pack(side="left", padx=(4, 0))
        if source == "spotify":
            ttk.Label(row, text=tr("Search")).pack(side="left", padx=(8, 6))
            ttk.Combobox(row, textvariable=v["search"], values=SEARCH_OPTIONS, state="readonly",
                         width=24).pack(side="left")
        kind_changed()

    def _ok(self) -> None:
        self.result = {source: {key: var.get() for key, var in v.items()} for source, v in self.vars.items()}
        self.destroy()

    def ask(self) -> dict[str, dict] | None:
        """Wait for the user. The settings like in __init__, or None when it was cancelled."""
        self.grab_set()
        self.focus_set()
        self.wait_window()
        return self.result


class SongPicker(tk.Toplevel):
    """The songs or videos of a link with check boxes, to choose which ones to download."""

    ON, OFF = "☑", "☐"

    def __init__(self, app: "App", name: str, tracks: list, picked: list[int] | None, action: str, done) -> None:
        """
        picked: the indexes checked at first, None = all. done() is called once, with the checked
        indexes, or None when it was cancelled.
        """
        super().__init__(app)
        self.title(tr("Choose what to download"))
        self.configure(bg=BG)
        self.geometry(f"900x560+{app.winfo_rootx() + 60}+{app.winfo_rooty() + 30}")
        self.minsize(620, 360)
        self.transient(app)
        self.action, self.done = action, done
        self.checked = [picked is None] * len(tracks)
        for i in picked or []:
            self.checked[i] = True
        self.texts = [f"{t.title} {t.artist}".casefold() for t in tracks]
        self.shown = list(range(len(tracks)))   # rows that match the search
        self.anchor: int | None = None          # last row clicked, start of a Shift+click range

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=name, style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=tr("Click a row to check or uncheck it. Shift+click does the same for all the rows in between."),
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 10))

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(0, 8))
        ttk.Label(row, text=tr("Search")).pack(side="left", padx=(0, 8))
        self.search_var = tk.StringVar()
        search = ttk.Entry(row, textvariable=self.search_var)
        search.pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", lambda *_: self._filter())
        ttk.Button(row, text=tr("Check all"), command=lambda: self._set(self.shown, True)).pack(side="left", padx=(8, 0))
        ttk.Button(row, text=tr("Uncheck all"), command=lambda: self._set(self.shown, False)).pack(side="left", padx=(8, 0))

        buttons = ttk.Frame(f)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        self.ok_btn = ttk.Button(buttons, style="Accent.TButton", command=self._ok)
        self.ok_btn.pack(side="right")
        ttk.Button(buttons, text=tr("Cancel"), command=self._cancel).pack(side="right", padx=8)
        self.count = ttk.Label(buttons, style="Muted.TLabel")
        self.count.pack(side="left")

        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("on", "n", "title", "artist"), show="headings", selectmode="browse")
        for col, text, width, stretch in (("on", "", 36, False), ("n", "#", 50, False), ("title", tr("Title"), 440, True),
                                          ("artist", tr("Artist / channel"), 260, True)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("off", foreground=MUTED)
        for i, t in enumerate(tracks):
            self.tree.insert("", "end", iid=str(i), values=("", i + 1, t.title, t.artist))
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<Shift-Button-1>", self._shift_click)
        self.tree.bind("<space>", self._space)

        self._update(self.shown)
        self.tree.focus_set()
        self.tree.focus("0")
        self.tree.selection_set("0")
        self.bind("<Return>", lambda _: self._ok())
        self.bind("<Escape>", lambda _: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.grab_set()

    def _set(self, rows: list[int], on: bool) -> None:
        for i in rows:
            self.checked[i] = on
        self._update(rows)

    def _update(self, rows: list[int]) -> None:
        for i in rows:
            on = self.checked[i]
            self.tree.set(str(i), "on", self.ON if on else self.OFF)
            self.tree.item(str(i), tags=() if on else ("off",))
        n = sum(self.checked)
        self.count.configure(text=tr("{0} of {1} chosen", n, len(self.checked)))
        self.ok_btn.configure(text=f"{self.action} ({n})", state="normal" if n else "disabled")

    def _click(self, event: tk.Event) -> None:
        iid = self.tree.identify_row(event.y)   # empty on the headings
        if iid:
            self.anchor = int(iid)
            self._set([self.anchor], not self.checked[self.anchor])

    def _shift_click(self, event: tk.Event) -> None:
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        if self.anchor not in self.shown:
            self._click(event)
            return
        a, b = sorted((self.shown.index(self.anchor), self.shown.index(int(iid))))
        self._set(self.shown[a:b + 1], self.checked[self.anchor])

    def _space(self, _: tk.Event) -> str:
        iid = self.tree.focus()
        if iid and int(iid) in self.shown:
            self.anchor = int(iid)
            self._set([self.anchor], not self.checked[self.anchor])
        return "break"

    def _filter(self) -> None:
        words = self.search_var.get().casefold().split()
        self.shown = [i for i, text in enumerate(self.texts) if all(w in text for w in words)]
        self.tree.set_children("", *map(str, self.shown))

    def _ok(self) -> None:
        if any(self.checked):
            self._close([i for i, on in enumerate(self.checked) if on])

    def _cancel(self) -> None:
        self._close(None)

    def _close(self, result: list[int] | None) -> None:
        self.destroy()
        self.done(result)


class FailedDialog(tk.Toplevel):
    """Everything that wasn't downloaded, so the user can copy each one and look for it by hand."""

    def __init__(self, app: "App", groups: dict[str, tuple[str, list[tuple]]], noun: str = "songs") -> None:
        """groups: see App._failed_groups()."""
        super().__init__(app)
        self.title(tr("{0} not downloaded", tr(noun).capitalize()))
        self.configure(bg=BG)
        self.geometry(f"900x520+{app.winfo_rootx() + 60}+{app.winfo_rooty() + 50}")
        self.minsize(520, 300)
        self.transient(app)
        self.app = app
        failed = [item for _, items in groups.values() for item in items]
        self.lines = [t.label for _, t, _ in failed]         # shown
        self.copies = [t.copy_text for _, t, _ in failed]    # copied: 'Artist - Title', or the link
        self.searches = [t.search_text for _, t, _ in failed]
        self.keys = list(groups)                             # the playlists
        self.group_of: list[int] = []                        # row -> which playlist it belongs to
        links = any(c != line for c, line in zip(self.copies, self.lines))

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        top = ttk.Frame(f)
        top.pack(fill="x")
        if len(groups) > 1:
            self.retry_btns = [
                ttk.Button(top, text=tr("Retry all, one by one"), command=app.retry_failed),
                ttk.Button(top, text=tr("Retry selected playlist"), style="Accent.TButton", command=self._retry_selected)]
        else:
            self.retry_btns = [ttk.Button(top, text=tr("Retry failed"), style="Accent.TButton", command=app.retry_failed)]
        for b in self.retry_btns:
            b.pack(side="right", padx=(8, 0))
        ttk.Label(top, text=trn(len(failed), "{0} {1} was not downloaded", "{0} {1} were not downloaded",
                                tr(noun if len(failed) > 1 else noun.rstrip("s"))),
                  style="Title.TLabel").pack(side="left")
        ttk.Label(f, text=tr("Double-click a row (or select it and press Ctrl+C) to copy ") +
                          (tr("its link.") if links else tr("it, then paste it into YouTube.")),
                  style="Muted.TLabel", wraplength=840, justify="left").pack(anchor="w", pady=(4, 10))

        buttons = ttk.Frame(f)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        jobs = {job["failed_file"]: job for job in app.row_job.values()}
        paths = [dl.failed_path(jobs[key]["out_dir"], jobs[key]["playlist"]) for key in groups]
        where = (tr("The list is also saved in {0}", paths[0]) if len(paths) == 1 else
                 tr("Each playlist also has its own list, saved where its files are: ")
                 + ", ".join(os.path.basename(p) for p in paths[:4]) + (tr("…") if len(paths) > 4 else ""))
        ttk.Label(f, text=where, style="Muted.TLabel", font=("Segoe UI", 8), wraplength=840,
                  justify="left").pack(side="bottom", anchor="w", pady=(8, 0))

        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("n", "song", "why"), show="headings", selectmode="extended")
        for col, text, width, stretch in (("n", "#", 40, False), ("song", tr("Title"), 420, True),
                                          ("why", tr("Reason"), 360, True)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("copied", foreground=MUTED)
        self.tree.tag_configure("header", background=CONTROL, font=("Segoe UI Semibold", 10))
        for g, (name, items) in enumerate(groups.values()):
            if len(groups) > 1:
                self.tree.insert("", "end", iid=f"g{g}", values=("", name, tr("{0} not downloaded", len(items))),
                                 tags=("header",))
            for n, (_, _, why) in enumerate(items, 1):
                i = len(self.group_of)
                self.tree.insert("", "end", iid=str(i), values=(n, self.lines[i], why))
                self.group_of.append(g)
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-Button-1>", lambda _: self._copy_selected())
        self.tree.bind("<Control-KeyPress>",   # the key C, whatever the keyboard language
                       lambda e: self._copy_selected() if e.keycode == 67 or e.keysym.lower() == "c" else None)
        if self.lines:
            self.tree.selection_set("0")
            self.tree.focus("0")
        self.tree.focus_set()

        ttk.Button(buttons, text=tr("Copy"), command=self._copy_selected).pack(side="left")
        ttk.Button(buttons, text=tr("Copy all"), command=self._copy_all).pack(side="left", padx=8)
        ttk.Button(buttons, text=tr("Search on YouTube"), command=lambda: self._search("youtube")).pack(side="left")
        ttk.Button(buttons, text=tr("Search on YouTube Music"),
                   command=lambda: self._search("ytmusic")).pack(side="left", padx=8)
        ttk.Button(buttons, text=tr("Close"), command=self.destroy).pack(side="right")
        self.copied = ttk.Label(buttons, style="Good.TLabel")
        self.copied.pack(side="right", padx=8)
        self.bind("<Escape>", lambda _: self.destroy())

    def _selected(self) -> list[int]:
        """The selected rows; selecting a playlist's header selects everything in it."""
        chosen = set(self.tree.selection())
        return [i for i, g in enumerate(self.group_of) if str(i) in chosen or f"g{g}" in chosen]

    def _retry_selected(self) -> None:
        keys = {self.keys[self.group_of[i]] for i in self._selected()}
        if keys:
            self.app.retry_failed(list(keys))

    def _set_clipboard(self, text: str, note: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.copied.configure(text=note)

    def _copy_selected(self) -> None:
        rows = self._selected()
        if not rows:
            return
        self._set_clipboard("\n".join(self.copies[i] for i in rows),
                            tr("Copied: {0}", self.copies[rows[0]][:60]) if len(rows) == 1 else tr("Copied {0}", len(rows)))
        for i in rows:  # grey out what was already copied, so it's easy to see where you are
            self.tree.item(str(i), tags=("copied",))

    def _copy_all(self) -> None:
        self._set_clipboard("\n".join(self.copies), tr("Copied all {0}", len(self.copies)))

    def _search(self, site: str) -> None:
        from urllib.parse import quote_plus

        base = {"youtube": "https://www.youtube.com/results?search_query=",
                "ytmusic": "https://music.youtube.com/search?q="}[site]
        for i in self._selected()[:10]:  # don't open dozens of tabs by accident
            webbrowser.open(base + quote_plus(self.searches[i]))


class History(tk.Toplevel):
    """Everything that was downloaded, newest first, with a button on each row that shows it in its folder."""

    def __init__(self, app: "App") -> None:
        super().__init__(app)
        self.title(tr("History"))
        self.configure(bg=BG)
        self.geometry(f"{px(self, 1000)}x{px(self, 560)}+{app.winfo_rootx() + 40}+{app.winfo_rooty() + 20}")
        self.minsize(px(self, 760), px(self, 360))
        self.entries: dict[str, dict] = {}   # row -> record of history.py
        self.shown: list[str] = []           # rows that match the search, from top to bottom
        self.buttons: list[tk.Label] = []
        self.placing = False

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=tr("History"), style="Title.TLabel").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 10))
        ttk.Label(row, text=tr("Search")).pack(side="left", padx=(0, 8))
        self.search_var = tk.StringVar(self)
        ttk.Entry(row, textvariable=self.search_var).pack(side="left", fill="x", expand=True)
        self.search_var.trace_add("write", lambda *_: self._filter())

        bottom = ttk.Frame(f)
        bottom.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(bottom, text=tr("Close"), command=self.destroy).pack(side="right")
        self.clear_btn = ttk.Button(bottom, text=tr("Clear history"), command=self._clear)
        self.clear_btn.pack(side="right", padx=8)
        self.remove_btn = ttk.Button(bottom, text=tr("Remove from history"), command=self._remove)
        self.remove_btn.pack(side="right")
        self.msg = ttk.Label(bottom, style="Muted.TLabel")
        self.msg.pack(side="left")

        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("name", "type", "size", "time", "folder", "open"), show="headings",
                                 selectmode="extended")
        for col, text, width, stretch in (("name", tr("Name"), 250, True), ("type", tr("Type"), 100, False),
                                          ("size", tr("Size"), 80, False), ("time", tr("Downloaded on"), 130, False),
                                          ("folder", tr("Folder"), 330, True), ("open", "", 44, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=px(self, width), minwidth=px(self, min(width, 90)), stretch=stretch, anchor="w")
        scroll = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)

        def scrolled(first: str, last: str) -> None:
            scroll.set(first, last)
            self._place_later()

        self.tree.configure(yscrollcommand=scrolled)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Configure>", lambda _: self._place_later())
        self.tree.bind("<B1-Motion>", lambda _: self._place_later(), add="+")   # a column is being resized
        self.tree.bind("<ButtonRelease-1>", lambda _: self._place_later(), add="+")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._update())
        self.tree.bind("<Double-1>", lambda e: self._show(self.tree.identify_row(e.y)))
        self.tree.bind("<Delete>", lambda _: self._remove())
        self.bind("<Escape>", lambda _: self.destroy())
        self.reload()
        self.tree.focus_set()

    # A table can't hold buttons: these lie on top of the rows that are visible now
    def _place_later(self) -> None:
        if not self.placing:
            self.placing = True
            self.after_idle(self._place_buttons)

    def _place_buttons(self) -> None:
        self.placing = False
        used = 0
        first = max(int(self.tree.yview()[0] * len(self.shown)) - 2, 0)   # roughly the first visible row
        for iid in self.shown[first:first + 200]:
            cell = self.tree.bbox(iid, "open")
            if not cell:
                if used:   # below the last visible row
                    break
                continue
            if used == len(self.buttons):
                self.buttons.append(self._new_button())
            b = self.buttons[used]
            used += 1
            b.row = iid
            x, y, width, height = cell
            b.place(x=x + px(self, 5), y=y + px(self, 2), width=width - px(self, 10), height=height - px(self, 4))
        for b in self.buttons[used:]:
            b.place_forget()

    def _new_button(self) -> tk.Label:
        b = tk.Label(self.tree, text="\U0001F4C2", bg=CONTROL, fg=FG, font=("Segoe UI Emoji", 9), cursor="hand2")
        b.bind("<Enter>", lambda _: (b.configure(bg=HOVER), self.msg.configure(text=tr("Show in folder"))))
        b.bind("<Leave>", lambda _: (b.configure(bg=CONTROL), self._update()))
        b.bind("<Button-1>", lambda _: self._show(b.row))
        b.bind("<MouseWheel>", lambda e: self.tree.event_generate("<MouseWheel>", delta=e.delta))
        return b

    def reload(self) -> None:
        note = ""
        try:
            entries = history.load()
        except OSError as e:
            entries, note = [], tr("Could not read the history: {0}", e.strerror or e)
        self.tree.delete(*self.entries)
        self.entries = {}
        for e in reversed(entries):   # add() puts each one at the top
            self._insert(e)
        self._filter()
        if note:
            self.msg.configure(text=note)

    def _insert(self, e: dict) -> None:
        folder, name = os.path.split(e["path"])
        ext = os.path.splitext(name)[1][1:].lower()
        kind = tr(KINDS.get(e["kind"], "File"))
        when = time.strftime("%d/%m/%Y %H:%M", time.localtime(e["time"]))
        iid = self.tree.insert("", 0, values=(name, f"{kind} · {ext}" if ext else kind, dl._size(e["size"]), when,
                                              folder, ""))
        self.entries[iid] = e

    def add(self, entry: dict) -> None:
        """A file was downloaded while the window is open."""
        self._insert(entry)
        self._filter()

    def _filter(self) -> None:
        words = self.search_var.get().casefold().split()
        rows = list(self.entries)[::-1]   # newest first
        # (not the values of the table: Tk turns a name like 007 into a number)
        self.shown = [r for r in rows if all(w in self.entries[r]["path"].casefold() for w in words)]
        self.tree.detach(*rows)
        self.tree.set_children("", *self.shown)
        self._update()
        self._place_later()

    def _update(self) -> None:
        selected = len(self.tree.selection())
        self.remove_btn.configure(state="normal" if selected else "disabled")
        self.clear_btn.configure(state="normal" if self.entries else "disabled")
        if not self.entries:
            text = tr("Nothing has been downloaded yet.")
        elif selected > 1:
            text = tr("{0} selected", selected)
        elif selected:   # the column is often too narrow for the whole folder
            text = self.entries[self.tree.selection()[0]]["path"]
        else:
            size = dl._size(sum(self.entries[r]["size"] for r in self.shown))
            text = trn(len(self.shown), "{0} file · {1}", "{0} files · {1}", size)
        self.msg.configure(text=text)

    def _show(self, iid: str) -> None:
        if iid not in self.entries:   # double click on a heading or on empty space
            return
        show_in_folder(self.entries[iid]["path"], self)

    def _forget(self, entries: list[dict]) -> None:
        try:
            history.remove(entries)
        except OSError as e:
            messagebox.showerror(tr("Error"), tr("Could not save the history: {0}", e.strerror or e), parent=self)
        self.reload()

    def _remove(self) -> None:
        rows = self.tree.selection()
        if rows:
            self._forget([self.entries[r] for r in rows])

    def _clear(self) -> None:
        if messagebox.askyesno(tr("Clear history"), tr("Remove every record from the history?\n"
                                                       "The downloaded files are not deleted."), parent=self):
            self._forget(list(self.entries.values()))


class Organizer(tk.Toplevel):
    """Order the songs of some folders by the date they were added and name them by title only."""

    def __init__(self, app: "App") -> None:
        super().__init__(app)
        self.title(tr("Organize songs"))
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
        ttk.Label(f, text=tr("Organize songs"), style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=tr("Sorts the songs of each folder by the date and time they were added, oldest first, and "
                          "renames them to their title, without the artist."),
                  style="Muted.TLabel", wraplength=940, justify="left").pack(anchor="w", pady=(4, 10))

        row = ttk.Frame(f)
        row.pack(fill="x")
        self.folder_list = tk.Listbox(row, height=4, bg=PANEL, fg=FG, selectbackground=SELECTED, selectforeground=FG,
                                      borderwidth=0, highlightthickness=0, font=("Segoe UI", 10),
                                      selectmode="extended")
        self.folder_list.pack(side="left", fill="both", expand=True)
        side = ttk.Frame(row)
        side.pack(side="left", padx=(8, 0), anchor="n")
        self.add_btn = ttk.Button(side, text=tr("Add folder…"), command=self._add)
        self.add_btn.pack(fill="x")
        self.remove_btn = ttk.Button(side, text=tr("Remove"), command=self._remove)
        self.remove_btn.pack(fill="x", pady=(6, 0))

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 8))
        ttk.Checkbutton(row, text=tr("Include subfolders"), variable=self.sub_var, style="Opt.TCheckbutton",
                        command=self._scan).pack(side="left")
        ttk.Checkbutton(row, text=tr("Number in front of the title (keeps the order in the folder)"),
                        variable=self.number_var, style="Opt.TCheckbutton",
                        command=self._preview).pack(side="left", padx=(20, 0))

        buttons = ttk.Frame(f)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        self.apply_btn = ttk.Button(buttons, text=tr("Rename"), style="Accent.TButton", command=self._apply)
        self.apply_btn.pack(side="left")
        self.undo_btn = ttk.Button(buttons, text=tr("Undo"), command=self._undo, state="disabled")
        self.undo_btn.pack(side="left", padx=8)
        ttk.Button(buttons, text=tr("Close"), command=self.destroy).pack(side="right")
        self.msg = ttk.Label(buttons, style="Muted.TLabel")
        self.msg.pack(side="left", padx=8)

        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("added", "old", "new", "folder"), show="headings",
                                 selectmode="browse")
        for col, text, width, stretch in (("added", tr("Added"), 140, False), ("old", tr("Name now"), 320, True),
                                          ("new", tr("New name"), 300, True), ("folder", tr("Folder"), 160, True)):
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
        folder = filedialog.askdirectory(parent=self, title=tr("Choose a folder with songs"), initialdir=start)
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
            self.msg.configure(text=note or tr("Add a folder to start."))
            return
        self.msg.configure(text=tr("Reading the songs…"))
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
                self.msg.configure(text=tr("Could not read the songs: {0}", result['error']))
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
            note = tr("Could not read the folder: {0}", e.strerror or e)
        for song, new in planned:
            added = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(song.added))
            same = new == song.name
            self.tree.insert("", "end", values=(added, song.name, tr("No change") if same else new,
                                                os.path.basename(song.folder)), tags=("same",) if same else ())
            if not same:
                self.changes.append((song.path, os.path.join(song.folder, new)))
        self.apply_btn.configure(state="normal" if self.changes else "disabled")
        self.msg.configure(text=note or tr("{0} songs, {1} to rename", len(planned), len(self.changes)))

    def _apply(self) -> None:
        done, errors = organizer.rename_all(self.changes)
        history.renamed(done)
        if done:
            self.undo_pairs = done
            self.undo_btn.configure(state="normal")
        self._finish(tr("✓ {0} songs renamed", len(done)), errors)

    def _undo(self) -> None:
        pairs = [(new, old) for old, new in reversed(self.undo_pairs)]
        done, errors = organizer.rename_all(pairs)
        history.renamed(done)
        undone = {new for new, _ in done}
        self.undo_pairs = [(old, new) for old, new in self.undo_pairs if new not in undone]
        self.undo_btn.configure(state="normal" if self.undo_pairs else "disabled")
        self._finish(tr("✓ {0} songs have their old name again", len(done)), errors)

    def _finish(self, note: str, errors: list[str]) -> None:
        window = self.master.history_window
        if window and window.winfo_exists():
            window.reload()
        self._scan(note + (tr(", {0} failed", len(errors)) if errors else ""))
        if errors:
            more = tr("\n"
                      "… and {0} more", len(errors) - 10) if len(errors) > 10 else ""
            messagebox.showwarning(tr("Some songs were not renamed"), "\n".join(errors[:10]) + more, parent=self)


class Settings(tk.Toplevel):
    """The settings of the app: YouTube login, Spotify login, language and update, each in its own tab."""

    TABS = {"youtube": "YouTube", "spotify": "Spotify", "language": "Language", "update": "Update"}

    def __init__(self, app: "App", tab: str = "youtube") -> None:
        super().__init__(app)
        self.withdraw()   # shown when it is in place
        self.title(tr("Settings"))
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app)

        f = ttk.Frame(self, padding=20)
        f.pack(fill="both", expand=True)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 16))
        self.tab_var = tk.StringVar(self, tab)
        for key, text in self.TABS.items():
            ttk.Radiobutton(bar, text=tr(text), value=key, variable=self.tab_var, style="Seg.Toolbutton",
                            command=self._show_tab, width=12).pack(side="left", padx=(0, 4))
        ttk.Button(f, text=tr("Close"), command=self.destroy).pack(side="bottom", anchor="e", pady=(16, 0))

        pages = ttk.Frame(f)
        pages.pack(fill="both", expand=True)
        pages.columnconfigure(0, weight=1)
        pages.rowconfigure(0, weight=1)
        self.pages = {"youtube": YouTubeLogin(pages, app), "spotify": ApiSettings(pages, app),
                      "language": LanguagePage(pages, app), "update": UpdatePage(pages, app)}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nswe")
        self.update_idletasks()   # as large as the largest page, whichever tab is open
        pages.configure(width=pages.winfo_reqwidth(), height=pages.winfo_reqheight())
        pages.grid_propagate(False)
        self._show_tab()

        self.bind("<Escape>", lambda _: self.destroy())
        self.update_idletasks()
        x, y = app.winfo_rootx() + 60, app.winfo_rooty() + 20
        room = self.winfo_screenheight() - self.winfo_reqheight() - 90   # title bar and taskbar
        self.geometry(f"+{max(x, 0)}+{max(min(y, room), 0)}")
        self.deiconify()
        self.grab_set()

    def _show_tab(self) -> None:
        for key, page in self.pages.items():
            if key == self.tab_var.get():
                page.grid()
            else:
                page.grid_remove()

    def running_changed(self) -> None:
        """A download has started or ended."""
        self.pages["language"].refresh()
        self.pages["update"].refresh()


class LanguagePage(ttk.Frame):
    def __init__(self, parent: tk.Misc, app: "App") -> None:
        super().__init__(parent)
        self.app = app
        row = ttk.Frame(self)
        row.pack(fill="x")
        ttk.Label(row, text=tr("Language")).pack(side="left", padx=(0, 12))
        self.box = ttk.Combobox(row, values=list(i18n.LANGUAGES.values()), state="readonly", width=14)
        self.box.set(i18n.LANGUAGES[i18n.language()])
        self.box.pack(side="left")
        self.box.bind("<<ComboboxSelected>>", lambda _: self._chosen())
        self.note = ttk.Label(self, style="Muted.TLabel", justify="left", wraplength=620)
        self.note.pack(anchor="w", pady=(12, 0))
        self.refresh()

    def refresh(self) -> None:
        # the main window is built again, not possible during a download
        running = self.app.running or self.app.updating
        self.box.configure(state="disabled" if running else "readonly")
        self.note.configure(text=tr("The language can be changed when the download has ended.") if running else
                            tr("The change is made at once. Your settings, the queue and the list stay as they are."))

    def _chosen(self) -> None:
        code = next(c for c, name in i18n.LANGUAGES.items() if name == self.box.get())
        if code != i18n.language():
            app = self.app
            dl.save_config({**dl.load_config(), "language": code})
            app._change_language(code)   # closes this window too
            app._open_settings("language")


class UpdatePage(ttk.Frame):
    """Page to update yt-dlp, the program that does the downloads."""

    def __init__(self, parent: tk.Misc, app: "App") -> None:
        super().__init__(parent)
        self.app = app
        ttk.Label(self, style="Muted.TLabel", justify="left", wraplength=px(self, 560),
                  text=tr("The downloads are done by yt-dlp. YouTube and other sites change often, and then downloads "
                          "fail until yt-dlp is updated. If downloads that used to work start failing, update it here."),
                  ).pack(anchor="w", pady=(0, 14))
        self.version = ttk.Label(self)
        self.version.pack(anchor="w")
        row = ttk.Frame(self)
        row.pack(anchor="w", pady=(14, 0))
        self.update_btn = ttk.Button(row, text=tr("Update yt-dlp"), style="Accent.TButton", command=self._update)
        self.update_btn.pack(side="left")
        self.restart_btn = ttk.Button(row, text=tr("Restart the app"), command=self._restart)
        self.msg = ttk.Label(self, justify="left", wraplength=px(self, 560), style="Muted.TLabel")
        self.msg.pack(anchor="w", pady=(14, 0))
        self.refresh()

    def refresh(self) -> None:
        on_disk, running = updater.installed(), dl.yt_dlp.version.__version__
        self.version.configure(text=tr("Installed version: {0}", on_disk or running))
        busy = self.app.running or self.app.updating
        self.update_btn.configure(state="disabled" if busy else "normal")
        if self.app.updating:
            self._message(tr("Updating…"), "Muted.TLabel")
        elif self.app.running:
            self._message(tr("yt-dlp can be updated when the download has ended."), "Muted.TLabel")
        elif on_disk and updater._numbers(on_disk) != updater._numbers(running):
            self.updated()
        else:
            self._message("", "Muted.TLabel")

    def updated(self) -> None:
        self._message(tr("✓ Updated. Restart the app to use the new version."), "Good.TLabel")
        self.restart_btn.pack(side="left", padx=(8, 0))

    def _update(self) -> None:
        app = self.app
        if app.running or app.updating:
            return
        app.updating = True
        self.refresh()
        result: dict = {"step": ""}

        def work() -> None:
            try:
                result["new"] = updater.update(lambda text: result.update(step=text))
            except updater.UpdateError as e:
                result["error"] = str(e)
            except Exception as e:
                result["error"] = tr("The update failed: {0}", e)

        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def check() -> None:   # through the app: the settings can be closed in the meantime
            # the settings may also have been opened again since: show it on the page that is there now
            window = app.settings
            page = window.pages["update"] if window and window.winfo_exists() else None
            if thread.is_alive():
                if page:
                    page._message(result["step"], "Muted.TLabel")
                app.after(200, check)
                return
            app.updating = False
            if page:
                window.running_changed()
            if "error" in result:
                text, style = result["error"], "Warn.TLabel"
            elif result["new"]:
                text, style = tr("✓ Updated. Restart the app to use the new version."), "Good.TLabel"
            else:
                text, style = tr("✓ You already have the newest version."), "Good.TLabel"
            if page and result.get("new"):
                page.updated()
            elif page:
                page._message(text, style)
            else:
                app.status_var.set(f"yt-dlp: {text}")

        check()

    def _restart(self) -> None:
        self.app.restart = True
        self.winfo_toplevel().destroy()
        self.app._close()

    def _message(self, text: str, style: str) -> None:
        self.msg.configure(text=text, style=style)


class ApiSettings(ttk.Frame):
    """Page for entering and testing Spotify API keys and logging in to Spotify."""

    STEPS = (
        "Without this, Spotify only shows the first 100 songs of a playlist.\n"
        "With API keys + a Spotify login, every song of your own playlists is read.\n\n"
        "1.  Open the Spotify developer dashboard and log in with your Spotify account.\n"
        "2.  Click \u201cCreate app\u201d. Any name and description work. For Redirect URI enter\n"
        "     http://127.0.0.1:8888/callback and tick \u201cWeb API\u201d.\n"
        "3.  Open the app\u2019s Settings, copy the Client ID and Client Secret below, click Test & Save.\n"
        "4.  Click \u201cLog in with Spotify\u201d and approve in the browser."
    )

    def __init__(self, parent: tk.Misc, app: "App") -> None:
        super().__init__(parent)
        self.app = app
        cfg = dl.load_config()
        self.id_var = tk.StringVar(value=cfg.get("client_id", ""))
        self.secret_var = tk.StringVar(value=cfg.get("client_secret", ""))
        self.msg_var = tk.StringVar()

        f = self
        f.columnconfigure(0, weight=1)
        ttk.Label(f, text=tr(self.STEPS), style="Muted.TLabel", justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Button(f, text=tr("Open Spotify dashboard"),
                   command=lambda: webbrowser.open(dl.DASHBOARD_URL)).grid(row=2, column=0, columnspan=3, sticky="w")

        fields = ttk.Frame(f)
        fields.grid(row=3, column=0, columnspan=3, sticky="we", pady=(16, 0))
        fields.columnconfigure(1, weight=1)
        ttk.Label(fields, text=tr("Client ID")).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=(0, 6))
        ttk.Entry(fields, textvariable=self.id_var).grid(row=0, column=1, sticky="we", pady=(0, 6))
        ttk.Label(fields, text=tr("Client Secret")).grid(row=1, column=0, sticky="w", padx=(0, 12))
        self.secret_entry = ttk.Entry(fields, textvariable=self.secret_var, show="•")
        self.secret_entry.grid(row=1, column=1, sticky="we")
        self.show_btn = ttk.Button(fields, text=tr("Show"), width=max(len(tr("Show")), len(tr("Hide"))) + 2, command=self._toggle_secret)
        self.show_btn.grid(row=1, column=2, padx=(8, 0))

        self.msg = ttk.Label(f, textvariable=self.msg_var, wraplength=520, justify="left")
        self.msg.grid(row=5, column=0, columnspan=3, sticky="w", pady=(12, 0))

        buttons = ttk.Frame(f)
        buttons.grid(row=6, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text=tr("Remove keys"), command=self._remove).pack(side="left", padx=(0, 8))
        self.save_btn = ttk.Button(buttons, text=tr("Test & Save"), style="Accent.TButton", command=self._save)
        self.save_btn.pack(side="left")

        # Login section
        ttk.Separator(f).grid(row=8, column=0, columnspan=3, sticky="we", pady=16)
        login_row = ttk.Frame(f)
        login_row.grid(row=9, column=0, columnspan=3, sticky="we")
        self.login_label = ttk.Label(login_row, wraplength=380, justify="left")
        self.login_label.pack(side="left")
        self.logout_btn = ttk.Button(login_row, text=tr("Log out"), command=self._logout)
        self.logout_btn.pack(side="right")
        self.login_btn = ttk.Button(login_row, text=tr("Log in with Spotify"), style="Accent.TButton",
                                    command=self._login)
        self.login_btn.pack(side="right", padx=8)
        self._refresh_login()
        ttk.Label(f, text=tr("Saved on this computer in {0}", dl.CONFIG_PATH), style="Muted.TLabel",
                  font=("Segoe UI", 8)).grid(row=7, column=0, columnspan=3, sticky="w", pady=(12, 0))

    def _toggle_secret(self) -> None:
        hidden = self.secret_entry.cget("show") == "•"
        self.secret_entry.configure(show="" if hidden else "•")
        self.show_btn.configure(text=tr("Hide") if hidden else tr("Show"))

    def _save(self) -> None:
        cid, secret = self.id_var.get().strip(), self.secret_var.get().strip()
        if not cid or not secret:
            self._message(tr("Enter both the Client ID and the Client Secret."), "Warn.TLabel")
            return
        self._message(tr("Testing the keys with Spotify…"), "Muted.TLabel")
        self.save_btn.configure(state="disabled")
        result: dict = {}
        thread = threading.Thread(target=lambda: result.update(error=dl.test_credentials(cid, secret)), daemon=True)
        thread.start()

        def check() -> None:
            if not self.winfo_exists():   # closed before the answer: nothing is saved
                return
            if thread.is_alive():
                self.after(200, check)
                return
            self.save_btn.configure(state="normal")
            self._tested(cid, secret, result.get("error"))

        check()

    def _tested(self, cid: str, secret: str, error: str | None) -> None:
        if error:
            self._message(error, "Warn.TLabel")
            return
        if (cid, secret) != dl.get_credentials():
            dl.logout()  # a login belongs to the old keys
        dl.save_config({**dl.load_config(), "client_id": cid, "client_secret": secret})
        self.app._refresh_api_label()
        self._message(tr("✓ Keys work and are saved. Now log in with Spotify below."), "Good.TLabel")
        self._refresh_login()

    def _refresh_login(self) -> None:
        has_keys = dl.get_credentials() is not None
        if has_keys and dl.is_logged_in():
            user = dl.load_config().get("user_name", "Spotify")
            self.login_label.configure(text=tr("✓ Logged in as {0}", user), style="Good.TLabel")
        elif has_keys:
            self.login_label.configure(text=tr("Not logged in. Needed to read more than 100 songs."),
                                       style="Warn.TLabel")
        else:
            self.login_label.configure(text=tr("Save your keys first, then log in."), style="Muted.TLabel")
        self.login_btn.configure(state="normal" if has_keys else "disabled")
        self.logout_btn.configure(state="normal" if dl.is_logged_in() else "disabled")

    def _login(self) -> None:
        creds = dl.get_credentials()
        if not creds:
            return
        self.login_btn.configure(state="disabled")
        self.login_label.configure(text=tr("Waiting for you to approve in the browser…"), style="Muted.TLabel")
        result: dict = {}
        app, earlier = self.app, self.app.login_thread

        def work() -> None:
            try:
                if earlier and earlier.is_alive():   # never approved in the browser: it still waits for the answer
                    dl.cancel_login()
                    earlier.join(5)
                result["name"] = dl.login(*creds)
            except Exception as e:
                result["error"] = str(e).splitlines()[0][:200] if str(e) else type(e).__name__

        thread = app.login_thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def check() -> None:
            if app.login_thread is not thread:   # started again in the meantime
                return
            if thread.is_alive():
                app.after(300, check)
                return
            if not self.winfo_exists():   # the settings were closed while approving
                app._refresh_api_label()
                return
            self._refresh_login()
            if "error" in result:
                self.login_label.configure(text=tr("Login failed: {0}", result['error']), style="Warn.TLabel")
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
        self.id_var.set("")
        self.secret_var.set("")
        self._message(tr("The keys were removed."), "Muted.TLabel")
        self._refresh_login()

    def _message(self, text: str, style: str) -> None:
        self.msg_var.set(text)
        self.msg.configure(style=style)


class YouTubeLogin(ttk.Frame):
    """Page to log in to YouTube with the cookies of a browser or of a cookies.txt file."""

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

    def __init__(self, parent: tk.Misc, app: "App") -> None:
        super().__init__(parent)
        self.app = app
        login = dl.youtube_login() or dl.load_config().get("youtube") or {}
        browsers = dl.installed_browsers()
        self.mode_var = tk.StringVar(value="browser" if login.get("browser") else "file")
        self.browser_var = tk.StringVar(value=dl.BROWSERS[login.get("browser") or browsers[0]])
        self.file_var = tk.StringVar(value=login.get("file", ""))
        self.pause_var = tk.BooleanVar(value=dl.load_config().get("pause_between", True))
        self.msg_var = tk.StringVar()

        f = self
        f.columnconfigure(0, weight=1)
        ttk.Label(f, text=tr(self.INTRO), style="Muted.TLabel", justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(0, 14))

        # Option 1: cookies.txt (works with every browser)
        ttk.Radiobutton(f, text=tr("Use a cookies.txt file (works with every browser, recommended)"),
                        value="file", variable=self.mode_var, style="Opt.TRadiobutton",
                        command=self._mode_changed).grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text=tr(self.FILE_STEPS), style="Muted.TLabel", justify="left").grid(
            row=3, column=0, columnspan=3, sticky="w", padx=(24, 0), pady=(4, 6))
        file_row = ttk.Frame(f)
        file_row.grid(row=4, column=0, columnspan=3, sticky="we", padx=(24, 0))
        self.file_entry = ttk.Entry(file_row, textvariable=self.file_var, width=60)
        self.file_entry.pack(side="left", fill="x", expand=True)
        self.file_btn = ttk.Button(file_row, text=tr("Browse…"), command=self._browse)
        self.file_btn.pack(side="left", padx=(8, 0))
        self.ext_btn = ttk.Button(file_row, text=tr("Get the extension"), command=lambda: webbrowser.open(
            "https://chromewebstore.google.com/search/Get%20cookies.txt%20LOCALLY"))
        self.ext_btn.pack(side="left", padx=(8, 0))

        # Option 2: straight from a browser
        ttk.Radiobutton(f, text=tr("Use the login of my browser"), value="browser", variable=self.mode_var,
                        style="Opt.TRadiobutton", command=self._mode_changed).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(16, 0))
        browser_row = ttk.Frame(f)
        browser_row.grid(row=6, column=0, columnspan=3, sticky="we", padx=(24, 0), pady=(4, 0))
        self.browser_box = ttk.Combobox(browser_row, textvariable=self.browser_var, state="readonly", width=14,
                                        values=[dl.BROWSERS[b] for b in browsers])
        self.browser_box.pack(side="left")
        ttk.Label(browser_row, style="Muted.TLabel", justify="left",
                  text=tr("Firefox works best. Chrome, Edge, Brave and Opera lock and encrypt their\n"
                       "cookies on Windows, so this usually fails with them: then use a cookies.txt file.")
                  ).pack(side="left", padx=(12, 0))

        ttk.Separator(f).grid(row=7, column=0, columnspan=3, sticky="we", pady=16)
        ttk.Checkbutton(f, text=tr("Wait a few seconds between downloads from YouTube (recommended: "
                                "makes blocks much rarer)"),
                        variable=self.pause_var, style="Opt.TCheckbutton", command=self._save_pause).grid(
            row=8, column=0, columnspan=3, sticky="w")
        ttk.Label(f, style="Muted.TLabel", justify="left",
                  text=tr("Even logged in, YouTube still limits how much one account downloads, so very big "
                       "playlists may\nneed a break now and then. Downloading a lot can get an account "
                       "flagged: a second Google account\nis the safest choice.")).grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.msg = ttk.Label(f, textvariable=self.msg_var, wraplength=620, justify="left")
        self.msg.grid(row=10, column=0, columnspan=3, sticky="w", pady=(12, 0))

        buttons = ttk.Frame(f)
        buttons.grid(row=11, column=0, columnspan=3, sticky="e", pady=(16, 0))
        self.logout_btn = ttk.Button(buttons, text=tr("Log out"), command=self._logout)
        self.logout_btn.pack(side="left", padx=(0, 8))
        self.save_btn = ttk.Button(buttons, text=tr("Test & Save"), style="Accent.TButton", command=self._save)
        self.save_btn.pack(side="left")

        ttk.Label(f, text=tr("The login is kept on this computer only, in {0}", dl.YT_COOKIES_PATH),
                  style="Muted.TLabel", font=("Segoe UI", 8)).grid(row=12, column=0, columnspan=3, sticky="w",
                                                                   pady=(12, 0))
        self._mode_changed()
        if dl.youtube_login():
            self._message(tr("✓ You are logged in. Test & Save again if downloads start failing."), "Good.TLabel")

    def _mode_changed(self) -> None:
        file_mode = self.mode_var.get() == "file"
        for w in (self.file_entry, self.file_btn, self.ext_btn):
            w.configure(state="normal" if file_mode else "disabled")
        self.browser_box.configure(state="disabled" if file_mode else "readonly")
        self.logout_btn.configure(state="normal" if dl.youtube_login() else "disabled")

    def _browse(self) -> None:
        path = filedialog.askopenfilename(parent=self, title=tr("Choose the exported cookies.txt"),
                                          filetypes=[(tr("Cookies file"), "*.txt"), (tr("All files"), "*.*")],
                                          initialdir=os.path.join(os.path.expanduser("~"), "Downloads"))
        if path:
            self.file_var.set(path)

    def _save_pause(self) -> None:
        dl.save_config({**dl.load_config(), "pause_between": bool(self.pause_var.get())})

    def _save(self) -> None:
        if self.mode_var.get() == "file":
            path = self.file_var.get().strip()
            if not path:
                self._message(tr("Choose the cookies.txt file first."), "Warn.TLabel")
                return
            login = {"file": path}
        else:
            key = next(k for k, v in dl.BROWSERS.items() if v == self.browser_var.get())
            login = {"browser": key}
        self.save_btn.configure(state="disabled")
        self._message(tr("Checking…"), "Muted.TLabel")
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
                self._message(tr("✓ Logged in to YouTube. Downloads now use this login."), "Good.TLabel")
            self._mode_changed()
            self.app._refresh_youtube_label()

        check()

    def _logout(self) -> None:
        dl.youtube_logout()
        self._message(tr("Logged out of YouTube."), "Muted.TLabel")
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
    window = App()
    window.mainloop()
    if window.restart:
        subprocess.Popen([sys.executable, os.path.abspath(__file__)])
