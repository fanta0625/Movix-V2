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

当前NPE-CUT只实现既有Product的一个子集，本页同步不新增Product需求，也不构成新的产品验收。直接锚点是：

| 领域 | Product / Requirements与直接相关ID |
| --- | --- |
| Workspace / Project | [Workspace / Project Requirements](product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：`WP-SC-002/006/007/008/009/018` |
| Timeline editing / history | [Timeline Editing Requirements](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：`TE-REQ-070–075`、`TE-SC-016` |
| Commands / keyboard / accessibility | [Commands / Keyboard / Accessibility Requirements](product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| Preview / Monitoring | [Preview / Monitoring Requirements](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)：`PM-REQ-005–006`、`011–022`、`059–098`及`PM-SC-034–044` |
| Export / Delivery | [Export / Delivery Requirements](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)：`EDL-REQ-028` |
| 桌面性能 | [Desktop Editor Requirements](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`PERF-001`、`PERF-003`、`OPEN-012` |
| Performance / Proxy / Cache | [Performance / Proxy / Cache Requirements](product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)：`PPC-REQ-041/042/050–053/055–058`、`PPC-SC-010/011/018`、`OPEN-012-R` |

## 2. 当前实现与owner

### 2.1 模型与持久化

- 第一代`Project`恰有一个`Sequence`；该`Sequence`通过唯一graph identity排他拥有exactly one `Timeline` graph。
- `ProgramSettings`是edit rate和`ProgramCanvas`的唯一持久owner。`Timeline`没有`edit_rate`字段、constructor参数、property或缓存。
- 当前schema、Core writer和产品存储writer均为`movix.project.v0.3`。`v0.1`/`v0.2`只作为legacy输入，并且只能通过显式`migrate_legacy_project()`迁移；没有schema selector、双writer或自动fallback。
- `movix.compiler`直接生成当前目标`Project`。

详细边界见[Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.3](formats/PROJECT_JSON_V0_3.md)、[Sequence / Program Architecture](architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)和[ADR-0004](adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)。

### 2.2 Editing与Project owner

- `movix.editing`当前公共面是18项Project统一history API。
- 每个标签的`ProjectSession`是该标签`Project`、history、saved baseline、dirty、Project revision和commit的唯一owner；editing façade不持有第二份状态。
- Timeline graph与`ProgramSettings`共享同一transaction、entry和history。Save不进入history，也不伪造Project edit。
- 旧`DocumentSession`、`TimelineEditSession`、`EditHistory`和旧app `ProjectSnapshot`产品路线已经删除；不存在compatibility adapter、双owner、schema selector、fallback或双writer。

详细边界见[Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Workspace Lifecycle / Command Delegation](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Workspace Composition Architecture](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)和[ADR-0003](adr/0003-workspace-per-tab-session-and-composition-ownership.md)。

### 2.3 Workspace与Qt产品接线

- 当前正式产品入口为`movix -> movix.ui.qt.application:main -> WorkspaceWindow`真实多标签composition。New、Open、显式legacy migration、Save和Save As均已接入。
- Application Entry / Welcome A/B/C实现已纳入已提交的 Windows Desktop changeset：package-owned `movix.ui.qt.application:main(argv)`、GUI script委托、零标签Welcome及既有Workspace生命周期接线均已进入当前代码与测试。
- A/B/C已完成实现和自动测试复审；`1941 passed`是该阶段完成复审时的历史自动基线，不是当前dirty集成态结果；Windows-only最终D已由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口，仍不等同于完整Desktop UI或Product完成。
- `DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B = Accepted` 接受；`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 已关闭当前 Windows A-D 实现门。设计固定 `movix.ui.qt.application:main(argv)` 的唯一 GUI script 边界、argv/返回码、已有 QApplication 返回3、CLOSED-before-event-loop-exit 顺序、零标签 Welcome Exit、PPC visible/operable 观察点及共享入口语义。Application Entry 不再阻塞后续聚焦 Desktop 审核；Linux兼容归入未来统一平台门。
- `MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B = Accepted` 接受，固定 Qt Widgets、唯一 Theme owner、全局先应用/延迟 sink、Inspector/Export右侧Secondary Tool Dock和响应式Workspace边界；Spectrum 2 可见 UI 与 Fluent/Windows Window Chrome 行为边界又由 `REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted` 正式收口。仅授权后续分批实施，不代表Product场景完成。
- `MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-WELCOME-RECENT-COMPACT-MENU-001A = Accepted` 接受；其 Welcome 蓝紫粉渐变是 Movix welcome-action component exception，普通可见 UI 服从 Spectrum 2。Compact Menu cutover 已由 `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted` 完成；Application Entry/Welcome Windows D 已由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口，Recent、完整桌面 UI仍未完成；Linux兼容进入未来统一平台门。
- 当前 `DOCUMENT_OPEN_RECENT` 仍是静态 23 `PRODUCT` / 6 `FEATURE_UNAVAILABLE`，禁止 provider-ready 动态 availability；Contract gate 和 cutover 前 Welcome 完全隐藏 Recent。普通 Save 不更新 Recent，QSettings identity 固定为 `Movix` / `Movix`。
- dirty Close与aggregate Exit已经接入Cancel、Discard、Save、Wait、Cancel Task和Return to Editing；terminal close与global Export lease release保持exactly-once。
- `WorkspaceCommandRouter`是唯一产品命令Router。Move/Trim在手势开始时绑定exact coordinator和runtime generation，之后不按current tab重定向。
- `ProgramSettings`和Canvas的Apply、Undo、Redo、Save、Reopen已经接入同一Project/history路径。
- Preview是每标签runtime；成功提交编辑后执行fresh refresh。Export也是每标签runtime，Workspace拥有唯一global active lease。
- Export Panel隐藏和重开保持同一任务。Save As只刷新未来Preview/Export的source context，不改写活动任务已经冻结的输入。

Preview和Export的详细状态分别见[A/V Preview Coordination](app/AV_PREVIEW_COORDINATION_V0_1.md)、[Export Plan](export/EXPORT_PLAN_V0_1.md)、[Export Backend](export/EXPORT_BACKEND_V0_1.md)和[Export Coordination](export/EXPORT_COORDINATION_V0_1.md)。

### 2.4 Program Semantic Evaluation

- `movix.program`已经实现并公开Program Semantic Evaluation v0.1；它只依赖标准库和`movix.core`，不依赖consumer、media backend、Qt或PyAV。
- `evaluate_full_program()`、`evaluate_program_at()`与`evaluate_program_range()`共享同一admission、全graph unknown/unsupported扫描、top-visible video、exact linked audio、segment/instant、dependency及capability requirement算法。
- 当前成功范围是hard-cut video、linked original audio、规范静音、gap/empty/EOS/after-EOS、Core conform/display transform与Program Canvas intent；audio-only、独立audio与`TextClip`仍返回typed unsupported，forward新Core语义返回typed unknown。
- `tests/vectors/program_semantics/v0_1/`以固定schema保存30份JSON、74个全局唯一case并覆盖`PSE-001`–`PSE-036`的完整mode矩阵；每个case继续使用显式document context并携带非空test-only `pse_ids`，fixture只包含完整Project、完整expected和明确测试控制，不是consumer实现；Program vector内Project v0.3的`assets[].uri`仅作为legacy migration输入。
- Preview/Export尚未cutover到该公共结果，consumer preflight与真实产品人工验收仍是后继门；当前不得把Program领域实现完成写成PM/EDL场景完成。
- [Program Consumer Preflight / Adapters v0.1](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)已经完成001A–001C设计与返修，并由`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`接受。共享纯`movix.preflight` package及45项公共API已经实现；app/export仍各自保留最终consumer policy/result/lifecycle。002N及002N-R1/R2已战略复审Accepted，002O及002O-R1也已战略复审Accepted。Expected Media 002G–002O现在由专用`integration/expected-media-v04`分支保存集成中checkpoint；该分支不得合并或发布，checkpoint不表示全仓绿色或Product完成。002M2已实现私有恢复事务foundation，但尚无公共产品入口。Preview/Export adapters与cutover、旧resolver cutover、Qt产品接线和storage/workspace唯一v0.4 writer仍未完成。
- [Expected Media Baseline v0.1](media/EXPECTED_MEDIA_BASELINE_V0_1.md)已由`REVIEW-DESIGN-PROGRAM-EXPECTED-MEDIA-BASELINE-CONTRACT-001C = Accepted`接受设计；`REPAIR-DESIGN-SIMPLE-PLAN-MEDIA-CONTEXT-002F1`与`REPAIR-AND-CLOSEOUT-SIMPLE-PLAN-MEDIA-CONTEXT-002F2 = Accepted`已关闭Simple Plan locator/context设计门。Expected Media 002G–002O已进入专用`integration/expected-media-v04`分支的集成中checkpoint，002O及002O-R1已战略复审Accepted：代码事实包括Core semantic target/baseline、Core v0.4 foundation、media observation/comparison及其42项根API、editing mutation、ProjectSession Asset transaction与source-context identity/revision、共享preflight package及其45项根API；002M2私有恢复事务foundation亦已实现。`ProgramSourceDependency.semantic_media_target`已经从旧URI依赖切换为Core `Asset.semantic_media_target`，local与opaque target都能作为合法Program语义依赖；30份Program vector、74个case继续使用显式document context；Simple Plan v0.1的`assets[].uri`仍是必填、非空的legacy locator输入，compiler使用显式`ProjectDocumentContext`解码；Program vector内Project v0.3的`assets[].uri`仅作为legacy migration输入。Import/Accept/Relink/Replace产品恢复入口、Preview/Export adapters与cutover、Qt接线、storage/workspace唯一v0.4 writer、全量验证、人工smoke与002T最终稳定分支集成门仍未完成；下一产品闭环必须先提供用户可达的`Accept Current Media`恢复入口，再执行Preview cutover。本批不产生新的Product验收证据，也不将`PM-REQ-073–083`、`PM-SC-027–034`、`EDL-REQ-019`、`EDL-REQ-024–033`或`EDL-SC-003–006`标为完成。
- Accepted分层边界是Core Project持久expected baseline、media当前物理observation/纯比较、editing closed change/pure prepare与每标签唯一ProjectSession原子commit；immutable source-context projection及其identity/revision也只由ProjectSession发行。当前`movix.preflight`只依赖core、program、media公共纯值与标准库，不依赖app/export/Qt/PyAV/backend；app/export尚未完成consumer adapter接线，core/program/media不反向依赖它。

详细行为见[Program Semantic Evaluation v0.1](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。

## 3. 当前公共API、schema与命令快照

公共名称以各包`__all__`为代码真相；[Python Package API Maps](PYTHON_PACKAGE_API_MAPS.md)和[App Python API Map](app/APP_PYTHON_API_V0_1.md)只做导航。

| Package / module | 当前唯一名称数 |
| --- | ---: |
| `movix.core` | 63 |
| `movix.compiler` | 2 |
| `movix.editing` | 18 |
| `movix.program` | 47 |
| `movix.preflight` | 45 |
| `movix.media` | 42 |
| `movix.export` | 91 |
| `movix.app` | 132 |
| `movix.ui` | 11 |
| `movix.ui.viewmodel` | 6 |
| `movix.ui.qt` | 21 |
| `movix.app.workspace_commands` | 31 |

当前`CommandId`与registry均为29项：23项`PRODUCT`、6项`FEATURE_UNAVAILABLE`；每标签snapshot覆盖22项，Workspace snapshot覆盖全部29项，`CommandReasonCode`为31项。计划API、私有实现和测试seam不得进入当前地图或数量。

## 4. 性能诊断与人工证据

- 当前设备诊断中，Timeline viewport paint通常约2–5 ms，active Export下p95约9 ms；它不是原先标签切换约1.5–1.8秒冻结的主因。
- 根因是同一次Qt event burst触发62次重复状态投影；私有Qt合并状态机把同turn回调合并，因果诊断结果为`62 → 1`。对应自动测试验证同turn事件只交付一次最终投影。
- 真实产品人工复测已经确认标签切换流畅。
- 已通过的针对性人工证据包括：`CAN-R1`、Timeline `R1–R7`、`PRE-R1`/`PRE-R2`、Export Panel、active-task Close/Exit、aggregate Exit及A/B exact-origin。

这些是既有实现与当前设备的针对性证据，不是本次文档同步新增的验收；`REVIEW-NPE-CUT-FINAL-001`已经确认其覆盖最终代码态。该结论不扩大Product完成范围，尤其不能把当前设备诊断冒充`OPEN-012-R`要求的正式跨设备、固定fixture、可重复性能基线。

## 5. 当前阶段与提交状态

- NPE-CUT功能性接线、详细Contract、API Map和当前上下文同步均已完成。
- 最终完整自动门已得到`1465 passed、0 skipped`；AGENTS.md单行v0.3导航修正后复核为`1464 passed、1 skipped`且pytest退出码为0，唯一skip是当前Windows账户无法创建symlink的已知`WinError 1314`环境分类，本轮没有代码或测试变化。
- `compileall`、`git diff --check`、API/schema/owner/依赖/Markdown链接及旧路线删除扫描均已通过；最终代码态人工证据也已确认覆盖。
- `AUTH-NPE-CUT-001 = Complete`、`REVIEW-NPE-CUT-FINAL-001 = Accepted`、`DOC-NPE-CUT-FINAL-STATUS-CLOSEOUT-001 = Accepted`；授权、最终战略审核和文档收口门均已关闭。
- NPE-CUT完整changeset已在本地commit `89fe8adfbe07ae825056a62a4e8efea321277319`（`project: complete native workspace cutover`）中提交完成。该提交完成后、本次文档状态同步开始前，工作树为clean。
- Program Semantic Evaluation Contract已经Accepted；`REVIEW-PROGRAM-SEMANTIC-EVALUATION-001 = Accepted`。
- `eff141f`至`54926ce`已经完成001A–001F private foundation；用户明确授权的`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`已经完成instant、dependency、capability、三个公共evaluator、精确47项包根API、`PSE-001`–`PSE-036`向量和状态文档同步。2026-08-05最终战略审核已接受该实现：`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`。
- 001G当前自动证据包括：`tests/program`为`437 passed`；两个不同`PYTHONHASHSEED`各为`437 passed`；unknown/future enum专项10项、instant/dependency/public evaluator/API专项13项、向量76项、Core media-time/link/snapshot/Project JSON定向170项均通过；完整snapshot/规范document bytes只读、47项owner identity、compileall、AST/import、JSON/schema及diff扫描均通过。
- 原始全仓Qt native crash已确认是独立测试生命周期缺陷：六个Qt测试文件过去可能临时创建并丢弃`QApplication` Python wrapper。当前`tests/ui/conftest.py`唯一session owner与per-test Qt清理边界已经修复该问题，未修改生产Qt或新增依赖；修复后的原始单进程全仓整合结果为`1901 passed, 1 skipped`、退出码0且无`0xC0000005`。唯一skip仍是当前Windows账户无法创建symlink的`WinError 1314`；PySide6测试没有因缺失跳过。2026-08-05复核结论为`REVIEW-FIX-QT-TEST-APPLICATION-LIFECYCLE-001 = Accepted`。
- Program实现不修改Core/schema或consumer；Preview/Export Consumer Preflight / Adapters与Expected Media Baseline设计均已Accepted。preflight顺序暂停已解除；Expected Media的Simple Plan context门已关闭，002N及002N-R1/R2、002O及002O-R1均已战略复审Accepted，002G–002O由专用`integration/expected-media-v04`分支checkpoint保存，明确不得合并或发布。002M2私有恢复事务foundation、共享`movix.preflight` package及45项公共API已实现，但尚无公共产品恢复入口；`ProgramSourceDependency.semantic_media_target`已交付Core `Asset.semantic_media_target`，local与opaque target均为合法Program语义依赖，30份Program vector、74个case继续使用显式document context，Program vector内Project v0.3的`assets[].uri`仅作为legacy migration输入。Preview/Export adapters与cutover、Qt接线、storage/workspace唯一v0.4 writer、全量验证、人工smoke与002T最终稳定分支集成门仍未完成，仍必须服从Accepted Contract §15顺序。
- Theme Foundation实现及返修已由`REVIEW-REPAIR-IMPL-DESKTOP-QT-THEME-FOUNDATION-001A = Accepted`接受；其自动证据为`1956 collected`、`1955 passed、1 skipped`，唯一skip是Windows symlink权限环境项，PySide6测试未跳过，`compileall`与`git diff --check`均通过。Windows `movix`人工验收已通过，本轮不保存截图；Linux兼容、200% DPI、High Contrast、正式辅助技术及Product场景仍未完成，Linux不阻塞当前Windows主门。
- Desktop UI Foundation设计状态为Accepted：`REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B = Accepted`。Desktop Window Chrome设计也已由`REVIEW-DESIGN-DESKTOP-CUSTOM-WINDOW-CHROME-001A = Accepted`接受，并正式替代Foundation中“window chrome由Qt/OS提供”的旧决定；`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`进一步固定 Spectrum 2 是唯一可见 UI 方向、Fluent/Windows 只拥有 Window Chrome 行为、Qt 是实际 adapter、Product/Contract 拥有业务语义、Movix 拥有品牌差异。当前运行时仍只允许 published/approved token；direction-only/reference-only、Light、High Contrast、typed token schema 和组件迁移均未实现；该状态只授权分批实施，不代表代码、Product场景、Linux支持或跨平台完成。
- Windows Chrome D 当前已实现行为门已关闭：`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-STATE-SNAP-004D2 = Accepted`，作为004D3最终集成的一部分接受；`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-ZOOM-SNAP-004D3 = Accepted`。本门直接Product锚点只取 Commands/Keyboard/Accessibility 的`CKA-REQ-008`、`CKA-REQ-045`；native zoom、DWM和Windows Snap没有独立PRD编号，属于Accepted Window Chrome Architecture决定。
- 当前Windows HWND在`WinIdChange`后只补`WS_THICKFRAME`并保留`WS_POPUP`、`WS_SYSMENU`与min/max box，不加入`WS_CAPTION`；失败回滚且没有geometry fallback。caption、drag surface双击、System Window Menu和fullscreen恢复统一经私有`_windows_window_state`发送`ShowWindow(hwnd, 3/9)`，非Windows/offscreen保留Qt路径；adapter不拥有第二份状态或restore geometry，Qt `WindowStateChange`继续投影可见状态。DWM为normal/restored `ROUND(2)`、maximized/fullscreen `DONOTROUND(1)`；Win+Arrow由Windows拥有，minimum size保持`1024×680`。不存在`WM_NCHITTEST`、`nativeEvent`、`WS_CAPTION`、`SetWindowPlacement`、手写geometry或第三方依赖。
- 004D3最终证据为定向`63 passed`、相关UI`201 passed`、全仓`2164 passed, 1 skipped`；唯一skip为既有`WinError 1314` symlink权限，PySide6/Qt未跳过，compileall/diff/空白/禁止项扫描通过。capability probe确认maximize后`IsZoomed=True`、`GetWindowPlacement.showCmd=3`、DWM=`1`、caption=`Restore`，restore后`IsZoomed=False`、`GetWindowPlacement.showCmd=1`、DWM=`2`、caption=`Maximize`，HWND不变且restore rect保持。用户已通过正式`movix`完成caption、双击、System Menu、Win+Arrow/Edge Snap、四边四角resize、modal、菜单与Close物理smoke。
- 本门不代表Desktop UI、Product、完整Windows平台、Linux或`CKA-SC-011`完成。系统阴影仍为Unproven；当前单显示器硬件未覆盖多显示器/混合DPI；Snap Layout maximize-hover不因Win+Arrow通过而完成；fullscreen没有正式产品入口；High Contrast、完整 NVDA/Narrator 产品场景、Chrome视觉集成和主题矩阵仍未完成。Application Entry 的 NVDA 证据仅限本批 Welcome 局部名称/角色/焦点恢复。Linux兼容由未来统一平台门负责，不阻塞当前Windows主门。Theme的唯一运行时输入仍为`tokens.json`，唯一`_QtSemanticThemeOwner`边界不变。
- 关闭重入修复已接受：`REPAIR-DESKTOP-WINDOW-CLOSE-REENTRANCY-001E = Accepted`；定向 `109 passed`、全仓 `2119 passed, 1 skipped`、PySide6/Qt `6.11.1`，唯一 skip 为 Windows `WinError 1314` symlink 权限；用户已通过 Windows 正式产品入口人工测试。
- Application Entry / Welcome A-D已完成当前 Windows 实现收口并已提交：Windows 定向 UI 为`138 passed`，全仓为`2164 passed、1 skipped`，Python `3.13.14`、PySide6/Qt `6.11.1`，唯一 skip 为既有 Windows `WinError 1314` symlink 权限。用户已通过正式 `movix` 完成 Welcome、New/Open、A/B/C 多标签、Close/Exit、Product Menu/快捷键、焦点/Tab、无 Main global toolbar、NVDA 局部名称/角色/焦点恢复及无 traceback/卡死/重复窗口人工矩阵。`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`。对应提交为`925ccd56da70a92d5484af94487eb25f6c7d77b5`、`d82b0c3f9c92e9234d8c9559847e168e88c7c395`、`41a6a7208371fe24876d6080eed07fa17c40d8be`，当前HEAD为`41a6a7208371fe24876d6080eed07fa17c40d8be`。
- 当前 Windows 实现范围可记录`NAV-001`、`NAV-002`、`WP-SC-001`、`WP-SC-002`和`CKA-REQ-015`证据；`CKA-SC-002`只覆盖实际存在的 Product Menu、既有快捷键和 Welcome 按钮，不恢复 Main global toolbar；`PPC-REQ-033`只记录 Welcome visible/operable 观察，不宣称`PPC-SC-006`或正式性能基线。Linux `136 passed、2 failed、0 skipped`继续作为未来统一兼容门输入，不重新打开当前 Windows D。
- 当前仍不得宣称`NAV-003`、`DOC-007`、`OPEN-023`、完整`CKA-SC-001`、完整无障碍、完整Desktop UI、完整Product或正式OS矩阵完成；Linux、跨平台及其余`CKA`/`PPC`场景仍未完成。Expected Media的002F1/002F2关闭Simple Plan context设计门，002G–002O已进入专用`integration/expected-media-v04`分支checkpoint，002N及002N-R1/R2、002O及002O-R1已Accepted；Program已向consumer交付Core semantic media target，`ProgramSourceDependency.semantic_media_target`支持合法local与opaque target，30份Program vector、74个case继续使用显式document context，Program vector内Project v0.3的`assets[].uri`仅作为legacy migration输入；Import/Accept/Relink/Replace产品恢复入口、Preview/Export adapters与cutover、Qt接线、storage/workspace唯一v0.4 writer、全量验证、人工smoke和002T最终稳定分支集成门仍未完成。

历史实施批次、测试数量和审核流水留在详细Contract、Architecture、阶段Plan及Git，不在本短上下文重复。

## 6. NPE-CUT以外的后续产品差距

以下是后继产品工作，不应误写成NPE-CUT失败：

- Expected Media Baseline Contract设计已Accepted；002F1/002F2已关闭Simple Plan context设计门，002G–002O已由专用`integration/expected-media-v04`分支checkpoint保存Core target/baseline、media observation/comparison公共证据、ProjectSession source-context seam、002M2私有恢复事务foundation与共享`movix.preflight` package/45项公共API，002N及002N-R1/R2、002O及002O-R1已Accepted；该checkpoint仍是集成中状态，不得合并或发布。`ProgramSourceDependency.semantic_media_target`已从旧URI依赖切换为Core semantic media target，local与opaque target均为合法Program语义依赖，30份Program vector、74个case继续使用显式document context，Program vector内Project v0.3的`assets[].uri`仅作为legacy migration输入；Import/Accept/Relink/Replace产品恢复入口、schema/storage/workspace唯一v0.4 writer、Preview/Export consumer adapters与旧resolver原子cutover尚未完成，consumer当前尚未完成对已公开`movix.program`结果的cutover消费。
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
core <- media <- export
core <- ui(pure)
core/editing/program/media/ui(pure) <- app
core/ui/app/media/export <- ui.qt
core/compiler/app/export/ui.qt <- movix.ui.qt.application:main composition root
```

`movix.editing`和当前`movix.program`都只依赖core和标准库；`movix.app`不得直接依赖PyAV/PySide6；Qt/PyAV对象不得进入Core、Project JSON或editing history。当前`movix.preflight`已实现并固定依赖`core + program + media公共纯值 + 标准库`；app/export未来consumer adapter可依赖其公共纯API，但尚未完成接线；core/program/media不得反向依赖preflight，preflight不得依赖app/export/Qt/PyAV/backend。

| 任务 | 优先读取 |
| --- | --- |
| Product目标或验收 | 对应`docs/product/`需求文档及明确ID |
| Core model / Project JSON / Compiler | Sequence / Program Model、Project JSON v0.3、Core v0.1/v0.2中仍有效的graph/media/time Contract与API Map |
| Project editing / history | Project-level Unified History |
| Workspace / ProjectSession / command / Qt composition | Workspace Lifecycle、Workspace Architecture与ADR-0003 |
| Preview | A/V Preview Coordination |
| Export | Export Plan、Backend与Coordination |
| Preview/Export Consumer Preflight / Adapters设计、审核或未来实施 | Program Consumer Preflight / Adapters、Program Semantic Evaluation、Sequence / Program Architecture与ADR-0004 |
| 公共API盘点或变更 | Python Package API Maps、owner `__init__.py`、详细Contract与公共导入测试 |

旧[Document Lifecycle](app/DOCUMENT_LIFECYCLE_V0_1.md)与旧[Command Routing](app/COMMAND_ROUTING_V0_1.md)只解释被替代的单document/旧Router历史路线，不是当前`ProjectSession`、Workspace lifecycle或`WorkspaceCommandRouter` authority。完整文档地图见[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。

本文只保留当前事实、关键不变量、下一门和阅读导航；修改公开行为、格式或公共导入面时，仍须同步相应Contract、测试和API Map。
