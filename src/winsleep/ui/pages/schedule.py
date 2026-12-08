"""Timed sleep and planned wake-ups."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .. import kit
from ..theme import COLORS
from .base import Page

__all__ = ["SchedulePage"]

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


class SchedulePage(Page):
    key = "schedule"
    title = "定时与唤醒"
    subtitle = "到点睡觉，到点醒来"
    group = "计划"

    def build(self) -> None:
        countdown = self.card("倒计时睡眠", "从现在开始算，关机重开也不会忘记")
        row = tk.Frame(countdown.body, bg=COLORS["card"])
        row.pack(fill="x")
        kit.sub(row, "等").pack(side="left")
        self.countdown_entry = kit.entry(row, "30", width=6)
        self.countdown_entry.pack(side="left", padx=6)
        kit.sub(row, "分钟").pack(side="left")
        kit.Button(row, "开始", self._start_countdown, kind="primary").pack(
            side="left", padx=(12, 0)
        )
        kit.Button(row, "取消", self._cancel_countdown, kind="quiet").pack(
            side="left", padx=(8, 0)
        )
        self.countdown_state = kit.sub(countdown.body, "", wrap=700)
        self.countdown_state.pack(anchor="w", pady=(8, 0))

        clock = self.card("定时睡眠", "按钟点睡一次；到点由计划任务执行")
        row2 = tk.Frame(clock.body, bg=COLORS["card"])
        row2.pack(fill="x")
        kit.sub(row2, "时间").pack(side="left")
        self.clock_entry = kit.entry(row2, "23:00", width=8)
        self.clock_entry.pack(side="left", padx=6)
        kit.sub(row2, "日期（可留空，表示下一次）").pack(side="left", padx=(8, 6))
        self.date_entry = kit.entry(row2, "", width=12)
        self.date_entry.pack(side="left")
        kit.Button(row2, "设置", self._schedule_sleep, kind="primary").pack(
            side="left", padx=(12, 0)
        )
        kit.Button(row2, "取消", self._cancel_sleep, kind="quiet").pack(
            side="left", padx=(8, 0)
        )

        wake = self.card("定时唤醒", "到点叫醒机器，关机状态下也能唤醒")
        add = tk.Frame(wake.body, bg=COLORS["card"])
        add.pack(fill="x")
        kit.sub(add, "时间").pack(side="left")
        self.wake_time = kit.entry(add, "07:30", width=8)
        self.wake_time.pack(side="left", padx=(6, 12))
        kit.sub(add, "备注").pack(side="left")
        self.wake_note = kit.entry(add, "", width=18)
        self.wake_note.pack(side="left", padx=(6, 12))
        kit.Button(add, "添加", self._add_wake, kind="primary").pack(side="left")

        days = tk.Frame(wake.body, bg=COLORS["card"])
        days.pack(fill="x", pady=(10, 0))
        kit.sub(days, "每周哪几天（不选＝只一次，用下面的日期）").pack(side="left", padx=(0, 12))
        self._day_vars: list[tk.BooleanVar] = []
        for name in WEEKDAYS:
            var = tk.BooleanVar(value=False)
            self._day_vars.append(var)
            box = tk.Checkbutton(
                days,
                text=name,
                variable=var,
                bg=COLORS["card"],
                fg=COLORS["text"],
                activebackground=COLORS["card"],
                activeforeground=COLORS["text"],
                selectcolor=COLORS["input"],
                font=(kit.FONT.family, 9),
                bd=0,
                highlightthickness=0,
            )
            box.pack(side="left", padx=(0, 4))

        date_row = tk.Frame(wake.body, bg=COLORS["card"])
        date_row.pack(fill="x", pady=(8, 0))
        kit.sub(date_row, "一次性唤醒的日期").pack(side="left")
        self.wake_date = kit.entry(date_row, "", width=14)
        self.wake_date.pack(side="left", padx=(8, 0))
        kit.sub(date_row, "格式 YYYY-MM-DD").pack(side="left", padx=(8, 0))

        self.wake_list = tk.Frame(wake.body, bg=COLORS["card"])
        self.wake_list.pack(fill="x", pady=(12, 0))
        self.wake_state = kit.sub(wake.body, "", wrap=760)
        self.wake_state.pack(anchor="w", pady=(8, 0))

        note = self.card("说明")
        kit.tip(
            note.body,
            "定时唤醒靠的是 Windows 计划任务里的「唤醒计算机运行此任务」。"
            "如果机器连着会睡眠的硬盘或者主板不支持唤醒定时器，它醒不来，这不是程序能改的。"
            "计划任务由后台服务登记，窗口关掉也有效。",
            wrap=760,
        ).pack(anchor="w")

    # -- actions -----------------------------------------------------------

    def _start_countdown(self) -> None:
        try:
            minutes = int(float(self.countdown_entry.get() or 0))
        except ValueError:
            self.notify("分钟数要是数字", "bad")
            return
        if minutes <= 0:
            self.notify("分钟数要大于 0", "bad")
            return
        result = self.bridge.set_sleep_countdown(minutes)
        self.notify(result.get("message", "已设置"), "good" if result.get("ok") else "bad")
        self.app.refresh_now()

    def _cancel_countdown(self) -> None:
        self.bridge.set_sleep_countdown(0)
        self.notify("已取消倒计时睡眠")
        self.app.refresh_now()

    def _schedule_sleep(self) -> None:
        clock = self.clock_entry.get().strip()
        date = self.date_entry.get().strip().replace("-", "/")
        if not clock:
            self.notify("先填时间", "bad")
            return
        self.app.run_async(
            lambda: self.bridge.schedule_sleep(clock, date), self._schedule_done
        )

    def _schedule_done(self, result: dict[str, Any] | None) -> None:
        if result and result.get("ok"):
            self.notify("已设置定时睡眠", "good")
        else:
            self.notify((result or {}).get("message", "没设置成功"), "bad")

    def _cancel_sleep(self) -> None:
        self.app.run_async(self.bridge.cancel_schedule, self._schedule_done)

    def _add_wake(self) -> None:
        time_text = self.wake_time.get().strip()
        days = [index for index, var in enumerate(self._day_vars) if var.get()]
        date = self.wake_date.get().strip()
        note = self.wake_note.get().strip()
        if days and date:
            self.notify("每周重复和一次性日期只能选一样", "bad")
            return
        if not days and not date:
            self.notify("选几天，或者填一个日期", "bad")
            return
        result = self.bridge.add_wake(time_text, days, date, note)
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")
        if result.get("ok"):
            self.wake_note.delete(0, "end")
            self.wake_date.delete(0, "end")
        self.app.refresh_now()

    def _remove_wake(self, entry_id: str) -> None:
        result = self.bridge.remove_wake(entry_id)
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")
        self.app.refresh_now()

    def _toggle_wake(self, entry_id: str, value: bool) -> None:
        self.bridge.toggle_wake(entry_id, value)
        self.app.refresh_now()

    # -- refresh -----------------------------------------------------------

    def refresh(self, state: dict[str, Any]) -> None:
        remaining = int(state.get("sleep_remaining") or 0)
        if remaining > 0:
            self.countdown_state.configure(
                text=f"还有 {remaining // 60} 分钟 {remaining % 60} 秒进入睡眠"
            )
        else:
            self.countdown_state.configure(text="现在没有倒计时睡眠。")

        entries = list(self.config.get("wake_entries") or [])
        signature = tuple((entry.get("id"), entry.get("enabled")) for entry in entries)
        if getattr(self, "_wake_signature", None) != signature:
            self._wake_signature = signature
            self._rebuild_wake_list(entries)

        tasks = set(self.intent.get("wake_tasks") or [])
        if entries:
            missing = [entry for entry in entries if entry.get("enabled") and entry.get("id") not in tasks]
            if missing:
                self.wake_state.configure(
                    text=f"有 {len(missing)} 条唤醒还没登记成计划任务，后台服务在跑的话 5 秒内会补上。"
                )
            else:
                self.wake_state.configure(text="全部唤醒都已经登记在 Windows 计划任务里。")
        else:
            self.wake_state.configure(text="")

    def _rebuild_wake_list(self, entries: list[dict[str, Any]]) -> None:
        for child in self.wake_list.winfo_children():
            child.destroy()
        if not entries:
            kit.sub(self.wake_list, "还没有定时唤醒。").pack(anchor="w")
            return
        for entry in entries:
            row = tk.Frame(self.wake_list, bg=COLORS["card_alt"])
            row.pack(fill="x", pady=2)
            text = tk.Frame(row, bg=COLORS["card_alt"])
            text.pack(side="left", padx=8, pady=6)
            kit.label(text, _describe(entry), size=10).pack(anchor="w")
            kit.Button(
                row,
                "删除",
                lambda entry_id=entry.get("id"): self._remove_wake(str(entry_id)),
                kind="quiet",
            ).pack(side="right", padx=6)
            switch = kit.Switch(
                row,
                bool(entry.get("enabled")),
                lambda value, entry_id=entry.get("id"): self._toggle_wake(str(entry_id), value),
            )
            switch.pack(side="right", padx=(0, 6))


def _describe(entry: dict[str, Any]) -> str:
    time_text = str(entry.get("time", ""))
    days = entry.get("weekdays") or []
    if days:
        names = "、".join(WEEKDAYS[int(day)] for day in days if 0 <= int(day) <= 6)
        text = f"每周 {names} {time_text}"
    else:
        text = f"{entry.get('date', '')} {time_text}"
    note = str(entry.get("note") or "").strip()
    if note:
        text = f"{text} · {note}"
    if not entry.get("enabled"):
        text = f"{text}（已停用）"
    return text
