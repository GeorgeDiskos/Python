"""
The history of what was downloaded (shown by gui.py): one line of JSON per file, oldest first.

Only the records are kept and removed here; the downloaded files themselves are never touched.
"""

import json
import os
import threading
import time

from dowloader import CONFIG_DIR

PATH = os.path.join(CONFIG_DIR, "history.jsonl")
_lock = threading.Lock()   # downloads add records from their own thread


def add(path: str, kind: str) -> dict | None:
    """Record a file that was just downloaded; kind: 'audio', 'video' or 'file'. None if it isn't there."""
    path = os.path.abspath(path)
    try:
        entry = {"time": time.time(), "path": path, "kind": kind, "size": os.path.getsize(path)}
    except OSError:
        return None
    try:
        with _lock:
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            with open(PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:   # the download itself is fine, so this is no reason to call it failed
        pass
    return entry


def _read() -> list[dict]:
    entries = []
    try:
        with open(PATH, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                    entries.append({"time": float(e["time"]), "path": str(e["path"]), "kind": str(e["kind"]),
                                    "size": int(e["size"])})
                except (ValueError, KeyError, TypeError):   # a damaged line doesn't hide the others
                    continue
    except FileNotFoundError:
        pass
    return entries


def _write(entries: list[dict]) -> None:
    new = PATH + ".new"
    with open(new, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)
    os.replace(new, PATH)


def load() -> list[dict]:
    """Every record, newest first. Raises OSError if the file can't be read."""
    with _lock:
        return _read()[::-1]


def remove(entries: list[dict]) -> None:
    """Forget these records. Raises OSError if the change can't be saved."""
    gone = {(e["time"], e["path"]) for e in entries}
    with _lock:
        _write([e for e in _read() if (e["time"], e["path"]) not in gone])


def renamed(pairs: list[tuple[str, str]]) -> None:
    """Files of the history were renamed, (old path, new path): keep pointing to them."""
    key = lambda path: os.path.normcase(os.path.abspath(path))
    new = {key(a): os.path.abspath(b) for a, b in pairs}
    try:
        with _lock:
            entries = _read()
            if any(key(e["path"]) in new for e in entries):
                _write([{**e, "path": new.get(key(e["path"]), e["path"])} for e in entries])
    except OSError:   # the files were renamed all the same
        pass
