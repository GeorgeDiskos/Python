"""
Spotify playlist -> audio file downloader.

Spotify itself does not serve downloadable audio. This script reads the
track list of a Spotify playlist (or album / single track), searches each
song on YouTube Music and/or YouTube (falling back to the other platform when
there is no good match) and downloads the best audio match with yt-dlp, converting
it to mp3 (or another format) with ffmpeg and tagging it with metadata.

Requirements:
    pip install yt-dlp ytmusicapi requests spotipy
    ffmpeg on PATH

Usage:
    python dowloader.py <spotify link> [-o OUTPUT_DIR] [-f mp3|m4a|opus|flac|wav] [-q 320]
                        [-s ytmusic|youtube]   (platform to search first)

Track list source:
    * With Spotify API keys (free app at https://developer.spotify.com/dashboard)
      the official API is used and playlists of any length are supported.
      Keys come from the SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET environment
      variables, or from the settings file the UI saves (see CONFIG_PATH);
      `python dowloader.py --set-keys` saves them from the command line.
      Since Spotify's February 2026 API changes you must also log in once
      (`--login`, or the button in the UI), and Spotify only returns every song
      for playlists you own or collaborate on.
    * Otherwise the public embed page is used (no account needed, but Spotify
      only returns the first 100 songs this way).

Only download music you have the right to download (e.g. for personal use
where permitted in your country).
"""

import argparse
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass

import requests
import yt_dlp

LINK_RE = re.compile(r"(playlist|album|track)[/:]([A-Za-z0-9]{22})")
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class DownloaderError(Exception):
    """A problem that should be shown to the user."""


EMBED_LIMIT = 100  # the public embed page never returns more songs than this
DASHBOARD_URL = "https://developer.spotify.com/dashboard"
CONFIG_DIR = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "SpotifyPlaylistDownloader")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
TOKEN_PATH = os.path.join(CONFIG_DIR, "spotify_login.json")
REDIRECT_URI = "http://127.0.0.1:8888/callback"   # must match the app in the Spotify dashboard
LOGIN_SCOPE = "playlist-read-private playlist-read-collaborative"


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def get_credentials() -> tuple[str, str] | None:
    """Spotify API keys: environment variables first, then the saved settings."""
    cid, secret = os.getenv("SPOTIFY_CLIENT_ID"), os.getenv("SPOTIFY_CLIENT_SECRET")
    if not (cid and secret):
        cfg = load_config()
        cid, secret = cfg.get("client_id"), cfg.get("client_secret")
    return (cid.strip(), secret.strip()) if cid and secret else None


def spotify_client(client_id: str, client_secret: str):
    """App-only client (keys, no login). Spotify no longer lets this read playlist songs."""
    import spotipy
    from spotipy.cache_handler import MemoryCacheHandler
    from spotipy.oauth2 import SpotifyClientCredentials

    auth = SpotifyClientCredentials(client_id, client_secret, cache_handler=MemoryCacheHandler())
    return spotipy.Spotify(auth_manager=auth, requests_timeout=20, retries=3)


def _user_auth(client_id: str, client_secret: str):
    from spotipy.cache_handler import CacheFileHandler
    from spotipy.oauth2 import SpotifyOAuth

    os.makedirs(CONFIG_DIR, exist_ok=True)
    return SpotifyOAuth(client_id, client_secret, REDIRECT_URI, scope=LOGIN_SCOPE, open_browser=True,
                        cache_handler=CacheFileHandler(cache_path=TOKEN_PATH))


def user_client(client_id: str, client_secret: str):
    """Client logged in as the user (needed since Spotify's Feb 2026 API changes)."""
    import spotipy

    return spotipy.Spotify(auth_manager=_user_auth(client_id, client_secret), requests_timeout=20, retries=3)


def is_logged_in() -> bool:
    try:
        with open(TOKEN_PATH, encoding="utf-8") as f:
            return bool(json.load(f).get("refresh_token"))
    except (OSError, ValueError):
        return False


def login(client_id: str, client_secret: str) -> str:
    """
    Opens the browser so the user can approve the app, waits for Spotify to
    redirect back to 127.0.0.1:8888 and saves the login. Returns the user's name.
    """
    me = user_client(client_id, client_secret).current_user()
    name = me.get("display_name") or me.get("id") or "your account"
    save_config({**load_config(), "user_name": name})
    return name


def logout() -> None:
    try:
        os.remove(TOKEN_PATH)
    except OSError:
        pass
    cfg = load_config()
    cfg.pop("user_name", None)
    save_config(cfg)


def test_credentials(client_id: str, client_secret: str) -> str | None:
    """Returns None if the keys work, otherwise an error message."""
    try:
        spotify_client(client_id, client_secret).track("4uLU6hMCjMI75M1A2tKUQC")
        return None
    except Exception as e:
        msg = str(e)
        if "invalid_client" in msg:
            return "Spotify rejected these keys. Check the Client ID and Client Secret."
        return msg.splitlines()[0][:200]


@dataclass
class Track:
    title: str
    artists: list[str]
    duration_ms: int = 0
    album: str = ""

    @property
    def artist(self) -> str:
        return ", ".join(self.artists)

    @property
    def filename(self) -> str:
        name = f"{self.artists[0] if self.artists else 'Unknown'} - {self.title}"
        return INVALID_CHARS.sub("_", name).strip(" .")[:150]


# --------------------------------------------------------------------------- #
# Reading the track list from Spotify
# --------------------------------------------------------------------------- #
def parse_link(link: str) -> tuple[str, str]:
    m = LINK_RE.search(link)
    if not m:
        raise DownloaderError(f"Not a valid Spotify playlist/album/track link: {link}")
    return m.group(1), m.group(2)


def fetch_with_api(kind: str, sid: str, sp) -> tuple[str, list[Track]]:

    def to_track(t: dict, album: str = "") -> Track | None:
        if not t or not t.get("name"):
            return None
        return Track(
            title=t["name"],
            artists=[a["name"] for a in t.get("artists", [])],
            duration_ms=t.get("duration_ms", 0),
            album=album or (t.get("album") or {}).get("name", ""),
        )

    if kind == "track":
        t = sp.track(sid)
        return t["name"], [to_track(t)]

    if kind == "album":
        album = sp.album(sid)
        page, items = album["tracks"], []
        while page:
            items += page["items"]
            page = sp.next(page) if page["next"] else None
        tracks = [to_track(t, album["name"]) for t in items]
        return album["name"], [t for t in tracks if t]

    pl = sp.playlist(sid, fields="name")
    page = sp.playlist_items(sid, additional_types=("track",))
    tracks: list[Track] = []
    while page:
        for it in page["items"]:
            # Since Feb 2026 the song may be under "item" ("track" can be a boolean)
            t = it.get("item") if isinstance(it.get("item"), dict) else it.get("track")
            tracks.append(to_track(t) if isinstance(t, dict) else None)
        page = sp.next(page) if page.get("next") else None
    return pl["name"], [t for t in tracks if t]


def fetch_with_embed(kind: str, sid: str) -> tuple[str, list[Track]]:
    url = f"https://open.spotify.com/embed/{kind}/{sid}"
    html = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).text
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise DownloaderError("Could not read the Spotify page. Is the playlist public?")
    entity = json.loads(m.group(1))["props"]["pageProps"]["state"]["data"]["entity"]

    if kind == "track":
        artists = [a["name"] for a in entity.get("artists", [])]
        return entity["name"], [Track(entity["name"], artists, entity.get("duration", 0))]

    album = entity.get("name", "") if kind == "album" else ""
    tracks = [
        Track(
            title=t["title"],
            artists=[a.strip() for a in t.get("subtitle", "").replace(" ", " ").split(",") if a.strip()],
            duration_ms=t.get("duration", 0),
            album=album,
        )
        for t in entity.get("trackList", [])
    ]
    return entity.get("name", sid), tracks


def _api_problem(e: Exception) -> str:
    """Explain why the Spotify API refused, in plain words."""
    status = getattr(e, "http_status", None)
    if status == 403:
        return ("Spotify only lets apps read every song of playlists you own or collaborate on. "
                "Tip: in Spotify select all songs (Ctrl+A) → Add to playlist → New playlist, and use that link.")
    if status == 404:
        return ("Spotify's API doesn't show this playlist (playlists made by Spotify are blocked). "
                "Tip: copy its songs into a playlist of your own and use that link.")
    if status == 401:
        return "Your Spotify login has expired. Log in again (Spotify API… button)."
    return f"Spotify API error: {str(e).splitlines()[0][:150]}"


def get_tracks(link: str, log=print, warn=None) -> tuple[str, list[Track]]:
    """
    Read the songs of a Spotify link.
    * Logged in with Spotify: the API is used and every song is read
      (Spotify only allows this for playlists you own or collaborate on).
    * Otherwise, or if the API refuses: the public page, which stops at 100 songs.
    `log` receives progress messages, `warn` receives warnings (defaults to log).
    """
    warn = warn or log
    kind, sid = parse_link(link)
    creds = get_credentials()

    if creds and is_logged_in():
        log("Reading the songs with your Spotify login…")
        try:
            return fetch_with_api(kind, sid, user_client(*creds))
        except Exception as e:
            why = _api_problem(e)
    elif creds and kind != "playlist":
        try:  # albums and single tracks still work with just the keys
            return fetch_with_api(kind, sid, spotify_client(*creds))
        except Exception as e:
            why = _api_problem(e)
    elif creds:
        why = "Log in with Spotify (Spotify API… button) to read every song of your own playlists."
    else:
        why = "Add Spotify API keys and log in (Spotify API… button) to read every song of your own playlists."

    log("Reading the songs from the public Spotify page…")
    name, tracks = fetch_with_embed(kind, sid)
    if kind != "track" and len(tracks) >= EMBED_LIMIT:
        warn(f"Only the first {EMBED_LIMIT} songs could be read. {why}")
    return name, tracks


# --------------------------------------------------------------------------- #
# Finding the song on YouTube Music / YouTube
# --------------------------------------------------------------------------- #
SOURCES = {"ytmusic": "YouTube Music", "youtube": "YouTube"}
GOOD_MATCH = 25          # a candidate scoring at or below this is accepted
BAD_WORDS = ("live", "cover", "remix", "karaoke", "instrumental", "sped up", "slowed", "8d", "reverb", "nightcore")

_ytmusic = None


def search_ytmusic(track: Track, limit: int = 5) -> list[dict]:
    """Search YouTube Music's 'songs' (official studio audio)."""
    global _ytmusic
    from ytmusicapi import YTMusic

    if _ytmusic is None:
        _ytmusic = YTMusic()
    results = _ytmusic.search(f"{track.artist} {track.title}", filter="songs", limit=limit)
    return [
        {
            "id": r["videoId"],
            "title": r.get("title") or "",
            "uploader": ", ".join(a["name"] for a in r.get("artists") or []),
            "duration": r.get("duration_seconds") or 0,
            "source": "ytmusic",
        }
        for r in results[:limit]
        if r.get("videoId")
    ]


def search_youtube(track: Track, limit: int = 5) -> list[dict]:
    """Search regular YouTube (has more uploads, but also more fan/live versions)."""
    query = f"ytsearch{limit}:{track.artist} - {track.title} audio"
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True}) as ydl:
        entries = ydl.extract_info(query, download=False).get("entries") or []
    return [
        {
            "id": e["id"],
            "title": e.get("title") or "",
            "uploader": e.get("channel") or e.get("uploader") or "",
            "duration": e.get("duration") or 0,
            "source": "youtube",
        }
        for e in entries
        if e and e.get("id")
    ]


SEARCHERS = {"ytmusic": search_ytmusic, "youtube": search_youtube}


def _simplify(text: str) -> str:
    """Lowercase, drop accents/punctuation: "Don't Stop Me Now!" -> "dont stop me now"."""
    import unicodedata

    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^\w\s]", "", text.replace("&", " and "))
    return " ".join(text.split())


def _core_title(title: str) -> str:
    """Spotify title without extras: "Maniac - 2011 Remaster (feat. X)" -> "maniac"."""
    core = re.sub(r"\(.*?\)|\[.*?\]", "", title)        # (feat. ...), [From ...]
    core = re.sub(r"\s+[-–]\s+.*$", "", core)            # " - Remastered 2011"
    return _simplify(core) or _simplify(title)           # title was only brackets: keep it all


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def title_penalty(candidate_title: str, track: Track) -> float:
    """0 when the result contains the song's title, up to ~60 when it is a different song."""
    want = _core_title(track.title)
    have = _simplify(candidate_title)
    if not want or want in have:
        return 0
    from difflib import SequenceMatcher

    similarity = SequenceMatcher(None, want, have).ratio()
    return 20 + 40 * (1 - similarity)


def score(candidate: dict, track: Track) -> float:
    """Lower is better: length difference in seconds plus penalties."""
    s = abs(candidate["duration"] - track.duration_ms / 1000) if track.duration_ms and candidate["duration"] else 15
    s += title_penalty(candidate["title"], track)  # a different song by the same artist
    title = candidate["title"].lower()
    wanted = track.title.lower()
    for bad in BAD_WORDS:
        if _has_word(title, bad) and not _has_word(wanted, bad):
            s += 60
    text = _simplify(f"{candidate['title']} {candidate['uploader']}")
    if track.artists and not any(_simplify(a) in text for a in track.artists):
        s += 30  # none of the Spotify artists is mentioned
    return s


def find_candidates(track: Track, order: list[str], log=print) -> list[dict]:
    """
    Search the platforms in `order`. Stop at the first one with a good match;
    otherwise fall through to the next. Returns every candidate, best first.
    """
    found: list[dict] = []
    for source in order:
        try:
            results = SEARCHERS[source](track)
        except Exception as e:
            log(f"    {SOURCES[source]} search failed: {e}")
            continue
        for c in results:
            c["score"] = score(c, track)
        found += results
        if any(c["score"] <= GOOD_MATCH for c in results):
            break
        log(f"    no good match on {SOURCES[source]}, trying the next platform")
    return sorted(found, key=lambda c: c["score"])


# --------------------------------------------------------------------------- #
# Downloading
# --------------------------------------------------------------------------- #
def download_track(track: Track, out_dir: str, fmt: str, quality: str,
                   order: list[str] | None = None, log=print) -> str:
    """Returns 'ok (<platform>)', 'skipped (already exists)' or an error text."""
    target = os.path.join(out_dir, f"{track.filename}.{fmt}")
    if os.path.exists(target):
        return "skipped (already exists)"

    candidates = find_candidates(track, order or ["ytmusic", "youtube"], log)
    if not candidates:
        return "not found"

    thumbs = fmt in ("mp3", "m4a", "opus", "flac")
    postprocessors = [
        {"key": "FFmpegExtractAudio", "preferredcodec": fmt, "preferredquality": quality},
        {"key": "FFmpegMetadata", "add_metadata": True},
    ]
    if thumbs:
        postprocessors.append({"key": "EmbedThumbnail"})
    opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(out_dir, f"{track.filename}.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "writethumbnail": thumbs,
        "postprocessors": postprocessors,
        # Overwrite the YouTube tags with the Spotify ones
        "postprocessor_args": {
            "ffmpeg": [
                "-metadata", f"title={track.title}",
                "-metadata", f"artist={track.artist}",
                "-metadata", f"album={track.album}",
            ]
        },
    }

    # If the best video can't be downloaded (removed, region-locked...), try the next ones.
    last_error = ""
    for c in candidates[:3]:
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([f"https://www.youtube.com/watch?v={c['id']}"])
            note = "" if c["score"] <= GOOD_MATCH else ", weak match"
            return f"ok ({SOURCES[c['source']]}{note})"
        except Exception as e:
            last_error = str(e).splitlines()[0]
    return f"error: {last_error}"


# --------------------------------------------------------------------------- #
def main() -> None:
    parser = argparse.ArgumentParser(description="Download the songs of a Spotify playlist as audio files.")
    parser.add_argument("link", nargs="?", help="Spotify playlist / album / track link")
    parser.add_argument("-o", "--output", default="downloads", help="output folder (default: downloads)")
    parser.add_argument("-f", "--format", default="mp3", choices=["mp3", "m4a", "opus", "flac", "wav"])
    parser.add_argument("-q", "--quality", default="320", help="bitrate in kbps for lossy formats (default: 320)")
    parser.add_argument("--set-keys", action="store_true",
                        help="save your Spotify API Client ID / Secret (needed for playlists over 100 songs)")
    parser.add_argument("--login", action="store_true", help="log in with Spotify (opens the browser)")
    parser.add_argument("--logout", action="store_true", help="forget the Spotify login")
    parser.add_argument("-s", "--search", default="ytmusic", choices=["ytmusic", "youtube"],
                        help="platform to search first; the other is used when no good match is found")
    args = parser.parse_args()
    # Don't crash on names like "ADÉLA" when the console's code page lacks them
    sys.stdout.reconfigure(errors="replace")

    if args.set_keys:
        print(f"Create a free app at {DASHBOARD_URL} and copy its keys here.")
        cid = input("Client ID: ").strip()
        secret = input("Client Secret: ").strip()
        error = test_credentials(cid, secret)
        if error:
            sys.exit(error)
        save_config({**load_config(), "client_id": cid, "client_secret": secret})
        print(f"Keys work and were saved to {CONFIG_PATH}")
        args.login = True

    if args.logout:
        logout()
        print("Logged out.")
        return
    if args.login:
        creds = get_credentials()
        if not creds:
            sys.exit("Save your API keys first: python dowloader.py --set-keys")
        print("Your browser will open. Log in to Spotify and click 'Agree'.")
        print(f"Logged in as {login(*creds)}.")
        return

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg was not found on PATH. Install it first (e.g. 'winget install ffmpeg').")

    link = args.link or input("Paste the Spotify playlist link: ").strip()
    try:
        name, tracks = get_tracks(link, warn=lambda m: print(f"WARNING: {m}"))
    except DownloaderError as e:
        sys.exit(str(e))
    if not tracks:
        sys.exit("No tracks found.")

    out_dir = os.path.join(args.output, INVALID_CHARS.sub("_", name).strip(" ."))
    os.makedirs(out_dir, exist_ok=True)
    print(f"\n'{name}': {len(tracks)} tracks -> {os.path.abspath(out_dir)}\n")

    order = [args.search] + [s for s in SOURCES if s != args.search]
    failed = []
    for i, track in enumerate(tracks, 1):
        label = f"[{i}/{len(tracks)}] {track.artist} - {track.title}"
        try:
            status = download_track(track, out_dir, args.format, args.quality, order)
        except Exception as e:  # keep going if one song fails
            status = f"error: {e}"
        print(f"{label}: {status}")
        if not status.startswith(("ok", "skipped")):
            failed.append(label)

    print(f"\nDone. {len(tracks) - len(failed)}/{len(tracks)} downloaded.")
    if failed:
        print("Failed:\n  " + "\n  ".join(failed))


if __name__ == "__main__":
    main()
