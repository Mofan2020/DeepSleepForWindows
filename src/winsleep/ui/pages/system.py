"""Monitoring, alert rules, temperatures, hung windows and outside change."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Any

from .. import kit
from ..theme import COLORS, SPACE
from .base import Page

__all__ = ["MonitorPage", "AlertsPage", "ThermalPage", "HangPage", "ExternalPage"]

ALERT_METRICS = {
    "cpu": "CPU 占用（%）",
    "ram": "内存占用（%）",
    "disk": "磁盘占用（%）",
    "process_ram": "单进程内存（MB）",
    "gpu": "显卡占用（%）",
    "temp": "温度（°C）",
}


class MonitorPage(Page):
    key = "monitor"
    title = "系统监控"
    subtitle = "CPU、内存、磁盘和占内存最多的进程"
    group = "系统"

    def build(self) -> None:
        live = self.card("实时", "由后台服务每 5 秒采一次；窗口关掉也照样记")

        row = tk.Frame(live.body, bg=COLORS["card"])
        row.pack(fill="x", pady=(0, 12))
        kit.label(row, "打开监控", size=10).pack(side="left")
        kit.sub(row, "只采样，不提醒；提醒在「告警规则」里单独打开").pack(
            side="left", padx=(10, 0)
        )
        self.monitor_switch = kit.Switch(row, False, self._toggle_monitor)
        self.monitor_switch.pack(side="right")

        self.spark = kit.Sparkline(live.body, width=760, height=90)
        self.spark.pack(fill="x")

        grid = tk.Frame(live.body, bg=COLORS["card"])
        grid.pack(fill="x", pady=(12, 0))
        self._meters: dict[str, tk.Canvas] = {}
        self._values: dict[str, tk.Label] = {}
        for index, (key, title) in enumerate(
            (("cpu", "CPU"), ("ram", "内存"), ("disk", "磁盘"), ("gpu", "显卡"))
        ):
            grid.grid_columnconfigure(index, weight=1, uniform="meter")
            frame = tk.Frame(grid, bg=COLORS["card"])
            frame.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 12, 0))
            head = tk.Frame(frame, bg=COLORS["card"])
            head.pack(fill="x")
            kit.sub(head, title).pack(side="left")
            value = kit.label(head, "—", size=10, weight="bold")
            value.pack(side="right")
            meter = kit.Meter(frame, width=150, height=6)
            meter.pack(fill="x", pady=(6, 0))
            self._meters[key] = meter
            self._values[key] = value

        self.summary = kit.sub(live.body, "", wrap=760)
        self.summary.pack(anchor="w", pady=(10, 0))

        top = self.card("占内存最多的进程", "每 5 秒刷新一次")
        self.table = kit.table(
            top.body,
            [("name", "进程", 260), ("pid", "PID", 90), ("rss", "内存 (MB)", 120)],
            height=8,
        )
        self.table._frame.pack(fill="x")  # type: ignore[attr-defined]

        power = self.card("功耗", "整机功耗只有一个来源：电池的放电速率")
        self.power_text = kit.label(power.body, "—", size=12, weight="bold")
        self.power_text.pack(anchor="w")
        self.power_note = kit.sub(power.body, "", wrap=760)
        self.power_note.pack(anchor="w", pady=(6, 0))

    def _toggle_monitor(self, value: bool) -> None:
        self.save(monitor_enabled=bool(value))
        self.app.refresh_now()

    def refresh(self, state: dict[str, Any]) -> None:
        config = self.config
        monitor_on = bool(config.get("monitor_enabled"))
        self.monitor_switch.set(monitor_on)

        monitor = self.intent.get("monitor") or {}

        if not monitor_on:
            self.summary.configure(text="监控没有打开：上面那个开关打开之后，后台每 5 秒采一次。")
            for key in ("cpu", "ram", "disk", "gpu"):
                self._meters[key].set(None)
                self._values[key].configure(text="—")
            self.spark.set_points([])
            self.table.delete(*self.table.get_children())
            self.power_text.configure(text="—")
            self.power_note.configure(text="监控打开之后这里才有数字。")
            return

        if not monitor:
            self.summary.configure(text="后台服务还没有采到数据。它没在运行时这一页是空的。")
            self.power_text.configure(text="—")
            self.power_note.configure(text="")
            return

        for key in ("cpu", "ram", "disk", "gpu"):
            value = monitor.get(key)
            if isinstance(value, int | float) and value >= 0:
                self._meters[key].set(float(value))
                self._values[key].configure(text=f"{value:g}%")
            else:
                self._meters[key].set(None)
                self._values[key].configure(text="读不到")

        history = self.intent.get("monitor_history") or []
        self.spark.set_points(history)

        watts = monitor.get("power_watts")
        note = str(monitor.get("power_note") or "")
        if isinstance(watts, int | float) and watts > 0:
            self.power_text.configure(text=f"{watts:g} W")
            self.power_note.configure(text=note or "电池放电速率换算")
        else:
            self.power_text.configure(text="读不到")
            self.power_note.configure(text=note)

        total = monitor.get("ram_total_gb")
        count = monitor.get("process_count")
        cpus = monitor.get("cpu_count")
        pieces = []
        if cpus:
            pieces.append(f"{cpus} 个逻辑处理器")
        if total:
            pieces.append(f"内存 {total} GB")
        if count:
            pieces.append(f"{count} 个进程")
        self.summary.configure(text=" · ".join(pieces))

        top = monitor.get("top_processes") or []
        self.table.delete(*self.table.get_children())
        for row in top:
            self.table.insert(
                "",
                "end",
                values=(row.get("name", ""), row.get("pid", ""), f"{row.get('rss_mb', 0):g}"),
            )


class AlertsPage(Page):
    key = "alerts"
    title = "告警规则"
    subtitle = "盯住一个数字，超过就提醒；只提醒，不动你的进程"
    group = "系统"

    def build(self) -> None:
        gate = self.card("告警开关", "告警要读监控的数据，所以监控没打开时这里不可用")
        row = tk.Frame(gate.body, bg=COLORS["card"])
        row.pack(fill="x")
        kit.label(row, "打开告警", size=10).pack(side="left")
        self.alerts_switch = kit.Switch(row, False, self._toggle_alerts)
        self.alerts_switch.pack(side="right")
        self.gate_note = kit.tip(gate.body, "", wrap=760)
        self.gate_note.pack(anchor="w", pady=(8, 0))

        thresholds = self.card("内置阈值", "超过阈值并持续一段时间才提醒，不会一抖就响")
        fields = tk.Frame(thresholds.body, bg=COLORS["card"])
        fields.pack(fill="x")
        self._entries: dict[str, tk.Entry] = {}
        for index, (key, title, unit) in enumerate(
            (
                ("monitor_cpu_percent", "CPU 高于", "%"),
                ("monitor_ram_percent", "内存高于", "%"),
                ("monitor_disk_percent", "磁盘高于", "%"),
                ("monitor_hold_seconds", "持续", "秒"),
                ("monitor_process_ram_mb", "单进程内存高于", "MB"),
            )
        ):
            row_index, column = divmod(index, 3)
            cell = tk.Frame(fields, bg=COLORS["card"])
            cell.grid(row=row_index, column=column, sticky="w", padx=(0, 20), pady=4)
            kit.sub(cell, title).pack(side="left")
            entry = kit.entry(cell, "", width=7)
            entry.pack(side="left", padx=6)
            kit.sub(cell, unit).pack(side="left")
            self._entries[key] = entry

        kit.Button(thresholds.body, "保存阈值", self._save_thresholds, kind="primary").pack(
            anchor="w", pady=(10, 0)
        )

        rules = self.card("你的规则")
        self.rule_list = tk.Frame(rules.body, bg=COLORS["card"])
        self.rule_list.pack(fill="x")

        add = self.card("加一条")
        form = tk.Frame(add.body, bg=COLORS["card"])
        form.pack(fill="x")
        form.grid_columnconfigure(1, weight=1)

        kit.sub(form, "名字").grid(row=0, column=0, sticky="w", pady=3)
        self.name = kit.entry(form, "", width=26)
        self.name.grid(row=0, column=1, sticky="w", padx=(10, 0))

        kit.sub(form, "指标").grid(row=1, column=0, sticky="w", pady=3)
        self.metric = kit.combo(
            form, [f"{key} · {value}" for key, value in ALERT_METRICS.items()], width=32
        )
        self.metric.set(f"cpu · {ALERT_METRICS['cpu']}")
        self.metric.grid(row=1, column=1, sticky="w", padx=(10, 0))

        kit.sub(form, "比较").grid(row=2, column=0, sticky="w", pady=3)
        self.operator = kit.combo(form, ["> · 高于", "< · 低于"], width=14)
        self.operator.set("> · 高于")
        self.operator.grid(row=2, column=1, sticky="w", padx=(10, 0))

        kit.sub(form, "阈值").grid(row=3, column=0, sticky="w", pady=3)
        self.threshold = kit.entry(form, "90", width=10)
        self.threshold.grid(row=3, column=1, sticky="w", padx=(10, 0))

        kit.sub(form, "持续（秒）").grid(row=4, column=0, sticky="w", pady=3)
        self.duration = kit.entry(form, "60", width=10)
        self.duration.grid(row=4, column=1, sticky="w", padx=(10, 0))

        kit.Button(add.body, "添加规则", self._add, kind="primary").pack(anchor="w", pady=(10, 0))

        recent = self.card("最近的告警", "")
        self.recent_text = kit.label(recent.body, "还没有告警。", tone="sub", size=9, wrap=780)
        self.recent_text.pack(anchor="w", fill="x")
        kit.Button(recent.body, "清空", self._clear, kind="quiet").pack(anchor="w", pady=(10, 0))

    def _toggle_alerts(self, value: bool) -> None:
        """开关告警。

        打开告警之前要有监控：规则读的就是采样，没有采样的时候「打开告警」
        只是一句话，什么也不会发生，那比关着更让人糊涂。
        """
        if value and not self.config.get("monitor_enabled"):
            self.alerts_switch.set(False)
            self.notify("先到「系统监控」把监控打开，告警要读它的数据", "bad")
            return
        result = self.save(alerts_enabled=bool(value))
        if not result.get("ok"):
            self.notify(result.get("message", "没保存"), "bad")
        self.app.refresh_now()

    def _save_thresholds(self) -> None:
        fields: dict[str, Any] = {}
        for key, entry in self._entries.items():
            text = entry.get().strip()
            if not text:
                continue
            try:
                number = float(text)
            except ValueError:
                self.notify(f"{key} 要填数字", "bad")
                return
            fields[key] = (
                int(number)
                if key in ("monitor_hold_seconds", "monitor_process_ram_mb")
                else number
            )
        result = self.save(**fields)
        if result.get("ok"):
            self.notify("已保存", "good")
        else:
            self.notify(result.get("message", "没保存"), "bad")

    def _add(self) -> None:
        name = self.name.get().strip()
        if not name:
            self.notify("规则要有名字", "bad")
            return
        try:
            threshold = float(self.threshold.get() or 0)
            duration = int(float(self.duration.get() or 0))
        except ValueError:
            self.notify("阈值和持续时间要填数字", "bad")
            return
        rule = {
            "name": name,
            "metric": self.metric.get().split(" · ", 1)[0],
            "operator": self.operator.get().split(" · ", 1)[0],
            "threshold": threshold,
            "duration_seconds": duration,
            "enabled": True,
        }
        rules = list(self.config.get("alert_rules") or [])
        rules.append(rule)
        result = self.save(alert_rules=rules)
        if result.get("ok"):
            self.notify("已添加", "good")
            self.name.delete(0, "end")
            self.app.refresh_now()
        else:
            self.notify(result.get("message", "没保存"), "bad")

    def _remove(self, index: int) -> None:
        rules = list(self.config.get("alert_rules") or [])
        if 0 <= index < len(rules):
            del rules[index]
            self.save(alert_rules=rules)
            self.app.refresh_now()

    def _clear(self) -> None:
        result = self.bridge.clear_alerts()
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")
        self.app.refresh_now()

    def refresh(self, state: dict[str, Any]) -> None:
        config = self.config
        monitor_on = bool(config.get("monitor_enabled"))
        alerts_on = bool(config.get("alerts_enabled"))
        if getattr(self, "_gate", None) != (monitor_on, alerts_on):
            self._gate = (monitor_on, alerts_on)
            self.alerts_switch.set(alerts_on and monitor_on)
            self.alerts_switch.set_enabled(monitor_on)
            if not monitor_on:
                text = (
                    "监控没在跑：告警规则读的就是监控的数据，所以这里先停着。"
                    "先到「系统监控」把监控打开。"
                )
            elif not alerts_on:
                text = "监控在跑，但告警是关的：只记数字，不提醒。"
            else:
                text = "告警开着：超过阈值并持续一段时间才提醒，只弹提示，不动你的进程。"
            self.gate_note.configure(text=text)
        for key, entry in self._entries.items():
            if entry.focus_get() is entry:
                continue
            value = config.get(key)
            if value is None:
                continue
            entry.delete(0, "end")
            entry.insert(0, f"{value:g}" if isinstance(value, float) else str(value))

        rules = list(self.config.get("alert_rules") or [])
        signature = tuple((rule.get("name"), rule.get("threshold")) for rule in rules)
        if getattr(self, "_signature", None) != signature:
            self._signature = signature
            for child in self.rule_list.winfo_children():
                child.destroy()
            if not rules:
                kit.sub(self.rule_list, "还没有自定义规则。内置阈值在「系统监控」里打开。").pack(
                    anchor="w"
                )
            for index, rule in enumerate(rules):
                row = tk.Frame(self.rule_list, bg=COLORS["card_alt"])
                row.pack(fill="x", pady=2)
                text = tk.Frame(row, bg=COLORS["card_alt"])
                text.pack(side="left", fill="x", expand=True, padx=8, pady=6)
                kit.label(text, str(rule.get("name", "")), size=10).pack(anchor="w")
                kit.sub(text, _describe_rule(rule), wrap=650).pack(anchor="w")
                kit.Button(row, "删除", lambda i=index: self._remove(i), kind="quiet").pack(
                    side="right", padx=6
                )

        alerts = self.intent.get("alerts") or []
        if alerts:
            import time

            lines = []
            for alert in reversed(alerts[-10:]):
                try:
                    stamp = time.strftime("%m-%d %H:%M", time.localtime(float(alert.get("at", 0))))
                except (TypeError, ValueError, OSError):
                    stamp = "—"
                lines.append(f"{stamp}  {alert.get('text', '')}")
            self.recent_text.configure(text="\n".join(lines))
        else:
            self.recent_text.configure(text="还没有告警。")


def _describe_rule(rule: dict[str, Any]) -> str:
    metric = ALERT_METRICS.get(str(rule.get("metric", "")), str(rule.get("metric", "")))
    operator = "高于" if rule.get("operator") == ">" else "低于"
    threshold = rule.get("threshold", 0)
    duration = int(rule.get("duration_seconds", 0) or 0)
    hold = f"，持续 {duration} 秒" if duration else ""
    return f"{metric} {operator} {threshold:g}{hold}"


class ThermalPage(Page):
    key = "thermal"
    title = "温度"
    subtitle = "能读到什么就显示什么"
    group = "系统"

    def build(self) -> None:
        card = self.card("传感器")
        self.sensors = tk.Frame(card.body, bg=COLORS["card"])
        self.sensors.pack(fill="x")
        self.note = kit.tip(card.body, "", wrap=780)
        self.note.pack(anchor="w", pady=(10, 0))
        self.note.configure(
            text=(
                "Windows 没有统一的温度接口，这里能试的是两条：NVIDIA 驱动报的显卡温度，"
                "和主板通过 ACPI 暴露的热区（有没有、叫什么名，各机型不一样，有的还需要"
                "管理员权限）。读不到就写读不到，不造数字。"
                "CPU 核心温度在多数机器上只能靠厂商驱动或第三方内核驱动拿，本程序不装驱动。"
            )
        )
        kit.Button(card.body, "重新读取", self.app.refresh_now, kind="ghost").pack(
            anchor="w", pady=(10, 0)
        )

        power = self.card("功耗")
        self.power_text = kit.label(power.body, "—", size=12, weight="bold")
        self.power_text.pack(anchor="w")
        self.power_note = kit.sub(power.body, "", wrap=760)
        self.power_note.pack(anchor="w", pady=(6, 0))

    def refresh(self, state: dict[str, Any]) -> None:
        monitor = self.intent.get("monitor") or {}
        watts = monitor.get("power_watts")
        if isinstance(watts, int | float) and watts > 0:
            self.power_text.configure(text=f"{watts:g} W")
        else:
            self.power_text.configure(text="读不到")
        self.power_note.configure(
            text=str(
                monitor.get("power_note")
                or "打开「系统监控」之后这里才有数字。"
            )
        )

        for child in self.sensors.winfo_children():
            child.destroy()
        temperatures = monitor.get("temperatures") or {}
        if not temperatures:
            kit.label(self.sensors, "本机没有可读的温度传感器", tone="warn", size=11).pack(anchor="w")
            return
        for name, value in temperatures.items():
            row = tk.Frame(self.sensors, bg=COLORS["card"])
            row.pack(fill="x", pady=3)
            kit.label(row, str(name), size=10).pack(side="left")
            kit.label(row, f"{value} °C", size=11, weight="bold").pack(side="right")


class HangPage(Page):
    key = "hang"
    title = "未响应应用"
    subtitle = "窗口超过五秒没有回应，Windows 就是这样判定的"
    group = "系统"

    def build(self) -> None:
        card = self.card("现在的列表", "每 15 秒由后台代理扫一次")
        self.list = tk.Frame(card.body, bg=COLORS["card"])
        self.list.pack(fill="x")
        kit.Button(card.body, "重新扫描", self.app.refresh_now, kind="ghost").pack(
            anchor="w", pady=(10, 0)
        )

    def _kill(self, pid: int, title: str) -> None:
        if not messagebox.askyesno(
            "结束进程",
            f"结束「{title}」？\n没有保存的内容会丢失。",
            parent=self,
        ):
            return
        import psutil

        try:
            psutil.Process(pid).kill()
            self.notify("已结束", "good")
        except Exception as exc:  # noqa: BLE001
            self.notify(f"没能结束：{exc}", "bad")
        self.app.refresh_now()

    def refresh(self, state: dict[str, Any]) -> None:
        rows = self.intent.get("hung") or []
        signature = tuple((row.get("pid"), row.get("title")) for row in rows)
        if getattr(self, "_signature", None) == signature:
            return
        self._signature = signature
        for child in self.list.winfo_children():
            child.destroy()
        if not rows:
            kit.sub(self.list, "现在没有未响应的窗口。").pack(anchor="w")
            return
        for row in rows:
            frame = tk.Frame(self.list, bg=COLORS["card_alt"])
            frame.pack(fill="x", pady=2)
            text = tk.Frame(frame, bg=COLORS["card_alt"])
            text.pack(side="left", fill="x", expand=True, padx=8, pady=6)
            kit.label(text, str(row.get("title", "")), size=10).pack(anchor="w")
            kit.sub(
                text, f"{row.get('name', '')} · PID {row.get('pid', '')}", wrap=600
            ).pack(anchor="w")
            kit.Button(
                frame,
                "结束",
                lambda pid=row.get("pid"), title=row.get("title"): self._kill(int(pid or 0), str(title)),
                kind="danger",
            ).pack(side="right", padx=6)


class ExternalPage(Page):
    key = "external"
    title = "外部活动"
    subtitle = "电源计划被别人改过没有，以及可能来抢的程序"
    group = "系统"

    def build(self) -> None:
        self.conflict = kit.label(self.body, "", tone="warn", size=10, wrap=780)
        self.conflict.pack(anchor="w", pady=(0, SPACE["sm"]))

        card = self.card("计划变更记录", "每五秒核对一次；发现不是本程序改的就记一行")
        self.table = kit.table(
            card.body,
            [("at", "时间", 140), ("from", "从", 260), ("to", "到", 260), ("by", "来源", 140)],
            height=10,
        )
        self.table._frame.pack(fill="x")  # type: ignore[attr-defined]

        rivals = self.card("可能抢占电源计划的程序", "这些程序都改电源计划，看到它们在跑就留意一下")
        self.rivals = kit.label(rivals.body, "正在检查…", tone="sub", size=9, wrap=760)
        self.rivals.pack(anchor="w")

    def refresh(self, state: dict[str, Any]) -> None:
        intent = self.intent
        conflict = str(intent.get("conflict") or "")
        self.conflict.configure(text=conflict)

        rows = intent.get("audit") or []
        current = tuple((row.get("at"), row.get("to")) for row in rows)
        if getattr(self, "_signature", None) != current:
            self._signature = current
            import time

            self.table.delete(*self.table.get_children())
            for row in reversed(rows):
                try:
                    stamp = time.strftime("%m-%d %H:%M:%S", time.localtime(float(row.get("at", 0))))
                except (TypeError, ValueError, OSError):
                    stamp = "—"
                self.table.insert(
                    "", "end", values=(stamp, row.get("from", ""), row.get("to", ""), row.get("by", ""))
                )

        if getattr(self, "_rivals_loaded", False) is False:
            self._rivals_loaded = True
            self.app.run_async(self._find_rivals, self._show_rivals)

    def _find_rivals(self) -> dict[str, Any]:
        names = [
            "ProcessLasso.exe",
            "ProcessGovernor.exe",
            "prio.exe",
            "ThrottleStop.exe",
            "XTU.exe",
            "BatteryBar.exe",
            "ArmouryCrate.exe",
            "MyASUS.exe",
        ]
        found: list[str] = []
        try:
            import psutil

            running = {p.info.get("name", "").lower() for p in psutil.process_iter(["name"])}
        except Exception:  # noqa: BLE001
            running = set()
        for name in names:
            if name.lower() in running:
                found.append(name)
        return {"found": found}

    def _show_rivals(self, result: dict[str, Any] | None) -> None:
        found = (result or {}).get("found") or []
        if found:
            self.rivals.configure(text="正在运行：" + "、".join(found))
        else:
            self.rivals.configure(text="现在没有发现这些程序在运行。")
