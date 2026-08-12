# Movix App A/V Preview Coordination v0.1 契约

## 1. 文档状态与范围

- 状态：v0.10.2 A/V transport契约已实现；当前累计NPE-CUT工作树已把该transport接入真实多标签Workspace产品路径，但完整Preview / Monitoring Product仍未完成。v0.4-only Media Admission reset已经**Accepted**，001C3已完成正式Qt Preview/Export的唯一owner batch-only consumer接线并删除Qt旧调用方；001D4正式`movix`入口人工复验已通过，v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；完整Product场景仍未完成。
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
- v0.10.2批当时未修改`movix.core`、Project JSON v0.2或Simple Plan JSON v0.1；当前Project schema与writer是[Project JSON v0.4](../formats/PROJECT_JSON_V0_4.md)的`movix.project.v0.4`，001A/001C2已删除v0.1–v0.3 runtime reader/migration，不保留第二读取路线。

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

- `AudioDecodeRequest` 携带 generation、device epoch、单调 `request_id`、精确 Timeline/source range、link/stream/binding/offset 和 `AudioOutputSpec`。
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

- open 后 `position=0`，非空 Timeline 为 PAUSED，并立即请求首个视频 frame 或发布 GAP；不打开音频设备。
- 空 Timeline 或 position >= duration 为 `ENDED + OUTSIDE`。
- PAUSED play 设置 `requested_playing=True`。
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
- Preview不提供Accept Current Media动作。当前产品不提供轻量Media Panel或独立Recheck；正式Import、Replace、Relink和完整Media Panel由后续独立Media产品阶段按各自Accepted Product与Contract实现。

001C3已满足本节的Qt consumer边界：Preview与Export只消费Workspace唯一owner的final batch DTO，Qt旧Accept/legacy/opaque及单work调用方已删除；公共planning由`movix.app.media_observation_planning`拥有并从`movix.app`根入口提供。001D1已完成fixture/example/smoke重建，001D2完整pytest自动门已通过，001D4正式`movix`入口人工复验已通过；v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`。正式Import、Replace、Relink由后续独立Media产品阶段完成，本状态不构成完整Preview Product场景完成。
