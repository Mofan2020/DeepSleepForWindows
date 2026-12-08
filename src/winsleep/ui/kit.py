"""The small set of widgets the pages are built from.

Tk's own widgets are used rather than a theme package: the program
ships as one executable with no installer, so every extra dependency is
another thing that has to be inside the bundle.  What is added here is
only what Tk lacks - a card with a border, a switch, a scroll area that
scrolls with the wheel, a bar - and each one is a dozen lines.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Iterable
from tkinter import ttk
from typing import Any

from .theme import COLORS, FONT, SPACE, px

__all__ = [
    "Card",
    "ScrollArea",
    "Switch",
    "Button",
    "Meter",
    "Sparkline",
    "Badge",
    "label",
    "heading",
    "sub",
    "entry",
    "combo",
    "table",
    "divider",
    "toast",
    "tip",
]


def label(
    parent: tk.Misc,
    text: str,
    *,
    tone: str = "text",
    size: int = 10,
    weight: str = "normal",
    wrap: int = 0,
    mono: bool = False,
    **kwargs: Any,
) -> tk.Label:
    font = FONT.mono_body() if mono else (FONT.family, size, weight)
    widget = tk.Label(
        parent,
        text=text,
        font=font,
        fg=COLORS.get(tone, tone),
        bg=parent.cget("bg") if "bg" in parent.keys() else COLORS["bg"],
        anchor="w",
        justify="left",
        wraplength=px(wrap) if wrap else 0,
        **kwargs,
    )
    return widget


def heading(parent: tk.Misc, text: str) -> tk.Label:
    return label(parent, text, size=13, weight="bold")


def sub(parent: tk.Misc, text: str, *, wrap: int = 0, tone: str = "sub") -> tk.Label:
    return label(parent, text, tone=tone, size=9, wrap=wrap)


def divider(parent: tk.Misc) -> tk.Frame:
    line = tk.Frame(parent, bg=COLORS["stroke_soft"], height=px(1))
    line.pack(fill="x", pady=SPACE["sm"])
    return line


def entry(parent: tk.Misc, value: str = "", width: int = 20) -> tk.Entry:
    widget = tk.Entry(
        parent,
        width=width,
        bg=COLORS["input"],
        fg=COLORS["text"],
        insertbackground=COLORS["text"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=COLORS["stroke"],
        highlightcolor=COLORS["accent"],
        font=FONT.body(),
    )
    if value:
        widget.insert(0, value)
    return widget


def combo(
    parent: tk.Misc,
    values: list[str],
    value: str = "",
    width: int = 20,
    command: Callable[[str], None] | None = None,
) -> ttk.Combobox:
    widget = ttk.Combobox(
        parent,
        values=values,
        width=width,
        state="readonly",
        font=FONT.body(),
    )
    if value and value in values:
        widget.set(value)
    elif values:
        widget.current(0)
    if command is not None:
        widget.bind("<<ComboboxSelected>>", lambda _event: command(widget.get()))
    return widget


def table(
    parent: tk.Misc,
    columns: list[tuple[str, str, int]],
    height: int = 6,
) -> ttk.Treeview:
    """A read-mostly table.  Columns are ``(key, heading, width)``."""
    frame = tk.Frame(parent, bg=COLORS["card"])
    tree = ttk.Treeview(
        frame,
        columns=[key for key, _, _ in columns],
        show="headings",
        height=height,
    )
    for key, title, width in columns:
        tree.heading(key, text=title)
        tree.column(key, width=px(width), anchor="w", stretch=True)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    tree._frame = frame  # type: ignore[attr-defined]
    return tree


def tip(parent: tk.Misc, text: str, *, wrap: int = 620) -> tk.Label:
    """A paragraph of explanation, quieter than the body text."""
    widget = label(parent, text, tone="sub", size=9, wrap=wrap)
    return widget


class Card(tk.Frame):
    """A panel with a title, a subtitle and a body to put things in."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str = "",
        subtitle: str = "",
        *,
        padding: int | None = None,
    ) -> None:
        padding = SPACE["lg"] if padding is None else px(padding)
        super().__init__(
            parent,
            bg=COLORS["card"],
            highlightthickness=1,
            highlightbackground=COLORS["stroke"],
        )
        self.inner = tk.Frame(self, bg=COLORS["card"])
        self.inner.pack(fill="both", expand=True, padx=padding, pady=padding)
        if title:
            heading(self.inner, title).pack(anchor="w")
        if subtitle:
            sub(self.inner, subtitle, wrap=760).pack(anchor="w", pady=(2, 0))
        self.body = tk.Frame(self.inner, bg=COLORS["card"])
        self.body.pack(fill="both", expand=True, pady=(SPACE["md"] if title or subtitle else 0, 0))


class ScrollArea(tk.Frame):
    """A frame that scrolls, because the window is smaller than the pages."""

    def __init__(self, parent: tk.Misc, *, bg: str = COLORS["bg"]) -> None:
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.body = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")

        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_body(self, _event: tk.Event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event: tk.Event) -> None:
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event: tk.Event) -> None:
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event: tk.Event) -> None:
        try:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")
        except tk.TclError:
            pass

    def to_top(self) -> None:
        self.canvas.yview_moveto(0.0)


class Switch(tk.Canvas):
    """An on/off control that looks like a switch rather than a checkbox."""

    WIDTH = 46
    HEIGHT = 26

    def __init__(
        self,
        parent: tk.Misc,
        value: bool = False,
        command: Callable[[bool], None] | None = None,
    ) -> None:
        bg = parent.cget("bg") if "bg" in parent.keys() else COLORS["card"]
        # 画布尺寸是物理像素，跟着屏幕缩放走；下面 _draw 里的坐标全部由
        # 这两个数算出来，不能再写死。
        # 不能叫 _w / _h：Tk 自己把 _w 用作控件的路径名，那是个字符串。
        self._box_w = px(self.WIDTH)
        self._box_h = px(self.HEIGHT)
        super().__init__(
            parent,
            width=self._box_w,
            height=self._box_h,
            bg=bg,
            highlightthickness=0,
            bd=0,
        )
        self._value = bool(value)
        self._command = command
        self._enabled = True
        self.bind("<Button-1>", self._click)
        self._draw()

    def set(self, value: bool) -> None:
        value = bool(value)
        if value != self._value:
            self._value = value
            self._draw()

    def get(self) -> bool:
        return self._value

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._draw()

    def _click(self, _event: tk.Event) -> None:
        if not self._enabled:
            return
        self._value = not self._value
        self._draw()
        if self._command is not None:
            self._command(self._value)

    def _draw(self) -> None:
        self.delete("all")
        track = COLORS["accent"] if self._value else COLORS["stroke"]
        if not self._enabled:
            track = COLORS["stroke_soft"]
        w, h = self._box_w, self._box_h
        radius = h / 2.0
        self.create_oval(0, 0, h, h, fill=track, outline=track)
        self.create_oval(w - h, 0, w, h, fill=track, outline=track)
        self.create_rectangle(radius, 0, w - radius, h, fill=track, outline=track)
        knob = max(2.0, h - px(4))
        centre = (w - radius) if self._value else radius
        self.create_oval(
            centre - knob / 2.0,
            (h - knob) / 2.0,
            centre + knob / 2.0,
            (h + knob) / 2.0,
            fill=COLORS["accent_text"] if self._value else "#cfd5e2",
            outline="",
        )


class Button(tk.Label):
    """A flat button with a hover state and three weights."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], None] | None = None,
        *,
        kind: str = "ghost",
        width: int = 0,
    ) -> None:
        palette = {
            "primary": (COLORS["accent"], COLORS["accent_text"], "#7ab0ff"),
            "ghost": (COLORS["card_alt"], COLORS["text"], COLORS["hover"]),
            "danger": ("#3a1f22", COLORS["bad"], "#4a2529"),
            "quiet": (COLORS["card"], COLORS["sub"], COLORS["hover"]),
        }
        self._bg, self._fg, self._hover = palette.get(kind, palette["ghost"])
        super().__init__(
            parent,
            text=text,
            bg=self._bg,
            fg=self._fg,
            font=(FONT.family, 10, "bold" if kind == "primary" else "normal"),
            padx=px(14),
            pady=px(7),
            cursor="hand2",
        )
        self._command = command
        self._enabled = True
        if width:
            self.configure(width=px(width))
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda _e: self._enabled and self.configure(bg=self._hover))
        self.bind("<Leave>", lambda _e: self._enabled and self.configure(bg=self._bg))

    def set_enabled(self, enabled: bool, text: str | None = None) -> None:
        self._enabled = bool(enabled)
        self.configure(
            bg=self._bg if enabled else COLORS["card"],
            fg=self._fg if enabled else COLORS["faint"],
            cursor="hand2" if enabled else "arrow",
        )
        if text is not None:
            self.configure(text=text)

    def _click(self, _event: tk.Event) -> None:
        if self._enabled and self._command is not None:
            self._command()


class Badge(tk.Label):
    """A short word in a colour, for a state."""

    TONES = {"good": "good", "warn": "warn", "bad": "bad", "info": "accent", "idle": "sub"}

    def __init__(self, parent: tk.Misc, text: str = "", tone: str = "idle") -> None:
        super().__init__(
            parent,
            text=text,
            fg=COLORS[self.TONES.get(tone, "sub")],
            bg=parent.cget("bg") if "bg" in parent.keys() else COLORS["card"],
            font=(FONT.family, 9, "bold"),
            padx=px(8),
            pady=px(3),
        )
        self._tone = tone

    def set(self, text: str, tone: str | None = None) -> None:
        if tone is not None:
            self._tone = tone
        self.configure(text=text, fg=COLORS[self.TONES.get(self._tone, "sub")])


class Meter(tk.Canvas):
    """A horizontal bar for a percentage."""

    def __init__(self, parent: tk.Misc, *, width: int = 260, height: int = 8) -> None:
        bg = parent.cget("bg") if "bg" in parent.keys() else COLORS["card"]
        self._width = px(width)
        self._height = px(height)
        super().__init__(
            parent, width=self._width, height=self._height, bg=bg, highlightthickness=0, bd=0
        )
        self._value = 0.0
        self._draw()

    def set(self, value: float | None) -> None:
        self._value = 0.0 if value is None else max(0.0, min(100.0, float(value)))
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        self.create_rectangle(
            0, 0, self._width, self._height, fill=COLORS["input"], outline=""
        )
        filled = self._width * self._value / 100.0
        colour = COLORS["accent"]
        if self._value >= 90:
            colour = COLORS["bad"]
        elif self._value >= 75:
            colour = COLORS["warn"]
        elif self._value >= 40:
            colour = COLORS["good"]
        if filled > 0:
            self.create_rectangle(0, 0, filled, self._height, fill=colour, outline="")


class Sparkline(tk.Canvas):
    """CPU and memory over the last minute, drawn as two lines."""

    def __init__(self, parent: tk.Misc, *, width: int = 520, height: int = 90) -> None:
        bg = parent.cget("bg") if "bg" in parent.keys() else COLORS["card"]
        self._width = px(width)
        self._height = px(height)
        super().__init__(
            parent, width=self._width, height=self._height, bg=bg, highlightthickness=0, bd=0
        )
        self._points: list[dict[str, Any]] = []

    def set_points(self, points: Iterable[dict[str, Any]]) -> None:
        self._points = list(points)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width, height = self._width, self._height
        for fraction in (0.25, 0.5, 0.75):
            y = height * fraction
            self.create_line(0, y, width, y, fill=COLORS["stroke_soft"])
        if len(self._points) < 2:
            return
        span = max(1, len(self._points) - 1)

        def line(key: str, colour: str) -> None:
            points: list[float] = []
            for index, row in enumerate(self._points):
                value = row.get(key)
                if not isinstance(value, int | float):
                    continue
                x = width * index / span
                y = height - (height - 4) * max(0.0, min(100.0, float(value))) / 100.0
                points.extend((x, y))
            if len(points) >= 4:
                self.create_line(*points, fill=colour, width=2, smooth=True)

        line("cpu", COLORS["accent"])
        line("ram", COLORS["good"])


def toast(root: tk.Misc, text: str, tone: str = "info", *, ms: int = 3200) -> None:
    """A short message in the corner, gone on its own."""
    colour = {
        "info": COLORS["accent"],
        "good": COLORS["good"],
        "warn": COLORS["warn"],
        "bad": COLORS["bad"],
    }.get(tone, COLORS["accent"])
    window = tk.Toplevel(root)
    window.overrideredirect(True)
    window.configure(bg=colour)
    try:
        window.attributes("-topmost", True)
    except tk.TclError:
        pass
    frame = tk.Frame(window, bg=COLORS["card_alt"])
    frame.pack(fill="both", expand=True, padx=px(1), pady=px(1))
    label(
        frame,
        text,
        tone="text",
        wrap=420,
    ).pack(padx=px(14), pady=px(10))

    window.update_idletasks()
    width = window.winfo_width()
    window.winfo_height()
    screen = window.winfo_screenwidth()
    x = screen - width - 40
    y = 60
    window.geometry(f"+{max(10, x)}+{max(10, y)}")
    window.after(ms, window.destroy)
