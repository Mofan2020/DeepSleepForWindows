"""The numbers the monitor pages and the alert rules read.

Everything here comes from a documented interface: ``psutil`` for the
process table and the memory and disk counters, the graphics driver for
the GPU figures.  No command line tool is parsed, so the readings are
the same on a Chinese machine as on an English one.

The module is import-safe off Windows: ``psutil`` is used when it is
there, and every reading falls back to ``None`` rather than zero, so
"could not read" and "is actually zero" stay distinguishable.
"""

from __future__ import annotations

import collections
import logging
import os
import time
from typing import Any

log = logging.getLogger("winsleep.monitor")

__all__ = ["Monitor", "sample", "wmi_readings"]

#: How many samples the graph keeps.
HISTORY = 60

#: 一次 WMI 查询要起一个 PowerShell 进程（一秒上下），比读计数器贵得多，
#: 所以结果留一会儿再问第二次。功耗和主板的读数本来也不会一秒一变。
WMI_TTL_SECONDS = 30.0

_WMI_CACHE: dict[str, Any] = {"at": 0.0, "done": False, "battery": {}, "thermal": [], "note": ""}


def _psutil() -> Any:
    try:
        import psutil  # noqa: PLC0415 - optional at runtime
    except ImportError:  # pragma: no cover - psutil is a declared dependency
        return None
    return psutil


def _disk_root() -> str:
    if os.name == "nt":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def _powershell_json(script: str, timeout: float = 10.0) -> Any:
    """Run a short PowerShell script that ends in ``ConvertTo-Json``.

    取 WMI 本来要 COM：`IWbemLocator`、`IWbemServices`、一串变体类型，
    用 ctypes 手写下来是几百行，错一个偏移量就静默拿到空值。Windows 自带的
    PowerShell 已经把这层包好了，让它输出 JSON：属性名是固定的，不随系统
    语言变，解析的是结构不是文本——这跟解析 `powercfg /list` 那种本地化
    输出不是一回事。
    """
    if os.name != "nt":
        return None
    try:
        import json  # noqa: PLC0415 - only needed here
        import subprocess  # noqa: PLC0415

        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script,
            ],
            capture_output=True,
            text=False,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001 - a reading that can fail
        log.debug("the WMI query did not run: %s", exc)
        return None
    raw = (completed.stdout or b"").decode("utf-8", "replace").strip()
    if not raw:
        log.debug("the WMI query said nothing (exit %s)", completed.returncode)
        return None
    try:
        return json.loads(raw)
    except ValueError as exc:
        log.debug("the WMI answer was not JSON: %s", exc)
        return None


#: 一个进程里问一次就够，几条读数一起取回来。
_WMI_SCRIPT = r"""
$battery = @(Get-CimInstance -Namespace root/WMI -ClassName BatteryStatus -ErrorAction SilentlyContinue |
    Select-Object PowerOnline, Discharging, DischargeRate, ChargeRate, Voltage, RemainingCapacity)
$thermal = @(Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue |
    Select-Object InstanceName, CurrentTemperature)
@{ battery = $battery; thermal = $thermal } | ConvertTo-Json -Compress -Depth 4
"""


def wmi_readings(force: bool = False) -> dict[str, Any]:
    """电池状态和主板热区，带缓存。

    返回 ``{"battery": {...}, "thermal": [...], "note": "..."}``。读不到不是
    错误：台式机没有电池、主板不暴露 ACPI 热区，都是常见情况，``note`` 里写
    一句人话说明为什么空。
    """
    if os.name != "nt":
        return {"battery": {}, "thermal": [], "note": "只在 Windows 上可用"}
    now = time.time()
    if not force and _WMI_CACHE.get("done") and now - float(_WMI_CACHE["at"]) < WMI_TTL_SECONDS:
        return _WMI_CACHE

    answer = _powershell_json(_WMI_SCRIPT)
    battery: dict[str, Any] = {}
    thermal: list[dict[str, Any]] = []
    note = ""
    if isinstance(answer, dict):
        raw_battery = answer.get("battery")
        if isinstance(raw_battery, list) and raw_battery and isinstance(raw_battery[0], dict):
            battery = raw_battery[0]
        elif isinstance(raw_battery, dict):
            battery = raw_battery
        raw_thermal = answer.get("thermal")
        if isinstance(raw_thermal, list):
            thermal = [row for row in raw_thermal if isinstance(row, dict)]
        elif isinstance(raw_thermal, dict):
            thermal = [raw_thermal]
    else:
        note = "问不到 WMI，可能需要管理员权限或 WMI 服务没在跑"

    if not battery:
        note = note or "这台机器没有电池，Windows 不提供整机功耗"
    _WMI_CACHE.update({"at": now, "done": True, "battery": battery, "thermal": thermal, "note": note})
    return _WMI_CACHE


def sample(include_gpu: bool = True, include_power: bool = True) -> dict[str, Any]:
    """One reading of the machine."""
    psutil = _psutil()
    reading: dict[str, Any] = {
        "at": time.time(),
        "cpu": None,
        "ram": None,
        "disk": None,
        "top_processes": [],
        "gpu": None,
        "temperatures": {},
        "cpu_count": os.cpu_count() or 0,
        "ram_total_gb": None,
        "process_count": None,
        #: 整机功耗只从电池的放电速率来。台式机没有电池，Windows 也没有
        #: 别的官方接口能报整机瓦数，所以读不到就说读不到。
        "power_watts": None,
        "power_online": None,
        "power_note": "",
    }
    if psutil is None:
        return reading

    try:
        # interval=None is the non-blocking form: it compares against
        # the previous call, which is what a sampler wants.  The very
        # first call returns 0.0, so one is made at import time.
        reading["cpu"] = round(float(psutil.cpu_percent(interval=None)), 1)
        memory = psutil.virtual_memory()
        reading["ram"] = round(float(memory.percent), 1)
        reading["ram_total_gb"] = round(memory.total / (1024**3), 1)
    except Exception as exc:  # noqa: BLE001 - a counter can fail on its own
        log.debug("a system counter could not be read: %s", exc)

    try:
        usage = psutil.disk_usage(_disk_root())
        reading["disk"] = round(float(usage.percent), 1)
    except Exception as exc:  # noqa: BLE001
        log.debug("the disk counter could not be read: %s", exc)

    top: list[dict[str, Any]] = []
    count = 0
    try:
        for process in psutil.process_iter(["name", "pid", "memory_info"]):
            count += 1
            try:
                info = process.info
                memory_info = info.get("memory_info")
                if memory_info is None:
                    continue
                top.append(
                    {
                        "name": info.get("name") or f"pid {info.get('pid', 0)}",
                        "pid": int(info.get("pid", 0) or 0),
                        "rss_mb": round(memory_info.rss / (1024**2), 1),
                    }
                )
            except Exception:  # noqa: BLE001 - a process can die mid-read
                continue
    except Exception as exc:  # noqa: BLE001
        log.debug("the process table could not be read: %s", exc)
    top.sort(key=lambda row: row["rss_mb"], reverse=True)
    reading["top_processes"] = top[:8]
    reading["process_count"] = count

    if include_gpu:
        _read_gpu(reading)
    if include_power:
        _read_power(reading)
    return reading


def _read_power(reading: dict[str, Any]) -> None:
    """电池的放电速率换算成瓦，顺便把主板热区并进温度表。"""
    data = wmi_readings()
    battery = data.get("battery") or {}
    reading["power_note"] = str(data.get("note") or "")

    for zone in data.get("thermal") or []:
        tenths = zone.get("CurrentTemperature")
        if not isinstance(tenths, int | float) or tenths <= 0:
            continue
        celsius = round(float(tenths) / 10.0 - 273.15, 1)
        # 传感器没接好时会报出荒谬的值，落在人体可理解的区间外的不要。
        if not -40.0 <= celsius <= 150.0:
            continue
        name = str(zone.get("InstanceName") or "").strip()
        tail = name.rsplit("\\", 1)[-1] if name else ""
        label = f"ACPI 热区 {tail}" if tail else "ACPI 热区"
        reading["temperatures"][label] = celsius

    if not battery:
        return

    online = battery.get("PowerOnline")
    if isinstance(online, bool):
        reading["power_online"] = online

    # DischargeRate 的单位是毫瓦。接电源时这个值通常是 0，充电时也不报
    # 整机消耗，所以只有放电的时候才有意义。
    rate = battery.get("DischargeRate")
    if isinstance(rate, int | float) and rate > 0:
        reading["power_watts"] = round(float(rate) / 1000.0, 1)
    elif reading["power_online"] is True:
        reading["power_note"] = "接着电源，Windows 不报消耗功率"
    else:
        reading["power_note"] = "电池在放电，但驱动没有给出放电速率"


def _read_gpu(reading: dict[str, Any]) -> None:
    """Fill in the GPU figures when this machine has a card we can ask."""
    try:
        from . import gpu  # noqa: PLC0415 - only needed for the GPU page
    except Exception:  # noqa: BLE001
        return
    try:
        if not gpu.is_nvidia_present():
            return
    except Exception:  # noqa: BLE001
        return
    try:
        reading["gpu"] = gpu.gpu_load_smi()
    except Exception as exc:  # noqa: BLE001
        log.debug("the graphics load could not be read: %s", exc)
    try:
        temperature = gpu.gpu_temperature()
    except Exception:  # noqa: BLE001
        temperature = None
    if temperature is not None:
        reading["temperatures"]["显卡"] = temperature


class Monitor:
    """A sampler that keeps a little history for the graphs."""

    def __init__(self, history: int = HISTORY) -> None:
        self.history: collections.deque[tuple[float, float | None, float | None]] = (
            collections.deque(maxlen=history)
        )
        self.last: dict[str, Any] = {}

    def tick(self, include_gpu: bool = True, include_power: bool = True) -> dict[str, Any]:
        reading = sample(include_gpu=include_gpu, include_power=include_power)
        self.last = reading
        self.history.append((reading["at"], reading["cpu"], reading["ram"]))
        return reading

    def series(self) -> list[dict[str, Any]]:
        return [{"at": at, "cpu": cpu, "ram": ram} for at, cpu, ram in self.history]


# Prime the CPU counter so the first real sample is a delta rather than
# the 0.0 that the first call always returns.
_PSUTIL = _psutil()
if _PSUTIL is not None:
    try:
        _PSUTIL.cpu_percent(interval=None)
    except Exception:  # noqa: BLE001 - priming is best effort
        pass
