"""
Puts downloaded songs in the order they were added (oldest first) and names them by title only:
"Queen - Bohemian Rhapsody.mp3" -> "001 - Bohemian Rhapsody.mp3".

Nothing is renamed until rename_all() is called with the result of plan().
"""

import os
import re
from dataclasses import dataclass

from dowloader import INVALID_CHARS, _simplify
from i18n import tr

AUDIO_EXTS = {".mp3", ".m4a", ".opus", ".flac", ".wav", ".ogg", ".aac", ".wma"}

DASH = re.compile(r"\s+[-–—]\s+")
NUMBER = re.compile(r"^\d{1,4}(?:\s+-\s+|\.\s+|\)\s*)")   # "001 - ", "1. ", "1) "
COPY_NUMBER = re.compile(r" \(\d+\)$")
# "(Official Video)", "[Lyrics]"... that YouTube titles carry
JUNK = re.compile(r"\s*[(\[](?:the\s+)?(?:official\b[^)\]]*|(?:with\s+)?lyrics?(?:\s+video)?|audio|video|"
                  r"music\s+video|visuali[sz]er|hd|hq|4k)[)\]]", re.I)
# What follows the dash in "Maniac - 2011 Remaster": part of the title, not "Artist - Title"
VERSION = re.compile(r"^(?:remaster|live (?:at|in|from|on)\b|feat\b|ft\b|pt\b|part \w+$|from [\"“'])|"
                     r"\b(?:remaster(?:ed)?(?: \d{4})?|version|edit|mix|remix|live|mono|stereo|acoustic|"
                     r"instrumental|demo)$", re.I)


@dataclass
class Song:
    path: str
    added: float   # when the file was added to the folder (seconds since 1970)
    title: str

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


def _safe(text: str) -> str:
    return INVALID_CHARS.sub("_", text).strip(" .")


def _read_tags(path: str) -> tuple[str, str]:
    """(title, artist) from the file's tags, '' for what is missing."""
    import mutagen

    try:
        tags = mutagen.File(path, easy=True)
    except Exception:   # damaged file: its name is used instead
        return "", ""

    def get(key: str) -> str:
        try:
            value = tags.get(key)
        except (AttributeError, KeyError, ValueError):
            return ""
        return ", ".join(str(v) for v in value).strip() if isinstance(value, list) else ""

    return get("title"), get("artist")


def song_title(stem: str, tag_title: str = "", tag_artist: str = "") -> str:
    """The song's title without the artist, from the tags or else from the file name."""
    title = JUNK.sub("", tag_title or NUMBER.sub("", stem)).strip() or stem
    parts = DASH.split(title, maxsplit=1)
    if len(parts) < 2 or not all(parts):
        return title
    before, after = parts
    artist, first = f" {_simplify(tag_artist)} ", f" {_simplify(before)} "
    if tag_artist and first.strip() and (first in artist or artist in first):
        return after                       # "Queen - Song" by Queen
    if VERSION.search(after) and not DASH.search(after):
        return title                       # "Maniac - 2011 Remaster"
    if tag_title and COPY_NUMBER.sub("", stem).endswith(f" - {_safe(title)}"):
        return title                       # file "Artist - A - B" with title "A - B": the dash is in the title
    return after


def scan(folders: list[str], subfolders: bool = True) -> list[Song]:
    """Every song in the folders, folder by folder, oldest first."""
    seen, songs = set(), []
    for root in folders:
        for folder, dirs, files in os.walk(root):
            dirs.sort(key=str.lower)
            if not subfolders:
                dirs.clear()
            key = os.path.normcase(os.path.abspath(folder))
            if key in seen:
                continue
            seen.add(key)
            found = []
            for name in files:
                stem, ext = os.path.splitext(name)
                if ext.lower() not in AUDIO_EXTS:
                    continue
                path = os.path.join(folder, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                # Creation time = when the file appeared in this folder; a copy keeps its old
                # modification time, so that one would be wrong.
                added = getattr(st, "st_birthtime", st.st_mtime)
                found.append((added, st.st_mtime, name.lower(), Song(path, added, song_title(stem, *_read_tags(path)))))
            songs += [f[-1] for f in sorted(found, key=lambda f: f[:-1])]
    return songs


def plan(songs: list[Song], numbers: bool = True) -> list[tuple[Song, str]]:
    """(song, new file name) for songs from scan(). Each folder is numbered from 1."""
    count: dict[str, int] = {}
    for s in songs:
        count[s.folder] = count.get(s.folder, 0) + 1
    # A name some other file has now is never reused, even if that file is about to be renamed:
    # Windows gives a file that takes over a just-freed name the creation date of the old one.
    taken = {folder: {n.lower() for n in os.listdir(folder)} for folder in count}
    position: dict[str, int] = {}
    result = []
    for s in songs:
        n = position[s.folder] = position.get(s.folder, 0) + 1
        ext = os.path.splitext(s.name)[1]
        base = _safe(s.title)[:150].strip(" .") or "Unknown"
        if numbers:
            base = f"{n:0{max(3, len(str(count[s.folder])))}d} - {base}"
        new, copy = base + ext, 2
        while new.lower() in taken[s.folder] and new.lower() != s.name.lower():
            new, copy = f"{base} ({copy}){ext}", copy + 1
        taken[s.folder].add(new.lower())
        result.append((s, new))
    return result


def rename_all(pairs: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], list[str]]:
    """Rename (old path, new path) pairs. Returns (the pairs that were renamed, error messages)."""
    done, errors = [], []
    for old, new in pairs:
        try:
            if os.path.exists(new) and not os.path.samefile(old, new):
                raise FileExistsError(0, tr("a file with the new name already exists"))
            os.rename(old, new)
            done.append((old, new))
        except OSError as e:
            errors.append(f"{os.path.basename(old)}: {e.strerror or e}")
    return done, errors
