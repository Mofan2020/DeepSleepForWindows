"""Quick quit: one key, and the programs on the list are gone."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .. import kit
from ..theme import COLORS
from .base import Page

__all__ = ["QuickQuitPage"]


class QuickQuitPage(Page):
    key = "quickquit"
    title = "快速退出"
    subtitle = "按一下就把这些程序连同它们拉起的子进程一起结束"
    group = "系统"

    def build(self) -> None:
        targets = self.card("要结束的程序", "写可执行文件名，例如 game.exe；子进程会一起结束")
        add = tk.Frame(targets.body, bg=COLORS["card"])
        add.pack(fill="x")
        self.target_entry = kit.entry(add, "", width=26)
        self.target_entry.pack(side="left")
        self.target_entry.bind("<Return>", lambda _e: self._add())
        kit.Button(add, "添加", self._add, kind="primary").pack(side="left", padx=(8, 0))
        kit.Button(add, "从正在运行的进程里选", self._pick, kind="ghost").pack(
            side="left", padx=(8, 0)
        )
        self.target_list = tk.Frame(targets.body, bg=COLORS["card"])
        self.target_list.pack(fill="x", pady=(10, 0))

        key_card = self.card("快捷键", "窗口开着的时候才注册；关掉窗口就按不到了")
        row = tk.Frame(key_card.body, bg=COLORS["card"])
        row.pack(fill="x")
        kit.sub(row, "组合键").pack(side="left")
        self.hotkey_entry = kit.entry(row, "", width=20)
        self.hotkey_entry.pack(side="left", padx=(10, 0))
        kit.Button(row, "保存并注册", self._save_hotkey, kind="primary").pack(
            side="left", padx=(10, 0)
        )
        self.hotkey_state = kit.sub(key_card.body, "", wrap=740)
        self.hotkey_state.pack(anchor="w", pady=(8, 0))

        run = self.card("现在试一下")
        buttons = tk.Frame(run.body, bg=COLORS["card"])
        buttons.pack(fill="x")
        kit.Button(buttons, "演练（不真的结束）", self._dry_run, kind="ghost").pack(
            side="left", padx=(0, 8)
        )
        kit.Button(buttons, "执行", self._run, kind="danger").pack(side="left")
        self.run_state = kit.sub(run.body, "", wrap=740)
        self.run_state.pack(anchor="w", pady=(8, 0))

        note = self.card("说明")
        kit.tip(
            note.body,
            "系统进程和本程序自己的进程不会出现在这里，也不会被结束；"
            "explorer.exe 这类 Windows 外壳进程也在保护名单里。"
            "国外的同类工具会做「一键关掉所有游戏相关进程」，这里的范围是明确的，"
            "看不清会结束什么的时候先用演练。",
            wrap=760,
        ).pack(anchor="w")

    # -- targets -----------------------------------------------------------

    def _add(self) -> None:
        name = self.target_entry.get().strip()
        if not name:
            return
        targets = list(self.config.get("quick_quit_targets") or [])
        if name.lower() not in {item.lower() for item in targets}:
            targets.append(name)
            self.save(quick_quit_targets=targets)
        self.target_entry.delete(0, "end")
        self.app.refresh_now()

    def _remove(self, name: str) -> None:
        targets = [item for item in (self.config.get("quick_quit_targets") or []) if item != name]
        self.save(quick_quit_targets=targets)
        self.app.refresh_now()

    def _pick(self) -> None:
        self.app.run_async(self.bridge.list_processes, self._show_picker)

    def _show_picker(self, result: dict[str, Any] | None) -> None:
        rows = (result or {}).get("processes") or []
        window = _Picker(self, sorted({str(row.get("name", "")) for row in rows if row.get("name")}))
        self.wait_window(window)
        if window.chosen:
            self.target_entry.delete(0, "end")
            self.target_entry.insert(0, window.chosen)
            self._add()

    # -- hotkey ------------------------------------------------------------

    def _save_hotkey(self) -> None:
        text = self.hotkey_entry.get().strip()
        targets = list(self.config.get("quick_quit_targets") or [])
        result = self.bridge.set_quick_quit(targets, text)
        if not result.get("ok"):
            self.notify(result.get("message", "快捷键不能用"), "bad")
            return
        self.app.refresh_now()
        self.notify("已保存，正在注册", "good")

    def _dry_run(self) -> None:
        self.app.run_async(lambda: self.bridge.run_quick_quit(True), self._show_run)

    def _run(self) -> None:
        self.app.run_async(lambda: self.bridge.run_quick_quit(False), self._show_run)

    def _show_run(self, result: dict[str, Any] | None) -> None:
        result = result or {}
        lines = []
        for row in result.get("killed") or []:
            lines.append(f"{row.get('name')} ({row.get('pid')})")
        text = result.get("message", "")
        if lines:
            text = f"{text}：{'、'.join(lines)}"
        self.run_state.configure(text=text)
        self.notify(result.get("message", ""), "good" if result.get("ok") else "bad")

    # -- refresh -----------------------------------------------------------

    def refresh(self, state: dict[str, Any]) -> None:
        targets = list(self.config.get("quick_quit_targets") or [])
        signature = tuple(targets)
        if getattr(self, "_signature", None) != signature:
            self._signature = signature
            for child in self.target_list.winfo_children():
                child.destroy()
            if not targets:
                kit.sub(self.target_list, "还没有要结束的程序。").pack(anchor="w")
            for name in targets:
                row = tk.Frame(self.target_list, bg=COLORS["card_alt"])
                row.pack(fill="x", pady=2)
                kit.label(row, name, size=10).pack(side="left", padx=8, pady=5)
                kit.Button(row, "移除", lambda n=name: self._remove(n), kind="quiet").pack(
                    side="right"
                )

        hotkey = str(self.config.get("quick_quit_hotkey") or "")
        if self.hotkey_entry.focus_get() is not self.hotkey_entry:
            self.hotkey_entry.delete(0, "end")
            self.hotkey_entry.insert(0, hotkey)
        status = self.app.hotkey_status
        if status.get("ok"):
            self.hotkey_state.configure(text=f"{status.get('text', '')} 已注册，按一下就能用。")
        else:
            self.hotkey_state.configure(text=status.get("message", "快捷键还没有注册。"))


class _Picker(tk.Toplevel):
    def __init__(self, page: QuickQuitPage, names: list[str]) -> None:
        super().__init__(page)
        self.title("选择进程")
        self.configure(bg=COLORS["bg"])
        self.geometry("420x460")
        self.transient(page.winfo_toplevel())
        self.chosen = ""
        frame = tk.Frame(self, bg=COLORS["bg"])
        frame.pack(fill="both", expand=True, padx=16, pady=16)
        self.list = tk.Listbox(
            frame,
            bg=COLORS["card"],
            fg=COLORS["text"],
            selectbackground=COLORS["accent_dim"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["stroke"],
        )
        self.list.pack(fill="both", expand=True)
        for name in names:
            self.list.insert("end", name)
        self.list.bind("<Double-Button-1>", lambda _e: self._choose())
        buttons = tk.Frame(frame, bg=COLORS["bg"])
        buttons.pack(fill="x", pady=(8, 0))
        kit.Button(buttons, "选择", self._choose, kind="primary").pack(side="right")
        kit.Button(buttons, "取消", self.destroy, kind="quiet").pack(side="right", padx=(0, 8))

    def _choose(self) -> None:
        selection = self.list.curselection()
        if selection:
            self.chosen = self.list.get(selection[0])
        self.destroy()
