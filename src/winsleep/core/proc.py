"""起子进程的唯一出口。

Windows 上从窗口进程（会话 1）起一个控制台程序，不写 ``CREATE_NO_WINDOW``
就会闪一下黑框。用户看到的不是「工具跑了一下」，而是程序在骚扰他。

所以全程序只留这一处转接：要起外部命令就调这里，别自己去摸 ``subprocess``。
``tests/test_no_console_window.py`` 会扫源码，谁绕开这个文件直接调
``subprocess.run`` / ``Popen`` 而没带 ``creationflags``，那条测试就红。
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

__all__ = ["NO_WINDOW", "run", "run_hidden", "popen_hidden"]

#: 不弹控制台窗口。0x08000000 就是 ``CREATE_NO_WINDOW``；其它平台上没有这个顾虑。
NO_WINDOW: int = 0x08000000 if sys.platform == "win32" else 0


def run(
    args: list[str],
    timeout: float | None = 15,
    text: bool = True,
    encoding: str | None = None,
    errors: str = "replace",
) -> subprocess.CompletedProcess[Any]:
    """跑一条外部命令，收起它的控制台窗口，把输出带回来。

    解码默认按 UTF-8 加 ``replace``：Windows 上子进程的输出编码不一定跟控制台
    代码页一致，用 ``text=True`` 让它按本地代码页猜，中文会抛
    ``UnicodeDecodeError``，然后 ``stdout`` 变成 ``None``，后面读属性再炸一次。
    两个报错的根只有一个。
    """
    if text and encoding is None:
        encoding = "utf-8"
    return subprocess.run(
        args,
        capture_output=True,
        timeout=timeout,
        text=text,
        encoding=encoding if text else None,
        errors=errors if text else None,
        creationflags=NO_WINDOW,
        check=False,
    )


def run_hidden(args: list[str], timeout: float | None = 15) -> subprocess.CompletedProcess[Any]:
    """``run`` 的别名，读起来更能看出「这个不许闪黑框」。"""
    return run(args, timeout=timeout)


def popen_hidden(args: list[str]) -> subprocess.Popen[Any]:
    """起一个不等它结束的进程，同样不弹窗口。"""
    return subprocess.Popen(
        args,
        shell=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    )
