"""
Κατεβάζει ένα-ένα τα κομμάτια από ένα μεγάλο mix του YouTube.

Πώς βρίσκει τα κομμάτια (με σειρά προτεραιότητας):
  1. Chapters του βίντεο (αν ο uploader έχει βάλει)
  2. Timestamps μέσα στην περιγραφή (π.χ. "12:34 Artist - Title")
  3. Timestamps σε σχόλια (το σχόλιο με τα περισσότερα timestamps)

Δύο τρόποι κατεβάσματος:
  split  (default) -> κατεβάζει το mix μία φορά και το κόβει στα σημεία των timestamps
  search           -> ψάχνει κάθε κομμάτι ξεχωριστά στο YouTube και κατεβάζει την αυθεντική έκδοση

Χρήση:
  python tracks.py "https://www.youtube.com/watch?v=..."
  python tracks.py "URL" --mode search
  python tracks.py "URL" --out D:\\Music --format m4a
  python tracks.py "URL" --list          (μόνο δείχνει τη λίστα, δεν κατεβάζει)

Απαιτεί: pip install yt-dlp   και   ffmpeg στο PATH
"""

import argparse
import glob
import re
import subprocess
import sys
import threading
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    sys.exit("Λείπει το yt-dlp. Τρέξε: pip install -U yt-dlp")


# Ταιριάζει 1:23, 01:23, 1:02:03, 01:02:03
TS_RE = re.compile(r"(?<!\d)(\d{1,2}:)?(\d{1,2}):(\d{2})(?!\d)")


def ts_to_seconds(m: re.Match) -> int:
    h = int(m.group(1)[:-1]) if m.group(1) else 0
    return h * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def fmt_time(sec: float | None) -> str:
    if sec is None:
        return "—"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def clean_title(text: str) -> str:
    """Καθαρίζει τον τίτλο από αριθμήσεις, αγκύλες, παύλες κτλ."""
    text = re.sub(r"^\d{1,3}[.)]\s+", "", text.strip())  # "01. " / "1) "
    text = re.sub(r"^[\s\[\]()\-–—|:.,>•*#]+", "", text)  # σύμβολα στην αρχή (π.χ. "[] - ")
    text = re.sub(r"\s*(\[\s*\]|\(\s*\))\s*", " ", text)  # άδειες αγκύλες από αφαιρεμένα timestamps
    text = re.sub(r"[\s\-–—|:,•*]+$", "", text)  # σύμβολα στο τέλος
    return text.strip()


def parse_timestamps(text: str) -> list[dict]:
    """Βρίσκει γραμμές με timestamp + τίτλο. Επιστρέφει [{start, title}]."""
    tracks = []
    for line in text.splitlines():
        line = line.strip()
        matches = list(TS_RE.finditer(line))
        if not matches:
            continue
        first = matches[0]
        start = ts_to_seconds(first)
        # Αφαιρούμε όλα τα timestamps (π.χ. "00:00 - 03:12 Title") και κρατάμε το κείμενο
        title = clean_title(TS_RE.sub(" ", line))
        title = re.sub(r"\s{2,}", " ", title)
        if not title or len(title) < 2:
            continue
        tracks.append({"start": start, "title": title})

    # Πρέπει να είναι σε αύξουσα σειρά και χωρίς διπλά
    tracks.sort(key=lambda t: t["start"])
    unique = []
    for t in tracks:
        if not unique or t["start"] > unique[-1]["start"]:
            unique.append(t)
    return unique


TRACKLIST_HEADER_RE = re.compile(r"track\s*-?\s*list|set\s*list|tracks\b|κομμάτια", re.I)
SEPARATOR_RE = re.compile(r"\s[-–—]\s")


def _is_track_line(line: str) -> bool:
    """Γραμμή τύπου "Artist - Title" (χωρίς χρόνο)."""
    if "http" in line or "www." in line or not (4 <= len(line) <= 150):
        return False
    return bool(SEPARATOR_RE.search(line))


def parse_plain_tracklist(text: str) -> list[dict]:
    """Tracklist χωρίς χρόνους (π.χ. μόνο "Artist - Title" ανά γραμμή).
    Αν υπάρχει επικεφαλίδα "Tracklist", παίρνει τις γραμμές κάτω από αυτή.
    Αλλιώς παίρνει τη μεγαλύτερη συνεχόμενη σειρά από γραμμές "X - Y"."""
    lines = [clean_title(TS_RE.sub(" ", l)) for l in text.splitlines()]
    header = next((i for i, l in enumerate(text.splitlines()) if TRACKLIST_HEADER_RE.search(l)
                   and not _is_track_line(clean_title(l))), None)

    def run_from(start: int) -> list[str]:
        out = []
        for l in lines[start:]:
            if _is_track_line(l):
                out.append(l)
            elif out:  # τέλος της λίστας στην πρώτη γραμμή που δεν είναι κομμάτι
                break
        return out

    if header is not None:
        found = run_from(header + 1)
    else:
        found, i = [], 0
        while i < len(lines):
            run = run_from(i) if _is_track_line(lines[i]) else []
            if len(run) > len(found):
                found = run
            i += max(len(run), 1)
        if len(found) < 3:
            found = []
    return [{"start": None, "end": None, "title": re.sub(r"\s{2,}", " ", t)} for t in found]


def can_cut(t: dict) -> bool:
    """True αν ξέρουμε αρχή ΚΑΙ τέλος του κομματιού, άρα μπορεί να κοπεί από το mix."""
    return t.get("start") is not None and t.get("end") is not None


def any_cuttable(tracks: list[dict]) -> bool:
    return any(can_cut(t) for t in tracks)


def finalize(tracks: list[dict], duration: float | None) -> list[dict]:
    """Τέλος κάθε κομματιού = αρχή του επόμενου. Αν το επόμενο δεν έχει χρόνο, το τέλος
    είναι άγνωστο (None) και το κομμάτι θα κατέβει με αναζήτηση αντί για κόψιμο."""
    for i, t in enumerate(tracks):
        if t.get("start") is None:
            t["end"] = None
        elif i + 1 < len(tracks):
            t["end"] = tracks[i + 1].get("start")
        else:
            t["end"] = duration
    return tracks


def _norm(title: str) -> str:
    return re.sub(r"\W+", "", title.lower())


def merge_untimed(timed: list[dict], *plain_lists: list[dict]) -> list[dict]:
    """Προσθέτει στη λίστα με χρόνους όσα κομμάτια υπάρχουν σε μια λίστα χωρίς χρόνους
    αλλά λείπουν, στη σωστή θέση (αμέσως μετά το κομμάτι που είναι πριν από αυτά)."""
    result = [dict(t) for t in timed]
    for plain in plain_lists:
        known = {_norm(t["title"]) for t in result}
        # Πρέπει να είναι η ίδια λίστα: τουλάχιστον τα μισά κομμάτια κοινά
        common = sum(_norm(p["title"]) in known for p in plain)
        if common < max(2, len(timed) // 2):
            continue
        prev = None  # θέση (στο result) του τελευταίου κομματιού που είδαμε
        for p in plain:
            key = _norm(p["title"])
            if key in known:
                prev = next(i for i, t in enumerate(result) if _norm(t["title"]) == key)
            else:
                pos = 0 if prev is None else prev + 1
                result.insert(pos, {"start": None, "end": None, "title": p["title"]})
                known.add(key)
                prev = pos
    return result


def get_info(url: str, with_comments: bool = False) -> dict:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    if with_comments:
        opts["getcomments"] = True
        # 300 κύρια σχόλια (με τα περισσότερα likes), χωρίς απαντήσεις
        opts["extractor_args"] = {"youtube": {"max_comments": ["300", "300", "0", "0"],
                                              "comment_sort": ["top"]}}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


SINGLE_MAX = 10 * 60        # μέχρι 10' = σίγουρα ένα τραγούδι
SINGLE_MAYBE_MAX = 20 * 60  # μέχρι 20' = ένα τραγούδι, εκτός αν η περιγραφή έχει tracklist

# Λέξεις που μπαίνουν σε παρενθέσεις στους τίτλους βίντεο και δεν είναι μέρος του τραγουδιού
JUNK_RE = re.compile(
    r"\s*[\(\[【][^\)\]】]*\b(official|video|audio|lyrics?|visuali[sz]er|clip|hd|hq|4k|"
    r"m/?v|music|στίχοι|βίντεο)\b[^\)\]】]*[\)\]】]", re.I)


def is_single(source: str) -> bool:
    return source == "single"


def single_track(info: dict) -> dict:
    """Ένα τραγούδι: τίτλος "Καλλιτέχνης - Τραγούδι" από τα metadata ή τον τίτλο του βίντεο."""
    if info.get("artist") and info.get("track"):
        title = f"{info['artist'].split(',')[0].strip()} - {info['track']}"
    else:
        title = JUNK_RE.sub("", info.get("title") or "track")
        title = re.sub(r"\s*\|.*$", "", title)  # "Song | Channel"
        title = re.sub(r"\s{2,}", " ", title).strip(" -–—")
    return {"start": 0, "end": info.get("duration"), "title": title or info.get("title", "track")}


KINDS = ("auto", "single", "mix")  # τι είναι το link: αυτόματα / ένα τραγούδι / mix


def find_tracks(url: str, kind: str = "auto") -> tuple[dict, list[dict], str]:
    """kind="single": κατευθείαν ένα τραγούδι, χωρίς ψάξιμο.
    kind="mix": ψάχνει πάντα για κομμάτια, όσο μικρό κι αν είναι το βίντεο.
    kind="auto": αποφασίζει από τη διάρκεια (βλ. SINGLE_MAX / SINGLE_MAYBE_MAX)."""
    print("Διαβάζω πληροφορίες βίντεο...")
    info = get_info(url)
    if kind == "single":
        return info, [single_track(info)], "single"
    auto = kind != "mix"
    duration = info.get("duration")
    desc = info.get("description") or ""
    desc_plain = parse_plain_tracklist(desc)  # κομμάτια της περιγραφής, με ή χωρίς χρόνο

    # 0. Μικρό βίντεο = ένα τραγούδι. Δεν ψάχνουμε chapters (τα music videos έχουν συχνά
    #    chapters τύπου "Intro / Chorus") ούτε timestamps (π.χ. στίχοι με χρόνους).
    if auto and duration and duration <= SINGLE_MAX:
        return info, [single_track(info)], "single"

    # 1. Chapters
    chapters = info.get("chapters") or []
    if len(chapters) >= 2:
        tracks = [{"start": c["start_time"], "title": clean_title(c["title"])} for c in chapters]
        return info, finalize(merge_untimed(tracks, desc_plain), duration), "chapters"

    # 2. Περιγραφή
    tracks = parse_timestamps(desc)
    if len(tracks) >= 2:
        return info, finalize(merge_untimed(tracks, desc_plain), duration), "περιγραφή"

    # Μεσαίο βίντεο χωρίς tracklist στην περιγραφή -> μάλλον ένα (μεγάλο) τραγούδι,
    # δεν αξίζει να ψάξουμε στα σχόλια
    if auto and duration and duration <= SINGLE_MAYBE_MAX and len(desc_plain) < 2:
        return info, [single_track(info)], "single"

    # 3. Σχόλια
    print("Δεν βρέθηκαν chapters/timestamps στην περιγραφή. Ψάχνω στα σχόλια...")
    info_c = get_info(url, with_comments=True)
    best, best_text = [], ""
    for c in info_c.get("comments") or []:
        text = c.get("text") or ""
        found = parse_timestamps(text)
        if len(found) > len(best):
            best, best_text = found, text
    if len(best) >= 2:
        merged = merge_untimed(best, parse_plain_tracklist(best_text), desc_plain)
        return info, finalize(merged, duration), "σχόλια"

    # 4. Λίστα χωρίς χρόνους στην περιγραφή -> μόνο αναζήτηση στο YouTube
    if len(desc_plain) >= 2:
        return info, desc_plain, "περιγραφή, χωρίς χρόνους"

    return info, [], ""


def safe_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    return name[:150] or "track"


def split_artist_title(text: str) -> tuple[str, str]:
    parts = re.split(r"\s+[-–—]\s+", text, maxsplit=1)
    return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else ("", text)


# Στα Windows, να μην ανοίγει μαύρο παράθυρο για κάθε ffmpeg όταν τρέχει από το GUI
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class Cancelled(yt_dlp.utils.DownloadCancelled):
    """Ο χρήστης πάτησε ακύρωση."""

    msg = "Ακυρώθηκε από τον χρήστη"


class Control:
    """Παύση / συνέχεια / ακύρωση. Το GUI καλεί pause/resume/cancel από άλλο thread,
    και ο κώδικας κατεβάσματος καλεί check() συνέχεια (μπλοκάρει όσο είναι σε παύση)."""

    def __init__(self):
        self._running = threading.Event()
        self._running.set()
        self.cancelled = False

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    def pause(self):
        self._running.clear()

    def resume(self):
        self._running.set()

    def cancel(self):
        self.cancelled = True
        self._running.set()  # ξεμπλοκάρει αν ήταν σε παύση

    def check(self):
        self._running.wait()
        if self.cancelled:
            raise Cancelled()


def _hooks(hook, control):
    """Φτιάχνει τα progress_hooks του yt-dlp, μαζί με τον έλεγχο παύσης/ακύρωσης."""
    hooks = []
    if control:
        hooks.append(lambda d: control.check())
    if hook:
        hooks.append(hook)
    return hooks


def _remove_partial(out_dir: Path, prefix: str):
    """Σβήνει τα μισοκατεβασμένα αρχεία ενός κομματιού που ακυρώθηκε (.part, .webm κτλ)."""
    for f in out_dir.glob(f"{glob.escape(prefix)}*"):
        try:
            f.unlink()
        except OSError:
            pass


def download_full(url: str, out_dir: Path, log=print, hook=None, control=None) -> Path:
    """hook: προαιρετική συνάρτηση yt-dlp progress hook (για progress bar στο GUI)."""
    log("\nΚατεβάζω ολόκληρο το mix (μία φορά)...")
    quiet = hook is not None or control is not None
    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / "_full_mix.%(ext)s"),
        "noplaylist": True,
        "quiet": quiet,
        "noprogress": quiet,
        "no_warnings": True,
        "progress_hooks": _hooks(hook, control),
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return Path(ydl.prepare_filename(info))
    except Cancelled:
        _remove_partial(out_dir, "_full_mix")
        raise


def split_mode(url: str, info: dict, tracks: list[dict], out_dir: Path, fmt: str, keep: bool,
               log=print, hook=None, on_track=None, control=None) -> list[str]:
    """Κόβει από το mix όσα κομμάτια έχουν αρχή και τέλος. Όσα δεν έχουν χρόνο,
    τα ψάχνει και τα κατεβάζει ξεχωριστά από το YouTube.
    on_track(i, total): καλείται μετά από κάθε κομμάτι (για progress στο GUI)."""
    source = download_full(url, out_dir, log, hook, control) if any_cuttable(tracks) else None
    codec = {"mp3": ["-c:a", "libmp3lame", "-q:a", "0"],
             "m4a": ["-c:a", "aac", "-b:a", "256k"],
             "opus": ["-c:a", "libopus", "-b:a", "160k"]}[fmt]
    total = len(tracks)
    album = info.get("title", "")
    failed = []

    try:
        for i, t in enumerate(tracks, 1):
            if control:
                control.check()  # παύση/ακύρωση ανάμεσα στα κομμάτια
            num = t.get("num", i)  # αρχικός αριθμός κομματιού στο mix
            if not can_cut(t):
                log(f"[{i}/{total}] (χωρίς χρόνο) Ψάχνω στο YouTube: {t['title']}")
                if not search_one(t, num, out_dir, fmt, log, None, control):
                    failed.append(t["title"])
            else:
                artist, title = split_artist_title(t["title"])
                out = out_dir / f"{num:02d} - {safe_name(t['title'])}.{fmt}"
                log(f"[{i}/{total}] {fmt_time(t['start'])} -> {t['title']}")
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                       "-ss", str(t["start"]), "-t", str(t["end"] - t["start"]),
                       "-i", str(source), "-vn", *codec,
                       "-metadata", f"title={title}",
                       "-metadata", f"artist={artist}",
                       "-metadata", f"album={album}",
                       "-metadata", f"track={num}",
                       str(out)]
                subprocess.run(cmd, check=True, creationflags=NO_WINDOW)
            if on_track:
                on_track(i, total)
    finally:
        if source and not keep:
            source.unlink(missing_ok=True)

    _report_failed(failed, log)
    return failed


def search_one(t: dict, num: int, out_dir: Path, fmt: str, log=print, hook=None,
               control=None) -> bool:
    """Ψάχνει ένα κομμάτι στο YouTube και το κατεβάζει. True αν πέτυχε."""
    return fetch_audio(f"ytsearch1:{t['title']}", out_dir, f"{num:02d} - {safe_name(t['title'])}",
                       fmt, log, hook, control)


def download_single(url: str, track: dict, out_dir: Path, fmt: str, log=print, hook=None,
                    control=None) -> bool:
    """Κατεβάζει κατευθείαν το βίντεο του link σαν ένα τραγούδι (χωρίς αναζήτηση)."""
    log(f"Κατεβάζω το τραγούδι: {track['title']}")
    return fetch_audio(url, out_dir, safe_name(track["title"]), fmt, log, hook, control)


def fetch_audio(query: str, out_dir: Path, prefix: str, fmt: str, log=print, hook=None,
                control=None) -> bool:
    """Κατεβάζει τον ήχο από ένα link ή μια αναζήτηση ("ytsearch1:...") ως <prefix>.<fmt>."""
    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / f"{prefix}.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "progress_hooks": _hooks(hook, control),
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": fmt, "preferredquality": "0"},
            {"key": "FFmpegMetadata"},
        ],
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            res = ydl.extract_info(query, download=True)
            entry = (res.get("entries") or [res])[0]
            log(f"   ✓ {entry.get('title')} ({fmt_time(entry.get('duration') or 0)})")
            return True
    except Cancelled:
        _remove_partial(out_dir, prefix)
        raise
    except Exception as e:  # noqa: BLE001
        log(f"   ✗ Απέτυχε: {e}")
        return False


def _report_failed(failed: list[str], log=print):
    if failed:
        log("\nΔεν κατέβηκαν:")
        for f in failed:
            log(f"  - {f}")


def search_mode(tracks: list[dict], out_dir: Path, fmt: str, log=print, on_track=None,
                hook=None, control=None) -> list[str]:
    total = len(tracks)
    failed = []
    for i, t in enumerate(tracks, 1):
        if control:
            control.check()
        log(f"\n[{i}/{total}] Ψάχνω: {t['title']}")
        if not search_one(t, t.get("num", i), out_dir, fmt, log, hook, control):
            failed.append(t["title"])
        if on_track:
            on_track(i, total)
    _report_failed(failed, log)
    return failed


DEFAULT_OUT = Path.home() / "Music"


def ask_out_dir(given: str | None, no_prompt: bool) -> Path:
    """Επιστρέφει τον φάκελο αποθήκευσης: από --out, αλλιώς ρωτάει (Enter = Music)."""
    if given:
        path = given
    elif no_prompt:
        path = ""
    else:
        path = input(f"\nΠού να αποθηκευτούν; (Enter = {DEFAULT_OUT}): ")
    path = path.strip().strip('"').strip("'")  # αν κάνεις drag & drop φάκελο, έρχεται με εισαγωγικά
    return Path(path).expanduser() if path else DEFAULT_OUT


def main():
    p = argparse.ArgumentParser(description="Κατέβασε ένα-ένα τα κομμάτια ενός YouTube mix")
    p.add_argument("url", nargs="?", help="Link του YouTube mix")
    p.add_argument("--mode", choices=["split", "search"], default="split",
                   help="split: κόβει το mix | search: ψάχνει κάθε κομμάτι ξεχωριστά")
    p.add_argument("--format", choices=["mp3", "m4a", "opus"], default="mp3")
    p.add_argument("--out", help="Φάκελος προορισμού (αν δεν δοθεί, σε ρωτάει)")
    p.add_argument("--type", choices=KINDS, default="auto", dest="kind",
                   help="auto: αποφασίζει μόνο του | single: ένα τραγούδι | mix: ψάχνει κομμάτια")
    p.add_argument("--list", action="store_true", help="Μόνο εμφάνιση λίστας κομματιών")
    p.add_argument("--keep-full", action="store_true", help="Κράτα και ολόκληρο το mix (split mode)")
    p.add_argument("-y", "--yes", action="store_true", help="Χωρίς ερώτηση επιβεβαίωσης")
    args = p.parse_args()

    url = args.url or input("Δώσε link YouTube: ").strip()
    if not url:
        sys.exit("Δεν δόθηκε link.")

    try:
        info, tracks, source = find_tracks(url, args.kind)
    except yt_dlp.utils.DownloadError as e:
        sys.exit(f"Σφάλμα YouTube: {e}")
    print(f"\nΒίντεο: {info.get('title')}  ({fmt_time(info.get('duration') or 0)})")

    if is_single(source):
        print(f"Είναι ένα τραγούδι: {tracks[0]['title']}")
        if args.list:
            return
        out_dir = ask_out_dir(args.out, args.yes)
        out_dir.mkdir(parents=True, exist_ok=True)
        if download_single(url, tracks[0], out_dir, args.format):
            print(f"\nΈτοιμο! Το τραγούδι είναι στο: {out_dir}")
        return

    if not tracks:
        sys.exit("Δεν βρέθηκε tracklist (ούτε chapters, ούτε timestamps σε περιγραφή/σχόλια).")

    print(f"Βρέθηκαν {len(tracks)} κομμάτια (από: {source}):\n")
    for i, t in enumerate(tracks, 1):
        mark = "" if can_cut(t) else "  (🔍 αναζήτηση στο YouTube)"
        print(f"  {i:2d}. [{fmt_time(t['start'])}] {t['title']}{mark}")

    if args.list:
        return
    if not args.yes and input("\nΝα τα κατεβάσω; [Y/n] ").strip().lower() in ("n", "no", "ο", "οχι", "όχι"):
        return

    out_dir = Path(ask_out_dir(args.out, args.yes)) / safe_name(info.get("title", "mix"))
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.mode == "split" and not any_cuttable(tracks):
        print("\nΗ λίστα δεν έχει χρόνους, άρα δεν μπορεί να κοπεί το mix."
              " Θα ψάξω κάθε κομμάτι ξεχωριστά στο YouTube.")
        args.mode = "search"

    if args.mode == "split":
        split_mode(url, info, tracks, out_dir, args.format, args.keep_full)
    else:
        search_mode(tracks, out_dir, args.format)

    print(f"\nΈτοιμο! Τα αρχεία είναι στο: {out_dir}")


if __name__ == "__main__":
    main()
