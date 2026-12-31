"""
Message boxes in the look and the language of the app. Same functions as tkinter.messagebox, whose
own boxes are always light and have buttons in the language of Windows.
"""

import tkinter as tk
from tkinter import ttk

from i18n import tr
from theme import BG, BLUE, RED, YELLOW, px


class _Box(tk.Toplevel):
    def __init__(self, parent: tk.Misc, title: str, message: str, sign: tuple[str, str], buttons: list[tuple]) -> None:
        """sign: (character, color); buttons: (text, what ask() returns), the main one first, the last one = closing."""
        super().__init__(parent)
        self.withdraw()   # shown when it is in place
        self.title(title)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(parent)
        self.result = self.closed = buttons[-1][1]

        f = ttk.Frame(self, padding=px(self, 20))
        f.pack(fill="both", expand=True)
        row = ttk.Frame(f)
        row.pack(fill="both", expand=True)
        ttk.Label(row, text=sign[0], foreground=sign[1], font=("Segoe UI Semibold", 24)).pack(
            side="left", anchor="n", padx=(0, px(self, 16)))
        ttk.Label(row, text=message, justify="left", wraplength=px(self, 460)).pack(side="left", anchor="w")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(px(self, 20), 0))
        for i, (text, value) in reversed(list(enumerate(buttons))):
            b = ttk.Button(bar, text=text, style="TButton" if i else "Accent.TButton",
                           command=lambda value=value: self._choose(value))
            b.pack(side="right", padx=(px(self, 8), 0))
            b.bind("<Return>", lambda _, value=value: self._choose(value))
            if not i:
                b.focus_set()
        self.bind("<Escape>", lambda _: self._choose(self.closed))
        self.protocol("WM_DELETE_WINDOW", lambda: self._choose(self.closed))

        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        x = min(max(x, 0), max(self.winfo_screenwidth() - self.winfo_reqwidth(), 0))
        self.geometry(f"+{x}+{max(y, 0)}")
        self.deiconify()

    def _choose(self, value) -> None:
        self.result = value
        self.destroy()

    def ask(self):
        """Wait for the answer; a window that was modal before is modal again after it."""
        before = self.grab_current()
        self.wait_visibility()
        self.grab_set()
        self.lift()
        self.wait_window()
        try:
            if before is not None and before.winfo_exists():
                before.grab_set()
        except tk.TclError:   # the app was closed meanwhile
            pass
        return self.result


def _show(title: str, message: str, sign: tuple[str, str], buttons: list[tuple], parent: tk.Misc | None):
    return _Box((parent or tk._get_default_root()).winfo_toplevel(), title, message, sign, buttons).ask()


def showinfo(title: str, message: str, parent: tk.Misc | None = None) -> None:
    _show(title, message, ("ⓘ", BLUE), [(tr("OK"), None)], parent)


def showwarning(title: str, message: str, parent: tk.Misc | None = None) -> None:
    _show(title, message, ("⚠", YELLOW), [(tr("OK"), None)], parent)


def showerror(title: str, message: str, parent: tk.Misc | None = None) -> None:
    _show(title, message, ("⨯", RED), [(tr("OK"), None)], parent)


def askyesno(title: str, message: str, parent: tk.Misc | None = None) -> bool:
    return _show(title, message, ("?", BLUE), [(tr("Yes"), True), (tr("No"), False)], parent)


def askyesnocancel(title: str, message: str, parent: tk.Misc | None = None) -> bool | None:
    """True, False, or None for Cancel."""
    return _show(title, message, ("?", BLUE), [(tr("Yes"), True), (tr("No"), False), (tr("Cancel"), None)], parent)
