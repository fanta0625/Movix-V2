# Movix v2 项目上下文

本文是Movix v2的新任务短上下文入口。开始任务时先读本文，再通过[文档索引](DOCUMENTATION_INDEX.md)定向读取相关Product、Accepted Architecture、ADR、Contract、代码和测试；不要通读全部docs，也不要用旧聊天记录或历史Plan覆盖当前真实来源。

## 1. 产品与长期真相

Movix是**desktop-first、not desktop-only的AI-first专业非线性视频编辑器**。AI与手动编辑都是第一等入口，必须作用于同一份可审计、可继续编辑的Core Project；目标不是只生成不可审计的最终视频。

长期原则：

- Core是工程内容真相；UI、ViewModel、QGraphicsItem、Preview/Export runtime都不是工程数据源。
- Compiler只生成合法Core Project。
- Project JSON只保存工程持久语义，不保存editing history、UI状态、播放状态或任务状态。
- 平台无关的Core、editing、media time和export plan不依赖Qt。
- Product决定用户需要什么；Architecture/ADR决定owner和依赖；Contract与契约测试固定公开行为；代码与测试反映当前运行事实。

当前NPE-CUT只实现既有Product的一个子集。v0.4-only Media Admission reset已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`接受；v0.4-only Media cutover已提交为`21c54e4`，Program Settings局部布局闭环已提交为`63e2cee`，两个结果现已进入本地稳定`v2`。这两个结果只覆盖已明确的局部能力，不构成完整Media或完整Program Settings产品完成。直接锚点是：

| 领域 | Product / Requirements与直接相关ID |
| --- | --- |
| Workspace / Project | [Workspace / Project Requirements](product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：`WP-SC-002/006/007/008/009/018` |
| Timeline editing / history | [Timeline Editing Requirements](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：`TE-REQ-070–075`、`TE-SC-016` |
| Commands / keyboard / accessibility | [Commands / Keyboard / Accessibility Requirements](product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| Preview / Monitoring | [Preview / Monitoring Requirements](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)：`PM-REQ-005–006`、`011–022`、`059–098`及`PM-SC-034–044` |
| Media Admission reset | [Desktop Editor Requirements](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`；[Media / Asset Management](product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)：`MA-SC-042`–`MA-SC-050` |
| Program Settings局部布局 | [Desktop Editor Requirements](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`SEQ-003`、`CAN-001`；[Commands / Keyboard / Accessibility Requirements](product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)：`CKA-REQ-030`、`CKA-REQ-041`、`CKA-REQ-079`–`CKA-REQ-081`、`CKA-SC-010`局部子路径 |
| Preview / Export admission | [Preview / Monitoring Requirements](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)：`PM-REQ-073`–`PM-REQ-083`；[Export / Delivery Requirements](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)：`EDL-REQ-024`–`EDL-REQ-033` |
| 独立音频正式设计 | [Timeline Editing Requirements](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：`TE-REQ-021A`、`026A`、`026B`、`049A`、`TE-SC-003`；[Audio / Mixing Requirements](product/AUDIO_MIXING_REQUIREMENTS_V0_1.md)：`AUD-REQ-001`、`025`、`035`、`046`、`095`、`AUD-SC-028`；[Preview / Monitoring Requirements](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)：`PM-REQ-059`–`PM-REQ-072`节目音频子集；[Export / Delivery Requirements](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)：`EDL-REQ-019`、`133`、`135`、`EDL-SC-038` |
| Export / Delivery其他差距 | [Export / Delivery Requirements](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)：`EDL-REQ-028` |
| 桌面性能 | [Desktop Editor Requirements](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`PERF-001`、`PERF-003`、`OPEN-012` |
| Performance / Proxy / Cache | [Performance / Proxy / Cache Requirements](product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)：`PPC-REQ-041/042/050–053/055–058`、`PPC-SC-010/011/018`、`OPEN-012-R` |

## 2. 当前实现与owner

### 2.1 模型与持久化

- 第一代`Project`恰有一个`Sequence`；该`Sequence`通过唯一graph identity排他拥有exactly one `Timeline` graph。
- `ProgramSettings`是edit rate和`ProgramCanvas`的唯一持久owner。`Timeline`没有`edit_rate`字段、constructor参数、property或缓存。
- 001A已完成Core/compiler的v0.4-only切换；001B已完成media/program/shared preflight五态切换；001C1已完成唯一owner batch/provenance边界；001C2已完成app storage/Open的v0.4-only切换并删除Accept/legacy/opaque路线；001C3完成Qt Preview/Export的唯一owner batch切换并删除Qt旧调用方；本批删除了尚未达到`MA-SC-018/019`的轻量Media Panel、独立Recheck、command/effect、interaction字段和专属测试oracle；001C4已删除没有真实生产consumer的Import/Replace/Relink私有mutation/history foundation及其test-only oracle；001D1已把当前Project fixture、export vector、Simple Plan example和本地B smoke工程重建为唯一v0.4，并删除无consumer的旧migration vector；001D2完整自动门已通过，001D4正式`movix`入口人工复验已通过。v0.4-only Media cutover = `Accepted`，已进入本地稳定`v2`。不得扩写为完整Media Product完成。正式Import/Replace/Relink和完整Media Panel属于后续独立Media产品阶段。兼容政策唯一来源见[ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。
- `movix.compiler`直接生成当前目标`Project`。

详细边界见[Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.4](formats/PROJECT_JSON_V0_4.md)、[Sequence / Program Architecture](architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)和[ADR-0004](adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)。

### 2.2 Editing与Project owner

- `movix.editing`当前公共面是18项Project统一history API。
- 每个标签的`ProjectSession`是该标签`Project`、history、saved baseline、dirty、Project revision和commit的唯一owner；editing façade不持有第二份状态。
- Timeline graph与`ProgramSettings`共享同一transaction、entry和history。Save不进入history，也不伪造Project edit。
- 旧`DocumentSession`、`TimelineEditSession`、`EditHistory`和旧app `ProjectSnapshot`产品路线已经删除；不存在compatibility adapter、双owner、schema selector、fallback或双writer。

详细边界见[Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Workspace Lifecycle / Command Delegation](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Workspace Composition Architecture](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)和[ADR-0003](adr/0003-workspace-per-tab-session-and-composition-ownership.md)。

### 2.3 Workspace与Qt产品接线

- 历史/普通模式的 Qt composition root 仍为`movix -> movix.ui.qt.application:main -> WorkspaceWindow`真实多标签composition；当前 `pyproject.toml` 的 GUI script 入口事实由下面 Application Entry 状态说明，不能把 bootstrap target 写成第二 composition root。001C2已将app storage/Open迁移到v0.4-only，001C3已将Qt Preview和Export切到Workspace唯一owner的batch admission，并删除Qt中的Accept/legacy/opaque及旧single-work调用；本批删除轻量Media Panel与独立Recheck产品路径。`MediaObservationBatchPlan`与`build_media_observation_batch_plan`现由`movix.app.media_observation_planning`拥有并从`movix.app`根入口公开，保持纯planning、零媒体I/O和零Project mutation。正式Import/Replace/Relink、完整Media Panel和Source Monitor入口仍未接线，后续片段必须只接v0.4，不得恢复兼容层。
- Application Entry / Welcome A/B/C 的已提交 Windows Desktop changeset 记录了历史/普通模式的 package-owned `movix.ui.qt.application:main(argv)`、GUI script 委托、零标签Welcome及既有Workspace生命周期接线；当前 `pyproject.toml` 已指向 `movix.application_entry:main`，其 bootstrap/Diagnostics 集成随本次 changeset 纳入本地 `v2`。001D7R 已定向接受固定两跳正式入口实现；其余 Diagnostics 产品闭环仍未完成，见下方当前状态。
- A/B/C已完成实现和自动测试复审；`1941 passed`是该阶段完成复审时的历史自动基线，不是当前 Diagnostics changeset 的测试结果；Windows-only最终D已由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口，仍不等同于完整Desktop UI或Product完成。
- `DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B = Accepted` 接受；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 已关闭当前 Windows A-D 实现门。历史/普通模式 composition 仍由 `movix.ui.qt.application:main(argv)` 拥有其 argv/返回码、已有 QApplication 返回3、CLOSED-before-event-loop-exit 顺序、零标签 Welcome Exit、PPC visible/operable 观察点及共享入口语义；当前 `pyproject.toml` 已指向 `movix.application_entry:main`，相关 bootstrap/Diagnostics 集成已由001D7R/001E1定向接受并随本次 changeset 纳入本地 `v2`。Application Entry 不再阻塞后续聚焦 Desktop 审核；Linux兼容归入未来统一平台门。
- `REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted` 已正式接受 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、001A3 与 001A5 的 Debug 设计；`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 已正式接受 A7 的运行中终端失效强退策略，A6 其余 Accepted 决定保持不变。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已定向接受 `movix.application_entry:main` 集成中的固定两跳 Windows 正式入口范围：显式 terminal PID、创建时间验证、11 项 allowlist、`PROCESS_QUERY_LIMITED_INFORMATION`、metadata 不持久化和 Qt 前 fail-closed。普通 `movix` 仍无终端行为；未来 Windows/Linux 共用同一 `movix --debug [PROJECT]`，当前只具体实现并验证 PowerShell/Windows Terminal 的 Windows 终端处理，Linux 机制、成功/失败行为和验收留到未来 Linux 平台门。Debug 运行期间确认启动终端不能继续输出时立即强制结束整个 Debug 进程；这不是正常 Close/Exit，不等待 Workspace、任务或 Export，不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery。普通日志降级仍不影响 Project、Save、Recovery、Preview 或 Export。该设计不建立第二命令、第二入口或第二 Qt composition，`--debug` 不进入 Project、history、dirty、设置或遥测。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B2 = Accepted` 已正式接受 foundation 设计；`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 已正式接受 `DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 = DECIDED` 的 Frontier 1/2 与 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED` 的 Frontier 3，C1/C2 的 `DECIDED` 文字继续作为形成决定时的历史记录。Frontier 3 的最终路线显式 `REOPEN DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 Frontier 3`，并 `SUPERSEDE notify-only/deferred WITH composition-owned fatal uncaught-exception boundary`；Frontier 1/2 保持不变。直接 Product 锚点为 `RDI-REQ-036`–`056`、`067`–`079` 与 `RDI-SC-016`–`024`、`037`–`042`；`movix.app` application-global Diagnostics runtime、统一 redaction 和 local file/terminal/view sink lifecycle 是唯一应用 owner，Core、Media、Project Storage、Preview、Export、Workspace/ProjectSession 继续拥有各自错误、状态和 identity。`Copy Diagnostic Summary` 在剪贴板写入前展示数据类别、工程/任务归属和路径深度并允许取消，写入前取消不写剪贴板或产生其他副作用。`001C1` 的一次性 private Debug handoff 和 Windows `FOLDERID_LocalAppData -> Movix\\Logs` 真实目录规则保持不变。唯一 Qt composition 在 Diagnostics runtime 建立后、窗口 `show()` 前安装一次 fatal bridge；`sys.excepthook` 是同一 bridge 的 Python/PySide 未捕获输入适配器，`threading.excepthook`（如使用）与 `QApplication.notify` 只能进入同一 bridge。未知异常统一 redaction、一次有界 sink dispatch 后唯一强退；递归、redaction 或 sink 失败立即安全强退。正常 event loop 结束时恢复先前 hooks。当前 `6.11.1` 探针只证明路线可行，完整 `PySide6>=6.8,<7.0` minor 矩阵为独立 `DEFERRED` 产品完成/发布前验证门，不阻塞当前 foundation/consumer-ready 设计；未验证版本不得宣称支持。001D7R 只接受固定两跳入口实现，不新增公共 API/API Map，不改变 Project、history、dirty、Recovery、Workspace lifecycle 或领域错误 owner；正式 Local Diagnostics 产品入口、版本支持、提交与发布仍未完成。详见[Local Diagnostics Runtime v0.1](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)。
- `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 已接受随本次 changeset 纳入本地 `v2` 的 lifecycle/fatal-only 实现：唯一 `movix.app` runtime/redaction/file writer、`FOLDERID_LocalAppData -> Movix\Logs`、`10 MiB / 200 MiB / 30 天 / 20 个历史`、诚实 `logging degraded`、固定结构化 lifecycle/fatal admission、唯一 Qt fatal composition、正常 hook 恢复与一次投递/终止均已验证。正式 production consumer 是 `movix.ui.qt.application`，不是测试专用入口；`--debug` 只增加 terminal projection、不增量写 file log，terminal loss 继续按 A8 强退。四文件聚焦测试为 `105 passed`，PySide6 未跳过。该登记不接受 Diagnostics view、Copy Summary、Open Log Folder、手动清理、typed domain adapters、stdlib logging adapter、完整 PySide6 矩阵、Linux 或完整 Product，也不改变 Project/history/dirty/Recovery/Workspace lifecycle。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4 = DECIDED`（历史记录）。它 `REOPEN` 001E3 对当前命令数量的永久上限判断：`VERIFIED current` 仍为 28 项 `CommandId`、6 项 shell effect、File/Edit-only 菜单和 11 项 QAction；`DECIDED future target` 是一个 application-global `APPLICATION_SHOW_DIAGNOSTICS`、一个无附加payload的 `SHOW_DIAGNOSTICS` effect、完整 definition、精确 29/7（`23 PRODUCT / 6 FEATURE_UNAVAILABLE`）和唯一 registry 第 12 项 root `Diagnostics…` QAction，Workspace snapshot 29、per-tab snapshot 21。完整设计已由001E5接受，不改写本历史状态；本登记不改变当前代码、公共导出数量、Project/history/dirty/revision/Recovery，也不宣称 Product 或实现完成。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R = DECIDED`（历史记录）。本轮只关闭001E4的四项契约缺口及dialog生命周期细化，保持菜单、共享QAction/Router/effect executor、命名、29/7/12、dialog-local操作、单一owner与无公共Diagnostics DTO不变；完整设计已由001E5接受，不改写本历史状态。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R2 = DECIDED`（历史 Contract 单点一致性修正记录）。只将`CommandStateSnapshot.states`的non-global计数更正为21；不改变001E4/001E4R设计范围。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`。正式接受001E4与001E4R形成的完整Diagnostics命令、菜单、隐私、handoff和Dialog生命周期设计；001E4、001E4R及001E4R2继续为历史DECIDED记录。接受范围锁定唯一根层入口、共享QAction/Router/effect executor、`APPLICATION_SHOW_DIAGNOSTICS`/`SHOW_DIAGNOSTICS`、29/7/12、23/6、Workspace 29/per-tab 21、完整definition、Theme/About/Diagnostics policy、View/Details/Copy隔离、私有handoff和异步parented WindowModal dialog cleanup；不接受源码、Product完成、公共Diagnostics DTO/导出、第二Router/effect/writer、日志级别、手动清理、Recovery、诊断包、上传、Linux或完整PySide6矩阵。
- `MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B = Accepted` 接受，固定 Qt Widgets、唯一 Theme owner、全局先应用/延迟 sink、Inspector/Export右侧Secondary Tool Dock和响应式Workspace边界；Spectrum 2 可见 UI 与 Fluent/Windows Window Chrome 行为边界又由 `REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted` 正式收口。仅授权后续分批实施，不代表Product场景完成。
- `INVESTIGATE-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4 = DECIDED` 保留为历史调查；`REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R = Accepted` 只重开 001C1 Frontier 2、001C3 Frontier 2 的 Windows provider 子集和 001E1 的 Windows provider 证据。普通/packaged 进程由同一 `movix.app` provider 按 package identity 结果选择 Known Folder flags，固定追加 `Movix\Logs`，把同一真实 `Path` 交给 file sink/Open Log Folder；不读取、保存或拼接 package family，不读环境变量，不建立逻辑 fallback。Windows 10 version 1703 是该 flag 能力下限，更早系统只报告既有 degraded/typed failure；Product、Qt、Copy、保留、A6/A8、001D6R/001D7R、001E5、Frontier 1/3 和 Linux `DEFERRED` 不变。001E1 的其余 lifecycle/fatal-only、redaction、retention、degraded 与 Qt 证据不重开；`REVIEW-IMPL-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F5 = Accepted` 已登记该 provider 实施复审，详见 [Local Diagnostics Runtime v0.1](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §23.5。
- `MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-WELCOME-RECENT-COMPACT-MENU-001A = Accepted` 接受；其 Welcome 蓝紫粉渐变是 Movix welcome-action component exception，普通可见 UI 服从 Spectrum 2。Compact Menu cutover 已由 `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted` 完成；Application Entry/Welcome Windows D 已由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口，Recent、完整桌面 UI仍未完成；Linux兼容进入未来统一平台门。
- 当前代码 `CommandId`/registry 为 29 项：23 `PRODUCT`、6 `FEATURE_UNAVAILABLE`，对应 7 个 shell effect、12 个 QAction；Workspace snapshot 为29、per-tab snapshot为21。`DOCUMENT_OPEN_RECENT` 仍静态 hidden，禁止 provider-ready 动态 availability，Contract gate 和 cutover 前 Welcome 完全隐藏 Recent。旧文档中的 23/6 -> 24/5 是 Open Recent 历史计划，不是当前 oracle，也不限制 001E4 Diagnostics 历史记录。普通 Save 不更新 Recent，QSettings identity 固定为 `Movix` / `Movix`。
- `REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted`：当前受限 Diagnostics 产品面已接入唯一 Product Menu 根层入口、shared Router/effect executor、WindowModal dialog、View/Details/Copy/Open Folder/Retry 与 exactly-once cleanup；用户 `VALIDATE-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-WINDOWS-001F6` 已通过 Welcome/Editor、modal、隐私、焦点和 Project 状态清单。全仓为2504 passed、1 skipped，唯一skip为既有WinError 1314 symlink权限；完整 Diagnostics Product及指定非目标仍未完成。
- `REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted`（FDL-04）已接受既有 lifecycle/fatal canonical consumer，`REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted`（FDL-05）已接受 Media 四类 source 与四处 raw bypass 删除，`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted` 与 `001G1R = Accepted` 已锁定 FDL-06 和 G2A 入口边界；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted` 接受 Program Settings 已 `COMMITTED` 后 refresh 失败的 `workspace_projection_degraded` / `program_settings_projection_refresh_failed`。`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR = Accepted` 与 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 = Accepted` 收口了两个 G2B family、Application Entry validator 与 runtime owner 的实施范围；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted`（2026-08-18）现接受 Workspace New/Open/Save/Save As/Close/Exit、continuation、teardown 与 shell effect failure 的真实接线，继续复用同一个 private observer/runtime，不新增公共 API 或第二路线。File/View/Details/Copy 仍为安全 typed projection，Debug-only 保留过滤异常链、frame metadata、冻结 owner correlation，late 严格 `late_discarded` 且不重试、不重放、不改写业务终态。`001G2B` 保持 Accepted；`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR = Accepted` 已登记并只纠正 Local Diagnostics Runtime §28.3 的 001G2C 文件表、Preview admission 闭集与 Application Entry grammar；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted` 现接受四 phase Preview admission Diagnostics、冻结 correlation、READY 前无 decoder/controller、late Debug-only 和 strict Entry grammar，既有回流证据为五份聚焦测试 `247 passed` 与六份源码 `py_compile` 通过。该历史登记未包含 retired admission/correlation 的当前回收结论；当前树的 FDL-07 自动审计对此已有 `VERIFIED` 证据。完整 Preview、Export、Theme、typed domain、正式入口 smoke、全量 pytest、Linux、完整 PySide6 矩阵和范围外非 Media stdlib logging 清理仍不是完整 Product 完成声明。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR = Accepted` 已显式 `REOPEN`/`SUPERSEDE` 原 001G2D 文件表，补入同一 Diagnostics observer 的 `_local_diagnostics.py`、Application Entry validator 及其直接测试 owner；corrected 001G2D 固定为 8 份源码、7 份测试，锁定 coordinator/worker/port typed/caught 闭集、generation/device epoch/request identity、terminal-late 和独立 playback Entry grammar。该设计/Contract 文件表继续作为实施边界的历史登记；当前树实现证据不改写该登记为 Accepted，当前状态见下条。
- 当前 Diagnostics 阶段状态（2026-08-20）见 [Local Diagnostics Runtime](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §38：`REVIEW-IMPL-LOCAL-DIAGNOSTICS-CONSUMER-CLOSEOUT-001G3 = Accepted` 已统一接受 G2D-G2G consumer 接线与 FDL-07 有界化范围。证据覆盖四 profile 隔离、秘密过滤、terminal-late Debug-only、cancel/stale/closed/normal late 静默、单一 Diagnostics runtime、Preview retired admission 单槽退休与 HMAC alias 无历史映射；最终自动门为 `python -m pytest -q`：`2621 passed, 0 skipped, 27 warnings`，退出码 `0`，`git diff --check` 通过。
- 用户已在可交互 Windows 环境通过正式 `movix` 与 `movix --debug` A-D smoke；Debug run `377f463d34ab4792aef34891d94f336a` 的正式 file sink 记录一次 `runtime_started` 和一次 `runtime_stopped`，进程正常退出。既有 PySide disconnect warning 仍是已登记的非阻塞 cleanup 噪声，不是 Diagnostics event、raw traceback、fatal 或 terminal failure。旧 raw Diagnostics 路线的清理结论仅限 G2D-G2G consumer 路径；全仓范围外旧 `str(error)` 站点继续为 `DEFERRED`。
- 2026-08-21针对正式`movix --debug PATH_TO_PROJECT`回流的`workspace_path_identity_unavailable`完成聚焦修复并澄清根因：用户命令中的v0.4技术fixture使用`.movix.json`文件名，Workspace此前误套New/Save As的规范`.movix`目标校验，并把该`ValueError`错报为identity unavailable。Open现只要求绝对现有普通文件，再由唯一reader校验v0.4 schema；New/Save As仍严格输出`.movix`。非法路径改回既有`workspace_path_invalid`，真实identity失败才携带Debug封闭阶段reason；File/View/Details/Copy和UI文案不扩展。Win32目录case-rule查询同时补齐pointer-sized`CloseHandle`签名，2000次连续查询前后process HANDLE均为261。原Diagnostics/path聚焦门为`289 passed、1 skipped`，新增两项Workspace回归通过，同一`av_sync_preview_project.movix.json`的owner级打开结果为`committed`；完整当前树自动门为`2361 passed、1 skipped、27 warnings`。Computer Use native pipe在三次规定恢复尝试后不可用，用户随后以同一正式命令完成窗口复验并确认通过；该路径故障的正式回归门已关闭。
- `integration/diagnostics-foundation-pending-gui-smoke` 的 checkpoint 名称保留历史来源；其正式 Windows 人工门和统一战略复审现已关闭，Diagnostics changeset 可进入用户授权后的正式提交/整合流程，但尚未合并或发布，也不代表完整 Diagnostics Product、Linux 或完整 PySide6 矩阵完成。
- dirty Close与aggregate Exit已经接入Cancel、Discard、Save、Wait、Cancel Task和Return to Editing；terminal close与global Export lease release保持exactly-once。
- `WorkspaceCommandRouter`是唯一产品命令Router。Move/Trim在手势开始时绑定exact coordinator和runtime generation，之后不按current tab重定向。
- `ProgramSettings`和Canvas的Apply、Undo、Redo、Save、Reopen已经接入同一Project/history路径。Program Settings局部布局闭环已提交为`63e2cee`，只记录该局部布局可用性，不宣称完整`CKA-SC-010`、Linux、DPI、High Contrast或无障碍完成。
- 001C2已删除app layer的`ACCEPT_CURRENT_MEDIA`、acceptance coordinator/事务/continuation和legacy/opaque路线；本批又删除了轻量Media Panel、独立Recheck及其Qt runtime/command投影，不存在Opaque或隐藏兼容分支。`movix.media.MediaObservationOwner`是唯一observation owner，001B返修已让shared及纯Preview/Export adapter只消费保留owner provenance的冻结delivery；001C3已将Preview、Export和`product_shell`切到final READY/FAILED batch delivery，不恢复兼容层。
- Preview是每标签runtime，只消费Program Semantic Evaluation与realtime preflight READY；媒体或capability blocked不创建decoder/runtime I/O。成功提交编辑后执行fresh refresh。
- Export也是每标签runtime，只消费同一Program结果与offline/delivery preflight READY；blocked在plan/backend I/O前结束，Workspace拥有唯一global active lease。
- Export Panel隐藏和重开保持同一任务。Save As只刷新未来Preview/Export的source context，不改写活动任务已经冻结的输入。

Preview和Export的详细状态分别见[A/V Preview Coordination](app/AV_PREVIEW_COORDINATION_V0_1.md)、[Export Plan](export/EXPORT_PLAN_V0_1.md)、[Export Backend](export/EXPORT_BACKEND_V0_1.md)和[Export Coordination](export/EXPORT_COORDINATION_V0_1.md)。

- `DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 保留为历史决定；`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 只接受 A6 Windows terminal discovery 与 Win32 permission 子集的固定两跳修订，A8 保持不变。Qt 前顺序固定为可写 Python 流 -> 有效 OS console handles -> 固定两跳（当前 Python -> 直接父 `movix.exe` -> launcher 直接父进程）-> `AttachConsole(explicit terminal PID)` -> 重新验证和重绑两条流；新增许可仅限六个 Toolhelp/process API，metadata 仅内存瞬时使用。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已验证该范围，正式 Debug 和普通模式两项 smoke 通过；native launcher 与 Linux Debug 继续 `DEFERRED`，不建立 ADR。
- 001D7/001E1 已通过实施复审并随本次 changeset 纳入本地 `v2`，尚未发布；两项接受不把局部 Windows 入口或 lifecycle/fatal foundation 扩大为完整 Debug、Diagnostics 或 Product 完成。

### 2.4 Program Semantic Evaluation

- `movix.program`已经实现并公开Program Semantic Evaluation v0.1；它只依赖标准库和`movix.core`，不依赖consumer、media backend、Qt或PyAV。
- `evaluate_full_program()`、`evaluate_program_at()`与`evaluate_program_range()`当前共享同一admission、全graph unknown/unsupported扫描、top-visible video、ordered audio contributions、segment/instant、dependency及capability requirement算法。
- 当前已实现成功范围是hard-cut video、audio-only、独立Audio Clip、linked/unlink等值、规范静音、gap/empty/EOS/after-EOS、Core conform/display transform与Program Canvas intent；`TextClip`仍返回typed unsupported，forward新Core语义返回typed unknown。
- `PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`及本任务已把独立音频切换为当前唯一Program路线：可选video和有序audio contributions；`AVClipLink`只拥有共同编辑/组合显示关系，不进入节目贡献、capability或执行DTO，unlink不改变节目声音。零贡献是规范静音，一项可直接执行，两项及以上声明`AUDIO_CONTRIBUTION_MIX`；mixer未实现时Preview与Export必须分别由自身最终preflight阻塞，不得选择第一项或静默丢弃。
- 当前decoder边界只消费已获准的exact Audio Stream；Media admission/preflight继续拥有binding、首PTS、presentation offset、sample rate与revision比较。旧`media_presentation_offset_mismatch`的media producer、consumer mapping与测试oracle已删除；Diagnostics/application entry的非目标allowlist保持不变。
- 独立音频失败继续复用唯一Local Diagnostics observer/runtime/writer/redactor、四profile和严格Entry grammar；Preview优先使用既有`preview_playback_failure`，Export优先使用既有`export_backend_failure`。共享mixer DSP owner、算法、格式与时延是`FRONTIER-MIXER-DSP-OWNER-001`，在首个多贡献执行批前决定；该FRONTIER不阻塞当前Accepted，因为两端preflight已经固定fail-closed结果。
- `IMPL-PROGRAM-INDEPENDENT-AUDIO-ATOMIC-CUTOVER-001`已完成Program DTO/evaluator/capability、shared preflight、Preview/Export全部consumer、source-independent decoder request/backend的原子接线，并删除linked-only resolver、link/video字段、audio-only unsupported、跨视频offset校验及旧oracle。多贡献在两端final preflight fail-closed，当前不启动decoder、device、backend或输出I/O；mixer真实执行、Timeline unlink产品入口、正式GUI验收和完整Audio/Preview/Export Product仍未完成。用户已授权在当前`integration/*`分支建立集成checkpoint；该checkpoint只作为恢复与复审锚点，完整音频GUI门关闭前不得合并或发布。
- 本任务当前自动验证：`python -m pytest -q`为`2361 passed、1 skipped、27 warnings`、退出码`0`；唯一skip是Windows symlink权限`WinError 1314`，27条为既有PySide disconnect warning，pytest退出后的临时目录`WinError 5`仍是已登记清理提示。`python -m compileall -q src tests`、公共导入/`__all__`（Program 42、preflight 47、app 134、export 91）、删除路线扫描和`git diff --check`均通过。正式`movix PATH_TO_PROJECT` GUI smoke尚未完成：Computer Use native pipe在三次规定恢复尝试后仍不可用，需在可用Windows GUI会话补验audio-only、独立Audio Clip、unlink等值、多贡献阻塞、Diagnostics与Export恢复路径。
- `INTEGRATE-TIMELINE-QTQUICK-GOAL-001` / `REPAIR-TIMELINE-QTQUICK-SPIKE-EVIDENCE-001` / `CLOSEOUT-QTQUICK-SPIKE-EVIDENCE-002` 的当前账本为：`AUDIO_PRODUCT_SMOKE = BLOCKED`（正式 `movix` GUI 所需 Computer Use native pipe 三次恢复尝试仍报系统找不到指定文件，不能以 offscreen/unit/example 替代）；`QTQUICK_DECISION = VERIFIED`；`DOCUMENT_CLOSEOUT = VERIFIED`（见 [Timeline Rendering Architecture](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[ADR-0007](adr/0007-widgets-shell-qt-quick-timeline-renderer.md)）；`PRIVATE_SPIKE = VERIFIED`，依据最新 [all.json](../tools/perf/timeline_qtquick_spike/artifacts/all.json)、[qquickwidget.json](../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.json) 和 [qquickview-container.json](../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.json)。最新真实 Windows artifact 报告 Windows `Windows-11-10.0.26200-SP0`、Python `3.13.14`、PySide6/Qt `6.11.1`、Direct3D11、screen `P275MV`、logical DPI `96.0`、physical DPI `[81.82550335570468, 81.8865671641791]`、device pixel ratio `2.0`，共同终点为 `QQuickWindow.afterSynchronizing` -> `QQuickWindow.afterFrameEnd`，且 `process_events_is_measurement_endpoint=false`。两个 embedding 各自 32/32 complete matches，所有 lifecycle record 均为 `projection_update < scenegraph_synchronization < afterFrameEnd` 三阶段；`QQuickWidget` 的 p50/p95/longest freeze 为 `17.42745/17.950004999999997/18.0649 ms`，截图 [qquickwidget.png](../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.png) 为 `1856x1000`、最终 generation `54` 可见、release 通过；`QQuickView + QWidget.createWindowContainer()` 的 p50/p95/longest freeze 为 `16.6101/16.79973/17.231 ms`，截图 [qquickview-container.png](../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.png) 为 `1856x1000`、最终 generation `61` 可见、release 通过。`qquickview-container` 仅为 preferred candidate / PROPOSAL，不是 Accepted embedding、正式 Timeline 接线或 production renderer；此前 native-container DirectComposition/D3D11 swapchain 黑屏仍保留为历史运行事实，但已被后续真实 Windows rerun 覆盖为当前证据。renderer failure boundary 与 owner 不变；Widgets 壳保持不变，全 QML 主壳和 Preview Qt Quick 迁移为 `DEFERRED`。正式接线前仍缺真实 Timeline consumer-ready 评审、单 renderer 原子切换、旧路线删除、全量 pytest、Project/API/依赖门和正式 `movix` GUI 验收，不宣称 Timeline Product 完成。
- Timeline private render projection 与 per-tab selection/viewport envelope foundation（2026-08-21）已实现并验证：新的纯 Python immutable snapshot 与 viewport payload/`viewport_revision` 由私有 projection owner 生成，当前正式 `TimelineScene` 是唯一生产 consumer；grid、Clip 绘制与命中几何均从 snapshot 消费，当前 QGraphics Timeline 通过 ProductShell 生命周期与 current-tab gate 消费 accepted viewport envelope，每个 Tab 的 renderer epoch/generation、accepted publish、revoke 与 stale-drop 均留在私有 owner，Router 仍是 selection/primary/correlation 的唯一真相，Qt adapter 只恢复 opaque key 对应的 typed intent EntityId。该 foundation 不新增公共 API、不接 Qt Quick、不改变 Project/history/dirty/selection truth、不增加 viewport persistence，也不宣称 `TE-REQ-041045`、`TE-REQ-083086`、`TE-SC-003`、`CKA-REQ-079096`、DPI 性能或无障碍验收完成；后续原子 renderer gate 与正式 `movix` GUI 验收仍需独立完成。
- `FOUNDATION-TIMELINE-DRAG-OVERLAY-004A` 已把 move、trim-start 与 trim-end 的 geometry-only drag overlay 收敛到同一 private immutable envelope：leaf 只见 opaque visual key、pixel geometry、闭集 mode/state 与 z-order；`TimelineScene` 是唯一真实 visual consumer，既有 `_WorkspaceTimelineDragOwner` 继续是唯一 commit/cancel owner。linked pair、Esc、release、tab/window close 与 stale/revoke 均撤销 overlay，且不改 Project/history/dirty/revision；不实现或伪造 collision/lock/snap/`valid`/`blocked` 预校验。自动证据为两个聚焦 UI 文件 `88 passed, 21 warnings`、`compileall` 与`git diff --check`通过；正式`movix` drag/trim/Esc/fullscreen-Escape/跨标签 smoke 尚未执行。本 checkpoint 仅是恢复与复审锚点，集成未完成，不得合并或发布。
- `tests/vectors/program_semantics/v0_1/`继续以固定schema保存30份JSON、74个全局唯一case并覆盖`PSE-001`–`PSE-036`；旧linked-only expected已按ADR-0006原位迁移为最终`audio_contributions`DTO，runner保持逐值执行。Export plan的2个语言向量case与Audio Playback的21个case也已迁移/复验；没有删除跨语言oracle或以Python-only测试替代。
- 001B已把media、Program和共享preflight切到最终五态：fresh完整unverified与match在strict binding及consumer capability满足时READY，changed/missing/unsupported typed blocked。observation-correlation返修又把shared assembly和两端adapter收紧为owner delivery-only入口，逐Asset验证exact target、完整scope、`FULL_SCAN`和location关系，并逐值保留owner `evidence_set_id/revision`；纯边界不执行probe、baseline写回或Project mutation。decoder/render/play与plan/backend/temp/publish仍只能在最终READY后发生。
- 001B provenance边界证明了单Asset delivery；001C1已在同一个`MediaObservationOwner`中实现Accepted batch：不同physical work保留各自work-level `evidence_id/evidence_set_id/revision`，Program consumer使用owner-issued batch set/revision，且同work跨Asset只观察一次。batch公共面已同步到`movix.media`/`movix.preflight`，001C3已完成真实Workspace/Qt接线；完整产品Media场景仍未完成。
- [Program Consumer Preflight / Adapters v0.1](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)既有设计/实现已Accepted，共享纯`movix.preflight`当前公开47项API；001B已删除旧unverified blocker、Accept recovery成员及旧revision字段命名，统一为`expected_media_*`。001C1新增batch provenance与`ProgramAssetObservationProvenance`，公共根名称数量已按最终代码同步。Export job execution baseline始终只属于单次job，不写回Project expected baseline。
- [Expected Media Baseline v0.1](media/EXPECTED_MEDIA_BASELINE_V0_1.md)的§18 reset已Accepted，但完整Media产品场景仍未完成。Simple Plan由001A固定生成baseline=None且不执行I/O；001B共享preflight凭fresh完整observation完成admission。app package Accept链已删除（001C2）且app storage/Open已切到v0.4-only；001C3已完成Qt Preview/Export batch接线；本批删除轻量Media Panel/Recheck；001C4已删除未消费的Import/Replace/Relink私有mutation/history foundation，不得增加fallback或测试专用生产入口。001D1已完成当前artifact/example/技术smoke Project的v0.4重建；本批完整自动门及正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`。正式Import/Replace/Relink、完整Media Panel和Source Monitor入口由后续独立Media产品阶段完成。
- `OPEN-051-R`/`OPEN-053-R`已Accepted的未来Media mutation语义仍然有效：确认Import集合原子提交时建立baseline；Replace以候选媒体的fresh完整证据原子替换baseline；Relink不建立、清空或重置baseline；observation、Recheck、Preview与Export不写baseline。所有mutation只经过每标签唯一`ProjectSession`与`movix.editing` history边界；成功恰有一个history entry并按既有Contract推进Project revision，failure/cancel/stale保持Project、history、dirty和revision不变，Undo/Redo不执行media I/O。当前正式Import/Replace/Relink入口及Media mutation恢复入口尚未实现，不能把这些Accepted未来行为宣称为当前产品交付。
- 当前`changed`、`missing`、`unsupported`仍使Preview/Export保持typed blocked；当前没有Media mutation恢复入口。Accepted未来恢复方向分别是恢复原媒体或明确Replace、恢复位置或严格Relink、修正输入/媒体或明确consumer设置；Relink不得重置内容或revision预期，且不得新增fallback。
- Accepted分层边界是Core Project持久expected baseline、media当前物理observation/纯比较、editing closed change/pure prepare与每标签唯一ProjectSession原子commit；immutable source-context projection及其identity/revision也只由ProjectSession发行。`movix.preflight`只依赖core、program、media公共纯值与标准库；app/export依赖其公共纯API，core/program/media不反向依赖它。

详细行为见[Program Semantic Evaluation v0.1](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。

## 3. 当前公共API、schema与命令快照

公共名称以各包`__all__`为代码真相；[Python Package API Maps](PYTHON_PACKAGE_API_MAPS.md)和[App Python API Map](app/APP_PYTHON_API_V0_1.md)只做导航。

| Package / module | 当前唯一名称数 |
| --- | ---: |
| `movix.core` | 57 |
| `movix.compiler` | 2 |
| `movix.editing` | 18 |
| `movix.program` | 47 |
| `movix.preflight` | 47 |
| `movix.media` | 53 |
| `movix.export` | 92 |
| `movix.app` | 134 |
| `movix.ui` | 11 |
| `movix.ui.viewmodel` | 6 |
| `movix.ui.qt` | 20 |
| `movix.app.workspace_commands` | 31 |

当前`CommandId`与registry均为29项：23项`PRODUCT`、6项`FEATURE_UNAVAILABLE`，对应7个shell effect和12个QAction；Workspace snapshot为29、per-tab snapshot为21。已删除`ACCEPT_CURRENT_MEDIA`和轻量Media Panel command/effect；`CommandReasonCode`为31项。

## 4. 性能诊断与人工证据

- 当前设备诊断中，Timeline viewport paint通常约2–5 ms，active Export下p95约9 ms；它不是原先标签切换约1.5–1.8秒冻结的主因。
- 根因是同一次Qt event burst触发62次重复状态投影；私有Qt合并状态机把同turn回调合并，因果诊断结果为`62 → 1`。对应自动测试验证同turn事件只交付一次最终投影。
- 真实产品人工复测已经确认标签切换流畅。
- 已通过的针对性人工证据包括：`CAN-R1`、Timeline `R1–R7`、`PRE-R1`/`PRE-R2`、Export Panel、active-task Close/Exit、aggregate Exit及A/B exact-origin。

这些是既有实现与当前设备的针对性证据，不是本次文档同步新增的验收；`REVIEW-NPE-CUT-FINAL-001`已经确认其覆盖最终代码态。该结论不扩大Product完成范围，尤其不能把当前设备诊断冒充`OPEN-012-R`要求的正式跨设备、固定fixture、可重复性能基线。

## 5. 当前阶段与提交状态

- Movix-V2唯一稳定开发主线为`v2`。`legacy main`与`v2`无共同祖先，属于明确排除的历史路线；本阶段不修改、不删除`main`或其独立worktree。
- v0.4-only Media cutover与Program Settings局部布局已进入本地稳定`v2`。本地晋升只收口这两个已明确的局部能力；完整Media、完整Program Settings、Linux/跨平台和完整Product仍未完成。
- 最终自动集成门通过的固定代码/文档tip为`4cd1cb9ef3075bbc5f49f39165ca573eda01c223`；在本次收口提交前，`v2`与`integration/expected-media-v04`均精确指向该tip。
- 最终自动集成门证据为`2362 passed、1 skipped、27 warnings`，pytest退出码为`0`；`compileall`、60项artifact、公共API及旧路线扫描全部通过。唯一skip是WinError 1314 symlink权限；pytest退出时的WinError 5清理提示不是测试失败。本次文档收口不重复运行pytest、compileall或人工smoke。
- 治理状态：`REVIEW-STABLE-MAINLINE-PROMOTION-001 = Accepted`；`VERIFY-FINAL-INTEGRATION-GATE-001 = Passed`；`PROMOTE-STABLE-V2-001 = Completed`。
- 本地晋升不等同于远端同步或产品发布：`origin/v2`固定为`44163567a4df50bdc435b1f46d7824ac974d332b`，仍是本地`v2`的祖先，待通过普通fast-forward同步；本任务不执行push或force push。
- `integration/expected-media-v04`已完成集成使命；在删除前它是当前`v2`的祖先，并在本次提交后使用非强制`git branch -d integration/expected-media-v04`安全删除。该删除不影响`main`或其worktree。
- NPE-CUT功能性接线、详细Contract、API Map和当前上下文同步已由既有阶段完成；本次只收口本地稳定主线、最终门、远端关系和集成分支生命周期。
- 历史验证证据曾得到`1465 passed、0 skipped`；AGENTS.md单行v0.3导航修正后的历史复核为`1464 passed、1 skipped`且pytest退出码为0，唯一skip是当前Windows账户无法创建symlink的已知`WinError 1314`环境分类；这些记录不替代本批不重新运行的测试证据，也不改变历史Linux失败记录。
- 既有历史记录包含`compileall`、API/schema/owner/依赖/Markdown链接及旧路线删除扫描和人工证据；本批只重新执行文档链接、`git diff --check`、API `__all__`数量/唯一性与缓存暂存区核验。
- `AUTH-NPE-CUT-001 = Complete`、`REVIEW-NPE-CUT-FINAL-001 = Accepted`、`DOC-NPE-CUT-FINAL-STATUS-CLOSEOUT-001 = Accepted`；授权、最终战略审核和文档收口门均已关闭。
- 当前局部能力提交为：v0.4-only Media cutover提交`21c54e4`，Program Settings局部布局提交`63e2cee`；二者现已纳入本地稳定`v2`。远端同步与产品发布仍未发生。
- Program Semantic Evaluation Contract已经Accepted；`REVIEW-PROGRAM-SEMANTIC-EVALUATION-001 = Accepted`。
- 历史记录：`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`已在Timeline/Audio Product、Program/Media/Preview/Export Contract、Sequence Program Architecture、Core历史API说明和Project JSON v0.4收口独立音频正式设计；本任务现已完成其代码路径原子接线，不改Project schema/history或Diagnostics authority。
- `eff141f`至`54926ce`完成001A–001F private foundation；用户明确授权的`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`完成旧版instant、dependency、capability、三个公共evaluator、47项包根API与`PSE-001`–`PSE-036`向量。该旧版DTO/公开面已由本任务的42项当前Program API替换；同一批语言向量没有删除，而是原位迁移到当前DTO。
- 历史001G自动证据包括：旧`tests/program`为`437 passed`；两个不同`PYTHONHASHSEED`各为`437 passed`；unknown/future enum专项10项、instant/dependency/public evaluator/API专项13项、旧向量76项、Core media-time/link/snapshot/Project JSON定向170项均通过。历史数字不替代当前`2359 passed、1 skipped`全仓门；当前30份Program向量、Export plan向量和Audio Playback向量均继续由各自runner执行。
- 原始全仓Qt native crash已确认是独立测试生命周期缺陷：六个Qt测试文件过去可能临时创建并丢弃`QApplication` Python wrapper。当前`tests/ui/conftest.py`唯一session owner与per-test Qt清理边界已经修复该问题，未修改生产Qt或新增依赖；修复后的原始单进程全仓整合结果为`1901 passed, 1 skipped`、退出码0且无`0xC0000005`。唯一skip仍是当前Windows账户无法创建symlink的`WinError 1314`；PySide6测试没有因缺失跳过。2026-08-05复核结论为`REVIEW-FIX-QT-TEST-APPLICATION-LIFECYCLE-001 = Accepted`。
- `REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。001A已完成Core/Project JSON/Simple Plan唯一v0.4格式片段；`IMPL-V04-ONLY-MEDIA-CUTOVER-001B-MEDIA-PREFLIGHT`已完成media/program/shared preflight五态与最终命名、Program v0.4 vectors及Export直接adapter；001C3完成Qt Preview/Export batch-only consumer接线；本批删除轻量Media Panel/Recheck command/effect/runtime；001C4删除未消费的Import/Replace/Relink私有mutation/history foundation；001D1完成当前Project artifact重建及migration-free机械守卫。observation-correlation返修后的聚焦三域为`686 passed`，其中新增26项provenance/exact target/scope专项；后续001C3专项与`tests/ui`已通过。本批完整自动门及正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`；不得扩写为完整Media Product完成。
- `REPAIR-CLOSEOUT-V04-ONLY-MEDIA-CUTOVER-001D3-REMOVE-PREMATURE-MEDIA-PANEL-001`自动证据：`python -m pytest -q --tb=line`为`2362 passed、1 skipped、0 failed`，退出码`0`；PySide6/Qt测试实际执行，唯一skip为Windows symlink权限`WinError 1314`；pytest退出时的`WinError 5`临时目录清理提示不是测试失败。`python -m compileall -q src tests examples`、公共导入与`__all__`/API Map、删除路线扫描、owner/依赖核对及`git diff --check`均通过；cached diff为空。
- `CLOSEOUT-V04-ONLY-MEDIA-CUTOVER-001D4-FINAL-ACCEPTANCE-AND-COMMIT-MANIFEST-001`正式人工证据：用户通过正式`movix`入口及`movix "E:\Movix-NPE-Smoke-001\projects\B\B-relative.movix"`复验通过；菜单无Media，Open、Preview、Export、多标签、Close、Exit均正常且无异常。v0.4-only Media cutover = `Accepted`；不得扩写为完整Media Product完成。
- `DOC-PRE-RELEASE-BREAKING-CUTOVER-POLICY-001 = Accepted`：首次正式发布前schema编号、fixture、example和smoke默认没有兼容义务；技术路线变化可在受影响能力内原子破坏性cutover，并必须删除旧owner、reader、writer、migration、fallback、兼容字段和旧测试oracle。v0.1–v0.3 Project兼容决定已由本政策和完成的v0.4-only cutover显式Supersede，只保留Historical文档/Git记录；无直接Product需求ID，本政策只影响Expected Media及`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`、`MA-SC-042`–`MA-SC-050`的后续Admission设计。
- `R1A-R2`、`R1B`、`R2B2`、`R2B3`不再按旧路线恢复；001D1已完成fixture/example/smoke artifact重建，本批完整自动门及正式`movix`人工复验均已通过。正式Import/Replace/Relink属于后续独立Media产品阶段，不阻塞当前cutover，也不得扩写为完整Media Product完成。
- `IMPL-V04-ONLY-MEDIA-CUTOVER-001C1-BATCH-PROVENANCE`已完成batch DTO、owner/work复用、batch revision、READY/FAILED/terminated生命周期、shared assembly及Preview/Export直接adapter的batch-only接线；`REPAIR-IMPL-V04-ONLY-MEDIA-CUTOVER-001C1-TERMINAL-BATCH-RETENTION-001`已修正owner只保留pending batch、终态锁内移除、callback后typed拒绝查询及late callback丢弃。Workspace/storage/Accept旧链删除与app storage/Open的v0.4-only切换已由001C2完成；001C3已完成Qt Preview/Export batch-only接线；本批已删除轻量Media Panel/Recheck及其command/effect/runtime，`tests/ui`与Preview/Export adapter专项通过；001C4已删除未消费的Import/Replace/Relink私有mutation/history链；001D1已重建当前v0.4 artifact；本批完整自动门及正式`movix`人工复验均已通过，v0.4-only Media cutover = `Accepted`。
- R2B1本批自动证据：`tests/media`为`186 passed`，`tests/app`为`748 passed`，`tests/ui`为`269 passed`。本批未运行完整`python -m pytest -q`，也未运行人工closeout；`compileall`、`git diff --check`、media API导出/地图和依赖方向扫描通过。未产生新的Product验收证据，Preview/Export与cache仍不属于本批。
- Theme Foundation实现及返修已由`REVIEW-REPAIR-IMPL-DESKTOP-QT-THEME-FOUNDATION-001A = Accepted`接受；其自动证据为`1956 collected`、`1955 passed、1 skipped`，唯一skip是Windows symlink权限环境项，PySide6测试未跳过，`compileall`与`git diff --check`均通过。Windows `movix`人工验收已通过，本轮不保存截图；Linux兼容、200% DPI、High Contrast、正式辅助技术及Product场景仍未完成，Linux不阻塞当前Windows主门。
- Desktop UI Foundation设计状态为Accepted：`REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B = Accepted`。Desktop Window Chrome设计也已由`REVIEW-DESIGN-DESKTOP-CUSTOM-WINDOW-CHROME-001A = Accepted`接受，并正式替代Foundation中“window chrome由Qt/OS提供”的旧决定；`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`进一步固定 Spectrum 2 是唯一可见 UI 方向、Fluent/Windows 只拥有 Window Chrome 行为、Qt 是实际 adapter、Product/Contract 拥有业务语义、Movix 拥有品牌差异。当前运行时仍只允许 published/approved token；direction-only/reference-only、Light、High Contrast、typed token schema 和组件迁移均未实现；该状态只授权分批实施，不代表代码、Product场景、Linux支持或跨平台完成。
- Windows Chrome D 当前已实现行为门已关闭：`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-STATE-SNAP-004D2 = Accepted`，作为004D3最终集成的一部分接受；`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-ZOOM-SNAP-004D3 = Accepted`。本门直接Product锚点只取 Commands/Keyboard/Accessibility 的`CKA-REQ-008`、`CKA-REQ-045`；native zoom、DWM和Windows Snap没有独立PRD编号，属于Accepted Window Chrome Architecture决定。
- 当前Windows HWND在`WinIdChange`后只补`WS_THICKFRAME`并保留`WS_POPUP`、`WS_SYSMENU`与min/max box，不加入`WS_CAPTION`；失败回滚且没有geometry fallback。caption、drag surface双击、System Window Menu和fullscreen恢复统一经私有`_windows_window_state`发送`ShowWindow(hwnd, 3/9)`，非Windows/offscreen保留Qt路径；adapter不拥有第二份状态或restore geometry，Qt `WindowStateChange`继续投影可见状态。DWM为normal/restored `ROUND(2)`、maximized/fullscreen `DONOTROUND(1)`；Win+Arrow由Windows拥有，minimum size保持`1024×680`。不存在`WM_NCHITTEST`、`nativeEvent`、`WS_CAPTION`、`SetWindowPlacement`、手写geometry或第三方依赖。
- 004D3最终证据为定向`63 passed`、相关UI`201 passed`、全仓`2164 passed, 1 skipped`；唯一skip为既有`WinError 1314` symlink权限，PySide6/Qt未跳过，compileall/diff/空白/禁止项扫描通过。capability probe确认maximize后`IsZoomed=True`、`GetWindowPlacement.showCmd=3`、DWM=`1`、caption=`Restore`，restore后`IsZoomed=False`、`GetWindowPlacement.showCmd=1`、DWM=`2`、caption=`Maximize`，HWND不变且restore rect保持。用户已通过正式`movix`完成caption、双击、System Menu、Win+Arrow/Edge Snap、四边四角resize、modal、菜单与Close物理smoke。
- 本门不代表Desktop UI、Product、完整Windows平台、Linux或`CKA-SC-011`完成。系统阴影仍为Unproven；当前单显示器硬件未覆盖多显示器/混合DPI；Snap Layout maximize-hover不因Win+Arrow通过而完成；fullscreen没有正式产品入口；High Contrast、完整 NVDA/Narrator 产品场景、Chrome视觉集成和主题矩阵仍未完成。Application Entry 的 NVDA 证据仅限本批 Welcome 局部名称/角色/焦点恢复。Linux兼容由未来统一平台门负责，不阻塞当前Windows主门。Theme的唯一运行时输入仍为`tokens.json`，唯一`_QtSemanticThemeOwner`边界不变。
- 关闭重入修复已接受：`REPAIR-DESKTOP-WINDOW-CLOSE-REENTRANCY-001E = Accepted`；定向 `109 passed`、全仓 `2119 passed, 1 skipped`、PySide6/Qt `6.11.1`，唯一 skip 为 Windows `WinError 1314` symlink 权限；用户已通过 Windows 正式产品入口人工测试。
- Application Entry / Welcome A-D已完成当前 Windows 实现收口并已提交：Windows 定向 UI 为`138 passed`，全仓为`2164 passed、1 skipped`，Python `3.13.14`、PySide6/Qt `6.11.1`，唯一 skip 为既有 Windows `WinError 1314` symlink 权限。用户已通过正式 `movix` 完成 Welcome、New/Open、A/B/C 多标签、Close/Exit、Product Menu/快捷键、焦点/Tab、无 Main global toolbar、NVDA 局部名称/角色/焦点恢复及无 traceback/卡死/重复窗口人工矩阵。`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`。对应提交为`925ccd56da70a92d5484af94487eb25f6c7d77b5`、`d82b0c3f9c92e9234d8c9559847e168e88c7c395`、`41a6a7208371fe24876d6080eed07fa17c40d8be`；该批当时HEAD为`41a6a7208371fe24876d6080eed07fa17c40d8be`。
- 当前 Windows 实现范围可记录`NAV-001`、`NAV-002`、`WP-SC-001`、`WP-SC-002`和`CKA-REQ-015`证据；`CKA-SC-002`只覆盖实际存在的 Product Menu、既有快捷键和 Welcome 按钮，不恢复 Main global toolbar；`PPC-REQ-033`只记录 Welcome visible/operable 观察，不宣称`PPC-SC-006`或正式性能基线。Linux `136 passed、2 failed、0 skipped`继续作为未来统一兼容门输入，不重新打开当前 Windows D。
- 当前仍不得宣称`NAV-003`、`DOC-007`、`OPEN-023`、完整`CKA-SC-001`、完整无障碍、完整Desktop UI、完整Product或正式OS矩阵完成；Linux、跨平台及其余`CKA`/`PPC`场景仍未完成。Expected Media 002T的reset与v0.4-only实现已通过001D2完整自动门：001A/001B已落地格式与纯preflight边界，001C2已完成app package的Accept/legacy/opaque删除与app storage/Open的v0.4-only切换，001C3已完成Qt Preview/Export batch接线，本批删除轻量Media Panel/Recheck，001C4已删除未消费的Import/Replace/Relink foundation，001D1已完成当前v0.4 artifact重建，本批完整自动门及正式`movix`人工复验均已通过，v0.4-only Media cutover = `Accepted`。正式Import/Replace/Relink、完整Media Panel和Source Monitor是后续独立Media产品工作，不阻塞当前cutover；完整Media/Preview/Export Product仍未完成。

### 5.1 首次正式发布前兼容政策

首次正式发布前，开发期schema、测试fixture、example和smoke文件默认没有向后兼容义务，也不构成发布承诺。只有明确登记真实外部数据/用户/集成、支持期限和退出条件后，才能要求兼容；新决定必须显式supersede旧Contract，不允许两个真实来源并列。详见[ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。

历史实施批次、测试数量和审核流水留在详细Contract、Architecture、阶段Plan及Git，不在本短上下文重复。

## 6. NPE-CUT以外的后续产品差距

以下是后继产品工作，不应误写成NPE-CUT失败：

- Expected Media当前cutover的代码、自动门和正式入口人工验收已完成本批范围：Core/compiler的v0.4-only格式、media/program/shared preflight五态、app/storage/Workspace切换、Qt Preview/Export batch-only接线、轻量Media Panel/Recheck删除、001D1当前artifact重建及未消费的Import/Replace/Relink私有mutation/history foundation删除均已完成。v0.4-only Media cutover = `Accepted`，但不扩写为完整Media Product完成。正式Import、Replace、Relink、完整Media Panel、thumbnail、bins、search与完整Source Monitor必须在后续独立Media产品阶段按最终入口和owner原子实现。
- package-owned Application Entry、GUI script和零标签Welcome A-D已存在于已提交的 Windows Desktop changeset，并已完成当前 Windows 自动与正式 `movix` 人工复审；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`，Application Entry 不再阻塞后续聚焦 Desktop 审核。Linux兼容属于未来统一平台门，不是当前D前置。
- Debug cross-platform design closeout `REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`、terminal fail-fast closeout `REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 与 launcher discovery closeout `REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 已由 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 回流：`DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 继续作为历史记录，001D7 只接受固定两跳/显式 terminal PID 的 Windows 正式入口实现。正式 PowerShell `movix --debug` 与普通 `movix` smoke 已通过；这不允许宣称完整 Debug 可运行或完整 RDI 场景完成。未来 Linux 平台门定义 Linux 检测机制与验收，native launcher 与 Linux 继续延期，但复用同一命令和强退结果。普通 `movix`、唯一 Qt composition、Workspace、Router、event loop 与 Project 语义保持不变。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted` 已将 `DIA-003`、`DIA-004`、`PRI-001` 与 `RDI-REQ-040`–`056`、`067`–`079` 的日志详细度收口为固定最小生产收录：保留结构化 `runtime_started` / `runtime_stopped` 标记、唯一 fatal boundary 的有界脱敏 projection，以及既有 Product 已接受的稳定结构化 observation；内部 wiring、自由文本、raw 输入和未接受的 support 数据不写生产日志。`--debug` 仅增强同一已接纳事件的终端 projection，不增加普通文件日志、目录、保留或轮转；没有日志级别配置、设置页、环境变量或第二命令。未来 support capture、诊断包、额外 source class 或用户可调详细度需独立评审；不改变 `movix.app` owner、A6/A8 terminal effect 或 Project/Workspace 语义，当前实现随本次 changeset 纳入本地 `v2` 且尚未发布。
- `REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted` 已在上一条 001E2 的历史“同一已接纳事件”文字之后正式 `SUPERSEDE` 该字段限制；FDL-04 lifecycle/fatal 与 FDL-05 Media 子集已分别由 001F9、001G0 实现接受，FDL-06 设计及 G2A 入口范围已由 001G1/001G1R 收口。`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted` 完成 Program Settings post-commit refresh 的唯一 Workspace consumer；`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR = Accepted` 与 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 = Accepted` 已更正 G2B 同批入口与 runtime owner 范围，`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted` 完成 Workspace failure families 的实施复审。`001G2B` 保持 Accepted；`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR = Accepted` 已登记并只纠正 Local Diagnostics Runtime §28.3 的 001G2C 文件表、Preview admission 闭集与 Application Entry grammar；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted` 已接受其实现子集，retired admission/correlation 未显式回收的 FDL-07 非阻塞资源审计风险仍在，唯一下一门为尚未开始的 `001G2D`。A6/A8、001F7 产品面、file retention、无上传/遥测与范围外非 Media stdlib logging 现状不变，完整产品验收仍未完成。
- Local Diagnostics foundation `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B2 = Accepted` 与实现前边界复审 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 已完成设计收口；C1 Frontier 1/2 与 C2 Frontier 3 的历史 `DECIDED` 记录保持不变。`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 已进一步接受随本次 changeset 纳入本地 `v2` 的 lifecycle/fatal-only 唯一 runtime/redaction/file writer、Windows local-data/retention/degraded 和 Qt fatal composition，实现已有正式 production consumer。001E1 登记不接受的完整 Product、手动清理、typed domain adapters、stdlib logging adapter、完整 PySide6 矩阵和 Linux 仍未完成；当前受限 View/Details/Copy/Open Log Folder 已由 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 接受。不得以日志文件存在或 offscreen 通过宣称完整 Diagnostics；当前尚未发布。
- 001D6R 只关闭 Windows launcher discovery 的设计复审，001D7R 只接受其固定两跳正式入口实现：必须继续保持 A8 的运行中终端失效立即强退、普通 `movix` 不变、metadata 不持久化，且不得引入任意祖先遍历、完整路径/命令行读取、额外 Win32 permission、fallback 或第二入口；native launcher 与 Linux 继续延期。
- 当前平台顺序已收口为 Windows 主门、Linux 未来统一兼容门：当前 Windows D 已关闭；Linux offscreen/WSLg/X11/Wayland/发行版证据在未来统一门执行前，不得宣称 Linux 支持或跨平台完成，也不重新打开当前 Windows D。该顺序不改变 Core、editing、program、media 与 `movix.app` 的平台无关边界。
- 未来 Linux 统一兼容门已登记当前输入：Debian 13.1/WSL2、PySide6/Qt 6.11.1；指定 offscreen 矩阵 `136 passed、2 failed、0 skipped`，两项均为 Program Settings 跨字体布局（label文本77px、控件76px），Application Entry自身无已证实Linux语义失败，WSLg真实窗口因停止线未运行，PyAV下载超时不是该失败根因。该记录不授权Linux实施或支持声明。
- `INVESTIGATE-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4 = DECIDED` 与 `REVIEW-DESIGN-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F4R = Accepted` 的正式登记只收口 Windows provider；`REVIEW-IMPL-WINDOWS-PACKAGED-DIAGNOSTICS-PATH-001F5 = Accepted` 已接受 15700 -> `flags=0`、122 -> `flags=0x00040000`、其他结果 fail-closed、单一真实 `Path`、无 package family/环境变量/路径 fallback，以及 OSError/`wstring_at` ValueError 降级和未知异常传播。runtime 聚焦测试为 `58 passed`，既有七文件门为 `252 passed`，Store Python 正式入口人工 Open Log Folder 通过；整体 Windows 支持矩阵仍属未来平台门，完整 Diagnostics 产品面不变。
- audio-only与独立Audio Clip的Program、decoder、Preview/Export consumer代码路径已经完成；mixer执行、Timeline unlink产品入口、正式GUI smoke、完整Preview/Export Product仍未完成；`TextClip`和contentless trailing gap等其他Program Contract差距也未完成。
- Preview尚未按`ProgramCanvas`执行fit/center/black构图。
- Preview Contract中的完成/未完成边界必须保持：`PM-SC-038`、`PM-SC-039`和`PM-SC-044`已完成；`PM-SC-034`只完成成功提交后的fresh refresh分支，rejected/no-op分支仍不完整；`PM-SC-035–037`、`PM-SC-040–043`仍未完成。
- 完整逐帧、scrub、timecode、Source transport及媒体恢复面尚未实现。
- `EDL-REQ-028`要求的外部目标变化保护尚未实现。
- 完整专业Export preset、队列、报告、跨重启和正式分发审批尚未实现。
- `OPEN-012-R`正式性能基线尚未执行。
- README继续延期到产品阶段完成或用户另行授权时集中同步；它不是NPE-CUT门禁。

## 7. 依赖与按任务读取

核心依赖方向：

```text
core <- compiler
core <- editing
core <- program
core <- media
core/program/media -> preflight
core/program/media/preflight -> export
core <- ui(pure)
core/editing/program/media/preflight/ui(pure) <- app
core/ui/app/media/export <- ui.qt
core/compiler/app/export/ui.qt <- movix.ui.qt.application:main composition root
```

`movix.editing`和当前`movix.program`都只依赖core和标准库；`movix.app`不得直接依赖PyAV/PySide6；Qt/PyAV对象不得进入Core、Project JSON或editing history。`movix.preflight`固定依赖`core + program + media公共纯值 + 标准库`；app/export已通过其公共纯API接线，core/program/media不得反向依赖preflight，preflight不得依赖app/export/Qt/PyAV/backend。

| 任务 | 优先读取 |
| --- | --- |
| Product目标或验收 | 对应`docs/product/`需求文档及明确ID |
| Core model / Project JSON / Compiler | Sequence / Program Model、Project JSON v0.4、历史v0.1-v0.3格式、Core v0.1/v0.2中仍有效的graph/media/time Contract与API Map；当前runtime不得读取legacy |
| Project editing / history | Project-level Unified History |
| Workspace / ProjectSession / command / Qt composition | Workspace Lifecycle、Workspace Architecture与ADR-0003 |
| Preview | A/V Preview Coordination |
| Export | Export Plan、Backend与Coordination |
| Local Diagnostics / Debug / local logging | [Local Diagnostics Runtime v0.1](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)、[Desktop Application Entry / Welcome](app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)、[Desktop UI Foundation](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)；Product锚点见Recovery / Diagnostics Requirements |
| Preview/Export Consumer Preflight / Adapters设计、审核或未来实施 | Program Consumer Preflight / Adapters、Program Semantic Evaluation、Sequence / Program Architecture与ADR-0004 |
| 公共API盘点或变更 | Python Package API Maps、owner `__init__.py`、详细Contract与公共导入测试 |

旧[Document Lifecycle](app/DOCUMENT_LIFECYCLE_V0_1.md)与旧[Command Routing](app/COMMAND_ROUTING_V0_1.md)只解释被替代的单document/旧Router历史路线，不是当前`ProjectSession`、Workspace lifecycle或`WorkspaceCommandRouter` authority。完整文档地图见[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。

本文只保留当前事实、关键不变量、下一门和阅读导航；修改公开行为、格式或公共导入面时，仍须同步相应Contract、测试和API Map。
