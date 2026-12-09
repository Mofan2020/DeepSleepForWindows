"""Tests for the command line.

The command line is the part a user types into, so it has to answer
the same way on every machine, whatever the console code page is.
"""

from __future__ import annotations

import pytest

from winsleep import cli


class TestTheSelfTest:
    """The self test is the guard against an incomplete bundle."""

    def test_it_passes_when_everything_is_there(self, monkeypatch, capsys):
        # The window is Tkinter, and this machine (a Linux runner from
        # an action, or a Python built without Tk) may not have it.
        pytest.importorskip("tkinter")
        assert cli._cmd_selftest(None) == 0
        assert "everything" in capsys.readouterr().out

    def test_it_reports_a_missing_module(self, monkeypatch, capsys):
        import importlib

        real_import = importlib.import_module

        def fake_import(name, *args, **kwargs):
            if name == "psutil":
                raise ImportError("no module named 'psutil'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(importlib, "import_module", fake_import)

        assert cli._cmd_selftest(None) == 1
        out = capsys.readouterr().out
        assert "missing" in out
        assert "psutil" in out

    def test_it_names_every_missing_module(self, monkeypatch, capsys):
        import importlib

        real_import = importlib.import_module

        def fake_import(name, *args, **kwargs):
            if name in ("winsleep.ui.app", "psutil"):
                raise ImportError(f"no module named {name}")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(importlib, "import_module", fake_import)

        assert cli._cmd_selftest(None) == 1
        out = capsys.readouterr().out
        assert "winsleep.ui.app" in out
        assert "psutil" in out


class TestThePowerCommand:
    """``winsleep power`` 是回答「为什么这一栏是空的」的那个命令。"""

    def _run(self, monkeypatch, capsys, reading: dict, extra: list[str] | None = None):
        from winsleep.core import monitor as monitor_mod

        monkeypatch.setattr(monitor_mod, "sample", lambda **kwargs: reading)
        args = cli.build_parser().parse_args(["power", *(extra or [])])
        code = args.func(args)  # noqa: SLF001
        return code, capsys.readouterr().out

    def test_it_prints_the_parts_of_a_desktop(self, monkeypatch, capsys):
        reading = {
            "power_watts": None,
            "power_source": "",
            "power_parts": {"cpu_pkg": 9.8, "dram": 0.4, "gpu": 17.8},
            "power_known_total": 28.0,
            "gpu_power_limit": 170.0,
            "power_note": "没有电池，读不到整机功耗",
            "temperatures": {"显卡": 48, "ACPI 热区 TZ00_0": 27.9},
        }

        code, out = self._run(monkeypatch, capsys, reading)

        assert code == 0
        assert "28 W" in out
        assert "CPU 封装 9.8 W" in out
        assert "170 W" in out
        assert "48 °C" in out

    def test_it_says_why_nothing_can_be_read(self, monkeypatch, capsys):
        reading = {
            "power_watts": None,
            "power_source": "",
            "power_parts": {},
            "power_known_total": None,
            "gpu_power_limit": None,
            "power_note": "只在 Windows 上可用",
            "temperatures": {},
        }

        code, out = self._run(monkeypatch, capsys, reading)

        assert code == 0
        assert "读不到" in out
        assert "只在 Windows 上可用" in out

    def test_json_gives_the_raw_reading(self, monkeypatch, capsys):
        reading = {
            "power_watts": 12.3,
            "power_source": "电池",
            "power_parts": {"cpu_pkg": 3.0},
            "power_known_total": 3.0,
            "gpu_power_limit": None,
            "power_note": "",
            "temperatures": {},
        }

        code, out = self._run(monkeypatch, capsys, reading, ["--json"])

        assert code == 0
        assert "\"power_source\": \"电池\"" in out


class TestTheParser:
    def test_every_command_has_a_handler(self):
        parser = cli.build_parser()
        for name in ("gui", "daemon", "agent", "install", "uninstall",
                     "status", "plans", "lock", "selftest"):
            args = parser.parse_args([name])
            assert callable(args.func), name

    def test_switch_takes_a_plan(self):
        args = cli.build_parser().parse_args(["switch", "节能"])
        assert args.plan == "节能"

    def test_power_can_print_the_raw_reading(self):
        args = cli.build_parser().parse_args(["power", "--json"])
        assert args.func is cli._cmd_power  # noqa: SLF001
        assert args.json is True

    def test_the_version_is_reported(self):
        with pytest.raises(SystemExit) as caught:
            cli.build_parser().parse_args(["--version"])
        assert caught.value.code == 0
