# Movix v2 Effects / Compositing / Keyframes 详细产品需求 v0.1

## 1. 先看产品结果

首次 P1 让效果真正留在可编辑工程里。用户可加入视频转场（transition，两个镜头交界处或明确Clip边界的画面过渡）：Cross Dissolve让合法切点两侧镜头逐渐互换，Fade让片头、片尾或明确Clip边界从纯色淡入或淡出，默认黑色并可选其他纯色。Cross Dissolve默认切点居中，也可放在切点前或后；产品显示时长、对齐、两侧素材余量和最大合法时长，余量不足就阻止，不会缩短、冻结、重复画面、移动Clip、改变节目长度或创建音频crossfade。

每个Video Clip固定只有一组Transform（position、scale、rotation）和一份Clip Opacity；两者都不是可以重复添加或重排的effect entry。effect stack（按顺序叠加的多个效果）只允许添加、删除、disable（持久停用但保留设置）、reset和重排crop、blur、sharpen。用户可观察的处理顺序固定为“有序effect stack → Clip Transform → Clip Opacity与blend mode compositing（按透明度和明确规则组合上下层画面）”。首次P1的blend mode只有Normal、Multiply、Screen、Overlay；节点式合成、Track/Sequence master效果和大型效果库不在范围。

blur或sharpen最多可以带一个静态mask（只让关联stack entry作用于画面某个区域），形状为矩形或椭圆，并用位置、大小、羽化和反转限制范围。首批没有自由绘制、多遮罩运算、跟踪或遮罩动画。只有Transform.position、Transform.scale、Transform.rotation和Clip Opacity可以添加keyframe（在指定Clip时间保存一个参数值）；crop、blur、sharpen、mask、blend mode、enable/disable、Color参数以及文字、枚举和资源选择都不能动画。

interpolation（两个关键帧之间如何变化）支持Hold、Linear、Ease In、Ease Out和Ease In Out。用户可以在Inspector添加、删除、跳转关键帧，并在Timeline的简单关键帧轨道中选择和移动单个点；不提供曲线编辑器、速度图、批量曲线操作或属性选择性粘贴。move时Clip-owned内容整体跟随，trim暂时隐藏范围外关键帧并可在合法延长后恢复；split前后每一个对应节目帧的动画结果都必须不变，不能制造跳变、停顿或重复动画。delete和copy/duplicate分别完整删除或复制Clip自有内容，复制结果使用新identity。

固定Transform、唯一Clip Opacity、stack、mask、转场和关键帧都能保存重开、Undo/Redo并准确影响dirty。move/trim破坏transition时先阻止；明确选择“删除转场后继续”后，删除与编辑才原子提交。Reset动画参数会删除对应关键帧并恢复默认值；Reset Crop/Blur/Sharpen只重置effect参数，Blur/Sharpen的关联Mask明确保留。Reset Mask只重置Mask参数，Delete Mask只移除Mask，Delete Effect才连同关联Mask删除；四者均按明确范围原子、可撤销。Program与Export语义一致，失败时Program标错、新Export阻止；Color、Audio、Titles和AI边界不变。

## 2. 文档状态、目标与边界

- 状态：**R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。**
- 构图增量：首批静态多层合成须同时提供 Clip Transform 的原尺寸默认构图及手动编辑入口；具体结果见 `FXK-REQ-053A`–`FXK-REQ-053D`、`FXK-SC-011A`。这替换首批“Transform 延后”的设计假设，不表示功能已实现或原 R1h 历史审核自动覆盖本增量。
- Media Admission同步状态：fresh unverified消费的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001C3已完成Preview/Export运行时consumer的唯一owner batch-only接线；它不放宽effects source/capability政策，Effects自身Product范围仍未完成。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md) 与 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。
- 已审核交接来源：[`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[`AI_EDITING_REQUIREMENTS_V0_1.md`](AI_EDITING_REQUIREMENTS_V0_1.md)、[`AUDIO_MIXING_REQUIREMENTS_V0_1.md`](AUDIO_MIXING_REQUIREMENTS_V0_1.md) 与 [`COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md`](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md)。
- 目标：定义首次 P1 内置视频转场、效果栈、基础图层合成、静态 mask、关键帧、插值、编辑、持久性、错误与跨领域交接的用户可观察行为。
- 非目标：不设计 Architecture、ADR、Contract、Project JSON 字段、DTO、Protocol、enum、类、公共 API、UI 控件布局、渲染库、GPU API、shader、效果引擎、线程、缓存、预渲染或资源调度；不授权实现。
- 编号说明：本文使用 `FXK-REQ-###` 标识详细要求，使用 `FXK-SC-###` 标识产品验收场景。这些编号不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement。

本文继承 R0 与 R1a–R1g 已审核产品底线。R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。审核通过只建立 Product / Requirements 基线；Architecture、Contract、composition、E2b2d2c3f1 和所有代码实施继续暂停。

## 3. 术语表

| 术语 | 白话解释 | 首次 P1 边界 |
| --- | --- | --- |
| transition | 两个镜头交界处或明确 Clip 边界的画面过渡 | Cross Dissolve、Fade From Color、Fade To Color |
| handle / 素材余量 | Clip 当前可见范围之外、但原媒体中仍然有效且可供转场使用的画面 | 不足时阻止，不自动补帧 |
| Transform | 每个Video Clip固定拥有的一组构图参数 | 只有position、scale、rotation，不是effect stack entry |
| Clip Opacity | 每个Video Clip固定拥有的唯一透明度参数 | 不重复添加、不进入stack；参与最终compositing |
| effect stack | 同一Clip上按明确顺序叠加的可添加效果 | 首次P1只有crop、blur、sharpen，可重排、可撤销 |
| compositing | 把上下视频层的处理结果组合成最终节目画面 | 唯一Clip Opacity加四种blend mode |
| blend mode | 上层与下层画面按一种明确规则混合 | Normal、Multiply、Screen、Overlay |
| mask | 只让关联效果作用于画面某个区域 | blur/sharpen 的一个静态矩形或椭圆 |
| keyframe | 在Clip内某个精确时间保存一个参数值 | 只用于Transform三参数与Clip Opacity |
| interpolation | 两个关键帧之间的值怎样变化 | Hold、Linear、Ease In、Ease Out、Ease In Out |
| disable | 持久停用一个stack entry但保留其参数、mask和位置 | 进入 Project、history 和 dirty |
| bypass | 临时跳过效果用于监看比较 | 不改 Project、history、dirty 或 Export |
| reset | 把明确作用范围的参数恢复到默认值；动画参数还会删除该范围关键帧 | 确认后是持久、原子、可撤销修改 |

## 4. 产品目标、非目标与关键不变量

### 4.1 首次 P1 目标

首次 P1 应让用户能够：

1. 在合法切点或 Clip 边界加入、调整、删除并保存首批三种视频转场；
2. 对单个Video Clip使用唯一Transform、唯一Clip Opacity，以及只含crop/blur/sharpen的可见有序效果栈；
3. 按“effect stack → Transform → Clip Opacity与blend mode compositing”的固定顺序得到可预测画面；
4. 用一个基础静态 mask 限制 blur 或 sharpen 的作用范围；
5. 对四类构图参数添加、查看、移动和删除精确关键帧，并选择五种固定插值；
6. 在 move、trim、split、delete、copy/duplicate 后预测效果、mask 与关键帧的归属；
7. 通过统一 history、dirty、Save、重开、多标签隔离以及 Preview/Export 一致性相信效果仍是 Project 真相；
8. 在 handles 不足、类型未知、效果失败、媒体变化或 stale 结果到达时获得明确、原子、可恢复的结果。

### 4.2 明确不做

- 不提供擦除、推拉、滑动或大型风格化转场库。
- 不提供节点式合成、任意分支图、Track/Sequence master 效果或完整 blend mode 库。
- 不提供自由绘制、钢笔路径、多 mask 布尔运算、自动跟踪、AI 跟踪或 mask 动画。
- 不把 crop、blur、sharpen、mask、blend mode、enable/disable、Color 参数、文本、枚举或资源选择变成 keyframeable。
- 不提供自定义 Bézier、速度曲线、曲线手柄、自定义 easing、批量关键帧缩放或完整曲线编辑器。
- 不提前实现 Titles、Graphics、Captions、Color 参数、音频效果、audio fades/crossfades 或 AI Effects action。
- 不设计第三方插件接口、公开插件 SDK、脚本扩展，或把 transition、单 Clip effect 与 compositing 强制塞进一个万能执行接口。

### 4.3 不得破坏的不变量

- Core Project 是每个标签的持久工程真相；UI、Inspector、Timeline lane、Preview frame、效果 runtime、缓存和 Export job 都不是第二份真相。
- 同一冻结 Project、媒体 revision 与节目设置在 Program Preview 和 Export 中产生相同的已支持效果、合成、转场和关键帧语义。
- 效果、顺序、参数、mask、transition 与 keyframe 保存重开后完整恢复。
- 所有持久 mutation 进入每标签单一线性 Project 用户历史，并依据完整规范内容准确影响 dirty。
- 未提交拖动、参数 audition 与 bypass 不直接写 Project；取消、失败或 stale 不留下部分效果、关键帧或 history entry。
- 工程时间和关键帧位置使用精确时间与 Sequence 帧边界，不以 float 秒、像素或播放器位置作为工程真相。
- fresh 结果必须绑定标签、Sequence、Clip/cut、Project revision、媒体 revision 与请求语义；旧 frame、旧结果和迟到任务不得覆盖当前工程。
- 多标签不共享 Effects selection、Inspector草稿、关键帧编辑状态、bypass、错误或异步结果。
- 缺失、失败、不支持或未知效果不得被静默跳过后产生“成功”Program/Export结果。
- monitor-only bypass 不改变保存内容和 Export；后续增加内置转场不得改变已有工程含义。

## 5. 产品对象、状态与持久性

### 5.1 产品对象和真相分类

| 产品概念 | 用户可以相信什么 | 归属与限制 |
| --- | --- | --- |
| 两 Clip transition | 绑定一个合法视频切点、明确类型、时长、对齐和 handles 要求 | Effects 定义转场语义；Timeline 拥有相邻 Clip、切点与 source mapping |
| 单侧 Fade | 绑定一个明确 Video Clip 起始或结束边界，从/到明确纯色 | 不是两个素材间的 Cross Dissolve |
| Clip Transform | 每个Video Clip固定且唯一的position、scale、rotation | Clip-owned持久内容，不是可添加或重排的entry |
| Clip Opacity | 每个Video Clip固定且唯一的opacity | Clip-owned持久内容，不是stack entry，不得存在第二份同义参数 |
| effect stack entry | 属于一个Video Clip的crop、blur或sharpen，具有稳定身份、参数、顺序和enabled状态 | 可添加/删除/disable/reset/重排；不属于Track或Sequence master |
| Clip blend mode | Normal、Multiply、Screen或Overlay之一 | 与同一份Clip Opacity共同参与compositing；Track顺序由Timeline拥有 |
| mask | 只属于一个 blur 或 sharpen effect entry | 最多一个、静态、矩形或椭圆 |
| keyframe | 属于一个 Clip 的一个允许动画参数，保存精确 Clip-local 时间、值和固定插值 | 不固定在 Sequence 绝对时间 |
| Program effect result | 当前 Project 在当前 Program 时间的 fresh 最终画面或稳定错误 | Preview 是观察者，不反写 Project |
| frozen Export result | 启动时冻结 Project、媒体 revision、节目和效果意图后的任务结果 | 后续编辑不改变 active job |

### 5.2 产品状态

| 状态维度 | 可观察状态 | 含义与允许动作 |
| --- | --- | --- |
| 持久启用 | enabled / disabled | disabled 保留声明和子内容但不贡献节目结果；可重新启用或删除 |
| 支持性 | supported / unknown / unsupported / missing | 非 supported 不得按近似类型执行；可查看、定位、删除或以已支持能力明确替换 |
| 当前合法性 | ready / blocked | blocked 说明 handles、参数、媒体、颜色解释或 Project 条件不满足，不提交非法修改 |
| 执行观察 | fresh / preparing / failed / stale | 只描述当前 Preview/Export 观察，不自动修改持久内容 |
| 编辑草稿 | none / auditioning | auditioning 可显示临时反馈；Cancel 或 stale 后完整回到 Project 值 |

### 5.3 持久性分类

| 分类 | 内容 | Save / history / dirty |
| --- | --- | --- |
| Project 持久内容 | transition类型/颜色/时长/对齐，唯一Clip Transform，唯一Clip Opacity，effect stack identity/类型/顺序/参数/enabled，blend mode，mask，keyframe时间/值/插值 | 保存重开；成功修改进入统一历史并影响dirty |
| 每标签会话状态 | Effects selection、展开状态、Inspector焦点、当前lane、hover、bypass、未提交拖动、当前错误展示 | 不进入 Project；不直接造成 dirty |
| 可重建状态 | Preview frame、效果执行结果、mask overlay、缓存、缩略投影、进度与诊断 | 不进入 Project/history/dirty；必须 stale-safe |
| 冻结任务状态 | active Export 的冻结输入、进度、错误和结果 | 属于 job 和发起标签，不反写 Project |

### 5.4 详细要求

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-001` | Core Project是transition、唯一Clip Transform、唯一Clip Opacity、effect stack、blend mode、mask与keyframe的唯一持久工程真相；UI、runtime和输出文件不得成为替代真相。 |
| `FXK-REQ-002` | 每个持久对象必须可归属到准确标签、当前 Sequence、Clip、切点或 effect entry；显示顺序、选中状态和控件实例不得充当身份。 |
| `FXK-REQ-003` | Project 必须保存足以无损恢复已交付产品语义的类型、参数、顺序、时间、插值和启用状态；本文不设计字段或 schema。 |
| `FXK-REQ-004` | selection、Inspector草稿、Timeline lane展开、hover、bypass、frame、overlay、cache、progress和error observation均不是持久效果内容。 |
| `FXK-REQ-005` | transition、单 Clip effect 与 compositing 可以共享产品底线，但本文不要求它们具有一个万能内部执行接口。 |
| `FXK-REQ-006` | 所有持久时间必须能在当前 Sequence edit rate 下精确解释；未帧对齐、NaN、无限、模糊 float 秒或像素时间不得进入 Project。 |
| `FXK-REQ-007` | 未交付类型、参数、mask、插值或编辑入口不得因 runtime、模型、文件内容或未来枚举值存在而显示为可用。 |
| `FXK-REQ-008` | Product、Preview和Export对同一持久对象必须使用同一稳定类型含义；任一消费者不能把未知类型猜成最相近内置类型。 |
| `FXK-REQ-009` | active Export 只消费启动时冻结的 Project、媒体 revision、节目设置和效果意图；任务状态不进入 Project。 |
| `FXK-REQ-010` | 持久修改只有完整成功才改变 Project/history/dirty；临时观察失败不能回滚已成功Project mutation，也不能把旧结果冒充fresh。 |
| `FXK-REQ-011` | 静态参数与关键帧动画是不同产品状态；只有Transform.position/scale/rotation与唯一Clip Opacity可以从静态状态进入动画状态。 |
| `FXK-REQ-012` | unsupported、missing、failed与stale必须保持可区分，恢复动作不得通过解析英文message决定。 |

## 6. 首次 P1 视频转场

### 6.1 类型与用户含义

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-013` | 首次 P1 只提供 Cross Dissolve、Fade From Color 与 Fade To Color 三种内置视频转场；其他库无入口。 |
| `FXK-REQ-014` | Cross Dissolve 只用于两个共享同一合法视频切点的相邻 Video Clip，使前一画面逐渐减少、后一画面逐渐增加。 |
| `FXK-REQ-015` | Fade From Color 只在明确 Video Clip 起始边界从纯色过渡到该 Clip；Fade To Color 只在明确结束边界从该 Clip过渡到纯色。 |
| `FXK-REQ-016` | Fade 默认纯色为黑色，用户可以选择另一种明确纯色；首次P1不把渐变、图像、纹理或Title当作Fade颜色。 |
| `FXK-REQ-017` | 单侧 Fade 不得标记、统计或解释为两个素材之间的 Cross Dissolve；它不需要伪造第二个媒体Clip。 |
| `FXK-REQ-018` | 首次P1不提供wipe、push、slide或风格化transition；文件或模型请求这些类型时按unsupported处理。 |

### 6.2 切点、时长、对齐与 handles

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-019` | 两 Clip transition 只作用于同一视频轨上无gap、无overlap且结束/开始边界精确相接的相邻Clip；不跨轨猜测配对。 |
| `FXK-REQ-020` | Cross Dissolve 默认以切点居中，并允许用户明确改为切点前或切点后；对齐状态属于持久Project内容。 |
| `FXK-REQ-021` | transition时长是正的、精确且可按Sequence edit rate解释的帧对齐范围；零时长、负时长和不可表达时长在提交前拒绝。 |
| `FXK-REQ-022` | 产品在提交和调整前显示transition类型、总时长、对齐方式、两侧当前可用handles、各侧所需量与当前最大合法时长。 |
| `FXK-REQ-023` | 居中对齐分别从前一Clip出点之后和后一Clip入点之前取得所需handle；奇偶帧如何精确分配留给Contract，但UI反馈与最终结果必须一致。 |
| `FXK-REQ-024` | 切点前或切点后对齐仍必须显示两侧所需量；某侧不需要额外handle时明确显示为零，不得隐藏实际媒体依赖。 |
| `FXK-REQ-025` | handle只能来自相同已确认Stream、当前有效source mapping和fresh媒体revision中Clip可见范围外的真实有效画面。 |
| `FXK-REQ-026` | offline、changed、unsupported、binding mismatch、decode failure或无法证明source范围时，不得把缓存帧、另一Stream或旧revision当作有效handle。fresh完整unverified可以消费但保持标签，不得把缓存当作fresh evidence。 |
| `FXK-REQ-027` | 任一侧handle不足时，添加或调整整体阻止，Project/history/dirty不变，并提示缩短transition或先重新trim。 |
| `FXK-REQ-028` | handles不足时不得自动缩短transition、重复画面、冻结边缘帧、移动Clip、改变切点或改变节目内容结束时间。 |
| `FXK-REQ-029` | 添加、调整或删除transition各按一次明确提交形成一个可理解、可定位的统一历史事务；拖动预览不形成history。 |
| `FXK-REQ-030` | 首次P1一个切点最多拥有一个两Clip transition；已有transition时再次添加必须引导调整、替换或取消，不能静默叠加。 |
| `FXK-REQ-031` | Fade只能放在与其方向匹配的明确Clip边界，时长必须落在该Clip可见节目范围内；它不通过隐藏freeze来延长节目。 |
| `FXK-REQ-032` | 任何视频transition都不自动创建、调整、删除或授权audio fade/crossfade；关联A/V也不改变该边界。 |
| `FXK-REQ-033` | Media revision或结构编辑使既有transition不再可执行时，Project声明不被runtime暗删；Program明确阻塞受影响范围，新Export阻止，直到用户完成合法修复或持久删除/替换。 |

## 7. 内置视频效果与 effect stack

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-034` | 首次P1每个Video Clip固定只有一组Clip Transform（position、scale、rotation）和一份Clip Opacity；只有crop、blur、sharpen可作为effect stack entry添加。audio-only Clip、gap和Source Stream不显示这些入口。 |
| `FXK-REQ-035` | exposure、contrast、white balance和saturation继续由Color拥有；Effects不得建立同名、近似名或隐藏的第二套颜色参数。 |
| `FXK-REQ-036` | Titles、Graphics和Captions不是Video Clip effect类型；首次P1不得用预渲染文字、图形或隐藏媒体冒充这些领域。 |
| `FXK-REQ-037` | Clip Transform与Clip Opacity不是effect stack entry，不能重复添加、删除、disable、bypass或参与stack重排，也不得以近义名称建立第二份同义参数；两者仍是Clip-owned、持久、可撤销、可保存的Project内容。 |
| `FXK-REQ-038` | effect stack只容纳crop、blur、sharpen entry；每个entry具有独立identity、内置类型、参数、顺序和enabled状态，顺序始终可见。 |
| `FXK-REQ-039` | 只有添加crop、blur或sharpen entry时才适用Add Effect；目标Clip、类型、默认参数、媒体与Project状态均合法后才提交，成功后选中新entry并产生一个history事务。 |
| `FXK-REQ-040` | 参数显示明确当前值、默认值和合法性；非法、无法解释或不受支持的值在Project mutation前拒绝，不能先保存后runtime钳制。 |
| `FXK-REQ-041` | Delete Effect只从stack移除明确的crop、blur或sharpen entry；删除blur/sharpen时在同一个持久、原子、可撤销事务中删除其关联mask，Undo完整恢复effect与mask；其他entry identity和顺序不被重建。 |
| `FXK-REQ-042` | disable只持久停用明确的stack entry并保留其类型、参数、mask和位置；重新enable恢复同一声明。 |
| `FXK-REQ-043` | Reset单个已动画参数须先说明会恢复默认值并只删除该参数全部keyframe；确认后两者形成一个原子、可撤销事务。Reset Transform同时重置position、scale、rotation并只删除这三者的keyframe，不改变Clip Opacity、stack、mask、blend mode或其他Clip；Reset Clip Opacity只重置Opacity并删除其keyframe，不改变Transform、blend mode或stack。取消、失败或stale时全部不变。 |
| `FXK-REQ-044` | Reset Crop只恢复Crop entry自身参数。Reset Blur或Reset Sharpen只恢复该entry自身效果参数，并在提交前明确说明“关联 Mask 将保留”；其mask identity、rectangle/ellipse类型、position、size、feather和invert全部保留，不删除或重置mask。成功形成一个原子、可撤销事务；取消、失败或stale时effect与mask全部不变。这些effect参数首次P1无keyframe，reset不等于delete。 |
| `FXK-REQ-045` | bypass只允许临时跳过当前选中的crop、blur或sharpen entry进行Program监看比较，并持续显示旁路范围；它不改变Project、history、dirty或Export。 |
| `FXK-REQ-046` | bypass、disable、reset和delete在名称、适用对象、结果、持久性、Undo/Redo与恢复方式上必须明确区分；固定Transform和Clip Opacity只提供适用的参数调整与reset，不伪装成可增删stack entry。 |
| `FXK-REQ-047` | 重排只改变同一Clip内明确entry的stack顺序；成功重排是一个持久、可撤销事务，失败或取消时顺序完全不变。 |
| `FXK-REQ-048` | crop、blur和sharpen等顺序变化必须真实改变处理结果；Preview和Export不能各自使用固定隐藏顺序。 |
| `FXK-REQ-049` | 首次P1不提供Track effect、Sequence master effect、节点、分支图或大型风格库；这些能力无disabled假入口。 |
| `FXK-REQ-050` | disabled entry不贡献节目效果，但其存在和停用状态可保存重开；missing/unsupported entry不能仅因disabled而被静默删除。 |
| `FXK-REQ-051` | 一个stack entry失败不得自动修改Clip Transform、Clip Opacity、blend mode、同stack其他entry的enabled、参数、顺序或identity，也不得改变Clip音频。 |

## 8. 基础层级 compositing 与 blend mode

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-052` | Timeline继续拥有Video Track的bottom-to-top顺序；Effects只定义当前时间各Video Clip效果结果如何按该顺序参与最终画面。 |
| `FXK-REQ-053` | 上方轨道没有可见Video Clip的gap不遮挡下层；存在可见Clip时按该Clip的fresh effect stack、Transform、唯一Clip Opacity和blend mode参与合成。 |
| `FXK-REQ-053A` | 视频进入 Program Canvas 时默认以其 display transform / pixel aspect 解释后的原始显示尺寸居中；小于 Canvas 不自动放大，大于 Canvas 不自动缩小，超出 Canvas 的内容被裁切。默认值不因 Preview 窗口尺寸或 Export preset 改变。 |
| `FXK-REQ-053B` | 用户可以选中单个 Video Clip，在 Program Monitor 内拖动构图框移动素材、拖动控制点等比缩放；也可在设置面板精确设置同一 Clip Transform 的位置与缩放。两种入口写入同一份 Clip-owned 持久参数，成功提交可 Undo/Redo、Save/Reopen 并正确影响 dirty；未提交拖动与取消不写 Project。 |
| `FXK-REQ-053C` | 编辑框与控制点可超出节目画布边界，但保持在 Movix 窗口内的 Preview 编辑区域可见、可操作；画布外须有可查看/可操作的编辑空间，必要时可缩放监看视图。编辑框、控制点、画布外素材均不进入最终 Program 像素或 Export；不要求悬浮到应用窗口外。监看视图缩放不改变持久 Transform。 |
| `FXK-REQ-053D` | 上层素材只在自身实际覆盖区域参与合成；覆盖区域外不因该层填黑而遮住下层。默认 Opacity 为 100%，只在用户降低时于上层覆盖区域内混合；所有层均未覆盖的 Canvas 区域显示节目黑背景。 |
| `FXK-REQ-053E` | 同一拖动中，视频可见边界接近输出画布四条边时自动精确对齐并显示对应辅助线：平移可同时吸附横纵两轴，控制点等比缩放保持既有比例与锚点、只调整同一缩放自由度并至多贴合一条边。阈值按 Preview 显示空间衡量（进入 8、退出 12 个 Qt 逻辑像素），monitor zoom 与 DPI 不改变手感；无有效候选时按原始指针继续拖动，不引入自动修正。吸附目标只有输出画布边界，不含中心线、其他 Clip、网格或旋转角。吸附与辅助线是当前手势的临时状态，不写 Project/history/revision/dirty，不进入 Preview/Export 像素，取消、松手、切换选择或失去有效手势即清除；松手只提交最终 Transform，一次有效手势最多一次 Undo。多选批量变换不含吸附。 |
| `FXK-REQ-054` | Normal是普通上层覆盖语义并受唯一Clip Opacity控制；Opacity的中性/默认状态必须明确且可重复。 |
| `FXK-REQ-055` | Multiply、Screen与Overlay分别作为三个明确内置blend mode提供；产品应以可观察画面和名称区分，本文不锁定数学实现。 |
| `FXK-REQ-056` | 首次P1只提供Normal、Multiply、Screen、Overlay四种模式；未知模式不得fallback到Normal后冒充可靠结果。 |
| `FXK-REQ-057` | 每个Video Clip只有一份Clip Opacity；它与blend mode属于Clip-owned持久节目意图，切换Monitor、窗口、Track可见性观察或Export preset不得改写，也不得再由stack提供第二份opacity。 |
| `FXK-REQ-058` | 用户可观察的固定处理顺序是：有序effect stack -> Clip Transform -> Clip Opacity与blend mode compositing；Program与Export都遵守该顺序。具体跨域执行结构和接口留给Architecture/Contract。 |
| `FXK-REQ-059` | blend/effect不得重新猜输入颜色空间、节目色彩意图或调色参数；Color未就绪时按Color的Program/Export阻塞政策处理。 |
| `FXK-REQ-060` | Program与Export必须对四种blend mode、唯一Clip Opacity、Track层级和固定处理顺序使用相同语义；实时性能差异不能改变节目含义。 |
| `FXK-REQ-061` | 某一视频层效果或合成失败时不得静默退回只显示下层并报告成功；视频错误也不得修改节目音频选择或mix。 |

## 9. blur / sharpen 静态 mask

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-062` | 首次P1只有明确的blur或sharpen stack entry可以关联mask；Clip Transform、Clip Opacity和crop entry不显示mask入口。 |
| `FXK-REQ-063` | 每个blur或sharpen entry最多一个mask；已有mask时添加第二个整体拒绝，并引导编辑、删除或替换现有mask。 |
| `FXK-REQ-064` | mask形状只允许rectangle或ellipse，并提供静态position、size、feather和invert；默认值与当前值必须可见。 |
| `FXK-REQ-065` | mask只限制其关联effect的作用区域，不改变其他effect、Clip source mapping、Track层级或Color解释。 |
| `FXK-REQ-066` | mask位置、大小和羽化必须在当前受影响画面中得到可解释反馈，不能由窗口zoom、DPI或overlay坐标成为Project真相。 |
| `FXK-REQ-067` | mask是静态Project内容，任何mask参数都不能添加keyframe；动画、跟踪或迟到分析结果不得反写mask。 |
| `FXK-REQ-068` | 自由绘制、钢笔路径、多mask布尔运算、自动跟踪、AI跟踪和基于内容的隐藏修正均明确unsupported。 |
| `FXK-REQ-069` | Reset Mask是独立动作：只把当前mask的position、size、feather和invert恢复为其rectangle或ellipse类型的明确默认值，保留mask identity和当前类型，不改变关联Blur/Sharpen参数、effect enabled或stack顺序。成功形成一个原子、可撤销事务；已是默认状态时不制造空history或错误dirty，取消、失败或stale时mask、effect、history和dirty全部不变。 |
| `FXK-REQ-070` | Delete Mask是独立、持久、原子、可撤销的Project mutation，只移除当前mask并保留关联Blur/Sharpen entry及其参数、enabled状态和stack顺序；不得与Reset Effect或Reset Mask混淆，取消、失败或stale时全部不变。disable关联effect时保留mask但不执行；Delete Effect仍按`FXK-REQ-041`在同一删除事务中删除关联mask并可完整Undo。 |
| `FXK-REQ-071` | effect重排后mask继续跟随原effect identity；不得按“第几个blur”重新绑定到另一entry。 |
| `FXK-REQ-072` | mask无法执行、类型未知或参数不受支持时，关联effect及受影响节目范围明确失败，不能把无mask全画面效果冒充成功。 |

## 10. keyframe 时间、值与 interpolation

### 10.1 参数范围与时间

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-073` | 首次P1只有Transform.position、Transform.scale、Transform.rotation和Clip Opacity可以添加keyframe；每个keyframe明确属于一个Clip和一个参数。 |
| `FXK-REQ-074` | crop、blur、sharpen、mask、blend mode、enable/disable、Color参数、文本、枚举和资源选择拒绝Add Keyframe且无伪入口。 |
| `FXK-REQ-075` | keyframe使用可解释的Clip-local精确时间，并映射到当前Sequence合法帧边界；它不固定在Sequence绝对时间后与Clip脱离。 |
| `FXK-REQ-076` | 用户只能在当前Clip可见节目帧范围内创建新keyframe；trim后隐藏的既有点可以保留在该Clip的可恢复local时间域。 |
| `FXK-REQ-077` | 同一Clip、同一参数、同一Clip-local时间最多一个keyframe；在已有点位置提交值应明确更新该点，不能制造重叠点。 |
| `FXK-REQ-078` | 添加第一个keyframe记录当前静态参数值，不应仅因开启动画让当前画面跳变；成功添加是一个history事务。 |
| `FXK-REQ-079` | keyframe值必须服从所属参数同一合法范围和单位；非法值在Project mutation前拒绝，不由Preview/Export各自钳制。 |
| `FXK-REQ-080` | 有keyframe的参数在任一可见时间显示可解释的evaluated值，并能区分当前位置恰有keyframe还是仅由相邻点计算得到。 |

### 10.2 五种固定插值

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-081` | Hold保持当前keyframe值，直到下一keyframe时间才直接切换到新值。 |
| `FXK-REQ-082` | Linear在当前点与下一点之间按节目时间匀速改变参数值。 |
| `FXK-REQ-083` | Ease In使变化接近下一点时逐渐减速；其名称和预览不得与Ease Out互换。 |
| `FXK-REQ-084` | Ease Out使变化离开当前点时逐渐加速；用户不需要编辑隐藏曲线控制点。 |
| `FXK-REQ-085` | Ease In Out使变化开始和结束都较平滑，使用产品固定、可重复的预设。 |
| `FXK-REQ-086` | interpolation属于从当前keyframe到下一keyframe的区段；最后一个点之后保持最后值，首个点之前保持首个值。 |
| `FXK-REQ-087` | 修改interpolation是持久、可撤销的Project mutation，并在Inspector、Timeline反馈、Program和Export中指向同一区段。 |
| `FXK-REQ-088` | 首次P1不提供自定义Bézier、速度曲线、曲线手柄或任意easing；未知插值不fallback到Linear。 |

### 10.3 编辑结果

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-089` | 首次P1没有auto-key：在无keyframe的时间调整已动画参数不得静默创建点，用户须明确Add Keyframe或定位已有点。 |
| `FXK-REQ-090` | 在当前时间存在keyframe时，Inspector提交新值只修改该点；取消、非法值或stale时Project和evaluated结果保持原值。 |
| `FXK-REQ-091` | 删除keyframe是持久、可撤销修改；删除后相邻区段按剩余点重新解释，不保留不可见幽灵点。 |
| `FXK-REQ-092` | 删除某参数最后一个keyframe时，以该点值作为新的明确静态参数值，避免删除动作本身造成无来源跳变；Undo恢复原动画。 |

## 11. Inspector 与 Timeline 基础关键帧编辑

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-093` | Inspector只编辑当前标签、当前Sequence中明确选中的一个Video Clip及其固定Transform、Clip Opacity或明确stack entry；keyframe控件只出现在四个已授权参数上，多选时不暗中批量写入。 |
| `FXK-REQ-094` | 每个允许动画参数显示是否已有keyframe、当前位置是否命中keyframe，以及Add/Delete可用性和阻塞原因。 |
| `FXK-REQ-095` | Previous/Next按Clip-local时间在同一参数的可见keyframe间导航；到边界时保持位置并给出明确反馈，不跳到另一参数或Clip。 |
| `FXK-REQ-096` | Timeline提供与当前Clip和参数对应的简单keyframe lane，显示精确点位和选中状态；lane不是第二份keyframe数据。 |
| `FXK-REQ-097` | 首次P1一次只选择并移动一个keyframe；复杂框选、批量缩放、多参数联动和曲线批量编辑无入口。 |
| `FXK-REQ-098` | 移动keyframe只能提交到该Clip可解释的合法帧边界；目标时间已有同参数点时拒绝或要求用户先删除，不能静默覆盖。 |
| `FXK-REQ-099` | 拖动中的位置和值反馈必须与最终提交一致；Escape/Cancel、失焦政策或stale使草稿丢弃时Project/history/dirty不变。 |
| `FXK-REQ-100` | 成功移动一个keyframe产生一个可理解、可定位的统一历史事务；重复mouse move不制造多个history entry。 |
| `FXK-REQ-101` | trim隐藏的范围外keyframe不显示为当前可编辑lane点；重新合法延长后恢复同一identity、值和插值。 |
| `FXK-REQ-102` | 首次P1不提供完整curve editor、speed graph、handle、多keyframe批量缩放或属性选择性copy/paste。 |

## 12. Timeline 结构编辑后的语义

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-103` | Clip Transform、Clip Opacity、blend mode、effect stack、mask和keyframe是Clip-owned内容；Track-owned顺序和Clip placement仍由Timeline拥有。 |
| `FXK-REQ-104` | move Clip时，其Transform、Clip Opacity、blend mode、全部stack entry、参数、enabled状态、mask和keyframe随同一Clip移动，Clip-local时间不变；不得留在原Sequence绝对时间。 |
| `FXK-REQ-105` | trim缩短Clip时，落到新可见范围外的keyframe暂时隐藏但不永久删除；仍可见点的值、时间和interpolation不被重写。 |
| `FXK-REQ-106` | 再次延长且Timeline source mapping、媒体范围和原Clip可恢复local域均合法时，隐藏keyframe以原identity和值重新可见。 |
| `FXK-REQ-107` | 延长超出合法source范围、无法证明原local映射或媒体revision不兼容时整体拒绝；不得恢复旧keyframe到错误画面。 |
| `FXK-REQ-108` | split本身不得改变原Clip在任何对应节目帧上的可见动画结果：左Clip和右Clip的每个可见帧都必须与未split前原Clip在同一节目帧的结果一致，且适用于Hold、Linear、Ease In、Ease Out和Ease In Out。 |
| `FXK-REQ-109` | split不能制造跳变、停顿、重复动画或无来源参数值；本文只锁定逐帧可见结果，不规定如何分割曲线、保存插值相位或生成边界表示。 |
| `FXK-REQ-110` | split后左右Clip及其Transform、Clip Opacity、stack、mask和keyframe等持久内部对象使用独立identity，可分别编辑；不得让一侧后续修改反写另一侧。 |
| `FXK-REQ-111` | split涉及的全部Effects与keyframe变化属于同一个Timeline结构历史事务；若“原keyframe只分给一侧”的内部方案与逐帧结果不变冲突，以可见结果不变为产品要求，内部表示留给Architecture/Contract。 |
| `FXK-REQ-112` | delete Clip同时删除其Clip-owned Transform、Clip Opacity、blend mode、effect stack、mask和keyframe；Undo完整恢复identity、参数、顺序、时间与可见结果。 |
| `FXK-REQ-113` | copy/duplicate Clip时复制Transform、Clip Opacity、blend mode、effect stack、参数、enabled、mask和keyframe内容，但新Clip及全部持久内部对象获得新identity。 |
| `FXK-REQ-114` | copy/duplicate不自动复制或创建切点transition；新位置只有用户明确添加后才拥有transition。 |
| `FXK-REQ-115` | split不在新切点自动创建transition；既有外侧transition只在仍满足原切点、handle和媒体条件时保留。 |
| `FXK-REQ-116` | move或trim若会使既有transition失去原切点、相邻关系、合法handles、source mapping或媒体条件，普通编辑必须在Project mutation前阻止，并显示受影响transition、原因及相关Clip/handle。用户可取消、调整剪辑，或明确选择“删除转场后继续”；后者在提交前同时摘要将删除的transition与将执行的结构编辑，并将删除与move/trim作为一个原子、可撤销历史事务。任一步失败、取消或stale时transition、Clip、history和dirty全部不变；不得自动缩短、静默删除、冻结或重复画面。明确delete参与Clip时，相关transition可在可见摘要后随delete原子删除。 |

## 13. History、Save、dirty、多标签与生命周期

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-117` | transition、Transform、Clip Opacity、blend mode、stack entry、参数、顺序、enabled、reset、mask和keyframe的每次明确成功提交，按发生顺序进入`OPEN-054`每标签单一线性Project历史。 |
| `FXK-REQ-118` | 一次多对象复制、split或删除中的Effects变化属于该用户结构事务，不按每个内部effect或keyframe制造隐藏Undo步骤。 |
| `FXK-REQ-119` | Save不是Effects编辑且不截断history；保存只推进完整Project clean baseline，Undo/Redo回到规范保存内容时clean，离开时dirty。 |
| `FXK-REQ-120` | 保存重开恢复全部已支持Effects持久内容；history、selection、lane、bypass、frame、cache、error和active job不伪装为Project内容。 |
| `FXK-REQ-121` | no-op reset、选择、hover、lane展开、Previous/Next导航、bypass、未提交拖动和只读错误观察不产生history或dirty。 |
| `FXK-REQ-122` | apply/undo/redo若发现标签、Sequence、Clip/cut、Project revision、媒体revision或目标集合stale，Project、history cursor/branch、dirty、selection和Program结果全部保持操作前。 |
| `FXK-REQ-123` | 每个工程标签拥有独立Effects内容、selection、Inspector草稿、lane、bypass、错误和任务归属；只有应用级明确共享设置可以跨标签，首次P1未定义此类Effects设置。 |
| `FXK-REQ-124` | 切换标签只切换前台投影并按Preview规则停声/暂停旧标签；旧标签Effects内容不变，切回后从其fresh Project重新观察。 |
| `FXK-REQ-125` | 迟到frame、effect、mask、handle validation或keyframe audition结果若不能证明属于同一标签、Project/媒体revision和请求语义，必须丢弃且不dirty。 |
| `FXK-REQ-126` | 关闭标签不增加Effects专属破坏性确认，仍服从dirty与active Export权威流程；真实关闭后无Effects UI、错误、任务或迟到结果复活。 |
| `FXK-REQ-127` | unknown/unsupported持久声明若当前版本不能安全保留，Save/Save As必须阻止并说明风险；不得静默删除、降级或改写后保存。 |

## 14. Preview、Export、错误与恢复

| 详细要求 | 产品行为 |
| --- | --- |
| `FXK-REQ-128` | Program Preview观察当前Project在当前Program时间的fresh最终效果/合成结果；Source Monitor继续观察原始Source，不把Timeline effect stack当Source真相。 |
| `FXK-REQ-129` | 同一冻结Project、媒体revision、Canvas、Color intent、Track层级和Effects内容在Program与Export中必须具有相同节目语义。 |
| `FXK-REQ-130` | 成功Project mutation后Program按R1d规则保持精确playhead和原playing/paused意图重新准备fresh结果；旧frame不得覆盖。 |
| `FXK-REQ-131` | 内置effect、transition、mask、keyframe或blend无法可靠执行时，Program在受影响时间/Clip/层级显示稳定原因和可定位范围，不用旧frame或无效果画面冒充可靠结果。 |
| `FXK-REQ-132` | 任一已启用持久Effects能力missing、unknown、unsupported或failed时，新Export preflight必须阻止；不能Preview静默bypass而Export执行，或反之。 |
| `FXK-REQ-133` | 用户成功提交disable、delete或受支持替换后，新Export可按新的明确Project意图重新检查；monitor-only bypass永远不构成Export授权。 |
| `FXK-REQ-134` | runtime failure不自动修改Project；Retry同一fresh观察、适用于stack entry的disable/delete、适用于明确对象的reset以及Undo都是不同动作，固定Transform与Clip Opacity不得因此获得stack动作；只有持久动作成功才进入history/dirty。 |
| `FXK-REQ-135` | active Export启动后，后续effect/keyframe编辑、Undo/Redo、Save、disable、delete或标签切换只影响当前Project和后续任务，不改变冻结job。 |
| `FXK-REQ-136` | frozen job遇到Effects失败时保持该job真实failed/cancelled/completed边界和所属标签，不读取后来修复后的Project冒充原任务成功。 |
| `FXK-REQ-137` | 取消、失败或stale的Effects编辑/验证不留下部分Project、history entry、错误dirty或成功通知；未知异常不显示为ready/completed。 |
| `FXK-REQ-138` | 视频effect/transition错误只影响视频节目可靠性，不改写Audio Clip、program mix、audio effect或crossfade；Export整体能否交付仍由Delivery preflight汇总。 |
| `FXK-REQ-139` | Color input interpretation或program intent未就绪时，blend/effect不得自行fallback；Program和Export继续服从R1g可靠颜色阻塞政策。 |
| `FXK-REQ-140` | AI只能请求已经形成Product、Architecture/Contract且真实交付的Effects动作；未交付类型、mask动画、跟踪、曲线或节点请求必须诚实拒绝。 |
| `FXK-REQ-141` | AI不得生成隐藏预渲染Clip、缓存块、Title/Graphic或UI私有参数来模拟Effects；未来AI Accept仍服从scope、stale、统一history和Project真相。 |
| `FXK-REQ-142` | 后续新增内置transition必须具有可识别类型、可解释参数/默认值、明确时长/对齐/handles、稳定保存重开、Undo/Redo和Preview/Export一致性；不得改变既有类型含义。 |
| `FXK-REQ-143` | 内部扩展边界与版本兼容Contract必须在首次transition实现前完成，但R1h不设计接口；第三方plugin、SDK、脚本扩展和万能执行接口继续不在范围。 |

## 15. P1 后续与 P2 边界

| 分层 | 可以继续评审 | 本文没有授权 |
| --- | --- | --- |
| 后续P1 | 新的内置transition、逐项扩展可动画数值参数、更多受控blend mode、属性复制、有限多点编辑 | 不因内部通用能力自动开放入口 |
| P2 | 自由形状mask、跟踪、mask动画、曲线/速度编辑、节点式compositing、Track/Sequence master effect | 必须另建产品决定和Contract |
| 独立长期领域 | Titles/Graphics/Captions、第三方plugins/SDK、Interchange中的效果往返 | 不由Effects首批模型提前吞并 |

新增内置transition是受控产品扩展，不等于插件系统。每次新增仍需明确类型、用户用途、参数、默认值、handles、错误、版本兼容和验收，不得只注册一个名称就自动成为已支持能力。

## 16. 跨领域产品责任矩阵

| 领域 | 向 Effects 提供 | Effects 直接拥有 | Effects 不得越权 |
| --- | --- | --- | --- |
| Workspace / Project | 当前标签、Project、save baseline、统一history、dirty、关闭与任务归属 | Effects内容的标签隔离、持久mutation和stale要求 | 选择多标签对象图、保存owner、schema或关闭顺序 |
| Timeline / Editing | Sequence、Clip/Track identity与顺序、精确节目时间、source mapping、placement、move/trim/split/delete/copy结果 | transition/effect/mask/keyframe的产品语义及结构编辑后的继承结果 | 拥有Clip、Track、切点、source mapping或结构编辑算法 |
| Media | Asset/Stream identity、binding、可用source范围、display transform、revision和媒体状态 | handles消费条件与效果对fresh媒体的依赖 | 自选Stream、接受媒体、Relink/Replace或猜revision |
| Preview / Monitoring | Program/Source对象、position、transport、fresh观察和错误投影 | Program效果结果、bypass范围和失败语义 | 建立第二份效果真相、修改Project或把Source当Program |
| Export / Delivery | 冻结Project/Sequence/媒体revision、任务和交付流程 | 要求消费同一效果、合成、transition和keyframe语义 | 选择codec/provider、preset、receipt字段或队列政策 |
| Color | input interpretation、program color intent、校色和可靠颜色状态 | 通用视频effect stack、blend、mask和动画交接 | 重建曝光/对比/白平衡/饱和度或猜颜色空间 |
| Audio | Project/program mix、audio effects、fades/crossfades和声音错误 | 无；只保证视频效果不隐式改变音频 | 创建audio crossfade、拥有audio automation或以视频错误改mix |
| Titles / Graphics / Captions | 后续持久图文对象及其节目合成要求 | 不拥有其文本、样式、字体、字幕时间或资源 | 用预渲染/隐藏effect提前实现图文字幕 |
| AI Editing | intent、scope、baseline、candidate、Accept、stale、授权和统一history交接 | 定义哪些已交付Effects动作可请求及领域合法性 | 绕过未交付能力、生成黑盒或自动应用stale结果 |
| Performance / Cache | 建议规模、响应目标、缓存失效和资源预算 | 登记效果更新、scrub、Export竞争和stale待测场景 | 选择GPU、线程、缓存格式、预渲染或数值门槛 |

## 17. 行为矩阵

| 用户动作 / 状态 | Project内容 | history / dirty | Program | 新Export |
| --- | --- | --- | --- | --- |
| 添加/调整合法transition | 成功后改变 | 一个事务 / dirty按baseline | fresh显示 | 使用新结果 |
| handles不足 | 不变 | 不变 | 保留fresh旧Project并说明阻塞 | 旧Project仍可输出；非法草稿不进入 |
| disable stack entry | enabled变为disabled，entry与mask保留 | 一个事务 / 可能dirty | fresh不执行该entry | 明确不执行该entry |
| bypass stack entry | 不变 | 不变 | 持续标识的临时比较 | 完全不受影响 |
| Reset动画参数 / Transform / Clip Opacity | 对应值回默认并只删除作用范围内keyframe | 确认后一个原子事务 / 可能dirty | fresh默认结果 | 使用默认结果 |
| Reset Crop / Blur / Sharpen Effect | 只恢复entry自身参数；Blur/Sharpen关联Mask完整保留 | 一个原子事务 / 可能dirty | fresh显示重置后的effect与原Mask | 使用同一结果 |
| Reset Mask | 只恢复Mask参数，identity和类型保留 | 一个事务；no-op不增history/dirty | fresh显示默认Mask参数 | 使用同一结果 |
| Delete Mask | 只移除Mask，关联effect及stack状态保留 | 一个事务 / 可能dirty | fresh显示无Mask的该effect | 使用同一结果 |
| Delete Effect | entry删除；Blur/Sharpen关联Mask同事务删除 | 一个事务 / 可能dirty | fresh重算 | 使用删除后结果 |
| move/trim破坏transition | 普通编辑不变；明确“删除转场后继续”才同时删除transition并编辑Clip | 普通阻止不变；明确继续为一个原子事务 | 只显示已提交的fresh结果 | 使用已提交结果 |
| keyframe drag audition | 不变直到提交 | 不变 | 可临时预览 | 不受影响 |
| effect runtime failed | 不变 | 不变 | 标错且不伪装fresh | 阻止新任务 |
| active Export后继续编辑 | 当前Project改变 | 正常记录 | 当前Project fresh结果 | active job仍用冻结输入 |
| 切换/关闭标签 | 各标签Project不变或按关闭流程处理 | 不跨标签 | 旧结果不进入新标签 | job保持原标签归属 |

## 18. `OPEN-032`～`OPEN-034` 锁定结论

### 18.1 `OPEN-032`：首次 P1 transitions

首次P1锁定Cross Dissolve、Fade From Color、Fade To Color，Fade默认黑色并允许其他明确纯色。Cross Dissolve默认切点居中，可选切点前/后；产品显示时长、对齐、两侧handles和最大合法时长。handles不足时阻止并提示缩短或重新trim，不自动缩短、重复、冻结、移动Clip、改变节目时长或创建audio crossfade。move/trim会破坏既有transition时先阻止；只有用户在看见删除对象和结构编辑摘要后明确选择“删除转场后继续”，才以一个原子、可撤销事务同时完成。单侧Fade只作用明确Clip边界，不冒充两素材Cross Dissolve。擦除、推拉、滑动和大型风格库延期。

### 18.2 `OPEN-033`：首次 P1 视频效果与 compositing

首次P1锁定每个Video Clip固定一组Transform（position、scale、rotation）和一份Clip Opacity；只有crop、blur、sharpen是可添加、删除、disable、reset和重排的effect stack entry。用户可观察顺序固定为有序effect stack -> Clip Transform -> Clip Opacity与Normal、Multiply、Screen、Overlay合成，不存在第二份同义Transform或Opacity。每个blur或sharpen最多一个静态rectangle/ellipse mask，支持position、size、feather、invert。Reset Blur/Sharpen只恢复effect参数并明确保留完整Mask；Reset Mask只恢复Mask参数；Delete Mask只移除Mask；Delete Effect才连同关联Mask删除。节点/分支图、Track/Sequence master effect、完整blend库、风格化大库、自由mask、多mask运算、跟踪和mask动画延期；Color、Audio与Titles边界保持独立。

### 18.3 `OPEN-034`：首次 P1 keyframes

首次P1只有Transform.position、Transform.scale、Transform.rotation和Clip Opacity可添加Clip-local精确keyframe；支持Hold、Linear、Ease In、Ease Out、Ease In Out。Inspector提供添加、删除、Previous/Next和当前位置状态，Timeline提供简单lane及单点选择/移动。move跟随Clip，trim隐藏并可合法恢复；split后左右每个对应节目帧都必须与未split前相同，内部如何表示留给后续Architecture/Contract；delete删除且Undo恢复，copy/duplicate复制内容但使用新identity。其他参数、mask、blend、enable/disable、Color、文本/枚举/资源均不可动画；曲线编辑器、Bézier、速度图、手柄、批量缩放和属性选择性粘贴延期。

上述三项决定锁定产品行为，不选择内部owner、字段、API、执行图、渲染库或实现顺序。

## 19. R0 Requirement 追踪

| R0 Requirement | 本文覆盖位置 | 主要验收场景 |
| --- | --- | --- |
| `FX-001` | §6、§12–14、§18.1 | `FXK-SC-001`–`FXK-SC-007`、`FXK-SC-024`、`FXK-SC-031` |
| `FX-002` | §7–9、§12–14、§18.2 | `FXK-SC-008`–`FXK-SC-014`、`FXK-SC-028`–`FXK-SC-030`、`FXK-SC-041` |
| `FX-003` | §10–14、§18.3 | `FXK-SC-015`–`FXK-SC-023`、`FXK-SC-025`–`FXK-SC-027`、`FXK-SC-041` |
| `PRO-001`、`PRO-002` | §4.3、§13–14 | `FXK-SC-025`–`FXK-SC-033` |
| `NAV-005`、`DOC-006` | §13 | `FXK-SC-027` |
| `AI-003`–`AI-005`、`AI-008`–`AI-010` | §14、§16 | `FXK-SC-038` |
| `AUD-002` | §6.2、§14、§16 | `FXK-SC-007`、`FXK-SC-035` |
| `COL-001`–`COL-003` | §7–8、§14、§16 | `FXK-SC-034` |
| `TIT-001`、`TIT-002` | §4.2、§7、§16 | `FXK-SC-036` |

## 20. 产品验收场景

所有场景只描述用户可观察结果，不规定类、DTO、线程、GPU、shader、缓存、render graph或composition实现。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要要求 |
| --- | --- | --- | --- |
| `FXK-SC-001` 有效Cross Dissolve | 两个同轨相邻Video Clip有足够handles -> 在切点添加默认transition | 默认居中；显示时长/handles/max；Program渐变正确；一次history且dirty准确 | `FXK-REQ-013`–`FXK-REQ-030` |
| `FXK-SC-002` Fade默认与自定义色 | Clip起点加Fade From、终点加Fade To -> 使用默认 -> 改色 | 默认黑色；自定义纯色保存；两种方向名称和结果准确 | `FXK-REQ-015`–`FXK-REQ-017`、`FXK-REQ-031` |
| `FXK-SC-003` 三种对齐 | 对同一Cross Dissolve依次选择居中、切点前、切点后 | 时长、所需handles、最大合法时长和Program区间随选择明确变化 | `FXK-REQ-020`–`FXK-REQ-024` |
| `FXK-SC-004` handles不足 | 请求超过任一侧可用handle的transition | 提交阻止；指出不足侧和max；Project/history/dirty不变 | `FXK-REQ-022`–`FXK-REQ-028` |
| `FXK-SC-005` 不补帧不改节目 | 对不足handle重复尝试并观察Timeline/EOS | 不自动缩短、repeat、freeze、移动Clip或改变节目时长 | `FXK-REQ-027`–`FXK-REQ-028` |
| `FXK-SC-006` Fade不冒充Dissolve | 单Clip边界加Fade并查看Inspector/Timeline摘要 | 明确是单侧Fade，不生成第二Clip或Cross Dissolve关系 | `FXK-REQ-014`–`FXK-REQ-017` |
| `FXK-SC-007` 无音频crossfade | linked A/V切点添加/调整/删除视频transition | 音频波形、mix、fade/crossfade均不变；历史摘要无音频修改 | `FXK-REQ-032`、`FXK-REQ-138` |
| `FXK-SC-008` 固定属性与首批stack entry | 选择Video Clip -> 查看Transform和Clip Opacity -> 依次添加crop、blur、sharpen | Transform和Opacity各只出现一次且不可添加/重排；stack只出现三类entry；全部可保存/撤销 | `FXK-REQ-034`、`FXK-REQ-037`–`FXK-REQ-040` |
| `FXK-SC-009` stack entry四动作 | 对同一crop/blur/sharpen entry执行disable、enable、reset、bypass、delete及Undo | 动作适用对象和持久性不同且文案准确；Undo恢复；bypass不dirty；Transform/Opacity不出现这些stack动作 | `FXK-REQ-041`–`FXK-REQ-046` |
| `FXK-SC-010` stack重排与固定处理顺序 | 建立crop、blur、sharpen -> 改变stack顺序 -> 调整Transform和Clip Opacity | stack重排产生可理解差异；固定执行“stack -> Transform -> Clip Opacity/blend”；Preview/Export同序 | `FXK-REQ-047`–`FXK-REQ-048`、`FXK-REQ-058` |
| `FXK-SC-011A` 原尺寸、裁切与编辑框 | 在 640x320 Canvas 中居中叠加 160x160 上层与 640x320 下层；再换用大于 Canvas 的上层；拖框移动/等比缩放并在设置面板修改同一参数，Undo/Redo、Save/Reopen | 小素材显示为 160x160，大素材默认保持原尺寸并裁切；上层区域外显示下层；上层默认不半透明。框和手柄可越出 Canvas 但不越出应用窗口，画布外素材不进入导出；监看缩放不改 Project，两入口提交同一 Transform | `FXK-REQ-053A`–`FXK-REQ-053D` |
| `FXK-SC-011B` 画布边缘吸附 | 选中单层、边界接近画布四条边 -> 平移/等比缩放 -> 松手 -> Undo/Redo、Save/Reopen | 可见边界精确贴合画布边并显示该边辅助线；缩放保持比例与锚点；阈值按显示空间、zoom 不改变手感；无候选时按指针继续；取消/切选择清除辅助线且零事务；辅助线不出现在 Preview/Export | `FXK-REQ-053E` |
| `FXK-SC-011` 四种blend | 上下两层有效Video Clip -> 依次选择Normal/Multiply/Screen/Overlay并调Clip Opacity | 四种结果可区分；gap显示下层；保存重开一致 | `FXK-REQ-052`–`FXK-REQ-060` |
| `FXK-SC-012` 矩形mask | blur添加rectangle mask -> 调position/size/feather/invert | 只有mask区域受blur；静态参数可撤销保存；窗口zoom不改Project | `FXK-REQ-062`–`FXK-REQ-070` |
| `FXK-SC-013` 椭圆mask | sharpen添加ellipse mask -> 羽化并反转 | 形状、羽化和反转结果可理解；只影响关联sharpen | `FXK-REQ-063`–`FXK-REQ-066` |
| `FXK-SC-014` mask拒绝项 | 已有mask再添加第二个 -> 尝试自由绘制、动画、跟踪或AI跟踪 | 全部明确拒绝或无入口；Project/history/dirty不变 | `FXK-REQ-063`、`FXK-REQ-067`–`FXK-REQ-068` |
| `FXK-SC-015` 四参数关键帧 | 对Transform.position、Transform.scale、Transform.rotation和Clip Opacity分别添加两个keyframe | point归属、local时间和值可见；Program形成动画；保存重开一致 | `FXK-REQ-073`、`FXK-REQ-075`–`FXK-REQ-080` |
| `FXK-SC-016` 拒绝其他参数动画 | 对crop/blur/sharpen/mask/blend/disable/Color/文本/枚举/资源请求keyframe | 无假入口或明确unsupported；不产生Project mutation | `FXK-REQ-074`、`FXK-REQ-088` |
| `FXK-SC-017` 五种interpolation | 同一动画区段依次选择Hold、Linear、Ease In、Ease Out、Ease In Out | 跳变、匀速和三种平滑结果可区分；Program/Export一致 | `FXK-REQ-081`–`FXK-REQ-088` |
| `FXK-SC-018` Inspector导航 | 多个点 -> Previous/Next -> 在点上改值/删除 | 只在同参数可见点间导航；状态准确；修改/删除可Undo | `FXK-REQ-089`–`FXK-REQ-095` |
| `FXK-SC-019` Timeline单点移动 | 显示lane -> 选择单点拖到合法帧 -> Cancel/再提交 | Cancel全不变；提交精确且一个history；occupied目标不静默覆盖 | `FXK-REQ-096`–`FXK-REQ-100` |
| `FXK-SC-020` move Clip | 含Transform、Clip Opacity、stack、mask和keyframe的Clip跨兼容Track move | 全部Clip-owned内容随Clip；local时间和值不变；原绝对Sequence位置无遗留点 | `FXK-REQ-103`–`FXK-REQ-104` |
| `FXK-SC-021` trim与重新延长 | 向内trim越过若干keyframe -> 再合法向外延长 | 点先隐藏后以原identity/值/插值恢复；非法延长整体拒绝 | `FXK-REQ-105`–`FXK-REQ-107` |
| `FXK-SC-022` split逐帧结果不变 | 分别在Hold、Linear、Ease In、Ease Out、Ease In Out动画中间split，并逐帧比较split前后 | 左右每个可见帧都等于原Clip同一节目帧结果；无跳变、停顿、重复或无来源值；两侧identity独立且一次结构事务 | `FXK-REQ-108`–`FXK-REQ-111` |
| `FXK-SC-023` delete与copy/duplicate | 删除含Effects的Clip并Undo -> copy/duplicate到新位置 | 删除/恢复完整；复制内容等价但所有新对象identity不同；无自动transition | `FXK-REQ-112`–`FXK-REQ-114` |
| `FXK-SC-024` 结构编辑影响transition | move/trim使既有transition失去cut、相邻关系、handles或合法媒体映射 -> 取消 -> 再选“删除转场后继续” -> 制造失败/stale；另行delete参与Clip | 普通编辑先阻止并定位transition、原因和Clip/handle；明确继续前同时显示删除与编辑，成功时一个可撤销事务，取消/失败/stale全部不变；delete参与Clip时相关transition在同一摘要中原子删除 | `FXK-REQ-033`、`FXK-REQ-115`–`FXK-REQ-116` |
| `FXK-SC-025` Save关闭重开 | 建立transition/effects/blend/mask/keyframes -> Save -> 关闭重开 | 持久内容规范恢复；selection/lane/bypass/history不伪装恢复 | `FXK-REQ-119`–`FXK-REQ-120` |
| `FXK-SC-026` Undo/Redo与dirty | 连续调整parameter、reorder、mask、keyframe -> Save -> Undo/Redo | 单一顺序可理解；回保存内容clean，离开dirty；无空事务 | `FXK-REQ-117`–`FXK-REQ-122` |
| `FXK-SC-027` 多标签与迟到结果 | A预览/拖动/验证中切B -> 关闭A -> A结果迟到 | B不显示A的selection、bypass、frame或error；关闭后A不复活 | `FXK-REQ-123`–`FXK-REQ-126` |
| `FXK-SC-028` effect执行失败 | 注入blur/sharpen/stack failure并停在受影响区间 | Program标出Clip/范围/原因，不显示旧frame或无效果成功画面 | `FXK-REQ-131`、`FXK-REQ-134` |
| `FXK-SC-029` Program标错Export阻止 | 已启用effect/transition/mask/keyframe missing或unsupported -> Start Export | Program稳定报错；新Export preflight阻止；无成功文件冒充 | `FXK-REQ-131`–`FXK-REQ-133` |
| `FXK-SC-030` disable与bypass对Export | missing effect先bypass再Export -> 提交disable再Export | bypass不解除阻塞；持久disable后按新Project重新检查，声明仍保留 | `FXK-REQ-045`、`FXK-REQ-050`、`FXK-REQ-133` |
| `FXK-SC-031` Media变化破坏handles | transition已合法 -> Media changed/Replace/revision变化使handle不可证明 | transition不暗删；Program阻塞范围；新Export阻止；旧缓存不使用 | `FXK-REQ-025`–`FXK-REQ-026`、`FXK-REQ-033` |
| `FXK-SC-032` frozen Export隔离 | Start Export -> 修改effect/keyframe/Undo/Save/切标签 | active job仍使用启动冻结内容并保持原标签；后续任务使用新Project | `FXK-REQ-135`–`FXK-REQ-136` |
| `FXK-SC-033` 取消失败stale原子性 | 参数拖动、keyframe move或验证中取消/失败/制造stale | Project/history/redo/dirty保持前态；迟到结果无成功通知 | `FXK-REQ-122`、`FXK-REQ-125`、`FXK-REQ-137` |
| `FXK-SC-034` Color边界 | 调整R1g校色后使用blend/effect -> 制造Color未就绪 | Effects无重复颜色参数；可靠Program/Export按Color政策共同阻塞 | `FXK-REQ-035`、`FXK-REQ-059`、`FXK-REQ-139` |
| `FXK-SC-035` Audio边界 | 视频effect/transition失败或disable，同时节目有mix/audio effect | 音频Project内容不被修改；无自动crossfade；错误归属可区分 | `FXK-REQ-032`、`FXK-REQ-051`、`FXK-REQ-138` |
| `FXK-SC-036` Titles边界 | 搜索或请求文字、图形、Caption作为effect | 无可点击假入口，不生成预渲染/隐藏媒体替代 | `FXK-REQ-036`、`FXK-REQ-049` |
| `FXK-SC-037` 未交付专业入口 | 检查wipe/push/slide、node、tracking、curve、Track/master effect、plugin | 未交付能力无可提交入口；明确当前首批范围 | `FXK-REQ-007`、`FXK-REQ-018`、`FXK-REQ-049`、`FXK-REQ-068`、`FXK-REQ-088` |
| `FXK-SC-038` AI请求未交付Effects | AI请求跟踪mask、自定义曲线、未知transition或隐藏预渲染结果 | 诚实拒绝/未执行；无候选黑盒、Project mutation或history | `FXK-REQ-140`–`FXK-REQ-141` |
| `FXK-SC-039` 未知未来transition | 用旧版本打开含未来内置transition的工程 -> Preview/Save/Export | 不猜类型、不静默删除；明确错误；无法安全保留时阻止Save；Export阻止 | `FXK-REQ-008`、`FXK-REQ-127`、`FXK-REQ-132`、`FXK-REQ-142` |
| `FXK-SC-040` 新增内置transition兼容 | 后续版本增加新内置类型并重开旧工程 | 旧类型含义、默认值、handles、保存、Undo及Program/Export结果不变 | `FXK-REQ-142`–`FXK-REQ-143` |
| `FXK-SC-041` Reset与Mask删除边界 | 检查动画参数/Transform/Clip Opacity reset；对带Mask的Blur/Sharpen依次执行Reset Effect、Reset Mask、Delete Mask、Undo和Delete Effect；另行Reset Crop，并制造取消/失败/stale | 动画reset只删对应keyframe；Reset Effect摘要说明Mask保留且其identity/type/参数不变；Reset Mask只恢复Mask参数并保留identity/type/effect；Delete Mask只删Mask；Delete Effect连同Mask原子删除并可Undo；Crop只重置自身；成功各一个事务，其余全部不变 | `FXK-REQ-041`、`FXK-REQ-043`–`FXK-REQ-046`、`FXK-REQ-069`–`FXK-REQ-070`、`FXK-REQ-122` |

## 21. 当前来源冲突与实现缺口

| 冲突 / 缺口 | R1h 产品要求 | 当前来源或实际行为 | 本文处理 |
| --- | --- | --- | --- |
| 持久Effects真相 vs Core/Project JSON | transition、Transform、Clip Opacity、stack、mask、keyframe可保存重开 | 当前Core v0.2仍未增加Transition/Effect/Keyframe；v0.1规格明确排除这些Item/API，Project JSON v0.2也没有相应模型 | 登记真实模型/格式缺口；不设计schema、类或API |
| 多层compositing vs top-visible | 唯一Clip Opacity和四种blend按Track层级形成最终画面 | 当前Core resolver只返回bottom-to-top layers并以最后层为visible；不执行alpha/blend | 登记执行语义缺口；不修改Core Contract |
| Effects Preview/Export一致 vs有限hard cut | 同一冻结工程使用同一effect/transition/keyframe语义 | 当前Export plan选择top-visible、明确不处理透明度、效果、转场或字幕；Preview同样只有有限硬切 | 登记完整闭环缺口；不修改Preview/Export Contract |
| 统一Project history vs有限Timeline history | Effects持久mutation进入每标签单一线性历史 | 当前editing只覆盖有限Clip/linked A/V结构操作，完整跨领域history尚未实现 | 继承`OPEN-054`；不选择history owner/API |
| 多标签Effects vs单活动runtime | 每标签Effects truth、selection、错误和迟到结果隔离 | 当前仍是单活动DocumentSession/runtime provider，真实多标签composition未完成 | 登记既有高层冲突；不设计对象图 |
| Color与Effects执行交接 | Color拥有解释/校色，Effects拥有通用stack/blend，Program/Export一致 | R1g明确跨域执行顺序和missing effect需后续共同Contract；当前无统一模型 | 保持owner边界；不在Product文档选择执行接口或顺序实现 |
| Audio automation与通用keyframe | Effects定义首批视频参数动画，Audio拥有Track level/pan automation | R1f要求后续共同落地通用编辑/插值交接，当前均无完整模型 | 保持各自参数语义；本任务不吞并Audio owner |
| Titles节目合成尚未开始 | Titles独立后续领域 | 当前无正式Titles/Graphics/Captions详细需求 | 无假入口，不用effect黑盒提前实现 |
| 内置扩展性 vs插件系统未设计 | 后续可增加内置transition且旧工程稳定 | 当前无transition内部边界或版本兼容Contract，插件系统也未设计 | 只锁产品扩展要求；接口与Contract继续暂停 |
| 产品需求 vs v0.12历史包络 | R1h是P1专业效果产品目标 | v0.12只覆盖有限硬切和轻量Product Shell | 历史Plan不覆盖R1h，不恢复E2b2d2c3f1 |

未发现 R1h 已锁定选择与当前 Product 真实来源之间需要暂停本任务的新增高层冲突。上表主要是产品目标与当前实现、Contract或历史阶段包络之间的已知差距；不得通过同时修改Architecture、Contract、Project JSON、Plan或代码来掩盖。

## 22. 数量、评审状态与阶段影响

- 本文包含连续唯一的 `FXK-REQ-001`–`FXK-REQ-143`，共143项详细要求。
- 本文包含连续唯一的 `FXK-SC-001`–`FXK-SC-041`，共41项产品验收场景。
- `OPEN-032`、`OPEN-033`、`OPEN-034`已按第18节具体产品行为锁定并从待决集合移入已锁定集合；没有新建临时决策候选。
- R0 Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 114 / 2 / 6`，行级OPEN仍只有`CMD-004`与`VIS-004`。
- 稳定决策仍为69项，现为已锁定61项、待决8项；`FX-001`–`FX-003`的ID、P1优先级和行级`LOCKED`状态不变。
- 当前阶段状态是：**R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。**
- 审核通过只建立Product / Requirements基线，不授权Effects Architecture或ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、渲染库/GPU/effect engine、缓存或预渲染系统、composition、插件接口或SDK、代码实现、其他专业领域任务、E2b2d2c3f1。
- E、v0.12.2与v0.12继续未完成，尚未进入v0.12.3。


## 时间线覆盖条交互增量

特效库卡片拖到视频 Clip 即添加，特效以原 Clip 上的独立覆盖条显示，
可选中、左右移动、裁剪，仅影响所属 Clip 的对应时间区间，不创建效果轨。
转场库卡片拖到两个相邻 Clip 的剪切点即走真实媒体准入；覆盖条可在仍覆盖
该剪切点的前提下移动和裁剪，不改变原 Clip 的节目位置或绑定。
一侧 Fade 保持 Clip 边缘锚定。手势一次一撤销，取消与拒绝不写入，
保存重开、Preview 与 Export 保持同一效果。领域细节由
[效果契约](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#时间线特效与转场覆盖条)拥有。

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### FXK-UC-001 可视化 Crop

- 明确选择一个 Clip 的一个 Crop entry 后进入画布裁剪模式；拖动边/角与精确数值编辑指向同一 entry，不能隐式新建或选择另一效果。
- 旋转、缩放、源显示方向、非方形像素及监视器缩放下命中与反向换算一致。仅当前 Clip-local 时间 active_at 的效果参与本帧结果；未生效的 Crop 保留在效果栈并明确提示。
- 拖动使用 PM-UC-001 草稿反馈真实裁剪画面，结束一次事务，Escape 恢复；锁轨、无有效目标、stale 或无效裁剪范围明确拒绝且零副作用。
- 验收：旋转/缩放/非方形像素、多个 Crop、active_range 半开边界，独立数值与真实像素对照；Undo/Redo、Save/Reopen、Preview/Export 一致。

### FXK-UC-002 水平镜像

- 单个视频 Clip 可显式切换水平镜像，重复切换恢复原画面；不以负 scale 绕过现 Core 范围。
- 源显示方向、Transform、Crop、Mask 与镜像顺序须在实施契约明确；构图拾取、几何和 Preview/Export 使用一致语义。
- 一个切换一个事务，锁轨/stale 拒绝；镜像可保存、撤销，并在 copy/split/trim 等结构编辑后保持可解释。
- 验收：左右不对称 fixture，源已有旋转/镜像、非方形像素与 Crop 组合的像素证据；垂直镜像不在本增量。

### FXK-UC-003 画布多对象选择与批量变换

- 画布支持 Shift 增减选择、空白框选；对象身份与 Timeline/Inspector 同步，不创建第二选择真相。
- 本增量先支持同一活动 Sequence 内可编辑视频 Clip 的共同平移、缩放、旋转，围绕可见共同边界操作；跨 Graphics/Caption 的混合选择须另行明确适用性，不伪造支持。
- 选择/框选本身零事务；一次组合手势一次原子事务、一次 Undo。锁定、不可编辑或已动画但无当前点的成员使整组拒绝，不静默跳过。
- 不自动创建关键帧、不创建持久 group、不改变轨道层级。批量变换使用 PM-UC-001 草稿；Escape、失效、切标签恢复全组。
- 验收：重叠对象命中、Shift、框选、不同缩放/旋转、锁轨混选、已动画成员、整组 Undo/Redo 与 Save/Reopen。

### FXK-UC-004 非 AI 绿幕抠像

- 提供显式色键效果：启用、背景颜色、相似度、羽化及重置/移除；背景透明后显示真实下层内容。
- 作为后续内置效果增量进入唯一 effect stack；先明确处理顺序、alpha/边缘及颜色空间政策，Preview/Export 同路。不得借 AI 分割或仅监视器遮罩实现。
- 验收：纯色背景、不应去除的前景、半透明边缘与下层色块；强度变化可撤销、保存重开一致；不支持输入明确拒绝，不静默丢效果。

### FXK-UC-005 新片段的画布适配与显式完整显示/铺满

- 视频素材新加入时间线时，按其**已准入的源显示尺寸**（display 方向、像素宽高比、项目画布像素宽高比）与当前
  Sequence 画布自动设置片段 Scale：默认等比完整显示并居中；同比例铺满，比例不同保留黑边，不裁切、不拉伸。
  该适配是片段自身的持久 Transform，属性面板显示实际 Scale，Preview 与 Export 消费同一结果。
- 自动适配只在新加入时计算一次；打开既有工程、播放、seek、窗口缩放、切换标签或修改项目画布都不得覆盖已有构图。
  自动适配与 placement 是同一个事务、一次 Undo，不先插入再补一次缩放提交。
- 提供两个显式操作：**完整显示**（等比适配画布、保留全部画面）与**铺满画布**（等比覆盖画布、裁切超出部分），
  作用于明确选中的视频片段，经既有统一 history 提交并支持 Undo/Redo。显式操作不得静默删除 Crop、效果栈或关键帧；
  对已有旋转、裁剪与 Transform 动画须在契约中明确适配基准与写入规则。
- 已有变换的复制保持原构图：Copy/Paste、Duplicate、工程恢复与 Save/Reopen 不重新适配。
- 源显示尺寸缺失或不可确认时，沿用生产准入/失败机制给出明确反馈，不得伪造尺寸或以 `scale = 1` 冒充适配成功。
- 验收：小素材放大、大素材缩小、同比例与横竖比例不同、旋转源、非方形 PAR；Fit 完整显示与 Fill 覆盖裁切；
  不同 placement 入口一致；一次事务与 Undo/Redo、Save/Reopen；复制/副本/既有工程不重算；音频与时域不受影响；
  真实 Workspace 控件值与画布构图框、真实 Preview 像素，以及真实 Export 与 Preview 的同一构图。
