# Movix Project-level Unified History v0.1 Contract

## 1. 状态、owner 与授权边界

- 契约版本：`movix.project_unified_history.v0.1`。
- 状态：**Accepted；2026-07-27经战略总对话审核接受。**
- 日期：2026-07-27。
- 实施状态：**H1–H3私有实现均已通过战略审核；AUTH-H3-001范围内的私有per-tab Project Session test seam最终由REVIEW-H3-002于2026-07-28接受。** H3接受范围包括私有per-tab owner、单一原子published editing state、H2的`prepare_project_execute/undo/redo`组合、preliminary exact guard、锁外candidate隔离与immutable snapshot、锁内重复final guard/single-use消费/state引用替换、post-commit best-effort observer、完整snapshot/baseline/dirty、纯内存Save/Reopen模拟，以及alias与多session隔离。REVIEW-H3-001是修复前的`Changes Required`裁决，最终接受裁决是REVIEW-H3-002。H3不进入包级公共API，不接真实storage、JSON、DocumentSession、TimelineEditSession、Workspace、Qt或产品路径。2026-07-28的`DEC-PROJECT-EDIT-001`已撤回未提交的`AUTH-H4-001` compatibility adapter路线，改为原生Project编辑API与真实调用方直接迁移；该修订不撤销H1–H3。
- 领域owner：`movix.editing`拥有平台无关Project mutation transaction、回放与单一线性history语义，只依赖`movix.core`和标准库。
- 实例生命周期owner：每标签Project Session拥有history实例、完整saved baseline、dirty、Project revision、Save/Reopen与session stale接受域。
- Model交接：[Sequence / Program Model v0.1](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)拥有Project/Sequence/ProgramSettings/graph领域值、合法性与候选替换；本文不重复定义模型字段或graph ownership。
- 已接受上位决定：[Timeline / Editing §10](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Media §6.5](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、[Sequence / Program Architecture §7](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)、[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)与[Workspace Lifecycle / Command Delegation](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。

本文固定子批次1的Project级事务、execute/undo/redo、composite、branch、no-op、失败、取消、stale、冲突、dirty、revision、Save/Reopen与迁移边界。Media mutation和未来AI Accept必须能消费该边界，但本批不虚构其模型、入口或实现已经完成。

本文出现的候选类型、字段、方法和错误值均不是当前API。只有后续实现、公共导出与契约测试完成后，才允许更新Package API Map和公开数量。

## 2. 目标、非目标与核心不变量

### 2.1 目标

1. 每标签Project Session恰有一条焦点无关的Project线性history。
2. Timeline、ProgramSettings、Media与未来accepted AI mutation按成功提交顺序进入同一序列。
3. 一次用户可理解的复合操作只形成一个history entry。
4. execute、undo、redo任一成功且真正改变Project时恰好推进一次Project revision。
5. no-op、失败、取消、stale和冲突不改变published editing state、Project、history、cursor、redo branch、dirty或Project revision；外层错误/operation观察及其revision遵守对应owner Contract。
6. dirty始终由完整规范Project与最近成功saved baseline决定，不退化为cursor比较。
7. Save不截断history；Reopen建立空history和新的clean baseline。
8. history entry只含平台无关领域数据，不持有Qt、PyAV、Widget、worker、文件句柄或媒体帧。
9. “接受当前媒体”的Undo/Redo只恢复history记录的exact expected baseline，不重新观察或接受磁盘内容。
10. 每个per-tab Project Session只有一个原子替换的published editing state；`movix.editing`不得提前修改其中的Project或history。

### 2.2 非目标

- 设计Media expected baseline字段、Project JSON schema或迁移算法。
- 设计AI candidate/diff/provider/网络/授权或产品入口。
- 实现Workspace、多标签composition、Qt command surface、history panel或UI。
- Program Semantic Evaluation、Consumer Preflight、Monitoring、ExportPlan vNext。
- 持久化history、跨重启恢复cursor、跨标签共享history或多Project原子事务。
- 为未来专业领域预建开放command registry、万能delta或序列化脚本语言。

### 2.3 不变量

- history属于一个exact Project Session；不同标签、session或Project即使实体ID相同也不能共享entries或cursor。
- current Project、history entries/cursor、Project revision、current semantic snapshot、saved baseline与dirty只能从同一个published editing state观察，不能由两个可变owner分别发布。
- AI没有私有Timeline、ProgramSettings或独立history。候选未接受前不进入Project/history；成功Accept与手动mutation使用相同commit语义。
- history不是Project内容，不进入Project JSON、Project snapshot或saved baseline。
- Project revision属于Project Session，在该session内单调递增；Sequence、ProgramSettings不建立独立revision。
- 所有持久mutation必须通过统一边界；任何直接绕过都会使history conflict或被composition/invariant测试捕获，不能被当作支持的第二入口。
- undo/redo是新一次Project commit，不是把revision倒回历史值。
- selection、playhead、scroll、zoom、focus、transport、cache与任务状态不是history内容；失败时它们按调用方产品契约保持，history层至少保证不主动修改。

## 3. Owner、依赖与交接

| 职责 | 唯一owner | 本契约边界 |
| --- | --- | --- |
| Project/Sequence/graph/ProgramSettings值与合法性 | `movix.core` | History只请求构造并验证candidate，不重写模型规则 |
| transaction/entry值、cursor/branch语义、candidate回放算法 | `movix.editing` | 平台无关、无I/O、无Qt/PyAV；只准备下一完整状态，不拥有published实例 |
| 单一published editing state及其原子commit | per-tab Project Session | 关联current Project、history/cursor、Project revision、current snapshot、saved baseline与dirty |
| history实例生命周期、session identity、Project revision | per-tab Project Session | 每标签独立；`movix.editing`不保存第二份可变Project/history |
| Project Session error/operation/status、command error/result observation | 已接受app/Workspace/command Contract规定的相应owner | 可以如实发布失败，但不是Project/history mutation |
| `session_revision`、`tab_revision`、`workspace_revision` | 已接受Workspace Lifecycle Contract规定的相应Project Session/tab/Workspace owner | 本文只声明Project/history、Save与失败观察的交接，不重新取得owner，也不要求真实错误观察保持revision不变 |
| Save/Save As publication | Project Session + storage边界 | 成功才推进baseline；不写history |
| Workspace target解析和command origin | `movix.app.workspace*`目标owner | 解析一次exact tab/session后委托，不拥有history |
| Timeline领域primitive | Core `TimelineEditor` | 只在transaction candidate内使用，不能旁路commit |
| Media/AI候选准备 | 对应未来领域owner | 只交付pure、closed、exact before/after变化；本批不实现 |

Project Session必须在调用`movix.editing`前完成session lifecycle mutation guard，并提供exact published editing state、Project/Sequence/graph identity与expected revision。`movix.editing`负责验证事务参与状态，并在未发布状态中纯构造candidate Project、下一history状态、完整规范snapshot与dirty结果。Project Session在最终guard仍成立后，以一次不可失败的内存commit原子替换整个published editing state；commit区间不得执行回调、I/O、媒体观察或其他可失败工作。准备失败或最终guard失效时不得发布其中任何Project/history部分；相应外层owner仍可在此后独立发布结构化失败观察。

### 3.1 唯一published editing state

每个per-tab Project Session恰有一个可原子替换的published editing state。它至少关联：

```text
opaque state identity / generation
current Project
history entries + cursor
Project revision
current complete semantic snapshot
saved baseline
dirty
```

该边界可以嵌入已接受Workspace Contract定义的更大Project Session状态，以便path、source、operation和session/tab revision在Save等事务中协同发布；但不能拆成可独立变化的“Project owner”和“history owner”。所有观察必须来自同一次published state读取，不能先读Project、后从另一可变对象读取cursor或dirty。

每次成功原子替换都产生fresh state identity，包括execute/undo/redo以及只更新baseline/dirty/session projection的Save/Save As。no-op、失败、取消、stale与冲突不更换identity。因此，Save后即使Project revision未变，Save前准备的Project mutation也会因base state identity失效而不能提交。

`movix.editing`只接收不可变base observation并返回完整的下一状态描述或`PreparedProjectCommit`。它不得在prepare期间修改published Project、entries、cursor或baseline，也不得缓存一份以后可独立推进的Project/history。Project Session是唯一commit owner。

## 4. History表示策略比较与选择

| 策略 | 内存/性能 | 跨领域扩展 | 失败原子性与冲突 | JSON Migration影响 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 每entry完整Project快照 | 成本随Project规模×entry数增长；Asset/metadata/graph大量重复 | 最容易覆盖新领域 | restore简单，但会频繁替换整个Project；难表达精确参与对象冲突和稳定外部引用 | 容易偷用当前JSON bytes，无法覆盖尚未进入v0.2 JSON的ProgramSettings | 不选作默认；只用于测试oracle/小型诊断 |
| inverse command journal | 常见编辑内存最小 | 每个新领域都需正确inverse；composite回滚链持续增长 | 当前Timeline向量成熟，但跨Asset/settings/AI任一中途失败容易形成补偿风险 | 与JSON弱耦合 | 不选作统一表示；既有command向量仅在可直接迁入新模型时作为语义证据 |
| 受控领域before/after snapshot或delta | 只保存参与对象；比全Project小，比纯inverse略大 | closed change family可逐领域增加，不共享实现细节 | before/after可精确conflict；在完整candidate上一次校验/commit | 不依赖JSON字段；后继迁移只需提供完整Model snapshot | **选择** |

### 4.1 选择结果

统一history entry保存一组**受控、不可变、平台无关的领域before/after变化**。每个变化包含exact target identity和完整参与状态，不保存可执行closure、任意回调、Qt signal、文件I/O动作或“调用某service”的脚本。

首批获授权实现时只需要两类closed change：

- Timeline graph change：复用现有Clip、link、Track identity与snapshot语义，并通过Core candidate API回放。
- ProgramSettings change：保存同一Sequence的exact before/after ProgramSettings。

Media change与AI Accept只定义接入义务，不在本批创建虚假DTO或空实现。后继领域Contract必须增加明确closed change类型及其合法性测试，不能把任意mapping塞进通用delta。

### 4.2 内存与性能政策

- entry不复制未参与的Asset、Timeline、Track或Clip，也不保存整个Project JSON。
- composite中同一target的连续变化在提交前规范为一个before/after对；禁止为drag中间反馈创建大量patch。
- 完整candidate Project用于单次execute/undo/redo的准备和验证，可以短暂占用内存，但不作为每entry常驻表示。
- 首批以正确性与失败原子性为准；只有性能证据证明必要时才引入结构共享、copy-on-write或压缩。优化前后必须产生相同完整规范Project和错误结果。

## 5. 目标事务与entry模型

### 5.1 target correlation

每次execute至少绑定：

```text
session_id
project_id
sequence_id
graph_id（含graph change时）
expected_project_revision
transaction_id
用户可区分name
immutable impact summary
origin classification
closed ordered changes
```

`origin`只用于摘要/审计分类，例如manual、media、accepted AI；它不改变commit、undo、redo、dirty或错误语义。

### 5.2 entry

一次成功、非no-op transaction形成一个entry。entry至少保存：

```text
entry_id
transaction_id
name + impact summary
origin
exact project / sequence / graph correlation
normalized tuple[ProjectChange, ...]
committed_from_revision
committed_to_revision
```

revision字段是历史相关性证据，不是undo时要恢复的revision值。undo/redo后Project revision继续向前推进。

### 5.3 候选API可见性

未来package-public候选，不是当前实现：

```text
ProjectEditSession
ProjectEditResult
ProjectEditStatus
ProjectEditingError
ProjectEditingErrorCode
ProjectHistoryState
ProjectHistoryEntry
ProjectMutationOrigin
```

owner-internal/test seam候选，不进入package根/API Map：

```text
ProjectMutationTransaction
ProjectChange
TimelineGraphChange
ProgramSettingsChange
CompositeProjectChangeBuilder
ProjectSemanticSnapshot
PreparedProjectCommit
prepare_project_candidate
```

仅架构角色、不承诺同名类型：per-tab published editing state owner、Media mutation adapter、AI Accept adapter、accepted Workspace session/tab revision handoff、完整规范Project snapshot provider。

候选`ProjectEditSession`只能是绑定per-tab Project Session唯一published state与commit port的平台无关能力façade，不是第二个state container。它不得另存或独立推进Project、entries、cursor、baseline、dirty或Project revision；`ProjectHistoryState`也只能是同一次published state读取产生的不可变observation。首批不冻结公开方法的最终Python签名。至少需要`execute(transaction)`、`undo()`、`redo()`和只读history observation，但public DTO是否直接暴露change细节要等实现与未来P1历史面板需求共同审核。

owner-internal `PreparedProjectCommit`至少绑定exact `session_id`、opaque base state identity、base Project identity、expected Project revision、单次prepare identity与完整next published editing state。它只能提交一次：跨session、base state已替换、revision stale或成功后的重复应用都必须被最终guard拒绝且无副作用。该类型不包含commit callback、observer、I/O动作或“应用时重新计算”的closure。

## 6. execute状态机

### 6.1 顺序

```text
Project Session捕获exact published editing state + lifecycle guard
        ↓
校验exact session/base state/project/sequence/graph + expected revision
        ↓
校验transaction shape、参与对象before状态与composite闭包
        ↓
在未发布candidate Project上应用全部after变化
        ↓
Model完整验证 + 完整规范Project语义比较
        ↓
no-op：返回NO_OP，全部状态不变
        ↓
非no-op：纯构造包含完整next published editing state的PreparedProjectCommit
        ↓
最终session/base state/revision/single-use guard
        ↓
Session一次不可失败内存commit原子替换published editing state
        ↓
返回COMMITTED；随后才发送best-effort invalidation/observer通知
```

### 6.2 成功

- `COMMITTED`只用于Project真正改变且Project、entry、cursor、revision、snapshot与dirty已在同一次内存commit中全部同步发布的终态。
- 一次transaction无论含多少closed change都只形成一个entry、一次revision推进和一次dirty刷新。
- execute成功后旧redo branch才被截断；commit前不得预先删除branch。
- commit成功是领域事务的不可回退点。之后View刷新、observer回调或invalidation发送失败只能记录诊断并允许消费者重新observe；不得回滚已提交state，也不得把结果伪报为`REJECTED`/失败。通知实现不能在commit区间内运行。

### 6.3 no-op

- 候选完整规范Project与current Project等价时返回`NO_OP`。
- no-op不追加entry、不移动cursor、不截断redo、不推进revision、不改变dirty。
- drag提交回原位、重复设置相同Canvas、重复应用已存在的exact state均是no-op。
- no-op不是错误；调用方可以反馈“没有变化”，但不能报告已创建可撤销操作。

## 7. undo、redo与branch

### 7.1 undo

1. cursor为0时返回`nothing_to_undo`，无副作用。
2. exact校验base published state、cursor前一entry及当前参与状态必须等于entry的after状态。
3. 在未发布candidate中原子应用全部before变化并执行完整Model校验。
4. 纯构造包含candidate、cursor减1、Project revision加1和新snapshot/dirty的prepared commit；最终session/base state/revision/single-use guard通过后由Session一次发布。
5. entry列表和redo branch保留；undo不删除entry。

### 7.2 redo

1. cursor等于entry数时返回`nothing_to_redo`，无副作用。
2. exact base published state与当前参与状态必须等于entry的before状态。
3. 在未发布candidate中应用记录的exact after变化，不重新执行外部观察、模型请求、媒体probe、文件读取或随机ID生成。
4. 纯构造包含candidate、cursor加1、Project revision加1和新snapshot/dirty的prepared commit；最终session/base state/revision/single-use guard通过后由Session一次发布。

### 7.3 branch截断

- Undo后第一次成功、非no-op execute删除`entries[cursor:]`，然后追加新entry。
- no-op、失败、取消、stale或冲突都保留原redo branch。
- saved baseline不位于history结构内；即使对应内容在被截断branch中，只要current完整规范Project与最近成功保存快照相等，dirty仍为false。

## 8. composite transaction

一次用户可理解的复合操作必须在commit前完成全部依赖闭合：

- linked A/V move/trim/split/delete；
- Add/Insert/Overwrite创建的多Clip、link与必要Track变化；
- 一次ProgramSettings多字段提交；
- 一批确认Import；
- 每次Accept All或成功Partial Accept；
- 未来Replace/Stream重选需要的全部引用更新。

composite builder必须：

1. 拒绝空transaction或把空结果规范为no-op。
2. entry中的change tuple可以按exact domain target规范为稳定canonical表示，用于相等性、诊断与确定性观察；该排序**不是应用顺序**，不得被解释为按ID逐项修改Project。
3. 每个closed change family必须拥有自身的依赖闭包、before/after合法性与candidate应用语义。同一target多步变化要求`previous.after == next.before`，并可折叠为首before/末after。
4. 所有change都以同一个base Project进入一个未发布candidate；应用过程遵循family声明的领域依赖，而不是通用target排序。全部change应用完成后才对完整candidate执行统一Model/Core验证。
5. 跨领域依赖必须由一个明确composite coordinator或后继领域Contract闭合，例如Import后引用建立、Replace后的引用更新；不得依靠ID顺序、dict顺序或调用者UI顺序碰巧正确。本批不为这些后继领域虚构DTO。
6. 拒绝重复写、交叉不闭合依赖、缺少linked companion或不完整identity；不允许nested transaction自行commit，内层只能贡献change，外层唯一commit。
7. candidate构造或任一change失败时没有已发布副作用。不得发布部分candidate，也不得把任一中间应用或中间校验结果变成可观察Project/history状态。

## 9. 失败、取消、stale与冲突

### 9.1 共同失败原子性

execute/undo/redo任一步返回非成功结果时，必须区分以下两层状态。

**Project/history层必须与调用前相同：**

```text
published editing state identity
Project / Sequence / graph / ProgramSettings
history entries + cursor
redo branch
current semantic snapshot
saved baseline + dirty
Project revision
```

**外层观察允许按其owner Contract变化：**

```text
Project Session error / operation / status projection
command error / result observation
由上述真实观察变化触发的session / tab / workspace revision
```

`movix.editing`本身不得推进、保持一份或伪造任何Workspace revision，也不得借错误投影改写Project/history层。反过来，本契约不得要求外层owner为了满足Project失败原子性而隐藏真实错误或保持其revision不变。只有对应owner实际发布了可观察变化时才推进其revision；特别是application-global `workspace_revision`不因每次child失败必然推进。

selection、playhead和任务状态不由history写入；对应owner必须保持或按其独立取消/错误Contract处理。

prepare返回错误、最终guard拒绝、跨session应用、base state不匹配、revision stale和重复应用`PreparedProjectCommit`都遵守上述Project/history无副作用集合。commit成功后的observer/View通知失败不属于事务失败，按第6.2节处理。

### 9.2 stale

在读取参与对象或构造candidate前，任一exact session、base published state、Project、Sequence、graph identity或expected Project revision不匹配即返回stale。prepared commit在最终guard时发生同类不匹配也必须stale且不能发布。stale不能改投current tab、当前main Timeline、相同Project ID的新session或相似对象。

### 9.3 conflict

identity/revision门禁通过但参与对象的current状态不等于entry/transaction声明的before/after状态时返回`history_conflict`或`mutation_conflict`。这通常表示未统一的旁路mutation、调用方使用旧快照或内部不变量被破坏。无关对象变化若已通过合法统一事务发生，会有自己的entry和revision，因此不会被静默忽略为“仍可回放”。

### 9.4 领域失败

Core/Model拒绝、overlap、source bounds、rate alignment、graph owner、媒体引用或composite闭包失败保留其稳定领域code/details。History不得把全部失败折叠成`operation_failed`，也不得解析英文message。

### 9.5 取消

- 用户在提交前取消时，调用方不调用execute或提交显式cancelled结果；published editing state、Project/history/dirty和Project revision不变，外层cancel/result观察按其owner Contract发布。
- 异步prepare/apply在最终commit gate前再次检查cancel与exact correlation。
- 一旦一次原子commit已经成功，不能再报告“取消成功”并倒回；结果必须如实为committed。Close/Exit遇到AI applying时等待明确原子终态的Product规则保持。
- cancellation不是history entry，也不清理旧redo branch。

### 9.6 目标错误候选

以下是未来`ProjectEditingErrorCode`候选，不是当前enum：

```text
nothing_to_undo
nothing_to_redo
session_stale
project_stale
target_stale
mutation_conflict
history_conflict
invalid_transaction
transaction_failed
```

`CANCELLED`和`NO_OP`属于typed status，不伪装成错误。Core/Model code通过结构化cause/details保留。

## 10. Project revision、Workspace revision交接、dirty、Save与Reopen

### 10.1 revision

- 每个新Project Session的`project_revision`从0开始；`session_id + project_revision`共同形成相关性，不能跨session比较裸revision。
- 每次成功、非no-op execute/undo/redo改变Project并使`project_revision`恰好加1；同一次Project Session commit还必须发布新的current snapshot/dirty，并按已接受Workspace Contract推进该标签相关的session/tab observation revision。纯child Project mutation不因此推进application-global `workspace_revision`。
- Save/Save As只改变path/source/baseline/dirty/session projection，不改变持久Project内容，因此不推进`project_revision`；成功时必须按已接受Workspace Contract推进`session_revision`、`tab_revision`及由path registry、operation或其他Workspace-owned observation实际变化所要求的`workspace_revision`。
- 本History Contract不拥有、重新定义、独立存储或直接推进`session_revision`、`tab_revision`、`workspace_revision`；它只向相应owner交付“Project已提交”“baseline/session projection已提交”或“Project/history未提交并返回失败”的事实。各owner是否发布operation/error/result变化及其revision的exact推进，仍以已接受[Workspace Lifecycle / Command Delegation Contract](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)和对应command/error Contract为准。
- no-op、失败、取消、stale、冲突、selection、playback、cache和job event不推进Project revision。外层owner可以因真实operation/error/result observation变化推进自己的session/tab revision；只有Workspace-owned observation实际变化时才推进`workspace_revision`。History既不能伪造这种推进，也不能要求它一律不发生。
- 不建立Sequence revision、ProgramSettings revision或history revision来替代Project revision；history observation可以有自己的cursor/entry count，但不是Project freshness。

### 10.2 完整规范Project snapshot

dirty的比较输入必须覆盖全部持久Project语义，包括Project-level Asset/expected baseline、唯一Sequence、ProgramSettings及完整graph。它是不可变领域快照或其完整规范表示，不是history entry、cursor或仅Timeline JSON。

在Project JSON Migration完成前，目标foundation只能使用owner-internal领域快照做纯Python比较，不能冒充当前`ProjectSnapshot`已经覆盖Sequence/ProgramSettings，也不能接入真实Save。

### 10.3 dirty

```text
is_dirty = current_complete_project_semantics != saved_baseline
```

- Undo回到saved baseline时clean；继续Undo到另一内容时dirty；Redo回baseline再次clean。
- history cursor/saved cursor可作为兼容观察，但不能决定完整dirty。
- 非history旁路mutation在目标composition中禁止；迁移期若当前代码仍发生，Project Session完整snapshot仍必须发现dirty，不能因此创建伪entry。

### 10.4 Save

- Save不是history transaction，不追加entry、不移动cursor、不截断redo。
- verified publication成功后，Project Session以准备好的不可失败commit更新saved baseline为实际published的exact完整Project snapshot，dirty重新计算为false；Save As还协同更新path/source/registry projection。可失败I/O与receipt验证必须发生在commit之前。
- Save/Save As成功保持Project revision不变，但推进第10.1节所述相关session/tab/workspace revisions，使command state、标题dirty标记和Workspace观察能够刷新，不能因Project revision未变而继续缓存旧投影。
- Save失败、取消、stale或receipt不匹配时，Project、history entries/cursor/redo branch、saved baseline、dirty、path、Project revision和旧可靠文件状态保持不变。
- storage、operation或command error owner可以发布结构化失败/结果观察，并按Accepted Workspace Contract推进其相关session/tab revision；只有Workspace-owned operation或其他Workspace observation实际变化时才推进`workspace_revision`。这些外层观察不是Project/history副作用，History不得推进或伪造对应revision，也不得要求owner隐藏失败以保持revision不变。
- Save成功后继续Undo/Redo合法；dirty始终相对新的baseline计算。

### 10.5 Reopen

- 成功Reopen创建新的Project Session、fresh session identity、空history、cursor=0、project_revision=0。
- canonical/legacy目标Project的初始saved baseline由后继JSON Migration与Project Session Contract确定；正常成功打开的规范Project为clean。
- history不从Project JSON、recovery或日志恢复。Recovery产品路径仍按其Contract以空history和明确dirty状态进入。

## 11. “接受当前媒体”的精确事务语义

后继Media Contract接入统一边界时必须满足：

1. transaction只包含目标Asset expected baseline的exact before/after领域数据及必要identity；不包含fresh observation对象、文件句柄、媒体帧或“再次probe”动作。
2. 成功形成一个独立、用户可识别的Project history entry并造成dirty。
3. 不创建或修改Clip、Timeline placement、Track或A/V link。
4. Undo恢复接受前的exact expected baseline；首次接受通常恢复为无baseline的`unverified`，Add、Program Preview与Export限制重新生效。
5. Redo恢复entry记录的exact accepted baseline，禁止读取当前磁盘或用fresh observation重新接受。
6. 外部媒体在Undo/Redo期间变化时，恢复旧baseline后由正常baseline/observation比较得到`changed`；history不把它自动改成match。
7. 失败、取消或stale时published editing state、Project、expected baseline、history、cursor、dirty、Project revision、Clip与Media任务领域状态全部不变；外层command/operation错误观察及其owner revision按第9.1节处理。

本批不定义expected baseline字段、签名算法、Media DTO、probe、CommandId或产品入口。

## 12. AI/manual共享提交语义

- AI running/candidate状态与Project隔离；生成、审阅、Reject和候选Preview不进入history。
- Accept All每次成功形成一个transaction；每次成功Partial Accept各形成一个transaction。仅调整候选选择不形成entry。
- Accept最终提交必须绑定exact session/Project/Sequence/graph/revision/scope baseline，并把已验证的closed domain changes交给同一execute。
- stale候选不rebase、不按相同ID/画面猜测，不调用execute。
- AI transaction与manual transaction只在origin/name/summary不同，原子性、branch、revision、dirty、undo/redo完全相同。
- Undo/Redo accepted AI entry只回放记录的领域before/after，不重新调用模型、provider、媒体分析或网络。
- AI Accept后manual edit、manual edit后AI Accept按实际成功顺序交错；没有AI私有cursor或第二条history。

## 13. 原生Project编辑入口与旧Timeline路线选择

| 方案 | 可保留语义/测试 | 风险 | JSON/后继影响 | 结论 |
| --- | --- | --- | --- | --- |
| 原类原地扩成Project级 | 方法和大部分测试可直接沿用 | `timeline_id`、`EditHistory`和command union名称会被静默重解释；破坏调用方且易继续偏Timeline | 后续Media/settings仍被迫塞进Timeline类 | 拒绝 |
| 外层Project history包装、内部TimelineEditSession保留独立栈 | 可快速复用当前实现 | 两个entries/cursor/branch/saved cursor，最容易产生双history和重复dirty | 迁移期难以证明单一顺序 | 拒绝 |
| 新Project级session加旧Timeline compatibility adapter或H3-backed双路线 | 可暂时维持旧方法、result与调用方 | compatibility history、legacy standalone构造和新旧分支会长期约束新owner，并扩大影子状态/双入口风险 | 迁移期难以证明真实产品只走一个owner | **撤回；由`DEC-PROJECT-EDIT-001`拒绝** |
| 原生Project编辑API，真实调用方直接迁移，完成后删除旧Timeline session/history | 只复用能直接符合新模型的领域primitive与测试语义 | 需要显式公共API、JSON前置、调用方cutover和删除批次；不能以旧API减少迁移成本 | 与Sequence/ProgramSettings/Workspace目标owner一致 | **选择** |

### 13.1 直接迁移规则

- per-tab Project Session的published editing state关联唯一history；目标`ProjectEditSession`只暴露该owner的原生Project级编辑能力，不是第二个state container。
- 不实现`TimelineEditSession` compatibility adapter、H3-backed双构造路线、兼容history projection或legacy standalone保留策略。旧代码在尚未切换前只描述当前运行事实，不是目标API或允许的新实现依赖。
- Timeline move/trim/delete/split等intent必须直接构造或请求原生Project transaction；`timeline_id`只作为显式graph target correlation，不能重新成为session/history owner。
- 真实composition、`DocumentSession`、Router、command-state/coordinator等调用方按已审核设计一次迁到原生入口；同一标签的有效产品路径不得同时实例化或选择新旧editing owner。
- 旧领域helper、snapshot或测试向量只有在不包装旧session、不保留旧command stack且直接验证新Project transaction/result/history时才复用。不能直接满足这些条件的旧实现和断言允许删除。
- 所有调用方完成迁移且引用/导入扫描为零后，删除`TimelineEditSession`、`EditHistory`及仅服务旧独立history的command/result/error实现；不得为延后删除而建立兼容层。
- 当前Project JSON v0.2不含Sequence/ProgramSettings，真实Save/Open与composition切换必须等待或组合已接受的JSON Migration结果，不能从main、Timeline rate、Canvas session或UI状态猜出完整新模型。
- 下一批先完成原生Project编辑API与直接调用链迁移设计；设计必须冻结公共面、前置依赖、原子cutover、测试迁移和删除条件，接受前不授权实现。

## 14. 当前API、类与测试向量迁移表

### 14.1 `movix.editing`当前21项公共名称

| 当前名称/能力族 | 目标结论 | 迁移义务 |
| --- | --- | --- |
| `TimelineEditSession` | 直接退役 | 不增加H3-backed模式或保留旧方法族的目标义务；真实调用方切换后删除公开导出与实现 |
| `EditHistory` | 由`ProjectHistoryState`及唯一Project Session owner直接替代 | 不保留compatibility view、独立entries/cursor或local saved cursor；调用方迁移后删除 |
| `HistoryEntry`、`EditCommand` | 由Project entry/closed change直接替代 | 不扩成开放跨领域union；无剩余直接使用者后删除 |
| `MoveClipCommand`、`TrimClipStartCommand`、`TrimClipEndCommand` | 只保留可直接迁入`TimelineGraphChange`的before/after语义和测试 | 不要求保留类名、构造器或旧result映射 |
| `DeleteClipCommand`、`SplitClipCommand` | 只保留完整Clip snapshot、稳定right ID和冲突语义 | 原生Project transaction测试直接覆盖，不经旧session |
| `MoveLinkedAVCommand`、`TrimLinkedAVStartCommand`、`TrimLinkedAVEndCommand` | 只保留单一composite graph change语义 | 一次动作一个entry、exact pair与Time直接由新入口验证 |
| `DeleteLinkedAVCommand`、`SplitLinkedAVCommand` | 只保留link+两Clip snapshot、三个right IDs与strict merge语义 | 无剩余直接使用者后删除旧command类 |
| `ClipEditState` | 仅在原生transaction构造确有直接价值时保留为私有snapshot primitive | 不作为跨领域Project snapshot，不因旧API兼容而保留 |
| `ClipSnapshot`、`PlacedClipSnapshot`、`AVClipLinkSnapshot`、`LinkedAVSnapshot` | 保留为受控graph snapshot primitive | platform-free、deep immutable、exact identity；不扩成整个Project快照 |
| `EditingError` | 由`ProjectEditingError`直接替代 | 调用方迁移到typed Project error；不建设compatibility映射层 |
| `EditSessionResult` | 由typed `ProjectEditResult`直接替代 | 调用方直接区分COMMITTED/NO_OP/CANCELLED/REJECTED，不再以accepted bool承载 |

### 14.2 app/session当前能力

| 当前API/类 | 目标结论 | 保留/迁移义务 |
| --- | --- | --- |
| `DocumentSession` | 按已接受Workspace Contract直接迁入/替换为per-tab Project Session组合；不以维持当前类或API为目标 | 保留mutation guard、完整snapshot dirty、save失败回滚、session stale语义；实现可重写或删除 |
| `DocumentState.project_revision/is_dirty` | 语义保留并按per-tab owner迁移 | Project revision按本契约成功Project事务推进；dirty继续完整snapshot比较；Save后的投影刷新使用accepted session/tab revision而非伪增Project revision |
| `timeline_edit_session` | 调用方直接改取原生Project editing capability后删除 | 不提供兼容访问器，不得同时暴露新旧editing owner |
| `guard_persistent_mutation()` | 保留为Project Session前置门禁 | 必须先于Project/history读取或改变执行 |
| `refresh_project_state()` | 迁为统一commit后的内部snapshot刷新 | 正常事务不靠外部事后观察猜测是否变化 |
| `ProjectSnapshot/create_project_snapshot()` | 当前v0.2行为保留；目标完整snapshot后继演进 | 当前bytes不含Sequence/ProgramSettings，JSON Migration前不能冒充目标baseline |
| `TimelineEditCoordinator` | 直接重写为原生Project intent提交者或由新composition能力替代 | 不包装`TimelineEditSession`；undo/redo直接进入Project-wide owner |
| `TimelineEditResult` | 调用方迁移到typed Project结果后删除或由新产品结果重新设计 | no-op、stale、conflict信息不得丢失，但不建设旧结果兼容映射 |

### 14.3 可直接迁入新模型的语义与测试向量

- cursor初值、can undo/redo、成功回放、undo后新edit截断redo。
- no-op accepted但不record、不截断redo的行为；目标结果升级为显式`NO_OP`。
- saved branch失效的局部history证据；完整dirty改由Project snapshot断言。
- Clip/linked A/V participating state conflict、unrelated collision导致Core拒绝和失败原子性。
- delete/split完整snapshot、right ID稳定、linked pair一次entry、exact 30000/1001 + 48 kHz逻辑Time。
- persistent mutation guard先于Core/history、旧Project Session或旧command origin稳定stale。
- Timeline edit/undo/redo刷新完整snapshot和Project revision；非historymutation也能被dirty发现的迁移期证据。
- Save成功才推进baseline，Project revision不变但相关session/tab/workspace observation刷新；Save/Save As失败保留Project/history/baseline/path/revisions/files。

必须删除或改写的旧断言：`TimelineEditSession.is_dirty == document dirty`、`saved_cursor`是clean真相、一个Timeline history代表完整Project、Open自动main Timeline是目标mutation scope，以及旧公开类/方法/result形状必须保持。

## 15. 未来纯Python契约测试矩阵

1. 每个Project Session只有一个原子published editing state；Project、entries/cursor、Project revision、current snapshot、baseline与dirty来自同一次观察，A/B标签完全隔离。
2. Sequence唯一、排他graph owner和ProgramSettings合法性由Model fixture先证明。
3. edit rate只从ProgramSettings读取和修改；Timeline技术字段的迁移投影不可独立写。
4. Timeline move -> Canvas修改 -> trim -> edit rate修改交错execute，Undo按严格反序，Redo按原序；每步只有一个统一entry。
5. Undo两项后成功新transaction截断redo；no-op/失败/stale不截断。
6. linked A/V move、Add多Clip/link、ProgramSettings多字段各自形成一个composite entry；所有change进入同一未发布candidate后统一验证，不出现中间published Project或entry。
7. composite任一change非法，published editing state identity、完整Project、entries、cursor、branch、snapshot、baseline、dirty和Project revision不变。
8. execute no-op返回`NO_OP`且保留redo；重复Canvas和drag回原位覆盖。
9. execute/undo/redo分别注入Core/Model失败，证明published editing state及Project revision不变；再由test owner注入外层command/Project Session error projection，证明可按owner Contract推进相关session/tab revision而不形成Project/history副作用，且`workspace_revision`只在Workspace-owned observation实际变化时推进。
10. session/base state/project/sequence/graph/revision各自mismatch均stale；PreparedProjectCommit跨session、base已被execute或Save替换、或成功后重复应用均无副作用，exact identity错误不按main/current重定向。
11. history参与状态被旁路修改时undo/redo返回conflict；cursor和branch不动。
12. 每次成功execute/undo/redo Project revision恰好+1并刷新对应session/tab observation；no-op/失败/cancel/stale/conflict不推进Project revision，外层result/error observation的revision另按其owner Contract断言。
13. Save不追加entry、不移动cursor、不截断redo且Project revision不变；更新exact完整baseline后clean，并推进accepted Workspace Contract要求的session/tab/workspace相关revision。
14. Save后Undo到另一内容dirty、回baseline clean、继续Undo再次dirty、Redo回baseline再次clean。
15. Reopen是fresh session、空history、cursor 0、revision 0、正常规范Project clean；history不进JSON。
16. 非history迁移期mutation使完整snapshot dirty；目标composition扫描证明没有legacy cursor、旧session或其他合法旁路。
17. “接受当前媒体”成功一个entry且只改expected baseline；Undo回接受前，Redo回exact recorded baseline且probe/read调用数为0。
18. 外部媒体变化后Redo旧accepted baseline，正常比较为changed，不把当前磁盘重新接受。
19. 接受媒体失败/取消/stale保持published editing state、Project/baseline/history/dirty、Project revision、Clip与Media任务领域状态不变；外层command error/result observation仍按其owner Contract处理。
20. manual -> AI Accept -> manual交错共享顺序；AI entry Undo/Redo不调用model/provider/network。
21. AI stale/Reject/候选Preview不建立entry；每次Accept All/Partial Accept成功各一entry。
22. transaction/entry递归检查不含QWidget/QObject/PyAV container/frame、worker/future/thread、文件句柄或可执行closure。
23. import dependency扫描证明`movix.editing`只依赖`movix.core`和标准库；core/editing无Qt/PyAV反向依赖。
24. 当前Core/editing/DocumentSession测试只按可直接符合新owner的语义选择迁移到原生Project API；不得为了让旧测试原样通过而增加compatibility adapter。正式公共迁移批必须同步验证新的`__all__`、API Map及调用方导入面。
25. canonical entry target顺序与test-only closed family声明的依赖应用顺序故意相反，仍按依赖语义得到正确candidate；证明通用ID排序不驱动应用。
26. commit成功后注入observer/View/invalidation发送失败，execute仍返回`COMMITTED`、state保持已提交且后续fresh observe可见；不回滚、不伪报失败。
27. `ProjectEditSession`及全部真实调用方只能观察/委托同一个published state；实例、引用、导入与mutation扫描证明产品路径不存在旧Timeline owner或第二份可独立推进的Project、entries、cursor。
28. H3 Save成功模拟中Project revision保持不变而session/tab及必要workspace revision推进，command projection与dirty标题刷新；不因只缓存Project revision而stale，也不要求application `workspace_revision`在没有Workspace-owned变化时推进。
29. H3 Save失败模拟证明Project、history、baseline、path、Project revision和可靠文件状态不变；storage/operation/error projection可以刷新并由对应owner推进相关session/tab revision，`workspace_revision`是否推进取决于Workspace-owned observation是否实际变化。

## 16. 建议首批代码拆分与停止线

下表记录已接受的H1–H3以及`DEC-PROJECT-EDIT-001`修订后的后继门。截至2026-07-28，H1–H3私有实现均已通过战略审核，H3最终由REVIEW-H3-002接受；原H4 compatibility adapter已撤回且不再是候选：

| 代码批 | 范围 | 独立验收 | 明确停止线 |
| --- | --- | --- | --- |
| H1 history value foundation | private Project entry/result/error、PreparedProjectCommit及closed Timeline/Settings change | cursor/branch/no-op/纯数据/single-use correlation/依赖测试 | 不建立published owner，不改当前`__all__`、TimelineEditSession、DocumentSession |
| H2 candidate transaction engine | execute/undo/redo/composite纯准备完整next state | interleaved settings/Timeline、canonical表示与依赖应用分离、失败/stale/conflict矩阵 | 不修改任何published state，不接Media/AI/Qt/Workspace/Save |
| H3 per-tab Project Session test seam | private session拥有单一原子published editing state与commit gate，并模拟accepted revision handoff | base-state/single-use gate、Project revision、execute/undo/redo失败与外层error projection分层、Save成功/失败revision刷新、observer失败、Reopen空history、多session隔离 | 不做真实storage/JSON；不替换当前DocumentSession，不重新定义或直接推进Workspace revision |
| Native Project editing API design/publication | 冻结并实现直接绑定唯一Project Session的原生Project编辑入口与typed结果/history observation | 单published-state identity、公共API/依赖、无第二Project/history、原生Timeline/settings交错向量 | 设计与实现分别授权；不接旧Timeline adapter，不提前迁移真实composition |
| Direct caller migration | 在完整Sequence/ProgramSettings持久输入可用后，直接迁移DocumentSession、Router、composition及相关command-state/coordinator | 每标签唯一owner、New/Open/Save/Undo/Redo/stale/dirty与调用方全回归、原子cutover | 依赖Project JSON Migration与已接受迁移设计；不得长期双路线 |
| Legacy editing removal | 删除无调用者的TimelineEditSession、EditHistory、旧command/result/error与过期测试 | 全仓引用/导入扫描、公共API与文档同步、全量回归 | 仅在真实调用方迁移完成后执行；不得保留隐藏fallback |

M1–M3与H1–H3已经按独立批次审核接受；它们不自动授权后继公共API、JSON或调用方迁移。`AUTH-H4-001`已在无提交状态撤回，任何后续任务不得继承“保留legacy standalone constructor”“维持旧Timeline方法族”“兼容history projection”或长期双路线要求。Media/AI真实change、Project JSON Migration、真实Save/Open、Workspace/per-tab composition、Router、Qt、Compiler、Program Evaluation、Runtime和产品入口仍须独立授权；原生API设计、实现、调用方迁移和旧代码删除也分别受各自停止线约束。

2026-07-28验收证据：H1已在`movix.editing`私有模块完成Project mutation/entry/result/error、合法history state、纯branch/no-op规范化、closed Timeline/ProgramSettings change、canonical表示与独立领域应用顺序，以及不含commit owner的prepared correlation/single-use identity数据。有序输入门禁与`ProjectEditingError.from_details()`非有限details校验作为额外私有hardening保留，不是新增Accepted Contract要求，也不改变通用snapshot语义。聚焦M1/H1测试共71 passed，`tests/core`与`tests/editing`组合367 passed，Project JSON + Compiler回归23 passed，全量2267 passed、0 skipped；当前公共API仍为`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且各自唯一，`TimelineEditSession`、`DocumentSession`和产品路径未修改。REVIEW-MH-003只接受该私有foundation；H2与H3随后分别经独立授权和审核接受，原H4路线后来由`DEC-PROJECT-EDIT-001`撤回。

2026-07-28 H2实施与审核证据：AUTH-H2-001范围内新增`movix.editing`私有candidate transaction engine，纯准备execute/undo/redo并扩展`PreparedProjectCommit`携带完整隔离`next_candidate`。execute/redo使用记录的领域application order，undo使用严格逆序；canonical representation与application order分离；Timeline graph回放按link/Clip依赖闭包构造，ProgramSettings严格消费M3 mutation seam，最终统一执行完整Model/Core校验。stale、mutation/history conflict、no-op和Core cause均为typed结果；任一失败不返回部分candidate，也不改变输入candidate/history/revision。M1–M3/H1/H2聚焦124 passed、`tests/core` 330 passed、`tests/editing` 90 passed、Project JSON + Compiler回归23 passed、全量2320 passed且0 skipped；公共API仍为40/21/105且唯一，现有TimelineEditSession、DocumentSession、Project JSON、Compiler、Product/Architecture/ADR和产品路径未修改。**REVIEW-H2-001已于2026-07-28接受该受限私有实现；该裁决本身不表示published owner、真实commit、公共API或用户产品能力。H3后来经独立AUTH-H3-001与REVIEW-H3-002接受；原H4 compatibility路线后来撤回。**

2026-07-28 H3实施与审核证据：AUTH-H3-001范围内新增私有`ProjectSession` owner与完整领域`ProjectSemanticSnapshot`，组合H2 prepare execute/undo/redo并拥有单一原子published editing state。初始化、prepare publication与observation均使用Core领域隔离复制且不经过Project JSON。REVIEW-H3-001是修复前的`Changes Required`裁决：其指出的final guard顺序随后改为两阶段，任何candidate clone/snapshot前先在锁内对同一current state执行无副作用preliminary exact guard，锁外完成可能失败的candidate隔离与immutable snapshot构造，再回锁重复完整final guard；final guard、single-use消费及一次published state引用替换仍在同一临界区，通知只在离开临界区后best-effort执行。成功Save模拟同样先拒绝明显stale、锁外隔离、回锁复核exact captured state后替换；Reopen建立fresh session、空history、revision 0和clean baseline。完整snapshot、saved baseline与dirty从同一published state观察，初始化、prepare、commit与observation保持可写alias隔离，多个session完全隔离。故障注入证明跨session、旧base、Save后旧base、已消费/取消和各identity错误均在clone/snapshot前返回typed结果，锁外隔离期间base被替换仍由第二次final guard拒绝，live prepared隔离失败保持`transaction_failed`且不消费prepare。M1–M3/H1–H3聚焦175 passed，`tests/core + tests/editing` 471 passed，Project JSON + Compiler回归23 passed，全量2371 passed且0 skipped；公共API保持`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且均唯一。**修复后的受限私有H3实现已由REVIEW-H3-002于2026-07-28通过战略审核；最终接受裁决是REVIEW-H3-002，不是REVIEW-H3-001。H3仍不是公共API、真实持久化或用户产品能力。** H3没有完成原生公共`ProjectEditSession` API、DocumentSession/Router/composition直接迁移、真实Save/Open/storage/path registry、Project JSON Migration、Workspace owner及真实revision推进、Compiler、Program Semantic Evaluation、Runtime、Monitoring、Qt或产品接线。Architecture、ADR、本Contract与REVIEW-H3-002不自动授权这些后继子批次。

## 17. 风险、已接受范围与下一战略门

- domain snapshot过细会漏掉依赖，过粗会退化成高内存全Project快照；首批closed family必须以故障注入证明闭包完整。
- 把canonical target排序误作应用顺序会破坏跨对象/跨领域依赖；entry确定性与candidate application必须使用分离的测试oracle。
- candidate Project构造可能在大工程上昂贵；在没有性能证据前不得以in-place补偿换取速度。
- 原生`ProjectEditSession`若另存Project/history，或真实调用方仍可到达旧`TimelineEditSession`/`EditHistory`，都会形成第二个published owner或合法旁路；state identity、实例、引用、导入与composition扫描必须作为硬验收。
- PreparedProjectCommit若不绑定base state与single-use接受域，迟到或重复提交会覆盖更新；最终guard必须与原子替换属于同一Project Session owner临界区。
- commit后observer异常若穿透为领域失败，调用方可能重试已提交transaction；通知必须位于commit之后并与command结果隔离。
- 当前`ProjectSnapshot`依赖Project JSON v0.2，尚不能覆盖ProgramSettings；JSON Migration前不得接真实Save或声称Save/Reopen已实现。
- Media/AI后继可能需要新的closed change family；不得为省事引入开放mapping、任意callable或可I/O的command。
- 只比较Project revision会漏掉Save后的baseline/dirty/path投影变化；H3必须消费accepted session/tab/workspace revision交接而不篡改其owner规则。
- 把“Project/history失败无副作用”误写成“所有外层revision不变”会压制真实错误观察；反向让History直接推进Workspace revision又会越权。H3必须分别断言内层不变和外层owner条件推进。
- Project revision从每个新per-tab session的0开始，与当前application级DocumentSession跨切换计数不同；迁移必须始终携带session identity，不能比较裸revision。

2026-07-27战略总对话已经接受：领域before/after表示、唯一published editing state/commit owner、canonical表示与依赖应用分离、PreparedProjectCommit接受域、Project与accepted Workspace revisions交接、Media exact baseline回放及H1–H3停止线。M1/H1、M2、M3、H2与H3已通过各自战略审核；H3最终由REVIEW-H3-002于2026-07-28接受。2026-07-28的`DEC-PROJECT-EDIT-001`进一步撤回`TimelineEditSession` compatibility adapter/H3-backed双路线，选择原生Project编辑API、真实调用方直接迁移和迁移后删除旧实现。`AUTH-NPE-D1-001`只授权先做该直接迁移的设计，不授权代码；Project JSON Migration及产品接线仍未授权，Architecture、ADR、本Contract和REVIEW-H3-002不自动授权后继实现。
