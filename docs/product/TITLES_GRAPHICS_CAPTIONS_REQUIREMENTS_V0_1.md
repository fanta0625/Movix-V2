# Movix v2 Titles / Graphics / Captions 详细产品需求 v0.1

## 1. 先看产品结果

首次 P1 可以制作三类可编辑节目图文。普通 Title 是一个可自由放置的多行文字块，能够调整字体、字号、字重、颜色、对齐、行距、字距、描边和阴影，并可配一个静态矩形或椭圆纯色背景。Lower Third 是一套灵活的双行姓名条：主文字通常放姓名，次文字通常放职位且可以为空，两行文字和背景都能分别调整，整个姓名条也可以放在画面任意位置。基础 Graphic 则提供静态矩形、椭圆和纯色背景，可调整位置、大小、颜色与透明度。

这些对象都在独立 Title/Graphics Track 上拥有明确开始和结束时间，可以叠放、移动、裁短、切分、删除和复制，并能与当前字幕同时出现。Title、Lower Third 和 Graphic 可以分别启用自身固定 Fade In / Fade Out，并按精确节目帧调整时长；它们不是视频效果，也不使用 R1h 关键帧。裁短后若原有 Fade 放不下，产品会在提交前阻止并要求先调整，而不是偷偷缩短动画。

首次 P1 不提供片头片尾模板库、滚动字幕、通用花字库、动态图形模板、逐字动画、外部 Logo/图片、贴图、SVG 或第三方模板。现有文字样式和基础图形可以手工做出简洁装饰文字，但这不等于交付花字系统；静态花字预设、动态花字和复杂模板留到以后独立决定。

字幕以 Caption Track 和 cue 工作：cue 就是一段带开始时间、结束时间和文本的字幕。用户可以手工创建，也可以导入 SRT；导入先形成可检查、可修正的候选，确认后才一次性写入工程。字幕列表和 Timeline 都可编辑 cue，支持 move、trim、split、merge、delete、copy/duplicate 和批量检查。同一字幕轨不允许重叠；多个语言轨可以并存，但每次只明确选择一条主要轨用于 Program 显示和当前交付。

每条 Caption Track 使用统一视觉样式。首次 P1 可以把主要字幕烧录进画面，也可以交付只含文本和时间的独立 SRT sidecar；不支持 embedded caption。缺失字体或字形时只允许持续标识的临时 fallback 预览，fallback 不改工程，也不能冒充可靠节目结果；新的可靠 Burn-in Export 必须阻止，用户明确替换字体后才恢复。所有已提交图文字幕修改都能保存重开、撤销重做并准确影响 dirty，Program Preview 与 Export 使用同一文字、时间、布局、颜色和字体语义。

## 2. 文档状态、目标与边界

- 状态：**R1i Titles / Graphics / Captions 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-035 保持锁定。**
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md) 与 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。
- 已审核交接来源：[`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[`AI_EDITING_REQUIREMENTS_V0_1.md`](AI_EDITING_REQUIREMENTS_V0_1.md)、[`COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md`](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) 与 [`EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md`](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md)。
- 目标：定义首次 P1 Title、Lower Third、基础 Graphic、Caption Track/cue、SRT 候选、字幕编辑、样式、交付、字体错误、历史与跨领域交接的用户可观察行为。
- 非目标：不设计 Architecture、ADR、Contract、Project JSON 字段、DTO、Protocol、enum、类、公共 API、UI 控件布局、排版或字幕库、字体引擎、GPU、缓存、模板系统、字体打包、container、codec 或 embedded stream；不授权实现。
- 编号说明：本文使用 `TGC-REQ-###` 标识详细要求，使用 `TGC-SC-###` 标识产品验收场景；这些编号不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement。

本文只固定产品对象、用户行为、错误政策和验收结果，不选择内部 owner 类、模块布局或存储形状。本次审核只建立 Product / Requirements 基线，不授权 Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、缓存、Delivery封装、composition、E2b2d2c3f1 或代码实现；E、v0.12.2 与 v0.12 未完成，尚未进入 v0.12.3。

## 3. 术语表

| 术语 | 白话解释 | 首次 P1 边界 |
| --- | --- | --- |
| Title | 节目中具有明确时间范围的可编辑多行文字块 | 自由位置、受控排版与样式、一个可选基础形状背景 |
| Lower Third | 常用于姓名与身份的双行可编辑图文结构 | 一种灵活结构，不是模板库，也不强制放在画面底部 |
| Graphic | 不依赖外部文件的基础静态节目图形 | rectangle、ellipse、solid color background |
| Caption / Subtitle | 按节目时间显示对白或说明文字的字幕产品能力 | 使用专用 Caption Track 和 cue，不是 Title 或 effect |
| Cue | 一段具有文本、开始时间、结束时间、所属轨和语言的字幕 | 同轨不重叠，时间按节目精确解释 |
| Burn-in | 把所选字幕渲染成节目画面的一部分 | 使用主要 Caption Track 的统一视觉样式 |
| Sidecar | 与视频一起交付、但独立存在的字幕文件 | 首次 P1 只有 SRT，只携带文本和时间 |
| Embedded Caption | 封装在视频文件内部的字幕流 | 首次 P1 不支持，留给 Delivery 后续决定 |
| Font Fallback | 原字体或字形不可用时，为受限检查临时换用另一字体 | 必须持续警告，不改 Project，不解除可靠 Burn-in Export 阻塞 |
| 花字 | 预设化、装饰化或动画化的风格文字能力 | 首次 P1 无花字库；静态预设与动态花字以后分开评审 |
| 主要 Caption Track | 当前明确用于 Program 显示和当前字幕交付的一条语言轨 | 选择是持久、可撤销修改；不得静默猜测或同时显示多轨 |
| 导入候选 | SRT 解析后、尚未提交 Project 的隔离检查结果 | 可修正、可取消；完全合法后才原子提交 |

## 4. 产品目标、非目标与关键不变量

### 4.1 首次 P1 目标

首次 P1 应让用户能够：

1. 创建、排版、定位并保存普通多行 Title；
2. 创建并自由调整一套双行 Lower Third，其中次文字可以为空；
3. 创建静态 rectangle、ellipse 和 solid color background；
4. 在多个 Title/Graphics Track 上叠放对象，并与主要 Caption 同时显示；
5. 为 Title、Lower Third 和 Graphic 设置受控 Fade In / Fade Out；
6. 对图文对象执行可预测的 move、trim、split、delete、copy/duplicate；
7. 手工创建或从 SRT 候选原子导入 Caption cue；
8. 在列表与 Timeline 中编辑、合并、切分和检查字幕，并管理多个语言轨；
9. 将主要字幕 Burn-in 到节目画面，或交付独立 SRT sidecar；
10. 在缺失字体、字形、非法时间、重叠、失败和 stale 情况下安全恢复；
11. 通过统一 history、dirty、Save、重开、多标签隔离及 Preview/Export 一致性相信内容仍是 Project 真相。

### 4.2 明确不做

- 不提供片头/片尾模板库、滚动字幕、通用花字库、动态图形模板库、模板市场或第三方模板。
- 不提供外部 Logo、图片、贴图、纹理、SVG、装饰资源包或资源打包。
- 不提供富文本、混合字体段落、逐字样式、竖排、任意内部图层树或复杂段落排版。
- 不提供 position、scale、rotation、文字、形状或逐字动画，不接入 R1h effect stack 或 keyframes。
- 不提供 Caption cue 的标题 Fade、逐字动画、每 cue 复杂样式或多语言自动同屏排版。
- 不提供首次 P1 以外的字幕格式、自动转写完成条件、专业听打工作站、阅读速度规则库或广播规范检查。
- 不提供 embedded captions，不选择 container、codec、embedded stream schema、任务队列或交付报告格式。
- 不设计字体收集、嵌入、打包、授权、商业分发或跨平台字体替代政策。
- 不把 Title、Graphic 或 Caption 预渲染为隐藏视频、隐藏 effect 或不可编辑 sidecar 来冒充工程能力。

### 4.3 不得破坏的不变量

- Core Project 是每标签 Title、Lower Third、Graphic、Caption Track/cue、主要轨选择、样式和 Fade 的唯一持久工程真相。
- Program Preview 与 Export 对同一冻结工程使用相同文本、时间、布局、颜色、字体和已交付合成语义。
- 所有持久修改进入每标签单一线性 Project 用户历史，并依据完整保存基线准确影响 dirty。
- 文本控件中未提交草稿可使用控件本地 Undo/Redo，但不得成为第二条 Project 历史或在取消后留下 Project mutation。
- 工程时间、cue 边界和 Fade 时长使用精确时间与 Sequence 帧边界，不以 float 秒、像素、播放器位置或 SRT 小数近似作为工程真相。
- SRT 导入候选确认前不修改 Project、history 或 dirty；失败、取消、stale 和非法候选不留下部分 cue。
- 正式 Project 中同一 Caption Track 的 cue 不重叠；不同语言轨互相独立且不会静默切换主要轨。
- Font Fallback 不改写 Project，不把受限预览冒充可靠节目结果，也不能解除新 Burn-in Export 的字体阻塞。
- SRT sidecar 与 Burn-in 的能力、样式和错误独立解释；一方可交付不等于另一方可靠。
- fresh 布局、字体、导入、Preview、Export 或 AI 结果必须绑定准确标签、Sequence、Project revision、对象和请求；迟到结果不得跨标签或覆盖新状态。
- 未交付模板、动画、资源、格式、字体能力或 AI action 不显示可点击或永久 disabled 的虚假入口。
- Titles/Graphics 不是 Video Clip effect；Caption 也不是 Title、Graphic、effect 或 monitor overlay。

## 5. 产品对象、状态与持久性

### 5.1 对象与职责

| 产品对象 | 用户可以相信什么 | 产品边界 |
| --- | --- | --- |
| 普通 Title | 一个多行文字块及其可选基础形状背景，在明确节目范围内可编辑显示 | 不是 Caption、媒体图片、模板实例或 effect |
| Lower Third | 主文字、可选次文字与一个基础形状背景构成的双行可编辑结构 | 是一种受控结构，不是大量风格模板 |
| 基础 Graphic | 一个静态 rectangle、ellipse 或 solid color background | 不引用外部 Logo、图片、纹理或 SVG |
| Title/Graphics Track | 按用户可见上下顺序承载图文对象并决定节目叠放 | Timeline 拥有 Track、时间、placement 与结构编辑 |
| Caption Track | 一条具有语言身份、统一样式和 cue 集合的字幕轨 | Captions 拥有语言、样式、验证与主要轨规则 |
| Caption cue | 一段文本和精确开始/结束时间 | 只属于一个 Caption Track，同轨不重叠 |
| 主要 Caption Track 选择 | 当前 Program 与本次字幕交付使用哪一条语言轨 | 是持久 Project 内容，不由系统语言或文件名猜测 |
| Title Fade | Title/Lower Third/Graphic 自身的固定 Fade In 或 Fade Out | 不是 R1h effect、transition 或 keyframe |
| SRT 导入候选 | 隔离保存待确认 cue、诊断和用户修正的临时产品状态 | 不进入 Project，不供普通 Program/Export 使用 |
| Program 图文字幕结果 | 当前 Project 在当前节目时间的 fresh 文字与图形投影或明确错误 | Preview 只观察，不持有文字真相 |
| 冻结 Export 输入 | 启动时冻结的 Project、媒体 revision、节目、图文字幕与交付选择 | 后续编辑不改变 active job；Delivery 拥有任务与发布流程 |

### 5.2 状态模型

| 状态维度 | 用户可观察状态 | 含义与允许动作 |
| --- | --- | --- |
| 对象合法性 | ready / blocked | blocked 时说明时间、轨道、字体、重叠或 Project 条件，不提交非法修改 |
| 字体可靠性 | available / fallback preview / missing glyph | 只有 available 可形成可靠 Burn-in；其他状态持续警告并提供明确替换 |
| 导入候选 | reviewing / invalid / ready to commit / stale | 只有完整合法且 fresh 的候选可一次性提交 |
| Program 观察 | fresh / preparing / blocked / failed / stale | 只描述观察结果，不自动更改 Project |
| 交付能力 | burn-in ready / sidecar ready / blocked | 两条交付路径分别评估，不共享虚假成功状态 |
| 编辑草稿 | local draft / valid pending commit / committed / cancelled | local draft 不是 Project；只有完整 committed 才进统一历史 |

### 5.3 持久性分类

| 分类 | 内容 | Save / history / dirty |
| --- | --- | --- |
| Project 持久内容 | 图文对象身份/类型/时间/内容/样式/布局/背景/Fade，Track顺序，Caption语言/统一样式/cue，主要轨选择，明确字体替换 | 保存重开；成功修改进入统一历史并影响 dirty |
| 每标签会话状态 | selection、焦点、Panel/列表展开、未提交文本草稿、候选选择、fallback 比较状态、临时预览控制 | 不进入 Project；不直接造成 dirty |
| 可重建状态 | glyph/layout observation、Preview frame、辅助框、诊断、缓存和进度 | 不进入 Project/history/dirty；必须 stale-safe |
| 导入/AI 候选 | 待审 cue、修正、诊断、依据和候选 Preview | 接受前不进入 Project；关闭标签后不得复活 |
| 冻结任务状态 | Export 输入、目标、进度、错误和结果 | 属于 job 与发起标签，不反写当前 Project |

### 5.4 详细要求

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-001` | Core Project 是全部已提交 Title、Lower Third、Graphic、Caption Track/cue、样式、布局、主要轨选择和 Fade 的唯一持久工程真相；UI、Preview、缓存、候选、sidecar和输出视频不得替代它。 |
| `TGC-REQ-002` | Title、Lower Third、Graphic 与 Caption 是四种不同产品对象；共享文字或颜色能力不允许彼此冒充、隐式转换或共用无法解释的编辑语义。 |
| `TGC-REQ-003` | 每个持久对象必须可归属到准确标签、当前 Sequence、Track 和节目时间；控件实例、显示顺序、像素位置或导出文件名不得充当身份。 |
| `TGC-REQ-004` | Project 必须保存足以无损恢复首次 P1 已交付文字、形状、样式、布局、时间、语言、主要轨与 Fade 语义的内容；本文不设计字段或 schema。 |
| `TGC-REQ-005` | selection、焦点、Inspector/列表展开、未提交草稿、候选、fallback比较、Preview frame、缓存、进度和错误观察均不是持久节目内容。 |
| `TGC-REQ-006` | 所有持久时间必须能在当前 Sequence edit rate 下精确解释；未帧对齐、负值、NaN、无限或模糊 float 秒不得进入 Project。 |
| `TGC-REQ-007` | 所有持久修改只有在完整合法并成功提交后才改变 Project、history 和 dirty；取消、失败或 stale 全部保持提交前状态。 |
| `TGC-REQ-008` | Program Preview、Burn-in 与同一冻结 Project 必须使用同一文本、布局、颜色、字体、时间和可见性语义；压缩或设备差异不能掩盖语义分叉。 |
| `TGC-REQ-009` | active Export 只消费启动时冻结的 Project、媒体 revision、节目设置、图文字幕内容、主要轨和交付选择；后续编辑不改变该任务。 |
| `TGC-REQ-010` | 未交付对象、参数、动画、资源或字幕格式不得因文件内容、runtime、模型或未来内部能力存在而自动显示或按近似能力执行。 |
| `TGC-REQ-011` | unsupported、invalid、missing font、missing glyph、failed 和 stale 必须保持可区分，恢复动作不能靠解析英文错误文字决定。 |
| `TGC-REQ-012` | Title/Graphics 与 Caption 可以在节目中同时显示，但各自的对象、Track、编辑入口、样式与交付状态保持可区分。 |

## 6. Title、Lower Third 与基础 Graphic

### 6.1 普通 Title

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-013` | 普通 Title 是一个具有明确开始和结束时间的独立节目对象，包含一个可编辑多行文字块，并可以不使用背景。 |
| `TGC-REQ-014` | Title 文字支持用户明确选择 font、font size、font weight、text color、alignment、line spacing 与 letter spacing。 |
| `TGC-REQ-015` | Title 文字支持一个受控 outline 和一个受控 shadow；两者的可调整深度由后续规格细化，但不得形成任意 effect stack。 |
| `TGC-REQ-016` | Title 文字块可以在节目画面内自由调整位置；位置属于持久、可撤销的节目布局，而不是窗口坐标或 monitor-only overlay。 |
| `TGC-REQ-017` | Title alignment 对多行文字使用可理解的一致含义；改变画面位置与改变文字块内部对齐是两个不同动作。 |
| `TGC-REQ-018` | Title 可以使用一个静态 rectangle 或 ellipse 作为纯色背景；没有背景也是合法状态。 |
| `TGC-REQ-019` | Title 背景支持独立调整位置、大小、颜色和透明度，并始终属于同一个 Title 对象。 |
| `TGC-REQ-020` | Title 背景不允许引用图像、纹理、SVG、外部 Logo 或装饰资源，也不允许建立任意内部图层树。 |
| `TGC-REQ-021` | Title 文字可以为空作为未提交本地草稿，但正式提交空 Title 时必须阻止或要求删除对象，不能保存不可见空对象冒充内容。 |
| `TGC-REQ-022` | 同一 Title 文字块首次 P1 不支持混合字体段落、富文本、逐字样式、竖排或独立文字 run 动画。 |
| `TGC-REQ-023` | 调整 Title 文字、样式、位置或背景时，用户在提交前能识别目标对象和变化范围；成功提交形成一个可理解历史事务。 |
| `TGC-REQ-024` | Title 的临时文字输入和样式 audition 可以提供本地反馈；Cancel 必须恢复当前 Project 值且不留下 history entry。 |

### 6.2 Lower Third

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-025` | 首次 P1 只提供一种灵活双行 Lower Third 结构，由主文字、可为空的次文字和一个基础形状背景组成。 |
| `TGC-REQ-026` | 主文字通常表达姓名，次文字通常表达职位或身份，但产品不强制语义，也不因次文字为空创建另一种对象类型。 |
| `TGC-REQ-027` | Lower Third 主文字与次文字分别可编辑内容，并分别调整位置、大小、font、font size、font weight、text color、alignment、line spacing、letter spacing、outline 与 shadow。 |
| `TGC-REQ-028` | 主文字、次文字和背景的调整范围必须始终可识别；修改一个部分不得静默覆盖另一部分样式或位置。 |
| `TGC-REQ-029` | Lower Third 背景只能是一个 rectangle 或 ellipse 纯色形状，支持位置、大小、颜色和透明度；背景可以与文字分别调整。 |
| `TGC-REQ-030` | 整个 Lower Third 可以放在节目画面任意位置；“Lower Third”名称不构成强制底部对齐或安全区吸附。 |
| `TGC-REQ-031` | 只使用主文字的 Lower Third 合法；主文字为空而仅保留次文字时必须引导用户改为合法结构或取消，不静默交换两行。 |
| `TGC-REQ-032` | Lower Third 是一个结构化节目对象；move、trim、split、delete 和 duplicate 默认作用于整体，不把其内部部分变成独立 Timeline 对象。 |
| `TGC-REQ-033` | 首次 P1 不预建新闻、综艺、企业等风格集合，也不把一个 Lower Third 复制为模板库或第三方模板接口。 |
| `TGC-REQ-034` | 普通 Title 与 Lower Third 不因当前视觉相似而自动转换；用户选择对象类型后，其结构与可编辑范围保持明确。 |

### 6.3 基础 Graphic 与花字边界

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-035` | 基础 Graphic 是具有明确开始和结束时间的独立静态节目对象，首次 P1 类型只有 rectangle、ellipse 和 solid color background。 |
| `TGC-REQ-036` | 每个基础 Graphic 支持位置、大小、颜色和透明度；不包含文字时仍是合法节目内容。 |
| `TGC-REQ-037` | solid color background 与普通 rectangle 的用户用途可以不同，但二者都不能隐式读取画布外部图像或媒体资源。 |
| `TGC-REQ-038` | 首次 P1 不支持外部 Logo、图片、贴图、纹理、SVG、装饰资源包、资源打包或模板资源。 |
| `TGC-REQ-039` | 外部 Logo/图片只有在 Media 图片资产身份、缺失恢复、移动和可移植边界完成独立产品审核后才能增加；当前 Media 视频/音频基础不能自动授权。 |
| `TGC-REQ-040` | 首次 P1 文字样式与基础 Graphic 可以手工形成简洁装饰文字，但产品不得将其标记为花字系统或显示“花字库”入口。 |
| `TGC-REQ-041` | 静态花字以后可以作为 Titles / Graphics 的样式预设扩展；它不因首次 P1 参数已经存在而自动成为已交付能力。 |
| `TGC-REQ-042` | 动态花字、逐字动画、贴图资源和复杂模板以后独立评审，不接入 Caption 工作流，也不借 Title Fade 冒充完整动画。 |

## 7. 文字、布局、语言、颜色与字体

### 7.1 语言与排版范围

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-043` | 首次 P1 必须用简体中文、繁体中文、拉丁字母语言、常见日文、常见韩文、常见标点、多行和显式换行完成真实验收。 |
| `TGC-REQ-044` | 文本存储、编辑、Save/reopen、Preview 与 Export 不得只对 ASCII fixture 正确；语言变化不能改变对象身份、时间或历史归属。 |
| `TGC-REQ-045` | 多行换行必须在重新打开和冻结 Export 中保持同一文本边界；自动视觉换行与用户显式换行的差异必须可解释。 |
| `TGC-REQ-046` | 首次 P1 不承诺 RTL、阿拉伯语/希伯来语排版、印度文字完整复杂塑形、竖排或彩色 Emoji 跨平台一致性。 |
| `TGC-REQ-047` | 未承诺文字系统不得用倒序字符、逐字定位或预渲染图片伪装支持；未交付前无虚假入口。 |
| `TGC-REQ-048` | Emoji 只有在用户选择字体具有稳定字形且 Program Preview 与 Export 一致时才属于可靠支持；否则按 missing glyph 处理。 |

### 7.2 颜色与节目布局

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-049` | Title、Lower Third、Graphic 与 Caption 的文字、背景、outline 和 shadow 颜色服从 R1g 统一 program color intent；不得建立第二套颜色空间或自行猜测输出颜色。 |
| `TGC-REQ-050` | Preview/Monitor zoom、Fit、safe area、channel inspection、窗口 resize 和 DPI 只改变观察方式，不改变图文字幕持久位置、大小、颜色或 Export。 |
| `TGC-REQ-051` | 用户可自由调整已授权对象的节目位置与大小，但首次 P1 不建立脱离 Timeline 和 Project 的隐藏自由画布真相。 |
| `TGC-REQ-052` | 图文字幕在横竖节目中的位置和尺寸按同一持久节目布局解释；窗口比例不得成为构图来源。 |
| `TGC-REQ-053` | 文字、背景和多轨叠放的最终节目结果由当前 Project 与明确 Track 顺序共同解释；UI 不得另存不可审计的像素结果。 |

### 7.3 字体与字形可靠性

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-054` | 每个持久 font 与具体 font style 必须具有用户可识别的 Project 引用；仅保存一次 runtime 解析到的临时字体文件或控件名称不足以成为产品语义。 |
| `TGC-REQ-055` | font missing 与 glyph missing 必须区分：前者是所选字体/样式不可用，后者是字体存在但不能可靠显示某些字符。 |
| `TGC-REQ-056` | 缺失字体或字形时可以使用明确标识的临时 Font Fallback 进行受限预览，但必须持续显示原字体、临时字体、受影响对象和可靠性限制。 |
| `TGC-REQ-057` | fallback 只属于当前受限观察，不自动改写 Project，不创建 history，不清 dirty，也不成为 active Export 的新字体语义。 |
| `TGC-REQ-058` | 存在影响 Burn-in 的 font/glyph missing 时，Program 不得标记为可靠节目结果，新的可靠 Burn-in Export 必须在启动前阻止。 |
| `TGC-REQ-059` | SRT sidecar 不携带视觉字体，因此不得因 Burn-in 字体错误自动阻止文本/时间本身合法的 sidecar，也不得借 sidecar 可交付宣称 Burn-in 可靠。 |
| `TGC-REQ-060` | 用户可以明确选择替换字体；提交前显示目标标签、受影响对象、原字体、目标字体和字形覆盖结果。 |
| `TGC-REQ-061` | 字体替换完整成功后是一个持久、原子、可撤销的 Project mutation；取消、失败或 stale 时字体引用、history、dirty 和节目内容全部不变。 |
| `TGC-REQ-062` | 首次 P1 不设计字体嵌入、收集、打包、授权、商业分发、自动永久替换或跨平台默认字体政策。 |

## 8. Title Fade 与 Timeline 结构编辑

### 8.1 Title/Graphic 自身 Fade

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-063` | 普通 Title、Lower Third 和基础 Graphic 可以分别启用自身固定 Fade In 与 Fade Out；两者可以独立开启或关闭。 |
| `TGC-REQ-064` | Title Fade 不是 R1h Video effect、transition、effect stack entry、Clip Opacity keyframe 或通用动画接口。 |
| `TGC-REQ-065` | Fade In 与 Fade Out 时长均为非负、精确且按当前 Sequence edit rate 帧对齐；启用状态与时长分别明确，不用非法数值或隐式默认值表达启用。 |
| `TGC-REQ-066` | 已启用 Fade In 加 Fade Out 的总时长不得超过对象自身可见时长；非法值在 Project mutation 前拒绝。 |
| `TGC-REQ-067` | 用户调整 Fade 前可以看到对象可见时长、两个 Fade 的启用状态、各自时长和当前最大合法范围。 |
| `TGC-REQ-068` | 首次 P1 Fade 只有固定产品含义，不提供自定义曲线、插值、position/scale/rotation动画、逐字动画或形状参数动画。 |
| `TGC-REQ-069` | Caption cue 首次 P1 不使用 Title Fade；Caption 的出现和消失只由 cue 精确开始/结束时间决定。 |
| `TGC-REQ-070` | trim 若使现有 Fade 总时长无法容纳，必须在 mutation 前阻止并要求调整 Fade 或 trim；不得静默缩短、删除、重新分配或重算 Fade。 |
| `TGC-REQ-071` | 调整、启用、关闭 Fade 各按一次明确提交进入统一历史；未提交拖动反馈、取消和非法尝试不产生 history。 |
| `TGC-REQ-072` | Program Preview 与 Export 必须在相同节目帧得到相同 Fade 可见结果；任一端无法执行时不得由另一端静默忽略。 |

### 8.2 Title/Graphics Track 与结构编辑

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-073` | Title/Graphic 是具有明确开始和结束时间的独立节目对象，只能放在独立 Title/Graphics Track，不混入 Video、Audio 或 Caption Track。 |
| `TGC-REQ-074` | 第一阶段允许多个 Title/Graphics Track；用户可见 Track 顺序决定稳定、可解释的上下叠放优先级。 |
| `TGC-REQ-075` | Title/Graphics Track 不伪装成普通 Video Track；target、lock、sync lock、可见性和后续轨道控制沿用 Timeline 最终产品语义，不由本文复制第二套。 |
| `TGC-REQ-076` | 主要 Caption 可以与任意已交付 Title/Graphic 同时显示；字幕选择不会自动隐藏图文，图文编辑也不会自动切换主要字幕轨。 |
| `TGC-REQ-077` | move 改变图文对象节目位置并完整携带其内容、样式、背景和 Fade；移动不改变 Track 内部结构或字体选择。 |
| `TGC-REQ-078` | trim 改变对象可见范围并保留内容、样式与布局；必须先通过 Fade 容量和合法节目边界检查。 |
| `TGC-REQ-079` | split 后左右对象必须在所有对应节目帧保持与 split 前相同的文字、图形、布局、颜色和 Fade 结果，切点不得跳变或重启动画。 |
| `TGC-REQ-080` | split 后左右对象拥有可独立继续编辑的身份；内部如何表达 Fade 保真留给后续 Contract，但产品结果必须逐帧不变。 |
| `TGC-REQ-081` | delete 删除所选图文对象及其自有文字、背景、样式和 Fade；Undo 完整恢复，不能遗留隐藏子内容。 |
| `TGC-REQ-082` | copy/duplicate 复制所选图文对象的内容、样式、布局、背景与 Fade，并为副本分配新 identity；后续编辑互不影响。 |
| `TGC-REQ-083` | copy/duplicate 首次 P1 只在当前工程、当前 Sequence 内执行，服从 Timeline 已锁定 target/playhead、Track lock 与跨标签禁令。 |
| `TGC-REQ-084` | 多选图文结构编辑只有在目标、碰撞、Track lock、Fade 和全部对象结果可预见且整体原子时才能提交；任一失败则全部不变。 |
| `TGC-REQ-085` | 每次成功 move、trim、split、delete、copy/duplicate 形成一个可理解的统一历史事务并准确影响 dirty。 |
| `TGC-REQ-086` | 结构编辑失败、取消或 stale 时 Project、对象 identity、Track 顺序、selection、history 和 dirty 保持提交前状态。 |
| `TGC-REQ-087` | Title/Graphic 的节目结束时间贡献、gap、EOS 和帧边界服从 Timeline 当前 Sequence 规则，不由文字内容或 Preview 缓存另算。 |
| `TGC-REQ-088` | Title/Graphic 不进入 Video Clip effect stack，也不建立脱离 Timeline 的隐藏自由画布、隐藏媒体 Clip 或预渲染缓存真相。 |

## 9. Caption Track、cue、导入与编辑

### 9.1 Caption Track、语言与主要轨

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-089` | 首次 P1 支持多个 Caption Track；每条轨具有明确、持久、用户可见的语言身份。 |
| `TGC-REQ-090` | Caption Track 是专用字幕轨，不伪装成 Title/Graphics、Video 或 Audio Track；cue 只能属于一个 Caption Track。 |
| `TGC-REQ-091` | 每个 cue 至少具有文本、精确开始时间、精确结束时间、所属 Caption Track 和由所属轨确定的语言。 |
| `TGC-REQ-092` | cue 时间范围必须非空、开始早于结束、按当前 Sequence edit rate 帧对齐并落在合法节目范围内。 |
| `TGC-REQ-093` | 正式 Project 中同一 Caption Track 的 cue 不允许时间重叠；不同语言轨可以拥有各自独立时间。 |
| `TGC-REQ-094` | 每次明确选择恰好一条主要 Caption Track 用于 Program 显示和当前字幕交付；其他语言轨继续完整保存在 Project。 |
| `TGC-REQ-095` | 首次 P1 不允许多条 Caption Track 同时显示，不提供双语同屏自动布局或任意字幕区域组合。 |
| `TGC-REQ-096` | 选择或切换主要 Caption Track 是持久、原子、可撤销的 Project mutation，并准确影响 dirty。 |
| `TGC-REQ-097` | 产品不得根据系统语言、文件名、Track 顺序、唯一轨、导出 preset 或最近使用值静默选择或切换主要轨。 |
| `TGC-REQ-098` | 没有 Caption Track 或用户明确选择不显示/不交付字幕时，Program 与交付状态必须清楚，不创造隐含默认轨。 |
| `TGC-REQ-099` | 删除主要 Caption Track 前必须显示其主要轨影响，并要求先选择合法替代、明确取消主要选择或取消删除；不得静默切到另一轨。 |
| `TGC-REQ-100` | Caption Track 的添加、删除、重命名、语言修改和顺序行为服从 Timeline 专用轨及统一历史边界；本文不设计内部轨道模型。 |

### 9.2 手工创建与 SRT 导入候选

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-101` | 用户可以在明确 Caption Track 上手工创建 cue，并在提交前看到语言、文本、开始/结束时间与潜在冲突。 |
| `TGC-REQ-102` | 手工创建空文本、非正时长、未帧对齐、越界或同轨重叠 cue 时必须在 mutation 前阻止，Project/history/dirty不变。 |
| `TGC-REQ-103` | 首次 P1 字幕导入格式只有 SRT；其他格式无入口或明确 unsupported，不按扩展名近似解释。 |
| `TGC-REQ-104` | SRT 导入先形成与发起标签、目标 Caption Track、语言、Sequence edit rate 和 Project revision 绑定的隔离候选。 |
| `TGC-REQ-105` | 导入候选显示 cue 顺序、原始时间、规范节目时间、文本、诊断、目标轨和语言，使用户能在提交前审阅。 |
| `TGC-REQ-106` | 无法解释的 SRT 时间、空文本、非正时长、未帧对齐、越界、同轨重叠或与既有 cue 冲突都只能停留在候选中。 |
| `TGC-REQ-107` | SRT 中同轨重叠必须在候选阶段定位冲突 cue 与重叠范围并修正；不得先写 Project 再要求清理。 |
| `TGC-REQ-108` | 用户可以在候选中修正文本和时间、移除问题 cue 或取消整个导入；候选编辑本身不改变 Project/history/dirty。 |
| `TGC-REQ-109` | 只有全部待提交 cue 与当前既有 Project 一起满足正式 Caption 不变量，且候选仍 fresh 时，用户才能确认原子提交。 |
| `TGC-REQ-110` | 成功确认导入形成一个可理解的统一历史事务；所有 cue 成为普通可编辑 Project 内容，不保留黑盒导入身份。 |
| `TGC-REQ-111` | SRT 解析失败、用户取消、提交失败或候选 stale 时不得留下部分 Track、cue、history entry、dirty 或成功通知。 |
| `TGC-REQ-112` | 首次 P1 不把自动转写作为完成条件，也不允许导入不可编辑字幕视频或 sidecar 引用来代替 cue。 |

### 9.3 Caption 编辑与验证

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-113` | 首次 P1 同时提供 Caption 列表与 Timeline cue 显示；两处观察同一 Project cue，不维护两个可分叉的字幕副本。 |
| `TGC-REQ-114` | 用户可修改 cue 文本、开始时间和结束时间；提交前必须重新验证精确帧、合法范围、非空时长和同轨不重叠。 |
| `TGC-REQ-115` | cue move 保持时长并改变节目位置；trim 改变开始或结束边界；两者都不得自动挤压、推移或改写相邻 cue。 |
| `TGC-REQ-116` | 会制造同轨重叠的手工 move、trim、时间输入或其他编辑必须在提交前阻止并定位冲突 cue 与重叠范围。 |
| `TGC-REQ-117` | cue split 在明确合法帧边界形成左右两个非空 cue；文本如何初始分配必须在提交前可见，不能丢字或制造隐藏自动改写。 |
| `TGC-REQ-118` | cue merge 只接受同一 Caption Track 上用户明确选择、顺序可解释且合并后时间合法的 cue；合并文本与间隔处理结果必须在提交前可见。 |
| `TGC-REQ-119` | delete 删除明确 cue；copy/duplicate 复制文本和时长并产生新 identity，目标位置必须合法且不能与同轨 cue 重叠。 |
| `TGC-REQ-120` | cue copy/duplicate 只在当前工程、当前 Sequence 内执行；不跨标签，不通过系统剪贴板携带隐藏 Track 或字体状态。 |
| `TGC-REQ-121` | 每次成功文本提交、move、trim、split、merge、delete 或 copy/duplicate 形成一个可理解统一历史事务。 |
| `TGC-REQ-122` | Caption 批量检查至少覆盖空文本、开始不早于结束、非帧对齐、超出节目范围、同轨重叠、异常短时长和无法解释的 SRT 时间。 |
| `TGC-REQ-123` | 异常短时长是可定位检查结果，不得在未建立产品阈值前自动修改或删除 cue；量化阈值留给后续可用性/Performance 证据。 |
| `TGC-REQ-124` | 批量检查只观察当前 fresh Project 或导入候选；检查结果本身不修改 cue、history 或 dirty。 |
| `TGC-REQ-125` | 快速连续编辑后，旧检查、旧布局和旧冲突结果必须 stale，不能覆盖当前 cue 或阻止一个已合法提交的新状态。 |
| `TGC-REQ-126` | 首次 P1 不提供专业听打、阅读速度规则库、广播规范、复杂批量重排或自动断句工作站。 |

## 10. Caption 样式与交付

### 10.1 Track 统一样式

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-127` | 每条 Caption Track 使用一套统一、持久的受控视觉样式，所有所属 cue 默认使用该样式。 |
| `TGC-REQ-128` | Caption Track 样式包括 font、font size、font weight、text color、alignment、outline、shadow、solid background 与 screen position。 |
| `TGC-REQ-129` | 修改 Track 样式时，用户能看到准确目标轨、语言和影响 cue 范围；成功提交是一个持久、原子、可撤销 Project mutation。 |
| `TGC-REQ-130` | 首次 P1 不提供每 cue 独立复杂样式、单句混合字体、单词级样式、逐字动画或复杂区域布局。 |
| `TGC-REQ-131` | Caption 样式不使用 Title Fade、Title背景子结构、Lower Third结构或 R1h effect/keyframe；共享颜色/字体选择不改变对象边界。 |
| `TGC-REQ-132` | 主要轨切换后 Program 使用新主要轨自身统一样式；其他轨样式继续保存，不被复制或覆盖。 |
| `TGC-REQ-133` | Caption screen position 是节目布局的一部分，服从统一 Canvas/Color 解释；monitor zoom、safe area 和窗口变化不改写它。 |
| `TGC-REQ-134` | Track 样式字体缺失或字形缺失时，整条轨按实际受影响 cue/字符显示持续警告，并分别评估 Burn-in 与 sidecar。 |

### 10.2 Burn-in 与 SRT sidecar

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-135` | 首次 P1 支持把所选主要 Caption Track Burn-in 到节目画面；结果成为输出画面像素，但可编辑真相仍是 Project cue 与 Track 样式。 |
| `TGC-REQ-136` | Burn-in 使用主要 Track 的文本、精确时间、统一样式、screen position、字体和节目颜色语义，并可与 Title/Graphic 同时合成。 |
| `TGC-REQ-137` | 首次 P1 支持为所选主要 Caption Track 输出独立 SRT sidecar；sidecar 只交付文本与时间，不声称携带视觉样式。 |
| `TGC-REQ-138` | 当前交付入口必须明确显示主要 Caption Track、语言以及选择 Burn-in、SRT sidecar 或二者；未选择主要轨时不得猜测。 |
| `TGC-REQ-139` | 未选择主要轨但请求字幕交付时，启动前阻止并引导明确选择；Project、history、dirty 与既有输出不变。 |
| `TGC-REQ-140` | SRT sidecar 文件名、目标位置和覆盖结果必须在发布前可预览并由用户明确确认；取消或拒绝覆盖不产生部分文件或 Project mutation。 |
| `TGC-REQ-141` | Burn-in 字体/字形错误、节目布局错误和渲染错误只按 Burn-in 路径报告；合法 SRT sidecar 不因此伪装失败或成功。 |
| `TGC-REQ-142` | SRT 文本/时间不合法、无法表示或目标发布失败只按 sidecar 路径报告；Burn-in 能否可靠执行仍须独立评估。 |
| `TGC-REQ-143` | 同时请求 Burn-in 与 sidecar 时，预检必须分别显示两条路径的 ready/blocked 状态；Delivery 后续决定是否允许部分交付和最终发布事务。 |
| `TGC-REQ-144` | embedded captions 不属于首次 P1；产品不显示 embedded stream、container、codec 或多格式交付假入口。 |
| `TGC-REQ-145` | Delivery 后续拥有正式任务、队列、报告、文件覆盖、原子发布与封装边界；R1i 只固定消费哪条主要轨及 Burn-in/SRT 产品含义。 |
| `TGC-REQ-146` | active Export 使用启动时冻结的主要轨、cue、样式、字体状态与交付选择；之后切轨或编辑 cue 不改变该任务。 |

## 11. 历史、保存、错误、多标签与 AI

### 11.1 统一历史、保存与草稿

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-147` | 所有成功持久修改，包括内容、样式、布局、Fade、Track、cue、语言、主要轨和字体替换，进入每标签同一线性 Project 用户历史。 |
| `TGC-REQ-148` | dirty 只反映当前可持久 Project 内容相对最近成功保存基线的变化；selection、草稿、候选、fallback、检查、Preview与Export任务不制造dirty。 |
| `TGC-REQ-149` | Save/reopen 必须恢复所有已保存图文字幕内容和主要轨选择；editing history、草稿、候选、fallback与任务状态不伪装为保存内容。 |
| `TGC-REQ-150` | 文本控件可以为未提交 Title、Lower Third 或 cue 草稿提供本地 Undo/Redo；Project Undo/Redo 只作用于已提交事务，两者焦点和反馈必须可区分。 |
| `TGC-REQ-151` | Undo/Redo 恢复或重放图文字幕事务后，Program、检查与交付状态从当前 Project 重新解析，旧布局、字体和错误结果不得回流。 |
| `TGC-REQ-152` | 保存期间持久图文字幕修改服从 Workspace 的阻止或等待政策；其他标签继续按各自状态工作。 |

### 11.2 错误、恢复与多标签

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-153` | 错误至少区分非法时间、Track类型、同轨重叠、SRT解析、导入候选、文字布局、font missing、glyph missing、Program、Burn-in、sidecar发布和stale。 |
| `TGC-REQ-154` | 每个错误说明所属标签、Sequence、Track、对象或job，Project是否变化，哪些动作被阻止以及真实恢复入口。 |
| `TGC-REQ-155` | Retry layout/font observation、替换字体、修正cue、重导SRT、Retry Program、重新Burn-in和重新发布sidecar是不同动作，不用一个Retry混淆。 |
| `TGC-REQ-156` | 多标签分别拥有图文字幕Project内容、history、dirty、selection、草稿、候选、fallback、检查、Program与交付状态；相同对象ID、文本或字体也不共享接受权。 |
| `TGC-REQ-157` | 切换标签后所有图文字幕面板、Timeline、Program、错误和命令可用态使用新标签fresh状态；旧标签布局、字体、导入或AI结果不得投影。 |
| `TGC-REQ-158` | 关闭标签时未提交草稿、SRT候选和AI候选不得自动应用或跨重启恢复为Project；可能写Project的迟到提交必须被阻断。 |
| `TGC-REQ-159` | active Export、Preview或检查失败不得反向删除、替换或清除已提交图文字幕；恢复成功只重建fresh观察。 |
| `TGC-REQ-160` | 未知或不支持的持久图文字幕内容以后若进入兼容读取边界，产品必须明确阻塞、保留或受控处理；不得静默丢弃后保存覆盖。 |

### 11.3 AI Caption 边界

| 详细要求 | 产品行为 |
| --- | --- |
| `TGC-REQ-161` | 自动转写不是首次 P1 完成条件；只有 Titles/Captions 产品语义、Architecture/Contract 和真实能力交付后，AI 才能增加相应 action。 |
| `TGC-REQ-162` | AI Caption 结果必须先成为与标签、语言、时间、文本、依据、scope、baseline和Project revision绑定的隔离候选。 |
| `TGC-REQ-163` | 用户可以在候选中修改、拒绝或接受；未接受结果不改变 Project、history、dirty、普通 Program 或 Export。 |
| `TGC-REQ-164` | 接受后 cue 成为普通可编辑 Project 内容，并以一次明确接受动作形成一个统一历史事务；不保留不可编辑AI黑盒。 |
| `TGC-REQ-165` | AI失败、取消、候选stale、应用失败或标签关闭不得留下部分cue、部分Track、history entry或成功通知。 |
| `TGC-REQ-166` | AI不得直接覆盖现有Caption Track；替换、合并或局部接受范围若以后提供，必须显式显示依赖和最终合法性。 |
| `TGC-REQ-167` | AI不得用隐藏视频、预渲染文字、sidecar文件、Title、Graphic或UI私有状态冒充可编辑Caption。 |
| `TGC-REQ-168` | AI不得请求未交付花字、模板、Title keyframes、外部资源、多轨同屏、embedded captions或其他字幕格式；未交付项无假入口。 |

## 12. 行为矩阵

| 用户动作或状态 | 提交前必须检查 | 成功结果 | 取消、失败或 stale |
| --- | --- | --- | --- |
| 创建普通 Title | 目标Track、时间、文本、字体、布局 | 新可编辑对象，一个history事务 | Project/history/dirty不变 |
| 调整 Lower Third | 目标对象、主/次文字、背景、影响范围 | 结构完整更新，一个history事务 | 所有部分保持前值 |
| 添加基础 Graphic | 类型、时间、位置、大小、颜色 | 新静态Graphic | 不留空对象或资源引用 |
| 调整 Title Fade | 帧对齐、非负、总时长不超过可见时长 | 固定Fade更新 | 不自动缩短或删除Fade |
| trim 含 Fade 对象 | 新范围、Fade容量、Track合法性 | 可见范围更新 | 容纳不了即整体阻止 |
| split 图文对象 | 合法帧、Track、逐帧保真 | 两个新归属明确对象 | 无半split或动画重启 |
| 手工创建/编辑 cue | Track、语言、文本、帧、范围、重叠 | 合法cue更新 | 定位冲突，Project不变 |
| SRT 导入 | 解析、目标轨、语言、所有cue与既有Project | 完整候选确认后原子提交 | 候选可留待修正；Project不变 |
| 切换主要 Caption Track | 目标轨存在、语言与fresh Project | Program/后续交付明确切换 | 不回退或猜另一轨 |
| 修改 Caption Track 样式 | 目标轨、字体/字形、影响cue | 统一样式更新 | 不产生部分cue覆盖 |
| Burn-in | 冻结主要轨、cue、样式、字体、Program语义 | 字幕进入画面 | 阻止或失败，不冒充sidecar结果 |
| SRT sidecar | 冻结主要轨、文本/时间、目标与覆盖 | 独立SRT文件 | 不冒充携带视觉样式 |
| 字体 fallback 预览 | 原字体、临时字体、影响对象 | 受限且持续警告的观察 | 不改Project，不解除Export阻塞 |
| 明确字体替换 | fresh对象、目标字体、字形覆盖 | 持久原子替换 | 原字体、history、dirty不变 |
| AI Caption 候选 | scope、baseline、语言、时间、文本、合法性 | 接受后普通cue与一个历史事务 | 拒绝/失败/stale零Project变化 |

## 13. 跨领域职责边界

| 领域 | 继续拥有 | R1i 的交接 | R1i 不得越权 |
| --- | --- | --- | --- |
| Core Project | 每标签持久工程真相与合法工程承载 | 要求图文字幕内容可保存、重开、继续编辑 | 设计字段、类、公共API或依赖渲染库 |
| Timeline / Editing | Track、节目时间、placement、结构编辑、lock与统一历史顺序 | 定义Title/Graphics专用轨和Caption专用轨的产品行为 | 复制Track模型、算法或用画布坐标代替时间 |
| Titles / Graphics | Title、Lower Third、Graphic、文字/形状样式、布局与自身Fade | 向Program/Export提供同一持久节目意图 | 进入Video effect stack、模板市场或外部图片资产 |
| Captions | Caption Track/cue、语言、主要轨、统一样式、验证与SRT语义 | 向Program/Burn-in/sidecar提供明确字幕选择 | 变成Title、effect、监看overlay或Delivery stream schema |
| Effects / Keyframes | Video transition/effect/compositing与已锁定keyframe参数 | 保持轨道层级合成和错误交接 | 拥有Title/Caption或自动提供Title keyframes |
| Preview / Monitoring | Source/Program对象、transport、fresh结果与monitor-only辅助 | 投影当前Project图文字幕并显示可靠性 | 建立第二份文字/layout真相或把overlay导出 |
| Color | input interpretation与统一program color intent | 图文字幕颜色服从同一节目解释 | 建立第二套颜色空间或猜fallback颜色 |
| Export / Delivery | 冻结工程、任务、队列、报告、目标、发布与封装 | 消费Burn-in和SRT sidecar产品选择 | 反写Project、选择主要轨、提前定义codec/container |
| Media | Asset/Stream identity、revision、offline/relink与未来图片资产边界 | 以后外部Logo/图片需先完成独立交接 | 用现有视频/音频Asset偷偷承载Title资源 |
| AI Editing | intent、scope、baseline、candidate、Accept、stale与统一历史交接 | 只在真实交付后提供图文字幕候选 | 直接覆盖Project或用黑盒输出绕过对象语义 |
| Workspace / Project | 每标签path、history、dirty、Save/close与异步隔离 | 图文字幕状态、候选和任务严格归属标签 | 共享字体/候选接受权或用任务状态清dirty |

## 14. `OPEN-035` 锁定结论

`OPEN-035` 现按以下具体产品行为收敛，不保留“方案 B”或临时候选名称：

1. 首次 P1 提供普通多行 Title、一种灵活双行 Lower Third 和基础静态 rectangle/ellipse/solid background；Title、Lower Third、Graphic 与 Caption 是不同对象。
2. 普通 Title 和 Lower Third 提供受控字体、字号、字重、颜色、对齐、行距、字距、描边、阴影及一个基础形状背景；不提供富文本、逐字样式或任意内部图层树。
3. 不提供外部 Logo/图片、贴图、SVG、资源包、模板库、滚动字幕、通用花字库或动态图形模板；静态花字预设和动态花字以后分别评审。
4. Title、Lower Third 和 Graphic 使用自身固定 Fade In/Out，时长精确帧对齐且总和不超过可见时长；不接入 R1h effect/keyframe，trim 不能容纳时先阻止。
5. 图文对象位于可叠放的独立 Title/Graphics Track，可与主要 Caption 同时显示；move/trim/split/delete/copy/duplicate 服从统一历史、dirty和逐帧保真。
6. Caption 使用多语言 Caption Track 和不重叠 cue；每次明确选择一条主要轨，其他轨保存但不同时显示，不按系统语言或文件名猜测。
7. 首次 P1 支持手工 cue 与 SRT 导入候选；候选修正到完整合法后才原子提交，之后 cue 均为普通可编辑 Project 内容。
8. Caption 列表与 Timeline 支持文本/时间、move、trim、split、merge、delete、copy/duplicate和批量检查；不做专业听打、规则库或复杂批量重排。
9. 每条 Caption Track 使用统一受控样式；首次 P1 交付 Burn-in 与 SRT sidecar，后者只含文本和时间；embedded caption、container和codec延期。
10. 缺失字体/字形只允许持续警告的临时 fallback 预览，fallback 不改 Project，可靠 Burn-in Export 阻止；明确字体替换才是持久、原子、可撤销操作。
11. 首次 P1 真实验收简繁中文、拉丁字母语言、常见日文/韩文、标点和多行；RTL、完整复杂塑形、竖排与彩色 Emoji 跨平台一致性延期。
12. 自动转写不是首次 P1 完成条件；未来 AI 结果必须先成为隔离候选，可修改、拒绝、接受和撤销，失败、取消或 stale 不改变 Project。

该决定锁定产品行为与分层，不授权 Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、缓存、composition、Delivery封装或代码实现。

## 15. 产品验收场景

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `TGC-SC-001` 普通多行Title | 创建Title -> 输入中英文多行 -> 调整字体/字号/字重/颜色/对齐/行距/字距/描边/阴影 | 文字与显式换行可编辑；提交一个历史事务；Program可见 | `TGC-REQ-013`–`TGC-REQ-024` |
| `TGC-SC-002` Title背景 | 给Title添加rectangle再改ellipse -> 调整位置/大小/颜色/透明度 -> 移除 | 始终最多一个基础形状背景；文字不丢失；无外部资源 | `TGC-REQ-018`–`TGC-REQ-020` |
| `TGC-SC-003` 双行Lower Third | 创建Lower Third -> 输入姓名/职位 -> 移到画面任意位置 | 主次文字和整体位置清楚；不强制底部；保存可编辑 | `TGC-REQ-025`–`TGC-REQ-034` |
| `TGC-SC-004` Lower Third独立调整 | 分别改主文字、次文字和背景的样式/位置/大小 -> 清空次文字 | 三部分范围明确；只用主文字合法；无模板切换 | `TGC-REQ-027`–`TGC-REQ-033` |
| `TGC-SC-005` 基础Graphic | 分别创建rectangle、ellipse、solid background -> 调整位置/大小/颜色/透明度 | 三类均是静态可编辑节目对象；无Logo/图片/SVG入口 | `TGC-REQ-035`–`TGC-REQ-039` |
| `TGC-SC-006` Title Fade | 分别启用Fade In/Out -> 输入合法帧时长 -> 关闭其中一个 | 两Fade独立、精确帧对齐；Program/Export逐帧一致 | `TGC-REQ-063`–`TGC-REQ-072` |
| `TGC-SC-007` Fade非法总时长 | 对短Title设置Fade总和大于可见时长 | 提交前阻止并显示可用范围；Project/history/dirty不变 | `TGC-REQ-065`–`TGC-REQ-067` |
| `TGC-SC-008` trim破坏Fade | 合法Title Fade -> 向内trim到无法容纳 | 要求调整Fade或trim；不自动缩短、删除或重算Fade | `TGC-REQ-070`、`TGC-REQ-078` |
| `TGC-SC-009` 多图文轨叠放 | 在三个Title/Graphics Track放置重叠Title/Lower Third/Graphic -> 重排轨道 | 上下顺序稳定可解释；Program与Export一致 | `TGC-REQ-073`–`TGC-REQ-076` |
| `TGC-SC-010` Title与Caption同显 | 同一时间放Title/Graphic并启用主要Caption轨 | 两类内容同时可见且对象/样式/错误独立 | `TGC-REQ-012`、`TGC-REQ-076`、`TGC-REQ-136` |
| `TGC-SC-011` 图文结构编辑 | 依次move、trim、split、delete并Undo/Redo | 时间和逐帧结果准确；split不跳变；删除/恢复完整 | `TGC-REQ-077`–`TGC-REQ-087` |
| `TGC-SC-012` 图文复制 | copy/duplicate Title与Lower Third -> 分别编辑原件/副本 | 内容完整复制且identity不同；互不影响；不跨标签 | `TGC-REQ-081`–`TGC-REQ-086` |
| `TGC-SC-013` 多语言文字 | 依次输入简中、繁中、英文、常见日文/韩文、标点、多行 -> Save/reopen/Export | 文本与换行完整恢复；Preview/Export一致；非ASCII不是fixture例外 | `TGC-REQ-043`–`TGC-REQ-048` |
| `TGC-SC-014` Emoji字形 | 使用有稳定字形字体和无字形字体分别输入Emoji | 前者可可靠输出；后者明确missing glyph且不静默换图形 | `TGC-REQ-048`、`TGC-REQ-055`–`TGC-REQ-059` |
| `TGC-SC-015` 手工Caption cue | 新建中文Caption Track -> 创建cue -> 修改文本和起止时间 | cue语言/文本/时间明确、帧对齐、不重叠、可Undo | `TGC-REQ-089`–`TGC-REQ-102`、`TGC-REQ-113`–`TGC-REQ-116` |
| `TGC-SC-016` 合法SRT导入 | 选择SRT -> 预览目标轨/语言/cue -> 确认 | 确认前Project不变；一次原子提交；cue随后普通可编辑 | `TGC-REQ-103`–`TGC-REQ-112` |
| `TGC-SC-017` 重叠SRT候选 | 导入含重叠cue的SRT -> 尝试提交 -> 修正重叠 -> 再提交 | 首次阻止且重叠只在候选；修正后一次提交，无部分Project | `TGC-REQ-104`–`TGC-REQ-111` |
| `TGC-SC-018` SRT非法时间 | 导入无法解释、反序、零时长、越界或未帧对齐时间 | 每项定位且只留候选；取消/失败零Project副作用 | `TGC-REQ-105`–`TGC-REQ-111` |
| `TGC-SC-019` Caption结构编辑 | 对cue执行move、trim、split、merge、delete并Undo/Redo | 每次结果合法可见；文本不丢；历史单位清楚 | `TGC-REQ-113`–`TGC-REQ-125` |
| `TGC-SC-020` Caption复制 | duplicate cue到明确合法位置 -> 编辑副本 | 新identity且文本/时长保留；冲突位置提交前阻止 | `TGC-REQ-119`–`TGC-REQ-121` |
| `TGC-SC-021` 手工同轨重叠 | move/trim一个cue制造同轨重叠 | 提交前阻止；定位双方和范围；Project/history/dirty不变 | `TGC-REQ-093`、`TGC-REQ-114`–`TGC-REQ-116` |
| `TGC-SC-022` 批量检查 | 制造空文本、短时长、越界、非帧对齐和重叠候选 -> 运行检查 | 类型和位置可区分；检查不自动修改Project | `TGC-REQ-122`–`TGC-REQ-126` |
| `TGC-SC-023` 多语言主要轨 | 创建中/英/日轨 -> 逐一切换主要轨 -> Undo/Redo | 每次只显示一轨；切换持久可撤销；其他轨不丢失 | `TGC-REQ-089`–`TGC-REQ-100` |
| `TGC-SC-024` 不静默切轨 | 更改系统语言、文件名、preset和轨道顺序 -> Save/reopen | 主要轨保持明确Project选择；无自动双语同屏 | `TGC-REQ-094`–`TGC-REQ-099` |
| `TGC-SC-025` Caption统一样式 | 修改主要轨font/size/weight/color/alignment/outline/shadow/background/position | 所有cue一致更新；一个历史事务；其他语言轨不变 | `TGC-REQ-127`–`TGC-REQ-134` |
| `TGC-SC-026` Burn-in | 选择主要轨和Burn-in -> Program检查 -> 启动冻结Export | 使用同一文本/时间/样式/字体/颜色；与Title同时合成 | `TGC-REQ-135`–`TGC-REQ-146` |
| `TGC-SC-027` SRT sidecar | 选择主要轨和sidecar -> 预览文件名/目标/覆盖 -> 输出 | 文件只含文本/时间；语言明确；取消不留部分文件 | `TGC-REQ-137`–`TGC-REQ-145` |
| `TGC-SC-028` 未选主要轨 | 清除主要选择 -> 请求Burn-in和SRT | 两条路径启动前阻止并引导选择；不猜唯一轨 | `TGC-REQ-094`、`TGC-REQ-097`–`TGC-REQ-099`、`TGC-REQ-138`–`TGC-REQ-139` |
| `TGC-SC-029` 字体缺失fallback | 打开缺失字体工程 -> Program受限预览 -> 尝试Burn-in和sidecar | 持续显示原/临时字体与对象；Burn-in阻止；合法sidecar独立可评估 | `TGC-REQ-054`–`TGC-REQ-062`、`TGC-REQ-141`–`TGC-REQ-143` |
| `TGC-SC-030` 字体替换原子性 | 选择替换字体 -> Cancel；再制造失败/stale；最后成功 -> Undo | 前三次Project不变；成功一个事务；Undo恢复原字体引用 | `TGC-REQ-060`–`TGC-REQ-061`、`TGC-REQ-147`–`TGC-REQ-151` |
| `TGC-SC-031` Save与多标签隔离 | A/B使用不同文字、主要轨和字体 -> A草稿/导入候选 -> 切B -> Save/关闭/重开 | B无A草稿/候选/错误；保存只恢复已提交内容；dirty准确 | `TGC-REQ-147`–`TGC-REQ-159` |
| `TGC-SC-032` 迟到结果隔离 | A请求布局/字体/SRT检查 -> 编辑A并切B或关闭A -> 旧结果返回 | 旧结果丢弃，不覆盖A fresh状态、不进入B、不复活关闭标签 | `TGC-REQ-125`、`TGC-REQ-156`–`TGC-REQ-159` |
| `TGC-SC-033` Preview与冻结Export | A启动Burn-in/sidecar Export -> 修改Title/cue/主要轨并切B | active job保持冻结版本；A当前Program与后续Export使用新Project；B不接收A状态 | `TGC-REQ-008`–`TGC-REQ-009`、`TGC-REQ-146`、`TGC-REQ-156`–`TGC-REQ-159` |
| `TGC-SC-034` AI Caption候选 | 生成候选 -> 修改 -> 拒绝；再生成并接受 -> Undo；制造失败/stale | 未接受/失败/stale零Project变化；接受后普通cue且一个历史事务 | `TGC-REQ-161`–`TGC-REQ-168` |
| `TGC-SC-035` 未交付能力无假入口 | 检查花字/模板/滚动字幕/Logo图片/Title keyframe/多轨同屏/其他格式/embedded | 无可点击或永久disabled假入口，不用预渲染、隐藏effect或sidecar冒充 | `TGC-REQ-038`–`TGC-REQ-042`、`TGC-REQ-068`、`TGC-REQ-095`、`TGC-REQ-144`、`TGC-REQ-168` |

## 16. 当前来源冲突与实现缺口

### 16.1 来源关系

- 未发现 R0、R1a–R1h 与本次权威产品输入之间需要战略总对话裁决的高层产品冲突。
- R0 `TIT-001` 的长期“动态图形”方向与本次首次 P1 静态图文加固定 Fade 不冲突：长期能力保持纳入，首次 P1 深度由 `OPEN-035` 收敛。
- R1c 已要求字幕或未来专用轨不得伪装成视频/音频轨，并由 Timeline 拥有 Track、时间和结构编辑；本文的 Title/Graphics Track 与 Caption Track 沿用该边界。
- R1h 明确 Titles/Graphics/Captions 不是 Video Clip effect，文本、枚举和资源不进入首次 P1 keyframes；本文自身 Fade 不改变该结论。
- R1g 继续拥有统一 program color intent；本文只定义图文字幕使用颜色，不建立第二套颜色解释。
- R1e 只允许真实交付能力进入 AI action family；本文自动转写延期且候选先审阅，与该边界一致。

### 16.2 当前实现缺口

| 产品要求 | 当前实际基础 | 缺口处理 |
| --- | --- | --- |
| 四类独立产品对象 | Core已有早期`TextClip`和`SUBTITLE` Track，但没有Title、Lower Third、Graphic产品语义 | 仅登记foundation；不从现有类倒推对象模型，不修改代码 |
| 可保存完整图文字幕 | Project JSON可保存`TextClip.text`与`timeline_range`，明确不保存字体、位置、动画或样式 | 这是直接缺口；后续Contract独立设计，本文不设计schema |
| Title/Graphics Track与多层合成 | 当前Track类型只有video/audio/subtitle，Preview/Export只有有限top-visible视频节目 | 无正式Title/Graphics Track或合成闭环；不借Video Clip/effect实现 |
| Caption Program显示与Burn-in | 当前Preview/Export不处理字幕；Export Plan明确“不处理透明度、特效、转场或字幕” | 不能宣称现有TextClip可交付；需未来Preview/Export契约 |
| SRT导入候选与sidecar | 当前没有正式SRT候选、验证、原子导入和sidecar交付产品闭环 | 不选择解析库、文件schema或Delivery任务形状 |
| 字体、字形、排版和fallback | 当前Core/Project/Preview/Export没有完整字体引用、layout、glyph诊断或可靠fallback语义 | 保持产品目标；不选择字体引擎、库或跨平台策略 |
| 统一Project history | 当前完整Document dirty与有限Timeline history基础不等于图文字幕统一事务已实现 | 继承R1c/R1a产品边界；不选择history owner/API |
| 多标签与异步隔离 | 当前仍是单活动DocumentSession/runtime provider，真实多标签composition未完成 | 登记既有高层实现冲突；不预选对象图或恢复草案 |
| AI Caption候选 | 当前无正式AI产品入口、Caption候选、接受或stale Contract | 不把Compiler或TextClip fixture冒充AI字幕产品 |

这些缺口不得在本产品任务中通过修改 Architecture、ADR、Contract、Plan、Project JSON、代码、测试或UI来掩盖。

## 17. R0 Requirement 与阶段影响

- `TIT-001`、`TIT-002` 的 ID、P1 优先级和行级 `LOCKED` 状态不变；本文成为两项 Requirement 的 R1i 详细入口。
- R0 Requirement 仍为 122 项，`P0 / P1 / P2 = 77 / 32 / 13`，行级 `LOCKED / OPEN / DEFERRED = 114 / 2 / 6`，行级 OPEN 仍只有 `CMD-004` 与 `VIS-004`。
- 稳定产品决策仍为 69 项；`OPEN-035` 从待决移入已锁定后，已锁定 62 项、待决 7 项。
- R1i Titles / Graphics / Captions 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-035 保持锁定。
- 本文不授权 Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、缓存、Delivery封装、composition、E2b2d2c3f1 或代码实施。
- E、v0.12.2 与 v0.12 继续未完成，尚未进入 v0.12.3。

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### TGC-UC-001 标题与花字样式预设

这是 TGC-REQ-041 的后续扩展，不回写首次 P1 为已支持花字库。
- 对 Title/Lower Third 提供真实可用的命名样式卡片、预览及显式应用；首批复用既有字体、字号、颜色、描边、阴影和间距，不重做文字基础能力。
- 应用只改变声明的样式字段，保留文字内容、对象身份和时间范围；一次事务、一次 Undo。浏览零事务，缺字体或不兼容对象明确提示，不生成隐藏图片替代可编辑文字。
- 内置预设资源须可合法分发并稳定复现；自定义预设保存/资源打包不是首批必需范围。
- 验收：中英文、多行与长文本，Apply/Cancel、Undo/Redo、Save/Reopen、缺字体、真实 Preview/Export。

### TGC-UC-002 文字逐字动画

这是 TGC-REQ-042 的后续 Titles 动画增量；首次 P1 和 Caption 的既有无逐字动画边界保持，本增量先覆盖 Title/Lower Third。
- 提供逐字出现/逐字淡入的受控预设、时长和缓动；文本始终可编辑，不以预渲染图片或多个无归属独立文字对象冒充。
- “字”的分段、空格/换行、组合字符、emoji、双向文字、总时长与已有整体 Fade 的组合规则在实施契约中明确；不按代码单元粗暴切割。
- 文本修改、trim/split、Undo/Redo、Save/Reopen 后可解释；Preview/Export 使用同一逐帧求值和排版结果。
- 验收：中文、组合音标/emoji、多行、零/超长时长拒绝或明确政策、首中末帧像素、随机 seek 与真实导出。

### TGC-UC-003 动态贴纸与 Lottie

后续外部动画资源增量，不改变 TGC-REQ-038/039 的首次 P1 限定，也不声称现有静态 Graphic 已具备该能力。
- 支持受控 Lottie 资源导入/选择、卡片预览、添加、节目时间范围、位置/大小及明确的速度/循环政策；不执行资源内脚本或任意网络代码。
- 实施前评估成熟渲染库并声明支持子集、字体/外部图片依赖、缺失恢复、可移植与资源限制；不支持特性明确拒绝，不静默丢层。
- 资源身份与文件生命周期归 Media，节目对象/时间及可编辑语义归经接受的唯一 owner，Preview/Export 共享实际渲染；具体数据模型待设计，不引入双 owner。
- 验收：合法与不支持 fixture、缺资源、循环边界、速度、快速 seek、透明合成、Undo/Redo、Save/Reopen、真实 Preview/Export；离线不可用与资源限额可解释。
