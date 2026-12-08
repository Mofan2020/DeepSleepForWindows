"""The shape every page has."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from ..kit import Card, ScrollArea, toast
from ..theme import COLORS, SPACE


class Page(tk.Frame):
    """One entry of the sidebar.

    A page builds its widgets once and then only updates the labels in
    :meth:`refresh`, which is called once a second.  Rebuilding widgets
    every second would lose the focus of whatever was being typed and
    make the window flicker.
    """

    key: str = ""
    title: str = ""
    subtitle: str = ""
    group: str = ""

    def __init__(self, master: tk.Misc, app: Any) -> None:
        super().__init__(master, bg=COLORS["bg"])
        self.app = app
        self.bridge = app.bridge
        self.scroll = ScrollArea(self)
        self.scroll.pack(fill="both", expand=True)
        self.body = tk.Frame(self.scroll.body, bg=COLORS["bg"])
        self.body.pack(fill="both", expand=True, padx=SPACE["xl"], pady=(0, SPACE["xl"]))
        self.build()

    # -- helpers -----------------------------------------------------------

    @property
    def state(self) -> dict[str, Any]:
        return self.app.state

    @property
    def config(self) -> dict[str, Any]:
        return self.state.get("config") or {}

    @property
    def intent(self) -> dict[str, Any]:
        intent = self.state.get("intent")
        if isinstance(intent, dict) and intent.get("ok"):
            return intent
        return {}

    def card(self, title: str = "", subtitle: str = "", **kwargs: Any) -> Card:
        card = Card(self.body, title, subtitle, **kwargs)
        card.pack(fill="x", pady=(0, SPACE["md"]))
        return card

    def save(self, **fields: Any) -> dict[str, Any]:
        return self.app.save_config(fields)

    def notify(self, text: str, tone: str = "info") -> None:
        toast(self.app, text, tone)

    def run_async(self, work: Any, done: Any = None) -> None:
        self.app.run_async(work, done)

    # -- overridable -------------------------------------------------------

    def build(self) -> None:
        """Create the widgets.  Called once."""

    def on_show(self) -> None:
        """Called when the page becomes visible."""

    def refresh(self, state: dict[str, Any]) -> None:
        """Called about once a second while the page is visible."""
