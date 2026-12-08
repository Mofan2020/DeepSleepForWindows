"""Update, log, telemetry and uninstall."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from typing import Any

from ...version import __version__
from .. import kit
from ..theme import COLORS
from .base import Page

__all__ = ["UpdatePage", "LogPage", "TelemetryPage", "UninstallPage"]


class UpdatePage(Page):
    key = "update"
    title = "更新"
    subtitle = f"当前版本 {__version__}"
    group = "维护"

    def build(self) -> None:
        card = self.card("检查更新", "从 GitHub 的 release 里找新版本")
        self.state_text = kit.label(card.body, "还没有检查过。", size=10, wrap=760)
        self.state_text.pack(anchor="w")
        row = tk.Frame(card.body, bg=COLORS["card"])
        row.pack(fill="x", pady=(10, 0))
        self.button = kit.Button(row, "检查并更新", self._check, kind="primary")
        self.button.pack(side="left")
        kit.sub(row, "更新会替换程序文件并重启后台任务，窗口会关闭再打开。").pack(
            side="left", padx=(12, 0)
        )

        note = self.card("说明")
        kit.tip(
            note.body,
            "更新通过替换 exe 完成：一个临时脚本等本程序退出，换掉文件，"
            "把计划任务重新指到新文件，再把程序启动回来。"
            "网络不通或者 GitHub 被挡住时会明确报出来，不会假装已经更新。",
            wrap=760,
        ).pack(anchor="w")

    def _check(self) -> None:
        self.button.set_enabled(False, "正在检查…")
        self.state_text.configure(text="正在检查…")
        self.run_async(self.bridge.check_update, self._done)

    def _done(self, result: dict[str, Any] | None) -> None:
        self.button.set_enabled(True, "检查并更新")
        result = result or {}
        self.state_text.configure(text=result.get("message", "没有结果"))
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")
        leftover = self.bridge.update_result()
        if leftover:
            self.state_text.configure(
                text=f"{leftover.get('message', '')}（{leftover.get('status', '')}）"
            )
            return
        if result.get("close"):
            # The replacement waits for this window to close.  Staying
            # open would leave the script waiting for five minutes and
            # then replacing a file that is still running.
            self.state_text.configure(
                text=result.get("message", "") + "　窗口会关闭，更新完会自己打开。"
            )
            self.app.after(1200, self.app.quit_app)


class LogPage(Page):
    key = "log"
    title = "运行日志"
    subtitle = "三个进程写同一个文件，这里是实时尾巴"
    group = "维护"

    def build(self) -> None:
        self._offset = 0
        card = self.card("日志")
        frame = tk.Frame(card.body, bg=COLORS["card"])
        frame.pack(fill="both", expand=True)
        self.text = tk.Text(
            frame,
            height=22,
            bg=COLORS["input"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["stroke"],
            font=("Consolas", 9),
            wrap="none",
        )
        scroll = tk.Scrollbar(frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.text.configure(state="disabled")

        row = tk.Frame(card.body, bg=COLORS["card"])
        row.pack(fill="x", pady=(10, 0))
        kit.Button(row, "重新读取", self._reload, kind="ghost").pack(side="left", padx=(0, 8))
        kit.Button(row, "清空", self._clear, kind="danger").pack(side="left", padx=(0, 8))
        kit.Button(row, "按限制清理", self._trim, kind="ghost").pack(side="left", padx=(0, 8))
        kit.Button(row, "打开所在目录", self._open_folder, kind="quiet").pack(side="left")

        limits = self.card("自动清理", "后台服务每分钟检查一次")
        row2 = tk.Frame(limits.body, bg=COLORS["card"])
        row2.pack(fill="x")
        kit.sub(row2, "最多保留行数（0 表示不限）").pack(side="left")
        self.max_lines = kit.entry(row2, "", width=8)
        self.max_lines.pack(side="left", padx=(10, 16))
        kit.sub(row2, "最多保留天数（0 表示不限）").pack(side="left")
        self.max_age = kit.entry(row2, "", width=8)
        self.max_age.pack(side="left", padx=(10, 0))
        kit.Button(limits.body, "保存", self._save_limits, kind="primary").pack(
            anchor="w", pady=(10, 0)
        )

    def _reload(self) -> None:
        self._offset = 0
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self._pull()

    def _pull(self) -> None:
        result = self.bridge.log_tail(self._offset)
        if not result.get("ok"):
            return
        self._offset = int(result.get("offset") or 0)
        lines = result.get("lines") or []
        if not lines:
            return
        self.text.configure(state="normal")
        for line in lines:
            self.text.insert("end", line + "\n")
        self.text.see("end")
        self.text.configure(state="disabled")

    def _clear(self) -> None:
        result = self.bridge.clear_log()
        self.notify("已清空" if result.get("ok") else "没清掉", "good")
        self._reload()

    def _trim(self) -> None:
        result = self.bridge.trim_log(0, 0.0)
        self.notify(f"清理了 {result.get('removed', 0)} 行", "good")
        self._reload()

    def _save_limits(self) -> None:
        try:
            lines = int(float(self.max_lines.get() or 0))
            days = float(self.max_age.get() or 0)
        except ValueError:
            self.notify("这两项要填数字", "bad")
            return
        self.save(log_max_lines=max(0, lines), log_max_age_days=max(0.0, days))
        self.notify("已保存")

    def _open_folder(self) -> None:
        from ...core import paths

        folder = paths.app_dir()
        try:
            if sys.platform == "win32":
                os.startfile(str(folder))  # noqa: S606 - opening a folder
            else:
                subprocess.Popen(["xdg-open", str(folder)])  # noqa: S603,S607
        except Exception as exc:  # noqa: BLE001
            self.notify(f"打不开：{exc}", "bad")

    def refresh(self, state: dict[str, Any]) -> None:
        if self.max_lines.focus_get() is not self.max_lines:
            config = self.config
            self.max_lines.delete(0, "end")
            self.max_lines.insert(0, str(int(config.get("log_max_lines", 0))))
        if self.max_age.focus_get() is not self.max_age:
            self.max_age.delete(0, "end")
            self.max_age.insert(0, f"{float(self.config.get('log_max_age_days', 0.0)):g}")
        self._pull()


class TelemetryPage(Page):
    key = "telemetry"
    title = "微软遥测"
    subtitle = "把 Windows 的遥测和推送关掉，改动都能恢复"
    group = "维护"

    def build(self) -> None:
        card = self.card("状态")
        self.state_text = kit.label(card.body, "正在读取…", size=10, wrap=780)
        self.state_text.pack(anchor="w")
        row = tk.Frame(card.body, bg=COLORS["card"])
        row.pack(fill="x", pady=(10, 0))
        self.disable_button = kit.Button(row, "关闭遥测", self._disable, kind="danger")
        self.disable_button.pack(side="left", padx=(0, 8))
        self.enable_button = kit.Button(row, "恢复", self._enable, kind="ghost")
        self.enable_button.pack(side="left")
        kit.sub(card.body, "需要管理员权限；窗口会弹一次 UAC，确认后等它做完。", wrap=760).pack(
            anchor="w", pady=(10, 0)
        )

        note = self.card("它改了什么")
        kit.tip(
            note.body,
            "关掉的是：诊断数据（DiagTrack）、dmwappushservice、几个计划任务、"
            "若干策略键和遥测域名。恢复时按同一份清单反过来做。"
            "这些改动都在系统设置里，不是本程序自己的东西，所以先看清楚再点。",
            wrap=760,
        ).pack(anchor="w")

    def _refresh(self) -> None:
        result = self.bridge.telemetry_state()
        status = result.get("status") or {}
        if not result.get("ok"):
            self.state_text.configure(text=result.get("message", "读不到状态"))
            return

        # 分项一定要摆出来。只给一句「当前状态」的话，用户没法判断到底改了
        # 哪几项、有没有漏；上次就是因为界面读了一个不存在的字段，把整份
        # 状态原样打成「状态不完整」。
        summary = status.get("summary") or {}
        parts = [
            f"注册表 {summary['registry']}" if summary.get("registry") else "",
            f"服务 {summary['services']} 已停用" if summary.get("services") else "",
            f"域名 {summary['hosts']} 已屏蔽" if summary.get("hosts") else "",
            f"计划任务 {summary['tasks']} 已禁用" if summary.get("tasks") else "",
        ]
        parts = [part for part in parts if part]
        if status.get("disabled"):
            head = "遥测现在是关掉的。"
        elif parts:
            head = "遥测还没全关，下面是现在的样子："
        else:
            head = "读不到遥测的状态。"
        self.state_text.configure(text="\n".join([head] + [f"· {part}" for part in parts]))

    def _disable(self) -> None:
        self._apply(True)

    def _enable(self) -> None:
        self._apply(False)

    def _apply(self, disabled: bool) -> None:
        self.notify("正在改，可能要几十秒…")
        self.run_async(lambda: self.bridge.set_telemetry_disabled(disabled), self._done)

    def _done(self, result: dict[str, Any] | None) -> None:
        result = result or {}
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")
        self._refresh()

    def refresh(self, state: dict[str, Any]) -> None:
        if getattr(self, "_loaded", False) is False:
            self._loaded = True
            self._refresh()


class UninstallPage(Page):
    key = "uninstall"
    title = "卸载"
    subtitle = "先撤掉后台任务，再删文件"
    group = "维护"

    def build(self) -> None:
        card = self.card("卸载 DeepSleep For Windows")
        kit.tip(
            card.body,
            "先点下面的按钮移除后台任务和代理，然后关掉窗口，删掉这个 exe。"
            "设置和日志在数据目录里，想清干净就把那个目录一起删掉。"
            "电源计划不会被删除——那是 Windows 自己的东西，需要的话在系统设置里删。",
            wrap=760,
        ).pack(anchor="w")
        row = tk.Frame(card.body, bg=COLORS["card"])
        row.pack(fill="x", pady=(12, 0))
        kit.Button(row, "移除后台任务", self._uninstall, kind="danger").pack(side="left")
        kit.Button(row, "打开数据目录", self._open_folder, kind="quiet").pack(
            side="left", padx=(10, 0)
        )
        self.state_text = kit.sub(card.body, "", wrap=760)
        self.state_text.pack(anchor="w", pady=(10, 0))

    def _uninstall(self) -> None:
        from tkinter import messagebox

        if not messagebox.askyesno(
            "移除后台任务",
            "移除后台服务和代理的计划任务？\n移除之后电源计划不再自动切换，直到你重新安装。",
            parent=self,
        ):
            return
        self.run_async(self.bridge.uninstall_service, self._done)

    def _done(self, result: dict[str, Any] | None) -> None:
        result = result or {}
        self.state_text.configure(text=result.get("message", ""))
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")

    def _open_folder(self) -> None:
        from ...core import paths

        folder = paths.app_dir()
        try:
            if sys.platform == "win32":
                os.startfile(str(folder))  # noqa: S606 - opening a folder
            else:
                subprocess.Popen(["xdg-open", str(folder)])  # noqa: S603,S607
        except Exception as exc:  # noqa: BLE001
            self.notify(f"打不开：{exc}", "bad")

    def refresh(self, state: dict[str, Any]) -> None:
        if not self.state_text.cget("text"):
            installed = (self.app.service_status or {}).get("installed")
            self.state_text.configure(
                text="后台任务已安装。" if installed else "后台任务现在没有安装。"
            )
