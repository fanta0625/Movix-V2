# Movix v2 Recovery / Diagnostics 详细产品需求 v0.1

## 1. 用户会看到什么

异常退出后，Movix 仍从 Welcome 启动，不会自动打开上次的标签，也不会自动覆盖任何 `.movix` 文件。如果存在可用 recovery 候选，Welcome 会把“恢复未保存工作”与 Recent Projects、普通 Open 分开显示。用户先看到候选属于哪个工程、何时生成、它比最近一次成功 Save 新多少，以及原路径是否仍可用，再自行选择 Recover、Discard 或 Details。

Recover 打开的是一个新的 dirty 标签。标签明确标为 Recovered，history 为空，原工程文件保持不变；第一次保存受 Save As 保护，不会把 recovery 当作自动 Save。能恢复的只有已经定义为 Project / Sequence 持久内容的部分。selection、focus、playhead、Timeline scroll/zoom、Undo/Redo history、Preview、Export、AI 请求、未接受 AI 候选、标签集合和后台任务都不会被伪装成恢复内容。

损坏、部分写入、过期、无权限或来源路径缺失的候选会逐项显示状态，但不会阻止 Welcome、Recent、普通 Open 或其他候选。多个 dirty 标签分别获得保护；同名工程和路径已移动的工程通过来源、父目录提示、快照时间和保存基线关系区分，不靠名称猜测。

本地 Diagnostics 让普通用户看到应用版本、平台、已声明 runtime/provider 能力、稳定错误类别、当前或近期相关任务摘要，以及必要的磁盘和路径状态。用户可以 Copy Diagnostic Summary 或 Open Log Folder；默认摘要和日志不包含媒体内容、完整 Project、未经确认的完整本地路径或未接受 AI 候选。任何日志、诊断、错误摘要、媒体或 Project 都不会静默上传。

## 2. 文档状态、目标与授权边界

- 状态：**Recovery / Diagnostics 详细产品需求基线，已于2026-07-26通过战略审核**。
- 目标：细化 [`DOC-009`、`SET-002`、`DIA-001`–`DIA-004`、`PRI-001`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)，固定 `OPEN-013`、`OPEN-014` 与 `OPEN-084` 的用户可观察行为和量化验收边界。
- 编号：本文使用连续唯一的 `RDI-REQ-###` 和 `RDI-SC-###`；它们不是新的 R0 Requirement。`OPEN-013-C/R/L` 与 `OPEN-014-S/P` 只是已锁定复合决定的内部分析轴，不是稳定 ID。
- 决策结果：`OPEN-013` 复合锁定 `C-B / R-B / L-B`，`OPEN-014` 复合锁定 `S-B / P-B`，`OPEN-084` 锁定方案 A。第 7 节保留 A/B/C 作为历史取舍，未选方案不构成并行政策。
- 上位状态：稳定决定为 84 项、已锁定 83 项、待决 1 项；待决仅 `OPEN-041`。R0 Requirement 仍为 122 项，`P0 / P1 / P2 = 77 / 32 / 13`，行级 `LOCKED / OPEN / DEFERRED = 116 / 0 / 6`，无行级 OPEN。
- 本轮授权：只建立 Product / Requirements 正式基线并同步授权的产品状态文档；不修改 Architecture、ADR、Contract、Project JSON/Core、composition、源码或测试，不授权实现、诊断包、网络发送、遥测或自动崩溃上传。
- 受限 Debug 设计状态：`REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`，接受 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、`DESIGN-RDI-DEBUG-EXISTING-TERMINAL-ONLY-REOPEN-001A3` 与 `REPAIR-DESIGN-RDI-DEBUG-CROSS-PLATFORM-TARGET-001A5`；`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式接受 A7 的运行中终端失效强退策略，A6 其余 Accepted 决定保持不变。后续 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 只接受 Windows 固定两跳正式入口的已验证实现范围；不把该局部实现扩大为完整 Debug、Diagnostics Contract、公共 API、轮转、Recovery、Linux 或 Product 完成。未来 Windows 与 Linux 共用同一 `movix --debug [PROJECT]` 开发调试入口，终端启动时调试信息留在启动命令的终端；当前只具体实现并验证 Windows 的“已打开 PowerShell/Windows Terminal 内运行”终端处理。
- Windows Debug launcher discovery 修订：历史 `DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 保留为形成决定记录；`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 正式接受其固定两跳终端发现路线。该 REVIEW 只 `REOPEN` A6 的 Windows terminal discovery 与 Win32 permission 子集，A8 的运行中终端失效立即强退策略保持不变；它 `SUPERSEDE` `AttachConsole(ATTACH_PARENT_PROCESS)` 直接父进程路线。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已验证 `IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-PARENT-CHAIN-001D7` 的固定两跳正式入口范围和普通 `movix` 回归；该实现随本次 changeset 纳入本地 `v2`，尚未发布，本登记不代表完整 Debug、Diagnostics 或 Product 完成。**该固定两跳路线与 Win32 许可清单已由 `UNIFIED-MOVIX-CONSOLE-ENTRY-2026-11-30`（2026-11-30，见 §6.6 注记与 [Application Entry §3.4](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)）`SUPERSEDE`：唯一 `movix` 改为 console script，Debug 只使用继承的可写标准流，否则 Qt 前 fail-closed。** native launcher 与 Linux Debug 继续 `DEFERRED`，不建立 ADR。
- Diagnostics 详细度政策：`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted` 锁定首版生产收录为固定最小、结构化且经脱敏的集合；不提供用户日志级别配置。`REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted`（FDL-03）只重开 001E2、`RDI-REQ-074`–`079` 与 `RDI-SC-037`–`041` 中“Debug 只能增强同一已接纳事件、仅完整路径和过滤 stack”的字段限定，并以 §12.2 的单一 application-private typed observation、单一过滤管线和四种 sink profile 取代它。它不增加普通文件日志、目录、保留、轮转、日志级别、第二命令或网络发送，也不代表 Local Diagnostics 产品闭环完成。
- Local Diagnostics 实现复审：`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 只接受随本次 changeset 纳入本地 `v2` 的 lifecycle/fatal-only foundation、Windows local file policy 与唯一 Qt fatal composition；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted` 又只接受既有 lifecycle/fatal 已成为 application-private canonical observation 的真实生产 consumer，以及未知 fatal 的独立 Debug 技术投影；`REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted` 再接受 Media 私有 structured `LogRecord` adapter、四类 Media 异常接线与四处 raw bypass 原子删除。三项登记均不把局部实现扩大为完整 typed domain/Workspace/Preview/Export adapter、完整 RDI 场景或 Diagnostics Product 完成。

### 2.1 目标

1. 让用户能预测异常退出后会看到什么、能恢复什么，以及原工程为何安全；
2. 把 recovery 与 Save、Recent、标签集合恢复、Undo history、任务恢复清楚分开；
3. 为快照触发、保留、清理、预算、日志轮转和路径脱敏提供可量化选择；
4. 定义发现、审阅、Recover、Discard、清理、本地 Diagnostics、复制摘要和打开日志目录的用户行为；
5. 覆盖多标签、损坏候选、磁盘/权限/清理失败、路径隐私、键盘和辅助技术；
6. 保持所有诊断数据默认本地，任何未来分享都必须另有明确范围和用户动作。

### 2.2 非目标

- 不设计模块 owner、线程、worker、timer、调度算法、后台队列或 object graph；
- 不设计 recovery 文件格式、Project JSON 扩展、目录结构、文件名、数据库或 journal；
- 不设计日志框架、logger API、事件 schema、错误 DTO、公共 API 或 Contract；
- 不决定 Qt 控件、dialog 对象、QAction、composition 或平台系统 API；
- 不恢复上次打开的标签集合，不恢复 Undo/Redo history、selection、playhead、Preview、Export、AI 或后台任务；
- 不把 recovery 变成自动 Save，不清 dirty，不覆盖原工程；
- 不建立云备份、云工程、账号、遥测、自动崩溃上传或网络发送；
- 不处理 `OPEN-041`，不开始 Interchange / Extensibility；
- 不实现代码、测试、benchmark 或真实故障注入。

### 2.3 领域和依赖边界

```text
Project / Sequence 持久内容 ──→ recovery 候选中的可恢复内容
当前标签会话与任务状态 ──────→ 不进入 recovery Project
Recent 路径历史 ─────────────→ 只用于用户再次 Open
标签集合恢复 ────────────────→ 第一代不提供
本地运行事实/稳定错误 ───────→ Diagnostics 与日志
Delivery 近期摘要/report ────→ 继续由 Delivery 拥有
proxy/cache ─────────────────→ 继续由 Performance/Media 拥有
```

本文只规定用户可观察行为和验收边界。未来 Architecture / Contract 必须分别固定 recovery、日志、诊断的 owner、状态、错误、存储和平台适配；不得污染 `movix.core`，也不得让日志或 recovery 成为第二份 Project truth。

## 3. 不得破坏的不变量

1. Core Project 仍是工程真相；recovery 副本、候选索引、日志和诊断都不是 Project truth。
2. Recovery 只包含已经定义为可持久化的 Project / Sequence 内容；新增专业内容只有先成为正式持久语义后才可进入快照。
3. selection、focus、playhead、scroll/zoom、history、dirty boolean、Preview/Export/AI 任务和未接受候选不进入恢复工程内容。
4. Recovery 写入不改变当前 Project、history、dirty 或最近成功 Save 基线。
5. Recover 不覆盖原工程；结果以新的 dirty 标签打开、history 为空，并显示来源与快照时间。
6. Recovery、Recent Projects 和恢复上次标签集合是三种能力；第一代不自动恢复标签集合。
7. 损坏、过期、不可读或来源不可用候选不得阻止 Welcome、普通 Open、Recent 或其他候选。
8. 正常 Save、Save As、Close、Discard 和 Exit 继续服从既有原子性、多标签隔离和失败不破坏规则。
9. Recovery 和日志清理只触及 Movix 能准确证明拥有的数据，不删除 Project、原媒体、用户输出、显式保存 report、proxy 或普通 cache。
10. 磁盘不足、权限失败或清理失败不伪装成功，不降低 Project 正确性，不破坏原文件。
11. 日志和诊断不成为 Project 字段、history、dirty、媒体接受或任务恢复依据。
12. 默认诊断和日志不包含媒体内容、完整 Project、未经确认的完整本地路径或未接受 AI 候选。
13. 默认不静默上传媒体、Project、日志、诊断、错误摘要或遥测。
14. 多标签候选、错误、日志摘要和恢复动作保持工程归属，A 的结果不得改投 B。
15. 键盘、焦点、非颜色表达、Windows 真实窗口和关键辅助技术路径继承 Commands 基线。

## 4. 概念边界

| 能力 | 保存什么 | 重启后作用 | 是否改变 dirty | 用户动作 |
| --- | --- | --- | --- | --- |
| Save / Save As | 正式 Project / Sequence 持久内容 | 普通 Open 得到已保存工程 | 成功后更新保存基线并可清 dirty | 明确 Save 或 Save As |
| Recovery | 异常退出保护用的持久内容快照与最小来源索引 | 用户审阅后 Recover 为新 dirty 标签 | 写快照不改变；Recover 后为 dirty | Recover / Discard / Details |
| Recent Projects | 最近工程路径历史 | 复用普通 Open | 否 | 用户选择 Recent 项 |
| 标签集合恢复 | 上次打开哪些标签及前台标签 | 第一代不提供 | 不适用 | 无入口 |
| Undo/Redo history | 当前标签会话历史 | 关闭或重启后为空 | history 结果可能影响 dirty | 当前会话 Undo/Redo |
| 任务恢复 | Preview/Export/AI/background 请求与进度 | 第一代不恢复中断任务 | 否 | 重新发起合法任务 |
| Delivery 近期摘要 | 最多 20 项、最长 30 天的终态摘要 | 找回近期结果，不继续任务 | 否 | 查看或手动清摘要 |
| 显式完整 report | 用户选择保存的任务报告 | 作为用户文件独立保留 | 否 | 用户明确保存/删除 |
| 日志与 Diagnostics | 本地运行事实、稳定错误和受限环境信息 | 本地排查，不恢复工程或任务 | 否 | 查看、复制摘要、打开目录、清理 |

## 5. Recovery 详细要求

### 5.1 内容、身份与状态

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-001` | Recovery 快照只能包含当前标签在触发时可持久化的 Project / Sequence 内容；会话状态、任务、history、dirty boolean 和未接受 AI 候选必须排除。 |
| `RDI-REQ-002` | New 成功前不创建标签，也不形成 recovery 候选；New 成功后已经存在规范 `.movix` 目标并以 clean 标签打开。之后发生持久编辑而 dirty 时，按普通已保存来源工程进入 Recovery 保护；产品不建立 Untitled 或未命名 Project 入口。 |
| `RDI-REQ-003` | 已成功 Save 后继续 dirty 的候选显示当前来源工程、来源路径的脱敏表达、最近成功保存时间/基线关系和快照时间；用户能理解候选是否比已保存文件更新。 |
| `RDI-REQ-004` | Save 或 Save As 失败不删除已有候选，不把失败目标当作成功保存基线；候选继续关联失败前仍有效的来源与最近成功 Save。 |
| `RDI-REQ-005` | 同一来源工程可有多个候选；同名工程、不同路径、路径移动/缺失和 Save As 前后来源通过路径消歧、来源种类、快照时间及保存关系区分，不只靠 Project 名称或实体 ID。 |
| `RDI-REQ-006` | 候选至少区分 usable、writing/not complete、corrupt、unreadable/permission denied、expired、source missing 和 superseded by successful save 中适用状态；状态含文字和可用动作。 |
| `RDI-REQ-007` | 部分写入、损坏或不可读文件不能成为 usable；外部删除后索引不得冒充候选仍存在。一个坏候选不阻止其他候选或普通 Open。 |
| `RDI-REQ-008` | 候选索引中的来源、时间、关系和占用是 recovery 管理信息，不进入 Recover 后的 Project 内容，也不创建 Project 字段合同。 |

### 5.2 触发、节流与多标签

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-009` | 只有可持久 Project 内容相对最近成功 Save 基线为 dirty 时才建立周期候选；单纯 selection、playhead、焦点、滚动、播放或任务进度不触发快照。 |
| `RDI-REQ-010` | `OPEN-013-C` 锁定首次 dirty 后 2 分钟内形成 usable 候选，持续 dirty 时每 5 分钟形成新的 usable 候选；Import、AI Accept、大批量删除、轨道结构变化等重要持久 mutation 结束并安静 30 秒后可提前形成候选，普通成功候选至少间隔 2 分钟。 |
| `RDI-REQ-011` | 高频编辑必须合并保护，不为每次键盘重复、drag update 或单个细碎 mutation 各写一份；达到所选最长保护边界时仍须产生反映最新完整 Project 的候选或诚实失败。 |
| `RDI-REQ-012` | 多个 dirty 标签分别计算保护资格，后台标签不因未选中、播放其他标签或存在长任务而永久失去候选；每个结果严格归属原标签。 |
| `RDI-REQ-013` | Save/Saving、Save As、播放、Export/AI/proxy 长任务和正常 Exit 不延长 2 分钟/5 分钟目标边界。应用失焦或系统休眠前，存在未覆盖修改且距上一成功候选至少 60 秒时可以尽力补拍；这是普通 2 分钟成功候选最小间隔的明确安全例外，不是新的普通周期。 |
| `RDI-REQ-014` | 2 分钟或 5 分钟目标边界到达时若尚未成功形成 usable 候选，立即在所属标签显示“恢复保护未更新”、最后成功候选时间、影响和 Retry/检查空间动作；不得静默增加 30 秒宽限。目录、权限、空间或系统故障不改变 Project 编辑和普通 Save 正确性。 |

### 5.3 保留、预算和清理

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-015` | `OPEN-013-R` 锁定每工程最多 8 个候选、全局最多 80 个、最长 30 天、总预算 2 GiB，安全空闲空间为 `max(10 GiB, recovery 卷容量 5%)`；任一边界先到即触发清理。 |
| `RDI-REQ-016` | Recovery 预算与普通 cache、proxy、Delivery 临时数据、日志和用户显式 report 分开显示、分开计量、分开清理；一类空间不足不授权越权删除另一类。 |
| `RDI-REQ-017` | 自动清理顺序固定为：Movix 准确拥有的 partial 文件和用户在 Discard 时已明确选择删除的项；已过期且不是最后 usable 候选的项；已被成功 Save 覆盖且超过生命周期保留窗的项；同工程最旧非保护候选；全局最旧非保护候选。选择“保留最新候选7天”的已放弃编辑按生命周期保护，不被第一步误删。 |
| `RDI-REQ-018` | 自动清理不得仅因名称、路径片段或旧索引扩大范围，也不得悄悄删除某个尚未解决来源的最后一个 usable 候选；如果全为受保护候选，则停止新快照并提示用户审阅。 |
| `RDI-REQ-019` | 用户可清理单候选、单工程或全部 recovery；确认前显示候选数、预计释放量、受保护/排除项和清理后下次启动会看到什么。 |
| `RDI-REQ-020` | 占用或释放估计未知时明确显示“未知”，不得伪造精确值；外部删除、路径不可用、权限变化和部分清理分别显示已删除、未删除、缺失和失败项。 |
| `RDI-REQ-021` | 空间跌破所选安全余量时，先停止新 recovery 写入并按获选顺序清理可清项；不能满足安全余量时保持最后成功候选和 Project 正确性，显示保护降级而不是反复写失败。 |

### 5.4 Save、Close、Discard 和候选生命周期

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-022` | `OPEN-013-L` 锁定 Save/Save As 成功后只保留最新一个已被新保存基线覆盖的候选 7 天，并归入“已保存安全副本”；正常 clean Close 后仍可在该分组找到。明确 Discard 时用户必须在“删除本标签 recovery”和“保留最新候选 7 天”之间明确选择，且不预选危险删除。 |
| `RDI-REQ-023` | 普通 Save 只有在成功 publication 且候选内容已被证明包含于新保存基线时，才能按所选政策标记 superseded 或清理；Save 失败保持所有仍有价值候选。 |
| `RDI-REQ-024` | Save 成功后继续编辑形成的新候选必须与新保存基线关联；异常退出后用户能区分“保存前旧候选”和“保存后未保存编辑”。 |
| `RDI-REQ-025` | Save As 成功后同一标签切换新路径；候选保留来源历史并把后续候选关联新路径，不能把旧路径和新路径误认为两个可互相覆盖的工程。 |
| `RDI-REQ-026` | 正常 clean Close 不得因遗留候选重新把 clean 工程显示成 dirty；如果政策保留安全副本，它必须标为已由成功 Save 覆盖，而不是异常未保存工作。 |
| `RDI-REQ-027` | 明确 Discard 选择保留后，候选在“你曾明确放弃的编辑”分组显示且不自动打开；选择删除后不再显示。不可逆删除必须单独说明范围，危险动作无默认焦点且忽略按键自动重复；不得扩大为删除其他标签候选。 |

### 5.5 启动发现、审阅和 Recover

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-028` | Welcome 提供独立 Recovery 入口，与 Recent 和 Open 使用不同名称、分组和说明；应用不自动打开、自动覆盖或自动选择候选。 |
| `RDI-REQ-029` | 候选按来源工程分组，组内默认按快照时间从新到旧排序；多个工程默认按各组最新候选时间从新到旧排序。排序不能把 A 的候选归入 B。 |
| `RDI-REQ-030` | 列表最少显示规范来源工程的显示名、必要父目录尾部或等价来源消歧、快照本地时间与时区、相对最近成功 Save 的关系、状态、估计大小和可用动作；不存在未首存或未命名工程候选。 |
| `RDI-REQ-031` | Details 显示可理解的来源、时间、应用/格式兼容状态、保存基线关系、路径可用性、损坏/权限/过期原因和清理影响；不要求用户阅读 traceback、DTO 或 schema。 |
| `RDI-REQ-032` | 首版只需最小内容摘要，例如 Project/Sequence 名称、持久对象计数和节目时长等已可安全取得的信息；不要求视觉 Timeline 预览、逐字段 diff 或打开部分 Project。未知信息显示未知。 |
| `RDI-REQ-033` | Recover 只接受完整、可读、兼容且当前仍 usable 的候选；成功后创建新 dirty Recovered 标签、history 为空、selection/playhead按普通打开初始规则开始，并显示原文件未被覆盖。 |
| `RDI-REQ-034` | Recovered 标签的第一次普通 Save 路由到 Save As 或等价的明确新目标保护；用户可在明确选择和独立覆盖确认后保存，不能默认写回来源路径。 |
| `RDI-REQ-035` | Discard 单候选、单工程或全部候选必须明确范围；损坏候选仍可查看 Details 和放弃。清理失败保留未删除项并允许 Retry，不阻止 Welcome/Recent/Open。 |

## 6. Diagnostics 与日志详细要求

### 6.1 本地只读 Diagnostics 产品面

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-036` | Diagnostics 是本地只读产品面，不修改 Project、history、dirty、媒体状态、任务状态或恢复资格。 |
| `RDI-REQ-037` | 默认显示应用版本/build、OS/平台描述、已声明 runtime/provider 与 capability 状态、稳定错误类别、当前或近期相关任务摘要，以及必要的 recovery/log/disk/path 可用状态。 |
| `RDI-REQ-038` | “近期任务摘要”只链接或投影 Delivery 已拥有的最多20项/最长30天终态摘要；Diagnostics 不扩张它的期限、字段，不把它变成通用日志或任务恢复。 |
| `RDI-REQ-039` | 错误 Details 先显示发生事项、影响范围、Project 是否变化、稳定类别和恢复动作；完整日志是更深的本地时间序列，不要求普通用户阅读 traceback 或内部对象。 |
| `RDI-REQ-040` | Copy Diagnostic Summary 复制当前可见诊断的脱敏文本：版本/平台、能力、稳定错误、相关任务/磁盘状态、时间和关联别名；不复制媒体内容、完整 Project、原始 AI 意图、未接受候选、默认完整路径或整份日志。 |
| `RDI-REQ-041` | Open Log Folder 成功只表示系统已打开准确目录；目录缺失时说明当前尚无日志并可安全建立/重试，无权限或系统打开失败时显示独立错误、可复制脱敏路径提示和 Retry，不改变原错误或任务结果。 |
| `RDI-REQ-042` | `OPEN-084` 锁定首版只提供本地只读 Diagnostics、Copy Diagnostic Summary 和 Open Log Folder；不提供 Save/Send Diagnostic Package、自动崩溃报告、自动日志上传或遥测。未来诊断包须独立评审内容、脱敏、原子本地保存、保留和分享边界。 |

### 6.2 日志保留、轮转和手动清理

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-043` | `OPEN-014-S` 锁定单日志文件 10 MiB、活动加历史总量 200 MiB、最长 30 天、最多 20 个历史文件；达到单文件上限或开始新应用会话时轮转，总量、期限或历史文件数任一先到即清理最旧历史。 |
| `RDI-REQ-044` | 当前活动日志与历史日志分开表达；活动日志达到上限时先轮转，不能因一个文件无限增长而突破总预算。应用异常退出后的残缺文件不得冒充完整历史日志。 |
| `RDI-REQ-045` | 总量、期限或历史文件数任一边界先到即清理最旧历史日志；明确损坏且由 Movix 拥有的历史也可作为不可用项清理。当前活动日志仍被会话使用时不得直接删除。 |
| `RDI-REQ-046` | 用户手动清理前看到历史数量、总占用、当前活动日志和预计释放量；操作删除历史并请求轮转活动日志。活动日志无法轮转时保留该文件、继续可行记录或诚实降级，并准确报告部分完成。 |
| `RDI-REQ-047` | 清理成功、部分失败、权限失败、文件占用和外部删除分别报告；外部删除历史日志后视为不存在，外部删除活动日志后重新建立或诚实降级，不把索引当作文件。 |
| `RDI-REQ-048` | 日志目录不可写、磁盘不足或轮转失败时，优先停止新增低价值详细记录并显示本地诊断降级；Project 编辑、Save、Recovery、Preview 和 Export 正确性不得依赖日志成功。 |
| `RDI-REQ-049` | Recovery、Delivery 近期摘要、显式完整 report、proxy/cache 和日志不得共用模糊“保留30天”政策；每类管理页和清理确认说明准确影响范围。 |

#### 6.2.1 固定最小诊断收录与详细度政策

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted` 固定首版生产文件日志的最低收录边界：每次成功建立 Diagnostics runtime 时保留一条结构化 `runtime_started` 标记，正常结束时保留一条结构化 `runtime_stopped` 标记；唯一 Qt 未捕获异常边界发生时，允许记录一次有界、脱敏的 fatal projection。除此以外，只有本节已经锁定的版本/能力、稳定类别、任务/磁盘状态和既有 owner 的受限 typed observation 可以按相同 redaction 规则进入生产 projection；这不是新增事件 schema 或泛化采集授权。所有记录继续服从本节的大小、轮转、清理和降级政策，以及 §6.3 的路径、秘密和内容限制。

这不是通用日志、任意 `logging` 文本或“调高等级即可记录更多”的入口。启动接线、终端发现、sink 内部状态、adapter/wiring trace、自由文本、原始 provider/OS 文本和未经过单一 redaction 的数据均不进入生产文件日志；现有领域 owner 的正常业务成功、内部调试或未明确接受的诊断源也不能因“支持排障”而静默扩张收录。

首版没有日志级别配置文件、设置页、环境变量、第二命令或持久化的 Debug 偏好。未来按需 support capture、诊断包、额外事件类别、较高基数 trace 或任何用户可调详细度，必须另行评审其 Product 锚点、数据类别、redaction、保留、显式用户动作和退出条件；本登记不授权这些能力。

### 6.3 隐私、路径与显式分享

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-050` | `OPEN-014-P` 锁定 Recovery 界面可显示工程显示名和必要父目录尾部；默认日志与 Copy Diagnostic Summary 使用会话内稳定别名，媒体使用扩展名加别名，输出只允许脱敏 basename，用户目录和完整父路径默认隐藏。本地 Details 可在风险说明后于当前会话主动展开完整路径和受限错误。 |
| `RDI-REQ-051` | 默认共同禁止项包括媒体字节/画面/音频、完整 Project、Project JSON 大段、未接受 AI 候选、完整 AI 意图、凭据、token、可识别 secrets、未经确认的完整本地路径和自动上传内容；凭据、token 和可识别秘密即使在本地 Details 中也必须继续剔除。 |
| `RDI-REQ-052` | 工程、媒体、输出和路径对象使用同一诊断会话内稳定别名保持可区分，例如 `Project-A`、`Media-03`、`Output-02`；别名不能成为跨工程共享身份或恢复依据。 |
| `RDI-REQ-053` | provider/OS/service 错误文本可能夹带路径、意图、凭据或敏感响应；默认只显示稳定类别与经脱敏的受限说明。本地 Details 中的“原始受限错误”也必须先完成秘密剔除和必要安全过滤，不得解释为第三方/provider 未过滤原文。 |
| `RDI-REQ-054` | 用户主动查看本地完整路径不等于授权 Copy、Save package、Send、AI 请求、遥测或任何网络传输；每个显式分享动作重新显示将包含的数据类别、路径深度和附件范围。 |
| `RDI-REQ-055` | Copy 或未来 Save/Send 前，用户能预览数据类别、工程/任务归属、是否含文件名/路径/AI意图/服务错误/Project片段，并能取消；本稿不授权未来 Send。 |
| `RDI-REQ-056` | 断网环境下手动编辑、Save、Recovery、Diagnostics、日志查看和清理保持本地可用；无网络请求、静默遥测或崩溃上传是验收底线。 |

### 6.4 键盘、无障碍与错误反馈

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-057` | Recovery 分组/列表、候选状态、Recover、Discard、Details、Diagnostics、Copy Summary、Open Log Folder 和清理确认可只用键盘到达、理解、执行、取消和恢复。 |
| `RDI-REQ-058` | Recovery 候选列表作为复合区域提供可预测内部导航；Tab/Shift+Tab 进入/退出主要控制组，不进入隐藏、disabled 或后台标签控件。 |
| `RDI-REQ-059` | Discard、清理全部候选和清理日志等危险动作无危险默认焦点，忽略按键自动重复；确认显示发起工程、对象数、预计释放和不可恢复影响。 |
| `RDI-REQ-060` | modal 绑定发起标签和一次事务；取消回发起对象，成功回结果观察区，失败回错误摘要或需修正字段。原对象失效时按 Commands 基线安全 fallback。 |
| `RDI-REQ-061` | usable、corrupt、partial、expired、permission denied、source missing、cleanup failed、disk low、logging degraded 等状态具有文字/图标形状或等价非颜色表达，不只靠颜色或 hover。 |
| `RDI-REQ-062` | 关键名称、角色、selected/enabled 状态、候选时间/关系、错误、disabled reason 和动作向所选辅助技术暴露；高频 snapshot/log progress 不连续抢读，只通知阻塞错误和关键结果。 |

### 6.5 优先级和完成声明

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-063` | `DOC-009` 与 `SET-002` 继续是 P1 / LOCKED；详细安全规则不把完整 Recovery UI 提升为 P0。 |
| `RDI-REQ-064` | `DIA-001`、`DIA-002`、`DIA-004` 继续是 P1 / LOCKED；首版 Diagnostics 深度不得被当前底层 diagnostics 字段倒推。 |
| `RDI-REQ-065` | `DIA-003` 与 `PRI-001` 继续是 P0 / LOCKED 底线，从第一条真实日志、诊断或 recovery 产品路径开始即须满足，不得延期到 P1 UI 完成后。 |
| `RDI-REQ-066` | 只有选定政策、真实产品入口、故障/隐私/键盘/辅助技术场景和人工验收全部通过后，才能声称对应 Recovery / Diagnostics 范围完成；纯 DTO、日志文件存在或 offscreen 测试不构成完成。 |

### 6.6 受限 `movix --debug` 已有终端重开决定（设计已 Accepted；统一 console 命令修订已 Accepted）

> **2026-11-30 `SUPERSEDE`（见 `UNIFIED-MOVIX-CONSOLE-ENTRY-2026-11-30` 与 [Application Entry §3.4](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)）**：唯一 `movix` 已是 console-subsystem 命令，启动终端即输出终端；本节文字中的“有效 OS handles 重绑 → 固定两跳解析 → `AttachConsole(explicit PID)`”被 `SUPERSEDE WITH 继承的可写标准流（否则 Qt 前 fail-closed）`，Win32 许可清单被收缩为空，快捷方式启动从“不受支持”变为“由平台建立控制台窗口、Movix 不接管”。A8 的运行中终端失效强退、单一 bootstrap/composition、PROJECT 语义与 Project/history/dirty/Recovery 边界不变。以下两段保留为历史理由。

本节登记 `REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`，接受 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、`DESIGN-RDI-DEBUG-EXISTING-TERMINAL-ONLY-REOPEN-001A3` 与 `REPAIR-DESIGN-RDI-DEBUG-CROSS-PLATFORM-TARGET-001A5`；并登记 `REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted`，正式接受 A7 的运行中终端失效强退策略，A6 其余 Accepted 决定保持不变。设计接受本身不授权实现；后续 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 只接受 001D7 已验证的 Windows 固定两跳正式入口实现。未来 Windows 与 Linux 共用同一 `movix --debug [PROJECT]` 开发调试入口，终端启动时调试信息留在启动命令的终端；本节当前只具体定义并已局部验证 Windows：开发者从已打开的 PowerShell 或 Windows Terminal 执行该命令，bootstrap 先复用已有可写 stdout/stderr，否则按 001D6R 固定顺序解析并显式附着 terminal PID，再重新验证和重绑两条流，仍不能建立时在 Qt 前非零退出。快捷方式、资源管理器和其他无终端 Debug 启动在当前 Windows 具体范围内不受支持。Linux Debug 的具体成功、失败、平台调用和测试验收 `DEFERRED` 到未来 Linux 平台门。本节显式 `REOPEN` 001A2 的 `FreeConsole`、`AllocConsole`、新建 Debug 控制台和三阶段流程，并 `SUPERSEDE` 为上述当前 Windows 处理；A7 的强退策略现由 A8 Accepted 正式登记：Debug 运行期间确认启动终端不能继续输出时立即强制结束整个 Debug 进程。该强退不是正常 Close/Exit：不弹确认、不等待 Workspace/任务/Export、不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery；未保存内容可能丢失，只保留此前已存在的 Recovery 快照。失效后不得继续运行、重附着、创建终端或窗口、文件 fallback 或静默降级。普通日志降级仍不影响 Project、Save、Recovery、Preview 或 Export；强退只适用于显式 `--debug` 的终端生命线。Linux 复用同一命令和强退结果，但检测机制与验收仍 `DEFERRED` 到未来 Linux 平台门。本节只锁定用户结果和进程入口边界，不建立通用 Diagnostics 事件、日志 API、轮转实现、Recovery 或公共 API。本节的历史 Product 基线仍由前述 `OPEN-014` / `OPEN-084` 结果拥有。

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-067` | 正式产品命令为唯一的 `movix [--debug] [PROJECT]`；`--debug` 是现有 `movix [PROJECT]` 的单次开发环境 profile，不是第二命令、第二产品入口、环境变量开关或 fallback。同一 `movix` 命令还承载无界面 CLI 与本地 MCP 子命令（见 [Headless Automation](../app/HEADLESS_AUTOMATION_CLI_MCP_V0_1.md)），`--` 之后的 token 一律不是命令。未提供 `--debug` 时，普通 `movix` 的全部既有出口语义保持不变。 |
| `RDI-REQ-068` | `--debug` 不持久化为设置，不写入 Project、history、dirty、最近工程或其他业务状态；一次进程结束后 profile 消失，Debug 不能被解释为产品用户偏好。 |
| `RDI-REQ-069` | Debug 启动必须先由唯一 Qt-free bootstrap 解析 argv、确认 stdout/stderr 的 Debug terminal effect，再延迟加载并委托既有唯一 Qt composition root；Qt 导入前不得创建 QApplication、Workspace、Window、Router 或 event loop，且不得形成第二启动路线。 |
| `RDI-REQ-070` | Windows Debug 只允许 Python 标准库完成终端 effect：仅使用启动进程已继承的 `sys.stdout`/`sys.stderr` 及其可写性确认，不使用 `ctypes`、不调用任何 Win32 控制台/进程 API。明确禁止 `AttachConsole`、`FreeConsole`、`AllocConsole`、`GetStdHandle`/`SetStdHandle`、`GetConsoleMode`、进程快照与 `OpenProcess`、第三方 Windows 包、任何 HWND/DWM/Workspace/窗口逻辑、注册表、文件或日志 fallback、环境变量开关、任意祖先遍历、完整路径/命令行/任意进程内容读取。 |
| `RDI-REQ-071` | Windows Debug 的失败优先级固定为：继承的可写 `sys.stdout`/`sys.stderr` -> 否则立即在 Qt 导入前以非零 program failure fail-closed。没有父终端发现、句柄重绑或 `AttachConsole` 阶段；不分离当前控制台、不创建新控制台或窗口、不静默继续成“假 Debug”，也不得进入 Qt、Workspace 或 event loop。 |
| `RDI-REQ-072` | Debug 的未来产品目标是 Windows 与 Linux 共用同一 `movix --debug [PROJECT]` 开发入口，且调试信息留在启动命令的终端。唯一的 `movix` 是 console-subsystem 命令：在已打开的 PowerShell 或 Windows Terminal 内执行时 shell 等待进程结束、stdout/stderr 被继承；从快捷方式或资源管理器启动时由平台为该命令继承或建立控制台窗口，Movix 不调用任何控制台 API 去附着、创建、隐藏或接管它。Linux Debug 的具体成功、失败与测试验收明确 `DEFERRED` 到未来 Linux 平台门。 |
| `RDI-REQ-073` | Debug terminal effect 成功后，产品必须进入与普通 `movix` 相同的 QApplication、WorkspaceWindow、Workspace、Router、New/Open、Close、Exit 和 event-loop 生命周期；PROJECT 的既有存在/缺失路径语义不变，且全程只有一个 composition root、一个 QApplication、一个 Window、一个 Workspace、一个 Router 和一个 event loop。 |
| `RDI-REQ-074` | Debug 下的 failed、rejected、degraded 结果进入一个 application-private canonical typed observation；原领域继续拥有错误、身份和用户结果，`movix.app` 是唯一 runtime、分类/过滤和 sink owner。file log、Diagnostics View/Details 与 Copy Summary 只得到各自稳定、产品安全的投影；同一 observation 的独立 Debug terminal profile 才可取得经同一过滤管线准许的技术字段，终端不是业务状态、Project 或 UI 文本真相。 |
| `RDI-REQ-075` | 后续 Diagnostics observation（包括 Media worker、delivery construction、continuation 与 batch continuation 异常）进入同一 canonical 输入和过滤管线；它们的业务 delivery、取消、stale、closed、owner revision、subscriber release 与终态不重投/不复活语义仍由原领域拥有。Debug 运行期间持续确认终端生命线；确认启动终端不能继续输出后立即强制结束整个 Debug 进程，不等待或调用 Workspace/任务/Export 的正常关闭，不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery。 |
| `RDI-REQ-076` | 未知 Qt callback 或其他未知程序异常保持未知分类，并经同一 canonical 输入与过滤管线得到一次有界投影；终端仍可写时 Debug 可显示准许的异常链和过滤 traceback metadata，之后终止进程。终端生命线确认失败时同样立即强制结束整个 Debug 进程，不继续 event loop，不等待正常 Close/Exit，不把该终止映射为业务 rejection 或 `Workspace CLOSED`，也不得由 bootstrap 另建万能异常层。 |
| `RDI-REQ-077` | Debug terminal effect 只拥有继承标准流的可写性检测、终端生命线失效强退，以及作为 `movix.app` runtime 的独立 terminal sink profile；不拥有日志、错误、Project、路径、Window、Workspace、Router、history、dirty、任务或生命周期真相。强退不得调用正常 Workspace close 或改变任何领域 owner；失效后不得继续运行、重附着、创建终端或窗口、file fallback 或静默降级。 |
| `RDI-REQ-078` | Debug terminal 可显示完整 exception chain（cause/context）、经安全处理的 traceback frame metadata（模块、函数、完整本机文件路径和行号）、owner-issued origin/correlation、operation/task/job/tab/session/revision/generation、phase/lifecycle/capability/duration 与稳定 OS/backend code。它不得显示 frame locals、source line、原始 `repr`/`args`/`notes`、secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文或未经安全处理的 provider/OS 原文。未降阶的完整本机路径只在 Debug profile 准许；001F7 已授权的 Details 过滤本机路径保持其既有产品边界且不因此扩张，file/Copy 仍禁止路径。任一硬性资源上限触发时必须显式标记截断，不得静默省略。Debug 不自动持久化、复制、上传或遥测任何终端、错误、诊断或工程内容。 |
| `RDI-REQ-079` | 产品 file log 仍服从既有 `10 MiB` 活动文件、`200 MiB` 活动加历史、`30天`、`20个历史` 和脱敏政策；Debug 是独立 terminal sink profile，既不复用 file log、View/Details 或 Copy 文本，也不复制、放宽或重定义 `OPEN-014` 的来源、保留或写入者。普通 logging degraded 继续不改变 Project、Save、Recovery、Preview 或 Export 的业务正确性；只有显式 `--debug` 的终端生命线确认失败才适用 RDI-REQ-075–077 的立即进程强退。 |

001E2 不重开 A6/A8。其旧有“只将同一已接纳且已 redaction 的事件投影到终端，并仅增加本机路径/过滤栈”的字段限制，已由 §12.2 的 001F8 `REOPEN` 后 `SUPERSEDE`；001E2 的固定最小 file admission、大小、保留、轮转、唯一 writer 与目录结果保持不变。显式 `--debug` 的 terminal projection 不回灌生产日志，普通模式与普通 logging degraded 的业务语义保持不变。

`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式收口 A7：Debug 启动成功后的 stdout/stderr 写入失效策略为运行期间持续确认启动终端可继续输出；一旦确认不能继续输出，立即强制结束整个 Debug 进程。该路径不是正常关闭：不弹 Save/Close/Exit 确认，不等待 Workspace、任务或 Export，不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery，未保存内容可能丢失，只保留此前已存在的 Recovery 快照。终端失效后不得继续运行、重附着、创建终端或窗口、文件 fallback 或静默降级。普通日志降级仍按 `RDI-REQ-079` 工作，不影响 Project、Save、Recovery、Preview 或 Export；强退只属于显式 `--debug` 的终端生命线。未来 Linux 使用同一命令和同一强退结果，但检测机制与验收继续 `DEFERRED` 到 Linux 平台门。该 Accepted 仍不定义 Diagnostics Contract 的事件 schema、过滤、sink API 或实现，不把 terminal effect 变成 Workspace/lifecycle owner。

`REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 正式登记 Windows launcher discovery 修订：保留 `DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 历史；只 `REOPEN` A6 的 Windows terminal discovery 与 Win32 permission 子集，A8 保持不变；`SUPERSEDE AttachConsole(ATTACH_PARENT_PROCESS) 直接父进程路线 WITH 固定两跳解析和 explicit terminal PID attach`。固定顺序为“可写 Python 流 -> 有效 OS console handles -> 固定两跳解析 -> `AttachConsole(explicit terminal PID)` -> 重新验证和重绑两条流”。固定两跳仅为当前 Python -> 直接父 `movix.exe` -> launcher 直接父进程；只验证 launcher basename、两条父子关系及 `terminal <= launcher <= Python` 创建时间，不读完整路径、命令行或任意进程内容。`CreateToolhelp32Snapshot`、`Process32FirstW`、`Process32NextW`、`OpenProcess`、`GetProcessTimes`、`CloseHandle` 是新增许可的完整集合，`OpenProcess` 只允许 `PROCESS_QUERY_LIMITED_INFORMATION`；snapshot 和三进程元数据只在内存中瞬时使用，不写日志、Diagnostics、Project、文件或终端。目标进程 handle 保持到显式 `AttachConsole` 调用完成后再关闭，但不宣称完全消除竞态。native launcher 与 Linux 继续 `DEFERRED`，不建立 ADR。该路线的 001D7 实现与正式 `movix --debug` / 普通 `movix` 人工 smoke 已由 `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 定向接受，但不代表其余 RDI 场景或 Product 完成。**该段全部路线已由 `UNIFIED-MOVIX-CONSOLE-ENTRY-2026-11-30` `SUPERSEDE`（见本节开头注记）：唯一 `movix` 改为 console script 后只需继承可写流，固定两跳、句柄重绑与 Win32 许可清单均已删除。**

这组受限决定的正常、启动失败、降级和隐私闭环只由本节要求与第 8 节新增场景共同验收。它不改变 122 项 R0 Requirement、DIA 行、OPEN ID、全局稳定决定数量或当前待决集合。

## 7. 已锁定决定与 A/B/C 历史取舍

以下方案均服从第3节不变量。`OPEN-013` 已复合锁定 `C-B / R-B / L-B`，`OPEN-014` 已复合锁定 `S-B / P-B`，`OPEN-084` 已锁定方案 A。A/B/C 全部保留用于说明首版取舍；标为“历史未选”的方案不构成并行政策或验收替代路径。`OPEN-013-C/R/L` 与 `OPEN-014-S/P` 只是内部子轴，不计稳定 ID。

### 7.1 `OPEN-013-C`：Recovery 触发与频率

#### 方案 A：低写入频率（历史未选）

- **用户会看到什么**：首次持久内容变 dirty 后 5 分钟内建立首个候选；保持 dirty 时每 10 分钟建立一次。重要持久 mutation 后若 60 秒无新 mutation，且距上次成功候选至少 5 分钟，再建立候选。
- **能恢复什么与频率**：最多可能丢失异常退出前约 10 分钟编辑；New 成功后已具有规范目标的工程、Save 失败和后台 dirty 标签使用同一边界。到期仍未形成 usable 候选即显示保护未更新，不增加隐性宽限。
- **Save/Close/Discard 例子**：Save 期间到期不改变 Save；Save 失败后保留旧候选并在下一个合法触发点补新候选。正常 Close/Discard 的去留由生命周期轴决定。
- **长任务与系统状态**：播放、Export/AI/proxy 和后台标签不取消周期资格；应用失焦或系统休眠前若 dirty 且距最后候选已满 5 分钟，做一次尽力候选。正常 Exit 不因未到期强制新增。
- **磁盘/损坏结果**：失败只提示保护时间较旧，不阻塞编辑/Save；损坏候选不计为成功触发。
- **隐私影响**：写入次数最少，本地残留时间点最稀疏；内容边界与其他方案相同。
- **首版实现与验收矩阵**：验收 5 分钟首份、10 分钟周期、60 秒 quiet、5 分钟最小间隔、多标签和失焦/休眠边界；不规定 timer、worker 或线程。
- **未覆盖限制与后续**：高价值短编辑可能在首份前丢失；未来可在不改文件格式的前提下缩短时间。

#### 方案 B：平衡混合触发（已选择）

- **用户会看到什么**：首次 dirty 后 2 分钟内形成首个 usable 候选；保持 dirty 时每 5 分钟形成新的 usable 候选。Import、AI Accept、大批量删除、轨道结构变化等重要持久 mutation 结束并安静 30 秒后可提前形成候选，但普通成功候选至少间隔 2 分钟。
- **能恢复什么与频率**：常规最长保护窗口约 5 分钟，重要批量变化通常约 30 秒 quiet 后受保护；候选始终是触发时的完整持久 Project，而非单个操作 journal。
- **Save/Close/Discard 例子**：Save 成功后触发基线重置并服从生命周期轴；Save 失败不删除候选，若最后候选早于 2 分钟前则失败结束后尽快补一份。Save As 前后仍是同一标签来源链。
- **长任务与系统状态**：播放或长任务不延长 5 分钟边界；所有 dirty 标签独立保护。应用失焦或休眠前，若距最后候选至少 60 秒且有尚未覆盖 mutation，建立一次尽力候选；正常 Exit 只按明确 Save/Discard 流程处理。
- **磁盘/损坏结果**：2 分钟或 5 分钟边界到达时尚未成功形成 usable 候选，立即显示“恢复保护未更新”、最后成功候选时间和恢复动作；目录/空间恢复后重新验证并补候选，partial 不算成功。不得把承诺改成 2 分 30 秒或 5 分 30 秒。
- **隐私影响**：比 A 多保留编辑时间点，但仍只有持久 Project 内容且默认本地。
- **首版实现与验收矩阵**：验收 2 分钟首份、5 分钟周期、30 秒 quiet、2 分钟最小间隔、60 秒失焦/休眠门槛、三 dirty 标签公平性、Save 成功/失败竞态。
- **未覆盖限制与后续**：极短于 2 分钟的异常仍可能没有候选；未来可基于真实 I/O 数据调整频率，但须重审 `OPEN-013`。

#### 方案 C：高保护频率（历史未选）

- **用户会看到什么**：首次 dirty 后 30 秒内建立首个候选；保持 dirty 时每 2 分钟建立一次。重要持久 mutation 后 10 秒无新 mutation即可触发，两次成功候选至少间隔 30 秒。
- **能恢复什么与频率**：常规最长保护窗口约 2 分钟，批量操作更快受保护；高频连续编辑通过 10 秒 quiet 与 30 秒最小间隔节流。
- **Save/Close/Discard 例子**：Save 失败后最迟 30 秒门槛重新取得保护；Save 成功和正常关闭仍由生命周期轴决定，不把频繁快照当成 Save。
- **长任务与系统状态**：后台 dirty 标签、播放和长任务继续满足 2 分钟边界；失焦/休眠前只要有未覆盖 mutation且距上次成功 30 秒就尽力建立。
- **磁盘/损坏结果**：更容易遇到低速盘、权限和空间压力；失败时降级为停止新快照并告知，不允许拖慢 Project mutation 或 Save 正确性。
- **隐私影响**：本地时间点和写入次数最多，残留编辑版本更细；内容类别不扩大。
- **首版实现与验收矩阵**：验收 30 秒/2 分钟/10 秒/30 秒四个边界、快速 key repeat/drag 节流、多标签压力和磁盘降级。
- **未覆盖限制与后续**：首版 I/O、功耗和复杂工程序列化风险最高；未来降低频率会改变用户保护预期。

### 7.2 `OPEN-013-R`：候选数量、期限、预算和自动清理

所有方案都把“每工程”按可证明的来源工程链计算。无法证明同源时不合并。全局数量和预算任一先到即触发清理；最后一个 unresolved usable 候选受保护，若无法继续清理则停止新写入并提示。

#### 方案 A：紧凑保留（历史未选）

- **数字**：每工程最多 3 个；全局最多 30 个；最长 7 天；总预算 512 MiB；安全空闲为 `max(5 GiB, recovery卷容量5%)`。
- **用户会看到什么/能恢复什么**：主要覆盖最近数次异常；7 天前候选进入清理，长期未处理工程保护较弱。
- **清理顺序**：Movix partial/已明确Discard → 已过期且非最后usable → 已由成功Save覆盖 → 同工程最旧非保护 → 全局最旧非保护。
- **Save/Close/Discard 例子**：候选是否标记 superseded 或删除仍服从生命周期轴；本轴只执行数量/期限/空间限制。
- **磁盘不足/未知估计**：先清可清项；仍不足则停止新快照。未知大小时按已有最大候选大小保守估计，仍无法判断则不启动写入。
- **隐私与空间**：残留最少，适合小系统盘；大型或频繁编辑工程可用恢复深度最低。
- **首版验收**：第4个同工程候选、第31个全局候选、第8天、513 MiB和安全线分别触发同一顺序；partial cleanup逐项报告。
- **后续影响/限制**：扩大预算容易，缩回会触发大量清理；不适合依赖一周以上审阅的用户。

#### 方案 B：平衡保留（已选择）

- **数字**：每工程最多 8 个；全局最多 80 个；最长 30 天；总预算 2 GiB；安全空闲为 `max(10 GiB, recovery卷容量5%)`。
- **用户会看到什么/能恢复什么**：常见工程保留多个近期时间点，并给异常后一月内的审阅窗口；候选页显示当前使用量与四个边界。
- **清理顺序**：Movix partial/已明确Discard → 已过期且非最后usable → 已由成功Save覆盖且超过生命周期保留窗 → 同工程最旧非保护 → 全局最旧非保护。
- **Save/Close/Discard 例子**：Save 后安全副本若按生命周期轴保留，仍计入 8/80/2 GiB；用户显式保存的 Project 不计 recovery 预算。
- **磁盘不足/未知估计**：低于安全余量先停止新写入并清可清项；估计未知时允许读取现有候选但不冒险新写；全为保护项时要求用户审阅而不越权删 Project/cache/proxy/log。
- **隐私与空间**：本地版本点适中，最坏占用 2 GiB；默认不上传且不含媒体内容。
- **首版验收**：第9/81项、31天、2 GiB、安全线、外部删除、权限变化、全部受保护和部分清理矩阵完整。
- **后续影响/限制**：超大型 Project 序列化尺寸未知时 2 GiB 可能较快达到；未来可提供受控档位但不能静默提高。

#### 方案 C：深度保留（历史未选）

- **数字**：每工程最多 20 个；全局最多 200 个；最长 90 天；总预算 10 GiB；安全空闲为 `max(20 GiB, recovery卷容量10%)`。
- **用户会看到什么/能恢复什么**：可审阅更长时间和更多历史点，候选列表更依赖分组、筛选和清理说明。
- **清理顺序**：与 B 相同，但更多 superseded 候选在达到 90天/20/200/10GiB前保留。
- **Save/Close/Discard 例子**：生命周期轴保留的安全副本占用更久；明确 Discard 若选择保留，最多可持续90天。
- **磁盘不足/未知估计**：更容易触发20GiB/10%安全线；无法清理保护项时停止新快照并持续显示占用风险。
- **隐私与空间**：本地历史面最大，暴露编辑版本和工程别名的时间最长；仍无媒体内容/自动上传。
- **首版验收**：需覆盖200候选、10GiB、90天、长列表键盘/读屏、批量清理和低空间压力，矩阵最大。
- **后续影响/限制**：首版磁盘、隐私和管理复杂度最高；以后收紧会改变用户对长期恢复的预期。

### 7.3 `OPEN-013-L`：Save、正常 Close 和明确 Discard 后的生命周期

#### 方案 A：成功即清理（历史未选）

- **用户会看到什么**：Save/Save As 成功后，已被新基线完整覆盖的候选立即删除；正常 clean Close 不保留候选。明确 Discard 的确认写明“同时删除本标签全部 recovery”，完成后下次启动不再看到该候选。
- **能恢复什么**：只保护尚未成功保存、尚未 clean 关闭或尚未 Discard 的工作；无法回看已保存前的安全副本。
- **具体例子**：A在10:00有候选，10:05 Save成功，则10:00候选删除；10:06继续编辑产生新候选，崩溃后仍显示。Save失败不删。Save As成功后覆盖候选按新基线清理，旧原文件不动。
- **磁盘/损坏**：占用最低；删除失败逐项报告但不把Save改成失败。损坏候选可在Discard确认后清理。
- **隐私影响**：本地残留最少；用户误以为Discard只关标签的风险靠明确确认控制。
- **首版验收**：Save成功/失败、Save As、clean Close、Discard、Exit Discard、多标签和删除失败全部验证；不得在publication前删除。
- **未覆盖/后续**：没有“误Save后回看”安全网；以后改为保留会增加管理入口。

#### 方案 B：短期安全副本 + Discard 明确选择（已选择）

- **用户会看到什么**：Save/Save As 成功后把最新一个已覆盖候选标为“已由成功Save覆盖”，保留 7 天；正常 clean Close 后不显示异常恢复警报，但可在 Recovery 的“已保存安全副本”分组找到。Discard 时必须在“删除本标签 recovery”与“保留最新候选7天”中明确二选一，不预选危险项。
- **能恢复什么**：可在一周内回看一次保存前安全副本；明确Discard若选保留，下次启动会在“你曾明确放弃的编辑”分组看到候选，绝不自动打开。选删除则下次启动不显示。
- **具体例子**：10:00候选、10:05 Save成功，10:00最新候选保留到第7天；10:06继续编辑的新候选仍是异常恢复候选。Save失败不改变候选。Save As成功后安全副本保留原来源说明，后续候选关联新路径。
- **磁盘/损坏**：安全副本计入数量/预算并优先于未解决候选被清；删除失败不撤销Save/Close，但结果明确。低空间可在7天前清已覆盖副本，仍不得删未解决来源最后usable候选。
- **隐私影响**：比A多保留一周版本点；分组和明确Discard选择减少意外残留与意外删除。
- **首版验收**：7天、正常警报抑制、两个Discard结果、Exit逐标签选择、Save/Save As/失败、多标签和预算竞争全部覆盖。
- **未覆盖/后续**：需要“异常候选”和“已保存/已放弃安全副本”两个清楚分组；以后延长窗口须重审。

#### 方案 C：保留优先（历史未选）

- **用户会看到什么**：Save、Save As 和正常 clean Close 都不提前删除候选，全部服从所选数量/期限/预算。明确 Discard 默认仍保留最新候选，并在确认中说明下次启动仍会看到；只有另行执行 Delete Recovery 才删除。
- **能恢复什么**：最大化保留保存前和明确放弃前的内容；用户可能在正常工作后持续看到大量历史候选。
- **具体例子**：Save成功只把候选标为superseded；clean Close后仍可见；Exit Discard后下次启动显示“已放弃会话”候选。Save失败保持原状态，Save As保留完整来源链。
- **磁盘/损坏**：最依赖R轴预算；达到边界按R轴清理。损坏/过期候选仍可手动清理，部分失败保留。
- **隐私影响**：残留时间最长，明确放弃的编辑仍保留；适合恢复优先用户但需更强隐私说明。
- **首版验收**：所有Save/Close/Discard路径都须证明候选仍在、分组正确且不会冒充dirty原工程；清理矩阵最大。
- **未覆盖/后续**：用户“Discard即不要保留”的直觉可能被违背；以后改为更短保留会改变承诺。

### 7.4 `OPEN-014-S`：日志保留、大小、轮转和清理

#### 方案 A：精简日志（历史未选）

- **数字**：单文件 5 MiB；历史+活动总量 50 MiB；最长 7 天；最多 10 个历史文件。达到单文件上限或新应用会话时轮转，任一总量/期限/数量边界先到即清最旧历史。
- **用户会看到什么/能诊断什么**：适合近期单次故障，跨一周或高频错误历史较少；Diagnostics 显示当前活动文件与剩余预算。
- **手动清理**：删除全部历史并请求轮转当前活动日志；当前文件被占用时保留并报告，下一次可轮转点继续记录。
- **磁盘/失败**：接近50MiB或低空间先清历史；仍无法写则停止详细记录并显示logging degraded，不影响Project/Save/Export。
- **隐私**：残留时间和总量最低，默认脱敏仍服从P轴。
- **首版验收**：5/50MiB、7天、10历史、会话/大小轮转、占用、外部删除、部分清理和不可写目录。
- **限制/扩展**：长周期难复现故障可能缺上下文；以后扩大保留不恢复已删历史。

#### 方案 B：平衡日志（已选择）

- **数字**：单文件 10 MiB；历史+活动总量 200 MiB；最长 30 天；最多 20 个历史文件。达到单文件上限或新应用会话时轮转，任一边界先到即清最旧历史。
- **用户会看到什么/能诊断什么**：覆盖常见月内故障和多次会话，仍保持明确上限；当前与历史文件分开显示。
- **手动清理**：清历史后创建新活动日志；若当前文件占用无法轮转，则历史清理成功、当前保留并逐项报告，记录不中断或诚实降级。
- **磁盘/失败**：预算/期限清理后仍不足则停止低价值详细事件，仅保留可写的关键稳定错误；任何记录失败不改变任务结果。
- **隐私**：本地保留一个月、最多200MiB，路径和敏感数据仍由P轴最小化。
- **首版验收**：10/200MiB、30天、20历史、长运行多次轮转、当前占用、权限、外部删除与partial cleanup。
- **限制/扩展**：高频 debug 场景可能较快覆盖早期日志；未来高级诊断可临时提高级别但须另行显式授权和上限。

#### 方案 C：深度日志（历史未选）

- **数字**：单文件 25 MiB；历史+活动总量 1 GiB；最长 90 天；最多 40 个历史文件。大小或新会话轮转，任一边界先到即清最旧历史。
- **用户会看到什么/能诊断什么**：可追踪季度内少见问题与长会话，日志目录更大、清理时间更长。
- **手动清理**：与B相同，但清理摘要必须明确更大文件数和预计释放；当前日志占用失败不冒充全清。
- **磁盘/失败**：1GiB不是预分配；低空间仍优先停止日志而非删除recovery/cache/proxy/report或影响正确性。
- **隐私**：即使脱敏，长期事件关联和工程别名暴露更久；本地攻击面与审阅成本最高。
- **首版验收**：25MiB/1GiB/90天/40历史、季度边界、长列表键盘操作和大量partial cleanup。
- **限制/扩展**：首版隐私与支持成本最高；以后缩短会删除用户预期中的历史。

### 7.5 `OPEN-014-P`：路径与敏感数据默认深度

三个方案都禁止默认完整路径、完整 Project、媒体内容、未接受候选和自动上传；差异仅在本地默认可识别深度与用户主动 Details 的范围。

#### 方案 A：最强最小化（历史未选）

- **用户会看到什么**：默认日志、Diagnostics 和复制摘要只使用 `Project-A`、`Media-03`、`Output-02` 等别名、文件类型、稳定错误和粗粒度卷状态；不显示真实工程名、文件名或父目录。
- **能诊断什么**：可定位类别、时序、能力和同一对象关联；仅凭摘要难以映射到多个同类真实文件。
- **查看深度**：用户在本地 Details 对单一对象执行“显示完整本地位置”后才看到完整路径；Copy仍保持别名，需另行显式包含。
- **Save/Close/Discard/磁盘例子**：候选列表普通层用别名和来源状态；本地Details可定位源文件。清理失败显示卷和别名，不泄漏用户目录。
- **隐私**：最强；AI意图只记录类别/长度，service raw text默认不显示，Project片段只记计数。
- **首版验收**：真实工程名、媒体名、输出名、用户目录、AI意图、服务错误和Project片段逐类扫描默认输出均不可见；Details逐对象授权可见。
- **限制/扩展**：支持人员与用户对照成本最高；未来增加basename需要隐私重审。

#### 方案 B：平衡别名与本地定位（已选择）

- **用户会看到什么**：产品内 Recovery/Details 可显示用户本来就在操作的工程显示名和必要父目录消歧；默认日志与Copy使用稳定别名。媒体默认显示扩展名+别名，输出可显示脱敏basename，用户目录和完整父路径隐藏。
- **能诊断什么**：用户较容易把工程/输出与故障对应，同时复制摘要不暴露完整位置；稳定错误、provider和任务关系完整。
- **查看深度**：本地 Details 提供一次会话内的“显示本地详细信息”开关，明确列出将展开的完整路径、已经秘密剔除和安全过滤的原始受限错误，以及可能包含的文件名；关闭后恢复脱敏。凭据、token 和可识别 secrets 始终不可展开；Details 不扩大 Copy、诊断包、AI、遥测或网络权限。
- **Save/Close/Discard/磁盘例子**：Recovery列表可用工程名+父目录尾部区分，Copy变为Project-A；磁盘错误普通通知显示卷，Details显示准确目录。
- **隐私**：原始AI意图、Project片段、媒体内容、凭据和未接受候选始终不默认记录；service文本先脱敏，完整路径仅本地主动查看。
- **首版验收**：视图/日志/Copy/Details四层分别检查工程名、媒体/输出名、用户目录、路径、AI意图、service错误和Project片段；任何网络均为零。
- **限制/扩展**：需要可靠redaction与同会话别名；未来Send仍须全新授权，不能复用Details开关。

#### 方案 C：本地文件名优先（历史未选）

- **用户会看到什么**：默认本地日志允许记录工程、媒体和输出的basename，但仍不记录完整父路径或用户目录；Copy默认把basename重新替换为别名。Diagnostics视图可显示basename与卷。
- **能诊断什么**：最容易在日志中直接找到具体文件；同名文件仍用别名/序号消歧。
- **查看深度**：本地Details可批量显示本次错误相关完整路径和经警告的原始服务文本；Copy/Save前逐类别勾选且默认不含完整路径。
- **Save/Close/Discard/磁盘例子**：候选和Save关系可直接显示工程basename；清理错误日志可显示被占用日志basename，不显示用户目录。
- **隐私**：文件名本身可能含客户、人物或项目敏感信息，默认本地残留风险高于A/B；AI意图/Project内容/媒体字节仍禁止默认记录。
- **首版验收**：证明所有父路径和用户目录均被去除，Copy再次脱敏，service文本不旁路redaction；多同名文件仍可区分。
- **限制/扩展**：支持最方便但隐私成本最高；以后收紧不会移除已生成历史日志，需迁移/清理说明。

### 7.6 `OPEN-084`：首版诊断包深度

#### 方案 A：首版不提供诊断包（已选择）

- **用户会看到什么**：仅提供本地只读 Diagnostics、Copy Diagnostic Summary 和 Open Log Folder；没有 Save/Send Diagnostic Package 入口。
- **能诊断什么**：普通自助与人工选择日志足够，用户自行决定是否复制摘要或定位日志。
- **空间/保留/正常操作**：不生成新的包或额外保留副本；Save/Close/Discard/recovery不受影响。
- **磁盘/损坏/隐私**：无打包失败和重复敏感副本；日志目录失败仍按原动作报告，绝不上传。
- **首版实现与验收**：三条既有DIA路径、redaction、Open Folder失败和键盘/读屏矩阵；确认无隐藏Send/Package入口。
- **限制/扩展**：支持人员可能需要指导用户手动选择日志；未来增加包必须另审内容清单、完整性和隐私。

#### 方案 B：保存固定脱敏诊断包（历史未选）

- **用户会看到什么**：新增“Save Redacted Diagnostic Package”，提交前显示固定内容：Copy摘要、用户选择日期范围内的脱敏历史日志、manifest和排除清单；只保存到用户明确本地目标。
- **能诊断什么**：便于一次性收集一致材料，不含recovery、Project、媒体、完整路径、AI原文或完整report。
- **空间/保留/正常操作**：包是用户显式输出，不受日志/recovery自动清理；创建前显示估计大小和覆盖确认，不改变dirty。
- **磁盘/损坏/隐私**：失败不留下冒充完整的包；partial清理明确。无Send，用户之后如何分享不由Movix推定。
- **首版实现与验收**：内容manifest、日期范围、脱敏扫描、原子本地保存、覆盖/取消/权限/空间和辅助技术矩阵。
- **限制/扩展**：增加一类用户输出和敏感副本生命周期；未来自动附加材料仍需新授权。

#### 方案 C：保存用户可选深度诊断包（历史未选）

- **用户会看到什么**：在B基础上允许逐类选择日志、完整本地路径、原始受限错误、AI意图摘要或最小Project结构摘要，每项显示风险和大小；默认仍全脱敏。
- **能诊断什么**：本地支持材料最丰富，可针对复杂故障；完整Project和媒体内容仍不可选。
- **空间/保留/正常操作**：用户输出独立保留，不受自动清理；每次Save重新确认范围，不能用偏好静默复用。
- **磁盘/损坏/隐私**：选择完整路径或原始文本会生成高敏感包，必须有显著摘要；不授权Send或上传，失败保持原数据与Project不变。
- **首版实现与验收**：选项组合、redaction旁路防护、范围预览、原子保存、取消/失败、多标签归属和键盘/读屏矩阵最大。
- **限制/扩展**：首版隐私、测试和支持成本最高，容易被误当成网络发送准备；未来Send仍须独立决定。

### 7.7 权威锁定组合与理由

最终组合为 `C-B + R-B + L-B + S-B + P-B`，并由 `OPEN-084` 选择方案 A：2分钟首份/5分钟周期与重要变化30秒 quiet，在保护窗口和写入压力间较平衡；8项/工程、80项全局、30天、2GiB足以审阅常见异常而保持明确上限；保存后保留7天单一安全副本并让Discard明确选择，避免静默删除唯一版本；10MiB/文件、200MiB/30天日志足以覆盖常见支持周期；路径采用本地可定位、Copy默认脱敏；首版先交付既有DIA要求，不额外引入高敏感诊断包。

这是 `OPEN-013`、`OPEN-014` 和 `OPEN-084` 的权威产品结果。历史未选方案只解释取舍，不能被实现或验收单独启用；未来改变任一数字、生命周期或诊断包范围都需要重新进行产品评审。

## 8. 产品验收场景

所有场景只描述用户路径和可观察结果，不规定文件格式、schema、线程、timer、worker、Qt控件或平台API。场景直接使用已锁定的 2分钟/5分钟、8/80/30天/2GiB、7天安全副本、10/200MiB/30天、路径脱敏和无诊断包边界。

| 场景 ID | 用户路径 | 可观察通过条件 | 详细要求 | R0 / 稳定决定追踪 |
| --- | --- | --- | --- | --- |
| `RDI-SC-001` 首次快照 | clean工程做持久编辑 -> 等到首次dirty 2分钟边界 | 2分钟内出现完整usable候选；到期尚未成功则立即显示“恢复保护未更新”、最后成功时间和动作，无额外30秒宽限；Project/history/dirty不因快照变化 | `RDI-REQ-001`、`009`–`014` | `DOC-009`、`SET-002`、`OPEN-013` |
| `RDI-SC-002` 高频节流 | 连续drag/key repeat/多次细碎编辑超过5分钟周期 -> 停止编辑 | 不每次操作写；按30秒quiet、普通成功候选至少间隔2分钟和5分钟目标形成最新完整候选，旧partial不算成功 | `RDI-REQ-009`–`014` | `SET-002`、`PRO-001`、`OPEN-013` |
| `RDI-SC-003` 多dirty标签 | A/B同时dirty，反复切换并在A播放/运行长任务 | A/B分别在2分钟首份和5分钟周期边界内有候选，时间和错误不串标签，后台B不永久失去保护 | `RDI-REQ-012`–`014` | `NAV-004`–`006`、`DOC-009`、`OPEN-013` |
| `RDI-SC-004` Save后继续编辑 | dirty -> 候选 -> Save成功 -> 再编辑 -> 异常退出 | 保存前候选按L轴处理；新候选关联新基线；恢复页明确“保存后未保存编辑” | `RDI-REQ-003`、`023`–`026` | `DOC-003`、`DOC-009`、`SET-002` |
| `RDI-SC-005` Save失败 | dirty -> 候选 -> 注入Save权限/磁盘失败 -> 异常退出 | 旧文件、dirty和候选保持；失败目标不成为基线；可恢复最新合法候选 | `RDI-REQ-004`、`014`、`023` | `DOC-003`、`FB-003`、`PRO-001` |
| `RDI-SC-006` Save As身份 | 有旧路径候选 -> Save As成功/失败 -> 继续编辑 | 成功后同一来源链保留旧/新路径关系，后续候选关联新路径；失败不切路径或删候选 | `RDI-REQ-005`、`023`–`025` | `DOC-004`、`DOC-009`、`OPEN-013` |
| `RDI-SC-007` 正常clean关闭 | 保存成功 -> clean Close -> 重启查看Recovery | 只保留最新一个已覆盖候选7天，在“已保存安全副本”分组可找到且不冒充异常dirty工作 | `RDI-REQ-022`–`027` | `DOC-005`、`SET-002`、`OPEN-013` |
| `RDI-SC-008` 明确Discard | dirty标签Close或Exit -> Discard -> 在删除/保留7天间选择 -> 重启 | 不预选危险删除；保留则在“你曾明确放弃的编辑”分组显示且不自动打开，删除则不再显示；其他标签候选不变 | `RDI-REQ-022`、`027`、`035`、`059` | `DOC-005`、`DOC-012`、`OPEN-019`、`OPEN-013` |
| `RDI-SC-009` Welcome发现 | A/B异常退出 -> 重启 | Welcome不自动开标签；Recovery与Recent/Open分离并显示两工程分组 | `RDI-REQ-028`–`030` | `DOC-007`、`DOC-009`、`OPEN-023`、`WP-SC-014` |
| `RDI-SC-010` Recover安全 | 选usable候选 -> Recover -> 尝试普通Save | 新dirty Recovered标签、空history、原文件不变；第一次Save走新目标保护 | `RDI-REQ-031`–`034` | `DOC-009`、`SET-003`、`WP-SC-014` |
| `RDI-SC-011` 多候选审阅 | 同工程生成多候选 -> 排序 -> Details -> Discard单项 | 组内新到旧，信息最小但可区分；只删除所选项，清理结果可读 | `RDI-REQ-005`、`029`–`035` | `DOC-009`、`DIA-003`、`OPEN-013` |
| `RDI-SC-012` 坏候选隔离 | 制造partial/corrupt/expired/unreadable/source missing候选 | 各状态非颜色表达且不可误Recover；不阻止其他候选、Welcome或普通Open | `RDI-REQ-006`–`008`、`031`、`035`、`061` | `DOC-002`、`DOC-009`、`FB-002` |
| `RDI-SC-013` Recovery目录故障 | 目录无权限、卷断开、磁盘低于安全线 -> 恢复 -> Retry | 显示最后成功时间和降级；Project/Save正确；恢复后重新验证，partial不ready | `RDI-REQ-014`、`020`–`021` | `SET-002`、`FB-003`、`PRO-001` |
| `RDI-SC-014` Recovery部分清理 | 清单含可删、被占用、权限失败、外部已删项 -> 清单项/工程/全部清理 | 已删/未删/缺失/失败逐项显示，不扩大路径，不冒充全部释放 | `RDI-REQ-017`–`020`、`035` | `SET-002`、`DIA-003`、`OPEN-013` |
| `RDI-SC-015` 数量期限预算 | 分别超过每工程8个、全局80个、30天、2GiB和`max(10GiB, 5%)`安全线 | 任一边界先到即按锁定顺序清理；最后unresolved usable受保护，全保护时停止新写并提示 | `RDI-REQ-015`–`021` | `SET-002`、`OPEN-013` |
| `RDI-SC-016` 本地Diagnostics | 打开Diagnostics -> 查看版本/平台/能力/错误/任务/磁盘 | 信息用户可理解且只读；无traceback/DTO要求；任务摘要不扩张20项/30天政策 | `RDI-REQ-036`–`039` | `DIA-001`、`DIA-003`、`OPEN-079` |
| `RDI-SC-017` Copy摘要 | 对含工程、媒体、输出、AI和service错误的故障复制摘要 | 复制会话内稳定别名、媒体扩展名+别名和脱敏输出basename；无完整路径、媒体内容、Project、AI原文、未接受候选、凭据、token或secret | `RDI-REQ-040`、`050`–`055` | `DIA-002`、`DIA-003`、`PRI-001` |
| `RDI-SC-018` Open Log Folder | 分别在目录存在、尚无日志、无权限和系统打开失败时执行 | 成功打开准确目录；其他情况独立说明和Retry，不改变原任务/错误 | `RDI-REQ-041` | `DIA-002`、`FB-002` |
| `RDI-SC-019` 长期日志轮转 | 长会话与多次重启达到10MiB单文件、20个历史、200MiB总量和30天期限 | 活动/历史分开；各锁定边界先到即轮转/清最旧，总量不无限增长 | `RDI-REQ-043`–`045` | `DIA-004`、`OPEN-014` |
| `RDI-SC-020` 手动清日志 | 当前日志正在使用 -> 清历史/全部 -> 注入占用与权限失败 | 当前会话继续记录或诚实降级；partial结果准确，当前文件不被错误删除 | `RDI-REQ-045`–`048` | `DIA-004`、`FB-003`、`OPEN-014` |
| `RDI-SC-021` 日志磁盘故障 | 外部占满磁盘/删除活动日志/使目录只读 -> 编辑、Save、Export | logging degraded可见；Project编辑、Save和Export正确，恢复后日志重新建立但不伪造丢失历史 | `RDI-REQ-047`–`049` | `DIA-004`、`PRO-001`、`OPEN-014` |
| `RDI-SC-022` 敏感数据扫描 | 工程名、媒体/输出路径、AI意图、service文本、Project片段、凭据、token和secret分别含唯一敏感标记 | 日志/视图/Copy/Details各层严格符合锁定P轴；凭据、token和可识别秘密即使在Details也被剔除，禁止项无旁路 | `RDI-REQ-050`–`055` | `DIA-003`、`PRI-001`、`AI-007` |
| `RDI-SC-023` 本地Details非授权 | 用户主动显示完整路径 -> 随后Copy、AI请求或未来分享预览 | 本地显示不扩大Copy/网络授权；新动作重新显示范围，未确认不发送 | `RDI-REQ-053`–`056` | `DIA-003`、`PRI-001`、`OPEN-002` |
| `RDI-SC-024` 断网本地闭环 | 断网启动 -> 编辑 -> Save -> 生成/Recover候选 -> Diagnostics/日志清理 | 已声明本地能力正常，无静默上传/遥测/崩溃发送 | `RDI-REQ-014`、`033`、`036`、`048`、`056` | `PRI-001`、`AI-007`、`REL-003` |
| `RDI-SC-025` 键盘Recovery | 鼠标断开 -> Welcome Recovery -> 分组/候选/Details -> Recover/Discard取消 | 全程可到达理解；危险动作不因默认焦点/重复提交；焦点安全恢复 | `RDI-REQ-057`–`060` | `CMD-004`、`VIS-004`、`OPEN-011` |
| `RDI-SC-026` 辅助技术状态 | NVDA详细路径/Narrator smoke读取候选、状态、时间、动作、错误和禁用原因 | 名称/角色/状态/值可读，损坏/过期/失败不只靠颜色，高频进度不抢读 | `RDI-REQ-061`–`062`、`066` | `CMD-004`、`VIS-004`、`OPEN-011`、`OPEN-083` |
| `RDI-SC-027` 多标签错误归属 | A recovery失败、B日志清理失败，切到C继续编辑 | 通知带工程/范围且不夺焦点；Details不改投C；C命令和Project不受影响 | `RDI-REQ-012`、`035`、`047`、`060` | `NAV-004`–`006`、`FB-004` |
| `RDI-SC-028` 数据清理互不越权 | 同时存在recovery、日志、cache、proxy、近期摘要、完整report和active Delivery temp -> 分别清理 | 每次只删准确拥有范围；其他六类、Project、媒体和输出保持 | `RDI-REQ-016`–`020`、`049` | `DIA-004`、`OPEN-076`、`OPEN-079`、`PRO-002` |
| `RDI-SC-029` New工程Recovery | New成功前取消/失败 -> 再成功创建规范`.movix` clean标签 -> 持久编辑变dirty -> 到2分钟触发点 -> 异常退出 -> Recover | New成功前无标签和候选；成功后按普通已保存来源工程保护；Recover为dirty空history新标签且原文件不变，不出现Untitled/未命名入口 | `RDI-REQ-002`、`010`、`030`、`033`–`034` | `DOC-001`、`DOC-009`、`SET-002` |
| `RDI-SC-030` 首版无诊断包 | 检查Diagnostics、Copy Summary与Open Log Folder，再检查Save/Send Package、自动崩溃报告、自动上传和遥测入口 | 前三项本地路径存在且行为准确；后五项均无入口、无后台动作、无网络发送，不改变Project | `RDI-REQ-042`、`050`–`056` | `DIA-001`–`DIA-003`、`PRI-001`、`OPEN-084` |
| `RDI-SC-031` Windows Debug正常启动 | 在已打开的 PowerShell 或 Windows Terminal 运行 `movix --debug`，分别不带 PROJECT、带已存在 PROJECT 和带新 PROJECT | GUI 正常启动，输出留在执行命令的终端；仍是同一 Welcome/New/Open/Editor/Workspace 生命周期，普通 `movix` 语义未被改变 | `RDI-REQ-067`–`069`、`072`–`073` | [Application Entry Contract](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) |
| `RDI-SC-032` Windows既有标准流复用 | 从已打开的 PowerShell 或 Windows Terminal 运行 `movix --debug [PROJECT]` | 直接复用继承的两条流，不调用任何控制台/进程 API，不附着、不新建或隐藏控制台窗口；Qt 导入后 Debug 结果仍写入执行命令的终端 | `RDI-REQ-069`–`073` | [Application Entry Contract](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) |
| `RDI-SC-033` 终端等待与标准流继承 | 在已打开的 PowerShell 或 Windows Terminal 运行 `movix --json inspect PROJECT` 与 `movix --debug [PROJECT]` | shell 等待进程结束；stdout 只有一份 UTF-8 JSON 结果、stderr 为空、退出码为 `0`；`--debug` 下调试投影留在同一终端；仍是一个 QApplication、Window、Workspace、Router 与 event loop | `RDI-REQ-069`–`073` | [Headless Automation](../app/HEADLESS_AUTOMATION_CLI_MCP_V0_1.md) |
| `RDI-SC-034` Windows继承流不可用 | 使 `sys.stdout`/`sys.stderr` 不可写（例如已关闭的句柄）后运行 `movix --debug [PROJECT]` | Qt 导入前非零退出，不伪造 Debug 已启动；不调用 `FreeConsole`/`AllocConsole`/`AttachConsole`，不创建新控制台、窗口或文件 fallback，也不重试或降级 | `RDI-REQ-069`–`072` | [Application Entry Contract](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) |
| `RDI-SC-035` 快捷方式/无终端启动 | 从快捷方式、资源管理器或任何无继承终端的来源启动普通 `movix [PROJECT]` 与 `movix --debug [PROJECT]` | 平台为该 console-subsystem 命令建立控制台窗口；Movix 不接管它（不隐藏、不分离、不新建第二个），Debug 输出写入该窗口；不存在文件/日志 fallback 或第二入口 | `RDI-REQ-069`–`072` | [Application Entry Contract](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) |
| `RDI-SC-036` Windows许可边界 | 扫描 Debug bootstrap 的平台调用与失败分支 | 完整 allowlist 为空：bootstrap 不导入 `ctypes`、不调用 `GetStdHandle`/`GetConsoleMode`/`SetStdHandle`/`AttachConsole`/`FreeConsole`/`AllocConsole`/进程快照/`OpenProcess`，也不读完整路径或命令行；只有标准库流可写性检查 | `RDI-REQ-069`–`072`、`077` | [Application Entry Contract](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) |
| `RDI-SC-037` typed结果可见 | 在 Debug 运行中产生 UI 的 failed、rejected 或 degraded typed 结果，或在其输出前后确认启动终端失效 | 结果经 canonical typed observation 与唯一过滤管线投影：file/View/Copy 保持稳定产品摘要，Debug 独立显示准许技术字段；确认终端不能继续输出后立即强制结束整个 Debug 进程，不等待正常 Close/Exit、不伪造 `Workspace CLOSED`。原领域错误/身份和 Project 状态不被 terminal effect 接管，不抓取 Widget 文本作为错误真相。 | `RDI-REQ-074`–`077` | Local Diagnostics Runtime §25（设计 Accepted；未实现） |
| `RDI-SC-038` 诊断事件可见 | 在 Debug 运行中产生后续 typed observation，包括四类 Media 异常，或持续确认终端输出能力 | 终端仍可写时 Debug 显示同一过滤管线准许的技术投影；file/View/Copy 不获得原始异常材料。取消、stale、closed 与 late-discarded 异常不重写既有业务终态；终端失效后立即强退，不继续运行、重附着、创建终端/窗口、file fallback 或静默降级。 | `RDI-REQ-075`、`077` | Local Diagnostics Runtime §25、§27（FDL-05 Media 受限子集 Accepted；完整场景未完成） |
| `RDI-SC-039` 未知异常终止 | 触发未知 Qt callback 或其他未知程序异常，或在 Debug 运行中确认终端生命线失效 | 终端仍可写时 Debug 可显示完整 exception chain 和过滤 traceback metadata；未知分类保持不变，进程终止且 event loop 不继续。终端生命线失效时立即强制结束整个 Debug 进程，不映射为业务 rejection，不等待正常关闭，不伪造 `Workspace CLOSED`。 | `RDI-REQ-076`–`078` | Local Diagnostics Runtime §26（FDL-04 只实现未知 fatal 子集；正式入口 smoke 留 FDL-07） |
| `RDI-SC-040` Debug建立失败、运行中终端失效与日志边界 | 使已继承的 stdout/stderr 不可写；或在 Debug 运行中确认启动终端不能继续输出；或观察既有日志 logging degraded | 继承流不可写仍在 Qt 导入前非零退出，不创建控制台、窗口、file fallback 或重试，不扩大 RDI-SC-036 的空 allowlist。运行中终端失效立即强退；普通日志降级不改变保留、产品业务或四 profile 的过滤边界。 | `RDI-REQ-070`–`079` | `OPEN-014`、Local Diagnostics Runtime §25 |
| `RDI-SC-041` Debug隐私 | 以含本机路径、异常链、栈、provider/OS 原文、媒体、Project、JSON、AI原文、secret、token 与 frame locals 的故障材料运行 Debug | 只允许完整本机路径、异常链和过滤 traceback metadata，以及经验证的 owner/生命周期/能力/code 字段；禁止 frame locals、source line、原始 `repr`/`args`/`notes`、secret/token/credential/certificate、媒体内容、完整 Project/JSON、AI 原文与未经安全处理的 provider/OS 原文。超限显示截断标记；不自动持久化或上传。 | `RDI-REQ-078`–`079` | `DIA-003`、`PRI-001`、`OPEN-014` |
| `RDI-SC-042` 普通模式与唯一入口回归 | 对比 `movix [PROJECT]`、`movix --debug [PROJECT]`、`movix -- PATH` 与无界面子命令，并检查安装命令与 Qt composition | 普通模式与 `--debug` 的 Project/Window/日志行为不变；`--` 之后永不当作命令；shell 在终端启动时等待进程；只有显式 `--debug` 的终端生命线失效才立即强退。安装入口只有一个 console script `movix`（`[project.scripts]`），一个 Qt-free bootstrap 分派到一个 `movix.ui.qt.application` composition root 或 `movix.cli`，没有第二命令、第二 Window、第二 Workspace、第二 Router 或第二 event loop | `RDI-REQ-067`–`069`、`073`、`077`、`079` | [Application Entry Contract](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)、[Headless Automation](../app/HEADLESS_AUTOMATION_CLI_MCP_V0_1.md) |

## 9. R0 与稳定决定追踪

| 上位项 | 本稿覆盖 |
| --- | --- |
| `DOC-009` | §1、§4–§5、`RDI-SC-001`–`015`、`029` |
| `SET-002` | §5.2–§5.4、§7.1–§7.3、`RDI-SC-001`–`015` |
| `SET-003` | §4、§5.1、§5.5、`RDI-SC-010`、`029` |
| `DIA-001` | §6.1、`RDI-SC-016`、`030` |
| `DIA-002` | §6.1、`RDI-SC-017`–`018` |
| `DIA-003` | §3、§6.3、§7.5–§7.6、`RDI-SC-017`、`022`–`024`、`030` |
| `DIA-004` | §6.2、§7.4、`RDI-SC-019`–`021`、`028` |
| `PRI-001` | §3、§6.3、`RDI-SC-017`、`022`–`024`、`030` |
| `OPEN-013` | §5、§7.1–§7.3，复合锁定 `C-B / R-B / L-B` |
| `OPEN-014` | §6、§7.4–§7.5，复合锁定 `S-B / P-B` |
| `OPEN-084` | §6.1、§7.6、`RDI-SC-030`，首版只提供本地只读Diagnostics、Copy Summary与Open Log Folder |
| `OPEN-023` | §4、§5.5、`RDI-SC-009`，Recent/标签恢复/recovery分离 |
| `OPEN-079` | §4、§6.1–§6.2、`RDI-SC-016`、`028`，不扩张20项/30天摘要 |
| `OPEN-011`、`OPEN-080`–`083` | §6.4、`RDI-SC-025`–`026`，继承键盘/辅助技术基线 |
| 受限 Debug 入口 `REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6` / `REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8` / `REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R` / `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R` | §6.6、`RDI-REQ-067`–`079`、`RDI-SC-031`–`042`；A6 与 A8 保持 Accepted，001D6R 接受 Windows 固定两跳 discovery 与显式 terminal PID attach，并保留 001D6 的 `DECIDED` 历史；001D7R 只接受该固定两跳正式入口实现和两项人工 smoke，A8 运行中终端失效立即强退不变，未来 Windows/Linux 共用同一命令目标，Linux/native launcher 延期；不代表完整 RDI 场景、Diagnostics 或 Product 完成 |

## 10. 当前实现差距与来源关系

### 10.1 当前实现差距

- 当前代码已有 `DocumentSourceKind.RECOVERED`、recovered 标签 Save/Save As 保护基础，以及已接线的恢复保护闭环：`movix.app.project_recovery` 拥有快照调度、候选目录/manifest、保留与清理，`Workspace` 在标签提交点登记每标签 `ProjectSession`，Welcome 独立恢复分区与 Product Menu 入口提供审阅/Recover/Discard/清理，恢复结果经唯一 Router 命令打开新的 dirty 空 history 标签且不占用源路径。候选来源身份是 `RecoverySource`（`project_id` + 起始文档 kind/路径 + 可选持久链 token）：同 ID 不同来源、Save As 连续链、以及同一文档的多条恢复分支彼此隔离，满足 `RDI-REQ-005`/`018`/`025`/`027`/`029`/`RDI-SC-008`；保留规划按“已确认可用/校验延迟/来源不可用”区分，较新的损坏候选不会顶替 `RDI-REQ-018` 要求保护的最后可用副本；生命周期保留窗由 `lifecycle_time` 起算且每链保留最新一份可用安全副本；`RDI-REQ-014` 的期限降级与 120 秒写入超时分离，迟到写入按捕获时的 episode 归属。该闭环的 owner、格式、时序与保留政策由 [Project Recovery Contract](../app/PROJECT_RECOVERY_V0_3.md) 拥有，自动证据见[验收摘要](../../tests/manual_smoke/2026-10-23-project-recovery.md)；物理 Windows 窗口、真实断电与真实磁盘故障仍是环境证据。
- 当前 `MediaDiagnostic`、Project storage diagnostics、Preview/Export diagnostics 等是分散的底层诊断事实，不等于 `DIA-001/002` 的统一本地只读 Diagnostics、Copy Summary、Open Log Folder 或脱敏政策。
- 当前没有已交付的日志保留、轮转、总预算、手动清理和路径 redaction 产品闭环；底层字符串 diagnostics 不能倒推出 `OPEN-014`。
- 当前 `pyproject.toml` 已把唯一 `movix` 声明为 `[project.scripts]` 指向 `movix.application_entry:main`；bootstrap、Diagnostics runtime、redaction、file/terminal sink 和 Qt fatal bridge 已随本次 changeset 纳入本地 `v2`。`UNIFIED-MOVIX-CONSOLE-ENTRY-2026-11-30`（2026-11-30）把安装形状从 `[project.gui-scripts]` 改为 console script，使桌面启动、CLI 子命令与本地 MCP 服务共用同一命令，并 `SUPERSEDE` 固定两跳终端发现与 Win32 许可清单（详见 [Application Entry §3.4](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) 与 [Headless Automation](../app/HEADLESS_AUTOMATION_CLI_MCP_V0_1.md)）。lifecycle/fatal-only runtime、Windows file policy 和唯一 Qt fatal composition 仍由 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 接受。当前受限 Local Diagnostics view、Copy Summary、Open Log Folder 已由 001F7 接受；手动清理、typed domain adapters、stdlib logging adapter、完整 PySide6 矩阵和完整 Product 闭环仍未接受或未完成，当前尚未发布。
- v0.12 文档把 recovery/diagnostics 放在后续 v0.12.4 包络，当前 Product Menu/Toolbar 明确没有 Recovery、Diagnostics 或 Open Log Folder 入口；这与本稿“只建需求、不宣称实现”一致。
- 当前产品仍缺完整多标签 composition；因此“多个 dirty 标签独立保护”和错误归属是产品/架构缺口，不能由单 active `DocumentSession` 假装满足。

### 10.2 来源关系和已解决冲突

- 已审核 Product 来源在 Core Project truth、recovery只含持久内容、Recent/标签恢复/recovery分离、Recover为dirty空history、任务不恢复、清理只触及准确拥有数据、默认本地与不静默上传方面一致。
- 首轮稿曾允许“New 后首次普通 Save 前的未命名 dirty 工程”形成候选，与 [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) 已锁定的 New publication 边界冲突。本文已统一为 New 成功前无标签/无候选，成功后已有规范 `.movix` 目标和 clean 标签，之后 dirty 才进入普通已保存来源 Recovery；不建立 Untitled/未命名入口。
- Workspace 曾把正常 Close、Discard 与候选清理留给 `OPEN-013`；现在 `OPEN-013-L` 已锁定 7 天单一安全副本和 Discard 明确二选一。历史 [`MOVIX_V2_V0_12_PLAN.md`](../architecture/MOVIX_V2_V0_12_PLAN.md) 中“Discard 当前 session 拥有的 recovery 快照”只能解释旧阶段意图，不能覆盖正式 Product 基线。
- v0.12 Plan 曾描述 Diagnostics 为独立 modeless window；这是 Architecture/UI 形态，不是本稿 Product 要求。本文只要求本地只读产品面和键盘/焦点结果，不选择窗口或控件类型。
- Delivery 的近期终态摘要与完整 report 已有独立锁定行为；Performance 明确不拥有 recovery/log。本文只引用，不统一它们的保留政策。

## 11. 未覆盖风险与后续交接

### 11.1 未覆盖风险

- Project 持久模型仍在扩展，未来新增专业字段若未纳入规范持久内容，会形成“Save有但Recovery无”或相反的不一致风险；必须由未来Contract共同验证。
- 大型 Project 的序列化大小与写入耗时缺少产品数据，推荐的频率和2GiB预算需要后续benchmark/故障注入验证，但现阶段不能由实现便利倒推。
- 系统休眠、进程被强杀、卷断开、杀毒软件占用和文件系统语义会影响实际最晚保护时间；本稿只固定用户可观察边界，不承诺无法控制的OS终止窗口。
- 路径 redaction 可能被原始 provider/OS 错误文本、异常链或第三方库绕过；未来Contract必须验证所有出口，而不是只处理UI字段。
- 同名工程、hardlink、路径别名和移动卷的长期身份需要Architecture/Contract设计；本稿禁止按名字猜测，但不选择算法。New 成功前无候选，因此不存在未首存工程身份问题。
- 保存后安全副本会增加“为什么clean工程还有Recovery”的认知成本；若选择生命周期B/C，分组和文案须真实用户验收。
- 真实NVDA/Narrator、High Contrast、DPI、原生目录打开和文件对话框行为只能由真实产品窗口验收，offscreen不能替代。

### 11.2 后续 Architecture / Contract 交接

未来获得独立授权后，Architecture / Contract 任务至少需要：

- 决定 recovery、diagnostics、logging 的 owner、依赖方向和平台适配，保持 `movix.core` 无污染；
- 固定候选 identity、状态、原子publication、partial/corrupt检测、freshness、清理和多标签stale语义；
- 固定日志事件/错误的最小稳定语义、redaction出口、轮转、占用、外部删除和降级；
- 固定 Diagnostics 只读观察、Copy Summary 与 Open Log Folder 的公开行为及键盘/辅助技术验收；首版不得引入诊断包或发送能力；
- 将本节 `movix --debug` 的 Product 结果交由 Application Entry Contract 评审其受限 bootstrap/composition 边界；001D6R 已 Accepted 固定两跳 Windows discovery 与 permission 子集，001D7R 已定向接受该路线的 Windows 正式入口实现，但通用 Diagnostics 事件、错误、日志和终端 sink schema 仍需另行授权；A8 已 Accepted A7 的运行中终端生命线失效立即进程强退用户结果，且不把该 effect 扩展为 Workspace/lifecycle owner；
- 建立真实故障注入、磁盘/权限/占用/异常退出、隐私扫描和Windows真实窗口验收。

这些交接不由本产品需求基线授权，也不改变当前项目阶段状态。

## 12. 评审状态与阶段影响

- `RDI-REQ-001`–`066` 为已审核基线的连续唯一详细要求，共 66 项；`RDI-REQ-067`–`079` 为 A6 接受、并由 A8 正式接受 A7 对运行中终端失效语义的定向修订的连续唯一详细要求；`RDI-REQ-080`–`090` 为本轮 C4 RHI Diagnostics 决定的连续唯一详细要求；当前稿共 90 项，均不是新的 R0 Requirement，`DECIDED` 或 `Accepted` 均不代表本轮 C4 实现完成。
- `RDI-SC-001`–`030` 为已审核基线的连续唯一产品验收场景，共 30 项；`RDI-SC-031`–`042` 为 A6 接受、并由 A8 正式接受 A7 对运行中终端失效分支的定向修订的连续唯一新增场景；`RDI-SC-043`–`047` 为本轮 C4 RHI Diagnostics 决定的连续唯一新增场景；当前稿共 47 项，场景是设计验收目标而非当前 Debug 或 Qt Quick 运行证据。
- `REVIEW-DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6R = Accepted` 只登记 A6 Windows terminal discovery/Win32 permission 子集的固定两跳修订；`DESIGN-WINDOWS-DEBUG-GUI-LAUNCHER-001D6 = DECIDED` 作为历史保留，A8 和 Product 场景结果不变。
- `REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted`：`IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-PARENT-CHAIN-001D7` 的 Windows 固定两跳正式入口范围已验证。实现保持显式 terminal PID、创建时间验证、11 项完整 Win32 allowlist、`PROCESS_QUERY_LIMITED_INFORMATION`、metadata 不持久化和 Qt 前 fail-closed；普通 `movix` 不执行 Debug terminal effect；A8 运行中终端失效强退、private handoff、唯一 Qt composition 和 Diagnostics owner 均不变。
- 001D7 自动证据为入口组 `59 passed`、相关跨模块 `105 passed`、完整 `tests/ui` `341 passed`，并通过 `py_compile`、`git diff --check`、editable 安装与唯一 `gui_scripts` 入口检查。正式 PowerShell `movix --debug` 同一 run 只显示一次 `runtime_started`，GUI 正常打开并在关闭后只显示一次 `runtime_stopped`；正式普通 `movix` 回归通过。PySide disconnect `RuntimeWarning` 是既有非阻塞清理噪声，不是 Debug 终端失败、raw traceback 或 fatal 路径。PowerShell 在 GUI 异步输出后不重绘提示符不表示进程未退出；lifecycle projection 继续保持单行 LF，不为 shell 提示符重绘改变协议。
- 本实现登记不宣称 `RDI-SC-031` 的所有 PROJECT 变体、完整 `RDI-SC-031`–`042`、Diagnostics view、Copy Summary、Open Log Folder、完整 `PySide6>=6.8,<7.0` 矩阵、Linux、完整 Debug 或 Product 完成。复审当时集成仍未提交、未发布，本登记本身不授权任何 Git 操作。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2 = Accepted`：生产收录固定为结构化 lifecycle 起止标记、唯一 fatal 边界的有界脱敏 projection，以及既有 Product 已接受的稳定结构化 observation；内部 wiring、自由文本和未接受的支持数据不写生产日志。`--debug` 只增强同一事件的终端投影，不增量写入文件日志；没有日志级别配置、设置页、环境变量或第二命令。未来 support capture、诊断包、额外事件类别或可调详细度仍须独立评审，不新增 RDI ID、公共 API、Product 完成或发布声明。
- `REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted`：当前实现只有一个 `movix.app` runtime/redaction/file writer 和一个由正式 Qt composition 消费的 fatal bridge；Windows 目录固定为 `FOLDERID_LocalAppData -> Movix\Logs`，边界为 `10 MiB / 200 MiB / 30 天 / 20 个历史`，失败进入 `logging degraded`。lifecycle/fatal admission、Debug terminal-only 增量、A8 强退、hook 正常恢复、一次投递/终止和无 Project/history/dirty/Recovery/Workspace 副作用均已验证。该登记不接受 Diagnostics view、Copy/Open Folder、手动清理、typed domain/stdlib logging adapters、完整 PySide6 矩阵、Linux 或 Product 完成；复审当时集成仍未提交、未发布且无 Git 或发布授权。
- `OPEN-013` 已复合锁定 `C-B / R-B / L-B`，`OPEN-014` 已复合锁定 `S-B / P-B`，`OPEN-084` 已锁定方案 A；内部子轴不计稳定 ID，历史 A/B/C 不构成并行政策。
- 全局状态为84项稳定决定、83项锁定、1项待决；待决仅`OPEN-041`。R0仍为122项，`P0/P1/P2 = 77/32/13`，`LOCKED/OPEN/DEFERRED = 116/0/6`，无行级OPEN。
- 本基线不授权 Architecture、ADR、Contract、Project JSON/Core、Recovery格式、日志框架/schema/目录、Workspace composition、E2b2d2c3f1、Qt/UI、源码、测试、benchmark、网络发送、诊断包、遥测或自动崩溃上传；Interchange / Extensibility继续暂停。

### 12.1 REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 当前实施接受登记

REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted（2026-08-16）。本次只接受 RDI-REQ-036–042、050–056 及 RDI-SC-016–018、022–023 的当前已实现子集：Product Menu 根层唯一 Diagnostics… 入口，Welcome/Editor 共享唯一 Router、effect executor 与 parented WindowModal dialog，默认 View、Details、Copy 的权限隔离，Copy 预览确认与取消零写入，Open Log Folder 的稳定失败/同路径 Retry，以及 dialog/modal/focus exactly-once 清理。

实现保持 Project、history、dirty、revision、Recovery、Workspace tab/current 和领域错误 owner 不变；Details 的完整本机路径不进入 Copy，Qt 不读日志内容或用 Widget 文本生成 Copy，未知异常进入唯一 fatal bridge。当前代码精确为 29 CommandId、7 shell effect、12 QAction、23 PRODUCT / 6 FEATURE_UNAVAILABLE，Workspace snapshot 29、per-tab snapshot 21；不新增公共 DTO、公共导出、API Map 名称、第二路线或路径 fallback。

用户提供的正式人工证据 VALIDATE-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-WINDOWS-001F6 已通过 Welcome/Editor、modal、Copy 隐私、Open Log Folder、焦点和 Project 状态不变清单。自动证据为七文件门 252 passed、全仓 2504 passed / 1 skipped；唯一 skip 是既有 Windows symlink 权限 WinError 1314。001F5 package-aware Windows provider 的 Accepted 状态与证据不因本登记扩大。

本登记不接受完整 Diagnostics Product、真实 typed/Delivery/Recovery adapters、手动日志清理、诊断包、上传、Linux、完整 PySide6 矩阵或完整 Windows 支持矩阵；也不授权 Git 暂存、提交、合并、推送或发布。

### 12.9 `DESIGN-QTQUICK-TIMELINE-C4-RHI-DIAGNOSTICS-001`（`DECIDED`；形成时状态）

本轮只收口 C4 唯一 `QQuickView + QWidget.createWindowContainer()` 路线的 RHI/backend/device-state/lifecycle 证据如何进入既有 Local Diagnostics。直接锚点为 `DIA-001`–`DIA-004`、`PRI-001`、`OPEN-014`、`OPEN-084`、`RDI-REQ-036`–`056`、`RDI-REQ-067`–`079`、`RDI-SC-037`–`042`，以及 Timeline Rendering Architecture §6–§7 和 ADR-0007。以本节形成时为准，main 已完成唯一 `QQuickView + QWidget.createWindowContainer()` Timeline 生产接线，并已同批删除旧 Timeline QGraphics 路线；当时 C4 总体仍为 `FRONTIER`。本节只定义用户可复审的本地证据边界；当前 C4 evidence与状态见§12.9.1。

`REOPEN REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2` 及 Local Diagnostics §25.2/§28.1 中“普通成功不建立 observation”关于本 family 的普通成功准入子集。

`SUPERSEDE REVIEW-DESIGN-LOCAL-DIAGNOSTICS-VERBOSITY-POLICY-001E2、Local Diagnostics §25.2 与 §28.1 中“普通成功不建立 observation”的 timeline family 子集 WITH 仅 timeline_renderer_runtime_observation 可记录有界正常 lifecycle`。该例外严格限于 `timeline_renderer_runtime_observation`：Workspace、Preview、Export、Media、Theme 及其他 family 的普通成功仍不得建立 observation。它不授权通用 trace、逐帧记录或新的 verbosity policy。

| ID | 产品要求 |
| --- | --- |
| `RDI-REQ-080` | 新增的唯一 family 是封闭的 `timeline_renderer_runtime_observation`。它只能由现有 `movix.app` Local Diagnostics runtime 及其既有 private observer 接收；Qt Quick adapter 只提交已经归一化的 source observation，不直接写文件、不创建 logger/writer/redactor/runtime，也不增加第二 Diagnostics 路线。 |
| `RDI-REQ-081` | 每条有效 observation 只表达固定的 `QQuickView + QWidget.createWindowContainer()` embedding、实际 Qt `graphicsApi()` allowlist token、`device_state`、renderer generation、既有 run ordinal 的顺序、lifecycle code 和可选 typed failure code；不得从 Project、tab、selection、media、QML visual payload 或 Widget 文本补值。 |
| `RDI-REQ-082` | 实际 backend 只能由 Qt `graphicsApi()` 的封闭 allowlist 映射得到：`OpenGL/OpenGLRhi`、`OpenVG`、`Direct3D11/Direct3D11Rhi`、`Direct3D12`、`Vulkan/VulkanRhi`、`Metal/MetalRhi`、`Software`、`Null/NullRhi` 分别归一为 `opengl`、`openvg`、`direct3d11`、`direct3d12`、`vulkan`、`metal`、`software`、`null`。`Unknown`、缺失、异常或未登记值在能安全形成并通过既有 intake 的情况下只能产生 `backend=unavailable` 的非 backend sentinel；若连该 sentinel 都无法安全形成或准入，则静默隔离、不建立该 row。任何情况下都不能写出原名、`repr` 或 provider/OS 文本，也不能声称已观察到实际 backend。 |
| `RDI-REQ-083` | device 只允许 `present`、`null`、`unavailable` 三值；adapter 只能基于 `QQuickView.graphicsDevice().isNull()` 将安全布尔结果归一为 `present/null`，API 缺失、对象不可用、返回非布尔值或调用失败在能安全形成并通过既有 intake 时归一为 `unavailable`；若 observation 或 admission 本身不安全，则静默隔离、不建立该 row。不得记录 native device pointer/address、`repr`、vendor、driver、adapter、serial、hardware identifier 或 OS 原文。 |
| `RDI-REQ-084` | 每个 renderer generation 最多记录一次 `initialization`、`scenegraph`、`after_synchronizing`（Qt `afterSynchronizing` 的首次当前回调）、`after_frame_end`（Qt `afterFrameEnd` 的首次当前回调）、`typed_failure` 和 `release`；正常路径可没有 `typed_failure`，禁止逐帧记录、frame timing、QML property、visual payload 或性能结论。 |
| `RDI-REQ-085` | lifecycle 顺序使用现有 Diagnostics run 的 runtime ordinal；同一 generation 内必须保持 accepted observation 的单调顺序，`release` 为终态。`typed_failure` 只能投影 adapter 已有闭集 `qml_load`、`rhi`、`scenegraph`、`frame_lifecycle`、`projection_apply` 中的 code；观察失败本身不得被伪装成 renderer failure。 |
| `RDI-REQ-086` | 发生 cancel、tab/window close、revoke、rebuild、stale 或 late callback 时，当前 generation 先按既有 adapter lifecycle 收口并至多记录一次 `release`；失效 generation 的 callback 不追加 observation、不推进或复活 renderer、不恢复 envelope/selection，不产生 terminal-late/raw fallback 记录。 |
| `RDI-REQ-087` | file 只保留最小安全摘要；Debug 可取得同一条已经验证的 embedding/backend/device-state/generation/ordinal/lifecycle/failure technical metadata。View、Details、Copy 不因本 family 自动新增 projection、summary、details item、copy field 或用户动作；既有 File/View/Details/Copy 与 Debug terminal profile、Open Log Folder、`OPEN-014` 保留和 `OPEN-084` 无诊断包/无上传政策不变。 |
| `RDI-REQ-088` | 所有 profile 共同禁止 Project/JSON、tab identity、selection、media/path/bytes、clip/visual/QML payload、native object/address、vendor/driver/serial、raw exception/message/`repr`/`args`/traceback、provider/OS 原文、secret/token/credential 和任意自由字符串；typed failure code 之外不保留异常材料。 |
| `RDI-REQ-089` | 证据必须有界：每个 generation 最多 6 条 family record，每个 Timeline adapter 在一次 Diagnostics run 内最多 32 个 renderer generation，整个 run 最多 192 条 family record；达到任一上限后只拒绝新的 family observation，不写 marker/raw fallback，不改变业务或 renderer。adapter 的 source gate 是 private，不能把 tab identity 写入 row；每条 profile 继续服从既有 8192-byte bounded projection、10 MiB active、200 MiB total、30 天和 20 个历史文件规则。 |
| `RDI-REQ-090` | observer 缺失、intake 被拒绝、allowlist/device 无法安全观察（包括无法安全形成或准入 `unavailable` sentinel）或达到 family 上限时，静默隔离，不改变 renderer、Project、history、revision、dirty、selection、业务结果或既有 renderer/close 语义。file sink `OSError` 服从既有 logging degraded，应用继续运行，不建立 file fallback。Debug terminal 生命线失效或 terminal write 失败时严格服从 `RDI-REQ-075`–`079`/A8：立即强退整个 Debug 进程，不执行正常 Close/Exit，不等待 Workspace/task/export，不写假的 `Workspace CLOSED` 或 Recovery；未保存内容可能丢失。terminal loss 不是 renderer failure，也不得映射为 `typed_failure`，因此此处不把 close 语义写成不变。未预期的 runtime/canonical pipeline 内部异常不由本 family 自创新政策，继续服从既有 Diagnostics/fatal owner。正式 C4 GUI/RHI File 证据入口为 `movix PATH_TO_PROJECT`，Debug terminal/File 同一 run 投影一致性证据入口为 `movix --debug PATH_TO_PROJECT`；两次运行的 `run_id` 不同，普通 run 不存在 Debug terminal projection。不得新增命令、上传、遥测、持久 schema 或兼容路线。 |

本批新增要求只属于 Diagnostics evidence contract；它不重开 Timeline 的 Project/selection/history owner，不改变 Performance 的 benchmark/fixture policy，也不把 RHI evidence 转成性能、硬件识别或正确性保证。

| ID | 产品验收场景 | 用户结果与边界 |
| --- | --- | --- |
| `RDI-SC-043` | 正常 renderer runtime evidence | 使用正式 `movix PATH_TO_PROJECT` 打开含 Timeline 的工程，作为正式 C4 GUI/RHI File 证据检查该 normal run：file 至多出现当前 generation 的 `initialization`、`scenegraph`、首次 `after_synchronizing`、首次 `after_frame_end` 与最终 `release`；在 backend/device 可安全形成并准入时只出现实际 allowlist token 或三值 state，无法安全观察时静默隔离，不得猜测或补 raw。另以 `movix --debug PATH_TO_PROJECT` 建立独立 Debug run，验证该 run 的 File 与 Debug terminal 只投影同一已验证 technical metadata；两次 run 的 `run_id` 不同，普通 run 不存在 Debug terminal projection。View、Details、Copy 无新增 family 投影，Project/history/dirty/selection 不变。 |
| `RDI-SC-044` | typed renderer failure | 在唯一 QQuickView/container renderer 发生已登记的 QML/RHI/scenegraph/frame/projection typed failure 时，Diagnostics 最多记录一次对应 `typed_failure` 和一次 `release`，不记录异常原文；renderer 仍遵循 Architecture 的 revoke/teardown/rebuild 语义，不切到 QGraphics/QQuickWidget fallback，不改变 Project/history/revision/dirty/selection。 |
| `RDI-SC-045` | cancel、close、stale 与 late lifecycle | 在 cancel、关闭 tab/window、revoke 或 rebuild 后注入/观察旧 generation 的 scenegraph、afterSynchronizing、afterFrameEnd、failure 或 release 回调；旧回调不补写、不复活、不恢复 renderer 或 selection，当前 run 至多保留有效 generation 的一次 release，close 语义保持既有结果。 |
| `RDI-SC-046` | degraded backend/device 与 observer failure | 分别检查实际 `software`/`null` backend、device `null`/`unavailable`、backend allowlist 无法安全解析，以及 observer 缺失、intake 拒绝、allowlist/device 无法安全观察或达到上限：能安全准入的 sentinel 只保留安全 token/state，不能安全观察的输入静默隔离，embedding 仍为 QQuickView/container，不建立 fallback。file sink `OSError` 只进入既有 logging degraded，应用继续；Debug terminal 生命线失效或 write 失败严格执行 A8 立即强退，不执行正常 Close/Exit，未保存内容可能丢失，且不映射为 renderer `typed_failure`；未预期 runtime/canonical pipeline 异常继续服从既有 Diagnostics/fatal owner。除 A8 terminal loss 外，以上隔离不改变业务或 renderer；terminal loss 也不得被表述为 close 语义不变，且任何路径均无 raw fallback。 |
| `RDI-SC-047` | bounded privacy and profile isolation | 检查多 generation、重复 frame callback、上限、file、Debug、View、Details、Copy 和 Open Log Folder；最多遵守 `32/6/192` 上限，重复 frame 不产生记录，file/Debug 仅含已验证 technical metadata，其他三个 profile 不自动新增字段，敏感输入在所有出口均不可见。 |

本节的 `DECIDED` 只表示 Product owner 已收口这些用户结果和验收目标。以本节形成时为准，main 的唯一 QQuickView/container 生产接线及旧 Timeline QGraphics 路线删除属于已核实的局部实现事实；当时 C4 总体仍为 `FRONTIER`，待专用 evidence 接线清理及最终复审。006D已完成该清理并登记当前 C4 `VERIFIED`，但不把 `RDI-REQ-080`–`090` 或 `RDI-SC-043`–`047` 写成新的 `Accepted` 或完整 Diagnostics Product。006A 撤销的旧性能档位和固定数值不构成当前 Diagnostics 依赖。

#### 12.9.1 `DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`（`VERIFIED`，2026-09-02）

`C5`、完整 Timeline/Product、完整 Diagnostics、真实 media performance 与发布继续保持 `DEFERRED`。

006D同步当前 owner 的 C4状态：唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`；旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 均不存在。`005H` 正式 Windows GUI evidence保持`VERIFIED`；`006B`已删除 C4 专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。

`006C` 正式 Normal与Debug evidence保持`VERIFIED`：Normal run=`5ecb63214413409aa574ecd36682577e`，Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`。两次 run 均为`embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期为`initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无`typed_failure`。File/Debug技术元数据一致、`run_id`不同；`826dab3f...`不属于最终配对。

`direct3d11`与`device_state=null`只是本次技术观察，不是硬件承诺、性能 SLA或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign已撤销，不构成当前门。本`VERIFIED`仅表示 Qt Quick Timeline 单 renderer 原子切换、当前约定 GUI范围、006B清理和生产 RHI evidence闭合；不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance或发布完成。`RDI-REQ-080–090`与`RDI-SC-043–047`仍是`DECIDED`设计目标，不等于本次完整 Diagnostics验收。

### 12.2 REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8（FDL-03）Accepted

`REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted`。本次只正式登记 Debug 技术投影与 typed observation 的收口，不把设计写成当前实现。直接锚点为 `DIA-003`、`DIA-004`、`PRI-001`、`OPEN-014`、`OPEN-084`、`RDI-REQ-036`–`056`、`067`–`079` 与 `RDI-SC-037`–`041`。

1. **REOPEN 范围**：只重开 001E2、`RDI-REQ-074`–`079` 与 `RDI-SC-037`–`041` 中“Debug 只能增强已接纳事件、且仅完整路径与过滤 stack”的字段权限和 typed observation 准入表述。A6/A8、Windows 固定两跳、单一 bootstrap/composition、terminal fail-fast、`OPEN-014` 的文件保留政策、`OPEN-084` 的无诊断包/无上传、领域 owner 与业务语义不重开。
2. **SUPERSEDE**：上述已重开表述一律 `SUPERSEDE WITH one application-private canonical typed observation input, one sensitive-data classification and filtering pipeline, and four independent sink profiles`。唯一 runtime、redaction/filter、file writer、View/Details、Copy 生成与 Debug terminal writer 均属于 `movix.app`；这不是公共 DTO、公共 API、第二命令、第二 runtime、第二 writer、第二 redaction 或第二异常出口。
3. **产品结果与隐私**：普通用户只从 View/Details、Copy 与 file log 得到各 profile 所许可的稳定、受限摘要；普通 Media/Preview UI 不显示 traceback。Debug 是开发者调查接口，独立于 file/View/Copy 的文本投影，可显示 RDI-REQ-078 列出的准许技术细节；禁止项对四种 profile 均有效，且 Debug 不自动写入 file log、Copy、网络或遥测。
4. **收录**：普通成功不建立泛化 Diagnostics 事件，既有 lifecycle 标记保持；普通 typed failure 和 degraded 可产生稳定摘要；取消、stale、closed 仍是既有领域结果，默认不生成 file/View/Copy 条目，Debug 可有不含 raw exception 的受限状态轨迹。未知异常仍走唯一 fatal boundary。任何超出本次允许的 source、字段或 sink 都必须在独立评审后才能加入。
5. **实施状态**：FDL-04 已由 §12.3 的 001F9 接受既有 lifecycle/fatal 对 canonical pipeline 的真实消费，以及未知 fatal 的高细节 Debug 子集；FDL-05 又由 §12.4 的 001G0 接受四类 Media source、runtime-owned private `LogRecord` input adapter 与四处 Media raw bypass 原子删除。完整 typed domain、Workspace/Preview/Export 接线与完整 Debug/Product 验收仍未实现；不得因这些局部接受被宣称为完整 `RDI-SC-037`–`041`、产品闭环、可发布或可提交。

### 12.3 REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9（FDL-04）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-CANONICAL-PIPELINE-001F9 = Accepted`（2026-08-17）。本次只接受 application-private canonical observation 已由既有 lifecycle 与唯一 fatal boundary 真实消费：同一敏感分类/过滤管线独立生成 file 与 Debug projection；lifecycle/fatal 不向 View/Details/Copy 新投递，也不增加产品字段、状态、历史或自动副作用。

未知 fatal 的 Debug projection 可显示过滤后的 cause/context 结构、traceback module/function/line metadata 和经同一敏感检查准许的完整本机路径；file projection 不获得异常链或完整路径。frame locals、source line、raw `repr`/`args`/`notes`、secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文和未过滤 provider/OS 原文继续禁止；字段、异常链、frame 与总输出超限均显式标记截断。A8 terminal-loss-first、唯一 runtime/file writer/redaction/fatal bridge 与 Project/history/dirty/Recovery/Workspace 不变量保持。

接受不包含 `RDI-SC-037` 的 typed 结果、`RDI-SC-038` 的 Media 四异常或普通 UI 路径，也不包含 runtime-owned `LogRecord` adapter、`NullHandler`、root logging 配置、typed domain/Workspace/Preview/Export adapter、FDL-05 raw bypass 删除、FDL-07 全量测试/正式 GUI/terminal smoke、Linux、完整 PySide6 矩阵、完整 Diagnostics Product、上传、诊断包或遥测。FDL-04R 的既有回流证据为聚焦测试 `132 passed` 与相关生产文件 `py_compile` 通过；本次文档复审未重新运行 pytest、GUI、`movix` 或 `movix --debug`，正式入口 smoke 仍归 FDL-07。

### 12.4 REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0（FDL-05）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted`（2026-08-17）。本次实施复审只接受 `RDI-REQ-074`–`079`、`RDI-SC-037`–`041` 中已实现的 Media 受限子集：唯一 Media source logger 以固定 message、封闭结构字段和瞬时 `exc_info` 发出 worker execution、delivery construction、continuation dispatch 与 batch continuation dispatch 四类异常；唯一 `movix.app` runtime 的 private structured `LogRecord` adapter 在格式化和读取 traceback 前严格拒绝自由文本、`args`、`stack_info`、未登记字段及非法 correlation/scope/revision，并经同一 filtering pipeline 独立生成 file、View、Copy 与 Debug profile。

file/View/Copy 只取得稳定、受限摘要；只有 Debug 可取得过滤后的 exception chain、frame metadata 与完整安全本机路径。所有 profile 继续禁止 frame locals、source line、raw `repr`/`args`/`notes`、secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文和未过滤 provider/OS 原文，字段、异常链、frame 与总输出超限均显式标记截断。runtime handler 在启动时安装、关闭时 exactly-once 移除，不改变 root logging 配置；无 runtime 时 source `NullHandler` 阻止向 root、`lastResort` 或 stderr 泄露，且不成为第二 writer、redactor、adapter 或异常出口。

四类 observation 保持 Media 原有 delivery、取消、stale、closed、revision、subscriber release 与终态语义；worker 的 stale/closed late exception 只标记 `late_discarded`，不得复活 delivery、batch、revision 或 callback。同一 changeset 已删除 `MediaObservationOwner` 的四处 raw logger bypass。`movix.application_entry` 只验证 runtime 已过滤的 Media Debug projection，A6/A8、唯一入口和 terminal-loss-first 不变。

本接受不包含完整 `RDI-SC-037`–`041`、完整 typed domain、Workspace/Preview/Export adapter、完整 Diagnostics Product、全量 pytest、正式 `movix`/`movix --debug` smoke、GUI、Linux、完整 PySide6 矩阵、上传、诊断包或遥测；仓库中仍存在的非 Media stdlib logging 站点也不属于本接受，不能宣称全仓 raw logging 已清除。FDL-05R 的既有回流证据为聚焦 pytest `160 passed`、相关生产文件 `py_compile` 与 diff 检查通过；本次文档复审未重新运行 pytest、GUI、`movix` 或 `movix --debug`。在本小节接受时，后继 FDL-06 源码接线尚未开始；其设计见 §12.5，后续 G2A 实施状态见 §12.6。

### 12.5 REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`（2026-08-17）。本次只接受 `RDI-REQ-074`–`079`、`RDI-SC-037`–`041` 中 Workspace、Preview、Export 与 Qt theme 的 implementation-ready typed observation 接线边界，不登记任何实现、Product 场景完成、正式 smoke 或发布状态。

唯一 Qt composition 将唯一 Local Diagnostics runtime 的 application-private observer 一次性注入既有 owner；runtime 只旁观 owner 已签发的 typed code、phase、identity、revision、lifecycle 与 caught exception，不改写业务结果或恢复动作。`WorkspaceCommandRouter` 的公共构造签名、package `__all__` 与 API Map 不变；不得新增 `AppError`、公共 DTO/API、第二 observer/adapter/runtime/writer/redaction、root handler、fallback 或持久 schema。

本批固定八个稳定类别：`workspace_operation_failure`、`workspace_projection_degraded`、`workspace_caught_exception`、`preview_admission_failure`、`preview_playback_failure`、`export_preflight_or_plan_failure`、`export_backend_failure`、`qt_theme_projection_failure`。普通成功、用户取消、policy disabled、stale、closed 与正常 late callback 不建立泛化 observation；已捕获未知异常只能瞬时进入 runtime。若原业务已终态，只能形成 Debug-only `late_discarded`，不得复活 delivery、batch、Project revision、Preview generation、Export job/lease、continuation 或 callback。

File、View/Details 与 Copy 只准入稳定 code、phase、lifecycle 和 alias correlation；只有 Debug 可取得经验证的完整 owner identity 与过滤后的 exception chain/frame metadata/安全本机路径。所有 profile 继续禁止 raw exception/message、`repr`/`args`/`notes`、locals、source line、secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文和未过滤 provider/OS 原文，并保持显式截断。用户 UI 文案只能从闭集 typed code 映射，不得使用 `str(error)`、raw diagnostics 或 Widget 文本推断。

Program Settings refresh failure 保持 edit `COMMITTED` 与 fallback snapshot，只新增 `workspace_projection_degraded`；Workspace continuation、teardown 与 shell effect 保持原 operation/origin、single-use/quarantine 与 retry。Preview 保持 generation/device epoch/request identity、ERROR-only Retry 和 stale/closed 隔离；Export 保持 immutable request、新 job Retry、cancel 非终态、stale 丢弃和 lease exactly-once release。Qt theme 只增加 `qt_theme_projection_failure`，不改变唯一 Theme owner、palette/QSS、sink 恢复或视觉结果。

Preview panel 正常显示的媒体 target/path 和 Export panel 显示的用户选择目标路径继续属于各自原功能 Contract，不是 Local Diagnostics sink，不因 FDL-06 删除。只清理错误消息、Diagnostics projection 与 raw logging bypass；不得机械删除所有 path 或 `str` 调用。尚未接入正式 Workspace composition 的旧 Preview adapter继续 `DEFERRED`，不在 FDL-06 顺便清理。

本设计接受时固定尚未开始的顺序实施批 `001G2A`–`001G2G`：A 为 private typed intake、Program Settings refresh 真实 consumer 与该处 raw `Logger.exception` 原子删除；B–G 依次覆盖 Workspace UI/lifecycle、Preview admission、Preview worker、Export admission、Export backend/job 与 Qt theme。各项按独立可验证结果、owner边界和原子性组织，必须分别通过 owner/隐私/旧路线删除门；只有全部实施、逐批复审与旧路线删除完成后才能进入 FDL-07。后续 G2A 实施状态以 §12.6 为准。

本接受仍不包含完整 typed domain、完整 `RDI-SC-037`–`041`、Recovery/Delivery summary、完整 Product、上传、诊断包、Linux、完整 PySide6 矩阵、全量 pytest 或正式 `movix`/`movix --debug` smoke。仓库中不属于上述八类的非 Media stdlib logging 站点不因本登记被接受或清除。

### 12.6 REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted`（2026-08-17）。本次实施复审只接受 Program Settings 已 `COMMITTED` 后 command projection refresh 失败这一真实 Workspace consumer：用户继续取得原 fallback workspace/target snapshot，edit 不回滚、不重复提交，并新增 `workspace_projection_degraded` / `program_settings_projection_refresh_failed` 安全诊断。`WorkspaceCommandRouter(workspace)` 公共签名、package `__all__`、API Map、Project/history/dirty/revision owner 与既有恢复动作均未改变。

唯一 runtime-owned private typed intake 在读取异常链或 traceback 前严格校验固定 source/category/code/phase/lifecycle/origin/command、同一 immutable command origin 的 identity/revision 与异常类型；唯一 Qt composition 只取得同一 private observer 并向现有 Router 绑定一次。`src/movix/ui/qt/application.py` 未产生差异不构成缺口：真实绑定点位于既有 `WorkspaceWindow` composition，Application Entry 只负责校验 runtime 已过滤的 Debug bytes。

本次新增的 Workspace 内容在 File、View、Details 与 Copy 中只保留稳定 code、phase、lifecycle 和 alias correlation，不含 exception chain/frame、异常消息、raw 文本或 Workspace 异常的完整路径；Details 既有 001F7 Log directory 权限不由本批扩大或重开。只有 Debug 可取得 Local Diagnostics Runtime §29 严格限定的唯一 Workspace family、完整 owner correlation、过滤后的 chain/frame metadata 与安全本机路径。入口继续拒绝 `workspace_operation_failure`、`workspace_caught_exception`、`preview_admission_failure`、`preview_playback_failure`、`export_preflight_or_plan_failure`、`export_backend_failure` 与 `qt_theme_projection_failure`，现有 lifecycle、fatal 和 Media validator 保持。

同一 changeset 已删除 Program Settings refresh 的唯一 raw `_LOGGER.exception`；无 observer 时不向 root、`lastResort` 或 stderr fallback。既有回流证据为五份聚焦测试 `272 passed`、五份生产源码 `py_compile` 通过，以及 diff、private API、入口闭集、raw logging 旧路线和公共面扫描通过；本次登记不重新运行 pytest、GUI、`movix` 或 `movix --debug`。

本接受不包含其余 Workspace category/consumer、Preview、Export、Qt theme、完整 typed domain、完整 `RDI-SC-037`–`041`、FDL-07、完整 Product、正式入口 smoke、Linux、完整 PySide6 矩阵、上传、诊断包、遥测或范围外非 Media stdlib logging 清理。该登记时的下一门是尚未开始的 `001G2B`；现行实施状态见 §12.7。

### 12.7 REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted`（2026-08-18）。本次实施复审接受 `RDI-REQ-036`–`079`、`RDI-SC-037`–`042`、`DIA-003`、`DIA-004`、`PRI-001`、`OPEN-014` 与 `OPEN-084` 在 Workspace failure projection 上的已实现子集：Workspace 的 New、Open、Save、Save As、Close、Exit、continuation、teardown 与 shell effect 失败进入 `workspace_operation_failure` 或 `workspace_caught_exception` 两个封闭 family。原 Workspace/ProjectSession/storage/format owner 继续拥有 typed code、operation/origin、路径、恢复动作、Project/history/dirty/revision 与错误生命周期，runtime 不复制错误真相或改变业务返回值。

普通用户在 File、View、Details、Copy 只能看到稳定 code、phase、lifecycle 和安全 alias correlation；UI 文案从闭集 typed code 映射，合法的 Project/path/Save As/原功能状态文案继续保留。`--debug` 才能取得同一过滤管线准许的异常链、traceback frame metadata 与冻结 owner correlation。异常到达时原业务已经 terminal 的记录严格为 Debug-only `late_discarded`，不重试、不重放、不推断 current tab、不复活 continuation/teardown/effect，也不改写 Project、history、dirty、revision 或其他业务终态。

Application Entry 只接受同一 application-private runtime 已过滤的 bytes，并严格校验两个 family 的闭集 code/phase/lifecycle、identity/sentinel、chain/frame/truncation、ASCII、byte/line 上限和整体拒绝规则；既有 lifecycle、fatal、Media 与 G2A validator 保持。runtime 与 Qt composition 继续只有一个 private observer/runtime/writer/redaction 路线，不新增公共 DTO/API、root handler、fallback、第二产品路径或持久 schema。

证据按两轮独立登记，不把重叠测试数相加：原 `001G2B` 聚焦门为 `68`、`59`、`453`、`98`、`42`、`43 passed`，8 份生产源码 `py_compile` 通过；聚焦返修为 3 份测试 `151 passed`，5 份生产源码 `py_compile` 通过。两轮均通过 `git diff --check`、范围/API/第二 observer-writer/raw 路径扫描；既有 PySide6 disconnect warning 与 Windows 临时目录清理 warning 不改变测试退出码。

本接受将 private project-correlation retention 未显式回收登记为非阻塞残余风险，留给 FDL-07 资源/旧路线审计；它不是公共缓存、第二 owner 或新的产品承诺。Preview、Export、Theme、完整 typed domain、正式 `movix`/`movix --debug` smoke、全量 pytest、Linux、完整 PySide6 矩阵、完整 Diagnostics Product 与发布状态仍未接受。唯一下一门更新为尚未开始的 `001G2C`，本登记不发布其源码任务。

### 12.8 REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted`（2026-08-18）。本次只接受 `001G2C` 已实现的 Preview admission Diagnostics 子集：`plan`、`subscribe`、`delivery`、`preflight` 四个 phase 的 `preview_admission_failure` typed/caught 闭集、冻结 admission correlation、READY 前无 decoder/controller、失败路径不改变 Project/history/dirty/revision，以及同一 application-private observer/runtime/writer/redactor 的真实接线。直接 Product 锚点仍限于 `RDI-REQ-074`–`079`、`RDI-SC-037`–`041` 与 Preview admission 适用的 `PM-REQ-079`–`083`、`PM-SC-027`、`PM-SC-028`、`PM-SC-030`、`PM-SC-031`、`PM-SC-033`；不新增 Product requirement。

实现复审确认：typed code 只来自既定 Program/Media/Preflight owner 闭集，caught 只接受四个 phase exception code；有效 admission 为 `failed`，stale/closed/terminal late 为 `terminal` 且 `late_discarded=true`，late 事件只进入 Debug，不改 File/View/Details/Copy 或业务终态。correlation 来自冻结 admission snapshot，刷新和双 tab 隔离；Preview UI 与 Diagnostics 不消费 `str(error)`、`failure.message`、`str(issue)`、provider/OS 原文或完整路径。Entry 只接受已登记 Preview family，frame 文件名允许内部 ASCII 空格但拒绝 `=`、控制字符、非 ASCII、额外字段和结构注入；未接入 playback、Export、Theme、公共 API 或第二路线。

既有回流证据（本轮不重跑）为 §34.1.1 列出的六份源码 `py_compile` 通过，以及五份聚焦测试合计 `247 passed`。retired admission/correlation 尚未显式回收，继续登记为 FDL-07 非阻塞资源审计残余风险，不写成已解决。Preview 完整产品、playback、Export、Theme、FDL-07、正式 smoke、Linux、完整 PySide6 矩阵和发布状态仍未接受；唯一下一门为尚未开始的 `001G2D`。
