"""The window: a Tkinter shell with a sidebar and one page at a time.

Why Tkinter: the program ships as a single executable with no
installer, and Tk is the one user interface toolkit that is part of
every Python build on Windows.  A web view meant shipping a browser
runtime and a .NET bridge for a window that mostly shows numbers; this
is smaller, starts faster, and works on a machine with nothing else
installed.

The window is optional, exactly as before: the daemon does the work, and
closing the window puts it in the notification area.
"""

from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Any

from ..core import windowlink
from ..version import DISPLAY_NAME
from ..version import __version__ as VERSION
from .dpi import make_dpi_aware, set_app_id
from .kit import toast
from .pages import PAGES, SIDEBAR
from .startup import claim_window, close_window
from .theme import COLORS, FONT, apply_ttk_style, init_scale, px

log = logging.getLogger("winsleep.ui")

WINDOW_SIZE = (1160, 800)
MIN_SIZE = (980, 680)
SIDEBAR_WIDTH = 224

#: 任务栏上的身份。没有它，任务栏按 exe 路径分组并用窗口自己设的图标
#: （Tk 默认那只羽毛）。
APP_ID = "com.skyc8266.deepsleepforwindows"

#: The message a thread gets when it is asked to stop.
WM_QUIT = 0x0012
WM_HOTKEY = 0x0312


class Shell(tk.Tk):
    """The main window."""

    def __init__(self, bridge: Any) -> None:
        # 必须在 Tk 之前：进程的 DPI 感知只能设置一次，窗口建好之后再设
        # 就是空操作，200% 缩放下会一直是放大过的模糊画面。
        make_dpi_aware()
        set_app_id(APP_ID)
        super().__init__()
        init_scale(self)
        self.bridge = bridge
        self.state: dict[str, Any] = {}
        self.service_status: dict[str, Any] = {}
        self.hotkey_status: dict[str, Any] = {"ok": False, "message": "还没有注册"}
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stop = threading.Event()
        self._pages: dict[str, Any] = {}
        self._nav_items: dict[str, tuple[tk.Frame, tk.Label]] = {}
        self._current = ""
        self._tray: Any = None
        self._show_server: Any = None
        self._hotkey_thread: _HotkeyThread | None = None
        self._hotkey_text = ""
        self._hotkey_attempt = 0.0
        self._polls = 0

        self.title(DISPLAY_NAME)
        self.configure(bg=COLORS["bg"])
        self._apply_icon()
        self._place_window()
        FONT.bind(self)
        apply_ttk_style(self)

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._start_polling()
        self._restore_page()
        self.after(800, self._show_update_result)

    # -- the frame ---------------------------------------------------------

    def _apply_icon(self) -> bool:
        """给窗口用程序自己的图标，而不是 Tk 那只羽毛。

        ``iconbitmap(default=...)`` 一句管住主窗口和之后弹出的每个
        Toplevel；``iconphoto`` 是给没有 .ico 的场合留的后路。两条都失败
        也只是图标不对，不影响别的。
        """
        try:
            from ..gui.app import _assets_dir

            assets = _assets_dir()
        except Exception as exc:  # noqa: BLE001 - 图标不值得失败
            log.debug("the icon folder could not be found: %s", exc)
            return False

        ok = False
        icon = assets / "icon.ico"
        if icon.is_file():
            try:
                self.iconbitmap(default=str(icon))
                ok = True
            except tk.TclError as exc:
                log.debug("the .ico could not be used: %s", exc)
        image = assets / "icon.png"
        if image.is_file():
            try:
                # 引用要留着：PhotoImage 被回收，图标就没了。
                self._icon_image = tk.PhotoImage(file=str(image))
                self.iconphoto(True, self._icon_image)
                ok = True
            except tk.TclError as exc:
                log.debug("the .png could not be used: %s", exc)
        if not ok:
            log.warning("no window icon was found in %s", assets)
        return ok

    def _place_window(self) -> None:
        """按屏幕缩放定窗口大小，并保证它装得下。

        200% 缩放下一块 2560×1440 的屏幕只有 1280×720 的有效区域，直接
        ``1160x800`` 会有一截跑到屏幕外面；按可用尺寸夹一下。
        """
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        width = min(px(WINDOW_SIZE[0]), int(screen_w * 0.94))
        height = min(px(WINDOW_SIZE[1]), int(screen_h * 0.88))
        left = max(0, (screen_w - width) // 2)
        top = max(0, (screen_h - height) // 2 - px(20))
        self.geometry(f"{width}x{height}+{left}+{top}")
        self.minsize(
            min(px(MIN_SIZE[0]), int(screen_w * 0.7)),
            min(px(MIN_SIZE[1]), int(screen_h * 0.62)),
        )
        log.info(
            "the window is %dx%d on a %dx%d screen (scale %.2f)",
            width,
            height,
            screen_w,
            screen_h,
            px(100) / 100.0,
        )

    # -- layout ------------------------------------------------------------

    def _build(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = tk.Frame(self, bg=COLORS["sidebar"], width=px(SIDEBAR_WIDTH))
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_propagate(False)

        brand = tk.Frame(sidebar, bg=COLORS["sidebar"])
        brand.pack(fill="x", padx=px(18), pady=(px(20), px(14)))
        tk.Label(
            brand,
            text="DeepSleep",
            font=(FONT.family, 15, "bold"),
            fg=COLORS["text"],
            bg=COLORS["sidebar"],
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            brand,
            text="Windows 电源与睡眠",
            font=(FONT.family, 9),
            fg=COLORS["faint"],
            bg=COLORS["sidebar"],
            anchor="w",
        ).pack(anchor="w")

        nav = tk.Frame(sidebar, bg=COLORS["sidebar"])
        nav.pack(fill="both", expand=True, padx=px(10))
        for group, keys in SIDEBAR:
            tk.Label(
                nav,
                text=group,
                font=(FONT.family, 8, "bold"),
                fg=COLORS["faint"],
                bg=COLORS["sidebar"],
                anchor="w",
            ).pack(fill="x", padx=px(8), pady=(px(12), px(4)))
            for key in keys:
                page_class = PAGES[key]
                self._add_nav_item(nav, key, page_class.title)

        footer = tk.Frame(sidebar, bg=COLORS["sidebar"])
        footer.pack(fill="x", padx=px(16), pady=px(14))
        dot_row = tk.Frame(footer, bg=COLORS["sidebar"])
        dot_row.pack(fill="x")
        self._dot = tk.Canvas(
            dot_row, width=px(8), height=px(8), bg=COLORS["sidebar"], highlightthickness=0
        )
        self._dot.pack(side="left", pady=px(2))
        self._dot.create_oval(0, 0, px(8), px(8), fill=COLORS["faint"], outline="")
        self._footer_text = tk.Label(
            dot_row,
            text="后台服务",
            font=(FONT.family, 9),
            fg=COLORS["sub"],
            bg=COLORS["sidebar"],
            anchor="w",
        )
        self._footer_text.pack(side="left", padx=(px(8), 0))
        self._footer_hint = tk.Label(
            footer,
            text="关闭窗口后仍在通知区域运行",
            font=(FONT.family, 8),
            fg=COLORS["faint"],
            bg=COLORS["sidebar"],
            anchor="w",
            justify="left",
            wraplength=px(184),
        )
        self._footer_hint.pack(anchor="w", pady=(px(6), 0))
        # 只在后台服务没跑、或者跑的是另一个版本时才出现。
        self._footer_action = tk.Label(
            footer,
            text="",
            font=(FONT.family, 9, "bold"),
            fg=COLORS["accent"],
            bg=COLORS["sidebar"],
            anchor="w",
            cursor="hand2",
        )
        self._footer_action.bind("<Button-1>", lambda _event: self._fix_service())

        right = tk.Frame(self, bg=COLORS["bg"])
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        header = tk.Frame(right, bg=COLORS["bg"])
        header.grid(row=0, column=0, sticky="ew", padx=px(26), pady=(px(22), px(10)))
        self._title = tk.Label(
            header,
            text="",
            font=FONT.title(),
            fg=COLORS["text"],
            bg=COLORS["bg"],
            anchor="w",
        )
        self._title.pack(anchor="w")
        self._subtitle = tk.Label(
            header,
            text="",
            font=(FONT.family, 9),
            fg=COLORS["sub"],
            bg=COLORS["bg"],
            anchor="w",
        )
        self._subtitle.pack(anchor="w", pady=(px(4), 0))

        self._container = tk.Frame(right, bg=COLORS["bg"])
        self._container.grid(row=1, column=0, sticky="nsew")

    def _add_nav_item(self, parent: tk.Misc, key: str, title: str) -> None:
        row = tk.Frame(parent, bg=COLORS["sidebar"], cursor="hand2")
        row.pack(fill="x", pady=px(1))
        bar = tk.Frame(row, bg=COLORS["sidebar"], width=px(3))
        bar.pack(side="left", fill="y")
        text = tk.Label(
            row,
            text=title,
            font=(FONT.family, 10),
            fg=COLORS["sub"],
            bg=COLORS["sidebar"],
            anchor="w",
            padx=px(12),
            pady=px(7),
        )
        text.pack(side="left", fill="x", expand=True)

        def enter(_event: tk.Event) -> None:
            if key != self._current:
                for widget in (row, text):
                    widget.configure(bg=COLORS["hover"])

        def leave(_event: tk.Event) -> None:
            if key != self._current:
                for widget in (row, text):
                    widget.configure(bg=COLORS["sidebar"])

        for widget in (row, text):
            widget.bind("<Button-1>", lambda _e, k=key: self.goto(k))
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)
        self._nav_items[key] = (row, text)

    # -- navigation --------------------------------------------------------

    def _restore_page(self) -> None:
        key = "dashboard"
        try:
            config = self.bridge.get_state().get("config") or {}
            saved = str(config.get("last_page") or "")
            if saved in PAGES:
                key = saved
        except Exception:  # noqa: BLE001 - the window still opens
            pass
        self.goto(key)

    def goto(self, key: str) -> None:
        if key not in PAGES:
            return
        page = self._pages.get(key)
        if page is None:
            page = PAGES[key](self._container, self)
            self._pages[key] = page

        for name, (row, text) in self._nav_items.items():
            selected = name == key
            colour = COLORS["select"] if selected else COLORS["sidebar"]
            row.configure(bg=colour)
            text.configure(
                bg=colour,
                fg=COLORS["text"] if selected else COLORS["sub"],
                font=(FONT.family, 10, "bold" if selected else "normal"),
            )
            bar = row.winfo_children()[0]
            if isinstance(bar, tk.Frame):
                bar.configure(bg=COLORS["accent"] if selected else colour)

        for other_key, other in self._pages.items():
            if other_key != key:
                other.pack_forget()
        page.pack(fill="both", expand=True)

        self._current = key
        self._title.configure(text=page.title)
        self._subtitle.configure(text=page.subtitle)
        page.on_show()
        if self.state:
            page.refresh(self.state)
        page.scroll.to_top()
        self._remember_page(key)

    def _remember_page(self, key: str) -> None:
        if (self.state.get("config") or {}).get("last_page") == key:
            return
        try:
            self.bridge.save_config({"last_page": key})
            if self.state.get("config") is not None:
                self.state["config"]["last_page"] = key
        except Exception:  # noqa: BLE001 - remembering is a nicety
            pass

    # -- state -------------------------------------------------------------

    def _start_polling(self) -> None:
        thread = threading.Thread(target=self._poll_loop, name="winsleep-poll", daemon=True)
        thread.start()
        self.after(200, self._drain)

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            try:
                state = self.bridge.get_state()
            except Exception as exc:  # noqa: BLE001 - keep polling
                log.debug("the state could not be read: %s", exc)
                state = {}
            self._polls += 1
            if self._polls % 5 == 0:
                try:
                    state["service_status"] = self.bridge.service_status()
                except Exception:  # noqa: BLE001
                    pass
            try:
                self._queue.put_nowait(state)
            except queue.Full:
                pass
            self._stop.wait(1.0)

    def _drain(self) -> None:
        latest: dict[str, Any] | None = None
        while True:
            try:
                latest = self._queue.get_nowait()
            except queue.Empty:
                break
        if latest:
            self.state = latest
            service = latest.get("service_status")
            if isinstance(service, dict):
                self.service_status = service
            self._update_footer()
            page = self._pages.get(self._current)
            if page is not None:
                try:
                    page.refresh(latest)
                except Exception:  # noqa: BLE001 - one page must not kill the loop
                    log.exception("the page %s could not be refreshed", self._current)
            self._sync_hotkey()
        self.after(1000, self._drain)

    def _show_update_result(self) -> None:
        """Tell the user what the last update did.

        The program that ran the update is the one that died, so the
        result is left in a file.  The window that comes back up is the
        one that says it.
        """
        try:
            result = self.bridge.update_result()
        except Exception:  # noqa: BLE001 - a missing note is not an error
            return
        if not result:
            return
        status = str(result.get("status") or "")
        message = str(result.get("message") or "")
        toast(self, message or status, "good" if status == "success" else "bad")

    def _update_footer(self) -> None:
        running = bool(self.state.get("daemon_running"))
        daemon_version = str(self.state.get("daemon_version") or "")
        mismatch = bool(running and daemon_version and daemon_version != VERSION)

        if not running:
            colour = COLORS["warn"]
            text = "后台服务 未运行"
            hint = "电源计划、防睡眠、定时唤醒都不会生效"
            action = "启动后台服务"
        elif mismatch:
            colour = COLORS["warn"]
            text = f"后台服务停在 {daemon_version}"
            hint = f"窗口是 {VERSION}，两半不是一个版本"
            action = "重启后台服务"
        else:
            colour = COLORS["good"]
            text = "后台服务 运行中"
            hint = f"关闭窗口后仍在通知区域运行 · v{VERSION}"
            action = ""

        self._dot.delete("all")
        self._dot.create_oval(0, 0, px(8), px(8), fill=colour, outline="")
        self._footer_text.configure(text=text)
        self._footer_hint.configure(text=hint, fg=COLORS["warn"] if not running or mismatch else COLORS["faint"])
        if action:
            self._footer_action.configure(text=action)
            if not self._footer_action.winfo_ismapped():
                self._footer_action.pack(anchor="w", pady=(px(4), 0))
        else:
            self._footer_action.pack_forget()

    def _fix_service(self) -> None:
        """启动或重启后台服务。

        没跑就装一遍再启动（任务可能还没注册）；版本不一致就重启 ——
        换掉了文件但正在跑的进程还是旧的，新页面问不到东西就是一片空白。
        """
        restart = str(self.state.get("daemon_version") or "") not in ("", VERSION)
        action = self.bridge.restart_service if restart else self.bridge.install_service
        self._footer_action.configure(text="正在处理…")

        def done(result: Any) -> None:
            result = result or {}
            ok = bool(result.get("ok"))
            toast(
                self,
                result.get("message") or ("已完成" if ok else "没能启动后台服务"),
                "good" if ok else "bad",
            )
            self.refresh_now()

        self.run_async(action, done)

    def refresh_now(self) -> None:
        """Ask for a fresh state instead of waiting for the next tick."""
        try:
            self._queue.put_nowait(self.bridge.get_state())
        except Exception:  # noqa: BLE001
            pass

    def save_config(self, fields: dict[str, Any]) -> dict[str, Any]:
        try:
            result = self.bridge.save_config(fields)
        except Exception as exc:  # noqa: BLE001 - the page has to know
            return {"ok": False, "message": str(exc)}
        config = result.get("config")
        if isinstance(config, dict):
            self.state.setdefault("config", {}).update(config)
        if not result.get("ok"):
            toast(self, result.get("message", "设置没写进去"), "bad")
        return result

    def run_async(self, work: Any, done: Any = None) -> None:
        """Run something slow off the interface thread."""

        def runner() -> None:
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001 - reported to the caller
                log.exception("a background action failed")
                result = {"ok": False, "message": str(exc)}
            if done is not None:
                self.after(0, lambda: done(result))

        threading.Thread(target=runner, daemon=True).start()

    # -- hotkey ------------------------------------------------------------

    def _sync_hotkey(self) -> None:
        text = str((self.state.get("config") or {}).get("quick_quit_hotkey") or "")
        thread = self._hotkey_thread
        if text == self._hotkey_text and thread is not None and thread.is_alive():
            return
        # A thread that died failed to register (usually because another
        # program holds the key).  Trying again now and then is how it
        # comes back once that program lets go - but not every second.
        if (
            text == self._hotkey_text
            and thread is not None
            and time.time() - self._hotkey_attempt < 10
        ):
            return
        self._hotkey_text = text
        self._stop_hotkey()
        if not text or sys.platform != "win32":
            self.hotkey_status = {"ok": False, "message": "快捷键只在 Windows 上注册。"}
            return
        self._hotkey_attempt = time.time()
        thread = _HotkeyThread(self, text)
        thread.start()
        self._hotkey_thread = thread

    def _stop_hotkey(self) -> None:
        thread = self._hotkey_thread
        self._hotkey_thread = None
        if thread is not None:
            thread.stop()

    def on_hotkey(self) -> None:
        """The key was pressed: end what is on the list."""
        self.after(0, lambda: self._run_quick_quit())

    def _run_quick_quit(self) -> None:
        def done(result: dict[str, Any] | None) -> None:
            result = result or {}
            toast(self, result.get("message", "快速退出"), "good" if result.get("ok") else "bad")

        self.run_async(lambda: self.bridge.run_quick_quit(False), done)

    # -- window, tray, quitting --------------------------------------------

    def show_window(self) -> None:
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
        except tk.TclError:
            pass
        self.refresh_now()

    def _on_close(self) -> None:
        close_window(
            self._tray is not None,
            hide=self.withdraw,
            quit_app=self.quit_app,
        )

    def attach_tray(self, tray_icon: Any) -> None:
        self._tray = tray_icon

    def attach_show_server(self, server: Any) -> None:
        self._show_server = server

    def quit_app(self) -> None:
        self._stop.set()
        self._stop_hotkey()
        if self._show_server is not None:
            try:
                self._show_server.stop()
            except Exception:  # noqa: BLE001 - ending anyway
                pass
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:  # noqa: BLE001 - ending anyway
                pass
        try:
            self.destroy()
        except tk.TclError:
            pass


class _HotkeyThread(threading.Thread):
    """Registers one global hotkey and waits for it.

    ``RegisterHotKey`` needs a thread with a message queue, and the key
    belongs to that thread until it exits.  Stopping therefore means
    posting ``WM_QUIT`` to it rather than unregistering from outside.
    """

    def __init__(self, app: Shell, text: str) -> None:
        super().__init__(name="winsleep-hotkey", daemon=True)
        self.app = app
        self.text = text
        self._thread_id = 0

    def run(self) -> None:
        from ..core.quickquit import format_hotkey, parse_hotkey

        try:
            modifiers, key = parse_hotkey(self.text)
        except ValueError as exc:
            self.app.hotkey_status = {"ok": False, "message": str(exc)}
            return

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        # 1 is the id of this registration; nothing else uses it.
        if not user32.RegisterHotKey(None, 1, modifiers, key):
            self.app.hotkey_status = {
                "ok": False,
                "message": f"{self.text} 注册失败，可能被别的程序占用了。",
            }
            return

        self.app.hotkey_status = {
            "ok": True,
            "text": format_hotkey(modifiers, key),
            "message": "",
        }
        try:
            from ctypes import wintypes

            message = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) != 0:
                if message.message == WM_HOTKEY:
                    self.app.on_hotkey()
        finally:
            try:
                user32.UnregisterHotKey(None, 1)
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        if not self._thread_id:
            return
        try:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        except Exception:  # noqa: BLE001 - the thread ends with the process anyway
            pass


# ---------------------------------------------------------------- starting


def _start_tray(shell: Shell) -> Any:
    from ..core import config as config_mod
    from ..core import install, paths, tray, winapi, winpower

    def _show() -> None:
        shell.after(0, shell.show_window)

    def _lock() -> None:
        winapi.lock_workstation()

    def _override(minutes: int) -> None:
        config = config_mod.load(paths.config_path())
        config.keep_awake_until = 0.0 if minutes <= 0 else time.time() + minutes * 60
        config_mod.save(config, paths.config_path())
        shell.after(0, shell.refresh_now)

    def _plans() -> list[tuple[str, str]]:
        return winpower.list_plans()

    def _switch(guid: str) -> None:
        winpower.set_active_plan(guid)
        shell.after(0, shell.refresh_now)

    def _quit() -> None:
        shell.after(0, shell.quit_app)

    def _beat() -> None:
        install.write_heartbeat(install.TRAY_HEARTBEAT)

    return tray.start_icon(
        on_show=_show,
        on_lock=_lock,
        on_quit=_quit,
        plan_choices=_plans,
        on_switch=_switch,
        heartbeat=_beat,
        on_override=_override,
    )


def run() -> int:
    """Open the window and run until it is closed for good."""
    from ..gui.bridge import Bridge

    try:
        from ..core import single

        instance = single.SingleInstance()
        instance.acquire()
        if claim_window(instance) != "first":
            return 0
    except Exception as exc:  # noqa: BLE001 - the window still opens
        log.warning("the single-instance lock could not be taken: %s", exc)
        instance = None

    bridge = Bridge()
    shell = Shell(bridge)
    bridge.attach_window(shell)

    # A second copy asks here, and the answer brings the window forward.
    try:

        def _bring_forward() -> None:
            shell.after(0, shell.show_window)

        server = windowlink.ShowRequestServer(_bring_forward)
        server.start()
        shell.attach_show_server(server)
        log.info("the window can be asked to come forward on 127.0.0.1:%d", server.port)
    except Exception as exc:  # noqa: BLE001 - the window still opens
        log.warning("the window cannot be asked to come forward: %s", exc)

    # The old standalone tray task must go, or the next logon puts a
    # second icon up next to this one.
    try:
        from ..core import install as install_mod

        install_mod.retire_tray_task()
    except Exception as exc:  # noqa: BLE001
        log.debug("the old tray task could not be retired: %s", exc)

    try:
        tray_icon = _start_tray(shell)
    except Exception as exc:  # noqa: BLE001 - the window still opens
        log.warning("the notification area icon is not available: %s", exc)
        tray_icon = None
    if tray_icon is not None:
        shell.attach_tray(tray_icon)

    try:
        shell.mainloop()
    finally:
        shell._stop.set()  # noqa: SLF001 - same module's state
        if instance is not None:
            try:
                instance.release()
            except Exception:  # noqa: BLE001 - ending anyway
                pass
    return 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    from ..core import paths

    # 日志文件可能只允许管理员写（它由提权或 SYSTEM 的那一半建下）。写不
    # 进去只该少一份记录，不该让窗口开不出来。
    try:
        handler: logging.Handler = logging.FileHandler(paths.log_path(), encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        )
        logging.getLogger().addHandler(handler)
    except OSError as exc:
        logging.getLogger("winsleep.ui").warning("the log file is not writable: %s", exc)
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
