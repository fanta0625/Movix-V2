# Movix v2 Local Diagnostics Runtime v0.1

## 1. 文档状态与决策范围

- 前序设计批次：`DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B1`
- 正式评审：`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B2 = Accepted`
- 实现前边界设计历史记录：`DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 = DECIDED`；该 `DECIDED` 记录保留，并由本轮正式 REVIEW 接受，不代表实现完成。
- Frontier 3 返修登记：`REOPEN DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 3`；触发证据是 PySide6/Qt `6.11.1` 的隔离 offscreen 探针确认 QTimer 默认 callback、direct signal 和 queued signal 都进入同一 `sys.excepthook` 输入适配器。
- 本批显式替代：`SUPERSEDE notify-only/deferred WITH composition-owned fatal uncaught-exception boundary`。Frontier 1 和 Frontier 2 的 `DECIDED` 结果保持不变。
- 返修完成历史记录：`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED`；该 `DECIDED` 记录保留，并由本轮正式 REVIEW 接受，不代表实现完成。
- 正式实现边界复审：`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted`；接受 001C1 Frontier 1/2 与 001C2 Frontier 3，不把设计接受写成源码、Debug、Diagnostics 产品入口、PySide6 版本支持、提交或发布完成。
- 本文首先承载应用级 Local Diagnostics foundation 的 Accepted 设计决定；B2/001C3 的设计接受本身不代表实现完成，也不授权源码、测试、打包配置、公共 API、提交或发布。当前受限实现状态另由 §21 的 001E1 REVIEW 拥有。
- 当前日期：2026-08-16。
- 唯一长期 owner：`movix.app` 的 application-global Diagnostics runtime；本文中的类型名、边界名和事件字段是设计词汇，不是当前 Python API。
- 本批最初只写设计文档；`movix.application_entry` bootstrap、Diagnostics runtime、统一 redaction、file/terminal sink 和 Qt uncaught-exception bridge 已随本次 changeset 纳入本地 `v2`。001D7R 已接受固定两跳正式入口，001E1 已接受 lifecycle/fatal-only runtime/file/Qt composition；当前 changeset 已包含受限的 Local Diagnostics view、Copy Summary、Open Log Folder 私有接线，但完整 Product 闭环仍未接受，尚未发布。
- Windows Debug launcher discovery 修订：历史 `DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 保留；`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 只接受 A6 Windows terminal discovery 与 Win32 permission 子集的固定两跳路线，A8 保持不变。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已验证该范围的实现及两项人工 smoke；native launcher 与 Linux Debug 继续 `DEFERRED`，不建立 ADR，也不代表完整 Diagnostics 或 Product 完成。
- Diagnostics 详细度复审：`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted`。它不改变 `movix.app` 的唯一 runtime/redaction/sink owner、现有 file 保留政策或 A6/A8 的 terminal effect；只锁定固定最小生产收录、无用户日志级别配置以及 `--debug` 仅增强终端 projection 的边界。
- lifecycle/fatal-only 实现复审：`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted`。本登记只接受本次 changeset 中的唯一 runtime/redaction/file writer、Windows local-data/retention/degraded 边界和唯一 Qt fatal composition；不接受后续 Diagnostics 产品面或完整 Product。
- `REOPEN` 当前 Diagnostics command-surface 结论：001E3 将当前实现的 28 项 `CommandId`、6 项 `CommandShellEffectKind`、File/Edit-only 菜单和 11 项 `QAction` 误当成永久上限；这些数字只属于当前实现事实，不限制后续合法产品命令。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4 = DECIDED`（历史记录）。本批决定一个 application-global `APPLICATION_SHOW_DIAGNOSTICS` 与一个 `SHOW_DIAGNOSTICS` effect；未来实现精确为 29 项 `CommandId`、7 项 shell effect、12 项唯一 registry `QAction`。其完整设计由001E5接受，但本历史记录不改写为Accepted。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R = DECIDED`（历史记录）。本轮只修复001E4复审指出的完整definition、Theme/About/Diagnostics lifecycle policy、View/Details/Copy隐私层级、私有composition handoff与异步dialog生命周期；其完整设计由001E5接受，但本历史记录不改写为Accepted。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R2 = DECIDED`（历史 Contract 单点一致性修正记录）。本轮只将`CommandStateSnapshot.states`的non-`APPLICATION_GLOBAL`计数从22更正为21；本历史记录保持DECIDED，不改写为Accepted。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`。正式接受001E4与001E4R形成的完整Diagnostics命令、菜单、隐私、handoff和Dialog生命周期设计；001E4、001E4R及001E4R2继续作为历史DECIDED记录。该接受仅针对设计，不代表源码实现、Diagnostics Product完成、公共API、提交或发布。
- Windows packaged diagnostics path 调查与修订登记：`INVESTIGATE-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4 = DECIDED` 保留为历史形成记录；`REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R = Accepted` 只接受 Windows provider 的 package-aware path resolution 修正，不改变本节之前的 Product、Qt、Copy、保留、Debug、Linux 或公共面边界。
- Windows packaged diagnostics path 实施复审：`REVIEW-IMPL-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F5 = Accepted` 已登记 §23.5 的精确 provider 子集；`001F4` 继续保留 `DECIDED`，`001F4R` 继续保留 `Accepted` 设计状态，不扩大为完整 Diagnostics Product 或 Windows 支持矩阵。

直接 Product 锚点：

- `RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md`：`RDI-REQ-036`–`056`、`RDI-REQ-067`–`079`。
- 同一需求文档：`RDI-SC-016`–`024`、`RDI-SC-037`–`042`。
- 上位能力：`DIA-001`–`DIA-004`、`PRI-001`、`OPEN-014`、`OPEN-084`。
- 既有入口决定：`REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`。
- 既有终端决定：`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted`。

A6/A8 的 Accepted 事实保持不变：未来只有一个 `movix --debug [PROJECT]` 入口目标；Windows 当前只定义已打开 PowerShell/Windows Terminal 的受限终端处理；Linux Debug 具体机制和验收留到未来平台门；运行中启动终端确认失效后立即强退，不走 Workspace 正常 Close/Exit。001D6R 只重开 A6 的 Windows terminal discovery 与 Win32 permission 子集，接受固定两跳和显式 terminal PID attach，不改变 A8。本文只决定这些已接受入口边界如何与 app-level Diagnostics 交接。

## 2. 用户结果、目标与非目标

### 2.1 用户可见结果

正常模式下，用户可以在本地查看经隐私过滤的 Diagnostics、复制脱敏摘要和打开准确的日志目录；Copy Diagnostic Summary 在写入剪贴板前展示数据类别、工程/任务归属和路径深度，用户可以取消，取消不写剪贴板或产生其他副作用；这些动作不修改工程。Debug 模式下，开发者从受支持终端启动 `movix --debug [PROJECT]`，终端能够看到同一诊断事件的更详细本机路径和过滤后的栈，但仍看不到 locals、secret、token、媒体内容、完整 Project/JSON 或 AI 原文。

Qt 未捕获异常会经过同一 Diagnostics redaction 出口，输出过滤后的信息后终止进程；它不调用正常 Workspace Close/Exit。Debug 启动终端的生命线失效是另一类 process effect：立即强退整个 Debug 进程，不等待 Workspace、任务或 Export，也不创建任何 fallback。

### 2.2 目标

1. 为 `--debug`、本地文件日志、Qt 未捕获异常和本地 Diagnostics 视图建立一个唯一的应用级边界。
2. 让一次进程运行中的事件具备可审计的临时关联，同时复用已有 tab/session/operation identity，不创造第二份业务真相。
3. 让终端、文件日志和本地 Diagnostics 视图都只消费同一个 redaction 出口的 projection。
4. 固定日志大小、轮转、外部删除、权限/磁盘降级、无遥测和错误终止边界。
5. 固定稳定 foundation、真实生产 consumer、原子接线门和删除条件。

### 2.3 非目标

- 不修改 `src/`、`tests/`、`pyproject.toml`、任何 `__init__.py`、`__all__`、API Map 或公共数量。
- 不创建 `utils.py`、`common.py`、万能异常层、第二入口、第二 Qt composition、双 owner、双 writer、兼容 adapter、fallback 或第二产品路径。
- 不改变 Core、Media、Project Storage、Export、Workspace、ProjectSession 或其他领域的错误类型、错误 code、Project、history、dirty、revision、Recovery、Workspace lifecycle 或已有 ID owner。
- 不改变 Project JSON、editing history、Recent、设置或 Recovery 关联；不持久化 Diagnostics run ID。
- 不实现 Linux Debug、诊断包、Save/Send、上传、遥测或自动崩溃报告。

## 3. 当前事实与设计输入

| 状态 | 事实 | 证据与影响 |
| --- | --- | --- |
| `VERIFIED` | Accepted baseline 的 GUI script 历史上为 `movix.ui.qt.application:main`；当前 `pyproject.toml` 与源码已指向并包含 `movix.application_entry` bootstrap/集成，001D7R 已定向接受其固定两跳 Windows 正式入口范围。 | Application Entry 文档、当前 `pyproject.toml` 与源码；两项人工 smoke 已通过，但不宣称完整 Debug、Linux 或 Product 完成。 |
| `VERIFIED` | 当前实现已包含 `movix.app` application-level Diagnostics runtime、redaction、file/terminal sink、Qt fatal bridge，以及 001F7 接受的受限 View/Details/Copy/Open Log Folder 产品面；完整 Product 闭环仍未实现。 | 当前 app modules、测试与本次 changeset；不能把受限实现扩大为完整 Product、Linux 或完整 Windows/PySide6 支持。 |
| `VERIFIED` | `ProjectStorageDiagnostic`、`MediaDiagnostic`、Core/Export/Preview 错误分别由对应领域/协调模块拥有。 | 当前 owner module、详细 Contract 和 API Map；app runtime 只能观察/投影，不能替换。 |
| `VERIFIED` | Workspace 架构已经把 application-global diagnostics 列为 global owner，并要求 per-tab error/attention/async summary 留在产生错误的 session/runtime owner。 | `MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md` §6–§7。 |
| `VERIFIED` | Qt 是唯一 composition 和视图投影边界；QWidget/QGraphicsItem 不是 Project、Workspace 或错误真相。 | ADR-0003、ADR-0005、Desktop UI Foundation。 |
| `VERIFIED` | A6/A8 只接受入口 argv/terminal effect 和运行中终端 fail-fast 的用户结果，不接受 Diagnostics event schema、sink API 或实现。 | Application Entry 文档 §14、Product RDI §6.6。 |
| `VERIFIED` | 当前实现已包含 Diagnostics runtime、redaction、file/terminal sink、Qt fatal bridge 与 001F7 受限 View/Details/Copy/Open Log Folder；001E1 的轮转/保留/degraded/fatal composition 和 001F5 package-aware provider 保持 Accepted。手动清理和完整 Product 闭环仍未完成。 | 当前代码、聚焦测试、Product §10 与 §24；不能把局部实现接受宣称为完整 Product 完成。 |

因此，B2/001C3 设计只收口既有 application-global owner 空位，不把底层诊断值提升为公共 app error；当前 lifecycle/fatal-only 已接线事实与验证范围由 §21 的 001E1 REVIEW 单独登记。

## 4. 唯一 owner 与依赖边界

### 4.1 Owner 矩阵

| 能力 | 唯一 owner | 允许拥有 | 明确不拥有 |
| --- | --- | --- | --- |
| application-level Diagnostics runtime | `movix.app` application-global runtime | 一次进程 run、临时 event envelope、redaction policy、sink registration/lifecycle、日志目录/轮转/降级状态、当前 run 的有界只读 view projection | Core/Media/Storage/Export 错误语义、Project、Project JSON、history、dirty、revision、Recovery、Workspace Close/Exit、Qt 对象、Win32 终端调用 |
| 领域错误与诊断事实 | Core、Media、Project Storage、Preview、Export 及各自既有 owner | 原有 typed result、error code、错误详情和业务 identity；按既有契约产生结果 | app-level event schema、日志写入、redaction、终端输出、Diagnostics view |
| tab/session/runtime/operation identity | `Workspace`、每标签 `ProjectSession`、对应 runtime/operation/job owner | 已有 identity、revision、origin 和状态；提供只读关联值 | 新建或重分配 Diagnostics identity；按 current tab 改写原始 origin |
| `--debug` argv、Debug profile、终端连接与生命线 | `movix.application_entry`（A6/A8/001D6R Accepted 设计中的 Qt-free bootstrap） | argv 解析、一次性 Debug profile、Windows 固定两跳 discovery、显式 terminal PID attach、受限 stdout/stderr effect、终端失效后的立即进程强退 | 错误、日志、Diagnostics event、Project、路径、Window、Workspace、Router、任务、正常生命周期；不拥有任意祖先遍历或进程 metadata 持久化 |
| Qt fatal uncaught-exception bridge | 唯一 `movix.ui.qt.application` composition root 内的 Qt adapter | 在 Diagnostics runtime 建立后、首个窗口 `show()` 前安装一次；将 `sys.excepthook` 作为 Python/PySide 未捕获异常输入适配器，将可选 `threading.excepthook` 和 `QApplication.notify` 补充输入汇入同一 bridge；统一交给 runtime redaction、一次有界 sink dispatch 和唯一 process terminator | bootstrap、第二异常层、第二 event schema/redaction/termination、泛化 typed domain failure、抓取 Widget 文本、调用 Workspace Close/Exit；不调用旧 hook 输出 raw traceback |
| Diagnostics view | `movix.ui.qt` 视图 adapter | 显示 app runtime 的纯值 projection，发出只读 Details/Copy/Open Log Folder intent | 读文件日志作为第二真相、保存 Project、修改 history/dirty、持有错误或任务状态 |
| File log sink | `movix.app` Diagnostics runtime | 活动文件、历史文件、轮转、实际目录扫描、清理和 logging degraded 状态 | Recovery、cache、proxy、report、Project 文件或任何网络发送 |
| Terminal sink | `movix.app` runtime 注册的 sink；底层连接/强退由 `movix.application_entry` 提供 | 把已 redacted projection 写入已经建立的启动终端；写入失败向 terminal effect 交付失效结果 | 附着/重附着父终端、创建控制台/窗口、文件 fallback、正常 Close/Exit |

模块文件位置不改变 owner：例如 `ProjectStorageDiagnostic` 虽位于 `movix.app.project_storage`，仍是 Project Storage 错误/诊断事实；它不是 application-level Diagnostics event owner。

### 4.2 依赖图

```text
movix.application_entry
    argv / --debug / terminal effect
             │  one-shot profile + opaque terminal capability
             ▼
movix.ui.qt.application  (唯一 Qt composition root)
    ├── 创建并注入 movix.app Diagnostics runtime
    ├── 安装一次 Qt Diagnostics bridge
    ├── 安装/移除 Diagnostics view sink
    └── 创建既有 QApplication / WorkspaceWindow / Workspace / Router
             │
             ▼
movix.app Diagnostics runtime
    ├── redaction pipeline
    ├── file log sink
    ├── terminal sink (仅 Debug)
    └── current-run bounded view projection
             ▲
             │  app adapters 只转交既有 typed result / origin
             │
Core / Media / Project Storage / Preview / Export / Workspace owners
```

`movix.app` 的 runtime 只使用 Python 标准库和已有 app/domain 公共纯值；不得导入 PySide6、PyAV 或 GUI module。Windows local-data provider 可以在 `movix.app` 的私有边界使用标准库 `ctypes` 访问 OS Known Folder；它不是 `movix.application_entry` 的 Debug terminal API，也不拥有 Win32 window/terminal effect。`movix.application_entry` 只使用 A6/A8/001D6R 允许的标准库和受限 Windows `ctypes`；001D6R 的新增 Win32 permission 仅限 `CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle`，且 `OpenProcess` 只允许 `PROCESS_QUERY_LIMITED_INFORMATION`。它把一个一次性、进程内的 Debug profile/terminal capability 交给既有唯一 composition；snapshot、三进程 metadata 和目标 handle 不进入 runtime sink。这个 handoff 不改变 A6 的 `main(argv)` 目标、A8 的 fail-fast 结果或用户可见的 `[PROJECT]` 语义；具体私有调用形状由 Application Entry Contract §14.3/§14.9 锁定，不成为公共 API、环境变量或持久设置。

### 4.2.1 001C1 private handoff（`DECIDED`）

`movix.application_entry` 在 Qt 前完成 argv 解析和 A6/A8/001D6R terminal effect；成功后在同一调用栈中创建一个私有、一次性、进程内 handoff，并只把它交给 `movix.ui.qt.application:main`。handoff 不是环境变量、`sys.modules` 注册表、Project 设置或持久对象，不能被第二个 composition 获取。

handoff 的最小语义为两个不公开的 capability：

- 一次性 `DebugProfile`：仅表示本次调用显式启用了 Debug；不携带 Project、路径、设置、history、dirty 或可跨重启的 identity。
- 不透明 `TerminalCapability`：只提供已经建立的终端可写性确认、redacted bytes 写入和 A8 force-exit 交接；不提供父终端附着、窗口、Project 或 raw exception 数据。

Qt-free bootstrap 完成 terminal effect 后延迟导入 Qt，并调用同一个 `movix.ui.qt.application:main(forwarded_argv, _bootstrap_handoff=handoff)` 一次；`_bootstrap_handoff` 是私有 keyword-only 参数，不进入 package `__all__`、API Map 或 GUI script 公共形状。Qt composition 在创建 QApplication、Diagnostics runtime 或 Window 前调用 handoff 的一次性 consume；重复 consume、重复注入或把同一 capability 交给第二个 runtime 都是 program/invariant failure。无 `--debug` 时不建立 TerminalCapability，普通模式直接沿用同一 `[PROJECT]` 语义；Debug 启动失败时不导入 Qt。

### 4.3 启动、运行与结束顺序

1. 普通 `movix` 不执行 Debug terminal effect；Debug `movix --debug [PROJECT]` 先由 bootstrap 解析 argv 并按 A6/A8/001D6R 的固定顺序建立两条可写流，失败则在 Qt import 前非零退出。
2. terminal effect 成功后，bootstrap 只调用同一个 Qt composition root 一次，并把一次性 Debug profile/opaque terminal capability 交给该 root；不创建第二 QApplication、Window、Workspace、Router 或 event loop。
3. composition root consume 一次性 handoff；随后在首个窗口 `show()` 前创建 app Diagnostics runtime，由同一个 runtime-owned provider 确定 Windows local-data/log directory，启动 file sink，并建立一次 `diagnostics_run_id`。
4. Diagnostics runtime 建立后，composition root 在首个窗口 `show()` 前安装一次 Qt fatal uncaught-exception bridge，并登记/保存先前 Python hooks；随后 Workspace、Theme、Window 和现有生命周期继续按既有顺序创建。bridge 安装失败属于启动失败，不创建半接线的 view 或第二 runtime。
5. 领域 app adapters 和 Qt bridge 只向 runtime 投递输入；runtime 先 redaction，再向已注册 sink fan-out。view 只消费纯值 projection。
6. 普通关闭仍先完成既有 Workspace `CLOSED` 和 terminal close effect，再由 composition root 结束 runtime sink；Diagnostics 不改变 Close/Exit 事务。Fatal exception 和 terminal loss 都跳过这个正常结束顺序。

## 5. 一次运行与事件关联

### 5.1 Run identity

Diagnostics runtime 创建一次进程级 `diagnostics_run_id`，并为每个事件分配当前 run 内单调递增的 `event_ordinal`。二者都是 runtime 的临时关联值：

- 只在当前进程和其本地日志生命周期中使用；不写入 Project JSON、history、dirty、settings、Recent 或 Recovery。
- 不替代 `tab_id`、`session_id`、`runtime_id`、`operation_id`、Export job identity 或任何既有 owner 的 revision。
- 不跨工程、跨进程、跨重启建立身份；历史日志中的 run 值不能成为恢复或业务查询依据。
- bootstrap 在 Qt 前失败时尚未创建 Diagnostics run；argv/terminal effect 失败是 A6/A8 的 process-entry 结果，不伪造 Diagnostics event。

### 5.2 Optional origin correlation

事件可以携带已有 owner 已经发行的只读关联值：`tab_id`、`ProjectSession.session_id`、对应 `runtime_id`、`operation_id` 或既有 job identity。关联值的规则是：

1. 在事件产生处从 exact owner snapshot/origin 复制，不能从当前 Qt tab、`QWidget`、标题或当前 index 推断。
2. 事件没有关联值时保持 application-global；不能为了填字段新建 Project、Workspace、operation 或诊断 identity。
3. tab 关闭、切换、stale 或迟到 callback 不重定向到 current tab；若原 owner 合法投递，保留原 origin；若 owner 按既有契约丢弃，则 Diagnostics 不伪造事件。
4. 对外显示使用本次 run 内的 `Project-A`、`Media-03`、`Output-02` 等别名；别名只由 redaction layer 维护，不能变成跨 run 或跨工程身份。

### 5.3 设计事件 envelope

以下是 private foundation 的最小语义，不是当前 DTO、错误类型或公共 API：

| 字段族 | 语义 | owner 规则 |
| --- | --- | --- |
| run/ordinal/time | `diagnostics_run_id`、`event_ordinal`、本地记录时间 | run 由 Diagnostics runtime 生成；Project 时间仍由 Core `Time` 拥有，不能用诊断时间替代。 |
| source/origin | `core`、`media`、`project_storage`、`preview`、`export`、`workspace`、`qt` 或 `application` 及 optional origin refs | source owner 保留错误/状态真相；runtime 只记录来源和只读关联。 |
| kind/severity | typed result observation、diagnostic observation、logging state、Qt uncaught exception 或 process effect observation | 不把所有事件折叠成一个 `AppError`；未知异常保持 unknown。 |
| stable category | 原 owner 的 code/category 或 Qt/application 的稳定边界类别 | runtime 不翻译成第二份领域错误枚举。 |
| safe message/detail | 通过 redaction 后的受限说明 | raw exception/provider text 只在 transient input 中存在，不能直达 sink。 |
| stack | 仅未知 Qt/program exception 的 filtered stack | frame locals、locals 值、secret 和 token 永远剔除；debug 只允许完整本机 frame path。 |
| correlation | 可选既有 tab/session/runtime/operation/job identity | 只复制 owner 已有值，不发明业务 identity。 |

## 6. 单一 redaction 出口与三个 sink

### 6.1 Redaction pipeline

所有生产输入先进入 `movix.app` runtime 的单一 redaction pipeline；任何 sink 不得接收 raw exception、raw provider response、raw path 或未过滤 details。pipeline 的顺序固定为：

1. source adapter 只提交既有 typed result/error、稳定 category、origin refs 和必要的受限文本；不提交 Project snapshot、媒体帧或 Qt Widget 文本。
2. runtime 对异常/错误文本执行 secret/token/credential/cookie/header/API-key 和已知敏感模式剔除；无法证明安全的字段丢弃或归为受限类别。
3. 路径对象进入本 run alias registry。产品默认使用别名、扩展名、脱敏 basename 或必要父目录尾部；完整用户目录和完整父路径默认隐藏。
4. stack 只保留模块/函数/行号等过滤后的结构；不保留 frame locals、source locals、repr 中的 secret 或媒体内容。
5. 生成按 sink profile 的纯值 projection，再投递给 sink。sink 只能选择 projection 中允许的字段，不得重新读取 raw input 或自行实现另一套 redaction。

### 6.2 Sink output matrix

| Sink | 正常输出 | 允许的 Debug 额外信息 | 永远禁止 |
| --- | --- | --- | --- |
| Debug terminal | 稳定 category、过滤消息、run/ordinal、既有 origin 的脱敏关联 | 本机完整路径、过滤后的 stack；只在显式 `--debug` 且启动终端仍可写时开启 | locals、secret、token、credentials、媒体内容、完整 Project/JSON、AI 原文/未接受候选；不自动持久化或上传 |
| File log | 版本/build、平台、稳定 category、事件时间、脱敏 aliases、任务/磁盘状态、受限消息和 alias 化 stack | 不复制 terminal 的完整路径 projection；Debug 不改变 `OPEN-014` 日志来源或脱敏政策 | 完整路径、媒体内容、完整 Project/JSON、AI 原文、provider raw text、secret/token；不写网络 |
| Local Diagnostics view | 产品默认的版本/platform/capability、稳定错误、任务摘要、磁盘/log 状态、时间和脱敏关联 | 当前会话对单一对象主动打开 Details 时可按 `OPEN-014-P` 展开完整本地位置和已过滤受限错误；该动作不改变 Copy 权限 | 默认完整路径、raw log、secret/token、媒体/Project/AI 内容；Widget 文本不反向成为 event truth |

Debug terminal 的完整路径许可只属于该 terminal projection；它不提升 file log、Copy Summary 或 Local Diagnostics 默认输出的路径深度。`Copy Diagnostic Summary` 永远重新请求 product-redacted projection，不复用用户曾打开的 Details 或 Debug terminal projection。

### 6.2.2 `001E2` 固定收录与无详细度配置

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted` 将生产 file sink 的默认收录固定为最小的结构化集合：每次 runtime 成功启动与正常结束各保留一个 lifecycle projection；唯一 composition-owned fatal bridge 实际触发时，最多投递一次有界、redacted 的 fatal projection；本节已经由 Product 锁定的版本/能力、稳定类别、任务/磁盘状态和既有 owner typed observation 只能经同一受限 projection 进入 sink。当前实现以前两类私有输入为证据；本政策不把任何一类提升为公共事件 API，也不把“可供排障”解释为泛化收集授权。

source adapter、标准库 `logging` 适配或 terminal sink 都不得成为自由文本入口。内部 bootstrap/wiring、terminal discovery、sink 实现细节、trace、未明确接受的 owner 事件、raw provider/OS 文本及临时支持信息必须在生产收录前被拒绝；§6.3 的领域 observation 规则只描述已经由 Product/Contract 单独接受的来源，不授予新增持久化类别。普通 file log 的 event admission、目录、大小、轮转、保留和降级与是否带 `--debug` 无关。

本产品不提供用户日志级别配置文件、设置页、环境变量、持久化 Debug 偏好、第二命令或第二 writer。`--debug` 只把同一已接纳事件的 sink-profile projection 写到已建立且仍健康的终端；它可以使用 A6/`RDI-REQ-078` 已允许的终端路径/过滤栈详细度，但不增量写 file log，也不回灌 terminal 文本。future support capture、诊断包、额外 source class、扩展 trace 或可调详细度均为 `DEFERRED`，必须单独评审数据类别、redaction、retention、explicit user action 与退出条件。

### 6.2.1 Copy Diagnostic Summary 的预览与提交边界

`Copy Diagnostic Summary` 是显式的本地分享动作。生成剪贴板内容前，Qt view 必须先展示本次 product-redacted projection 的预览，至少列出：

- 数据类别：版本/平台、能力、稳定错误、相关任务或磁盘状态、时间和关联别名；同时说明是否包含文件名、路径、AI 意图、服务错误或 Project 片段。
- 归属：已有 owner 提供的工程、标签、任务或 operation 关联；没有关联时明确显示 application-global，不能按当前 tab 猜测归属。
- 路径深度：本次 Copy projection 实际使用的无路径、会话别名加扩展名或脱敏 basename 深度；完整路径不属于 Copy 许可。

预览显示后必须等待用户明确确认或取消。确认后才允许向 `QClipboard` 写入一次已经完成 redaction 的文本；取消发生在写入前时，不调用剪贴板写入，不产生文件、终端、网络、Project/history/dirty/revision、Recovery、Details 权限或新的 Diagnostics 事件副作用，只关闭一次性预览并回到发起视图。Copy 写入失败时报告独立的 typed 失败，不以 raw、Details、terminal、文件或网络 fallback 代替；redaction projection 不可用时同样 typed blocked，不得扩大路径或数据类别。

| 状态 | Copy Diagnostic Summary 结果 | 不变量 |
| --- | --- | --- |
| 正常确认 | 用户确认预览后写入单一 product-redacted 文本 | 只发生 QClipboard side effect；不修改 Project、history、dirty 或 revision |
| 写入失败 | 剪贴板写入失败，视图显示独立失败并允许按既有 UI 路径重试 | 不回退到 raw/Details/terminal/文件/网络；原 owner 与工程状态不变 |
| 取消 | 写入前取消并返回发起视图 | 不写 QClipboard，不产生日志/事件或其他 runtime、Project、网络副作用 |
| 能力降级 | preview 或 redaction projection 不可用时 typed blocked | 不伪造可复制内容，不扩大授权，不改变领域结果 |
| 隐私 | 预览与最终文本使用同一 product-redacted projection | Details 或 Debug terminal 的完整路径许可不能流入 Copy |

### 6.3 既有 domain error 的投递规则

- Core、Media、Project Storage、Preview 和 Export 的 typed failure/rejection/degraded result 仍由原 owner 返回；app adapter 在不改变原值的前提下投递一次 observation。成功/失败/取消/`stale` 的 Project、history、dirty、revision 变化完全遵守原 Contract。
- `ProjectStorageDiagnostic`、`MediaDiagnostic` 等原有结构可以继续被其领域 consumer 使用；它们不能绕过 redaction 直接写文件、终端或 view，也不能被 runtime 重新导出为 `movix.app` 的第二个错误类型。
- 标准库 `logging` 若在后续成为 runtime 的输入 adapter，也只能接纳已由 Product/Contract 单独接受的结构化来源；它不是自由文本、内部 wiring 或可调 verbosity 的生产入口。生产模块不得自行安装 file/terminal handler；application composition 只安装一个由 runtime 拥有的 app logging boundary，并让所有记录经过同一 redaction pipeline。
- Qt view 只投影 app/runtime snapshot 和 domain 已提供的纯值；不能通过读取 QLabel、QTextEdit、QGraphicsItem 或 dialog 文本来生成 Diagnostics event。

## 7. Sink 生命周期、日志政策与降级

### 7.1 File log lifecycle

File sink 使用独立于 Project 目录和当前工作目录的 application-local log directory；目录由 `movix.app` Diagnostics runtime 的私有 provider 提供，`Open Log Folder` 和 file sink 使用同一个实际目录。

Windows 的 `001C1` 目录规则固定为：provider 通过标准库 `ctypes` 调用 `SHGetKnownFolderPath(FOLDERID_LocalAppData)` 取得当前用户的 OS local application-data 根，再使用稳定的产品相对路径 `Movix\\Logs`。最终实际目录是该 Known Folder 下的 `Movix\\Logs`，不按 Project、当前目录、`TEMP`、`Path.home()`、Roaming data、Program Files、网络路径或 Debug terminal 推导，也不读取环境变量作为替代来源。provider 创建并验证该目录后，把同一份已解析 `Path` 交给 file sink 和 `Open Log Folder` shell effect；Qt view 不自行重算路径。

目录建立/可写验证必须在该目录内完成：确认路径为绝对目录，`mkdir(parents=True, exist_ok=True)` 成功，目录是 directory，并完成一次有界的 create/write/flush/delete probe。Known Folder API 返回空值或非法路径、目录创建/验证失败、ACL 拒绝、磁盘不足、目录被替换或后续重新建立失败，均进入 `logging degraded`，保留明确的 directory-unavailable/permission/disk/repair reason；不改用 Project 目录、当前目录、临时目录、终端或网络，也不把失败伪装成无日志成功。日志失败不阻塞 Project、Save、Recovery、Preview 或 Export；Debug terminal 若仍健康只能继续其独立的已授权 sink 输出，不能充当 file sink fallback。

`Open Log Folder` 只消费 runtime 当前持有的这一个实际目录。目录已确定且可由系统打开时，成功结果只表示系统打开该目录；尚无日志、外部删除活动/历史文件和目录重建都仍针对同一路径重新扫描。目录无法确定、创建或验证可写时，Open action 返回独立 typed failure/Retry，不向任意路径调用 OS shell；系统打开失败同样只报告该 shell failure。没有第二 directory provider、第二 file writer 或 Widget 推断路径。

固定 Product 数字沿用 `OPEN-014-S`：

- 一个活动日志文件最多 `10 MiB`。
- 活动文件加历史文件总量最多 `200 MiB`。
- 历史文件最长保留 `30 天`。
- 最多保留 `20` 个历史文件；达到文件大小或新应用会话时轮转。
- 总量、期限或历史数量任一先到，按实际目录中的最旧历史清理；活动文件正在使用时不得直接删除。
- 活动文件与历史文件分别表达。异常退出留下的残缺文件只能标记为 incomplete/partial，不能冒充完整历史日志。

runtime 不把索引当作文件真相：

1. 外部删除历史文件后，下一次扫描把它视为不存在，数量和占用按实际文件重新计算。
2. 外部删除活动文件后，runtime 尝试在同一目录重新建立活动文件；成功则继续记录，失败则进入 `logging degraded`，不改用 Project 目录、临时路径、终端或网络 fallback。
3. 新会话轮转或活动文件达到上限时，先保护当前活动 writer 的边界，再创建新的活动文件；权限、占用、磁盘不足或 rename/创建失败不得宣称轮转成功。
4. 用户手动清理先展示历史数、总占用、活动文件和预计释放量；只删除历史，并请求轮转活动文件。活动文件无法轮转时保留它，已删除历史保持已删除，结果诚实为 partial。
5. 清理取消只停止尚未执行的删除/轮转步骤；已完成的文件系统删除不回滚，也不影响 Project 或 Workspace。清理操作本身不进入 Project history。

### 7.2 Logging degraded

`logging degraded` 是 Diagnostics runtime 的 sink 状态，不是业务错误，也不是 Workspace 状态。进入降级的原因至少可区分目录不可写、磁盘不足、活动文件占用、历史清理失败、外部删除后重建失败和轮转失败。

降级顺序固定为：

1. 停止低价值详细事件和无界重试，保留仍能安全写入的关键稳定错误；不因日志失败阻塞或重试 Project、Save、Recovery、Preview、Export。
2. Local Diagnostics view 仍可显示降级状态；若当前 view sink 可用，使用同一 redaction pipeline 显示原因和 Retry/清理结果。
3. File sink 恢复时只从新事件继续写，不能补写未经 redaction 的 raw 历史；历史文件和目录实际状态重新扫描。
4. 普通 `movix` 和 Debug 的普通 file logging degraded 都不改变业务正确性。只有 A8 已接受的 Debug terminal life-line failure 触发进程强退。

## 8. Qt 未捕获异常与 Debug 终端生命线

### 8.1 Composition-owned fatal uncaught-exception boundary（`001C2 = DECIDED`，由 `001C3` REVIEW 接受）

本节显式登记 `REOPEN DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 3`，并以 `SUPERSEDE notify-only/deferred WITH composition-owned fatal uncaught-exception boundary` 替代旧 Frontier 3。Frontier 1、Frontier 2 的 `DECIDED` 结果不变；`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 已接受三项 Frontier 的最终组合。本节只收口未知未捕获异常的输入、投递和终止边界，不授权源码、测试、打包配置、公共 API、提交或发布。

唯一 `movix.ui.qt.application` composition root 在 Diagnostics runtime 建立后、首个窗口 `show()` 前安装一次 fatal bridge。bridge 的输入适配器和 owner 关系固定如下：

| 输入适配器 | 作用 | 边界 |
| --- | --- | --- |
| `sys.excepthook` | Python/PySide 未捕获异常的输入适配器 | 属于同一 composition-owned bridge，不属于 bootstrap；不创建 `AppError`，不调用先前 hook 输出 raw traceback |
| `threading.excepthook`（如使用） | 未知 worker 未捕获异常的可选输入适配器 | 进入同一 bridge、同一 event schema、同一 redaction 和同一 process terminator；不得建立第二路线 |
| `QApplication.notify` | event-delivery/application boundary 的补充输入适配器 | 可捕获部分 event/timer boundary；只能把未知异常送入同一 bridge，不得成为 signal callback 覆盖的唯一机制 |

bridge 只接收真正未捕获的未知异常。Core、Media、Project Storage、Preview、Export、Workspace 和其他领域 owner 已按契约处理的 typed success、failure、rejected、cancelled、degraded 或 `stale` 结果不进入 fatal bridge，也不被转换为 `AppError`。bridge 不包装每个 Widget、slot、signal 或 callback 的 `except Exception`。

Fatal dispatch 生命周期固定为：

1. Diagnostics runtime 建立后，bridge 保存先前 `sys.excepthook`，并在实际使用 `threading.excepthook` 时一并保存其先前值；安装和 bridge registration 各 exactly-once。旧 hook 只用于正常结束时恢复，fatal 路径永不调用它。
2. 任一输入适配器把未知异常交给 bridge 后，bridge 保持 unknown 分类，记录受限 source/category/origin 的 transient input，不创建第二事件 schema。
3. bridge 使用一次性 fatal latch；如果 `notify` rethrow、PySide wrapping 或 hook recursion 使同一异常再次到达，后续输入不再 dispatch、不再调用旧 hook，也不形成第二终止路线。runtime 先执行唯一 redaction，再向当前可行 sink 做一次有界、非重试投递；terminal、file 和 view 只接收各自允许的 redacted projection。不会输出 raw traceback，也不会因一个 sink 失败建立 fallback 或第二 sink writer。
4. 有界投递完成后，bridge 交给唯一 composition-owned private process terminator，强制终止进程；不调用旧 hook、`QApplication.quit()`、Workspace Close/Exit、Save、Recovery、任务等待或其他正常生命周期路径，不吞异常后继续 event loop。fatal dispatch 和 process termination 各 exactly-once。
5. bridge 递归、redaction 失败或 sink 再次抛错时立即进入安全强退；安全强退不输出 raw 异常、不调用旧 hook、不重试、不建立 fallback，也不继续 event loop。该失败路径不产生第二异常层或第二终止路线。
6. 只有正常 `QApplication.exec()` 结束时，composition 才 exactly-once 移除 bridge，并 exactly-once 恢复此前保存的 Python hooks；fatal 进程不进入正常移除/恢复流程。

本机隔离 offscreen 探针（只临时替换 `sys.excepthook`，不写仓库文件，也不代表实现完成）记录了 PySide6 `6.11.1` / Qt `6.11.1` 的三类同一输入：QTimer 默认 callback、direct signal、queued signal 各产生一次 `RuntimeError` hook input，均带 traceback；仅记录 hook 后 event loop 仍继续。独立 `notify` 探针只观察到部分 event/timer-event 路径，不能覆盖三类 callback。因此 `notify` 是同一 fatal bridge 的补充入口，`sys.excepthook` 是 Python/PySide 未捕获输入适配器，而不是 bootstrap 的万能异常层。

完整 `PySide6>=6.8,<7.0` 支持矩阵属于独立的产品完成/发布前验证门，当前状态为 `DEFERRED`。它不阻塞当前 foundation 或 consumer-ready 的设计边界；未通过隔离进程矩阵验证的 minor 版本不得宣称已经支持。版本门必须覆盖 event、timer、direct/queued signal、hook/bridge 安装与移除 exactly-once、统一 redaction 先于一次性 terminator、递归/失败安全强退、无 raw 输出、无 Workspace Close 和无 event-loop continuation。

### 8.2 Terminal life-line failure

`movix.application_entry` 负责 A6/A8/001D6R 的底层连接能力和 fail-fast effect；runtime 负责把已 redacted bytes 交给已经建立的 terminal sink。以下结果不可互换：

| 条件 | 结果 | 明确禁止 |
| --- | --- | --- |
| Debug 启动时两条流可复用，或固定两跳解析后显式 terminal PID 附着/重绑成功 | 进入唯一 Qt composition；terminal sink 可写 | 第二入口、第二 composition、创建新控制台/窗口、`ATTACH_PARENT_PROCESS` 直接父进程路线 |
| Debug 启动时 terminal effect 失败 | Qt import 前非零 program failure；尚未创建 Diagnostics run | 导入 Qt、写文件 fallback、伪造 Debug 已启动 |
| Debug 运行中确认启动终端不能继续输出 | 立即强退整个 Debug 进程；不等待或调用 Workspace/任务/Export 正常关闭，不伪造 `Workspace CLOSED` | 重附着、创建终端/窗口、file fallback、静默降级、继续 event loop |
| 普通 file logging degraded | 只显示本地 logging degraded，业务继续 | 把普通日志降级扩大成终端强退 |

终端生命线失效本身是 process boundary effect，不新增 `TerminalLostError` 领域错误，不写入 Project/history/dirty/Recovery，也不为“最后一条错误”建立第二份持久事件。A6/A8 的立即强退优先于任何正常 Close/Exit 或 sink cleanup。

## 9. 正常、失败、取消、降级与隐私状态矩阵

| 状态 | 触发/输入 | Diagnostics runtime 行为 | 外部副作用与 consumer 可见结果 | Project/history/dirty/revision | 取消/恢复/隐私不变量 |
| --- | --- | --- | --- | --- | --- |
| 正常 | typed success 或需要记录的稳定 application/domain event | 建立一次 run 关联，redact 后 fan-out 到可用 sink；view 只读更新 | file append、terminal output（仅 Debug）、当前-run view projection | 不改变；owner 的成功 commit 规则不变 | aliases 按 run 稳定；无网络、无 Project 内容 |
| 领域失败 | Core/Media/Storage/Preview/Export typed failed/rejected/degraded | 保留原 owner code/details 语义，记录过滤后的 observation；不把它改成 AppError | 用户看到原领域结果和 filtered summary；日志失败不吞掉原结果 | 按原 Contract：失败通常保持 Project/history/dirty/revision 不变，或按原领域规则 | 原始 provider text、路径、secret 先 redaction；不读 Widget 文本 |
| 取消 / stale / late | owner 取消、用户取消、operation stale 或 callback 被拒绝 | 只记录 owner 已合法投递的取消/拒绝观察；不重放、不补造事件、不换 current tab | 可记录低价值事件；不启动新 I/O，不产生第二 continuation | 完全按原 owner Contract；Diagnostics 不提交 history、不推进 revision | 取消不等于 error；原 origin 若存在则保留，不新建 correlation ID |
| 日志降级 | 不可写、磁盘不足、占用、轮转/清理失败、外部删除 | 停低价值详细记录，保留关键稳定错误；view 显示文字化 `logging degraded` | file sink partial/停写；view/terminal（若仍健康）可继续；Open Log Folder 仍报告准确结果 | Project、Save、Recovery、Preview、Export 继续正确 | 不删除 Recovery/cache/proxy/report；无自动网络发送 |
| 手动清理取消/部分失败 | 用户取消，或历史删除成功但活动轮转失败 | 保留已发生的实际删除，报告 partial；重新扫描真实目录 | 文件系统变化不可回滚；view 显示历史数/占用/释放量和失败原因 | 不改变 Project/history/dirty/revision | 活动文件不直接删除；不存在的外部删除不当作失败项 |
| Debug 启动失败 | argv 错误或 terminal effect 无法建立 | 不创建 Diagnostics run；按 A6/A8 返回非零 process result | 不导入 Qt，不建 file/view sink；仅允许入口边界的受限失败结果 | 不接触任何 Workspace/Project | 不创建控制台、窗口、文件 fallback 或第二入口 |
| Qt 未捕获异常 | 未知 Qt event callback/application boundary exception | 建立 fatal event，单一 redaction，有限投递后终止进程 | filtered terminal/file/view projection 尽力一次；不进入正常关闭 | 不保存 Project，不补 Recovery，不伪造 `Workspace CLOSED` | 禁止 locals/secret/token/media/完整 Project/AI；终止不等待正常 lifecycle |
| Debug terminal loss | 已运行 Debug 的启动终端不可继续输出 | 不走普通 logging degraded；不再重附着或补造 event | 立即强退整个 Debug 进程；不使用 file fallback | 不改变任何领域 owner 状态，未保存内容可能丢失 | A8 优先；不调用 Close/Exit，不网络发送 |
| 隐私边界 | 输入含本机路径、媒体、Project、AI、provider raw text、secret/token | 只把可证明安全的字段交给 profile projection；无法证明则丢弃/归类 | 三个 sink 各自只消费同一 pipeline 的允许 projection；Copy 永远 product-redacted | 不建立持久关联 ID 或第二 truth | Details 只影响当前本地 view；不扩大 Copy、Save/Send、AI、遥测或网络授权 |

## 10. 副作用边界与不变量

### 10.1 副作用前后

- 在任何文件、终端或 view side effect 之前，事件必须已经取得 source/origin 并通过 redaction；sink 不能在写入时回读 Project、Widget 或 provider。
- 文件 append/rotation/cleanup、terminal write、确认后的 QClipboard write 和 Open Log Folder 都是 Diagnostics/Qt shell side effect，不是 Project mutation；它们不进入 editing history，不改变 dirty 或 revision。Copy 取消在剪贴板写入前停止，不产生这些副作用。
- sink 失败只改变对应 sink/runtime 的可见状态。它不能回滚、阻塞、重试或接管领域 commit；领域 commit 失败也不能由 Diagnostics runtime 补写 Project 或 Recovery。
- 正常 application close 仍沿用 Workspace aggregate lifecycle。Fatal Qt exception 和 terminal loss 明确是非正常进程终止，不能补做正常 close 以制造绿色状态。

### 10.2 无遥测边界

本文所有 runtime、file log、terminal 和 local view 都是本地 sink。没有 HTTP、socket、上传、自动 crash report、静默遥测、诊断包或后台网络 retry；离线状态与 `RDI-REQ-056`、`RDI-SC-024` 一致。

## 11. Foundation、真实 consumer 与原子接线门

foundation 不得只服务测试。首批真实生产 consumer 和后续阶段如下：

| 阶段 | 单一目标与真实 consumer | 不提前做的事 | 下一门 / 删除条件 |
| --- | --- | --- | --- |
| 稳定地基 | 在 `movix.app` 建立 private runtime boundary、single redaction、stdlib logging input adapter、file sink lifecycle 和有界 current-run view projection。真实 consumer 是唯一 `movix.ui.qt.application` composition root 与既有 app/domain adapters，不是 test helper。 | 不改 GUI script，不切 `--debug` owner，不改 Project/schema/history/API Map，不实现 Qt view 产品入口。 | 进入 consumer-ready 前，必须有真实 composition 注入 runtime，且 file sink 受同一 redaction；没有真实 consumer 不得进入 `src/`。 |
| 消费者就绪 | `movix.application_entry` 提供 A6/A8/001D6R 已接受的一次性 Debug profile/terminal capability；Diagnostics runtime 建立后，Qt composition 在首个窗口 `show()` 前安装一次 fatal bridge，并让 Python/PySide hook、可选 worker hook 和 `notify` 补充入口都进入该 bridge；Storage、Workspace、Preview/Export 等真实 app paths 投递原 owner result。 | 不建立第二 exception layer、第二 terminal route、fallback handler 或 Widget text truth；Linux Debug 具体机制仍延期。 | 聚焦测试证明 exact owner/origin、redaction sink matrix、rotation/degraded、bridge/hook 安装与正常移除 exactly-once；完整版本矩阵是独立验证门，所有真实 consumer 准备好后才能 cutover。 |
| 原子接线 | 同一批把唯一 GUI script 接到 A6 的 Qt-free bootstrap 候选、把 Debug terminal sink 接到已有 terminal capability、把真实异常/typed result producers 接到 runtime，并删除旧直接输出/重复 handler。 | 不保留 direct-vs-bootstrap 双路、双 file writer、raw traceback fallback、第二 public entry 或兼容字段；不改变 A6/A8、唯一 Qt composition 或领域错误 owner。 | 扫描旧路线、双 sink、第二入口和 raw bypass 均为空；未达到此条件必须停止，不能以 foundation 通过代替接线完成。 |
| 产品闭环 | 正式 Windows `movix --debug [PROJECT]`、普通 `movix` 回归、本地 Diagnostics view、Copy Summary、Open Log Folder、权限/磁盘/外部删除/异常退出和隐私人工 smoke。 | 不宣称 Linux、诊断包、上传、遥测、完整 Recovery 或完整 Product 已完成。 | 只有自动测试、正式 `movix` 人工验收、离线和隐私扫描及战略复审均通过后，才可称对应 Product 范围完成；临时 sink/adapter/raw writer 同批删除。 |

必须删除的旧路线包括：任何直接向文件或终端写 raw domain/provider/traceback 的生产 handler、重复的 app-level redaction、从 Widget 文本拼 Diagnostics 的路径、第二日志 writer、测试专用 production entrance 和为暂时绿色保留的 fallback。既有 Core/Media/Storage/Export typed diagnostics 作为其领域事实继续存在，不因 app sink 接线而删除。

## 12. 验证、API 纪律与人工门

### 12.1 本设计的追踪闭合

| Product 结果 | 本文决定 | 关键验收输入 |
| --- | --- | --- |
| Local read-only Diagnostics | app runtime 拥有纯值 projection；Qt 只显示；不改 Project/history/dirty | `RDI-REQ-036`–`039`、`DIA-001`、`RDI-SC-016` |
| Copy Diagnostic Summary preview/取消 | Copy 前展示数据类别、归属和路径深度；确认后才写 QClipboard；取消不写剪贴板或产生其他副作用 | `RDI-REQ-040`、`054`–`055`、`DIA-002`、`DIA-003`、`RDI-SC-017`、`023` |
| Local log folder | 同一 redaction；实际目录由 app file sink owner 提供；失败独立报告 | `RDI-REQ-041`–`042`、`DIA-002`、`RDI-SC-018`、`030` |
| Log retention/degraded | runtime 独占 active/history/rotation/cleanup；10/200 MiB、30 天、20 历史；降级不影响业务 | `OPEN-014`、`DIA-004`、`RDI-SC-019`–`021` |
| Privacy/offline | sink profiles 共享单一 redaction；无网络/上传；完整路径只在许可 profile | `RDI-REQ-050`–`056`、`DIA-003`、`PRI-001`、`RDI-SC-022`–`024` |
| Debug normal/typed/unknown | A6/A8 单一入口和 terminal effect；app runtime 负责 filtered event，不拥有错误 | `RDI-REQ-067`–`079`、`RDI-SC-037`–`042` |

### 12.2 后续实现验证门

本段保留 B2 设计时定义的完整后续实现门。§21 的 001E1 已满足其中 lifecycle/fatal-only runtime、Windows 基础目录/轮转/保留/degraded、entry handoff 与当前 PySide6 6.11.1 fatal composition 的受限子集；下列 typed owner observations、view/Copy/Open Folder、手动清理/外部文件场景、完整版本矩阵和产品人工门仍未由 001E1 接受：

- `movix.app` 纯测试：run/correlation 不持久化、existing owner identity 保留、typed error/status matrix、single redaction 和禁止项扫描。
- Windows directory/file sink 测试：Known Folder `FOLDERID_LocalAppData` 解析、固定 `Movix\\Logs` 规则、目录 create/write/delete probe、ACL/磁盘/路径替换失败、10 MiB、200 MiB、30 天、20 历史、活动/历史边界、外部删除、占用、partial cleanup、cancel 和 actual-directory scan；`Open Log Folder` 必须断言与 file sink 使用同一 `Path`，不得使用 Project/cwd/temp/terminal/network fallback。
- app/Qt integration：一次性 handoff consume exactly-once、runtime 注入 exactly-once、view 只读 projection、Copy 预览/确认/取消（取消不写 QClipboard 或产生其他副作用）、Copy/Open Log Folder 失败不改变 Project。
- Windows entry/terminal tests：A6/001D6R 的 argv/Qt-before-effect 顺序、可写 Python 流、有效 OS console handles、固定两跳父子关系与创建时间、显式 terminal PID 附着、Qt 前失败以及 A8 运行中 terminal loss 的立即强退；扫描新增 permission 仅为六个允许 API，且不得以 offscreen 代替正式入口。
- Qt callback version gate：在 `PySide6>=6.8,<7.0` 实际声明支持的每个 minor 版本执行隔离进程契约测试，验证同一 fatal bridge 对 event、timer、direct/queued signal callback 的覆盖，`sys.excepthook`/可选 `threading.excepthook` 输入适配、`notify` 补充入口、安装/正常移除与 hook 恢复 exactly-once、redaction 先于一次性 terminator、递归/失败安全强退、event loop 不继续和 Workspace 不 Close。当前 `6.11.1` 只证明路线可行，完整版本矩阵仍 `DEFERRED`，不阻塞当前 foundation/consumer-ready 设计。
- 正式产品人工验收：`movix` 与 `movix --debug [PROJECT]`，至少检查普通模式无控制台语义、Terminal/Log/View 输出差异、异常终止不走 Close/Exit、权限/磁盘/外部删除、离线、敏感扫描和无 raw traceback 泄漏。

### 12.3 公共面纪律

本设计不新增、删除或重命名任何公共导入；候选 runtime、redaction、sink、event envelope、bridge、profile 和 capability 均不进入 package `__all__`、Package API Map 或公共数量。后续若必须公开独立可复用边界，须先建立其 owner Contract、真实 production consumer、公共导入测试和 API Map 同步；foundation 不得为了测试增加公共入口。

## 13. Deferred、Frontier、ADR 与停止线

### 13.1 `DEFERRED`

- Linux Debug 的终端发现、平台调用、成功/失败行为和验收：遵循 A6，留给未来 Linux 平台门。
- native launcher 的终端发现与 GUI-script 外壳变化：留给未来平台/launcher 门；不因 001D6R 建立第二入口或 native fallback。
- 诊断包、上传、遥测、自动崩溃报告、完整 Recovery/Diagnostics Product UI：遵循 `OPEN-084` 和 Product 后续门。
- 非 Windows local-data provider：留给未来统一平台门；不得在 Windows provider 失败时以跨平台猜测或 fallback 改变真实目录规则。
- 具体 Python private module、日志文件名和非 Windows 平台 API：留给实施 Contract；Windows `FOLDERID_LocalAppData -> Movix\\Logs`、private handoff 语义和失败结果已由 `001C1` 决定。
- 完整 `PySide6>=6.8,<7.0` 支持版本矩阵：`DEFERRED` 到独立产品完成/发布前隔离进程验证门；当前 `6.11.1` 只证明 composition-owned fatal boundary 路线可行，不得把未验证 minor 宣称为已支持，也不能以版本门未完成阻塞当前 foundation/consumer-ready 设计。

### 13.2 `FRONTIER`

`001C1` 已处理这三个实现前 Frontier：

| Frontier | 状态 | 收口结果 |
| --- | --- | --- |
| 1. `application_entry` 向唯一 Qt composition 传递 Debug profile/capability | `DECIDED` | Qt 前完成 terminal effect；通过一次性、进程内、私有 `_bootstrap_handoff` keyword 传递 Debug profile 和 opaque TerminalCapability；Qt root consume exactly-once；无环境变量、Project/持久设置、第二入口或第二 composition。 |
| 2. Windows application-local log directory | `DECIDED` | `movix.app` runtime-owned provider 只从 `FOLDERID_LocalAppData` 推导固定 `Movix\\Logs`，同一实际 `Path` 供 file sink 与 Open Log Folder；解析/创建/可写验证失败即 logging degraded，禁止 Project/cwd/temp/terminal/network fallback。 |
| 3. Qt 未知未捕获异常的 composition-owned fatal boundary | `DECIDED` | `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED`；`sys.excepthook` 是同一 bridge 的 Python/PySide 输入适配器，`threading.excepthook`（如使用）与 `QApplication.notify` 也只能进入同一路线；runtime 建立后、窗口 `show()` 前安装一次，统一 redaction 后一次有界投递并唯一强退。完整 PySide6 minor 版本矩阵 `DEFERRED` 到独立验证门，未验证版本不得宣称支持。 |

第三项的返修只改变 Frontier 3：`REOPEN DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 3`，并 `SUPERSEDE notify-only/deferred WITH composition-owned fatal uncaught-exception boundary`。版本矩阵仍是 `DEFERRED` 的独立产品完成/发布前验证门；它不重开 Frontier 1/2、A6/A8、Product、唯一 Qt composition 或领域错误 owner。

三项 Frontier 的 `DECIDED` 状态是 C1/C2 形成决定时的历史记录；当前正式接受状态由 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 拥有。该 REVIEW 不改变上述决定内容，也不授权实现、提交或发布。

### 13.3 ADR 判断

本批不新增 ADR。ADR-0003 已拥有 Workspace/per-tab/composition ownership，ADR-0005 已拥有 Qt adapter 与 Product/Contract authority，ADR-0006 已拥有首次发布前破坏性 cutover/兼容政策；本设计属于 `movix.app` 的应用 boundary 与现有 Architecture/Contract 的详细 owner 收口。只有未来要引入跨进程 Diagnostics protocol、发布后兼容义务或改变 A6/A8/唯一 composition 时，才重新评估 ADR 门槛。

### 13.4 安全停止线

如果实现或后续评审要求改变 A6/A8/001D6R 的终端结果、引入第二 Qt composition、让 `movix.application_entry` 成为错误/日志 owner、允许任意祖先遍历、读取完整路径/命令行/任意进程内容、持久化 snapshot/metadata、扩大 Win32 permission、让 Qt Widget 成为错误真相、改变 Core/Media/Project Storage/Export 的错误 owner，或无法让 terminal/file/view 共用同一 redaction 出口，必须停止当前路线，报告真实冲突并重新进入战略门；不得用 fallback、双 writer、双 owner 或兼容字段掩盖。

## 14. Accepted 结论

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B2 = Accepted`，正式接受前序 `DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B1` 的设计及本次两处追踪闭合。

本决定锁定：`movix.app` 是应用级 Diagnostics runtime、脱敏和 sink 生命周期的唯一 owner；`movix.application_entry` 只负责 A6/A8/001D6R 的 argv、固定两跳终端 effect 和 terminal fail-fast；Qt composition 只安装/投递边界；一次运行使用临时 run correlation，并只引用既有 owner IDs；终端、文件日志和 Local Diagnostics view 都经过同一 redaction；日志遵守 `10 MiB / 200 MiB / 30 天 / 20 历史` 和诚实降级；Qt uncaught exception 与 terminal loss 分别执行 filtered terminate 与 immediate force-exit；Copy Diagnostic Summary 必须在剪贴板写入前展示数据类别、归属和路径深度并允许取消，取消不得写剪贴板或产生其他副作用；首批 foundation 必须由真实 composition、domain adapters 和未来正式 Diagnostics view 消费。

该 B2 Accepted 设计结果本身仍不是实现完成；后续 001D7R 已接受固定两跳 Windows 正式入口，§21 的 001E1 已接受 lifecycle/fatal-only runtime/file/Qt composition并随本次 changeset 纳入本地 `v2`。Local Diagnostics view、Copy Summary、Open Log Folder、手动清理、typed domain/stdlib logging adapters 和完整 Product 闭环仍未完成。001E1 不改变 Product、公共数量、Project、history、Recovery、Workspace lifecycle、领域错误 owner 或现有 A6/A8/001D6R 决定；当前尚未发布。完整 PySide6 minor 矩阵继续延期，当前 6.11.1 证据不代表已验证整个 `PySide6>=6.8,<7.0` 范围。

## 15. `DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1` closeout

本节是实现前工程边界设计收口，保留形成决定时的历史状态 `DECIDED`；其 Frontier 1/2 已由 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 正式接受。该接受不是源码实现、公共 API、提交或发布授权。

### 15.1 目标与非目标

目标是让下一实现任务在唯一 Qt composition 下消费一次性 Debug handoff，在 `movix.app` 只使用一个 Windows application-local log directory，并为 Qt 未捕获异常保留一个可验证的窄边界和明确停止线。非目标是修改 Product、A6/A8 用户结果、Project/history/dirty/Recovery/Workspace Close/Exit、领域错误 owner、`pyproject.toml`、公共 API、日志格式 Contract、源码或测试。

### 15.2 正常/失败/降级/隐私矩阵

| 边界 | 正常 | 失败 | 降级 | 隐私与工程不变量 |
| --- | --- | --- | --- | --- |
| private handoff | `application_entry` 完成 terminal effect 后一次传给唯一 Qt root，root consume exactly-once | argv/terminal effect 失败则 Qt 前非零；重复 consume/injection 为 program/invariant failure | 不建立 handoff 时普通模式沿用 `[PROJECT]` | 不进环境变量、Project、settings、history、dirty、identity 或公共 API |
| Windows log directory | Known Folder `FOLDERID_LocalAppData` 下固定 `Movix\\Logs` 建立并验证；同一 Path 给 file sink/Open action | Known Folder/创建/写 probe/重建失败进入 `logging degraded`；Open 返回独立 failure/Retry | 停止低价值 file 记录，业务继续；Debug terminal 若健康只作为独立 sink，不是 file fallback | 不读 Project/cwd/temp/网络路径；日志继续走单一 redaction，不改 Project/history/revision |
| Qt unknown callback | 由 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED` 固定为 composition-owned fatal bridge；`sys.excepthook` 是同一 bridge 的 Python/PySide 输入，`notify` 只作补充，redact 后一次性 terminator | bridge 递归、redaction 失败或 sink 抛错立即安全强退；不调用旧 hook、不输出 raw、不继续 event loop | 完整 PySide6 minor 版本矩阵仍 `DEFERRED` 到独立验证门；未验证版本不宣称支持 | 未知保持 unknown，不转 AppError，不读 Widget 文本，不走 Workspace Close/Exit；typed domain failure 仍由原 owner 处理 |

### 15.3 下一实现任务门

首个实现任务只能在战略总对话复审并另行授权后开始。允许的生产 consumer 是唯一 `movix.ui.qt.application` composition root、`movix.app` Diagnostics runtime/file sink，以及 `movix.application_entry` 的同一 GUI script 前置 bootstrap；测试只能验证这些真实 consumer，不能成为候选 API 的唯一 consumer。

后续任务不得重新实现或替换已由 001D7R 接受的 001D6R 固定两跳 discovery、显式 terminal PID attach、permission 子集与 A8 handoff。001C1 handoff/Windows directory provider 与 001C2 fatal bridge 的 lifecycle/fatal-only 接线已由 §21 的 001E1 验证；剩余 typed adapters、view 与产品动作必须另行评审。完整支持版本矩阵仍是独立验证门，不得以未验证 minor 添加第二 exception layer、逐 slot wrapper、fallback 或第二入口。

## 16. `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2` closeout

本节只返修 001C1 Frontier 3，保留形成决定时的历史状态 `DECIDED`；其最终边界已由 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 正式接受。该接受不是源码实现、公共 API 或提交/发布授权。

### 16.1 保留项与替代项

- Frontier 1（private Debug handoff 到唯一 Qt composition）保持 `DECIDED`，不改变其一次性、进程内、无环境变量/持久设置、root consume exactly-once 语义。
- Frontier 2（Windows `FOLDERID_LocalAppData -> Movix\\Logs` provider）保持 `DECIDED`，不改变唯一实际 `Path`、probe 失败的 logging degraded 或无 fallback 语义。
- 显式登记 `REOPEN DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 3`。
- 显式登记 `SUPERSEDE notify-only/deferred WITH composition-owned fatal uncaught-exception boundary`。
- 完成历史登记为 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED`；该决定现已由 001C3 接受设计，并由 §21 的 001E1 接受当前 lifecycle/fatal-only 实现。完整版本支持、产品闭环和发布仍未完成。

### 16.2 唯一 fatal boundary

唯一 Qt composition 在 Diagnostics runtime 建立后、窗口 `show()` 前安装一次 fatal bridge。`sys.excepthook` 是该 bridge 的 Python/PySide 未捕获异常输入适配器，不属于 bootstrap，不创建 `AppError`，也不调用先前 hook 输出 raw traceback。若实现使用 `threading.excepthook`，它只能把未知 worker 异常转换为同一 bridge 输入，复用同一 event schema、redaction、bounded sink dispatch 和 process terminator。

bridge 只接收真正未捕获的未知异常；typed domain failure、cancel、degraded、stale 和正常业务结果继续由原 owner 处理。未知异常保持 unknown，经过唯一 redaction 后向可行 sink 各投递一次且有界，随后执行唯一 process terminator 强退。bridge 递归、redaction 失败或 sink 抛错立即安全强退，不输出 raw、不调用旧 hook、不重试、不建立 fallback、不继续 event loop，也不调用 Workspace Close/Exit、Save、Recovery 或任务等待。安装、正常移除、fatal dispatch 和 process termination 均 exactly-once；正常 event loop 结束时恢复先前 hooks。

`QApplication.notify` 只能作为同一 bridge 的补充入口，不能成为 signal callback 覆盖的唯一机制；禁止逐 Widget/slot/callback 包装 `except Exception`，禁止第二事件 schema、第二 redaction、第二终止路线或万能异常层。

### 16.3 版本门与证据边界

隔离 offscreen 探针已验证当前 `PySide6/Qt 6.11.1` 的共同 hook 输入：QTimer 默认 callback、direct signal、queued signal 各到达同一临时 `sys.excepthook`，且 hook 输入包含 traceback；探针未安装 fatal bridge，因此 event loop 继续是预期观察结果。独立 `notify` 探针只证明部分 event/timer-event 边界可见，不能替代同一 hook 输入。

当前证据不证明整个 `PySide6>=6.8,<7.0` 支持范围。完整 minor 版本矩阵是独立产品完成/发布前验证门，状态为 `DEFERRED`；它不阻塞 §21 对当前 6.11.1 lifecycle/fatal-only 接线的实现接受，但未验证的 minor 不得宣称已支持，也不得据此宣称 Product 完成。

## 17. `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3` Accepted 登记

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted`，正式接受以下实现前设计边界的最终组合：

- `DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 = DECIDED` 的 Frontier 1/2：一次性 private Debug handoff，以及 `FOLDERID_LocalAppData -> Movix\\Logs` 的唯一 Windows application-local log directory 规则。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED` 的 Frontier 3：由唯一 Qt composition 安装并拥有的单一 fatal uncaught-exception bridge。

C1/C2 的 `DECIDED` 文字继续作为形成决定时的历史记录，不改写为当时已经 `Accepted`。当前有效接受状态只由本 REVIEW 登记；它保持 `movix.app` 的唯一 Diagnostics runtime/redaction/sink lifecycle owner、A6/A8 的 application-entry process effect、领域错误 owner、单一 composition、单一 redaction、一次有界投递与唯一强退不变。

该 001C3 Accepted 仅关闭文档级设计复审；后续 001D7R 已接受固定两跳正式入口，§21 的 001E1 已接受 lifecycle/fatal-only Diagnostics runtime/redaction、file/terminal sink 与 Qt bridge。Local Diagnostics view、Copy Summary、Open Log Folder、手动清理、typed domain/stdlib logging adapters 和完整产品入口仍未完成。`view sink` 仍是设计边界，不把它写成已有 dirty 产品实现；不新增公共 API/API Map，不改变 Project、history、dirty、Recovery 或 Workspace lifecycle。完整 `PySide6>=6.8,<7.0` minor 矩阵继续是独立 `DEFERRED` 产品完成/发布前验证门。

## 18. `REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R` Accepted 登记

`DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 继续保留为形成决定时的历史记录；`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 正式接受 Windows launcher discovery 修订。该 REVIEW 只 `REOPEN` A6 的 Windows terminal discovery 与 Win32 permission 子集，A8 的运行中终端失效立即强退保持不变；Local Diagnostics runtime 仍不拥有终端发现、父子关系、进程 metadata 或 AttachConsole。

固定顺序为：可写 Python 流 -> 有效 OS console handles -> 固定两跳解析 -> `AttachConsole(explicit terminal PID)` -> 重新验证和重绑两条流。固定两跳仅为当前 Python -> 直接父 `movix.exe` -> launcher 直接父进程；只验证 launcher basename、两条父子关系及 `terminal <= launcher <= Python` 创建时间，不读完整路径、命令行或任意进程内容，也不任意遍历祖先。`CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle` 是新增许可的完整集合，`OpenProcess` 只允许 `PROCESS_QUERY_LIMITED_INFORMATION`。snapshot 和三进程 metadata 只在内存中瞬时使用，不写日志、Diagnostics、Project、文件或终端；目标 process handle 保持到显式 `AttachConsole` 调用完成后再关闭，但不宣称完全消除竞态。

本登记 `SUPERSEDE` `AttachConsole(ATTACH_PARENT_PROCESS)` 直接父进程路线，不增加第二入口、fallback、第二 sink 或第二 Diagnostics owner。native launcher 与 Linux Debug 继续 `DEFERRED`，不建立 ADR。后续 001D7R 已接受该固定两跳正式入口实现及两项人工 smoke；它不代表完整 Diagnostics 产品、完整 Product、Linux 或发布完成。

## 19. `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R` Accepted 登记

`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted`，接受 `IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-PARENT-CHAIN-001D7` 已通过的 Windows 固定两跳正式入口实现。实现使用显式 terminal PID、launcher basename 与两条父子关系、`terminal <= launcher <= Python` 创建时间验证；完整 Win32 allowlist 为既有 `GetStdHandle`、`GetConsoleMode`、`SetStdHandle`、`GetLastError`、`AttachConsole` 加 `CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle`，`OpenProcess` 只使用 `PROCESS_QUERY_LIMITED_INFORMATION`。snapshot、三进程 metadata 和 target handle 均不持久化，任何建立失败仍在 Qt 前 fail-closed。

本登记不改变 A8 的运行中终端失效强退、private handoff、唯一 Qt composition 或 `movix.app` Diagnostics owner；普通 `movix` 不执行 Debug terminal effect。入口组 `59 passed`、相关跨模块 `105 passed`、完整 `tests/ui` `341 passed` 以及 `py_compile`、`git diff --check`、editable 安装、唯一 GUI script 检查均通过。正式 PowerShell Debug smoke 对同一 run 只显示一条 `runtime_started` 与正常关闭后的一条 `runtime_stopped`，普通 `movix` 人工回归也通过。PySide disconnect `RuntimeWarning` 是既有非阻塞清理噪声，不是 Debug 终端失败、raw traceback 或 fatal 路径；异步 GUI 输出后的 PowerShell 提示符不重绘也不表示进程未退出，lifecycle projection 保持单行 LF。

001D7R 不接受 Local Diagnostics view、Copy Summary、Open Log Folder、完整 RDI 场景、完整 `PySide6>=6.8,<7.0` 矩阵、Linux、完整 Debug、Diagnostics 或 Product 闭环。复审当时集成仍未提交、未发布，本登记本身不授权 Git 操作。

## 20. `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2` Accepted 登记

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted`，以 `DIA-003`、`DIA-004`、`PRI-001` 及 `RDI-REQ-040`–`056`、`067`–`079` 为直接 Product 锚点。该政策锁定 lifecycle 的 `runtime_started` / `runtime_stopped` 标记、唯一 fatal boundary 的有界脱敏 projection，以及既有 Product 已接受的稳定结构化 observation 为最小生产收录；不将内部 wiring、自由文本、raw 输入、临时 trace 或未接受的 support 数据写入生产文件日志。

file log 在普通模式和 `--debug` 模式使用同一 event admission、redaction、目录、保留、轮转和 degraded 规则。Debug 只增强终端 projection，既不增量写文件日志也不改变 `OPEN-014`；terminal 失效仍只服从 A8 fail-fast，普通 logging degraded 仍不改变业务正确性。无配置文件、设置页、环境变量、第二命令、第二 writer 或公共 API。未来 support capture、诊断包、额外事件类别或用户可调详细度必须重新评审；本登记不授权实现、提交或发布，也不宣称 Local Diagnostics 产品闭环完成。

## 21. `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1` Accepted 登记

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted`。本次正式复审只接受本次 changeset 中 lifecycle/fatal-only 的 Local Diagnostics 实现：`movix.app._local_diagnostics` 是唯一 application-global runtime、redaction 和 local file writer owner，`movix.ui.qt.application` 是真实 production consumer，并且只在唯一 Qt composition 中创建一次 runtime、安装一次 `_fatal_diagnostics` bridge。该私有实现未进入 package `__all__`、API Map 或公共 API。

Windows file sink 只从 `FOLDERID_LocalAppData` 建立 `Movix\Logs`，活动文件、总预算、期限和历史上限分别为 `10 MiB / 200 MiB / 30 天 / 20 个`；目录、probe、轮转或写入失败只进入诚实的 `logging degraded`，不建立 Project、cwd、temp、terminal 或 network fallback。生产 admission 仅允许结构化 `runtime_started`、`runtime_stopped` 和一次有界 fatal projection；所有 sink 共用单一 redaction，不接受自由文本、raw traceback、异常 message/locals、媒体内容、完整 Project/JSON、AI 原文、secret/token 或未过滤路径。没有日志级别配置、配置文件、设置页、环境变量、第二命令、第二 writer 或 raw bypass。

普通 `movix` 不执行 Debug terminal effect；`--debug` 只为同一已接纳 lifecycle/fatal event 增加 terminal projection，不增加 file log 事件或改变目录、保留、轮转与 degraded 规则。运行中 terminal loss 继续按 A8 在 file fallback 或正常 cleanup 前强退。fatal bridge 保存并在正常 event-loop 结束时恢复先前 `sys.excepthook`；未知未捕获异常只投递一次、终止一次，递归或 sink/redaction 失败也不调用旧 hook、不输出 raw、不进入 Workspace Close/Exit、Save、Recovery 或 continuation。

复审时四文件聚焦测试为 `105 passed`，PySide6 测试实际执行；四个生产文件 `py_compile`、`git diff --check`、cached diff、依赖/唯一性/第二 writer/raw/config/fallback 扫描均通过。已核对源码 SHA 为：`src/movix/app/_local_diagnostics.py = 5D4CDF70CAD49D7FE452461A64A0F8A6E000274865C6634BA019CCF09B471420`、`src/movix/application_entry.py = B6684548F72EA444AC5D15D78008F818E49472BC7F3F9A4F8FBA71A456D52E1E`、`src/movix/ui/qt/_fatal_diagnostics.py = 90E4D69EADD04DDB45BDDC1B043669252118241C9EC07193285B741914739897`、`src/movix/ui/qt/application.py = DADBF4C219B3480A64BFFF13E7946682F532F0C04673361806083EEB42E96DC1`。

本登记不接受 Local Diagnostics view、Copy Diagnostic Summary、Open Log Folder、手动日志清理、typed domain adapters、stdlib logging adapter、完整 `PySide6>=6.8,<7.0` minor 矩阵、Linux、完整 Recovery/Diagnostics 或 Product。它不修改 Project、history、dirty、Recovery、Workspace lifecycle 或领域 owner；复审当时集成仍未提交、未发布，本登记本身不授权暂存、提交、合并、推送或发布。

## 22. `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4` Diagnostics command surface 返修（`DECIDED` 历史记录）

本节保留001E4形成时的设计决定与DECIDED状态；其完整内容已由001E5正式接受，但不把本节历史记录改写为Accepted，也不授权源码、测试、公共导出、设置、日志级别、手动清理、Recovery、诊断包、上传、遥测、Linux 或完整 PySide6 矩阵实现。

直接 Product 锚点：`RDI-REQ-036`–`042`、`RDI-REQ-050`–`058`、`RDI-SC-016`–`018`、`RDI-SC-022`–`024`、`RDI-SC-030`。

### 22.1 REOPEN、当前事实与未来目标

- `REOPEN` 并由本批替代 001E3 的“当前没有 Diagnostics identity”结论。触发证据是当前 `workspace_commands` 代码、Product Menu、effect executor 与测试共同证明了一个可演进的唯一 registry/router/effect surface，而不是 28 项永久封闭集合；这句话只保留为历史/current code 记录，不是 future route。
- `VERIFIED` 当前实现仍为 28 项有序 `CommandId`：

  ```text
  DOCUMENT_NEW, DOCUMENT_OPEN, DOCUMENT_OPEN_RECENT,
  DOCUMENT_CLOSE, DOCUMENT_SAVE, DOCUMENT_SAVE_AS, APPLICATION_EXIT,
  EDIT_UNDO, EDIT_REDO, EDIT_SPLIT, EDIT_DELETE,
  EDIT_APPLY_PROGRAM_SETTINGS,
  VIEW_TIMELINE_ZOOM_IN, VIEW_TIMELINE_ZOOM_OUT, VIEW_TIMELINE_ZOOM_RESET,
  VIEW_THEME_LIGHT, VIEW_THEME_DARK,
  PLAYBACK_TOGGLE, PLAYBACK_BEGIN, PLAYBACK_PREVIOUS_FRAME,
  PLAYBACK_NEXT_FRAME, PLAYBACK_RETRY,
  EXPORT_OPEN_PANEL, EXPORT_START, EXPORT_CANCEL, EXPORT_RETRY,
  EXPORT_OPEN_OUTPUT, HELP_ABOUT
  ```

- `VERIFIED` 当前 6 项 shell effect 为 `SET_EXPORT_PANEL_VISIBLE`、`ACTIVATE_LIGHT_THEME`、`ACTIVATE_DARK_THEME`、`SHOW_ABOUT`、`OPEN_OUTPUT`、`CLOSE_APPLICATION`。当前唯一 registry 创建 11 项 QAction：`new`、`open`、`save`、`save_as`、`close`、`undo`、`redo`、`split`、`delete`、`export`、`exit`；Product Menu 只把它们放入 File/Edit 两个 nested menu。
- 当前数字、File/Edit-only 菜单和 11 项 QAction 是 `VERIFIED current`，不是 Product 或 Architecture 的永久上限；当前代码和测试在本批不改。
- `DECIDED future target` 在保持上述 28 项顺序前缀不变的前提下追加一个 application-global identity：`APPLICATION_SHOW_DIAGNOSTICS = "application.show_diagnostics"`。它的 scope 为 `APPLICATION_GLOBAL`，无 explicit target、无 tab requirement、无独立全局 shortcut，且不复用 `HELP_ABOUT` 的 handler、effect 或语义。
- `DECIDED future target` 追加 `CommandShellEffectKind.SHOW_DIAGNOSTICS = "show_diagnostics"`，并补齐唯一完整 definition：

  ```text
  command_id = APPLICATION_SHOW_DIAGNOSTICS
  scope = APPLICATION_GLOBAL
  focus_requirement = None
  explicit_target_policy = FORBIDDEN
  initial_payload_family = None
  resume_payload_family = FORBIDDEN
  handler_family = shell.diagnostics
  required_gates = frozenset()
  availability = PRODUCT
  state_fact_family = workspace
  lifecycle_policy_family = theme_about  # closed set: Theme/About/Diagnostics
  repeat_policy = IGNORE_AUTOREPEAT
  result_family = effect
  effect = CommandShellEffect(SHOW_DIAGNOSTICS)  # no target_visible/output_path payload
  ```

  该 definition 的空 `required_gates` 不绕过 modal 或 Workspace terminal gate；这些 gate 由既有 `theme_about` lifecycle policy 与统一 modal projection负责。未来 registry 精确为 29 项 `CommandId`，其中 `23 PRODUCT / 6 FEATURE_UNAVAILABLE`；`CommandShellEffectKind` 精确为 7 项；`WorkspaceCommandStateSnapshot` 精确为 29 个 state，per-tab snapshot 仍只包含原有 21 个 non-global state。现有 package `__all__` 名称数量不变：不新增 Diagnostics DTO、Protocol、公共 enum、helper、API Map 名称或新的 public import；新增 member 属于既有公开 `CommandId`/`CommandShellEffectKind` 类型的未来 Contract 变更，仍须后续实现批与契约测试原子接线。

### 22.2 唯一路由与唯一弹窗

未来一次用户触发的路径固定为：

```text
Product Menu root Diagnostics… QAction
    -> 唯一 WorkspaceCommandRouter
    -> EFFECT_REQUIRED + pre-effect B snapshot
    -> application-lifetime private Qt effect executor
    -> WorkspaceWindow-owned WindowModal QDialog
```

- 唯一 registry 创建第 12 项 QAction，Product Menu 根层直接显示 `Diagnostics…`；它不是 File 或 Edit 子菜单项。唯一 action、唯一 Router、唯一 effect executor 和同一 effect ledger 贯穿 Welcome 零标签与 Editor，不按页面创建副本。
- Router 只负责 application-global identity、fresh gate、origin 与无附加payload的 `SHOW_DIAGNOSTICS` effect issuance；effect 执行前结果仍是 `EFFECT_REQUIRED + B`，不伪造 post-effect C，不推进 Project/history/dirty/revision。executor 继续采用现有 exactly-once ledger 和 post-effect fresh projection 规则。
- effect 只打开一个由 `WorkspaceWindow` parent 的 `WindowModal QDialog`：创建时连接一次 `finished` cleanup、记录发起焦点、建立并发布 modal projection，再调用异步 `open()`。Diagnostics 路线禁止 `QDialog.exec()`，不新增 `QEventLoop`；WorkspaceWindow 持有唯一 live dialog 引用直到 `finished`。
- dialog 可交互前 modal projection 已生效；live dialog期间再次 `APPLICATION_SHOW_DIAGNOSTICS` 和其他 Product Menu action 均由现有 modal isolation 阻断。`finished` 或创建/open失败都经过同一个 exactly-once cleanup：清除 live 引用、清除 modal projection、fresh refresh 并恢复发起焦点；失败不重放 effect，不关闭 Workspace。Diagnostics 弹窗不是第二 `QMainWindow`、dock、page、event loop、application entry、Workspace、Router、QAction registry 或 command bus。
- Popup 内的 `Copy Summary`、`Open Log Folder`、上下文 `Retry` 是 dialog-local operations，只消费该弹窗的私有投影/owner handoff；它们不新增全局 `CommandId`、不新增独立 `QAction`、不新增公共 continuation 或第二 callback route。`HELP_ABOUT` 仍保持 About 语义，不能借用作 Diagnostics 身份。

### 22.3 Owner、数据真相与隐私边界

- `movix.app` 长期拥有纯值 Diagnostics snapshot、产品脱敏 projection、实际 file sink 目录事实和 Copy payload；领域模块继续拥有各自 typed error、稳定类别、task/operation identity、能力与状态。该分工不把领域错误上移为 app-level error，也不要求公共 Diagnostics DTO。
- `VERIFIED` 当前 application composition 在创建 `WorkspaceWindow` 前已持有唯一 Diagnostics runtime；未来通过一次性私有 constructor/install handoff 将真实 capability 注入 WorkspaceWindow 的既有私有 effect boundary。handoff 不转移 `movix.app` 的 runtime/redaction/directory owner，不创建第二 writer/owner，不新增 public DTO、`__all__` 名称或 API Map 条目；实现若实际要求公共边界才重新停止并回流 `CONFLICT`。
- 默认 View 只使用 `movix.app` 提供的 `product-redacted projection`。Details 可按既有 Accepted Product 边界，在当前本地会话显示过滤后的完整本地路径和受限错误；Details 的展开权限只影响该 Details 投影，不改变 Copy 权限。每次 `Copy Summary` 都重新向 app owner 请求独立的 product-redacted projection；预览文本与确认后写入 QClipboard 的文本必须是该次同一 payload，不能复用 View/Details/Debug terminal projection。Details 或 Debug terminal 的额外权限绝不流入 Copy；Qt 不从日志文件、Project/Project JSON、QGraphicsItem、Widget text 或异常 message生成任何Copy内容，不建立第二 redaction。
- `Copy Summary` 必须先展示该次请求返回的同一 product-redacted payload、数据类别、工程/任务归属和路径深度，再取得明确确认；确认前或取消均不写 QClipboard，不产生其他 Diagnostics、文件、网络或 Project side effect。
- `Open Log Folder` 只使用 file sink 实际拥有的目录 Path。目录缺失、目录无权限、系统打开失败必须分别显示独立状态并允许弹窗内 Retry；app owner 负责重新观察/建立或报告结果，Qt 不切换 cwd、Project、temp、network 或其他 fallback 路径。成功只表示系统打开了准确目录。
- 无 Save/Send Diagnostic Package、自动崩溃报告、上传、遥测、第二日志 writer 或路径 fallback；Diagnostics 与 Copy/Open Folder 的显式本地副作用仍不改变 Project、history、dirty、revision 或 Recovery。

### 22.4 正常、失败、取消、降级与隐私矩阵

| 状态 | 触发与用户结果 | owner / 外部副作用 | 不变量 |
| --- | --- | --- | --- |
| 正常 | Router 返回 `EFFECT_REQUIRED`；executor exactly-once 打开 WindowModal Diagnostics；用户可查看默认 product-redacted projection，并在弹窗内按动作Copy、Open Folder或Retry | `movix.app` 提供snapshot/redaction/directory；每次Copy重新请求独立product-redacted payload，确认后才写QClipboard，Open Folder才请求系统打开准确目录 | 不推进 Project/history/dirty/revision/Recovery；关闭弹窗不改变 Workspace/current tab |
| 失败 | Router 的 modal、Workspace lifecycle 或 stale gate 拒绝时不打开弹窗；弹窗创建、snapshot、Copy 或打开目录失败时显示对应结构化失败并保留可重试位置 | 失败不改写原领域 error/task result；Copy 未确认不写剪贴板；目录失败不换路径、不 fallback | 失败、重试和反馈不调用 Workspace mutation，不生成全局新命令或第二 effect route |
| 取消 | `Alt+M`/popup 的 Esc、外部点击、弹窗关闭或 Copy 确认取消均返回原发起焦点/弹窗 owner；Copy 取消发生在 clipboard write 前 | 不消费新的 Router continuation；Copy 取消零 clipboard/file/network side effect；已消费 effect 不因关闭而重放 | Project/history/dirty/revision/Recovery 始终不变，origin 不改投 current |
| 降级 | `logging degraded`、目录缺失/权限失败/系统打开失败分别可见；弹窗仍可显示已取得的安全 snapshot，Retry 只重新观察对应 app-owned capability | 不以 file、cwd、temp、network 或终端 fallback 代替实际目录；日志降级不阻塞 Diagnostics、编辑、Save、Recovery、Preview、Export 正确性 | 降级不改变领域 owner、Project/history/dirty/revision/Recovery；不能把“不可打开目录”说成已打开 |
| 隐私 | 默认 View 使用 product-redacted projection；Details 可在既有 Accepted 边界内显示过滤后的完整本地路径和受限错误；每次 Copy 独立重新请求 product-redacted payload，预览与最终剪贴板文本逐字相同 | Details/Debug terminal 权限绝不流入 Copy；媒体字节、完整 Project/JSON、AI 原文、secret/token、未确认完整路径和网络发送不可见/不可写；Qt 不读日志或 Widget text | 任一显示、Details、Copy、Open Folder、Retry 或错误反馈都不改变 Project/history/dirty/revision/Recovery |

### 22.5 Chrome、焦点与后续 Frontier

- Welcome 零标签和 Editor 共享同一个 `WorkspaceWindow` titlebar/Product Menu、Diagnostics QAction、`WorkspaceCommandRouter` 和 effect executor。没有 Welcome 专属按钮、Editor 专属按钮或快捷键副本。
- 不新增 Diagnostics 全局快捷键。`Alt+M` 仍只打开 Product Menu；方向键只在当前 popup 的可见项间导航，`Enter`/`Space` 触发 enabled 的根层 `Diagnostics…`，`Esc` 按现有 nested/root 规则关闭并恢复发起焦点；不改变 current tab 或 Project truth。
- normal/restored 和 minimized/restore 继续服从既有 Window Chrome projection；minimized 不引入新路由，恢复后仍由同一 action projection 决定。fullscreen 隐藏自绘 Chrome，`Alt+M`、Diagnostics 菜单动作和 Product Menu 均不执行；fullscreen `Esc` 仍只走现有恢复规则。
- 任何 Qt modal/Exit dialog 打开时 Product Menu、`Alt+M` 和 Diagnostics action 均被现有 modal isolation 阻断，焦点留在 modal。Workspace `EXIT_PREPARING`、`EXITING`、`CLOSED` 继续由 Router 的现有 disabled/rejection gate 处理，不创建 Diagnostics dialog 绕过 Exit/Close continuation。
- `VERIFIED` 最小 handoff 已闭合：application composition持有的唯一 runtime 通过一次性私有 constructor/install handoff提供真实 app snapshot、redacted Copy payload 和实际目录 capability；`WorkspaceWindow`只消费该私有能力，不取得runtime/redaction owner。实现阶段若实际无法沿此私有路径提供真实 consumer，才停止并回流 `CONFLICT`，不得用公共边界、假 adapter、HELP_ABOUT 复用或三个全局局部操作命令填补。

该 `DECIDED` 是历史形成记录；完整设计已由001E5接受。后续实现必须另行授权，并在实现前验证现有 Product/Architecture/Contract、私有 consumer、公共导出数量、旧路线删除和完整状态矩阵。

### 22.6 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R` 聚焦返修登记（`DECIDED` 历史记录）

本轮不重做001E4已锁定的Product Menu根层唯一入口、Welcome/Editor共享QAction/Router/effect executor、命名、29/7/12目标、dialog-local Copy/Open Folder/Retry或单一owner边界，只补以下证据：

1. **完整definition**：`APPLICATION_GLOBAL`、`FORBIDDEN`、initial `None`、resume `FORBIDDEN`、`required_gates=frozenset()`、`availability=PRODUCT`、`handler_family=shell.diagnostics`、`state_fact_family=workspace`、既有`theme_about` lifecycle policy、`IGNORE_AUTOREPEAT`、`effect` result family和无附加payload的`SHOW_DIAGNOSTICS`；未来准确为`23 PRODUCT / 6 FEATURE_UNAVAILABLE`、Workspace 29、per-tab 21。
2. **Lifecycle闭集**：Theme/About/Diagnostics共享既有policy family；Saving、active Export、Close preparing允许但modal优先阻断，`EXIT_PREPARING`/`EXITING`/`CLOSED`拒绝；无第二policy family、动态feature flag或独立Diagnostics gate。
3. **隐私层级**：默认View为product-redacted；Details只按Accepted边界显示过滤后的完整本地路径/受限错误；每次Copy独立重新请求product-redacted payload，预览与最终剪贴板文本相同，Details/Debug terminal权限不流入Copy，Qt不读日志或Widget text生成Copy。
4. **私有handoff**：`VERIFIED` application composition在创建WorkspaceWindow前持有唯一runtime，并通过一次性私有constructor/install handoff提供真实capability；不新增公共DTO、`__all__`名称或API Map条目。实现若实际需要公共边界，才重新停止并回流`CONFLICT`。
5. **Dialog生命周期**：parented `WindowModal QDialog.open()`，禁止`QDialog.exec()`和新增`QEventLoop`；WorkspaceWindow持有唯一live引用至`finished`，可交互前先发布modal projection；live期间阻断Diagnostics及其他Product Menu动作；finished/创建失败exactly-once清除、fresh refresh并恢复焦点。

### 22.7 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R2` Contract 单点一致性修正（`DECIDED` 历史记录）

本轮只修正 `WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md` 中 `CommandStateSnapshot.states` 的计数文字：当前28项 `CommandId` 中7项为 `APPLICATION_GLOBAL`，因此 per-tab snapshot 恰好包含21项 non-global state。该历史修正保持 `DECIDED`，不改变001E4/001E4R的设计范围，也不把其改写为Accepted。

### 22.8 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5` 正式设计接受登记（`Accepted`）

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`。本次正式复审接受001E4与001E4R形成的完整设计，并明确保留001E4、001E4R、001E4R2的历史 `DECIDED` 状态。接受范围是：Product Menu根层唯一 `Diagnostics…`；Welcome/Editor共享一个QAction、`WorkspaceCommandRouter`和effect executor；`APPLICATION_SHOW_DIAGNOSTICS`及无附加payload的`SHOW_DIAGNOSTICS`；future精确29 `CommandId`、7 shell effect、12 QAction、23 `PRODUCT`/6 `FEATURE_UNAVAILABLE`、Workspace snapshot 29/per-tab 21；完整definition与Theme/About/Diagnostics lifecycle policy；默认View、Details、Copy隔离的隐私权限；唯一runtime的一次性私有constructor/install handoff；以及parented WindowModal `QDialog.open()`、唯一live引用和exactly-once cleanup。

本次不接受源码实现、Diagnostics Product完成、公共Diagnostics DTO、新公共导出、第二Router/effect/writer、日志级别、手动清理、Recovery、诊断包、上传、Linux或完整PySide6矩阵。当前代码事实仍为28 `CommandId`、6 shell effect、11 QAction、22 `PRODUCT`/6 `FEATURE_UNAVAILABLE`；该设计接受不改变Project、history、dirty、revision、Recovery或当前实现，也不授权提交、合并、推送或发布。

## 23. Windows packaged diagnostics path 调查与 Accepted 修订登记

### 23.1 `INVESTIGATE-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4` 历史决定

`INVESTIGATE-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4 = DECIDED` 保留为 Windows packaged diagnostics path 的调查/形成记录，不改写为 Accepted。调查触发证据是：普通进程和 packaged 进程必须由同一个 `movix.app` Diagnostics provider 产生 file sink 与 Open Log Folder 共同消费的真实目录，而当前 Windows provider 的历史路径选择不足以区分 package identity 与 packaged Known Folder redirection target。当前源码/测试只反映既有 provider 与基础目录规则；本登记不把当前实现或测试通过写成新验收。

### 23.2 `REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R` Accepted

`REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R = Accepted`。本次正式登记只接受下列 Windows provider 修正，并保持 `001F4` 的 `DECIDED` 历史状态：

1. **REOPEN 范围**：只重开 `DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 2`、`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 Frontier 2` 的 Windows provider 子集，以及 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1` 的 Windows provider 证据。001C1 Frontier 2 的唯一 runtime owner、唯一真实 `Path`、file sink/Open Log Folder 共享路径和无 fallback 结果只在下述 provider 细节上重开；001C1 Frontier 1、Frontier 3、001C3 的其余边界和 001E1 的 lifecycle/fatal-only、redaction、writer、retention、degraded 与 Qt 证据不重开。
2. **SUPERSEDE**：`SUPERSEDE Windows all-process unconditional flags=0 WITH package-aware Windows local-data provider`。packaged 分支必须按 package identity probe 的结果选择下述 flags。
3. **package identity probe**：provider 只调用 `GetCurrentPackageFamilyName` 区分以下结果，不读取、保存、记录、拼接或向任何 sink 传递 package family：
   - 返回 `APPMODEL_ERROR_NO_PACKAGE`：视为普通 Windows 进程，调用 `SHGetKnownFolderPath(FOLDERID_LocalAppData, flags=0, ...)`。
   - 返回 `ERROR_INSUFFICIENT_BUFFER`：视为 packaged Windows 进程，调用 `SHGetKnownFolderPath(FOLDERID_LocalAppData, KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET, ...)`。
   - 其他结果：返回/记录稳定的 `package_identity_unavailable` typed failure，禁止猜测 package 状态、回退到另一组 flags 或建立逻辑路径。
4. **唯一真实路径**：使用上述 `SHGetKnownFolderPath` 返回的唯一真实根，固定追加 `Movix\\Logs`。解析、绝对路径确认、目录建立、既有有界 write/flush/delete probe 和后续重新观察都属于同一个 `movix.app` provider；provider 不读取环境变量，也不使用 Project、当前目录、`TEMP`、`Path.home()`、Roaming、Program Files、网络或其他逻辑路径。
5. **同一路径 consumer**：provider 将同一个已解析 `Path` 实例/值交给唯一 file sink 和 Open Log Folder；Qt dialog 只消费 runtime handoff，不自行重算或推断目录。不存在第二 provider、第二 path、第二 file writer、Widget path truth 或 fallback。
6. **packaged target 失败**：packaged 目标不可用、Known Folder 解析失败、目录不可建立/验证、ACL/磁盘/替换/重建失败时，继续使用既有 `logging degraded` 与 Open Log Folder typed failure/Retry 边界；不退回逻辑路径，不伪造日志可用或“已打开准确目录”的成功。
7. **能力下限**：`KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET` 的能力下限为 Windows 10 version 1703；更早系统只报告 provider 不可用并进入既有 degraded/typed failure，不建立旧 flags、逻辑目录或跨平台 fallback。整体 Windows 支持矩阵仍属于未来平台门，不由本登记声明。
8. **不变项**：Product 用户结果、Qt dialog、Copy Diagnostic Summary、10 MiB/200 MiB/30 天/20 历史保留政策、`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5`、A6/A8、`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R`、`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R`、001C1 Frontier 1/3 和 Linux `DEFERRED` 均不变。没有公共 API、Project/schema、日志格式、Qt composition、Debug 入口或 ADR 变化。

### 23.3 Provider 状态矩阵与唯一 owner

| 状态 | provider 与用户可见结果 | 外部副作用与不变量 |
| --- | --- | --- |
| 正常 | 普通进程按 `flags=0`、packaged 进程按 `KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET` 解析同一固定 `Movix\\Logs` 规则；file sink 与 Open Log Folder 使用同一真实 `Path` | 只发生既有目录/probe/file/Open Folder side effect；不改变 Project、history、dirty、revision、Recovery 或 Workspace |
| 失败 | package identity 返回其他结果、目标根不可用或 provider/目录验证失败时，显示/记录 `package_identity_unavailable` 或既有 typed directory failure | 进入既有 `logging degraded`/Retry；不调用逻辑路径、不建立第二 writer、不冒充成功 |
| 取消 | provider 解析本身没有可取消的业务提交窗口；用户在 Open Log Folder shell 调用前取消时不执行 shell，也不触发替代路径 | 不产生 Project、文件、网络或第二 provider 副作用；已完成的目录 probe 不回滚 |
| 降级 | packaged target 不可用或系统早于 Windows 10 version 1703 时，只报告 provider 不可用/既有 degraded 状态 | 普通编辑、Save、Recovery、Preview、Export 继续按既有语义；不以普通 flags、逻辑目录、环境变量或 terminal fallback 降级 |
| 隐私 | 只使用 package identity 的探测结果选择 API flags；package family 本身不读取、不保存、不拼接、不写日志；环境变量不读取 | 真实目录仍只经既有 redaction/Details/Copy 边界暴露，无网络、上传、遥测或新的数据流 |

唯一长期 owner 仍是 `movix.app` application-global Diagnostics runtime；唯一真实生产 consumer 仍是 file sink、未来同一 runtime handoff 的 Open Log Folder 和唯一 Qt composition。该登记不新增公共 DTO、Protocol、enum、配置、API Map 名称或测试专用入口。

### 23.4 下一步、验证与停止线

本 Accepted 登记只完成设计收口，不修改源码或测试，不运行 pytest。下一步仅允许实现 Windows provider 修正及其聚焦契约验证：在既有 `movix.app` provider 中加入上述 package identity probe、flag 选择和既有 degraded/typed failure 接线，并证明 file sink/Open Log Folder 继续消费同一个真实 `Path`。不得借此实现 Diagnostics view、Copy、手动清理、日志格式/保留变化、第二 provider/path/writer、fallback、环境变量、PFN 数据流、Qt 改动、公共 API、Linux 或其他 Product 路径。

如实现需要改变唯一 owner、A6/A8、001D6R/001D7R、001C1 Frontier 1/3、001E5、Product 用户结果或 Windows 支持矩阵，必须停止并重新进入战略门。本批不建立 ADR；正式实现、自动测试、真实 Windows/packaged smoke 与下一次实现复审另行授权。

### 23.5 `REVIEW-IMPL-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F5` Accepted

`REVIEW-IMPL-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F5 = Accepted`。本次实施复审只接受 `REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R` 已锁定的 Windows packaged provider 子集。直接用户路径锚点为 `RDI-REQ-041` / `RDI-SC-018`；`RDI-REQ-036`–`056` 的其余 Diagnostics 产品面、完整 `RDI-SC-016`–`024`、Linux、完整 PySide6 矩阵和完整 Windows 支持矩阵不因本登记接受。

接受范围精确限定为：

1. `GetCurrentPackageFamilyName` 返回 `15700` 时调用 `SHGetKnownFolderPath`，`flags=0`；返回 `122` 时 `flags=0x00040000`（`KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET`）；其他结果 fail-closed 为稳定的 `package_identity_unavailable`，不调用另一组 flags。
2. provider 不读取、保存、记录、拼接或向 sink 传递 package family，不读取环境变量，不使用 Project、cwd、TEMP、`Path.home()`、Roaming、Program Files、网络或任何第二逻辑路径；不建立 path fallback。
3. `SHGetKnownFolderPath` 返回的同一真实根固定追加 `Movix\\Logs`，同一已解析 `Path` 同时供 file sink 与 Open Log Folder 消费；Qt 只消费 runtime handoff，不重算路径。
4. 预期 `OSError` 以及 `ctypes.wstring_at` 的 `ValueError` 稳定降级为既有 typed/degraded 结果；未知异常原样传播。非空 PWSTR 在成功、系统失败、非零返回、读取失败和释放失败分支均 exactly-once 调用 `CoTaskMemFree`；空 PWSTR 不释放。
5. 既有 `logging degraded`、Open Log Folder 独立 typed failure/Retry、Project/history/dirty/revision/Recovery/Workspace 不变；本登记不改变 Product、Qt、Copy、保留、A6/A8、001D6R/001D7R、001E5、公共 API、配置或 ADR。

当前复审证据：

- `src/movix/app/_local_diagnostics.py` SHA-256：`200447ADFCC3D92B6B2736BD5EB79CDC1D29B47FA4DEB9A09D3C82BD5C7360A2`。
- `tests/app/test_local_diagnostics_runtime.py` SHA-256：`9682A4DAF15B6503CF942138AAA4A844DA41E2AD0ACB9F2498A4D30BB9312347`。
- `python -m pytest -q tests/app/test_local_diagnostics_runtime.py`：`58 passed`。
- 既有七文件门：`tests/app/test_local_diagnostics_runtime.py`、`tests/app/test_workspace_commands.py`、`tests/ui/test_qt_application_entry.py`、`tests/ui/test_qt_diagnostics_dialog.py`、`tests/ui/test_qt_window_chrome.py`、`tests/ui/test_qt_workspace_commands.py`、`tests/ui/test_qt_workspace_window.py`，结果为 `252 passed`。
- 相关文件 `py_compile`、`git diff --check`、cached diff、范围审计和本地 Markdown 链接扫描通过；链接扫描检查 `713` 条本地链接。七文件门的既有 PySide disconnect `RuntimeWarning` 与 Windows pytest 临时目录清理 `WinError 5` 退出提示未导致失败。
- 用户已从 Store Python 正式 `movix` 入口执行 `Product Menu -> Diagnostics -> Details -> Open Log Folder`；Explorer 成功打开 Store Python 实际日志目录且可见日志。这是本登记的正式人工 Open Log Folder 证据，不以 offscreen 或测试入口替代。

本登记不接受整个 Diagnostics 产品面，不接受手动日志清理、诊断包、上传、遥测、完整 RDI 场景、Linux、完整 PySide6 矩阵或完整 Windows 支持矩阵；不改写 `001F4 = DECIDED` 或 `001F4R = Accepted`。本次复审未修改源码、测试、四份既有 Product 差异、Qt、公共 API 或配置；未暂存、提交、合并或推送。

## 24. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 Accepted

REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted（2026-08-16）。本次实施复审接受的运行时/Qt 产品面只覆盖 RDI-REQ-036–042、050–056 及 RDI-SC-016–018、022–023 的已实现子集。唯一 Product Menu 根层 Diagnostics… QAction 经唯一 WorkspaceCommandRouter、唯一 effect executor 和一次性 application-owned runtime handoff 进入同一 WorkspaceWindow；Welcome 与 Editor 不拥有第二入口、Router、runtime、writer、provider 或路径。

当前实现精确保持 29 CommandId、7 shell effect、12 QAction、23 PRODUCT / 6 FEATURE_UNAVAILABLE，Workspace snapshot 29、per-tab snapshot 21。默认 View 使用 product-redacted projection；Details 只暴露单独授权的过滤本机路径；每次 Copy 重新请求 redacted payload，预览和最终剪贴板文本逐字相同，取消、关闭和隐式复制均不写入剪贴板。Open Log Folder 只观察 runtime 拥有的同一真实 Path，缺失、权限、替换、磁盘和系统打开失败分别给出稳定反馈，并由同一 action 重试。

Dialog 使用 parented WindowModal QDialog.open()，禁止 QDialog.exec() 和新增 QEventLoop；live reference、modal projection、finished/失败清理和 focus restore 均 exactly-once。Qt 不读取日志文件或 Project，不从 Widget 文本生成 Copy；未知异常不转换为普通 command rejection，而由唯一 fatal bridge 接收。所有 Diagnostics 操作不改变 Project、history、dirty、revision、Recovery 或 Workspace 状态。未改变 package API、__all__、API Map、001F5 provider 规则或其 SHA/测试证据。

验证证据：七文件聚焦门 252 passed；python -m pytest -q 为 2504 passed、1 skipped；相关生产文件 py_compile、git diff --check、cached diff 为空、公共 API/旧路线/隐私旁路扫描通过；本地 Markdown 链接检查 714 条且无坏链。唯一 skip 是既有 Windows symlink 创建的 WinError 1314 权限环境项，退出码为 0；既有 PySide disconnect warning 和 pytest 临时目录清理噪声均未造成失败。用户正式人工证据 VALIDATE-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-WINDOWS-001F6 已通过全部清单。

本接受不等于完整 Diagnostics Product；不接受 typed/Delivery/Recovery adapters、手动日志清理、诊断包、上传、Linux、完整 PySide6 矩阵或完整 Windows 支持矩阵，也不允许保留第二产品路径、兼容字段、fallback、双 owner 或双 writer。
