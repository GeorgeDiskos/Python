"""
Languages of the desktop UI. The English text is the key: tr("Save to") gives "Αποθήκευση" in Greek.

To add a language: add it to LANGUAGES and its translations to a dictionary like greek.TEXTS.
"""

import sys

from greek import TEXTS as GREEK

LANGUAGES = {"el": "Ελληνικά", "en": "English"}
_TEXTS = {"el": GREEK, "en": {}}
_current = "en"   # gui.py chooses another; the command line stays in English


def set_language(code: str) -> None:
    global _current
    _current = code if code in LANGUAGES else "en"


def language() -> str:
    return _current


def system_language() -> str:
    """The language of Windows if the app has it, else English."""
    if sys.platform == "win32":
        import ctypes

        if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x08:   # Greek
            return "el"
    return "en"


def tr(text: str, *args) -> str:
    """The text in the current language, with {0}, {1}... replaced by args."""
    text = _TEXTS[_current].get(text, text)
    return text.format(*args) if args else text


def trn(n: int, one: str, many: str, *args) -> str:
    """tr() of the text for one or for many; {0} is n, args follow."""
    return tr(one if n == 1 else many, n, *args)
