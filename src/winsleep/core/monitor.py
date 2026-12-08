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

__all__ = ["Monitor", "sample"]

#: How many samples the graph keeps.
HISTORY = 60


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


def sample(include_gpu: bool = True) -> dict[str, Any]:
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
    return reading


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

    def tick(self, include_gpu: bool = True) -> dict[str, Any]:
        reading = sample(include_gpu=include_gpu)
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
