# Movix v2 Workspace 与 Composition 长期架构

## 1. 文档状态、范围与真实来源

- 架构版本：`movix.workspace-composition.v0.1`。
- 状态：已接受；2026-07-27 经战略总对话审核。
- Media Admission reset：既有设计为`Accepted`；001D4正式`movix`入口人工复验属于历史v0.4-only Media cutover范围，已通过并提交为`21c54e4`，不替代本次Strict Relink GUI证据。当前产品路线在Open、Preview、Export基础上已接入正式 Media Import Review 与 Strict Media Relink Review：当前标签的选择、probe、Stream确认、候选检查和原子 ProjectSession transaction 共用既有 Workspace/Router owner；此前只提供Asset列表、粗略baseline标签和独立Recheck的轻量Media Panel已删除，Replace、Source Monitor与完整Media管理仍由未来产品阶段负责；当前Strict Relink正式GUI验收为`DEFERRED`。
- 路线状态：产品负责人已经确认路线 B；本文不再比较“继续完成旧 v0.12 单活动工程 composition”是否可取，而是在路线 B 内选择长期 owner 方案。
- 历史实施授权：本文接受时不单独授权 Contract、Project JSON、Core、Python、Qt、测试或产品 composition 实现；后续NPE-CUT分批授权已经把本架构的Workspace/lifecycle/command/Qt composition接入当前工作树。本次只同步实施状态，不修改长期owner或公开行为。
- 相关 ADR：[`ADR-0003`](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)。
- 产品来源：[`Desktop Editor Requirements`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 与 [`Workspace / Project Requirements`](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)。
- 当前行为来源：[`Workspace Lifecycle / Command Delegation v0.1`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)及当前`movix.app.workspace`、`movix.app.workspace_commands`、`WorkspaceWindow`代码与契约测试；旧[`Document Lifecycle v0.1`](../app/DOCUMENT_LIFECYCLE_V0_1.md)和[`Command Routing v0.1`](../app/COMMAND_ROUTING_V0_1.md)只保留迁移证据。Preview/Export详细领域行为仍分别由[`A/V Preview Coordination v0.1`](../app/AV_PREVIEW_COORDINATION_V0_1.md)与[`Export Coordination v0.1`](../export/EXPORT_COORDINATION_V0_1.md)拥有。

本文拥有 Workspace、工程标签、per-tab project session、per-tab runtime、应用级任务仲裁、current-tab command delegation 与 Qt composition 的长期 owner 和生命周期边界。本文不拥有公开 API、DTO、enum、错误码、Project JSON 字段、Core 模型或领域内 transport/render/export 规则。

本文中的 `Project Tab`、`Project Runtime`、`Export Slot`、`Editor Composition` 等名称首先表示架构角色，不据此承诺同名Python公共类型。当前代码已经实现并从既有package入口公开`Workspace`、`ProjectSession`、`WorkspaceCommandRouter`等由详细Contract冻结的名称；准确签名与公开面仍以代码`__all__`、详细Contract和契约测试为准，API Map最终校准不由本文提前完成。

当前NPE-CUT工作树已使用单一`Workspace`拥有标签集合/顺序/current、canonical path registry/reservation、aggregate Exit与global Export lease；每标签拥有唯一`ProjectSession`、runtime identity及Qt `_TabRuntime`。New/Open、Save/Save As、dirty与active-task Close、partial Save/Return Exit、exact-origin command delegation及真实多标签`WorkspaceWindow`均已进入产品路径。Preview foreground-loss、per-tab Export job/slot交接、正式 Media Import Review、Media Panel observation/Recheck 和 Strict Media Relink Review 也已接入Workspace层；详细Preview/Export/Media领域Contract已经同步。旧`DocumentSession`、旧Router/CommandState产品模块和旧单页`ProductShell` composition已不在产品调用链；Replace、Source Monitor与完整Media管理仍未完成，当前Strict Relink正式GUI验收为`DEFERRED`。

真实来源优先级固定为：

```text
产品目标和用户底线       -> 当前 Product / Requirements
长期 owner 与依赖边界    -> 本 Architecture + ADR-0003
当前公开行为             -> 现有 Contract + 契约测试
当前实际运行行为         -> 代码 + 测试结果
当前阶段与下一步         -> docs/PROJECT_CONTEXT.md
旧 v0.12 Plan            -> 只解释历史
```

因此，本文明确记录的长期行为不会静默改写领域Contract。Workspace详细Contract与当前代码已经完成本架构所述cutover；Preview/Export的transport/job/backend细节继续以各自领域Contract为准，不能由本页的Workspace层实施状态反向扩写。

## 2. 目标与非目标

### 2.1 目标

本架构必须保证：

1. 同一个产品主窗口可以同时持有多个独立工程标签，并且切换标签不关闭、替换或重建其他工程。
2. 每个标签拥有独立的 Core Project、路径、dirty、线性历史、selection、playhead、Preview、Export/AI 归属、错误和异步接受权。
3. Workspace 拥有标签集合、顺序、current tab 和 canonical project path registry；Qt 标签控件只投影这些事实。
4. cutover前`DocumentSession`、`TimelineEditSession`与`CommandRouter`所验证的原子保存、dirty、线性history、stale、typed result和失败回滚语义及测试向量必须保留；当前这些语义已迁入ProjectSession、统一Project history与WorkspaceCommandRouter，旧类identity不是长期边界。
5. 每个标签长期保留稳定的 Project Runtime owner、identity 和可恢复状态；切换不替换另一个标签的 runtime。首版约 3 个标签可以常驻 Widget，物理 Editor Widget 树常驻不是长期不变量，未来可以只重建 View 并从正确 owner 恢复视图状态。
6. 命令明确区分应用/Workspace 全局、当前标签、当前标签内焦点相关和长任务 allow-list 四类作用域。
7. Export 等应用级受限任务可以由全局仲裁限制并发，但任务真相和所有用户反馈仍绑定原始标签。
8. Preview、AI、media/thumbnail 等异步能力用标签、project session、runtime generation 和 operation/job identity 拒绝迟到结果。
9. QMainWindow、Workspace tab host、Panel、QGraphicsItem、播放器控件和 QAction 都不能成为 Workspace 或 Project 业务真相。
10. `movix.core`、`movix.compiler`、`movix.app`、`movix.ui.qt` 的依赖方向保持清晰，组装只发生在 app/composition leaf。

### 2.2 非目标

本文不设计或决定：

- Project JSON vNext、迁移算法或持久节目字段；
- Sequence、ProgramSettings、Canvas 的具体字段、公开 API 或多 Sequence；
- Source/Program Monitor 的 transport、EOS、range、renderer、音频混合或色彩管线；
- ExportPlan vNext 的节目求值、Delivery 队列 DTO 或公开调度 API；
- 公开 Protocol、DTO、enum、错误码、revision 字段或 continuation token 形状；
- P1 Dock、Workspace preset、AI 编辑实现、Interchange / Extensibility、Release、Cloud、Collaboration 或 Mobile；
- Python、Qt、测试或临时 UI harness 实现。

`OPEN-041` 及 Interchange / Extensibility 的 12 项候选继续全部待决，本文不选择、不暗示优先级，也不为其预建接口。

## 3. 历史架构基线与产品目标的冲突矩阵

| 主题 | 路线 B 产品基线 | 架构接受时的代码 / Contract / 历史声明 | 本架构处理 |
| --- | --- | --- | --- |
| 工程数量 | 一个窗口同时保留多个独立标签 | `DocumentSession` 只拥有一个 active Project；New/Open 关闭旧 child 后替换 | Workspace 组合多个 per-tab Project Session；复用单工程语义，不强制包装现有类实例 |
| New/Open | 成功后新增并选中标签；重复路径聚焦已有标签 | New/Open 是 document switch；旧 session 被关闭并失效 | Workspace 负责候选、路径 reservation 和新 tab commit；不在现有 tab 上执行替换 |
| runtime | 每个标签保留独立 editing/Preview/Export/AI/media runtime | `_CommandContextProvider` 只缓存当前 session 的一个 bundle，新 READY 替换旧 bundle | 每个 tab 一个稳定 Runtime/context owner；可以复用校验语义，不要求保留 current-only 私有类 |
| 命令 | 应用全局、当前标签、焦点相关分别路由 | 一个应用生命周期一个 Router/CommandStateCoordinator，context 只解析一个 document | 外层 Workspace Router 处理全局与 current-tab delegation；内层 router 只处理一个 tab |
| continuation | 结果必须回到发起 tab，切换不得改 target | 当前 token registry 和 Qt driver 假定一个活动 document/token | continuation 永久绑定 origin tab/session/runtime；current tab 只影响新 invocation |
| Export | 全应用最多一个 active Export，但任务属于原始标签 | 每个 `ExportCoordinator` 只保证自身一个 active job；当前 active export 阻止 New/Open/Close | 应用级单 slot 仲裁 + origin tab 的 per-tab coordinator；只特殊限制第二个 Export 和 origin-tab close |
| Preview switch | 旧标签立即静音、暂停稳定位置；切回不自动播放 | 当前 document switch 直接关闭旧 Preview；没有后台标签 Preview | per-tab Preview 保留；前台切换只撤销输出、暂停并保留稳定位置 |
| Qt Editor | tab host 下每标签有独立 View identity 和恢复状态；物理 Widget 可按资源策略常驻或重建 | ProductShell 只有 Welcome/Editor 两页和一组复用的 Preview/Timeline/Export Widget | 保留 QMainWindow 壳；Editor 页改为 Workspace tab host，每 tab 有独立 view composition 边界，不要求 Widget 永久常驻 |
| Exit | 聚合全部 dirty 标签与任务，整体可 Cancel | `DocumentSession.exit_application()` 只处理一个 document 并直接进入应用 CLOSED | Workspace 拥有 exit transaction；各 tab 只执行本标签保存/关闭 |
| Save As 冲突 | 不能写到另一个已打开标签的 canonical path | 当前 `DocumentSession` 只防当前 active path，无法观察其他标签 | Workspace canonical registry 在 publication 前 reserve，冲突拒绝并可聚焦 owner tab |
| 产品定位 | desktop-first AI-first 专业 NLE | Portability 和 v0.12 历史文字限制 Qt 不扩张为专业 NLE | 专业产品能力可以在 Qt 呈现；可移植性只约束真相和依赖，不再限制产品能力上限 |
| Program/Canvas | 节目设置持久且 Preview/Export 一致 | 当前 private Canvas 只在 session 内保存横/竖选择 | 当前 foundation 只作历史临时能力；持久模型留给后续 Sequence/Program 批次 |

以上是本架构接受时的迁移背景，不是当前产品仍存在的单活动composition。当前代码已按路线B建立Workspace、多标签ProjectSession/runtime、canonical registry、aggregate Exit、唯一WorkspaceCommandRouter与真实WorkspaceWindow；表中`DocumentSession`、`TimelineEditSession`、旧CommandRouter/context provider和ProductShell只保留历史对比含义。Product基线已经明确旧v0.12和current-only foundation不能成为产品上限，因此不需要重新请求产品意图确认。

## 4. Owner / composition 方案比较与决定

### 4.1 方案 A：把 `DocumentSession` 扩成应用级多工程聚合

做法是让一个大型 `DocumentSession` 同时保存 tab collection、current tab、每标签 Project/history/runtime、路径 registry、Exit 和全局任务。

优点：

- 表面上可保留“应用只有一个 DocumentSession”的旧组装方式；
- application exit 与 current document 可以在一个对象里查询。

拒绝理由：

- 它会把 Workspace、单工程持久事务、per-tab runtime 和 application-global resource policy 混成一个生命周期；
- current tab 容易成为查找业务真相的隐式全局变量，continuation 和迟到回调更容易串到新标签；
- 任一标签保存或 close 的 operation state 会污染整个对象的状态机，难以保证其他标签继续工作；
- 现有 `DocumentSession` 的公开语义是“一个 active Project + New/Open 替换”，并不是只改集合字段即可安全扩展；
- 对测试、错误、revision 和资源释放的组合爆炸最大。

### 4.2 方案 B：Workspace 聚合多个 per-tab session/runtime（选择）

做法是建立应用级 Workspace owner。每个标签包含一个独立 Project Session、一个长期稳定的 Project Runtime，以及独立的 View identity / restore state；Qt Editor Composition 可以按资源策略物化、保留或重建。Workspace 另行拥有 current tab、路径 registry、全局任务仲裁与 Exit。

优点：

- owner 与产品隔离单位一致：一个标签就是一个 Project、history、runtime 和异步接受域；
- 现有 `DocumentSession` 的单工程事务语义和测试向量可以在标签内复用，而不要求保留原类，也不把单活动替换语义提升为 Workspace 语义；
- 每标签 command context、Preview generation、Export job identity 和 close continuation 的语义都能在本标签内部保持稳定；具体 provider/Router 类可以演进或替换；
- 应用级限制以小型 arbiter 包装，不复制 per-tab 任务状态；
- 标签切换只是 Workspace current pointer 和前台资源 lease 的变化，不销毁对象；
- Qt 可以按 tab ID 纯投影，不持有 Project/Workspace 真相。

代价：

- 需要新增明确的 Workspace / composition owner 边界；
- 当前“一应用一个 Router/CommandStateCoordinator/continuation driver”的 Contract 必须演进为外层委托 + per-tab 内层状态；
- Exit、全局 Export slot 和跨标签路径 reservation 不能直接复用单个 `DocumentSession` 的终态。

### 4.3 方案 C：只保留 per-tab Project，切换时同时销毁 runtime 与 View

优点是后台资源占用较低，Qt 只保留一组活动编辑 Widget。

拒绝理由：

- 销毁 Project Runtime 直接违反 per-tab Preview/selection/playhead/error、任务归属和异步接受域保留要求；
- runtime 重建会放大解码、设备、缩略图和 UI 延迟，并引入旧 callback 命中新 runtime 的风险；
- Export/AI 等后台任务本来就必须在非当前标签继续，无法真正 cold suspend；
- 共享一组 Panel/Scene 极易让 QWidget 或 current tab 成为第二套会话真相。

本方案的拒绝不禁止未来只重建 View。只要 Project Session、Project Runtime、history、selection、playhead、任务和 per-tab view restore state 仍由稳定 owner 持有，销毁并重新物化 QWidget 树属于资源策略，不改变本 Architecture。

### 4.4 对架构接受时 `DocumentSession` 的明确决定

选择“**保留单工程事务的已验证语义和测试向量，由 Workspace 组合；将单工程职责放入 per-tab project session，并把 runtime 与应用级任务拆出**”。这不是强制保留或重命名现有类：

| 当前职责 | 长期处理 |
| --- | --- |
| Core Project、path/source、saved baseline、dirty、project revision、唯一 editing history | 这些语义保留在每标签 Project Session；现有类结构不是约束 |
| Save / Save As 的原子 publication、失败原子性和 stale session/operation | 保留行为与测试证据，并由 Workspace 在外层增加 canonical path reservation |
| attached Preview/Export child 的 close 顺序与 partial-close retry | 保留已验证的 teardown 语义和测试向量；后续 Contract 按全局 Export slot 调整 gate |
| New/Open 替换当前 active Project | 不再用于已打开标签；Workspace 为成功候选创建新的空 session/tab |
| `exit_application()` 直接让唯一 document 进入应用 CLOSED | 被 Workspace Exit 聚合正式替代；单标签不拥有应用终态 |
| application singleton 身份 | 正式取消；每个打开标签独立拥有一个 Project Session owner，不要求它是现有 `DocumentSession` 实例 |
| Preview/Export runtime 引用 | 从 session 真相中保持窄 child close authority；完整 runtime bundle 由 per-tab Project Runtime 拥有 |

后续Workspace/Unified History Contract已经完成该迁移：旧`DocumentSession`与`TimelineEditSession`不再是产品owner，每标签`ProjectSession`唯一拥有完整Project、baseline/dirty、revision/commit与统一线性history；原子保存、stale和失败回滚测试向量得到保留。本文仍不替代公共API oracle，也不提前完成API Map校准。

## 5. 模块与依赖边界

长期职责建议落在以下明确边界。名称仍是 owner module 候选，不是实施授权：

```text
movix.app workspace owner
    ├── tab collection / current tab / canonical path registry
    ├── New/Open/Close/Exit transaction orchestration
    ├── global task/resource arbitration
    └── outer command routing and current-tab delegation

movix.app per-tab project session
    ├── Core Project / path / baseline / dirty
    ├── editing history / persistent mutation guard
    └── per-tab save/close lifecycle

movix.app per-tab runtime owner
    ├── editing coordinator / selection / playhead session state
    ├── Preview / AI / media task runtime
    ├── session-bound Export adapter/coordinator
    └── callback acceptance generation and teardown

movix.ui.qt product composition leaf
    ├── QMainWindow shell / Workspace tab host
    ├── per-tab Editor composition and Panel/View adapters
    ├── QAction/menu/toolbar/focus/modal projection
    └── native dialogs, platform effects and closeEvent seam
```

依赖方向保持：

```text
movix.core      不依赖 compiler、editing、app、ui
movix.compiler  只依赖 core 和标准库
movix.editing   只依赖 core 和标准库
movix.app       可以依赖 core、editing、纯 ui/viewmodel 与已允许的纯媒体边界
movix.ui.qt     可以依赖 app 公开协调面、纯 ui/viewmodel、Qt 与明确平台 adapter
composition     在 app/Qt leaf 组装；不得反向污染 core/compiler
```

不建立 service locator、generic lifecycle framework、通用 command bus、plugin registry 或含义模糊的 `utils.py` / `helpers.py`。Workspace、path identity、per-tab runtime 和 global task arbitration 若实施，应使用表达领域职责的明确模块。

## 6. Owner 与生命周期层级

```text
Application Composition Root
├── Application-global owners
│   ├── Workspace owner
│   │   ├── ordered tab records
│   │   ├── current_tab_id
│   │   └── canonical project path registry + reservations
│   ├── Workspace command router
│   ├── Export single-slot arbiter
│   ├── AI / media global resource schedulers
│   ├── settings / recent / recovery owner（调度、候选、保留、清理）/ diagnostics
│   └── semantic theme and other application visual settings
├── Per-tab composition bundle map（以稳定 tab identity 为键）
│   └── Project Tab
│       ├── Project Session
│       │   ├── Core Project
│       │   ├── path / source / baseline / dirty
│       │   └── editing history and project lifecycle
│       ├── Project Runtime
│       │   ├── per-tab command context/router state
│       │   ├── selection / playhead / attention
│       │   ├── Preview runtime
│       │   ├── Export coordinator + origin binding
│       │   ├── AI candidate/runtime
│       │   └── media/thumbnail tasks + callback acceptance generation
│       ├── Per-tab View State（不进入 Project）
│       │   └── 可恢复 scroll/zoom/panel/focus target 等纯视图状态
│       └── Qt Editor Composition（可暂未物化或重建）
│           ├── Timeline / Media / Source / Program views
│           ├── Export / AI / status projections
│           └── live focus / hover / pixmap / Widget cache
└── Qt Product Window
    ├── Menu / Global Toolbar / Status hosts
    ├── Welcome page
    ├── Workspace tab host
    └── native close controller and shell effect pipeline
```

所有业务对象由 Composition Root 显式构造和注入。Qt parent-child 只管理当前已物化的 QWidget/QObject 内存，不获得 Project Session、Workspace、Project Runtime、per-tab View State 或 task 的业务关闭权。Workspace 可以拥有业务 tab record；Composition Root 拥有跨 app/Qt 的实际 bundle、View 物化策略和销毁顺序。

## 7. 状态归属

| 状态 | 唯一 owner | 生命周期 / dirty | Qt 角色 |
| --- | --- | --- | --- |
| Core Project 持久内容 | 每标签 Project Session 内的 Core Project | 保存/恢复；持久 mutation 影响 dirty | 只投影视图并发送 intent |
| 唯一 Sequence / ProgramSettings / Canvas | Core Project 中已实现的持久节目模型；Project恰有一个Sequence，Sequence排他拥有一个Timeline graph，ProgramSettings唯一拥有edit rate与完整Canvas | 保存/重开一致；持久变化进入同一Project history/dirty | 显示和编辑intent，不持有真相 |
| tab identity、标签顺序、current tab | Workspace | 当前应用会话；不进 Project JSON，不造成 dirty | tab host 按 ID 投影和发送 select/reorder intent |
| canonical path registry 和 path reservation | Workspace | 打开标签生命周期；Recent 另存应用历史 | 文件对话框只返回用户路径，不 canonicalize |
| path/source kind、saved baseline、dirty、project revision | 每标签 Project Session | 标签生命周期；Save 成功才推进 | 标题/徽标纯投影 |
| editing history | 每标签 Project Session 下的 Project-level linear history owner | 标签关闭后释放；不写 Project JSON；graph与ProgramSettings共享同一transaction/history | Undo/Redo可用态纯投影 |
| selection、playhead、当前 source range | 每标签 Project Runtime 的 editor session state | 标签打开期间；默认不造成 dirty | 控件显示并提交当前标签 intent；不得只保存在 QGraphicsItem |
| Preview transport/frame/error/generation/device epoch | 每标签 Preview runtime | 标签打开期间；不造成 dirty | Panel 只发 transport intent、显示 state |
| Export request/job/progress/error/receipt | 原始标签的 Export runtime/coordinator | 任务生命周期；不造成 dirty | 当前或后台任务视图按 origin tab 投影 |
| 全应用 Export active slot | application-global Export arbiter | active job terminal 前占用；不复制 job state | 只显示全局限制原因 |
| AI request/candidate/baseline/progress/error | 原始标签 AI runtime | 标签关闭前阻断 apply；Accept 才可能通过 Project mutation 造成 dirty | 只审阅/接受/拒绝 intent |
| media/thumbnail/proxy/cache task state | 原始标签 runtime；资源预算由 global scheduler | 可重建结果不造成 dirty；relink 等持久提交另走 Project history | 显示所属标签和恢复动作 |
| per-tab error / attention / async summary | 产生错误的 session/runtime owner，Project Tab 聚合只读摘要 | 随 owner 生命周期；不得改投 current tab | 标签徽标/通知带工程名投影 |
| application settings、theme、Recent、Recovery（`ProjectRecoveryOwner`）、诊断 | 对应 application-global owner；恢复 owner 由 composition root 构造并注入 Workspace，Workspace 只在标签提交点登记该标签 session | 独立持久策略；不进入单 Project；恢复写入不改变 Project/history/dirty | Qt 只投影 `ProjectRecoveryOwner.observe()`，提供 Welcome 分区与恢复管理对话框入口 |
| 需要跨 View 重建恢复的 Timeline scroll/zoom、panel visibility、last focus target 等 | 每标签 Qt-independent View State owner | 标签打开期间；不进 Project JSON、不造成 dirty；Widget 销毁后仍可恢复 | Qt 在物化/销毁时消费和更新纯视图状态，不能把 Widget 当存储 |
| 当前 QWidget 几何、live focus、hover、pixmap、QAction presentation | 当前物化的 Qt Editor Composition 或 application Qt shell | 派生或瞬时；不造成 Project dirty；允许随 View 销毁 | 只能是 live 视图状态，不能被 app 反读为业务真相 |

特别约束：

- `current_tab_id` 是 Workspace 事实，不从 `QTabWidget.currentIndex()` 反推。
- selection/playhead 即使当前由 Scene/Preview 控件观察，也必须提交到本标签 Project Runtime owner；隐藏、重建 View 或失去焦点不能丢失业务上承诺保留的值。需要在 View 重建后恢复的非业务视图状态进入独立 per-tab View State，而不是留在旧 QWidget。
- 错误对象或 async result 不因当前标签变化而改变 owner；全局通知只引用 owner，不接管它。
- 不同标签即使 Project/Timeline/Clip ID 文本相同，也不能共享 history、selection、runtime generation 或 callback 接受权。

## 8. Canonical project path registry

Workspace 拥有一个窗口内唯一的 canonical project path registry。它至少承担：

1. 将已打开或正在提交的工程文件 identity 映射到稳定 tab identity；
2. 区分已提交 open mapping 与 New/Open/Save As transaction reservation；
3. 在 Open/Recent 时命中已有 mapping 就聚焦，不再次 load 为独立可写 session；
4. 在 Save As/New publication 前拒绝命中其他 tab 的 mapping 或 reservation；
5. Save As 成功后原子地把同一 tab 从旧 path mapping 切到新 mapping；
6. 标签真实关闭后才释放其 committed mapping。

registry 的 key 由 app-owned path identity policy 产生，不由 Qt 字符串、标签标题或 cwd 推断。长期语义必须覆盖：

- 规范绝对路径和平台 case / separator 规则；
- 现存文件的 symlink、junction、alias 与可取得的 stable file identity；
- hardlink 指向同一物理文件时不能产生两个独立写会话；
- 尚不存在的 New/Save As target 以规范 parent identity + leaf identity 建立 reservation；
- network/removable path 的 identity 失败必须结构化暴露，不能退化成“看起来不同就允许双开”。

精确平台算法、typed错误和公开值已经由Workspace Contract与实现固定；本Architecture只拥有Workspace作为唯一registry/reservation owner和“不允许双开”的长期结果，不允许以字符串比较或current-tab fallback降级。

reservation 必须先于不可逆 publication。reservation 成功后，同一事务的 registry commit 应当由结构保证不再失败；若代码在外部文件已经 publication 后仍发生 registry commit 违约，不能谎称文件已回滚，必须作为 composition/storage 违约保留诊断并阻止形成两个 owner。

## 9. 关键生命周期与失败回滚

### 9.1 New

产品已锁定 New 为 path-first，不创建 Untitled：

```text
收集规范 .movix target、覆盖决定和未来节目设置 intent
    -> Workspace 解析 path identity
    -> 命中其他 open/reserved tab：拒绝并提供聚焦
    -> reserve target
    -> staged 创建空 Project Session 与必要的 tab/runtime/view 依赖
    -> 原子 publication
    -> 以不可失败的内存 commit 注册 path、插入当前标签右侧并选中
    -> 发布 per-tab runtime / Editor projection
```

取消、校验失败、publication失败或publication前的staged失败释放reservation，不创建标签，既有tab collection/current tab/目标文件保持不变。为了满足该原子性，所有可能阻止“稳定打开会话”的fallible composition前置必须在publication前完成；publication后的可选Preview/media能力必须能以本标签error state降级，而不能把已创建文件伪装成未创建。当前Workspace使用v0.3 `ProjectSession` staged factory与prepared publication完成这一边界，不再消费`DocumentSession.new_project()`或旧document-switch activation。

### 9.2 Open / Recent / 同路径重复打开

```text
用户选择 path
    -> Workspace path identity lookup
    -> 已 open：只选择已有 tab，结束
    -> 已 reserved：合并到同一 pending transaction 或明确等待，不启动第二次 load
    -> reserve source identity
    -> staged load/schema/Core validation
    -> staged Project Session + runtime + Editor composition
    -> commit tab mapping、插入并选中新 tab
```

Open 不写源文件。失败释放 reservation 和所有未发布 staged 资源，保留原 current tab 与页面。offline media 只成为新标签内的明确状态，不阻止合法 Project 打开。Recent 只提供 path，完全复用同一流程。

### 9.3 Save

Save 直接委托当前 tab 的 Project Session。只有该 tab 进入 saving；其持久 mutation 被 gate，其他 tab 可继续工作。成功只推进该 tab baseline/dirty，失败只更新该 tab attention 并保留 Project/history/path/旧文件。

### 9.4 Save As 与 path 冲突

```text
current tab 提交 target
    -> Workspace 解析 target identity
    -> target 映射/保留给另一 tab：拒绝，不调用 publication，可聚焦 owner tab
    -> 为当前 tab reserve target
    -> Project Session 执行原子 Save As publication
    -> 成功后 Workspace 原子切换 old/new registry mapping
    -> 保持 tab identity、Project、history、selection、playhead 和 task origin 不变
```

取消或 publication 失败释放新 reservation，旧 mapping/path/dirty/source file/target file 仍按 Project Session 原子性保持。Save As 不克隆 tab。旧 mapping 只在新 mapping commit 后释放，避免并发 Open 趁隙建立第二 owner。

### 9.5 Switch tab

切换不是 Project lifecycle operation：

1. Workspace 验证 target tab 仍存在且可成为前台；
2. 旧 tab runtime 撤销前台 monitoring/audio lease，Preview 立即停止声音并规范为最近稳定暂停位置；旧 decoder callback 即使迟到也不能重新获得输出权；
3. Workspace 提交 `current_tab_id`；
4. 新 tab 获得前台优先级，但不得自动恢复播放；
5. Qt tab host、Editor page、标题、Panel、状态栏和 global actions 从同一个 Workspace snapshot 切换投影。

任一 tab 的 Project、history 和 Project Runtime 均不因切换被销毁或重建。首版常驻策略下 Editor composition 同样不因切换重建；未来资源策略可以只回收/重新物化 View，并从该 tab 的 Runtime 与 View State 恢复。旧 Preview 内部若在撤销输出后报告清理错误，错误留在旧 tab；只要全局输出 lease 已失效，切换不等待 decoder/device terminal。

### 9.6 Close tab

关闭非当前 tab 的手势先将它选为 current，再进入相同流程：

1. 标记 target tab closing，阻止新的持久 mutation 和不在 allow-list 的命令；
2. 对该 tab 执行 dirty Save/Discard/Cancel；Save 失败或 Cancel 恢复 ready/current，不关闭其他 tab；
3. 若该 tab 是 active Export origin，提供等待 terminal、协作取消后等待 terminal、返回编辑；返回编辑撤销本次 close；
4. 先撤销所有可能写 Project 或投影 UI 的 callback 接受权，再协作停止/放弃 AI、media 和 Preview；
5. Export terminal 后释放 global slot；per-tab runtime 按 owner 顺序真实 teardown；
6. Project Session 完成本标签 close；
7. Workspace 原子删除 path mapping 和 tab record，选择右邻、否则左邻；最后一 tab 关闭后进入 Welcome；
8. Composition Root 断开 adapter/pump，并销毁该 tab 的 Qt Editor composition。

在第 7 步前 tab 始终存在并显示真实 closing/waiting/error。partial teardown 失败保留同一个 close transaction 和已完成步骤，不重关其他 tab，不把失败包装成成功。

### 9.7 Exit application / product window close

Exit 只属于 Workspace，不属于任一 Project Session。菜单 Exit、快捷键、标题栏、Alt+F4 和系统关闭最终都进入同一 Workspace transaction：

```text
建立 exit transaction，冻结 tab identity 集合和每标签相关 revision
    -> 汇总所有 dirty tab 与 active tasks，收集逐标签 Save/Discard 和全局任务决定
    -> 整体 Cancel：不开始 tab teardown
    -> 执行选择的 Save；任一失败则停止，所有 tab 仍存在，已成功 Save 的可保持 clean
    -> 处理 Export/AI/media 的 wait/cancel/abandon gate，等待真实安全边界
    -> Workspace 进入不可回退的 EXITING teardown 阶段
    -> 按 tab 关闭 runtime 和 Project Session，但暂不让窗口 terminal-close
    -> 所有 tab terminal 后 Workspace 提交应用业务终态
    -> 既有一次性 QMainWindow terminal-close capability 链关闭窗口
    -> post-close refresh/completion 后 Composition Root 最终 teardown
```

Discard 决定在最终 close 前只是授权，不立即销毁 Project。Export cancel intent、已经成功的 Save 或已经真实完成的任务不能在后续失败时假装回滚。进入不可回退 teardown 后若资源关闭失败，窗口保持可见并呈现 exiting/pending/retry，而不是返回一个看似完整可编辑、实际部分资源已关闭的状态。

## 10. Command routing 与 current-tab delegation

### 10.1 单一应用Router与per-tab owner delegation

长期采用两层结构：

```text
Qt QAction / Panel intent
        -> application-lifetime Workspace Command Router
             ├── application/workspace command handler
             └── fresh current_tab_id
                     -> exact tab state / owner port
                         -> Project Session / editing / Preview / Export owner
```

`WorkspaceCommandRouter`不缓存Project/runtime snapshot。每次新invocation从fresh Workspace/per-tab facts生成origin并只解析一次current；dialog/result/effect/continuation随后永久绑定该exact origin，不能在resume时重新解析current。per-tab边界只是稳定ProjectSession/runtime的state/owner port，不是第二Router或第二command bus。

旧“一应用一个document `CommandRouter`和一个`CommandStateCoordinator`”已经由唯一应用级`WorkspaceCommandRouter`与唯一私有projection owner替代。全局QAction registry只有一份，投影current tab与application-global gate的组合结果；每标签不再公开或构造独立Router。

### 10.2 命令作用域

| 作用域 | 代表能力 | target 解析 |
| --- | --- | --- |
| 应用 / Workspace 全局 | New、Open、Recent、Exit、Preferences、theme、About、Diagnostics、全局窗口命令 | 不属于单个 tab；需要插入位置时只读取 current tab 作为 UI anchor |
| 当前标签 | Save、Save As、Close、Undo/Redo、Timeline edit、Preview、Export Start/Cancel/Retry、当前项目 Panel action | 触发时 fresh 解析 current tab；零 tab 时结构化禁用 |
| 当前标签内焦点相关 | 文本/IME、Timeline selection edit、Source/Program transport、Media/Panel local action | 先确认 current tab，再解析该 tab 的 focus/modal/selection；焦点不能选择另一 tab |
| 长任务 allow-list | Export 期间继续 edit/undo/redo/save/tab switch/New/Open；阻止第二 Export；origin close/Exit 走专用流程 | 组合 application phase、global resource gate、target tab lifecycle 和 focus gate |

modal transaction 永久绑定发起 scope 和 tab identity。即使 current tab 因受控 UI 动作变化，dialog/continuation 结果也不能被重定向；产品可以在 modal 期间禁止切换，但不能依赖“现在仍 current”作为关联证明。

### 10.3 continuation 与 stale

每个 pending operation 的接受条件至少包含架构上的：

```text
scope + origin tab identity + project session identity
+ runtime generation + operation/job identity + purpose
```

精确字段留给 Contract。原则固定为：

- current tab 变化不改变既有 continuation target；
- per-tab close/save continuation 只调用 origin tab 的 owner；
- Workspace Exit continuation 是应用全局事务，内部显式引用多个 child tab，而不是借用 current tab；
- stale/unknown/consumed/cross-tab/cross-purpose 回调无副作用；
- Qt timer 只是唤醒，不是 token、超时或 owner 真相；
- 一个 tab 的 pending 不得全局禁用其他 tab，除非它占用明确的 application-global resource。

## 11. 长任务、per-tab runtime 与全局资源仲裁

### 11.1 Export single-slot + origin tab

P0 采用一个应用级 Export Slot arbiter，但不把 Export job state 复制到 Workspace：

```text
current tab Export Start
    -> Workspace Router 请求 application Export Slot
    -> slot 先授予绑定 origin tab/session/runtime + launch transaction 的 admission lease
    -> origin tab 的 ExportCoordinator 创建并拥有 frozen request/job/state/receipt
    -> lease 在同一启动事务中绑定 exact job identity
    -> terminal callback 经 identity 复核后释放 slot
```

arbiter 只拥有“谁可以启动”和“当前 slot 归谁”的事实；`ExportCoordinator` 继续拥有 job、progress、error、frozen request、receipt、cancel 和 close。slot acquisition、coordinator start 与 exact job binding 必须组成明确启动事务：lease 建立后即阻止第二次 Start；同步 start 在建立 active job 前失败才释放 lease；active job 一旦可能存在，job binding 必须由结构保证成功，若发生 composition 违约则保守占用 slot、记录诊断并协作收敛到 terminal，不能释放后允许第二个 job。PREFLIGHT/RUNNING/CANCELLING 期间 slot 持续占用；只有真实 terminal 才释放。

切换到 B 后，A 的 job 继续运行，slot 的 origin 不改变；B 的 Export Start 因全局 slot 被占用而禁用，但 B 的 edit/save/Preview 和普通 close 不被 A 的任务错误阻止。关闭 A 才触发 wait/cancel/return；关闭 B 不操作 A。任何旧 job terminal callback 必须同时匹配 origin tab、runtime generation 和 job identity，不能释放新 job 的 slot。

未来 P1 队列可替换单 slot 的 admission policy，但不能改变 task origin、frozen request 或 Project 非真相边界；本 Architecture 不设计队列。

### 11.2 Preview

每个 tab 持有独立 Preview runtime/state/generation。应用级 monitoring output arbiter 只允许 current tab 获得可听/可见前台输出 lease：

- tab 切出时先撤销输出 lease，再暂停到最近稳定位置；
- 撤销后的旧 PCM/frame 即使到达也因 output epoch/runtime generation 失效而丢弃；
- tab 切回时保持 paused，用户显式 Play 才重新取得 lease；
- close 先撤销 lease，再按现有 generation/epoch/cooperative close 规则释放 decoder/device；
- Source/Program 的详细 transport、EOS、range 和 renderer 留给 Monitoring Contract。

### 11.3 AI

AI 的 candidate、baseline、progress、error 和 apply authority 属于 origin tab runtime；应用级 AI scheduler 只负责并发/队列/资源政策。tab 切换不改变 origin。close 开始时先撤销 apply authority 和 callback acceptance，再请求协作 cancel 或标记放弃；远端无法立即停止时，迟到结果只能丢弃，不能复活 tab。只有通过 origin tab 的 Project mutation/history 接受路径才会改变 Core Project 和 dirty。

### 11.4 Media / thumbnail / proxy / cache

任务属于 origin tab 和 media revision；application scheduler 提供有界资源、current-tab 优先与后台公平性。切换可以降优先级、暂停或丢弃可重建结果，不能谎报 terminal。close 时先阻止结果 publication，再 cancel/abandon，随后释放 tab-local cache handles；共享 immutable cache blob 可以由 global cache owner继续存在，但索引接受权不能跨 tab 泄漏。

## 12. Callback acceptance、teardown 与失败模型

### 12.1 迟到 callback

每个 Project Runtime 拥有单调的 lifetime generation / acceptance epoch。异步请求在提交时捕获 tab、session、runtime generation 和领域 operation identity。回调只在下列条件同时成立时可提交：

1. Workspace 仍存在该 tab；
2. tab 仍指向同一 Project Session；
3. runtime generation 未被 close 或 replacement 失效；若结果要投影前台音视频，其 output lease / epoch 还必须匹配当前授权；
4. 领域 revision/job/request identity 仍匹配；
5. owner 当前状态允许该结果。

Qt object 存活、weak reference 可用或 tab 恰好 current 都不是充分条件。close 的第一步必须先关闭 acceptance gate，再发送 cancel；因此取消和销毁之间到达的结果也不能写 Project、session state 或新 Widget。

标签切换只撤销旧标签的前台 output lease / epoch，不失效整个 Project Runtime generation；否则后台 AI、media、thumbnail 与 Export 就会被错误取消。只有需要向前台设备或 View 投影的旧音视频结果随 switch 失效，其他后台结果仍按其领域 identity 在原标签内接受。

### 12.2 Per-tab teardown 顺序

```text
tab command admission closed
    -> callback acceptance / foreground output revoked
    -> settle global leases bound to this tab（active slot 保持占用直到真实 terminal）
    -> stop UI observation pumps and disconnect effect/result adapters
    -> AI/media/thumbnail cancel or abandon
    -> Export coordinator close（仅在 job terminal 后）
    -> Preview cooperative close
    -> editing/runtime release
    -> Project Session close and path registry unregister
    -> remove tab record
    -> destroy any materialized Qt Editor composition and discard per-tab View State
```

现有 `DocumentSession` 所验证的 `export -> preview -> editing/document release` 次序和 partial-close retry 测试向量必须保留，但不要求继续由该类执行。上表在其外层增加 acceptance revoke、global lease 和 Qt adapter 步骤；后续 Contract 必须选择一个精确顺序并保持相同行为，不得让 Qt adapter 的 `close()` 取得 coordinator 关闭权。

### 12.3 Application teardown 顺序

所有 tab 都 terminal 后：

1. Workspace 停止创建新 tab/任务；
2. 关闭非窗口所需的 global schedulers、cache handles 和 recovery flush；
3. Workspace 提交应用业务终态；
4. 外层 Router 产生 terminal close effect；
5. 既有 `_QtWindowCloseController` 一次性 capability 让 matching `closeEvent` accept；
6. native port 返回，fresh command projection 和 effect completion 完成；
7. Composition Root 再关闭 shell effect driver、continuation/result driver、bridge、registry、close controller、window 和剩余 application owners。

`QMainWindow.closeEvent` 始终不读 dirty、Project 或 task，不同步销毁 pipeline；`WA_DeleteOnClose` 继续禁止。

## 13. Composition root 的创建、注入与销毁

### 13.1 应用创建

最小创建顺序：

1. 建立 storage/path identity、settings/recent/recovery/diagnostics、resource scheduler 和 Export Slot 等 global owners；
2. 建立 Workspace owner 与 Workspace Command Router；
3. 建立 Qt Product Window 的空 shell、Welcome、tab host、application theme 与 global command surface；
4. 建立唯一 native close controller / shell effect pipeline，并绑定精确 window；
5. 首次真实 Workspace snapshot 投影后才显示窗口。

零 tab 时没有虚假 Project Session/runtime/editor page，Welcome 可见。

### 13.2 Tab 创建

Composition Root 对每个成功候选显式建立一个 bundle：

```text
stable tab identity
    + Project Session
    + per-tab command state / exact owner port / interaction context
    + Project Runtime and domain adapters
    + per-tab Qt-independent View State
    + optional materialized Qt Editor Composition
```

bundle map 以 tab identity 为 key，而不是以 current index、path string、Project ID 或 QWidget pointer 为 key。Project Session、Project Runtime 与 View State 随标签稳定存在；Qt Editor Composition 是否当前物化由资源策略决定。所有依赖显式注入；Panel/View 不通过 service locator 查找 current Project。

### 13.3 Qt 创建/销毁层级

```text
QMainWindow（应用窗口，单实例）
└── Central Page Host
    ├── Welcome Page
    └── Workspace Editor Page
        ├── Project Tab Host / Tab Bar
        └── Materialized Tab Page × 0..N
            └── Editor Composition
                ├── Media / Source / Program / Auxiliary views
                └── Timeline view
```

QMainWindow 只拥有当前物化的 Widget 树和 closeEvent seam。Workspace tab host 只投影 tab IDs/order/current。Editor Composition 只拥有本标签 live Widget、adapter、focus observation 和呈现缓存；其销毁不删除 Project Session、Project Runtime 或 View State。Panel/View 只能通过注入的本标签端口发送 intent；任何“查询 current tab 再找 Project”的 Widget 级全局访问都被禁止。

第一版面向约 3 个标签，可以为简单性常驻每标签 Widget；这是实现策略，不是架构不变量。未来若性能证据要求回收后台 View，可以在稳定 tab/runtime owner 下销毁并重建 Qt Editor Composition，但必须恢复 selection、playhead、任务投影和 per-tab View State，且迟到 callback 仍按原 runtime identity 归属。

## 14. v0.12 foundation 的复用、重划边界与替代

### 14.1 必须复用的语义与测试向量

本节的“复用”不承诺保留任何现有类、私有模块或对象图。实现可以包装、拆分、改名或重写；必须继续通过等价或演进后的测试证明：

- Core Project是工程真相，当前Core semantic snapshot提供完整dirty baseline，storage publication原子且失败不污染工程；旧`ProjectSnapshot`只保留历史迁移含义，UI、播放器、缓存和导出进度永不成为Project真相；
- 精确 `Time` / `FrameRate` / `TimeRange`、半开区间、Track/Clip、stream binding、presentation offset、display transform、A/V link 与跨 Track 原子编辑原则继续由 Core/Project Contract 拥有；字段、类和 Project JSON 可以版本化演进，不能退回 float 时间或丢失这些语义；
- 一个工程拥有一条确定、原子的线性history，undo/redo、saved baseline和stale guard不丢失；当前已由每标签`ProjectSession`统一拥有graph与ProgramSettings事务/history，旧`TimelineEditSession`不再是产品owner；
- Timeline与当前唯一Sequence都是可审计节目结构；AI与手动move/trim/split/delete等修改进入同一结构和线性history，selection/playhead可以是session state，但不能只存在于QGraphicsItem；多Sequence仍非当前目标，现有类结构也不是永恒边界；
- 单工程Save/Save As、session/operation identity、失败回滚和partial-close retry语义不回归；当前由ProjectSession/Workspace执行，旧`DocumentSession`类不在产品调用方；
- fresh target/snapshot、typed dialog/result/effect、owner identity、stale无副作用和continuation token不复用；当前由唯一`WorkspaceCommandRouter`执行，旧`CommandRouter`已从产品路径删除；
- Preview 精确时间、generation/device epoch、迟到 callback 拒绝和 cooperative close；当前 `AVPreviewCoordinator` 可以作为 per-tab Program playback 基础或进一步拆分；
- Export unique job、frozen request、progress/cancel、terminal gate、receipt 和原子输出；当前 `ExportCoordinator` 可以在 per-tab owner 下演进；
- QAction单一identity、native dialog、shell effect pipeline、terminal-close capability，以及Qt不成为业务真相；当前真实入口已经是多标签`WorkspaceWindow`，旧ProductShell对象图只保留历史含义；
- Simple Plan Compiler 可以保留、升级或替换为一种 AI 输入渠道，但 AI 结果必须落入合法、可审计、可继续编辑的 Core Project；candidate 必须绑定 origin project、baseline 和 revision，只有 Accept 才能以一个统一 history 事务修改工程，stale candidate 不得静默 rebase，Qt、聊天记录和远端任务状态都不是工程真相。

### 14.2 已完成的owner迁移

- `DocumentSession`的application singleton职责 -> 当前每tab唯一ProjectSession；旧类产品引用为零；
- `TimelineEditSession`的单编辑入口history职责 -> 当前每工程统一Project history；graph与ProgramSettings共享transaction/history；
- `_CommandContextProvider` / current-only runtime bundle -> 当前每tab稳定Runtime与Qt `_TabRuntime`；旧provider产品引用为零；
- 旧Command Router/CommandStateCoordinator -> 当前唯一application WorkspaceCommandRouter、唯一projection owner与per-tab exact owner port；
- New/Open：旧DocumentSession document switch -> 当前Workspace新tab transaction或重复canonical path聚焦；
- Exit：旧DocumentSession terminal -> 当前Workspace aggregate terminal与QMainWindow terminal-close exactly-once；
- Export：per-session active gate -> per-tab coordinator + application single-slot arbiter；
- ProductShell Editor：旧单一Widget集 -> 当前WorkspaceWindow tab host + per-tab View/runtime identity与Editor composition；
- Media/Export Panel transient owner：窗口单例 -> 属于各自 Editor/tab 的视图状态，application theme 仍全局；
- continuation driver：一个 current document token -> 明确 origin scope/tab 的调度。

### 14.3 不再投资的旧目标边界

这里的“直接抛弃”表示不再作为目标架构继续投资。架构接受时，已经公开的API和仍描述当时行为的Contract必须在后续Contract中明确迁移、不能静默删除；当前迁移结果由Workspace详细Contract、代码和契约测试记录：

1. **应用只有一个 active Project**：抛弃 `Application = 一个 DocumentSession = 一个 Project`；Workspace 管理多个 per-tab Project Session。
2. **New/Open 替换当前工程**：作为产品行为抛弃；以后创建新标签或聚焦同路径已有标签，不关闭当前工程。旧 switch 算法最多拆出候选准备、原子 publication 和失败回滚语义。
3. **DocumentSession 代表整个应用生命周期**：抛弃 application singleton、application Exit owner、唯一 application terminal `CLOSED` 和全应用 New/Open owner；只保留单工程语义与迁移证据，类可替换。
4. **全应用只有一个 current-only runtime bundle**：抛弃新 READY 清除旧 bundle 的目标；每标签保留稳定 Runtime owner，切换不替换其他标签 runtime。
5. **一个 document Router 同时统治应用和工程**：抛弃 current document 重定向 continuation、全应用唯一 document continuation 和单工程 Router 完成 Exit；保留 fresh/typed/stale/token/owner 校验语义并采用两层路由。
6. **一组 Timeline/Preview/Export Widget 代表所有工程**：抛弃共享固定编辑器对象图；保留 QMainWindow 壳、Welcome、menu/toolbar/status host、theme、closeEvent seam 和窄 owner 原则。允许按标签物化或重建 View，不允许共享 Widget 成为会话真相。
7. **session-only Canvas**：当前横/竖选择 owner、相关私有接线和测试不再是目标 foundation，可以整体丢弃；最多保留横/竖 preset 的产品含义。正式 Canvas 必须由后续持久 Sequence/Program 设计进入 Project、dirty、history、Save/Reopen，并由 Preview/Export 共同消费。
8. **active Export 阻止整个应用操作工程**：抛弃 A 导出时阻止 New/Open 或关闭 B、切换后改变 task owner、Workspace 复制 job state；保留 per-tab Export job 语义并增加 application single-slot。
9. **单工程 `CLOSED` 等于窗口可以关闭**：抛弃；Workspace 必须先聚合全部标签 dirty、Save/Discard 与 Export/AI/media 任务，全部安全后才授予 QMainWindow terminal close。
10. **旧 E、E2b2d2c3f1 和旧 v0.12.3 composition 顺序**：取消“先组装单工程 ProductShell -> 唯一 observation pump -> session Canvas 接 Preview/Export -> 最后考虑多标签”的目标；已有私有 foundation 只能按本节语义拆件取用，旧接线目标不再存在。
11. **Qt 只能做轻量、非专业 NLE**：抛弃产品能力上限；Qt 可以承载专业产品 UI，但仍不能拥有 Project、Timeline、history、任务或节目语义。

旧 v0.12 Plan 继续保留这些历史事实，用于解释现有 Contract/代码为何如此，不再授权继续完成旧单活动 composition、E/E2b2d2c3f1 或旧 v0.12.3 顺序。

## 15. 后续批次消费的接口边界

### 15.1 Workspace Contract

当前[`Workspace Lifecycle / Command Delegation Contract`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)已经消费tab identity/order/current owner、canonical registry/reservation、New/Open/Save As/Close/Exit transaction、command scope、global task lease、continuation origin与stale/teardown规则。它不得把Markdown API地图当manifest，也不得顺手设计Project JSON/Core字段。

### 15.2 Sequence / Program Architecture

当前Sequence/Program模型已经把ProgramSettings和唯一Timeline graph放入每标签Core Project；Workspace只选择tab，不拥有Program真相。per-tab Project Runtime可以持有未来evaluator/cache，但不能把Monitor、Canvas selector或Export preset变成节目真相。Program Semantic Evaluation与多Sequence继续非目标。

### 15.3 Monitoring Contract

Monitoring Contract 消费 per-tab runtime、foreground output lease、switch pause/stable-position、close acceptance revoke 和 runtime identity。它可以设计 Source/Program transport、EOS/range 等详细行为，但不能改变 Workspace current owner 或把 Qt player state写入 Project。

### 15.4 Export / AI / media Contract

这些领域分别消费 global admission policy + origin tab binding。全局 scheduler 不复制领域 task state；per-tab owner 不绕过全局并发限制。任何 apply/publication 都必须重新验证 origin tab/session/runtime/revision。

## 16. 架构验收场景

下列场景继续作为完整架构验收矩阵；当前Workspace/Qt聚焦测试已覆盖本批要求的多标签、保存/关闭/退出、exact-origin delegation、Preview foreground-loss与active Export隔离。本次状态回写不代替独立验证证据；本批完整自动门及正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`：

1. A、B 同时打开，反复切换不替换、不重建、不重置任一 Project/history/runtime；首版常驻 Editor 时也不得误重建。
2. 再次 Open A 的同一 canonical path、symlink 或 hardlink alias 时聚焦 A，不创建第二个写会话。
3. A Save As 到 B 的 path 时在 publication 前拒绝，并能聚焦 B；A/B 均不变。
4. A dirty、B clean，关闭 A 的 Cancel/Save failure 不影响 B；A 成功关闭后按右邻/左邻规则选择。
5. A 启动 Export 后切 B，job 继续显示 origin A；B 可 edit/save，但第二个 Export 被 application slot 拒绝。
6. Export 中关闭 A 可以返回、等待或协作取消；terminal 前 A 仍存在，B 永不被误关。
7. A Preview 正在播放/缓冲/seek 时切 B，A 立即静音并暂停稳定位置；B 不显示 A frame，切回 A 不自动播放。
8. A close 后迟到 Preview/AI/media/export callback 因 tab/session/runtime/job identity 失效被丢弃，不能污染 B 或复活 A。
9. Exit 聚合多个 dirty tab 和任务；整体 Cancel 不 teardown，Save failure 保留所有 tab，已成功 Save 的 tab 可保持 clean；全部安全后才关闭窗口。
10. Save/Undo/Delete/Play/Export Start 只作用 fresh current tab；Exit/theme/About 等 application command 不属于任一 tab；文本/IME 和当前 tab focus precedence 稳定。
11. 隐藏 Export Panel 不取消 job，隐藏/切换 Editor 不销毁 runtime；重新显示仍投影同一 owner。
12. QWidget、QGraphicsItem、QAction、current index 或 Preview pixmap 被销毁/重建时，Project/Workspace/task truth 不改变；重新物化 View 后 selection、playhead、任务投影和约定的 per-tab View State 从正确 owner 恢复。

## 17. 限制、风险与待后续决定

- canonical path 对网络卷、不可取得 file identity、跨平台大小写、symlink/junction/hardlink 的精确算法必须由 Contract 和平台测试锁定；本批只固定结果和 owner。
- 旧`DocumentSession` / `CommandRouter` Contract只保留历史迁移证据；当前Workspace详细Contract、代码和契约测试已经完成owner切换。本文仍不能代替代码`__all__`、详细Contract或API Map成为当前可调用API清单。
- 每标签稳定 Runtime 增加 decoder、cache 和任务 owner 数量；首版约 3 tab 常驻 Widget 还会增加 QObject 数量，需要真实性能验收。未来可以回收并重建 View 或在稳定 Runtime owner 内暂停可重建重资源，不能销毁 per-tab owner identity 或业务/session 状态来规避正确性。
- 当前 ExportCoordinator cooperative close 仍可能被第三方长期阻塞；Workspace 必须诚实保持 waiting，进程隔离需另行 ADR。
- 当前Workspace/Qt已实现Preview foreground-loss暂停和exact-origin teardown retry；全局输出lease如何适配QAudioSink/device owner、稳定位置如何覆盖BUFFERING/SEEKING等详细transport语义仍留给Monitoring Contract和技术验证。
- ProgramSettings与完整Canvas已经持久化并进入统一Project history；Source/Program evaluator与Export program evaluation仍未完成，不能把Workspace层接线写成Program Semantic Evaluation完成。
- 本文不改变 `OPEN-041`，也不授权新的第三方依赖、public API、Contract 或实现。
- Preview/Export既有Workspace接线证据不改变长期owner；v0.4-only Media Admission reset已经Accepted并已完成本批原子实现及最终人工门，已提交为`21c54e4`。完整Media管理仍未完成。

## 18. v0.4-only Media Admission的Workspace边界（Accepted）

- Workspace Open只接受`movix.project.v0.4`；删除legacy decision/continuation/migration和schema fallback，不建立第二Open owner。
- 删除`ACCEPT_CURRENT_MEDIA`及其command、continuation、coordinator、轻量Media Panel/Recheck入口、Panel动作与Project事务。正式 Media Import 已由独立 Review 与 `MEDIA_IMPORT` Project transaction 接入；当前 Strict Relink 已由 Media Panel observation、唯一 ObservationOwner、Router 与 `ProjectSession` transaction 接入；Replace、Source Monitor和完整Media Panel仍是后续不同产品流程，正式Strict Relink GUI验收为`DEFERRED`。
- 每标签仍只有一个`ProjectSession`、一个media observation owner投影和一套Preview/Export runtime；current tab、Qt Widget或Panel不拥有第二份baseline、observation或admission truth。
- observation/preflight不改变Project/history/dirty/revision；只有正式Import/Replace等editing Project transaction经`ProjectSession`提交时推进。Relink不重置expected baseline。

这些变化必须与v0.4-only reader/writer、全部consumer和旧路线删除同一原子changeset完成。本文不授权实施，也不改变Workspace、path registry、Close/Exit、global Export lease或exact-origin command delegation的Accepted架构。
