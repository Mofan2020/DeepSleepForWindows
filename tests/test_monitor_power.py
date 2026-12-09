"""功耗、温度、以及「监控」和「告警」是两件事。

用户原话：「告警和监控分开，告警只有在监控打开时可用，但开启监控不代表一定
开启告警。」所以这三条要钉住：

* 监控关着时，后台一次也不采样；
* 监控开着、告警关着时，采样照做，但一条提醒也不发；
* 两个都开着，规则才会响。

功耗那条：整机瓦数只有电池的放电速率这一个来源。台式机没有电池，读不到就
写读不到，不编数字。
"""

from __future__ import annotations

import time

from winsleep.core import config as config_mod
from winsleep.core import daemon as daemon_mod
from winsleep.core import monitor as monitor_mod

READING = {
    "at": 0.0,
    "cpu": 99.0,
    "ram": 10.0,
    "disk": 10.0,
    "top_processes": [],
    "gpu": None,
    "temperatures": {},
    "cpu_count": 8,
    "ram_total_gb": 16.0,
    "process_count": 100,
    "power_watts": 12.5,
    "power_online": False,
    "power_note": "",
}


def blank_reading() -> dict:
    """``sample()`` 给出的那份结构，功耗那几格都空着。"""
    return {
        "temperatures": {},
        "power_watts": None,
        "power_online": None,
        "power_source": "",
        "power_note": "",
        "power_parts": {},
        "power_known_total": None,
    }


class FakeMonitor:
    """A stand-in that counts how often it was asked to sample."""

    def __init__(self) -> None:
        self.ticks = 0
        self.last: dict = {}

    def tick(self, include_gpu: bool = True, include_power: bool = True) -> dict:
        self.ticks += 1
        self.last = dict(READING)
        return self.last

    def series(self) -> list[dict]:
        return []


def _daemon(monkeypatch) -> tuple[daemon_mod.Daemon, FakeMonitor]:
    daemon = daemon_mod.Daemon()
    fake = FakeMonitor()
    monkeypatch.setattr(daemon, "_monitor", fake)
    # 采样节流按时间算，把上一次采样推到很久以前。
    daemon._last_sample = time.time() - 3600  # noqa: SLF001
    return daemon, fake


def _config(**fields) -> config_mod.Config:
    return config_mod.Config.from_dict(fields)


class TestMonitoringAndAlertsAreSeparate:
    def test_nothing_is_sampled_while_monitoring_is_off(self, monkeypatch) -> None:
        daemon, fake = _daemon(monkeypatch)

        daemon._run_monitor(_config(monitor_enabled=False, alerts_enabled=True))  # noqa: SLF001

        assert fake.ticks == 0

    def test_sampling_happens_without_alerts(self, monkeypatch) -> None:
        daemon, fake = _daemon(monkeypatch)

        daemon._run_monitor(  # noqa: SLF001
            _config(monitor_enabled=True, alerts_enabled=False)
        )

        assert fake.ticks == 1
        assert daemon._recent_alerts == []  # noqa: SLF001
        assert daemon._server.pending_notes == []  # noqa: SLF001

    def test_alerts_fire_when_both_are_on(self, monkeypatch) -> None:
        daemon, fake = _daemon(monkeypatch)
        rule = {
            "name": "cpu 高",
            "metric": "cpu",
            "operator": ">",
            "threshold": 50,
            "duration_seconds": 0,
            "enabled": True,
        }

        daemon._run_monitor(  # noqa: SLF001
            _config(monitor_enabled=True, alerts_enabled=True, alert_rules=[rule])
        )

        assert fake.ticks == 1
        assert len(daemon._recent_alerts) == 1  # noqa: SLF001

    def test_the_built_in_thresholds_are_alerts_too(self, monkeypatch) -> None:
        """内置阈值也归告警这一侧：监控开着、告警关着时不能响。"""
        daemon, _fake = _daemon(monkeypatch)

        daemon._run_monitor(  # noqa: SLF001
            _config(
                monitor_enabled=True,
                alerts_enabled=False,
                monitor_cpu_percent=50.0,
                monitor_hold_seconds=0,
            )
        )

        assert daemon._recent_alerts == []  # noqa: SLF001


class TestThePowerReading:
    def test_a_discharging_battery_gives_watts(self, monkeypatch) -> None:
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {
                "battery": {"PowerOnline": False, "Discharging": True, "DischargeRate": 12345},
                "thermal": [],
                "note": "",
            },
        )
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_watts"] == 12.3
        assert reading["power_online"] is False

    def test_a_machine_without_a_battery_says_so(self, monkeypatch) -> None:
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {
                "battery": {},
                "thermal": [],
                "note": "这台机器没有电池，Windows 不提供整机功耗",
            },
        )
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_watts"] is None
        assert "没有电池" in reading["power_note"]

    def test_a_thermal_zone_becomes_celsius(self, monkeypatch) -> None:
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {
                "battery": {},
                "thermal": [
                    {"InstanceName": r"ACPI\ThermalZone\TZ01", "CurrentTemperature": 3002},
                ],
                "note": "",
            },
        )
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        # 3002 是十分之一开尔文：300.2 K 就是 27.05 °C，留一位小数。
        assert reading["temperatures"]["ACPI 热区 TZ01"] == 27.1

    def test_a_nonsense_temperature_is_dropped(self, monkeypatch) -> None:
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {
                "battery": {},
                "thermal": [{"InstanceName": "TZ00", "CurrentTemperature": 5}],
                "note": "",
            },
        )
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["temperatures"] == {}


class TestThePartsOfThePower:
    """台式机没有电池，但 CPU 封装、内存、显卡各自报得出瓦数。"""

    def _fake_sources(self, monkeypatch, parts: dict, watts: float | None = 17.7) -> None:
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {"battery": {}, "thermal": [], "note": "这台机器没有电池"},
        )
        from winsleep.core import gpu as gpu_mod
        from winsleep.core import pdh as pdh_mod

        monkeypatch.setattr(
            pdh_mod,
            "read_power",
            lambda: {"parts": parts, "meter_total": None, "source": "Energy Meter", "note": ""},
        )
        monkeypatch.setattr(
            gpu_mod,
            "gpu_power",
            lambda: {"watts": watts, "limit": 170.0} if watts is not None else None,
        )

    def test_the_card_is_added_to_the_parts(self, monkeypatch) -> None:
        self._fake_sources(monkeypatch, {"cpu_pkg": 11.1, "dram": 0.6})
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_parts"]["gpu"] == 17.7
        assert reading["power_parts"]["cpu_pkg"] == 11.1
        # cpu_cores 是 cpu_pkg 的一部分，不能重复算进合计。
        assert reading["power_known_total"] == 29.4

    def test_the_known_total_does_not_count_the_cores_twice(self, monkeypatch) -> None:
        self._fake_sources(monkeypatch, {"cpu_pkg": 11.1, "cpu_cores": 4.8, "dram": 0.6}, watts=None)
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_known_total"] == 11.7

    def test_the_cores_are_used_when_no_package_figure_is_given(self, monkeypatch) -> None:
        self._fake_sources(monkeypatch, {"cpu_cores": 4.8, "dram": 0.6}, watts=None)
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_known_total"] == 5.4

    def test_parts_without_a_battery_are_not_called_the_whole_machine(self, monkeypatch) -> None:
        self._fake_sources(monkeypatch, {"cpu_pkg": 11.1})
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_watts"] is None
        assert "没有电池" in reading["power_note"]
        assert "整机" in reading["power_note"]

    def test_a_power_meter_reading_is_the_whole_machine(self, monkeypatch) -> None:
        """有 EMI 的机器上 Power Meter 报的就是整机，比部件合计更该信。"""
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {"battery": {}, "thermal": [], "note": ""},
        )
        from winsleep.core import gpu as gpu_mod
        from winsleep.core import pdh as pdh_mod

        monkeypatch.setattr(
            pdh_mod,
            "read_power",
            lambda: {"parts": {"cpu_pkg": 9.0}, "meter_total": 34.2, "source": "Power Meter", "note": ""},
        )
        monkeypatch.setattr(gpu_mod, "gpu_power", lambda: None)
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_watts"] == 34.2
        assert reading["power_source"] == "Power Meter"

    def test_the_battery_wins_over_the_parts(self, monkeypatch) -> None:
        """笔记本放电时电池报的就是整机，不用把部件加起来。"""
        monkeypatch.setattr(
            monitor_mod,
            "wmi_readings",
            lambda force=False: {
                "battery": {"PowerOnline": False, "DischargeRate": 9000},
                "thermal": [],
                "note": "",
            },
        )
        from winsleep.core import gpu as gpu_mod
        from winsleep.core import pdh as pdh_mod

        monkeypatch.setattr(
            pdh_mod,
            "read_power",
            lambda: {"parts": {"cpu_pkg": 3.0}, "meter_total": None, "source": "Energy Meter", "note": ""},
        )
        monkeypatch.setattr(gpu_mod, "gpu_power", lambda: None)
        reading = blank_reading()

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["power_watts"] == 9.0
        assert reading["power_source"] == "电池"


class TestThePowerSentence:
    def test_the_parts_are_listed_with_their_names(self) -> None:
        from winsleep.ui.power_text import power_lines

        headline, detail = power_lines(
            {
                "power_watts": None,
                "power_parts": {"cpu_pkg": 11.1, "dram": 0.6, "gpu": 17.7},
                "power_known_total": 29.4,
                "power_note": "没有电池，读不到整机功耗",
                "power_source": "",
            }
        )

        assert headline == "29.4 W"
        assert "CPU 封装 11.1 W" in detail
        assert "内存 0.6 W" in detail
        assert "显卡 17.7 W" in detail
        # 部件合计不是整机，这句话必须留着。
        assert "不算在内" in detail

    def test_nothing_readable_says_so(self) -> None:
        from winsleep.ui.power_text import power_lines

        headline, detail = power_lines(
            {
                "power_watts": None,
                "power_parts": {},
                "power_known_total": None,
                "power_note": "这台机器没有能报功耗的地方",
                "power_source": "",
            }
        )

        assert headline == "读不到"
        assert "没有能报功耗的地方" in detail

    def test_a_whole_machine_number_leads(self) -> None:
        from winsleep.ui.power_text import power_lines

        headline, detail = power_lines(
            {
                "power_watts": 12.3,
                "power_parts": {"cpu_pkg": 3.0, "gpu": 5.0},
                "power_known_total": 8.0,
                "power_note": "",
                "power_source": "电池",
            }
        )

        assert headline == "12.3 W"
        assert "电池" in detail


class TestTheTwoSwitches:
    def test_alerts_enabled_survives_a_round_trip(self) -> None:
        config = config_mod.Config.from_dict({"monitor_enabled": True, "alerts_enabled": True})

        again = config_mod.Config.from_dict(config.to_dict())

        assert again.monitor_enabled is True
        assert again.alerts_enabled is True

    def test_alerts_are_off_by_default(self) -> None:
        config = config_mod.Config()

        assert config.monitor_enabled is False
        assert config.alerts_enabled is False
