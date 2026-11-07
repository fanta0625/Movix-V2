# Movix Export Coordination v0.1 契约

## 1. 状态与范围

- 契约版本：`movix.export_coordination.v0.1`
- 历史实现阶段：Movix v2 v0.11.3；v0.12.2 Batch C2a/C2b随后增加旧DocumentSession child lifecycle接线
- 历史状态：已于2026-07-16完成自动、真实导出与Windows交互桌面最终验收；v0.11.3及v0.11全阶段最终完成
- 当前状态：per-tab runtime、唯一Workspace global Export lease与原生`WorkspaceWindow`产品composition已经存在；Export Start先取得exact Program并通过offline/delivery shared preflight，READY后才建立plan和提交backend。v0.4-only Media Admission reset已经**Accepted**，001C3已完成Export batch-only admission cutover，001D2完整自动门已通过（`2371 passed、1 skipped`，退出码`0`，唯一skip为Windows symlink权限环境项`WinError 1314`）。001D4正式`movix`入口人工复验已通过；v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`。完整Export / Delivery Product场景仍未完成。
- Python 公共入口：`movix.export`
- Qt 公共入口：`movix.ui.qt.ExportPanel`
- 当前产品composition入口：`movix -> application.main -> WorkspaceWindow -> _WorkspaceExportRuntime`
- v0.12.2 Batch C2a/C2b历史增量：`ExportCoordinator.has_active_job`提供受锁保护的纯只读lifecycle查询，使当时的app可以通过结构化Protocol执行Close Project和Application Exit terminal gate；C2b的app-owned export lifecycle port再消费既有`cancel()`。该增量及其测试证据保留，但其中`DocumentSession`/旧单工程composition已经被当前Workspace架构替代。`movix.export`始终不依赖`movix.app`，既有job/cancel/close状态机不变。

本契约固定第一代桌面导出的job identity、状态、确定性进度、协作取消、重试、错误、单worker和close生命周期，并同步当前Workspace的全应用单active-job admission。当前Qt runtime先消费唯一owner的final READY/FAILED batch DTO，在backend I/O前将fresh完整unverified/match按policy放行，将changed/missing/offline/unsupported/incomplete或capability问题typed blocked；target overwrite校验仍在backend submit前完成。它不建立多任务队列、后台持久化、跨进程恢复或新的编码参数真相。

> 2026-07-17阶段重划：本文公开job/Qt行为保持不变。正式build、wheel/DLL、installer、SBOM、许可证材料和法律/发布审批已从v0.12延后到用户决定正式发布时的独立阶段；ADR-0002的development/reference与正式分发门槛继续有效。本次同步不批准当前wheel、libx264或h264_mf正式分发，也不改变profile、provider、receipt或编码契约。

## 1.1 FC-08 交付层（2026-11-01）

用户可见的交付用途、preset、显式 Sequence In/Out、冻结请求、当前会话队列、多文件发布和报告由
[`DELIVERY_QUEUE_AND_REPORT_V0_1.md`](DELIVERY_QUEUE_AND_REPORT_V0_1.md) 拥有。本文固定的是**执行**语义：每标签唯一
`ExportCoordinator` 仍是 job state/progress/cancel/receipt 的 owner。交付层只做两件事：向 coordinator 提交它已冻结的
不可变 `program + plan + job_id + target observation`，以及在收到 exact job 的 terminal 后记录逐目标结果。`ExportPlan`
新增 `program_start` 以支持显式范围导出；全 Sequence 导出的行为不变。

## 2. 模块与依赖边界

v0.11.3历史composition为：

```text
movix.export
    ├── ExportPlan / profile / ResolvedEncodingSpec
    ├── ExportCoordinator / ExportState / ExportProgress / ExportError
    ├── ExportBackendPort / ExportCallbacks / FakeExportBackend
    └── PyAVExportBackend -> private _pyav_backend

examples/timeline_viewer.py composition root
    ├── explicit profile/provider/source context
    ├── ExportCoordinator
    └── movix.ui.qt ExportPanel + QtExportController（历史adapter，已由001D2删除）
```

当前NPE-CUT产品composition已经替代上述最后一段：

```text
movix
    -> application.main
        -> WorkspaceWindow
            -> 每个READY标签唯一 _WorkspaceExportRuntime
                -> 每标签唯一 ExportCoordinator
                    -> immutable ExportPlan / ExportBackendRequest
                        -> backend worker

WorkspaceWindow -> 唯一 WorkspaceCommandRouter -> exact-origin runtime
Workspace       -> 全应用唯一 Export lease -> exact tab/session/runtime/generation/job
```

当前per-tab session/composition ownership遵守[Accepted ADR-0003](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)，完整Workspace边界见[`MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md`](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)。

边界固定为：

- `movix.export` 可以依赖 Core 与 media 公开 API，持有 plan、job 状态与 backend port；
- `movix.app`不导入PyAV或PySide6；当前`ProjectSession`拥有published Project/history，Workspace拥有标签/lifecycle/global lease，但二者都不复制coordinator job state；
- 当前`ExportPanel`只承担产品投影与intent，不拥有第二writer、relay、timer或coordinator；private `_WorkspaceExportRuntime`作为唯一Qt composition adapter显式接收exact Project并构造该标签唯一`ExportCoordinator`，但不自行构造`ExportPlan`，不解析source time、sample grid、PTS、codec options或revision；
- private PyAV container、codec、frame、packet、PCM 和 file handle 不进入 coordinator、Qt 或公开 DTO；
- Core、Project JSON、Simple Plan、editing 与 history 不依赖 `movix.export`。

当前owner分工固定为：

| 真相/职责 | 唯一owner | 不得成为owner的投影层 |
| --- | --- | --- |
| published Project、history、dirty与project revision | 每标签`ProjectSession` | ExportCoordinator、Panel、timer、Router |
| 标签集合/current、Close/aggregate Exit与全应用Export admission | `Workspace` | 每标签runtime、Qt Panel、backend |
| 单个job的request/state/progress/error/receipt/cancel | 发起标签的`ExportCoordinator` | Workspace、Router、Panel、timer |
| tab/session/runtime generation与lease/job桥接 | 发起标签的`_WorkspaceExportRuntime`加Workspace exact lease | 当前标签fallback或其他标签runtime |
| decode/encode/verify/fsync/atomic publication | backend worker | ProjectSession、Workspace、Qt |

每个READY标签可以稳定持有自己的runtime/coordinator，但全应用同时最多一个Workspace Export lease。lease必须绑定exact tab、session、runtime、runtime generation，启动成功后再绑定exact job；只有同一origin的matching terminal能释放一次。同步preflight失败会释放尚未绑定job的lease，重复、stale或跨runtime terminal不能释放当前slot。

历史`QtExportController`曾是v0.11.3公开、可独立构造的Qt adapter，但已由001D2从代码、公共导出和standalone测试oracle中删除；`tests/ui/test_qt_export.py`不再存在。它不是当前公共入口、产品owner、fallback或兼容路线。当前唯一产品Qt Export链是`_WorkspaceExportRuntime -> ExportCoordinator`，`ExportPanel`只作为该链的投影与intent表面。`examples/timeline_viewer.py`只保留开发/兼容薄委托。

## 3. 公开状态与进度（v0.11.3延续至当前）

`ExportStatus` 固定为：

```text
idle -> preflight -> running -> completed
                    ↘ cancelling -> cancelled
preflight/running  -> error
任意未关闭状态     -> closed（close 会先协作取消并等待 worker）
```

不可变 `ExportState` 只保存 `job_id/status/progress/target_path/error`。不可变 `ExportProgress` 只保存确定性 counts：

```text
completed_video_frames / total_video_frames
completed_audio_frames / total_audio_frames
rendered_through: Time
```

video-only job 的 audio total 为 0。存在 audio stream 时，`rendered_through` 是已完成 video grid 时间与 audio grid 时间的较小值；不存在 audio stream 时取 video grid 时间。UI 百分比由 video 完成比例与 audio 完成比例确定性派生，不使用 wall-clock、packet bytes、目标文件大小或经验速度。

`ExportError` 是纯值，保存稳定 `code`、`phase`、message、可选 path/entity/details/diagnostics、`retryable` 与typed `publication: ExportPublicationReport`。Qt 按 code 显示恢复建议，不解析 backend 英文 message；target_preserved、temporary_cleaned与残留artifact路径只从typed publication字段投影。

`ExportCoordinator.has_active_job`只读返回当前是否仍持有active job identity：`preflight/running/cancelling`为true，`idle/completed/cancelled/error/closed`为false。该属性不等待、不取消、不推进状态，也不暴露`ExportStatus`给app层；close后的查询稳定为false。

## 4. start、identity 与 snapshot（v0.11.3基础及当前补充）

`ExportCoordinator` 构造时必须显式收到 Project/timeline、`ExportBackendPort`、`EncoderProfileFamily`、`ProviderVariant`、`SourceRevisionContext` 与 `ExecutionPolicy`。没有默认 provider，也没有运行中 fallback。正式composition root当前显式使用`STANDARD_H264_SDR_V2 + LIBX264_REFERENCE_V1`；V2只改变已授权的source color policy，不改变provider revision或编码参数，也不批准libx264成为正式分发provider。

公开`start()`的准确签名为`start(*, program: ProgramEvaluationSuccess, target_path: str, target_observation: LocalFileObservation)`；`target_observation`是确认时由`movix.export` factory（`observe_local_file`）捕获的不可变`movix.core.LocalFileObservation`，沿唯一command payload从确认处传入，runtime不再在preflight后重新observe，只比较该observation与当前状态，并在建立request前fail-closed判定。`replace_existing`已删除：存在性由`observation.file_type`推导，不允许出现“观察missing却被要求replace”的矛盾组合。`ExportCoordinator.start`在同一锁域内按`program.semantics.header.canvas_intent.canvas`的方向选择既有交付族ID，再用`build_export_plan()`从同一`ProgramSettings`冻结edit rate和精确Canvas，交付族ID不能成为第二Canvas owner。start在调用线程执行纯`build_export_plan()`和纯`resolve_encoding_spec()`，随后立即把immutable `ExportBackendRequest`交给单worker。GUI线程不执行probe、decode、scale、resample、encode、mux、verify、fsync或publish。

每次 start/retry 生成唯一 `job_id`。同一 coordinator 有 active job 时再次 start 明确返回 `export_job_active` intent error。worker phase/progress/error/finished 事件只有 identity 与当前 active job 完全相等时才可改变状态；旧 job 或 close 后事件全部丢弃。

每个job保存start时生成的immutable `ExportPlan`/`ExportBackendRequest`。之后edit/undo/redo、Program Settings Apply、Save/Save As与标签切换不改变active或retry任务的Project语义、Canvas、媒体requirements、source context、target或target observation。Save As只刷新该标签未来Start使用的project directory/source context；retry生成新job identity并复用上一次失败或取消job的同一immutable plan/spec/source context与target path，但目标`LocalFileObservation`必须在retry时按当前目标重新捕获并在产品层重新确认后传入，不复用已stale的旧observation。若用户希望按当前工程新建任务，必须重新Start。plan仍不冻结源媒体字节，backend继续执行source revision observation/revalidation。

## 4.1 导出准入证据与消费区间验证（2026-11-07 交付）

Export 不为准入扫描整段源素材。`evaluate_export_program_preflight` 以 `ConsumerKind.EXPORT` 声明
`ProvisionalMediaPolicy.CONSUMED_RANGE_PTS`，因此：

- 观察批次（`_build_media_observation_batch_plan_with_result` 的 `provisional_cadence_mode` 与
  `ready_cadence_mode` 都是 `CadenceProbeMode.NONE`）只取 quick index；`FULL_SCAN_READY` 的 Asset
  同样不再为准入重扫整段。Quick index 只证明当前需要的证据：文件可访问、revision、stream table 与
  精确 binding、首 presentation time、声明 duration、coded raster、display transform、PAR、颜色事实、
  采样率与声道。它不承诺整段源文件无损坏。
- `FULL_SCAN_PENDING` 不再阻塞 Check/Start/Retry/delivery；`FULL_SCAN_FAILED` 按持久 failure token
  分流（完整矩阵见 [Media Probe / Import §9.7a](../media/MEDIA_PROBE_IMPORT_V0_1.md#97a-导出证据规则2026-11-07-交付)）：
  只有“源不可读/不可打开/无依赖/binding 不符”与无法分类的失败阻塞，只表示“缺全片 cadence 证据”
  或“full-scan cadence 与既有 Clip 不兼容”的失败不再阻断导出。放行不改写 `MediaValidationRecord`，
  Media Panel 的失败投影与显式 Retry 全部保留。
- cadence 不是导出需求：`VideoRenderSource.frame_rate` / `frame_rate_mode` 对 provisional 源保持
  `None` / `unknown`，plan 保留精确 source time 且 `source_frame` 为 `None`；唯一 backend 在渲染期以
  “首 presentation time + 精确 source time”为物理目标，按真实 PTS 选择拥有该时刻的帧。已证明
  cadence 的源仍按既有 nearest-frame 规则贴合，两条都是同一 backend 的同一条路径。
- 冻结与竞争规则不变：Check/Start/Retry 仍以标签当前 Project revision 与 source context 建立 admission
  并冻结 `Program`/plan；`FULL_SCAN_READY` 的后台提交会产生新 revision，已冻结任务继续使用自己的
  快照，Start/Retry 的重新验证若得到不同 Program 仍以 `delivery_program_changed` 拒绝并要求重新开始，
  不静默切换工程。plan 仍不冻结源媒体字节，backend 在消费、重开与 publish 前复核 source revision。
- 失败语义不变：区间内解码失败、缺失 PTS、非单调 PTS、区间内流属性变化、文件缺失/替换，以及需求
  超出可证明源结尾（`export_source_eof_early`）都是 typed 失败；sibling temp 被清理，目标不发布，
  既有目标保护、覆盖确认与发布前复核对齐 [Export Backend](EXPORT_BACKEND_V0_1.md)。

预览（`ON_DEMAND_PTS`）与精确转场 handle admission（`REQUIRE_FULL_SCAN`）的语义不因本规则改变。

## 5. backend port 与 bounded worker

`ExportBackendPort` 是同步、可协作取消的端口：

```python
run(request, callbacks) -> ExportReceipt
cancel(job_id) -> None
close() -> None
```

`ExportCallbacks` 提供 `cancelled()`、`phase_changed(ExportPhase)` 与 `progress(video_count, audio_count)`。`PyAVExportBackend` 只是公开端口适配；PyAV 仍由 private backend 延迟加载和持有。

coordinator 使用 `ThreadPoolExecutor(max_workers=1)`。第一代没有第二级无界 job queue；active job 规则使同一 coordinator 同时最多一个语义 job。v0.11.2 backend 继续以单 frame、单 audio block、bounded interleave 和流式 verify 执行；coordinator 只保存当前 immutable state/request/future，不按 Timeline frame/sample 数积累 progress history。

private backend 在实际完成每个视频 encode/mux 输入和每个音频 block encode/mux 输入后报告累计 counts，并在 `RESOLVE/PREFLIGHT/RENDER/FLUSH/VERIFY/PUBLISH` 边界报告 phase。完成状态只在 verify、revision 复核、fsync 和原子 publish 全部成功并返回 receipt 后产生。

## 6. cancel、retry 与 close

cancel 是幂等、协作式 intent：状态先进入 `cancelling`；coordinator 设置 cancellation event，并调用 backend `cancel(job_id)`；PyAV backend 在既有六阶段和 render/decode/mux 边界检查；取消映射为 `export_cancelled`；未 publish 的 sibling temp 被清除，既有目标保持不变。

`cancel()`正常返回只表示协作取消intent已被接受，不表示job已经terminal；调用方仍须以`has_active_job`为terminal gate。v0.12.2 Batch C2b的历史实现不会调用`wait_for_terminal()`阻塞UI线程，而是在active时保持当时的DocumentSession `CLOSING`，由后续controller在export状态变化或定时投影时调用app continuation；当时Close Project的`export_active`行为也只作为历史证据保留。当前authority已经是[`Workspace Lifecycle / Command Delegation`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)：active任务所属标签Close与aggregate Exit都提供Wait、Cancel Task、Return to Editing/整体返回语义，Wait/Cancel在真实terminal前均不移除标签、不释放slot、不teardown runtime。

retry 只允许用于持有完整 immutable request 的 `error/cancelled` job。在提交 worker 前，`ExportCoordinator.retry` 用同一传入 observation 复核冻结 target：已确认 existing regular file 或 missing 仍匹配时可生成新 job identity 并提交，observation 已 stale 返回`export_target_stale`，非 regular existing 返回`export_target_invalid`；拒绝不调用 backend、不提交 worker、不创建 temp，且保留冻结 plan/spec/source context 与 `_last_request` 供修复后再次 Retry。Project plan error、active job、completed/idle 或 close 后不隐式重建 job。

close 顺序固定为：

```text
拒绝新 start/retry
    -> 请求 active job cancel
    -> 等待 worker 协作退出
    -> backend.close()
    -> executor.shutdown(wait=True)
    -> 清除 Project/backend/request/future/receipt 引用
    -> closed
```

close 不强杀可能阻塞的第三方调用，也不启动 subprocess。正常协作路径不得留下 retained Future、`movix-export` thread、backend active job、文件 handle 或 job temp。

上述是公开coordinator自身的安全close顺序。当前Workspace产品在runtime层增加更严格的前置门：只要coordinator仍active或lease尚未exact release，runtime就拒绝close；因此正常产品teardown到达`ExportCoordinator.close()`时任务已经terminal。

## 7. Qt入口：当前产品入口与已删除历史adapter

v0.11.3独立`QtExportController`入口及其preset选择、路径处理、轮询和standalone测试oracle已由001D2删除；本段仅保留历史背景，不构成当前公开API或可独立构造路线。

当前产品仍复用`ExportPanel`视图，但`_WorkspaceExportRuntime`的product binding隐藏preset与browse控件；Panel不提供第二Canvas selector。产品Start通过exact-origin Router取得绝对`.mp4`目标与覆盖确认payload，runtime只按持久Program Canvas方向选交付族，最终plan尺寸仍是exact Program Canvas。

目标必须通过`.mp4`路径intent提交。文件选择器只取得用户请求路径并处理`.mp4`后缀，只做无文件系统I/O的词法/absolute路径规范化，不在Export-owned observation捕获前执行可能失败的`resolve`/`stat`；目标读取统一由`observe_local_file`完成，原始`OSError`不得绕过结构化捕获。若目标在开始时存在，Qt必须先显示明确覆盖确认；用户拒绝时不创建job，确认后才提交携带该`LocalFileObservation`的payload。确认同时冻结observation（canonical path、existence/file type、device/file id、size与mtime/ctime），并沿唯一产品路径进入coordinator与immutable request；runtime只比较该observation与当前目标，不再重新observe。Start/Retry 的共用 target admission 同时拒绝规范路径与冻结 plan 输入媒体相同的目标（`export_target_invalid`），不提交 worker；backend 复核同一规则。已有目标覆盖采用用户于2026-10-18明确接受的常规原子替换：observation仍匹配existing regular file时允许启动，发布前最后复查后以同目录temp原子替换；最后复查与替换之间的外部竞争窗口必须在确认文案说明，不承诺CAS。检测到stale时返回`export_target_stale`，启动前拒绝不创建job/worker/temp且不修改目标。Retry对overwrite目标重新显示准确路径与当前冲突、重新捕获observation并取得新确认后才建立新job/request；拒绝或取消不创建job、不占用lease、不改变文件。新目标使用平台上可证明的no-clobber publication，外部对象在确认后出现时保留其字节与路径。确认时无法观察目标时，payload 携带准确`unobservable_path`（只做无I/O的absolute/normalized形状校验，不在已失败后再次`resolve`/`stat`），runtime 返回稳定`export_target_unobservable`，与missing/unsupported/stale同样不创建job/worker/temp且不修改目标。常规覆盖不提供conditional overwrite/CAS，当前规则由Backend §8与Product EDL-REQ-028拥有。

当前唯一产品Qt Export链是`_WorkspaceExportRuntime -> ExportCoordinator`：runtime是唯一产品adapter，负责exact-origin、Workspace lease、coordinator生命周期和状态投影；`ExportPanel`只接收当前状态投影并发出产品intent，不拥有第二writer、relay、timer或coordinator。`ExportPanel`从runtime投影的typed `ExportPublicationReport`（成功receipt的`publication`或失败/取消`ExportError.publication`）渲染稳定文案与精确残留artifact路径：成功+cleanup warning仍保持COMPLETED与Open Output可用；失败/取消显示实际target preservation、temporary cleanup状态与残留路径。Panel不解析英文message、message details或diagnostics，也不拥有第二publication owner。runtime经Router发出Open Output effect，worker callback从不直接调用QObject或QWidget。历史独立adapter路径与其standalone oracle不再与当前产品composition共存。

## 8. 当前Workspace状态矩阵

下表是当前产品调用链的实施状态，不追溯改写v0.11.3独立adapter，也不把单项通过扩大为完整Export / Delivery Product完成：

| 场景 | 当前唯一事实与owner | 已知停止线/差距 |
| --- | --- | --- |
| New / Open | 成功进入READY的每个标签建立一套稳定runtime/coordinator；其他标签出现不会转移既有job、receipt或lease | 当前代码Open只接受Project v0.4/single Sequence，不保留legacy migration |
| Start、目标与覆盖 | Router冻结exact tab/session/runtime/revisions，目标dialog/overwrite确认完成后才申请Workspace global lease；确认时由`movix.export` factory捕获`LocalFileObservation`并沿唯一command payload进入request，runtime只比较不重observe；确认时无法观察目标时payload携带准确`unobservable_path`并返回`export_target_unobservable`；start同步失败释放未绑定job的lease | 已有目标经确认、复查后可常规原子覆盖；最后复查与替换间的竞争窗口明确保留；无conditional overwrite/CAS；完整空间/路径/媒体/capability Product preflight UI未完成 |
| Canvas冻结 | `ExportCoordinator.start`按`program.semantics.header.canvas_intent.canvas`方向选择交付族；plan从`ProgramSettings.edit_rate/canvas`冻结精确帧率、PAR和宽高；产品Panel无第二selector | 当前profile只接受square-pixel、偶数尺寸，其他Canvas结构化`export_preset_unsupported`；Preview尚无Canvas视觉parity |
| progress | origin coordinator唯一推进phase/counts；runtime/timer/Panel/Router只读投影，同一job identity才能接受事件 | 无完整历史progress/report持久化 |
| Panel隐藏/重开 | 只改变视图可见性；同一coordinator、job、lease、progress、target和冻结Canvas继续存在，不触发cancel或第二request | 无跨重启Panel/job恢复 |
| A/B切换与编辑 | A的active job留在A；切到B不转移owner。A或B后续edit/Undo/Redo/Program Settings Apply/Save只影响各自published Project与未来Start；全局slot占用时B不能Start，但B仍可编辑 | 当前只证明单active Export与编辑隔离，不是多任务队列 |
| Cancel | intent幂等进入`cancelling`并请求backend协作取消；slot与标签保留到真实cancelled/failed/succeeded terminal；cancelled路径不发布temp | 不能强杀卡住的第三方调用 |
| typed publication report | 成功receipt携带`publication`（cleanup失败仍为COMPLETED），失败/取消/stale的`ExportError.publication`保留同一typed状态；正式`ExportPanel`渲染target preservation、temporary cleanup与精确残留路径 | 未实现完整report持久化/近期摘要/跨重启 |
| Retry | error/cancelled且完整request存在时，新job identity复用同一冻结plan/spec/source context与target path，并重新申请global lease；产品层对overwrite目标重新显示准确路径与当前冲突，重新捕获observation并取得新确认后才建立新request；`ExportCoordinator.retry`在提交worker前用同一observation复核target（确认且未变化的regular file或missing→新job，stale→拒绝，非regular→invalid） | 常规覆盖的竞争窗口按EDL-REQ-028明确保留；产品尚未完整并列呈现“重试原任务／按当前工程新建／旧版本新目标”三种动作 |
| Open Output | 只使用completed receipt的exact绝对`target_path`，由Router产生origin-bound系统打开effect | 平台打开失败是独立shell effect失败，不把Export成功终态改写为失败 |
| Save As | ProjectSession/Workspace更新exact origin标签的path；同一runtime刷新未来Start的project directory/source context | active与retry request继续使用启动时旧source context；不把Save As解释成任务迁移 |
| Close active origin | dirty决策后提供Wait、Cancel Task、Return to Editing；Wait/Cancel保持标签`closing`并等待真实terminal，Return恢复READY且任务继续 | terminal前不得移除origin、释放slot或close coordinator |
| Close其他标签 | background A有active Export时，B可按自身状态独立Close；A的lease/job不变 | B不能接管A任务或Open Output |
| aggregate Exit | 一次聚合decision列出各tab dirty与active task；整体返回不产生task副作用，Wait/Cancel按exact origin推进，窗口保持响应直到真实terminal | 不把cancel accepted冒充cancelled；卡住的第三方调用仍可能延迟退出 |
| terminal lease release | runtime只在自身coordinator离开active状态且`state.job_id`匹配launch job时提交`lease_id + job_id`；Workspace再同时核对tab/session/runtime/generation/job并最多释放一次 | stale、重复、跨标签或跨generation terminal均不得释放当前slot |
| teardown | active job或lease仍在时runtime拒绝close；terminal release后才停止timer、关闭coordinator/backend/executor、解除Panel binding并移除标签 | teardown失败保留原operation继续聚焦重试，不另建owner |

## 9. 错误与恢复

v0.11.2 的 plan/backend code 原样进入 `ExportError`。Qt 至少区分：

- offline/缺少 Project directory：恢复源媒体或从已保存工程启动；
- unbound/index/kind/format mismatch：重新导入或修复明确 binding，不猜其他流；
- media changed：停止替换/修改源文件后重试；
- provider/encoder/muxer/filter：安装受支持显式构建，不 fallback；
- timestamp/frame-count/output verify：目标未发布，保留诊断；
- 消费区间无法由源提供（`export_source_eof_early`、`export_source_attribute_changed`）：目标未发布、
  temp 被清理；修复/重链源媒体或调整范围后重试，不得用重复末帧或静音补足；
- target/disk/permission/atomic publish：修复路径、空间或覆盖 intent；existing regular file经显式确认与复查可原子替换，权限/文件系统不支持仍typed拒绝；
- cancelled：可按同一 immutable plan 重试。

cancel、error 或 completed 都不调用 editing API，不移动 history cursor/saved cursor，不改变 dirty，不写 Project JSON。

## 9.1 封面帧选择与管理（`EDL-UC-001`，2026-10-29 交付）

封面是**交付元数据**，不是节目内容：它不新增 Clip、不修改 Timeline、不延长 `[0, EOS)`，
也不承诺容器内嵌封面、平台上传或独立海报文件导出。

- **持久选择归 Core/Sequence**：`Sequence.cover_frame`（`SequenceCoverFrame`）保存
  精确 Program 时间 `frame`、已发布图像的内容身份 `image_sha256`、精确栅格
  `image_width`/`image_height`，以及捕获时的节目内容摘要 `content_digest`
  （[Project JSON v0.15](../formats/PROJECT_JSON_V0_15.md)）。
- **图像本体是受管理派生资源**：`movix.app.cover_frame.CoverFrameStore` 负责
  `<app-data>/covers/<sha256>.png` 的内容寻址存储，发布使用同目录临时文件 +
  `os.replace` 原子完成；发布**先于**任何 Project 引用，发布失败不产生引用。
  读取时同时校验内容摘要与 PNG IHDR 尺寸：缺失/被替换/尺寸不符分别是 typed
  `cover_image_missing` / `cover_image_corrupt`，不换用同名图片、也不静默当作无封面。
- **过期政策**：`content_digest` 刻意不含 `cover_frame` 自身，因此发布封面不会让自己
  立即过期；其余任何工程语义变化（Asset、Sequence 设置、整棵 Timeline、输入颜色解释）
  都会把已存封面投影为 `STALE`。过期时仍显示已捕获画面并明确提示，刷新入口是重新
  捕获；不静默替换画面。资源不可读是 `UNAVAILABLE`，不是"过期"。
- **捕获来源**：只能来自当前 Sequence 的**accepted** 节目帧。`PreviewRuntime.cover_frame_capture`
  要求 runtime 打开且已 admit、无 live monitor draft、`VisualStatus.FRAME` 且面板显示的正是
  该 accepted state 的同一帧（generation 与 `timeline_time` 都匹配）。loading/错误占位、
  过期帧、source-monitor 画面与未提交草稿都不能成为封面。
- **候选绑定捕获身份**：一个捕获候选除了画面与 Program 帧，还绑定捕获时的
  tab session / runtime、工程 revision 与**节目内容摘要**。UI 在确认时校验
  session/runtime/revision/摘要仍然成立；Router 独立再校验 payload 携带的
  `expected_project_revision` 与 `content_digest`（不依赖 UI 结论）。
  `content_digest` 一律使用候选携带的捕获值，**绝不在确认时用当前工程重新计算**——
  否则旧图片会被重新铸造成"当前"身份并伪装成新鲜封面。
- **事务与拒绝**：`SetSequenceCoverFrameEdit`（`EDIT_SET_SEQUENCE_COVER`）与
  `SetSequenceCoverFrameEdit(None)`（`EDIT_CLEAR_SEQUENCE_COVER`）各一次 history
  transaction；相同值 no-op；锁轨/stale/未对齐 edit frame/超出 `[0, EOS]` 的新捕获整条拒绝
  且零副作用。捕获后有工程提交使候选的 revision 或摘要不再匹配时：
  - UI 立即提示"确认将被拒绝，请重新捕获"（候选仍在屏幕上，便于显式确认）；
  - Confirm 在本地校验失败即**零事务**丢弃候选并提示重新捕获，不发送命令；
  - 即使绕过 UI 直接携带旧身份提交，Router 也返回 `cover_candidate_stale`（payload 带
    `content_digest` + `expected_project_revision`），零事务且不改变 cover；
  - 因此确认一旦被拒绝，候选不会保留成"可重试"的假象：重新捕获是唯一路径。
  取消候选不写 Project/history/dirty/revision。
- **读取期的范围政策**：已存封面的 `frame` 只校验 edit-rate 对齐；后续 trim 可以把节目末端
  移到封面之前，此时选择仍是可解释的历史事实（投影为过期），文档不得因此无法打开。
- **入口**：正式 Export 面板中的封面区（`movix-cover-frame-*`）：显示当前封面/状态/帧时间，
  `使用当前帧` 生成候选、`确认封面`/`取消`、`清除封面`、`跳到封面帧`；静态文案走既有 i18n。
- **未交付范围**：容器内嵌封面（`covr` atom）、平台上传、独立海报文件导出、封面模板/文字排版、
  封面历史版本、以及跨机器可移植的封面资源（当前 store 是每用户本地资源）。
- **验收入口**：`tests/core/test_sequence_cover_frame.py`、`tests/editing/test_sequence_cover_frame_edit.py`、
  `tests/app/test_cover_frame.py`、`tests/app/test_cover_frame_commands.py`（Router 层的
  `cover_candidate_stale` 与零事务、重新捕获只提交一次）、`tests/ui/test_qt_cover_frame_semantic.py`
  （真实控件：捕获/取消/确认一次事务/Save/过期/Undo/清除，以及"捕获→编辑→确认拒绝→重新捕获→
  一次事务→Undo/Redo→保存重开"），zh_CN 见 `tests/ui/test_qt_translation.py`。

## 10. 自动与人工验收

v0.11.3历史最终自动基线为705 passed、0 skipped；PySide6、PyAV、libx264与h264_mf相关测试均实际执行。覆盖fake lifecycle、active job、unique/stale identity、20,000-frame常量状态、rapid cancel/close、Project/history只读、edit/undo/redo snapshot、Qt offscreen路径/preset/overwrite/progress/错误/重试/关闭，以及真实PyAV coordinator导出并重新打开verified MP4。历史`replace intent`验证只属于已删除的旧覆盖路线。

2026-07-16用户已在Windows交互桌面执行最终人工验收；以下是该历史验收记录中的实际入口，不是当前正式入口：

```powershell
python examples\timeline_viewer.py tests\fixtures\media\av_sync_preview_project.movix.json
```

验收确认正式Qt横屏与竖屏、bound sync、multistream、video-only、unbound/offline/媒体变化、existing target取消覆盖与确认覆盖、取消清理、快速关闭和unbound `media_binding_missing`清单全部正常；系统播放器确认`test1` V2输出无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长与结束行为正常，sync fixture的闪白/提示音、gap与hard cut正确；控制台无影响验收的traceback、线程销毁警告或退出挂起。竖屏输出采用完整fit与black padding，不crop、不stretch。

此前NPE-CUT聚焦复核由`tests/export/`、`tests/app/test_export_composition.py`、`tests/app/test_workspace_commands.py`、`tests/app/test_workspace_native_cutover.py`、`tests/ui/test_qt_workspace_export_runtime.py`与`tests/ui/test_qt_workspace_window.py`覆盖Project v0.4 Canvas、唯一产品runtime链、global slot、exact terminal、Panel生命周期、A/B隔离及Close/Exit；旧`tests/ui/test_qt_export.py`standalone oracle已由001D2删除。该历史聚焦复核依次得到`104 passed`、`560 passed`、`49 passed`，合计`713 passed、0 skipped`，三组退出码均为0；PyAV 17.1.0与PySide6 6.11.1测试均实际执行。

001D2完整自动门已通过：`python -m pytest -q --tb=line`得到`2371 passed、1 skipped、0 failed`，退出码为`0`；Python为`3.13.14`，PySide6为`6.11.1`，Qt为`6.11.1`，PySide6/Qt测试实际执行。唯一skip是`WinError 1314` symlink权限环境项；pytest退出时出现的`WinError 5`临时目录清理提示不是测试失败。`python -m compileall -q src tests examples`、v0.4 artifact/canonical round-trip/migration-free守卫、公共导入与`__all__`/API Map检查、旧路线/owner/依赖扫描、`git diff --check`均通过；cached diff为空。

以下是已经回流的当前产品人工证据；本次纯文档任务不重新执行smoke，也不把这些PASS扩大为完整Export / Delivery Product完成：

- Export Panel显示、隐藏、重开期间保持同一任务、lease、progress和target：PASS；
- active-task Close/Exit等待真实terminal：PASS；
- aggregate Exit汇总并等待真实terminal：PASS；
- A/B exact-origin、任务归属与编辑隔离：PASS；
- cooperative Cancel达到真实`cancelled`后slot只释放一次，未发布输出且无临时输出残留：PASS。

001D3正式产品人工证据（2026-08-12）：用户使用正式`movix`入口，在B标签以新目标`E:\Movix-NPE-Smoke-001\projects\B\export-manual-001d3.mp4`完成Export；完成状态、进度和Open Output均正常，文件存在且大小为438389 bytes。该目标未覆盖既有文件；人工检查未发现Project、history、dirty或expected baseline被修改，也未报告未处理traceback。该证据只覆盖直接Export smoke子集，不扩写为完整Export / Delivery Product完成。001D4随后完成正式入口综合复验，v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`。

### 10.1 方案A返修与正式入口验收

本记录对应 `feature/export-target-stale-protection` 上基于 `fb7f785` 的方案A返修 checkpoint。Core observation 纯值、唯一 Start/Retry 授权链、已有目标全平台 fail-closed、新目标 no-clobber、typed publication/cleanup 面板显示及捕获失败的无 I/O 错误传递已接线；本批没有待接消费者。父线 Preview 最终集成门当时仍未关闭：**集成未完成，不得合并或发布**（2026-11-05 最终集成复审已关闭首个里程碑，见 [AV Preview §27.5](../app/AV_PREVIEW_COORDINATION_V0_1.md#275-首个生产闭环集成未完成不得合并或发布)）。

自动证据来自实施交付并经聚焦代码复审：末轮真实 PySide6 offscreen Workspace 模块 `182 passed`；target protection 与 Workspace Export runtime `46 passed`；相关 app payload/Start 筛选 `6 passed`。选择器回归在临时恢复旧 `path.resolve()` 后按预期失败，随后恢复修复。此前 report、异常清理、Retry、公共导入与依赖验证证据沿用；本批没有因提交重复运行全量测试。

最近一次全量结果为 `4380 passed、6 skipped、1 failed、4 warnings`；唯一失败为 `tests/app/test_local_diagnostics_runtime.py::test_timeline_renderer_file_debug_profiles_are_isolated`，隔离、模块及 app 目录重跑通过，根因尚未独立确认。它不是登记的预期失败，不能据此宣称全量全绿。skip 为五项 audio reference 环境项及一项 symlink 权限项，warning 为既有 libpyside disconnect。

用户在本轮复审通过后确认全部人工测试通过；证据来自用户在 Windows 物理桌面经正式 `movix` 入口直接观察，助手未独立目视或听取。验收清单及确认范围如下：

| 操作 | 用户确认的可观察结果 |
| --- | --- |
| 新目标导出并 Open Output | 完成状态、文件播放与 Open Output 正常 |
| 已有目标接受覆盖确认 | 明确安全拒绝，目标字节不变，无新运行任务 |
| 拒绝覆盖确认、取消文件选择 | 无任务或文件变化，不遗留忙碌状态 |
| 失败任务 Retry | 重新确认当前目标；existing 拒绝，missing 可重新启动 |
| 目标无法观察，再恢复条件 | 稳定错误可见，无崩溃；恢复后可以重新导出 |
| stale 与清理失败 | 外部目标保留，警告显示准确残留路径；成功后清理警告不撤销完成状态或 Open Output |
| 文件及控制台检查 | 目标和 sibling artifact 符合预期，目标拒绝不改变工程 dirty，控制台无 traceback |

人工确认未附具体工程/输出路径、故障构造步骤或独立原始 artifact，故不作为可重复竞态测量或额外平台保证；确定性故障语义仍由自动回归支撑。本记录只关闭本轮 Export 人工清单，不扩大到 Media、Preview 性能门、完整 overwrite/CAS 或完整 Delivery Product。

## 11. Product实施子集与剩余差距

| Product锚点/场景 | 当前已由代码、测试或上述既有人工证据证明的子集 | 仍未完成，不得扩写为通过 |
| --- | --- | --- |
| `EDL-REQ-001`–`007`、`016`–`024`、`109`–`115`、`146`；`EDL-SC-001`–`018`、`041`相关部分 | 当前Project v0.4只有一个Sequence/Timeline；Start冻结Project语义、edit rate、精确Canvas、当前有限节目partition、媒体binding/revision requests、profile/provider与target；后续编辑/Save/切标签不改active/retry request；Preview已按同一Program Canvas执行单视频fit/center/black构图，anamorphic source PAR（`1/16`–`16`）在Preview与Export一致归一化为square输出 | `EDL-REQ-109/114`要求的完整mix/effects/titles/captions/color与Program Semantic Evaluation尚未实现；非1:1 Program Canvas PAR（Export plan层拒绝）与完整多视频Canvas一致性仍未覆盖 |
| `EDL-REQ-009`–`015`、`034`–`047`；`EDL-SC-005`–`018`相关部分 | 结构化job状态/progress、全应用一个active lease、其他标签可编辑、Panel隐藏不停止、Cancel等待terminal、verified+atomic publication、exact receipt Open Output、origin Close/aggregate Exit均有实现 | 完整Product preflight、媒体恢复面、任务中心与所有错误/恢复场景未完成；不能由单任务闭环推断整组场景通过 |
| `EDL-REQ-025`–`033`；`EDL-SC-006`–`010`相关部分 | exact `.mp4`目标、existing-target确认、确认时`LocalFileObservation`冻结并沿唯一命令路径进入request、runtime不重observe、stale拒绝、已有目标常规原子覆盖、新目标no-clobber、retry重新确认均已实现 | 最后复查与替换间的竞争窗口按EDL-REQ-028明确接受；未实现conditional overwrite/CAS；完整Product preflight UI未完成 |
| `EDL-REQ-048`–`060`；`EDL-SC-016`–`018` | error/cancelled可用同一冻结request生成新job identity重试；当前工程可通过新Start形成新冻结任务；Open Output与Retry分离 | 产品尚未完整表达“重试原任务”“按当前工程新建”“旧版本新目标”三动作，旧版本新目标没有完整入口/确认/报告 |
| `EDL-REQ-116`–`121`；`EDL-SC-032`–`037` | success receipt含exact target、spec/provider、source revisions、validation、size与执行信息；Panel能显示当前终态子集 | failed/cancelled/stale完整report、用户可保存report、近期终态摘要、20项/30天清理、跨重启摘要行为均未实现 |
| `EDL-REQ-122`–`132`；`EDL-SC-032`–`037`相关部分 | 稳定plan/backend错误、source changed/binding/capability/target/verify/publish/cancel分类，失败保护Project/history/dirty及未发布temp/既有目标 | effect/font/title/caption/full color/mix定位与完整Product恢复动作未实现；三种重建动作及完整报告仍缺失 |
| P1 preset生命周期、多文件交付、队列及In/Out | 当前只有两个版本化单文件交付族、单active job、完整Sequence `[0, EOS)` | P1 preset CRUD/默认迁移、多文件逐项结果/部分成功、有界队列、In/Out与跨重启政策均未实现 |
| `PPC-REQ-041`–`042`、`055`–`058`；`PPC-SC-010`、`011`、`018` | Qt事件循环测试证明active Export期间Panel、切标签、Close/Exit仍可推进；A/B投影隔离、编辑/Save/Cancel入口未被global slot冒充为全局冻结 | 尚未按声明环境/fixture完整报告样本数、失败数、可选统计与资源竞争结果；这些技术 smoke/worker 证据不能替代真实产品正确性、资源和终态观察 |
| ADR-0002正式分发门禁 | 当前产品明确且唯一使用`STANDARD_H264_SDR_V2 + LIBX264_REFERENCE_V1`；无provider fallback；h264_mf只有历史技术spike | libx264仍为development/reference，h264_mf仍为非分发candidate；正式provider/build/installer/SBOM/notices/source/Windows矩阵与法律/发布审批均未完成 |

## 12. 剩余风险与阶段边界

- coordinator 不强杀第三方调用；若 PyAV/FFmpeg 长期不返回，close 也必须等待，subprocess 强取消需后续 ADR；
- ExportPlan 不冻结媒体 bytes，轻量 revision observation 仍有 v0.11.2 已记录的原地改写漏检风险；
- 当前composition使用development/reference libx264；h264_mf仍只是当前单机非分发candidate。正式build、wheel/DLL、installer、SBOM、许可证与法律/发布审批按ADR-0002仍是正式分发硬门禁；
- Preview已按同一Program Canvas执行单视频fit/center/black构图（见[`AV_PREVIEW_COORDINATION_V0_1.md`](../app/AV_PREVIEW_COORDINATION_V0_1.md) §27）；anamorphic source PAR（`1/16`–`16`）在Preview与Export同时验证（正确display轴、等比适配、居中、square输出SAR），非1:1 Program Canvas PAR与多视频/Transition/Effect parity仍不在当前范围内；
- 完整Program Semantic Evaluation、mix/effects/titles/captions/color、Product preflight/媒体恢复、三种重建动作、完整report/近期摘要/跨重启、P1 preset/多文件/队列/In-Out以及真实 media performance 观察均保持未完成；overwrite按2026-10-18修订的`EDL-REQ-028`/`056`/`130`实现确认后复查并常规原子覆盖、新目标no-clobber、cleanup失败typed报告；最后复查与替换间的竞争窗口明确保留，不提供条件overwrite/CAS，正式GUI新增覆盖范围仍待验收；不存在另行待执行的固定 R 档或数值 campaign 门；
- 既有Export job/backend证据仍有效，v0.4-only Media Admission reset已由当前代码实现并通过001D2完整自动门；2026-08-12用户通过正式`movix`使用新目标完成Export并通过Open Output人工验证，目标为`E:\Movix-NPE-Smoke-001\projects\B\export-manual-001d3.mp4`，文件大小438389 bytes；不得把该直接smoke子集扩写为完整Export / Delivery Product完成。001D4正式入口综合复验已通过，v0.4-only Media cutover已提交为`21c54e4`。

## 13. v0.4-only Media Admission reset（Accepted；001D2完整自动门已通过）

- Export Start必须先取得fresh完整observation和最终typed admission。`unverified`与`match`均可在其他条件通过时READY；`changed`、`missing`、`unsupported`及capability/policy失败必须blocked。
- observation/probe I/O允许发生在admission阶段；plan构建、backend submit、临时文件、decode/encode/mux、验证和publish只能发生在READY之后。blocked不得启动job或占用global Export lease。
- job execution baseline只冻结本次任务的物理observation并在发布前复核，不写回Project，也不能把unverified变成match。
- 不存在Accept Current Media恢复动作、legacy/opaque resolver、其他stream或路径fallback。用户恢复路径只能是正式Import、Replace、Relink或修复环境后重新观察；Relink不重置expected baseline。

本节只替换媒体admission边界，不改变job identity、cancel/retry、receipt、atomic publish、global lease或Close/Exit owner。001D2已验证v0.4-only reader、Preview、Export与Workspace旧路线删除及全量自动行为；001D4正式`movix`入口人工复验已通过，v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；本证据不构成完整Export / Delivery Product完成。

## 14. REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`。Export 范围只增加 `export_preflight_or_plan_failure` 与 `export_backend_failure` 两类 private typed observation；Export owner 继续拥有 immutable request、typed error/code、phase、job、lease、cancel、Retry、stale、terminal、receipt 与恢复动作。唯一 runtime observer 只旁观，不创建第二 coordinator/backend/job/lease owner、writer 或 failure route。

| 路径 | observation / correlation | 不变量 |
| --- | --- | --- |
| batch plan/subscribe/wait、preflight 或 plan typed blocked/caught exception | `export_preflight_or_plan_failure`；tab/session/runtime generation、Project/source/request revision、batch/subscription、request/job（如已建立）、phase/lifecycle | READY/valid plan 前不 submit backend；未绑定 job 的 lease按原规则释放；不写 Project/history/dirty |
| coordinator/backend/job typed failure 或 caught exception | `export_backend_failure`；immutable request、job、lease、backend phase/lifecycle | cancel intent 非 terminal；error/cancelled Retry 建立新 job identity；stale event 不改当前 job |
| terminal 后 late exception | Debug-only `late_discarded` | 不复活 job/receipt/callback，不重复释放 lease，不重启 backend |
| success、用户拒绝覆盖/取消、policy disabled、stale、closed、正常 late result | 不建立泛化 observation | 保持原 Export UI 与任务状态，不伪装为错误 |

用户明确选择的 Export target path、Panel 中冻结任务目标和 completed receipt 路径继续属于 Export 原功能 Contract 权限，不是 Local Diagnostics sink，FDL-06 不删除。只清理错误消息、Diagnostics projection 与 raw provider/OS 文本旁路；普通 UI 文案只从闭集 typed code 映射。File/View/Copy 只取得稳定 code/phase/lifecycle/alias，Debug 才可取得已验证完整 job/lease/request identity 与过滤 exception metadata。

顺序批 `001G2E` 覆盖正式 Export admission/preflight/plan，`001G2F` 覆盖 coordinator/backend/job 与 terminal lease handoff；两批按各自唯一owner和可独立验证结果组织，分别验证 immutable request、blocked-before-job、cancel非终态、新job Retry、stale/closed/late隔离、lease exactly-once release、teardown 与 raw 路线删除。不得为过滤 Diagnostics 改写领域 typed diagnostics、publication、target permission 或 Open Output。FDL-06 尚未实施。
