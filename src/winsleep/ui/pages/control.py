"""Keeping the machine awake, and the background service that does it."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .. import kit
from ..theme import COLORS
from .base import Page

__all__ = ["ControlPage"]


class ControlPage(Page):
    key = "control"
    title = "完全控制"
    subtitle = "要不要保持清醒、保持到什么时候，以及后台服务在不在"
    group = "保持清醒"

    def build(self) -> None:
        awake = self.card("保持清醒", "整机不睡眠；屏幕另外算一项")
        row = tk.Frame(awake.body, bg=COLORS["card"])
        row.pack(fill="x")
        text = tk.Frame(row, bg=COLORS["card"])
        text.pack(side="left")
        kit.label(text, "不进入睡眠", size=11).pack(anchor="w")
        kit.sub(text, "空闲到阈值也不会睡，直到手动关掉").pack(anchor="w")
        self.keep_switch = kit.Switch(row, False, lambda value: self._save(keep_awake=value))
        self.keep_switch.pack(side="right", pady=4)

        kit.divider(awake.body)

        row2 = tk.Frame(awake.body, bg=COLORS["card"])
        row2.pack(fill="x")
        text2 = tk.Frame(row2, bg=COLORS["card"])
        text2.pack(side="left")
        kit.label(text2, "屏幕也保持点亮", size=11).pack(anchor="w")
        kit.sub(text2, "只在上面那一项打开时有用；显示器会很耗电").pack(anchor="w")
        self.display_switch = kit.Switch(
            row2, False, lambda value: self._save(display_keep_awake=value)
        )
        self.display_switch.pack(side="right", pady=4)

        hold = self.card("临时保持", "到点自动结束，忘记关也不会让机器一直醒着")
        buttons = tk.Frame(hold.body, bg=COLORS["card"])
        buttons.pack(fill="x")
        for minutes, text in ((30, "30 分钟"), (60, "1 小时"), (120, "2 小时"), (240, "4 小时")):
            kit.Button(
                buttons, text, lambda m=minutes: self._hold(m), kind="ghost"
            ).pack(side="left", padx=(0, 8))
        kit.Button(buttons, "取消", self._release, kind="quiet").pack(side="left")

        custom = tk.Frame(hold.body, bg=COLORS["card"])
        custom.pack(fill="x", pady=(10, 0))
        kit.sub(custom, "自定义").pack(side="left", padx=(0, 8))
        self.custom_minutes = kit.entry(custom, "90", width=8)
        self.custom_minutes.pack(side="left")
        kit.sub(custom, "分钟").pack(side="left", padx=(6, 10))
        kit.Button(custom, "开始", self._hold_custom, kind="primary").pack(side="left")
        self.hold_state = kit.label(custom, "", tone="sub", size=9)
        self.hold_state.pack(side="left", padx=(14, 0))

        auto = self.card("自动切换", "离开多久算空闲，以及什么算忙")
        grid = tk.Frame(auto.body, bg=COLORS["card"])
        grid.pack(fill="x")
        kit.sub(grid, "空闲多久切到省电计划（分钟）").grid(row=0, column=0, sticky="w", pady=4)
        self.idle_minutes = kit.entry(grid, "", width=8)
        self.idle_minutes.grid(row=0, column=1, sticky="w", padx=(12, 0))
        kit.sub(grid, "CPU 低于这个百分比才算空闲").grid(row=1, column=0, sticky="w", pady=4)
        self.idle_cpu = kit.entry(grid, "", width=8)
        self.idle_cpu.grid(row=1, column=1, sticky="w", padx=(12, 0))
        save_auto = kit.Button(auto.body, "保存", self._save_auto, kind="primary")
        save_auto.pack(anchor="w", pady=(10, 0))

        service = self.card("后台服务", "电源计划要由它来改；窗口自己不需要管理员权限")
        self.service_state = kit.label(service.body, "正在读取…", size=11)
        self.service_state.pack(anchor="w")
        self.service_note = kit.sub(service.body, "", wrap=760)
        self.service_note.pack(anchor="w", pady=(4, 0))
        row3 = tk.Frame(service.body, bg=COLORS["card"])
        row3.pack(fill="x", pady=(10, 0))
        kit.Button(row3, "安装服务", self._install_service, kind="primary").pack(
            side="left", padx=(0, 8)
        )
        kit.Button(row3, "启动", self._start_service, kind="ghost").pack(
            side="left", padx=(0, 8)
        )
        kit.Button(row3, "停止", self._stop_service, kind="ghost").pack(side="left")

    # -- saving ------------------------------------------------------------

    def _save(self, **fields: Any) -> None:
        result = self.save(**fields)
        if not result.get("ok"):
            self.notify(result.get("message", "没写进去"), "bad")
        self.app.refresh_now()

    def _save_auto(self) -> None:
        try:
            minutes = float(self.idle_minutes.get() or 0)
            cpu = float(self.idle_cpu.get() or 0)
        except ValueError:
            self.notify("这两项要填数字", "bad")
            return
        self._save(idle_seconds=int(max(0.0, minutes) * 60), idle_cpu_percent=max(0.0, cpu))
        self.notify("已保存")

    def _hold(self, minutes: int) -> None:
        result = self.bridge.set_override(minutes)
        self.notify(result.get("message", "已开始"), "good")
        self.app.refresh_now()

    def _hold_custom(self) -> None:
        try:
            minutes = int(float(self.custom_minutes.get() or 0))
        except ValueError:
            self.notify("分钟数要是数字", "bad")
            return
        if minutes <= 0:
            self.notify("分钟数要大于 0", "bad")
            return
        self._hold(minutes)

    def _release(self) -> None:
        self.bridge.set_override(0)
        self.save(keep_awake=False)
        self.notify("已停止保持清醒", "good")
        self.app.refresh_now()

    # -- the service -------------------------------------------------------

    def _install_service(self) -> None:
        self.notify("正在安装后台服务…")
        self.run_async(self.bridge.install_service, self._service_done)

    def _start_service(self) -> None:
        self.run_async(self.bridge.start_service, self._service_done)

    def _stop_service(self) -> None:
        self.run_async(self.bridge.stop_service, self._service_done)

    def _service_done(self, result: dict[str, Any] | None) -> None:
        if result:
            tone = "good" if result.get("ok") else "bad"
            self.notify(result.get("message", ""), tone)
        self.app.refresh_now()

    # -- refresh -----------------------------------------------------------

    def refresh(self, state: dict[str, Any]) -> None:
        config = self.config
        self.keep_switch.set(bool(config.get("keep_awake")))
        self.display_switch.set(bool(config.get("display_keep_awake")))

        if not self.idle_minutes.focus_get() == self.idle_minutes:
            self.idle_minutes.delete(0, "end")
            self.idle_minutes.insert(0, str(int(config.get("idle_seconds", 600)) // 60))
        if not self.idle_cpu.focus_get() == self.idle_cpu:
            self.idle_cpu.delete(0, "end")
            self.idle_cpu.insert(0, f"{float(config.get('idle_cpu_percent', 15.0)):g}")

        remaining = int(state.get("override_remaining") or 0)
        if remaining > 0:
            self.hold_state.configure(text=f"还剩 {remaining // 60} 分钟")
        elif config.get("keep_awake"):
            self.hold_state.configure(text="已经手动保持，不会自动结束")
        else:
            self.hold_state.configure(text="")

        service = self.app.service_status or {}
        if service.get("installed"):
            self.service_state.configure(text="已安装")
        else:
            self.service_state.configure(text="未安装")
        if state.get("daemon_running"):
            self.service_state.configure(text="已安装 · 正在运行")
            self.service_note.configure(text="电源计划由它每 5 秒核对一次，被别的程序改掉会改回来。")
        elif service.get("installed"):
            self.service_note.configure(text="任务已经建好，但后台服务现在没有在运行。点「启动」。")
        else:
            self.service_note.configure(text="还没有安装。装一次就行，之后开机自动启动。")
