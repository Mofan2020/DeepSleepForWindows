"""The Tkinter front end."""

from __future__ import annotations

__all__ = ["main", "run"]


def main() -> int:
    from .app import main as app_main

    return app_main()


def run() -> int:
    from .app import run as app_run

    return app_run()
