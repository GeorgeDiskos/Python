"""
Κατέβασμα βίντεο από οποιοδήποτε site υποστηρίζει το yt-dlp
(YouTube, Vimeo, Facebook, Instagram, TikTok, X/Twitter, Dailymotion, Reddit, ...).

Χρήση από τερματικό:
  python video.py "URL"                       (καλύτερη ποιότητα, στον φάκελο Videos)
  python video.py "URL" --quality 720 --out D:\\Videos
  python video.py "URL" --playlist            (όλη η playlist, αν το link είναι playlist)
"""

import argparse
import gc
import glob
import os
import re
import sys
import time
from pathlib import Path

import yt_dlp

from tracks import Cancelled, _hooks

DEFAULT_VIDEO_OUT = Path.home() / "Videos"

# label για το UI -> μέγιστο ύψος εικόνας (None = χωρίς όριο)
QUALITIES = {
    "Καλύτερη διαθέσιμη": None,
    "1080p (Full HD)": 1080,
    "720p (HD)": 720,
    "480p": 480,
    "360p (μικρό αρχείο)": 360,
}


# Browsers από όπου μπορούμε να πάρουμε τη σύνδεση (cookies), για sites που θέλουν login
BROWSERS = {"Κανένας": None, "Firefox": "firefox", "Edge": "edge", "Chrome": "chrome",
            "Brave": "brave", "Opera": "opera"}


def video_opts(out_dir: Path, max_height: int | None, playlist: bool,
               browser: str | None = None) -> dict:
    # Μεγαλύτερη ανάλυση ως το όριο, και σε ίδια ανάλυση προτίμηση σε H.264/AAC σε mp4
    # (παίζει παντού). Πάνω από 1080p το YouTube έχει μόνο VP9/AV1, οπότε παίρνει αυτά.
    sort = [f"res:{max_height}" if max_height else "res", "vcodec:h264", "acodec:aac",
            "ext:mp4:m4a"]
    name = "%(title).150B.%(ext)s"
    if playlist:
        name = "%(playlist_title,playlist_id|Playlist).100B/%(playlist_index|0)03d - " + name
    opts = {
        "format": "bv*+ba/b",
        "format_sort": sort,
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / name),
        "windowsfilenames": True,
        "noplaylist": not playlist,
        "quiet": True,
        "noprogress": True,
        "no_warnings": True,
        "ignoreerrors": playlist,  # σε playlist, ένα χαλασμένο βίντεο δεν σταματάει τα υπόλοιπα
    }
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    return opts


def _cleanup(names: set[str]):
    """Σβήνει τα μισά αρχεία μετά από ακύρωση (.part, .part-FragN, .ytdl κτλ).
    Στα Windows ένα αρχείο μπορεί να είναι ακόμα ανοιχτό για λίγο -> ξαναδοκιμάζει."""
    gc.collect()  # κλείνει τυχόν ανοιχτά αρχεία που έμειναν από το yt-dlp
    for _ in range(10):
        left = False
        for name in names:
            for p in glob.glob(glob.escape(name) + "*"):
                try:
                    os.remove(p)
                except OSError:
                    left = True
        if not left:
            return
        time.sleep(0.3)


def download_video(url: str, out_dir: Path, max_height: int | None = None, playlist: bool = False,
                   log=print, hook=None, pp_hook=None, control=None,
                   browser: str | None = None, headers: dict | None = None,
                   title: str | None = None) -> list[Path]:
    """headers: π.χ. Referer για βίντεο που βρέθηκαν μέσα σε σελίδα (finder.py).
    title: όνομα αρχείου, όταν το link είναι σκέτο stream χωρίς τίτλο (π.χ. index.m3u8)."""
    """Κατεβάζει το βίντεο (ή όλη την playlist). Επιστρέφει τα αρχεία που φτιάχτηκαν."""
    out_dir.mkdir(parents=True, exist_ok=True)
    touched: set[str] = set()  # αρχεία που άγγιξε, για καθάρισμα αν γίνει ακύρωση

    def track_files(d):
        for key in ("filename", "tmpfilename"):
            if d.get(key):
                touched.add(d[key])

    opts = video_opts(out_dir, max_height, playlist, browser)
    if headers:
        opts["http_headers"] = headers
    if title:
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", title).strip(" .")[:150] or "video"
        opts["outtmpl"] = str(out_dir / (safe.replace("%", "%%") + ".%(ext)s"))
    opts["progress_hooks"] = [track_files, *_hooks(hook, control)]
    if pp_hook:
        opts["postprocessor_hooks"] = [pp_hook]

    cancelled = False
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Cancelled:
        cancelled = True
    if cancelled:
        # Καθάρισμα ΕΞΩ από το except: όσο ζει το exception, κρατάει ανοιχτά τα αρχεία
        _cleanup(touched)
        raise Cancelled()

    if not info:
        return []
    entries = [e for e in (info.get("entries") or [info]) if e]
    files = []
    for e in entries:
        for d in e.get("requested_downloads") or []:
            if d.get("filepath") and Path(d["filepath"]).exists():
                files.append(Path(d["filepath"]))
        log(f"✓ {e.get('title')}")
    return files


def main():
    p = argparse.ArgumentParser(description="Κατέβασμα βίντεο από YouTube και άλλα sites")
    p.add_argument("url", nargs="?")
    p.add_argument("--quality", type=int, default=None, help="Μέγιστο ύψος, π.χ. 1080, 720")
    p.add_argument("--out", default=str(DEFAULT_VIDEO_OUT))
    p.add_argument("--playlist", action="store_true", help="Κατέβασε όλη την playlist")
    p.add_argument("--browser", choices=[b for b in BROWSERS.values() if b],
                   help="Πάρε τη σύνδεση (cookies) από αυτόν τον browser, για sites με login")
    args = p.parse_args()
    url = args.url or input("Δώσε link: ").strip()
    try:
        files = download_video(url, Path(args.out).expanduser(), args.quality, args.playlist,
                               browser=args.browser)
    except yt_dlp.utils.DownloadError as e:
        sys.exit(f"Σφάλμα: {e}")
    for f in files:
        print("Αποθηκεύτηκε:", f)


if __name__ == "__main__":
    main()
