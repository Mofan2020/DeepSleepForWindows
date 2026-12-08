"""Power plans: which one is active, and what is inside it."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Any

from .. import kit
from ..theme import COLORS, SPACE
from .base import Page

__all__ = ["PowerPage"]

#: The title of each group of settings.  Every GUID in
#: ``powersettings.GROUPS`` has to be here, or the page shows its rows
#: under a bare GUID.
GROUP_LABELS = {
    "7516b95f-f776-4464-8c53-06167f40cc99": "显示",
    "238c9fa8-0aad-41ed-83f4-97be242c8f20": "睡眠",
    "0012ee47-9041-4b5d-9b77-535fba8b1442": "硬盘",
    "54533251-82be-4824-96c1-47b60b740d00": "处理器",
    "12bbebe6-58d6-4636-95bb-3217ef867c1a": "网络",
    "2a737441-1930-4402-8d77-b2bebba308a3": "USB",
    "19cbb8fa-5279-450e-9fac-8a3d5fede023": "无线适配器",
    "9596fb26-9850-41fd-ac3e-4c5f8b4e1a2d": "多媒体",
    "501a4d13-42af-4429-9fd1-a8218c268e20": "PCI Express",
    "dab60367-53fe-4fbc-825e-521d069d2456": "显卡",
}


class PowerPage(Page):
    key = "power"
    title = "电源设置"
    subtitle = "换一个计划，或者改这个计划里面的东西"
    group = "保持清醒"

    def build(self) -> None:
        self._rows: list[dict[str, Any]] = []
        self._plan_index: dict[str, str] = {}

        choose = self.card("当前计划", "切换立刻生效")
        row = tk.Frame(choose.body, bg=COLORS["card"])
        row.pack(fill="x")
        self.plan_combo = kit.combo(row, [], "", width=30, command=self._plan_selected)
        self.plan_combo.pack(side="left")
        kit.Button(row, "切换到它", self._switch_plan, kind="primary").pack(
            side="left", padx=(8, 0)
        )
        self.active_label = kit.sub(row, "", wrap=520)
        self.active_label.pack(side="left", padx=(14, 0))

        editor = self.card(
            "计划的内容",
            "关闭显示、睡眠、休眠、处理器最低状态。写入要后台服务在运行。",
        )
        head = tk.Frame(editor.body, bg=COLORS["card"])
        head.pack(fill="x")
        kit.sub(head, "要编辑的计划").pack(side="left")
        self.edit_combo = kit.combo(head, [], "", width=28, command=self._load_settings)
        self.edit_combo.pack(side="left", padx=(10, 10))
        kit.Button(head, "重新读取", lambda: self._load_settings(self.edit_combo.get()), kind="quiet").pack(
            side="left"
        )
        self.settings_name = kit.sub(editor.body, "", wrap=700)
        self.settings_name.pack(anchor="w", pady=(8, 0))
        self.settings_frame = tk.Frame(editor.body, bg=COLORS["card"])
        self.settings_frame.pack(fill="x", pady=(8, 0))
        actions = tk.Frame(editor.body, bg=COLORS["card"])
        actions.pack(fill="x", pady=(10, 0))
        kit.Button(actions, "保存修改", self._save_settings, kind="primary").pack(side="left")
        kit.Button(actions, "恢复 Windows 默认", self._restore_plan, kind="ghost").pack(
            side="left", padx=(8, 0)
        )
        kit.Button(actions, "复制成新计划", self._duplicate_plan, kind="ghost").pack(
            side="left", padx=(8, 0)
        )
        kit.Button(actions, "删除这个计划", self._delete_plan, kind="danger").pack(side="right")

        own = self.card("程序自带的计划", "从「平衡」复制出来，改好内容再给你")
        self.own_frame = tk.Frame(own.body, bg=COLORS["card"])
        self.own_frame.pack(fill="x")
        self._build_own_plans()

        game = self.card("游戏检测", "这些进程在跑的时候保持高性能并保持清醒")
        add = tk.Frame(game.body, bg=COLORS["card"])
        add.pack(fill="x")
        self.game_entry = kit.entry(add, "", width=26)
        self.game_entry.pack(side="left")
        self.game_entry.bind("<Return>", lambda _e: self._add_game())
        kit.Button(add, "添加", self._add_game, kind="primary").pack(side="left", padx=(8, 0))
        kit.Button(add, "从正在运行的进程里选", self._pick_process, kind="ghost").pack(
            side="left", padx=(8, 0)
        )
        self.game_list = tk.Frame(game.body, bg=COLORS["card"])
        self.game_list.pack(fill="x", pady=(10, 0))
        row2 = tk.Frame(game.body, bg=COLORS["card"])
        row2.pack(fill="x", pady=(10, 0))
        kit.label(row2, "游戏运行时保持清醒", size=10).pack(side="left")
        self.game_awake = kit.Switch(row2, True, self._toggle_game_awake)
        self.game_awake.pack(side="right")

        gpu = self.card("显卡省电", "NVIDIA 驱动的显卡偏好；没有 NVIDIA 显卡时这一页只说明情况")
        self.gpu_state = kit.sub(gpu.body, "正在读取…", wrap=760)
        self.gpu_state.pack(anchor="w")
        gpu_row = tk.Frame(gpu.body, bg=COLORS["card"])
        gpu_row.pack(fill="x", pady=(10, 0))
        for preference, text in (("saver", "省电"), ("performance", "最高性能"), ("system", "跟随系统")):
            kit.Button(
                gpu_row, text, lambda p=preference: self._set_gpu(p), kind="ghost"
            ).pack(side="left", padx=(0, 8))

    # -- plans -------------------------------------------------------------

    def _plan_selected(self, name: str) -> None:
        guid = self._plan_index.get(name, "")
        if guid:
            self._load_settings(name)

    def _switch_plan(self) -> None:
        name = self.plan_combo.get()
        if not name:
            return
        result = self.bridge.switch_plan(name)
        self.notify(result.get("message", "已切换"), "good" if result.get("ok") else "bad")
        self.app.refresh_now()

    def _load_settings(self, name: str) -> None:
        guid = self._plan_index.get(name, "")
        if not guid:
            return
        self.settings_name.configure(text=f"正在读取「{name}」…")
        self.app.run_async(
            lambda: self.bridge.plan_settings(guid),
            lambda result: self._show_settings(name, result),
        )

    def _show_settings(self, name: str, result: dict[str, Any] | None) -> None:
        for child in self.settings_frame.winfo_children():
            child.destroy()
        self._rows = []
        if not result or not result.get("ok"):
            message = (result or {}).get("message", "读取失败")
            self.settings_name.configure(text=f"读不到「{name}」的设置：{message}")
            return
        rows = result.get("settings") or []
        self.settings_name.configure(text=f"正在编辑：{name} · {len(rows)} 项")
        row_index = 0
        last_group = ""
        for row in rows:
            group = str(row.get("group", ""))
            if group != last_group:
                last_group = group
                heading = tk.Label(
                    self.settings_frame,
                    text=GROUP_LABELS.get(group, group),
                    font=(kit.FONT.family, 9, "bold"),
                    fg=COLORS["sub"],
                    bg=COLORS["card"],
                    anchor="w",
                )
                heading.grid(row=row_index, column=0, sticky="ew", pady=(10, 2))
                row_index += 1
            self._add_setting_row(row_index, row)
            row_index += 1

    def _add_setting_row(self, index: int, row: dict[str, Any]) -> None:
        frame = tk.Frame(self.settings_frame, bg=COLORS["card"])
        frame.grid(row=index, column=0, sticky="ew", pady=2)
        self.settings_frame.grid_columnconfigure(0, weight=1)
        kit.label(frame, str(row.get("name", "")), size=10).pack(side="left")

        choices = row.get("choices") or []
        labels = [str(choice.get("label")) for choice in choices]
        values = {str(choice.get("label")): int(choice.get("value", 0)) for choice in choices}
        current = int(row.get("value", 0))
        current_label = next((label for label, value in values.items() if value == current), None)
        if current_label is None:
            current_label = f"{current} {row.get('unit', '')}".strip()
            labels = [current_label, *labels]
            values[current_label] = current

        box = kit.combo(frame, labels, current_label, width=18)
        box.pack(side="right")
        self._rows.append({"row": row, "widget": box, "values": values})

    def _save_settings(self) -> None:
        name = self.edit_combo.get()
        guid = self._plan_index.get(name, "")
        if not guid:
            self.notify("先选一个计划", "bad")
            return
        changes = []
        for entry in self._rows:
            row = entry["row"]
            label = entry["widget"].get()
            value = entry["values"].get(label)
            if value is None:
                continue
            if value != int(row.get("value", 0)):
                changes.append({"group": row.get("group"), "guid": row.get("guid"), "value": value})
        if not changes:
            self.notify("没有改动")
            return
        self.app.run_async(
            lambda: self.bridge.save_plan_settings(guid, changes), self._settings_saved
        )

    def _settings_saved(self, result: dict[str, Any] | None) -> None:
        if result and result.get("ok"):
            self.notify(result.get("message", "已保存"), "good")
            self._load_settings(self.edit_combo.get())
        else:
            self.notify((result or {}).get("message", "没保存成功"), "bad")

    def _restore_plan(self) -> None:
        name = self.edit_combo.get()
        guid = self._plan_index.get(name, "")
        if not guid:
            return
        if not messagebox.askyesno(
            "恢复默认",
            f"把「{name}」的所有设置恢复成 Windows 出厂的值？\n你自己改过的内容会被覆盖。",
            parent=self,
        ):
            return
        self.app.run_async(lambda: self.bridge.restore_plan(guid), self._settings_saved)

    def _duplicate_plan(self) -> None:
        from tkinter import simpledialog

        name = self.edit_combo.get()
        guid = self._plan_index.get(name, "")
        if not guid:
            return
        new_name = simpledialog.askstring("复制计划", "新计划叫什么名字？", parent=self)
        if not new_name:
            return
        self.app.run_async(
            lambda: self.bridge.duplicate_plan(guid, new_name),
            lambda result: self._after_plan_change(result, "已复制"),
        )

    def _delete_plan(self) -> None:
        name = self.edit_combo.get()
        guid = self._plan_index.get(name, "")
        if not guid:
            return
        if not messagebox.askyesno(
            "删除计划",
            f"删掉电源计划「{name}」？\n正在使用它的话，Windows 会先换到别的计划。",
            parent=self,
        ):
            return
        self.app.run_async(
            lambda: self.bridge.delete_plan(guid),
            lambda result: self._after_plan_change(result, "已删除"),
        )

    def _after_plan_change(self, result: dict[str, Any] | None, done_text: str) -> None:
        if result and result.get("ok"):
            self.notify(done_text, "good")
            self.app.refresh_now()
        else:
            self.notify((result or {}).get("message", "没成功"), "bad")

    def _build_own_plans(self) -> None:
        for child in self.own_frame.winfo_children():
            child.destroy()
        self._own_buttons = {}
        result = self.bridge.own_plans()
        plans = result.get("plans") or []
        if not plans:
            kit.sub(self.own_frame, "没有可用的计划模板。").pack(anchor="w")
            return
        for plan in plans:
            row = tk.Frame(self.own_frame, bg=COLORS["card"])
            row.pack(fill="x", pady=3)
            text = tk.Frame(row, bg=COLORS["card"])
            text.pack(side="left", fill="x", expand=True)
            kit.label(text, str(plan.get("name", "")), size=10).pack(anchor="w")
            kit.sub(text, str(plan.get("description", "")), wrap=560).pack(anchor="w")
            button = kit.Button(
                row,
                "创建",
                lambda key=plan.get("key"): self._create_own(key),
                kind="ghost",
            )
            button.pack(side="right")
            self._own_buttons[str(plan.get("key"))] = button

    def _create_own(self, kind: Any) -> None:
        self.app.run_async(
            lambda: self.bridge.create_own_plan(str(kind)),
            lambda result: self._after_plan_change(result, "已创建"),
        )

    # -- game processes ----------------------------------------------------

    def _toggle_game_awake(self, value: bool) -> None:
        self.save(game_keeps_awake=bool(value))

    def _add_game(self) -> None:
        name = self.game_entry.get().strip()
        if not name:
            return
        games = list(self.config.get("game_processes") or [])
        if name.lower() not in {game.lower() for game in games}:
            games.append(name)
            self.save(game_processes=games)
        self.game_entry.delete(0, "end")
        self.app.refresh_now()

    def _remove_game(self, name: str) -> None:
        games = [game for game in (self.config.get("game_processes") or []) if game != name]
        self.save(game_processes=games)
        self.app.refresh_now()

    def _pick_process(self) -> None:
        picker = _ProcessPicker(self)
        self.wait_window(picker.window)
        if picker.chosen:
            self.game_entry.delete(0, "end")
            self.game_entry.insert(0, picker.chosen)
            self._add_game()

    # -- gpu ---------------------------------------------------------------

    def _set_gpu(self, preference: str) -> None:
        self.app.run_async(
            lambda: self.bridge.set_gpu_preference(preference), self._gpu_done
        )

    def _gpu_done(self, result: dict[str, Any] | None) -> None:
        if result and result.get("supported"):
            self.notify("已应用", "good")
        else:
            self.notify((result or {}).get("message", "这块显卡不支持"), "bad")
        self._refresh_gpu()

    def _refresh_gpu(self) -> None:
        state = self.bridge.gpu_state()
        if not state.get("supported"):
            self.gpu_state.configure(
                text=f"没有找到可以设置的 NVIDIA 显卡。{state.get('message', '')}".strip()
            )
            return
        preference = state.get("preference") or "未知"
        load = state.get("utilisation")
        load_text = f"{load}%" if isinstance(load, int) and load >= 0 else "读不到"
        self.gpu_state.configure(text=f"当前偏好：{preference} · 负载：{load_text}")

    # -- refresh -----------------------------------------------------------

    def refresh(self, state: dict[str, Any]) -> None:
        config = self.config
        plans = list(state.get("plans") or [])
        guids = list(state.get("plan_guids") or [])
        self._plan_index = dict(zip(plans, guids, strict=False))

        active = state.get("active_plan") or ""
        if plans and list(self.plan_combo.cget("values")) != plans:
            self.plan_combo.configure(values=plans)
            self.edit_combo.configure(values=plans)
            if active in plans:
                self.plan_combo.set(active)
            if not self.edit_combo.get() and active in plans:
                self.edit_combo.set(active)
        self.active_label.configure(text=f"现在是：{active or '未知'}")

        games = list(config.get("game_processes") or [])
        signature = tuple(games)
        if getattr(self, "_games_signature", None) != signature:
            self._games_signature = signature
            for child in self.game_list.winfo_children():
                child.destroy()
            if not games:
                kit.sub(self.game_list, "还没有添加游戏进程。").pack(anchor="w")
            for name in games:
                row = tk.Frame(self.game_list, bg=COLORS["card_alt"])
                row.pack(fill="x", pady=2)
                kit.label(row, name, size=10).pack(side="left", padx=8, pady=4)
                kit.Button(row, "移除", lambda n=name: self._remove_game(n), kind="quiet").pack(
                    side="right"
                )
        self.game_awake.set(bool(config.get("game_keeps_awake", True)))

        if getattr(self, "_gpu_loaded", False) is False:
            self._gpu_loaded = True
            self._refresh_gpu()


class _ProcessPicker(tk.Toplevel):
    """A small window listing the running processes."""

    def __init__(self, page: PowerPage) -> None:
        super().__init__(page)
        self.title("选择进程")
        self.configure(bg=COLORS["bg"])
        self.geometry("460x460")
        self.transient(page.winfo_toplevel())
        self.chosen = ""
        self._rows: list[dict[str, Any]] = []

        frame = tk.Frame(self, bg=COLORS["bg"])
        frame.pack(fill="both", expand=True, padx=SPACE["lg"], pady=SPACE["lg"])
        kit.sub(frame, "已经在运行的程序，点一个就填进去。").pack(anchor="w")
        self.search = kit.entry(frame, "", width=30)
        self.search.pack(fill="x", pady=(8, 8))
        self.search.bind("<KeyRelease>", lambda _e: self._filter())
        self.list = tk.Listbox(
            frame,
            bg=COLORS["card"],
            fg=COLORS["text"],
            selectbackground=COLORS["accent_dim"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["stroke"],
            font=("Segoe UI", 10),
        )
        self.list.pack(fill="both", expand=True)
        self.list.bind("<Double-Button-1>", lambda _e: self._choose())
        buttons = tk.Frame(frame, bg=COLORS["bg"])
        buttons.pack(fill="x", pady=(8, 0))
        kit.Button(buttons, "选择", self._choose, kind="primary").pack(side="right")
        kit.Button(buttons, "取消", self.destroy, kind="quiet").pack(side="right", padx=(0, 8))

        page.app.run_async(page.bridge.list_processes, self._fill)

    def _fill(self, result: dict[str, Any] | None) -> None:
        if not self.winfo_exists():
            return
        rows = (result or {}).get("processes") or []
        self._rows = rows
        self._filter()

    def _filter(self) -> None:
        needle = self.search.get().strip().lower()
        self.list.delete(0, "end")
        for row in self._rows:
            name = str(row.get("name", ""))
            if needle and needle not in name.lower():
                continue
            self.list.insert("end", name)

    def _choose(self) -> None:
        selection = self.list.curselection()
        if not selection:
            return
        self.chosen = self.list.get(selection[0])
        self.destroy()
