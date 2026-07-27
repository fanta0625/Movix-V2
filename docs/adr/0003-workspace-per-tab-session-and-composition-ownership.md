# ADR-0003：Workspace、per-tab session 与 Composition owner

- 状态：已接受；2026-07-27 经战略总对话审核
- 日期：2026-07-27
- 实施授权：无
- 适用范围：Movix v2 路线 B 的单窗口多工程 Workspace、命令委托、任务归属和 Qt composition
- 相关文档：`docs/architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md`、`docs/product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`、`docs/app/DOCUMENT_LIFECYCLE_V0_1.md`、`docs/app/COMMAND_ROUTING_V0_1.md`

## Context

产品负责人已经确认路线 B：先建立多工程标签、per-tab project session/runtime 与 current-tab command delegation 的专业产品骨架，再沿此骨架交付功能。当前 v0.12 foundation 则建立在以下单活动工程假设上：

- 一个 `DocumentSession` 拥有一个 active Project；New/Open 关闭旧 child 并替换 session；
- 一个 `_CommandContextProvider` 只保留当前 session 的一个 runtime bundle；
- 一个应用生命周期只创建一个 document `CommandRouter` / `CommandStateCoordinator`；
- ProductShell 只有 Welcome/Editor 两页和一组 Preview/Timeline/Export Widget；
- active Export 阻止当前 New/Open/Close，Exit 只处理一个 document；
- Portability 历史定位限制 Qt 不扩张为专业 NLE。

这些 foundation 的保存原子性、dirty/history、stale、Preview generation/epoch、Export frozen job 和 terminal-close capability 已有价值，但单活动聚合方式与已锁定的 Workspace Requirements 直接冲突。

## Decision

采用“**应用级 Workspace 聚合多个独立 per-tab Project Session、Project Runtime 和 Qt Editor Composition**”方案。

具体决定为：

1. Workspace 是标签集合、顺序、current tab、canonical project path registry、New/Open/Close/Exit transaction 和应用级任务仲裁的业务 owner。
2. 每个标签拥有独立 Project Session。保留当前 `DocumentSession` 已验证的单工程事务语义和测试向量，但不要求保留该类；它可以包装、拆分、重写或改名，且不再代表整个应用或负责多标签 Exit。
3. 每个标签拥有长期稳定的独立 Project Runtime owner，包括本标签 editing/selection/playhead、Preview、Export/AI/media runtime、command context 和 callback acceptance generation。重资源可以在该 owner 内受控暂停或重建，但标签切换不能替换另一个标签的 runtime identity/state。
4. 当前 `_CommandContextProvider` 的 bundle 校验思路可以复用为 per-tab runtime/context 语义，但不要求按 tab 保留原私有类，也不再在标签切换时替换唯一全局 bundle。
5. 命令采用两层路由：application-lifetime Workspace Router 处理全局命令和 fresh current-tab delegation；每标签 inner router 只处理本标签 owner。continuation 永久绑定 origin tab/session/runtime，不以当前标签重新定向。
6. P0 Export 由 application-global single-slot arbiter 限制并发；job/state/frozen request/receipt 仍由 origin tab 的 ExportCoordinator 拥有。切换标签不改变归属，关闭非 origin tab 不受阻止。
7. QMainWindow 只拥有当前物化的窗口与 Widget 树；Workspace tab host 只投影 Workspace。每标签拥有独立 View identity 与 Qt-independent restore state，Qt Editor Composition 可以物化、保留或重建，始终不持有 Project/runtime 真相。
8. 标签切换只撤销旧前台 Preview 输出、暂停稳定位置、提交 current tab 并切换投影；不关闭、不重建 Project Session/runtime。首版约 3 标签可以常驻 Widget，但这不是长期不变量；未来重建 View 必须恢复 selection、playhead、任务投影和 per-tab View State。
9. Application Exit 由 Workspace 聚合所有 dirty tabs 和任务，全部安全 terminal 后才使用既有 QMainWindow terminal-close capability。
10. Qt 可以承载专业 NLE 产品界面；可移植性约束的是 Core/Project/intent/task 语义和依赖方向，不是 Qt 产品能力上限。

上述角色名是架构术语，不构成 public API 登记。`DocumentSession`、`TimelineEditSession`、`CommandRouter`、`AVPreviewCoordinator`、`ExportCoordinator` 和 `ProductShell` 都不是必须永久保留的类；必须保留的是它们已经验证的领域语义、失败边界和测试证据。当前 `TimelineEditSession` 尤其不是未来 Project 级统一线性 history 的能力上限。

## Alternatives considered

### 将现有 `DocumentSession` 扩成多工程 application aggregate

拒绝。它会混合 Workspace、单工程持久事务、per-tab runtime、全局 resource policy 和 Exit；单标签 operation state 容易全局污染，current tab 也容易成为隐式 service locator。现有 New/Open 替换和 application CLOSED 语义需要实质改写，不能靠改名或增加 collection 安全完成。

### 只保留多个 Project model，标签切换时同时重建唯一 runtime / Widget 树

拒绝。销毁 runtime 会违反 per-tab Preview/selection/playhead/error、任务归属和异步接受域保留，以及后台 Export/AI/media 继续运行的产品底线；共享 Widget/runtime 还会放大 stale callback 和 UI 成为真相的风险。该拒绝不禁止只重建 View：在稳定 Project Session/Runtime 和 per-tab View State 下回收、重新物化 QWidget 是允许的资源策略。

### 一个全局 document Router 动态解析 current tab

不作为最终方案。它可以处理简单 current-tab 命令，但现有 continuation registry、单 active token 和 per-document revision 会与标签切换、后台 close、聚合 Exit 纠缠。选择外层 Workspace Router + per-tab inner router，把 application scope 与 project scope 明确隔离。

## Consequences

正向后果：

- 架构隔离单位与产品标签隔离单位一致；
- `DocumentSession`、Timeline history、Preview、Export 和 Router 已验证的单 session 语义与测试向量可以在 tab 内复用，具体类可以拆分或替换；
- current tab 不成为工程真相，后台任务仍可保留 origin；
- 全局资源限制可以独立演进，不复制领域 job state；
- Qt composition 可以扩展专业界面而不污染 Core。

代价：

- 需要新的 Workspace owner、canonical path registry、application task arbiter 和两层 command composition；
- 当前 Document Lifecycle、Command Routing 和 ProductShell foundation 必须版本化演进，不能直接声明已支持多标签；
- 每标签长期稳定 Runtime owner 会增加资源占用；首版常驻 Widget 还会增加 QObject 数量，需要后续性能预算和真实多标签验收，但可以在不丢 owner/state 的前提下重建 View；
- Exit、path reservation、Preview foreground output 和 global Export slot 都需要新的 Contract 与失败测试。

## Limitations

- 本 ADR 不定义公开 API、DTO、enum、错误码、continuation 字段或 canonical path 算法；现有公开 API 的迁移必须由后续 Contract 显式处理，不能据本 ADR 静默删除；
- 不决定 Program/Sequence/Canvas 持久结构、Monitoring transport、renderer、ExportPlan vNext、AI/媒体内部状态机或 P1 Dock；
- 不修改当前 Contract 或代码，当前运行行为仍是单活动工程；
- 不决定 `OPEN-041` 或 Interchange / Extensibility 候选。

## Replacement triggers

只有出现以下证据才重新评审，不在实现中静默偏离：

1. 稳定 per-tab Runtime owner 在已锁定约 3 标签软建议规模下，经过 View 重建、重资源暂停和有界调度后仍无法满足正确性与响应门槛；仅 Widget 常驻不足不触发替换本 ADR；
2. canonical path identity 无法在目标平台可靠阻止同一物理工程双开，且需要改变工程身份模型；
3. Export/AI 等全局 scheduler 必须跨进程持有任务，导致 application-local origin binding 不足；
4. 产品正式要求多产品窗口、跨窗口 tab 拖移或协作共享工程，改变 Workspace topology；
5. 需要反转 `movix.core/compiler/app/ui` 依赖方向或让 Qt 成为工程真相；该情况默认视为不可接受，必须先停止并进行新 Architecture/ADR。

## Verification obligations

后续 Contract 和实现至少证明：

- 多标签 New/Open、重复 path focus、Save As collision 和失败原子性；
- current-tab/focus/application command scope 与 stale delegation；
- Export single slot + origin tab、origin/non-origin close 和 Exit；
- Preview switch 静音/稳定暂停、late frame/audio/error 隔离；
- AI/media callback 在 close 后不可 apply/publish；
- dirty aggregate Exit、Save failure、整体 Cancel 与 terminal-close 顺序；
- Qt tab/current/widget 销毁不改变 Workspace/Project/task truth；View 重新物化后从正确 owner 恢复 selection、playhead、任务投影和 per-tab View State；
- 对被拆分或替换的 `DocumentSession`、`TimelineEditSession`、`CommandRouter` 等 foundation，证明原子保存、完整 dirty、线性 undo/redo、fresh/stale、typed result 和失败回滚测试向量得到保留或明确演进；
- 依赖扫描证明 Core/Compiler 不被 Workspace/Qt 反向污染。
