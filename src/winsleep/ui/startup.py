"""The decisions made before and around the window.

Kept free of Tkinter on purpose: a machine without ``_tkinter`` (a
minimal Python build, or a test runner) can still test these, and they
are a contract rather than a piece of drawing.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

__all__ = ["claim_window", "close_window"]

log = logging.getLogger("winsleep.ui.startup")


def close_window(has_tray: bool, hide: Callable[[], None], quit_app: Callable[[], None]) -> str:
    """What closing the window does.

    With an icon in the notification area the window is only hidden:
    the program keeps working and the icon brings it back.  Without one
    there would be nothing left to click, so the program ends - a
    process with neither a window nor an icon cannot be used at all.
    """
    if has_tray:
        hide()
        return "hidden"
    quit_app()
    return "quit"


def claim_window(instance: object) -> str:
    """Decide what a copy that has just started has to do about the window.

    Returns ``"first"`` (open it), ``"shown"`` (another copy owns it and
    was asked to come forward), or ``"refused"`` (another copy owns it
    and did not answer - do not open a second one).
    """
    from ..core import windowlink

    if instance.is_first:
        return "first"

    if windowlink.request_show():
        log.info("the running window was asked to come forward")
        return "shown"

    if instance.take_over():
        log.info("the lock belonged to a copy that was gone; took it over")
        return "first"

    log.warning("another copy holds the window but did not answer; not opening a second one")
    return "refused"
