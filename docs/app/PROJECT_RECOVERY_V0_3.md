# Project Recovery Contract v0.3

## 1. 文档状态、范围与真实来源

- 契约版本：`movix.project-recovery.v0.3`（候选管理 manifest schema `movix.recovery.candidate.v3`）。
- 状态：Accepted（2026-10-23）；2026-10-24 第一轮复审返修后原位更新（来源身份、保留期限、保护降级）；2026-10-24 第二轮复审返修后原位更新（可用性驱动的保留、独立恢复分支身份、迟到写入的编辑周期归属，见 §13）。
- 产品来源：[`RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md`](../product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) 的 `RDI-REQ-001`–`035`、`RDI-SC-001`–`015`、`029`。
- owner 来源：[`MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md`](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) §6/§13（application-global owners 中的 `recovery index`）与 [`ADR-0003`](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)。
- 兼容政策：[`ADR-0006`](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。未发布的候选管理格式原子替换为 v3 并删除 v2 reader，不保留兼容双路线。
- 当前行为来源：`src/movix/app/project_recovery.py`、`src/movix/app/project_session.py`、`src/movix/app/workspace.py`、`src/movix/ui/qt/_recovery_dialog.py`、`src/movix/ui/qt/_welcome_page.py` 与对应测试。

本文拥有恢复候选的 owner 边界、持久管理格式、状态机、时序与保留政策、与 Save/Close/Exit 的协作、恢复入口行为，以及删除范围的可证明边界。本文不拥有 Project JSON（见 [Project JSON v0.12](../formats/PROJECT_JSON_V0_12.md)）、editing history（见 [Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)）或 Diagnostics 事件 schema（见 [Local Diagnostics Runtime](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)）。

## 2. 目标与非目标

目标：

1. 每个存在未保存持久修改的标签获得本地恢复保护，异常退出后可在下次启动发现并显式恢复；
2. 恢复写入不改变 Project、history、dirty、revision 或普通 Save 能力；
3. 恢复结果是一个新的 dirty 标签，原工程文件永不被覆盖；
4. 候选的数量、期限、空间与清理行为可预测、可证明、只触及自身数据。

非目标：

- 不恢复 selection、playhead、focus、scroll、history、dirty boolean、未接受 AI 候选或后台任务；
- 不恢复上次标签集合（`OPEN-023`）；
- 不提供云备份、账号、上传、遥测或自动崩溃上传；
- 不新增第二个 Project reader/writer、第二套 history 或兼容 codec；
- 不改变 `movix --debug` 终端生命线失效的强退语义（该路径不补写 Recovery）。

## 3. Owner 与依赖边界

```text
movix.core                 Project 真相、ProjectSemanticSnapshot、Project JSON codec
movix.app.project_session  每标签唯一 Project/history/baseline/dirty/revision/commit；
                           内部只读持久会话事实 + 恢复捕获；在编辑提交、Save/Save As
                           成功与终态关闭（CLOSED）三个提交点投递不可变事实
movix.app.workspace        标签集合、path registry、生命周期事务；
                           在标签提交点登记/注销恢复保护
movix.app.project_recovery application-global 恢复 owner：调度、候选存储、候选投影、
                           retention、清理与恢复内容交付
movix.app.workspace_commands Router 命令与 shell effect（不拥有恢复状态）
movix.ui.qt                Recovery 对话框、Welcome 分区、每标签保护状态投影与 i18n
```

- 恢复 owner 是**应用级**唯一实例，由 composition root（`WorkspaceWindow`）构造并注入 `Workspace`；`Workspace` 只负责在标签提交时 `_register_session`，不拥有候选状态。
- 恢复 owner 只读取 `ProjectSession` 的不可变事实（`_SessionPersistenceFact`）与不可变捕获（`_RecoverySnapshotCapture`）；它不修改 Project/history/dirty，不持有 editing façade，不参与命令分派。
- `ProjectSession` 在提交点（编辑提交、Save 成功、Save As 成功、CLOSED）向内部订阅者投递事实；订阅者异常被忽略，绝不让一次已经提交的编辑或 Save 变成失败。该订阅是 app 内私有 seam，不是公开 API。
- Widget、QAction、Signal 和 QDialog 都不是恢复状态真相；它们只投影 owner 的 `observe()`。

## 4. 持久格式

### 4.1 目录

```text
<recovery root>/
    candidates/
        <candidate-id>/              # 32 位小写 UUIDv4 hex
            project.movix.json       # Project JSON v0.12 payload
            candidate.json           # 本契约的管理 manifest
```

- 默认根目录：Windows `%LOCALAPPDATA%\Movix\Recovery`，POSIX `$XDG_DATA_HOME/movix/recovery`（缺省 `~/.local/share/movix/recovery`）。测试通过显式绑定覆盖（见 §9）。
- 每个候选一个目录，目录名是本进程生成的 UUID，不与 Project 名称、路径或 Core ID 同名。

### 4.2 发布顺序

1. 原子创建 `candidates/<candidate-id>/`；
2. 用普通 Save 相同的 prepared/atomic 发布机制写入 `project.movix.json`：编码 → 临时文件 → `fsync` → 重解码校验语义与 `ProjectSemanticSnapshot` 相等 → 原子 no-clobber rename → 发布后身份与字节复核；
3. 原子写入 `candidate.json`（临时文件 + `fsync` + `os.replace`）。

因此 **`candidate.json` 存在且合法**是候选可用的必要条件：崩溃在步骤 1–2 之间会留下“有 payload 无 manifest”的部分候选，它只显示为未完成状态，永远不会被列为成功，也不阻止其他候选或普通 Open。

payload 使用 **来源工程路径的 document context** 编码（而不是候选目录路径），因此工程内相对媒体定位在恢复时仍按原工程目录解析；`ProjectSemanticSnapshot` 与 document context 无关，往返校验不受影响。

### 4.3 管理 manifest

`candidate.json` 是恢复管理信息（`RDI-REQ-008`），不是 Project 字段，也不进入恢复后的 Project 内容：

```json
{
  "schema": "movix.recovery.candidate.v3",
  "candidate_id": "<uuid hex>",
  "project_id": "...", "sequence_id": "...", "timeline_id": "...",
  "display_name": "...",
  "source": {"path": "<posix absolute>", "kind": "canonical", "schema": "movix.project.v0.13"},
  "origin": {
    "path": "<posix absolute>",
    "kind": "canonical|recovered",
    "lineage": "<uuid hex>|null"
  },
  "snapshot_time": "<utc iso8601>",
  "source_modified_time": "<utc iso8601>|null",
  "saved_at": "<utc iso8601>|null",
  "saved_baseline_sha256": "<hex>|null",
  "content_sha256": "<ProjectSemanticSnapshot sha256>",
  "payload_sha256": "<file bytes sha256>",
  "byte_count": 1234,
  "project_revision": 3, "session_revision": 9,
  "lifecycle": "open|superseded|abandoned",
  "lifecycle_time": "<utc iso8601>|null",
  "recovered_at": "<utc iso8601>|null"
}
```

- `content_sha256` 是 Project 语义快照摘要，用于证明“候选内容是否已被某次成功保存包含”。
- `payload_sha256` 是文件字节摘要，用于完整性校验；两者分离，不能互相替代。
- `saved_at` 是本会话观察到最近一次成功 Save 的时间（无 Save 时为 null，界面回退到源文件修改时间）。
- `source` 是**该候选自己的当前文档**（`path`/`kind`），Save As 后取新路径。
- `origin` 是**来源链的起始文档身份**（kind + 绝对路径 + 可选 `lineage` token），与 `project_id` 一起构成 `RecoverySource`。Save As 只改变 `source.path`，`origin` 保持，因此同一标签的旧/新路径候选属于同一条链。
- `origin.lineage` 是 owner 生成的持久链 token，只在“文档身份本身不唯一”时出现：每个恢复分支（restore）都是一条独立链；一个**文档身份已被另一条链占用**的新标签（例如 Save As 到新路径后又重新打开原路径）也是独立链。占用判定使用该 owner 当时已掌握的全部事实——活动来源链（其起始文档身份与当前路径）与已记录的候选；因此“Save As 已完成、新路径候选尚未发布或仍在写入”的窗口同样被正确隔离，来源隔离不依赖下一次快照是否已经完成。token 随每个候选写入 manifest，因此重启后这些候选仍按同一条链分组，不依赖任何进程内状态。`lineage` 为 null 表示该链由文档身份本身标识，同一文件跨运行、跨标签的候选自然归为一组。
- 分组、生命周期标记、Save 覆盖与清理范围都用完整的 `RecoverySource`（包括 `lineage`）。路径不单独用作分组或删除范围，任何删除都以候选 id 或精确来源链为目标，不做前缀/片段匹配（`RDI-REQ-005`、`018`、`025`、`029`、`RDI-SC-008`）。

## 5. 候选状态机

| 状态 | 含义 | 可恢复 |
| --- | --- | --- |
| `USABLE` | manifest + payload 完整，摘要校验通过 | 是 |
| `PENDING`（manifest 缺失） | 发布未完成（写入中或崩溃遗留） | 否 |
| `PENDING`（`VERIFY_IN_PROGRESS`） | manifest 与 payload 均完整，仅摘要校验被扫描预算推迟 | 是（显式恢复时先完整校验） |
| `CORRUPT` | manifest 缺失/invalid、payload 缺失、大小或摘要不符、无法解码 | 否 |
| `UNREADABLE` | 权限或 I/O 失败 | 否 |
| `EXPIRED` | 超过 30 天保留窗 | 否 |
| `SOURCE_MISSING` | 源工程文件缺失（用于提示，内容本身仍可用） | 是（恢复后第一次保存必须 Save As） |
| `SUPERSEDED` | 已被成功 Save 覆盖，保留 7 天 | 是（只读安全副本，保留窗内可回看） |
| `ABANDONED` | 用户关闭时明确放弃，保留 7 天 | 是（只读安全副本，保留窗内可回看） |

- **发布未完成与尚未校验是两件事**：一次扫描对每个候选目录做 `readdir` + `stat` + 读取自身 manifest；payload 摘要校验受 `max_scan_verification_bytes`（默认 64 MiB）预算约束，超出预算的**完整**候选标为 `PENDING`/`VERIFY_IN_PROGRESS`，由显式恢复动作在打开前完整校验。只有 manifest 缺失的目录才是“发布未完成”的 partial，才进入自动清理的第一步；等待校验的完整候选在任何清理路径中都不被当作 partial 删除。
- **可用性是独立于生命周期的保留维度**：每个目录按可证明的恢复价值分为“已确认可用”“校验延迟”“来源不可用（损坏/缺失/不可读）”三档。较新的损坏、缺 payload 或不可读目录永远不会成为“最后可用候选”，也不会成为被保留的生命周期安全副本；同链存在校验延迟的更新副本时，已确认可用的副本与它各自独立受保护，前者不会因此失去保护（`RDI-REQ-018`）。
- 一个坏候选只影响自身：manifest invalid 的候选不进入分组统计，其他候选、Welcome、普通 Open 与恢复目录本身都不受影响。
- 损坏候选仍可查看详情和放弃（`RDI-REQ-035`）。

## 6. 保护时序

策略数值（`ProjectRecoveryPolicy`，锁定自 `OPEN-013-C`）：

| 参数 | 值 |
| --- | --- |
| 首次候选期限 | 首次 dirty 后 120 s |
| 周期保护 | 同一 dirty episode 内每 300 s |
| 重要变化 quiet | 30 s |
| 普通候选最小间隔 | 120 s |
| 失焦/休眠补拍门槛 | 60 s |
| 写入超时 | 120 s |
| 失败重试间隔 | 30 s（显式 Retry 立即重试） |
| 扫描校验预算 | 64 MiB |

- **dirty episode**：session 由 clean 变为 dirty（或标签打开即 dirty）开启一个 episode；成功 Save/Discard 结束它。episode 的第一个候选受 120 s 承诺约束，同一 episode 的后续候选按 300 s 周期。
- **候选归属于捕获时的 episode**：每次写入在捕获时记录当时的 episode。写入结果迟到时（例如旧周期写入被阻塞、期间 Save 成功并开始新编辑），该候选按捕获时的 episode 保存并按其内容获得正确生命周期，但**不**代表新 episode 已受保护：它不清除新 episode 的降级投影，不重置新 episode 的首份副本承诺，也不推迟新 episode 的 2 分钟期限。旧候选内容若已包含在期间的 Save 基线中，按正常覆盖证明标为 `SUPERSEDED`。
- 重要持久修改（媒体导入/重定位/替换/重选/移除、批量放置与删除、轨道结构变化、字幕与图文批量编辑）单独标记，quiet 30 s 后可提前形成候选，但不早于距上一个成功候选 120 s。
- 高频编辑按 tick 合并：不因每次按键或拖动各写一份。
- 每个 dirty 标签独立计算资格；后台标签不因当前标签正在播放或运行长任务而失去保护。
- 应用失去前台且自上一个保护点（或首次 dirty）已满 60 s 时，做一次尽力补拍。
- **产品期限与 I/O 超时是两个独立概念**：上表的 120 s/300 s 是用户可观察的产品承诺，`write_timeout_seconds` 只是单次写入自己的 I/O 预算。期限到达而仍无 usable 候选时，无论写入是否在进行中，都立即投影 `PROTECTION_STALE`（界面“恢复保护未更新 + 最近成功时间 + Retry”），不增加隐性宽限，也不等待 I/O 超时；写入不被中断，成功结果到达后立即恢复 `PROTECTED`（迟到成功同样采纳）。超过 I/O 预算的尝试只是被标记为超时并保留观察，不会因为超时而丢弃已经成功发布的候选。
- `RecoveryProtection.next_due_time` 投影当前 episode 的下一个产品期限，供界面显示；它不是新的宽限。

## 7. 保留、预算与清理

锁定值（`OPEN-013-R`）：每来源链 8 个、全局 80 个、最长 30 天、总预算 2 GiB、安全空闲 `max(10 GiB, 卷容量 5%)`。产品的“每工程 8 个”在本契约中按来源链计算：文件复制与 recovered 分支是独立来源，不共享该配额。

自动清理顺序：

1. 本 owner 准确拥有且已超过 900 s 的 partial 目录（发布未完成：manifest 缺失的写入中断遗留）；
2. 已过期且不受保护（“最后可用”指未过期的最新候选）的候选；
3. 已由成功 Save 覆盖或明确放弃、且超过 7 天生命周期保留窗的副本；
4. 同一来源链最旧的非保护候选；
5. 全局最旧的非保护候选。

约束：

- 每个**来源链**（`RecoverySource`）的“最后可用候选”始终受保护：该链中最新**已确认可用**的未过期候选，以及最新校验延迟的完整候选，两者各自独立受保护（前者不因后者的存在而失去保护）；若两者都不存在，则保护最新的“来源不可用”（不可读）目录作为最后线索。损坏/缺 payload 的目录永不受保护。当所有可清项都受保护时停止新增写入并报告，不越权删除 Project、媒体、日志或普通 cache。
- **7 天保留窗从对应的 Save/Discard 生命周期事件（`lifecycle_time`）起算，而不是从快照时间**：一个快照很旧但刚被 Save 覆盖或被用户选择保留的候选仍享有完整 7 天。
- **每个来源链只保留最新一份可用安全副本**：已覆盖副本与已放弃副本各自按“最新已确认可用”选择；校验延迟的更新副本可以并存，损坏/缺失副本从不成为被保留的副本；其余同生命周期副本内容已被证明冗余，属于可清项（`RDI-REQ-022`、`027`）。
- 未被任何 Save 覆盖的候选（`lifecycle=open`）永不被“生命周期保留”路径释放；它们只按 30 天过期、数量/预算/空间压力或用户显式清理离开。
- 空间低于安全余量或数量/预算超限时先清理可清项，仍不满足则停止新写入并给出可操作原因（`RecoveryProtectionState.BLOCKED`）；
- 用户显式清理（单候选、单来源链、全部）在确认框里显示数量、预计释放量与影响；危险动作不是默认焦点；
- 清理结果逐项报告已删除 / 已不存在 / 失败与释放字节，不把部分成功说成全部释放。

## 8. Save、Close、Discard 与 Exit

- **Save / Save As 成功**：只有 `content_sha256` 等于新保存基线摘要、且属于该标签来源链的候选被标为 `SUPERSEDED`（内容被证明包含在新基线中），保留 7 天；更早或不同内容、以及同 ID 其他来源的候选保持未解决。Save 失败不删除任何候选，也不把失败目标当成基线。
- **Save As 之后继续编辑**：后续候选记录新路径（`source.path`），但 `origin` 与来源链不变，因此旧/新路径候选同组、同配额、同清理范围。
- **正常 clean Close**：不产生新候选，不把已保存的工程显示成 dirty；被覆盖的候选仍在“已保存安全副本”分组。终态关闭投递一次 `CLOSED` 事实，恢复 owner 因此结束对该标签的保护。
- **Discard**：关闭 dirty 标签时先询问用户“保留最新副本 7 天 / 删除这些副本”，默认选中保留。保留的候选归入“已明确放弃的编辑”分组，不自动打开；删除在本标签消失后执行且只作用于该来源链。终态关闭的 `CLOSED` 事实携带关闭时的 dirty 状态，所以“保留”路径由 owner 把该来源链中仍为 `open` 的候选标为 `ABANDONED`（生命周期时间=关闭事件），其他来源链不受影响；每一来源链只有最新一份放弃副本进入 7 天保留。
- **Exit**：逐标签复用同一 Close/Discard 语义；Exit 不额外强制新增候选。
- **异常中断**：不做任何清理或标记，磁盘上已原子发布的候选就是下次启动的输入。

## 9. 启动发现与恢复

- 启动不自动打开标签、不自动选择候选、不覆盖任何 `.movix` 文件。
- Welcome 的“恢复未保存的工作”分区与 New/Open 使用不同区域、文案和动作，只显示可恢复候选的工程名、时间与状态；同名来源链用与恢复对话框相同的路径尾段消歧。`Review recovery candidates…` 打开恢复管理对话框。
- 恢复管理对话框按**来源链**分组（`RecoverySource`，含 `lineage`）、组内按快照时间从新到旧，显示规范来源名、快照本地时间、与最近成功保存的关系、状态（文字 + 说明）、估计大小与可用动作；同名的不同来源链不会被合并成一行：重名时组标题补必要的来源路径尾段，同一文档的多条恢复分支再补该分支持久链 token 的稳定短标识。Details 显示来源、时间、保存关系、路径可用性与失败原因，不要求阅读 traceback。
- Recover 只接受完整、可读、兼容且当前可恢复的候选（`USABLE`、等待校验的完整候选，以及保留窗内的已覆盖/已放弃只读安全副本）；成功后创建新的 dirty `RECOVERED` 标签：空 history、无保存基线、selection/playhead 按普通打开初始规则。
- 恢复标签**不占用源工程路径**：它以 label-only 身份登记，因此再次 Open 原工程仍是普通 Open，而恢复标签的第一次普通 Save 被 `ProjectSession` 结构化拒绝（`SAVE_AS_REQUIRED`），必须走 Save As；源文件字节不变。
- 恢复失败保持原标签与文件不变，并给出稳定原因（不可用候选、写入失败、workspace revision stale 等）。
- 候选数量、期限与空间边界由 §7 拥有；界面在同一对话框里显示当前用量与上限。

## 10. 失败、并发与多实例

- 恢复写入在单一有界后台线程执行（队列上限 4），UI 线程只做不可变捕获与投影；准备/发布/清理失败都转为 typed 结果，绝不改变 Project 或普通 Save。
- 迟到写入结果只在对应标签仍被保护时被采纳；标签关闭后迟到结果被丢弃，不复活保护、不冒充该标签的候选。被采纳的迟到结果按其捕获时的 episode 归属（见 §6），并按其内容参与正常的覆盖证明。
- 每次尝试失败后按 30 s 退避重试，不每秒重写；`Retry` 由用户显式触发，并替换仍然被跟踪的尝试（包括已超过 I/O 预算的尝试）。
- 两个实例共享同一恢复目录时：候选目录名是各自生成的 UUID，payload 以原子 no-clobber 发布，因此不会互相覆盖；删除前重新读取 manifest 复核 `candidate_id` 与目录名一致，并要求目录内只包含本 owner 命名的文件，否则拒绝删除。扫描与删除之间仍有 TOCTOU 窗口，本契约不宣称完全消除，只保证不会因为文件名或路径片段扩大删除范围。
- 系统时钟回退只会让候选“变新”，不会导致提前删除（年龄判断使用 wall clock，过期需要真实超过 30 天）；时序判定使用注入的单调时钟，期限与保留窗全部由该注入时钟/挂钟驱动并可在测试中完全控制。

## 11. 安全与隐私

- 恢复内容只包含 Project 持久内容；诊断、日志与界面不记录完整 Project 或媒体字节。
- 恢复对话框显示来源工程名、必要父目录与完整路径，这是用户本地操作面（`OPEN-014-P` 方案 B 允许本地 Details 显示），不进入 Copy/日志/上传。
- 不新增网络请求；全部能力离线可用。
- 删除只作用于 `candidates/` 下、目录名为 32 位小写 UUID、且只包含 `project.movix.json` / `candidate.json` / 本 owner 临时文件名的目录；单来源清理只接受精确 `RecoverySource`，任何不满足条件的目录都会被跳过并报告失败。

## 12. 测试与验收入口

- 领域/存储：`tests/app/test_project_recovery_store.py`、`tests/app/test_project_recovery_owner.py`
- 来源身份/清理范围/独立恢复分支/Save As 窗口：`tests/app/test_project_recovery_identity.py`
- 保留政策、可用性与“未完成发布 vs 尚未校验”：`tests/app/test_project_recovery_retention.py`
- 迟到写入的 episode 归属：`tests/app/test_project_recovery_owner.py`
- Workspace 与跨进程：`tests/ui/test_project_recovery_semantic.py`、`tests/app/test_project_recovery_crash_restart.py`（真实子进程 `tests/app/_project_recovery_crash_child.py`）
- i18n：`tests/ui/test_qt_translation.py::test_zh_cn_recovery_strings_use_runtime_catalogue`
- 汇总证据：[2026-10-23 Project Recovery 验收摘要](../../tests/manual_smoke/2026-10-23-project-recovery.md)

## 13. 决定记录与剩余边界

已决定：

1. **owner**：恢复调度/存储/索引/清理是一个 application-global owner（`movix.app.project_recovery`），由 composition root 构造并注入 `Workspace`；未选择“每 session 一个恢复 owner”，因为候选预算、保留与清理是全应用共享的资源政策，per-session owner 会让跨标签清理无法成立。
2. **格式**：每候选一个目录 + 独立 manifest，索引由扫描派生；未选择单一全局索引文件，因为坏索引会连累全部候选，且“外部删除后索引不得冒充存在”需要额外对账。
3. **发布**：复用普通 Save 的 prepared/atomic 发布机制（新增仅一个 `document_context` 入参），不引入第二套原子发布或第二套 codec。
4. **恢复标签身份**：恢复标签不占用源路径（label-only identity），因此 Save As 保护由既有 `SAVE_AS_REQUIRED` 机制保证，而不是新的路径规则。
5. **来源身份**：分组/标记/覆盖/清理的唯一范围是 `RecoverySource` = Core `project_id` + 来源链起始文档的 kind 与绝对路径 + 可选持久 `lineage` token。只按 `project_id` 会把文件复制、原工程与 recovered 分支当成同一来源而互相清理；只按路径会破坏 Save As 连续链；只用路径+kind 会让同一文档的两条恢复分支、以及“Save As 后重新打开旧路径”的新标签与已移动链共享同一条链。owner 不改写 Core ID，也不用路径片段或名称扩大范围。
6. **链 token 的授予**：文档身份本身能唯一确定链时 `lineage` 为 null（同一文件跨运行仍归一组）；每个 restore 分支、以及文档身份仍被另一条链占用的新标签，由 owner 生成一次 UUID 并写入其后每个候选的 manifest。占用判定使用唯一 `ProjectRecoveryOwner` 已掌握的事实：活动受保护标签的来源链（起始文档身份 + 当前路径）与已记录的候选。它不是“只看已发布候选”，因此 Save As 之后、新路径候选尚未发布或写入仍在进行时重开旧路径的新标签同样被隔离；也不是“持久身份依赖进程内状态”，因为 token 一旦授予即写入 manifest 并在重启后由候选携带。判定不新增第二 owner、不在开标签时读盘、不使用进程内临时身份，token 一旦确定即不再变化，因此 Save As 前后同链、重启后可发现、并可与另一条同身份链完全隔离。
7. **保留期限**：生命周期保留窗以 `lifecycle_time`（Save/Discard 事件时刻）起算；每一来源链按可用性保留最新一份已确认可用安全副本（已覆盖、已放弃各自一份），校验延迟副本可并存，损坏/缺失副本从不成为被保留副本；未覆盖的编辑永远不由该路径释放。
8. **保护降级**：产品期限与 I/O 超时分离，期限到达即投影降级并保留进行中的写入，迟到成功恢复投影；不引入额外宽限，也不缩短已锁定的 2/5 分钟边界。
9. **可用性驱动的“最后可用候选”**：保留规划按“已确认可用 / 校验延迟 / 来源不可用”分别处理；较新的损坏、缺 payload 或不可读目录不会顶替已确认可用的候选，也不会占据生命周期安全副本的位置（`RDI-REQ-018`）。
10. **写入归属捕获时的 episode**：写入结果只代表它被捕获时的 dirty episode；迟到结果不改写新 episode 的降级投影、首份副本承诺或期限，只按自身内容参与覆盖证明。
11. **覆盖证明**：只有内容摘要与新保存基线相等的候选会被标记为“已保存安全副本”，不做启发式推断。

剩余边界（未在本轮关闭）：

- 恢复管理入口目前通过 Product Menu 命令与 Welcome 分区进入，没有独立“恢复”页面或工程级分组视图；
- 30 天过期候选会被自动释放（数量/期限是不可越过的上限），不是永久保留；
- 恢复写入失败不会写入新的 Diagnostics 事件 family：失败原因通过恢复 owner 的 typed 状态与界面投影表达，避免在未获产品接受前扩张日志 schema；
- 来源链在跨进程重开后按“起始文档身份/已记录 token”重新推导：同一标签内 Save As 的旧/新路径属于同一条链；重启后打开新路径得到该文件自己的链（旧路径候选仍以各自的来源路径成组显示），而一个已写入过候选的恢复分支在重启后仍按它的 token 归组，新的一次 restore 则是一条新链；
- 链 token 的判定使用“活动来源链 + 已记录候选”两类事实：若一条已移动链既没有活动标签、也没有任何已记录候选（例如它在 Save As 后再未写过候选就被关闭，且旧路径候选也已被清理），则不再有证据把同一路径的新标签与它区分，此时两者按同一文档身份合链——该链已无残留候选可被误删；
- 丢弃（Discard 删除选项）在标签消失后按来源链执行；若此时仍有该链的迟到写入被采纳，owner 的迟到结果规则生效（不复活标签），该链不会因此被扩大清理范围；
- 物理 Windows 窗口、DPI、真实 native 文件对话框、真实断电与磁盘故障仍按仓库规则由人工或环境相关验收覆盖，offscreen 与自动注入失败不能替代这些证据。
