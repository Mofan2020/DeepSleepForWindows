"""The user's own rules: when this holds, do that."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .. import kit
from ..theme import COLORS
from .base import Page

__all__ = ["AutomationPage"]

CONDITIONS = {
    "idle_at_least": ("空闲至少（分钟）", "10"),
    "idle_below": ("空闲少于（分钟）", "2"),
    "cpu_above": ("CPU 高于（%）", "60"),
    "cpu_below": ("CPU 低于（%）", "10"),
    "process_running": ("进程在运行（名字）", "game.exe"),
    "time_window": ("时间段（HH:MM-HH:MM）", "09:00-18:00"),
    "day_of_week": ("星期（mon,tue,…）", "mon,tue,wed,thu,fri"),
}

ACTIONS = {
    "set_power_plan": "切换电源计划",
    "keep_awake": "保持清醒（on / off）",
    "lock_screen": "锁定屏幕",
    "run_command": "运行一条命令",
}


class AutomationPage(Page):
    key = "automation"
    title = "自动化"
    subtitle = "条件都成立时执行动作；规则比内置的空闲逻辑优先"
    group = "计划"

    def build(self) -> None:
        rules = self.card("规则", "从上往下按优先级执行，高的先算")
        self.rule_list = tk.Frame(rules.body, bg=COLORS["card"])
        self.rule_list.pack(fill="x")

        add = self.card("加一条规则")
        form = tk.Frame(add.body, bg=COLORS["card"])
        form.pack(fill="x")
        form.grid_columnconfigure(1, weight=1)

        kit.sub(form, "名字").grid(row=0, column=0, sticky="w", pady=4)
        self.name_entry = kit.entry(form, "", width=28)
        self.name_entry.grid(row=0, column=1, sticky="w", padx=(12, 0))

        kit.sub(form, "条件").grid(row=1, column=0, sticky="w", pady=4)
        self.condition_combo = kit.combo(
            form,
            [f"{key} · {value[0]}" for key, value in CONDITIONS.items()],
            f"idle_at_least · {CONDITIONS['idle_at_least'][0]}",
            width=40,
            command=self._condition_changed,
        )
        self.condition_combo.grid(row=1, column=1, sticky="w", padx=(12, 0))

        kit.sub(form, "条件值").grid(row=2, column=0, sticky="w", pady=4)
        self.condition_value = kit.entry(form, CONDITIONS["idle_at_least"][1], width=28)
        self.condition_value.grid(row=2, column=1, sticky="w", padx=(12, 0))

        kit.sub(form, "动作").grid(row=3, column=0, sticky="w", pady=4)
        self.action_combo = kit.combo(
            form,
            [f"{key} · {value}" for key, value in ACTIONS.items()],
            f"set_power_plan · {ACTIONS['set_power_plan']}",
            width=40,
            command=self._action_changed,
        )
        self.action_combo.grid(row=3, column=1, sticky="w", padx=(12, 0))

        kit.sub(form, "动作值").grid(row=4, column=0, sticky="w", pady=4)
        self.action_value = kit.combo(form, [], "", width=30)
        self.action_value.grid(row=4, column=1, sticky="w", padx=(12, 0))

        kit.sub(form, "优先级").grid(row=5, column=0, sticky="w", pady=4)
        self.priority = kit.entry(form, "0", width=8)
        self.priority.grid(row=5, column=1, sticky="w", padx=(12, 0))

        kit.Button(add.body, "添加规则", self._add_rule, kind="primary").pack(
            anchor="w", pady=(10, 0)
        )

        hint = self.card("写法")
        kit.tip(
            hint.body,
            "条件值是纯数字的按秒理解，也可以写 10m、2h。"
            "时间段写成 22:00-07:00 会跨过午夜。"
            "进程名字不区分大小写，.exe 可以省略。"
            "规则没命中时内置的空闲切换照常工作。",
            wrap=760,
        ).pack(anchor="w")

    # -- form --------------------------------------------------------------

    def _condition_kind(self) -> str:
        return self.condition_combo.get().split(" · ", 1)[0]

    def _action_kind(self) -> str:
        return self.action_combo.get().split(" · ", 1)[0]

    def _condition_changed(self, _value: str) -> None:
        kind = self._condition_kind()
        self.condition_value.delete(0, "end")
        self.condition_value.insert(0, CONDITIONS.get(kind, ("", ""))[1])

    def _action_changed(self, _value: str) -> None:
        kind = self._action_kind()
        if kind == "set_power_plan":
            plans = list(self.state.get("plans") or [])
            self.action_value.configure(values=plans)
            if plans:
                self.action_value.set(plans[0])
        elif kind == "keep_awake":
            self.action_value.configure(values=["on", "off"])
            self.action_value.set("on")
        elif kind == "run_command":
            self.action_value.configure(values=[])
            self.action_value.set("")
        else:
            self.action_value.configure(values=[])
            self.action_value.set("")

    def _add_rule(self) -> None:
        name = self.name_entry.get().strip()
        if not name:
            self.notify("规则要有名字", "bad")
            return
        kind = self._condition_kind()
        value = self.condition_value.get().strip()
        if not value:
            self.notify("条件值不能空", "bad")
            return
        if kind in ("idle_at_least", "idle_below"):
            try:
                value = str(int(float(value) * 60))
            except ValueError:
                self.notify("这里要填分钟数", "bad")
                return
        action_kind = self._action_kind()
        action_value = self.action_value.get().strip()
        if action_kind == "set_power_plan" and not action_value:
            self.notify("先选一个电源计划", "bad")
            return
        try:
            priority = int(float(self.priority.get() or 0))
        except ValueError:
            priority = 0

        payload = {
            "name": name,
            "conditions": [{"kind": kind, "value": value}],
            "action": {"kind": action_kind, "value": action_value},
            "enabled": True,
            "priority": priority,
        }
        result = self.bridge.add_rule(payload)
        if result.get("ok"):
            self.notify("规则已添加", "good")
            self.name_entry.delete(0, "end")
            self.app.refresh_now()
        else:
            self.notify(result.get("message", "没添加成功"), "bad")

    def _remove_rule(self, name: str) -> None:
        result = self.bridge.remove_rule(name)
        self.notify("已删除" if result.get("ok") else "没有这条规则", "good")
        self.app.refresh_now()

    def _toggle_rule(self, name: str, value: bool) -> None:
        self.bridge.toggle_rule(name, value)
        self.app.refresh_now()

    # -- refresh -----------------------------------------------------------

    def refresh(self, state: dict[str, Any]) -> None:
        rules = list(self.config.get("rules") or [])
        signature = tuple(
            (rule.get("name"), rule.get("enabled"), rule.get("priority")) for rule in rules
        )
        if getattr(self, "_rules_signature", None) == signature:
            return
        self._rules_signature = signature

        for child in self.rule_list.winfo_children():
            child.destroy()
        if not rules:
            kit.sub(self.rule_list, "还没有规则。内置的空闲切换照常在跑。").pack(anchor="w")
            self._action_changed("")
            return

        for rule in sorted(rules, key=lambda item: -int(item.get("priority", 0))):
            row = tk.Frame(self.rule_list, bg=COLORS["card_alt"])
            row.pack(fill="x", pady=2)
            text = tk.Frame(row, bg=COLORS["card_alt"])
            text.pack(side="left", fill="x", expand=True, padx=8, pady=6)
            kit.label(text, str(rule.get("name", "")), size=10).pack(anchor="w")
            kit.sub(text, _summarise(rule), wrap=620).pack(anchor="w")
            kit.Button(
                row, "删除", lambda name=rule.get("name"): self._remove_rule(str(name)), kind="quiet"
            ).pack(side="right", padx=6)
            switch = kit.Switch(
                row,
                bool(rule.get("enabled", True)),
                lambda value, name=rule.get("name"): self._toggle_rule(str(name), value),
            )
            switch.pack(side="right")

        self._action_changed("")


def _summarise(rule: dict[str, Any]) -> str:
    conditions = []
    for condition in rule.get("conditions") or []:
        kind = str(condition.get("kind", ""))
        label = CONDITIONS.get(kind, (kind, ""))[0]
        conditions.append(f"{label}={condition.get('value', '')}")
    action = rule.get("action") or {}
    action_kind = str(action.get("kind", ""))
    action_text = ACTIONS.get(action_kind, action_kind)
    if action.get("value"):
        action_text = f"{action_text}：{action.get('value')}"
    return f"{'、'.join(conditions) or '无条件'} → {action_text}（优先级 {rule.get('priority', 0)}）"
