"""Custom alert rules.

A rule watches one number and fires when the number stays over (or
under) a threshold for long enough.  The model deliberately carries no
"kill the process" action: on a threshold that is a temperature or a
memory figure, killing something is as likely to hurt as to help, and
the same rule applies to the macOS build.

The rules live in the config file next to everything else, and the
engine that evaluates them is here too so that it can be tested off
Windows - it only looks at a dictionary of readings.
"""

from __future__ import annotations

import dataclasses
import time
from typing import Any

__all__ = ["AlertRule", "AlertEngine", "METRICS", "OPERATORS"]

#: The metrics a rule may watch.  ``process_ram`` reads the biggest
#: single process, ``temp`` the hottest sensor that could be read.
METRICS = {
    "cpu": "CPU 占用（%）",
    "ram": "内存占用（%）",
    "disk": "磁盘占用（%）",
    "process_ram": "单进程内存（MB）",
    "gpu": "显卡占用（%）",
    "temp": "温度（°C）",
}

OPERATORS = {">": "高于", "<": "低于"}


@dataclasses.dataclass
class AlertRule:
    """One user-written alert."""

    name: str = ""
    metric: str = "cpu"
    operator: str = ">"
    threshold: float = 90.0
    duration_seconds: int = 60
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "metric": self.metric,
            "operator": self.operator,
            "threshold": self.threshold,
            "duration_seconds": self.duration_seconds,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AlertRule:
        metric = str(raw.get("metric", "cpu"))
        operator = str(raw.get("operator", ">"))
        return cls(
            name=str(raw.get("name", "") or ""),
            metric=metric if metric in METRICS else "cpu",
            operator=operator if operator in OPERATORS else ">",
            threshold=_number(raw.get("threshold"), 90.0),
            duration_seconds=max(0, int(_number(raw.get("duration_seconds"), 60))),
            enabled=bool(raw.get("enabled", True)),
        )

    def validate(self) -> str | None:
        """Why this rule cannot be saved, or ``None`` when it can."""
        if not self.name.strip():
            return "名称不能为空。"
        if self.metric not in METRICS:
            return "不认识这个指标。"
        if self.operator not in OPERATORS:
            return "不认识这个比较方式。"
        if self.threshold < 0:
            return "阈值不能是负数。"
        if self.duration_seconds < 0:
            return "持续时间不能是负数。"
        return None

    def describe(self) -> str:
        return (
            f"{METRICS.get(self.metric, self.metric)} {OPERATORS.get(self.operator, self.operator)} "
            f"{_trim(self.threshold)}，持续 {self.duration_seconds} 秒"
        )


def _number(value: Any, default: float) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _trim(value: float) -> str:
    return f"{value:g}"


class AlertEngine:
    """Fires an alert once a condition has held for its duration.

    The engine keeps one timestamp per rule: the moment the condition
    first held *continuously*.  When the reading drops back the
    timestamp is forgotten, so a machine that hovers around a threshold
    does not accumulate its way to an alert.
    """

    def __init__(self, cooldown_seconds: float = 300.0) -> None:
        self.cooldown_seconds = cooldown_seconds
        #: rule key -> when the condition first held
        self._since: dict[str, float] = {}
        #: rule key -> when the alert last fired
        self._fired_at: dict[str, float] = {}

    def reset(self) -> None:
        self._since.clear()
        self._fired_at.clear()

    def evaluate(
        self,
        reading: dict[str, Any],
        rules: list[AlertRule],
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        """Return the alerts that should be shown right now."""
        moment = time.time() if now is None else now
        fired: list[dict[str, Any]] = []
        live: set[str] = set()

        for rule in rules:
            if not rule.enabled or rule.validate() is not None:
                continue
            key = f"{rule.name}|{rule.metric}|{rule.operator}|{rule.threshold}"
            live.add(key)
            value = _metric_value(reading, rule.metric)
            if value is None:
                self._since.pop(key, None)
                continue
            holds = value > rule.threshold if rule.operator == ">" else value < rule.threshold
            if not holds:
                self._since.pop(key, None)
                continue
            started = self._since.setdefault(key, moment)
            if moment - started < rule.duration_seconds:
                continue
            last = self._fired_at.get(key, 0.0)
            if moment - last < self.cooldown_seconds:
                continue
            self._fired_at[key] = moment
            fired.append(
                {
                    "name": rule.name,
                    "metric": rule.metric,
                    "value": round(value, 1),
                    "text": f"{rule.name}：{METRICS.get(rule.metric, rule.metric)} "
                    f"现在是 {_trim(round(value, 1))}，{rule.describe()}",
                    "at": moment,
                }
            )

        # Forget rules that were removed from the config, otherwise the
        # dictionaries grow with every edit.
        for key in set(self._since) - live:
            self._since.pop(key, None)
        for key in set(self._fired_at) - live:
            self._fired_at.pop(key, None)
        return fired


def _metric_value(reading: dict[str, Any], metric: str) -> float | None:
    """The number a metric refers to, or ``None`` when it is unknown."""
    if metric == "process_ram":
        top = reading.get("top_processes") or []
        if not top:
            return None
        return float(max((p.get("rss_mb", 0.0) for p in top), default=0.0))
    if metric == "temp":
        temperatures = reading.get("temperatures") or {}
        values = [v for v in temperatures.values() if isinstance(v, int | float)]
        return float(max(values)) if values else None
    value = reading.get(metric)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def implicit_rules(
    enabled: bool,
    cpu: float,
    ram: float,
    disk: float,
    hold_seconds: int,
    process_ram_mb: int,
) -> list[AlertRule]:
    """The three built-in thresholds, written as ordinary rules.

    Keeping them in the same shape as a user rule means the engine has
    one path and the interface can show them in the same list.
    """
    if not enabled:
        return []
    rules: list[AlertRule] = []
    if cpu > 0:
        rules.append(AlertRule("CPU 过载", "cpu", ">", cpu, hold_seconds))
    if ram > 0:
        rules.append(AlertRule("内存过载", "ram", ">", ram, hold_seconds))
    if disk > 0:
        rules.append(AlertRule("磁盘将满", "disk", ">", disk, hold_seconds))
    if process_ram_mb > 0:
        rules.append(AlertRule("单进程内存偏大", "process_ram", ">", process_ram_mb, 0))
    return rules
