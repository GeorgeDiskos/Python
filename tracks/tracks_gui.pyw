"""
Γραφικό παράθυρο με αρχικό μενού:
  🎵 Μουσική -> κατεβάζει ένα-ένα τα κομμάτια ενός YouTube mix (ή ένα τραγούδι)   [tracks.py]
  🎬 Βίντεο  -> κατεβάζει βίντεο από YouTube και ~1000 άλλα sites                  [video.py]

Άνοιγμα: διπλό κλικ στο αρχείο, ή  python tracks_gui.pyw
"""

import json
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

# Με pythonw δεν υπάρχει κονσόλα -> stdout/stderr είναι None και το yt-dlp μπορεί να σκάσει
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracks as core  # noqa: E402
import finder  # noqa: E402
import video as vcore  # noqa: E402

SETTINGS_FILE = Path.home() / ".tracks_gui.json"
CHECK, UNCHECK = "☑", "☐"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_settings(data: dict):
    try:
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def open_folder(path):
    p = Path(path)
    if p.exists() and sys.platform == "win32":
        os.startfile(p)


class MusicPage(ttk.Frame):
    """🎵 Μουσική: κομμάτια από YouTube mix ή ένα τραγούδι."""

    def __init__(self, master, settings: dict, on_back):
        super().__init__(master)
        self.on_back = on_back
        self.settings = settings  # κοινό με τις άλλες σελίδες
        self.info = None
        self.tracks = []
        self.checked = {}  # item id -> bool
        self.busy = False
        self.control = None  # core.Control όσο τρέχει κατέβασμα
        self.q = queue.Queue()  # μηνύματα από το worker thread προς το UI

        self._build()
        self.after(100, self._poll_queue)

    # ---------- UI ----------
    def _build(self):
        pad = {"padx": 10, "pady": 4}

        header = ttk.Frame(self)
        header.pack(fill="x", padx=10, pady=(8, 0))
        ttk.Button(header, text="← Μενού", command=self.on_back).pack(side="left")
        ttk.Label(header, text="🎵 Μουσική", style="Title.TLabel").pack(side="left", padx=12)

        # Link
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Link YouTube:").pack(side="left")
        self.url_var = tk.StringVar()
        url_entry = ttk.Entry(top, textvariable=self.url_var)
        url_entry.pack(side="left", fill="x", expand=True, padx=6)
        url_entry.bind("<Return>", lambda e: self.find())
        ttk.Button(top, text="Επικόλληση", command=self.paste).pack(side="left")
        self.find_btn = ttk.Button(top, text="🔍 Βρες κομμάτια", command=self.find)
        self.find_btn.pack(side="left", padx=(6, 0))

        # Τι είναι το link (αν το ξέρεις, για να μην μαντεύει το πρόγραμμα)
        kind_row = ttk.Frame(self)
        kind_row.pack(fill="x", padx=10)
        ttk.Label(kind_row, text="Τι είναι το link:").pack(side="left")
        self.kind_var = tk.StringVar(value="auto")
        for value, text in [("auto", "Αυτόματα"), ("single", "🎵 Ένα τραγούδι"),
                            ("mix", "💿 Mix (ψάξε κομμάτια)")]:
            ttk.Radiobutton(kind_row, text=text, value=value, variable=self.kind_var,
                            command=self._on_kind_change).pack(side="left", padx=6)

        self.mix_label = ttk.Label(self, text="Βάλε ένα link και πάτα «Βρες κομμάτια».",
                                   font=("Segoe UI", 10, "bold"))
        self.mix_label.pack(fill="x", **pad)

        # Λίστα κομματιών
        list_frame = ttk.Frame(self)
        list_frame.pack(fill="both", expand=True, padx=10)
        cols = ("check", "num", "time", "title")
        self.tree = ttk.Treeview(list_frame, columns=cols, show="headings", selectmode="extended")
        for col, text, width, anchor in [("check", "", 34, "center"), ("num", "#", 40, "center"),
                                         ("time", "Χρόνος", 75, "center"), ("title", "Κομμάτι", 500, "w")]:
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "title"))
        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<space>", self._toggle_selected)

        sel = ttk.Frame(self)
        sel.pack(fill="x", **pad)
        ttk.Button(sel, text="Επιλογή όλων", command=lambda: self._set_all(True)).pack(side="left")
        ttk.Button(sel, text="Κανένα", command=lambda: self._set_all(False)).pack(side="left", padx=6)
        ttk.Label(sel, text="Κλικ στο ☐ για επιλογή · διπλό κλικ για αλλαγή τίτλου",
                  foreground="gray").pack(side="left", padx=10)

        # Ρυθμίσεις
        opts = ttk.LabelFrame(self, text="Ρυθμίσεις")
        opts.pack(fill="x", **pad)

        row1 = ttk.Frame(opts)
        row1.pack(fill="x", padx=8, pady=4)
        ttk.Label(row1, text="Αποθήκευση σε:").pack(side="left")
        self.out_var = tk.StringVar(value=self.settings.get("out", str(core.DEFAULT_OUT)))
        ttk.Entry(row1, textvariable=self.out_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(row1, text="📁 Επιλογή...", command=self.browse).pack(side="left")
        ttk.Button(row1, text="Άνοιγμα", command=lambda: self.open_folder(self.out_var.get())).pack(
            side="left", padx=(6, 0))

        row2 = ttk.Frame(opts)
        row2.pack(fill="x", padx=8, pady=4)
        ttk.Label(row2, text="Τρόπος:").pack(side="left")
        self.mode_var = tk.StringVar(value=self.settings.get("mode", "split"))
        self.split_radio = ttk.Radiobutton(row2, text="Κόψιμο του mix", value="split",
                                           variable=self.mode_var)
        self.split_radio.pack(side="left", padx=6)
        self._mode_before = None  # ο τρόπος που είχε διαλέξει πριν τον αλλάξουμε αναγκαστικά
        self.search_radio = ttk.Radiobutton(row2, text="Αναζήτηση κάθε κομματιού στο YouTube",
                                            value="search", variable=self.mode_var)
        self.search_radio.pack(side="left", padx=6)
        self.source = ""  # από πού βρέθηκαν τα κομμάτια ("single" = ένα τραγούδι)
        ttk.Label(row2, text="Μορφή:").pack(side="left", padx=(20, 4))
        self.fmt_var = tk.StringVar(value=self.settings.get("format", "mp3"))
        ttk.Combobox(row2, textvariable=self.fmt_var, values=["mp3", "m4a", "opus"],
                     state="readonly", width=6).pack(side="left")
        self.keep_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row2, text="Κράτα και όλο το mix", variable=self.keep_var).pack(
            side="left", padx=(20, 0))

        # Κατέβασμα + πρόοδος
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", **pad)
        self.dl_btn = ttk.Button(bottom, text="⬇  Κατέβασμα", style="Big.TButton",
                                 command=self.download, state="disabled")
        self.dl_btn.pack(side="left")
        self.pause_btn = ttk.Button(bottom, text="⏸  Παύση", style="Big.TButton",
                                    command=self.toggle_pause, state="disabled")
        self.pause_btn.pack(side="left", padx=(6, 0))
        self.cancel_btn = ttk.Button(bottom, text="✖  Ακύρωση", style="Big.TButton",
                                     command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=(6, 0))
        prog = ttk.Frame(bottom)
        prog.pack(side="left", fill="x", expand=True, padx=10)
        self.status = ttk.Label(prog, text="")
        self.status.pack(fill="x")
        self.progress = ttk.Progressbar(prog, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(2, 0))

        # Log
        self.log_box = tk.Text(self, height=7, wrap="word", state="disabled",
                               font=("Consolas", 9), bg="#f6f6f6")
        self.log_box.pack(fill="x", padx=10, pady=(0, 10))

    # ---------- Βοηθητικά ----------
    def paste(self):
        try:
            self.url_var.set(self.clipboard_get().strip())
        except tk.TclError:
            pass

    def browse(self):
        start = self.out_var.get() if Path(self.out_var.get()).exists() else str(Path.home())
        folder = filedialog.askdirectory(initialdir=start, title="Πού να αποθηκευτούν;")
        if folder:
            self.out_var.set(str(Path(folder)))

    @staticmethod
    def open_folder(path):
        open_folder(path)

    def log(self, msg: str):
        self.q.put(("log", msg))

    def _write_log(self, msg: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg.strip("\n") + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_busy(self, busy: bool):
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.find_btn.configure(state=state)
        self.dl_btn.configure(state="disabled" if busy or not self.tracks else "normal")
        if not busy:
            self.control = None
            self.pause_btn.configure(state="disabled", text="⏸  Παύση")
            self.cancel_btn.configure(state="disabled")

    # ---------- Λίστα ----------
    def _fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.checked.clear()
        for i, t in enumerate(self.tracks, 1):
            # 🔍 = δεν ξέρουμε πού τελειώνει/ξεκινάει -> θα βρεθεί με αναζήτηση στο YouTube
            time = core.fmt_time(t["start"]) if core.can_cut(t) else (
                "🔍" if t["start"] is None else f"{core.fmt_time(t['start'])} 🔍")
            iid = self.tree.insert("", "end", values=(CHECK, i, time, t["title"]))
            self.checked[iid] = True

    def _set_check(self, iid, value):
        self.checked[iid] = value
        self.tree.set(iid, "check", CHECK if value else UNCHECK)

    def _set_all(self, value):
        for iid in self.tree.get_children():
            self._set_check(iid, value)

    def _on_click(self, event):
        if self.tree.identify_column(event.x) == "#1" and self.tree.identify_region(event.x, event.y) == "cell":
            iid = self.tree.identify_row(event.y)
            if iid:
                self._set_check(iid, not self.checked[iid])
                return "break"

    def _toggle_selected(self, _event):
        for iid in self.tree.selection():
            self._set_check(iid, not self.checked[iid])
        return "break"

    def _on_double(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid or self.tree.identify_column(event.x) == "#1":
            return
        idx = self.tree.index(iid)
        new = simpledialog.askstring("Αλλαγή τίτλου", "Τίτλος (Καλλιτέχνης - Τραγούδι):",
                                     initialvalue=self.tracks[idx]["title"], parent=self)
        if new and new.strip():
            self.tracks[idx]["title"] = new.strip()
            self.tree.set(iid, "title", new.strip())

    # ---------- Ενέργειες ----------
    def find(self):
        url = self.url_var.get().strip()
        if self.busy:
            return
        if not url:
            messagebox.showwarning("Λείπει link", "Βάλε πρώτα ένα link από το YouTube.")
            return
        self._set_busy(True)
        self.tracks = []
        self.tree.delete(*self.tree.get_children())
        self.mix_label.configure(text="Ψάχνω κομμάτια...")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.status.configure(text="Διαβάζω το βίντεο (αν ψάξει στα σχόλια, θέλει λίγο χρόνο)...")
        threading.Thread(target=self._find_worker, args=(url, self.kind_var.get()),
                         daemon=True).start()

    def _on_kind_change(self):
        # Αν έχει ήδη ψάξει αυτό το link, ξαναψάχνει αμέσως με τη νέα επιλογή
        if self.info and not self.busy and self.url_var.get().strip():
            self.find()

    def _find_worker(self, url, kind):
        try:
            info, tracks, source = core.find_tracks(url, kind)
            self.q.put(("found", (info, tracks, source)))
        except Exception as e:  # noqa: BLE001
            self.q.put(("error", f"Δεν μπόρεσα να διαβάσω το βίντεο:\n{e}"))

    def download(self):
        if self.busy or not self.tracks:
            return
        selected = []
        for iid in self.tree.get_children():
            if self.checked[iid]:
                t = dict(self.tracks[self.tree.index(iid)])
                t["num"] = self.tree.index(iid) + 1
                selected.append(t)
        if not selected:
            messagebox.showwarning("Τίποτα επιλεγμένο", "Τσέκαρε τουλάχιστον ένα κομμάτι.")
            return

        base = core.ask_out_dir(self.out_var.get(), no_prompt=True)
        single = core.is_single(self.source)
        # Ένα τραγούδι πάει κατευθείαν στον φάκελο, ένα mix σε υποφάκελο με το όνομά του
        out_dir = base if single else base / core.safe_name(self.info.get("title", "mix"))
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Φάκελος", f"Δεν μπορώ να φτιάξω τον φάκελο:\n{e}")
            return

        self.settings.update(out=str(base), mode=self.mode_var.get(), format=self.fmt_var.get())
        save_settings(self.settings)

        self._set_busy(True)
        self.control = core.Control()
        self.pause_btn.configure(state="normal", text="⏸  Παύση")
        self.cancel_btn.configure(state="normal")
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        args = (self.url_var.get().strip(), selected, out_dir,
                "single" if single else self.mode_var.get(), self.fmt_var.get(), self.keep_var.get())
        threading.Thread(target=self._download_worker, args=args, daemon=True).start()

    def _download_worker(self, url, selected, out_dir, mode, fmt, keep):
        n = len(selected)

        def on_track(i, total):
            # Στο split, το 0-30% είναι το κατέβασμα του mix, το υπόλοιπο το κόψιμο
            pct = (30 + 70 * i / total) if mode == "split" else 100 * i / total
            self.q.put(("progress", (pct, f"Κομμάτι {i}/{total}")))

        def hook(d):
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes", 0)
                if total:
                    pct = 100 * done / total
                    if mode == "single":
                        self.q.put(("progress", (pct, f"Κατέβασμα: {pct:.0f}%")))
                    else:
                        self.q.put(("progress", (0.3 * pct, f"Κατέβασμα mix: {pct:.0f}%")))

        try:
            if mode == "single":
                self.q.put(("progress", (0, "Κατέβασμα τραγουδιού...")))
                ok = core.download_single(url, selected[0], out_dir, fmt, log=self.log,
                                          hook=hook, control=self.control)
                failed = [] if ok else [selected[0]["title"]]
            elif mode == "split":
                self.q.put(("progress", (0, "Κατέβασμα mix...")))
                failed = core.split_mode(url, self.info, selected, out_dir, fmt, keep, log=self.log,
                                         hook=hook, on_track=on_track, control=self.control)
            else:
                self.q.put(("progress", (0, f"Αναζήτηση 1/{n}...")))
                failed = core.search_mode(selected, out_dir, fmt, log=self.log, on_track=on_track,
                                          control=self.control)
            self.q.put(("done", (out_dir, n, failed)))
        except core.Cancelled:
            self.q.put(("cancelled", out_dir))
        except Exception as e:  # noqa: BLE001
            self.q.put(("error", f"Κάτι πήγε στραβά:\n{e}"))

    def toggle_pause(self):
        c = self.control
        if not c:
            return
        if c.paused:
            c.resume()
            self.pause_btn.configure(text="⏸  Παύση")
            self.status.configure(text="Συνέχεια...")
            self._write_log("▶ Συνέχεια")
        else:
            c.pause()
            self.pause_btn.configure(text="▶  Συνέχεια")
            self.status.configure(text="⏸ Σε παύση — πάτα «Συνέχεια» για να συνεχίσει")
            self._write_log("⏸ Παύση")

    def cancel(self, ask=True):
        c = self.control
        if not c or c.cancelled:
            return
        if ask and not messagebox.askyesno("Ακύρωση", "Σίγουρα θέλεις να σταματήσει το κατέβασμα;"):
            return
        c.cancel()
        self.pause_btn.configure(state="disabled")
        self.cancel_btn.configure(state="disabled")
        self.status.configure(text="Ακύρωση...")

    def _on_cancelled(self, out_dir):
        self.progress.configure(value=0)
        self.status.configure(text="Ακυρώθηκε.")
        self._write_log(f"✖ Ακυρώθηκε. Όσα κομμάτια είχαν τελειώσει έμειναν στο: {out_dir}")
        self._set_busy(False)

    def can_close(self) -> bool:
        """Ρωτάει αν τρέχει κατέβασμα. True = μπορεί να κλείσει (και ακυρώνει ό,τι τρέχει)."""
        if self.busy and self.control:
            if not messagebox.askyesno("Έξοδος", "Τρέχει κατέβασμα μουσικής. Να ακυρωθεί;"):
                return False
            self.control.cancel()
        return True

    # ---------- Μηνύματα από thread ----------
    def _poll_queue(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self._write_log(data)
                elif kind == "progress":
                    pct, text = data
                    self.progress.configure(value=pct)
                    if not (self.control and self.control.paused):
                        self.status.configure(text=text)
                elif kind == "found":
                    self._on_found(*data)
                elif kind == "done":
                    self._on_done(*data)
                elif kind == "cancelled":
                    self._on_cancelled(data)
                elif kind == "error":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", value=0)
                    self.status.configure(text="Σφάλμα")
                    self._write_log(data)
                    self._set_busy(False)
                    messagebox.showerror("Σφάλμα", data)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _on_found(self, info, tracks, source):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.info, self.tracks, self.source = info, tracks, source
        name = f"{info.get('title')}  ({core.fmt_time(info.get('duration') or 0)})"

        if core.is_single(source):
            # Ένα τραγούδι: κατέβασμα κατευθείαν, ο «Τρόπος» δεν έχει νόημα
            self.split_radio.configure(state="disabled")
            self.search_radio.configure(state="disabled")
            self.mix_label.configure(text=f"🎵 Ένα τραγούδι: {name}")
            self.status.configure(text="Θα κατέβει κατευθείαν από αυτό το link "
                                       "(διπλό κλικ για αλλαγή ονόματος αρχείου).")
            self._fill_tree()
            self._set_busy(False)
            return
        self.search_radio.configure(state="normal")

        timed = core.any_cuttable(tracks)
        n_search = sum(not core.can_cut(t) for t in tracks)
        if tracks and not timed:
            # Χωρίς χρόνους δεν γίνεται κόψιμο -> μόνο αναζήτηση στο YouTube
            if self._mode_before is None:
                self._mode_before = self.mode_var.get()
            self.mode_var.set("search")
            self.split_radio.configure(state="disabled")
        else:
            self.split_radio.configure(state="normal")
            if self._mode_before is not None:
                self.mode_var.set(self._mode_before)
                self._mode_before = None

        if tracks:
            self.mix_label.configure(text=f"{name}  —  {len(tracks)} κομμάτια (από {source})")
            if timed and n_search:
                self.status.configure(text=f"{n_search} κομμάτια (με 🔍) δεν έχουν σίγουρο χρόνο: "
                                           "αυτά θα κατέβουν ξεχωριστά από το YouTube.")
            elif timed:
                self.status.configure(text="Διάλεξε κομμάτια και πάτα «Κατέβασμα».")
            else:
                self.status.configure(text="Η λίστα δεν έχει χρόνους: κάθε κομμάτι θα βρεθεί "
                                           "και θα κατέβει ξεχωριστά από το YouTube.")
        else:
            self.mix_label.configure(text=f"{name}  —  δεν βρέθηκε tracklist")
            self.status.configure(text="Δεν βρέθηκαν κομμάτια σε chapters/περιγραφή/σχόλια. "
                                       "Αν είναι ένα τραγούδι, διάλεξε «🎵 Ένα τραγούδι».")
        self._fill_tree()
        self._set_busy(False)

    def _on_done(self, out_dir, n, failed):
        self.progress.configure(value=100)
        ok = n - len(failed)
        self.status.configure(text=f"Έτοιμο! {ok}/{n} κομμάτια.")
        self._write_log(f"\nΈτοιμο! Αποθηκεύτηκαν στο: {out_dir}")
        self._set_busy(False)
        msg = f"Κατέβηκαν {ok} από {n} κομμάτια.\n\n{out_dir}\n\nΝα ανοίξω τον φάκελο;"
        if messagebox.askyesno("Έτοιμο", msg):
            self.open_folder(out_dir)


class VideoPage(ttk.Frame):
    """🎬 Βίντεο: από οποιοδήποτε site/σελίδα με βίντεο (yt-dlp + finder.py)."""

    def __init__(self, master, settings: dict, on_back):
        super().__init__(master)
        self.on_back = on_back
        self.settings = settings
        self.busy = False
        self.control = None
        self.q = queue.Queue()
        self._build()
        self.after(100, self._poll_queue)

    # ---------- UI ----------
    def _build(self):
        pad = {"padx": 10, "pady": 4}
        header = ttk.Frame(self)
        header.pack(fill="x", padx=10, pady=(8, 0))
        ttk.Button(header, text="← Μενού", command=self.on_back).pack(side="left")
        ttk.Label(header, text="🎬 Βίντεο", style="Title.TLabel").pack(side="left", padx=12)

        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Link:").pack(side="left")
        self.url_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.url_var)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.bind("<Return>", lambda e: self.check())
        ttk.Button(top, text="Επικόλληση", command=self.paste).pack(side="left")
        self.check_btn = ttk.Button(top, text="ℹ Έλεγχος", command=self.check)
        self.check_btn.pack(side="left", padx=(6, 0))

        ttk.Label(self, text="Οποιαδήποτε σελίδα με βίντεο: YouTube, Facebook, Instagram, TikTok, "
                             "X, Dailymotion και ~1000 sites, ή όποια άλλη σελίδα έχει player",
                  foreground="gray").pack(fill="x", padx=10)
        self.info_label = ttk.Label(self, text="Βάλε ένα link και πάτα «Κατέβασμα» "
                                               "(ή «Έλεγχος» για να δεις τι βίντεο έχει πρώτα).",
                                    font=("Segoe UI", 10, "bold"), wraplength=780, justify="left")
        self.info_label.pack(fill="x", **pad)

        # Βίντεο που βρέθηκαν στη σελίδα (αν είναι πολλά, διαλέγεις ένα)
        self.found, self.found_url = [], None
        lf = ttk.Frame(self)
        lf.pack(fill="x", padx=10)
        self.found_tree = ttk.Treeview(lf, columns=("how", "label"), show="headings", height=4,
                                       selectmode="browse")
        self.found_tree.heading("how", text="Από")
        self.found_tree.heading("label", text="Βίντεο που βρέθηκαν")
        self.found_tree.column("how", width=80, anchor="center", stretch=False)
        self.found_tree.column("label", width=640)
        fsb = ttk.Scrollbar(lf, orient="vertical", command=self.found_tree.yview)
        self.found_tree.configure(yscrollcommand=fsb.set)
        self.found_tree.pack(side="left", fill="x", expand=True)
        fsb.pack(side="right", fill="y")
        self.found_tree.bind("<Double-1>", lambda e: self.download())

        opts = ttk.LabelFrame(self, text="Ρυθμίσεις")
        opts.pack(fill="x", **pad)
        row1 = ttk.Frame(opts)
        row1.pack(fill="x", padx=8, pady=4)
        ttk.Label(row1, text="Αποθήκευση σε:").pack(side="left")
        self.out_var = tk.StringVar(value=self.settings.get("video_out", str(vcore.DEFAULT_VIDEO_OUT)))
        ttk.Entry(row1, textvariable=self.out_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(row1, text="📁 Επιλογή...", command=self.browse).pack(side="left")
        ttk.Button(row1, text="Άνοιγμα", command=lambda: open_folder(self.out_var.get())).pack(
            side="left", padx=(6, 0))

        row2 = ttk.Frame(opts)
        row2.pack(fill="x", padx=8, pady=4)
        ttk.Label(row2, text="Ποιότητα:").pack(side="left")
        names = list(vcore.QUALITIES)
        self.quality_var = tk.StringVar(value=self.settings.get("video_quality", names[0]))
        if self.quality_var.get() not in names:
            self.quality_var.set(names[0])
        ttk.Combobox(row2, textvariable=self.quality_var, values=names, state="readonly",
                     width=20).pack(side="left", padx=6)
        self.playlist_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row2, text="Όλη η playlist (αν το link είναι playlist)",
                        variable=self.playlist_var).pack(side="left", padx=(20, 0))

        row3 = ttk.Frame(opts)
        row3.pack(fill="x", padx=8, pady=4)
        ttk.Label(row3, text="Σύνδεση από browser:").pack(side="left")
        browsers = list(vcore.BROWSERS)
        self.browser_var = tk.StringVar(value=self.settings.get("video_browser", browsers[0]))
        if self.browser_var.get() not in browsers:
            self.browser_var.set(browsers[0])
        ttk.Combobox(row3, textvariable=self.browser_var, values=browsers, state="readonly",
                     width=10).pack(side="left", padx=6)
        ttk.Label(row3, text="για sites που θέλουν login (Instagram, Facebook, Vimeo...). "
                             "Πρέπει να είσαι συνδεδεμένος εκεί.", foreground="gray").pack(side="left")

        row4 = ttk.Frame(opts)
        row4.pack(fill="x", padx=8, pady=4)
        self.smart_var = tk.BooleanVar(value=self.settings.get("video_smart", True))
        ttk.Checkbutton(row4, text="🔎 Έξυπνη αναζήτηση: αν το site είναι άγνωστο, άνοιξε τη σελίδα "
                                   "σε κρυφό browser και βρες τι βίντεο παίζει",
                        variable=self.smart_var,
                        state="normal" if finder.browser_available() else "disabled").pack(side="left")

        bottom = ttk.Frame(self)
        bottom.pack(fill="x", **pad)
        self.dl_btn = ttk.Button(bottom, text="⬇  Κατέβασμα", style="Big.TButton", command=self.download)
        self.dl_btn.pack(side="left")
        self.pause_btn = ttk.Button(bottom, text="⏸  Παύση", style="Big.TButton",
                                    command=self.toggle_pause, state="disabled")
        self.pause_btn.pack(side="left", padx=(6, 0))
        self.cancel_btn = ttk.Button(bottom, text="✖  Ακύρωση", style="Big.TButton",
                                     command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=(6, 0))
        prog = ttk.Frame(bottom)
        prog.pack(side="left", fill="x", expand=True, padx=10)
        self.status = ttk.Label(prog, text="")
        self.status.pack(fill="x")
        self.progress = ttk.Progressbar(prog, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(2, 0))

        self.log_box = tk.Text(self, height=10, wrap="word", state="disabled",
                               font=("Consolas", 9), bg="#f6f6f6")
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    # ---------- Βοηθητικά ----------
    def paste(self):
        try:
            self.url_var.set(self.clipboard_get().strip())
        except tk.TclError:
            pass

    def browse(self):
        start = self.out_var.get() if Path(self.out_var.get()).exists() else str(Path.home())
        folder = filedialog.askdirectory(initialdir=start, title="Πού να αποθηκευτούν τα βίντεο;")
        if folder:
            self.out_var.set(str(Path(folder)))

    def _write_log(self, msg: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg.strip("\n") + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _browser(self):
        return vcore.BROWSERS.get(self.browser_var.get())

    def _set_busy(self, busy: bool, downloading: bool = False):
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.dl_btn.configure(state=state)
        self.check_btn.configure(state=state)
        self.pause_btn.configure(state="normal" if downloading else "disabled", text="⏸  Παύση")
        self.cancel_btn.configure(state="normal" if downloading else "disabled")
        if not busy:
            self.control = None

    def _url(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Λείπει link", "Βάλε πρώτα ένα link.")
        return url

    # ---------- Αναζήτηση βίντεο στη σελίδα ----------
    def check(self):
        """Ψάχνει τι βίντεο υπάρχουν στο link, χωρίς να κατεβάσει."""
        url = self._url()
        if not url or self.busy:
            return
        self._start_search(url, then_download=False)

    def _start_search(self, url, then_download: bool):
        self._set_busy(True)
        self.found, self.found_url = [], None
        self.found_tree.delete(*self.found_tree.get_children())
        self.info_label.configure(text="Ψάχνω βίντεο στο link...")
        self.status.configure(text="Ψάχνω... (σε άγνωστα sites μπορεί να πάρει έως 1 λεπτό)")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        args = (url, self._browser(), self.smart_var.get(), then_download)
        threading.Thread(target=self._search_worker, args=args, daemon=True).start()

    def _search_worker(self, url, browser, smart, then_download):
        try:
            found = finder.find_videos(url, browser, use_browser=smart,
                                       log=lambda m: self.q.put(("log", m)))
            self.q.put(("found", (url, found, then_download)))
        except finder.DRMProtected as e:
            self.q.put(("error", f"🔒 Αυτό το βίντεο έχει προστασία DRM και δεν μπορεί να κατέβει.\n\n"
                                 f"({e})\n\nΑυτό ισχύει για Netflix, Disney+, Prime Video, HBO Max, "
                                 f"Spotify και άλλες πληρωμένες πλατφόρμες."))
        except Exception as e:  # noqa: BLE001
            self.q.put(("error", f"Δεν μπόρεσα να διαβάσω το link:\n{e}"))

    def _on_found(self, url, found, then_download):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.found, self.found_url = found, url
        for f in found:
            how = {"yt-dlp": "✓ site", "iframe": "player", "σελίδα": "σελίδα",
                   "browser": "browser"}.get(f.how, f.how)
            self.found_tree.insert("", "end", values=(how, f.label))
        kids = self.found_tree.get_children()
        if kids:
            self.found_tree.selection_set(kids[0])
        self._set_busy(False)

        if not found:
            self.info_label.configure(text="Δεν βρέθηκε βίντεο σε αυτό το link.")
            tip = "" if self.smart_var.get() else " Δοκίμασε με τσεκαρισμένο το «Έξυπνη αναζήτηση»."
            self.status.configure(text="Τίποτα." + tip)
            messagebox.showwarning("Δεν βρέθηκε βίντεο",
                                   "Δεν βρήκα βίντεο σε αυτή τη σελίδα.\n\nΣυμβουλές:\n"
                                   "• Δώσε το link της σελίδας όπου παίζει το βίντεο (όχι την αρχική)\n"
                                   "• Αν το site θέλει login, διάλεξε «Σύνδεση από browser»\n"
                                   "• Αν είναι πληρωμένη πλατφόρμα, μάλλον έχει DRM" + tip)
            return
        if len(found) == 1:
            self.info_label.configure(text=f"🎬 {found[0].label}")
            if then_download:
                self._start_download(found[0])
            else:
                self.status.configure(text="Βρέθηκε. Πάτα «Κατέβασμα».")
        else:
            self.info_label.configure(text=f"Βρέθηκαν {len(found)} βίντεο. Διάλεξε ποιο θες "
                                           f"(συνήθως το πρώτο) και πάτα «Κατέβασμα».")
            self.status.configure(text="Διάλεξε βίντεο από τη λίστα.")

    # ---------- Κατέβασμα ----------
    def download(self):
        url = self._url()
        if not url or self.busy:
            return
        if self.found_url == url and self.found:
            sel = self.found_tree.selection()
            idx = self.found_tree.index(sel[0]) if sel else 0
            self._start_download(self.found[idx])
        else:
            self._start_search(url, then_download=True)  # πρώτα ψάχνει, μετά κατεβάζει

    def _start_download(self, found):
        out_dir = Path(self.out_var.get().strip().strip('"') or vcore.DEFAULT_VIDEO_OUT).expanduser()
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Φάκελος", f"Δεν μπορώ να φτιάξω τον φάκελο:\n{e}")
            return
        self.settings.update(video_out=str(out_dir), video_quality=self.quality_var.get(),
                             video_browser=self.browser_var.get(), video_smart=self.smart_var.get())
        save_settings(self.settings)

        self.control = core.Control()
        self._set_busy(True, downloading=True)
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.status.configure(text="Ξεκινάω...")
        args = (found, out_dir, vcore.QUALITIES[self.quality_var.get()], self.playlist_var.get(),
                self._browser())
        threading.Thread(target=self._download_worker, args=args, daemon=True).start()

    def _download_worker(self, found, out_dir, height, playlist, browser):
        def hook(d):
            if d.get("status") != "downloading":
                return
            info = d.get("info_dict") or {}
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = 100 * d.get("downloaded_bytes", 0) / total if total else 0
            if not total and d.get("fragment_count"):  # streams: πρόοδος από τα κομμάτια
                pct = 100 * (d.get("fragment_index") or 0) / d["fragment_count"]
            part = "ήχος" if info.get("vcodec") == "none" else "εικόνα"
            text = f"Κατέβασμα ({part}): {pct:.0f}%"
            if d.get("speed"):
                text += f"  ·  {d['speed'] / 1e6:.1f} MB/s"
            if info.get("playlist_index") and info.get("n_entries"):
                text = f"Βίντεο {info['playlist_index']}/{info['n_entries']}  ·  " + text
            self.q.put(("progress", (pct, text)))

        def pp_hook(d):
            if d.get("status") == "started" and d.get("postprocessor") in ("Merger", "FFmpegMerger"):
                self.q.put(("progress", (100, "Ενώνω εικόνα και ήχο...")))

        # Ό,τι βρήκε το yt-dlp κατευθείαν κατεβαίνει "κανονικά" (με playlist/cookies).
        # Ό,τι βρέθηκε μέσα σε σελίδα θέλει τα headers του player (Referer κτλ.) και όνομα αρχείου.
        direct = found.how in ("yt-dlp", "iframe")
        try:
            files = vcore.download_video(
                found.url, out_dir, height, playlist and found.how == "yt-dlp",
                log=lambda m: self.q.put(("log", m)), hook=hook, pp_hook=pp_hook,
                control=self.control, browser=browser,
                headers=None if direct and not found.referer else found.http_headers(),
                title=None if direct else (found.title or None))
            self.q.put(("done", (out_dir, files)))
        except core.Cancelled:
            self.q.put(("cancelled", out_dir))
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            low = msg.lower()
            if finder.DRM_RE.search(msg):
                msg = "🔒 Το βίντεο έχει προστασία DRM και δεν μπορεί να κατέβει."
            elif "cookies" in low or "login" in low or "sign in" in low:
                msg += ("\n\nΑυτό το site θέλει σύνδεση: διάλεξε στο «Σύνδεση από browser» "
                        "τον browser όπου είσαι συνδεδεμένος και ξαναδοκίμασε.")
            elif "403" in msg and len(self.found) > 1:
                msg += "\n\nΔοκίμασε άλλο βίντεο από τη λίστα."
            self.q.put(("error", f"Δεν κατέβηκε:\n{msg}"))

    def toggle_pause(self):
        c = self.control
        if not c:
            return
        if c.paused:
            c.resume()
            self.pause_btn.configure(text="⏸  Παύση")
            self.status.configure(text="Συνέχεια...")
        else:
            c.pause()
            self.pause_btn.configure(text="▶  Συνέχεια")
            self.status.configure(text="⏸ Σε παύση — πάτα «Συνέχεια» για να συνεχίσει")

    def cancel(self, ask=True):
        c = self.control
        if not c or c.cancelled:
            return
        if ask and not messagebox.askyesno("Ακύρωση", "Σίγουρα θέλεις να σταματήσει το κατέβασμα;"):
            return
        c.cancel()
        self.pause_btn.configure(state="disabled")
        self.cancel_btn.configure(state="disabled")
        self.status.configure(text="Ακύρωση...")

    def can_close(self) -> bool:
        if self.busy and self.control:
            if not messagebox.askyesno("Έξοδος", "Τρέχει κατέβασμα βίντεο. Να ακυρωθεί;"):
                return False
            self.control.cancel()
        return True

    # ---------- Μηνύματα από thread ----------
    def _poll_queue(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self._write_log(data)
                elif kind == "progress":
                    if not (self.control and self.control.paused):
                        self.progress.configure(value=data[0])
                        self.status.configure(text=data[1])
                elif kind == "found":
                    self._on_found(*data)
                elif kind == "done":
                    out_dir, files = data
                    self.progress.configure(value=100)
                    self.status.configure(text=f"Έτοιμο! {len(files)} αρχεία.")
                    for f in files:
                        self._write_log(f"Αποθηκεύτηκε: {f}")
                    self._set_busy(False)
                    if not files:
                        messagebox.showwarning("Τίποτα", "Δεν κατέβηκε κανένα βίντεο.")
                    elif messagebox.askyesno("Έτοιμο", f"Κατέβηκαν {len(files)} βίντεο.\n\n"
                                                       f"{out_dir}\n\nΝα ανοίξω τον φάκελο;"):
                        open_folder(files[0].parent)
                elif kind == "cancelled":
                    self.progress.configure(value=0)
                    self.status.configure(text="Ακυρώθηκε.")
                    self._write_log("✖ Ακυρώθηκε.")
                    self._set_busy(False)
                elif kind == "error":
                    self.progress.stop()
                    self.progress.configure(mode="determinate", value=0)
                    self.status.configure(text="Σφάλμα")
                    self.info_label.configure(text="")
                    self._write_log(data)
                    self._set_busy(False)
                    messagebox.showerror("Σφάλμα", data)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)


class MenuPage(ttk.Frame):
    """Αρχικό μενού: Μουσική ή Βίντεο."""

    def __init__(self, master, on_choose):
        super().__init__(master)
        box = ttk.Frame(self)
        box.place(relx=0.5, rely=0.45, anchor="center")
        ttk.Label(box, text="Τι θέλεις να κατεβάσεις;", style="Menu.TLabel").pack(pady=(0, 30))
        row = ttk.Frame(box)
        row.pack()
        for key, title, sub in [
            ("music", "🎵  Μουσική", "Κομμάτια από YouTube mix\nή ένα τραγούδι σε mp3"),
            ("video", "🎬  Βίντεο", "Βίντεο από YouTube, Facebook,\nInstagram, TikTok και άλλα"),
        ]:
            col = ttk.Frame(row)
            col.pack(side="left", padx=25)
            ttk.Button(col, text=title, style="Menu.TButton", width=14,
                       command=lambda k=key: on_choose(k)).pack()
            ttk.Label(col, text=sub, justify="center", foreground="gray").pack(pady=8)


class App(tk.Tk):
    TITLES = {"menu": "Downloader", "music": "Downloader — Μουσική", "video": "Downloader — Βίντεο"}

    def __init__(self):
        super().__init__()
        self.geometry("860x680")
        self.minsize(680, 520)

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Big.TButton", font=("Segoe UI", 11, "bold"), padding=8)
        style.configure("Menu.TButton", font=("Segoe UI", 18, "bold"), padding=(20, 30))
        style.configure("Menu.TLabel", font=("Segoe UI", 20, "bold"))
        style.configure("Title.TLabel", font=("Segoe UI", 14, "bold"))

        self.settings = load_settings()
        back = lambda: self.show("menu")  # noqa: E731
        self.pages = {
            "menu": MenuPage(self, self.show),
            "music": MusicPage(self, self.settings, back),
            "video": VideoPage(self, self.settings, back),
        }
        self.current = None
        self.show("menu")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def show(self, name: str):
        if self.current:
            self.pages[self.current].pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        self.current = name
        self.title(self.TITLES[name])

    def _on_close(self):
        # Το κατέβασμα συνεχίζει στο παρασκήνιο αν πας στο μενού, οπότε ρωτάμε εδώ
        if self.pages["music"].can_close() and self.pages["video"].can_close():
            self.destroy()


def diagnose(url: str, out_file: str):
    """Διάγνωση χωρίς παράθυρο:  YouTubeMixTracks.exe --find <link> <αρχείο.txt>
    Γράφει στο αρχείο τι βίντεο βρήκε (χρήσιμο αν κάτι δεν δουλεύει σε κάποιο site)."""
    lines = []
    try:
        for f in finder.find_videos(url, log=lines.append):
            lines.append(f"FOUND [{f.how}] {f.label}  ->  {f.url}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"ERROR {type(e).__name__}: {e}")
    Path(out_file).write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--find":
        diagnose(sys.argv[2], sys.argv[3])
    else:
        App().mainloop()
