# Movix Delivery Queue, Preset and Report v0.1 契约

## 1. 状态与范围

- 契约版本：`movix.delivery.v0.1`（`DELIVERY_CONTRACT_VERSION`）；用户 preset 文档 `movix.delivery_presets.v0.1`；完整报告 `movix.delivery_report.v0.1`；近期摘要 `movix.delivery_summary.v0.1`。
- Python 公共入口：`movix.export`（`movix.export.__all__` 是唯一名称 oracle）。
- Qt 公共入口：`movix.ui.qt.ExportPanel`；产品 composition 是 `WorkspaceWindow` 与每标签 `_WorkspaceExportRuntime`。
- 上位产品：`docs/product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`（`EDL-REQ-001`–`EDL-REQ-150`、`EDL-SC-001`–`EDL-SC-043`）。
- 本契约固定 FC-08 的用户可观察行为：交付用途/preset 生命周期、显式 Sequence In/Out、冻结请求、当前会话队列、多文件（一个视频成片 + 可选 SRT）交付、重试/当前工程新建/旧版本新目标、近期终态摘要、用户显式保存完整报告，以及这些行为与 Project/history/dirty、Workspace 生命周期和唯一 Export coordinator 的边界。
- 一个请求只产生一个视频成片：`DeliveryCaptionPolicy` 的 `burn_in`/`burn_in_and_sidecar` 产出 Burn-in 成片，`none`/`sidecar` 产出 clean 成片。需要 clean 与 Burn-in 两种画面时用户分别创建两个交付任务；不存在“同一请求同时产出 clean + Burn-in + SRT”的目标模型。
- 非目标：不定义新的编码 provider、云端上传、工程交换、embedded captions、通用命名版本工作台或跨工程批次；不改变 `ExportPlan`/backend/profile 契约已固定的编码语义。

## 2. owner 与依赖

| 真相/职责 | 唯一 owner | 不得成为 owner |
| --- | --- | --- |
| 交付用途、preset 内容与 preset 文档 | `movix.export.delivery` | Panel、Project、history |
| 交付范围（全 Sequence / 显式 In/Out）与冻结请求 | `movix.export.delivery` | Panel 草稿、Timeline selection/playhead/marker |
| 当前会话队列、任务身份、逐目标结果、近期终态摘要 | `movix.export.delivery_tasks`（`DeliveryTaskOwner`） | Panel 行号、线程、文件名、Workspace |
| 完整报告 | `movix.export.delivery_report` | Project JSON、Save baseline、recovery |
| 单个 job 的 plan/state/progress/error/receipt | 每标签 `ExportCoordinator` | `DeliveryTaskOwner` |
| 标签集合、Close/Exit、全应用单 active Export | `Workspace` | runtime、Panel、owner |

依赖方向：

```text
movix.export.delivery  -> core, program, media, export.models/planning/report
movix.export.delivery_tasks -> delivery, export.report
movix.export.delivery_report -> delivery, export.report
movix.ui.qt._workspace_export -> movix.export (coordinator + delivery)
movix.ui.qt.product_shell -> Workspace + delivery owner + per-tab runtime
```

`movix.export` 仍不依赖 `movix.app`、Qt 或 PyAV 公共对象；`movix.app` 仍不依赖 `movix.export`。队列 owner 不执行 backend：执行只由发起标签的 `ExportCoordinator` 完成。

## 3. 用途、preset 与设置

`DeliveryPurpose` 是闭合枚举：`LOCAL_REVIEW_SHARE`（本地审阅/分享）、`HIGH_QUALITY_MASTER`（高质量本地母版）、`CAPTION_DELIVERY`（字幕交付）。

`DeliverySettings` 只保存当前 provider 能执行的闭合设置：

```text
container      = mp4
video_codec    = h264
audio_codec    = aac_lc
video_quality  = standard
color_target   = sdr_bt709
captions       = none | burn_in | sidecar | burn_in_and_sidecar
```

`assert_supported_settings` 对任何其他组合抛出 `DeliveryValidationError(delivery_settings_unsupported)`；不存在静默换 provider/codec/尺寸/帧率/丢音频/省略字幕的路径。画布与帧率来自冻结的 `ProgramSettings`（`ExportPlan` 已有语义），preset 不保存 Project、Sequence、目标路径或主要 Caption Track 身份。

`DeliveryPreset` 由 `preset_id`、`name`、`purpose`、`settings`、`builtin` 组成。内置 preset 使用保留前缀 `movix.delivery.`，永远只读；用户 preset 使用 `user.delivery.`。`DeliveryPresetLibrary` 的规则：

- `copy_builtin` 返回一个未保存的用户副本（唯一名称）；
- `save_user` 拒绝内置 id、内置 preset 本身和与任何 preset 重名的名称（大小写与首尾空白不敏感）；
- `delete_user` 只删除用户 preset；
- 恢复默认只重新选择内置 preset 的原始设置，不删除或覆盖用户 preset；
- `DeliveryPresetStore` 只持久化用户 preset；文档严格校验字段集合、版本、枚举和设置支持性，任何未知/缺失字段都被拒绝；
- 被拒绝的用户 preset 文档只使该文档失效：`load` 返回空用户 preset 并记录 `delivery_preset_document_unreadable`，产品仍以只读内置 preset 启动，且不经 load 改写或删除用户字节；只有下一次显式保存才以原子替换覆盖它；
- 任务在入队时冻结的是 `settings` 值，而不是 preset 引用：之后修改、重命名或删除 preset 不改变任务。

## 4. 范围与冻结请求

`DeliveryRange` 是 `FULL`（默认，精确 `[0, 节目内容结束时间)`）或 `EXPLICIT`（精确整帧 In/Out）。`resolve(edit_rate, program_end)`：

- 空节目 → `delivery_range_empty`；
- `end <= start` → `delivery_range_empty` / `delivery_range_reversed`；
- 负帧、`end` 越过节目内容结束或 `start` 不早于节目内容结束 → `delivery_range_out_of_bounds`；
- playhead、Timeline selection、work area、marker、viewport 和 Source range 永远不参与推导。

`preview_delivery_request` 在不接触目标文件的前提下验证设置、Program 归属、范围一致性、caption 就绪和 plan，并返回 `DeliveryPreview`；`freeze_delivery_request` 在其上加入目标 observation、Project 值、source context 和关联身份，得到不可变 `DeliveryFrozenRequest`：

```text
request_id / tab/session/runtime/generation / project/sequence/timeline identity
project_revision / project_name / project_dirty / project_path
frozen Project value + source context id/revision
preset id/name + purpose + DeliverySettings
requested_range (精确 TimeRange) + DeliveryProgramSummary
ProgramEvaluationSuccess + ExportPlan (含 program_start)
media requirements (asset/stream/kind/path)
caption track/language + 已裁剪并平移到输出时间线的 cues
video target path + observation
可选 sidecar target path + observation
```

`DeliveryFrozenRequest.__post_init__` 强制 plan 的 `timeline_duration`/`program_start` 与 `requested_range` 一致、Project 值拥有冻结身份、sidecar 目标与 `captions.sidecar` 严格配对。冻结不改 Project、history、dirty、revision 或 recovery。

### 4.1 ExportPlan 范围扩展

`ExportPlan` 新增 `program_start: Time`（默认 `Time.zero()`）。显式范围导出的 `RenderSegment` 被平移到以 0 起始的输出时间线，`program_start` 保留绝对节目起点，caption/graphics layer 的时间仍是绝对节目时间；`resolve_export_video_frame` 用 `program_start + timeline_time` 选取 caption/graphics。全 Sequence 导出 `program_start == 0`，既有 plan 语义不变。

## 4.2 目标级预检与执行（2026-11-01 复审）

一个请求的 target 是彼此独立的文件，冻结请求用 `DeliveryTargetKind`（`video`/`caption_sidecar`）显式记录本次要交
付哪些文件；`target_kinds` 决定任务的目标集合，已发布的文件不会被后续请求隐含包含。

| 层级 | 归属 | 典型事实 |
| --- | --- | --- |
| 请求级（阻止创建/启动整个请求） | `preview_delivery_request`/`freeze_delivery_request` | 设置组合、缺少主要 Caption Track、caption cue 在冻结范围内为空、范围非法、Program 不匹配、目标与源媒体冲突、目标重名/未观察 |
| 目标级（只影响该文件） | 每个 target 的预检/执行 | 目标 observation 在确认后变化、burn-in 字体/字形不可靠、媒体/解码/编码/能力失败、SRT 文本/发布失败 |

规则：

- burn-in 字体/字形可用性是**实时环境观察**（`evaluate_burn_in_blocker`），不是冻结请求内容：preview/检查时报告，
  每次真实启动、队列启动和失败项补交时都重新观察；Project、字幕样式/文本、范围、Program 与目标身份不变。
- 请求同时包含视频与 SRT 时，burn-in 字体/字形不可靠只阻止**视频目标**（`export_caption_font_unavailable`），
  合法 SRT 仍独立发布；任务按逐目标事实聚合为 `PARTIALLY_SUCCEEDED`。
- 只请求 burn-in 视频（无 sidecar）且字体不可靠时，没有可交付目标，仍按请求级 `CAPTION_FONT_UNAVAILABLE` 阻止，
  不创建无意义任务。
- 视频执行失败（媒体/编码/验证/目标 stale）不阻止已经就绪的 SRT；SRT 失败/失败清理不回滚已发布的视频。
- 每个目标独立复查 observation、独立记录 `published/failed/cancelled/not attempted` 与自己的 cleanup report。
- sidecar-only 恢复请求不消费媒体，因此不重跑 Program/media admission，只使用冻结 cues 与 sidecar 目标 observation；
  含视频目标的请求仍执行完整媒体/能力 admission。

## 5. 状态、队列与任务动作

`DeliveryTaskState`：`QUEUED`、`PREFLIGHT`、`PREPARING`、`RUNNING`、`CANCELLING`、`SUCCEEDED`、`PARTIALLY_SUCCEEDED`、`FAILED`、`CANCELLED`、`STALE`。`DeliveryTargetState` 逐文件：`PENDING`、`PUBLISHED`、`FAILED`、`CANCELLED`、`NOT_ATTEMPTED`。

- 未完成队列只存在于当前应用会话；`DeliveryTaskOwner` 不持久化 pending/running 任务，重启后队列为空。
- 非终态转换固定为 `QUEUED → PREFLIGHT → PREPARING → RUNNING`，取消可从任一非终态进入 `CANCELLING`，terminal 由逐目标聚合得到：
  - `QUEUED`：已冻结、等待全应用唯一 active Export slot；
  - `PREFLIGHT`：已取得 slot，用冻结 Project/source context 重新证明 Program、媒体和 capability 仍有效（不一致即以 `delivery_program_changed` 阻止）；
  - `PREPARING`：冻结事实已证明，正在做进入渲染前的真实准备工作——Burn-in 字体/字形环境观察、逐目标 observation 授权、sidecar 输出计划解析，以及 coordinator 侧的编码计划/profile/能力解析、目标复查和媒体/编码器打开；它不是装饰性阶段，生产路径必经它；
  - `RUNNING`：backend 已进入渲染/写出等执行阶段。
- `DeliveryTask.phases` 记录真实到达过的阶段序列（相邻重复不重复记录），报告据此解释 PREFLIGHT/PREPARING/RUNNING 事实；取得唯一活动 slot 后任务立即进入 `PREFLIGHT`，不会在占用 slot 期间继续显示为 `queued`；
- 一个任务只有在其目标全部 `PUBLISHED` 时才是 `SUCCEEDED`；已发布 + 失败/取消/未尝试的混合结果是 `PARTIALLY_SUCCEEDED`，绝不显示为完整成功。
- `DeliveryTargetOwner` 只由并发安全的 GUI 线程调用方驱动；后端事件仍只按 exact job identity 生效。
- 取消是协作式的：`CANCELLING` 直到真实 terminal；已发布文件保持发布，其余项准确标为 `CANCELLED`/`NOT_ATTEMPTED`。
- 取消视频阶段：coordinator 协作取消，未开始的 SRT 保持 `NOT_ATTEMPTED`，不创建 sidecar 文件。
- 取消 SRT 发布阶段：发布已不可安全中断，任务保持 `CANCELLING` 直到真实结果返回；已真实发布的 SRT 记录为
  `PUBLISHED`，任务绝不虚报“已撤销”该文件；全部目标最终均已发布时终态仍为 `SUCCEEDED`（取消来迟）。
- 整个交付任务（而不是视频 coordinator）是 Workspace 的活动任务：SRT 发布期间仍持有全局 slot、仍出现在
  Close/Exit 的任务清单中、`EXPORT_CANCEL` 仍可用，直到全部目标真实 terminal 才释放 lease/允许关闭 runtime。
- 关闭/退出等待使用既有 lifecycle 事件循环，不阻塞 GUI 线程；`_WorkspaceExportRuntime.close()` 在任务非 terminal 时
  明确拒绝，而不是提前写终态或丢弃真实发布结果。
- 排序、移除、暂停只改变尚未开始的任务调度；已冻结输入、目标和设置不变。
- 关闭 origin 标签时该标签的 queued 任务标为 `STALE`（`origin_tab_closed`），不会复活标签；关闭其他标签不影响任务。
- 正常 Exit 在既有 Exit 对话框上追加“X 个排队交付任务将被丢弃”的说明；active Export 继续使用既有 Close/Exit 生命周期。

### 5.1 三个恢复动作（整请求 / 新目标 / 当前工程）

- **重试原任务**（`DeliveryTaskOwner.retry`）：只允许 `FAILED`/`CANCELLED`；新任务、新 `task_id`、新 `request_id`，复用同一冻结 Program/plan/range/settings，只替换用户重新确认的目标 observation。
- **旧版本新目标**（`reexport_to_new_target`）：同样只允许 failed/cancelled，复用冻结 Program/plan/range/settings/captions，建立新布局与新目标 observation 的新任务。
- **按当前工程重新导出**：Panel 的冻结流程重新评估当前 Project/媒体/设置，得到全新请求。

三者名称、目标和输入在 UI 与报告中分别可见，不互相冒充。

### 5.1.1 partial 任务的失败项恢复（2026-11-01 复审）

`PARTIALLY_SUCCEEDED` 任务提供唯一的显式恢复路径 `DeliveryTaskOwner.redeliver_failed_targets`：

- 仅对 `PARTIALLY_SUCCEEDED` 且存在 failed/cancelled/not-attempted 目标的任务可用；`FAILED`/`SUCCEEDED` 任务不显示该动作。
- 新任务、新 `task_id`、新 `request_id`；复用同一冻结 Program/plan/range/settings/caption cues。
- 新请求的 `target_kinds` **只包含失败项**；已发布目标不在请求内，因此后续执行不可能暗中覆盖它们。
- 每个被恢复的目标都需要用户重新确认的 exact observation；已存在文件仍需显式覆盖确认。
- 恢复任务与其他任务一样经过完整 preflight（媒体/能力、目标检查）与 admission，不是自动重试，也不续写半成品。
- 恢复的视频目标在启动时重新观察 burn-in 字体/字形：观察已恢复则允许执行；仍不可用则只把该视频目标记为
  `export_caption_font_unavailable` 并结束该恢复任务，不创建/重写 SRT，也不回写原任务。
- sidecar-only 恢复不消费媒体也不评估字体，只使用冻结 cues 与 sidecar 目标 observation。
- 已发布的 SRT 不在恢复请求内，因此不会被重写或重新验证；原任务的逐目标失败事实与用户已保存的旧报告保持不变。
- 报告与 UI 使用同一组事实：原任务保持 `PARTIALLY_SUCCEEDED`，新任务独立记录 `SUCCEEDED`/`FAILED` 等终态。

### 5.2 执行时的重新验证

Queued 任务与 Retry 在启动前用冻结的 Project 值和 source context 重新执行 Program/媒体/capability preflight；结果 Program 必须与冻结 Program 相等，否则以 `delivery_program_changed` 阻止。目标 observation 在 `ExportCoordinator.start` 与 backend 发布前复查；确认与发布之间的外部竞争窗口沿用 `EDL-REQ-028`。

## 6. 多文件交付与发布

同一冻结请求最多产生两个目标文件：

- 一个 MP4 成片：`none`/`sidecar` 为 clean（无字幕）成片，`burn_in`/`burn_in_and_sidecar` 为 Burn-in 成片；同一请求内不产出两份视频；
- 当 `captions.sidecar` 时一个同目录同 stem 的 `.srt`。

逐文件预检 → 临时写入 → 原子发布 → 逐项结果：

- 视频走既有 `ExportCoordinator`/backend 的验证、no-clobber、fsync、同目录临时文件和 atomic publish；
- sidecar 走既有 `export_caption_sidecar` 原子边界，携带**冻结的**裁剪/平移 cues，而不是重新读取 Project；
- 视频成功后才提交 sidecar；sidecar 失败只把该目标标为 `FAILED`，不回滚视频、不重写 Project；
- 每个目标独立记录 `size_bytes`、`error_code`、`error_details`、`target_preserved`、`temporary_cleaned`、残留 artifact 和 `open_error_code`；
- Open Output 使用已发布视频的准确目标；打开失败只作为独立状态/诊断，不反转 `SUCCEEDED`。

## 7. 近期摘要与完整报告

`DeliverySummaryStore` 只持久化终态摘要，默认 `<app-data>/Movix/delivery/delivery_summaries.json`：

- 最多 20 项且最长 30 天，任一边界先到即清理（`prune_delivery_summaries`）；
- 摘要只记录 `project/sequence/purpose/preset/range/目标文件名/state/finished_at_ms/error_code`，不记录完整路径；
- 用户可手动清除摘要；清除摘要不删除用户保存的完整报告；
- 文档严格版本化并拒绝未知字段；被拒绝的摘要文档同样只使该文档失效（`delivery_summary_document_unreadable`），会话从空摘要开始、产品照常启动，且 load 不改写原字节；未完成队列在任何情况下都不恢复。

`DeliveryReport` 由 `build_delivery_report` 从任务自身 typed facts 生成，`write_delivery_report` 以 UTF-8、fsync、同目录临时文件和 `os.replace` 原子写入用户选择的 `.json`。报告至少包含：任务身份与终态、到达过的阶段序列（`task.phases`：`queued`/`preflight`/`preparing`/`running`/terminal）、冻结时点/版本/dirty、Project/Sequence/Timeline、purpose/preset/设置、范围与帧数、画布/帧率/节目结束、Program 语义计数（video/audio/effects/color/LUT/transition/graphics/caption）、caption 选择与 cue 数、media requirements、provider/profile identity、逐目标任务路径/状态/大小/结果/清理/打开失败。报告不是 Project truth，不清 dirty，不进入 recovery。

## 8. Qt 与 Workspace 边界

- `ExportPanel` 只拥有草稿：用途、preset、设置、范围、caption 策略、目标路径与所选任务行；不创建任务、不写 Project、不执行 I/O。
- `_WorkspaceExportRuntime` 唯一持有该标签的 `ExportCoordinator`；它消费 owner 的 queued 任务、投影 state 并发布 video/sidecar 结果。sidecar 发布在该 runtime 的私有单线程池执行，结果经 queued signal 回到 GUI 线程。
- `PREPARING` 阶段的真实准备工作由 runtime 做：sidecar 目标在此时解析成唯一的 `CaptionSidecarPlan` 并被执行阶段直接消费，video 目标的编码计划/profile/能力解析与媒体/编码器打开由同一 coordinator 的 backend preflight 完成；Panel 只投影阶段文本，不参与准备或 I/O。
- `WorkspaceWindow` 唯一持有应用级 `DeliveryTaskOwner`、preset 库/存储、queue driver timer，并负责 native 目标/报告对话框、Exit 队列摘要。
- `EXPORT_START` 在全局 slot 被其他标签占用时不再被禁用：命令冻结并加入当前会话队列；slot 空闲但 origin 标签已有 active job 时同样排队。
- Quick Export 复用同一冻结、preflight、coordinator、publication 和报告路径；它只把目标固定为工程同目录的 `<project-stem>-delivery.mp4`，存在时仍需显式覆盖确认。
- 所有新增用户可见静态文本走既有 Qt i18n（`ExportPanel`/`WorkspaceWindow` 上下文），zh_CN catalogue 与 `.qm` 同批更新。

## 9. 错误与恢复入口

`DeliveryIssueCode` 是稳定 token（`delivery_settings_unsupported`、`delivery_preset_*`、`delivery_range_*`、`delivery_caption_*`、`delivery_target_*`、`delivery_program_mismatch`、`delivery_task_*`）。目标类问题对外映射到既有 `export_target_*` 命令码，并在 details 中保留 `delivery_reason`。Panel 按 code 显示可执行恢复文案，从不解析 provider/OS 英文 message。

## 10. 验证入口

- `tests/export/test_delivery_models.py`：preset 生命周期/严格文档、设置拒绝、范围解析与拒绝矩阵、目标布局、冻结与范围平移、caption 裁剪/平移、目标 stale、冻结一致性；不可读/未知版本/不支持设置的用户 preset 文档只被拒绝（原字节保留、内置 preset 仍可用、显式保存原子替换）。
- `tests/export/test_delivery_tasks.py`：队列排序/移除/暂停、状态与逐目标聚合（含 partial）、失败未尝试、取消、stale、Retry/新目标身份、近期摘要 20/30 天与清除、摘要 codec 严格性；`QUEUED → PREFLIGHT → PREPARING → RUNNING` 到达顺序与阶段序列（相邻重复不重复记录）、不可读摘要文档、重启后队列为空且只恢复有限终态摘要。
- `tests/export/test_delivery_report.py`：报告内容、严格编码、原子保存、摘要清除不影响报告、Open Output 独立状态；报告携带阶段事实（`task.phases` 含 `preparing`/`running`）；同目录临时文件 + fsync + `os.replace` 的原子写入与替换失败后的临时文件清理。
- `tests/export/test_delivery_backend.py`：真实 PyAV 显式范围导出（30 帧/1080p）与真实 SRT 平移时间。
- `tests/ui/test_qt_delivery_semantic.py`：真实 Workspace 控件的检查、无主要字幕轨阻止、范围冻结与跨标签隔离、跨标签队列顺序执行、占用唯一活动 slot 的任务先进入 preflight 而非继续显示 queued、真实生产路径在渲染前经过并投影出 `preparing`（backend 停在 preflight 时任务与面板同时显示该阶段）、失败重试、Quick Export、报告保存/摘要清除、队列移除、preset 保存/删除/恢复；产品入口在损坏的 delivery 用户文档下仍以只读内置 preset 与空队列启动。
- `tests/ui/test_qt_translation.py`：新增交付文案的 zh_CN catalogue 与英文回落。
- 字体恢复回归（2026-11-01）：`tests/export/test_delivery_models.py` 断言 blocker 只存在于 preview、不进入冻结请求，
  `refreeze_failed_targets` 保持冻结事实；`tests/ui/test_qt_delivery_semantic.py` 以真实 Workspace 路径先让 burn-in
  字体失败且 SRT 成功，再只恢复环境观察并通过“交付失败项”补交视频（视频成功、原 SRT 字节不变、新旧任务/报告身份
  与事实正确），另覆盖字体仍不可用时的拒绝路径。
- 复审回归（2026-11-01）：`tests/ui/test_qt_delivery_semantic.py` 增加“burn-in 字体失败但 SRT 发布成功（真实 Workspace
  路径断言 partial）”“显式恢复失败 SRT 不重跑视频”“延迟 SRT 发布期间 close/exit/cancel”“跨标签队列等待整个任务”
  “视频阶段取消不发布 SRT”“迟到 sidecar 结果被丢弃”；`tests/export/test_delivery_backend.py` 用真实 PyAV 视频与真实
  SRT 失败/补交断言已发布视频字节不变；`tests/export/test_delivery_tasks.py` 覆盖失败项恢复的 target 子集与状态门禁。
