"""告诉 Windows 这个窗口自己会画，别替它放大。

默认情况下进程是 DPI 不感知的：在 125%/150%/200% 的缩放上，Windows 会把
整个窗口按位图画一遍再拉大，结果就是字发虚、控件边缘发糊。远程桌面到
一台 200% 缩放的机器上时这个差别特别明显，看着像「分辨率不够」。

声明感知之后 Tk 拿到的是真实像素，字体按点算会自己变大，但写死的像素
尺寸不会，所以 ``theme.init_scale`` 要跟着把画布、内边距、换行宽度一起
乘上来。

必须在 ``tk.Tk()`` 之前调用：进程的 DPI 感知只能设置一次，窗口建好之后
再设是空操作。
"""

from __future__ import annotations

import ctypes
import logging
import sys

__all__ = ["awareness_now", "make_dpi_aware", "set_app_id"]

log = logging.getLogger("winsleep.dpi")

#: -4 = DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)

_APPLIED = ""

#: 名字是给日志和 doctor 看的，数字是 Win32 的 PROCESS_DPI_AWARENESS。
_AWARENESS_NAMES = {0: "unaware", 1: "system", 2: "per-monitor"}


def awareness_now() -> tuple[int, str]:
    """这个进程**实际**的 DPI 感知，问的是系统，不是我们调了哪一个接口。

    「调了 SetProcessDPIAware 就算系统感知」是不成立的：感知只能设置一次，
    前面哪个接口先成功，后面几个都会失败，而失败的接口也可能返回「成功」。
    要报给用户看的是系统认的那个值。
    """
    if sys.platform != "win32":
        return -1, "not windows"
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.GetAwarenessFromDpiAwarenessContext.restype = ctypes.c_int
        value = int(
            user32.GetAwarenessFromDpiAwarenessContext(
                ctypes.c_void_p(user32.GetThreadDpiAwarenessContext())
            )
        )
    except (AttributeError, OSError):
        return -1, "unknown"
    return value, _AWARENESS_NAMES.get(value, f"unknown ({value})")


def make_dpi_aware() -> str:
    """声明 DPI 感知，返回系统认下来的那一档（写日志用）。

    三个接口按新旧顺序试：Win10 1703 起的 ``SetProcessDpiAwarenessContext``、
    Win8.1 的 ``SetProcessDpiAwareness``、Vista 起的 ``SetProcessDPIAware``。
    哪一个成功都行，全失败也只影响清楚程度，不影响能不能用。

    返回值问的是系统（见 :func:`awareness_now`），不是「我调了哪个接口」：
    感知只能设置一次，前面哪个先成功，后面几个都会失败，而失败的接口也
    可能回「成功」。报给用户看的得是系统认的那个值。
    """
    global _APPLIED
    if _APPLIED:
        return _APPLIED
    if sys.platform != "win32":
        _APPLIED = "not windows"
        return _APPLIED

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_bool
        user32.SetProcessDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
    except (AttributeError, OSError) as exc:
        log.debug("SetProcessDpiAwarenessContext is not available: %s", exc)

    value, name = awareness_now()
    if value >= 2:
        _APPLIED = name
        log.info("the window is drawn at the screen resolution (%s)", name)
        return _APPLIED

    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.c_int
        # 2 = PROCESS_PER_MONITOR_DPI_AWARE
        shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError) as exc:
        log.debug("SetProcessDpiAwareness is not available: %s", exc)

    value, name = awareness_now()
    if value >= 2:
        _APPLIED = name
        log.info("the window is drawn at the screen resolution (%s)", name)
        return _APPLIED

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDPIAware.restype = ctypes.c_bool
        user32.SetProcessDPIAware()
    except (AttributeError, OSError) as exc:
        log.debug("SetProcessDPIAware is not available: %s", exc)

    value, name = awareness_now()
    if value >= 1:
        _APPLIED = name
        # 系统级感知在单显示器上一样是清楚的，多显示器换屏时才不如每显示器。
        log.info("the window is drawn at the system resolution (%s)", name)
        return _APPLIED

    _APPLIED = "none"
    log.warning("the screen scaling is not known; the window may look soft")
    return _APPLIED


def set_app_id(app_id: str) -> None:
    """给进程一个自己的任务栏身份。

    没有这个，任务栏按钮按 exe 路径分组，图标取自窗口自己设的那个（Tk
    默认是一只羽毛）。设了 AppUserModelID，任务栏用 exe 里编译进去的图标，
    并且同名的一系列窗口会归到一起，而不是一个下载目录一个新组。
    """
    if sys.platform != "win32":
        return
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError) as exc:
        log.debug("the taskbar identity could not be set: %s", exc)
