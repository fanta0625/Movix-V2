# Movix v2 项目上下文

本文是Movix v2的新任务短上下文入口。开始任务时先读本文，再通过[文档索引](DOCUMENTATION_INDEX.md)定向读取相关Product、Architecture、ADR、Contract、代码和测试；不要通读全部docs。

## 1. 产品与长期真相

Movix是**desktop-first、not desktop-only的AI-first专业非线性视频编辑器**。AI与手动编辑都是第一等入口，必须作用于同一份可审计、可继续编辑的Core Project；目标不是只生成不可审计的最终视频。

长期原则：

- Core是工程内容真相；UI、ViewModel、QGraphicsItem、preview/export runtime都不是工程数据源。
- Compiler只生成合法Core Project。
- Project JSON是持久化格式，不保存editing history、UI状态、播放状态或任务状态。
- 平台无关的Core、editing、media time和export plan不依赖Qt。
- Product决定用户需要什么；Architecture/ADR决定owner和依赖；Contract与契约测试固定行为；代码与测试反映当前运行事实。

第一代P0/P1详细产品需求已经收口。R1a–R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics均已通过战略审核；需求完成不表示功能已经实现。Interchange / Extensibility仍是未来P2可评审稿，`OPEN-041`是唯一待决稳定决定。产品负责人当前不要求正式对外发布，Release / Platform、Cloud、Collaboration与Mobile继续延期。

产品入口：

- [产品定位](product/MOVIX_V2_PRODUCT.md)
- [桌面编辑器总需求](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)
- 各领域Product / Requirements见[文档索引](DOCUMENTATION_INDEX.md#2-product--requirements)

## 2. 当前实现事实

v0.1–v0.11已经完成；v0.12只完成了大量平台无关和私有foundation，真实Product composition、完整桌面窗口闭环与v0.12整体仍未完成。

当前主要能力：

- `movix.core`：Core v0.2 Project/Timeline/Track/Clip/Stream/link、精确时间、单Clip及linked A/V原子编辑、媒体时间解析、v0.2 writer与v0.1/v0.2 reader。
- `movix.compiler`：Simple Plan JSON编译为合法Core Project。
- `movix.editing`：当前公开的legacy `TimelineEditSession`、线性`EditHistory`及move/trim/delete/split undo/redo；另有未公开的Sequence/Program、Project统一history及NPE-I1原生Project typed editing façade foundation。
- `movix.media`：optional PyAV probe/import、严格stream binding、audio sample/time纯映射与同步decode边界。
- `movix.export`：ExportPlan、profile/capability、PyAV backend、source revision与单active job coordinator。
- `movix.app`：单活动`DocumentSession`、公开v0.2 Project storage/snapshot、preview coordination、command-state与28条Command Router route；另有等待审核、产品不可达的private v0.3 prepared-publication真实文件I/O/fake foundation，当前产品仍是旧单工程运行事实。
- `movix.ui`：纯intent/ViewModel与Qt Timeline、preview、audio、export adapter；Product Shell、theme、Menu/Toolbar、Canvas/Export Panel等仍有私有foundation未接真实composition。
- `examples/timeline_viewer.py`：当前可运行composition示例，不代表目标Workspace/per-tab产品架构已经完成。

当前HEAD已有全量自动测试通过记录；精确passed/skipped数量只属于对应提交和审核批次的历史证据，不作为永久Contract或在本文滚动维护的当前计数。新任务仍须按风险重新运行相关测试。

## 3. 当前公共API与格式

公共名称以各包`__all__`为代码真相，[Python Package API Maps](PYTHON_PACKAGE_API_MAPS.md)只做当前导航：

| Package | 当前唯一名称数 |
| --- | ---: |
| `movix.core` | 40 |
| `movix.compiler` | 2 |
| `movix.editing` | 21 |
| `movix.media` | 24 |
| `movix.export` | 91 |
| `movix.app` | 105 |
| `movix.ui` | 11 |
| `movix.ui.viewmodel` | 6 |
| `movix.ui.qt` | 20 |

计划API、owner-module私有foundation和测试seam不得进入当前地图或数量。`movix.app`详细能力族见[App Python API Map](app/APP_PYTHON_API_V0_1.md)。

当前writer只输出`movix.project.v0.2`，reader接受v0.1/v0.2。Project JSON v0.2尚不保存目标`Sequence`/`ProgramSettings`，当前公开Core `Project`也尚未原生包含完整目标模型；因此当前`ProjectSnapshot`不能冒充未来完整saved baseline。修改格式先读[Project JSON v0.2](formats/PROJECT_JSON_V0_2.md)，legacy迁移再回看v0.1。

`AUTH-PJM-D1-001`已形成[Project JSON v0.3与Legacy Migration Contract](formats/PROJECT_JSON_V0_3.md)。`REVIEW-PJM-D1-001`至`REVIEW-PJM-D1-004`均裁决为**Changes Required**；返修把单Sequence/单graph、ProgramSettings和legacy迁移政策同步回Product真实来源后，设计已由`REVIEW-PJM-D1-005`接受。`AUTH-PJM-I1-001`现已由`REVIEW-PJM-I1-002`接受，完成private target Project、无rate Timeline/Editor、v0.3 reader/writer、显式legacy migration与Core semantic snapshot foundation；当前writer、reader、公开Project/Timeline/TimelineEditor和app/editing snapshot产品事实仍完全不变。

`AUTH-PS-D1-001`现已在[Workspace Lifecycle / Command Delegation §12.5](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#125-projectsession-lifecycle边界auth-ps-d1-001)形成ProjectSession / Workspace lifecycle边界设计，并已由`REVIEW-PS-D1-003`接受。`AUTH-PS-I1-001`已按该设计完成private `movix.app.project_session` owner、target Project/Core snapshot装配、stable editing façade、统一commit gate及纯内存Save/Close seam，并由`REVIEW-PS-I1-002`接受。`AUTH-NPE-P1-001`进一步完成未导出、未注册的test-only private caller composition：exact tab/session bundle、Router、command-state、provider、timeline coordinator、内存publication seam以及产品不可达的Qt-side adapter/harness协作都只委托该唯一ProjectSession及其stable editing façade。`REVIEW-NPE-P1-001`因初版缺少Accepted Qt adapter协作证据裁决为**Changes Required**；补齐该唯一阻塞后，`AUTH-NPE-P1-001`已由`REVIEW-NPE-P1-002`接受。它们仍不是公共API、Workspace实现或产品能力。

`AUTH-NPS-I1-001`现已在`movix.app.project_storage`实现private v0.3 prepared-publication storage foundation。`REVIEW-NPS-I1-001`发现两个数据安全阻塞并裁决**Changes Required**：atomic helper已完成replace后报错会被误报`NOT_PUBLISHED`，以及prepublication检查与普通replace之间的竞态会无审计覆盖竞争者。返修把atomic调用后结果改为fresh identity + exact bytes + displaced-object审计，并以Windows backup replace/Linux exchange保留被替换对象；无法证明未发布、已发布或竞争者关联时统一进入`OUTCOME_UNKNOWN`。identity seam也删除`normcase`/leaf `lstat`猜测，改为解析最终publication目标并查询实际目录大小写规则，无法可靠查询时typed拒绝。两项阻塞现已由`REVIEW-NPS-I1-002`接受；该foundation仍未接ProjectSession、Workspace、Router、bootstrap、composition、Qt或example，也未替换公开v0.2 storage。

## 4. 已接受目标架构与当前差距

### Workspace / per-tab owner

路线B已经接受：应用级Workspace拥有标签集合、顺序、current tab、canonical path registry、聚合Exit与全局资源仲裁；每个标签拥有独立Project Session、Project Runtime和可重建Qt View。当前单活动`DocumentSession`/current-only composition仍是代码事实，但不是目标上限。

真实来源：

- [Workspace Composition Architecture](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)
- [ADR-0003](adr/0003-workspace-per-tab-session-and-composition-ownership.md)
- [Workspace Lifecycle / Command Delegation](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)

### Sequence / Program / unified history

目标边界已经接受：`Sequence`排他1:1拥有exactly one Timeline graph；Timeline graph继续拥有Track、Clip、link、trim、placement等节目内容；`ProgramSettings`属于Sequence；Project是完整工程持久真相；每标签`ProjectSession`是唯一published state/commit owner。

M1–M3与H1–H3私有foundation已经分别通过战略审核，但都不是公共API、真实持久化或用户产品能力。`AUTH-H4-001`在无提交状态撤回，不得恢复Timeline compatibility adapter路线。

`DEC-PROJECT-EDIT-001`（白话：直接建设并切换到原生Project编辑入口，不维护旧Timeline兼容路线）已经生效。`AUTH-NPE-D1-001`设计由`REVIEW-NPE-D1-002`接受：

- `movix.app.project_session.ProjectSession`是每标签唯一owner。
- `ProjectEditSession`是无独立状态、无公开constructor、只能经`ProjectSession.editing`取得的Protocol façade。
- graph与ProgramSettings共享一次execute/commit/history。
- Save不进入history、不推进Project revision，只更新baseline/path/session projection并替换state identity。
- 最终NPE-CUT必须同批公开新API、迁移全部调用方并删除旧Timeline editing；不允许兼容层、fallback、feature flag或双owner。

详细边界：

- [Sequence / Program Architecture](architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)
- [ADR-0004](adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)
- [Sequence / Program Model](core/SEQUENCE_PROGRAM_MODEL_V0_1.md)
- [Project-level Unified History](editing/PROJECT_UNIFIED_HISTORY_V0_1.md)

## 5. 当前下一战略门

`AUTH-NPS-I1-001`已由`REVIEW-NPS-I1-002`接受并可收口。`REVIEW-NPS-I1-001 = Changes Required`指出的两项阻塞已经关闭：发布调用开始后不再凭异常类型声称未发布，replace竞态通过保留并审计displaced object关闭；缺少可靠证据一律保守返回`OUTCOME_UNKNOWN`。白话结果是：现在已有一条产品不可达但会执行真实文件I/O的v0.3 prepare/publish基础路径；它只在证据充分时区分“确定未发布”与“已经发布”，否则隔离为“结果未知”。直接相关Product/PRD为`DOC-003`、`WP-SC-007`、`DOC-002/008`与`WP-SC-006`。本批仍不完成用户可见Save/Save As、Workspace path registry、Open/legacy orchestration或v0.3产品切换；后继战略门仍需独立授权。

审核前公共事实保持不变：`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项；`PROJECT_JSON_SCHEMA`与公开writer仍为`movix.project.v0.2`。NPS-I1没有package导出、API Map、bootstrap/composition/example引用，也没有v0.2/v0.3 selector、feature flag、fallback或双writer产品路线。

`AUTH-NPE-P1-001`已完成`REVIEW-NPE-P1-001`唯一阻塞返修，并由`REVIEW-NPE-P1-002`接受。白话结果是：测试现在能显式装配A/B两个exact tab/session，让private Router、command-state、provider、bundle、timeline coordinator、纯内存Save/Close adapter和test-only Qt-side adapter只通过各自唯一ProjectSession与stable editing façade工作；Qt侧捕获A的explicit tab/session调用后切换模拟current到B仍只操作A，过期A correlation返回typed `SESSION_STALE`且不重定向B，typed edit/lifecycle result及transaction/operation correlation保持。move/trim/delete/split/ProgramSettings、undo/redo、同事务graph+settings、Save admission stale及terminal旧façade隔离也继续有聚焦测试。直接相关PRD仍为`WP-SC-002/006/007/008/009/018`、`TE-REQ-070–075`与`TE-SC-016`。

NPE-P1批没有实现真实Workspace、磁盘storage或Router/bootstrap/composition/QMainWindow/menu/toolbar/shortcut/example产品接线；后继NPS-I1只补齐产品不可达磁盘storage foundation，test-only Qt-side adapter/harness仍未进入`movix.ui.qt`或任何产品入口。两批都没有公开新API、修改schema/writer或删除legacy产品路线。NPE-CUT仍须独立授权并一次完成公共切换与旧路线删除，不能把这些private模块注册成提前启用的新路线。

`AUTH-NPE-I1-001`已由`REVIEW-NPE-I1-004`接受。接受基线为`ace415e`，其中NPE私有实现主体由`2f46772`引入；它只包括owner-module-only DTO/enum/Protocol、无独立状态的bound façade、typed intent到H2 transaction的私有映射，以及纯Python测试。该接受不表示以下事项完成或获得授权：

- 修改任何package `__init__.py`、`__all__`、API地图或当前数量；
- 接入DocumentSession、Router、bootstrap、composition、Qt、example或真实产品路径；
- 修改Project JSON、storage或实现真实Save/Open；
- 删除或改造当前`TimelineEditSession`；
- 建立新旧路线选择器、fallback或产品可达第二路线。

当前公共API仍为`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项；Project JSON writer仍为v0.2且不保存Sequence/ProgramSettings。NPE-I1未公开、未接app/DocumentSession/Router/Qt/example、未修改真实Save/Open，也未删除或包装legacy Timeline editing。

`AUTH-PJM-I1-001`已由`REVIEW-PJM-I1-002`接受。此前`REVIEW-PJM-I1-001`指出无效目标Project保存时不得先改变已有目标文件；已接受返修让v0.3 writer在打开路径前完成Project校验和完整payload序列化，并以旧文件bytes不变的回归测试覆盖。其余实现仍只位于`movix.core` private owner module及定向纯Core测试：目标Project恰有一个Sequence和一个排他graph，`_TargetTimeline`没有rate入口，`_TargetTimelineEditor`每次从exact Project的ProgramSettings读取rate；v0.3 reader、零/单/多Timeline legacy矩阵、typed错误和完整semantic snapshot均已有实现证据。M1允许额外graph的过期断言已收紧为exactly one graph。

该完成仍不是公共或产品切换：公开Project仍是plural timelines/main selector与Timeline edit-rate形状，当前schema/writer仍为v0.2，app当前公开`ProjectSnapshot`仍服务legacy产品路径。PS-I1已删除editing第二snapshot算法并让private history/session直接消费Core唯一v0.3 snapshot；NPE-P1只增加测试显式装配的新调用方整链，未接任何产品入口。最终必须由NPE-CUT同批替换公共Project/schema/writer/Compiler/app、删除旧产品路线与过期断言，不得建立selector、fallback或长期双路线。NPE-CUT、Program Semantic Evaluation及consumer/runtime迁移均未授权。

## 6. 依赖与数据结构导航

核心依赖方向：

```text
core <- compiler
core <- editing
core <- media <- export
core <- ui(pure)
core/editing/media/ui(pure) <- app
core/ui/app/media/export <- ui.qt
core/compiler/app/export/ui.qt <- examples composition root
```

`movix.editing`只依赖core和标准库；`movix.app`不得直接依赖PyAV/PySide6；Qt/PyAV对象不得进入Core、Project JSON或editing history。

不要建立全局`DATA_STRUCTURES`/`MODELS`大全。Project/Timeline/Time、Sequence/ProgramSettings、Project JSON、editing history、media probe/audio、Document/Command、Workspace与Export数据结构分别由各领域Contract拥有；按owner查找入口见[文档索引的数据结构Contract导航](DOCUMENTATION_INDEX.md#4-数据结构与状态模型导航)。

## 7. 按任务读取

| 任务 | 优先读取 |
| --- | --- |
| Product目标或验收 | 对应`docs/product/`需求文档 |
| Core/Timeline/API | `core/TIMELINE_CORE_V0_2.md`、`core/TIMELINE_CORE_PYTHON_API_V0_2.md`、API地图 |
| Project JSON | `formats/PROJECT_JSON_V0_2.md` |
| Sequence/Program或原生Project editing | Sequence Architecture、ADR-0004、Model与Unified History Contract |
| Workspace/ProjectSession | Workspace Architecture、ADR-0003、Workspace Lifecycle Contract |
| Document/Router/command-state | `app/DOCUMENT_LIFECYCLE_V0_1.md`、`app/COMMAND_ROUTING_V0_1.md` |
| media/audio | `media/MEDIA_PROBE_IMPORT_V0_1.md`、`media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md` |
| preview | `app/AV_PREVIEW_COORDINATION_V0_1.md` |
| export | `export/EXPORT_PLAN_V0_1.md`、`EXPORT_BACKEND_V0_1.md`、`EXPORT_COORDINATION_V0_1.md` |
| UI/Qt/composition | 对应v0.7–v0.12阶段文档及app Contract；真实产品接线必须安排人工smoke |
| 公共API盘点或变更 | `PYTHON_PACKAGE_API_MAPS.md`、owner `__init__.py`、详细Contract与公共导入测试 |

完整文档地图与历史阶段记录见[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。

## 8. 常用验证与维护规则

```powershell
python -m pytest
python -m pytest tests\core tests\editing
python -m pytest tests\media
python -m pytest tests\export
python -m pytest tests\app
python -m pytest tests\ui
python examples\timeline_viewer.py
```

- 本文只保留当前事实、关键不变量、下一门和阅读导航；历史证据留在详细Contract、阶段文档和Git。
- 修改公开行为或格式时同步详细Contract和测试；修改公共导入面时同步API地图。
- README只在产品阶段完成或用户明确要求时集中校准，不随内部foundation滚动更新。
- UI/Qt真实产品路径变更必须在自动测试后进行人工smoke；纯私有且产品不可达的Qt foundation按AGENTS规则延期人工验收。
