"""这一轮修的三件事，各钉一条。

* 遥测的注册表类型：``reg.exe`` 认的是 ``REG_DWORD``，表里写的是
  ``dword``，直接大写过去它回「无效语法」，一个值都写不进去。
* 窗口写不了配置文件：文件是后台服务（SYSTEM）建的，普通权限的窗口
  替换它会被拒，改一个开关存不住。窗口要能改请后台服务写。
* 缩放：200% 的屏幕上，字要跟着变大，画布和内边距也要跟着变。

另外，后台的版本要报出来：换了程序文件而正在跑的进程还是旧的，两半不是
一个版本时，窗口得说出来而不是让新页面一片空白。
"""

from __future__ import annotations

import pytest

from winsleep.core import config as config_mod
from winsleep.core import daemon as daemon_mod
from winsleep.core import telemetry
from winsleep.gui.bridge import Bridge
from winsleep.ui import scale
from winsleep.version import __version__


class TestTheRegistryTypes:
    def test_a_short_name_becomes_a_full_one(self) -> None:
        assert telemetry.reg_type_name("dword") == "REG_DWORD"
        assert telemetry.reg_type_name("qword") == "REG_QWORD"
        assert telemetry.reg_type_name("string") == "REG_SZ"

    def test_a_full_name_is_kept(self) -> None:
        assert telemetry.reg_type_name("REG_DWORD") == "REG_DWORD"
        assert telemetry.reg_type_name("reg_sz") == "REG_SZ"

    def test_an_unknown_name_falls_back_to_a_string(self) -> None:
        # 认不出来时宁可写错类型，也不能发出一个 reg.exe 会拒绝的命令。
        assert telemetry.reg_type_name("whatever") == "REG_SZ"


class TestTheVersionIsReported:
    def test_the_daemon_says_which_version_it_is(self) -> None:
        daemon = daemon_mod.Daemon()
        daemon._current_intent = daemon_mod.Intent(plan="balanced")  # noqa: SLF001

        answer = daemon._status()  # noqa: SLF001

        assert answer["ok"] is True
        assert answer["version"] == __version__


class TestTheDaemonKeepsGoing:
    def test_a_failing_round_does_not_take_the_daemon_down(self, monkeypatch) -> None:
        daemon = daemon_mod.Daemon()

        def boom() -> None:
            raise RuntimeError("the power plan call went wrong")

        monkeypatch.setattr(daemon, "_tick", boom)

        # The error is logged, not raised: a round that fails must not
        # end the background half of the program.
        daemon._run_once()  # noqa: SLF001

class TestWhenTheWindowMayNotWrite:
    def test_the_daemon_writes_the_settings_instead(self, tmp_path, monkeypatch) -> None:
        def refused(config, path):
            raise PermissionError("拒绝访问")

        monkeypatch.setattr(config_mod, "save", refused)
        bridge = Bridge(config_path=tmp_path / "config.json")
        written: dict[str, object] = {}

        def fake_request(message, timeout=None):
            written.update(message)
            return {"ok": True}

        monkeypatch.setattr(bridge, "_daemon_request", fake_request)

        answer = bridge.save_config({"idle_seconds": 900})

        assert answer["ok"] is True
        assert written["kind"] == "save_config"
        sent = written["config"]
        assert isinstance(sent, dict)
        assert sent["idle_seconds"] == 900

    def test_the_reason_is_kept_when_nobody_can_write(self, tmp_path, monkeypatch) -> None:
        def refused(config, path):
            raise PermissionError("拒绝访问")

        monkeypatch.setattr(config_mod, "save", refused)
        bridge = Bridge(config_path=tmp_path / "config.json")
        monkeypatch.setattr(bridge, "_daemon_request", lambda message, timeout=None: None)

        answer = bridge.save_config({"idle_seconds": 900})

        assert answer["ok"] is False
        assert "拒绝访问" in answer["message"]
        assert "启动后台服务" in answer["message"]


class TestTheScaling:
    def test_pixels_follow_the_scale(self, monkeypatch) -> None:
        monkeypatch.setattr(scale, "_SCALE", 2.0)
        assert scale.px(10) == 20
        assert scale.px(0) == 1

    def test_a_scale_of_one_changes_nothing(self, monkeypatch) -> None:
        monkeypatch.setattr(scale, "_SCALE", 1.0)
        assert scale.px(18) == 18

    def test_the_scale_is_never_below_one(self, monkeypatch) -> None:
        # 一台 96 DPI 的机器上就是 1.0，不会因为四舍五入变成 0.9 把字缩小。
        monkeypatch.setattr(scale, "_SCALE", 1.0)
        assert scale.scale() == 1.0

    def test_the_scale_is_capped(self) -> None:
        assert scale.set_scale(9.0) == 4.0
        assert scale.set_scale(0.5) == 1.0


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="只在 Windows 上有意义")
def test_the_process_asks_for_dpi_awareness() -> None:
    from winsleep.ui.dpi import make_dpi_aware

    assert make_dpi_aware() != "none"
