"""
Updates yt-dlp, the program that does the downloads (used by gui.py). Sites change often, and then
downloads fail until yt-dlp is updated. The new version is used after the app is started again.
"""

import importlib
import importlib.metadata
import re
import subprocess
import sys

import requests

from i18n import tr

LATEST_URL = "https://pypi.org/pypi/yt-dlp/json"
PACKAGE = "yt-dlp[default]"   # with the parts that YouTube needs, which must fit its version


class UpdateError(Exception):
    """Why the update was not done, for the user."""


def installed() -> str:
    """The version on the disk; after an update it is newer than the one that is running."""
    importlib.invalidate_caches()
    try:
        return importlib.metadata.version("yt-dlp")
    except importlib.metadata.PackageNotFoundError:
        return ""


def complete() -> bool:
    """True if yt-dlp-ejs (needed for YouTube) is there in exactly the version that this yt-dlp asks for."""
    try:
        needs = importlib.metadata.requires("yt-dlp") or []
        wanted = next((m[1] for n in needs if (m := re.match(r"yt-dlp-ejs\s*==\s*([\w.]+)", n))), None)
        return wanted is None or _numbers(importlib.metadata.version("yt-dlp-ejs")) == _numbers(wanted)
    except importlib.metadata.PackageNotFoundError:
        return False


def _numbers(version: str) -> tuple[int, ...]:
    """'2026.01.05' -> (2026, 1, 5)"""
    return tuple(int(n) for n in re.findall(r"\d+", version))


def latest() -> str:
    try:
        r = requests.get(LATEST_URL, timeout=15)
        r.raise_for_status()
        return r.json()["info"]["version"]
    except (requests.RequestException, KeyError, ValueError) as e:
        raise UpdateError(tr("Could not check for a new version. Check your internet connection.")) from e


def update(log=lambda text: None) -> bool:
    """Install the newest yt-dlp. False if it was already installed. Raises UpdateError."""
    log(tr("Checking for a new version…"))
    new = latest()
    if _numbers(installed()) >= _numbers(new) and complete():
        return False
    log(tr("Installing version {0}…", new))
    command = [sys.executable, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--no-input", PACKAGE]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(tr("The update failed: {0}", e)) from e
    if done.returncode or _numbers(installed()) < _numbers(new):
        lines = [line for line in done.stderr.splitlines() if line.strip()]
        why = next((line for line in lines if line.startswith("ERROR")), lines[-1] if lines else "pip")
        raise UpdateError(tr("The update failed: {0}", why.removeprefix("ERROR: ")[:300]))
    return True
