"""Server mode: never sleep, and lock the screen now and then."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .. import kit
from ..theme import COLORS
from .base import Page

__all__ = ["ServerPage"]


class ServerPage(Page):
    key = "server"
    title = "服务器模式"
    subtitle = "这台机器要一直在线，那就永远不休眠，隔一段时间锁一次屏"
    group = "计划"

    def build(self) -> None:
        main = self.card("服务器模式", "打开之后空闲判断不再生效")
        row = tk.Frame(main.body, bg=COLORS["card"])
        row.pack(fill="x")
        text = tk.Frame(row, bg=COLORS["card"])
        text.pack(side="left")
        kit.label(text, "永不休眠", size=11).pack(anchor="w")
        kit.sub(text, "规则里的 keep_awake 也会被它接管").pack(anchor="w")
        self.switch = kit.Switch(row, False, self._toggle)
        self.switch.pack(side="right")

        self.status = kit.label(main.body, "现在没有打开", size=12, weight="bold")
        self.status.pack(anchor="w", pady=(12, 0))
        self.status_note = kit.sub(main.body, "", wrap=760)
        self.status_note.pack(anchor="w", pady=(4, 0))

        kit.divider(main.body)

        lock = tk.Frame(main.body, bg=COLORS["card"])
        lock.pack(fill="x")
        kit.sub(lock, "没人动键盘多久之后锁屏（秒）").pack(side="left")
        self.lock_seconds = kit.entry(lock, "", width=8)
        self.lock_seconds.pack(side="left", padx=(12, 6))
        kit.Button(lock, "保存", self._save_lock, kind="primary").pack(side="left", padx=(6, 0))

        note = self.card("说明")
        kit.tip(
            note.body,
            "服务器模式在 macOS 版里就是「永不睡眠 + 定时锁屏」，Windows 上做法一样："
            "后台服务持续刷新电源请求，锁屏由用户会话里的代理执行。"
            "锁屏只在有人登录的会话里有效，退到登录界面之后就没有可锁的东西了。",
            wrap=760,
        ).pack(anchor="w")

    def _toggle(self, value: bool) -> None:
        result = self.bridge.set_server_mode(value)
        if result.get("ok"):
            self.notify("服务器模式已打开" if value else "服务器模式已关闭", "good")
        else:
            self.notify(result.get("message", "没保存成功"), "bad")
        self.app.refresh_now()

    def _save_lock(self) -> None:
        try:
            seconds = int(float(self.lock_seconds.get() or 0))
        except ValueError:
            self.notify("秒数要是数字", "bad")
            return
        self.save(server_lock_seconds=max(0, seconds))
        self.notify("已保存")

    def refresh(self, state: dict[str, Any]) -> None:
        config = self.config
        on = bool(config.get("server_mode"))
        self.switch.set(on)
        if on:
            self.status.configure(text="正在运行")
            agent = "连接正常" if self.intent.get("agent_fresh") else "后台代理没有连上，锁屏不会发生"
            self.status_note.configure(text=f"这台机器会一直保持清醒。{agent}。")
        else:
            self.status.configure(text="没有打开")
            self.status_note.configure(
                text="打开之后窗口关掉也照样工作，后台服务会一直保持这个状态。"
            )
        if self.lock_seconds.focus_get() is not self.lock_seconds:
            self.lock_seconds.delete(0, "end")
            self.lock_seconds.insert(0, str(int(config.get("server_lock_seconds", 300))))
