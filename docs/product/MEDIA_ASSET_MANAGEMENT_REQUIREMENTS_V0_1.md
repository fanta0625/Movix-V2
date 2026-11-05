# Movix v2 Media / Asset Management 详细产品需求 v0.1

## 1. 文档状态与职责

- 状态：**R1b基线保持；`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。** `OPEN-051-R`/`OPEN-053-R`是唯一v0.4-only Media Admission路线；设计接受及001A格式片段不代表场景完成。
- Supersession：本reset已以`OPEN-051-R`/`OPEN-053-R`唯一替代旧`OPEN-051`/`OPEN-053`的首次消费与Accept Current Media决定；旧决定只保留历史解释，不得形成并行产品路线。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md)、[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 与已审核的 [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)。
- 当前技术契约入口：[`EXPECTED_MEDIA_BASELINE_V0_1.md`](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)、[`MEDIA_PROBE_IMPORT_V0_1.md`](../media/MEDIA_PROBE_IMPORT_V0_1.md)、[`PROJECT_JSON_V0_4.md`](../formats/PROJECT_JSON_V0_4.md)、[`WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 与 [`PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md`](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)。
- 目标：定义第一代正式 Import、物理 Stream 确认、Media Panel、素材可用性、重复/变化、Relink/Replace、代表缩略图和 Add to Sequence 的用户可观察行为，并为 P1/P2 专业资产能力建立可评审边界。
- 非目标：不设计内部架构、类、Protocol、DTO、command payload、Router、QAction、Widget、timer、worker、线程池、缓存目录、哈希算法或 composition；不修改公开 API、数据格式或代码；不授权实现。
- 编号说明：本文使用 `MA-SC-###` 标识详细验收场景。它们不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement 统计。

本文中的“产品要求”描述用户需要什么和能观察到什么；“当前实现事实”只说明仓库今天能做什么。历史 v0.12 Plan 只解释旧阶段包络，不能覆盖 R0、R1a 或本文的专业产品目标。R1b Media / Asset Management详细产品需求基线已于2026-07-24通过战略审核，13项Media产品决策保持锁定；审核通过只建立Product / Requirements基线，不授权Architecture、Contract、Project JSON schema、workspace composition或代码实现。

## 2. 目标、非目标与长期不变量

### 2.1 第一代目标

第一代 Media / Asset Management 应让用户能够：

1. 从当前前台工程标签的正式产品入口选择一个或多个本地媒体文件；
2. 在 Project 发生变化前查看逐文件检查结果、警告、失败、忽略流和可用物理 Stream；
3. 明确确认将使用的物理视频/音频 Stream，包括 video-only、audio-only 和明确的无音频选择；
4. 把确认后的 Asset 作为可保存工程内容提交，并在 Media Panel 中识别、选择和理解其当前状态；
5. 在源文件缺失、移动、变化、binding 不匹配或解码失败时获得互不混淆的反馈和恢复入口；
6. 通过严格 Relink 恢复同一兼容媒体引用，而不把 Relink 伪装成内容替换或 Stream 重选；
7. 从确认后的 Asset/Stream 向当前 Sequence/Timeline 发起受控交接，成功结果进入同一 Core Project 与可撤销编辑历史；
8. 在多工程标签、后台检查、缩略图生成、保存和关闭交错时，始终看到精确归属且不过期的结果；
9. 默认在本地完成检查与缓存，不静默上传媒体、工程或诊断数据。

### 2.2 非目标

- 本文不决定 Insert、Overwrite、Append、轨道 target/patch、共同合法 source range、A/V link 或 Source Monitor 的完整 Timeline 行为。
- 本文不决定完整音频路由、声道映射、混音、色彩管理、代理编码、媒体分析算法、最终交付或多机位剪辑行为。
- 第一代不支持跨工程标签复制、粘贴或拖放 Asset、Clip、Timeline/Sequence。
- 第一代不因当前 Core 可以容纳多个 Stream，就自动宣称已经具备专业资产库、完整元数据、bins、proxy 或 multicam 模型。
- 本文不新增 `media.import`、`media.add`、`media.relink` 或其他 CommandId，也不把当前不存在的入口画成 disabled 功能。
- 本文不决定第三方依赖、decoder、内容哈希、缓存目录、并发数量或线程模型。

### 2.3 不得破坏的不变量

- Core Project / Asset / Stream 是每个工程标签的持久工程真相。
- 本地文件和物理 container Stream 是外部事实；`MediaProbe` 只是某一时刻的一次只读观察。
- Media Panel、选择、展开状态、probe progress、代表缩略图、proxy 文件、cache 和后台任务都不是工程真相。
- Core 不依赖 `movix.media`、PyAV、Qt、`Path` 或 decoder；产品需求不能要求 Core 读取文件。
- 所有工程时间继续使用精确 `Time` / `FrameRate` 语义，不以 float 表达。
- 物理 Stream 只以全局 container stream index、kind 和可选 format ID 严格绑定；不得按第一条流、唯一同类型流、文件扩展名、Core Stream ID 名称或数组位置 fallback。
- offline、changed、unbound、binding mismatch 和 decode failure 是不同事实，必须分别呈现和恢复。
- 文件 observation、probe、thumbnail、Media selection 和后台进度不造成 dirty。
- Import、成功 Relink、明确 Replace 或 Stream 重选只要改变持久 Project，就必须刷新完整 document snapshot 并造成 dirty，即使 Timeline history cursor 不变。
- 打开合法 Project 不因媒体 offline、changed 或无法解码而失败，也不静默修改 URI、Stream 或 binding。
- 任何媒体 URI 都必须有明确、可解释的解析基准，绝不按进程 current working directory 猜测；Save As、工程或目录移动不得让既有 Asset 静默改指另一物理文件，也不得暗中复制或打包媒体。
- 每个媒体请求和结果必须精确归属工程标签、Asset identity 与媒体 revision；迟到结果不得进入其他标签或复活已关闭标签。
- 用户取消、检查失败或提交失败不得留下半 Asset、部分 binding、错误 dirty 或错误成功反馈。
- 默认不上传媒体、工程、缩略图、proxy、cache、日志或诊断数据。

## 3. 当前实现事实、产品目标与显式冲突

| 当前实现事实 | 当前可依赖行为 | R1b 产品目标或缺口 |
| --- | --- | --- |
| `probe_local_media()` 一次只读一个本地普通文件 | 返回不可变 `MediaProbe`；保留全部受支持 A/V Stream、ignored streams 与 diagnostics | 多文件选择、逐项进度、取消、复查和产品确认由正式 Media Import Review/owner 提供，不由该底层primitive承担 |
| `import_probed_asset()` 一次创建一个 Asset | 先构造 probe 中全部受支持 Stream，再恰好一次 `Project.add_asset()`；单 Asset 内原子 | 正式多文件产品事务由 Editor Review、`MEDIA_IMPORT` Router 与 ProjectSession 组合；该底层函数仍只负责单Asset primitive |
| 当前导入把 probe 中全部受支持 Stream 转为 bound Core Stream | binding 使用全局 index、kind 和可选 format ID；正式 Review 会保留确认的 Stream identity | 低层导入helper不承担产品级 Stream 筛选；用户确认集合由正式 Import transaction 持久化 |
| `stream_ids` 只覆盖 Core Stream ID | 它不改变物理 Stream 集合，也不选择视频/音频；确认集合由 Asset 的 `confirmed_stream_ids` 表达 | 不得把低层 `stream_ids` 展示或解释成产品级 Stream 筛选 |
| `select_bound_stream()` 严格选择物理 Stream | unbound、index 缺失、kind mismatch、format ID mismatch 分别失败且不 fallback | 当前 Strict Relink、Strict Replace 与 Strict Stream Reselect 均复用该长期不变量；Reselect 只接受用户明确映射 |
| 当前 bootstrap 在初始 Session 前 probe/import、选择一对 Stream、建 link 并保存 | 失败不会暴露活动 Session，首次保存有原子边界 | 这不是产品运行中的 Import；正式 Media Import 已由 Editor 菜单、Review 对话框、`MEDIA_IMPORT` Router command 与 ProjectSession transaction 接线；当前 Media Panel observation、Recheck与Strict Relink也已接线 |
| 当前无重复路径或内容身份政策 | 同路径、路径别名、同内容和原地变化没有统一产品判断 | Strict Relink 已对候选执行严格同媒体/revision比较；正式 Strict Replace 已提供保守兼容映射与独立原子提交，不能从bootstrap路径处理倒推强内容去重 |
| 当前无 changed/offline 长期 observation owner | Open 不访问媒体，offline 不阻止合法 Project 加载 | `MediaObservationOwner`已提供持续但不制造dirty的状态观察、复查和stale隔离；更完整的Media恢复动作仍待后续产品阶段 |
| 当前Expected Media链路仍非完整Media产品边界 | v0.4-only Open、Preview与Export仍是基础产品路线；正式 Media Import 已由 Editor 当前标签入口完成 probe/review/confirmed streams/baseline/ProjectSession transaction，并保留全部受支持 Stream；当前Media Panel已接入只读observation、Recheck、Strict Relink、Strict Replace与Strict Stream Reselect；完整Media Panel仍未实现 | reset按`OPEN-051-R`/`OPEN-053-R`收口；不得由这些已交付入口宣称完整Media Panel Product场景完成 |
| Strict Relink Project mutation API | `RelinkMediaAssetEdit`只替换同一Asset的local semantic target；候选经唯一MediaObservationOwner fresh evidence、纯strict检查、二次新鲜度确认和唯一Router/ProjectSession事务提交 | 保持baseline、Stream/Asset identity、binding、Clip范围、placement和A/V link；不兼容、stale、取消与失败全量无副作用 |
| Core 有低层 `Project.remove_asset()`，仅允许移除未被 Clip 引用的 Asset | Core primitive 有契约测试 | 正式 Media Panel 已提供“从工程移除”入口：确认前显示完整引用情况与“不删除磁盘文件”说明；成功经唯一 Router/ProjectSession 原子提交一个 history entry，Undo/Redo 与 Save/Reopen 保持；已引用时结构化拒绝并可在 Timeline 定位引用；批量清理仍不在范围内，因此仍不声称完整 Asset 管理完成 |
| Media Panel 已提供会话级名称搜索、稳定排序及类型/可用性/引用筛选；持久 bins、用户 metadata override、proxy/cache 与多机位资产模型尚未完成 | Project JSON 只保存现有 Asset/Stream/URI/binding/metadata；代表缩略图是不可持久化、可重建的当前 Media Panel 派生投影 | P1/P2 产品范围已经锁定，但仍需后续 Contract、保存格式与领域评审，不能塞入 UI 私有状态 |
| 当前 Export source revision 是轻量 observation | 比较 file identity、size、mtime 与 selected stream signature，不包含完整内容哈希 | 能发现一部分变化但可能漏掉刻意原地改写；R1b 不虚构强内容身份 |
| v0.12 Plan 描述单工程、轻量 Media Panel、全批次原子愿望和阶段顺序 | 可解释历史包络与尚未完成的技术基础 | 当前 Product 已是多标签 AI-first 专业 NLE；旧 Plan 不锁定 R1b 决策，也不授权恢复 v0.12 composition 顺序 |

上述差异必须保留为可追踪冲突。本文不通过修改 Contract、Plan 或代码来制造“已经支持”的假象。

## 4. 产品职责与跨领域交接

### 4.1 Media 直接负责的用户行为

- 本地文件选择后的检查、逐项状态、取消、复查和提交前确认；
- 物理 Stream 的可理解展示、明确确认以及严格 binding 身份；
- Project Asset 的列表、Media selection、可用性状态、错误和代表缩略图；
- 重复、文件变化、offline、严格 Relink、明确 Replace 和 Stream 重选的概念区分；
- P1 Asset 移除、bins、搜索、元数据解释、proxy/cache 状态；
- P2 多机位素材的同步准备和角度组织输入；
- 媒体检查、代表缩略图和可重建缓存的标签归属、stale、性能与隐私底线。

### 4.2 Media 只提供输入或交接约束的领域

| 下游领域 | Media 提供的输入 | 下游领域仍拥有的决定 |
| --- | --- | --- |
| Timeline / Editing | 当前标签内的 Asset identity、已确认 Stream/binding、可用 source 范围与状态 | Append/Insert/Overwrite、轨道 target/patch、placement、共同合法范围、A/V link、一次 history entry 和编辑失败原子性 |
| Source / Program Monitoring | Asset/Stream、source-time 语义、代表图与物理媒体状态 | Source Monitor transport、In/Out、当前 source range、Program playhead、逐帧和监看交互 |
| Audio | 原始音频 Stream、语言/声道/sample rate observation 与选择 | 声道解释、clip/track level、mute/solo、路由、metering、mixing 和输出一致性 |
| Color | 原始色彩 metadata observation、unknown/conflict 状态 | 输入/工作/监看/输出色彩政策、显示转换、校色和 scopes |
| Performance | Import、probe、thumbnail、relink、proxy/cache场景及其身份/失效输入 | `OPEN-012`当前保留M公开基线、A基础专业规模软建议和设备无关观察/报告语义；`OPEN-075`–`OPEN-078`的proxy/cache/资源/analysis政策继续适用 |
| AI | 当前工程的可用 Asset/Stream、用户选择和明确状态 | AI 作用范围、候选、解释、上传授权、stale 冲突和历史单位 |
| Export | Project URI/binding、当前媒体 revision observation 和可用性 | 冻结节目、preflight、原媒体/代理政策、编码、输出原子性和报告 |
| Multicam Timeline / Monitoring | 已准备的素材组、角度标签、同步依据与结果 | 多机位监看、实时角度切换、切点、精修、历史和节目输出 |

Media Panel 不计算 Timeline placement、共同合法范围、A/V link、音频路由、色彩变换、Proxy 编码参数或 Export 结果。

## 5. 概念与真相分类

| 概念 | 产品责任 / truth 类型 | 是否进入 Project | 是否造成 dirty | 保存重开 | 是否可丢弃重建 |
| --- | --- | --- | --- | --- | --- |
| 本地源文件 | 用户文件系统中的外部媒体事实；Project 只保存引用 | 文件本身不进入；URI 进入 | 文件自身变化不直接造成 | 只恢复引用，不恢复媒体字节 | 不可由 Movix 假定重建 |
| Project Asset | 当前工程中的素材 identity、名称、URI、Stream 集合与已定义 metadata | 是 | 新增、移除、重命名或持久属性变化是 | 必须恢复 | 否 |
| 物理 container Stream | 外部容器内的物理视频/音频事实 | 物理对象不进入 | observation 不造成 | 通过重新 probe 观察 | observation 可重做；物理内容不可假定重建 |
| Core AssetStream 与 binding | Project 中对 Stream 语义和物理身份的持久声明 | 是 | 新增、移除、重选或 binding 变化是 | 必须精确恢复 | 否；不得按文件重新猜测 |
| expected media identity/revision baseline | 正式Import或明确Replace建立的轻量内容/revision预期 | 是，可为空 | 建立或改变是Project mutation并造成dirty | 随工程恢复；重开后与new observation比较 | 只用于检测预期建立后的变化；observation/Recheck/Relink均不得自建或重置，`None`不阻止fresh首次消费 |
| 当前 media observation | 对某一位置和媒体 revision 的一次只读检查结果 | 否 | 否 | 不要求恢复；重开后重新检查 | 是 |
| Asset 当前 match/changed 状态 | expected baseline 与当前 observation 比较所得的运行时投影 | 否 | 状态本身否 | 重开后按可恢复 baseline 与新 observation 重新计算；无 baseline 时为unverified | 是 |
| Media selection | 当前标签的会话选择 | 否 | 否 | 标签存活期间可恢复；保存重开可清空 | 是 |
| representative thumbnail | 为 Asset 识别生成的派生图像与状态 | 否 | 否 | 可以从本地缓存命中；不得要求随 Project 恢复 | 是 |
| proxy | P1 的派生媒体；proxy 字节不是工程真相 | 字节否；用户确认的关联/启用语义如需持久，由后续Contract表达 | 生成进度否；持久关联/启用语义变化是 | 丢失不能损坏Project；状态必须可解释 | 字节应可重建 |
| 可重建 cache | thumbnail、索引或后续分析的派生缓存 | 否 | 否 | 可保留也可清空，不作为工程恢复条件 | 是 |
| 后台检查任务 | probe、复查、thumbnail、relink checking、proxy/analysis 的运行时活动 | 否 | 否 | 不作为工程内容恢复 | 可取消、放弃或重启 |

`OPEN-028`与`OPEN-038`已经锁定 P1 的受控 metadata override、cache 管理、用户控制 proxy 和有限分析范围；具体持久字段与技术 owner 仍待后续 Contract/Architecture。proxy/cache 文件本身不能取代原媒体、Asset、Stream 或 binding 的工程真相。

## 6. Media 状态模型

### 6.1 Asset 状态是正交维度，不是一个模糊枚举

| 维度 | 状态 | 用户可相信的含义 |
| --- | --- | --- |
| 位置可用性 | unknown / checking / online / offline | 是否已经检查，以及引用位置当前是否可访问；offline 不暗示内容已变化 |
| 媒体 revision | unknown / unverified / match / changed | 尚未检查、缺少可比较基线、当前 observation 匹配或不匹配预期基线；changed 文件仍可能可读，但不得静默使用 |
| binding | bound / unbound / binding mismatch | Project 是否有物理身份，以及候选容器能否按 global index/kind/optional ID 严格匹配 |
| decode | not checked / ready / decode failure | 严格选择成功后是否能取得所需媒体数据；decode failure 不等于 offline 或 binding mismatch |
| task | idle / checking / relink checking / cancellation requested / cancelled / failed / stale | 当前后台动作的真实阶段；requested 不冒充 terminal |

一个 Asset 可以同时为 `online + changed`，或 `online + bound + decode failure`。产品应同时显示必要状态，而不是用一个“Media Error”吞掉原因。

### 6.2 Expected baseline、当前 observation 与比较状态

以下三项不能合并：

1. expected media identity/revision baseline 表示用户接受的“应当是哪份媒体”；
2. 当前 media observation 表示此刻从引用位置只读观察到什么；
3. `match / changed / unverified` 是两者比较后的运行时状态，不是新的工程内容。

`OPEN-051-R`/`OPEN-053-R`固定以下唯一Accepted reset政策：

- 正式Import在用户确认有效集合并提交时建立baseline；明确成功的Replace用候选的fresh完整证据原子替换baseline；不存在第三种Accept事务；
- Relink只恢复同一媒体的位置：已有baseline时必须先证明候选满足未来声明的同媒体/revision比较语义，成功后只能更新URI和必要的位置相关预期；无baseline时即使严格结构检查通过也不得建立内容/revision预期；
- observation自身不造成dirty；无baseline的fresh完整observation足以授权本次Source、Add、Program Preview或Export，但不会写入Project；
- 轻量预期签名不是完整内容哈希，`match` 只表示“按已声明比较规则未发现变化”，不能宣称密码学相同；
- 没有可比较 baseline 时必须显示 `unverified`，不得显示 `match`；
- `Recheck` 只能取得新的 observation 并与未改变的 expected baseline 比较；它不能接受媒体、建立或覆盖baseline，也不能仅因“重新检查”把known changed清成match。只有文件恢复为与原baseline相符时，新比较才可重新得到match；
- 保存、重开、Save As、工程目录移动或应用 current working directory 改变后，所选政策的用户语义必须保持一致且可解释。

由工程携带可空轻量expected baseline的方向保持；baseline不再是首次消费准入凭证。建立或更新baseline只能随正式Import/Replace的完整Project mutation发生并造成dirty；本文不规定字段、签名算法或内部owner。

### 6.3 最小媒体检查时机

R1b 不选择 watcher、timer、worker 或线程模型，但锁定以下用户可观察最低点：

- Project 成功打开并激活后异步检查其 Asset；offline、unverified 或尚未检查不阻止合法 Project Open，用户先看到工程，再看到 checking 和逐项结果；
- 用户可以对明确范围执行 `Recheck`；Recheck 不接受内容变化，也不修改 expected baseline；
- Source Monitor、Add to Sequence、Program Preview和Export真正消费媒体前，必须已有满足该动作新鲜度要求的完整observation、严格binding与所需能力证据；无baseline时状态仍为unverified并持续标识，但四类消费在上述证据满足时均可继续；
- 长任务开始后媒体发生变化时，基于旧 observation 的结果为 stale，不得继续提交、显示或覆盖新状态；
- 是否使用文件系统 watcher 只影响发现变化的及时性，属于后续 Architecture，不是 Project truth 或产品正确性的唯一来源。

具体新鲜度窗口仍由对应消费领域与后续Contract决定；输入接受、前台完成和后台 terminal 必须分开观察，量化结果如收集须声明实际环境、fixture与限制；R1b不另造固定数值 SLA。

### 6.4 Media Panel 汇总状态

本节描述完整 Media Panel 的产品要求。`IMPL-FORMAL-MEDIA-PANEL-OBSERVATION-001`已接入其中只读 observation
闭环：每标签的空状态、现有正式 `Import Media...` action、Asset 列表/详情、选择和明确范围的 Recheck；Strict Media
Relink 已在选中 Asset 上接入候选文件选择、异步检查、影响摘要、二次新鲜度确认和唯一 Project transaction。该闭环不
建立baseline、不修改 Stream identity、Clip或binding；Strict Replace已接入同一Asset的受控内容替换，Strict Stream
Reselect 已接入完整物理 Stream 候选展示、显式映射、confirmed set、引用合法性检查和二次 fresh 确认。三类动作都经
唯一 Router/ProjectSession transaction；`MA-SC-019`的完整组织、proxy等能力仍未完成，代表缩略图按本节要求由当前 Media Panel 提供。

| Panel 状态 | 可观察要求 | 主恢复动作 |
| --- | --- | --- |
| empty | 当前 Project 没有 Asset；说明 Import 会先检查再确认 | 复用当前标签的正式 `Import Media...` action |
| checking | 至少一个当前标签媒体任务运行；列表仍可查看稳定结果 | 查看逐项进度、取消请求或切换标签 |
| ready | 当前可见 Asset 的必要状态已建立，未发现阻塞性问题 | 选择、查看 Stream、Source Monitor 或 Add 交接 |
| partial error | 部分 Asset 可用、部分失败；可用项不被错误项隐藏 | 查看失败项、复查、Relink 或返回 |
| offline | 至少一个引用位置不可用 | 严格 Relink、查看受影响 Clip |
| unverified | 至少一个Asset无可比较expected baseline | 说明为何不可比较；fresh完整observation、严格binding与所需能力满足时允许消费，仍持续标识unverified；Recheck不能伪造match或写入baseline |
| changed | 至少一个文件 revision 不再匹配 | 停止静默消费；恢复原文件、进入独立原子Replace或安全返回 |
| unbound | Project Stream 没有物理 binding | 提供严格原子Stream重选；已引用Asset也只有全部引用合法时才能成功，不得用Relink或任何fallback |
| relink checking | 正在验证用户选择的候选；旧 URI/binding 仍是工程真相 | 取消请求或等待；候选未通过前不显示已恢复 |

Panel 汇总状态不能覆盖逐 Asset 状态，也不能用红色/绿色作为唯一表达。后台标签的 attention 徽标必须带所属工程；详细状态只在该标签内展示。

### 6.5 无baseline的fresh消费 — `OPEN-053-R`

没有expected baseline的v0.4 Asset合法且始终显示`unverified`，不得显示`match`。`unverified`只表示“没有跨请求/跨重开的持久变化比较基准”，不表示当前媒体不可消费。

- Source、Add to Sequence、Program Preview和Export都必须先取得绑定exact Asset/Stream、source context和consumer request的fresh完整observation；
- strict binding、required stream facts、decode/capability与consumer专属policy全部通过后，本次消费可以继续；任一事实缺失、stale、missing、changed或unsupported都阻塞；
- observation、Recheck、decode成功、Preview frame或Export job baseline都不能把`None`改成baseline，也不能把unverified显示为match；
- 不提供`Accept Current Media`命令或恢复baseline的Media Panel动作、确认窗口、Project mutation、history entry、Undo/Redo语义或恢复建议；已有实现必须在原子cutover中删除；Strict Relink只恢复兼容位置，不建立baseline；Strict Stream Reselect只在用户明确选择并二次确认全部物理映射后更新既有Asset的Stream binding/confirmed set，不建立第二接受路线；
- 正式Import和明确Replace分别在自己的用户确认与Project原子事务内建立或替换baseline；Relink只改变兼容位置，已有baseline逐值保持，无baseline继续为`None`；
- Simple Plan不执行I/O且固定生成`baseline=None`；编译后由Preview/Export在各自请求中取得fresh完整observation，因此可立即消费而不修改Project。

## 7. 第一代 Import 用户事务

### 7.1 正式入口与作用域

- Import 必须从 Editor 中当前选中工程标签的正式入口发起，并可通过 Media Panel 的明确空状态进入。
- 文件选择支持单文件和多文件；用户取消文件选择时不创建事务、不检查文件、不改变 Project 或 dirty。
- Import 事务从创建到终态始终绑定发起标签。标签切换不得把确认或结果提交给新标签。
- 当前 Editor 已提供真实可用的 `MEDIA_IMPORT` 入口，当前标签 Media Panel 已提供 Strict Relink、Strict Replace 与 Strict Stream Reselect 入口；四者只在有 exact 当前标签、可接受的 ProjectSession 且不处于 modal/saving/closing 等阻塞状态时提交，不能显示无原因 disabled 的假入口。
- 第一代只处理用户明确选择的本地文件；不扫描文件夹、不递归导入、不监视目录、不上传文件。

### 7.2 用户可观察阶段

```text
选择文件
    -> pending checking
    -> 逐项检查结果与 Stream 确认
    -> 用户排除、复查或取消
    -> 提交前摘要
    -> committing
    -> committed | failed | cancelled | stale
```

这些是产品阶段，不预先规定内部状态类型或执行机制。

1. `pending checking`：每个所选文件立即有独立行和真实状态；检查未完成前不成为 Project Asset。
2. `review`：成功项显示 Stream；警告项说明影响；失败项保留原因和可做动作；unsupported/ignored Stream 不冒充导入成功。
3. `ready to submit`：只有满足 Stream 确认、重复政策和当前 Project 前置条件的项目进入明确有效集合。
4. `committing`：提交摘要被冻结；不能偷偷加入刚完成的其他结果，也不能把结果投向其他标签。
5. terminal：只在真实 Project 结果确定后报告成功、失败、取消或 stale。

### 7.3 逐文件检查结果

每个文件至少显示：

- 可理解的文件名和经用户请求可见的路径；
- checking、success、warning、failed、cancel requested、cancelled 或 stale；
- 受支持的 video/audio Stream；
- ignored/unsupported Stream 的类型与稳定原因；
- 文件级时长摘要，以及必要的 timing/display 警告；
- 是否需要用户确认 Stream；
- 重复、changed 或候选身份冲突提示；
- Retry/Recheck、从批次移除或返回等实际可用动作。

底层英文异常不得直接作为产品合同。相同稳定原因在 Import review、Media Panel 与诊断中应给出一致的中文解释和恢复建议。

### 7.4 移除失败项、复查与取消

- 失败项不会自动消失；用户可以从待提交集合移除它，也可以在条件修复后重新检查。
- 移除待导入项只改变 Import review，不改变 Project 或 dirty，也不是 Asset removal。
- 重新检查替换该项的旧 observation；迟到的旧检查结果必须被丢弃。
- Cancel 请求后立即停止新的检查派发并显示“正在取消”或“已放弃”；已经进入不可立即停止的底层调用时不能谎报 `cancelled`。
- 用户离开尚未提交的 review 时，必须明确其结果将被放弃；放弃 review 不触发 dirty 或关闭确认。

### 7.5 提交前摘要与终态

提交前摘要至少列出：有效文件数、排除/失败文件数、每项确认的 Stream、重复/变化处理结果和将新增或复用的 Asset 数。用户可以返回修改或确认提交。

多文件 Import 采用“用户明确确认的有效集合整体原子提交”：检查失败、被用户排除或未满足确认条件的项不进入有效集合；用户确认的有效集合一次全部成功或全部不变，不允许 partial commit。提交还必须满足：

- 不允许用户不知道哪些文件已经进入 Project；
- 每个提交结果可追踪到原 review 项；
- stale 标签、stale Project revision 或 stale媒体 observation 不能提交；
- 被报告为失败或取消的项不能留下隐藏 Asset；
- 失败不能留下部分 binding、部分 baseline、部分 history 或错误 dirty；
- 成功反馈只在对应持久 Project mutation 完成后出现。

### 7.6 Project、dirty 与 Undo/Redo 边界

- probe、review、Stream 选择草稿、从 review 移除、取消和提交失败不改变 Project，不造成 dirty。
- 成功新建或复用 Asset 的实际 Project 变化必须刷新完整 document snapshot、递增媒体所依赖的 Project revision 并造成 dirty。
- 一个确认后的有效集合形成一个用户可理解、可撤销、可重做的 Project history事务；Undo 撤销该事务实际创建或改变的Asset结果，Redo恢复相同Asset identity及已确认的持久Stream结果。
- Import history必须明确是Project事务，不得伪装成Timeline Clip编辑；它与其他Project/Timeline事务的统一用户可见排序、技术owner和内部history结构留给后续Architecture/Contract。
- Import 不创建 Clip、A/V link 或 Timeline Clip编辑结果；只有后续成功 Add to Sequence 才产生相应 Timeline/Editing 事务。
- Save 成功才清 dirty；Import 成功后即使 Timeline history cursor仍在 saved cursor，也必须保持 dirty。

### 7.7 保存、关闭与标签切换期间

- `SAVING` 期间可以继续查看已有 Asset、稳定 observation 和已完成 review；新的 Project commit 必须禁用或等待，不能绕过持久 mutation gate。
- 保存开始前已经运行的只读检查/代表缩略图可以按 `OPEN-021` 有界继续；结果仍需匹配标签、Asset 和媒体 revision。
- 标签切换不取消已锁定允许继续的检查，但新前台标签优先；review 和提交权仍属于原标签。
- 关闭含未提交 review 的标签时可以放弃该 review，不增加 dirty 保存分支；若提交已经进入不可分割的 Project mutation 边界，关闭必须等待真实 terminal 或安全取消后再继续。
- 标签成功关闭后，所有迟到检查、thumbnail 或提交结果都被丢弃，不能复活标签。
- 第一代同一文件在不同工程中必须分别导入；两个标签不共享 Asset identity、binding、selection、relink 决定或任务接受权。

## 8. 多流容器与 Stream 确认

### 8.1 可理解展示

每条物理 Stream 必须按容器全局身份展示，至少包含：

- kind 与全局 container stream index；
- 可用时的 format-specific ID；
- 视频的尺寸、时长、cadence 状态、可用帧率和 display transform 摘要；
- 音频的语言、声道/布局、sample rate 和时长等可取得信息；
- 相对 Asset presentation origin 的开始偏移，以用户可理解的精确时间呈现；
- supported、ignored 或 unsupported，以及原因。

显示顺序可以为阅读服务，但物理身份永远来自全局 index/kind/optional format ID。UI 不得按显示顺序重新编号并把该编号保存为 binding。

### 8.2 支持流、忽略流和不支持流

- supported A/V Stream 可以进入用户确认；video-only 和 audio-only 都是合法媒体。
- subtitle、data、attachment、attached picture 或其他当前不支持的 Stream 必须列为 ignored/unsupported，不创建伪 Core Stream。
- 只要至少有一个可用 A/V Stream，存在 ignored Stream 不应使整个文件必然失败；用户必须看见忽略内容和影响。
- 没有任何受支持 A/V Stream 时文件失败，不能导入空 Asset。
- timing 或 display transform 无法可靠建立时，应给出相应文件/Stream 失败，不得假设零 offset 或 identity transform。

### 8.3 确认行为

- 多视频、多音频容器不自动选择第一条流。
- 产品可以提供“推荐”或预选，但提交前必须有用户确认动作；预选不是 silent binding。
- 视频素材允许明确选择“无音频”；该选择不能在后续 Add 或 Preview 时又自动寻找唯一音频。
- video-only 不显示虚假的音频错误；audio-only 不显示失败的缩略图解码，而使用明确音频占位。
- 原始音频 Stream 选择只说明源媒体身份，不决定 Timeline 轨道、channel patch、声道映射、clip level 或最终混音。
- Asset 保留全部受支持 Stream，并持久区分用户已确认/默认使用集合；保存重开必须恢复该确认结果，不能重新猜测第一条或唯一同类流。ignored/unsupported Stream 不进入 Core Stream。

### 8.4 严格 binding

确认后任何物理消费都按以下顺序：

1. binding 存在；
2. 全局 container stream index 存在；
3. 物理 Stream、binding 与 Core Stream kind 一致；
4. 非空 format ID 一致。

任一失败分别显示 unbound、index missing、kind mismatch 或 ID mismatch；不扫描替代 Stream、不解析 Core Stream ID、不改写 Project。既有 Asset（包括已被引用的 Asset）允许进入严格原子 Stream重选；只有全部现有引用、source范围、时间和下游语义仍合法时才能整体成功，任一不合法则整体拒绝。

## 9. 重复、变化、Offline、Relink、Replace 与 Stream 重选

### 9.1 共同锁定边界

- “再次 Import”“文件 changed”“Relink”“Replace Media”和“重选 Stream”是五个不同用户动作。
- observation 可以改变 online/changed/error 投影，但不改变 Project、URI、binding 或 dirty。
- Relink 只为同一兼容媒体引用恢复位置；不能改变内容意图或物理 Stream 选择。
- 已有可比较expected baseline时，Relink候选必须同时满足严格结构检查和未来声明的同媒体/revision比较语义；内容/revision不匹配必须拒绝，绝不以更新baseline把候选“变成同一媒体”。
- 第一代交付与 Relink 分离的明确 Replace Media；它以影响摘要、用户确认和失败原子性接受内容变更，不能借 Relink 隐式执行。
- Stream 重选改变物理 Stream identity；既有及已引用 Asset 均可发起，但只有全部引用仍合法时才能严格原子成功。它必须单独显示受影响 Clip/Preview/Export，不得伪装为 Relink。
- 任一不兼容、取消、stale 或失败路径保持原 URI、Stream、binding、Clip、history 和 dirty 状态。

### 9.2 保守同源识别与独立 Replace 的锁定矩阵 — `OPEN-009`

`OPEN-009` 已锁定保守、可证明的同源识别：能证明同源时聚焦或复用既有 Asset，不能证明时不静默合并，不同路径默认视为独立来源；changed 只能通过独立原子 Replace 接受，不能退化为 Relink。

| 情况 | 用户看到什么 | 新 Asset | Project / dirty | 既有 Clip/Stream/binding | Preview / Export |
| --- | --- | --- | --- | --- | --- |
| 同一路径再次 Import，当前 observation匹配 | “工程中已有该素材”并定位/复用既有 Asset；用户可以取消 | 否 | 无变化、无 dirty | 全部不变 | 继续使用既有引用 |
| 路径别名可证明指向同一文件 | 说明别名与既有 Asset 的关系并定位/复用，不静默创建第二项 | 否 | 无变化 | 全部不变 | 不受影响 |
| 路径别名无法可靠证明 | 说明无法确认是否相同；用户继续Import时作为独立来源，不声称已去重 | 是 | 新建时 dirty | 新 Asset 独立 identity | 各自验证 |
| 不同路径但内容相同 | 默认视为两个独立来源，不用轻量签名声称强内容去重 | 是 | 新建时 dirty | 不共享 Asset/binding/relink | 各自 revision |
| 同路径内容已变化 | 明确 changed，阻止 silent consume；提供恢复原文件、明确 Replace 或返回 | Import 不自动新建或覆盖 | observation无 dirty；Replace 成功才 dirty | Replace 前全部保持 | 受影响 source Preview/Export 阻塞 |
| 文件移动或丢失 | offline，显示引用位置和受影响对象 | 否 | observation无 dirty | URI/binding保持 | 受影响 Preview/Export 阻塞 |
| 有baseline且严格Relink候选匹配 | 显示“恢复同一素材位置”及结构、内容/revision验证结果 | 否 | 成功只更新定位引用和必要的位置预期并dirty | 内容/revision预期、Asset/Stream identity、binding语义和Clip不变 | 新位置fresh observation后恢复 |
| 有baseline但候选revision不匹配 | 明确“不是预期媒体”，拒绝Relink；提供独立Replace、恢复原媒体、Import新Asset或返回 | 否 | URI、baseline和dirty不变 | 全部不变 | 继续阻塞，不得借Relink接受 |
| 无baseline且严格Relink结构兼容 | 明确只能恢复位置，无法做跨重开变化比较 | 否 | 成功更新定位引用并dirty，但不建立baseline | Asset/Stream identity、binding语义和Clip不变，状态仍unverified | 新位置取得fresh完整observation后按共同admission消费 |
| 严格 Relink 候选结构不兼容 | 逐项说明 binding/timing/transform/range等不兼容 | 否 | 无变化、dirty不变 | 全部不变 | 继续阻塞 |
| 用户明确 Replace Media | 显示内容替换、影响的 Stream/Clip 数和重新确认要求 | 否；原子修改既有Asset媒体引用 | 完整原子成功才 dirty | 只有显式兼容映射与所有引用合法时整体更新；否则拒绝 | 成功后全部失效并按新 revision恢复 |
| 用户重新选择 Stream | 显示旧/新 global identity 与全部受影响引用，包括已引用Asset | 否 | 完整原子成功才 dirty | 目标 Core Stream/binding按明确选择变化；placement和A/V link不静默改变 | 相关结果失效；失败继续使用旧选择 |

### 9.3 changed 的用户行为

- changed 只表示当前 observation 与已知 revision 基线不匹配，不等于 offline、decode failure 或恶意文件。
- changed 状态下不得静默继续显示旧缩略图冒充当前内容，也不得让 Preview/Export 无提示地使用新字节。
- `Recheck` 只重新建立 observation；只有它与既有 expected baseline 匹配时才可清除 changed，不修改 Project，也不以新 observation 覆盖预期。
- 接受不同内容必须进入独立、明确、原子的Replace；用户也可以恢复原媒体、将新内容作为新Asset Import或安全返回。用户只移动同一文件时应进入严格Relink。
- 当前轻量 revision 无完整内容哈希，产品必须诚实说明“未发现变化”不等于密码学内容证明。

### 9.4 严格 Relink 兼容底线

所有候选都必须让已持久引用的 Stream 继续按原 global index、kind 和可选 format ID 严格定位，并保持现有 Clip 所依赖的 source 范围、presentation offset、cadence/sample rate、display transform 等语义兼容。任何必要条件无法证明时拒绝 Relink，不用唯一流、相似文件名、扩展名或数组位置替代。

已有可比较 expected baseline 时，还必须满足未来声明的同媒体/revision比较语义。候选与既有内容/revision预期不匹配时：

- Relink 必须拒绝，URI、expected baseline、Stream、Clip、history和dirty全部保持；
- 不得覆盖或重置 expected baseline，不得把候选 observation 当作新的预期；
- 只能引导到独立 Replace、恢复原媒体、Import 为新 Asset 或安全返回；Relink 本身不得接受候选。

没有可比较baseline时，候选可在上述严格Stream、binding、时间、范围和变换检查全部通过后恢复位置；结果仍为`unverified`且不得显示`match`，新位置取得fresh完整observation后按§6.5共同admission消费。

成功 Relink：

- 只改变当前标签中同一 Asset 的定位引用和必要的位置相关预期；已有内容/revision baseline保持不变，无baseline时也不建立它；
- 不创建新 Asset，不重选物理 Stream，不修改 Clip source/timeline range；
- 刷新完整 document snapshot并造成 dirty；
- 使相关thumbnail、Source/Program Preview和Export observation失效，再从新位置建立fresh observation；无baseline时仍保持unverified，但不额外阻塞fresh消费。

Recheck 在 Relink 前后都只产生 observation，不能接受媒体、建立 baseline 或把 revision 不匹配候选变成合法 Relink。

### 9.5 既有 Asset Stream 重选边界 — `OPEN-052`

既有 Asset（包括已被 Clip/Sequence 引用的 Asset）允许严格原子重选 Stream。这为 referenced unbound legacy Asset 提供恢复路径，但不会降低任何合法性门槛：

- 不提供任何第一流、唯一同类流、扩展名、Stream ID 或数组位置 fallback；
- 提交前显示旧/新global identity、全部引用与受影响Preview/Export；
- 当前 Media Panel 的独立 `Reselect Streams…` review 必须展示当前 Core Stream/confirmed selection、候选物理 Stream 的 global index、kind、format ID 与影响摘要；新鲜证据的 global index、kind、format ID 与现有 binding 全部匹配时可预选现有映射及确认集合，不匹配时保持待选，不得猜测或自动提交；第一次检查和第二次确认都必须来自同一标签当前语义目标的 fresh 完整证据；
- 用户必须复查逐条映射并再次确认；取消、切候选、切标签、关闭标签或迟到结果不得提交；Router 不信任 confirmation 中的 accepted/no-op/影响摘要，而是重新取得 fresh evidence 计算 admission；
- 失败、取消或 stale 时，旧 Stream、binding、Clip、history 和 dirty 全部不变；
- Relink 不能代替 Stream 重选，Stream 重选也不能静默改变 Timeline placement 或 A/V link；
- 只有全部现有引用、source范围、时间和下游语义仍合法时才能整体成功，否则整体拒绝；
- 成功造成dirty并使相关thumbnail、Source/Program Preview、proxy/cache与Export observation失效；
- 已有 expected baseline 时，fresh comparison 为`MediaBaselineChanged`的Reselect必须拒绝并引导独立Strict Replace；成功Reselect逐值保留原expected baseline，原值为`None`时仍为`None`，不能把当前observation写回baseline。成功恰有一个 Project history transaction，保存重开恢复全部 Stream、confirmed set 与 binding，Panel、Preview、Export 从 fresh Project 重建。

### 9.6 媒体 URI 与 Save As 不变量 — `OPEN-050`

媒体 URI 采用锁定的混合政策：工程目录内使用明确 project-relative URI，工程目录外使用绝对本地 URI。并遵守：

- relative URI 始终相对工程目录解释，绝不按 current working directory 解释；改变应用启动目录不得改变 online/offline/changed 结果；
- Save As 默认保持每个既有 Asset 已解析到的物理目标，不能仅因工程路径变化而静默改指另一文件；
- 工程文件移动、工程目录整体移动和 Save As 后，用户看到的 online/offline/changed 必须能由混合URI政策、expected baseline 和当前 observation 解释；
- Copy/Package Media 是未来独立动作；Save As 不暗中复制、移动、重命名或打包源媒体。

## 10. Media Panel 产品要求

以下要求定义完整 Media 管理阶段的产品边界。当前产品已提供正式 Media Import Review，以及按工程标签隔离的
Media Panel observation：空状态复用 Import action、Asset 列表/详情、选择、选中项 Recheck、Strict Relink、changed
状态的 Strict Replace 和既有 Asset 的独立 Strict Stream Reselect。Relink/Replace/Reselect 提供候选选择、异步严格
检查、兼容/影响摘要、取消与二次新鲜度确认；Replace 明确显示内容替换，Reselect 明确显示当前/候选 Stream、confirmed
selection及受影响 Stream/Clip/Preview/Export，并经唯一 Router/ProjectSession 提交。Media Panel 还提供单个
未引用 Asset 的正式“从工程移除”入口：确认前显示完整引用情况与不删除磁盘文件说明，已引用时结构化拒绝并可定位
Timeline 引用，成功经同一 Router/ProjectSession 原子提交。Media Panel 还提供仅当前标签会话内的 Asset 名称搜索与
稳定排序（导入顺序/名称/时长，可升/降序），以及可组合的类型、可用性和 Timeline 引用筛选。
类型中的 Video 包含 AV，Audio only 排除含视频素材；可用状态消费现有 observation 投影，
Online 为 match/unverified，Offline or missing 为 missing/offline，Changed 为 changed，
Needs attention 排除 match/unverified/checking；引用筛选遍历当前 Timeline 的真实 Video/Audio Element 引用。
搜索、排序和筛选均仅影响当前标签显示，不写入 Project，不产生 history/dirty/revision，也不改变
Asset identity、binding 或 observation；重新检查和工程编辑后投影按新状态更新，隐藏选择后恢复筛选可恢复选择。
当前尚未交付持久 bins、批量清理、跨标签搜索、搜索/排序/筛选状态持久化、metadata override、proxy 或磁盘 cache。
代表缩略图使用 `movix.media` 的可重建内存 artifact/cache；Source/Timeline placement 与 filmstrip/waveform
的当前能力由 [Context](../PROJECT_CONTEXT.md) 和相应领域 Contract 拥有，不由此处的旧面板批次范围限制。

### 10.1 Asset 摘要

每个 Asset 至少显示：

- 可理解名称和必要的路径消歧；
- 时长或“未知/多流时长不一致”的诚实摘要；
- representative thumbnail 或明确占位；
- 已确认 Stream 摘要；
- online/offline、unknown/unverified/match/changed、unbound、binding mismatch、decode failure 等必要状态；
- 当前后台任务徽标与真实阶段；
- 局部错误和可用恢复动作。

长中英文名称必须可辨识；完整路径默认不铺满卡片，鼠标悬停卡片时可以看到脱敏或完整定位信息。

素材卡片以统一网格展示：同一视图中所有卡片等宽等高，按 `Project.assets` 顺序从左到右、从上到下排列；
缩略图区域统一为 16:9，画面按真实显示变换居中留边，不拉伸、不裁切；名称占固定最多两行区域，因此
状态文案、占位和缩略图迟到都不能改变卡片尺寸。卡片悬停提示是 Asset 详情的唯一呈现位置：最小内容为
完整名称、完整路径、时长、已确认 Stream、当前状态与必要恢复说明；面板不再保留常驻详情区，其空间
归还素材网格。卡片本身仍保留缩略图、名称与必要的异常/离线状态标识，恢复动作仍走既有面板入口。
本段显式替代此前“卡片高度随素材显示宽高比变化 + 常驻详情区”的旧要求，两者不得并列执行。

### 10.2 选择、焦点与键盘

- 第一代最低支持单选，用于选中项动作（Recheck/Relink/Replace/Reselect/Remove）、Source Monitor 交接和 Add to Sequence；多选用于批量复查、状态查看和未来 P1 组织动作。
- 多选不自动把多个 Asset 加入 Timeline，也不隐式创建批量编辑。
- Media selection 只属于当前标签，并与 Timeline Clip selection、Source Monitor range 和 Program playhead 分离；点击 Asset 不修改 Project、Clip 或 playhead。跨 Panel 的可见 selection 是否互斥，留给 Workspace/Timeline 焦点规则决定。
- Media focus 下 `Delete` 不得删除 Timeline Clip。
- 首次P1交付Asset移除后，Media focus下的Remove/Delete只对未被任何Clip/Sequence或其他持久对象引用的Asset发起影响检查与确认；已引用时拒绝并定位引用，绝不级联删除Clip。该P1能力尚未实现前不得显示误导性可用入口。
- Import review 中移除待提交文件与 Project Asset removal 是两个动作，必须使用不同上下文和反馈。
- 焦点指示、offline/warning/selection 不只依赖颜色；关键路径应能用键盘定位、通过卡片悬停提示或无障碍名称查看详情、确认或取消。

### 10.3 任务徽标与 stale 隔离

- checking、thumbnail、relink checking、proxy/analysis 等徽标显示真实状态，不把请求已接受写成完成。
- 当前标签优先；后台标签只显示归属明确的摘要，不把详细进度塞进当前标签。
- Asset 被移除、Stream 重选、媒体 revision变化、工程重开或标签关闭后，旧结果必须被拒绝。
- 关闭 Media Panel 只隐藏视图，不自动取消仍被产品政策允许继续的任务。

## 11. Representative Thumbnail 与其他画面的边界

### 11.1 三类画面不得混淆

| 画面 | 用户目的 | 时间语义 | R1b 边界 |
| --- | --- | --- | --- |
| Media representative thumbnail | 在 Asset 列表中稳定识别素材 | 一个稳定、确定、revision-aware且可解释的 Asset/Stream presentation time | 使用独立代表图政策；v1显示规格、采样和artifact规则见 Expected Media Baseline §19.6；普通cache预算服从`OPEN-076` |
| Source Monitor frame | 浏览源、播放、逐帧和设置 source range | 当前 Source Monitor position | Preview/Monitoring 详细需求拥有交互 |
| Timeline Clip filmstrip | 随 Clip trim、可见宽度和缩放识别 Timeline 内容 | Clip source mapping + Timeline 可见范围 | Timeline 详细需求拥有密度、重采样和 trim-sensitive 规则 |

Media thumbnail 不能冒充 Source Monitor 当前帧；Timeline filmstrip 也不能长期复用一个 Asset 代表图来掩盖入点变化。

### 11.2 共同帧语义

- representative thumbnail 必须来自用户确认的视频 Stream，而不是文件中的第一条视频。
- 多个视频 Stream 均被保留时，代表图必须使用已持久确认的代表/默认视频 Stream；尚未明确时显示待确认占位，不按显示顺序或唯一性猜测。
- 请求时间位于 Asset presentation-time 语义中，并正确考虑 Stream `presentation_offset`。
- VFR/unknown cadence 不得伪造 CFR frame number；返回的画面必须对应可证明的物理 presentation 语义。
- 必须应用保存的 display transform；不得把 coded orientation 直接当作用户画面。
- 色彩 metadata 的解释与显示转换交给 Color 详细需求；thumbnail 必须保留 unknown/conflict，不私自猜色彩。
- audio-only 使用稳定的音频素材占位；offline、unbound、binding mismatch 和 decode failure 使用可区分的占位或文字/图标组合。
- 占位图不是成功 thumbnail，不能清除错误或可用性状态。

### 11.3 失效、缓存与多标签

以下变化必须使代表图失效：

- 媒体 revision变化；
- 确认的视频 Stream 或 binding变化；
- presentation offset 或 display transform变化；
- 成功 Relink/Replace；
- 采样政策、请求显示规格或 thumbnail 实现 revision变化。

每个请求/结果必须绑定工程标签、Asset identity、Stream/binding、媒体 revision、请求时间和 generation。迟到结果不得覆盖新请求。缓存可删除、可重建、不进入 Project/history/dirty；默认只在本地保存，用户清缓存不损坏工程。后台生成遵循 `OPEN-021`：有界继续、当前标签优先，压力时可以暂停或丢弃可重建结果并如实显示恢复方式。

### 11.4 Media代表图与Timeline filmstrip分离政策 — `OPEN-008`

`OPEN-008` 已锁定方案B：Media使用稳定、确定、revision-aware的Asset代表图；Timeline filmstrip必须随可见范围、zoom和trim变化按Clip source mapping重新采样。Media代表图不能冒充Source Monitor当前帧，Timeline也不能长期复用单张Asset代表图掩盖source mapping变化。代表图v1的显示规格、采样和重建内存cache见 Expected Media Baseline §19.6；Timeline密度和重采样算法仍待后续Contract/实现验证，这些参数尚未实现不表示`OPEN-008`仍处于待决状态。

### 11.5 共享媒体取样与证据复用

Media代表图、Timeline filmstrip与未来AI上下文应复用一致的媒体身份、准确取样和失效语义，同时保留各自的选帧目的。此处固定产品要求，不新增Project字段、公共API或分析入口；具体解码、调度和缓存契约由后续Architecture/Contract确定。filmstrip是下一真实消费者，AI需求见[AI Editing §12.6](AI_EDITING_REQUIREMENTS_V0_1.md#126-视频剪辑-agent-与检索证据)。

- 每个可消费样本必须能追溯到明确Asset、已确认Stream/binding、当前媒体revision、请求的source presentation time或范围、实际取得的帧时刻及生成规格。无法证明来源或时刻的图片不能标为准确媒体证据；图片序号、文件名与像素位置不能代替这些信息。
- 共享的是取得和验证样本的能力，选帧规则仍按用途分别解释：代表图用于稳定识别Asset，filmstrip由Clip mapping与可见范围决定，AI上下文由任务及授权范围决定。某用途已有图片不代表其他用途的范围、精度或授权已经满足。
- 编码关键帧、随机访问点与GOP用于解码定位和复用，不能直接标为镜头边界、内容代表帧或精彩片段。允许合并邻近取样、复用解码工作或有效图片，但最终准确画面仍须满足原时间请求；不得为命中缓存把请求移到附近编码关键帧，也不得把开放GOP假定为可独立解码单元。时间线允许先显示有明确临时状态与实际PTS的附近关键帧，再自动精修（`MA-SC-052`）；该临时阶段不改写请求时刻，也不向其他用途提供准确证据。
- 样本可复用性与消费者接受权分别校验。媒体身份、revision、时间及生成条件等价时可以复用有效样本；每次交付仍须验证当前标签、用途、scope及generation。旧请求被撤销后，其迟到结果不能获得新请求的接受权；底层复用不能跨越媒体准入或AI发送授权。
- 取样、取消、缓存清理、失败与重建不改变Project/history/dirty。不可立即停止的解码应先撤销接受权，不能谎称计算已停止。队列、解码工作与消费方持有的派生图片均须有界，资源压力及恢复遵循[Performance §8](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md#8-响应性资源竞争与多标签)。
- 本阶段不因未来AI用途自动执行全素材镜头检测、转写、OCR或embedding，不建立通用分析数据库。共享能力须由真实媒体消费者驱动；AI工具协议、短片段生成和语义索引在对应工作流交付时再接入，遵循`OPEN-078`。

验收场景（`MA-SC-051`–`MA-SC-052` 已交付并自动验证；`MA-SC-053`–`MA-SC-054` 的自动证据见 [Filmstrip §10](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) 与 [Color Contract §11](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)，物理窗口/DPI 仍 `DEFERRED`）：

| 场景 | 操作 | 通过条件 |
| --- | --- | --- |
| `MA-SC-051` 同源不同用途取样 | 同一已确认Stream用于代表图和多个不同source范围的Clip，含VFR、非零offset与display transform | 代表图保持其既有政策；各Clip最终图片可追溯到各自准确取样时刻，临时图按 `MA-SC-052` 区分质量并记录实际PTS；复用不造成错Stream、错范围、错方向或伪造帧号 |
| `MA-SC-052` 编码结构与取样分离 | 使用长GOP及可支持的开放GOP素材，请求关键帧之间的多个时刻 | 时间线可先显示附近关键帧临时图，必须区分临时状态、记录实际PTS，并自动精修；临时图不充当准确证据或准确缓存。最终图片按PTS与取样政策确定，不能统一替换为GOP起始画面；最终批量与独立取样语义一致；解码失败诚实报告 |
| `MA-SC-053` 复用与接受隔离 | 取样期间改变媒体revision、切换/关闭标签或取消；再请求仍合法的同源样本 | 旧结果不能覆盖新消费者；合法复用须重新通过当前接受校验；无Project/history/dirty变化，也无隐式网络发送 |
| `MA-SC-054` 缺失颜色元数据的默认解释 | 导入并播放未声明 primaries/transfer/matrix 的普通 SDR 素材（8-bit、≥720p），再播放声明 HDR/广色域/10-bit 或 metadata 冲突的素材 | 前者导入后即可预览与编辑，无需先手动确认：事实仍报告“未声明”，同时使用唯一、可追溯的 BT.709 limited 默认解释并提示受影响字段；Preview 与 Export 消费同一解释，Export 把它记录为结构化 assumption 且不改写工程。后者不得被静默当作普通 SDR，仍显式阻塞（详见 [Color Contract §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)） |

## 12. Add to Sequence / Timeline 交接

- 只能从当前前台标签中已提交且当前状态允许消费的 Asset/Stream 发起；无baseline的Asset保持unverified标签，但fresh完整observation、严格binding、stream事实与Add policy均满足时可以Add，不能要求已删除的Accept事务。
- Media selection 表示“用户选中了哪个 Asset”，不等于 Source Monitor 的 source range，也不等于 Program playhead、Timeline selection 或轨道 target。
- Source Monitor对unverified媒体的观察和source range都不建立baseline。用户已设置source range时，交接携带该明确范围；没有范围时采用全源、要求先设范围或其他政策，由Preview/Timeline详细需求决定，Media不猜。
- 第一代唯一当前 Sequence 来自当前标签；Media 不允许选择后台标签或跨工程目标。
- 正式 Media Panel 允许对当前标签已提交 Asset 发起直接拖动到可见 Timeline 轨道或空 Timeline 编辑画布（direct-manipulation Add）；Media 只交付被拖 Asset 的拖动身份与指针位置，目标轨、精确时间、参与分量、伴随分量目标、source range 求值、A/V link 与原子事务均由 Timeline/Editing/app owner 决定（见 [Workspace Lifecycle §28.10](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Timeline Requirements `TE-REQ-052A`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)）。当当前 Project 的 `timeline.tracks` 为空时，Timeline/Editing 在同一 transaction 中创建实际参与分量所需的 Track 并落卡；Media 不拥有建轨规则、默认命名或默认 lock 状态。Media Panel 不建立第二套配对/范围算法；跨标签拖放被拒绝（`OPEN-025`）。
- Append、Insert、Overwrite、目标轨、patch、同步锁、共同合法范围和 A/V link 由 Timeline/Editing 详细需求决定。
- Media UI 只提交 Asset/Stream/source selection intent；不得计算 Timeline end、placement、range intersection、Clip ID 或 A/V link。
- 成功结果进入同一 Core Project，并作为一个用户可理解、可撤销、可重做的编辑事务进入 Timeline history；Import history 与它分开。
- 任一前置条件、范围、轨道、binding、媒体 revision 或 Core 校验失败时，不留下 Clip、半 link、history entry 或错误 dirty。
- 第一代禁止把 Asset/Clip 从 A 标签 Add 到 B 标签；同一文件必须在 B 独立导入。

## 13. P1/P2 专业能力边界

### 13.1 P1 Asset 移除 — `OPEN-015`

首次P1只允许移除未被任何Clip/Sequence或其他持久对象引用的Asset：

- 移除是持久 Project mutation，成功后 dirty；取消、失败或stale保持Project、引用、history和dirty不变。
- 必须先显示 Asset 是否被 Timeline、Sequence 或未来其他持久对象引用。
- 已引用时拒绝并定位引用，不级联删除Clip或其他持久对象。
- 未交付前不显示可点击但永远失败的删除功能。
- Import review 移除候选不等于 Asset 移除。

级联删除、替换后删除、批量清理、bins/搜索/排序与 metadata override 不属于首次P1锁定范围；本次交付的入口只处理单个选中且未被引用的 Asset，Core primitive、editing `RemoveMediaAssetEdit`、唯一 Router 与 Qt 确认/拒绝反馈已按本条接线。

### 13.2 P1 bins、搜索、筛选、排序与 metadata — `OPEN-028`

首次P1采用受控层级bins、常用搜索/筛选/排序和受控metadata：

- 用户可理解的受控层级bins组织；
- 按名称、类型、online/offline等常用条件搜索和筛选；
- 按名称、时长、导入顺序等常用字段稳定排序，且不改变媒体 identity；
- 区分原始 observation metadata 与用户 override；
- display name、notes、tags等低风险override可以查看、恢复和保存重开；
- timecode、帧率、色彩、声道等有领域后果的override必须等待对应领域详细需求和Contract。

本范围不预建通用资产数据库，也不允许以任意字符串override绕过Audio、Color、Timeline或时间语义。

### 13.3 P1 proxy/cache/background analysis — `OPEN-038`

首次P1继续采用`OPEN-038`锁定的cache管理、用户控制proxy和有限background analysis，并按R1k进一步量化：

- 明确区分原媒体、proxy、thumbnail/cache 和分析结果；
- proxy生成、启用、取消、失败、磁盘压力、失效和当前使用状态可观察；
- proxy/cache 不改变 Asset/Stream identity、Clip source time 或 binding；
- stale proxy或分析结果不得使用或覆盖新媒体 revision；
- 默认本地生成，不静默上传；
- 清除可重建文件不损坏 Project。

编辑/Preview可以使用有效proxy；Export默认要求原媒体，原媒体offline时明确阻塞。background analysis只纳入已有明确消费者和失效规则的结果，不建设通用分析数据库。

- `OPEN-075`：产品可根据分辨率、codec复杂度、掉帧或资源压力提出非阻塞proxy建议，显示准确对象与预计空间；只有用户确认后才生成，“优先proxy”也只在结果fresh、完整且有效时自动用于Preview。
- `OPEN-076`：普通可重建cache默认预算为cache卷10%，下限50GiB、上限300GiB，安全空闲为50GiB与卷容量10%较大者；只自动清理普通可重建cache，proxy默认由用户管理。预算下限不是预分配，安全余量不足时新增cache可降为零。
- `OPEN-077`：Media派生任务服从固定前台优先；当前标签优先但后台不得永久饥饿，资源允许时取得可观察进展，否则显示等待原因和恢复动作。
- `OPEN-078`：首次P1只允许Media代表图、Timeline waveform/filmstrip、当前Program scopes和AI任务明确请求的有界上下文；消费者必须已经有审核用途和真实交付入口，未交付消费者不得提前自动运行。

### 13.4 P2 multicam 素材准备 — `OPEN-046`

首次P2的Media素材准备支持选择一组已导入Asset/Stream，并提供timecode同步入口、音频同步入口和手动offset；用户可确认角度名称、顺序、逐角度结果与失败隔离，并保存可审计的准备结果。自动分析只能提出候选，不能静默改写源时间或binding。

Media不拥有多机位监看、实时角度切换、切点、精修或节目输出；这些仍属于Timeline/Preview后续详细需求。

## 14. 错误、反馈、性能与隐私

### 14.1 产品错误分类

| 类别 | 用户可观察说明 | 恢复边界 |
| --- | --- | --- |
| dependency missing | 当前本地媒体能力不可用，不伪装文件损坏 | 安装/修复受支持 runtime；不联网 fallback |
| file missing / not file / access denied | 路径不存在、不是普通文件或无权限分别说明 | 定位、修权限、返回；Project不变 |
| open / probe failed | 容器无法打开或可靠 observation无法建立 | Recheck、选择其他文件、Details |
| expected baseline missing | 当前媒体可观察但没有可供变化比较的持久预期，显示unverified而非match | fresh完整证据及consumer policy满足时可Source/Add/Program/Export；Recheck不建立baseline，正式Import/Replace才建立或替换baseline |
| no supported streams / unsupported streams | 无可用 A/V 为文件失败；有可用 A/V 时其他流作为 ignored warning | 移除、继续有效流或返回 |
| timing unavailable | 不能取得精确 presentation timing | 该 Stream/文件不导入，不假设零 |
| transform unsupported | 显示变换无法无损解释 | 拒绝相关视频，不降级 identity |
| unbound / index missing / kind mismatch / ID mismatch | 分别说明严格 binding 的哪一步失败 | 位置变化可尝试严格Relink；物理流变化进入严格原子Stream重选，已引用Asset也只有全部引用合法时成功；两者均不fallback |
| decode failure | 文件和 binding可用，但目标数据无法解码 | Retry/Recheck/Details；不改 Project |
| changed during task | 任务开始后的媒体 revision 已变化 | 当前结果 stale；重新检查 |
| cancellation requested | 产品已收到取消，但任务尚未到 terminal | 保持响应，等待或放弃结果 |
| cancelled | 已确认本次任务没有提交 Project 变化 | 可重新开始 |
| stale result | 结果属于旧标签、旧 Asset、旧 revision 或旧 generation | 静默拒绝应用，并在仍相关时提示 Recheck |
| disk/cache pressure | 可重建结果无法继续保存或被暂停/清理 | 说明影响、清理/重试；不损坏 Project |

### 14.2 反馈层级

- Import review 内显示逐项进度、Stream 和错误；不把文件级检查失败升级为全应用阻塞。
- Media Panel 显示 Asset 长期状态和恢复动作；跨区域受影响时可以有带工程名的非模态通知。
- 必须选择的 Stream、Replace 影响确认或破坏性 Asset 移除可以使用阻塞式确认；普通 probe、thumbnail 和 decode failure 不应反复弹窗。
- 任一成功、失败、取消或 partial result 都必须说明影响了哪些文件/Asset，不能只写控制台。
- disabled/不可用动作应给稳定原因；尚未实现的能力不应进入产品表面。

### 14.3 性能测量场景

`OPEN-012`当前保留M公开基线与A基础专业规模软建议，并要求后续观察诚实报告以下Media场景；本节不设固定设备档、固定数值或正式 campaign 门：

- 选择大量文件后出现第一条可理解反馈的延迟；
- Project 激活后大量 Asset 初始异步检查的首个状态、逐项完成与前台可操作性；
- 混合大文件、多流、损坏文件时逐项检查和取消响应；
- checking/thumbnail 期间窗口移动、标签切换、编辑、保存和关闭响应；
- 当前标签优先与后台标签继续时的公平性、有界队列和内存占用；
- 大量 Asset 的 Media Panel 首次显示、滚动、搜索和状态刷新；
- representative thumbnail 冷缓存、热缓存、失效和磁盘压力；
- Relink 候选检查、changed 复查和 stale 结果拒绝；
- P1 proxy/cache/background analysis 与 Preview/Export 竞争资源时的行为。

超过建议规模时必须诚实提示影响，不能静默丢 Project mutation、无限排队、永久 busy 或退出挂起。

### 14.4 隐私与本地闭环

- Import、probe、thumbnail、Relink 检查和可重建 cache 默认本地完成；断网不影响已声明闭环。
- 默认日志和诊断不包含媒体内容、完整 Project 或未经确认的完整本地路径；界面按必要最小化显示路径。
- 用户显式查看路径、打开日志或复制诊断摘要是独立动作；摘要仍须脱敏。
- 任何未来 AI、proxy service 或云分析要发送文本、代理或原媒体，必须先满足 `PRI-001`/`AI-007` 的告知与授权，不能由 Media 后台任务顺带上传。
- cache/proxy 清理应只触及 Movix 精确拥有的派生文件，不按宽泛路径删除用户媒体。

## 15. 决策登记

### 15.1 已锁定且不得重开

| 决策 | 已锁定结果 | R1b 影响 |
| --- | --- | --- |
| `OPEN-008` | 方案B：稳定、确定、revision-aware的Media代表图与zoom/trim-sensitive Timeline filmstrip分离 | Media不冒充Source当前帧；Timeline按可见范围、zoom、trim与source mapping重采样，量化参数留给后续详需 |
| `OPEN-009` | 方案A：保守可证明同源；不能证明不合并；第一代交付独立原子Replace | changed不经Relink接受；Replace显示影响摘要，失败保持全部旧状态，不声称完整内容哈希 |
| `OPEN-015` | 方案A：首次P1只移除未被任何持久对象引用的Asset | 已引用时拒绝并定位，不级联删除Clip；成功dirty，失败/取消全不变 |
| `OPEN-021` | media/thumbnail 有界继续、当前标签优先；压力时可暂停或丢弃可重建结果并诚实反馈 | 适用于probe、代表图、复查及proxy/analysis；具体可观察优先与公平性服从`OPEN-077`，不授权无界后台工作 |
| `OPEN-025` | 第一代不支持跨标签复制或拖放 Asset、Clip、Timeline/Sequence | 同一文件在每个工程独立 Import；标签排序不受影响 |
| `OPEN-028` | 方案B：首次P1采用受控层级bins、常用搜索/筛选/排序和受控metadata | 低风险display name/notes/tags可override；有领域后果的override等待对应详需/Contract，不预建通用资产数据库 |
| `OPEN-038` | 方案B：首次P1采用cache管理、用户控制proxy和有限background analysis | 第一层行为不变；proxy建议后确认、cache预算、固定前台优先和允许analysis类别分别由`OPEN-075`–`OPEN-078`量化，stale不使用且Export默认要求原媒体 |
| `OPEN-046` | 方案B：首次P2支持timecode、音频、手动offset同步入口及角度组织 | 保存逐角度可审计准备结果；监看、实时切换、切点、精修和节目输出仍属Timeline/Preview |
| `OPEN-047` | 方案B：用户明确确认的有效集合整体原子Import | 失败/排除项不进入集合；有效集合一次全部成功或全部不变，禁止partial commit |
| `OPEN-048` | 方案B：Import是独立、可撤销、可重做的Project事务 | 一个有效集合对应一个history事务；Undo/Redo恢复同一Asset identity与持久Stream结果，不伪装Timeline Clip编辑 |
| `OPEN-049` | 方案B：Asset保留全部受支持Stream，并持久区分已确认/默认使用集合 | 保存重开恢复确认；ignored/unsupported不进入Core Stream，重选服从严格原子边界 |
| `OPEN-050` | 方案A：工程内媒体使用project-relative URI，工程外使用绝对本地URI | relative只按工程目录解析；Save As保持物理目标，不按cwd猜测或暗中Copy/Package |
| `OPEN-051` | **SUPERSEDED**：旧baseline/首次消费组合决定只保留历史解释 | 由`OPEN-051-R`唯一替代，不得继续指导实现 |
| `OPEN-052` | 方案C：既有及已引用Asset可严格原子重选Stream | 全部引用、范围、时间和下游语义合法才成功；否则旧Stream/binding/Clip/history/dirty全不变且不fallback |
| `OPEN-053` | **SUPERSEDED**：旧阻塞与独立Accept事务决定只保留历史解释 | 由`OPEN-053-R`唯一替代；Accept Current Media整条产品路线删除 |
| `OPEN-051-R` | baseline可空且只检测建立预期后的变化 | Import建立、Replace替换；observation/Recheck/Relink不写入；`None`持续显示unverified |
| `OPEN-053-R` | fresh完整observation足以首次消费 | strict binding与能力满足时Source/Add/Program/Export可继续；无Accept命令、Panel动作或事务 |

### 15.2 `OPEN-008/009/015/028/038/046` 的历史取舍记录

下列 alternatives 只解释战略取舍，不是仍可任意选择的产品行为；权威结果以§15.1为准。

| 决策 | 历史备选 | 已锁定结果 | 主要取舍 |
| --- | --- | --- | --- |
| `OPEN-008` Media/Timeline thumbnail | A 每Clip最小单图；B稳定Media代表图+zoom/trim-sensitive filmstrip；C内容感知自适应 | **B，已锁定** | A不能充分表达source mapping变化；C刷新、stale和成本过高；B分离两类用户任务且保留后续量化空间 |
| `OPEN-009` 重复/变化/Relink/Replace | A保守同源+显式原子Replace；B每次新建且无Replace；C强内容去重 | **A，已锁定** | B缺少changed内容替换路径；C要求当前不存在的强身份能力；A不静默合并且保持Relink/Replace分离 |
| `OPEN-015` Asset移除 | A仅未引用；B支持引用级联；C延后全部 | **A，已锁定** | A可安全清理误导入；B跨Sequence破坏范围过大；C留下P1清理缺口 |
| `OPEN-028` bins/search/metadata | A平面筛选；B受控层级bins+常用搜索/metadata；C通用资产数据库 | **B，已锁定** | A不足以支持较大工程；C过早预建数据库；B提供可用组织能力并隔离高风险override |
| `OPEN-038` proxy/cache/analysis | A仅cache；Bcache+用户proxy+有限分析；C自动全媒体分析 | **B，已锁定** | A不解决高码率编辑；C资源、隐私和存储风险过高；B要求明确失效与原媒体交付边界 |
| `OPEN-046` multicam | A仅素材组/手动同步；B timecode+音频+手动同步及角度组织；C完整监看切换 | **B的Media素材准备范围，已锁定** | A自动化不足；C越过Media并依赖Timeline/Preview；B提供可审计准备且保持领域边界 |

六项均已锁定；量化参数、技术模型或下游领域深度仍待后续详细需求，不改变其锁定状态。

### 15.3 `OPEN-047`–`OPEN-053` 的历史锁定记录与reset

以下内容保留2026-07-24的历史取舍。`OPEN-051`与`OPEN-053`的“已锁定”结论已被Accepted reset supersede，唯一后继是`OPEN-051-R`/`OPEN-053-R`；不得实施旧路线。

#### `OPEN-047` 多文件 Import 提交原子边界

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A 全部所选文件原子 | 任一失败阻止整个批次，用户必须先修复或移除 | 最强原子性，但“失败项可保留查看”与提交集合关系需说明 |
| B 用户明确有效集合原子 | 检查失败项不进入有效集合；用户确认的有效集合一次成功或全不变 | 混合批次可继续且没有未知半导入 |
| C 逐项提交 | 每项独立成功/失败，允许明确 partial commit | 容错高，但重试、dirty、重复和关闭恢复更复杂 |

**方案B已锁定。** 它允许用户移除失败项后继续，同时保持`FB-003`要求的原子可信结果；方案C的partial commit不属于第一代产品行为。

#### `OPEN-048` Import 与 Undo/Redo

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A Import 不进入 Timeline Undo；通过P1 Asset移除清理 | Import dirty 与 Timeline history分离 | 与当前 Document dirty边界一致，但P0误导入在Asset removal前不能Undo |
| B Import 成为独立可撤销 Project事务 | Undo可移除本批且Redo恢复相同identity | 需要跨Asset引用、任务和history的长期产品语义 |

**方案B已锁定，取代R1b原推荐A。** Import是P0，而Asset移除是P1；若Import不可撤销，第一代误导入Asset将没有P0清理路径，形成AI-first专业NLE不可接受的不可逆缺口。一个确认有效集合对应一个Project history事务；统一用户可见排序、owner和内部history结构仍由后续Architecture/Contract决定，不能因当前只有`TimelineEditSession`而降级本产品要求。

#### `OPEN-049` 确认后的 Stream 保留与默认使用集合

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A Asset 只保存用户选中的受支持 Stream | Project紧凑；以后换流可能需重新Import或Replace | 保存重开简单，但会丢弃未选专业源 |
| B Asset 保留全部受支持 Stream，并持久区分已确认/默认使用集合 | 后续可重选且保留完整物理身份 | 最符合专业多流，但需要新的持久产品契约 |
| C Asset 保留全部 Stream，确认仅为当次对话确认，不保存使用集合 | 接近当前 importer | 保存后无法证明用户选了什么，不满足“Stream选择保存重开” |

**方案B已锁定。** Asset保留全部受支持Stream，并持久区分用户已确认/默认使用集合；ignored/unsupported Stream不进入Core Stream，后续重选遵守`OPEN-052`。

#### `OPEN-050` 本地媒体 URI 默认政策

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A 工程目录内用明确 project-relative URI，目录外用绝对本地 URI | 兼顾可移动目录与外部媒体 | 必须始终以工程目录解析；Save As须保持既有物理目标或先取得明确确认 |
| B 始终保存绝对本地 URI | 行为直观 | 工程目录整体移动后更易offline，路径隐私更明显 |
| C 始终要求相对 URI | 外观可移植 | 工程外媒体无法表达，除非引入复制/打包，越过当前范围 |

**方案A已锁定。** 工程目录内使用明确project-relative URI，目录外使用绝对本地URI；relative只按工程目录解析。Save As保持既有物理目标，工程/目录移动后的状态可解释，且不按cwd猜测或暗中Copy/Package Media。

#### `OPEN-051` 媒体 revision 比较基线如何跨保存重开保持

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A 工程携带轻量 expected media identity/revision baseline | Import、允许的Replace和`OPEN-053`明确接受建立或改变内容/revision预期；Relink仅在匹配后更新位置相关预期 | 工程跨应用状态和设备保留语义；持久预期更新是Project mutation并dirty，但需要后续Contract/格式设计 |
| B baseline只保存在应用本地目录或资产数据库 | 工程不携带比较基准；同一本地应用可恢复 | 换设备、清本地状态或不同用户打开时只能unverified；Project自身无法解释先前match/changed |
| C baseline仅session内建立 | 每次启动重新开始，不能从新observation自证match | 实现边界最小，但重启后必须unverified，无法满足跨重开识别变化的完整体验 |

**历史结论，已由`OPEN-051-R` supersede。** 保留“baseline可空、unverified不等于match、observation/Relink不得自写预期”；删除“baseline是首次消费前置”的解释。

#### `OPEN-052` 既有 Asset 的 Stream 重选范围

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A 第一代只允许Import时确认 | 既有Asset无重选入口 | 范围最小；referenced unbound legacy Asset合法打开后仍无法恢复Preview/Export |
| B 只允许未被任何Clip/Sequence引用的Asset重选 | 无引用时可严格重选；存在引用时拒绝并定位 | 风险较低，但已引用unbound Asset仍无恢复路径 |
| C 允许已引用Asset严格原子重选 | 只有全部现有引用、时间范围和下游语义仍合法时整体成功 | 恢复能力完整；需要影响摘要和全量合法性验收，任一不兼容则全不变 |

**方案C已锁定。** v0.1/legacy Project迁移后可能存在referenced unbound Stream，因此已引用Asset也允许严格原子重选；只有全部引用仍合法时成功。任何路径均不得fallback；失败、取消或stale保持旧Stream、binding、Clip、history与dirty，Relink不得代替重选，重选不得静默改变placement或A/V link。

#### `OPEN-053` 无 expected baseline Asset 的消费与明确接受

| 选项 | 行为 | 验收差异 |
| --- | --- | --- |
| A 接受前阻止全部媒体消费 | unverified Asset只能查看metadata、状态和接受摘要，不能打开Source Monitor、Add、Program Preview或Export | 最保守，但用户无法通过画面核对当前媒体 |
| B 允许受限Source Monitor验证，阻止其余消费 | Source Monitor持续显示明确unverified；Add to Sequence、Program Preview和Export在明确接受前阻塞 | 用户可核对源画面，同时防止未确认内容进入节目或交付 |
| C 允许全部消费但持续警告 | Source、Add、Program Preview和Export均可继续，所有路径保留unverified警告 | 风险最高，错误媒体可能进入Timeline或输出 |

**历史结论，已由`OPEN-053-R` supersede。** 新唯一方案见§6.5：fresh完整observation足以首次消费，Accept Current Media整条产品路线删除。

## 16. R0 Requirement 追踪

### 16.1 Requirement 追踪

| R0 Requirement | R1b 覆盖位置 | Media 责任或交接性质 | 主要场景 |
| --- | --- | --- | --- |
| `MED-001` | §7.1–7.4 | Media：正式 Import 与检查确认 | `MA-SC-001`、`MA-SC-003` |
| `MED-002` | §7.2–7.5、`OPEN-047` | Media：多文件结果与提交边界 | `MA-SC-002`、`MA-SC-004`、`MA-SC-051` |
| `MED-003` | §6.2、§6.5、§9.2、`OPEN-009`、`OPEN-051-R`、`OPEN-053-R` | Media：重复识别、expected baseline、fresh unverified首次消费与用户结果 | `MA-SC-009`–`MA-SC-011`、`MA-SC-043`–`MA-SC-044`、`MA-SC-049`–`MA-SC-050` |
| `MED-004` | §8、§9.5、`OPEN-049`、`OPEN-052` | Media：物理Stream展示、全部支持流保留、持久确认与严格原子重选 | `MA-SC-005`–`MA-SC-008`、`MA-SC-045`–`MA-SC-046` |
| `MED-005` | §6、§10–11 | Media：Panel 状态与代表图 | `MA-SC-018`–`MA-SC-021` |
| `MED-006` | §6.5、§12、`OPEN-053-R` | Media提供fresh受控输入；Timeline拥有编辑事务；unverified本身不阻止Add | `MA-SC-026`–`MA-SC-027`、`MA-SC-049`–`MA-SC-050` |
| `MED-007` | §6、§9.3–9.4、`OPEN-009`、`OPEN-051-R`、`OPEN-053-R` | Media：offline/changed/unverified；Preview/Export最终admission边界 | `MA-SC-012`、`MA-SC-015`、`MA-SC-043`–`MA-SC-044`、`MA-SC-048`–`MA-SC-050` |
| `MED-008` | §9.4、`OPEN-009`、`OPEN-051-R`、`OPEN-053-R` | Media：严格Relink、baseline比较与无baseline后保持unverified但允许fresh首次消费 | `MA-SC-013`–`MA-SC-014`、`MA-SC-048`–`MA-SC-049` |
| `MED-009` | §13.1、`OPEN-015` | Media P1：Asset移除 | `MA-SC-034`、`MA-SC-035` |
| `MED-010` | §13.2、`OPEN-028` | Media P1：组织与查找 | `MA-SC-036`、`MA-SC-051`–`MA-SC-052` |
| `MED-011` | §8、§13.2–13.3 | Media提供原始metadata/proxy状态；Audio/Color消费 | `MA-SC-037`、`MA-SC-038` |
| `NAV-004`–`NAV-006` | §7.1、§7.7、§10.3 | Workspace约束；Media按标签隔离 | `MA-SC-022`–`MA-SC-025` |
| `DOC-002`–`DOC-005` | §2.3、§6.3、§6.5、§7.6–7.7、§9 | Document拥有Open/Save/Save As/Close；Media不绕过dirty、路径和关闭权 | `MA-SC-012`、`MA-SC-028`–`MA-SC-029`、`MA-SC-042`–`MA-SC-043`、`MA-SC-049`–`MA-SC-050` |
| `SET-003` | §5、§6.2、§6.5、§8.3 | Asset、全部支持Stream、确认集合与expected baseline持久；selection/task/cache不持久 | `MA-SC-005`、`MA-SC-030`、`MA-SC-043`、`MA-SC-050` |
| `TL-001`、`TL-007`、`TL-009` | §11–12 | Timeline消费媒体帧语义、Stream和编辑交接 | `MA-SC-020`、`MA-SC-026` |
| `PRE-010` | §4.2、§6.5、§11.1、§12 | Source Monitor拥有source range和源监看；fresh unverified允许持续标识的消费且不建立baseline | `MA-SC-027`、`MA-SC-049`–`MA-SC-050` |
| `AUD-001` | §8.1、§8.3 | Media提供原始音频；Audio拥有路由和电平 | `MA-SC-006`、`MA-SC-008` |
| `COL-001` | §4.2、§11.2 | Media保留metadata状态；Color拥有解释 | `MA-SC-037` |
| `PERF-001`–`PERF-004` | §11.3、§13.3、§14.3 | Media定义设备无关观察场景；R1k保留规模软建议与资源政策，不锁定固定响应数值 | `MA-SC-031`–`MA-SC-033`、`MA-SC-038` |
| `FB-001`–`FB-004` | §6、§10、§14.1–14.2 | Media投影稳定反馈并遵守标签stale | `MA-SC-002`、`MA-SC-023`、`MA-SC-032` |
| `PRI-001` | §14.4 | Media本地闭环与脱敏 | `MA-SC-040` |
| `PRO-001` | §2.3、§6.5、§8.4、§9、§14 | 精确binding、Import/Replace/Relink失败原子性和stale共同底线 | `MA-SC-004`、`MA-SC-014`、`MA-SC-017`、`MA-SC-048`–`MA-SC-050` |
| `MC-001` | §13.4、`OPEN-046` | Media只准备素材组；Timeline/Preview拥有剪辑 | `MA-SC-039` |

### 16.2 R1b 13项锁定决策追踪

| 已锁定决策 | 详细位置 | 主要验收场景 |
| --- | --- | --- |
| `OPEN-008` Media/Timeline缩略图分离 | §11、§15.1–15.2 | `MA-SC-020`–`MA-SC-021` |
| `OPEN-009` 保守同源与独立Replace | §9.1–9.4、§15.1–15.2 | `MA-SC-009`–`MA-SC-011`、`MA-SC-015`–`MA-SC-016`、`MA-SC-047`–`MA-SC-048` |
| `OPEN-015` 首次P1仅移除未引用Asset | §10.2、§13.1、§15.1–15.2 | `MA-SC-034`–`MA-SC-035` |
| `OPEN-028` 受控bins/search/metadata | §13.2、§15.1–15.2 | `MA-SC-036`–`MA-SC-037` |
| `OPEN-038` cache/proxy/有限analysis | §13.3、§15.1–15.2 | `MA-SC-038` |
| `OPEN-046` multicam素材准备 | §13.4、§15.1–15.2 | `MA-SC-039` |
| `OPEN-047` 多文件Import提交原子边界 | §7.5、§15.3 | `MA-SC-002`、`MA-SC-004` |
| `OPEN-048` Import进入Project Undo/Redo | §7.6、§15.3 | `MA-SC-041` |
| `OPEN-049` Stream保留与默认使用集合 | §8.3、§15.3 | `MA-SC-005`、`MA-SC-030` |
| `OPEN-050` 本地媒体URI默认政策 | §2.3、§9.6、§15.3 | `MA-SC-042` |
| `OPEN-051-R` revision比较基线 | §5、§6.2–6.3、§6.5、§9.3–9.4、§15.3 | `MA-SC-015`、`MA-SC-043`–`MA-SC-044`、`MA-SC-048`、`MA-SC-050` |
| `OPEN-052` 既有Asset Stream重选范围 | §6.4、§8.4、§9.5、§15.3 | `MA-SC-017`、`MA-SC-045`–`MA-SC-046` |
| `OPEN-053-R` 无baseline Asset的fresh消费与无Accept路线 | §6.2–6.5、§9.4、§12、§15.3 | `MA-SC-049`–`MA-SC-050` |

## 17. 端到端验收矩阵

所有场景只描述用户路径和可观察结果，不规定类、线程、timer、算法或内部对象图。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `MA-SC-001` 单文件成功 Import | 当前标签选择一个有效A/V文件 -> 检查 -> 确认Stream -> 提交 | 提交前Project不变；成功后恰有可解释Asset、全部支持Stream、持久确认集合和expected baseline，形成一个Project history事务并dirty，Panel选中新Asset | `MED-001`、`MED-004`、`FB-003`、`OPEN-048`、`OPEN-049`、`OPEN-051` |
| `MA-SC-002` 多文件混合检查 | 选择有效A/V、audio-only、损坏和无支持流文件 -> 排除失败项 -> 确认有效集合 | 逐项成功/警告/失败；失败/排除项不进入有效集合；确认的有效集合一次全部提交，不允许partial commit | `MED-002`、`FB-001`、`FB-002`、`OPEN-047` |
| `MA-SC-003` Import取消 | checking时Cancel -> 部分底层调用尚未返回 | 先显示cancellation requested，真实terminal后显示cancelled；Project/dirty不变，迟到结果不提交 | `MED-001`、`FB-003`、`PRO-001` |
| `MA-SC-004` Import提交失败 | 确认有效集合 -> 产品报告工程更新失败 | 整个有效集合保持提交前Project；无隐藏Asset、部分binding/baseline/history、错误dirty或成功提示 | `MED-002`、`FB-003`、`PRO-001`、`OPEN-047` |
| `MA-SC-005` 多视频/多音频确认 | 导入含多个video/audio的容器 -> 展开详情 -> 确认 -> 保存重开 | 每条显示global index/kind/optional ID和可用专业信息；不自动第一条；Asset保留全部支持Stream并恢复已确认/默认使用集合，ignored/unsupported不进入Core Stream | `MED-004`、`SET-003`、`OPEN-049` |
| `MA-SC-006` 明确No Audio | 选择视频Stream并选择No Audio -> 提交 -> Add交接 | 不绑定或自动恢复唯一音频；后续Timeline/Preview按video-only输入处理 | `MED-004`、`AUD-001` |
| `MA-SC-007` video-only | 导入只含视频的合法文件 | 文件成功，不显示“缺少音频”失败；代表图按视频语义生成 | `MED-004`、`MED-005` |
| `MA-SC-008` audio-only | 导入只含音频的合法文件 | 文件成功，显示音频摘要与音频占位；不发起视频thumbnail解码失败 | `MED-004`、`AUD-001` |
| `MA-SC-009` 重复路径 | 已导入A -> 再次选择同一路径且未变化 | 产品证明同源并定位/复用A，不新建Asset、不dirty；不静默制造重复项 | `MED-003`、`OPEN-009` |
| `MA-SC-010` 路径别名 | 选择可证明和无法证明的两个别名 | 可证明同源时定位/复用既有Asset；无法证明时明确说明并在用户继续Import后创建独立Asset，不虚构内容身份或静默合并 | `MED-003`、`OPEN-009` |
| `MA-SC-011` 不同路径相同内容 | 导入内容相同但路径不同的文件 | 默认创建独立Asset和revision语义；轻量签名不被宣称为完整哈希或强去重证据 | `MED-003`、`OPEN-009` |
| `MA-SC-012` 打开offline Project | 移走源文件 -> Open合法Project | Project正常打开且不dirty；Asset/Clip/Preview/Export影响明确，URI/binding不变 | `DOC-002`、`MED-007` |
| `MA-SC-013` Relink成功 | offline Asset选择移动后的兼容候选 -> 完成严格检查和baseline比较（若存在） | 有baseline时只有同媒体/revision匹配才原子更新URI/位置预期并dirty，内容预期不变；无baseline时可更新位置但仍unverified；Clip/Stream identity保持 | `MED-008`、`FB-003`、`OPEN-051`、`OPEN-053` |
| `MA-SC-014` 不兼容Relink | 选择global index/kind/ID、timing、transform或range不兼容候选 | 显示具体不兼容并拒绝；旧URI/binding/Clip/dirty完全保持，不fallback | `MED-008`、`PRO-001` |
| `MA-SC-015` 同路径changed | 原路径文件被替换 -> 复查或消费 | 只有新observation与既有expected baseline不匹配时显示changed；旧thumbnail不冒充，受影响Preview/Export阻塞 | `MED-007`、`OPEN-009`、`OPEN-051` |
| `MA-SC-016` Replace与Relink区分 | changed Asset分别查看Relink与Replace -> 打开Replace影响摘要 | Relink始终只恢复同一媒体位置；Replace作为第一代独立Project mutation明确显示内容变化、受影响引用和确认，二者名称、入口和失败结果不混合 | `MED-007`、`MED-008`、`OPEN-009` |
| `MA-SC-017` Stream重选失败原子性 | 对既有或已引用Asset发起重选 -> 候选使任一引用不合法/用户取消/结果stale | 整体拒绝，原Stream、binding、Clip、Preview、Export、history和dirty不变；不自动选第一流、唯一同类流或其他替代流 | `MED-004`、`PRO-001`、`OPEN-052` |
| `MA-SC-018` Panel empty/checking/ready | 空工程 -> Import checking -> 成功 | 三种状态与主动作准确；不存在正式入口时不展示误导性disabled功能 | `MED-001`、`MED-005`、`FB-001` |
| `MA-SC-019` Panel partial error | 同一Project有ready、offline、unverified、changed、unbound和decode failure Asset | 每项状态可区分且汇总不掩盖可用项；fresh unverified保持标签且可消费，changed提供独立Replace，unbound提供严格原子Stream重选；无Accept动作 | `MED-005`、`FB-002`、`OPEN-009`、`OPEN-051-R`、`OPEN-053-R` |
| `MA-SC-020` Media代表图与Timeline filmstrip | 已确认视频Stream生成Media代表图 -> 将该Asset加入Timeline -> 改变zoom/可见范围/trim | Media代表图保持稳定、确定且revision-aware；Timeline filmstrip随zoom/可见范围/trim按source mapping重采样；两者都不冒充Source Monitor当前帧且不造成dirty | `MED-005`、`TL-007`、`OPEN-008` |
| `MA-SC-021` Thumbnail占位与失效 | audio-only/offline/unbound/decode failure -> Relink/重选/文件变化 | 占位可区分；变化后旧图失效；旧generation结果不覆盖新状态 | `MED-005`、`TL-007`、`OPEN-008` |
| `MA-SC-022` A/B并行检查 | A、B各启动媒体检查 -> 快速切换 | 两者有界继续且当前标签优先；每条进度与结果始终属于原标签 | `NAV-004`–`NAV-006`、`OPEN-021` |
| `MA-SC-023` 快速切换stale | A反复复查/生成thumbnail -> 切B并在B操作 | A旧结果不出现在B；B命令只作用B；回A看到A真实状态 | `NAV-005`、`NAV-006`、`FB-004` |
| `MA-SC-024` 关闭标签后的迟到结果 | A checking/relink checking -> 关闭A -> 结果到达 | A不复活，B不接收结果；必要资源安全释放或结果明确放弃 | `NAV-004`、`DOC-005`、`FB-004` |
| `MA-SC-025` 跨标签禁止 | 把A的Asset拖向B -> 在B独立导入同一文件 | 跨标签操作明确不支持且两Project不变；B导入形成独立Asset identity | `OPEN-025`、`MED-006` |
| `MA-SC-026` Add to Sequence交接 | 选择已确认Asset/Stream -> 向当前Sequence发起Add | Timeline决定placement/range/link；成功一个history事务并dirty，失败无Clip/半link/history | `MED-006`、`TL-001`、`TL-009` |
| `MA-SC-026A` Media Panel direct-manipulation Add | 从正式 Media Panel 把已提交 Asset 拖到可见 Timeline 轨道/时间（含 `timeline.tracks` 为空的编辑画布）-> 松手 -> 再以 collision/locked/跨标签重试 | Media 只交付拖动身份与指针位置；app/Timeline 决定落轨、精确帧时间、参与分量、伴随目标与 source range；合法空白区间一次原子提交，ghost 与结果一致；空 Timeline 时同一事务创建实际参与分量所需 Track 并落卡（Video-only/No Audio/Audio-only 只建所需轨）；collision/locked/缺伴随目标/范围不可证明/stale/取消零副作用且无半 pair；跨标签拖放明确拒绝 | `MED-006`、`TE-REQ-021A`、`TE-REQ-052A`、`OPEN-025` |
| `MA-SC-027` Media选择与Source range | 选择Asset -> Source Monitor设置范围 -> Add | Asset selection本身不改Timeline或source range；明确range随交接进入Timeline规则 | `MED-006`、`PRE-010` |
| `MA-SC-028` SAVING期间Import | Project进入SAVING -> 检查完成 -> 尝试提交 | 只读结果可见且归属正确；Project commit被阻止/等待；Save使用冻结snapshot | `DOC-003`、`PERF-003` |
| `MA-SC-029` 关闭期间Import | 未提交review或正在commit -> Close标签 | review可明确放弃且无dirty；commit到真实原子terminal前不谎报关闭，失败不留半Asset | `DOC-005`、`FB-003` |
| `MA-SC-030` 保存重开分类 | Import成功并保存 -> 重开 | Asset、混合URI、全部支持Stream/binding、已确认/默认使用集合及工程携带的expected baseline恢复；selection/progress/thumbnail任务不伪装持久 | `SET-003`、`MED-004`、`OPEN-049`–`OPEN-051` |
| `MA-SC-031` dependency与文件错误 | 缺runtime、文件缺失、无权限、不是普通文件、容器打不开 | 错误分类稳定且有可执行建议；不上传、不fallback、不改变Project | `FB-002`、`PRI-001` |
| `MA-SC-032` changed during task | 检查或thumbnail期间原地改变文件 | 当前结果标为stale并丢弃；重新检查基于新revision，界面不冻结 | `PERF-003`、`FB-004`、`PRO-001` |
| `MA-SC-033` 大批量与缓存压力 | 大量文件检查+thumbnail -> 磁盘/内存压力 -> 切标签/关闭 | 窗口响应；任务有界；可暂停/丢弃可重建结果并说明恢复；Project不损坏 | `PERF-001`–`PERF-004`、`OPEN-021` |
| `MA-SC-034` P1移除未引用Asset | 选择未被任何持久对象引用的Asset -> 查看影响 -> 分别确认、取消或让结果stale | 确认成功后Asset消失并dirty；取消、失败或stale保持Project、引用、history和dirty不变；不产生Timeline副作用 | `MED-009`、`OPEN-015` |
| `MA-SC-035` P1移除已引用Asset | 选择被Clip/Sequence或其他持久对象引用的Asset -> 请求移除 | 明确拒绝并定位引用；不级联删除Clip或其他对象，不dirty且不显示假成功 | `MED-009`、`OPEN-015` |
| `MA-SC-036` P1 bins/search/metadata | 建受控层级bin -> 按名称/类型/online状态搜索筛选排序 -> 查看原始metadata并改display name/notes/tags -> 保存重开 | 组织不改变物理identity；原始/override可区分；低风险override与组织结果恢复且dirty准确；timecode/帧率/色彩/声道无越权override | `MED-010`、`MED-011`、`OPEN-028` |
| `MA-SC-037` metadata到Audio/Color交接 | 查看语言/声道/色彩metadata -> 遇到unknown/conflict | Media如实展示观察，不自行改路由或猜色彩；下游按各自需求处理 | `MED-011`、`AUD-001`、`COL-001` |
| `MA-SC-038` P1 proxy/cache | 接受proxy建议并生成/启用 -> 取消或制造失败 -> 原媒体变化/offline -> 达到cache预算并清理 -> Export | 生成、启用、取消、失败、失效和磁盘状态可见；普通cache按自适应预算清理而proxy默认由用户管理；Project媒体语义不变；stale proxy不使用；Export要求原媒体且offline时明确阻塞；无静默上传 | `MED-011`、`PERF-004`、`OPEN-038`、`OPEN-075`–`OPEN-078` |
| `MA-SC-039` P2 multicam准备 | 选择多Asset -> 分别使用timecode、音频和手动offset同步入口 -> 命名/排序并逐角度确认 -> 保存重开 | 各角度成功/失败隔离，准备结果和同步依据可审计恢复；不静默改时间/binding，不在Media中实现监看、切换、切点、精修或节目输出 | `MC-001`、`OPEN-046` |
| `MA-SC-040` 隐私与断网闭环 | 断网启动 -> Import/probe/thumbnail/Relink -> 查看默认日志/诊断 | 本地闭环可用；无静默网络发送；默认摘要无媒体内容、完整Project或未经确认完整路径 | `PRI-001`、`PRO-001` |
| `MA-SC-041` Import Project Undo/Redo | 一个有效集合Import成功 -> 执行Undo/Redo -> 查看Asset identity、确认Stream、Timeline Clip与dirty | Import形成一个Project history事务；Undo撤销该集合实际创建/改变的Asset结果，Redo恢复相同Asset identity和持久Stream结果；不创建/删除Timeline Clip，不伪装Timeline编辑 | `MED-001`、`DOC-003`、`OPEN-048` |
| `MA-SC-042` URI、Save As与目录移动 | 工程内外各导入媒体 -> Save As到另一目录 -> 移动工程目录 -> 从不同cwd启动并打开 | 工程内使用project-relative、工程外使用绝对URI；relative只按工程目录解析；Save As保持既有物理目标，cwd不影响结果且不暗中Copy/Package媒体 | `DOC-004`、`MED-007`、`OPEN-050` |
| `MA-SC-043` revision baseline跨重开 | Import并保存 -> 关闭应用 -> 原地替换媒体文件 -> 重开Project并等待激活检查 | 工程恢复轻量expected baseline，新observation不匹配时显示changed；绝不把新observation自证为match，Open不失败且observation不dirty | `DOC-002`、`SET-003`、`MED-007`、`OPEN-051-R` |
| `MA-SC-044` 无baseline的unverified | 打开baseline为`None`的合法v0.4 Project -> Recheck -> 尝试四类消费 | 显示unverified而非match；Recheck只更新observation且不dirty；fresh完整observation、严格binding和能力满足时Source、Add、Program Preview和Export均可继续 | `MED-003`、`MED-007`、`OPEN-051-R`、`OPEN-053-R` |
| `MA-SC-045` 未引用Asset Stream重选 | 对未被Clip/Sequence引用的unbound Asset明确映射全部候选global Stream -> 查看影响摘要 -> 二次确认/取消/stale | 严格检查通过且baseline comparison不是`MediaBaselineChanged`时整体成功并dirty，派生 Panel/Preview/Export 结果从fresh Project失效重建，原expected baseline逐值保留（含`None`）；changed、失败、取消或stale时旧Stream/binding/history/dirty不变，不fallback并引导Replace | `MED-004`、`PRO-001`、`OPEN-052` |
| `MA-SC-046` 已引用Asset Stream重选 | 对已被Clip引用的unbound Asset明确重选 -> 分别使用全部合法和一个引用不合法的候选，并完成二次确认 | 只有全部引用、source范围、时间和下游语义合法且baseline comparison不是`MediaBaselineChanged`时整体成功并dirty；changed或任一不合法则Stream/binding/Clip/Preview/Export/history/dirty全不变并引导独立Replace，placement/A/V link不静默改变 | `MED-004`、`MED-006`、`OPEN-052` |
| `MA-SC-047` Replace交付与失败原子性 | 发现changed -> 打开独立Replace -> 查看影响摘要 -> 选择无法合法映射全部Stream/Clip的候选 | 第一代提供Replace且与Relink分离；失败保持URI/baseline/Stream/Clip/history/dirty，不能冒充Relink或留下部分映射 | `MED-003`、`MED-007`、`MED-008`、`OPEN-009` |
| `MA-SC-048` 有baseline的Relink revision不匹配 | offline Asset有expected baseline -> 选择结构兼容但内容/revision不匹配候选 | Relink拒绝；baseline、locator、Stream、Clip、history和dirty全部保持，不用候选observation覆盖预期；只引导到独立Replace、恢复原媒体、Import新Asset或返回 | `MED-007`、`MED-008`、`PRO-001`、`OPEN-009`、`OPEN-051-R` |
| `MA-SC-049` v0.4/no-baseline消费 | 打开baseline为`None`的合法v0.4 Project -> 激活检查 -> Recheck -> 尝试Source Monitor、Add、Program Preview和Export | Project正常打开并显示unverified；Recheck后仍不自证match；fresh完整observation、严格binding及consumer能力满足时四类消费均可继续，Project/history/dirty/revision不变 | `DOC-002`、`MED-003`、`MED-006`–`MED-008`、`PRE-010`、`OPEN-053-R` |
| `MA-SC-050` 无Accept路线与正式baseline建立 | 对unverified Asset检查Media Panel/命令面；再分别执行正式Import、Replace、Relink、Strict Stream Reselect和纯Recheck | 不存在Accept Current Media命令、Panel动作、确认或history事务；Import在确认集合原子提交时建立baseline，Replace在明确确认且全部引用合法时替换baseline，Relink逐值保留已有baseline或保持`None`，Stream Reselect对已有baseline的changed evidence拒绝并引导Replace，成功时逐值保留原baseline（`None`仍为`None`），Recheck/observation永不写baseline；失败/cancel/stale均无partial Project状态 | `DOC-003`、`SET-003`、`MED-003`、`MED-006`–`MED-008`、`PRO-001`、`OPEN-051-R`、`OPEN-052`、`OPEN-053-R` |
| `MA-SC-051` 导入逐项反馈与批次定位 | 选择有效、复用、失败与已排除的一组文件 -> 观察检查进度与逐项原因 -> 确认有效集合 -> 观察批次完成后从面板定位本次素材 | 检查期间显示已检查数与就绪数，逐项保留成功/复用/排除/失败原因；确认摘要与面板结果只在实际提交后报告已导入数量、复用数与排除数；`定位本次素材` 清除搜索/筛选/收藏与浏览范围以便看到整批并选中本批身份；取消、失败、stale 或跨标签时不得报告成功，复用不改变既有归属且不新增 history | `MED-001`、`MED-002`、`MED-003`、`MED-010`、`FB-001`–`FB-003`、`OPEN-047`、`OPEN-048` |
| `MA-SC-052` 素材箱树导航与拖放整理 | 已建层级素材箱 -> 在树中展开/折叠并按键盘切换浏览范围 -> 用卡片或紧凑列表选中一个或多个 Asset -> 拖到素材箱或未分类 | 树节点按持久箱身份区分（重命名不改变范围/展开/父子关系），空箱仍可浏览且可作为落点；拖放只改归属，单选/多选各为一个 `MEDIA_MOVE_ASSETS` 事务并可 Undo/Redo 与保存重开；拖放取消、释放在树外、目标已过期或跨标签不提交归属事务且零 history（树外释放到 Timeline 仍走原拖放路径）；整理不依赖 Timeline 媒体准入，原 Media→Timeline 拖放不变；卡片/紧凑列表共享同一选择、拖放与媒体观察 owner，视图与展开状态不进入 Project | `MED-010`、`MED-011`、`OPEN-028`、`OPEN-025`、`FB-003` |

## 18. 决策收敛结论与阶段影响

- R1b Media / Asset Management详细产品需求基线已于2026-07-24通过战略审核，13项Media产品决策保持锁定；审核通过只建立Product / Requirements基线，不授权Architecture、Contract、Project JSON schema、Plan、workspace composition或代码实施。
- R0 仍是已审核总需求基线；R1a 仍是已审核 Workspace / Project 基线。本文不改变R0 Requirement ID、优先级或122条总数；`MED-009`因`OPEN-015`锁定而从`OPEN`收敛为`LOCKED`，其余Requirement行级状态不变。
- `OPEN-021`、`OPEN-025`及除`OPEN-051/053`外的既有Media决定继续保持原审核状态。旧统计只解释2026-07-24基线；`OPEN-051/053`已由`OPEN-051-R/053-R` supersede，本次不追溯重算全局历史统计。
- 当前integration changeset的001A已删除Core/Project JSON/Simple Plan旧reader/migration/opaque路线；001B已完成media/program/shared preflight五态，001C1已完成唯一owner batch/provenance，001C2已删除app层Accept/legacy/opaque并切换storage/Open，001C3曾完成Qt Preview/Export batch-only runtime接线；本批又删除了只提供Asset列表、粗略baseline标签和独立Recheck的轻量Media Panel及其命令/交互路线。001C4已删除没有真实生产consumer的旧Import/Replace/Relink私有mutation/history foundation及其test-only oracle；后续正式Import、Media Panel observation、Strict Relink、Strict Replace与Strict Stream Reselect已通过当前Review/Router/ProjectSession路径接入，完整Media Panel仍属于后续独立Media产品阶段。
- 正式Import、有效集合Project Import history、严格Relink与Strict Replace已形成当前自动实现闭环；Strict Stream Reselect已有实现路径和聚焦自动回归，但不关闭完整Media产品场景，且这些正式入口的物理Windows GUI仍为`DEFERRED`。代表缩略图已按 `MA-SC-020/021`、`MED-005` 和 `OPEN-008` 形成当前 Media Panel 子范围闭环；bins、search、proxy与multicam仍未形成完整产品闭环，本reset设计不完成这些能力。

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### MA-UC-001 收藏与常用资源

- 对已支持的本地素材、音乐及真实可用预设提供收藏/取消收藏和常用入口；收藏能跨应用重启恢复，按稳定资源身份关联，不复制素材文件。
- 取消收藏不删除资源或工程引用；资源缺失明确显示不可用并允许取消收藏/恢复定位，不自动换成同名文件。
- 收藏属于用户资源组织状态，不改变当前工程内容、history 或 dirty；存储 owner 与路径/身份政策在实施前明确，不能偷偷依赖 UniCut 账号或云接口。
- 验收：添加、取消、重启、重名资源、缺失/重定位、多工程使用及失败恢复；未实现类型不提供假收藏入口。

### MA-UC-002 素材卡片预览

- 音乐卡片提供显式试听、停止与进度定位；动画贴纸/动画预设的悬停预览在该类型真实实现后提供，离开停止。并不承诺所有视频素材自动悬停播放。
- 浏览不导入、不添加 Timeline、不改 Project/history/dirty；显式添加沿用现有 Source/placement 入口。
- 复用唯一 Preview 调度/监听互斥规则；不与 Program/Source 同时争抢声音。离开、切标签、关闭和资源变更撤销接受权，迟到结果不复活。
- 验收：音乐试听/定位/停止、Program 播放期间切换、快速悬停切换、离线错误与资源预算；动态卡片必须有真实渲染证据，不能用静态缩略图称为动画预览。
