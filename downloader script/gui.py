"""
Desktop UI for the Spotify playlist downloader (dowloader.py).

Run:  python gui.py
"""

import os
import queue
import shutil
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import dowloader as dl

BG = "#121212"
PANEL = "#1e1e1e"
FG = "#ffffff"
MUTED = "#b3b3b3"
GREEN = "#1db954"
RED = "#e05656"
YELLOW = "#e0b356"

SEARCH_OPTIONS = ["YouTube Music → YouTube", "YouTube → YouTube Music"]
STATUS_COLORS = {"weak": YELLOW, "ok": GREEN, "skipped": MUTED, "downloading": "#4fa3ff", "failed": RED, "waiting": MUTED}


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Spotify Playlist Downloader")
        self.geometry("1100x640")
        self.minsize(720, 480)
        self.configure(bg=BG)

        self.events: queue.Queue = queue.Queue()
        self.stop_flag = threading.Event()
        self.worker: threading.Thread | None = None
        self.out_dir = ""

        self.link_var = tk.StringVar()
        self.folder_var = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Music", "Spotify Downloads"))
        self.format_var = tk.StringVar(value="mp3")
        self.quality_var = tk.StringVar(value="320")
        self.search_var = tk.StringVar(value=SEARCH_OPTIONS[0])
        self.status_var = tk.StringVar(value="Paste a Spotify playlist, album or track link to start.")

        self._style()
        self._build()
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

        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=26, borderwidth=0)
        s.configure("Treeview.Heading", background="#2a2a2a", foreground=MUTED, borderwidth=0, font=("Segoe UI", 9))
        s.map("Treeview", background=[("selected", "#333")])
        s.configure("Horizontal.TProgressbar", background=GREEN, troughcolor=PANEL, borderwidth=0, thickness=8)

    def _build(self) -> None:
        root = ttk.Frame(self, padding=20)
        root.pack(fill="both", expand=True)

        header = ttk.Frame(root)
        header.pack(fill="x")
        ttk.Label(header, text="Spotify Playlist Downloader", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text="Spotify API…", command=self._open_api_settings).pack(side="right")
        self.api_label = ttk.Label(header)
        self.api_label.pack(side="right", padx=10)
        self._refresh_api_label()
        ttk.Label(root, text="Finds every song of a playlist on YouTube Music / YouTube and saves it as an audio file.",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 14))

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

        # Options + actions row
        row = ttk.Frame(root)
        row.pack(fill="x", pady=(0, 12))
        ttk.Label(row, text="Format", width=8).pack(side="left")
        ttk.Combobox(row, textvariable=self.format_var, values=["mp3", "m4a", "opus", "flac", "wav"],
                     state="readonly", width=7).pack(side="left")
        ttk.Label(row, text="Quality").pack(side="left", padx=(16, 6))
        ttk.Combobox(row, textvariable=self.quality_var, values=["128", "192", "256", "320"],
                     state="readonly", width=5).pack(side="left")
        ttk.Label(row, text="kbps", style="Muted.TLabel").pack(side="left", padx=(4, 0))
        ttk.Label(row, text="Search").pack(side="left", padx=(16, 6))
        ttk.Combobox(row, textvariable=self.search_var, values=SEARCH_OPTIONS,
                     state="readonly", width=24).pack(side="left")

        self.open_btn = ttk.Button(row, text="Open folder", command=self._open_folder, state="disabled")
        self.open_btn.pack(side="right")
        self.stop_btn = ttk.Button(row, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="right", padx=8)
        self.start_btn = ttk.Button(row, text="Download", style="Accent.TButton", command=self.start)
        self.start_btn.pack(side="right")

        # Progress + status (packed at the bottom first so they always stay visible)
        ttk.Label(root, textvariable=self.status_var, style="Muted.TLabel").pack(side="bottom", anchor="w")
        self.progress = ttk.Progressbar(root, mode="determinate")
        self.progress.pack(side="bottom", fill="x", pady=(12, 6))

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

    def _set_running(self, running: bool) -> None:
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.link_entry.configure(state="disabled" if running else "normal")

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        link = self.link_var.get().strip()
        if not link:
            messagebox.showwarning("Missing link", "Paste a Spotify playlist link first.")
            return
        if not shutil.which("ffmpeg"):
            messagebox.showerror("ffmpeg missing", "ffmpeg was not found on PATH.\nInstall it with: winget install ffmpeg")
            return

        self.tree.delete(*self.tree.get_children())
        self._show_notice("")
        self.progress.configure(value=0, maximum=1)
        self.stop_flag.clear()
        self._set_running(True)
        self.status_var.set("Reading the playlist from Spotify…")
        self.worker = threading.Thread(
            target=self._run,
            args=(link, self.folder_var.get(), self.format_var.get(), self.quality_var.get(),
                  ["ytmusic", "youtube"] if self.search_var.get() == SEARCH_OPTIONS[0] else ["youtube", "ytmusic"]),
            daemon=True,
        )
        self.worker.start()

    def stop(self) -> None:
        self.stop_flag.set()
        self.stop_btn.configure(state="disabled")
        self.status_var.set("Stopping after the current song…")

    def _show_notice(self, text: str) -> None:
        if text:
            self.notice.configure(text=text, wraplength=max(self.winfo_width() - 60, 400))
            self.notice.pack(fill="x", pady=(0, 8), before=self.table)
        else:
            self.notice.pack_forget()

    def _refresh_api_label(self) -> None:
        if dl.get_credentials() and dl.is_logged_in():
            user = dl.load_config().get("user_name", "Spotify")
            self.api_label.configure(text=f"✓ Logged in as {user}: no song limit for your playlists",
                                     style="Good.TLabel")
        elif dl.get_credentials():
            self.api_label.configure(text="API keys saved. Log in to read more than 100 songs",
                                     style="Warn.TLabel")
        else:
            self.api_label.configure(text=f"No Spotify API keys: max {dl.EMBED_LIMIT} songs per playlist",
                                     style="Muted.TLabel")

    def _open_api_settings(self) -> None:
        ApiSettings(self)

    # -------------------------------------------------- background worker --
    def _run(self, link: str, folder: str, fmt: str, quality: str, order: list[str]) -> None:
        """Runs in a thread; talks to the UI only through self.events."""
        try:
            name, tracks = dl.get_tracks(
                link,
                log=lambda m: self.events.put(("info", m)),
                warn=lambda m: self.events.put(("warn", m)),
            )
        except dl.DownloaderError as e:
            self.events.put(("error", str(e)))
            return
        except Exception as e:
            self.events.put(("error", f"Could not read the playlist:\n{e}"))
            return
        if not tracks:
            self.events.put(("error", "No tracks found in this link."))
            return

        out_dir = os.path.join(folder, dl.INVALID_CHARS.sub("_", name).strip(" ."))
        os.makedirs(out_dir, exist_ok=True)
        self.events.put(("tracks", name, out_dir, tracks))

        ok = failed = 0
        for i, track in enumerate(tracks):
            if self.stop_flag.is_set():
                self.events.put(("done", ok, failed, True))
                return
            self.events.put(("status", i, "downloading", "Downloading…"))
            try:
                result = dl.download_track(
                    track, out_dir, fmt, quality, order,
                    log=lambda msg, i=i: self.events.put(("status", i, "downloading", msg.strip().capitalize())),
                )
            except Exception as e:
                result = f"error: {str(e).splitlines()[0][:80]}"
            if result.startswith("ok"):
                ok += 1
                source = result[4:-1]  # "ok (YouTube Music)" -> "YouTube Music"
                tag = "weak" if "weak" in source else "ok"
                self.events.put(("status", i, tag, f"Done · {source}"))
            elif result.startswith("skipped"):
                ok += 1
                self.events.put(("status", i, "skipped", "Already exists"))
            else:
                failed += 1
                self.events.put(("status", i, "failed", result.capitalize()))
        self.events.put(("done", ok, failed, False))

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

        elif kind == "warn":
            self._show_notice("⚠  " + event[1])

        elif kind == "error":
            self._set_running(False)
            self.status_var.set("Something went wrong.")
            messagebox.showerror("Error", event[1])

        elif kind == "tracks":
            _, name, out_dir, tracks = event
            self.out_dir = out_dir
            self.open_btn.configure(state="normal")
            self.total = len(tracks)
            self.progress.configure(maximum=self.total, value=0)
            for i, t in enumerate(tracks):
                self.tree.insert("", "end", iid=str(i), values=(i + 1, t.title, t.artist, "Waiting"), tags=("waiting",))
            self.status_var.set(f"{name} — {self.total} songs")

        elif kind == "status":
            _, i, tag, text = event
            values = list(self.tree.item(str(i), "values"))
            values[3] = text
            self.tree.item(str(i), values=values, tags=(tag,))
            if tag == "downloading" and text == "Downloading…":
                self.tree.see(str(i))
                self.status_var.set(f"Downloading {i + 1} of {self.total}: {values[2]} - {values[1]}")
            elif tag != "downloading":
                # step() wraps back to 0 when full, so set the value directly
                self.progress.configure(value=float(self.progress["value"]) + 1)

        elif kind == "done":
            _, ok, failed, stopped = event
            self._set_running(False)
            msg = f"{'Stopped' if stopped else 'Finished'}: {ok} downloaded"
            if failed:
                msg += f", {failed} failed"
            self.status_var.set(msg + ".")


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


if __name__ == "__main__":
    try:  # crisp text on high-DPI Windows screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    App().mainloop()
