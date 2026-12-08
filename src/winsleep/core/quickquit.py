"""Quick quit: end a set of programs and everything they started.

The program list and the hotkey live in the config.  The killing is
done through ``psutil``'s process tree walk, so a launcher's children
go with it; nothing here uses ``taskkill``, whose output is localized
and whose ``/T`` flag would have to be parsed to learn what happened.

Two guards matter more than the feature: this program's own processes
are never in the list, and neither are the parts of Windows that taking
down would break the session.
"""

from __future__ import annotations

import logging
from typing import Any

__all__ = [
    "CRITICAL",
    "parse_hotkey",
    "format_hotkey",
    "matching_processes",
    "kill_targets",
]

log = logging.getLogger("winsleep.quickquit")

#: Windows modifier flags for ``RegisterHotKey``.
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

#: Names Windows itself needs.  Ending one of these is not "quick
#: quit", it is "log the user out the hard way".
CRITICAL = {
    "system",
    "system idle process",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "explorer.exe",
    "runtimebroker.exe",
    "sihost.exe",
    "ctfmon.exe",
    "deepsleepforwindows.exe",
}

_VK_LETTERS = {chr(code): code for code in range(ord("A"), ord("Z") + 1)}
_VK_DIGITS = {str(digit): ord(str(digit)) for digit in range(10)}
_VK_FKEYS = {f"F{number}": 0x6F + number for number in range(1, 25)}
_VK_EXTRA = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "BACKSPACE": 0x08,
    "DELETE": 0x2E,
    "INSERT": 0x2D,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "PAUSE": 0x13,
    "SCROLLLOCK": 0x91,
    "CAPSLOCK": 0x14,
    "PRINTSCREEN": 0x2C,
}

_MODIFIERS = {
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "ALT": MOD_ALT,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "WINDOWS": MOD_WIN,
}


def parse_hotkey(text: str) -> tuple[int, int]:
    """``"Ctrl+Alt+Q"`` -> ``(modifier flags, virtual key)``.

    Raises :class:`ValueError` with a sentence the interface can show;
    a hotkey that cannot be registered is otherwise only noticeable as
    "the key does nothing".
    """
    parts = [part.strip().upper() for part in (text or "").split("+") if part.strip()]
    if not parts:
        raise ValueError("快捷键不能为空，例如 Ctrl+Alt+Q")

    modifiers = 0
    key_part = ""
    for part in parts:
        if part in _MODIFIERS:
            modifiers |= _MODIFIERS[part]
        else:
            if key_part:
                raise ValueError(f"「{text}」里有两个键，只能有一个")
            key_part = part

    if not key_part:
        raise ValueError("快捷键里还缺一个主键，例如 Q 或 F9")
    if modifiers == 0:
        raise ValueError("快捷键至少要带一个 Ctrl、Alt、Shift 或 Win")

    key = _virtual_key(key_part)
    if key is None:
        raise ValueError(f"不认识这个键：{key_part}")
    return modifiers | MOD_NOREPEAT, key


def _virtual_key(name: str) -> int | None:
    if name in _VK_LETTERS:
        return _VK_LETTERS[name]
    if name in _VK_DIGITS:
        return _VK_DIGITS[name]
    if name in _VK_FKEYS:
        return _VK_FKEYS[name]
    return _VK_EXTRA.get(name)


def format_hotkey(modifiers: int, key: int) -> str:
    """The other direction, for showing what was registered."""
    names: list[str] = []
    if modifiers & MOD_CONTROL:
        names.append("Ctrl")
    if modifiers & MOD_ALT:
        names.append("Alt")
    if modifiers & MOD_SHIFT:
        names.append("Shift")
    if modifiers & MOD_WIN:
        names.append("Win")
    for name, code in {**_VK_LETTERS, **_VK_DIGITS, **_VK_FKEYS, **_VK_EXTRA}.items():
        if code == key:
            names.append(name if not name.isalpha() or len(name) > 1 else name)
            break
    return "+".join(names)


def _norm(name: str) -> str:
    return name.strip().lower()


def _target_set(targets: tuple[str, ...] | list[str]) -> set[str]:
    names: set[str] = set()
    for target in targets:
        text = _norm(target)
        if not text:
            continue
        names.add(text)
        names.add(text if text.endswith(".exe") else f"{text}.exe")
    return names


def matching_processes(targets: tuple[str, ...] | list[str]) -> list[dict[str, Any]]:
    """The running processes whose name is in the list."""
    try:
        import psutil  # noqa: PLC0415 - optional at runtime
    except ImportError:
        return []
    wanted = _target_set(targets)
    if not wanted:
        return []
    found: list[dict[str, Any]] = []
    for process in psutil.process_iter(["name", "pid", "exe"]):
        try:
            name = _norm(process.info.get("name") or "")
        except Exception:  # noqa: BLE001 - the process can die mid-read
            continue
        if name and name in wanted and name not in CRITICAL:
            found.append(
                {
                    "name": process.info.get("name") or "",
                    "pid": int(process.info.get("pid", 0) or 0),
                }
            )
    return found


def _protected_pids() -> set[int]:
    """This program's own processes, which are never a target."""
    import os

    protected = {os.getpid()}
    try:
        import psutil  # noqa: PLC0415

        for process in psutil.process_iter(["name", "pid"]):
            try:
                name = _norm(process.info.get("name") or "")
            except Exception:  # noqa: BLE001
                continue
            if name in CRITICAL:
                protected.add(int(process.info.get("pid", 0) or 0))
    except ImportError:
        pass
    return protected


def kill_targets(
    targets: tuple[str, ...] | list[str], dry_run: bool = False
) -> dict[str, Any]:
    """End every matching process and its children.

    Returns what was seen and what was done, so the interface can say
    "not running" instead of "done" when there was nothing to end.
    """
    try:
        import psutil  # noqa: PLC0415
    except ImportError:
        return {"ok": False, "killed": [], "message": "缺少 psutil，结束不了进程"}

    protected = _protected_pids()
    wanted = _target_set(targets)
    killed: list[dict[str, Any]] = []
    failed: list[str] = []

    for process in list(psutil.process_iter(["name", "pid"])):
        try:
            name = _norm(process.info.get("name") or "")
            pid = int(process.info.get("pid", 0) or 0)
        except Exception:  # noqa: BLE001
            continue
        if not name or name not in wanted or name in CRITICAL:
            continue
        if pid in protected:
            continue
        if dry_run:
            killed.append({"name": name, "pid": pid, "dry_run": True})
            continue
        try:
            children = process.children(recursive=True)
        except Exception:  # noqa: BLE001
            children = []
        for child in children:
            try:
                child.kill()
            except Exception:  # noqa: BLE001 - a child may have exited
                pass
        try:
            process.kill()
            killed.append({"name": name, "pid": pid})
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name} ({pid}): {exc}")

    if dry_run:
        return {"ok": True, "killed": killed, "failed": [], "message": "演练，什么也没有结束"}
    if killed and not failed:
        return {"ok": True, "killed": killed, "failed": [], "message": "已结束"}
    if killed and failed:
        return {
            "ok": True,
            "killed": killed,
            "failed": failed,
            "message": f"结束了 {len(killed)} 个，{len(failed)} 个没结束",
        }
    if failed:
        return {"ok": False, "killed": [], "failed": failed, "message": "一个都没有结束"}
    return {"ok": True, "killed": [], "failed": [], "message": "列表里的程序现在都没有在运行"}
