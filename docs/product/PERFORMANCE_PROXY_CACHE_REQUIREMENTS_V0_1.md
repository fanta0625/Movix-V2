# Movix v2 Performance / Proxy / Cache 详细产品需求 v0.1

## 1. 用户最终会感受到什么

Movix 不会只说“在高性能电脑上很流畅”。用户会看到最低可用 M 档和推荐 R 档：M 档说明 16 GiB、SSD、无独显条件下适合怎样的 1080p 与 proxy 工作，R 档说明 32 GiB、NVMe 和受支持硬件解码条件下的日常专业体验，并同时作为量化性能验收参考。产品还会说明建议同时打开多少工程、每个工程大约适合多少素材、Clip、轨道和节目时长。这些数字是经过固定 fixture 验证的软建议，不是硬上限；超过建议仍可继续，产品只会说明可能变慢的区域，并给出关闭后台任务、生成 proxy、清理缓存或减少同时打开标签等可选动作，绝不会自动关闭标签、丢弃 dirty 工程或降低输出正确性。

点击、选择、菜单、快捷键、编辑提交、Undo/Redo、缩放、滚动、切换标签、seek、逐帧、保存和任务提交都会先有“输入已被接受”的即时反馈；真正完成、后台仍在运行和估算时间则分开显示。spinner 只能说明正在处理，不能冒充已经打开、保存、取消、生成或导出完成。长任务期间，主窗口、当前标签编辑、保存、切换和取消继续可用；Preview、Export、AI、proxy、thumbnail、filmstrip、waveform、scope 与分析竞争资源时，用户能看到谁被优先、谁被降频或暂停，以及何时恢复。

首次 P1 的 proxy 由用户控制：可以生成、暂停、取消、重试、删除和重新生成，能看出哪个 Asset/Stream 已有 proxy、是否 fresh、当前 Preview 是否正在使用。proxy 只帮助查看和编辑，不改变节目时间、构图、mix、Color、Project dirty 或最终输出真相；原媒体 offline 时可在明确警告下继续使用有效 proxy 预览，但 Export 默认仍阻塞。缓存可以查看占用并按单工程、单 Asset 或全部可重建数据清理，清理后按需重建且不删除原媒体或 Project。有限后台分析只服务已经存在、用途和失效规则明确的消费者，默认本地执行，不会因为“AI 以后可能需要”就扫描或上传全部媒体。

## 2. 文档状态、目标与边界

- 状态：**R1k Performance / Proxy / Cache 详细产品需求基线已于 2026-07-26 通过战略审核。**
- Media Admission同步状态：fresh unverified不单独阻塞Export的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001C3已完成Export唯一owner batch-only admission接线，proxy不得冒充原媒体的政策不变；proxy/cache自身Product范围仍未完成。
- 上位产品基线：[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)。
- 已审核交接来源：[`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[`AI_EDITING_REQUIREMENTS_V0_1.md`](AI_EDITING_REQUIREMENTS_V0_1.md) 与 [`EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)。
- 目标：细化 `PERF-001`–`PERF-004`，固定 `OPEN-012` 的设备、建议工程规模和量化响应目标，并定义 `OPEN-075`–`OPEN-079` 对首次 P1 proxy、cache、后台资源政策、有限 background analysis 和近期终态摘要的产品行为。
- 编号说明：本文使用 `PPC-REQ-###` 标识详细要求，使用 `PPC-SC-###` 标识产品验收场景；它们不是新的 R0 Requirement。`OPEN-012` 与 `OPEN-075`–`OPEN-079` 是已经登记到总需求矩阵的稳定决定，`OPEN-012-D/S/R`只是同一复合决定的内部子章节标签。
- 本基线只定义用户目标、资源政策、可观察状态和验收负载，不选择内部 owner、存储布局、线程、进程、GPU 队列、调度算法、provider 或公共 API。

### 2.1 目标与验收结果

本基线固定以下已经通过战略审核的产品结果：

1. 用户公开看到最低可用 M 档和推荐 R 档，R 档同时作为量化性能验收参考；
2. `OPEN-012` 采用基础专业建议规模和 B 档平衡响应；
3. 资源竞争采用 `OPEN-077` 固定前台优先；
4. proxy、cache、有限 analysis 和近期终态摘要分别服从 `OPEN-075`–`OPEN-079`；
5. 后续 Architecture 与 Contract 应固定哪些状态、错误、失效证据和可重复测量入口。

### 2.2 明确非目标

- 不选择解码/编码库、proxy codec、container、分辨率算法、GPU API、硬件厂商或硬件解码 provider；
- 不建立 render farm、云 proxy、远程缓存、通用媒体分析数据库或跨用户缓存；
- 不实现 benchmark、优化、缓存数据库、调度器、目录 schema、文件命名或索引算法；
- 不修改当前 5 ms/50 ms timer、worker 数量、现有测试耗时或当前实现吞吐，也不把这些技术事实提升为长期产品政策；
- 不修改 Architecture、ADR、Contract、Project JSON/Core、代码、测试、公共 API、API Map 或既有锁定 Product 决定；
- 不锁定日志保留、recovery 保留、诊断脱敏的详细数量与期限，不重开 `OPEN-013` 或 `OPEN-014`；
- 不开始 Commands / Keyboard / Accessibility、Recovery / Diagnostics 或 Interchange / Extensibility；
- 不实际运行 benchmark、pytest、UI harness 或人工测试。

### 2.3 不得破坏的不变量

- Core Project 仍是工程真相；proxy、cache、analysis、任务、UI、Preview frame 和报告都不是 Project truth。
- Media 拥有 Asset/Stream identity、binding、expected baseline/current revision 以及 proxy 关联的媒体语义；Performance 不建立第二份媒体身份。
- Timeline 拥有 Clip mapping、节目时间、zoom/viewport 与 filmstrip 需求；Performance 只定义响应目标和负载。
- Preview 拥有准确 frame、seek、frame step 与 transport 结果；性能降级不得显示错误帧或用旧画面冒充 fresh。
- AI 拥有渐进上下文、scope 与发送授权；Performance 不扩大 `OPEN-002`/`OPEN-067` 的数据范围。
- Delivery 拥有冻结输出和临时发布数据，默认要求原媒体；proxy/cache 不得成为可靠 Export 的隐式来源。
- Workspace 拥有标签、Close/Exit 和任务归属；Performance 不建立另一套标签生命周期。
- 长任务期间主窗口、标签切换、编辑、保存和取消保持响应；输入已接受、操作完成、后台完成和估算时间必须分开。
- 资源压力不得造成 Project 损坏、错误 clean、history 丢失、dirty 工程关闭、跨标签结果或错误终态。
- 当前标签和用户正在操作的任务优先；后台可重建任务可以暂停、降频、取消或丢弃结果，但必须诚实且恢复后 fresh。
- 不可丢的 Project mutation、已确认的 Delivery/AI/proxy 请求和已发布输出不得被当作 cache 清理。
- 不得用错误 frame、低精度时间、错误 mix/Color/Effects/Titles、丢字幕、换输出源或其他正确性降低换取性能通过。

## 3. 术语

| 术语 | 白话解释 | 本稿边界 |
| --- | --- | --- |
| 最低可用设备 | 能完成受支持本地闭环，但复杂 4K 通常需要 proxy 或降载 | 不是“所有素材实时”的承诺 |
| 推荐设备 | 第一代日常专业工程的主要用户建议 | 按`OPEN-012`同时作为量化性能验收参考 |
| 性能验收参考设备 | 固定设备能力等级、系统条件和存储状态，用于重复测量 | 不指定品牌、型号或硬件 API |
| 建议工程规模 | 产品经过验证、可给出明确响应预期的软建议范围 | 不是 schema、导入、标签或轨道硬上限 |
| 输入接受反馈 | 控件/状态明确表明本次输入已被收到并绑定正确对象 | 不表示操作或后台工作已经完成 |
| 操作完成 | 用户请求的原子结果已真实提交或明确失败 | spinner、排队或“开始处理”不算完成 |
| 后台完成 | probe、thumbnail、proxy、analysis、AI 或 Export 到真实 terminal | 可以明显晚于输入接受和前台操作完成 |
| p50 / p95 | 重复样本中 50% / 95% 不超过该时长 | 首页用“典型一半/绝大多数”解释 |
| cold / warm | 应用、OS 文件缓存或派生缓存未热身 / 已有可复用 fresh 数据 | 两类结果必须分开报告 |
| proxy | 针对明确 Asset/Stream/revision 生成的可重建编辑媒体 | 不是原媒体、Project Asset、binding 或 Export truth |
| cache | 可删除并按规则重建的本地派生数据 | 不包含原媒体、Project、history、recovery 或日志 |
| stale | 派生结果不再匹配标签、Project/Sequence、Asset/Stream、revision、Color 解释、请求或 generation | stale 结果不得继续消费 |
| resource pressure | 内存、磁盘、I/O、CPU/GPU 或任务竞争已影响目标响应 | 不等于 Project 错误或媒体损坏 |
| limited background analysis | 只为已有明确消费者、用途和失效规则计算的派生结果 | 不是“先分析全部、以后再找用途” |
| Delivery 临时数据 | 为冻结交付任务准备、验证和安全发布所需的临时文件 | 由 Delivery 生命周期拥有，不是通用 cache |
| 近期终态摘要 | `OPEN-073` 已锁定的跨重启有界任务摘要 | 不等于完整 report 或未完成队列恢复 |

## 4. 产品目标、领域边界与观察模型

### 4.1 设备、负载、状态三层观察

性能声明必须同时固定三个层次：

```text
设备层：CPU能力 + 内存 + 图形/硬件解码条件 + 存储 + 显示/DPI + OS测试范围
负载层：标签 + Asset + Sequence + Clip/Track + codec/分辨率/帧率 + 专业派生负载
状态层：cold/warm + original/proxy + 单/多标签 + 无竞争/资源竞争 + 正常/压力
```

只给毫秒而不说明设备和 fixture、只给“推荐电脑”而不说明工程规模、或只测空工程热缓存，均不能形成产品性能结论。

### 4.2 四个时间点不得混淆

| 时间点 | 用户看到什么 | 典型例子 |
| --- | --- | --- |
| T0 输入发生 | 点击、快捷键、拖动释放或确认 | 用户尚不能相信系统已接受 |
| T1 已接受 | 控件、目标对象和状态明确更新 | “正在保存”“任务已排队”“取消请求已收到” |
| T2 前台操作完成 | Project mutation/切换/seek稳定结果等达到本次可用终态 | Clip已移动、Editor可编辑、目标frame已显示 |
| T3 后台任务完成 | probe/proxy/analysis/Export等真实terminal | ready/failed/cancelled/succeeded |

估算时间只在已有足够进度证据时出现，必须标为估算并允许修正或撤回；未知工作不能伪造倒计时。

## 5. 设备与负载基线详细要求

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-001` | 每次公开性能声明必须同时标明设备档、OS测试范围、显示/DPI、存储类型与空闲空间、fixture版本、cold/warm、original/proxy、标签数和竞争条件。 |
| `PPC-REQ-002` | CPU以可理解的能力等级、物理高性能核心/并行能力和持续负载条件描述，不绑定品牌、具体型号或指令集营销名称。 |
| `PPC-REQ-003` | 内存档位必须给出明确容量，并说明达到压力时哪些可重建任务会降级；不得把交换空间当作等价物理内存。 |
| `PPC-REQ-004` | GPU/硬件解码分别说明“正确性是否必需”和“达到某类原媒体实时预期是否需要”；硬件加速不可用时不得改变节目或输出正确性。 |
| `PPC-REQ-005` | 存储基线必须区分系统/应用盘、原媒体所在盘和 cache/proxy位置，说明 SSD/NVMe条件、可用空间与可移动磁盘限制。 |
| `PPC-REQ-006` | 显示基线至少覆盖 1920×1080 与 2560×1440 工作区，并在 100%–200% DPI 范围验证主路径；4K显示不等于4K媒体性能。 |
| `PPC-REQ-007` | OS范围以正式发布时仍受供应商支持的 64-bit 桌面系统和单独兼容证据表达；本稿不替代 `REL-002` 的正式版本/发行矩阵。 |
| `PPC-REQ-008` | 设备档说明必须分别写明常见1080p、4K、Long-GOP/帧内、VFR、多Stream和高位深/复杂codec的原媒体或proxy预期，不能只写“支持4K”。 |
| `PPC-REQ-009` | 最低设备允许用fresh proxy达到编辑目标，但必须明确哪些4K/复杂原媒体不承诺实时；推荐设备也不能承诺任意codec、任意多层效果的满质量实时。 |
| `PPC-REQ-010` | 性能验收参考设备必须可复购为同一能力等级并冻结测试条件；替换品牌或型号时重新建立等价证据，而不是让品牌成为需求。 |
| `PPC-REQ-011` | 建议规模是软建议；超过后仍允许New/Open/Import/建轨和编辑，产品说明影响与动作，不自动关闭标签、删除Asset、丢dirty或截断Timeline。 |
| `PPC-REQ-012` | 标签建议数量同时计入前台和后台标签；后台任务、Preview稳定画面和未保存Project的内存仍须纳入负载。 |
| `PPC-REQ-013` | 每工程Asset规模按已导入Asset计数，并另记录每个容器的支持Stream数、offline/changed项和同时probe/thumbnail项，不能只按文件数估计。 |
| `PPC-REQ-014` | Sequence fixture同时固定节目时长、Clip总数、平均/极短Clip分布、gap、marker和linked A/V比例，避免只用少量超长Clip获得虚假结果。 |
| `PPC-REQ-015` | Track负载分别记录Video、Audio、Title/Graphics和Caption Track数量、可见/可听层与空轨；不得用总轨道数掩盖合成或混音差异。 |
| `PPC-REQ-016` | fixture必须覆盖常见1080p/4K、30/60及非整数帧率、Long-GOP与帧内、VFR、audio-only/video-only、多Stream和不同物理盘条件。 |
| `PPC-REQ-017` | 专业负载必须覆盖多语言Caption、Effects/Transform/Opacity/Keyframes、全部音频waveform、可见filmstrip、Media thumbnail和打开的Program scopes。 |
| `PPC-REQ-018` | 原媒体容量不计入Movix cache预算，但测试必须保证媒体盘有安全空闲空间；cache/proxy与Delivery临时空间单独计量。 |
| `PPC-REQ-019` | 产品提示必须指出当前工程相对哪项建议超出、可能影响哪里、可选动作及继续后果；不得用一个模糊“工程过大”警告替代。 |
| `PPC-REQ-020` | 设备与规模基线服从第15节已锁定的`OPEN-012`；A/B/C未选项只保留为历史取舍，不构成并行产品政策或验收通过条件。 |

## 6. 状态、真相与派生数据分类

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-021` | Project持久内容、原媒体事实、用户确认任务、可重建派生数据、Delivery临时数据和应用级近期摘要必须以不同状态与清理规则表达。 |
| `PPC-REQ-022` | Project mutation、history、dirty、saved baseline、Asset/Stream identity、binding和用户确认的节目意图不属于cache，任何资源策略都不得清理或近似重建它们。 |
| `PPC-REQ-023` | 原媒体是外部用户数据；cache/proxy清理绝不删除、移动、重命名或修改原媒体，也不以内容相似为由替换。 |
| `PPC-REQ-024` | proxy是绑定明确Asset/Stream/revision与生成条件的派生媒体；不进入Project truth、不创建第二Asset、不改变binding。 |
| `PPC-REQ-025` | Media representative thumbnail、Timeline filmstrip、waveform、Preview frame/cache、Color scope派生数据、AI渐进上下文派生数据和proxy分别标识，不能互相冒充fresh证据。 |
| `PPC-REQ-026` | Delivery临时数据由冻结任务生命周期拥有；活动任务使用时不得被通用cache清理，terminal后的残留按Delivery结果诚实报告。 |
| `PPC-REQ-027` | 近期终态摘要是受限应用数据而非通用cache；清理或到期不改变任务曾经发布的输出，也不删除用户显式保存的完整report。 |
| `PPC-REQ-028` | 日志、诊断与recovery不由本领域直接拥有；cache占用页可以链接对应设置，但不得在此锁定其期限、内容或脱敏细节。 |
| `PPC-REQ-029` | 每项派生数据至少能从用户视角区分not present、queued、building、ready、in use、paused、cancel requested、failed、stale与unavailable中的适用状态。 |
| `PPC-REQ-030` | ready只表示与当前身份/revision/生成条件匹配且已完整验证；文件存在、部分写入或索引记录存在均不能单独证明ready。 |
| `PPC-REQ-031` | stale数据与fresh数据隔离；stale可安全清理或保留用于诊断，但不得被Preview、AI、Timeline、scope或Delivery继续消费。 |
| `PPC-REQ-032` | 清理、重建、启用/停用proxy、任务暂停和恢复均不修改Project/history/dirty；只有独立获批的Project mutation可造成dirty。 |

## 7. P0 响应与量化观察要求

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-033` | 应用启动分别测冷启动、热启动、Welcome首次可见与Welcome可操作；窗口出现但仍无法New/Open不算可操作。 |
| `PPC-REQ-034` | New/Open在用户确认后先给出准确目标与已接受反馈；Editor可操作、媒体后台检查开始和全部检查完成分别计时。 |
| `PPC-REQ-035` | 工程打开到Editor可操作必须以Timeline/Media/Program基本导航和Save/Close状态已属于目标标签为准，不能以仅创建标签或spinner为准。 |
| `PPC-REQ-036` | Import选择后测首次归属反馈、第一项进入checking、首个逐项结果和全部候选完成；大批量任务不得等待全部probe才显示第一条。 |
| `PPC-REQ-037` | probe、thumbnail、waveform、filmstrip和analysis的“任务已建立/开始等待”与首个派生结果分开计时。 |
| `PPC-REQ-038` | 菜单、工具栏和快捷键测输入到visible/enabled/checked/状态反馈更新；disabled原因也须在同一交互预算内出现。 |
| `PPC-REQ-039` | Timeline点击、primary/multi-selection和playhead intent测输入接受；move/trim/blade/delete测手势提交到唯一原子Project/history结果。 |
| `PPC-REQ-040` | Undo/Redo测命令接受与完整Project/history/dirty/selection投影；只移动cursor或先显示旧画面不算完成。 |
| `PPC-REQ-041` | zoom/scroll测输入到下一次正确viewport映射，连续输入还须记录最长冻结和丢弃旧filmstrip时的占位真实性。 |
| `PPC-REQ-042` | 标签切换测新标签成为前台到标题、Timeline、Media、Program、命令与任务摘要全部一致；旧声音停止属于独立必须立即观察的安全条件。 |
| `PPC-REQ-043` | Program seek同时测目标位置反馈、seeking状态和fresh稳定frame/gap/EOS；保留旧稳定画面时必须标识，不能作为到达时间。 |
| `PPC-REQ-044` | frame step测命令接受、精确相邻位置更新和fresh frame/gap/边界结果；Program与Source按各自既有时间语义测量。 |
| `PPC-REQ-045` | Save/Save As测请求接受、publication进行中和真实成功/失败；只有成功receipt推进baseline并clean，文件对话选择时间不计入存储执行。 |
| `PPC-REQ-046` | Export、AI、proxy任务测提交反馈、冻结/授权摘要确认后的queued/running状态和真实terminal；任务吞吐不与UI提交响应混为一个指标。 |
| `PPC-REQ-047` | Cancel测请求已接受反馈、结果接受权是否撤销和真实terminal；不能为不可控外部执行承诺虚假固定取消完成时间。 |
| `PPC-REQ-048` | Close/Exit测进入可观察处理状态、dirty/任务摘要出现和真实terminal；窗口提前隐藏不算响应成功。 |
| `PPC-REQ-049` | 超过一个可感知等待阈值的操作必须显示真实阶段；只有可从已完成工作和剩余工作推导时才显示百分比或ETA。 |
| `PPC-REQ-050` | 量化结果至少报告p50、p95、样本数、失败数和最差异常说明；平均值不能替代p95。 |
| `PPC-REQ-051` | UI响应与后台吞吐分开：前者关注输入接受/前台完成，后者按媒体分钟、帧、Asset或输出单位报告，不以关闭功能提高响应。 |
| `PPC-REQ-052` | 每个选定阈值在建议规模fixture、参考设备及规定cold/warm/original/proxy条件下成立；空工程或热缓存结果只能作为附加数据。 |
| `PPC-REQ-053` | 未达到响应目标时产品可以显示降级、暂停可重建任务或建议proxy，但不能丢Project结果、降低Export正确性或把失败样本排除。 |
| `PPC-REQ-054` | 第15节B列是R档、A规模fixture下的产品目标，不是当前代码已经达到的事实；A/C列只保留为历史取舍，不得作为并行SLA或用来选择最有利结果。M档不承担同一组p95量化承诺。 |

## 8. 响应性、资源竞争与多标签

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-055` | Project mutation、Save publication、Cancel/Close安全状态和前台输入反馈具有不可被cache工作饿死的最低响应保障。 |
| `PPC-REQ-056` | 当前标签的Preview播放/seek/frame step和用户正在操控的Timeline优先于后台标签的probe、thumbnail、proxy和analysis。 |
| `PPC-REQ-057` | Preview播放时proxy生成可降频或暂停；Preview不得因争用显示错误frame，proxy也不得因暂停被误报失败。 |
| `PPC-REQ-058` | Export运行时继续使用冻结正确输入并获得可观察前进；thumbnail、filmstrip、waveform、scope和analysis可降频，但编辑/Save/Cancel保持响应。 |
| `PPC-REQ-059` | AI任务与媒体上下文获取按既有scope和授权进行；资源压力可让请求waiting或分段继续，不能扩大范围、跳过精确切点证据或静默上传。 |
| `PPC-REQ-060` | Program scopes只消费fresh Program结果；压力下降低刷新频率或暂停时显示degraded/paused，不以旧scope值冒充当前节目。 |
| `PPC-REQ-061` | 多标签同时probe/thumbnail/proxy时，每项始终显示所属标签/Asset/Stream和等待原因；当前标签优先不等于后台标签结果可改投前台。 |
| `PPC-REQ-062` | 后台标签不得永久饥饿；只要资源条件允许且任务仍有效，产品应让其取得可观察进展，或说明持续等待并提供提升优先/暂停其他任务的动作。 |
| `PPC-REQ-063` | 可重建队列必须有界；达到边界时合并重复请求、丢弃stale/不可见低价值结果或拒绝新可重建请求，并说明恢复方式。 |
| `PPC-REQ-064` | 标签关闭后，未提交的可重建任务可以协作取消或放弃结果；已确认Project mutation与Delivery/AI提交按各自关闭契约处理，不能当作cache任务强杀。 |
| `PPC-REQ-065` | 正常Exit汇总仍有用户后果的任务；普通可重建任务可以停止并在重启后按需重建，不能冒充跨重启继续。 |
| `PPC-REQ-066` | 异常重启后只接受能证明fresh且完整的派生数据；partial proxy/cache不变成ready，未完成AI/Delivery队列不因文件存在而恢复。 |
| `PPC-REQ-067` | 每个异步请求/结果绑定足够的标签、session、Project/Sequence、Asset/Stream、revision、generation与用途证据；late result不满足时拒绝。 |
| `PPC-REQ-068` | 内存/磁盘/I/O压力降级必须可观察，恢复后重新取得fresh结果；解除警告不能只隐藏状态而继续显示stale数据。 |
| `PPC-REQ-069` | `OPEN-077`只定义固定的用户可观察优先顺序与保障，不预选线程数、进程池、GPU队列、worker拓扑或调度算法。 |
| `PPC-REQ-070` | Preview、Export、AI、proxy、thumbnail、filmstrip、waveform、scope和analysis同时存在时，任务中心能解释谁active、waiting、paused/degraded、cancelling或terminal。 |

## 9. P1 Proxy 产品行为

### 9.1 用户入口与状态

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-071` | 用户可以从Media单Asset/多选Asset和任务中心发起proxy生成；作用对象必须显示准确Asset、所选视频Stream、media revision与预计空间。 |
| `PPC-REQ-072` | 一个Asset含多个可用视频Stream时，proxy按明确Stream分别显示；不得用“这个文件有proxy”掩盖实际Stream不匹配。 |
| `PPC-REQ-073` | proxy状态至少区分not generated、queued、generating、paused、cancel requested、ready、in use、failed、stale、unavailable和deleting中的适用状态。 |
| `PPC-REQ-074` | 用户可以暂停、继续、取消、重试、删除和重新生成；每个动作说明影响对象，cancel requested与cancelled/partial cleanup分开。 |
| `PPC-REQ-075` | Retry只在原Asset/Stream/revision与生成意图仍有效时重试；revision或解释变化后使用Regenerate并建立新generation。 |
| `PPC-REQ-076` | 删除正在使用的proxy前必须先停止消费并切换到可用原媒体或明确暂停Preview；不得删除后继续显示“using proxy”。 |
| `PPC-REQ-077` | 多选批量任务逐项显示queued/running/ready/failed/cancelled/stale与空间结果；部分成功不冒充全部成功。 |
| `PPC-REQ-078` | 磁盘不足、目录不可写、源读取失败、解码失败、生成失败、验证失败与取消分别显示稳定原因和清理/换位置/重试动作。 |
| `PPC-REQ-079` | proxy生成完成前不得被Preview消费；部分文件、旧索引或可打开但未验证的结果不算ready。 |
| `PPC-REQ-080` | `OPEN-075`锁定建议后确认：产品可依据分辨率、codec复杂度、掉帧或资源压力提出非阻塞建议，显示对象和预计空间；只有用户确认后才生成。用户启用“优先proxy”后，也只能在结果fresh、完整且有效时自动用于Preview。 |

### 9.2 使用、正确性与失效

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-081` | Preview/编辑只可使用fresh、完整、与当前Asset/Stream/revision/解释匹配的proxy；用户能看到当前Source/Program观察是否使用proxy。 |
| `PPC-REQ-082` | proxy启用/停用或自动切换只改变媒体读取路径，不改变Clip source time、节目时间、构图、Canvas、mix、Color、Effects、Titles/Captions或dirty。 |
| `PPC-REQ-083` | 同一位置在原媒体与proxy之间切换后，Program playhead、Source position、A/V同步、frame边界和gap/EOS语义保持一致；不一致时proxy标为failed/stale。 |
| `PPC-REQ-084` | Export默认要求原媒体；原媒体offline、changed、缺少fresh完整observation或无法证明本次请求所需事实时，fresh proxy也不能冒充可靠Export来源。baseline为空的unverified本身不是阻塞项。 |
| `PPC-REQ-085` | 原媒体offline但proxy仍fresh可证明时，Source/Program可以在持续“proxy-only preview”警告下受限查看；Relink/恢复原媒体和Export阻塞保持清楚。 |
| `PPC-REQ-086` | 原媒体内容/revision变化、Replace、Stream重选或binding变化必须使相关proxy stale；旧proxy立即停止被新请求消费。 |
| `PPC-REQ-087` | Relink成功后相关proxy先进入需fresh复核的不可用状态；只有重新证明仍对应同一expected revision与生成条件后才可恢复ready，不按路径猜测。 |
| `PPC-REQ-088` | display transform、pixel/display aspect、Color输入解释、proxy生成政策或能影响proxy节目解释的条件变化时，相关proxy必须失效或重新验证。 |
| `PPC-REQ-089` | Timeline trim/move/split/delete、zoom、selection和playhead变化不改变底层Asset/Stream proxy本身；Clip mapping仍由Timeline解释。 |
| `PPC-REQ-090` | proxy关联、任务、启用偏好和结果严格按标签/Project媒体语义隔离；相同路径或相同Asset ID不足以授权跨工程结果。 |
| `PPC-REQ-091` | 本稿不预选proxy codec、container、尺寸/码率算法、音频包含策略、文件布局、硬件路径或后台实现；后续选择仍须满足本节可观察正确性。 |

## 10. Cache 产品行为

### 10.1 类别与清理权限

| 类别 | 用户用途 | 自动清理共同边界 | 清理前置 |
| --- | --- | --- | --- |
| Media representative thumbnail | 在Media中稳定识别Asset | 可自动清理 | 若正在读取，先停止/换占位 |
| Timeline filmstrip | 随Clip mapping与viewport识别内容 | 可自动清理 | 当前绘制改用诚实占位 |
| waveform | Timeline音频形状与导航 | 可自动清理 | 当前绘制改用诚实占位 |
| Preview frame/cache | 加快Source/Program稳定画面 | 可自动清理 | 不得清掉仍被active transport引用的唯一buffer |
| Color scopes派生数据 | 测量当前fresh Program画面 | 可自动清理 | 先停止消费并显示paused/degraded |
| AI渐进媒体上下文派生数据 | task-scoped代表帧/contact sheet/准确证据 | 可自动清理，但服从任务/授权生命周期 | active任务使用时不得删除唯一证据 |
| 用户proxy | 改善Preview/编辑读取 | 默认不作为普通cache静默清理 | 需符合所选预算政策和用户可见规则 |
| Delivery临时数据 | 冻结输出的准备、验证与发布 | 不由通用cache自动清理 | 服从Delivery任务terminal与残留报告 |
| 近期终态任务摘要 | 找回近期Delivery终态 | 不属于通用cache LRU | 服从`OPEN-073`与`OPEN-079`的20项/30天边界 |
| 日志与recovery | 诊断和工程恢复 | 本领域不拥有 | 留给`OPEN-013`/`OPEN-014` |

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-092` | Cache管理页按类别、位置、工程和可清理性显示占用；未知/扫描中不得伪造精确数值。 |
| `PPC-REQ-093` | 用户可以清理单工程、单Asset和全部可重建cache，并在确认前看到预计释放量、排除项和正在使用项。 |
| `PPC-REQ-094` | 单Asset清理仅触及准确Asset/Stream/revision关联派生数据；相同文件名、相同路径片段或旧记录不能扩大删除范围。 |
| `PPC-REQ-095` | 单工程清理不得清理另一个标签/Project仅因共享物理路径而拥有的仍有效结果；跨工程复用必须有独立可证明引用。 |
| `PPC-REQ-096` | 全部可重建cache仍排除原媒体、Project、用户显式保存report、active Delivery临时数据、日志、recovery和政策未授权自动删除的proxy。 |
| `PPC-REQ-097` | 清理成功不造成dirty；清理后Media/Timeline/Preview/scope/AI按需显示占位或重建，不把缺cache误报媒体offline。 |
| `PPC-REQ-098` | 清理失败逐项报告已删除、未删除、仍在使用和权限失败；部分失败不冒充全部释放，也不回滚已安全删除的cache。 |
| `PPC-REQ-099` | 自动清理只选择stale、未使用且可重建的数据，并在删除前停止新的引用；活动读取不能与删除竞态产生错误成功。 |
| `PPC-REQ-100` | 外部工具清理或移动cache后，产品把缺失结果视为not present并按需重建；不把索引记录当作文件仍存在。 |

### 10.2 位置、预算与磁盘压力

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-101` | 默认cache目录位于OS认可的应用cache位置；界面说明所在卷、占用和可清理性，不在Project目录旁静默散落。 |
| `PPC-REQ-102` | 用户可以选择自定义cache位置；选择前检查目录、写权限、空间和可移动介质状态，且不改变Project媒体URI或dirty。 |
| `PPC-REQ-103` | 更改cache位置时明确选择“以后写入新位置”或“迁移已有可重建数据”；迁移可取消/失败且不得删除唯一原媒体、Project或未验证目标。 |
| `PPC-REQ-104` | 自定义目录不可写、断开或消失时，相关任务暂停/失败并显示位置；不得静默改写到另一目录，除非用户明确选择临时/default位置。 |
| `PPC-REQ-105` | 可移动磁盘重连后只接受仍能证明完整、fresh且属于当前generation的数据；卷名或相同目录文本不足以证明。 |
| `PPC-REQ-106` | 每个proxy/cache/Delivery任务开始前给出可得的空间估计、当前预算与安全空闲空间；未知估计明确标为未知并保守阻止可能破坏安全余量的启动。 |
| `PPC-REQ-107` | 运行中持续观察空间变化；低于安全余量时先停止新可重建写入、暂停/取消低优先任务并提示，不删除Project或正式输出腾空间。 |
| `PPC-REQ-108` | 安全空闲空间同时考虑当前活动Delivery临时峰值、proxy剩余估计和文件系统不可用余量；不只比较cache上限。 |
| `PPC-REQ-109` | 磁盘恢复后任务必须重新检查目标、空间、revision和partial数据；不能从“空间充足”直接跳到ready。 |
| `PPC-REQ-110` | `OPEN-076`锁定普通可重建cache默认预算为cache卷容量10%，下限50GiB、上限300GiB；安全空闲空间为`max(50GiB, 卷容量10%)`。50GiB下限是预算目标而非预分配或保证可写容量；安全余量不足时实际可新增cache可以降到零。 |
| `PPC-REQ-111` | 用户关闭自动清理时，达到预算后停止新可重建cache并说明影响；不得无上限增长或静默越过用户设置。 |
| `PPC-REQ-112` | 用户手动选择的清理范围必须显示proxy是否包含、活动任务排除和预计重建代价；默认“清缓存”不等于“删proxy”。 |
| `PPC-REQ-113` | 本稿不设计目录schema、数据库、索引、锁文件、文件名、内容寻址或LRU算法；后续实现必须能证明精确拥有和安全删除。 |

## 11. 首次 P1 有限 Background Analysis

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-114` | 首次P1只允许已有明确消费者、用户用途、输入身份、freshness和失效规则的分析类别；没有消费者的结果不得预计算。 |
| `PPC-REQ-115` | Import、打开工程或进入Media Panel不自动扫描全部媒体；自动后台工作仅限已审核类别和明确触发条件。 |
| `PPC-REQ-116` | 每项analysis显示所属工程、Asset/Stream/Sequence、用途、阶段、等待原因、取消、失败、结果消费者和是否可清理。 |
| `PPC-REQ-117` | analysis结果是本地可重建派生数据，不进入Project truth、Project history或dirty；用户接受AI/Timeline候选仍须走各自Project mutation。 |
| `PPC-REQ-118` | 默认本地执行且不静默上传；任何AI发送仍逐类别服从R1e授权，Performance不能因分析已存在而推定可发送。 |
| `PPC-REQ-119` | media revision/baseline、binding、Stream、Color解释、Program generation、scope或授权变化使相关analysis stale；迟到结果不得复用到新对象。 |
| `PPC-REQ-120` | 用户取消analysis时先显示cancel requested；底层不能立即停止时可撤销结果接受权并丢弃迟到结果，不谎称计算已停止。 |
| `PPC-REQ-121` | 完整转写、OCR、embedding、scene detection、对象识别、说话人识别和音频事件分析不得因“未来可能有用”整体自动进入首次P1。 |
| `PPC-REQ-122` | `OPEN-078`锁定首次P1只包含已有明确消费者的确定性派生；消费者必须具有已审核用途和真实交付入口，尚未真实交付的消费者不得提前自动运行。未来仍可按一个消费者、一个用途、一个失效规则逐类增量评审。 |
| `PPC-REQ-123` | AI task-scoped代表帧/contact sheet/准确帧或短范围上下文继续服从`OPEN-067`，不能被通用analysis数据库替代或扩大。 |
| `PPC-REQ-124` | background analysis与proxy/thumbnail/filmstrip/waveform共享资源政策但保持独立状态、取消和失效；一个类别失败不把其他类别标为失败。 |

## 12. 内存、磁盘、隐私与故障

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-125` | 内存压力必须显示degraded状态和受影响能力；优先回收可重建frame/thumbnail/filmstrip/waveform/scope数据，不丢Project、history或任务确认。 |
| `PPC-REQ-126` | 内存压力下可以降低预取、并发和派生数据驻留，但当前稳定frame、编辑提交、Save和取消仍保持可解释；不能让OS终止成为正常政策。 |
| `PPC-REQ-127` | proxy/cache磁盘预算、实际占用、预计新增量和安全空闲空间在任务入口及管理页可见；单位、卷和更新时间明确。 |
| `PPC-REQ-128` | 任务开始前估计与运行中实际差异超过可解释范围时更新估计并说明；空间不足必须安全失败，不发布partial proxy为ready。 |
| `PPC-REQ-129` | 清理失败保留可定位但最小化的本地详情和重试/换位置动作；不得以清理失败为由删除更宽目录。 |
| `PPC-REQ-130` | 自定义cache位置的完整路径只在用户主动查看设置/Details时显示；普通通知优先显示卷、工程和影响，遵守路径最小化。 |
| `PPC-REQ-131` | 本地proxy、cache、waveform、scope和analysis默认不上传；网络不可用不影响其已声明本地闭环。 |
| `PPC-REQ-132` | cache/proxy清理只触及Movix精确拥有的派生数据；符号链接、挂载点、别名或外部移动不能扩大到用户目录/媒体目录。 |
| `PPC-REQ-133` | cache位置不可用不改变媒体URI、Project path、expected baseline、dirty或当前保存目标；位置故障与媒体offline是不同错误。 |
| `PPC-REQ-134` | Delivery临时空间与通用cache预算分别报告；自动清理可为Delivery释放已授权的可重建cache，但不得删除active任务或已发布输出。 |
| `PPC-REQ-135` | `OPEN-079`只把近期终态摘要量化为最多20项、最长30天、先到任一边界即清理并允许用户手动清除；它不规定日志/recovery保留或诊断字段，路径展示继续遵守Delivery与隐私边界。 |
| `PPC-REQ-136` | 任一压力或清理恢复后必须重新证明fresh；“资源已恢复”不自动证明之前失败、stale或partial结果可用。 |

## 13. P0 / P1 / P2 分层

| ID | 产品要求 |
| --- | --- |
| `PPC-REQ-137` | P0必须建立设备/fixture/统计口径、建议规模软边界、用户可感知响应目标、长任务响应性、压力降级、空间预检与正确性底线。 |
| `PPC-REQ-138` | P0不要求proxy/cache管理产品已交付，但不得把当前无量化证据、单机偶然结果或timer/worker实现宣称为满足Performance基线。 |
| `PPC-REQ-139` | 首次P1交付用户控制proxy全生命周期、可查看/清理/迁移的cache管理、资源竞争政策和选定的有限analysis范围。 |
| `PPC-REQ-140` | 首次P1 proxy/cache/analysis全部交付前不得宣称`PERF-004`完成；单有thumbnail目录或后台worker不算产品闭环。 |
| `PPC-REQ-141` | P2可增量评审更自动的proxy、内容感知cache、跨工程受控复用、更丰富analysis和用户性能模式，但仍不自动授权云服务。 |
| `PPC-REQ-142` | render farm、云proxy、远程cache和通用全媒体分析不因P2占位自动纳入；必须另建产品、隐私与架构决定。 |
| `PPC-REQ-143` | P1/P2任何优化都不能降低Preview/Export/Project正确性、突破AI授权或创建cache真相；失败不能通过关闭功能从样本中消失。 |
| `PPC-REQ-144` | 阶段分层是产品完成条件，不是实施顺序；Architecture、Contract和Plan仍需后续独立授权。 |

## 14. 性能验收方法

### 14.1 固定测试矩阵

每个被选择的响应/规模档位至少覆盖以下矩阵；不要求每个组合都作为一条CI测试，但发布证据必须说明实际覆盖与遗漏：

| 维度 | 最少条件 |
| --- | --- |
| 设备 | 选定最低/推荐档；性能验收参考设备 |
| 启动 | cold OS/app cache；warm app/filesystem cache |
| 派生数据 | cold cache；warm fresh cache；stale cache隔离 |
| 媒体路径 | original；fresh proxy；proxy-only Preview警告 |
| Workspace | 单标签；达到软建议标签；超过建议继续 |
| 任务 | 无后台任务；Preview+proxy；Export+analysis；AI上下文+Media任务；全竞争压力 |
| 资源 | 正常；内存压力；接近cache预算；低于安全空闲空间；自定义位置断开 |
| 结果 | 成功；失败；取消；stale；部分清理/部分批量成功 |

### 14.2 采样与报告

- 每个短响应场景在环境稳定后至少采集30个有效样本；启动等高成本场景可采用不少于20个样本，但必须报告样本数与置信限制。
- cold与warm样本分组，不先运行一遍再把所有结果写成cold；原媒体与proxy样本分组。
- 报告p50和p95，并列失败数、超时数、最坏样本原因和系统压力观察；不得删除“看起来异常”但可复现的样本。
- UI输入接受、前台操作完成、后台terminal和任务吞吐分别计时；计时入口与用户可观察状态对齐。
- 固定fixture使用可再分发或受控生成的媒体、Project和操作脚本，记录checksum/版本；不得依赖测试者个人媒体作为唯一证据。
- 同一版本在参考设备重复至少三轮独立运行，顺序随机或平衡cold/warm与竞争条件，避免只测最有利顺序。
- 失败不能通过禁用filmstrip、waveform、scopes、Effects、Caption、正确性检查或改用较小fixture“优化”；按已锁定政策发生的降级必须作为可观察行为验收。
- R1k状态同步不运行benchmark，也不根据本机偶然结果证明达标；已锁定数值只是后续benchmark与Contract的产品目标，当前代码是否达到仍需独立证据。

## 15. 已锁定产品决定与历史取舍

本节记录八个已经通过战略审核的决策轴：`OPEN-012`以设备、规模、响应三个内部子轴形成一个复合锁定结果，`OPEN-075`–`OPEN-079`分别固定proxy自动化、cache预算、资源竞争、首次P1有限analysis和近期终态摘要量化。`OPEN-012-D/S/R`不是独立稳定OPEN ID。各节保留A/B/C只用于解释历史取舍；标为“未选”的方案不构成并行产品政策、实施自由或验收替代口径。

### 15.1 `OPEN-012-D`：设备基线如何对用户发布

#### 已锁定设备能力档

| 维度 | 最低可用设备 M | 推荐设备 R（同时作为量化性能验收参考） |
| --- | --- | --- |
| CPU能力 | 4核8线程持续桌面负载等级 | 8核16线程持续桌面负载等级；验收记录电源、散热和其他持续负载条件 |
| 内存 | 16 GiB；压力时允许降低可重建派生数据驻留和后台并发 | 32 GiB；用于A规模fixture的主要原媒体/proxy混合工作，验收前记录空闲内存和其他常驻程序 |
| GPU/硬件解码 | correctness不依赖，不强制独显；常见1080p可用，复杂Long-GOP/VFR、多层效果和4K可建议proxy | 具备受支持硬件解码能力的集显或独显；常见1080p30/60 original为主要路径，硬件加速不可用时不得改变节目或输出正确性 |
| 存储与空闲 | SSD；开始cache/proxy任务前须满足任务估算与`OPEN-076`安全空闲政策 | NVMe级SSD；A规模fixture要求原媒体之外至少150 GiB proxy/cache任务空间，并继续满足`OPEN-076`安全空闲政策 |
| 显示与DPI | 1920×1080，100%–150% DPI；满足R0最小窗口约束 | 2560×1440，100%–200% DPI；量化主样本固定2560×1440@150%，补测1920×1080@100% |
| OS范围 | 正式发布矩阵中仍受供应商支持的64-bit桌面OS；具体版本仍由`REL-002`决定 | 与M档同一未决发布边界；每次量化记录准确OS配置，但参考结果不构成Windows/Linux完整正式支持矩阵 |
| 1080p预期 | 常见8-bit SDR、30/60fps单/少量Stream可尝试original；复杂Long-GOP/VFR/多层效果可建议proxy | 常见1080p30/60 original为主要路径；高位深、复杂VFR、多Stream或多层效果按状态建议proxy |
| 4K预期 | 根据codec、VFR、多层效果和资源压力建议proxy；original可继续尝试，但不承诺达到R档响应 | 常见8-bit SDR 4K30根据codec与硬件能力使用original或proxy；4K60、复杂codec、VFR、多层效果建议proxy，不承诺任意4K实时 |

#### A/B/C

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 单一推荐档（未选） | 只发布R档；不声明最低档，R同时是验收参考 | 文案最短、验证面最小，但低配用户不知道能否受限使用 | 以后再增加M/V会改变支持预期与测试矩阵 | 16 GiB用户只看到“不在推荐范围”，无法区分不能用还是建议proxy |
| B 最低/推荐双档（已锁定） | 发布M与R，R同时作为量化性能验收参考；明确M的1080p与4K proxy条件 | 两档最易解释，验收设备与用户推荐重合；替换参考硬件时仍须证明等价能力 | 规模扩大后可单独评审独立V档，不影响当前M/R承诺 | 用户看到“16 GiB可用、4K建议proxy；32 GiB为日常推荐” |
| C 最低/推荐/验收三档（未选） | 发布M/R，并单独公开V为可重复测试参考；V不是购买品牌推荐 | 文档和采购维护最多，但用户承诺与工程验收最清楚分离 | 可在不改变M/R文案时更新等价V证据 | 用户按M/R判断购买，评审报告按V复现实测 |

### 15.2 `OPEN-012-S`：建议工程规模

`OPEN-012`已锁定A基础专业规模。下表A列是R档量化fixture与产品软建议的权威范围；B/C列只用于保留历史取舍。

| 维度 | A 基础专业规模 | B 标准专业规模 | C 扩展专业规模 |
| --- | ---: | ---: | ---: |
| 同时打开标签软建议 | 3 | 5 | 8 |
| 每工程Asset | 250 | 500 | 1000 |
| 当前Sequence节目时长 | 60分钟 | 120分钟 | 180分钟 |
| Clip总数 | 1500 | 3000 | 6000 |
| Video Track | 8 | 12 | 16 |
| Audio Track | 16 | 24 | 32 |
| Title/Graphics Track | 4 | 6 | 8 |
| Caption Track/语言 | 4 | 8 | 12 |
| 常见媒体组合 | 1080p30/60为主，混合4K30；常见Long-GOP/帧内，少量VFR/多Stream | 1080p30/60与4K30混合，少量4K60；Long-GOP/帧内/VFR/多Stream约占20% | 4K30/60占较高比例，多Stream/VFR/复杂codec约占30%，仍不含任意8K承诺 |
| Effects/Keyframes负载 | 15% Video Clip有已交付Effects，其中10%含已交付keyframes | 25% Video Clip有Effects，其中20%含keyframes | 40% Video Clip有Effects，其中30%含keyframes |
| 派生负载 | 全部Asset代表图、全部Audio waveform、可见Clip filmstrip、Program scopes打开、4语言字幕 | 同前，增加8语言字幕与更大可见Timeline窗口 | 同前，增加12语言字幕与更高并发素材检查 |
| SSD额外条件 | 原媒体以外至少150 GiB proxy/cache任务空间，且仍满足安全余量 | 至少300 GiB | 至少600 GiB |

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 基础专业规模（已锁定） | 面向短片、访谈、社媒与中小型专业节目；超过3标签/250 Asset仍可继续 | fixture、proxy预算与回归面最可控，较早形成可信基线 | 后续按证据升到B，不改变软建议原则 | 45分钟、900 Clip、6V/12A、4K30混合工程在建议内 |
| B 标准专业规模（未选） | 覆盖较长节目与更大素材库，5标签/500 Asset/2小时Sequence | 首版性能和专业能力实现压力明显增加，需要更成熟virtualization/cache | 可向长节目与多Sequence扩展 | 90分钟、2500 Clip、10V/20A、多语言字幕工程在建议内 |
| C 扩展专业规模（未选） | 以长节目和大型素材库为第一版公开目标 | benchmark、内存、磁盘、UI虚拟化与后台调度成本最高 | 后续增量空间最大，但首版失败面也最大 | 3小时、5500 Clip、16V/32A工程仍需满足选定响应档 |

### 15.3 `OPEN-012-R`：用户可感知响应目标

下表B列已经锁定为R档、A基础专业规模fixture下的产品目标；“p50 / p95”表示典型一半样本/绝大多数样本不超过。A/C列只保留历史取舍。M档不承担R档同一组p95量化承诺，但输入接受、正确性、可观察降级和安全取消底线保持一致。后台terminal没有可证明固定时长时不伪造目标，只量化提交、阶段与取消反馈。

| 场景 | A 紧响应 p50/p95 | B 平衡响应 p50/p95 | C 保守响应 p50/p95 | 完成口径 |
| --- | --- | --- | --- | --- |
| cold启动到Welcome显示 | 2.0s / 3.5s | 3.0s / 5.0s | 4.0s / 7.0s | Welcome主要动作和状态可见 |
| cold启动到可操作 | 3.0s / 5.0s | 4.0s / 7.0s | 6.0s / 10.0s | New/Open可用且输入可接受 |
| warm启动到可操作 | 1.5s / 3.0s | 2.0s / 4.0s | 3.0s / 6.0s | 同上，单独报告warm |
| New/Open开始反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | 目标与processing状态已归属 |
| 工程打开到Editor可操作 | 5s / 10s | 8s / 15s | 12s / 25s | 当前标签基本编辑/Save/Close可用；后台检查可继续 |
| Import选择后首次反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | 选择已接受、文件数和所属标签可见 |
| probe首项进入checking | 0.5s / 1.0s | 1.0s / 2.0s | 2.0s / 4.0s | 首项真实阶段，不是批量spinner |
| 首个thumbnail结果（cold） | 2s / 5s | 4s / 8s | 6s / 12s | 首个fresh代表图或明确失败/占位 |
| 菜单/工具栏/快捷键反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | 状态或禁用原因更新 |
| Timeline点击/选择 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | selection/focus fresh投影 |
| move/trim/blade/delete提交 | 75ms / 150ms | 100ms / 250ms | 200ms / 400ms | Project/history/dirty原子结果 |
| Undo/Redo | 100ms / 200ms | 150ms / 300ms | 250ms / 500ms | 完整Project和投影完成 |
| zoom/scroll下一正确视觉更新 | 16ms / 50ms | 33ms / 80ms | 50ms / 120ms | viewport正确；旧filmstrip不冒充 |
| 连续zoom/scroll最长冻结 | 250ms / 500ms | 400ms / 800ms | 600ms / 1.2s | 窗口仍接收输入，冻结单独记录 |
| 标签切换完整投影 | 200ms / 400ms | 300ms / 600ms | 500ms / 1.0s | 标题/Timeline/Media/Program/命令一致；旧声音立即停止另验 |
| Program seek目标反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | 目标位置与seeking状态可见 |
| Program seek稳定画面（warm proxy） | 250ms / 500ms | 400ms / 800ms | 700ms / 1.5s | fresh frame/gap/EOS，不含旧稳定画面 |
| Program seek稳定画面（cold original） | 0.8s / 2.0s | 1.2s / 3.0s | 2.0s / 5.0s | 同上；复杂媒体超出时持续显示真实buffering |
| frame step稳定结果（warm） | 150ms / 350ms | 250ms / 500ms | 400ms / 800ms | 相邻精确位置与fresh结果 |
| Save/Save As开始反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | SAVING与目标可见 |
| Save publication完成 | 2s / 4s | 3s / 6s | 5s / 10s | 真实receipt后clean；用户选路径时间排除 |
| Export/AI/proxy提交反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | 请求摘要与所属标签已接受 |
| 任务queued/running状态可见 | 300ms / 700ms | 500ms / 1.0s | 800ms / 1.5s | 真实阶段；不代表terminal |
| Cancel请求反馈 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | cancel requested可见；terminal另计 |
| Close/Exit进入处理状态 | 50ms / 100ms | 75ms / 150ms | 100ms / 250ms | dirty/任务摘要或closing状态可见；terminal另计 |

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 紧响应（未选） | 更接近高端专业工具的即时感；复杂original更频繁建议proxy | 性能工程、预取和UI虚拟化要求最高，首版风险大 | 可在保持目标时扩大规模 | 95% warm proxy seek需500ms内fresh |
| B 平衡响应（已锁定） | 常用命令即时，打开/seek有清楚阶段且不过度宽松 | 需要真实优化但更适合首版可测交付 | 后续可逐项收紧p95 | 95%编辑提交250ms内、warm proxy seek800ms内 |
| C 保守响应（未选） | 仍有即时接受反馈，但打开和cold original允许更长等待 | 最容易达成，专业用户可能明显感到迟缓 | 可先交付再收紧，但会形成体验债务 | cold open可到25s、cold original seek可到5s |

### 15.4 `OPEN-075`：Proxy建议后确认

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 纯手动（未选） | 只有用户点Generate才创建，只有用户明确开启“使用proxy”才切换 | 最可预测、自动化最低；用户需理解何时生成 | 可增加建议而不改变既有proxy身份 | 4K60卡顿时产品只显示状态和Generate入口，不主动弹建议 |
| B 建议后确认（已锁定） | 产品依据分辨率、codec复杂度、掉帧或资源压力提出非阻塞建议，显示对象与预计空间；用户确认后生成；用户开启“优先proxy”后只在fresh、完整且有效时自动切换 | 可解释且减少试错，需要建议抑制与确认摘要；禁止静默生成和任务风暴 | 后续可增加批量规则和更准确估计 | 打开4K Long-GOP工程后提示“为12个Stream生成约80GiB”，确认后排队 |
| C 规则自动化（未选） | 用户选择应用级/工程会话规则后可自动生成并切换，任务中心提供暂停和例外 | 自动化最强，磁盘、隐私、任务风暴与多标签复杂度最高 | 可演进为内容感知与性能模式 | “导入4K自动生成”开启后，新Asset自动排队，仍不改变Project dirty |

### 15.5 `OPEN-076`：Cache预算与自动清理

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 固定预算（未选） | 默认可重建cache上限100GiB；保持至少50GiB空闲；超限按stale→最久未用清理，proxy只手动删除 | 最简单、不同磁盘容量适应性较差 | 可增加卷比例和分类预算 | 2TiB盘和256GiB盘都用100GiB上限，低空间仍以50GiB安全线优先 |
| B 自适应预算（已锁定） | 默认使用cache卷10%，下限50GiB、上限300GiB；保持`max(50GiB, 卷容量10%)`空闲；只自动清理普通可重建cache，proxy默认由用户管理 | 适应常见SSD，规则可解释；50GiB下限不是预分配，安全余量不足时实际可新增cache可以为零 | 可按类别细分并允许高级覆盖 | 1TiB盘默认100GiB普通cache预算并保留至少100GiB空闲；A规模150GiB任务空间不是cache预算 |
| C 用户分类预算（未选） | 首次设置thumbnail/filmstrip/waveform/preview/AI/proxy各类预算和最低空闲；可选择自动包含未固定proxy | 控制最强但首版设置、迁移和错误解释复杂 | 可形成工作区/项目性能配置 | 用户给proxy 500GiB、普通cache 150GiB，空间不足按自选顺序处理 |

### 15.6 `OPEN-077`：固定前台优先

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 固定前台优先（已锁定） | 明确固定次序：Project mutation、Save publication、Cancel/Close安全状态和当前输入 → 当前Preview/Timeline → 已确认active任务的最低可观察前进 → 当前标签可重建派生 → 后台标签可重建派生；后台有公平进展 | 最易测试和解释，未必对所有硬件最优；资源允许时后台必须进展，否则显示等待原因和恢复动作 | 可在不改变可观察次序下优化内部调度 | Preview播放+Export+proxy时，proxy暂停，Export缓慢前进，编辑和Save仍响应 |
| B 自适应优先级（未选） | 产品根据交互、播放、热状态与压力动态调节，同时显示“因前台活动降频/等待” | 资源利用更好，需要稳定避免抖动和不可解释变化 | 可逐步引入更丰富负载信号 | 用户停止scrub后proxy自动恢复；再次seek时短暂降频 |
| C 用户性能模式（未选） | 提供Editing、Balanced、Delivery三种模式，每种仍保护正确性和Save/Cancel | 用户控制最强，首版状态矩阵和支持成本最高 | 可增加自定义但不应写入Project | Delivery模式提高Export份额，Preview显示可能buffering但不使用错误frame |

### 15.7 `OPEN-078`：首次P1有限analysis范围

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 仅既有消费者的确定派生（已锁定） | 只包含Media代表帧、Timeline waveform/filmstrip、当前Program scopes，以及AI任务明确请求的有界contact sheet/准确帧/短范围上下文；无通用语义分析入口 | 范围最小、用途与失效最清楚；“明确消费者”必须已有审核用途和真实交付入口，未交付消费者不得提前自动运行 | 未来按一个消费者一个决策增加语义分析 | 导入不会自动scene detect；已交付AI入口需要特定短范围时才建立任务 |
| B 增加用户触发的scene候选（未选） | A全部，加“对选中Asset生成scene boundary候选”，只供已交付AI/Timeline消费者审阅，不自动改Project | 需要新消费者、候选与准确时间验收，但仍不扫描全部媒体 | 可增加按bin/Sequence批量和增量刷新 | 用户选一个采访素材生成切分候选，拒绝后Project不变 |
| C 增加受控转写/OCR/scene包（未选） | B全部，再对用户选定Asset提供转写与OCR派生，默认本地、逐项用途与授权 | 首版计算、存储、语言、隐私和错误面最大 | 后续可做检索/embedding，但不得自动继承发送权 | 用户显式选择10个Asset做本地转写；未选择素材不扫描 |

### 15.8 `OPEN-079`：近期终态摘要量化

本决定只量化`OPEN-073`，不重开“应用保留近期摘要、完整report由用户显式保存”的锁定行为。

| 选项 | 用户看到什么 | 首版影响 | 后续扩展 | 具体例子 |
| --- | --- | --- | --- | --- |
| A 20项或30天（已锁定） | 最多20项且最老不超过30天，先到任一边界即清理；用户可手动清摘要 | 隐私与实现面最小，近期任务较多时历史较短；不删除用户显式保存的完整report | 可在证据后扩大，不影响完整report | 第21项写入时清最旧；31天前摘要即使未满20项也过期 |
| B 50项或90天（未选） | 最多50项且最老不超过90天 | 更便于追踪季度内交付，占用和路径脱敏测试增加 | 可增加筛选/固定，但不恢复队列 | 高频用户可保留约一个季度终态概览 |
| C 用户选择受控档（未选） | 在20/30天、50/90天、100/180天三档中选择，仍不保存完整report | 首版设置、迁移和清理状态更复杂 | 可加企业政策但不纳入Project | 用户选长期档仍只能看到摘要字段，完整report需显式保存 |

### 15.9 权威锁定结果

| 决策轴 | 已锁定结果 | 理由 |
| --- | --- | --- |
| `OPEN-012-D` | B 最低/推荐双档 | 用户能理解能否使用与何时需要proxy；R同时作为量化参考可减少首版维护面。未来若需独立V档，必须另行评审，不自动采用历史C方案。 |
| `OPEN-012-S` | A 基础专业规模 | 先为60分钟、250 Asset、1500 Clip和受控多轨建立可信证据，比从最大规模开始更可测、可解释。 |
| `OPEN-012-R` | B 平衡响应 | 保留专业工具的即时反馈与合理p95，同时不给首版冷打开和复杂original设过度激进目标。 |
| `OPEN-075` | B 建议后确认 | 比纯手动更能帮助4K用户，又不静默消耗大量磁盘或创建任务风暴。 |
| `OPEN-076` | B 自适应预算 | 能适应不同SSD容量，规则仍足够简单；默认不自动删用户proxy。 |
| `OPEN-077` | A 固定前台优先 | 最容易形成可重复验收和清楚用户心智，同时为active任务保留最低前进并避免后台永久饥饿。 |
| `OPEN-078` | A 仅既有消费者确定派生 | 与`OPEN-038`“有限”和`OPEN-067`渐进上下文最一致，不把scene/OCR/转写一次性塞入首版。 |
| `OPEN-079` | A 20项或30天 | 足以承接“近期摘要”，同时控制隐私、磁盘和产品表面；完整历史已有显式保存report路径。 |

以上组合已经通过战略审核，是本基线的唯一权威产品政策。核心不是数值最大或自动化最强，而是先形成能复现、能解释、能逐步扩展的第一版主流桌面基线。

### 15.10 平台范围边界

- R1k第一版性能目标和兼容性验收矩阵面向主流桌面配置；LoongArch、国产操作系统及其他国产软硬件生态不进入本轮承诺，后续必须独立进行兼容性适配评审。
- 该排除不表示Windows、Linux或其他系统的完整正式支持矩阵已经确定；最低OS版本、发行版、installer和runtime支持继续由`REL-002`及未来发布工作决定。
- 后续平台适配可以关闭或降低可选硬件加速、后台proxy、analysis、派生预生成、后台并发和高质量实时Preview，但不得降低Project读写、Timeline编辑/Undo/Redo、dirty/Save/Close保护、原媒体/proxy身份、多标签隔离或Export正确性。
- R1k不绑定CPU/GPU品牌、硬件解码API、provider或内部实现架构；独显和硬件解码不是正确性的前提。

## 16. 跨领域职责与交接

| 领域 | 继续拥有 | 向Performance/Proxy/Cache提供 | Performance不得越权 |
| --- | --- | --- | --- |
| Core Project | 工程真相、精确时间、持久对象和合法性 | 可测fixture的规范Project与mutation结果 | 为性能创建近似Project、跳过校验或改公开API |
| Media | Asset/Stream、binding、revision、offline/changed/unverified、proxy媒体关联 | fresh身份、Stream选择、失效触发和源可用性 | 猜第一Stream、接受媒体、把proxy建成Asset真相 |
| Timeline | Clip mapping、Sequence时间、zoom/viewport、filmstrip需求与结构编辑 | 可见范围、映射、generation和响应观察点 | 用cache时间替代source mapping或改变节目时间 |
| Preview | Source/Program准确frame、seek、step、transport、gap/EOS和稳定结果 | T1/T2状态、当前是否使用proxy、pressure降级状态 | 把旧frame当fresh、为响应目标改准确时间语义 |
| AI Editing | intent/scope/baseline/candidate、渐进上下文和发送授权 | task-scoped派生用途、授权与stale条件 | 自动扫描/上传或把analysis扩大为AI授权 |
| Delivery | 冻结请求、原媒体要求、临时数据、发布、report与近期摘要语义 | active任务空间/阶段/优先需求和终态摘要字段边界 | 删除active temp、用proxy导出、重开`OPEN-073` |
| Workspace | 标签集合、前台上下文、Close/Exit和任务归属 | 当前标签、后台标签、关闭/重启边界 | 自动关闭标签、丢dirty或自建Exit政策 |
| Color | 输入解释、节目色彩意图、校色与scope测量语义 | 能影响proxy/cache失效的Color解释与fresh Program结果 | 猜Color、用stale scope或改变节目意图 |
| Audio | Project mix、监听、waveform消费者与节目音频正确性 | waveform用途、音频负载和Preview/Export一致性 | 用波形代替音频真相或为性能降音频正确性 |
| Effects/Titles/Captions | 持久效果、图文、字幕与渲染语义 | fixture复杂度和失效输入 | 关闭已交付能力以通过benchmark |
| Architecture / ADR | owner、依赖、worker/queue、存储布局、第三方库与替换条件 | 承接已审核产品目标 | 用当前对象图、timer或provider缩小产品要求 |
| Contract / tests | 状态、错误、revision/generation、清理原子性和量化测试入口 | 固定可执行公开行为与证据 | 把Markdown历史未选方案当运行时manifest或提前公开API |

## 17. 产品验收场景

所有场景只描述用户路径和可观察通过条件；具体数值统一使用`OPEN-012`锁定的M/R设备、A规模fixture与B平衡响应，资源与P1行为统一使用`OPEN-075`–`OPEN-079`。历史未选方案不得替代验收失败。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `PPC-SC-001` 设备说明 | 查看最低M/推荐R说明 -> 对比1080p/4K、original/proxy | 两档CPU、内存、GPU/硬解、SSD/空闲、显示/DPI、OS和素材预期完整；R同时是量化参考，无品牌/API绑定 | `PPC-REQ-001`–`PPC-REQ-010`、`OPEN-012-D` |
| `PPC-SC-002` 最低设备1080p | 在M档打开建议规模内1080p fixture -> original编辑 -> proxy编辑 | original/proxy条件和未达实时的提示与M档说明一致；正确性相同，且不套用R档同一组p95 | `PPC-REQ-004`、`PPC-REQ-008`–`PPC-REQ-009` |
| `PPC-SC-003` 最低设备4K | 在最低档打开4K30/60复杂素材 -> 查看建议 -> 继续original或生成proxy | 不虚假承诺实时；用户可继续且看见影响/建议，proxy不改Project | `PPC-REQ-008`–`PPC-REQ-011`、`PPC-REQ-071`–`PPC-REQ-082` |
| `PPC-SC-004` 建议规模fixture | 在参考设备加载选定Asset/时长/Clip/四类Track/字幕/Effects/派生负载 | fixture每个维度可复现，SSD条件满足，结果不靠删功能通过 | `PPC-REQ-012`–`PPC-REQ-018`、`OPEN-012-S` |
| `PPC-SC-005` 超出软建议 | 超过标签、Asset或Clip建议 -> 继续打开/编辑/保存/关闭 | 显示具体超出项、可能影响和动作；不硬阻止、不自动关标签、不丢dirty | `PPC-REQ-011`、`PPC-REQ-019` |
| `PPC-SC-006` cold/warm启动 | 在R档参考设备重复cold/warm启动 | Welcome显示和可操作分别计时；报告样本/p50/p95/失败，符合B平衡响应 | `PPC-REQ-033`、`PPC-REQ-050`–`PPC-REQ-054`、`OPEN-012-R` |
| `PPC-SC-007` New/Open反馈 | New/Open确认 -> 工程加载 -> 后台媒体检查继续 | T1及时出现；Editor可操作与全部检查完成分开；目标标签准确 | `PPC-REQ-034`–`PPC-REQ-035` |
| `PPC-SC-008` 批量Import首反馈 | 选择大量混合媒体 -> 观察第一项checking/首结果/全部结果 | 不等待全批次才反馈；逐项状态真实，R档/A规模下符合B平衡响应 | `PPC-REQ-036`–`PPC-REQ-037` |
| `PPC-SC-009` 命令与编辑响应 | 菜单/工具栏/快捷键 -> selection -> move/trim/blade/delete -> Undo/Redo | T1/T2分开且只作用当前标签；原子结果与p50/p95符合B平衡响应 | `PPC-REQ-038`–`PPC-REQ-040` |
| `PPC-SC-010` zoom/scroll压力 | 长Sequence连续zoom/scroll并显示filmstrip | viewport映射正确、最长冻结可测；旧filmstrip不冒充，Project不变 | `PPC-REQ-041`、`PPC-REQ-051`–`PPC-REQ-053` |
| `PPC-SC-011` 标签切换 | 达到建议标签数且各有不同frame/task/dirty -> 快速切换 | 完整前台投影符合目标；旧声音立即停、旧结果不跨标签 | `PPC-REQ-042`、`PPC-REQ-061`、`PPC-REQ-067` |
| `PPC-SC-012` seek original/proxy | cold original与warm proxy分别seek到frame/gap/EOS | 目标反馈与稳定fresh结果分别计时；旧稳定画面标识清楚 | `PPC-REQ-043`、`PPC-REQ-052`–`PPC-REQ-054` |
| `PPC-SC-013` frame step | Source VFR和Program gap/边界逐帧 | 相邻位置和fresh结果符合既有时间语义与B平衡响应，不伪造帧 | `PPC-REQ-044` |
| `PPC-SC-014` Save反馈 | 建议规模dirty工程Save/Save As -> 成功/权限/空间失败 | SAVING立即可见；真实receipt才clean；失败保持Project/旧文件且UI响应 | `PPC-REQ-045`、`PPC-REQ-055` |
| `PPC-SC-015` 任务提交与取消 | 分别提交Export/AI/proxy -> Cancel -> 底层延迟terminal | 提交/queued/running/cancel requested符合目标；terminal不被spinner或请求接受冒充 | `PPC-REQ-046`–`PPC-REQ-047` |
| `PPC-SC-016` Close/Exit | 多dirty标签与活动任务 -> Close/Exit | 快速进入可观察汇总/processing；真实终态前窗口响应且不提前消失 | `PPC-REQ-048`、`PPC-REQ-064`–`PPC-REQ-066` |
| `PPC-SC-017` ETA真实性 | 启动可估算和不可估算长任务 -> 负载变化 | 阶段真实；有证据才显示并更新ETA，不伪造完成百分比 | `PPC-REQ-049` |
| `PPC-SC-018` 全资源竞争 | Preview播放+Export+AI上下文+proxy+thumbnail+filmstrip+waveform+scope+analysis | 按固定前台优先显示active/waiting/degraded；编辑/Save/Cancel响应，正确性不降，后台不永久饥饿 | `PPC-REQ-055`–`PPC-REQ-070`、`OPEN-077` |
| `PPC-SC-019` Preview中生成proxy | 播放4K original -> 生成proxy -> seek/scrub | proxy可降频/暂停并诚实显示；Preview无错误frame，恢复后fresh | `PPC-REQ-057`、`PPC-REQ-068` |
| `PPC-SC-020` Export中analysis | active Export -> 启动当前/后台analysis并继续编辑保存 | Export冻结正确且前进；analysis可等待，Project操作不被锁死 | `PPC-REQ-058`–`PPC-REQ-060` |
| `PPC-SC-021` 多标签公平性 | A/B/C分别probe/thumbnail/proxy -> 在A持续操作后停止 | A前台优先；B/C不跨标签且资源允许后有进展或明确等待/提升动作 | `PPC-REQ-061`–`PPC-REQ-063` |
| `PPC-SC-022` late result | 请求派生数据 -> trim/Replace/重选/切标签/关闭 -> 旧结果返回 | revision/generation不匹配结果被拒绝，不复活标签或覆盖fresh状态 | `PPC-REQ-064`、`PPC-REQ-067`–`PPC-REQ-068` |
| `PPC-SC-023` Proxy建议后确认 | 打开复杂素材 -> 观察非阻塞建议 -> 查看对象/空间 -> 取消或确认 -> 启用“优先proxy” | 未确认不生成；确认后准确排队；只有fresh、完整、有效proxy自动用于Preview，且不产生dirty或任务风暴 | `PPC-REQ-071`–`PPC-REQ-080`、`OPEN-075` |
| `PPC-SC-024` Proxy暂停取消重试 | 批量生成 -> pause/resume -> cancel -> failure -> retry/regenerate | 每项状态真实；partial不ready；旧revision只能regenerate | `PPC-REQ-073`–`PPC-REQ-079` |
| `PPC-SC-025` Proxy Stream粒度 | 多视频Stream Asset分别生成一个Stream proxy -> 切Stream | 哪个Stream ready/in use清楚；错误Stream proxy不被复用 | `PPC-REQ-071`–`PPC-REQ-073`、`PPC-REQ-081` |
| `PPC-SC-026` 原片/proxy切换 | 同一位置切original/proxy并播放、seek、step | 时间、构图、mix、Color和dirty不变；当前使用来源可见 | `PPC-REQ-081`–`PPC-REQ-083` |
| `PPC-SC-027` Offline proxy Preview/Export | 原媒体offline但fresh proxy存在 -> Preview -> Export | Preview持续proxy-only警告且可受限查看；Export默认明确阻塞 | `PPC-REQ-084`–`PPC-REQ-085` |
| `PPC-SC-028` Proxy失效矩阵 | 原媒体变化、Relink、Replace、Stream重选、Color解释变化 | 旧proxy停止消费并stale/复核；不按路径或ID猜测恢复 | `PPC-REQ-086`–`PPC-REQ-090` |
| `PPC-SC-029` 删除使用中proxy | Preview正在用proxy -> 用户Delete | 先停止使用并切original或暂停；删除后状态不谎报，Project不dirty | `PPC-REQ-074`、`PPC-REQ-076`、`PPC-REQ-082` |
| `PPC-SC-030` Cache占用与三种清理 | 查看占用 -> 单Asset/单工程/全部可重建清理 | 类别、预计释放与排除清楚；只删精确范围，Project不dirty并按需重建 | `PPC-REQ-092`–`PPC-REQ-100` |
| `PPC-SC-031` 正在使用的cache | 播放/绘制/scope/AI使用派生数据时清理 | 先停止使用或排除；无删除竞态、错误frame或假释放量 | `PPC-REQ-096`–`PPC-REQ-100` |
| `PPC-SC-032` Cache位置迁移 | 默认位置 -> 自定义位置 -> migrate/cancel/fail -> 重试 | 选择和迁移可观察；失败不删源数据、不改Project、不静默fallback | `PPC-REQ-101`–`PPC-REQ-105` |
| `PPC-SC-033` 可移动磁盘断开 | cache/proxy位置在可移动盘 -> 运行中断开/重连 | 任务暂停/失败并定位卷；重连后重新验证，不把cache故障报媒体offline | `PPC-REQ-104`–`PPC-REQ-105`、`PPC-REQ-133` |
| `PPC-SC-034` Cache预算与自动清理 | 达到10%/50–300GiB预算或安全余量 -> 观察自动清理 -> 禁用自动清理 | 只清理普通可重建cache；proxy不被普通清理；安全余量不足时新增量可降为零，50GiB不预分配 | `PPC-REQ-106`–`PPC-REQ-113`、`OPEN-076` |
| `PPC-SC-035` 运行中磁盘减少 | proxy/Delivery运行时外部占用磁盘使空间跌破安全线 | 先停新可重建写入并保护正式输出；重新检查后恢复，partial不ready | `PPC-REQ-106`–`PPC-REQ-109`、`PPC-REQ-128` |
| `PPC-SC-036` 外部清cache | 关闭应用后外部删除部分cache -> 重开 | 缺失视为not present并重建；索引不冒充存在，无Project/媒体损坏 | `PPC-REQ-097`、`PPC-REQ-100` |
| `PPC-SC-037` 有限analysis范围 | 检查既有明确消费者 -> 导入未选媒体 -> 通过真实交付入口触发允许类别 | 只有Media代表图、Timeline waveform/filmstrip、当前Program scopes和AI明确请求的有界上下文可运行；未交付消费者不提前运行，媒体不自动全盘扫描 | `PPC-REQ-114`–`PPC-REQ-124`、`OPEN-078` |
| `PPC-SC-038` Analysis取消与stale | analysis运行 -> cancel -> Replace/Stream重选 -> 迟到结果 | cancel状态真实；旧结果stale且不进入Project/新Asset | `PPC-REQ-116`–`PPC-REQ-120` |
| `PPC-SC-039` AI授权隔离 | 本地analysis存在 -> AI请求发送同类/新类数据 -> 拒绝 | 本地存在不等于上传授权；拒绝后无发送且AI按R1e降级 | `PPC-REQ-118`、`PPC-REQ-123` |
| `PPC-SC-040` 内存压力 | 建议规模+竞争任务 -> 注入内存压力 -> 解除 | 可重建驻留先降级且状态可见；Project/history/Save正确，恢复后fresh | `PPC-REQ-125`–`PPC-REQ-126`、`PPC-REQ-136` |
| `PPC-SC-041` 隐私与路径 | 查看普通任务通知、cache设置/Details、断网运行 | 普通通知路径最小化；主动Details可定位；本地派生不上传 | `PPC-REQ-129`–`PPC-REQ-132` |
| `PPC-SC-042` 安全删除边界 | 自定义cache指向含外部文件/别名/链接的目录 -> 清理 | 只删Movix精确拥有派生数据；原媒体、Project、外部文件全保留 | `PPC-REQ-132` |
| `PPC-SC-043` Delivery临时数据 | active Export与cache清理同时运行 -> terminal后残留清理失败 | active temp不被清；正式结果正确；terminal残留按Delivery独立报告 | `PPC-REQ-026`、`PPC-REQ-096`、`PPC-REQ-134` |
| `PPC-SC-044` 近期摘要量化 | 连续完成不同终态任务 -> 超过20项或30天 -> 手动清摘要 -> 显式保存report | 任一边界先到即清理且用户可手动清；完整report独立保留；不恢复未完成队列、不越权清日志/recovery | `PPC-REQ-027`、`PPC-REQ-135`、`OPEN-079` |
| `PPC-SC-045` 验收重复性 | 在固定fixture执行cold/warm、original/proxy、单/多标签、无竞争/竞争、正常/压力三轮 | UI/吞吐分开，样本与p50/p95完整；失败未被删功能、降正确性或换小fixture掩盖 | §14、`PPC-REQ-050`–`PPC-REQ-054` |

## 18. 当前实现 / Contract 与目标产品的显式差距

| 差距 | 目标产品要求 | 当前实际事实 | 本稿处理 |
| --- | --- | --- | --- |
| 产品目标尚无实现证据 | 已锁定M/R设备、A规模fixture、B响应、cold/warm/original/proxy与压力矩阵 | 当前测试通过数、单机耗时和运行吞吐只是历史/实现证据，不能证明达到产品目标 | 不从现有耗时倒推；后续benchmark按`OPEN-012`建立证据 |
| timer/worker不是政策 | 用户响应目标和资源竞争可观察 | 当前Qt有5 ms pump、部分产品观察/continuation使用50 ms timer；Export有当前有界worker实现 | 明确不修改、不提升为长期目标，不预选未来调度 |
| 多标签产品缺失 | 每标签任务隔离、当前优先和软建议 | 当前仍以单活动DocumentSession/runtime为基础，真实多标签composition未完成 | 登记架构缺口，不决定owner集合 |
| Proxy产品缺失 | 生成/暂停/取消/重试/删除/失效/使用状态完整闭环 | 当前代码没有已交付proxy管理、proxy Preview切换或proxy缓存产品面 | 不用文件/codec primitive冒充产品完成 |
| Cache管理缺失 | 分类占用、精确清理、预算、安全空间、自定义位置与迁移 | 当前没有统一产品cache manager、磁盘预算、目录迁移或清理状态契约 | 交给后续Architecture/Contract |
| Thumbnail/filmstrip/waveform不完整 | 三类独立语义、fresh/stale与压力行为 | 当前只有有限UI占位/历史基础，没有R1b/R1c目标的完整代表图、filmstrip、waveform产品闭环 | 不把占位或主题token当功能 |
| Preview目标有限 | seek/step/original-proxy、竞争压力和Source/Program完整量化 | 当前正式基础主要是有限Program A/V transport；独立Source与完整专业Monitoring尚未实现 | 量化目标不修改现有Preview Contract |
| AI与analysis缺失 | 受控有限analysis、渐进上下文、授权与资源政策 | 当前无正式AI产品入口、候选/授权闭环或通用analysis产品 | 不建设未来用途数据库，不扩大R1e授权 |
| Delivery资源与摘要缺失 | active任务空间、竞争、20项/30天近期摘要 | 当前Export是有限单active协调/硬切输出，没有P1队列、近期摘要与完整report产品 | 保持R1j冻结/原媒体/`OPEN-073`边界并服从`OPEN-079`量化 |
| 专业节目负载未实现 | Effects/Titles/Captions/Color scopes/Audio mix纳入fixture | 当前Core/Preview/Export只覆盖早期有限语义，完整专业P1能力未实现 | fixture是目标负载；未交付时诚实记录，不关闭要求 |
| 无benchmark资产与入口 | 固定可再分发fixture、重复采样与报告 | 当前仓库没有本稿所定义的性能fixture/benchmark/统计入口 | 后续单独授权，不在纯文档任务实现 |

上述差距是代码/Contract现状与已提出产品目标之间的显式关系，不是授权同时修改多层来源。当前5 ms/50 ms timer、worker数量、测试总耗时和本机偶然吞吐都不是产品性能真相。

## 19. 后续 Architecture / Contract 交接与未覆盖风险

### 19.1 Architecture / ADR 后续交接

- 决定proxy/cache/analysis与Workspace、Media、Preview、AI、Delivery之间的owner和依赖，不污染`movix.core`；
- 评估成熟媒体、缓存、硬件能力与监控库，说明runtime/optional/dev依赖及替换边界；
- 决定有界worker/进程/GPU队列、前台优先、公平、取消、pause/resume与退出的组合方式；
- 决定cache/proxy目录、索引、原子publication、迁移、安全删除与多卷策略；
- 决定内存/磁盘压力观察、任务中心和多标签runtime的composition；
- 如形成长期存储、调度或硬件策略，记录ADR，不把实现细节塞回Product稿。

### 19.2 Contract 后续交接

- 固定proxy、cache、analysis的公共状态、错误、revision/generation、fresh/stale、cancel/pause/retry/delete语义；
- 固定Media proxy关联与Preview“当前使用proxy”的可观察边界，同时保持proxy不进入Project truth；
- 固定精确清理范围、in-use阻止、partial cleanup、目录断开、空间预检和恢复错误；
- 固定任务归属、多标签late result隔离、资源降级和恢复freshness；
- 建立性能fixture版本、观察点、计时入口、采样统计和报告格式；Markdown不是运行时manifest或测试oracle；
- 为`OPEN-012`已锁定数值建立可执行测试入口，但不把历史未选方案或设备品牌写进公共API。

### 19.3 未覆盖风险

- 不同codec、driver、硬件解码能力和操作系统调度差异可能让同一“能力等级”波动，参考设备等价性仍需真实证据；
- 建议规模内同时启用未来全部专业P1能力，可能超过首次实现的渲染/内存能力；需要分阶段报告，而不是缩小已锁定领域正确性；
- proxy在原媒体offline时允许受限Preview会增加用户误以为可Export的风险，持续来源标识与preflight必须共同验收；
- cache跨工程复用可能节省空间，但会扩大identity、隐私和安全删除风险；本稿不授权跨工程共享实现；
- 协作取消和第三方解码/编码调用可能无法在固定时间terminal；产品只能保证请求反馈、结果接受权与窗口响应；
- 空间估计可能因VBR、效果、字幕和外部并发写入变化；必须保守并允许动态更新，不承诺精确最终大小；
- 自动清理在可移动磁盘、链接、外部清理和权限变化下存在误删风险；后续Contract必须以精确拥有证据和失败保守为底线；
- limited analysis的消费者若尚未真实交付，对应类别不能因本稿选中就提前自动运行；Product选择不等于实现已可用；
- 近期终态摘要与完整report的字段、路径脱敏和诊断交接仍需R1j/Diagnostics协作；`OPEN-079`只锁定20项/30天、先到即清理与手动清除，不越权决定`OPEN-013`/`OPEN-014`；
- 正式OS支持、release provider、installer和分发能力仍由后续发布需求决定，参考设备测试不构成正式平台认证。

## 20. 数量、评审状态与阶段影响

- 本文包含连续唯一的`PPC-REQ-001`–`PPC-REQ-144`，共144项详细要求。
- 本文包含连续唯一的`PPC-SC-001`–`PPC-SC-045`，共45项产品验收场景。
- 本文记录八个已锁定决策轴：`OPEN-012`的设备/规模/响应三个内部子轴，以及稳定`OPEN-075`–`OPEN-079`五项决定；历史A/B/C不构成并行政策。
- `OPEN-012`锁定D-B / S-A / R-B；`OPEN-075`锁定proxy建议后确认；`OPEN-076`锁定自适应cache预算；`OPEN-077`锁定固定前台优先；`OPEN-078`锁定仅既有明确消费者的确定性派生；`OPEN-079`锁定近期终态摘要20项或30天。本稿在R1k审核时保留的历史全局状态快照为：全局稳定决定为79项、已锁定75项、待决4项；待决集合仅`OPEN-011`、`OPEN-013`、`OPEN-014`、`OPEN-041`。该历史快照不代表当前全局状态，不指导当前决策、实现或验收。当前全局决定状态以[Desktop Editor Requirements](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)为准；涉及`OPEN-014`和`OPEN-084`的详细锁定结果以[Recovery / Diagnostics Requirements](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)为准。
- 本稿在R1k审核时保留的R0与行级状态历史快照为：R0 Requirement仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 114 / 2 / 6`；行级OPEN仍只有`CMD-004`、`VIS-004`。该历史快照不代表当前全局状态，不指导当前决策、实现或验收。
- R0与R1a–R1j审核状态及全部既有锁定产品决定不变。当前阶段标记为：**R1k Performance / Proxy / Cache详细产品需求基线已于2026-07-26通过战略审核。**
- 本基线不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、代码、测试、公共API、benchmark或下一领域。
- Workspace architecture、composition和全部代码实施继续暂停；E、v0.12.2与v0.12仍未完成，尚未进入v0.12.3。
