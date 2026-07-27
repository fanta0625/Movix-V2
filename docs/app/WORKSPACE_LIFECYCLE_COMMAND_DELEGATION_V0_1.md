# Movix Workspace Lifecycle / Command Delegation v0.1 目标契约

## 1. 文档状态、范围与真实来源

- 契约版本：`movix.workspace_lifecycle_command_delegation.v0.1`。
- 状态：**已接受；2026-07-27 经战略总对话复审。**
- 实施授权：无。本文不授权 Python、Qt、测试、Project JSON、Core、Sequence / Program、Monitoring 或 composition 实现。
- 前置长期决策：已接受的 [Workspace / Composition Architecture](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) 与 [ADR-0003](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)。
- 产品来源：[Desktop Editor Requirements](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)、[Workspace / Project Requirements](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[Commands / Keyboard / Accessibility Requirements](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)、[Recovery / Diagnostics Requirements](../product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)、[Export / Delivery Requirements](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) 与 [Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)。
- 当前行为来源：[Document Lifecycle v0.1](DOCUMENT_LIFECYCLE_V0_1.md)、[Command Routing v0.1](COMMAND_ROUTING_V0_1.md)、[A/V Preview Coordination v0.1](AV_PREVIEW_COORDINATION_V0_1.md)、[Export Coordination v0.1](../export/EXPORT_COORDINATION_V0_1.md) 及对应代码、契约测试。

本文锁定路线 B 下 Workspace lifecycle 与 command delegation 的**目标公开行为**。本文出现的计划名称按第12节分别属于未来package-public候选、owner-internal/test seam或仅架构角色，都不是当前实现：不得据此把名称加入 [Movix App Python API v0.1](APP_PYTHON_API_V0_1.md)、`movix.app.__all__`、当前公开数量或代码。

当前代码仍是一个应用级 `DocumentSession`、一个 `CommandRouter`、一个 `CommandStateCoordinator` 和一个 current-only `_CommandContextProvider` runtime bundle。现有 Contract 与测试继续拥有这些当前行为，直到后续经过授权的兼容、迁移和删除批次完成。本文不把未来行为伪装成已经实现。

### 1.1 Contract owner 与文档组织决定

目标 owner module 分为两个明确边界：

| 目标 owner module | 职责 | 不拥有 |
| --- | --- | --- |
| `movix.app.workspace` | Workspace、标签集合/顺序/current、路径 identity/registry/reservation、New/Open/Recent/Save As 协调、Close/Exit、全局 Export slot、immutable observation | Core Project 内容、per-tab history、Preview transport、Export job/progress、Qt 对象 |
| `movix.app.workspace_commands` | application-global 路由、fresh current-tab delegation、focus-local target、origin-bound dialog/continuation、长任务 allow-list gate | 通用 command bus、service locator、Project mutation、Qt focus 真相、领域任务真相 |

per-tab Project Session 与 Project Command 的最终实现可以包装、拆分或替换当前类；本文只锁定 Workspace 消费的最小边界，不预选统一 Project history 的内部结构。建议的实现 owner 是 `movix.app.project_session` 与 `movix.app.project_commands`，但这两个模块的完整公开面须由后续实施计划审核。

本批选择**一份 Contract、两个 owner module**，不再拆成第二份 Command Delegation Contract，理由是：Workspace/tab/session/runtime identity、revision、路径事务、Close/Exit、Export slot 和 continuation origin 共享同一相关性模型。拆成两份会重复定义 token、stale 和 teardown 接受域，反而容易产生两个不一致的真实来源。若未来 command surface 独立演进到明显超出本文可读范围，再以 successor Contract 拆分，不追溯复制本契约。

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

### 4.4 Observation 规则

目标公开读取入口是 `Workspace.observe() -> WorkspaceState`。任何 push notification 只允许表示“可能有新 revision”，消费者收到通知后仍须重新调用 `observe()`；notification payload 不能成为第二份状态真相。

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
7. storage publication前fresh复检identity；publication后、registry commit前再次检查实际receipt target与新identity。任何一次检查都不能只信任registry中的cached `object_key`。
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
执行可失败 I/O 或 child 协作
        ↓
最终复核 identity/revision/receipt
        ↓
在 Workspace owner 中单一 commit
        ↓
发布 fresh immutable snapshot
```

commit 前失败保持 published Workspace、未涉及标签和其 owner 不变；已明确成功的独立 Save 是例外，它已经有自己的 publication commit，不因后续 Exit 失败重新变 dirty。Workspace 不做跨多个文件的虚假原子回滚。

### 6.2 New Project

1. command 层先完成 target、节目初始设置和 overwrite 等所需用户决定；Workspace owner 不弹 UI。
2. 捕获 Workspace origin，创建 operation，inspect 并 reserve target。
3. 在不可见 staged owner 中创建合法 Core Project、Project Session、history boundary 和 Project Runtime；任何失败不产生 tab。
4. 冻结 snapshot/session/operation/target，执行 verified atomic publication；复用现有 no-clobber、receipt、hash、stale 与失败原子性测试向量。
5. 复核 receipt 与 path identity；以一个 Workspace commit 注册路径、追加 tab、设置 current、发布 tab/session/runtime identity 并推进 revision。
6. 新 tab 初始 clean。此前 current tab 不关闭、不替换、不重建。

用户取消或 publication 前失败释放 staged owner 和 reservation；旧 Workspace 完全不变。不可中断I/O返回后的结果仍须检查operation接受域，已取消/stale结果只清理candidate且不发布tab。publication 成功就是外部提交点，内部 commit 必须在调用 publication 前准备为不可失败。成功后若用户反悔，只能走正常 Close，不做隐式删除或“撤销创建”。

### 6.3 Open Project / Open Recent

1. inspect existing regular file。identity 命中 published tab 时，不读文件、不建 candidate，原子切换 current 并返回 existing `tab_id`。
2. 未命中时 reserve location/object keys，再加载与验证完整 Project candidate；不访问无关离线媒体来决定 Project 是否可打开。
3. staged 创建 Project Session/history/Runtime；load/prepare 期间不出现 tab。
4. commit 前复检 path/volume/object identity，防止 load 与 publish 之间被替换。
5. 一个 Workspace commit 注册路径、追加并选中新 tab；失败/取消释放 reservation 和 staged owners。

Open Recent 只是带 recent-entry correlation 的 Open 请求，不拥有另一套路径规则。recent entry stale、目标不存在或 identity 不可用时返回 Open 的结构化错误，并允许上层按 Recovery/Recent 产品政策更新列表；不得生成空 tab。

### 6.4 Save

Save 是显式 `tab_id/session_id` 的 per-tab Project Session mutation：

1. Workspace 验证 tab 的 registry claim 仍匹配目标 volume/location，并给该 tab 的现有 location 建立同 owner publication lease；它不占用第二个工程 identity。
2. Project Session fresh 观察完整 Project snapshot，冻结 baseline/session/operation/path 与 replace intent，进入该 tab 的 `SAVING`；只阻止该 tab 的持久 mutation。
3. B 标签仍可 edit/New/Open/save/close；current switch 也不改变 Save origin。
4. verified publication 与 receipt 全部成功后才推进该 session baseline/dirty；失败保持 Project、history、baseline、path 和目标文件的既有可靠状态。
5. 成功只推进相关 tab/session 与必要的 workspace observation；不改变 `tab_id/session_id/runtime_id`。

### 6.5 Save As

Save As 是 Workspace reservation 与 per-tab publication 的组合事务：

1. 请求必须显式携带 origin `tab_id/session_id` 与 target；current 只在最初命令触发时解析一次。
2. inspect/reserve target；命中另一 tab 的 location 或 object key 时在任何 I/O 前拒绝。未被Workspace占用但磁盘上已存在的普通文件仍须经过显式 `replace_existing` 决定，reservation本身不授予覆盖权限。
3. 命中本 tab 当前 identity 时按普通 Save 处理，不建立第二 registry entry。
4. Project Session 冻结 snapshot/baseline/session/operation/target，进入 `SAVING` 并执行 verified publication。
5. receipt 与 target identity 复核成功后，一个准备好的 commit 同时完成：registry 从旧 identity 切换到新 identity、session path/source/schema/baseline 更新、dirty 清除、reservation 转为 published claim。
6. Save As 不更换 `tab_id/session_id/runtime_id`，也不因仅改变保存位置推进 Core `project_revision`；它推进 session/tab/workspace 相关 revision。
7. cancellation/storage failure/stale 在 publication 前释放 reservation，保留旧 path/baseline/dirty/history。publication 后的内部 invariant failure 按第5.6节隔离，不虚构磁盘回滚。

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

1. 冻结所有 tab 的 fresh dirty、path、task 和错误摘要，按 tab identity 展示，而不是按 current tab 推断。
2. 收集每个 dirty tab 的 Save/Discard/Cancel 与每个 active task 的 Wait/Cancel/Return 决定；Discard必须关联后续Recovery Contract提供的恢复副本处置结果，本批不定义其enum或存储。任何整体Cancel在执行Save、cancel或teardown前返回`ACTIVE`。
3. 完整计划确认后可以逐 tab 执行 Save，但所有 tab 继续存在。一个 Save 失败时保持 `EXIT_PREPARING`：已成功 Save 的 tab 保持 clean，失败 tab 保持 dirty/error，未处理 tab 不变；用户可重试、调整或整体返回 Workspace。
4. 选择 Wait 的任务可以在 `EXIT_PREPARING` 非阻塞等待；期间整体返回仍可用，任务继续归 origin。

进入 `EXITING` 是不可回退 commit：

- 所有必需 Save 已成功；
- 所有 Wait 任务已 terminal；
- 对仍 active 且用户明确选择 Cancel 的任务，用户已确认从此不能整体返回；
- Workspace先为每个仍active且必须结束的child/task冻结exact retired-generation terminal capability，再一次性推进相关runtime generation并关闭所有tab的普通接受域；之后才发送协作cancel和开始child teardown。

`EXITING` 中任一 cancel/close 失败不能复活编辑能力或只关闭部分窗口；Workspace 保留全部 tab identity 和 progress/error projection，重试剩余步骤。只有全部 child terminal、registry/reservation安全释放并且 Workspace 状态提交为 `CLOSED` 后，Router 才产生一次 terminal window-close effect。所有 child terminal 前 QMainWindow 必须拒绝 terminal close。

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
| Workspace `EXIT_PREPARING` | Exit decisions、已确认Save、task Wait、read-only状态/切换、整体返回Workspace | New/Open/Reorder、新持久edit、普通Close和第二个Exit transaction |
| Workspace `EXITING` | exact cancel/terminal/teardown retry与状态/诊断 | 整体返回、普通application/tab/focus命令、创建新owner |
| Workspace `CLOSED` | 只读terminal observation | 所有mutation与新continuation |

若A在进入Exit聚合时已经Saving，Exit将其作为origin-bound active operation等待terminal或允许整体返回；不得取消/接管该Save，也不得用未完成的旧baseline计算最终dirty决定。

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
| `command_revision` | 每标签 Project command boundary；另有 Workspace command projection | enabled/reason/checked/target语义变化 | 无关 progress、无关标签变化 |
| `runtime_revision` | Project Runtime | selection/playhead/restore/task/error语义变化 | 等价 callback |
| `runtime_generation` | Project Runtime acceptance owner | 接受域替换/关闭、异步子资源重新世代化 | 普通 tab switch、View 重建 |

当前 `DocumentState.state_revision/project_revision` 与 `CommandStateSnapshot.command_revision` 的已验证语义可以作为 per-tab `session_revision/project_revision/command_revision` 迁移证据；不能把单工程 revision 直接提升为全 Workspace revision。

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
PUBLICATION_COMMIT_IMPOSSIBLE = "workspace_publication_commit_impossible"
TERMINAL_OWNER_REBOUND = "workspace_terminal_owner_rebound"
RETIREMENT_LEDGER_CONTRADICTION = "workspace_retirement_ledger_contradiction"
```

不可能的 owner identity、publication 后 registry commit 失败、slot 与 coordinator job 矛盾、已 terminal child 被重新绑定等属于 `WorkspaceInvariantError`，不是“重试一下”的普通用户错误。处理固定为：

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

## 12. 目标 API 候选与可见性

本节把计划名称按可见性分为三类。只有12.1节名称才是未来package-public候选；12.2节只允许留在owner module内部或作为定向测试 seam，12.3节只是架构角色。任何名称都仍处于提议状态，本批不把它加入`movix.app.__init__`、`__all__`、Package API Map或当前公开数量。

### 12.1 Package-public 候选

`movix.app.workspace` 的未来package-public候选为：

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

`movix.app.workspace_commands` 的未来package-public候选为：

```text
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

请求 DTO 必须 immutable/frozen/slotted，显式携带所操作的target identity与expected revision，不接受`current=True`一类推迟到owner mutation时才解析的动态target。仅初始`CURRENT_TAB`/`FOCUS_LOCAL`命令允许省略explicit target，由Router在触发时fresh解析一次并立即固化。New的Sequence/Program初始设置字段故意不在本批锁定：目标请求只承接后续Sequence/Program Contract提供的已验证creation input，不得先发明字段或用`object`绕过类型边界。`Workspace`提供fresh `observe()`及New/Open/Recent/Save/Save As/Switch/Reorder/Close/Exit窄入口；它不是通用object registry。

`ExitTabDecision`固定区分`SAVE = "save"`与`DISCARD = "discard"`；整体Cancel属于Exit transaction结果，不伪装为某个tab decision。`CloseTaskAction`固定区分`WAIT = "wait"`、`CANCEL = "cancel"`与`RETURN_TO_EDITING = "return_to_editing"`。二者都必须绑定exact tab/task observation，不能应用到调用时的新current。

`WorkspaceCommandInvocation`至少含invocation id、`CommandId`、optional explicit target、expected Workspace/target command revisions与closed payload，**没有scope或long-task policy字段**。`WorkspaceCommandScope`只作为registry-derived observation/origin字段公开；调用方不能构造它来改变路由。`WorkspaceCommandResult`继续使用当前`CommandResultStatus`的typed状态语义，并至少含command id、immutable origin、fresh Workspace/target correlation，以及互斥的dialog、effect、continuation、operation error、command rejection、continuation rejection或领域owner error；result executor不得再次解析current。`WorkspaceCommandTarget`与`WorkspaceCommandOrigin`字段分别按第8.2节和第9.1节固定。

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

`ProjectSession`、`ProjectRuntime`、`ProjectTab`等在本文首先是owner角色；实现可以包装、拆分、替换或使用更明确的私有名称。不得仅因架构图出现了角色就把它加入package公共面。

### 12.4 最小领域接口边界，不越界后续领域

后续 Sequence/Program、Monitoring、AI 与 Media runtime 只需向 Workspace 的内部port提供：

- immutable owner identity/revision/terminal observation；
- close acceptance、cooperative cancel、continue remaining teardown 的窄生命周期能力；
- Project command target 所需的 per-tab state projection；
- Preview foreground lease 的 pause/stable/release/acquire 结果；
- Export job active/terminal identity。

现有`CommandResult`的typed status/dialog/effect/owner error语义与`ProjectCommandPort`相关测试向量应尽量复用，但target/origin字段的破坏性变化必须用目标DTO和兼容adapter表达，不能静默重解释旧同名字段。本文不定义后续领域的transport、节目字段、renderer、候选结构或Project JSON；后续Contract应消费本节identity/revision/origin，不另建current-tab truth。

## 13. 当前公共 API 版本化迁移表

本节术语是最终目标结论，不是本批删除授权：

- **保留**：同名公共API继续存在，允许增加向后兼容的Workspace/per-tab组合语义。
- **降为per-tab**：同名公共API只服务explicit target的inner boundary；application-global职责移走，但名称可由adapter或新实现继续提供。
- **转移/替代后删除**：先公开目标API并迁移真实composition和调用方，再在单独的破坏性Contract批次删除旧名称；不得只改`__all__`。
- **兼容保留**：目标架构不依赖该类identity，但首个迁移版本保留同名facade；以后若删除仍需单独授权。

### 13.1 Document lifecycle 16 项

| 当前公开名称 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `DocumentSession` | **替代后删除；单工程语义迁入per-tab owner** | 不再是 application singleton、New/Open/Exit owner或应用 terminal；可先用compatibility facade，保留 atomic save、完整dirty、stale、失败回滚测试向量 |
| `DocumentState` | **替代** | 分解为 `ProjectTabState` + Project Session snapshot；不得继续混合应用无文档/终态与单工程状态 |
| `DocumentStatus` | **替代** | application `NO_DOCUMENT/CLOSED` 转 Workspace；per-tab 使用目标 tab/session 状态，旧 enum 不静默加新含义 |
| `DocumentSourceKind` | **降为per-tab，保留名称** | 作为 Project Session source kind，不再暗示application-level document |
| `DocumentError` | **替代/分层** | Project Session error、Workspace operation error、command/continuation rejection与invariant diagnostic分开；保留字段映射和cause/details证据 |
| `DocumentErrorDetails` | **替代后删除** | frozen details语义进入owner-specific error DTO，不成为全局错误杂物类型 |
| `DocumentSessionError` | **降为 per-tab compatibility** | storage/session失败继续精确异常链；Workspace不得借它表达path registry/Exit/slot错误 |
| `DocumentSessionErrorCode` | **降为 per-tab compatibility** | 现有code值在兼容期不重解释；新增Workspace code使用独立enum |
| `NewProjectRequest` | **转移/替代** | 目标为 Workspace New request；删除`discard_dirty`/document-switch含义，旧请求在兼容层退役 |
| `OpenProjectRequest` | **转移/替代** | 目标为 Workspace Open request；不再替换当前工程，同路径返回existing tab |
| `SaveAsProjectRequest` | **拆分/替代** | Workspace target reservation + origin Project Session publication；保留explicit replace与publication原子性 |
| `CloseProjectRequest` | **转移/替代** | 目标为显式`tab_id`的 Close request；不再等同关闭唯一document |
| `ExitApplicationRequest` | **转移/替代** | 由 Workspace aggregate Exit request取代；不再委托单个Project Session |
| `ExitExportAction` | **替代** | 进入按origin task的 `CloseTaskAction`/Exit decision；WAIT/CANCEL语义保留但不再假定唯一document |
| `DocumentExportLifecyclePort` | **降为per-tab，兼容保留** | 保留active/terminal/cancel/close及retry语义；不作为application-global child port |
| `DocumentPreviewLifecyclePort` | **降为per-tab，兼容保留** | 保留协作close/partial retry；前台lease另由Workspace协调 |

兼容期可以保留 facade，但 facade 必须明确只服务 legacy single-document entry，不得让新 Workspace 通过 facade 重建旧 application singleton。

### 13.2 Command state 10 项

| 当前公开名称 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `CommandId` | **保留并版本化语义迁移** | 稳定command identity尽量保留；`document.close`解释为当前标签Close，`application.exit`保持全局；不按字符串猜scope |
| `CommandReasonCode` | **兼容保留，后继扩展** | 现有值不重解释；Workspace/path/slot/target原因进入目标版本 |
| `FocusScope` | **保留为 per-tab focus observation** | 不能作为Workspace truth，需与tab/focus epoch相关 |
| `SelectionSummary` | **降为 per-tab runtime projection** | 继续是不可变观察，必须绑定target，不得跨tab复用 |
| `CommandInteractionContext` | **替代/扩展** | 目标版本增加tab/runtime/focus origin；旧shape不能表达多标签 |
| `PreviewCommandObservation` | **降为 per-tab** | 继续由origin Preview投影，不复制到Workspace全局状态 |
| `ExportCommandObservation` | **降为 per-tab并组合全局slot观察** | coordinator state仍per-tab；outer command state额外读取slot，不把slot写回coordinator |
| `CommandState` | **保留值语义、按scope分层** | enabled/visible/checked/reason继续typed；状态必须说明Workspace或target tab owner |
| `CommandStateSnapshot` | **降为per-tab，保留名称** | 新增Workspace command snapshot；旧snapshot只表达explicit target，不再代表整个应用 |
| `CommandStateCoordinator` | **降为per-tab，兼容保留** | per-tab coordinator保留投影语义，新增Workspace-level projection；一个实例统治应用的边界退役 |

### 13.3 Command Router 23 项

| 当前公开名称 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `CommandResultStatus` | **保留typed status语义** | 目标result可复用状态思想；stale/owner error不丢，字段升级需新版本 |
| `CommandDialogKind` | **保留/扩展** | dialog kind继续typed，必须由origin-bound request承载 |
| `CommandShellEffectKind` | **保留/扩展** | effect明确application或tab target；window close只在Workspace CLOSED产生 |
| `DocumentDirtyAction` | **保留选择语义** | 作为每tab Save/Discard决策，不再暗示唯一document |
| `CommandContinuationKind` | **替代/版本化** | `DOCUMENT_SWITCH`目标语义删除；`CLOSE_PROJECT`降为显式tab close purpose，`EXIT_APPLICATION`转为Workspace aggregate purpose；旧enum值不重用，New/Open/Close/Exit均使用origin-bound Workspace operation |
| `NewProjectCommandPayload` | **转移/替代** | 进入application-global Workspace New；移除替换当前document的dirty字段 |
| `OpenProjectCommandPayload` | **转移/替代** | 进入application-global Workspace Open/Recent；同路径聚焦 |
| `SaveAsCommandPayload` | **替代** | 增加exact origin target并组合reservation；旧单session revision不足 |
| `CloseProjectCommandPayload` | **替代** | 显式tab origin/decision；不再依赖调用时current重找 |
| `ExitApplicationCommandPayload` | **替代** | 聚合多tab decisions/tasks；旧单document shape只兼容历史入口 |
| `ExportStartCommandPayload` | **保留per-tab语义并外加slot acquire** | request/target仍origin coordinator拥有，outer router先拿global lease |
| `CommandDialogCancelledPayload` | **保留语义** | cancellation必须携带origin dialog correlation |
| `CommandPayload` | **替代为新closed union** | 不把legacy与vNext shape混在同一隐式开放union |
| `CommandInvocation` | **降为per-tab，兼容保留** | outer目标使用Workspace invocation + exact target/origin；inner仍可消费当前session/command revision shape |
| `CommandOwnerError` | **降为per-tab，兼容保留** | 当前固定owner集合只服务inner；Workspace/tab/runtime/global错误由outer typed error承接，不自由扩张旧集合 |
| `CommandDialogRequest` | **降为per-tab，兼容保留** | outer wrapper增加immutable origin与dialog identity；current变化不重定向 |
| `CommandShellEffect` | **降为per-tab，兼容保留** | outer effect携带application/tab target；effect executor不得重新解析current，inner terminal-close effect不进入新composition |
| `CommandContinuation` | **降为per-tab，兼容保留** | outer continuation增加workspace/tab/session/runtime/generation origin；purpose-bound、不复用测试向量保留 |
| `CommandExportPort` | **降为 per-tab inner port** | job truth不进入outer router；outer只处理slot admission |
| `CommandRouteContext` | **降为 per-tab context** | 不再代表整个application；同一tab owner校验思想保留 |
| `CommandRouterContextProvider` | **降为per-tab，兼容保留** | current-only application provider边界删除；Workspace显式索引稳定runtime，不做service locator |
| `CommandRouter` | **降为per-tab，兼容保留** | API adapter可继续提供inner router且implementation class可替换；application层由`WorkspaceCommandRouter`承担，fresh/typed/stale证据保留 |
| `CommandResult` | **降为per-tab，兼容保留** | typed dialog/effect/continuation/error语义保留；outer result额外携带origin与Workspace/target correlation |

迁移顺序必须先提供目标 API 与兼容 adapter、再迁移真实 composition/调用方、最后在独立破坏性 Contract 批次删除旧名称。Architecture 不能直接作为删除依据；每个旧名称都需要导入面、API Map、文档和契约测试同步变更。

## 14. 未来纯 Python 契约测试矩阵

本批不写测试；后续获授权实现至少覆盖：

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
14. Save/Save As publication failure保留Project、完整dirty、baseline、history、path和可靠目标文件状态。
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
25. current在dialog/continuation期间改变，结果仍回origin；origin关闭后结果无副作用。
26. unknown、consumed、cross-tab、cross-purpose、cross-command、wrong payload token不调用owner、不消费live合法token。
27. A关闭后迟到Preview/AI/media/Export callback不污染B、不复活A。
28. 调用方不能提交scope；menu/toolbar/Panel对同一`CommandId`均由唯一registry definition得到相同scope，registry缺项、重复项或非法definition触发invariant而不是猜测。
29. current-tab command在触发瞬间fresh解析一次；application Exit不属于任何单tab，多余tab target不能改变derived scope。
30. focus-local命令校验tab/focus epoch/selection；文本输入、IME、modal或后台tab不会误收Timeline命令。
31. 同时要求target persistent mutation与global Export slot等多个gate的命令执行AND门禁；任一gate失败即typed rejection，policy不改变command target或task owner。
32. Exit整体Cancel在任何teardown/cancel前返回ACTIVE；所有tab与owner仍存在。
33. Exit中一个Save失败时所有tab仍存在，成功Save的tab保持clean，失败tab可重试。
34. Exit WAIT期间仍可整体返回；选择Cancel并确认进入EXITING后不可回退。
35. 所有child terminal前Workspace不CLOSED，Router不产生terminal window-close effect。
36. workspace/tab/session/project/command/runtime revisions只由各自语义变化推进；B变化不stale A continuation。
37. 第11.6节全部原候选code逐项落在operation error、command/continuation rejection或invariant之一；operation error可由对应owner观察，rejection不写owner error，invariant进入diagnostic/quarantine，未知异常不被吞掉。
38. 本迁移表每个旧公开名称都有导入兼容或明确破坏性删除测试；12.2/12.3节名称不会误入package根公共面或API Map。
39. `movix.core`、`movix.compiler`不新增Workspace/Qt依赖；`movix.app.workspace*`不导入PySide6。

应直接复用现有测试向量的行为族包括：publication前完整准备、verified atomic publication、receipt/target/hash相关性、完整snapshot dirty、Save失败不推进baseline、history事务原子性、fresh A/B/C、token purpose/identity/不复用、无效token无副作用、late Export event丢弃、cooperative cancel、partial close只重试剩余步骤。可以重写fixture与owner，不要求保留原测试绑定的类。

## 15. 未来真实 Qt Smoke 矩阵

本批不运行 UI smoke。首次真实 Workspace composition 接线后至少人工验证：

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

## 16. 与当前代码 / Contract 的有意差距

| 目标契约 | 当前实际行为 | 迁移阶段前的解释 |
| --- | --- | --- |
| Workspace持有多个tab/current/registry | 一个`DocumentSession`持有一个active Project | 当前API继续有效，但不是目标产品上限 |
| New/Open新增tab或聚焦existing | 当前会关闭旧child并替换session | legacy document-switch仅作为测试语义来源 |
| 每tab稳定runtime | `_CommandContextProvider`在新READY session清除旧bundle | current-only bundle将被替代，不继续投资其application边界 |
| outer Workspace Router + per-tab boundary | 一个`CommandRouter`和一个`CommandStateCoordinator`代表应用/工程 | 目标API尚未公开，当前105项导入面不变 |
| origin-bound多tabcontinuation | 当前registry只相关一个session和三种document purpose | token不复用/purpose/stale语义保留，target模型升级 |
| 多origin continuation驱动 | 当前私有Qt driver只允许一个active document token | driver可以替换为按origin驱动的窄调度；timer不是owner，旧single-token对象图不进入目标公共API |
| Workspace聚合Exit | `DocumentSession.exit_application()`提交唯一`CLOSED` | 当前single-document window close只属legacy入口 |
| global Export slot + origin coordinator | 每个`ExportCoordinator`只保证自身single job，DocumentSession active export gate阻止切换/close | coordinator job语义保留；外层slot尚不存在 |
| path双键registry/reservation | 当前只比较normalized active path且看不到其他tab | storage publication语义保留；跨tabidentity尚不存在 |
| View可重建 | 当前ProductShell注入一组共享Preview/Timeline/Export Widget | QMainWindow壳/close seam可复用，固定editor对象图替代 |

这些差距是显式迁移工作，不是当前 Contract 缺陷修复授权。本Contract已经接受，也不能在未提供兼容路径时删除当前公共 API。

## 17. 未决实现风险与后继边界

本 Contract 不留下产品选择题，但实现仍有以下需验证风险：

- 各目标平台能否为支持的local/network/removable volume提供同一observation/revalidation窗口内可关联的directory/file identity；底层ID可能改变或复用，实现不能承诺跨时间稳定。无法fresh复核或无法界定窗口的volume必须明确不支持可写Workspace，不能降级正确性。
- atomic publication后file object identity更新与registry commit必须在平台adapter、storage receipt和Workspace之间形成可证明的handoff；实现前需要覆盖replace、ID复用、remount和失败注入。
- runtime retirement ledger必须证明“exact operation owner冻结capability、推进generation、原coordinator terminal、slot/lifecycle release、标记consumed”的次序和最多一次语义；跨线程实现尤其需要避免operation owner被重绑、coordinator已terminal但slot永久占用，或重复terminal双重release。
- `CommandId` registry必须覆盖全部可触发命令且definition唯一；组合gate新增或版本迁移遗漏属于composition invariant，不能退回调用方自选scope/policy。
- 多tab Exit的UI交互必须清楚表达“仍可整体返回”的`EXIT_PREPARING`与“已不可回退”的`EXITING`，否则用户可能误解task cancel。
- partial teardown、slot conservative hold和invariant diagnostic需要Recovery/Diagnostics后继集成，但不能先发明Recovery格式。
- 未来Project级统一history可以替换`TimelineEditSession`，但必须先迁移单工程线性history测试向量；本契约不定义其数据结构。
- Monitoring后继Contract必须消费foreground lease和origin identity，不得重新建立current-preview truth。

本Contract已于2026-07-27经战略总对话复审接受，但仍不授权Workspace实现。下一战略门是 **Sequence / Program Architecture**；进入该批次仍需独立任务授权，并且必须复用本文的tab/session/runtime identity、revision、origin和teardown边界。Monitoring后继仍须消费foreground lease与origin identity，其具体批次在Sequence / Program Architecture之后由战略总对话决定。
