"""
Look of the desktop UI (gui.py): colors, rounded controls, thin scrollbars, dark title bar.

Soft greys and muted colors instead of pure black, white and bright green, so that it is easy on the eyes.
"""

import base64
import struct
import sys
import tkinter as tk
import zlib
from tkinter import ttk

from i18n import tr

BG = "#1b1c20"         # window
PANEL = "#23252b"      # tables, text fields
CONTROL = "#2e3139"    # buttons, table headings
HOVER = "#3a3e48"
BORDER = "#3a3e48"
SELECTED = "#343945"   # selected table row
FG = "#dfe1e6"
MUTED = "#9a9fab"
DISABLED = "#666b77"
GREEN = "#4fb783"
GREEN_HOVER = "#62c795"
GREEN_DIM = "#2a4538"
GREEN_TEXT = "#a5d3b9"  # finished rows: only a hint of green
ON_GREEN = "#10231a"    # text on a green button
RED = "#e08a8a"
YELLOW = "#dfbd80"
NOTICE = "#2f2b23"      # background of a warning
BLUE = "#7fadea"


def px(widget: tk.Misc, n: float) -> int:
    """n pixels of a 100 % screen, on this screen."""
    return round(n * float(widget.tk.call("tk", "scaling")) * 72 / 96)


def _rounded(root: tk.Misc, radius: int, fill: str, border: str = "", outside: str = BG,
             width: int = 0, height: int = 0) -> tk.PhotoImage:
    """
    A rounded box with smooth corners on the color outside. ttk fills a widget by repeating the
    middle of the image. No transparency and a wide middle: Tk draws anything else so slowly that
    the window freezes.
    """
    w, h = width or 2 * radius + 100, height or 2 * radius + 30
    rgb = lambda color: tuple(bytes.fromhex(color[1:]))
    inside, edge, around = rgb(fill), rgb(border or fill), rgb(outside)
    rows = bytearray()
    for y in range(h):
        rows.append(0)   # PNG: no filter on this line
        for x in range(w):
            # how far the middle of this pixel is inside the box
            dx = max(radius - x - .5, x + .5 - (w - radius), 0)
            dy = max(radius - y - .5, y + .5 - (h - radius), 0)
            if dx and dy:
                depth = radius - (dx * dx + dy * dy) ** .5
            else:
                depth = min(x, y, w - 1 - x, h - 1 - y) + .5
            alpha = min(max(depth + .5, 0), 1)
            mix = min(max(depth - .5, 0), 1) if border else 1   # 0 on the 1 px border, 1 inside
            rows += bytes(round((a * mix + b * (1 - mix)) * alpha + c * (1 - alpha))
                          for a, b, c in zip(inside, edge, around))
    chunk = lambda kind, data: (struct.pack(">I", len(data)) + kind + data +
                                struct.pack(">I", zlib.crc32(kind + data)))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
    return tk.PhotoImage(master=root, data=base64.b64encode(png))


def _dark_title_bar(window: tk.Misc) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        user32.GetParent.restype = ctypes.c_void_p
        hwnd = ctypes.c_void_p(user32.GetParent(ctypes.c_void_p(window.winfo_id())))
        r, g, b = bytes.fromhex(BG[1:])
        for attribute, value in ((20, 1), (35, r | g << 8 | b << 16)):   # dark mode; bar color (Windows 11)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(ctypes.c_int(value)), 4)
    except (OSError, AttributeError):   # older Windows: keeps the normal bar
        pass


def call_attention(window: tk.Misc) -> None:
    """Flash the taskbar button until the window is opened, if the user is in another program."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.UINT), ("window", wintypes.HWND), ("flags", wintypes.DWORD),
                        ("count", wintypes.UINT), ("timeout", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        pid = wintypes.DWORD()
        user32.GetForegroundWindow.restype = user32.GetParent.restype = ctypes.c_void_p
        user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(pid))
        if pid.value == ctypes.windll.kernel32.GetCurrentProcessId():
            return
        hwnd = user32.GetParent(ctypes.c_void_p(window.winfo_id()))
        user32.FlashWindowEx(ctypes.byref(Info(ctypes.sizeof(Info), hwnd, 3 | 12, 0, 0)))
    except (OSError, AttributeError):
        pass


def fix_text_fields(root: tk.Tk) -> None:
    """
    Ctrl+C / X / V / A with any keyboard language (Tk only knows the Latin letters, so they do nothing
    with a Greek keyboard), and a right-click menu.
    """
    events = {67: "<<Copy>>", 88: "<<Cut>>", 86: "<<Paste>>", 65: "<<SelectAll>>"}   # the keys C X V A of Windows

    def select_all(e: tk.Event) -> str:
        e.widget.selection_range(0, "end")
        e.widget.icursor("end")
        return "break"

    def control_key(e: tk.Event) -> None:
        # only reached when Tk didn't recognise the letter; Alt is down for AltGr characters
        if sys.platform == "win32" and not e.state & 0x20000 and e.keycode in events:
            e.widget.event_generate(events[e.keycode])

    def menu(e: tk.Event) -> None:
        field = e.widget
        if field.instate(["disabled"]):
            return
        field.focus_set()
        m = tk.Menu(field, tearoff=False, bg=PANEL, fg=FG, activebackground=HOVER, activeforeground=FG)
        selected = "normal" if field.selection_present() else "disabled"
        for text, event, state in ((tr("Cut"), "<<Cut>>", selected), (tr("Copy"), "<<Copy>>", selected),
                                   (tr("Paste"), "<<Paste>>", "normal"), (tr("Select all"), "<<SelectAll>>", "normal")):
            m.add_command(label=text, state=state, command=lambda event=event: field.event_generate(event))
        m.tk_popup(e.x_root, e.y_root)

    root.bind_class("TEntry", "<<SelectAll>>", select_all)
    root.bind_class("TEntry", "<Control-a>", select_all)
    root.bind_class("TEntry", "<Control-KeyPress>", control_key)
    root.bind_class("TEntry", "<Button-3>", menu)


def apply(root: tk.Tk) -> None:
    """Set up the ttk styles for the whole app."""
    root.configure(bg=BG)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10),
                bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, troughcolor=PANEL, focuscolor=BG,
                insertcolor=FG, selectbackground="#3f5f86", selectforeground=FG)

    images = root._theme_images = []   # Tk forgets images that nobody holds

    def box(radius: float, fill: str, border: str = "", **size) -> tk.PhotoImage:
        images.append(_rounded(root, px(root, radius), fill, border, **size))
        return images[-1]

    def element(name: str, radius: float, normal: tk.PhotoImage, *states, **options) -> None:
        s.element_create(name, "image", normal, *states,
                         **{"border": px(root, radius), "padding": 0, "sticky": "nswe",
                            "width": 2 * px(root, radius), "height": 2 * px(root, radius), **options})

    # Text
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Small.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    s.configure("Title.TLabel", font=("Segoe UI Semibold", 17))
    s.configure("Warn.TLabel", foreground=YELLOW)
    s.configure("Good.TLabel", foreground=GREEN)
    s.configure("Notice.TLabel", foreground=YELLOW, background=NOTICE, padding=(px(root, 12), px(root, 8)))

    # Buttons
    def button(style: str, content: str, normal: str, *states: tuple[str, str]) -> None:
        element(f"{style}.box", 6, box(6, normal), *((state, box(6, color)) for state, color in states))
        s.layout(style, [(f"{style}.box", {"sticky": "nswe", "children": [
            (f"{content}.padding", {"sticky": "nswe", "children": [(f"{content}.label", {"sticky": "nswe"})]})]})])
        s.configure(style, foreground=FG, background=BG, borderwidth=0, anchor="center",
                    padding=(px(root, 12), px(root, 6)))
        s.map(style, background=[], foreground=[("disabled", DISABLED)])

    button("TButton", "Button", CONTROL, ("disabled", PANEL), ("pressed", BORDER), ("active", HOVER))
    button("Accent.TButton", "Button", GREEN, ("disabled", GREEN_DIM), ("pressed", GREEN), ("active", GREEN_HOVER))
    s.configure("Accent.TButton", foreground=ON_GREEN, font=("Segoe UI Semibold", 10))
    s.map("Accent.TButton", foreground=[("disabled", "#7fa08f")])
    # Segmented choice (Spotify | YouTube | Other link): radio buttons drawn as buttons
    button("Seg.Toolbutton", "Toolbutton", CONTROL, ("disabled", PANEL), ("selected", GREEN), ("active", HOVER))
    s.map("Seg.Toolbutton", foreground=[("disabled", DISABLED), ("selected", ON_GREEN)])

    # Text fields and drop-down lists
    element("Round.field", 6, box(6, PANEL, BORDER), ("disabled", box(6, BG, CONTROL)),
            ("focus", box(6, PANEL, GREEN)), ("active", box(6, PANEL, DISABLED)), padding=px(root, 3))
    s.layout("TEntry", [("Round.field", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    s.configure("TEntry", padding=(px(root, 6), px(root, 4)))
    s.map("TEntry", foreground=[("disabled", DISABLED)])
    s.layout("TCombobox", [("Round.field", {"sticky": "nswe", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    s.configure("TCombobox", background=PANEL, arrowcolor=MUTED, arrowsize=px(root, 13), borderwidth=0, relief="flat",
                bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, padding=(px(root, 6), px(root, 3)),
                selectbackground=PANEL)
    s.map("TCombobox", foreground=[("disabled", DISABLED)], arrowcolor=[("disabled", DISABLED), ("active", FG)],
          background=[], fieldbackground=[("readonly", PANEL)])
    for option, value in (("background", PANEL), ("foreground", FG), ("selectBackground", HOVER),
                          ("selectForeground", FG), ("font", "{Segoe UI} 10"), ("borderWidth", 0),
                          ("highlightThickness", 0)):
        root.option_add(f"*TCombobox*Listbox.{option}", value)

    # Tables
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=px(root, 26),
                borderwidth=0)
    s.map("Treeview", background=[("selected", SELECTED)], foreground=[("selected", FG)])
    s.configure("Treeview.Heading", background=CONTROL, foreground=MUTED, borderwidth=0, relief="flat",
                font=("Segoe UI", 9), padding=(px(root, 4), px(root, 4)))
    s.map("Treeview.Heading", background=[("active", CONTROL)])

    # Thin scrollbar without arrows
    thin = px(root, 8)   # thickness of scrollbars and progress bars
    thumb = lambda color: box(4, color, outside=PANEL, width=thin)
    element("Thin.thumb", 4, thumb(HOVER), ("disabled", thumb(PANEL)), ("pressed", thumb(MUTED)),
            ("active", thumb(DISABLED)))
    s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Thin.thumb", {"expand": True, "sticky": "nswe"})]})])
    s.configure("Vertical.TScrollbar", troughcolor=PANEL, borderwidth=0, bordercolor=PANEL, lightcolor=PANEL,
                darkcolor=PANEL)

    # Progress bars
    element("Round.trough", 4, box(4, CONTROL, height=thin))
    for style, color in (("Horizontal.TProgressbar", GREEN), ("Item.Horizontal.TProgressbar", BLUE)):
        element(f"{style}.pbar", 4, box(4, color, height=thin))
        s.layout(style, [("Round.trough", {"sticky": "we", "children": [
            (f"{style}.pbar", {"side": "left", "sticky": "ns"})]})])
        s.configure(style, borderwidth=0, background=BG)

    s.configure("TSeparator", background=BORDER)

    # Plain radio / check boxes
    for name in ("Opt.TRadiobutton", "Opt.TCheckbutton"):
        s.configure(name, indicatorbackground=PANEL, indicatorforeground=GREEN, upperbordercolor=DISABLED,
                    lowerbordercolor=DISABLED, indicatorsize=px(root, 11))
        s.map(name, background=[("active", BG)], foreground=[("disabled", DISABLED)],
              indicatorbackground=[("selected", PANEL), ("active", CONTROL)])

    for cls in ("Tk", "Toplevel"):
        root.bind_class(cls, "<Map>", lambda e: _dark_title_bar(e.widget))
    root.bind("<Map>", lambda e: _dark_title_bar(root) if e.widget is root else None)
