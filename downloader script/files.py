"""
Finds the files to download of a link: programs, archives, documents... (used by dowloader.py).

The link can be the file itself, a GitHub project (the files of its latest release) or a web page
with links to files. Nothing is downloaded or run here: only the first bytes of each file are asked
for, to see that it is really there, what it is called and how big it is.
"""

import mimetypes
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.message import Message
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

import requests

import finder
from finder import _extension
from i18n import tr

PROGRAMS = ("exe", "msi", "msix", "msixbundle", "appx", "appxbundle", "apk", "xapk", "dmg", "pkg", "deb", "rpm",
            "appimage", "flatpakref", "jar", "xpi", "crx", "vsix", "zip", "rar", "7z", "tar", "gz", "tgz", "xz",
            "txz", "bz2", "zst", "cab", "iso", "img", "bin", "torrent")
DOCUMENTS = ("pdf", "epub", "mobi", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp", "rtf", "csv",
             "ttf", "otf", "psd", "srt")
MEDIA = finder.AUDIO + finder.VIDEO
EXTENSIONS = set(PROGRAMS + DOCUMENTS + MEDIA)
MAX_WORDS = 15     # links that only say "download", checked per page
MAX_DEEPER = 3     # "download" pages opened when the first page has no files itself

_QUOTED = re.compile(rf"""["']([^"'<>\s\\]{{1,1500}}?\.(?:{"|".join(PROGRAMS)})(?:\?[^"'<>\s\\]*)?)["']""", re.I)
_DOWNLOAD = re.compile(r"download|λήψη|κατ[εέ]β[αά]σ", re.I)
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)   # names Windows doesn't allow


@dataclass
class File:
    name: str           # safe to save with, e.g. 'setup.exe'
    url: str
    info: str           # e.g. 'exe · 32.1 MB'
    referer: str = ""


class _Anchors(HTMLParser):
    """Collects the links of a page."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.base, self.refresh = "", "", ""
        self.links: list[list] = []   # [address, text, has a download attribute?]
        self._in_title = self._in_link = False
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: (v or "").strip() for k, v in attrs}
        if tag == "title" and not self.title:
            self._in_title = True
        elif tag == "base":
            self.base = self.base or a.get("href", "")
        elif tag == "a":
            self._in_link = bool(a.get("href"))
            if self._in_link:
                text = f"{a.get('title', '')} {a.get('aria-label', '')} "
                self.links.append([a["href"], text, "download" in a])
        elif tag == "meta" and a.get("http-equiv", "").lower() == "refresh":   # "Your download starts in 5 seconds"
            m = re.search(r"url\s*=\s*['\"]?([^'\"]+)", a.get("content", ""), re.I)
            self.refresh = m[1].strip() if m else ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "a":
            self._in_link = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._in_link:
            self.links[-1][1] += data


def safe_name(name: str) -> str:
    """A file name that Windows accepts and that can't point to another folder; keeps the extension."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]', "_", name).strip(" .")
    stem, dot, ext = name.rpartition(".")
    if dot and len(ext) <= 12:
        name = f"{stem[:140].rstrip(' .')}.{ext}"
    else:
        name = name[:150].rstrip(" .")
    return f"_{name}" if _RESERVED.match(name) else name


def is_page(r: requests.Response) -> bool:
    """True if the answer is a web page and not a file."""
    if r.headers.get("Content-Disposition", "").lower().lstrip().startswith("attachment"):
        return False
    mime = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
    return mime in ("text/html", "application/xhtml+xml") or not mime and _extension(r.url) not in EXTENSIONS


def _name(r: requests.Response, url: str) -> str:
    """The name of the file, as the site gives it or from its address."""
    header = r.headers.get("Content-Disposition", "")
    try:
        header = header.encode("latin-1").decode("utf-8")   # many sites send the name as plain UTF-8
    except UnicodeError:
        pass
    message = Message()
    message["Content-Disposition"] = header.replace("\r", "").replace("\n", "")
    name = message.get_filename() or ""
    if not name:   # the address after the redirects, or the link itself if that one has an extension
        names = [unquote(urlsplit(u).path.rstrip("/").rsplit("/", 1)[-1]) for u in (r.url, url)]
        name = next((n for n in names if n.rpartition(".")[2].lower() in EXTENSIONS), names[0])
    name = safe_name(name) or safe_name(urlsplit(url).hostname or "") or "download"
    mime = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if not re.search(r"\.(?=\w*[a-z])[a-z0-9]{1,12}$", name, re.I) and mime != "application/octet-stream":
        name += mimetypes.guess_extension(mime) or ""
    return name


def _info(name: str, size: int) -> str:
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    return " · ".join(([ext] if ext else []) + ([finder._size(size)] if size else []))


def _file(r: requests.Response, url: str, referer: str = "") -> File:
    size = r.headers.get("Content-Range", "").rpartition("/")[2] if r.status_code == 206 \
        else r.headers.get("Content-Length", "")
    name = _name(r, url)
    return File(name, url, _info(name, int(size) if size.isdigit() else 0), referer)


def check(session: requests.Session, url: str, referer: str = "", follow: bool = True) -> File | None:
    """
    The file behind a link, or None if it isn't there or is a web page. (follow: a page that says
    "your download starts in 5 seconds" is followed to its file.)
    """
    headers = {"Range": "bytes=0-1", "Accept-Encoding": "identity", **({"Referer": referer} if referer else {})}
    try:
        with session.get(url, headers=headers, timeout=finder.TIMEOUT, stream=True) as r:
            if r.status_code >= 400:
                return None
            if not is_page(r):
                return _file(r, url, referer)
        if not follow or _extension(url) not in EXTENSIONS:
            return None
        page_url, text = finder._load(session, url, referer)
        target = _Anchors(text).refresh
        target = target and finder._web_link(page_url, target)
        return check(session, target, page_url, follow=False) if target else None
    except (requests.RequestException, ValueError):
        return None


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(finder.HEADERS)
    return session


def program(url: str) -> File | None:
    """The file of a link that is clearly not audio or video (setup.exe, photos.zip...), else None."""
    return check(new_session(), url) if _extension(url) in PROGRAMS + DOCUMENTS else None


def _direct_address(url: str) -> str:
    """The address of the file itself for sites that show a page in front of it."""
    parts = urlsplit(url)
    host, query = (parts.hostname or "").removeprefix("www."), parse_qs(parts.query)
    if host == "drive.google.com":
        m = re.match(r"/file/d/([\w-]+)", parts.path)
        file_id = m[1] if m else query.get("id", [""])[0] if parts.path in ("/open", "/uc") else ""
        if file_id:
            return "https://drive.usercontent.google.com/download?" + urlencode(
                {"id": file_id, "export": "download", "confirm": "t"})
    if host == "dropbox.com" and re.match(r"/(s|scl/fi)/", parts.path):
        query["dl"] = ["1"]
        return parts._replace(query=urlencode(query, doseq=True)).geturl()
    if host == "github.com":
        return re.sub(r"^(https?://[^/]+/[^/]+/[^/]+)/blob/", r"\1/raw/", url)
    return url


def _github(session: requests.Session, url: str) -> tuple[str, list[File]] | None:
    """The files of a release of a GitHub project, or its source code if it has none. None: another link."""
    parts = urlsplit(url)
    m = re.fullmatch(r"/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/releases(?:/latest|/tag/([^/]+))?)?/?", parts.path)
    if (parts.hostname or "").removeprefix("www.") != "github.com" or not m:
        return None
    owner, repo, tag = m.groups()
    api = f"https://api.github.com/repos/{owner}/{repo}/releases/" + (f"tags/{tag}" if tag else "latest")
    r = session.get(api, timeout=finder.TIMEOUT)
    if r.status_code == 404:   # no releases, or not a project at all (github.com/features/...)
        release = {}
    else:
        r.raise_for_status()
        release = r.json()
    files = []
    for asset in release.get("assets") or []:
        name = safe_name(asset["name"]) or "download"
        files.append(File(name, asset["browser_download_url"], _info(name, asset.get("size") or 0)))
    if not files:
        ref = f"refs/tags/{release['tag_name']}" if release.get("tag_name") else "HEAD"
        source = check(session, f"https://github.com/{owner}/{repo}/archive/{ref}.zip")
        if not source:
            return None
        source.info = tr("Source code · {0}", source.info)
        files.append(source)
    return f"{repo} {release.get('tag_name') or ''}".strip(), files


def _scan(session: requests.Session, url: str, text: str) -> tuple[_Anchors, list[File], list[str]]:
    """(page, its files, its links that say "download" but lead to another page)."""
    page = _Anchors(text)
    base = finder._web_link(url, page.base) or url
    sure, maybe = {}, {}   # used as ordered sets
    for link, label, attribute in page.links:
        full = finder._web_link(base, link)
        if not full or full == url:
            continue
        if attribute or _extension(full) in EXTENSIONS:
            sure[full] = True
        elif _DOWNLOAD.search(label) or _DOWNLOAD.search(urlsplit(full).path):
            maybe[full] = True
    if page.refresh:
        maybe = {finder._web_link(base, page.refresh): True, **maybe}
    for link in _QUOTED.findall(text.replace("\\/", "/")):   # links inside scripts
        sure[finder._web_link(base, link)] = True
    words = [u for u in maybe if u and u not in sure][:MAX_WORDS]
    links = [u for u in sure if u][:finder.MAX_FOUND] + words
    with ThreadPoolExecutor(8) as pool:
        checked = dict(zip(links, pool.map(lambda u: check(session, u, url), links)))
    return page, [f for f in checked.values() if f], [u for u in words if not checked[u]]


def find_files(url: str, log=print) -> tuple[str, list[File]]:
    """
    (name of the link, its files). Files of the same name get different ones.
    Raises requests.RequestException when the link can't be opened.
    """
    session = new_session()
    url = _direct_address(url)
    release = _github(session, url)
    if release:
        return release
    with session.get(url, headers={"Accept-Encoding": "identity"}, timeout=finder.TIMEOUT, stream=True) as r:
        r.raise_for_status()
        if not is_page(r):
            file = _file(r, url)
            return file.name, [file]

    log(tr("Searching the page for files…"))
    url, text = finder._load(session, url)
    page, found, deeper = _scan(session, url, text)
    if not found:   # the files are often one click further: "Download" -> a page with the files
        host = urlsplit(url).hostname
        for link in [u for u in deeper if urlsplit(u).hostname == host][:MAX_DEEPER]:
            try:
                _, found, _ = _scan(session, *finder._load(session, link, url))
            except requests.RequestException:
                continue
            if found:
                break

    same: dict[tuple, File] = {}
    for f in found:   # the same file is often linked twice, from different servers
        same.setdefault((f.name.lower(), f.info) if "·" in f.info else (f.url,), f)
    used: dict[str, int] = {}
    for f in same.values():
        n = used[f.name.lower()] = used.get(f.name.lower(), 0) + 1
        if n > 1:
            f.name = numbered(f.name, n)
    return " ".join(page.title.split()) or urlsplit(url).hostname or "Page", list(same.values())


def numbered(name: str, n: int) -> str:
    """'setup.exe', 2 -> 'setup (2).exe'"""
    stem, dot, ext = name.rpartition(".")
    return f"{stem} ({n}).{ext}" if dot else f"{name} ({n})"
