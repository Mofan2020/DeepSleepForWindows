"""The configuration store.

A single JSON file holds the settings and the rules.  It is read and
written as a whole, atomically (write to a temporary file, then replace),
so a crash halfway through a save cannot leave a half-written config
behind.

This module is plain Python - it does not touch the Windows API - so the
round-trip behaviour is unit tested off Windows.
"""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .alerts import AlertRule
from .rules import Rule
from .wake import WakeEntry

__all__ = ["Config", "load", "save"]


@dataclasses.dataclass
class Config:
    """Everything the user can configure."""

    #: The plan switched to when the machine is idle.
    idle_plan: str = ""

    #: The plan switched to when the machine is busy.
    active_plan: str = ""

    #: Seconds of user idle before the idle plan is applied.
    idle_seconds: int = 600

    #: Total CPU usage must be under this for the idle plan to apply.
    idle_cpu_percent: float = 15.0

    #: When set, a game process running forces the active plan.
    game_processes: tuple[str, ...] = ()

    #: When set, a game process running keeps the machine awake.
    game_keeps_awake: bool = True

    #: Whether server mode is on.
    server_mode: bool = False

    #: Seconds of user idle before server mode locks the screen.
    server_lock_seconds: int = 300

    #: Whether the machine is held awake outside of server mode.
    keep_awake: bool = False

    #: The user rules, evaluated in priority order.
    rules: list[Rule] = dataclasses.field(default_factory=list)

    #: Whether the display is held on as well as the system.  On its
    #: own this does nothing; it only changes what "keep awake" means.
    display_keep_awake: bool = False

    #: Absolute time, in epoch seconds, at which the machine is put to
    #: sleep on its own.  Zero is "nothing planned".  A deadline rather
    #: than a minute count, for the same reason as ``keep_awake_until``.
    sleep_until: float = 0.0

    #: 采样开关。打开之后后台每 5 秒采一次，页面上就有数字；它本身
    #: 不产生任何提醒。
    monitor_enabled: bool = False

    #: 告警开关。和采样分开：监控打开不代表要告警，告警则必须先有监控
    #: 的数据。内置阈值和用户自己写的规则都属于告警这一侧。
    alerts_enabled: bool = False
    monitor_cpu_percent: float = 85.0
    monitor_ram_percent: float = 90.0
    monitor_disk_percent: float = 90.0
    monitor_hold_seconds: int = 60
    monitor_process_ram_mb: int = 4096

    #: The user's own alert rules.
    alert_rules: list[AlertRule] = dataclasses.field(default_factory=list)

    #: The planned wake-ups.
    wake_entries: list[WakeEntry] = dataclasses.field(default_factory=list)

    #: Programs the quick-quit hotkey ends, by executable name.
    quick_quit_targets: tuple[str, ...] = ()
    quick_quit_hotkey: str = "Ctrl+Alt+Q"

    #: The page the window opens on.
    last_page: str = "dashboard"

    #: The GUID of the plan the user edited last.  The interface opens
    #: on this one.
    last_plan_guid: str = ""

    #: How many lines the log file keeps.  Zero means "no limit on the
    #: number of lines".
    log_max_lines: int = 0

    #: How many days of log lines are kept.  Zero means "no limit on the
    #: age of the lines".
    log_max_age_days: float = 0.0

    #: Absolute time, in epoch seconds, until which the machine is held
    #: awake no matter what the idle logic says.  Zero is "no override".
    #: It is a deadline rather than a flag on purpose: the daemon only has
    #: to compare it against the clock, so closing the window (or the
    #: whole program) cannot leave the machine stuck awake.
    keep_awake_until: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "idle_plan": self.idle_plan,
            "active_plan": self.active_plan,
            "idle_seconds": self.idle_seconds,
            "idle_cpu_percent": self.idle_cpu_percent,
            "game_processes": list(self.game_processes),
            "game_keeps_awake": self.game_keeps_awake,
            "server_mode": self.server_mode,
            "server_lock_seconds": self.server_lock_seconds,
            "keep_awake": self.keep_awake,
            "rules": [rule.to_dict() for rule in self.rules],
            "display_keep_awake": self.display_keep_awake,
            "sleep_until": self.sleep_until,
            "monitor_enabled": self.monitor_enabled,
            "alerts_enabled": self.alerts_enabled,
            "monitor_cpu_percent": self.monitor_cpu_percent,
            "monitor_ram_percent": self.monitor_ram_percent,
            "monitor_disk_percent": self.monitor_disk_percent,
            "monitor_hold_seconds": self.monitor_hold_seconds,
            "monitor_process_ram_mb": self.monitor_process_ram_mb,
            "alert_rules": [rule.to_dict() for rule in self.alert_rules],
            "wake_entries": [entry.to_dict() for entry in self.wake_entries],
            "quick_quit_targets": list(self.quick_quit_targets),
            "quick_quit_hotkey": self.quick_quit_hotkey,
            "last_page": self.last_page,
            "last_plan_guid": self.last_plan_guid,
            "log_max_lines": self.log_max_lines,
            "log_max_age_days": self.log_max_age_days,
            "keep_awake_until": self.keep_awake_until,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Config:
        # ``or`` is not used to fill in the defaults here: it would
        # swallow a zero.  A user who asks for a CPU threshold of 0
        # means "only when the CPU is completely idle", and that has to
        # survive the round trip.
        return cls(
            idle_plan=str(raw.get("idle_plan", "") or ""),
            active_plan=str(raw.get("active_plan", "") or ""),
            idle_seconds=int(_number(raw, "idle_seconds", 600)),
            idle_cpu_percent=float(_number(raw, "idle_cpu_percent", 15.0)),
            game_processes=tuple(
                str(p) for p in raw.get("game_processes", []) or [] if str(p).strip()
            ),
            game_keeps_awake=bool(raw.get("game_keeps_awake", True)),
            server_mode=bool(raw.get("server_mode", False)),
            server_lock_seconds=int(_number(raw, "server_lock_seconds", 300)),
            keep_awake=bool(raw.get("keep_awake", False)),
            rules=[Rule.from_dict(r) for r in raw.get("rules", []) or []],
            display_keep_awake=bool(raw.get("display_keep_awake", False)),
            sleep_until=max(0.0, float(_number(raw, "sleep_until", 0.0))),
            monitor_enabled=bool(raw.get("monitor_enabled", False)),
            alerts_enabled=bool(raw.get("alerts_enabled", False)),
            monitor_cpu_percent=max(0.0, float(_number(raw, "monitor_cpu_percent", 85.0))),
            monitor_ram_percent=max(0.0, float(_number(raw, "monitor_ram_percent", 90.0))),
            monitor_disk_percent=max(0.0, float(_number(raw, "monitor_disk_percent", 90.0))),
            monitor_hold_seconds=max(0, int(_number(raw, "monitor_hold_seconds", 60))),
            monitor_process_ram_mb=max(0, int(_number(raw, "monitor_process_ram_mb", 4096))),
            alert_rules=[
                AlertRule.from_dict(r) for r in raw.get("alert_rules", []) or [] if isinstance(r, dict)
            ],
            wake_entries=[
                WakeEntry.from_dict(r)
                for r in raw.get("wake_entries", []) or []
                if isinstance(r, dict)
            ],
            quick_quit_targets=tuple(
                str(p).strip() for p in raw.get("quick_quit_targets", []) or [] if str(p).strip()
            ),
            quick_quit_hotkey=str(raw.get("quick_quit_hotkey", "Ctrl+Alt+Q") or "Ctrl+Alt+Q"),
            last_page=str(raw.get("last_page", "dashboard") or "dashboard"),
            last_plan_guid=str(raw.get("last_plan_guid", "") or ""),
            log_max_lines=max(0, int(_number(raw, "log_max_lines", 0))),
            log_max_age_days=max(0.0, float(_number(raw, "log_max_age_days", 0.0))),
            keep_awake_until=max(0.0, float(_number(raw, "keep_awake_until", 0.0))),
        )



def _number(raw: dict[str, Any], key: str, default: float) -> float:
    """Read a number from the config, falling back to *default*.

    Only a missing key or a value that is not a number at all falls
    back.  A zero is a zero and stays a zero.
    """
    value = raw.get(key, default)
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def load(path: Path) -> Config:
    """Read the config file, returning defaults when it is missing.

    A file that cannot be parsed is treated as missing rather than fatal:
    a corrupt config should not stop the daemon from starting, and the
    user can always rewrite it from the GUI.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    if not isinstance(raw, dict):
        return Config()
    return Config.from_dict(raw)


def save(config: Config, path: Path) -> None:
    """Write the config file atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False)

    handle, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except BaseException:
        # The rename may not have happened; do not leave the temp file behind.
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
