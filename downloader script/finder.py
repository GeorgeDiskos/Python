"""
Finds the audio and video files of a web page that yt-dlp doesn't know (used by dowloader.py).

Looks at the players, links, scripts and embedded pages of the page and checks that what it found can
really be downloaded. It reads the page as the site sends it: files that appear only after pressing
Play or logging in, and copy-protected (DRM) streams, are not found.
"""

import html
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

import requests
import yt_dlp

from i18n import tr

AUDIO = ("mp3", "m4a", "aac", "ogg", "oga", "opus", "flac", "wav")
VIDEO = ("mp4", "webm", "mkv", "mov", "m4v", "ogv")
STREAMS = ("m3u8", "mpd")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/140.0.0.0 Safari/537.36"}
TIMEOUT = (6, 10)            # seconds to connect / between two pieces of the answer
MAX_PAGE = 6 * 1024 * 1024   # bytes read of a page
MAX_FOUND = 80               # links checked per page
MAX_FRAMES = 6               # embedded pages looked at

_EXT = "|".join(AUDIO + VIDEO + STREAMS)
# a link in quotes, in a script or in an attribute, that ends in a media extension (before ? or #)
_QUOTED = re.compile(rf"""["'`]([^"'`<>\s\\]{{1,1500}}?\.(?:{_EXT})(?:[?#][^"'`<>\s\\]*)?)["'`]""", re.I)
_BARE = re.compile(rf"""https?://[^"'`<>\s\\()]{{1,1500}}?\.(?:{_EXT})(?![\w.-])(?:[?#][^"'`<>\s\\()]*)?""", re.I)
_VAGUE = {"index", "master", "playlist", "manifest", "video", "audio", "file", "media", "stream", "source", "play"}


@dataclass
class Found:
    title: str
    url: str
    info: str           # e.g. 'Audio · mp3 · 3.2 MB'
    referer: str = ""   # the page it was found on; some sites want to see it


class _Page(HTMLParser):
    """Collects the title, the players and the embedded pages."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.og_title = "", ""
        self.media: list[tuple[str, str]] = []   # (link, 'Audio' / 'Video')
        self.frames: list[str] = []
        self.base = ""
        self._in_title, self._player = False, "Video"
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: (v or "").strip() for k, v in attrs}
        if tag == "title" and not self.title:
            self._in_title = True
        elif tag == "base":
            self.base = self.base or a.get("href", "")
        elif tag in ("audio", "video"):
            self._player = tag.capitalize()
        elif tag == "meta":
            name, value = (a.get("property") or a.get("name", "")).lower(), a.get("content", "")
            if name == "og:title":
                self.og_title = value
            elif name in ("og:audio", "og:audio:url", "og:audio:secure_url"):
                self.media.append((value, "Audio"))
            elif name in ("og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"):
                self.media.append((value, "Video"))
            elif name == "twitter:player":
                self.frames.append(value)
        if tag in ("audio", "video") or tag == "source" and "srcset" not in a:
            for key in ("src", "data-src"):
                if a.get(key):
                    self.media.append((a[key], self._player))
        elif tag in ("iframe", "embed"):
            self.frames += [a[key] for key in ("src", "data-src") if a.get(key)]

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


def _extension(url: str) -> str:
    name = urlsplit(url).path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _web_link(base: str, link: str) -> str:
    """The full http(s) address of a link of the page, '' for anything else (blob:, data:...)."""
    try:
        url = urljoin(base, link.strip())
        return url.split("#")[0] if urlsplit(url).scheme in ("http", "https") and urlsplit(url).hostname else ""
    except ValueError:
        return ""


def _load(session: requests.Session, url: str, referer: str = "") -> tuple[str, str]:
    """(final address, text) of a page; the text is '' if it isn't one."""
    with session.get(url, headers={"Referer": referer} if referer else {}, timeout=TIMEOUT, stream=True) as r:
        r.raise_for_status()
        if not re.search(r"html|xml|json|text/plain|javascript|mpegurl|octet-stream", r.headers.get("Content-Type", "text/html"), re.I):
            return r.url, ""
        data = bytearray()
        for part in r.iter_content(65536):
            data += part
            if len(data) > MAX_PAGE:
                break
        charset = r.encoding if "charset" in r.headers.get("Content-Type", "").lower() else "utf-8"
        try:
            return r.url, data.decode(charset or "utf-8", "replace")
        except LookupError:   # unknown charset name
            return r.url, data.decode("utf-8", "replace")


def _links(url: str, text: str) -> tuple[_Page, dict[str, str], list[str]]:
    """(page, {media link: 'Audio' / 'Video'}, embedded pages) of a page."""
    page = _Page(text)
    base = _web_link(url, page.base) or url
    found: dict[str, str] = {}
    for link, kind in page.media:
        full = _web_link(base, link)
        if full:
            found.setdefault(full, "Audio" if _extension(full) in AUDIO else kind)
    # links inside scripts are often written like https:\/\/site\u002Fsong.mp3?a=1\u0026b=2 or &amp;
    plain = re.sub(r"\\u00([0-7][0-9a-f])", lambda m: chr(int(m[1], 16)), text, flags=re.I).replace("\\/", "/")
    plain = html.unescape(plain)
    for link in _QUOTED.findall(plain) + _BARE.findall(plain):
        full = _web_link(base, link)
        if full:
            found.setdefault(full, "Audio" if _extension(full) in AUDIO else "Video")
    frames = [f for f in dict.fromkeys(_web_link(base, f) for f in page.frames) if f and f not in found]
    return page, found, frames


def _known_site(url: str) -> bool:
    """True if yt-dlp knows the site of this embedded player (YouTube, Vimeo, SoundCloud...)."""
    return any(ie.suitable(url) and ie.ie_key() != "Generic" for ie in yt_dlp.extractor.gen_extractor_classes())


def _is_live(session: requests.Session, url: str, text: str, referer: str) -> bool:
    if "#EXT-X-STREAM-INF" in text:   # a list of qualities: look at the first one
        lines = [line.strip() for line in text.splitlines()]
        first = next((line for line in lines if line and not line.startswith("#")), "")
        _, text = _load(session, urljoin(url, first), referer)
    return "#EXTINF" in text and "#EXT-X-ENDLIST" not in text


def _size(n: int) -> str:
    return f"{n / 1024 ** 2:.1f} MB" if n >= 1024 ** 2 else f"{max(n // 1024, 1)} KB"


def _check_file(session: requests.Session, url: str, kind: str, referer: str) -> Found | None:
    """The file if it is really there and really is audio or video."""
    ext = _extension(url)
    try:
        if ext == "m3u8":
            final, text = _load(session, url, referer)
            if "#EXTM3U" not in text or _is_live(session, final, text, referer):
                return None
            size = 0
        else:
            # asks only for the first bytes; the file isn't downloaded here
            with session.get(url, headers={"Referer": referer, "Range": "bytes=0-1"}, timeout=TIMEOUT,
                             stream=True) as r:
                mime = r.headers.get("Content-Type", "").lower()
                if r.status_code >= 400 or re.match(r"text/|image/|application/(json|javascript|xhtml)", mime):
                    if not (r.ok and ext == "mpd"):
                        return None
                if ext not in AUDIO + VIDEO + STREAMS:   # known only from the player's tag
                    m = re.match(r"(audio|video)/(?:x-)?([\w-]+)", mime)
                    if not m:
                        return None
                    kind, ext = m[1].capitalize(), {"mpeg": "mp3"}.get(m[2], m[2])
                total = r.headers.get("Content-Range", "").rsplit("/", 1)[-1] or r.headers.get("Content-Length", "")
                size = int(total) if total.isdigit() else 0
    except (requests.RequestException, ValueError):
        return None
    stem = unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]).rsplit(".", 1)[0].replace("_", " ").strip()
    parts = [tr(kind), tr("stream") if ext in STREAMS else ext] + ([_size(size)] if size else [])
    return Found("" if stem.lower() in _VAGUE else stem, url, " · ".join(parts), referer)


def _check_embed(url: str, referer: str) -> Found | None:
    """An embedded player of a site that yt-dlp knows."""
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "noplaylist": True, "socket_timeout": 10,
            "http_headers": {"Referer": referer}}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception:
        return None
    if not info or info.get("entries") is not None or info.get("is_live"):
        return None
    return Found(info.get("title") or "", info.get("webpage_url") or url,
                 tr("Embedded · {0}", info.get('extractor_key') or urlsplit(url).hostname), referer)


def find_media(url: str, log=print) -> tuple[str, list[Found]]:
    """
    (title of the page, the audio and video found on it). Every item has a title of its own.
    Raises requests.RequestException when the page can't be opened.
    """
    log(tr("Searching the page for audio and video…"))
    session = requests.Session()
    session.headers.update(HEADERS)
    url, text = _load(session, url)
    page, media, frames = _links(url, text)
    jobs = {link: (kind, url) for link, kind in media.items()}
    embeds = []
    for frame in frames[:MAX_FRAMES]:
        if _known_site(frame):
            embeds.append(frame)
            continue
        try:
            frame_url, frame_text = _load(session, frame, url)
        except requests.RequestException:
            continue
        _, inner, deeper = _links(frame_url, frame_text)
        for link, kind in inner.items():
            jobs.setdefault(link, (kind, frame_url))
        embeds += [f for f in deeper[:MAX_FRAMES] if _known_site(f)]

    embeds = list(dict.fromkeys(embeds))
    if jobs or embeds:
        log(tr("Checking {0} possible files…", len(jobs) + len(embeds)))
    with ThreadPoolExecutor(8) as pool:
        checks = [pool.submit(_check_embed, e, url) for e in embeds]
        checks += [pool.submit(_check_file, session, link, kind, ref) for link, (kind, ref) in list(jobs.items())[:MAX_FOUND]]
        found = [f for f in (c.result() for c in checks) if f]

    title = " ".join((page.og_title or page.title).split()) or urlsplit(url).hostname or "Page"
    used: dict[str, int] = {}
    for f in found:
        name = title if len(found) == 1 or not f.title else f.title
        n = used[name.lower()] = used.get(name.lower(), 0) + 1   # files with the same name would replace each other
        f.title = f"{name} ({n})" if n > 1 else name
    return title, found
