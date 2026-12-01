# 无界面剪辑：CLI 与本地 MCP v0.1

## 1. 文档状态与真实来源

- 状态：**Accepted（实现与验收同批交付）**。
- 直接 Product 锚点：`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md` 的 `NAV-001`/`NAV-002`（正式入口）、`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`（编辑事务、history、锁轨与 stale）、`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`（Program 帧语义）、`EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`（导出与终态）；入口与 Debug 的行为条款由 [Application Entry](DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) 与 [Recovery / Diagnostics](../product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) `RDI-REQ-067`–`079` 拥有，本文只记录它们在统一入口下的修订结果。本能力没有独立的 Product 编号；工程治理不冒充 PRD 编号。
- 上游 Contract：Core/编辑事务见 [Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Project JSON v0.19](../formats/PROJECT_JSON_V0_19.md)；节目语义见 [Program](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)；像素见 [Effects / Compositing](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)；导出见 [Export Coordination](../export/EXPORT_COORDINATION_V0_1.md) 与 [Delivery Queue and Report](../export/DELIVERY_QUEUE_AND_REPORT_V0_1.md)。
- 本文不复制字段、错误矩阵或像素规则，只定义无界面surface 的 owner、可见结果与失败边界。

## 2. Owner 与依赖

| 能力 | 唯一 owner | 允许依赖 | 禁止事项 |
| --- | --- | --- | --- |
| 无界面操作契约、CLI argv/输出/退出码、MCP 协议面 | `movix.cli`（application composition leaf） | `movix.core`/`movix.editing`/`movix.program`/`movix.media`/`movix.preflight`/`movix.export`/`movix.app` 的公共 API 与标准库 | 依赖 PySide6/`movix.ui.qt`、第二工程格式、第二编辑规则、第二 writer、第二渲染路径、第二 Program 求值 |
| 工程加载/保存、path identity、原子发布 | 既有 `movix.app.Workspace` + `ProjectStorage` | 既有实现 | 在 CLI 中复制保存逻辑或直接写 JSON |
| 编辑事务与 history | 既有 `ProjectSession.editing`（`ProjectEditRequest`） | 既有实现 | 第二次提交、部分提交、绕过 Core/编辑校验 |
| 转场素材证明 | 既有 `movix.app` 转场 admission owner（fresh media + handle 解码） | 既有实现 | 自造 handle 规则或跳过媒体证明 |
| Program 帧 | 既有 `evaluate_program_at` + `movix.media` 预览解码会话与共享 compositor | 既有实现 | 第二套合成顺序、Qt 解码路径、像素近似 |
| 导出 | 既有 `freeze_delivery_request` + `ExportCoordinator`/`export_with_pyav` | 既有实现 | 第二 encoder、无冻结 plan 的直写、伪造终态 |

`movix.cli` 只被 `movix.application_entry` 在无界面 argv 下延迟导入；Qt composition root 不导入它。无界面路径不创建 `QApplication`，也不加载 PySide6。

## 3. 唯一安装命令与启动形状

安装入口只有一个 console script：

```toml
[project.scripts]
movix = "movix.application_entry:main"
```

`movix.application_entry:main` 仍是唯一 Qt-free bootstrap：它只解析 argv 并选择一次委托，普通/`--debug` 启动委托唯一 Qt composition root `movix.ui.qt.application:main`，无界面命令委托 `movix.cli.main`。不新增第二命令、第二 Window/Workspace/Router 或第二 event loop。

| argv | 结果 |
| --- | --- |
| `movix`、`movix PROJECT`、`movix --debug [PROJECT]` | 既有桌面 composition（Welcome / Open / New） |
| `movix -- PATH` | 桌面启动，把 `PATH` 当工程路径（消除路径与命令名歧义） |
| `movix inspect|validate|edit|preview|export|operations|mcp …` | 无界面 CLI/MCP |
| `movix --json …`、`movix --version`、`movix --help` | 无界面 CLI |

命令名集合与 bootstrap 的分派表同源（测试断言两者相等）；`--` 之后的 token 永不当作命令。普通模式的既有 PROJECT 语义（存在=open，不存在=new）、返回码 `0/1/2/3` 与唯一 QApplication/窗口/event loop 生命周期不变。

### 3.1 终端等待与桌面控制台体验

切换到 console script 后的可观察结果（同批修订 Application Entry 与 `RDI-REQ-070`–`072`）：

1. **终端等待**：在 PowerShell/Windows Terminal 中执行 `movix …`，shell 会等待进程结束，stdout/stderr 被继承；`movix --json` 因此可以安全地被管道和脚本消费，这是 CLI 的前提。
2. **桌面快捷方式**：console-subsystem launcher 会由 Windows 为其建立（或继承）一个控制台窗口。从快捷方式/资源管理器启动桌面模式因此会显示一个随会话存在的控制台窗口，关闭该窗口会结束 Movix。这是单一统一命令的已知代价；bootstrap 不调用任何控制台 API（不 attach、不 `FreeConsole`/`AllocConsole`、不隐藏窗口、不建立 HWND/窗口逻辑）。
3. **`--debug`**：启动终端即输出终端，不再需要父终端发现与 `AttachConsole`。启动时若 stdout/stderr 不可写，仍在 Qt 导入前 fail-closed 非零退出；运行期间终端生命线确认失效的强退语义（`RDI-REQ-075`–`077`、A8）不变，只是检测面从“附着成功”变为“继承流仍可写”。
4. 普通模式仍不因业务 rejection 改变进程返回码，也不把 PySide6 缺失映射为业务结果。

## 4. 操作契约

CLI 与 MCP 调用**同一组有类型的 Python 操作**（`movix.cli` 的 `InspectRequest`/`ValidateRequest`/`EditRequest`/`PreviewFrameRequest`/`ExportRequest` 与其结果值），共用参数约束、结果载荷与稳定错误码。CLI 只负责 argv、输出与退出码，MCP 只负责工具发现、参数 schema 与协议响应。

### 4.1 时间基

工程时间的唯一真相仍是 `Time`/`FrameRate`/`TimeRange`。对外参数使用整数帧，并显式区分三种基准：

| 前缀 | 含义 |
| --- | --- |
| `timeline_frame` / `timeline_start_frame` / `timeline_end_frame` | Timeline（Sequence edit-rate）帧 |
| `source_*`（结果中的读数） | 素材内部帧 |
| `clip_start_frame` / `active_start_frame` / `active_end_frame` | Clip-local 帧（`ClipEffect.active_range` 的唯一基准） |

不接受裸秒数作为编辑参数，避免与另一基准混淆。读回结果同时给出 `edit_rate` 与帧数。

### 4.2 支持的操作

| kind | 参数 | 语义 |
| --- | --- | --- |
| `split_clip` | `clip_id`、`timeline_frame` | 在 Timeline 帧内部切开一个 Clip；新 Clip/Element 身份由本地铸造 |
| `trim_clip` | `clip_id`、`timeline_start_frame?`、`timeline_end_frame?` | 把一边改到绝对 Timeline 帧（非相对量） |
| `move_clip` | `clip_id`、`track_id`、`timeline_frame` | 移到目标 Media 轨的绝对 Timeline 帧 |
| `add_cross_dissolve` | `left_clip_id`、`right_clip_id`、`duration_frames`、`alignment?`、`offset_frames?` | 在既有相邻视频切点加 Cross Dissolve；先过 Core 邻接/余量规则，再过生产转场 admission 的 fresh media 与两侧 handle 帧证明 |
| `add_clip_effect` | `clip_id`、`radius`、`active_start_frame?`、`active_end_frame?` | 追加一个 blur entry（源显示像素半径），可选 Clip-local 生效区间 |

`operations` 命令与 MCP 工具 `movix_operations` 发布同一份目录（含参数与时间基）。

### 4.3 批处理、另存与失败语义

1. 一次 `edit` 调用打开工程后，按顺序在候选工程上解析每一步，并用既有 `build_edit_candidate` 校验；最后把**整批**操作作为一个 `ProjectEditRequest` 提交。成功即一个 history entry、一次 Undo 的粒度；`project_revision` 只增加 1。
2. 编辑成功后**显式另存**到 `--out`；`--out` 就是结果文件，绝不被隐式改写为源路径。源文件字节不变。
3. 任一步失败时返回失败步骤（0 基 `step`）、`operation`、稳定 `code` 与只读 `details`；整批零提交、零 history、源文件不变，输出路径不会出现部分编辑成果（保存只在成功提交之后开始，且仍走既有原子发布：临时文件 → 校验 → 发布）。
4. 目标已存在时默认拒绝（`document_target_exists`），必须显式 `--replace`/`replace: true` 才替换；替换仍走既有 identity/发布检查。
4a. 输出文档与本次打开的源工程是同一个文档时，一律拒绝（`output_matches_source`），`--replace` 也不例外。判定复用 Workspace 已有的文档身份规则（同一 case-folded location 或同一物理对象），因此相对路径、`..` 等价路径、大小写等价路径与硬链接/符号链接别名同样被拒；身份无法建立时返回 `output_identity_unavailable`。拒绝发生在解析操作与提交之前，源文件字节逐值不变。
5. 无操作的 `edit` 就是“另存工程”，不产生 history。
6. 素材余量不足等 Core 拒绝保留结构化原因：例如 `add_cross_dissolve` 余量不足返回 `insufficient_handles`（含 `side`/`required_frames`/`available_frames`），而不是泛化 `invalid_operation`。
7. 另存到不同目录后素材引用不变：locator 由 writer 按目标文档上下文重新编码，reader 要求规范 pair；测试比较两个目录下的 `resolved_location_key` 并要求 `validate` 全通过。

## 5. CLI surface

```
movix [--json] inspect PROJECT
movix [--json] validate PROJECT [--no-media] [--export-target PATH]
movix [--json] edit PROJECT --out PATH [--replace] (--operations FILE|- | --op JSON ...)
movix [--json] preview PROJECT --frame N --out PATH.png [--replace]
movix [--json] export PROJECT --out PATH.mp4 [--start-frame N] [--end-frame N] [--replace] [--timeout SECONDS]
movix [--json] operations
movix mcp serve
```

- `--json`：一次调用在 stdout 输出**一个** UTF-8 JSON 文档
  `{"ok": true, "command": …, "result": {…}}` 或 `{"ok": false, "command": …, "error": {code, message, step?, operation?, details?}}`。stdout 为 UTF-8 字节（不受本地控制台代码页影响）。
- 非 `--json`：stdout 只输出简短人类摘要（工程/轨道/片段、`wrote <path>` 等），结构化内容仍在 `--json` 中。
- 诊断与进度写 stderr，不写 stdout。
- 退出码：`0` 成功；`2` 参数错误（未知命令/选项、缺参数、非法 JSON、非法帧）；`1` 操作失败；`130` 取消（`Ctrl+C`，或导出被取消 → `export_cancelled`）。操作失败时 `--json` 仍在 stdout 输出且只输出**一个**失败文档，stderr 为空。桌面模式的 `0/1/2/3` 语义不变。
- `--operations -` 从 stdin 读取操作数组；`--op` 可重复，用于 shell 内联。

## 6. 本地 MCP surface

`movix mcp serve` 提供 stdio MCP（换行分隔的 JSON-RPC 2.0）：

- **stdout 专用于协议消息**（每条回复一行 UTF-8 JSON），日志/诊断不进 stdout；stdin 关闭即正常退出（`0`）。
- `initialize` 返回 `protocolVersion`、`capabilities.tools` 与 `serverInfo`；`notifications/*` 不产生回复；`ping` 返回空结果；未知方法 `-32601`；非法请求 `-32600`/`-32700`；未知工具/缺参数 `-32602`。
- 工具：`movix_operations`、`movix_project_inspect`、`movix_project_validate`、`movix_timeline_edit`、`movix_preview_frame`、`movix_export_video`，`inputSchema` 与 CLI 参数一一对应。
- `tools/call` 的 `content[0].text` 是同一份结构化结果（UTF-8 JSON 文本）；业务失败以 `isError: true` + 同一 `error` 载荷返回，不把失败伪装成协议错误。
- **错误分层**：无法解码为 JSON/UTF-8 的行是解析错误 `-32700`（`id: null`）；能解码但不是合法 Request 对象（缺少/错误的 `jsonrpc` 版本、非字符串 `method`、非法 `id` 类型）是无效请求 `-32600`（请求带 `id` 时回显它）；未知方法 `-32601`；工具参数/名称错误 `-32602`。每个消息都必须声明 `jsonrpc: "2.0"`。
- 通知（没有 `id` 的消息，包括 `notifications/initialized`）永不回复，即使是无效请求也没有回复通道。
- 解析错误、无效请求和工具失败都不结束会话：同一进程随后仍能响应 `ping`/`tools/list`/`tools/call`，stdout 始终只有协议行。
- 一个 MCP 进程按请求逐个处理，不持有跨调用的运行中桌面会话。

## 7. 预览与导出链路

- **预览帧**：`evaluate_program_at` → 每条 Video 层用 `movix.media` 的生产预览解码会话按 `sample_time` 取帧 → 唯一共享 compositor `compose_program_canvas_layers`（含 transform/opacity/blend/transition/effects/color/LUT/Caption/Graphics）。输出为 canonical `raster_scale = 1` 的 RGB24 PNG，尺寸等于 Sequence 画布。
- 源几何（coded raster/PAR/display transform）取自工程持久 baseline，不请求新的媒体探测；无法证明时返回 `media_geometry_unverified`，绝不假定方形像素。
- 空帧（无视频、无字幕、无图文）返回 `preview_frame_empty`。
- **目标发布**：写入前对目标做一次冻结 observation，并复用 Export 的同一 frozen-target 发布边界（已确认存在的普通文件才可替换；缺失目标用 no-clobber 原语发布）。`--replace` 之外，目标存在返回 `preview_output_exists`；同名目录/非普通文件返回 `preview_output_invalid`；观察后目标被创建或被替换返回 `preview_output_conflict`；写入失败 `preview_write_failed`；其他发布失败 `preview_publish_failed`。任一路径都删除本次调用的临时文件，且不覆盖已到达的迟到目标。
- **导出**：`evaluate_full_program`/`evaluate_program_range` → `freeze_delivery_request`（内置高质量 preset，显式 range）→ `ExportCoordinator` + `PyAVExportBackend`；等待终态后返回最终产物路径与帧数。`COMPLETED` 之外一律失败：`export_failed`、`export_cancelled`（退出码 `130`）、`export_timeout`、`export_artifact_missing`。取消复用既有 coordinator cancel。
- 预览、保存重开与导出消费同一工程语义：三者都不复制字段、不改写工程。

## 8. 校验分层

`validate` 明确区分三档，互不冒充：

1. **结构**（`structural`）：Core `Project.validate` + Program 求值；不需要媒体 I/O。
2. **媒体**（`media`）：每个 Asset 的 baseline 是否存在、文件是否存在/是普通文件、size/mtime 是否仍匹配、Stream 是否已有 binding。stat 级预检，不解码、不替代持久化证据等级。
3. **导出目标**（`export_target`）：`.mp4`、目录存在、目标是否已存在、PyAV 是否可用。这是 advisory；真正的编码/颜色/能力权威仍是导出前的 `ExportCoordinator` preflight，未通过即失败。

## 9. 非目标

- 正在运行的桌面会话、未保存时间线、实时撤销历史（每次 CLI/MCP 调用是一个独立进程与独立会话）。
- 远程/多客户端 MCP 服务、鉴权、网络传输、跨调用会话。
- Simple Plan 的 `plan compile` 子命令：本批未接入，Simple Plan 仍由其自身 Contract 拥有。
- 颜色解释自动假定、代理选择、渲染性能门。

## 10. 验证与未覆盖边界

自动证据（不构成物理窗口证据）：

- `tests/cli/`：两素材真实流程（真实 `preview_25fps.mp4`）、批处理与单事务、失败步骤与原子性、目标已存在规则、跨目录素材引用、真实 PNG 像素、真实导出可解码视频、`--json`/stdout/stderr/退出码边界、安装命令经 Windows 子进程传递含空格与中文路径、MCP 真实 stdio 子进程的发现与调用、MCP 协议边界（stdout 只有协议行）。
- `tests/ui/test_qt_cli_headless_handoff.py`：CLI 另存的工程在真实 `WorkspaceWindow` 中打开，Timeline 卡片数量、转场与特效被识别，继续编辑并保存后 CLI 读回。
- `tests/test_application_entry.py`：统一入口分派、`--` 逃生、Debug 流复用与 fail-closed、唯一 console script、bootstrap 不导入 Qt 且不调用控制台 API。

待人工验证（`DEFERRED`，需正式 Windows 物理 console/桌面）：

- 桌面快捷键/资源管理器启动时实际出现的控制台窗口外观与关闭即退出行为。
- 正式 `movix` 窗口在 CLI 产物上的物理窗口/D​PI/焦点体验（本文的 offscreen QTest 证据不替代）。
- 终端被关闭/输出管线断裂时 Debug 强退的物理观察。
