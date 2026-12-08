"""The pages of the window, and the order they appear in the sidebar."""

from __future__ import annotations

from .automation import AutomationPage
from .control import ControlPage
from .dashboard import DashboardPage
from .maintenance import LogPage, TelemetryPage, UninstallPage, UpdatePage
from .power import PowerPage
from .quickquit import QuickQuitPage
from .schedule import SchedulePage
from .server import ServerPage
from .system import (
    AlertsPage,
    ExternalPage,
    HangPage,
    MonitorPage,
    ThermalPage,
)

__all__ = ["PAGES", "SIDEBAR"]

PAGES = {
    "dashboard": DashboardPage,
    "control": ControlPage,
    "power": PowerPage,
    "schedule": SchedulePage,
    "automation": AutomationPage,
    "server": ServerPage,
    "monitor": MonitorPage,
    "alerts": AlertsPage,
    "thermal": ThermalPage,
    "hang": HangPage,
    "external": ExternalPage,
    "quickquit": QuickQuitPage,
    "update": UpdatePage,
    "log": LogPage,
    "telemetry": TelemetryPage,
    "uninstall": UninstallPage,
}

#: Group title and the pages in it.  Four entries per group at most,
#: which is the shape the macOS build uses too.
SIDEBAR: list[tuple[str, list[str]]] = [
    ("保持清醒", ["dashboard", "control", "power"]),
    ("计划", ["schedule", "automation", "server"]),
    ("系统", ["monitor", "alerts", "thermal", "hang", "external", "quickquit"]),
    ("维护", ["update", "log", "telemetry", "uninstall"]),
]
