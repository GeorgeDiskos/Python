"""Track Identifier: finds the BPM, key and other details of a WAV or MP3.

    python track_identifier.py                 open the window
    python track_identifier.py song.mp3 ...    print the results in the terminal

Setup: python -m pip install -r requirements.txt
"""

import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

# numpy, librosa etc. are imported inside the functions that use them, because
# they take a few seconds to load and the window should open immediately.

SAMPLE_RATE = 22050         # analysis rate for tempo and key
HOP = 512                   # samples between analysis frames
MAX_SECONDS = 15 * 60       # longer files are analysed up to this point
WAVEFORM_POINTS = 700

NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLATS = {"C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab", "A#": "Bb"}
# How strongly each of the 12 notes is expected in a key, starting at its root.
MAJOR_PROFILE = [6.6, 2.0, 3.5, 2.3, 4.6, 4.0, 2.5, 5.2, 2.4, 3.7, 2.3, 3.4]
MINOR_PROFILE = [6.5, 2.7, 3.5, 5.4, 2.6, 3.5, 2.5, 5.2, 4.0, 2.7, 4.3, 3.2]


# ---------------------------------------------------------------- analysis

def find_tempo(y, sr):
    """Return (bpm, steady), or (None, None) if there is no clear rhythm."""
    import librosa
    import numpy as np

    if len(y) < 4 * sr:
        return None, None
    onsets = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)
    if onsets.max() < 1e-3:
        return None, None

    # Test every tempo from 55 to 210 BPM. At the right one, the onsets line up
    # with the beat and with its halves and quarters. Looking at the whole grid
    # matters for off-beat rhythms, where the gaps between hits are misleading.
    tempos = np.arange(550, 2101) / 10
    size = min(len(onsets), int(30 * sr / HOP))
    times = np.arange(size) * HOP / sr
    pulses = [np.exp(-2j * np.pi * np.outer(tempos * multiple / 60, times))
              for multiple in (1, 2, 4)]
    sections = []       # one row of scores per 30 seconds
    for start in range(0, len(onsets) - size + 1, size):
        part = onsets[start:start + size]
        part = part - part.mean()
        sections.append(sum(np.abs(pulse @ part) for pulse in pulses))
    sections = np.array(sections)

    # Half and double tempo score alike, so favour the usual range around 115.
    usual = np.exp(-0.5 * (np.log2(tempos / 115) / 0.7) ** 2)
    bpm = float(tempos[np.argmax(sections.sum(axis=0) * usual)])

    steady = None
    if len(sections) >= 3:
        near = np.abs(tempos - bpm) < bpm * 0.05
        each = tempos[near][np.argmax(sections[:, near], axis=1)]
        steady = bool(np.median(np.abs(each - bpm)) < bpm * 0.005)
    return bpm, steady


def camelot(root, mode):
    """Camelot wheel code, used by DJs to find tracks that mix well."""
    major_root = root if mode == "major" else (root + 3) % 12
    number = (major_root * 7 + 7) % 12 + 1
    return f"{number}{'B' if mode == 'major' else 'A'}"


def key_name(root, mode):
    note = NOTES[root]
    if note in FLATS:
        note = f"{note}/{FLATS[note]}"
    return f"{note} {mode}"


def find_key(y, sr):
    """Return the best key, the runner-up, confidence and tuning, or None."""
    import librosa
    import numpy as np

    harmonic = librosa.effects.harmonic(y)      # drop the drums
    if np.abs(harmonic).max() < 1e-4:
        return None
    tuning = float(librosa.estimate_tuning(y=harmonic, sr=sr))
    chroma = librosa.feature.chroma_cqt(
        y=harmonic, sr=sr, hop_length=HOP, tuning=tuning)
    notes = chroma.mean(axis=1)
    if notes.std() < 1e-6:
        return None

    scores = []
    for mode, profile in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
        for root in range(12):
            match = np.corrcoef(notes, np.roll(profile, root))[0, 1]
            scores.append((float(match), root, mode))
    scores.sort(reverse=True)
    best, second = scores[0], scores[1]

    margin = best[0] - second[0]
    if best[0] > 0.7 and margin > 0.1:
        confidence = "high"
    elif best[0] > 0.5 and margin > 0.03:
        confidence = "medium"
    else:
        confidence = "low"
    # A major key and its relative minor use the same notes (and the same
    # Camelot number), so which of the two it is can never be certain.
    if camelot(*best[1:])[:-1] == camelot(*second[1:])[:-1]:
        confidence = {"high": "medium"}.get(confidence, confidence)
        confidence += " (the second key uses the same notes)"
    return {
        "name": key_name(*best[1:]), "camelot": camelot(*best[1:]),
        "second": f"{key_name(*second[1:])} ({camelot(*second[1:])})",
        "confidence": confidence, "a4": 440 * 2 ** (tuning / 12),
    }


def read_tags(path):
    """Return (tags, bitrate in kbps) stored in the file."""
    import mutagen

    wanted = {"Title": ("title", "TIT2"), "Artist": ("artist", "TPE1"),
              "Album": ("album", "TALB"), "Genre": ("genre", "TCON"),
              "Year": ("date", "TDRC")}
    try:
        info = mutagen.File(path, easy=True)
    except mutagen.MutagenError:
        info = None
    if info is None:
        return {}, None
    tags = {}
    for label, names in wanted.items():
        for name in names:
            value = info.tags.get(name) if info.tags else None
            if value:
                tags[label] = str(value[0] if isinstance(value, list) else value)
                break
    bitrate = getattr(info.info, "bitrate", 0)
    return tags, round(bitrate / 1000) if bitrate else None


def clock(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def analyse(path, progress=lambda text: None):
    """Analyse one file. Returns a dict with the headline values, a list of
    (section, [(label, value), ...]) details and the waveform."""
    progress("Loading audio tools...")
    import warnings
    import librosa
    import numpy as np
    import pyloudnorm
    import soundfile as sf

    progress("Reading file...")
    if not os.path.isfile(path):
        raise ValueError("The file does not exist.")
    try:
        info = sf.info(path)
    except sf.LibsndfileError:
        raise ValueError("This is not a WAV or MP3 file, or it is damaged.") from None
    audio, rate = sf.read(path, frames=MAX_SECONDS * info.samplerate,
                          dtype="float32", always_2d=True)
    if len(audio) == 0:
        raise ValueError("The file contains no audio.")
    tags, bitrate = read_tags(path)
    mono = audio.mean(axis=1)
    y = librosa.resample(mono, orig_sr=rate, target_sr=SAMPLE_RATE)

    progress("Finding the BPM...")
    bpm, steady = find_tempo(y, SAMPLE_RATE)

    progress("Finding the key...")
    key = find_key(y, SAMPLE_RATE) if len(y) >= SAMPLE_RATE else None

    progress("Measuring loudness...")
    peak = float(np.abs(audio).max())
    rms = float(np.sqrt(np.mean(np.square(audio), dtype=np.float64)))
    lufs = None
    if len(audio) > rate * 0.4 and audio.shape[1] <= 5 and peak > 0:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            lufs = pyloudnorm.Meter(rate).integrated_loudness(audio)
        if not np.isfinite(lufs):
            lufs = None

    rhythm = []
    if bpm:
        others = [f"{b:.1f}" for b in (bpm / 2, bpm * 2) if 55 <= b <= 200]
        if others:
            rhythm.append(("Could also be counted as", " or ".join(others) + " BPM"))
        if steady is not None:
            rhythm.append(("Tempo", "Steady" if steady else
                           "Varies, so the BPM is approximate"))
    if key:
        rhythm += [("Key confidence", key["confidence"][0].upper() + key["confidence"][1:]),
                   ("Second most likely key", key["second"]),
                   ("Tuning", f"A4 = {key['a4']:.1f} Hz")]

    sound = []
    if lufs is not None:
        sound.append(("Loudness", f"{lufs:.1f} LUFS"))
    if rms > 0:
        sound += [("Peak level", f"{20 * np.log10(peak):.1f} dBFS"),
                  ("Peak to average", f"{20 * np.log10(peak / rms):.1f} dB")]
    else:
        sound.append(("Loudness", "The file is silent"))
    if rms > 0 and len(y) >= 2048:
        spectrum = np.abs(librosa.stft(y))
        power = spectrum.sum(axis=0)
        centroid = librosa.feature.spectral_centroid(S=spectrum, sr=SAMPLE_RATE)[0]
        centre = float(np.average(centroid, weights=power))
        tone = "dark" if centre < 1500 else "bright" if centre > 3000 else "balanced"
        sound.append(("Tone", f"{tone.capitalize()} (centre {centre:.0f} Hz)"))

    channels = {1: "Mono", 2: "Stereo"}.get(info.channels, f"{info.channels} channels")
    if info.channels == 2 and np.abs(audio[:, 0] - audio[:, 1]).max() < 1e-4:
        channels = "Stereo (both sides identical)"
    file = [("Format", f"{info.format}, {info.subtype_info}"),
            ("Sample rate", f"{info.samplerate / 1000:g} kHz"),
            ("Channels", channels)]
    if bitrate:
        file.append(("Bitrate", f"{bitrate} kbps"))
    file.append(("Size", f"{os.path.getsize(path) / 1024 ** 2:.2f} MB"))
    if info.duration > MAX_SECONDS:
        file.append(("Note", f"Only the first {MAX_SECONDS // 60} minutes were analysed"))

    blocks = np.array_split(np.abs(mono), min(WAVEFORM_POINTS, len(mono)))
    waveform = np.array([block.max() for block in blocks])
    if waveform.max() > 0:
        waveform = waveform / waveform.max()

    sections = [("Rhythm and key", rhythm), ("Sound", sound), ("File", file),
                ("Tags", list(tags.items()))]
    return {
        "name": os.path.basename(path),
        "bpm": f"{bpm:.1f}" if bpm else "Unknown",
        "key": key["name"] if key else "Unknown",
        "camelot": key["camelot"] if key else "-",
        "length": clock(info.duration),
        "sections": [(title, rows) for title, rows in sections if rows],
        "waveform": waveform.tolist(),
    }


def as_text(result):
    lines = [result["name"], ""]
    for label in ("bpm", "key", "camelot", "length"):
        title = "BPM" if label == "bpm" else label.capitalize()
        lines.append(f"{title:<28}{result[label]}")
    for title, rows in result["sections"]:
        lines += ["", title]
        lines += [f"  {label:<26}{value}" for label, value in rows]
    return "\n".join(lines)


# ------------------------------------------------------------------ window

BG, PANEL, TEXT, MUTED, ACCENT = "#16181d", "#22252c", "#f1f2f4", "#a0a6b1", "#4fc3a1"
FONT = "Segoe UI"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Track Identifier")
        self.geometry("780x760")
        self.minsize(640, 520)
        self.configure(bg=BG)
        self.messages = queue.Queue()   # results from the analysis thread
        self.result = None

        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=20, pady=(18, 8))
        self.open_button = self.make_button(top, "Open track", self.choose, main=True)
        self.open_button.pack(side="left")
        self.copy_button = self.make_button(top, "Copy results", self.copy)
        self.copy_button.pack(side="left", padx=8)
        self.copy_button.config(state="disabled")
        self.status = tk.Label(top, text="Choose a WAV or MP3 file", bg=BG, fg=MUTED,
                               font=(FONT, 10), anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=8)

        self.name = tk.Label(self, bg=BG, fg=TEXT, font=(FONT, 14, "bold"), anchor="w")
        self.name.pack(fill="x", padx=20)
        self.wave = tk.Canvas(self, bg=PANEL, height=90, highlightthickness=0)
        self.wave.pack(fill="x", padx=20, pady=10)
        self.wave.bind("<Configure>", lambda event: self.draw_wave())

        cards = tk.Frame(self, bg=BG)
        cards.pack(fill="x", padx=16)
        self.cards = {}
        for column, (field, label) in enumerate((("bpm", "BPM"), ("key", "Key"),
                                                 ("camelot", "Camelot"),
                                                 ("length", "Length"))):
            card = tk.Frame(cards, bg=PANEL)
            card.grid(row=0, column=column, sticky="nsew", padx=4)
            cards.columnconfigure(column, weight=2 if field == "key" else 1)
            tk.Label(card, text=label, bg=PANEL, fg=MUTED,
                     font=(FONT, 10)).pack(anchor="w", padx=12, pady=(10, 0))
            value = tk.Label(card, text="-", bg=PANEL, fg=ACCENT, font=(FONT, 18, "bold"))
            value.pack(anchor="w", padx=12, pady=(0, 10))
            self.cards[field] = value

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=14)
        scroll = tk.Scrollbar(body)
        scroll.pack(side="right", fill="y")
        self.details = tk.Text(body, bg=BG, fg=TEXT, font=(FONT, 10), relief="flat",
                               highlightthickness=0, wrap="word", tabs=("190p",),
                               spacing1=3, state="disabled", yscrollcommand=scroll.set)
        self.details.pack(side="left", fill="both", expand=True)
        scroll.config(command=self.details.yview)
        self.details.tag_config("title", font=(FONT, 11, "bold"), foreground=ACCENT,
                                spacing1=10)
        self.details.tag_config("label", foreground=MUTED)
        self.details.tag_config("row", lmargin2="190p")

        self.bind("<Control-o>", lambda event: self.choose())

    def make_button(self, parent, text, command, main=False):
        return tk.Button(parent, text=text, command=command, relief="flat",
                         bg=ACCENT if main else PANEL, fg=BG if main else TEXT,
                         activebackground=MUTED, disabledforeground="#6b7280",
                         font=(FONT, 10, "bold"), padx=14, pady=6)

    def choose(self):
        if str(self.open_button["state"]) == "disabled":
            return
        path = filedialog.askopenfilename(
            title="Choose a track", filetypes=[("Audio", "*.wav *.mp3"), ("All files", "*.*")])
        if path:
            self.start(path)

    def start(self, path):
        self.open_button.config(state="disabled")
        threading.Thread(target=self.work, args=(path,), daemon=True).start()
        self.after(100, self.check)

    def work(self, path):
        # Runs in the background; tkinter must only be touched from check().
        try:
            result = analyse(path, lambda text: self.messages.put(("status", text)))
            self.messages.put(("done", result))
        except Exception as error:
            self.messages.put(("error", (path, error)))

    def check(self):
        while not self.messages.empty():
            kind, value = self.messages.get()
            if kind == "status":
                self.status.config(text=value)
                continue
            self.open_button.config(state="normal")
            if kind == "done":
                self.show(value)
            else:
                path, error = value
                self.status.config(text="That file could not be analysed")
                messagebox.showerror(
                    "Track Identifier", f"Could not analyse {os.path.basename(path)}\n\n{error}")
            return
        self.after(100, self.check)

    def show(self, result):
        self.result = result
        self.status.config(text="Done")
        self.name.config(text=result["name"])
        self.copy_button.config(state="normal")
        for field, label in self.cards.items():
            label.config(text=result[field])
        self.details.config(state="normal")
        self.details.delete("1.0", "end")
        for title, rows in result["sections"]:
            self.details.insert("end", title + "\n", "title")
            for label, value in rows:
                self.details.insert("end", label, ("label", "row"))
                self.details.insert("end", f"\t{value}\n", "row")
        self.details.config(state="disabled")
        self.draw_wave()

    def draw_wave(self):
        self.wave.delete("all")
        if not self.result:
            return
        width, height = self.wave.winfo_width(), self.wave.winfo_height()
        points = self.result["waveform"]
        for x in range(width):
            size = points[x * len(points) // width] * (height / 2 - 6)
            self.wave.create_line(x, height / 2 - size, x, height / 2 + size + 1, fill=ACCENT)

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(as_text(self.result))
        self.status.config(text="Results copied")


def main():
    paths = sys.argv[1:]
    if not paths:
        App().mainloop()
        return
    sys.stdout.reconfigure(encoding="utf-8")
    failed = False
    for path in paths:
        try:
            print(as_text(analyse(path)), end="\n\n")
        except Exception as error:
            failed = True
            print(f"Could not analyse {path}: {error}", file=sys.stderr)
    sys.exit(failed)


if __name__ == "__main__":
    main()
