# Movix Workspace Lifecycle / Command Delegation v0.1 目标契约

> 2026-10-18 当前音频增量：`EDIT_SET_AUDIO_MIX` / `SetAudioMixCommandPayload` 是 current-tab、local、无 continuation 的正式 project-edit 命令；payload 冻结 `ProjectEditVersion`、明确 Track 身份/电平与可选 Element 身份/mix；Router 将值转换为 Element mix/Track level operations，复用统一事务和 stale 零副作用。正式入口为 Settings 的 Audio mix 面板，详见 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md)。

## 1. 文档状态、范围与真实来源

- 契约版本：`movix.workspace_lifecycle_command_delegation.v0.1`。
- 状态：**已接受；2026-07-27 经战略总对话复审。**
- Media Admission reset：既有设计为`Accepted`；001C2已删除app layer的Accept Current Media与legacy Open，001C3完成Preview/Export的唯一owner batch-only接线；轻量Media Panel与独立Recheck路线已由后续正式Media Panel observation、Recheck、Strict Relink、Strict Replace与Strict Stream Reselect Review替代。当前Strict Relink/Replace/Reselect实现路径的聚焦自动回归已通过，其中Reselect对已有baseline changed拒绝并引导独立Replace，成功时保留原baseline；正式Windows GUI仍为`DEFERRED`，完整Media管理与Source Monitor仍由后续产品阶段负责。
- Command-state封闭状态：**`REVIEW-NPE-CUT-CMD-D1-002 = Accepted`；`REVIEW-NPE-CUT-CMD-I1-002 = Accepted`，其R1–R7针对性人工验收均已通过，command纵切不再等待实施复审。`REPAIR-NPE-CUT-CAN-D1-002`已按最新战略裁决把Canvas选择与Confirm Canvas分离，并固定Qt New从exact target显式提供Project/Sequence/Timeline名称；`REPAIR-NPE-CUT-CAN-I1-002`的自动验证已经通过，Canvas/New针对性真实产品复测`CAN-R1 = PASS`，Landscape、Portrait与Custom均要求显式Confirm Canvas。该证据只关闭Canvas/New针对性复测；此后的NPE-CUT综合自动、人工与战略门也均已通过。**
- Exit公共交付返修状态：**`REPAIR-NPE-CUT-EXIT-DELIVERY-D1-001`的唯一公开delivery方案已由`REPAIR-NPE-CUT-EXIT-DELIVERY-D1-002`补齐执行中Save与Return矩阵，并由`REPAIR-NPE-CUT-EXIT-DELIVERY-D1-003`封闭quiescent Return/EXITING acceptance双调用结果及existing dependency与Exit-owned Save并发；三批合并Contract已由`REVIEW-NPE-CUT-EXIT-DELIVERY-D1-003`正式接受，Contract本身仍不授权Python、Router或Qt实施。**
- ProjectSession扩展状态：**完成New显式Sequence/Timeline名称、Close两类PENDING结果及无全局Workspace revision的continuation等返修后，`AUTH-PS-D1-001`已由`REVIEW-PS-D1-003`接受。`AUTH-PS-I1-001`已完成`REVIEW-PS-I1-001`三项阻塞返修，并由`REVIEW-PS-I1-002`接受。`AUTH-NPE-P1-001`初版因缺少Accepted isolated Qt adapter协作证据由`REVIEW-NPE-P1-001`裁决Changes Required；在test-only private caller harness内补齐唯一阻塞后，已由`REVIEW-NPE-P1-002`接受。`AUTH-NPS-I1-001`现已实现private v0.3 prepared-publication磁盘storage与fake；`REVIEW-NPS-I1-001`因post-replace误报`NOT_PUBLISHED`及precheck/replace竞态裁决Changes Required，两项阻塞返修已由`REVIEW-NPS-I1-002`接受。“未接入Workspace/产品”只解释上述独立批次接受时的历史边界；后续NPE-CUT及v0.4-only Media cutover已经完成并通过最终门，已提交为`21c54e4`。**
- 历史授权边界：本Contract当时不单独授权Python、Qt、Project JSON cutover或composition实现；后续实施分批以各自任务和审核为准。当前累计NPE-CUT工作树已完成本页下述Workspace/lifecycle/command/Qt产品切换，本次只同步详细Contract实施状态，不修改公开行为。
- 前置长期决策：已接受的 [Workspace / Composition Architecture](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) 与 [ADR-0003](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)。
- Diagnostics command surface 返修：`REOPEN` 001E3 把当前实现的 28 项 `CommandId`、6 项 shell effect、File/Edit-only 菜单和 11 项 QAction 误当作永久上限。`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4 = DECIDED`（历史记录）；当前代码事实保持不变，未来目标为一个 application-global Diagnostics command、一个 `SHOW_DIAGNOSTICS` effect、精确 29/7 计数和第 12 项唯一 registry QAction；完整设计已由001E5接受，不改写本历史状态。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R = DECIDED`（历史记录）；只补齐Diagnostics完整definition、Theme/About/Diagnostics lifecycle闭集、View/Details/Copy隐私层级、一次性私有runtime handoff和parented asynchronous dialog cleanup，不重做既有菜单/路由方案；完整设计已由001E5接受，不改写本历史状态。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R2 = DECIDED`（历史 Contract 单点一致性修正记录）；只将`CommandStateSnapshot.states`的non-global计数更正为21，不改变001E4/001E4R设计范围。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`；正式接受001E4与001E4R形成的完整Diagnostics命令、菜单、隐私、handoff和Dialog生命周期设计；001E4、001E4R及001E4R2继续保留为历史DECIDED记录。该接受仅限设计，不改变当前代码、公共导出、Project/history/dirty/revision/Recovery或实现授权。
- 产品来源：[Desktop Editor Requirements](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)、[Workspace / Project Requirements](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[Commands / Keyboard / Accessibility Requirements](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)、[Timeline / Editing Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Recovery / Diagnostics Requirements](../product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)、[Export / Delivery Requirements](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) 与 [Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)。command-state与editing路径的直接锚点是`CKA-REQ-001–013`、`CKA-REQ-034–039`、`CKA-REQ-056–070`、`CKA-SC-002/003/005/007/008/012`、`TE-REQ-070–075`、`TE-SC-016`、`WP-SC-002`、`NAV-006`与`DOC-003`；Canvas/ProgramSettings纵切的直接锚点是`DOC-001/002/003/008`、`SEQ-003`、`CAN-001`、`SET-003`、`OPEN-039`、`WP-SC-006/007/018`、`TE-REQ-001–004/070–075`及`TE-SC-016/030`。
- 当前Workspace/lifecycle/command行为以`movix.app.workspace`、`movix.app.project_session`、`movix.app.workspace_commands`、`WorkspaceWindow`与对应契约测试为准。[Document Lifecycle v0.1](DOCUMENT_LIFECYCLE_V0_1.md)、[Command Routing v0.1](COMMAND_ROUTING_V0_1.md)中的单工程foundation仅作迁移语义证据；[A/V Preview Coordination v0.1](AV_PREVIEW_COORDINATION_V0_1.md)与[Export Coordination v0.1](../export/EXPORT_COORDINATION_V0_1.md)继续拥有各自领域详细状态机。

本文锁定路线 B 下 Workspace lifecycle 与 command delegation 的**已接受公开行为**。第12–13节中标注了原设计批次的“候选”或“迁移义务”文字必须按其历史时点阅读；当前实现与公开性由代码`__all__`及契约测试决定。[Movix App Python API v0.1](APP_PYTHON_API_V0_1.md)与公开数量地图已经由后继文档批按当前实现完成校准，本文不重复其名称清单。

当前NPE-CUT工作树已有原生`Workspace`、每tab唯一`ProjectSession`和runtime identity、canonical path registry/reservation、本Contract定义的39项`workspace_commands`公共面、唯一`WorkspaceCommandRouter`/projection owner与真实多标签`WorkspaceWindow`产品入口。New/Open、Save/Save As、dirty与active-task Close、aggregate Exit/partial Save/Return、Preview foreground-loss与global Export lease、正式 Media Import Review、Strict Media Relink Review、Strict Media Replace Review 与 Strict Stream Reselect Review 已经接入exact-origin路径；Menu、Toolbar、Shortcut、Timeline local Delete/Split、轨头Rename/Reorder与Track Add/Remove消费同一projection/result，Move/Trim在drag start获得opaque exact binding。Qt不持有Project/history或第二command truth，也不在continuation时按current tab重定向。Preview/Export/Media详细领域Contract、Package API Map、PROJECT_CONTEXT和DOCUMENTATION_INDEX已经由后继文档批同步；Recent/recovery/AI/media完整Panel/Source、完整Accessibility、Program Semantic Evaluation与正式性能基线不因本页状态同步而完成。既有NPE-CUT与v0.4-only Media cutover的正式入口人工证据及战略审核属于各自历史范围；本次轨头Rename/Reorder、Strict Relink、Strict Replace与Strict Stream Reselect的自动回归已通过，但这些Media review物理Windows console人工证据仍为`DEFERRED`，不能由历史v0.4证据替代。当前没有legacy/new adapter、schema selector、feature flag、fallback、双Router或双command bus。

### 1.1 Contract owner 与文档组织决定

目标 lifecycle / command owner module 分为三个明确边界：

| 目标 owner module | 职责 | 不拥有 |
| --- | --- | --- |
| `movix.app.workspace` | Workspace、标签集合/顺序/current、路径 identity/registry/reservation、New/Open/Recent/Save As 协调、Close/Exit、全局 Export slot、immutable observation | Core Project 内容、per-tab history、Preview transport、Export job/progress、Qt 对象 |
| `movix.app.project_session` | 每标签exact Project、唯一Project-wide history、完整semantic snapshot/baseline/dirty、path/source、project/session revision、stable editing façade与session lifecycle commit gate | 标签集合/current、全局路径registry/reservation、Project Runtime/任务真相、Qt对象 |
| `movix.app.workspace_commands` | application-global 路由、fresh current-tab delegation、focus-local target、origin-bound dialog/continuation、长任务 allow-list gate | 通用 command bus、service locator、Project mutation、Qt focus 真相、领域任务真相 |

`AUTH-PS-D1-001`已将per-tab Project Session的目标owner固定为`movix.app.project_session`，其准确形状、staged factory和Workspace exact取得链见§12.5；当前代码已实现并从`movix.app`公开该ProjectSession能力族。Project command由唯一`WorkspaceCommandRouter`通过per-tab ProjectSession/editing/runtime窄边界委托，不存在可独立构造的inner Router或第二command bus。

本文继续选择**一份 Contract、三个owner module**，不另建ProjectSession或Command Delegation Contract，理由是：Workspace/tab/session/runtime identity、revision、路径事务、Save/Close/Exit、Export slot和continuation origin共享同一相关性与组合提交模型。拆开会重复定义token、stale、path truth交接和teardown接受域。若未来command surface独立演进到明显超出本文可读范围，再以successor Contract拆分，不追溯复制本契约。

### 1.2 真实来源优先级

```text
用户行为和产品底线       -> 当前 Product / Requirements
长期 owner 与依赖边界    -> Accepted Architecture + ADR-0003
目标 Workspace 公开行为  -> 本 Accepted Contract
当前已公开行为           -> 现有 Contract + 契约测试
当前实际运行行为         -> 代码 + 测试结果
当前阶段与下一步         -> docs/PROJECT_CONTEXT.md
旧 v0.12 Plan            -> 只解释历史
```

## 2. 目标、非目标与不变量

### 2.1 目标

本文必须无歧义定义：

1. Workspace、tab、Project Session 与 Project Runtime 的稳定 identity、状态与 revision。
2. 标签集合、顺序、current tab、canonical path registry/reservation 的唯一 owner 与 observation。
3. New/Open/Recent、Save/Save As、Switch、Close 与 Exit 的事务提交点、取消、失败回滚和不可回退边界。
4. application-global、current-tab、focus-local三类target scope，以及与scope正交的可组合长任务allow-list policy。
5. dialog、modal 和异步 continuation 永久绑定 origin，拒绝 cross-tab、cross-purpose、stale、unknown 与 consumed callback。
6. 全应用一个 Export slot，同时保持 job/state/progress/receipt 属于发起标签的 `ExportCoordinator`。
7. 当前 49 个直接相关 `movix.app` 公共名称的保留、降级、迁移、替代或删除结论。
8. 后续纯 Python 契约测试与真实 Qt smoke 应如何证明这些目标行为。

### 2.2 非目标

本文不设计或决定：

- Project JSON vNext、迁移算法或 Core 字段；
- Sequence、ProgramSettings、Canvas、统一 Project history 的内部数据结构或多 Sequence；
- Source/Program transport、EOS、range、renderer、音频混合、色彩管线或 Monitoring 控件；
- ExportPlan vNext 的节目求值、Delivery 队列或跨重启任务恢复；
- AI candidate 的内部 Contract；
- Recovery 文件格式、保留实现或 Diagnostics schema；
- P1 Dock、Workspace preset、多窗口 topology；
- 通用 lifecycle framework、generic service locator 或 command bus；
- Python、Qt、测试、临时 UI harness 或 composition；
- Interchange / Extensibility。`OPEN-041` 及 12 项候选继续完全待决。

### 2.3 不变量

1. Core Project 是持久工程真相；Workspace 不复制 Project 内容。
2. 一个 Workspace 内同一物理工程不能成为两个独立可写标签。
3. Save As 不得占用另一标签的工程 identity；拒绝发生在 storage publication 前。
4. current tab 只决定新命令的默认目标，不改变已有 dialog、continuation 或任务归属。
5. 每标签的 path、dirty、history、selection、playhead、错误、任务和异步结果隔离。
6. Qt current index、QWidget、QGraphicsItem、focus widget 和 Panel 不能成为 Workspace、Project 或任务真相。
7. 全局资源限制只拥有 admission lease，不复制、接管或改变领域 task/job 真相。
8. close/exit 接受域先于协作取消与对象销毁关闭；只有推进generation前冻结的exact retired-generation terminal capability可以继续推进teardown。
9. 迟到 callback 不能污染别的标签、复活已关闭标签或释放不属于它的全局 slot。
10. 原子保存、完整 dirty、线性 undo/redo、fresh projection、stale 无副作用、typed result 和失败回滚语义必须保留；现有类可以替换。
11. per-tab Runtime owner 和可恢复状态稳定存在；物理 QWidget 可以按资源策略销毁和重建。
12. `movix.core` 不依赖 compiler/ui/app，`movix.compiler` 只依赖 core；Workspace 与 Qt 不得形成反向依赖。

## 3. 身份、Owner 与生命周期层级

### 3.1 四类稳定 identity

所有 identity 都是不可变、不为空、调用方不可解释、在对应 owner 生命周期内不复用的 opaque string。不得用 tab index、path、Core Project id、Python `id()` 或 QWidget identity 替代。

| Identity | 创建与销毁 | 稳定范围 | 明确不等于 |
| --- | --- | --- | --- |
| `workspace_id` | Workspace composition 创建；窗口 terminal close 后销毁 | 一个 Workspace 生命周期 | QMainWindow identity、进程 identity |
| `tab_id` | staged Project 成功发布为标签时创建；标签 terminal remove 后永久失效 | 一个已发布标签生命周期；Save As、切换、View 重建不变 | tab index、path、Project id |
| `session_id` | 每个成功 New/Open/Recovery Project Session 创建；标签关闭后失效 | 一个打开的 Project Session；Save/Save As 不变 | application session、tab id、Core Project id |
| `runtime_id` | per-tab Project Runtime 创建；标签 terminal close 后失效 | 标签 runtime 生命周期；current switch 与 View 重建不变 | QWidget、Preview widget、worker identity |

`runtime_generation` 是 `runtime_id` 内单调不回退的**普通接受代次**，不是另一个owner。新command、progress、frame、error及普通异步callback只接受当前generation；普通current-tab switch和QWidget重建不得仅为视觉重建而更换`runtime_id`或推进generation。

关闭接受域时必须在推进generation前，原子冻结仍需抵达terminal的既有child/task清单。每项清单记录发起generation、exact owning lifecycle `operation_id`、exact child operation/job、可选slot lease、唯一允许的terminal event family，以及`ARMED -> CLAIMED -> CONSUMED`一次性状态与terminal/release步骤位，形成**retired-generation terminal capability**。随后例如从generation 7推进到generation 8：所有generation 7普通callback立即失效；只有清单中的exact terminal可以继续提交其原coordinator terminal并完成匹配的slot/lifecycle release。它不允许generation 7 progress、error、重试、新command或任意“同generation”callback通过，也不把current generation降回7。

exact terminal通过全部correlation后，retirement ledger必须先以compare-and-set把该capability从`ARMED`变为`CLAIMED`，再接触原coordinator；因此并发或重复terminal最多一个observation可以完成claim，但callback不会因此成为operation owner。exact operation owner随后按journal步骤先让原coordinator提交terminal一次，再以同一correlation完成匹配release一次，最后标记`CONSUMED`。中途内部失败时保持`CLAIMED`与已完成步骤位、保守持有tab/slot，只允许同一operation owner从未完成步骤继续；外部重复callback不能重新执行已提交步骤。cross-job、cross-slot、未登记旧generation或非`ARMED`结果均按continuation/callback rejection无副作用处理。

retirement ledger的**存储、correlation校验和原子claim**属于origin Project Runtime；冻结capability的exact Close Tab或Exit Workspace transaction是其**operation owner**，只有该`operation_id`可以驱动后续journal步骤、内部重试与安全清除。terminal callback只是携带结果的证据，不是operation owner；领域coordinator仍唯一拥有job terminal真相，Export slot仍唯一拥有lease释放真相。current tab、外层Router、Qt对象和其他Close/Exit operation都不得接管、复制或重绑capability。若Exit聚合时某tab已由既有Close operation进入`CLOSING`，原Close operation继续拥有其ledger消费，Exit只能观察并等待该operation terminal，不能把capability迁入Exit。该capability不是公开task truth或通用callback许可。

Core `project_id` 继续由 Core 拥有，用于领域相关性；它不能代替 `tab_id` 或 `session_id`。两个不同路径即使内容和 Core id 意外相同，也不因此自动成为同一 Workspace 标签；Project identity 冲突的领域政策留给后续 Core/格式迁移批次，Workspace 只执行本 Contract 的物理路径唯一性。

### 3.2 Owner 层级

```text
Application Composition Root
└── Workspace (workspace_id)
    ├── ordered ProjectTab records + current_tab_id
    ├── canonical path registry + live reservations
    ├── WorkspaceCommandRouter
    ├── ExportSlotArbiter (single slot)
    └── ProjectTab (tab_id) × N
        ├── ProjectSession (session_id)
        │   ├── Core Project + path/source + saved baseline + dirty
        │   └── one project-wide linear history boundary
        ├── ProjectRuntime (runtime_id, runtime_generation)
        │   ├── selection/playhead + Qt-independent restore state
        │   ├── per-tab Project command boundary
        │   ├── Preview / Export / AI / media task coordinators
        │   └── error + async acceptance domains + retired terminal ledger
        └── optional Editor View composition
            └── QWidget / Panel / QGraphicsItem / Preview controls
```

Workspace 只保存 child identity、状态投影和 owner 引用，不复制 Core Project、history、Preview state、Export receipt 或错误对象。Editor View 可常驻、换出或重建；重建必须从 Project Session/Runtime 的真相恢复，不能生成新 tab/session/runtime identity。

## 4. 目标状态与 Observation

### 4.1 Workspace 状态

计划枚举 `WorkspaceStatus` 固定为：

```text
ACTIVE = "active"                    正常运行；可以是零标签
EXIT_PREPARING = "exit_preparing"    聚合决定、执行已确认 Save 或等待任务；整体仍可返回 Workspace
EXITING = "exiting"                  已关闭全部标签接受域并进入不可回退 teardown
CLOSED = "closed"                    所有 child terminal，窗口可以执行 terminal close
```

零标签不是独立 terminal 状态：它是 `ACTIVE + tabs == () + current_tab_id is None`。New/Open 的 staged candidate 不进入公开标签集合；因此不会出现半初始化或失败后残留的 phantom tab。

`WorkspaceState` 是 fresh immutable snapshot，至少含：

```text
workspace_id
status
workspace_revision
tabs: tuple[ProjectTabState, ...]
current_tab_id: str | None
operations: tuple[WorkspaceOperationState, ...]
export_slot: ExportSlotState
operation_error: WorkspaceOperationError | None
exit_delivery: ExitLifecycleDelivery | None
```

标签 tuple 顺序就是 Workspace 业务顺序。Qt tab host 只能按它投影；拖动完成必须提交 Workspace reorder transaction，再由新 snapshot 反向校正 Qt index。

### 4.2 Project tab 状态

计划枚举 `ProjectTabStatus` 固定为：

```text
READY = "ready"
SAVING = "saving"
CLOSE_PREPARING = "close_preparing"
CLOSING = "closing"
```

New/Open 的准备阶段没有 tab；terminal close 后 tab 从集合移除，因此不保留可写 `CLOSED` tab。`CLOSING` 可以跨多次非阻塞 continuation，且 partial teardown 失败后仍保持同一 tab/session/runtime identity。

`ProjectTabState` 至少含：

```text
tab_id
session_id
runtime_id
runtime_generation
status
tab_revision
session_revision
project_revision
runtime_revision
display_name
path
source_kind
is_dirty
is_current
operation_id: str | None
has_attention
```

`is_current` 与 `has_attention` 只是由 Workspace/current和各owner revision生成的便捷投影，不成为第二份真相。`ProjectTabState` 不暴露 Core Project、history entries、Qt 对象、worker、媒体帧、Export receipt或详细错误。selection、playhead、Preview/Export/error的详细状态由各自owner snapshot拥有；Workspace只通过identity/revision关联，不复制字段。

### 4.3 Operation 状态

`WorkspaceOperationKind` 至少区分：

```text
NEW_PROJECT = "new_project"
OPEN_PROJECT = "open_project"
OPEN_RECENT = "open_recent"
SAVE_PROJECT = "save_project"
SAVE_PROJECT_AS = "save_project_as"
SWITCH_CURRENT_TAB = "switch_current_tab"
REORDER_TABS = "reorder_tabs"
CLOSE_TAB = "close_tab"
EXIT_APPLICATION = "exit_application"
```

计划 `WorkspaceOperationPhase` 的 member/value 固定为 `PREPARING = "preparing"`、`WAITING_FOR_DECISION = "waiting_for_decision"`、`WAITING_FOR_TASK = "waiting_for_task"`、`LOADING = "loading"`、`PUBLISHING = "publishing"`、`COMMITTING = "committing"` 与 `TEARING_DOWN = "tearing_down"`；并非每种 operation 都经过全部 phase。`WorkspaceOperationState` 至少含 `operation_id`、kind、origin/target tab、phase、可取消性、reservation 摘要与 error。operation identity 在一个 Workspace 生命周期内不复用。实现可以并行准备互不冲突的 operation，但所有影响标签拓扑、current、同一路径 reservation 或 Exit 的提交都必须在 Workspace owner 内串行校验 expected revision；不得用 UI modal 自然串行化代替业务门禁。

`EXIT_APPLICATION`的公开phase是封闭的：aggregate/replacement为`WAITING_FOR_DECISION`；plan claim后、第一个Save前、Save freeze/prepare、多个Save之间及Discard-only pre-EXITING boundary为`PREPARING`；external Save publication权已取得且调用进行中为`PUBLISHING`；existing dependency/task Wait为`WAITING_FOR_TASK`；EXITING为`TEARING_DOWN`。`COMMITTING`不形成Exit的稳定公开snapshot，`LOADING`不用于Exit。`WorkspaceOperationState.cancellable`恰好在delivery含AVAILABLE continuation时为true；执行中Return已claim、EXITING、CLOSED或quarantine时为false。

### 4.4 Observation 规则

目标公开读取入口是 `Workspace.observe() -> WorkspaceState`。任何 push notification 只允许表示“可能有新 revision”，消费者收到通知后仍须重新调用 `observe()`；notification payload 不能成为第二份状态真相。

`WorkspaceState.exit_delivery`是当前Workspace-owned Exit transaction的唯一公开交付投影，准确DTO与字段矩阵见§12.5.2。它不是第二个result owner、continuation registry或event queue：ACTIVE且没有Exit时为None；Exit存在且未quarantine时，其值与status、operations、tabs及同一个`workspace_revision`一起从同一owner state原子取得。调用Exit自身得到、并代表当前Exit publication的`PENDING/COMMITTED WorkspaceLifecycleResult`，其`workspace_state.exit_delivery`必须与该result顶层Exit字段逐值一致；existing Save/Save As/Close的result仍保持原operation的顶层status、operation ID、error与ledger，只通过其fresh `workspace_state.exit_delivery`同时交付Exit replacement或阶段变化。

Qt/Router取得existing operation terminal result后必须读取其中的fresh `workspace_state`，其他观察者则在revision invalidation后调用`observe()`；两条路径读到的是同一Workspace snapshot，不得读取`Workspace._pending_exit`、重放旧continuation、重新调用`exit_workspace()`、猜测decision ID或建立脱离snapshot的UI私有token registry。UI可以在呈现期间持有完整immutable state/decision/continuation并原样提交，但不能只抄录token字段成为第二份truth。push payload即使携带workspace ID/revision也只作invalidating hint，不得携带decision/continuation或被当作另一份truth。

每次语义等价 observation 不推进 revision。每次已提交的 **Workspace-owned** 可观察变化恰好推进一次 `workspace_revision`，包括标签新增/移除/重排、current 改变、Workspace status、路径 registry 的公开归属、operation 摘要和 Export slot 占用变化。`WorkspaceState` 是组合 snapshot，`workspace_revision` 不是所有 child 状态的总版本号；child 变化由对应 tab/session/runtime revision 和 invalidation notification 表达。B 标签的 Project mutation不推进`workspace_revision`或A的tab/session/runtime revision，只推进B的相关revision；消费者不能只比较`workspace_revision`来缓存所有child snapshot。

## 5. Canonical Project Path Identity 与 Reservation

### 5.1 为什么不能只用规范化字符串

`Path.resolve()`、绝对路径、分隔符替换或无条件 `casefold()` 都不足以证明“同一物理工程”：

- symlink 与 junction 可以提供不同文本路径指向同一目标；
- hardlink 的两个目录项具有不同文本路径但同一文件对象；
- Windows 目录可能启用区分大小写；network volume 的规则可能不同；
- 原子 replace 会改变 file object identity，但工程仍占据同一目录位置；
- 尚不存在的 New/Save As target 没有 file identity。

因此 registry 使用由窄平台适配器产生的**双键 identity**，而不是把 `Path` 文本当 canonical truth。

### 5.2 `ProjectPathIdentity` 双键模型

计划 `ProjectPathIdentityPort.inspect(path, purpose)` 返回 immutable `ProjectPathIdentity`：

```text
requested_path          调用方绝对路径，仅供显示/诊断
publication_path        按实际 publication 语义解析后的绝对目标
location_key            物理 parent identity + 该目录真实名称等价规则下的 leaf
object_key              已存在普通文件在受支持文件系统、本次observation/revalidation窗口内的物理file identity；不存在时为None
volume_key              观测到的卷/共享 identity
exists
is_regular_file
identity_revision       本次检查的不可解释 observation identity
```

opaque key的平台组成不是公共格式，不得持久化到Project JSON、日志默认摘要或跨进程恢复数据。概念上，Windows adapter可以使用volume/file identity与实际目录等价规则；POSIX adapter可以使用device/inode与实际文件系统名称规则。Contract测试使用fake identity port，不把某个平台的系统调用形状锁成公共API。

`object_key`不是跨时间稳定ID：文件删除重建、atomic replace、volume重挂载、network server epoch变化或文件系统ID复用都可能使它改变，旧值也可能在未来指向别的对象。`identity_revision`只相关本次adapter observation，不宣称底层ID全局单调或永久唯一。registry中保存的last-observed `object_key`只能作为claim/hint，不能单独证明未来仍是同一文件。

一个 published tab 或 live reservation 至少索引 `location_key`；目标存在时同时索引 `object_key`。任意一个 key 与另一 owner 相交即为冲突：

- 同文本/等价路径由 `location_key` 阻止；
- symlink/junction 最终目标由解析后的 parent/location 与 object key 阻止；
- hardlink alias 由 `object_key` 阻止；
- 原子 replace 后即使 object key 改变，原 tab 仍持续占有 location key，并在成功 publication 后原子刷新 object key。

每次New/Open/Save/Save As事务都必须fresh inspect candidate，并在reserve、I/O前最终门禁、publication/load完成后的commit前分别revalidate其location/volume/object observation。若candidate `object_key`可能命中published claim或reservation，Workspace还必须在同一受支持observation窗口fresh revalidate对方publication path/claim；不能拿candidate新观察与对方任意久以前的cached ID直接比较。任一步ID改变、被复用、无法复核或窗口失效都使本次operation stale/identity changed且无Workspace commit。

atomic replace成功后，旧`object_key`立即退休；Workspace只接受receipt target的fresh post-publication inspection，在同一个prepared commit中刷新registry。携带旧identity revision/object key的迟到callback不能恢复旧claim或证明slot/path ownership。

### 5.3 大小写、分隔符与别名规则

1. 输入必须先符合当前 Project 文件命名政策（包括规范 `.movix` 后缀）并且是绝对文件路径；`.`/`..` 与分隔符由平台 adapter 正规解析，不能仅作字符串替换。
2. 大小写等价由目标目录/volume 的实际规则决定，不全局写死为 insensitive 或 sensitive。
3. symlink 与 junction 必须沿实际 publication/open 目标解析，并检测循环、断链和竞态。
4. hardlink 必须通过物理 object identity 检出；不能依赖路径解析发现。
5. trailing separator、非普通文件 target、不可访问 parent 或无法证明名称等价规则都返回可恢复错误，不猜测。

### 5.4 尚不存在的 New / Save As target

不存在的 target 必须有可访问且 identity 可可靠取得的现有物理 parent。adapter 以 parent physical identity、该目录名称等价规则和 normalized leaf 构造 `location_key`；`object_key` 为 `None`。parent 本身经 symlink/junction 到达时使用最终物理 parent identity。

如果 parent 不存在、卷离线、权限阻止 identity 检查，或 adapter 只能提供 lexical path 而不能给出可靠 location identity，则 New/Save As 在任何 publication 前以 `WorkspaceOperationErrorCode.PATH_IDENTITY_UNAVAILABLE` 失败。Contract 不允许为了“尽量打开”退回不安全的字符串去重。

### 5.5 Network / removable volume

Network、removable 与本地 volume 使用同一正确性门槛，不因为介质类型降低唯一性要求：

- identity port能在声明支持的observation/revalidation窗口内可靠取得并复核location/object/volume identity时可以使用；
- 不能可靠取得时明确失败，不形成可写标签；
- reservation与publication前后必须fresh复核volume、location和适用的object observation；介质更换、重挂载、ID复用/改变或窗口失效返回`WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED`；
- 已打开标签在介质离线后继续保留其 owner、dirty 和原 registry claim，但 Save/Save As/close-save 失败且不得重绑到碰巧复用同一盘符的新介质。

### 5.6 Reservation 生命周期

`ProjectPathReservation` 由 Workspace registry 独占创建，至少绑定：

```text
reservation_id
operation_id
purpose
tab_id: str | None
location_key
object_key: opaque | None
identity_revision
```

规则：

1. reserve 在 storage load/publication 前发生；已被 published tab 或其他 live reservation 占用时拒绝。
2. Open 命中 published identity 时不创建第二个 reservation，而是以 typed executed result 回报 existing `tab_id` 并提交 current-tab switch。
3. Save As命中另一个fresh revalidated published tab时必须以`WorkspaceOperationErrorCode.PATH_OWNED_BY_OTHER_TAB`拒绝；不能把显式Save As悄悄改为聚焦B。
4. 命中另一fresh revalidated live reservation时以`WorkspaceOperationErrorCode.PATH_RESERVED`和owner operation correlation拒绝；不加入、接管或重复执行对方operation。调用方可以在该operation terminal后fresh重试。
5. cancellation 和 publication 前失败必须释放 reservation，且释放也校验 exact reservation/operation identity。
6. reservation 不可转让给另一 operation、tab 或 purpose；外部cross-purpose/cross-operation release无副作用并返回typed continuation rejection。只有registry内部已验证的reservation记录与其owner operation自相矛盾时才报告`WorkspaceInvariantError`。
7. storage publication前fresh复检identity并验证prepublication plan correlation；publication后只接受actual receipt与fresh target identity作为已发布事实。任何一次检查都不能只信任registry中的cached `object_key`。
8. publication 前的 stale/changed identity 释放 reservation并返回可恢复错误；publication 已成功后的内部 commit 必须是事先准备好的不可失败步骤。
9. 若 composition/invariant violation 使外部 publication 已成功但内部 commit 无法完成，系统不得声称回滚文件；reservation 保持隔离占用，Workspace 进入明确 diagnostic error，禁止该 identity 的后续写入，等待受控恢复或重启。

## 6. Workspace 生命周期事务

### 6.1 通用事务规则

每个 mutation 都遵循：

```text
fresh observe / origin capture
        ↓
validate identities + expected owner revisions
        ↓
reserve/stage（不改变 published truth）
        ↓
准备temp/plan，执行可失败 I/O 或 child 协作
        ↓
publication前最终复核 identity/revision/plan
        ↓
external publication -> actual receipt/outcome
        ↓
在 Workspace owner 中单一 commit
        ↓
发布 fresh immutable snapshot
```

commit 前失败保持 published Workspace、未涉及标签和其 owner 不变；已明确成功的独立 Save 是例外，它已经有自己的 publication commit，不因后续 Exit 失败重新变 dirty。Workspace 不做跨多个文件的虚假原子回滚。

### 6.2 New Project

Qt的path -> overwrite -> Canvas显式确认全部发生在§13.2.10的单一`DOCUMENT_NEW` dialog continuation内；只有完整positive request才进入下述Workspace流程。command continuation本身不是Workspace operation/path reservation，任何前置步骤Cancel都不得提前创建文件、owner或tab。

1. `NewWorkspaceProjectRequest`一次提供project、Sequence与Timeline三个显式name、absolute target、explicit replace、完整`ProgramSettings`和expected Workspace revision；Qt调用方只在用户已经选定exact target后固定构造`project_name = target.stem`、`sequence_name = "Program"`、`timeline_name = "Timeline"`，Workspace owner不弹UI、不从path推导或改写名称，该creation input已经闭合，不再由其他Contract补字段。
2. 捕获 Workspace origin，创建 operation，inspect 并 reserve target。
3. Workspace生成app operation/tab/session/runtime IDs；Core creation owner从exact `project_name/sequence_name/timeline_name/program_settings`生成Core project/sequence/graph IDs和合法Project，再在不可见staged owner中创建Project Session、空history boundary和Project Runtime；任何失败不产生tab。
4. 冻结 snapshot/session/operation/target，执行 verified atomic publication；复用现有 no-clobber、receipt、hash、stale 与失败原子性测试向量。
5. 复核 receipt 与 path identity；以一个 Workspace commit 注册路径、追加 tab、设置 current、从已发布Project的持久`name`投影tab display name、发布 tab/session/runtime identity 并推进 revision。
6. 新 tab 初始 clean。此前 current tab 不关闭、不替换、不重建。

用户取消或 publication 前失败释放 staged owner 和 reservation；旧 Workspace 完全不变。不可中断I/O返回后的结果仍须检查operation接受域，已取消/stale结果只清理candidate且不发布tab。publication 成功就是外部提交点，内部 commit 必须在调用 publication 前准备为不可失败。成功后若用户反悔，只能走正常 Close，不做隐式删除或“撤销创建”。

### 6.3 Open Project / Open Recent

1. inspect existing regular file。identity 命中 published tab 时，不读文件、不建 candidate，原子切换 current 并返回 existing `tab_id`。
2. 未命中时 reserve location/object keys，再加载与验证schema/shape；不访问无关离线媒体来决定Project是否可打开。v0.3直接得到完整candidate；legacy在迁移前返回§12.5.2的typed decision/continuation。
3. legacy continuation只接受与decision匹配的完整`ProjectMigrationIntent`，Workspace原样交给Core并只消费`ProjectMigrationResult`；取消/失败释放raw candidate和reservation。迁移或v0.3 load成功后才staged创建Project Session/空history/Runtime；load/decision/prepare期间不出现tab。
4. commit 前复检 path/volume/object identity，防止 load 与 publish 之间被替换。
5. 一个 Workspace commit 注册路径、追加并选中新 tab；失败/取消释放 reservation 和 staged owners。

v0.3 Open保留文件内部持久化的Project名称，并从该名称投影tab display name；不得按当前打开路径、文件名或recent entry重命名Project。legacy migration继续只使用其既有显式命名输入，本批New命名规则不改变legacy名称政策。

Open Recent 只是带 recent-entry correlation 的 Open 请求，不拥有另一套路径或命名规则。recent entry stale、目标不存在或 identity 不可用时返回 Open 的结构化错误，并允许上层按 Recovery/Recent 产品政策更新列表；不得生成空 tab。

### 6.4 Save

Save 是显式 `tab_id/session_id` 的 per-tab Project Session mutation：

1. Workspace 验证 tab 的 registry claim 仍匹配目标 volume/location，并给该 tab 的现有 location 建立同 owner publication lease；它不占用第二个工程 identity。
2. Project Session fresh 观察完整 Project snapshot，冻结 baseline/session/operation/path 与 replace intent，进入该 tab 的 `SAVING`；只阻止该 tab 的持久 mutation。
3. B 标签仍可 edit/New/Open/save/close；current switch 也不改变 Save origin。
4. prepublication plan、external publication与actual receipt按§12.5.5分层；只有明确发布前拒绝/`NOT_PUBLISHED`保证目标文件不变。actual receipt有效且`PUBLISHED`后才推进session baseline/dirty；发布后矛盾进入quarantine，不伪装普通Save失败。
5. 成功只推进相关 tab/session 与必要的 workspace observation；不改变 `tab_id/session_id/runtime_id`。

`AUTH-PS-D1-001`冻结后的准确request/result、READY/SAVING矩阵、Save前prepared edit stale及四类revision推进见§12.5.2、§12.5.4–§12.5.6。Save不是history transaction，不推进`project_revision`；所有source kind在clean时普通Save都是无I/O `NO_OP`，不生成operation ID。

### 6.5 Save As

Save As 是 Workspace reservation 与 per-tab publication 的组合事务：

1. 请求必须显式携带 origin `tab_id/session_id` 与 target；current 只在最初命令触发时解析一次。
2. inspect/reserve target；命中另一 tab 的 location 或 object key 时在任何 I/O 前拒绝。未被Workspace占用但磁盘上已存在的普通文件仍须经过显式 `replace_existing` 决定，reservation本身不授予覆盖权限。
3. 命中本 tab 当前 identity 时按普通 Save 处理，不建立第二 registry entry。
4. Project Session 冻结 snapshot/baseline/session/operation/target，进入 `SAVING` 并执行 verified publication。
5. receipt 与 target identity 复核成功后，一个准备好的 commit 同时完成：registry 从旧 identity 切换到新 identity、session path/source/schema/baseline 更新、dirty 清除、reservation 转为 published claim。
6. Save As 不更换 `tab_id/session_id/runtime_id`，不按新target或其stem修改持久`Project.name`或tab display name，也不因仅改变保存位置推进 Core `project_revision`；它只按既有规则推进path/baseline及session/tab/workspace相关revision。
7. cancellation/storage failure/stale 在 publication 前释放 reservation，保留旧 path/baseline/dirty/history。publication 后的内部 invariant failure 按第5.6节隔离，不虚构磁盘回滚。

组合commit的唯一协调者、锁顺序与storage停止线由§12.5.5固定：Workspace同时持有Workspace gate与exact ProjectSession gate后完成两个无失败pointer swap，ProjectSession和Workspace不得分别提交path真相。普通plan mismatch只能在external publication前拒绝；actual publication后receipt/identity/composition矛盾属于quarantine invariant，不得伪装成普通`RECEIPT_MISMATCH`或声称可靠文件未变。

### 6.6 Switch Current Tab 与 Preview foreground lease

Switch 是 Workspace 事务，不是 Project replacement：

1. fresh 验证目标 tab READY/可前台化；重复选择 current 是语义 no-op。
2. origin Runtime中的selection与playhead在switch开始前就已经是per-tab真相；switch只读取它们，不从Qt抓取、回写或重新解释。
3. 当前Editor View可以在切换前尽力提交只含scroll/zoom/panel展开等纯View restore state的immutable snapshot，并携带exact tab/runtime/view revision。View不存在、提交失败或stale时只保留最近一次已接受restore state，不能阻止switch，也不能改变selection/playhead。
4. origin Preview 撤销 foreground audio/output lease，立即停止发声并暂停在可观察稳定位置；这里不定义 transport、EOS 或 frame 细节。
5. Workspace 原子提交 `current_tab_id` 与 foreground lease owner，再允许目标 View/Preview 投影；目标保持先前稳定位置且不自动播放。
6. Preview lease前置步骤失败时current不变，两个Preview不能同时持有前台输出；origin可以恢复前台投影但保持暂停。Qt View restore提交的成败不进入该正确性判断。

切换不关闭、替换或重建任一 Project Session/Runtime。物理 QWidget 是否常驻由资源策略决定；View 重建只消费 per-tab restore state。

### 6.7 Close Tab

Close 总是显式绑定 target tab。用户从非 current tab 的关闭手势开始时，Workspace 先成功提交该 tab 为 current，再进入 Close；如果 switch 失败，Close 不开始。

可回退 prepare 阶段：

1. fresh 捕获 tab/session/runtime/generation 与完整 dirty；状态进入 `CLOSE_PREPARING`。
2. dirty 时取得 Save / Discard / Cancel。Cancel 返回 `READY`，不触碰任何 child；Discard 的 recovery 二选一由后续 Recovery Contract 提供，本 Contract 只保留决策槽位。
3. Save 失败或用户取消 Save As 时返回 `READY`，tab 仍存在且 dirty/error 只属于该 tab。
4. 汇总 origin tab 的 Export/AI/media 任务。active Export 提供 Wait、协作 Cancel、Return to Editing；Return 恢复 `READY`。非 origin tab 的任务不阻止该 tab Close。

不可回退 close acceptance 只在用户决定和必需 Save 均成功、任务政策允许进入 close 后发生：

1. 在current generation仍有效时枚举必须结束的child/task，为每个exact operation/job/lease冻结一次性retired-generation terminal capability；没有匹配active child时不创建空泛白名单。
2. 原子关闭target runtime的普通callback/command接受域并推进`runtime_generation`；旧generation只剩上一步登记的exact terminal capability。
3. 再发送已选择的协作 cancel，或非阻塞等待 terminal；不得强杀 worker。
4. 按领域依赖逆序 teardown；每一步成功即记录，失败保持 `CLOSING`，重试只执行未完成步骤。
5. 只有history/session/runtime/所有child terminal且retired terminal capability均已消费/安全清除后，Workspace才原子移除path claim和tab。若A仍是current，则选择确定的相邻tab并交接foreground lease；若等待/取消期间用户已经合法切到B，则B保持current，不因A terminal remove再次切换。

partial teardown 后不能回到可编辑 `READY`，因为部分 owner 已 terminal；必须继续重试、等待或进入明确诊断处置。关闭 A 的任何失败都不能改变 B 的 Project、dirty、history、runtime 或错误。

### 6.8 Exit Application

菜单 Exit 与 QMainWindow close request 必须进入同一个 Workspace transaction；QMainWindow 不直接决定 terminal close。

`EXIT_PREPARING` 是可回退阶段：

1. 冻结所有 tab 的 fresh dirty、path、existing lifecycle operation、task 和错误摘要，按 tab identity 展示，而不是按 current tab 推断。
2. 收集每个stable dirty tab的Save/Discard、每个existing lifecycle dependency的Wait，以及每个active task由领域owner支持的Wait/Cancel/Abandon，并另提供一次整体Cancel/Return；单个tab/dependency/task不能用局部Return伪装整体选择。Discard必须关联后续Recovery Contract提供的恢复副本处置结果，本批不定义其enum或存储。任何整体Cancel在新增Exit-owned Save尚未admit、Discard/task action/teardown尚未生效时直接返回`ACTIVE`；Save已经admit时按下文锁存Return intent并等待其exact terminal，不能取消publication。两者都不取消进入Exit前已存在的Save/Close。
3. 完整计划确认后可以逐 tab 执行 Save，但所有 tab 继续存在。一个 Save 失败且执行中Return尚未claim时保持 `EXIT_PREPARING`：已成功 Save 的 tab 保持 clean，失败 tab 保持 dirty/error，未处理 tab 不变；用户可重试、调整或整体返回 Workspace。Return已claim时先提交同样真实的Save terminal，再按下文回ACTIVE。
4. 选择 Wait 的任务可以在 `EXIT_PREPARING` 非阻塞等待；期间整体返回仍可用，任务继续归 origin。

Exit聚合决定的公开边界由`ExitAggregateDecision`唯一表达，准确字段见§12.5.2。它包含当次`workspace_id + operation_id + decision_id`、按Workspace业务顺序排列的全部tab frozen observation、每个tab的exact session/runtime correlation、既有ProjectSession lifecycle dependency，以及各active task的opaque observation。clean tab也必须出现在汇总中，但不产生tab plan item；只有当前没有lifecycle dependency且dirty稳定可判定的tab携带`SAVE/DISCARD`允许集。详细error不复制进Workspace；tab observation中的`has_attention`只冻结“存在需关注摘要”的公开投影。

Exit admission遇到既有Save/Save As时不得拒绝、取消、接管或重新执行该operation，也不得用其尚未提交的baseline预测最终dirty；`ExitLifecycleDependencyObservation`只冻结原`owner_operation_id`、kind/status与安全显示摘要，Exit计划只能选择Wait或整体Return。遇到既有Close时同理：原Close继续拥有decision、ProjectSession close与retirement ledger，特别是已进入`CLOSING`的capability不得迁入Exit。原operation普通terminal或成功commit后，Exit才fresh重读该tab是否仍存在、最终dirty/path/session/runtime与task observation。若当时没有已admit Exit-owned Save，Workspace消费旧Wait token并在同一次publication发布replacement delivery，或在已无待决定/待等待项时进入`EXITING + CHILD_TERMINAL`；若B的Exit-owned Save已经admit，则A terminal只在同一次A publication更新Exit journal/fresh tab事实，保持B owner和execution delivery不变，并把replacement/Wait/EXITING选择延迟到B exact terminal。原operation返回值的顶层字段不承载或镜像这些Exit字段。若原Save/Save As发生`OUTCOME_UNKNOWN`或PUBLISHED后矛盾，则沿原operation进入同一quarantine，Exit不得发布普通replacement/Return/retry。current切换不改变任何existing operation origin。

`ExitWorkspacePlan`是一次resume的完整用户计划，而不是逐标签命令列表：每个当前稳定dirty tab恰有一个`ExitTabPlanItem`，每个existing lifecycle dependency恰有一个`ExitLifecycleDependencyPlanItem(WAIT)`，每个由Exit拥有处置选择的active task恰有一个`ExitTaskPlanItem`。调用方tuple顺序不产生语义，Workspace按decision中的tab顺序及每tab dependency/task顺序规范化执行；missing、duplicate、extra、cross-tab、wrong owner、wrong allowed action或decision/operation/workspace不匹配全部在任何副作用前typed拒绝。整体`cancel=True`与`exit_plan`互斥；task item只使用owner本次声明的`ExitTaskAction`子集，top-level整体Return仍由`cancel=True`表达，不能伪装为单个task决定。

初次或replacement计划被完整接受后，Workspace消费原decision continuation并保存owner-internal execution journal；journal只记录exact frozen correlation、规范化选择、已成功Save集合、未处理集合、existing operation引用、task action及single-flight步骤，不公开为DTO或第二operation/task truth。同一次plan-claim publication必须生成一个新的Return-only `EXIT_APPLICATION` execution continuation，并以`EXIT_PREPARING + PENDING/EXIT_EXECUTION + WorkspaceOperationPhase.PREPARING`公开；它逐值保留claimed plan的`workspace_id + operation_id + decision_id`，但使用全新的`continuation_id`和owner-internal Return-only mode。它是同一Exit registry中的下一枚single-flight token，不是旧plan token复活或第二registry。该publication发生在第一个Exit-owned Save admission、storage prepare/publication、Discard生效或EXITING acceptance之前，故调用方与并发observer都不会在旧plan token已消费后看到delivery空洞。

Save按frozen tab顺序逐项执行。execution Return continuation在未被用户claim、replacement消费或EXITING acceptance消费前保持AVAILABLE；Save admission不替换它。每个Exit-owned Save admission原子发布tab/session `SAVING`、exact child Save operation与Exit operation progress；freeze、clone、snapshot及storage prepare在锁外进行时，Exit operation phase保持`PREPARING`。prepared plan通过final guard并取得“必须调用exact external publication一次”的权利时，Workspace先发布`PUBLISHING` phase，再在锁外调用storage；从该phase publication起Return不得取消、跳过或重做这次publication。`PUBLISHED`后的内存commit不发布可被observer夹在文件与baseline之间的独立`COMMITTING` snapshot：observer在Workspace/ProjectSession gate外等待，并直接看到同一次Save terminal publication后的状态。

执行中Return语义固定为“允许请求、在当前已admit Save的exact terminal后完成”，不得由Python、Router或Qt另选：

- 在第一个Save admission前、两个Save之间或只有Discard且尚未accept EXITING的quiescent boundary，`cancel=True`若先claim execution Return continuation，则同一次publication直接返回`CANCELLED`、清除Exit并进入`ACTIVE`；尚未admit的Save、尚未生效的Discard、task action和teardown调用均为零。
- Save已经admit且处于freeze/prepare/PUBLISHING时，`cancel=True`只原子执行`AVAILABLE -> CLAIMED`并锁存Return intent，返回`PENDING + CHILD_TERMINAL`；fresh delivery为`decision=None + continuation=None + continuation_claimed=True`，operation phase保持当前`PREPARING/PUBLISHING`。这次claim不得取消storage prepare/publish、discard temp来伪装取消、回滚PUBLISHED文件或启动后续Save。
- 当前Save普通成功、prepare失败或明确`NOT_PUBLISHED` terminal时，Workspace在同一次terminal publication先按ProjectSession矩阵提交真实baseline/dirty/error，再完成Return为`ACTIVE + exit_delivery=None`；负责当前plan execution的调用最终返回`CANCELLED`，不携带decision/error/inner result，详细Save terminal仍归ProjectSession observation。成功文件和clean baseline保留，失败tab保持dirty/error，后续Save/Discard/task/EXITING均不开始。
- 若当前Save为`OUTCOME_UNKNOWN`或PUBLISHED后矛盾，quarantine优先于Return intent；不得用已claim Return回到ACTIVE或构造普通CANCELLED。

每个未伴随Return intent的Save成功terminal都在同一次publication记录completed、保持execution Return continuation AVAILABLE，并把Exit phase恢复为`PREPARING`，形成下一个Save admission前的公开quiescent boundary；不得把Save terminal与下一Save admission压成一次publication。Save失败则消费execution Return continuation并发布replacement decision/new plan continuation。全部Save已成功或计划从一开始只有Discard时，也必须先存在上述`PREPARING + EXIT_EXECUTION + AVAILABLE Return`边界；随后EXITING acceptance与Return竞争同一token，前者先胜才消费Return能力并使Discard授权生效。

已经成功Save的tab立即保持clean且记为completed，此后任何retry、adjust或Return都不得再次Save它，也不得把它回滚成dirty。尚未执行的Discard不改变Project或文件；真正放弃dirty内容只发生在不可回退关闭接受域之后。

任一Exit-owned Save失败且execution Return尚未claim时，Workspace仍为`EXIT_PREPARING`并发布replacement `ExitAggregateDecision + EXIT_APPLICATION continuation`：所有尚存tab继续存在，已成功Save的tab在新decision中为clean且没有tab plan item；除这些completed Save外，全部stable dirty tab（包括先前计划为Discard但尚未进入不可回退关闭的tab）、existing lifecycle dependencies与尚active task重新形成完整集合。该`PENDING + DECISION_REQUIRED` result可以同时携带exact失败`error`及可选失败`project_session_result`；这是§12.5.2对旧封闭result矩阵的唯一Exit特例。用户可提交replacement完整plan以retry失败项或调整尚未执行的Save/Discard/task action，也可以`cancel=True`返回Workspace。若Return已claim，则失败terminal先真实提交dirty/error，再按执行中Return矩阵回ACTIVE而不发布replacement。两条路径都只停止后续Exit动作；已经成功的真实Save保持clean，existing operation继续原owner，失败error仍归原ProjectSession，不虚构跨文件回滚。

选择Wait且task或existing lifecycle dependency仍active时，Workspace返回`PENDING + CHILD_TERMINAL`并保持`EXIT_PREPARING`；该Exit特例携带一个只允许`cancel=True`的exact `EXIT_APPLICATION` continuation，使用户仍可Return。existing Save/Save As/Close terminal仍由原operation提交，task terminal仍由原coordinator/runtime owner提交；Workspace只在这些owner事实提交后根据opaque correlation推进Exit journal。若existing operation/task terminal或公开attention在plan claim前合法变化，旧decision被消费并由fresh replacement decision取代，零Exit-owned Save、task action或teardown；若变化后已无dirty、lifecycle dependency或active task，则不构造空replacement decision，直接按fresh guard进入`EXITING`。两种结果都必须经fresh `WorkspaceState.exit_delivery`公开交付，不能只保存在pending registry/journal中。current switch不触发replacement。普通New/Open/edit、新Save/Save As/Close/Reorder和第二个Exit在`EXIT_PREPARING`均拒绝；read-only观察、current switch、Exit resume、Exit内部已确认Save、既有operation的exact continuation/terminal及exact task terminal仍可推进。

同一plan同时包含A existing dependency WAIT与B Exit-owned Save时，B一经admit即成为当前唯一Exit-owned child Save；A terminal不得取消、替换、重复admit或重绑B。A原Save/Save As/Close invocation仍按自己的result/ledger返回，其`workspace_state`在同一次Workspace publication中反映A final事实和Exit journal更新；B仍SAVING，`exit_delivery`保持B当前`EXIT_EXECUTION`或已claim Return的CHILD_TERMINAL形状。A正常terminal不会消费或替换execution Return token：AVAILABLE保持同一continuation identity，CLAIMED保持不暴露identity；只有A quarantine会消费全部Return能力、清除ordinary delivery并立刻隔离整个Exit，但B已admit Save仍必须跑到exact terminal，不能被quarantine伪装取消。

A terminal后的replacement/Wait/EXITING选择固定延迟到B terminal：B成功时先提交真实clean/completed，再fresh折叠A结果与全部尚存tab/dependency/task；仍有dirty或需新决定时消费execution token并发布replacement，只有其他dependency/task仍active时转为WAIT，无待处理项时先发布pre-EXITING quiescent boundary。B明确`NOT_PUBLISHED`时以B普通失败为主发布包含A fresh事实的replacement；B `OUTCOME_UNKNOWN`或PUBLISHED后矛盾立即quarantine，优先于A结果、Return intent和任何replacement。execution转`WAITING_FOR_TASK`必须复用原execution Return continuation的**同一identity**，不得创建新token；该transition与B terminal合并为一次Workspace publication。若execution Return已CLAIMED且A/B均无quarantine，则B普通terminal后直接完成Return为ACTIVE，不再转Wait/replacement/EXITING。

进入 `EXITING` 是不可回退 commit：

- 所有必需 Save 已成功；
- 所有existing lifecycle dependencies与选择Wait的任务已terminal；
- 对仍active且用户明确选择Cancel或Abandon的任务，用户已确认从此不能整体返回，并理解Cancel只是协作请求、Abandon只撤销本地接受权；
- Workspace先为每个仍active且必须结束的child/task冻结exact retired-generation terminal capability，再一次性推进相关runtime generation并关闭所有tab的普通接受域；之后才发送协作cancel和开始child teardown。

完整计划中的task `CANCEL`表示向领域owner发送协作取消请求，`ABANDON`只表示撤销本地结果接受权且远端可能继续；二者都不能在所有Save成功、existing lifecycle dependencies terminal、所有Wait task terminal以及全部precommit correlation通过前发送。Workspace从`EXIT_PREPARING`原子提交`EXITING`时才消费Return能力、冻结retired-generation capability、推进接受域并在锁外发送所选task action；从该提交起不存在普通取消、plan调整或回到`ACTIVE`。若没有dirty tab、existing lifecycle dependency或active task，Exit不产生aggregate decision，直接按同一exact admission进入`EXITING`；零tab且无child时可以在同一operation安全提交`CLOSED`。

`CANCEL`之后仍按领域Contract等待真实cancelled/failed/succeeded terminal，不能把“请求已接受”当完成；`ABANDON`则在原coordinator原子提交本地结果接受权撤销并保证迟到结果不可应用后达到本地安全边界，Exit可继续teardown，但远端任务仍不得标记为cancelled terminal。两种action的completion evidence和revision仍由原coordinator拥有，Exit只记录opaque步骤完成。

`EXITING` 中任一 cancel/close 失败不能复活编辑能力或只关闭部分窗口；Workspace 保留全部 tab identity 和 progress/error projection，重试剩余步骤。此时`exit_delivery`固定公开`PENDING + CHILD_TERMINAL`且没有decision/continuation。只有全部 child terminal、registry/reservation安全释放并且 Workspace 状态提交为 `CLOSED` 后，Router 才产生一次 terminal window-close effect；最终CLOSED snapshot保留同一Exit operation ID的`COMMITTED` delivery作为terminal correlation，但operations registry和所有continuation已经清空。所有 child terminal 前 QMainWindow 必须拒绝 terminal close。

## 7. Export Application-global Single Slot

### 7.1 Owner 与状态

`ExportSlotArbiter` 属于 Workspace，只拥有 admission lease。计划 `ExportSlotStatus`：

```text
FREE = "free"
RESERVED = "reserved"
BOUND = "bound"
RELEASING = "releasing"
```

`ExportSlotState` 至少含slot status、`lease_id`、origin `tab_id/session_id/runtime_id`、`task_generation`、operation id与已绑定`job_id`；不含Export request、plan、progress、backend error、output receipt或Retry source。`task_generation`是job发起generation，不要求永远等于runtime当前generation。

### 7.2 Acquire / bind / release

1. Export Start 通过 outer router 捕获 exact origin，再向 slot acquire。`RESERVED` 已计入全应用 active 限制，覆盖 preflight/preparing。
2. acquire 成功后调用 origin tab 的 `ExportCoordinator.start()`；coordinator 仍冻结 request/plan 并创建唯一 job。
3. start成功后用exact lease+origin+`task_generation`+job identity把slot变为`BOUND`。该bind必须是预备好的不可失败owner commit；若composition violation，slot保守保持占用并记录invariant diagnostic。
4. runtime仍处于job发起generation时，success/failure/cancelled terminal按当前接受域处理。若close/exit已推进generation，则release只接受推进前冻结的exact retired-generation terminal capability，其correlation必须同时匹配origin runtime、task generation、job与lease。
5. exact terminal先原子claim capability，再由origin coordinator提交terminal一次、把slot `RELEASING -> FREE`一次并消费capability；整个组合按第3.1节journal步骤最多成功一次。重复/并发terminal观察到`CLAIMED`或`CONSUMED`，只返回typed rejection，不再次close coordinator或释放slot；中途内部失败由ledger owner从未完成步骤继续，slot保守保持占用。
6. stale、unknown、cross-tab、cross-job、cross-lease以及没有retired capability的旧generation callback既不能释放slot，也不能改变origin coordinator。

### 7.3 切换与关闭

- 切到 B 不改变 A 的 slot/job owner；A 的通知、progress、receipt 仍回 A。
- A Export时，B可以New/Open/edit/save/close，但B的第二个Export Start以`WorkspaceOperationErrorCode.EXPORT_SLOT_OCCUPIED`拒绝，并可显示origin标签摘要。
- 关闭非 origin B 不受 A Export 阻止。
- 关闭 origin A 必须提供 Wait、协作 Cancel、Return to Editing；只有 job terminal、slot exact release 并且 coordinator close 完成后 A 才能 terminal remove。
- Exit 聚合 slot 与 origin task；Workspace 不复制 job state，也不能因 tab switch 把 slot owner 改为 B。

## 8. Command Scope、Fresh Delegation 与 Origin

### 8.1 Registry派生的target scope + 可组合长任务policy

计划`WorkspaceCommandScope`的member/value为`APPLICATION_GLOBAL = "application_global"`、`CURRENT_TAB = "current_tab"`、`FOCUS_LOCAL = "focus_local"`。scope只由owner-internal CommandId registry中的definition派生；`WorkspaceCommandInvocation`没有scope字段，调用方、QAction、Panel、Qt adapter和continuation都不能选择或覆盖scope。

| Scope | 解析与 owner | 示例 | 必须显式 target 的情况 |
| --- | --- | --- | --- |
| `APPLICATION_GLOBAL` | Workspace/应用 owner；不属于单个 tab | New、Open、Recent、Exit、Preferences、Theme、Help、Diagnostics | 异步结果携带 workspace/invocation origin |
| `CURRENT_TAB` | 触发瞬间 fresh 解析一次 current，随后委托 exact per-tab boundary | Save、Save As、Undo/Redo、Preview、Export Start、当前标签 Close | Panel 按钮、tab context menu、dialog resume、callback 必须携带 tab target |
| `FOCUS_LOCAL` | fresh current tab + per-tab focus scope/epoch 共同解析 | Timeline edit、text edit、Panel-local action | 所有 resume 都携带 tab + focus origin；focus 改变时重新门禁 |

“长任务期间允许执行”不是第四种target owner，而是正交且可组合的结构化policy。owner-internal `LongTaskCommandPolicy`至少含`required_gates: frozenset[LongTaskGate]`；`LongTaskGate`固定提供`WORKSPACE_MUTATION_OPEN`、`TARGET_COMMAND_ACCEPTING`、`TARGET_PERSISTENT_MUTATION_OPEN`、`GLOBAL_EXPORT_SLOT_FREE`与`ORIGIN_LIFECYCLE_CAPABILITY`。一个command可以同时要求多个gate，Router对集合执行AND；空集合只表示没有额外long-task gate，仍须通过普通Workspace/command-state门禁。

例如Save至少组合`TARGET_COMMAND_ACCEPTING + TARGET_PERSISTENT_MUTATION_OPEN`；Export Start组合`TARGET_COMMAND_ACCEPTING + GLOBAL_EXPORT_SLOT_FREE`；close/exit continuation使用`ORIGIN_LIFECYCLE_CAPABILITY`；只读导航通常无需额外gate。policy不能重定向target，也不能用单个互斥enum掩盖多个同时成立的条件。A Export只阻止第二个Export和A的受限teardown，不阻止B New/Open/edit/save/close；A Saving只阻止A的持久mutation，B继续工作。

CommandId registry必须为每个`CommandId`恰好登记一项immutable definition，包含derived scope、focus requirement和`LongTaskCommandPolicy`。registry缺项、重复项或非法scope属于composition invariant，不是用户可恢复command rejection；禁止按字符串前缀、菜单位置、payload类型或QWidget父子关系猜测scope。

最小 allow-list 矩阵固定为：

| 活动状态 | 仍允许 | 必须拒绝/改走专用生命周期 |
| --- | --- | --- |
| A `SAVING` | B的全部正常命令；Workspace New/Open/Recent；A的只读导航、current switch、状态与取消自身未提交dialog | A的持久mutation、第二个A Save/Save As、依赖旧snapshot的A continuation |
| A active Export | B的New/Open/edit/save/close与普通切换；A/B只读导航；A的Export progress/cancel/open-output | 任一第二个Export Start；A Close必须走Wait/Cancel/Return，不能普通remove |
| A `CLOSE_PREPARING` | origin-bound decision/continuation；切到B；B正常工作 | A的新持久mutation；任何把A结果委托给current B的调用 |
| A `CLOSING` | exact lifecycle/terminal continuation、状态/诊断；B正常工作 | A普通command/callback、Return to Editing、重复teardown已完成step |
| Workspace `EXIT_PREPARING` | Exit decisions、已确认Save、task Wait、read-only状态/切换、整体返回Workspace；进入Exit前已存在的Save/Save As/Close exact continuation与terminal | New/Open/Reorder、新持久edit、新Save/Save As/Close和第二个Exit transaction；不得把既有operation重定向给Exit |
| Workspace `EXITING` | exact cancel/terminal/teardown retry与状态/诊断 | 整体返回、普通application/tab/focus命令、创建新owner |
| Workspace `CLOSED` | 只读terminal observation | 所有mutation与新continuation |

若A在进入Exit聚合时已经Saving/Save As publishing，Exit将其作为origin-bound active operation等待terminal或允许整体返回；不得取消/接管/重复执行，也不得用未完成的旧baseline计算最终dirty决定。若A已有Close operation，原Close继续拥有其decision/continuation；进入`CLOSING`后尤其继续唯一拥有retirement ledger与terminal commit，Exit只等待并在原operation terminal后fresh重算aggregate observation。

### 8.2 Fresh current-tab delegation

`WorkspaceCommandRouter.dispatch()`收到的invocation只含`CommandId`、payload、optional explicit target与expected revisions。Router必须：

1. 先按`CommandId`取得唯一registry definition并派生scope/focus/required gates；
2. 读取fresh Workspace Snapshot A；
3. 对derived `CURRENT_TAB`/`FOCUS_LOCAL`且未显式target的初始命令，在任何dialog、I/O、owner mutation前把current解析为exact `WorkspaceCommandTarget`；
4. 捕获immutable `WorkspaceCommandOrigin`，其中scope是registry派生值，只用于审计/correlation；
5. 读取目标tab的fresh command Snapshot B并对结构化policy的全部required gates执行owner/long-task gate；
6. 委托同一target的per-tab `ProjectCommandPort`；
7. mutation后读取目标与Workspace Snapshot C，形成typed result/effect。

derived current-tab/focus-local命令没有current tab时返回结构化command rejection。application-global命令即使调用方附带tab target也不能因此改成tab命令；多余/不合法target按definition拒绝。A/B gate之间current或相关target revision改变时无副作用stale；B标签的无关变化和current后续切换不会让已经捕获A origin的owner调用改投B。

以下入口从一开始就必须显式携带 `tab_id/session_id/runtime_id/runtime_generation`：

- 非 current tab 的 close/context menu/任务操作；
- 任一 Panel 或 View 发出的 local intent；
- dialog/modal completion；
- timer/worker/backend callback；
- continuation；
- task progress、terminal、notification 与 Open Output；
- QWidget 重建后的恢复提交。

### 8.3 Focus-local 边界

Qt focus 只是 fresh interaction observation，不是 command owner。`WorkspaceCommandTarget` 对 focus-local 命令还携带 owner 定义的 `focus_scope`、`focus_epoch` 与 selection correlation。文本输入、IME composing、modal window、drag-active 或焦点离开目标 tab 时，命令按 Commands Requirements 的优先级拒绝或交给原生文本编辑；不得把 Timeline shortcut 发给后台 tab。

固定 Panel 聚焦等 application/global navigation 命令可以改变 Qt focus，但不能修改 Project；完成后重新 observe，而不是把 focus widget 写入 Workspace truth。

## 9. Dialog、Modal 与 Continuation Origin

### 9.1 Immutable origin

计划 `WorkspaceCommandOrigin` 至少含：

```text
invocation_id
workspace_id
command_id
scope
tab_id/session_id/runtime_id/runtime_generation（按scope可空）
focus_scope/focus_epoch（仅focus-local）
purpose
captured owner revisions
```

`WorkspaceCommandContinuation` 包含 opaque、不复用的 token、kind、origin 和允许的 resume payload family。token 文本不编码可由 UI 解析的 tab/path/job 数据；真实 correlation 只在 owner registry。

### 9.2 生命周期

1. dialog request、modal owner 和 continuation record 在返回 UI 前原子登记，并绑定 exact origin、command、purpose 与 payload family。
2. current tab 在等待期间可改变；结果仍提交 origin。若 origin 已关闭接受域，返回 stale/target closed，不寻找新 current。
3. child pending 必须复用同一 live token；token 在 Router/Workspace 生命周期内永不复用。
4. only exact legal terminal consumes token。unknown/consumed/cross-tab/cross-purpose/cross-command/wrong payload/stale 不调用 owner、不改变 registry、不释放 task slot；无效尝试也不能消费仍合法的 token。
5. owner protocol violation、post-projection failure 或 temporary owner error 不提前消费 token；是否可重试由 typed result 明确表达。
6. current tab、无关 Workspace revision 或别的标签 Project revision改变，不自动 stale origin；只校验该 operation 声明依赖的 owner identity/revision。

modal 可以阻止同一 target 的某些命令，但不能借“当前 modal”把完成结果路由到新 current。用户切到 B 后，A 的 Save As/Close dialog 结果仍只作用于 A；若产品 UI 不允许切换，禁止切换只是 presentation policy，不是正确性前提。

## 10. Revision、Stale 与 Callback 接受域

### 10.1 Revision owner

| Revision / epoch | 唯一 owner | 推进条件 | 不应导致推进 |
| --- | --- | --- | --- |
| `workspace_revision` | Workspace | topology/current/status/registry/reservation摘要/全局slot语义变化 | B 的普通 Project mutation、等价轮询 |
| `tab_revision` | Workspace tab record | path/source/tab status/attention/owner projection变化 | 只刷新 QWidget |
| `session_revision` | Project Session | baseline/dirty/session lifecycle/error语义变化 | selection、Preview progress |
| `project_revision` | Project Session/Core mutation boundary | 持久 Project 内容变化 | Save/Save As 仅更新 baseline/path |
| per-tab `command_revision` | 每标签 Project command boundary | 该tab的target-scoped `enabled/reason/checked/visible`、target identity、focus epoch或selection correlation语义变化 | 无关progress、只改message文案、其他tab变化、不改命令投影的等价observation |
| Workspace `command_revision` | application-lifetime Workspace command projection owner | application-global state变化、current target变化，或current tab的per-tab command snapshot语义变化 | 非current tab的Project/runtime/command变化、等价重投影 |
| `runtime_revision` | Project Runtime | selection/playhead/restore/task/error语义变化 | focus移动、等价 callback、只有QWidget重建 |
| `focus_epoch` | 每标签 Command Interaction owner | 规范化content focus scope/owner改变、modal开闭、IME composition开始/结束、drag-active开始/结束，或tab失去/重新获得前台command资格 | menu/toolbar短暂获得focus但保留前一content scope、hover、等价focus event、selection或Project变化 |
| `selection_correlation` | 每标签 Project Runtime selection owner | accepted selection集合、primary或linked-companion语义变化，以及`runtime_generation`替换；新值是不复用opaque identity | focus/modal/IME/drag变化、playhead变化、View重建、等价selection event |
| `runtime_generation` | Project Runtime acceptance owner | 接受域替换/关闭、异步子资源重新世代化 | 普通 tab switch、View 重建 |

当前 `DocumentState.state_revision/project_revision` 与已删除`CommandStateSnapshot.command_revision`测试的有效向量可以作为per-tab `session_revision/project_revision/command_revision`迁移证据；不能把单工程revision直接提升为全Workspace revision。`focus_epoch`和`selection_correlation`是独立stale correlation，不是`runtime_revision`的别名；一个事件可以依上表同时改变runtime与command投影，但每个计数器仍只由表中唯一owner推进。

### 10.2 Stale 判定

一次调用只声明它真正依赖的 expected identity/revision：

- topology/current/global command 检查 workspace revision；
- per-tab persistent mutation 检查 tab/session/project/command 相关 revision；
- focus-local 命令额外检查 focus/selection correlation；
- runtime callback 检查 tab/session/runtime/generation + operation/job identity；
- Export terminal 还检查 slot lease/job。

“任何 revision 变化都 stale”是错误实现：B 的变化不能使 A Save continuation stale，current 改变不能使 A dialog 重定向或自动失败。相反，仅比较 current tab 也是错误实现：A 关闭后 B 恰好复用相似 Project/path 不能接受 A 的旧 callback。

### 10.3 接受域

每个 Project Runtime 为每类异步来源维护窄接受域：Preview generation、Export job、AI candidate/task、media/thumbnail operation、lifecycle close。开始关闭时先在旧generation仍可观察active child的临界区内冻结exact retired-generation terminal capability，再原子关闭普通域并推进generation；不能在推进后按旧状态补建宽泛白名单。callback必须先完成结构校验与owner correlation，之后才能访问领域owner。

stale、unknown、consumed、cross-tab、cross-purpose、cross-job 和 closed-domain callback 的固定结果是：

```text
no Project mutation
no history entry
no dirty/path/current change
no error overwrite on another tab
no token consumption（除已消费查询保持consumed）
no slot release
no owner revival
```

## 11. 错误归属与错误模型

### 11.1 三层结果，不能互相降级

Workspace相关失败严格分为：

| 层级 | 类型 | 产生条件 | 是否保存为owner error | 是否调用领域owner |
| --- | --- | --- | --- | --- |
| 用户可恢复operation error | `WorkspaceOperationErrorCode` + immutable `WorkspaceOperationError` | 合法Workspace操作因路径、并发operation、tab状态、close gate或slot占用失败 | 保存到对应operation/Workspace或tab投影；可以重试/换目标/返回 | 只允许已经通过的前置步骤；错误提交后不得继续mutation |
| command/continuation rejection | `WorkspaceCommandRejection`或`WorkspaceContinuationRejection` | invocation target/gate stale，或外部resume token/correlation不合法 | **不保存**为Workspace/tab/domain error；只随typed result返回 | 结构/correlation gate失败时不调用owner |
| invariant/composition violation | `WorkspaceInvariantCode` + `WorkspaceInvariantError` | registry、slot、publication commit或owner graph出现内部不可能矛盾 | 进入diagnostic/quarantine；不是用户重试错误 | fail-fast或保守停住，不继续不安全mutation |

command rejection不是operation error：例如没有current tab不会污染Workspace `operation_error`。invariant也不能包装成operation error：例如slot内部owner/job矛盾不能显示成“另一个导出正在运行”。未知异常保持未知并保留异常链，禁止兜底映射到任一稳定code。

分类点固定在最早能够确定失败含义的owner边界：invocation/resume尚未进入合法Workspace operation就因target、command-state gate、stale或token correlation被拒绝，返回command/continuation rejection；合法命令已经请求Workspace执行path reservation、slot admission、Close或Exit等事务，而该事务遇到预期可恢复条件，返回对应operation error；已验证的内部owner事实互相矛盾（包括registry缺项、重复项或非法definition）才是invariant。已知的`EXPORT_SLOT_OCCUPIED`、`PATH_RESERVED`或`CLOSE_BLOCKED`不得为了省事折叠成`POLICY_BLOCKED`，反向也不能把无current或非法token写成operation error。

### 11.2 Owner 归属

| 错误类别 | Owner | Workspace 如何处理 |
| --- | --- | --- |
| path identity/registry/reservation、tab/topology、Exit、global slot admission | Workspace | 保存`WorkspaceOperationError`，关联operation/tab，可由用户恢复 |
| storage publication、baseline、dirty、Project snapshot/session stale | Project Session | 保留完整 per-tab error；Workspace只投影引用/摘要 |
| selection/playhead/restore、runtime generation/acceptance | Project Runtime | 只属于该 tab runtime |
| Preview/Export/AI/media 领域 job/transport | 对应 per-tab coordinator | Workspace不复制详细 state/error，仅观察 gate/terminal |
| command target/gate、continuation token/correlation | Workspace command owner | 只返回typed rejection，不写任何owner error |
| registry/composition/slot内部矛盾 | Workspace composition owner | `WorkspaceInvariantError` + quarantine/diagnostic，不进入普通用户错误 |
| Qt dialog/native I/O/presentation | Qt adapter/effect executor | 以origin相关typed result返回，不写入Project |

### 11.3 用户可恢复 Workspace operation error

`WorkspaceOperationErrorCode` 的member/value固定为：

```text
NOT_ACTIVE = "workspace_not_active"
EXIT_IN_PROGRESS = "workspace_exit_in_progress"
OPERATION_ACTIVE = "workspace_operation_active"
OPERATION_STALE = "workspace_operation_stale"
TAB_UNKNOWN = "workspace_tab_unknown"
TAB_NOT_READY = "workspace_tab_not_ready"
PATH_INVALID = "workspace_path_invalid"
PATH_IDENTITY_UNAVAILABLE = "workspace_path_identity_unavailable"
PATH_IDENTITY_CHANGED = "workspace_path_identity_changed"
PATH_OWNED_BY_OTHER_TAB = "workspace_path_owned_by_other_tab"
PATH_RESERVED = "workspace_path_reserved"
CLOSE_BLOCKED = "workspace_close_blocked"
EXIT_PLAN_INVALID = "workspace_exit_plan_invalid"
EXPORT_SLOT_OCCUPIED = "workspace_export_slot_occupied"
```

`WorkspaceOperationError`是immutable user-recoverable exception/DTO，至少含code、message、phase、workspace/operation/tab/session/runtime/job/path correlation、cause code与frozen details。直接owner API可以抛出它；outer Router必须一对一放入typed `WorkspaceCommandResult`的operation-error分支。它可以由对应operation snapshot保存，但不能覆盖其他tab/domain error。

### 11.4 Command 与 continuation rejection

`WorkspaceCommandRejectionCode`固定为：

```text
CURRENT_TAB_REQUIRED = "workspace_current_tab_required"
TARGET_NOT_ACCEPTING = "workspace_command_target_not_accepting"
TARGET_STALE = "workspace_command_target_stale"
TARGET_FORBIDDEN = "workspace_command_target_forbidden"
POLICY_BLOCKED = "workspace_command_policy_blocked"
```

`POLICY_BLOCKED`只表达registry定义的普通command-state/long-task gate不允许该invocation，例如target正处于不接受该类持久mutation的阶段；它不覆盖拥有专用`WorkspaceOperationErrorCode`的path、slot、Close或Exit事务失败。

`WorkspaceContinuationRejectionCode`固定为：

```text
UNKNOWN = "workspace_continuation_unknown"
CONSUMED = "workspace_continuation_consumed"
CROSS_TAB = "workspace_continuation_cross_tab"
CROSS_PURPOSE = "workspace_continuation_cross_purpose"
CROSS_COMMAND = "workspace_continuation_cross_command"
PAYLOAD_INVALID = "workspace_continuation_payload_invalid"
ORIGIN_STALE = "workspace_continuation_origin_stale"
ORIGIN_CLOSED = "workspace_continuation_origin_closed"
MISMATCH = "workspace_continuation_mismatch"
```

两个rejection DTO都至少携带code、command id、immutable origin/correlation与safe details；不含可修改owner引用。它们只进入`WorkspaceCommandResult`的rejection分支，保持现有`REJECTED`/`COMMAND_STATE_STALE` typed status语义。unknown、consumed、cross-tab、cross-purpose、cross-command、wrong payload、old generation without capability及duplicate terminal都不得写Workspace/tab error或调用owner。

### 11.5 Invariant / composition violation

`WorkspaceInvariantCode`固定至少包含：

```text
EXPORT_SLOT_OWNER_MISMATCH = "workspace_export_slot_mismatch"
COMMAND_REGISTRY_SCOPE_INVALID = "workspace_command_scope_invalid"
OWNER_IDENTITY_CONTRADICTION = "workspace_owner_identity_contradiction"
PUBLICATION_RECEIPT_CONTRADICTION = "workspace_publication_receipt_contradiction"
PUBLICATION_OUTCOME_UNKNOWN = "workspace_publication_outcome_unknown"
PUBLICATION_COMMIT_IMPOSSIBLE = "workspace_publication_commit_impossible"
TERMINAL_OWNER_REBOUND = "workspace_terminal_owner_rebound"
RETIREMENT_LEDGER_CONTRADICTION = "workspace_retirement_ledger_contradiction"
```

不可能的 owner identity、`OUTCOME_UNKNOWN`、publication后actual receipt/identity contradiction、registry commit失败、slot与coordinator job矛盾、已terminal child被重新绑定等属于`WorkspaceInvariantError`，不是“重试一下”的普通用户错误。处理固定为：

1. 不覆盖已有 Project/Workspace truth；
2. 保守保留 reservation/slot/owner 引用，避免第二次写入或双重 teardown；
3. 记录可诊断 correlation，阻止受影响 mutation；
4. 让 composition/test 尽早失败，并由未来 Diagnostics/Recovery 承接用户处置。

不得捕获所有异常后转换为`workspace_operation_failed`，也不得把incoming invalid token误报为invariant。只有内部owner graph与已验证registry/slot/commit事实互相矛盾才进入本层。

### 11.6 原候选错误码逐项分类

本Contract在提议阶段上一轮列出的23项`WorkspaceErrorCode`不再作为一个混合enum存在，逐项迁移如下：

| 原候选member | 新层级与目标member |
| --- | --- |
| `NOT_ACTIVE` | operation error / `WorkspaceOperationErrorCode.NOT_ACTIVE` |
| `EXIT_IN_PROGRESS` | operation error / `WorkspaceOperationErrorCode.EXIT_IN_PROGRESS` |
| `OPERATION_ACTIVE` | operation error / `WorkspaceOperationErrorCode.OPERATION_ACTIVE` |
| `OPERATION_STALE` | operation error / `WorkspaceOperationErrorCode.OPERATION_STALE` |
| `TAB_UNKNOWN` | operation error / `WorkspaceOperationErrorCode.TAB_UNKNOWN` |
| `TAB_NOT_READY` | operation error / `WorkspaceOperationErrorCode.TAB_NOT_READY` |
| `CURRENT_TAB_REQUIRED` | command rejection / `WorkspaceCommandRejectionCode.CURRENT_TAB_REQUIRED` |
| `PATH_INVALID` | operation error / `WorkspaceOperationErrorCode.PATH_INVALID` |
| `PATH_IDENTITY_UNAVAILABLE` | operation error / `WorkspaceOperationErrorCode.PATH_IDENTITY_UNAVAILABLE` |
| `PATH_IDENTITY_CHANGED` | operation error / `WorkspaceOperationErrorCode.PATH_IDENTITY_CHANGED` |
| `PATH_OWNED_BY_OTHER_TAB` | operation error / `WorkspaceOperationErrorCode.PATH_OWNED_BY_OTHER_TAB` |
| `PATH_RESERVED` | operation error / `WorkspaceOperationErrorCode.PATH_RESERVED` |
| `CLOSE_BLOCKED` | operation error / `WorkspaceOperationErrorCode.CLOSE_BLOCKED` |
| `EXPORT_SLOT_OCCUPIED` | operation error / `WorkspaceOperationErrorCode.EXPORT_SLOT_OCCUPIED` |
| `EXPORT_SLOT_MISMATCH` | invariant / `WorkspaceInvariantCode.EXPORT_SLOT_OWNER_MISMATCH` |
| `COMMAND_SCOPE_INVALID` | invariant / `WorkspaceInvariantCode.COMMAND_REGISTRY_SCOPE_INVALID`；调用方不能提交scope |
| `COMMAND_TARGET_STALE` | command rejection / `WorkspaceCommandRejectionCode.TARGET_STALE` |
| `CONTINUATION_UNKNOWN` | continuation rejection / `WorkspaceContinuationRejectionCode.UNKNOWN` |
| `CONTINUATION_CONSUMED` | continuation rejection / `WorkspaceContinuationRejectionCode.CONSUMED` |
| `CONTINUATION_CROSS_TAB` | continuation rejection / `WorkspaceContinuationRejectionCode.CROSS_TAB` |
| `CONTINUATION_CROSS_PURPOSE` | continuation rejection / `WorkspaceContinuationRejectionCode.CROSS_PURPOSE` |
| `CONTINUATION_PAYLOAD_INVALID` | continuation rejection / `WorkspaceContinuationRejectionCode.PAYLOAD_INVALID` |
| `CONTINUATION_MISMATCH` | continuation rejection / `WorkspaceContinuationRejectionCode.MISMATCH` |

## 12. API实施结果与可见性

本节保留原设计候选清单的分类结果，并记录当前cutover事实。12.1节名称已实现且按各owner module的`__all__`从`movix.app`公开；12.2节仍只允许留在owner module内部或作为定向测试 seam，12.3节仍只是架构角色。Package API Map和阶段数量已经由后继文档批按当前代码`__all__`完成校准；代码`__all__`仍是oracle。

### 12.1 当前 package-public 实施面

`movix.app.workspace`当前从package root公开的本Contract能力族为：

```text
Workspace
WorkspaceStatus
WorkspaceState
ProjectTabStatus
ProjectTabState
WorkspaceOperationKind
WorkspaceOperationPhase
WorkspaceOperationState
WorkspaceOperationErrorCode
WorkspaceOperationError
WorkspaceLifecycleResultStatus
WorkspaceLifecyclePendingKind
WorkspaceLifecycleContinuationKind
WorkspaceLifecycleContinuation
WorkspaceLifecycleDecision
WorkspaceLifecycleResult
LegacyMigrationDecision
LegacyTimelineObservation
CloseDirtyDecision
CloseTaskDecision
ExitLifecycleDependencyAction
ExitTaskKind
ExitTaskPhase
ExitTaskAction
ExitLifecycleDependencyObservation
ExitTaskObservation
ExitTabObservation
ExitAggregateDecision
ExitLifecycleDelivery
ExitTabPlanItem
ExitLifecycleDependencyPlanItem
ExitTaskPlanItem
ExitWorkspacePlan
ContinueWorkspaceLifecycleRequest
NewWorkspaceProjectRequest
OpenWorkspaceProjectRequest
OpenRecentProjectRequest
SaveWorkspaceProjectRequest
SaveWorkspaceProjectAsRequest
SwitchCurrentTabRequest
ReorderProjectTabsRequest
CloseProjectTabRequest
ExitWorkspaceRequest
ExitTabDecision
CloseTaskAction
ExportSlotStatus
ExportSlotState
```

`movix.app.workspace_commands`当前从package root公开的能力族为：

```text
CommandId
CommandReasonCode
FocusScope
SelectionSummary
CommandInteractionContext
PreviewCommandObservation
ExportCommandObservation
CommandState
CommandStateSnapshot
WorkspaceCommandStateSnapshot
CommandResultStatus
CommandDialogKind
CommandShellEffectKind
ExportStartCommandPayload
MediaImportConfirmation
MediaRelinkConfirmation
MediaRemoveAssetConfirmation
MediaReplaceConfirmation
MediaStreamReselectConfirmation
AddTrackCommandPayload
RemoveTrackCommandPayload
RenameTrackCommandPayload
ReorderTrackCommandPayload
CommandDialogCancelledPayload
CommandOwnerError
CommandDialogRequest
CommandShellEffect
WorkspaceCommandPendingKind
WorkspaceCommandPending
WorkspaceCommandScope
WorkspaceCommandTarget
WorkspaceCommandInvocation
WorkspaceCommandOrigin
WorkspaceCommandContinuation
WorkspaceCommandResult
WorkspaceCommandRejectionCode
WorkspaceCommandRejection
WorkspaceContinuationRejectionCode
WorkspaceContinuationRejection
WorkspaceCommandRouter
```

当前清单恰好50项；在原31项上新增`MediaImportConfirmation`、`MediaRelinkConfirmation`、`MediaRemoveAssetConfirmation`、`MediaReplaceConfirmation`、`MediaStreamReselectConfirmation`、`RenameTrackCommandPayload`、`ReorderTrackCommandPayload`、`AddTrackCommandPayload`、`RemoveTrackCommandPayload`、`SetTrackLockCommandPayload`与`SetTrackSyncLockCommandPayload`。五个Media confirmation只供各自正式 Review 的 immutable confirmation 使用，四个Track payload只供正式Timeline轨头的closed initial payload使用。command-state本身仍是§13.2裁决的10项，不把payload或pending包装伪装成新的state owner。`AUTH-NPE-CUT-CMD-I1-001`完成时`movix.app.__all__`为132项；Expected Media后继历史阶段曾为137项；当前代码`movix.app.__all__`为197项且唯一，准确清单以API Map与代码`__all__`为准。

`CommandId.MEDIA_RELINK`是当前标签的产品命令。Qt Media Panel 先用发起时捕获的tab/session/runtime/generation、Project edit version、source context和候选位置取得唯一 `MediaObservationOwner` 的fresh FULL_SCAN evidence，再提交 `MediaRelinkConfirmation`；Router 在 dispatch 时重新验证同一 exact origin、当前 Project revision、候选 target 与 owner delivery scope，只把accepted strict check转换为一个`RelinkMediaAssetEdit`进入`ProjectSession`。同路径 accepted check只能产生editing no-op，不新增history或dirty；任何 stale、candidate变化、结构/引用不兼容或baseline比较失败都返回typed rejection，不创建第二个媒体writer。

`CommandId.MEDIA_RESELECT_STREAMS`同样是当前标签的产品命令。Qt Media Panel 只把用户明确选择的 Core Stream 到物理 global container index 映射、confirmed set和immutable fresh delivery提交为`MediaStreamReselectConfirmation`；Router dispatch 时重新取得当前 exact Project/source scope的完整证据，只把fresh admission形成的`ReselectMediaStreamsEdit`交给`ProjectSession`。Router不信任confirmation中的accepted/no-op/影响摘要，候选映射、全部引用合法性、baseline语义和当前 identity必须由fresh evidence再次证明；已有baseline且comparison为`MediaBaselineChanged`时拒绝Reselect并引导独立Replace，成功Reselect逐值保留原expected baseline（`None`仍为`None`）；no-op、stale、取消、失败和关闭均不写Project或history。

`CommandId.MEDIA_REMOVE_ASSET`同样是当前标签的产品命令。Qt Media Panel 先把当前 Project 完整引用投影和确认前的“不删除磁盘文件”说明显示给用户；确认后 Router 在 dispatch 时对完整当前 Project 重新执行引用检查，Asset 不存在或仍被任何 `MediaClip` 引用时返回 typed rejection，只有未引用时才把 `RemoveMediaAssetEdit` 交给 exact `ProjectSession`。Core `remove_asset` 是引用不变量的最终owner，拒绝时绝不级联删除 Clip/link/Track/Sequence；成功只形成一个 history entry。成功后 Panel 从 fresh Project 重建并清理已移除 Asset 的 selection/observation/thumbnail 与 Source runtime session 状态，迟到的 owner delivery 不得复活卡片。

`CommandStateCoordinator`不再是package-public候选；它在原生Workspace目标中是`movix.app.workspace_commands`内部的application projection owner角色，不保留可由调用方自由构造的公共class。精确公共DTO、内部per-tab snapshot、revision和导出结论见§13.2。该裁决避免Qt、Panel或第三方调用方建立第二projection owner/command bus。

`movix.app.project_session`当前从package root公开的能力族为：

```text
ProjectSession
ProjectSessionStatus
ProjectSessionState
ProjectSessionObservation
ProjectSessionOperationStatus
ProjectSessionOperationResult
ProjectSessionErrorCode
ProjectSessionError
```

请求 DTO 必须 immutable/frozen/slotted，显式携带所操作的target identity与expected revision，不接受`current=True`一类推迟到owner mutation时才解析的动态target。仅初始`CURRENT_TAB`/`FOCUS_LOCAL`命令允许省略explicit target，由Router在触发时fresh解析一次并立即固化。§12.5.2已经冻结New的三个显式名称与完整`ProgramSettings` creation input、Open的legacy migration continuation及所有准确字段。`Workspace`提供fresh `observe()`及New/Open/Recent/Save/Save As/Switch/Reorder/Close/Exit窄入口；它不是通用object registry。

`ExitTabDecision`固定区分`SAVE = "save"`与`DISCARD = "discard"`；`ExitLifecycleDependencyAction`只有`WAIT = "wait"`；`ExitTaskAction`区分`WAIT = "wait"`、`CANCEL = "cancel"`与`ABANDON = "abandon"`。整体Cancel/Return属于Exit transaction结果，只由Exit continuation的`cancel=True`表达，不伪装为某个tab、existing lifecycle或task action。既有单标签Close继续使用`CloseTaskAction(WAIT/CANCEL/RETURN_TO_EDITING)`，本返修不改变其矩阵。所有动作都必须绑定exact frozen observation，不能应用到调用时的新current。

`WorkspaceCommandInvocation`至少含invocation id、`CommandId`、optional explicit target、expected Workspace/target command revisions与closed initial payload，**没有scope或long-task policy字段**。既有Core公共`ProgramSettings`只允许用于§13.2.4的`EDIT_APPLY_PROGRAM_SETTINGS`；`RenameTrackCommandPayload(track_id, new_name)`与`ReorderTrackCommandPayload(track_id, target_ordinal)`只允许用于对应轨头命令。三者都不得用于resume或其他命令，Qt不能提交operation、expected editing version或transaction metadata。`WorkspaceCommandScope`只作为registry-derived observation/origin字段公开；调用方不能构造它来改变路由。`WorkspaceCommandResult`继续使用当前`CommandResultStatus`的typed状态语义，并按§13.2.1 closed矩阵携带command id、immutable origin、真实A/B/C correlation及允许共存的pending/dialog/continuation或互斥effect/error/domain result；result executor不得再次解析current。`WorkspaceCommandTarget`与`WorkspaceCommandOrigin`字段分别按第8.2节和第9.1节固定。

### 12.2 Owner-internal / test seam 候选

以下名称服务于`movix.app.workspace`或`movix.app.workspace_commands`的实现与纯Python定向契约测试；它们不进入package根公共导入面、API Map或当前公开数量：

```text
ProjectPathIdentity
ProjectPathReservation
ProjectPathIdentityPort
ExportSlotLease
ExportSlotArbiter
LongTaskGate
LongTaskCommandPolicy
WorkspaceCommandDefinition
WorkspaceCommandRegistry
WorkspaceCommandProjectionOwner
ProjectCommandPort
RetiredTerminalCapability
WorkspaceInvariantCode
WorkspaceInvariantError
```

`ProjectPathIdentityPort`是窄平台适配 seam，opaque key的形状不公开；reservation只通过`WorkspaceOperationState`的安全摘要对外观察。`ExportSlotArbiter`与lease是Workspace内部admission机制，公开消费者只看`ExportSlotState`。`WorkspaceCommandRegistry`只按`CommandId`返回唯一immutable definition；`ProjectCommandPort`只允许outer router对一个已解析target获取fresh command snapshot、dispatch与continue，不能按任意类型查询owner。`RetiredTerminalCapability`只存在于runtime retirement ledger。Invariant类型允许composition与测试定向捕获诊断，但不构成普通用户API或可恢复operation result。

### 12.3 仅架构角色，不承诺 Python 类型名

以下角色必须存在，但本文不要求以同名class、Protocol或DTO公开：

- per-tab Project Session实现与Project-wide history边界；
- per-tab Project Runtime实现、普通callback接受域与retirement ledger；
- Workspace内部ProjectTab record与canonical path registry/reservation owner；
- Preview foreground lease协调角色；
- 可销毁/重建的Editor View及其纯View restore state；
- application composition root与Qt effect/dialog adapter。

`ProjectRuntime`、`ProjectTab`等在本文仍首先是owner角色；当前实现使用私有tab/runtime record与Qt `_TabRuntime`组合它们，没有为这些角色增加公开类。`ProjectSession`则已按§12.1/§12.5的准确owner边界实现并从package root公开；后继文档批已经据此完成API Map校准。

### 12.4 最小领域接口边界，不越界后续领域

后续 Sequence/Program、Monitoring、AI 与 Media runtime 只需向 Workspace 的内部port提供：

- immutable owner identity/revision/terminal observation；
- close acceptance、cooperative cancel、continue remaining teardown 的窄生命周期能力；
- Project command target 所需的 per-tab state projection；
- Preview foreground lease 的 pause/stable/release/acquire 结果；
- Export job active/terminal identity。

旧`CommandResult`的typed status/dialog/effect/owner error语义与`ProjectCommandPort`相关测试向量已经迁入唯一原生`WorkspaceCommandResult`路线；target/origin字段的破坏性变化已由NPE-CUT迁移产品调用方并删除旧shape，没有compatibility adapter或新旧closed union。本文不定义后续领域的transport、节目字段、renderer、候选结构或Project JSON；后续Contract应消费本节identity/revision/origin，不另建current-tab truth。

### 12.5 ProjectSession lifecycle边界（AUTH-PS-D1-001）

本节直接落实`DOC-003/005/012`、`E2E-005`、`WP-SC-002/006/007/008/009/018`与`TE-REQ-070–075、TE-SC-016`。目标是冻结每标签唯一ProjectSession及Workspace装配/取得/保存/关闭它的准确边界；非目标是实现代码、公开API、切换Project JSON、接入Router/Qt/composition或删除当前DocumentSession。`AUTH-PS-D1-001`是工程批次ID，不是PRD编号；完成两轮返修及continuation门禁收敛后，设计已由`REVIEW-PS-D1-003`接受。

| PRD锚点 | 本设计落实 | 本批仍不完成 |
| --- | --- | --- |
| `DOC-003/005/012`、`E2E-005` | Save失败保持原工程、单标签Close不误伤其他标签、Exit一次汇总全部dirty标签；existing lifecycle terminal后的replacement/EXITING/CLOSED由公开Workspace snapshot交付 | 不实现Router、Qt aggregate dialog或QMainWindow closeEvent |
| `WP-SC-002` | New/Open各自建立不可见staged ProjectSession，成功后成为不同tab/session；exact getter不依赖current | 不实现真实多标签或UI |
| `WP-SC-006` | Workspace双键path registry/reservation；legacy只消费Core显式migration result；重复路径聚焦existing tab | 不实现平台path adapter或真实Open |
| `WP-SC-007` | Save/Save As冻结exact state并按plan/outcome/receipt组合commit；发布前拒绝或NOT_PUBLISHED保持owner和可靠文件，发布后矛盾明确quarantine | 不实现storage/backend |
| `WP-SC-008` | Close绑定exact tab/session/runtime，dirty Save/Discard/Cancel与terminal façade顺序固定 | 不实现Close协调或dialog |
| `WP-SC-009` | Exit冻结全部tab的ProjectSession dirty observation并逐标签复用Save；单一失败不移除任何tab | 不实现聚合Exit UI/任务 |
| `WP-SC-018` | 完整目标Project及Core v0.3 snapshot覆盖唯一Sequence、graph和ProgramSettings持久语义 | 不切当前v0.2 schema/writer |
| `TE-REQ-070–075`、`TE-SC-016` | 每标签唯一Project-wide history、完整baseline/dirty、Save非history、revision与stale矩阵 | 不公开editing API、不迁移旧Timeline editing |

#### 12.5.1 owner、依赖与唯一真相

| 真相/能力 | 唯一owner | 允许的依赖或投影 | 明确禁止 |
| --- | --- | --- | --- |
| exact目标`Project`、唯一Project-wide history、current semantic snapshot、saved baseline、完整dirty、path/source/source schema、`project_revision/session_revision` | 每标签`ProjectSession` | Core目标Project与唯一v0.3 `ProjectSemanticSnapshot`；向Workspace投影摘要 | shadow Project、第二history/cursor、editing/app第二snapshot、Qt/PyAV对象 |
| 标签集合/顺序/current、`tab_id -> session_id`绑定、canonical path registry/reservation、New/Open/Close/Exit协调 | `Workspace` | 通过exact identity取得ProjectSession；组合child observation | Project/history/baseline副本、无参current session getter、service locator |
| path/source字段与registry claim的Save As组合提交 | Workspace作为事务协调者；字段分别仍由ProjectSession与Workspace拥有 | 同时持有Workspace lock与exact ProjectSession commit gate的一次prepared内存commit | 两个owner各自提交、按schema选择owner、失败fallback到旧owner |
| typed Project编辑能力 | 同一ProjectSession的stable `ProjectEditSession` façade | `ProjectSession.editing`返回；façade只委托owner port | 公开constructor、独立Project/history/observation cache |
| selection/playhead/Preview/Export/AI/media任务和generation | Project Runtime或对应coordinator | Workspace只读gate/terminal摘要 | 写入ProjectSession或dirty snapshot |

ProjectSession的published state是一个不可分割引用，至少包含Project、history、current Core snapshot、saved baseline、dirty、path/source/source schema、project/session revision、status/operation/error及internal state identity。execute/undo/redo与Save/Close只通过同一个commit gate替换该引用；不存在独立推进的Project container、history container、baseline object或lifecycle side table。`ProgramSettings`和唯一Sequence/graph都属于Core Project，完整dirty因此自然覆盖`WP-SC-018`。

#### 12.5.2 package-public候选的准确形状

以下是未来`movix.app.project_session`候选形状，不是当前导出。`Project`与`ProjectSemanticSnapshot`指NPE-CUT后Core公共目标类型；在此之前PS-I1只能从private owner module显式装配，不能用`object`、Legacy candidate或protocol逃逸类型边界。

```python
class ProjectSessionStatus(str, Enum):
    READY = "ready"
    SAVING = "saving"
    CLOSE_PREPARING = "close_preparing"
    CLOSING = "closing"
    CLOSED = "closed"

class ProjectSessionOperationStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    CANCELLED = "cancelled"
    REJECTED = "rejected"

class ProjectSessionErrorCode(str, Enum):
    SESSION_NOT_READY = "project_session_not_ready"
    OPERATION_ACTIVE = "project_session_operation_active"
    OPERATION_STALE = "project_session_operation_stale"
    PROJECT_STALE = "project_session_project_stale"
    SAVE_AS_REQUIRED = "project_session_save_as_required"
    PUBLICATION_PLAN_MISMATCH = "project_session_publication_plan_mismatch"

@dataclass(frozen=True, slots=True)
class ProjectSessionError:
    code: ProjectSessionErrorCode
    message: str
    phase: str
    operation_id: EntityId | None = None
    path: Path | None = None
    cause_code: str | None = None
    cause_path: str | None = None
    details: tuple[tuple[str, str], ...] = ()

@dataclass(frozen=True, slots=True)
class ProjectSessionState:
    status: ProjectSessionStatus
    session_id: EntityId
    operation_id: EntityId | None
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    display_name: str
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str
    project_revision: int
    session_revision: int
    is_dirty: bool
    last_error: ProjectSessionError | ProjectStorageError | None

@dataclass(frozen=True, slots=True)
class ProjectSessionObservation:
    state: ProjectSessionState
    project: Project | None
    semantic_snapshot: ProjectSemanticSnapshot | None
    editing: ProjectEditObservation

@dataclass(frozen=True, slots=True)
class ProjectSessionOperationResult:
    status: ProjectSessionOperationStatus
    operation_id: EntityId | None
    session_id: EntityId
    observation: ProjectSessionObservation
    error: ProjectSessionError | ProjectStorageError | None = None

class ProjectSession:
    @property
    def session_id(self) -> EntityId: ...
    @property
    def editing(self) -> ProjectEditSession: ...
    def observe(self) -> ProjectSessionObservation: ...
```

`ProjectSessionOperationResult`只由`movix.app.project_session`拥有，不含`tab_id/tab_revision/workspace_revision`。其`operation_id` optional语义是封闭的：只有在任何operation allocation、state replacement和I/O之前判定的Save `NO_OP`使用`None`；`COMMITTED/CANCELLED/REJECTED`只要已经进入ProjectSession operation就必须携带真实ID。ProjectSession不产生lifecycle `PENDING`，也不知道decision/continuation；需要用户决定的Open/Close只由下述Workspace-owned结果承载。Workspace相关correlation只从outer `WorkspaceLifecycleResult.workspace_state`读取，不能反写inner result。

所有DTO均校验identity非空、revision为非bool非负整数、path为absolute `Path`、source/schema与Project/snapshot严格一致。`ProjectSessionError`是普通失败的immutable值；未知异常不兜底包装。storage失败保留原`ProjectStorageErrorCode`、phase/path/cause/details，故`last_error/result.error`使用显式union，不把十五个storage code复制进第二个enum或折叠成`OPERATION_FAILED`。`DocumentSourceKind`按已接受迁移结论保留名称并迁到本owner module，值仍为`CANONICAL/LEGACY/RECOVERED`。

active observation中的`project`是与同一次published state隔离复制的完整目标Project，不是live owner alias；`semantic_snapshot`必须由该exact Project经Core唯一算法产生。发布state已为该Project派生过同一规范snapshot，因此`observe()`复用它而不对同一值再序列化一次；observation自身的guard仍从交付的Project重新派生并逐字节比较，所以这条一致性是**被验证**的而不是被假设的（2026-11-15，见[响应性计划](PREVIEW_RESPONSIVENESS_PLAN.md#gui-每帧观察的重复-snapshot-派生2026-11-15-交付)）。`editing`是同一次state的只读ProjectEdit observation，不是façade object。`CLOSED` terminal observation固定令`project=None`、`semantic_snapshot=None`，但保留最后state identity摘要和同一个不可推进的terminal editing observation；其中path/source只用于旧引用诊断，不再代表Workspace claim或可保存目标。因此旧引用不能继续持有或修改Project/history。普通拒绝结果返回该exact active owner的fresh observation；terminal旧引用只返回旧owner terminal observation，绝不重定向current或successor。

直接Workspace lifecycle不复用`workspace_commands`的dialog/token DTO。decision、continuation与outer result全部由`movix.app.workspace`拥有，准确形状为：

```python
class WorkspaceLifecycleResultStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    PENDING = "pending"
    CANCELLED = "cancelled"
    REJECTED = "rejected"

class WorkspaceLifecyclePendingKind(str, Enum):
    DECISION_REQUIRED = "decision_required"
    EXIT_EXECUTION = "exit_execution"
    CHILD_TERMINAL = "child_terminal"

class WorkspaceLifecycleContinuationKind(str, Enum):
    LEGACY_MIGRATION = "legacy_migration"
    CLOSE_DIRTY = "close_dirty"
    CLOSE_TASK = "close_task"
    EXIT_APPLICATION = "exit_application"

class ExitLifecycleDependencyAction(str, Enum):
    WAIT = "wait"

class ExitTaskKind(str, Enum):
    EXPORT = "export"
    AI = "ai"
    MEDIA = "media"

class ExitTaskPhase(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLATION_REQUESTED = "cancellation_requested"
    CANDIDATE_READY = "candidate_ready"
    APPLYING = "applying"
    COMMITTING = "committing"

class ExitTaskAction(str, Enum):
    WAIT = "wait"
    CANCEL = "cancel"
    ABANDON = "abandon"

@dataclass(frozen=True, slots=True)
class LegacyTimelineObservation:
    timeline_id: EntityId
    name: str
    edit_rate: FrameRate

@dataclass(frozen=True, slots=True)
class LegacyMigrationDecision:
    decision_id: EntityId
    operation_id: EntityId
    path: Path
    source_schema: str
    required_mode: ProjectMigrationMode
    sequence_id: EntityId
    timeline_id: EntityId
    source_timeline: LegacyTimelineObservation | None

@dataclass(frozen=True, slots=True)
class CloseDirtyDecision:
    decision_id: EntityId
    operation_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int
    semantic_sha256: str
    path: Path
    allowed: tuple[ExitTabDecision, ...]

@dataclass(frozen=True, slots=True)
class CloseTaskDecision:
    decision_id: EntityId
    operation_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int
    task_observation_id: EntityId
    allowed: tuple[CloseTaskAction, ...]

@dataclass(frozen=True, slots=True)
class ExitLifecycleDependencyObservation:
    owner_operation_id: EntityId
    operation_kind: WorkspaceOperationKind
    status: ProjectSessionStatus
    display_label: str
    wait_summary: str
    allowed: tuple[ExitLifecycleDependencyAction, ...]

@dataclass(frozen=True, slots=True)
class ExitTaskObservation:
    task_observation_id: EntityId
    kind: ExitTaskKind
    phase: ExitTaskPhase
    display_label: str
    phase_label: str
    allowed: tuple[ExitTaskAction, ...]
    action_summaries: tuple[tuple[ExitTaskAction, str], ...]

@dataclass(frozen=True, slots=True)
class ExitTabObservation:
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int
    display_name: str
    path: Path
    is_dirty: bool
    semantic_sha256: str
    has_attention: bool
    allowed: tuple[ExitTabDecision, ...]
    lifecycle_dependency: ExitLifecycleDependencyObservation | None
    tasks: tuple[ExitTaskObservation, ...]

@dataclass(frozen=True, slots=True)
class ExitAggregateDecision:
    decision_id: EntityId
    operation_id: EntityId
    workspace_id: EntityId
    tabs: tuple[ExitTabObservation, ...]

@dataclass(frozen=True, slots=True)
class ExitTabPlanItem:
    tab_id: EntityId
    session_id: EntityId
    decision: ExitTabDecision

@dataclass(frozen=True, slots=True)
class ExitLifecycleDependencyPlanItem:
    tab_id: EntityId
    session_id: EntityId
    owner_operation_id: EntityId
    action: ExitLifecycleDependencyAction

@dataclass(frozen=True, slots=True)
class ExitTaskPlanItem:
    tab_id: EntityId
    runtime_id: EntityId
    task_observation_id: EntityId
    action: ExitTaskAction

@dataclass(frozen=True, slots=True)
class ExitWorkspacePlan:
    workspace_id: EntityId
    operation_id: EntityId
    decision_id: EntityId
    tab_items: tuple[ExitTabPlanItem, ...]
    lifecycle_items: tuple[ExitLifecycleDependencyPlanItem, ...]
    task_items: tuple[ExitTaskPlanItem, ...]

WorkspaceLifecycleDecision: TypeAlias = (
    LegacyMigrationDecision
    | CloseDirtyDecision
    | CloseTaskDecision
    | ExitAggregateDecision
)

@dataclass(frozen=True, slots=True)
class WorkspaceLifecycleContinuation:
    continuation_id: EntityId
    kind: WorkspaceLifecycleContinuationKind
    operation_id: EntityId
    decision_id: EntityId
    workspace_id: EntityId | None = None
    tab_id: EntityId | None = None
    session_id: EntityId | None = None
    expected_tab_revision: int | None = None
    expected_session_revision: int | None = None
    runtime_id: EntityId | None = None
    expected_runtime_revision: int | None = None
    expected_runtime_generation: int | None = None

@dataclass(frozen=True, slots=True)
class ExitLifecycleDelivery:
    workspace_id: EntityId
    operation_id: EntityId
    result_status: WorkspaceLifecycleResultStatus
    pending_kind: WorkspaceLifecyclePendingKind | None
    decision: ExitAggregateDecision | None = None
    continuation: WorkspaceLifecycleContinuation | None = None
    continuation_claimed: bool = False

@dataclass(frozen=True, slots=True)
class ContinueWorkspaceLifecycleRequest:
    continuation: WorkspaceLifecycleContinuation
    migration_intent: ProjectMigrationIntent | None = None
    dirty_decision: ExitTabDecision | None = None
    task_action: CloseTaskAction | None = None
    exit_plan: ExitWorkspacePlan | None = None
    cancel: bool = False

@dataclass(frozen=True, slots=True)
class WorkspaceLifecycleResult:
    status: WorkspaceLifecycleResultStatus
    operation_id: EntityId | None
    workspace_state: WorkspaceState
    pending_kind: WorkspaceLifecyclePendingKind | None = None
    project_session_result: ProjectSessionOperationResult | None = None
    decision: WorkspaceLifecycleDecision | None = None
    continuation: WorkspaceLifecycleContinuation | None = None
    error: (
        WorkspaceOperationError
        | ProjectSessionError
        | ProjectStorageError
        | ProjectFormatError
        | ProjectMigrationError
        | None
    ) = None
```

结果矩阵固定为：普通`PENDING + DECISION_REQUIRED`必须同时有非空`operation_id + decision + continuation`、`project_session_result=None`且`error=None`。Exit某次Save失败是唯一特例：仍返回`PENDING + DECISION_REQUIRED`，同时携带replacement `ExitAggregateDecision + EXIT_APPLICATION continuation + exact error`，并且只有失败ProjectSession确实已完成一次inner operation时才可携带对应`project_session_result`；该inner result的error必须与outer error指向同一次失败。

`PENDING + EXIT_EXECUTION`是Exit-only **delivery progress**：必须有非空Exit `operation_id`、`decision=None`及AVAILABLE Return-only `EXIT_APPLICATION` continuation；它表示plan已经claim但尚在可回退执行域，不表示旧plan token仍可用。原`exit_plan` invocation在execution期间保持in-flight并通过`WorkspaceState.exit_delivery`被观察，不以`WorkspaceLifecycleResult(PENDING + EXIT_EXECUTION)`提前返回；该top-level result组合由result constructor拒绝。普通`PENDING + CHILD_TERMINAL`必须有非空`operation_id`，且decision/project_session_result/error均None；单标签Close的continuation仍为None。Exit在`EXIT_PREPARING`等待Wait task/existing lifecycle dependency时携带AVAILABLE Return-only continuation；执行中Return已经claim且正在等待当前Exit-owned Save terminal时，顶层continuation为None且fresh delivery的`continuation_claimed=True`；进入不可回退`EXITING`后continuation同样为None，但delivery的`continuation_claimed=False`。三者不得混淆。

所有非`PENDING`结果的`pending_kind=None`。`NO_OP`必须`operation_id=None`且decision/continuation/error均None，普通Save NO_OP还必须携带同为`NO_OP + operation_id=None`的fresh `project_session_result`；`COMMITTED/CANCELLED`没有decision/continuation/error；`REJECTED`没有decision/continuation并有exact typed error，operation尚未分配时允许`operation_id=None`。payload validation rejection保留原token可修正重试；stale/replay rejection的顶层result不返回隐式新token，但其fresh `workspace_state`仍可投影当前owner已经存在的delivery，这不会复活旧operation或因replay生成新token。`project_session_result`不能承载Workspace path/decision/continuation错误。`WorkspaceLifecyclePendingKind`及`pending_kind`字段只由`movix.app.workspace`拥有，ProjectSession不定义镜像类型或字段。

`ExitLifecycleDelivery`只由Workspace owner创建并作为`WorkspaceState`字段公开；它不是可独立写入的result、registry或notification payload。`workspace_id`必须等于 enclosing `WorkspaceState.workspace_id`，`operation_id`必须等于当前或最终Exit operation ID；enclosing `workspace_revision`就是该delivery的publication correlation，不另造delivery revision。若同一snapshot仍含`WorkspaceOperationState(EXIT_APPLICATION)`，其operation ID必须逐值相等。`decision`与`continuation`出现时必须逐值匹配相同`workspace_id + operation_id + decision_id`，且continuation kind必须为`EXIT_APPLICATION`。`continuation_claimed`必须是准确bool：false且continuation非None表示该exact token为AVAILABLE；true要求continuation=None并只表示执行中Return已由owner claim；false且continuation=None表示不存在可调用continuation。准确矩阵为：

| 可观察边界 | WorkspaceStatus | `result_status / pending_kind` | `decision` | `continuation / continuation_claimed` | Exit `WorkspaceOperationPhase` | `workspace_revision` |
| --- | --- | --- | --- | --- | --- | --- |
| ACTIVE且没有Exit | ACTIVE | — | — | `exit_delivery=None` | 无Exit operation | observation为0 |
| 初始或replacement决定可用 | EXIT_PREPARING | `PENDING / DECISION_REQUIRED` | exact aggregate | exact AVAILABLE plan/Return continuation / false | `WAITING_FOR_DECISION` | admission或replacement publication各+1 |
| plan刚完成`AVAILABLE -> CLAIMED`，且第一个Save admission前 | EXIT_PREPARING | `PENDING / EXIT_EXECUTION` | None | exact AVAILABLE Return-only execution continuation / false | `PREPARING` | plan claim、journal与新execution continuation同一次+1 |
| Exit-owned Save admission已提交；freeze/clone/snapshot/storage prepare进行中 | EXIT_PREPARING | `PENDING / EXIT_EXECUTION` | None | 同一AVAILABLE execution continuation / false | `PREPARING` | admission与tab/session SAVING同一次+1；其后纯prepare/observe为0 |
| prepared Save已取得external publication权且publish调用进行中 | EXIT_PREPARING | `PENDING / EXIT_EXECUTION` | None | 同一AVAILABLE execution continuation / false | `PUBLISHING` | `PREPARING -> PUBLISHING` publication +1；锁外publish期间observe为0 |
| Return在已admit Save terminal前claim成功 | EXIT_PREPARING | `PENDING / CHILD_TERMINAL` | None | None / true | 保持当前`PREPARING`或`PUBLISHING` | Return intent publication +1；replay为0 |
| Save成功terminal后、多个Save之间 | EXIT_PREPARING | `PENDING / EXIT_EXECUTION` | None | 同一AVAILABLE execution continuation / false | `PREPARING` | Save terminal、completed progress与phase恢复同一次+1；下一Save admission另+1 |
| 全部Save完成，或plan只有Discard，尚未accept EXITING | EXIT_PREPARING | `PENDING / EXIT_EXECUTION` | None | 同一AVAILABLE execution continuation / false | `PREPARING` | 最后Save terminal时同一次+1；只有Discard时已包含在plan claim +1，不另增 |
| Wait existing dependency/task | EXIT_PREPARING | `PENDING / CHILD_TERMINAL` | None | exact AVAILABLE Return-only wait continuation / false | `WAITING_FOR_TASK` | Wait progress publication +1；无变化observe为0 |
| EXITING等待Exit-owned child terminal | EXITING | `PENDING / CHILD_TERMINAL` | None | None / false | `TEARING_DOWN` | EXITING acceptance +1；每次真实child progress按矩阵+1 |
| Exit最终提交 | CLOSED | `COMMITTED / None` | None | None / false | 无operation；terminal correlation只留在delivery | final组合publication +1 |
| invariant/quarantine | EXIT_PREPARING或EXITING | — | — | `exit_delivery=None` | 由既有diagnostic定义 | diagnostic首次公开+1；重复为0 |

该矩阵穷尽合法构造：非None delivery的`result_status`只允许`PENDING/COMMITTED`，不允许把`NO_OP/CANCELLED/REJECTED`保存为持久state。`continuation_claimed=True`只允许`EXIT_PREPARING + PENDING/CHILD_TERMINAL + decision/continuation=None + operation phase PREPARING/PUBLISHING`，并要求journal/tab operation中恰有一个匹配的已admit Exit-owned Save尚未terminal；任一status/pending/payload/claim、child correlation或enclosing Workspace status不匹配都属于constructor/invariant错误。`COMMITTING`只可作为owner gate内不可观察的瞬时实现步骤，不能形成独立WorkspaceState或revision，否则会暴露PUBLISHED文件与未提交baseline之间的半状态。

Exit自身返回代表当前Exit publication的`PENDING/COMMITTED` result时，顶层`status/pending_kind/operation_id/decision/continuation`必须与同一result内`workspace_state.exit_delivery`逐值一致。唯一差异是Exit-owned Save失败允许顶层result另带失败error/inner result，delivery不复制error。Exit `CANCELLED/REJECTED`不受逐值一致规则约束：Return后的state为ACTIVE且delivery=None；stale/replay rejection顶层不返token，但state可包含owner已存在的当前delivery。existing Save/Save As/Close terminal返回的仍是原operation结果：它的顶层operation ID、status、error、decision、continuation和retirement ledger完全按原矩阵；其`workspace_state.exit_delivery`可以同时引用另一个Exit operation ID并公开replacement、EXITING或CLOSED。这种嵌套是同一次Workspace snapshot的正交投影，不把Exit字段写入原result，也不把原operation truth写入Exit delivery。

current switch只按既有规则推进Workspace revision；新snapshot必须逐值保留同一`exit_delivery`及其continuation，不能因enclosing revision变化重新生成decision/token或把它判stale。普通read-only observe同样不刷新delivery identity或推进revision。

旧plan continuation的`AVAILABLE -> CLAIMED`只存在于Workspace gate内；CLAIMED本身不是可发布DTO状态。首个post-claim WorkspaceState中旧token已经CONSUMED且完全不可见，delivery只携新AVAILABLE execution Return continuation。相反，用户执行中Return的CLAIMED必须可观察，但只通过`continuation_claimed=True`表达，绝不重新暴露其continuation identity。

四类decision都是exact frozen observation，不是UI文案。Legacy decision的`required_mode`由零/单Timeline结构唯一决定：零Timeline为`CREATE_EMPTY_GRAPH`且Workspace/Core identity seam预分配`timeline_id`，单Timeline为`USE_EXISTING_GRAPH`且`timeline_id/source_timeline.timeline_id`必须等于源graph；多Timeline在产生decision前typed拒绝。`sequence_id`同样由owner-internal Core identity seam预分配。Close dirty decision绑定exact tab/session/runtime revisions、generation与semantic hash；Close task decision绑定同一owner correlation，并用Project Runtime生成的opaque `task_observation_id`绑定本次完整active-task集合，ProjectSession不解析任务。Exit aggregate decision则绑定整个Workspace operation，并按当时Workspace业务顺序包含全部tab，不能拆成多个Close decision。

Exit DTO的共同字段验证是封闭的：全部identity必须非空；revision/generation必须是非bool非负整数；所有公开label/summary必须是非空、首尾无空白的安全用户文字，不含credential、provider payload、原始错误、未脱敏绝对路径或内部registry key；`path`必须是absolute `Path`；`semantic_sha256`必须是64位小写十六进制；`is_dirty/has_attention`必须是准确bool。`ExitAggregateDecision.tabs`非空、至少有一个稳定dirty tab、existing lifecycle dependency或active task，并与冻结时Workspace全部tab按业务顺序一一相等；`tab_id/session_id/runtime_id`各自在decision中唯一，`task_observation_id`在整个decision中全局唯一。

`ExitLifecycleDependencyObservation`每tab最多一个。`owner_operation_id/operation_kind/status`分别来自exact Workspace operation record与同一ProjectSession immutable observation：operation ID必须逐值一致且不得等于Exit operation ID；kind/status只允许`SAVE_PROJECT/SAVING`、`SAVE_PROJECT_AS/SAVING`、`CLOSE_TAB/CLOSE_PREPARING`或`CLOSE_TAB/CLOSING`四种组合，`allowed`准确为`(WAIT,)`。存在dependency时该tab的`allowed=()`且不得有`ExitTabPlanItem`，即使原Save尚未terminal时旧observation显示dirty；Exit不能据此决定Save/Discard。`CLOSE_TAB` dependency不把原Close retirement ledger、child job或原Close decision复制成Exit task；Workspace只由上述typed事实形成sanitized `display_label/wait_summary`，让Qt说明“正在由原operation保存/关闭，Exit将等待，或可整体返回”。

`ExitTaskObservation.task_observation_id`是领域owner为本次frozen observation提供的opaque correlation，不得复用或暴露领域job ID、远端request/token。`kind`只允许`EXPORT/AI/MEDIA`，`phase`只允许`QUEUED/RUNNING/CANCELLATION_REQUESTED/CANDIDATE_READY/APPLYING/COMMITTING`；kind/phase合法组合和action来源由下表封闭。`allowed`必须是按`WAIT, CANCEL, ABANDON`枚举顺序过滤得到的非空、无重复受支持子集；`action_summaries`的key与顺序必须逐项等于`allowed`，每个summary准确说明等待、协作取消请求或本地放弃结果的后果。`display_label + phase_label + action_summaries`是immutable显示投影，不能复制job ID、progress、receipt、详细error、slot lease、远端token或terminal truth。

| owner来源与task阶段 | 合法`kind/phase` | 合法`allowed`规则 |
| --- | --- | --- |
| ExportCoordinator running | `EXPORT/RUNNING` | 可协作取消时至少`(WAIT, CANCEL)`；backend当前不可取消时`(WAIT,)`，不得虚构Cancel |
| ExportCoordinator cancellation/final commit | `EXPORT/CANCELLATION_REQUESTED`或`EXPORT/COMMITTING` | 准确`(WAIT,)`；请求已发不等于terminal，原子输出commit不可中断 |
| AI queue/running | `AI/QUEUED`、`AI/RUNNING`或`AI/CANCELLATION_REQUESTED` | queued可真实撤销时`(WAIT, CANCEL)`；running支持远端协作取消时可含`CANCEL`，只支持撤销本地接受权时使用`(WAIT, ABANDON)`；cancellation requested不得再次提供`CANCEL`，可为`(WAIT,)`或owner确有本地放弃边界时`(WAIT, ABANDON)` |
| AI candidate ready | `AI/CANDIDATE_READY` | 准确`(ABANDON,)`；保留候选并返回编辑由top-level Return表达，不建立无标签候选 |
| AI atomic apply | `AI/APPLYING` | 准确`(WAIT,)`，必须等原子成功/失败且Project truth可知 |
| media/thumbnail owner | `MEDIA/QUEUED`、`MEDIA/RUNNING`或`MEDIA/CANCELLATION_REQUESTED` | cooperative cancel为`(WAIT, CANCEL)`；不可取消但可撤销本地结果接受权为`(WAIT, ABANDON)`；两者均不支持时`(WAIT,)`；已请求取消不得重复提供`CANCEL` |

以上kind/phase/action/label由对应Export、AI或media coordinator的fresh immutable observation提供，Workspace只校验、冻结与关联，不推断任务阶段或把显示摘要写回领域owner。Qt/Router仅凭`ExitAggregateDecision`即可显示所属tab、任务类别、阶段、允许动作及后果，不读取coordinator或内部registry；这不是新的通用AI/Media任务framework。

没有lifecycle dependency时，clean tab的`allowed=()`，dirty tab的`allowed`准确为无重复的`(SAVE, DISCARD)`。若Workspace没有tab，或全部tab均clean且没有existing dependency/active task，Exit不构造无法选择的空decision，而是直接接受进入`EXITING`；无child时可在同一次owner流程到`CLOSED`。

`ExitWorkspacePlan`必须逐值匹配同一`workspace_id + operation_id + decision_id`。`tab_items`的集合必须与decision中没有dependency的全部dirty tab严格相等，每项匹配exact `tab_id + session_id`并提供一个允许的`SAVE/DISCARD`；clean或dependency tab不得出现。`lifecycle_items`必须与全部existing dependency严格相等，每项匹配exact `tab_id + session_id + owner_operation_id`且action只能是`WAIT`。`task_items`必须与decision中全部Exit-owned active task严格相等，每项匹配exact `tab_id + runtime_id + task_observation_id`并提供一个本次`allowed`中的`ExitTaskAction`。missing、duplicate、extra、cross-tab/cross-owner或wrong action返回`WorkspaceOperationError(EXIT_PLAN_INVALID)`；顶层workspace/operation/decision相关性不匹配返回`WorkspaceOperationError(OPERATION_STALE)`。两者都不能启动新的Exit-owned Save I/O、task action或teardown。tuple排序不产生语义，Workspace按decision的tab顺序和每tab dependency/task顺序规范化；调用方不能靠排序或重复改变执行次序。

`WorkspaceLifecycleContinuation`不含也不派生`expected_workspace_revision`。初始New/Open/Close/Exit request仍用其`expected_workspace_revision`完成operation admission，但decision发布后只校验exact operation/decision与真实owner依赖。`EXIT_APPLICATION`用`workspace_id`绑定aggregate owner，且tab/session/runtime及其revision字段全部为None；owner-internal registry保存该operation冻结的全部tab/session/runtime correlation、decision版本与progress journal。`LEGACY_MIGRATION/CLOSE_DIRTY/CLOSE_TASK`的`workspace_id=None`，不改变其既有矩阵：Legacy的tab/session/runtime字段全为None，Close两种kind要求这些字段全部非None并逐值等于decision。current切换允许且不使Exit continuation stale；Exit期间reorder被门禁拒绝，而不是靠全局revision把continuation变stale。resume不得重新解析current。

`ContinueWorkspaceLifecycleRequest`的互斥矩阵固定为：`cancel=True`时`migration_intent/dirty_decision/task_action/exit_plan`全部None；`cancel=False`时四个payload中恰好一个非None且与kind匹配，decision阶段的`EXIT_APPLICATION`只接受完整`exit_plan`。execution与Wait阶段返回的Exit continuation只接受`cancel=True`，任何plan payload均拒绝。quiescent Return直接结束Exit并回ACTIVE；已admit Exit-owned Save期间的Return先返回`PENDING + CHILD_TERMINAL`并在该Save terminal后回ACTIVE，绝不取消publication；两者都不取消或消费原existing Save/Save As/Close continuation/ledger。直接Workspace owner将Exit plan shape/coverage错误返回`EXIT_PLAN_INVALID`，将wrong kind、decision/operation/workspace/owner identity、相关owner revision、reservation/source observation、已消费token或旧task/dependency observation返回`OPERATION_STALE`，均不调用ProjectSession/Core；Router在进入owner前识别出的wrong token/purpose/payload仍使用§11.4既有continuation rejection。纯payload shape/coverage错误不消费仍fresh token，允许修正完整plan后重试；cross-operation、stale owner、consumed replay会消费或确认token已经消费，不得复活旧operation。若claim前existing operation或task observation合法变化/terminal，owner消费旧Exit token并fresh重读：仍有dirty/dependency/task则发布replacement decision/continuation，已无三者则直接进入无decision的EXITING路径。若tab/session/runtime identity在Exit门禁之外发生本不可能的替换，或Exit试图重绑原Close ledger，则进入invariant/quarantine，不伪装普通stale。outer `workspace_commands`可以包装owner result，但Workspace不导入`workspace_commands`，ProjectSession更不得导入Workspace lifecycle类型。

每个continuation由同一个Workspace registry执行single-flight `AVAILABLE -> CLAIMED -> CONSUMED`。同一token并发resume只有一个claim；其他调用得到typed in-flight/stale拒绝且零副作用。完整plan首次通过验证并取得claim后，旧decision token即被消费，选择与progress写入owner-internal journal，并原子生成一枚不同identity的execution Return token；journal只引用existing `owner_operation_id`，不复制其state、continuation或retirement ledger。execution Return token被用户claim后立即从delivery移除，仅以`continuation_claimed=True`公开等待当前Save terminal；任何replay都不能再次请求Return。Save失败、existing operation terminal或其他合法freshness变化只在当前已admit Save terminal后的安全resolution point通过replacement decision/new plan continuation继续；若只剩Wait则复用同一execution Return continuation identity。已消费token replay永远不能重复Save、task action、existing operation terminal或window effect。

`Workspace`相关准确入口为：

```python
class Workspace:
    def new_project(
        self,
        request: NewWorkspaceProjectRequest,
    ) -> WorkspaceLifecycleResult: ...

    def open_project(
        self,
        request: OpenWorkspaceProjectRequest,
    ) -> WorkspaceLifecycleResult: ...

    def continue_lifecycle(
        self,
        request: ContinueWorkspaceLifecycleRequest,
    ) -> WorkspaceLifecycleResult: ...

    def get_project_session(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
    ) -> ProjectSession: ...

    def save_project(
        self,
        request: SaveWorkspaceProjectRequest,
    ) -> WorkspaceLifecycleResult: ...

    def save_project_as(
        self,
        request: SaveWorkspaceProjectAsRequest,
    ) -> WorkspaceLifecycleResult: ...

    def close_tab(
        self,
        request: CloseProjectTabRequest,
    ) -> WorkspaceLifecycleResult: ...

    def exit_workspace(
        self,
        request: ExitWorkspaceRequest,
    ) -> WorkspaceLifecycleResult: ...
```

`get_project_session`必须同时精确匹配`tab_id + session_id`；unknown tab抛`WorkspaceOperationError(TAB_UNKNOWN)`，session不匹配抛`WorkspaceOperationError(OPERATION_STALE)`且无副作用。它没有默认值、无参数/current版本、按Project id/path/schema查询、fallback或“最近session”。返回的引用identity在tab仍绑定该session时稳定；tab关闭后旧引用只观察自己的terminal owner。

请求准确字段冻结为：

```python
@dataclass(frozen=True, slots=True)
class NewWorkspaceProjectRequest:
    project_name: str
    sequence_name: str
    timeline_name: str
    target: Path
    replace_existing: bool
    program_settings: ProgramSettings
    expected_workspace_revision: int

@dataclass(frozen=True, slots=True)
class OpenWorkspaceProjectRequest:
    path: Path
    expected_workspace_revision: int

@dataclass(frozen=True, slots=True)
class SaveWorkspaceProjectRequest:
    tab_id: EntityId
    session_id: EntityId
    expected_tab_revision: int
    expected_session_revision: int
    expected_project_revision: int

@dataclass(frozen=True, slots=True)
class SaveWorkspaceProjectAsRequest:
    tab_id: EntityId
    session_id: EntityId
    target: Path
    replace_existing: bool
    expected_tab_revision: int
    expected_session_revision: int
    expected_project_revision: int

@dataclass(frozen=True, slots=True)
class CloseProjectTabRequest:
    tab_id: EntityId
    session_id: EntityId
    expected_workspace_revision: int
    expected_tab_revision: int
    expected_session_revision: int
    expected_runtime_id: EntityId
    expected_runtime_revision: int
    expected_runtime_generation: int

@dataclass(frozen=True, slots=True)
class ExitWorkspaceRequest:
    expected_workspace_revision: int
```

New的`project_name/sequence_name/timeline_name`都必须是非空且已去除首尾空白的字符串（`value == value.strip()`）；Workspace只验证、不改写。Qt调用方必须先取得用户确认的规范绝对`.movix` target，再显式构造`project_name = target.stem`、`sequence_name = "Program"`、`timeline_name = "Timeline"`；target stem不满足既有非空、trimmed验证时在request构造和任何文件/tab副作用前拒绝。该规则只固定Qt New调用方的输入产生方式：PS-I1、Workspace与Core仍不得从path、默认值或彼此名称推导、补齐或改写这些字段。`target`必须是规范绝对`.movix` path，`replace_existing`必须显式，`program_settings`必须是完整且已通过Core验证的`ProgramSettings`；不得接收单独edit rate/canvas字段、dict或`object`。Open只接path和调用方观察到的Workspace revision；调用方不得预读文件、提交schema/source kind、main Timeline或可选migration intent，v0.3 Open保留文件内的持久Project名称而不按path重命名。

New/Open/Close/Exit初始请求中的`expected_workspace_revision`只用于创建operation前的Workspace topology/admission门禁，不复制进`WorkspaceLifecycleContinuation`。初始请求成功进入operation后，continuation的freshness由前述exact operation/decision与实际依赖owner决定。`ExitWorkspaceRequest`不携带tab、existing operation或task payload；Workspace在一次admission中自行冻结全体tab、ProjectSession lifecycle dependency与active task observation。

所有identity生成责任固定如下：调用方不为New/Open传`operation_id/tab_id/session_id/runtime_id/project_id/sequence_id/graph_id`。Workspace owner-internal identity seam在真正需要operation时生成`operation_id`，在candidate staging前生成app `tab_id/session_id/runtime_id`；New准确调用Accepted Core create边界`Project.create(name=request.project_name, sequence_name=request.sequence_name, timeline_name=request.timeline_name, program_settings=request.program_settings)`，不传三个可选Core ID，由Core Project creation owner生成`project_id/sequence_id/graph_id`。New成功tab的display name来自该新Project持久`name`；Open v0.3保留文件中的Core IDs与持久名称，Save As只改变publication path/baseline而不重命名Project；legacy Open由`LegacyMigrationDecision`提供owner预分配或源graph约束的`sequence_id/timeline_id`，continue时提交的`ProjectMigrationIntent`必须逐值匹配decision，不能自行换ID或套用Qt New的名称。所有identity在一次Workspace生命周期内不复用；失败candidate的ID永久退休但不进入公开tab。

Open先inspect/reserve/load并读取schema。v0.3直接形成candidate；v0.1/v0.2只完成legacy shape/materialization和零/单/多Timeline分类，不迁移。零/单Timeline返回`PENDING + DECISION_REQUIRED + LegacyMigrationDecision + WorkspaceLifecycleContinuation`；调用方在`ContinueWorkspaceLifecycleRequest.migration_intent`中提供完整`ProjectMigrationIntent`，其中mode和IDs必须匹配decision，sequence name、CREATE_EMPTY_GRAPH的timeline name及完整ProgramSettings由用户/产品明确给出。Workspace fresh验证continuation/reservation/source observation后，把intent原样交给Core `migrate_legacy_project()`并只消费`ProjectMigrationResult`。Cancel释放reservation/raw candidate并消费token；成功migration也消费token。合法相关但被DTO/typed Core migration拒绝的payload返回同operation ID的`REJECTED`且不消费原continuation，调用方只有在source observation/reservation仍fresh时才能用原token修正intent或Cancel；correlation/source stale则消费token并释放operation。多Timeline不提供continuation，直接返回Core typed unsupported error。整个流程不得读取main、数组第一项或Timeline rate来自动构造intent；decision中观察到的source edit rate只供明确选择和Core最终验证。

Save/Save As不检查无关`workspace_revision`，故B标签变化和current切换不使A保存stale；它们检查exact tab/session/project状态与path lease。Save As target无效、被另一tab拥有、已被其他operation reservation或identity改变，均在ProjectSession admission前返回对应`WorkspaceOperationError`，不创建ProjectSession operation/error；进入合法session operation后才在`WorkspaceLifecycleResult.project_session_result`携带inner结果。Close会改变topology/current并协同runtime，故声明其实际依赖的Workspace/tab/session/runtime revisions。初始Close request不携带decision；缺少dirty/task决定时由Workspace返回`PENDING + DECISION_REQUIRED`及exact typed decision/continuation，后续用户决定只走`continue_lifecycle()`，不重新调用`close_tab()`或把current解析为target。决定已接受而child尚未terminal时返回`PENDING + CHILD_TERMINAL`，不再产生decision或continuation；只有该Workspace close operation按§6.7持有的exact retired-generation terminal capability（匹配原`operation_id`、runtime generation、child operation/job及可选lease）可在匹配child terminal到达时继续内部teardown，调用方不得轮询、重放continuation或提交新的用户决定。Exit继续由§6.8的Workspace aggregate transaction拥有：一次冻结全部tab及每tabProjectSession lifecycle/runtime/task observation；只对没有existing dependency的stable dirty tab复用同一Save入口，既有Save/Save As/Close只等待原owner terminal。任一Exit-owned Save失败只影响该exact tab，已经成功Save的tab保持clean，不虚构跨文件回滚。

#### 12.5.3 唯一owner-internal staged factory

准确factory只存在于`movix.app.project_session` owner module：

```python
@dataclass(frozen=True, slots=True)
class _StageProjectSessionRequest:
    operation_id: EntityId
    session_id: EntityId
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot
    source_kind: DocumentSourceKind
    source_schema: str
    path: Path
    saved_baseline: ProjectSemanticSnapshot | None

def _stage_project_session(
    request: _StageProjectSessionRequest,
    /,
) -> _StagedProjectSession: ...

class _StagedProjectSession:
    @property
    def session(self) -> ProjectSession: ...
    def _consume_for_workspace_commit(
        self,
        *,
        operation_id: EntityId,
    ) -> _ProjectSessionPublication: ...
    def discard(self, *, operation_id: EntityId) -> None: ...
```

它不是可注册factory、Protocol registry或公开constructor。只有Workspace New/Open operation owner可以调用；不按schema、feature flag或环境选择实现。factory只做纯内存校验/隔离和owner装配：验证完整目标Project与Core snapshot相等；baseline非None时也必须是合法Core snapshot；dirty只由`semantic_snapshot != saved_baseline`计算，baseline=None固定dirty。随后创建初始空history/cursor 0/project revision 0/session revision 0、唯一stable editing façade和不可见published state。它不接收可独立撒谎的dirty boolean，不inspect/reserve path、不读写文件、不创建Runtime/Qt/Preview/Export。

成功返回的`_StagedProjectSession`仍不可被`Workspace.observe()`、`get_project_session()`、Router或Qt取得。Workspace operation强持有staged handle和reservation；所有取消、load/validation/publication失败及final guard stale都由该operation在释放reservation后调用`discard()`。discard幂等地terminalize façade、释放可写Project/history并清除临时内存，不删除用户文件或扫描其他operation temp。只有Workspace已准备好不可失败的tab/registry/runtime组合commit后，才在该临界区调用`_consume_for_workspace_commit()`一次；成功结果直接进入该tab record，handle失去处置权。重复、cross-operation consume是composition invariant，不退化为新session。

New与Open传入矩阵固定为：

| 来源 | `project` / `semantic_snapshot` | source/path/schema | baseline/history/dirty |
| --- | --- | --- | --- |
| New | 已完整创建并验证的目标Project；Core唯一v0.3 snapshot | `CANONICAL`、规范`.movix` target、`movix.project.v0.3` | verified首次publication使用的同一snapshot作为baseline；空history；false |
| canonical Open | v0.3 reader返回的完整目标Project及其Core snapshot | `CANONICAL`、打开的canonical path、v0.3 | snapshot作为baseline；空history；false |
| legacy Open | **只消费**`ProjectMigrationResult.project`及其Core snapshot | `LEGACY`、原source path、`result.source_schema` | 迁移后目标snapshot作为内存baseline；空history；false；普通Save要求Save As |
| future Recovery | 完整目标Project及Core snapshot | `RECOVERED`、recovery source schema/path | baseline=None；空history；true；不由本批实现 |

legacy Open的Workspace/storage层只能把调用方显式提供且已验证的`ProjectMigrationIntent`交给Core，随后消费`ProjectMigrationResult`。不得读取`main_timeline_id`、数组第一项、Timeline `edit_rate`、文件名或schema来猜Sequence/graph/ProgramSettings；零/多Timeline与intent不匹配直接使用Core typed migration error，candidate不进入factory。

#### 12.5.4 stable editing façade与单一commit gate

`ProjectSession.editing`在同一session生命周期内使用object identity返回同一个`ProjectEditSession` façade。execute/undo/redo先经session status/identity门禁，再从唯一published state捕获exact internal state identity，锁外用`movix.editing`纯准备candidate，回到同一gate完成final exact guard和一次state引用替换。成功Project mutation同时替换Project/history/snapshot/dirty并推进project/session revision；NO_OP、取消、stale、conflict或Core失败不替换任何Project/history部分。

Save进入`SAVING`本身就是published state replacement：它冻结exact Project、Core snapshot、history/baseline/path/source与internal state identity，关闭持久mutation gate并推进session projection。任何在Save前prepare但尚未commit的edit，都会因base state identity失配返回`PROJECT_STALE`；不得因为Project revision没有变化而误接受。Save完成或失败再发布新的READY state。façade identity不因这些replacement改变，也不保存一份待同步的状态。

Close terminal publication顺序固定为：从exact active state投影最后editing observation；关闭普通mutation acceptance；在Workspace组合commit中发布ProjectSession `CLOSED`及façade terminal observation并移除tab/session绑定；释放可写Project/history。旧façade的observe/execute/undo/redo以后都经旧owner port返回同一terminal observation，mutation结果为`REJECTED + SESSION_STALE`。Close prepare取消或失败仍回READY，不产生terminal副本；进入不可回退CLOSING后不得复活READY。

#### 12.5.5 Save、Save As与Close状态矩阵

| 请求与起始状态 | 结果 | Project/history/baseline/path | 状态与错误 |
| --- | --- | --- | --- |
| Save，READY + clean `CANONICAL/LEGACY/RECOVERED` | `NO_OP` | 全部不变；不创建operation、不做I/O | READY；outer与inner result的`operation_id=None`，不写error/revision |
| Save，READY + dirty canonical | verified publication成功 | Project/history/project revision不变；baseline=current snapshot；dirty=false；path/source不变 | `COMMITTED`，READY |
| Save，READY + legacy/recovered且需要写入 | `REJECTED + SAVE_AS_REQUIRED` | 全部不变，不写源文件 | READY；session error可观察 |
| Save As，target与本tab当前identity相同 | 按普通Save | 不建第二claim | 同普通Save |
| Save As，合法新target且成功 | `COMMITTED` | Project/history/project revision不变；baseline=current snapshot；path切target；source=`CANONICAL`、schema=v0.3、dirty=false | READY；registry与session同一组合commit |
| Save/Save As在external publication前取消、stale、plan mismatch，或outcome明确`NOT_PUBLISHED` | `CANCELLED`或`REJECTED` | Project/history/baseline/dirty/path、旧registry claim及既有可靠文件全部不变；Save As reservation释放 | READY；只允许对应error/operation投影变化 |
| external publication后actual receipt/identity/composition矛盾或outcome unknown | invariant/quarantine，不是普通lifecycle result失败 | Project/history/baseline/path不得猜测推进或回滚；可靠文件已改变或未知；reservation保守隔离 | Workspace diagnostic/quarantine；禁止`RECEIPT_MISMATCH`、自动重试或“文件未变”文案 |
| 任何Save/Save As在非READY、wrong session/revision或已有operation | `REJECTED` | 无I/O、无领域变化 | exact typed error；不重定向current |
| Close prepare缺dirty/task决定 | outer `WorkspaceLifecycleResult(PENDING, pending_kind=DECISION_REQUIRED)` | 全部不变 | CLOSE_PREPARING；同一result返回exact typed decision + Workspace-owned continuation；ProjectSession inner result没有PENDING |
| Close prepare Cancel/Return或Save失败/取消 | `CANCELLED`或`REJECTED` | tab/session/runtime继续存在；Save失败保持原dirty/path | 回READY；不terminalize façade |
| Close已接受但child未terminal | outer `WorkspaceLifecycleResult(PENDING, pending_kind=CHILD_TERMINAL)` | Project/history仍由旧owner持有但mutation gate关闭 | CLOSING；decision/continuation均None；只由exact operation绑定的匹配child terminal继续剩余teardown |
| Close全部terminal并commit | `COMMITTED` | tab/path claim移除；可写Project/history释放 | CLOSED terminal observation；Workspace选择相邻current |

Exit aggregate的封闭状态/result矩阵为：

| admission / progress | 合法outer result | Workspace与tab结果 | consumption / 下一步 |
| --- | --- | --- | --- |
| expected revision stale、Workspace非ACTIVE或存在冲突中的New/Open topology operation | `REJECTED + exact OPERATION_STALE/OPERATION_ACTIVE/EXIT_IN_PROGRESS` | 不创建Exit operation、不改变任何tab | 已有Save/Save As/Close与active Export/AI/media明确不属于该拒绝条件 |
| ACTIVE收到fresh Exit，存在dirty、existing lifecycle dependency或active task | `PENDING + DECISION_REQUIRED + ExitAggregateDecision + EXIT_APPLICATION continuation` | 原子进入EXIT_PREPARING；全部tab保留；`exit_delivery`逐值投影同一决定；existing operation继续原owner | operation/decision token为AVAILABLE；完整计划前零**新增Exit-owned**副作用 |
| ACTIVE收到fresh Exit，不存在dirty、existing dependency或active task | child尚未terminal时`PENDING + CHILD_TERMINAL`；零tab/child时`COMMITTED` | 直接原子进入EXITING并投影无continuation CHILD_TERMINAL；无child时CLOSED并投影COMMITTED | 不构造空decision；不可回退路径无continuation |
| `cancel=True`且plan payload全None；当前没有已admit Exit-owned Save | `CANCELLED` | EXIT_PREPARING→ACTIVE；`exit_delivery=None`；全部尚存tab保留；partial成功Save保持clean | exact plan/execution/wait token CONSUMED；不执行后续Exit-owned Save/Discard/task/teardown；既有Save/Save As/Close继续原owner |
| plan漏项、重复、额外项、cross-tab或wrong action（含lifecycle item） | `REJECTED + EXIT_PLAN_INVALID` | EXIT_PREPARING及所有owner truth不变；error只在result返回，不写`WorkspaceState.operation_error` | fresh token回AVAILABLE；可提交修正后的完整plan；不触发新增Exit-owned副作用 |
| wrong workspace/operation/decision、stale owner或consumed replay | `REJECTED + OPERATION_STALE` | 不改变任何Project/tab/task；error只在result返回 | token消费或已消费；不能用该token继续；若只是合法observation变化则改走下一行 |
| claim前existing operation terminal或active task/attention合法变化 | fresh全集仍有dirty/dependency/task时为`PENDING + DECISION_REQUIRED + fresh ExitAggregateDecision/continuation`；已无待决定/等待项时按无decision路径进入EXITING | Save terminal后用最终baseline判断dirty；Close terminal后tab可能已由原Close移除；同一次Workspace publication写入exact `exit_delivery`；current不改变origin | 旧Exit token CONSUMED；replacement新token AVAILABLE；原operation token/ledger不迁移，零重复Save/close |
| 完整计划首次验证并claim | 原`exit_plan` invocation保持in-flight，不返回中间result | 仍为EXIT_PREPARING；delivery为`PENDING + EXIT_EXECUTION`、无decision并公开AVAILABLE execution Return token；phase=PREPARING | 原plan token CONSUMED；journal与新execution token同一次publication；首个Save/Discard/EXITING副作用前可由`observe()`取得 |
| Exit-owned Save admission及freeze/prepare | 并发observe为`PENDING + EXIT_EXECUTION`；不为纯prepare另造result | exact tab/session进入SAVING且全部tab保留；delivery保留AVAILABLE execution Return token；phase=PREPARING | admission publication +1；clone/snapshot/storage prepare锁外且revision +0 |
| Exit-owned Save external publication进行中 | 并发observe为`PENDING + EXIT_EXECUTION` | phase=PUBLISHING；delivery仍公开AVAILABLE execution Return token | 取得exact publication调用权的phase publication +1；锁外publish期间+0 |
| B Save已admit时A existing dependency普通terminal | A原invocation严格按Save/Save As/Close矩阵返回；不产生Exit result | 同一A publication更新fresh tab/journal；B owner/phase与execution token AVAILABLE/CLAIMED状态逐值不变 | A terminal+journal合并+1；replacement/Wait/EXITING延迟到B terminal |
| B Save已admit时A existing dependency quarantine | 沿A原operation invariant/quarantine，无普通result | 消费全部Exit token、delivery=None；B继续exact terminal且不得重复admit/cancel | A quarantine首次公开+1；B terminal另按真实变化+1且不生成ordinary Exit result |
| Save进行中`cancel=True`先claim execution Return token | `PENDING + CHILD_TERMINAL`，decision/continuation/error/inner result均None | 保持EXIT_PREPARING及当前Save；delivery `continuation_claimed=True`且不暴露token | Return intent +1；不取消当前Save，不开始后续动作；replay +0 |
| 某tab Save成功且没有Return intent | 若后续步骤尚在本次调用中则不单独返回；公开state为`PENDING + EXIT_EXECUTION` | 该ProjectSession按Save矩阵变clean；tab仍存在；phase恢复PREPARING，execution Return token仍AVAILABLE | terminal/completed/boundary同一次+1；下一Save admission必须是后续独立publication |
| 某tab Save失败或`SAVE_AS_REQUIRED`且没有Return intent | `PENDING + DECISION_REQUIRED + replacement decision/continuation + exact error`；失败inner operation存在时带匹配`project_session_result` | 仍为EXIT_PREPARING；成功tab clean，失败tab dirty/error，未处理tab不变 | execution Return token被消费；replacement要求当前全集；可retry、adjust或Return |
| 当前Save普通terminal且Return intent已claim | 负责plan execution的调用最终`CANCELLED`；先前Return调用已返回`PENDING + CHILD_TERMINAL` | 先按Save terminal提交真实clean或dirty/error，再同一publication回ACTIVE并令delivery=None | terminal与Return completion合并+1；不发布replacement，不开始后续Save/Discard/task/EXITING |
| B普通terminal并折叠execution期间A terminal | 没有CLAIMED Return时，B成功按fresh全集形成replacement、复用同token的Wait或pre-EXITING boundary，B NOT_PUBLISHED固定replacement；已有CLAIMED Return时按下一行回ACTIVE | A final事实与B terminal同时进入该result/state；A原error不复制，B普通failure按Exit Save特例携带exact error/inner result | B terminal与唯一resolution合并+1；Wait不得创建新continuation identity |
| 计划含Wait且对应task或existing lifecycle dependency仍active | `PENDING + CHILD_TERMINAL + Return-only EXIT_APPLICATION continuation` | 仍为EXIT_PREPARING；`exit_delivery`公开同一Return-only continuation；existing operation/task继续归原owner | exact terminal后fresh replacement或进入EXITING；Return仍可用；不得轮询重放plan或接管原continuation |
| existing Save/Save As dependency发生`OUTCOME_UNKNOWN`或PUBLISHED后矛盾 | **不得构造replacement或普通失败result** | 沿原operation进入同一Workspace invariant/quarantine；不猜baseline/dirty/path | Exit token与原reservation保守隔离；禁止Return、retry、Discard或接管publication |
| partial成功、Wait或execution quiescent boundary整体Return | `CANCELLED` | EXIT_PREPARING→ACTIVE；所有尚存tab保留；已发布Save保持clean | 停止后续Exit动作，不撤销publication，不发送未发送的task action；existing operation继续 |
| 所有Save成功、existing dependency与Wait task均terminal，或plan只有Discard | acceptance前公开`PENDING + EXIT_EXECUTION + Return-only continuation`；acceptance后child尚未terminal为`PENDING + CHILD_TERMINAL` | 先保留EXIT_PREPARING/PREPARING safe boundary；acceptance再原子进入EXITING并关闭普通接受域 | Return与acceptance竞争同一execution token；acceptance先胜才消费Return能力并+1，随后冻结capability/发送task action/teardown |
| EXITING收到exact child terminal | 外部请求不产生新decision；operation observation仍为`PENDING + CHILD_TERMINAL` | 保留全部tab identity并只推进剩余terminal progress；delivery保持同一operation correlation | continuation=None；late/cross-generation callback零副作用 |
| 全部child terminal与claim安全释放 | `COMMITTED` | 一次最终组合提交移除全部tab/current并令Workspace=CLOSED；delivery转为COMMITTED | terminal window-close授权effect最多产生一次；operation不可重放，terminal delivery只读保留 |
| `PUBLISHED`后composition矛盾或`OUTCOME_UNKNOWN` | **不得合法构造普通`WorkspaceLifecycleResult`失败** | 进入Workspace invariant/quarantine，保守保留owner/reservation与诊断相关性 | 禁止回ACTIVE、普通retry、Discard或伪报文件未变；由diagnostic/recovery后继处置 |

该矩阵不改变Legacy migration或单标签Close的既有result分支。特别是Close的`PENDING + CHILD_TERMINAL`仍无continuation；Exit在可回退`EXIT_PREPARING`的decision、execution或Wait边界才可能携带AVAILABLE continuation，执行中Return已claim时明确不携带token。Exit Save直接复用exact ProjectSession Save admission/publication/terminal矩阵；进入Exit前已存在的Save/Save As/Close始终保留原operation与retirement owner，不定义第二Save/Close实现、第二dirty或第二path truth。

##### Exit plan execution与Return伪代码

执行中公开状态必须等价于以下顺序；所有`publish_*`都在Workspace gate内完成，所有clone/snapshot/storage调用都在锁外：

```python
def execute_claimed_exit(plan_continuation, normalized_plan):
    with workspace_gate:
        claim_and_consume(plan_continuation)  # AVAILABLE -> CLAIMED -> CONSUMED
        journal = install_execution_journal(normalized_plan)
        return_continuation = new_return_only_exit_continuation()
        publish_exit_delivery(
            PENDING, EXIT_EXECUTION, decision=None,
            continuation=return_continuation,
            continuation_claimed=False,
            operation_phase=PREPARING,
            workspace_revision_delta=1,
        )

    for save_step in normalized_save_steps:
        with workspace_gate_then_exact_project_session_gate:
            if cancellation_result := committed_quiescent_return_result():
                return cancellation_result  # 同一immutable result；revision +0
            admit_exact_child_save(save_step)
            publish_save_admission_and_exit_progress_once()  # revision +1

        prepared = freeze_clone_snapshot_and_prepare_storage_outside_locks(save_step)

        with workspace_gate_then_exact_project_session_gate:
            validate_final_prepublication_guard(prepared)
            claim_exact_external_publication_right(prepared)
            publish_operation_phase(PUBLISHING)  # revision +1

        outcome = publish_prepared_outside_locks(prepared)  # observe/revision +0

        with workspace_gate_then_exact_project_session_gate:
            terminal = commit_exact_save_terminal(outcome)
            if terminal_requires_quarantine(terminal):
                consume_all_return_capability_and_quarantine()
            elif return_continuation_is_claimed():
                cancellation_result = publish_terminal_and_active_return_once()
                complete_inflight_plan_with(cancellation_result)  # revision +0
                return cancellation_result
            elif terminal_is_ordinary_failure(terminal):
                consume(return_continuation)
                publish_terminal_and_replacement_once()  # revision +1
                return PENDING_DECISION_REQUIRED
            else:
                mark_completed(save_step)
                publish_terminal_and_next_preparing_boundary_once()  # revision +1

    with workspace_gate:
        # 最后Save terminal已发布边界；只有Discard时plan claim就是该边界
        if cancellation_result := committed_quiescent_return_result():
            return cancellation_result  # Return invocation已发布；revision +0
        claim_and_consume_for_exiting_acceptance(return_continuation)
        pending_result = publish_exiting_acceptance_once()  # revision +1
        schedule_exact_child_terminal_progress_after_gate()
        return pending_result  # PENDING + CHILD_TERMINAL；不等待teardown
```

```python
def request_return_during_exit(return_continuation):
    with workspace_gate:
        claim_exact_available_token(return_continuation)
        if no_exit_owned_save_is_admitted():
            cancellation_result = publish_active_cancelled_once()  # revision +1
            complete_inflight_plan_with(cancellation_result)  # revision +0
            return cancellation_result
        publish_exit_delivery(
            PENDING, CHILD_TERMINAL, decision=None,
            continuation=None,
            continuation_claimed=True,
            operation_phase=current_preparing_or_publishing_phase,
            workspace_revision_delta=1,
        )
        return PENDING_CHILD_TERMINAL
```

plan token、execution Return token与replacement token具有不同continuation identity，但都属于同一Exit operation和同一个Workspace registry。任何时刻最多一枚对调用方AVAILABLE；claim后delivery不再携带其identity。Return与Save terminal/下一Save admission/EXITING acceptance均由同一Workspace gate决定先后，replay只返回fresh state且revision为0。

quiescent Return与仍in-flight的原`exit_plan` invocation采用同一Workspace-owned completion fan-out，不增加公开result DTO或第二ledger。准确双结果矩阵为：

| gate顺序 | Return invocation结果 | 原`exit_plan` invocation最终结果 | 两个result的WorkspaceState | revision与后续 |
| --- | --- | --- | --- | --- |
| 两个Exit-owned Save之间，Return先胜 | `CANCELLED`，同一Exit operation ID，无pending/decision/continuation/error | `CANCELLED`，字段与Return结果相同；这是已在途plan claim的completion，不是token replay | 两者逐值携带Return publication产生的同一immutable `ACTIVE + exit_delivery=None` snapshot | 只有Return invocation提交+1；plan executor只读取已提交completion并+0；下一Save零admission |
| Discard-only boundary，Return先胜 | 同上`CANCELLED` | 同上`CANCELLED` | 两者携带同一ACTIVE snapshot；全部tab/dirty保持，Discard尚未生效 | 只有Return invocation+1；plan executor+0；零Discard/teardown/terminal effect |
| EXITING acceptance先胜 | `REJECTED + OPERATION_STALE`，无decision/continuation，exact typed error | acceptance调用立即返回`PENDING + CHILD_TERMINAL`，无decision/continuation/error | plan结果携带acceptance产生的exact EXITING snapshot；Return rejection携带其取得gate时的fresh EXITING或更晚CLOSED snapshot，revision不得早于plan snapshot | acceptance +1；Return rejection +0；child progress随后按既有矩阵，terminal window effect仍最多一次 |

只有已经持有owner-internal claimed-plan handle且仍在执行的原invocation可以接收同一CANCELLED completion；旧plan token、旧execution token、第二Return或任意后到replay仍必须`REJECTED + OPERATION_STALE`。因此两个CANCELLED result不是两次Cancel publication，不创建第二terminal receipt，也不得触发`WorkspaceInvariantError`。acceptance一旦提交就不存在CANCELLED分支；失败竞争者固定为REJECTED而不是“晚到Cancel成功”。

##### existing lifecycle terminal后的唯一公共交付

唯一机制是前述`WorkspaceState.exit_delivery`，不增加`observe_exit()`、result side channel、第二continuation registry或携带truth的push event。existing operation terminal的组合publication必须等价于下列伪代码；“publish once”包含原operation的Workspace terminal摘要和Exit dependency/progress/delivery，故`workspace_revision`只推进一次：

```python
def commit_existing_terminal_and_advance_exit(exact_terminal):
    with workspace_gate_then_exact_project_session_gate:
        terminal_commit = original_owner.commit_exact_terminal(exact_terminal)
        # ordinary result仍由Save/Save As/Close owner及其ledger定义
        if matching_exit_dependency_exists(terminal_commit.operation_id):
            fresh = observe_all_tabs_and_owner_dependencies()
            if original_owner_requires_quarantine(terminal_commit):
                consume_all_exit_continuations()
                enter_same_quarantine_without_ordinary_delivery()
            elif exit_owned_save_is_already_admitted():
                record_dependency_terminal_and_fresh_facts(fresh)
                # 不消费/替换execution Return token；不改变B owner/phase
                defer_exit_resolution_until_current_save_terminal()
            elif fresh.requires_decision_or_wait:
                consume_exact_wait_continuation()
                decision, continuation = install_fresh_replacement(fresh)
                exit_delivery = ExitLifecycleDelivery(
                    workspace_id, exit_operation_id, PENDING,
                    DECISION_REQUIRED, decision, continuation,
                )
            else:
                consume_exact_wait_continuation()
                enter_exiting_and_consume_return_capability()
                exit_delivery = ExitLifecycleDelivery(
                    workspace_id, exit_operation_id, PENDING,
                    CHILD_TERMINAL, None, None,
                )
        publish_once(workspace_revision_plus_one)
        if original_owner_requires_quarantine(terminal_commit):
            return report_original_invariant_without_lifecycle_result()
        original_result = terminal_commit.require_ordinary_result()
        return original_result.with_workspace_state(observe_locked())
```

execution期间A terminal被延迟后，B terminal必须由同一个组合gate执行唯一resolution：

```python
def commit_exit_owned_save_terminal_and_resolve(terminal):
    with workspace_gate_then_exact_project_session_gate:
        child_commit = commit_exact_exit_owned_save_terminal(terminal)
        fresh = fold_deferred_dependency_facts_and_all_tabs()
        if exit_journal_is_quarantined() or terminal_requires_quarantine(child_commit):
            consume_all_exit_continuations()
            keep_or_enter_quarantine_without_ordinary_delivery()
            publish_child_terminal_truth_once()
            return report_exit_invariant_without_lifecycle_result()
        child_result = child_commit.require_ordinary_result()
        if execution_return_is_claimed():
            cancellation_result = publish_child_terminal_and_active_return_once()
            complete_inflight_plan_with(cancellation_result)
            return cancellation_result
        elif child_result_is_ordinary_failure(child_result) or fresh.requires_decision:
            consume(execution_return_continuation)
            return publish_child_terminal_and_replacement_once(fresh)
        elif fresh.has_remaining_dependency_or_wait_task:
            # 唯一选择：复用同一execution Return continuation identity
            return publish_child_terminal_and_wait_once(
                continuation=execution_return_continuation,
                operation_phase=WAITING_FOR_TASK,
            )
        else:
            publish_child_terminal_and_pre_exiting_boundary_once(
                continuation=execution_return_continuation,
                operation_phase=PREPARING,
            )
            return continue_to_acceptance_or_quiescent_return_race()
```

A existing dependency与B Exit-owned Save的封闭矩阵为：

| A exact terminal | A原invocation结果及其WorkspaceState | B仍执行时的Exit delivery/token | B terminal后的唯一Exit结果 | revision |
| --- | --- | --- | --- | --- |
| Save/Save As成功 | A按原矩阵`COMMITTED`；state显示fresh clean/path/source及B仍SAVING | 保持B的EXIT_EXECUTION phase；AVAILABLE token原identity不变，或CLAIMED继续隐藏 | B成功后按fresh全集转Wait/replacement/pre-EXITING；B NOT_PUBLISHED发布含A fresh事实的replacement | A terminal+journal同一次+1；B terminal+最终选择同一次另+1 |
| Save/Save As普通失败或取消 | A按原矩阵`REJECTED/CANCELLED`及exact error/inner result；state显示A dirty/error、B仍SAVING | 同上，不因A failure创建replacement token | B成功或NOT_PUBLISHED后发布包含A dirty及B final事实的replacement；A error不复制进delivery | A +1；B +1；replacement不另加 |
| Close取消 | A原Close `CANCELLED`，tab仍在且fresh dirty/task可见 | 同一execution token/claim状态不变，B owner不变 | B普通terminal后A仍需决定则replacement；否则按fresh全集转Wait/pre-EXITING | A +1；B +1 |
| Close成功移除tab | A原Close `COMMITTED`，A已由原owner移除；result state仍显示B执行中的same delivery | 同一execution token/claim状态不变 | B普通terminal后的fresh decision不得再含A；只剩dependency/task则Wait，均安全则pre-EXITING | A final+journal合并+1；B terminal+选择另+1 |
| A `OUTCOME_UNKNOWN`或PUBLISHED后矛盾 | 沿A原operation invariant/quarantine；不构造普通result | 立刻消费execution token并令delivery=None；B已admit Save继续exact terminal | B任何普通terminal只提交自身truth并保持quarantine；B OUTCOME_UNKNOWN继续同一quarantine；无replacement/Wait/ACTIVE | A quarantine首次公开+1；B真实terminal progress另+1；replay为0 |

若A terminal publication时execution Return token为AVAILABLE，它在A result的state中仍以同一identity出现；若已CLAIMED，A result的state仍为`continuation=None + continuation_claimed=True`。A terminal绝不把CLAIMED恢复AVAILABLE。B普通terminal后CLAIMED Return优先于普通replacement/Wait/pre-EXITING并完成ACTIVE；任一A/B quarantine则优先于Return。current切换只推进其自身Workspace publication，不能改变A original operation、B child Save或Exit continuation origin，也不能触发上述resolution。

`observe_all_tabs_and_owner_dependencies()`必须fresh读取最终ProjectSession status/baseline/dirty/path/source、tab/session/runtime identity与当前task observation；不得读取terminal前冻结的dirty来猜结果。所有clone、snapshot、storage、文件I/O和外部task调用仍在Workspace lock外；上段gate只组合已经准备且不会失败的owner pointer swap与Workspace投影。若原terminal本身不产生Workspace publication，或没有matching waiting Exit，则不得仅为无变化读取推进revision。

公开可达性的反向证明如下：

| 场景 | 原operation顶层result | 同一revision的`workspace_state.exit_delivery` | 调用方下一步 |
| --- | --- | --- | --- |
| existing Save成功后仍有其他dirty tab | 原Save `COMMITTED`及其exact inner result | `PENDING + DECISION_REQUIRED`，decision含全部fresh tab；已成功tab为clean且无plan item | 呈现replacement；只提交新token，不重复Save成功tab |
| existing Save明确失败/`NOT_PUBLISHED` | 原Save `REJECTED`及exact error/inner result | `PENDING + DECISION_REQUIRED`，失败tab仍dirty并与其他待处理项完整汇总；delivery不复制error | 原调用方显示其Save error并呈现replacement；其他observer从tab attention与replacement继续 |
| existing Save As成功并切换path | 原Save As `COMMITTED`，registry/path组合commit已完成 | replacement使用fresh canonical path/source/baseline；或无待处理项时为EXITING CHILD_TERMINAL | 不读取旧path，不重做Save As |
| existing Close取消 | 原Close `CANCELLED`，tab/session/runtime仍在 | replacement重新包含该tab的fresh dirty/dependency/task事实 | 呈现replacement；原Close token/ledger已按其矩阵结束 |
| existing Close成功 | 原Close `COMMITTED`并由原owner移除tab/path claim | replacement不含已移除tab；或直接为EXITING CHILD_TERMINAL | 不迁移Close ledger，不再次Close该tab |
| terminal后无需决定 | 原Save/Save As/Close准确terminal result | `EXITING + PENDING/CHILD_TERMINAL`；若无child并同次完成则`CLOSED + COMMITTED` | 无continuation可调用；只等待/观察terminal close授权 |
| old Wait token replay | `REJECTED + OPERATION_STALE`，顶层无新decision/continuation | 保持当前replacement/EXITING/CLOSED delivery且revision不变 | 可从公开state取得已经存在的当前delivery，但replay不能生成、claim或复活token |
| Return与existing terminal并发 | Return与terminal-side Exit advancement竞争同一AVAILABLE Wait token；原operation terminal本身不参加竞争且永不被Exit取消 | Return先胜：+1提交ACTIVE/delivery=None，原operation随后按自身terminal publication再+1且不再推进Exit；terminal先胜：原terminal与replacement/EXITING合并+1，Return得到stale且+0 | Wait token恰好消费一次；两种顺序都不丢失原terminal、不重复replacement且不把两次独立publication压成一次 |
| A dependency在B Exit-owned Save执行中普通terminal | A原Save/Save As/Close exact result；顶层字段和ledger不变 | A result state继续投影B的EXIT_EXECUTION phase及同一AVAILABLE token，或CLAIMED时无token且claim=true；不提前公开replacement | 等B exact terminal；原plan invocation随后取得唯一replacement、同identity Wait、acceptance result或claimed Return completion |
| A或B在上述交错中quarantine | 无普通lifecycle result；沿发生矛盾的原owner invariant通道 | delivery立即清除且全部Exit token消费；B若已admit仍继续exact terminal | UI只观察Workspace quarantine/diagnostic；不得Return、replacement、Wait或伪造REJECTED |

后续Python实施只应修改`movix.app.workspace` owner：为`WorkspaceLifecyclePendingKind`加入`EXIT_EXECUTION`，为`WorkspaceState`和构造校验加入`ExitLifecycleDelivery.continuation_claimed`，并由`Workspace._observe_locked()`投影；让`Workspace.exit_workspace()`、`Workspace._claim_pending_exit_plan()`、`Workspace._continue_exit()`、`Workspace._continue_exit_plan()`、Exit-owned Save admission/prepare/PUBLISHING/terminal执行路径、`Workspace._install_exit_replacement_locked()`、`Workspace._advance_waiting_exit_dependency_locked()`、`Workspace._wait_for_exit_dependencies()`、`Workspace._accept_and_complete_exit()`及final CLOSED路径维护同一delivery；由claimed-plan owner-internal completion handle把quiescent Return已经提交的同一immutable `CANCELLED` result交付给原plan invocation；并在`Workspace.save_project()`、`Workspace.save_project_as()`与`Workspace.continue_lifecycle()`的原Save/Save As/Close terminal组合publication中返回含该fresh state的原result。不得修改`ProjectSession` result/ledger，不得新增`observe_exit()`或让Router/Qt持有私有token。聚焦测试应扩展向量58、63、70—74、78并新增执行期向量79—89；Legacy migration与单标签Close原矩阵继续做回归。

Save不是history transaction，不追加entry、不移动cursor、不截断redo、不推进`project_revision`。成功只更新baseline、dirty、必要的path/source/schema和session/tab/workspace projection。Save As的path切换不能由ProjectSession先改path、Workspace再改registry，也不能反向；Workspace作为唯一事务协调者获取锁的顺序固定为`Workspace -> exact ProjectSession`，在两个锁都持有时执行已准备好的两个无失败pointer swap，所有notification在释放两个锁后发送。ProjectSession observer必须取得session gate，Workspace observer必须取得Workspace gate，因此任何观察者都看不到一半提交。

所有序列化、temp写入、fsync/durability、path inspection、identity/reservation、plan/receipt构造与验证都在内存commit锁外完成。下列类型准确位于`movix.app.project_storage` owner module，仅作为owner-internal port值，不进入package根公共面；Workspace消费它们，ProjectSession不直接操作文件。可实现的storage协议明确分三层：

```python
@dataclass(frozen=True, slots=True)
class _PrepareProjectPublicationRequest:
    operation_id: EntityId
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot
    target: Path
    replace_existing: bool

@dataclass(frozen=True, slots=True)
class _PreparedProjectPublicationPlan:
    plan_id: EntityId
    operation_id: EntityId
    target: Path
    replace_existing: bool
    snapshot_sha256: str
    byte_count: int
    expected_target_identity: ProjectPathIdentity | None
    temp_artifact_id: EntityId

class _ProjectPublicationDisposition(str, Enum):
    NOT_PUBLISHED = "not_published"
    PUBLISHED = "published"
    OUTCOME_UNKNOWN = "outcome_unknown"

@dataclass(frozen=True, slots=True)
class _ProjectPublicationOutcome:
    plan_id: EntityId
    disposition: _ProjectPublicationDisposition
    receipt: ProjectPublicationReceipt | None
    actual_target_identity: ProjectPathIdentity | None
    error: ProjectStorageError | None

class _PreparedProjectPublicationPort(Protocol):
    def prepare_publication(
        self,
        request: _PrepareProjectPublicationRequest,
    ) -> _PreparedProjectPublicationPlan: ...
    def publish_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> _ProjectPublicationOutcome: ...
    def discard_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> None: ...
```

1. **prepublication plan correlation**：storage只写/验证operation-owned temp，尚未改变可靠target，返回plan。Workspace/ProjectSession在此时校验plan ID、operation、target、replace、snapshot hash、byte count、prepublication identity及final session/path guard。取消、stale、storage failure或plan mismatch只在这一层作为普通`CANCELLED/REJECTED`；`PUBLICATION_PLAN_MISMATCH`也只指这一层，并保证可靠target未改变。
2. **external publication**：全部next memory values已准备、相关mutation/reservation gate已封闭后，storage对exact plan执行一次atomic/no-clobber publication。返回`NOT_PUBLISHED`的ordinary storage error必须保证target未改变；不能证明是否发布时必须返回`OUTCOME_UNKNOWN`，不得伪装成普通failure。
3. **actual receipt**：只有外部publication实际完成后才存在actual `ProjectPublicationReceipt`与fresh `actual_target_identity`。`PUBLISHED`且二者与plan一致时，Workspace立即进入已准备的无失败内存组合commit；从这一刻不再接受用户取消、stale或普通ProjectSession rejection。

Outcome字段矩阵固定为：`NOT_PUBLISHED`要求`receipt=None`、`actual_target_identity=None`、`error`非空；`PUBLISHED`要求receipt与actual identity非空且`error=None`；`OUTCOME_UNKNOWN`要求`receipt=None`且error非空，actual identity只作为不具提交授权的诊断hint。任何其他组合本身就是storage protocol invariant。plan是prepublication correlation，不得冒充receipt；receipt也不得在external publish前预造为成功证据。

`discard_prepared()`只允许用于尚未调用`publish_prepared()`，或已明确返回`NOT_PUBLISHED`的exact plan；它只清理该plan的temp artifact。对`PUBLISHED/OUTCOME_UNKNOWN`调用discard属于protocol violation，不能借清理temp推断或回滚target。

`PUBLISHED`之后actual receipt缺失、plan/operation/target/hash/replace/byte count矛盾、fresh identity无法关联，或prepared内存commit出现composition矛盾，都属于`WorkspaceInvariantError`与quarantine：可靠文件可能已经改变，reservation/owner必须保守保持隔离，结果不得使用普通`ProjectSessionErrorCode`、`ProjectStorageError`或`RECEIPT_MISMATCH`声称文件未变。`OUTCOME_UNKNOWN`同样进入quarantine/diagnostics，不能自动重试publication。只有明确发生在external publication调用前的拒绝，或明确`NOT_PUBLISHED` outcome，才享有“可靠target byte-for-byte不变”的普通失败保证。

Exit只能编排上述同一publication协议，不能建立批量writer或把多文件伪装为原子事务。完整`ExitWorkspacePlan`通过validation与single-flight claim前，由Exit新触发的serialization、temp、identity、storage prepare/publication、task action与teardown调用次数都必须为零；进入Exit前已经admit的Save/Save As继续由原ProjectSession operation完成既有I/O，这不算Exit副作用，Exit不得中止、追加或重复其调用。计划接受后，每个Exit-owned tab Save的serialization、temp、identity、storage调用及ProjectSession snapshot clone继续全部在Workspace/ProjectSession commit锁外执行；锁内只做fresh guard与已准备的无失败pointer swap。某tab明确`NOT_PUBLISHED`在没有已claim Return intent时可作为该tab普通失败进入replacement decision；`PUBLISHED`后必须立即完成该tab内存commit，不能因用户Return、后续tab失败或plan调整普通回退。`OUTCOME_UNKNOWN`或PUBLISHED后矛盾使整个Exit受影响operation进入quarantine，禁止对该tabretry/Discard或继续关闭。partial成功后Return阻止尚未开始的Exit-owned Save、Discard、task action和teardown；当前Save已admit时先等其真实terminal再完成Return。两种情况都绝不撤销已经成功的publication，也不取消原existing operation。task cooperative `CANCEL`与本地`ABANDON`只在`EXIT_PREPARING -> EXITING`不可回退commit、retired capability与runtime接受域全部就绪后于锁外发送；ABANDON不得记录为远端cancel terminal。

#### 12.5.6 revision推进矩阵

每个owner的每次已提交语义变化恰好推进自己的revision一次；一个operation可以因`READY -> SAVING -> READY`有两次session/tab publication，不能压成一次，也不能因同一次state替换重复推进。准确矩阵如下；“+1”指该行单次publication：

| publication/event | `project_revision` | `session_revision` | `tab_revision` | `workspace_revision` |
| --- | ---: | ---: | ---: | ---: |
| New/Open staged owner首次发布为tab | 初值0 | 初值0 | 初值0 | +1 |
| execute/undo/redo `COMMITTED` | +1 | +1 | +1 | 0 |
| edit NO_OP/reject且不保存owner error | 0 | 0 | 0 | 0 |
| clean任意source普通Save `NO_OP` | 0 | 0 | 0 | 0 |
| ProjectSession详细error内容发生变化，但tab-owned status/path/source/dirty/operation/attention投影不变 | 0 | +1 | 0 | 0 |
| 同一ProjectSession error变化同时使ProjectTabState的status/path/source/dirty/operation/has_attention实际变化 | 0 | +1 | +1 | 0 |
| Save/Save As admission：READY→SAVING且operation/lease公开 | 0 | +1 | +1 | +1 |
| Save成功：SAVING→READY、baseline/dirty更新；普通Save claim等价 | 0 | +1 | +1 | +1（operation terminal） |
| Save As reservation建立 | 0 | 0 | 0 | +1 |
| reservation在session admission前因取消/stale/失败释放 | 0 | 0 | 0 | +1 |
| Save As成功组合commit：path/source/baseline与registry切换 | 0 | +1 | +1 | +1 |
| Save/Save As失败或取消：SAVING→READY并发布error/terminal operation | 0 | +1 | +1 | +1 |
| receipt/stale在admission前拒绝且没有任何owner observation变化 | 0 | 0 | 0 | 0 |
| Close READY→CLOSE_PREPARING | 0 | +1 | +1 | +1 |
| Close prepare取消：CLOSE_PREPARING→READY | 0 | +1 | +1 | +1 |
| Close acceptance：CLOSE_PREPARING→CLOSING | 0 | +1 | +1 | +1 |
| Close final：session terminal + tab/claim移除 | 0 | +1 | +1（最终值后移除） | +1 |
| current switch/reorder但child owner不变 | 0 | 0 | 0 | +1 |
| B标签普通变化相对于A | A为0 | A为0 | A为0 | 0 |
| Exit admission准备阶段只读取全体child observation | 0 | 0 | 0 | 0 |
| Exit aggregate publication：ACTIVE→EXIT_PREPARING并发布operation/decision | 0 | 0 | 0 | +1 |
| Exit plan validation拒绝且不改变operation/error observation | 0 | 0 | 0 | 0 |
| Exit完整plan首次claim并发布journal/progress及AVAILABLE execution Return continuation | 0 | 0 | 0 | +1；旧plan token消费与新delivery同一次publication |
| Exit观察existing Save/Save As/Close dependency但原operation尚无新publication | 0 | 0 | 0 | 0；读取或登记引用不推进任何owner revision |
| existing Save/Save As terminal且没有已admit Exit-owned Save，Exit同步更新dependency/replacement摘要与`exit_delivery` | 0 | +1 | +1 | +1；复用原Save terminal同一次Workspace publication，不因Exit delivery再+1 |
| existing Close prepare/accept progress且Exit仍等待 | 0 | +1 | +1 | +1；复用原Close publication，Exit不迁移operation/ledger；delivery实际不变则不另推进 |
| existing Close cancel/final且没有已admit Exit-owned Save，Exit同步更新replacement/EXITING delivery | 0 | +1 | +1（final最终值后移除） | +1；复用原Close terminal publication，不因Exit delivery再+1 |
| B Exit-owned Save已admit时A existing Save/Save As/Close普通terminal | 0 | +1 | 按A final投影+1或final后移除 | +1；A terminal与journal/fresh facts合并，B delivery/token identity不变，resolution延迟 |
| A existing dependency在B执行中quarantine | 0 | 按A原owner真实变化 | 仅A attention/final投影实际变化时+1 | +1；消费Exit token并清delivery，B继续exact terminal |
| Exit内部某tab Save admission | 0 | +1 | +1 | +1（同普通Save admission，也是同一次Exit PREPARING progress publication） |
| Exit内部Save freeze/clone/snapshot/storage prepare及并发observe | 0 | 0 | 0 | 0；全部锁外准备，不刷新delivery/token |
| Exit内部prepared Save取得exact external publication权并公开PUBLISHING phase | 0 | 0 | 0 | +1；先发布phase再锁外调用一次publish |
| Exit内部Save的PUBLISHED后内存COMMITTING瞬时步骤 | 0 | 0 | 0 | 0个独立publication；与terminal pointer swap同一gate，observer不可见半状态 |
| Exit内部某tab Save成功且无Return intent | 0 | +1 | +1 | +1（terminal、completed、PREPARING boundary与AVAILABLE Return delivery同一次publication） |
| Exit内部某tab Save失败并发布replacement decision | 0 | +1 | +1 | +1（失败terminal、progress、旧execution token消费与replacement合并，不重复推进） |
| B Exit-owned Save terminal并折叠execution期间A terminal | 0 | +1 | +1 | +1；B terminal与replacement、同token Wait或pre-EXITING boundary合并，不因A事实再+1 |
| execution转WAITING_FOR_TASK | 0 | 0 | 0 | 0个额外publication；必须复用B terminal行及同一execution Return continuation identity |
| Exit-owned Save进行中Return claim：AVAILABLE→CLAIMED | 0 | 0 | 0 | +1；delivery移除token并标记`continuation_claimed=True`，不取消Save |
| Exit-owned Save普通terminal且Return intent已claim | 0 | +1 | +1 | +1；Save terminal与Exit回ACTIVE/清除delivery同一次publication，不发布replacement |
| 两个Exit-owned Save之间的下一Save admission | 0 | +1 | +1 | +1；不得与前一Save terminal boundary压成一次 |
| plan只有Discard时的pre-EXITING Return boundary | 0 | 0 | 0 | 0个额外publication；复用plan claim已发布的PREPARING/EXIT_EXECUTION boundary |
| Exit合法task terminal/action/attention使plan progress或replacement摘要变化 | 0 | 0 | 按tab-owned投影实际变化为0或+1 | +1；task runtime revision由原领域owner另行推进，ABANDON不伪造terminal |
| Exit quiescent boundary整体Return：EXIT_PREPARING→ACTIVE并结束operation | 0 | 0 | 0 | +1；未admit后续Save/Discard/task/teardown |
| quiescent Return获胜后原in-flight plan invocation取得同一CANCELLED completion | 0 | 0 | 0 | 0；只fan-out同一immutable result/state，不重复Cancel publication |
| Exit acceptance：EXIT_PREPARING→EXITING、冻结retired capability并关闭普通接受域 | 0 | 0 | 0 | +1；每个受影响runtime generation/revision各+1 |
| EXITING acceptance获胜后的Return stale rejection | 0 | 0 | 0 | 0；返回fresh EXITING/CLOSED state，不产生Cancel或terminal effect |
| EXITING中每个ProjectSession exact Close prepare：READY→CLOSE_PREPARING | 0 | +1 | +1 | +1（Exit terminal progress） |
| EXITING中每个ProjectSession exact Close acceptance：CLOSE_PREPARING→CLOSING | 0 | +1 | +1 | +1（Exit terminal progress） |
| EXITING中每个ProjectSession terminal：CLOSING→CLOSED，tab identity暂留 | 0 | +1 | 通常0；仅tab-owned投影实际变化时+1 | +1（Exit child-terminal progress） |
| 全部child terminal后一次移除全部tab/path claim、提交Workspace CLOSED并冻结COMMITTED Exit delivery | 0 | 0 | 每个tab最终+1后移除 | +1（同一次组合publication，不按tab或delivery累加） |
| invariant/quarantine diagnostic首次成为Workspace可观察事实 | 0 | 0 | 仅`has_attention`实际改变时+1，否则0 | +1；不得借诊断回滚既有revision |

`session_revision`由ProjectSession拥有：只要其公开详细error值实际改变就必须+1，即使Project/history完全不变。`tab_revision`由Workspace tab record拥有，只在tab-owned `status/path/source/is_dirty/operation_id/has_attention`等实际投影变化时+1；child `last_error`不在`ProjectTabState`内，不能仅因详细error或`session_revision`相关性字段刷新就无条件推进tab revision。若error同时改变tab attention/status等字段，才按上表第二个error行推进。session只能交付prepared child projection，不能直接写tab revision。

`workspace_revision`不汇总所有child内容；上表Save的+1来自Workspace-owned operation/lease/registry terminal语义，不是因为Project变了。若实现选择不公开普通Save lease/operation中间态，就必须相应删除那一行的Workspace publication，而不是悄悄多推进revision；最终API与测试必须二选一保持一致。本设计选择公开`WorkspaceOperationState`，故表中推进为必需。

Exit admission的state、operation、aggregate decision与`exit_delivery`必须作为一个Workspace publication提交，因此只推进一次，不因“先改status、再挂decision、再投影delivery”推进多次。后续plan claim、新execution Return token、每次Exit-owned Save admission、PUBLISHING phase、Return claim、Save terminal/between-save boundary、replacement decision、Wait terminal progress、quiescent Return、EXITING acceptance和child-terminal progress按上表形成彼此明确的Workspace-owned publication，各自恰好推进一次；同一行内列出的多个字段变化仍只能+1，跨行的真实先后也不得压缩。特别是Save terminal先公开PREPARING Return boundary，下一Save admission必须另行+1；只有Discard时plan claim已经是该boundary，不凭空再+1。quiescent Return提交CANCELLED/ACTIVE只+1，原in-flight plan invocation取得同一completion为0；acceptance先胜只由acceptance+1，Return stale为0。

existing operation的terminal与Exit dependency/journal更新必须在同一Workspace gate publication合并。若B Exit-owned Save已admit，A terminal行只+1并保持B delivery/token，B terminal再以独立+1合并最终replacement、复用同identity的Wait或pre-EXITING boundary；不得在A和B terminal之间提前发布decision，也不得因折叠A事实第三次推进。读取child/dependency observation、锁外freeze/prepare/publish等待、不可观察COMMITTING、无变化轮询、重复terminal callback、validation rejection、result fan-out和consumed replay均不得推进revision；它们返回的fresh state可以包含已经存在的当前delivery，但不能借读取或replay刷新token或revision。

EXITING接受后才逐个复用ProjectSession的exact Close prepare/accept/terminal能力；这三步推进session revision的次数不能压缩。ProjectSession terminal后，Workspace为满足Exit原子窗口关闭仍保留该tab record到所有child terminal，因此tab公开状态保持`CLOSING`且通常不因child变`CLOSED`推进；最终组合移除时才记录每个tab不可再观察的最终revision并一次提交Workspace `CLOSED`。该规则不恢复第二terminal owner，也不允许逐tab移除造成窗口可见的partial close。

##### Exit aggregate反向封闭检查

1. Product要求的全体tab汇总、逐dirty Save/Discard、existing lifecycle Wait、逐task owner-supported action、整体Cancel、partial失败、retry/adjust/Return、不可回退EXITING与最终window-close授权都有typed decision/request/result表达。
2. Exit admission时已有Save/Save As不会被拒绝、取消、接管或重复执行；terminal前不计算最终baseline/dirty，terminal后只从原ProjectSession fresh truth形成replacement或进入EXITING。
3. 已有Close继续拥有原decision/continuation/retirement ledger；Exit只持有`owner_operation_id`相关性并等待，原Close terminal后才fresh判断tab是否仍存在，current切换不改变origin。
4. 每个普通result组合都能由状态矩阵合法构造，constructor拒绝未列组合；Exit-only `EXIT_EXECUTION`准确表示plan已claim但仍可Return，CHILD_TERMINAL分别用continuation/`continuation_claimed`/WorkspaceStatus区分Wait、deferred Return与EXITING；invariant/quarantine刻意不伪装普通失败result。
5. replacement decision只排除已经成功Save而变clean或已由原Close移除的tab；其他全部stable dirty、existing dependency和active task重新完整出现，因此partial成功后既可继续，也可Return，且completed/existing Save不会重复或回滚。
6. `AI/APPLYING`等WAIT-only、可协作取消的WAIT/CANCEL及只支持本地放弃的WAIT/ABANDON都可合法构造；Qt仅凭公共decision即可显示tab、kind、phase、label、allowed与后果，不读取registry/journal/coordinator。
7. plan claim、publication三态、PUBLISHED后内存commit、task action与terminal effect边界均有单一不可回退点；`OUTCOME_UNKNOWN`没有普通retry/Discard分支，ABANDON不伪装远端cancel。
8. existing Save/Save As/Close terminal result的顶层字段仍由原operation矩阵封闭；其`workspace_state.exit_delivery`在同一revision公开replacement、EXITING或CLOSED，所以UI无需读取pending registry、猜token、重新发起Exit或把原result改造成第二Exit result。
9. delivery中的workspace/operation/decision/continuation correlation逐值封闭；Return、replacement与replay仍竞争同一single-flight token。旧Wait token replay只看到已经存在的fresh state，不产生新publication或复活旧token。
10. revision矩阵覆盖每个Workspace-owned operation/progress publication，并明确existing operation terminal与Exit replacement合并为同一次Workspace publication；纯读取、validation rejection、replay与无变化callback为0。
11. Workspace仍是唯一Exit transaction/plan/progress owner；ProjectSession及原Close transaction仍是Project/dirty/path/Save/Close/retirement owner；各task coordinator仍是terminal真相owner。公开DTO不含job/progress/receipt/error/lease或内部journal，不形成第二owner。
12. Legacy migration和单标签Close矩阵保持不变；本返修与Product、Workspace Architecture及ADR-0003一致，不改变Project JSON schema、公共长期owner或跨owner原子事务边界，不需要新的Product或ADR裁决。
13. ACTIVE、EXIT_PREPARING的decision/execution/Wait/deferred-Return/quarantine、EXITING与CLOSED均有唯一合法delivery构造；旧plan token在claim publication后不可观察，任一时刻至多一枚当前continuation为AVAILABLE。
14. Return在quiescent boundary立即CANCELLED；Save已admit时先PENDING/CHILD_TERMINAL且不暴露token，普通terminal后才CANCELLED/ACTIVE；PUBLISHED或未知结果不能被Return覆盖，故Product整体Cancel与publication安全线同时成立。
15. Save admission、prepare、PUBLISHING、Return claim、terminal boundary、下一Save admission和EXITING acceptance的revision条件逐项封闭；observer、锁外阻塞、不可观察COMMITTING与replay均为0。
16. quiescent Return先胜时，Return invocation与仍在途的原plan invocation都能用现有`WorkspaceLifecycleResult(CANCELLED)`携带同一ACTIVE snapshot，且只有Return publication推进revision；EXITING acceptance先胜时，原plan准确返回`PENDING/CHILD_TERMINAL` acceptance snapshot，Return准确返回`REJECTED/OPERATION_STALE`及fresh EXITING或CLOSED snapshot，失败竞争者不推进revision。
17. A existing dependency在B Exit-owned Save已admit后terminal时，A原result/ledger与B Save owner都不改变；A publication只记录fresh事实并保持同一execution Return token的AVAILABLE/CLAIMED状态，B terminal才按quarantine、claimed Return、replacement、复用同identity的Wait、pre-EXITING顺序作唯一resolution。
18. A terminal与B terminal各自真实publication恰好各+1；A与B之间不发布replacement，B折叠A事实不第三次推进。A或B的`OUTCOME_UNKNOWN`/PUBLISHED后矛盾都优先quarantine，不能被Return、Wait或普通replacement覆盖；current切换不改变任一origin。

#### 12.5.7 NPE-CUT设计时DocumentSession/storage逐项迁移或删除（历史）

| 当前名称/能力 | 目标迁移或删除 | 批次与保留证据 |
| --- | --- | --- |
| `DocumentSession` | 被`Workspace + per-tab ProjectSession`直接替代后删除；不保留current-only facade | NPE-CUT；保留Save失败原子性、stale、child close测试向量 |
| `DocumentSession.__init__()` | composition改建唯一Workspace；ProjectSession无公开constructor并只由`_stage_project_session()`创建 | NPE-CUT删除旧constructor路径；NPE-P1只允许test-only显式装配 |
| `DocumentState` | application字段迁`WorkspaceState`，per-project字段迁`ProjectSessionState/Observation`；删除混合DTO | NPE-CUT；不把NO_DOCUMENT/CLOSED与单标签READY混在一个enum |
| `DocumentStatus` | `NO_DOCUMENT/application CLOSED`迁Workspace；READY/SAVING/CLOSING迁ProjectSession/ProjectTab；旧enum删除 | NPE-CUT |
| `DocumentSourceKind` | 名称和值保留，owner移到`movix.app.project_session` | PS-I1可private复用；NPE-CUT公开迁移 |
| `DocumentError` / `DocumentErrorDetails` | 分解为ProjectSession、Workspace、command/continuation和invariant typed error；旧类型删除 | NPE-CUT；保留phase/path/cause/details字段证据 |
| `DocumentSessionError` / `DocumentSessionErrorCode` | storage code一对一进入`ProjectStorageError`分支，session lifecycle code迁`ProjectSessionErrorCode`；兼容期不改旧value，cutover删除 | PS-I1/NPE-P1准备，NPE-CUT删除；不保留`OPERATION_FAILED`兜底 |
| `CloseProjectRequest` | 由exact `CloseProjectTabRequest`替代 | NPE-CUT；旧`discard_dirty: bool`不足以关联tab/task/revision |
| `ExitApplicationRequest` / `ExitExportAction` | 由`ExitWorkspaceRequest`触发Workspace aggregate operation；公开汇总使用`ExitAggregateDecision`（含`ExitTabObservation/ExitLifecycleDependencyObservation/ExitTaskObservation`），完整resume使用`ExitWorkspacePlan`（含tab/lifecycle/task item）与`EXIT_APPLICATION` continuation；选择值使用`ExitTabDecision/ExitLifecycleDependencyAction/ExitTaskAction` | Workspace实现/CUT；existing Save/Save As/Close保持原owner；完整计划、single-flight与Exit progress journal由Workspace唯一拥有，journal/job/task truth不公开，不逐tab伪装Close |
| `NewProjectRequest` / `OpenProjectRequest` / `SaveAsProjectRequest` | 分别由§12.5.2准确Workspace request替代 | New含显式project/Sequence/Timeline名称与完整ProgramSettings；Open只含path/revision并经typed migration continuation；去除`discard_dirty`单工程语义 |
| `.new_project()` / `.open_project()` / `.continue_document_switch()` | `Workspace.new_project/open_project/continue_lifecycle`替代 | New/Open新增或聚焦tab，不再关闭/替换current document；continuation owner是Workspace而非workspace_commands |
| `.save_project()` / `.save_project_as()` | `Workspace.save_project(request)` / `.save_project_as(request)`替代 | exact tab/session/revision；直接返回`WorkspaceLifecycleResult`并可嵌inner ProjectSession result |
| `.close_project()` / `.continue_close_project()` | `Workspace.close_tab(request)`及origin-bound continuation替代 | current变化不重定向；terminal由exact old owner保留 |
| `.exit_application()` / `.continue_exit_application()` | `Workspace.exit_workspace()`与`continue_lifecycle(EXIT_APPLICATION)`替代 | 冻结全部tab dirty/existing lifecycle/task；一次resume提交完整`ExitWorkspacePlan`，不委托某个current ProjectSession或逐tab Close |
| `.attach_child_coordinators()` | child ownership迁入per-tab Project Runtime/composition | ProjectSession不保存Preview/Export coordinator；NPE-CUT删除旧入口 |
| `.state()` / `.current_project()` / `.timeline_edit_session()` | `Workspace.observe()`、exact `get_project_session()`、`ProjectSession.observe()/editing`替代后删除 | NPE-P1迁移调用方，NPE-CUT删除；无current fallback |
| `guard_persistent_mutation()` | 语义迁入ProjectSession唯一commit gate，旧方法删除 | PS-I1；门禁必须先于clone/snapshot |
| `refresh_project_state()` | 删除事后猜测；每次commit直接发布完整next state | PS-I1/NPE-P1 |
| `ProjectSnapshot/create_project_snapshot()` | NPE-CUT删除；baseline直接消费Core唯一v0.3 `ProjectSemanticSnapshot` | PS-I1禁止引入第三算法；当前v0.2路径在cutover前保持 |
| `ProjectLoadRequest` | 改为owner-internal load request，增加调用方显式`ProjectMigrationIntent`；不再以main Timeline为结果字段 | PS-I1只设计seam，真实I/O在Workspace/storage批 |
| `LoadedProjectCandidate` | 改为owner-internal staged input：目标Project、Core snapshot、source schema/path及`ProjectMigrationResult` | 不含`main_timeline_id`，不猜目标模型；NPE-CUT删除旧shape |
| `ProjectPublishRequest` | 拆成目标Project/Core snapshot的prepare request、`_PreparedProjectPublicationPlan`与exact external publish调用 | storage实施批；不接app `ProjectSnapshot`，plan阶段不改变可靠target |
| `ProjectPublicationReceipt` | 只表示external publication后的actual receipt；保留target/hash/replace/method/durability/byte count/diagnostics语义 | prepublication correlation由plan拥有；发布后mismatch进入invariant/quarantine，不保证target未变 |
| `ProjectPublicationMethod` / `ProjectDurability` | 作为receipt能力枚举保留，值不由ProjectSession猜测 | storage实施批按backend真实结果投影 |
| `ProjectStorageErrorCode/Error/Diagnostic/Phase` | 保留owner与准确code/字段，作为ProjectSession result/error的typed storage分支 | 不复制code、不用generic wrapper |
| `ProjectStoragePort`及standard/fake adapter | 升级为目标Project/v0.3 prepare plan + publication outcome port；fake覆盖NOT_PUBLISHED/PUBLISHED/OUTCOME_UNKNOWN | 实施批；不得同时支持产品v0.2/v0.3 selector，不把unknown伪装普通error |

上表制定时，`movix.editing._project_semantics`的tuple snapshot和`movix.app.project_snapshot`的v0.2 bytes snapshot都不是目标baseline算法，因而形成了表中的删除义务。当前cutover已删除这些旧owner/算法，ProjectSession直接消费Core `create_project_semantic_snapshot()`；代码中没有字段代理、hash转接或“相同结果”兼容包装形成第二baseline算法。

#### 12.5.8 当时后继批次、交付物与停止线（历史）

下表保留PS-I1、NPE-P1、NPS-I1及NPE-CUT在各自发布/审核时的范围与停止线，不表示当前Workspace、ProjectSession、schema/writer、Router或Qt仍停留在该历史阶段。

| 批次 | 前置 | 必须交付 | 停止线 |
| --- | --- | --- | --- |
| `PS-I1` | `AUTH-PS-I1-001`已由`REVIEW-PS-I1-002`接受 | prepared candidate绑定Core snapshot且commit重验；active Save/Close拒绝不发布state/error/revision；factory执行canonical/legacy/recovered来源矩阵；其余private owner、stable façade、terminal及Save/Close seam保持；联合聚焦220项通过 | 未做真实I/O，未接Workspace/Router/Qt/composition/example，未公开API，保持40/21/105、API Map与v0.2 writer不变，未实例化legacy Timeline/Document owner为内部成员 |
| `NPE-P1`（`AUTH-NPE-P1-001`已由`REVIEW-NPE-P1-002`接受） | PS-I1实现与审核接受 | 未导出private Router/coordinator/command-state/provider/bundle/内存publication seam以exact tab/session装配单一新owner graph；覆盖A/B隔离、原生编辑、同轮observation、Save/Close/stale/typed correlation，并以isolated test-only Qt-side adapter/harness证明explicit A origin在模拟current切B后不变、stale A不重定向 | 产品registration/bootstrap/composition/QMainWindow/menu/toolbar/shortcut/example及真实`movix.ui.qt`扫描不可达；未加selector/flag/factory registry/fallback，未删除旧公共API或改schema/writer；`REVIEW-NPE-P1-001`为Changes Required，返修由`REVIEW-NPE-P1-002`接受 |
| `NPS-I1`（`AUTH-NPS-I1-001`已由`REVIEW-NPS-I1-002`接受） | PJM-I1、PS-I1与NPE-P1已审核接受 | `movix.app.project_storage`内private v0.3 prepare/plan/exact-once publication/outcome/discard真实文件I/O及fake；直接消费target Project与Core唯一snapshot；atomic调用后以fresh identity/exact bytes/displaced object审计三态，replace使用可保留旧对象的atomic primitive；identity解析最终目标并查询实际目录大小写规则；覆盖post-replace error、postcheck race、`NOT_PUBLISHED/PUBLISHED/OUTCOME_UNKNOWN`、cleanup与plan correlation | 不接Workspace/ProjectSession/Router/bootstrap/composition/Qt/example，不替换当前公共storage，不公开API、不改40/21/105或v0.2 schema/writer，不建立selector/fallback/双writer；平台无法可靠identity/audited replace时typed拒绝；Linux exchange仍待目标平台实测 |
| `NPE-CUT` | PS-I1、NPE-P1及所有consumer准备均已审核接受；目标public Core/app/editing名单与storage实现就绪；N1–N4已完成canonical dirty Save/Discard、clean Close与唯一terminal helper；Exit aggregate DTO/plan/result/revision矩阵已由本Contract封闭 | 同一changeset继续实现Workspace-owned Exit aggregate operation、本节八个Exit DTO、四个Exit-specific enum及`WorkspaceLifecycleDecision` union，随后完成原cutover范围 | Exit实现必须保留existing Save/Save As/Close owner并满足完整计划前零新增Exit副作用、task owner-supported action、partial成功可retry/Return、PUBLISHED/OUTCOME_UNKNOWN安全线与single-flight；任一旧路线仍被产品入口需要即停止；不得fallback/双writer或夹带Program Semantic Evaluation、Preview/Export runtime语义重构 |

本设计本身不授权以上任何实现；每批都需要独立任务与审核回流。`PS-I1`、`NPE-P1`与`NPS-I1`均已另行授权并审核接受；`AUTH-NPS-I1-001`中由`REVIEW-NPS-I1-001 = Changes Required`指出的两项数据安全阻塞已由`REVIEW-NPS-I1-002`确认关闭。这些批次都不自动授权`NPE-CUT`。

## 13. 公共 API 版本化迁移表（历史计划与当前结果）

本节保留cutover前对旧公共名称的版本化结论和迁移义务；表中“当前”均指该设计批当时，不是当前产品现场。当前NPE-CUT工作树已按这些结论完成Workspace/ProjectSession/command公开面和调用方切换，旧DocumentSession、旧CommandRouter/CommandState产品面和旧composition无产品调用方；本批不同步API Map。以下术语是当时的目标结论，不是本文单独给出的删除授权：

- **保留**：同名公共API继续存在，允许增加向后兼容的Workspace/per-tab组合语义。
- **降为per-tab**：同名公共API只服务explicit target的inner boundary；application-global职责移走，但名称可由adapter或新实现继续提供。
- **转移/替代后删除**：先公开目标API并迁移真实composition和调用方，再在单独的破坏性Contract批次删除旧名称；不得只改`__all__`。
- **兼容保留**：目标架构不依赖该类identity，但首个迁移版本保留同名facade；以后若删除仍需单独授权。

### 13.1 Document lifecycle 16 项

| 当前公开名称 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `DocumentSession` | **替代后删除；单工程语义迁入per-tab owner** | 不再是 application singleton、New/Open/Exit owner或应用 terminal；NPE-P1只做产品不可达的目标调用方准备，NPE-CUT直接切换并删除，不建设目标compatibility facade；保留atomic save、完整dirty、stale、失败回滚测试向量 |
| `DocumentState` | **替代** | 分解为 `ProjectTabState` + Project Session snapshot；不得继续混合应用无文档/终态与单工程状态 |
| `DocumentStatus` | **替代** | application `NO_DOCUMENT/CLOSED` 转 Workspace；per-tab 使用目标 tab/session 状态，旧 enum 不静默加新含义 |
| `DocumentSourceKind` | **降为per-tab，保留名称** | 作为 Project Session source kind，不再暗示application-level document |
| `DocumentError` | **替代/分层** | Project Session error、Workspace operation error、command/continuation rejection与invariant diagnostic分开；保留字段映射和cause/details证据 |
| `DocumentErrorDetails` | **替代后删除** | frozen details语义进入owner-specific error DTO，不成为全局错误杂物类型 |
| `DocumentSessionError` | **分解后删除** | storage失败保留为`ProjectStorageError`，session lifecycle失败迁`ProjectSessionError`；Workspace不得借它表达path registry/Exit/slot错误 |
| `DocumentSessionErrorCode` | **分解后删除** | storage code值一对一保留，session code迁目标enum；当前公开期不重解释，NPE-CUT不保留compatibility alias |
| `NewProjectRequest` | **转移/替代** | 目标为 Workspace New request；删除`discard_dirty`/document-switch含义，旧请求在兼容层退役 |
| `OpenProjectRequest` | **转移/替代** | 目标为 Workspace Open request；不再替换当前工程，同路径返回existing tab |
| `SaveAsProjectRequest` | **拆分/替代** | Workspace target reservation + origin Project Session publication；保留explicit replace与publication原子性 |
| `CloseProjectRequest` | **转移/替代** | 目标为显式`tab_id`的 Close request；不再等同关闭唯一document |
| `ExitApplicationRequest` | **转移/替代** | 由`ExitWorkspaceRequest`、`ExitAggregateDecision/ExitWorkspacePlan`与purpose-bound `EXIT_APPLICATION` continuation取代；不再委托单个Project Session，不公开execution journal |
| `ExitExportAction` | **替代** | 单标签Close继续使用`CloseTaskAction`；aggregate Exit使用按origin observation约束的`ExitTaskAction`，WAIT/CANCEL及不冒充远端取消的ABANDON语义明确分开 |
| `DocumentExportLifecyclePort` | **降为per-tab，兼容保留** | 保留active/terminal/cancel/close及retry语义；不作为application-global child port |
| `DocumentPreviewLifecyclePort` | **降为per-tab，兼容保留** | 保留协作close/partial retry；前台lease另由Workspace协调 |

该表制定时，legacy single-document入口在NPE-CUT前继续按旧Contract运行；这是为原子cutover保留的历史迁移边界。当前ProjectSession/Workspace产品调用方已直接切换，旧单document入口已删除，没有产品可达兼容期或current-only facade。

### 13.2 Command state 10 项

| 当前公开名称 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `CommandId` | **同名原生保留并收口** | 唯一owner为`movix.app.workspace_commands`；当前准确为53项（以代码registry与`__all__`为oracle）；`document.close`是标签Close，`application.exit`是Workspace Exit，`media.import`、`media.relink`、`media.replace`与`media.reselect_streams`是当前标签的正式 Media Review/Project transaction；不按字符串猜scope |
| `CommandReasonCode` | **breaking replacement** | 唯一owner同上；只保留§13.2.2值，旧single-document原因不设alias |
| `FocusScope` | **同名原生保留** | per-tab interaction observation；不是Workspace/Project truth，与exact `focus_epoch`相关 |
| `SelectionSummary` | **breaking replacement** | per-tab Runtime selection的immutable projection；必须有opaque correlation，不得跨tab复用 |
| `CommandInteractionContext` | **breaking replacement** | 显式包含workspace/tab/session/runtime/focus/IME/modal/drag/selection correlation；旧shape删除 |
| `PreviewCommandObservation` | **breaking replacement** | 显式绑定origin tab/session/runtime/generation，不复制Preview truth |
| `ExportCommandObservation` | **breaking replacement** | 显式绑定origin；global slot仍由Workspace组合，不写回Export owner |
| `CommandState` | **breaking replacement** | enabled/visible/checked/reason继续typed，新增registry-derived scope |
| `CommandStateSnapshot` | **breaking replacement并扩展** | 只表达exact per-tab Project command snapshot，当前为31项target-scoped state；公开Workspace组合投影由新`WorkspaceCommandStateSnapshot`表达 |
| `CommandStateCoordinator` | **公开删除** | 不进入package root/API Map；由owner-internal per-tab state boundary + application projection owner取代，Qt不可构造 |

新增且唯一的command-state公开名称为`WorkspaceCommandStateSnapshot`，owner同样是`movix.app.workspace_commands`；它表达application-global + fresh current-tab的39项组合投影，不替代、包装或别名per-tab `CommandStateSnapshot`。因此command-state package-root名单仍恰好是上表除`CommandStateCoordinator`外的9项 + `WorkspaceCommandStateSnapshot`，共10项。

`WorkspaceCommandPendingKind`与`WorkspaceCommandPending`不进入上表10项command-state计数，也不拥有领域pending truth。连同§12.1其余Workspace command名称、四个Media confirmation与四个Track payload，`movix.app.workspace_commands`当前package-root总数为39；准确名单以§12.1代码块和代码`__all__`为准。

公开读取入口只位于已有`WorkspaceCommandRouter`：`snapshot() -> WorkspaceCommandStateSnapshot`，以及`snapshot_for(*, tab_id: EntityId, session_id: EntityId, runtime_id: EntityId, runtime_generation: int) -> CommandStateSnapshot | None`。后者只在四重identity命中同一live tab时返回exact fresh snapshot；unknown/closed/stale identity返回`None`且零revision/副作用，调用方应移除该local surface，不重定向current。两个方法都只读同一projection owner，不得构建second coordinator或暴露registry。

#### 13.2.1 公开DTO、enum与validation

本节是NPE-CUT的breaking target，不设过渡期和双shape。除`CommandStateCoordinator`按上表删除外，其余9个旧名称与新增`WorkspaceCommandStateSnapshot`均由`movix.app.workspace_commands`唯一实现，实施完成时从`movix.app` package root显式导出。本设计批不修改`__init__.py`、`__all__`或API Map。

`FocusScope` member/value恰好为：

```text
GLOBAL = "global"
TIMELINE = "timeline"
PREVIEW = "preview"
TEXT_INPUT = "text_input"
```

公开DTO的准确字段为：

```text
SelectionSummary(
    selection_correlation: EntityId,
    selected_clip_ids: tuple[EntityId, ...],
    primary_clip_id: EntityId | None,
)

CommandInteractionContext(
    workspace_id: EntityId,
    tab_id: EntityId | None,
    session_id: EntityId | None,
    runtime_id: EntityId | None,
    runtime_generation: int | None,
    runtime_revision: int | None,
    focus_scope: FocusScope,
    focus_epoch: int | None,
    modal_active: bool,
    ime_composing: bool,
    timeline_drag_active: bool,
    selection: SelectionSummary | None,
    export_panel_visible: bool,
    theme_light_active: bool,
)

PreviewCommandObservation(
    tab_id: EntityId,
    session_id: EntityId,
    runtime_id: EntityId,
    runtime_generation: int,
    playback_status: PlaybackStatus,
    requested_playing: bool,
    video_time: Time,
)

ExportCommandObservation(
    tab_id: EntityId,
    session_id: EntityId,
    runtime_id: EntityId,
    runtime_generation: int,
    active_job_id: EntityId | None,
    cancel_available: bool,
    retry_job_id: EntityId | None,
    output_path: str | None,
)

CommandState(
    command_id: CommandId,
    scope: WorkspaceCommandScope,
    enabled: bool,
    reason_code: CommandReasonCode | None,
    user_text: str | None,
    visible: bool,
    checked: bool | None,
    allows_auto_repeat: bool,
)

CommandStateSnapshot(
    workspace_id: EntityId,
    tab_id: EntityId,
    session_id: EntityId,
    runtime_id: EntityId,
    runtime_generation: int,
    tab_revision: int,
    session_revision: int,
    project_revision: int,
    runtime_revision: int,
    focus_scope: FocusScope,
    focus_epoch: int,
    selection_correlation: EntityId,
    command_revision: int,
    states: tuple[CommandState, ...],
)

WorkspaceCommandStateSnapshot(
    workspace_id: EntityId,
    workspace_revision: int,
    command_revision: int,
    current_target: WorkspaceCommandTarget | None,
    states: tuple[CommandState, ...],
)
```

`WorkspaceCommandTarget`在本目标中准确含`tab_id/session_id/runtime_id/runtime_generation`、`expected_tab_revision/expected_session_revision/expected_project_revision/expected_runtime_revision/expected_command_revision`，以及可空`focus_scope/focus_epoch/selection_correlation`。focus fields必须同时为`None`或同时有值；selection correlation只能来自同一target interaction snapshot。`FOCUS_LOCAL`调用必须三者完整，非focus-local route只比较registry声明的相关字段，不得因多携带focus correlation使Save/Undo误stale。

为使Qt只消费typed result而不猜测内部registry，§12.1列出的既有command result桥接名称也在同一`movix.app.workspace_commands` owner内原生封闭。`CommandResultStatus` member/value恰好为：

```text
EXECUTED = "executed"
REJECTED = "rejected"
COMMAND_STATE_STALE = "command_state_stale"
DIALOG_REQUIRED = "dialog_required"
EFFECT_REQUIRED = "effect_required"
DIALOG_CANCELLED = "dialog_cancelled"
PENDING = "pending"
OWNER_ERROR = "owner_error"
```

`CommandDialogKind`是breaking native enum，member/value恰好为`NEW_PROJECT_TARGET = "new_project_target"`、`OPEN_PROJECT_PATH = "open_project_path"`、`SAVE_AS_TARGET = "save_as_target"`、`EXPORT_TARGET = "export_target"`与`WORKSPACE_LIFECYCLE = "workspace_lifecycle"`；旧`DOCUMENT_DIRTY/EXIT_EXPORT`值删除，不设alias，Close/Exit的准确阶段继续由已接受`WorkspaceLifecycleResult`表达。`CommandShellEffectKind`恰好为`SET_EXPORT_PANEL_VISIBLE = "set_export_panel_visible"`、`ACTIVATE_LIGHT_THEME = "activate_light_theme"`、`ACTIVATE_DARK_THEME = "activate_dark_theme"`、`SHOW_ABOUT = "show_about"`、`OPEN_OUTPUT = "open_output"`、`CLOSE_APPLICATION = "close_application"`、`SHOW_DIAGNOSTICS = "show_diagnostics"`与`APPLY_TIMELINE_VIEWPORT = "apply_timeline_viewport"`；不保留轻量Media Panel effect或deprecated alias。

`WorkspaceCommandPendingKind`是command result层唯一PENDING discriminator，member/value恰好为：

```text
LIFECYCLE_DECISION = "lifecycle_decision"
LIFECYCLE_CHILD_TERMINAL = "lifecycle_child_terminal"
EXPORT_JOB = "export_job"
```

已接受的`WorkspaceLifecyclePendingKind.EXIT_EXECUTION`不复制成第四个command pending kind：它只存在于`WorkspaceState.exit_delivery`，负责完整Exit plan的`continue_pending()`调用在执行期间保持in-flight，不提前返回中间`WorkspaceCommandResult`。Qt若需要显示这段进度，只观察Workspace owner的fresh delivery。

`WorkspaceCommandContinuation`在目标中准确含`token: EntityId`、`kind: str`、`origin: WorkspaceCommandOrigin`、`payload_family: str`、`dialog_id: EntityId | None`与`dialog_kind: CommandDialogKind | None`。两个dialog字段必须同时为空或同时存在；target dialog及`LIFECYCLE_DECISION`由Router新建的dialog continuation必须逐值匹配同一result的`CommandDialogRequest`。`LIFECYCLE_CHILD_TERMINAL`的Exit Return-only continuation不是新dialog request，两个dialog字段保持为空。token是唯一capability/correlation，不编码path/tab/job；purpose固定来自immutable `origin.purpose`。

这些公开桥接DTO的准确字段为：

```text
ExportStartCommandPayload(
    observation: LocalFileObservation | None,
    unobservable_path: Path | None,
)

RenameTrackCommandPayload(
    track_id: EntityId,
    new_name: str,
)

ReorderTrackCommandPayload(
    track_id: EntityId,
    target_ordinal: int,
)

CommandDialogCancelledPayload(
    dialog_id: EntityId,
    dialog_kind: CommandDialogKind,
)

CommandOwnerError(
    owner: str,
    code: str,
    message: str,
    phase: str | None = None,
    details: tuple[tuple[str, str], ...] = (),
)

CommandDialogRequest(
    dialog_id: EntityId,
    dialog_kind: CommandDialogKind,
    origin: WorkspaceCommandOrigin,
    suggested_path: Path | None = None,
    lifecycle_result: WorkspaceLifecycleResult | None = None,
)

CommandShellEffect(
    effect_id: EntityId,
    kind: CommandShellEffectKind,
    origin: WorkspaceCommandOrigin,
    target_visible: bool | None = None,
    output_path: Path | None = None,
)

WorkspaceCommandPending(
    kind: WorkspaceCommandPendingKind,
    operation_id: EntityId | None = None,
    job_id: EntityId | None = None,
)

WorkspaceCommandResult(
    status: CommandResultStatus,
    command_id: CommandId,
    origin: WorkspaceCommandOrigin,
    workspace_snapshot: WorkspaceCommandStateSnapshot,
    target_snapshot: CommandStateSnapshot | None = None,
    lifecycle_result: WorkspaceLifecycleResult | None = None,
    project_edit_result: ProjectEditResult | None = None,
    pending: WorkspaceCommandPending | None = None,
    dialog_request: CommandDialogRequest | None = None,
    shell_effect: CommandShellEffect | None = None,
    continuation: WorkspaceCommandContinuation | None = None,
    operation_error: WorkspaceOperationError | None = None,
    command_rejection: WorkspaceCommandRejection | None = None,
    continuation_rejection: WorkspaceContinuationRejection | None = None,
    owner_error: CommandOwnerError | None = None,
)
```

桥接validation固定为：path必须absolute且规范化；Export target必须`.mp4`，bool拒绝`0/1`；特别地，`ExportStartCommandPayload`成功捕获分支的`observation.canonical_path`必须通过完整`resolve`一致的canonical校验，而无法观察分支的`unobservable_path`只做无I/O的absolute/normalized shape校验，不得在`observe_local_file`已因`resolve`/`stat`失败后再次执行文件系统解析，并保留准确的用户请求路径；dialog/effect的`origin.command_id`必须属于其kind允许的registry行。四个target dialog不带`lifecycle_result`；`WORKSPACE_LIFECYCLE`必须带同origin、status为PENDING的已接受lifecycle result且不带`suggested_path`。`CommandShellEffect.effect_id`必须是Router为该exact `origin.invocation_id + command_id + purpose`新生成且不复用的identity；panel effect只带`target_visible`并要求exact target origin，Open Output只带exact origin与absolute `output_path`，theme/About/Close Application是global且不带二者，Close Application只可在fresh Workspace `CLOSED`后产生。`CommandOwnerError.owner`闭集为`workspace/project_session/project_format/project_storage/editing/preview/export/shell_effect`，`code`非空且是owner typed code的原值，Qt不得解析`message`；details冻结、key唯一且顺序稳定。特别地，当`owner == "editing"`且包含事务失败原因时，`details`承载不可变的`("cause_code", cause)`（如`"entity_in_use"`、`"entity_not_found"`），供调用方（如UI状态栏或反馈）准确判断领域失败原因，不得解析英文`message`。

`WorkspaceCommandPending`的两个identity槽互斥：`LIFECYCLE_DECISION/LIFECYCLE_CHILD_TERMINAL`必须且只带`operation_id`；`EXPORT_JOB`必须且只带`job_id`。identity必须与同一result的lifecycle result或exact origin Export observation逐值相等。它不拥有进度、terminal或retry truth，只把本次command result关联到已有owner。

`WorkspaceCommandResult`的`command_id/origin`必须相等，target snapshot若存在必须与origin exact identity/generation相等；application-global结果不得携target snapshot。除effect分支外，`workspace_snapshot`是结果形成时实际可得的fresh投影：成功owner mutation后为C，preflight rejection/stale为B（B不可得时为A），不得伪造revision。分支固定为：

- `DIALOG_REQUIRED`恰有target `dialog_request + continuation`，`pending/lifecycle_result`均为空；dialog与continuation的dialog identity逐值相等。初次结果无error，只有下述可修正resume允许再带一种typed error。
- `EFFECT_REQUIRED`恰有`shell_effect`，只携Router完成A/B preflight后真实读到的执行前B snapshots；effect尚未执行，因此这里绝不声称C、`EXECUTED`或post-effect checked值。
- `PENDING`恰有非空`pending`，其余组合只允许下表；不能从command id、`None`排列或message猜pending含义。
- `REJECTED/COMMAND_STATE_STALE`恰有一种rejection；`OWNER_ERROR`恰有operation error或owner error之一。
- `EXECUTED`可带lifecycle/project edit result之一或仅依fresh C snapshots表达Preview/Export成功；`DIALOG_CANCELLED`不带owner mutation result。

PENDING closed矩阵固定为：

| command pending kind | 必须/禁止字段 | Router continuation | 唯一推进owner | Qt规则 |
| --- | --- | --- | --- | --- |
| `LIFECYCLE_DECISION` | `lifecycle_result=PENDING/DECISION_REQUIRED`且operation ID相等；必须有`WORKSPACE_LIFECYCLE` dialog request，且其`lifecycle_result`与顶层逐值相等；禁止domain job | 必须存在并包装exact owner continuation | 用户只能通过`WorkspaceCommandRouter.continue_pending()`提交exact决定；Workspace消费后推进 | 不轮询Router；等待用户positive/cancel resume。owner若先发布replacement，Qt只读fresh Workspace delivery并替换旧dialog/token |
| `LIFECYCLE_CHILD_TERMINAL`，普通Close | `lifecycle_result=PENDING/CHILD_TERMINAL`；dialog request禁止 | 禁止；与普通Close owner result的None逐值一致 | exact Workspace close operation绑定的retired-generation child terminal capability | Qt不得resume或重放Close；可由已接受lifecycle driver有界观察`Workspace.observe()`，不调用Router推进terminal |
| `LIFECYCLE_CHILD_TERMINAL`，Exit Wait/执行中Return已claim/`EXITING` teardown | 同上；operation ID必须等于Exit delivery；不复制`EXIT_EXECUTION` | 当且仅当underlying Exit CHILD_TERMINAL公开AVAILABLE Return continuation时必须存在；Return已claim或`EXITING`时禁止 | existing lifecycle/task/Exit-owned Save/teardown的各自exact owner terminal；Workspace只在owner事实提交后推进Exit journal | 有Return token时只允许用户Return resume；否则只由Exit driver观察Workspace owner。可以为窗口响应有界轮询fresh delivery，但不得重放plan/command或制造terminal |
| `EXPORT_JOB` | `lifecycle_result/dialog_request`禁止；job ID必须命中origin tab/runtime/generation的fresh Export owner observation | 禁止 | exact origin `ExportCoordinator` job callback；Start/Retry创建的新job或Cancel指向的active job | 只订阅/观察Export owner及fresh command snapshot；不得轮询Router、构造continuation或把cancel-request当terminal |

`WorkspaceLifecyclePendingKind.EXIT_EXECUTION`期间，负责plan的`continue_pending()`仍在执行线程in-flight；另一个Qt观察面可按已接受Exit driver读取`WorkspaceState.exit_delivery`并在其公开AVAILABLE Return token时发起一次exact Return resume。该delivery不是第二`WorkspaceCommandResult`、第二continuation registry或可由Qt推进的状态。

unknown/cross-purpose/cross-command/cross-tab/wrong dialog/kind/payload/token/stale全部在continuation registry从`AVAILABLE` claim前拒绝，返回typed continuation rejection且零owner/effect/Project/history/dirty/revision副作用；unknown没有可消费record，其余非法尝试不消费仍合法token。origin已closed/stale时owner将record转为不可恢复`RETIRED`并拒绝，绝不解析current寻找替代target。

##### Shell effect唯一B/execute/post-refresh pipeline

Router对effect command只执行A/B与registry gate，然后在owner-internal issuance ledger以`origin.invocation_id`登记唯一`effect_id`并返回`EFFECT_REQUIRED + B`；同一invocation replay只能得到同一effect record或typed replay rejection，不能生成第二ID。Router不执行Qt副作用，也不返回C。唯一effect pipeline如下：

1. application-lifetime、composition-owned的私有Qt effect executor以`effect_id + origin.invocation_id + command_id/purpose`在其消费ledger中原子claim；ledger不属于Widget且在View/tab重建时不丢失，重复delivery只返回既有私有outcome，不再次执行。
2. executor只对effect携带的exact origin执行一次。Widget已销毁、target不匹配等expected failure也形成该effect ID的terminal attempted outcome；不得改投current。
3. effect成功或expected failure后，executor先把attempt/outcome写入私有ledger，再调用公开`WorkspaceCommandRouter.snapshot()`；origin-local surface仍存在时另调用`snapshot_for(exact origin identity/generation)`。这只是fresh read，不是completion dispatch。
4. Qt先用fresh snapshot统一重投影QAction/menu/toolbar/local surface，再生成仅含`effect_id/outcome/safe details`的私有Qt completion/feedback。该completion不进入`movix.app`公共API、不回调Router、不推进command revision。
5. post-effect snapshot读取、投影或私有completion失败时保留已消费outcome；恢复后只重新读取/投影，不重放effect。Qt不得伪造C、自增revision或直接把期望值写进QAction checked。

`CLOSE_APPLICATION`仍只能由Router在fresh Workspace `CLOSED`后生成一次terminal effect ID；同一私有ledger保证QMainWindow terminal close exactly-once。不存在同时由Router和Qt各执行一次、或公共effect completion与私有completion并存的第二pipeline。

##### Dialog resume唯一公开入口与token矩阵

公开入口准确为：

```python
def continue_pending(
    self,
    *,
    continuation: WorkspaceCommandContinuation,
    payload: (
        NewWorkspaceProjectRequest
        | OpenWorkspaceProjectRequest
        | SaveWorkspaceProjectAsRequest
        | ExportStartCommandPayload
        | CommandDialogCancelledPayload
        | ContinueWorkspaceLifecycleRequest
    ),
) -> WorkspaceCommandResult: ...
```

这一个入口同时服务target dialog和已接受Workspace lifecycle continuation，不提供`resume_dialog()`、重新`dispatch()`或Qt callback bus。四个target dialog的initial `dispatch()` payload必须为`None`：New/Open/Save As/Export Start分别返回`DIALOG_REQUIRED`，Router在同一锁域登记`token + dialog_id + dialog kind + command id + immutable origin/purpose + 唯一positive payload type`。positive completion只把对应request作为`continue_pending(payload=...)`提交；request本身不加`dialog_id`，exact correlation来自公开continuation中的`dialog_id/dialog_kind`及Router token record。cancel completion只提交`CommandDialogCancelledPayload`，其dialog identity必须逐值匹配同一continuation。Close/Exit等lifecycle initial dispatch仍提交各自已有initial request；其`LIFECYCLE_DECISION` resume只接受`ContinueWorkspaceLifecycleRequest`，Cancel/Return继续使用该Accepted DTO的closed cancel字段，不改用target-dialog cancel payload。

固定purpose为`document.new.target`、`document.open.path`、`document.save_as.target`、`export.start.target`或underlying Workspace lifecycle continuation purpose；purpose不由Qt传入。Save As与Export target dialog的continuation携带A捕获的exact tab/session/runtime/generation/revision，New/Open为application-global origin。等待期间current改变不影响record；resume仍只提交origin，origin失效则stale/closed拒绝，不捕获新current。

token状态矩阵固定为：

| resume结果 | token处理 | owner/副作用 |
| --- | --- | --- |
| positive成功、target dialog cancel成功，或Accepted lifecycle合法terminal消费 | `AVAILABLE -> CLAIMED -> CONSUMED`；result若产生下一阶段pending，必须登记不同token，只有已接受Exit execution/Wait规则明确要求复用的outer token保持其既有identity | exact owner最多调用一次；cancel-before-operation零owner mutation |
| payload类型/shape错误、wrong dialog/kind/purpose/command/tab或合法可修正的pre-admission typed error | claim前拒绝，或安全回退`CLAIMED -> AVAILABLE`；result返回原continuation和fresh dialog/request供修正 | 能证明owner未调用/未admit；Project/history/dirty/revision为零 |
| unknown token | 无record可改变 | typed `UNKNOWN`，零副作用 |
| consumed replay、origin closed/stale | record保持`CONSUMED`，或`AVAILABLE -> RETIRED` | typed consumed/stale/closed，零owner调用；不重定向current |
| owner在调用前抛出或明确证明未admit的temporary failure | `CLAIMED -> AVAILABLE` | 可用同token显式重试；不得自动重试 |
| owner protocol failure、post-call结果不确定或无法证明未提交 | 保持`CLAIMED`并进入既有diagnostic/quarantine；**不得**伪记`CONSUMED`或恢复`AVAILABLE` | 不再次调用owner；后继recovery裁决，Router/Qt不得猜测或重放 |

为表达“可修正且dialog仍打开”，`DIALOG_REQUIRED`初次结果不带error；resume后的可修正pre-admission失败允许携带原`dialog_request + continuation`及恰好一种typed `operation_error/owner_error`，仍禁止lifecycle/project edit/effect/pending payload。其余error分支不携可调用continuation。任何新token必须先原子登记再发布result，任何旧token消费必须与对应owner admission/合法cancel在同一gate决定。

validation固定为：

1. DTO均`@dataclass(frozen=True, slots=True)`；bool字段拒绝`0/1`，revision/epoch/generation拒绝bool、负数和非int，identity拒绝空白字符串。
2. `SelectionSummary.selected_clip_ids`必须是tuple、顺序稳定且无重复；空集时`primary_clip_id is None`，非空时primary必须且只能是集合成员。correlation即使对空selection也必须存在，且每次accepted semantic selection改变换新值。
3. `CommandInteractionContext`的tab/session/runtime/generation/runtime revision/focus epoch/selection必须全空或按target完整共存。无tab时focus固定`GLOBAL`、selection为`None`、drag/panel均为false；`TEXT_INPUT`可与`ime_composing=True`共存，其他scope下IME composing属组合违约。该DTO不携Canvas或Export preset选择；Canvas只允许从同轮ProjectSession/Core `Project.sequence.program_settings.canvas`读取。
4. Preview/Export observation必须与interaction的exact tab/session/runtime/generation相等才可组合；不相等是invariant，不降级为“不可用”。`PreviewCommandObservation.video_time`必须是`Time`，`playback_status`必须是`PlaybackStatus`。
5. Export的`cancel_available=True`要求active job；active/retry不共存；output不与active/retry共存且必须是已规范化的absolute path字符串。全局Export slot只从`WorkspaceState.export_slot`组合，不写入此DTO。
6. `CommandState.enabled`当且仅当`reason_code is None`；enabled时`user_text is None`。hidden状态固定为`visible=False/enabled=False/reason_code=FEATURE_UNAVAILABLE/user_text=None/checked=None/allows_auto_repeat=False`。可check命令恰好为`view.media_panel`、两个theme、`playback.toggle`和`export.open_panel`；可见时checked必须是bool，其余命令必须`None`。`allows_auto_repeat=True`只可能用于Previous/Next Frame，且只有对应项的`availability`已在后续Product/Contract版本中成为`PRODUCT`时才可发布；当前两项仍隐藏，故当前所有已发布state均为`False`。能力正式进入产品面后，该位不因普通disabled/checked变化而改变。
7. `CommandStateSnapshot.states`必须按`CommandId`声明顺序恰好包含45个non-`APPLICATION_GLOBAL`状态且无重复；所有identity/revision/focus/selection必须来自同轮coherent read。`WorkspaceCommandStateSnapshot.states`必须恰好包含全53项；有current tab时`current_target`identity/revision必须与本次组合的per-tab snapshot相等，无tab时必须为`None`。两种snapshot都只提供`state_for(command_id)`作lookup；per-tab snapshot对application-global id拒绝查询。

#### 13.2.2 `CommandReasonCode`与禁用优先级

enum member/value固定为：

```text
WORKSPACE_EXIT_PREPARING = "workspace_exit_preparing"
WORKSPACE_EXITING = "workspace_exiting"
WORKSPACE_CLOSED = "workspace_closed"
CURRENT_TAB_REQUIRED = "current_tab_required"
TARGET_NOT_READY = "target_not_ready"
TARGET_SAVING = "target_saving"
TARGET_CLOSE_PREPARING = "target_close_preparing"
TARGET_CLOSING = "target_closing"
TARGET_CLEAN = "target_clean"
MODAL_ACTIVE = "modal_active"
TEXT_INPUT_ACTIVE = "text_input_active"
IME_COMPOSING = "ime_composing"
TIMELINE_DRAG_ACTIVE = "timeline_drag_active"
FOCUS_OUTSIDE_SCOPE = "focus_outside_scope"
NO_SELECTION = "no_selection"
NOTHING_TO_UNDO = "nothing_to_undo"
NOTHING_TO_REDO = "nothing_to_redo"
PREVIEW_UNAVAILABLE = "preview_unavailable"
PREVIEW_CLOSED = "preview_closed"
PREVIEW_ERROR = "preview_error"
PREVIEW_RETRY_UNAVAILABLE = "preview_retry_unavailable"
TIMELINE_EMPTY = "timeline_empty"
EXPORT_SLOT_BUSY = "export_slot_busy"
EXPORT_JOB_ACTIVE = "export_job_active"
EXPORT_JOB_INACTIVE = "export_job_inactive"
EXPORT_CANCEL_UNAVAILABLE = "export_cancel_unavailable"
EXPORT_RETRY_UNAVAILABLE = "export_retry_unavailable"
EXPORT_OUTPUT_UNAVAILABLE = "export_output_unavailable"
RECENT_PROJECT_UNAVAILABLE = "recent_project_unavailable"
FEATURE_UNAVAILABLE = "feature_unavailable"
COMMAND_STATE_STALE = "command_state_stale"
```

本Contract的该enum恰好31项且名称/值均唯一。`CANVAS_UNSELECTED`删除且不得保留alias：合法`movix.project.v0.3` Project必有exactly one Sequence与完整非空`ProgramSettings.canvas`，不存在“工程合法但Canvas尚未选择”的command-state。Export Start的B gate只从同轮ProjectSession/Core Project读取该Canvas；interaction、Qt、session view state和Export preset都不得提供、覆盖或推进第二份Canvas truth。Canvas超出某个Export backend/profile能力时属于既有Export preflight typed result，不重解释为Canvas缺失；Canvas产品UI只按§13.2.10读取/提交完整ProgramSettings，不修改Export状态机。

投影优先级固定为：`FEATURE_UNAVAILABLE`（hidden） -> Workspace `CLOSED/EXITING/EXIT_PREPARING` -> `MODAL_ACTIVE` -> target缺失/非READY/长任务gate -> registry声明适用的`IME_COMPOSING/TEXT_INPUT_ACTIVE` -> `TIMELINE_DRAG_ACTIVE` -> focus/selection -> command-family事实。低优先级原因不覆盖高优先级原因；未声明某项input-conflict的definition不得仅因该事实禁用，例如Program Settings panel的显式Apply不与普通text-field focus竞争，但IME尚未commit时仍必须阻止构造payload。`COMMAND_STATE_STALE`只用于typed dispatch/result反馈，不是一个可稳态投影的disabled state。`user_text`可由Qt/localization对code作展示映射，Router、Qt和测试都不得从英文message反解code或恢复动作。

#### 13.2.3 per-tab snapshot与Workspace组合投影

package-public immutable `CommandStateSnapshot`是exact per-tab Project command snapshot，恰好含：

```text
workspace_id
tab_id/session_id/runtime_id/runtime_generation
tab_revision/session_revision/project_revision/runtime_revision
focus_scope/focus_epoch/selection_correlation
command_revision
states: tuple[CommandState, ...]  # 恰好45个non-APPLICATION_GLOBAL CommandId，声明顺序
```

每个tab的Project command boundary只从一次coherent read中获取`ProjectSessionObservation + ProjectEditObservation + Project Runtime interaction/Preview/Export observation`。Project与editing observation的session/project/sequence/graph/revision必须逐值相关；runtime/Preview/Export必须命中同tab/session/runtime/generation。组合期间任一相关revision改变就丢弃本次中间值并重读，不得拼接“旧Project + 新history/selection”。组合失败不发布snapshot、不替换semantic key、不推进revision。

application-lifetime owner-internal `WorkspaceCommandProjectionOwner`消费fresh `WorkspaceState`、application interaction事实与current tab的exact per-tab snapshot，组成唯一公开`WorkspaceCommandStateSnapshot`：

- application-global状态由Workspace事实投影；target-scoped状态来自fresh current tab snapshot；零tab时全部target-scoped command用`CURRENT_TAB_REQUIRED`。
- current从A切到B时立即以B的existing per-tab command snapshot重投影并推进Workspace `command_revision`；不把A状态递延到B，也不重置A/B自身per-tab revision。
- current=A时，B的Project/runtime/focus/selection/task变化最多推进B自身per-tab revision，不推进A或Workspace projection revision，不使已捕获的A origin stale。
- `WorkspaceCommandProjectionOwner`只投影、不dispatch；`WorkspaceCommandRouter`只preflight/dispatch/continue；两者共用同一immutable registry，不得互相复制一份分类表。

per-tab与Workspace `command_revision`都在各自owner首次成功发布时为`0`，之后每次semantic key改变恰好`+1`；一次组合commit同时改变多项state也只`+1`，等价重投影为`+0`，数值不在owner换代间复用。`focus_epoch`在每tab interaction owner首次有效observation时为`0`，每次§10.1声明的semantic focus事件恰好`+1`；`selection_correlation`是不复用opaque identity，不允许Qt以数值自增或从selected ID集合派生。

#### 13.2.4 55项immutable `CommandId` registry

owner-internal `WorkspaceCommandDefinition`固定字段为`command_id`、`scope`、`focus_requirement: FocusScope | None`、`explicit_target_policy`、`initial_payload_family`、`resume_payload_family`、`handler_family`、`required_gates: frozenset[LongTaskGate]`、`availability`、`state_fact_family`、`lifecycle_policy_family`、`repeat_policy`、`result_family`。`explicit_target_policy`只有`FORBIDDEN`、`CAPTURE_CURRENT_OR_EXACT`、`EXACT_LOCAL`；`availability`只有`PRODUCT`与`FEATURE_UNAVAILABLE`；`repeat_policy`只有`IGNORE_AUTOREPEAT`和`BOUNDED_LATEST_WINS`。registry是按`CommandId`声明顺序构造的immutable mapping，启动时证明恰好128项、无重复、key与definition id相等且字段合法；失败是composition invariant。initial payload只进入`dispatch()`，resume payload只进入§13.2.1的`continue_pending()`；`FORBIDDEN`不是`None`的别名，两个入口不得互换family。

本Contract版本的`FEATURE_UNAVAILABLE`集合恰好为`DOCUMENT_OPEN_RECENT`、`VIEW_TIMELINE_ZOOM_RESET`与`PLAYBACK_PREVIOUS_FRAME/PLAYBACK_NEXT_FRAME`；它们仍有完整scope/target/payload/owner/gate definition，但投影固定为hidden state且dispatch零owner/effect。将来产品批要启用时必须修订Contract和测试，不使用runtime feature flag或selector。其余124项`availability=PRODUCT`。

当前`CommandId`表格即完整128项名称、值和顺序oracle；`EDIT_RENAME_TRACK`、`EDIT_REORDER_TRACK`、`EDIT_ADD_TRACK`、`EDIT_REMOVE_TRACK`、`EDIT_SET_TRACK_LOCK`、`EDIT_SET_TRACK_SYNC_LOCK`、`EDIT_SET_TRACK_MUTE`、`EDIT_SET_TRACK_SOLO`与`EDIT_SET_CLIP_MUTE`依次位于`EDIT_UNLINK`和`EDIT_APPLY_PROGRAM_SETTINGS`之间，`EDIT_UNLINK`紧随`EDIT_DELETE`，其后为Timeline View命令。正式`MEDIA_IMPORT`、`MEDIA_RELINK`、`MEDIA_REPLACE`、`MEDIA_RESELECT_STREAMS`、`MEDIA_REMOVE_ASSET`与素材箱/元数据五命令`MEDIA_CREATE_BIN`、`MEDIA_RENAME_BIN`、`MEDIA_DELETE_BIN`、`MEDIA_MOVE_ASSETS`、`MEDIA_SET_ASSET_METADATA`位于`DOCUMENT_SAVE_AS`之后、`APPLICATION_EXIT`之前；不得恢复已删除的Media Panel command，也不得增加deprecated alias。`workspace_commands`公共名单为55项、command-state名单仍为10项。

简写及失败投影固定为：`W`=`WORKSPACE_MUTATION_OPEN`，失败依status为`WORKSPACE_EXIT_PREPARING/WORKSPACE_EXITING/WORKSPACE_CLOSED`；`T`=`TARGET_COMMAND_ACCEPTING`，只证明exact tab/session/runtime/generation仍live且没有进入Close preparing/Closing/closed接受域，无target为`CURRENT_TAB_REQUIRED`，非accepting为`TARGET_NOT_READY/TARGET_CLOSE_PREPARING/TARGET_CLOSING`。**SAVING仍通过T**，因为纯View、允许的Preview、状态观察与active Export cooperative Cancel仍可用；`P`=`TARGET_PERSISTENT_MUTATION_OPEN`，只给Project持久mutation使用，在T通过后遇到SAVING返回`TARGET_SAVING`，不承担Preview/View/Export Cancel gate；`G`=`GLOBAL_EXPORT_SLOT_FREE`，占用为`EXPORT_SLOT_BUSY`。Close与Export Start/Retry的SAVING拒绝由各自唯一`lifecycle_policy_family`与§13.2.5 join得到`TARGET_SAVING`，不复制进T/P。`A/B/C`表示普通fresh gate、owner成功提交后重投影；shell effect只到A/B并按§13.2.1私有executor执行后fresh read，旧的“effect已完成并附带C”缩写删除。`ORIGIN_LIFECYCLE_CAPABILITY`只出现在已存在的Close/Exit continuation definition，不是下表普通initial dispatch的gate。

| `CommandId = value` | scope / focus / explicit target | initial payload / resume payload | 唯一handler边界 | gates、enabled事实与stable reason | mutation前stale / result与refresh |
| --- | --- | --- | --- | --- | --- |
| `DOCUMENT_NEW = "document.new"` | global / none / forbidden | initial `None` / resume `{NewWorkspaceProjectRequest, CommandDialogCancelledPayload}` | `Workspace.new_project` lifecycle | `W`；Workspace ACTIVE；否则exit/closed reason | initial返回origin-bound target dialog；resume再A/B；lifecycle PENDING按closed矩阵，否则owner提交后C |
| `DOCUMENT_OPEN = "document.open"` | global / none / forbidden | initial `None` / resume `{OpenWorkspaceProjectRequest, CommandDialogCancelledPayload, ContinueWorkspaceLifecycleRequest}` | `Workspace.open_project` lifecycle | `W`；Workspace ACTIVE | target dialog后resume；legacy migration decision再只走同一token入口的lifecycle payload；成功后C |
| `DOCUMENT_OPEN_RECENT = "document.open_recent"` | global / none / forbidden | initial `OpenRecentProjectRequest` / resume `ContinueWorkspaceLifecycleRequest` | future `Workspace.open_recent` lifecycle | `FEATURE_UNAVAILABLE`优先；未启用时不读Recent provider | hidden；零owner；未来启用后无item=`RECENT_PROJECT_UNAVAILABLE`，legacy decision才允许resume |
| `DOCUMENT_CLOSE = "document.close"` | current / none / capture current or exact | initial `CloseProjectTabRequest` / resume `ContinueWorkspaceLifecycleRequest` | `Workspace.close_tab`，active task走Close decision | `T`；SAVING由Close family唯一映射`TARGET_SAVING`；active Export进专用lifecycle | A/B + exact target；PENDING discriminator准确；owner commit后C只刷origin/global |
| `DOCUMENT_SAVE = "document.save"` | current / none / capture current or exact | initial `SaveWorkspaceProjectRequest` / resume `FORBIDDEN` | `Workspace.save_project` -> exact `ProjectSession` | `T+P`；clean=`TARGET_CLEAN`；SAVING=`TARGET_SAVING` | A/B + tab/session/project/command；publication/commit gate；C |
| `DOCUMENT_SAVE_AS = "document.save_as"` | current / none / capture current or exact | initial `None` / resume `{SaveWorkspaceProjectAsRequest, CommandDialogCancelledPayload}` | `Workspace.save_project_as` + path reservation | `T+P`；没有payload前不按path投影disabled；reservation冲突是typed operation result | initial返回exact target dialog；resume再A/B + path decision；publication/commit后C |
| `MEDIA_IMPORT = "media.import"` | current / none / capture current or exact | initial `MediaImportConfirmation` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(ImportMediaAssetsEdit)` | `T+P`；Review 已完成且 confirmation identity/session/revision/runtime 仍匹配；saving/modal/closing/stale 为 typed rejection | A/B + exact target/project/editing version；多文件单一 Project transaction，成功后 C；不创建 Clip/link |
| `MEDIA_RELINK = "media.relink"` | current / none / capture current or exact | initial `MediaRelinkConfirmation` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(RelinkMediaAssetEdit)` | `T+P`；fresh owner evidence、strict structure/reference/baseline check、confirmation identity/session/revision/runtime仍匹配；saving/modal/closing/stale为typed rejection | dispatch前重新比较exact candidate delivery；成功只更新同一Asset semantic target，no-op不新增history；成功后C使Panel/Preview/Export旧证据重新admit |
| `MEDIA_REPLACE = "media.replace"` | current / none / exact local | initial `MediaReplaceConfirmation` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(ReplaceMediaAssetEdit)` | `T+P`；fresh owner evidence、strict physical mapping/reference legality、confirmation identity/session/revision/runtime仍匹配；saving/modal/closing/tab-switch/stale为typed rejection | dispatch前重新执行fresh candidate check；成功只更新同一Asset target、映射Stream媒体事实与baseline，保留Asset/Stream/binding/confirmed/Clip/A/V identity；no-op不新增history；成功后C使Panel/Preview/Export旧证据重新admit |
| `MEDIA_RESELECT_STREAMS = "media.reselect_streams"` | current / none / capture current or exact | initial `MediaStreamReselectConfirmation` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(ReselectMediaStreamsEdit)` | `T+P`；fresh owner evidence、全部物理Stream显式映射、confirmed set、引用/范围/时间/kind/cadence/offset/format ID与下游语义合法，confirmation identity/session/revision/runtime仍匹配；saving/modal/closing/tab-switch/stale为typed rejection；已有baseline的`MediaBaselineChanged`为Reselect拒绝并引导Replace | dispatch前重新执行fresh candidate check且不信任confirmation摘要；成功只更新同一Asset全部Stream binding/媒体事实与confirmed set，保留Asset/Core Stream/Clip/timeline/A/V identity并逐值保留原expected baseline（`None`仍为`None`）；no-op不新增history；成功后C使Panel/Preview/Export从fresh Project重建 |
| `MEDIA_REMOVE_ASSET = "media.remove_asset"` | current / none / capture current or exact | initial `MediaRemoveAssetConfirmation` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(RemoveMediaAssetEdit)` | `T+P`；dispatch时对完整当前Project重新执行引用投影，Asset不存在或仍被任何`MediaClip`引用时typed rejection；saving/modal/closing/tab-switch/stale为typed rejection | A/B + exact target/project/editing version；确认前显示完整引用影响与“不删除磁盘文件”说明；成功只从有序Asset集合移除一个未引用Asset，单个history entry且不级联删除Clip/link/Track/Sequence；成功后C使Panel从fresh Project重建并清理无效Source/selection证据 |
| `MEDIA_CREATE_BIN = "media.create_bin"` | current / none / capture current or exact | initial `MediaCreateBinCommandPayload` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(CreateMediaBinEdit)` | `T+P`；saving/modal/closing/stale为typed rejection；Core 校验同级名称唯一、父箱存在与层级上限 | A/B + exact target/project/editing version；成功只追加一个 `MediaBin` 并形成一个history entry；成功后C使Panel重投影箱范围与卡片 |
| `MEDIA_RENAME_BIN = "media.rename_bin"` | current / none / capture current or exact | initial `MediaRenameBinCommandPayload` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(RenameMediaBinEdit)` | `T+P`；同上，Core 重新校验名称与同级唯一 | A/B；同值`NO_OP`零mutation；成功只改箱名称，不触碰 Asset/Clip/磁盘 |
| `MEDIA_DELETE_BIN = "media.delete_bin"` | current / none / capture current or exact | initial `MediaDeleteBinCommandPayload` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(DeleteMediaBinEdit)` | `T+P`；dispatch时对完整当前Project重新执行删除影响投影，箱不存在为`media_bin_not_found` typed rejection；saving/modal/closing/tab-switch/stale为typed rejection | A/B + exact target/project/editing version；确认前显示子箱/成员数与目标；一个`MediaOrganizationChange`同时替换箱与Asset集合，直接子箱与直接成员上移到父箱（根箱为未分类），不删除Asset/Clip/磁盘文件 |
| `MEDIA_MOVE_ASSETS = "media.move_assets"` | current / none / capture current or exact | initial `MediaMoveAssetsCommandPayload` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(MoveMediaAssetsToBinEdit)` | `T+P`；未知Asset/箱整批typed rejection；同上 | A/B；批量归属一次原子提交，同值批次`NO_OP`；成功后C使Panel按新范围重投影 |
| `MEDIA_SET_ASSET_METADATA = "media.set_asset_metadata"` | current / none / capture current or exact | initial `MediaSetAssetMetadataCommandPayload` / resume `FORBIDDEN` | unique Router -> exact `ProjectSession.editing.execute(SetAssetUserMetadataEdit)` | `T+P`；`AssetUserMetadata` 值域校验（显示名/备注/标签）在payload与Core双层执行；同上 | A/B；同值`NO_OP`；成功只替换该Asset的display name/notes/tags覆盖，保留name/target/baseline/Stream/binding/confirmed/归属与Clip引用；`None`清除全部覆盖 |
| `APPLICATION_EXIT = "application.exit"` | global / none / forbidden | initial `ExitWorkspaceRequest` / resume `ContinueWorkspaceLifecycleRequest` | `Workspace.exit_workspace` aggregate lifecycle | `W`；ACTIVE可进入；EXIT_PREPARING/EXITING/CLOSED不建第二transaction | A/B；PENDING/Exit delivery按closed矩阵；owner提交后C |
| `EDIT_UNDO = "edit.undo"` | current / none / capture current or exact | initial `None` / resume `FORBIDDEN` | unique outer Router -> exact `ProjectSession.editing.undo` | `T+P`；`history.can_undo`；否则`NOTHING_TO_UNDO` | A/B same-round edit observation；owner expected version；`ProjectEditResult` + C |
| `EDIT_REDO = "edit.redo"` | current / none / capture current or exact | initial `None` / resume `FORBIDDEN` | unique outer Router -> exact `ProjectSession.editing.redo` | `T+P`；`history.can_redo`；否则`NOTHING_TO_REDO` | 同Undo |
| `EDIT_SPLIT = "edit.split"` | focus-local / Timeline / local必须exact，menu/shortcut可捕获current | initial `None` / resume `FORBIDDEN` | unique Router以B selection/playhead构造`ProjectEditRequest(SplitClipEdit)` | `T+P`；modal/IME/text/drag/focus/selection/frame/internal-range事实 | A/B + focus/selection/Project version；`ProjectEditResult` + C |
| `EDIT_DELETE = "edit.delete"` | focus-local / Timeline / 同Split | initial `None` / resume `FORBIDDEN` | unique Router以B selection构造单一Project transaction | `T+P`；modal/IME/text/drag/focus/selection事实 | 同Split；无playhead依赖 |
| `EDIT_UNLINK = "edit.unlink"` | focus-local / Timeline / local必须exact | initial `None` / resume `FORBIDDEN` | unique Router以B primary selection解析其exact `AVClipLink`并构造`ProjectEditRequest(UnlinkAVClipsEdit)` | `T+P`；modal/IME/text/drag/focus/selection事实；primary未linked或pair不完整时`NOT_LINKED`禁用 | A/B + focus/selection/Project version；`ProjectEditResult` + C；成功保留Video member为primary并让Audio member可独立选择；Undo/Redo恢复link时由interaction owner将已link成员规范化回其Video primary（保留其他合法多选），不保留隐藏Audio primary |
| `EDIT_RENAME_TRACK = "edit.rename_track"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `RenameTrackCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.rename_track()` | `T+P`；PRODUCT；modal/IME/drag及Project lifecycle事实 | A/B + exact tab/session/runtime/generation/project/command；`COMMITTED`一次history/revision/dirty，`NO_OP/REJECTED`零mutation；C从真实Project重投影 |
| `EDIT_REORDER_TRACK = "edit.reorder_track"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `ReorderTrackCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.reorder_track()` | 同Rename；同类首尾由accepted projection禁用，owner仍最终校验same-kind ordinal | 同Rename；不跨`TrackKind`，边界/no-op/typed rejection零mutation |
| `EDIT_ADD_TRACK = "edit.add_track"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `AddTrackCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.add_track()` | 同Rename；只接受`MEDIA`（ADR-0008：一条Media Track承载完整复合Clip），未指定名称时生成稳定默认名称（`M#`）并追加到轨道集合末尾；正式入口是Timeline轨头菜单与Product > Edit的`Add Video Track`/`Add Audio Track`，两个入口请求同一`MEDIA` kind，音频标签只表达“用于放置Audio Element的轨道”的用户意图，不建立第二Track kind、第二命名规则或主音频轨身份（`TE-REQ-110`不变）；无任何轨头的空Timeline只能经Product > Edit入口创建第一条轨道 | 同Rename；成功推进一次history/revision/dirty，`REJECTED/NO_OP`零mutation；新建轨道立即进入既有Rename/Reorder/Lock/Remove与Audio Element放置（`EDIT_PLACE`）路径 |
| `EDIT_REMOVE_TRACK = "edit.remove_track"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `RemoveTrackCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.remove_track()` | 同Rename；空轨成功删除，非空轨原子拒绝并定位内容与反馈 | 同Rename；空轨成功推进一次history/revision/dirty |
| `EDIT_SET_TRACK_LOCK = "edit.set_track_lock"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `SetTrackLockCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.set_track_lock()` | 同Rename；始终允许显式切换，只改变持久`Track.locked` | 同Rename；成功推进一次history/revision/dirty，同值/`NO_OP`零mutation |
| `EDIT_SET_TRACK_SYNC_LOCK = "edit.set_track_sync_lock"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `SetTrackSyncLockCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.set_track_sync_lock()` | 同Rename；始终允许显式切换，只改变持久`Track.sync_locked`，不伪造Insert/ripple | 同Rename；成功推进一次history/revision/dirty，同值/`NO_OP`零mutation |
| `EDIT_SET_TRACK_MUTE = "edit.set_track_mute"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `SetTrackMuteCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.set_track_mute()` | 同Rename；只改变Audio Track持久`muted`，非Audio或locked拒绝，不伪造mixer | 同Rename；成功推进一次history/revision/dirty，同值/`NO_OP`零mutation |
| `EDIT_SET_TRACK_SOLO = "edit.set_track_solo"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `SetTrackSoloCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.set_track_solo()` | 同Rename；只改变Audio Track持久`soloed`，非Audio或locked拒绝，Program派生筛除不写回 | 同Rename；成功推进一次history/revision/dirty，同值/`NO_OP`零mutation |
| `EDIT_SET_CLIP_MUTE = "edit.set_clip_mute"` | focus-local / Timeline / local必须exact | initial `SetClipMuteCommandPayload` / resume `FORBIDDEN` | unique Router以B selection解析精确Audio Clip目标（linked video解析到audio member）并构造`ProjectEditRequest(SetClipMuteEdit...)` | `T+P`；modal/IME/text/drag/focus/selection事实；无Audio目标时`NO_SELECTION`禁用 | A/B + focus/selection/Project version；一次history entry统一设值，`NO_OP`零mutation；C |
| `EDIT_SET_MAIN_TRACK = "edit.set_main_track"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `SetMainMediaTrackCommandPayload` / resume `FORBIDDEN` | unique Router以B edit version委托exact `TimelineEditCoordinator.set_main_media_track()`，构造一个`ProjectEditRequest(SetMainMediaTrackEdit)` | `T+P`；只改变`Sequence.main_media_track_id`；非Media或缺失Track由Core typed拒绝；同值`NO_OP` | A/B + exact tab/session/runtime/generation/project/command；成功推进一次history/revision/dirty并Save/Reopen保持；不移动/删除/重排Clip或Track |
| `EDIT_APPLY_PROGRAM_SETTINGS = "edit.apply_program_settings"` | `CURRENT_TAB` / none / `EXACT_LOCAL` | initial `ProgramSettings` / resume `FORBIDDEN` | unique Router以B Project edit observation构造且只构造一个`ProjectEditRequest(ReplaceProgramSettingsEdit)`并委托exact `ProjectSession.editing.execute` | `T+P`；PRODUCT；modal/IME及Project lifecycle事实；普通text-field focus不构成竞争shortcut，Qt raw draft不参与command state | A/B + exact tab/session/runtime/generation/project/command；owner返回typed `ProjectEditResult`后C；`NO_OP/REJECTED`零Project/history/dirty mutation |
| `VIEW_TIMELINE_ZOOM_IN = "view.timeline_zoom_in"` | focus-local / Timeline / exact local | initial `None` / resume `FORBIDDEN` | unique Router -> `CommandShellEffect(APPLY_TIMELINE_VIEWPORT, exact target)`；private adapter proposal never enters the effect | `T` + focus/modal/IME/text/drag gate；normal scale boundary only gives feedback | `EFFECT_REQUIRED + B`；Qt executor resolves the exact origin runtime and refreshes; no Project/history/revision mutation |
| `VIEW_TIMELINE_ZOOM_OUT = "view.timeline_zoom_out"` | focus-local / Timeline / exact local | initial `None` / resume `FORBIDDEN` | same unique viewport effect path as Zoom In | same Zoom In | same Zoom In |
| `VIEW_TIMELINE_ZOOM_RESET = "view.timeline_zoom_reset"` | focus-local / Timeline / exact local | initial `None` / resume `FORBIDDEN` | hidden; no handler/effect | `FEATURE_UNAVAILABLE`优先 | hidden；零effect |
| `VIEW_TIMELINE_FIT_SEQUENCE = "view.timeline_fit_sequence"` | focus-local / Timeline / exact local | initial `None` / resume `FORBIDDEN` | same unique viewport effect path；fit only current navigation range | `T` + focus/modal/IME/text/drag gate；finite and expressible range is fit exactly, unavailable fit gives stable feedback and zero mutation | `EFFECT_REQUIRED + B`；exact origin runtime only；without marker projection no full-marker-fit claim |
| `VIEW_TIMELINE_FIT_SELECTION = "view.timeline_fit_selection"` | focus-local / Timeline / exact local | initial `None` / resume `FORBIDDEN` | same unique viewport effect path；selection geometry comes from the immutable envelope | `T` + focus/modal/IME/text/drag gate；empty selection=`NO_SELECTION` | empty selection returns typed rejection and zero effect；otherwise `EFFECT_REQUIRED + B` with exact origin runtime |
| `VIEW_THEME_LIGHT = "view.theme_light"` | global / none / forbidden | initial `None` / resume `FORBIDDEN` | `CommandShellEffect(ACTIVATE_LIGHT_THEME)` | 无long-task gate；modal/Workspace terminal gate；checked来自application interaction | `EFFECT_REQUIRED + B`；Qt executor后fresh read |
| `VIEW_THEME_DARK = "view.theme_dark"` | global / none / forbidden | initial `None` / resume `FORBIDDEN` | `CommandShellEffect(ACTIVATE_DARK_THEME)` | 同Light，checked取反向theme truth | 同Light effect pipeline |
| `PLAYBACK_TOGGLE = "playback.toggle"` | focus-local / Preview / local必须exact，menu/shortcut可捕获current | initial `None` / resume `FORBIDDEN` | exact origin `AVPreviewCoordinator.play/pause` | `T`；SAVING允许；preview absent/closed/error/focus/modal/IME/text/drag reason；checked=`requested_playing` | A/B + runtime/generation/focus；owner提交后typed Preview result + C |
| `PLAYBACK_BEGIN = "playback.begin"` | focus-local / Preview / 同Toggle | initial `None` / resume `FORBIDDEN` | exact `AVPreviewCoordinator.seek(Time.zero())` | `T`；SAVING允许；Preview/focus gate | 同Toggle |
| `PLAYBACK_PREVIOUS_FRAME = "playback.previous_frame"` | focus-local / Preview / 同Toggle | initial `None` / resume `FORBIDDEN` | future exact Preview bounded frame-step | `FEATURE_UNAVAILABLE`优先；启用后才检查`T`/Preview/focus | hidden；零owner |
| `PLAYBACK_NEXT_FRAME = "playback.next_frame"` | focus-local / Preview / 同Toggle | initial `None` / resume `FORBIDDEN` | future exact Preview bounded frame-step | 同Previous | 同Previous |
| `PLAYBACK_RETRY = "playback.retry"` | focus-local / Preview / 同Toggle | initial `None` / resume `FORBIDDEN` | exact `AVPreviewCoordinator.retry` | `T`；SAVING允许；只有fresh retryable error，否则`PREVIEW_RETRY_UNAVAILABLE` | A/B；owner提交后typed Preview result + C |
| `EXPORT_OPEN_PANEL = "export.open_panel"` | current / none / capture current or exact | initial `None` / resume `FORBIDDEN` | `CommandShellEffect(SET_EXPORT_PANEL_VISIBLE, exact tab)` | `T`；SAVING允许；checked来自interaction | `EFFECT_REQUIRED + B`；Qt executor后fresh read；不取消job |
| `EXPORT_START = "export.start"` | current / none / Panel必须exact | initial `None` / resume `{ExportStartCommandPayload, CommandDialogCancelledPayload}` | exact origin Export port；Workspace只acquire slot | `T+G`；SAVING由Export Start/Retry family映射`TARGET_SAVING`；empty/active job/slot为typed reason；Canvas只读exact ProgramSettings | target dialog后resume A/B + exact Project/Export/slot；job admit后`PENDING/EXPORT_JOB + C` |
| `EXPORT_CANCEL = "export.cancel"` | current / none / task/Panel必须exact | initial `None` / resume `FORBIDDEN` | exact origin Export cooperative cancel | `T`；SAVING允许；active job + cancel available，否则inactive/cancel-unavailable | A/B + job/generation；cancel request提交后`PENDING/EXPORT_JOB + C`，无Router continuation |
| `EXPORT_RETRY = "export.retry"` | current / none / task/Panel必须exact | initial `None` / resume `FORBIDDEN` | exact origin Export retry；Workspace acquire slot | `T+G`；SAVING由family映射`TARGET_SAVING`；否则active/retry-unavailable/slot busy | A/B + retry identity/slot；新job admit后`PENDING/EXPORT_JOB + C` |
| `EXPORT_OPEN_OUTPUT = "export.open_output"` | current / none / task/Panel必须exact | initial `None` / resume `FORBIDDEN` | `CommandShellEffect(OPEN_OUTPUT, exact tab/path)` | `T`；SAVING允许；fresh receipt，否则`EXPORT_OUTPUT_UNAVAILABLE` | `EFFECT_REQUIRED + B`；Qt executor后fresh read；Qt不提交path |
| `HELP_ABOUT = "help.about"` | global / none / forbidden | initial `None` / resume `FORBIDDEN` | `CommandShellEffect(SHOW_ABOUT)` | 无long-task gate；modal/Workspace terminal gate | `EFFECT_REQUIRED + B`；Qt executor后fresh read |

#### 13.2.4a `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4` future target（历史 DECIDED 记录）

前一表和代码共同描述 `VERIFIED current` 的 28 项 ordered registry；28 不是永久上限。`REOPEN` 001E3 的 Diagnostics surface 结论后，以下保留当时等待战略复审的 future target；其完整设计已由001E5接受，不改变当前实现计数：

| future `CommandId = value` | scope / focus / explicit target | initial / resume | 唯一 handler / effect | gates、状态与结果 |
| --- | --- | --- | --- | --- |
| `APPLICATION_SHOW_DIAGNOSTICS = "application.show_diagnostics"` | `APPLICATION_GLOBAL` / none / `FORBIDDEN` | initial `None` / resume `FORBIDDEN` | 唯一 `WorkspaceCommandRouter` 发行无附加payload的 `CommandShellEffect(SHOW_DIAGNOSTICS)`；不得复用 `HELP_ABOUT` | `required_gates = frozenset()`；`availability = PRODUCT`；无 tab requirement、无独立 global shortcut；modal/Workspace terminal gate由既有`theme_about` lifecycle policy执行；`EFFECT_REQUIRED + B`，由唯一 Qt effect executor执行后 fresh read |

该 future definition 追加在现有 28 项 order prefix 之后，字段完整固定为：

```text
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
effect = CommandShellEffect(SHOW_DIAGNOSTICS)  # target_visible/output_path are None
```

因此未来可用性精确为 **23 `PRODUCT` / 6 `FEATURE_UNAVAILABLE`**；registry精确为 **29 项 `CommandId`**。`CommandShellEffectKind` 精确为现有 6 项加 `SHOW_DIAGNOSTICS = "show_diagnostics"`，共 **7 项 shell effect**；应用级 `WorkspaceCommandStateSnapshot` future 精确为 29 项，per-tab snapshot 仍精确为原有 21 项 non-global state。`SHOW_ABOUT` 保持独立 About 语义，不能成为 Diagnostics alias。现有 package `__all__` 的名称数量保持不变：不新增 Diagnostics DTO、Protocol、公共 helper、公共 continuation、API Map 名称或第二公共入口。

唯一 Qt action registry future 精确为 **12 项**：当前 11 项 `new/open/save/save_as/close/undo/redo/split/delete/export/exit` 保持原 identity，再增加一个 `diagnostics` action，直接挂在 Product Menu root，label 为 `Diagnostics…`，不属于 File/Edit 子菜单。Welcome 零标签和 Editor 只消费同一个 action、同一个 `WorkspaceCommandRouter` 和同一个 application-lifetime effect executor；不按页面复制 QAction 或 Router。`Alt+M`、popup 方向键、Enter/Space、Esc 与焦点恢复沿用 Compact Menu 既有规则；不为 Diagnostics 注册独立 shortcut。

`SHOW_DIAGNOSTICS` 只打开一个由 `WorkspaceWindow` parent 的 `WindowModal QDialog`：WorkspaceWindow持有唯一 live dialog 引用直到 `finished`，创建时连接一次 cleanup、记录发起焦点、先建立并发布 modal projection，再调用异步 `open()`。Diagnostics路线禁止 `QDialog.exec()`，不新增 `QEventLoop`；dialog可交互前不能绕过modal projection。live dialog期间再次Diagnostics和其他Product Menu action均被现有modal isolation阻断。`finished`以及创建/open失败都进入同一个exactly-once cleanup，清除live引用、清除modal projection、fresh refresh并恢复发起焦点；不重放effect、不关闭Workspace。它不创建第二 `QMainWindow`、dock、page、event loop、application entry、Workspace、Router、registry 或 command bus。

`Copy Summary`、`Open Log Folder` 和上下文 `Retry` 都是该 dialog 内部的 private operations，不进入全局 `CommandId`/QAction surface。默认View只消费`movix.app`的product-redacted projection；Details可按既有Accepted边界显示过滤后的完整本地路径和受限错误。每次Copy重新请求独立product-redacted payload，预览与最终剪贴板文本必须相同，Details或Debug terminal权限绝不流入Copy；Qt不读日志文件、Project或控件文字作为真相，也不从它们生成Copy内容。`movix.app`负责纯值snapshot、redaction、实际file-sink directory和Copy payload；Core/Media/Storage/Preview/Export/Workspace等继续拥有各自typed facts。当前application composition已在创建WorkspaceWindow前持有唯一runtime；未来通过一次性私有constructor/install handoff注入真实capability，不转移app owner，不新增公共Diagnostics DTO。若实现实际要求公共边界才停止并回流`CONFLICT`。

弹窗操作必须满足以下闭合矩阵：正常打开/查看、Router 或弹窗失败、用户取消/关闭、logging degraded 或目录能力降级、隐私禁止项均不改变 Project、history、dirty、任何 Project/Workspace revision 或 Recovery。每次Copy先独立请求并展示该次product-redacted projection，预览与最终写入完全相同，取消不写剪贴板；Open Folder只使用file sink实际目录，缺失、权限、系统打开失败分别显示并可Retry，绝不切换fallback路径。modal、fullscreen、minimized/restore与Workspace Exit继续服从现有Chrome/Router guards；这些局部操作不增加global command、effect或revision。

该小节是 `DECIDED` 历史设计记录；完整设计已由001E5接受。实现前仍须验证真实 private consumer、旧路线删除、公共导出数量和针对性 Contract/Qt smoke，不能以本小节宣称 Product 或实现完成。

除Previous/Next Frame外，registry的`repeat_policy`默认并固定为`IGNORE_AUTOREPEAT`，并通过`CommandState.allows_auto_repeat`公开投影；Qt不读私有registry。当前Previous/Next仍是hidden `FEATURE_UNAVAILABLE`，所以也投影`False`；只有未来Product/Contract显式启用后才投影bounded repeat。因此Delete、Split、Play/Pause、Export Start/Cancel等一次physical key press最多dispatch一次；Qt必须在建立invocation之前丢弃auto-repeat，Router仍用`invocation_id`防止重放，不得依赖任一层单独保证。未来启用的Previous/Next Frame bounded repeat必须在key release、focus/tab变化、modal或失焦时停止，且latest-wins；该规则不扩展到结构编辑。

#### 13.2.4b `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5` Accepted 设计登记

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`。本次正式复审接受§13.2.4a及001E4R补齐的完整 future Contract：唯一Product Menu根层 `Diagnostics…`、Welcome/Editor共享QAction/Router/effect executor、`APPLICATION_SHOW_DIAGNOSTICS`与无附加payload的`SHOW_DIAGNOSTICS`、29/7/12及23/6计数、Workspace 29/per-tab 21、完整definition、Theme/About/Diagnostics lifecycle、View/Details/Copy隐私隔离、一次性私有runtime handoff和parented asynchronous WindowModal `QDialog.open()`生命周期。001E4、001E4R和001E4R2仍是历史 `DECIDED` 记录，不改写为Accepted；本登记不改变当前28/6/11、22/6实现事实，不新增公共Diagnostics DTO、公共导出、API Map条目或实现授权。

#### 13.2.5 长任务/lifecycle状态矩阵

下表中“允许”仍须通过该行registry其他事实；“专用”表示普通command不直接remove/mutate，而是进入已接受lifecycle决策/continuation；“拒绝”必须返回本节typed reason/rejection且零owner side effect。表中A指命令target tab；其他tab仍按§8.1正常工作。

`lifecycle_policy_family`是下表第一列的闭集，准确映射为：New/Open/Recent；Exit；Save/Save As；Close；Undo/Redo/Delete/Split/Program Settings Apply；View/Zoom/Preview/Export Panel/Open Output；Export Start/Retry；Export Cancel；Theme/About/Diagnostics。Diagnostics复用既有`theme_about` policy family，不建立第二policy family或动态feature flag。每个`CommandId`恰好属于一族，因此§13.2.4的单项definition与下表join后对Saving、active Export、Close preparing、Exit preparing/exiting都有唯一结果。

| 命令族 | A `SAVING` | A active Export | A `CLOSE_PREPARING/CLOSING` | Workspace `EXIT_PREPARING` | Workspace `EXITING/CLOSED` |
| --- | --- | --- | --- | --- | --- |
| New/Open/Recent | 允许 | 允许 | 允许；不接管A Close | 拒绝`WORKSPACE_EXIT_PREPARING` | 拒绝`WORKSPACE_EXITING/CLOSED` |
| Exit | 允许；把existing Save作dependency | 允许；聚合task decision | 允许；只等待existing Close | 禁止第二Exit transaction；UI只恢复已有dialog/driver | 拒绝新dispatch |
| A Save/Save As | 拒绝`TARGET_SAVING` | 允许 | 拒绝close reason | 拒绝；只有进入Exit前已存在的exact operation继续 | 拒绝 |
| A Close | 拒绝`TARGET_SAVING` | 专用Wait/Cancel/Return lifecycle | 拒绝重入；只continuation继续 | 拒绝新Close；existing Close归原operation | 拒绝 |
| A Undo/Redo/Delete/Split/Program Settings Apply | 拒绝`TARGET_SAVING` | 允许 | 拒绝close reason | 拒绝`WORKSPACE_EXIT_PREPARING` | 拒绝 |
| A View/zoom/Preview/Export Panel/Open Output | 允许只读/纯View和Preview操作 | 允许 | 拒绝普通command | 拒绝普通command | 拒绝 |
| A Export Start/Retry | 拒绝`TARGET_SAVING` | 拒绝`EXPORT_SLOT_BUSY/EXPORT_JOB_ACTIVE` | 拒绝close reason | 拒绝 | 拒绝 |
| A Export Cancel | 有active cancellable job则允许 | 允许 | 拒绝；改走Close lifecycle选择 | 拒绝新command；Exit-owned task action只由Exit continuation | 只retired terminal/cancel journal，不是普通command |
| Theme/About/Diagnostics | 允许（modal仍优先禁用） | 允许 | 允许（modal仍优先） | 拒绝普通action | 拒绝 |

SAVING join的唯一计算顺序为“registry target/identity T -> 本表`lifecycle_policy_family` SAVING格 -> 仅持久mutation再检查P -> 其余command-family事实/G”。因此结果恰好为：

| A SAVING时的family | T | family SAVING格 / P | 唯一结果 |
| --- | --- | --- | --- |
| Save/Save As、Undo/Redo/Delete/Split/Program Settings Apply | 通过 | P拒绝 | disabled `TARGET_SAVING`，零Project/history mutation |
| Close | 通过 | Close family拒绝；不调用P | disabled `TARGET_SAVING`，不进入Close prepare |
| Export Start/Retry | 通过 | Export Start/Retry family先拒绝；不调用P/G | disabled `TARGET_SAVING`，不acquire slot、不调用Export owner |
| 纯View/Panel/Open Output及允许的Preview | 通过 | family允许；不调用P | 继续检查自身typed事实并可执行；effect仍只返回B |
| active Export cooperative Cancel | 通过 | family允许；不调用P | 继续检查exact job/cancel capability，可提交一次cancel request |
| 只读状态观察 | 不经过dispatch gate | 不调用P | fresh snapshot/owner observation始终可读 |

该顺序只检查命令的exact target A；B标签的T/P/family事实完全独立，A进入SAVING不推进B的per-tab command revision，也不禁用B命令。`TARGET_SAVING`只有P或上述两个非持久family格可以产出，但同一CommandId只命中其中一个来源：持久mutation命中P，Close与Export Start/Retry命中family，故不存在两处竞争原因。

#### 13.2.6 Editing路径和手势correlation

| 用户动作 | 唯一路径 | 必须capture | commit前门禁 | typed result / refresh |
| --- | --- | --- | --- | --- |
| Move drag | Timeline typed `MoveClipIntent` → exact drag binding → `TimelineEditCoordinator` → `ProjectSession.editing` | drag id + tab/session/runtime/generation + Project version + focus/selection correlation、冻结成员与原轨/时间、兼容目标及未发布的新轨 identity/kind/name | fresh/current/READY、无 modal/IME；Qt 映射真实轨或明确新建区，app 对同一 final-state 候选校验；普通换轨由 pointer primary 换轨，companion/其余成员共享精确增量且留原轨（磁性主轨移出到已有副视频轨时，linked companion 按 Timeline Requirements §21.4 移到目标 Video 轨真实配对的副音频轨，无唯一配对整体拒绝）；新建区对普通 Clip 产生 `AddTrack + MoveClips`，linked composite 产生 `AddTrack* + MoveClips` 并把 companion 移入同事务创建的伴随轨，随后同事务清理变空源轨；Move 中仅纵向滚动通过该 binding 的 exact release gate，保持横向 offset/scale 不变，再由原 viewport owner 校验 envelope 并投影，普通 viewport 命令 drag gate 不放开；主轨移入只推动主轨下游及其 linked companion，详见 Timeline Requirements §21.4/§24 | 单 history、Undo/Redo/Save-Reopen；非法/stale/cancel 零 mutation，成功刷新 origin view 与 Program；不创建第二 planner/transaction owner |
| Trim start/end drag | 同Move，typed `TrimClipStartIntent/TrimClipEndIntent` | 同Move | 同Move + 合法source/collision/link/lock由editing owner原子验证 | 同Move |
| Undo/Redo | `WorkspaceCommandRouter` -> exact `ProjectSession.editing.undo/redo` | invocation origin + A/B exact edit version | registry gates + B same-round history + owner commit gate | `WorkspaceCommandResult.project_edit_result` + C |
| Delete | `WorkspaceCommandRouter`；Qt只提交`CommandId.EDIT_DELETE`和exact origin，不提交Clip/link/edit request | focus epoch + selection correlation；B中的全部selected IDs/primary | Timeline非文本focus，无IME/modal/drag，selection fresh/non-empty；Router从同轮graph规范化linked closure并构造一个`ProjectEditRequest` | 一次discrete press最多一个transaction/entry；typed edit result + C |
| Split | `WorkspaceCommandRouter`；Qt只提交`CommandId.EDIT_SPLIT`和exact origin | focus epoch + selection correlation + B fresh `video_time` | 恰有primary selection；linked companion由同轮graph求解；`video_time`必须按fresh `ProgramSettings.edit_rate`帧对齐且严格位于所有参与Clip半开区间内 | 一次discrete press最多一个Project transaction/entry；typed edit result + C |
| Unlink | `WorkspaceCommandRouter`；Qt只提交`CommandId.EDIT_UNLINK`和exact origin，不提交Clip/link/edit request | focus epoch + selection correlation；B中primary及同轮graph求解的完整pair | Timeline非文本focus，无IME/modal/drag，selection fresh/non-empty且primary属于完整linked pair；两成员Track任一locked或pair无法证明时整体拒绝 | 一次discrete press最多一个Project transaction/entry；只删除exact link，保留两个member值；typed edit result + C |
| Track Rename/Reorder | QML轨头发opaque visual key与用户动作 -> Python adapter从current accepted envelope解析 -> `WorkspaceCommandRouter` -> exact `TimelineEditCoordinator` | tab/session/runtime/generation + envelope identity + opaque key + B project/edit version；Core Track ID不进入QML | current tab/runtime/envelope/key仍exact；无modal/IME/drag/Saving/Closing；Reorder目标只来自same-kind可见相邻轨 | 每次成功一个transaction/entry；取消、空白名、同名、边界、stale或typed rejection零mutation；C重建真实ViewModel/envelope |
| Program Settings Apply | `WorkspaceCommandRouter`；Qt只提交`CommandId.EDIT_APPLY_PROGRAM_SETTINGS`、exact target和完整typed `ProgramSettings` | tab/session/runtime/generation + B project/edit version + command revision；不捕获Qt raw draft作为owner事实 | `T+P`、无modal/IME、origin仍current且READY；Router构造一个`ReplaceProgramSettingsEdit`，Core在同一candidate中验证完整settings与现有graph | 一次Apply最多一个transaction/entry；`ProjectEditResult(COMMITTED/NO_OP/REJECTED)` + exact origin C |

drag start只建立不可变correlation和视觉preview，不创建history entry。tab switch、runtime generation变化、关闭接受域、modal/IME开始、focus epoch或selection correlation变化都必须先取消手势且不调用editing owner；切回原tab也不恢复旧drag。commit开始后只能使用drag start绑定的exact coordinator，不允许重解析current。owner自身的expected Project version/transaction gate是最后一道原子门禁；任一stale/disabled/focus mismatch都保持Project/history/dirty/selection不变。

#### 13.2.7 Router Snapshot A/B/C和stale发布

1. **A**：每次dispatch只读一个fresh公开Workspace projection；对无explicit target的current/focus-local命令立即捕获A current target。A内部的Project/edit/runtime来自同轮coherent read，但A与后续B是两次独立read，不要求共用旧object。
2. **B**：向exact `ProjectCommandPort`重读同target coherent snapshot，只比较registry声明的identity/revision/focus/selection/job/slot依赖。A/B之间current切换不把A origin重定向B；若命令在A捕获exact A后不再依赖current，它可以继续作用A，但Qt只刷新A。B的无关变化不影响A。
3. **owner mutation boundary**：B通过后，per-tab command boundary在释放guard前立即调用exact owner；Project editing仍必须由`ProjectSession.editing`以B `ProjectEditVersion`原子重验。任一失配都在owner mutation、Export slot acquire或外部effect登记之前返回typed stale/rejection。
4. **C**：只在Project/lifecycle/Preview/Export owner已成功提交真实状态后重读exact origin tab的coherent snapshot和fresh Workspace projection。result永久携带A origin与typed owner result；C current可以是B tab，但A的tab-local refresh不得应用到B。revision只由这些真实owner publication推进。
5. **effect例外**：Router登记effect ID并返回`EFFECT_REQUIRED`时effect尚未执行，result只能携带B。C不属于该Router result；Qt executor按§13.2.1 exactly-once执行后调用公开snapshot取得fresh post-effect observation。expected failure、refresh失败或completion失败都不把B改名为C，也不重放effect。
6. dialog/pending continuation不复用A/B的revision作新dispatch；resume使用immutable origin和purpose-bound token按§9及§13.2.1重读相关owner。disabled/stale/cancel不伪造C，而是返回实际读到的A或B以及typed code。

#### 13.2.8 Qt投影与result消费

| Qt入口 | 状态输入 | 触发与target | result消费 | 禁止 |
| --- | --- | --- | --- | --- |
| Menu / Toolbar | 同一`WorkspaceCommandStateSnapshot.state_for(CommandId)`；同一action identity可被多处mount | 只fresh snapshot的`CommandId`和`current_target`；application-global不附target | 非effect result先投影其真实A/B/C；effect result先exactly-once执行，再公开fresh read并投影；只刷origin tab | 按是否有tab自行启用，或读私有registry |
| Shortcut | 与action同一enabled/checked/reason/visible | 先应用modal -> IME/text -> drag -> focus优先级；auto-repeat策略由与repeat definition一致的Qt注册表投影 | 一次dispatch；stale不自动retry | hidden/disabled shortcut绕过gate，或第二shortcut bus |
| Timeline local Delete/Split | current时消费Workspace snapshot中同一state；显式tab/local surface可消费exact `CommandStateSnapshot`，不从QGraphicsItem推导enabled | 只发`CommandId` + snapshot-derived exact target，无Clip/time/edit payload | 只接受matching tab/session/runtime/generation origin result | 直接调coordinator、传partner/link/can_split |
| Timeline Qt Quick轨头Rename/Reorder | 当前accepted immutable envelope中的opaque Track key与`canMoveUp/canMoveDown` | QML只发opaque key及`rename/move_up/move_down`；Python adapter解析后以fresh exact target和closed payload dispatch唯一Router | matching origin结果后从真实Project重建ViewModel/envelope；不在QML局部改名或排序 | raw Track ID/Project/session/revision进入QML，旧key重解析，跨kind ordinal，直接调coordinator或建立第二Track owner |
| Timeline Move/Trim drag | app composition发放的opaque exact drag binding；非command-state bypass | 发typed drag intent给binding；Widget不保存façade/revision owner | 消费`ProjectEditResult`，只刷origin View，随后要求fresh command projection | 第二Router/command bus，或切tab后改投current |
| per-tab Program Settings panel | exact local `CommandStateSnapshot.state_for(EDIT_APPLY_PROGRAM_SETTINGS)`；显示值只来自exact Project `ProgramSettings` | raw草稿先由Qt typed parser形成完整`ProgramSettings`，再携snapshot-derived exact target dispatch；不设menu/toolbar/global shortcut | 只接受matching origin的typed `ProjectEditResult`；成功/NO_OP后从fresh Project重投影，rejection保留可修正草稿 | 直接调`ProjectSession.editing`/`ReplaceProgramSettingsEdit`，用草稿冒充Project truth，或切tab后改投current |
| Shell effect executor | `EFFECT_REQUIRED`携带的B + exact `effect_id/origin` | 私有ledger原子claim后执行一次 | outcome落ledger -> 公开snapshot fresh read -> 投影 -> 私有completion/feedback | 把B当C、向Router提交公共completion、失败后重放effect、直接写checked |

Qt可在一次event/dialog/effect/drag生命周期内暂存immutable public snapshot、origin、continuation、effect或opaque drag binding，但不得自增revision、保存Project/history/editing façade、观察私有registry/coordinator，或在result后重新解析current。`enabled/checked/visible/reason_code`必须只从fresh公开snapshot逐值投影到QAction、Toolbar、menu、accessible description和Timeline局部入口；本地化文案是code的view mapping，不是授权事实。执行Widget/theme effect本身不授权Qt直接写期望checked，checked只能在post-effect owner observation触发command projection后改变。

native modal必须在打开前以immutable origin记录发起tab、发起对象和focus fallback chain，并显示发起工程/对象/影响；开启后`MODAL_ACTIVE`对所有非modal命令优先。Cancel恢复仍存在的发起对象，成功聚焦origin结果观察区，失败聚焦typed error指向的字段/摘要；对象失效时按“同事务合法控件 -> 所属Panel入口 -> 当前tab编辑起点 -> 当前tab -> Welcome主动作”fallback。任一恢复都不得把focus送往后台/已关闭tab，也不得为恢复focus重定向command result。

#### 13.2.9 已删除测试行为向量迁移清单

| 分类 | 必须迁移/替代的行为向量 | 不得继续绑定的legacy形状 |
| --- | --- | --- |
| **必须迁移：公共值与validation** | 33 `CommandId`值/顺序；reason/focus enum精确值；DTO frozen/slotted/strict bool/revision/identity；state hidden/checkable/repeat不变量；per-tab snapshot恰好25项、Workspace snapshot恰好33项，均无重复、有序与`state_for` | 旧single-document fields、旧reason enum数量、旧constructor positional shape |
| **必须迁移：state/revision** | modal/drag/focus/selection/history/Preview/Export原因优先级；equivalent projection不推进；semantic target变化单调推进；composition failure不发布；输入DTO/Project/history不变 | `DocumentState.state_revision`代替Workspace/per-tab revision，以live mutable Project另一时刻拼投影 |
| **必须迁移：Router** | complete immutable classification；A/B两次fresh gate；hidden/disabled/stale/wrong payload的固定前置且零owner call；B reason胜出；owner成功后C；post-projection/protocol violation不伪造result；typed owner error不解析message | current-only provider、`TimelineEditSession` identity、旧document/session revision pair、旧private route class名 |
| **必须迁移：Editing** | Undo/Redo只从same-round history观察；Delete与Split的fresh selection/link/Core重查；Split strict internal range/frame alignment；typed error/result/C refresh；零副作用stale | `EditingError`、`TimelineEditResult`、Qt提交selected member/partner/can_split，Delete/Split直调coordinator |
| **必须迁移：Qt action/dispatch** | menu/toolbar复用同一QAction identity；完整snapshot原子投影；typed disabled reason与enabled/visible/checked；一次trigger一次dispatch；fresh snapshot建立invocation；非effect result按真实A/B/C投影；stale不重试 | 只按has-tab启用、Qt读Router registry、额外command callback path |
| **必须迁移：Qt interaction/result/effect** | text input优先；IME/modal/drag/focus semantic event；menu/toolbar保留前content focus；stale selection失效；typed dialog与token exact correlation；PENDING discriminator/owner推进；effect ID exactly-once、B/execute/fresh-read/private completion；expected failure/refresh失败不重effect | 单current session adapter、通用50ms document token polling假定、旧ProductShell对象图、把effect B当C |
| **被目标Contract明确替代** | NO_DOCUMENT/OPENING/READY/SAVING/CLOSING/CLOSED的单document矩阵 -> Workspace + per-tab矩阵；New/Open替换active document -> staged新tab；单document Exit -> aggregate Exit；global export block -> per-tab + single slot | 不把旧矩阵作为兼容分支保留 |
| **可删除的纯legacy实现断言** | 旧owner module/public count；`_CommandContextProvider`、`_SessionRuntimeBundle`、旧private helper/class名；`editing_session is ...`；standalone coordinator constructor；旧adapter具体依赖/源码字符串扫描 | 这些不是用户行为，不迁入新fixture |

#### 13.2.10 Canvas / ProgramSettings产品纵切（AUTH-NPE-CUT-CAN-D1-001；REPAIR-NPE-CUT-CAN-D1-002）

**2026-11-01 修订（FilmCraft 对齐 FC-02）**：New 的单表单同时承载名称/位置、
横竖画幅、常用精确帧率与高级精确设置；`Create` 直接消费有效表单，不再要求独立
`Confirm Canvas`，New 的 edit rate 不再固定 `30/1`。下面第 4–7 条、表单状态矩阵
与末尾零副作用段落按本修订阅读；第 1–3 条（path/overwrite/publication 边界）不变。

本节只冻结后继实现输入、命令与Qt边界，不建立Canvas session、Preview/Export preset或第二owner。Core `Project.sequence.program_settings`仍是唯一可写事实，准确shape为完整`ProgramSettings(edit_rate: FrameRate, canvas: ProgramCanvas)`；`ProgramCanvas`完整包含positive integer `width_pixels/height_pixels`与positive exact `pixel_aspect_ratio: Fraction`。合法v0.3 Project没有Canvas缺失状态，§13.2.2继续不含`CANVAS_UNSELECTED`。backend/profile不支持某个合法Canvas只在后继Export preflight返回其领域typed result，不改变这里的Project合法性。

##### New：path -> overwrite -> Canvas -> publication

`DOCUMENT_NEW`仍使用§13.2.1已有`NEW_PROJECT_TARGET` dialog和唯一Router continuation，不新增dialog kind或resume DTO。Qt把整个New向导视为该dialog的一次origin-bound completion，步骤固定为：

1. initial `dispatch(payload=None)`只登记command continuation并返回`DIALOG_REQUIRED`；此时不创建Workspace operation、path reservation、temp/file、ProjectSession、runtime或tab。
2. 先确定规范absolute `.movix` target（2026-11-01起由同一表单的名称+位置字段给出，目录选择只是位置字段的一个辅助入口）；取消表单立即以matching `CommandDialogCancelledPayload`结束同一continuation。target改变会使此前全部overwrite结果失效。
3. 若选择时观察到target已存在，必须对该exact canonical path显示独立overwrite确认；拒绝/取消结束整个New。该UI观察不替代Workspace的fresh path identity/replace validation；确认只令最终request显式携带`replace_existing=True`。
4. 随后进入**同一个** `_NewProjectDialog` 表单：名称、位置（含目录选择）、横/竖画幅、常用精确帧率与高级精确设置同屏组织。每次New必须创建全新的dialog-local草稿，不复用、缓存或恢复任何先前dialog的preset或字段值。画幅提供 Landscape `1920 x 1080, PAR 1/1`、Portrait `1080 x 1920, PAR 1/1` 与 Custom；帧率提供常用精确有理数 `24000/1001`（显示 `23.976`）、`24/1`、`25/1`、`30000/1001`（`29.97`）、`30/1`、`50/1`、`60000/1001`（`59.94`）、`60/1`，以及 Custom exact rate；默认建议为 Landscape + `30/1`。常用项与Custom都只把exact integer/Fraction写入本次草稿，不存float、不四舍五入。
5. 该表单**自身就是确认**：`Create` 由字段有效性驱动，不再存在独立的“Confirm Canvas”步骤或`canvas_confirmed` raw-signature绑定。名称必须非空、两端无空白、不以句点结尾且不含`\ / : * ? " < > |`；位置必须是可检查的已存在目录；完整`ProgramSettings`必须能以exact integer/Fraction解析。任一字段、preset或帧率选择变化都立即重算有效性；无效时`Create`禁用并在同一表单显示typed字段原因，有效时立即启用。即使改回此前有效值也按当前字段重算，不保留任何确认状态。草稿编辑、无效、切换preset均不创建Project/history，不推进dirty或任何revision。
6. Qt在用户点击`Create`时，以表单名称生成`target = location / f"{name}.movix"`，并以`project_name = target.stem`、`sequence_name = "Program"`、`timeline_name = "Timeline"`及表单解析出的完整`ProgramSettings`构造`NewWorkspaceProjectRequest`；非法或未通过表单有效性的草稿、非空trimmed约束不满足的stem在request构造前拒绝。只有有效表单的一次`Create`才调用一次`continue_pending()`。request的expected Workspace revision必须等于dialog origin捕获值；positive request本身仍不增加dialog ID，correlation只来自continuation。若表单给出的exact target已存在，仍按第3条在同一向导内显示exact-path覆盖确认。
7. Workspace resume先重验token/origin/revision、完整request、path identity及overwrite事实，再按§6.2建立operation/reservation/staged owners；publication前再次复核。只有verified atomic publication成功后才以单一Workspace commit注册path并发布以持久Project name为display name的clean tab。外部文件publication是不可回退提交点；调用前必须已把内存commit准备成不可失败。

表单状态矩阵固定如下（2026-11-01 supersedes旧的`Confirm Canvas`矩阵）：

| 事件 | 本次草稿 | Create | Project/history/revision/publication |
| --- | --- | --- | --- |
| 打开fresh New dialog | 建议Landscape + `30/1`，名称/位置取自exact target或空 | 仅当字段全部有效时enabled | 全部无变化 |
| 点击Landscape或Portrait | 投影exact preset字段并保持可编辑性区分 | 按当前有效性立即重算 | 全部无变化 |
| 选择常用帧率 | 写入该exact有理数，rate字段只读 | 按当前有效性立即重算 | 全部无变化 |
| 选择Custom frame或Custom exact rate | 开放对应exact字段并展开高级区 | 按当前有效性立即重算 | 全部无变化 |
| 编辑任一名/位置/精确字段，或改回此前值 | 保留本次raw草稿 | 无效时disabled并显示typed原因；有效时enabled | 全部无变化 |
| 点击Create | 只允许消费当前有效草稿 | enabled | 仅在有效时调用一次continuation；后续verified publication成功才创建clean tab |

path/overwrite/name/Canvas/rate raw非法在Qt内保持dialog并且不调用Router；Core typed construction失败同样只形成字段错误。Workspace origin stale消费/retire旧token并要求重新发起New；target observation或overwrite条件在owner admission前改变时释放任何已取得reservation/staged candidate，并以可修正typed dialog结果要求重新确认exact path。用户Cancel、无效Create、overwrite拒绝、所有publication前typed拒绝/`NOT_PUBLISHED`都保证零新文件、零tab、零published Project、零reservation/staged owner泄漏；不得先创建空白工程再补Canvas，不得从媒体、窗口形状或最后一次选择猜Canvas或rate，也不得建立跨dialog confirmation owner、registry、cache或持久状态。legacy migration仍必须显式提供并确认完整ProgramSettings；New不再固定rate，但也没有隐式默认覆盖用户未确认的显式输入。

##### Existing Project Apply的唯一事务

`EDIT_APPLY_PROGRAM_SETTINGS`的唯一definition为`scope=CURRENT_TAB`、`focus_requirement=None`、`explicit_target_policy=EXACT_LOCAL`、`initial_payload_family=ProgramSettings`、`resume_payload_family=FORBIDDEN`、`handler_family=editing.replace_program_settings`、`required_gates=frozenset({T, P})`、`availability=PRODUCT`、`state_fact_family=program_settings_apply`、`lifecycle_policy_family=edit`、`repeat_policy=IGNORE_AUTOREPEAT`、`result_family=project_edit`。它不使用resume；initial payload必须是既有Core公共`ProgramSettings`实例。dict、拆开的Canvas/rate字段、raw string、`None`及其他payload全部在Router调用owner前以typed payload rejection拒绝。A/B通过后，Router只可构造以下一个request，不接受Qt提供operation、transaction ID、name、impact或expected version：

```text
ProjectEditRequest(
    expected = B阶段exact ProjectEditVersion,
    operations = (ReplaceProgramSettingsEdit(program_settings=payload),),
    name = "Change Program Settings",
    impact_summary = ("program_settings",),
    origin = ProjectMutationOrigin.MANUAL,
    transaction_id = None,  # editing owner生成
)
```

Router立即调用exact origin `ProjectSession.editing.execute()`；`ReplaceProgramSettingsEdit`是唯一持久mutation。Core在未发布candidate内同时验证完整Canvas、edit rate及现有graph在新rate下的时间/帧合法性，不缩放既有时间。Router不得先改Canvas再改rate、拆成两个request/entry，或让Qt直接调用editing/Core mutation。

在`ProjectEditSession`协议成立的正常owner调用中，`execute()`只返回既有typed `ProjectEditResult`：`COMMITTED`、`NO_OP`或`REJECTED`；Program Settings Apply没有通用owner-error结果。

结果closed映射为：

| 阶段/领域结果 | `WorkspaceCommandResult` | Project/history/dirty | refresh |
| --- | --- | --- | --- |
| state disabled或payload family错误 | `REJECTED` + typed command rejection | 全部不变；owner调用0 | 实际A/B snapshot；draft可修正 |
| A/B identity、current、revision或接受域失配 | `COMMAND_STATE_STALE` | 全部不变；owner调用0 | 不重定向current；只处理matching origin |
| editing `COMMITTED` | `EXECUTED + project_edit_result(COMMITTED)` | 完整ProgramSettings一次提交，最多一个entry，dirty按完整baseline重算 | 先接受owner typed result，再读取exact origin fresh C |
| editing `NO_OP` | `EXECUTED + project_edit_result(NO_OP)` | entry/cursor/redo/Project/history/dirty全不变 | fresh read与B语义等价；UI反馈“没有变化”而非“已创建撤销项” |
| editing `REJECTED`，含新rate使现有graph非法 | `EXECUTED + project_edit_result(REJECTED)` | candidate整体丢弃；Project/history/dirty不变 | 保留draft与typed cause供修正；fresh post-owner read不得伪报提交 |
| editing commit已完成，随后observer/invalidation失败 | 仍为`EXECUTED + project_edit_result(COMMITTED)` | 已提交Project/history/dirty与revision不回滚、不降格 | 只记录诊断；消费者通过fresh Project observation恢复显示 |
| owner抛出未知异常、返回非法shape或违反`ProjectEditSession`协议 | **不构造普通`WorkspaceCommandResult`**；按§11.5作为invariant/composition violation fail-fast | Router不得猜测提交或未提交，不自动retry，且不得再次调用editing owner | 不用Qt draft伪造成功或失败；恢复显示只能来自fresh Project observation |

已有工程表单的Cancel/Reset是纯Qt草稿动作：不dispatch命令，恢复fresh Project值，没有command cancellation result、history或revision。New向导Cancel则使用既有`DIALOG_CANCELLED`分支；两者不得混成新的payload/status。

##### Qt产品形状、raw validation与草稿隔离

产品形状固定为每个tab页内的非modal **Program Settings panel**；它是该tab View的一部分，不是application-global dialog。Panel的显示/折叠属于瞬时View navigation，不新增CommandId；唯一业务动作是local Apply。字段准确为：

| 字段 | 显示/输入 | Qt parse责任 | Core/owner最终责任 |
| --- | --- | --- | --- |
| Canvas width / height | 十进制integer文本框，显示完整pixel值 | 拒绝blank、bool语义、非十进制、非positive或超出Python int可解析范围；不使用float | `ProgramCanvas` typed validation |
| Pixel aspect ratio | numerator与denominator两个十进制integer文本框，显示exact rational | 两项均positive，构造并规范化`Fraction`；不接收decimal float | `ProgramCanvas`完整合法性 |
| Edit rate | numerator与denominator两个十进制integer文本框，显示exact rational rate | 两项均positive，构造`FrameRate`；New中固定30/1且read-only，existing project可编辑 | `ProgramSettings`及现有graph在candidate rate下的原子验证 |

Qt parser只负责raw text到既有Core public value的无损转换和字段定位，不复制Core规则、不拥有合法settings。IME composing期间Apply不可形成payload；普通text-field focus本身不禁用该explicit local action，因为没有menu/toolbar/global shortcut竞争。激活Apply时Qt先commit当前editor文本、确认IME已结束、完成raw parse，再从该panel的fresh exact `CommandStateSnapshot`捕获target并dispatch同一CommandId；modal已开启则snapshot给出`MODAL_ACTIVE`且不dispatch。

每个tab View只可持有`raw fields + draft_base_project_revision + local validation/feedback`。这是可销毁的Qt草稿，不写session/runtime/Project，不参与dirty/Save/JSON，也不供Preview/Export读取。A/B各有独立草稿：切A到B保留A未应用草稿但使A local Apply不可触发，B只显示B的Project/草稿；切回A时若A Project revision未变可继续编辑，若已变则丢弃旧draft并从A fresh Project重投影。A关闭即销毁其草稿与迟到result接受权。Apply成功或NO_OP都必须从fresh Project逐字段重投影并清除draft；不得把submitted值直接写回表单冒充成功。typed editing `REJECTED`保留exact origin草稿；stale/closed result不应用到B，origin仍live时按fresh Project revision决定保留或重置。

##### 状态、revision、history、Save与Reopen矩阵

`EDIT_APPLY_PROGRAM_SETTINGS`的state不因当前settings与draft相等而禁用，因为draft不是projection owner事实；相等只能在owner完整规范比较后返回`NO_OP`。完整矩阵如下，“revision +0”不包括使请求变stale的另一个真实owner事件已经按其职责发生的推进：

| 场景 | command/result | Project/history/dirty/revision | Qt草稿 |
| --- | --- | --- | --- |
| 无tab | disabled `CURRENT_TAB_REQUIRED` | 全部不变 | 无per-tab panel |
| A READY clean/dirty | enabled；仍需valid typed payload | 触发前不变 | 显示A truth，可建立A draft |
| A SAVING | disabled `TARGET_SAVING`（T通过、P唯一拒绝） | Save按既有owner推进；Apply零mutation | 保留draft；Save terminal后fresh snapshot再决定是否可Apply |
| A active Export、且A仍READY | enabled；继续检查同一T/P及modal/IME | Apply与Export各自按exact origin工作；不修改active job captured input或slot | 可编辑A draft；Export observation不是Canvas truth |
| A `CLOSE_PREPARING/CLOSING` | disabled `TARGET_CLOSE_PREPARING/TARGET_CLOSING` | Apply零mutation | preparing时不可提交；A移除时销毁 |
| Workspace `EXIT_PREPARING` | disabled `WORKSPACE_EXIT_PREPARING` | Apply零mutation | 只读显示；不加入Exit plan |
| Workspace `EXITING/CLOSED` | disabled `WORKSPACE_EXITING/WORKSPACE_CLOSED` | Apply零mutation | 销毁/不可交互 |
| A panel open后切B | A invocation/local Apply stale或不可触发；B state独立 | A/B Project/history/dirty均不因切换改变；只由Workspace current switch推进其owner revision | A draft隔离保留，B绝不显示/提交A draft |
| A panel open后A关闭 | matching close reason或closed stale | 无Apply mutation；Close按既有lifecycle | A draft/result接受权销毁 |
| A draft期间A Project revision被其他edit/Undo/Redo推进 | 旧target stale，零Apply owner call | 只有竞争编辑按其真实结果推进 | 丢弃旧draft，使用fresh完整ProgramSettings重投影 |
| modal或IME开始 | disabled `MODAL_ACTIVE/IME_COMPOSING` | 全部不变 | 保留raw draft；结束后fresh parse/snapshot，不自动Apply |
| 相同完整settings | `EXECUTED + NO_OP` | entry/cursor/redo/dirty及全部revision +0 | fresh重投影并清draft |
| raw非法Canvas/rate | 不构造invocation | 全部+0 | 保留draft并聚焦typed field error |
| typed settings合法但新rate使graph非法 | `EXECUTED + REJECTED` | Project/history/dirty及project/session/tab/workspace/两级command revision全部+0；typed `ProjectEditResult.error`不写ProjectSession `last_error` | 保留draft与typed Core cause |
| Apply `COMMITTED` | `EXECUTED + COMMITTED` | 完整settings一次替换；history entry最多1；`project/session/tab_revision +1`，`workspace_revision +0`；per-tab command revision因exact project target correlation改变+1，origin为current故Workspace command revision组合+1；runtime/focus/selection +0 | 只从fresh Project重投影并清draft |
| disabled/stale/cancel | typed rejection/stale或纯Qt cancel | 请求自身Project/history/dirty/revision +0 | rejection按上表；Cancel重置fresh truth |
| Undo/Redo该entry | 继续走唯一Router；editing `COMMITTED` | 恢复整个before/after ProgramSettings，各最多一次entry traversal与一次Project commit；revision按普通Undo/Redo | panel收到exact origin fresh observation后逐字段重投影，旧draft失效 |

一次Canvas-only变化或一次合法edit-rate变化都使用同一个完整`ReplaceProgramSettingsEdit`，所以一次Apply最多一个history entry；完整settings同时变化也仍是一个entry。dirty比较继续使用完整规范Project semantic snapshot，覆盖ProgramSettings全部字段，而不是Canvas-only hash。Save不是history：成功external publication后才以v0.3完整ProgramSettings更新saved baseline并clean，Project revision/history保持不变；明确`NOT_PUBLISHED`的Save失败保持Project、history、dirty、baseline和旧可靠文件不变，PUBLISHED后不确定仍走既有quarantine而不伪报普通失败。

成功关闭并重开规范v0.3文件必须得到逐字段规范等价的ProgramSettings、新session identity、empty history、project revision 0与clean baseline。JSON只保存完整Project/Sequence/ProgramSettings/graph语义；selection、playhead、Qt草稿、panel折叠、window geometry、history entries/cursor、dirty/revision及Preview/Export task均不进入JSON。Preview和Export后继只能读取exact Project ProgramSettings observation；preset、backend capability、Panel或runtime不得写回或覆盖Canvas truth。

反向封闭结论：公开DTO可表达New positive/cancel/stale、ProgramSettings、Media Import、Media Relink、Media Replace、Strict Stream Reselect、轨头Rename/Reorder与Track Add/Remove的`COMMITTED/NO_OP/REJECTED`及command rejection/stale，无需新增status/reason。Program Settings Apply没有普通`OWNER_ERROR` terminal分支：commit后的observer/invalidation失败仍保持`COMMITTED`并只记录诊断；未知异常、非法shape或`ProjectEditSession`协议违例不伪装成普通command result，而按§11.5 fail-fast，且不得自动retry或再次调用editing owner。该边界不新增持久command quarantine状态或owner，也不新增第二错误总线；显示恢复只能来自fresh Project observation。New在完整settings确认前没有文件/owner publication，existing Apply只经唯一Router和`ReplaceProgramSettingsEdit`；Media Import、Media Relink、Media Replace与Strict Stream Reselect在确认后只经唯一Router分别进入各自typed editing operation完成Project memory commit；外部文件publication与Project memory commit边界分别沿用§6.2/§12.5.5及Unified History。§10.1与本节矩阵对Project/session/tab/workspace/command/runtime/focus/selection revision各保留唯一owner。当前registry 39项（35 PRODUCT/4 FEATURE_UNAVAILABLE），per-tab snapshot 31项，Workspace snapshot 39项；公共command-state仍10项，`workspace_commands`公共名单为39项。不存在Qt/Preview/Export第二Canvas owner、第二Router/bus、compatibility adapter或Canvas缺失分支。

反向封闭结论（完整command纵切）：上述DTO可表达零tab、exact per-tab snapshot、current Workspace projection、per-tab focus/selection、lifecycle decision/child terminal、Export job pending、target dialog、Media Import/Media Relink/Media Replace/Strict Stream Reselect confirmation、editing result与执行前effect B；每个PENDING分支都有唯一推进owner。§13.2.4和§13.2.5覆盖全39项及Saving/Export/Close/Exit/Media Import/Media Relink/Media Replace/Strict Stream Reselect join，合法v0.3 Canvas只来自Core ProgramSettings；§13.2.7把stale gate放在每一次Project/owner mutation或effect登记之前，owner提交后才发布C，effect则由Qt exactly-once执行后公开fresh read。§10.1对每种revision/correlation只设一个owner。该模型只有一个`WorkspaceCommandRouter`、一份registry和一个Workspace projection owner；per-tab port、pending wrapper和Qt effect ledger都不是第二公共Router/bus或业务truth。

### 13.3 Command Router 25 项

| 当前公开名称 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `CommandResultStatus` | **同名原生保留** | 唯一owner迁入`workspace_commands`；`WorkspaceCommandResult`只使用这一份typed status |
| `CommandDialogKind` | **同名原生迁移** | member/value按§13.2.1唯一替换；`DOCUMENT_DIRTY/EXIT_EXPORT`删除，lifecycle细节不复制进command enum |
| `CommandShellEffectKind` | **同名原生迁移** | member/value及target矩阵按§13.2.1；window close只在Workspace CLOSED产生 |
| `DocumentDirtyAction` | **替代后删除** | 选择语义已由`CloseDirtyDecision`、`ExitTabDecision`及exact Workspace lifecycle DTO拥有 |
| `CommandContinuationKind` | **替代/版本化** | `DOCUMENT_SWITCH`目标语义删除；`CLOSE_PROJECT`降为显式tab close purpose，`EXIT_APPLICATION`转为Workspace aggregate purpose；旧enum值不重用，New/Open/Close/Exit均使用origin-bound Workspace operation |
| `NewProjectCommandPayload` | **转移/替代** | 进入application-global Workspace New；移除替换当前document的dirty字段 |
| `OpenProjectCommandPayload` | **转移/替代** | 进入application-global Workspace Open/Recent；同路径聚焦 |
| `SaveAsCommandPayload` | **替代** | 增加exact origin target并组合reservation；旧单session revision不足 |
| `CloseProjectCommandPayload` | **替代** | 显式tab origin/decision；不再依赖调用时current重找 |
| `ExitApplicationCommandPayload` | **替代后删除** | 聚合多tab decisions/tasks只由`ExitWorkspaceRequest/ExitWorkspacePlan`表达，旧单document shape无产品入口 |
| `ExportStartCommandPayload` | **同名原生迁移** | 只表达origin Export target的确认时纯输入；成功捕获时为`LocalFileObservation`，无法观察时为准确`unobservable_path`，两者恰好一个；存在性由observation推导，不允许第二`replace_existing`事实；global slot由outer router取得，不形成第二shape |
| `RenameTrackCommandPayload` | **原生新增** | 只携Python adapter从current accepted envelope解析出的Track ID与用户文本；只供`EDIT_RENAME_TRACK`，不携Project/revision/transaction |
| `ReorderTrackCommandPayload` | **原生新增** | 只携同一解析边界得到的Track ID与same-kind target ordinal；只供`EDIT_REORDER_TRACK`，QML不得构造该DTO |
| `CommandDialogCancelledPayload` | **同名原生迁移** | 准确增加`dialog_id`；只允许被同kind、同origin continuation消费，旧单kind constructor删除 |
| `CommandPayload` | **替代后删除** | 由`WorkspaceCommandInvocation.payload`的单一closed union取代；legacy/vNext不共存 |
| `CommandInvocation` | **替代后删除** | 唯一公开调用是`WorkspaceCommandInvocation`；per-tab port消费outer已捕获origin，不公开inner invocation |
| `CommandOwnerError` | **同名原生迁移** | §13.2.1 closed owner/code shape由`WorkspaceCommandResult`唯一承载；owner/code不从message反解 |
| `CommandDialogRequest` | **同名原生迁移** | §13.2.1唯一shape携immutable `WorkspaceCommandOrigin` + dialog identity；current变化不重定向 |
| `CommandShellEffect` | **同名原生迁移** | §13.2.1唯一shape携application/exact-tab origin；effect executor不得重新解析current |
| `CommandContinuation` | **替代后删除** | 只使用`WorkspaceCommandContinuation`的workspace/tab/session/runtime/generation origin与purpose-bound token |
| `CommandExportPort` | **owner-internal** | job truth不进入outer router；outer只处理slot admission；不从package root导出 |
| `CommandRouteContext` | **替代后删除** | 不再代表application；同tab correlation迁入owner-internal `ProjectCommandPort` snapshot |
| `CommandRouterContextProvider` | **替代后删除** | current-only provider边界删除；Workspace显式索引stable runtime，不做service locator |
| `CommandRouter` | **替代后删除** | 全应用只有一个`WorkspaceCommandRouter`；per-tab `ProjectCommandPort`不公开dispatch bus或adapter |
| `CommandResult` | **替代后删除** | 唯一公开result为`WorkspaceCommandResult`，携origin、Workspace/target correlation与typed domain result |

command领域不设inner compatibility期。当时NPE-CUT必须在同一changeset将“同名原生迁移”名称替换为唯一Workspace-aware shape，并删除所有“替代后删除”名称的实现、导入与产品调用。当前代码已完成该切换：唯一`WorkspaceCommandRouter`、唯一registry和唯一projection owner服务全应用，per-tab只保留exact state/owner port；没有adapter、alias、selector、fallback、旧/new closed union或per-tab第二Router。API Map校准也已经由后继文档批完成。

## 14. 纯 Python 契约测试矩阵

`AUTH-NPE-CUT-CMD-I1-001`已将command-state/Router直接向量落实到`tests/app/test_workspace_commands.py`，并把保留的Workspace lifecycle/Exit行为继续由`tests/app/test_workspace_native_cutover.py`回归；`REPAIR-NPE-CUT-CMD-I1-001`进一步覆盖Move/Trim三种typed intent exactly-once、tab/modal/IME/focus/selection/Project version/Close stale零owner调用、Qt视觉drag先取消，以及真实Widget sink、无sink、partial failure、refresh failure和effect ledger不重放。返修聚焦四文件共565项通过，`tests/editing tests/app tests/ui`联合回归836项通过、1项既有skip。当前Workspace层的per-tab Preview/Export runtime、foreground-loss、global lease及active-task Close/Exit也已有产品代码和聚焦测试；以下矩阵继续作为完整NPE-CUT回归面，Preview/Export的详细领域Contract状态另由后续文档批同步：

1. New A、B 后产生不同且稳定的 tab/session/runtime identity，顺序与 current 正确；切换不替换 owner。
2. Reorder只改变Workspace标签顺序/revision，不改变任一Project、dirty或tab/session/runtime identity。
3. 零标签 Workspace 可 New/Open；pending/失败/cancel 不出现 phantom tab。
4. Open 已打开 location/object identity 只聚焦原 tab，不执行第二次load。
5. 大小写与分隔符按目标目录真实规则等价，不使用全局casefold。
6. symlink、junction、hardlink alias在同一受支持observation/revalidation窗口内均不能形成双开。
7. cached `object_key`发生删除重建、ID复用或volume重挂载后不能单独命中/放行；事务fresh revalidate published claim并在无法同窗证明时安全失败。
8. atomic replace后registry在prepared commit中刷新`object_key`；携带旧identity revision/object key的callback不能恢复旧claim。
9. New/Save As不存在target通过parent physical identity reserve；identity不可取得时publication前失败。
10. network/removable volume的identity或observation窗口改变使operation stale，不重绑盘符、lexical path或旧file ID。
11. A Save As到B路径在publication前拒绝；A/B状态和文件不变。
12. New/Open/Save As reservation失败、取消、storage失败和stale都不遗留占用；cross-purpose release无副作用。
13. A Saving时B仍可edit/New/Open/save/close；只有A持久mutation受限。
14. Save/Save As在external publication前失败或明确`NOT_PUBLISHED`时保留Project、完整dirty、baseline、history、path和可靠目标文件；PUBLISHED后矛盾/OUTCOME_UNKNOWN进入quarantine并不作该保证。
15. A dirty、B clean，Close A Cancel/Save failure不改变B；A仍可编辑。
16. Close A进入partial teardown后只重试剩余child，不能回READY；B不受影响。
17. current switch前selection/playhead已是Project Runtime truth；即使没有QWidget/View restore提交，切换仍能正确完成且不改变两者。
18. current switch先让旧Preview停止发声并稳定暂停；stale/失败的纯View restore提交只被忽略，切回不自动播放，runtime identity不变。
19. QWidget/tab page销毁重建不改变Workspace/tab/session/runtime/task identity、selection、playhead或per-tab restore state。
20. A Export时B可New/Open/edit/save/close，但第二个Export从slot拒绝。
21. Export从A启动后切B，slot/job/progress/receipt仍归A；B不能释放A slot。
22. 关闭Export origin A支持Wait、协作Cancel、Return；terminal前A不移除，关闭B不受阻。
23. A的Export在`runtime_generation=7`启动并绑定generation 7 lease；Close A以exact Close `operation_id`冻结terminal capability再推进到generation 8。generation 7 progress/error、错误operation owner与非匹配terminal均拒绝；exact generation 7 terminal只由原Close operation驱动原coordinator提交terminal并释放该slot一次，重复terminal得到consumed rejection且不发生第二次release；并发Exit只能等待原Close operation terminal，不能接管capability。
24. stale、unknown、cross-tab、cross-job、cross-lease以及没有retired capability的旧generation terminal不能改变coordinator或释放slot。
25. New/Open/Save As/Export initial None只生成exact dialog/token；positive request不带dialog ID仍由continuation record命中exact dialog/origin，cancel payload逐值匹配dialog；current改变不重定向，origin关闭后零副作用。
26. `continue_pending()` closed payload union及token矩阵逐行覆盖；unknown、consumed、cross-tab、cross-purpose、cross-command、wrong dialog/kind/payload token不调用owner、不消费仍live合法token；correctable error保持AVAILABLE，post-call不确定冻结CLAIMED且不重放。
27. A关闭后迟到Preview/AI/media/Export callback不污染B、不复活A。
28. 调用方不能提交scope；menu/toolbar/Panel对同一`CommandId`均由唯一registry definition得到相同scope，registry缺项、重复项或非法definition触发invariant而不是猜测。
29. current-tab command在触发瞬间fresh解析一次；application Exit不属于任何单tab，多余tab target不能改变derived scope。
30. focus-local命令校验tab/focus epoch/selection；文本输入、IME、modal或后台tab不会误收Timeline命令。
31. T在A SAVING仍允许View/Preview/active Export Cancel，P只拒绝A持久mutation；Close与Export Start/Retry由唯一family格拒绝`TARGET_SAVING`且不acquire slot。B命令不受A Saving影响；合法v0.3 Canvas只从同轮ProgramSettings读取且公开reason中没有`CANVAS_UNSELECTED`。
32. Exit整体Cancel在任何teardown/cancel前返回ACTIVE；所有tab与owner仍存在。
33. Exit中一个Save失败时所有tab仍存在，成功Save的tab保持clean，失败tab可重试。
34. Exit WAIT期间仍可整体返回；选择Cancel并确认进入EXITING后不可回退。
35. 所有child terminal前Workspace不CLOSED，Router不产生terminal window-close effect；全部terminal后只生成一个effect ID和执行前B，私有Qt ledger exactly-once执行Close Application，fresh read/completion失败均不重放。
36. workspace/tab/session/project/command/runtime revisions只由各自语义变化推进；B变化不stale A continuation。
37. 三种`WorkspaceCommandPendingKind`构造及字段矩阵逐行验证：lifecycle decision必须continuation/dialog，Close child禁止continuation，Exit child按owner result允许/禁止Return token，Export job禁止Router continuation；EXIT_EXECUTION只在Workspace delivery观察。第11.6节错误仍准确落在operation error、rejection或invariant。
38. `workspace_commands`当前公共面恰好39项且command-state仍10项；每个旧名称都有唯一native shape或明确删除，四个Media confirmation与四个Track payload各自只有一个命令consumer，不存在adapter/alias、legacy/new union、两个Router或公共effect completion；12.2/12.3名称不误入package根/API Map。
39. `movix.core`、`movix.compiler`不新增Workspace/Qt依赖；`movix.app.workspace*`不导入PySide6。
40. `NewWorkspaceProjectRequest`准确验证非空`project_name/sequence_name/timeline_name`、absolute target、replace、完整ProgramSettings与expected revision；Qt只在exact target确认后逐值提供`target.stem`、`"Program"`、`"Timeline"`，非法stem在任何文件/tab副作用前拒绝。Accepted Core create逐值收到三个显式名称，调用方不能传任何app/Core ID，Workspace/Core不从path猜name且各自生成的ID责任、失败退休与不复用均有断言；成功tab display name等于持久`Project.name`。
41. `OpenWorkspaceProjectRequest`只含path/expected revision；v0.3 Open保留文件内Project名称并以其投影tab display name，不按打开路径重命名。legacy零/单Timeline先返回Workspace-owned typed decision/continuation，再只消费匹配decision的显式`ProjectMigrationIntent`与Core `ProjectMigrationResult`。多Timeline、intent mismatch与typed migration error不进入factory，注入main、数组顺序、Qt New名称或自动rate推断均不能改变目标选择。
42. `_stage_project_session()`只接受完整目标Project与匹配的Core v0.3 semantic snapshot；New/canonical/legacy矩阵分别建立空history、revision 0和准确baseline/dirty/source，不存在公开constructor或Legacy candidate输入。
43. `Workspace.get_project_session(tab_id=..., session_id=...)`必须双identity命中；unknown/stale无副作用，无参数/current/path/schema/project-id取得入口与fallback扫描为零。
44. 同一ProjectSession的`editing`object identity稳定；façade字段/alias扫描证明不保存Project/history/baseline/dirty/revision/terminal observation，Save replacement不替换façade但使旧prepared edit stale。
45. ProjectSession active observation的Project、Core snapshot与editing observation来自同一published state且可写alias隔离；CLOSED observation不含Project/snapshot并只返回旧owner terminal editing observation。
46. clean `CANONICAL/LEGACY/RECOVERED`普通Save都返回NO_OP、不生成operation ID、不做I/O或推进revision；dirty canonical成功不建history、不动cursor、不推进project revision。
47. Save As到同一identity退化为Save；到新identity成功在一个组合commit切换registry与session path/source/baseline，不修改持久`Project.name`或由其投影的tab display name，没有任何observer可见半提交。
48. publication plan mismatch/final stale只在external publication前普通拒绝并保持可靠文件；`NOT_PUBLISHED`同样保证文件不变。PUBLISHED后的actual receipt/identity矛盾和OUTCOME_UNKNOWN进入invariant/quarantine，不返回普通RECEIPT_MISMATCH、不自动重试或声称回滚。
49. Save进入SAVING后，Save前prepared execute/undo/redo全部因exact base state identity stale；Project revision相同不能绕过门禁。
50. Close dirty/task缺决定时，直接`Workspace.close_tab()`返回同时含exact decision+continuation的`WorkspaceLifecycleResult(PENDING, pending_kind=DECISION_REQUIRED)`；决定已接受但child未terminal时返回`PENDING + CHILD_TERMINAL`且decision/continuation均None，只由同一operation的匹配child terminal继续。ProjectSession result无PENDING且两个owner都不导入`workspace_commands`。Cancel/Save失败回READY，final close保留旧façade terminal observation。
51. §12.5.6逐行断言：ProjectSession详细error变化必推进session revision；只有tab-owned projection实际变化才推进tab revision，纯child error变化为0；B变化不推进A或workspace revision。
52. 实现与调用点扫描证明ProjectSession dirty只消费Core `ProjectSemanticSnapshot`；旧DocumentSession/storage迁移条目各有目标测试或删除断言，NPE-P1不可达，NPE-CUT后无selector/fallback/双owner。
53. A返回Close `PENDING + DECISION_REQUIRED`后，用户切换current到B并使`workspace_revision`推进；只要A的operation、decision、tab/session/runtime identity及其相关revision/generation仍fresh，A的合法continuation继续被接受且只作用于A。B的ProjectSession/Runtime/tab不变，current仍为B；实现不得要求或比较continuation上的全局Workspace revision。
54. A/B均dirty时，初始Exit decision按Workspace业务顺序包含A/B全部observation；一次完整plan可令A=Save、B=Discard，调用方颠倒tuple顺序不改变owner执行顺序或结果。
55. 初始Exit decision后整体`cancel=True`返回ACTIVE，断言Exit新触发的serialization/storage Save、task action、teardown调用全部为零，所有tab/dirty/path/task truth不变；既有Save/Close继续原owner，`cancel=True + exit_plan`构造被拒绝。
56. 对Exit plan分别注入missing、duplicate、extra、clean/dependency-tab item、missing/duplicate/cross-operation lifecycle item、cross-tab session/runtime/task或wrong action，均返回`EXIT_PLAN_INVALID`、零新增副作用且fresh token可用修正后的完整plan重试；wrong workspace/operation/decision返回`OPERATION_STALE`且不能复活旧operation。
57. captured Exit decision/plan后current从A切到B，合法resume仍命中同一Workspace aggregate operation且按frozen A/B顺序执行，current保持B；existing Save/Close origin也保持A，不重新解析current。EXIT_PREPARING中的reorder/New/Open/edit、新Save/Save As/Close/第二个Exit均typed拒绝。
58. plan claim前existing operation terminal、tab/session/runtime revision/generation或active task observation发生合法变化时，原Exit token被消费；fresh全集仍有dirty/dependency/task则在fresh `WorkspaceState.exit_delivery`公开aggregate decision/continuation，已无待决定/等待项则不造空decision并公开EXITING CHILD_TERMINAL。两者在fresh guard前不启动新增Exit副作用；门禁下本不可能的owner replacement、ledger重绑或丢失进入invariant/quarantine。
59. A Save成功、B Save明确`NOT_PUBLISHED`失败时返回`PENDING + DECISION_REQUIRED + replacement decision/continuation + B exact error/result`；A保持clean可见，B保持dirty，全部tab仍存在，未处理tab不变。
60. 使用replacement plan retry B时不再为A创建Save operation、temp或publication；B成功后A/B均保持各自真实baseline，completed journal不能把A回滚成dirty。
61. A partial Save成功后整体Return令Workspace回ACTIVE并停止后续Save/cancel/teardown；A的真实文件与clean baseline保留，B及未处理tab保持原状，无跨文件补偿或回滚。
62. 同一Exit continuation并发resume只有一个`AVAILABLE -> CLAIMED`成功；其他调用typed拒绝，所有Exit-owned Save/publication、task action与terminal effect各自至多执行一次，既有operation不因竞争被重复resume。
63. 已消费decision、replacement decision旧token、Wait阶段旧token及terminal operation replay均无副作用且不推进revision；rejection顶层不返新token，但fresh `workspace_state.exit_delivery`可保持并公开owner已经存在的当前replacement/EXITING/CLOSED投影。replay不能重复completed/existing Save、重复task action、接管Close ledger、重复移除tab或重复窗口关闭授权。
64. Exit内某tabpublication返回`PUBLISHED`后，receipt/identity/composition矛盾进入quarantine；不得返回普通Save失败、replacement retry或ACTIVE，也不得执行后续Discard/close。
65. Exit内某tabpublication返回`OUTCOME_UNKNOWN`时进入quarantine并保守保留reservation/owner；不得自动retry、discard prepared、声称文件未变或将tab伪装为原dirty READY。
66. active task item必须匹配exact `tab_id + runtime_id + task_observation_id`且action属于owner给出的`allowed`；Wait保持EXIT_PREPARING并可整体Return，Cancel/Abandon在EXITING acceptance前调用次数为零，acceptance后只向原coordinator发送一次。late/cross-job/cross-generation terminal零副作用，Abandon不生成远端cancel terminal。
67. dirty/existing dependency/task均无时不产生空decision；有child则直接`PENDING + CHILD_TERMINAL`且无continuation，无tab/child时可直接COMMITTED/CLOSED。
68. EXITING中逐个ProjectSession terminal但任一child尚未terminal时，全部tab identity仍在Workspace且Workspace不能CLOSED；最后一个exact child terminal后才一次组合移除全部tab、current置None并提交CLOSED。
69. terminal window-close授权effect在Workspace CLOSED后最多生成一次；重复child terminal、operation replay、第二次native closeEvent都不能再生成effect。
70. 构造器/结果/delivery矩阵逐分支验证：普通DECISION_REQUIRED不允许error；delivery的EXIT_EXECUTION只允许无decision/error且携AVAILABLE Return-only continuation，而top-level `WorkspaceLifecycleResult(PENDING, EXIT_EXECUTION)`必须拒绝；执行中Return已claim只允许EXIT_PREPARING CHILD_TERMINAL、无continuation且`continuation_claimed=True`；Wait CHILD_TERMINAL携AVAILABLE continuation，EXITING CHILD_TERMINAL禁止continuation且claim=false，CLOSED delivery固定COMMITTED且无pending payload。除delivery-only execution progress外，同一Exit result与其state delivery逐值一致；existing operation result的顶层字段不被Exit污染，invariant/quarantine不得伪造成普通`WorkspaceLifecycleResult(REJECTED)`。
71. A在Exit admission前已进入Save/Save As：Exit成功进入EXIT_PREPARING并显示`ExitLifecycleDependencyObservation`，result与`workspace_state.exit_delivery`公开同一Return-only Wait continuation，不取消、接管、追加temp/publication或重复Save；整体Return只结束Exit并清空delivery，原Save继续。
72. existing A Save terminal成功时，原operation先提交真实baseline/clean，Exit同一Workspace publication生成fresh decision delivery或进入EXITING delivery；失败/NOT_PUBLISHED时原Save result保留A exact error/inner result，delivery公开A最终dirty与完整replacement且不复制error；Save As成功时replacement使用同一次组合commit后的fresh canonical path/source。OUTCOME_UNKNOWN或PUBLISHED后矛盾沿原operation进入quarantine且无replacement/Return/retry。current已切B不改变A origin。
73. A在Exit admission前已有`CLOSE_PREPARING/CLOSING` Close：Exit只提交WAIT item并保留原operation/continuation/retirement ledger；原Close取消后delivery的fresh replacement仍含A，原Close成功后A由原operation移除且replacement不再含A，已无待处理项则delivery直接为EXITING CHILD_TERMINAL。重复/cross-operation terminal不能由Exit claim。
74. lifecycle dependency plan item分别覆盖missing、duplicate、wrong tab/session/owner operation与非WAIT action；全部在新增Exit副作用前拒绝，合法WAIT进入`PENDING + CHILD_TERMINAL`且result/state公开同一Return-only continuation；调用方随后只通过fresh result.workspace_state或`observe()`取得replacement/EXITING/CLOSED，不读取私有registry或重放Wait token。
75. `AI/APPLYING`与`EXPORT/COMMITTING`的`ExitTaskObservation`可以合法构造exact `(WAIT,)`；任何CANCEL/ABANDON plan item被拒绝，原子终态前不关闭标签或Workspace。
76. 可协作取消的`EXPORT/RUNNING`可构造`(WAIT, CANCEL)`；只支持本地放弃的AI/media task构造`(WAIT, ABANDON)`，ABANDON撤销结果接受权但不会声称远端已停或伪造cancelled terminal；`AI/CANDIDATE_READY`准确使用`(ABANDON,)`。
77. Qt仅从aggregate decision即可按tab显示task `kind/phase/display_label/phase_label/allowed/action_summaries`及existing lifecycle `operation_kind/status/wait_summary`；扫描证明UI不读取registry/coordinator，DTO不含job ID、progress、receipt、error、lease、token或journal。
78. existing Save成功且B仍dirty、existing Save失败、Save As成功切path、Close取消、Close成功移除tab、terminal后直接EXITING/CLOSED逐项断言：原operation result矩阵不变，同一result的`workspace_state.exit_delivery`与随后相同revision的`observe()`逐值相等。另以barrier竞争Return与terminal，断言仅一方消费Wait token：Return先胜时Return +1、随后原terminal独立+1且不推进Exit；terminal先胜时原terminal与Exit delivery合并+1、Return stale +0。旧Wait token replay零副作用/零revision，fresh state只公开owner当前delivery，push payload不携带decision/continuation。
79. 使用barrier阻塞第一个Exit-owned Save的freeze/storage prepare：plan claim snapshot为EXIT_PREPARING/PENDING/EXIT_EXECUTION、phase PREPARING并仅公开新execution Return token；旧plan token replay为OPERATION_STALE且revision +0。Save admission恰好+1，barrier期间重复`observe()`逐值相等且revision +0，不读取任何private registry。
80. 使用barrier阻塞`publish_prepared()`：取得external publication权先把phase从PREPARING发布为PUBLISHING且workspace revision恰好+1；barrier期间delivery保持PENDING/EXIT_EXECUTION、同一AVAILABLE Return token，ProjectSession仍SAVING。PUBLISHED后不存在独立COMMITTING snapshot，observer只看到terminal组合publication。
81. A/B均选Save：A terminal成功时session/tab/clean/completed、phase恢复PREPARING及同一AVAILABLE Return delivery合并+1；B admission必须后续另+1。barrier让Return分别在A/B之间和B prepare/publish中获胜：前者立即CANCELLED且B零admission，后者先PENDING/CHILD_TERMINAL、claim=true且不取消B，B普通terminal后同一次+1回ACTIVE；成功保持clean，NOT_PUBLISHED失败保持dirty/error。terminal先胜时，成功先公开仍可claim的quiescent boundary；失败则replacement消费旧execution token，旧Return请求stale +0且可从fresh delivery取得replacement。
82. 仅Discard plan在plan claim +1后公开PREPARING/EXIT_EXECUTION/AVAILABLE Return且零Discard副作用；Return与EXITING acceptance用barrier竞争同一token，Return先胜为CANCELLED/ACTIVE +1，acceptance先胜为EXITING/CHILD_TERMINAL +1且Return stale +0。执行中Return token replay、旧plan token及terminal replay全部副作用/revision为0；OUTCOME_UNKNOWN/PUBLISHED后矛盾始终quarantine而不回ACTIVE。
83. A为existing Save/Save As/Close dependency、B为Exit-owned Save；用barrier阻塞B freeze/storage prepare并参数化A成功、普通失败、取消及Close成功移除tab。A原invocation按原矩阵返回且其state显示B仍SAVING与同一EXIT_EXECUTION delivery；AVAILABLE token逐值不变，CLAIMED token继续隐藏。A terminal+journal恰好+1，不发布replacement、Wait或EXITING，不取消或重复admit B；current切换不改变A/B origin。
84. 在B进入PUBLISHING后以barrier阻塞external publication并参数化A Save/Save As/Close terminal；A成功切path、失败/取消保留dirty、Close取消保留tab、Close成功移除tab均只更新fresh journal并保持B owner/phase。随后参数化B成功、NOT_PUBLISHED、OUTCOME_UNKNOWN：前两者在B terminal的唯一+1中结合A fresh事实作resolution，OUTCOME_UNKNOWN进入quarantine；A error不得复制到Exit delivery，已移除A不得进入replacement。
85. A Save完成、B尚未admit的quiescent boundary让Return先取得gate：Return invocation返回exact `CANCELLED`及revision r+1的ACTIVE/delivery=None snapshot；原in-flight plan invocation最终返回字段逐值相同的`CANCELLED`和同一snapshot但revision增量为0。B admission、第二Cancel publication、terminal effect与`WorkspaceInvariantError`均为零；旧plan/execution token及第二Return固定stale +0。
86. Discard-only plan在pre-EXITING boundary用barrier竞争Return与acceptance。Return先胜时Return与原plan invocation均返回同一`CANCELLED` ACTIVE snapshot，只有Return +1且零Discard/teardown；acceptance先胜时原plan返回exact `PENDING/CHILD_TERMINAL` EXITING snapshot，Return返回`REJECTED/OPERATION_STALE`及其取得gate时的fresh EXITING或更晚CLOSED snapshot，只有acceptance +1、Return +0，window terminal effect最多一次。
87. A普通terminal在B执行中留下remaining dependency或Wait task；B成功terminal后必须在同一+1 publication转`WAITING_FOR_TASK`，复用plan claim时创建的exact execution Return continuation identity，不创建新token。断言公开registry中恰好一枚AVAILABLE token；若原token已CLAIMED则B terminal优先完成ACTIVE且delivery=None，不得恢复AVAILABLE或进入Wait。
88. 对A terminal、B terminal及其duplicate/cross-generation callback逐项记录revision：A首次普通terminal+journal +1，B首次terminal+replacement/同token Wait/pre-EXITING +1，折叠A事实与Wait transition均不另加；A/B重复terminal、旧Wait/plan/execution token replay、无变化observe全部+0且不重复Save、replacement、Cancel或terminal effect。
89. 分别令A existing operation和B Exit-owned Save得到`OUTCOME_UNKNOWN`或PUBLISHED后receipt/identity/composition矛盾，并与AVAILABLE/CLAIMED Return竞争。首次quarantine publication消费/隐藏全部Exit continuation且优先于Return、dependency replacement、Wait和ACTIVE；B已admit时仍只完成其exact terminal而不被A取消或重新admit。后到Return/replay不得构造普通失败result、不得推进revision，A/B owner truth与reservation保守保留。
90. `CommandId`按表格精确为28项，`EDIT_APPLY_PROGRAM_SETTINGS = "edit.apply_program_settings"`严格位于Delete之后；22 PRODUCT/6 FEATURE_UNAVAILABLE、per-tab 21项及Workspace 28项均有序唯一，reason仍31项，公共名称仍31项且无alias。
91. New initial None只登记一枚`NEW_PROJECT_TARGET` continuation；逐项Cancel path、拒绝overwrite、Cancel Canvas、未确认Create、raw非法、非法target stem、Workspace stale、path observation stale及publication `NOT_PUBLISHED`，断言零新文件/标签/published owner且reservation/staged owner全部释放。
92. New只能在exact path及overwrite决定后确认Canvas；每个dialog初始独立未确认，visible preset、点击Landscape/Portrait/Custom及字段编辑都不算确认并保持Create disabled。只有本次显式Confirm Canvas且完整解析成功才启用Create；其后任一preset/字段变化或改回旧值均重置确认且不自动恢复。positive resume逐值交付固定30/1、完整ProgramSettings以及Qt在exact target后显式提供的`target.stem`/`"Program"`/`"Timeline"`；Workspace/Core不猜name、rate或Canvas。New成功tab名来自持久Project name，Open保留文件内名称，Save As不重命名。
93. Program Settings Apply对wrong payload、无tab、Saving、Close/Exit、modal/IME及A/B stale逐项在owner前拒绝；普通text field focus与valid explicit local click可形成一次invocation，且没有menu/toolbar/global shortcut第二入口。
94. Router只构造一个包含单一`ReplaceProgramSettingsEdit`的准确`ProjectEditRequest`。Canvas-only、rate-only及两者同时改变各返回最多一个COMMITTED entry；相同完整settings返回NO_OP且entry/cursor/redo/dirty/revision全不变。
95. 参数化非法Canvas与“typed settings合法但新edit rate使现有graph非法”：raw非法零dispatch，后者返回`EXECUTED + ProjectEditResult.REJECTED`；两者Project/history/dirty不变并保留可修正草稿/typed cause。
96. A/B分别建立不同settings草稿并交错切换、Apply、Undo/Redo与关闭；旧A invocation/result不修改或刷新B，A关闭销毁draft，A Project revision推进使旧draft失效并从fresh Project重投影。
97. COMMITTED准确推进project/session/tab revision各一次、workspace revision零次、current组合的两级command revision各一次；NO_OP/typed editing rejection/disabled/stale/cancel全部为零，typed edit error只在result中返回且不写ProjectSession `last_error`。在commit后分别注入observer与invalidation失败，command仍返回`EXECUTED + ProjectEditResult.COMMITTED`，只记录诊断并由fresh Project observation恢复显示。
98. Apply -> Undo -> Redo -> Save -> Close/Reopen逐步验证完整ProgramSettings规范等价、dirty/baseline正确、Save不进history、v0.3不含draft/selection/playhead/history/revision；Preview/Export test doubles只能读取Project observation，不能覆盖Canvas。
99. 分别令editing owner抛出未知异常、返回非法shape及违反`ProjectEditSession`协议，断言按§11.5 fail-fast且不构造普通`WorkspaceCommandResult(OWNER_ERROR)`；每次invocation对editing owner最多调用一次，protocol violation后不自动retry、不再次调用owner、不用Qt draft伪造成功或失败，后续显示只取fresh Project observation。

应直接复用现有测试向量的行为族包括：publication前完整准备、verified atomic publication、receipt/target/hash相关性、完整snapshot dirty、Save失败不推进baseline、history事务原子性、fresh A/B/C、token purpose/identity/不复用、无效token无副作用、late Export event丢弃、cooperative cancel、partial close只重试剩余步骤。可以重写fixture与owner，不要求保留原测试绑定的类。

## 15. 真实 Qt Smoke 矩阵

`AUTH-NPE-CUT-CMD-I1-001`已使用PySide6 6.11.1 / Qt 6.11.1启动真实`python examples/timeline_viewer.py`原生窗口；Windows UI Automation确认窗口可响应、File/Edit菜单与Main toolbar可访问，同一干净无selection工程下Save/Undo/Redo/Delete/Split均disabled而New/Open均enabled，并从File -> Exit完成终止。桌面解锁后，用户进一步完成人工M01–M08：A/B command-state与Undo隔离、Delete长按单事务、drag-active Delete门禁、文本/IME/modal优先级、menu/toolbar/shortcut一致性、无可见fresh playhead时Split保持disabled、exact target Close及aggregate Exit exactly-once均通过；窗口无traceback、重复关闭或跨标签污染。`REPAIR-NPE-CUT-CMD-I1-001`的Move/Trim、drag中切标签/modal/selection取消与真实/缺失effect sink等R1–R7针对性人工验收也已由用户逐项确认全部通过，`REVIEW-NPE-CUT-CMD-I1-002 = Accepted`。当前代码还已接入Canvas/Program Settings、per-tab Preview/Export runtime与active-task Close/Exit；以下仍是完整产品smoke面，不把既有历史验收扩写为本次文档任务的新人工验收：

1. 同一窗口创建/打开A、B、C，拖动顺序和切换不会重建或清空其他工程。
2. 再次Open A、通过symlink/junction/hardlink打开A，均聚焦已有标签并给出可理解反馈。
3. A Save As到B路径明确拒绝，两个标签和磁盘文件都保持正确。
4. A dirty/B clean关闭A的Cancel、Save failure、Retry不影响B。
5. A播放时切B：A立即静音并稳定暂停；切回A不自动播放。
6. A Export后切B，B可正常工作但第二个Export被明确阻止；A继续显示任务/结果。
7. 关闭A active Export分别验证Wait、Cancel、Return；关闭B不受A Export阻止。
8. Save As/Close dialog打开期间切换标签，结果只作用origin；关闭origin后迟到结果不作用新current。
9. 销毁并重建一个tab page后，tab身份、selection、playhead、任务和restore state正确。
10. 多dirty标签+active task时分别从菜单Exit和窗口关闭进入同一汇总；Cancel不关窗口，Save失败保留全部标签，全部terminal后只关闭一次。
11. keyboard/toolbar/menu/Panel对同一CommandId得到一致enabled/reason；focus在Timeline、文本框、modal和后台tab时不误路由。
12. 控制台无cross-tab traceback、线程销毁警告、重复window close或迟到callback污染。
13. New依次选择path、确认overwrite与显式Canvas；初始可见Landscape、点击Landscape/Portrait/Custom及字段编辑后Create均保持不可用，只有本次点击Confirm Canvas且完整解析成功后才启用；其后任何preset/字段变化或改回旧值都再次禁用。New始终显示只读30/1，任一步Cancel均无新文件或tab。
14. Landscape、Portrait及Custom各在独立fresh dialog中选择并点击Confirm Canvas后创建一个工程；每个Project及tab display name等于所选target的exact stem，保存重开后名称、width/height/PAR及30/1逐字段一致。Open不按路径改名，Save As到不同stem后Project/tab名称不变，Canvas不随媒体或窗口形状改变。
15. A/B Program Settings panel显示各自完整settings；A draft切B不出现在B，关闭A不残留draft或迟到反馈。
16. A Apply Canvas-only、rate-only和完整settings后各最多出现一个Undo entry；Undo/Redo逐字段恢复，dirty、Save与重开一致。
17. 相同settings显示NO_OP而不增加history/dirty；非法raw input及会使现有graph非法的rate给出可理解typed error，Project和表单成功态不被伪改。
18. Apply期间切tab、Saving、Close/Exit、modal、IME或竞争Project edit时旧intent不作用A/B错误工程；成功只刷新origin panel并从fresh Project显示。
19. Preview/Export从exact per-tab Project observation读取与Timeline/Program Settings panel相同的ProgramSettings；无Canvas preset、Panel或runtime第二truth。

## 16. 当前实施状态与剩余边界

| 契约边界 | 当前实际行为 | 当前剩余边界 |
| --- | --- | --- |
| Workspace持有多个tab/current/registry | NPE-CUT工作树已有原生`Workspace`与A/B/C tab测试；Workspace唯一拥有tab集合、顺序、current、canonical path registry/reservation和aggregate Exit | 本页所述Workspace切换已接入产品；相关文档/API Map、自动代码、owner、依赖门、最终代码态人工证据和战略审核均已完成。v0.4-only Media cutover已提交为`21c54e4` |
| 每tab唯一`ProjectSession`、Core v0.4 snapshot与stable editing façade | 公共writer/schema为v0.4；每标签graph、ProgramSettings、expected media baseline、history、dirty、revision和commit由同一ProjectSession边界管理 | Save As只改变document encoding/context/path projection，不改变semantic Project、history、dirty或project revision |
| New/Open新增tab或聚焦existing | 原生Workspace lifecycle与Qt入口已有实现证据 | legacy document-switch只作为测试语义来源，不恢复 |
| 每tab稳定runtime | app composition按tab/runtime持有exact coordinator并向`WorkspaceWindow`发放单次opaque drag binding；binding在owner mutation前原子重验current/READY/generation/Project edit version/focus/selection/modal/IME，Qt只暂存binding与View record | Qt Widget不持有Project/history/editing façade；tab/focus/selection/Project version/runtime/Close变化先取消旧视觉drag，不重定向current |
| outer Workspace Router + per-tab boundary | `WorkspaceCommandRouter`已实现lifecycle、Undo/Redo/Delete/Split、Track Rename/Reorder/Add/Remove、Program Settings Apply、Media Import、Strict Media Relink、Strict Media Replace、Strict Stream Reselect、Timeline viewport及typed dialog/PENDING/effect边界；当前39项registry由唯一私有projection owner生成，其中 Diagnostics 为 application-global effect，Timeline viewport 为唯一 target-scoped shell effect，正式 Media Import、Strict Relink、Strict Replace与Strict Stream Reselect为Project mutation routes，已删除Media Panel command/effect | `workspace_commands`公共名称为39项、`movix.app.__all__`为152项且唯一；没有inner Router、第二command bus或新增reason/status DTO |
| New Canvas与existing Program Settings panel | `REPAIR-NPE-CUT-CAN-I1-002`已使Landscape/Portrait/Custom全部只更新dialog-local草稿并清除确认，只有显式Confirm Canvas才启用Create；Qt在exact target后向既有New request显式提供`target.stem`/`"Program"`/`"Timeline"`，tab继续投影持久`Project.name`。连续New隔离、字段/preset失效、非法或未确认零副作用、Open/Save As/legacy不重命名均有真实PySide6 offscreen与app聚焦回归证据 | 未新增owner、公共API或第二路线，也未改变publication、Program Settings Apply及legacy owner；后续NPE-CUT最终验证和人工验收已通过，旧Canvas session/default不得恢复 |
| origin-bound多tabcontinuation | Workspace lifecycle/Exit与New/Open/Save As/Export dialog continuation均绑定workspace/tab/session/runtime/operation或application origin | token按purpose/dialog/command/origin逐值校验；current变化不重定向，unknown/mismatch/stale在owner副作用前拒绝 |
| 多origin continuation驱动 | Workspace lifecycle/Exit Qt driver及target dialog `continue_pending()`均消费origin-bound token；replacement决策换新token，Exit execution/Wait Return按Contract复用outer identity | current变化不重定向origin；driver只观察owner或提交exact resume，timer不是owner |
| Workspace聚合Exit | 原生aggregate Exit与QMainWindow closeEvent/terminal driver已有实现和Qt测试 | 已接受lifecycle/Exit语义不在本批重审；command-state只准确投影其status |
| global Export slot + origin coordinator | Workspace唯一拥有global lease；真实per-tab `_WorkspaceExportRuntime`、origin job/slot、command组合及active-task Close/Exit交接已经接入产品并有聚焦测试 | 本页只记录Workspace归属、lease与lifecycle交接；Export Plan、Backend与Coordination详细Contract已经由后继文档批同步 |
| per-tab Media observation composition | Workspace仍只创建一个`MediaObservationOwner`，Preview/Export与Media Relink/Media Replace/Media Stream Reselect各自在启动或提交前通过同一owner取得fresh final batch；Panel Recheck仍是只读观察，Strict Relink/Replace/Stream Reselect confirmation才进入Router/ProjectSession | batch scope/provenance、typed blocked状态、cancel/stale/late callback和标签隔离继续由media/preflight/Preview/Export/Media Contract拥有；完整Media Panel仍未实现 |
| path双键registry/reservation | 原生Workspace path identity/reservation与prepared publication已有实现证据 | command-state只消费它们的typed lifecycle投影，不复制path truth |
| View可重建 | `WorkspaceWindow`已有per-tab Timeline/Preview/Export View与独立`_TabRuntime`，私有focus/modal/IME/drag interaction adapter只投影exact tab；QAction只投影公开snapshot，私有effect executor按ledger exactly-once执行 | Qt不持有Project/history、Preview/Export job truth或第二command truth；未来View回收策略仍须保持同一runtime identity |

当前Workspace、lifecycle、command delegation与Qt composition已切换到v0.4/Expected Media原生路径，不提供compatibility路径。Preview/Export只消费Program + shared preflight + semantic target；API Map、`PROJECT_CONTEXT`和`DOCUMENTATION_INDEX`已按当前代码同步。002T最终全量自动门与正式`movix`人工smoke状态以`PROJECT_CONTEXT.md`为准。README按项目策略继续延期。

## 17. 未决实现风险与后继边界

本 Contract 不留下产品选择题，但实现仍有以下需验证风险：

- 各目标平台能否为支持的local/network/removable volume提供同一observation/revalidation窗口内可关联的directory/file identity；底层ID可能改变或复用，实现不能承诺跨时间稳定。无法fresh复核或无法界定窗口的volume必须明确不支持可写Workspace，不能降级正确性。
- atomic publication后file object identity更新与registry commit必须在平台adapter、storage receipt和Workspace之间形成可证明的handoff；实现前需要覆盖replace、ID复用、remount和失败注入。
- runtime retirement ledger必须证明“exact operation owner冻结capability、推进generation、原coordinator terminal、slot/lifecycle release、标记consumed”的次序和最多一次语义；跨线程实现尤其需要避免operation owner被重绑、coordinator已terminal但slot永久占用，或重复terminal双重release。
- `CommandId` registry必须覆盖全部可触发命令且definition唯一；组合gate新增或版本迁移遗漏属于composition invariant，不能退回调用方自选scope/policy。
- Canvas纵切已保持 per-tab snapshot 21 项；当前总 registry 为29项，其中 Diagnostics 是独立 application-global effect，不是 Canvas 命令。`REPAIR-NPE-CUT-CAN-I1-002`的自动证据已证明三种Canvas都只由Confirm Canvas建立本次确认、New名称准确来自exact target stem，并且没有临时 Canvas “open settings”命令、跨dialog确认状态、session default、旧Canvas adapter或Qt直调editing；Canvas/New针对性真实产品复测`CAN-R1 = PASS`，已确认Landscape、Portrait与Custom均要求显式Confirm Canvas。该证据本身只关闭Canvas/New针对性复测，后续NPE-CUT最终综合人工验收也已通过。
- 多tab Exit的UI交互必须清楚表达“仍可整体返回”的`EXIT_PREPARING`与“已不可回退”的`EXITING`，否则用户可能误解task cancel。
- partial teardown、slot conservative hold和invariant diagnostic需要Recovery/Diagnostics后继集成，但不能先发明Recovery格式。
- Project级统一history及Core v0.3 snapshot已经装进每标签同一ProjectSession owner；后续实现不得恢复TimelineEditSession、DocumentSession、旧ProjectSnapshot或分离的history/commit owner。
- Monitoring后继Contract必须消费foreground lease和origin identity，不得重新建立current-preview truth。

本Contract主体已于2026-07-27经战略总对话复审接受；command设计返修由`REVIEW-NPE-CUT-CMD-D1-002`接受，opaque drag binding与真实effect outcome返修及R1–R7人工验收均已通过并由`REVIEW-NPE-CUT-CMD-I1-002`接受，command纵切不再等待复审。`AUTH-NPE-CUT-CAN-D1-001`最初在§13.2.10封闭Canvas/ProgramSettings设计，`REPAIR-NPE-CUT-CAN-D1-002`按最新战略裁决把它修订为三种Canvas统一显式Confirm，并锁定Qt New的target-stem Project命名及Open/Save As不重命名边界；`REPAIR-NPE-CUT-CAN-I1-002`现已完成该窄范围Qt实现，真实PySide6 offscreen两份Qt文件75项及app New/Open/Save As聚焦13项通过且无skip，Canvas/New针对性真实产品复测`CAN-R1 = PASS`并确认Landscape、Portrait与Custom均要求显式Confirm Canvas。该Canvas人工证据本身只关闭Canvas/New针对性复测；此后的NPE-CUT完整自动门、最终代码态正式`movix`人工复验与战略审核也均已通过。当前Workspace层的per-tab Preview/Export runtime、foreground-loss、global Export lease与active-task Close/Exit已接入真实产品；Preview/Export详细Contract、API Map、`PROJECT_CONTEXT`和`DOCUMENTATION_INDEX`已经同步。Monitoring后继仍须消费foreground lease与origin identity，不得重建current-preview truth。v0.4-only Media cutover已提交为`21c54e4`；README延期且不是门禁。

## 18. v0.4-only Media Admission reset（既有设计Accepted；001D4最终人工门通过；001C2完成app/storage/Open与Accept链删除，001C3完成Preview/Export batch-only接线，本批删除轻量Media Panel路线）

本节显式supersede本文中把`ACCEPT_CURRENT_MEDIA`、接受事务/continuation、legacy Open/migration或opaque locator描述为未来产品边界的内容；原Workspace、ProjectSession、command delegation、Close/Exit和Export lease契约不变。

### 18.1 删除的产品与公共路线

- 删除`CommandId.ACCEPT_CURRENT_MEDIA`、command registry定义/投影、command invocation/result分支、dialog/continuation/effect、轻量Media Panel/Recheck按钮与快捷入口；未来完整Media Panel不在本批实现。
- 删除Expected Media acceptance coordinator、editing baseline acceptance change、ProjectSession接受事务、对应Undo/Redo语义及全部Accept专用公共导出。代码真实API数量只在实现cutover完成后同步，设计阶段不得提前修改API Map或伪造新计数。
- Open只接受`movix.project.v0.4`；删除v0.1-v0.3 reader/migration、legacy source kind、旧入口和由schema/异常触发的fallback。
- 删除opaque legacy target及其decoder。Simple Plan使用唯一严格local locator codec生成v0.4 semantic target，不建立第二reader或兼容adapter。

当前不保留独立Recheck command。每标签私有Media Panel runtime可以保存本标签的Asset选择并对选中项向Workspace唯一`MediaObservationOwner`请求只读Recheck；它使用exact tab/session/runtime/project/source-context correlation，不经Router或`ProjectSession` transaction，也不修改Project、history、dirty、revision或baseline。选中项的Strict Relink/Strict Replace/Strict Stream Reselect review同样经该owner取得候选fresh batch，但明确确认后才分别提交 `MEDIA_RELINK`/`RelinkMediaAssetEdit`、`MEDIA_REPLACE`/`ReplaceMediaAssetEdit` 或 `MEDIA_RESELECT_STREAMS`/`ReselectMediaStreamsEdit` 与唯一`ProjectSession` transaction；取消、stale、失败和不兼容候选不修改Project。Preview与Export分别从同一owner取得fresh batch并投影`unverified/match/changed/missing/unsupported`的typed消费结果；正式 Media Import 已由 `MEDIA_IMPORT` Review/Project transaction 接入并不复用被删除的Accept命令，完整Media Panel恢复能力仍由后继产品流程拥有。

### 18.2 owner、事务与revision

- 正式Import把用户选定/探测/绑定且通过校验的完整媒体事实与新Asset在同一个Project transaction中提交，首次建立expected baseline。
- 显式Replace以用户选择的新媒体和fresh完整证据在同一个Project transaction中更新semantic target、映射后的Stream媒体事实与expected baseline，并保留既有Stream/binding identity。
- Relink只改变同一Asset的semantic target；它不得建立、替换或清空expected baseline。随后fresh observation必须与原预期比较，因此可能得到`match/changed/missing/unsupported`。
- observation、preflight、Preview/Export runtime与Export job baseline都不改变Project/history/dirty/revision。每标签私有Media Panel selection与选中项Recheck是只读runtime observation；Strict Relink review的候选delivery仍是只读证据，只有用户确认后才成为`MEDIA_RELINK` command并由`ProjectSession`消费`RelinkMediaAssetEdit`。所有请求和结果必须保持其发起标签的exact correlation，stale/cancelled/closed delivery不得写入任何Project或其他标签；成功事务恰好一次推进Project、history、dirty和Project revision。

### 18.3 原子实施边界

实现必须在同一最终changeset中切换v0.4-only Open/reader、strict Simple Plan locator、Workspace observation composition、Preview/Export admission及全部真实consumer，并删除Accept、legacy、opaque、migration、轻量Media Panel/Recheck command、fallback、兼容字段和旧测试oracle；fixture、example和smoke按唯一v0.4路线重建。不得提交只被测试消费的中间生产API，不得保留双reader、双owner、feature flag或异常fallback。

001C2已删除本节要求删除的app层路线：`ACCEPT_CURRENT_MEDIA`命令/registry/continuation、acceptance coordinator/事务、legacy Open/migration/source和opaque target。001C3已将Qt Preview/Export runtime接入Workspace唯一owner的batch-only路线；本批删除`movix.ui.qt._workspace_media`、轻量Media Panel/Recheck command/effect、interaction字段和Qt旧调用方。001D1 artifact重建、001D2完整自动门与001D4正式`movix`人工smoke均已通过。完整Product场景和未来完整Media Panel仍未完成，不得宣称Media产品场景完成。

## 19. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 Accepted

001F7 的当前 Contract 实施状态为 Accepted。Workspace command registry 精确为 29 CommandId、7 shell effect、23 PRODUCT / 6 FEATURE_UNAVAILABLE；Qt 只创建 12 个与 registry 对应的 QAction，Product Menu 根层只有一个 Diagnostics… action。WorkspaceCommandRouter、per-tab delegation、application interaction gate 与 effect ledger 继续由既有 owner 拥有；Diagnostics 沿 shared Router/effect executor 进入同一个 WorkspaceWindow，不建立第二 bus、Router、QAction 或 global callback。

Diagnostics 是 application-global、无 target、无 payload 的 read-only shell effect。WindowModal dialog 在交互前发布 modal projection，finished、创建/打开失败和 focus restore 通过唯一 live reference exactly-once 清理；Copy/Open Log Folder/Retry 是 dialog-local，不改变 Workspace command registry 或 continuation。Copy 使用 runtime 新鲜 redacted payload，Details 权限不进入 Copy；Open Folder 只消费 runtime 的同一路径。

001F7 不改变 Workspace、ProjectSession、Project、history、dirty、revision、Recovery、tab/current、path registry 或任何公共 DTO/API。001E4、001E4R、001E4R2 的 DECIDED 历史记录与 001E5 的设计 Accepted 登记保持原样；当前实现证据和剩余非目标见 Local Diagnostics Runtime §24。

## 20. REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8（FDL-03）Accepted

`REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted` 只 `REOPEN` 与 Workspace 相关的 001E2 / `RDI-REQ-074`–`079` / `RDI-SC-037`–`041` 旧表述，即 Debug 仅复用已接纳事件和完整路径/过滤 stack；它 `SUPERSEDE WITH one application-private canonical typed observation input, one filtering pipeline, and four independent runtime-owned sink profiles`，唯一细节 owner 为 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §25。它不重开本 Contract 的 Workspace、ProjectSession、tab/current、origin、revision、continuation、cancel/stale/closed 或错误 owner；后续 G2A 实施状态见 §22。

Workspace、ProjectSession、Preview 和 Export 继续只签发其 own-safe origin/correlation：operation、task/job、tab/session、Project/source revision、generation、phase/lifecycle 及稳定 code。它们不得自行生成 Diagnostics runtime、redaction、file/terminal writer、raw `LogRecord` handler、第二异常出口或 Debug 文本；runtime 只消费已验证 canonical input，不把 Debug 技术细节回写为 Workspace UI 或业务结果。普通 UI 继续不能显示 traceback；Copy 继续从 runtime 新鲜的产品安全 projection 生成，Details 权限不进入 Copy。

| Workspace 结果 | canonical observation / sink 准入 | Debug | 生命周期不变量 |
| --- | --- | --- | --- |
| 普通成功 | 不建立泛化 observation；既有 lifecycle 标记除外 | 不输出内部 trace | 不改变 current、tab、Project 或 history |
| typed failure / rejected / degraded | 运行时可投影稳定受限摘要 | 允许经同一过滤的技术字段 | 原 owner 保留错误、identity、revision 和可恢复动作 |
| cancel / stale / closed | 可选受限状态轨迹；默认不写 file/View/Copy | 可见受限状态，不含 raw exception | 不重投、不复活终态、不改 current 或目标 tab |
| unknown fatal | 唯一 fatal bridge | 准许异常链/过滤 traceback metadata，随后既有终止 | 不是 command rejection 或 `Workspace CLOSED` |

当前实现已由 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted`（FDL-04）接受 lifecycle/fatal canonical consumer，并由 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted`（FDL-05）接受 Media 四类 observation、private `LogRecord` adapter 与四处 raw bypass 原子删除；`001G2A` 又接受 Program Settings post-commit refresh 的唯一 Workspace projection consumer 与该处 raw logger 删除。其余 Workspace、Preview、Export 与 Qt theme 的 FDL-06 仍未实施，用户 UI 仍有待清理的 raw `str(error)` 路径。FDL-07 仍只能在 FDL-06 全部实施与复审后执行全量、四 sink、正式 `movix` 与 `movix --debug` smoke。不得为过渡增加 public DTO/API、test-only API、第二 router/runtime/writer/redaction 或 fallback。

## 21. REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`。Workspace 范围只接受 `workspace_operation_failure`、`workspace_projection_degraded` 与 `workspace_caught_exception` 三类 private typed observation。唯一 Qt composition 把唯一 runtime observer 一次性注入现有 owner；`WorkspaceCommandRouter` 仍是公共 API，`WorkspaceCommandRouter(workspace)` 构造签名、package `__all__`、API Map、command registry 与公开 DTO 均不得变化。Diagnostics handoff 只能是 composition-owned private binding。

Workspace/ProjectSession 继续拥有 exact tab/session/runtime generation、operation、command/continuation/effect、workspace/Project/command revision、phase/lifecycle、typed code 与恢复动作。runtime 不修改 command result、continuation state、tab/current、Project/history/dirty/revision、Close/Exit 或 shell effect。普通成功、用户取消、policy disabled、stale、closed 与正常 late callback 不建立泛化 observation。

| Workspace 路径 | observation | 必须保持的用户结果和状态副作用 |
| --- | --- | --- |
| New/Open/Save/Save As/Close/Exit typed failure 或 rejected | `workspace_operation_failure` | 原 typed code、exact origin、dialog/continuation、path、dirty/history 与恢复动作不变 |
| Program Settings 已提交后 projection refresh 失败 | `workspace_projection_degraded` | `ProjectEditStatus.COMMITTED` 与 fallback workspace/target snapshot 保持；不回滚、不重复提交 |
| continuation dispatch 已捕获未知异常 | `workspace_caught_exception` | pending 保持 single-use；side-return 恢复可用，其他 continuation进入原 `QUARANTINED`，不重放 owner |
| lifecycle worker、teardown/retry 或 shell-effect 已捕获未知异常 | `workspace_caught_exception` | 保留原 operation/origin、terminal 状态与同 operation retry；shell effect 失败不改写已完成业务结果 |
| terminal 后 late exception | Debug-only `late_discarded` | 不复活 delivery、continuation、tab、revision、callback 或 teardown step |

File/View/Copy 只接收稳定 code、phase、lifecycle 与 alias correlation；Debug 才可接收经验证的完整 operation/origin/revision 和过滤 exception metadata。所有普通 UI 错误文案改由闭集 typed code 映射，不使用 `str(error)`、raw diagnostics 或 Widget 文本；合法的工程路径、Save As 目标与原功能状态文本不属于 Diagnostics sink，不作机械删除。

顺序实施中，`001G2A` 已建立 runtime private typed intake，以 Program Settings post-commit refresh 作为真实 production consumer，并在同批删除该处 raw `Logger.exception`；尚未开始的 `001G2B` 才覆盖 Workspace UI/lifecycle/continuation/teardown/shell effect。两批均按各自单一owner和可独立验证结果组织，必须验证 public constructor/API 不变、exact origin、single-use/quarantine、retry、Project/history/dirty/revision 和旧路线删除。后续 Preview/Export/Theme 批次及 FDL-07 顺序以 Local Diagnostics Runtime §28 为准。

## 22. REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted`（2026-08-17）。Workspace 实施接受范围只包含 Program Settings 已 `COMMITTED` 后 command projection refresh 失败：Router 保留原 `ProjectEditStatus.COMMITTED`、已提交 `ProjectEditObservation` 与 fallback workspace/target snapshot，不回滚、不重复提交、不改变 Project/history/dirty/revision 或用户恢复动作，并向唯一 private observer 投递一次 `workspace_projection_degraded` / `program_settings_projection_refresh_failed`。

observer binding、Protocol、input 与 runtime handoff 均为私有；`WorkspaceCommandRouter(workspace)` 公共签名、command registry、package `__all__`、API Map 与公开 DTO 不变。唯一 Qt composition 在 `WorkspaceWindow` 构造中取得 runtime-owned 同一 observer 并绑定一次；`src/movix/ui/qt/application.py` 无差异不构成缺口。无 observer 时不建立 root/stderr fallback，Program Settings refresh 原 raw `_LOGGER.exception` 已删除。

File/View/Details/Copy 的 Workspace 内容不含异常链、frame、异常消息、raw 文本或 Workspace 异常的完整路径；Debug 才可按 Local Diagnostics Runtime §29 获得严格校验的唯一 Workspace family。其余 Workspace operation/caught-exception、continuation、lifecycle、teardown、shell effect、Preview、Export 与 Theme 均未由本次接入；exact origin、single-use/quarantine、retry 和 terminal/stale/closed 行为未被本次复审接受为新能力。既有证据为五份聚焦测试 `272 passed`、五份生产源码 `py_compile` 及 diff/API/旧路线扫描通过；本次未重跑 pytest 或正式入口。唯一下一门是尚未开始的 `001G2B`，本登记不发布其源码提示词。

## 23. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-ENTRY-001G2BR = Accepted`（2026-08-18）。本节只 `REOPEN` 001G1/001G1R 的 `001G2B` 入口文件遗漏，并接受 Local Diagnostics Runtime §28.3 的 corrected G2B row 与 §31 两个封闭 Debug family；不重开 §21 已接受的 Workspace owner、结果或用户恢复语义，也不表示 G2B 源码已经实施。

`workspace_operation_failure` 只观察 `document.new`、`document.open`、`document.save`、`document.save_as`、`document.close` 与 `application.exit` 的真实 typed owner failure。准入只包含 §31 列出的 path/close/exit-plan、Project Storage、Project Format 与 publication-plan-mismatch code；普通 success/cancel/policy disabled/stale/closed、Save As 引导、command rejection 和 continuation rejection继续保持原 typed result但不建立该 observation。原 Workspace/ProjectSession/storage/format owner继续拥有 code、phase、operation、path、result、恢复动作、Project/history/dirty/revision 与 error lifetime；runtime 不复制第二份错误或改变返回值。

`workspace_caught_exception` 只观察以下已捕获未知异常边界：Router continuation dispatch、Workspace lifecycle dispatch/continue worker、Exit primary/Return worker、Exit active-task terminal acceptance、Close/Exit teardown retry，以及 Router-issued shell effect executor。每一处必须保留 exact immutable invocation/origin、已存在的 operation/continuation/effect、Workspace/target identity 与 revision；不存在的 owner identity只能按 Runtime §31 的明确 sentinel 规则表达。continuation side-return 异常后保持原 AVAILABLE，其他 continuation保持原 QUARANTINED；teardown保持同 operation retry；effect ledger先终态再 refresh，失败不得重放外部 effect或改写已完成业务结果。

shell effect 只指既有 Router-issued effect executor 的七个 effect kind。Theme effect callback 抛出异常可作为该 Workspace shell-effect boundary，但不得借此接纳 `_QtSemanticThemeOwner` 的 `capture/apply/restore` failure；Export panel/Open Output effect 也不得借此接纳 Export admission/backend/job failure。后两类领域 category 仍由后续 G2E/G2F/G2G 各自实施，当前入口继续拒绝。

异常到达时原业务已 terminal 只允许 `late_discarded=true` 的 Debug-only 投影；不得复活 delivery、continuation、tab、Project revision、callback、teardown step 或 effect。File、View、Details、Copy 与普通 Workspace UI 不显示 exception chain、traceback、完整异常路径、raw message、raw Diagnostics 文本或 `str(error)`；普通 UI 只从闭集 typed code 映射原功能文案。Debug 的 exact header、chain/frame/truncation 与整体拒绝规则由 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §31 唯一拥有。

`WorkspaceCommandRouter(workspace)` 公共签名、command registry、package `__all__`、API Map、Project/history/dirty/revision、single-use/quarantine、retry、terminal/stale/closed、A6/A8、普通 `movix` 与唯一 runtime/terminal handoff不变。001G2BR 不新增 `AppError`、公共 DTO/API、第二 observer/runtime/writer/redactor、root handler、fallback、日志配置或 UI owner；Preview、Export、Theme category、完整 typed domain、FDL-07、正式 smoke、Linux和完整 PySide6 矩阵均未接受。后继唯一实施门仍是尚未开始的 `001G2B`，其更正文件表见 Runtime §28.3；本登记不发布源码提示词。

## 24. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-G2B-RUNTIME-001G2BR2 = Accepted`（2026-08-18）。本节只 `REOPEN` §23 / 001G2BR 的 `001G2B` 文件表遗漏：后继同批在既有 Workspace、Qt owner 与 Application Entry 范围之外，额外允许 `src/movix/app/_local_diagnostics.py` 与 `tests/app/test_local_diagnostics_runtime.py`。更正后的唯一 8 份源码、6 份测试清单由 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §28.3、§32 拥有。

该勘误不重开本 Contract 的 Workspace/ProjectSession/Router、operation/result/error、identity/revision、continuation/effect 或恢复语义。G2B 仍由现有 owner 签发 §23 已接受的 exact correlation，由唯一 Local Diagnostics runtime 的同一个既有 private Workspace observer接纳；Router private Protocol 与 runtime intake 可在实施批内扩展，但 `WorkspaceCommandRouter(workspace)` 公共签名、package `__all__`、API Map 和公开 DTO 不得变化。

Local Diagnostics Runtime §31 的两个 family 闭集与拒绝规则保持不变。普通 success/cancel/stale/closed 不建立泛化 observation；single-use/quarantine、retry、terminal-loss-first、Project/history/dirty/revision、A6/A8、Media/fatal/G2A 既有协议不变。不得新增第二 observer/runtime/writer/redactor、fallback 或第二产品路线，也不得提前接纳 Preview、Export、Theme 或任何未列 category。该范围勘误登记时 G2B 源码仍未实施；本登记只完成源码任务发布前的范围收口，现行实施状态见 §25。

## 25. REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted`（2026-08-18）。本次只接受 Workspace Lifecycle / Command Delegation 对两个既有 private Diagnostics family 的真实接线：New、Open、Save、Save As、Close、Exit 的合法 owner operation failure 使用 `workspace_operation_failure`；continuation、lifecycle、Exit、active-task terminal、teardown retry 与 shell effect executor 的已捕获未知异常使用 `workspace_caught_exception`。原 owner 继续拥有 operation/result/error、exact origin、path、continuation、revision、Project/history/dirty 和恢复动作，Router 不改变业务结果。

所有异常投递保留冻结的 invocation、operation、workspace、tab/session/runtime、continuation/effect 与 revision correlation。continuation 仍遵守 single-use/quarantine，teardown 仍按原 operation retry，shell effect 失败不重放外部 effect、不改写已完成业务结果；合法的 Project/path/Save As/原功能状态文案继续由原功能显示，失败文案只按闭集 typed code 映射并使用安全未知兜底。

原业务已 terminal 后到达的异常只形成 `late_discarded` Debug projection，不触发 retry、replay、current-tab 推断、continuation/teardown/effect 重放或 Project/history/dirty/revision 改写。File、View、Details、Copy 不接收异常链、完整路径、raw message 或 raw Diagnostics；普通 Workspace UI 不使用 `str(error)`，Debug 才接收 runtime 过滤后的 chain/frame metadata 与 owner correlation。

本接受不改变 `WorkspaceCommandRouter(workspace)` 公共签名、package `__all__`、API Map、ProjectSession、Workspace、A6/A8、terminal-loss-first、Media/fatal/G2A 协议，也不接入 Preview、Export、Theme 或完整 typed domain。private project-correlation retention 未显式回收登记为 FDL-07 资源/旧路线审计的非阻塞残余风险，不建立公共缓存或第二 owner。

原实施轮与聚焦返修轮的证据分开登记：前者为 6 组 `68`、`59`、`453`、`98`、`42`、`43 passed` 及 8 份生产源码 `py_compile`，后者为 3 份测试 `151 passed` 及 5 份生产源码 `py_compile`；两轮均通过 `git diff --check`、范围/API/第二 observer-writer/raw 路径扫描。既有 PySide6 disconnect warning 与 Windows 临时目录清理 warning 不改变测试退出码。本次登记不运行 pytest、GUI、产品入口或 Debug 入口。

完整 Diagnostics Product、Preview、Export、Theme、正式 `movix`/`movix --debug` smoke、全量 pytest、Linux 和完整 PySide6 矩阵仍未接受；唯一下一门为尚未开始的 `001G2C`。

## 26. Open source路径校验实现对齐（2026-08-21，VERIFIED）

本节记录对既有Accepted边界的bugfix，不建立新的Product决定：Open的source资格由绝对现有普通文件与唯一v0.4 reader共同判定，不把New/Save As的规范`.movix`输出后缀规则前置到Open。因而仓库正式smoke使用的`*.movix.json`只要内容是`movix.project.v0.4`即可打开；v0.1-v0.3、future schema与malformed JSON仍按既有typed `ProjectFormatError`拒绝，不建立legacy reader、migration或fallback。New与Save As仍要求规范`.movix`目标。

Workspace在调用物理path identity port前先校验路径参数；非`Path`、相对路径或规范写入目标后缀错误使用既有`workspace_path_invalid`。`workspace_path_identity_unavailable`只表示物理identity inspection确实无法完成，不能再承载参数或Open后缀校验错误。该修复不改变重复路径、reservation、ProjectSession、history、dirty、revision、command Router、Diagnostics owner或公开API。

## 27. REPAIR-DESIGN-WORKSPACE-PROJECT-FORMAT-COMMAND-ERROR-005E2D（Accepted，2026-08-22）

本节是对既有 Product、ADR 与 Workspace Command Contract 冲突的最小收口，不建立新的产品场景、Project schema、migration policy 或公共 API。`REPAIR-DESIGN-WORKSPACE-PROJECT-FORMAT-COMMAND-ERROR-005E2D = Accepted`（2026-08-22）。本次接受只登记本节已有决定，不授权源码、测试、提交或发布；集成未完成，不得合并或发布。

### 27.1 目标、锚点与范围

**VERIFIED** 直接锚点如下：

- [Workspace / Project Requirements](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) §1、§4.2 与 `WP-SC-001`、`WP-SC-002`：Open 的取消/失败不得创建标签，成功才进入 Editor；多标签 Open 失败不得替换原标签或页面。
- [ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)：首次正式发布前只接受当前 v0.4 路线；v0.1–v0.3、future schema、fixture、example 与 smoke 不形成兼容义务；不保留 reader、migration、fallback 或双路线。
- 本 Contract §13.2.1、§23、§25、§26：`WorkspaceCommandResult` 已有 typed owner-error 分支；Project Format 已是 Open loading 的 typed failure；Diagnostics 的 `workspace_operation_failure` 已覆盖 Project Format code，unknown fatal 仍走独立 fatal bridge。

本次目标是让同一个 `ProjectFormatError` 在 Workspace Command Router 结果中只有一个 owner、一个 code 投影和一套安全用户文案。非目标是修改 `ProjectFormatError` 类型或 code enum、Core reader、Project JSON、ProjectStorage、Workspace lifecycle、Diagnostics runtime、公共导出、API Map 或 Qt 业务路径。

### 27.2 唯一 owner 与投影不变量

**Accepted** 唯一 command-result owner 为 `project_format`。`ProjectFormatError` 类型和 `ProjectFormatErrorCode` 仍由 Project format/Core 领域拥有；本节只固定它穿过 Workspace Command Router 时的 owner 名称，不把 Core 类型 owner 改成 command result owner。

`CommandOwnerError.owner` 的当前闭集准确为：

```text
workspace
project_session
project_format
project_storage
editing
preview
export
shell_effect
```

Project Format 的唯一映射固定为：

```text
owner = "project_format"
code  = ProjectFormatError.code.value  # 原始 project_format_* 值，逐值保留
phase = "lifecycle"                    # command projection phase
```

Router 不从 `message` 推断 code、owner、phase 或恢复动作。用户展示继续只使用既有 owner/code 安全文案表；不向普通 UI 透传原始异常消息、JSON 内容、完整路径、entity id、cause 或 details。`WorkspaceLifecycleResult.error` 仍保留原始 typed `ProjectFormatError`，`WorkspaceCommandResult` 不增加直接携带该异常的新字段或第二 terminal error carrier。

### 27.3 候选比较与决定

| 候选 | owner/result 形状 | Product、依赖与长期影响 | 失败/隐私/验证影响 | 结论 |
| --- | --- | --- | --- | --- |
| 1. 增加 `project_format` owner | 在既有 `CommandOwnerError.owner` 闭集中增加一个值；`WorkspaceCommandResult` 继续使用既有 `OWNER_ERROR` 分支 | 与 `ProjectFormatError` 的 `project_format_*` code、Open loading owner 和 Diagnostics row 一致；不新增 DTO、schema、reader 或依赖；可原子删除当前构造阻塞 | 保留既有安全 owner/code 文案、`workspace_operation_failure` 和 non-fatal 语义；只需补 owner 闭集与回归 | **推荐；Accepted** |
| 2. 改造 command result 直接携带 terminal lifecycle error | 新增或扩大 result 的直接 lifecycle-error carrier，绕过 `CommandOwnerError` 投影 | 会与现有 `lifecycle_result.error`、`owner_error` 和 closed result matrix 重复承载同一失败；扩大公共 DTO/Contract/API 测试面，制造第二错误路径 | Qt/consumer 必须再判断异常类型，容易绕过 owner/code 安全文案和 Diagnostics correlation；需同步更多文件，超出本修复 | **拒绝** |
| 3. 映射为 `project_storage` | 继续使用现有 storage owner | Project format validation 不是文件访问、path identity、publication 或 write failure；`project_format_*` code 与 `project_storage` owner 不一致，会把内容/schema拒绝混入 I/O 错误 | 破坏错误矩阵、fatal/Diagnostics owner 语义和恢复文案；将来无法按 code prefix 做唯一路由 | **拒绝** |

方案 1 放弃了“直接携带任意领域异常”的表达自由，但保留了原始 lifecycle typed error 和 exact `project_format_*` code；这是当前 closed result、单一 user projection 和 ADR-0006 v0.4-only policy 的必要取舍。

### 27.4 Project Format 失败、恢复与隐私矩阵

#### 27.4.1 code 与安全用户文案

以下表是当前 `ProjectFormatErrorCode` 到 Router code 与现有安全用户文案的一对一 oracle；任何新增 code 必须先修订本 Contract，不得使用前缀猜测或 raw message fallback。

| 输入/失败类别 | typed code | `CommandOwnerError.owner` | 现有安全用户文案 |
| --- | --- | --- | --- |
| invalid JSON | `project_format_invalid_json` | `project_format` | `The project file is invalid.` |
| v0.1–v0.3 或 future schema | `project_format_unsupported_schema` | `project_format` | `The project file uses an unsupported schema.` |
| schema 缺失 | `project_format_missing_field` | `project_format` | `The project file format is invalid.` |
| schema 类型或字段值错误 | `project_format_invalid_field` | `project_format` | `The project file format is invalid.` |
| 未知字段 | `project_format_unknown_field` | `project_format` | `The project file format is invalid.` |
| reference 不可用 | `project_format_reference_error` | `project_format` | `The project file references unavailable data.` |
| Project model 无效 | `project_format_model_invalid` | `project_format` | `The project file contains invalid project data.` |

`code` 必须逐值保留上述字符串；不得改写为 `unsupported_schema`、`invalid_json`、`project_storage/*`、`core/*` 或 generic `operation_failed`。安全文案由 owner/code 闭集选择，未知 typed code 使用既有安全未知兜底，不显示 `ProjectFormatError.message`。

#### 27.4.2 正常、失败、取消、降级与隐私

| 状态 | Workspace lifecycle / Router 结果 | Project、标签、reservation、revision | 恢复与用户可见行为 | Diagnostics / 隐私 |
| --- | --- | --- | --- | --- |
| 正常 | 合法 v0.4 Open 沿用既有成功结果；不生成 `CommandOwnerError` | 只有成功 commit 后才创建/聚焦标签、session、持久 path reservation 并推进既有 revision；本修复不改变成功路径 | 进入 Editor，现有标签隔离与安全状态文案不变 | 不建立 Project Format failure observation |
| 失败 | Workspace 返回 `REJECTED + ProjectFormatError`；Router 投影为 `OWNER_ERROR + CommandOwnerError(project_format, exact project_format_*, safe text)` | 不创建或保留失败标签/session/reservation；任何内部临时 identity reservation 必须在返回前释放；Project/history/dirty/current/page/revision 不变 | 用户可修正文件后重新 Open；不自动迁移、不覆盖、不重试旧 token、不退出应用 | 只允许既有 `workspace_operation_failure`，owner=`project_format`、phase=`loading`、command=`document.open`；不进入 `workspace_caught_exception` 或 fatal bridge |
| 取消 | 文件选择或既有 Open dialog 取消仍是 typed cancel；不伪装成 Project Format failure | 零标签/session/reservation/Project/history/dirty/revision 副作用 | 留在原页面/原当前标签；用户可再次 Open | 普通 cancel 不建立 Project Format 或 fatal observation |
| 降级/不支持 | v0.1–v0.3、future schema 和 malformed Project 只做 typed 拒绝；不提供 legacy reader、migration、schema selector、fallback 或 `project_storage` 重映射 | 同失败行；不得创建第二 product path 或兼容 owner | 用户需选择合法 v0.4 Project 或返回；应用保持可继续工作 | 仍按 exact typed code 记录受限 operation failure，不扩大 fatal/Debug family |
| 隐私 | UI 只显示上表安全文案；`CommandOwnerError.message` 不作为恢复 oracle | 不把原始 JSON、内容、credentials、完整本机路径或异常链写入 Project、history 或 command DTO | 仅提供 Open/返回/重新选择等既有动作，不暴露内部 owner 细节 | Debug 继续服从 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §31 的过滤与闭集；typed Project Format 失败不记录 raw message，不触发终止 |

失败发生在 Open loading 的 ProjectSession/tab commit 之前。若实现为取得物理 identity 而短暂建立内部 admission reservation，它不是失败结果的 Workspace reservation；必须在 typed result 发布前释放，失败后不得留下可查询或可重用的 reservation。

`ProjectFormatError` 是正常 typed operation failure，不是 unknown fatal。fatal bridge 只处理既有 unknown uncaught exception；Project Format failure 不写 fatal terminal record、不调用应用退出、不把 Workspace 置为 `CLOSED`，并保留用户返回/重新 Open 的恢复入口。

### 27.5 REPAIR-WORKSPACE-PROJECT-FORMAT-COMMAND-ERROR-005E2（VERIFIED；实现历史收口）

`REPAIR-WORKSPACE-PROJECT-FORMAT-COMMAND-ERROR-005E2 = VERIFIED`。本节登记 `005E2D` 已接受决定的实现结果：`CommandOwnerError` 接受且只接受 §27.2 的八项闭集，`ProjectFormatError` 映射为 `owner="project_format"`，七个 `project_format_*` code 逐值保留，既有 owner/code 安全文案表继续作为用户投影。原先 projection construction boundary 的 fatal 是已修复的历史缺陷，不是当前运行状态；当前失败保持 typed、non-fatal，不进入 fatal terminal record。

单一目标：修复 `CommandOwnerError` 闭集，使现有 Project Format lifecycle mapping 能构造并按 §27.2–§27.4 投影；不扩大 result/API/schema/reader/migration/Diagnostics owner。

精确允许修改文件：

```text
src/movix/app/workspace_commands.py
tests/app/test_workspace_commands.py
tests/app/test_workspace_native_cutover.py
```

其中源码只允许修改 `workspace_commands.py`；两个测试文件是允许新增/修改回归的完整测试范围。`tests/app/test_local_diagnostics_runtime.py` 可作为只读回归运行，但不在本实现任务的修改范围内。禁止修改 `workspace.py`、Core Project reader/codec、`project_storage.py`、Application Entry、Qt source、公共 `__all__`、API Map、Project JSON、migration/fallback 或日志 runtime。

聚焦自动验证必须覆盖：

1. `CommandOwnerError` 接受且只接受 §27.2 闭集；七个 `project_format_*` code 保持逐值映射，message 仍由既有 owner/code 安全表投影。
2. Open 对 v0.1–v0.3、future schema、invalid JSON、missing schema、schema type/field error 以及其余 malformed v0.4 Project 返回 exact typed rejection；Router 结果为 `OWNER_ERROR`，owner 为 `project_format`，无 raw message parsing。
3. 每个失败向量都证明无新增/替换/残留 tab、ProjectSession、Workspace path reservation、Project/history/dirty/current/page/revision；valid v0.4 Open 的既有成功回归保持通过。
4. Diagnostics observer 只得到 `workspace_operation_failure` 的 `project_format`/exact code/`loading` projection；不生成 `workspace_caught_exception`、fatal terminal projection、应用退出或 `Workspace CLOSED`。
5. 通过 `python -m pytest tests/app/test_workspace_commands.py tests/app/test_workspace_native_cutover.py`，并运行相关 `tests/app/test_local_diagnostics_runtime.py` 回归；同时执行 `git diff --check` 与旧路线/owner 映射扫描。

正式 GUI 验收门必须在自动测试后使用真实产品入口，不得用临时窗口、offscreen harness 或 examples 替代：

```powershell
movix
movix PATH_TO_PROJECT
movix --debug PATH_TO_PROJECT
```

使用一个合法 v0.4 Project 和上述每类失败输入，检查 Open/启动路径在正式 `QMainWindow` 中显示对应安全文案；失败不新增或替换标签、不留下 session/reservation，原 Welcome/Editor 与当前标签保持不变，进程不退出且控制台无 fatal traceback。随后用合法 v0.4 Project 成功进入 Editor；`--debug` 只出现既有 typed `workspace_operation_failure`（owner/code/loading）投影，不出现 fatal terminal projection。若 PySide6、正式 `movix` 入口或 Windows smoke 不可用，任务停止并回流，不以 offscreen 通过替代人工门。

实现一旦需要修改上述允许范围之外的源码、错误 result shape、日志 runtime、Project reader/schema、migration/fallback 或第二 owner，必须停止并重新进入战略复审；不得以兼容字段、双映射、fallback 或 raw message 路径绕过本节决定。

### 27.6 REPAIR-WORKSPACE-PROJECT-FORMAT-UI-PATH-PRIVACY-005E2I（VERIFIED；UI 实现历史收口）

`REPAIR-WORKSPACE-PROJECT-FORMAT-UI-PATH-PRIVACY-005E2I = VERIFIED`。本批只在 Qt Product Shell 的 command-result message projection 与对应 UI 回归中收口隐私边界：当且仅当 typed `CommandOwnerError.owner == "project_format"` 时，UI 不拼接 `affected_path`；安全文案仍按 owner/code 选择，绝不从 raw message、异常文本或路径字符串推断 owner/code。其他 owner 的既有路径上下文保持不变。

当前自动证据包括 UI workspace window 聚焦回归、Workspace command/diagnostics 回归、全量 `2450 passed, 1 skipped, 27 warnings`、`compileall` 与 `git diff --check`。完整 Project Format GUI 隐私 smoke、isolated Debug `reference_error` / `model_invalid` 和正式 Timeline 全状态人工矩阵继续 **DEFERRED**；本节不改变 §27.2–§27.4 的 owner、code、状态、副作用、公共 API、schema、reader 或 migration 语义。集成未完成，不得合并或发布。

### 27.7 IMPL-QTQUICK-TIMELINE-C4-VIEWPORT-ENTRY-001R2（历史记录；形成时`FRONTIER`；当前 C4见27.8）

`IMPL-QTQUICK-TIMELINE-C4-VIEWPORT-ENTRY-001R2`的唯一目标是落实 Timeline Product §7.2 revision 3 的 viewport entry 返修，不改变 Project、ProjectSession、editing history、dirty、任何持久revision、selection或playhead owner。直接Product锚点为 Timeline §7.1 的 `TE-REQ-041`–`TE-REQ-045`、`TE-SC-014`–`TE-SC-015`与§7.2；渲染接线继续服从 Timeline Rendering Architecture、ADR-0006 与 ADR-0007。该登记形成时集成未完成，不得合并或发布；当前 C4已由006D收口。

#### 27.7.1 唯一路径与命令面

该历史登记形成时registry为31项：27 `PRODUCT`、4 `FEATURE_UNAVAILABLE`；per-tab snapshot为23项，Workspace snapshot为31项，且当时`movix.app`公共名称与`__all__`不新增Quick API。该批新增`VIEW_TIMELINE_FIT_SEQUENCE`与`VIEW_TIMELINE_FIT_SELECTION`；`VIEW_TIMELINE_ZOOM_IN/OUT`已启用，`VIEW_TIMELINE_ZOOM_RESET`仍hidden且dispatch与effect均为零。四个Timeline局部按钮按同一QAction/Router路径提供Zoom Out、Zoom In、Fit Sequence、Fit Selection；`+`/`-`只进入该路径，Fit不注册物理快捷键。当前registry与公共面以§12.1和§13.2.4为准。

四个命令都属于focus-local、exact-local，并只映射到唯一`CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT`。Router在发行前取得fresh current target，校验target与focus/modal/IME/text/drag gate；空selection的Fit Selection返回`NO_SELECTION`与零effect。Shell effect的origin是不可改写的exact target，且不携带private viewport proposal/object；ProductShell effect executor只能用`effect.origin.target.tab_id`取得runtime，再由该origin对应runtime生成exact-target proposal，验证完整identity、current tab、READY、acceptance与fresh target，禁止按当前tab重新解析origin。执行后才由唯一projection owner发布新的immutable envelope并刷新公开command snapshot。

Timeline adapter只消费同一immutable envelope的selection visual与card geometry：Fit Selection只对匹配visual/member key的card求并集，不复制Router selection；Fit Sequence只覆盖当前navigation range。当前没有marker projection consumer，因此Fit Sequence不得声称覆盖完整marker范围。wheel/pinch/scroll/resize/初始同步产生的viewport proposal只在当前Qt session内经private exact current-tab acceptance消费，既不生成CommandId/effect，也不进入Project JSON、history、dirty或持久command state。

#### 27.7.2 Viewport与生命周期不变量

初始和重开均为`1x`，`1x = 100px/s`；普通手动范围为`0.5x`–`16x`，Fit不设置独立固定倍率范围，对有限且可表达的目标范围按实际可用宽度精确计算，两侧各保留`32px`。Route 2允许Fit位于普通范围外：低于`0.5x`时手动Zoom In、高于`16x`时手动Zoom Out，按一个`1.2x`步进逐次向普通范围回归；继续向外只显示边界反馈，不提交会改变viewport的proposal且viewport保持不变。Fit expressibility 必须在 proposal 前覆盖 Qt/QML 实际消费的`offset*scale`、范围端点映射、pixel scroll、content extent*scale及可见几何；任何非有限结果均稳定拒绝。Fit目标不可表达或 viewport 无可用宽度时只显示稳定反馈并保持 viewport、high-water、Project、history、dirty、revision、selection与playhead零变化。每`120` angle-delta严格对应`1.2x`或`1/1.2x`；pixel wheel与native pinch使用连续乘法，普通wheel保持navigation语义。anchor按explicit pointer、最后pointer、可见playhead、viewport center三层回退，并在 private framing inset 下保持同一时间映射。

Fit两侧保留`32px` framing inset；空Sequence按`[0, 1s]`处理；Fit Selection无选择不改变viewport。navigation base upper bound覆盖`max(program EOS/content, 当前合法playhead)`，未来真实marker projection接入后再覆盖marker尾部，当前无marker consumer保持`FRONTIER`。右侧tail从左边界`0`开始，单次需要扩展时恰好增加`max(当前viewport时间宽度, 10s)`一个步长，超大delta钳制在新边界，不跨多个步长；左边界、普通scale边界、Fit不可用边界和tail扩展都产生稳定状态反馈。renderer suspend/reopen只重置临时输入反馈与proposal metadata，保留本session tail high-water；新建或重开session重新从`1x`和基础navigation range开始。

本节自动回归只证明实现接线、exact-target gate、immutable envelope几何与单QQuickView/`createWindowContainer`/projection publisher不变量；不得据此声称C4、RHI或性能`VERIFIED`。正式产品`movix`入口中的scroll、连续zoom、四按钮、A/B隔离、Fit、边界反馈、resize/DPI/focus及保存重开不持久化观察仍是本批的人工收口门。

#### 27.7.3 `DOC-QTQUICK-TIMELINE-TWO-AXIS-SCROLLBARS-C4-003A`（`DECIDED`历史登记；形成时实施为`FRONTIER`；当前 C4见27.8）

本登记把 Timeline Product §7.2 revision `3` 的双轴 viewport 行为写入 Workspace 交接契约；它只收口当时下一实施任务的 owner、输入、接受与失效边界，不把形成时 C4 或本次文档工作写成产品完成。viewport、zoom、scroll 与 navigation tail 仍是当前 tab 的 session-only 状态，不进入 Project、history、dirty 或持久 command state。

- 唯一路径与范围：Timeline adapter 内的一对 Widgets `QScrollBar` 是水平/垂直 scrollbar 的唯一生产 owner，并与唯一 `QQuickView + QWidget.createWindowContainer()` 同属一个 tab runtime。水平范围来自该 tab 的 navigation tail high-water；垂直范围只消费 immutable envelope 的 `snapshot.content_height`。linked Audio companion 不创建第二轨道或高度 owner；QML 只绘制，不导入 Controls、不手绘 scrollbar、不拥有范围或状态。
- 可见性与 gutter：只有方向性 overflow 时对应 bar 才 hidden=false 且 enabled=true。无 overflow、无 envelope、acceptance revoke、stale、tab/window close 或 renderer failure 时，同一事件轮次必须 hidden、disabled 并移除其 gutter。adapter 先依据真实 Widgets gutter 求稳定的可见 bar 集合，再以最终 inner W/H 生成 proposal；每个 `(acceptance, viewport revision, final inner size, visible bar set)` 组合最多一次异步 proposal，旧组合不得通过延迟 proposal 回写或纠正。
- 几何与标尺：Fit、resize、zoom、tail extension 只使用最终 gutter 后的 inner W/H 重新计算，并保留两侧 `32 logical px` framing inset。ruler 纵向固定在 inner viewport 顶部但随时间横向滚动；轨道、card、tick 在 ruler 下方的 body 区域裁剪并按垂直 offset 滚动。
- 输入与 bar action：普通 wheel 继续二维 navigation；Shift 在没有原生横向 delta 时把纵向 delta 映射为横向，原生横向 delta 始终作用于横向；Ctrl/Meta wheel 与 pinch 继续连续 zoom。thumb drag 使用单调且端点精确的私有整数位置映射，track click 使用向点击方向的一次 page-step。整数位置不是真实 viewport，bar action 必须在同一事件处理内经 exact current-tab acceptance 成功后才保留新值；失败、stale、revoke 或撤销立即恢复最后 accepted 值，不走延迟纠正。
- 焦点与范围外行为：scrollbar pointer press 必须先进入 Timeline focus scope，不能产生 `FOCUS_OUTSIDE_SCOPE`；keyboard 与 accessibility 路径保持 `DEFERRED`。本登记不增加新的 command、公开接口、Project/schema、history、dirty、selection、playhead、renderer、owner、media feed 或 fallback。

该登记形成时的下一实现批只允许修改 adapter、Timeline QML leaf 及其聚焦测试：`src/movix/ui/qt/_timeline_quick_adapter.py`、`src/movix/ui/qt/resources/timeline/timeline_leaf.qml`、`tests/ui/test_qt_timeline_quick_adapter.py`、`tests/ui/test_qt_workspace_presentation.py`；只有纯 projection 的 `content_height` 契约测试确有必要时才可修改 `tests/ui/test_timeline_render_projection.py`。不得修改 `product_shell.py`、`_workspace_layout.py`、QSS、API Map、ADR、Project/schema 或 command surface；006D当前 C4已完成最终接线和文档收口，本历史范围不再构成下一实现批。

### 27.8 `DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`（`VERIFIED`，2026-09-02）

`C5`、完整 Timeline/Product、完整 Diagnostics、真实 media performance 与发布继续保持 `DEFERRED`。

当前 C4 唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`；旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 均不存在。`005H` 正式 Windows GUI evidence保持`VERIFIED`；`006B`已删除 C4 专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。

`006C` 正式 Normal与Debug evidence保持`VERIFIED`：Normal run=`5ecb63214413409aa574ecd36682577e`，Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`。两次 run 均为`embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期为`initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无`typed_failure`。File/Debug技术元数据一致、`run_id`不同；`826dab3f...`不属于最终配对。

`direct3d11`与`device_state=null`只是本次技术观察，不是硬件承诺、性能 SLA或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign已撤销，不构成当前门。本`VERIFIED`只表示 Qt Quick Timeline 单 renderer 原子切换、当前约定 GUI范围、006B清理和生产 RHI evidence闭合；不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance或发布完成。`TE-REQ-025–030、041–045、049–051、056、076–086`、`TE-SC-003、007、008、014、015、019–024`及`RDI-REQ-080–090`、`RDI-SC-043–047`的更大范围仍由各自 owner拥有。

## 28. Per-tab source patch / track target session state（Accepted，2026-09-11）

本节把 `TE-REQ-016`、`TE-REQ-019`、`TE-REQ-021A`、`TE-REQ-046`–`TE-REQ-055` 与 `TE-SC-002` 的前置地基固定为当前标签的 session-only 状态owner。它（§28.1–§28.5）不实现 Append、Insert、Overwrite、source/record In/Out 或 ripple，只提供未来放置事务消费的显式 target/patch 真相；这些能力已由 §28.6–§28.11 分别完成（source/record In/Out 与三点/四点见 §28.11）。

### 28.1 目标、非目标与真实来源

- 目标：用户可明确启用/关闭 Source 的 Video/Audio source patch，并为每个启用的分量映射一个兼容 Timeline target track；用户可显式多选 Timeline-local track target；UI 清晰区分 source patch、track target、track lock、sync lock 与 mute/solo；所有阻塞结构化且可恢复。
- 非目标：不新增 Project schema、不写 Project JSON/history/dirty/revision、不新增第三方依赖、不实现任何媒体放置操作、不建立第二 target/patch owner、兼容 adapter 或测试后门。
- Product 锚点：Timeline §4.2、§13（`OPEN-029` 方案 A）、§8.1–8.2；Preview `PM-REQ-050`。owner 边界服从根 `AGENTS.md`：Core 拥有 Track 类型与 Project 真相，Media/Source 拥有 source stream 选择与 source patch，app/Workspace 拥有当前标签 session 与 target/patch command routing，editing 不保存 Qt/Media/PyAV 对象，ViewModel 只发布 immutable projection，Qt/QML 只显示状态并发 opaque intent。

### 28.2 Owner 与公开面

- 唯一 owner 是 `movix.app.target_patch`：`TrackTargetState`（每类多个 target track ID 的 immutable 集合）、`SourcePatch`（分量→显式 target track）、`SourceAvailability`/`SourceComponent`（source 侧可用分量与唯一共同范围输入）、`TargetTrackView`（Timeline-local 可选 target 视图）、`TargetPatchBlocker`/`TargetPatchBlockerCode`、`TargetPatchEvaluation` 与可变但 session-only 的 `TargetPatchSession`。这些名称由 `movix.app.__init__` 的 `__all__` 唯一导出。
- `TargetPatchSession` 由每个 Workspace 标签的 `_WorkspaceSourceRuntime` 唯一构造与拥有，经 `SourceMonitorAdapter` 投影为 immutable `SourcePatchProjection`。Source Monitor 面板只发 opaque intent（`patch_toggled`、`patch_target_changed`、`track_target_toggled`），不直接改 Project/session，也不建立第二选择路径。
- target/patch 是 session 状态，不是 Project command，因此不进入 `CommandId` registry、不留存于 Project metadata、Project JSON 或 hidden Qt state。它沿用既有 Source Monitor transport / per-tab viewport 的 session-state 先例，而不是 Project mutation Router；这不减少 Router 的 Project mutation authority。

### 28.3 生命周期与隔离

- 初始状态：新建/重开标签的 target 集合为空、无 patch。加载 source 时仅当所有可用分量各自唯一解析、都 ready 且存在唯一共同 presentation range 时，按 `TE-REQ-021A` 同时启用对应 patch，并映射到兼容 target；多路 video/audio、未明确选择或 no-common-range 时不做任何默认，必须由用户显式 patch。
- 切换标签：每个标签保留各自 session；切换只读取，不把状态倒入其他标签，也不建立跨标签默认目标。
- 关闭/重开标签：session 随标签 runtime 丢弃，重开重新从初始状态与默认派生开始。
- 媒体 mutation：Replace、Stream Reselect 与不兼容 Relink 清空该 asset 的 patch；兼容且 baseline 未变的 Relink 保留 patch。
- 任何 target/patch 操作都不改变 Project content、history cursor/branch、dirty 或 Project revision。

### 28.4 已记录的 UI 决策

1. **控件位置**：source patch（Video/Audio enable + 显式 target track 映射）与 track target 多选 toggle 共同放在 Source Monitor 的 patch 区域；`source patch` 与 `track target` 使用不同名称、不同控件与不同 accessible name。Timeline 轨头继续唯一拥有 track lock 与 sync lock，不新增第二 target 选择面。
2. **多选 target 默认/取消**：target 为每类集合，逐个切换加入/移除；取消即再次切换移除。启用 patch 未显式指定 target 时，由 `TargetPatchSession.default_target_for` 统一解析：若该 kind 恰有一个已选 target 且未锁则使用它，否则若工程中恰有一个未锁兼容轨则使用它；存在多个未锁兼容轨或多个选定目标时不得自动猜测第一轨，保持 incomplete 并报 `patch_target_missing`。复合 Project（ADR-0008）在此之上有一层明确默认：当前两层都不能唯一确定、且恰有一条未锁的持久主 Media 轨（`Sequence.main_media_track_id`）兼容时，使用该主 Media 轨；主轨身份是用户显式持久化的工程主轨，不是“第一轨”顺序猜测。没有可用主 Media 轨时仍保持 incomplete 并报 `patch_target_missing`；v0.4 Video/Audio 轨的 `is_main` 恒为 false，因此该层不改变旧行为。adapter 严格复用该 app owner 规则，不建立第二套解析逻辑。
3. **初始与清理**：见 §28.3。
4. **无唯一共同范围与出入点联动**：无共同范围素材报 `source_range_unavailable`，recovery 为“先在 Source Monitor 设置明确范围”；用户在源监视器标记 Mark In/Out 后，`SourceRange.time_range` 实时注入 `SourceAvailability.source_range` 并作为 `effective_range` 解除该阻塞；执行 Clear Range 后立即恢复提示，禁止第一流、显示顺序、扩展名或 fallback。
5. **结构化错误与恢复**：`stale_revision`、`source_not_ready`、`component_unavailable`、`stream_ambiguous`、`source_range_unavailable`、`patch_disabled`、`patch_target_missing`、`no_compatible_target`、`target_not_found`、`target_locked`、`drop_target_incompatible`、`target_collision`，每个都带稳定 `message` 与 `recovery` 并通过既有 Qt i18n catalogue 本地化；UI 显示首个 blocker 的 message + recovery，且不产生任何 Project mutation。
6. **Video-only / Audio-only**：允许。Video 与 Audio patch 各自独立 enable/disable；关闭一侧表示该分量不参与本次放置（`TE-REQ-021A`）。
7. **多流选择与 stream identity**：`SourcePatch` 明确携带 `stream_id`。多流素材在源监视器对应分量提供专属流选择器（`movix-source-patch-audio-stream` / `video-stream`），启用补丁但未选流时报告 `stream_ambiguous` 阻塞，用户通过真实控件明确选定流后将该 stream identity 记录到 patch 并解除阻塞；素材切换后保留各素材独立的流选择与补丁映射，Replace / Reselect / 不兼容 Relink 依 §28.3 清空。

### 28.5 验证与人工验收

- 自动：`tests/app/test_target_patch.py` 覆盖单 Video/单 Audio patch、linked A/V 默认、多未锁轨不得自动选第一轨、多路 audio 显式 stream identity、multi-target、不兼容/locked/无兼容 target、source 未准备、stale revision、Source In/Out 联动、session 隔离、切换/关闭、no-op、媒体 mutation 与 `__all__` 公共面；`tests/ui/test_qt_source_patch_track_target_semantic.py` 通过真实 QTest 鼠标/键盘/焦点控件驱动 Source Monitor 与 Timeline，覆盖默认 patch、video-only、multi-target 拒绝自动选第一轨与手动 remap、多路音频显式流选择恢复、locked track 阻塞、source 未准备、Source In/Out 标记与清除求值联动、多标签隔离、关闭重开清理以及 Project/history/dirty/revision 不变；`tests/ui/test_qt_translation.py` 覆盖新增控件与 blocker 的 `zh_CN` 语言包及 English fallback。
- `DEFERRED`（正式 Windows 物理 console）：完整 8 项人工验收用例已归档至 [2026-09-11-source-patch-track-target.md](../../test/人工smoke/2026-09-11-source-patch-track-target.md)，包含 patch 控件位置与状态可辨性、track target 选择与多选取消、Video-only / Audio-only / linked A/V、多流素材明确选择与恢复、locked / unavailable / stale 反馈、多标签隔离、关闭重开 session 清理及控制台无 traceback。正式入口为 `movix` / `movix PATH_TO_PROJECT` / `movix --debug PATH_TO_PROJECT`；offscreen 通过不替代正式 GUI 证据，也不据此关闭 Append/Insert/Overwrite 或完整 Timeline/Media 产品门。

### 28.6 Source → Timeline Append 产品闭环（Accepted，2026-09-12）

本节在 §28.1–§28.5 target/patch 地基上完成 Source → Timeline Append 正式产品闭环：
- **Command 与 Payload**：新增 `CommandId.EDIT_APPEND = "edit.append"`，携带纯值 `AppendCommandPayload(asset_id, source_range, video_track_id, video_stream_id, audio_track_id, audio_stream_id)`；由 `movix.app` 导出。
- **用户入口**：Source Monitor 传输区提供正式 Append 按钮（`movix-source-append`，可访问名与 ToolTip 为 `Append to Timeline` / `追加到时间线`），仅在 `TargetPatchSession.evaluate` 判定 `is_ready` 且媒体正常时启用；blocked 时保持禁用并展示结构化恢复提示。
- **放置规则**：
  - 追加起点严格为当前 Sequence 节目内容结束时间（`timeline.duration`，空序列为 0）；所有启用分量共享同一起点；playhead、视口或尾部 marker 不改变起点；不自动 ripple、不覆盖已有内容、不自动建轨。
  - 严格消费当前 `TargetPatchSession`：只放置已启用且明确映射的分量；多选 track target 不复制素材；不按第一流或扩展名猜测分量。
  - Source range：有显式 In/Out 时严格使用该范围；未标记时使用启用选定流的唯一共同范围；任一分量无法证明范围时整体拒绝。
  - Video-only / Audio-only 创建对应单 Clip；启用且满足 linked 条件的 V/A 创建两个结构独立 Clip 和一个 `AVClipLink`，Qt Quick 界面渲染为单 composite card。
  - 正确处理选定 stream 的 presentation offset、duration 与既有 conform 规则（帧率不兼容时自动最近帧 conform）。
- **事务与历史**：单一 `ProjectSession` 原子提交、推进一次 revision、产生一个 history entry；Undo/Redo 与 Save/Reopen 完整保留 Clip ID、时间、流映射与 link 关系。
- **Append 提交前 Fresh 准入（异步 continuation）**：点击 Append 时 `_WorkspaceSourceRuntime.begin_append_admission()` 用当前 per-tab `ProjectSession`（`_observe_source_context()` 与 `observe().editing.version.project_revision`）冻结关联 token，把控件置为 pending/disabled，并向 `MediaObservationOwner` 发起一次新的真实批次订阅后立即返回；GUI 线程不阻塞任何媒体 I/O。owner 证据经 Qt queued signal 回到 GUI 线程后，`_resume_append` 重新核验 tab/session/runtime/project revision/source-context/当前 asset，再重新求值 patch；仅 `MATCH`/`UNVERIFIED` 且 patch ready 时用 `build_append_payload` 做一次 Router dispatch，其他状态（pending 未决、probe 失败、文件被替换导致的 `CHANGED`、缺失、unsupported 等）整体拒绝并反馈 `source_not_ready`，不读取素材加载时的旧 observation。Append 探测使用独立的 admission generation/correlation 与独立 owner 订阅：取消（切标签、关闭标签、新的 Append 请求、换源）会立即失效该 generation 并 cancel/stale 该批次，因此已排队的 owner delivery 不会再改动 `_current_observation`、媒体状态或 patch 投影；queued delivery 必须同时通过 token、admission generation、tab/session/runtime correlation 与当前 Asset 校验；切回标签时按现有 Source 生命周期重新请求 fresh observation。该路径无测试专用生产入口。
- **事务 owner 校验**：`movix.editing.AppendClipsEdit` 在事务内结构化拒绝未列入 `confirmed_stream_ids` 的流与非对应分量的 Track/Stream 角色组合（`TRACK_TYPE_MISMATCH` / `ENTITY_NOT_FOUND`），Project/history/revision/dirty 不变。
- **会话反馈**：成功后选择本次新增内容（linked pair 以 Video 为 primary）；焦点移交给 Timeline；playhead 保持原位不自动移动；视口做使主要结果可见的最小横向滚动，保持 zoom 不变；Program Monitor 经现有 fresh refresh 自动更新。
- **失败与取消**：目标不存在、不兼容、locked、collision 或 revision/admission 失效时整体拒绝；Project/history/revision/dirty/selection/playhead/viewport 全部保持提交前状态。

### 28.7 Source → Timeline Insert 产品闭环（Accepted，2026-09-13）

本节在 §28.1–§28.6 target/patch 与 Append 地基上完成 Source → Timeline Insert 正式产品闭环（`TE-REQ-053` / `TE-SC-006`）：
- **Command 与 Payload**：新增 `CommandId.EDIT_INSERT = "edit.insert"`，携带纯值 `InsertCommandPayload(asset_id, source_range, record_time, video_track_id, video_stream_id, audio_track_id, audio_stream_id)`；由 `movix.app` 导出。
- **用户入口**：Source Monitor 传输区提供正式 Insert 按钮（`movix-source-insert`，可访问名与 ToolTip 为 `Insert into Timeline` / `插入到时间线`），仅在 `TargetPatchSession.evaluate` 判定 `is_ready` 且媒体正常时启用；blocked 时保持禁用并展示结构化恢复提示。
- **Record Time 与放置规则**：
  - 插入点（record time）严格使用当前 Program playhead（`Time` / `FrameRate` / `TimeRange` 精确时间，禁止 float）；不使用 Source playhead、Timeline viewport、尾部 marker 或隐式 EOS。
  - 同一原子编辑：新内容（单 Clip 或 linked A/V pair）放置在 `[record_time, record_time + duration)`。
  - 参与时间位移（displacement）的轨道集合：patched 目标轨道必须参与；所有启用 sync lock（`track.sync_locked is True`）的轨道按同一精确时间增量参与；未启用 sync lock（`track.sync_locked is False`）的非 patched 轨道不得被暗中移动。
  - 参与轨道上所有 `start >= record_time` 的已有 Clip 向后平移 `duration`；跨越 record time 的 Clip 不自动 split（非目标），若存在碰撞则原子拒绝。
  - 参与移动的 linked A/V 成员必须整体保持关系；任一成员所在轨未同步移动（如 companion 所在轨 `sync_locked=False` 且非 target）时结构化拒绝（`ErrorCode.LINKED_EDIT_REQUIRED`）。
  - 任一参与轨道锁定（`locked=True`）、目标不存在/不兼容、collision、source range 非法、stream 未确认、媒体准入失败或 revision stale 时整体拒绝。
- **事务与历史**：单一 `ProjectSession` 原子提交、推进一次 revision、产生一个 history entry；Undo/Redo 与 Save/Reopen 完整保留 Clip ID、时间、流映射与 link 关系。
- **Insert 提交前 Fresh 准入（异步 continuation）**：点击 Insert 时 `_WorkspaceSourceRuntime.begin_insert_admission(record_time)` 冻结关联 token（含当前 Program playhead），把控件置为 pending/disabled，并向 `MediaObservationOwner` 发起异步真实批次订阅；GUI 线程不阻塞任何媒体 I/O。owner 证据返回后核验 token/generation/tab/session/runtime/project revision/context/asset 没变且媒体处于 `MATCH`/`UNVERIFIED`，重新求值 patch 后通过 `CommandId.EDIT_INSERT` 提交。
- **事务 owner 校验**：`movix.editing.InsertClipsEdit` 在事务内结构化校验流确认状态、类型匹配与锁轨状态，由 Core `insert_clips` 原子构造最终 Timeline，不产生中间非法态。
- **会话反馈**：成功后选择本次新增内容（linked pair 以 Video 为 primary）；焦点移交给 Timeline；playhead 保持原位不自动移动；视口做使主要结果可见的最小横向滚动，保持 zoom 不变；Program Monitor 经现有 fresh refresh 自动更新。
- **失败与取消**：目标不存在、不兼容、locked、collision 或 revision/admission 失效时整体拒绝；Project/history/revision/dirty/selection/playhead/viewport 全部保持提交前状态。

### 28.8 Source → Timeline Overwrite 产品闭环（Accepted，2026-09-14）

本节在 §28.1–§28.7 target/patch 与 Append/Insert 地基上完成 Source → Timeline Overwrite 正式产品闭环（`TE-REQ-054` / `TE-REQ-055` / `TE-SC-006`）：
- **Command 与 Payload**：新增 `CommandId.EDIT_OVERWRITE = "edit.overwrite"`，携带纯值 `OverwriteCommandPayload(asset_id, source_range, record_time, video_track_id, video_stream_id, audio_track_id, audio_stream_id)`；由 `movix.app` 导出。
- **用户入口**：Source Monitor 传输区提供正式 Overwrite 按钮（`movix-source-overwrite`，可访问名与 ToolTip 为 `Overwrite into Timeline` / `覆盖到时间线`），仅在 `TargetPatchSession.evaluate` 判定 `is_ready` 且媒体正常时启用；blocked 时保持禁用并展示结构化恢复提示；不新增第二 target 选择面。
- **Record Time 与覆盖规则**：
  - record time 严格使用当前 Program playhead（`Time` / `FrameRate` / `TimeRange` 精确时间，禁止 float），编辑层要求 record range 两端对齐当前 Sequence edit rate；不使用 Source playhead、viewport、尾部 marker 或隐式 EOS。
  - 只作用于当前已 patch 的目标轨；覆盖范围为 `[record_time, record_time + source_range.duration)`。
  - 目标轨上与覆盖范围相交的已有内容被替换：完全包含时删除；仅左端相交时保留左残片；仅右端相交时保留右残片（保留原 Clip identity）；严格内部相交时分割为左侧（原 identity）与新右侧 Clip。所有边界按覆盖范围精确计算并帧对齐，不产生零长 Clip。
  - Overwrite 不移动覆盖范围之后的内容，不 ripple、不建轨、不改变未参与轨。
  - linked A/V member 必须与其 companion 一起参与同一覆盖；两者须共享同一 Timeline range，任一成员不参与（如 companion 未被 patch 到目标轨）时结构化拒绝（`ErrorCode.LINKED_EDIT_REQUIRED`）；分割产生的右侧成员获得新的 `AVClipLink`，原左侧关系保持不变。
  - 目标轨、任一被覆盖成员所在轨或 linked companion 所在轨 `locked=True` 时整体拒绝（`ErrorCode.TRACK_LOCKED`）。
  - source range 越界、无共同范围、stream 未确认、目标不存在、类型不匹配、collision 或 revision stale 时整体拒绝；同轨最终碰撞仍由 Core Track 不变量守门（`ErrorCode.CLIP_OVERLAP`）。
- **事务与历史**：单一 `ProjectSession` 原子提交、推进一次 revision、产生一个 history entry；Undo/Redo 与 Save/Reopen 完整保留 Clip ID、时间、流映射与 link 关系。
- **Overwrite 提交前 Fresh 准入（异步 continuation）**：点击 Overwrite 时 `_WorkspaceSourceRuntime.begin_overwrite_admission(record_time)` 冻结关联 token（含当前 Program playhead），把控件置为 pending/disabled，并向 `MediaObservationOwner` 发起异步真实批次订阅；GUI 线程不阻塞任何媒体 I/O。owner 证据返回后核验 token/generation/tab/session/runtime/project revision/context/asset 没变且媒体处于 `MATCH`/`UNVERIFIED`，重新求值 patch 后通过 `CommandId.EDIT_OVERWRITE` 提交；取消（切标签、关闭标签、新 Overwrite 请求、换源）立即失效 generation 并隔离迟到 delivery。
- **Core 原子原语**：`movix.core.TimelineEditor.overwrite_clips()` 在 before Timeline 上一次性构造完整最终 Timeline（分割/删除残片 + 新 Clip + link 关系）并只提交一次，不顺序调用多个单 Clip 操作制造中间态。
- **事务 owner 校验**：`movix.editing.OverwriteClipsEdit` 在事务内结构化校验流确认状态、类型匹配与目标锁轨状态，再由 Core 原子原语构造最终 Timeline。
- **会话反馈**：成功后选择本次新增内容（linked pair 以 Video 为 primary）；焦点移交给 Timeline；playhead 保持原位不自动移动；视口做使主要结果可见的最小横向滚动，保持 zoom 不变；Program Monitor 经现有 fresh refresh 自动更新。
- **失败与取消**：目标不存在、不兼容、locked、collision 或 revision/admission 失效时整体拒绝；Project/history/revision/dirty/selection/playhead/viewport 全部保持提交前状态。
- **验证**：`tests/core/test_editor_overwrite_clips.py`、`tests/editing/test_overwrite_clips_edit.py`、`tests/app/test_timeline_overwrite.py`、`tests/ui/test_qt_source_timeline_overwrite_semantic.py` 覆盖空序列、非空序列、跨 Clip 边界分割、Video-only、Audio-only、linked A/V 与右侧新 link、锁定成员/companion、越界、未确认流、collision、stale、Undo/Redo、Save/Reopen、selection/playhead/viewport、多标签隔离与异步取消/迟到隔离。

### 28.9 Sequence point marker 产品闭环（Accepted，2026-09-16）

本节完成 `TE-REQ-066`–`TE-REQ-069` 与 `TE-SC-011` 的当前 Sequence 单点 marker 产品闭环：
- **唯一 owner**：`movix.core.Sequence` 拥有 `markers`（`tuple[SequenceMarker, ...]`），`SequenceMarker` 与 closed `MarkerColor` 由 `movix.core` 公开；marker 不进入 Timeline graph，因此不延长节目内容、不制造黑场，也不与 Track/Clip/`AVClipLink` 争夺 owner。
- **持久格式**：唯一 v0.4 `sequence` closed mapping 原子新增必填 `markers` 数组（`id`/`time`/`name`/`color`）；时间使用当前精确 `Time` 编码，`color` 是 closed token；marker 按 `(time, id)` 规范排序，ID 在 Sequence 内唯一，`time` 必须按 `edit_rate` 帧对齐。不新增 v0.5、兼容字段、fallback、第二 reader 或第二 writer。
- **Command 与 Payload**：新增 `CommandId.EDIT_ADD_MARKER`/`EDIT_MOVE_MARKER`/`EDIT_RENAME_MARKER`/`EDIT_RECOLOR_MARKER`/`EDIT_DELETE_MARKER`，分别携带 `AddMarkerCommandPayload(time, name, color)`/`MoveMarkerCommandPayload(marker_id, new_time)`/`RenameMarkerCommandPayload(marker_id, new_name)`/`RecolorMarkerCommandPayload(marker_id, new_color)`/`DeleteMarkerCommandPayload(marker_id)`；均由 `movix.app` 导出并经唯一 `WorkspaceCommandRouter` 分发。
- **用户入口**：Timeline ruler 渲染真实 marker pin；右键空白 ruler 提供 Add Marker Here，右键 marker 提供 Rename / 七种受控颜色 / Delete。左键选择与拖动经真实 Qt 指针路径，拖动 proposal 帧对齐、非负有界、可取消（Escape）且只在 release 时提交一次。
- **选择与脏状态分离**：marker selection/hover 是 per-tab session-only 状态，不进入 Project/history/dirty/revision；新增、移动、重命名、改色、删除各自是一个可理解事务，产生 dirty 并进入同一 Undo/Redo 序列。
- **节目语义**：marker 可位于 gap、Clip 边缘、节目 EOS、节目内容结束时间之后或空 Sequence；内容 move/trim/split/delete 不移动、不钳制、不删除 marker，Timeline navigation/Fit 覆盖真实 marker 尾部而节目 EOS 仍只由内容决定；Snap 新增可见 marker 目标，不创建隐藏吸附。
- **验证**：`tests/core/test_sequence_marker.py`、`tests/editing/test_sequence_marker_edits.py`、`tests/app/test_sequence_marker_commands.py`、`tests/ui/test_timeline_marker_projection.py`、`tests/ui/test_qt_sequence_marker_semantic.py` 覆盖空序列、gap、Clip 边缘、EOS、EOS 之后、负时间、非帧对齐、重名、排序、颜色、选择、移动、重命名、改色、删除、Undo/Redo、Save/Reopen、stale、取消、多标签与与 Clip 编辑组合；正式 Windows 物理 console 人工验收见 [2026-09-16-sequence-point-marker.md](../../test/人工smoke/2026-09-16-sequence-point-marker.md)，当前标记 `DEFERRED`。

### 28.10 Media Panel → Timeline direct placement（Accepted，2026-09-13）

本节在 §28.1–§28.9 的 target/patch 与 placement 地基上完成首个 direct-manipulation Add 产品闭环（[Timeline Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) `TE-REQ-021A`、`TE-REQ-046`–`TE-REQ-052A`、`TE-SC-031`，[Media Requirements §12](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) `MA-SC-026`）：

- **语义与来源**：`Add` 指用户从正式 Media Panel 拖动一个当前工程已提交 Asset、跨 Widgets/Qt Quick 边界落到一个可见 Timeline 轨道，明确决定放置位置。放置发生在鼠标落点规范化后的精确帧时间与鼠标落轨上，位于合法空白区间；不移动、不覆盖既有 Clip，也不把落点静默改为节目 EOS 或 Program playhead。任一参与轨 collision、locked、缺轨/不兼容或 media/range 无法证明时整体拒绝且不留下半 pair/半事务。
- **唯一 owner**：Media Panel 只提供被拖 Asset 的拖动身份（`movix.app.target_patch.media_drag_identity` 的 `MediaDragIdentity`）；app 拥有放置计划、目标解析、correlation 与提交协调（`resolve_media_drop_plan` → `PlaceCommandPayload` → `TimelineEditCoordinator.place`）；editing 经 Core `insert_media_clip`/`insert_linked_av_clips` 原语完成单个原子 Project transaction；Qt 只解析视图命中、发布 hover 反馈并交付一次 typed 用户意图。不存在第二 Router、writer、媒体观察 owner、placement 算法或测试后门。
- **Command 与 Payload**：新增 `CommandId.EDIT_PLACE = "edit.place"`，携带纯值 `PlaceCommandPayload(asset_id, source_range, at, video_track_id, video_stream_id, audio_track_id, audio_stream_id)`；editing 新增 `PlaceClipsEdit`，与 `AppendClipsEdit` 共用同一 atomic placement 校验/构造路径但使用显式 `at`。均由 `movix.app` 导出。
- **目标解析与 source patch 的关系**：鼠标落轨唯一决定本次**直接放置分量**的兼容目标轨；该 Asset 的显式 source patch 决定哪些分量参与及各自 stream；**伴随分量**的目标轨由唯一 `TargetPatchSession.default_target_for` 解析（唯一显式同类 target，否则唯一未锁兼容轨），不按第一轨、ordinal 或显示顺序猜测。目标不唯一时报告 `patch_target_missing` 并在 Source Monitor patch 区域提供恢复。多路同类型流未明确选定时报 `stream_ambiguous`，不 fallback。本条中“已有 Audio Track 落点的 Video companion”继续有效；**已有 Video Track 落点的 Audio companion** 已由 §28.15 的三层解析规则取代（见该节），不再对不唯一一律报 `patch_target_missing`。
- **多轨纵向目标（本增量）**：同一 Asset 的拖动是纵向平移：横向位置只表示精确帧时间，纵向位置表示目标轨；ghost 在该 drag 的**所有兼容 Video/Audio 轨**之间随鼠标上下移动，并在松手时按当前目标轨一次原子落卡。允许命中的轨道类型由参与分量决定：video-only 只允许 Video 轨，audio-only 只允许 Audio 轨，linked A/V 允许 Video 与 Audio 轨（任一为直接放置 primary，另一个为 companion）。`movix.app` 在 `MediaDragIdentity` 上按当前 `target_track_views(project)` 投影 `video_lane_blocker`/`audio_lane_blocker`、逐 Video Track 的 `video_lane_companions`（`VideoLaneCompanion`）与 `audio_lane_companion_track_id`：直接分量不参与报 `drop_target_incompatible`；**Video 直接分量的 Audio companion** 按 §28.15 的三层规则逐 hovered Track 解析（显式 Audio 目标 → 目标 Video 轨真实 `AVClipLink` 唯一 companion → 新建 Audio companion 轨），其 blocker/复用 companion/新建标志由 §28.15 拥有，不再因工程内多条 Audio 轨报 `patch_target_missing`；**Audio 直接分量的 Video companion** 继续由 `TargetPatchSession.default_target_for` 唯一解析，不唯一或锁定报 `patch_target_missing`；参与分量或范围不可证明报对应 blocker。Qt adapter 的 hover legality 只消费该 app 投影，再叠加直接轨的 `target_locked` 与 primary/companion 两轨的 collision：collision 用 projection 的私有 `_member_track_id`（不向 leaf-safe snapshot 暴露 opaque id）按成员真实 Track 解析，因此 linked audio companion 即使渲染为 video 卡的隐藏成员也能正确投影碰撞；主轨磁性 `EDIT_INSERT` 对将被位移的项（起点不早于吸附边界）不报 collision，跨过插入点的项仍报。不兼容轨、锁定轨/锁定 companion、缺伴随、范围/stream 不可证明、primary 或 companion collision 一律显示既有 blocker/error ghost 且松手零副作用，**绝不自动改投**其他轨或写入半个 pair。空 Timeline 走同一 `resolve_media_drop_plan(target_track_id=None)` 自动建轨路径，不使用按当前轨集合计算的 lane blocker。主轨磁性开启时本增量只验证该纵向目标轨切换与既有 `EDIT_INSERT` 插入，不新增跨轨磁性 Move 或副轨独立磁性。
- **源范围与选流**：拖动的是被拖 Asset，不使用当前 Source Monitor 的另一素材状态；有显式 Source range 时严格使用（须对所有参与分量合法且可帧对齐），否则按 `TE-REQ-047` 使用参与分量唯一共同 presentation range，无法证明时报告 `source_range_unavailable`。唯一可用 A/V 组合按默认 linked 规则形成一个 linked pair；多流、未知范围或不相交范围不猜测。
- **拖动期间反馈**：adapter 以同一私有 `_global_to_quick_window`/`_target_track_at`/`time_mapping` 映射把全局指针解析为目标轨与规范化帧时间，并把同一精确 placement 投影为 `placementVisual` ghost（目标轨、精确时间、合法/非法 tint）；坐标正确考虑 Timeline 横向滚动、缩放、轨头与纵向布局。拖动期间不写 Project/history，不创建临时真实 Clip/Track。两种反馈职责分离：私有 `_MediaDragPreview`（`movix.ui.qt._media_drag_preview`）在越过既有 `startDragDistance` 并 armed 后显示一张跟随指针的只读卡片，只投影被拖 Asset 的既有代表缩略图与省略名称（无可用缩略图时用既有诚实占位，不同步 probe/decode），用于回答“正在拖什么”；它不表达合法性、目标轨、时间或时长，这些仍由 placement ghost 唯一表达。两者按指针区域互斥：在 Timeline 编辑画布外（Media Panel、Program、时间尺、轨头/gutter 与其他面板）显示该跟随卡片；一旦解析出真实轨道或空 Timeline 画布 placement，卡片隐藏，改由同一 `placementVisual` ghost 以正式 Timeline 卡面的主题与视觉规则呈现（`video_clip`/`audio_clip` token、radius、边框、省略标签；linked A/V 用 `video_clip` 主题与 `LINKED` composite 标签；宽度来自 app 有效时长并随缩放，y/height 贴合目标轨；非法落点用 error 禁止态），移出画布后恢复同一冻结卡片。ghost 的 `themeToken`/`linked` 均来自 app 参与分量与已解析落轨，不在 QML 重算领域规则，也不新建第二套落点预览。浮动卡片是单个 Workspace 级、输入穿透、永不获焦点的顶层窗口，因而能覆盖嵌入式 `QQuickView` 原生子窗口且不改变鼠标捕获、不触发 `WindowDeactivate`、不拦截 move/release；拖动期间冻结 Asset identity，缩略图迟到、布局变化或滚动都不换素材；release、pending、Esc、离开 Timeline（保持 armed）、切/关标签、Asset 移除、renderer revoke 或窗口外松手时立即释放图片引用与临时 Qt 资源。Esc、拖出取消、切标签、关标签、换源或 renderer 失效都在同一轮清除 ghost/上下文且零副作用。跨标签拖放被结构性拒绝（拖动身份绑定发起 tab，目标 adapter 只接受匹配 tab 的 live envelope）。
- **空 Timeline 自动建轨（本增量，2026-09-24）**：当且仅当当前 Project 的 `timeline.tracks` 为空时，松手自动创建实际参与分量所需的 Video/Audio Track 并落卡（`TE-REQ-052A` 空 Timeline 例外）：单一已确认视频+音频建两轨并放入共享范围的 linked A/V pair，Video-only/No Audio/Audio-only 只建所需轨；零轨以外的任意空白处不自动补轨，唯一例外是 §28.13 定义并已实现的新建副轨区域。唯一 owner 不变：`movix.app.target_patch.resolve_media_drop_plan(target_track_id=None)` 识别空 Timeline 并分配新 Track identity/默认名与参与分量（显式 patch 仍决定参与分量，不忽略用户关闭的音频），返回携带 `new_tracks` 的 `MediaDropPlan` → `PlaceCommandPayload.new_tracks` → `TimelineEditCoordinator.place(new_tracks=...)`；editing 将 `AddTrackEdit*` 与单个 `PlaceClipsEdit` 组成同一 `ProjectEditRequest`，在同一个 `ProjectSession` transaction、一个 history entry 中先建空轨再落卡（每标签仍只有一个 Router、writer、媒体观察 owner）。拖动期 ghost 的命中区域是真实 Timeline 编辑画布（时间尺/轨头/工具栏/其他面板不接受），ghost 标签宣告将创建的轨。真正零轨画布没有可贴附的真实轨道，因此同一 placement ghost 在编辑画布内纵向随鼠标自由移动并按画布上下界夹取（不固定于顶部），同时以既有 i18n 文案明确表达“将新建轨道”，避免看起来像指针处已有真实轨道；该纵向位置只属拖动期展示，不写入 Project/schema/history，也不作为新建轨道的持久坐标，松手后仍由同一 app 计划创建实际参与分量所需的默认轨并落卡。已有任意轨道（含仅字幕轨）时仍按鼠标悬停的兼容真实轨道贴轨预览与放置，不强制回第一轨；轨道集合之外的明确新建区域见 §28.13。ghost 的宽/合法性、承诺分量与最终提交消费同一个 app 投影：`movix.app.target_patch._resolve_drop_participants` + `SourceAvailability.effective_range`（显式 Source In/Out 优先于唯一共同范围）由 `media_drag_identity(availability=...)` 投影为 `MediaDragIdentity.effective_range`/`drop_blocker`，Qt 不实现第二套范围规则；范围或分量不可证明时 ghost 显示非法。空 Timeline 判定基于完整 `project.timeline.tracks`（含字幕等非音视频轨），不允许只看过滤后的可见音视频轨集合：`MediaDragIdentity.timeline_empty` 由 app 从完整 tracks 计算，空画布 ghost 仅在该标志为真时接受落点；app 命令入口（`TimelineEditCoordinator.place`）对带 `new_tracks` 的请求按 §28.13 校验：空 Timeline 之外的请求必须把直接放置分量放在新建 Track 上，否则结构化拒绝且 Project/history/dirty/revision 不变；editing 只保留通用原子组合能力。pending 期间新增轨道或相关 revision 变化按冻结 correlation 拒绝旧计划，不静默改投新轨道。
- **异步 fresh 准入**：松手后由 `_WorkspaceSourceRuntime.begin_drop_admission(asset_id, target_track_id, at)` 冻结 tab/session/runtime/generation/project revision/source context/asset/track/time correlation，向唯一 `MediaObservationOwner` 发起真实批次订阅后立即返回；GUI 线程不阻塞媒体 I/O。owner 证据经 Qt queued signal 回到 GUI 线程，`_resume_media_drop` 重新核验 token/tab/session/runtime/project revision/source context/asset 与 plan 的 track/time，仅在 `MATCH`/`UNVERIFIED` 且 plan ready 时经唯一 Router 提交一次。pending 期间输入变化不能让旧请求以最新状态提交不同内容；切标签/关闭标签/新请求/换源立即失效 generation 并隔离迟到 delivery。
- **会话反馈**：成功后选择本次新增内容（linked pair 以 Video 为 primary）；焦点交 Timeline；Program playhead 保持原位；视口只做使主要结果可见的最小横向滚动，zoom 不变；Program Monitor 经既有 fresh refresh 更新。
- **失败与取消**：目标不存在/不兼容、locked、collision、缺伴随目标、source range/stream 无法证明、媒体 changed/missing/unknown/unsupported、stale 或取消都保持 Project/history/dirty/revision/selection/playhead/viewport 不变，并提供既有结构化 blocker 与恢复动作。非法落轨（collision/locked/不兼容）在 release 时由 adapter 把 hover legality 的 `TargetPatchBlockerCode` 交给同一 `TargetPatchBlocker` owner，经 Source Monitor patch hint 与 status bar 显示 message + recovery；不禁限为红色 ghost，也不新增第二 blocker 词表或反馈面。
- **验证**：`tests/app/test_media_drop_plan.py`、`tests/editing/test_place_clips_edit.py`、`tests/ui/test_qt_media_panel_drop_semantic.py` 覆盖真实 Workspace 指针拖动（Media Panel 按下 → 跨控件拖动 → Timeline hover/leave/drop/cancel）、跨嵌入式 Qt Quick 原生窗口的 move/release 交付、空工程经正式入口准备后落卡、非零时间、缩放与滚动后精确落点、Video-only/Audio-only/linked A/V、多流明确选择与显式 source range、collision/locked/缺伴随目标/不兼容轨、ghost 与最终结果一致、拖动无中间 history、一次提交、Undo/Redo、Save/Reopen、异步 pending/取消/迟到隔离、跨标签拒绝与多标签隔离，以及非法落点 release 的 `TargetPatchBlocker` message+recovery 反馈（`test_rejected_drop_reports_structured_blocker_and_recovery`、`test_drop_on_incompatible_lane_reports_blocker`）；本增量新增覆盖零轨道工程的 A/V/Video-only/Audio-only 自动建轨、时间尺拒绝、第二次拖放不误建轨、一次 Undo 同时撤销新轨与新内容、Redo/Save-Reopen exact identity、pending 期间新增轨道拒绝旧计划、已有轨道携带 new_tracks 被 app 命令入口结构化拒绝，以及显式 In/Out 与不可证明范围的 ghost/提交一致性、只有字幕轨时命令入口与 ghost 的完整 tracks 判定（`test_drop_on_empty_timeline_creates_tracks_and_places_at_non_zero_time`、`test_drop_on_empty_timeline_creates_only_the_video_track_for_a_video_asset`、`test_drop_on_empty_timeline_creates_only_the_audio_track_for_an_audio_asset`、`test_drop_on_empty_timeline_time_ruler_creates_nothing`、`test_second_drop_reuses_existing_tracks_without_creating_more`、`test_pending_empty_timeline_drop_is_rejected_when_a_track_is_added`、`test_empty_timeline_ghost_and_commit_use_the_explicit_source_range`、`test_empty_timeline_unprovable_range_shows_an_invalid_ghost`、`test_empty_timeline_ghost_follows_the_pointer_and_clamps_to_the_canvas`（自由纵向预览、画布夹取、时间尺非落区、拖动期零副作用）、`test_empty_timeline_drop_keeps_a_real_visible_card_without_a_ghost`（Project Track/Clip/link/主轨与真实 QML card 可见、ghost 清除）、`test_subtitle_only_timeline_never_offers_an_auto_create_ghost`、`test_coordinator_empty_timeline_place_is_one_undoable_transaction`、`test_new_tracks_are_rejected_when_the_timeline_already_has_tracks`、`test_new_tracks_are_rejected_when_only_a_subtitle_track_exists`、`test_router_place_command_rejects_new_tracks_on_a_non_empty_timeline`、`test_router_place_command_rejects_new_tracks_with_only_a_subtitle_track`、`test_media_drag_identity_uses_the_app_effective_range_and_participation`、`test_media_drag_identity_reports_an_unprovable_range`、`test_media_drag_identity_reads_timeline_empty_from_the_complete_tracks`）；本增量另新增跟随指针预览卡片的聚焦覆盖：`tests/ui/test_qt_media_drag_preview.py` 组件级验证概览窗口的输入穿透/不获焦/置顶标志与 `WA_ShowWithoutActivating`、冻结内容与占位、真实显示宽高比、指针偏移与屏幕边缘夹取、release 释放 artifact 与派生显示图；`tests/ui/test_qt_media_panel_drop_semantic.py` 经真实指针验证阈值以下只选择不显示、越过后显示并复用同一 artifact 对象与省略名称、随指针移动不遮挡指针、跨嵌入式 Qt Quick 原生窗口仍跟随且在 release 后立即隐藏并仍只提交一次、离开 Timeline 保留卡片而 Escape 清除、以及缩略图迟到不换素材（`test_drag_preview_appears_past_threshold_and_follows_the_pointer`、`test_pointer_card_yields_to_clip_ghost_across_quick_window`、`test_leaving_timeline_restores_the_preview_and_escape_clears_it`、`test_drag_preview_freezes_the_asset_when_a_thumbnail_arrives_late`）；区域互斥与 Clip 形 ghost 另由 `test_drag_region_switches_pointer_card_and_clip_ghost`（外部浮动→进入画布单一 Clip 预览→退出恢复→再进入→松手一次提交）、`test_drag_region_audio_lane_linked_ghost_uses_composite_theme`、`test_drag_region_invalid_lane_hides_pointer_card_and_keeps_blocker`、`test_drag_region_empty_timeline_reuses_auto_create_ghost` 与 `test_drag_region_zoom_scroll_and_escape_clean_up` 覆盖，并断言 ghost 的 `themeToken`/`linked`/`trackKind` 来自 app 投影且渲染项唯一（`placement_ghost_count() == 1`）；本增量新增多轨纵向目标覆盖：`test_multi_track_ghost_moves_across_video_tracks_and_commits_on_target`、`test_linked_av_drop_on_second_video_track_places_the_pair`、`test_multi_track_vertical_switch_between_video_and_audio_lanes`、`test_ambiguous_linked_companion_blocks_both_lanes`、`test_unique_video_lane_is_legal_while_ambiguous_audio_lane_blocks`、`test_disabled_patch_blocks_its_lane_across_video_and_audio`、`test_locked_second_track_blocks_but_first_lane_stays_legal`、`test_multi_track_drop_after_zoom_and_scroll_lands_on_the_target`、`test_multi_track_drag_escape_after_crossing_tracks_is_zero_side_effect`、`test_multi_track_drop_undo_redo_and_save_reopen_keep_the_target`，以及 `tests/app/test_media_drop_plan.py` 的 lane blocker、companion track 投影与第二 Video 轨解析覆盖；companion 锁定（`test_drag_identity_locked_companion_blocks_its_lane`、`test_locked_companion_track_blocks_the_drop_with_zero_side_effect`）与 linked companion 碰撞（`test_linked_companion_collision_blocks_a_free_video_lane`，V2 为空但 companion A1 被已有 linked pair 占用）也已覆盖；本增量补足纵向 A1/A2 与主轨磁性 companion straddle：`test_audio_only_asset_switches_between_two_audio_tracks`（audio-only 只跟随悬停的 Audio 轨，Video 轨报 `drop_target_incompatible`，A1→A2 切换时 ghost 轨道/y 与提交轨道逐值一致且一次 history）与 `tests/ui/test_qt_main_track_magnetic_semantic.py::test_semantic_magnetic_media_drop_straddling_overlay_blocks`（companion 轨跨越吸附边界的项不会被插入位移，ghost 报 `target_collision` 且 release 零副作用；同一项在较早边界 `3` 会被推动时 ghost 合法）；正式 Windows 物理 console 人工验收见 [2026-09-13-media-panel-drop.md](../../test/人工smoke/2026-09-13-media-panel-drop.md) 与 [2026-09-14-media-panel-timeline-drag-fix.md](../../test/人工smoke/2026-09-14-media-panel-timeline-drag-fix.md)（空 Timeline 增量清单与跟随卡片清单）。

### 28.11 Source/Record In-Out 与三点/四点编辑产品闭环（Accepted，2026-09-22）

本节在 §28.1–§28.10 target/patch 与 placement 地基上完成 Source/Record In-Out 与三点/四点编辑增量（[Timeline Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) `TE-REQ-055`、`TE-REQ-090`–`TE-REQ-094`、`TE-SC-032`，[Preview Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) `PM-REQ-109`–`PM-REQ-111`、`PM-SC-052`）：

- **范围语义**：Source In/Out 仍是 source presentation range（`movix.app.SourceRange`），Record In/Out 是 Program/Timeline 节目位置 range（`movix.app.RecordRange`）。两者独立、都为每标签 session-only 状态，不进入 Project JSON、history、dirty 或 revision；切换标签保留，关闭重开丢弃。
- **唯一 owner 与公开面**：`movix.app.record_range` 拥有 `RecordRange`、`RecordRangeSession`、三点/四点 planner `plan_record_points`、`RecordPointPlan`、`RecordRangeBlocker`/`RecordRangeBlockerCode`，由 `movix.app.__all__` 导出。`RecordRangeSession` 由每个 Workspace 标签的 `_WorkspacePreviewRuntime` 唯一构造与拥有；Program Monitor 面板只发 opaque intent（`record_in_requested`/`record_out_requested`/`clear_record_range_requested`），并投影 In/Out/时长/未设置状态与范围条。不新增第二 range、Router、placement 或媒体观察 owner。
- **三点/四点计划**：`plan_record_points(source_range, record_range, playhead, edit_rate)` 是唯一计划入口。无 Record 点时使用传入的 Program playhead（`TE-REQ-055`）；恰有一个 Record 点时按精确 source 时长与当前 edit rate 帧对齐推导缺失点（缺 Record Out = Record In + 源时长；缺 Record In = Record Out − 源时长）；两个 Record 点都设置时要求 source 时长与 record 时长相等。推导越界或非帧对齐报 `RECORD_RANGE_OUT_OF_BOUNDS`/`RECORD_RANGE_NOT_ALIGNED`，四点不等报 `RECORD_RANGE_DURATION_MISMATCH`；不静默改变用户范围、不做速度/conform 变速、不用 playhead/marker/EOS/拖放落点冒充缺失点。
- **接线**：`_WorkspaceSourceRuntime.begin_insert_admission(record_time, record_range)` 与 `begin_overwrite_admission(record_time, record_range)` 在派发时冻结当前标签 record range 与既有 Program/Timeline playhead 到 admission token；`_resume_*` 在 fresh owner evidence 返回并通过既有 token/generation/tab/session/runtime/revision/source-context/asset 校验后，用 app 计划器解析 record time；Insert 在 Record In 放置，Overwrite 的替换范围为 `[Record In, Record In + 源时长)`。blocked 时经 `SourceMonitorPanel` 既有结构化 blocker 投影显示并零副作用返回。复用既有 `CommandId.EDIT_INSERT`/`EDIT_OVERWRITE`，不新增 Command 或 payload 字段。
- **playhead 与 record session 不互相隐式改写**：Record In/Out/Clear 只读写本标签 `RecordRangeSession`，不读取、也不移动 Program playhead、Timeline render playhead、selection、viewport 或 Project。Program seek/transport 只按既有 `_seek_requested`/observation 路径更新 playhead，不重写 record marks；无 Record 点时 fallback 仍使用派发时冻结的既有 playhead（与 §28.7/§28.8 一致）。该行为由 `tests/ui/test_qt_source_record_inout_semantic.py` 的 `test_record_range_and_playheads_do_not_implicitly_rewrite` 覆盖。
- **失败与取消**：与既有 Insert/Overwrite 一致；pending/取消/迟到 delivery 隔离由既有 admission generation 与 correlation 承担；三点/四点 blocked 在 Project mutation 前拒绝，Project/history/dirty/revision/selection/playhead/viewport 不变。
- **事务与历史**：仍由 editing 单一 `ProjectSession` 原子提交一次，产生一个 history entry；Undo/Redo、Save/Reopen、linked A/V 原子性、selection/focus/playhead/viewport 与 Program fresh refresh 与 §28.6–§28.8 一致。
- **验证**：`tests/app/test_record_range.py` 覆盖 range 校验、session 拒绝保留、三点推导（缺 In/Out）、越界、非帧对齐、四点等/不等时长与 planner 类型校验；`tests/ui/test_qt_source_record_inout_semantic.py` 通过真实 QTest 驱动 Program Monitor Record In/Out/Clear、session-only 不 dirty、三点点 Insert、四点 mismatch 结构化拒绝、四点 Overwrite 替换明确范围、Clear 回退 Program playhead 与多标签隔离；正式 Windows 物理 console 人工验收见 [2026-09-22-source-record-inout.md](../../test/人工smoke/2026-09-22-source-record-inout.md)，当前标记 `DEFERRED`。

### 28.12 删除后清空轨道与空 Timeline 主轨顺序追加（Accepted，2026-09-26）

后继需求：非空 Timeline 的明确新建副轨区域已由 §28.13 实现（[Timeline Requirements §22](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#22-media-panel-拖入空白区域创建副轨) 的 `TE-REQ-115`–`TE-REQ-119`）；该节与 §28.10 中“一律禁止非空 Timeline 自动建轨”的产品限制已被 §22 替代，本节保留的空 Timeline 描述只描述零轨子情形。

本节在既有 §28.1–§28.11 与主轨身份/磁性剪辑基础上完成 [Timeline Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) `TE-REQ-017`、`TE-REQ-113`、`TE-REQ-114`、`TE-SC-040`–`TE-SC-042` 的一个增量。它不新增第二删除 owner、第二 placement owner 或持久 schema。

- **删除后清空轨道（`TE-REQ-017`）**：唯一删除 owner 仍是 `ProjectEditRequest → ProjectMutationTransaction`。请求包含 `DeleteClipEdit` 时，同一 builder 按各次删除之前的候选 Project 记录 Clip 所在 Track，在整批操作完成后移除其中已不再拥有任何内容的 Track；即使其他轨道仍有 item 也执行。其他未参与删除的手动新建空轨保留；完整 Timeline 已无任何 item 时，继续移除全部已空 Track（含空锁定轨与字幕轨）。清理仍在同一 `ProjectSession` transaction、同一 history entry 内：先提交 graph change（移除 Clip/TextClip/link），按需清 `Sequence.main_media_track_id`，再以 `TimelineTrackStructureChange` 移除空轨。**“已空”只指不拥有任何内容**：仍有 caption cue 的 Caption 轨与仍有对象的 Graphics 轨不是空轨，必须保留（删除不得因它们报错，也不得静默丢弃其内容）；此时主 Media 轨仍按同一事务清除。被移除的是空的主 Caption 轨时，`main_caption_track_id` 在同一次提交内清除。Change 采用 `graph → main_track → structure` 顺序，Undo 反向恢复 Track 与主轨身份后再恢复内容；仍有内容的 Track 受保护，非 Clip 删除请求不触发此规则；批次中已重新获得内容的轨道也保留。locked 删除目标、linked companion、stale、collision、失败与取消沿用既有零副作用语义。
- **编辑后的选择归口（2026-11-13）**：唯一 `WorkspaceCommandRouter` 在任何已提交 Project edit（Delete/Overwrite/Detach/Paste/Split/Undo/Redo 等）之后，按接受后的 Project 归一化当前标签 selection（只删除不再存在的 Clip、保留仍合法的多选成员并重新选 primary）。渲染层不再自带一份选择剪枝；Timeline 投影、当前 Clip、overlay、filmstrip/waveform 与 QML keyed row 因此永远与接受后的 Project 同步，不存在已删除 Clip 的残留目标。
- **Inspector 与当前 Clip 同源刷新（2026-11-19）**：同一 Router 归一化后的 selection 是当前 Clip 的唯一来源。`WorkspaceWindow` 在任何接受修订的刷新路径上由唯一 `_project_inspector_selection` 把该 selection 投影到 Inspector 的对象上下文，因此删除最后一个 Clip（或 Overwrite/Undo/Redo 换掉身份）后，Inspector 立即从“视频对象”退到“未选择对象”的可用页集合，而不是等到下一次点击。刷新入口 `_refresh_inspector_after_edit` 只重投影**确实来自被选 Clip** 的上下文；没有选择时用户自己打开的页（节目、scopes、字幕、未选择时的音频混合）不会因无关编辑被收窄，后台刷新也从不抢用户当前页。Compositing/keyframe/color/audio mix/transition 编辑器与画布选择投影沿用既有 `_refresh_clip_compositing_editor`/`_refresh_canvas_selection_editor`，filmstrip 与 waveform 仍只存在于 Card 内，因此 Card 消失即两者消失；不存在第二份当前 Clip 或第二个选择 owner。
- **空 Timeline 主轨顺序追加（`TE-REQ-113`）**：`movix.app.magnetic.main_track_content_end` 与唯一 app 规则 `movix.app.magnetic.media_drop_time` 拥有直接 Add 的时间解析；placement ghost 与提交都经 `_TimelineQuickAdapter.set_media_drop_time` → `WorkspaceWindow._media_drop_time` 调用同一函数，Qt 不重算 EOS、时长或 gap。完整 `timeline.tracks` 为空时首个 Video/linked A/V 固定在精确 `Time.zero()` 并由同一事务建默认轨（含既有 `TE-REQ-097` 主轨指定）。空 Timeline 自动建轨成功后，该标签进入 session-only 顺序追加上下文（`_TabRuntime.sequential_append_main_track_id`，不进入 Project/history/dirty/revision）：此后落到该主轨的 Media Panel drop 吸附到主轨当前内容 EOS，不使用鼠标横向位置制造 gap，linked companion 共享同一节目范围，且不重复建轨。上下文只在某标签主轨身份仍等于自动建轨写入的 id 时生效；已有真实轨道/用户指定的主轨、非主轨目标或磁性关闭继续走既有 `TE-REQ-102` 最近边界或精确放置，未新增第二产品路径。该规则只作用于 Media Panel direct Add，不改变 Source Append/Insert/Overwrite 或 Timeline 内已有 Clip Move。
- **副轨边界（`TE-REQ-114`）**：已有副轨的纵向目标拖放、跨轨 Move、显式 Track Add 与 companion/locked/collision/sync-lock 规则保持既有 owner；普通 Media Panel 拖放只在完整 `timeline.tracks` 为空或落在 §28.13 定义的新建副轨区域时携带 `new_tracks`，未新增副轨独立磁性排列开关、B-roll/字幕/配音依附模型或主音频轨。字幕轨不经 `EDIT_ADD_TRACK` 创建：`AddTrackCommandPayload`/`AddTrackEdit` 只接受 `MEDIA`（Video 与 Audio Element 共用一条 Media Track，ADR-0008/§26.7 已取代固定 Video/Audio 轨分类），Caption 轨由 `AddCaptionTrackEdit`/`EDIT_ADD_CAPTION_TRACK` 及既有 Caption Inspector 入口创建；本增量不新增 Track Add 入口，清空逻辑本身按 Track kind 通用。
- **验证**：`tests/editing/test_delete_last_clip_clears_tracks.py`（linked A/V、独立 Video/Audio、TextClip、空锁定轨清空、仍有内容时保留、locked 删除拒绝零副作用、Undo/Redo/Save-Reopen、缺失 Clip 拒绝）；`tests/app/test_magnetic_main_track.py`（`main_track_content_end`、`media_drop_time` 空 Timeline=0、顺序追加忽略横向位置、非顺序最近边界、磁性关闭精确、磁性 Delete 全清一次事务）；`tests/ui/test_qt_media_panel_drop_semantic.py`（空 Timeline 首个 Video/linked A/V 与 video-only/audio-only 从 0 开始、第二次不误建轨、连续顺序追加 ghost/提交一致、Undo 只撤最后一次）与 `tests/ui/test_qt_main_track_magnetic_semantic.py`（真实 Delete 删到最后一个 Clip 后轨道清零、主轨身份消失、Undo 恢复、Redo 再清）；`tests/ui/test_qt_timeline_empty_lifecycle_semantic.py`（真实 Workspace 删除最后 Clip 后当前 Clip/Inspector/Card/filmstrip 图元全部清除、仅剩 cue/对象的 Caption 与 Graphics 轨保留、单轨最后 Clip 删除后立即移除空轨并清空选择、Undo/Redo 原子恢复/移除、Save/Reopen 不复活轨道或主轨身份、空 Media 轨放入视频 Clip 后重新分带且主轨身份不变）。正式 Windows 物理 console 人工验收清单见 [2026-09-26-clear-tracks-sequential-append.md](../../test/人工smoke/2026-09-26-clear-tracks-sequential-append.md)，当前标记 `DEFERRED`。

### 28.13 Media Panel 拖入新副轨区域（Accepted，2026-09-27）

本节在 §28.1–§28.12 的 target/patch 与 direct placement 地基上实现 [Timeline Requirements §22](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#22-media-panel-拖入空白区域创建副轨) 的 `TE-REQ-115`–`TE-REQ-119`、`TE-SC-043`–`TE-SC-045`。它取代 §28.10/§28.12 中“仅完整 `timeline.tracks` 为空才允许 `new_tracks`”的产品限制，但不新增第二 drag、placement 或 transaction owner，也不把像素写入 Project/schema。

- **三类目标（`TE-REQ-115`）**：一次 Media Panel 拖动必须区分已有真实轨道、完整零轨画布与非空 Timeline 的新建副轨区域。已有轨道内的空白（含没有 Clip 的轨）仍解析为已有轨目标；轨道集合之外、时间尺以下且 gutter 以右的可见编辑画布是新建区域。轨道间装饰缝隙在最后一个轨道的下边界之上，因此仍返回“无落点”而非新建区域；时间尺、轨头/gutter、工具栏、滚动条与窗口外始终不是新建目标。拖动期不扩展或缩小真实 Track；新建带就是 `scene_y ≥ 最后一个已渲染轨道下边界` 的可达画布，因此在滚动/缩放后仍可达，而不要求先建轨或缩小轨道。当全部轨道恰好占满可视 Timeline 画布且拖动前无垂直滚动条时，drag armed 期间由适配器在滚动条布局与视口钳制范围（`_clamp_viewport_offset`）中预留 64px 的 presentation-only 新建带；用户将按住的素材保持在编辑画布底边 32px 内时，触发有界平滑的自动滚动向下展开新建带，直到新建区域可达并呈现 ghost；指针移开底边、按 Esc、松手、切标签、renderer revoke 或窗口关闭时定时器立即停止；拖动结束后新建带撤销，视口偏移量安全钳制回真实轨道边界，零 Project/history 副作用。
- **同一计划与 ghost（`TE-REQ-116`）**：`movix.app.target_patch` 在 `MediaDragIdentity` 上投影 `new_track_blocker`（该区域当前不可放置的结构化原因）与 `new_track_companion_track_id`（linked pair 将复用的显式 Audio 目标）；Qt `_TimelineQuickAdapter` 只把指针映射为区域与精确时间并消费该投影，不重算分量、目标或范围。进入新建区域时画布外浮动素材卡片隐藏，由唯一 placement ghost 呈现 Clip 卡面主题、有效宽度、参与分量与 “新建视频轨道”/“新建音频轨道” i18n 提示（零轨画布继续显示 “新建轨道”）；ghost 的 y 是新轨道实际插入槽位（两种情形都复用 `AddTrackEdit` 的同类默认顺序、追加 Core 索引；带 Video 的新轨因此是该时刻最高的视频层，按 `TE-REQ-014B` 显示在视频带最上方；视频带顶部新建带 §28.24 是另一入口，它把新轨放到视频带内最高 Core 索引），不是指针 y，也不承诺任何像素位置会持久化。移回已有轨恢复贴轨预览，移出画布恢复素材卡片；一次拖动只有一个落点计划。
- **精确副轨时间（`TE-REQ-117`）**：新副轨的 `at` 是鼠标横向位置经既有时间映射得到的精确帧时间；`WorkspaceWindow._media_drop_time` 与 placement ghost 都经唯一的 `movix.app.magnetic.media_drop_time(..., new_track=True)`，因此新建轨不套用主轨 EOS、顺序追加、最近主轨插入边界或从零规则，也不移动既有内容。真正零轨首放继续由同一函数的零轨分支固定为 `Time.zero()` 并在同一事务指定主视频轨；新建副轨既不指定、更换也不清除 `main_video_track_id`，也不改变 `_TabRuntime.sequential_append_main_track_id`（该上下文只在本次创建的视频轨确实成为主轨时更新）。
- **建轨计划（`TE-REQ-118`）**：`resolve_media_drop_plan(target_track_id=None)` 现在同时覆盖零轨画布与非空新建区域（由完整 `tracks` 区分）：Video-only / No Audio 只新建一条 Video 轨；Audio-only 只新建一条 Audio 轨；linked A/V 以 Video 为直接分量并新建 Video 轨，音频目标若存在**用户显式声明**的 enabled Audio patch target（`TargetPatchSession.patch_target_is_explicit`，由 patch UI 的启用/目标选择写入）则严格复用该轨并校验存在性、kind 与 locked，否则为本次 pair 新建 Audio companion 轨。`apply_default_patches` 自动解析出的目标只是展示状态、不算显式声明，因此不会把新 pair 静默导向已有 Audio 轨（`不猜测或覆盖已有 Audio 轨`）。显式关闭的分量仍然不参与；未确认流、多流歧义与不可证明范围仍整体阻塞；一手势只新建实际所需轨。`MediaDropNewTrack.name` 允许为空，此时由 `TimelineEditCoordinator.place` 复用既有 `_generate_default_track_name` 生成 Track Add 默认名；identity、同类顺序、lock/sync-lock/mute/solo 默认值全部复用 `AddTrackEdit`。
- **提交、最终 gate 与失败（`TE-REQ-119`）**：hover 不写 Project、不创建真实 Track/Clip、不增 history。release 经既有异步 fresh owner-issued 准入、当前标签/session/runtime/revision/source-context 校验与最终目标校验后，由唯一 `WorkspaceCommandRouter` → `TimelineEditCoordinator.place(new_tracks=...)` 在同一个 `ProjectSession` transaction、一个 history entry 中完成 `AddTrackEdit*` 与 `PlaceClipsEdit`。app 最终 gate 不能无条件放行 `new_tracks`：零轨请求保持原例外，非空 Timeline 的请求必须把**直接放置分量**落在本次新建的 Track 上（Video 参与时必须是新建 Video 轨；仅 Audio 参与时必须是新建 Audio 轨），或按 §28.15 的精确场景把已有 Video Track 上的直接 Video 与仅新建的 Audio companion 组合起来（`_new_tracks_gate_allows`），否则结构化拒绝且 Project/history/dirty/revision 不变。显式 companion locked 或 collision、source 不合法、计划过期（pending 期间新增轨或 revision 变化）一律整体拒绝并给出既有结构化 blocker 与恢复动作，绝不改投主轨或其它轨；Esc、窗口外松手、切/关标签、renderer revoke 与迟到 delivery 零副作用。成功只做足够让结果可见的横向滚动（既有 `ensure_time_range_visible`），保持 zoom 与 playhead、不跳回左侧。
- **验证**：`tests/app/test_media_drop_plan.py`（零轨计划与新副轨计划、显式 Audio 目标复用/锁定拒绝/关闭分量、协调器一次事务与 Undo/Redo、默认命名、非空 Timeline 非法 `new_tracks` 拒绝、router 正反两条命令路径）；`tests/ui/test_qt_media_panel_drop_semantic.py`（`TE-SC-043` Video-only 2 秒落点与主轨不变、`TE-SC-044` linked 默认新建 pair / 显式 Audio 目标复用 / locked 与 collision 整体拒绝、Audio-only、区域切换单次提交、hover 与 Escape 零副作用、pending 期间新增轨道拒绝旧计划、轨道填满画布时的可达新建带、滚到右侧后提交不跳回左侧、Undo/Redo/Save-Reopen 的 exact identity 与轨道顺序）；`tests/ui/test_qt_translation.py` 覆盖新增 i18n 文案。正式 Windows 物理 console 人工验收清单见 [2026-09-13-media-panel-drop.md](../../test/人工smoke/2026-09-13-media-panel-drop.md) 的新建副轨增量，当前标记 `DEFERRED`。
- **新建带的纵向 reveal（`TE-REQ-119`）**：release 一个 Track-creating drop 时，适配器在释放 presentation-only 新建带前冻结当时的纵向 `offset_y` 与轨道 ID 集合；成功提交并接受包含新建轨的新 render envelope 后，`_TimelineQuickAdapter.finish_media_drop_reveal` 清除冻结、按新 `content_height` 钳制并把新建轨滚动到可见区域；取消、拒绝、过期、失焦与 renderer revoke 仍按原内容安全钳制。冻结与 reveal 均只在适配器 presentation 状态内，不进入 Project/history/dirty/revision，不改 zoom、横向 offset、playhead 或 selection。

### 28.14 Timeline 跨轨 Move 三态与源轨清理（Accepted，2026-09-29）

本节实现 [Timeline Requirements §8.3](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) 的 `TE-REQ-056`/`TE-REQ-124`（`TE-SC-049`）。它不新增 planner、transaction 或 Project owner：Qt 只把指针映射为三态、把结果 intent 交给既有唯一 Router，清理与主轨身份处理在既有 editing transaction builder 内组合既有 graph/main-track/structure change。

- **三态（`TE-REQ-056`）**：`_TimelineQuickAdapter` 持有 `_hovered_track_id`（只由 `_target_track_at` 的真实编辑轨 pointer hit 决定；标尺/轨头/滚动条/轨道外空白/窗口外为 None）、`_commit_target_track_id`（app-owned candidate 判定可提交时为 hovered，否则为空）、`_last_legal_target_track_id` 与 `_ActiveMoveTargetBounds.start_min/start_max` 已删除，不再作为 release fallback 或拖动期钳制，以及由连续 pointer X/Y 计算的 transient overlay（overlay X 只受 Timeline `0` 约束）。非法 hovered lane 显示既有 `rejectionVisual`，drag-time feedback 在 Esc/cancel 时撤销、离开非法范围后恢复；hover 不写 Project/history/dirty/revision。指针不在任何真实编辑轨时 hovered 与 candidate 均为空，release 不生成 Move intent；owner 返回 None 的候选也不得当作合法。
- **press 冻结与 release candidate**：press 冻结 selection 闭包、members、source tracks、兼容且未锁定的候选目标轨集合与 revision（`_TimelineBatchMovePlan`），但不再冻结单一连续空隙。release 前对每个 pointer 候选调用 app `TimelineEditCoordinator._batch_move_candidate_at(plan, target_track_id, new_start, expected, magnetic_main_track_id)`：它用同一 selection closure 构造精确 `MoveClipsEdit`，并以 Core `Track` 布局不变量返回结构化 blocker（`track_locked`/`track_type_mismatch`/`clip_overlap`/`invalid_time`），`operation is None` 仅当 app 磁性 planner 已给出 typed rejection。该路径只读 Project，不写 Project/history/revision。
- **release intent**：release 使用 `_move_resolved_target_track_id()`：合法候选提交自身，非法但异于 primary 的 hovered 轨仍作为 target 交给 owner 结构化拒绝（不改投邻近可用轨、不改到最近空隙，未离开 primary 则保持 primary）。精确时间、Snap、linked/multi-selection 与 collision 均为既有逻辑；磁性主轨路径消费 app-owned `magnetic_boundary`/`plan_magnetic_move` 结果。
- **源轨清理（`TE-REQ-124`）**：`movix.editing._build_project_mutation_transaction` 在一次包含 `MoveClipsEdit`（或单项 `MoveClipEdit`）且至少一个 Clip 换轨的请求中，以移动前 `candidate` 与移动后 `working` 对比得出参与源轨按原顺序；只删除移动后为空的源轨，在同 transaction 内用 `RemoveTrackEdit` 语义移除并复用 main-track 身份清除。graph → main_track → structure 的应用顺序保证 Undo 先恢复轨道/身份再恢复 Clip。same-track move、`PlaceClipsEdit`、拒绝/stale/cancel 不触发。
- **验证**：`tests/app/test_timeline_cross_track_move.py`（单源轨变空删除、仍有 Clip 的源轨保留、main 轨清理身份、多源轨按原顺序、same-track 不清理、Undo/Redo exact restore，以及 free-move candidate：同轨跨邻居、跨轨跨占用区到远端空隙、空目标轨、linked/multi-selection、locked/stale/negative 结构化拒绝）、`tests/app/test_magnetic_cross_track_move.py`（移出主轨 compressed 后变空、compacted final-state candidate）、`tests/ui/test_qt_cross_track_move_semantic.py`（真实 QTest pointer 连续跨邻居到远端空隙、碰撞释放零副作用、跨轨跨占用区、目标空轨精确落点、Escape 取消、空源轨删除与 Undo/Redo、linked/multi-selection/locked/selection 回归）。正式 Windows 物理 console 人工验收见 `test/人工smoke/2026-09-15-main-track-magnetic.md` 与本轮 FAIL 登记，当前标记 `FAIL/待复验`。

### 28.15 已有 Video 轨的伴随音频目标（Superseded，已删除）

本节原定的三层伴随解析（显式 Audio patch target → 目标 Video 轨的 `AVClipLink` 唯一 companion → 新建 Audio companion 轨）已随复合模型 atomic cutover 删除，不再有效。当前规则见 [Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087)：一个 `MEDIA` Track 承载一个复合 Clip，Clip 内持有 Video 与有序 Audio `Element`；Media Panel 拖放只解析**一条** `MEDIA` 目标轨（悬停轨或一次新建单 `MEDIA` 轨），不再有 companion Track、`VideoLaneCompanion`、`linked_audio_companion_track_ids` 或 `AVClipLink` 推导。`MediaDropPlan` 只携带单一 `track_id`、冻结的 `PlacementRequest` 与可选 `new_tracks`（均为 `MEDIA` 且必须等于请求目标轨）；`MediaDragIdentity` 只投影参与分量、有效范围与一个共享 `drop_blocker`。建轨、最终 gate、预览一致与失败/stale/取消边界仍由 §28.10、§28.13、§28.19 的同一 owner 规则拥有，不新增第二路径。

### 28.16 显式 V/A 轨道配对（`OPEN-086`，Superseded，未实现）

**历史候选，不得实施**：本节全部配对命令、DTO、`new_track_pairs`、配对投影和空轨豁免，以及 §28.15 指向本节的未来配对接线说明，已由 [Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) 替代。目标为一轨一个 Clip 容器、内部多个 Element；app 规划 Detach 新轨放置，editing 原子执行，Qt 显示元素菜单。产品规则已确定，Router/payload/consumer 技术契约须在实施任务内收口。下面只保留旧方案背景，其中“设计接受”不再有效，§28.15 的已实现路径仅描述切换前行为。

本节记录 [Timeline Requirements §25](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) 的 `TE-REQ-129`–`TE-REQ-138`、`TE-SC-053`–`TE-SC-055` 在 app/editing/Qt 的 owner、命令、放置计划、事务与删除条件。数据模型、不变量与 Core mutation 由 [Sequence / Program Model §4.5](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 与 [Project JSON v0.4 §3](../formats/PROJECT_JSON_V0_4.md) 拥有。设计接受不代表实现、媒体/schema 迁移、fixture 重建或 GUI 完成；当前生产代码仍走 §28.15 的 `AVClipLink` 推导。

- **owner 分层与禁止猜测**：`movix.core` 唯一拥有 `Timeline.av_track_pairs`、`AVTrackPair`、规范编码与不变量；`movix.editing` 拥有唯一 `SetAVTrackPairEdit`/`ClearAVTrackPairEdit` mutation 与 `ProjectSession` transaction/history/dirty/revision；`movix.app` 拥有命令、放置计划、companion 解析与轨头投影；Qt 只消费 app 投影并发送 opaque track intent。任何层都不得从轨道序号、名称、可见相邻、y 坐标、拖入历史或 `AVClipLink` 推导配对；app 只调用 Core `Timeline.paired_track_id(...)`。
- **命令与路由**：`WorkspaceCommandRouter` 新增 `EDIT_SET_TRACK_PAIR` 与 `EDIT_CLEAR_TRACK_PAIR`，closed payload 为 `SetTrackPairCommandPayload(video_track_id, audio_track_id)` 与 `ClearTrackPairCommandPayload(track_id)`，只在 `CURRENT_TAB`/`FOCUS_LOCAL` 由当前标签 `TimelineEditCoordinator.set_track_pair(...)`/`clear_track_pair(...)` 委托 editing 一次事务；Qt 轨头 `⋮` 菜单从当前 accepted envelope 解析 opaque track key，不构造 DTO、不直接调 coordinator，不新增第二 Router/command bus。
- **放置计划与同批配对**：`MediaDropPlan` 新增显式 `new_track_pairs`（新建 companion 时目标 Video 轨 ↔ 新 Audio 轨），随 `new_tracks` 经 `PlaceCommandPayload`/`InsertCommandPayload` 传递；editing 在同一 `ProjectEditRequest` 中组合 `AddTrackEdit* + SetAVTrackPairEdit* + PlaceClipsEdit`（或 `InsertClipsEdit`）为同一 `ProjectSession` transaction/一个 history entry。空 Timeline 首次 linked A/V 与 §22/§23 新建 companion 都必须在松手后留下配对，Undo 一次撤销内容、link、新轨与配对，Redo/Save-Reopen 恢复 exact identity 与配对。显式 Track Add 不携带 `new_track_pairs`，保持未配对。
- **companion 解析替换（`TE-REQ-125`/`TE-REQ-135`）**：`TargetPatchSession.video_lane_companion(...)` 第 2 层改为读取 `TargetTrackView.paired_audio_track_id`（由 `target_track_views(project)` 从 Core 配对投影，而不是扫描 Clip），第 3 层未配对时 `creates_companion=True` 并在同一事务写入 `new_track_pairs`；`movix.app.magnetic._resolve_companion_track`、`_plan_move_out`/`_plan_move_in` 的 linked companion 目标改为 Core 配对查询。目标 Video 轨未配对时 companion 保持当前 Audio Track，不再整体拒绝 `move_companion_target_missing`。
- **删除条件（同批原子切换，无 fallback）**：`movix.app.target_patch._linked_audio_companions_by_video_track`、`linked_audio_companion_track_ids` 及其 `movix.app.__all__` 导出、`movix.app.magnetic._resolve_companion_track`、`MagneticPlanCode.MOVE_COMPANION_TARGET_MISSING`、`TargetTrackView.linked_audio_track_ids` 在该能力接线时同批删除；旧测试 oracle（`tests/app/test_target_patch.py::test_linked_audio_companion_track_ids_reads_real_links`、`tests/app/test_magnetic_cross_track_move.py` 与 `tests/ui/test_qt_media_panel_drop_semantic.py` 中“分散 companion/歧义拒绝”用例）必须改写为显式配对 oracle 或删除；`docs/PYTHON_PACKAGE_API_MAPS.md` 与 [App Python API Map](../app/APP_PYTHON_API_V0_1.md) 在同批按 `__all__` 更新。不得以双读、兼容字段、可选默认或第二 reader 维持全仓绿色（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。
- **schema cutover**：v0.4 `timeline` 新增必填 `av_track_pairs`；reader 不提供缺省/fallback，fixture/vector/example/smoke 同批重建；旧 `.movix` 按 missing/unknown field typed 拒绝。该字段不进入 per-tab session、selection、playhead 或 zoom。
- **隐式空轨清理豁免**：editing 现有跨轨 Move 的变空源轨清理（`TE-REQ-124`）与删除最后 Clip 后的空轨清理（`TE-REQ-017`）必须跳过显式配对的端点轨道及其主轨身份，以支持 `V1/A1 -> V3/A3 -> V1/A1` 的可逆拖放；未配对空轨仍按原规则清理，显式 `RemoveTrackEdit` 仍同时删除轨道与其配对。该豁免是同批行为变更，不新增持久 provenance 字段或后台扫描，不得另建第二套清理路线。
- **失败、stale 与生命周期**：配对命令的 no-op（同值 `set`、无配对端点 `clear`）、locked/stale/越界/kind 不符/Track 不存在/端点重复在 owner gate 结构化拒绝且 Project/history/dirty/revision/selection/playhead 零副作用；切/关标签、Esc、菜单取消、失焦与迟到结果不改投 current tab。配对与解除配对允许作用于 locked 轨（与 Rename/Reorder 同类）；Move 到 locked 配对 companion 仍整体拒绝。
- **Qt 投影**：envelope 新增每轨 `isPairedWith`（伙伴轨 opaque key/名称/kind）与菜单可用性；QML 不持有 Core Track ID、不按轨序计算配对，不新增第二 Track/pair owner，不新增状态覆盖层。静态文案走既有 Qt i18n。
- **验证计划（实现时）**：Core 覆盖 `AVTrackPair` 值、规范顺序、不变量、`set`/`clear`/`remove_track` 原子性、round-trip 与 reader 拒绝；editing 覆盖 `SetAVTrackPairEdit`/`ClearAVTrackPairEdit` 单事务、no-op、Undo/Redo/Save-Reopen 与同批 `AddTrack* + SetAVTrackPair* + PlaceClips`；app 覆盖 `target_track_views` 配对投影、`video_lane_companion` 第 2/3 层、`new_track_pairs` gate 与磁性移出/移入 companion 目标；Qt 语义驱动覆盖轨头菜单建立/解除、配对标识、`V1<->A1 → V3<->A3 → V1<->A1` 可逆拖动、未配对目标保持 companion、locked/collision 拒绝与 Undo/Redo。正式 Windows 物理 console 人工验收按 Product `TE-SC-053`–`TE-SC-055` 执行，当前标记 `DEFERRED`；offscreen 通过不代替该证据。

### 28.20 Source Monitor 基础流程收尾（2026-11-17）

本次只补既有 owner 内的用户流程，不新增第二套源预览路径，也不把 Source Monitor 并回 Program/`AVPreviewCoordinator`。

- **打开与失败**：Media Panel 的双击与 `Enter` 仍经唯一 `asset_activated` intent 由 `WorkspaceWindow._open_source_monitor` 解析；成功后仍是同一 `_WorkspaceSourceRuntime` + `SourcePlaybackCoordinator` + `SourceRangeSession`，面板新增的仅是媒体名称投影（`SourceMonitorProjection.asset_name`，值取自 Media Panel 同一 `_asset_display_name`）。Asset 不存在（投影过期）或没有已确认可观察分量为明确的拒绝反馈（状态栏 + Media Panel feedback），不静默停在空状态；离线、不可解码与无绑定仍走既有 `SourceMediaStatus` 占位与 blocked hint，并新增可见 Retry：`_WorkspaceSourceRuntime.retry_source_media` 只重新请求同一 Asset 的 owner observation 并重新取当前帧，成功后才清除失败状态，不写 Project/history/dirty/revision。
- **transport**：`SourcePlaybackCoordinator.stop()`（PM-REQ-003「Go to Source Start」）暂停、回到 `source_start`、递增 generation/device epoch 并释放设备与互斥，仍严格 `PAUSED`；Source 播放头与 Program playhead 互不影响（PM-REQ-002/009）。
- **In/Out**：`SourceRange.cleared_in()`/`cleared_out()`、`SourceRangeSession.clear_in_point/clear_out_point` 只把一个端点重置到当前 source start/end（无已知 end 时保留原值），另一端与 position 不动；`clear_range` 仍是唯一回到「无范围」的动作。全部是 session-only，不写 Project/history/dirty/revision（PM-REQ-042–049）。
- **视图切换与 Program 恢复**：`_WorkspaceLayout.monitor_segment_changed` 是唯一的视图切换通知。切换视图不是 transport 动作（PM-REQ-007）：`_WorkspaceSourceRuntime.handle_source_monitor_hidden` 只取消从隐藏面板发起的 Append/Insert/Overwrite/Drop admission 与在途解码，不暂停、不 seek、不丢弃 position/range/patch；切标签、关标签、替换素材与关闭工程才整体释放 timer/请求/lease。`WorkspaceWindow` 在打开 Source 前记录 Program 的播放意图（per-tab session-only），返回 Program 时通过该标签 Preview runtime 自己的 `invoke_preview(PLAYBACK_TOGGLE)` 恢复该意图并重新发布 accepted observation；只有 Program 原先在播放才恢复，`OPEN-057` 随后让 Source 暂停，绝不同时发声。Program 位置、range、错误与 Project 均不被改写。
- **交接收尾**：Append/Insert/Overwrite 成功后仍是一次 Router commit / 一次 Undo（既有 `_resume_append`/`_resume_insert`/`_resume_overwrite`），随后把视图交回 Program 供核对结果，不自动开始播放（清除上述恢复意图）。Source 的 position/range 与 patch target 仍是同一 Asset + Stream 的 session 状态。
- **验证**：`tests/app/test_source_playback.py`（Stop 语义）、`tests/app/test_source_range.py`（端点清除与 session 缓存）、`tests/ui/test_source_monitor_adapter.py`、`tests/ui/test_source_monitor_panel.py`（名称、Stop、端点清除、Retry 可见性与最小宽度布局）、`tests/ui/test_source_monitor_workspace_wiring.py`（名称/audio-only 限制、Stop 与 playhead 隔离、切换素材的 range/帧隔离、返回 Program 的恢复与释放、Append 提交＋Undo/Redo＋回到 Program、缺失媒体的 Retry 恢复、过期卡片拒绝）、`tests/ui/test_qt_translation.py` 与 `tests/ui/test_qt_media_panel.py`（i18n 与可发现打开提示）。正式 Windows 物理窗口/声音体验仍按 `DEFERRED` 处理，offscreen 通过不替代该证据。

### 28.21 Source Monitor 基础音频播放（2026-11-12）

本次只在既有 Source owner 内补齐声音，不新增播放器、渲染路线、第二 Source 播放 owner 或通用音频框架，也不复用 Program 的完整播放状态机。唯一 owner 链：

```text
SourceMonitorPanel intent -> SourceMonitorAdapter（timer/pump/投影）
    -> SourcePlaybackCoordinator（唯一 Source transport owner：position、
       generation/device epoch、refill 决定、互斥通知）
    -> take_audio_window() -> _WorkspaceSourceRuntime 音频 decode 线程
       -> movix.media source-independent decode 入口
    -> accept_audio_segment() -> 既有 QtAudioDeviceAdapter（唯一音频设备边界）
```

- **所听即所见（PM-REQ-060）**：一次 Source run 使用**一个**时间依据。监视音频存在时（`SourcePlaybackCoordinator(audio_stream=..., audio_device_factory=...)`）使用 `PlaybackClockKind.AUDIO_DEVICE`：`pump()` 只用设备 `processed_duration` 的增量推进 position，视频帧与 timecode 因此跟随实际听到的源时间；没有监视音频（无音轨、多音轨歧义、无绑定/采样率、纯视频）才使用 `MONOTONIC`。设备 `processed_duration` 只以已消费高水位推进位置：普通回退被钳制（`source_audio_clock_regression_clamped`），回退后恢复不会重复累计（200→100→200→250 ms 只前进 200 再 250 ms）；显式 `discontinuity` 是新的设备时钟零点（`source_audio_clock_discontinuity`），冻结位置并把基线重锚到报告值，不伪造进度。`MonotonicPlaybackClock` 的 wall clock 只作 stall 看门用界限，**不是**第二个 position 真相，也不存在第二个 timer。
- **音轨选择沿用既有语义**：显式加载的 AudioStream 即监视流；否则使用 `SourceAvailability` 对 AUDIO 分量的既有解析（唯一确认音轨或 Q1-A 已选 viewed/ordered 音轨）。多个确认音轨且无选择时保持静音，与 `TE-REQ-021A` 的「不猜测」一致，不新增选轨 UI；选择另一 Stream 仍是明确 Source 事务（`PM-REQ-060`）。
- **有界 refill**：`SourceAudioWindow` 携带 `asset_id`/`stream_id`/`generation`/`device_epoch`/`request_id`、presentation 窗口、media-local 窗口与绝对 output frame 区间；协调器每次只开放一个未完成窗口（`take_audio_window` 只给一次），低于阈值才请求下一个。`SourceAudioSegment` 必须与当前未完成窗口逐值相等，且在任何设备写入与请求槽变更**之前**整窗校验：首块从 `output_start_frame` 开始、逐块绝对帧连续、末块恰至 `output_end_frame`、block 的 generation/device epoch 匹配、payload 长度与帧数一致。短返回、超长、偏移起点、中间断裂与身份不符各自映射既有 `playback_buffer_discontinuity`/`playback_buffer_payload_invalid`/`playback_buffer_identity_mismatch` typed 失败，拒绝时零写入、不留下半写入窗口；旧 generation/epoch/request 的结果仍只是丢弃（不可能继续出声，也不能覆盖当前请求）。
- **静音而不是假失败**：监视音频内容之外（音轨比画面短、offset 之后/之前）由协调器写入显式静音 block，输出网格仍连续，transport 抵达画面自身的 `source_end`；不得用静音掩盖 decode 失败。
- **设备所有权与生命周期**：设备 session 只在 `play()` 打开（`reset` 到当前 position 的绝对帧锚点，`_device_epoch+1`）；`output_spec` 读取或 `reset` 失败时该端口尚未成为会话设备，仍必须被 `close()` 释放（重复 Retry 不累积端口/QAudioSink），首个 PCM 到齐后 `start`；`pause`/`seek`/`Start Scrub`/`stop`/EOS/`close`/切标签/换素材/关闭工程都 `stop`+`close` 并丢弃在途窗口——暂停或离开后不再消费、不保留设备，迟到 decode 不会复活旧声音（`PM-REQ-085`、`PM-REQ-087`）。Source 与 Program 仍只经唯一 `PlaybackExclusionArbiter` 互斥，`PM-REQ-007`「切换视图不是 transport 动作」不变。
- **失败可观察可恢复**：设备 `reset/start/write/observation` 错误、`AudioDeviceRunState.ERROR`、decode 错误与「已请求播放但设备 5 s 无任何推进」都进入 typed `PlaybackError`（`PlaybackErrorKind` 闭集），停止声音并释放设备。`SourceMonitorProjection.transport_failure`（kind + code）把该状态投影到面板：持久 hint（kind 决定本地化文案，code 只进 tooltip）与可见 Retry；Play 在失败态禁用，`Retry` 走既有 `SourceMonitorAdapter.retry` + `_WorkspaceSourceRuntime.retry_source_media`。`movix.app` 不依赖 Qt/PyAV：解码与设备接线只在既有 `_WorkspaceSourceRuntime`/`QtAudioDeviceAdapter` 边界，devices/decoder 可注入仅供测试。
- **非目标**：波形/频谱/独立混音台/效果/变速试听、Source 专属安全区、Program 音频时钟/水位/同步阈值/代理策略、Project schema/history/dirty/revision/Recovery/Export 语义均不变。
- **验证**：`tests/app/test_source_playback.py`（设备时钟推进、pause/seek/Stop/EOS 释放、旧 generation/epoch/request 拒绝、短音轨静音、时钟回退钳制、stall 与失败重试）；复审返修另覆盖：`output_spec`/`reset` 失败后端口被关闭且重复 Retry 每尝试恰好一个已关闭端口、整窗覆盖校验（完整/短/超长/偏移/断裂/payload/身份，拒绝前零写入）、时钟 200→100→200→250 ms 不重复累计与显式 discontinuity 重锚；`tests/ui/test_source_monitor_audio_semantic.py`（真实 Workspace 控件 + 可观测 sink：视频音轨与纯音频 PCM、暂停停止消费/恢复继续、scrub seek 后旧会话关闭与新位置样本、Stop 后回起点与无残留、Source/Program 互斥、切标签/关标签释放、设备与解码失败的可见 Retry、重复失败开设备的资源释放、真实共享解码 backend 的出音）；`tests/ui/test_source_monitor_adapter.py`、`tests/ui/test_source_monitor_panel.py`、`tests/ui/test_qt_ui_text_consistency.py`（投影与 zh_CN 文案）。自动 sink/PCM 证据与物理声音证据分开报告，物理音箱仍 `DEFERRED`。

### 28.22 Source Monitor 产品工作流闭环（2026-11-12）

本增量只收口既有 Source owner 内的产品可观察行为，不新增第二源预览路径、第二播放
coordinator、第二音频设备 owner 或独立 transport 真相。§28.20/§28.21 的
`SourcePlaybackCoordinator`、`SourceRangeSession`、`TargetPatchSession`、唯一
`PlaybackExclusionArbiter`、唯一 `QtAudioDeviceAdapter` 与
`Append/Insert/Overwrite` admission/transaction 路径全部沿用。

- **审计结论**：正式布局与状态投影、素材名称/时长、Play/Pause/Stop/seek/逐帧、
  Mark In/Out、Clear In/Out/Range、Append/Insert/Overwrite、可见 Retry、返回 Program
  的播放意图恢复、Source/Program 互斥、切标签/换素材/关标签释放与 stale 隔离在
  §28.20/§28.21 已接线并有回归；本增量只补以下确实缺失或已实现未接线的三项。
- **位置与范围关系（`PM-REQ-042`）**：`SourceMonitorPanel` 的范围读数在 In、Out 与
  范围时长之外持续给出当前位置与该范围的关系（`Position in range` /
  `Position outside range`），判据是既有 `SourceRange.contains`（`[In, Out)`）与同一
  投影里的 `position`，不新增第二 range、第二 position 或任何持久字段；无范围时仍显示
  `Range: Unset`。关系只改文案，不触发 seek、不改 `source_range`、不写
  Project/history/dirty/revision。
- **Program 记录时间（`PM-REQ-050`）**：Source 面板新增记录时间读数
  （`movix-source-record-time`，`Record at {0}`），由 composition root 在
  `_route_preview_playhead` 已经接受的同一 Program 位置上推给
  `_WorkspaceSourceRuntime.set_record_time`，打开 Source 时复用
  `_remember_program_transport_for_source` 的同一观察。它只是 Program owner 接受结果的
  只读投影：不新增 Program 读取、不存 transport 状态、不参与 placement 解析（派发时
  admission token 冻结的 record time 仍是唯一依据），也不写
  Project/history/dirty/revision；被门控（modal/IME/Timeline 手势）的接受位置与
  Timeline 播放头一样在门解除后补投。
- **逐帧可用性接线**：面板的 Previous/Next Frame 由 coordinator 自己的
  `can_step`（非 audio-only 且有已解析 presentation 帧）决定可用性并给出
  `This source has no presentable frames to step through`，不再只按 `is_audio_only`
  推断，因此“无画面的源”不再显示一个必然被 adapter 拒绝的入口。
- **零副作用的会话状态**：Mark In/Out 与 Clear 仍是 `SourceRangeSession` 的 session-only
  状态；Save/Reopen 只持久 Clip 自己消费的 `source_range`，重开标签的 Source Monitor
  从无范围开始（新增回归固定该行为）。
- **验证**：`tests/ui/test_source_monitor_panel.py`（位置/范围关系、`can_step` 接线、
  记录时间读数与空态隐藏、zh_CN 四条新文案）、
  `tests/ui/test_source_monitor_workspace_wiring.py`（记录时间跟随真实 Program seek 且
  Project/revision/range 不变、Mark→Append→Save→Reopen 的 session-only 范围与恰好一次
  history/一次事务）、`tests/app/test_source_playback.py`、`tests/app/test_source_range.py`、
  `tests/ui/test_source_monitor_adapter.py`、`tests/ui/test_source_monitor_audio_semantic.py`、
  四个 `test_qt_source_*` 放置/三点-四点回归、`tests/ui/test_qt_ui_text_consistency.py`
  与 `tests/ui/test_qt_translation.py`（catalogue 全新文案与 `.qm` 重建 2379 条 0
  unfinished）。正式 Windows 物理 console 的鼠标/hover/焦点、native 弹层、DPI 与真实
  声音体验仍是 `DEFERRED`；本轮按用户既有授权以真实 Workspace 语义 Driver 与
  `QT_QPA_PLATFORM=windows` 真实窗口回归代替观察，证据与未覆盖项见
  [验收记录](../../tests/manual_smoke/2026-11-12-source-monitor-closure.md)。

### 28.23 Program timecode 读数与位置输入（2026-11-12）

本增量只补齐 `PM-REQ-051`/`052`/`054`/`055`/`057`/`058` 的可观察行为。owner 不变：唯一
`AVPreviewCoordinator`/`_WorkspacePreviewRuntime` 仍是 Program position 与 seek 的唯一
transport 真相，Program Monitor 只投影已接受位置并发出既有 `seek_requested` intent；
Source 侧仍是同一 `SourcePlaybackCoordinator`/`SourceRangeSession`，没有第二个 transport、
第二 timecode owner、第二 seek coordinator 或第二快捷键路由。

- **唯一 timecode owner**：新增私有 `movix.ui._timecode`（`_format_timecode`/
  `_parse_timecode`/`_timecode_label_rate`），是 `HH:MM:SS:FF` 的唯一格式化与解析实现。
  它以 `Time` + 当前 `FrameRate` 为输入，不使用 float，也不改写已接受的 `Time`。
  Program Monitor 读数、Program 位置输入与 Source 面板的 Program 记录时间共用它。
  帧字段始终是当前 edit rate 的帧计数（`Time.frames(n, rate)` 与其标签逐值往返）；
  秒字段使用当前 rate 的最小整数秒栅格（`30` 对 `30/1` 与 `30000/1001`、`24` 对
  `24000/1001`、`60` 对 `60000/1001`），即分数帧率的标准 non-drop 标注。drop-frame
  标注（`;` 与跳号）**未实现**：没有 Accepted Contract 定义该规则，因此 `;` 输入被
  结构化拒绝（`drop_frame_unsupported`），显示侧不伪造跳号；未来 drop-frame 模式在此
  module 内扩展 label rate 与解析规则，逻辑位置仍是同一个 `Time`（`PM-REQ-058`）。
- **Program 读数（`PM-REQ-051`）**：`ReferencePreviewPanel` 的既有
  `movix-preview-timecode` 读数由 `MM:SS.mmm` 改为 `HH:MM:SS:FF / HH:MM:SS:FF`
  （位置 / 节目时长），文本来自已接受的 `AVPreviewState.position` 与当前
  `configure_timeline` 的 edit rate；播放、暂停、seek、逐帧、EOS、空工程都只重排同一
  标签，不引入第二个位置来源。未配置 edit rate 时显示 `--:--:--:--` 占位而不是假设
  `30/1`。
- **Program 位置输入（`PM-REQ-054`/`055`/`057`）**：transport 行新增独立输入控件
  `movix-preview-timecode-input`（私有 `_TimecodeField`）与反馈标签
  `movix-preview-timecode-feedback`。接受 `HH:MM:SS:FF`、`MM:SS:FF`、`SS:FF`（末字段
  始终是帧）；帧字段按当前 edit rate 校验，分/秒必须 < 60，小时字段受格式 24 小时
  上界约束。负值按 `PM-REQ-055` 规范到 `0` 并给出可见反馈。非法文本、非法帧、越界字段、
  drop-frame 标注与（防御性）不在当前时间网格上的结果都被拒绝并保持原 Program 位置。
  **Enter 是唯一提交边界**：编辑、选择、光标移动、失焦、切标签都不触发 seek，未提交
  文本随标签保留（`PM-REQ-053`/`057`）；Escape 丢弃候选且零 intent。提交只走既有
  `seek_requested` → `_dispatch_preview_seek` 链路，因此没有 Project/history/dirty/
  revision 副作用，`PM-REQ-054` 的「EOS 之后位置不扩展节目」仍由协调器既有对齐/clamp
  规则决定：超 EOS 的合法标签停在 EOS，读数显示已接受位置。
- **快捷键归属（`PM-REQ-057`）**：输入框是普通 `QLineEdit`，既有
  `_focus_scope` 把焦点升为 `FocusScope.TEXT_INPUT`，因此 `PLAYBACK_TOGGLE` 等
  `FocusScope.PREVIEW` 命令在编辑期间不可用（`TEXT_INPUT_ACTIVE`）；空格、方向键、
  Ctrl+A 都留给文本。输入框不新增快捷键、不安装事件过滤器，也不改动命令路由。
- **Source 读数（`PM-REQ-052`）**：主读数仍是精确 source presentation time
  （`HH:MM:SS.mmm / duration`，session 位置与范围语义不变）。Source 面板的 Program 记录
  时间（`PM-REQ-050`）改为同一 `HH:MM:SS:FF` 标签，rate 由
  `_WorkspaceSourceRuntime` 从当前 Project 的 `program_settings.edit_rate` 在创建与
  `refresh_project` 时推给面板；未配置 rate 时该读数隐藏，不借用 source presentation
  格式。**媒体内嵌 timecode metadata 附加读数未实现**：当前 `movix.media` 的公开观察面
  （`MediaProbe`/`ProbedVideoStream`/`AssetObservedMedia`）不携带容器/Stream 的 timecode
  tag，也没有 Accepted Contract 规定其读取、失效与呈现规则；补齐它需要新增公开 media
  观察 API（本轮明确禁止）。因此产品继续只显示逻辑 source position，不伪造
  timecode，该边界记入 [验收记录](../../tests/manual_smoke/2026-11-12-source-monitor-timecode.md)。
- **布局与呈现**：输入框与反馈标签沿用既有 QSS token（`movix-preview-timecode-input`
  与 `movix-preview-timecode-feedback`），在 transport 行内固定为行高，因此不增加
  Monitor 最小尺寸；行宽不足时与读数一起折到第二行的既有 compact 规则。
- **记录在案的边界**：`_WorkspacePreviewRuntime._seek` 在「本标签从未配置过节目」时仍
  以 `FrameRate(30, 1)` 作对齐兜底；该路径只影响一次尚无 edit rate 的 seek，永不参与
  读数或解析（面板在无 rate 时禁用输入），因此 `PM-REQ-058` 的「不得写死 30fps」在
  显示与输入侧成立，该兜底保留但被记录。
- **非目标**：Preview/GPU/rendering 路径、`SourcePlaybackCoordinator` 语义、Source 位置
  输入（Product 未要求）、Mark In/Out 与 Append/Insert/Overwrite/Record time 语义、
  Project schema/公共 API/依赖、drop-frame 规则、媒体 timecode metadata 观察。
- **验证**：`tests/ui/test_timecode.py`（0/帧/秒/分钟/小时/EOS 与 24/25/50/60/
  `24000/1001`/`30000/1001`/`60000/1001` 的逐帧往返，全部拒绝 token，负值规范化）、
  `tests/ui/test_qt_preview_timecode.py`（读数跟随 edit rate 与非零 rate 变化、单次
  commit 恰好一次 seek、编辑/光标/选择不 seek、Escape、负值反馈、非法文本/帧/字段/
  越界的拒绝与文本保留、无 rate 与 CLOSED 时禁用、zh_CN）、
  `tests/ui/test_qt_program_timecode_semantic.py`（真实 Workspace 的读数同步、提交一次
  seek 且 Project/history/revision/dirty 逐项不变、编辑期 `TEXT_INPUT_ACTIVE` 门控、
  拒绝与负值、超 EOS 收敛到 EOS、切标签/关标签保留各自文本与读数）、
  `tests/ui/test_source_monitor_panel.py` 与 `tests/ui/test_source_monitor_workspace_wiring.py`
  （Source 记录时间 timecode 与 source 读数互不影响）、
  `tests/ui/test_qt_ui_text_consistency.py`/`test_qt_translation.py`（catalogue 12 条新文案
  与 `.qm` 重建 2391 条 0 unfinished）、`tests/ui/test_qt_preview.py`（读数为帧标签而非
  毫秒标签的既有断言更新），以及 `tests/ui/test_qt_workspace_layout_geometry.py`
  （输入框在 transport 行内，不越界、不抬高最小窗口）。正式 `movix` 入口的物理窗口、
  焦点/IME、DPI、native 输入与 timecode 视觉体验已于 2026-11-13 通过人工复验；严格
  present/FPS/DWM/GPU 性能量化、drop-frame 与媒体 timecode 模式仍未覆盖。

### 28.24 视频带顶部新建副轨带（2026-11-18）

本节实现 [Timeline Requirements §22.5](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#225-视频带顶部新建副轨带2026-11-18) 的 `TE-REQ-156`/`TE-REQ-157` 与 `TE-SC-063`，是 §28.13 的一个增量：它把“轨道之外的空白画布”扩展为“视频带最上方一条始终可见的投放带”。不新增第二拖放、排序、轨道身份或事务 owner，也不改 Core/schema。

- **呈现 owner（`TE-REQ-156`）**：唯一 `movix.ui.viewmodel.timeline` 推导 `TimelineViewModel.new_track_band`（`NewTrackBandView`：场景 `y` 与高度，固定 28 逻辑像素；`timeline.tracks` 为空时为 `None`）。带拥有真实纵向空间：所有 lane 的 `y` 从 `ruler_height + band.height` 开始累加，`content_height`、卡片、轨头、命中、playhead 与滚动范围因此自动一致，任何缩放下都存在，滚动到轨道栈顶部即可到达。`_TimelineRenderProjection` 只把该矩形投到不可变 snapshot 的 `new_track_band`，Qt 把它转成 QML 的 `projection.newTrackZone`；leaf 用 `timelineNewTrackBand`（场景内背景条 + 悬停高亮）与 `timelineNewTrackHeader`/`timelineNewTrackHeaderLabel`（固定 gutter 内的本地化提示行，i18n 复用现有 `New media track` 文案）绘制，QML 不读 Project、不判断视频带、不拥有顺序。
- **命中与 ghost（`TE-REQ-156`）**：`_TimelineQuickAdapter._new_track_band_contains` 按投影矩形决定命中（gutter 右、时间尺以下），先于 lane 命中判定，因此该带既不是 Track 也不是“偶然剩余画布”。命中后 `_resolve_video_band_top_placement` 解析一个 `_MediaDropPlacement`：`track_id=None`、`new_track=True`、`video_band_top=True`，时间继续走 `_media_drop_time(..., new_track=True)` 的精确帧规则；ghost 画在新建 lane 真正占用的槽位（轨道栈第一 lane 的 `y`，高度取 `_TimelineRenderProjection.track_height` 基线），而不是指针 y。仅有音频参与的拖动在该带返回既有 `drop_target_incompatible` 拒绝，音频布局不变；`release` 复用已发布 ghost 的条件同时要求 `video_band_top` 一致，因此从带移到真实 lane（或反向）不会误提交另一类目标。
- **建轨顺序（`TE-REQ-157`）**：`media_drop_requested` 携带冻结的 `video_band_top` → `DropAdmissionToken.video_band_top` → `resolve_media_drop_plan(..., video_band_top=...)` → `MediaDropNewTrack.video_band_top`。唯一编辑 owner `TimelineEditCoordinator._composite_add_track_operations` 在同一批次内先 `AddTrackEdit` 再由私有 `_video_band_top_index` 追加 `ReorderTrackEdit`，把新建 MEDIA 轨放到**视频带内最高 Core 索引**（即最后一个视频带轨之后；无既有视频层时为 0）；`timeline.tracks` 是 bottom-to-top 的唯一层序，因此该位置同时是“显示最上方的视频 lane”与“最后合成的视频层”，不需要视觉反转或第二个层序 owner。已处于末位时省略 reorder。Undo/Redo、Save/Reopen 与合成输入读同一顺序。底部空白画布与显式 Track Add 的既有插入顺序不受影响；它们的视频 ghost 按同一显示投影标出实际槽位（追加的视频轨是最高 Core 索引，因此显示在视频带最上方）。
- **事务与失败（`TE-REQ-157`）**：建轨、reorder 与 `PlaceClipsEdit` 仍是同一个 `ProjectSession` transaction、同一个 history entry；`Sequence.main_media_track_id` 不清除也不改指，`_TabRuntime.sequential_append_main_track_id` 不因新建副轨改变；新轨磁性按 `TE-REQ-099` 默认关闭（主轨身份推导，非持久状态）。hover、Esc、拒绝、stale（pending 期间 revision 变化）与失败均零副作用；成功提交并接受含新轨的 envelope 后由既有 `finish_media_drop_reveal` 按新 `content_height` 钳制并把新建轨滚入可见区域（对上方新轨同样生效）。删除该新轨最后一个 Clip 时沿用 `TE-REQ-017` 的同批空轨清理。
- **验证**：`tests/ui/test_qt_media_drop_top_track_semantic.py`（仅主轨时带位于主轨上方且可见/可投放、ghost 与提交槽位逐值一致、带提示可见且有文案、连续两次投放各建新的最上方副轨且最新一条占有最高 Core 索引、A/V 复合内容与同步、纯音频拒绝与 Escape 零副作用、多轨 + 滚动 + 缩放后入口可达、拖到已有 lane 不建轨、Undo/Redo/Save-Reopen、删除新轨最后 Clip 后同批移除空轨、pending 期间新增轨使旧计划 stale）；`tests/app/test_video_band_top_layer_order.py`（同一节目时间上的主轨 + 两条顶部副轨：规范层序、Timeline 显示投影、Program 层序、Preview demand 层序、Export plan 层序逐值一致，不透明色证明最新层实际覆盖、透明度按同一层级透出下层，Undo/Redo 与 Save/Reopen 后显示顺序与合成结果不变）；`tests/ui/test_timeline_view_model.py`/`tests/ui/test_timeline_track_order.py`/`tests/ui/test_timeline_render_projection.py`（带位置、lane 偏移、视频带逆层序投影与重排序号、`newTrackZone` 投影键）；`tests/app/test_media_drop_plan.py`、`tests/app/test_magnetic_main_track.py`。自动验收摘要与人工复验步骤见 [2026-11-18-top-video-track-band.md](../../tests/manual_smoke/2026-11-18-top-video-track-band.md)：本增量使用已授权的 real-Workspace offscreen 语义驱动，物理 DPI/hover 与鼠标手感仍 `DEFERRED`。

## 29. 复合 Clip / Element 的命令、放置计划与分离菜单（`OPEN-087`，技术契约已收口）

本节把 [Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md) 与 [Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md) 收口为 `movix.app` 的意图解析、放置计划与命令语义。状态：**设计草稿；技术契约收口未成立（2026-09-19 复审）**。多视频 Element 合法性见 [Core §15.11 待决项 P1](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)；字幕能力边界见 [Program §27.4](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。Rendering/命中/菜单投影见 [Timeline Rendering Architecture §12](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)。

### 29.1 单容器放置计划

- 一次用户放置意图（Media Panel 拖放、Source → Timeline Append/Insert/Overwrite、Media Import 后的首次放置）产生**一个** `Clip` 候选，其全部参与分量是该 Clip 的 Element 列表，落在**一条**兼容 Track 上。
- 目标轨解析规则：显式目标 / 指针所在兼容轨 / 新建轨区域 / 空 Timeline 自动建轨，全部只解析出一条 Track。旧的三层 companion 解析（显式 Audio patch target → 目标 Video 轨的 `AVClipLink` 唯一 companion → 新建 Audio companion 轨）与 `linked_audio_companion_track_ids` 同批删除。
- 当一次意图同时包含视频与音频分量时，二者必须落在同一 Media Track；若用户显式指定的视频与音频 patch target 不是同一轨、或指针落点与显式分量目标不可证明为同一轨，结构化拒绝并给出既有 blocker，不自动拆分到两条轨、不按序号猜测、不新建第二条轨。
- 新轨区域（§22）与已有 Clip 拖入空白（§24）仍按现有几何/滚动/ghost 规则，但一次只提交一条新轨；`TE-REQ-115`–`TE-REQ-119`、§24 的“每条新增轨都必须被本次操作使用”继续有效。
- Element 顺序由放置计划确定且稳定：声明了 primary 分量时该分量排在首位且成为 `primary_element_id`；无声明时按分量角色顺序（视频、音频、字幕）。这不是层序（层序由 Program §27.2 拥有）。
- `clip_range` 由计划给出：源范围有共同范围时各分量共享 `[0, duration)`；某一分量比其它分量短时该分量使用较短的 `clip_range` 并保留源偏移（例如延迟音频或短字幕），不拉伸、不补帧、不截断其它分量。

### 29.2 source patch / track target

- 第 28 节的 per-tab session `source patch`/`track target` 语义保留，但解析结果从 “视频分量目标轨 + 音频分量目标轨” 收敛为 “本次放置的唯一目标 Track”。
- 现有“单视频/单音频共同范围默认、多路或无共同范围不猜测、locked/unavailable/stale/ambiguous 结构化阻塞”规则继续沿用；歧义判定改为对唯一目标轨是否可确定。Source patch 未显式指定 target 时继续走 §28.4 的 `TargetPatchSession.default_target_for`：显式 target → 唯一未锁兼容轨 → 唯一未锁主 Media 轨（`Sequence.main_media_track_id`）；三层都不能唯一确定时保持 `patch_target_missing`，不按轨道序号、名称或可见位置猜测。
- patch/target 仍是 session-only，不进入 Project JSON/history/dirty/revision，切标签保留、关闭重开丢弃。

### 29.3 主轨与首放

- `SetMainVideoTrackEdit`/`EDIT_SET_MAIN_TRACK` 由 `SetMainMediaTrackEdit` 取代，命令语义与轨头 `⋮` 入口不变，目标改为 Media Track；纯音频、图片或字幕优先的工程现在也能拥有主轨（`main_media_track_id` 指向 Media Track）。
- 空 Timeline 首次拖入仍按现有规则在同一事务内创建所需 Track 并把新建 Media 轨设为主轨；`linked A/V` 首次拖入现在只创建**一条** Media 轨而不是两条，`Undo` 一次恢复零轨零身份。
- 首个素材是纯音频时，新建轨是 Media 轨并成为主轨；该情形不再被 “无视频轨” 阻塞。删除最后一个 Clip 后仍按 `TE-REQ-017` 清空全部空轨与主轨身份。

### 29.4 分离命令与菜单

- 新命令 `CommandId.EDIT_DETACH`，payload 携带 `(tab/session correlation, target clip_id, element_ids | None)`，经唯一 `WorkspaceCommandRouter` 分发到 `DetachClipElementsEdit`。菜单与命令不直接修改 Project。
- 菜单可用性由 Qt 从当前投影的 `Clip` element 数量决定：单元素 Clip 不显示分离菜单；多元素 Clip 显示 “分离 / Detach” 子菜单与 “全部分离 / Detach All”。
- 子项按 `elements` 稳定顺序列出，使用类型 + 用户可区分的名称；同类重名时追加稳定显示序号。静态文案走既有 Qt i18n，媒体名称/文本等用户数据不翻译。
- 子项 identity 使用 Element ID，不使用菜单序号；提交前按 §18.2 重新校验元素集合，元素在菜单打开后发生变化时按陈旧 request 拒绝。
- `EDIT_UNLINK` 命令与 Product > Edit 的 `Unlink Audio and Video` 菜单项在同一切换中删除；不保留别名或隐藏入口。

### 29.5 新轨承接控制状态（输出等价）

- **承接轨控制状态按目标 TrackKind 分别确定，不无条件继承**：
  - **Media 承接轨**（承接含非 Subtitle Element 的 Clip）：继承源轨的 `muted`、`soloed` 与 `sync_locked`，取 `locked=false`。这使同一 Audio Element 的可听性与是否参与 solo 集合逐值不变（[Program §27.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)）。
  - **Subtitle 承接轨**（承接 Subtitle-only Clip）：取 `muted=false`、`soloed=false`（Subtitle Track 的唯一合法值，Core/JSON 拒绝 `true`），`sync_locked` 沿用源轨，`locked=false`。该轨按构造只含 Subtitle Element，不产生音频贡献，因此强制 `false` 不会改变分离前后的可听性、其它轨音频贡献或全局 solo 行为。
  - 不得用“新建默认值”代替上述规则，也不得把源轨的 `muted`/`soloed` 直接写到 Subtitle 轨而制造非法状态。
- 需要为剩余容器迁出兼容轨时（即结果变成 Subtitle-only 而源轨是 Media 轨，或反之），迁移后的承接轨按上一条同样按目标 kind 取值；源轨保留原值。此时源轨可能变空，但仍按 `TE-REQ-152` 保留。
- 控制状态等价必须按具体矩阵验证：从 `muted=true`、`soloed=true`、`muted+soloed` 的 Media 轨分别拆出字幕，以及 `{Audio + Subtitle}` 拆出 Audio 后剩余容器变为 Subtitle-only 的情形，均需断言目标轨合法、其它轨音频贡献集合不变、全局 solo 活跃性不变。
- 新轨插入位置：先按 `TE-REQ-151` 处理“继承原 Clip ID 的结果”（部分分离时是剩余容器；Detach All 时是原 primary 对应的结果）——它仍兼容源轨时**留在源轨**，不兼容时先为它在源轨正下方建兼容轨并迁入；随后按原 `elements` 顺序依次为其余拆出结果插入紧接其后的连续位置。最终顺序为“源轨（若保留继承结果）或源轨+兼容轨（若迁移），然后结果轨按原元素顺序”。`Subtitle` 结果不得被送到远处字幕区；Media 与 Subtitle 轨允许紧邻混排。
- 因此 Detach All 不一定使源轨变空：当原 primary 结果仍兼容源轨时它留在源轨（与 §26.5 示例一致）；只有该结果需要迁移时源轨才可能变空。两种情形都不得删除源轨、不得改 `main_media_track_id`。
- 新轨不成为主轨；Detach 不改变 `main_media_track_id`。

### 29.6 取消、迟到与隔离

- 菜单打开、hover、子菜单展开与 ghost 预览不写 Project、不 dirty、不增 revision。
- Esc、切标签、失焦、renderer revoke、窗口外松手与 stale revision 零副作用，不遗留占位轨。
- 提交成功后的 selection、focus、playhead、zoom 与横向视口保持既有规则：结果 Clip 可见，不无故跳顶或横向回零。
- 既有异步 Media admission 的 pending/取消/迟到隔离语义不变；分离本身不需要媒体 admission，但不得绕过源轨 locked 与 expected revision 门禁。

### 29.7 反向检查

- app 中不存在 `AVClipLink`/`av_clip_links`/`AVTrackPair`/`av_track_pairs` 引用、companion 解析或双轨放置计划。
- `EDIT_UNLINK`、`UnlinkAVClipsEdit` 与相关菜单/快捷键在产品路径中不可达。
- 每次放置与分离只提交一个 transaction；失败路径不遗留轨、Clip 或 Element。

### 29.8 多音频放置的时间换算契约（Q1-A，2026-09-19；坐标已按实现修正）

用户已确认 **Q1-A**：复用现有 Source patch 区 AUDIO 流选择器改为多选，不新增“附加音频流”面板或第二份选择状态。候选是当前 Asset 已确认的音频流；默认选择保持现有单流行为；选中集合按**稳定候选流顺序**排列，不按点击先后；选择器显示已选数量并逐流可辨认；**“选中参与放置的多条流”与“当前查看/编辑 In/Out 的那一条流”是两个不同状态，切换查看对象不得丢失多选集合**；每条选中流在 `SourceRangeLibrary` 中保存自己的 In/Out；关闭 AUDIO patch 时不放置任何音频 Element。

#### 三个坐标必须分开（已按实现核对，2026-09-19 修正首版错误）

| 名称 | 含义 | owner |
| --- | --- | --- |
| **Asset presentation range** | Asset 内的绝对位置，全流共享；一条流可用区间是 `[presentation_offset, presentation_offset + duration)` | `movix.app` 的 `SourceRange` / `SourceAvailability` / Source Monitor In/Out |
| **流内 source range** | 某条流内部、从 0 开始的区间；**这是 `Clip.source_range` / `Element.source_range` 唯一存储的坐标** | `movix.core._source_mapping.local_source_range` |
| **Element 局部 `clip_range`** | 元素相对 Clip 容器起点的偏移 | `movix.core._composite_clip` |

首版草稿曾把 Source Monitor 的 presentation range 原样写成 `Element.source_range`，**这是错的**：`TimelineEditor._local_source_range` 做的是 `asset_range.start − stream.presentation_offset`，而 `_target_project` 在比较关联成员时又用 `presentation_offset + source_range.start` 还原回 presentation 坐标。app 不得把 presentation range 直接写进 graph。

#### 换算（唯一 owner：`movix.core._source_mapping`）

```text
P                  = SourceAvailability.effective_range（本次 placement 的默认 presentation range）
R_c                = SourceRangeLibrary.get_range(asset_id, stream_id) 若已设置，否则 P
S_c                = R_c（该分量的 Asset presentation range；不帧对齐、不拉伸）
A = min_c S_c.start ；B = max_c S_c.end ；Dc = B − A        ← 容器并集在 presentation 坐标中计算
Clip.timeline_range   = [T, T + Dc)                         T = 用户选择的落点
Element.clip_range    = [S_c.start − A, S_c.end − A)        同一坐标系内相减，无需换算
Element.source_range  = local_source_range(S_c, presentation_offset = offset_c,
                                           stream_duration = duration_c)
                      = [S_c.start − offset_c, S_c.end − offset_c)
```

- **不得把 `P` 直接填给所有流**：已单独设置 In/Out 的流必须用自己的 `R_c`。
- **不得默认从局部零点开始**：`clip_range.start = S_c.start − A`，`source_range.start = S_c.start − offset_c`，两者都可能非零。
- 容器取并集、不收紧；`Element.source_range` 与其 `clip_range` 同时长。
- `local_source_range` 拒绝 `S_c.start < offset_c`（流尚未可用）与 `source_range.end > duration_c`（超出流尾）；`TimelineEditor` 与新装配 primitive 委托同一函数，两条路径不可能漂移。
- Element 顺序 = `[video 分量（若有）] + [选中的音频分量按稳定候选流顺序]`；`primary_element_id` 解析的是 **Element identity**，不是 `stream_id`。

#### 身份

每次放置由**现有身份分配 owner**（app 计划，press-time 冻结）生成独立的 Clip ID 与**独立的 Element ID**；`assemble_clip` 只校验唯一性、不发明 ID。Element ID 与媒体引用（`asset_id`/`stream_id`）是两件事：同一 Asset 可被多次放置，各次得到的 Clip/Element ID 互不相同而媒体引用相同。计划重试、事务重投与 Undo/Redo 回放使用同一批已冻结 ID，因此结果逐值稳定。

#### 对齐与拒绝

- **无 video 分量**：`T` 精确取用户落点，不要求 `edit_rate` 对齐（连续音频逻辑时间）；`A` 可为任意精确时间；`S_c` 不被量化，保持完整连续精确音频时间。
- **有 video 分量**：video 元素的绝对边界 `T + (S_v.start − A)` 与 `T + (S_v.end − A)` 都必须按 `edit_rate` 帧对齐，其 `source_range` 按源帧率对齐（`conform=nearest_frame` 时源边界可不对齐源帧，但仍受 Stream 边界与最近帧采样规则约束）。
  - **派生默认范围**（`SourceAvailability.effective_range` 没有显式 Source In/Out，即唯一共同 presentation range）：由 app 放置计划在 `movix.app.placement.resolved_placement_window` 中解析到 edit grid。`A` 与各分量起点保持精确不变，只把窗口 duration 向下取整到最后一个完整 edit frame（`movix.app._frame_time.align_window_to_edit_rate`，对已对齐窗口逐值返回原范围）；窗口不足一个 edit frame 时以 `source_range_unavailable` 拒绝。`S_v.start == A`（默认共同范围下即如此）时只要 `T` 帧对齐即可，窗口终点随解析结果落在 grid 上。ghost、admission、candidate、release/commit 消费同一解析结果，预览过的时长不会在 commit 时被静默改变。
  - **显式 Source In/Out**（`availability.source_range`）是用户精确意图，永不重新量化；若其时长无法得到 edit grid 上的 video 绝对边界，Core 整体结构化拒绝（`FRAME_MISALIGNED`），不吸附、不裁剪。
  - 某音频 In 早于 video In 导致 video 容器内偏移非帧对齐时**整体结构化拒绝**（`FRAME_MISALIGNED`），不得静默吸附、裁剪或丢弃该音频。
- 关闭 AUDIO patch：不产生任何音频 Element；若因此没有任何参与分量，沿用既有“至少需要一个 video 或 audio 分量”的拒绝。
- patch 歧义（候选重复、未确认流、目标不可证明）继续按 `TE-REQ-019` / `TE-REQ-047` 结构化阻塞，不猜测。

#### 逐例验证（必须写成自动用例）

以下按 `edit_rate = 25`、`T = 100s`、video `stream-v` presentation offset `1s`、音频 `stream-a1` offset `2s`、`stream-a2` offset `2.5s`、各流 duration `20s` 计算。**每条都必须经媒体绑定校验，并与 `TimelineEditor` 的同一换算逐值对照**（只比较装配出的数字不足以证明选取的源区间正确）。

```text
例 1 默认单流（同 presentation range，不同 offset）
  S = [3s, 7s)（video 与 a1 共用）
  A=3  Dc=4
  video clip_range [0,4)   source_range [2,6)      (3−1, 7−1)
  a1    clip_range [0,4)   source_range [1,5)      (3−2, 7−2)

例 2 延迟 + 短音频
  S_v=[3s,7s)   S_a2=[3.5s,6s)
  A=3  Dc=4
  video clip_range [0,4)        source_range [2,6)
  a2    clip_range [0.5s,3.5s)  source_range [1s,3.5s)   ← 延迟 0.5s、长度 2.5s，未拉伸

例 3 逐流不同 In/Out → 一个并集容器
  S_v=[3s,7s)  S_a1=[2s,5s)  S_a2=[2.5s,6s)
  A=2  B=7  Dc=5
  video clip_range [1,5)        source_range [2,6)
  a1    clip_range [0,3)        source_range [0,3)
  a2    clip_range [0.5,4)      source_range [0,3.5)
  video 绝对起点 101s → 帧对齐 ✓

例 4 合法源尾边界
  a1 可用 presentation 区间 [2s,22s)；S_a1=[18s,22s)
  source_range [16s,20s) 合法（end 恰等于 duration）；[18s,22.5s) 拒绝 SOURCE_OUT_OF_BOUNDS

例 5 video 偏移非帧对齐 → 拒绝
  S_v=[3s,7s)  S_a2=[2.5s,6.5s)
  A=2.5  Dc=4.5；video clip_range.start = 0.5s → 绝对 100.5s → 2512.5 帧 → 非对齐
  整体结构化拒绝 FRAME_MISALIGNED，不得吸附或裁掉 a2
```

#### 接线、最终 consumer 与禁止项

- **当前状态（2026-09-20）**：本节所述路径已接线。Source patch AUDIO 有序多选控件已接入正式 `SourceMonitorPanel`；四类 placement 的 command payload 携带 `CompositePlacementRequest`（冻结的有序分量、单一 Media 目标轨与 app 分配身份），`movix.editing` 的四个 composite edit 直接消费它；`resolve_media_drop_plan` 对 `MEDIA` 轨按单一复合 Clip 解析（含新建单 `MEDIA` 轨）。端到端证据：`tests/ui/test_qt_source_composite_creation_semantic.py`、`tests/app/test_composite_placement_execution.py`、`tests/app/test_media_drop_plan.py`。仍属 Design/Plan、未实现的部分不再属于本节当前范围。
- **最终 consumer**：四类 placement 命令（payload/edit）→ `movix.app` 放置计划与 Source patch 多选 → Qt 选择器/ghost；分离则由 `DetachClipElementsEdit` → 路由/菜单消费。
- **下一接线门**：目标 `Project`/`Sequence` 装配 + semantic snapshot 就绪后，把 `assemble_clip` 接进 editing 的 placement operation，并把多音频集合接进 app plan/payload 与 Q1-A 控件；在此之前不切换产品 reader 或全局 `TrackKind`。
- **禁止**：把手写 fixture 或直接构造 `Clip(...)` 当作产品创建路径；用测试固定错误坐标；为多音频新增第二个 Source 选择状态或第二份范围语义；以“私有模块互相调用”当作产品接线或功能完成。

#### 29.8.1 app 多音频放置计划的准备状态（Q1-A，2026-09-19）

`movix.app.composite_placement`（staging，尚未接入命令路径）已实现放置计划侧：

- `stable_audio_candidates(asset)`：仅取 **Asset 已确认的音频流**，按 Asset 自身 Stream 顺序（稳定候选顺序，非点击顺序）；未确认/未知 id 一律忽略而不猜测。
- `AudioSelectionState`：`selected_stream_ids`（参与放置）与 `viewed_stream_id`（当前查看/编辑 In/Out 的流）是**两个独立状态**，`with_viewed_stream` 只改查看对象、不动选中集合，选中集合也从不被收敛成单选；`audio_patch_enabled=False` 时解析为空集合且不产生任何音频 Element。
- 逐流 In/Out：`stream_range` 按 `(asset_id, stream_id)` 查 `SourceRangeLibrary`（presentation 坐标），仅有自己 In/Out 的流使用它，其余回落到 placement 默认范围——**不把共同范围复制给已有自有范围的流**。
- `build_composite_placement_plan`：输出 `[video?] + [选中音频按稳定候选顺序]` 的冻结 `PlacementComponent` 序列与 `clip_id`/`primary_element_id`；**Element ID 由调用方的身份分配 owner 提供**（`audio_element_ids` 逐流一个，绝不从 `stream_id` 派生），计划一次冻结以便事务重试与 Undo/Redo 回放复用同一批 ID。
- 坐标：本模块不做任何换算、也不加 `presentation_offset`；`asset_range` 就是 presentation range，转换由 Core `_source_mapping` 唯一负责。

**已接线（2026-09-20）**：Source patch owner 的有序多选状态与计划派生（§29.8.2）已接正式面板；四个放置 command payload 携带冻结的 `CompositePlacementRequest`，四个 composite edit 直接消费它；旧标量单选 combo 已从正式面板删除。

**候选筛选与放置请求校验必须分开**（2026-09-19 补）：

- `stable_audio_candidates(asset)` 只负责**列候选**：Asset **已确认**的音频流，按 Asset 自身 Stream 顺序。
- `AudioSelectionState.projected_stream_ids(asset)` 只做**投影**（UI 用），不校验。
- **AUDIO patch 开启时**，`validate_audio_request(asset, selected_stream_ids)` 对选中集合逐项校验并按既有错误契约**结构化拒绝**：未知 Stream → `ENTITY_NOT_FOUND`；非 `AudioStream` → `TRACK_TYPE_MISMATCH`；未确认 → `INVALID_OPERATION`（`reason=stream_unconfirmed`）；重复 → `DUPLICATE_ID`。因此“一个有效音频 + 一个失效选择”**整体拒绝**，不会静默缩减请求后只放部分分量。
- **AUDIO patch 关闭时**仍不放置任何音频 Element（已确定行为不变），且不触发请求校验。
- 视频分量经 `validate_video_request(asset, video_stream_id)` 校验：必须是**真正已确认的 `VideoStream`**（未确认的真实 `VideoStream` 同样以 `INVALID_OPERATION`/`stream_unconfirmed` 拒绝）。

#### 29.8.2 有序音频多选接入 Source patch owner 与接线边界（Q1-A，2026-09-19）

**单一 session owner**：有序音频多选状态由既有 `TargetPatchSession`（`movix.app.target_patch`）拥有，不新增第二份 session/history/选择状态 owner。新增状态均为 session-only，不进入 Project JSON、history、dirty 或 revision：

- `has_explicit_audio_selection(asset_id)` / `audio_selected_stream_ids(asset_id)`：用户显式设置的**有序**参与放置集合；未设置时返回 `()`，表示沿用今天的默认单流行为，而不是“空选择”。
- `set_audio_selection(asset_id, stream_ids)` / `toggle_audio_selection(asset_id, stream_id, default=...)` / `clear_audio_selection(asset_id)`：`toggle` 首次以调用方给出的当前有效默认（单流）为基，避免第一下就清空。
- `viewed_audio_stream_id(asset_id)` / `set_viewed_audio_stream(asset_id, stream_id)`：当前查看/编辑 In/Out 的流，**与参与放置集合相互独立**，切换查看对象不改变选择。
- `clear_asset` / `clear_all` 同步清理上述状态；多标签各自隔离，关闭重开丢弃。

**计划派生（同一 owner 的只读快照，`movix.app.composite_placement`）**：

- `placement_audio_selection(session, asset_id, availability)`：从 session 读出 `AudioSelectionState`；未显式设置时物化默认单流（AUDIO patch 的 `stream_id`，否则唯一已确认音频流）；AUDIO patch 关闭时 `audio_patch_enabled=False`。
- `presentation_ranges_for_asset(range_session, asset_id)`：把 `SourceRangeLibrary` 的逐流 In/Out 转成 presentation 坐标的 `(asset_id, stream_id) -> TimeRange`，不做任何换算。
- `resolve_composite_placement_plan(...)`：唯一 session 驱动的放置计划入口，输出冻结的 `CompositePlacementPlan`。范围规则（`TE-REQ-047`，复用既有 owner）：先取每个参与流的显式 In/Out；**只有缺少自有范围的流才消费 `SourceAvailability.effective_range`**（显式 Source Monitor 范围合法时优先，否则为唯一共同 presentation range）。全部参与流都有自有合法范围时**不要求**共同交集，也不得因此拒绝；显式越界范围由 Core `assemble_clip`/`local_source_range` 整体拒绝，**不静默回落默认范围**。容器并集与元素局部/流内范围由既有 Core `assemble_clip` 与 `validate_clip_media_bindings` 计算，app 不重复换算。无任何参与分量或需要默认范围但无可用默认时结构化拒绝。`clip_id` / `video_element_id` / `audio_element_ids` 由 app 身份分配 owner 提供并一次冻结，供事务重试与 Undo/Redo 回放复用。

**请求校验整体拒绝**：`resolve_composite_placement_plan` 在构建任何分量之前调用 `validate_audio_request`，因此“一个有效音频 + 一个失效选择”整体拒绝（`ENTITY_NOT_FOUND` / `TRACK_TYPE_MISMATCH` / `INVALID_OPERATION` / `DUPLICATE_ID`），不会先用 UI 投影过滤再绕过校验。

**Qt 投影与 intent 边界（控件已实现并组件验证；正式面板未接）**：`SourcePatchProjection` 新增 `audio_selected_stream_ids`（稳定候选顺序）与 `audio_viewed_stream_id`，`selected_stream_ids_for("audio")` 返回有序集合。`SourceMonitorAdapter` 提供两个**互相独立**的 intent：`set_viewed_audio_stream(stream_id)` 只改 viewed stream，`set_audio_stream_selected(stream_id, selected)` 只改有序放置集合；`set_patch_stream` 对 AUDIO 仍同时更新 viewed stream（旧单选路径语义）而不动选择集合。旧标量 `audio_stream_id` 保持不变，因此现有 Append/Insert/Overwrite/Place 产品路径行为不变。

- **查看流 → 实际 Source 编辑目标（已接）**：`set_viewed_audio_stream` 在更新 session/projection 后发 `viewed_stream_changed`；`_WorkspaceSourceRuntime` 监听并复用既有 coordinator/`SourceRangeSession` owner（`load_asset_stream`）把播放/定位与 In/Out 重定向到该流，**不**改参与放置集合，也不另建范围存储或 playback owner。现有证据是 **adapter/runtime 集成回归**（查看由 adapter intent 触发、In 经真实控件）；完整用户语义（用户选择查看流 → 设置 In/Out → 多音频放置）待正式控件与四类命令统一接线后补齐。
- **控件**：`movix.ui.qt._source_audio_selection.SourceAudioSelectionControl` 已实现（标准 `QComboBox` 选 viewed stream + 逐流 checkable `QPushButton` 选放置集合 + 已选数量标签），有独立组件意图测试（真实鼠标/键盘，不经 Workspace）。
- **正式面板已接（2026-09-20）**：`SourceAudioSelectionControl` 已接入正式 `SourceMonitorPanel`，旧标量单选 combo 删除，两个 intent 分别驱动查看流与有序放置集合；控件状态仍是 session-only。
- **已闭环（2026-09-20）**：真实查看/编辑流与多选放置的完整闭环（四类 payload/edit 消费冻结复合计划、Qt 单卡、分离菜单、history）已接通，证据见 `tests/ui/test_qt_source_composite_creation_semantic.py`。

**下一接线门（原子批，本批不切）**：

1. `movix.editing`：`AppendClipsEdit` / `InsertClipsEdit` / `OverwriteClipsEdit` / `PlaceClipsEdit` 由标量 `audio_stream_id` 改为有序音频分量集合（每项 `(stream_id, source_range)`），调用 Core `assemble_clip` 生成单个复合 Clip，单事务、单 history entry。
2. `movix.app`：四个 `*CommandPayload` 与 `TimelineEditCoordinator.*` 改为消费 `resolve_composite_placement_plan`；身份分配 owner 在 press-time 冻结 Clip/Element ID。
3. `movix.ui.qt`：Source patch AUDIO 选择器改为多选（扩展既有语义 Driver，不建第二套 session/history/选择状态 owner）；Timeline 单卡投影；分离菜单接 `DetachClipElementsEdit`。
4. 全部 consumer 就绪后同批切 Core/schema、Program DTO/evaluator、history、app、Qt，并删除旧 `AVClipLink`/companion 路线。

**禁止**：在原子批之前用兼容 adapter、第二份选择状态或虚构身份把多音频提前接入旧产品路径；把 UI 投影当成请求校验；把手写 fixture 或直接构造 `Clip(...)` 当作产品创建路径。


### 当前 Timeline 拖动放置补充（2026-10-04）

本条仅覆盖 Media Panel Drop 与既有 Clip Move，supersede §28.10/§28.13 中拖入主轨走 `EDIT_INSERT` 及只主轨磁性的旧描述；显式 Source Insert 不变。

`PlaceCommandPayload(at, request, new_tracks=(), magnetic=False)` 与 `place_payload_from_drop_plan(plan, *, magnetic=False)` 携带目标轨的 session 磁性状态。Router 的 `EDIT_PLACE` 转发到 `TimelineEditCoordinator.place(..., magnetic=False)`；磁性目标既有轨的尾部 MoveClipsEdit 与 PlaceClipsEdit 在同一 execute/history 事务提交。新轨只建轨并放置，不修改其他轨。非磁性放置保留精确时间和完整 Clip 碰撞拒绝。

`movix.app.magnetic.plan_magnetic_insert(*, timeline, track_id, at, duration)` 返回目标轨尾部连续排列的 MoveClipEdit 元组：从 `at + duration` 开始，按原顺序排列 start >= at 的 Clip；其他轨不动。at 必须非负、duration 必须正、target 必须 MEDIA，否则 ValueError；目标不存在沿用 CoreError。目标锁定及最终碰撞由统一 editing candidate 原子拒绝。它与 Move 的边界/排列 helper 共用，并由 Qt adapter 经 app callback 消费同一计划投影 hover 卡片位置，不在 Qt 复制位移规则。磁性 Move 从开启磁性的源轨移出时闭合被移走区间，关闭磁性的源轨保留空隙；同轨重排只移除源区间一次，落回原位置无历史副作用。

产品规则见 [Timeline Editing Requirements §24](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)。回归：`tests/app/test_composite_magnetic_and_trim.py`、`tests/ui/test_qt_main_track_magnetic_semantic.py`、`tests/ui/test_qt_media_panel_drop_semantic.py`。

## 30. Clip Copy / Paste / Duplicate（`OPEN-055`，2026-10-21）

产品结果见 [Timeline / Editing §14.4](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)，事务与 identity 规则见 [Unified History §19](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)。本节拥有 app 侧的 copy cache、命令登记、目标解析与反馈。

### 30.1 命令与作用域

| CommandId | handler family | scope / focus | gates |
| --- | --- | --- | --- |
| `edit.copy` | `editing.copy_clips`（session cache） | `FOCUS_LOCAL` / `TIMELINE` | `TARGET_COMMAND_ACCEPTING` |
| `edit.paste` | `editing.paste_clips`（`PasteClipsCommandPayload` 可选） | `FOCUS_LOCAL` / `TIMELINE` | `TARGET_COMMAND_ACCEPTING` + `TARGET_PERSISTENT_MUTATION_OPEN` |
| `edit.duplicate` | `editing.duplicate_clips`（`PasteClipsCommandPayload` 可选） | `FOCUS_LOCAL` / `TIMELINE` | `TARGET_COMMAND_ACCEPTING` + `TARGET_PERSISTENT_MUTATION_OPEN` |

三者都经唯一 `WorkspaceCommandRouter`；没有第二套 shortcut owner、clipboard owner 或事务路径。Copy 不要求持久 mutation gate（tab 正在保存时仍可复制），Paste/Duplicate 与其它持久编辑同等门禁。

命令启用态：无 Timeline 选择时 Copy/Duplicate 为 `no_selection`；本标签没有可用 copy cache（或 cache 来源 session/Project 与当前标签不一致）时 Paste 为 `clipboard_empty`；文本输入、IME 组合、modal、Timeline 拖动与焦点移出 Timeline 时三者按既有 focus-local 规则拒绝，因此文本框获得焦点时 Ctrl+C / Ctrl+V 仍由原生控件处理。

### 30.2 copy cache（session-only）

- `movix.app.clip_copy.capture_clip_copy` 把当前选择封装为不可变 `ClipCopyCapture`：完整 `Clip` 值（复制时刻的内容快照）、其来源 Track ID、以及**全部绑定 Clip 都在选择内**的 Timeline 转场。
- 快照记录 `session_id` / `project_id` / `sequence_id` / `timeline_id`；Paste 前重新核对四者，跨标签、跨工程（即使同一路径在两个标签打开）、跨 Sequence 或旧 Timeline 图一律 `clipboard_source_mismatch`。
- cache 属于每个 Workspace 标签的 session 状态（`WorkspaceCommandProjectionOwner`），不进入 Project/history/dirty/revision 或 media observation；标签关闭或同一标签 New/Open 后随 session 身份一起丢弃。
- 不向系统剪贴板发布任何内容；Copy 不产生 Project mutation。

### 30.3 Paste 与 Duplicate 映射

- **时间**：快照的 anchor（复制时的 primary Clip）起点映射到 Paste 时刻，Paste 时刻为当前 Program 播放头按 Sequence edit rate 向下的编辑帧；其余成员保持与 anchor 的精确相对时间。Duplicate 用同一映射，但把整组平移 anchor Clip 的 duration，副本紧随原对象之后。
- **轨道（Paste 消费明确目标轨）**：Paste 的落地轨是本标签既有的 Media Track target（`TargetPatchSession.track_target_ids` 投影到 command interaction 的 `target_media_track_ids`），anchor 落在该轨；其余成员按其来源轨与 anchor 来源轨之间的 Media 轨序差平移同样的距离，多轨相对关系因此可解释、可复核。没有目标轨（`paste_target_missing`）、多于一个（`paste_target_ambiguous`）、目标轨不存在/不是 Media 轨/已锁定（`paste_target_missing` / `paste_target_incompatible` / `paste_target_locked`）或某个成员算不出合法目标轨（`paste_target_track_missing`）时整组拒绝：Paste 不回退到来源轨、不猜测 ordinal、不新建轨道。Copy 的来源身份与 Paste 的目标身份是两件事，分别记录、分别校验。
- **Duplicate**：保持自己的独立落地策略——每个副本回到它自己的来源轨，整组平移 anchor duration；同样不建轨、不覆盖。
- **转场**：整组绑定的 Cross Dissolve / Fade 随内容一起复制，使用新 identity、重绑定新 Clip，并改绑到副本实际落地的 Track（跨轨 Paste 不会留下指向来源轨的转场）；只绑定选择外 Clip 的边界转场不复制，不产生孤儿引用。切点、时长、对齐与颜色逐值保持。
- **转场必须先通过 fresh admission**：只要计划里含转场，直接路径就以 `transition_admission_required` 拒绝。app 侧 `prepare_clip_paste_admission` 冻结计划与 `build_paste_candidate` 候选图，`begin_clip_paste_admission` 复用唯一 `MediaObservationOwner`（fresh FULL_SCAN batch）与唯一 `TransitionHandleOwner`（可取消后台解码）逐个证明每个转场切点，产出 `ClipPasteAdmission`（请求 digest、期望 edit version、observation scope、每个转场的 `TransitionAdmissionIdentity` 与媒体 revision）。Router 在唯一事务前复核 kind / session / 来源身份 / 目标轨一致（`paste_target_changed`）/ observation scope 与 `transition_admission_is_current`，任一项不符即拒绝且零副作用。Qt 只负责编排该 admission，随后以 `PasteClipsCommandPayload` 派发同一条命令；解码失败、文件变化、取消、stale、迟到结果一律不提交。无转场的 Paste/Duplicate 仍走同步直接路径。
- **同步失败也不能丢**：既有 owner 可能在 `subscribe_batch` / `submit` 返回 subscription 之前同步回调（例如 native cancel token 无法创建，或 observation owner 已关闭）。admission 编排把这类回调排到 subscription 登记之后再重放，保证仍是恰好一次终态（FAILED / CANCELLED / STALE），既不重试也不吞掉 typed failure；Qt 侧同样以 queued delivery 接收结果，先登记 pending runner 再消费，因此失败会被显示且 pending 槽位随之清空。
- 成功后 selection 变为新副本集合、primary 为 anchor 副本；播放头、zoom 与 viewport 不变。失败（含 collision、locked、缺轨、越界、非帧对齐、目标变化、admission stale、来源不符）不产生部分副本，也不改 Project/history/dirty/revision。

### 30.4 呈现与文案

Product > Edit 提供 `Copy Clips` / `Paste Clips` / `Duplicate Clips`；快捷键为 `Ctrl+C` / `Ctrl+V` / `Ctrl+D`（`Ctrl+C`/`Ctrl+V` 使用平台标准序）。Copy 成功后在状态栏反馈复制数量与帧范围；Paste/Duplicate 反馈副本数量；含转场的 Paste/Duplicate 先反馈「正在校验已复制的转场素材与余量…」。失败反馈使用 typed code（`clipboard_empty`、`clipboard_source_mismatch`、`paste_track_missing`、`paste_before_zero`、`paste_time_misaligned`、`paste_target_missing`、`paste_target_ambiguous`、`paste_target_track_missing`、`paste_target_locked`、`paste_target_incompatible`、`paste_target_changed`、`track_locked`、`track_type_mismatch`、`clip_overlap`、`transition_conflict`、`transition_admission_required`、`transition_admission_stale`、`paste_admission_observation_failed`、`paste_admission_handle_failed`、`paste_admission_worker_unavailable`、`selection_stale`）与既有中文 TS/QM 文案，不解析英文异常文本。

Paste 的启用态由命令状态 owner 给出：无 copy cache → `clipboard_empty`；无目标轨 → `paste_target_missing`；多于一个目标轨 → `paste_target_ambiguous`；目标轨不存在/非 Media/锁定 → 相应 typed code。Source Monitor 的 track target 变化会重新发布 command interaction，启用态与提示始终描述当前目标；三者都是 focus-local Timeline 命令，焦点在 Source Monitor（例如刚改完 track target）或文本框时按既有规则禁用，用户回到 Timeline 后才可用。

### 30.5 当前实现证据

`tests/app/test_clip_copy_paste.py`（含显式目标轨、目标缺失/歧义/不存在/锁定、计划转场随落地轨改绑）、`tests/app/test_clip_copy_admission.py`（经真实 `WorkspaceCommandRouter` 的成功、媒体变化、decode 失败、取消、迟到结果、stale 与整组零副作用）、`tests/ui/test_qt_clip_clipboard_semantic.py`（真实 Workspace 的 copy→target→paste→undo/redo→save/reopen、Product 菜单、快捷键、文本焦点例外，以及含转场 Paste 的真实 admission 成功与 decode 失败零副作用）、`tests/export/test_clip_copy_export_backend.py`，以及 [Unified History §19](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md) 列出的 Core/editing 测试。
