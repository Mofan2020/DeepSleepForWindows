"""没有一处子进程会闪出黑框。

用户的原话：「DSFW 执行任何命令脚本都不该弹出黑框框（cmd.exe），不然 DSFW
就会骚扰到用户」。所以这条测试扫源码：谁直接调 ``subprocess.run`` /
``Popen`` / ``call`` 而没带 ``creationflags``，它就红。

从窗口进程（会话 1）起 ``reg`` / ``sc`` / ``schtasks`` 这类控制台程序，不带
``CREATE_NO_WINDOW`` 就会闪一下。闪一下不是性能问题，是程序在用户面前抖了一下，
而且他正用远程桌面看着这台机器。

转接层是 ``winsleep/core/proc.py``；那边自己调 ``subprocess`` 是它的本职，
列在白名单里。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

#: 允许直接摸 subprocess 的地方，以及为什么。
ALLOWED = {
    "core/proc.py": "转接层本身，NO_WINDOW 就定义在这里",
    "ui/pages/maintenance.py": "只在非 Windows 上用 xdg-open，那边没有控制台窗口",
}

CALL = re.compile(r"subprocess\.(run|Popen|call)\s*\(")


def _source_root() -> Path:
    override = os.environ.get("WINSLEEP_GUARD_ROOT")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[1] / "src" / "winsleep"


def _call_arguments(text: str, start: int) -> str:
    """从调用处往后取到括号配平为止，把这条调用的参数读全。"""
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return text[start:index]
        index += 1
    return text[start:]


def offenders() -> list[str]:
    """没带 creationflags 的调用，写成「文件:行号」。"""
    root = _source_root()
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative in ALLOWED:
            continue
        # macOS 打出来的包里，带扩展属性的文件旁边会多一个 ``._名字`` 的
        # AppleDouble，内容不是文本。它不是源码，跳过。
        if path.name.startswith("._"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for match in CALL.finditer(text):
            block = _call_arguments(text, match.start())
            if "creationflags" in block:
                continue
            line = text.count("\n", 0, match.start()) + 1
            found.append(f"{relative}:{line}")
    return found


def test_no_subprocess_call_can_open_a_console() -> None:
    found = offenders()
    assert not found, (
        "这些地方起子进程没带 creationflags，会闪黑框：\n"
        + "\n".join(found)
        + "\n改用 winsleep.core.proc.run() / popen_hidden()。"
    )


def test_the_guard_notices_a_missing_flag(tmp_path: Path) -> None:
    """守卫要证明会红：把少了一句话的调用放进去，它得报出来。"""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import subprocess\n\n\n"
        "def go() -> None:\n"
        '    subprocess.run(["reg", "query"], capture_output=True, text=True)\n',
        encoding="utf-8",
    )
    monkeypatch_root = str(tmp_path)
    previous = os.environ.get("WINSLEEP_GUARD_ROOT")
    os.environ["WINSLEEP_GUARD_ROOT"] = monkeypatch_root
    try:
        found = offenders()
    finally:
        if previous is None:
            os.environ.pop("WINSLEEP_GUARD_ROOT", None)
        else:
            os.environ["WINSLEEP_GUARD_ROOT"] = previous

    assert found == ["sample.py:5"]


def test_the_guard_accepts_a_call_that_sets_the_flag(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import subprocess\n\n\n"
        "def go() -> None:\n"
        '    subprocess.run(["reg", "query"], capture_output=True,'
        " creationflags=0x08000000)\n",
        encoding="utf-8",
    )
    previous = os.environ.get("WINSLEEP_GUARD_ROOT")
    os.environ["WINSLEEP_GUARD_ROOT"] = str(tmp_path)
    try:
        found = offenders()
    finally:
        if previous is None:
            os.environ.pop("WINSLEEP_GUARD_ROOT", None)
        else:
            os.environ["WINSLEEP_GUARD_ROOT"] = previous

    assert found == []


@pytest.fixture(autouse=True)
def _restore_guard_root():
    value = os.environ.get("WINSLEEP_GUARD_ROOT")
    yield
    if value is None:
        os.environ.pop("WINSLEEP_GUARD_ROOT", None)
    else:
        os.environ["WINSLEEP_GUARD_ROOT"] = value
