"""The colours, fonts and spacing of the window.

One place for all of it, so a page never picks a colour by hand.  The
palette is dark and quiet: the window is a control panel that is looked
at for a few seconds at a time, and a bright one is tiring at night,
which is when a power tool is usually opened.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

from .scale import init_scale as _init_scale
from .scale import px, scale

__all__ = ["COLORS", "FONT", "SPACE", "px", "init_scale", "scale", "apply_ttk_style"]

COLORS = {
    "bg": "#0f1116",
    "sidebar": "#14161d",
    "card": "#191c24",
    "card_alt": "#1e222c",
    "stroke": "#272c38",
    "stroke_soft": "#20242e",
    "input": "#141821",
    "text": "#e8ebf2",
    "sub": "#9aa3b5",
    "faint": "#6b7385",
    "accent": "#5b9dff",
    "accent_dim": "#2c4a7a",
    "accent_text": "#ffffff",
    "good": "#34c759",
    "warn": "#ff9f0a",
    "bad": "#ff453a",
    "hover": "#232834",
    "select": "#202839",
}


class _Fonts:
    """Font families, chosen from what the machine actually has."""

    def __init__(self) -> None:
        self.family = "Microsoft YaHei UI"
        self.mono = "Consolas"

    def bind(self, root: tk.Misc | None = None) -> None:
        try:
            families = set(tkfont.families(root))
        except Exception:  # noqa: BLE001 - a font list is decoration
            return
        for name in ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"):
            if name in families:
                self.family = name
                break
        for name in ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono"):
            if name in families:
                self.mono = name
                break

    def get(self, size: int = 10, weight: str = "normal") -> tuple[str, int, str]:
        return (self.family, size, weight)

    def small(self) -> tuple[str, int, str]:
        return (self.family, 9, "normal")

    def title(self) -> tuple[str, int, str]:
        return (self.family, 20, "bold")

    def heading(self) -> tuple[str, int, str]:
        return (self.family, 13, "bold")

    def body(self) -> tuple[str, int, str]:
        return (self.family, 10, "normal")

    def mono_body(self) -> tuple[str, int, str]:
        return (self.mono, 9, "normal")


FONT = _Fonts()

SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 18, "xl": 26}

#: 间距是按 100% 写下的，换算过一次之后就是当前缩放下的真实像素。
_SPACED = False


def init_scale(root: tk.Misc) -> float:
    """按屏幕 DPI 定下缩放，并把间距表一起换算。

    只能调一次：``SPACE`` 是原地改的，调两次就乘了两遍。窗口必须先声明
    DPI 感知（见 :mod:`winsleep.ui.dpi`），否则 Tk 报的永远是 96，这里就
    什么也不会变。
    """
    global _SPACED
    factor = _init_scale(root)
    if not _SPACED:
        _SPACED = True
        for key, value in list(SPACE.items()):
            SPACE[key] = px(value)
    return factor


def apply_ttk_style(root: tk.Misc) -> None:
    """Make the ttk widgets that are used look like the rest of the window.

    ``ttk`` cannot be themed everywhere - the drop-down list of a combo
    box is drawn by Windows itself - but the parts it can theme are
    worth theming, because the default light theme next to a dark window
    looks broken.
    """
    from tkinter import ttk

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        ".",
        background=COLORS["bg"],
        foreground=COLORS["text"],
        fieldbackground=COLORS["input"],
        bordercolor=COLORS["stroke"],
        lightcolor=COLORS["stroke"],
        darkcolor=COLORS["stroke"],
        troughcolor=COLORS["input"],
        focuscolor=COLORS["accent"],
        font=FONT.body(),
    )
    style.configure(
        "TCombobox",
        fieldbackground=COLORS["input"],
        background=COLORS["card_alt"],
        foreground=COLORS["text"],
        arrowcolor=COLORS["sub"],
        borderwidth=0,
        padding=px(6),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["input"])],
        foreground=[("readonly", COLORS["text"])],
        selectbackground=[("readonly", COLORS["input"])],
        selectforeground=[("readonly", COLORS["text"])],
        background=[("active", COLORS["hover"])],
    )
    style.configure(
        "Treeview",
        background=COLORS["card"],
        fieldbackground=COLORS["card"],
        foreground=COLORS["text"],
        borderwidth=0,
        rowheight=px(28),
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["accent_dim"])],
        foreground=[("selected", COLORS["text"])],
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["card_alt"],
        foreground=COLORS["sub"],
        borderwidth=0,
        font=FONT.small(),
        padding=(px(6), px(6)),
    )
    style.map("Treeview.Heading", background=[("active", COLORS["hover"])])
    style.configure(
        "Vertical.TScrollbar",
        background=COLORS["card_alt"],
        troughcolor=COLORS["bg"],
        bordercolor=COLORS["bg"],
        arrowcolor=COLORS["faint"],
        width=px(10),
    )
    style.map("Vertical.TScrollbar", background=[("active", COLORS["hover"])])
    style.configure("TSeparator", background=COLORS["stroke"])
