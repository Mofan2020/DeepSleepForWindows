# DeepSleep For Windows(Beta)

> **A Windows power and sleep manager, written in Python.** Idle-aware power plans, keep-awake, server mode, and rule-based automation.

![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2B%2011-blue.svg)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)
![License](https://img.shields.io/badge/License-MIT-yellow.svg)
![Release](https://img.shields.io/badge/release/Mofan2020/DeepSleepForWindows)

- **Version**: 0.6.0
- **Language**: Python 3.11+, Tkinter
- **License**: MIT

[中文文档](./README.zh-CN.md) · [Releases](https://github.com/Mofan2020/DeepSleepForWindows/releases)

## What it does

Windows ships with a power settings panel and a `powercfg` command line. Neither one
can answer the question people actually have: *switch my machine to the quiet plan
when I walk away, and back to the fast one when I sit down again.*

DeepSleep For Windows does that, and it lets you write your own rules on top. What
the macOS build does with sleep and power, this does with power plans and
keep-awake requests - the same shape, Windows' own machinery.

- **Idle-aware power plans** - after N minutes without a keypress or a mouse move,
  and with the CPU below a threshold, switch to a quiet power plan. Come back and it
  switches straight back.
- **Keep awake** - hold the system, and optionally the display, awake. Either until
  it is switched off, or for a set number of minutes that ends on its own.
- **Game detection** - while a game is running, stay on the fast plan and hold the
  machine awake.
- **Server mode** - keep the machine awake indefinitely and lock the screen once
  nobody has been at the keyboard for a while.
- **Scheduled sleep and wake** - go to sleep at a clock time, in N minutes, or wake
  the machine at a time on chosen weekdays. Wake-ups are scheduled tasks with
  "wake the computer to run this task" set.
- **Automation rules** - combine idle time, CPU load, a running process, a time
  window or a weekday, and run an action when they all hold.
- **System monitor** - CPU, memory, disk, GPU load, the biggest processes, and power: a laptop
  reports the whole machine through its battery, a desktop reports what each part draws (CPU
  package, memory, graphics card), never presented as a whole-machine figure; with graphs that
  keep the last minute.
- **Alert rules** - your own thresholds on CPU, memory, disk, a single process or
  the temperature, with a hold time. An alert only tells you; nothing is killed.
- **Hung windows** - the applications Windows says stopped responding, with a way to
  end them.
- **External activity** - a record of every power plan change this program did not
  make, so "something keeps changing my plan" has an answer.
- **Quick quit** - one hotkey ends the programs on a list, together with their
  children. The list is yours, and system processes are never on it.
- **Runs in the background** - two scheduled tasks, one for the daemon and one for
  the agent, so it keeps working with the window closed. You can install, start and
  stop them from the window.
- **Your own power plans** - copy a plan and change what is inside it: when the
  screen goes dark, when the machine sleeps, when it hibernates, how far the
  processor may drop. Restore a built-in plan to the values Windows ships with.
- **Two ready-made plans** - *DSForWin 最节能* and *DSForWin 最高性能*, created on
  demand from a copy of the Balanced plan.
- **GPU power saving** - set the graphics preference to power saving or maximum
  performance, and watch the load the driver reports.
- **A window, if you want one** - a Tkinter interface with a sidebar, one page per
  topic. No browser runtime, no .NET: Tk is part of every Windows Python build.
- **The log, live** - read the log while it is being written, trim it by line count
  or by age, or clear it.
- **Stays out of the way** - a tray icon in the notification area, and only one
  copy of the program running at a time.
- **Updates itself** - it checks the GitHub releases, and replaces its own file
  when there is a newer version. The background tasks are pointed at the new
  file afterwards, so moving the program never leaves them behind.

Two pages are honest about the platform rather than pretending. Windows has no
general CPU temperature interface (laptop sensors live behind vendor drivers), so
the temperature page shows what can be read and says so when nothing can. Fan
control has no Windows equivalent at all - it belongs to the vendor's embedded
controller - so it is not offered.

## How it works

Windows runs background services in a session that has no keyboard and no mouse.
A process there cannot tell whether anyone is at the computer - it always looks
idle. DeepSleep For Windows therefore runs in two halves:

```
DeepSleepForWindows daemon    session 0    power plans, rules, keep-awake, schedule
      ▲                            (loopback TCP, newline-delimited JSON)
      ▼
DeepSleepForWindows agent     session 1    reads the real idle time, locks the screen,
                                           lists hung windows, shows alerts
DeepSleepForWindows.exe       session 1    the Tkinter window (optional)
```

The agent is the only part that talks to the Win32 API. The rule engine, the
config store and the power plan handling are plain Python. The system data comes
from the Windows API, the registry or `psutil` - never from the output of a
command line tool, which is localized and would read differently on a German
machine than on a Chinese one. There is no pywin32, no .NET, no PowerShell.

## The window

One sidebar, one page at a time:

| Group | Pages |
| --- | --- |
| 保持清醒 | 总览 · 完全控制 · 电源设置 |
| 计划 | 定时与唤醒 · 自动化 · 服务器模式 |
| 系统 | 系统监控 · 告警规则 · 温度 · 未响应应用 · 外部活动 · 快速退出 |
| 维护 | 更新 · 运行日志 · 微软遥测 · 卸载 |

Closing the window hides it in the notification area; the programs keeps managing
the machine. Quit from the tray menu.

## Install

Download the zip from [Releases](https://github.com/Mofan2020/DeepSleepForWindows/releases).
Unpacking it gives you **one `DeepSleepForWindows.exe`**, nothing else. Put it
wherever you like and start it by double clicking it.

To register the background tasks, press **Install** in the window. You can also
do it from a terminal:

```bat
DeepSleepForWindows.exe install
```

That registers two scheduled tasks. The daemon starts at logon, and the agent
starts in your own session so it can read the real idle time. A third task for the
tray icon is registered too, but only if the machine allows it — the daemon and
the agent are what matter, so a refused tray task does not fail the install.

To open the window: double click the exe, or

```bat
DeepSleepForWindows.exe gui
```

To remove everything:

```bat
DeepSleepForWindows.exe uninstall
```

The program has no console window, so double clicking it does not flash a black
box. When something goes wrong it shows a message box with the reason and the
place of the log file.

Double clicking asks Windows for administrator rights, because changing power
plans and restoring their defaults needs them. If you say no, the program keeps
running with what it can do and writes the reason to the log.

## Command line

```bat
DeepSleepForWindows gui                 open the window
DeepSleepForWindows tray                run in the notification area, no window
DeepSleepForWindows status          print the current state as JSON
DeepSleepForWindows plans           list the power plans
DeepSleepForWindows switch "Balanced"   switch the power plan now
DeepSleepForWindows lock            lock the screen now
DeepSleepForWindows hold 30         do not sleep for 30 minutes (off to cancel)
DeepSleepForWindows sleep [--hibernate]  put the machine to sleep now
DeepSleepForWindows wake             the action of a planned wake-up task
DeepSleepForWindows update           check for a newer version and install it
DeepSleepForWindows doctor              check that the setup is right
DeepSleepForWindows selftest            check that the bundle is complete
DeepSleepForWindows install             register the scheduled tasks
DeepSleepForWindows restart             restart the background service
DeepSleepForWindows uninstall           remove them
```

## Configuration

The settings live in `%ProgramData%\DeepSleepForWindows\config.json` (or
`%LOCALAPPDATA%\DeepSleepForWindows\config.json` when running from source). The window edits
them; the file is plain JSON and can be edited by hand.

```json
{
  "idle_plan": "Power saver",
  "active_plan": "Balanced",
  "idle_seconds": 600,
  "idle_cpu_percent": 15.0,
  "game_processes": ["steam.exe", "yysls.exe"],
  "game_keeps_awake": true,
  "server_mode": false,
  "server_lock_seconds": 300,
  "keep_awake": false,
  "rules": [],
  "display_keep_awake": false,
  "sleep_until": 0.0,
  "monitor_enabled": false,
  "monitor_cpu_percent": 85.0,
  "monitor_ram_percent": 90.0,
  "monitor_disk_percent": 90.0,
  "monitor_hold_seconds": 60,
  "monitor_process_ram_mb": 4096,
  "alert_rules": [],
  "wake_entries": [],
  "quick_quit_targets": [],
  "quick_quit_hotkey": "Ctrl+Alt+Q",
  "last_page": "dashboard",
  "log_max_lines": 0,
  "log_max_age_days": 0.0,
  "keep_awake_until": 0.0,
  "last_plan_guid": ""
}
```

`keep_awake_until` is when the timed "do not sleep" hold ends, as a Unix
timestamp in seconds. `0` means no hold. It is a deadline rather than a switch,
so closing the window or restarting the program neither cancels it nor extends
it.

`log_max_lines` and `log_max_age_days` trim the log file for you. Both are `0`
means no limit.

### Rule conditions

| Condition | Value | Meaning |
| --- | --- | --- |
| `idle_at_least` | seconds | The user has been idle for at least this long. A unit is understood too: `10m`, `2h`, `1d`. |
| `idle_below` | seconds | The user has been idle for less than this long. A unit is understood too. |
| `cpu_below` | percent | Total CPU usage is below this. |
| `cpu_above` | percent | Total CPU usage is at or above this. |
| `process_running` | name | A process with this name is running. `.exe` is optional. |
| `time_window` | `HH:MM-HH:MM` | The local time is inside this window. Wraps past midnight. |
| `day_of_week` | `mon,tue,…` | Today is one of these days. |

### Rule actions

| Action | Value | Meaning |
| --- | --- | --- |
| `set_power_plan` | plan name | Switch the power plan. |
| `keep_awake` | `on` / `off` | Hold the machine awake. |
| `lock_screen` | – | Lock the workstation. |
| `run_command` | command line | Run a command. |

## Building from source

```sh
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
```

The Windows build is a PyInstaller bundle; see `main.spec`.

## Notes

- The idle time can only be read from inside the user's own session. That is why
  the agent exists, and why a tool that only runs as a service can never tell
  whether the machine is idle.
- Remote control software that injects synthetic input (AnyDesk, some other
  remote tools) keeps the system looking busy. DeepSleep For Windows's own rules can work
  around that by using a `process_running` condition instead of an idle one.

## Signing

The released `.exe` is signed with a code signing certificate and carries a
DigiCert RFC 3161 timestamp, so the signature stays valid after the
certificate expires.

The certificate is issued by a private CA (ServBay User CA), which Windows does
not trust by default, so the first run may say "Unknown publisher". Install the
root certificate from the repository to get rid of that:

```bat
certutil -addstore Root certificates\ServBay-User-CA-ECC-Root.crt
```

Have a look at the fingerprint before you install it:

```bat
certutil -dump certificates\ServBay-User-CA-ECC-Root.crt
```

## License

MIT. See [LICENSE](./LICENSE).
