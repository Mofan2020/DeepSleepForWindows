"""屏幕缩放：把写死的像素换算成当前缩放下的像素。

单独放一个模块，是因为它不需要 Tk：这样换算的算法在任何机器上都能测，
而这正是 200% 缩放下界面会不会糊的关键。

Tk 在 DPI 感知的进程里拿到的是真实物理像素。字体按点算，会自己变大；
写死的像素（画布大小、内边距、换行宽度）不会变小，所以每一个这样的
数字都要乘上这里的倍数。

``init_scale`` 只能调一次：间距表是原地改的，调两次就乘了两遍。
"""

from __future__ import annotations

from typing import Any

__all__ = ["px", "scale", "init_scale", "set_scale"]

#: 1.0 是 96 DPI。屏幕 200% 时是 2.0。
_SCALE = 1.0
_SCALED = False


def scale() -> float:
    """现在的缩放倍数。"""
    return _SCALE


def set_scale(value: float) -> float:
    """定下缩放倍数（测试用）。"""
    global _SCALE, _SCALED
    _SCALE = max(1.0, min(4.0, float(value)))
    _SCALED = True
    return _SCALE


def px(value: float) -> int:
    """把一个按 100% 画出来的像素数换成当前缩放下的像素数。"""
    return max(1, int(round(float(value) * _SCALE)))


def init_scale(root: Any) -> float:
    """按屏幕 DPI 定下缩放，并把间距表一起换算。

    ``root`` 只需要有一个 ``winfo_fpixels`` 方法。窗口必须先声明 DPI
    感知（见 :mod:`winsleep.ui.dpi`），否则 Tk 报的永远是 96，这里就什么
    也不会变。
    """
    global _SCALE, _SCALED
    if _SCALED:
        return _SCALE
    _SCALED = True
    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:  # noqa: BLE001 - 读不到就当 100%
        dpi = 96.0
    _SCALE = max(1.0, min(4.0, dpi / 96.0))
    if _SCALE > 1.001:
        try:
            root.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:  # noqa: BLE001 - 字体缩放失败不影响别的
            pass
    return _SCALE
