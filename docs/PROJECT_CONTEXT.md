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

- 当前产品入口是真实多标签`WorkspaceWindow` composition。New、Open、显式legacy migration、Save和Save As均已接入。
- 当前可运行启动器仍只有`examples/timeline_viewer.py`；package尚未拥有Application Launcher / Entry。`WorkspaceWindow`在零标签时仅显示空`QTabWidget`，尚未实现真实Welcome及其New/Open入口，因此`NAV-001`、`NAV-002`与`WP-SC-001`仍是明确产品缺口。
- `DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md` 已由 `REVIEW-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B = Accepted` 接受；设计固定 `movix.ui.qt.application:main(argv)` 的唯一 GUI script 边界、argv/返回码、已有 QApplication 返回3、CLOSED-before-event-loop-exit 顺序、零标签 Welcome Exit、PPC visible/operable 观察点及 Windows/Linux 共同语义。Application Entry、GUI script、Welcome、Product状态仍未实现或改变。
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
- `tests/vectors/program_semantics/v0_1/`以固定schema保存30份JSON、74个全局唯一case并覆盖`PSE-001`–`PSE-036`的完整mode矩阵；每个case携带非空test-only `pse_ids`，fixture只包含完整Project、完整expected和明确测试控制，不是consumer实现。
- Preview/Export尚未cutover到该公共结果，consumer preflight与真实产品人工验收仍是后继门；当前不得把Program领域实现完成写成PM/EDL场景完成。
- [Program Consumer Preflight / Adapters v0.1](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)已经完成001A–001C设计与返修，并由`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`接受。未来纯`movix.preflight`拥有共享evidence词汇、共同纯子判定和common comparator；app/export各自保留最终consumer policy/result/lifecycle。该package、baseline/schema、preflight、公共API、旧resolver cutover和产品接线均尚未实现。
- Accepted分层边界是Core Project持久expected baseline、media当前物理observation/纯比较、editing closed change/pure prepare与每标签唯一ProjectSession原子commit；immutable source-context projection及其identity/revision也只由ProjectSession发行。`movix.preflight`未来只依赖core、program、media公共纯值与标准库，不依赖app/export/Qt/PyAV/backend；core/program/media不反向依赖它。

详细行为见[Program Semantic Evaluation v0.1](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。

## 3. 当前公共API、schema与命令快照

公共名称以各包`__all__`为代码真相；[Python Package API Maps](PYTHON_PACKAGE_API_MAPS.md)和[App Python API Map](app/APP_PYTHON_API_V0_1.md)只做导航。

| Package / module | 当前唯一名称数 |
| --- | ---: |
| `movix.core` | 54 |
| `movix.compiler` | 2 |
| `movix.editing` | 18 |
| `movix.program` | 47 |
| `movix.media` | 24 |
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
- Program实现不修改Core/schema或consumer；Preview/Export Consumer Preflight / Adapters设计已经Accepted，但preflight实施继续暂停。当前下一全局战略门唯一为`IMPL-DESKTOP-APPLICATION-ENTRY-WELCOME-001A`；未来恢复preflight仍必须服从其Accepted Contract §15顺序。baseline/schema、consumer preflight实现、旧resolver原子cutover、Preview/Export产品接线、Application Entry / Welcome和真实产品人工验收仍未完成。
- Application Entry / Welcome设计状态已Accepted，后继实施门为`IMPL-DESKTOP-APPLICATION-ENTRY-WELCOME-001A`；实现尚未开始，Product完成状态和既有测试基线不变，Linux真实窗口验证仍是最终D批延期项，preflight实施仍暂停。

历史实施批次、测试数量和审核流水留在详细Contract、Architecture、阶段Plan及Git，不在本短上下文重复。

## 6. NPE-CUT以外的后续产品差距

以下是后继产品工作，不应误写成NPE-CUT失败：

- media expected baseline/schema、Preview/Export consumer preflight与旧resolver原子cutover尚未完成；consumer当前尚未消费已公开的`movix.program`结果。
- package-owned Application Launcher / Entry与零标签真实Welcome尚未实现；当前example启动器和空`QTabWidget`不能算`NAV-001`、`NAV-002`或`WP-SC-001`完成。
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
core/compiler/app/export/ui.qt <- examples composition root
```

`movix.editing`和当前`movix.program`都只依赖core和标准库；`movix.app`不得直接依赖PyAV/PySide6；Qt/PyAV对象不得进入Core、Project JSON或editing history。已接受但尚未实现的未来边固定为`preflight -> core + program + media公共纯值 + 标准库`、`app/export -> preflight公共纯API`；core/program/media不得反向依赖preflight，preflight不得依赖app/export/Qt/PyAV/backend。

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
