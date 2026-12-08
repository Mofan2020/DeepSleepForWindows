"""Scheduled wake-ups.

Windows wakes a machine for a task that is marked "wake the computer to
run this task", so every wake-up is one scheduled task with that flag
set.  The task's action is this program with the ``wake`` command: it
does nothing but write a line, which is all that is needed - the waking
has already happened by the time it runs.

The XML is written here rather than with ``schtasks /SC`` because the
command line has no way to say "wake the machine", and the XML is a
documented format rather than text meant for people, so nothing depends
on the language of the machine.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

__all__ = [
    "WakeEntry",
    "build_xml",
    "describe",
    "next_occurrence",
    "register",
    "remove",
    "task_name",
]

TASK_PREFIX = "DeepSleepForWindows-Wake-"
SYSTEM_SID = "S-1-5-18"

#: Monday first, which is the order the interface shows.
WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
WEEKDAY_TAGS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


@dataclasses.dataclass
class WakeEntry:
    """One planned wake-up."""

    id: str = ""
    time: str = "07:30"
    #: Empty means "one time only", using ``date`` instead.
    weekdays: list[int] = dataclasses.field(default_factory=list)
    date: str = ""
    note: str = ""
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "time": self.time,
            "weekdays": list(self.weekdays),
            "date": self.date,
            "note": self.note,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> WakeEntry:
        weekdays: list[int] = []
        for value in raw.get("weekdays", []) or []:
            try:
                day = int(value)
            except (TypeError, ValueError):
                continue
            if 0 <= day <= 6 and day not in weekdays:
                weekdays.append(day)
        return cls(
            id=str(raw.get("id", "") or ""),
            time=_clean_time(str(raw.get("time", "") or "07:30")),
            weekdays=sorted(weekdays),
            date=str(raw.get("date", "") or ""),
            note=str(raw.get("note", "") or ""),
            enabled=bool(raw.get("enabled", True)),
        )

    def validate(self) -> str | None:
        if not self.id:
            return "这条唤醒没有编号。"
        if _parse_clock(self.time) is None:
            return "时间要写成 HH:MM，例如 07:30。"
        if self.weekdays:
            if any(day < 0 or day > 6 for day in self.weekdays):
                return "星期几超出了范围。"
            return None
        if _parse_date(self.date) is None:
            return "一次性的唤醒要写日期，格式 YYYY-MM-DD。"
        return None

    def is_repeating(self) -> bool:
        return bool(self.weekdays)


def task_name(entry: WakeEntry) -> str:
    return f"{TASK_PREFIX}{entry.id}"


def _parse_clock(text: str) -> tuple[int, int] | None:
    try:
        hour_text, minute_text = text.strip().split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
    except (ValueError, AttributeError):
        return None
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def _clean_time(text: str) -> str:
    parsed = _parse_clock(text)
    if parsed is None:
        return "07:30"
    return f"{parsed[0]:02d}:{parsed[1]:02d}"


def _parse_date(text: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(text.strip())
    except (ValueError, AttributeError):
        return None


def next_occurrence(entry: WakeEntry, now: dt.datetime | None = None) -> dt.datetime | None:
    """The next time this entry should fire, or ``None`` when it never will."""
    clock = _parse_clock(entry.time)
    if clock is None:
        return None
    moment = now or dt.datetime.now()
    hour, minute = clock

    if entry.is_repeating():
        for offset in range(0, 8):
            candidate = (moment + dt.timedelta(days=offset)).replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            if candidate <= moment:
                continue
            if candidate.weekday() in entry.weekdays:
                return candidate
        return None

    date = _parse_date(entry.date)
    if date is None:
        return None
    candidate = dt.datetime.combine(date, dt.time(hour, minute))
    if candidate <= moment:
        return None
    return candidate


def describe(entry: WakeEntry) -> str:
    """One line for the interface."""
    days = "、".join(WEEKDAY_NAMES[day] for day in entry.weekdays)
    if days:
        text = f"每周 {days} {entry.time}"
    else:
        text = f"{entry.date} {entry.time}"
    if entry.note.strip():
        text = f"{text} · {entry.note.strip()}"
    if not entry.enabled:
        text = f"{text}（已停用）"
    return text


def build_xml(entry: WakeEntry, executable: Path, arguments: str) -> str:
    """The XML of one wake-up task."""
    start = next_occurrence(entry) or dt.datetime.now() + dt.timedelta(days=1)
    start_text = start.strftime("%Y-%m-%dT%H:%M:%S")

    if entry.is_repeating():
        days = "".join(f"          <{WEEKDAY_TAGS[day]} />\n" for day in entry.weekdays)
        triggers = (
            "  <Triggers>\n"
            "    <CalendarTrigger>\n"
            f"      <StartBoundary>{start_text}</StartBoundary>\n"
            "      <Enabled>true</Enabled>\n"
            "      <ScheduleByWeek>\n"
            f"{days}"
            "        <WeeksInterval>1</WeeksInterval>\n"
            "      </ScheduleByWeek>\n"
            "    </CalendarTrigger>\n"
            "  </Triggers>\n"
        )
    else:
        triggers = (
            "  <Triggers>\n"
            "    <TimeTrigger>\n"
            f"      <StartBoundary>{start_text}</StartBoundary>\n"
            "      <Enabled>true</Enabled>\n"
            "    </TimeTrigger>\n"
            "  </Triggers>\n"
        )

    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        "  <RegistrationInfo>\n"
        f"    <Description>{_escape('DeepSleep For Windows — 定时唤醒')}</Description>\n"
        "  </RegistrationInfo>\n"
        f"{triggers}"
        "  <Principals>\n"
        '    <Principal id="Author">\n'
        f"      <UserId>{SYSTEM_SID}</UserId>\n"
        "      <RunLevel>HighestAvailable</RunLevel>\n"
        "    </Principal>\n"
        "  </Principals>\n"
        "  <Settings>\n"
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\n"
        "    <StartWhenAvailable>false</StartWhenAvailable>\n"
        "    <WakeToRun>true</WakeToRun>\n"
        "    <RunOnlyIfIdle>false</RunOnlyIfIdle>\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\n"
        "    <AllowStartOnDemand>true</AllowStartOnDemand>\n"
        "    <Enabled>true</Enabled>\n"
        "    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>\n"
        "    <Priority>7</Priority>\n"
        "  </Settings>\n"
        '  <Actions Context="Author">\n'
        "    <Exec>\n"
        f"      <Command>{_escape(str(executable))}</Command>\n"
        f"      <Arguments>{_escape(arguments)}</Arguments>\n"
        "    </Exec>\n"
        "  </Actions>\n"
        "</Task>\n"
    )


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _run_schtasks(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    flags = 0
    if sys.platform == "win32":
        flags = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.run(args, capture_output=True, check=False, creationflags=flags)


def register(entry: WakeEntry, executable: Path, arguments: str) -> tuple[bool, str]:
    """Create (or replace) the task for one entry."""
    problem = entry.validate()
    if problem:
        return False, problem
    if sys.platform != "win32":
        return False, "定时唤醒只在 Windows 上可用"

    handle, path_text = tempfile.mkstemp(suffix=".xml", prefix="winsleep-wake-")
    os.close(handle)
    path = Path(path_text)
    try:
        path.write_text(build_xml(entry, executable, arguments), encoding="utf-16")
        result = _run_schtasks(
            ["schtasks", "/Create", "/XML", str(path), "/TN", task_name(entry), "/F"]
        )
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    if result.returncode != 0:
        detail = _decode(result.stderr) or _decode(result.stdout) or "schtasks failed"
        return False, detail.strip()
    return True, task_name(entry)


def remove(entry: WakeEntry) -> tuple[bool, str]:
    """Delete the task for one entry.

    A task that is not there counts as removed - the caller asked for
    "there is no task for this entry", and that is what it now has.
    Whether it really went is asked afterwards rather than guessed from
    the exit code: ``schtasks`` returns 1 for "not found" and for real
    failures alike, so the code alone cannot tell them apart.
    """
    if sys.platform != "win32":
        return True, "不在 Windows 上，什么也没有做"
    result = _run_schtasks(["schtasks", "/Delete", "/TN", task_name(entry), "/F"])
    detail = (_decode(result.stderr) or _decode(result.stdout)).strip()

    check = _run_schtasks(["schtasks", "/Query", "/TN", task_name(entry)])
    if check.returncode != 0:
        return True, task_name(entry)
    return False, detail or "the task is still there"


def _decode(raw: bytes | None) -> str:
    if not raw:
        return ""
    for codec in ("utf-8", "gbk", "cp1252"):
        try:
            return raw.decode(codec)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")
