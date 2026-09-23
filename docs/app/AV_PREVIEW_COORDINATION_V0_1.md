# Movix App A/V Preview Coordination v0.1 契约

## 1. 文档状态与范围

- 状态：v0.10.2 A/V transport契约已实现；当前累计NPE-CUT工作树已把该transport接入真实多标签Workspace产品路径，但完整Preview / Monitoring Product仍未完成。v0.4-only Media Admission reset已经**Accepted**，001C3已完成正式Qt Preview/Export的唯一owner batch-only consumer接线并删除Qt旧调用方；001D4正式`movix`入口人工复验属于历史v0.4-only Media cutover范围，已通过；本次Strict Relink正式GUI仍为`DEFERRED`，不能由该历史证据替代。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；完整Product场景仍未完成。**2026-08-20的`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`及本任务已完成§24定义的Program/Preview/source-independent Audio consumer cutover。** 旧linked-only resolver、link字段和“unlinked即静音”只保留为历史证据；共享多贡献mixer已由`movix.media`实现并接入；正式独立音频产品验收与物理声音GUI smoke仍未完成。
- 当前实施状态：每个READY标签拥有稳定且独立的私有`_WorkspacePreviewRuntime`。它先取得exact `ProgramEvaluationSuccess`并执行realtime shared preflight；只有最终`ProgramPreflightReady`才创建`AVPreviewCoordinator`及decoder/controller。fresh完整unverified与match可以在final READY后按policy通过；changed、missing/offline、unsupported、incomplete或capability问题保持typed blocked，终止态及无closed result的worker failure不进入preflight。`WorkspaceWindow`、`WorkspaceCommandRouter`、`QtAVPreviewController`和`ReferencePreviewPanel`只负责生命周期接线、exact-origin委托、调度或投影，不拥有第二份transport state。
- 公共导入路径：`movix.app`。
- 前置契约：`docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md`。
- 阶段来源：`MOVIX_V2_V0_10_PLAN.md` 第 6–8、11–12、17 节。
- 直接Product来源：[Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)，重点追踪`PM-REQ-005`–`PM-REQ-006`、`PM-REQ-011`–`PM-REQ-022`、`PM-REQ-059`–`PM-REQ-098`及对应场景；本文只将已有代码和测试证明的子集标为当前实现。
- 当前真实来源：本文与`src/movix/app/av_preview.py`、`src/movix/app/preview.py`、`src/movix/ui/qt/_workspace_preview.py`、`src/movix/ui/qt/product_shell.py`及对应app/Qt测试共同固定当前行为；[Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Workspace Composition Architecture](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)与[ADR-0003](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)固定Workspace交接边界。

本文定义平台无关的 A/V transport 状态、master clock observation、buffer/sync 调度、纯端口、fake 实现、错误和生命周期。v0.10.3 的 `PyAVAudioDecoderAdapter` 与 `QtAudioDeviceAdapter` 已实现这些端口，但 PyAV decode/resample、QAudioSink、输出格式协商及设备调优仍是 adapter 实现细节，不改变本文公开状态机契约。

第3、12–15节保留v0.10.2、v0.10.3、v0.10.4及v0.12.2 E1a/E1b在各自时点的实施证据；其中旧`DocumentSession`、legacy provider和双状态投影文字不得解释为当前composition。当前NPE-CUT owner、产品路线和状态矩阵以第16–18节为准。

## 2. 模块与依赖边界

```text
ProgramEvaluationSuccess + exact Time
        ↓
movix.app realtime preflight READY
        ↓
movix.app.resolve_preview_audio_at()
        ↓
movix.app.AVPreviewCoordinator
        ├── PlaybackClockPort
        ├── AudioDevicePort
        ├── AudioDecoderPort
        └── VideoDecoderPort
                 ↓
        immutable requests/results/observations
```

- `movix.app` 可以依赖 `movix.core`、`movix.media` 公开纯值/API 和纯 Python `movix.ui` DTO。
- `movix.app` 不导入 PyAV、PySide6、QAudioSink、QObject、thread 或真实设备类型。
- 端口对象只由 coordinator 在当前 runtime session 持有，不进入 `AVPreviewState`、Project、history 或 JSON。
- fakes 可以内部使用整数 frame 做确定推进；向 coordinator 只公开 `processed_duration: Time` 和纯 sink state。
- v0.10.2批当时未修改`movix.core`、Project JSON v0.2或Simple Plan JSON v0.1；当前Project schema与唯一reader/writer是[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md)的`movix.project.v0.5`，v0.1–v0.4 runtime reader/migration均已删除，不保留第二读取路线。

## 3. 既有 `PreviewCoordinator` 兼容与迁移（v0.10.2历史实施证据）

以下记录v0.10.2批当时未修改Qt的迁移边界，因此保留v0.9静音单帧路径，同时避免两套A/V transport真相；其中“当前example”只表示该历史时点，不描述当前Workspace产品入口：

1. `AVPreviewCoordinator` 是 v0.10 起唯一的 A/V transport 真相，负责 continuous position、requested intent、audio master、buffer、sync、epoch 和 EOS。
2. v0.10 历史时点的兼容记录：既有 `PreviewCoordinator` 暂时保留为 v0.9 Qt 静音单帧兼容入口；当时的 `examples/timeline_viewer.py` 继续只驱动该入口，因而 v0.9 行为不回归。该历史调用方不是当前正式产品入口。
3. 一个 composition root 不得同时向两个 coordinator 发送 transport intent。
4. `TimelineEditCoordinator` 默认仍为 legacy-only，不隐式创建第二个 transport；调用方可显式传入同 Project/Timeline 的 `av_preview`。
5. 显式 A/V 模式下，edit result 的 `av_preview_state` 是 transport 真相；原 `preview_state` 只投影同一 `video_time`，供旧消费者兼容显示。
6. `TimelineEditResult` 保留原字段和原 `error` 位置，在其后增加可选 `av_preview_state`，避免旧位置参数含义变化。
7. v0.10.4 正式 Qt 切换到 A/V state 后，应停止 Qt 对 legacy transport 的驱动，再决定移除或降级旧 API；v0.10.2 不提前修改 Qt。

## 4. 公共状态和值

### 4.1 状态枚举

```python
class PlaybackStatus(str, Enum):
    PAUSED = "paused"
    SEEKING = "seeking"
    BUFFERING = "buffering"
    PLAYING = "playing"
    ENDED = "ended"
    ERROR = "error"
    CLOSED = "closed"


class VisualStatus(str, Enum):
    LOADING = "loading"
    FRAME = "frame"
    GAP = "gap"
    OUTSIDE = "outside"
    ERROR = "error"


class PlaybackClockKind(str, Enum):
    AUDIO_DEVICE = "audio_device"
    MONOTONIC = "monotonic"
```

`PlaybackStatus`、`VisualStatus` 和 `requested_playing` 是正交维度。`BUFFERING + requested_playing=True` 表示用户仍希望播放，但尚未满足启动条件。

### 4.2 `AVPreviewState`

状态至少公开：

```text
generation / device_epoch
exact continuous position / floor-aligned video_time
requested_playing
playback_status / visual_status / clock_kind
buffered_until / submitted_until
当前 preview audio segment
当前 video/audio request
当前 AVPreviewFrame / PlaybackError
纯 audio device state
pending_audio_work / all_output_submitted
dropped_video_frames / diagnostics
```

- `position` 可以不对齐 edit rate；它来自精确 seek 结果、monotonic delta 或 device duration observation。
- `video_time` 始终 floor 到当前 Timeline edit frame，供视频解析和旧 UI 投影。
- state 不包含 decoder、device、clock、thread、PCM payload queue 或 Project 实体引用。
- 所有 DTO 均为不可变 dataclass；状态只存在于 runtime。

### 4.3 请求、buffer 与 observation

- `AudioDecodeRequest` 携带 generation、device epoch、单调 `request_id`、精确 Timeline range、`AudioOutputSpec` 与1..N项有序 `AudioDecodeContribution`（每项含clip/asset/stream/media target、exact AUDIO binding、source range、物理首PTS与sample rate）。
- `PCMBlock` 携带 generation、epoch、绝对 output index 半开区间和 bytes；index 用于 ownership、连续性和 payload 校验，不表示已播放 frame count。
- `PCMBuffered` 携带同一 request ID；一个结果完整覆盖该 bounded request 的精确 Timeline/output 区间。取消后晚到的同 generation/epoch result 也会被过滤。
- `AVPreviewFrame` 携带 generation、Clip ID、精确 Timeline presentation time 和纯 label。
- `AudioDeviceObservation` 只携带 `device_epoch`、`processed_duration: Time`、`AudioDeviceRunState` 和显式 discontinuity 标记。

## 5. 端口与 fake

公开纯端口：

```text
PlaybackClockPort.now -> Time
AudioDevicePort.reset/write/start/suspend/resume/stop/observation/close
AudioDecoderPort.request/cancel/close
VideoDecoderPort.request/cancel/close
```

端口同步失败使用 `PlaybackPortFailure`，coordinator 立即映射为当前 generation/epoch 的 `PlaybackError`。

v0.10.2 提供：

- `FakePlaybackClock`
- `FakeAudioDevice`
- `FakeAudioDecoder`
- `FakeVideoDecoder`

fake device 内部可以精确推进 frames，但 app 只读取 `Time(frames, output_rate)` observation。fake device 保存可测试的纯 effect 记录、当前 epoch queue 和历史 accepted blocks；`reset()` 必须清空当前可播放 queue，旧 epoch block 不能重新进入当前 queue。

fake decoders 支持延迟完成、marker payload/frame、replacement、cooperative cancel、结构化失败和 `retained_tasks` 观察，不创建线程或 Qt event loop。

## 6. Master clock 选择

每次 generation/run 从当前位置扫描到 Timeline EOS：

1. 只要未来存在任一节目选择后的 linked audio content，整次 run 使用 `AUDIO_DEVICE`。
2. 当前即使是 gap/unlinked/video-only，也为 audio run 生成绝对 output-grid silence；clock 不在 segment 边界切换。
3. 整段剩余 Timeline 没有 linked audio 才使用 `MONOTONIC`。
4. linked audio 为 unbound、媒体失败或设备失败时进入 ERROR，不回退 silent monotonic。
5. seek、refresh、retry 或 edit 新 generation 才重新评估；连续 audio run 进入尾部 gap 后仍保持 audio device master。

## 7. Transport

### 7.1 Open 与 play

- `AVPreviewCoordinator` 构造支持显式 `initial_position: Time = Time.zero()` 参数，供标签首次等待期间定位、失败后重建及刷新恢复统一保留有效目标位置；
  - 默认值：`Time.zero()`，保持初始从时间 0 开始的既有默认行为；
  - 合法非零值：若 `0 < initial_position < duration`，coordinator 直接从该位置初始化，首次解码请求直接针对该目标位置，绝不先向时间 0 请求；
  - 负时间：传入 `initial_position < Time.zero()` 时抛出 `ValueError("initial_position must not be negative")`（类型非 `Time` 时抛出 `TypeError`）；
  - 非帧对齐：传入的时间值按当前 Sequence edit rate 规整对齐至最近编辑率网格（`_align_to_edit_rate`）；
  - 达到或超过 EOS：传入 `initial_position >= duration`（或空 Timeline `duration == Time.zero()`）时，位置钳制为 `duration`，状态直接为 `PlaybackStatus.ENDED` 与 `VisualStatus.OUTSIDE`，不调度超出范围的解码工作；
- open 后在未达 EOS 时为 PAUSED，并立即请求目标位置的视频 frame 或发布 GAP；不打开音频设备；
- 空 Timeline 或 position >= duration 为 `ENDED + OUTSIDE`；
- PAUSED play 设置 `requested_playing=True`；
- audio run 先 reset/建立 epoch、进入 BUFFERING；达到 preroll 且首个 visual frame/gap 已知后才 start device。
- monotonic run 在首个 visual frame/gap 已知后锚定 clock 并进入 PLAYING。
- BUFFERING/PLAYING 中重复 play 幂等。
- ENDED play 建立新 generation，从 Time.zero() 重启。
- ERROR 中 play 不隐式 retry。

### 7.2 Pause / resume

- audio PLAYING pause 先读取并单调钳制最新 duration observation，再得到 `epoch_anchor + processed_duration` 的 exact Time；随后 suspend device。
- pause position 是 device observation 精度下的 exact Time，不是 sample-exact 或 acoustic-exact timestamp。
- pause 保留当前 epoch 和已提交 buffer；取消不再需要的 pending decode。
- BUFFERING/SEEKING 中 pause 不读取或推进尚未启动的 clock，只取消 pending work 并保留当前位置/已完成 frame。
- resume 沿同一 epoch、同一绝对 output grid 继续，buffer/visual 足够时调用 resume；不会退回整个上一视频帧。
- monotonic pause 保存 `anchor_position + (now - anchor_now)`。

### 7.3 Seek / refresh / retry

- seek 输入必须是 `Time`；负值发布 `core/invalid_time` ERROR。
- 用户 seek 继续使用最近 edit frame、半帧取后的规则；结果 >= duration 规范为 duration/ENDED。
- seek/edit/refresh 在建立新 generation 前取消旧 worker并 reset 旧 PCM；generation 和 device epoch 随边界递增。
- refresh 从当前 master exact position 重建 plan，保留 `requested_playing`。
- retry 只在 ERROR 中重建 generation；若错误前仍有 playing intent，达到新 preroll 后恢复。

### 7.4 EOS

audio EOS 必须同时满足：

```text
all_output_submitted
and no pending audio request/work
and processed_duration >= submitted_duration（经钳制）
and sink state == IDLE/drained
and no error
```

仅“所有 output 已提交”或仅 `IDLE` 都不能结束。满足组合条件后 position 精确规范为 Timeline duration，状态 ENDED/OUTSIDE，清 frame/request，`requested_playing=False`。

若当前剩余区间在 output grid 上为零帧，planner 必须向下一 segment 前进；若到 EOS 且没有任何待 drain frame，则直接 ENDED，不建立错误或循环。

## 8. Buffer 与 silence

v0.10.2 当前工程默认：

```text
PCM block target  20 ms
minimum preroll   100 ms
low watermark      60 ms
high watermark    250 ms
hard queue cap    500 ms
```

- 所有值是 exact `Time`，output index 使用 v0.10.1 的 ceil/绝对 grid。
- BUFFERING 填充到 high watermark；PLAYING 仅在 ahead 不高于 low watermark 时触发 refill。
- 每个请求不超过 high target；所有 block end 必须位于 current position + hard cap 内。
- block 必须 generation/epoch 当前、absolute indexes 连续、payload 长度与 format/channel/frame count 相等。
- gap silence 按同一 grid 生成全零 fake PCM；content 不得用零填充隐藏错误。
- pause 不继续无界预取；seek/edit/refresh/close reset queue。

这些默认只属于 v0.10 工程调优，不进入 Project/JSON、语言向量或永久公共格式。`AVPlaybackTuning` 是 runtime session 配置；v0.10.3 可以凭真实设备证据调整默认并同步 ADR/测试。

## 9. Video sync

当前工程默认：

```text
soft = max(one edit frame, 40 ms)
hard = max(three edit frames, 100 ms)
hard condition hold = 100 ms master progress
```

- future frame 在其 presentation time 前只进入 bounded future queue，不提前显示。
- 当前 frame 落后超过 soft 时丢弃并增加 `dropped_video_frames`；音频不等待或变速。
- cut/gap 重新解析当前 visual；gap 清 frame，不能保留上一 Clip。
- 无可用目标 frame或旧 frame 落后超过 hard，并持续 hold 时间时，冻结最后确认 position、reset device、device_epoch+1、进入 BUFFERING 并从绝对 grid 重建。
- monotonic 只负责 silent run；audio run 的 wall clock 不修正 device observation。

## 10. Underrun、clock discontinuity 与错误

- raw processed duration 轻微倒退时钳制到 last observation，并记录 `audio_clock_regression_clamped`。
- observation 超过已提交 duration 时钳制到 submitted 上界。
- 显式 discontinuity 不伪造 frame count；冻结当前确认位置并建立新 device epoch。
- PAUSED 中普通迟到 progress observation 不再移动 playhead；显式 discontinuity 仍 reset 旧 PCM、建立新 epoch，并保持 PAUSED。
- requested playing 时 `IDLE` 但 EOS 组合不成立，属于 `audio_output_underrun`：reset、BUFFERING、重填，不是 EOS。
- device ERROR 映射 `audio_device/audio_output_fatal`；open/write 等端口错误保留其稳定 code。
- block identity 不匹配、buffer gap/overlap、payload 不匹配或 planner 不前进属于 `playback` error；整组 block 在写设备前先完成结构校验。
- linked unbound 为 `media/media_binding_missing`，不扫描唯一流、不静音降级。
- 任一错误使 device epoch 失效，以新废弃 epoch reset/stop 并清除当前声音工作，但不修改 Project/history/dirty。
- reset 新 epoch 失败时仍尝试 stop 旧 epoch，再发布结构化 device error，不能让旧 PCM 因 reset 失败继续发声。

`PlaybackErrorKind` 固定为 `core`、`media`、`audio_device`、`playback`。UI/adapter 应判断 kind/code，不解析 message。

## 11. Generation、epoch、stale 与 close

- generation 表示 Project/position/plan 语义版本；seek、refresh、retry、edit 和 close 递增。
- device_epoch 表示一次设备 processed-duration 零点；seek/edit/reset/underrun/discontinuity/close 递增。
- PCM 必须同时匹配 generation、epoch、request ID；video/frame/error/finished 至少匹配 generation，device observation 还必须匹配 epoch。
- stale success、PCM、frame、error 和 finished 均返回当前 state，不调用设备、不更改诊断或状态。
- close 顺序：标记 closed/generation+1、reset/stop device、cancel workers、close decoder/device ports、清 runtime queue，最后发布 CLOSED。
- close 幂等；关闭后 transport intent 明确拒绝。
- fakes 的 `retained_tasks` 在 close 后必须为零；不使用线程强杀。

## 12. Editing integration 与工程不变量（v0.10.2历史实施证据）

本节记录v0.10.2当时`TimelineEditCoordinator`与legacy投影的集成形状；当前NPE-CUT已改为每标签`ProjectSession`统一Project history及Qt按exact Project revision刷新，见第16–17节。

`TimelineEditCoordinator(..., av_preview=...)` 只接受同一 Project 对象和 Timeline ID。

每次 edit、undo、redo 或 rejected edit：

1. A/V coordinator 从当前 master observation 取得 exact position。
2. reset 旧 epoch PCM，取消旧 generation work。
3. generation+1，从当前 Project 重新解析 segment/request。
4. 保留原 `requested_playing`；需要播放时回到 BUFFERING。
5. 生成 `TimelineEditResult.av_preview_state`。
6. legacy `preview_state` 只 seek 到新 `video_time` 并以 immutable flag 投影 requested-playing；其内部 v0.9 coordinator 保持暂停，不再独立 play/advance。

rejected edit 也执行同一刷新。无论 refresh、media/device/playback error 成功与否：

- Project canonical dict 不变，除非编辑本身被接受；
- playback 不创建 HistoryEntry；
- rejected edit 不移动 cursor/saved_cursor；
- playback failure 不改变 dirty/can_undo/can_redo。

## 13. v0.10.2 验收边界

自动测试覆盖：

- open/play/pause/resume/seek/outside/restart/retry/close；
- current gap + future linked audio 与 tail silent re-evaluation；
- 同一 audio epoch 跨 gap→content 与相邻 linked hard cut 的绝对 PCM 连续性；
- zero-output-frame segment 前进/EOS；
- preroll、low/high watermark、hard cap 和连续 indexes；
- future hold、late drop、hard rebuffer；
- processed regression、explicit discontinuity、underrun 和组合 EOS；
- device/decoder failure、stale generation/epoch/request、close retained work；
- edit/undo/redo/rejected refresh 与 Project/history/dirty 原子性；
- legacy-only 模式不隐式创建 A/V transport。

v0.10.3 已补齐 PyAV resampler phase、真实 QAudioSink observation、设备 format support 与真实 worker/thread 技术证据。v0.10.4 已完成正式 Qt controller/composition 自动接入；用户已于 2026-07-16 确认真实窗口和 audible A/V sync 人工验收通过，v0.10 阶段关闭。

## 14. v0.10.4 正式 Qt 消费边界（历史实施证据）

- `MonotonicPlaybackClock` 是标准库纳秒 observation 的纯 `PlaybackClockPort` 实现，仅供 silent-only run 使用。
- `has_future_linked_preview_audio()` 复用节目解析跨 gap 查询未来 linked audio；composition root 据此决定是否创建音频设备，不根据 `AVClipLink` 数量猜测。
- `QtAVPreviewController` 不持有第二份 transport state；唯一 QTimer 只唤醒 `AVPreviewCoordinator.pump()`。
- panel 只发送纯 `Time` intent并显示 `AVPreviewState`；不查询 Project、不解析 source/sample time。
- 帧对齐编辑 intent（正式 Ctrl+B）使用 `AVPreviewState.video_time`，不得使用可能处于 edit-frame 之间的连续 `position`；对齐仍由 app/Core 既有解析提供。
- `PlaybackStatus.ERROR` 时正式 panel 禁用 Play/Pause、启用 Retry；seek 保持现有错误恢复入口。
- formal editing result 直接显示 `TimelineEditResult.av_preview_state`；legacy projection 不驱动 timer 或 decoder。
- 自动实现与用户真实窗口/扬声器验收均已完成，本契约对应的 v0.10 产品路径已最终验收；多设备或 sample-exact 声学保证仍不在范围内。

## 15. v0.12.2 composition 增量：Session Runtime Owner Handoff（E1a/E1b历史实施证据）

本节是明确标记的 **v0.12.2 E1a/E1b composition 增量**：E1a 锁定 session runtime owner handoff 边界，E1b 已完成受限的 private provider/runtime bundle 与一次性 preview binding seam 纯 Python 实现；它不追改第3节和第12节已经完成的 v0.10 兼容/编辑结论，也不表示 E 整体 runtime、Qt 产品壳、真实 factory/adapter 或 composition root 已经实现。

- private provider 在任一 resolve 首次观察到没有对应 bundle 的 fresh READY session 时，必须立即创建并缓存最小 `TimelineEditCoordinator(..., editing_session=DocumentSession.timeline_edit_session, av_preview=None)`；该首次观察可来自普通 `router.snapshot()`、Snapshot A 或 Snapshot C。同一 session 的 coordinator identity 稳定，后置 preview 组装不得替换该对象。
- 真实 `AVPreviewCoordinator` 只能在 Router 返回后由 composition staged 创建，并先验证与当前 DocumentSession 的 Project/Timeline/session identity；它不是 provider resolve 的副作用，provider 不导入 Qt、PySide6、PyAV、decoder、audio device、worker 或 timer。
- 唯一允许的私有 binding seam 只允许该 coordinator 的 `av_preview` 从 None 绑定到同一 Project/Timeline 的 A/V coordinator；同一对象重复绑定幂等，替换、解绑和 identity 错配禁止。bundle 的 preview 引用与 `TimelineEditCoordinator.av_preview` 必须在同一串行 composition 提交中为同一对象或均为 None；该 seam 不加入任何 package `__all__`。
- DocumentSession 仍是已 attach preview 的 close authority。OPENING/SAVING/CLOSING/partial-close 保留既有 session bundle；同一 session SAVING 时 coordinator、preview 及 bundle 中已有的 export 引用完全稳定，Save/Save As 不得创建、替换、绑定/解绑或丢弃它们，回 READY 后继续复用。既有“document save 不重建 preview/export”不变量不变；NO_DOCUMENT/CLOSED 后 provider 才只丢引用，不重复 close。staged/attach/binding 失败的精确清理边界见 [Document Lifecycle v0.1](DOCUMENT_LIFECYCLE_V0_1.md) 第9.1节与 [Command Routing v0.1](COMMAND_ROUTING_V0_1.md) 第4.1节。
- `attach_child_coordinators()` 产生的 `DocumentState.state_revision` 只由下一次正常 Router projection 吸收；不得为绑定或 preview 组装伪造 Snapshot、替代 Project truth 或改变 v0.10 transport state machine。

## 16. 当前NPE-CUT owner与产品composition

当前产品owner链固定如下：

```text
ProjectSession
  └── exact published Project + unified history / baseline / dirty / revision
          ↓ fresh Project observation
Workspace
  └── tab lifecycle + exact runtime acceptance + Close/Exit teardown
          ↓ one stable private composition per READY tab
_WorkspacePreviewRuntime
  ├── AVPreviewCoordinator         唯一transport state owner
  ├── decoder/device/clock ports   runtime-only资源
  ├── QtAVPreviewController        timer与port result接线
  └── ReferencePreviewPanel        intent与只读状态投影
          ↑ exact-origin command delegation
WorkspaceCommandRouter             只保存command observation，不拥有transport
```

- `ProjectSession`是每标签published Project和统一history的唯一owner；Preview只读取fresh Project，不把position、frame、error、generation、device epoch或transport intent写入Project、history、dirty、semantic baseline或Project JSON。
- `Workspace`拥有标签生命周期、exact `tab_id/session_id/runtime_id/runtime_generation`接受域及Preview teardown交接，但不复制A/V状态。每个READY标签恰有一个稳定`_WorkspacePreviewRuntime`；切换标签和Save/Save As不替换该runtime或其`AVPreviewCoordinator`。
- `AVPreviewCoordinator`拥有本标签continuous position、requested intent、playback/visual状态、buffer、generation、device epoch、frame/error接受与close进度。edit rate只从`Project.sequence.program_settings.edit_rate`取得，Qt不提供默认rate，Timeline也不保存rate缓存。
- `_WorkspacePreviewRuntime`是私有Qt composition，不进入任何package `__all__`。它组装ports/controller/panel、把transport intent交给唯一`WorkspaceCommandRouter`、把seek绑定exact当前runtime，并在Project/path变化时刷新同一coordinator和decoder媒体目录。
- `WorkspaceCommandRouter`只从fresh Workspace/per-tab事实投影command state，并把Play/Pause、从头开始和Retry委托给captured exact runtime；其`PreviewCommandObservation`不是第二transport state。`WorkspaceWindow`、controller和panel可以暂存显示投影或引用，但不得独立推进position、generation、requested-playing或错误终态。
- 公共`PreviewCoordinator`继续是独立、无媒体I/O的单帧解析协调能力，其公开行为由`tests/app/test_preview_coordinator.py`等既有测试保留。当前Workspace产品代码不构造、不驱动它，也不把它作为`AVPreviewCoordinator`的compatibility adapter、fallback或第二transport owner。
- 当前产品入口是`movix -> application.main -> WorkspaceWindow -> _WorkspacePreviewRuntime -> AVPreviewCoordinator`。`examples/timeline_viewer.py`只保留开发/兼容薄委托，不是当前正式产品入口。源码调用方扫描中，产品`PreviewCoordinator(...)`构造为0，产品`AVPreviewCoordinator(...)`构造点仅在`_workspace_preview.py`；两条公开能力不存在双产品transport路线。

## 17. 当前实施矩阵

| 场景 | 当前NPE-CUT实现事实 | owner与隔离边界 |
| --- | --- | --- |
| New / Open | 每个新READY标签创建自己的稳定`_WorkspacePreviewRuntime`和exact `AVPreviewCoordinator`；当前代码Open只接受`movix.project.v0.4` | 不复用其他标签runtime，不从current tab推断Project |
| Play / Pause / seek / Retry | Play/Pause、从头开始和Retry经唯一Router绑定exact origin；panel seek只接受当前exact runtime。ERROR中Play/Pause禁用，Retry启用；`AVPreviewCoordinator.retry()`在非ERROR时不建立新generation | Retry不是从头开始或普通Play；Qt timer只调用`pump()`，不推进第二状态 |
| 编辑后的fresh refresh | exact标签Project revision实际变化时，同一Preview runtime读取该标签fresh Project并建立一个新generation；Trim、Move、Undo等成功提交路径已覆盖。当前rejected/no-op编辑不建立新generation，因此只完成`PM-SC-034`的成功提交refresh子集 | ProjectSession/history先提交；Preview只消费commit后观察，不参与事务。Product要求的rejected-edit重新观察边界仍未实现 |
| ProgramSettings / edit rate | coordinator、seek对齐和panel timeline配置均读取`Project.sequence.program_settings.edit_rate`及Timeline duration。Canvas的持久owner和Project JSON round trip已实现，含Canvas的fresh Project也会随refresh进入同一coordinator | 当前`_configure_project()`不向panel提供Canvas，Qt渲染只按Widget矩形缩放图片；Program Preview尚未消费Canvas宽高、方向或fit/center/black构图 |
| Save | 普通Save不替换Preview runtime；成功且Project revision未变时不伪造refresh，失败保持runtime、path、generation和Project观察 | baseline/dirty由ProjectSession拥有，Preview state不进入Save |
| Save As | publication成功后只刷新exact origin标签的`project_path`、video/audio decoder媒体目录与同一coordinator generation；即使期间切到B，也不刷新B或替换A/B runtime | path与publication由Workspace/ProjectSession拥有；Preview只消费committed path |
| 标签切换 / foreground loss | Workspace commit current tab之前，旧前台exact Preview先捕获稳定position并暂停；切回不自动播放，也不关闭或重建两个标签runtime | 旧声音工作不跨标签继续；新标签不继承requested-playing |
| Close / aggregate Exit | Preview teardown参加exact标签Close与每个Exit child的terminal顺序；失败保留原operation并只重试未完成步骤，retry按operation与runtime identity校验，不能被后来current tab重定向 | Preview真实CLOSED后才完成对应child交接；close幂等且stale result失效 |
| active Export隔离 | Preview失败、foreground pause或teardown不伪造Export terminal，也不取消或替换另一个标签/原标签的Export job与global slot；active Export仍按其真实terminal推进Close/Exit | Preview与Export各自拥有领域状态；Workspace只协调lease和生命周期顺序 |
| stale generation / result | frame/error/worker finished至少校验generation；PCM和device observation还校验device epoch，PCM另校验request与buffer identity；Router再校验exact tab/session/runtime generation | late result既不能覆盖新Project/path/position，也不能投影到其他标签 |

与Product需求的当前关系如下；“已实现”仅指表中列出的Program Preview与Workspace子集，不代表整组编号全部完成：

| Product锚点 | 当前已实现子集 | 仍未完成 |
| --- | --- | --- |
| `PM-REQ-005`–`PM-REQ-006`、`PM-REQ-091`–`PM-REQ-098` | Program Preview绑定exact Project/Sequence，读取持久ProgramSettings的edit rate并消费Timeline duration；Canvas作为同一ProgramSettings的持久字段及round trip已实现。画面内容仍只来自当前有限top-visible/linked-audio resolver | Program Preview对Canvas的视觉消费、横竖方向、fit、center、black一致性、`PM-SC-040`–`PM-SC-042`及完整Program Semantic Evaluation均未实现 |
| `PM-REQ-011`–`PM-REQ-022`、`PM-SC-001`–`PM-SC-006` | Program Play/Pause、seek、ENDED重启、position与错误状态已有transport和Qt投影 | 完整逐帧、scrub、专业timecode以及完整Source transport |
| `PM-REQ-059`–`PM-REQ-083`、`PM-SC-017`–`PM-SC-026` | linked A/V、gap/EOS、structured error、ERROR-only Retry、成功提交编辑后的fresh refresh和stale隔离已有代码/测试 | rejected/no-op编辑后的重新观察、完整媒体状态与恢复产品面、更多设备/监看能力及全部专业质量门 |
| `PM-REQ-084`–`PM-REQ-090`、`PM-SC-034`–`PM-SC-044` | 当前准确完成`PM-SC-038`、`PM-SC-039`、`PM-SC-044`，以及`PM-SC-034`中成功提交编辑后的fresh refresh子集；对应per-tab runtime、foreground-loss pause、Save As目录刷新、exact Close/Exit teardown及active Export隔离已接入WorkspaceWindow | `PM-SC-034`的rejected-edit分支、`PM-SC-035`–`PM-SC-037`及`PM-SC-040`–`PM-SC-043`未因本批完成；完整Source Monitor、Source range/transport和后续P1/P2 monitoring能力仍是差距 |

## 18. 验收证据、剩余差距与NPE-CUT停止线

- 第13–15节的v0.10.2/.3/.4及v0.12.2 E1a/E1b日期、测试数据、人工验收和当时授权边界原样作为历史证据保留；它们不说明当前仍使用`DocumentSession`、旧provider bundle或legacy Preview transport。
- 既有针对性人工证据：`PRE-R1 = PASS`，确认播放中seek；`PRE-R2 = PASS`，确认Timeline Trim后Preview读取fresh Project并刷新。它们只关闭各自Preview针对性复测，不代表完整Preview / Monitoring Product或整个NPE-CUT最终综合人工验收完成。
- 当前Qt聚焦回归还覆盖每标签独立runtime、切换前exact foreground-loss pause、切回不自动播放、Save As exact目录刷新、stale generation隔离，以及Preview teardown失败后绑定同一Close/Exit operation的重试。上述自动证据不能扩大解释为完整人工产品验收。

当前仍明确未完成：

- 完整Source Monitor、Source range与Source transport；
- 完整逐帧、scrub和专业timecode交互；
- 完整媒体状态、诊断与恢复产品面；
- Product定义的P1/P2 monitoring能力；
- Program Preview对持久Canvas的实际视觉投影，以及与Export的fit/center/black一致性；
- rejected/no-op编辑后的Product要求重新观察边界；
- 多轨Program Semantic Evaluation、效果、混音与色彩语义；
- `OPEN-012`正式性能基线。

Export三份详细Contract、Package API Map、`docs/PROJECT_CONTEXT.md`和`docs/DOCUMENTATION_INDEX.md`已经由后继文档批完成同步；完整`pytest`为1465 passed、0 skipped，其他自动代码、owner与依赖门也已通过。2026-08-12用户通过正式`movix`完成B工程Preview的实际画面/声音、Play/Pause/Seek、多标签隔离及Close/Exit人工smoke并报告无问题；上述证据只覆盖直接Preview子集，不改变本节列出的Preview Product差距。README按项目策略延期至产品阶段完成或用户另行授权后集中同步，不属于NPE-CUT门禁。001D4正式`movix`入口复验已确认菜单无Media，Open、Preview、Export、多标签、Close、Exit均正常且无异常。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`。

## 19. v0.4-only Media Admission reset（Accepted；001C3已完成Qt consumer cutover）

本节显式supersede本文中把`unverified`一律阻塞、把legacy/opaque输入视为当前产品路线，或把Expected Media cutover描述为已关闭的当前行为结论；历史transport、测试和人工证据不被抹除。

- Preview admission只接受v0.4 Project、exact Program、严格local semantic target和fresh完整observation。`unverified`表示Project尚无expected baseline；只要fresh observation、binding、stream事实、decode/capability与Preview policy全部通过，结果就是READY，仍以unverified标签投影，不伪装成`match`。
- `match`可进入READY；`changed`、`missing`、`unsupported`必须返回各自typed blocked。不存在旧URI、opaque target、其他stream、其他路径或旧resolver fallback。
- filesystem/probe I/O可以用于取得fresh observation；decoder创建、decode、render、audio device和播放I/O只能发生在最终Preview admission为READY之后。
- observation、preflight和Preview runtime均不得建立或修改expected baseline，也不得推进Project、history、dirty或Project revision。正式Import首次建立baseline，显式Replace替换baseline，Relink只改semantic target且不重置expected baseline。
- Preview不提供Accept Current Media动作。当前正式 Media Import 已由 Editor Review/Project transaction 接入，Media Panel 已提供只读 observation、Recheck 与 Strict Relink；Replace和完整Media Panel仍由后续独立Media产品阶段按各自Accepted Product与Contract实现。Preview仍只消费fresh owner-issued evidence，不拥有Relink动作或Project commit。

001C3已满足本节的Qt consumer边界：Preview与Export只消费Workspace唯一owner的final batch DTO，Qt旧Accept/legacy/opaque及单work调用方已删除；公共planning由`movix.app.media_observation_planning`拥有并从`movix.app`根入口提供。001D1已完成fixture/example/smoke重建，001D2完整pytest自动门已通过，001D4正式`movix`入口人工复验属于历史v0.4-only Media cutover范围；当前正式Import与Strict Relink已在后续Media产品批次接入，本次Strict Relink自动回归已通过但正式GUI仍为`DEFERRED`。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`。Replace和完整Media Panel仍未完成，本状态不构成完整Preview Product场景完成。

## 20. REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`。Preview 范围只增加 `preview_admission_failure` 与 `preview_playback_failure` 两类 private typed observation；Preview owner 继续拥有 typed code、generation、device epoch、request identity、Project/source revision、blocked/ERROR、Retry、cancel/stale/closed 与恢复动作。唯一 runtime observer 只旁观，不创建第二 coordinator、decoder、adapter、state 或 callback。

| 路径 | observation / correlation | 不变量 |
| --- | --- | --- |
| batch plan、subscribe、delivery、preflight typed blocked 或 caught exception | `preview_admission_failure`；tab/session/runtime generation、Project/source/request revision、batch/subscription、phase/lifecycle | 最终 READY 前不创建 decoder/controller；blocked 文案来自闭集 typed code；不改 Project/history/dirty/revision |
| `PlaybackError`、worker/port caught exception | `preview_playback_failure`；Preview generation、device epoch、request identity、kind/code/phase | 只有 ERROR 启用 Retry；Retry 建立新 generation；stale/closed result 不覆盖当前 state |
| terminal 后 worker/port late exception | Debug-only `late_discarded` | 不复活 frame/error/delivery/callback，不推进 generation/device epoch/request |
| success、用户取消、policy disabled、stale、closed、正常 late result | 不建立泛化 observation | 继续由现有 Preview 状态机丢弃或投影，不伪装为错误 |

Preview panel 正常展示的媒体 target/path 属于 Preview 功能界面和本 Contract 的节目/媒体投影权限，不是 Local Diagnostics sink，FDL-06 不删除或降阶该正常信息。只清理错误消息、Diagnostics projection 与 raw bypass；普通 UI 不显示 exception message、Media stack 或 raw diagnostics，用户文案只从 typed code 映射。File/View/Copy 只取得稳定 code/phase/lifecycle/alias，Debug 才可取得已验证完整 identity 与过滤 exception metadata。

顺序批 `001G2C` 覆盖正式 Workspace Preview admission，`001G2D` 覆盖正式 Preview worker/playback；两批按各自唯一owner和可独立验证结果组织，并分别验证 final admission、generation/device epoch/request、ERROR-only Retry、stale/closed/late 隔离与 raw 路线删除。当前未接正式 Workspace composition 的旧 Preview adapter继续 `DEFERRED`，不在这两批顺便清理，也不得成为第二 observer 或 fallback。FDL-06 尚未实施。

## 21. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-G2C-SCOPE-001G2CR = Accepted`（2026-08-18）。本节正式 `REOPEN` §20 对 Preview admission 的未锁定字段/入口 grammar，以及 Local Diagnostics Runtime §28.3 的 original `001G2C` file table；纠正后的完整六源五测范围、闭集和 Entry grammar 由 [Local Diagnostics Runtime v0.1](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §34 拥有。本节不表示 Preview admission 已实施，也不改变 §20 对 `preview_playback_failure` 延后至 `001G2D` 的决定。

直接 Product 锚点只取 `RDI-REQ-074`–`RDI-REQ-079`、`RDI-SC-037`–`RDI-SC-041`，以及 Preview admission 适用子集 `PM-REQ-079`–`PM-REQ-083`、`PM-SC-027`、`PM-SC-028`、`PM-SC-030`、`PM-SC-031`、`PM-SC-033`。本登记不宣称完整 Preview Monitoring Product、播放 worker、Source Monitor、`PM-SC-034`–`PM-SC-044`、Export、Theme 或 FDL-07 完成。

### 21.1 纠正后的 admission owner 与范围

Preview 每标签 runtime 仍拥有 admission state、request revision、runtime generation、source context、cancel/stale/closed、恢复动作和 Project 不变量。唯一 application-private Diagnostics observer 只从 Preview runtime 接收已经由 owner 签发的 typed observation 或同 phase 的瞬时 caught exception；它不创建 Preview coordinator、decoder、controller、subscription、callback 或新的 state。`product_shell.py` 只把同一 observer 对每标签 Preview runtime 传递一次；不得创建第二 observer/runtime/writer/redactor，也不得读取 current tab 或 Widget 文本来补 correlation。

纠正后的 G2C 由原三份 Preview admission 源码/测试加上真实接线的 `src/movix/app/_local_diagnostics.py`、`src/movix/application_entry.py`、`src/movix/ui/qt/product_shell.py` 和 `tests/app/test_local_diagnostics_runtime.py`、`tests/test_application_entry.py` 组成。播放 worker、Preview panel、`src/movix/ui/qt/application.py`、Export、Theme 和新文件均不在范围内。

### 21.2 phase、typed blocked 与 caught exception

`preview_admission_failure` 的 `source` 固定为 `preview`，`origin` 固定为 `workspace_preview_runtime`，phase 只允许 `plan`、`subscribe`、`delivery`、`preflight`。严格 code/lifecycle 闭集如下；每个 code 只能使用同行组合：

| phase | typed blocked | typed lifecycle | caught exception code | caught lifecycle |
| --- | --- | --- | --- | --- |
| `plan` | 现有 `ProgramInvalidCode`、`ProgramUnsupportedCode`、`ProgramUnknownCode` 的全部 `.value` | `blocked` | `preview_plan_exception` | `failed` |
| `subscribe` | 空集 | 不适用 | `preview_subscribe_exception` | `failed` |
| `delivery` | `MediaObservationFailureReason` 中除 `cancelled`/`stale`/`closed` 外的全部 failure `.value` | `failed` | `preview_delivery_exception` | `failed` |
| `preflight` | 现有 `ProgramPreflightBlockedCode` 与 `ProgramPreflightInvalidCode` 的全部 `.value` | `blocked` | `preview_preflight_exception` | `failed` |

完整 literal code list、`batch`/`batch_revision`/`subscription` sentinel、异常 body、四 profile 和 Application Entry grammar 以 Local Diagnostics Runtime §34 为唯一 authority。`ProgramPreflightStaleCode`、Media 的 `cancelled`/`stale`/`closed`、`pending`/`ready`/成功、用户取消、policy disabled 与正常 late delivery 均不建立 observation。任何 caught exception 在原业务已 terminal 后只能成为 Debug-only `lifecycle=terminal`、`late_discarded=true`，不复活 subscription/callback/decoder/controller 或业务终态。

### 21.3 exact correlation、READY gate 与 UI

每条 observation 必须来自同一 immutable origin，并携带 exact `tab_id`、`session_id`、`runtime_id`、`runtime_generation`、`project_id`/`project_revision`、`source_context_id`/`source_context_revision`、`request_id`/`request_revision`。delivery/preflight 还必须携带 owner-issued batch/evidence-set identity、batch revision 和 subscription identity；plan/subscribe 只能按 §34 规定使用尚未建立 owner identity 的 `-` sentinel。不得读取 current tab、Widget、panel 文本、Project path 或异常文本补值。

只有 `ProgramPreflightReady` 才允许创建 decoder/controller 和后续 playback stack；plan、subscribe、delivery、preflight blocked/exception、cancel、stale、closed 不修改 Project/history/dirty/revision。Preview UI 只能按闭集 typed code 使用稳定文案，删除 `str(error)`、`failure.message`、`str(issue)` 和任何 raw provider/OS 文本透传。Preview 正常媒体 target/path 仍属于 Preview 功能界面，继续保留，不进入 Diagnostics sink。

本节是设计登记，不发布源码提示词；实施门仍是 Local Diagnostics Runtime §34.8 的六源五测聚焦验证。当前实现状态继续为 `001G2C` 尚未开始、`001G2D` 尚未开始，FDL-07 尚未开始。

## 22. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted`（2026-08-18）。本次只接受 Preview admission 的四 phase 实施：plan、subscribe、delivery、preflight 的既定 typed/caught 闭集、冻结 admission correlation、blocked/failed/terminal late 生命周期与 READY gate。有效 admission 的 caught exception 为 `failed`；stale/closed/terminal late 只进入 Debug `late_discarded=true`，不进入 File/View/Details/Copy，也不改变 Preview、Project/history/dirty/revision 或其他业务终态。

实现保持每标签 Preview owner、同一 application-private observer/runtime/writer/redactor 与既有 composition；刷新和双 tab 使用独立冻结 correlation。Preview UI 与 Diagnostics 只使用稳定 typed code 文案和过滤后的安全 projection；Entry 只接受已登记 Preview family，并拒绝 `=`、控制字符、非 ASCII、额外字段和结构注入，同时允许 frame 文件名内部 ASCII 空格。未接入 `preview_playback_failure`、playback worker、Export、Theme、公共 API 或第二路线。

既有回流证据（本轮不重跑）为六份源码 `py_compile` 通过及五份聚焦测试合计 `247 passed`。retired admission/correlation 未显式回收，仍是 FDL-07 非阻塞资源审计风险。完整 Preview、playback、Export、Theme、FDL-07、正式入口 smoke、Linux 和完整 PySide6 矩阵仍未接受；唯一下一门为尚未开始的 `001G2D`。
## 23. REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR Accepted

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-PREVIEW-PLAYBACK-G2D-SCOPE-001G2DR = Accepted`（2026-08-18）。本节显式 `REOPEN` §20 中尚未可实施的 `preview_playback_failure` 行为，并 `SUPERSEDE` 其未封闭的 playback Diagnostics 边界。Local Diagnostics Runtime §36 拥有 observer、四 profile 和文件表；本节拥有 Preview coordinator、audio/video worker、playback port 的 typed error、caught exception、state admission 与 terminal-late 不变量；Application Entry §14.25 拥有独立 playback Debug grammar。三处必须保持同一 closed set，本节不表示源码、测试或完整 Preview Product 已实施。

直接 Product 锚点只取已经 Accepted 的 `RDI-REQ-074`–`079`、`RDI-SC-037`–`041`、`PM-REQ-079`–`083`、`PM-SC-029`、`PM-SC-032`、`PM-SC-033`。本节不新增 Preview/Export/Theme/Project 选择，不改变 `movix.app` 依赖方向、公共 API、`PlaybackError` foundation owner、Project/history/dirty 或已有 Qt composition。

### 23.1 owner、边界与唯一 failure handoff

`AVPreviewCoordinator` 是每标签连续 position、requested intent、`PlaybackStatus`/`VisualStatus`、frame/error、generation、device epoch、request 和 close progress 的唯一 owner。`AudioDecoderPort`、`VideoDecoderPort`、`AudioDevicePort` 与 `PlaybackClockPort` 只拥有各自 transient runtime I/O；audio/video worker 只拥有一项 exact request 的执行，不拥有 Preview state、Project、history、Diagnostics 或 UI callback。`av_preview_controller.py` 只连接既有 typed signal 并把结果交回 coordinator；`preview_panel.py` 只投影 state。

唯一 playback failure handoff 为：

```text
coordinator / worker / port
    -> typed PlaybackError or one transient caught exception
    -> same application-private Diagnostics observer
    -> one LocalDiagnosticsRuntime writer/redactor and its profiles
```

worker/port 不得直接写日志、调用 observer、读取 current tab、读取 panel 文本或生成第二 callback。`PlaybackError.message`、`PlaybackError.details`、`PlaybackPortFailure.message` 和 caught exception instance 只在 owner boundary 内瞬时存在；它们不能进入 `AVPreviewState.diagnostics`、Preview UI、File/View/Details/Copy 或未经 redaction 的 Debug。`PlaybackWorkerFinished`、audio underrun、clock epoch discontinuity 和 hard rebuffer 是正常 state-machine signals，不是 failure observation。

### 23.2 `PlaybackError` kind/code/phase 完整闭集

`PlaybackErrorKind` 固定为 `core`、`media`、`audio_device`、`playback`。`phase` 固定为 `coordinator`、`audio_worker`、`video_worker`、`port`；phase 是实际捕获 owner boundary，不是收到 error 的下游函数名。以下表是唯一 recognized typed `PlaybackError` 闭集：

| phase | kind | exact code closed set |
| --- | --- | --- |
| `coordinator` | `core` | `invalid_project`、`invalid_time`、`frame_misaligned`、`unsupported_conform`、`unsupported_operation` |
| `coordinator` | `media` | `media_binding_missing` |
| `coordinator` | `audio_device` | `audio_output_device_missing`、`audio_output_fatal` |
| `coordinator` | `playback` | `playback_audio_decoder_missing`、`playback_audio_result_mismatch`、`playback_buffer_discontinuity`、`playback_buffer_identity_mismatch`、`playback_buffer_payload_invalid`、`playback_clock_invalid`、`playback_plan_invalid`、`playback_plan_no_progress` |
| `audio_worker` | `media` | `media_access_denied`、`media_audio_layout_unsupported`、`media_audio_pts_discontinuity`、`media_audio_sample_mapping_invalid`、`media_audio_sample_rate_mismatch`、`media_audio_sample_unavailable`、`media_audio_timing_unavailable`、`media_binding_id_mismatch`、`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_missing`、`media_decode_failed`、`media_dependency_missing`、`media_file_missing`、`media_not_file`、`media_open_failed`、`media_resample_failed`、`media_resample_output_short`、`media_resample_phase_unrepresentable`、`media_seek_failed` |
| `video_worker` | `media` | `media_access_denied`、`media_binding_id_mismatch`、`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_missing`、`media_decode_failed`、`media_dependency_missing`、`media_file_missing`、`media_frame_unavailable`、`media_image_conversion_failed`、`media_not_file`、`media_open_failed`、`media_seek_failed`、`media_target_not_addressable`、`media_time_out_of_range`、`media_timing_unavailable`、`unsupported_media_target` |
| `port` | `audio_device` | `audio_output_device_missing`、`audio_output_fatal`、`audio_output_format_unsupported`、`audio_output_io_failed`、`audio_output_open_failed` |
| `port` | `media` | `media_target_not_addressable`、`unsupported_media_target` |
| `port` | `playback` | `playback_buffer_discontinuity`、`playback_buffer_payload_invalid`、`playback_clock_invalid`、`playback_device_epoch_mismatch` |

`audio_worker` 的 media 集合必须覆盖当前 `media.playback_audio`、PyAV dependency、binding、sample mapping、resampling、seek、open/path failure；`video_worker` 的集合必须覆盖当前 `real_media.py` decode path。`port` 覆盖四个 port Protocol 的同步边界；未识别的 `PlaybackPortFailure.kind/code` 必须 fail closed，不能沿用任意 `code` 或当前 `invalid_media_uri` fallback。未知未来 code、异常 message、provider/OS 文本和内部 details 均不属于本闭集。

### 23.3 caught exception 闭集与准入

若 owner 在 typed normalization 之外捕获未知 exception，只能使用下表 code；没有第五个 generic code，也不能用异常类名、`str(error)` 或 `error.code` 替代 stable code：

| phase | caught code | active lifecycle | terminal-late lifecycle |
| --- | --- | --- | --- |
| `coordinator` | `preview_playback_coordinator_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |
| `audio_worker` | `preview_playback_audio_worker_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |
| `video_worker` | `preview_playback_video_worker_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |
| `port` | `preview_playback_port_exception` | `failed` | `terminal`，仅 Debug，`late_discarded=true` |

当前 audio/video generic decode catch 已能归一为 typed `media_decode_failed`；它不能同时发出 caught row。`AudioDecodeCancelled`、用户 cancel、port close 和正常 worker finish 都不是 caught failure。`PlaybackPortFailure` 只有在 §23.2 的 exact pair 内才是 typed；未知 pair 进入 `preview_playback_port_exception`，但不得保留未知 raw code。

有效 active typed/caught input 必须满足：

1. `tab/session/runtime/runtime_generation`、`project/project_revision`、`source_context/source_context_revision`、`request/request_revision` 来自同一 immutable Preview runtime origin；这些 alias 不得从 current tab、Widget、panel、Project path 或异常文本补齐。
2. `generation` 等于 coordinator 当前 generation。seek、refresh、retry、edit/refresh 和 close 建立新 generation；worker、port、controller 和 observer 都不能推进 generation。
3. `device_epoch` 等于 coordinator 当前 epoch。audio reset、seek/edit 设备重建、underrun/discontinuity recovery 和 close 的 epoch 变化只由 coordinator 拥有。video worker 的输入 `0` 只允许作为 owner 已知 sentinel，进入 Diagnostics 前必须归一化到当前 coordinator epoch。
4. `request_identity` 必须是 owner-issued safe alias。audio 必须匹配 exact `(generation, device_epoch, request_id)`；video 必须匹配 exact generation、timeline sample/clip request；port failure 必须绑定当前 coordinator operation。alias 不能包含 raw path、PCM/frame bytes、provider/OS 文本或 exception message。
5. runtime 未 `closing`/`closed`，当前 request 仍 active，state 不在 `ended`、`error`、`closed` terminal 集合内；`PlaybackError` 的 kind/code/phase 和 caught row 必须与本节闭集相符。

任一 generation、epoch、request、tab/session/runtime origin 或 phase 不匹配时，coordinator 只能返回当前 state，不得调用 observer 或 UI callback。`PlaybackError.device_epoch=0` 不是 canonical identity；`PlaybackPortFailure` 没有自己的 generation/epoch，必须由当前 owner 在同步边界补入并再次校验。

### 23.4 state、Retry 与 terminal-late 不变量

普通成功 frame、PCM、audio-device observation、worker finished、Pause/Stop、用户 cancel、policy disabled、admission failure、stale result、closed result 和正常 late result均不创建 `preview_playback_failure`。`PlaybackWorkerFinished` 不能因为带有 generation/device epoch 就写成 Diagnostics event；它只参与既有 worker lifecycle cleanup。

当前 exact typed failure 或 active caught exception才能让 coordinator 进入 `PlaybackStatus.ERROR`/`VisualStatus.ERROR`，清除当前 frame/request、取消当前 worker、使当前 device epoch失效并保留稳定位置；不得修改 Project/history/dirty。Retry 只有在当前 `ERROR` 且用户明确触发时可用，且必须先建立新 generation/new request；非 ERROR 的 Retry 是 no-op，不记录 observation。

已进入 `ended`、`error` 或 `closed` 后才捕获的 exception 只允许 Debug `lifecycle=terminal`、`late_discarded=true`。它不进入 File/View/Details/Copy，不复活 state、frame、error、callback、Retry、request、generation 或 device epoch。已终态后到达 typed `PlaybackError`/recognized port failure 直接丢弃，也不得被改写为 caught exception。stale、closed 或取消后但尚未 terminal 的 late exception是正常 late，全部丢弃。

### 23.5 UI、observer 与 G2D 实施边界

Preview UI 只从本节完整 typed code map取stable label；不得显示或读取 `PlaybackError.message`、`PlaybackError.details`、`PlaybackPortFailure.message`、exception object、raw `AVPreviewState.diagnostics`、provider/OS text或未过滤 Media stack。正常 media target/path继续是Preview功能界面的用户事实，不属于Diagnostics profile。

File/View/Details/Copy只允许 `source/category/code/phase/lifecycle`、run 和受限 alias correlation；Debug才允许同一redactor过滤后的 kind、完整 owner correlation、generation/device epoch/request alias、exception type/chain/frame和安全技术metadata。任何 raw message、`repr`、`args`、`notes`、locals、source line、secret/token/credential、Project JSON、媒体内容和未过滤 provider/OS 原文都禁止。唯一 observer/runtime/writer/redactor以及既有 Workspace/Preview composition保持不变。

corrected `001G2D` 的实现文件表、直接测试 owner、Entry playback grammar和停止线以 [Local Diagnostics Runtime v0.1](LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) §36 与 [Desktop Application Entry & Welcome v0.1](DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) §14.25 为准。只允许 8 份源码、7 份测试；不得接入旧 Preview adapter、Export、Theme、Project mutation、`src/movix/ui/qt/application.py`、新文件、公共 API、第二 observer、fallback 或 FDL-07。

本节登记的是设计 Contract，不运行 pytest、py_compile、GUI、`movix` 或 `movix --debug`，不表示 playback 已实施。G2C 已接受的 admission grammar、batch/subscription correlation 和 READY gate继续有效；playback grammar必须独立且拒绝 admission字段，不能通过扩大现有 parser 偷渡未来 category。

## 24. Accepted后继：独立节目音频Preview消费

### 24.1 Product锚点与唯一owner链

本节直接追踪[Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)的`PM-REQ-059`–`PM-REQ-072`节目音频子集，并消费[Program Semantic Evaluation §26](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)的Accepted结果。唯一owner链固定为：

```text
exact ProgramEvaluationSuccess
    -> Preview realtime shared preflight
    -> ProgramPreflightReady
    -> per-tab _WorkspacePreviewRuntime / AVPreviewCoordinator
    -> movix.media.audio_mix shared mixer（0/1/多贡献，同一算法）
    -> exact Audio Stream decoder（每项exact Audio Stream）
```

Preview adapter、coordinator、Qt controller和panel不得重新遍历Timeline、按Clip内部Element自行选择audio或建立第二份contribution order。Detach前后只要canonical Program contributions等价，就必须产生相同Preview声音；已删除的`AVClipLink`不得作为兼容输入或恢复第二节目路线。

### 24.2 contribution与transport矩阵

| Program scope | realtime preflight | READY后的Preview行为 |
| --- | --- | --- |
| 零audio contributions | 不要求decode/mixer；保留规范静音能力 | 不创建audio decode request；video/gap/empty按Program投影，绝不保留旧PCM |
| 任一时刻最多一项 | exact Audio Stream及realtime能力均ready才READY | 每项贡献用source-independent request解码；audio-only合法，画面使用Program Canvas背景且不得保留旧frame |
| 任一时刻两项及以上，mixer supported | 共同`AUDIO_CONTRIBUTION_MIX` evidence为SUPPORTED才可READY | 一次request携带完整有序contribution tuple，由共享`movix.media` mixer求和；不得由Preview改变集合或顺序 |
| 任一时刻两项及以上，mixer unsupported/unknown | 现有`CAPABILITY_UNSUPPORTED`或`CAPABILITY_UNKNOWN`，最终BLOCKED | 不创建coordinator、decoder、device或worker；不选择第一项、不静默丢声、不进入visual-only |

audio-only与video+audio使用同一transport timeline、generation、epoch、buffer ownership与EOS；差别只在`video is None`。零贡献与audio-only不同：前者是规范静音，后者是有Audio Program content且必须成功解码或明确失败。

### 24.3 master clock与source-independent request

每次run从当前位置到scope EOS检查未来是否存在任一Program audio contribution，不再检查future linked audio：

1. 只要未来存在至少一项贡献，且realtime final preflight READY，整次run使用`AUDIO_DEVICE` master；gap或零贡献segment不在中途切换clock。
2. 整段剩余scope均为零贡献才使用`MONOTONIC`。
3. contribution存在但binding、timing、sample rate、revision、decoder、device或mixer不ready时明确BLOCKED/ERROR，不回退silent monotonic。
4. coordinator的audio request只携带generation/epoch/request correlation、Program exact Audio contribution与Media/preflight批准的Audio binding、首PTS、sample rate和output spec；不得携带link、linked video binding或linked video offset。一个request可携带1..N项有序contribution，由共享`movix.media` mixer在worker线程求和。

### 24.4 Diagnostics与生命周期

- Program/shared preflight在READY前因媒体事实或`AUDIO_CONTRIBUTION_MIX`阻塞，继续走现有Preview admission/preflight observation及其严格Entry grammar；它不是`preview_playback_failure`，且不得启动playback stack。
- READY后exact Audio Stream的typed decode/resample/PTS/设备/port失败，优先复用现有`preview_playback_failure` handoff、`PlaybackError` closed set和Retry状态机。worker/port仍不得直接写日志。
- `media_presentation_offset_mismatch`的media producer、Preview/Export mapping和测试oracle已随source-independent decoder原子cutover删除，不替换为新code；application entry与Local Diagnostics的既有非目标allowlist保持不变。
- 共享mixer执行中的typed decode/resample/PTS/mix失败同样优先复用现有`preview_playback_failure` handoff、`PlaybackError` closed set和Retry状态机；任一贡献失败使整个chunk失败，不填零。worker/port仍不得直接写日志。
- 用户取消、stale、closed、terminal-late和正常worker finish继续不是failure；generation/epoch/request不匹配的结果只丢弃，不复活声音或状态。
- 唯一observer、`LocalDiagnosticsRuntime`、writer、redactor、四profile、safe alias、隐私禁止项及严格Entry grammar全部冻结并复用。本节不修改`LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md`、application entry或Diagnostics源码。

### 24.5 降级、实施与完成线

现有明确用户选择的visual-only政策只处理其既定audio device场景；它不得覆盖mixer capability缺失、decode失败或Program贡献存在的默认行为。任何Preview降级都保持Program audio和requirements不变并显示既有typed notice，不能把无声输出冒充节目成功。

Program DTO、Export consumer、source-independent decoder与共享`movix.media` mixer已完成接线，已删除`resolve_preview_audio_at()`的linked-only owner行为、`has_future_linked_preview_audio()`决策、link字段request及旧silence oracle；当前函数只消费Program audio contributions，多贡献由一个audio request携带完整有序tuple。本批代码路径已实现；`PM-REQ-059`–`PM-REQ-072`的完整Product与GUI/物理声音验收仍未完成。

## 25. Accepted目标：Realtime Program Preview pipeline

### 25.1 目标与当前事实

本节落实Performance `PPC-REQ-145`–`PPC-REQ-151`与[ADR-0009](../adr/0009-local-rust-engine-and-ai-relay-boundary.md)。目标是让Preview在声明的设备、fixture、质量和竞争条件内稳定播放，并为Transition/Effects与移动平台保留同一Program语义；不承诺任意硬件、任意codec、任意层数和任意效果都满质量实时。

当前Python/Qt/PyAV仍是唯一生产实现。当前视频路径已由持久解码会话原子替换：`movix.ui.qt.real_media.PyAVVideoDecoderAdapter`由唯一worker线程持有`movix.media.PreviewVideoSession`，同一source/stream连续请求顺序解码，只在generation discontinuity、向后或超出有界顺序窗口、source/binding变化与明确失效时执行seek/flush；迟到的逐请求`av.open -> seek -> decode -> QImage -> close`实现在同一批删除，不存在旧路线fallback。Qt controller仍以5ms pump投影state。Panel同一accepted frame重复`QImage -> QPixmap -> SmoothTransformation`的呈现浪费已通过两级pixmap缓存消除，并在resize/DPI/new frame/非frame状态时精确失效；这不表示有界lookahead、Rust或任一未来backend已经完成。

### 25.2 唯一owner链

```text
canonical ProgramEvaluationSuccess
            |
            v
Program video demand planner
exact current demand + bounded lookahead from Program only
            |
            v
AVPreviewCoordinator
transport / audio master / generation / deadline / drop / EOS
            |
            v
persistent source decode sessions
sequential decode / discontinuity seek / bounded queue
            |
            v
Preview compositor and platform presenter
freshness acceptance / compose / upload new frame / display
```

- `movix.program`继续唯一拥有节目贡献、source映射、层序和segment边界；Preview/Media/Qt不得遍历Timeline重建这些规则。
- `movix.app`拥有bounded demand、transport、audio master、generation/epoch、deadline、drop/rebuffer和EOS。lookahead只经canonical Program projection产生。
- `movix.media`拥有平台无关的source/session请求与结果纯值，以及当前backend内的持久解码会话；decoder只认识物理source time，不认识Clip层序、Transition或Effect语义。
- compositor执行Program/render plan决定的0..N视觉贡献、Transform/Opacity、Transition进度和effect参数。Preview与Export必须消费同一语义，不能各自解释。
- `movix.ui.qt`只拥有worker/thread affinity、Qt surface、像素上传/缩放与窗口生命周期；scheduler wakeup不等于repaint。

当前Python owner向ADR-0009的Rust本地引擎迁移时，上述逻辑owner保持不变。Rust、Python、Qt、platform decoder或GPU object均不能成为第二Program owner或进入Project/history。

### 25.3 调度与生命周期

- 正常播放保持每个active source/stream的container和codec session打开，按PTS顺序解码；只有generation不连续、向后或远距离seek、source revision变化及明确session失效才执行seek/flush。
- 每个session串行访问自身decoder；多个active source可以并行。decoded frame queue同时受frame/byte或等价资源上限约束。
- 靠近hard cut或Transition窗口时，app从canonical Program预热下一贡献；decoder不得自行猜测相邻Clip。
- seek建立新generation并清除旧需求；scrub为latest-wins，不补播中间目标；release后重建连续播放窗口。
- pause停止无界预取并保留最近稳定frame；同一accepted frame只在新frame、有效resize/DPI或明确质量变化时重新转换/上传/缩放。
- audio device继续作为有声run的master。late video可以drop，不能拖慢、变速或回拨audio。超过hard边界时进入既有明确rebuffer状态，不显示错误或stale画面。
- edit、relink、stream重选、tab switch/close、runtime generation或source revision变化使对应需求/session/cache失效；迟到结果零副作用。
- gap、EOS、audio-only和错误由Program/coordinator决定；decoder、compositor与panel不得用最后frame、黑帧或silence猜测。

所有preview工作不修改Project/history/dirty/revision。close必须有界撤销接受权、协作停止worker/session并拒绝late result；不能依赖线程强杀或应用退出回收。

### 25.4 Transition、Effects与诚实降级

未来Program render plan在一个节目时刻表达0..N项有序视觉贡献、每项exact source sample time、Transform/Opacity、Transition progress、effect参数和有界邻域需求。Temporal effect只能声明有界pre/post window；不得直接读取任意Timeline或建立无界cache。

Preview分辨率、proxy选择和复杂区间预渲染是容量策略，不是节目语义。资源不足时可以显式降低Preview质量、建议proxy、使用fresh预渲染区间、drop过期视频或进入buffering；不得静默移除Effect/Transition、改变时间、选择不同贡献或降低Export正确性。

cache identity至少关联Program/source revision、时间范围、质量、颜色与effect输入。stale cache不得继续显示；proxy和预渲染也不得进入Project truth。

### 25.5 实施顺序与完成证据

1. **Presentation hot path（已实现）**：同一accepted frame不重复`QImage -> QPixmap -> scale`，状态样式只在实际变化时repolish；resize/DPI从缓存源图重建物理像素投影，不改变5ms scheduler、state或公开API。
2. **Observation（进行中）**：Windows-only `tools/perf/preview_decode_baseline/`已用可生成的固定1080p Long-GOP fixture分项记录当前source open/seek/decode、QImage conversion/transform/close与总耗时。它不是Product验收，尚未覆盖正式Workspace queue、drop、hard rebuffer、audio underrun、Qt/GPU present interval、声音与物理frame pacing；后续观察继续留在`tools/perf/`或正式performance artifact，不进入默认pytest。
3. **Persistent decode cutover（已实现）**：以真实生产consumer原子替换逐帧open/seek/close路线；顺序播放不随帧增加open/seek，seek/scrub/latest-wins、stale、cancel、close与typed error逐值保持。未保留运行时fallback或第二decoder产品路线。
4. **Bounded lookahead**：增加play-start prefill、cut/Transition预热与小型有界queue；audio master和Program owner不变。
5. **Compositor/GPU/硬解**：只有测量证明CPU conversion/upload/composition是主要瓶颈后才选择平台backend。ADR-0001的桌面backend替换必须单独满足其replacement条件与FFmpeg/provider/分发/许可证门。
6. **Capacity layers**：按Product独立交付proxy和复杂区间预渲染，不用它们掩盖基础pipeline错误。

自动证据至少覆盖Long-GOP、VFR、B-frame、非零首PTS、旋转、多Stream strict binding、hard cut、gap、EOS、audio-only、rapid play/pause/seek/edit/retry/tab switch/close、bounded queue及stale generation。正式Windows物理console还须验证声音、frame pacing、seek/scrub、切点、resize、DPI、RHI/backend/device与持续资源表现；SSH/offscreen不替代该证据。

### 25.6 Persistent source decode session（§25.5 step 3已实现）

公共入口：`movix.media.PreviewVideoSource`、`PreviewVideoSession`、`DecodedVideoFrame`、`PreviewVideoDecodeCancelled`、`open_preview_video_session()`；Qt消费边界仍为`movix.ui.qt.real_media.PyAVVideoDecoderAdapter`与`QtAVPreviewFrame`。

- **source identity**：session只绑定一个`PreviewVideoSource`（物理路径 + 已保存`ContainerStreamBinding`）。binding必须是`VIDEO`；打开时严格按`container_stream_index`选择，并核对kind与`format_stream_id`，缺失/错kind/错id为`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_id_mismatch`，绝不回退到第一个视频流。`PreviewRequest.source_revision`是非持久化的source mapping revision（当前来自owner Program/Project revision）；物理路径、binding或`source_revision`任一变化都必须关闭并重建物理session，即使路径与binding未变。
- **精确取帧**：source-local time `t` 选中的帧与既有实现逐值一致——最大的`PTS <= t`，当`t`精确等于某帧PTS时选该帧；`t`早于首帧时选首个`PTS >= t`的帧；decode结束仍无满足帧时选最后一个`PTS <= t`的帧。物理PTS与`stream.time_base`/`start_time`是唯一时间来源，不使用average fps或float。VFR、B-frame、非零首PTS与rotation metadata都不改变该规则；`DecodedVideoFrame`只返回RGB24 payload与尺寸，display transform由Qt边界应用。
- **有界顺序窗口**：session只保留最近选中帧与至多一帧lookahead，不保留历史帧。`t`小于当前cursor或超出`forward_window`（默认1秒）时执行一次显式`seek(backward=True)`并flush；窗口内的前向目标继续顺序解码。重复目标仅在同一generation内复用同一已选结果。**generation discontinuity（seek/refresh/retry）必须使cursor、lookahead与重复目标缓存失效，下一次请求执行显式seek/flush**，不得继续旧顺序状态。session报告`seek_count`与`decoded_frame_count`供PPC-REQ-151分项观察。
- **取消与失效**：`decode_at()`接受协作`cancelled`谓词，在scan循环顶部、每次阻塞raw decode返回后、以及RGB转换/选择之前都会再次检查；命中抛`PreviewVideoDecodeCancelled`（不是媒体失败），session保持可用。若取消发生在raw frame已被消费之后，该帧会被保留为lookahead，使decoder的前进不被丢失；同generation恢复时返回的PTS仍与取消前目标一致，不会回退到更旧的cursor帧。`close()`幂等，关闭后`decode_at()`以`media_session_closed`拒绝。Qt worker的`cancel(generation)`使旧generation的在途decode协作终止并撤销接受权。
- **Qt latest-wins与接受权**：worker线程串行拥有session。adapter为每个`request()`分配独立于generation的单调request serial；提交B后，在途A的取消谓词立即为真（即使A/B generation相同），A不会让B等待其完整扫描。**内部frame、error与finished delivery全部携带同一request serial，并只接受`serial == adapter.latest_serial`且仍有live request的投递**：A→B→A时，值相同但serial更旧的frame/error/finished均被拒绝，旧error不能让当前请求进入ERROR。`error_ready`保持既有`PlaybackError(kind=MEDIA, code=...)`闭集并清理/失效对应session；不返回错误帧冒充成功。worker不把Qt对象写入Core/Project，Project/history/dirty/revision不被Preview修改。
- **close**：`close()`先撤销接受权、断开signals，再`request_close()`并做有界join。超时后线程以“先登记保留集合、再连接`finished`、最后复查`isFinished()`”的顺序detach：任何交错都不会永久保留线程，也不会漏掉最终`session.close()`；不强杀线程。
- **非目标**：本批不建立有界lookahead/prefill、cut预热、compositor、GPU/硬解、proxy或Rust路线，也不把audio decoder改为持久session（§25.5 step 4/5、Capacity layers仍待交付）。Source Monitor的独立单帧`movix.ui.qt._workspace_source._decode_source_frame`属于另一产品surface与另一owner（其自身语义与`SourceVideoDecodeRequest`契约不同），不在本批Program Preview cutover范围内，也不作为本Preview路线保留的fallback。
