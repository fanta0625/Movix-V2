# Desktop Application Entry / Welcome v0.1

## 1. 文档状态与真实来源

- 状态：**Accepted；`REVIEW-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B = Accepted`；Windows-only 实现收口 `CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`**。
- 初始设计任务为 `DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001`；`REPAIR-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001A` 完成入口、argv、QApplication、event-loop、PPC 与跨平台边界返修；`REPAIR-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B` 完成零标签 Exit 与矩阵收口。
- Accepted 设计已由独立实施任务按本文边界接入；本次只收口文档状态，不修改 Python、Qt、打包脚本、测试或依赖。
- 当前实现状态：A-D 在当前 Windows 实现范围内均已完成并 Accepted；Application Entry 不再阻塞后续聚焦 Desktop 审核。该状态只覆盖当前 Windows 实现范围，不扩大为 Linux、跨平台、完整 Desktop UI、完整 Product 或完整无障碍完成。
- 直接 Product 锚点：`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md` 的 `NAV-001`、`NAV-002`；`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md` 的 `WP-SC-001`、`WP-SC-002`。
- 相关约束：`CKA-REQ-015`、`CKA-SC-002`、`PPC-REQ-007`、`PPC-REQ-033`、`PM-REQ-089`。本文只记录 Windows 当前实现范围的启动阶段和可观察边界，不宣称完整 `CKA-SC-001`、完整无障碍、任何性能基线、Preview 场景或完整 Product 场景已完成。
- 当前运行事实以 `movix.ui.qt.product_shell.WorkspaceWindow`、`Workspace`、`WorkspaceCommandRouter` 与现有 Qt 契约测试为准；本文不覆盖当前 Workspace Contract。
- 受限 Debug 设计状态：`REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`，接受 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、`DESIGN-RDI-DEBUG-EXISTING-TERMINAL-ONLY-REOPEN-001A3` 与 `REPAIR-DESIGN-RDI-DEBUG-CROSS-PLATFORM-TARGET-001A5`；`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式接受 A7 的运行中终端失效强退策略，A6 其余 Accepted 决定保持不变。该设计只登记设计；固定两跳 Debug launcher 实现已由 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 接受，lifecycle/fatal-only Diagnostics foundation 已由 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 接受；本段不宣称完整 Debug、Diagnostics、Product 或发布完成。它保留对 001A2 的 `FreeConsole`、`AllocConsole`、新建 Debug 控制台、三阶段流程和运行中失效处理的 REOPEN，并只覆盖 launcher argv、Qt-free bootstrap 和 Debug terminal effect 边界，不重开 Workspace、Window、Router 或 event loop。
- Local Diagnostics 实现边界复审状态：`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted`；正式接受 C1 Frontier 1/2 与 C2 Frontier 3，C1/C2 的 `DECIDED` 文字继续作为历史记录。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已接受固定两跳正式入口，`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 已接受 lifecycle/fatal-only runtime、redaction、file/terminal sink 和唯一 Qt fatal bridge；当前受限 Local Diagnostics view、Copy Summary、Open Log Folder 已由 001F7 接受，完整 Product 闭环和版本支持仍未完成，尚未发布。
- Windows Debug launcher discovery 修订：历史 `DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 保留；`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 正式接受固定两跳 Windows terminal discovery。该 REVIEW 只 `REOPEN` A6 的 Windows terminal discovery 与 Win32 permission 子集，A8 保持不变，并 `SUPERSEDE` `AttachConsole(ATTACH_PARENT_PROCESS)` 直接父进程路线；`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已验证 `IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-PARENT-CHAIN-001D7` 的固定两跳正式入口和两项人工 smoke。该实现接受不代表完整 Debug、Diagnostics 或 Product 完成；native launcher 与 Linux Debug 继续 `DEFERRED`，本批不建立 ADR。
- 统一无界面命令修订：`UNIFIED-MOVIX-CONSOLE-ENTRY-2026-11-30 = Accepted` 把唯一 `movix` 的安装形状从 `[project.gui-scripts]` 改为 `[project.scripts]`，使桌面启动、CLI 子命令与本地 MCP 服务共用同一命令；它 `SUPERSEDE` 上述固定两跳 discovery、`AttachConsole(explicit PID)` 与 Win32 许可清单（`§3.4`、`§14.3` 顶部注记），并 `SUPERSEDE` 普通模式“无控制台语义”的表述为“快捷方式启动会显示随会话存在的控制台窗口”。终端等待、`--debug` 流复用与 fail-closed、运行中终端失效强退、唯一 composition root 与普通 `movix [PROJECT]` 语义不变。无界面 surface 的契约见 [Headless Automation](HEADLESS_AUTOMATION_CLI_MCP_V0_1.md)。

## 2. 目标与非目标

### 2.1 目标

本批设计第一代唯一 package-owned 桌面入口和真实 Welcome 生命周期：

1. 安装后的产品从 package-owned Qt 入口启动，而不是以 `examples/timeline_viewer.py` 作为唯一产品入口。
2. 冷启动没有标签时显示可见、可操作、可键盘访问的 Welcome，至少提供 New 和 Open。
3. 第一个 New/Open 只有在 Workspace 成功提交后才从 Welcome 进入 Editor；后续成功操作只新增或聚焦标签。
4. 取消、拒绝、pending、失败、stale 或迟到结果不创建 phantom tab、不替换已有标签、不错误切换页面。
5. 最后一个标签完成真实 terminal close 后回到 Welcome；Exit 成功进入应用终止时不得短暂闪回 Welcome。

### 2.2 非目标

本批不设计或实现 Recent、Recovery、Import、AI 首页、第二 Workspace、第二 Router、第二 command bus、第二 QMainWindow、`movix.app` 对 PySide6 的依赖、preflight、性能基线、Preview/Export cutover、安装器或跨平台分发细节。

Welcome 不创建 Project、不写 Project JSON、不拥有 publication/path reservation、不直接调用 Workspace owner 之外的 native dialog；它只投影 Workspace 状态并发出已有 command/lifecycle intent。

## 3. Owner、依赖与唯一入口决定

### 3.1 Owner 与依赖

| 能力 | 唯一 owner | 允许依赖 | 禁止事项 |
| --- | --- | --- | --- |
| argv、Debug profile 和 Debug terminal effect（A6/001D6R Accepted 设计） | `movix.application_entry:main`（Accepted 设计 owner；001D7 固定两跳正式入口实现已由 001D7R 定向接受） | Python 标准库；未来 Windows/Linux 共用同一 Debug 命令目标；当前只实现 Windows 固定两跳 discovery、显式 terminal PID attach 与标准流重绑；延迟委托 `movix.ui.qt.application` | 导入 Qt、创建 QApplication/Window/Workspace/Router/event loop；拥有 Project、错误、日志或生命周期真相 |
| application-level Local Diagnostics runtime、redaction 与 sink lifecycle（B2 `Accepted` 设计；001E1 `Accepted` 实现；001F7 当前产品面 `Accepted`） | `movix.app` application-global Diagnostics runtime | 标准库、已有 app/domain 纯值；001E1 已接受 runtime/redaction/file/terminal sink 与唯一 Qt fatal bridge，由唯一 Qt composition 注入既有 capability；由 bootstrap 提供一次性 Debug terminal capability | 拥有 Core/Media/Storage/Export 错误、Project/history/dirty/Recovery、Qt Widget 文本或 Win32 terminal effect；当前受限 View/Details/Copy/Open Folder 已接入，完整 Product 闭环仍未实现；不进入 API Map |
| QApplication、Window、Workspace、Router 和 event loop | `movix.ui.qt.application:main`（Accepted composition root） | PySide6、`WorkspaceWindow` | `movix.app` 依赖 PySide6；第二 composition root、第二 Window、第二 Workspace、第二 Router 或第二 event loop |
| Workspace/tab/page 真相 | `movix.app.Workspace` | Core、ProjectSession、标准库 | Qt widget 反向成为真相；第二 Workspace |
| New/Open/Close/Exit 语义 | `movix.app.WorkspaceCommandRouter` 与 Workspace lifecycle owner | `movix.app` 公共 API | Welcome 自己实现事务、dialog、publication 或第二 Router |
| Qt 壳与页面投影 | 已有 `movix.ui.qt.product_shell.WorkspaceWindow` | `movix.app` 公共 API、`movix.ui`、PySide6 | 新建竞争性 QMainWindow；复制命令状态 |
| Welcome 可见组件 | `movix.ui.qt` 私有 Qt 组件（拟议 `_welcome_page.py`） | Qt 与 WorkspaceWindow 的窄回调 | 公开 API、Project 创建、直接打开第二套 native dialog |

`movix.core`、`movix.editing`、`movix.program`、`movix.media` 和 `movix.app` 不引入 PySide6。`movix.ui.qt.application` 是 composition leaf；它可以创建并持有 Qt wrapper，但不拥有 Project 或 Workspace 业务状态。

### 3.2 唯一正式产品启动方式

第一代 Accepted 基线的 GUI script target 历史上为 `movix.ui.qt.application:main`，它仍是普通模式的 Qt composition owner。当前 `pyproject.toml` 已指向 `movix.application_entry:main`，bootstrap、Diagnostics runtime/redaction/file/terminal sink 和 Qt fatal bridge 已纳入本地 `v2`；001E1 已接受 lifecycle/fatal-only runtime/file/Qt composition，001F7 已接受当前受限 Diagnostics 产品面；完整 Product 闭环仍未实现，尚未发布。**统一安装入口修订（2026-11-30，见 §3.4）把唯一的 `movix` 命令改为 console script，并同时提供无界面 CLI/MCP 子命令**，当前配置形状为：

```toml
[project.scripts]
movix = "movix.application_entry:main"
```

`movix.application_entry:main(argv: Sequence[str] | None = None) -> int` 是当前 bootstrap 的入口形状，但它不是公共 API；它只解析 profile，按 §3.4 的分派表选择一次委托：桌面模式建立终端 effect 后延迟委托 `movix.ui.qt.application:main`，无界面命令延迟委托 `movix.cli.main`。后者仍是唯一 Qt composition root、QApplication/Window/Workspace/Router/event-loop owner，仍不从 `movix.ui.qt` package root 导出，不进入 `__all__`、Package API Map 或当前公共数量。安装入口仍只有一个 `movix` 命令，不另设第二个命令行、行为不同的 shell wrapper 或独立 `python -m` 管线。

`examples/timeline_viewer.py` 保留为开发/兼容薄委托，不删除；它最多把可选 PROJECT 参数转交同一个 `main` 或 owner-internal 的 `_run_application`，不得保留独立 QApplication、WorkspaceWindow、New/Open 或 event-loop 逻辑。

### 3.3 入口异常与返回码

Accepted 基线要求入口模块导入无副作用：不创建 QApplication、WorkspaceWindow、QTimer、native dialog 或 event loop。001D6R Accepted 设计进一步要求 `movix.application_entry` 本身只导入标准库，绝不能在 bootstrap 导入时触发现有 `movix.ui.qt.__init__` 的 PySide6 eager import；终端 effect 成功后才可延迟导入并委托 Qt composition root。普通模式的 PySide6 缺失仍是安装/运行环境错误，不映射为 Workspace 业务结果。

历史 Accepted 基线的 launcher 参数为 `movix [PROJECT]`，普通模式仍由现有 Qt composition 消费；第 14 节已 `SUPERSEDE` 其 Debug Contract 形状为 `movix [--debug] [PROJECT]`。当前 bootstrap 只消费可选 `--debug`，随后把同一 `[PROJECT]` 形状交给 `movix.ui.qt.application:main`，因此以下 PROJECT 语义不变：

- 无 PROJECT：创建 window 后显示零标签 Welcome，不创建 demo Project 或空 tab。
- PROJECT 存在：解析为 absolute `Path`，调用现有 `WorkspaceWindow.open_project(path)`。
- PROJECT 不存在：解析为 absolute `Path`，调用现有 `WorkspaceWindow.new_project(path)`，保持当前 example 的兼容语义。
- `movix -- PATH`：`--` 之后的 token 一律不是命令，`PATH` 按上面两条的既有语义打开或新建。
- 首 token（`--` 之前）属于 §3.4 的无界面命令名时，该次调用是无界面调用，不创建 QApplication；`--json`/`--version`/`--help` 同样属于无界面调用。
- initial New/Open 成功只在 Workspace 发布 tab 后进入 Editor；取消、pending、rejected、failed、stale 继续在 Welcome 显示结构化 feedback，不关闭应用、不创建 phantom tab、不把业务失败转为 process exit code。
- argv 解析错误在创建 QApplication 或 Window 前返回 `2`。
- `--exit-after-ms` 不属于正式 argv Contract；后继自动测试使用私有注入或 Qt fixture，不形成第二产品管线。

返回码固定为：

| 返回码 | 含义 | 副作用 |
| ---: | --- | --- |
| `0` | `application.exec()` 正常返回 | 只在 Workspace 已 `CLOSED`、terminal close effect 已 exactly-once 消费、真实窗口已关闭后返回 |
| `2` | argv/参数解析错误 | 不创建 QApplication 或 WorkspaceWindow |
| `3` | 检测到不允许由正式入口接管的既有 QApplication | 不创建 WorkspaceWindow，不嵌套 event loop；提示调用方使用测试/嵌入 seam |
| `1` | event loop 提前结束或检测到 program/invariant failure；无界面调用则是操作失败 | 不补做 lifecycle、不伪造正常关闭；可传播 failure 诊断 |
| `130` | 无界面调用被取消（`Ctrl+C` 或导出取消） | 不把取消伪装成成功，也不发布部分产物 |
| 其他异常 | 未知程序错误 | 未知程序错误由同一 composition-owned fatal bridge 接收并保持 unknown、统一 redaction、一次有界投递并唯一强退，不输出 raw traceback，也不伪装成业务 rejection |

普通 `movix` 的 PySide6 或 Qt 入口依赖缺失仍不属于 Workspace 业务结果，不承诺稳定返回码。第 14 节 Accepted 设计仅规定 Debug profile 在 Qt 导入前使用受限标准库终端 effect；该设计不重构 `movix.ui.qt.__init__`，不把入口移入 `movix.app`，不创建第二产品入口或第二 composition root，也不增加第三方 Windows 依赖。正式开发环境仍必须安装项目声明的 `desktop-preview` optional dependency。

### 3.4 统一无界面命令修订（2026-11-30，Accepted）

`movix` 必须同时是桌面启动、CLI 子命令和本地 MCP 服务的唯一命令；干净工程的详细 capability/CLI/MCP 契约见 [Headless Automation](HEADLESS_AUTOMATION_CLI_MCP_V0_1.md)。本条只记录受影响的启动结果：

1. **安装形状**：唯一 `movix` 从 `[project.gui-scripts]` 切换为 `[project.scripts]`。GUI-subsystem launcher 无法向启动终端输出或让 shell 等待，因此 CLI/MCP 在它之下不成立；这是同一命令的安装形状切换，不是第二命令或第二 composition root。
2. **终端等待（新用户结果）**：从 PowerShell/Windows Terminal 执行时 shell 等待进程结束，stdout/stderr 被继承；`movix --json` 因此可被脚本与管道消费。
3. **桌面快捷方式（成本与修订）**：console-subsystem launcher 由 Windows 为其继承或建立控制台窗口，因此从快捷方式/资源管理器启动桌面模式会显示一个随会话存在的控制台窗口，关闭它会结束 Movix。此前“普通模式无控制台语义”的表述被本条 `SUPERSEDE`。bootstrap 不调用任何控制台 API：不 attach、不 `FreeConsole`/`AllocConsole`、不隐藏窗口、不建立 HWND/窗口逻辑。
4. **Debug 终端（`SUPERSEDE` 固定两跳）**：`RDI-REQ-070`/`RDI-REQ-071` 的“有效 OS handles 重绑 → 固定两跳解析 → `AttachConsole(explicit PID)`”路线被 `SUPERSEDE WITH 继承的可写标准流` 取代；仅当启动终端已可写时才进入 Debug，否则在 Qt 前 fail-closed 返回 `1`。运行期间终端生命线失效的立即强退（`RDI-REQ-075`–`077`、A8）不变。`AttachConsole`、`CreateToolhelp32Snapshot`、`Process32*`、`OpenProcess`、`GetProcessTimes`、`GetStdHandle`、`SetStdHandle`、`GetConsoleMode` 均不再被调用，bootstrap 不使用 `ctypes`。
5. **单一分派点**：`movix.application_entry:main` 是唯一分派点；`_CLI_COMMANDS` 与 `movix.cli.main.COMMANDS` 由测试断言同源，普通 PROJECT 语义、唯一 QApplication/Window/Workspace/Router/event loop 与 Debug handoff 均不变。
6. **验证**：`tests/test_application_entry.py` 覆盖安装形状、分派、`--` 逃生、Debug 流复用/fail-closed 与“bootstrap 不调用控制台 API”；`tests/cli/` 覆盖无界面结果；桌面在 CLI 产物上的真实窗口体验仍按 §11.2 的人工/自动验收规则处理。

## 4. QApplication、WorkspaceWindow 与 event loop 生命周期

1. 正式冷启动由 `main` 在进入 composition 前检查 `QApplication.instance()`；不存在时创建唯一 `QApplication(argv)` Python wrapper，并在整个 `application.exec()` 返回前保持强引用。
2. `main` 创建一个 `WorkspaceWindow`，由入口持有强引用直至 event loop 返回；WorkspaceWindow 的 Close/Exit 语义必须先完成 Workspace terminal close。`application.exec()` 返回后不得等待、轮询、补做 lifecycle 或猜测 terminal；只允许读取已记录的 terminal/invariant outcome 并返回 event-loop 整数结果。
3. `WorkspaceWindow` 只创建一次、`show()` 一次并进入一次 event loop。它内部创建唯一 `Workspace`（除非测试显式注入既有 Workspace）和唯一 `WorkspaceCommandRouter`。
4. `QMainWindow.closeEvent` 与 File -> Exit 必须继续进入同一个 Workspace Exit transaction；Qt window 不直接清理 Project、tab 或 task。
5. 第一代正式入口不支持在已有 QApplication 中嵌套接管窗口或调用 `exec()`；检测到已有 instance 必须返回 `3`，不创建 WorkspaceWindow、不调用 `exec`、不嵌套 QEventLoop、不接管、不 quit、不释放既有 wrapper。offscreen/embedded 测试使用 session-owned QApplication fixture，直接构造 WorkspaceWindow，不通过正式 `main`。
6. 关闭顺序固定为：Workspace 提交 `CLOSED` → terminal close effect exactly-once → WorkspaceWindow 真实关闭 → 最后窗口关闭使 event loop 退出 → `main` 返回 `application.exec()` 整数结果。`QApplication.quit()` 不得绕过 Workspace Exit；窗口隐藏、空 QTabWidget 或 Python 对象析构都不能证明 terminal。
7. Workspace 的业务 rejection、New/Open failure 或取消不能自行调用 quit，也不能改变 process return code。若 event loop 在 Workspace `CLOSED` 和 terminal effect 前意外结束，只分类为 program/invariant failure，不现场补做生命周期、不伪造正常返回。
8. `ACTIVE + tabs == ()` 的 Welcome 仍可通过 File/Exit、Exit shortcut 或 QMainWindow `closeEvent` 发起同一 Workspace Exit transaction。该路径只有两个结果域：admission 前 typed rejection 保持 ACTIVE Welcome；admission 成功直接提交 CLOSED 并进入 terminal effect 顺序。不创建 Project/tab、不切 Editor；`EXIT_PREPARING` / `EXITING` / `CLOSED` 不投影普通 Welcome。

受限 Debug bootstrap 只能在上述 Qt 生命周期建立前完成 argv 和终端 effect；成功后必须逐字委托同一个 `movix.ui.qt.application:main`，不得改变任何 Workspace/Window/Router/event-loop 语义。

## 5. Welcome / Editor 页面状态机

### 5.1 唯一状态投影

页面模型不是第二业务状态机，只是一次 `Workspace.observe()` 的派生投影：

| Workspace observation | 页面 | Editor tab host |
| --- | --- | --- |
| `ACTIVE` 且 `tabs == ()` 且 `current_tab_id is None` | Welcome | 隐藏或不可见；不得以空 QTabWidget 冒充 Editor |
| `ACTIVE` 且 `tabs` 非空且有唯一 current | Editor | 显示真实已发布标签并投影 current |
| New/Open staged、operation pending、tab `CLOSING` | 保持开始前页面 | 保持开始前已发布标签集合；staged 不进入 tab host |
| `EXIT_PREPARING` / `EXITING` / `CLOSED` | 不显示 Welcome | 不创建新页面；terminal effect 后关闭窗口 |

只有 Workspace 的已发布标签集合决定页面；QTabWidget 数量、current index、widget visibility 只能被同步，不能驱动 Workspace 或反推 Project。

### 5.2 页面切换规则

- 第一个 New/Open 的成功提交结果被 Workspace 接受后，`_sync_from_workspace()` 创建唯一新 tab、同步 QTabWidget，再显示 Editor 并选中该 tab。
- New/Open 的取消、`DIALOG_CANCELLED`、`PENDING`、`REJECTED`、owner error、operation error、command/continuation rejection 或 stale 均保持原页面、原 tab 集合和原 current。
- 后续成功 New/Open：已有 Editor 保持显示；新 Project 成功发布则新增并选中，重复 canonical path 则只聚焦已有 tab。
- 普通标签 close 只有 terminal remove 后才从 tab host 移除；若仍有标签，Editor 继续显示并按 Workspace current 投影。
- 最后标签只有在其 close transaction 完成 session/runtime/children terminal、ledger 消费和 path claim release 后，Workspace 才变成零标签；此时显示 Welcome。
- Exit 的整个事务和 terminal close 期间禁止 Welcome 投影；stale/迟到回调不得创建、复活或重新聚焦已关闭 tab。

## 6. Welcome 第一代最小产品内容

Welcome 第一代只显示：

- 产品名 `Movix`；
- 一句说明“创建新工程或打开已有工程”；
- 主动作 `New Project`；
- 次动作 `Open Project`；
- 非持久的、由当前操作结果驱动的轻量 feedback 区（错误/取消不作为工程状态保存）。

不显示 Recent、Recovery、Import、AI、演示 Project、虚假 editor content 或未实现能力的永久 disabled 控件。

New/Open 按钮必须调用 `WorkspaceWindow.new_project()` / `WorkspaceWindow.open_project()`；这两个入口继续使用已有 WorkspaceCommandRouter pending/continuation 路径。按钮不得调用 `Workspace.new_project()` 以外的自建路径，也不得自己实例化 `QFileDialog`、Program Settings dialog 或 publication adapter。

推荐固定交互属性：

| 控件 | accessible name | 初始/返回焦点 | Tab 顺序 |
| --- | --- | --- | --- |
| Welcome container | `Movix Welcome` | Welcome 首次出现时 New | 1 |
| New | `New Project` | 冷启动和回 Welcome 的默认焦点 | 2 |
| Open | `Open Project` | New 后按 Tab 可达 | 3 |
| feedback（若可聚焦） | `Welcome feedback` | 仅发生错误时按语义需要，不抢回主要焦点 | 4 |

实现应使用可访问的按钮文本和 `accessibleName`，支持 Enter/Space 触发，且 Tab/Shift+Tab 循环顺序稳定。产品实际存在的 Product Menu、既有快捷键和 Welcome 按钮中的 New/Open 必须使用同一 `CommandId`、同一 enabled/reason 投影和同一 WorkspaceWindow 方法；不要求或恢复 Main global toolbar，不为不存在的入口表面补造第二 QAction。键盘触发与按钮触发不得有不同事务语义。当前 Windows 实现的人工矩阵已通过 `CKA-REQ-015` 入口证据；本文不宣称完整 `CKA-SC-001` 或完整无障碍产品完成。

主题颜色、字体和 spacing 只复用现有 semantic theme owner；本批不建立平行 theme、icon 或视觉 token owner。

## 7. New / Open / Close / Exit 委托边界

| 用户动作 | Qt composition 责任 | Workspace/Router 责任 | 成功提交点 |
| --- | --- | --- | --- |
| Welcome New | 收集 exact target、已有 New dialog 结果，调用 `WorkspaceWindow.new_project` | fresh gate、reservation、ProjectSession、atomic publication、tab commit | Project publication 成功且 tab 成为 published |
| Welcome Open | 收集 exact source，调用 `WorkspaceWindow.open_project` | canonical identity、schema/migration、load、tab commit 或 existing focus | load/migration 成功且 tab published，或 existing tab focus committed |
| Editor New/Open | 同上；不复制 Welcome 路径 | 同一 Router/Workspace 语义，已有 tabs 保持不变 | 同上 |
| Close tab | 转发已有 close request/decision，保持 event loop 响应 | exact target close、dirty/task decision、teardown、terminal remove | tab terminal remove |
| Exit / closeEvent | 发起同一 `request_exit()`，执行 effect 后关闭窗口 | aggregate dirty/task/lifecycle Exit、terminal capabilities、global lease release | Workspace CLOSED 且 terminal close effect consumed |

Qt 只能把纯值 payload、decision 和 continuation 原样提交给 Router；不能保存第二份 token registry、猜测 revision、重定向 origin 或用 QTabWidget 状态覆盖 Workspace snapshot。

## 8. 完整状态矩阵

矩阵固定为 8 列：输入状态、owner、允许副作用、页面/标签、焦点、event loop/退出、必须保持的不变量。每行列数必须一致；“无副作用”不排除合法 Qt 投影更新，但不改变 Workspace published tabs/current/Project/path claim。

| # | 输入状态 / 触发 | owner | 允许的副作用 | 页面 / 标签结果 | 焦点结果 | event loop / 退出 | 必须保持的不变量 |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 1 | 冷启动无 PROJECT | application + WorkspaceWindow | 创建唯一 QApplication、window、show；无 Project | Welcome，零 tab | New | 进入一次 event loop | 不创建 demo 或空 tab |
| 2 | initial PROJECT existing，Open 成功 | application -> WorkspaceWindow -> Router | exact Open、load、publish 一个 tab | Editor，目标 tab current | 目标 Editor tab | 继续 | 只在 Workspace commit 后切页 |
| 3 | initial PROJECT missing，New 成功 | application -> WorkspaceWindow -> Router | exact New、publication、publish 一个 tab | Editor，目标 tab current | 目标 Editor tab | 继续 | 不自行创建 Project 或写 JSON |
| 4 | initial PROJECT cancelled | WorkspaceWindow -> Router continuation | 消费 dialog token，释放 staged state | Welcome，零 tab | New/Open 恢复焦点 | 继续 | 不关应用、不创建 phantom tab |
| 5 | initial PROJECT rejected/failed/stale | Workspace/Router/ProjectSession | 释放未提交 candidate，结构化 feedback | Welcome，零 tab | Welcome action | 继续 | 业务失败不转 process exit code |
| 6 | Welcome New cancel | WorkspaceWindow -> Router | 消费 token、释放 reservation | Welcome，零 tab | New | 继续 | 不 publication、不切 Editor |
| 7 | Welcome New pending | Workspace/Router | 保留 exact operation/continuation、更新 feedback | Welcome，零 tab | New 或 modal 合法焦点 | 继续 | pending 不等于成功 |
| 8 | Welcome New reject/fail | Workspace/Router/ProjectSession | 释放 staged candidate | Welcome，原集合不变 | New | 继续 | 失败原子 |
| 9 | Welcome New success | Workspace commit + projection | publish 一个 tab/runtime/view | Editor，恰一个 current | Editor 首个稳定焦点 | 继续 | 仅成功后切页 |
| 10 | Welcome Open cancel | WorkspaceWindow -> Router | 消费 token，无 publication | Welcome，零 tab | Open | 继续 | 页面和集合不变 |
| 11 | Welcome Open pending | Workspace/Router | 保留 exact load continuation | Welcome，零 tab | Open 或 modal 合法焦点 | 继续 | 不建空 tab |
| 12 | Welcome Open reject/fail/stale | Workspace/Router/ProjectSession | 丢弃 staged load | Welcome，零 tab | Open | 继续 | 不创建 phantom tab |
| 13 | Welcome Open success | Workspace commit + projection | publish target tab，或提交 existing focus | Editor，目标 current | 目标 Editor tab | 继续 | 重复 path 不建第二 session |
| 14 | Editor New/Open success | Workspace/Router | 新增 publish 或 existing focus | Editor，目标 current；旧 tabs 保留 | 目标 tab | 继续 | 不替换其他 Project |
| 15 | Editor New/Open cancel/pending/fail/stale | Router/Workspace | 仅 operation/dialog/feedback | Editor，原 tabs/current | 原 modal或current合法焦点 | 继续 | 不能切 Welcome |
| 16 | 重复 canonical path | Workspace path owner | existing tab focus commit | Editor，既有 tab current | 既有目标 tab | 继续 | 不创建第二可写会话 |
| 17 | 普通标签 Close 成功 terminal | Workspace lifecycle | exact teardown、release claim、remove target | 仍有 tab 则 Editor | Workspace current或tab host | 继续 | 不影响其他 runtime |
| 18 | 最后标签 Close pending | Workspace lifecycle | wait/collaborative cancel/retry | 不显示 Welcome，tab未 terminal remove | close dialog或合法 tab焦点 | 继续 | pending 不算成功 |
| 19 | 最后标签 Close cancel/fail | Workspace lifecycle | 保留合法 owner，显示恢复反馈 | 不显示 Welcome，原标签保持 | 恢复层级焦点 | 继续 | 不丢 Project、不伪造 remove |
| 20 | 最后标签 Close 成功 terminal | Workspace + projection | remove tab、release final claim/runtime | ACTIVE 零 tab -> Welcome | New | 继续 | 真实 terminal 后才 Welcome |
| 21 | Welcome 零标签 File/shortcut/titlebar Exit 发起 | Workspace Exit + Router | 三个物理入口进入同一 admission；不创建 Project/tab | 结果前保持 Welcome，不切 Editor | New；若拒绝则保持 | 拒绝继续；成功直至 terminal | 不绕过 Router，三入口语义一致 |
| 22 | Welcome 零标签 Exit admission/revision/correlation 拒绝 | Workspace/Router rejection owner | 不创建任何中间 lifecycle state、decision、continuation 或 effect；不推进错误 owner | `ACTIVE` 零 tab，Welcome 可见可操作 | New/Open保持可用 | 不退出 event loop | 不 close window，不进入 EXIT_PREPARING/EXITING |
| 23 | Welcome 零标签 Exit admission 成功 | Workspace -> terminal effect -> Window | 原子提交 CLOSED，Router 产生 effect，effect exactly-once 消费，真实关闭 window | 不重新投影 Welcome 或 Editor | 不要求恢复 | window close使 loop退出 | 直接 terminal；不产生 decision/continuation；不重复 close/release |
| 24 | Editor Exit pending | Workspace aggregate Exit | 保存/等待/协作 cancel | Editor，不显示 Welcome | Exit dialog | 继续 | 未 terminal 不关 window |
| 25 | Editor Exit cancel/fail | Workspace aggregate Exit | return/error，失败 tab保持 | Editor，原 tabs/current | 恢复 Editor焦点 | 继续 | 不误关闭其他 tab |
| 26 | Editor Exit success | Workspace -> terminal effect -> Window | 所有 resources terminal，effect exactly-once | 不闪回 Welcome | 不要求恢复 | window close使 loop退出 | Exit exactly-once |
| 27 | menu/shortcut/titlebar Exit 一致 | QAction/closeEvent -> same Workspace Exit | 与对应 Exit 行完全相同 | 与对应 Welcome/Editor Exit结果相同 | 同一恢复规则 | 同上 | 无第二 Exit owner |
| 28 | stale/late/duplicate terminal | origin acceptance domain + Workspace lifecycle | rejection 或 exact retired terminal 单次消费 | 不复活 tab、不改 page/current | 不抢焦点 | 继续，除非已合法 terminal | identity/generation/correlation 严格匹配 |
| 29 | New/Open keyboard、Welcome button、Product Menu（若实际提供） | QAction/Welcome projection -> same Window method | 同一 CommandId、payload、Router continuation | 对应 New/Open 行完全相同 | 统一初始/恢复焦点 | 同上 | CKA-REQ-015；不要求 Main global toolbar；无第二命令语义 |
| 30 | QApplication.instance() 为 None | `application.main` | 创建唯一 wrapper、唯一 window、show一次 | 初始 Welcome或initial PROJECT结果 | New或initial dialog | 进入一次 exec | wrapper/window 强引用至 exec返回 |
| 31 | QApplication.instance() 已存在 | `application.main` boundary | 返回3；不创建、不接管、不quit、不释放 | 无页面副作用 | 调用方负责 | 不exec、不嵌套 loop | 既有 wrapper 归调用方 |
| 32 | event loop 正常退出 | application + WorkspaceWindow | 只读取已完成 terminal outcome | 不补投影、不新建 owner | 不恢复 | 返回 `application.exec()` 整数 | CLOSED/effect/window close 已先完成 |
| 33 | event loop 意外提前退出 | application/invariant boundary | 分类 failure；不补做 lifecycle | 不伪造 Welcome/Editor成功 | 不抢焦点 | 返回/传播 failure，不伪造0 | 不以隐藏窗口或空 QTabWidget证明 terminal |
| 34 | Welcome visible observation point | Window + page projection | window已show且首次 Welcome真实投影 | Welcome可见 | New默认焦点尚可随后确认 | event loop继续 | 不以对象创建或空 tab代替 |
| 35 | Welcome operable observation point | command projection + Welcome | fresh command state投影、New/Open可触发 | Welcome保持 | 初始焦点稳定，无阻塞 modal/pending | event loop继续 | 可操作与可见分开记录 |
| 36 | 普通 `movix` 的 Windows/Linux 共同启动语义 | `movix.ui.qt.application` 仍拥有 Qt composition；Debug 未来目标为 Windows/Linux 共用同一命令，第14节当前只具体定义 Windows terminal effect | 仅传 absolute Path；平台差异交给既有 path owner | 同一页面矩阵 | 同一焦点/键盘语义 | 同一 loop/return语义 | 无第二命令、第二入口、第二领域语义；Linux Debug 具体实现与验收延期 |

覆盖反查必须直接对应表格：initial PROJECT 四行（2–5）、Welcome New（6–9）、Welcome Open（10–13）、Editor New/Open（14–15）、重复 path（16）、普通 Close（17）、最后 Close 三行（18–20）、Welcome 零标签 Exit 两结果域及三入口发起（21–23）、Editor Exit 三分支（24–26）、Exit 三入口一致（27）、stale/late/duplicate（28）、keyboard/button/Product Menu New/Open（29）、QApplication 两分支（30–31）、event loop 正常/提前（32–33）、PPC visible/operable（34–35）、普通 `movix` 的 Windows/Linux 共同语义（36）均有独立行。Product Menu、既有快捷键和 Welcome 按钮是本批实际入口表面；Main global toolbar 不属于存在前提。`NAV-001`、`NAV-002`、`WP-SC-001`、`WP-SC-002`、`CKA-REQ-015`、`PPC-REQ-007`、`PPC-REQ-033`、`PM-REQ-089` 只作为追踪锚点，不因矩阵存在而宣称完成。Router replay 仍由通用 stale/late/duplicate 行覆盖：可以观察同一 terminal effect 结果，但 native effect consumer 只消费一次，不重复关闭窗口或释放资源，不复活 Welcome 或 Editor。

## 9. `main` API 与公开面纪律

`main` 的模块级签名已由本返修固定，但它不是 package-root 公共 API。当前 Accepted composition target 与受限重开 bootstrap candidate 的准确范围如下：

| 候选名称 | owner module | 角色 | 当前状态 |
| --- | --- | --- | --- |
| `main(argv: Sequence[str] | None = None) -> int` | `movix.ui.qt.application` | 唯一 Qt composition root；接收 bootstrap 消费 `--debug` 后的 `[PROJECT]`，创建 QApplication/window、执行 loop、返回码 | Accepted A-D composition owner；仍不从 package root 导出 |
| `main(argv: Sequence[str] | None = None) -> int` | `movix.application_entry`（A6/001D6R Accepted 设计 owner） | 唯一 Qt-free bootstrap；解析 `movix [--debug] [PROJECT]`、建立固定两跳 Windows Debug terminal effect、委托 Qt composition root | 001D7 固定两跳正式入口实现已由 001D7R 定向接受并随本次 changeset 纳入本地 `v2`；尚未发布；不是公共 API、不进入 API Map |
| `_run_application`（名称可在实施时保持 owner-internal） | `movix.ui.qt.application` | 可选私有 orchestration seam；不得成为第二入口或测试替代业务真相 | A-D 当前 Windows 实现门已关闭；保持 owner-internal，不进入 API Map |
| `_WelcomePage` | `movix.ui.qt._welcome_page` 或 `product_shell` 私有区域 | Welcome 的 Qt 投影组件 | 私有候选，不进入 API Map |

本文不修改任何 `__init__.py`、`__all__`、Package API Map 或公开数量。Qt composition `main` 仍是唯一 composition root；当前 `pyproject.toml` 已将唯一 GUI script 指向 `movix.application_entry:main`，001D7 固定两跳正式入口实现已接受并随本次 changeset 纳入本地 `v2`，尚未发布。二者都不加入 `movix.ui.qt` package root 或 API Map；bootstrap 不是第二公共入口。当前项目声明的正式开发环境是安装 `desktop-preview` optional dependency；PySide6 缺失不由 Qt composition `main` 返回稳定业务码。

## 10. PPC 与跨平台可观察边界

### 10.1 PPC 启动观察点

本 Contract 只固定可观察时间点，不建立阈值或性能基线：

1. `Welcome visible`：`WorkspaceWindow.show()` 已发生，且 Welcome 完成首次真实可见投影；不能用 Window 对象已创建、QApplication 存在或空 QTabWidget 存在替代。
2. `Welcome operable`：Welcome 对应的 fresh command state 已投影，New/Open 可触发，初始焦点稳定，且没有启动 modal 或 pending 阻止基本操作。
3. 后继测试分别记录 cold/warm 启动、Welcome visible 和 Welcome operable；window出现但 New/Open 不可用只能算 visible，不算 operable。
4. New/Open 确认后的准确目标反馈、Editor 可操作和后台检查开始/结束属于 PPC-REQ-034/035 的后继生命周期测量，不在本文扩张为已完成能力。

这对应 `PPC-REQ-033` 的 Welcome visible/operable 分离；`PPC-REQ-007` 只作为 Windows/Linux 开发环境共同兼容证据的产品边界，不在本设计扩张正式发行支持。本文不设 p50/p95，不宣称 `PPC-SC-006` 或正式性能基线通过。

### 10.2 Windows/Linux 共同语义与验证

普通 `movix` 的 Accepted 基线在 Windows 和 Linux 共享同一个 GUI script 名称、唯一的 `movix.ui.qt.application` Qt composition、QApplication/WorkspaceWindow 生命周期、Welcome/Editor 状态机、Workspace Router/lifecycle 语义和返回码。Debug 的未来产品目标同样固定为 Windows 与 Linux 共用同一 `movix --debug [PROJECT]` 开发入口，且从终端启动时调试信息留在启动命令的终端；第 14 节当前只具体定义 Windows Debug terminal effect，Linux Debug 的具体成功、失败、平台调用和测试验收 `DEFERRED` 到未来 Linux 平台门，本批不把 Linux Debug 写成已支持。

Accepted 基线中“入口层全面禁止 Win32 API”的准确剩余范围是：普通 `movix`、Qt composition、Workspace/Router 和 PROJECT path handling 不增加终端相关 Win32 API、注册表、Windows 专属 quit/close 路径、盘符推断、大小写/symlink/inode 处理或第二平台入口；既有 `_windows_dwm_corner.py`、`_windows_window_state.py` 和 `_windows_window_style.py` 仍只拥有已接受的 Qt window HWND/style 状态投影。第 14 节候选明确 supersede 这一条款的全面范围，仅允许 `movix.application_entry` 在 Qt import 前使用标准库受限 terminal API；该 effect 不触碰 HWND/window adapter、Qt、Workspace 或 path owner。Qt 只传递 absolute `Path`，canonical identity 继续由 Workspace owner 处理。Linux 的大小写、symlink 和文件 identity 差异进入既有 path owner 的后继测试，不在入口重写。

后继验证计划：Windows Qt offscreen、Windows 自动测试和 Windows 真实产品窗口 smoke 构成当前 Application Entry D 门，并报告 PySide6/Qt 版本和全部 skip。Linux offscreen、WSLg、X11/Wayland 与发行版兼容合并为未来统一平台兼容门；它们不阻塞当前 D、Desktop 集成提交或 Windows 阶段收口。本文不设计 Linux 最低发行版、`.desktop`、AppImage/Flatpak/deb/rpm、installer、签名、SBOM 或正式 Linux 支持声明。

## 11. 测试与人工验收计划

### 11.1 自动测试（Windows D 已完成证据）

- 纯入口：argv 错误返回 `2` 且不创建 Qt；已有 QApplication 返回 `3`；正常 loop 返回 `application.exec()` code；window/application 强引用生命周期和 CLOSED-before-loop-exit 可观察。PySide6 缺失作为环境安装错误验证，不作为稳定 `main` 返回码。
- Qt offscreen：Welcome/Editor 投影只由 Workspace observation 驱动；零标签不显示空 editor；New/Open 按钮与实际存在的 Product Menu/shortcut 共用同一 action/route；focus、Tab 顺序、accessible name 和 keyboard activation，不要求 Main global toolbar。
- lifecycle：initial existing Open、initial missing New、initial cancel/reject/fail/stale、Welcome New/Open 全分支、重复 path focus、普通 close、最后 close pending/cancel/fail/success、Welcome 零标签 Exit 的 admission rejection/success 两结果域、Editor Exit 全分支、stale/late/duplicate terminal；核验 tab 集合、current、page、焦点和无副作用，且空 Workspace 不出现中间 lifecycle state、decision 或 continuation。
- Windows：offscreen 自动验证、Accepted 基线的正式 GUI script 和真实窗口矩阵均已完成并纳入 `CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`。第 14 节 Debug bootstrap 设计已 Accepted，001D7 固定两跳正式入口实现与两项人工 smoke 又由 001D7R 定向接受；既有 D 与 001D7R 证据都不扩张为完整 Debug/Diagnostics 或 Linux 证据。
- 回归：现有 `tests/ui/test_qt_workspace_window.py` 与 `tests/ui/test_qt_workspace_commands.py` 全部保持通过；新增契约测试不得把 Markdown 当运行时 oracle。

### 11.2 真实产品人工验收（Windows D 已完成证据）

Windows D 已通过正式 `movix` 完成以下真实窗口人工矩阵；这些证据只覆盖当前 Windows 实现范围：

1. `movix` 启动显示 Welcome，不创建 demo，New/Open 均能点击和纯键盘触发。
2. New/Open 取消、失败、pending 时无空标签、无错误切页；成功后进入 Editor。
3. A/B/C 多标签、重复路径聚焦、普通 close、最后标签真实 close 回 Welcome。
4. Exit cancel/fail 不误关闭；Exit 成功不闪回 Welcome，窗口只终止一次。
5. Product Menu、既有 shortcut、Welcome button 结果一致；确认没有 Main global toolbar；焦点恢复、accessible name、Tab 顺序和鼠标断开路径可用。
6. 控制台无 traceback，PySide6 application wrapper 不被析构/重建，窗口在退出时无卡死。

## 12. 后继实施拆分与停止线

各批按单一可验证结果、owner边界和原子性组织，并按以下顺序实施：

| 批次 | 单一目标 | 允许范围 | 测试/验收 | 中间状态与停止线 |
| --- | --- | --- | --- | --- |
| A | package-owned Qt composition entry 与 GUI script 基线 | `movix.ui.qt.application`、`pyproject.toml`、入口定向测试、示例薄委托 | argv/return code/QApplication/loop 强引用、CLOSED-before-loop-exit；不实现 Welcome | **已完成并纳入 Windows A-D 收口；`Accepted`。第 14 节的 launcher 前置 bootstrap 设计已 Accepted；001D7 固定两跳正式入口实现另由 001D7R 定向接受并随本次 changeset 纳入本地 `v2`，尚未发布。** |
| B | Welcome 私有组件与页面投影 | `product_shell.py`、私有 Welcome 文件、Qt 定向测试 | 零标签/有标签投影、按钮、焦点、accessible、无空 QTabWidget | **已完成并纳入 Windows A-D 收口；`Accepted`。** |
| C | New/Open/Close/Exit 接线与 lifecycle 回归 | 现有 WorkspaceWindow 接线、Qt 契约测试 | 完整矩阵、stale/late、Exit 无闪烁、event-loop responsiveness | **已完成并纳入 Windows A-D 收口；`Accepted`。** |
| D | Windows-only 文档/API 收口、全量验证与产品人工验收 | Contract/Context/Index；本设计不登记 `main` 为公共 API | `138 passed` 定向 UI、`2164 passed, 1 skipped` 全仓、compileall、diff/owner/入口扫描和正式 `movix` 人工矩阵均通过；Linux兼容证据转入未来统一平台门 | **已完成；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`。** |

A-D 的当前 Windows 实现门均已关闭。不得通过保留 fallback、双入口、跳过测试或删减矩阵扩大证据范围。任何后续实现发现需要修改 Accepted Architecture、ADR、Product 或其他 Contract 才能自洽，立即停止并回流战略审核。

## 13. Accepted 结论与后继实施门

Accepted 基线固定唯一 Qt composition owner 为 `movix.ui.qt.application`，唯一正式启动方式为 GUI script `movix`，唯一窗口 owner 为 `WorkspaceWindow`，唯一业务真相为 `Workspace.observe()`，唯一 New/Open/Close/Exit 路径为现有 WorkspaceCommandRouter/lifecycle。第 14 节已 Accepted launcher 前置 supersede 设计；001D7 固定两跳正式入口实现已由 001D7R 定向接受并随本次 changeset 纳入本地 `v2`。该实现不改变上述 Qt/Workspace 事实，不要求 `movix.app` 依赖 PySide6，也不创建第二套产品状态；当前尚未发布。

本返修已关闭原审核指出的入口矛盾：PySide6 缺失是环境错误而非 `main` 业务返回码；已有 QApplication 唯一返回 `3`；terminal close 先于 window close、window close 先于 event-loop return；正式 argv、example 薄委托、`main` 非 package-root 公共 API、PPC visible/operable、普通 `movix` 的 Windows/Linux 共同语义、同一 `movix --debug [PROJECT]` 的未来跨平台目标和 Linux 具体实现/验收延期边界均已固定。第 14 节当前只具体定义 Windows Debug terminal effect，非 Windows Debug 具体行为仍延期。

A/B/C实现、Windows D 自动验证和正式 `movix` 人工矩阵均已完成；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`，A-D 当前 Windows 实现门关闭。Application Entry 不再阻塞后续聚焦 Desktop 审核。该 Accepted 只覆盖当前 Windows 实现范围，不扩大为 Linux、跨平台、完整 Desktop UI、完整 Product 或完整无障碍完成。

当前 Linux 证据仅登记为未来统一平台兼容门：Debian 13.1、WSL2、PySide6/Qt 6.11.1；指定 offscreen 矩阵为 `136 passed、2 failed、0 skipped`，两个失败均属于 Program Settings 跨字体布局（label 文本 77px、控件 76px）；Application Entry自身没有已证实的 Linux 语义失败，WSLg 真实窗口因停止线未运行。PyAV 下载超时不是本入口或该布局失败的根因。该记录不授权 Linux 实施，不产生 Linux 支持或跨平台完成声明。

### 13.1 当前 Windows 验证与 Product 证据记录

- 四个指定 UI 文件：`138 passed`；无测试 skip。
- Windows 全仓：`2164 passed、1 skipped`，退出码为 0；PySide6/Qt `6.11.1`，Python `3.13.14`。
- 唯一 skip：`tests/app/test_prepared_project_storage_foundation.py:589`，创建 symlink 时 `WinError 1314`，属于既有 Windows 权限环境项；未发现新增 skip 或 failure。
- `compileall` 与 `git diff --check` 通过；历史 Accepted 普通模式入口为 `movix -> movix.ui.qt.application:main`，当前 `pyproject.toml` 已指向 `movix.application_entry:main`。相关 bootstrap、Diagnostics runtime/redaction/file/terminal sink 和 Qt fatal bridge 已随本次 changeset 纳入本地 `v2`；其中 001D7 固定两跳正式入口实现及 Debug/普通两项 smoke 已由 001D7R 定向接受，生产代码仍只有一个 QApplication 创建点和 WorkspaceWindow 内一个 WorkspaceCommandRouter owner；QMenuBar 与 Main global toolbar 的断言已由现有 UI 契约覆盖。
- 用户已通过正式 `movix` 完成 Windows 人工矩阵：Welcome 冷启动、New/Open 鼠标与纯键盘、取消/成功、A/B/C 多标签、重复路径、普通/最后标签 Close、dirty Exit Cancel/成功、Product Menu/既有快捷键、焦点与 Tab 顺序、无 Main global toolbar、NVDA 名称/角色/焦点恢复，以及无 traceback、卡死或重复窗口。
- Product 证据范围：当前 Windows 实现可记录 `NAV-001`、`NAV-002`、`WP-SC-001`、`WP-SC-002` 和 `CKA-REQ-015`。`CKA-SC-002` 只覆盖实际存在的 Product Menu、既有快捷键和 Welcome 按钮；Main global toolbar 不作为存在前提，不恢复或补造该入口。`PPC-REQ-007` 只记录当前 Windows 开发平台证据；`PPC-REQ-033` 只记录 Welcome visible/operable 观察，不宣称 `PPC-SC-006` 或正式性能基线。
- 仍保留的限制：Linux `136 passed、2 failed、0 skipped` 继续作为未来统一平台兼容门输入，两个失败属于 Program Settings 跨字体布局；不重新打开当前 Windows D。Linux、跨平台、完整 `CKA-SC-001`、完整无障碍、完整 Desktop UI、完整 Product 和正式 OS 矩阵仍未完成。

## 14. 受限 `movix --debug` 已有终端重开决定（设计已 Accepted；001D7 固定两跳实现已 Accepted）

### 14.1 状态、证据与精确 supersede

本节登记 `REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`，接受 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、`DESIGN-RDI-DEBUG-EXISTING-TERMINAL-ONLY-REOPEN-001A3` 与 `REPAIR-DESIGN-RDI-DEBUG-CROSS-PLATFORM-TARGET-001A5`。该 Accepted 只覆盖设计边界；后续 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 只接受 001D7 已验证的 Windows 固定两跳正式入口实现。设计继续具体定义 Windows terminal 条款，同时固定未来 Windows 与 Linux 共用同一开发入口；Linux 的具体实现与验收延期到未来 Linux 平台门，不重开 Workspace、Window、Router、QApplication 或 event loop 的 Accepted 生命周期。用户结果由 [Recovery / Diagnostics 详细产品需求](../product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) 的 `RDI-REQ-067`–`079` 与 `RDI-SC-031`–`042` 拥有；001D7R 不宣称这些场景已经全部完成。

`REOPEN` 的历史事实证据保持不变：原 Accepted 基线的 `pyproject.toml` Windows GUI script 直接指向 `movix.ui.qt.application:main`，该模块在导入阶段需要 Qt；`movix.ui.qt.__init__` 又会 eager import PySide6 与多个 Qt renderer。因此 Debug terminal effect 若不发生在 Qt 前，GUI launcher 无法可靠交付终端结果。当前 `pyproject.toml` 已指向 `movix.application_entry:main`，相关 bootstrap/integration 已由001D7R/001E1接受并随本次 changeset 纳入本地 `v2`，尚未发布。既有 `_windows_dwm_corner.py`、`_windows_window_state.py` 与 `_windows_window_style.py` 只拥有 Qt window 的 HWND/DWM/style 投影，不是进程终端 owner。

```text
REOPEN   DESIGN-RDI-DEBUG-NATIVE-WINDOWS-CONSOLE-REOPEN-001A2 terms:
         FreeConsole, AllocConsole, a newly created Debug console, the
         three-stage flow, and the runtime stream-failure termination policy.

SUPERSEDE Accepted launcher `movix [PROJECT]` and historical GUI-script
          target `movix.ui.qt.application:main`
WITH      the Accepted design command `movix [--debug] [PROJECT]` and the
          sole Qt-free bootstrap target `movix.application_entry:main`.

SUPERSEDE 001A2 Windows Debug terminal flow
WITH      the A6 two-path user result retained, while its direct-parent
          `AttachConsole(ATTACH_PARENT_PROCESS)` implementation assumption
          is superseded by the fixed 001D6R route in §14.3.

SUPERSEDE AttachConsole(ATTACH_PARENT_PROCESS) direct-parent route
WITH      writable Python streams
          -> valid OS console handles
          -> exactly two parent edges
          -> AttachConsole(explicit terminal PID)
          -> re-validation and rebinding of both streams.

SUPERSEDE 001A2 shortcut/Explorer/no-terminal Debug support
WITH      no support for those launch sources; never create a console or
          window and never use a file fallback to make them appear supported.

REOPEN    A6 runtime stdout/stderr write failure handling
WITH      `--debug` continuously confirming that the startup terminal can
          continue output; once confirmed unavailable, immediately force-
          terminate the entire Debug process. This is not normal Close/Exit:
          no Save/Close/Exit confirmation, no waiting for Workspace/task/
          Export, no fabricated `Workspace CLOSED`, and no Project, history,
          dirty or Recovery write. Unsaved work may be lost; only a Recovery
          snapshot that already existed may remain. After failure, no
          continued run, reattachment, terminal/window creation, file
          fallback or silent downgrade is allowed.

ACCEPTED  REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 formally accepts
          A7's runtime terminal fail-fast result; A6's other Accepted
          decisions remain unchanged.

SUPERSEDE Accepted entry-layer blanket prohibition on Win32 API
WITH      this candidate's current Windows-only, pre-Qt, standard-library-restricted
          terminal calls in `movix.application_entry`; the prohibition remains
          unchanged for ordinary `movix`, Qt/window/Workspace/Router/Project
          paths and every non-terminal Win32 capability.
```

未来 Windows 与 Linux 的开发调试入口固定为同一 `movix --debug [PROJECT]`；从终端启动时，调试信息留在启动命令的终端。Linux 的具体终端成功、失败、平台调用和测试验收仍 `DEFERRED` 到未来 Linux 平台门，不定义第二命令、第二入口或独立 Qt 启动路线。其余 Accepted 内容仍以历史可追踪方式保持：`movix.ui.qt.application:main` 继续唯一拥有 QApplication、WorkspaceWindow、Workspace、WorkspaceCommandRouter 和 event loop。bootstrap 成功后只去掉 `--debug` 并一次委托既有 `[PROJECT]` 参数。普通 `movix` 的无控制台语义、New/Open、Close、Exit、返回码及 Qt 生命周期完全不变；旧条款“Windows GUI script 不承诺可见 stderr”也只在普通模式继续有效。

### 14.2 Owner 与单一入口边界

| 边界 | 唯一 owner | 允许范围 | 明确不拥有 |
| --- | --- | --- | --- |
| argv、Debug profile 与 terminal effect | `movix.application_entry:main`（当前 bootstrap；001D7 固定两跳实现已接受） | argv、`--debug`、未来 Windows/Linux 共用命令目标；当前只实现 Windows 受限终端 effect；一次延迟委托 | Project、领域错误、日志、诊断事件、路径、Window、Workspace、Router、history、dirty、任务或生命周期真相 |
| QApplication/Window/Workspace/Router/event loop | `movix.ui.qt.application:main`（Accepted composition root） | 既有 Qt composition 与全部既有业务生命周期 | 第二 QApplication、Window、Workspace、Router、event loop 或 bootstrap 终端真相 |
| Debug 结果的错误和业务身份 | 既有领域 owner；后续 Diagnostics Contract 拥有通用诊断事件 | 既有 typed result 与未来经审查的 diagnostics | bootstrap 或终端 effect 作为错误、日志或诊断 owner |

`movix.application_entry:main` 是准确模块名；该模块及其 bootstrap/integration 已由001D7R定向接受并随本次 changeset 纳入本地 `v2`，尚未发布。它不进入 `__all__`、API Map 或当前公共数量。该模块导入时只能加载标准库，不能间接导入 `movix.ui.qt`、PySide6 或 renderer。它不是第二命令或第二 composition root，而是 GUI script 在同一入口前唯一的薄 bootstrap。

未来 Linux Debug 固定使用同一 `movix --debug [PROJECT]` 开发入口，并保留终端启动时调试信息留在启动命令终端的产品目标；本批当前只具体定义 Windows terminal effect，Linux Debug 的具体成功、失败、平台调用和测试验收明确 `DEFERRED` 到未来 Linux 平台门，不把任何 Linux 终端检查列为当前允许范围。

顺序固定如下：

1. bootstrap 解析 argv。只接受 `--debug` 与既有可选 PROJECT；argv 错误返回 `2`，且不导入 Qt。
2. 无 `--debug` 时不探测、附着、创建或重绑终端，直接以同一 `[PROJECT]` 语义委托 Qt composition。
3. 有 `--debug` 时先完成本节的 terminal effect；任何 Qt package import、QApplication、Window、Workspace、Router 或 event loop 都只能发生在其后。
4. effect 成功后，bootstrap 去掉 `--debug`，只调用一次 `movix.ui.qt.application:main`，并传播其既有返回结果；bootstrap 不包裹或吞掉未知 Qt 异常，未知异常由唯一 composition-owned fatal bridge 接收并按 001E1 边界处理。

### 14.3 Windows 调用许可、固定两跳顺序与失败优先级

> **2026-11-30 `SUPERSEDE`（见 §3.4）**：唯一 `movix` 已切换为 console script，启动终端即输出终端；本节描述的“OS handles 重绑 → 固定两跳解析 → 显式 PID `AttachConsole`”路线与其许可清单被 `SUPERSEDE WITH 继承的可写标准流` 取代，相关实现与调用已删除。以下文字保留为历史理由；当前可观察结果是“标准流可写则进入 Debug，否则 Qt 前 fail-closed 返回 `1`”，运行中终端失效强退不变。

Windows 只允许 Python 标准库，以及 `ctypes` 对既有标准流/console effect 的受限调用：`GetStdHandle`、`GetConsoleMode`、`SetStdHandle`、`GetLastError` 和 `AttachConsole`。在 001D6R 中，`AttachConsole` 只能接收解析出的显式 terminal PID；`AttachConsole(ATTACH_PARENT_PROCESS)` 直接父进程路线已被 supersede。Python 标准库可围绕这些句柄重绑并探测 `sys.stdout`/`sys.stderr` 的可写性。

001D6R 新增的 Win32 permission 子集仅为：`CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle`。`OpenProcess` 只允许 `PROCESS_QUERY_LIMITED_INFORMATION`。这些调用只用于固定两跳发现、三进程创建时间验证和显式 PID attach 前的目标保持；不读完整路径、命令行或任意进程内容。明确禁止 `FreeConsole`、`AllocConsole`、第三方 Windows 包、任何 HWND/DWM/Workspace/窗口逻辑、注册表、文件或日志 fallback、环境变量、遥测、任意祖先遍历和其他通用 Win32 权限。

Qt 前顺序固定为：

1. **可写 Python 流**：`sys.stdout` 与 `sys.stderr` 都可写时直接复用，不调用任何父终端发现或 `AttachConsole`。
2. **有效 OS console handles**：若 Python 流不可写但当前进程的 stdout/stderr OS console handles 均有效，则只用这些 handles 重绑两条流并重新确认可写；成功后委托唯一 Qt composition。
3. **固定两跳解析**：只有前两条路径都不能建立时，才从当前 Python 进程解析直接父 `movix.exe`，再解析该 launcher 的直接父进程作为 terminal。只验证 launcher basename、两条父子关系及 `terminal <= launcher <= Python` 创建时间；不任意遍历祖先，不读完整路径、命令行或任意进程内容。snapshot 和三进程元数据只在内存中瞬时使用。
4. **显式 PID attach**：目标 terminal process handle 保持到 `AttachConsole(terminal_pid)` 显式调用完成，再按句柄生命周期关闭；保持 handle 不宣称完全消除竞态。不得使用 `ATTACH_PARENT_PROCESS` 作为 sentinel。
5. **重新验证和重绑两条流**：显式 attach 返回后重新获取/验证两条 OS console handles，重绑 `sys.stdout`/`sys.stderr`，确认两条流仍可写后才导入 Qt。该顺序中任何失败都在 Qt 前返回非零 program failure。

没有符合条件的两跳、显式 PID 附着失败或附着后任一流仍不能建立时，不得分离已有控制台、创建新控制台或窗口、写入文件 fallback、导入 Qt，或创建 QApplication、Window、Workspace、Router 和 event loop。snapshot、三进程元数据和目标 handle 不写入日志、Diagnostics、Project、文件或终端。

这一顺序只支持开发者从已经打开的 PowerShell 或 Windows Terminal 执行命令。快捷方式、资源管理器和其他无终端 Debug 启动没有后续降级阶段，不得通过新控制台、第二窗口或文件输出伪造成受支持路径。普通 `movix` 不执行上述检测、附着或重绑。

### 14.4 平台、正常、失败、终止、降级与隐私矩阵

以下矩阵是 A6/001D6R 已接受的完整设计目标；001D7R 只为固定两跳正式入口实现和两项人工 smoke 提供运行证据，不能据此把矩阵其余分支写成已完成。

| 条件 | 用户可观察结果 | Qt/业务边界 |
| --- | --- | --- |
| Windows Debug：PowerShell/Windows Terminal 内已有两条可写流 | GUI 正常启动，过滤后的 Debug 结果留在执行命令的终端 | 一个 QApplication、Window、Workspace、Router 与 event loop；PROJECT 语义不变；不调用父终端附着 |
| Windows Debug：已有流不可写，固定两跳解析、显式 terminal PID 附着并重绑成功 | GUI 正常启动，过滤后的 Debug 结果留在执行命令的父终端 | 一个 QApplication、Window、Workspace、Router 与 event loop；不分离或新建控制台 |
| Windows Debug：已有流不可写且父终端附着/重绑失败 | Qt 前返回 `1`，不能声称 Debug 已启动 | 不导入 Qt，不创建任何 Qt/Workspace 对象、控制台、窗口或文件 fallback |
| Windows Debug：快捷方式、资源管理器或其他无终端启动 | 不受支持；无法建立上述两条流时 Qt 前非零退出 | 不创建控制台、窗口、第二入口或文件 fallback |
| 未来 Linux Debug 目标 | 与 Windows 共用同一 `movix --debug [PROJECT]` 开发入口；终端启动时调试信息留在启动命令的终端；具体成功、失败、平台调用和测试验收 `DEFERRED` 到未来 Linux 平台门 | 不创建第二命令、第二入口或独立 Qt composition；普通 `movix` 语义不变 |
| 无 `--debug` | 普通 `movix [PROJECT]` 语义和无控制台行为不变 | 不执行 terminal effect |
| 已运行 Debug 的 stdout/stderr 写入失效 | 持续确认启动终端不能继续输出后，立即强制结束整个 Debug 进程；这不是正常 Close/Exit，不弹确认、不等待 Workspace/任务/Export、不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery；未保存内容可能丢失，只保留此前已存在的 Recovery 快照 | 失效后不继续运行、不重附着、不创建终端或窗口、不使用文件 fallback、不静默降级；不调用 Workspace close，不改变普通 `movix` |
| typed failed/rejected/degraded、未知 Qt callback 或后续 diagnostics | 终端仍可写时显示受隐私过滤的结果；未知 callback 保持未知并在输出后终止；确认终端生命线失效时立即强制结束整个 Debug 进程 | 原领域保持业务错误/身份；强退不映射为业务 rejection 或正常 `Workspace CLOSED`；通用 event schema/API 留给后续 Diagnostics Contract |
| 隐私 | 可显示本机完整路径和过滤后的栈 | 永不显示 frame locals、secret、token、媒体内容、完整 Project/JSON 或 AI 原文；不自动持久化或上传 |

`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式接受 A7 已收口的 fail-fast 用户结果：Debug 运行期间持续确认启动终端可继续输出，一旦确认失效立即强制结束整个 Debug 进程。该强退不是正常关闭，不弹 Save/Close/Exit 确认，不等待 Workspace、任务或 Export，不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery；未保存内容可能丢失，只能保留此前已存在的 Recovery 快照。失效后不得继续运行、重附着、创建终端或窗口、文件 fallback 或静默降级。普通日志降级仍不影响 Project、Save、Recovery、Preview 或 Export；强退只适用于显式 `--debug` 的终端生命线。未来 Linux 复用同一命令和同一强退结果，但检测机制与验收继续 `DEFERRED` 到未来 Linux 平台门。Diagnostics Contract 仍拥有事件 schema、过滤和 sink API，不被本 Accepted 决定先行建立。

Debug terminal effect 只是 process effect，不是日志、错误、诊断、Project、路径、Window、Workspace、Router、history、dirty、task 或 lifecycle 的真实来源。它不新增 run/session/operation identity，不调用窗口或 Workspace close，也不把未知异常改写为业务 rejection或成功关闭；通用 Diagnostics Contract 均留给后续受审查工作。

### 14.5 复审门与 ADR 判断

`REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted` 已确认 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、未来 Windows/Linux 共用同一 `movix --debug [PROJECT]` 目标、当前仅已有 PowerShell/Windows Terminal 的 Windows 具体范围、两路径 Windows 用户结果、Linux 具体实现与验收延期、普通模式不变、Qt 单一 composition、未知异常终止和隐私限制可同时成立。`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式接受 A7 的运行中终端失效结果：确认启动终端不能继续输出后立即强制结束整个 Debug 进程；不执行正常 Close/Exit，不补写业务状态，也不重附着或 fallback。`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 只重开 A6 的 Windows discovery 与 Win32 permission 子集，正式接受 §14.3 的固定两跳、显式 terminal PID attach、三进程创建时间约束和内存瞬时元数据边界；A8 内容保持不变。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已为该固定两跳正式入口提供定向实现证据；`--debug` 仍不进入 Project、history、dirty、设置或遥测，Linux/native launcher 继续 `DEFERRED`，不建立 ADR，也不据此宣称完整 Debug 或 Product 完成。

本批不建立 ADR：这是既有 Application Entry Contract 的受限扩展，且同一命令、单一 composition root、仅已有终端、禁止创建控制台/窗口、无文件 fallback、普通模式不变和此处精确的 Windows 顺序已经排除了其他可行路线。若正式评审发现这些限制不能共同成立，必须停止并回流，不得增设第二入口、控制台创建或 fallback。

### 14.6 Local Diagnostics foundation（B2 `Accepted` 设计；001E1 lifecycle/fatal-only 实现 `Accepted`，产品入口未完成）

[`Local Diagnostics Runtime v0.1`](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) 由 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B2 = Accepted` 接受，直接 Product 锚点闭合为 `RDI-REQ-036`–`056`、`067`–`079` 与 `RDI-SC-016`–`024`、`037`–`042`。`movix.app` 拥有 application-level Diagnostics runtime、统一 redaction、file/terminal/view sink lifecycle 和一次运行的临时关联；Core、Media、Project Storage、Preview、Export、Workspace/ProjectSession 继续拥有各自错误、状态和 identity。`movix.application_entry` 只提供 A6/A8/001D6R 所需的 argv、Debug profile、固定两跳 terminal connection 和 terminal fail-fast effect；Diagnostics runtime 建立后，唯一 Qt composition 在首个窗口 `show()` 前安装一次 composition-owned fatal uncaught-exception bridge，不读取 Widget 文本、不建立第二事件 schema、第二 redaction 或第二终止路线。

`Copy Diagnostic Summary` 在写入 `QClipboard` 前必须展示本次 product-redacted projection 的数据类别、工程/任务归属和路径深度，并等待用户确认或取消；取消在写入前发生时不写剪贴板、不产生其他 runtime、文件、终端、网络或 Project side effect。该预览/取消边界不改变 A6/A8、唯一 `movix.ui.qt.application` composition、现有 Workspace Close/Exit 或普通 `movix` 语义。

本次 changeset 已包含统一 Diagnostics runtime、redaction、file/terminal sink 和 Qt fatal bridge并纳入本地 `v2`；001D7R 已接受固定两跳正式入口，001E1 已接受 lifecycle/fatal-only runtime/file/Qt composition。Local Diagnostics view、Copy Summary、Open Log Folder、手动清理、typed domain/stdlib logging adapters 及完整 Product 闭环仍未实现，当前尚未发布。实现前边界的历史决定由 001C1/C2 收口并由 001C3 接受设计；`sys.excepthook`、`QApplication.notify` 补充入口、单一 redaction、一次有界 sink dispatch、唯一强退和正常 hook 恢复保持不变。完整 `PySide6>=6.8,<7.0` minor 矩阵仍是独立 `DEFERRED` 产品完成/发布前验证门，未验证版本不得宣称支持。

### 14.7 001C1 private handoff 与终止交接（由 001C3 REVIEW 接受）

`movix.application_entry:main(argv)` 的 Debug 接线决定为一个仅存在于本次调用栈的 private handoff。bootstrap 在 Qt import 前解析 `--debug`、完成 A6/A8 terminal effect；成功后才延迟导入 `movix.ui.qt.application`，并只调用同一个 composition root 一次：

```text
application_entry.main(argv)
  -> parse argv / establish terminal effect
  -> consume-free creation of one private bootstrap handoff
  -> movix.ui.qt.application.main(forwarded_argv, _bootstrap_handoff=handoff)
  -> Qt composition consumes handoff exactly once
```

handoff 只携带本次 `DebugProfile` 和不透明 `TerminalCapability`。它不经过环境变量、Project 设置、持久设置、全局注册表或第二入口；不携带 Project、路径、history、dirty 或领域错误。`TerminalCapability` 只把已建立的可写性、redacted bytes 写入和 A8 force-exit 交给 composition/runtime，父终端附着仍由 bootstrap 拥有，日志/redaction/Diagnostics event 仍由 `movix.app` 拥有。

`_bootstrap_handoff` 是 Qt composition 的私有 keyword-only 参数，不是 package API、`__all__`、API Map 或新的 GUI script 形状；现有 `main(argv)` 的 PROJECT、返回码、QApplication、WorkspaceWindow、Workspace、Router 和 event-loop 语义不变。重复 consume、重复注入或交给第二 runtime 都是 program/invariant failure；Debug effect 失败时不导入 Qt、不创建 Diagnostics run、不创建 Window，也不以文件/Project/cwd/temp/网络 fallback。

### 14.8 Qt callback frontier 与支持门（由 001C3 REVIEW 接受）

`REOPEN DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 3` 已由 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED` 收口，并显式 `SUPERSEDE notify-only/deferred WITH composition-owned fatal uncaught-exception boundary`；C2 的历史决定现由 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 正式接受。唯一 composition 在 Diagnostics runtime 建立后、窗口 `show()` 前安装一次 bridge；`sys.excepthook` 只作为该 bridge 的 Python/PySide 未捕获异常输入适配器，不属于 bootstrap，不创建 `AppError`，不调用先前 hook 输出 raw traceback。若使用 `threading.excepthook`，必须进入同一 bridge、同一 schema/redaction/terminator；`QApplication.notify` 只作补充入口。bridge 只接收未知未捕获异常，保留 unknown，经统一 redaction 后向可行 sink 一次有界投递，再执行唯一 process terminator；递归、redaction 或 sink 失败立即安全强退，不输出 raw、不重试、不 fallback、不继续 event loop，不调用 Workspace Close/Exit、Save、Recovery 或任务等待。正常 event loop 结束时 exactly-once 移除 bridge 并恢复先前 hooks。

当前 `6.11.1` offscreen probe 已确认 QTimer 默认 callback、direct signal、queued signal 均到达同一 `sys.excepthook` 输入；`notify` 只覆盖部分 event/timer-event 路径，不能成为 signal callback 的唯一机制。完整 `PySide6>=6.8,<7.0` minor 矩阵仍 `DEFERRED` 到独立产品完成/发布前验证门；它不阻塞当前 foundation/consumer-ready 设计，未验证版本不得宣称支持。该返修不改变 A6/A8、Product、唯一 Qt composition 或领域错误 owner。

## 14.9 `REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R` Accepted 登记

`DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 继续作为形成决定时的历史记录；`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 正式接受固定两跳 Windows Debug launcher discovery。该 REVIEW 只 `REOPEN` A6 的 Windows terminal discovery 与 Win32 permission 子集，A8 `REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 的运行中终端失效立即强退结果保持不变；A6 的同一命令、单一 Qt composition、普通模式不变、Linux 延期和隐私结果也保持不变。

本登记显式 `SUPERSEDE AttachConsole(ATTACH_PARENT_PROCESS)` 直接父进程路线。Qt 导入前固定顺序为：可写 Python 流 -> 有效 OS console handles -> 固定两跳解析 -> `AttachConsole(explicit terminal PID)` -> 重新验证和重绑两条流。固定两跳仅允许当前 Python -> 直接父 `movix.exe` -> launcher 直接父进程；禁止任意祖先遍历。只验证 launcher basename、两条父子关系及 `terminal <= launcher <= Python` 创建时间，不读完整路径、命令行或任意进程内容。

001D6R 新增许可仅限 `CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle`；`OpenProcess` 只允许 `PROCESS_QUERY_LIMITED_INFORMATION`。snapshot 和三进程元数据只在内存中瞬时使用，不写日志、Diagnostics、Project、文件或终端。目标 terminal process handle 保持到显式 `AttachConsole` 调用完成后再关闭；该保持只能缩小窗口，不能宣称完全消除竞态。不得以 `FreeConsole`、`AllocConsole`、文件/日志 fallback、第二入口、第二 Qt composition 或其他 Win32 权限补足路径。

001D6R 的设计接受本身不代表实现；其固定两跳正式入口实现与两项人工 smoke 已由下节 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 定向接受。native launcher 与 Linux Debug 继续 `DEFERRED`，本登记不建立 ADR；其余 Product 场景、Diagnostics 产品入口、提交与发布仍未完成。

## 14.10 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R` Accepted 登记

`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted`，正式接受 `IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-PARENT-CHAIN-001D7` 的 Windows 固定两跳正式入口范围。当前实现按 001D6R 固定为可写 Python 流 -> 有效 OS console handles -> 当前 Python / 直接父 `movix.exe` / launcher 直接父进程的两跳解析 -> `AttachConsole(explicit terminal PID)` -> 重新验证和重绑两条流；它验证 launcher basename、两条父子关系和 `terminal <= launcher <= Python` 创建时间。完整 Win32 allowlist 恰为 `GetStdHandle`、`GetConsoleMode`、`SetStdHandle`、`GetLastError`、`AttachConsole`、`CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle`，且 `OpenProcess` 只使用 `PROCESS_QUERY_LIMITED_INFORMATION`。snapshot、三进程 metadata 和目标 handle 不持久化；任何建立失败都在 Qt 前 fail-closed。

实现保持普通 `movix` 不执行 Debug terminal effect，A8 的运行中终端失效立即强退、一次性 private handoff、唯一 `movix.ui.qt.application` Qt composition 和 `movix.app` Diagnostics owner 均不变。入口组 `59 passed`、相关跨模块 `105 passed`、完整 `tests/ui` `341 passed`；`py_compile`、`git diff --check`、editable 安装与唯一 `gui_scripts` 入口检查通过。已核对的代码 SHA 为 `src/movix/application_entry.py = B6684548F72EA444AC5D15D78008F818E49472BC7F3F9A4F8FBA71A456D52E1E`，测试 SHA 为 `tests/test_application_entry.py = 4BD35119E095593E6BBDE7DFE47B141C30162DB5EF077E6A5EE166412D7AB365`。

正式 PowerShell `movix --debug` smoke 在同一 run 只输出一次 `runtime_started`，GUI 正常打开，正常关闭后只输出一次 `runtime_stopped`；正式普通 `movix` 人工回归通过。PySide disconnect `RuntimeWarning` 是既有非阻塞清理噪声，不是 Debug 终端失败、raw traceback 或 fatal 路径。PowerShell 在 GUI 异步输出后不重绘提示符不表示进程未退出；lifecycle projection 继续保持单行 LF，不为 shell 提示符重绘改变协议。

本登记不宣称 `RDI-SC-031` 的所有 PROJECT 变体、完整 `RDI-SC-031`–`042`、Diagnostics view、Copy Summary、Open Log Folder、完整 `PySide6>=6.8,<7.0` minor 矩阵、Linux、完整 Debug、Diagnostics 或 Product 完成。复审当时集成仍未提交、未发布；本登记本身不授权暂存、提交、合并或推送。

## 14.11 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2` Accepted 边界

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted` 不重开 A6、A8、001D6R 或 001D7R。bootstrap 仍只拥有 argv、一次性 Debug profile、既有终端 capability 和 terminal fail-fast；它不拥有 file log、日志级别、配置、环境变量、第二命令、第二 writer 或 Diagnostics event 采集。普通 `movix` 不建立 terminal effect，`--debug` 也只把已经由 `movix.app` runtime 接纳并 redaction 的固定最小 projection 写入该终端；当前实现证据包括 lifecycle/fatal projection。

因此 `--debug` 允许的终端路径/过滤栈详细度不会增加普通文件日志的事件、大小、目录、保留、轮转或写入者，也不会把 terminal 文本回灌为 file log。运行启动/结束标记继续保留；内部 bootstrap/wiring、launcher discovery、自由文本和未接受的 support trace 不进入生产日志。未来 support capture 或可调详细度须由 Local Diagnostics/Product 独立复审，本登记不授权新入口、公共 API、源码、测试、提交或发布。

## 14.12 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1` Accepted 交接边界

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 只接受当前 lifecycle/fatal-only Diagnostics 实现与本入口的直接交接。`pyproject.toml` 仍只有 `movix = "movix.application_entry:main"` 一个 GUI script；普通 `movix` 直接委托唯一 Qt composition且不执行 terminal effect，`--debug` 只经一次性 private handoff 把既有 terminal capability 交给同一 composition。Qt root 在创建唯一 application 后建立一次 `movix.app` runtime、安装一次 fatal bridge，并在正常 event loop 返回后先移除 bridge/恢复 hook，再关闭 runtime。

入口 bootstrap 不拥有 file writer、redaction、event admission、日志级别或配置，也不把 terminal projection 回灌文件；Debug 不增量写 file log，terminal loss 仍按 A8 在正常 Workspace lifecycle 和 file fallback 前强退。该实现不新增第二入口、第二 Qt composition、公共 API、Project/history/dirty/Recovery/Workspace side effect 或通用异常 owner。

本登记不覆盖或实现 Diagnostics view、Copy Summary、Open Log Folder、手动日志清理、typed domain adapters、stdlib logging adapter、完整 PySide6 minor 矩阵、Linux、完整 Debug/Diagnostics 或 Product。四文件聚焦验证为 `105 passed` 且 PySide6 未跳过；复审当时集成仍未提交、未发布，本登记本身不授权 Git 或发布操作。

## 14.13 REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 Accepted

001F7 接受当前 Windows 产品入口中的 Diagnostics 子集：application composition 只创建一次 Local Diagnostics runtime、一次 fatal bridge 和一个 WorkspaceWindow handoff；Welcome 与 Editor 共享同一 Window Chrome、Product Menu、Diagnostics QAction、WorkspaceCommandRouter、effect executor 和 parented WindowModal dialog。不存在第二入口、第二 QMainWindow、第二 event loop、第二 runtime 或 Debug 路线。

Diagnostics dialog 由 QDialog.open() 异步显示，modal projection 在可交互前发布，finished/异常/关闭与焦点恢复 exactly-once。Copy 需要先展示 redacted preview，取消不写剪贴板，Details 的完整本机路径不会进入 Copy；Open Log Folder 只使用 application-owned runtime 的实际目录及同路径 Retry。所有结果保持 Project、history、dirty、revision、Recovery 和 Workspace lifecycle 不变，未知异常进入唯一 fatal bridge。

用户正式证据 VALIDATE-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-WINDOWS-001F6 已覆盖 Welcome/Editor、modal、Copy 隐私、Open Folder、焦点与 Project 状态。001F7 不接受完整 Diagnostics/Debug Product、typed adapters、手动清理、诊断包、上传、Linux、完整 PySide6 矩阵或完整 Windows 支持矩阵；也不改变 001E1、001E5、001F5 的既有 Accepted 边界。

## 14.14 REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8（FDL-03）Accepted

`REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted` 只 `REOPEN` 本文 §14.4、§14.6 和 §14.11 对 001E2 的旧字段限制，即 `--debug` 只能复用已接纳事件并仅附加完整路径/过滤 stack；它 `SUPERSEDE` 为 Local Diagnostics Runtime §25 的一个 application-private canonical typed observation、一个敏感分类/过滤管线和四种独立 sink profile。本文的单一入口/单一 composition 结论不变。

`movix.application_entry` 继续只拥有 argv、A6 已有 terminal capability、Windows 固定两跳和 A8 terminal fail-fast 的进程边界。它不创建 canonical observation、`LogRecord` adapter、redaction、file writer 或产品事件；唯一 Qt composition 在建立 `movix.app` runtime 后把 private terminal capability 交给该 runtime。Debug terminal 是 runtime-owned 独立高细节 sink，不能复用 file log、View/Details 或 Copy 文本，也不回灌文件或改变 root logging 配置。

完整技术字段、例外链/traceback 准入、敏感禁止项、截断标记和 Media 四类异常矩阵以 Local Diagnostics Runtime §25 为唯一细节来源；A6/A8、普通 `movix`、Windows 两跳、唯一 QApplication/Window/Workspace/Router/event loop、Project/history/dirty/Recovery 与 terminal loss 强退不变。正常 UI 仍不显示 traceback；不存在第二命令、第二入口、第二 runtime、第二 writer、第二 redaction、第二异常出口、file fallback、上传或遥测。

FDL-04 已由 §14.15 的 001F9 接受 lifecycle/fatal 对 canonical pipeline 的真实消费，以及未知 fatal 的独立高细节 Debug 子集；FDL-05 又由 §14.16 的 001G0 接受 Media private `LogRecord` adapter、四类异常接线与四处 raw bypass 原子删除。FDL-06 设计由 §14.17 接受，`001G2A` 的入口校验和允许文件范围由 §14.18 的 `001G1R = Accepted` 更正，其唯一 Program Settings post-commit Workspace projection consumer 已由 §14.19 的实施复审接受；`001G2B`–`001G2G` 与完整产品验收仍未实现。当前唯一下一门是尚未开始的 `001G2B`，本登记不发布其源码提示词；FDL-07 完整四 profile 与正式 `movix`/`movix --debug` smoke 仍在其后。任何需要改变 A6/A8、Linux 机制或公开入口的发现必须停止回流，不得在 bootstrap 另开实现路线。

## 14.15 REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9（FDL-04）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted`（2026-08-17）。入口侧只接受既有一次性 private terminal capability 继续交给唯一 `movix.app` runtime，唯一 Qt fatal bridge 把未知异常实例交给同一 application-private canonical pipeline；`movix.application_entry` 不创建 observation、adapter、redaction、writer 或产品事件，也没有第二入口、QApplication、Window、Workspace、Router 或 event loop。

runtime 从同一已过滤 canonical input 独立生成 file 与 Debug projection；lifecycle/fatal 不向 View/Details/Copy 新投递。未知 fatal 的 Debug 可显示过滤后的 cause/context、traceback metadata 与完整安全本机路径，file 不取得它们；禁止项、显式截断和 A8 terminal-loss-first 保持。FDL-04R 的既有证据为聚焦测试 `132 passed` 与相关生产文件 `py_compile` 通过；本次登记未运行 pytest、GUI、`movix` 或 `movix --debug`，正式入口 smoke 仍归 FDL-07。

本接受不新增 public API、`__all__`、`LogRecord`/`NullHandler`/root logging 配置、Media source、typed domain/Workspace/Preview/Export adapter 或第二异常出口，不改变普通 `movix`、Windows 两跳、Project/history/dirty/Recovery 或 001F7 产品面，也不代表完整 Debug、Diagnostics Product、Linux、完整 PySide6 矩阵、上传、诊断包或遥测完成。

## 14.16 REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0（FDL-05）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted`（2026-08-17）。入口侧只接受 `_TerminalCapability` 继续校验并写出唯一 runtime 已过滤的 Media Debug projection：固定 Media header、四组封闭 category/phase、生命周期、`late_discarded`、origin、受限 exception chain/frame/truncation 结构均须通过 projection validation；入口不接收 raw `LogRecord`、异常实例、自由文本或 file/View/Copy projection，也不创建 adapter、observation、redaction、writer 或产品事件。

A6 的既有 terminal capability、A8 的运行时 terminal-loss-first 强退、Windows 固定两跳、单一 bootstrap/composition/QApplication/Window/Workspace/Router/event loop 均不变。terminal 能力校验失败或 stdout/stderr 不可继续写时仍先强退，不建立 file fallback、第二入口、第二 runtime/writer/redaction 或第二异常出口。FDL-05R 的既有回流证据为聚焦 pytest `160 passed`、相关生产文件 `py_compile` 与 diff 检查通过；本次登记未重新运行 pytest、GUI、`movix` 或 `movix --debug`。

本接受不扩张普通 `movix`、001F7 产品面、Project/history/dirty/Recovery、公开 API 或 root logging 配置，也不包含完整 typed domain、Workspace/Preview/Export、完整 `RDI-SC-037`–`041`、完整 Product、正式 smoke、Linux、完整 PySide6 矩阵、上传、诊断包或遥测。仓库中非 Media stdlib logging 站点不属于本接受；在本小节接受时，后继 FDL-06 源码接线尚未开始，后续 G2A 实施状态见 §14.19。

## 14.17 REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`。Application Entry 只接受唯一 Qt composition 在唯一 Local Diagnostics runtime 建立后取得一个 private observer，并向现有 Workspace、Preview、Export 与 Theme owner各完成一次 private binding。observer 不经过 argv、bootstrap handoff、环境变量、持久设置或公共 API；`movix.application_entry` 不创建 typed observation、category、adapter、writer、redaction、UI 文案或领域 identity。

A6 的 terminal capability、A8 terminal-loss-first 强退、Windows 固定两跳、唯一 GUI script、单一 `movix.ui.qt.application` composition、QApplication/Window/Workspace/Router/event loop 与 normal `movix` 行为全部不变。Application Entry 仍只校验 runtime 已过滤的 Debug projection；它不接收 raw exception/message、owner DTO、Workspace result、Preview/Export path 或 Qt Widget 文本，也不把 Debug projection回灌 file/View/Copy。

在本设计接受时，`001G2A` 的 private typed intake 与 Program Settings 真实 consumer、`001G2B`–`001G2G` 的其余 owner接线均尚未开始；本节不发布源码任务，不扩大 bootstrap 构造签名、package `__all__`、API Map、A6/A8 或公开入口。只有 A–G 全部实施、复审与旧路线删除后才能进入 FDL-07；完整 Product、正式 smoke、Linux 与完整 PySide6 矩阵继续延期。后续 G2A 实施状态见 §14.19。

## 14.18 REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1R（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1R = Accepted`（2026-08-17）显式 `REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1`，只更正 `001G2A` 的入口 Debug projection 校验边界和允许文件范围。当前运行事实是 `_TerminalCapability` 的 projection validator 位于 `src/movix/application_entry.py`，实际 validator 测试位于 `tests/test_application_entry.py`；`tests/ui/test_qt_application_entry.py` 覆盖 Qt composition/handoff 等 Qt 层行为，但不覆盖 bootstrap 字节 validator，不能替代该入口校验测试。

因此本节 `SUPERSEDE` Local Diagnostics Runtime §28.3 的 original `001G2A` row，以其 §29 和当前更正表行为唯一实施范围：保留原四份源码和四份测试，只新增 `src/movix/application_entry.py` 与 `tests/test_application_entry.py`，`001G2B`–`001G2G` 和 A–G 顺序不变。`001G2A` 只允许入口新增一个 `source=workspace` / `category=workspace_projection_degraded` / `code=program_settings_projection_refresh_failed` / `phase=program_settings_projection_refresh` / `lifecycle=committed` / `command=edit.apply_program_settings` 的封闭 Workspace Debug projection family；完整 required header、owner correlation、chain/frame/truncation、ASCII、byte/line 上限和拒绝规则以 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §29 为唯一细节来源。

入口必须在 `tests/test_application_entry.py` 同批证明接受该唯一 runtime-filtered projection，并拒绝 raw message、未知/缺失/重复字段、future Workspace/Preview/Export/Theme category、非 ASCII/控制字符/CR、末尾 LF 或 chain/frame/truncation 格式损坏和超限 bytes。现有 lifecycle、fatal 与 Media validator 必须保持不变。Application Entry 仍只验证并写出 runtime 已过滤的 Debug bytes；它不创建或解释 owner observation，不成为 observer、redactor、file/View/Copy writer、Workspace/Project owner 或通用异常边界。

A6 terminal capability、A8 terminal-loss-first、Windows 固定两跳、唯一 runtime/terminal handoff、唯一 GUI script 与 Qt composition、`WorkspaceCommandRouter(workspace)` 公共签名、无 root handler/fallback、普通 `movix` 和四 profile 隐私矩阵均不改变。本设计登记自身不实施源码、不发布 `001G2A` 源码任务；当时必须先完成 001G1R 文档差异的正式回流复审，后续 G2A 实施状态见 §14.19。

## 14.19 REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted`（2026-08-17）。入口侧只接受 `_TerminalCapability` 新增一个封闭 Workspace Debug family：Program Settings 已 `COMMITTED` 后 refresh 失败的 `workspace_projection_degraded` / `program_settings_projection_refresh_failed`。validator 严格执行 §29 的 fixed header、完整且唯一字段集、owner correlation、chain/frame/truncation 顺序与上限、ASCII、行数和 byte 上限；raw/未知/缺失/重复字段或结构损坏时拒绝整体 bytes。

入口仍拒绝 `workspace_operation_failure`、`workspace_caught_exception`、全部 Preview/Export category 与 `qt_theme_projection_failure`；既有 lifecycle、fatal 和 Media family 未放宽。Application Entry 仍只验证并写出唯一 runtime 已过滤的 Debug bytes，不创建 typed observation、observer、redaction、file/View/Details/Copy writer、Workspace owner 或通用异常边界，也不把 Debug 内容回灌其他 profile。

唯一 Qt composition 继续把既有 runtime 传给 `WorkspaceWindow`，后者完成一次 private observer binding；`src/movix/ui/qt/application.py` 未修改符合这一既有 handoff，不是缺口。A6/A8、Windows 固定两跳、普通 `movix`、GUI script、QApplication/Window/Workspace/Router/event loop、Project/history/dirty/Recovery 与公开入口均未改变。既有证据为五份聚焦测试 `272 passed`、五份生产源码 `py_compile` 与入口/API/旧路线扫描通过；本登记未重跑 pytest、GUI、`movix` 或 `movix --debug`。其余 Workspace、Preview、Export、Theme、FDL-07、Linux 与完整 PySide6 矩阵未接受；唯一下一门是尚未开始的 `001G2B`，且本登记不发布其源码提示词。

## 14.20 REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR = Accepted`（2026-08-18）。本节只 `REOPEN` 001G1/001G1R 的 `001G2B` 入口范围遗漏，并 `SUPERSEDE` Local Diagnostics Runtime §28.3 original `001G2B` row；更正后的同批范围新增 `src/movix/application_entry.py` 与 `tests/test_application_entry.py`。`001G2B` 源码仍未实施，本节也不发布源码任务。

G2B 实施时，入口只可在现有 G2A Workspace validator 旁新增 `workspace_operation_failure` 与 `workspace_caught_exception` 两个封闭 family。每类 fixed source/category、code/phase/lifecycle 矩阵、required header、exact identity/sentinel、`late_discarded`、chain/frame/truncation、ASCII/byte/line 上限和整体拒绝规则以 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §31 为唯一细节来源；禁止“任意 workspace category”、任意 code 前缀、自由 header 字段或通过通用 printable-ASCII validator 放行。

入口同批测试必须证明两类合法 runtime-filtered bytes 可写，并逐项拒绝 category/code/phase/lifecycle/origin/command/effect/sentinel 交叉组合、raw/未知/缺失/重复字段、非法 `late_discarded`、operation family 的异常体、caught family 缺失或损坏 chain/frame/truncation、非 ASCII/control/CR、缺失 LF、超行与超 bytes；同时证明 lifecycle、fatal、Media 和 `workspace_projection_degraded` 既有接受/拒绝矩阵未放宽，Preview、Export、Theme 和其他 Workspace category 仍被拒绝。

`movix.application_entry` 仍只验证唯一 runtime 已过滤的 Debug bytes。它不观察 `WorkspaceCommandResult`、不读取异常链、不生成 category/code/UI 文案、不拥有 owner correlation、redaction、file/View/Details/Copy writer、root handler 或异常出口，也不把 Debug 内容回灌普通 UI。A6/A8、terminal-loss-first、固定两跳、唯一 bootstrap/composition/runtime/terminal handoff、普通 `movix` 与公开入口全部不变。当前源码在 G2B 实施前仍拒绝这两个 family；本设计接受不得被写成当前运行能力。

## 14.21 REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 = Accepted`（2026-08-18）。本节只 `REOPEN` §14.20 / 001G2BR 的 `001G2B` 文件表遗漏，并接受 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §28.3、§32 的当前范围：在 001G2BR 已新增 Application Entry validator 源码与测试之外，同批再新增 `src/movix/app/_local_diagnostics.py` 与 `tests/app/test_local_diagnostics_runtime.py`，使更正范围恰为 8 份源码和 6 份测试。

Application Entry 的职责不因本次勘误扩大。`movix.application_entry` 仍只验证并写出同一个 runtime 已过滤的 Debug bytes；runtime owner 通过同一个既有 private Workspace observer 接纳 §31 已锁定的 `workspace_operation_failure` 与 `workspace_caught_exception`。不得在 bootstrap 创建 observation、解释 owner result/exception、复制 redaction/profile writer，或新增 observer、公开 API、root handler、fallback 和第二路线。

§31 的 fixed family、字段矩阵、identity/sentinel、`late_discarded`、chain/frame/truncation 与整体拒绝规则保持唯一 authority 且不作任何放宽。该设计登记时入口仍拒绝两个 G2B family；只有后继 001G2B 按 8/6 范围完成实现与复审后才改变，现行实施状态见 §14.22。A6/A8、terminal-loss-first、固定两跳、唯一 GUI script/composition/runtime/terminal handoff、普通 `movix`、四 profile和既有 lifecycle/fatal/Media/G2A validator 全部不变。

## 14.22 REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted`（2026-08-18）。Application Entry 现已接受且仅接受两个新增 Workspace Debug family：`workspace_operation_failure` 与 `workspace_caught_exception`。validator 严格复用 §31 的 fixed header、闭集 code/phase/lifecycle/command/effect、exact identity/sentinel、`late_discarded`、chain/frame/truncation、ASCII、byte/line 上限与整体拒绝规则；任何 raw/未知/缺失/重复字段、交叉组合或损坏 bytes 都整体拒绝，不做宽松降级。

入口只验证唯一 Local Diagnostics runtime 已过滤的 Debug bytes，不创建 observation，不读取异常、不解释 Workspace result、不生成 File/View/Details/Copy 文案，不拥有 owner correlation、redaction、writer、root handler 或通用异常出口。唯一 Qt composition 继续向既有 WorkspaceWindow/Router 注入同一个 private observer；没有第二 observer、runtime、writer、fallback、QApplication、Window、Workspace、Router 或 event loop。

late 异常只允许 `late_discarded=true`、`lifecycle=terminal` 的 Debug projection，不触发 retry、replay、current-tab 推断、continuation/teardown/effect 重放或业务状态改写。普通 `movix`、New/Open/Save/Save As/Close/Exit 生命周期、A6/A8、terminal-loss-first、既有 lifecycle/fatal/Media/G2A validator 与公开入口保持不变；Preview、Export、Theme 和完整 typed domain 仍由后续门处理。

原实施轮与聚焦返修轮证据分开记录：原聚焦门为 `68`、`59`、`453`、`98`、`42`、`43 passed`，8 份生产源码 `py_compile` 通过；返修为 3 份测试 `151 passed`，5 份生产源码 `py_compile` 通过。两轮均通过 `git diff --check`、范围/API/第二 observer-writer/raw 路径扫描；既有 PySide6 disconnect warning 与 Windows 临时目录清理 warning 不改变测试退出码。本次文档复审不运行 pytest、GUI、`movix` 或 `movix --debug`。

正式 `movix`/`movix --debug` smoke、全量 pytest、Linux、完整 PySide6 矩阵、Preview、Export、Theme 与完整 Diagnostics Product 仍未接受；唯一下一门为更正范围内、尚未实施的 `001G2C`。

## 14.23 REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR = Accepted`（2026-08-18）。本节正式 `REOPEN` §14.17/§14.18 对 Preview admission 的入口边界，并 `SUPERSEDE` Local Diagnostics Runtime §28.3 的 original `001G2C` file table。Preview admission 的 owner、literal code/lifecycle 矩阵、exact correlation、四 profile 和不记录条件由 [Local Diagnostics Runtime v0.1](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §34 统一拥有；本节只锁定 Application Entry 的严格 Debug projection contract。

直接 Product 锚点只取 `RDI-REQ-074`–`RDI-REQ-079`、`RDI-SC-037`–`RDI-SC-041`，以及 `PM-REQ-079`–`PM-REQ-083`、`PM-SC-027`、`PM-SC-028`、`PM-SC-030`、`PM-SC-031`、`PM-SC-033` 的 Preview admission 适用子集。该登记不把工程编号当 Product 编号，不接受完整 Preview、`preview_playback_failure`、Export、Theme、FDL-07 或正式入口人工 smoke。

### 14.23.1 入口职责与 Preview Debug header

`movix.application_entry` 只接收既有 Local Diagnostics runtime 已过滤的 Debug bytes，执行 ASCII/field/combination/size/truncation validation 并写入已有 terminal capability。它不创建 observation、读取异常、解释 Preview owner result、取得 Widget 文本、生成 File/View/Details/Copy 文案、拥有 owner correlation、保存异常实例或建立第二入口/第二 runtime/writer/redactor/root handler。

Preview projection 必须以独立 token `preview` 开始。typed blocked 的 header 必须且只能包含一次以下字段：

```text
run ordinal time source category origin code phase lifecycle late_discarded
tab session runtime runtime_generation
project project_revision source_context source_context_revision
request request_revision batch batch_revision subscription
```

caught exception 使用同一字段集并只增加一次 `exception` 字段；typed header 禁止 `exception`。`source=preview`、`category=preview_admission_failure`、`origin=workspace_preview_runtime` 是固定值；phase/code/lifecycle/late 组合必须命中 §34 闭集。`tab`、`session`、`runtime`、`runtime_generation`、`project`、`project_revision`、`source_context`、`source_context_revision`、`request`、`request_revision`、`batch`、`batch_revision`、`subscription` 必须来自同一 immutable Preview origin。`batch` 是 owner-issued `MediaObservationBatchDelivery.evidence_set_id` 的安全 alias，`batch_revision` 是其 exact delivery revision，`subscription` 是 exact subscription identity；plan/subscribe 仅在 owner identity 尚未建立时允许 §34 规定的 `-` sentinel，delivery/preflight 必须使用完整 exact batch/subscription identity。

所有 identity 必须是 runtime 过滤后的非空 printable-ASCII 单 token；所有非 sentinel revision/generation 必须是无符号十进制。入口不得接受 current tab、current Widget、panel text、Project path、异常消息或 provider/OS 文本作为任何字段来源。

### 14.23.2 严格 bytes grammar、chain/frame 与整体拒绝

该 projection 必须只含 ASCII bytes，以单个末尾 LF 结束且不含 CR/control/空行；非换行 byte 只能位于 `0x20`–`0x7e`，总大小最多 `8192` bytes、最多 `40` 个非空行。header 字段必须完整、唯一、非空；未知、缺失、重复字段或任意自由字段都整体拒绝。

非 late caught exception 的 body 只能按顺序包含 `preview-chain index=N relation=root|cause|context exception=FilteredType` 和 `preview-frame index=N file=FilteredSafePath function=FilteredFunction line=N`，chain 必须为 `1`–`12` 个连续项且第一项 `relation=root`，frame 可为 `0`–`12` 个连续项，index 从 `1` 递增。header `exception` 必须等于第一项异常类型。chain/frame 之后才允许不重复的 `truncated=AllowedReason`；reason 闭集为：

```text
exception_type exception_chain exception_chain_cycle traceback_frames
traceback_filename traceback_function tab_id session_id runtime_id
project_id source_context_id request_id batch_id subscription_id profile_bytes
```

typed blocked 不携带异常实例、`exception` 字段、chain、frame 或异常 body。late caught exception 只能由同一 runtime 过滤为 Debug-only `lifecycle=terminal`、`late_discarded=true`；File/View/Details/Copy 不建立该事件。任何非法 phase/lifecycle/code/origin/sentinel、未来 category、交叉组合、raw `message`/`repr`/`args`/`notes`/locals/source line、secret/token、媒体字节、Project JSON、AI 原文、未过滤 provider/OS 文本、损坏 chain/frame/truncation、超 byte/line/chain/frame 或缺失末尾 LF 都必须拒绝完整 bytes，不得部分写出、fallback 或转给另一个 validator。

### 14.23.3 future category 与实施状态

在后继 `001G2C` 完成六源五测范围并通过实施复审前，Application Entry 必须继续拒绝 `preview_admission_failure`。实施后只可新增这一 category 的 §34 闭集；`preview_playback_failure`、全部 Export category、`qt_theme_projection_failure`、未登记 Workspace category 和任何 future category 继续整体拒绝。现有 lifecycle、fatal、Media、G2A、G2B validator 与 A6/A8 terminal-loss-first 不放宽。

本节是 Accepted 设计勘误，不是源码或测试实施接受；当前 `001G2C` 尚未开始，未授权修改 `application_entry.py`、新增公共 API 或运行入口 smoke。正式实现还必须证明 Preview 失败、取消、stale、closed、正常 late delivery不记录，READY 前不创建 decoder/controller，并且不修改 Project/history/dirty/revision。

## 14.24 REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted`（2026-08-18）。本次接受同一 Local Diagnostics runtime 已过滤的 Preview admission Debug bytes 进入既有 `_TerminalCapability` validator：仅 `preview_admission_failure` 的 plan/subscribe/delivery/preflight typed/caught 闭集可通过；未登记 Preview family、`preview_playback_failure`、Export、Theme 和 future category 继续整体拒绝。入口不拥有 Preview observation、correlation、UI 文案、异常实例或第二 runtime/writer/redactor。

复审确认 header/order、ASCII、byte/line 上限、sentinel、chain/frame/truncation 和整体拒绝规则已与 §34 一致；frame 文件名允许内部 ASCII 空格，但拒绝 `=`、控制字符、非 ASCII、额外字段和结构注入。late caught 仅为 Debug `lifecycle=terminal`、`late_discarded=true`，不写其他 profile。既有回流证据（本轮不重跑）为六份源码 `py_compile` 通过及五份测试合计 `247 passed`；不代表正式入口 smoke、Linux 或完整 PySide6 矩阵完成。

`001G2C` 登记不接受完整 Preview、playback、Export、Theme、FDL-07 或产品发布状态；retired admission/correlation 的显式回收仍是 FDL-07 非阻塞资源审计风险。唯一下一门为尚未开始的 `001G2D`。
## 14.25 REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR = Accepted`（2026-08-18）。本节显式 `REOPEN` Preview playback 的 Entry 缺口，并 `SUPERSEDE` 任何把 `preview_playback_failure` 直接并入 §14.23 admission grammar 的解释。playback family 必须在同一个 `_TerminalCapability` validator 中拥有独立、闭集、整体拒绝的 grammar；Application Entry 仍不是 observer、typed intake、redactor、writer、Preview owner、异常 owner 或 UI 文案 owner。当前源码尚未新增该 playback 分支，因此当前运行时仍拒绝 `preview_playback_failure`；本节是 corrected `001G2D` 的未来实施 Contract，不是现行行为声明。

完整 typed error/caught exception、phase、generation/device epoch/request identity 和四 profile 由 [AV Preview Coordination v0.1](AV_PREVIEW_COORDINATION_V0_1.md) §23 与 [Local Diagnostics Runtime v0.1](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §36 拥有。Entry 只接受 runtime 已过滤的 Debug bytes，且只增加本节这个 playback-family branch；不得改变 §14.23 的 `preview_admission_failure` grammar、batch/subscription sentinel、当前 lifecycle/fatal/Media/G2A/G2B family 或 A6/A8 terminal boundary。

### 14.25.1 playback header 与闭集组合

合法 projection 必须以独立 token `preview` 开始。typed playback header 必须按以下固定顺序、恰好一次包含全部字段；不得缺失、重复、为空或增加未知字段：

```text
run ordinal time source category origin kind code phase lifecycle late_discarded
tab session runtime runtime_generation
project project_revision source_context source_context_revision
request request_revision generation device_epoch request_identity
```

caught playback header 只能在上述 header 最后追加一次 `exception`：

```text
run ordinal time source category origin kind code phase lifecycle late_discarded
tab session runtime runtime_generation
project project_revision source_context source_context_revision
request request_revision generation device_epoch request_identity exception
```

每个字段值必须是 runtime 已过滤的 printable ASCII token；`source` 固定 `preview`，`category` 固定 `preview_playback_failure`，`origin` 固定 `workspace_preview_runtime`。`kind` 只允许 `core`、`media`、`audio_device`、`playback`；`phase` 只允许 `coordinator`、`audio_worker`、`video_worker`、`port`；`code` 必须是 AV §23.2 的 exact kind/phase pair，不得使用任意字符串、未来 code、异常类名或 provider/OS code。

`lifecycle` 与 `late_discarded` 只允许以下组合：

| input | lifecycle | late_discarded | profile |
| --- | --- | --- | --- |
| current typed `PlaybackError` 或 recognized `PlaybackPortFailure` | `failed` | `false` | File/View/Details/Copy/Debug 可按各自 profile 投影 |
| current caught exception | `failed` | `false` | File/View/Details/Copy/Debug 可按各自 profile 投影 |
| terminal-late caught exception | `terminal` | `true` | 仅 Debug |

除上述组合外，`pending`、`ready`、`available`、`cancelled`、`stale`、`closed`、typed terminal、`late_discarded=true` 的非-terminal caught 或任何其他 phase/lifecycle 均必须拒绝。terminal-late 还必须满足原业务已经进入 `ended`、`error` 或 `closed`；stale、closed、正常 late result、cooperative cancel 和已终态后的 typed error 都不是 caught terminal-late projection。

`tab`、`session`、`runtime`、`project`、`source_context`、`request`、`request_identity` 是同一 immutable Preview runtime 签发的安全 alias；`runtime_generation`、`project_revision`、`source_context_revision`、`request_revision`、`generation`、`device_epoch`、`ordinal` 必须是无符号十进制。`device_epoch=0` 只可作为 owner 内部 video sentinel，canonical Debug bytes 必须已经归一化为当前 coordinator epoch。`batch`、`batch_revision`、`subscription`、`subscription_revision`、`operation`、`message`、`details` 和任何 admission-only 字段在 playback header 中整体非法。

### 14.25.2 playback body grammar

typed playback projection 的 header 后不得出现 `exception`、chain 或 frame；只允许经过本节 truncation 闭集授权的 `truncated=...` 行。caught playback projection 的 body 必须按以下顺序构成：先是连续 chain，再是连续 frame，最后才是可选且不得重复的 truncation；不得插入空行或其他自由文本。

```text
playback-chain index=N relation=root|cause|context exception=FilteredType
playback-frame index=N file=FilteredSafePath function=FilteredFunction line=N
truncated=AllowedReason
```

caught chain 必须有 `1`–`12` 项，`index` 从 `1` 连续递增，首项固定 `relation=root`，其后只允许 `cause` 或 `context`；header `exception` 必须等于第一项的过滤异常类型。frame 可有 `0`–`12` 项，`index` 从 `1` 连续递增，`line` 是无符号十进制；`file` 与 `function` 只能是已过滤的 printable ASCII metadata，`file` 可保留内部 ASCII 空格但不得含 `=`、CR、LF 或控制字符。terminal-late caught 仍必须服从同一 chain/frame grammar，不能以 `late_discarded` 绕过结构校验。

`truncated` 的 reason 闭集恰为：

```text
exception_type exception_chain exception_chain_cycle traceback_frames
traceback_filename traceback_function tab_id session_id runtime_id project_id
source_context_id request_id generation device_epoch request_identity profile_bytes
```

reason 只能在 chain/frame 之后出现，同一 reason 不得重复；typed projection 不得用 exception truncation reason 伪造 caught body。chain/frame 的 `exception`、`relation`、`file`、`function` 都必须是过滤后的安全值，不得包含 raw message、`repr`、`args`、`notes`、locals、source line、完整未过滤 provider/OS text、secret/token/credential、媒体内容或 Project JSON。

### 14.25.3 bytes、整体拒绝与 family 隔离

playback projection 必须是 ASCII bytes：单个末尾 LF、无 CR、无控制字符、无非 ASCII，最多 `8192` bytes、最多 `40` 个非空行。每个 header field 只能出现一次；每个 body prefix、index、relation、truncation reason 和 `key=value` 结构都必须由该 family 的 strict parser 校验。以下任一情况都必须拒绝整个 bytes 并写出零 bytes：

- 未知/未来 category、未知 code/kind/phase/lifecycle/origin 或非法组合；
- 缺失、重复、重排或增加 header field；出现 `batch`/`subscription` admission 字段；
- `preview-chain`、`preview-frame`、`workspace-chain` 等其他 family prefix，非法 chain/frame index、relation、exception 对应关系或 truncation 顺序；
- raw `message`、`repr`、`args`、`notes`、locals、source line、provider/OS 文本，任意自由字段，嵌入式 `=`、控制字符、结构注入或未过滤文本；
- 缺失末尾 LF、空行、超 byte/line/chain/frame 上限、非法 sentinel、非十进制 revision/generation/device epoch，或任意 profile/lifecycle/late 条件不满足。

未知 playback bytes 不得降级到 admission、workspace、Media、fatal 或 lifecycle family；admission bytes 也不得因字段“看起来安全”而被 playback branch 接受。validator 不得部分写出、截断后继续、调用 fallback parser、透传原 bytes 或从 current tab/Widget/异常对象补齐字段。

本节只锁定未来 G2D Entry boundary。实施仍限于 Local Diagnostics Runtime §36.1 的 8 份源码、7 份测试；不新增入口、bootstrap、公共 API、第二 runtime/writer/redactor、旧 Preview adapter、Export/Theme/Project mutation 或 FDL-07。设计阶段不运行 pytest、py_compile、GUI、`movix` 或 `movix --debug`，不暂存、提交或推送。
