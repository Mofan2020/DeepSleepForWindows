"""功耗计数器：PDH 里的 Energy Meter 和 Power Meter。

Windows 自带的「Power Meter」特性会通过 PDH 暴露两个计数器集：

*   ``Energy Meter`` —— 每个 RAPL 域一条，Intel/AMD 的 CPU 封装功耗就在
    ``RAPL_Package0_PKG``，内存是 ``..._DRAM``，核显是 ``..._PP1``。
*   ``Power Meter`` —— 有 EMI（能源计量接口）的机器上按设备报功率。

这两样都是系统自己在读，不需要装驱动，也不需要管理员权限。用 ``pdh.dll``
直接问，不起进程——采样五秒一次，起一个 PowerShell 去查同一个计数器是不可
接受的代价（而且那会闪一下黑框）。

计数器路径一律用 ``PdhAddEnglishCounterW``：中文 Windows 上计数器名是翻译过
的，``\\Energy Meter(*)\\Power`` 用本地化接口会找不到。
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from typing import Any

__all__ = ["read_power", "PART_LABELS"]

log = logging.getLogger("winsleep.pdh")

#: 计数器名里的域名 → 界面上的说法。
PART_LABELS = {
    "cpu_pkg": "CPU 封装",
    "cpu_cores": "CPU 核心",
    "dram": "内存",
    "igpu": "核显",
    "gpu": "显卡",
}

PDH_FMT_DOUBLE = 0x00000200
ERROR_SUCCESS = 0

#: 「没有数据」也是成功调用，值要丢掉。
PDH_CSTATUS_VALID_DATA = 0x00000000
PDH_CSTATUS_NEW_DATA = 0x00000001


class _PDH_FMT_COUNTERVALUE(ctypes.Structure):
    _fields_ = [
        ("CStatus", ctypes.c_ulong),
        ("doubleValue", ctypes.c_double),
    ]


class _PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [
        ("szName", ctypes.c_wchar_p),
        ("FmtValue", _PDH_FMT_COUNTERVALUE),
    ]


def _load() -> Any:
    if sys.platform != "win32":
        return None
    try:
        pdh = ctypes.WinDLL("pdh")
    except (AttributeError, OSError) as exc:
        log.debug("pdh.dll is not available: %s", exc)
        return None
    pdh.PdhOpenQueryW.argtypes = [ctypes.c_wchar_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
    pdh.PdhOpenQueryW.restype = ctypes.c_ulong
    pdh.PdhAddEnglishCounterW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    pdh.PdhAddEnglishCounterW.restype = ctypes.c_ulong
    pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
    pdh.PdhCollectQueryData.restype = ctypes.c_ulong
    pdh.PdhGetFormattedCounterArrayW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.c_void_p,
    ]
    pdh.PdhGetFormattedCounterArrayW.restype = ctypes.c_ulong
    pdh.PdhCloseQuery.argtypes = [ctypes.c_void_p]
    pdh.PdhCloseQuery.restype = ctypes.c_ulong
    return pdh


def _read_array(pdh: Any, counter: ctypes.c_void_p) -> list[tuple[str, float]]:
    """一条通配计数器路径下的所有实例和它们的值。"""
    size = ctypes.c_ulong(0)
    count = ctypes.c_ulong(0)
    # 第一次只要大小：缓冲区给空指针，函数返回 PDH_MORE_DATA。
    pdh.PdhGetFormattedCounterArrayW(
        counter, PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), None
    )
    if size.value == 0:
        return []
    buffer = ctypes.create_string_buffer(size.value)
    status = pdh.PdhGetFormattedCounterArrayW(
        counter, PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), buffer
    )
    if status != ERROR_SUCCESS:
        log.debug("the counter array could not be read (status %s)", hex(status))
        return []
    items = ctypes.cast(
        buffer, ctypes.POINTER(_PDH_FMT_COUNTERVALUE_ITEM_W * count.value)
    ).contents
    rows: list[tuple[str, float]] = []
    for item in items:
        status = item.FmtValue.CStatus & 0x000000FF
        if status not in (PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA):
            continue
        rows.append((str(item.szName or ""), float(item.FmtValue.doubleValue)))
    return rows


def _part_of(name: str) -> str:
    """把 RAPL 域名归到界面上的说法。"""
    upper = name.upper()
    if "DRAM" in upper:
        return "dram"
    if "PP1" in upper:
        return "igpu"
    if "PP0" in upper or "CORE" in upper:
        return "cpu_cores"
    if "PKG" in upper or "PACKAGE" in upper:
        return "cpu_pkg"
    return ""


def read_power() -> dict[str, Any]:
    """读一次功耗计数器。

    返回::

        {"parts": {"cpu_pkg": 11.1, "dram": 0.5},
         "meter_total": 12.3,     # Power Meter 的整机读数，没有就是 None
         "source": "Energy Meter",
         "note": ""}

    值都是瓦。读不到就返回空 ``parts`` 并说明原因，不猜。
    """
    empty: dict[str, Any] = {"parts": {}, "meter_total": None, "source": "", "note": ""}
    pdh = _load()
    if pdh is None:
        empty["note"] = "只在 Windows 上可用"
        return empty

    query = ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != ERROR_SUCCESS:
        empty["note"] = "PDH 查询打不开"
        return empty

    try:
        counters: dict[str, ctypes.c_void_p] = {}
        for key, path in (
            ("energy", r"\Energy Meter(*)\Power"),
            ("meter", r"\Power Meter(*)\Power"),
        ):
            handle = ctypes.c_void_p()
            if pdh.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(handle)) == ERROR_SUCCESS:
                counters[key] = handle

        if not counters:
            empty["note"] = "这台机器没有功耗计数器（Energy Meter / Power Meter 都没有）"
            return empty

        # 速率型计数器要两次采样才算得出值：第一次只是把基准记下来。
        pdh.PdhCollectQueryData(query)
        time.sleep(0.15)
        pdh.PdhCollectQueryData(query)

        parts: dict[str, float] = {}
        meter_total: float | None = None
        source = ""

        if "energy" in counters:
            for name, value in _read_array(pdh, counters["energy"]):
                if value <= 0:
                    continue
                part = _part_of(name)
                # 计数器报的是毫瓦。
                watts = round(value / 1000.0, 1)
                if part:
                    # 同一种域可能出现多条（多路 CPU），加起来。
                    parts[part] = round(parts.get(part, 0.0) + watts, 1)
                    source = "Energy Meter"
                elif name == "_Total":
                    # _Total 在不少机器上是 0，有值才用。
                    meter_total = watts
                    source = source or "Energy Meter"

        if "meter" in counters and meter_total is None:
            total = 0.0
            seen = False
            for name, value in _read_array(pdh, counters["meter"]):
                if name == "_Total" and value > 0:
                    meter_total = round(value / 1000.0, 1)
                    seen = True
                    break
                if value > 0:
                    total += value / 1000.0
                    seen = True
            if seen and meter_total is None:
                meter_total = round(total, 1)
            if seen:
                source = "Power Meter"

        if not parts and meter_total is None:
            empty["note"] = "有功耗计数器，但这台机器的读数全是 0"
            return empty

        return {"parts": parts, "meter_total": meter_total, "source": source, "note": ""}
    finally:
        pdh.PdhCloseQuery(query)
