# Movix v2 Color Management / Grading 详细产品需求 v0.1

## 1. 先看产品结果

第一代 Movix 先把最常见的 SDR（标准动态范围视频）/ BT.709（普通高清 SDR 视频常用的色彩标准）节目做可靠。用户导入素材后，能看见软件读到了哪些色彩信息；信息完整且受支持时可以正常使用，信息缺失时必须由用户明确确认按受支持方式解释，信息冲突、无法判断或超出第一代范围时会阻止可靠的 Program Preview（节目预览）和 Export（导出），不会按扩展名或“看起来正常”偷偷猜测。一个工程的节目统一以受控 SDR / BT.709 色彩目标工作，不因某个素材而暗中改变节目目标。Program Preview 与 Export 使用同一节目色彩意图；参考线、示波器和临时旁路等只供检查的显示不会进入成片。

首次 P1 增加单个视频 Clip 的静态基础校色：曝光、对比度、手动色温、手动色调、饱和度、重置和临时旁路；不包含 Track、Sequence master 或跨 Clip 批量校色。用户可以保存、重开、撤销和重做这些参数；重置会把参数恢复到中性值，临时旁路只用于比较校色前后，不删除参数、不造成 dirty，也不改变导出。首次 P1 同时提供亮度波形、RGB Parade（分别显示红、绿、蓝分布）和矢量示波器（显示颜色方向与饱和度），三者只测量当前 fresh Program Monitor 节目画面，排除 UI、safe areas 和错误文字等 monitor overlay；scope 结果可丢弃，不是工程内容。

例如，一段相机素材缺少色彩标记。用户会看到“需要确认”，可在 Source Monitor 持续警告下受限查看，确认按 BT.709 解释后才进入统一节目；另一段明确带冲突标记的素材也只能受限查看，可靠 Program Preview 和 Export 继续阻塞，直到媒体被修复、替换、重选或通过未来受支持的明确解决动作消除冲突。剪辑师随后用手动色温和色调修正偏黄镜头、略调曝光，并在 Program Monitor 上用三种示波器复核；保存重开后结果保持，导出启动后再修改校色只影响当前工程和下一次导出。

第一代明确不做 HDR（高动态范围视频）、广色域（比普通 BT.709 覆盖更多颜色）、LUT（预设的色彩转换或风格表）、复杂工作空间、任意逐素材处理链或高级调色。首次 P1 也不提供 LUT、曲线、色轮、节点/图层、二级校色、遮罩、跟踪、关键帧或自动化。受控 LUT、HDR、广色域、曲线、节点/图层、二级校色、跟踪及更高级专业工具统一保留到 P2；未交付前不显示虚假入口。

## 2. 文档状态、目标与边界

- 状态：**R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。**
- Media Admission同步状态：fresh unverified消费与删除Accept路线的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；它不放宽Color confirmation/unsupported政策，001A不改变Color实现状态。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md)、[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)，以及已审核的 [`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[`AI_EDITING_REQUIREMENTS_V0_1.md`](AI_EDITING_REQUIREMENTS_V0_1.md) 与 [`AUDIO_MIXING_REQUIREMENTS_V0_1.md`](AUDIO_MIXING_REQUIREMENTS_V0_1.md)。
- 当前技术事实入口：[`EXPORT_PLAN_V0_1.md`](../export/EXPORT_PLAN_V0_1.md)、[`EXPORT_BACKEND_V0_1.md`](../export/EXPORT_BACKEND_V0_1.md)、[`MEDIA_PROBE_IMPORT_V0_1.md`](../media/MEDIA_PROBE_IMPORT_V0_1.md) 与 [`PROJECT_JSON_V0_2.md`](../formats/PROJECT_JSON_V0_2.md)。
- 目标：定义 `COL-001` 第一代基础色彩管理、`COL-002` 首次 P1 基础校色与 scopes，以及 `COL-003` P2 高级调色方向的用户可观察行为，并完整收敛 `OPEN-037`。
- 非目标：不选择色彩转换库、GPU API、渲染后端、算法、像素格式、shader、缓存、线程、owner、字段、schema、DTO、Protocol、enum、Widget 或 composition；不修改 Architecture、ADR、Contract、Plan、Project JSON、代码或测试，不授权实现。
- 编号说明：本文使用 `COLR-REQ-###` 标识 R1g 内部详细要求，使用 `COLR-SC-###` 标识产品验收场景。它们不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement、优先级或行级状态。

本文的“第一代”对应 P0 基础色彩管理，“首次 P1”对应已锁定的静态基础校色与三种示波器（scopes），“P2”对应 LUT、HDR、广色域和高级调色。本任务只决定用户需要什么，不决定内部如何实现；当前 `OutputColorContract` 和有限 BT.709 backend 只用于说明现状与缺口，不能替代本产品要求。

## 3. 简短术语表

| 术语 | 白话解释 |
| --- | --- |
| SDR | 目前最常见的标准动态范围视频；第一代 Movix 的节目范围。 |
| HDR | 能表达更高亮度范围的视频；第一代和首次 P1 不支持，进入 P2。 |
| BT.709 | 普通高清 SDR 视频常用的色彩标准；第一代统一节目色彩目标。 |
| working / program color intent | 工作/节目色彩意图：工程希望如何解释输入、形成节目画面并交付的持久目标；本文不借此选择内部工作色彩空间（内部计算采用什么颜色范围和亮度规则）。 |
| white balance | 白平衡：修正画面不应有的冷暖和偏色；首次 P1 只提供手动色温和手动色调。 |
| waveform | 亮度波形：按画面位置显示亮度分布，帮助判断过暗、过亮和层次。 |
| RGB Parade | 把红、绿、蓝三个通道并排显示，帮助判断色偏和平衡。 |
| vectorscope | 矢量示波器：显示颜色方向和饱和度，帮助判断偏色与颜色强度。 |
| scopes | 示波器类专业测量工具的统称；本文首次 P1 只包含上述三种。 |
| LUT | 预设的色彩转换或风格表；第一代和首次 P1 均不提供，受控工作流进入 P2。 |
| bypass | 旁路：临时绕过基础校色以比较前后画面；参数仍保留，旁路不进入 Project 或 Export。 |
| metadata | 媒体文件报告的描述信息；它是 observation（一次观察），不等于用户已接受的节目解释。 |
| stale | 陈旧：结果所依据的工程、媒体 revision、Stream、观察或请求已经变化，不能继续应用或显示为当前结果。 |

## 4. 产品目标、非目标与关键不变量

### 4.1 第一代与首次 P1 目标

第一代应让用户能够：

1. 看见当前视频 Stream 的原始色彩 metadata 是完整、缺失、冲突、未知还是超出支持范围；
2. 对缺失信息做明确、可追踪、可撤销且绑定准确媒体 revision 的解释确认；
3. 在冲突、未知、changed、offline或不支持状态下获得准确阻塞与恢复入口，并让fresh unverified在不单独阻塞时仍持续可见；
4. 让不同受支持素材进入同一受控 SDR / BT.709 节目目标；
5. 相信 Program Preview 与 Export 使用同一节目色彩意图，并能识别哪些显示只是监看辅助；
6. 保存、重开并重复使用已经确认的输入解释和节目色彩意图；
7. 在多标签、媒体变化和异步结果迟到时保持确认、节目结果与错误隔离。

首次 P1 进一步让用户能够对单个视频 Clip 做静态曝光、对比度、手动色温、手动色调和饱和度调整，通过 reset 和 bypass 比较与恢复，并用 waveform、RGB Parade 与 vectorscope 测量当前 fresh Program Monitor 节目画面。

### 4.2 明确不做

- 第一代和首次 P1 不支持 HDR、广色域或任意逐素材颜色处理目标，不承诺 HDR Monitor、硬件 I/O 或 tone mapping（把 HDR 亮度映射到另一显示范围）。
- 第一代和首次 P1 不提供任何用户可选、导入、管理、显示或创意 LUT 工作流。
- 首次 P1 基础校色不包含基于画面取样的白平衡辅助、曲线、色轮、节点/图层、二级校色、遮罩、跟踪、关键帧、自动化、Track/Sequence master 调色或跨 Clip 批量匹配；基于画面取样的白平衡辅助只登记为版本未定的后续增量。
- 本文不决定 Effects 与 Color 的执行顺序、通用效果栈、参数动画、插值或关键帧 owner。
- 本文不决定 scopes 的算法、刷新率、采样精度、GPU/CPU 路径或缓存格式。
- 本文不为未交付能力创建 disabled 控件、隐藏入口、黑盒预渲染或 AI 伪能力。

### 4.3 不得破坏的不变量

- Core Project 仍是每个工程标签的工程真相；Color UI、renderer、display、scope、cache 和 Export job 都不是第二份工程真相。
- Media 拥有原始 metadata、Asset/Stream identity、binding、expected baseline、媒体 revision 及 offline/changed/unverified observation；Color 只消费这些事实并定义色彩解释。
- 同一冻结 Project、媒体 revision、输入解释、节目色彩意图与校色设置必须产生可重复、可追踪的节目色彩结果。
- Program Preview 与 Export 使用同一节目色彩意图；不同显示设备不要求像素观感绝对相同，但差异必须来自可解释的设备或监看条件。
- monitor-only 辅助、bypass 与 scopes 不修改 Project、history、dirty 或 Export。
- 缺失信息确认必须绑定准确标签、Asset、Stream、媒体 revision 和 observation；任一关键事实变化后旧确认 stale。
- 冲突不得因扩展名、分辨率、“看起来正常”、第一条 Stream、旧缓存或 backend 默认值而消失。
- 每次持久 Color mutation 完整成功后才进入 `OPEN-054` 的每标签单一线性 Project 历史并造成 dirty；失败、取消或 stale 全部不变。
- reset 是持久参数恢复；bypass 是临时监看比较，两者不得混淆。
- scopes 是派生观察，可丢弃重建；scope 失败、取消或 stale 不得改变节目、校色参数或导出。
- 多标签不得共享输入确认、节目色彩意图、校色参数、scope 结果、错误或迟到异步结果。
- 未交付 HDR、LUT 或高级调色时必须拒绝或不显示入口；AI 不能越过真实交付范围。

## 5. 真相分类、持久性与状态模型

### 5.1 概念与真相分类

| 概念 | 权威与用户可相信的含义 | 进入 Project | history / dirty | 生命周期 |
| --- | --- | --- | --- | --- |
| 原始色彩 metadata observation | Media 对某一 Asset/Stream/media revision 的只读报告 | 否 | 否 | 可重做；新 revision 后旧 observation stale |
| Color input interpretation | Color 对该 Stream 如何进入节目目标的持久解释，包括用户对缺失信息的明确确认 | 是 | 新增、改变、撤销均进入统一历史并影响 dirty | 保存重开恢复；绑定原 observation 与 revision |
| program color intent | 当前 Sequence/节目的统一 SDR / BT.709 持久目标 | 是 | 改变是持久事务；第一代不允许按素材暗改 | 保存重开恢复；具体数据归属留给 Architecture/Contract |
| P1 Clip 基础校色参数 | 单个视频 Clip 的曝光、对比度、白平衡和饱和度意图 | 是 | 成功提交、reset、Undo/Redo进入统一历史并影响 dirty | 随 Clip 与 Project 恢复 |
| monitor-only 辅助与 bypass | 只改变用户当前如何检查画面 | 否 | 否 | 每标签会话状态；关闭/重建可清除 |
| waveform / RGB Parade / vectorscope 结果 | 对当前 fresh Program Monitor 节目画面的派生测量 | 否 | 否 | 可丢弃重建；节目画面或 revision 变化后 stale |
| Export 冻结色彩输入 | job 启动时冻结的 Project、媒体 revision、输入解释、节目意图和校色设置 | 不回写 Project | 后续编辑不改变该 job | 只属于发起标签与 job |
| 显示器、窗口、DPI 与设备条件 | 外部/运行时监看环境 | 否 | 否 | 不作为 Project 恢复或 Export 输入 |

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-001` | Media observation、Color input interpretation、program color intent、Clip 校色、monitor-only 辅助、scope 结果和 Export 冻结输入必须是可区分概念，任何产品文案不得用一个模糊“Color Profile”吞并。 |
| `COLR-REQ-002` | Color 只能消费当前标签已确认的 Asset/Stream identity、binding 和 fresh media observation，不重新 probe 后自行选择 Stream。 |
| `COLR-REQ-003` | 原始 metadata observation 不因被查看、刷新或变化而直接造成 dirty；只有用户接受或修改的持久 Color 意图改变 Project 时才造成 dirty。 |
| `COLR-REQ-004` | input interpretation 与 program color intent 必须可保存、重开和审计；它们不能只存在于 UI、renderer、Export preset 或日志。 |
| `COLR-REQ-005` | P1 Clip 校色参数属于持久节目语义；控件缓存、拖动预览值或 scope 数值不能在 Project 不一致时反向覆盖它。 |
| `COLR-REQ-006` | monitor-only 辅助、bypass 和 scope 结果不得被 Save、recovery、Program truth 或 Export 当作持久节目内容。 |
| `COLR-REQ-007` | Export 冻结输入不得回写 Project、改变 history 或使当前工程 clean/dirty；job 只消费启动时的持久色彩意图。 |
| `COLR-REQ-008` | 显示设备差异不能被写成逐设备 Project 校色，也不能用当前窗口观感替代 program color intent。 |
| `COLR-REQ-009` | Color 状态必须带有明确影响范围：素材输入、当前 Clip、当前 Sequence、Monitor 观察或 Export job，不得只显示无对象的“颜色错误”。 |
| `COLR-REQ-010` | 当前固定 `OutputColorContract`、backend source policy 和 receipt assumption 都只是有限实现事实；除已由本产品决定明确锁定的 SDR / BT.709 节目方向外，不得把其他字段、像素包络或假设政策提升为完整产品规则。 |

### 5.2 正交状态模型

下表是用户可观察的产品状态，不预选内部 enum 或 owner：

| 维度 | 状态 | 用户可相信的含义 |
| --- | --- | --- |
| metadata observation | not observed / complete supported / missing / conflicting / unknown / unsupported | 尚无 fresh 报告、完整受支持、字段缺失、字段互相冲突、无法可靠识别，或超出 SDR / BT.709 第一代包络 |
| input interpretation | not ready / derived supported / confirmation required / confirmed / conflict blocked / unsupported blocked / stale | 当前能否形成受支持解释，以及是否依赖用户确认、是否被冲突/范围阻塞或已经陈旧 |
| program readiness | ready / blocked by media / blocked by color / stale | Program Preview 与新 Export 能否可靠消费当前节目，不把一类阻塞伪装为另一类 |
| P1 grading | neutral / adjusted | 当前 Clip 是否为中性参数或已有持久基础校色；bypass 不改变此状态 |
| scope | idle / updating / ready / held / error / stale | 当前没有请求、正在更新、已有 fresh 结果、明确保持最近稳定读数、局部失败或结果已陈旧 |

一个素材可以同时是 `online + match + metadata missing + confirmation required`；也可以是 `online + changed + old confirmation stale`。产品必须显示影响当前动作的正交事实，不得压成一个“Unsupported Color”。

## 6. 输入媒体色彩信息与用户确认

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-011` | Media 向 Color 提供原始字段、缺失/冲突/unknown 状态、Asset/Stream identity、binding、媒体 revision 和 observation freshness；Color 不修改这份原始报告。 |
| `COLR-REQ-012` | 完整且明确落在第一代 SDR / BT.709 支持范围的 fresh metadata 可以形成 `derived supported` 输入解释；用户能查看原始报告和节目解释的区别。 |
| `COLR-REQ-013` | 完整 metadata 的解释也必须绑定准确 Stream 与 media revision；后续媒体变化不能继续沿用旧解释。 |
| `COLR-REQ-014` | metadata 缺失时必须显示缺失了什么、会影响什么，以及“确认按当前受支持 SDR / BT.709 解释”“取消/返回”“修复或替换媒体”等明确动作。 |
| `COLR-REQ-015` | 用户未确认缺失信息前，Source Monitor可以在持续、明确警告下受限查看以识别素材和解决问题，但不得显示为颜色可靠；受影响内容不得进入可靠Program Preview或新Export。 |
| `COLR-REQ-016` | 用户确认不是一个通用“继续”按钮；提交前必须显示标签、Asset、Stream、媒体 revision、fresh observation 摘要和将采用的受支持解释。 |
| `COLR-REQ-017` | 缺失信息确认成功后形成一个原子、命名、可撤销的 Project mutation并造成 dirty；取消、失败或 stale 时 input interpretation、history 与 dirty 全部不变。 |
| `COLR-REQ-018` | 确认只解决明确列出的缺失字段，不得覆盖同一 observation 中的冲突、unknown、unsupported、binding mismatch 或媒体 revision 问题。 |
| `COLR-REQ-019` | 确认不得按文件扩展名、分辨率、摄像机品牌、第一条 Stream、窗口观感或现有 backend 假设自动代替用户动作。 |
| `COLR-REQ-020` | metadata conflicting 时必须同时显示冲突来源/字段和受影响动作；第一代普通 Program Preview 与 Export 在冲突解决前阻塞，不提供“仍标为可靠地强制导出”。 |
| `COLR-REQ-021` | 冲突只能通过恢复原媒体、严格 Relink/Replace/Stream 重选，或未来独立交付且能明确消除冲突的受控动作解决；重新检查、关闭警告或“看起来正常”不能解决。 |
| `COLR-REQ-022` | metadata unknown 表示没有足够的 fresh 可解释证据，不自动等同于 missing；只有 fresh observation 明确得到可确认的缺失状态后，才可进入缺失信息确认流程。 |
| `COLR-REQ-023` | HDR、广色域或其他超出第一代包络的明确 metadata 必须显示 `unsupported blocked`；用户不能通过“按 BT.709 确认”把已知不支持内容伪装成普通缺失。 |
| `COLR-REQ-024` | 多个视频 Stream 各自拥有独立 raw observation 与 input interpretation；确认一个 Stream 不确认同 Asset 的其他 Stream。 |
| `COLR-REQ-025` | Import 中可把 fresh、完整受支持解释与用户明确确认的解释作为同一 Import/Project事务的一部分提交，但提交前必须可见；不能在 Import 成功后后台偷偷补写 Project。 |

## 7. 统一节目色彩目标、Preview 与 Export

### 7.1 第一代节目色彩意图

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-026` | 第一代每个当前节目采用一个统一、受控的 SDR / BT.709 program color intent；它不是按每个素材、Monitor 或 Export preset 临时选择。 |
| `COLR-REQ-027` | 用户能在节目设置或等价产品位置看见当前色彩目标；第一代不显示 HDR、广色域或任意工作空间候选。 |
| `COLR-REQ-028` | 不同受支持素材通过各自明确 input interpretation 进入同一节目目标；素材加入 Timeline 不得暗中改变节目目标。 |
| `COLR-REQ-029` | program color intent 与 Sequence/节目语义一起保存重开；本文不决定它放在 Core、Project JSON 或哪个 owner。 |
| `COLR-REQ-030` | 第一代不允许逐 Clip 选择另一 program target；P1 校色只改变该 Clip 在统一节目目标内的画面，不改变节目目标本身。 |
| `COLR-REQ-031` | program color intent 未配置、缺失、stale 或不受支持时，Program Preview 和新 Export 都必须在消费前明确阻塞，不得各自选择默认值。 |
| `COLR-REQ-032` | program color intent 的任何持久改变必须是原子 Project mutation、进入统一历史并影响 dirty；第一代固定目标不意味着 UI 或 backend 可以绕过持久节目真相。 |

### 7.2 Program Preview 与监看辅助

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-033` | Program Preview只在input interpretation就绪且相关媒体fresh、受支持时，显示当前标签、当前Sequence、媒体revision、program color intent和已交付Clip校色共同形成的可靠节目结果。 |
| `COLR-REQ-034` | Source Monitor显示当前明确Asset/Stream的源观察；颜色解释未就绪、conflicting、unknown、unsupported或stale时仍可在持续、明确警告下受限查看，但不能标为颜色可靠，也不能冒充Program Preview。 |
| `COLR-REQ-035` | 颜色解释未就绪、conflicting、unknown、unsupported或stale时，可靠Program Preview必须阻止；Source受限查看不得使用旧frame、旧cache、默认BT.709、扩展名、分辨率或“看起来正常”消除阻塞。 |
| `COLR-REQ-036` | Monitor zoom、safe areas、channel inspection、pixel inspection、scope overlay、错误 overlay 与 Color bypass 都是观察辅助，不改变 program color intent。 |
| `COLR-REQ-037` | monitor-only 辅助启用时必须持续标识；用户不能把临时观察画面误认成最终输出状态。 |
| `COLR-REQ-038` | monitor-only 辅助开关不改变 Project、history、dirty、playhead、媒体确认或当前 Export job。 |
| `COLR-REQ-039` | Program Preview无法执行当前fresh色彩意图时阻止可靠节目预览，显示影响范围与恢复动作；不回滚已成功Project mutation，也不继续旧frame、旧cache或默认解释冒充当前节目。 |

### 7.3 Export 冻结与可重复结果

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-040` | Export 启动时冻结发起标签、Project/Sequence版本、媒体 revision、Stream、input interpretation、program color intent、P1 校色参数和交付请求。 |
| `COLR-REQ-041` | Export 不读取 Monitor 窗口、显示器状态、safe areas、scope、channel inspection、zoom、bypass 或其他会话辅助。 |
| `COLR-REQ-042` | Export 启动后修改解释、校色、Undo/Redo、Save 或切换标签，只影响当前 Project 与后续任务，不改变正在运行的冻结 job。 |
| `COLR-REQ-043` | 同一冻结 Project、媒体 revision 与色彩设置重复 Export 时，节目色彩意图和处理来源可追踪；文件编码差异不能掩盖输入解释或节目设置变化。 |
| `COLR-REQ-044` | Export preflight 必须区分媒体不可用、input interpretation 未就绪、metadata conflict、program intent 不可执行与交付 profile不支持，不能统一写成“编码失败”。 |
| `COLR-REQ-045` | 任一受影响素材仍为confirmation required、conflict blocked、unknown、unsupported、changed、offline或binding/decode failure时，普通Export不得开始并冒充可靠结果。仅baseline为空的fresh unverified不单独阻塞，且不得替代Color确认。 |
| `COLR-REQ-046` | Program Preview 与 Export 对同一冻结色彩意图必须语义一致；设备亮度、窗口环境、实时性能或编码压缩可以不同，但必须可解释且不能来自两套节目规则。 |
| `COLR-REQ-047` | Preview 能显示而 Export 不能执行，或反之，必须作为不支持/失败明确阻塞；不得任一端静默 bypass 色彩解释或校色。 |
| `COLR-REQ-048` | Export 成功/失败报告应能追踪所用 program color intent、受支持的 input interpretation 与任何明确用户确认，但本文件不决定 receipt 字段或格式。 |
| `COLR-REQ-049` | 仅有当前 `OutputColorContract` 或 backend receipt 记录不等于用户已经完成输入确认、Program Preview 一致性或完整产品色彩管理。 |

## 8. Save、History、Dirty、结构编辑与多标签生命周期

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-050` | 成功输入确认、program intent修改、P1 校色提交和 reset 分别按一次用户动作形成一个可理解、可定位的统一 Project history 事务。 |
| `COLR-REQ-051` | Save 不是 Color 编辑且不截断 history；保存只推进完整 Project clean baseline，Undo/Redo 回到该内容时 clean，离开时 dirty。 |
| `COLR-REQ-052` | 保存重开恢复 input interpretation、program color intent 与 P1 Clip 校色；history、scope、bypass、Monitor布局和 active Export不伪装为 Project 内容。 |
| `COLR-REQ-053` | Color apply/undo/redo 若发现标签、Project、Clip、Stream、媒体 revision、observation 或目标集合 stale，Project、history cursor/branch、dirty、selection 和 Program结果全部保持操作前。 |
| `COLR-REQ-054` | 未提交控件拖动、确认对话草稿、bypass和scope观察不产生history或dirty；成功提交后才成为持久Color mutation。 |
| `COLR-REQ-055` | 一次多字段基础校色提交可以是一个用户事务；产品必须在提交前或历史摘要中说明实际改变的 Clip 与参数，不按每个字段制造多个隐藏历史步骤。 |
| `COLR-REQ-056` | P1 校色为 Clip-owned 静态意图：move 与 trim 保留，delete 删除，Undo/Redo完整恢复；跨 Track 移动不复制或重置参数。 |
| `COLR-REQ-057` | split 后左右 Clip 继承切点前同一组静态基础校色参数，并可在之后独立调整；一次 split 仍由 Timeline 形成一个结构历史事务。 |
| `COLR-REQ-058` | merge、copy/paste/duplicate、nested Sequence、speed/time remapping、effect ordering 与关键帧下的 Color 继承不由首次 P1 暗中决定；未交付时无入口或明确拒绝。 |
| `COLR-REQ-059` | Media Replace、Stream 重选或 revision变化后，所有受影响 input interpretation、frame、scope 和 Color 派生结果重新校验；不兼容时持久 Color mutation不得被旧结果覆盖。 |
| `COLR-REQ-060` | 每个工程标签拥有独立 input interpretation、program color intent、Clip校色、Color selection、bypass、scope、错误和任务归属。 |
| `COLR-REQ-061` | 切换标签只改变前台投影；旧标签的持久 Color 内容不变，旧 scope/frame/error不得进入新标签。 |
| `COLR-REQ-062` | 迟到Color确认、scope、frame、validation或Export结果若不能证明属于同一标签、Project/媒体revision和请求语义，必须丢弃且不dirty。 |
| `COLR-REQ-063` | 关闭标签不增加 Color 专属确认；仍服从既有 dirty、Preview、Export 与关闭流程。真实关闭后无 Color UI、scope、任务或迟到结果复活。 |
| `COLR-REQ-064` | active Export 的 Color 状态只属于发起标签与 job；切换标签不取消任务，也不把 job 的冻结意图显示成当前标签 program intent。 |
| `COLR-REQ-065` | 第一代禁止跨标签复制 input interpretation、Color参数、scope结果或隐藏“匹配”操作；未来跨工程工作流必须独立决定 identity 与媒体依赖。 |

## 9. 首次 P1 静态基础校色

### 9.1 共同行为

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-066` | 首次 P1 基础校色目标是当前标签、当前 Sequence 中明确选中的一个视频 Clip；audio-only、gap、Source Stream、Track或Sequence master不显示可提交的基础校色控件。 |
| `COLR-REQ-067` | Clip必须已具备fresh、受支持的input interpretation；confirmation required、conflict、unknown、unsupported、changed、offline、binding mismatch或decode failure时明确阻塞需要画面证据的提交。fresh unverified继续显示但不单独阻塞。 |
| `COLR-REQ-068` | 四类参数默认均为可识别的中性状态；用户能看见当前值、是否调整及回到中性的动作，不以滑杆位置猜测。 |
| `COLR-REQ-069` | 曝光用于整体亮暗修正；产品必须给出可重复、可撤销的明确值和中性点，但不在本需求中锁定单位、数值范围或算法。 |
| `COLR-REQ-070` | 对比度用于调整明暗差异；中性值不改变节目结果，极端值的合法范围和图像算法留给后续 Contract/实现验证。 |
| `COLR-REQ-071` | 白平衡只提供当前Clip的手动色温和手动色调；两个值、默认值和是否调整必须可见、可重复、可撤销。 |
| `COLR-REQ-072` | 首次P1白平衡只有手动色温和手动色调两个用户参数；不得通过画面交互生成隐藏白平衡参数，也不得显示未交付入口。 |
| `COLR-REQ-073` | 饱和度用于调整整体颜色强度；中性值不改变节目，不能暗中变成选择性颜色、肤色保护或二级校色。 |
| `COLR-REQ-074` | 参数调整在 Program Preview、保存重开和后续 Export 中使用同一持久语义；任一端无法执行时明确阻塞，不能近似另一套结果。 |
| `COLR-REQ-075` | 拖动或输入期间可以提供未提交 audition，但取消必须完整回到 Project值；一次明确提交只产生一个 history事务。 |
| `COLR-REQ-076` | 首次P1不加入Track/Sequence master校色、多选批量调整、跨Clip匹配、复制/粘贴属性、自动校色或AI Color；未交付时无假入口。 |

### 9.2 Reset 与 bypass

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-077` | reset 把当前 Clip 的四类基础校色参数恢复到明确中性值，是一个持久、原子、可撤销的 Project mutation并影响 dirty。 |
| `COLR-REQ-078` | Clip 已为中性时 reset 不制造空 history事务或错误 dirty；若只部分参数调整，reset仍显示将恢复的实际字段。 |
| `COLR-REQ-079` | reset 不改变 input interpretation、program color intent、Clip identity、placement、source range、其他效果或媒体状态。 |
| `COLR-REQ-080` | bypass 只临时比较当前 Monitor 的基础校色前后画面，保留全部参数，不修改 Project、history、dirty或Export。 |
| `COLR-REQ-081` | bypass 开启时持续显示“校色旁路/仅监看”状态；切换标签、对象或Monitor时不能把另一个上下文的旁路状态误投影。 |
| `COLR-REQ-082` | bypass 与 reset、禁用未来通用效果、Undo和删除参数是四种不同动作；产品名称、结果和恢复方式不得混淆。 |

## 10. 首次 P1 三种 scopes

### 10.1 输入对象与测量边界

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-083` | 首次P1提供waveform、RGB Parade与vectorscope，三者只测量当前fresh Program Monitor节目画面，并持续显示当前Program对象、节目时间和fresh状态。 |
| `COLR-REQ-084` | Program scope 正常测量当前 fresh Program画面在program color intent与P1校色后的结果，位置在monitor-only overlay之前；它不测量safe areas、错误文字或UI。 |
| `COLR-REQ-085` | 首次P1的scope测量目标固定为Program Monitor，不提供测量目标切换；其他测量对象不构成首次P1完成条件。 |
| `COLR-REQ-086` | bypass开启时scope跟随当前明确旁路比较画面，并持续标识“Bypass view”；关闭bypass后恢复测量fresh节目结果，Export始终不受影响。 |
| `COLR-REQ-087` | waveform 必须让用户区分亮度分布、正常黑画面/gap与无fresh输入错误；它不自动修改曝光或对比度。 |
| `COLR-REQ-088` | RGB Parade 分别显示红、绿、蓝分布并与当前画面对应；它不自动修改白平衡或创造隐藏channel mapping。 |
| `COLR-REQ-089` | vectorscope 显示颜色方向与饱和度并与当前画面对应；它不自动保护肤色、选择颜色或提交校色。 |
| `COLR-REQ-090` | 三种scope使用同一明确Program frame/time/Sequence/Project与媒体revision语义；切换类型不允许分别读取不同陈旧画面却显示为同一时刻。 |

### 10.2 更新、状态与失败

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-091` | paused/seek完成时scope更新到当前fresh稳定画面；播放时提供可理解的持续更新或明确降级为held，不能让旧读数冒充实时。 |
| `COLR-REQ-092` | 具体刷新率、分辨率、采样和性能预算由 Performance/实现后续量化；超出能力时必须显示降级而不是冻结界面或无限排队。 |
| `COLR-REQ-093` | gap或规范黑节目帧产生可解释的黑画面测量；offline、decode failure、stale与“无scope输入”显示不同状态。 |
| `COLR-REQ-094` | input interpretation、program intent、Clip校色、playhead、当前Program对象、媒体revision或bypass变化后，旧scope结果立即失去current资格。 |
| `COLR-REQ-095` | scope任务、结果、布局和错误是每标签可重建观察，不进入Project、history、dirty、Save、recovery或Export。 |
| `COLR-REQ-096` | scope失败只影响对应测量观察，说明对象、时间和恢复动作；不得回滚Color参数、停止正常结构编辑或让Export读取旧结果。 |
| `COLR-REQ-097` | scope取消、Panel隐藏、标签切换或关闭可以停止/放弃可重建工作；迟到结果不得改投当前标签或复活Panel。 |
| `COLR-REQ-098` | 未交付的高级scope模式、参考图比较、质量阈值或自动报警不显示假入口；首次 P1 的三种scope不能被宣传为完整专业QC系统。 |

## 11. Media 状态、错误与 stale 行为

| 状态 / 错误 | Color 可观察结果 | Program / Export | 恢复后行为 |
| --- | --- | --- | --- |
| offline | 保留持久解释与校色摘要，但无fresh画面/scope | 受影响内容阻塞，不用旧cache冒充 | 严格Relink后按原baseline与新observation复核 |
| changed | 旧确认和派生结果stale，持久参数不静默删除 | 未Replace/恢复原媒体前阻塞 | 成功处理后重新验证解释，旧frame/scope丢弃 |
| unverified | 没有expected baseline，不能声称当前字节与历史预期match；Color确认不建立Media baseline | fresh完整observation及Color/consumer政策满足时允许Program/Export并持续标识 | 正式Import建立baseline；显式Replace替换baseline；不存在独立Accept事务 |
| binding mismatch | 无法证明目标物理Stream | 阻塞且不选其他Stream | 严格重选全部原子成功后重新解释 |
| decode failure | 媒体/解释可存在，但当前画面无法取得 | 受影响Preview/scope/Export失败，不以黑场替代 | fresh decode成功只重建观察，不dirty |
| metadata missing | fresh observation可确认缺失字段 | 确认前阻塞 | 明确确认成功后使用绑定解释 |
| metadata conflict | 同一观察存在互斥信息 | 冲突解决前阻塞普通可靠输出 | 修复/替换/重选或未来受控解决后重评 |
| metadata unknown | 无足够证据归入missing或supported | 阻塞，不开放missing确认捷径 | fresh observation明确分类后进入对应流程 |
| unsupported HDR / 广色域 | 明确超出第一代范围 | 阻塞，不伪装BT.709 | 等待P2受支持工作流或使用外部已转换素材 |
| stale result | 标签、对象、revision、frame或请求已变化 | 不提交、不显示为current、不改变job | 基于当前fresh状态重新请求 |

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-099` | Color 错误必须至少区分 Media可用性、revision/binding、metadata missing/conflict/unknown/unsupported、input interpretation、program intent、grading apply、scope、Preview runtime与Export preflight。 |
| `COLR-REQ-100` | 每个错误说明所属标签、Asset/Stream/Clip/Sequence或job、Project是否变化、哪些动作被阻塞以及实际恢复入口。 |
| `COLR-REQ-101` | Retry observation、确认缺失信息、解决冲突、Import、Relink、Replace、Stream重选、Undo Color、Retry Preview和重新Export是不同动作，不用一个Retry混淆；不存在Accept Current Media动作。 |
| `COLR-REQ-102` | offline/changed/unverified/binding/decode状态由Media提供；Color不得通过确认BT.709、bypass、reset、scope或导出设置清除这些状态。 |
| `COLR-REQ-103` | 媒体revision或observation改变后，旧input confirmation不能仅凭相同Asset/Stream ID继续有效；必须证明绑定语义和观察仍等价。 |
| `COLR-REQ-104` | 严格Relink后若媒体revision与相关色彩observation等价，既有持久解释可以保留；不能证明时进入stale/重新确认，而不是静默沿用。 |
| `COLR-REQ-105` | Replace或Stream重选不得事后由Color修补不兼容结果；Media事务只有在所有受影响持久引用和下游Color语义合法时整体成功。 |
| `COLR-REQ-106` | changed/unverified状态下仍可查看既有持久Color参数和结构，但任何观察都不能被解释为接受新媒体或可靠节目结果。 |
| `COLR-REQ-107` | decode failure或scope failure不删除持久Color意图、不造成dirty，也不把黑场、上一帧或零scope冒充成功结果。 |
| `COLR-REQ-108` | 结果stale时默认拒绝应用；仍相关时提供基于当前媒体/Project重新观察或重新打开scope，禁止映射到相似对象。 |
| `COLR-REQ-109` | Color后台工作必须有界且不冻结窗口；具体并发、缓存与响应数值留给Performance，不得以未定义资源政策缩小产品正确性。 |
| `COLR-REQ-110` | 未交付状态或不支持组合不显示永久disabled入口；产品说明不得把“backend能处理某个fixture”写成用户已获得完整Color支持。 |

## 12. P2、Effects / Keyframes 与 AI 边界

| 详细要求 | 产品行为 |
| --- | --- |
| `COLR-REQ-111` | 第一代和首次 P1 都不提供LUT导入、选择、管理、input/display/creative LUT入口；内部实现即使使用等价数学方法，也不构成用户LUT产品能力。 |
| `COLR-REQ-112` | P2纳入受控LUT工作流，但LUT文件格式、用途分类、顺序、缺失资源、可移植性和交付行为必须在P2详细需求/Contract中明确后才可显示。 |
| `COLR-REQ-113` | HDR与广色域进入P2；tone mapping、HDR Monitor、显示校准、外接硬件、元数据和SDR/HDR多版本交付均不得由R1g提前设计。 |
| `COLR-REQ-114` | 曲线、色轮、节点/图层、二级校色、遮罩和跟踪进入P2，必须保持可审计、可撤销、可保存且Preview/Export一致，不能退化为UI私有或预渲染黑盒。 |
| `COLR-REQ-115` | 基于画面取样的白平衡辅助、非Program测量对象、更高级scopes、参考帧、自动QC和颜色匹配可在后续独立评审；本决定不预选具体版本，也不改变首次P1的手动白平衡与Program-only三种scopes完成目标。 |
| `COLR-REQ-116` | 首次P1校色为静态Clip参数；关键帧、插值、automation与参数时间映射仍由Effects/Keyframes与Timeline共同决定，R1g不预选owner或模型。 |
| `COLR-REQ-117` | Effects/Compositing拥有通用效果栈、层级与合成；Color拥有色彩解释和调色产品语义。执行顺序、missing effect与跨域bypass必须在后续共同Contract前保持未实现。 |
| `COLR-REQ-118` | AI只能使用已经形成产品需求、Architecture/Contract且真实交付的Color能力；模型、Prompt或provider声称支持不能开放HDR、LUT或高级调色。 |
| `COLR-REQ-119` | 首次P1手动基础校色交付本身不自动授权AI Color action；未来AI调整必须显示scope、原值/新值、依据、依赖、stale和一次Accept历史边界。 |
| `COLR-REQ-120` | AI不得通过自动解释missing/conflict、生成隐藏LUT、预渲染镜头或写入UI私有状态来模拟未交付Color能力；不支持时明确说明未执行。 |

## 13. 跨领域产品责任矩阵

| 领域 | 向 Color 提供 | Color 直接拥有 | Color 不得越权 |
| --- | --- | --- | --- |
| Workspace / Project | 当前标签、Project、save baseline、统一历史、dirty、关闭/Exit结果 | Color内容的每标签隔离、持久mutation与任务归属 | 选择多标签对象图、保存owner、Project JSON字段或关闭顺序 |
| Media | 原始色彩metadata、Asset/Stream identity、binding、expected baseline、revision、offline/changed/unverified/decode状态 | input interpretation、缺失确认、冲突/unsupported消费政策 | 修改原始observation、接受媒体、Relink/Replace/重选或fallback Stream |
| Timeline / Editing | Clip identity、source mapping、时间范围、Sequence顺序、结构编辑与统一历史顺序 | 静态Clip校色的持久语义及结构编辑后的保留/失效要求 | 拥有Clip、placement、split/trim算法或未来参数时间映射 |
| Preview / Monitoring | Source/Program对象、position、transport、fresh frame、可观察Monitor状态 | 可显示色彩结果、bypass与scope语义 | 建立第二份颜色真相、把overlay导出或自行猜input/program intent |
| Export / Delivery | 冻结Project/Sequence/media revision、任务/报告/发布流程 | 要求消费冻结input interpretation、program intent与校色语义 | 选择codec/provider、修改现有OutputColorContract、交付preset或receipt schema |
| Effects / Keyframes | 通用效果栈、参数动画、插值、合成与资源失败语义 | Color参数、基础校色和P2调色产品含义 | 吞并通用effect owner、提前选择执行顺序或静态参数关键帧化 |
| AI Editing | scope/baseline/candidate/Accept/stale/数据授权与统一历史交接 | 定义哪些已交付Color动作可被请求及其领域合法性 | 用AI绕过未交付能力、自动接受媒体或修改冲突事实 |
| Audio | Program mix与监听/Export音频边界 | 无；仅在同一节目/标签/Export生命周期协作 | 用Color错误改变声音或把audio meter混成scope |
| Performance / Proxy / Cache | 建议规模、响应目标、资源预算、proxy/cache失效政策 | 登记Color提交、Preview更新、scope和长任务待测场景 | 选择刷新率、GPU、线程、缓存格式或数值门槛 |

后续 Performance 详细需求至少应量化：建议分辨率/帧率/Clip规模下从Color提交到fresh Program结果的响应、三种scope首次反馈和播放更新、快速seek/切换scope/切标签后的stale清除、长时间播放稳定性、后台Export与scope竞争资源，以及超限时的可见降级。R1g不写设备基线、毫秒阈值、线程数或内存预算。

## 14. `OPEN-037` 锁定结论

`OPEN-037` 现完整收敛为以下权威产品决定，不再保留“方案A”或未解释的候选：

1. 第一代只承诺统一、受控的 SDR / BT.709 program color intent，不承担HDR、广色域或任意逐素材工作目标。
2. Media原始metadata与Color解释分离；完整受支持信息可形成明确解释，缺失信息必须由用户绑定准确标签、Asset/Stream、媒体revision和fresh observation后确认。
3. input interpretation未就绪、conflict、unknown、unsupported或stale不得静默fallback；Source Monitor只允许持续警告下的受限查看，可靠Program Preview与Export分别阻止预览和启动。
4. Program Preview与Export消费同一节目色彩意图；monitor-only辅助、bypass与scopes不进入Project或Export。
5. 首次P1只提供单个Video Clip的静态曝光、对比度、手动色温、手动色调、饱和度、reset与临时bypass；不包含Track、Sequence master、跨Clip批量、keyframe或automation。
6. 首次P1提供waveform、RGB Parade与vectorscope，三者只测量当前fresh Program Monitor节目画面并排除monitor overlay；结果可丢弃、stale-safe且失败不改Project。基于画面取样的白平衡辅助与非Program测量对象只作为版本未定的后续增量。
7. 第一代和首次P1均不提供LUT；受控LUT、HDR、广色域、曲线、色轮、节点/图层、二级校色、遮罩、跟踪及更高级调色进入P2。
8. 所有持久Color mutation服从统一history、dirty、save/reopen和多标签隔离；只交付的Color能力才可进入AI action family。

该决定锁定产品行为与分层，不授权Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、渲染/转换库、GPU、composition或实现。

## 15. R0 Requirement 与既有决定追踪

| R0 Requirement / 决定 | 本文覆盖 | 主要场景 |
| --- | --- | --- |
| `COL-001` | §4–8、§11、§14 | `COLR-SC-001`–`COLR-SC-015`、`COLR-SC-028`–`COLR-SC-034` |
| `COL-002` | §8–10、§14 | `COLR-SC-016`–`COLR-SC-027`、`COLR-SC-030`–`COLR-SC-032` |
| `COL-003` | §12、§14 | `COLR-SC-033`–`COLR-SC-034` |
| `MED-003`–`MED-008`、`MED-011`、`OPEN-049`、`OPEN-051`–`OPEN-053` | §5–6、§8、§11、§13 | `COLR-SC-001`–`COLR-SC-008`、`COLR-SC-028` |
| `TL-001`–`TL-003`、`OPEN-054` | §8–9、§13 | `COLR-SC-016`–`COLR-SC-023` |
| `PRE-001`、`PRE-006`、`PRE-007`、`PRE-010`、`PRE-011` | §7、§10–11、§13 | `COLR-SC-009`–`COLR-SC-015`、`COLR-SC-024`–`COLR-SC-032` |
| `EXP-001`、`EXP-005`、`PRO-001`、`PRO-002` | §7–8、§11 | `COLR-SC-010`–`COLR-SC-015`、`COLR-SC-029` |
| `AI-003`–`AI-005`、`AI-009`、`AIE-REQ-163` | §12–14 | `COLR-SC-034` |
| `OPEN-037` | 全文；权威收敛见§14 | 全部场景 |

## 16. 产品验收场景

所有场景只描述用户路径与可观察结果，不规定字段、类型、算法、Python、Qt、线程、GPU、cache、测试代码或内部状态机。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `COLR-SC-001` 完整SDR素材 | 导入metadata完整的受支持SDR/BT.709视频Stream -> 查看详情 -> 加入节目 -> Program/Export | 原始observation与derived interpretation可区分；无需缺失确认；进入统一节目目标且Preview/Export一致 | `COLR-REQ-011`–`COLR-REQ-013`、`COLR-REQ-026`–`COLR-REQ-031` |
| `COLR-SC-002` metadata缺失确认 | 导入fresh但部分色彩metadata缺失的素材 -> 分别查看Source/Program并尝试Export -> 明确确认按受支持BT.709解释 | 确认前Source只在持续警告下受限查看，可靠Program/Export阻塞；提交前显示标签/Asset/Stream/revision/observation，成功一个Project事务并dirty，随后可靠Program/Export可用 | `COLR-REQ-014`–`COLR-REQ-019`、`COLR-REQ-033`–`COLR-REQ-035` |
| `COLR-SC-003` 缺失确认取消/失败 | 打开确认 -> Cancel；再制造Project提交失败 | 两次input interpretation、history、dirty和节目状态均不变，不显示成功或自动假设 | `COLR-REQ-016`–`COLR-REQ-019` |
| `COLR-SC-004` metadata冲突 | 使用色彩标准、亮度表达或明暗范围等报告互相冲突的素材 -> 分别查看Source/Program并尝试Export | 冲突字段和影响明确；Source只有持续警告的受限查看且不标为颜色可靠，Program/Export阻塞，无“可靠强制导出”、旧frame/cache、默认BT.709、扩展名或观感fallback | `COLR-REQ-020`–`COLR-REQ-021`、`COLR-REQ-034`–`COLR-REQ-035`、`COLR-REQ-044`–`COLR-REQ-045` |
| `COLR-SC-005` unknown与missing区分 | 分别制造无法取得可靠observation和明确字段缺失 | unknown不开放缺失确认捷径；missing可进入显式确认；两者反馈和恢复动作不同 | `COLR-REQ-014`、`COLR-REQ-022` |
| `COLR-SC-006` 确认后revision变化 | 完成缺失确认 -> 原地替换媒体或revision变化 -> 旧确认/Program/Export | 旧确认和frame/scope均stale；不按相同ID继续使用，Program/新Export阻塞并要求fresh处理 | `COLR-REQ-013`、`COLR-REQ-059`、`COLR-REQ-103` |
| `COLR-SC-007` 多Stream独立确认 | 一个Asset有两个视频Stream且只有一个缺失metadata -> 分别查看/确认 | 每个Stream状态独立；确认一个不确认另一个，不按第一条或唯一流fallback | `COLR-REQ-024`–`COLR-REQ-025` |
| `COLR-SC-008` HDR/广色域输入 | 导入明确HDR或广色域素材 -> 尝试“按BT.709确认”、Program、Export | 显示unsupported P2边界；不能伪装missing或自动转换到SDR，无虚假入口 | `COLR-REQ-023`、`COLR-REQ-110`、`COLR-REQ-113` |
| `COLR-SC-009` 多素材统一节目 | 将多个完整/已确认的受支持素材加入同一Sequence | 每个素材保留明确input interpretation，节目目标始终统一SDR/BT.709且不会随素材切换 | `COLR-REQ-026`–`COLR-REQ-032` |
| `COLR-SC-010` Program与Export一致 | 对同一Project/媒体revision/节目意图在Program检查并Export | 两端解释同一节目色彩意图；设备/压缩差异可解释，无一端静默bypass | `COLR-REQ-033`、`COLR-REQ-040`–`COLR-REQ-049` |
| `COLR-SC-011` Monitor辅助隔离 | 打开safe areas/channel inspection/Color overlay/zoom后Export | Project/history/dirty/playhead不变；成片无辅助显示，Export不读取Monitor状态 | `COLR-REQ-036`–`COLR-REQ-038`、`COLR-REQ-041` |
| `COLR-SC-012` Export冻结 | A启动Export -> 修改输入解释或P1校色并Undo/Save -> 切B | job使用启动时冻结色彩意图；A当前Program与后续Export使用新内容；B不接收A状态 | `COLR-REQ-040`–`COLR-REQ-043`、`COLR-REQ-064` |
| `COLR-SC-013` 重复Export可追踪 | 同一冻结Project导出两次，再改变解释/校色后导出第三次 | 前两次色彩意图来源一致可追踪；第三次明确显示Project/设置变化，不以编码差异掩盖 | `COLR-REQ-043`、`COLR-REQ-048` |
| `COLR-SC-014` Preview或Export能力缺失 | 制造Preview能显示但Export profile不能执行，及反向情况 | 对应动作在消费前明确阻塞；不分别猜测或静默bypass，不改Project | `COLR-REQ-039`、`COLR-REQ-044`–`COLR-REQ-047` |
| `COLR-SC-015` 保存重开解释与节目 | 完成输入确认和节目设置 -> Save -> Close/Open | input interpretation和统一program intent恢复；scope/bypass/history/job不伪装为Project内容 | `COLR-REQ-004`、`COLR-REQ-029`、`COLR-REQ-052` |
| `COLR-SC-016` 曝光调整 | 选择受支持视频Clip -> 调整曝光 -> Cancel -> 再提交 -> Program/Export | Cancel全不变；提交一个历史事务并dirty；两端使用相同持久值 | `COLR-REQ-066`–`COLR-REQ-069`、`COLR-REQ-074`–`COLR-REQ-075` |
| `COLR-SC-017` 对比度与饱和度 | 分别调整对比度和饱和度并回到中性 | 参数及中性点可见、可重复；饱和度不变成二级选择，对比度不暗中改变program intent | `COLR-REQ-068`、`COLR-REQ-070`、`COLR-REQ-073` |
| `COLR-SC-018` 白平衡手动调整 | 分别修改手动色温和手动色调 -> Save/Undo/Redo/Export | 两个值及默认值可见且属于单个Clip静态意图；保存、历史和两端结果一致 | `COLR-REQ-071`、`COLR-REQ-074` |
| `COLR-SC-019` 白平衡参数边界 | 检查首次P1白平衡入口 -> 分别修改色温与色调 -> reset | 只有两个手动参数且值与调整状态可见；reset恢复各自默认值，不生成其他隐藏参数 | `COLR-REQ-071`–`COLR-REQ-072`、`COLR-REQ-077`–`COLR-REQ-079` |
| `COLR-SC-020` Reset | 调整四类参数 -> reset -> Undo/Redo；再对neutral Clip reset | 首次reset一个持久事务并恢复中性但不改input/program/Clip；neutral reset不造空历史或dirty | `COLR-REQ-077`–`COLR-REQ-079` |
| `COLR-SC-021` 临时bypass | 已校色Clip开启/关闭bypass -> Save/Export -> 切标签 | 参数始终保留；旁路持续标识且仅影响当前Monitor比较，不进Project/history/dirty/Export或其他标签 | `COLR-REQ-080`–`COLR-REQ-082` |
| `COLR-SC-022` Save/Undo/Redo与dirty | 多次校色 -> Save -> 再调 -> Undo到保存点 -> Redo -> 重开 | 每次持久提交按单线性历史；dirty按完整保存baseline；重开只恢复已保存参数 | `COLR-REQ-050`–`COLR-REQ-055` |
| `COLR-SC-023` Clip结构编辑 | 已校色Clip依次move/trim/split/delete并Undo | move/trim保留；split两侧继承后可独立调；delete移除，Undo完整恢复；无隐藏Color历史 | `COLR-REQ-056`–`COLR-REQ-058` |
| `COLR-SC-024` Program-only scopes | 在Program Monitor打开三种scope -> 移动playhead -> 开关safe areas与错误文字等overlay | 三种scope只随当前fresh Program节目画面更新，测量包含节目色彩意图和已交付Clip校色结果；overlay变化不进入测量，Program对象/time/revision持续明确 | `COLR-REQ-083`–`COLR-REQ-086`、`COLR-REQ-090` |
| `COLR-SC-025` 三种scope基础 | 对过暗、偏色和高饱和画面分别查看waveform/RGB Parade/vectorscope | 三种工具各自显示对应测量且不自动提交曝光、白平衡或饱和度变化 | `COLR-REQ-087`–`COLR-REQ-089` |
| `COLR-SC-026` Scope播放/seek/held | 播放 -> Pause -> 快速seek -> 制造性能降级 -> Resume | fresh frame时更新；不能实时更新时明确held/降级；旧读数不冒充当前，窗口不冻结 | `COLR-REQ-091`–`COLR-REQ-094` |
| `COLR-SC-027` Scope失败 | 制造scope计算失败/取消/Panel隐藏，同时继续校色、播放和Export | 失败只影响测量；Project/参数/dirty/节目/Export不变，迟到结果不复活或覆盖fresh状态 | `COLR-REQ-095`–`COLR-REQ-098` |
| `COLR-SC-028` Media错误矩阵 | 分别制造offline、changed、unverified、binding mismatch和decode failure -> 查看Color/Program/Export/scope | 五类状态、影响和恢复入口可区分；Color不接受媒体、换流、用黑场/旧cache隐藏错误或删除持久参数 | `COLR-REQ-099`–`COLR-REQ-108` |
| `COLR-SC-029` Relink/Replace/重选 | 对已有确认的素材执行等价Relink、revision变化Replace和兼容/不兼容Stream重选 | 等价且可证明时解释保留；变化时stale重评；不兼容事务原子拒绝，无Color事后fallback | `COLR-REQ-103`–`COLR-REQ-105` |
| `COLR-SC-030` 多标签隔离 | A/B设置不同input解释和校色 -> A启动scope -> 切B或关闭A -> 旧结果返回 | B无A确认/参数/scope/error；关闭A不复活；各自program intent和dirty准确 | `COLR-REQ-060`–`COLR-REQ-065` |
| `COLR-SC-031` Bypass与scope | 已校色Program打开bypass并观察三种scope -> 关闭bypass -> Export | scope明确标识测量bypass view并恢复fresh校色结果；旁路和scope都不改变Export | `COLR-REQ-080`–`COLR-REQ-081`、`COLR-REQ-086` |
| `COLR-SC-032` Gap/黑场/错误scope | 依次停在规范黑画面、gap、offline和decode failure | 黑/gap有可解释测量；offline/decode显示错误而非零读数，无旧frame冒充 | `COLR-REQ-093`、`COLR-REQ-096`、`COLR-REQ-107` |
| `COLR-SC-033` P2诚实边界 | 在第一代/首次P1检查LUT、HDR、广色域、曲线、色轮、节点、二级校色、跟踪和高级scope入口 | 未交付能力无可点击/永久disabled假入口，不用内部转换或预渲染冒充；产品说明明确P2 | `COLR-REQ-110`–`COLR-REQ-117` |
| `COLR-SC-034` AI Color边界 | 首次P1手动校色交付前后检查AI Color；未来真实闭环后制造候选stale | 未交付时AI明确不支持且不生成隐藏LUT/黑盒；未来只有已交付动作可审阅原值/新值并原子Accept，stale不应用 | `COLR-REQ-118`–`COLR-REQ-120` |

## 17. 当前来源冲突与实现缺口

| 冲突 / 缺口 | R1g 产品要求 | 当前来源或实际行为 | 本文处理 |
| --- | --- | --- | --- |
| 完整Color管理 vs固定Export颜色合同 | 输入解释、统一program intent、Program/Export一致、用户确认与持久审计 | 当前`OutputColorContract`只固定有限SDR/BT.709输出包络，不表达完整输入/节目/监看产品语义 | 登记实现缺口；不修改Export Contract，不从当前字段反推完整产品政策 |
| 8-bit BT.709 limited/full 输入 | 节目监视器直接预览符合条件的两种输入范围，导出按实际输入范围转换并编码为 BT.709 limited | 已接入共用色彩准入、预览和导出 | 见 [Color Contract](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) |
| 用户确认missing vs backend V2受限假设 | 普通受支持SDR素材导入后即可预览，不要求先手动确认颜色；仅颜色 metadata 缺失时采用唯一、可追溯的受支持默认解释并提示，Preview 与 Export 消费同一解释；明确 HDR/不支持/冲突不得被静默当作普通 SDR | 已按此结论实现（2026-11-05）：`movix.media` 唯一默认解释政策（8-bit、≥1280×720、MISSING-only ⇒ BT.709 limited），事实仍报告 missing，不写 Project；Preview/Workspace 显示 assumed 字段，Export `STANDARD_H264_SDR_V2` 把同一决定写入 `ExportReceipt.color_assumptions`；SD、10-bit、HDR、wide-gamut 与 conflict 仍阻塞或要求显式确认（[Color Contract §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)） | 不再需要“确认 vs 假设”二选一评审；后续 HDR/广色域支持需另立条目，不得放宽本节条件 |
| Media原始色彩报告缺失 | Media拥有raw metadata及unknown/conflict，Color消费 | 当前`movix.media`公开probe模型尚未报告完整色彩metadata；相关三态主要存在于private Export decode/validation路径 | 登记Media/Color交接缺口；不移动代码或选择owner/type |
| 持久Color意图 vs Core/Project JSON | input interpretation、program intent和P1参数保存、重开、历史、dirty | 当前Core/Project JSON没有Color模型；Canvas仍session-only | 登记模型/格式缺口；不设计schema或把UI/Export当truth |
| 统一Project history vs有限Timeline history | Color确认、校色、reset进入每标签单线性历史 | 当前`TimelineEditSession`只覆盖有限Clip编辑；完整snapshot dirty不等于统一事务序列 | 继承`OPEN-054`；不选择history owner/API |
| Program/Export统一Color vs有限两条路径 | 同一色彩意图且不支持时共同阻塞 | 当前Preview没有完整Color pipeline；Export只有有限硬切/颜色profile，二者未形成Color产品闭环 | 显式登记，不把当前共同BT.709输出证据扩张为完成声明 |
| P1校色/scopes缺失 | 四类静态校色、reset/bypass和三种scope | 当前无持久校色参数、scope、UI、save/history或Preview/Export闭环 | 保持产品目标，不预选算法、GPU或Widget |
| 多标签产品 vs单活动runtime | 每标签Color truth、scope、异步结果隔离 | 当前仍是单活动`DocumentSession`/runtime provider，真实composition未完成 | 登记既有高层冲突；不预选多标签对象图 |
| Effects/Keyframes边界未实现 | P1静态，P2高级；通用效果/动画owner不被Color吞并 | 当前无统一视频effect/parameter/keyframe模型 | 登记跨领域依赖；不设计顺序或数据结构 |
| AI Color边界 | 只有真实交付能力可进入AI候选 | 当前无Color产品模型或AI Color action | 继承R1e，无虚假入口，不修改AI基线 |
| 旧轻量定位 vs专业NLE | Color是第一代/P1/P2专业方向的一部分 | 旧Portability/v0.12文档仍含已登记的轻量定位 | 沿用R0显式冲突；历史Plan不覆盖当前Product，本任务不修改它 |

未发现 R1g 已锁定选择与当前 Product 真实来源之间需要暂停本任务的新增高层冲突。上表主要是产品目标与当前实现/历史架构之间的已知差距；这些差距不得通过同时修改 Architecture、Contract、Plan或代码来掩盖。

## 18. 数量、评审状态与阶段影响

- 本文包含连续唯一的 `COLR-REQ-001`–`COLR-REQ-120`，共 120 项详细要求。
- 本文包含连续唯一的 `COLR-SC-001`–`COLR-SC-034`，共 34 项产品验收场景。
- `OPEN-037` 已按第 14 节完整锁定并从待决集合移入已锁定集合；不是只登记“方案 A”。
- R0 Requirement 仍为 122 项，`P0 / P1 / P2 = 77 / 32 / 13`，行级 `LOCKED / OPEN / DEFERRED = 114 / 2 / 6`；稳定决定仍为 69 项，现为已锁定 58 项、待决 11 项。
- `COL-001`–`COL-003` 的 ID、优先级和行级 `LOCKED` 状态不变；本文只增加详细入口与 `OPEN-037` 的具体产品行为。
- 本文不改变 R1a–R1f 已审核产品语义，不修改任何 Architecture、ADR、Contract、Project JSON、Core、Timeline、Preview、Export、Qt、Python、测试、example、`__init__.py` 或 API Map。
- Color Architecture、Contract、Project JSON/Core模型、Preview/Export重构、UI、渲染/转换库、GPU、scope算法、composition和全部代码实施继续暂停；E2b2d2c3f1状态不变。
- E、v0.12.2 与 v0.12 仍未完成，尚未进入 v0.12.3。
- 当前阶段结束状态：**R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。**

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### COLR-UC-001 受控 LUT 滤镜库

细化 COLR-REQ-112 的 P2 工作流，保持 OPEN-037 的 P0/首次 P1 禁止 LUT 入口限定；这不是 HDR/广色域支持声明。
- 用户浏览真实可用 LUT、预览、显式应用、调强度、重置/移除；首批聚焦 SDR/BT.709 创意 LUT，不混淆 input/display LUT 或输入解释。
- 在实现前闭合 LUT 格式/尺寸/插值、颜色域、与基础校色及合成的顺序、资源 identity/内容校验、保存可移植性和失败政策。
- 资源丢失/损坏/不支持明确报告并阻止错误交付，不悄悄换同名 LUT 或无滤镜输出。浏览不改工程，Apply 一次事务，强度手势沿用 PM-UC-001。
- 验收：恒等 LUT、已知颜色映射、强度 0/中值/1、缺失与损坏、Undo/Redo、Save/Reopen、真实 Preview/Export 像素和色彩 metadata。
