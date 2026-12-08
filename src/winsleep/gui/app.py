"""The window entry points.

The window itself is in :mod:`winsleep.ui` and is written with Tkinter.
This module keeps the names the rest of the program (and the build)
refer to: the directory the icons are unpacked into, and the functions
that open the window.

It used to hold a pywebview window.  The names stayed because ``tray``
and ``cli`` import them by name, and because the single-instance rules
(``claim_window``) are about the program, not about the toolkit.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger("winsleep.gui")

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

__all__ = ["ASSETS_DIR", "_assets_dir", "claim_window", "main", "run"]


def _assets_dir() -> Path:
    """Where the icons are.

    In a one-file build everything is unpacked into a temporary
    directory first, and the module path points into it, so the usual
    ``next to the file`` rule still works.  The fallback covers the
    case where the module itself was kept inside the archive and only
    the data was unpacked.
    """
    if ASSETS_DIR.is_dir():
        return ASSETS_DIR
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "winsleep" / "gui" / "assets"
        if candidate.is_dir():
            return candidate
    return ASSETS_DIR


def claim_window(instance: object) -> str:
    """Decide what a copy that has just started has to do about the window.

    Returns ``"first"`` (open it), ``"shown"`` (another copy owns it and
    was asked to come forward), or ``"refused"`` (another copy owns it
    and did not answer - do not open a second one).
    """
    from ..ui.startup import claim_window as _claim

    return _claim(instance)


def run() -> int:
    """Open the window.  Returns the process exit code."""
    from ..ui.app import run as _run

    return _run()


def main() -> int:
    from ..ui.app import main as _main

    return _main()


if __name__ == "__main__":
    raise SystemExit(main())
