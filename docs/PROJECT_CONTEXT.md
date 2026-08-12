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

- 正式产品入口仍为`movix -> movix.ui.qt.application:main -> WorkspaceWindow`真实多标签composition；001C2已将app storage/Open迁移到v0.4-only，001C3已将Qt Preview和Export切到Workspace唯一owner的batch admission，并删除Qt中的Accept/legacy/opaque及旧single-work调用；本批删除轻量Media Panel与独立Recheck产品路径。`MediaObservationBatchPlan`与`build_media_observation_batch_plan`现由`movix.app.media_observation_planning`拥有并从`movix.app`根入口公开，保持纯planning、零媒体I/O和零Project mutation。正式Import/Replace/Relink、完整Media Panel和Source Monitor入口仍未接线，后续片段必须只接v0.4，不得恢复兼容层。
- Application Entry / Welcome A/B/C实现已纳入已提交的 Windows Desktop changeset：package-owned `movix.ui.qt.application:main(argv)`、GUI script委托、零标签Welcome及既有Workspace生命周期接线均已进入当前代码与测试。
- A/B/C已完成实现和自动测试复审；`1941 passed`是该阶段完成复审时的历史自动基线，不是当前dirty集成态结果；Windows-only最终D已由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口，仍不等同于完整Desktop UI或Product完成。
- `DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B = Accepted` 接受；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 已关闭当前 Windows A-D 实现门。设计固定 `movix.ui.qt.application:main(argv)` 的唯一 GUI script 边界、argv/返回码、已有 QApplication 返回3、CLOSED-before-event-loop-exit 顺序、零标签 Welcome Exit、PPC visible/operable 观察点及共享入口语义。Application Entry 不再阻塞后续聚焦 Desktop 审核；Linux兼容归入未来统一平台门。
- `MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B = Accepted` 接受，固定 Qt Widgets、唯一 Theme owner、全局先应用/延迟 sink、Inspector/Export右侧Secondary Tool Dock和响应式Workspace边界；Spectrum 2 可见 UI 与 Fluent/Windows Window Chrome 行为边界又由 `REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted` 正式收口。仅授权后续分批实施，不代表Product场景完成。
- `MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-WELCOME-RECENT-COMPACT-MENU-001A = Accepted` 接受；其 Welcome 蓝紫粉渐变是 Movix welcome-action component exception，普通可见 UI 服从 Spectrum 2。Compact Menu cutover 已由 `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted` 完成；Application Entry/Welcome Windows D 已由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口，Recent、完整桌面 UI仍未完成；Linux兼容进入未来统一平台门。
- 当前 `DOCUMENT_OPEN_RECENT` 仍是静态 23 `PRODUCT` / 6 `FEATURE_UNAVAILABLE`，禁止 provider-ready 动态 availability；Contract gate 和 cutover 前 Welcome 完全隐藏 Recent。普通 Save 不更新 Recent，QSettings identity 固定为 `Movix` / `Movix`。
- dirty Close与aggregate Exit已经接入Cancel、Discard、Save、Wait、Cancel Task和Return to Editing；terminal close与global Export lease release保持exactly-once。
- `WorkspaceCommandRouter`是唯一产品命令Router。Move/Trim在手势开始时绑定exact coordinator和runtime generation，之后不按current tab重定向。
- `ProgramSettings`和Canvas的Apply、Undo、Redo、Save、Reopen已经接入同一Project/history路径。Program Settings局部布局闭环已提交为`63e2cee`，只记录该局部布局可用性，不宣称完整`CKA-SC-010`、Linux、DPI、High Contrast或无障碍完成。
- 001C2已删除app layer的`ACCEPT_CURRENT_MEDIA`、acceptance coordinator/事务/continuation和legacy/opaque路线；本批又删除了轻量Media Panel、独立Recheck及其Qt runtime/command投影，不存在Opaque或隐藏兼容分支。`movix.media.MediaObservationOwner`是唯一observation owner，001B返修已让shared及纯Preview/Export adapter只消费保留owner provenance的冻结delivery；001C3已将Preview、Export和`product_shell`切到final READY/FAILED batch delivery，不恢复兼容层。
- Preview是每标签runtime，只消费Program Semantic Evaluation与realtime preflight READY；媒体或capability blocked不创建decoder/runtime I/O。成功提交编辑后执行fresh refresh。
- Export也是每标签runtime，只消费同一Program结果与offline/delivery preflight READY；blocked在plan/backend I/O前结束，Workspace拥有唯一global active lease。
- Export Panel隐藏和重开保持同一任务。Save As只刷新未来Preview/Export的source context，不改写活动任务已经冻结的输入。

Preview和Export的详细状态分别见[A/V Preview Coordination](app/AV_PREVIEW_COORDINATION_V0_1.md)、[Export Plan](export/EXPORT_PLAN_V0_1.md)、[Export Backend](export/EXPORT_BACKEND_V0_1.md)和[Export Coordination](export/EXPORT_COORDINATION_V0_1.md)。

### 2.4 Program Semantic Evaluation

- `movix.program`已经实现并公开Program Semantic Evaluation v0.1；它只依赖标准库和`movix.core`，不依赖consumer、media backend、Qt或PyAV。
- `evaluate_full_program()`、`evaluate_program_at()`与`evaluate_program_range()`共享同一admission、全graph unknown/unsupported扫描、top-visible video、exact linked audio、segment/instant、dependency及capability requirement算法。
- 当前成功范围是hard-cut video、linked original audio、规范静音、gap/empty/EOS/after-EOS、Core conform/display transform与Program Canvas intent；audio-only、独立audio与`TextClip`仍返回typed unsupported，forward新Core语义返回typed unknown。
- `tests/vectors/program_semantics/v0_1/`以固定schema保存30份JSON、74个全局唯一case并覆盖`PSE-001`–`PSE-036`的完整mode矩阵；每个case继续使用显式document context并携带非空test-only `pse_ids`，fixture只包含完整v0.4 Project、完整expected和明确测试控制，不是consumer实现，也不经过legacy migration。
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

当前`CommandId`与registry均为28项：22项`PRODUCT`、6项`FEATURE_UNAVAILABLE`，已删除`ACCEPT_CURRENT_MEDIA`和轻量Media Panel command/effect；`CommandReasonCode`为31项。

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
- `eff141f`至`54926ce`已经完成001A–001F private foundation；用户明确授权的`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`已经完成instant、dependency、capability、三个公共evaluator、精确47项包根API、`PSE-001`–`PSE-036`向量和状态文档同步。2026-08-05最终战略审核已接受该实现：`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`。
- 001G当前自动证据包括：`tests/program`为`437 passed`；两个不同`PYTHONHASHSEED`各为`437 passed`；unknown/future enum专项10项、instant/dependency/public evaluator/API专项13项、向量76项、Core media-time/link/snapshot/Project JSON定向170项均通过；完整snapshot/规范document bytes只读、47项owner identity、compileall、AST/import、JSON/schema及diff扫描均通过。
- 原始全仓Qt native crash已确认是独立测试生命周期缺陷：六个Qt测试文件过去可能临时创建并丢弃`QApplication` Python wrapper。当前`tests/ui/conftest.py`唯一session owner与per-test Qt清理边界已经修复该问题，未修改生产Qt或新增依赖；修复后的原始单进程全仓整合结果为`1901 passed, 1 skipped`、退出码0且无`0xC0000005`。唯一skip仍是当前Windows账户无法创建symlink的`WinError 1314`；PySide6测试没有因缺失跳过。2026-08-05复核结论为`REVIEW-FIX-QT-TEST-APPLICATION-LIFECYCLE-001 = Accepted`。
- `REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。001A已完成Core/Project JSON/Simple Plan唯一v0.4格式片段；`IMPL-V04-ONLY-MEDIA-CUTOVER-001B-MEDIA-PREFLIGHT`已完成media/program/shared preflight五态与最终命名、Program v0.4 vectors及Export直接adapter；001C3完成Qt Preview/Export batch-only consumer接线；本批删除轻量Media Panel/Recheck command/effect/runtime；001C4删除未消费的Import/Replace/Relink私有mutation/history foundation；001D1完成当前Project artifact重建及migration-free机械守卫。observation-correlation返修后的聚焦三域为`686 passed`，其中新增26项provenance/exact target/scope专项；后续001C3专项与`tests/ui`已通过。本批完整自动门及正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`；不得扩写为完整Media Product完成。
- `REPAIR-CLOSEOUT-V04-ONLY-MEDIA-CUTOVER-001D3-REMOVE-PREMATURE-MEDIA-PANEL-001`自动证据：`python -m pytest -q --tb=line`为`2362 passed、1 skipped、0 failed`，退出码`0`；PySide6/Qt测试实际执行，唯一skip为Windows symlink权限`WinError 1314`；pytest退出时的`WinError 5`临时目录清理提示不是测试失败。`python -m compileall -q src tests examples`、公共导入与`__all__`/API Map、删除路线扫描、owner/依赖核对及`git diff --check`均通过；cached diff为空。
- `CLOSEOUT-V04-ONLY-MEDIA-CUTOVER-001D4-FINAL-ACCEPTANCE-AND-COMMIT-MANIFEST-001`正式人工证据：用户通过正式`movix`入口及`movix "E:\Movix-NPE-Smoke-001\projects\B\B-relative.movix"`复验通过；菜单无Media，Open、Preview、Export、多标签、Close、Exit均正常且无异常。v0.4-only Media cutover = `Accepted`；不得扩写为完整Media Product完成。
- `DOC-PRE-RELEASE-BREAKING-CUTOVER-POLICY-001 = Accepted`：首次正式发布前schema编号、fixture、example和smoke默认没有兼容义务；技术路线变化可在受影响能力内原子破坏性cutover，并必须删除旧owner、reader、writer、migration、fallback、兼容字段和旧测试oracle。当前v0.1–v0.3 Project兼容决定进入待supersede状态；无直接Product需求ID，本政策只影响Expected Media及`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`、`MA-SC-042`–`MA-SC-050`的后续Admission设计。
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
- 当前平台顺序已收口为 Windows 主门、Linux 未来统一兼容门：当前 Windows D 已关闭；Linux offscreen/WSLg/X11/Wayland/发行版证据在未来统一门执行前，不得宣称 Linux 支持或跨平台完成，也不重新打开当前 Windows D。该顺序不改变 Core、editing、program、media 与 `movix.app` 的平台无关边界。
- 未来 Linux 统一兼容门已登记当前输入：Debian 13.1/WSL2、PySide6/Qt 6.11.1；指定 offscreen 矩阵 `136 passed、2 failed、0 skipped`，两项均为 Program Settings 跨字体布局（label文本77px、控件76px），Application Entry自身无已证实Linux语义失败，WSLg真实窗口因停止线未运行，PyAV下载超时不是该失败根因。该记录不授权Linux实施或支持声明。
- audio-only、`TextClip`和contentless trailing gap等Program Contract明确差距没有因设计接受而完成。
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
| Core model / Project JSON / Compiler | Sequence / Program Model、Project JSON v0.4、历史v0.1-v0.3格式、Core v0.1/v0.2中仍有效的graph/media/time Contract与API Map；reset实现后不得读取legacy |
| Project editing / history | Project-level Unified History |
| Workspace / ProjectSession / command / Qt composition | Workspace Lifecycle、Workspace Architecture与ADR-0003 |
| Preview | A/V Preview Coordination |
| Export | Export Plan、Backend与Coordination |
| Preview/Export Consumer Preflight / Adapters设计、审核或未来实施 | Program Consumer Preflight / Adapters、Program Semantic Evaluation、Sequence / Program Architecture与ADR-0004 |
| 公共API盘点或变更 | Python Package API Maps、owner `__init__.py`、详细Contract与公共导入测试 |

旧[Document Lifecycle](app/DOCUMENT_LIFECYCLE_V0_1.md)与旧[Command Routing](app/COMMAND_ROUTING_V0_1.md)只解释被替代的单document/旧Router历史路线，不是当前`ProjectSession`、Workspace lifecycle或`WorkspaceCommandRouter` authority。完整文档地图见[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。

本文只保留当前事实、关键不变量、下一门和阅读导航；修改公开行为、格式或公共导入面时，仍须同步相应Contract、测试和API Map。
