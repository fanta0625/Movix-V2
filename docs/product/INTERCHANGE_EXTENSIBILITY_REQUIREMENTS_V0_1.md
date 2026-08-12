# Movix v2 Interchange / Extensibility 详细产品需求 v0.1

## 1. 用户会看到什么

当前第一代 P0/P1 不交付 Interchange 或插件系统，也不显示虚假入口。以下路径只描述未来首次真正交付的 P2 增量，不把“首批”提升为当前第一代承诺。

除共同底线外，本节具体操作路径以第8节供未来P2评审的建议组合为示例；只有对应候选在正式P2规划中被选择后才生效，当前不构成产品要求或验收范围。

### 1.1 导入外部行业工程

未来若正式选择新Project落点，用户可以从 Welcome 的“从交换文件创建工程”或 Editor 的 `File > Import Interchange` 发起同一条受控流程；即使从已有工程中发起，也只创建一个新工程标签，不直接改写当前 Project。选择文件后，用户先看到：实际识别的格式、声明版本或方言、可选 Sequence、轨道与 Clip 数量、精确帧率和时间范围、gap、媒体引用与 Stream 可信度，以及逐类“保留 / 转换 / 降级 / 丢失 / 阻塞 / 未知”摘要。若正式选择其他落点，具体路径以对应候选为准。

此时只是隔离转换预览。它不是 Project，不产生 history、dirty、Save、recovery 或普通 Program Preview 内容。只有用户选择一个 Sequence、处理全部阻塞项、确认可接受损失并指定规范 `.movix` 目标后，才可创建新 Project；创建成功后才出现新标签。取消、损坏、失败、stale、版本不支持或用户拒绝损失时，现有 Project、标签、原交换文件和目标 `.movix` 均不变化。未来若另行批准“导入当前 Project”，其成功接受必须成为一个统一历史事务并造成 dirty；本稿不把该方案写成首批承诺。

### 1.2 导出交换工程

交换导出从与成片 Export 分开的 `Export Interchange` 产品入口发起。若正式选择单Sequence范围，用户需明确选择当前标签中的一条Sequence，系统不按底层容器顺序、最近访问对象或文件名猜测；若选择多个Sequence或整个Project，则按对应候选重新定义范围。提交前用户看到目标格式和方向、交换对象身份、精确时间范围、媒体引用政策，以及逐类保留、转换、降级、丢失、阻塞和未知项。

交换导出不等于四件事：原生 `.movix` Save 保存 Movix 工程真相；成片 Export / Delivery 生成可播放输出；SRT sidecar 只交付主要字幕轨的文本和时间；交换导出则把受支持的可编辑工程语义转换给其他工具。交换任务冻结当前 Project/Sequence 版本但不修改 Project、history、dirty 或 Save baseline。

成功表示目标交换文件自身完整、验证并安全发布；部分成功表示一个多文件结果中至少一项已发布、至少一项失败/取消/未尝试，绝不显示为完整成功；失败和取消不覆盖既有目标。覆盖确认只授权当时看到的准确目标，确认后目标被外部改变时该授权 stale。报告查看或显式保存报告不改变 Project。

### 1.3 用户如何理解 round-trip

产品不使用一个模糊“支持格式”同时代表 import、export 和 round-trip。每个格式、版本、宿主应用与方向分别公布矩阵。只有矩阵中明确列出的受支持子集，才可承诺“从格式 A 导入 Movix、再从 Movix 导回格式 A 后保持语义等价”。语义等价至少要分别核对精确时间、轨道顺序、gap、Clip source/timeline range、媒体引用、受支持 marker/transition 和已声明 ID 政策；它不自动等于字节相同、排序相同、所有私有 metadata 相同或宿主原生工程完全无损。

单向导入或单向导出的内容会明确标记“未承诺往返”。不能精确表达的内容按预检结果被阻塞、在用户确认后受控降级、明确忽略，或标记为未知；未知绝不冒充已保留。文件能被解析、扩展名匹配、某个库能读取、目标应用能打开，都不能单独宣传为无损兼容。

### 1.4 用户如何管理未来扩展

未来扩展管理入口会显示扩展名称、稳定身份、来源/发布者、版本、声明兼容范围、提供的能力和方向，以及它请求读取哪些 Project/媒体、写入哪些用户选择文件、是否请求网络或凭据类别。安装、启用、更新、禁用和移除是不同动作；拒绝一类权限不会自动授权另一类，也不会静默扩大到全部工程、媒体、路径、凭据或网络。

Project 依赖扩展时，用户能看到扩展身份、所需兼容范围、当前实际版本与状态。缺失、禁用、版本不兼容、权限拒绝或运行失败分别显示，不压成一个“插件错误”。卸载或禁用扩展不删除 Project 中的持久声明，也不自动形成永久 bypass。

### 1.5 继续编辑依赖扩展的工程

未知或缺失扩展的持久声明必须保留；不能安全保留时，Save / Save As 必须阻止并说明风险。与该扩展无关、且能证明不会破坏其声明的工程区域可以继续查看或编辑。若已启用扩展影响节目结果，可靠 Program Preview 与新 Export 默认一致阻塞；只有该能力事先定义了可验证降级语义并由用户明确选择时，两者才可一致降级。

`Retry` 只重试当前运行观察，不改 Project。临时 Preview bypass 只用于会话比较，不改 Project、history、dirty 或 Export。持久 bypass、Remove 和 Replace 都是明确 Project mutation：提交前显示范围与损失，完整成功后进入同一线性 Undo/Redo 并造成 dirty；取消、失败或 stale 时全部不变。任何动作都不得静默删除未知扩展数据。

## 2. 文档状态、目标与授权边界

- 状态：**Interchange / Extensibility详细产品需求可评审稿，等待战略审核**。
- Media Admission同步状态：删除Accept兼容动作的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；Interchange本身仍不成为当前产品能力。
- 目标：细化 [`REL-007`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 与 [`REL-008`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)，为正式 P2 规划时重新评审唯一待决稳定决定 `OPEN-041` 提供独立候选、未来建议组合和候选验收示例。
- 编号：本文使用连续唯一的 `IEX-REQ-###`、`IEX-SC-###` 和临时 `IEX-DEC-CAND-###`。它们不是新的 R0 Requirement 或稳定 OPEN ID。
- 决策状态：本文所有 A/B/C 及推荐组合均为可评审候选，不构成锁定；`OPEN-041` 保留至正式进入 P2 规划时，由产品负责人结合届时产品完成度、格式生态和真实用户需求重新评审。
- 统计边界：稳定决定仍为 84 项、已锁定 83 项、待决 1 项；待决集合仅 `OPEN-041`。R0 Requirement 仍为 122 项，`P0 / P1 / P2 = 77 / 32 / 13`，行级 `LOCKED / OPEN / DEFERRED = 116 / 0 / 6`，无行级 OPEN。
- 本轮授权：只建立本 Product / Requirements 可评审稿并在文档索引登记；不修改 `PROJECT_CONTEXT`、桌面总需求矩阵或其他已审核产品基线。
- 明确未授权：Architecture、ADR、Contract、Project JSON/Core 扩展、交换格式 schema、插件 API/SDK、沙箱机制、动态加载、第三方库选型、composition、Qt/UI、代码、测试、benchmark、公共 API、实施计划或 Git commit。

## 3. 目标、非目标与领域边界

### 3.1 产品目标

1. 为未来首次 P2 Interchange 增量定义一个受控、可验证、可报告的最小真实交换闭环；
2. 分别说明格式的 import、export 与 round-trip，不用“支持”掩盖方向差异；
3. 让用户在 Project mutation 或目标发布前理解保留、转换、降级、丢失、阻塞和未知内容；
4. 保持精确时间、媒体身份、失败原子性、统一历史、多标签隔离、冻结任务与路径隐私；
5. 为未来首次 P2 Extensibility 增量定义有限扩展面、安装信任、权限、版本、工程依赖和缺失行为；
6. 允许长期增加格式、round-trip 深度和受控扩展生态，但不承诺万能无损转换或通用插件宿主。

### 3.2 明确非目标

- 当前第一代 P0/P1 不交付行业交换或插件系统，不增加任何入口；
- 不把外部交换文件、转换报告、插件状态、缓存、候选预览或输出文件变成第二份 Project truth；
- 不定义 OTIO、FCPXML、AAF、EDL 或 Movix 的 schema、字段映射、adapter 接口或 SDK；
- 不选择第三方解析库、版本、runtime dependency、进程模型、签名技术、沙箱 API、操作系统权限实现或动态加载方式；
- 不授权媒体复制/收集/打包、云传输、远程服务、自动上传、删除原媒体或跨工程共享媒体 identity；
- 不把 opaque metadata 当成 Movix 尚未交付的专业能力，也不保证其他宿主会保存或理解它；
- 不把首个 P2 增量做成万能格式转换器、通用插件宿主、Panel/command/AI/provider 平台或完整 SDK 生态；
- 不重新决定 Workspace、Media、Timeline、Effects、Audio、Color、Titles、Delivery、Commands、Diagnostics 或 Performance 的既有权威行为。

### 3.3 领域和依赖边界

```text
外部交换文件（不可信输入）
        ↓
未来独立 Interchange 边界：识别、预检、候选转换、报告、发布
        ↓ 用户明确接受
合法 Movix Core Project（唯一工程真相）

未来扩展来源（不可信输入）
        ↓
扩展产品管理：身份、版本、能力、权限、状态
        ↓ 只通过未来已批准的受控边界
已定义的 Movix 持久语义或只读/文件转换能力
```

- `movix.core` 不直接依赖 OTIO、FCPXML、AAF、EDL 或具体第三方库；
- Interchange 只把外部语义转换成合法 Project，或把冻结 Project 转换成外部结果；不能绕过正式 Project 语义；
- Extensibility 只承载已经独立定义并授权的能力面，不能在 UI、缓存、私有文件或 opaque payload 中私建专业工程语义；
- Workspace 拥有标签、New/Open/Save/Close/Exit；Media 拥有 Asset/Stream/URI/revision；Timeline 拥有 Sequence、精确时间和结构；各专业领域拥有自身节目语义；Delivery 拥有成片任务；Commands、Diagnostics、Performance继续拥有各自横切底线。

## 4. 术语与支持声明

| 术语 | 用户可以相信什么 | 不等于什么 |
| --- | --- | --- |
| Interchange import | 把外部文件转换成隔离候选，并在明确接受后创建或修改 Movix Project | 普通媒体 Import、原生 Open、自动迁移或直接编辑外部文件 |
| Interchange export | 把冻结的 Movix Project/Sequence 受支持语义转换成外部工程文件 | 成片 Export、SRT sidecar、`.movix` Save 或云发布 |
| 转换预览 | 尚未进入 Project 的结构与差异候选 | Program Preview、Project truth、Save 内容或 recovery |
| 支持矩阵 | 对格式、版本/方言、宿主、方向和语义类别的可验证声明 | 扩展名列表、解析器能力列表或营销兼容清单 |
| 保留 | 输入语义在输出中仍可由目标宿主按声明解释 | 字节、字段顺序或私有 metadata 必然相同 |
| 转换 | 通过明确规则得到语义等价或公开说明的规范化结果 | 无损或原 ID 必然不变 |
| 降级 | 用户明确接受后，以范围更窄且可解释的结果替代 | 静默 fallback、未知内容或完整兼容 |
| 丢失 | 已知输入内容不进入结果，且影响与范围明确报告 | 未知、未检查或“可能保留” |
| 阻塞 | 继续会破坏精确性、可靠性、安全或用户授权，因此不提交/不发布 | 一般警告或可忽略差异 |
| 未知 | 无法证明语义、版本或目标行为 | 已保留、已丢失或可安全降级 |
| round-trip | 按公布矩阵往返后，受支持子集满足语义等价 | 字节级相同、完整宿主工程无损或所有 metadata 不变 |
| 扩展 | 通过未来受控扩展面提供明确能力的安装单元 | 任意代码执行、通用插件 SDK 或隐藏 Project owner |
| 持久扩展声明 | Project 对扩展身份、兼容要求和已定义持久语义的依赖 | 扩展安装状态、缓存、runtime 对象或授权本身 |
| 临时 bypass | 只在会话观察中跳过明确能力进行比较 | Project 修改、永久禁用或 Export 授权 |
| 持久 bypass | 用户明确提交并保存的节目意图变化 | runtime 自动 fallback 或扩展禁用状态 |

## 5. 不得破坏的不变量

1. 原生 `.movix` 与 Core Project 继续是工程真相；外部交换文件、转换报告、扩展状态和缓存都不是第二份 Project truth。
2. 外部格式转换由未来独立互操作边界承担；`movix.core` 不直接依赖 OTIO、FCPXML、AAF、EDL 或具体第三方库。
3. 交换文件不能绕过正式 Project 语义；Movix 尚未交付的专业能力不能只靠 opaque metadata 宣称支持。
4. 支持范围按真实可验证语义声明；成功解析、某库能读取、扩展名匹配或某宿主能打开都不等于无损兼容。
5. 精确 `Time`、`FrameRate`、`TimeRange`、媒体来源、Stream binding、revision 和 Sequence 边界不得被静默猜测、舍入或近似。
6. 用户确认接受的导入结果若修改 Project，必须进入同一统一历史、dirty、Save、stale 和失败原子性边界；未确认转换预览不得修改 Project。
7. 交换导出不修改 Project、history 或 dirty；报告和任务状态不得进入 Project 或 recovery 内容。
8. 格式转换逐类说明保留、转换、降级、丢失、阻塞和未知；未知不能冒充已保留。
9. 外部文件与扩展均是不可信输入；损坏、版本不支持或恶意内容不得破坏现有 Project、原媒体、其他标签或用户输出。
10. 扩展不能成为未声明工程真相，不能在 UI、缓存或私有文件中隐藏 Movix 尚未定义的持久专业语义。
11. 缺失、禁用或不兼容扩展不得被静默删除或永久 bypass；Remove、Replace 或持久 bypass 必须是明确、可审计、可撤销的 Project mutation。
12. Program Preview 与 Export 对已交付内容、降级和阻塞政策保持一致；不允许 Preview 看似正常而 Export 静默换结果。
13. 扩展不得默认获得所有工程、媒体、路径、凭据或网络权限；一种授权不得自动扩张为另一种。
14. 多标签中的转换任务、错误、扩展状态和迟到结果严格归属原标签，不得投影到其他工程。
15. 操作在键盘、焦点、非颜色表达和辅助技术方面继承 Commands 基线。
16. 当前实现、现有依赖或某个第三方库的功能不得被提升为产品上限。
17. 首个 P2 增量不预建万能转换器、通用插件宿主或完整 SDK 生态。

## 6. Interchange / Extensibility 详细产品要求候选

本节不是当前验收矩阵，也不表示任一 `IEX-DEC-CAND-*` 已被选择。每项均标注“适用前提”：

- **共同底线**：约束当前规划表述以及未来任何 Interchange / Extensibility 方案；它本身不授权交付功能。
- **任一未来Interchange/Extensibility方案**：只有正式 P2 规划选择相应能力后才生效。
- **指定候选**：只有正式 P2 规划选择所列 `IEX-DEC-CAND-*` 方案后才生效；若还标注“另行决定”，仅 `OPEN-041` 不足以授权。

### 6.1 真相、身份与能力声明

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-001` | 每个 Interchange import/export 任务归属准确标签、Project 会话、Sequence 和一次冻结请求；相同文件名、路径或实体 ID 不足以替代归属。 | 共同底线 |
| `IEX-REQ-002` | 外部交换文件、解析观察、转换预览、差异报告、任务状态和输出文件必须与 Project 持久内容清楚区分。 | 共同底线 |
| `IEX-REQ-003` | 支持矩阵至少以格式、声明版本/方言、方向、测试宿主及受支持语义类别分栏，不提供一个无方向“Compatible”标记。 | 共同底线 |
| `IEX-REQ-004` | 每个格式的 import、export 和 round-trip 分别声明；未测试方向显示未承诺，不从反向能力推断。 | 共同底线 |
| `IEX-REQ-005` | 文件识别优先使用可验证内容与版本信息；扩展名只作选择提示，错误扩展名不得让未知内容进入转换。 | 共同底线 |
| `IEX-REQ-006` | 格式、版本、方言或宿主行为无法证明时显示 unknown/unsupported 并阻塞，不选择“最接近”版本继续。 | 共同底线 |
| `IEX-REQ-007` | 当前实现、依赖库或扩展提供的读写列表只可作为 capability observation，不自动形成产品支持声明。 | 共同底线 |
| `IEX-REQ-008` | 外部 ID、Movix ID 与 round-trip ID 政策必须区分；新建 Movix identity 不得被宣传为外部 ID 稳定。 | 共同底线 |
| `IEX-REQ-009` | 转换候选只包含 Movix 已定义的合法持久语义；未交付能力不得藏入 metadata 后显示为 Movix 可编辑内容。 | 共同底线 |
| `IEX-REQ-010` | 转换报告可以保存外部事实与损失证据，但报告不是恢复未知语义的隐藏 Project 副本。 | 共同底线 |
| `IEX-REQ-011` | 原交换文件默认只读；导入、Retry、取消、失败和接受均不修改、移动、重命名或删除它。 | 共同底线 |
| `IEX-REQ-012` | 外部文件和扩展输入在任何阶段失败时，当前 Project、其他标签、原媒体和既有用户输出保持可解释且不被破坏。 | 共同底线 |
| `IEX-REQ-013` | 一个格式即使语法规范，也必须按实际版本/方言与宿主组合验收；同名格式不表示所有版本和宿主完全兼容。 | 共同底线 |
| `IEX-REQ-014` | “已安全”“已兼容”“无损”只有在对应威胁范围、宿主矩阵和语义矩阵有证据时才可显示；无证据时使用受限、未测试或未知。 | 共同底线 |

### 6.2 外部工程导入

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-015` | 当前 P0/P1 无 Interchange 入口；首次 P2 真实交付后才可在 Welcome 与 Editor 提供清楚命名的交换导入入口。 | 共同底线 |
| `IEX-REQ-016` | Welcome 与 Editor 入口复用同一文件识别、预检、候选、确认、失败和目标 publication 语义；入口不同不扩大能力。 | 任一未来Interchange import方案 |
| `IEX-REQ-017` | 选择文件后立即建立可观察任务归属，但在识别和预检完成前不创建空 Project 标签。 | 任一未来Interchange import方案 |
| `IEX-REQ-018` | 导入预检至少显示实际格式、版本/方言、文件完整性、可选 Sequence、轨道/Clip/marker/transition 摘要、媒体引用、精确时间状态与兼容性分类。 | 任一未来Interchange import方案 |
| `IEX-REQ-019` | 多 Sequence 文件必须列出可稳定识别的 Sequence；不得按第一个、名称、最近修改时间或底层顺序自动选择。 | 任一未来Interchange import方案 |
| `IEX-REQ-020` | 用户选择的 Sequence 与其完整依赖集合形成一个候选；未选 Sequence 不进入该次结果，也不被偷偷合并。 | `IEX-DEC-CAND-002-A`或`B` |
| `IEX-REQ-021` | 转换预览与普通 Program Preview 分开标识；它可以显示结构摘要和受限候选画面，但不得冒充当前 Project 节目。 | `IEX-DEC-CAND-003-B` |
| `IEX-REQ-022` | 预览逐类列出保留、转换、降级、丢失、阻塞、未知的对象数、范围、原因和对节目/可编辑性的影响。 | `IEX-DEC-CAND-003-B` |
| `IEX-REQ-023` | 用户必须先解决阻塞项；可降级项只有逐类确认后才可进入候选，未知项不能通过通用“继续”按钮接受。 | `IEX-DEC-CAND-003-B`且`IEX-DEC-CAND-005-B` |
| `IEX-REQ-024` | 取消选择、识别、预检或候选 review 不创建 Project、history、dirty、Save 目标或 recovery 候选。 | 任一未来Interchange import方案；review部分仅适用于`IEX-DEC-CAND-003-B` |
| `IEX-REQ-025` | 选择新 Project 作为导入落点时，用户明确选择规范 `.movix` 目标并单独确认覆盖，完整 publication 成功后才创建 clean 新标签。 | `IEX-DEC-CAND-003-A`或`B` |
| `IEX-REQ-026` | 新 Project 创建失败时既有标签集合、当前标签、原交换文件和既有/目标文件保持不变，不留下半标签或“已导入”通知。 | `IEX-DEC-CAND-003-A`或`B` |
| `IEX-REQ-027` | 导入当前 Project/Sequence时，接受动作必须绑定 fresh 标签、Project/Sequence revision 与候选，并作为一个统一历史事务原子提交、造成 dirty。 | `IEX-DEC-CAND-003-C` |
| `IEX-REQ-028` | 导入当前 Project 的取消、失败或 stale 必须保持 Project、history cursor/branch、dirty、selection、playhead 和任务前状态；不得 partial commit。 | `IEX-DEC-CAND-003-C` |
| `IEX-REQ-029` | 重复导入同一外部文件不会按路径静默复用 Project；产品显示原任务/报告、目标 `.movix` 冲突和“重新转换”将创建的独立结果。 | `IEX-DEC-CAND-003-A`或`B`；当前Project重复导入需随`C`另行定义 |
| `IEX-REQ-030` | 若用户选择的目标 `.movix` 已在另一标签打开，拒绝 publication 并提供聚焦该标签，不合并历史或覆盖打开工程。 | `IEX-DEC-CAND-003-A`或`B` |
| `IEX-REQ-031` | offline 媒体不必阻止结构候选形成，但其引用、影响 Clip、可重链接信息和后续 Program/Export 阻塞必须清楚显示。 | 任一未来Interchange import方案且包含媒体引用 |
| `IEX-REQ-032` | 外部 Stream 不明确、时间基准不可靠、source range 不可证明或 media revision 冲突时阻塞相应内容，不选择第一流、唯一流或相似路径。 | 共同底线 |
| `IEX-REQ-033` | 导入成功后的Asset/Stream/URI/revision状态继续服从Media baseline；Interchange不代替正式Import、Relink、Replace或Stream重选，也不存在Accept Current Media兼容动作。 | 任一未来Interchange import方案且包含媒体引用 |
| `IEX-REQ-034` | 标签切换不把 review、确认或结果提交给新标签；原标签关闭后迟到结果不得创建标签或修改其他工程。 | 任一未来Interchange import方案 |

### 6.3 交换工程导出

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-035` | 交换导出入口与本地成片 Export、SRT sidecar 和 `.movix` Save 清楚分开，名称、目标扩展、预检和报告不得混淆。 | 共同底线 |
| `IEX-REQ-036` | 选择单 Sequence 交换范围时，只导出用户明确选择的 Sequence；不按底层容器、名称、最近访问或“main”猜测其他 Sequence。 | `IEX-DEC-CAND-002-A` |
| `IEX-REQ-037` | 提交前显示标签、Sequence、冻结版本、dirty 提示、格式/版本/方向、媒体政策、目标和完整兼容性摘要。 | 任一未来Interchange export方案 |
| `IEX-REQ-038` | 用户可以交换导出当前内存 dirty Project；任务说明冻结未保存版本，但不自动 Save、不清 dirty。 | 任一未来Interchange export方案 |
| `IEX-REQ-039` | 冻结至少覆盖 Project/Sequence 版本、精确时间、Asset/Stream/URI/revision、已交付节目语义、目标格式/版本和输出集合。 | 任一未来Interchange export方案 |
| `IEX-REQ-040` | 交换导出启动后，编辑、Undo/Redo、Save/Save As、扩展状态变化或标签切换不改变该冻结任务。 | 任一未来Interchange export方案 |
| `IEX-REQ-041` | preflight 逐类显示目标格式能保留、转换、降级、丢失、阻塞或无法判断的内容；仅成功序列化不算通过。 | 任一未来Interchange export方案 |
| `IEX-REQ-042` | 启用且影响节目结果、但目标格式或当前写出能力无法表达的内容默认阻塞；只有用户明确选择受控“编辑决策降级”时才可按已公布政策丢失。 | `IEX-DEC-CAND-005-A`或`B`；允许降级部分仅适用于`B` |
| `IEX-REQ-043` | 目标选择与覆盖授权是两个决定；拒绝或取消不创建任务、不改变目标或 Project。 | 任一未来Interchange export方案 |
| `IEX-REQ-044` | 覆盖授权绑定准确目标和观察；确认后目标被外部创建、替换或修改时授权 stale，发布必须拒绝并重新确认。 | 任一未来Interchange export方案 |
| `IEX-REQ-045` | 每个交换文件只有在完整写入、验证并安全发布后才能显示 published/succeeded；临时或仅可解析文件不是成功。 | 任一未来Interchange export方案 |
| `IEX-REQ-046` | 多文件输出逐文件原子；混合 published/failed/cancelled/not attempted 时任务显示 partially succeeded，不回滚其他已完整发布项，也不冒充完整成功。 | 选择包含多文件输出的未来Interchange方案 |
| `IEX-REQ-047` | 取消是协作式；cancelling 与 cancelled terminal 分开，终态前不允许冲突发布或显示已取消完成。 | 任一未来Interchange export方案 |
| `IEX-REQ-048` | 失败或取消不覆盖既有目标，不留下可被普通 Open/Import 误认成正式结果的文件；残留无法清理时报告准确风险。 | 任一未来Interchange export方案 |
| `IEX-REQ-049` | 交换导出从不修改 Project、history、dirty、Save baseline、媒体 baseline 或 extension declaration。 | 共同底线 |
| `IEX-REQ-050` | 交换报告和任务状态不进入 Project JSON、recovery Project 内容或统一历史；显式保存报告是独立文件动作。 | 共同底线；显式保存部分仅适用于`IEX-DEC-CAND-012-B` |
| `IEX-REQ-051` | Retry 原冻结任务与“按当前工程重新执行”分开：前者保持原版本/目标/设置，后者重新冻结当前 fresh Project并建立新任务。 | 选择提供Retry的未来Interchange export方案 |
| `IEX-REQ-052` | 旧冻结请求仍完整有效时可在后续评审“以此版本导出到新目标”；若提供，它必须是完整 preflight 的新任务，不冒充 Retry。 | 未来若另行选择旧冻结版本新目标能力 |
| `IEX-REQ-053` | 媒体或扩展依赖在任务期间变化且无法证明仍等价时，任务 failed/stale，不读取当前 Project 新值修补旧请求。 | 任一未来Interchange export方案 |
| `IEX-REQ-054` | 成功只声明实际发布的格式、版本、方向、宿主矩阵和语义子集；报告不得把“目标应用能打开”升级为无损往返。 | 共同底线 |

### 6.4 round-trip、unsupported 与损失政策

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-055` | round-trip 声明绑定准确起点格式/版本、Movix 版本、目标格式/版本、测试宿主和支持子集。 | `IEX-DEC-CAND-004-B`或经另行解锁的`C` |
| `IEX-REQ-056` | round-trip 验收至少比较 Sequence identity政策、edit rate、节目范围、轨道类型/顺序、gap、Clip placement/source range、媒体引用和已纳入的 marker/transition。 | `IEX-DEC-CAND-004-B`或经另行解锁的`C` |
| `IEX-REQ-057` | 语义等价允许已声明的规范化排序或新 ID，但必须证明用户可见节目和可编辑关系等价并报告差异。 | `IEX-DEC-CAND-004-B`或经另行解锁的`C` |
| `IEX-REQ-058` | 字节不同、XML/JSON元素排序不同或新建外部 ID 不自动构成失败；未声明的 ID 变化也不得被隐藏。 | `IEX-DEC-CAND-004-B`或经另行解锁的`C` |
| `IEX-REQ-059` | 单向 import/export 能力不得宣传为 round-trip；只测试 Movix 自身重新读取也不能替代目标宿主验收。 | 共同底线 |
| `IEX-REQ-060` | unsupported 分类至少区分 blocker、user-confirmable degradation、known ignored、unknown 和 warning。 | 共同底线 |
| `IEX-REQ-061` | blocker 包括无法可靠解释精确时间、Sequence 边界、Stream、节目改变语义或安全边界的内容；阻塞项不能被总确认绕过。 | `IEX-DEC-CAND-005-A`或`B` |
| `IEX-REQ-062` | 可降级项必须具有预先定义、可验证的替代结果，并显示影响范围；用户逐类确认后才能继续。 | `IEX-DEC-CAND-005-B` |
| `IEX-REQ-063` | known ignored 只适用于不改变已声明节目/可编辑承诺的内容，仍须列入报告；不能用“metadata”统称并静默丢弃。 | `IEX-DEC-CAND-005-B` |
| `IEX-REQ-064` | unknown 表示无法证明含义或处理结果，默认阻塞；不能降格成 warning 或冒充已保留。 | `IEX-DEC-CAND-005-A`或`B`；`C`需先重开可靠性边界 |
| `IEX-REQ-065` | 转换 warning 说明已完成但存在非承诺差异；warning 不得掩盖已知 loss、blocker 或 partial result。 | 共同底线 |
| `IEX-REQ-066` | Effects、Audio、Color、Titles/Captions、nested Sequence、multicam 等按各自真实交付和目标格式能力分类，不以 opaque preservation 宣称 Movix 支持。 | 共同底线 |
| `IEX-REQ-067` | enabled missing/unsupported extension 或 effect 影响节目时，交换导出默认阻塞；临时 Preview bypass 不构成损失授权。 | 共同底线；任何放宽需重开相关专业领域可靠性决定 |
| `IEX-REQ-068` | 若用户明确选择“只交换编辑决策”的受控降级模式，摘要必须列出将不随交换文件传递的节目语义，并持续避免“无损”措辞。 | `IEX-DEC-CAND-005-B`且正式范围包含该降级模式 |
| `IEX-REQ-069` | 损失报告能从对象类型、数量、Sequence范围和恢复建议定位，不只给总 warning 数。 | 选择包含loss/degradation报告的未来方案 |
| `IEX-REQ-070` | 同一输入重复转换在相同支持矩阵和用户选择下产生语义一致分类；版本或能力变化必须可追踪。 | 共同底线 |
| `IEX-REQ-071` | support matrix、损失分类和 round-trip fixture 必须来自真实宿主与可再现工程；营销样例或单个成功文件不能成为全格式结论。 | 共同底线 |

### 6.5 媒体引用与可移植性

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-072` | 选择仅引用或引用加Relink清单时，只转换媒体引用，不复制、移动、删除、上传或嵌入原媒体。 | `IEX-DEC-CAND-006-A`或`B` |
| `IEX-REQ-073` | 媒体引用摘要至少显示 Asset/Stream identity、原 URI 表达、目标引用表达、是否可解析、offline/unverified/changed/binding 状态和可移植性限制。 | 任一包含媒体引用的未来Interchange方案 |
| `IEX-REQ-074` | relative URI 仍只按明确工程/交换包基准解释，不按进程 current working directory、目标应用最近目录或当前窗口猜测。 | 共同底线 |
| `IEX-REQ-075` | Stream global identity、kind、可选 format ID 与 source range 无法稳定映射时阻塞相应 Clip，不按第一流、唯一流或文件扩展名 fallback。 | 共同底线 |
| `IEX-REQ-076` | 交换预览与报告中的 `match` 只按已声明 revision 比较语义成立，不宣称密码学内容相同。 | 共同底线 |
| `IEX-REQ-077` | 选择Relink清单时，清单列出外部引用、Movix Asset/Stream、预期 revision、状态和用户后续动作；清单不是 Project truth。 | `IEX-DEC-CAND-006-B` |
| `IEX-REQ-078` | offline 媒体可以保留可证明的编辑结构和引用，但不能伪造已验证画面/声音；后续 Program/Export 仍服从 Media 阻塞。 | 任一包含媒体引用的未来Interchange方案 |
| `IEX-REQ-079` | 工程目录移动、Save As、交换目标变化或路径别名不应静默改指另一物理媒体；不确定时显示 unresolved/unknown。 | 共同底线 |
| `IEX-REQ-080` | Copy/Collect/Package Media 需另行决定冲突、空间、许可、源保护、取消、partial 和原子发布；本稿不授权。 | `IEX-DEC-CAND-006-C`且另行批准媒体收集产品决定 |
| `IEX-REQ-081` | 未来媒体收集也不得删除或改写原媒体，不因“打包”授权云传输或跨工程共享 identity。 | `IEX-DEC-CAND-006-C`且另行批准媒体收集产品决定 |
| `IEX-REQ-082` | 交换任务、manifest 和路径详情遵守 Diagnostics 路径最小化；用户主动展开完整路径不授权复制到报告或网络。 | 共同底线；manifest部分仅适用于`IEX-DEC-CAND-006-B`或经另行批准的`C` |

### 6.6 扩展能力、安装、信任与权限

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-083` | 首次 P2 Extensibility 增量与首次 Interchange 增量是否同批必须显式决定；不能因格式转换存在就默认建设通用插件宿主。 | 共同底线 |
| `IEX-REQ-084` | 选择仅开放Interchange format adapter时，该扩展面应在固定格式闭环之后单独验收；Effect、Panel、command、AI/provider 与通用 SDK 不随之获得授权。 | `IEX-DEC-CAND-007-A` |
| `IEX-REQ-085` | 每个扩展声明用户可理解的能力、格式/版本/方向、是否读取 Project/媒体、写哪些用户选择目标、是否请求网络及其用途。 | 任一未来Extensibility方案 |
| `IEX-REQ-086` | 扩展只能使用已批准能力面；安装成功不授权隐藏 Project 字段、任意 UI、任意命令或未声明网络行为。 | 共同底线 |
| `IEX-REQ-087` | 安装前显示稳定扩展 identity、名称、来源/发布者、版本、Movix兼容范围、能力、权限请求、网络用途和已知工程依赖影响。 | 任一未来Extensibility方案 |
| `IEX-REQ-088` | 来源无法识别、包损坏、版本不支持或能力声明无效时阻止安装；不能以扩展名或目录位置认定可信。 | 任一未来Extensibility方案 |
| `IEX-REQ-089` | 安装、启用、禁用、更新和移除是不同产品状态与动作；一个动作的确认不自动授权另一个。 | 共同底线 |
| `IEX-REQ-090` | 安装只使扩展可供审阅，不等于在所有工程自动启用、获得权限或迁移任何 Project。 | 共同底线；与`IEX-DEC-CAND-008-C`冲突，选择`C`前需重开显式授权边界 |
| `IEX-REQ-091` | 启用前显示它将提供的能力、当前权限和受影响打开工程；启用本身是应用/扩展状态，不静默修改 Project。 | `IEX-DEC-CAND-008-A`或`B` |
| `IEX-REQ-092` | 禁用扩展不删除 Project declaration、不形成持久 bypass、不自动改写任何节目结果；依赖工程进入明确 unavailable 状态。 | 共同底线 |
| `IEX-REQ-093` | 移除扩展前显示当前已知依赖工程和后果；移除安装单元不修改这些 Project，不扫描未授权目录寻找工程。 | 任一未来Extensibility方案 |
| `IEX-REQ-094` | 更新前显示旧/新版本、兼容范围、能力与权限变化、需要的 Project migration 和回退限制；无变化也不得隐藏版本切换。 | `IEX-DEC-CAND-008-A`或`B`且未来提供更新 |
| `IEX-REQ-095` | 新增文件、Project、媒体、网络或凭据权限需要新确认；更新不能沿用旧授权扩大范围。 | 共同底线；与`IEX-DEC-CAND-008-C`冲突，选择`C`前需重开最小权限边界 |
| `IEX-REQ-096` | 默认本地不等于默认全文件访问；扩展只访问用户选择或当前动作明确授权的 Project、媒体和目标。 | 共同底线 |
| `IEX-REQ-097` | 网络默认无授权；扩展请求网络时显示用途、数据类别、目标范围和是否含路径/媒体/Project，用户拒绝后不得偷偷离线降级成另一语义。 | 共同底线；任何自动网络方案需重开隐私与网络授权决定 |
| `IEX-REQ-098` | 凭据按明确服务与用途授权；扩展不得列举、导出或复用其他凭据，普通报告/日志不得包含秘密。 | 共同底线 |
| `IEX-REQ-099` | 读取 Project 快照、读取媒体字节、写 Project mutation、写用户文件、访问网络和使用凭据是独立权限类别；一种不得蕴含另一种。 | 共同底线 |
| `IEX-REQ-100` | 权限拒绝、撤销或过期显示准确受影响能力；不把它伪装成文件损坏、格式不支持或运行成功。 | 任一未来Extensibility方案 |
| `IEX-REQ-101` | 扩展来源/信任产品面不预选签名、证书、商店、沙箱或进程技术；“受信任”只在未来已定义证据范围内使用。 | 共同底线 |
| `IEX-REQ-102` | 扩展管理、权限和网络说明必须键盘可达、非颜色可辨并可由关键辅助技术读取；危险确认不使用危险默认焦点。 | 任一未来Extensibility方案 |

### 6.7 版本、工程依赖、缺失与运行失败

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-103` | Project 若依赖扩展，必须持久声明稳定扩展 identity、所需能力和兼容要求；具体字段/schema留给后续 Contract。 | 选择会形成Project依赖的未来Extensibility方案 |
| `IEX-REQ-104` | 扩展安装状态、授权、runtime对象、cache和错误观察不进入 Project declaration，也不能替代它。 | 共同底线 |
| `IEX-REQ-105` | 打开工程时分别显示 required identity/范围、当前实际版本、missing/disabled/incompatible/permission denied/failed 状态和受影响对象。 | 选择会形成Project依赖的未来Extensibility方案 |
| `IEX-REQ-106` | 旧 Movix 打开新扩展声明时不猜最相近能力；若能安全保留则进入受限模式，不能安全保留则阻止 Save/Save As。 | 选择会形成Project依赖的未来Extensibility方案 |
| `IEX-REQ-107` | 更新后的扩展声明与旧 Project兼容时可以重新验证；不能仅凭主版本号、扩展名称或安装成功宣称兼容。 | `IEX-DEC-CAND-009-A`或`B` |
| `IEX-REQ-108` | 选择审阅式迁移时，提交前展示对象、版本、语义变化、损失、回退和历史影响。 | `IEX-DEC-CAND-009-B` |
| `IEX-REQ-109` | Project migration 完整成功后是一个明确、原子、可撤销的统一历史事务并造成 dirty；安装/更新扩展本身不是该事务。 | `IEX-DEC-CAND-009-B`；自动迁移方案需先重开统一历史边界 |
| `IEX-REQ-110` | migration 取消、失败或 stale 时 Project、declaration、history、dirty和Preview/Export保持前态；不得留下半迁移。 | `IEX-DEC-CAND-009-B`；任何迁移方案的共同失败底线 |
| `IEX-REQ-111` | 降级到旧扩展或旧 Movix时明确显示哪些声明可保留、哪些阻塞；不能静默重写成旧近似参数。 | `IEX-DEC-CAND-009-A`或`B` |
| `IEX-REQ-112` | missing、disabled、incompatible、permission denied 和 runtime failed 是不同状态，具有不同 Enable/Install/Update/Grant/Retry 动作。 | 任一未来Extensibility方案 |
| `IEX-REQ-113` | 缺失或禁用扩展不删除、reset、disable或永久 bypass 持久声明；工程仍能查看其身份、范围和依赖。 | 共同底线 |
| `IEX-REQ-114` | 与缺失扩展无关且能证明不会破坏其声明的工程区域可以继续查看/编辑；是否允许 Save 取决于声明能否安全完整保留。 | `IEX-DEC-CAND-010-B` |
| `IEX-REQ-115` | 已启用且影响节目结果的扩展 unavailable/failed 时，可靠 Program Preview 与新 Export 一致阻塞；受影响范围可定位。 | `IEX-DEC-CAND-010-A`或`B`；对象级范围适用于`B` |
| `IEX-REQ-116` | 只有扩展能力预先定义了可验证降级，并由用户明确选择时，Program Preview 与 Export 才可对同一 Project 一致降级；报告持续标识。 | `IEX-DEC-CAND-010-B` |
| `IEX-REQ-117` | Retry 只重新执行当前 fresh runtime/capability观察，不修改 Project、history或dirty，也不清除持久声明。 | 选择提供Retry的未来Extensibility方案；`IEX-DEC-CAND-010-B`包含此动作 |
| `IEX-REQ-118` | 临时 Preview bypass 只影响当前会话观察，持续显示旁路对象；它不修改 Project、history、dirty或Export。 | `IEX-DEC-CAND-010-B`且正式范围提供临时bypass |
| `IEX-REQ-119` | 持久 bypass 是明确 Project mutation；提交前显示范围和结果，成功进入统一历史并dirty，Undo恢复原声明。 | `IEX-DEC-CAND-010-B`且正式范围提供持久bypass |
| `IEX-REQ-120` | Remove 删除明确声明及其已定义持久数据，Replace 只在兼容映射可证明时替换；两者都需影响摘要、原子提交、统一历史与Undo，失败/取消/stale全部不变。 | `IEX-DEC-CAND-010-B`且正式范围提供Remove/Replace |

### 6.8 任务生命周期、报告、诊断和隐私

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-121` | 交换任务至少可观察 draft/review、preflight、running、cancelling、succeeded、partially succeeded、failed、cancelled 和 stale/invalid；状态互不冒充。 | 任一未来Interchange任务方案；不适用阶段可不出现但不得冒充其他状态 |
| `IEX-REQ-122` | 选择全应用单active conversion时，同时最多运行一个conversion；等待/多任务队列和跨重启续作不因 Performance存在任务中心而自动获得授权。 | `IEX-DEC-CAND-011-B` |
| `IEX-REQ-123` | preflight 未通过不启动转换；通过只表示当时可开始，运行期外部文件、目标、媒体、权限或扩展变化仍可能使任务失败/stale。 | 共同底线 |
| `IEX-REQ-124` | running期间窗口、标签切换、当前工程编辑、Save和取消保持响应；资源压力不得降低时间、媒体、节目或输出正确性。 | 共同底线；与`IEX-DEC-CAND-011-A`冲突，选择`A`前需重开Performance边界 |
| `IEX-REQ-125` | Cancel 请求已接受与真实 cancelled terminal分开；底层不可立即停止时可撤销结果接受权并拒绝迟到结果，不谎称执行已停止。 | 选择提供运行期取消的未来任务方案 |
| `IEX-REQ-126` | 每个阶段与结果携带足够标签、session、Project/Sequence、源文件、目标、revision和请求证据；不匹配的迟到结果丢弃。 | 共同底线 |
| `IEX-REQ-127` | 关闭仅含未提交 import review 的标签可明确放弃候选；可能写 Project 或发布目标的阶段须等待真实terminal、协作取消或返回编辑。 | `IEX-DEC-CAND-003-B`或`IEX-DEC-CAND-011-B/C`；`C`还需另行批准持久任务 |
| `IEX-REQ-128` | Close/Exit 汇总显示交换任务、目标、状态、所属标签和可用动作；窗口真实 terminal 前不提前消失或释放仍可能提交/发布的输入。 | `IEX-DEC-CAND-011-B`或经另行批准的`C` |
| `IEX-REQ-129` | Retry同一冻结请求与按当前工程/源文件重新执行分开；后者建立新任务并重新 preflight，不混合旧新版本。 | 选择提供Retry的未来Interchange方案 |
| `IEX-REQ-130` | 转换报告至少包含源/目标格式与版本、方向、测试/能力身份、源文件与Project别名、Sequence、冻结版本、时间与媒体摘要、分类统计和终态。 | 选择提供逐项转换报告的方案；`IEX-DEC-CAND-012-B` |
| `IEX-REQ-131` | 报告逐项列出 preserve/convert/degrade/loss/block/unknown/warning，包含对象、范围、原因、用户选择与可行恢复；不能只给总数。 | `IEX-DEC-CAND-012-B` |
| `IEX-REQ-132` | import报告说明 Project是否创建/修改、目标 `.movix`、history/dirty结果；export报告说明每个目标published/failed/cancelled/not attempted和覆盖/验证结果。 | `IEX-DEC-CAND-012-B`；具体字段随已选择落点/输出方案生效 |
| `IEX-REQ-133` | report说明 round-trip承诺级别、ID/排序规范化、媒体引用状态和未测试宿主；不能把目标可打开写成无损。 | `IEX-DEC-CAND-012-B`且选择`IEX-DEC-CAND-004-B`或经另行解锁的`C` |
| `IEX-REQ-134` | 运行失败报告保留阶段、影响范围、Project/目标是否变化、清理残留和真实恢复动作；失败报告不能声称有效结果。 | `IEX-DEC-CAND-012-B` |
| `IEX-REQ-135` | 选择脱敏摘要加显式完整报告时，应用内可保留有界近期终态摘要，完整报告只由用户显式保存；不改变 `OPEN-079` 的20项/30天边界或Delivery摘要owner。 | `IEX-DEC-CAND-012-B` |
| `IEX-REQ-136` | 显式保存报告使用独立目标选择和覆盖确认，逐文件原子；保存失败不改变转换任务终态或Project。 | `IEX-DEC-CAND-012-B` |
| `IEX-REQ-137` | 默认摘要、普通日志和 Copy Diagnostic Summary 使用稳定别名与路径最小化；完整父路径只在用户主动本地Details中显示。 | 共同底线 |
| `IEX-REQ-138` | 报告和Diagnostics默认不包含媒体字节、完整Project、未接受候选、凭据、token、可识别秘密或扩展未过滤原始响应。 | 共同底线 |
| `IEX-REQ-139` | provider/扩展/OS错误先映射为稳定类别并安全过滤；原始受限错误即使在本地Details中也必须剔除秘密。 | 共同底线 |
| `IEX-REQ-140` | 用户查看完整路径或本地Details不授权复制到报告、发送、网络、AI请求或扩展；每种数据用途分别授权。 | 共同底线 |
| `IEX-REQ-141` | Diagnostics只链接交换/扩展的稳定错误与有界任务摘要；不建立诊断包、自动上传、遥测或自动崩溃发送。 | 共同底线；与`IEX-DEC-CAND-012-C`冲突，选择`C`前需重开Diagnostics与隐私决定 |
| `IEX-REQ-142` | 路径、工程名、媒体名、扩展名、网络目标和凭据类别在报告预览中可逐类检查；用户可以取消保存或分享。 | `IEX-DEC-CAND-012-B` |
| `IEX-REQ-143` | 断网时无网络授权的本地交换、扩展管理、报告保存和Diagnostics保持可用；不发生静默网络fallback。 | 共同底线 |

### 6.9 键盘、焦点、非颜色表达与分层声明

| ID | 产品要求候选 | 适用前提 |
| --- | --- | --- |
| `IEX-REQ-144` | 文件选择、Sequence选择、兼容摘要、损失确认、目标/覆盖、任务状态、报告和恢复动作可只用键盘完成。 | 任一未来Interchange/Extensibility方案；仅验收实际选择的控件与动作 |
| `IEX-REQ-145` | review/差异树和权限列表作为复合区域提供可预测内部导航；Tab进入/退出主要组，不逐行穿越隐藏或disabled控件。 | 未来方案包含review/差异树或权限列表时 |
| `IEX-REQ-146` | modal绑定发起标签与一次事务；取消回发起对象，成功回结果区，失败回错误摘要或需修正项，stale结果不抢焦点。 | 未来方案包含modal事务时 |
| `IEX-REQ-147` | preserve/convert/degrade/loss/block/unknown、permission、missing/incompatible/failed、cancelling/terminal 均有文字、形状/图标或可访问状态，不只靠颜色。 | 任一未来Interchange/Extensibility方案；仅验收实际出现的状态 |
| `IEX-REQ-148` | Light/Dark、Windows High Contrast、100%–200% DPI、系统字体放大和最小窗口下，关键摘要、焦点和确认动作仍可定位。 | 任一未来Interchange/Extensibility方案 |
| `IEX-REQ-149` | NVDA关键路径至少读出文件/格式/版本、Sequence、分类统计、当前项影响、目标、覆盖、任务阶段、扩展identity/version/权限和错误动作；Narrator完成基础smoke。 | 任一未来Interchange/Extensibility方案；仅验收正式范围内字段 |
| `IEX-REQ-150` | 高频progress不连续抢读；关键阶段、阻塞、损失确认、权限决定和terminal按需通知，后台标签通知带工程名且不夺焦点。 | 未来方案包含后台任务或progress时 |
| `IEX-REQ-151` | 当前第一代 P0/P1 不显示 Interchange/Extension入口、disabled占位或“Coming Soon”；文档中的P2候选不能成为产品表面承诺。 | 共同底线 |
| `IEX-REQ-152` | 首次 P2 Interchange只有正式选择的支持矩阵、真实入口、损失政策、原子结果和适用验收场景全部通过后才能声称完成。 | 正式P2规划选择Interchange范围后 |
| `IEX-REQ-153` | 首次 P2 Extensibility只有正式选定扩展面、安装/权限/版本/缺失/失败/卸载闭环与真实安全验收全部通过后才能声称完成。 | 正式P2规划选择Extensibility范围后 |
| `IEX-REQ-154` | “首批”只表示未来首次真正交付的 P2 增量；不改变 `REL-007`、`REL-008` 的 P2 / LOCKED，也不新增 R0 Requirement。 | 共同底线 |

## 7. 待战略审核的 A/B/C 决策候选

以下 12 个候选保持独立，因为格式、对象范围、落点、保真、损失、媒体、扩展面、信任、版本、失败、任务和报告分别产生不同的用户风险。把它们合成一个“是否支持 Interchange / Plugin”的问题会隐藏取舍。`IEX-DEC-CAND-*` 仅是本稿内部候选，不是稳定决定 ID；本轮战略审核不选择这些候选，全部保留至正式进入 P2 规划时重新评审。

方案性质分为三类：普通候选可在正式 P2 规划时结合 `OPEN-041` 评审；**范围扩展候选**还需要受影响领域另行决定；**对照方案**与既有LOCKED可靠性、历史、隐私、Diagnostics或Core truth边界冲突，不能仅凭`OPEN-041`选择，除非战略总对话先明确重新打开相应稳定决定。

### 7.1 `IEX-DEC-CAND-001`：首批行业工程格式与方向

**A. 只做 OTIO 的受支持子集 import + export**

- 用户所见：入口只列 OTIO；preflight 分别标明可导入、可导出和可往返的子集。
- 真实工作：服务使用 OTIO 交换 editorial timeline 的工具链，完成 Movix 与其他已验证宿主之间的剪辑结构交接。
- 保留/损失/阻塞/不支持：只承诺一条 Sequence 的精确时间、轨道、Clip、gap、媒体引用等已验证子集；专业 Effect、混音、调色、复杂 Title、nested/multicam 等按矩阵降级或阻塞；FCPXML、AAF、EDL 首批不支持。
- 首次 P2 与验收影响：格式矩阵最小，能够把主要精力放在双向语义、损失报告和宿主实测，但不能直接覆盖 Final Cut Pro 原生交换入口。
- 安全/隐私/可移植性/兼容成本：输入面最小；仍需验证 OTIO schema/version、媒体 URI、宿主差异和恶意文件；OTIO 不内嵌媒体，工程可移植性仍依赖 Relink。
- 后续影响：可作为统一互操作基线扩展 adapter，但不能因 OTIO 抽象较广就把其对象模型当成 Movix Core 或所有宿主的共同真相。
- 例子：用户导入含 24 fps、V1/A1 和 gap 的 OTIO，确认后形成新 `.movix`；再导出 OTIO，报告确认这些字段语义往返而某个未支持 marker 属性被转换。

**B. OTIO 受支持子集双向 + FCPXML import-only**

- 用户所见：格式表明确显示 OTIO 为 import/export/受支持子集 round-trip，FCPXML 只有 import；导出列表不会出现 FCPXML。
- 真实工作：既提供开放管线的双向剪辑交接，也允许 Final Cut Pro 用户把已验证版本的项目/Sequence 带入 Movix继续编辑。
- 保留/损失/阻塞/不支持：OTIO 与 A 相同；FCPXML 只承诺已验证的单向映射，role、compound/multicam、generator、复杂 Effect/Color/Title 等逐类报告；AAF、EDL 首批不支持。
- 首次 P2 与验收影响：增加一个格式、版本方言与真实宿主 fixture 族；FCPXML 无 export/round-trip 验收，避免把只读入口宣传成双向兼容。
- 安全/隐私/可移植性/兼容成本：XML 结构、外部媒体路径和版本演进扩大不可信输入面；需要版本白名单、资源上限和路径最小化，不能只以 DTD valid 判定可导入。
- 后续影响：为 Final Cut Pro 工作流留下明确扩展路线，同时保持 OTIO adapter 与 FCPXML adapter 的产品边界；不迫使 Core 依赖任何格式。
- 例子：用户选择一个受支持版本的 `.fcpxml`，预览看到 primary storyline 被转换为有序轨道、一个 compound clip 阻塞；修正或取消后现有 Project 不变。

**C. OTIO、FCPXML、AAF、EDL 首批广泛多方向**

- 用户所见：四种格式均展示各自 import/export/round-trip 方向以及版本/方言矩阵，而不能只显示一个“Supported”徽章。
- 真实工作：覆盖开放管线、Final Cut Pro、音频后期/广播及传统简单剪辑清单等更多交接场景。
- 保留/损失/阻塞/不支持：四种格式的表达能力不同；AAF 的 essence/metadata层级、EDL 的单轨/事件限制、FCPXML 方言和 OTIO adapter 差异都需要独立分类，无法形成统一的“无损”承诺。
- 首次 P2 与验收影响：fixture、宿主、版本、方向、媒体、错误和 round-trip 矩阵呈乘法增长，首个最小闭环显著扩大。
- 安全/隐私/可移植性/兼容成本：输入解析、媒体引用、外部资源和输出验证面最大；更易产生用户误判以及无法穷举的宿主兼容成本。
- 后续影响：长期专业覆盖更快，但会把首个增量推向万能转换器，挤压真实语义与报告质量，不符合本稿范围原则。
- 例子：同一含多轨音频、调色和 Title 的 Sequence 导出 AAF 与 EDL 时，两者保留项完全不同；若只显示两个“成功”将直接误导用户。

### 7.2 `IEX-DEC-CAND-002`：首批交换对象范围

**A. 一次交换一条明确选择的 Sequence 及必要依赖**

- 用户所见：先选择一个当前或指定 Sequence，并看到随它带入/带出的 Asset/Stream 与内容摘要；“整个 Project”不可选。
- 真实工作：完成最常见的一条节目时间线交接，用户可清楚审阅范围。
- 保留/损失/阻塞/不支持：资产、轨道、Clip、gap、marker 等按当前矩阵处理；未被该 Sequence 引用的 bin/Sequence/Asset 不进入结果；Effect、audio、color、title/caption 逐类标记而非笼统继承。
- 首次 P2 与验收影响：冻结输入、目标、损失和 round-trip oracle 都有清晰边界；需要验证 Sequence 依赖闭包但不需要多 Sequence 原子发布。
- 安全/隐私/可移植性/兼容成本：暴露最少 Project/媒体信息，报告与路径脱敏范围可控；跨 Sequence 共享身份暂不承诺。
- 后续影响：以后可在相同支持矩阵上增加批量选择，不把 Project 容器语义错误映射给不具备同等容器的格式。
- 例子：含三个 Sequence 的 Project 只导出“Trailer”，未使用的采访素材和“Main Cut”不会出现在交换包或报告中。

**B. 一次交换多个选定 Sequence 及各自依赖**

- 用户所见：多选 Sequence，预检分别显示兼容摘要、共享媒体、输出结构与任一失败时的提交政策。
- 真实工作：批量交接多个版本或剧集片段，减少重复操作。
- 保留/损失/阻塞/不支持：每条 Sequence 独立分类；共享 Asset identity 与格式不支持多序列时的拆分属于显式转换；未选对象仍排除。
- 首次 P2 与验收影响：增加批量原子性、部分成功、命名冲突、共享依赖与多目标发布矩阵。
- 安全/隐私/可移植性/兼容成本：读取/报告的工程范围更大，文件数量和路径泄露面增加；目标格式容器差异提高兼容成本。
- 后续影响：适合后续 P2 批处理与团队交接，但需要先有稳定的单 Sequence 语义。
- 例子：用户选择“16:9”和“9:16”两个 Sequence；OTIO 需输出两个文件时，预检明确命名，并在其中一个发布失败时报告另一个是否已发布。

**C. 整个 Project**

- 用户所见：选择 Project 级交换，看到所有 Sequence、资产池、依赖、Project metadata 与格式无法承载的容器内容。
- 真实工作：尝试迁移完整工程，而不仅是时间线。
- 保留/损失/阻塞/不支持：只有目标格式真实拥有等价 Project/库语义时才可保留；未使用 Asset、workspace状态、history、cache、插件状态等不能因存在就塞入 opaque metadata 宣称兼容。
- 首次 P2 与验收影响：要求定义多 Sequence、资产池、共享身份、Project metadata 和整体失败/部分发布，远超最小交换闭环。
- 安全/隐私/可移植性/兼容成本：读取面与可识别数据最大，整库媒体引用和名称更易泄露；目标宿主差异造成高昂兼容成本。
- 后续影响：可作为长期迁移能力，但会过早固定外部容器与 Movix Project 的映射并诱发第二份 truth。
- 例子：一个 Project 有草稿、交付版和未使用素材；导出到只表达单 timeline 的格式时，不能把三个文件的生成称作“整个 Project 无损导出”。

### 7.3 `IEX-DEC-CAND-003`：导入落点与确认模型

**A. 预检后直接创建新 Project**

- 用户所见：选择文件、看到一次摘要并确认目标后开始创建；没有可逐项审阅的隔离转换结果。
- 真实工作：快速从外部工程建立一个新 `.movix`，适合支持面非常窄且确定的格式。
- 保留/损失/阻塞/不支持：预检能发现的项目先声明；运行期新发现损失必须阻止或回到确认，不能替用户接受；现有 Project/标签始终不变。
- 首次 P2 与验收影响：界面较小，但对预检完备性要求极高；需要保证失败、取消、stale 不留下半 Project。
- 安全/隐私/可移植性/兼容成本：未给用户审阅完整转换树，恶意或超大输入造成的意外范围更难在提交前识别。
- 后续影响：以后加入更复杂格式时可能必须重做确认模型。
- 例子：一个未知 effect 只有在深转换时发现；系统不能仍创建工程并静默删除它，而应停止并要求新的明确决定。

**B. 隔离转换预览，确认后创建新 Project**

- 用户所见：外部文件先产生只读 conversion review；用户逐类查看 Sequence、轨道、媒体、保留/损失/阻塞，确认后才选择 `.movix` 目标并创建新标签。
- 真实工作：安全评估外部工程能否满足编辑目的，再接受成独立 Movix工程；取消可无痕退出。
- 保留/损失/阻塞/不支持：所有候选映射在提交前分类；阻塞项未解决不能接受；用户确认的降级写入最终报告，未知项不冒充保留。
- 首次 P2 与验收影响：需要 preview/accept 两阶段、stale 复核和原子文件创建，但把当前 Project/history/dirty 隔离，验收边界最清楚。
- 安全/隐私/可移植性/兼容成本：候选只在受控临时范围存在，不进入 Recovery；用户能在提交前审查媒体路径与损失，仍需资源上限和清理验证。
- 后续影响：可扩展到更多格式和选择性接受；不会先把导入变成复杂的当前工程结构编辑。
- 例子：FCPXML review 显示 2 条轨道完整、1 个 title降级、1 个 multicam阻塞；用户不接受时原工程和其他标签完全不变。

**C. 导入当前 Project/Sequence**

- 用户所见：在当前编辑器选择插入/替换落点、冲突策略和影响摘要，确认后改变当前工程。
- 真实工作：把外部时间线合并进现有工程或替换当前 Sequence，适合素材汇集与版本整合。
- 保留/损失/阻塞/不支持：需定义 Asset/Stream去重、ID、Sequence命名、时间线插入、冲突和重复导入；任何被接受变化都进入统一 history/dirty，失败整体回滚。
- 首次 P2 与验收影响：与 Workspace、Media、Timeline 的 mutation/stale/Undo/dirty 矩阵深度耦合，重复导入与合并语义显著扩大。
- 安全/隐私/可移植性/兼容成本：最容易污染已有工程；必须防止错误标签、重复资产、路径冲突和迟到结果提交。
- 后续影响：专业价值高，可作为后续 P2；在新 Project 路径稳定前引入会混淆转换与编辑命令边界。
- 例子：同一 OTIO 连续导入两次时，系统必须明确新建两个 Sequence、复用哪些 Asset，不能凭文件名猜测并覆盖现有 Clip。

### 7.4 `IEX-DEC-CAND-004`：round-trip 承诺深度

**A. 只承诺单向转换**

- 用户所见：每个方向独立列出，不显示 round-trip 徽章；导入后再导出被视为新的单向转换。
- 真实工作：可靠地把内容带入或带出 Movix，但不保证回到原宿主仍语义等价。
- 保留/损失/阻塞/不支持：各方向各有矩阵；ID、排序、名称、默认值等跨两次转换的变化不构成违约，但仍需报告。
- 首次 P2 与验收影响：fixture 数量最小、上线更快，但对往返协作用户价值有限。
- 安全/隐私/可移植性/兼容成本：避免过度承诺；用户可能自行尝试往返，因此界面必须主动说明未验证。
- 后续影响：保留最大实现自由，但缺少一条可检验的专业协作承诺。
- 例子：FCPXML 导入成功后导出 OTIO，只能分别说明两次结果，不能声称能无损返回 Final Cut Pro。

**B. 对明确受支持子集承诺语义往返**

- 用户所见：矩阵列出参与 round-trip 的对象/字段、验证宿主和版本，并将“语义等价”“规范化差异”“损失”分开。
- 真实工作：在限定剪辑子集中可把工程交给已验证工具再返回，保持可审计的编辑意图。
- 保留/损失/阻塞/不支持：精确时间、轨道顺序、Clip/gap、媒体绑定等候选可承诺；序列化字节、无意义 ID、允许规范化的排序/默认值不承诺；超出子集的内容明确降级或阻塞。
- 首次 P2 与验收影响：需要双向 golden fixture、语义比较器思路和真实宿主矩阵，但范围仍可封闭。
- 安全/隐私/可移植性/兼容成本：比单向需要更多版本维护；用户能依据公开边界判断风险，减少“能打开即兼容”的误导。
- 后续影响：可逐类扩大保证，且不依赖 opaque preservation；形成专业可信度基础。
- 例子：24 fps 的 V1/A1、三段 Clip 与两个 gap 往返后时间与顺序等价，生成 ID 可不同，报告列出 marker颜色被规范化。

**C. 广泛保真并 opaque preservation 未知内容（对照方案：仅凭 `OPEN-041` 不可选择；需重开 Core truth、未知持久语义与安全边界）**

- 用户所见：系统尝试保存无法理解的外部 payload，并承诺以后导回原格式时恢复。
- 真实工作：理论上可让 Movix 不理解的宿主专有内容穿过一次编辑往返。
- 保留/损失/阻塞/不支持：若未知 payload 与已编辑时间、媒体或对象身份发生冲突，其语义无法验证；只能称“原样携带字节”，不能称内容已保留或可用。
- 首次 P2 与验收影响：需要定义 opaque owner、生命周期、冲突、恶意数据、版本和导出重绑定；验收接近宿主私有兼容层。
- 安全/隐私/可移植性/兼容成本：可能持久携带秘密、路径、恶意内容或不可删除数据，且让扩展文件成为隐藏工程真相。
- 后续影响：或许服务少量高保真桥接，但会破坏 Core truth 与“未交付能力不得靠 metadata 宣称支持”的边界。
- 例子：未知宿主调色节点被 opaque保存后，用户在 Movix split Clip；系统无法证明该节点应复制、裁切还是失效，因此不能承诺完整往返。

### 7.5 `IEX-DEC-CAND-005`：unsupported 内容与损失政策

**A. 任一 unsupported 内容整体阻止**

- 用户所见：preflight 发现任何未完全支持对象即显示 blocking，不能继续。
- 真实工作：只接受可证明完整落入当前支持子集的交换，适合严格 conform。
- 保留/损失/阻塞/不支持：没有用户可接受的降级；unsupported、unknown、ambiguous 都阻塞，warning 仅限不改变语义的信息。
- 首次 P2 与验收影响：结果最确定，但大量现实工程会因一个非关键 marker/effect 被拒绝；需要更少降级规则、更多阻塞诊断。
- 安全/隐私/可移植性/兼容成本：最保守，降低静默损失；可用性和跨宿主成功率较低。
- 后续影响：每增加一种能力才能放宽整个文件，专业流程可能过度僵硬。
- 例子：长片时间线只有一个未支持的 marker颜色，仍无法导入整条 Sequence。

**B. 分类后允许用户确认受控降级**

- 用户所见：每项明确为 preserve、convert、degrade、loss、block、unknown 或 warning；只有预先定义、结果可预览的 degrade/loss 可以勾选接受。
- 真实工作：用户能在保住关键剪辑结构的同时有意识舍弃非关键表现，并获得可保存报告。
- 保留/损失/阻塞/不支持：精确时间/媒体身份歧义、未知结构和会使结果不可靠的项仍阻塞；可验证近似是 degrade，明确丢弃是 loss；warning 不改变结果。
- 首次 P2 与验收影响：需要逐类政策、确认与 Preview/Export 一致性测试，但形成可用且可信的最小闭环。
- 安全/隐私/可移植性/兼容成本：用户承担的是可见选择，不是隐藏猜测；报告和长期兼容维护成本中等。
- 后续影响：以后可将某类从 loss 升级为 convert/preserve，而不改变总体模型。
- 例子：一个不影响时间的 marker备注可由用户接受丢弃，但不明确的 23.976/24 fps 映射必须阻止。

**C. 尽量转换并默认忽略 unsupported（对照方案：仅凭 `OPEN-041` 不可选择；需重开精确性、可靠性与不得静默fallback边界）**

- 用户所见：多数文件快速得到结果，警告可能聚合在完成页；默认继续。
- 真实工作：适合低风险一次性草稿或素材参考，但不适合专业工程交接。
- 保留/损失/阻塞/不支持：系统倾向近似或忽略；unknown 与 loss 易被归入 warning，用户难以在提交前判断节目变化。
- 首次 P2 与验收影响：表面成功率高，但需要证明大量启发式且很难建立可靠 oracle；违反精确时间和不得静默 fallback 边界。
- 安全/隐私/可移植性/兼容成本：隐性损失、媒体误绑定和错误输出风险最高，兼容声明难以维持。
- 后续影响：会形成历史兼容债务和用户对“成功”的错误预期。
- 例子：不识别的 transition 被自动变成硬切且只给黄色提示，用户直到成片 Export 才发现节目改变。

### 7.6 `IEX-DEC-CAND-006`：媒体引用与可移植性

**A. 只保留/转换现有媒体引用**

- 用户所见：review 列出 resolved、offline、ambiguous 媒体引用；结果引用原位置，不生成额外清单或复制媒体。
- 真实工作：同一工作站或共享存储上快速交换 timeline。
- 保留/损失/阻塞/不支持：可验证 URI 与 Stream binding 保留/转换；找不到的媒体保持 offline；歧义 Stream阻塞，不猜路径或首条流。
- 首次 P2 与验收影响：媒体范围最小，只需引用映射与 offline/revision处理。
- 安全/隐私/可移植性/兼容成本：不复制字节最安全，但导出的绝对路径可能泄露且换机可移植性低，需要报告脱敏。
- 后续影响：可作为所有更深媒体能力的基础，但用户需手动 Relink。
- 例子：导入工程引用 `X:` 盘不存在文件，Clip仍以 offline状态存在，用户之后用现有 Relink流程修复。

**B. 媒体引用加显式 Relink 清单**

- 用户所见：除 A 外，结果附带应用内/可显式保存的 Relink清单，列出别名、期望 Stream、revision/baseline证据和缺失原因。
- 真实工作：把交换工程交给另一台机器时，可以系统地定位并重链接缺失媒体，不需要复制原媒体。
- 保留/损失/阻塞/不支持：仍不保证媒体随文件移动；清单不能替代 Project Asset/Stream truth，也不能根据同名文件自动认定匹配。
- 首次 P2 与验收影响：增加清单、脱敏、显式保存与 Relink交接验收，仍避开媒体打包和存储管理。
- 安全/隐私/可移植性/兼容成本：可移植性优于 A；清单可能泄露媒体名/路径/指纹，默认应用内别名并由用户选择是否保存。
- 后续影响：为媒体收集、团队交接提供可验证缺口清单，而不预先授权复制。
- 例子：导出的 OTIO 在另一台机器打开时列出 12 个 offline Asset及目标视频流，用户逐项选择新文件后由 Media基线完成 Relink。

**C. 复制/收集媒体形成交换包（范围扩展候选：需另行评审媒体复制、许可、空间、取消和发布决定）**

- 用户所见：选择目标、包含范围、原始/代理、目录结构、空间与许可提示，任务复制媒体并发布包。
- 真实工作：生成更自包含的跨机或交付包，减少后续 Relink。
- 保留/损失/阻塞/不支持：需要决定 trim/handles、代理、外部字幕、字体、LUT、缺失媒体和受限资源；本选项不等同上传云端，也绝不删除原媒体。
- 首次 P2 与验收影响：引入磁盘容量、复制校验、部分发布、取消清理、许可和大量性能矩阵，明显扩大最小闭环。
- 安全/隐私/可移植性/兼容成本：可移植性最高，但复制受版权/隐私保护媒体并扩大输出面；目标冲突和残留风险高。
- 后续影响：适合作为后续 P2 的“Collect/Package”独立产品能力，不应附带在首个格式转换上。
- 例子：收集含 2 TB 原片的项目时，用户必须先看到空间和选择，取消后不能留下看似完整的半包，更不能移动原片。

### 7.7 `IEX-DEC-CAND-007`：首个插件/扩展面

**A. 只开放 Interchange format adapter**

- 用户所见：扩展管理只出现“交换格式适配器”，能力是读取/写入指定格式与版本；没有 Panel、Effect、AI 或任意命令扩展承诺。
- 真实工作：第三方或后续 Movix团队可在不改 Core 的前提下增加格式边界，并受同一 preflight/report政策约束。
- 保留/损失/阻塞/不支持：adapter只产生/消费已公开支持的交换能力；不能借 opaque data创造 Movix未定义的 Effect、mix、color或title语义。
- 首次 P2 与验收影响：权限、失败和版本模型仍需完整，但能力面单一；建议在至少一个内置固定格式闭环验证后另批交付。
- 安全/隐私/可移植性/兼容成本：主要权限是用户选定文件、转换候选与目标；仍需限制路径、网络和错误，但没有实时节目执行面。
- 后续影响：验证 Extensibility 基线而不把“插件系统”泛化；未来其他扩展面可单独决策。
- 例子：一个 AAF adapter声明只读 AAF某应用规范；安装后不自动读取所有 Project，也不能添加效果面板。

**B. Interchange adapter 加受控 Effect 扩展（范围扩展候选：需另行评审Effects持久语义、Preview/Export与执行边界）**

- 用户所见：扩展可属于格式或 Effect两类；Effect有可发现参数、Preview/Export支持、missing/bypass/remove状态。
- 真实工作：除格式外，用户可把第三方受控效果用于节目结果。
- 保留/损失/阻塞/不支持：需要持久 Effect declaration、参数、版本与迁移；未知/缺失时保留并按 Program/Export 一致政策处理；Panel、command、AI/provider仍延期。
- 首次 P2 与验收影响：同时引入实时/离线执行、性能、渲染一致性、Project依赖和迁移，验收面远大于 adapter。
- 安全/隐私/可移植性/兼容成本：Effect可能读取帧/音频并影响输出，数据和稳定性风险显著高于文件转换；权限与资源压力更复杂。
- 后续影响：较快打开专业生态，但会迫使 Effect contract、render边界和宿主可靠性同时成熟。
- 例子：第三方 blur Effect缺失时 declaration仍在；Program和Export要么一致阻止，要么按用户明确的预定义降级一致处理。

**C. 广泛 Panel/command/AI/provider 与通用 SDK（范围扩展候选：需各受影响领域独立决定，不能由 `OPEN-041` 一次授权）**

- 用户所见：扩展可以增加界面、命令、AI服务、媒体 provider、Effect和格式能力，形成通用市场/SDK体验。
- 真实工作：允许第三方深度改变工作流和外部服务连接。
- 保留/损失/阻塞/不支持：必须分别定义持久语义、UI owner、command/history、网络/凭据、AI可审计性和输出可靠性；不能用一个安装开关覆盖。
- 首次 P2 与验收影响：需要多个独立长期 Contract、权限矩阵、生命周期与可访问性验收，远超首个增量。
- 安全/隐私/可移植性/兼容成本：攻击面、数据访问、焦点、性能和版本组合最大；用户很难理解一次授权的真实范围。
- 后续影响：符合长期生态方向，但过早通用化会冻结低质量 API 并污染产品边界。
- 例子：AI provider扩展若同时能读取全部媒体、写 Project、打开 Panel和联网，单一“Enable”无法构成知情授权。

### 7.8 `IEX-DEC-CAND-008`：安装、信任、权限和网络产品面

**A. local-first、逐能力显式授权**

- 用户所见：安装、启用、权限分别进行；每次显示来源、版本、能力以及 Project快照、媒体字节、文件写入、网络、凭据等独立请求。
- 真实工作：用户可只授予完成当前转换所需的最小能力，拒绝网络仍可使用纯本地能力。
- 保留/损失/阻塞/不支持：拒绝某权限只阻止依赖它的能力；不静默换语义、不扩大旧授权；“已安装”不等于“已信任所有动作”。
- 首次 P2 与验收影响：授权步骤较多，但可为单一 adapter面建立清晰矩阵；不预选进程、签名、沙箱 API。
- 安全/隐私/可移植性/兼容成本：最小权限和数据用途最清楚；跨平台呈现成本中等，授权记录不能成为 Project truth。
- 后续影响：能为 Effect/AI/provider增加新权限类别而不自动继承。
- 例子：本地 OTIO adapter只获读取用户选中文件和写选定目标；网络保持禁用，更新也不能偷偷新增网络权限。

**B. 受策展来源加安装时分组授权（范围扩展候选：需另行评审分发来源、策展证据与权限分组）**

- 用户所见：从受策展来源安装时一次审阅一组能力和权限；更新若权限不变可较少打断。
- 真实工作：降低频繁确认，适合受管理的扩展目录。
- 保留/损失/阻塞/不支持：分组仍需列出具体数据类别；策展来源只证明已定义范围，不能替代运行结果安全或格式兼容验证。
- 首次 P2 与验收影响：需要定义来源状态、撤销和分组语义；虽然不要求技术签名选型，产品证据和错误文案更复杂。
- 安全/隐私/可移植性/兼容成本：便利性较高，但用户可能把“策展”误解成绝对安全；来源在不同平台的可移植性需解释。
- 后续影响：可服务未来 marketplace，但会提前引入分发治理问题。
- 例子：策展 adapter请求“所选文件读写+网络更新检查”，界面仍必须让用户单独拒绝网络而保留本地转换。

**C. 自动安装/更新并给予宽泛信任（对照方案：仅凭 `OPEN-041` 不可选择；需重开最小权限、网络、凭据与显式授权边界）**

- 用户所见：打开依赖工程时自动获取、启用、升级扩展，权限提示最少。
- 真实工作：依赖恢复最快，减少配置步骤。
- 保留/损失/阻塞/不支持：版本和权限变化可能在用户未审阅时改变节目或暴露数据；失败只能事后报告。
- 首次 P2 与验收影响：需要可信分发、回滚、供应链和权限继承的完整答案，已超出本稿授权。
- 安全/隐私/可移植性/兼容成本：风险最高，尤其是网络、凭据、Project和媒体访问；跨设备自动行为难以预测。
- 后续影响：可能适合受管理企业 profile，但不能作为个人桌面产品的首批默认。
- 例子：打开旧工程时自动下载新版 Effect并迁移参数，用户在 Export后才发现画面改变，这不可接受。

### 7.9 `IEX-DEC-CAND-009`：版本、兼容和工程依赖

**A. 精确版本依赖，不自动迁移**

- 用户所见：Project要求一个精确扩展版本；其他版本一律显示 incompatible，用户安装所需版本或替换/移除。
- 真实工作：在固定工作站上最大限度复现已验证结果。
- 保留/损失/阻塞/不支持：声明原样保留；没有跨版本映射；旧/新版本不满足即阻止受影响 Program/Export，未受影响区域仍可按安全保留边界编辑。
- 首次 P2 与验收影响：兼容判定简单，但多版本安装、获取与长期可用性成为产品压力；adapter-only Project依赖可较少。
- 安全/隐私/可移植性/兼容成本：减少未知迁移，却让工程跨设备恢复困难；精确版本可能存在已知安全问题。
- 后续影响：适合某些冻结环境，不利于生态升级和兼容范围表达。
- 例子：工程声明 1.2.3，机器只有 1.2.4；即使扩展自称兼容也先阻止，直到有明确产品证据。

**B. 声明兼容范围，迁移经审阅后原子提交**

- 用户所见：同时看到 Project要求、当前版本、验证的兼容范围；需要迁移时先看对象、节目影响、损失和回退，再决定是否提交。
- 真实工作：在可证明兼容时直接继续，在语义变化时以一个可撤销 Project事务升级。
- 保留/损失/阻塞/不支持：范围内仍要 capability验证；范围外保持声明并阻止相关结果；迁移失败/取消/stale全部回前态，不能静默丢参数。
- 首次 P2 与验收影响：需要版本矩阵、migration review、history/dirty/Undo与旧版本打开场景；复杂但符合专业工程寿命。
- 安全/隐私/可移植性/兼容成本：用户能审阅风险；维护每个兼容范围与迁移路径的成本较高，不可只看 SemVer字符串。
- 后续影响：为长期专业生态提供可演进但可审计的工程依赖模型。
- 例子：Effect 2.0要把参数单位从 0–1改为百分比；review展示 18 个实例，确认后一个事务迁移，Undo恢复 1.x声明和值。

**C. 总是升级到最新并自动迁移（对照方案：仅凭 `OPEN-041` 不可选择；需重开统一历史、dirty、失败原子性与可重复性边界）**

- 用户所见：打开 Project时自动安装/使用最新版本并迁移，完成后仅显示通知。
- 真实工作：减少显式兼容处理，适合结果不敏感的消费级插件。
- 保留/损失/阻塞/不支持：无法保证新版本节目等价或旧版本可回退；migration可能改变 Project/history/dirty而用户未选择。
- 首次 P2 与验收影响：表面流程最短，实际要求可信自动分发、迁移链、回滚和跨版本确定性，且违反明确 mutation边界。
- 安全/隐私/可移植性/兼容成本：供应链与不可重复输出风险最高，离线工程难以打开。
- 后续影响：会削弱工程可审计性，不适合作为专业 NLE默认。
- 例子：新版标题扩展改变字体fallback，自动迁移后旧成片无法复现，即使文件仍能打开也不算兼容。

### 7.10 `IEX-DEC-CAND-010`：缺失、禁用和运行失败扩展行为

**A. 任一依赖不可用就阻止整个 Project**

- 用户所见：工程进入全局 blocked，只提供 Install/Enable/Update/Retry，不允许编辑或 Save。
- 真实工作：确保不会在依赖不完整时误改或输出。
- 保留/损失/阻塞/不支持：声明完整保留；没有降级，但与扩展无关的对象也无法工作。
- 首次 P2 与验收影响：规则简单、可用性差；需要较少对象级影响分析。
- 安全/隐私/可移植性/兼容成本：保守可靠，却会被一个非关键 adapter/Effect锁死整个工程，跨机可移植性差。
- 后续影响：扩展越多，工程越脆弱。
- 例子：一个只用于历史 AAF导出的 adapter缺失，也导致当前剪辑无法 Save，明显过度阻塞。

**B. 保留声明、允许不受影响编辑，对节目结果一致阻塞或明确降级**

- 用户所见：每个依赖显示 missing/disabled/incompatible/permission denied/failed及影响范围；用户可 Enable、Install/Update、Grant、Retry、临时 bypass、持久 bypass、Replace或Remove。
- 真实工作：继续编辑安全区域，同时不丢扩展数据；在恢复依赖、明确变更或接受已定义降级后再获得可靠 Preview/Export。
- 保留/损失/阻塞/不支持：Save只在未知声明可完整保留时允许；影响节目结果且无可验证降级时 Program/Export一致阻塞；临时 bypass不改 Project，持久 bypass/replace/remove进入 history/dirty并可 Undo。
- 首次 P2 与验收影响：需要对象级影响、状态/动作矩阵和 Preview/Export/Save测试；是可用性与可信度的平衡。
- 安全/隐私/可移植性/兼容成本：不执行失败扩展也不删除数据；跨设备可诊断，但状态呈现和兼容维护成本中等。
- 后续影响：能容纳更多扩展面并保持 Core truth、统一历史和显式恢复。
- 例子：blur Effect缺失时其他 Sequence可编辑；受影响 Sequence的可靠 Program/Export阻止，用户持久 Remove后dirty，Undo可恢复原声明。

**C. 自动 fallback 或永久 bypass 后继续（对照方案：仅凭 `OPEN-041` 不可选择；需重开missing内容保留、Preview/Export一致性与显式mutation边界）**

- 用户所见：工程尽量正常显示，扩展问题被较弱提示；系统可能自动跳过或换内置近似。
- 真实工作：快速打开和导出，但结果可能变化。
- 保留/损失/阻塞/不支持：未知扩展数据可能被丢弃，Preview/Export无法证明等价，状态容易伪装成功。
- 首次 P2 与验收影响：需要大量不可验证近似，违反 missing-effect与无静默fallback基线。
- 安全/隐私/可移植性/兼容成本：用户最难发现节目变化，后续保存可能永久破坏可恢复声明。
- 后续影响：会让扩展成为隐藏 truth并损害专业可信度。
- 例子：缺失混响被自动旁路，用户直接 Export并交付；文件生成成功但声音已改变，不能称为成功。

### 7.11 `IEX-DEC-CAND-011`：交换/扩展任务生命周期

**A. 模态阻塞的一次性转换（对照方案：仅凭 `OPEN-041` 不可选择；需重开Performance固定前台优先与长任务响应边界）**

- 用户所见：转换期间停留在一个 modal progress，完成/失败/取消后返回；不能切换标签继续工作。
- 真实工作：处理较小文件的一次交换，任务归属直观。
- 保留/损失/阻塞/不支持：仍需 preflight、cancelling与终态；窗口卡住或强退不能冒充取消，结果仍需原子。
- 首次 P2 与验收影响：少量后台状态，但直接违反长任务下窗口/标签可响应的 Performance与Workspace方向。
- 安全/隐私/可移植性/兼容成本：并发面小，用户体验与大型工程可用性差。
- 后续影响：以后改为后台模型会重做 Close/Exit与焦点行为。
- 例子：10分钟转换让用户无法切到另一工程 Save，即使 CPU仍有余量。

**B. 非模态、当前会话全应用单 active conversion，完整状态机**

- 用户所见：preflight后任务在所属标签/任务中心运行，可切换编辑；状态为 running、cancelling及明确terminal，首次只允许一个 active conversion。
- 真实工作：转换同时继续前台编辑；可取消、重试冻结请求或按当前工程重新执行，并在 Close/Exit汇总中处理。
- 保留/损失/阻塞/不支持：迟到/stale结果拒绝提交；partial success逐目标报告；不承诺等待队列、跨重启续作或并行转换。
- 首次 P2 与验收影响：覆盖标签归属、关闭/退出、目标覆盖、取消、stale和报告，范围可控且符合现有长任务模型。
- 安全/隐私/可移植性/兼容成本：固定前台优先、资源压力可解释；并发较少降低输出和内存风险。
- 后续影响：以后可在证明资源和归属模型后增加队列/并行，不预选线程或worker。
- 例子：标签 A导出 OTIO时用户在标签 B剪辑；A完成的结果只回 A，切换当前标签不会把报告投到 B。

**C. 持久多任务队列、并行与跨重启续作（范围扩展候选：需另行评审持久任务、凭据、恢复和资源仲裁）**

- 用户所见：可排队多个 import/export，重启后继续，分别调优优先级。
- 真实工作：批量处理大型交换任务和无人值守工作流。
- 保留/损失/阻塞/不支持：需要冻结凭据、源/目标、Project revision、扩展版本与权限；重启后任何变化都可能使任务stale，不能盲续。
- 首次 P2 与验收影响：引入持久队列、恢复、并行资源仲裁、跨重启授权和目标锁，显著超出最小闭环。
- 安全/隐私/可移植性/兼容成本：持久保存敏感输入与凭据风险高，并行加剧资源压力和发布冲突。
- 后续影响：适合后续专业批处理，但应建立在单 active任务正确性之上。
- 例子：夜间队列引用的媒体和扩展版本在重启后已改变，系统必须重新 preflight而不能直接续写目标。

### 7.12 `IEX-DEC-CAND-012`：报告、诊断和隐私

**A. 只保留瞬时应用内摘要**

- 用户所见：终态页有统计和错误，关闭后只留有界近期摘要，不能保存完整逐项报告。
- 真实工作：快速确认小型转换是否完成。
- 保留/损失/阻塞/不支持：可在当下查看分类，但难以审计 round-trip、交接给同事或复核损失。
- 首次 P2 与验收影响：报告实现最小，却削弱专业交换的证据要求。
- 安全/隐私/可移植性/兼容成本：落盘数据最少；用户可能通过截图/复制产生更不可控的隐私泄露。
- 后续影响：以后增加报告会改变完成与支持声明的工作流。
- 例子：用户第二天无法证明某个 title是在导入时丢失还是后续被删除。

**B. 脱敏应用内摘要 + 用户显式保存完整报告 + Diagnostics衔接**

- 用户所见：默认看到别名化摘要；可预览敏感类别并主动选择目标保存逐项报告，稳定错误可复制到 Diagnostics摘要。
- 真实工作：审计转换、对照 round-trip、交接问题与支持排障，同时控制报告是否落盘/分享。
- 保留/损失/阻塞/不支持：报告含方向、版本、冻结输入、对象分类、用户决定、发布结果与恢复动作；不含媒体字节、完整 Project、凭据或未经处理的扩展响应。
- 首次 P2 与验收影响：增加显式保存、覆盖、原子写、脱敏和诊断映射测试，但满足专业可验证闭环。
- 安全/隐私/可移植性/兼容成本：默认最小化路径/名称，用户掌握更完整本地报告；格式长期可读性和敏感字段审计有维护成本。
- 后续影响：可支持更多格式/扩展而不引入诊断包、遥测或自动上传。
- 例子：用户保存报告前看到将包含 12 个媒体别名、不含完整父路径和token；保存失败不改变原转换的 succeeded状态。

**C. 自动生成完整诊断包并上传（对照方案：仅凭 `OPEN-041` 不可选择；需重开Diagnostics本地边界、隐私、网络和禁止自动上传决定）**

- 用户所见：失败或部分成功时自动收集工程、日志、扩展响应和环境并发送支持服务。
- 真实工作：支持团队可能更快获得上下文。
- 保留/损失/阻塞/不支持：很难保证第三方payload、媒体路径、工程名和凭据全部安全过滤；自动上传不属于本稿的交换结果。
- 首次 P2 与验收影响：需要诊断包、网络、同意、保留期、删除和服务端政策，全部越权。
- 安全/隐私/可移植性/兼容成本：隐私与凭据风险最高，断网和受管环境不可用。
- 后续影响：若未来需要应作为独立 Diagnostics/隐私产品决策，不由 Interchange顺带引入。
- 例子：扩展错误含私有媒体URL和token；自动打包上传会违反现有本地优先和显式授权边界。

## 8. 供正式 P2 规划参考的推荐组合（未选择、未授权）

### 8.1 未来评审建议

| 决策候选 | 供未来P2评审的建议 | 白话理由 |
| --- | --- | --- |
| `IEX-DEC-CAND-001` | B | 用 OTIO 建立可验证的双向剪辑子集，同时用 FCPXML import-only 服务 Final Cut Pro 工程进入 Movix 的真实需求；不让 AAF/EDL 把首批矩阵放大。 |
| `IEX-DEC-CAND-002` | A | 一次一条明确 Sequence，范围、依赖、报告和 round-trip oracle 最清楚。 |
| `IEX-DEC-CAND-003` | B | 先隔离转换和审阅，再原子创建新 `.movix`，不把首批转换风险带进现有工程历史。 |
| `IEX-DEC-CAND-004` | B | 只对写明并实测的子集承诺语义往返，既有专业价值又不虚构字节级无损。 |
| `IEX-DEC-CAND-005` | B | 用明确分类和用户确认容纳现实工程；精确时间、媒体身份歧义和 unknown仍阻塞。 |
| `IEX-DEC-CAND-006` | B | 引用加 Relink清单改善跨机工作，但不顺带授权复制/打包媒体。 |
| `IEX-DEC-CAND-007` | A | 首个扩展面只考虑 Interchange adapter，并建议晚于至少一个固定内置交换闭环；不默认同期建设通用插件宿主。 |
| `IEX-DEC-CAND-008` | A | local-first且逐能力授权，让安装、启用、文件、媒体、网络和凭据保持不同含义。 |
| `IEX-DEC-CAND-009` | B | 兼容范围必须有证据；需要改变 Project时让用户审阅、原子提交并可Undo。 |
| `IEX-DEC-CAND-010` | B | 保留依赖声明和不受影响编辑，对节目结果一致阻塞或一致显式降级。 |
| `IEX-DEC-CAND-011` | B | 非模态单 active任务满足前台响应、标签归属和取消正确性，又不提前引入持久队列。 |
| `IEX-DEC-CAND-012` | B | 默认摘要脱敏，完整报告由用户主动保存，能审计而不引入自动上传。 |

这组建议只供正式 P2 规划时重新评审，不是本轮选择结果。其思路是把“首次 P2 Interchange”与“首次 P2 Extensibility”拆成两个可独立验收的增量：先用固定内置格式能力证明产品语义、损失政策和报告，再决定是否进入 adapter-only 的安装、权限、版本、缺失和失败闭环。本稿不决定两者是否同批，也不授权任一范围。

### 8.2 供未来P2评审的格式方向建议（未选择）

| 格式 | 服务的用户工作流 | Import | Export | Round-trip | 首批明确不承诺 |
| --- | --- | --- | --- | --- | --- |
| OTIO | 与采用开放 editorial timeline交换的工具链双向交接 | 是，仅已验证版本/子集 | 是，仅当前一条选定 Sequence的已验证子集 | 是，仅支持子集的语义等价；不承诺字节、无意义ID或所有宿主完全一致 | 嵌入媒体、整个 Project、任意 adapter/宿主、所有 Effect/Audio/Color/Title语义 |
| FCPXML | 把 Final Cut Pro 的已验证工程/Sequence带入 Movix继续编辑 | 是，仅已验证版本/宿主/子集 | 否 | 否；导入后能在 Movix打开不等于能返回 Final Cut Pro | export、双向往返、所有 FCPXML版本/方言、compound/multicam/role/generator完整保真 |
| AAF | 音频后期、广播与专业编辑系统之间的长期交接 | 否，后续 P2候选 | 否，后续 P2候选 | 否 | 首批不因某实现能解析 AAF就宣称任何方向兼容；未来需按应用规范和宿主矩阵决策 |
| EDL（SMPTE 258M/宿主方言） | 简单剪辑清单、conform/recovery等受限流程 | 否，后续 P2候选 | 否，后续 P2候选 | 否 | 首批不把 EDL简洁等同于低成本完整工程交换，也不把方言扩展视为统一标准 |

格式选择服务的是具体工作流，不是格式数量竞赛。OTIO适合建立可检验的剪辑语义桥；FCPXML import-only提供明确的 Final Cut Pro进入路径；AAF和EDL有真实专业价值，但表达层级、应用约束与宿主方言应在后续独立扩大矩阵时处理。

### 8.3 供未来P2评审的内容分层建议（未选择）

| 内容族 | 首批候选政策 | 说明 |
| --- | --- | --- |
| Sequence边界 | Preserve/Convert | 一次一条明确选择的 Sequence；名称或容器规范化需报告。 |
| FrameRate、Time、TimeRange | Preserve或Block | 必须精确可证明；不允许 float近似、猜 timebase或静默取整。 |
| Video/Audio轨道顺序、Clip、gap | Preserve | 作为首批真实剪辑闭环核心；目标格式不等价时阻塞而非伪装。 |
| Asset、URI、Stream binding、revision证据 | Preserve/Convert/Offline/Block | 引用表示可转换；offline保留；Stream歧义阻塞；revision变化触发复核。 |
| 基础 marker | Preserve/Convert/Loss | 只对共同且已验证的字段保留；名称/颜色/metadata差异逐项报告。 |
| 基础 transition | Preserve/Convert/Block | 只对定义完全、持续时间与边界可证明的子集；其余不自动变硬切。 |
| Effect / compositing / keyframe | Block或用户确认的Loss | 不用 opaque metadata宣称支持；若删除会改变节目，必须在接受前明确。 |
| Audio mix / automation / effect | Preserve有限结构或Block/Loss | 基础轨道/Clip音频不等于完整混音；增益、automation和effect分别声明。 |
| Color interpretation / grading | Preserve解释或Block/Loss | 已定义媒体色彩解释不得静默fallback；LUT/HDR/grade按现有延期边界。 |
| Title / graphics / captions | Convert/Block/Loss | 不能用普通媒体占位宣称 title语义保留；caption与 SRT sidecar保持不同产品边界。 |
| Nested Sequence、multicam、generator等 | Block或后续 | 首批没有真实 Movix等价语义时不得解析后藏入未知字段。 |

这张表只描述供正式P2规划参考的建议组合，不是当前验收分层，也不是已经锁定的schema或逐字段Contract。只有届时选择该组合后，才用真实格式版本、宿主fixture与当时已交付的Movix能力收窄。

## 9. 范围与优先级分层

| 层级 | 包含 | 明确不包含 |
| --- | --- | --- |
| 当前第一代 P0/P1 | 继续交付已锁定 Workspace、Media、Timeline、Preview、Delivery、Diagnostics等闭环 | 不交付 Interchange或插件系统；不出现虚假菜单、disabled占位、兼容徽章或“Coming Soon” |
| 首次 P2 Interchange增量 | 正式P2规划时才决定；供未来评审的建议组合是固定内置OTIO双向子集与FCPXML单向导入、单Sequence、隔离review、新Project、损失报告和原子结果，目前均未选择 | 整个 Project迁移、媒体打包、AAF/EDL、广泛宿主/版本、万能无损转换均不随建议自动获得授权 |
| 首次 P2 Extensibility增量 | 正式P2规划时才决定；供未来评审的建议仅为format adapter及其完整管理闭环，目前未选择 | 不默认与 Interchange同批；Effect、Panel、command、AI/provider、通用SDK或市场生态需另行决定 |
| 后续 P2 | 更多格式/方向/宿主、更深受支持子集 round-trip、多个 Sequence、当前 Project导入、媒体收集/打包、更多扩展面、团队 profile或专业第三方生态 | 仍不允许以文件能打开、opaque metadata或库能力冒充完整兼容 |
| 长期方向 | 广泛行业互操作与安全可审计扩展生态，服务专业 NLE跨工具协作 | 不承诺万能格式转换、所有版本/方言、字节级无损或绝对安全 |

`REL-007` 与 `REL-008` 继续保持 P2 / LOCKED；这里的“首次/首批”只给未来增量排序，不把它们提升成当前第一代 P0或首次 P1承诺。

## 10. 候选可观察验收示例

以下场景不是当前验收矩阵，也不表示推荐组合已被选择。它们用于说明共同底线或指定候选在正式 P2 规划后应如何验收；每项“适用前提”未成立时，该场景不生效。

| ID | 场景与可观察结果 | 适用前提 | 主要追踪要求 |
| --- | --- | --- | --- |
| `IEX-SC-001` | 用户导入合法且位于支持子集的 OTIO；review显示一条 Sequence、轨道、Clip、gap、媒体和零阻塞项，确认后原子创建可打开的 `.movix` 与新标签。 | `IEX-DEC-CAND-001`选择OTIO import，且选择`002-A`、`003-B` | `IEX-REQ-018`、`IEX-REQ-020`、`IEX-REQ-025`、`IEX-REQ-026` |
| `IEX-SC-002` | 用户导入已验证版本的 FCPXML；界面明确为 import-only，逐类列出转换与损失，确认后创建新 Project，不出现 FCPXML export或 round-trip承诺。 | `IEX-DEC-CAND-001-B`且`003-B` | `IEX-REQ-004`、`IEX-REQ-018`、`IEX-REQ-022`、`IEX-REQ-059` |
| `IEX-SC-003` | 损坏文件在 preflight/转换中失败；显示稳定原因和是否读取任何外部资源，现有 Project、原文件、其他标签及目标均不变。 | 任一未来Interchange import方案 | `IEX-REQ-005`、`IEX-REQ-006`、`IEX-REQ-011`、`IEX-REQ-012`、`IEX-REQ-134` |
| `IEX-SC-004` | 文件扩展名伪装成受支持格式时，系统依据受控内容识别显示 mismatch或unknown，不按扩展名宣称兼容或继续猜测。 | 任一未来Interchange import方案 | `IEX-REQ-005`、`IEX-REQ-006`、`IEX-REQ-014` |
| `IEX-SC-005` | 正确格式但版本不受支持时，preflight显示实际可观察版本和受支持范围并阻止，不使用“最新版应该兼容”。 | 任一未来Interchange import方案 | `IEX-REQ-006`、`IEX-REQ-013`、`IEX-REQ-018` |
| `IEX-SC-006` | 未知格式或无法可靠识别版本时分类为 unknown/block，不显示成功解析、无损或已兼容。 | `IEX-DEC-CAND-005-A`或`B` | `IEX-REQ-006`、`IEX-REQ-014`、`IEX-REQ-064` |
| `IEX-SC-007` | 用户在选择文件或 preflight/review阶段取消；候选被放弃，Project、history、dirty、Recovery和原文件无变化。 | 任一未来Interchange import方案；review部分适用于`003-B` | `IEX-REQ-011`、`IEX-REQ-012`、`IEX-REQ-024` |
| `IEX-SC-008` | 用户在转换 running时请求取消；先看到 cancelling，只有真实停止或结果接受权撤销后显示 cancelled，迟到结果不能创建 Project。 | 未来任务方案包含运行期取消 | `IEX-REQ-047`、`IEX-REQ-121`、`IEX-REQ-125`、`IEX-REQ-126` |
| `IEX-SC-009` | 文件含部分不支持内容；review分别显示可保留、可转换、用户可接受损失和阻塞项，未解决阻塞时不能接受。 | `IEX-DEC-CAND-003-B`且`005-B` | `IEX-REQ-022`、`IEX-REQ-023`、`IEX-REQ-060`、`IEX-REQ-064` |
| `IEX-SC-010` | 同一外部文件重复导入两次；两次各自形成独立、可审计结果，不按路径/文件名静默覆盖、合并或复用前次候选。 | `IEX-DEC-CAND-003-A`或`B` | `IEX-REQ-029` |
| `IEX-SC-011` | 当前已有 dirty Project时从交换文件创建新 Project；导入失败、取消或成功都不改变当前 Project的内容、history、dirty或Save目标。 | `IEX-DEC-CAND-003-A`或`B` | `IEX-REQ-012`、`IEX-REQ-025`、`IEX-REQ-026` |
| `IEX-SC-012` | 标签 A转换时用户切到标签 B；进度、错误、modal、完成和报告始终标识并回到 A，B不接收迟到结果。 | 任一未来后台Interchange任务方案 | `IEX-REQ-001`、`IEX-REQ-034`、`IEX-REQ-126`、`IEX-REQ-150` |
| `IEX-SC-013` | 23.976、24、25等已支持 FrameRate分别导入/导出；结果使用精确有理时间，无法无歧义映射的 timebase阻塞而非近似。 | 任一选择精确时间内容的未来Interchange方案 | `IEX-REQ-018`、`IEX-REQ-032`、`IEX-REQ-039`、`IEX-REQ-056` |
| `IEX-SC-014` | Clip的source range、timeline range、duration与Sequence边界在转换前后逐项对照；off-by-one frame或越界不能归为warning。 | 任一选择Clip时间内容的未来Interchange方案 | `IEX-REQ-032`、`IEX-REQ-039`、`IEX-REQ-056`、`IEX-REQ-061` |
| `IEX-SC-015` | 多轨 Sequence导入/导出后保持已承诺的轨道顺序、类型、Clip顺序与显式 gap；不能把 gap压缩或按显示名重排。 | 未来支持矩阵包含多轨、Clip与gap | `IEX-REQ-018`、`IEX-REQ-056`、`IEX-REQ-071` |
| `IEX-SC-016` | 引用媒体不可达时，review与结果保持可定位的 offline Asset/Clip和期望 Stream证据；不删除 Clip、不假装媒体已复制。 | `IEX-DEC-CAND-006-B`；review部分还需`003-B` | `IEX-REQ-031`、`IEX-REQ-073`、`IEX-REQ-077`、`IEX-REQ-078` |
| `IEX-SC-017` | 外部文件移动或另一机器路径不同；系统显示引用变化与 Relink清单，用户未选择新文件前不按同名文件猜绑定。 | `IEX-DEC-CAND-006-B` | `IEX-REQ-074`、`IEX-REQ-077`、`IEX-REQ-079` |
| `IEX-SC-018` | 媒体有多条视频/音频 Stream而外部数据不能确定绑定；preflight列出歧义并阻塞，不能默认第一条 Stream。 | 任一包含媒体引用的未来Interchange方案 | `IEX-REQ-032`、`IEX-REQ-075` |
| `IEX-SC-019` | preflight后媒体内容或revision变化；接受/发布前任务变为 stale并要求重新 preflight，不将旧观察应用到新字节。 | 任一包含revision观察的未来Interchange方案 | `IEX-REQ-053`、`IEX-REQ-076`、`IEX-REQ-123`、`IEX-REQ-129` |
| `IEX-SC-020` | 外部工程含已支持/未支持 Effect或keyframe；每个对象分别 preserve/convert/loss/block，未知 payload不被藏入 Project并称作保留。 | 未来支持矩阵遇到Effect/keyframe，且`IEX-DEC-CAND-005-A`或`B` | `IEX-REQ-009`、`IEX-REQ-022`、`IEX-REQ-066` |
| `IEX-SC-021` | transition只有在类型、持续时间、两侧边界都可证明时保留/转换；否则明确阻塞或经用户确认丢失，绝不静默变硬切。 | 未来支持矩阵遇到transition；允许确认损失时需`005-B` | `IEX-REQ-022`、`IEX-REQ-023`、`IEX-REQ-061`、`IEX-REQ-062`、`IEX-REQ-066` |
| `IEX-SC-022` | 多轨音频可交换不被表述为完整 mix兼容；gain、pan、automation和audio effect分别给出保留/损失/阻塞结果。 | 未来支持矩阵包含音频；允许受控损失时需`005-B` | `IEX-REQ-022`、`IEX-REQ-066`、`IEX-REQ-068` |
| `IEX-SC-023` | 媒体色彩解释无法可靠映射时 Program/Export相关结果阻塞；grade、LUT、HDR metadata分别报告，不静默套默认色彩。 | 未来支持矩阵遇到色彩内容，且`IEX-DEC-CAND-005-A`或`B` | `IEX-REQ-061`、`IEX-REQ-062`、`IEX-REQ-066` |
| `IEX-SC-024` | Title、graphics、caption和字体缺失分别报告；SRT sidecar仍由 Delivery明确选择，不因交换工程含 caption就自动生成或覆盖 SRT。 | 未来支持矩阵遇到Title/Caption；允许受控损失时需`005-B` | `IEX-REQ-035`、`IEX-REQ-066`、`IEX-REQ-068` |
| `IEX-SC-025` | 用户只有在看完格式/版本、Sequence、轨道/媒体摘要、分类计数、阻塞和结果目标后才能确认；preflight本身不修改 Project。 | `IEX-DEC-CAND-003-B`且`005-B` | `IEX-REQ-018`、`IEX-REQ-022`、`IEX-REQ-023`、`IEX-REQ-024` |
| `IEX-SC-026` | 用户从 Project含多个 Sequence时发起交换导出；界面要求选择一条，报告记录其稳定身份，未选 Sequence不进入输出。 | `IEX-DEC-CAND-002-A`且未来选择export方向；完整报告还需`012-B` | `IEX-REQ-036`、`IEX-REQ-037`、`IEX-REQ-039`、`IEX-REQ-130` |
| `IEX-SC-027` | 同一 Sequence同时可 Save `.movix`、Export成片、导出 SRT和导出交换工程；四个入口、目标、报告与成功含义清楚不同。 | 任一未来Interchange export方案 | `IEX-REQ-035`、`IEX-REQ-049`、`IEX-REQ-050` |
| `IEX-SC-028` | 交换导出目标已存在时，用户看到精确目标、将覆盖的对象和新风险；默认拒绝覆盖，明确确认后才发布。 | 任一未来Interchange export方案 | `IEX-REQ-043`、`IEX-REQ-044`、`IEX-REQ-045` |
| `IEX-SC-029` | 用户确认覆盖后外部进程再次改写目标；发布前检测 stale并失败/重新确认，不覆盖新版本。 | 任一未来Interchange export方案 | `IEX-REQ-044`、`IEX-REQ-123` |
| `IEX-SC-030` | 导出 running或publishing时取消；未发布目标保持前态，已发布目标逐项标识，partial success不冒充整体 success。 | 未来export方案包含运行期取消和多文件/多目标结果 | `IEX-REQ-046`、`IEX-REQ-047`、`IEX-REQ-048`、`IEX-REQ-125` |
| `IEX-SC-031` | 多目标/sidecar未来被选定时，其中一个发布失败；报告对每个目标显示 published、failed、cancelled或not attempted，并明确整体 partially succeeded。 | 未来另行选择多目标/sidecar交换输出，且`IEX-DEC-CAND-012-B` | `IEX-REQ-046`、`IEX-REQ-053`、`IEX-REQ-132` |
| `IEX-SC-032` | OTIO支持子集完成 Movix→OTIO→Movix或反向已验证路径；比较精确时间、轨道/Clip/gap、媒体绑定和承诺字段，允许的ID/规范化差异单列。 | `IEX-DEC-CAND-001`选择OTIO双向，且`004-B`、`012-B` | `IEX-REQ-055`、`IEX-REQ-056`、`IEX-REQ-057`、`IEX-REQ-133` |
| `IEX-SC-033` | FCPXML import-only结果再次导出为其他格式时，界面称为新转换，不声称 FCPXML round-trip或可返回原宿主。 | `IEX-DEC-CAND-001-B` | `IEX-REQ-004`、`IEX-REQ-054`、`IEX-REQ-059` |
| `IEX-SC-034` | 文件在某宿主中能够打开但字段/节目发生变化；支持声明和报告只按已通过的语义矩阵，不显示“无损”。 | 共同底线示例 | `IEX-REQ-003`、`IEX-REQ-007`、`IEX-REQ-014`、`IEX-REQ-054` |
| `IEX-SC-035` | 用户安装 format adapter前看到来源、identity、版本、格式/方向/版本能力和权限；安装完成不自动启用、不读取所有工程。 | `IEX-DEC-CAND-007`选择包含format adapter的方案，且`008-A`或`B` | `IEX-REQ-085`、`IEX-REQ-087`、`IEX-REQ-090` |
| `IEX-SC-036` | 启用 adapter后只获得已确认能力；禁用后相关功能变 unavailable但 Project declaration保留，重新启用无需重建工程语义。 | 未来Extensibility方案包含启用/禁用与Project依赖 | `IEX-REQ-091`、`IEX-REQ-092`、`IEX-REQ-105` |
| `IEX-SC-037` | 扩展更新前展示版本、能力、权限、兼容与migration变化；新增网络/媒体权限要求新确认，拒绝更新保持旧状态。 | `IEX-DEC-CAND-008-A/B`且`009-B`，并正式提供扩展更新 | `IEX-REQ-094`、`IEX-REQ-095`、`IEX-REQ-108` |
| `IEX-SC-038` | 卸载前显示已知依赖与后果；卸载扩展不删除或改写相关 Project，不扫描未授权目录，之后工程明确显示missing。 | 未来Extensibility方案包含卸载与Project依赖 | `IEX-REQ-093`、`IEX-REQ-105`、`IEX-REQ-113` |
| `IEX-SC-039` | 打开依赖缺失扩展的工程；用户仍看到 identity、兼容要求和受影响对象，声明不被删除，安全区域可编辑。 | `IEX-DEC-CAND-010-B`且扩展形成Project依赖 | `IEX-REQ-103`、`IEX-REQ-105`、`IEX-REQ-113`、`IEX-REQ-114` |
| `IEX-SC-040` | 已安装版本不在已验证兼容范围；状态显示 incompatible而非missing/failed，用户可选择适当版本、审阅迁移或Replace/Remove。 | `IEX-DEC-CAND-009-B`且`010-B` | `IEX-REQ-105`、`IEX-REQ-107`、`IEX-REQ-111`、`IEX-REQ-112` |
| `IEX-SC-041` | 用户拒绝文件、媒体或Project读取权限；只阻止依赖该权限的能力，错误准确为permission denied，不改Project、不假装格式损坏。 | `IEX-DEC-CAND-008-A`或`B` | `IEX-REQ-095`、`IEX-REQ-099`、`IEX-REQ-100`、`IEX-REQ-112` |
| `IEX-SC-042` | 扩展请求网络或凭据时显示用途、数据类别和目标；用户拒绝后纯本地能力仍可用，不上传路径/媒体，也不把一种凭据用于另一服务。 | 未来Extensibility方案请求网络/凭据；`IEX-DEC-CAND-008-A`或`B` | `IEX-REQ-097`、`IEX-REQ-098`、`IEX-REQ-140`、`IEX-REQ-143` |
| `IEX-SC-043` | 扩展在转换或节目处理时崩溃/超时/返回无效结果；任务failed，Project和已有目标不变，错误安全过滤并提供Retry。 | 未来Extensibility方案包含运行时执行与Retry | `IEX-REQ-012`、`IEX-REQ-112`、`IEX-REQ-117`、`IEX-REQ-134`、`IEX-REQ-139` |
| `IEX-SC-044` | 影响节目结果的扩展missing/failed且没有已定义降级；可靠 Program Preview与新 Export都阻塞并指向同一对象，不能一边成功一边静默旁路。 | `IEX-DEC-CAND-010-A`或`B`且扩展影响节目结果 | `IEX-REQ-115`、`IEX-REQ-116` |
| `IEX-SC-045` | 用户选择临时 Preview bypass；当前会话画面明确标识旁路，Export仍按原声明阻塞，history/dirty和Project不变。 | `IEX-DEC-CAND-010-B`且正式范围包含临时bypass | `IEX-REQ-118` |
| `IEX-SC-046` | 用户确认持久 bypass；提交前显示节目影响，成功后形成一个history事务并dirty，Undo恢复扩展生效声明。 | `IEX-DEC-CAND-010-B`且正式范围包含持久bypass | `IEX-REQ-119` |
| `IEX-SC-047` | 用户 Remove扩展声明；只有明确范围及已定义持久数据被删，原子进入history并可Undo，失败/取消不改变工程。 | `IEX-DEC-CAND-010-B`且正式范围包含Remove | `IEX-REQ-120` |
| `IEX-SC-048` | 用户 Replace缺失扩展；只有兼容映射可证明时才显示可用，review列出参数/结果变化，成功作为一个可Undo事务。 | `IEX-DEC-CAND-010-B`且正式范围包含Replace | `IEX-REQ-120` |
| `IEX-SC-049` | 用户 Retry运行失败扩展；只重新观察当前fresh状态，不清空声明、不创建history、不dirty；若输入/版本已变则重新preflight。 | 未来Extensibility方案正式提供Retry；`IEX-DEC-CAND-010-B`包含此动作 | `IEX-REQ-117`、`IEX-REQ-123`、`IEX-REQ-129` |
| `IEX-SC-050` | 扩展版本需要Project migration；用户先审阅对象、语义、损失和回退，确认后原子提交并可Undo；取消/失败/stale保持前态。 | `IEX-DEC-CAND-009-B` | `IEX-REQ-108`、`IEX-REQ-109`、`IEX-REQ-110` |
| `IEX-SC-051` | 标签 A任务在用户切换、关闭或重开其他标签后返回；只有A仍匹配冻结身份/revision时接受，其他标签不显示其错误或完成。 | 未来任务方案允许切换标签继续工作；`IEX-DEC-CAND-011-B`或经另行批准的`C` | `IEX-REQ-001`、`IEX-REQ-034`、`IEX-REQ-126`、`IEX-REQ-129` |
| `IEX-SC-052` | 关闭含review或active任务的标签及 Exit应用时，汇总列出所属工程、状态、目标和动作；可安全放弃review，可能提交/发布的任务需真实终态或协作取消。 | `IEX-DEC-CAND-003-B`或`011-B`；`C`需另行批准持久任务 | `IEX-REQ-127`、`IEX-REQ-128` |
| `IEX-SC-053` | 应用内摘要、日志、Copy Diagnostic Summary默认以别名替代完整路径/工程名/媒体名；完整本地Details也剔除凭据和扩展原始秘密。 | 共同隐私底线示例 | `IEX-REQ-137`、`IEX-REQ-138`、`IEX-REQ-139` |
| `IEX-SC-054` | 保存/分享转换报告前，用户能查看将包含的路径、工程名、媒体名、扩展名、网络目标和凭据类别并取消；无自动上传。 | `IEX-DEC-CAND-012-B` | `IEX-REQ-136`、`IEX-REQ-140`、`IEX-REQ-141`、`IEX-REQ-142` |
| `IEX-SC-055` | 用户只用键盘完成选择文件、review树、损失确认、目标/覆盖、任务取消、报告与扩展权限；成功/取消/失败焦点回到合理位置。 | 未来正式方案包含相应控件/动作 | `IEX-REQ-144`、`IEX-REQ-145`、`IEX-REQ-146` |
| `IEX-SC-056` | Light/Dark、High Contrast、200% DPI下，损失/阻塞/未知和任务状态不只靠颜色；NVDA读出关键摘要、确认与错误动作，Narrator完成基础smoke。 | 任一未来Interchange/Extensibility方案 | `IEX-REQ-147`、`IEX-REQ-148`、`IEX-REQ-149`、`IEX-REQ-150` |
| `IEX-SC-057` | 完成页只在输出/Project真实有效时显示相应成功；“解析成功”“扩展已安装”“文件能打开”都不会显示为无损、已兼容或已安全。 | 共同底线示例 | `IEX-REQ-007`、`IEX-REQ-014`、`IEX-REQ-045`、`IEX-REQ-054`、`IEX-REQ-101` |
| `IEX-SC-058` | 在当前第一代 P0/P1构建中，菜单、欢迎页、设置和工程状态均无 Interchange/Extension虚假入口；文档候选不改变R0完成统计。 | 当前共同底线；本轮即可检查 | `IEX-REQ-151`、`IEX-REQ-154` |
| `IEX-SC-059` | 引用加Relink清单方案不复制媒体、不上传云端、不删除或移动原媒体；若用户需要Collect/Package，产品明确说明需另行决定。 | `IEX-DEC-CAND-006-B` | `IEX-REQ-072`、`IEX-REQ-077`、`IEX-REQ-080`、`IEX-REQ-081` |
| `IEX-SC-060` | 交换导出成功、失败、取消或partial success后，当前 Project、history和dirty均与启动前一致；转换报告与任务摘要不进入Project/Recovery。 | 任一未来Interchange export方案；报告字段随`IEX-DEC-CAND-012`选择 | `IEX-REQ-049`、`IEX-REQ-050`、`IEX-REQ-132` |

## 11. 与既有产品基线的交接

| 领域基线 | 本稿继承的边界 | 本稿不改变/不拥有的内容 |
| --- | --- | --- |
| Workspace / Project | New/Open标签隔离、Save/Save As、dirty/history、stale、失败原子性、Close/Exit；确认导入若未来修改Project必须进入同一边界 | 不改变 `.movix`、Open/Save语义、标签owner或 unified history定义；新Project只适用于`IEX-DEC-CAND-003-A/B` |
| Media / Asset | Asset与Stream identity、URI、baseline/observation/revision、offline、Relink/Replace和原媒体不变 | 不新增媒体schema、不自动猜Stream、不授权Collect/Package、上传或删除原媒体 |
| Timeline Editing | 精确 Time/FrameRate/TimeRange、多轨、Sequence、gap、结构编辑和统一Undo/Redo | 不用外部格式扩张当前Core语义；未交付nested/multicam等仍是unsupported |
| Effects / Compositing / Keyframes | 内置Effect、missing/unknown、Program/Export一致性和显式bypass原则 | 不提前假定插件系统、Effect SDK、opaque参数或渲染宿主 |
| Audio Mixing | mix、automation、effect、missing/failure与可靠Preview/Export边界 | 多轨音频交换不等于完整混音兼容；第三方audio plugin继续延期 |
| Color Management / Grading | 明确媒体色彩解释、冲突/未知阻塞、不得静默fallback | 不提前交付LUT/HDR/grade交换；格式字段存在不证明Movix能可靠呈现 |
| Titles / Graphics / Captions | Title/Caption语义、字体/glyph缺失和可靠Burn-in边界 | SRT sidecar仍归Delivery；交换不自动创建SRT，也不把渲染图像宣称为可编辑Title |
| Export / Delivery | 冻结输入、状态、覆盖stale、取消、报告、逐目标原子发布 | 交换工程不是成片Delivery；不改变render/export格式、SRT选择或发布语义 |
| Commands / Accessibility | 键盘、焦点、非颜色、High Contrast、NVDA/Narrator关键路径 | 不定义具体控件、快捷键、Qt实现或新command公共API |
| Recovery / Diagnostics | 本地优先、路径脱敏、有界摘要、安全错误、用户显式数据动作 | 报告/插件状态不进Recovery；不新增诊断包、自动上传、遥测或远程崩溃收集 |
| Performance / Proxy / Cache | 长任务归属、固定前台优先、响应、取消、资源压力和迟到结果隔离 | 不预选线程、worker、队列、跨重启续作或conversion cache实现 |

边界解析结论：本稿没有发现必须在当前批次改写既有基线的产品冲突。潜在重叠已按 owner拆开：原生工程保存归 Workspace，媒体身份归 Media，节目语义归各领域，成片/SRT归 Delivery，诊断隐私归 Recovery/Diagnostics，任务资源政策归 Performance；Interchange只拥有外部工程转换的用户闭环，Extensibility只拥有未来受控扩展的产品面。

状态同步说明：`docs/PROJECT_CONTEXT.md` 仍保留“复核Recovery并准备提交、Interchange暂停”的上一提交过渡措辞，桌面总需求矩阵中 `REL-007`/`REL-008` 的追踪列仍写“详细需求待建”。两处都因本轮明确授权边界而不修改；本轮审核通过后也不做全局状态同步，只有未来战略总对话另行授权时才处理。

## 12. 稳定决定与待决项追踪

| 稳定ID | 当前状态 | 白话含义 | 本稿影响 |
| --- | --- | --- | --- |
| `REL-007` | P2 / LOCKED | Movix长期要允许受控扩展，但不是当前第一代必交付的通用插件系统。 | 保持优先级与状态不变；本稿只提出首个扩展面A/B/C，adapter-only仅是正式P2规划时重新评审的建议。 |
| `REL-008` | P2 / LOCKED | Movix长期要做行业工程互操作，但不会把外部格式变成第二份工程真相。 | 保持优先级与状态不变；本稿给出首次格式、方向、对象、round-trip和损失候选。 |
| `OPEN-041` | OPEN，唯一待决稳定决定 | 产品负责人未来仍需选择第一批交换格式/方向、保真深度以及首个扩展面的真实范围。 | 本轮不选择；`IEX-DEC-CAND-001`～`012`保留至正式进入P2规划时重新评审，不构成复合锁定，也不触发新稳定OPEN ID。 |

本稿不改变全局统计：稳定决定仍为 **84项 / 83项LOCKED / 1项OPEN**，唯一待决仍是 `OPEN-041`。R0 Requirement仍为 **122项**，优先级仍为 **P0/P1/P2 = 77/32/13**，状态仍为 **LOCKED/OPEN/DEFERRED = 116/0/6**，且没有行级OPEN。`IEX-REQ-*`、`IEX-SC-*`、`IEX-DEC-CAND-*`均不计入R0统计。

## 13. 当前实现与证据差距

以下差距说明为什么本稿不能写成已交付或已兼容：

1. 当前产品尚未交付Interchange入口、转换review、支持矩阵、转换报告、外部格式导入/导出或round-trip闭环。
2. 当前产品尚未交付Extension管理、身份/版本/权限、工程依赖、migration、missing/failed运行政策或任何通用插件宿主。
3. 当前Core/Project能力不覆盖所有外部专业语义；外部文件出现Effect、mix、grade、Title、nested/multicam或宿主专有对象，不证明Movix已支持它们。
4. 某个库能解析/序列化格式、示例文件能打开、扩展名匹配、DTD/schema valid或adapter宣称支持，都不能证明时间、轨道、媒体、节目结果和宿主round-trip符合本稿。
5. 尚无按格式版本、方向、宿主、对象族和错误类别建立的产品验收fixture矩阵；没有这套证据，任何“无损”“已兼容”“已安全”完成声明都无效。
6. 尚未选择外部格式实现、进程/沙箱、签名/来源、动态加载、SDK、composition或Qt/UI方案；这些均属于后续Architecture/ADR/Contract与实现授权，不由本稿决定。

## 14. 未覆盖风险与后续审核重点

1. 格式版本与宿主方言会继续演进；同名OTIO、FCPXML、AAF或EDL并不意味着所有版本与应用语义一致。
2. 真实宿主往返测试可能暴露文档规范之外的排序、默认值、ID、媒体URI和私有字段差异；支持矩阵需声明验证环境与失效条件。
3. 精确帧率、drop-frame显示、transition handle、nested timing与音频采样边界可能扩大首批阻塞面。
4. 外部媒体路径、共享存储、URL、重链接指纹和报告可能泄露用户身份、客户名或制作结构；脱敏字段仍需隐私审查。
5. 恶意/压缩炸弹式输入、超深层级、超大对象数、外部引用与扩展错误可能耗尽资源；具体资源限制尚未设计。
6. 扩展信任、隔离、签名、更新供应链、崩溃边界和权限执行尚无Architecture/ADR，本稿的产品承诺不能证明技术安全。
7. Project migration跨多个扩展版本的回退、旧Movix打开和团队机器版本分歧需要后续详细Contract。
8. AAF essence、应用规范，EDL方言与reel/timecode，FCPXML宿主版本以及OTIO adapter差异需要各自实测，不能由一份通用矩阵代替。
9. 多Sequence、当前Project合并、Collect/Package、批量/跨重启任务都会引入新的原子性、目标冲突和隐私面，必须另行审核。
10. 键盘、High Contrast、NVDA与真实大文件进度体验要在未来真实UI接线后手动验证；本稿不授权UI原型或临时harness。

## 15. 外部事实核对（只读）

本稿只用以下一手资料校准格式边界，不做第三方库选型，也不把资料或现有解析器能力直接提升为Requirement：

- [OpenTimelineIO 官方文档](https://opentimelineio.readthedocs.io/en/latest/index.html)：OTIO面向editorial cut information与外部媒体引用，不是媒体容器；其schema/adapter覆盖不等于任意宿主完整兼容。
- [OpenTimelineIO adapter编写文档](https://opentimelineio.readthedocs.io/en/v0.13/tutorials/write-an-adapter.html)：官方明确讨论其他格式相对OTIO schema的有损表达，因此本稿要求逐方向、逐语义声明。
- [Apple FCPXML Reference](https://developer.apple.com/documentation/professional-video-applications/fcpxml-reference)：FCPXML用于交换Final Cut Pro相关数据；本稿不把它当作Final Cut资料库或所有版本统一格式。
- [Apple FCPXML Document Type Definition](https://developer.apple.com/documentation/professional-video-applications/document-type-definition)：DTD版本与验证只是格式前置证据，不能单独证明宿主可导入或语义往返。
- [AAF Object Specification](https://aafassociation.org/specs/object_spec.html) 与 [AMWA AAF Application Specifications](https://aafassociation.org/projects/application_specifications.html)：AAF存在不同互操作层级与应用约束，未来需按真实工作流和应用规范收窄。
- [SMPTE ST 258:2004](https://pub.smpte.org/latest/st258/st0258-2004_stable2011.pdf)：EDL标准面向Edit Decision List传输；宿主方言与表达限制仍需独立验证。

资料查阅日期：2026-07-26。上述链接不构成对任何库、SDK、实现路线或格式组合的选择。

## 16. 明确授权边界与停止条件

本轮只授权建立这份详细产品需求可评审稿并在文档索引登记。没有授权：

- Architecture、ADR、Contract、Project JSON/Core扩展或交换格式schema；
- 插件API/SDK、沙箱/签名/进程模型、动态加载、第三方库选型或composition；
- Qt/UI、代码、测试、benchmark、公共API或任何产品入口实施；
- 修改 `docs/PROJECT_CONTEXT.md`、桌面总需求矩阵、其他产品基线、全局决定/Requirement统计；
- 锁定 `OPEN-041`、新增稳定OPEN ID、进入v0.12.3、恢复Workspace Architecture或代码实施；
- 执行Git commit。

本轮战略审核只检查稿件边界，不选择 `IEX-DEC-CAND-001`～`012`。全部候选和 `OPEN-041` 保留至正式进入 P2 规划时，结合届时产品完成度、格式生态和真实用户需求重新评审。

**Interchange / Extensibility详细产品需求可评审稿，等待战略审核**
