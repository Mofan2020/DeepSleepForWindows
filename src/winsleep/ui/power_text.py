"""功耗那一栏要显示的两句话。

放在这个模块里是为了能被直接测：``ui.pages.system`` 一导入就要 ``_tkinter``，
而这一台机器上装的解释器不一定带 Tk。文字对不对不该被一个界面的依赖挡住。

整机读数优先（笔记本的电池、有 EMI 的机器的 Power Meter）；读不到整机就报各
部件自己报的数，并且写清楚它不是整机。
"""

from __future__ import annotations

from typing import Any

__all__ = ["PART_NAMES", "parts_sentence", "power_lines"]

#: 部件键 → 界面上的说法。
PART_NAMES = {
    "cpu_pkg": "CPU 封装",
    "cpu_cores": "CPU 核心",
    "dram": "内存",
    "igpu": "核显",
    "gpu": "显卡",
}


def parts_sentence(parts: dict[str, Any]) -> str:
    """「CPU 封装 11.1 W、内存 0.6 W、显卡 17.7 W」这种句子。"""
    rows = []
    for key, name in PART_NAMES.items():
        value = parts.get(key)
        if not isinstance(value, int | float) or value <= 0:
            continue
        # cpu_cores 是 cpu_pkg 的一部分，有小计的时候不重复列。
        if key == "cpu_cores" and parts.get("cpu_pkg"):
            continue
        rows.append(f"{name} {value:g} W")
    return "、".join(rows)


def power_lines(monitor: dict[str, Any]) -> tuple[str, str]:
    """功耗那一栏的大字和小字。"""
    watts = monitor.get("power_watts")
    parts = monitor.get("power_parts") or {}
    total = monitor.get("power_known_total")
    note = str(monitor.get("power_note") or "")
    source = str(monitor.get("power_source") or "")

    pieces = parts_sentence(parts) if isinstance(parts, dict) else ""

    if isinstance(watts, int | float) and watts > 0:
        headline = f"{watts:g} W"
        detail = "电池的放电速率换算" if source == "电池" else "Power Meter 报的整机读数"
        if pieces:
            detail += f"；{pieces}"
        return headline, detail

    if not pieces:
        return "读不到", note or "这台机器没有能报功耗的地方"

    headline = f"{total:g} W" if isinstance(total, int | float) and total > 0 else "读不到"
    detail = f"已知部件合计：{pieces}。主板、硬盘、风扇没有传感器，不算在内。"
    if note:
        detail = f"{note}。{detail}"
    return headline, detail
