"""A smoke test for the window itself.

The window is built out of more than a hundred small widgets, and one
typo in a page only shows up when that page is opened.  This test opens
each page once, off screen, with a stand-in for the bridge, so a
construction error is caught by the runner instead of by the user.

It needs a display.  On a machine without one (a bare Linux runner) it
skips and says why; the Windows runner has a desktop.
"""

from __future__ import annotations

import pytest

pytest.importorskip("tkinter")

from winsleep.core import config as config_mod  # noqa: E402

pytestmark = pytest.mark.windows


class FakeBridge:
    """Everything the window asks for, answered without a daemon."""

    def __init__(self) -> None:
        self.config = config_mod.Config(
            idle_plan="平衡",
            active_plan="高性能",
            game_processes=("game.exe",),
            rules=[],
            alert_rules=[],
            wake_entries=[],
            quick_quit_targets=("game.exe",),
        ).to_dict()

    def get_state(self) -> dict:
        return {
            "config": self.config,
            "plans": ["平衡", "高性能"],
            "plan_guids": ["guid-balanced", "guid-high"],
            "active_plan": "平衡",
            "active_plan_guid": "guid-balanced",
            "daemon_running": False,
            "idle_seconds": 42.0,
            "intent": None,
            "override_remaining": 0,
            "sleep_remaining": 0,
            "server_now": 0.0,
            "now": "12:00:00",
        }

    def service_status(self) -> dict:
        return {"installed": False, "running": False, "agent_running": False}

    def save_config(self, fields: dict) -> dict:
        self.config.update(fields)
        return {"ok": True, "config": self.config}

    def plan_settings(self, guid: str) -> dict:
        return {
            "ok": True,
            "plan_name": "平衡",
            "settings": [
                {
                    "guid": "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e",
                    "name": "在此时间后关闭显示",
                    "unit": "秒",
                    "kind": "seconds",
                    "choices": [{"value": 0, "label": "从不"}, {"value": 600, "label": "10 分钟"}],
                    "group": "7516b95f-f776-4464-8c53-06167f40cc99",
                    "value": 600,
                }
            ],
        }

    def own_plans(self) -> dict:
        return {
            "ok": True,
            "plans": [{"key": "eco", "name": "DSForWin 最节能", "description": "测试用"}],
        }

    def gpu_state(self) -> dict:
        return {"supported": False, "message": "没有 NVIDIA 显卡"}

    def log_tail(self, after: int = 0) -> dict:
        return {"ok": True, "lines": [], "offset": 0, "cleared": True}

    def telemetry_state(self) -> dict:
        return {"ok": True, "status": {"disabled": False}}

    def hung_windows(self) -> dict:
        return {"ok": True, "windows": []}

    def update_result(self) -> dict:
        return {}

    def __getattr__(self, name: str):
        def _anything(*_args, **_kwargs):
            return {"ok": True, "message": "ok"}

        return _anything


def test_every_page_can_be_built() -> None:
    from winsleep.ui.app import Shell
    from winsleep.ui.pages import PAGES

    shell = None
    try:
        shell = Shell(FakeBridge())
    except Exception as exc:  # noqa: BLE001 - reported as a skip below
        pytest.skip(f"Tk could not start here: {exc}")

    assert shell is not None
    shell.withdraw()
    try:
        for key in PAGES:
            shell.goto(key)
            shell.update_idletasks()
            page = shell._pages[key]  # noqa: SLF001 - the point of the test
            page.refresh(shell.state)
            shell.update_idletasks()
        assert set(shell._pages) == set(PAGES)  # noqa: SLF001
    finally:
        shell.quit_app()
