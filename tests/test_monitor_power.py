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
        reading: dict = {"temperatures": {}, "power_watts": None, "power_online": None, "power_note": ""}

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
        reading: dict = {"temperatures": {}, "power_watts": None, "power_online": None, "power_note": ""}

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
        reading: dict = {"temperatures": {}, "power_watts": None, "power_online": None, "power_note": ""}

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
        reading: dict = {"temperatures": {}, "power_watts": None, "power_online": None, "power_note": ""}

        monitor_mod._read_power(reading)  # noqa: SLF001

        assert reading["temperatures"] == {}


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
