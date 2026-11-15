"""
Ψάχνει βίντεο μέσα σε οποιαδήποτε σελίδα, όταν το yt-dlp δεν ξέρει το site.

Τρία βήματα (σταματάει στο πρώτο που βρίσκει κάτι):
  1. yt-dlp: αν το site υποστηρίζεται (YouTube, Facebook, ... ~1000 sites)
  2. Σάρωση HTML: links .m3u8/.mpd/.mp4 στον κώδικα, <video>, og:video, και iframes
     (ενσωματωμένοι players, μέχρι 2 επίπεδα μέσα)
  3. Browser: ανοίγει κρυφά τη σελίδα στον Edge (Playwright), πατάει play και
     καταγράφει ποια αρχεία βίντεο φορτώνει

ΔΕΝ παρακάμπτει DRM (Netflix, Disney+, Prime κτλ.) — αν βρει DRM, το λέει.
"""

import html
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

import yt_dlp

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0")

MEDIA_EXT = r"(?:m3u8|mpd|mp4|webm|mkv|mov|m4v)"
MEDIA_RE = re.compile(
    r"""(?:https?:)?//[^\s"'<>\\(){}]+?\.""" + MEDIA_EXT + r"""(?:\?[^\s"'<>\\(){}]*)?""", re.I)
IFRAME_RE = re.compile(r"""<iframe[^>]+?src\s*=\s*["']([^"']+)""", re.I)
TAG_SRC_RE = re.compile(r"""<(?:video|source)[^>]+?src\s*=\s*["']([^"']+)""", re.I)
OG_RE = re.compile(r"""<meta[^>]+?property\s*=\s*["']og:video(?::secure_url|:url)?["'][^>]+?"""
                   r"""content\s*=\s*["']([^"']+)""", re.I)
# Συνηθισμένα ονόματα διαφημίσεων/tracking που δεν μας ενδιαφέρουν
AD_RE = re.compile(r"doubleclick|googlesyndication|/ads?/|adserver|preroll|vast|imasdk", re.I)
DRM_RE = re.compile(r"\bdrm\b|widevine|playready|fairplay", re.I)


# Πλατφόρμες που κλειδώνουν όλο το περιεχόμενο με DRM -> απάντηση αμέσως, χωρίς ψάξιμο
DRM_SITES = re.compile(
    r"(^|\.)(netflix|disneyplus|primevideo|hbomax|max|hulu|spotify|tv\.apple|paramountplus|"
    r"peacocktv|dazn|skyshowtime|crunchyroll|mubi|cosmotetv|vodafone\.tv|novacinema|"
    r"amazon)\.", re.I)


class DRMProtected(Exception):
    """Το βίντεο έχει DRM: δεν γίνεται να κατέβει."""


class _Silent:
    """Logger για το yt-dlp που δεν τυπώνει τίποτα (τα λάθη τα χειριζόμαστε εμείς)."""

    def debug(self, msg):
        pass

    info = warning = error = debug


@dataclass
class Found:
    url: str                 # τι θα δοθεί στο yt-dlp
    label: str               # τι βλέπει ο χρήστης
    referer: str = ""        # πολλοί players θέλουν Referer, αλλιώς δίνουν 403
    how: str = "yt-dlp"      # yt-dlp / σελίδα / iframe / browser
    headers: dict = field(default_factory=dict)
    title: str = ""          # όνομα αρχείου (ο τίτλος της σελίδας), για σκέτα streams

    def http_headers(self) -> dict:
        h = {"User-Agent": UA, **self.headers}
        if self.referer:
            h["Referer"] = self.referer
            p = urllib.parse.urlsplit(self.referer)
            h.setdefault("Origin", f"{p.scheme}://{p.netloc}")
        return h


# ---------- 1. yt-dlp ----------
def _is_generic(url: str) -> bool:
    """True αν το yt-dlp δεν έχει ειδικό extractor για αυτό το link."""
    for ie in yt_dlp.extractor.gen_extractor_classes():
        if ie.suitable(url) and ie.ie_key() != "Generic":
            return False
    return True


def try_ytdlp(url: str, browser: str | None = None, referer: str = "") -> Found | None:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "logger": _Silent(),
            "extract_flat": "in_playlist", "noplaylist": True,
            "http_headers": {"User-Agent": UA, **({"Referer": referer} if referer else {})}}
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        if DRM_RE.search(str(e)):
            raise DRMProtected(str(e)) from None
        return None
    if not info:
        return None
    title = info.get("title") or url
    dur = info.get("duration")
    extra = f" ({int(dur // 60)}:{int(dur % 60):02d})" if dur else ""
    return Found(url, f"{title}{extra}", referer=referer, how="yt-dlp")


# ---------- 2. Σάρωση HTML ----------
def fetch_html(url: str, referer: str = "", timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "el,en;q=0.8", **({"Referer": referer} if referer else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if "text/html" not in (r.headers.get("Content-Type") or "text/html"):
            return ""
        return r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


def is_media_url(url: str) -> bool:
    """True αν το ΑΡΧΕΙΟ (όχι το ?query) είναι βίντεο/stream, π.χ. .../index.m3u8?token=..."""
    return bool(re.search(r"\." + MEDIA_EXT + r"$", urllib.parse.urlsplit(url).path, re.I))


def _abs(base: str, link: str) -> str:
    link = html.unescape(link.strip()).replace("\\/", "/")
    return urllib.parse.urljoin(base, link)


def _label(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    name = p.path.rsplit("/", 1)[-1] or p.path
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else "?"
    kind = {"m3u8": "stream HLS", "mpd": "stream DASH"}.get(kind, kind)
    return f"{p.netloc} · {name[:60]}  [{kind}]"


def scan_page(url: str, depth: int = 2, referer: str = "", seen: set | None = None,
              log=print) -> list[Found]:
    seen = seen if seen is not None else set()
    if url in seen or depth < 0:
        return []
    seen.add(url)
    try:
        page = fetch_html(url, referer)
    except Exception as e:  # noqa: BLE001
        log(f"   (δεν άνοιξε η σελίδα {urllib.parse.urlsplit(url).netloc}: {e})")
        return []
    text = page.replace("\\/", "/")  # links μέσα σε JavaScript: https:\/\/...
    found: list[Found] = []

    for m in [*MEDIA_RE.findall(text), *TAG_SRC_RE.findall(page), *OG_RE.findall(page)]:
        link = _abs(url, m)
        if link.startswith("http") and not AD_RE.search(link) and is_media_url(link):
            found.append(Found(link, _label(link), referer=url, how="σελίδα"))

    for src in IFRAME_RE.findall(page):
        link = _abs(url, src)
        if not link.startswith("http") or AD_RE.search(link):
            continue
        if not _is_generic(link):  # π.χ. ενσωματωμένο YouTube/Vimeo/Dailymotion
            f = try_ytdlp(link, referer=url)
            if f:
                f.how = "iframe"
                found.append(f)
            continue
        log(f"   ψάχνω μέσα στον player: {urllib.parse.urlsplit(link).netloc}")
        found += scan_page(link, depth - 1, referer=url, seen=seen, log=log)
    return found


# ---------- 3. Browser (Playwright + Edge) ----------
def browser_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def sniff_with_browser(url: str, wait: float = 15, log=print) -> list[Found]:
    """Ανοίγει τη σελίδα κρυφά στον Edge και καταγράφει τα αρχεία βίντεο που φορτώνει."""
    from playwright.sync_api import sync_playwright

    hits: dict[str, Found] = {}
    embeds: list[str] = []  # players γνωστών sites (YouTube, Vimeo...) μέσα στη σελίδα
    drm = False

    def collect_frames_and_dom():
        for fr in page.frames:
            u = fr.url or ""
            if u.startswith("http") and u != url and u not in embeds and not _is_generic(u):
                embeds.append(u)
            try:  # links που έβαλε η JavaScript στη σελίδα (δεν υπάρχουν στο αρχικό HTML)
                dom = fr.content().replace("\\/", "/")
            except Exception:  # noqa: BLE001
                continue
            for m in MEDIA_RE.findall(dom):
                link = _abs(u or url, m)
                key = link.split("?")[0]
                if (link.startswith("http") and not AD_RE.search(link) and key not in hits
                        and is_media_url(link)):
                    hits[key] = Found(link, _label(link), referer=u or url, how="browser")

    def on_response(resp):
        nonlocal drm
        u = resp.url
        ctype = (resp.headers.get("content-type") or "").lower()
        if "widevine" in u.lower() or ("license" in u.lower() and "drm" in u.lower()):
            drm = True
        is_media = (is_media_url(u)
                    or "mpegurl" in ctype or "dash+xml" in ctype or ctype.startswith("video/"))
        if not is_media or AD_RE.search(u) or re.search(r"\.(ts|m4s)(\?|$)", u, re.I):
            return  # αγνοούμε διαφημίσεις και μεμονωμένα κομμάτια (segments) του stream
        key = u.split("?")[0]
        if key not in hits:
            frame_url = resp.request.frame.url if resp.request.frame else url
            hits[key] = Found(u, _label(u), referer=frame_url or url, how="browser",
                              headers={k: v for k, v in resp.request.headers.items()
                                       if k.lower() in ("authorization", "x-requested-with")})

    with sync_playwright() as p:
        try:
            br = p.chromium.launch(channel="msedge", headless=True)
        except Exception:  # noqa: BLE001
            br = p.chromium.launch(headless=True)  # αν δεν υπάρχει Edge, ο Chromium του Playwright
        ctx = br.new_context(user_agent=UA, locale="el-GR")
        page = ctx.new_page()
        page.on("response", on_response)
        # Τα popup διαφημίσεων κλείνουν αμέσως
        ctx.on("page", lambda pg: pg.close() if pg != page else None)
        log("   ανοίγω τη σελίδα σε κρυφό browser...")
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:  # noqa: BLE001
            log(f"   (η σελίδα άργησε: {e.__class__.__name__}, συνεχίζω)")
        # Πατάμε play: σε <video>, σε συνηθισμένα κουμπιά, και στο κέντρο της σελίδας/του iframe
        for _ in range(3):
            page.wait_for_timeout(wait * 1000 / 3)
            collect_frames_and_dom()
            if hits or embeds:
                break
            try:
                for fr in page.frames:
                    fr.evaluate("""() => { document.querySelectorAll('video').forEach(v => {
                        v.muted = true; v.play && v.play().catch(()=>{}); }); }""")
                    for sel in ("button[aria-label*=play i]", ".vjs-big-play-button",
                                ".jw-icon-display", ".plyr__control--overlaid", "[class*=play]"):
                        el = fr.query_selector(sel)
                        if el and el.is_visible():
                            el.click(timeout=2000)
                            break
                vp = page.viewport_size or {"width": 1280, "height": 720}
                page.mouse.click(vp["width"] / 2, vp["height"] / 2)
            except Exception:  # noqa: BLE001
                pass
        br.close()

    found = list(hits.values())
    for e in embeds:
        f = try_ytdlp(e, referer=url)
        if f:
            f.how = "iframe"
            found.append(f)
    if drm and not found:
        raise DRMProtected("Ο player ζήτησε άδεια DRM")
    return found


# ---------- Όλα μαζί ----------
def find_videos(url: str, browser: str | None = None, use_browser: bool = True,
                log=print) -> list[Found]:
    """Επιστρέφει λίστα με βίντεο που βρέθηκαν (κενή αν δεν βρέθηκε τίποτα).
    Πετάει DRMProtected αν το βίντεο έχει DRM."""
    host = urllib.parse.urlsplit(url).netloc.lower()
    if DRM_SITES.search(host):
        raise DRMProtected(f"Το {host} προστατεύει τα βίντεό του με DRM")
    log("1/3 Δοκιμάζω αν το site υποστηρίζεται κατευθείαν...")
    f = try_ytdlp(url, browser)  # και για άγνωστα sites: ο "generic" του yt-dlp πιάνει αρκετά
    if f:
        log("   ✓ υποστηρίζεται")
        return [f]

    log("2/3 Ψάχνω βίντεο μέσα στη σελίδα...")
    found = _dedupe(scan_page(url, log=log))

    if not found and use_browser and browser_available():
        log("3/3 Ανοίγω τη σελίδα σε browser για να δω τι βίντεο φορτώνει...")
        try:
            found = _dedupe(sniff_with_browser(url, log=log))
        except DRMProtected:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"   (ο browser απέτυχε: {e})")

    title = page_title(url)
    for i, f in enumerate(found):
        if f.how != "iframe" and not f.title:
            f.title = title if len(found) == 1 else f"{title} ({i + 1})"
    return found


def page_title(url: str) -> str:
    try:
        m = re.search(r"<title[^>]*>(.*?)</title>", fetch_html(url), re.I | re.S)
        if m:
            return re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:120]
    except Exception:  # noqa: BLE001
        pass
    return urllib.parse.urlsplit(url).netloc or "video"


def _dedupe(items: list[Found]) -> list[Found]:
    out, seen = [], set()
    # Πρώτα τα streams (m3u8/mpd), μετά τα αρχεία
    items = sorted(items, key=lambda f: 0 if re.search(r"\.(m3u8|mpd)", f.url, re.I) else 1)
    for f in items:
        key = f.url.split("?")[0]
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out
