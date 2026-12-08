"""Windows that have stopped answering.

A window that has not pumped its message loop for five seconds is
"hung" as far as Windows is concerned, and ``IsHungAppWindow`` is the
documented way to ask.  The scan has to run in the user's session: a
process in session 0 has no windows of its own and sees a different
window station.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Any

__all__ = ["hung_windows"]

log = logging.getLogger("winsleep.hangwatch")

GW_OWNER = 4


def hung_windows(limit: int = 20) -> list[dict[str, Any]]:
    """Every visible, titled window that stopped responding."""
    if sys.platform != "win32":
        return []
    try:
        user32 = ctypes.windll.user32
    except (AttributeError, OSError):
        return []

    rows: list[dict[str, Any]] = []
    # WNDENUMPROC returns BOOL, which is a 4-byte int.  c_bool is one
    # byte, and a callback declared with the wrong width corrupts the stack.
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

    def _visit(hwnd: int, _param: int) -> int:
        try:
            if not user32.IsWindowVisible(hwnd):
                return 1
            if user32.GetWindow(hwnd, GW_OWNER):
                # A dialog owned by another window is reported through
                # its owner; two rows for one program is noise.
                return 1
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return 1
            if not user32.IsHungAppWindow(hwnd):
                return 1
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rows.append(
                {
                    "title": buffer.value,
                    "pid": int(pid.value),
                    "name": _process_name(int(pid.value)),
                }
            )
        except Exception:  # noqa: BLE001 - one bad window must not stop the scan
            return 1
        return int(len(rows) < limit)

    try:
        user32.EnumWindows(callback_type(_visit), 0)
    except Exception as exc:  # noqa: BLE001
        log.debug("the window list could not be walked: %s", exc)
    return rows


def _process_name(pid: int) -> str:
    try:
        import psutil  # noqa: PLC0415 - optional at runtime
    except ImportError:
        return ""
    try:
        return psutil.Process(pid).name()
    except Exception:  # noqa: BLE001
        return ""
