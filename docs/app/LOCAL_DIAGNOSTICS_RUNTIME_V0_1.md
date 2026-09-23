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
- Media Import Review 诊断：`REVIEW-DESIGN-AND-IMPL-LOCAL-DIAGNOSTICS-MEDIA-IMPORT-REVIEW-001G4 = Accepted`（§41）在同批 `REOPEN` 并 `SUPERSEDE` Media Import 子集，接入唯一 runtime 的 `media_import_review` family、四 profile 与 `media-import` strict Entry grammar；正式 Windows `movix --debug` 导入失败人工验收为 `DEFERRED`。
- Media Import Debug 完整栈：`REVIEW-DESIGN-AND-IMPL-LOCAL-DIAGNOSTICS-MEDIA-IMPORT-DEBUG-STACK-001G5 = Accepted`（§42）`REOPEN`/`SUPERSEDE` 该 family 的 Debug message 限制，使 Debug terminal 在既有 runtime 下输出完整异常类型/message、cause chain、traceback frame 与完整媒体路径，File/View/Copy 保持脱敏；正式 Windows 人工验收为 `DEFERRED`。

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

## 6. 单一 redaction 出口与四种 sink profile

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

本产品不提供用户日志级别配置文件、设置页、环境变量、持久化 Debug 偏好、第二命令或第二 writer。001E2 原有“`--debug` 只把同一已接纳事件的 projection 写到终端”的字段限制已由 §25 的 001F8 `REOPEN` 后 `SUPERSEDE` 为 canonical typed observation 的独立 Debug profile；它仍不增量写 file log，也不回灌 terminal 文本。future support capture、诊断包、额外 source class、扩展 trace 或可调详细度均为 `DEFERRED`，必须单独评审数据类别、redaction、retention、explicit user action 与退出条件。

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
| 隐私边界 | 输入含本机路径、媒体、Project、AI、provider raw text、secret/token | 只把可证明安全的字段交给 profile projection；无法证明则丢弃/归类 | 四个 profile 各自只消费同一 pipeline 的允许 projection；Copy 永远 product-redacted | 不建立持久关联 ID 或第二 truth | Details 只影响当前本地 view；不扩大 Copy、Save/Send、AI、遥测或网络授权 |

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

普通 `movix` 不执行 Debug terminal effect；001E1 的 lifecycle/fatal-only 实现保持其既有 terminal projection、file admission、目录、保留、轮转与 degraded 规则，但其“同一已接纳 lifecycle/fatal event”字段限制已由 §25 的 001F8 `SUPERSEDE`。运行中 terminal loss 继续按 A8 在 file fallback 或正常 cleanup 前强退。fatal bridge 保存并在正常 event-loop 结束时恢复先前 `sys.excepthook`；未知未捕获异常只投递一次、终止一次，递归或 sink/redaction 失败也不调用旧 hook、不输出 raw、不进入 Workspace Close/Exit、Save、Recovery 或 continuation。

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

## 25. REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8（FDL-03）Accepted

`REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted`。这是 FDL-03 当时的 implementation-ready Contract 登记；其时不代表 runtime、adapter 或高细节 Debug 已实现。它只 `REOPEN` 001E2、`RDI-REQ-074`–`079`、`RDI-SC-037`–`041` 中的旧限定，即 Debug 只能使用已接纳产品事件且只可增加完整路径/过滤 stack；它 `SUPERSEDE` 该限定，其他 001E2、001E1、001E5、001F5、001F7、A6/A8、Windows 两跳、单一 bootstrap/composition、file policy、Project/Workspace/Media owner 和当前运行行为不变。当前 FDL-04 实现接受状态见 §26。

### 25.1 唯一输入、唯一过滤与四种 profile

`movix.app` runtime 是唯一的 Diagnostics runtime、canonical input consumer、敏感数据分类/过滤 owner 和四种 sink writer owner。所有可观察故障先成为一个 **application-private canonical typed observation input**，再经同一分类与过滤管线生成 profile；该输入不是 public API、DTO、Protocol、package export 或测试入口。领域 owner 仍拥有其结果、identity、revision、取消和生命周期；runtime 只观察，不回写或取代业务状态。

```
typed source or runtime fatal input
        -> private canonical typed observation
        -> one classification / validation / filtering pipeline
        -> file log | Diagnostics View/Details | Copy Summary | Debug terminal
```

不得建立第二 writer、第二 redaction、第二异常出口、file fallback、上传、遥测、第二命令或第二 runtime。file、View/Details、Copy 和 Debug 彼此不复用格式化文本；它们只能从同一已验证 canonical input 独立投影。Debug 因此是独立高细节 terminal sink profile，不是 file log、View 或 Copy 的复用，也不把其文本回灌任一其他 sink。

| 字段类别 | File log | Diagnostics View / Details | Copy Summary | Debug terminal |
| --- | --- | --- | --- | --- |
| 稳定类别、时间、run、受限 owner/correlation、phase/lifecycle | 允许最小摘要 | 允许产品安全摘要 | 仅经确认的摘要 | 允许完整已验证 technical metadata |
| 用户安全 error/rejection/degraded 原因 | 允许稳定类别/码 | 允许可恢复说明 | 允许稳定摘要 | 允许分类、码和过滤后的技术解释 |
| exception chain、cause/context | 禁止原始链 | 禁止 | 禁止 | 允许类型、关系与经过分类的节点摘要 |
| traceback | 禁止，fatal 仅既有有界脱敏摘要 | 禁止 | 禁止 | 允许 module/function/完整本机 file path/line 的过滤 metadata |
| operation/task/job/tab/session/revision/generation/origin | 最小、脱敏且已登记 | 仅用户理解所需 | 仅确认后必要归属 | 允许 owner-issued、已验证完整字段 |
| capability、duration、phase/lifecycle、OS/backend code | 稳定摘要 | 用户安全状态 | 稳定摘要 | 允许 |
| 完整本机路径 | 禁止 | 只保留 001F7 已授权 Details 的过滤本机路径，不扩张 | 禁止 | 允许未降阶的完整本机路径，经同一敏感检查 |
| frame locals、source line、raw `repr`/`args`/`notes` | 禁止 | 禁止 | 禁止 | 禁止 |
| token/secret/credential/certificate、媒体字节、完整 Project/JSON、AI 原文、未过滤 provider/OS 原文 | 禁止 | 禁止 | 禁止 | 禁止 |

Debug 的异常链必须保留 cause/context 的结构而不输出原始异常消息；traceback 只保留经过过滤的 frame metadata，不读取或投影 frame locals、source line、`repr`、`args` 或 `notes`。未降阶的完整本机路径只由 Debug profile 准许；001F7 Details 的既有过滤路径许可保持原样，可能含 credential、token 或受保护内容的路径必须删除或替换。所有 profile 对链长度、frame 数、每字段长度、集合项数与总输出量应用硬上限；超过上限时写出明确 `truncated` 标记，并在可知时标示省略数量，绝不静默截短。

### 25.2 准入与产品结果矩阵

`REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2` 及本节与 §28.1 中“普通成功不建立 observation”关于本 family 的普通成功准入子集。

`SUPERSEDE REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2、Local Diagnostics §25.2 与 §28.1 中“普通成功不建立 observation”的 timeline family 子集 WITH 仅 timeline_renderer_runtime_observation 可记录有界正常 lifecycle`。该例外严格限于 `timeline_renderer_runtime_observation`；Workspace、Preview、Export、Media、Theme 及其他 family 的普通成功仍不得建立 observation。它不授权通用 trace、逐帧记录或新的 verbosity policy。

| 输入/业务结果 | canonical observation | File / View / Copy | Debug terminal | 不变量 |
| --- | --- | --- | --- | --- |
| runtime started/stopped | 既有 lifecycle 输入 | file 既有最小标记；其他 profile 不自动生成 | 有 terminal 时可见最小 lifecycle | 当前 001E1 行为保持 |
| 普通成功（Workspace/Preview/Export/Media/Theme及其他 family） | 不因成功建立泛化 Diagnostics observation | 不写 | 不写 | 001E2 规则保持；不把内部 trace 伪装为产品诊断 |
| Timeline renderer 正常 lifecycle（仅 `timeline_renderer_runtime_observation`） | 仅记录当前 generation 有界的正常 lifecycle；不建立通用成功 observation | 只允许既有 File/Debug projection；View / Details / Copy 不写 | 只允许同一已验证 technical metadata | 仅本 family 的明确例外；不逐帧、不扩张为 trace 或新 verbosity |
| 普通 typed failure | 已验证 typed failure | 稳定受限摘要；Copy 仍须用户动作/确认 | 准许的技术字段 | 领域 owner、结果与 identity 不变 |
| rejected / degraded | 已验证 typed outcome | 稳定受限摘要或既有状态 | 准许的技术字段 | 不改变 Project、history、dirty、revision |
| cancel / stale / closed | 可选受限状态 observation，不含 raw exception | 默认不写 file/View/Copy | 可显示受限状态轨迹 | 不重投、不复活终态、不改变 owner revision |
| unknown uncaught exception | 唯一 fatal input | 仅既有有界脱敏 fatal；不自动 Copy | 准许异常链和过滤 traceback metadata，随后终止 | A8、唯一 fatal bridge 和强退语义不变 |
| logging degraded | 既有 runtime 状态 | 只能由健康 sink 表达既有稳定 degraded 状态 | 有 terminal 时可见受限技术状态 | 不建立 file fallback，不影响业务正确性 |

### 25.3 runtime-owned structured `LogRecord` source boundary

FDL-05 的唯一 stdlib source 接线是 runtime-owned 的 **private structured `LogRecord` input adapter**。`movix.media` 不导入 `movix.app`，也不拥有 runtime、handler、redaction 或 writer；Media source 只能使用固定登记 message 和已验证的结构字段。adapter 必须在任何格式化前验证并拒绝任意 `args`、自由文本、`stack_info` 或未登记属性。`exc_info` 只能作为 runtime 的瞬时原始输入，必须先经 canonical pipeline 投影，永不由 source formatter、root formatter 或 handler 直接输出。

runtime 是唯一 consuming handler、redaction/filter owner、terminal/file writer owner；runtime 安装的 handler 禁止 raw/root propagation，关闭时 exactly-once 移除，且不改变 application-level root logging 配置。source logger 可只为 no-runtime 情况安装 `NullHandler` 以阻止 root/`lastResort` raw 输出；该 `NullHandler` 不是 sink、writer、redactor、adapter 或第二异常出口。若此规则不能同时保证 no-runtime 无 raw fallback 且不形成第二 sink，必须停止 FDL-05 回流，不以兼容路径替代。

### 25.4 Media 异常、delivery 与终态矩阵

| 阶段 | 原业务/状态 owner 与用户结果 | canonical observation | file / View / Copy | Debug | cancel / stale / closed / late-discarded |
| --- | --- | --- | --- | --- | --- |
| worker execution | `MediaObservationOwner`；现有 worker failure delivery 规则保持 | `media_worker_execution_failure`，带验证的 work/revision/origin/phase | 受限稳定摘要；普通 UI 无 traceback | 允许链、过滤 frame metadata、完整本机路径及准许 correlation/code | 取消无 delivery；stale/closed 不改变结果；迟到异常可记录为 `late_discarded`，不得改变终态 |
| delivery construction | `MediaObservationOwner`；保留既有 fallback typed failed delivery | `media_delivery_construction_failure` | 同上 | 同上 | 不重投、不复活；subscriber release 与 revision 规则保持 |
| continuation dispatch | delivery 已由 owner 完成；consumer callback 不能破坏 owner state | `media_continuation_dispatch_failure` | 受限摘要，不改变已有 UI delivery | 同上 | callback 异常不改变已发布终态、不重试；释放继续 exactly-once |
| batch continuation dispatch | batch delivery 已由 owner 完成；consumer callback 不能破坏 batch owner state | `media_batch_continuation_dispatch_failure` | 受限摘要，不改变已有 batch delivery | 同上 | 不重试、不复活；stale/closed/late callback 只受限观察 |

四类 observation 都必须由 Media 保持固定 message 与验证字段发出，runtime 才能采集技术异常输入；清理 raw logging 不能让异常静默消失。它们不把 traceback 带入普通 Media、Preview 或 Workspace UI，不改变 worker reuse、delivery construction、owner revision、subscriber release、batch provenance 或既有 cancel/stale/closed 规则。

### 25.5 顺序、真实 consumer、删除条件与门

1. **FDL-04**：已由 §26 的 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted` 接受；只实现 canonical pipeline，并把现有 lifecycle/fatal 迁移为其真实生产 consumer，未接入 Media 或新增产品字段。
2. **FDL-05**：已由 §27 的 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted` 接受；同一原子 changeset 已实现 runtime-owned private `LogRecord` adapter、接入四类 Media 异常，并删除 `MediaObservationOwner` 的四处 raw logger bypass。
3. **FDL-06**：仅在 FDL-05 后，为 Workspace、Preview、Export 接入稳定 observation，并清理用户 UI 的 raw `str(error)` 路径；不把 Media stack 带进普通 UI。
4. **FDL-07**：才执行完整 pytest、四 profile、正式 `movix` 与正式 `movix --debug` smoke，包括敏感扫描、截断标记、A6/A8、Media 四异常、cancel/stale/closed 与无 raw propagation。

当前源码的 canonical pipeline 已有 lifecycle/fatal、FDL-05 Media 四类 source 与 `001G2A` 唯一 Program Settings post-commit Workspace projection consumer；FDL-05 和 G2A 的 raw bypass 删除均已接受。FDL-06 其余 `001G2B`–`001G2G` 与 FDL-07 尚未开始；当前唯一下一门是 `001G2B`，本登记不发布其源码提示词。001F8 不授权超出已接受批次的源码、测试、API、`__all__`、API Map、Project/JSON 或 Git 操作。任何需要改变 A6/A8、Linux 机制、公开 API、Project/Workspace/Media owner、持久 schema、file retention、上传或遥测的发现都在实施前停止并重新进入设计评审。

## 26. REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9（FDL-04）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted`（2026-08-17）。本次实施复审只接受 `movix.app` 内 application-private canonical observation、单一 validation/classification/filtering pipeline 和独立 sink projection 已由既有 lifecycle 与唯一 fatal boundary 真实消费。lifecycle/fatal 的 View/Details/Copy profile 明确为不投递；现有 001F7 产品投影行为不扩张，也没有新增产品字段、状态、历史、持久化或自动副作用。

未知 fatal 保持 `category=unknown`。Debug profile 可取得经过同一过滤的 cause/context 节点关系、traceback module/function/完整安全本机路径/line metadata；file profile 继续只取得既有有界脱敏 fatal 摘要，不取得异常链或完整路径。四种 profile 不复用格式化文本；字段、异常链、frame 和总输出量均有硬上限并显式输出 `truncated` 标记。frame locals、source line、raw `repr`/`args`/`notes`、secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文和未过滤 provider/OS 原文在所有 profile 中继续禁止。

唯一 runtime、canonical consumer、redaction/filter、file writer、Debug terminal writer 和 fatal bridge 不变。terminal capability 只消费 runtime 已过滤的独立 Debug projection，且 dispatch 仍先验证 A8 terminal 生命线、再尝试 file I/O；terminal loss 因此保持 terminal-loss-first 强退。fatal bridge 只把既有未知异常实例补充为同一 fatal input，以保留 cause/context 结构；不增加第二异常出口、第二 runtime/writer/redaction、fallback、public API、`__all__`、API Map、Project/history/dirty/Recovery/Workspace/Media owner 变化。

本接受不包含 runtime-owned `LogRecord` adapter、`NullHandler`、root logging 配置或 Media source；`MediaObservationOwner` 的四处 raw logger bypass 原样保留，必须由尚未开始的 FDL-05 在同一原子 changeset 中接入四类 Media 异常并全部删除。本接受也不包含 typed domain/Workspace/Preview/Export adapter、普通 UI 路径、完整 `RDI-SC-037`–`041`、全量 pytest、正式 `movix`/`movix --debug` smoke、Linux、完整 PySide6 矩阵、完整 Diagnostics Product、上传、诊断包或遥测。

FDL-04R 的既有回流证据为聚焦测试 `132 passed` 与相关生产文件 `py_compile` 通过。本次接受登记只复核 FDL-03 §25、当前六份 source/test diff、禁止项、公共面和范围归属；未重新运行 pytest、GUI、`movix` 或 `movix --debug`，正式入口 smoke 继续归 FDL-07。

## 27. REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0（FDL-05）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted`（2026-08-17）。唯一 Media source logger 保持 `movix.media` 不导入 `movix.app`，只发出固定 message、封闭 `extra` 字段与瞬时 `exc_info`；无 runtime 时 `NullHandler` 和禁止 propagation 阻止 root、`lastResort` 或 stderr raw 输出。唯一 runtime-owned private handler 在 runtime 启动时安装、关闭时 exactly-once 移除，不改 root logging 配置，也不新增 writer、redactor、terminal writer、公开 API 或第二异常出口。

private adapter 在调用 message formatter 或读取 traceback 前，严格验证 logger name、level、固定 message、空 `args`、无 `stack_info`/`exc_text`、完整且仅有登记字段、异常三元组类型一致性、封闭 category/phase/lifecycle/origin、boolean `late_discarded`、非空无控制字符 correlation、scope 全有或全无，以及非 boolean 的非负 revision。非法 record 被拒绝且不会进入 canonical pipeline；合法 record 才经唯一 classification/filtering pipeline 生成相互独立的 file、View、Copy 与 Debug profile。

worker execution、delivery construction、continuation dispatch 与 batch continuation dispatch 四类 observation 均已接线。file/View/Copy 只保留稳定受限摘要和别名；Debug 才可获得过滤后的 exception chain、frame file/function/line metadata 与完整安全本机路径。既定敏感禁止项继续覆盖四 profile，字段、exception chain、frame 和 profile 总量继续显式截断。worker stale/closed late exception 只标记 `late_discarded`；四类异常均不改变既有 delivery、cancel/stale/closed、revision、subscriber release、batch provenance 或终态语义。

同一 changeset 已把 HEAD 中四处 `_LOGGER.exception` raw bypass 全部替换为上述结构化 source，当前为零；这不包含、也不清除 Workspace 与 Qt theme 等非 Media stdlib logging 站点。FDL-05R 的既有回流证据为聚焦 pytest `160 passed`、相关生产文件 `py_compile` 与 diff 检查通过；本次登记未重新运行 pytest、GUI、`movix` 或 `movix --debug`。完整 `RDI-SC-037`–`041`、typed domain/Workspace/Preview/Export、完整 Product、正式 smoke、Linux、完整 PySide6 矩阵、上传、诊断包与遥测仍未完成；在本小节接受时，后继 FDL-06 源码接线仍待 001G1R 复审，后续 G2A 实施状态见 §30。

## 28. REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`（2026-08-17）。本节正式接受 FDL-06 的 Workspace、Preview、Export 与 Qt theme typed observation 设计；它不表示这些 source 已接线，也不发布 `001G2A` 源码任务。

### 28.1 唯一 private observer 与准入

唯一 Qt composition 从唯一 `LocalDiagnosticsRuntime` 取得一个 application-private observer，并对既有 owner 各注入一次。observer 及其 typed intake 均不公开、不进入 package `__all__`/API Map，也不改变 `WorkspaceCommandRouter(workspace)` 公共构造签名。composition 只负责 handoff 和生命周期；领域 owner 签发 code、phase、identity、revision、lifecycle 与恢复动作，runtime 只验证、过滤和投影。

private intake 必须在读取异常链、traceback 或任何可变文本前拒绝未知 source/category/code/phase/lifecycle、缺失或交叉 owner identity、非法 revision/generation/job/lease、raw message/args/notes/locals/source line 与未登记字段。caught exception 只作为瞬时输入；canonical observation 不保存异常实例。不得增加 `AppError`、公共 DTO/API、第二 adapter/observer/runtime/writer/redaction、root handler、fallback 或第二异常出口。

| category | owner-issued 最小 correlation / phase | 建立条件与业务不变量 |
| --- | --- | --- |
| `workspace_operation_failure` | operation、tab/session/runtime generation、command/continuation、Project/workspace revision、owner phase/lifecycle | typed failure/rejected；保留原 operation、single-use/quarantine、retry 与用户结果 |
| `workspace_projection_degraded` | operation、tab/session/runtime generation、Project/command revision、`program_settings_projection_refresh` | Program Settings 已 `COMMITTED` 但 refresh 失败；继续返回 fallback snapshot，不回滚 edit |
| `workspace_caught_exception` | exact origin、operation/continuation/effect、phase 与 lifecycle | 仅已捕获未知异常；不把 fatal 转为普通 rejection，不改变终态 |
| `preview_admission_failure` | tab/session/runtime generation、Project/source/request revision、batch/subscription、`plan/subscribe/delivery/preflight` | typed blocked 或已捕获未知异常；不得创建 decoder/controller 或改变 Project |
| `preview_playback_failure` | tab/session/runtime generation、Preview generation、device epoch、request identity、kind/code/phase | `PlaybackError` 或已捕获 worker/port 异常；ERROR-only Retry，stale/closed 不投影到新 generation |
| `export_preflight_or_plan_failure` | tab/session/runtime generation、Project/source/request revision、batch/subscription、request/job（如已建立）、phase | admission/plan blocked 或已捕获未知异常；未 launch 的 lease 必须按原规则释放 |
| `export_backend_failure` | tab/session/runtime generation、immutable request、job、lease、backend phase/lifecycle | typed backend/job failure 或已捕获未知异常；cancel 非终态、Retry 建立新 job、lease exactly-once release |
| `qt_theme_projection_failure` | application 或 private sink alias、`capture/apply/restore`、lifecycle | 只观察既有 theme failure；唯一 Theme owner、全局/单 sink snapshot 恢复和视觉结果不变 |

`REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2` 及本节 §25.2 中“普通成功不建立 observation”关于 `timeline_renderer_runtime_observation` 的普通成功准入子集；`SUPERSEDE REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2、Local Diagnostics §25.2 与 §28.1 中该 timeline family 子集 WITH 仅该 family 可记录有界正常 lifecycle`。因此，除该 family 外，普通 Workspace、Preview、Export、Media、Theme 成功、用户取消、policy disabled、stale、closed 与正常 late callback 仍不建立泛化 observation；Timeline family 也只允许已列出的有界 lifecycle，不扩张为通用 trace、逐帧记录或新的 verbosity policy。若 caught exception 到达时业务已经 terminal，只允许 Debug-only `late_discarded`；不得复活 Workspace delivery/continuation、Preview generation/callback、Export job/lease 或任何 revision。

### 28.2 四 profile 与 UI 文案

| profile | 允许 | 禁止 |
| --- | --- | --- |
| File | 稳定 source/category/code/phase/lifecycle、run 与 alias correlation；显式截断 | raw message、完整 owner identity、完整路径、exception chain/traceback |
| View / Details | 产品安全 code 映射、phase/lifecycle、alias correlation；Details 仅保留 001F7 已授权路径能力 | raw diagnostics、Widget 文本、异常消息、Media stack、未授权完整 identity |
| Copy | 用户确认时的同一受限摘要、code/phase/lifecycle/alias；显式数据类别 | Details 权限、完整路径、异常链/traceback、raw diagnostics |
| Debug | 已验证完整 owner identity、revision/generation/job/lease、过滤 exception chain/frame metadata 与安全完整本机路径 | raw message/`repr`/`args`/`notes`、locals、source line及所有既定敏感禁止项 |

四 profile 均继续禁止 secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文和未过滤 provider/OS 原文。用户 UI 只能从闭集 typed code 取得稳定文案；正常 Preview media target/path 与用户选择的 Export target path 属于各自功能界面，继续保留，不进入 Diagnostics profile。尚未接正式 Workspace composition 的旧 Preview adapter保持 `DEFERRED`。

### 28.3 `001G2A`–`001G2G` 顺序实施门

以下是本设计接受时登记为尚未开始、按独立可验证结果和owner边界组织的顺序批；每批只有在前批复审通过后才能开始。表中是实施范围登记，不是源码提示词或发布授权；后续 G2A 实施状态见 §30。

| 批次 | 真实生产 consumer / 允许文件族 | 聚焦测试门 | 原子删除条件 |
| --- | --- | --- | --- |
| `001G2A` | runtime private typed intake + Program Settings post-commit refresh + 入口 Workspace Debug projection 校验；允许 `src/movix/app/_local_diagnostics.py`、`src/movix/app/workspace_commands.py`、`src/movix/application_entry.py`、`src/movix/ui/qt/application.py`、`src/movix/ui/qt/product_shell.py` 与 `tests/app/test_local_diagnostics_runtime.py`、`tests/app/test_workspace_commands.py`、`tests/test_application_entry.py`、`tests/ui/test_qt_application_entry.py`、`tests/ui/test_qt_workspace_window.py` | strict intake/profile、一次注入、COMMITTED+fallback、唯一 Workspace Debug projection 的入口接受/拒绝、public ctor/API不变 | 删除 Program Settings refresh 的 raw `Logger.exception`；无 observer 时不得 root/stderr fallback |
| `001G2B` | Workspace command/UI/lifecycle/continuation/teardown/shell-effect + runtime private typed intake/profile + 同批入口 Debug projection 校验；允许 `src/movix/app/_local_diagnostics.py`、`src/movix/app/workspace.py`、`src/movix/app/workspace_commands.py`、`src/movix/application_entry.py`、`src/movix/ui/qt/_workspace_command_effect_executor.py`、`src/movix/ui/qt/_workspace_lifecycle_driver.py`、`src/movix/ui/qt/_workspace_exit_driver.py`、`src/movix/ui/qt/product_shell.py` 与 `tests/app/test_local_diagnostics_runtime.py`、`tests/app/test_workspace_commands.py`、`tests/app/test_workspace_native_cutover.py`、`tests/test_application_entry.py`、`tests/ui/test_qt_workspace_commands.py`、`tests/ui/test_qt_workspace_window.py` | exact origin、strict intake/profile、single-use/quarantine、retry、terminal/stale/closed、两个 G2B Workspace Debug family 的 runtime/入口接受与拒绝、闭集 UI 文案 | 删除本范围 raw exception message/Diagnostics/logging bypass，不删除正常状态文案 |
| `001G2C` | 正式 Workspace Preview admission batch plan/subscribe/delivery/preflight；纠正后的范围恰为 6 份源码：`src/movix/app/media_observation_planning.py`、`src/movix/app/preview_preflight.py`、`src/movix/ui/qt/_workspace_preview.py`、`src/movix/app/_local_diagnostics.py`、`src/movix/application_entry.py`、`src/movix/ui/qt/product_shell.py`；以及 5 份测试：`tests/app/test_preview_program_preflight_adapter.py`、`tests/ui/test_qt_workspace_export_runtime.py`、`tests/ui/test_qt_workspace_window.py`、`tests/app/test_local_diagnostics_runtime.py`、`tests/test_application_entry.py` | §34 锁定的 final admission、identity/revision、四 phase/code/lifecycle 闭集、同一 observer、strict Debug entry、blocked/cancel/stale/closed、无 decoder side effect | 删除 admission error 的 raw `str(error)`、`failure.message`、`str(issue)` 透传；保留正常 target/path；不得接入 `preview_playback_failure` |
| `001G2D` | 正式 Preview coordinator/worker/port playback failure 与同一 Diagnostics strict intake/Entry；允许 `src/movix/app/av_preview.py`、`src/movix/ui/qt/_workspace_preview.py`、`src/movix/ui/qt/audio_playback.py`、`src/movix/ui/qt/real_media.py`、`src/movix/ui/qt/av_preview_controller.py`、`src/movix/ui/qt/preview_panel.py`、`src/movix/app/_local_diagnostics.py`、`src/movix/application_entry.py` 与 `tests/app/test_av_preview_coordinator.py`、`tests/app/test_preview_audio.py`、`tests/ui/test_qt_audio_playback.py`、`tests/ui/test_qt_preview.py`、`tests/ui/test_qt_workspace_window.py`、`tests/app/test_local_diagnostics_runtime.py`、`tests/test_application_entry.py` | typed PlaybackError/caught 闭集、phase/lifecycle、generation/device epoch/request identity、ERROR-only Retry、late_discarded、独立 playback Entry grammar、无终态复活 | 删除本范围 worker/playback raw UI/Diagnostics bypass；不清理未接 composition 的旧 adapter |
| `001G2E` | 正式 Export admission batch/preflight/plan；允许 `src/movix/app/media_observation_planning.py`、`src/movix/ui/qt/_workspace_export.py`、`src/movix/export/preflight.py`、`src/movix/export/planning.py` 与 `tests/app/test_export_composition.py`、`tests/export/test_program_preflight_adapter.py`、`tests/export/test_export_plan.py`、`tests/ui/test_qt_workspace_export_runtime.py` | immutable source/request、blocked-before-job、未提交 lease release、stale/closed | 删除 admission/plan raw message透传；保留用户选择 target path |
| `001G2F` | 正式 Export coordinator/backend/job 与 terminal lease handoff；允许 `src/movix/export/coordinator.py`、`src/movix/export/backend.py`、`src/movix/export/_pyav_backend.py`、`src/movix/ui/qt/_workspace_export.py`、`src/movix/ui/qt/product_shell.py` 与 `tests/export/test_export_coordinator.py`、`tests/export/test_pyav_export_backend.py`、`tests/app/test_export_composition.py`、`tests/app/test_workspace_commands.py`、`tests/ui/test_qt_workspace_export_runtime.py`、`tests/ui/test_qt_workspace_window.py` | job/lease/phase、cancel非终态、新job Retry、stale、exact release/teardown | 删除 backend/job 到普通 UI/Diagnostics 的 raw provider/OS 文本旁路，不改领域 typed diagnostics owner |
| `001G2G` | 唯一 `_QtSemanticThemeOwner` application/sink failure；允许 `src/movix/ui/qt/semantic_theme.py`、`src/movix/ui/qt/application.py` 与 `tests/ui/test_qt_semantic_theme.py`、`tests/ui/test_qt_application_entry.py` | application/sink snapshot恢复、一次 observer、无视觉/Project副作用 | 原子替换 theme raw stdlib logging；不得新增第二 Theme owner或 fallback palette/QSS |

全部 A–G 实施、逐批复审和旧路线删除完成后，FDL-07 才能执行全量 pytest、四 profile、敏感扫描与正式 `movix`/`movix --debug` smoke。完整 Product、Recovery/Delivery summary、上传、诊断包、Linux、完整 PySide6 矩阵和不属于上述类别的非 Media stdlib logging 继续延期。

## 29. REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1R（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1R = Accepted`（2026-08-17）。本次显式 `REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1`，且只重开 §28.3 中 `001G2A` 的入口 Debug projection 校验和允许文件范围。触发证据是当前 `_TerminalCapability` 的实际字节校验位于 `src/movix/application_entry.py`，对应校验测试位于 `tests/test_application_entry.py`；原 `001G2A` 表行只列 `tests/ui/test_qt_application_entry.py`，无法在同批完成 Workspace Debug projection 的正式入口校验。

本节以 `001G1R = Accepted` 显式 `SUPERSEDE REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 §28.3 original 001G2A row WITH the corrected 001G2A row in §28.3`。更正后的当前行在保留原四份源码、四份测试和 A–G 顺序的基础上，只新增 `src/movix/application_entry.py` 与 `tests/test_application_entry.py`；`001G2B`–`001G2G` 的目标、顺序、允许文件、测试门和删除条件均不改变。本更正不表示源码已实施，也不发布 `001G2A` 源码任务。

### 29.1 `001G2A` 唯一 Workspace Debug projection

`001G2A` 只可新增一个封闭的 Workspace Debug projection 校验族，且只准入 Program Settings 已 `COMMITTED` 后 command projection refresh 失败这一事件。header 的固定语义恰为：

```text
source=workspace
category=workspace_projection_degraded
code=program_settings_projection_refresh_failed
phase=program_settings_projection_refresh
lifecycle=committed
origin=workspace_command_router
command=edit.apply_program_settings
```

完整 header 必须以独立 token `workspace` 开始，并且恰好包含一次以下字段，不得缺失、重复、为空或增加未知字段：

```text
run ordinal time source category code phase lifecycle origin operation
workspace workspace_revision command tab session runtime runtime_generation
project project_revision command_revision exception
```

`run`、`ordinal` 和 `time` 由唯一 runtime 签发；`operation` 是 exact invocation/operation identity，`workspace` 是 exact Workspace identity；`tab`、`session`、`runtime`、`runtime_generation` 必须来自同一 immutable command origin；`project` 与 `project_revision` 必须来自已提交的 `ProjectEditObservation`；`workspace_revision` 与 `command_revision` 是随 fallback workspace/target snapshot 返回的 exact revision。identity 必须是经过 runtime 过滤的非空单 token ASCII 值；`ordinal` 必须是大于零的无符号十进制，全部 revision/generation 必须是无符号十进制。`exception` 只允许过滤后的异常类型名，禁止异常消息或任意自由文本。

该 projection 必须是至多 `8192` bytes、至多 `40` 个非空行的 ASCII bytes，以单个 LF 结束且不含 CR；每个非换行 byte 必须位于 `0x20`–`0x7e`。header 后的行只能按顺序属于以下三种结构：

```text
workspace-chain index=N relation=root|cause|context exception=FilteredType
workspace-frame index=N file=FilteredSafePath function=FilteredFunction line=N
truncated=AllowedReason
```

exception chain 必须有 `1`–`12` 项，index 从 `1` 连续递增，首项固定 `relation=root`，header `exception` 必须等于首项异常类型；后续 relation 只允许 `cause` 或 `context`。frame 可有 `0`–`12` 项，index 从 `1` 连续递增，`line` 是无符号十进制；`file` 与 `function` 必须非空、已过滤且只含可打印 ASCII，不允许 locals、source line 或 raw provider/OS 文本。truncation 只能出现在 chain/frame 之后，同一 reason 不得重复，reason 闭集为：

```text
exception_type exception_chain exception_chain_cycle traceback_frames
traceback_filename traceback_function operation_id workspace_id tab_id
session_id runtime_id project_id profile_bytes
```

入口遇到非 ASCII、控制字符、CR、缺失末尾 LF、空行、超出 byte/行/chain/frame 上限、非法或不连续 index、未知 relation/truncation、损坏 frame、raw `message`/`repr`/`args`/`notes` 字段或任何未知/缺失/重复 header 字段时必须拒绝整个 projection，不得部分写出。该校验只证明 bytes 已由 runtime 过滤；`movix.application_entry` 仍不是 observer、typed intake、redactor、file/View/Copy writer、领域 owner 或异常 owner。

### 29.2 入口闭集与同批测试门

在相应顺序批正式扩展入口校验前，入口必须继续拒绝 `workspace_operation_failure`、`workspace_caught_exception`、`preview_admission_failure`、`preview_playback_failure`、`export_preflight_or_plan_failure`、`export_backend_failure` 与 `qt_theme_projection_failure`，即使其 bytes 其他部分看似符合安全格式。`001G1R` 不预先授权这些 future category，也不扩大 `001G2B`–`001G2G`；各批只能在其正式允许范围和复审中新增自己的闭集入口准入。

`001G2A` 必须在同一批由 `tests/test_application_entry.py` 证明入口接受上述唯一 runtime-filtered Workspace projection，并拒绝 raw message、未知/缺失/重复字段、future category、非 ASCII/控制字符/CR、末尾 LF 或行结构损坏、非法 chain/frame/truncation 及超限 bytes。`tests/app/test_local_diagnostics_runtime.py`、`tests/app/test_workspace_commands.py` 与既有 Qt composition 测试同时证明 private intake/profile、一次注入、`COMMITTED` + fallback、原 raw `Logger.exception` 删除以及无 observer 时无 root/stderr fallback。现有 lifecycle、fatal 和 Media Debug projection 的准入与拒绝测试必须原样保持，不得借本批放宽或重写其协议。

A6 的 terminal capability、A8 terminal-loss-first、唯一 runtime/terminal handoff、`WorkspaceCommandRouter(workspace)` 公共签名、package `__all__`、API Map、无 root handler/fallback 和 File/View/Copy/Debug 四 profile 隐私矩阵全部不变。任何实现若需要改变 Product 用户结果、A6/A8、Debug 隐私允许项、公开 API、Project/Workspace owner、持久 schema或增加第二 runtime/terminal 路线，必须停止并重新进入设计评审。

## 30. REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted`（2026-08-17）。复审核对了 §28–29 登记的五份生产源码与五份测试；其中 `src/movix/ui/qt/application.py` 无工作树差异，真实一次性绑定由既有 `WorkspaceWindow` composition 完成，因此不构成实现缺口。新增 `_WorkspaceDiagnosticsObserver`、Workspace input/context、canonical observation 与四 profile projection 全部保持 application-private，未进入 package `__all__`、API Map 或公共构造签名。

唯一准入仍是 `source=workspace` / `category=workspace_projection_degraded` / `code=program_settings_projection_refresh_failed` / `phase=program_settings_projection_refresh` / `lifecycle=committed` / `origin=workspace_command_router` / `command=edit.apply_program_settings`。Router 只在 Program Settings edit 已 `COMMITTED` 且 projection refresh 抛出异常后提交 exact origin、fallback revision 与 committed Project observation；返回值继续使用原 fallback workspace/target snapshot，不回滚或重放 edit。无 observer 时保持静默且无 root、`lastResort` 或 stderr fallback，原 raw `_LOGGER.exception` 已删除。

File、View、Details 与 Copy 的 Workspace 新增内容只含稳定 code/phase/lifecycle 和 alias correlation，不含异常链、frame、异常消息、raw 文本或 Workspace 异常的完整路径；Details 既有 001F7 Log directory 能力保持原边界。Debug 的唯一 Workspace family 严格服从 §29：固定 header 与闭集字段、同 owner correlation、`1`–`12` chain、`0`–`12` frame、显式 truncation、ASCII、`8192` bytes、`40` 非空行及整体拒绝规则。Application Entry 继续拒绝其余两个 Workspace category、全部 Preview/Export category 与 Qt theme category；lifecycle、fatal 与 Media family 未放宽。

既有实施证据为五份聚焦测试 `272 passed`、五份生产源码 `py_compile` 通过，diff/API/旧路线/入口闭集扫描通过。本文登记不重跑 pytest、GUI、`movix` 或 `movix --debug`，也不接受其余 Workspace、Preview、Export、Theme、完整 typed domain、FDL-07、正式入口 smoke、Linux或完整 PySide6 矩阵。唯一下一门是尚未开始的 `001G2B`；本登记不发布其源码提示词。

## 31. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR = Accepted`（2026-08-18）。本节正式 `REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1` 与 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1R`，且只重开 §28.3 中 `001G2B` 遗漏 Application Entry validator 源码与测试的问题。当前 `_TerminalCapability` 的字节校验实际位于 `src/movix/application_entry.py`，对应测试位于 `tests/test_application_entry.py`；不把二者纳入同批就无法同时满足 G2B Debug profile 与入口闭集。

本节 `SUPERSEDE REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 §28.3 original 001G2B row WITH the corrected 001G2B row in §28.3`。更正仅向原 G2B 文件表新增 `src/movix/application_entry.py` 与 `tests/test_application_entry.py`，不改变 A-G 顺序、其他批次文件、G2A 已接受 family、Product、Architecture、公共 API 或 owner。入口同批只可新增以下两个且仅两个 Workspace Debug family：

```text
workspace_operation_failure
workspace_caught_exception
```

本节是设计接受，不是源码实施接受。当前入口实现仍只接受 §29 的 `workspace_projection_degraded`，并继续拒绝上述两个 G2B category；只有后继 `001G2B` 按更正范围完成源码、测试、旧路线删除和实施复审后，才能登记其已接入。

### 31.1 `workspace_operation_failure` 封闭准入

该 family 只表达 `document.new`、`document.open`、`document.save`、`document.save_as`、`document.close` 与 `application.exit` 已进入合法 owner operation 后得到的真实 typed failure。固定 `source=workspace`、`category=workspace_operation_failure`、`origin=workspace_command_router`、`late_discarded=false`；普通成功、用户取消、`policy disabled`、command/continuation rejection、stale、closed、`SAVE_AS_REQUIRED` 引导分支和 `document.open_recent` 均不得进入该 family。

允许的 owner/code/phase/lifecycle/command 是以下闭集；表内集合还必须按同行组合验证，不得跨行拼接：

| owner | code 闭集 | phase 闭集 | lifecycle | command |
| --- | --- | --- | --- | --- |
| `workspace` path | `workspace_path_invalid` | `loading` | `rejected` | `document.open` |
| `workspace` path | `workspace_path_identity_unavailable` | `preparing` | `rejected` | `document.new`、`document.open`、`document.save`、`document.save_as` |
| `workspace` path | `workspace_path_identity_changed` | `preparing` | `rejected` | `document.save`、`document.save_as` |
| `workspace` path | `workspace_path_identity_changed` | `committing` | `rejected` | `document.open` |
| `workspace` path | `workspace_path_owned_by_other_tab`、`workspace_path_reserved` | `preparing` | `rejected` | `document.new`、`document.open`、`document.save_as` |
| `workspace` close | `workspace_close_blocked` | `tearing_down` | `pending` | `document.close`、`application.exit` |
| `workspace` exit plan | `workspace_exit_plan_invalid` | `waiting_for_decision` | `rejected` | `application.exit` |
| `project_storage` | `document_invalid_path`、`document_target_exists`、`document_source_not_file`、`document_access_denied`、`document_invalid_json`、`document_schema_unsupported`、`document_project_invalid`、`document_temp_create_failed`、`document_write_failed`、`document_verify_failed`、`document_disk_full`、`document_permission_denied`、`document_sharing_violation`、`document_replace_failed`、`document_atomic_publish_unsupported` | `load`、`round_trip`、`temp_create`、`write`、`flush`、`verify`、`publish`、`cleanup`；必须等于原 `ProjectStorageError.phase` | `rejected`；Close/Exit child Save 失败时为 `pending` | 六个允许 command 中与 exact owner operation 相符者 |
| `project_format` | `project_format_invalid_json`、`project_format_unsupported_schema`、`project_format_missing_field`、`project_format_unknown_field`、`project_format_invalid_field`、`project_format_reference_error`、`project_format_model_invalid` | `loading` | `rejected` | `document.open` |
| `project_session` | `project_session_publication_plan_mismatch` | `close_save_prepublication`、`exit_save_prepublication` | `pending` | `document.close`、`application.exit` |

`workspace_not_active`、`workspace_exit_in_progress`、`workspace_operation_active`、`workspace_operation_stale`、`workspace_tab_unknown`、`workspace_tab_not_ready`、`workspace_export_slot_occupied`、其余 `ProjectSessionErrorCode`、全部 `WorkspaceCommandRejectionCode` 与全部 `WorkspaceContinuationRejectionCode` 明确不在准入集合；不得用更宽的 owner enum、字符串前缀或“任意 workspace code”代替上表。

header 必须以独立 token `workspace` 开始，并恰好包含一次以下字段：

```text
run ordinal time source category owner code phase lifecycle late_discarded
origin invocation operation workspace workspace_revision command continuation
tab tab_revision session session_revision runtime runtime_revision
runtime_generation project project_revision command_revision
```

`invocation` 是 immutable `WorkspaceCommandOrigin.invocation_id`，`operation` 是实际 Workspace/ProjectSession/storage owner operation identity，两者不得互换；`workspace`、revision 与 `command` 来自同一 result/origin。`continuation` 只能是触发该结果的 exact Router continuation token，初始 dispatch 固定为 `-`。New/Open 的 target group固定全部为 `-`；Save/Save As/Close 必须带同一 origin target 的非 `-` tab/session/runtime/project identity 与 revision；Exit 只有 aggregate error 时 target group全部为 `-`，child failure 时必须全部来自同一 child，禁止部分 sentinel。只有 Save As 在 owner allocation 前检查 target identity 并返回 `workspace_path_identity_unavailable` 时允许 `operation=-`；同一 command 已分配 owner operation 后必须携 exact 非 sentinel identity，其他 operation failure 一律禁止该 sentinel。`command_revision` 始终是该 result 的 exact Workspace 或 target command revision。所有 identity 是 runtime 过滤后的非空单 token printable ASCII；sentinel `-` 只允许用于本段明示的无 owner 值。`ordinal` 大于零，全部非 sentinel revision/generation 是无符号十进制。

该 typed family 不携带 exception 实例，header 不得出现 `exception`，body 不得出现 `workspace-chain` 或 `workspace-frame`。header 后只可出现不重复的 `truncated=AllowedReason`，reason 闭集为：

```text
invocation_id operation_id workspace_id continuation_id tab_id session_id
runtime_id project_id profile_bytes
```

### 31.2 `workspace_caught_exception` 封闭准入

该 family 只表达 G2B owner 已经捕获、且不会交给唯一 fatal bridge 的未知异常。固定 `source=workspace`、`category=workspace_caught_exception`；code/phase/origin/lifecycle 必须逐行匹配以下矩阵：

| code | phase | origin | 非 late lifecycle | exact identity 要求 |
| --- | --- | --- | --- | --- |
| `workspace_continuation_dispatch_failed` | `continuation_dispatch` | `workspace_command_router` | `available` 或 `quarantined` | 六个允许 command 的 exact invocation + continuation；side-return 只可 `available`，其他 continuation 只可 `quarantined` |
| `workspace_lifecycle_dispatch_failed` | `lifecycle_dispatch` | `workspace_lifecycle_driver` | `failed` | exact lifecycle flow 的 invocation；`continuation=-` |
| `workspace_lifecycle_continue_failed` | `lifecycle_continue` | `workspace_lifecycle_driver` | `failed` | exact lifecycle flow 的 invocation + continuation |
| `workspace_exit_primary_continue_failed` | `exit_primary_continue` | `workspace_exit_driver` | `failed` | `command=application.exit` 的 exact invocation + primary continuation |
| `workspace_exit_return_continue_failed` | `exit_return_continue` | `workspace_exit_driver` | `failed` | `command=application.exit` 的 exact invocation + Return continuation |
| `workspace_active_task_terminal_failed` | `active_task_terminal` | `workspace_window` | `retryable` | `command=application.exit` 的 exact operation 与 affected child identity |
| `workspace_close_teardown_retry_failed` | `close_teardown_retry` | `workspace_window` | `retryable` | `command=document.close` 的 exact operation 与 target identity |
| `workspace_exit_teardown_retry_failed` | `exit_teardown_retry` | `workspace_window` | `retryable` | `command=application.exit` 的 exact operation；affected child 存在时携同一 child identity |
| `workspace_shell_effect_failed` | `shell_effect` | `workspace_shell_effect_executor` | `terminal` | exact invocation + effect id/kind；`operation=-`、`continuation=-` |

shell-effect 的 `effect_kind` 只允许既有七项 `set_export_panel_visible`、`activate_light_theme`、`activate_dark_theme`、`show_about`、`open_output`、`close_application`、`show_diagnostics`。这里只观察 Router 已签发 effect 的 Qt executor 失败：不得借此接纳 Export owner 的 admission/backend/job failure，也不得接纳 Theme owner 的 `capture/apply/restore` failure；后两者仍分别属于后续 G2E/G2F 与 G2G，入口继续拒绝其 category。

header 必须以 `workspace` 开始，并恰好包含一次以下字段：

```text
run ordinal time source category code phase lifecycle late_discarded origin
invocation operation workspace workspace_revision command continuation effect
effect_kind tab tab_revision session session_revision runtime runtime_revision
runtime_generation project project_revision command_revision exception
```

identity/revision/sentinel 规则与 §31.1 相同，并增加：非 effect 行固定 `effect=- effect_kind=-`；effect 行二者必须同时是 exact 非 sentinel；dispatch 行在 owner 尚未分配 operation 时才可 `operation=-`，已分配后必须使用 exact operation。`exception` 只允许过滤后的异常类型名，禁止异常消息或自由文本。

非 late 行固定 `late_discarded=false` 并使用上表 lifecycle。异常到达时原 operation/effect/continuation 已 terminal 才允许 `late_discarded=true lifecycle=terminal`；此时只投影到 Debug，仍须携带原 exact identity，File/View/Details/Copy 均不得建立条目。`late_discarded` 不得成为复活、重试、重新回调或改写终态的信号。

body 复用 §29 的 G2A Workspace grammar：必须有 `1`-`12` 个连续 `workspace-chain`，首项 `relation=root` 且类型等于 header `exception`；可有 `0`-`12` 个连续 `workspace-frame`；随后才可出现不重复 truncation。允许 reason 恰为：

```text
exception_type exception_chain exception_chain_cycle traceback_frames
traceback_filename traceback_function invocation_id operation_id workspace_id
continuation_id effect_id tab_id session_id runtime_id project_id profile_bytes
```

### 31.3 共同 byte grammar、整体拒绝与入口边界

两个新 family 与 G2A 一样，整体 projection 至多 `8192` bytes、至多 `40` 个非空行，只含 printable ASCII，以一个 LF 结束且不含 CR。required header 字段必须完整、唯一、非空；不允许未知字段、自由字段、重复字段或 category 间字段借用。chain/frame index 必须从 `1` 连续，relation、truncation、code/phase/origin/lifecycle/command/effect kind 与 sentinel 组合必须命中上述闭集。

任一非 ASCII/control/CR、缺失末尾 LF、空行、超限、非法 index/顺序、未知或交叉组合、缺失/重复/未知 header 字段、operation family 中的 exception/chain/frame、caught family 缺少 chain、非法 `late_discarded`、partial target group，或出现 `message`、`diagnostics`、`repr`、`args`、`notes`、locals、source line、secret/token、媒体字节、Project JSON、AI 原文、未过滤 provider/OS 文本时，入口必须拒绝整个 projection，写出零 bytes；不得宽松降级、部分写出或转交另一 validator。

入口只能验证 runtime 已过滤的 bytes。`movix.application_entry` 不创建 observation，不读取异常，不关联 owner，不生成 UI/file/View/Copy 文本，也不是 observer、redactor、writer、领域 owner、root handler 或通用异常出口。现有 lifecycle、fatal、Media 与 G2A Workspace validator 原样保持；入口继续拒绝全部 Preview/Export/Theme category，以及任何未列出的 Workspace category。

### 31.4 产品面、不变量与实施状态

File、View、Details 与 Copy 对两个 G2B family 只取得稳定 code、phase、lifecycle 和 alias correlation；不取得 exception chain/frame、完整本机路径、异常消息、raw diagnostics 或 raw 文本。普通 Workspace UI 只能从闭集 typed code 映射原功能文案，不得显示 `str(error)`、traceback、Debug projection 或 Diagnostics 文本。合法 Project/path/Save As/原状态文案仍属原功能 Contract，不作机械删除。

`WorkspaceCommandRouter(workspace)`、package `__all__`、API Map、Project/history/dirty/revision、single-use/quarantine、retry、terminal/stale/closed、A6/A8、terminal-loss-first、单一 runtime/terminal handoff 与普通 `movix` 全部不变。001G2BR 不接受 Preview、Export、Theme category、完整 typed domain、FDL-07、正式 `movix`/`movix --debug` smoke、Linux、完整 PySide6 矩阵或完整 Product；不新增 `AppError`、公共 DTO/API、第二 runtime/writer/redactor/observer、root handler、fallback、日志配置或 UI 改造。

## 32. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 = Accepted`（2026-08-18）。本节正式 `REOPEN REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR`，且只重开 001G2BR 更正后的 `001G2B` 文件表遗漏 Local Diagnostics runtime owner 源码与契约测试的问题。触发证据是当前 `src/movix/app/_local_diagnostics.py` 只实现 `workspace_projection_degraded` intake，既有 `_WorkspaceDiagnosticsObserver` 和 Router private Protocol 也只声明该方法；若不把 runtime owner 与其测试纳入同批，§31 已锁定的两个 G2B family 无法经同一个 observer 完成 private intake、过滤、四 profile 投影和入口闭集验证。

本节 `SUPERSEDE REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR corrected 001G2B file table WITH the current 001G2B row in §28.3`。更正只向 001G2BR 已接受的同批范围额外新增：

```text
src/movix/app/_local_diagnostics.py
tests/app/test_local_diagnostics_runtime.py
```

更正后的唯一 `001G2B` 范围恰为 8 份源码：`src/movix/app/_local_diagnostics.py`、`src/movix/app/workspace.py`、`src/movix/app/workspace_commands.py`、`src/movix/application_entry.py`、`src/movix/ui/qt/_workspace_command_effect_executor.py`、`src/movix/ui/qt/_workspace_lifecycle_driver.py`、`src/movix/ui/qt/_workspace_exit_driver.py`、`src/movix/ui/qt/product_shell.py`；以及 6 份测试：`tests/app/test_local_diagnostics_runtime.py`、`tests/app/test_workspace_commands.py`、`tests/app/test_workspace_native_cutover.py`、`tests/test_application_entry.py`、`tests/ui/test_qt_workspace_commands.py`、`tests/ui/test_qt_workspace_window.py`。

001G2BR2 不重开或改写 §31 的两个 family、字段矩阵、exact identity/sentinel、`late_discarded`、chain/frame/truncation、ASCII/byte/line 上限或整体拒绝规则。实施必须扩展同一个既有 private observer；不得新增 observer、public DTO/API、第二 runtime/writer/redactor、root handler、fallback 或第二产品路线。Preview、Export、Theme 和任何未列 category 继续拒绝；G2A、A6/A8、terminal-loss-first、四 profile、Project/history/dirty/revision、single-use/quarantine、retry、terminal/stale/closed、Media/fatal 既有协议全部不变。正常成功、取消、stale、closed 不建立泛化 observation。

本节是范围勘误与设计接受，不是源码实施接受。该勘误登记时 runtime 与 Application Entry 仍只接入 `workspace_projection_degraded`，并继续拒绝 `workspace_operation_failure` 与 `workspace_caught_exception`。完成本次勘误后，001G2B 的 owner、允许文件、闭集 Contract、验证门与停止线已完整，具备单独发布源码实施任务的条件；本节本身不发布任务、不实施源码，也不授权 Git 操作，现行实施状态见 §33。

## 33. REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted`（2026-08-18）。本次实施复审只接受 §31 两个 Workspace family 的真实 production consumer：`workspace_operation_failure` 覆盖 New、Open、Save、Save As、Close、Exit 的合法 owner operation failure；`workspace_caught_exception` 覆盖 continuation dispatch、lifecycle dispatch/continue、Exit primary/Return、active-task terminal、Close/Exit teardown retry 与 Router-issued shell effect executor 的已捕获未知异常。既有 owner 继续签发 exact origin/correlation、typed code、phase/lifecycle、revision 和恢复动作；runtime 只接收、验证、过滤和投影。

唯一 application-private runtime observer 已扩展为同一个 private intake，Application Entry 只验证 runtime 已过滤的 Debug bytes。两个 family 的 code/phase/lifecycle/command/effect/identity/sentinel、`late_discarded`、chain/frame/truncation、ASCII、byte/line 上限与整体拒绝规则均严格服从 §31；不新增 public DTO/API、第二 observer/runtime/writer/redactor、root handler、fallback、兼容字段或第二产品路线。

File、View、Details 与 Copy 只投影稳定 code、phase、lifecycle 和 alias correlation，不显示异常链、完整本机路径、raw message、raw Diagnostics 或 `str(error)`；普通 Workspace UI 文案使用闭集 typed code。合法的 Project/path/Save As/原功能状态文案继续保留。Debug 才投影经同一过滤管线许可的 exception chain、frame metadata 与冻结 owner correlation。`late_discarded=true` 且 `lifecycle=terminal` 的异常严格 Debug-only，不触发 retry、replay、current-tab 推断、continuation/teardown/effect 重放或业务状态改写。

Project、history、dirty、revision、single-use/quarantine、retry、terminal/stale/closed、A6/A8、terminal-loss-first、Media、fatal 与 G2A 协议保持不变；Preview、Export、Theme 及完整 typed domain 不在本接受范围。private project-correlation retention 未显式回收是留给 FDL-07 资源/旧路线审计的非阻塞残余风险，不形成公共缓存、第二 owner 或产品承诺。

证据按两轮独立登记，不相加：原聚焦门为 `68`、`59`、`453`、`98`、`42`、`43 passed`，8 份生产源码 `py_compile` 通过；聚焦返修为 3 份测试 `151 passed`，5 份生产源码 `py_compile` 通过。两轮均有 `git diff --check`、范围/API/第二 observer-writer/raw 路径扫描；既有 PySide6 disconnect warning 与 Windows 临时目录清理 warning 不改变测试退出码。本次文档复审不重跑 pytest、GUI、`movix` 或 `movix --debug`。

Preview、Export、Theme、完整 typed domain、正式入口 smoke、全量 pytest、Linux、完整 PySide6 矩阵和完整 Diagnostics Product 仍未接受；唯一下一门为更正范围内、尚未实施的 `001G2C`。

## 34. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR = Accepted`（2026-08-18）。本节正式 `REOPEN` §28.3 中 original `001G2C` 文件表及 Preview admission family 尚未锁定的严格字段/入口 grammar，并 `SUPERSEDE` original row WITH 本节和 §28.3 的 corrected row。触发事实是当前 `_WorkspaceDiagnosticsObserver` 只有 Workspace intake，`src/movix/application_entry.py` 仍拒绝 `preview_admission_failure`，而 `product_shell.py` 创建 `_WorkspacePreviewRuntime` 时尚未把同一个 private observer 传入；原三源三测文件表无法覆盖真实 runtime intake、Debug validator 和 composition handoff。

直接 Product 锚点只取 `RDI-REQ-074`–`RDI-REQ-079`、`RDI-SC-037`–`RDI-SC-041`，以及 Preview admission 适用子集 `PM-REQ-079`–`PM-REQ-083`、`PM-SC-027`、`PM-SC-028`、`PM-SC-030`、`PM-SC-031`、`PM-SC-033`。本登记不新增 Product 需求编号，不把 `001G2CR` 当作 Product 编号，也不宣称完整 Preview Product、`PM-SC-034`–`PM-SC-044`、Playback、Export、Theme 或 FDL-07 完成。

### 34.1 原表与更正表的精确比较

被 `SUPERSEDE` 的 original `001G2C` 表恰为 3 份源码与 3 份测试：

```text
Source:
src/movix/app/media_observation_planning.py
src/movix/app/preview_preflight.py
src/movix/ui/qt/_workspace_preview.py

Test:
tests/app/test_preview_program_preflight_adapter.py
tests/ui/test_qt_workspace_export_runtime.py
tests/ui/test_qt_workspace_window.py
```

更正表保留上述六条路径，并只新增三份源码与两份测试：

```text
Added Source:
src/movix/app/_local_diagnostics.py
src/movix/application_entry.py
src/movix/ui/qt/product_shell.py

Added Test:
tests/app/test_local_diagnostics_runtime.py
tests/test_application_entry.py
```

因此更正后的完整范围是 6 份源码、5 份测试，且没有删除、替换或扩大其他 G2C 路径。

#### 34.1.1 更正后的完整 001G2C 文件表

| 文件族 | 文件 | 该批唯一职责 |
| --- | --- | --- |
| Source | `src/movix/app/media_observation_planning.py` | 复用现有 Program evaluation 与 exact `MediaObservationScope`，为 plan phase 提供 owner-issued typed result；保持纯 planning、零媒体 I/O、零 Project mutation |
| Source | `src/movix/app/preview_preflight.py` | 复用现有 Preview Program/preflight result 和 exact correlation；把 blocked/invalid/stale/ready 分支交给 Preview admission owner，不保存异常文本 |
| Source | `src/movix/ui/qt/_workspace_preview.py` | 作为每标签 Preview runtime 的四 phase intake、identity/revision/stale/closed gate、typed UI 文案入口和 READY 前 decoder/controller gate；删除错误文本透传 |
| Source | `src/movix/app/_local_diagnostics.py` | 在既有 application-private observer 上增加唯一 `preview_admission_failure` intake、过滤和四 profile projection；不创建第二 observer/runtime/writer/redactor |
| Source | `src/movix/application_entry.py` | 在同一 `_TerminalCapability` validator 上增加严格 Preview Debug projection grammar；不观察 owner、不创建 observation、不生成文案 |
| Source | `src/movix/ui/qt/product_shell.py` | 从既有 runtime 取得同一 private observer，并对每个 Preview runtime 完成一次传递；不创建 observer、runtime 或第二 handoff |
| Test | `tests/app/test_preview_program_preflight_adapter.py` | exact Preview correlation、blocked/invalid/stale/ready 和 Project 不变 |
| Test | `tests/ui/test_qt_workspace_export_runtime.py` | Workspace Preview runtime 的 admission/refresh 与 no decoder side effect 回归 |
| Test | `tests/ui/test_qt_workspace_window.py` | per-tab runtime、cancel/stale/closed/late delivery、正常 target/path 和 teardown 回归 |
| Test | `tests/app/test_local_diagnostics_runtime.py` | 同一 observer 的 Preview intake、typed/caught 闭集、四 profile、安全过滤和 terminal late discard |
| Test | `tests/test_application_entry.py` | Preview Debug grammar 的合法接受、未知/交叉组合及整体拒绝；future category 仍拒绝 |

除上表外不得增加 `src/movix/ui/qt/application.py`、播放 worker、Preview panel、新文件、公共 DTO/API、package `__all__`、API Map 或第二测试 seam。`001G2C` 仍是设计接受后的唯一下一实施门；本登记不实施源码/测试，不发布源码提示词，不改变当前实现状态。

### 34.2 唯一 observer、composition 与 owner 边界

`LocalDiagnosticsRuntime` 继续是 application-global 唯一 runtime、writer 和 redactor，并继续只创建一个 `_WorkspaceDiagnosticsObserver`；这个同一个 observer 同时服务 Workspace 与 Preview。Preview 不拥有第二 observer、第二 runtime、第二 writer、第二 redactor、root logging 路线或兼容 fallback。Workspace 的既有 private binding 和 `WorkspaceCommandRouter(workspace)` 公共签名保持不变。

`product_shell.py` 的唯一新增职责是从同一 Diagnostics runtime 取得该 observer 引用，保存 composition handoff，并将同一个对象对每个标签的 `_WorkspacePreviewRuntime` 传递一次。Preview runtime 不从 current tab、Widget、panel 文本或全局 current state 反查 correlation。`application_entry.py` 只校验同一 runtime 已过滤的 Debug bytes；它不是 observation owner、exception owner、redactor、writer、UI 文案 owner 或 root handler。

Preview owner 继续拥有 batch plan/subscribe/delivery/preflight 的业务状态、typed result、request revision、runtime generation、cancel/stale/closed 语义、恢复动作和 Project/source context；Diagnostics observer 只验证、分类、过滤并生成投影。`preview_playback_failure` 属于后继 001G2D，本批不得提前接入。

### 34.3 `preview_admission_failure` phase 与 typed blocked 闭集

该 category 固定 `source=preview`、`category=preview_admission_failure`、`origin=workspace_preview_runtime`，`phase` 只允许 `plan`、`subscribe`、`delivery`、`preflight`。`code` 必须是以下 owner enum 的 exact `.value`，不得用前缀、任意字符串、自由文本或本地扩展码替代；同一 code 只能按表中 phase/lifecycle 组合出现，不得跨行拼接。

| phase | typed blocked code 闭集 | lifecycle | 异常字段/副作用 |
| --- | --- | --- | --- |
| `plan` | `invalid_project_type`、`core_graph_invalid`、`project_snapshot_mismatch`、`project_id_mismatch`、`sequence_id_mismatch`、`graph_id_mismatch`、`negative_time`、`range_empty`、`range_reversed`、`range_starts_at_or_after_eos`、`range_crosses_eos`、`audio_only_program`、`independent_audio_clip`、`text_clip`、`unrecognized_core_object`、`unrecognized_core_enum`、`required_semantic_fact_missing` | `blocked` | 无 exception instance、chain、frame；不创建 decoder/controller，不改 Project/history/dirty/revision |
| `subscribe` | 空集；subscribe 只有 caught exception 入口，见 §34.4 | 不适用 | 不把 subscribe rejection、cancel 或 pending 转成 typed blocked observation |
| `delivery` | `unsupported_locator`、`target_not_addressable_on_host`、`invalid_location`、`media_file_missing`、`media_access_denied`、`media_not_file`、`media_open_failed`、`media_probe_failed`、`media_dependency_missing`、`observation_changed`、`cadence_evidence_incomplete`、`worker_failed` | `failed` | 无 exception instance、chain、frame；不创建 decoder/controller，不改 Project/history/dirty/revision |
| `preflight` | `media_missing`、`media_offline`、`media_changed`、`media_observation_unknown`、`media_observation_failed`、`media_decode_failed`、`media_decode_unknown`、`binding_missing`、`binding_index_mismatch`、`binding_kind_mismatch`、`binding_format_id_mismatch`、`source_presentation_timing_missing`、`source_declaration_fact_missing`、`source_declaration_mismatch`、`video_coded_raster_missing`、`video_pixel_aspect_ratio_missing`、`media_audio_layout_unsupported`、`media_audio_layout_unknown`、`capability_unsupported`、`capability_unknown`、`consumer_kind_mismatch`、`correlation_component_mismatch`、`foreign_origin_component`、`component_revision_mismatch`、`missing_asset_evidence`、`duplicate_asset_evidence`、`unexpected_asset_evidence`、`contradictory_asset_evidence`、`missing_stream_evidence`、`duplicate_stream_evidence`、`unexpected_stream_evidence`、`contradictory_stream_evidence`、`missing_capability_evidence`、`duplicate_capability_evidence`、`unexpected_capability_evidence`、`contradictory_capability_evidence` | `blocked` | invalid preflight evidence is normalized to stable typed blocked code; no issue object/string, exception instance、chain、frame；不创建 decoder/controller，不改 Project/history/dirty/revision |

`plan` 的前三组 code 分别是现有 `ProgramInvalidCode`、`ProgramUnsupportedCode`、`ProgramUnknownCode`；`delivery` 是 `MediaObservationFailureReason` 中排除 `cancelled`、`stale`、`closed` 后的失败集合；`preflight` 是现有 `ProgramPreflightBlockedCode` 与 `ProgramPreflightInvalidCode` 的并集。`ProgramPreflightStaleCode` 全部不在本 category code 集合中，stale 结果直接丢弃，不建立 observation。`ready`、`pending`、成功、用户取消、policy disabled、`cancelled`、`stale`、`closed` 和正常 late delivery 均不建立 observation。

### 34.4 caught exception 闭集与 lifecycle 矩阵

Preview runtime 只能在同一 phase 瞬时把已捕获异常交给同一 observer；canonical observation 不保存异常实例。caught exception 的 code/phase/lifecycle 闭集恰为：

| code | phase | 非 late lifecycle | late lifecycle | late 条件 |
| --- | --- | --- | --- | --- |
| `preview_plan_exception` | `plan` | `failed` | `terminal` | 已进入终态后才捕获；仅 Debug，`late_discarded=true` |
| `preview_subscribe_exception` | `subscribe` | `failed` | `terminal` | 已进入终态后才捕获；仅 Debug，`late_discarded=true` |
| `preview_delivery_exception` | `delivery` | `failed` | `terminal` | 已进入终态后才捕获；仅 Debug，`late_discarded=true` |
| `preview_preflight_exception` | `preflight` | `failed` | `terminal` | 已进入终态后才捕获；仅 Debug，`late_discarded=true` |

非 late caught exception 固定 `late_discarded=false`；typed blocked 固定 `late_discarded=false` 且永不使用 `terminal`。除表中组合外，`pending`、`ready`、`available`、`cancelled`、`stale`、`closed`、其他 phase/lifecycle 或其他 code 均拒绝。终态后的 caught exception 不复活 batch、subscription、callback、decoder、controller、Preview state、Project/history/dirty/revision 或任何 retry/replay；不产生 File/View/Details/Copy observation。

### 34.5 exact correlation 与 sentinel

每条合法 Preview observation 必须来自同一个 immutable runtime origin，并恰带以下 exact correlation：

```text
tab_id session_id runtime_id runtime_generation
project_id project_revision source_context_id source_context_revision
request_id request_revision batch batch_revision subscription
```

其中 `batch` 是 owner-issued `MediaObservationBatchDelivery.evidence_set_id` 的安全 identity alias，`batch_revision` 是该 delivery 的 exact `revision`，`subscription` 是 owner-issued batch subscription identity；它们不得从 current tab、current Widget、panel 文本、Project path 或异常文本推导。`request_id`/`request_revision` 必须来自该 Preview runtime 的 exact request；Project、source context、tab/session/runtime generation 必须来自同一 plan/request origin。

`plan` 允许 `batch=-`、`batch_revision=-`、`subscription=-`；`subscribe` 也只能在尚未建立 subscription 时使用这三个 `-`。`delivery` 与 `preflight` 必须同时带非 `-` 的 exact `batch`、十进制 `batch_revision` 和 `subscription`。其他 identity 必须为 runtime 过滤后的非空 printable-ASCII 单 token；所有 revision/generation 必须为无符号十进制。任何缺失、重复、交叉 owner、revision mismatch、foreign origin、current-tab 推导或部分 sentinel 均拒绝整体 projection。

### 34.6 四 profile、安全投影与 Preview UI

File、View、Details、Copy 只允许投影稳定 `source/category/code/phase/lifecycle`、run 和 alias correlation；不得出现 exception instance、chain/frame、`str(error)`、`failure.message`、`str(issue)`、raw provider/OS text、完整 owner identity、完整路径、Project JSON、媒体字节或 Widget 文本。Debug 允许在同一 runtime filter 后附加完整安全 identity、revision/generation/batch/subscription、过滤后的 exception type、chain 和 frame metadata；仍禁止 raw message、`repr`、args、notes、locals、source line、secret/token、媒体内容、Project JSON 和未过滤 provider/OS 文本。chain/frame/truncation 的入口 byte grammar以§34.7和§14.23为准。

Preview UI 必须由完整 typed code map 取得稳定文案；未知 code、issue object、exception object、`failure.message`、`str(error)`、`str(issue)` 和任何 provider/OS 文本都不得作为可见文案或 Diagnostics 输入。失败/取消/stale/closed 分支不改 Project/history/dirty/revision；最终 `ProgramPreflightReady` 之前不得创建 decoder/controller。正常 Preview media target/path 和用户选择的 target/path 继续属于 Preview/Export 功能界面，保留且不转移到 Diagnostics sink。

### 34.7 Application Entry strict ASCII grammar

Preview Debug projection 只能由同一 runtime 生成并交给既有 `_TerminalCapability`。入口必须保持 ASCII、字段唯一性、组合闭集、byte/line 上限、显式 truncation 和整体拒绝：

- projection 以独立 token `preview` 开始，所有非换行 byte 只能是 printable ASCII `0x20`–`0x7e`，不得有 CR/control/非 ASCII，必须以唯一末尾 LF 结束；最多 `8192` bytes、最多 `40` 个非空行；
- typed header 必须恰好一次包含 `run ordinal time source category origin code phase lifecycle late_discarded tab session runtime runtime_generation project project_revision source_context source_context_revision request request_revision batch batch_revision subscription`，不得缺失、重复、为空或增加字段；typed header 禁止 `exception`、chain、frame；
- caught header 在同一字段集上只增加一次 `exception`；非 late caught 需要 `1`–`12` 个连续 chain、`0`–`12` 个连续 frame，首个 chain relation 固定 `root`，后续只允许 `cause|context`，frame index 从 `1` 连续；late caught 只允许 Debug，`lifecycle=terminal`、`late_discarded=true`，不进入其他 profile；
- chain/frame 后才允许不重复 `truncated=AllowedReason`，reason 闭集为 `exception_type`、`exception_chain`、`exception_chain_cycle`、`traceback_frames`、`traceback_filename`、`traceback_function`、`tab_id`、`session_id`、`runtime_id`、`project_id`、`source_context_id`、`request_id`、`batch_id`、`subscription_id`、`profile_bytes`；
- 任一未知 category/code/phase/lifecycle/origin/组合、future category（未来 category 整体拒绝）、未知/缺失/重复字段、非法 sentinel、损坏或缺失 chain/frame、raw `message`/`repr`/`args`/`notes`/locals/source line/provider/OS text、超 byte/line/chain/frame 或不合 grammar 的 truncation 均拒绝整个 bytes，写出零 bytes，不做部分投影或 fallback。

在 `001G2C` 实施前，入口继续只接受已实现的 lifecycle/fatal/Media/G2A/G2B Debug families，并继续拒绝 `preview_admission_failure`、`preview_playback_failure`、全部 Export/Theme category 和任何未登记 future category。本节只锁定后继实施时的 Preview validator boundary，不表示当前 Application Entry 已接受 Preview category。

### 34.8 实施门、验证与停止线

实施前必须在六源五测范围内证明：四 phase 正常/typed/caught/terminal-late 矩阵；exact tab/session/runtime generation、Project/source-context/request revision、batch/subscription correlation；File/View/Details/Copy 与 Debug 独立投影；strict Entry grammar；失败、取消、stale、closed、正常 late delivery 无 observation；READY 前无 decoder/controller；失败路径不修改 Project/history/dirty/revision；Preview UI 无 raw error/message/issue 透传；同一 private observer 只注入一次且 Workspace/Preview 共用。

本设计不运行 pytest、py_compile、GUI、`movix` 或 `movix --debug`，不暂存、提交或推送。任何实现若需要增加播放 worker、Preview panel、`src/movix/ui/qt/application.py`、新文件、第二 observer/runtime/writer/redactor、公共 DTO/API、Project mutation、`preview_playback_failure`、Export/Theme family、fallback 或未列 code/field/phase/lifecycle，立即停止并回流新的设计门。

## 35. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted`（2026-08-18）。本次只接受 §34.1.1 六份源码、五份测试范围内已经存在的 Preview admission Diagnostics 实施；不扩大文件、Product、公共 API 或 owner 边界。`preview_admission_failure` 的 typed 闭集与四个 caught exception code 与 §34.3/§34.4 一致：plan 为 Program Invalid/Unsupported/Unknown 的 17 个值，subscribe typed 为空，delivery 为排除 `cancelled`/`stale`/`closed` 后的 12 个 Media failure 值，preflight 为 34 个 Program preflight blocked/invalid 值。

实施复审确认：有效 admission 的 caught exception 为 `failed`；stale、closed 或 terminal 后的 caught exception 只为 Debug `terminal`、`late_discarded=true`，不产生 File/View/Details/Copy，不复活 Preview state、subscription、callback、decoder、controller、retry/replay 或其他业务终态。正常成功、pending、取消、policy disabled、stale、closed 与正常 late callback 不建立该 observation。`tab/session/runtime/runtime_generation/project/project_revision/source_context/source_context_revision/request/request_revision` 及 delivery/preflight 的 owner-issued `batch/batch_revision/subscription` 均来自冻结 admission snapshot；刷新和双 tab 不共享 correlation。

READY 前不创建 decoder/controller；plan、subscribe、delivery、preflight 的失败、取消、stale、closed 不修改 Project/history/dirty/revision。Preview UI 与四 profile 不消费 `str(error)`、`failure.message`、`str(issue)`、provider/OS 原文或完整路径；Entry grammar 只接受已登记 Preview family，允许 frame 文件名内部 ASCII 空格，拒绝 `=`、控制字符、非 ASCII、额外字段和结构注入。`product_shell.py` 只把同一个 private observer 注入每个 Preview runtime；未接入 `preview_playback_failure`、playback、Export、Theme、公共 API 或第二 observer/runtime/writer/redactor 路线。

既有回流证据（本轮不重跑）为 §34.1.1 六份源码的 `py_compile` 通过及五份测试合计 `247 passed`。retired admission/correlation 未显式回收，保留为 FDL-07 非阻塞资源审计风险，不宣称已解决。Preview 完整产品、playback、Export、Theme、FDL-07、正式入口 smoke、全量 pytest、Linux 和完整 PySide6 矩阵仍未接受；唯一下一门为尚未开始的 `001G2D`。本登记不暂存、提交或推送。
## 36. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR = Accepted`（2026-08-18）。本节显式 `REOPEN` §28.3 的 original `001G2D` row，并 `SUPERSEDE` 该原表，改以本节、AV Preview Coordination §23 和 Application Entry §14.25 的共同闭集为唯一 corrected `001G2D` Contract。触发事实是当前 `preview_playback_failure` 的真实输入边界横跨 `src/movix/app/av_preview.py`、audio/video worker、playback port、Preview controller/panel；同一 observer 的 intake 实际位于 `src/movix/app/_local_diagnostics.py`，playback Debug bytes 的 validator 实际位于 `src/movix/application_entry.py`。原表遗漏这两个源码 owner 及其直接测试 owner，无法实现已经 Accepted 的播放 category，也无法在同批证明 strict intake 与 Entry grammar。

直接 Product/Contract 锚点仍只使用已经 Accepted 的 `RDI-REQ-074`–`079`、`RDI-SC-037`–`041`、`PM-REQ-079`–`083`、`PM-SC-029`、`PM-SC-032`、`PM-SC-033` 及 AV Preview Coordination §9–§10、§20。`001G2DR` 不新增 Product 选择、需求编号、公共 API、持久 schema、恢复动作、Preview/Export/Theme owner 或跨 owner 事务；它只把已接受的 playback Diagnostics 行为变成可实现的单一 implementation gate。源码和测试仍尚未实施。

### 36.1 original row 与 corrected file table

被 `SUPERSEDE` 的 original `001G2D` 表恰为 6 份源码与 5 份测试：

```text
Source:
src/movix/app/av_preview.py
src/movix/ui/qt/_workspace_preview.py
src/movix/ui/qt/audio_playback.py
src/movix/ui/qt/real_media.py
src/movix/ui/qt/av_preview_controller.py
src/movix/ui/qt/preview_panel.py

Test:
tests/app/test_av_preview_coordinator.py
tests/app/test_preview_audio.py
tests/ui/test_qt_audio_playback.py
tests/ui/test_qt_preview.py
tests/ui/test_qt_workspace_window.py
```

更正只新增真实的 strict intake/Entry owner 及其直接测试 owner：

```text
Added Source:
src/movix/app/_local_diagnostics.py
src/movix/application_entry.py

Added Test:
tests/app/test_local_diagnostics_runtime.py
tests/test_application_entry.py
```

因此 corrected `001G2D` 的完整范围固定为 8 份源码、7 份测试：

| 文件族 | 文件 | 该批唯一职责 |
| --- | --- | --- |
| Source | `src/movix/app/av_preview.py` | 保持 coordinator 对 playback state、generation、device epoch、frame/error/worker result 和 close/retry 的唯一拥有；只允许 exact current typed failure 进入 ERROR，不把迟到结果重新接回当前 state |
| Source | `src/movix/ui/qt/_workspace_preview.py` | 在既有每标签 runtime 中保留同一 observer、exact tab/session/runtime correlation、typed code 文案与 Retry/UI 边界；不创建第二 playback state、observer 或 fallback |
| Source | `src/movix/ui/qt/audio_playback.py` | 约束 audio worker 与 audio playback port 的 typed `PlaybackError`/`PlaybackPortFailure` mapping、cooperative cancel 和 worker late drop；不把 raw message/details 转给 UI 或 Diagnostics |
| Source | `src/movix/ui/qt/real_media.py` | 约束正式 video worker 的 typed media failure、exact request/generation late drop；文件内旧 `RealMediaAdapter`/`decode_preview_frame` 已随后续 Preview 持久解码 cutover 删除，本批 typed failure/late drop 约束继续适用于正式 video worker |
| Source | `src/movix/ui/qt/av_preview_controller.py` | 只接收既有 audio/video typed signals、把 exact failure/result 交回 coordinator，并保持 close/disconnect exactly-once；不拥有 observer 或错误文案 |
| Source | `src/movix/ui/qt/preview_panel.py` | 删除 playback error/Diagnostics 的 raw exception message、raw diagnostics、provider/OS 文本透传；错误可见文案只从完整 typed code map 取得，正常 media target/path 仍属于 Preview 功能界面 |
| Source | `src/movix/app/_local_diagnostics.py` | 在同一个 application-private observer/runtime/writer/redactor 上增加唯一 `preview_playback_failure` intake、过滤和四 profile projection；不创建第二 observer、公共 DTO/API 或第二写入路线 |
| Source | `src/movix/application_entry.py` | 在既有 `_TerminalCapability` 上增加独立 playback-family strict validator；不观察 owner、不创建 observation、不生成 UI 文案，也不放宽 admission grammar |
| Test | `tests/app/test_av_preview_coordinator.py` | coordinator 的 typed code、kind、generation/device epoch/request、ERROR-only Retry、stale/closed/terminal 结果和 close 不变量 |
| Test | `tests/app/test_preview_audio.py` | Preview audio projection 的 core/audio plan、binding、buffer、clock、device failure typed code 和正常/取消路径 |
| Test | `tests/ui/test_qt_audio_playback.py` | audio worker/port 的 typed failure、cooperative cancel、port code mapping、request identity 和关闭后的 late signal |
| Test | `tests/ui/test_qt_preview.py` | Preview panel 的稳定 typed code 文案、raw message/raw diagnostics/provider/OS 文本隔离 |
| Test | `tests/ui/test_qt_workspace_window.py` | per-tab runtime、Retry/seek/refresh、cancel/stale/closed/late playback、controller teardown 与同一 observer handoff |
| Test | `tests/app/test_local_diagnostics_runtime.py` | 同一 observer 的 playback intake、kind/code/phase/lifecycle/correlation 闭集、四 profile、安全过滤和 terminal-late discard |
| Test | `tests/test_application_entry.py` | 独立 playback Debug grammar 的合法接受、admission/playback 交叉拒绝、未知字段/未来类别/结构注入和整体拒绝 |

`src/movix/app/playback.py` 是既有 typed foundation owner，不是本批新增 consumer 文件；`src/movix/ui/qt/application.py`、`src/movix/ui/qt/product_shell.py`、旧 Preview adapter、新文件、Export、Theme、Project mutation、正式 smoke 和 FDL-07 均不在 corrected 表中。`product_shell.py` 已由 G2C 负责把同一 observer 注入每个 Preview runtime，G2D 不得重复 handoff。

### 36.2 唯一 observer、owner 边界与有效准入

`LocalDiagnosticsRuntime` 继续是 application-global 唯一 runtime、writer 和 redactor；既有 `_WorkspaceDiagnosticsObserver` 是 Workspace、Preview admission 与 Preview playback 的唯一 observer。G2D 只增加该 observer 的一个 private typed intake，不增加 callback、root handler、logger adapter、兼容字段、fallback、第二 runtime/writer/redactor 或公开入口。`application_entry.py` 只校验同一 runtime 已过滤的 Debug bytes，不能反向读取 coordinator、worker、port、panel、current tab 或 exception instance。

`preview_playback_failure` 的固定公共字段语义为 `source=preview`、`category=preview_playback_failure`、`origin=workspace_preview_runtime`。每条非 late observation 必须同时满足以下条件；任一条件不满足即整体丢弃，不建立 profile：

| 条件 | strict requirement |
| --- | --- |
| immutable application origin | `tab_id`、`session_id`、`runtime_id`、`runtime_generation`、`project_id`、`project_revision`、`source_context_id`、`source_context_revision`、`request_id`、`request_revision` 全部由同一 Preview runtime 在请求建立时签发；不得从 current tab、Widget、panel 文本、Project path 或异常文本补值 |
| playback generation | `generation` 必须是 coordinator 当前 exact generation；seek、refresh、retry、edit/refresh 和 close 的边界按 AV §9–§10 建立新 generation，worker/port 不得自行推进或重用旧 generation |
| device epoch | `device_epoch` 必须是 coordinator 当前 exact audio device epoch；reset、seek/edit 的设备重建、underrun/discontinuity recovery 和 close 的 epoch 变化只由 coordinator 拥有。video worker 输入允许现有 typed `0` sentinel，但 observer 必须在接纳前归一化为当前 coordinator epoch，canonical projection 不得把未解释的 sentinel 当 correlation |
| request identity | 必须是当前 owner-issued request alias。audio request 以 exact `(generation, device_epoch, request_id)` 匹配；video request 以 exact generation、timeline sample/clip identity 匹配；port failure 必须绑定产生该 failure 的当前 coordinator operation。alias 必须已过滤为非空 printable-ASCII 单 token，不能编码 raw path、PCM/frame bytes、provider 文本或异常 message |
| source phase | `phase` 必须与实际捕获边界一致：`coordinator`、`audio_worker`、`video_worker` 或 `port`；coordinator 接收 worker/port error 不得把原 phase 改写成 coordinator |
| active lifecycle | coordinator/runtime 未 closing/closed，request 仍是当前 active request，state 尚未进入 `ended`、`error` 或 `closed`，且 typed/caught input 的 generation/device epoch/request identity 全部匹配；Retry 只在当前 `PlaybackStatus.ERROR` 由用户明确触发，并先建立新 generation |

`PlaybackError.message`、`PlaybackError.details`、`PlaybackPortFailure.message` 和异常实例只是 intake 瞬时输入；canonical observation 不保存或透传它们。`PlaybackPortFailure` 的自由 `code` 字段只能在 AV §23.2 的 recognized kind/code/phase 闭集内接纳；未知 code 不得作为稳定 code 写出，也不得以 `getattr(error, "code", ...)` 形成 fallback。

### 36.3 playback typed code、phase 与 caught exception 闭集

`PlaybackErrorKind` 仍是唯一四值闭集：`core`、`media`、`audio_device`、`playback`。以下表是当前 coordinator、audio/video worker 和 port owner 可产生的完整 playback typed code 闭集；同一 code 不得跨表制造新的 kind/phase 组合：

| phase | kind | exact code closed set |
| --- | --- | --- |
| `coordinator` | `core` | `invalid_project`、`invalid_time`、`frame_misaligned`、`unsupported_conform`、`unsupported_operation` |
| `coordinator` | `media` | `media_binding_missing` |
| `coordinator` | `audio_device` | `audio_output_device_missing`、`audio_output_fatal` |
| `coordinator` | `playback` | `playback_audio_decoder_missing`、`playback_audio_result_mismatch`、`playback_buffer_discontinuity`、`playback_buffer_identity_mismatch`、`playback_buffer_payload_invalid`、`playback_clock_invalid`、`playback_plan_invalid`、`playback_plan_no_progress` |
| `audio_worker` | `media` | `media_access_denied`、`media_audio_layout_unsupported`、`media_audio_pts_discontinuity`、`media_audio_sample_mapping_invalid`、`media_audio_sample_rate_mismatch`、`media_audio_sample_unavailable`、`media_audio_timing_unavailable`、`media_binding_id_mismatch`、`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_missing`、`media_decode_failed`、`media_dependency_missing`、`media_file_missing`、`media_not_file`、`media_open_failed`、`media_presentation_offset_mismatch`、`media_resample_failed`、`media_resample_output_short`、`media_resample_phase_unrepresentable`、`media_seek_failed` |
| `video_worker` | `media` | `media_access_denied`、`media_binding_id_mismatch`、`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_missing`、`media_decode_failed`、`media_dependency_missing`、`media_file_missing`、`media_frame_unavailable`、`media_image_conversion_failed`、`media_not_file`、`media_open_failed`、`media_seek_failed`、`media_target_not_addressable`、`media_time_out_of_range`、`media_timing_unavailable`、`unsupported_media_target` |
| `port` | `audio_device` | `audio_output_device_missing`、`audio_output_fatal`、`audio_output_format_unsupported`、`audio_output_io_failed`、`audio_output_open_failed` |
| `port` | `media` | `media_target_not_addressable`、`unsupported_media_target` |
| `port` | `playback` | `playback_buffer_discontinuity`、`playback_buffer_payload_invalid`、`playback_clock_invalid`、`playback_device_epoch_mismatch` |

`audio_worker` 的 `media_*` 集合来自当前 `playback_audio.py`、`media.playback_audio` 与 PyAV dependency boundary；`video_worker` 的集合来自当前 `real_media.py` decode path。`port` 同时覆盖 `PlaybackClockPort`、`AudioDevicePort`、`AudioDecoderPort` 与 `VideoDecoderPort` 的同步边界；当前 video port 没有额外 typed literal，不得因此新增空的第二 category。当前 audio decoder request 中的 `invalid_media_uri` 是任意异常 code fallback，明确不属于闭集；G2D 实施必须把未识别的 port exception 归一为下表 caught code。

caught exception 也只有以下四项，且必须按实际捕获边界配对：

| phase | exact caught code | non-late lifecycle | terminal-late lifecycle |
| --- | --- | --- | --- |
| `coordinator` | `preview_playback_coordinator_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |
| `audio_worker` | `preview_playback_audio_worker_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |
| `video_worker` | `preview_playback_video_worker_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |
| `port` | `preview_playback_port_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |

现有 worker 对可预期的 generic decode failure 已归一为 typed `media_decode_failed`；该路径不得再发出第二条 caught observation。`AudioDecodeCancelled` 是 cooperative cancellation，不是 failure，绝不建立 observation。已识别的 `PlaybackPortFailure` 只能按 typed 表接纳；未知 `kind`/`code`、异常 `message`、异常 `repr` 或 provider/OS 文本都不能变成新的 stable code。

### 36.4 lifecycle、late result 与 state 不变量

以下矩阵是唯一准入结果：

| 输入/时序 | File/View/Details/Copy | Debug | 业务 state 与 callback |
| --- | --- | --- | --- |
| exact current typed `PlaybackError` / recognized port failure | 建立 `failed` observation | 同一 observation 的过滤技术 projection | coordinator 进入 ERROR；只保留当前 generation/epoch/error；不改 Project/history/dirty |
| exact current caught exception | 建立稳定 caught code 的 `failed` observation | 可附过滤后的 type/chain/frame metadata | 原 owner 处理既有 failure；不得用异常文本决定 state |
| normal success、frame、PCM、audio observation、`PlaybackWorkerFinished` | 不记录 | 不记录 | 正常更新现有 playback state；worker finished 不转 Diagnostics failure |
| 用户取消、Pause/Stop、`AudioDecodeCancelled`、用户离开 Retry 等待 | 不记录 | 不记录 | cancel 既有 request；不伪造成功、失败或 Retry 完成 |
| policy disabled、admission blocked、未 READY | 不记录 playback category | 不记录 | 属于 `preview_admission_failure` 或正常 policy owner；不得创建 playback observation |
| stale generation、stale device epoch、stale request identity | 不记录 | 不记录 | 直接丢弃；不覆盖 frame/error/request，不推进 generation/epoch |
| closed/closing、正常 late result 或已取消但仍非 terminal 的 late result | 不记录 | 不记录 | 不调用 observer/UI callback，不复活 state/frame/request |
| 业务已进入 `ended`、`error` 或 `closed` 后才捕获 exception | 不记录 | 只记录 `terminal` + `late_discarded=true` | 不复活 state/frame/callback/Retry，不重放、不推进 generation/device epoch |
| 已终态后才到达 typed `PlaybackError` 或 recognized port failure | 不记录 | 不记录 | typed late 与 normal late 相同，直接丢弃；不把 typed failure 伪装成 caught exception |

`PlaybackStatus.ERROR` 是当前 playback generation 的失败终态；Retry 只能由原 UI 的明确 Retry intent 触发并建立新 generation。任何 late input 不得触发 Retry、重新发 request、恢复 callback、写入新的 frame/error、改变 generation 或 device epoch。coordinator 的内部 `audio_output_underrun`、`audio_clock_epoch_discontinuity`、`hard_video_rebuffer` 和 worker finished 标记继续是 playback state-machine 内部事件，不是 `preview_playback_failure` observation。

### 36.5 四 profile、UI 与 strict Entry 边界

File、View、Details、Copy 对 playback 只允许稳定 `source/category/code/phase/lifecycle`、run 和受限 alias correlation；不得带 `kind`、generation/device epoch 的未过滤值、request identity 原文、exception chain/frame、`PlaybackError.message`、`PlaybackError.details`、`PlaybackPortFailure.message`、raw Diagnostics、完整路径、媒体字节或 provider/OS 文本。Debug 才允许在同一 redactor 后附加完整且经过验证的 tab/session/runtime/project/source/request/generation/device epoch/request alias、`kind` 以及过滤后的 exception type/chain/frame/安全技术 metadata。任何原始异常 message、`repr`、`args`、`notes`、locals、source line、secret/token/credential、Project JSON、媒体内容和未过滤 provider/OS 文本继续禁止。

Preview UI 只接受完整 typed code map 的 stable label；未知 code、异常 object、异常 message、raw diagnostics、raw provider/OS text 均拒绝显示。正常 Preview media target/path 仍是 Preview 功能界面允许的用户事实，不是 Diagnostics profile，也不因此删除或降级。Export、Theme、Project mutation、正式 smoke 和 FDL-07 不在本批。

Playback Debug bytes 必须交给既有 `_TerminalCapability` 的独立 playback-family grammar；它不能复用或放宽 §34.7 的 `preview_admission_failure` grammar。完整 header、body prefix、字段/phase/code/lifecycle 组合、chain/frame/truncation、ASCII、8192-byte/40-line 上限和整体拒绝以 Application Entry §14.25 为唯一 entry authority；admission 的 `batch`/`batch_revision`/`subscription` 字段在 playback family 中整体非法。

### 36.6 历史实施门与停止线

在 corrected `001G2D` 的设计登记时，它是 G2C 之后唯一下一实施门，且当时尚未实施。实施任务只能使用 §36.1 的 8 源 7 测文件表，并以 AV §23 的 typed/caught 闭集、§36.2 的准入、§36.4 的 late 矩阵、四 profile 和 Entry §14.25 的独立 grammar 为验收 oracle。聚焦验证必须覆盖每个 phase 的 valid/typed/caught/terminal-late、generation/device epoch/request identity、Retry/new generation、cancel/stale/closed/normal late、UI raw leakage、single observer/runtime/writer/redactor 与 admission/playback cross-family rejection。G2D-G2G 与 FDL-07 的当前工作树技术状态以 §37 为唯一当前表述；本节不再宣称存在“下一实施门”。

本设计阶段不运行 pytest、py_compile、GUI、`movix` 或 `movix --debug`，不修改源码、测试、Product、公共 API、`__all__`、API Map，不暂存、提交或推送。任何实现若需要新的 Product 选择、第二 observer/runtime/writer/redactor、跨 owner state/schema/transaction、`src/movix/app/playback.py` 的新公共面、未列文件、未列 code/phase/lifecycle/field、旧 Preview adapter 接线、Export/Theme/Project mutation、fallback 或第二 diagnostics route，必须停止并回流，不得继续使用本 Accepted 登记。

## 37. FDL-07 当前树状态收口（2026-08-20）

本节只登记当前工作树已有的技术证据与未完成的正式入口门，不改写前述历史 Accepted 设计/实施记录，也不构成新的 Product、Architecture、ADR、Contract 或最终 Accepted 登记。`VERIFIED` 在本节只表示自动化技术证据已经具备，不表示完整产品或发布完成。

| 状态 | 当前事实 | 边界 |
| --- | --- | --- |
| `VERIFIED` | G2D-G2G consumer 路径的技术接线与 FDL-07 自动审计已有证据，覆盖四 profile 隔离、秘密过滤、terminal-late Debug-only、cancel/stale/closed/normal late 静默、单一 Diagnostics runtime、Preview retired admission 单槽退休，以及 HMAC alias 无历史映射和有界化。 | 仅登记当前树的技术证据；不称为最终 Accepted、完整 Preview/Export/Theme/Diagnostics Product 或发布完成。 |
| `VERIFIED` | 既有自动验证回流为 `python -m pytest -q`：`2621 passed, 0 skipped, 27 warnings`；`git diff --check` 通过。 | 本次文档状态收口不重新执行 pytest、`py_compile`、GUI 或 smoke；上述数字只沿用已有证据。 |
| `DEFERRED` | 正式 `movix` 与 `movix --debug` Windows GUI smoke 尚未执行。当前环境为 SSH，无法进行 Windows 原生交互；这不是功能失败。 | 恢复条件：回到可交互 Windows 环境后，以项目副本运行现有 `movix` 与 `movix --debug` A-D smoke，按 [Desktop Application Entry / Welcome](DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) 的现有入口清单验收。 |
| `DEFERRED` | 最终正式复审、Accepted 登记与提交资格均保持未完成。 | 必须在正式 Windows smoke 完成后，结合文档、范围、全量自动证据和战略门统一复审；本节不授予提交、暂存或发布资格。 |
| `DEFERRED` | G2D-G2G consumer 路径之外的旧 `str(error)` 站点仍未清理。 | 旧 raw Diagnostics 路线已清理的表述仅限 G2D-G2G consumer 路径；不得表述为全仓 raw 路线清零，范围外站点继续 `DEFERRED`。 |

本节不改变 Project、history、dirty、revision、Preview/Export 业务语义或任何公开行为，也不改变现有 owner、API、Product 需求、Contract 和历史 Accepted 记录。

## 38. `REVIEW-IMPL-LOCAL-DIAGNOSTICS-CONSUMER-CLOSEOUT-001G3` Accepted（2026-08-20）

本节完成 G2D-G2G consumer 接线与 FDL-07 的统一正式实施复审，并 `SUPERSEDE` §37 中“正式 Windows smoke、最终复审与提交资格尚未完成”的两项 `DEFERRED`。§37 继续保留为人工门关闭前的历史状态；本节是该范围的当前结论。

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-CONSUMER-CLOSEOUT-001G3 = Accepted`。接受范围仅包括 Preview playback、Export admission/preflight/plan、Export coordinator/backend/job/lease、Qt Theme、对应 Application Entry grammar，以及 FDL-07 对 Preview retired admission 和 Diagnostics alias 的有界化返修。上述路径继续复用唯一 application-global observer/runtime/writer/redactor、四 profile 和严格 family-specific Entry grammar；普通 UI 只消费稳定 typed projection，Debug 才接收同一 redactor 后的异常链、frame、路径和 owner correlation。成功、取消、stale、closed、正常 late result 保持静默，terminal-late exception 只按各自 Contract 进入一次 Debug projection。

最终自动证据为 `python -m pytest -q`：`2621 passed, 0 skipped, 27 warnings`，退出码为 `0`；`git diff --check` 通过。自动门同时覆盖 terminal-loss-first、无 file fallback、Retry 新 identity/lease、Preview 单槽退休、HMAC alias 无历史映射、秘密过滤、ASCII/截断、跨 family 拒绝，以及 Project/history/dirty/revision 与 Preview/Export 业务状态不被 Diagnostics 改写。27 条 warning 均为既有 PySide/libpyside disconnect cleanup `RuntimeWarning`，没有新增 pytest warning、失败或超时。

用户随后在可交互 Windows 环境通过正式 `movix` 与 `movix --debug` A-D smoke。Debug run `377f463d34ab4792aef34891d94f336a` 的正式 file sink 逐值记录 `ordinal=1 runtime_started` 与 `ordinal=2 runtime_stopped`，进程正常退出；终端出现的 `av_preview_controller.py:240` PySide disconnect warning 与 §19、Application Entry §14.10 已登记的既有非阻塞 cleanup 噪声一致，不是 Diagnostics event、raw traceback、fatal 路径或 terminal failure。

本接受不扩大为完整 Diagnostics Product、完整 Preview/Export/Theme Product、Linux、完整 `PySide6>=6.8,<7.0` 矩阵、手动日志清理、上传、遥测、诊断包或 Recovery/Delivery summary。G2D-G2G consumer 路径之外的旧 `str(error)` 站点仍为 `DEFERRED`；不得把本接受表述为全仓 raw logging 清零。没有公共 API、schema、第二 observer/runtime/writer/redactor、root logging handler、fallback、Project mutation 或新的 Product 路线。

## 39. `REPAIR-CONTRACT-WORKSPACE-PATH-IDENTITY-REASON-001` Accepted（2026-08-21）

本修复因正式`movix --debug PATH_TO_PROJECT`出现`workspace_path_identity_unavailable`但Debug只保留顶层code、无法区分失败阶段而`REOPEN` §31.1与§33中该单一operation row。用户可见拒绝、UI文案、Workspace fail-closed path identity规则、其他G2B family及四profile隐私边界均不改变。

`workspace_operation_failure` Debug header在`continuation`后新增且必须恰好一次包含`reason`。除`workspace_path_identity_unavailable`外，所有operation row固定`reason=-`；该path row只允许以下封闭、安全、无路径/消息的阶段码：

```text
identity_inspection_failed path_normalization_failed path_resolution_failed
parent_resolution_failed parent_identity_failed directory_case_rule_unavailable
directory_case_rule_invalid target_identity_failed
```

未知reason、WinError/errno文本、异常类型名、完整路径、raw message、`repr`、provider/OS文本或任意自由值必须由runtime intake或Application Entry整体拒绝。File、View、Details、Copy不增加`reason`；普通UI仍只映射稳定`workspace_path_identity_unavailable`。Debug只投影owner已经归一化的阶段码，不接收异常实例、chain或frame，也不创建第二observer/runtime/writer/redactor。

路径身份实现继续在无法证明时拒绝，不得假定Windows目录一定大小写不敏感、不得重试后静默降级。Win32目录case-rule查询必须以pointer-sized`HANDLE`签名关闭每个成功打开的目录handle；这只修复native handle生命周期，不改变identity算法、Project/history/dirty/revision、Workspace transaction、公开API或持久schema。

### 39.1 同一正式命令的后续根因澄清（2026-08-21）

对用户原始`av_sync_preview_project.movix.json`进行owner级精确复现后，确认该次拒绝发生在物理identity port之前：Workspace把Open source误用了New/Save As的规范`.movix`目标校验，再把该`ValueError`错误归类为`workspace_path_identity_unavailable`。因此§39的Win32 handle修复与阶段reason仍是有效的资源/诊断返修，但不能被表述为已证明该次用户事件由Win32 case-rule查询造成。

现行修复按既有v0.4-only Contract恢复边界：Open接收绝对现有普通文件，再由唯一reader按内容严格要求`schema == "movix.project.v0.4"`；文件名可为技术fixture使用的`.movix.json`。New与Save As继续只产生规范`.movix`目标。路径参数本身非法时使用既有`workspace_path_invalid`，只有进入物理identity port后无法建立身份才使用`workspace_path_identity_unavailable`及§39的封闭`reason`。这不增加legacy schema、fallback reader、第二path owner或公开API。

## 40. `DESIGN-QTQUICK-TIMELINE-C4-RHI-DIAGNOSTICS-001`（`DECIDED`，2026-08-30；形成时状态）

本节是 C4 唯一 `QQuickView + QWidget.createWindowContainer()` 路线的 RHI/backend/device-state/lifecycle evidence Contract 收口。以本节形成时为准，main 已完成唯一 `QQuickView + QWidget.createWindowContainer()` Timeline 生产接线，并已同批删除旧 Timeline QGraphics 路线；当时 C4 总体仍为 `FRONTIER`。本节把真实 Qt Quick runtime observation 接到既有 `movix.app` Local Diagnostics runtime 的唯一 private observer、canonical observation、redaction 和 sink profile；不建立第二 runtime、writer、redactor、observer、命令或持久 schema。当前 C4 evidence与状态见§40.10。

### 40.1 唯一 owner、source 与 canonical input

| 边界 | 唯一职责与硬约束 |
| --- | --- |
| Qt source | `src/movix/ui/qt/_timeline_quick_adapter.py` 是唯一 source。它在现有 `QQuickView`/container generation 内读取安全的 Qt API，先把 enum、device state、lifecycle 和已有 typed renderer failure 归一为标量，再调用现有 `_WorkspaceDiagnosticsObserver` 的 private intake；不写文件、不接触 `LocalDiagnosticsRuntime` sink、不传 Qt object。 |
| composition handoff | 现有 `src/movix/ui/qt/product_shell.py` 只把同一个 application-global observer 传给每个现有 Timeline adapter。`src/movix/ui/qt/application.py` 继续只创建一个 runtime、fatal bridge 和 `WorkspaceWindow`，不增加第二 handoff 或第二 composition。 |
| Diagnostics consumer | `src/movix/app/_local_diagnostics.py` 中现有 `LocalDiagnosticsRuntime`、`_WorkspaceDiagnosticsObserver`、canonical pipeline、file writer 和既有 Debug terminal writer 是唯一真实 consumer；View、Details、Copy 对本 family 不成为新 consumer。 |
| 业务 owner | Timeline adapter、render owner、Project、history、revision、dirty、selection 和 close/rebuild state 继续由既有 Qt/Core/UI owner 拥有。Diagnostics 只能旁观已经归一化的技术事实。 |

canonical source input 是一个封闭的 private scalar row，字段固定如下；`QQuickView`、`QQuickGraphicsDevice`、`QSGRendererInterface`、异常实例和任何 native object 都不能跨越 adapter/observer 边界：

| 字段 | 封闭值与准入规则 |
| --- | --- |
| `source` | 固定 `qt`。 |
| `category` | 固定 `timeline_renderer_runtime_observation`；不得借用 `preview_playback_failure`、`qt_theme_projection_failure` 或其他 family。 |
| `origin` | 固定 `timeline_quick_adapter`；不是自由 provider 名称。 |
| `embedding` | 固定 `qquickview_window_container`，只代表 `QQuickView + QWidget.createWindowContainer()`，不记录 object name、地址或 class repr。 |
| `backend` | 只接受 §40.2 的实际 `graphicsApi()` allowlist token；无法安全取得 allowlist token 时，在能安全形成并准入的情况下只接受 `unavailable` sentinel，否则静默隔离；该 sentinel 不得被解释为实际 backend。 |
| `device_state` | 只接受 `present`、`null`、`unavailable`，规则见 §40.3。 |
| `generation` | adapter 当前 renderer generation 的非负整数；不得从 tab、Project、Widget 或 QML property 推导。 |
| `lifecycle` | 只接受 `initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`typed_failure`、`release`。 |
| `failure_code` | 非 `typed_failure` 固定为 `-`；`typed_failure` 只接受 §40.4 的现有 renderer failure code。不得携带异常文本或自由 code。 |

既有 runtime 为每条已接受 canonical observation 生成自己的 `run_id`、UTC `timestamp` 和全局 `ordinal`；`ordinal` 是唯一顺序字段，不接受 Qt timestamp、frame serial、native address 或 source 自造 correlation。family row 不含 `tab_id`、Project identity、selection identity、media identity 或任何视觉 payload。

### 40.2 graphics API allowlist

实际 backend 只能由 `QQuickView.rendererInterface().graphicsApi()` 返回的 `QSGRendererInterface.GraphicsApi` 成员映射得到。RHI 后缀别名归一到同一个 ASCII token；不得调用 `str()`/`repr()`，不得把任意 `.name`、provider 文本或 OS 文本直接写出。

| Qt `GraphicsApi` member | canonical `backend` |
| --- | --- |
| `OpenGL`、`OpenGLRhi` | `opengl` |
| `OpenVG` | `openvg` |
| `Direct3D11`、`Direct3D11Rhi` | `direct3d11` |
| `Direct3D12` | `direct3d12` |
| `Vulkan`、`VulkanRhi` | `vulkan` |
| `Metal`、`MetalRhi` | `metal` |
| `Software` | `software` |
| `Null`、`NullRhi` | `null` |

`Unknown`、API 缺失、返回值不是登记成员、allowlist 映射失败或调用失败时，在能安全形成并通过既有 observer intake 的情况下，canonical row 的 `backend` 只能是 `unavailable` sentinel；若连该 sentinel 都无法安全形成或准入，则静默隔离、不建立该 row。不得用 `unknown`、异常类型、异常 message 或 guessed backend 补值。`unavailable` 只说明“本次没有安全观察到实际 allowlisted backend”，不是新增 Qt backend。

当前 adapter 的 `renderer_capability`（例如 `hardware_rhi`、`software_rhi`、`degraded`）继续是 UI-private state，不复制为第二 Diagnostics field；本 family 的稳定 capability evidence 只由 allowlisted `backend`、三值 `device_state` 和 closed lifecycle code 表达。

### 40.3 device-state allowlist

device observation 只从当前 `QQuickView`（`QQuickWindow` API）的 `graphicsDevice().isNull()` 得到：

| 安全观察结果 | `device_state` | 允许内容 |
| --- | --- | --- |
| `graphicsDevice()` 得到可安全调用的 `QQuickGraphicsDevice`，且 `isNull()` 返回 `False` | `present` | 只记录状态，不记录 device object。 |
| 同一安全调用返回 `True` | `null` | 只记录状态，不把 null 解释为硬件缺失原因。 |
| API 不存在、device object 不可用、`isNull()` 抛出/返回非布尔值或 observer 无法安全完成 | 能安全形成并准入时为 `unavailable`；否则静默隔离 | 不记录异常、地址、repr、provider/OS 文本。 |

`QQuickGraphicsDevice` 的 native handle/pointer、地址、vendor、driver、adapter、serial、device name、PCI/硬件标识和 OS 原文全部拒绝。能安全形成并准入的 `unavailable` 是受限能力事实；observer 无法安全观察或准入时静默隔离。device state observation failure 不能升级为 renderer failure，也不能改变 renderer、Project 或 close 语义。

### 40.4 bounded renderer lifecycle 与顺序

同一 renderer generation 由 adapter 的 private per-generation gate 只接受每个 lifecycle code 一次；runtime 不接收 adapter object identity。接受顺序使用既有 runtime `ordinal`，并满足 `release` 终止、不得倒退或重复：

| lifecycle | 真实 source boundary | 每 generation 上限 |
| --- | --- | ---: |
| `initialization` | 唯一 QQuickView 与 window container 成功建立并进入现有 renderer 生命周期 | 1 |
| `scenegraph` | 当前 generation 的 `sceneGraphInitialized` | 1 |
| `after_synchronizing` | 当前 generation 的 `QQuickWindow.afterSynchronizing` 首次有效回调 | 1 |
| `after_frame_end` | 当前 generation 的 `QQuickWindow.afterFrameEnd` 首次有效回调 | 1 |
| `typed_failure` | 当前 generation 首次进入既有 `_RENDERER_FAILURE_CODES` typed failure | 1 |
| `release` | revoke/close/teardown 使 generation 失效前的唯一释放边界 | 1 |

正常 generation 可以没有 `typed_failure`；失败 generation 可以在已到达的正常阶段后增加一次 `typed_failure`，然后至多一次 `release`。缺失的中间阶段不伪造成功或 failure。`afterSynchronizing` 与 `afterFrameEnd` 只取首次当前回调；后续逐帧回调不建立 observation，不记录 frame count、frame time、分位数、vsync/compositor latency 或性能结论。

`typed_failure` 的 `failure_code` 只允许既有 adapter closed set：`qml_load`、`rhi`、`scenegraph`、`frame_lifecycle`、`projection_apply`。adapter 对 Qt `sceneGraphError` 等输入只能映射成这些稳定 code；observer observation failure、allowlist miss、device unavailable 或 record limit 不得冒充其中任何 renderer failure。

每个 Timeline adapter 在一次 Diagnostics run 内最多接受 32 个 renderer generation；每个 generation 最多 6 条 family row，整个 run 的 family row 总数最多 192 条。32-generation source gate 是 adapter private，不把 tab identity 写进 canonical row。达到上限后，既有 observer 只拒绝新的 family input，不写截断 raw fallback、不写第二 marker、不改变 renderer 或业务状态；每条 profile 仍受既有 `_MAX_PROFILE_BYTES = 8192` 及 `10 MiB / 200 MiB / 30 天 / 20 个历史` file policy 约束。

### 40.5 既有 profile 投影

canonical row 经过现有一次 redaction 后，由现有 runtime 独立投影。family-specific payload 只允许 `embedding`、`backend`、`device_state`、`generation`、`lifecycle`、`failure_code`；`source`、`category`、`origin` 是固定 admission metadata，`run_id`、`timestamp`、`ordinal` 是既有 runtime envelope。

| profile | 本 family 的允许结果 |
| --- | --- |
| File | 保留一条最小 ASCII safe summary，包含固定 family metadata、embedding、backend、device state、generation、lifecycle、failure code 与既有 run/ordinal/time。不得包含任何 Qt/native/raw material。 |
| Debug | 可取得同一条已验证的 technical metadata，包含与 File 相同的 family fields；不得因为 Debug 增加 exception chain/frame、object repr/address、路径、provider/OS 文本或 hardware identity。它仍通过既有 terminal writer 和 strict projection boundary。 |
| View | 不为该 family 自动建立当前 Diagnostics summary、capability item、error item 或新 UI 文案；既有 View projection 保持不变。 |
| Details | 不自动加入 Timeline renderer、backend、device 或 lifecycle item；既有 Details 的 session-only 规则保持不变。 |
| Copy | 不自动加入 backend/device/generation/lifecycle/failure field，不改变 Copy preview、确认、取消或 payload category；既有 Copy redaction 保持不变。 |

Open Log Folder 仍只是既有 file sink 的显式动作，不是第二 reader、第二 writer 或第二 evidence route。正式 C4 GUI/RHI File 证据使用 normal `movix PATH_TO_PROJECT` run；Debug terminal/File 同一 run 投影一致性另使用 `movix --debug PATH_TO_PROJECT` run。两次 run 各自共享自己的既有 runtime 但具有不同 `run_id`；普通 run 不存在 Debug terminal projection，`--debug` 不增加新的 profile 或命令。

### 40.6 正常、失败、取消/关闭、降级与隐私矩阵

| 情形 | canonical / profile 结果 | renderer、Project 与 lifecycle 不变量 |
| --- | --- | --- |
| 正常 | 当前 generation 至多按顺序得到 `initialization`、`scenegraph`、首次 `after_synchronizing`、首次 `after_frame_end`、`release`；File/Debug 只出现允许字段。 | 保持唯一 QQuickView/container；不改变 Project、history、revision、dirty、selection。 |
| typed failure | 既有 `qml_load`/`rhi`/`scenegraph`/`frame_lifecycle`/`projection_apply` 只形成一次 `typed_failure`，随后至多一次 `release`；不透传异常。 | 继续使用 Architecture §6 的 revoke/teardown/rebuild；不切 QGraphics/QQuickWidget，不由 Diagnostics 决定失败或恢复。 |
| cancel / close | 当前 generation 只在有效 release boundary 形成一次 `release`；cancel、close、revoke、rebuild 后的 late callback 不建立任何 family row。 | 不复活 renderer、envelope、selection、callback 或 close；既有窗口/Workspace 语义不变。 |
| stale / out-of-order / duplicate | adapter gate 拒绝旧 generation、重复或倒退的 lifecycle 和逐帧回调；runtime 只为已接受 row 分配单调全局 ordinal，不写 Debug-only late row。 | 不推进 generation、不恢复 acceptance、不追加 file/View/Copy/Debug evidence。 |
| degraded / unavailable | `software`、`null`、`backend=unavailable` 和/或 `device_state=null/unavailable` 在能安全形成并准入时只作为安全能力事实；不加入 raw reason。 | 保留同一 QQuickView/container；不能安全观察或准入的输入静默隔离，不变成业务/renderer failure，不建立 fallback。 |
| observer missing / intake rejected / unsafe observation / family cap | 不建立 row 或 projection，静默隔离；不向其他 logger、stderr、file、View 或 raw fallback 转发。 | renderer、Project、history、revision、dirty、selection、close 和既有 error semantics 全部保持。 |
| file sink `OSError` | 服从既有 logging degraded；不建立 file fallback、marker 或第二 sink。 | 应用继续运行，renderer、Project、history、revision、dirty、selection、close 和业务结果不变。 |
| Debug terminal 生命线失效 / terminal write failure | 不建立 renderer `typed_failure`，不建立 raw fallback 或第二 projection。 | 严格服从 RDI-REQ-075..079/A8，立即强退整个 Debug 进程，不执行正常 Close/Exit，不等待 Workspace/task/export，不写假的 `Workspace CLOSED` 或 Recovery；未保存内容可能丢失。terminal loss 不是 renderer failure，close 语义不宣称不变。 |
| unexpected runtime / canonical pipeline internal exception | 本 family 不自创新政策；继续交给既有 Diagnostics/fatal owner。 | 不由本 family 推断 renderer、业务或 close 结果；既有 owner 的 fatal/非 fatal 语义优先。 |
| privacy input | 只接受固定 ASCII token、非负 generation、固定 lifecycle/failure closed set；任何 Project/tab/selection/media/path/object/exception/provider/OS material 整体拒绝。 | 拒绝是 Diagnostics 内部结果，不向 Qt UI 或业务 owner 回写，不改变原错误和生命周期。 |

### 40.7 privacy 禁止项与 source-to-sink 矩阵

| 数据 | intake | File / Debug | View / Details / Copy |
| --- | --- | --- | --- |
| backend | 仅 allowlist mapping；`Unknown`/自由值拒绝或归一为 `unavailable` sentinel | 仅 canonical token | 不新增投影 |
| device | 只取 `isNull()` 的三值结果 | 只写 `present/null/unavailable` | 不新增投影 |
| generation / order / lifecycle | adapter 当前 generation + 既有 runtime ordinal | 只写非负数和 closed code | 不新增投影 |
| typed failure | 只接受既有五值 code | 只写 code；不读取异常对象 | 不新增投影 |
| Qt/native/provider/OS | object、pointer、address、repr、vendor、driver、serial、device name、OS/provider text 一律不接纳 | 一律禁止 | 一律禁止 |
| Project/tab/selection/media/visual | 不接纳、不推导、不从 Widget/QML 文本补值 | 一律禁止 | 一律禁止 |
| exception | 本 family 不接收 exception instance、message、args、chain、traceback | 只允许已归一的 typed failure code | 一律禁止 |

所有拒绝发生在唯一 private observer/canonical admission 内；不得以 `str(error)`、`repr(error)`、`getattr` fallback、Widget 文本、QML property、路径、日志内容或第二 redactor 补偿。file 与 Debug 的“同一 technical metadata”不放宽共同 privacy boundary。

### 40.8 真实 consumer、后续实现文件与手动证据

本决定形成时的后续实现只能在战略复审后，以单一可验证批次接线以下既有文件；不新建文件、不新增公共导入、不修改 Project schema：

| 文件 | 后续唯一职责 |
| --- | --- |
| `src/movix/app/_local_diagnostics.py` | 在现有 `_WorkspaceDiagnosticsObserver`/`LocalDiagnosticsRuntime` 中增加该 family 的 private scalar validator、canonical context、bounded admission 和 File/Debug projector；复用现有 redaction/sink，禁止 View/Details/Copy 自动投影。 |
| `src/movix/ui/qt/_timeline_quick_adapter.py` | 从当前 QQuickView 读取 allowlisted `graphicsApi()`、`graphicsDevice().isNull()`，接入六段 lifecycle 和 generation gate；只调用 observer，不直接写文件。 |
| `src/movix/ui/qt/product_shell.py` | 将既有 application-global observer 传给每个现有 Timeline adapter；不创建 per-tab observer/runtime。 |
| `src/movix/application_entry.py` | 仅在既有 Debug strict grammar 需要时增加该 family 的已验证 projection parser；只消费 runtime 已过滤 bytes，不观察 Qt、不创建 observation。 |
| `tests/app/test_local_diagnostics_runtime.py` | 覆盖 closed input、allowlist/device states、`32/6/192` bound、File/Debug 同值、View/Details/Copy 无新增、privacy 和 observer failure isolation。 |
| `tests/ui/test_qt_timeline_quick_adapter.py` | 覆盖单一 QQuickView/container 的六段 lifecycle、首次 callback gate、typed failure、revoke/close/rebuild 和 stale/late 静默；不把 offscreen 作为产品证据。 |
| `tests/ui/test_qt_workspace_window.py`、`tests/test_application_entry.py` | 覆盖同一 observer handoff、per-tab isolation、strict Debug projection admission 与既有 Workspace/terminal 不变量。 |

正式 C4 GUI/RHI File 证据入口：

```powershell
movix PATH_TO_PROJECT
```

Debug terminal/File 同一 run 投影一致性证据入口：

```powershell
movix --debug PATH_TO_PROJECT
```

在交互式 Windows 环境中，前一条 normal run 只检查正式 GUI 与 File evidence；后一条 `--debug` run 检查既有 Diagnostics Debug profile、A8 terminal 生命线以及该 run 内 File/Debug terminal 的同一已验证 technical metadata。两次运行具有不同 `run_id`，普通 run 不存在 Debug terminal projection；`--debug` 只验证既有 Diagnostics Debug profile 和 A8，不替代正式 C4 GUI 证据。人工门确认真实 allowlisted backend、三值 device state、generation/ordinal/lifecycle 有界顺序、failure/release、重复 frame 不写入，以及 File/Debug/View/Details/Copy/privacy 矩阵。offscreen、单元测试、examples、private spike 或 API introspection 只能作为技术回归/诊断，不能证明 C4 `VERIFIED`、`Accepted`、可进入 C5 或完成。不得创建临时窗口、harness、第二命令、PowerShell UI Automation 或 GUI fallback。

### 40.9 状态、Frontier、Deferred 与停止线（形成时登记）

- `DECIDED`：本节已经收口 family、唯一 owner、canonical scalar input、backend/device allowlist、六段 bounded lifecycle、既有 profile surfaces、`32/6/192` 上限、privacy 禁止项和正式手动证据命令。
- `VERIFIED（局部实现事实，不等同于当时 C4 状态）`：本节形成时 main 已完成唯一 `QQuickView + QWidget.createWindowContainer()` Timeline 生产接线，并已同批删除旧 Timeline QGraphics 路线。
- `FRONTIER`：本节形成时 C4 总体仍未收口；专用 evidence 接线清理、正式 GUI、生产 RHI 原始证据和最终战略复审仍待完成。当前 C4由§40.10登记为`VERIFIED`。
- `DEFERRED`（本节形成时）：本 family 的源码/测试接线、完整 pytest、正式 GUI/RHI smoke、save/reopen、Preview/Export/Diagnostics isolation、性能最终门、C5 和发布复审仍未完成；006D不把这些历史待完成项改写成当前 C4门，本节不改变 Architecture/ADR-0007 的状态。
- 本设计文档批未修改Context、Timeline Product、Performance、Architecture、ADR、API Map、源码、测试、配置或Git metadata；该表述属于形成时记录。
- 形成时后续实现严格限于§40.8列出的8个既有文件；当前 C4文档收口不新增文件或公共面。
- 若后续实现要求第9个文件、新文件、public API、raw device/driver data、新runtime/writer/redactor、第二renderer/fallback，或Product/Architecture/Contract无法同时成立，必须停止并回流CONFLICT。

### 40.10 `DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`（`VERIFIED`，2026-09-02）

`C5`、完整 Timeline/Product、完整 Diagnostics、真实 media performance 与发布继续保持 `DEFERRED`。

006B 清理与 006C 正式 Windows GUI/RHI evidence 已完成当前 owner 收口。C4 唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`；旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 均不存在。`005H` 正式 Windows GUI evidence保持`VERIFIED`；006B已删除 C4 专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。

006C 正式 Normal与Debug evidence保持`VERIFIED`：Normal run=`5ecb63214413409aa574ecd36682577e`，Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`。两次 run 均为`embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期为`initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无`typed_failure`。File/Debug技术元数据一致、`run_id`不同；`826dab3f...`不属于最终配对。

`direct3d11`与`device_state=null`只是本次技术观察，不是硬件承诺、性能 SLA或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign已撤销，不构成当前门。本`VERIFIED`只表示 Qt Quick Timeline 单 renderer 原子切换、当前约定 GUI范围、006B清理和生产 RHI evidence闭合；不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance或发布完成。`RDI-REQ-080–090`与`RDI-SC-043–047`的设计状态仍为`DECIDED`，不因本证据变为完整 Diagnostics Product或新的兼容承诺。

## 41. `REVIEW-DESIGN-AND-IMPL-LOCAL-DIAGNOSTICS-MEDIA-IMPORT-REVIEW-001G4` Accepted（2026-09-13）

本节只闭合 Media Import Review（正式 Media Panel → Import Media 的 Strict review 对话框）typed 失败/成功在唯一 Diagnostics runtime 中的观察。触发证据是正式 `movix --debug` 导入 `474992de886e1fa58fc15a3e3449f373.mp4` 时，UI 显示“媒体检查失败；请重试该文件”，但 Debug terminal 与 File log 只有 `runtime_started` 与 timeline renderer 事件，无法区分损坏文件、不支持的编码、PyAV/依赖缺失、文件不存在/无权限、baseline changed/offline 与迟到结果。本节不改变 Media 准入、Project、history、dirty、revision、Asset/Stream/binding identity 或既有 owner 边界；Diagnostics 只旁观 `MediaImportReviewDialog` 已经归一的 typed outcome。

### 41.1 REOPEN / SUPERSEDE 与唯一 owner

`REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2` 及 §25.2、§28.1 中“普通成功不建立 observation”的 Media Import 子集，并 `SUPERSEDE` 为：本 family 可记录 probe 成功、review 确认与 Workspace 事务最终 outcome，以便与失败/取消/迟到结果关联。该例外严格限于 `media_import_review`；Workspace、Preview、Export、Media（worker/delivery/continuation）、Qt Theme 及其他 family 的普通成功仍不得建立 observation，也不授权通用 trace、逐帧记录或新的 verbosity policy。

唯一 consumer 是既有 `LocalDiagnosticsRuntime` / `_WorkspaceDiagnosticsObserver`、canonical observation、redaction、file writer 与 Debug terminal writer。family 有两个按职责分离的 source：`MediaImportReviewDialog` 只投递它真正能观察的 review/probe 结果，而 `WorkspaceWindow._import_media` 的 Workspace Import 路径投递 review 对话框无法观察的 commit/discard outcome（`media_import_committed`/`media_import_discarded`）；`origin` 因此只接受 `media_import_review_dialog` 与 `workspace_media_import` 两个 allowlist 值。composition 仍只把同一个 application-global observer 传给该对话框与 shell；不存在第二 runtime、writer、redactor、observer、file fallback 或 root/stderr 输出。UI 只通过既有 `getattr(observer, "_observe_media_import_review", None)` 可调用边界投递纯标量，不直接写文件、终端或 View。

### 41.2 封闭 canonical input

固定 `source=media_import`、`category=media_import_review`、`origin ∈ {media_import_review_dialog, workspace_media_import}`，字段恰为：

```text
run ordinal time source category phase lifecycle late_discarded origin
review item asset code reason
```

`run`、`ordinal`、`time` 由唯一 runtime 签发。`review` 是每次 review 对话框的 opaque id，`item` 是每个 review item 的 opaque 源上下文 id，`asset` 是已匹配的既有 Core Asset id 或 `-`；三者在 File/View/Copy 中经既有 HMAC alias，在 Debug 中保留 runtime 过滤后的完整值。`late_discarded` 是布尔值。`code` 只接受下表闭集，且必须同时等于该行的 `phase`/`reason`/`lifecycle`，不得跨行拼接；未知 code、非布尔 `late_discarded`、空/带空格/sentinel identity、非 ASCII 或控制字符一律在 private intake 整体拒绝并且不产生任何 sink 输出。

| phase | code 闭集 | reason | lifecycle |
| --- | --- | --- | --- |
| `stat` | `selected_path_is_not_file`、`media_not_file` | `file_not_regular` | `failed` |
| `stat` | `media_file_missing` | `file_missing` | `failed` |
| `stat` | `media_access_denied` | `access_denied` | `failed` |
| `stat` | `media_file_unavailable` | `file_unavailable` | `failed` |
| `probe` | `media_dependency_missing` | `dependency_missing` | `failed` |
| `probe` | `media_open_failed` | `container_open_failed` | `failed` |
| `probe` | `media_has_no_supported_streams` | `no_supported_streams` | `failed` |
| `probe` | `media_timing_unavailable` | `timing_unavailable` | `failed` |
| `probe` | `unsupported_display_transform` | `display_transform_unsupported` | `failed` |
| `probe` | `media_decode_failed` | `decode_failed` | `failed` |
| `probe` | `media_probe_failed` | `probe_failed` | `failed` |
| `probe` | `media_probe_succeeded` | `probe_succeeded` | `ready` |
| `probe` | `media_probe_cancelled` | `probe_cancelled` | `cancelled` |
| `baseline` | `media_baseline_failed` | `baseline_failed` | `failed` |
| `baseline` | `file_changed_while_checking` | `source_changed_during_probe` | `stale` |
| `classify` | `file_changed_since_review` | `source_changed_after_review` | `stale` |
| `classify` | `media_duplicate_match` | `duplicate_match` | `ready` |
| `classify` | `media_duplicate_unverified` | `duplicate_unverified` | `failed` |
| `classify` | `media_duplicate_changed` | `duplicate_changed` | `failed` |
| `classify` | `media_duplicate_ambiguous` | `duplicate_ambiguous` | `failed` |
| `commit` | `media_import_candidate_failed` | `candidate_invalid` | `failed` |
| `commit` | `media_import_review_confirmed` | `import_confirmed` | `ready` |
| `commit` | `media_import_committed` | `import_committed` | `committed` |
| `commit` | `media_import_discarded` | `import_discarded` | `stale` |

`media_import_review_confirmed` 只表示用户已确认 review 并请求导入，此时 Project transaction 尚未执行；`media_import_committed` 只在唯一 `WorkspaceCommandRouter` 的 import command 返回 `EXECUTED` 且 edit result 为 `committed` 时由 Workspace Import 路径投递；stale/被丢弃的 confirmation 投递 `media_import_discarded`。review 对话框无法观察 transaction，因此不得投递任何 `committed` 行。

UI 已有的闭集 error code 与文案不变；本节只新增同一 outcome 的结构化观察。`media_file_missing`/`media_file_unavailable`（offline）、`media_access_denied`、`media_open_failed`/`media_decode_failed`（损坏或不支持编码）、`media_dependency_missing`（PyAV/依赖缺失）、`media_has_no_supported_streams`/`unsupported_display_transform`、`media_duplicate_changed`/`file_changed_*`/`media_baseline_failed`（baseline changed）与 `media_probe_succeeded` 分别得到可关联的 typed 诊断。

### 41.3 四 profile、迟到与隐私

| profile | 本 family 允许结果 |
| --- | --- |
| File | 一条最小 ASCII header，含固定 family metadata、aliased `review`/`item`/`asset`、`code`、`phase`、`lifecycle`、`late_discarded` 与 `reason`；显式 `truncated=` |
| Debug | 同一已验证 header 的完整技术 metadata，`review`/`item`/`asset` 保留 runtime 过滤后的完整值；不增加异常链、frame、路径、provider/OS 文本或媒体字节 |
| View | 一条产品安全 summary（`code`、`phase`、`lifecycle`、`reason`、aliased `review`）；不新增 UI 文案 owner |
| Details / Copy | 不建立 family 专属 payload；继续消费既有 product-redacted snapshot，Details 的 001F7 路径能力不改 |

`late_discarded=true`（review item 已 retired 后到达的 worker 结果）只产生一次 Debug-only observation，File/View/Copy 为空，不复活已移除的 item、不重投、不改变 review 结果或 Project。取消（`media_probe_cancelled`）与 stale 结果是非成功 typed outcome，按上表进入 File/Debug。所有 profile 均禁止完整本机路径、媒体内容、异常消息/`repr`/`args`/`notes`、secret/token/credential 与完整 Project/JSON；identity 只经既有单一 redaction pipeline。

### 41.4 Application Entry 与真实 consumer 删除条件

Debug terminal 继续只消费 runtime 已过滤的独立 Debug projection。`movix.application_entry` 新增一个封闭的 `media-import` strict grammar：header 必须以独立 token `media-import` 开始，恰好一次包含上表固定字段，`code`/`phase`/`reason`/`lifecycle` 必须匹配同一封闭矩阵，`ordinal` 为正十进制，`run`/`time`/`review`/`item` 为非 sentinel printable ASCII，`asset` 允许 `-`，body 只允许非空 `truncated=` 行；非 ASCII/控制字符/CR/缺末尾 LF/未知或重复字段/超限 bytes 整体拒绝。入口仍拒绝其他未授权 future family，本身不是 observer、redactor 或业务 owner。

本节实施同批删除了 Media Import Review 只把 `MediaError` 折叠为 UI `_ReviewError`、不投递任何结构化观察的旧行为；无 observer 时保持静默且无 root、`lastResort` 或 stderr fallback。`MediaImportReviewDialog` 公共形状只新增一个 keyword-only、默认 `None` 的私有 observer 参数，不进入 package `__all__` 或 API Map。

### 41.5 验证、不变量与边界

聚焦证据覆盖：全部 25 个封闭 code 的 canonical/File/Debug 投影与 Application Entry 接受、未知 code/identity/布尔注入的整体拒绝、路径形状 identity 的 redaction、`late_discarded` 的 Debug-only 行为、Dialog 对损坏/不支持编码/依赖缺失/文件缺失或无权限/baseline changed 的 code 一致性、probe 成功与 review 确认事件、取消事件、commit/discard outcome 只在 Workspace 事务结果后投递且 stale 路径绝不声称 `committed`，以及“每个失败 code 都有非泛化 UI 文案”。本节不改变 Project、history、dirty、revision、Media 准入、Asset/Stream/binding identity 或既有 cancel/stale/closed/worker 语义；不新增公共 API、第二 writer/observer/redactor、root handler、fallback、持久化或遥测。正式 Windows 物理 console 的 `movix --debug` 导入失败验收记录在 `test/人工smoke/2026-09-13-media-import-debug-diagnostics.md`，当前为 `DEFERRED`，不以 offscreen 结果替代。

## 42. `REVIEW-DESIGN-AND-IMPL-LOCAL-DIAGNOSTICS-MEDIA-IMPORT-DEBUG-STACK-001G5` Accepted（2026-09-13）

本节 `REOPEN` §6.2、§25.1 与 §41 中“Debug 不得输出 raw exception message”以及“Media Import Debug 只输出过滤后 identity”的子集，并 `SUPERSEDE` 为：`media_import_review` family 的 Debug terminal profile 可以在同一既有 runtime/observer/redaction/writer 下输出完整开发诊断栈。触发证据是正式 `movix --debug` 导入损坏或不可读文件时只有 `code=media_probe_failed reason=probe_failed`，缺少异常类型、message、traceback 与完整媒体路径，无法定位真实开发问题。本节不改变媒体准入结果、Project schema、editing owner、UI 用户文案、file/View/Copy 脱敏，也不新增第二 runtime、writer、redactor、observer 或持久化。

### 42.1 允许的 Debug 字段与来源

Debug header 在既有字段后新增 `stream=<container_stream_index|->`；`review`/`item`/`asset` 继续使用 runtime 过滤后的完整值。header 之后的 Debug body 只允许以下结构，且顺序固定：

| body 行 | 语义 | 来源与过滤 |
| --- | --- | --- |
| `media-import-source file=<path>` | 本次 review 的真实本地媒体路径 | UI 传入的 `Path`；经 `_redact_event(redact_paths=False)`，即只做 secret/token 行内过滤，不做路径降阶 |
| `media-import-chain index=N relation=root\|cause\|context exception=<Type> message=<text>` | 完整 cause/context 异常链 | 仅本 family 的 Debug profile 使用 `_canonical_exception_chain(include_message=True)`；`message` 来自 `str(exception)`，经同一 secret 行内过滤与长度上限；不读取 `repr`/`args`/`notes`/locals/source line |
| `media-import-frame index=N file=<path> function=<name> line=N` | 过滤后的 traceback frame metadata | 既有 `_canonical_traceback_frames`；Debug 允许完整安全本机 file path |
| `truncated=<reason>` | 显式截断标记 | 既有 bounded policy |

UI 的 `_probe_path` 不再把 `MediaError` 折叠为只含 code 的 `_ReviewError`：它把原始异常实例作为 transient input 交给既有 `_WorkspaceDiagnosticsObserver._observe_media_import_review(..., exception=...)`；`MediaError` 的 `__cause__`/`__context__`（例如 PyAV/FFmpeg 原始错误）、`message`（含 `{error}`）和 `container_stream_index` 因此完整保留。通用 `except Exception` 分支同样传递真实异常，而不是只合成 `media_probe_failed`。

### 42.2 普通模式与仍然禁止的字段

- File、View、Copy、Details 继续只消费 aliased/脱敏投影：不含完整路径、exception type、message、chain 或 traceback frame；`code`/`phase`/`lifecycle`/`reason`/`stream` 是稳定的非路径字段。
- 所有 profile 继续禁止且本节不放松：secret/token/credential/certificate（Debug 也经同一 `_redact_event(redact_paths=False)` 行内过滤）、媒体字节、完整 Project/JSON、AI 原文、`repr`/`args`/`notes`、frame locals 与 source line。
- `late_discarded=true` 仍只产生 Debug-only 投影；取消、重试、切标签、关闭标签与迟到 delivery 不改 Project/history/dirty/revision/selection。
- 该 Debug 深度只属于 `media_import_review`；Workspace、Preview、Export、Media（worker/delivery/continuation）、Qt Theme、fatal 与其他 family 的 Debug 隐私矩阵不变。

### 42.3 Application Entry 与验证

`movix.application_entry` 的 `media-import` strict grammar 同步新增 `stream`、`media-import-source file=`、`media-import-chain index/relation/exception/message`、`media-import-frame index/file/function/line`，并保持封闭、顺序受限、index 连续、relation 闭集与整体拒绝；入口仍不是 observer、redactor 或业务 owner。

聚焦证据覆盖：完整 Debug body 的 canonical/File/View/Debug 投影与 Entry 接受；损坏文件、不存在路径、unsupported codec、PyAV/FFmpeg cause chain 的 type/message/traceback 断言；File/View/Copy 不含完整路径、message 或 traceback；普通模式无完整诊断；UI 文案、typed code 与 Debug 事件一致；late_discarded Debug-only；伪造/损坏 body 的整体拒绝。正式 Windows 物理 console 的 `movix --debug` 验收记录在 `test/人工smoke/2026-09-13-media-import-debug-diagnostics.md`，当前为 `DEFERRED`。

## 43. `IMPL-DIAGNOSTICS-MEDIA-DROP-LIFECYCLE-001`（有界拖放诊断，2026-09-14）

本节只闭合 Media Panel → Timeline 直接拖放（direct-manipulation Add）阶段转换在唯一 Diagnostics runtime 中的观察。触发证据是：正式 Windows 桌面用真实鼠标拖放无法完成时，Debug terminal 与 File log 只有 renderer 事件，无法区分“未达到阈值 / 已 armed / 没有 ghost / 非法落点 / release 丢失 / admission 失败 / dispatch 拒绝 / 取消原因”。本节不改变 Media 准入、placement 解析、Project、history、dirty、revision、Asset/Stream/binding identity、Timeline renderer、pointer bridge 或既有 drag owner；Diagnostics 只旁观既有 `movix.ui.qt` Media drag lifecycle 已经归一的阶段值。

### 43.1 REOPEN / SUPERSEDE 与唯一 owner

`REOPEN` §25.2 与 §41.1 中“普通成功不建立 observation / 例外严格限于 `media_import_review`”的子集，并 `SUPERSEDE` 为：本 family 可记录 Media Panel → Timeline 拖放的阶段转换（含最终提交成功）。该例外严格限于 `media_drop_lifecycle`；每个手势只产生固定、少量阶段行，禁止逐帧记录 pointer move、hover 抖动或每帧坐标；其他 family 的普通成功策略不变，不授权通用 trace 或新的 verbosity policy。

唯一 source 是既有 `movix.ui.qt` Media drag lifecycle：`WorkspaceWindow` 的 `_on_media_card_pressed`/`_begin_media_drag`/`_update_media_drag`/`_release_media_drag`/`_dispatch_media_drop`/`_resume_media_drop`/`_cancel_media_drag`/`_on_media_drop_release`，以及既有 `_TimelineQuickAdapter.media_drag_cancelled`、`media_drop_release_resolved` 与 `_MediaGridView.card_pressed` 私有信号；release stage 由 adapter 在两条 pointer 路径（卡片持键与嵌入式 Qt Quick 原生窗口）的同一 `_commit_media_drag` 归属点发出，不新增第二 pointer/placement owner。唯一 consumer 是既有 `LocalDiagnosticsRuntime` / `_WorkspaceDiagnosticsObserver`、canonical observation、redaction、file writer 与 Debug terminal writer。composition 仍只把同一个 application-global observer 传给 `WorkspaceWindow`；不存在第二 runtime、writer、redactor、observer、开关、日志 owner 或 root/stderr fallback。UI 只通过既有 `getattr(observer, "_observe_media_drop_lifecycle", None)` 可调用边界投递纯标量，不直接写文件、终端或 View；无 observer 时该路径立即返回。

### 43.2 封闭 canonical input

固定 `source=media_drop`、`category=media_drop_lifecycle`、`origin=timeline_media_drop`，字段恰为：

```text
run ordinal time source category phase lifecycle late_discarded origin
gesture asset code reason track at window scale
```

`run`、`ordinal`、`time` 由唯一 runtime 签发。`gesture` 是每次 card press 起算的 one-gesture opaque correlation（`drop-NNNNNN`），File/View/Copy 经既有 HMAC alias，Debug 保留 runtime 过滤后的完整值；`asset` 与 `track` 是既有 Core identity 或 `-`。`at` 是精确 edit-frame time 的 `<value>/<timescale>` 或 `-`；`window` 是逻辑窗口 `<width>x<height>` 或 `-`；`scale` 是 device-pixel-ratio×100 的正整数或 `-`。`late_discarded` 是布尔值。`code` 只接受下表闭集并同时固定 `phase`/`lifecycle`；`reason` 只接受该行闭集；未知 code、跨行拼接、非布尔 `late_discarded`、空/带空格/sentinel identity、非 ASCII 或控制字符一律在 private intake 整体拒绝并且不产生任何 sink 输出。

| phase | code 闭集 | lifecycle | reason 闭集 |
| --- | --- | --- | --- |
| `press` | `media_drop_pressed` | `started` | `-` |
| `threshold` | `media_drop_threshold_crossed` | `armed` | `-` |
| `threshold` | `media_drop_arm_rejected` | `rejected` | `no_render_envelope`、`tab_mismatch`、`identity_unavailable` |
| `placement` | `media_drop_placement_valid` | `ready` | `-`、`new_tracks` |
| `placement` | `media_drop_placement_blocked` | `blocked` | 下表 blocker 闭集 |
| `release` | `media_drop_released` | `released` | `-`、`new_tracks` |
| `release` | `media_drop_release_blocked` | `blocked` | blocker 闭集 + `release_outside` |
| `admission` | `media_drop_admission_pending` | `pending` | `-` |
| `admission` | `media_drop_admission_accepted` | `accepted` | `-` |
| `admission` | `media_drop_admission_failed` | `failed` | blocker 闭集 + `admission_failed` |
| `admission` | `media_drop_admission_late` | `discarded` | `-`（只允许 `late_discarded=true`） |
| `dispatch` | `media_drop_committed` | `committed` | `-` |
| `dispatch` | `media_drop_dispatch_failed` | `failed` | blocker 闭集 + dispatch 稳定错误码闭集 + `dispatch_failed` |
| `cancel` | `media_drop_cancelled` | `cancelled` | `escape`、`window_deactivate`、`tab_switch`、`tab_close`、`asset_removed`、`superseded`、`renderer_revoked`、`release_outside`、`project_changed` |

blocker 闭集与 `movix.app.target_patch.TargetPatchBlockerCode` 逐值一致：`stale_revision`、`source_not_ready`、`component_unavailable`、`stream_ambiguous`、`source_range_unavailable`、`patch_disabled`、`patch_target_missing`、`no_compatible_target`、`target_not_found`、`target_locked`、`target_collision`、`drop_target_incompatible`。它由既有 target/patch owner 拥有，本 family 只镜像，不新建第二 blocker 词汇。

`media_drop_dispatch_failed` 的 `reason` 在 blocker 闭集之外再镜像三类稳定错误身份：`movix.core.ErrorCode`、`movix.editing.ProjectEditingErrorCode` 与 `movix.app` command router 的 `WorkspaceCommandRejectionCode`。三者由各自 owner 拥有，本 family 只逐值镜像，不新建第二错误词汇，也不接受 free text、路径、异常消息或媒体元数据；dispatch 失败因此保留可定位的具体 code（例如 `conform_required`、`frame_misaligned`），并由 code 所属 owner 区分 command 拒绝、editing/Core 拒绝与未知结果（`dispatch_failed`）。`movix.application_entry` 的 bytes grammar 逐值镜像同一闭集。

每次手势的阶段行固定为：press → threshold(armed/rejected) → 首次 valid 或 blocked placement → release(released/blocked/outside) → admission(pending → accepted/failed) → dispatch(committed/failed)，或任一阶段的一次 cancel。`media_drop_placement_valid` 与 `media_drop_placement_blocked` 每次手势各最多一次（只记首次有效与首次无效），指针移动本身永不建立 observation。`TE-REQ-052A` 空 Timeline 合法拖放的 valid placement 与 release 使用 `reason=new_tracks`，表示该计划将在同一事务创建新轨；此时 `track=-` 是诚实的计划阶段，admission 阶段才记录 app 分配的计划 Track ID，不为日志提前写 Project。

### 43.3 四 profile、迟到与隐私

| profile | 本 family 允许结果 |
| --- | --- |
| File | 一条最小 ASCII header，含固定 family metadata、aliased `gesture`/`asset`/`track`、`code`、`phase`、`lifecycle`、`reason`、`at`、`window`、`scale` 与显式 `truncated=` |
| Debug | 同一已验证 header 的完整技术 metadata，`gesture`/`asset`/`track` 保留 runtime 过滤后的完整值；不增加异常链、frame、本地路径或媒体字节 |
| View | 一条产品安全 summary（`code`、`phase`、`lifecycle`、`reason`、`late_discarded`、aliased `gesture`）；不新增 UI 文案 owner |
| Details / Copy | 不建立 family 专属 payload；继续消费既有 product-redacted snapshot，Details 的 001F7 路径能力不改 |

`late_discarded=true`（手势已取消/结束或已被新手势取代后到达的 admission 结果）只产生一次 Debug-only `media_drop_admission_late`；File/View/Copy 为空，不复活拖放、不重投、不改变 Project/history/selection/playhead。取消（`media_drop_cancelled`）、非法落点（`*_blocked`）与失败（`*_failed`）是非成功 typed outcome，按上表进入 File/Debug。所有 profile 均禁止异常消息/traceback、完整本机路径、媒体内容、Project/JSON、secret/token 与 free text；identity 只经既有单一 redaction pipeline。

### 43.4 Application Entry 与真实 consumer 删除条件

Debug terminal 继续只消费 runtime 已过滤的独立 Debug projection。`movix.application_entry` 新增一个封闭的 `media-drop` strict grammar：header 必须以独立 token `media-drop` 开始，恰好一次包含上表固定字段与固定顺序，`code`/`phase`/`lifecycle` 必须匹配同一封闭矩阵，`reason` 必须匹配该行闭集，`late_discarded` 只能是布尔且与 `media_drop_admission_late` 一一对应，`ordinal`/`scale` 为正十进制，`run`/`time`/`gesture` 为非 sentinel printable ASCII，`asset`/`track` 允许 `-`，`at` 只允许 `-` 或 `<nonneg>/<positive>`，`window` 只允许 `-` 或 `<nonneg>x<nonneg>`，body 只允许非空 `truncated=` 行；非 ASCII/控制字符/CR/缺末尾 LF/未知或重复或乱序字段/超限 bytes 整体拒绝。入口仍拒绝其他未授权 future family，本身不是 observer、redactor 或业务 owner。

本 family 的真实 consumer 是唯一 `WorkspaceWindow` Media drag lifecycle；它没有独立开关，也没有测试专用生产入口。若未来 Media Panel → Timeline 拖放被替换，则本 family 与 `media-drop` grammar 必须随旧生命周期同批删除，不得保留只被测试消费的诊断路径。

### 43.5 验证、不变量与边界

聚焦证据覆盖：全部 14 个封闭 code 的 canonical/File/Debug 投影与 Application Entry 接受、未知 code/reason/identity/布尔/at/window/scale 注入与乱序字段的整体拒绝、identity 的既有 redaction、`media_drop_admission_late` 的 Debug-only 行为、dispatch 失败保留具体 editing/Core code（`conform_required`、`frame_misaligned`、`clip_overlap`）并拒绝 free text 与路径形状值、以及真实 `WorkspaceWindow` 拖放路径上的完整阶段序列与非法落点/取消/异步失败/提交拒绝结构化 reason。诊断不改变结果：同一拖放成功仍恰好 1 个 history entry；非法落点、取消与异步失败仍零 Project/history 变更。本节不新增公共 API、第二 writer/observer/redactor、开关、持久化或遥测；正式 Windows 物理 console 的 `movix --debug` 复验记录在 `test/人工smoke/2026-09-14-media-panel-timeline-drag-fix.md`，当前为 `DEFERRED`。
