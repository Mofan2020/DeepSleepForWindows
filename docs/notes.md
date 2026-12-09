# 开发笔记

记录实现过程中的决策、踩过的坑、以及验证方式。面向后续维护者。

> 当前状态与设计取舍在本文件；v0.3.0 ~ v0.5.9 的逐版实施记录搬到了
> [notes-history.md](notes-history.md)，要查当时的排查过程去那儿翻。

## 架构

三个进程，两种会话：

```
daemon   session 0   电源计划、规则引擎、保持唤醒、状态纠偏、定时与唤醒、监控采样
   ↕  回环 TCP，逐行 JSON
agent    session 1   读真实空闲时间、执行锁屏、上报未响应窗口、弹告警
gui      session 1   Tkinter 界面（可选）
```

Windows 的后台服务跑在没有键鼠的会话里。那里的进程**永远看起来是空闲的**——`GetLastInputInfo` 在 session 0 返回一个无意义的巨大值，`GetForegroundWindow` 返回 0，`LockWorkStation` 直接返回 `False`。所以空闲判断和锁屏必须由 agent（session 1）来做，daemon 只负责电源。

端口在 daemon 启动时随机选，写进 `winsleep.port`，agent 读这个文件来连接。

## 为什么不用命令行解析

`powercfg /list` 和 `tasklist` 的输出是**本地化的**。中文系统上 `powercfg /list` 输出：

```
平衡的电源计划 GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (平衡)
```

英文系统上格式完全不同。任何基于正则的解析都只在一半机器上成立，在另一半上**静默拿到错值**（不报错，是错的）。

所以：

| 数据 | 来源 |
| --- | --- |
| 电源计划列表 | `winreg` 枚举 `SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes` |
| 当前 / 切换计划 | `powrprof.dll` 的 `PowerGetActiveScheme` / `PowerSetActiveScheme` |
| 进程列表 | `psutil` |
| 用户空闲时间 | `user32.GetLastInputInfo`（session 1） |
| 保持唤醒 | `kernel32.SetThreadExecutionState` |
| 锁屏 | `user32.LockWorkStation`（session 1） |

内置计划（平衡 / 高性能 / 节能 / 卓越性能）的显示名用**固定 GUID → 名字映射**，同时给中文和英文。自定义计划读注册表的 `FriendlyName`。

试过用 MUI 的 `LoadStringExW` 拿本地化名称，`ctypes` 属性查找不稳定，多次尝试拿不到可靠结果，放弃。

## 规则是用户写的，规则说了算

规则引擎（`rules.py`）和 daemon 是分开的。daemon 每个 tick 会：

1. 读配置里的规则
2. 拿当前的 snapshot 去评估（`evaluate()`）
3. 按优先级从高到低应用命中的动作

命中的 `set_power_plan` **覆盖**内置的空闲/游戏逻辑——用户明明白白写下来的规则，比程序猜的准。优先级高的先应用，同一个优先级里排在前面的先应用；低优先级的规则不能覆盖高优先级已经定下的计划。

`keep_awake` / `lock_screen` 同理。`run_command` 不带 shell 执行（`shell=False`），规则文件是用户自己的，但没必要把 shell 交出去。

`process_running` 条件需要真实的进程列表。daemon 把「游戏列表」和「所有规则里出现的进程名」合成一份，一次 `psutil` 查询，5 秒一次，不会因为规则多而变慢。

## 那台 Windows 机器上的开发环境

源码：`D:\skyc8266\dev\MyProjects\DeepSleepForWindows`

签名相关的文件在 `D:\skyc8266\dev\`：`signing.pfx`、`signing-password.txt`、`signtool.exe`、`ServBay-User-CA-ECC-Root.crt`。**都不在仓库里。**

一条命令构建 + 签名：

```bat
powershell -ExecutionPolicy Bypass -File D:\skyc8266\dev\build.ps1
```

脚本会依次做：装依赖、跑测试、PyInstaller 打包、跑 `selftest` 验包完整、签名并验证。

**PyInstaller 不能在 `C:\Windows\Temp` 下运行** —— 报 `Do not run pyinstaller from C:\Windows\Temp`，源码要放在正常的目录里。

**用 conda 的 Python 打包时，`Library\bin` 必须在 PATH 上。**

那台机器的 Python 是 Anaconda 的 3.13.9。它的 `_ctypes.pyd` 和 `_ssl.pyd` 动态依赖 `Library\bin` 里的 `ffi-8.dll`、`libcrypto-3-x64.dll`、`libssl-3-x64.dll`——conda 只在自己运行时用 `os.add_dll_directory` 把那个目录加进搜索路径，PyInstaller 分析依赖时是从 PATH 上找 DLL 的，所以它找不到，打出来的包会在 `import ctypes` 时报 `DLL load failed while importing _ctypes`。

`build.ps1` 里加了：

```powershell
$env:PATH = "$anaconda\Library\bin;$anaconda;$anaconda\Scripts;" + $env:PATH
```

PyInstaller 只会收**真正被 import 的**那些 DLL，不会把那个目录里 454 个 DLL（1.3 GB）都塞进去。

另一条路是把 `Library\bin` 下的 DLL 显式列进 spec 的 `binaries`，但那样每个 Anaconda 版本的名字都不一样（`ffi-8.dll`、`libffi-7.dll`……），不如改 PATH。

那台机器的 Python 是 Anaconda：`D:\skyc8266\dev\env\anaconda3\python.exe`。`where python` 的第一顺位就是它，但 `C:\Program Files\python` 也装了一个，脚本里用 `python` 时要留意是哪个。


## 打包时漏掉依赖的坑

0.1.0 发出去，用户双击就报：

```
the window needs pywebview, which is not part of this build
```

根因是 CI 只装了 `requirements-dev.txt`（pytest / ruff / pyinstaller），**没装运行时依赖**。运行时依赖写在 `pyproject.toml` 里，但 CI 从来没执行过 `pip install .`，所以 pywebview 根本不在构建环境里，自然也不在包里。

本地也一样：venv 里是 `pip install -e '.[dev]'` 装的，理论上会带运行时依赖，但那个 venv 是早期建的，pywebview 一直没补上。本地只跑了 `--version` 和 `status`，没开过窗口，所以也没发现。

修法：

1. CI 两个 job 都加 `pip install .`
2. spec 里用 `collect_submodules("webview")` 收全子模块 —— pywebview 的平台后端是运行时按名字 import 的，PyInstaller 看不见。Windows 后端还要 `clr`（pythonnet）。
3. **加 `selftest` 命令**，打包后问一遍 bundle「你齐了吗」，缺什么列出来。CI 里跑这一步，不过就不发。

第 3 条是关键：靠人肉点开界面才能发现的打包问题，不该靠人肉发现。

**教训**：PyInstaller 的 hidden import 只能覆盖「静态可见」的 import。运行时按名字加载的东西，必须显式收集，并且要有机制在发布前验证。


## 单文件和无控制台窗口

发布的是一个 exe，别的什么都没有。

PyInstaller 原来是 one-folder（`dist/名字/名字.exe` + `_internal/`），改成 one-file（`EXE` 里直接带 `a.binaries` 和 `a.datas`，去掉 `COLLECT`）。代价是每次启动都要把包解到临时目录，启动慢一点，而且要有可写的临时目录。

`console=False` 之后程序没有自己的控制台窗口，双击不会闪黑框。但这样一来命令行就没地方输出了。解法是 `AttachConsole(ATTACH_PARENT_PROCESS)`：程序启动时问父进程要控制台。

- 从 cmd / PowerShell 里跑 → 父进程有控制台 → 接上 → 输出正常
- 从资源管理器双击 → 父进程是 explorer，没有控制台 → 接不上 → 什么都不发生，这正是想要的
- 输出被重定向到文件时（`sys.stdout` 不为 None）→ 不接，保留重定向

注意 `sys.stdout is None` 才是「没有控制台」的判据。GUI 子系统的程序在 PowerShell 里用 `&` 启动，PowerShell 既不等它也捕获不到它的输出。CI 里改用 `Start-Process -Wait -RedirectStandardOutput`。

失败提示：没有控制台窗口，错误就没人看得见。所以窗口打不开时弹 `MessageBoxW`，里面写清楚原因和日志文件的路径。agent 跑在用户会话里，有桌面，也弹。daemon 在 session 0，弹不出来，只能写日志。

one-file 下 `__file__` 指向解包目录，`gui/app.py` 里加了 `sys._MEIPASS` 的兜底。


## 状态纠偏

macOS 原版在 `SleepController.swift` 里会检查实际的 `disablesleep`，发现被外部改了立刻写回去。Windows 版对电源计划做同样的事：

daemon 每个 tick（5 秒）都**重新读一次实际的计划**，和期望值比较，不一致就立刻 `PowerSetActiveScheme` 写回。不缓存上次的结果——缓存了就发现不了别人改过。

连续 3 次切换失败才算「有别的程序在抢」，这时给出提示。成功的切换会把失败计数和提示一起清掉。

实测（真机，SSH 到 `DESKTOP-9ARGO8C`）：

| 步骤 | 结果 |
| --- | --- |
| 报告空闲 10 秒 | 计划 = Bitsum Highest Performance |
| 报告空闲 300 秒（阈值 60 秒） | 计划 = 节能 `a1841308-3541-4fab-bc81-f71556f20b4a` |
| 外部手动改成高性能 | daemon 5 秒内改回节能 |
| 回到活跃 | 计划 = Bitsum Highest Performance |

## 测试

```
pytest -q                    # 单元 + 集成（含真机 Windows 测试，跳过）
pytest -q -m windows ...     # 需要真 Windows
```

**变异测试已移出测试流程（2026-11-26）。** 原来这里有一份变异测试脚本，
把实现改坏看测试会不会红，已经连同 CI 里「Mutation tests」那一步一起删掉了。
理由见本文件末尾「变异测试移出测试流程」。现有 pytest 测试全部保留。

## 踩过的坑

**`winreg.EnumKey` 的返回类型在 Python 3.13 变了。** 3.11/3.12 返回字符串，3.13 返回 `(name, class)` 元组。两种都要接。

**Session 0 里 `GetLastInputInfo` 没有意义。** 会返回几万秒的假空闲值。AnyDesk 之类的远控还会注入模拟输入，让系统看起来一直很忙——这跟 session 无关，是输入注入本身。

**`idle_cpu_percent` 用 `or` 兜默认值会吞掉 0。** 用户写 0 的意思是「CPU 必须完全空闲」，`0.0 or 15.0` 会静默变成 15。现在用显式的 `_number()` 读，只有缺 key 或不是数字才回退。

**Windows 没有 `tail`、`base64`、`timeout`。** 远端脚本统一用 `python -c` 跑，长内容走 tar 管道或 scp。

**SSH 并发会撞认证限流。** 走 `ControlMaster` 的 socket 复用一条连接；scp 也要带 `-o ControlPath=...`。

**传大文件不要走 base64 + 命令行。** 命令行长度上限会把文件截断成 0 字节，而且**不报错**——远端 `certutil` 才报 `ERROR_FILE_INVALID`。长内容用 tar 管道。

## 签名

用的证书是 `Skyc8266.crt`（带 Code Signing EKU，ECC P-384，有效期到 2029-01-12），由 ServBay User CA 签发。

几件实测出来的事：

- **ECC 在 Authenticode 上是可行的。** 以前以为 Windows 只认 RSA 的代码签名证书，实测 `signtool sign` + `signtool verify /pa` 都通过。Windows 10 1809 之后支持 ECC。
- **`certutil -user -addstore Root` 装不进去**，报 `ERROR_NOT_SUPPORTED`。装到 `LocalMachine\Root` 可以（需要管理员）。装根证书时优先用 `Import-Certificate -CertStoreLocation Cert:\LocalMachine\Root`。
- **没有根证书时 `verify /pa` 报 `0x800B010A`**（`CERT_E_UNTRUSTEDROOT`）。这就是「未知发布者」的来源。装了根证书就通过。
- **时间戳要用 `/tr http://timestamp.digicert.com /td SHA256`**，DigiCert 的 RFC 3161 时间戳响应器接受 ECC 证书链。

CI 里的做法：证书以 base64 的 PKCS#12 存在 repository secrets 里，签名前把 `certificates/` 里的根证书装进 runner 的信任库，签完 `verify /pa` 验一遍，然后把 PFX 文件删掉。私钥不进仓库、不进产物。


## 电源计划的内容也能改

用户要「自定义电源计划」，指的是改一个计划**里面**的东西——多久关显示、多久睡觉、处理器最低降到多少——而不只是换一个计划。

这些设置存在注册表里，但**不能直接改注册表**：方案树里只存了跟默认值不同的项，而且改了不生效。正确做法是用 `powrprof.dll` 的正式 API：

| 干什么 | 调用 |
| --- | --- |
| 读设置的值 | `PowerReadACValueIndex` |
| 读设置的默认值 | `PowerReadACDefaultIndex` |
| 写设置的值 | `PowerWriteACValueIndex` |
| 复制一个计划 | `PowerDuplicateScheme` |
| 给计划起名字 | `PowerWriteFriendlyName` |
| 删掉一个计划 | `PowerDeleteScheme` |

**写需要管理员权限**，因为设置在 `HKEY_LOCAL_MACHINE` 下面。所以写入走 daemon（跑在 SYSTEM 下），GUI 通过 socket 让它做。这跟锁屏必须由 agent 做是同一个道理：**没有权限的那一半，交给有的那一半**。

### 三个坑

**`RootPowerKey` 必须传 NULL。** 文档说它是「保留给以后用，必须是 NULL」。传 `HKEY_LOCAL_MACHINE` 居然也能工作——这是最容易让人放松警惕的一种「能用」，因为它不报错，只是恰好没出问题。

**`PowerDuplicateScheme` 的第三个参数是 `GUID**`，不是 `GUID*`。** 传 `GUID*` 会把源 GUID 当成目标 GUID 的地址，函数把源的内容当成指针去解引用，拿到一堆乱码当新 GUID。正确写法是传一个初始为 NULL 的 `POINTER(GUID)`，函数自己分配内存，返回时用 `LocalFree` 释放——**这段内存属于调用方，不释放就是泄漏**。

**`PowerWriteFriendlyName` 有六个参数，不是四个。** 少了 `SubGroupOfPowerSettingsGuid` 和 `PowerSettingGuid`，再少一个 `BufferSize`。而且 `Buffer` 要的是 `UCHAR*`，得用 `ctypes.cast` 把 unicode buffer 转过去，直接 `byref` 传的是缓冲区本身的地址，不是内容。

### 设置项的 GUID 是查出来的，不是记出来的

我一开始凭印象写了几个 GUID，**全是错的**：

| 我写的 | 实际 |
| --- | --- |
| `501a4d13-...` 当视频组 | 那是 PCI Express 组，视频组是 `7516b95f-...` |
| `3a0dfd23-...` 当「关闭显示」 | 那是别的系统的 GUID，真正的关闭显示是 `3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e` |
| `0012a47e-...` 当磁盘组 | 磁盘组是 `0012ee47-...` |

错的 GUID 不会报错——`PowerReadACValueIndex` 返回一个非零的错误码，`read_setting` 于是退回去读默认值，默认值也读不到，最后这一项就**悄悄消失**了。界面上少一行，程序不报错。

正确的做法是在目标机器上用 `powercfg /query SCHEME_CURRENT <子组>` 读一次，把「电源设置 GUID → 名字 → 当前值」抄下来，写进代码里的固定表。**`powercfg` 只在开发时用一次，产品代码里一行都不碰。**

一个计划里读不到的设置项会被跳过（`read_plan_settings` 只返回读得到的），所以「少了一项」比「多了一项」更隐蔽。

### 复制出来的计划默认继承源计划的名字

`PowerDuplicateScheme` 复制完，副本的 `FriendlyName` 是源计划的名字。必须紧接着调 `PowerWriteFriendlyName` 改名，否则界面上会出现两个一模一样的名字。

## 时间单位：配置里是秒，界面上是分钟

内部统一用秒（`GetLastInputInfo` 出来的就是秒，规则引擎也是秒），界面上用分钟，因为「600 秒」没人愿意填，「10 分钟」才有人填。

规则里的值另外放宽了一点：`10m`、`2h`、`1d`、`10分钟`、`2小时` 都认。解析在 `rules.parse_duration()`，**CPU 阈值不走这个函数**——百分比不是时长，`15m` 应该是无效的而不是 900。这条有专门的测试守着。

## 液态玻璃

界面换成液态玻璃，按 apple-design 的材质规范做的：

- 半透明层 + `backdrop-filter: blur()` + `saturate(180%)`
- 每层上面一条亮边（`--glass-edge`），模拟光打在材料边缘
- 大面板用更强的模糊和更重的阴影，小控件用轻的
- **浅色半透明不叠在浅色半透明上**——叠了就没法读了
- 背景是三个模糊的色块（`.aurora`），玻璃背后有东西，才看得出是玻璃
- `prefers-reduced-transparency` 时全部退回不透明
- `prefers-reduced-motion` 时动画换成淡入

## 0.6.0 · 界面换成 Tkinter，功能对齐 macOS 版

### 为什么换掉 pywebview

窗口只是看状态、改设置、点几个按钮，却要带一个 WebView2 运行时、一个 .NET 桥（`pythonnet`）、`clr` 和三个前端文件。代价：

- 包变大，启动要等 WebView2 初始化；
- 目标机器上 WebView2 缺失或用户数据目录不可写时直接报 `0x80070578`，窗口打不开；
- 前端逻辑只能靠 node 沙箱测，测的是一份抄出来的实现。

Tkinter 是每个 Windows Python 都带的，不需要额外运行时，PyInstaller 有官方 hook 收 Tcl/Tk。代价是界面没有毛玻璃、没有圆角，只能靠配色和留白做出质感。这个取舍值得。

**本机（macOS）验证不了窗口**：ServBay 的 3.13 和 homebrew 的 3.13/3.14 都没编 `_tkinter`，界面只能在 Windows 机器上跑。测试里凡是需要 Tk 的都 `importorskip`，Windows runner 上一定跑（`test_ui_smoke.py` 逐页构建一次）。

### 对齐的是哪几页

macOS 版侧边栏的结构是分组 + 工具箱。工具箱不做（用户明确不要），其余按「睡眠管理在 Windows 上就是电源计划和防睡眠」这条线落地：

| macOS | Windows 版 | 说明 |
| --- | --- | --- |
| 总览 | 总览 | 计划、保持清醒、空闲、服务状态、最近提醒、计划变更 |
| 完全控制（pmset/特权助手） | 完全控制 | 后台服务已是 SYSTEM，不需要单独的助手 |
| 电源设置 | 电源设置 | 计划内容编辑走 powrprof，写操作交给 daemon |
| 定时与唤醒 | 定时与唤醒 | 倒计时睡眠 + 计划任务唤醒（`WakeToRun`） |
| 自动化 | 自动化 | 规则模型一致（条件 + 动作 + 优先级） |
| 服务器模式 | 服务器模式 | 一样 |
| 系统监控 | 系统监控 | psutil 采样，daemon 里跑 |
| 温度监控 | 温度 | 只能读到显卡；CPU 温度在厂商驱动后面，读不到就明说 |
| 风扇控制 | 不做 | Windows 没有通用风扇接口 |
| 告警规则 | 告警规则 | 模型一致，动作只有「提醒」（macOS 也不杀进程） |
| 未响应应用 | 未响应应用 | `IsHungAppWindow`，agent 里扫 |
| 外部活动 | 外部活动 | 只能看出「不是本程序改的」，看不出是谁改的 |
| 快速退出 | 快速退出 | `RegisterHotKey` + psutil 进程树 |
| 更新 / 卸载 | 更新 / 卸载 | 复用原有实现 |
| 音频控制、工具箱 | 不做 | 不在侧边栏，属于工具箱范畴 |

### 几个实现上的决定

**告警必须从 agent 弹。** daemon 在 session 0，`MessageBoxW` 那里弹不出来。daemon 把要报的话挂在 `StateServer.pending_notes`，agent 每次 report 顺手取三条，开线程弹一个框；同一个框 45 秒内不重复，防止告警风暴把会话糊住。

**唤醒任务用 XML 注册。** `schtasks /SC ONCE` 没法说「唤醒计算机」。XML 里的 `<WakeToRun>true</WakeToRun>` 才是这个开关，周重复用 `<CalendarTrigger><ScheduleByWeek>`。任务以 SYSTEM 注册，动作是 `winsleep wake`（只写一行日志）。

**监控只在需要时采样。** 没有内置阈值、也没有任何告警规则时整个采样跳过，不白耗 CPU。显卡/温度只有规则里出现这两个指标才去问驱动。

**外部活动只能记「被改了」。** Windows 没有文档化的接口问「是谁设的电源计划」。daemon 每 tick 读一次当前计划，发现不是自己上次设的那个就记一行 `from → to`，来源写「外部程序」。写上具体是谁就是编的。

**快速退出不碰系统进程。** `quickquit.CRITICAL` 里是 explorer、svchost 这些，加上本程序自己的进程号，显式排除；子进程用 psutil 的树走完再杀。

## 0.6.4 · 台式机的功耗，以及不许闪黑框

### 功耗：Windows 自己就在读 RAPL

之前写「整机功耗只有电池放电速率一个来源」，这个结论对笔记本成立，对台式机是漏的。
Windows 有 Power Meter 这套计数器，通过 PDH 暴露出来：

*   `Energy Meter` —— 每个 RAPL 域一条。`RAPL_Package0_PKG` 是 CPU 封装，
    `..._DRAM` 是内存，`..._PP0` 是核心、`..._PP1` 是核显。
*   `Power Meter` —— 有 EMI 的机器上按设备报功率。

那台台式机上实测：CPU 封装 9.8~11.5 W、内存 0.4~0.6 W，五秒一变，不用管理员权限。
显卡的功耗不在这两个计数器里，要问驱动（`nvidia-smi --query-gpu=power.draw`，
那台机器上 17.8 W，上限 170 W）。

所以现在分三层，能拿到哪层用哪层：

| 层 | 来源 | 覆盖 |
| --- | --- | --- |
| 整机 | 电池放电速率 / Power Meter | 笔记本（放电时）、有 EMI 的机器 |
| 部件 | RAPL（CPU、内存）＋ 驱动（显卡） | 台式机也能读 |
| 都没有 | 写读不到，说明为什么 | 没有计数器也没有电池的老机器 |

部件加起来不等于整机：主板、硬盘、风扇没有传感器。界面上写「已知部件合计」，
小字说明哪些不算在内。这是准确性问题，不是措辞问题。

**不要为这件事起 PowerShell。** 计数器用 `pdh.dll` 直接问：一次调用几毫秒，
起进程要 0.6~1 秒。采样五秒一次，用进程去读同一个计数器是拿十倍的代价换一样的数字。
WMI 那一路（电池、ACPI 热区）保留 PowerShell，因为 COM 手写太长，而且那是 30 秒一次。

### 起进程只留一个出口

用户的原话：「DSFW 执行任何命令脚本都不该弹出黑框框（cmd.exe），不然 DSFW 就会
骚扰到用户」。这不是偏好，是功能的一部分：他正用远程桌面看着这台机器。

会话 0 的 daemon 起进程不会有窗口（没有桌面），**会话 1 的窗口进程会**。`reg`、
`sc`、`schtasks`、`nvidia-smi`、`powershell` 全是控制台程序，不带
`CREATE_NO_WINDOW` 就闪一下。遥测页那四个调用（`reg add`、`reg delete`、`sc`、
`schtasks /change`）一直是漏的——那个页面一按就闪四下。

现在所有子进程走 `core/proc.py` 一个出口，`tests/test_no_console_window.py` 扫源码：
谁直接调 `subprocess.run` / `Popen` / `call` 而调用参数里没有 `creationflags`，
测试就红，报错带上 `文件:行号`。白名单只有两处：`core/proc.py` 自己（它就是转接层）、
`ui/pages/maintenance.py`（只在非 Windows 上用 `xdg-open`）。

### `winsleep power` 是这一栏的自证

界面上的功耗是后台算出来的，用户看不到它读的是什么。加一个命令：

```
deepSleepForWindows.exe power          # 一句话：现在多少瓦，读的是哪几处
deepSleepForWindows.exe power --json   # 原始读数，排障用
```

它走的是同一个 `monitor.sample()`，所以命令里读到什么，页面上就是什么。以后有人
问「为什么功耗是空的」，让他跑这一条，答案就在输出里。


## 0.6.3 · 功耗、温度，以及把监控和告警拆开

### 功耗只有一个来源

Windows 没有报「整机现在用多少瓦」的官方接口。唯一的数字是电池的放电速率
（WMI `BatteryStatus.DischargeRate`，单位毫瓦），换算成瓦。

- 笔记本放电时能读；接电源时这个值是 0，Windows 也不报充电时的整机消耗，界面上写
  「接着电源，Windows 不报消耗功率」。
- 台式机没有电池，读不到就写「这台机器没有电池，Windows 不提供整机功耗」。
- 没有从 CPU 占用猜功率这种分支。猜出来的数字比空着更糟。

### 温度：多试一条，读不到就明说

除了 NVIDIA 驱动报的显卡温度，还读主板的 ACPI 热区
（`MSAcpi_ThermalZoneTemperature`，单位是十分之一开尔文）。那台 Windows 机器上实测有一条
`ACPI\ThermalZone\TZ00_0 = 27.9 °C`，和显卡的 48 °C 并排显示。

- 热区名各机型不一样，有的要管理员权限，有的根本没有；没有就不显示，不占位。
- 落在 -40~150 °C 之外的值当传感器没接好，丢掉。
- CPU 核心温度仍然不做：多数机器上只能靠厂商驱动或第三方内核驱动，本程序不装驱动。

### 为什么这里要起一个 PowerShell

取 WMI 本来要 COM：`IWbemLocator`、`IWbemServices`、一串变体类型，用 ctypes 手写是几百行，
错一个偏移量就静默拿到空值。系统自带的 PowerShell 已经把这层包好了，让它输出 `ConvertTo-Json`：
属性名是固定的，不随系统语言变，解析的是结构不是文本 —— 这跟解析 `powercfg /list` 那种本地化
输出不是一回事。

一次调用把电池和热区一起取回来，结果缓存 30 秒。采样是每 5 秒一次，但起进程的代价比读计数器
大得多，而功耗和主板温度本来也不会五秒一变。

### 监控和告警拆成两个开关

原来「开启监控」其实是「开启内置阈值告警」，于是打开监控等于开始收提醒，两条线搅在一起。

现在：

| 开关 | 管什么 | 关了会怎样 |
| --- | --- | --- |
| `monitor_enabled` | 每 5 秒采一次样，页面上有数字 | 一次也不采，监控页写「监控没有打开」 |
| `alerts_enabled` | 规则和内置阈值要不要响 | 采样照做，一条提醒也不发 |

告警开关在监控关着时不可用，下面写明原因；打开监控不会自动打开告警。内置阈值那几个输入框
从监控页搬到了告警页 —— 它们本来就是告警的阈值。

## 0.6.1 / 0.6.2 · 升级之后坏掉的那几处

### 设置写不进去：「拒绝访问」

`%ProgramData%\DeepSleepForWindows\config.json` 是 daemon（SYSTEM）建的，它的 DACL 只给了
SYSTEM 和 Administrators。窗口是普通权限（设计如此：窗口不需要管理员），于是
`os.replace` 换不了这个文件：`PermissionError: [WinError 5]`。界面上是「设置好了过一会跳回
原设置」，日志里是 `the settings could not be written`。

两条路一起走：

- daemon 加一个 `save_config` 消息。窗口直接写失败时，把整份配置交给 daemon 写 —— 同一份
  文件、同一个有权力的身份，用户不必自己去改权限。
- daemon 启动时用 `icacls /grant *S-1-5-32-545:(OI)(CI)M` 把程序目录交给 Users 组「修改」。
  目录里只有设置和日志，没有口令一类的东西，本机用户本来就读得到。

**`_is_writable` 的判据是错的。** 它用「新建一个探针文件」来判断能不能写，而新建和替换是
两回事：目录里 Users 有「写数据」的权限，能新建；替换一个 SYSTEM 建的旧文件要的是
`DELETE` 权限，那没有。这个假阳性让路径选择在权限不对的时候仍然选了 ProgramData。

### 遥测一个注册表值都没写进去

`reg add` 的类型要的是 `REG_DWORD`，表里写的是 `dword`，代码把它 `.upper()` 成了 `DWORD`。
28 个值全部回「错误: 无效语法」，而返回只写「registry: 0 keys set」，看着像权限不够。
`telemetry.reg_type_name` 做映射，`dword → REG_DWORD`、`string → REG_SZ`。

### 遥测页显示「状态不完整」

界面读的是 `status["disabled"]`，而 `telemetry_status()` 返回的是 `registry / services /
hosts_blocked / tasks_*` 四组，从来没有这个字段，所以永远走「不完整」那一支，整份状态被
原样打成一行。现在核心补了 `summary`（四项各多少）和 `disabled`，界面逐项显示。

### 后台服务跑的还是旧版本

换掉程序文件不会换掉正在跑的进程。升级之后 daemon 还是升级前的那一份，新加的页面问它要
监控、告警、唤醒，它没有，于是那些页一片空白；日志里一个字都不会有，因为旧 daemon 根本
不知道有新消息。

- daemon 的 status 带上自己的版本号。
- 侧栏底部显示后台的版本，和窗口自己的不一致时写成「后台服务停在 0.6.0」，旁边就是
  「重启后台服务」。
- `install` 改成重启而不是启动：光启动不起来，端口还被旧进程占着。
- 命令行多了 `restart` 子命令。

### 更新流程把后台服务弄死了

「升级之后一堆功能不可用」的直接原因，三条错叠在一起。

1. 脚本在**普通权限**下跑。计划任务属于 SYSTEM：`schtasks /End` 能过，`/Run` 过不去，
   而两条命令的输出都被 `>nul 2>&1` 吞了。任务结束、没有重新启动，机器上就再也没有后台
   那一半。计划任务属性里「上次结果 = 15」（被终止）而「上次运行时间」停在几天前，正好
   说明 `/End` 成功过、`/Run` 从没成功过。
2. 它只换**用户点开的那一个文件**。任务跑的是 `%LOCALAPPDATA%\...\app\` 里那份副本，
   于是后台一直是旧的；下一次启动又会把这份旧副本覆盖回去，更新等于没做。
3. 它等**本进程**退出，可窗口不会自己退。脚本等满五分钟，然后去换一个正在运行的文件。

改法：

- 更新走提权的辅助进程（`update --pid <窗口 pid>`），脚本继承提权，任务操作才有效。
- 结果走文件（`update-intent.json`）：窗口版程序没有控制台，提权进程打印的东西窗口看不见。
- 脚本换掉**所有副本**：用户点开的那个，加上任务跑的那个。换之前先 `taskkill /F /IM`
  结束这个程序的进程 —— 只在打包版做，源码运行时进程名是 python.exe，杀它会把整台机器的
  Python 一起带走。
- `/Run` 的退出码要检查，起不来就写失败结果，由重新打开的窗口读出来告诉用户。
- 换完把窗口重新打开（`start "" "%TARGET%"`）。
- 窗口拿到「已安排更新」之后自己退出，脚本才等得到它。

还有一处：`run_forever` 的主循环不接异常。这个程序是窗口版、没有控制台，一个没接住的
异常就是进程消失、日志里一个字都没有。现在每一轮包在 `_run_once` 里，出错记一行、下一轮
接着来；退出时也会写一行 `the daemon is stopping`，所以「自己退出」和「被杀掉」以后分得开。

### 200% 缩放

窗口默认是 DPI 不感知的：Windows 把整块画面按位图放大再拉，200% 的屏幕上字就发虚——远程
桌面到一台 retina 屏幕的机器上最明显，看着像「分辨率不够」。

- 建 Tk 之前声明 `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)`，拿不到就退到
  `SetProcessDpiAwareness(2)`、再退到 `SetProcessDPIAware()`。声明只能做一次，所以要在
  `tk.Tk()` 之前。
- 声明之后 Tk 给的是真实物理像素：字体按点算会自己变大，写死的像素不会。所以
  `ui/scale.py` 记下倍数，`theme.px()` 把画布大小、内边距、换行宽度一起乘上；间距表在
  `init_scale` 里原地换算，只能调一次。
- 窗口尺寸按可用屏幕夹一下：200% 下 2560×1440 只有 1280×720 的有效区域，写死的
  1160×800 会有一截跑到屏幕外面。
- 换算单独放在 `ui/scale.py`，是因为它不需要 Tk，这样算法在任何机器上都能测。

### 任务栏上的羽毛图标

Tk 自己不设窗口图标，任务栏按钮就是那只羽毛。窗口现在用 `iconbitmap(default=...)`（连之后
弹出的 Toplevel 一起）和 `iconphoto`，并给进程设了 `AppUserModelID`，任务栏按这个身份分组、
用 exe 里编译进去的图标。

## 没做的部分

- **没有做工具箱。** 用户明确说不要。
- **风扇控制不做。** Windows 上没有通用接口。
- **CPU 温度只能尽力。** 没有厂商驱动就读不到，界面上写「本机没有可读的温度传感器」。
- **计划任务安装仍用 `schtasks` / `taskkill`。** 数据获取全部走 API，任务本身的创建和删除还在用命令行——读取一律不解析命令行输出。


## 2026-11-26 · 变异测试移出测试流程

变异测试（把实现改坏看测试会不会红）已从测试流程里彻底移出：`scripts/mutation_test.py`
删掉，CI 里「Mutation tests」那一步和它上面的注释一起删掉，`.gitignore` 里
`.mutation-state.json` / `.mutation-journal.json` / `.mutation-lock` 三条也删掉
（那三个文件是变异跑的临时状态，脚本没了就不会再产生）。

### 为什么移出

**维护成本高。** 变异点按字面片段替换 —— 脚本里写死一段源码片段，改源码的人
改完实现还得回来同步更新脚本。源码一改，变异脚本就哑掉，报出来的是「变异点
没找到」，看着像测试坏了，其实是量具坏了。

**收益有限。** 变异测试证明的是「测试不是摆设」，不是「需求被覆盖」。前者已经
由普通测试兜住了，后者它证明不了 —— 它只在已有的断言里做对照，需求本身漏了
它一样绿。

**没有第一次靠它发现产品 bug。** 变异测试在 WinSleep 里发现过的都是「断言写
得太松」这类测试自身的问题，不是产品逻辑错。产品 bug 都是普通测试或真机
手动测发现的。

### 保留的部分

现有 pytest 测试全部保留，一行没动。`tests/test_tray.py` 里「终止条件不能来自
被测对象内部」那条教训跟变异测试无关，留着。