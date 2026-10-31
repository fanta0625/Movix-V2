# Movix v2 Workspace / Project 详细产品需求 v0.1

## 1. 文档状态与职责

- 状态：**R1a Workspace / Project 详细产品需求基线，已于 2026-07-24 通过战略审核；`DEC-PJM-TARGET-001`及已由`REVIEW-PJM-D1-005`接受的v0.3 Contract已同步第一代单Sequence/单graph、ProgramSettings与legacy迁移目标，相关能力尚未实现。**
- **Legacy Open / Save As wording superseded（001C2）**：本文件中与「普通 Open 支持受支持 legacy 内容」「legacy 输入不得静默迁移、后续保存按 Save As 路径处理」「canonical、legacy、recovered 标签都可 Save As」相关的旧文字（`DOC-002`、`DOC-008`、`WP-SC-006`），已由[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)的 v0.4-only cutover 取代：当前 Open 只接受 `movix.project.v0.4`；v0.1–v0.3 与 future schema 经 typed `ProjectFormatError(UNSUPPORTED_SCHEMA)` 失败，invalid JSON、缺失 schema 与 schema 类型错误分别经 `INVALID_JSON`、`MISSING_FIELD`、`INVALID_FIELD` 失败，均不创建 tab/session/path reservation；Save/Save As 只写 v0.4，app layer 已无 legacy reader/migration/source/continuation。本文其余非 legacy 产品要求仍是已审核基线。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md) 与 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。
- Recovery交接：[`RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md`](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) 已于2026-07-26通过战略审核，正式拥有Recovery触发、保留、Save/Close/Discard生命周期和Diagnostics/日志边界；本文只同步直接受影响的Workspace用户行为。
- 目标：细化第一代产品主窗口中的 Workspace、工程标签、前台命令作用域、保存/关闭/退出、任务隔离、恢复边界，以及第一代单一当前节目/Sequence 的用户行为。
- 非目标：不决定内部对象图、owner/manager/router/composition 形状，不修改公开 API、Project JSON、Core、app、Preview、Export 或 AI 技术契约，也不授权代码实施。
- 编号说明：本文使用 `WP-SC-###` 标识详细验收场景。这些编号不是新的 R0 Requirement，不改变、不重编号，也不计入 R0 的 122 条统计。

本文中的 R0 `LOCKED` 是已审核产品底线；`OPEN-018`–`OPEN-027` 与 `OPEN-039` 共 11 项 Workspace / Project 产品决定已经由战略总对话锁定并通过战略审核。这不授权 Architecture、Contract、composition、Plan 或代码实施，也不得由当前代码或 v0.12 历史计划反向改写产品决定。

## 2. 目标、边界与关键不变量

### 2.1 目标

第一代 Workspace / Project 体验应让用户能够：

1. 在零个工程时从 Welcome 新建、打开或访问最近工程；
2. 在同一产品主窗口中同时保留多个独立工程标签；
3. 始终知道哪个标签是前台交互上下文，以及命令、焦点和任务属于哪个工程；
4. 安全保存、另存、关闭单个标签或退出应用，不因多个 dirty 工程或活动任务丢失工作；
5. 保存并重新打开第一代唯一当前节目及其节目设置，使 Timeline、Program Monitor 与 Export 使用一致解释；
6. 在切换、关闭、失败、取消和异步完成时获得诚实、可恢复且不跨标签的反馈。

### 2.2 涉及领域与依赖边界

本文只定义用户可见行为及跨领域产品约束：

```text
Workspace / Project
    ├── 标签、前台上下文、页面与应用偏好
    ├── 每标签 Core Project、路径、dirty 与 history
    ├── 每标签 selection、playhead 与 Program/Canvas 投影
    ├── 每标签 Preview、Export、AI 与后台任务归属
    └── Save / Close / Exit / Recent / recovery 用户流程
```

Media、Timeline、Preview、AI 与 Export 的领域内细节仍由各自后续详细需求回答。本文只规定它们必须如何归属工程标签、如何参与切换/关闭/退出，以及哪些状态可以或不可以持久化。

### 2.3 不得破坏的不变量

- 一个已打开工程标签对应一个独立 Core Project；Core Project 是该标签的工程真相。
- 同一时刻恰好一个工程标签被选中，并成为唯一前台交互上下文；零标签时没有前台工程上下文。
- 标签集合、标签顺序和当前选中标签都不是单个 Core Project，也不进入单个 Project JSON。
- AI 与手动编辑作用于同一标签的同一个 Core Project，不得建立 AI 私有工程副本或 UI 私有工程真相。
- path、dirty、history、selection、playhead、节目/Canvas、Preview、Export、AI、错误和异步结果必须按标签隔离。
- 标签切换不等于关闭工程，也不得伪造任何任务已经取消、失败或完成。
- 关闭一个标签不得改变、关闭或清空其他标签的工程与任务。
- dirty 只反映可持久工程内容相对最近成功保存基线的变化；选择、播放位置、焦点、窗口布局和活动任务不制造 dirty。
- Save、Save As、关闭和退出只有在真实完成后才能报告成功；Save 失败或用户取消不得继续关闭对应标签。
- Preview 关闭不增加独立破坏性确认；active Export 不得被强杀、丢失状态或谎报终态。
- 旧标签、旧工程版本或已关闭标签的异步结果不得覆盖当前标签，也不得复活已经关闭的标签。
- 第一代只提供一个当前节目/Sequence；多 Sequence 从 P1 开始，不得利用当前 Core 容器能力提前暴露入口。
- 第一代节目设置属于可持久工程内容；Timeline、Program Monitor 与 Export 必须使用同一节目设置解释。
- UI、窗口、标签、播放器、缓存和任务状态都不是工程真相。

## 3. Workspace 与工程标签状态模型

### 3.1 产品主窗口页面状态

产品主窗口只有两个顶层页面状态：

| 标签集合 | 页面 | 用户可见内容 | 不得出现 |
| --- | --- | --- | --- |
| 零个标签 | Welcome | New、Open；P1 的 Recent/recovery 入口按实际能力诚实显示 | 空 Editor、demo Project、旧工程画面、失效 Timeline/Preview |
| 一个或多个标签 | Editor | 工程标签条、当前标签对应的专业编辑区域和任务状态 | Welcome 内容与 Editor 工程真相同时混合 |

第一个 New/Open 成功后进入 Editor；关闭最后一个标签后回到 Welcome。New/Open 的取消、失败或 pending 不创建空标签，也不改变既有页面和当前标签。

### 3.2 每个标签的产品状态

每个标签至少具有以下相互区分的用户可观察状态：

| 状态维度 | 用户可见投影 | 用户可以相信的含义 |
| --- | --- | --- |
| identity | 工程名、必要时的路径消歧、稳定标签位置 | 该标签仍指向同一个打开会话，而不是仅凭同名或路径猜测 |
| path/source | 路径提示、canonical/recovered 标识 | Save 的目标和 Save As 的必要性可预测 |
| dirty | `*` 或等价非颜色标记 | 仅表示可持久工程内容尚未成功保存 |
| lifecycle | ready、saving、closing/waiting 等短状态 | pending 标签仍存在，尚未被当作关闭成功 |
| tasks | Preview、Export、AI、media/thumbnail 等徽标或摘要 | 状态精确归属该标签，隐藏 Panel 不改变任务真相 |
| attention | 保存失败、离线、任务失败或 stale 候选提示 | 需要用户回到该标签处理，不是当前标签的错误 |

标签标题相同而路径不同的工程必须可区分。标签正文优先保持简洁名称；完整路径、source kind 和必要的父目录消歧可以通过 tooltip、辅助文字或标签列表提供。不得通过截断后完全相同的文本让用户猜测 Save 会写向哪里。

### 3.3 创建、选中、切换、排序与可见状态

- New/Open 只有在工程已完整准备且可以成为稳定打开会话后才创建标签；pending 过程不预占一个虚假空标签。
- New/Open 成功创建的新标签立即成为选中标签，并插入当前标签右侧；没有当前标签时成为第一个标签。
- 点击标签只改变前台上下文，不改变 Project、dirty、history 或任务终态。
- 标签切换提交后，窗口标题、Media、Timeline、Program Monitor、Canvas/节目设置、Export、AI、状态栏、菜单和工具栏必须在同一次可理解刷新中全部指向新标签。
- 用户可以拖动标签调整顺序；排序只改变 Workspace 会话状态，不改变任何 Project 或 dirty。
- 第一代不支持把标签拖出产品主窗口、拆成多个产品窗口或通过排序形成工程包含关系。
- 标签过多时可以滚动标签条或打开完整标签列表；任何打开标签都必须能被键盘和指针重新定位，不能因溢出永久不可见。
- 关闭非当前标签的手势必须先把它选为当前标签，再进入该标签的 Close 流程；不得在后台无上下文地执行 dirty 或任务确认。
- 当前标签关闭成功后，优先选择其右侧相邻标签；没有右侧时选择左侧相邻标签；取消或失败时仍选中原标签。

### 3.4 前台命令与焦点作用域

- 产品主窗口的菜单、Global Toolbar 和文档/编辑/播放快捷键只作用于当前选中标签。
- 命令触发时必须使用当前标签的 fresh path、dirty、history、selection、playhead、Preview 和任务状态；旧标签的可用态不是执行授权。
- 切换标签后，所有全局命令的 enabled、checked 和禁用原因必须重新投影；后台标签不得继续接收 Undo、Redo、Save、Delete、Split、Play 或 Export Start。
- 标签内部按钮只作用于其所在标签；点击后台任务徽标时先选中所属标签，再打开对应 Panel。
- Timeline 焦点只授权当前标签的 Timeline 命令；Preview 焦点只授权当前标签的 transport；Media 焦点不把 Delete 解释成删除 Timeline Clip。
- 文本输入、可编辑数值字段和原生对话框优先消费文本编辑快捷键；不得误触当前标签的 Timeline 或播放命令。
- modal 对话框必须明确绑定发起标签和一次用户事务。事务完成前即使界面收到其他切换意图，也不能把结果提交给另一标签。
- 快捷键尝试不可用命令时，反馈必须说明当前标签中的原因；不能静默执行后台标签，也不能用后台标签状态解释原因。

## 4. New、Open、Recent、Save 与 Save As

### 4.1 New

- New 先收集规范 `.movix` 目标、覆盖决定，并让用户显式选择第一代唯一 Sequence 的节目设置；用户取消任何必要步骤时都不创建文件或标签。
- 成功创建的是一个 clean 标签，并与既有标签并存；不得替换或关闭当前标签。
- New 成功前不存在可编辑标签，也不形成 recovery 候选；成功后已经存在规范 `.movix` 目标。产品不建立 Untitled、未命名或“先编辑后首次保存”的 Project 入口。
- 目标存在时必须独立确认覆盖；拒绝、路径失败、校验失败或保存失败时，既有标签集合、当前标签和目标文件保持不变。
- 新工程目标必须包含恰一个Sequence和一个由其排他拥有的Timeline graph，该Sequence自动成为当前节目；其ProgramSettings明确持久保存edit rate与完整Canvas。准确字段由[Project JSON v0.3 Contract](../formats/PROJECT_JSON_V0_3.md)冻结，但当前New和writer尚未实现该目标。
- 新工程建立失败不得留下可编辑的半标签或声称“已保存”的内存工程。

### 4.2 Open

- **[SUPERSEDED（001C2）]** 旧文字「Open 支持规范 `.movix` 与受支持 legacy 内容，最终以内容/schema 校验，不仅凭扩展名」已由 v0.4-only cutover 取代：Open 只接受 `movix.project.v0.4`；v0.1–v0.3 与 future schema 经 typed `ProjectFormatError(UNSUPPORTED_SCHEMA)` 失败，invalid JSON、缺失 schema 与 schema 类型错误分别经 `INVALID_JSON`、`MISSING_FIELD`、`INVALID_FIELD` 失败，均不创建 tab/session/path reservation。
- 完整加载成功后才创建或聚焦标签；损坏、不支持、取消或验证失败不创建标签。
- 媒体 offline 不阻止合法 Project 打开；受影响素材、Clip、Preview 和 Export 在所属标签内显示明确状态，不静默换用其他文件或流。
- **[SUPERSEDED（001C2）]** 旧文字「legacy 输入不得被普通 Open 静默迁移或覆盖；后续保存按 Save As 路径处理」与「第一代目标映射和legacy政策已冻结：v0.3合法输入…legacy单Timeline只通过显式exact intent迁移…」已由 v0.4-only cutover 取代：当前不存在 legacy Open，app layer 已无 legacy reader/migration/source/continuation。
- 系统双击、文件关联、单实例转发和安装注册属于 `DOC-010` 的 P2 / DEFERRED 边界，第一代开发闭环不得显示虚假的“已关联”。未来若从系统路径进入 Open，也必须复用本文校验、重复路径和失败规则。

### 4.3 Recent 与重复路径

- Recent Projects 是应用级路径历史，不是已恢复标签集合，也不进入 Project JSON。
- Recent 项必须显示足以识别工程的名称和路径；选择后完全复用 Open 的校验、重复路径和失败规则。
- 路径缺失时提供移除该项、定位文件或返回；不得创建 offline Project 标签来伪装文件已打开。
- Recent 的上限、排序和隐私展示属于应用设置细节；它不能绕过 Open 的 schema、dirty、重复路径或任务隔离边界。
- 同一规范路径已在标签中时，Open 和 Recent 必须聚焦已有标签，不得创建第二个可写会话。

### 4.4 Save

- Save 只保存当前标签，不遍历或顺带保存其他 dirty 标签。
- clean 标签的 Save 诚实反馈“没有需要保存的更改”，不制造 I/O 或 dirty 变化。
- Save 成功后才更新该标签保存基线并清 dirty；其他标签的 dirty、history 和路径不变。
- Save 失败保留当前内存工程、history、dirty、path、旧工程文件及可重试入口；错误只投影到所属标签和带标签名的全局通知。
- 失败后该标签保持**持久 attention**：标签标题带非颜色标记，标签 tooltip 与标题栏保存状态说明保存失败且仍有未保存更改，当前标签的状态栏说明不从超时中消失。切到其他标签不把失败转移过去，切回仍显示同一原因；下一次成功 Save/Save As 或关闭标签才清除。该 attention 是标签会话状态，来自真实 lifecycle 结果，不进入 Project/history/dirty，也不建立第二份保存状态 owner。
- 保存期间该标签的持久工程 mutation 必须被阻止或等待；其他标签仍可按各自状态继续工作。
- active Export 可以继续使用启动时冻结的输入；Save 不得把运行中 Export 伪装成使用了新保存版本。

### 4.5 Save As

- Save As 只处理当前标签，独立选择目标并独立确认覆盖。
- 成功后同一标签切换到新 path，保持该标签的打开身份、当前 Project、history、selection、playhead 和任务归属；Save As 不是克隆或新建第二标签。
- 取消或失败不切 path、不清 dirty、不改变源文件或其他标签。
- **[SUPERSEDED（001C2）]** 旧文字「canonical、legacy 和 recovered 标签都可以 Save As」已由 v0.4-only cutover 取代：legacy 标签不再存在；canonical 与 recovered 标签仍可 Save As，成功后新 `.movix` 成为该标签后续 Save 目标。
- Save As 目标若命中另一个已打开标签的规范路径，必须拒绝写入并提供聚焦该标签的动作；不得合并两个历史、替换另一标签或让两个标签写同一文件。

## 5. 每标签隔离矩阵

| 状态或能力 | 归属与切换行为 | 关闭后的边界 | 是否造成 dirty |
| --- | --- | --- | --- |
| Core Project | 每标签唯一工程真相；切换只改变前台投影 | 标签成功关闭后不可再由旧结果修改 | 持久内容变化时是 |
| path/source kind | 每标签独立；窗口标题和 Save 目标跟随当前标签 | Recent 可保留路径，但不是打开会话 | 否 |
| dirty/baseline | 每标签独立比较当前持久内容和最近成功保存 | 必须经本标签 Save/Discard/Cancel | 不适用；它是结果 |
| editing history | 每标签独立，Undo/Redo 只作用当前标签 | 关闭后丢弃；重开为空 history | history 自身不持久，回放结果可能造成 |
| selection/focus | 每标签会话状态；切回时可恢复该标签最近合法选择和焦点区域 | 不进入 Project/recovery | 否 |
| playhead/Timeline view | 每标签会话状态；切回时可恢复最近位置、滚动与缩放 | 保存重开不承诺恢复 | 否 |
| 节目/Canvas 设置 | 第一代属于当前节目的持久设置；切换读取各自保存值 | 保存重开必须恢复 | 是 |
| Preview | 位置、transport、frame、error 精确属于标签；旧画面/声音不得进入新标签 | 无额外确认，协作停止并释放 | 否 |
| Export | 请求、冻结版本、目标、进度、错误和 receipt 属于发起标签 | 按 `OPEN-026`；不得强杀或丢失状态 | 否 |
| AI | 请求、候选、基线、进度、错误和接受动作属于发起标签 | 关闭后结果不得应用或复活标签 | 仅接受结果造成的 Project 变化是 |
| media/thumbnail | 请求必须携带所属标签与媒体 revision；后台有界继续且当前标签优先，资源压力时可暂停或丢弃可重建结果 | 安全取消/放弃；迟到结果丢弃 | 检查/缩略图否；成功 relink 是 |
| 错误/通知 | Panel 错误留在所属标签；后台通知必须带工程名 | 标签关闭后不投影为另一标签错误 | 否 |

两个标签即使打开同名工程、引用同一路径素材或具有相同实体 ID，也不能共享 history、selection、playhead、任务 identity 或异步结果接受权。

## 6. 持久化分类

### 6.1 用户可理解的六类状态

| 分类 | 典型内容 | 保存/恢复规则 | dirty 规则 |
| --- | --- | --- | --- |
| 1. Project 持久内容 | Project identity/name、媒体引用与已确认 binding、工程级元数据、节目集合的持久容器 | 进入工程保存格式；保存重开恢复 | 变化必须造成 dirty |
| 2. Sequence/节目持久内容 | 第一代当前节目的 Timeline/轨道/Clip、edit rate、画布/栅格、音频节目设置及后续明确的节目属性 | 与 Project 一起保存；Program Monitor、Timeline、Export 读取同一设置 | 变化必须造成 dirty |
| 3. 每标签会话状态 | 标签打开身份、selection、playhead、焦点、Timeline scroll/zoom、临时 Panel 展开、未持久的查看状态 | 标签打开期间隔离；关闭或重启后可丢失，除非未来明确升级为应用设置 | 不造成 dirty |
| 4. 应用级偏好 | theme、产品主窗口 geometry/splitter、workspace 布局、Recent、最近目录、提示偏好 | 保存到应用设置；损坏时安全回默认；不进入任一 Project | 不造成 dirty |
| 5. Preview/Export/AI/background task 状态 | transport、frame、generation、导出 job/进度/receipt、AI 请求/候选、probe/thumbnail 队列 | 由运行时任务拥有；不伪装为工程保存内容；重启恢复范围需单独定义 | 不造成 dirty；接受结果后的 Project mutation另算 |
| 6. recovery 数据 | 可恢复的 Project 持久内容快照、来源标识、时间与最小候选索引 | 独立存放，不覆盖原工程；恢复后以新的 dirty、空 history 标签打开 | recovery 写入本身不改变当前 dirty；恢复标签初始为 dirty |

“Project 持久内容”和“Sequence/节目持久内容”是用户职责分类；详细字段层级和owner由格式/领域Contract拥有。当前目标v0.3 Contract已冻结唯一Sequence、ProgramSettings(edit rate +完整Canvas)及排他Timeline graph装配，但尚未实现。两类内容都属于可保存工程内容，并共同参与dirty。

### 6.2 明确不得混入 Project JSON 的状态

- 产品主窗口中的标签集合、标签顺序和当前标签；
- selection、playhead、focus、Timeline scroll/zoom；
- 产品主窗口 geometry、splitter、工作区布局和 theme；
- editing history、Undo/Redo cursor 和 dirty boolean；
- Preview transport/frame/error、Export/AI/background task、缓存与进度；
- recovery 索引、Recent 与最近目录。

应用偏好可以恢复窗口和 Workspace 外观，但不能借此恢复或改变 Project 内容。任务 receipt 或日志可以用于诊断，但不能成为工程真相或清 dirty 的依据。

### 6.3 第一代单一当前节目/Sequence

- 第一代每个工程标签只向用户暴露一个当前节目/Sequence；没有创建、删除、复制、切换或嵌套 Sequence 的入口。
- 当前节目承载第一代可编辑内容和节目设置；保存重开后内容与设置必须恢复。
- 第一代 Program Monitor、Timeline 与 Export 必须指向同一个用户可见节目；不得各自选择不同“main”对象。
- 多Sequence是P1。第一代目标Project内部也只能有一个Sequence和一个排他Timeline graph，不得把额外graph作为隐藏库存；未来多Sequence必须另行版本化设计。
- `DEC-PJM-TARGET-001`与v0.3 Contract已经冻结第一代Sequence/Core graph映射：exactly one Sequence + exactly one排他graph；legacy单Timeline只接受显式exact迁移，legacy多Timelinetyped阻塞且源文件不变。
- ProgramSettings已经冻结为edit rate和完整Canvas的持久唯一owner。当前Canvas foundation仍是session-only且不进入Project JSON，当前Core仍plural/main，writer仍为v0.2；这些是未实现差距，不是仍待设计的目标政策。
- New必须让用户在同一表单显式提供并保存第一代唯一Sequence的ProgramSettings（名称/位置、横竖画幅、常用精确帧率或自定义精确有理数、高级精确设置），唯一Sequence自动成为当前节目；表单有效时执行Create即确认，不再有独立确认步骤，edit rate也不再固定30/1。完整ProgramSettings必须来自用户输入，不得由媒体、窗口、session-only Canvas或上一次选择猜测。

## 7. 切换、关闭与 Exit 的产品行为

### 7.1 关闭和任务生命周期矩阵

| 用户动作/状态 | 必须先看到 | 任务行为底线 | 允许完成关闭的条件 | 决策来源 |
| --- | --- | --- | --- | --- |
| 切换普通标签 | 新标签明确成为前台 | 不关闭工程、不伪造取消；旧结果不得进入新标签 | 标签切换投影完成即可 | 无 |
| 切换 Preview 活动标签 | 新标签不得听见或看见旧标签输出 | 立即停止旧标签声音，暂停并保留最近稳定位置；切回后可以继续 | 不等待 Preview 终态来完成切换 | `OPEN-020` |
| 切换 Export 活动标签 | 后台标签显示任务归属和真实状态，前台显示自己的 Panel | 第一代全应用唯一 active Export 继续运行；切换不得伪造取消或终态，任务及状态始终归属发起标签 | 标签切换投影完成即可 | `OPEN-022` |
| 关闭 clean 普通标签 | 本标签名称和关闭目标 | 只关闭本标签；其他标签不受影响 | 本标签必要资源安全释放 | 无 |
| 关闭 dirty 标签 | 本标签 Save/Discard/Cancel | Save 失败或 Cancel 时保持打开；Discard 只授权本标签 | Save 成功或明确 Discard，且资源关闭完成 | 无 |
| 关闭 Preview 活动标签 | 不增加 Preview 专属确认 | 协作停止 Preview；关闭后无声音、画面或设备遗留 | Preview 真实关闭完成 | 无 |
| 关闭 active Export 标签 | 任务版本、目标、进度，以及“等待完成后关闭 / 协作取消后关闭 / 返回编辑” | 不强杀、不丢状态；等待真实完成或取消 terminal 后才能关闭，返回编辑则保持标签 | Export 到达对应真实 terminal，或用户返回编辑 | `OPEN-026` |
| 关闭 AI 请求标签 | 请求状态、是否已有未接受候选 | 阻止任何后续结果应用；取消可能只是“已放弃”，不能谎称远端停止 | 所有可能写 Project 的提交已阻断；迟到结果可安全丢弃 | 无 |
| 关闭 media/thumbnail 任务标签 | 仅在任务会延迟关闭时显示原因 | 可取消任务协作取消；不可取消的只读结果标记放弃并丢弃 | 不再持有必须由标签释放的资源 | `OPEN-021` |
| 关闭最后标签 | 本标签的 dirty/任务流程 | 与普通标签相同 | 标签真实关闭后进入 Welcome | 无 |
| 关闭产品主窗口 | 全部 dirty 标签和活动任务摘要 | 等同应用 Exit；不得绕过逐标签关闭权 | 所有标签获得明确处置且资源安全关闭 | `OPEN-019`、`OPEN-026` |
| 应用 Exit | 与关闭产品主窗口完全相同 | 不因菜单、系统关闭或快捷键入口不同而改变行为 | 最后才提交产品终态并关闭窗口 | `OPEN-019`、`OPEN-026` |

### 7.2 多 dirty 工程的共同底线

Exit 使用一个汇总列表列出全部 dirty 标签，并允许逐标签选择 Save 或 Discard；用户可以 Cancel 整体退出。该流程必须满足：

1. 每个 dirty 标签的名称、路径和 Save/Discard 决定可单独识别；
2. 用户可以取消整个 Exit，且未获处置的标签不得被关闭；
3. Save 失败时该标签保持打开、dirty 和可重试，Exit 不得继续到产品终态；
4. 已成功 Save 的标签可以保持 clean，但不因另一个标签失败而被错误关闭；
5. Discard 授权在最终关闭该标签前不等于立即销毁内存工程；
6. active Export、AI 或后台任务必须在同一 Exit 流程中显示其所属标签和真实状态；
7. 产品主窗口在 waiting/cancelling/closing 期间保持可见和响应，不能提前消失后在后台挂起。

### 7.3 失败、取消、stale 与恢复结果

| 结果 | 用户可观察要求 | 禁止行为 |
| --- | --- | --- |
| failed | 显示所属标签、发生事项、影响范围、稳定原因和 Retry/Save As/Relink/返回等可用动作 | 只写控制台、清 dirty、切错 path、覆盖其他标签错误 |
| cancellation requested | 显示“正在取消/已放弃请求”，直到真实 terminal 或明确的结果丢弃边界 | 把请求已接受写成“已取消完成” |
| cancelled terminal | 说明未提交哪些内容、是否保留旧文件/旧输出，并允许继续工作 | 留下半提交 Project 或误报成功输出 |
| stale | 说明结果基于旧工程、旧媒体或已关闭标签，不能直接应用；仍有标签时提供重新生成/重新检查 | 静默覆盖新编辑、改投当前标签、自动复活旧标签 |
| recovered | 以独立 dirty 标签打开，显示来源和“原文件未被覆盖” | 冒充原文件 clean、恢复 history/Preview/Export 任务 |

后台标签发生需要注意的失败时，可以显示带工程名的非模态全局通知和标签徽标；其详细错误仍留在所属标签。普通后台成功不应反复打断当前编辑，但 Export 完成等用户明确等待的结果可以显示带所属工程名的通知。

## 8. Recent、重启与 recovery 边界

- Recent、标签集合恢复和 recovery 是三件不同的事：Recent 是路径历史；标签集合恢复是应用会话重建；recovery 是异常退出后的 Project 持久内容保护。
- 标签集合绝不进入任何单个 Project JSON。第一代重启只保留 Recent Projects，不自动恢复上次标签集合。
- 启动进入 Welcome，并由用户从 Recent 或普通 Open 选择工程；Recent 路径失效按 Open 失败规则处理，不批量制造空标签。
- recovery 继续作为独立机制，不能自动覆盖原工程，也不能让损坏候选阻止 Welcome 和普通 Open。
- recovery 候选显示来源工程、快照时间、与最近成功保存的关系，以及 Recover/Discard/Details 等明确动作；触发、保留、预算和清理由[`Recovery / Diagnostics正式基线`](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)与已锁定`OPEN-013`拥有。
- Recover 创建新的打开标签、空 history、dirty 状态和明确 recovered 标识；原文件不被覆盖，首次 Save 必须避免静默写回来源路径。
- Save或Save As成功后只保留最新一个已被新保存基线覆盖的候选7天，归入“已保存安全副本”；正常clean Close后仍可从该分组找到，但不显示异常恢复警报。
- 明确Discard dirty标签或Exit中的Discard时，用户必须在“删除本标签recovery”和“保留最新候选7天”之间明确二选一，不预选危险删除；选择保留后归入“你曾明确放弃的编辑”且不自动打开，选择删除后不再显示。
- 应用异常退出时，Preview、Export、AI 和后台任务状态不作为恢复工程内容；重启后不得把中断任务显示为成功或继续运行。

## 9. 标签数量、资源压力与跨标签边界

### 9.1 资源压力的诚实反馈

- 第一代采用同时打开约3个标签的软建议，不设置硬上限；该数值来自`OPEN-012`锁定的A基础专业规模与R1k基线。R1a仍不把数量写成schema或强制限制。
- 超出建议规模时，提示必须说明这是资源建议而非禁止打开，并说明当前影响和用户可采取的动作；用户仍可继续打开标签。
- 后台缩略图/媒体检查有界继续且当前标签优先；资源压力时允许暂停任务或丢弃可重建结果，但必须显示受影响标签、真实状态和恢复方式。与Preview、Export、AI、proxy、filmstrip、waveform、scope及analysis竞争时，统一服从`OPEN-077`锁定的固定前台优先和后台公平性政策。
- 第一代全应用最多一个 active Export；切换标签后继续运行并保持原标签归属。P1 队列或多任务另行设计。
- 产品主窗口必须保持响应，迟到结果遵守 stale 隔离；资源政策不能造成 dirty 丢失、错误关闭、保存错误或跨标签状态混合。

### 9.2 跨标签复制和拖放

- 标签排序拖动仅改变标签顺序，不是跨工程拖放。
- 第一代不支持把 Asset、Clip、Timeline 或 Sequence 从一个标签复制、粘贴或拖放到另一个标签；不得提供似乎可用的跨标签 drop target、Copy/Paste 或“移动到工程”入口。
- 同一媒体文件可以由用户在两个工程中分别导入；这不意味着共享 Core Asset identity、binding、history、relink 或缓存真相。
- 未来若纳入跨标签操作，目标工程必须形成自己的合法实体与单独历史事务，失败时两个 Project 都保持原子；源工程实体 ID 不能被静默当作跨工程 identity。

## 10. P1 Workspace 与多 Sequence 后续边界

### 10.1 第一代基础 Workspace

第一代 P0 必须稳定呈现工程标签、Media、Source/Program Monitoring、Timeline、状态和交付入口，但不要求在 R1a 决定自由 Dock、浮动窗口或布局对象图。基础布局必须保留后续扩展空间，且布局变化不改变 Project、dirty、history 或任务真相。

### 10.2 P1 专业 Workspace

- `WS-001` 已锁定专业工作区属于 P1 产品方向；首次 P1 采用受控 Dock 与内置工作区预设，不承诺任意多窗口 topology。
- 工作区布局和当前工作区属于应用级偏好，不是 Project 内容，不造成 dirty。
- Audio、Color、Effects 等工作区只能重组已经存在且有真实能力的 Panel；不得用空 Panel 或 disabled 菜单伪装专业能力。
- 切换工作区不得切换工程标签、Program/Sequence、playhead 或任务 owner；它只是当前标签内容的视图组织。
- 工作区恢复失败应回到安全基础布局，不得阻止工程打开。

### 10.3 P1 多 Sequence

- `SEQ-001` 的多 Sequence 从 P1 开始：届时用户可创建、命名、切换和保存多个节目，且一个节目编辑不会改变另一个节目。
- `SEQ-002` 的嵌套/compound 等复杂节目组织是 P2，不随 P1 多 Sequence 自动进入。
- P1 设计必须先决定 Product Sequence 的长期模型、当前 Sequence 的会话/持久边界，以及它与 Core Timeline、Preview、Export、AI 和 history 的关系。
- 第一代单节目工程必须能迁移或解释为 P1 模型，但 R1a 不选择迁移字段或 schema。

## 11. Workspace / Project 稳定决策记录

`OPEN-018`–`OPEN-027` 共 10 项，另加 `OPEN-039`，合计 11 项。决策 ID 保持不变，但下列结果已经由战略总对话锁定，不再作为待用户决定事项。

| 决策 ID | 已锁定结果 | 仍未解决的技术或后续边界 |
| --- | --- | --- |
| `OPEN-018` | 重复规范路径时聚焦已有标签，不创建第二个可写会话；Save As 命中另一已打开标签时拒绝并提供聚焦 | 规范路径、别名和 hardlink 的识别由后续 Architecture/Contract 设计 |
| `OPEN-019` | Exit 使用 dirty 标签汇总列表，允许逐标签 Save/Discard，整体可 Cancel；失败标签保持打开 | 不决定对话框对象、continuation 或 composition |
| `OPEN-020` | 切换标签时旧 Preview 立即停止声音、暂停并保留最近稳定位置，切回后可以继续 | buffering/seeking 期间如何取得稳定位置由 Preview 详细需求与 Contract 设计 |
| `OPEN-021` | 后台 media/thumbnail 有界继续且当前标签优先；资源压力时可暂停或丢弃可重建结果，并诚实显示状态和恢复方式 | 量化负载与可观察优先顺序服从[Performance / Proxy / Cache R1k基线](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)及`OPEN-077`；线程、worker和调度算法仍待Architecture |
| `OPEN-022` | 第一代全应用最多一个 active Export；切换标签后继续运行并保持原标签归属 | P1 队列或多任务另行设计 |
| `OPEN-023` | 第一代重启只保留 Recent Projects，不自动恢复上次标签集合；recovery 保持独立 | Recent 数量和排序仍由应用设置细化；recovery政策由[Recovery / Diagnostics正式基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)与`OPEN-013`锁定 |
| `OPEN-024` | 第一代采用软建议且不设标签硬上限 | `OPEN-012`已把约3个同时打开标签锁定为A基础专业规模软建议；超出仍可继续并说明具体影响和动作 |
| `OPEN-025` | 第一代不支持跨标签复制或拖放 Asset、Clip、Timeline/Sequence；标签排序拖动不受影响 | 未来若纳入，仍需设计实体 identity、history 和失败原子性 |
| `OPEN-026` | 关闭 active Export 所属标签时提供等待完成后关闭、协作取消后关闭、返回编辑；真实 terminal 前不谎报完成 | 等待期间可操作范围和失败后的自动关闭政策仍需生命周期设计 |
| `OPEN-027` | 首次 P1 专业 Workspace 采用受控 Dock 与内置工作区预设，不承诺任意多窗口 topology | 首批 Panel、用户自定义和多显示器范围由 P1 详细需求决定 |
| `OPEN-039` | New时显式选择并保存第一代唯一Sequence的ProgramSettings；它包含edit rate与完整Canvas，唯一Sequence排他拥有唯一graph并自动成为当前节目 | v0.3字段/schema、单Sequence/单graph装配及legacy迁移政策已冻结但尚未实现；PJM-I1仍须独立授权 |

## 12. 当前来源冲突与待后续设计问题

| 冲突 | R1a 产品要求 | 当前来源/实际行为 | 本任务处理 |
| --- | --- | --- | --- |
| 多工程标签 vs 单活动会话 | 多个标签并存，每个独立 Project，New/Open 新增或聚焦 | `DocumentSession` 只拥有一个 active Project；New/Open 走替换和旧 child close | 显式记录；不决定每标签实例、包装 owner 或 manager |
| 多标签 vs 单 runtime provider | 每标签 editing/Preview/Export owner 和异步结果隔离 | `_CommandContextProvider` 只缓存当前 session 的一个 runtime bundle，新 READY 会替换旧 bundle | 显式记录；不设计 provider 集合或 service locator |
| 多标签 vs 当前单页面 Product Shell | Editor 需要标签条并随前台标签完整切换 | `_QtProductShellWindow` 只有 Welcome/Editor 两页和一组复用的 Preview/Timeline/Export Widget，没有工程标签模型 | 显式记录；不修改 Shell 或页面 composition |
| 持久节目设置 vs session-only Canvas | ProgramSettings持久保存edit rate与完整Canvas，保存重开后三处一致 | 当前private Canvas仍只保存session状态且不进Project JSON；writer仍为v0.2 | v0.3目标字段已冻结但未实现；不得把设计完成写成当前Save/Open能力 |
| Product Sequence vs Core Timeline | 第一代恰一Sequence和一个排他graph；legacy多Timelinetyped阻塞 | 当前Core仍plural timelines + `main_timeline_id`，当前会话只使用main | 映射/迁移政策已冻结但未实现；不猜main、不取第一项、不删除或改写源内容 |
| 后台 Export/AI/media vs 当前关闭生命周期 | 多标签切换、关闭和 Exit 都需按标签管理任务 | 当前 `DocumentSession` 是 attached Preview/Export child 的唯一关闭 authority；Close 对 active Export拒绝，Exit才有 WAIT/CANCEL；AI/media 无同类多标签生命周期 | 固定用户底线和已锁定决策，不绕过当前关闭 authority，也不提出新的实现 owner |
| P1 专业 Workspace vs 固定 Product Shell | P1 采用受控 Dock 与内置工作区预设 | v0.12 历史计划明确固定布局、不使用 Dock、不提供多工作区 | 作为阶段包络冲突保留，不据此修改历史 Plan 或选择 composition |
| 长期产品要求 vs v0.12 历史包络 | desktop-first AI-first 专业 NLE、多标签、专业节目设置 | v0.12 计划按普通创作者、单工程、有限硬切和轻量 Shell 排期 | R1a 以当前 Product 基线为产品来源；不追改历史 Plan，不恢复旧 composition |
| 重启/Recent/recovery | 三者必须清晰分离并可解释；Recovery触发、保留和生命周期已形成正式产品基线 | 当前 Product Shell Welcome 是静态骨架；Recent/recovery 尚未实现 | 维持已锁定产品边界，具体Architecture、Contract与实现继续暂停 |
| 标签级命令/错误投影 vs 单一 command context | 全局命令只作用前台标签，后台错误带标签归属 | 当前 command context只解析一个 active document及其当前交互观察 | 只定义用户作用域和 stale 结果，不设计多标签 Router/composition |

这些冲突不能通过同时修改 Product、Contract、Architecture 和代码来掩盖。11 项产品决定已经锁定并通过战略审核；Architecture、Contract、composition 与代码仍需在后续获得独立授权后才能决定所有权、对象图、格式和实施顺序。

## 13. R0 Requirement 追踪

| R0 Requirement | 本文覆盖位置 | 主要验收场景 |
| --- | --- | --- |
| `NAV-001`、`NAV-002` | §3.1、§4.1–4.3 | `WP-SC-001`、`WP-SC-002` |
| `NAV-003`、`WS-001` | §10.1–10.2 | `WP-SC-019` |
| `NAV-004`、`NAV-005`、`NAV-006` | §3.2–3.4、§5 | `WP-SC-003`、`WP-SC-004`、`WP-SC-005` |
| `DOC-001`、`DOC-002` | §4.1–4.3 | `WP-SC-002`、`WP-SC-006` |
| `DOC-003`、`DOC-004` | §4.4–4.5 | `WP-SC-007` |
| `DOC-005`、`DOC-006` | §7.1–7.2 | `WP-SC-008`、`WP-SC-010` |
| `DOC-007`、`DOC-008`、`DOC-009` | §4.2–4.3、§8 | `WP-SC-006`、`WP-SC-014`、`WP-SC-021` |
| `DOC-010` | §4.2 | `WP-SC-022` |
| `DOC-011`、`DOC-012` | §7 | `WP-SC-009`、`WP-SC-011` |
| `SEQ-001`、`SEQ-002` | §10.3 | `WP-SC-019` |
| `SEQ-003`、`CAN-001` | §6.3、`OPEN-039` | `WP-SC-018` |
| `SET-001`、`SET-002`、`SET-003` | §6、§8 | `WP-SC-014`、`WP-SC-018` |
| `CMD-001`、`CMD-002`、`CMD-003`、`CMD-004` | §3.4 | `WP-SC-005` |
| `FB-003`、`FB-004` | §5、§7.3 | `WP-SC-004`、`WP-SC-017` |
| `PERF-002`、`PERF-003` | §7.1、§9.1 | `WP-SC-012`、`WP-SC-015` |
| `PRO-001` | §2.3、§7.3 | `WP-SC-007`、`WP-SC-017` |
| `MED-005` | §5、§7.1、§9.1 | `WP-SC-012` |
| `MED-007`、`MED-008` | §4.2、§5、§7.3 | `WP-SC-021` |
| `AI-009`、`AI-010` | §5、§7.1、§7.3 | `WP-SC-013`、`WP-SC-017` |
| `PRE-007` | §5、§7.1 | `WP-SC-004`、`WP-SC-010` |
| `EXP-003`、`EXP-004`、`EXP-005` | §5、§7 | `WP-SC-011`、`WP-SC-017` |
| `REL-003`、`REL-004`、`REL-005` | §2.1、§8、§10 | `WP-SC-020` |

`REL-003`–`REL-005` 的共同边界是：第一代 Workspace 是本地、单用户、桌面优先的产品闭环，不以账号、云工程、协作或移动端作为多标签、恢复或任务生命周期的隐含前提。

`DOC-002`与`DOC-008`的 legacy Open/Save As 验收面（`WP-SC-006`）已由 v0.4-only cutover 取代（见 §1 superseded 注）；两 ID 的非 legacy 边界（`WP-SC-002` 重复路径聚焦、`WP-SC-014` Recent/recovery、`WP-SC-021` offline/Relink）仍有效。

## 14. 端到端验收矩阵

所有场景只描述产品可观察结果，不规定类、线程、timer、manager、Router 或 composition 实现。

| 场景 ID | 用户路径 | 可观察通过条件 | R0 Requirement | 决策映射 |
| --- | --- | --- | --- | --- |
| `WP-SC-001` 零标签导航 | 启动 -> Welcome -> New/Open 取消 -> 成功打开 -> 关闭最后标签 | 取消不创建标签；成功后 Editor 恰有一个选中标签；最后标签真实关闭后回 Welcome，无旧画面 | `NAV-001`、`NAV-002` | 无 |
| `WP-SC-002` 多标签 New/Open | 打开 A -> New B -> Open C | A/B/C 并存；每次成功只新增并选中目标标签；失败不替换原标签或页面 | `NAV-002`、`NAV-004`、`DOC-001`、`DOC-002` | 无 |
| `WP-SC-003` 标签排序与可见性 | 打开多标签 -> 拖动排序 -> 使用键盘/溢出列表定位 | 排序不改变工程/dirty；所有标签可重新定位；前台标签始终唯一 | `NAV-004`、`NAV-005` | `OPEN-024` |
| `WP-SC-004` 前台状态隔离 | A dirty且有旧 frame/error，B clean且不同 playhead -> 反复切换 | 标题、Timeline、Program Monitor、Canvas、Export、状态和命令始终属于当前标签；旧结果不回闪 | `NAV-004`、`NAV-005`、`FB-004`、`PRE-007` | `OPEN-020`、`OPEN-021` |
| `WP-SC-005` 命令与焦点 | A/B 间切换 -> Timeline、Preview、Media、文本框分别使用 Save/Undo/Delete/Space | 全局命令只改变选中标签；文本输入优先；禁用原因与当前标签一致，后台标签零副作用 | `NAV-006`、`CMD-001`、`CMD-002`、`CMD-003`、`CMD-004` | 无 |
| `WP-SC-006` 重复路径与 legacy | A 已打开 -> 再 Open A 规范路径 -> Open legacy -> Save | 重复 Open 聚焦 A 且不创建第二个可写会话；legacy 不被原地覆盖，dirty Save 引导 Save As **[SUPERSEDED（001C2）]：legacy Open/Save As 子句已由 v0.4-only cutover 取代，见 §1 注；重复路径聚焦子句仍有效** | `DOC-002`、`DOC-008` | `OPEN-018` |
| `WP-SC-007` Save/Save As 原子失败 | A、B 均打开 -> 修改 A -> Save 权限失败 -> Save As 命中 B 路径 -> Save As 取消/失败/成功 | A 失败后仍 dirty且旧文件/path不变；命中B时拒绝并可聚焦B；成功后仅A切新path并clean | `DOC-003`、`DOC-004`、`FB-003`、`PRO-001` | `OPEN-018` |
| `WP-SC-008` 关闭单个 dirty 标签 | A dirty、B clean -> 关闭 A -> Save/Discard/Cancel 与 Save失败 | 只处理A；Cancel或失败保持A原状态；成功关闭后B成为前台且状态不变 | `DOC-005`、`FB-003` | 无 |
| `WP-SC-009` 多 dirty Exit | A/B dirty、C clean -> 关闭产品主窗口 -> 在汇总列表逐标签选择 Save/Discard -> 注入Save失败/整体Cancel | 汇总列表完整标识A/B；整体Cancel阻止退出；失败标签保持打开和dirty，未经处置标签不关闭，已保存标签仍可见且clean | `DOC-012`、`FB-003` | `OPEN-019` |
| `WP-SC-010` Preview 切换与关闭 | A playing/buffering/seeking -> 切B -> 切回A -> 关闭A | 切B时A声音立即停止，A暂停在最近稳定位置且B无A画面；切回A可继续；关闭无额外Preview确认且资源真实释放 | `DOC-006`、`PRE-007`、`PERF-003` | `OPEN-020` |
| `WP-SC-011` 后台 Export 与关闭 | A启动唯一active Export -> 切B并编辑/保存 -> 回A -> 分别选择等待后关闭/取消后关闭/返回编辑 | Export切B后继续且始终标注A；等待或取消到真实terminal前A不关闭且不谎报；返回编辑保持A，B始终不受影响 | `DOC-011`、`DOC-012`、`EXP-003`、`EXP-004`、`EXP-005` | `OPEN-022`、`OPEN-026` |
| `WP-SC-012` 后台 media/thumbnail | A/B同时检查媒体和生成缩略图 -> 快速切换 -> 关闭A -> 制造资源压力 | 任务有界继续且当前标签优先；按固定前台顺序暂停或丢弃可重建结果并显示恢复方式；资源允许时后台有进展或显示等待原因，A迟到结果不进入B，关闭后不复活A | `MED-005`、`PERF-002`、`PERF-003`、`FB-004` | `OPEN-021`、`OPEN-024`、`OPEN-077` |
| `WP-SC-013` AI 多标签 stale | A发起AI -> 切B手动编辑 -> 回A继续编辑 -> A旧候选到达 -> 关闭A | B从不显示/接受A候选；A候选说明基线已旧且不能静默应用；关闭后结果被丢弃 | `AI-009`、`AI-010`、`FB-004`、`PRO-001` | 无 |
| `WP-SC-014` Recent、重启与 recovery | 打开A/B -> 正常退出/异常退出 -> 重启 -> 选择Recent或recovery | 重启不自动重开A/B，只保留Recent入口；Recent与recovery清晰分开；Recover不覆盖原文件，以dirty空history新标签打开；Save安全副本和Discard保留项按锁定分组显示 | `DOC-007`、`DOC-009`、`SET-001`、`SET-002`、`SET-003` | `OPEN-013`、`OPEN-023` |
| `WP-SC-015` 标签数量和压力 | 打开约3个标签并继续超过软建议 -> 继续打开、编辑、保存、切换与关闭 | 提示不含硬阻止并指出超过A规模约3标签建议、具体影响与动作；已有dirty不丢失，标签不被错误关闭，状态不跨标签混合，界面无永久busy或退出挂起 | `NAV-004`、`PERF-002`、`PERF-003` | `OPEN-012`、`OPEN-024` |
| `WP-SC-016` 跨标签拖放边界 | 将A的Asset/Clip/Timeline拖向B标签或复制粘贴 -> 排序标签 -> 在B独立导入同一文件 | 跨工程复制/拖放明确不支持且两个Project不变；标签排序正常；独立导入不共享Asset/history identity | `NAV-004`、`NAV-006`、`MED-006`、`TL-001`、`PRO-001` | `OPEN-025` |
| `WP-SC-017` 失败/取消/stale 压力 | 快速切换、seek、Export Cancel、AI返回、thumbnail完成和Save失败交错 | 每个结果都标注所属标签与真实终态；无错误clean、误报取消、部分输出或跨标签覆盖 | `FB-003`、`FB-004`、`PRE-007`、`EXP-004`、`AI-009`、`PRO-001` | `OPEN-020`、`OPEN-021`、`OPEN-022` |
| `WP-SC-018` 单一节目设置持久化 | New显式选择唯一Sequence的节目设置 -> 编辑 -> Save -> 重开 -> Preview -> Export | 唯一Sequence自动成为当前节目；设置重开不丢失；Timeline、Program Monitor、Export解释一致；selection/playhead/history/task不被恢复成工程内容 | `SEQ-003`、`CAN-001`、`SET-003` | `OPEN-039` |
| `WP-SC-019` P1边界 | 第一代检查无多Sequence伪入口 -> P1在内置预设间切换并调整受控Dock -> 检查多个节目后续边界 | 第一代不借Core Timeline暴露多Sequence；P1 Workspace不承诺任意多窗口且布局不改Project dirty；多个节目模型仍待P1设计 | `NAV-003`、`WS-001`、`SEQ-001`、`SEQ-002` | `OPEN-027`、`OPEN-039` |
| `WP-SC-020` 本地单用户边界 | 无账号/网络启动 -> 多标签本地编辑/保存/导出 -> 检查协作/移动入口 | 本地闭环不依赖登录、云同步或远程渲染；不显示虚假协作/移动入口，也不预建其冲突模型 | `REL-003`、`REL-004`、`REL-005` | 无 |
| `WP-SC-021` offline 与 Relink 隔离 | 打开媒体缺失的 A 和正常的 B -> 为 A 选择不兼容/兼容候选 -> 切换标签并等待检查结果 | A 仍能打开并明确受影响素材、Clip、Preview/Export；不兼容候选被解释并拒绝且引用不变；成功 Relink 只改变 A，迟到结果不进入 B | `DOC-002`、`MED-007`、`MED-008`、`FB-004`、`PRO-001` | 无 |
| `WP-SC-022` 系统打开边界 | 检查第一代文件关联入口 -> 未来从系统路径打开已打开/损坏/合法工程 | 第一代不声称已注册文件关联；未来入口复用普通 Open 的聚焦、校验和失败原子性，不产生第二套工程生命周期 | `DOC-010`、`DOC-002` | 无 |

## 15. 评审结论与阶段影响

- R1a Workspace / Project 详细产品需求已于 2026-07-24 通过战略审核，11 项产品决定均已锁定；R1a 内容审核完成。
- `DEC-PJM-TARGET-001`及v0.3 Contract已经冻结第一代单Sequence/单graph、ProgramSettings(edit rate +完整Canvas)和legacy迁移政策；这不是实现完成声明，当前Core、Canvas、writer与产品Open/New仍保持旧事实。
- Recovery / Diagnostics详细产品需求已于2026-07-26通过战略审核；`OPEN-013`、`OPEN-014`与`OPEN-084`保持锁定，本文仅同步New、Recover与Save/Close/Discard的直接交接。
- R0 已完成且仍是已审核产品基线；后续专业领域的当前状态以 docs/PROJECT_CONTEXT.md 与 docs/DOCUMENTATION_INDEX.md 为准，本文不重复维护。
- 本文不改变任何公开行为、数据格式、模块边界、Architecture、ADR、Contract、Plan、Python、测试或 example。
- 本次审核不授权 Workspace architecture、Contract、composition、Project Sequence 数据模型或任何代码实施；相关工作继续暂停。
- E2b2d2c3f1 旧 Product Composition / Preview Runtime Lifecycle 草案继续暂停，不适合作为多标签方案。
- E、v0.12.2 与 v0.12 仍未完成，尚未进入 v0.12.3。
