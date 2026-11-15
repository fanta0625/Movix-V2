# Movix v2 Export / Delivery 详细产品需求 v0.1

## 1. 先看产品结果

用户完成剪辑后，可以把当前工程中正在编辑的节目冻结成一次独立的本地交付任务。任务默认导出当前 Sequence 从时间 0 到节目内容结束时间的完整节目；Timeline 尾部 marker、playhead 和可导航空白不会偷偷延长成片。导出启动后，用户仍可编辑、撤销、保存或切换标签，正在运行的任务继续使用启动时看见的那一版节目，不会混入后续修改。

开始渲染前，Movix 会说明要导出哪个工程和 Sequence、使用哪版媒体、画布和帧率、音频 mix、色彩、效果、标题、主要字幕轨、交付设置以及将写入哪些本地文件。离线或变化的媒体、错误 binding、缺失字体、不可信色彩、不支持的参数组合、目标冲突、空间或权限问题都会在能够发现时提前阻止，不会运行一段时间后悄悄降级、换 codec、换媒体、用 proxy 冒充原片或输出无声/缺字幕文件。

用户能看到预检、准备、运行、正在取消、成功、失败等真实状态。取消是协作式的；终态前不冒充“已取消”。失败或取消不会改变 Project、history 或 dirty，不会用半成品覆盖旧文件。成功后能准确找到输出；提供 Open Output 时，如果系统打不开文件，只单独报告“打开失败”，已经成功的导出仍然成功。

失败任务会并列显示“重试原任务”和“按当前工程新建导出”：前者仍使用原节目版本、原媒体 revision、原目标和原设置，后者重新冻结用户后来做的编辑、媒体和设置。原目标不可用且旧冻结请求仍完整有效时，还可选择“以此版本导出到新目标”；它会完整预检并建立新任务，绝不冒充 Retry。首次P1以本地审阅/分享、高质量本地母版和字幕交付等受控用途组织preset，支持一组明确Sequence In/Out、可见等待队列、逐文件原子多文件交付，以及跨重启的近期终态摘要和用户显式保存完整report；命名版本工作台与高级跨工程批次留作后续P1增量。

## 2. 文档状态、目标与边界

- 状态：**R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，OPEN-010、OPEN-040与OPEN-070～OPEN-074保持锁定。**
- 2026-10-18 用户明确接受常规覆盖；本版 EDL-REQ-028/056/130 与相应场景 supersede 原先要求条件替换/CAS 的覆盖保证。确认后冻结 observation，提交及发布前复查，最后复查与原子替换之间的外部竞争窗口明确保留；新目标继续 no-clobber。
- Media Admission reset状态：`EDL-REQ-024`–`EDL-REQ-033`及相关媒体状态修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001C3已完成Export唯一owner batch-only admission接线并删除Qt旧调用方，但完整Export / Delivery Product场景仍未完成。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md) 与 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。
- 已审核交接来源：[`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`AUDIO_MIXING_REQUIREMENTS_V0_1.md`](AUDIO_MIXING_REQUIREMENTS_V0_1.md)、[`COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md`](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md)、[`EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md`](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) 与 [`TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md`](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md)。
- 当前技术事实入口：[`EXPORT_PLAN_V0_1.md`](../export/EXPORT_PLAN_V0_1.md)、[`EXPORT_COORDINATION_V0_1.md`](../export/EXPORT_COORDINATION_V0_1.md)、[`EXPORT_BACKEND_V0_1.md`](../export/EXPORT_BACKEND_V0_1.md) 与 [`ADR-0002`](../adr/0002-desktop-export-codec-provider-and-distribution.md)。
- 目标：定义用户如何从当前工程获得可靠、可重复、可追踪的本地成片及附属交付文件，并细化 `EXP-001`–`EXP-008`、`PRO-001`、`PRO-002` 的产品行为。
- 非目标：不设计 Architecture、ADR、Contract、Project JSON/Core 字段、DTO、schema、哈希、owner、Protocol、enum、线程、worker、进程、provider、编码/GPU/FFmpeg/PyAV 实现、UI 控件布局、实施顺序或版本计划；不授权代码实施。
- 编号说明：本文使用 `EDL-REQ-###` 标识详细要求，使用 `EDL-SC-###` 标识产品验收场景；这些编号不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement、优先级、行级状态或统计。

R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，`OPEN-010`、`OPEN-040`与`OPEN-070`–`OPEN-074`保持锁定。经R1k状态同步后，本稿保留的历史全局状态快照为：全局稳定决定为连续唯一的`OPEN-001`–`OPEN-079`，共79项、已锁定75项、待决4项；该历史快照只反映R1j/R1k审核时状态，不代表当前全局状态，不指导当前决策、实现或验收。当前全局决定状态以[Desktop Editor Requirements](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)为准；涉及`OPEN-014`和`OPEN-084`的详细锁定结果以[Recovery / Diagnostics Requirements](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)为准。本次审核只建立Product / Requirements基线，不等于批准Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、Delivery实现或代码。

## 3. 术语

| 术语 | 白话解释 | 边界 |
| --- | --- | --- |
| Export | 把冻结节目计算并写成本地输出的执行过程 | 不等于保存 Project，也不等于上传或发布到平台 |
| Delivery | 围绕一种交付用途组织一个或多个本地输出、目标、报告和结果 | 不包含工程交换、云发布或协作 |
| 冻结请求 | 用户确认开始或入队时固定的节目输入、媒体 revision、交付设置和目标集合 | 后续编辑或 preset 修改不改变它 |
| 原冻结请求重试 | 从头再次执行同一冻结请求 | 不是续写半成品，也不读取当前工程的新值 |
| 按当前工程重新开始 | 以当前标签的 fresh Project/Sequence/媒体和当前确认设置创建新请求 | 是新任务，有新身份和新预检 |
| 旧冻结版本新目标任务 | 在旧冻结请求仍完整有效时，以同一旧节目版本和设置改交到用户新确认的目标 | 是新请求和新任务，不是原目标Retry，也不读取当前工程新值 |
| 全 Sequence | 从精确时间 `0` 到当前 Sequence 节目内容结束时间的左闭右开范围 | 尾部 marker、playhead、viewport 不延长它 |
| 范围导出 | 用户明确选择的合法 Sequence 时间区间 | 不是 Timeline selection、导航范围或 marker 的隐式副作用 |
| 交付用途 | 用户为什么需要这个输出，例如本地审阅、分享、保存高质量母版或字幕交付 | codec/container 是实现该用途的可见设置，不是用途本身 |
| Preset | 一组可复用、可理解、在启动前可验证的交付设置 | 不保存 Project、Sequence、目标路径或当前字幕轨身份 |
| Preflight | 渲染前对冻结输入、能力、设置和全部目标执行的可观察检查 | 只能接受或阻止，不能静默降级 |
| Receipt / report | 解释任务使用了什么、假设了什么、由什么能力执行、产生了什么结果的用户报告 | 不是 Project truth，不清 dirty |
| Burn-in | 把主要 Caption Track 渲染进画面像素 | 成功不等于 SRT sidecar 成功 |
| Sidecar | 与成片一起交付但独立存在的文件；首次已授权字幕 sidecar 只有 SRT | 不携带 Caption 视觉样式，不是 embedded caption |
| 语义可重复 | 相同冻结节目、媒体 revision、节目意图和交付设置得到相同内容、时间、布局和交付含义 | 不默认承诺逐字节相同文件 |
| stale | 原结果或确认依赖的 Project、媒体、目标、能力或请求事实已变化，不能继续冒充当前 | 不等于一般失败或用户取消 |

## 4. 产品目标、非目标与关键不变量

### 4.1 产品目标

第一代 P0 应完成单个当前 Sequence 的可靠本地成片闭环：冻结当前内存工程、显示预检与运行状态、保护目标、协作取消、失败原子、准确定位结果且任务不反写 Project。首次 P1 在不牺牲这些底线的前提下，增加 R0 `EXP-006` 的一键 Open Output、按用途组织的专业预设、受控参数、多文件字幕交付、可追踪报告，以及队列、批量版本或后台交付深度。P2 只保留本地高级交付方向，不把云发布、工程交换、插件或当前未授权的 embedded captions 混入本稿。

### 4.2 明确不包含

- 云上传、社交平台发布、远程渲染、账号、协作或云工程；
- OTIO、FCPXML、AAF、EDL 等工程交换；这些属于 Interchange；
- 插件 SDK、第三方 effect/provider 扩展面或动态 provider 发现；
- 新的渲染、编码、GPU、FFmpeg/PyAV 或 provider 架构设计；
- installer、正式 codec/runtime 分发、许可证或法律审批的替代结论；
- 实施顺序、版本计划、代码、测试或公共 API 修改；
- embedded captions；它当前既不是首次 P1，也不因容器可能支持而获得授权。

### 4.3 不得破坏的不变量

- Core Project 是节目真相；Delivery 只冻结和消费，不得反写 Project。
- Timeline 拥有节目结构、精确时间、节目内容结束时间与显式范围；Delivery 不用像素、float 秒、playhead 或导航范围重算。
- Media 拥有 Asset/Stream identity、binding、expected revision 与可用性；Delivery 不猜流、不接受媒体、不执行 Relink/Replace。
- Audio、Color、Effects、Titles/Captions 各自拥有持久节目意图；Delivery 不建立第二份 mix、色彩、效果、文字或字幕真相。
- Preview 只观察节目；monitor volume、meter、scope、safe area、zoom、overlay、bypass 和窗口状态不进入输出。
- Workspace 拥有标签、关闭产品窗口和 Exit 语义；Delivery 遵守而不另建关闭政策。
- 同一冻结请求的后续编辑、Undo/Redo、Save、标签切换或 preset 修改不得改变 active/queued 任务。
- 不支持的组合必须在渲染启动前明确拒绝；不得运行后换 provider、换 codec、改尺寸、丢音频、旁路效果或省略字幕。
- proxy/cache/thumbnail/preview frame 不能暗中成为最终输出真相；原媒体或未来经明确批准且可证明等价的交付源不可用时必须阻止。
- 取消、失败、stale、Open Output 失败和报告查看均不得修改 Project、history、saved baseline 或 dirty。

## 5. 产品对象、真相分类与状态模型

### 5.1 四类真相

| 分类 | 典型内容 | 生命周期与持久性 | dirty |
| --- | --- | --- | --- |
| Project 持久内容 | 当前 Sequence、节目设置、媒体引用/binding、mix、Color、Effects、Titles/Captions 与主要字幕轨 | 随 Project 保存重开；由各领域拥有 | 成功持久修改会影响 |
| 每标签会话状态 | Export Panel 展开、尚未提交的设置草稿、目标浏览位置、筛选、当前选中任务 | 标签会话内隔离；不是 Project | 否 |
| Delivery 任务状态 | 冻结请求、任务身份、目标集合、状态、进度、取消、错误、结果与 receipt | 未完成任务只在当前应用会话；跨重启仅保留有界近期终态摘要，完整report由用户显式保存 | 否 |
| 可重建观察 | capability、媒体 freshness、磁盘/权限、字体、预估大小/时间、校验和 Open Output 平台结果 | 可刷新、可 stale；不能覆盖冻结真相 | 否 |

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-001` | Project 持久内容、每标签会话草稿、Delivery 任务状态和可重建观察必须在文案与行为上可区分；任务或报告不得伪装为 Project 内容。 |
| `EDL-REQ-002` | 每个任务必须归属准确工程标签、Project 会话、Sequence 和一次冻结请求；同名工程、相同实体 ID 或相同目标路径不得替代归属。 |
| `EDL-REQ-003` | Export Panel 的未提交设置和路径只是草稿；只有用户明确提交并通过必要确认后才形成任务，取消草稿不产生任务、history 或 dirty。 |
| `EDL-REQ-004` | 用户可理解的任务身份不得只依赖线程、文件名或 UI 行号；任务在排队、切标签、错误、取消、完成和打开结果时保持同一可追踪身份。 |
| `EDL-REQ-005` | 冻结请求至少从用户视角固定 Project/Sequence版本、节目范围、媒体 identity/revision、节目设置、已交付节目意图、交付设置和目标集合；本文不规定内部字段。 |
| `EDL-REQ-006` | capability、磁盘、权限、字体和媒体检查是对冻结请求的观察；观察刷新可以改变 ready/blocked 判断，但不得改变请求内容。 |
| `EDL-REQ-007` | receipt/report 属于任务结果，不进入 Project、Project JSON、统一 history、Save baseline 或 recovery 工程内容。 |
| `EDL-REQ-008` | 未完成队列只存在于当前应用会话，重启后不恢复pending/running请求或执行状态且队列为空；应用跨重启只保留有界的近期终态任务摘要，完整report由用户显式保存。两类行为必须分开表达，任何未实际恢复的任务不得显示为继续运行或成功。 |

### 5.2 用户可观察任务状态

| 状态 | 用户可以相信什么 | 允许的主要动作 |
| --- | --- | --- |
| draft | 尚未提交，设置仍可修改 | 修改、取消、提交预检 |
| queued（P1） | 输入已冻结，等待执行，不读取排队后的工程变化 | 取消、查看冻结摘要 |
| preflight | 正在检查冻结输入、能力、设置和目标，尚未开始渲染 | 查看检查项、请求取消 |
| preparing | 已通过可提前发现的阻塞，正在准备本次执行 | 查看状态、请求取消 |
| running | 正在产生冻结输出 | 查看阶段/进度、请求取消、继续编辑其他内容 |
| cancelling | 取消已接受但尚未到真实 terminal | 等待、查看仍在处理的阶段 |
| succeeded | 所有按当前发布政策要求成功的目标已验证并发布 | 查看报告、Open Output/Open Folder |
| partially succeeded（P1多文件） | 至少一个目标已独立验证并发布，同时至少一个目标failed/cancelled/not attempted；这不是完整交付成功 | 查看逐项报告、处理失败项、创建必要的新执行 |
| failed | 任务未满足成功条件，错误和已发布结果按政策清楚列出 | 采取对应恢复、重试原任务或新建导出 |
| cancelled | 取消已到 terminal，未发布结果和清理状态明确 | 查看报告、重试原任务或新建导出 |
| stale/invalid | 保留的冻结请求已不再具备可安全执行的必要事实 | 查看差异、恢复原条件或按当前工程新建导出 |

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-009` | preflight、preparing、running、cancelling、succeeded、partially succeeded、failed必须可观察且互不冒充；P1等待队列还必须明确queued。部分成功不得显示为succeeded。 |
| `EDL-REQ-010` | 取消请求正常返回只表示已接受取消意图；在真正 cancelled/failed/succeeded terminal 前持续显示 cancelling 或真实执行状态。 |
| `EDL-REQ-011` | completed publication 与 Open Output 是两条状态：打开失败只产生独立平台动作错误，不撤销 succeeded 或改写 receipt。 |
| `EDL-REQ-012` | stale/invalid 必须说明哪类冻结事实已失效以及是否仍可恢复；不得归并为未知编码失败。 |
| `EDL-REQ-013` | 状态变化和迟到结果必须验证任务、标签和请求归属；旧任务事件不得覆盖新任务、当前标签或已关闭标签。 |
| `EDL-REQ-014` | progress 只表达已证明完成的工作与当前阶段；估计剩余时间若提供必须标明估计，不得用目标文件增长伪造确定进度。 |
| `EDL-REQ-015` | Panel 隐藏、工作区切换或标签切换不改变任务状态；重新打开时必须从任务真相投影 fresh 状态。 |

## 6. P0 本地导出闭环

### 6.1 节目、范围与冻结

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-016` | P0 导出当前标签当前用户可见 Sequence 的冻结结果，不允许按底层容器顺序、名称、最近访问对象或默认 Timeline 猜测另一节目。 |
| `EDL-REQ-017` | P0 默认范围是精确 `[0, 节目内容结束时间)`；节目内容结束时间由 Timeline 提供，最后一帧起点严格早于结束时间。 |
| `EDL-REQ-018` | 尾部 marker、尾部 playhead、Timeline viewport、Fit Sequence 导航范围和空白滚动都不延长 P0 全 Sequence 输出，也不制造隐含黑场尾巴。 |
| `EDL-REQ-019` | 空 Sequence 或没有能够形成受支持节目的内容在 preflight 明确阻止；不得产生“成功”的空文件或上一任务内容。 |
| `EDL-REQ-020` | P0 不把当前 Timeline selection、Source range、marker、work area 或 playhead 自动解释为 Export range。 |
| `EDL-REQ-021` | 首次P1支持当前Sequence的一组显式In/Out：使用精确帧边界，提交前显示起点、终点、范围时长和“范围导出”身份；开始不早于结束、空或越界时阻止，并与全Sequence清楚区分。不得从selection、marker、playhead、Source range或viewport猜测，也不扩展为多个命名范围或批量范围导出。 |
| `EDL-REQ-022` | 用户可以导出当前内存中的 dirty Project；任务摘要必须说明它冻结的是未保存状态，Export 不自动 Save 或改变 clean baseline。 |
| `EDL-REQ-023` | 冻结完成后，编辑、Undo/Redo、Save/Save As、媒体面板查看、切换标签和 session-only 观察只影响当前 Project或后续请求。 |
| `EDL-REQ-024` | P0 Export必须使用当前Sequence已保存的节目画布与输出方向，并与帧率、节目时间、mix、Color、Effects、Titles/Captions和主要字幕选择一并冻结；Export不建立独立可写画布，节目画布未配置时阻止并引导进入Sequence设置，冻结后当前Sequence的任何修改只影响后续任务。 |

### 6.2 设置、目标与预检

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-025` | 用户在提交前能看见并确认工程标签、Sequence、已保存节目画布与输出方向、全 Sequence/显式范围、节目时长、交付用途/设置、字幕选择和全部目标摘要；这里的确认不创建或修改画布。 |
| `EDL-REQ-026` | 目标选择与覆盖授权是两个独立决定；浏览或输入一个路径不等于允许覆盖。 |
| `EDL-REQ-027` | 单文件目标存在时必须显示准确路径和文件，再请求明确覆盖；拒绝或取消不创建任务、不修改目标或 Project。 |
| `EDL-REQ-028` | 覆盖确认只授权当时显示的准确目标与观察状态；提交及发布前复查发现目标已被外部创建、替换或修改时，旧确认 stale，发布不得继续覆盖。用户明确接受常规原子覆盖：最后复查与替换不是条件原子操作，该间隙内的外部变化可能被覆盖，确认界面必须说明；不承诺 CAS。原先从确认到发布全程零竞争窗口的要求被本条替代。 |
| `EDL-REQ-029` | preflight 在渲染前检查当前可证明的 Project/Sequence合法性、媒体、binding、节目意图、交付组合、provider capability、目标冲突、目录、权限和可用空间。 |
| `EDL-REQ-030` | preflight 通过只表示当时具备开始条件，不保证外部媒体、磁盘或权限之后不变化；运行期变化必须按稳定错误和原子政策处理。 |
| `EDL-REQ-030A` | 导出准入不得要求先把整段源素材完整解码一遍。媒体导入后的后台完整校验仍在运行、尚未完成或只缺全片 cadence 证据时，用户仍能 Check、Start、Retry 并得到成品；预检只检查当前实际引用的素材与输出条件，并在导出过程中按真实时间验证实际消费的区间。只有能证明源不可读、binding 不符或无法分类的持久失败才阻止导出。 |
| `EDL-REQ-030B` | 消费区间内的解码失败、时间信息缺失、文件变化或提前结束必须是稳定失败，不发布残缺成品，也不用重复最后一帧或静音掩盖缺失内容。未使用区间的损坏不得仅因为“没有全片预扫”就阻止可独立消费的区间导出（仍需尊重真实解码依赖）。 |
| `EDL-REQ-031` | 不支持的 container/video/audio/size/frame-rate/color/quality/caption 组合必须在渲染启动前列出具体冲突并拒绝；不得静默改值或 fallback。 |
| `EDL-REQ-032` | capability 只能接受或拒绝用户确认的冻结设置；provider、硬件、codec、pixel format 或音频布局不得在同一任务中暗中切换。 |
| `EDL-REQ-033` | 用户修正目标或交付设置后产生新的预检请求；旧 preflight 结果不得继续授权新设置。 |

### 6.3 运行、取消、发布与 Open Output

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-034` | P0 第一代全应用最多一个 active Export；preflight、preparing、running 和 cancelling 都占用该 active 资格，terminal 后才释放。 |
| `EDL-REQ-035` | active Export 不锁住正常 Project 编辑、Undo/Redo 或 Save；这些动作不能影响正在运行的冻结请求。 |
| `EDL-REQ-036` | 单文件输出只有在完整渲染、验证并发布后才能显示 succeeded；临时文件、未验证文件或仅完成编码都不是成功。 |
| `EDL-REQ-037` | 失败或取消不得覆盖既有目标，也不得留下可被误认成正式结果的目标；任务临时文件应清理，无法清理时明确报告可定位的残留风险。 |
| `EDL-REQ-038` | 已成功发布目标后发生的非关键清理或 Open Output 失败不能把完整输出重新报告为导出失败；警告与发布结果分开。 |
| `EDL-REQ-039` | Cancel 幂等且协作式；重复点击不创建第二次取消、不强杀未知第三方状态，也不提前允许冲突发布。 |
| `EDL-REQ-040` | P0 成功后必须显示准确目标并让用户能定位结果；R0 `EXP-006` 的一键 Open Output 仍保持 P1 优先级，不因R1j基线被提升。P1多文件任务还应能定位每个输出或打开所属目录。 |
| `EDL-REQ-041` | 一旦提供 Open Output，它必须使用任务已经成功发布的准确目标，不读取当前草稿路径、另一标签或最近一次文件选择；打开失败保持独立状态。 |

### 6.4 标签、关闭与 Exit

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-042` | 切换标签时 active Export 继续运行并保持发起标签归属；后台标签显示可识别徽标/摘要，前台 Panel 不接管其任务。 |
| `EDL-REQ-043` | 关闭 active Export 所属标签时沿用 `OPEN-026`：显示任务版本、目标和进度，提供等待完成后关闭、协作取消后关闭、返回编辑。 |
| `EDL-REQ-044` | 选择等待或取消后关闭时，标签在真实 terminal 前保持存在且窗口响应；失败后是否继续关闭必须由用户可见流程处理，不能自动丢状态。 |
| `EDL-REQ-045` | 关闭产品窗口与应用 Exit 使用 Workspace 的同一汇总流程；active Export 的标签、目标、状态和选择必须进入摘要。 |
| `EDL-REQ-046` | Exit 发出取消不等于 terminal；窗口不得提前消失后在后台挂起，也不得在 Export 仍可能发布时释放其 Project。 |
| `EDL-REQ-047` | succeeded、failed 或 cancelled 的任务不制造独立 dirty 确认；关闭标签后的任务 UI 和迟到结果不得复活标签或投影到其他工程。 |

## 7. Retry 与按当前工程重新开始

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-048` | 产品必须把“原冻结请求重试”和“按当前工程重新开始”呈现为两个不同动作，并在动作前显示各自将使用的版本、媒体、目标和设置。 |
| `EDL-REQ-049` | 原冻结请求重试从头执行，不续写失败临时文件；它获得新执行身份，但引用同一冻结节目语义、媒体 revision、目标集合与交付设置。 |
| `EDL-REQ-050` | 原冻结请求重试不得读取新编辑、Undo/Redo结果、新保存文件、新媒体 revision、新目标、新 preset 内容或新设置来“修补”旧请求。 |
| `EDL-REQ-051` | 按当前工程重新开始必须重新冻结当前标签的 fresh Project/Sequence/媒体和用户确认的交付设置，建立新任务并完整 preflight。 |
| `EDL-REQ-052` | 重新开始可以把旧设置作为明确标识的草稿建议，但用户必须看到当前值与旧值差异；不得把预填等同于已确认。 |
| `EDL-REQ-053` | error/cancelled 只有在完整冻结请求仍可取得时才提供原请求重试；completed、active、draft 或缺失必要冻结事实时不显示可执行的旧请求 Retry。 |
| `EDL-REQ-054` | 原媒体恢复到旧请求所需的同一可证明revision后可以重试；媒体已changed、Replace、Relink到不同revision或Stream重选时，旧请求不得跟随变化。 |
| `EDL-REQ-055` | changed/offline/binding/decode问题通过Project中的Relink、Replace或重选Stream解决后，只影响当前Project与新的重新开始任务，不回写旧冻结请求；unverified在fresh完整observation、严格binding与全部Export能力满足时可建立新请求。 |
| `EDL-REQ-056` | 复查发现目标路径不变但外部对象或内容已变化时，旧覆盖确认失效；原请求重试必须重新显示准确路径并获得新确认，或保持阻止。新确认仍服从 EDL-REQ-028 的常规原子覆盖及明确竞争窗口。 |
| `EDL-REQ-057` | 原请求Retry只使用原目标；失败任务的旧冻结请求仍完整有效时，提供“以此版本导出到新目标”，完整preflight并确认准确新目标及覆盖状态后建立新请求和新任务，不读取当前工程新编辑或设置。旧冻结事实不完整、媒体revision无法证明或能力不再支持时阻止该入口。 |
| `EDL-REQ-058` | provider/capability 在重试时不再支持原设置，任务应以 capability 错误阻止；不得换 provider 后仍称为同一原请求重试。 |
| `EDL-REQ-059` | 旧请求因应用重启、保留期限、缺失输入或政策升级而 invalid 时，用户能看见原因、仍可查看的旧摘要，以及按当前工程新建导出的入口。 |
| `EDL-REQ-060` | Retry、Recheck、Relink、Replace、替换字体、修改交付设置和按当前工程重新开始必须是不同动作；它们均不得隐式建立baseline，恢复建议不得解析英文message。 |

## 8. P1 专业交付用途、Preset 与控制

### 8.1 用途优先

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-061` | 首次P1以本地审阅/分享、高质量本地母版和字幕交付等受控用途组织入口，而不是让用户先从codec名称猜测产品结果。 |
| `EDL-REQ-062` | 每种受控用途必须说明适合做什么、不适合做什么、预计产生哪些文件、画布/帧率/色彩/音频/字幕政策和可调整边界。 |
| `EDL-REQ-063` | 首次P1的本地审阅/分享、高质量本地母版和字幕交付用途都必须说明实际文件结果并具备完整预检与验收，而非只有名称。 |
| `EDL-REQ-064` | container、video、audio 等技术名称可以在设置详情中可见，但不得把“支持某 codec”直接宣传为已经支持对应专业用途或发布政策。 |
| `EDL-REQ-065` | 当前两个固定 H.264/AAC MP4 preset 只代表技术基础；R1j 不把它们自动升级为首次 P1 用途集合或正式分发政策。 |

### 8.2 Preset 生命周期

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-066` | 内置 preset 使用稳定、面向用途的名称和摘要，并能展开查看实际 container、video、audio、尺寸、帧率、色彩、质量和字幕交付设置。 |
| `EDL-REQ-067` | 内置 preset 不被用户原地静默改写；用户要修改时先复制为用户 preset，使默认政策与自定义结果可区分。 |
| `EDL-REQ-068` | 用户可以命名、复制、修改、保存和删除自己的 preset；名称冲突必须阻止或显式消歧，不能覆盖另一 preset 而不提示。 |
| `EDL-REQ-069` | 删除只适用于用户 preset；正在被 draft、queued 或 active 请求引用时，删除不改变已冻结请求，并清楚说明影响。 |
| `EDL-REQ-070` | 恢复默认值只恢复内置 preset 的默认集合/可见设置或创建干净副本，不删除、覆盖或改写用户 preset。 |
| `EDL-REQ-071` | preset 不保存目标路径、Project/Sequence identity、媒体、主要 Caption Track、覆盖确认或当前标签；这些每次任务重新明确。 |
| `EDL-REQ-072` | preset 在任务入队或启动后被修改、重命名、删除或更新，不改变该任务冻结的具体交付设置；报告仍能解释当时实际使用值。 |

### 8.3 用户可理解的设置

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-073` | container 控制说明产生的文件类型与兼容用途，不只显示扩展名；不支持的 container/stream组合在启动前拒绝。 |
| `EDL-REQ-074` | video 控制说明是否有视频、编码用途和可见质量政策；不提供无约束 provider option 字典或“自动选择最快”黑盒。 |
| `EDL-REQ-075` | audio 控制说明是否交付节目 mix、声道布局、受控质量及是否有音频；不得读取 Preview 监听 volume/mute或meter。 |
| `EDL-REQ-076` | 尺寸控制以冻结的Sequence节目画布为构图真相；若未来P1支持受控派生交付尺寸，必须明确fit/center/padding/crop政策并提供提交前预览，不得按窗口或源媒体猜测、反写Sequence或形成第二份节目构图真相。 |
| `EDL-REQ-077` | 帧率控制显示当前 Sequence edit rate、是否保持或执行受控派生；任何帧率变化都必须有明确时间/画面政策，不交给 provider 默认。 |
| `EDL-REQ-078` | 色彩控制使用冻结 program color intent 和受支持交付目标，明确 SDR/HDR等范围；不把 monitor、scope或窗口观感当设置。 |
| `EDL-REQ-079` | 质量控制使用用户可理解的受控等级、用途或明确数值范围，并能解释体积/质量/速度取舍；不同 provider 数值不得伪装等价。 |
| `EDL-REQ-080` | 字幕控制明确主要 Caption Track、语言、无字幕、Burn-in、SRT sidecar 或组合；embedded captions 不显示为当前能力。 |
| `EDL-REQ-081` | 修改任一设置后立即使旧 preflight/capability 观察 stale，并在再次启动前重新验证完整组合。 |
| `EDL-REQ-082` | 不支持值、组合或用途不得保存成看似可运行的 preset；若因环境变化而不再支持，preset可保留但必须标为 blocked并解释。 |

## 9. P1 多文件交付

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-083` | P1 交付请求一次产出一个视频成片，外加可选的主要 Caption Track SRT sidecar：视频在该请求内是 clean（无字幕）或 Burn-in 成片之一，由该任务的 caption 策略决定；需要 clean 与 Burn-in 两种画面时用户分别创建两个交付任务，同一请求不产出两份视频。 |
| `EDL-REQ-084` | clean 成片与 Burn-in 成片是两个可区分画面输出，属于不同交付任务；选择 Burn-in 不得暗中改写同一任务已请求的 clean 成片，也不得要求用户在同一次请求内接受第二种画面。 |
| `EDL-REQ-085` | 同一请求中的 Burn-in 视频与 SRT sidecar 必须冻结同一主要 Caption Track、语言、cue时间和媒体/Project版本；sidecar只携带文本与时间。 |
| `EDL-REQ-086` | 用户在提交前看到本请求全部输出的用途、文件名、扩展名、目录、字幕语言、Burn-in/sidecar关系和覆盖状态；另需 clean 或 Burn-in 的另一画面时，用户为它单独提交并单独确认。 |
| `EDL-REQ-087` | 多目标默认由一个明确根目录和可预览命名规则组织，也允许按已选产品政策调整；不得把文件分散到不可预测的最近目录。 |
| `EDL-REQ-088` | 自动命名必须对同一组版本产生唯一、稳定、文件系统合法且可预览的结果；冲突不能靠运行时追加随机后缀静默解决。 |
| `EDL-REQ-089` | 同一请求内部目标彼此重名、规范路径碰撞、成片与sidecar扩展冲突或命中目录时，preflight 阻止并定位全部冲突。 |
| `EDL-REQ-090` | 外部既有目标的覆盖确认必须列出完整冲突集合和每项用途；批量确认不得包含未显示目标或后来新增目标。 |
| `EDL-REQ-091` | 首次P1多文件采用逐文件原子并允许明确partial success：每个文件独立完整、验证并安全发布，某项失败不回滚已经成功发布的其他项；受控集合整体原子只作为后续增量。 |
| `EDL-REQ-092` | 每一个已发布文件自身都必须完整、验证通过且不由半成品冒充；结果报告逐项列出published/failed/cancelled/not attempted。 |
| `EDL-REQ-093` | Sidecar succeeded不得使Burn-in显示succeeded，Burn-in succeeded也不得使sidecar显示succeeded；存在成功与失败/取消/未尝试混合结果时，总任务必须持续显示partially succeeded而非完整成功。 |
| `EDL-REQ-094` | Burn-in字体/字形/布局/渲染错误只阻塞或失败对应画面路径；SRT文本/时间/发布错误只归属sidecar，不回滚其他已经完整验证并发布的文件。 |
| `EDL-REQ-095` | 用户取消多文件任务时，已经完整发布的文件保持发布，其他项准确标为cancelled/not attempted；覆盖确认逐项目标准确目标，不自动重试失败项、不暗中覆盖成功项，任何新执行仍需明确请求和必要确认。 |
| `EDL-REQ-096` | embedded caption、其他字幕格式和多语言同屏不因多文件能力存在而自动获得入口或 fallback。 |

## 10. P1 队列、批量版本与后台任务

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-097` | 首次P1提供可见等待队列，每个任务独立冻结、可定位、可取消、可重试并有独立结果；不提供一次冻结的通用命名版本工作台，也不优先建设跨工程批次管理。 |
| `EDL-REQ-098` | queued 任务在用户确认入队时冻结，不等到执行开始才读取届时 Project；排队期间编辑只影响当前 Project和新任务。 |
| `EDL-REQ-099` | 每个队列项显示工程标签、Sequence、冻结时间/版本摘要、用途或 preset、范围、目标集合、状态、阻塞和结果。 |
| `EDL-REQ-100` | 用户逐次创建的多个交付任务在等待队列中分别显示具体用途、文件和冻结版本；首次P1不得用“导出全部”建立未知组合或通用命名版本集合。 |
| `EDL-REQ-101` | 队列排序、暂停或优先级若提供，只改变尚未开始任务的调度，不改变其冻结输入、目标或交付设置。 |
| `EDL-REQ-102` | 取消 queued 项应在不创建正式输出或渲染临时文件的情况下 terminal；取消 active 项继续服从协作取消。 |
| `EDL-REQ-103` | 队列中一个任务 failed/cancelled 不得自动把其他任务标为失败或修改其请求；是否继续后续项必须有明确、可见政策。 |
| `EDL-REQ-104` | 当前编辑、Preview、Save、标签切换和其他后台任务与 Delivery 队列保持标签/任务隔离；资源压力可降级进度或排队，但不得改变输出语义。 |
| `EDL-REQ-105` | 后台标签的完成或失败通知带工程名与任务用途；普通进度不反复打断当前编辑，详细状态仍留在所属任务。 |
| `EDL-REQ-106` | 第一代“全应用最多一个active Export”继续适用于首次P1；多个已冻结任务只进入可见等待队列，不因线程或worker能力扩展并发。 |
| `EDL-REQ-107` | queued、preflight、preparing、running和cancelling任务只存在于当前应用会话；正常Exit必须明确汇总并处理queued/active任务，异常重启后队列为空，不显示中断任务卡、不自动重跑或继续。 |
| `EDL-REQ-108` | 本文不预选线程池、worker、进程、subprocess、composition owner、调度算法或持久任务 schema。 |

## 11. 可靠性、可重复性与报告

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-109` | 冻结输入必须覆盖 Project/Sequence版本、节目范围、Media identity/revision/binding、节目设置、mix、Color、Effects、Titles/Captions和交付设置。 |
| `EDL-REQ-110` | 媒体文件在 preflight、首次消费、重开或发布前何时复核由后续 Contract 定义，但产品结果必须能发现可证明的 changed并阻止错误发布。 |
| `EDL-REQ-111` | 媒体在运行中 changed、offline、binding不再匹配或无法验证时，任务失败或 stale，未满足发布政策的正式目标保持不变。 |
| `EDL-REQ-112` | proxy/cache 可以帮助 Preview或未来优化执行，但不能暗中替代最终交付源；默认要求原媒体，stale cache不得使用。 |
| `EDL-REQ-113` | 如果未来允许经验证等价的交付缓存，用户报告必须说明使用了什么及等价依据，并经独立产品/Contract授权；R1j不作该批准。 |
| `EDL-REQ-114` | 相同冻结输入和交付设置应保持节目内容、范围、帧率/时间、画布、mix、色彩、效果、文字、字幕选择和目标关系语义一致。 |
| `EDL-REQ-115` | 语义可重复不默认承诺不同机器、provider revision、库版本或运行次数产生 bit-identical 文件；影响结果的能力/政策变化必须可追踪。 |
| `EDL-REQ-116` | report 至少让用户知道导出的工程标签与Sequence、冻结时点/版本、dirty提示、范围、节目设置、媒体检查结论、交付设置和目标结果。 |
| `EDL-REQ-117` | report 应解释实际使用的 program mix、program color intent、已交付Effects、Titles/Captions、主要字幕轨与Burn-in/sidecar选择，不显示monitor-only状态。 |
| `EDL-REQ-118` | report 应解释 provider/profile/capability identity、明确用户确认、受控假设、警告和不支持项；当前 reference provider不能被报告措辞包装成正式发布批准。 |
| `EDL-REQ-119` | 每个目标报告路径、用途、覆盖结果、published/failed/cancelled/not attempted、可用时的大小/时长/验证摘要和Open Output独立结果。 |
| `EDL-REQ-120` | failed/cancelled/stale任务也保留足以解释输入、阶段、错误、影响范围、清理和恢复动作的报告；失败报告不能声称产生有效输出。 |
| `EDL-REQ-121` | 应用跨重启保留有界近期终态摘要，至少识别工程/Sequence、用途、目标、终态和完成时间；按`OPEN-079`最多保留20项且最长30天，任一边界先到即清理，用户可手动清除摘要。完整report由用户显式选择保存并独立保留；摘要默认不上传、不无条件记录完整路径或敏感内容，也不恢复未完成队列。本文仍不设计文件格式或schema。 |

## 12. 错误、恢复与失败原子性

### 12.1 错误分类

| 错误族 | 用户必须看见的区别 | 典型恢复 |
| --- | --- | --- |
| media offline / changed / unverified | 找不到、与预期变化、没有持久变化比较基准是不同事实 | offline/changed走恢复、Relink或Replace；unverified取得fresh完整证据后新建导出 |
| binding / stream | 不能证明所选物理 Stream | 严格重选或修复，不猜其他流 |
| decode | 已有引用但无法可靠读取内容 | 修复媒体/runtime后重试或新建 |
| effect | missing、unsupported、runtime failure 与参数非法 | 修复/移除/修改设置后新建，不静默 bypass |
| font / text | font missing、glyph missing、layout 与 Burn-in render 分开 | 替换字体、修正内容或只处理合法sidecar |
| color | input interpretation、metadata conflict、program intent、交付目标与执行能力分开 | 确认/修复媒体或修改交付设置 |
| audio | channel intent、mix、effect、decode 与交付能力分开 | 修正节目或交付设置，不读监听音量 |
| capability | preset组合、provider、encoder/mux/filter或平台能力不支持 | 选择受支持设置或安装/发布批准的能力 |
| target / disk / permission / overwrite | 路径、冲突、空间、权限和覆盖授权分开 | 改路径、腾空间、修权限、重新确认 |
| validation / publication | 临时结果未通过验证或无法安全发布 | 保留旧目标，修复原因后重试 |
| cancelled / stale / unknown | 用户取消、依赖变化与未分类故障分开 | 查看报告并采取对应动作 |

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-122` | 错误至少覆盖上表各族，并说明所属标签、任务、Sequence、范围、目标/对象、发生阶段和 Project是否变化。 |
| `EDL-REQ-123` | 错误恢复建议必须由稳定语义和结构化事实驱动；英文 provider/PyAV/FFmpeg/OS message 只可作诊断，不能决定按钮。 |
| `EDL-REQ-124` | media offline、changed、unverified、binding 和 decode 不得压成一个“素材错误”；每类只提供真实可行的恢复动作。 |
| `EDL-REQ-125` | effect、font、color、audio和caption错误必须定位受影响节目对象/范围与输出路径，不能只显示全局“渲染失败”。 |
| `EDL-REQ-126` | capability错误必须列出不支持的冻结组合；不得建议会改变结果但未让用户确认的静默fallback。 |
| `EDL-REQ-127` | target、覆盖、磁盘、权限和publication错误必须说明旧目标是否保持、临时文件是否清理以及哪些输出未发布。 |
| `EDL-REQ-128` | 未知错误仍须保留任务、阶段、影响范围和诊断入口；不得清除冻结摘要或建议无差别接受媒体。 |
| `EDL-REQ-129` | Retry、Recheck、Relink、Replace、重选Stream、替换字体、修改Project、修改交付设置和按当前工程重新开始均保持独立名称与结果；不存在Accept Current Media动作。 |
| `EDL-REQ-130` | 单文件失败/取消/stale不改变Project、history、dirty和原媒体；发布前的失败/取消/stale保持既有目标，不发布半成品。成功提交后不再报告取消或回滚；确认覆盖的竞争边界按EDL-REQ-028。多文件逐项原子结果只改变各自准确目标，不回滚其他成功项，也不反写Project。 |
| `EDL-REQ-131` | 发布前失败不得留下可被普通 Open Output 当作成功的最终文件；发布后的外部文件被用户修改不反向改变任务当时的成功事实。 |
| `EDL-REQ-132` | 恢复操作若会修改 Project，必须由所属领域形成自己的显式、原子、可撤销事务；Delivery 不代为提交。 |

## 13. Audio、Color、Effects 与 Titles/Captions 交接

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-133` | Audio 交付消费冻结 Project/program mix，包括已交付Clip/Track level、mute/solo、channel intent及后续受支持pan/routing/automation/effects。 |
| `EDL-REQ-134` | Export 不读取应用监听 volume/mute、audio device状态、meter、peak hold、visual-only 或 Preview latency；这些都不是节目 mix。 |
| `EDL-REQ-135` | Audio能力不能执行冻结mix、channel layout、effect或时间政策时在启动前阻止；不得输出旧mix、错误声道、静音或部分Track冒充成功。 |
| `EDL-REQ-136` | 响度分析/normalization与最终Delivery标准保持不同概念；首次P1受控用途不自动承诺具体响度标准，后续增加标准须独立评审且不得越权改写R1f。 |
| `EDL-REQ-137` | Color 使用冻结的input interpretation、program color intent与已交付校色；monitor、显示器、scope、safe area、overlay、zoom和bypass不进入输出。 |
| `EDL-REQ-138` | 颜色missing metadata必须按R1g/`OPEN-037`绑定准确标签、Asset/Stream、media revision与fresh observation后由用户明确确认；未确认以及conflict、unknown、unsupported、changed或stale均阻止可靠Export。仅baseline为空的unverified不替代颜色确认，也不在其他证据满足时单独阻止；当前backend默认或技术假设不能替代该确认。 |
| `EDL-REQ-139` | 交付色彩目标与program color intent、preset用途和执行能力不一致时明确阻止或要求用户修改设置；不让provider默认决定。 |
| `EDL-REQ-140` | Effects 使用冻结的stack、Transform、Opacity、compositing、transition、mask和keyframe节目意图；missing/unsupported/failure不得静默bypass。 |
| `EDL-REQ-141` | Titles/Graphics 使用冻结文字、形状、布局、字体、颜色、Fade和Timeline合成语义；字体fallback受限预览不成为可靠输出输入。 |
| `EDL-REQ-142` | Captions 使用冻结的明确主要Caption Track、语言、cue、统一样式和用户选择；未选主要轨但请求字幕交付时在启动前阻止。 |
| `EDL-REQ-143` | Burn-in 使用主要轨视觉样式、字体、节目布局和颜色；SRT sidecar只交付文本与时间，两者分别检查、分别报告。 |
| `EDL-REQ-144` | 字幕封装、其他sidecar格式、多语言包和advanced Delivery可以以后评审，但embedded captions当前不在授权范围且无入口。 |
| `EDL-REQ-145` | Delivery 对Audio、Color、Effects、Titles/Captions只消费已审核且已交付的持久语义；本稿不增加、删除或重解释这些领域能力。 |

## 14. P0 / P1 / P2 分层与范围边界

| 层级 | 本文产品范围 | 完成含义 |
| --- | --- | --- |
| P0 | 当前 Sequence 全节目本地成片；冻结当前内存工程；单一 active Export；目标/覆盖分离；preflight/运行/取消/成功/失败；单文件失败原子；准确目标定位及任何Open Output尝试与发布结果分离；标签关闭/Exit；原请求重试与当前工程新建的清楚区分；基础报告与错误恢复 | 只有真实消费全部当前已交付节目语义并通过场景验收，才形成可靠本地闭环 |
| 首次 P1 | R0 `EXP-006`一键Open Output；本地审阅/分享、高质量本地母版、字幕交付等受控用途及preset管理/参数；一组显式Sequence In/Out；逐文件原子且允许明确部分成功的一个视频（clean 或 Burn-in）+ 可选 SRT sidecar 交付；单active执行与可见等待队列；单任务详细report、近期终态摘要与用户显式保存完整report | 每项必须端到端可用；不包含通用命名版本工作台、多个命名范围集合、批量范围导出或跨工程高级批次管理 |
| P2 | 本地多Sequence交付集合、组织级preset/政策、更高级QC/报告、本地高级音频与字幕交付等候选方向 | 每项仍需独立Product/Architecture/Contract评审，不由本稿自动授权 |
| 当前明确排除 | 云上传/平台发布/协作/云工程、Interchange格式、插件SDK、第三方扩展、新render/codec/provider架构、实现计划、embedded captions | 不显示入口，不作为P0/P1完成声明 |

| 详细要求 | 产品行为 |
| --- | --- |
| `EDL-REQ-146` | P0 只承诺显式当前 Sequence 全节目，不借当前Core多Timeline容器能力暴露未设计的多Sequence导出。 |
| `EDL-REQ-147` | 首次P1只有受控用途、preset、参数、一组In/Out、逐文件原子多文件结果、可见等待队列、单任务report和终态摘要/显式保存行为全部真实交付后，才可声称完成。 |
| `EDL-REQ-148` | P2方向不自动成为Project字段、菜单、disabled控件、provider能力或实施任务；需要独立审核。 |
| `EDL-REQ-149` | 云发布、工程交换、插件和embedded captions不得以“高级preset”“sidecar”或“provider支持”为名进入本地Delivery。 |
| `EDL-REQ-150` | 正式发布provider、受控build、installer、SBOM和法律审批继续由ADR/未来发布工作拥有；R1j不批准当前libx264 reference。 |

## 15. 已锁定产品决定与历史取舍

本节记录产品负责人已经锁定的七项行为。锁定结果是第5–14节Requirement与第17节场景的权威输入；“历史取舍”只解释未采用方案，不构成可并行实施的产品政策。R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，且本次审核不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、Delivery实现或代码。

| 决定 ID | 已锁定产品行为 | 用户会看到什么 | 非权威历史取舍 |
| --- | --- | --- | --- |
| `OPEN-010` | 采用方案A：失败任务并列显示“重试原任务”和“按当前工程新建导出”，并在执行前展示冻结版本与当前版本差异 | 原目标旧版本通过“重试原任务”从头执行；当前工程通过另一主要动作建立新任务 | 未采用单一“再次导出”向导，也未把两个主要动作分散到任务区与编辑区 |
| `OPEN-040` | 采用方案A：首次P1以本地审阅/分享、高质量本地母版和字幕交付等受控用途起步，提供内置preset、可复制用户preset、受控参数、单任务详细report和可见等待队列 | 用户逐次创建用途明确的任务；一个任务内可交付“一个视频（clean 或 Burn-in）+ 可选 SRT sidecar”，需要两种画面时分别创建任务 | 一次冻结的通用命名版本工作台与高级跨工程批次不属于首次P1完成条件，保留为后续P1增量 |
| `OPEN-070` | 采用方案B：多文件逐文件原子并允许明确partial success；每个文件独立完整、验证并安全发布，某项失败不回滚其他成功项 | 总任务在混合结果时显示“部分成功”，逐项显示published/failed/cancelled/not attempted；取消、覆盖、新执行和report均按逐项目标准确表达 | 受控集合整体原子和任务提交时选择两套原子政策均未纳入首次P1；集合原子可作为后续增量 |
| `OPEN-071` | 采用方案A：未完成队列只存在于当前应用会话，不跨重启保存或恢复pending/running请求、执行状态或中断任务卡 | 正常Exit先明确处理queued/active任务；异常重启后队列为空，不自动重跑或继续 | 未采用保存冻结请求后重提，也未采用检查点续作；终态近期摘要由`OPEN-073`独立拥有 |
| `OPEN-072` | 采用方案A：首次P1支持当前Sequence的一组显式In/Out，使用精确帧边界并与全Sequence导出明确区分 | 摘要显示起点、终点、范围时长和“范围导出”；非法、空或越界范围在启动前阻止 | 多个命名范围集合和批量范围导出未纳入；In/Out跨重开持久性留给Timeline/Workspace后续产品交接，不预选schema或owner |
| `OPEN-073` | 采用方案C：应用跨重启保留有界的近期终态任务摘要，完整report由用户显式保存 | 近期摘要至少识别工程/Sequence、用途、目标、终态和完成时间，并与用户保存的完整report清楚区分；`OPEN-079`进一步锁定最多20项、最长30天、任一边界先到即清理且可手动清除 | 未采用仅当前会话，也未默认保留完整report历史；文件格式、字段、路径脱敏和诊断交接仍待后续Contract/Diagnostics，不改变`OPEN-013`或`OPEN-014` |
| `OPEN-074` | 采用方案B：失败任务的旧冻结请求仍完整有效时，允许“以此版本导出到新目标”；它完整preflight并建立新请求、新任务 | 原目标旧版本是Retry；新目标旧版本是新任务；当前工程也是新任务。三者名称、输入、目标和差异清楚可见 | 未采用禁止旧版换目标，也未采用统一组合式“再次导出”流程；旧冻结事实不可证明时入口直接阻止 |

## 16. 跨领域职责边界

| 领域 | 继续拥有 | Delivery 消费/拥有 | Delivery 不得越权 |
| --- | --- | --- | --- |
| Core Project | 每标签持久工程真相与合法节目承载 | 冻结可消费的Project版本 | 反写Project、创建第二份节目模型 |
| Timeline | Sequence、轨道、Clip、节目内容结束、精确时间和显式范围 | 冻结Sequence与范围、拥有任务目标/结果 | 用navigation/playhead/像素重算时间 |
| Media | Asset/Stream identity、binding、可空expected revision、offline/changed/unverified、Relink/Replace | 冻结媒体依赖、检查并报告可用性 | 建立baseline、猜Stream、改变revision |
| Audio | Project/program mix与节目音频意图 | 交付冻结mix及其结果 | 读取监听音量、meter或选择DSP架构 |
| Color | input interpretation、program color intent与校色 | 交付冻结色彩意图并报告确认/假设 | 用monitor/backend默认替代产品确认 |
| Effects | transition/effect/compositing/mask/keyframe语义 | 消费冻结效果结果 | 静默bypass或设计render graph |
| Titles/Captions | 图文对象、字体、Caption Track/cue、主要轨与样式 | 冻结Burn-in/sidecar选择并拥有输出结果 | 选择主要轨、改cue或授权embedded caption |
| Preview | Source/Program观察、transport与monitor-only辅助 | 无；可提供用户核对入口 | 定义Delivery或把overlay写入输出 |
| Workspace | 标签、前台上下文、Close、窗口关闭与Exit | 任务归属、状态徽标和结果通知 | 建立另一套标签/Exit政策 |
| Delivery | 冻结任务、交付设置、preset、目标、多文件政策、队列、报告、验证与发布结果 | 本领域真相 | 修改Project/history/dirty或预选内部owner |
| Architecture / ADR | owner、依赖、provider、组合、分发与替换触发 | 后续承接本产品行为 | 用现有对象图缩小Product目标 |
| Contract / tests | DTO/API、状态/错误、格式、原子与重复性验证 | 后续固定公开行为 | 以当前有限Contract覆盖目标产品上限 |

## 17. 产品验收场景

所有场景只描述用户路径与可观察结果，不规定Python类型、schema、线程、worker、进程、provider或UI控件布局。第15节七项锁定决定是场景的直接验收输入；历史取舍不构成替代通过路径。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `EDL-SC-001` | dirty工程当前Sequence含已保存节目画布与多轨节目 -> 提交前确认画布/方向 -> 导出全Sequence -> 导出中修改当前Sequence并Save | 任务明确冻结未保存版本与提交时的持久节目画布；输出范围为`[0,节目内容结束)`；后续画布/节目修改与Save只影响下一任务，Export不清dirty | `EDL-REQ-016`–`EDL-REQ-025` |
| `EDL-SC-002` | 在节目EOS后放marker/playhead并扩展导航 -> 导出 | 输出不含尾部空白；marker与导航范围仍在Project/会话中，不被Delivery改写 | `EDL-REQ-017`–`EDL-REQ-020` |
| `EDL-SC-003` | 空Sequence、全gap、无受支持节目内容或当前Sequence未配置节目画布时分别提交 | preflight明确阻止，不生成成功空文件、不复用上一输出；缺少画布时引导进入Sequence设置，不在Export中创建临时画布 | `EDL-REQ-019`、`EDL-REQ-024`–`EDL-REQ-025` |
| `EDL-SC-004` | 选择新目标 -> 取消；再选既有目标 -> 拒绝覆盖；最后确认覆盖 | 路径选择与覆盖分离；前两次无任务/文件变化，最后一次只授权准确目标 | `EDL-REQ-025`–`EDL-REQ-028` |
| `EDL-SC-005` | 覆盖确认后由外部修改目标，再运行到发布 | 发布前复查发现变化则旧确认stale，任务保留外部对象并提供重新确认/新请求路径；最后复查后的变化按EDL-REQ-028明确接受的竞争窗口处理 | `EDL-REQ-028`、`EDL-REQ-056` |
| `EDL-SC-006` | 制造不支持的尺寸/帧率/color/audio/caption组合 | 渲染启动前列出冲突并拒绝；不换provider、codec、布局或字幕政策 | `EDL-REQ-029`–`EDL-REQ-033` |
| `EDL-SC-007` | 运行导出并反复隐藏/打开Panel、切换工作区和标签 | 任务继续且状态归属原标签；重开Panel显示fresh阶段/进度，其他标签不接管 | `EDL-REQ-013`–`EDL-REQ-015`、`EDL-REQ-042` |
| `EDL-SC-008` | running时Cancel并立即再次Cancel | 进入cancelling直到真实terminal；重复动作幂等；无成功假象或冲突任务 | `EDL-REQ-010`、`EDL-REQ-037`、`EDL-REQ-039` |
| `EDL-SC-009` | cancel/error发生在准备、渲染、验证和发布前各阶段 | 既有目标不被覆盖；临时结果不冒充正式文件；清理失败有独立残留提示 | `EDL-REQ-036`–`EDL-REQ-039` |
| `EDL-SC-010` | 成功发布后点击Open Output，模拟系统打开失败 | 任务和receipt仍为succeeded，只显示准确目标的独立Open Output错误 | `EDL-REQ-011`、`EDL-REQ-038`、`EDL-REQ-040`–`EDL-REQ-041` |
| `EDL-SC-011` | A导出中切到B并编辑/保存B，再切回A | A任务继续使用A冻结版本，B无A进度/错误；全局命令只作用B | `EDL-REQ-034`–`EDL-REQ-035`、`EDL-REQ-042` |
| `EDL-SC-012` | 关闭active Export所属标签，依次选择等待、取消、返回编辑 | 等待/取消在真实terminal前保持标签与窗口响应；返回编辑不改任务；结果不复活其他标签 | `EDL-REQ-043`–`EDL-REQ-047` |
| `EDL-SC-013` | active Export时从菜单Exit和关闭窗口各执行一次 | 两入口使用同一Workspace汇总；显示标签/目标/状态；terminal前不消失或释放Project | `EDL-REQ-045`–`EDL-REQ-046` |
| `EDL-SC-014` | 10:00任务失败 -> 10:05修改字幕和mix -> 查看恢复动作 | 并列显示“重试原任务”和“按当前工程新建导出”，且执行前能分辨旧冻结版与当前版；任何动作都不暗中混合版本 | `EDL-REQ-048`–`EDL-REQ-052`、`OPEN-010` |
| `EDL-SC-015` | 对失败任务执行原请求Retry | 新执行从头开始，仍使用原Project/媒体/目标/设置；不续写temp、不读取新编辑 | `EDL-REQ-049`–`EDL-REQ-050` |
| `EDL-SC-016` | 对失败任务按当前工程重新开始 | 新任务重新冻结并preflight；旧设置若预填清楚标为草稿，当前差异可见 | `EDL-REQ-051`–`EDL-REQ-052` |
| `EDL-SC-017` | 失败后正式Import新Asset、Replace、Relink不同revision或重选Stream，再点原Retry | 旧请求不跟随Project变化；显示invalid/blocked并引导按当前工程新建 | `EDL-REQ-053`–`EDL-REQ-055` |
| `EDL-SC-018` | provider/capability变化后Retry原任务 | 明确报告原组合不再支持，不换provider；当前工程新建仍需用户选择受支持设置 | `EDL-REQ-058`–`EDL-REQ-060` |
| `EDL-SC-019` | 浏览首次P1交付入口，不查看codec详情先选择用途 | 用户从本地审阅/分享、高质量本地母版或字幕交付的用途、文件结果和限制选择；可复制preset并展开受控技术值，无通用命名版本工作台或跨工程批次入口 | `EDL-REQ-061`–`EDL-REQ-082`、`OPEN-040` |
| `EDL-SC-020` | 复制内置preset -> 改名/修改/保存 -> 删除 -> 恢复默认 | 内置不被改写；用户preset生命周期清楚；恢复默认不删除用户内容 | `EDL-REQ-066`–`EDL-REQ-072` |
| `EDL-SC-021` | 任务入队后修改/删除其来源preset | queued任务实际设置不变，报告仍解释冻结值；preset列表按当前状态更新 | `EDL-REQ-069`、`EDL-REQ-072` |
| `EDL-SC-022` | 分别调整container/video/audio/尺寸/帧率/color/quality/caption并制造冲突 | 每项作用与取舍可理解；冲突在启动前拒绝且不保存成可运行preset | `EDL-REQ-073`–`EDL-REQ-082` |
| `EDL-SC-023` | 同一冻结版本分别创建 clean 成片任务与 Burn-in 成片任务，其中 Burn-in 任务同时请求 SRT | 每个任务在提交前显示本请求输出的名称/目录/语言/覆盖；两个任务共享同一冻结版本与主要轨但互不覆盖，Burn-in 任务的视频与 SRT sidecar 各自独立执行、验证和发布 | `EDL-REQ-083`–`EDL-REQ-090` |
| `EDL-SC-024` | Burn-in字体失败但SRT合法并成功发布 | SRT保持独立成功，Burn-in标为failed；总任务显示partially succeeded并逐项报告，不回滚SRT、不显示完整交付成功 | `EDL-REQ-091`–`EDL-REQ-095`、`OPEN-070` |
| `EDL-SC-025` | SRT发布失败但Burn-in已完整验证并发布 | Burn-in保持独立成功，SRT标为failed；总任务显示partially succeeded，任何后续执行都需明确请求且不暗中覆盖Burn-in | `EDL-REQ-092`–`EDL-REQ-095`、`OPEN-070` |
| `EDL-SC-026` | 多目标存在重名、规范路径碰撞与外部既有文件 | preflight一次列出完整冲突集合；不随机改名、不覆盖未确认文件 | `EDL-REQ-086`–`EDL-REQ-090` |
| `EDL-SC-027` | P1连续入队A/B两个标签的任务，然后修改两个Project | 每项在入队时冻结并显示原标签/Sequence/版本；后续编辑不改变队列项 | `EDL-REQ-097`–`EDL-REQ-100` |
| `EDL-SC-028` | 重排/暂停queued任务并取消其中一项 | 只改变尚未开始的调度；冻结输入不变；取消项无正式或临时输出 | `EDL-REQ-101`–`EDL-REQ-103` |
| `EDL-SC-029` | 队列首项失败，观察后续项 | 首项错误不改其他请求；是否继续遵守可见政策，不由异常隐式决定 | `EDL-REQ-103` |
| `EDL-SC-030` | 有队列时切标签、Preview、Save并等待后台通知 | 编辑保持响应且状态隔离；完成/失败通知含工程名，普通进度不反复打断 | `EDL-REQ-104`–`EDL-REQ-105` |
| `EDL-SC-031` | 有queued/active任务时分别正常Exit与异常重启 | 正常Exit明确汇总并处理任务；异常重启后未完成队列为空，不出现中断任务卡、不自动重跑或继续；近期终态摘要不被误作恢复队列 | `EDL-REQ-008`、`EDL-REQ-107`、`OPEN-071`、`OPEN-073` |
| `EDL-SC-032` | 用同一冻结输入和设置重复执行两次 | 节目内容、时间、画布、mix、color、effects、titles/captions与目标关系语义一致；provider差异可追踪 | `EDL-REQ-109`–`EDL-REQ-119` |
| `EDL-SC-033` | 导出期间原媒体被替换或修改 | 任务检测到可证明变化后不发布错误结果；报告说明媒体与阶段，Project不变 | `EDL-REQ-110`–`EDL-REQ-111` |
| `EDL-SC-034` | 原媒体offline但proxy/cache仍可播放 | Export明确阻止，不用proxy/cache冒充最终源；Preview缓存不变成成功证据 | `EDL-REQ-112`–`EDL-REQ-113` |
| `EDL-SC-035` | 查看success、failed、cancelled、stale四类报告 | 每份都能解释冻结输入、设置、能力、假设、目标、结果和恢复；只有success声称有效输出 | `EDL-REQ-116`–`EDL-REQ-121` |
| `EDL-SC-036` | 分别制造media/binding/decode/effect/font/color/audio/capability/disk/permission/publication错误 | 错误分类、影响范围与恢复动作不同，不解析英文message或统一建议Retry | `EDL-REQ-122`–`EDL-REQ-129` |
| `EDL-SC-037` | 失败/取消/stale后检查Project、Undo/Redo、dirty和旧目标 | Project、history、dirty均保持；发布前失败/取消/stale保留目标，成功发布与竞争边界按EDL-REQ-028/130；Delivery没有反向Project事务 | `EDL-REQ-130`–`EDL-REQ-132` |
| `EDL-SC-038` | 调整Project mix与监听volume/meter后导出 | 输出使用冻结Project mix；监听volume/mute、meter和device状态完全不影响成片 | `EDL-REQ-133`–`EDL-REQ-136` |
| `EDL-SC-039` | 打开scope/safe area/bypass，分别使用已确认和未确认missing color素材导出 | monitor辅助不进输出；已确认按冻结意图工作，未确认项阻止且不被backend假设绕过 | `EDL-REQ-137`–`EDL-REQ-139` |
| `EDL-SC-040` | Sequence含Effects、Titles与主要Caption Track，分别请求无字幕/Burn-in/SRT | 已支持节目语义全部冻结且一致；effect/font/caption错误各自定位；embedded caption无入口 | `EDL-REQ-140`–`EDL-REQ-145` |
| `EDL-SC-041` | P0查看完整Sequence；首次P1设置一组In/Out；再检查多Sequence/多命名范围/云发布/Interchange/plugin/embedded入口 | P0完整节目保持不变；P1摘要显示精确起止、时长和范围身份，非法/空/越界阻止且不从selection等猜测；多个命名范围、批量范围及其他未授权能力无入口 | `EDL-REQ-017`–`EDL-REQ-021`、`EDL-REQ-146`–`EDL-REQ-150`、`OPEN-072` |
| `EDL-SC-042` | 依次完成success、partially succeeded、failed、cancelled、stale任务 -> 超过20项或30天 -> 手动清摘要 -> 显式保存一份完整report -> 重启应用 | 任一数量/期限边界先到即清理且用户可手动清除；应用摘要不无条件暴露完整路径/敏感内容，用户保存的完整report可独立定位且不被摘要清理删除，摘要不冒充完整报告或可恢复队列 | `EDL-REQ-008`、`EDL-REQ-116`–`EDL-REQ-121`、`OPEN-073`、`OPEN-079` |
| `EDL-SC-043` | 失败任务原目标不可用 -> 当前工程已修改 -> 分别查看原目标Retry、新目标旧版本、当前工程三个动作 | 原目标Retry保持旧冻结请求和原目标；“以此版本导出到新目标”验证旧事实、确认新目标并建立新任务且不读当前工程；当前工程新建重新冻结；旧事实不可证明时只阻止旧版本新目标入口 | `EDL-REQ-048`–`EDL-REQ-060`、`OPEN-010`、`OPEN-074` |

## 18. 当前代码/Contract 与目标产品的显式差距

| 差距或冲突 | R1j 目标产品要求 | 当前事实 | 本稿处理 |
| --- | --- | --- | --- |
| 当前节目能力有限 | 冻结并一致消费画布、mix、Color、Effects、Titles/Captions | 当前ExportPlan主要是top-visible硬切+linked original audio，不合成lower layer、effects、titles或captions | 记录缺口，不缩小产品目标、不修改Contract |
| 持久节目设置尚未实现 | `SEQ-003`、`CAN-001`、`CAN-002`与`OPEN-039`已锁定Sequence节目设置是Project truth，Program Preview与Export消费同一持久画布；P0提交只显示并确认，不另建可写画布 | 当前Canvas foundation仍为session-only，Project JSON尚无完整专业节目设置 | 登记为当前实现/Contract与已锁定产品目标的缺口；后续只设计字段、迁移、兼容与owner，不再作为R1j产品二选一 |
| 媒体冻结有限 | 任务可追踪media identity/revision并阻止变化 | 当前plan只冻结Project语义，不冻结媒体bytes；轻量revision可能漏检同size/mtime原地改写 | 保留风险，不在Product中设计哈希 |
| R1g确认政策尚未由backend实现 | `OPEN-037`已锁定missing color metadata须绑定准确标签、Asset/Stream、media revision与fresh observation后由用户明确确认，未确认时阻止可靠Program Preview与Export | 当前V2对特定未标记HD source存在受限BT.709假设；它可以继续作为历史/legacy技术事实记录 | 登记为代码/Contract与已锁定产品目标的实现差距；该假设不能成为未来可靠Product Export通过条件，后续Architecture/Contract只决定迁移、兼容和owner，不重新决定用户确认政策 |
| Audio产品mix缺失 | 消费冻结Project mix，不读监听状态 | 当前Preview/Export主要使用linked original audio与固定48 kHz stereo技术路径 | 不把固定采样率/codec提升为完整产品政策 |
| 字幕交付缺失 | Burn-in/SRT分别检查、命名、发布和报告 | 当前Export明确不处理字幕，R1i只建立产品语义 | 记录Delivery/渲染/文件发布缺口，不设计schema |
| Retry与新目标产品入口缺失 | 并列提供原目标旧版本Retry和按当前工程新建；旧冻结请求有效时另有旧版本新目标任务 | 当前coordinator可复用immutable request retry，但没有三动作完整产品表达 | 按`OPEN-010`与`OPEN-074`登记目标差距，不改变现有API |
| 专业preset/queue缺失 | 受控用途、preset生命周期、逐项原子多文件、单任务report、当前会话等待队列与20项/30天摘要 | 当前只有两个固定MP4 preset、单active job、无多任务queue或摘要产品 | 按`OPEN-040`、`OPEN-070`–`OPEN-073`与`OPEN-079`登记目标深度，不从代码倒推 |
| Open Output状态 | 发布成功与平台打开结果分开 | 当前Qt可交给系统播放器，但目标产品仍需跨多文件与独立结果表达 | 固定产品区分，不选择平台adapter |
| provider与发布 | preset用途与正式能力可解释，不静默fallback | libx264是development/reference，h264_mf是单机non-distribution candidate | 遵守ADR-0002，不批准任何provider正式发布 |
| 多标签产品 vs单runtime | 任务/队列按标签隔离并遵守Close/Exit | 当前产品composition、多标签runtime和唯一pump仍未完成 | 登记架构缺口，不预选owner或composition |

以上缺口必须在后续Architecture/Contract任务中显式处理。节目画布与missing color确认都不是仍待R1j战略二选一的产品冲突：前者服从`SEQ-003`、`CAN-001`、`CAN-002`与`OPEN-039`，后者服从R1g/`OPEN-037`。当前session-only Canvas和受限BT.709假设只保留为历史技术事实与迁移输入，不能覆盖已锁定产品行为。

## 19. 后续 Architecture / Contract 交接与未覆盖风险

### 19.1 后续交接问题

- Architecture 后续决定任务、队列、preset、报告、目标发布与多标签 Workspace 的 owner、依赖和composition，不由本稿预选。
- Contract 后续固定冻结请求、状态、错误、progress、stale、重试、媒体复核、多目标事务、receipt和公共导入面；Product 文档不定义DTO/schema。
- Timeline/Workspace后续产品交接明确一组Sequence In/Out是否跨重开持久；Timeline/Project JSON后续承接已锁定节目设置、明确范围和多Sequence映射。R1j不预选schema或owner，Delivery不得先建私有字段，Architecture/Contract不得重新决定是否保留session-only Canvas作为节目真相。
- Media Contract 后续定义足以满足产品重复性的identity/revision证据与变化检测，不由Product指定哈希算法。
- Audio/Color/Effects/Titles/Captions Contract与实现必须先形成可冻结、可执行、可报告的共同节目语义，Delivery才可宣称对应闭环；Color迁移不得重新决定R1g已锁定的用户确认政策。
- ADR/发布工作后续决定正式provider、受控build、平台矩阵、SBOM、许可证与法律批准；现有reference/candidate不自动入选。
- Performance / Proxy / Cache R1k基线经006A同步为M档公开基线、A基础专业规模软建议、设备无关的输入接受/前台完成/后台终态观察和诚实报告语义；`OPEN-075`–`OPEN-079`的cache空间政策、固定前台优先及proxy/analysis边界继续适用。后续Architecture、Contract与任何量化观察必须继承这些正确性与资源要求，不建立固定设备档或数值响应SLA。

### 19.2 未覆盖风险

- 当前轻量media revision仍可能漏检刻意原地改写；语义重复性证据不足以承诺字节级重复。
- 协作取消不能保证第三方调用立即返回；窗口等待和强取消能力仍需后续设计。
- 逐文件原子允许部分成功会增加用户误交付不完整集合的风险；任务状态、逐项report和后续请求必须持续避免把partial冒充完整成功。受控集合整体原子只作为后续增量，仍受文件系统、空间和平台publication能力限制。
- 字体/字形可用不等于字体许可允许嵌入或分发；R1j不处理字体许可政策。
- 高质量母版用途的具体参数、响度标准、字幕封装和QC报告深度仍需后续独立评审，但不得扩张`OPEN-040`锁定的首次P1产品包络。
- 未完成队列不跨重启；近期终态摘要的数量和期限已由`OPEN-079`锁定为20项或30天、先到即清理并可手动清除。文件格式、字段、路径脱敏与诊断导出深度仍待后续Contract/Diagnostics，但不得改变`OPEN-071`、`OPEN-073`或`OPEN-079`。
- 当前没有正式release provider与平台兼容矩阵，不能把本地开发成功宣传为正式分发能力。

## 20. 数量、评审状态与阶段影响

- 本文包含连续唯一的 `EDL-REQ-001`–`EDL-REQ-150`，共 150 项详细要求。
- 本文包含连续唯一的 `EDL-SC-001`–`EDL-SC-043`，共 43 项产品验收场景。
- `OPEN-010`、`OPEN-040`与`OPEN-070`–`OPEN-074`均继续锁定，`OPEN-079`量化`OPEN-073`而不重开其第一层行为；本稿在R1j/R1k审核时保留的历史全局状态快照为：全局稳定决定为连续唯一的`OPEN-001`–`OPEN-079`，共79项，其中已锁定75项、待决4项，待决集合仅`OPEN-011`、`OPEN-013`、`OPEN-014`、`OPEN-041`。该历史快照不代表当前全局状态，不指导当前决策、实现或验收。当前全局决定状态以[Desktop Editor Requirements](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)为准；涉及`OPEN-014`和`OPEN-084`的详细锁定结果以[Recovery / Diagnostics Requirements](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)为准。
- 本稿在R1j/R1k审核时保留的R0与行级状态历史快照为：R0 Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 114 / 2 / 6`，行级OPEN仍只有`CMD-004`、`VIS-004`；该历史快照不代表当前全局状态，不指导当前决策、实现或验收。
- R0 与 R1a–R1i 的审核状态、既有锁定决定、Requirement优先级和行级状态均不改变。
- 本文不修改任何Architecture、ADR、Contract、Project JSON/Core、Timeline、Media、Preview、Export、Qt、Python、测试、example、公共API或API Map。
- Workspace architecture、composition、E2b2d2c3f1和全部代码实施继续暂停；E、v0.12.2与v0.12仍未完成，尚未进入v0.12.3。
- R1k Performance / Proxy / Cache产品基线已经审核，但本稿仍不授权其Architecture、Contract、benchmark或实现；Commands / Keyboard / Accessibility、Recovery / Diagnostics、Interchange / Extensibility及任何下一领域也未获授权。
- 当前阶段状态：**R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，OPEN-010、OPEN-040与OPEN-070～OPEN-074保持锁定。**

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### EDL-UC-001 封面帧选择与管理

- 从当前 Sequence 的有效 accepted 节目帧选择封面，预览、取消或确认；确认后可回显、替换，并在保存重开后保持可解释的来源身份和画面。
- 封面不延长节目，不修改 Timeline Clip；不承诺容器内嵌封面、平台上传或额外海报文件导出。
- 实施前明确封面属于工程的持久选择还是受管理派生资源、后续工程编辑时如何标记过期及显式刷新；不能只保存临时监视器截图路径。
- 不捕获未提交 monitor draft、loading、错误占位或错误 revision 的帧；取消无副作用，确认一次事务，Undo/Redo 正确。资源发布失败不得产生不可恢复的封面引用。
- 验收：精确选帧、取消/替换、草稿期间选择、gap/EOS/离线、stale、工程后续编辑、Save/Reopen 和 Undo/Redo。
