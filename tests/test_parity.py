"""Tests for what 0.6.0 added: alerts, wake-ups, quick quit, the sampler.

Everything here is plain Python, so it runs on any machine - the
Windows-only parts (the task scheduler, the Win32 calls) are reached
through functions this module does not call.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from winsleep.core import alerts, monitor, quickquit, wake
from winsleep.core import config as config_mod

# ------------------------------------------------------------------ config


def test_the_new_settings_survive_a_round_trip(tmp_path: Path) -> None:
    config = config_mod.Config(
        display_keep_awake=True,
        sleep_until=1234.5,
        monitor_enabled=True,
        monitor_cpu_percent=70.0,
        alert_rules=[
            alerts.AlertRule("温度过高", "temp", ">", 85.0, 30),
        ],
        wake_entries=[
            wake.WakeEntry("abc123", "07:30", [0, 1, 2, 3, 4], note="工作日"),
            wake.WakeEntry("def456", "06:00", [], "2026-12-20"),
        ],
        quick_quit_targets=("game.exe",),
        quick_quit_hotkey="Ctrl+Alt+F9",
        last_page="monitor",
    )
    path = tmp_path / "config.json"
    config_mod.save(config, path)
    back = config_mod.load(path)

    assert back.display_keep_awake is True
    assert back.sleep_until == 1234.5
    assert back.monitor_cpu_percent == 70.0
    assert back.alert_rules[0].metric == "temp"
    assert len(back.wake_entries) == 2
    assert back.wake_entries[0].weekdays == [0, 1, 2, 3, 4]
    assert back.quick_quit_targets == ("game.exe",)
    assert back.quick_quit_hotkey == "Ctrl+Alt+F9"
    assert back.last_page == "monitor"


def test_a_broken_alert_rule_does_not_take_the_config_with_it(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        '{"alert_rules": [3, {"name": "x", "metric": "nonsense"}], "wake_entries": "no"}',
        encoding="utf-8",
    )
    config = config_mod.load(path)
    assert len(config.alert_rules) == 1
    assert config.alert_rules[0].metric == "cpu", "an unknown metric falls back to a known one"
    assert config.wake_entries == []


# ------------------------------------------------------------------ alerts


def test_an_alert_only_fires_after_the_threshold_has_held() -> None:
    engine = alerts.AlertEngine(cooldown_seconds=0)
    rule = alerts.AlertRule("CPU 过载", "cpu", ">", 80, duration_seconds=30)
    reading = {"cpu": 95}

    assert engine.evaluate(reading, [rule], now=1000.0) == []
    assert engine.evaluate(reading, [rule], now=1010.0) == []
    fired = engine.evaluate(reading, [rule], now=1031.0)
    assert len(fired) == 1
    assert fired[0]["name"] == "CPU 过载"


def test_a_dip_below_the_threshold_starts_the_clock_again() -> None:
    engine = alerts.AlertEngine(cooldown_seconds=0)
    rule = alerts.AlertRule("CPU 过载", "cpu", ">", 80, duration_seconds=30)

    engine.evaluate({"cpu": 95}, [rule], now=1000.0)
    engine.evaluate({"cpu": 10}, [rule], now=1010.0)
    assert engine.evaluate({"cpu": 95}, [rule], now=1020.0) == []
    assert len(engine.evaluate({"cpu": 95}, [rule], now=1051.0)) == 1


def test_the_cooldown_stops_a_permanent_condition_from_shouting() -> None:
    engine = alerts.AlertEngine(cooldown_seconds=300)
    rule = alerts.AlertRule("内存过载", "ram", ">", 90, duration_seconds=0)
    reading = {"ram": 99}

    assert len(engine.evaluate(reading, [rule], now=1000.0)) == 1
    assert engine.evaluate(reading, [rule], now=1100.0) == []
    assert len(engine.evaluate(reading, [rule], now=1301.0)) == 1


def test_a_metric_that_cannot_be_read_never_fires() -> None:
    engine = alerts.AlertEngine(cooldown_seconds=0)
    rule = alerts.AlertRule("温度", "temp", ">", 80, duration_seconds=0)
    assert engine.evaluate({"temperatures": {}}, [rule], now=1000.0) == []


def test_the_built_in_thresholds_are_ordinary_rules() -> None:
    rules = alerts.implicit_rules(True, 85, 90, 0, 60, 0)
    metrics = [rule.metric for rule in rules]
    assert metrics == ["cpu", "ram"], "a zero threshold means the rule is off"
    assert alerts.implicit_rules(False, 85, 90, 90, 60, 4096) == []


def test_a_process_rule_reads_the_biggest_process() -> None:
    engine = alerts.AlertEngine(cooldown_seconds=0)
    rule = alerts.AlertRule("单进程内存", "process_ram", ">", 2048, 0)
    reading = {"top_processes": [{"rss_mb": 512.0}, {"rss_mb": 4096.0}]}
    fired = engine.evaluate(reading, [rule], now=1000.0)
    assert fired and fired[0]["value"] == 4096.0


# ------------------------------------------------------------------ wake-ups


def test_a_weekly_wake_up_lands_on_one_of_its_days() -> None:
    entry = wake.WakeEntry("a1", "07:30", [2, 4])  # Wednesday and Friday
    monday = dt.datetime(2026, 12, 7, 9, 0)  # a Monday
    moment = wake.next_occurrence(entry, now=monday)
    assert moment is not None
    assert moment.strftime("%H:%M") == "07:30"
    assert moment.weekday() in (2, 4)
    assert moment > monday


def test_a_one_time_wake_up_in_the_past_is_not_scheduled() -> None:
    entry = wake.WakeEntry("b2", "06:00", [], "2020-01-01")
    assert wake.next_occurrence(entry, now=dt.datetime(2026, 1, 1)) is None


def test_an_entry_needs_a_time_and_something_to_repeat_on() -> None:
    assert wake.WakeEntry("", "07:30", [0]).validate() is not None
    assert wake.WakeEntry("c3", "25:00", [0]).validate() is not None
    assert wake.WakeEntry("c3", "07:30", []).validate() is not None, "no days and no date"
    assert wake.WakeEntry("c3", "07:30", [0]).validate() is None


def test_the_task_xml_asks_windows_to_wake_the_machine() -> None:
    entry = wake.WakeEntry("d4", "07:30", [0, 1, 2, 3, 4], note="工作日")
    xml = wake.build_xml(entry, Path(r"C:\Program Files\DSFW\DeepSleepForWindows.exe"), "wake")

    assert "<WakeToRun>true</WakeToRun>" in xml
    assert "<ScheduleByWeek>" in xml
    for tag in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
        assert f"<{tag}" in xml
    assert "Saturday" not in xml
    assert "07:30:00" in xml
    assert wake.task_name(entry) == "DeepSleepForWindows-Wake-d4"


def test_a_one_time_wake_up_uses_a_time_trigger() -> None:
    entry = wake.WakeEntry("e5", "06:15", [], "2099-01-02")
    xml = wake.build_xml(entry, Path(r"C:\app.exe"), "wake")
    assert "<TimeTrigger>" in xml
    assert "2099-01-02T06:15:00" in xml
    assert "<ScheduleByWeek>" not in xml


# --------------------------------------------------------------- quick quit


def test_a_hotkey_is_read_into_something_register_hot_key_understands() -> None:
    modifiers, key = quickquit.parse_hotkey("Ctrl+Alt+Q")
    assert modifiers & quickquit.MOD_CONTROL
    assert modifiers & quickquit.MOD_ALT
    assert key == ord("Q")


def test_a_hotkey_without_a_modifier_is_refused() -> None:
    try:
        quickquit.parse_hotkey("Q")
    except ValueError as exc:
        assert "Ctrl" in str(exc)
    else:  # pragma: no cover - the failure is the point
        raise AssertionError("a bare key must not be accepted")


def test_an_unknown_key_is_named_in_the_error() -> None:
    try:
        quickquit.parse_hotkey("Ctrl+Alt+Nonsense")
    except ValueError as exc:
        assert "NONSENSE" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("an unknown key must not be accepted")


def test_the_hotkey_reads_back_the_way_it_was_written() -> None:
    modifiers, key = quickquit.parse_hotkey("Ctrl+Shift+F9")
    assert quickquit.format_hotkey(modifiers, key) == "Ctrl+Shift+F9"


def test_system_processes_are_never_a_quick_quit_target() -> None:
    assert "explorer.exe" in quickquit.CRITICAL
    assert "svchost.exe" in quickquit.CRITICAL


def test_quick_quit_with_an_empty_list_does_nothing() -> None:
    result = quickquit.kill_targets([], dry_run=True)
    assert result["ok"] is True
    assert result["killed"] == []


# ------------------------------------------------------------------ monitor


def test_a_reading_has_the_numbers_the_pages_ask_for() -> None:
    reading = monitor.sample(include_gpu=False)
    for key in ("at", "cpu", "ram", "disk", "top_processes", "temperatures", "process_count"):
        assert key in reading
    if reading["cpu"] is not None:
        assert 0.0 <= reading["cpu"] <= 100.0
    if reading["ram"] is not None:
        assert 0.0 <= reading["ram"] <= 100.0


def test_the_monitor_keeps_a_short_history() -> None:
    sampler = monitor.Monitor(history=3)
    for _ in range(5):
        sampler.tick(include_gpu=False)
    assert len(sampler.series()) == 3
