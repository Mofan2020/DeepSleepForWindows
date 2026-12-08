"""The agent: the half of DeepSleep For Windows that lives in the user's session.

This is the part that matters most and is the smallest.  A process in
session 0 has no keyboard and no mouse, so it cannot tell whether anyone
is at the computer.  The agent runs in the user's own session, reads the
real idle time, and reports it to the daemon over the loopback socket.

It does three more things, all of which need a desktop: it locks the
screen when the daemon asks, it lists the windows that stopped
responding, and it shows the alerts the daemon raised.  A message box
from session 0 is invisible, so an alert that has to be seen has to come
from here.

The agent is otherwise deliberately dumb.  It does not evaluate rules,
it does not touch the power plan, it does not keep a config of its own.
"""

from __future__ import annotations

import json
import logging
import socket
import sys
import threading
import time

from . import hangwatch, install, paths, winapi

log = logging.getLogger("winsleep.agent")

#: How often the idle time is reported, in seconds.
REPORT_INTERVAL_SECONDS = 5.0

#: How often the window list is walked.  A hung window is not urgent
#: to the second, and the walk touches every top-level window.
HANG_SCAN_SECONDS = 15.0

#: The shortest gap between two message boxes.  An alert storm must not
#: lock the session behind a stack of dialogs.
NOTIFY_GAP_SECONDS = 45.0

#: Only one message box at a time.
_notify_lock = threading.Lock()
_last_notified = 0.0


def _read_port() -> int:
    """The daemon's port, taken from the file it wrote."""
    try:
        raw = paths.socket_path().read_text(encoding="utf-8").strip()
        return int(raw)
    except (OSError, ValueError) as exc:
        log.warning("could not read the port file: %s", exc)
        return 0


def report_once(port: int, idle: float, hung: list[dict] | None = None) -> dict | None:
    """Send one report to the daemon and return its answer.

    The answer may carry a ``lock`` flag, which means the daemon wants
    the screen locked, and a ``notify`` list of alerts.  The reply is
    returned so the caller can act on it; ``None`` means the daemon
    could not be reached.
    """
    message: dict = {"kind": "report", "idle_seconds": idle}
    if hung:
        message["hung"] = hung
    payload = json.dumps(message).encode("utf-8")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5.0) as conn:
            conn.sendall(payload + b"\n")
            conn.settimeout(5.0)
            reply = conn.recv(65536)
    except OSError as exc:
        log.debug("could not reach the daemon: %s", exc)
        return None
    try:
        return json.loads(reply.decode("utf-8").splitlines()[0])
    except (ValueError, IndexError):
        return None


def handle_reply(reply: dict | None) -> None:
    """Act on what the daemon said.

    A ``lock`` flag means the screen should be locked.  This has to
    happen here, in the user's own session: ``LockWorkStation`` called
    from session 0 does nothing.  A ``notify`` list is shown as a
    message box, off the reporting thread so the idle time keeps
    flowing while somebody reads it.
    """
    if not reply:
        return
    if reply.get("lock"):
        if winapi.lock_workstation():
            log.info("the screen was locked")
        else:
            log.warning("could not lock the screen")
    notes = reply.get("notify")
    if isinstance(notes, list) and notes:
        _show_notes(notes)


def _show_notes(notes: list[dict]) -> None:
    """Show at most one message box, and not too often."""
    global _last_notified

    now = time.time()
    if now - _last_notified < NOTIFY_GAP_SECONDS:
        return
    if not _notify_lock.acquire(blocking=False):
        return
    _last_notified = now

    text = "\n\n".join(str(note.get("text", "")) for note in notes if note.get("text"))
    title = str(notes[0].get("title") or "DeepSleep For Windows 提醒")
    if not text:
        _notify_lock.release()
        return

    def _run() -> None:
        try:
            import ctypes  # noqa: PLC0415 - Windows only

            from ..version import DISPLAY_NAME  # noqa: PLC0415 - avoids a cycle

            # MB_OK | MB_ICONWARNING | MB_SETFOREGROUND
            ctypes.windll.user32.MessageBoxW(None, text, f"{DISPLAY_NAME} · {title}", 0x30)
        except Exception:  # noqa: BLE001 - a lost dialog is not fatal
            log.exception("the alert could not be shown")
        finally:
            _notify_lock.release()

    threading.Thread(target=_run, name="winsleep-notify", daemon=True).start()


def ping(port: int) -> bool:
    """True when the daemon answers on that port."""
    payload = json.dumps({"kind": "ping"}).encode("utf-8")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5.0) as conn:
            conn.sendall(payload + b"\n")
            conn.settimeout(5.0)
            reply = conn.recv(4096)
            return b"pong" in reply
    except OSError:
        return False


def run_forever() -> None:
    """Report the idle time until the process is stopped."""
    port = 0
    while port == 0:
        port = _read_port()
        if port == 0:
            time.sleep(2.0)

    log.info("the agent is reporting to 127.0.0.1:%d", port)
    hung: list[dict] = []
    last_hang_scan = 0.0
    while True:
        # Say that the agent is alive.  Without this there is no way
        # to tell a running agent from one that stopped.
        install.write_heartbeat()
        idle = winapi.idle_seconds()
        if idle < 0:
            log.warning("could not read the idle time")
            idle = 0.0

        now = time.time()
        if now - last_hang_scan >= HANG_SCAN_SECONDS:
            last_hang_scan = now
            hung = hangwatch.hung_windows()

        handle_reply(report_once(port, idle, hung))
        time.sleep(REPORT_INTERVAL_SECONDS)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    try:
        run_forever()
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # noqa: BLE001 - the user has to be told
        # The agent runs in the user's own session, so it has a
        # desktop and can put a message box on it.  Without a console
        # window this is the only way the user finds out that the
        # agent stopped.
        log.exception("the agent stopped")
        _show_error(str(exc))
        return 1
    return 0


def _show_error(reason: str) -> None:
    """Tell the user that the agent stopped, and why."""
    from ..version import DISPLAY_NAME  # noqa: PLC0415 - avoids a cycle

    text = (
        f"{DISPLAY_NAME} 的后台代理停止了。\n\n"
        f"原因：{reason}\n\n"
        f"详细信息在日志文件里：\n{paths.log_path()}"
    )
    if sys.platform != "win32":
        print(text, file=sys.stderr)
        return
    try:
        import ctypes  # noqa: PLC0415 - Windows only

        # MB_OK | MB_ICONERROR
        ctypes.windll.user32.MessageBoxW(None, text, DISPLAY_NAME, 0x10)
    except Exception:  # noqa: BLE001 - a failed dialog is the last resort
        pass


if __name__ == "__main__":
    raise SystemExit(main())
