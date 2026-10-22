# Movix v2 Commands / Keyboard / Accessibility 详细产品需求 v0.1

## 1. 用户会看到什么

这份详细产品需求保留命令入口一致性、当前标签隔离、文本/IME 安全和已交付普通快捷键的产品基线。完整无鼠标主链、辅助技术、非颜色合规、High Contrast、字体/DPI 无障碍投影及真实读屏验收当前不作为产品实现或验收门。

第一代不要求每个按钮都有独立快捷键，也不承诺完整 WCAG、Section 508 或其他正式认证。无障碍专属范围只有在用户再次明确要求后重开；高级专业空间导航继续独立延期。

## 2. 文档状态、目标与非目标

- 状态：**Commands / Keyboard / Accessibility 详细产品需求基线，已于 2026-07-26 通过战略审核。**
- 无障碍延期复审：`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`（2026-08-24）。
- Media Admission同步状态：unverified不再产生全局disabled reason的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；命令删除尚未实施，普通状态标签owner不变，其无障碍验收服从`006N`。
- 战略结果：历史`OPEN-011`复合B/A与`OPEN-080`–`OPEN-083`方案B保留为重开材料；`006N`已将其中无障碍专属部分以及`CMD-004`、`VIS-004`标记为`DEFERRED`。普通命令、现有快捷键、文本/IME安全与当前标签隔离继续适用。
- 编号说明：本文使用连续唯一的`CKA-REQ-###`标识详细产品要求，使用`CKA-SC-###`标识产品验收场景；它们不是新的R0 Requirement。`OPEN-011-A`与`OPEN-011-P`只表示`OPEN-011`内部子轴，不是稳定ID。
- 目标：固定普通命令、文本输入与已交付快捷键的用户可观察基线，并保留`OPEN-011`、`CMD-004`与`VIS-004`的历史无障碍材料，等待用户明确重开。
- 涉及产品领域：Workspace / Project、Media、Timeline、Source / Program Monitoring、AI Editing、Export / Delivery、Titles / Graphics / Captions，以及 Performance 当前保留的 M 基线、DPI、设备无关观察和命令响应边界。
- 依赖边界：本稿只规定产品入口一致性、焦点语境、键盘可达性、非颜色表达、辅助技术暴露和真实窗口验收；各领域继续拥有自己的 Project mutation、history、媒体、transport、任务、错误和 stale 语义。
- 验收目标：当前只验收已交付普通命令、文本输入安全和鼠标工作流；无鼠标全路径、无障碍焦点/状态、辅助技术和真实读屏验收均为`DEFERRED`。

### 2.1 明确非目标

- 不设计 Architecture、ADR、Contract、Project JSON/Core、模块、owner、命令 payload、公共 API、Qt Widget 层级或 composition。
- 不预选 QAction、Router、QAccessible、UI Automation 对象、Qt accessible interface、自动检查库或测试实现。
- 除`006N`明确`REOPEN/SUPERSEDE`的当前无障碍交付效力外，不改写其他详细产品决定，不开始 E2b2d2c3f1、Recovery / Diagnostics 或 Interchange / Extensibility。
- 不授权 UI、代码、测试、benchmark、依赖选择或 Git commit。
- 不把当前 Qt、QAction、菜单、Toolbar、typed dialog、focus observation、Light/Dark theme 或 offscreen 测试提升为产品范围上限或无障碍完成证据。
- 不要求每个按钮、每个 Timeline 对象或每个视觉像素都有独立快捷键或连续语音描述。
- 不在第一代承担多平台同等无障碍矩阵、完整专业 Timeline 空间替代、完整快捷键 profile 交换或正式标准认证。

### 2.2 `REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`

本接受登记正式`REOPEN`历史无障碍交付效力，并`SUPERSEDE`其当前实现和验收门为`DEFERRED`。下列无障碍专属承诺在用户再次明确要求前均不是当前门：无鼠标替代与固定Panel焦点命令、Timeline键盘等价、辅助技术保留组合冲突验收、非颜色合规、可访问名称/角色/值/通知/动作、High Contrast、字体/DPI无障碍投影，以及NVDA/Narrator和正式人工无障碍场景。

| 详细范围 | 当前状态 | 保留的非无障碍语义 |
| --- | --- | --- |
| `CKA-REQ-015`–`CKA-REQ-041` | keyboard-only、专门Tab/focus、固定Panel聚焦、Timeline键盘导航和对应验收为`DEFERRED` | `CKA-REQ-028`涉及的当前标签归属不得被解释为跨标签授权；普通鼠标流程不变 |
| `CKA-REQ-055` | 辅助技术保留组合冲突验收为`DEFERRED` | 平台与IME保留组合仍受文本/IME安全边界保护 |
| `CKA-REQ-058` | 名称和非颜色表达部分为`DEFERRED` | Media/Timeline/Source/Program/track target各自状态owner继续独立 |
| `CKA-REQ-061` | Timeline键盘等价为`DEFERRED` | pointer编辑、既有命令合法性和失败原子性不变 |
| `CKA-REQ-074`–`CKA-REQ-100` | 非颜色合规、辅助技术、High Contrast、无障碍DPI/字体、真实读屏与相关P0/P1分层为`DEFERRED` | 已有可见状态与Qt属性可以保留，但不构成无障碍完成证据 |
| `CKA-SC-001`、`005`、`009`–`011`、`013`、`014` | 其中keyboard-only、非颜色、辅助技术、无障碍DPI/字体和读屏验收部分为`DEFERRED` | `CKA-SC-013`的后台任务归属/stale隔离与`CKA-SC-014`的dirty/Exit业务原子性仍由各自普通owner约束 |

此调整不要求删除已存在的`CommandId`、菜单、普通快捷键、文本/IME安全、鼠标操作、当前标签隔离、正常错误处理或已经可用的Qt属性；也不授权新增无障碍专属`QAction`、accessible action、screen-reader adapter、强制Tab顺序、专门键盘trim/focus、High Contrast主题或无障碍测试。`006C3`与`006M`工作树中未接受的无障碍代码和测试不得作为完成证据，本登记也不删除或修改它们。没有“代码已存在”“自动测试通过”或“平台可用”的自动重开条件。唯一重开条件是用户在UI范围固定后明确要求无障碍需求，并重新确认范围、验收和平台。

### 2.3 当前保留的不变量

下列条目只在不属于2.2延期范围时继续作为当前约束；涉及keyboard-only、非颜色合规、辅助技术、High Contrast或无障碍DPI/字体的文字保留为未来重开材料，不构成当前实现或验收门。

- 菜单、Toolbar、局部按钮、上下文菜单和快捷键只作用于当前前台工程标签；后台标签不得接收 Save、Undo、Redo、Delete、Split、Play 或 Export。
- 焦点只是当前交互上下文，不是 Project、selection、history、playhead、transport 或任务真相。
- 同一产品动作从任一入口进入，都不能绕过 dirty、覆盖确认、stale、错误、媒体可信度、锁定、权限或任务生命周期边界。
- enabled、checked、visible 和 disabled reason 来自同一产品命令语义；控件不可见不赋予快捷键额外权限。
- 文本、路径、搜索、AI 意图、Title、Lower Third、Caption、timecode 和可编辑数值字段优先接收其合法文本操作。
- 键盘操作不创建第二套 Timeline 算法、Project 历史、selection、transport 或 UI 私有 Project 状态。
- selection、primary selection、linked companion、focus、warning、offline、unverified、stale、error、dirty、播放和任务状态不能只靠颜色表达。
- Light/Dark、High Contrast、DPI 和字体放大不改变命令含义、Project、播放位置或任务状态。
- modal 打开、关闭、取消、成功或失败后，焦点返回明确且仍存在的对象；不得落到后台标签或已销毁控件。
- stale 异步结果不得抢走焦点，不得被朗读成当前标签的新结果，也不得让当前命令状态回退。
- offscreen 自动测试、属性扫描或控件存在都不能单独证明真实键盘、视觉或屏幕阅读器路径完成。

## 3. 命令、焦点与无障碍术语

| 术语 | 本稿含义 | 不是 |
| --- | --- | --- |
| 产品命令 | 一个有稳定名称、目标、可用态、禁用原因、确认和结果的用户动作 | 某个按钮、QAction 或快捷键对象 |
| 命令入口 | 菜单、Toolbar、Panel 按钮、上下文菜单或快捷键中的一个入口 | 独立业务语义 |
| 当前标签 | 恰好一个前台工程交互上下文 | 最近运行任务或最近获得焦点的后台标签 |
| Panel 焦点 | 当前标签中接收局部导航或快捷键的区域 | selection、Project owner 或历史 owner |
| 文本焦点 | 正在编辑文本、路径、搜索、时间或数值的上下文 | Timeline / transport 命令授权 |
| primary selection | Timeline 明确选择集合中直接选择或操作保留的主要对象 | 键盘焦点 |
| linked companion | 与 primary 共同高亮、按既有 link 语义共同编辑的对象 | 第二个 primary |
| modal | 必须先完成或取消、并绑定发起标签与事务的交互 | 可以把结果改投当前新标签的全局窗口 |
| 可访问名称/角色/状态/值 | 辅助技术能够理解控件是什么、做什么、当前怎样和数值是多少 | 仅存在 `accessibleName` 属性 |
| 非颜色表达 | 文字、图标形状、边框、图案、位置或声音/朗读等至少一种额外线索 | 换一种颜色 |
| 键盘可完成 | 不接鼠标即可到达、理解、执行、确认、取消和恢复 | 每一步都有专用快捷键 |
| 默认快捷键 | 对高频动作提供直接组合键 | 所有按钮的访问键 |

### 3.1 详细要求编号

下列编号整理历史战略选择授权的要求。`2.2`所列无障碍专属部分当前为`DEFERRED`，不构成实现或验收门；其余普通命令与输入安全语义继续适用。后续章节负责解释用户路径、边界和验收，不因编号新增R0 Requirement、实现机制或平台承诺。

| 详细要求 | 已锁定产品要求 |
| --- | --- |
| CKA-REQ-001 | 同一产品动作从菜单、Toolbar、Panel按钮、上下文菜单或快捷键进入时，使用同一名称、目标、产品语义和结果。 |
| CKA-REQ-002 | 同一动作的enabled、checked、visible与disabled reason由同一当前事实投影；入口不可见不赋予快捷键额外权限。 |
| CKA-REQ-003 | 任一入口都不得绕过dirty、覆盖、stale、lock、媒体可信度、权限、错误或任务生命周期边界。 |
| CKA-REQ-004 | disabled命令保持Project不变，并能通过键盘和辅助技术取得当前标签的简短原因。 |
| CKA-REQ-005 | 同一动作的成功、失败、取消、Details、Retry与返回路径不因入口变化。 |
| CKA-REQ-006 | 图标、短标签、tooltip或hover均不得成为动作完整名称、目标、关键状态或说明的唯一来源。 |
| CKA-REQ-007 | 全局命令、菜单、Toolbar和快捷键只作用于当前前台工程标签，后台标签不得接收命令。 |
| CKA-REQ-008 | modal打开时只允许modal自身导航、确认、取消、帮助和系统保留行为。 |
| CKA-REQ-009 | 文本或IME语境优先于Timeline、transport、Panel和危险全局命令。 |
| CKA-REQ-010 | 焦点只解释当前交互上下文，不成为Project、selection、history、playhead、transport或任务真相。 |
| CKA-REQ-011 | 目标明确的Panel或Monitor局部命令只作用于该目标；目标不明时拒绝并给出聚焦指引。 |
| CKA-REQ-012 | 标签、Project、任务、媒体、modal或焦点变化后，全部命令入口从当前标签fresh事实重新投影。 |
| CKA-REQ-013 | 旧标签、已关闭对象或stale异步结果不得继续命令、抢焦点、回退当前状态或冒充当前结果。 |
| CKA-REQ-014 | 在 A 基础专业规模软建议下，命令输入接受和状态/禁用原因反馈必须可观察；输入接受、前台完成和后台终态分开，不采用固定数值 SLA。 |
| CKA-REQ-015 | 鼠标断开时，用户能在Welcome完成New/Open、取消和成功进入前台工程标签。 |
| CKA-REQ-016 | 鼠标断开时，用户能定位、切换、识别dirty/任务状态并关闭多个工程标签。 |
| CKA-REQ-017 | 鼠标断开时，用户能完成多文件Import、逐项检查、失败项排除、Stream选择、确认或取消。 |
| CKA-REQ-018 | 鼠标断开时，用户能选择Media、送入Source、设置range、检查target/patch并执行已交付Add/Append/Insert/Overwrite。 |
| CKA-REQ-019 | 鼠标断开时，用户能完成Timeline选择、对象导航、playhead、zoom/Fit、基础编辑、snapping、marker与Undo/Redo。 |
| CKA-REQ-020 | 鼠标断开时，用户能分别聚焦Source和Program，完成Play/Pause、seek、回到开头、逐帧及Source In/Out。 |
| CKA-REQ-021 | 鼠标断开时，用户能完成Save、Save As、独立覆盖确认、保存错误恢复与dirty关闭。 |
| CKA-REQ-022 | 鼠标断开时，用户能输入AI意图、检查scope、审阅候选、Accept/Reject/Partial Accept并安全处理stale。 |
| CKA-REQ-023 | 鼠标断开时，用户能完成Export目标与覆盖、启动、状态查看、Cancel、terminal结果、report和Open Output。 |
| CKA-REQ-024 | 鼠标断开时，用户能进入错误Details、选择准确恢复动作并返回编辑。 |
| CKA-REQ-025 | 鼠标断开时，用户能在Exit汇总中逐标签处理多dirty工程和active任务，且可整体Cancel。 |
| CKA-REQ-026 | 键盘可完成表示可到达、理解、执行、确认、取消和恢复，不要求每个按钮都有独立快捷键。 |
| CKA-REQ-027 | 低频、破坏性或参数化动作可以只通过稳定菜单、Panel、列表和确认路径完成。 |
| CKA-REQ-028 | 当前标签的前台选中与应用键盘焦点分开表达；全局命令仍只属于前台标签。 |
| CKA-REQ-029 | 切换标签优先恢复该标签最近仍合法的焦点区域；首次进入或旧对象失效时使用稳定起点。 |
| CKA-REQ-030 | Tab/Shift+Tab按视觉和任务顺序在可交互组间移动，不进入隐藏、disabled或后台控件。 |
| CKA-REQ-031 | 列表、树、表格、Timeline和候选变化组使用复合区域内部导航，Tab用于进入或退出主要控制组。 |
| CKA-REQ-032 | 已交付且可见的Media、Source、Program、Timeline、AI和Export等主要区域提供固定聚焦命令。 |
| CKA-REQ-033 | Panel聚焦命令只移动当前标签焦点，不改变selection、Project、playhead、transport或用户工作区拓扑。 |
| CKA-REQ-034 | Timeline可在轨头、轨道内容、标尺/playhead、合法对象和所选对象属性间可预测导航。 |
| CKA-REQ-035 | Timeline导航可定位primary selection，建立单选/多选/范围选择，并识别linked companion。 |
| CKA-REQ-036 | Timeline对象按需暴露名称/类型、轨道、时间、媒体状态及与当前动作相关的lock/sync/target状态。 |
| CKA-REQ-037 | modal初始焦点落到合理输入或最安全动作；焦点循环不逃到主窗口或后台标签。 |
| CKA-REQ-038 | modal取消、成功和失败分别返回发起对象、结果观察区或需修正字段/错误摘要。 |
| CKA-REQ-039 | 原焦点对象失效时，按同事务合理控件、所属Panel入口、当前标签编辑起点、当前标签、Welcome主动作顺序安全fallback。 |
| CKA-REQ-040 | 焦点指示与selection、primary selection和hover可区分，并具有不依赖颜色的轮廓、形状或位置变化。 |
| CKA-REQ-041 | 滚动容器保持焦点对象可见，不因自动滚动改变Timeline zoom、Project或播放位置。 |
| CKA-REQ-042 | P0提供经过主平台、键盘布局、中文输入法、系统保留键与辅助技术冲突验证的一套固定默认快捷键。 |
| CKA-REQ-043 | 默认快捷键覆盖文档、当前标签Undo/Redo、基础Timeline工具、Source到Timeline、Playback/逐帧、zoom/Fit/snapping/marker和主要Panel聚焦能力族。 |
| CKA-REQ-044 | 具体物理映射遵守平台标准文档键优先；单字母Timeline/Playback键只在非文本语境生效。 |
| CKA-REQ-045 | 同一组合不得在同一上下文绑定两个动作，菜单和帮助显示的快捷键必须与实际行为一致。 |
| CKA-REQ-046 | P0不提供快捷键修改；首次P1提供受控修改、即时冲突检测、占用定位、清除与恢复默认。 |
| CKA-REQ-047 | 快捷键profile导入/导出、多套映射与用户自定义Panel导航拓扑延期。 |
| CKA-REQ-048 | 路径、搜索、AI意图、Title/Lower Third、Caption/SRT、timecode、数值字段及原生输入对话框均为文本优先区域。 |
| CKA-REQ-049 | 文本焦点下，可打印字符、Space、Backspace、Delete、方向键、Home/End、选择、剪切复制粘贴、文本本地Undo/Redo和合法提交由文本控件优先处理。 |
| CKA-REQ-050 | 文本焦点下抑制Timeline Delete/Split/工具、marker、snapping、zoom及Monitor播放/逐帧等单键或局部命令。 |
| CKA-REQ-051 | Project Undo/Redo不得抢走未提交文本的本地Undo/Redo；持久文本提交成功后才进入当前标签历史。 |
| CKA-REQ-052 | Save/Close/Exit遇到未提交文本时，先走明确提交、校验或放弃流程，不静默丢弃草稿。 |
| CKA-REQ-053 | IME composition期间，组成键、候选键、Space、Enter、方向、数字和修饰组合不得泄漏为Movix命令。 |
| CKA-REQ-054 | 中文输入法、中英文切换、全/半角、候选翻页和常见中文标点在AI、Title和Caption真实长文本场景验收。 |
| CKA-REQ-055 | 应用不得占用平台、输入法或辅助技术保留组合；冲突时调整Movix默认键。 |
| CKA-REQ-056 | Play/Pause、Delete、Split、marker、Accept、Export Start/Cancel等离散或破坏性命令忽略自动重复，一次按下只提交一次。 |
| CKA-REQ-057 | 允许重复的逐帧、列表导航和受控seek必须限速、latest-wins，并在释放、焦点/标签变化、modal或失焦时停止。 |
| CKA-REQ-058 | Media selection、Timeline selection、Source range、Program playhead和track target可并存，并分别具有名称和非颜色表达。 |
| CKA-REQ-059 | Delete只在Timeline非文本焦点删除明确Timeline selection；无selection不以playhead猜对象，Media焦点不删除Clip。 |
| CKA-REQ-060 | Split只作用于明确selection和frame-aligned playhead，并服从lock、link和失败原子性。 |
| CKA-REQ-061 | Timeline键盘等价范围包含基础结构编辑、track target/patch/lock、marker、snapping、Fit及精确时间/数值输入。 |
| CKA-REQ-062 | 高级修剪、关键帧、mask、曲线、复杂空间编辑、波形逐点浏览和完整多机位空间控制延期。 |
| CKA-REQ-063 | Import review逐项可读文件名、阶段、Stream、warning/error、排除状态和可用动作；键盘路径不自动猜第一流。 |
| CKA-REQ-064 | Media多选只建立选择集合，不自动批量Add或提交；确认有效集合仍遵守既有原子边界。 |
| CKA-REQ-065 | Source与Program分别暴露名称、对象、位置/range、transport、画面状态和错误；一个Monitor更新不覆盖另一个。 |
| CKA-REQ-066 | 全局transport仅在明确Monitor焦点或显式目标下执行，目标不明时不默认Program。 |
| CKA-REQ-067 | timecode输入不触发播放/逐帧，提交合法值后才seek；buffering、seeking、playing、paused、ended、gap、audio-only和error可区分。 |
| CKA-REQ-068 | Save、覆盖、Stream、dirty/Exit、AI授权/Accept和Export对话显示发起标签、对象与影响。 |
| CKA-REQ-069 | Enter只执行当前明确、安全且enabled的默认动作；危险动作不得因默认焦点或连发直接提交，Escape按当前层级取消。 |
| CKA-REQ-070 | 错误说明发生了什么、影响什么、Project是否变化和可做什么，并保留各领域准确的恢复动作名称。 |
| CKA-REQ-071 | 任务至少区分请求已接受、排队/准备、运行、cancel requested/cancelling、真实terminal、failed和stale。 |
| CKA-REQ-072 | 当前标签关键错误、确认和关键任务阶段可通知；高频progress不连续抢读。 |
| CKA-REQ-073 | 后台通知带工程名且不夺焦点；stale结果不作为当前标签成功朗读。 |
| CKA-REQ-074 | selection、primary selection、linked companion和focus分别具有文字、形状、边框、图案或可访问状态等非颜色线索。 |
| CKA-REQ-075 | disabled及disabled reason、warning、error、offline、unverified、changed和stale不得只靠颜色或hover表达。 |
| CKA-REQ-076 | playing、paused、buffering、seeking、cancel requested、terminal、dirty与保存阶段具有文字或等价非颜色状态。 |
| CKA-REQ-077 | original/proxy来源及active/background任务归属以badge、文字、工程名和任务类型表达，不靠画质或颜色猜测。 |
| CKA-REQ-078 | 长中英文工程、文件、轨道、Clip、Title、Caption和输出名称即使视觉截断，也能用键盘或辅助技术取得完整名称。 |
| CKA-REQ-079 | Light、Dark、Windows High Contrast、100%–200%DPI、系统字体放大及1024×680下，焦点、关键文字和动作保持可见可读。 |
| CKA-REQ-080 | 主题、High Contrast、DPI与字体变化不得改变命令含义、Project、selection、播放位置或任务状态。 |
| CKA-REQ-081 | 次要区域可以滚动，但不得缩小字体换空间；关键按钮和状态不得无替代地截断。 |
| CKA-REQ-082 | 关键P0控件向辅助技术暴露可理解名称、角色、enabled/checked/selected等状态、必要值、错误与disabled reason。 |
| CKA-REQ-083 | 关键P0路径在Windows真实产品窗口中由NVDA详细操作验收，并由Narrator执行基础smoke。 |
| CKA-REQ-084 | 工程标签、Import、Media、Timeline、Source/Program、AI、Export和modal均在其P0路径暴露完成任务所需语义。 |
| CKA-REQ-085 | 焦点、selection、提交结果、阻塞错误和关键任务阶段可准确通知；连续playhead、meter、scope和progress不得逐帧朗读。 |
| CKA-REQ-086 | 已锁定AUD-001/OPEN-036的Track与master/program meter提供按需当前或近期峰值、过载标记或等价关键摘要。 |
| CKA-REQ-087 | 只有在OPEN-037锁定的Color scopes真实交付时，首次P1才提供经Color领域评审的scope关键摘要。 |
| CKA-REQ-088 | meter/scope数值含义、单位、时间窗口、freshness和刷新政策继续由Audio/Color后续Product/Contract拥有。 |
| CKA-REQ-089 | 第一代不承诺waveform、filmstrip、Preview画面、画布构图或复杂scope的逐像素、逐点或完整非视觉探索。 |
| CKA-REQ-090 | 第一代不承诺正式WCAG、Section 508或其他认证，不使用“完全无障碍”宣传。 |
| CKA-REQ-091 | Windows真实产品窗口是本领域唯一主验收平台；准确OS版本与正式支持矩阵继续由REL-002决定。 |
| CKA-REQ-092 | 主平台验收覆盖US English键盘布局、中文输入法与英文输入、Light/Dark、High Contrast、100/150/200%DPI、字体放大和最小窗口。 |
| CKA-REQ-093 | 鼠标断开后，使用真实主窗口、真实modal、真实标签切换和真实任务状态完成全部关键主路径。 |
| CKA-REQ-094 | 自动逻辑检查只证明语义与状态规则，offscreen只证明有限接线，属性检查只证明暴露存在，均不能替代真实键盘、视觉或读屏验收。 |
| CKA-REQ-095 | 人工验收记录应用版本、OS build、辅助技术版本、显示/DPI、主题、字体、键盘/IME、工程、逐路径结果与已知限制。 |
| CKA-REQ-096 | 任一关键路径需要鼠标补救、焦点丢失、状态只靠颜色或NVDA无法执行时，不得用自动检查结果替代。 |
| CKA-REQ-097 | P0范围为关键路径键盘可完成、明确焦点与恢复、文本/IME安全、固定默认快捷键、非颜色表达、关键语义暴露及Windows真实验收。 |
| CKA-REQ-098 | 首次P1范围为受控快捷键修改/冲突/恢复、更丰富辅助摘要，以及Color scopes真实交付后的经评审关键摘要。 |
| CKA-REQ-099 | P2范围包括完整快捷键profile交换、多平台同等辅助技术矩阵、高级空间替代、复杂视觉探索和正式认证项目。 |
| CKA-REQ-100 | 未交付P1/P2能力不得以永久disabled入口、空设置页、假profile或无障碍完成宣传出现在产品表面。 |

## 4. 命令入口和当前标签作用域

### 4.1 同一动作只有一份产品语义

对同一产品动作，产品实际提供的所有入口必须共同投影：

- 同一用户可理解名称和必要的对象/标签消歧；
- 同一 enabled、checked、visible 状态和 disabled reason；
- 同一当前标签、当前 Sequence、当前 Panel 或当前 Monitor 目标；
- 同一 dirty、覆盖、stale、lock、媒体可信度、权限和任务 gate；
- 同一成功、失败、取消、Details、Retry 或返回路径；
  - 同一输入接受与 fresh 状态反馈观察边界；不在本稿另设固定数值。

该一致性约束只覆盖产品实际存在的入口；不要求每个动作同时拥有菜单、Toolbar、Panel按钮、上下文菜单和快捷键。某类入口被隐藏或移除不赋予快捷键额外权限，仍存在的入口也不得因此获得独立的命令语义。

入口可以因空间不同使用短标签或图标，但完整名称、目标和状态必须可发现；图标、tooltip 或 hover 不能成为唯一说明。上下文菜单只能缩短定位路径，不能扩大命令权限。快捷键尝试 disabled 命令时，保持 Project 不变，并按 `CMD-003` 给出当前标签的简短非模态原因。

### 4.2 作用域优先级

一次命令触发按以下用户语境解释：

1. modal 打开时，只允许 modal 自身导航、确认、取消、帮助和系统保留行为；
2. 文本或 IME 正在输入时，优先处理文本编辑与输入法；
3. 当前标签中有明确 Panel / Monitor 焦点时，解释对应局部命令；
4. 焦点无关的文档命令与单一线性 Undo/Redo仍只作用当前标签；
5. 需要明确目标但当前目标不明时拒绝，并说明如何聚焦或选择；不得默认使用 Program、最近标签或后台任务。

焦点变化不清空 Media selection、Timeline selection、Source range、Program playhead 或 track target。它只改变接下来局部快捷键的解释。

### 4.3 fresh 状态

- 标签切换、任务 terminal、媒体状态变化、Project mutation、Undo/Redo、modal 关闭或焦点切换后，入口状态必须从当前标签 fresh 事实重新投影。
- 快速切换时，旧标签的 key repeat、drag、dialog、frame、error、progress 或完成通知不能继续执行或夺取当前焦点。
- 后台任务完成可以在所属标签产生带工程名的摘要，但不自动聚焦 Panel，不把当前屏幕阅读器上下文切到后台标签。
- Performance 的旧 R/A/B 数值响应目标已由 006A 撤销。菜单、Toolbar、快捷键的状态或禁用原因反馈仍须在正确对象和当前标签上可观察，并与前台完成、后台 terminal 分开；本稿不设固定数值 SLA。

## 5. 第一代键盘主路径

本节区分三类能力：

- **键盘可完成**：必须无需鼠标完成整条路径。
- **默认快捷键直接执行**：高频动作应有默认快捷键，具体物理按键需在所选主平台完成冲突验证。
- **导航可完成、无专用快捷键**：可用 Tab、方向键、菜单、列表或命令面板完成，不要求单独快捷键。

### 5.1 主路径清单

| 路径 | 仅键盘逐步验收 | 默认快捷键覆盖 | 可无专用快捷键的步骤 |
| --- | --- | --- | --- |
| Welcome New/Open | 聚焦 New 或 Open；进入目标/文件选择；取消保持 Welcome；成功后进入新前台标签 | New、Open | 浏览目录、选择文件、节目设置字段、覆盖确认 |
| 多工程标签 | 定位标签条或完整标签列表；切换 A/B；读出工程名、dirty、任务/attention；关闭当前标签并处理确认 | 下一/上一标签、关闭当前标签 | 溢出列表、标签重排 |
| Import review | 从当前标签打开 Import；选择单/多文件；逐项浏览 checking/warning/failed；排除失败项；展开并确认 Stream；查看摘要；提交或取消 | 打开 Import 可进入默认映射候选；不要求每个 review 动作有快捷键 | 文件选择、逐项详情、Stream选择、排除、Recheck、确认提交 |
| Media 到 Sequence | 在 Media 列表单选/多选并读状态；查看详情；把明确 Asset/Stream 送入 Source；设置 range；确认 target/patch 摘要；执行 Add/Append/Insert/Overwrite | 高频 Add/Append/Insert/Overwrite、Source In/Out | Media详情、多选、Stream/target/patch选择 |
| Timeline 基础编辑 | 聚焦 Timeline；在轨道/Clip间导航；建立 primary/multi-selection并识别 linked companion；移动 playhead；zoom/Fit；move、双向trim、blade/split、delete；开关 snapping；添加/编辑 marker；Undo/Redo | Undo/Redo、Delete、Split、选择/Blade工具、zoom、Fit、snapping、marker，以及已锁定专业基础编辑直接入口 | 轨道创建/命名/重排、target/patch/lock、精确属性输入、影响确认 |
| Source / Program Monitor | 明确聚焦 Source 或 Program；读出各自对象、位置、状态；Play/Pause、seek、Go to Start、Previous/Next Frame；Source 设置/清除 In/Out；两个 Monitor 目标不混淆 | Play/Pause、Previous/Next Frame、Go to Start、Source Set In/Out，以及固定Source/Program聚焦命令 | timecode输入、Clear Range、Retry/Details、Monitor窄布局切换 |
| Save / Save As / dirty | Save当前标签；Save As选择新目标并独立覆盖确认；Save失败后读原因、重试或返回；关闭dirty标签处理Save/Discard/Cancel | Save、Save As、关闭当前标签 | 路径选择、覆盖、错误详情、dirty三分支 |
| AI 意图与候选 | 聚焦AI输入；输入自然语言；检查并修改scope/约束；Submit；浏览状态和候选影响；在隔离Preview审阅；Accept All、Reject或选择依赖闭合组Partial Accept；stale时不能误应用 | 聚焦AI Panel可进入默认候选；不要求Accept/Reject各自独立全局快捷键 | scope字段、候选变化组、授权、Details、Accept/Reject确认 |
| Export / Delivery | 打开当前标签Export Panel；检查冻结标签/Sequence/画布/范围/设置；选择准确目标；单独处理覆盖；启动；读取preflight/running/cancelling/terminal；Cancel；成功后定位Open Output | 打开Export Panel、提交/取消可以有Panel内访问键；不要求每项设置有全局快捷键 | 目标、preset/设置、覆盖、状态详情、报告、Open Output |
| 错误恢复 | 从局部错误或非模态摘要进入Details；读发生了什么、影响什么、Project是否变化和可用动作；执行准确Retry/Relink/Save As/返回 | 不要求错误动作具有全局快捷键 | Details、恢复动作列表、复制摘要 |
| 多dirty Exit | 从菜单、窗口关闭或系统命令进入同一汇总；逐标签读名称/路径/dirty/任务；逐项选Save/Discard；任一失败保持相应标签；可Cancel整体退出 | 应用Exit沿用平台标准入口 | 汇总列表逐项决定、失败详情、等待/取消active任务 |

### 5.2 “键盘可完成”不等于“每个动作有快捷键”

- 低频、破坏性、需要摘要或参数的动作优先通过菜单、Panel、列表和确认完成。
- 单个按钮没有专用快捷键不构成失败，只要能按稳定顺序到达、名称清楚、状态可读并能执行或取消。
- Timeline 不允许用数百次 Tab 穿过每个 Clip。Timeline 内部使用区域导航、轨道/对象导航、selection 与精确字段；普通 Tab 用于离开或进入主要控制组。
- 同一个默认快捷键不能根据不可见历史随机控制 Source 或 Program；Monitor目标必须来自当前明确焦点或显式目标。

## 6. 焦点模型与恢复

### 6.1 当前标签与应用级焦点

- 工程标签的“前台选中”与键盘焦点分开表达。应用焦点可以在菜单、标签条、当前标签Panel或modal，但全局命令仍只属于当前前台标签。
- 切换到新标签后，优先恢复该标签最近仍合法的焦点区域；恢复前先完成当前标签身份与命令状态切换。
- 首次进入标签或旧焦点不存在时，落到稳定的编辑工作区起点，而不是任意第一个工具栏按钮。
- 切到后台不清除该标签最近合法的 selection、playhead、range 或Panel状态；切回后恢复也不等于自动执行命令。

### 6.2 Panel 边界

Media、Timeline、Source、Program、AI、Titles/Captions文本编辑、Export 与 modal 各自形成清楚的焦点区域：

- `Tab` / `Shift+Tab` 在当前区域的可交互组间按视觉和任务顺序前后移动，不进入隐藏、disabled 或后台控件。
- 列表、树、表格、Timeline和候选变化组内部用方向键或区域约定导航；Tab退出该复合区域。
- 宽窗口Source/Program并列与窄窗口切换布局保持相同语义顺序；不可见Monitor不因保留状态而接收按键。
- hover不能成为显示关键操作、disabled reason、完整名称、错误或状态详情的唯一方式。
- 固定Panel聚焦命令只把焦点移到当前标签已交付且可见的对应区域，不改变selection、Project、playhead或transport。

### 6.3 Timeline 内部导航

第一代键盘Timeline等价路径至少需要：

- 在轨头、轨道内容、标尺/playhead和所选对象属性之间可预测切换；
- 按轨道顺序和节目时间导航合法可见对象，并能定位当前 primary selection；
- 建立单选、修饰多选和可理解范围选择，明确朗读 primary 与 linked companion；
- 读出对象名称/类型、轨道、开始、结束/时长、媒体可用性、lock/sync/target等与当前动作相关状态；
- 通过精确数值输入或稳定步进移动playhead和执行所选范围内已交付编辑；
- 导航不自动seek、选择不自动改Source range、焦点不改Undo顺序。

高级自由空间探索、波形逐点浏览、曲线、Bezier、复杂mask、完整多机位空间控制和高级修剪等价路径不自动进入第一代。

### 6.4 modal 与焦点恢复

- modal 打开时，初始焦点落在标题/说明之后第一个合理输入或最安全动作；危险确认不因默认焦点和Enter连发直接执行。
- modal 内焦点循环不能逃到后台标签或主窗口；窗口仍可显示发起工程名和事务对象。
- 取消返回发起对象或发起按钮；成功返回能观察结果的区域；失败返回错误摘要或第一个需修正字段。
- 如果原对象被删除、Panel关闭或结果stale，按以下安全fallback恢复：同一事务仍存在的最近合理控件 -> 所属Panel的稳定入口/主动作 -> 当前标签编辑工作区起点 -> 当前标签本身；无标签时回Welcome主动作。
- 任何fallback都必须先验证对象仍属于当前前台标签；不得恢复到已销毁控件、后台标签或旧候选。
- stale后台结果不抢焦点，不打开modal，不朗读成当前标签结果。

### 6.5 焦点指示

- 焦点具有不依赖颜色的可见轮廓、形状或位置变化，并与selection、primary selection和hover可区分。
- Light、Dark、Windows High Contrast、100%–200% DPI、系统字体放大和1024×680最小窗口下，焦点不被裁切、遮挡或缩到不可辨识。
- 滚动容器中的焦点对象保持可见；若自动最小滚动，不能改变Timeline zoom、Project或播放位置。

## 7. 默认快捷键能力族

本基线决定“哪些动作应有默认直接入口”，不把尚未完成真实冲突验证的具体物理组合写成稳定合同。最终组合必须在主平台、不同键盘布局、中文输入法、系统保留键和常用辅助技术下验证。

| 能力族 | 第一代默认直接入口 | 不自动纳入 |
| --- | --- | --- |
| 文档 | New、Open、Close Current Tab、Save、Save As、Exit、下一/上一标签 | 每个dirty分支独立全局键 |
| 历史 | 当前标签单一线性Undo、Redo | 按Panel分栈或焦点敏感Undo |
| Timeline工具 | Selection、Blade/Split、Delete、基础Move/Trim提交或精确调整 | 高级ripple/roll/slip/slide若尚未交付 |
| Clip 复制 | 当前标签 Timeline 内的 Copy、Paste、Duplicate（`Ctrl+C` / `Ctrl+V` / `Ctrl+D`，仅在 Timeline 焦点且非文本输入时生效） | 跨标签/跨工程粘贴、系统剪贴板交换、Paste Attributes |
| Source到Timeline | Source Set In/Out、Append、Insert、Overwrite | 自动猜range、target或patch |
| Playback | 明确目标Monitor的Play/Pause、Go to Start、Previous/Next Frame、受控seek | 目标不明时默认Program；未交付的J/K/L变速或audio jog |
| Timeline导航 | zoom in/out、Fit Sequence、Fit Selection、snapping toggle、marker add | 通过普通滚轮无提示劫持zoom |
| Panel定位 | 为已交付且可见的Media、Source、Program、Timeline、AI、Export等主要区域提供固定聚焦命令 | 用户自定义导航拓扑 |

物理映射设计必须保持：平台标准文档键优先；单字母Timeline/Playback键只在非文本语境生效；同一组合不能在同一上下文绑定两个动作；显示在菜单和帮助中的快捷键与实际行为一致。

## 8. 文本输入、输入法和冲突

### 8.1 必须优先接收文本的区域

路径输入、搜索、AI意图、Title/Lower Third、Caption cue、SRT候选文本、timecode、可编辑数值字段和原生文件/输入对话框都属于文本优先区域。

文本焦点下：

- 可打印字符、Space、Backspace、Delete、方向键、Home/End、选择、复制/剪切/粘贴、文本本地Undo/Redo和控件合法的换行/提交由文本控件优先处理；
- Timeline Delete/Split/工具切换、marker、snapping、zoom、Monitor Play/Pause/逐帧等单键或局部命令必须被抑制；
- Project Undo/Redo不得抢走未提交文本的本地Undo/Redo；文本提交成功后，该持久mutation再进入当前标签单一线性历史；
- 文档Save/Close/Exit若可能丢弃或提交草稿，必须先按该字段的明确提交/校验/放弃流程处理，不能静默丢草稿后继续；
- modal打开时，主窗口和Timeline快捷键全部抑制，只保留modal自身行为和平台系统保留键。

### 8.2 中文输入法与组合输入

- IME composition开始到提交/取消期间，不把组成键、候选选择键、Space、Enter、方向键、数字或修饰组合分发为Timeline、transport、Panel或文档命令。
- composition结束后才依据当前fresh焦点解释下一次完整按键；候选窗口出现或消失不改变前台标签。
- 中英文切换、全角/半角、候选翻页和常见中文标点必须在AI、Title与Caption长文本场景真实验收。
- 应用不得占用平台/输入法保留组合；冲突时调整Movix默认键，不要求用户关闭输入法。

### 8.3 重复、长按与焦点切换

- Play/Pause、Delete、Split、marker创建、Accept、Export Start/Cancel等离散或破坏性命令一次物理按下只提交一次；忽略自动重复。
- frame step、列表导航和受控seek可以允许按键重复，但重复必须限速、latest-wins，并在按键释放、焦点变化、modal打开或标签切换时立即停止。
- 修饰键先释放、组合不完整或窗口失焦时不得补执行命令。
- Space长按不得反复切换播放；焦点从Monitor切到文本或后台标签时，未完成的按键序列不得继续。

## 9. Timeline、Media 与 Monitor 键盘交互

### 9.1 Selection 与 focus 并存

- Media selection、Timeline selection、Source range、Program playhead与track target可以同时存在，各自有标签和非颜色表达。
- `Delete`只在Timeline非文本焦点下删除明确Timeline selection；Media焦点下不得删除Clip。
- Media首次P1 Asset removal未交付时，不显示误导性可用入口；交付后仍需影响检查，不级联删除Clip。
- Timeline无selection时，不以playhead猜Delete对象；Split只作用selected Clip与frame-aligned playhead，并服从lock、link和原子边界。
- linked companion共同高亮和共同动作范围必须在执行前可读；不能视觉上只选一个、执行时暗改两个。

### 9.2 Media与Import review

- Import review每行的文件名、阶段、Stream、warning/error、排除状态和可用动作可由键盘逐项读取。
- Stream选择明确全局index/kind/可用ID与专业摘要；推荐/预选仍须用户确认，不能因键盘路径退化为自动第一流。
- 多选只建立选择集合，不自动批量Add或提交；确认的有效集合仍整体原子。
- offline、unverified、changed、unbound、decode failure等状态必须有文字/图标并可进入Details，不依赖hover。

### 9.3 Source / Program

- 局部transport按钮天然以自身Monitor为目标；全局快捷键只在明确Monitor焦点或显式目标下执行。
- Source和Program各自名称、对象、位置、range、transport、画面状态和错误可读；一个Monitor更新不覆盖另一个。
- 目标不明时拒绝快捷键并提示聚焦Source或Program，不默认控制Program。
- timecode输入焦点下不触发播放或逐帧；提交合法值后才产生seek。
- buffering、seeking、playing、paused、ended、gap、audio-only和error分别表达，不能只用按钮图标或画面颜色推断。

## 10. Dialog、错误和任务状态

- Save/Save As、覆盖、Stream确认、dirty关闭、Exit汇总、AI授权/Accept、Export目标/覆盖等对话必须显示发起标签、对象和影响。
- Enter只执行当前明确、安全且enabled的默认动作；破坏性或不可逆动作在可能误触的场景不得仅靠默认焦点提交。Escape按当前层级取消，保持Project和任务边界。
- 错误说明“发生了什么、影响什么、Project是否变化、当前能做什么”；Details、Retry、Recheck、Relink、Replace、Save As、Regenerate、Return等名称保持领域差异。
- disabled命令的原因可由键盘和辅助技术取得；不可只放在hover tooltip。快捷键尝试时可用非模态状态反馈，不反复弹窗。
- 任务状态至少区分请求已接受、排队/准备、运行、cancel requested/cancelling、真实terminal、failed和stale；spinner不能冒充完成。
- 当前标签相关的重要错误、确认和terminal变化可以按所选辅助技术深度通知；高频progress不连续抢读。后台标签通知带工程名且不夺焦点，stale结果不作为当前成功朗读。

## 11. 非颜色表达、主题、DPI和字体

| 信息 | 除颜色外至少需要的表达 |
| --- | --- |
| selection | 清楚轮廓/底纹图案或选择标记，并有可访问选中状态 |
| primary selection | 比普通selection多一层明确边框、标记或“主要选择”文字/状态 |
| linked companion | link图标、连接标记或关系文字；与primary身份区分 |
| focus | 独立焦点轮廓/插入点/区域标题状态，不与selection或hover混淆 |
| disabled | 控件不可用状态、必要文字或图标，并能取得disabled reason |
| warning / error | 不同图标形状、明确等级文字、摘要与Details |
| offline / unverified / changed / stale | 可辨识文字badge或状态标签；不能统称“素材错误” |
| playing / paused / buffering / seeking | 文字状态和不同图标/动效；动效停止不改变真实状态 |
| cancel requested / terminal | 明确“正在取消”与“已取消/失败/成功”，不以spinner消失猜测 |
| dirty / saved / saving / failed | 标签`*`或等价标记、文字/可访问状态和真实保存阶段 |
| proxy / original | 明确来源badge/文字；不能只用画质或颜色猜测 |
| active / background task | 工程名、任务类型和所属标签；后台进度不冒充前台任务 |

长中英文工程、文件、轨道、Clip、Title、Caption和输出名称必须保留可区分部分；视觉截断时可通过键盘Details、辅助文字或完整名称读取，tooltip只作为补充。关键按钮文本不能在1024×680最小窗口、系统字体放大或200% DPI下被无替代地截断；次要区域可滚动，不缩小字体换空间。

历史无障碍视觉矩阵至少组合Light/Dark、Windows High Contrast、100%/150%/200%DPI、系统字体放大、1920×1080与2560×1440工作区，以及1024×680最小窗口；该矩阵已由`006N`标记为`DEFERRED`，当前不得据此启动无障碍验收。普通Light/Dark、logical-DPI和最小窗口布局继续由Desktop Editor Requirements的非无障碍视觉范围拥有。

## 12. 辅助技术历史材料（`DEFERRED`）

本节保留用户重开时的候选范围；`2.2`已`SUPERSEDE`其作为当前实现或验收门的效力。

### 12.1 已锁定深度

第15节保留A/B/C历史取舍。`OPEN-011-A`已锁定B：键盘、焦点、文本输入安全和非颜色表达是第一代共同下限，并增加关键控件语义暴露和关键P0路径真实屏幕阅读器操作。

所选B档要求关键P0路径至少暴露：

- Welcome New/Open、工程标签名称/选中/dirty/任务状态；
- 菜单、Toolbar、Panel按钮的名称、角色、enabled/checked和必要disabled reason；
- Import review文件行、Stream选项、阶段、warning/error及确认结果；
- Media列表项名称、选中、online/offline/unverified等状态；
- Timeline当前轨道、primary selection、linked companion、Clip名称/类型/时间、playhead及相关lock/target状态，并提供受控键盘等价编辑路径；
- Source/Program名称、对象、位置/range、transport状态、按钮和错误；
- AI输入、scope摘要、候选变化组、Accept/Reject状态与stale阻塞；
- Export设置/目标、覆盖、任务阶段/progress、Cancel、terminal和Open Output；
- modal标题、说明、字段错误、默认/取消动作，以及焦点恢复结果。

变化通知遵守“少而准确”：焦点对象、selection、提交结果、阻塞错误和关键任务阶段可通知；连续playhead、meter、scope和progress不逐帧朗读，改为按需查询、节流摘要或terminal通知。

### 12.2 复杂视觉信息边界

- P0音频meter若作为发现过载的必要信息，至少提供按需读取的当前/近期峰值、过载标记或等价关键摘要；不要求连续逐采样朗读。
- 首次P1 Color scopes真实交付时，提供经Color领域评审的关键数值/状态摘要；本稿不提前交付scope，也不把摘要冒充完整图形探索。
- waveform、filmstrip、Preview画面、画布构图和复杂scope不在第一代承诺逐像素或逐点语音等价。重要错误、无输入、gap、offline、unverified和节目边界仍须文字化。
- 高级Timeline空间导航、复杂效果mask、曲线、关键帧速度图、多机位和专业听打替代进入P2或独立后续评审。

### 12.3 标准符合性

第一代可以借鉴WCAG等原则，但本稿不承诺完整WCAG、Section 508或其他认证，也不使用“完全无障碍”宣传。正式符合性目标需要独立范围、审计、平台矩阵、缺陷治理和发布证据，属于第15节C档/P2方向。

## 13. 无障碍验收历史材料（`DEFERRED`）

本节仅保留未来重开时的候选平台与证据方法；不得据此启动无障碍 smoke、测试或实现。

### 13.1 已锁定主验收矩阵

- 主平台：Windows真实桌面窗口；具体正式支持版本仍由`REL-002`决定，每次验收记录准确OS build、语言、DPI和显示配置。
- 屏幕阅读器：NVDA作为关键P0路径的主要人工验收工具；Windows Narrator做系统内置工具smoke。两者都在同一Windows平台，不扩张为第二OS正式支持。
- 输入：US English键盘布局、中文输入法与英文输入；覆盖IME composition、候选选择、全角/半角和中英文切换。
- 视觉：Light、Dark、Windows High Contrast、100%/150%/200% DPI、系统字体放大、1024×680最小窗口和R1k M档显示条件。
- 操作：鼠标断开，使用真实产品主窗口、真实modal、真实标签切换和真实任务状态完成第5节路径。

不得把R1k明确排除的LoongArch、国产操作系统或其他国产软硬件生态重新放入第一代正式验收矩阵；Windows/Linux/macOS多平台同等矩阵也不在本领域基线中。该边界不等于正式Windows版本支持已经锁定。

### 13.2 各类证据能证明什么

| 方法 | 能证明 | 不能单独证明 |
| --- | --- | --- |
| 纯逻辑/自动命令测试 | 同一命令语义、作用域、enabled/checked/disabled reason、stale与文本抑制规则 | 真实焦点轮廓、系统菜单、IME、读屏输出、视觉布局 |
| Qt/offscreen自动测试 | 控件接线、焦点转移事件、部分键盘分发与状态投影 | 真实窗口管理器、High Contrast、DPI、屏幕阅读器可操作性、视觉质量 |
| Accessibility Inspector类工具 | 名称、角色、状态、值、关系和事件是否暴露 | 用户能否理解并完成任务、朗读顺序是否实用、复杂Timeline是否可操作 |
| 真实键盘人工验收 | 鼠标断开时的到达、执行、焦点恢复、IME和快捷键冲突 | 屏幕阅读器语义质量或标准符合性 |
| 真实屏幕阅读器验收 | 实际朗读、导航、状态变化和P0路径可操作性 | 另一读屏器、另一OS或完整认证矩阵 |
| 真实视觉验收 | Light/Dark/High Contrast/DPI/字体/最小窗口下可见性 | 命令真相、stale隔离或读屏语义 |

### 13.3 人工验收记录

每次发布候选记录：应用版本、OS build、辅助技术版本、显示/DPI、主题/High Contrast、字体设置、键盘布局/IME、测试工程、逐路径结果、已知限制和阻塞缺陷。关键路径任一项需鼠标补救、焦点丢失、状态只靠颜色或读屏无法执行时，不得以自动测试通过替代。

## 14. P0 / P1 / P2 分层

以下分层保留历史战略选择；`2.2`已将其中无障碍专属范围标记为`DEFERRED`，不表示当前能力或实施门：

| 层级 | 已锁定范围 |
| --- | --- |
| P0 | 第5节关键路径鼠标断开可完成；当前标签/focus/modal作用域明确；文本和IME安全；固定默认快捷键覆盖高频专业动作；稳定Tab/复合区域导航与固定Panel聚焦；焦点恢复；全部关键状态非颜色表达；关键控件名称/角色/状态/值；已锁定`AUD-001`/`OPEN-036`的Track与master/program meter提供按需当前或近期峰值、过载标记或等价关键摘要；Windows真实键盘、视觉与关键P0屏幕阅读器验收 |
| 首次P1 | 受控快捷键修改、冲突检测和恢复默认；更丰富历史/任务可访问摘要及P0路径之外经选择的屏幕阅读器增强；仅在`OPEN-037`锁定的Color scopes真实交付时，提供经Color领域评审的scope关键摘要 |
| P2 | 完整快捷键profile导入/导出与多套映射；多平台同等辅助技术矩阵；高级Timeline空间替代、waveform/scope/画布深度探索；复杂专业辅助技术；正式WCAG/Section 508或其他认证项目 |

未交付的P1/P2能力不得以永久disabled菜单、空设置页、假profile或“完全无障碍”宣传出现在产品表面。

## 15. 已锁定决定与A/B/C历史取舍

本节保留战略审核时的互斥选项以解释取舍。历史组合为`B / A / B / B / B / B`；`2.2`已`SUPERSEDE`其中无障碍专属范围为`DEFERRED`，只有不属于该范围的普通命令/输入语义仍为当前权威行为。

### 15.1 `OPEN-011-A`：第一代辅助技术深度（已选择B）

| 选项 | 用户会看到什么 | 能完成哪些路径 | 首版成本与验收矩阵 | 未覆盖限制 | 后续扩展影响 | 具体例子 |
| --- | --- | --- | --- | --- | --- | --- |
| A 键盘/焦点/非颜色基础 | 所有关键路径可用键盘，焦点和状态可见且不只靠颜色；不承诺读屏可操作 | 鼠标断开可完成P0；依赖视觉读取文字 | 键盘、主题、High Contrast、DPI、IME真实窗口矩阵；不做读屏P0脚本 | 盲人或主要依赖读屏的用户可能听不到Timeline、任务或错误语义 | 后续补名称/角色/事件时可能返工控件结构和交互顺序 | 用户用键盘完成导出，但读屏只听到“按钮”而不知道是Cancel |
| B 基础 + 关键P0读屏（已选择） | A的全部内容，加关键控件名称/角色/状态/值与P0路径真实读屏操作 | 键盘用户和所选Windows读屏用户可完成核心P0路径；复杂空间编辑走受控等价路径 | A矩阵 + NVDA详细脚本 + Narrator smoke + 属性检查；需治理朗读、事件和复杂控件 | 高级空间编辑、完整画面/scopes探索和其他OS/读屏器不承诺 | 为后续扩展建立稳定语义基础，不声称标准认证 | NVDA读出“Program Monitor，暂停，00:00:12:15”，用户逐帧并保存 |
| C 广泛专业工作区读屏与符合性目标 | 更广Panel、复杂Timeline、meter/scope/画布替代，并以标准符合性为发布目标 | 更大比例专业工作区可由读屏独立操作 | 多OS/多读屏/标准审计/缺陷门禁，首版成本最高 | 即使投入很大也需定义图像内容与专业空间工具等价边界 | 后续债务最少，但会把第一代扩张为认证工程 | 用户用读屏探索复杂关键帧曲线并取得正式符合性报告 |

**最终选择B。** 它让P0关键路径对真实辅助技术用户有可验证价值，同时把高级空间替代和正式认证留给后续，不用Qt属性冒充产品支持。

### 15.2 `OPEN-011-P`：主要验收平台与工具（已选择A）

| 选项 | 用户会看到什么 | 能完成哪些路径 | 首版成本与验收矩阵 | 未覆盖限制 | 后续扩展影响 | 具体例子 |
| --- | --- | --- | --- | --- | --- | --- |
| A 单一主平台真实验收（已选择） | Windows真实窗口完成全部选定键盘/视觉/读屏矩阵；记录准确版本但不替代REL-002 | 第5节全部路径在一个主平台形成可信证据 | Windows + NVDA/Narrator + High Contrast/DPI/IME；矩阵可控 | 不承诺Linux/macOS或其他生态等价支持 | 以后每增加平台单独建证据，不污染当前结论 | Windows上鼠标断开完成Import到Export，Linux不写“已支持” |
| B 主平台完整 + 第二平台基础smoke | 主平台完整，第二桌面平台只测键盘与视觉基础并明确非同等 | 主平台全部；第二平台覆盖启动、焦点、文本安全和基础导航 | 增加第二OS、窗口系统、键盘与DPI组合 | 第二平台读屏与复杂路径仍未覆盖，用户容易误解“支持”深度 | 可为以后提升第二平台做准备，但需严格分层文案 | Windows完整通过，Linux只记录Welcome/Save/Timeline键盘smoke |
| C 多桌面平台同等矩阵 | 多个平台使用各自主流读屏和系统设置得到同等声明 | 选定全部路径跨平台完成 | OS×读屏×DPI×主题×输入法矩阵最大，并触及正式支持政策 | 很难在第一代保持同步，平台差异形成大量阻塞 | 长期跨平台基础最强，但提前绑定REL-002与发布工作 | Windows/NVDA、macOS/VoiceOver、Linux工具同时作为发布门禁 |

**最终选择A。** R1k只面向主流桌面配置且`REL-002`仍未决定正式OS矩阵；先在Windows建立真实深度证据，不重新引入已排除或未决定的平台承诺。

### 15.3 `OPEN-080`：快捷键定制深度（已选择B）

| 选项 | 用户会看到什么 | 能完成哪些路径 | 首版成本与验收矩阵 | 未覆盖限制 | 后续扩展影响 | 具体例子 |
| --- | --- | --- | --- | --- | --- | --- |
| A 固定默认快捷键 | 第一代只有经过冲突验证的默认映射，无设置入口 | 默认覆盖内的P0专业路径 | 最小；验证一套映射、布局、IME和系统保留键 | 习惯其他NLE、特殊键盘或身体需求的用户不能调整 | 后续加入定制时需迁移帮助和偏好 | 用户只能使用Movix默认Split组合 |
| B P0固定默认，首次P1受控修改（已选择） | P0先交付默认；首次P1可按动作修改、即时检测冲突、查看占用并恢复默认 | P0路径立即可用；P1适配个人习惯 | P0矩阵同A；P1增加设置、冲突/清除/恢复与偏好损坏验证 | 首次P1前仍不能自定义；不交换profile | 为长期定制保留清楚边界，不提前建设完整配置生态 | 用户把Split改键，若与Play冲突则阻止并定位两项 |
| C 完整profile/导入导出/多套映射 | 可建多套键位、导入导出、切换profile并处理版本迁移 | 适合不同NLE习惯、团队和设备 | 设置、文件格式、兼容、安全和升级矩阵最大 | profile损坏或来源不可信会增加支持风险 | 长期最灵活，但会引入新的稳定数据/互操作需求 | 用户导入Premiere风格profile并在项目间切换 |

**最终选择B。** 第一代先保证一套真实可用默认映射，首次P1再解决个人适配；profile交换进入P2，避免本任务触及Interchange或配置Contract。

### 15.4 `OPEN-081`：Panel快速导航（已选择B）

| 选项 | 用户会看到什么 | 能完成哪些路径 | 首版成本与验收矩阵 | 未覆盖限制 | 后续扩展影响 | 具体例子 |
| --- | --- | --- | --- | --- | --- | --- |
| A 只用Tab顺序和菜单 | 所有Panel可到达，但主要依赖逐步Tab或菜单 | 全部路径理论可完成 | 最小；重点验证完整顺序和不陷入复合控件 | 专业工作流切换慢，复杂布局Tab次数多 | 后续增加命令不会改Project语义，但可能改变帮助 | 从Media到Timeline需要多次Tab |
| B 固定Panel/Monitor聚焦命令（已选择） | 在稳定Tab顺序外，有Media、Source、Program、Timeline、AI、Export等固定聚焦动作 | 频繁跨Panel和Monitor检查高效完成 | 增加一组冲突、焦点恢复和当前标签验证 | 未交付/隐藏Panel不能聚焦；用户不能改映射直到定制P1 | 可随真实Panel增加受控命令 | 用户一键聚焦Program，Space明确只控制Program |
| C 用户自定义导航方案 | 用户能为任意Panel、workspace和焦点链建立映射 | 复杂个人工作区效率最高 | 与workspace、快捷键profile和动态Panel组合交叉最大 | 配置难以理解，缺失Panel需迁移 | 容易提前绑定未来Dock/插件拓扑 | 用户为自建Color workspace配置焦点循环 |

**最终选择B。** 它显著降低专业键盘路径成本，又不依赖用户自定义workspace或未来插件拓扑。

### 15.5 `OPEN-082`：复杂Timeline键盘等价范围（已选择B）

| 选项 | 用户会看到什么 | 能完成哪些路径 | 首版成本与验收矩阵 | 未覆盖限制 | 后续扩展影响 | 具体例子 |
| --- | --- | --- | --- | --- | --- | --- |
| A 只覆盖P0结构编辑 | 选择Clip并完成move/trim/split/delete、playhead和Undo/Redo | 基础硬切结构可完成 | 轨道/对象导航和少量精确字段 | E2E-001中的target/patch、snapping、marker等可能仍需鼠标，无法满足完整专业P0键盘主链 | 后续补专业动作会扩大导航模型 | 用户能Split/Delete，但不能键盘设置target或marker |
| B 增加track target、marker、snapping与精确输入（已选择） | A加轨道/target/patch/lock状态、marker、snapping、Fit和精确时间/数值操作 | 覆盖已锁定第一代专业Timeline主路径 | 需要复合区域导航、可读对象摘要、精确输入和更多状态组合 | ripple/roll/slip/slide、曲线、mask和高级空间编辑延期 | 为P1高级修剪提供稳定基础，不承诺全部空间工具 | 用户键盘选轨、设patch、Insert、加marker并逐帧Split |
| C 广泛高级空间编辑等价 | B加高级修剪、关键帧、效果、mask、waveform/复杂空间探索 | 更完整专业工作区键盘/读屏使用 | Timeline状态和组合爆炸，需大量领域同步验收 | 仍难完全替代画面内容判断 | 长期能力最强，但会提前拉入多个P1/P2领域 | 用户无鼠标完成roll/slip和关键帧曲线调整 |

**最终选择B。** `OPEN-031`已经把多选、source消费、target/patch、snapping和marker纳入P0专业基础；A不足以让E2E-001真正键盘完成，C则越过当前第一代边界。

### 15.6 `OPEN-083`：视觉信息的文本替代深度（已选择B）

| 选项 | 用户会看到什么 | 能完成哪些路径 | 首版成本与验收矩阵 | 未覆盖限制 | 后续扩展影响 | 具体例子 |
| --- | --- | --- | --- | --- | --- | --- |
| A 状态与错误文本化 | selection、focus、offline、warning、error、播放/任务状态都有文字/形状 | 键盘与读屏可理解流程和阻塞 | 最小，不处理meter/scope数值 | 主要依赖音频meter或scope的判断仍需视觉 | 后续可按已交付能力补摘要 | 读屏能听到“播放中、素材离线”，但听不到过载程度 |
| B 增加meter/scope关键数值摘要（已选择） | A加按需峰值/过载；scope交付时提供经评审的关键摘要，不连续刷屏 | P0音频过载检查更可用，P1 scope有受控辅助 | 增加采样、节流、单位、freshness和真实读屏验收 | 不等于完整波形、scope或画面空间探索 | 可逐领域扩展，不必先做通用视觉描述系统 | 用户按需听到“Master峰值 -1.2 dB，发生过载：否” |
| C 复杂画布/waveform/scope完整替代探索 | 提供更完整结构化画面、波形和scope导航 | 视觉专业分析可由更多辅助技术完成 | 需要新的产品模型、专业研究和大矩阵 | 仍需界定主观画面内容与创作判断 | 长期包容性最好，但明显超出首版 | 用户逐区域探索vectorscope分布和画布对象 |

**最终选择B。** 它补足P0音频meter的关键结果，又把Color scope摘要绑定到scope真实交付批次；不以连续朗读冒充复杂视觉探索。数值含义、单位、时间窗口、freshness和刷新政策仍由Audio/Color后续Product/Contract拥有，本稿不定义算法。

## 16. 可观察验收场景

下表保留历史场景定义。`006N`只延期2.2映射的无障碍验收部分；未被延期的普通命令、文本/IME、当前标签、stale与业务原子性继续由各自要求和领域owner验收。

| 场景 | 操作 | 通过条件 | 追踪详细要求 |
| --- | --- | --- | --- |
| `CKA-SC-001` 键盘P0总链 | 鼠标断开，按第5节从Welcome完成New、Import、Stream确认、Media/Source/Timeline编辑、Monitor、Save、AI审阅、Export、错误返回和Exit | 所有步骤可到达、执行、取消；无鼠标补救；状态与目标清楚；后台标签零副作用 | `CKA-REQ-015`–`CKA-REQ-027`、`CKA-REQ-093` |
| `CKA-SC-002` 入口一致 | 对 Save、Undo、Split、Play、Export，分别通过产品实际提供的菜单、Toolbar、Panel/局部按钮或快捷键进入；未提供的入口表面不补造 | 对每个实际存在的入口，identity、enabled/checked/visible、reason、确认、结果和当前标签一致；Main global toolbar 不作为存在前提；隐藏或移除入口不赋予快捷键额外权限 | `CKA-REQ-001`–`CKA-REQ-007`、`CKA-REQ-012` |
| `CKA-SC-003` A/B前台切换 | A/B有不同selection、playhead、dirty、Monitor和任务；持续按键时切换 | 新标签状态fresh；旧repeat/结果停止；Save/Undo/Delete/Play只作用B | `CKA-REQ-007`、`CKA-REQ-010`–`CKA-REQ-013`、`CKA-REQ-028`–`CKA-REQ-029`、`CKA-REQ-057` |
| `CKA-SC-004` 文本与IME | AI、Title、Caption、搜索、路径、timecode中输入中英文，使用Space/Delete/方向/Ctrl+Z并切换IME | 文本优先，无Clip删除/播放/Split；composition不泄漏；提交后历史边界清楚 | `CKA-REQ-048`–`CKA-REQ-055` |
| `CKA-SC-005` Timeline selection | 键盘建立primary、多选和linked companion，导航轨道/对象，执行Split/Delete/Undo | primary、companion、目标、时间和lock可读；失败原子；焦点不改Undo顺序 | `CKA-REQ-034`–`CKA-REQ-036`、`CKA-REQ-058`–`CKA-REQ-062` |
| `CKA-SC-006` Monitor目标 | Source/Program保留不同位置，分别聚焦后Play/逐帧/timecode；目标不明时尝试 | 明确焦点只控制对应Monitor；文本输入不播放；目标不明拒绝且有指引 | `CKA-REQ-011`、`CKA-REQ-032`–`CKA-REQ-033`、`CKA-REQ-065`–`CKA-REQ-067` |
| `CKA-SC-007` modal恢复 | 从A的Save As/Import/Exit打开modal；取消、成功、失败；期间尝试切B并删除发起对象 | 结果仍绑定A；焦点按恢复/fallback层级落到仍存在对象；不落后台/销毁控件 | `CKA-REQ-008`、`CKA-REQ-037`–`CKA-REQ-039`、`CKA-REQ-068`–`CKA-REQ-069` |
| `CKA-SC-008` disabled reason | 无selection、未设画布、SAVING、active任务、changed/unsupported、locked等状态用按钮和快捷键尝试 | 同一稳定原因可见/可读，Project不变，不解析英文message；unverified标签本身不制造全局disabled reason | `CKA-REQ-002`–`CKA-REQ-005`、`CKA-REQ-075` |
| `CKA-SC-009` 非颜色状态 | Light/Dark/High Contrast中检查selection/primary/link/focus/offline/warning/error/dirty/playing/cancelling | 每项至少有一种非颜色线索且彼此不混淆 | `CKA-REQ-074`–`CKA-REQ-080` |
| `CKA-SC-010` DPI/字体/最小窗口 | 在100/150/200%DPI、字体放大、1024×680下走主路径 | 焦点不裁切；关键文字/按钮可达可读；次要区可滚动；语义和状态不变 | `CKA-REQ-040`–`CKA-REQ-041`、`CKA-REQ-078`–`CKA-REQ-081`、`CKA-REQ-092` |
| `CKA-SC-011` 真实读屏P0 | 用NVDA走Welcome、标签、Import、Timeline基础、Monitor、Save、AI、Export、meter摘要和错误；Narrator smoke | 名称/角色/状态/值正确，读屏能完成动作；meter关键结果可按需读取；无“按钮/未知”阻塞；通知不抢焦点 | `CKA-REQ-082`–`CKA-REQ-096` |
| `CKA-SC-012` 重复与长按 | 长按Space/Delete/逐帧，快速释放修饰键、切焦点/标签、打开modal | 离散动作只一次；允许重复的导航限速且停止；无迟到危险命令 | `CKA-REQ-056`–`CKA-REQ-057` |
| `CKA-SC-013` 任务与stale通知 | A运行Import/AI/Export后切B，A产生progress/failed/terminal/stale | B焦点不被抢；后台摘要带工程名；stale不朗读为B成功；回A看到fresh状态 | `CKA-REQ-012`–`CKA-REQ-013`、`CKA-REQ-071`–`CKA-REQ-073`、`CKA-REQ-085` |
| `CKA-SC-014` 多dirty Exit | A/B dirty且A有active Export，键盘进入Exit汇总并制造Save失败 | 各标签/任务可读可选；失败项保持；Cancel整体安全；真实terminal前窗口不消失 | `CKA-REQ-025`、`CKA-REQ-068`–`CKA-REQ-073`、`CKA-REQ-093` |

### 16.1 R0命令与视觉需求追踪

| R0 Requirement | 本稿覆盖 |
| --- | --- |
| `CMD-001` | `CKA-REQ-001`–`CKA-REQ-007`、`CKA-SC-002` |
| `CMD-002` | `CKA-REQ-007`–`CKA-REQ-013`、`CKA-REQ-042`–`CKA-REQ-067`、`CKA-SC-003`–`006` |
| `CMD-003` | `CKA-REQ-002`、`CKA-REQ-004`、`CKA-REQ-070`、`CKA-REQ-075`、`CKA-SC-008` |
| `CMD-004` | `DEFERRED`：`CKA-REQ-015`–`CKA-REQ-041`、`CKA-REQ-091`–`CKA-REQ-096`、`CKA-SC-001`的keyboard-only与无障碍验收含义；普通命令、现有快捷键、文本/IME和当前标签语义不受影响 |
| `VIS-001` | `CKA-REQ-079`–`CKA-REQ-081`、`CKA-SC-009` |
| `VIS-002` | `CKA-REQ-074`–`CKA-REQ-081`、`CKA-SC-009` |
| `VIS-003` | `CKA-REQ-040`–`CKA-REQ-041`、`CKA-REQ-078`–`CKA-REQ-081`、`CKA-REQ-092`、`CKA-SC-010` |
| `VIS-004` | `DEFERRED`：`CKA-REQ-082`–`CKA-REQ-100`、`CKA-SC-011`，仅在用户明确重开无障碍后恢复为验收追踪 |
| `OPEN-011` | `DEFERRED`：其无障碍专属部分及`CKA-REQ-082`–`CKA-REQ-096`；普通命令/文本输入语义不受影响 |

### 16.2 R0跨领域E2E追踪

| 上位场景 | 本稿键盘/无障碍增量覆盖 |
| --- | --- |
| `E2E-001` | §5 Import、Media/Source、专业Timeline、Program、Save/Export全链；`CKA-SC-001`、`005`、`006` |
| `E2E-005` | §5 dirty关闭/多dirty Exit、§6.4 modal恢复、`CKA-SC-014` |
| `E2E-006` | §4.3 fresh、§8.3重复、§10任务状态、`CKA-SC-012`–`014` |
| `E2E-007` | §5 AI候选到手动编辑、§12关键AI控件暴露、`CKA-SC-001`、`011` |
| `E2E-008` | §4.3与§6标签/stale焦点隔离、`CKA-SC-003`、`013` |
| `E2E-009` | §4.2当前标签命令、§9 Monitor/Timeline目标、`CKA-SC-003`、`006` |
| `E2E-010` | §5标签定位/关闭/Recent边界、§6.4恢复、`CKA-SC-003`、`014` |
| `E2E-011` | §5 AI scope/Accept/Reject/Partial Accept与手动反复、§8文本安全、`CKA-SC-001`、`004` |

## 17. 当前实现差距、来源冲突和未覆盖风险

### 17.1 当前实现差距

- 当前私有QAction registry、Router、菜单、Toolbar、typed dialog、focus observation和offscreen测试只证明有限技术基础；没有真实product composition或正式产品入口，不能证明本稿路径完成。
- 当前Global Toolbar只有有限动作，Import没有正式CommandId；第一代Import键盘路径尚无真实产品入口。
- 当前产品仍以单活动DocumentSession/单页面基础为主，而R0要求多工程标签；前台命令、焦点和任务隔离尚无完整真实窗口闭环。
- 独立Source Monitor、正式AI入口与候选审阅、完整专业Timeline多选/target/patch/snapping/marker、Titles/Captions产品UI及完整Delivery产品面均未实现。
- 当前session-only Canvas与持久Sequence节目设置要求冲突，会影响Export键盘路径，但本稿不修改Architecture或Contract。
- Light/Dark与普通logical-DPI/最小窗口布局仍没有完整产品验收证据；High Contrast、无障碍DPI/字体、keyboard-only和真实屏幕阅读器证据由`006N`标记为`DEFERRED`，不再列作当前完成门。真实文本/IME安全仍按普通输入范围验收。

### 17.2 来源关系与已确认边界

- 已读取的产品来源在“当前标签、文本优先、modal绑定、单一历史、stale隔离和非颜色表达”上没有真实冲突。
- `TIMELINE_EDITING_REQUIREMENTS_V0_1.md`允许切回标签时恢复最近合法selection/focus，但没有定义对象失效后的完整fallback；本基线第6节按已审核焦点恢复要求补足用户可观察结果。
- `AI_EDITING_REQUIREMENTS_V0_1.md`明确AI Accept后的具体焦点owner未决定；本稿只要求回到能观察fresh结果的合法区域，不选择UI owner。
- Media文档把跨Panel可见selection是否互斥留给Workspace/Timeline；既有Timeline基线已允许各领域selection并存，本稿沿用并存，不改selection真相。
- `REL-002`尚未决定正式OS版本/发行矩阵；Windows只作为本领域唯一主验收平台，不能宣称正式Windows版本支持已经锁定。
- C档正式认证或多平台同等矩阵未被选择；未来若纳入会实质扩大R0与发布工作，必须另行评审。

### 17.3 未覆盖风险

- 复杂Timeline语义暴露若过于冗长，会使读屏效率低；需要真实专业用户研究与节流策略。
- 中文输入法、平台菜单访问键、屏幕阅读器快捷键和NLE单键工具之间可能存在布局相关冲突。
- High Contrast与自绘Timeline、Preview overlay、图标和焦点环可能出现真实窗口差异，属性测试无法发现。
- 音频meter与未来scope摘要的数值、窗口和刷新频率仍需各领域后续Product/Contract定义；本稿只决定替代深度。
- 第三方native file dialog和系统Open Output的读屏行为受平台影响，需要真实环境证据。
- 快捷键定制一旦进入P1，将需要应用偏好、迁移、冲突和损坏恢复设计；本稿不创建数据格式。
- 未邀请真实键盘/低视力/读屏用户参与可用性验证前，不能把内部验收等同于广泛可用。

## 18. 战略审核状态与后续交接

产品负责人历史上确认`B / A / B / B / B / B`：`OPEN-011`曾锁定关键P0读屏与Windows单一主平台，`OPEN-080`–`OPEN-083`曾覆盖首次P1受控快捷键定制、固定Panel聚焦、专业基础Timeline键盘等价和分层视觉摘要。`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`已于2026-08-24将其中无障碍专属范围及`CMD-004`、`VIS-004`标记为`DEFERRED`；普通命令、已交付快捷键、文本/IME安全、当前标签隔离、鼠标工作流和已有Qt属性不受影响。

本次战略审核（2026-07-26）保留的全局状态历史快照为：连续稳定决定`OPEN-001`–`OPEN-083`共83项，其中已锁定80项、待决3项；待决仅`OPEN-013`、`OPEN-014`、`OPEN-041`。R0 Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 116 / 0 / 6`，不再有行级OPEN。该历史快照只反映审核时状态，不代表当前全局状态，不指导当前决策、实现或验收。当前全局决定状态以[Desktop Editor Requirements](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)为准；涉及`OPEN-014`和`OPEN-084`的详细锁定结果以[Recovery / Diagnostics Requirements](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)为准。

本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、Qt/UI、代码、测试、公共API、benchmark、正式OS支持矩阵、正式无障碍认证、Recovery / Diagnostics或Interchange / Extensibility。当前技术foundation与自动测试不得据此标记为产品已完成；后续任何设计或实施必须另行授权。

## 19. 本稿来源

本稿按当前任务定向读取并继承以下已审核产品来源：

- `DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`：`NAV-005`、`NAV-006`、`FB-001`–`FB-004`、`CMD-001`–`CMD-004`、`VIS-001`–`VIS-004`、`OPEN-011`、`E2E-001`、`E2E-005`–`E2E-011`；
- `WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`：标签状态、前台命令与焦点、持久/会话分类、关闭/Exit和多标签场景；
- `MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`：Import review、Stream确认、Media选择/多选、焦点、错误、disabled和验收场景；
- `TIMELINE_EDITING_REQUIREMENTS_V0_1.md`：selection、focus、playhead、zoom、基础编辑、单一线性历史、offline状态与键盘场景；
- `PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`：Source/Program目标、transport、seek、frame step、timecode文本焦点、错误与多标签；
- `AI_EDITING_REQUIREMENTS_V0_1.md`：AI文本优先、scope、任务、候选、Accept/Reject、stale、历史和错误；
- `EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`：Export目标/覆盖、状态、Cancel、Open Output、错误和关闭；
- `TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md`：Title/Caption草稿、文本本地历史、列表/Timeline cue、错误和多标签；
- `PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md`：M公开基线、A规模软建议、设备无关的显示/DPI、输入接受、命令/selection观察和验收方法。
