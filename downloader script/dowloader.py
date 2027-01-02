"""
Audio / video downloader for Spotify, YouTube and other links.

YouTube and other links (any of the sites yt-dlp supports) are downloaded directly,
as audio or video; a playlist or channel link downloads every item in it.

For Spotify:

Spotify itself does not serve downloadable audio. This script reads the
track list of a Spotify playlist (or album / single track), searches each
song on YouTube Music and/or YouTube (falling back to the other platform when
there is no good match) and downloads the best audio match with yt-dlp, converting
it to mp3 (or another format) with ffmpeg and tagging it with metadata.

Requirements:
    pip install yt-dlp ytmusicapi requests spotipy mutagen
    ffmpeg on PATH

Usage:
    python dowloader.py <spotify link> [-o OUTPUT_DIR] [-f mp3|m4a|opus|flac|wav] [-q 320]
                        [-s ytmusic|youtube]   (platform to search first)
    python dowloader.py <youtube or other link> [-o OUTPUT_DIR] [-f mp3|...] [-q 320]
    python dowloader.py <youtube or other link> --video [-f mp4|mkv|webm] [-q best|1080|720|...]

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
import gc
import json
import os
import re
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass

import requests
import urllib3
import yt_dlp

import files
import finder
from i18n import tr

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
    new = CONFIG_PATH + ".new"   # replaced in one step: a crash in the middle can't lose the settings
    with open(new, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(new, CONFIG_PATH)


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
    name = me.get("display_name") or me.get("id") or tr("your account")
    save_config({**load_config(), "user_name": name})
    return name


def cancel_login() -> None:
    """End a login() that still waits for the browser."""
    try:
        requests.get(REDIRECT_URI, params={"error": "cancelled"}, timeout=5)
    except requests.RequestException:
        pass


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
            return tr("Spotify rejected these keys. Check the Client ID and Client Secret.")
        return msg.splitlines()[0][:200]


# --------------------------------------------------------------------------- #
# YouTube login (cookies)
#
# YouTube blocks computers that download a lot ("Sign in to confirm you're not a bot").
# Downloading as a logged-in user makes that much rarer. yt-dlp can't log in with a
# password, so it uses the login cookies of a browser where the user is logged in to
# youtube.com, either read straight from the browser or from an exported cookies.txt.
# Either way only the YouTube / Google cookies are copied to YT_COOKIES_PATH, a private
# file every download then uses.
# --------------------------------------------------------------------------- #
YT_COOKIES_PATH = os.path.join(CONFIG_DIR, "youtube_cookies.txt")
YT_LOGIN_COOKIES = {"LOGIN_INFO", "SAPISID", "__Secure-3PAPISID", "__Secure-1PAPISID", "__Secure-3PSID"}
BROWSERS = {"firefox": "Firefox", "chrome": "Chrome", "edge": "Edge", "brave": "Brave",
            "opera": "Opera", "vivaldi": "Vivaldi", "chromium": "Chromium"}
_BROWSER_DIRS = {   # where each browser keeps its data on Windows: to list the installed ones first
    "firefox": ("APPDATA", r"Mozilla\Firefox\Profiles"),
    "chrome": ("LOCALAPPDATA", r"Google\Chrome\User Data"),
    "edge": ("LOCALAPPDATA", r"Microsoft\Edge\User Data"),
    "brave": ("LOCALAPPDATA", r"BraveSoftware\Brave-Browser\User Data"),
    "opera": ("APPDATA", r"Opera Software\Opera Stable"),
    "vivaldi": ("LOCALAPPDATA", r"Vivaldi\User Data"),
    "chromium": ("LOCALAPPDATA", r"Chromium\User Data"),
}


def installed_browsers() -> list[str]:
    """Browser keys, installed ones first (Firefox first among them: it works best)."""
    def installed(b: str) -> bool:
        env, sub = _BROWSER_DIRS[b]
        return bool(os.getenv(env)) and os.path.isdir(os.path.join(os.getenv(env), sub))
    return sorted(BROWSERS, key=lambda b: not installed(b))


def youtube_login() -> dict:
    """The saved login: {'browser': 'firefox'} or {'file': '<path>'}, or {} when not logged in."""
    login_ = load_config().get("youtube") or {}
    return login_ if login_ and os.path.exists(YT_COOKIES_PATH) else {}


class _QuietLogger:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def debug(self, msg: str) -> None:
        pass

    info = debug

    def warning(self, msg: str, only_once: bool = False) -> None:
        self.messages.append(ANSI_RE.sub("", str(msg)))

    error = warning


def _read_youtube_cookies(login_: dict):
    """Returns (cookie jar with only the YouTube/Google cookies, account cookie names found)."""
    from yt_dlp.cookies import YoutubeDLCookieJar, extract_cookies_from_browser

    if login_.get("browser"):
        browser = login_["browser"]
        logger = _QuietLogger()
        try:
            jar = extract_cookies_from_browser(browser, logger=logger)
        except Exception as e:
            text = _error_text(e)
            if "could not copy" in text.lower() or "permission" in text.lower() or "being used" in text.lower():
                raise DownloaderError(tr("{0} is open and has locked its cookies. Close it completely (also from the taskbar "
                                         "tray) and try again.", BROWSERS[browser])) from e
            if "could not find" in text.lower():
                raise DownloaderError(tr("{0} doesn't seem to be installed for this user.", BROWSERS[browser])) from e
            raise DownloaderError(tr("Could not read the cookies of {0}: {1}", BROWSERS[browser], text)) from e
    else:
        path = login_.get("file") or ""
        if not os.path.isfile(path):
            raise DownloaderError(tr("The cookies.txt file was not found."))
        jar = YoutubeDLCookieJar(path)
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except Exception as e:
            raise DownloaderError(tr("This isn't a cookies.txt file (Netscape format). Export it again "
                                  "with the \u201cGet cookies.txt LOCALLY\u201d extension.")) from e

    keep = YoutubeDLCookieJar(YT_COOKIES_PATH)
    for c in jar:
        if c.value and c.domain.lstrip(".").endswith(("youtube.com", "google.com")):
            keep.set_cookie(c)
    found = {c.name for c in keep if c.domain.lstrip(".").endswith("youtube.com")} & YT_LOGIN_COOKIES
    return keep, found


def save_youtube_login(login_: dict) -> None:
    """
    Check that the browser / cookies.txt holds a YouTube login and keep its cookies.
    Raises DownloaderError with a message for the user when it doesn't.
    """
    jar, found = _read_youtube_cookies(login_)
    if not found:
        where = BROWSERS.get(login_.get("browser"), tr("this file"))
        hint = ""
        if login_.get("browser") and login_["browser"] != "firefox":
            hint = (tr(" On Windows, {0} encrypts its cookies in a way that can't be read from outside the "
                       "browser, so this often fails even when you are logged in. Use a cookies.txt file "
                       "instead (or Firefox).", where))
        if login_.get("browser"):
            raise DownloaderError(tr("No YouTube login was found in {0}. Log in at youtube.com there first.{1}", where, hint))
        raise DownloaderError(tr("No YouTube login was found in this file. Export it while you are logged in "
                              "at youtube.com."))
    os.makedirs(CONFIG_DIR, exist_ok=True)
    jar.save(ignore_discard=True, ignore_expires=True)
    save_config({**load_config(), "youtube": login_})


def refresh_youtube_login() -> str | None:
    """
    Before a download session: with a browser login, copy its newest cookies (YouTube changes
    them often). Returns a warning when that fails; the cookies saved last time are kept.
    """
    login_ = youtube_login()
    if not login_.get("browser"):
        return None
    try:
        jar, found = _read_youtube_cookies(login_)
    except DownloaderError as e:
        return tr("Using the YouTube login saved earlier: {0}", e)
    if found:
        jar.save(ignore_discard=True, ignore_expires=True)
        return None
    return tr("You seem to be logged out of YouTube in {0}; using the login saved earlier.", BROWSERS[login_['browser']])


def youtube_logout() -> None:
    cfg = load_config()
    cfg.pop("youtube", None)
    save_config(cfg)
    if os.path.exists(YT_COOKIES_PATH):
        os.remove(YT_COOKIES_PATH)


def _cookie_opts() -> dict:
    """yt-dlp options that make downloads use the YouTube login, if there is one."""
    return {"cookiefile": YT_COOKIES_PATH} if youtube_login() else {}


def is_bot_block(text: str) -> bool:
    """YouTube's 'Sign in to confirm you're not a bot' (it blocks a computer for a while)."""
    t = text.lower()
    if "confirm your age" in t:   # an age limit of this one video
        return False
    return "not a bot" in t or "sign in to confirm" in t or "http error 429" in t


@dataclass
class Track:
    title: str
    artists: list[str]
    duration_ms: int = 0
    album: str = ""
    path: str = ""   # where it was saved, or already was

    @property
    def artist(self) -> str:
        return ", ".join(self.artists)

    @property
    def filename(self) -> str:
        name = f"{self.artists[0] if self.artists else 'Unknown'} - {self.title}"
        return INVALID_CHARS.sub("_", name).strip(" .")[:150]

    @property
    def label(self) -> str:
        """How the song is shown and copied: 'Artist - Title'."""
        return f"{self.artist} - {self.title}"

    copy_text = search_text = label


# --------------------------------------------------------------------------- #
# Reading the track list from Spotify
# --------------------------------------------------------------------------- #
def parse_link(link: str) -> tuple[str, str]:
    m = LINK_RE.search(link)
    if not m:
        raise DownloaderError(tr("Not a valid Spotify playlist/album/track link: {0}", link))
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
        raise DownloaderError(tr("Could not read the Spotify page. Is the playlist public?"))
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
        return (tr("Spotify only lets apps read every song of playlists you own or collaborate on. "
                "Tip: in Spotify select all songs (Ctrl+A) → Add to playlist → New playlist, and use that link."))
    if status == 404:
        return (tr("Spotify's API doesn't show this playlist (playlists made by Spotify are blocked). "
                "Tip: copy its songs into a playlist of your own and use that link."))
    if status == 401:
        return tr("Your Spotify login has expired. Log in again in the Settings.")
    return tr("Spotify API error: {0}", str(e).splitlines()[0][:150])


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
        log(tr("Reading the songs with your Spotify login…"))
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
        why = tr("Log in to Spotify in the Settings to read every song of your own playlists.")
    else:
        why = tr("Add Spotify API keys in the Settings and log in to read every song of your own playlists.")

    log(tr("Reading the songs from the public Spotify page…"))
    name, tracks = fetch_with_embed(kind, sid)
    if kind != "track" and len(tracks) >= EMBED_LIMIT:
        warn(tr("Only the first {0} songs could be read. {1}", EMBED_LIMIT, why))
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
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, **_cookie_opts()}) as ydl:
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


def good_matches(track: Track, source: str) -> list[dict]:
    """Exact matches for the song on one platform, best first. A weak match is usually a different song."""
    results = SEARCHERS[source](track)
    for c in results:
        c["score"] = score(c, track)
    return sorted((c for c in results if c["score"] <= GOOD_MATCH), key=lambda c: c["score"])


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _error_text(e: Exception) -> str:
    """First line of a yt-dlp error without colour codes and the 'ERROR:' prefix."""
    text = ANSI_RE.sub("", str(e)).strip().splitlines()[0] if str(e).strip() else type(e).__name__
    text = re.sub(r"^(error:\s*)+", "", text, flags=re.I).strip()
    # Drop yt-dlp's command-line advice ("Use --cookies ... See https://...")
    return re.split(r"\.?\s+(?:Use --|See\s+https?://)|\s*\(caused by |;\s*please report this issue", text)[0].strip()


# --------------------------------------------------------------------------- #
# Downloading
# --------------------------------------------------------------------------- #
AUDIO_FORMATS = ["mp3", "m4a", "opus", "flac", "wav"]
AUDIO_QUALITIES = ["128", "192", "256", "320"]          # kbps, for the lossy formats
FILE_ATTEMPTS = 4   # a download that is interrupted goes on from where it was
VIDEO_FORMATS = ["mp4", "mkv", "webm"]
VIDEO_QUALITIES = ["best", "2160", "1440", "1080", "720", "480", "360"]   # max height in pixels


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def _duration(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}" if seconds >= 3600 \
        else f"{seconds // 60}:{seconds % 60:02d}"


PP_TEXT = {   # what each yt-dlp post-processing step is shown as (yt-dlp drops the "FFmpeg" prefix)
    "ExtractAudio": "Converting to audio…",
    "Merger": "Joining video and audio…",
    "VideoRemuxer": "Preparing the video file…",
    "Metadata": "Writing tags…",
    "EmbedThumbnail": "Adding the cover picture…",
}
VIDEO_SHARE = 0.85   # of a video+audio download, the video part is usually most of the size


def _progress_hooks(progress) -> dict:
    """
    yt-dlp hooks that call progress(fraction, text) for one item: fraction is 0..1 for the whole
    item (or None when the size is unknown). A video is often downloaded as a video file and then
    an audio file; the two are combined so the bar goes from 0 to 100% once.
    """
    if not progress:
        return {}

    state = {"last": 0.0, "file": None, "offset": 0.0, "share": 1.0, "part": ""}

    def hook(d: dict) -> None:
        info = d.get("info_dict") or {}
        name = d.get("filename") or d.get("tmpfilename")
        if name != state["file"]:   # a new file has started
            prev_video_only = state["part"] == "video"
            state["file"] = name
            if info.get("acodec") == "none" and info.get("vcodec") not in (None, "none"):
                state.update(offset=0.0, share=VIDEO_SHARE, part="video")      # audio comes next
            elif prev_video_only and info.get("vcodec") == "none":
                state.update(offset=VIDEO_SHARE, share=1 - VIDEO_SHARE, part="audio")
            else:
                state.update(offset=0.0, share=1.0, part="")

        if d.get("status") == "finished":
            progress(state["offset"] + state["share"], tr("Downloaded") if state["part"] != "video"
                     else tr("Downloading the audio…"))
            return
        if d.get("status") != "downloading":
            return
        now = time.monotonic()
        if now - state["last"] < 0.15:   # a few updates a second is plenty
            return
        state["last"] = now

        done = d.get("downloaded_bytes") or 0
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if total:
            frac = min(done / total, 1.0)
        elif d.get("fragment_count"):
            frac = min((d.get("fragment_index") or 0) / d["fragment_count"], 1.0)
        else:
            frac = None
        bits = []
        if frac is not None:
            whole = state["offset"] + state["share"] * frac
            bits.append(f"{whole * 100:.0f}%")
        else:
            whole = None
        if state["part"]:
            bits.append(tr(state["part"]))
        bits.append(tr("{0} of {1}", _size(done), _size(total)) if total else _size(done))
        if d.get("speed"):
            bits.append(f"{_size(d['speed'])}/s")
        if d.get("eta") is not None and frac is not None:
            bits.append(tr("{0} left", _duration(d['eta'])))
        progress(whole, " · ".join(bits))

    def pp_hook(d: dict) -> None:
        if d.get("status") == "started" and d.get("postprocessor") in PP_TEXT:
            progress(1.0, tr(PP_TEXT[d["postprocessor"]]))

    return {"progress_hooks": [hook], "postprocessor_hooks": [pp_hook]}


def _ydl_opts(out_dir: str, filename: str, kind: str, fmt: str, quality: str, progress=None) -> dict:
    """
    yt-dlp options to save one item as audio (kind 'audio') or video (kind 'video').
    progress(fraction, text), if given, is told how far the download is.
    """
    opts = {
        "outtmpl": os.path.join(out_dir, filename).replace("%", "%%") + ".%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "no_color": True,
        "noplaylist": True,   # a 'watch?v=...&list=...' link means that one video
        "playlist_items": "1",   # one item is one file, whatever its link turns out to be
        **_cookie_opts(),
        **_progress_hooks(progress),
    }
    if kind == "video":
        sort = [] if quality == "best" else [f"res:{quality}"]
        if fmt == "mp4":
            # At the same resolution prefer H.264/AAC: it plays everywhere (AV1/VP9 in mp4 often don't)
            sort += ["vcodec:h264", "ext:mp4:m4a"]
        thumbs = fmt in ("mp4", "mkv")
        opts.update({
            "format": "bv*+ba/b",
            "format_sort": sort,
            "merge_output_format": fmt,
            "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": fmt},
                               {"key": "FFmpegMetadata", "add_metadata": True}],
        })
    else:
        thumbs = fmt in ("mp3", "m4a", "opus", "flac")
        opts.update({
            "format": "bestaudio/best",
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": fmt, "preferredquality": quality},
                {"key": "FFmpegMetadata", "add_metadata": True},
            ],
        })
    opts["writethumbnail"] = thumbs
    if thumbs:
        opts["postprocessors"].append({"key": "EmbedThumbnail"})
    return opts


TEMP_PREFIX = ".media-downloader-"


def _remove_folder(path: str) -> None:
    for _ in range(10):
        gc.collect()   # a download that was stopped can still hold its file open
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.2)


def _remove_old_folders(out_dir: str) -> None:
    """Temporary folders left behind when the app was killed in the middle of a download."""
    with os.scandir(out_dir) as entries:
        for e in entries:
            if e.name.startswith(TEMP_PREFIX) and e.is_dir() and time.time() - e.stat().st_mtime > 86400:
                shutil.rmtree(e.path, ignore_errors=True)


def _save(url: str, target: str, kind: str, fmt: str, quality: str, progress=None, stop=lambda: False,
          extra: dict | None = None) -> str:
    """
    Download with yt-dlp and save as the file target. Returns 'ok', 'error: ...' or 'stopped'.
    Everything is done in a temporary folder next to it: yt-dlp would take a file with the same name
    (the video of a song that is now saved as audio) for its own download, convert it and delete it.
    """
    def check(_: dict) -> None:
        if stop():
            raise yt_dlp.utils.DownloadCancelled()

    out_dir = os.path.dirname(target)
    try:
        os.makedirs(out_dir, exist_ok=True)
        _remove_old_folders(out_dir)
        temp = tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=out_dir)
    except OSError as e:
        return f"error: {e.strerror or e}"
    try:
        opts = {**_ydl_opts(temp, "media", kind, fmt, quality, progress), **(extra or {})}
        for hooks in ("progress_hooks", "postprocessor_hooks"):
            opts[hooks] = [check, *opts.get(hooks, [])]
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            done = os.path.join(temp, f"media.{fmt}")
            if not os.path.exists(done):
                return "error: " + tr("The site didn't give a file that can be saved as {0}.", fmt)
            os.replace(done, target)
            return "ok"
        except yt_dlp.utils.DownloadCancelled:
            return "stopped"
        except OSError as e:
            return f"error: {e.strerror or e}"
        except Exception as e:
            return "stopped" if stop() else f"error: {_error_text(e)}"
    finally:
        _remove_folder(temp)


def download_track(track: Track, out_dir: str, fmt: str, quality: str,
                   order: list[str] | None = None, log=print, progress=None, stop=lambda: False) -> str:
    """Returns 'ok (<platform>)', 'skipped (already exists)', 'not found (...)', 'error: ...' or 'stopped'."""
    track.path = os.path.join(out_dir, f"{track.filename}.{fmt}")
    if os.path.exists(track.path):
        return "skipped (already exists)"

    # Overwrite the YouTube tags with the Spotify ones
    tags = {"postprocessor_args": {
        "ffmpeg": [
            "-metadata", f"title={track.title}",
            "-metadata", f"artist={track.artist}",
            "-metadata", f"album={track.album}",
        ]
    }}

    # Platform by platform: when there is no exact match, or none of the matches can be
    # downloaded (removed, region-locked...), go on to the next platform.
    order = order or ["ytmusic", "youtube"]
    last_error = ""
    for n, source in enumerate(order):
        if stop():
            return "stopped"
        try:
            candidates = good_matches(track, source)
        except Exception as e:
            last_error = tr("{0} search failed: {1}", SOURCES[source], _error_text(e))
            log(f"    {last_error}")
            continue
        for c in candidates[:3]:
            result = _save(f"https://www.youtube.com/watch?v={c['id']}", track.path, "audio", fmt, quality, progress,
                           stop, tags)
            if result == "ok":
                return f"ok ({SOURCES[source]})"
            if result == "stopped" or is_bot_block(result):   # blocked: more attempts only make it last longer
                return result
            last_error = result.removeprefix("error: ")
        if n + 1 < len(order):
            why = tr("download failed") if candidates else tr("no exact match")
            log(tr("    {0} on {1}, trying {2}", why, SOURCES[source], SOURCES[order[n + 1]]))
    if last_error:
        return f"error: {last_error}"
    return "not found (no exact match on YouTube Music or YouTube)"


FAILED_FILE = "not_downloaded.txt"
_OLD_FAILED_FILE = "not_found.txt"   # name used by an earlier version


# --------------------------------------------------------------------------- #
# Any other link: YouTube and the many sites yt-dlp supports
# --------------------------------------------------------------------------- #
def link_host(link: str) -> str:
    from urllib.parse import urlparse

    host = urlparse(link if "://" in link else f"https://{link}").hostname or ""
    return host.lower().removeprefix("www.").removeprefix("m.")


def is_spotify_link(link: str) -> bool:
    return link.startswith("spotify:") or f".{link_host(link)}".endswith(".spotify.com")


def is_youtube_link(link: str) -> bool:
    host = link_host(link)
    return host in ("youtu.be", "youtube.com", "music.youtube.com") or host.endswith(".youtube.com")


def link_source(link: str) -> str | None:
    """Where a link belongs: 'spotify', 'youtube' or 'other'. None if it isn't a link at all."""
    try:
        if is_spotify_link(link):
            return "spotify"
        if is_youtube_link(link):
            return "youtube"
        return "other" if "." in link_host(link).strip(".") else None
    except ValueError:   # e.g. "http://[abc"
        return None


def is_single_video(link: str) -> bool:
    """True for a YouTube link that is surely one video (its &list=... is ignored, see get_media)."""
    return is_youtube_link(link) and (link_host(link) == "youtu.be" or "watch?v=" in link or "/shorts/" in link)


@dataclass
class MediaItem:
    """One video or song from a YouTube (or other site) link."""
    title: str
    url: str
    uploader: str = ""
    referer: str = ""   # page it was found on, for files that yt-dlp didn't find itself
    file: bool = False  # a program, archive...: title is its file name and it is saved exactly as it is
    path: str = ""      # where it was saved, or already was

    @property
    def artist(self) -> str:   # shown in the same column as a Spotify artist
        return self.uploader

    @property
    def filename(self) -> str:
        return INVALID_CHARS.sub("_", self.title).strip(" .")[:150] or "download"

    @property
    def label(self) -> str:
        return self.title

    @property
    def copy_text(self) -> str:   # the link: paste it into a browser or another downloader
        return self.url

    search_text = label


def _fix_newgrounds() -> None:
    """
    Newgrounds changed the player of its songs and yt-dlp (2026.12.12) doesn't find the file any more:
    "No video formats found". When its own search finds nothing, look where the file is now. Does no
    harm once yt-dlp is fixed.
    """
    try:
        from yt_dlp.extractor.newgrounds import NewgroundsIE

        search, extract = NewgroundsIE._search_regex, NewgroundsIE._real_extract
    except (ImportError, AttributeError):   # a later yt-dlp that works differently
        return

    def _search_regex(self, pattern, string, name, *args, **kwargs):
        found = search(self, pattern, string, name, *args, **kwargs)
        if not found and name == "media url":
            m = re.search(r"""NgAudioPlayer\.fromListenPage\(\{[^{}]*?['"]url['"]\s*:\s*("[^"]+")""", string)
            found = m.group(1) if m else found
        return found

    def _real_extract(self, url):
        info = extract(self, url)
        if "/audio/listen/" in url:
            for f in info.get("formats") or []:
                f["vcodec"] = "none"   # a song, not a video
        return info

    NewgroundsIE._search_regex, NewgroundsIE._real_extract = _search_regex, _real_extract


_fix_newgrounds()


def _entry_url(entry: dict) -> str:
    url = entry.get("webpage_url") or entry.get("url") or ""
    if url and "://" not in url and entry.get("id") and str(entry.get("ie_key", "")).startswith("Youtube"):
        url = f"https://www.youtube.com/watch?v={entry['id']}"
    return url


def _unique_titles(items: list[MediaItem]) -> list[MediaItem]:
    """Different videos with the same title get different file names, or only the first would be saved."""
    used: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    for item in items:
        name = item.filename.casefold()
        if (name, item.url) in seen:   # the same video twice in a playlist
            continue
        seen.add((name, item.url))
        n = used[name] = used.get(name, 0) + 1
        if n > 1:
            item.title = f"{item.title[:140]} ({n})"
    return items


def _playlist_entries(ydl, info: dict, depth: int = 0) -> list[dict]:
    """The videos of a playlist. A channel is a list of lists (Videos, Live, Shorts): they are opened too."""
    entries = []
    for e in info.get("entries") or []:
        if e and e.get("ie_key") == "YoutubeTab" and depth < 2:
            try:
                entries += _playlist_entries(ydl, ydl.extract_info(e["url"], download=False) or {}, depth + 1)
            except yt_dlp.utils.DownloadError:   # an empty or hidden tab
                continue
        elif e and e.get("entries") is not None and depth < 2:
            entries += _playlist_entries(ydl, e, depth + 1)
        elif e:
            entries.append(e)
    return entries


def get_media(link: str, log=print) -> tuple[str, list[MediaItem], bool]:
    """
    Read a YouTube / other link without downloading.
    Returns (name, items, is_playlist): a playlist or channel gives many items.
    """
    if "://" not in link:
        link = f"https://{link}"
    log(tr("Reading the link…"))
    program = files.program(link)
    if program:   # a link to setup.exe is a program even when Audio or Video is chosen
        return program.name, [_file_item(program)], False
    opts = {"quiet": True, "no_warnings": True, "no_color": True,
            "extract_flat": "in_playlist", "noplaylist": True, **_cookie_opts()}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(link, download=False)
            if info and info.get("entries") is not None:
                info["entries"] = _playlist_entries(ydl, info)
    except Exception as e:
        return _search_page(link, _error_text(e), log)
    if not info:
        return _search_page(link, "", log)

    if info.get("_type") == "playlist" or info.get("entries") is not None:
        items = []
        for e in info.get("entries") or []:
            url = _entry_url(e or {})
            if url:
                items.append(MediaItem(e.get("title") or e.get("id") or url, url,
                                       e.get("channel") or e.get("uploader") or ""))
        if len({item.url for item in items}) < len(items) and info.get("extractor_key") in ("Generic", "HTML5MediaEmbed"):
            # A page with several players: yt-dlp gives the address of the page for all of them, and
            # downloading that would bring the first one every time. Use the files themselves.
            try:
                return _search_page(link, "", log)
            except DownloaderError:
                items = []
                for e in info["entries"]:
                    url = next((f["url"] for f in reversed(e.get("formats") or []) if f.get("url")), "")
                    if url:
                        items.append(MediaItem(e.get("title") or url, url, referer=link))
        return (info.get("title") or "Playlist", _unique_titles(items), True) if items else _search_page(link, "", log)

    if info.get("is_live"):
        raise DownloaderError(tr("This is a live stream. It can be downloaded once it has ended."))
    item = MediaItem(info.get("title") or info.get("id") or "download", info.get("webpage_url") or link,
                     info.get("channel") or info.get("uploader") or info.get("extractor_key") or "")
    return item.title, [item], False


def _file_item(f: files.File) -> MediaItem:
    return MediaItem(f.name, f.url, f.info, f.referer, file=True)


def get_files(link: str, log=print) -> tuple[str, list[MediaItem], bool]:
    """Like get_media(), for programs and any other files: the link itself, or the files its page links to."""
    if "://" not in link:
        link = f"https://{link}"
    log(tr("Reading the link…"))
    try:
        name, found = files.find_files(link, log)
    except requests.RequestException as e:
        raise DownloaderError(tr("Could not read this link:\n"
                                 "{0}", _request_error(e))) from e
    if not found:
        raise DownloaderError(tr("No files were found at this link. They may only appear after pressing a button or "
                                 "logging in. Open the page in your browser, right-click the download button, copy "
                                 "its link and paste it here."))
    return name, [_file_item(f) for f in found], False


def _request_error(e: Exception) -> str:
    """A short reason why a site or a file could not be opened."""
    response = getattr(e, "response", None)
    if response is not None:
        return tr("The site answered: {0}", f"{response.status_code} {response.reason or ''}".strip())
    if isinstance(e, (requests.Timeout, urllib3.exceptions.TimeoutError)):
        return tr("The site took too long to answer.")
    if isinstance(e, (requests.ConnectionError, urllib3.exceptions.HTTPError)):
        return tr("The connection to the site failed or was interrupted.")
    return _error_text(e)


def _search_page(link: str, problem: str, log=print) -> tuple[str, list[MediaItem], bool]:
    """get_media() for a page that yt-dlp can't read (problem: why): look for the files ourselves."""
    message = tr("Could not read this link:\n"
                 "{0}", problem) if problem else tr("Nothing to download was found at this link.")
    if is_youtube_link(link) or "DRM" in problem:   # nothing more to find
        raise DownloaderError(message)
    try:
        title, found = finder.find_media(link, log)
    except requests.RequestException:   # the page doesn't open either
        raise DownloaderError(message) from None
    if not found:
        raise DownloaderError(tr("{0}\n\n"
                                 "The page was also searched for audio and video files, but none were found. They may "
                                 "only appear after pressing Play or logging in, or be protected.\n\n"
                                 "For a program or another kind of file, choose the type “File”.", message))
    items = [MediaItem(f.title, f.url, f.info, f.referer) for f in found]
    return title, items, len(items) > 1


def _mark_from_internet(path: str) -> None:
    """Tell Windows that the file came from the internet, as browsers do, so that it is checked when opened."""
    if sys.platform == "win32":
        try:
            with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as f:
                f.write("[ZoneTransfer]\nZoneId=3\n")
        except OSError:   # a disk that can't keep the mark (FAT, exFAT)
            pass


def _free_path(out_dir: str, name: str, size: int | None) -> tuple[str, bool]:
    """(where to save a file, is it already there?): another name if a different file has this one."""
    n, path = 1, os.path.join(out_dir, name)
    while os.path.exists(path):
        if size is None or os.path.getsize(path) == size:
            return path, True
        n += 1
        path = os.path.join(out_dir, files.numbered(name, n))
    return path, False


def download_file(item: MediaItem, out_dir: str, progress=None, stop=lambda: False) -> str:
    """
    Save a file as it is; it is never opened or run. Returns 'ok (...)', 'skipped (already exists)',
    'error: ...' or 'stopped' (stop() became True; nothing is kept).
    """
    hook = (_progress_hooks(progress).get("progress_hooks") or [lambda d: None])[0]
    session = files.new_session()
    headers = {"Accept-Encoding": "identity", **({"Referer": item.referer} if item.referer else {})}
    path, part, done, total, version, problem = None, "", 0, None, "", ""
    try:
        os.makedirs(out_dir, exist_ok=True)
        for attempt in range(FILE_ATTEMPTS):
            if attempt:
                end = time.monotonic() + 2 * attempt
                while time.monotonic() < end and not stop():
                    time.sleep(0.1)
            if stop():
                return "stopped"
            resume = {"Range": f"bytes={done}-", "If-Range": version} if done and version else {}
            try:
                with session.get(item.url, headers={**headers, **resume}, timeout=(10, 30), stream=True) as r:
                    r.raise_for_status()
                    if files.is_page(r):
                        return "error: " + tr("The site sent a web page instead of the file. The link may have "
                                              "expired or need a login.")
                    if not (r.status_code == 206 and r.headers.get("Content-Range", "").startswith(f"bytes {done}-")):
                        done = 0   # from the beginning
                        # compressed only for the trip; a .tar.gz that is announced like that is kept as it is
                        packed = r.headers.get("Content-Encoding", "identity").lower() != "identity" \
                            and not item.title.lower().endswith((".gz", ".tgz"))
                        length = r.headers.get("Content-Length", "")
                        total = int(length) if length.isdigit() and not packed else None
                        etag = r.headers.get("ETag", "")
                        version = "" if packed else etag if etag.startswith('"') else r.headers.get("Last-Modified", "")
                    if path is None:
                        item.path, exists = _free_path(out_dir, item.title, total)
                        if exists:
                            return "skipped (already exists)"
                        path = item.path
                        part = path + ".part"
                    began, before = time.monotonic(), done
                    with open(part, "ab" if done else "wb") as f:
                        for data in r.raw.stream(65536, decode_content=packed):
                            if stop():
                                return "stopped"
                            f.write(data)
                            done += len(data)
                            speed = (done - before) / max(time.monotonic() - began, 0.001)
                            hook({"status": "downloading", "filename": part, "downloaded_bytes": done,
                                  "total_bytes": total, "speed": speed,
                                  "eta": (total - done) / speed if total and speed else None})
                if total is not None and done != total:
                    problem = tr("The connection to the site failed or was interrupted.")
                    if done > total:
                        done = 0
                    continue
                _mark_from_internet(part)
                os.replace(part, path)
                hook({"status": "finished", "filename": part})
                return f"ok ({os.path.splitext(path)[1][1:].lower() or 'file'})"
            except (requests.RequestException, urllib3.exceptions.HTTPError) as e:
                problem = _request_error(e)
                status = getattr(getattr(e, "response", None), "status_code", 500)
                if status == 416:   # the file on the site has changed: from the beginning
                    done = 0
                elif 400 <= status < 500 and status not in (408, 429):   # trying again won't help
                    break
        return f"error: {problem}"
    except OSError as e:   # disk full, no permission...
        return f"error: {e.strerror or e}"
    finally:
        if part and os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass


def download_media(item: MediaItem, out_dir: str, kind: str, fmt: str, quality: str, log=print,
                   progress=None, stop=lambda: False) -> str:
    """
    kind is 'audio' or 'video'. Returns 'ok (...)', 'skipped (already exists)', 'error: ...' or 'stopped'.
    (For an item that is a file: download_file.)
    """
    item.path = os.path.join(out_dir, f"{item.filename}.{fmt}")
    if os.path.exists(item.path):
        return "skipped (already exists)"
    extra = {"http_headers": {"Referer": item.referer}} if item.referer else {}
    result = _save(item.url, item.path, kind, fmt, quality, progress, stop, extra)
    return f"ok ({fmt})" if result == "ok" else result


def failed_path(out_dir: str, playlist: str = "") -> str:
    """The file that lists what wasn't downloaded; with a playlist name, a file of its own."""
    name = INVALID_CHARS.sub("_", playlist).strip(" .")[:100].strip(" .")
    base, ext = os.path.splitext(FAILED_FILE)
    return os.path.join(out_dir, f"{base} - {name}{ext}" if name else FAILED_FILE)


def save_failed(out_dir: str, failed: list[tuple], playlist: str = "") -> str | None:
    """
    Write what wasn't downloaded to not_downloaded.txt, one item per line ('Artist - Title' for
    Spotify songs, the link for anything else), ready to paste. Returns the file's path.
    """
    path = failed_path(out_dir, playlist)
    old = os.path.join(out_dir, _OLD_FAILED_FILE)
    if os.path.exists(old):
        os.remove(old)
    if not failed:
        if os.path.exists(path):
            os.remove(path)  # an older list from a previous run is no longer true
        return None
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(t.copy_text for t, _ in failed) + "\n")
    return path


# --------------------------------------------------------------------------- #
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download audio or video from a Spotify, YouTube or other link (any site yt-dlp supports).")
    parser.add_argument("link", nargs="?", help="Spotify playlist / album / track, YouTube or other link")
    parser.add_argument("-o", "--output", default="downloads", help="output folder (default: downloads)")
    parser.add_argument("-v", "--video", action="store_true", help="save video instead of audio (not for Spotify)")
    parser.add_argument("-f", "--format", help=f"audio: {'|'.join(AUDIO_FORMATS)} (default mp3); "
                                                f"video: {'|'.join(VIDEO_FORMATS)} (default mp4)")
    parser.add_argument("-q", "--quality", help="audio: bitrate in kbps (default 320); "
                                                "video: max height such as 1080, or best (default)")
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

    kind = "video" if args.video else "audio"
    fmt = args.format or ("mp4" if args.video else "mp3")
    quality = args.quality or ("best" if args.video else "320")
    if fmt not in (VIDEO_FORMATS if args.video else AUDIO_FORMATS):
        sys.exit(f"{fmt} is not a {kind} format. Choose one of: {', '.join(VIDEO_FORMATS if args.video else AUDIO_FORMATS)}")

    link = args.link or input("Paste the link: ").strip()
    spotify = is_spotify_link(link)
    if spotify and args.video:
        sys.exit("Spotify links can only be saved as audio.")
    try:
        if spotify:
            name, tracks = get_tracks(link, warn=lambda m: print(f"WARNING: {m}"))
            playlist = True
        else:
            name, tracks, playlist = get_media(link)
    except DownloaderError as e:
        sys.exit(str(e))
    if not tracks:
        sys.exit("Nothing to download was found.")

    out_dir = os.path.join(args.output, INVALID_CHARS.sub("_", name).strip(" .")) if playlist else args.output
    os.makedirs(out_dir, exist_ok=True)
    print(f"\n'{name}': {len(tracks)} items -> {os.path.abspath(out_dir)}\n")

    order = [args.search] + [s for s in SOURCES if s != args.search]
    failed: list[tuple] = []
    for i, track in enumerate(tracks, 1):
        label = f"[{i}/{len(tracks)}] {track.label}"
        try:
            if spotify:
                status = download_track(track, out_dir, fmt, quality, order)
            else:
                status = download_media(track, out_dir, kind, fmt, quality)
        except Exception as e:  # keep going if one item fails
            status = f"error: {_error_text(e)}"
        print(f"{label}: {status}")
        if not status.startswith(("ok", "skipped")):
            failed.append((track, status))

    print(f"\nDone. {len(tracks) - len(failed)}/{len(tracks)} downloaded.")
    path = save_failed(out_dir, failed)
    if path:
        print(f"Not downloaded ({len(failed)}):")
        print("  " + "\n  ".join(f"{t.copy_text}    [{why}]" for t, why in failed))
        print(f"This list was saved to {os.path.abspath(path)}")


if __name__ == "__main__":
    main()
