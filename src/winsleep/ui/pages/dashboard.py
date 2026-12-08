"""The page the window opens on."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .. import kit
from ..theme import COLORS, FONT, SPACE
from .base import Page

__all__ = ["DashboardPage"]


class DashboardPage(Page):
    key = "dashboard"
    title = "总览"
    subtitle = "现在是什么状态，以及最常用的几个动作"
    group = "保持清醒"

    def build(self) -> None:
        stats = tk.Frame(self.body, bg=COLORS["bg"])
        stats.pack(fill="x", pady=(0, SPACE["md"]))
        for index in range(4):
            stats.grid_columnconfigure(index, weight=1, uniform="stat")

        self._plan_value, self._plan_note = self._stat(stats, 0, "当前电源计划")
        self._awake_value, self._awake_note = self._stat(stats, 1, "保持清醒")
        self._idle_value, self._idle_note = self._stat(stats, 2, "已经离开")
        self._daemon_value, self._daemon_note = self._stat(stats, 3, "后台服务")

        quick = self.card("常用动作", "点了就生效，不用先保存")
        row = tk.Frame(quick.body, bg=COLORS["card"])
        row.pack(fill="x")
        for minutes, text in ((30, "保持 30 分钟"), (60, "保持 1 小时"), (120, "保持 2 小时")):
            button = kit.Button(
                row,
                text,
                lambda m=minutes: self._hold(m),
                kind="ghost",
            )
            button.pack(side="left", padx=(0, 8))
        kit.Button(row, "取消保持", self._release, kind="quiet").pack(side="left", padx=(0, 8))
        kit.Button(row, "立即睡眠", self._sleep_now, kind="danger").pack(side="right")

        second = tk.Frame(quick.body, bg=COLORS["card"])
        second.pack(fill="x", pady=(10, 0))
        self._override_label = kit.label(second, "没有临时的保持", tone="sub", size=9)
        self._override_label.pack(side="left")
        kit.Button(second, "锁定屏幕", self._lock, kind="quiet").pack(side="right")

        self._alert_card = self.card("最近的提醒", "阈值告警和异常都会记在这里")
        self._alert_text = kit.label(
            self._alert_card.body, "还没有提醒。", tone="sub", size=9, wrap=760
        )
        self._alert_text.pack(anchor="w", fill="x")

        self._audit_card = self.card("电源计划的变化", "谁把它改成了什么")
        self._audit_text = kit.label(
            self._audit_card.body, "还没有记录。", tone="sub", size=9, wrap=760, mono=True
        )
        self._audit_text.pack(anchor="w", fill="x")

    def _stat(self, parent: tk.Misc, column: int, title: str) -> tuple[tk.Label, tk.Label]:
        frame = tk.Frame(
            parent,
            bg=COLORS["card"],
            highlightthickness=1,
            highlightbackground=COLORS["stroke"],
        )
        frame.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 10, 0))
        inner = tk.Frame(frame, bg=COLORS["card"])
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        kit.label(inner, title, tone="sub", size=9).pack(anchor="w")
        value = tk.Label(
            inner,
            text="—",
            font=(FONT.family, 17, "bold"),
            fg=COLORS["text"],
            bg=COLORS["card"],
            anchor="w",
        )
        value.pack(anchor="w", pady=(6, 0))
        note = kit.label(inner, "", tone="faint", size=9, wrap=230)
        note.pack(anchor="w", pady=(4, 0))
        return value, note

    # -- actions -----------------------------------------------------------

    def _hold(self, minutes: int) -> None:
        result = self.bridge.set_override(minutes)
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")
        self.app.refresh_now()

    def _release(self) -> None:
        self.bridge.set_override(0)
        self.bridge.set_keep_awake(False)
        self.notify("已停止保持清醒", "good")
        self.app.refresh_now()

    def _sleep_now(self) -> None:
        self.run_async(self.bridge.sleep_now, self._after_sleep)

    def _after_sleep(self, result: dict[str, Any] | None) -> None:
        if result and result.get("ok"):
            self.notify("已请求睡眠", "good")
        else:
            self.notify("睡眠请求被系统拒绝", "bad")

    def _lock(self) -> None:
        result = self.bridge.lock_screen()
        self.notify(result.get("message", "已锁定"), "good" if result.get("ok") else "bad")

    # -- refresh -----------------------------------------------------------

    def refresh(self, state: dict[str, Any]) -> None:
        config = self.config
        intent = self.intent

        plan = state.get("active_plan") or "未知"
        self._plan_value.configure(text=plan)
        target = config.get("idle_plan") or "没有设置"
        self._plan_note.configure(text=f"空闲时切到：{target}")

        remaining = int(state.get("override_remaining") or 0)
        server = bool(config.get("server_mode"))
        if server:
            self._awake_value.configure(text="服务器模式")
            self._awake_note.configure(text="永不休眠，定时锁屏")
        elif remaining > 0:
            self._awake_value.configure(text=f"{remaining // 60} 分钟")
            self._awake_note.configure(text="临时保持，到点自动结束")
        elif config.get("keep_awake"):
            self._awake_value.configure(text="一直")
            self._awake_note.configure(text="手动打开，关掉才结束")
        else:
            self._awake_value.configure(text="跟随空闲")
            self._awake_note.configure(text="空闲后允许睡眠")
        if remaining > 0:
            self._override_label.configure(text=f"临时保持还剩 {remaining // 60} 分钟")
        else:
            self._override_label.configure(text="没有临时的保持")

        idle = state.get("idle_seconds")
        if isinstance(idle, int | float) and idle >= 0:
            self._idle_value.configure(text=f"{int(idle) // 60} 分钟")
            reason = intent.get("reason") or "还没有决定"
            self._idle_note.configure(text=reason)
        else:
            self._idle_value.configure(text="读不到")
            self._idle_note.configure(text="后台代理没有在运行")

        if state.get("daemon_running"):
            self._daemon_value.configure(text="运行中")
            agent = "已连接" if intent.get("agent_fresh") else "未连接"
            self._daemon_note.configure(text=f"后台代理：{agent}")
        else:
            self._daemon_value.configure(text="未运行")
            self._daemon_note.configure(text="去「后台服务」页面启动")

        alerts = intent.get("alerts") or []
        if alerts:
            lines = []
            for alert in reversed(alerts[-5:]):
                stamp = _clock(alert.get("at"))
                lines.append(f"{stamp}  {alert.get('text', '')}")
            self._alert_text.configure(text="\n".join(lines))
        else:
            self._alert_text.configure(text="还没有提醒。")

        audit = intent.get("audit") or []
        if audit:
            lines = []
            for row in reversed(audit[-6:]):
                stamp = _clock(row.get("at"))
                lines.append(
                    f"{stamp}  {row.get('from', '?')} → {row.get('to', '?')}（{row.get('by', '')}）"
                )
            self._audit_text.configure(text="\n".join(lines))
        else:
            self._audit_text.configure(text="还没有记录。")


def _clock(stamp: Any) -> str:
    import time

    try:
        return time.strftime("%m-%d %H:%M", time.localtime(float(stamp)))
    except (TypeError, ValueError, OSError):
        return "—"
