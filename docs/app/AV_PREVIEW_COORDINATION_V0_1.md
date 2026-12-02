# Movix App A/V Preview Coordination v0.1 契约

> 2026-10-18 当前音频增量：音频 decode contribution 携带冻结 `track_id`、exact `level_db`、`channels`；`PCMBlock.meter_peaks` 与精确输出帧区间同行，`AVPreviewState.audio_meter_peaks` 只按当前 device 消费位置投影。generation/epoch/stale 门与有界缓存不得绕过。详见 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md)。

## 1. 文档状态与范围

- 状态：v0.10.2 A/V transport契约已实现；当前累计NPE-CUT工作树已把该transport接入真实多标签Workspace产品路径，但完整Preview / Monitoring Product仍未完成。v0.4-only Media Admission reset已经**Accepted**，001C3已完成正式Qt Preview/Export的唯一owner batch-only consumer接线并删除Qt旧调用方；001D4正式`movix`入口人工复验属于历史v0.4-only Media cutover范围，已通过；本次Strict Relink正式GUI仍为`DEFERRED`，不能由该历史证据替代。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；完整Product场景仍未完成。**2026-08-20的`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`及本任务已完成§24定义的Program/Preview/source-independent Audio consumer cutover。** 旧linked-only resolver、link字段和“unlinked即静音”只保留为历史证据；共享多贡献mixer的DSP执行已由Rust `movix._native.NativeAudioMixer`拥有并接入Preview/Export（`movix.media`保留纯值DTO与编排入口）；正式独立音频产品验收与物理声音GUI smoke仍未完成。
- 当前实施状态：每个READY标签拥有稳定且独立的私有`_WorkspacePreviewRuntime`。它先取得exact `ProgramEvaluationSuccess`并执行realtime shared preflight；只有最终`ProgramPreflightReady`才创建`AVPreviewCoordinator`及decoder/controller。fresh完整unverified与match可以在final READY后按policy通过；changed、missing/offline、unsupported、incomplete或capability问题保持typed blocked，终止态及无closed result的worker failure不进入preflight。`WorkspaceWindow`、`WorkspaceCommandRouter`、`QtAVPreviewController`和`ReferencePreviewPanel`只负责生命周期接线、exact-origin委托、调度或投影，不拥有第二份transport state。
- 公共导入路径：`movix.app`。
- 前置契约：`docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md`。
- 阶段来源：`MOVIX_V2_V0_10_PLAN.md` 第 6–8、11–12、17 节。
- 直接Product来源：[Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)，重点追踪`PM-REQ-005`–`PM-REQ-006`、`PM-REQ-011`–`PM-REQ-022`、`PM-REQ-059`–`PM-REQ-098`及对应场景；本文只将已有代码和测试证明的子集标为当前实现。
- 当前真实来源：本文与`src/movix/app/av_preview.py`、`src/movix/app/preview.py`、`src/movix/ui/qt/_workspace_preview.py`、`src/movix/ui/qt/product_shell.py`及对应app/Qt测试共同固定当前行为；[Workspace Lifecycle / Command Delegation](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Workspace Composition Architecture](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)与[ADR-0003](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)固定Workspace交接边界。

本文定义平台无关的 A/V transport 状态、master clock observation、buffer/sync 调度、纯端口、fake 实现、错误和生命周期。v0.10.3 的 `PyAVAudioDecoderAdapter` 与 `QtAudioDeviceAdapter` 已实现这些端口；其中 PyAV decode/resample 随后已迁出（当前 decode/resample/mix 执行 owner 为 Rust `NativeAudioMixer`，见 §27.5），QAudioSink、输出格式协商及设备调优仍是 adapter 实现细节，不改变本文公开状态机契约。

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
- v0.10.2批当时未修改`movix.core`、Project JSON v0.2或Simple Plan JSON v0.1；当前Project schema与唯一reader/writer是[Project JSON v0.6](../formats/PROJECT_JSON_V0_6.md)的`movix.project.v0.6`，v0.5及更早 runtime reader/migration均已删除，不保留第二读取路线。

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
session-only preview_quality 与解析后的 preview_raster_scale
```

- `position` 可以不对齐 edit rate；它来自精确 seek 结果、monotonic delta 或 device duration observation。
- `video_time` 始终 floor 到当前 Timeline edit frame，供视频解析和旧 UI 投影。
- state 不包含 decoder、device、clock、thread、PCM payload queue 或 Project 实体引用。
- 所有 DTO 均为不可变 dataclass；状态只存在于 runtime。

### 4.3 请求、buffer 与 observation

- `AudioDecodeRequest` 携带 generation、device epoch、单调 `request_id`、精确 Timeline range、`AudioOutputSpec` 与1..N项有序 `AudioDecodeContribution`（每项含clip/asset/stream/media target、exact AUDIO binding、source range、物理首PTS与sample rate）。
- `PCMBlock` 携带 generation、epoch、绝对 output index 半开区间和 bytes；index 用于 ownership、连续性和 payload 校验，不表示已播放 frame count。
- `PCMBuffered` 携带同一 request ID；一个结果完整覆盖该 bounded request 的精确 Timeline/output 区间。取消后晚到的同 generation/epoch result 也会被过滤。
- `AVPreviewFrame` 携带 generation、Clip ID、精确 Timeline presentation time、纯 label 和该帧合成时的 `raster_scale`。`raster_scale` 只让“另一档位的结果”不被当作当前档位的答案：它不改变帧的 Program 时刻，也不进入 Project。`exact` 说明这一合成帧的每个视频层是否就是本 demand 的精确 sample（§31）：临时 scrub 画面为 `False`，其 Program 时刻仍是该 demand 的时刻，来源 PTS 保持真实。
- 计数：`dropped_video_frames` 是硬预算外被拒绝的迟到画面；`late_video_frames` 是硬预算内、落后于 soft 容差但被显示并用于追赶的画面；`skipped_video_demands` 是被更新 demand 取代、从未产出画面的请求（latest-wins 抽帧）。三者互不冒充。
- `AudioDeviceObservation` 只携带 `device_epoch`、`processed_duration: Time`、`AudioDeviceRunState` 和显式 discontinuity 标记。

### 4.4 会话级预览质量（2026-11-06 交付）

- **owner 与作用域**：每标签 `AVPreviewCoordinator` 拥有本次会话的 `PreviewQualityChoice`（`自动 / 完整 / 1/2 / 1/4`，默认 `自动`）、监视器物理像素、自动策略实例与解析后的精确 `raster_scale: Fraction`。这是每标签 session-only 状态：不持久化、不进入 Project/history/dirty/revision/recovery、不改变工程画布或 Export；标签刷新重建 coordinator 时由 `_WorkspacePreviewRuntime`（同一 session owner 链）把记住的选择与监视器尺寸重新应用。
- **唯一入口**：`set_preview_quality(choice)` 与 `set_monitor_display_pixels(width, height)`。两者都只在解析出的档位真正变化时重新发出 demand，因此重复调用不会产生额外解码。
- **监视器几何反馈**：Program Monitor 在窗口尺寸、DPR 与 monitor zoom 变化时按 `canvas rect × DPR` 重新上报物理像素（同值去重；重入被推迟为至多一次补测），因此缩放/放大监视器会改变自动上限，而不会无限重发。
- **既有调度 owner 与暂停交互**：`quality_settle_pending` 表示“暂停且尚未回到上限”，`quality_pump_pending` 表示“自动策略还需要一次唤醒”——后者同时覆盖暂停交互窗口（最近一次 seek/play/pause 之后 `settle` 之内）。初始档位等于上限时没有待补交画面，暂停连续 seek/拖动仍必须经同一个 pump 定时器评估；交互结束后窗口到期即回上限并停表，手动档位从不要求唤醒。两者都不新增第二个调度器。
- **策略在既有调度 owner**：自动策略（`movix.app.preview_quality.AutoPreviewQualityController`）由 `pump()` 在同一条精确时钟上驱动：交互期按正式请求处理耗时、监视器显示耗时与积压证据降档，暂停/交互稳定后恢复到监视器上限；阈值、冷却与稳定窗口见 [Effects Contract §7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。纯策略与 Qt 控件分离，Qt 只投影选择器与当前档位反馈。
- **升档需要真实余量**：升档资格是“当前档位的整个样本窗口都落在 `预算 × headroom` 以内”（默认 `1/2`），而不是“没有超预算”；超 headroom 但未超预算的样本落入保持带（滞回），因此不会在完整与较低档之间逐帧往返。上限升高（窗口/监视器变大）只抬高允许的最高档位，不改变升档资格；上限降低立即生效。
- **显示端耗时反馈**：Program Monitor 在渲染一幅已接受帧的那次调用内测量“源图 → `QPixmap` → 平滑缩放到画布物理像素”的自身耗时，并以 `PreviewDisplayCost(generation, clip_id, presentation_time, raster_scale, canvas_pixels, cost)` 经既有面板信号交给 `AVPreviewCoordinator.observe_preview_display_cost`；`frame_key` 逐值相等才允许完成同一次交付（详见 [§34.2](#342-显示端成本进入同一样本)），协调器只额外校验当前几何，其余一律丢弃。该值只追加到那帧的同一有界样本上，不发布新状态、不新建定时器、不进入 Project/history/dirty/revision。
- **身份与接受**：`raster_scale` 属于 demand 身份（[Effects §7.1](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)），`AVPreviewFrame.raster_scale` 参与 pending 需求匹配与同刻画面优先级：另一档位的帧不清除在途需求、不覆盖同刻已接受的清晰帧；它仍可作为同刻画面保留显示以避免黑屏。面板只接受与协调器已接受帧**完整身份**一致的交付；同刻同贡献的旧档位像素只用于继续显示，不再作为新交付接管画面。
- **无视频层画布帧**：字幕/图文 gap 的 demand 没有视频层，也就没有解码交付。派生画布帧按当前 demand 与已接受帧的完整身份补交：档位变化后必须为新档位重新合成，而不是等待一次不会发生的解码；合成保持同步、沿用既有 generation/stale 接受权与保留显示，不闪黑、不递归、不重复绘制，迟到低档画布帧同样不得覆盖已接受的清晰画面。
- **不改变 A/V 语义**：档位既不改变精确选帧/PTS/Program 时间，也不改变音频请求、master clock、buffer/同步阈值或错误路径；`close`/切标签按既有路径释放 session、lease、帧缓冲与线程。

## 5. 端口与 fake

公开纯端口：

```text
PlaybackClockPort.now -> Time
AudioDevicePort.reset/write/start/suspend/resume/stop/observation/close
AudioDecoderPort.request/cancel/close
VideoDecoderPort.request/prefetch/cancel/close
```

端口同步失败使用 `PlaybackPortFailure`，coordinator 立即映射为当前 generation/epoch 的 `PlaybackError`。

`VideoDecoderPort.request` 返回值仍为 `None`，但已完成的精确缓存命中允许经既有结果信号在调用内交付。coordinator 必须先登记 pending request，再调用端口；同步接受完成后不得恢复 phantom pending。native 在同一锁内先建立新 serial 的权威身份，再逐值提升完整匹配帧；bridge 按 frame → finished 顺序交付，worker 只接续游标与资源回收，不重复投递这次完成。缓存未命中仍异步解码并如实呈现 `LOADING`；不得延长已结束上层的旧合成画面或隐藏真实加载。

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
- 每次 refill 的每个音频窗口只解封装该 contribution 绑定的 Audio Stream（其余流 `AVDISCARD_ALL`，见[音频契约 §17](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md#17-音频解码会话的-demux-流选择2026-11-08-修复)）；因此 high/low watermark 只需覆盖真实音频补给，不再为无关解封装留余量。2026-11-08 修复后水位默认值未调整（真实素材证据见[响应性计划](PREVIEW_RESPONSIVENESS_PLAN.md#带音轨中后段-seek-的音频读取放大2026-11-08-修复)）。
- PCM 不再经过 GUI 事件循环：解码 worker 在自己的线程把已验证块追加到有界
  `movix.app.audio_supply.PcmSupply`，其专用 writer 线程再把字节写入 `QAudioSink` 的 wait-free ring
  （见 §29）；UI 只做计划、meter 与状态投影。
- pause 不继续无界预取；seek/edit/refresh/close reset queue。

这些默认只属于 v0.10 工程调优，不进入 Project/JSON、语言向量或永久公共格式。`AVPlaybackTuning` 是 runtime session 配置；v0.10.3 可以凭真实设备证据调整默认并同步 ADR/测试。

## 9. Video sync

当前工程默认：

```text
soft = max(one edit frame, 40 ms)
hard = max(three edit frames, 100 ms)
video progress window = 250 ms
video stall recovery = 1 s
```

- future frame 在其 presentation time 前只进入 bounded future queue，不提前显示。
- 一个尚未显示的 frame 被选中时，`lag = position - frame.presentation_time`（§31）：`lag ≤ soft` 正常显示；`soft < lag ≤ hard` 仍显示并计入 `late_video_frames`——它是落后但仍在硬预算内、保留真实节目时间的追赶画面，不得被标作当前精确帧，也不得因此重建音频时钟或冻结位置；`lag > hard` 才丢弃并计入 `dropped_video_frames`。音频不等待或变速。连续播放可在 generation、timeline、canvas 与完整有序层栈身份不变时合并在途请求：当前 Program demand 与在途 demand 的时间差不超过 hard 时，不因跨过一个或多个 source frame 反复取消同一合成任务。该合并请求完成时，实际 lag 不超过 hard 可接受；超过 hard 仍丢弃。seek、层栈变化和 generation 失效不适用此规则。scrub 的精确目标会在建立权威请求时先进入同一 generation 的有界预热队列；预热完成后只通过完整 demand 匹配原子晋升，预热失败或被取消仍按普通权威请求显示真实 LOADING。已在显示的稳定 frame 不因后续 demand 在途而在每次 pump 中被重新判定为 late：它是最近稳定画面（`PM-REQ-064`），继续保留到有更新的 frame 到达或 hard 条件成立，其累积 lag 仍用于 hard 判定。
- cut/gap 重新解析当前 visual；gap 清 frame，不能保留上一 Clip。
- Qt 呈现边界只接受已接受且与 `state.frame` 逐值对应的帧：其 request 等于当前 demand，或与当前 demand 属于同一完整合成帧身份（generation、canvas、有序层序列及各层 identity/精确 sample/display transform/`ClipTransform`/opacity/blend/source pixel aspect 全等）。同贡献下一 demand 在途时允许保留该帧的像素，新权威帧到达后替换；不同贡献/generation、gap/EOS、seek/scrub、refresh/Undo/Redo、标签切换、错误或 close 一律清除，speculative 帧不得进入面板，worker 的 serial/权威接受权不变。
- 视频落后本身不是失败，只有**失去进展**才触发恢复边界（§31）：以“最近一次被接受画面”的精确时钟时间为唯一证据。`now - last accepted > video_progress_window` 时先进入 `video_stall` 边界——发布一次 `video_stall` 诊断、清除旧画面并进入 `visual_status=LOADING`，但 master clock、音频 epoch 与声音继续；该状态再持续 `video_stall_recovery` 才走`hard_video_rebuffer`：audio-device master 按绝对 grid `reset device`、`device_epoch+1` 并从绝对 grid 重建；silent/video-only run 没有 audio-device epoch，只冻结确认 position、进入 BUFFERING 并清除旧 frame，不得 reset device、制造静音或启动第二时钟。两种路径都保留最后确认 position，不把旧 frame 标作当前已播放内容；有效新权威 frame 到达后从冻结 position 恢复同一 run。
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
| New / Open | 每个新READY标签创建自己的稳定`_WorkspacePreviewRuntime`和exact `AVPreviewCoordinator`；当前代码Open只接受`movix.project.v0.6` | 不复用其他标签runtime，不从current tab推断Project |
| Play / Pause / seek / Retry | Play/Pause、从头开始和Retry经唯一Router绑定exact origin；panel seek只接受当前exact runtime。ERROR中Play/Pause禁用，Retry启用；`AVPreviewCoordinator.retry()`在非ERROR时不建立新generation | Retry不是从头开始或普通Play；Qt timer只调用`pump()`，不推进第二状态 |
| 编辑后的fresh refresh | exact标签Project revision实际变化时，同一Preview runtime读取该标签fresh Project并建立一个新generation；Trim、Move、Undo等成功提交路径已覆盖。当前rejected/no-op编辑不建立新generation，因此只完成`PM-SC-034`的成功提交refresh子集 | ProjectSession/history先提交；Preview只消费commit后观察，不参与事务。Product要求的rejected-edit重新观察边界仍未实现 |
| ProgramSettings / edit rate | coordinator、seek对齐和panel timeline配置均读取`Project.sequence.program_settings.edit_rate`及Timeline duration。Canvas的持久owner和Project JSON round trip已实现，含Canvas的fresh Project也会随refresh进入同一coordinator；执行窗口携带`ProgramCanvasIntent`，native最终帧按§11 fit/center/black构图，Qt只做呈现区适配 | 多视频/Transition/Effect合成、safe area/zoom/100% pixel inspection等P1/P2监看能力仍未实现 |
| Save | 普通Save不替换Preview runtime；成功且Project revision未变时不伪造refresh，失败保持runtime、path、generation和Project观察 | baseline/dirty由ProjectSession拥有，Preview state不进入Save |
| Save As | publication成功后只刷新exact origin标签的`project_path`、video/audio decoder媒体目录与同一coordinator generation；即使期间切到B，也不刷新B或替换A/B runtime | path与publication由Workspace/ProjectSession拥有；Preview只消费committed path |
| 标签切换 / foreground loss | Workspace commit current tab之前，旧前台exact Preview先捕获稳定position并暂停；切回不自动播放，也不关闭或重建两个标签runtime | 旧声音工作不跨标签继续；新标签不继承requested-playing |
| Close / aggregate Exit | Preview teardown参加exact标签Close与每个Exit child的terminal顺序；失败保留原operation并只重试未完成步骤，retry按operation与runtime identity校验，不能被后来current tab重定向 | Preview真实CLOSED后才完成对应child交接；close幂等且stale result失效 |
| active Export隔离 | Preview失败、foreground pause或teardown不伪造Export terminal，也不取消或替换另一个标签/原标签的Export job与global slot；active Export仍按其真实terminal推进Close/Exit | Preview与Export各自拥有领域状态；Workspace只协调lease和生命周期顺序 |
| stale generation / result | frame/error/worker finished至少校验generation；PCM和device observation还校验device epoch，PCM另校验request与buffer identity；Router再校验exact tab/session/runtime generation | late result既不能覆盖新Project/path/position，也不能投影到其他标签 |

与Product需求的当前关系如下；“已实现”仅指表中列出的Program Preview与Workspace子集，不代表整组编号全部完成：

| Product锚点 | 当前已实现子集 | 仍未完成 |
| --- | --- | --- |
| `PM-REQ-005`–`PM-REQ-006`、`PM-REQ-091`–`PM-REQ-098` | Program Preview绑定exact Project/Sequence，读取持久ProgramSettings的edit rate并消费Timeline duration；Canvas作为同一ProgramSettings的持久字段及round trip已实现，且执行窗口携带有序视频层集合与`ProgramCanvasIntent`，native最终帧按共享compositor合成（含`ClipTransform`/opacity/blend与节目黑背景），Workspace semantic driver覆盖单层、多层与层外透出情形。 | Source Monitor的素材自身display transform、完整Program Semantic Evaluation、Transition/Effect与safe area/zoom等监看能力仍未实现 |
| `PM-REQ-011`–`PM-REQ-022`、`PM-SC-001`–`PM-SC-006` | Program Play/Pause、seek、ENDED重启、position与错误状态已有transport和Qt投影 | 完整逐帧、scrub、专业timecode以及完整Source transport |
| `PM-REQ-059`–`PM-REQ-083`、`PM-SC-017`–`PM-SC-026` | linked A/V、gap/EOS、structured error、ERROR-only Retry、成功提交编辑后的fresh refresh和stale隔离已有代码/测试 | rejected/no-op编辑后的重新观察、完整媒体状态与恢复产品面、更多设备/监看能力及全部专业质量门 |
| `PM-REQ-084`–`PM-REQ-090`、`PM-SC-034`–`PM-SC-044` | 当前准确完成`PM-SC-038`、`PM-SC-039`、`PM-SC-044`，以及`PM-SC-034`中成功提交编辑后的fresh refresh子集；对应per-tab runtime、foreground-loss pause、Save As目录刷新、exact Close/Exit teardown及active Export隔离已接入WorkspaceWindow。执行窗口携带`ProgramCanvasIntent`后，`PM-SC-040`–`PM-SC-042`的单视频构图由Workspace semantic driver覆盖 | `PM-SC-034`的rejected-edit分支、`PM-SC-035`–`PM-SC-037`及`PM-SC-043`未因本批完成；完整Source Monitor、Source range/transport和后续P1/P2 monitoring能力仍是差距 |

## 18. 验收证据、剩余差距与NPE-CUT停止线

- 第13–15节的v0.10.2/.3/.4及v0.12.2 E1a/E1b日期、测试数据、人工验收和当时授权边界原样作为历史证据保留；它们不说明当前仍使用`DocumentSession`、旧provider bundle或legacy Preview transport。
- 既有针对性人工证据：`PRE-R1 = PASS`，确认播放中seek；`PRE-R2 = PASS`，确认Timeline Trim后Preview读取fresh Project并刷新。它们只关闭各自Preview针对性复测，不代表完整Preview / Monitoring Product或整个NPE-CUT最终综合人工验收完成。
- 当前Qt聚焦回归还覆盖每标签独立runtime、切换前exact foreground-loss pause、切回不自动播放、Save As exact目录刷新、stale generation隔离，以及Preview teardown失败后绑定同一Close/Exit operation的重试。上述自动证据不能扩大解释为完整人工产品验收。

当前仍明确未完成：

- 完整Source Monitor、Source range与Source transport；
- 完整逐帧、scrub和专业timecode交互；
- 完整媒体状态、诊断与恢复产品面；
- Product定义的P1/P2 monitoring能力；
- Program Preview已于单视频路径消费持久Canvas并接入fit/center/black构图；多视频/Transition/Effect合成与P1/P2监看能力仍未实现；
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
| `port` | `playback` | `playback_buffer_capacity_exceeded`、`playback_buffer_discontinuity`、`playback_buffer_payload_invalid`、`playback_buffer_supply_closed`、`playback_buffer_supply_missing`、`playback_clock_invalid`、`playback_device_epoch_mismatch` |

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
    -> NativeAudioExecutor work queue（Rust；latest-wins/cancel/结果接受）
    -> movix.media.audio_mix 编排入口（0/1/多贡献同一算法求和由 Rust NativeAudioMixer 执行）
    -> exact Audio Stream decoder（每项exact Audio Stream）
```

Preview adapter、coordinator、Qt controller和panel不得重新遍历Timeline、按Clip内部Element自行选择audio或建立第二份contribution order。Detach前后只要canonical Program contributions等价，就必须产生相同Preview声音；已删除的`AVClipLink`不得作为兼容输入或恢复第二节目路线。Preview realtime 调度由 `NativeAudioExecutor` 拥有；共享求和/量化 DSP 的执行 owner 现为 Rust `movix._native.NativeAudioMixer`（`movix.media` 保留纯值 DTO 与编排入口），Qt 仍拥有唯一音频设备；导出离线调度不由本链改变。

### 24.2 contribution与transport矩阵

| Program scope | realtime preflight | READY后的Preview行为 |
| --- | --- | --- |
| 零audio contributions | 不要求decode/mixer；保留规范静音能力 | 不创建audio decode request；video/gap/empty按Program投影，绝不保留旧PCM |
| 任一时刻最多一项 | exact Audio Stream及realtime能力均ready才READY | 每项贡献用source-independent request解码；audio-only合法，画面使用Program Canvas背景且不得保留旧frame |
| 任一时刻两项及以上，mixer supported | 共同`AUDIO_CONTRIBUTION_MIX` evidence为SUPPORTED才可READY | 一次request携带完整有序contribution tuple，由共享Rust `NativeAudioMixer`经`movix.media`编排入口求和；不得由Preview改变集合或顺序 |
| 任一时刻两项及以上，mixer unsupported/unknown | 现有`CAPABILITY_UNSUPPORTED`或`CAPABILITY_UNKNOWN`，最终BLOCKED | 不创建coordinator、decoder、device或worker；不选择第一项、不静默丢声、不进入visual-only |

audio-only与video+audio使用同一transport timeline、generation、epoch、buffer ownership与EOS；差别只在`video is None`。零贡献与audio-only不同：前者是规范静音，后者是有Audio Program content且必须成功解码或明确失败。

### 24.3 master clock与source-independent request

每次run从当前位置到scope EOS检查未来是否存在任一Program audio contribution，不再检查future linked audio：

1. 只要未来存在至少一项贡献，且realtime final preflight READY，整次run使用`AUDIO_DEVICE` master；gap或零贡献segment不在中途切换clock。
2. 整段剩余scope均为零贡献才使用`MONOTONIC`。
3. contribution存在但binding、timing、sample rate、revision、decoder、device或mixer不ready时明确BLOCKED/ERROR，不回退silent monotonic。
4. coordinator的audio request只携带generation/epoch/request correlation、Program exact Audio contribution与Media/preflight批准的Audio binding、首PTS、sample rate和output spec；不得携带link、linked video binding或linked video offset。一个request可携带1..N项有序contribution，由共享Rust `NativeAudioMixer`在worker线程执行。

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

**历史状态（v0.10 阶段快照；视频 session 与音频 decode/resample/mix 执行 owner 随后已由 §25.6/§25.7 与 §27.5 原子迁移到 Rust `movix._native`，不在此处重复 owner）**：当时 Python/Qt/PyAV 是唯一生产实现。当时视频路径已由持久解码会话原子替换：`movix.ui.qt.real_media.PyAVVideoDecoderAdapter`由唯一worker线程持有`movix.media.PreviewVideoSession`，同一source/stream连续请求顺序解码，只在generation discontinuity、向后或超出有界顺序窗口、source/binding变化与明确失效时执行seek/flush；迟到的逐请求`av.open -> seek -> decode -> QImage -> close`实现在同一批删除，不存在旧路线fallback。Qt controller仍以5ms pump投影state。Panel同一accepted frame重复`QImage -> QPixmap -> SmoothTransformation`的呈现浪费已通过两级pixmap缓存消除，并在resize/DPI/new frame/非frame状态时精确失效；这不表示有界lookahead、Rust或任一未来backend已经完成。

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

当前 Python 实现向 ADR-0009 的本地 Rust 引擎迁移时，Program 解释权在其自身原子切换前保持唯一；transport、decode、mix、present 按当前 §27 分 owner 迁移，不能从本节推出 Python 永久拥有全部调度。Rust、Python、Qt、platform decoder 或 GPU object 均不能成为第二 Program owner或进入 Project/history。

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
2. **Observation（进行中）**：Windows-only `tools/perf/preview_decode_baseline/`与 `tools/perf/preview_workspace_baseline/`已分项记录 QImage 转换、正式 Workspace 的 queue/drop/rebuffer 与 audio underrun 观察；decode baseline 的 `open`/`seek`/`decode` 分项在物理 decode owner 迁入 Rust `NativeVideoExecutor` 后不再被 Python 包装捕获，记为未捕获而非零耗时。它们不是 Product 验收，仍未覆盖 Qt/GPU 物理 present interval、声音与真实 frame pacing；后续观察继续留在 `tools/perf/`或正式 performance artifact，不进入默认 pytest。
3. **Persistent decode cutover（已实现）**：以真实生产consumer原子替换逐帧open/seek/close路线；顺序播放不随帧增加open/seek，seek/scrub/latest-wins、stale、cancel、close与typed error逐值保持。未保留运行时fallback或第二decoder产品路线。
4. **Bounded lookahead（仅未复审工作树实现同源lookahead与play-start prefill）**：app从canonical Program解析当前demand及至多一个同源未来demand，经`VideoDecoderPort.prefetch`交给持久session顺序完成；该工作树并非已验证基线，cut/Transition预热仍待交付（见§25.7与当前§27）。
5. **Compositor/GPU/硬解**：Windows 平台 backend 依实际 decode、copy/upload、present 与效果负载证据选择；当前采用 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 的独立贡献边界，不把某一 decoder/RGB24 接口预定为长期合成边界。provider、ABI、许可与真实设备验证不可省略。
6. **Capacity layers**：按Product独立交付proxy和复杂区间预渲染，不用它们掩盖基础pipeline错误。

自动证据至少覆盖Long-GOP、VFR、B-frame、非零首PTS、旋转、多Stream strict binding、hard cut、gap、EOS、audio-only、rapid play/pause/seek/edit/retry/tab switch/close、bounded queue及stale generation。正式Windows物理console还须验证声音、frame pacing、seek/scrub、切点、resize、DPI、RHI/backend/device与持续资源表现；SSH/offscreen不替代该证据。

### 25.6 Persistent source decode session（§25.5 step 3已实现，物理owner已切换为native）

> 本节记录当前视频 session 的行为。物理 decode owner 是 `movix._native` 中的本地 Rust session（见 [`native/README.md`](../../native/README.md)）；`movix.media.PreviewVideoSession` 只包装该 session，唯一生产 consumer 仍是 `movix.ui.qt.real_media` 的单一视频 worker（类名 `PyAVVideoDecoderAdapter` 沿用历史，不代表 PyAV 仍是视频 owner）。此前 PyAV `PreviewVideoSession` 实现已在同批删除，不存在第二 decoder、fallback 或测试专用生产入口。Windows 构建需 FFmpeg shared provider 与 `movix._native`；缺失时按 `media_dependency_missing` typed 失败，不静默回退。`PreviewRequest.source_revision` 现来自 per-asset media observation revision（`MediaObservationDelivery.revision`，§27.5），不再使用 Project revision；物理路径、binding 或该 revision 任一变化都在 worker 内重建 session。

公共入口：`movix.media.PreviewVideoSource`、`PreviewVideoSession`、`DecodedVideoFrame`、`PreviewVideoCancelToken`、`PreviewVideoDecodeCancelled`、`open_preview_video_session()`；Qt消费边界仍为`movix.ui.qt.real_media.PyAVVideoDecoderAdapter`与`QtAVPreviewFrame`。`DecodedVideoFrame` 的逐帧 RGB24 是当前单一 CPU 呈现路径，不是长期公共引擎边界。

- **source identity**：session只绑定一个`PreviewVideoSource`（物理路径 + 已保存`ContainerStreamBinding`）。binding必须是`VIDEO`；打开时严格按`container_stream_index`选择，并核对kind与`format_stream_id`，缺失/错kind/错id为`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_id_mismatch`，绝不回退到第一个视频流。`PreviewRequest.source_revision`是非持久化的per-asset media observation revision（来自`MediaObservationDelivery.revision`，§27.5），不是Program/Project revision；物理路径、binding或`source_revision`任一变化都必须关闭并重建物理session，即使路径与binding未变。
- **精确取帧**：source-local time `t` 选中的帧与既有实现逐值一致——最大的`PTS <= t`，当`t`精确等于某帧PTS时选该帧；`t`早于首帧时选首个`PTS >= t`的帧；decode结束仍无满足帧时选最后一个`PTS <= t`的帧。物理PTS与`stream.time_base`/`start_time`是唯一时间来源，不使用average fps或float。VFR、B-frame、非零首PTS与rotation metadata都不改变该规则；`DecodedVideoFrame`只返回RGB24 payload与尺寸，display transform由Qt边界应用。
- **有界顺序窗口**：session只保留最近选中帧与至多一帧lookahead，不保留历史帧。`t`小于当前cursor或超出`forward_window`（默认1秒）时执行一次显式`seek(backward=True)`并flush；窗口内的前向目标继续顺序解码。重复目标仅在同一generation内复用同一已选结果。**generation discontinuity（seek/refresh/retry）必须使cursor、lookahead与重复目标缓存失效，下一次请求执行显式seek/flush**，不得继续旧顺序状态。session报告`seek_count`与`decoded_frame_count`供PPC-REQ-151分项观察。
- **取消与失效**：`decode_at()`接受协作`cancelled`谓词，在scan循环顶部、每次阻塞raw decode返回后、以及RGB转换/选择之前都会再次检查；命中抛`PreviewVideoDecodeCancelled`（不是媒体失败），session保持可用。若取消发生在raw frame已被消费之后，该帧会被保留为lookahead，使decoder的前进不被丢失；同generation恢复时返回的PTS仍与取消前目标一致，不会回退到更旧的cursor帧。`close()`幂等，关闭后`decode_at()`以`media_session_closed`拒绝。Qt worker的`cancel(generation)`使旧generation的在途decode协作终止并撤销接受权。可选`PreviewVideoCancelToken`是可跨线程翻转的原子值，session打开时把它安装为真实FFmpeg format context的`AVIOInterruptCB`（callback只读原子值、不取GIL），并把设置期间的FFmpeg I/O失败映射为`PreviewVideoDecodeCancelled`。**已验证的取消路径**是预置token的session检查点、worker谓词在scan检查点中止真实长GOP扫描、清除flag后按精确PTS恢复，以及cancel/supersede/close后worker有界回收；`avformat_open_input`/`find_stream_info`在callback安装前执行（阻塞打开不可中断），且`av_read_frame`/`av_seek_frame`已阻塞于OS I/O后才翻转flag的中断时延未直接验证，`close()`仍保留超时detach路径。
- **Qt latest-wins与接受权**：worker线程串行拥有session。adapter为每个`request()`分配独立于generation的单调request serial；提交B后，在途A的取消谓词立即为真（即使A/B generation相同），A不会让B等待其完整扫描。**内部frame、error与finished delivery全部携带同一request serial，并只接受`serial == adapter.latest_serial`且仍有live request的投递**：A→B→A时，值相同但serial更旧的frame/error/finished均被拒绝，旧error不能让当前请求进入ERROR。`error_ready`保持既有`PlaybackError(kind=MEDIA, code=...)`闭集并清理/失效对应session；不返回错误帧冒充成功。worker不把Qt对象写入Core/Project，Project/history/dirty/revision不被Preview修改。
- **close**：`close()`先撤销接受权、断开signals，再`request_close()`并做有界join。超时后线程以“先登记保留集合、再连接`finished`、最后复查`isFinished()`”的顺序detach：任何交错都不会永久保留线程，也不会漏掉最终`session.close()`；不强杀线程。
- **非目标**：本批不建立有界lookahead/prefill、cut预热、compositor、GPU/硬解、proxy或Rust路线，也不把audio decoder改为持久session（§25.5 step 4/5、Capacity layers仍待交付）。Source Monitor的独立单帧`movix.ui.qt._workspace_source._decode_source_frame`属于另一产品surface与另一owner（其自身语义与`SourceVideoDecodeRequest`契约不同），不在本批Program Preview cutover范围内，也不作为本Preview路线保留的fallback。

### 25.7 Bounded same-source lookahead、play-start prefill与跨源切点预热（§25.5 step 4已实现）

> 当前形态（2026-11-10）：同源 lookahead 已由“至多一个未来 demand”扩展为有界窗口
> （`VideoDecoderPort.prefetch` 接收有序元组），边界与执行规则以 §31.3 为准；本节其余内容
> 描述该扩展之前的行为与理由。

> 状态与方向（2026-09-24）：本节的 lookahead/prefill 已随 native 视频 cutover 落地，并新增跨源硬切切点预热。speculative 结果的接受规则以 §27.3 为准：它只在 executor 的有界私有缓存，**不投递到 coordinator 或 panel**，只在逐值匹配的新权威需求下按该需求的新 serial 提升为权威帧。此前未提交工作树中“prefetch 帧先进入 panel 再判定”的路径已删除。

公共入口为`movix.app.VideoDecoderPort.prefetch(request)`（同源逐帧 lookahead）与`VideoDecoderPort.prewarm(request_or_none)`（跨源切点预热，`None` 清除）；生产consumer仍为`movix.ui.qt.real_media.PyAVVideoDecoderAdapter`与native `movix._native` executor，无第二decoder路线、兼容字段或测试后门。

- **owner链**：`AVPreviewCoordinator`唯一维护当前视频需求`state.video_request`、至多一个同源未来需求`_video_lookahead_request`与至多一个跨源切点目标`_video_cut_prewarm_request`。同源未来需求由`_ProgramPreviewProjection.resolve_video_lookahead`从canonical Program解析：目标为下一个edit frame，只有当它属于与当前需求相同的物理source（clip/asset/stream/media target/binding/source revision全部一致）时才成立。切点目标由`resolve_video_cut_prewarm`解析：仅当下一视频贡献与当前贡献**直接相邻**（`next.timeline_range.start == current.timeline_range.end`）、窗口已覆盖该切点且 binding/media observation revision 有效时，才评估其切点精确样本。**V1→gap→V2、EOS、窗口尚未覆盖切点、缺binding/revision均返回`None`**；decoder不猜Clip、相邻source、不跨gap预热、不填上一贡献的帧。同文件不同Clip、不同binding/revision的身份仍按各自贡献/物理source正确区分。
- **port语义**：`request()`是权威需求，`prefetch()`/`prewarm()`是有界、best-effort的未来需求。prefetch不建立或延长权威request生命周期，新`request()`、generation/cancel、close或source变化立即使其失效；允许在没有在途request时提交（例如paused帧已就绪后再按Play的play-start prefill）。prewarm**不**绑定最新权威serial：它必须跨越稳态权威帧存活到切点或自身被替换/取消，只在`generation`高于cancel floor、token仍当前且未close时有效。`cancel(generation)`与`close()`清空queued prefetch/prewarm，late结果零副作用；目标消失时`prewarm(None)`显式清除。
- **在途优先级与让出**：executor单worker按确定性优先级（authoritative > 同源lookahead > 跨源prewarm）取任务；**在途** speculative 解码通过协作检查点在下一个权威需求到达时让出（`SpeculativeStop::Yield`），保留仍有效的切点目标并在权威帧之后重入队恢复，不让旧预热独占单worker至完整扫描结束。让出只适用于token/generation仍有效且authoritative pending的任务；被替换/清除/取消/close或generation≤cancel floor的任务一律`Superseded`丢弃，**不影响更新generation的权威任务**。
- **原子入槽与所有权交接**：speculative完成结果在**同一状态锁边界**内校验 token、generation/cancel floor与当前 lookahead/prewarm demand 后才入槽；`prewarm(None)`、替换、取消或close一旦完成，先前在途结果不得重新入槽或随后 promotion。已完成且逐值匹配的槽在 `submit` 后归 **pending authoritative demand** 所有：`prune_slots` 保留匹配该权威 demand 的槽（generation > cancel floor），`next_work` 在**同一锁**内完成「取权威 + promotion 查找」。因此正式顺序「提交逐值匹配的 V2 权威请求 → 立即清除旧切点目标 → worker 才处理权威」下 promotion 确定性发生，不靠线程调度恰好；非匹配、跨 generation 或错误 contribution 的槽仍被清除。
- **有界完成与复用**：executor串行完成当前权威帧后按上述优先级完成 speculative 任务；保留一个有界 speculative 缓存（至多2帧：同源lookahead + 跨源prewarm；per-frame `96 MiB`、total `192 MiB` 字节上限），下一次权威request逐值命中同一demand时复用该帧。session继续只保留cursor加至多一帧raw lookahead（`retained_raw_frame_count <= 2`）。app `_video_frames`上限为`_MAX_BUFFERED_VIDEO_FRAMES`，稳态只保留当前帧与有界未来帧。
- **呈现与接受权**：speculative帧不投递到panel：它只保留在executor的有界缓存，只作为未来buffer存在；下一个权威`request(R2)`在generation、timeline/source time、clip/asset/stream/media target/binding/source revision全部逐值相等时消费该槽，并以R2的新serial走正常权威投递路径。**session复用与promotion是两套相等规则**：session按物理`SourceIdentity`（path/stream index/format stream id/binding kind/media revision）复用，promotion按完整`VideoDemand`（含Program contribution）匹配。panel的`_qt_av_frame_matches_state`与`state.frame`校验继续保证它不会冒充当前显示帧；speculative迟到或超限可丢弃，但不得显示stale/错误时间帧。
- **失效与生命周期**：pause后不再发出新lookahead/prewarm（在途的有界未来可完成）；seek/scrub/edit refresh/generation bump、source revision变化、tab switch/close按既有generation/cancel/serial路径失效。EOS/gap/outside不预取也不得用最后帧冒充内容。lookahead/prewarm不修改Project/history/dirty/revision/selection/playhead。
- **容量矩阵**：per-tab session预算2（权威/同源 + 跨源预热），淘汰LRU且不淘汰pinned权威source；promotion后仅保留pinned source与在途speculative目标，切后旧session及时释放。在途任务由executor单worker串行执行；完成帧至多2；字节上限如上；queued delivery上限`MAX_DELIVERIES=8`。连续多次硬切不会累积旧session或旧完成帧。
- **观察**：opt-in `tools/perf/preview_workspace_baseline/`记录`video_prefetches`、`video_prewarms`、`prewarm_promotions`、`speculative_yields`、`peak_buffered_video_frames`、`peak_prefetch_frames`；默认pytest与产品路径不采样。`--no-prewarm`提供同build A/B。
- **仍待交付**：Transition预热、多active source并行（超过2 source预算）、compositor、GPU/硬解、proxy与audio prefill仍不在本批；本批覆盖同一物理source/binding/revision的视频lookahead、play-start video prefill，以及下一视频贡献的跨源切点预热，物理decode由native session承担。

## 26. Historical / Superseded：Rust 物理视频 source session 单点切换提案

本节保留未实施的 [ADR-0010](../adr/0010-rust-program-preview-video-decode-backend.md) 评审记录，已由 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 与当前 §27 取代。下述仅视频 session、固定 PyO3/RGB24、Python 长期调度 owner 与候选公共名称均**不是当前实施契约**，不进入 API Map、公开数量或阶段完成声明。严格 binding、PTS、取消、接受权与资源回收的有效行为由当前代码及 §27 继承。

### 26.1 目标、非目标与唯一生产 consumer

- 目标：以本地 Rust/FFmpeg session 原子取代 `movix.media.preview_video` 的 PyAV 物理 session，同时逐值保持既有严格 binding、精确取帧、有界顺序窗口、同源 lookahead、取消、stale 与有界 close 语义，并由正式 Workspace Program Preview 真实消费。
- 唯一正式入口：`movix PATH_TO_PROJECT` → `WorkspaceWindow` → `_WorkspacePreviewRuntime` → `AVPreviewCoordinator` → `VideoDecoderPort` → `movix.ui.qt.real_media` 唯一 worker → Rust session。唯一真实 consumer 是该 worker；不得新增第二 consumer、测试专用生产入口或平行 decoder 路线。
- 非目标：不迁移 `movix.core`/Project/Project JSON、editing/history、完整 `movix.program`、音频 decode/device/master clock、Export、AI runtime、compositor、hard cut/Transition 预热、多 active source 并行、GPU/硬解、proxy/预渲染。Source Monitor 的单帧 `_workspace_source._decode_source_frame` 属于另一 owner，不在本批范围，也不作为本预览路线的 fallback。

### 26.2 owner 划分与生产调用链

```text
canonical ProgramEvaluationSuccess        (movix.program，不变)
        ↓
_ProgramPreviewProjection                  (Python：demand / lookahead 目标解析)
        ↓
AVPreviewCoordinator                       (Python：transport / audio master / generation /
        ↓                                   deadline / drop / rebuffer / EOS / 有界 buffer)
VideoDecoderPort.request/prefetch/cancel/close
        ↓
_PreviewVideoDecodeThread                  (Qt：唯一 worker、request serial 接受权、
        ↓                                   prefetch 队列、线程亲和、QImage 转换)
Rust VideoSourceSession                    (Rust：物理 open/严格 binding/精确取帧/
                                           顺序窗口/同源 lookahead/取消/回收/计数)
```

| 职责 | owner |
| --- | --- |
| 物理容器/session、严格 binding、PTS、seek/flush、raw 顺序窗口与 raw lookahead、取消、资源回收、seek/decode/retained 计数 | Rust `movix._native` session |
| Program 贡献/source mapping/segment、demand 与同源未来 demand 解析、音频 resolution | Python `movix.program`/`movix.app` |
| transport、master clock、generation/epoch、deadline、drop/rebuffer、EOS、accepted-frame buffer 上限 | Python `movix.app.AVPreviewCoordinator` |
| request serial 接受权、prefetch 队列、worker/thread affinity、`QImage`/显示变换/呈现缓存、窗口/surface 生命周期 | Qt `movix.ui.qt` |
| 该边界在 Python 的公开名称与 `MediaError` 错误码闭集 | Python `movix.media` |

关键分离：**Rust 不拥有 scheduler、demand 接受权或队列**。Rust session 是线程亲和的同步游标，只由唯一 worker 串行调用；Python 保持唯一 scheduler 和唯一 demand 有效性判断。Rust 的 `generation` 只用于失效物理游标（discontinuity），不用于交付接受。

### 26.3 跨语言值契约

- source identity：`media_path`、`container_stream_index`、`kind`、`format_stream_id`；binding 必须是 `VIDEO`。
- 请求：精确有理 source-local time、`generation`、原子 cancel token。
- 结果：精确有理 `presentation_time`、`width`/`height`/`line_size`、owned RGB24 payload、`seek_count`/`decoded_frame_count`/`retained_raw_frame_count`。
- 失败：既有 `MediaError` code 闭集（`media_binding_index_missing`、`media_binding_kind_mismatch`、`media_binding_id_mismatch`、`media_time_out_of_range`、`media_frame_unavailable`、`media_seek_failed`、`media_decode_failed`、`media_image_conversion_failed`、`media_session_closed`、`media_timing_unavailable`、`media_open_failed`、`media_file_missing`、`media_not_file`）加 message/details。
- 不得跨越边界：PyAV/FFmpeg/decoder handle、`QImage`/Qt 对象、native texture、借用的跨语言内存、Python dataclass 布局。

### 26.4 精确时间与取帧规则

- 帧时间唯一来自物理 `PTS` 与 `stream.time_base`/`start_time`：`frame_time = pts * frame_time_base - start_time * stream_time_base`；不使用 average fps、不把时间退化为 float 秒。Rust 实现必须证明其帧时间来源与既有 Python 实现逐值等价（含 `frame.time_base` 与 `stream.time_base` 的关系）。
- 选中规则（与 §25.6 逐值一致）：最大的 `PTS <= t`；`t` 精确等于某帧 PTS 时选该帧；`t` 早于首帧时选首个 `PTS >= t`；decode 结束仍无满足帧时选最后一个 `PTS <= t`。
- VFR、B-frame、非零首 PTS、rotation metadata、multistream 都不改变该规则；rotation/display transform 仍由 Qt 边界应用，Rust 只返回 RGB24 payload 与尺寸/line size。

### 26.5 authoritative 与 speculative 需求（接受权分离）

- `request(R)` 是权威需求，拥有单调 `serial` 与 live-request 生命周期，是唯一可进入 coordinator 当前帧/panel 显示的路径。
- `prefetch(P)` 是有界、best-effort 的未来需求，不建立或延长权威 request 生命周期。P 只由 Python 从 canonical Program 解析（下一个 edit frame，且 clip/asset/stream/media target/binding/source revision 全一致）；hard cut、相邻 Clip、gap、EOS、不同 revision 或不可解析邻居一律不预取。Rust 不猜 Clip/相邻 source/Transition。
- **speculative 完成的有效性独立于“当前权威请求是否仍在途”**。一个 speculative 结果只在以下全部成立时有效，并保留在 worker 的有界单槽：未 closed；generation > cancel_below；其 demand P 仍等于 adapter 最近一次为同一 source 发出的 prefetch demand；未超过字节上限。它**不**要求 `serial == latest_serial`，也**不得**套用权威串行接受规则；这正是“权威请求已完成后 play-start prefill 仍合法”的场合。
- **speculative 结果不得投递到 panel 或 coordinator 的当前显示帧路径**：不发出 `qt_frame_ready`，不进入 `AVPreviewState.frame`，也不依赖 panel 侧再判定 stale。它只保留在 worker 单槽，等待 promotion。
- **promotion 身份规则**：权威 `request(R2)` 到达时，若 `R2` 与保留的 speculative demand P **逐值相等**（generation、timeline/source time、clip/asset/stream/media target/binding/source revision 全一致），且 generation > cancel_below、未 closed，worker 消费该槽并把保留帧按 **R2 的新 serial** 走正常权威投递路径；只有此后经 §26.6 的权威接受（`serial == latest_serial` 且 has_live_request）才进入 coordinator accepted frame 与 panel。不匹配、过期、被取消或超限的 speculative 槽直接丢弃。
- prefetch 失败只丢弃该未来结果，不产生权威错误投递；下一个权威 `request()` 仍按正常路径报告真实媒体失败。

### 26.6 request serial、generation、source revision

- **request serial**：Qt adapter 每个权威 `request()` 分配单调 serial，独立于 generation；**只有权威** frame/error/finished 投递接受 `serial == 当前 live serial` 且有 live request。A→B→A 时值相等但 serial 更旧的权威投递必须被拒绝；这是交付接受权的唯一 owner。speculative 结果不使用本规则，它只在 promotion 时被重新盖上权威 serial（§26.5）。
- **generation**：app 的节目不连续 epoch（seek/scrub/edit refresh/retry/source 变化）。Rust 仅在新 generation 时失效 cursor/lookahead。generation 相等不是交付有效性证明。
- **source revision**：物理 source 的媒体 observation revision，非持久、不进 Project；必须来自真实媒体观察链路的 per-asset observation revision（`MediaObservationDelivery.revision` / `ExpectedMediaBaseline` 的 file identity + size + mtime + physical stream 签名），**不得冒充 Project revision**。物理路径、binding 或 source revision 任一变化都在 worker 内重建物理 session。
- 同路径物理内容变化：必须经真实媒体观察链路检测（`MediaObservationOwner` 的 artifact 观察/preflight）；检测为 changed 时 Preview 消费被 preflight 阻止，或 revision 变化导致 session 重建与旧结果失效。提案记录曾指出实现用 `project_revision` 冒充 source revision；该缺口已由 §27.5 的 per-asset observation revision 接线修正，此处仅作为历史记录。

### 26.7 生命周期、取消、失效与有界性

- 正常播放保持每个 active source session 打开，按 PTS 顺序解码；只有 generation 不连续、向后或超出 forward window、source/binding/revision 变化与明确失效才 seek/flush。
- Rust session 只保留 cursor 与至多一个 raw lookahead；worker 只保留一个有界已完成 speculative 帧（既有字节上限），该槽在 promotion 前不进入 coordinator/panel；被 promotion 的帧按权威路径交付。app accepted-frame buffer 只持有权威接受帧并保持既有显式帧上限。超限时丢弃最旧/超出结果，不无界增长、不补播中间目标。
- pause：停止发出新 lookahead，保留最近稳定 frame；在途的单个有界未来可完成。resume 继续同一意图。
- seek/scrub：establish 新 generation、撤销接受权并协作取消在途 decode；scrub latest-wins，release 后重建连续窗口。
- cancel：翻转 cancel token 即可在下一个 session 检查点撤销在途 scan；cancel token 是可跨线程安全翻转的原子值，native session 把它安装为真实 FFmpeg format context 的 I/O interrupt callback（callback 只读原子值、不取 GIL）。**已验证**：预置 token 的 seek/read 检查点取消、worker 谓词在 scan 检查点中止真实长 GOP 扫描、清除 flag 后按精确 PTS 恢复，以及 cancel/supersede/close 后 worker 有界回收。**尚未直接验证**：在 `av_read_frame`/`av_seek_frame` 已阻塞于 OS I/O 后翻转 flag 的中断时延；`avformat_open_input`/`find_stream_info` 在 callback 安装前执行，阻塞打开不可中断。取消是 `PreviewVideoDecodeCancelled`，session 保持可用，已消费 raw frame 保留为有界 lookahead。
- edit refresh/Undo/Redo：按既有 generation/cancel/serial 路径失效；编辑结果与 Preview 失败互不影响。
- tab switch：旧标签 Preview 立即停声/暂停并保留最近稳定位置，异步结果严格隔离。
- close：先撤销接受权、断开 signals，再 `request_close()` 与有界 join；超时按既有“登记保留集合 → 连接 finished → 复查 isFinished”路径 detach，不强杀线程，最终释放 Rust session。
- gap/EOS/outside/audio-only：由 Program/coordinator 决定状态；Rust 不得用最后帧、黑帧或 silence 冒充内容，decode 结束无满足帧时按 §26.4 返回最后 `PTS <= t` 或 `media_frame_unavailable`。

### 26.8 工程与持久化零副作用

- Rust session 与整个 Preview 路径不修改 Project、history、dirty、revision、selection 或 playhead。
- 运行时队列、frame、session、cancel token、prefetch、generation/epoch 均不进入 Project JSON 或 Save/Reopen；重开工程不持久化也不恢复运行时缓冲。
- `source revision` 是运行时 observation revision，不是持久字段；不得写回 Project。

### 26.9 语言边界的线程安全与释放规则

- Rust session 只能由创建它的唯一 worker 线程串行调用；不得跨线程共享或并发调用。
- decode 期间释放 GIL；跨语言只传纯值；scaling/decoder 资源由 Rust 在 `close()` 中确定释放。
- cancel token 必须是可跨线程安全翻转的原子值；Python 侧在 supersede/cancel/close 时翻转，Rust 侧无 GIL 检查。
- Rust panic 不得越过边界；一律映射为 structured error。buffer 不得以借用形式跨语言长期保留。

### 26.10 原子切换、删除条件与验证门

依赖顺序（可在一个授权任务内完整完成，也可在 `integration/*` 分支或独立 worktree 分阶段 checkpoint；checkpoint 必须标明“集成未完成，不得合并或发布”）：

1. **地基**：新增 Rust crate 与 `movix._native` binding、语言无关 PTS/binding/取帧向量、Rust 单测；锁定 FFmpeg provider（来源/精确版本/SHA-256）并完成 §26.10 的 Windows 原生加载与 ABI 门。
2. **consumer 就绪**：`_PreviewVideoDecodeThread` 改由 Rust session 提供物理 decode，但先不删除旧实现——仅在真实 consumer 已准备并聚焦测试通过后进入下一步。
3. **原子接线**：同一批把唯一 worker 切到 Rust session，删除 `movix.media.preview_video` 的 PyAV 实现、旧测试 oracle 与任何临时/兼容入口，更新 Contract/Context；不存在运行时 fallback、PyAV 第二解码路线或双 decoder。
4. **产品闭环**：正式 `movix PATH_TO_PROJECT` 人工 smoke 与同条件性能比较。

验证门（按风险分层；GUI 到期项按 §26.11）：

- Rust 单测 + 语言无关向量：CFR/VFR/B-frame/非零首 PTS/rotation/multistream/严格 binding index·kind·format ID/unbound 不回退/分数与负向时间/顺序复用/重复目标/向后与远跳/有 cursor 后取消再恢复的精确 PTS。
- Python binding：导入、错误码映射、线程亲和、buffer 生命周期、GIL 释放、panic 不 abort、close 幂等。
- adapter/Core：同 generation latest-wins、A→B→A 延迟 frame/error/finished 拒绝、source revision 变化、同路径内容变化（经媒体观察链路）、prefill/lookahead 有界/失败/取消/stale/pause/gap/EOS/close timeout。
- Workspace 语义 Driver：Play/Pause/Resume/seek/scrub/step/edit refresh/Undo/Redo/tab switch/close，且 Project/history/dirty/revision/selection 逐次不变。
- consumer 接线 + 旧路线删除扫描 + 公共 API（`__all__`）与依赖边检查；完整 `python -m pytest` 与 Rust/binding 必要门。
- **Windows 原生加载与 ABI（实施必过门，不得延期到发布阶段）**：运行 `import movix._native` 必须成功；记录并验证 FFmpeg provider 来源、精确版本/哈希、构建配置（LGPL、无 GPL/nonfree）、DLL 加载目录（extension 同目录／`PATH`／`os.add_dll_directory` 之一且可重复）、Rust 与 PyAV 各自 FFmpeg 的共存（无符号/加载失败/卸载崩溃）；覆盖 provider 缺失、版本不匹配、DLL 缺失或架构不符时的明确 typed 行为（拒绝启动 Preview 并给出稳定错误，不静默 fallback）。安装器、wheel 打包、SBOM 与正式发布审查可延后。
- 性能：同 fixture/hash、设备、配置、cold/warm；分项记录 request 等待/decode/conversion/copy/Qt accept/loading/drop/rebuffer/资源峰值，区分应用回调与真实 present。既有未提交 lookahead 结果只作参考，不冒充 Rust 前后对照；不得把语言选择当作性能验收。

### 26.11 GUI 与平台证据边界

Windows 为当前唯一验证平台。SSH 下继续执行可跑的 Rust/binding/Python/QTest/offscreen 回归。正式入口人工验收：

```powershell
movix PATH_TO_PROJECT
```

声音、物理鼠标、DPI/RHI/backend/device、真实 frame pacing 与持续资源表现仍 `DEFERRED`；offscreen/QTest 通过不替代正式产品证据，也不关闭 Product、发布或完整 GUI 门。人工清单按根规则累计维护，至少包含：能力、正式命令、fixture、前置环境、精确交互步骤、预期可见结果、控制台/artifact 检查与证据边界。

### 26.12 与未提交的 Python lookahead 工作树的关系

§25.5 step 4 与 §25.7 描述的同源 lookahead 与 play-start prefill 目前只存在于未提交工作树，尚未通过最终复审，不得视为已完成基线或可信前置。

- **必须保护、不必须保留其架构**：实施前必须保证该 diff 不被丢失（放入 `integration/rust-preview-session` 分支或独立 worktree 作为工作基底），并在独立 Git 授权下处理；**不得**把未复审行为当作迁移前置，也不得用 checkpoint 把它变成可信基线。集成必须位于 `integration/*` 分支或隔离 worktree，稳定分支与 `main` 不承载“集成未完成”状态；任何 checkpoint/分支/提交都需用户单独授权，且必须标明“集成未完成，不得合并或发布”。
- Rust 实施批**在同一目标内拥有 lookahead/prefill 的最终行为**：必须按 §26.5/§26.6 修正或替换现有 prefetch/worker 接线（speculative 有效性与 promotion），删除与修订后的接受规则冲突的旧路径，并以 §26.10 的统一门（含 speculative 不投递 panel、promotion 身份、A→B→A、play-start prefill）最终验证。不得为复用未复审行为而保留双接受路径、兼容字段或第二 lookahead 路线。
- 可保留并接线进入 Rust 批的既有价值：canonical Program 的同源未来 demand 解析、`VideoDecoderPort.prefetch` 语义、有界完成与复用意图、观察计数。被 Rust session 取代的是 PyAV `PreviewVideoSession` 内部实现（cursor/seek/raw lookahead/`retained_raw_frame_count`）。

## 27. Accepted：独立贡献驱动的 Program Preview 执行边界

多层执行的当前补充规范见 [Effects Contract §7.2](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#72-取消--latest-wins--cache-预算)：物理 source 验证与连续解码游标分离，同源错位层及 cut-prewarm 隔离游标；native worker 解码不获取 GIL，并复用合成累加缓冲。以下有日期的单源/session 预算历史不覆盖该多层规则。此优化不改变 transport、音频时钟、完整帧身份或 GUI 验收门。

本节落实 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)，取代 §26 的未实施单点视频 session 路线；§25.6 描述当前已提交实现，§25.7 描述未最终复审的工作树，均不与本节形成并列的未来架构 authority。视频物理执行已切换到 `movix._native` 本地 Rust session，并由 `NativeVideoExecutor` 直接消费 Program 执行窗口的视频贡献与精确样本需求；Preview 音频的 work 队列/latest-wins/取消/结果接受由 Rust `NativeAudioExecutor` 拥有，Preview/Export 共享 decode/resample/mix 执行由 Rust `NativeAudioMixer` 拥有，Qt `QAudioSink` 仍是唯一设备 owner，`AVPreviewCoordinator` 仍是唯一 transport/master clock/generation/buffer owner；完整全链路执行器（设备边界迁移、多视频/Transition/Effect compositor）尚未建立，单源 `ProgramCanvasIntent` fit/center/black 画布构图已由 Rust executor 执行。当前分支为集成中间态，**集成未完成，不得合并或发布**。此处定义运行行为与 owner，不预登记尚不存在的 Python/Rust 公共 API 或具体 provider。

### 27.1 唯一 Program 与独立贡献

- `movix.program` 是当前唯一 Project/Timeline 解释者。一个 Program 时刻的视频为 optional 单项，音频为独立有序的 0..N 项；视频所选 Clip/Element 不筛选或配对音频。audio-only、video-only、两者皆无、不同起止的多音频与视频 hard cut 均合法，按既有 Program/preflight 规则执行。未来 Transition/Effect 契约接受后，视觉侧才可扩展为 0..N 有序贡献。
- Program 为短的半开 Program-time 范围编译不可变执行窗口；窗口的视觉和音频部分分别记录规范贡献、精确 source time/range、严格 stream binding、media observation revision 与 Program/project revision。具体内部布局可在实施时确定，但不得只交给原生层一个“当前 A/V Clip”、从视频推导 audio，或由原生层重新扫描 Track/Clip、决定层序、Transition progress 或 Effect 参数。
- 窗口不是 Project 持久格式。Preview 与 Export 消费同一 Program 贡献/source mapping/层序/参数语义；实时 deadline/drop/质量选择与离线完整计算可以不同。共享音频 decode/resample/mix 的执行 owner 现为 Rust `movix._native.NativeAudioMixer`；`movix.media` 保留纯值 DTO 与编排入口，Preview/Export 消费同一算法。

### 27.2 执行、时钟和容量 owner

- 最终本地 Rust 执行器分别调度视频 source 取帧与音频 contribution 解码/混音，管理 active source session、工作队列、预热、帧/cache 生命周期与视频合成；Qt 是 Windows 音频设备和画面 surface 的平台 adapter，不解释 Program。各 owner 保持唯一：`AVPreviewCoordinator` 拥有 transport/master clock/generation/有界 buffer，Rust `NativeAudioExecutor` 拥有 Preview 音频 work 队列/latest-wins/取消/结果接受，Rust `NativeAudioMixer` 拥有共享 decode/resample/mix 执行，Qt `QAudioSink` 仍是唯一设备 owner；不得并行运行两套 transport、mixer 或 decoder。
- 有声 run 沿用音频设备 processed-duration observation 为 master；规范静音区间不切换 clock，audio-only 没有视频请求。late video 可以丢弃或明确 buffering，不能延缓、变速或回拨音频，也不能用上一 Clip 的帧填 gap。当前零贡献 silence 与存在但失败的音频贡献必须区分，后者不得降级为静音成功。
- 有界性以每标签和全局的时间窗口、active source、在途任务、帧数、字节、音频预填与 temporal-effect 邻域预算表达；**不是**一条音频、一个视频或一个物理 session 的内容上限。多个合法贡献超预算时按 Product 明确降 Preview 质量、建议 fresh proxy/pre-render、丢过期视频或进入 buffering，不能静默删贡献/效果或修改 Export 结果。pause 不产生无界未来工作。Rust executor 对最终 canvas 合成另设显式上限：canvas raster 每边不超过 `MAX_CANVAS_DIMENSION`，per-frame 不超过 `MAX_CANVAS_FRAME_BYTES`，一次 `decode_task` 内 `finalize_frame`/`compose_canvas_frame` 的真实同时存活峰值（本次持有的输入 payload、stride padding、紧密副本、缩放结果、输出）不超过 `MAX_CANVAS_WORKING_BYTES`；检查按实际 ownership/lifetime 分阶段在每次分配前进行，并显式 `drop` 已消费缓冲区（stride-tight 输入直接 move 复用），不依赖编译器提前释放。三者为同一次 Preview 操作的瞬时预算，与 decoder 自身缓冲、`MAX_SPECULATIVE_*` 帧/cache 保留预算相互独立、不得相加或互相代替。source/canvas PAR 与尺寸不可表示或超限时返回既有 typed `media_image_conversion_failed`，不截断、不降低分辨率、不伪造帧；authoritative、speculative 与在途合成都经同一门。大画布像素循环协作轮询同一 supersede/close 谓词，使取消/关闭能及时回收 worker。

### 27.3 分阶段原子切换与失败边界

- 首个生产里程碑必须由正式 Workspace Program Preview 消费，并以当前可选视频 + 0..N 独立音频为回归基线。首版里程碑可以先迁视频执行，同时让 Program 编译、Python transport、共享音频 mixer 与 Qt 音频设备保持原 owner（该音频 decode/resample/mix 执行 owner 随后由 §27.5 的原子迁移切到 Rust `NativeAudioMixer`）；该批必须有明确最终 consumer、旧视频路径删除条件及当前/下一接线门。只供测试的 crate/FFI、独立播放器窗口或双 decoder 不能作为完成结果。
- Windows FFmpeg 解码是候选物理底座；`ffmpeg-next`/`rsmpeg`、FFmpeg provider、native binding、GPU/RHI surface 和 libplacebo 均需先证明真实接口、ABI/加载、帧生命周期及许可，不能从 §26 继承固定选择。可以先用单一 CPU 呈现路径保障正确性，但不能把逐帧 RGB24 经 Python 的复制形状登记为长期公共边界，亦不得声称零拷贝。
- seek/scrub、edit refresh、Undo/Redo、relink/stream reselection、媒体 observation 变化、标签切换与 close 撤销旧窗口和需求；结果接受同时核验标签/session、Program/project revision、真实 media observation revision、generation 与独立请求身份。相同值的旧 A→B→A 投递仍 stale。speculative 完成在被逐值匹配的新权威需求提升前，只在有界私有槽，不进入当前帧/panel；取消/失败不得提升。取消后恢复取帧必须返回精确 PTS，不丢已消费但未提交的 raw frame。
- 权威 media/binding/decode 失败沿既有 typed error；预取失败仅撤销预取，不伪造成功帧/静音。关闭先撤销接受权并协作终止，再有界回收，不强杀线程或让迟到结果触达已关闭 UI。所有运行时工作不修改 Project/history/dirty/revision/selection，也不进入 Save/Reopen。

### 27.4 验证与平台停止线

- 语言无关向量覆盖：视频 V1→V2 hard cut 与持续独立 A1+A2 混音、video-only、audio-only、gap、零贡献 silence、两个异步音频起止、multi-element 音频、mute/solo、严格绑定、精确 PTS/VFR/B-frame/非零首 PTS、source revision、非方形 source PAR（含 0/90/180/270° 与横竖 canvas）、几何边界/超预算拒绝与取消恢复，以及失败时不填假帧/假静音。未来双视频 Transition 与效果必须先有正式 Program/Product 契约，不能以测试向量偷渡实现。
- 生产门覆盖 play/pause/resume、seek/scrub、edit/Undo/Redo、切标签/close、stale/ABA、取消后恢复、有界队列与缓存、完整受影响回归和旧路线删除扫描；正式 Workspace 用户操作使用现有 semantic Driver。Windows native import、provider 版本/hash、DLL/ABI、与未迁移 PyAV owner 共存及缺失时 typed 失败是实际切换前必过门。
- 同 fixture/hash、设备、cold/warm 与竞争条件观察 open/seek/decode、音频设备/underrun、copy/upload、panel/present interval、drop/rebuffer、CPU/GPU/内存峰值；应用回调/offscreen 不冒充正式 `movix` 物理窗口、声音、DPI/RHI 与持续流畅度证据。当前只要求 Windows 验证，跨平台接口不等于其它平台已支持。

### 27.5 首个生产闭环（集成未完成，不得合并或发布）

**2026-11-05 最终集成复审结论（标题保留历史锚点；本节当前状态以此结论为准）**：

- **首个生产里程碑已关闭**。正式 Workspace Program Preview 仍由唯一 owner 链执行；已交付的多轨视频与 0..N 独立音频求值/执行、硬切/Cross Dissolve/Fade、mute/solo 与共享混音、Caption/Title/Graphics/动态贴纸合成、Transform/Opacity、效果栈、基础校色/LUT、恒定正向变速与定格、Save/Reopen 和真实 PyAV Export 在同一 Program 语义下一致；Preview 草稿不进入 Save/history/Recovery/Export；transport/生命周期、generation/stale/latest-wins、切标签/close 与互斥规则按既有契约验证；正式 Workspace 只消费唯一 native 视频/音频执行器与共享 compositor，未发现旧路线、双 owner 或静默 fallback。
- **本轮确认并修复两处既有集成缺陷（未改变 owner 或持久 schema）**：转场标注层与转场句柄取样曾绕过 Clip `time_map`（2× Clip 的 Cross Dissolve/Fade 层与句柄证明按 1× 源偏移取样，Preview 与 Export 一致地显示错误源帧）；`ProgramInstantAudio.source_time` 也忽略 `speed`，与 range/window 映射不一致。修复统一为 Core `clip_source_offset` 映射，`ProgramVideoLayer`（含 `transition_id`/`mix_weight`/`fade_color`）携带 `speed`/`hold`，`ProgramInstantAudio` 使用同一映射；回归见 `tests/program/test_program_time_map.py`、`tests/app/test_transition_admission.py`、`tests/app/test_preview_audio.py`、`tests/export/test_time_map_export_backend.py`。
- **严格物理 present 门的处置**：[ADR-0011 `Stage qualification`](../adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29) 已把固定 Preview 矩形区域级可见更新 cadence 作为首个里程碑的最小物理播放子门，并延期可归属 Preview 的严格 present interval；本轮复审确认该阶段限定仍有效，**严格 present 不属于首个里程碑关闭的必要门**，仍 `DEFERRED`，仅在出现 Preview 可归属 present/surface 测量或等价物时按 ADR 重开条件重开。本轮在无用户目视确认的会话中未重测物理代理、声音、DPI 或性能；最新 GUI 项采用真实 Workspace 语义 Driver、真实 native/音频 backend 与真实 PyAV Export 自动验收，不沿用旧人工确认，物理项保留在累计清单。
- **关闭范围边界**：这不等于完整 §27.1/§27.2 全链路执行器、完整 Preview 产品、严格 present/性能门、跨平台或发布资格；后续范围仍见本节末尾。

> 2026-09 集成中间态（历史记录；当前状态以上方结论为准）：原分支 `integration/preview-engine` 当时为集成中间态：视频物理执行已从 PyAV `PreviewVideoSession` 原子切换到 `movix._native` 的本地 Rust session；`movix.program` 已编译并由 Preview 真实消费有界、不可变的 Program 执行窗口；视频 session 复用、latest-wins 任务与同源 speculative 缓存/promotion 已迁入 Rust `NativeVideoExecutor`。该执行器已直接消费窗口视频贡献与精确样本需求，并在 Rust 内生成可选 0..1 视频贡献的最终画面（Core `VideoDisplayTransform` + `ProgramCanvasIntent` fit/center/black 画布构图）；Preview 音频的工作队列/latest-wins/取消/结果接受也已由 Rust `NativeAudioExecutor` 直接消费窗口的独立有序 0..N 音频贡献，共享 DSP 执行已由 Rust `NativeAudioMixer` 拥有，Qt 设备仍由 Qt 持有，多视频/Transition/Effect 合成仍未在 Rust 内执行。

按 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 与 §27.3，首个生产里程碑必须由正式 Workspace Program Preview 消费，并以“可选视频 + 0..N 独立音频”为回归基线；长期全链路执行器是后续目标。为避免把长期目标当作当前实施范围，本节的关闭条件按下述三类分开记录，**首个里程碑完成不等于完整 §27、整个 Preview/Product 或发布完成**：

- **已接入正式 Workspace 的首个里程碑能力**：Program 唯一解释者与不可变执行窗口编译；Rust `NativeVideoExecutor` 直接消费窗口视频贡献与精确需求，拥有 session 复用/latest-wins/同源 speculative 与跨源切点预热，并生成可选 0..1 视频贡献的最终 canvas 画面；Rust `NativeAudioExecutor` 拥有 Preview 音频 work 队列/latest-wins/取消/结果接受；Rust `NativeAudioMixer` 是 Preview/Export 共享 decode/resample/mix owner；`AVPreviewCoordinator` 仍是唯一 transport/master clock/generation/buffer owner；Qt `QAudioSink` 仍是唯一音频设备 owner。生产调用链与逐条证据见下。音频 decode/DSP 原子迁移已落地；它超出首个里程碑的最小允许范围（§27.3 允许首版保留既有音频 owner），但不改变 owner 不变量。
- **首个里程碑关闭条件与实际状态**：首个里程碑已由正式 Workspace Program Preview 真实消费，并按 §27.3 保留“可选视频 + 0..N 独立音频”基线；2026-11-05 最终集成复审已关闭首个里程碑（见本节开头结论）。以下自动与历史证据仍按当前证据状态保留。
- **后续范围（不属于首个里程碑）**：见下“后续范围（不属于首个里程碑）”。

**已落地**：同批删除旧 PyAV 视频 session 实现、旧测试 oracle 与临时入口，不存在双 decoder、shadow scheduler 或 fallback。`movix.program` 在现有 `ProgramEvaluationSuccess` 之上编译半开、有界的不可变执行窗口（`compile_program_execution_window`，§28），窗口携带有序视频层集合（每层含 identity、精确 sample、`source_range`、`ClipTransform`、`opacity`、`blend_mode`）与独立有序 0..N 音频贡献、精确 source range、严格 binding 与 per-asset media observation revision；`movix.app` 只把窗口贡献映射到 `VideoDecoderPort`/`AudioDecoderPort`，不再逐点解释 `ProgramSegment`。`AVPreviewCoordinator` 用有界窗口服务当前视频、同源 lookahead 与音频 high-watermark 填充：窗口左边界由真实播放位置决定（`position - frame`），前方音频 cursor 只能扩展右边界以包含该 cursor，不能排除当前视频或对 cursor 重复叠加 high-watermark；稳定播放逐帧复用同一窗口，仅当 `position + max(high_watermark, 单帧时长)` 接近窗口末端时才编译下一半开窗口，窗口范围不随播放长度无界增长，音视频交错查询不振荡；seek/scrub/retry/refresh 使旧窗口失效。视频需求的 `source_revision` 来自真实 media observation chain 的 per-asset revision，不再取 Project revision；speculative 预取只在 worker 有界私有单槽携带 demand 身份与有效性，只有逐值匹配且仍有效的新权威需求才能以新 serial 提升，取消/替换/关闭后的迟到完成不得提升。native session 把可跨线程翻转的 cancel token 安装为真实 FFmpeg format context 的 I/O interrupt callback（callback 只读原子值、不取 GIL）；**已验证**预置取消、worker 谓词在真实长 GOP 扫描检查点取消、取消后精确 PTS 恢复，以及 cancel/supersede/close 后 worker 有界回收（`close()` 仍保留超时 detach 路径）。**未直接验证**（已知限制，见下“已知限制与证据边界”，不作为合入阻塞）：`av_read_frame`/`av_seek_frame` 已阻塞于 OS I/O 后翻转 flag 的中断时延；`avformat_open_input`/`find_stream_info` 在 callback 安装前执行，阻塞打开不可中断。

生产调用链：

```text
canonical ProgramEvaluationSuccess          movix.program（不变）
        ↓
compile_program_execution_window            movix.program：半开有界窗口，
        ↓                                   可选视频 + 独立有序 0..N 音频贡献
_ProgramPreviewProjection                    movix.app：只把窗口贡献映射为
        ↓                                   当前视频/同源 lookahead/音频需求
        ↓
AVPreviewCoordinator                         Python：transport / audio master / generation /
        ↓                                    deadline / drop / rebuffer / EOS / 有界 buffer
VideoDecoderPort.request/prefetch/cancel/close
        ↓
_PreviewVideoDecodeThread                    Qt：线程桥接、纯值编码（encode_native_video_*）、
        ↓                                    RGB24→QImage、最终 stale 结果防线
NativeVideoExecutor                          Rust movix._native：直接消费 NativeExecutionWindowVideo
        ↓                                    与精确样本需求；session 复用（预算2）/latest-wins
        ↓                                    权威任务/单槽同源 speculative + 逐值 promotion/取消/
        ↓                                    最终画面生成（Core display transform + ProgramCanvasIntent fit/center/black）
NativeVideoSourceSession                     物理 open/严格 binding/精确 PTS/
                                             顺序窗口/raw lookahead/取消/回收/计数
        ────────────────────────────────────  音频（同一 AVPreviewCoordinator）
AudioDecoderPort.request/cancel/close
        ↓
_PreviewAudioDecodeThread                    Qt：线程桥接；只等待 Rust 选中的 work item、
        ↓                                    执行共享 DSP 并转发 Rust 接受的结果
NativeAudioExecutor                          Rust movix._native：直接消费 NativeAudioDemand 的
        ↓                                    有序 0..N 音频贡献；work 队列/latest-wins/
        ↓                                    generation cancel/结果接受
movix.media.decode_and_mix_audio             movix.media：唯一共享编排入口（无DSP算术）
        ↓
NativeAudioMixer                             Rust movix._native：唯一 decode/resample/mix owner；
        ↓                                    movix.media 只保留纯值 DTO 与薄适配器
QtAudioDeviceAdapter                         Qt：唯一 QAudioSink 设备 owner 与 processed-duration
                                             master observation 来源
```

保持不变的 owner：`movix.program` 仍是唯一 Program 解释者；`AVPreviewCoordinator` 仍是唯一 transport/master clock/generation/有界 buffer owner；共享音频 decode/resample/mix 的唯一执行 owner 现为 Rust `movix._native.NativeAudioMixer`（`native/movix_native/src/audio.rs`），`movix.media` 保留纯值 DTO 与薄适配器，Qt 音频设备仍是唯一设备 owner，视频硬切不重选、不静音、不重启音频时钟；`movix.ui.qt` 仍只拥有 worker/线程桥接、request serial 接受权、QImage 转换与窗口生命周期。Rust `NativeVideoExecutor` 拥有视频 source session 复用、latest-wins 权威任务、单槽同源 speculative 缓存与逐值 promotion、取消，以及可选 0..1 视频贡献的最终画面生成（Core `VideoDisplayTransform`）；它不接受权威需求选择，面板交付接受仍由 Qt worker 的 serial 与 live-request 判定。Rust `NativeAudioExecutor` 拥有音频 work 队列、latest-wins、generation 取消与结果接受；`_PreviewAudioDecodeThread` 只是执行循环，没有自己的队列、latest-wins 规则或调度/接受决策，只在投递边界向该 owner 复核身份，因此不是第二个调度 authority。

**已建立**：`movix.program` 编译不可变、有界的执行窗口，逐项记录规范贡献/source range/严格 binding/media observation revision/Program·project revision，并由正式 Workspace Program Preview 真实消费；Preview 不再逐点解释 `ProgramSegment` 来决定视频与音频贡献。视频执行已建立跨语言 ExecutionWindow video port，由 Rust `NativeVideoExecutor` 直接接收窗口视频贡献（`NativeExecutionWindowVideo`）与精确样本需求（`NativeVideoDemand`），在 Rust 内完成当前视频贡献的有界调度，删除了逐个从 PreviewRequest 重新组装 Rust 需求的重复语义；Qt worker 仅保留纯值编码、线程桥接、RGB24→QImage 与最终 stale 结果防线。Rust executor 在解码结果入槽/交付前应用 Core `VideoDisplayTransform`（先水平镜像、再顺时针旋转）并按窗口 `ProgramCanvasIntent` 的精确有理数 fit/center/black 公式（含 90/270° display extent 交换与非方形 source/canvas PAR，仅在取样边界舍入）生成 canvas 显示帧，因此交付的已是可选 0..1 视频贡献的最终 canvas 画面；Qt 不再解释或重做 display transform 或第二次节目 fit。规范取帧仍由 Program 拥有，Rust 不维护第二套 conform 算法。

**共享 compositor 与源 PAR 几何一致性（2026-09-30，接管本段早期单层 fit 描述）**：Preview 与 Export 同批调用 `movix.media` 唯一共享 compositor（`compose_program_canvas_layers`），层序与逐层参数来自 Program，默认原尺寸居中/裁切由 `ClipTransform`（默认 identity）表达，不再有自动 fit。source PAR 是 admission 取得的物理源事实，在源显示矩形（§6.4）中只作用于旋转前原始水平轴一次；Preview 把已接受 source pixel aspect 放入每层 demand 身份，native 在 display transform 后按共享 compositor 几何取样；Export backend 读取 bound stream 的 sample aspect ratio，经同一 compositor 后再 `setsar=1` 归一到已接受的 square `OutputColorContract`。真实验证的 source PAR 范围为 `1/16`–`16`（含 0/90/180/270° 与横竖 canvas）；超出范围或不可表示的几何返回 typed failure，不猜测、不静默降级。非 1:1 Program Canvas PAR 仍只由 Preview 支持，Export plan 层继续以 `export_preset_unsupported` 拒绝。

**独立音频执行调度（2026-09-25）**：Preview 音频的**任务选择、队列、latest-wins、取消与结果接受**已从 Python `PyAVAudioDecoderAdapter` 的 `_latest_identity`/`QThreadPool` 迁入 Rust `NativeAudioExecutor`，同批删除该 Python/Qt 调度路径，不存在 shadow scheduler、第二 mixer 或双解码 fallback。`movix.app` 仍把窗口音频贡献映射为 `AudioDecodeRequest`；`PyAVAudioDecoderAdapter` 把它编码为纯值 `NativeAudioDemand`（消费者 `AudioOutputSpec`、精确 Timeline range、按 Program 规范顺序的 0..N 项 `NativeAudioContribution`），由 `NativeAudioExecutor` 拥有 work 队列与接受身份。`_PreviewAudioDecodeThread` 只等待 Rust 选中的 work item、调用既有共享 `movix.media.decode_and_mix_audio` 入口完成该 work item（当时 DSP 算术仍在 `movix.media`）、并把 Rust 接受的结果转发为既有 `PCMBuffered`/`PlaybackError`/`worker_finished`；它没有自己的队列、latest-wins 或接受权。一次提交替换 queued/in-flight work（serial 严格递增，A→B→A 即使值相同也 stale），`cancel(generation)` 一次性使当前 generation 的 work 与接受身份失效并协作中止在途 decode（coordinator 在 pause/rebuffer 后会以同一 generation 重新提交，该新提交仍有效），`close()` 释放阻塞的 `acquire_work` 后有界回收。共享 `movix.media` mixer 编排入口与 Qt `QtAudioDeviceAdapter`（唯一设备与 processed-duration master 来源）当时保持不变（DSP 执行 owner 随后由下一条 2026-09-26 记录切换到 Rust `NativeAudioMixer`），Export 的离线调度不受影响；音频-only/video-only/0..N/零贡献静音/mute·solo/绝对 sample grid/device epoch/seek·close/EOS 语义由既有 coordinator 与共享 mixer 保持。

**投递边界复核（2026-09-26）**：Rust `NativeAudioExecutor` 仍是唯一调度与有效任务身份 owner。worker 完成 `finish(serial)` 接受后，其结果仍可能排队等待 Qt 事件循环，而协调器的 cancel/supersede/close 在此期间到达；因此 PCM、`PlaybackError` 与 `worker_finished` 现在携带调度 serial 进入排队投递，`PyAVAudioDecoderAdapter` 在真正转发给 coordinator 的边界再次向 `NativeAudioExecutor.is_current(serial)` 复核身份，取消/替换/关闭后已排队的旧结果零投递。该复核不选择、排队或调度任何工作，不构成第二调度器，也不改变 `PlaybackError` 的公共形态（不新增 `request_id`）。demand 编码或 native 初始化失败不会产生 Rust 任务身份：适配器先撤销旧 generation 的当前接受权，再以自身 request serial 作为该 typed failure 的接受边界；同 generation 的 cancel/replace/close 同样使其失效。native 不可用仍沿既有 `media_dependency_missing` typed failure，不 fallback。

**跨源硬切切点预热（2026-09-24）**：`_ProgramPreviewProjection.resolve_video_cut_prewarm` 仅对与当前贡献**直接相邻**（`next.start == current.end`）且窗口已覆盖的下一视频贡献评估切点精确样本；V1→gap→V2、EOS、缺 revision/binding、窗口尚未覆盖切点均返回 `None`，不跨 gap、不猜。`AVPreviewCoordinator` 经 `VideoDecoderPort.prewarm` 发出有界 best-effort 需求，`prewarm(None)` 显式清除。Rust `NativeVideoExecutor` 把 session 预算提升为2（权威/同源 + 跨源预热，LRU淘汰且不淘汰pinned权威source），按 authoritative > 同源lookahead > 跨源prewarm 的确定性优先级调度；**在途** speculative 解码在新权威需求到达时通过协作检查点让出（保留有效切点目标并重入队恢复），不让旧预热独占单worker至完整扫描结束，且不影响更新generation的权威任务。完成结果在**同一状态锁边界**内校验 token/generation-floor/当前 demand 后才入槽，`prewarm(None)`/替换/取消/close 后先前在途结果不得重新入槽或 promotion；已完成且逐值匹配的槽在 `submit` 同一锁内建立新权威身份后立即提升，由 bridge 在 request 调用内交付正确帧与完成，不额外等待 worker/Qt 事件轮次；因此 `A+B → A` 的完整新帧已准备好时直接发布 `FRAME`，不先发布虚假的 `LOADING`。若提交时尚未完成，`prune_slots` 仍保护匹配 pending authoritative 的完成槽，`next_work` 在同一锁内完成「取权威 + promotion 查找」；清除旧切点目标不会撤销已归权威所有的帧。保留至多2帧、`96 MiB`/帧、`192 MiB` 总计的有界 speculative 缓存；promotion 要求完整 `VideoDemand` 逐值匹配（session 复用按物理 `SourceIdentity`，两套规则不合并），promotion 后仅保留 pinned source 与在途 speculative 目标，切后旧 session 及时释放。切点预热不重选/静音/重启独立音频 clock。Windows offscreen A/B（同 fixture/机器，3 次）显示 `video_prewarms=1`、`prewarm_promotions=1`、切点邻域 `submit_to_accept`/`loading_gap` p95 改善（p50 有波动）；物理 present 与声音仍以正式 `movix` 人工验收为准。

**音频 decode/DSP owner 切换（2026-09-26）**：Preview 与 Export 共同消费的唯一音频 decode/resample/mix 执行已从 PyAV/Python 原子迁移到 Rust `movix._native.NativeAudioMixer`（`native/movix_native/src/audio.rs`）。`movix.media.playback_audio.decode_audio_with_pyav` 与 `movix.media.audio_mix.mix_pcm_payloads` 保留同名公共入口，但只映射到 native `decode_segment`/`mix_pcm_payloads`，不再包含 PyAV audio decode 或 Python mix 算术；`decode_and_mix_audio` 仍是共享编排入口。Rust decoder 严格选流、校验冻结首 PTS/sample rate、按 `Q_R(t)` 绝对 grid 与 §7 phase 重基（`swr_next_pts` 延时补偿与 libavfilter `aresample` 对齐）并按 block 切分；seek 到含 preroll 的 decode 窗口起点，使分片 decode 与连续 decode 字节一致。`PyAVAudioDecoderAdapter`（Preview 调度桥）与 Export PyAV backend 消费同一适配器；Rust `NativeAudioExecutor` 仍唯一拥有 Preview work 队列/latest-wins/cancel/结果接受，Qt `QAudioSink` 仍唯一拥有设备与 `processed_duration` master。Export H.264/AAC 编码、mux 与 profile/provider 政策未变。

**首个里程碑关闭条件与实际状态**：首个里程碑已由正式 Workspace Program Preview 真实消费，并按 §27.3 保留“可选视频 + 0..N 独立音频”基线；**2026-11-05 最终集成复审已关闭首个里程碑**（结论见本节开头）。下列 [§27.4](#274-验证与平台停止线) 与 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 的要求按当前证据状态分开记录；**存在验证要求不等于尚未通过，历史记录也不自动证明当前二进制**：

- **已验证且对应范围可复用**：
  - provider 版本/hash：由 [`native/env_manifest.json`](../../native/env_manifest.json) 固定（BtbN FFmpeg 8.1 LGPL shared，SHA-256 `92fabe2238defb168c0a65f7850398f9dd5dd69cac82a78ab25fa5c5ceb45c97`），`tools/native/check_native_env.py` 可随时复验；[`native/README.md`](../../native/README.md) 记录 2026-09-24 provenance。
  - 缺失时 typed 失败门：自动回归覆盖 `media_dependency_missing` 与启动前 `BLOCKED`（`tests/media/test_preview_video_session.py`、`tests/media/test_real_probe.py`、`tests/ui/test_qt_media_import_review.py`、`tests/media/test_independent_audio_product_fixtures.py`）。
  - 语言无关向量与生产门自动部分：`contract_exact` 向量、semantic Driver 生产门（play/pause/resume、seek/scrub、edit/Undo/Redo、切标签/close、stale/ABA、取消后恢复、有界队列/缓存）与旧路线删除扫描均有已登记自动证据；尚未注入覆盖的错误矩阵由 [Audio Contract §15.4](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md#154-仍依赖具体-resampler-的属性与证据缺口) 等 owner 拥有。
  - 2026-11-05 最终集成复审自动证据：Program/Preview/Export 同一语义的聚焦回归入口为 `tests/program`、`tests/app`、`tests/media`、`tests/preflight`、`tests/export`、`tests/core`、`tests/editing` 及 Preview/transport/transition 语义 Driver 与 teardown 用例；本轮修复的转场变速/句柄映射与 Program instant 音频映射回归见 [Clip 时间映射契约](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md)。
- **当前构建/环境已核验（2026-09-28，HEAD `0c016d8`）**：`python tools/native/check_native_env.py --json` 退出 0（rustup 1.98.1 / MSVC vcvars / BtbN FFmpeg 8.1 provider / libclang）；用 `tools/native/build_native.py --release` 对 clean 的当前 native 源码强制重编并安装 `.pyd`（`cargo test` 106 passed），随后在新进程经生产 loader `movix.media._native.load_native_module()` 导入成功并与 PyAV 17.1.0（libavcodec 62.28.101）共存。命令、退出码与证据边界见 [hard-cut smoke](../../test/人工smoke/2026-09-24-preview-hard-cut.md#本轮-native-重建与-windows-正式入口复验2026-09-28)。
- **正式入口物理 console 验证（2026-09-28，用户经正式 `movix` 确认）**：Canvas 横竖/PAR/旋转/镜像、Canvas 编辑·Undo/Redo·Save/Reopen、Preview/Export canvas 构图一致性与非 1:1 Canvas PAR 的 `export_preset_unsupported` 拒绝、双源硬切、A1+A2 连续声音、audio-only/video-only、gap/EOS、play/pause/resume·seek/scrub·编辑刷新·标签切换·Close/Exit，以及 changed media 的 Recheck/撤销/Strict Replace 恢复均通过；确认基于当前 HEAD `0c016d8` + 本轮重建的 native 二进制。逐项清单与证据边界见 [hard-cut smoke](../../test/人工smoke/2026-09-24-preview-hard-cut.md#累计人工验收清单)。
- **物理性能门证据部分补齐、门本身仍未关闭（ADR-0011 `Status` 与 `Ownership And Cutover`；§27.4）**：2026-09-25 的 [preview_workspace_baseline](../../tools/perf/preview_workspace_baseline/README.md) 的单机物理 console 应用级基线（原始报告 `tests/.tmp/preview-perf-physical-baseline/`，代码态 `3aaca4f`，2026-09-25，`offscreen=false`），覆盖 worker→Qt accept、app late-drop/rebuffer、audio underrun、CPU/RSS/threads 与 paint cadence 代理（`coverage.not_measured` 明确未含 session open/seek/decode 等 Rust 内部阶段）；2026-09-28 已对当前 HEAD `0c016d8` 的**正式 `movix`** 用官方 PresentMon 2.6.0 采集目标 PID 捕获的 DXGI swapchain present interval，并用 PDH/psutil 采集 GPU engine 与进程 CPU/RSS 峰值；同日返修进一步确认该 swapchain 属于 Timeline `QQuickView` 子窗口表面，本次配置下未取得可归属 Preview 的呈现事件（2026-09-29 一次非提权正式 `movix` 播放采样：Win32k `DirtyRectUpdate`/`ModifyRgn` 与 Dwm-Core `SCHEDULE_PRESENTHISTORYTOKEN_GDI` 共享 movix 窗口逻辑表面，但稳态脏区为整窗、无法分离 Preview 子区域，且缺 `hLogicalSurface`↔`surfaceLuid` 桥接；同日区域像素采样代理试采显示 Preview 区域可见更新 ~24/s（25fps 素材）且可与静止对照区分，属有界采样代理、非 present interval，其测量含义已由本阶段产品雏形接受（见下“Preview 区域级可见更新 cadence（本阶段接受，2026-09-29）”）；工具见 [etw_composition_attribution](../../tools/perf/etw_composition_attribution/README.md) 与 [preview_pixel_proxy](../../tools/perf/preview_pixel_proxy/README.md)，证据 `tests/tools/preview_present_attribution/preview_pixel_proxy_2026-09-29.json`），故“Preview 物理 present interval 已补齐”不成立。较旧描述“GPU 利用率峰值未测得”已作废；present interval 对 Preview 仍未测得。实现、数值、测量层与仍未覆盖项见 [hard-cut smoke §物理性能门](../../test/人工smoke/2026-09-24-preview-hard-cut.md#物理性能门已有证据与最小剩余工作2026-09-28)。**

**Preview 区域级可见更新 cadence（本阶段接受，2026-09-29）**：[ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 的严格物理门（`Status` 与 `Ownership And Cutover`）要求 present interval，而当前 Qt raster Preview 路径在本次配置下无法取得可归属的 present 事件。本阶段产品雏形因此显式接受**固定 Preview 屏幕矩形的区域级可见像素更新 cadence**作为其**最小 Preview 物理播放证据**，并保留严格 surface/present/scanout 研究为后续项。阶段限定的 gate 含义（哪些部分已履行、哪些延期、重开条件，以及首个里程碑与合入 `main` 的区别）由 [ADR-0011 `Stage qualification`](../adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29) 拥有；本节只定义该代理的测量语义：

- **测量含义**：通过正式 `movix` 窗口的固定 Preview 屏幕矩形采样（GDI 屏幕回读 + 缩小后的像素签名），统计相邻采样之间的可见像素变化，并以静止 Preview 与 Media 面板作为对照，证明 Preview 播放期间产生持续的区域级可见变化。工具、语义、输出字段与正式采样 runbook 见 [`tools/perf/preview_pixel_proxy/`](../../tools/perf/preview_pixel_proxy/README.md)；2026-09-29 四轮试采的蒸馏证据见 `tests/tools/preview_present_attribution/preview_pixel_proxy_2026-09-29.json`，工具复算见 `tests/tools/preview_present_attribution/preview_pixel_proxy_reanalysis_2026-09-29.json`。
- **边界**：该代理**不是**应用内部 frame counter、DXGI/DWM present interval、DWM surface 专属呈现 interval、外部光学 scanout，不能证明像素相同但重复提交的帧、每一视频帧对应一次可见变化、绝对显示刷新率或端到端延迟；不得称为 Preview present interval / Preview FPS / DWM cadence / optical scanout / 严格 frame delivery guarantee。相邻像素签名相同只表示采样像素未变化，不表示没有提交。
- **正式结果（2026-09-29，正式 `movix` 入口，HEAD `723028d`）**：用正式工具 `sample.py` 对任务本地 1080p25 long-GOP 副本执行 3 轮“静止约 3s → 一次真实 Play → 连续播放 22s”短采：播放期 Preview 固定矩形可见变化 17.7–21.3 次/秒（p50 43–49ms），静止 Preview 全程 0 变化，run1/run2 的 Media 对照全程 0 变化（run3 只采 Preview、未采对照），无采样失败。蒸馏证据 `tests/tools/preview_present_attribution/preview_pixel_proxy_formal_2026-09-29.json`；方法与逐轮结果见 [hard-cut smoke](../../test/人工smoke/2026-09-24-preview-hard-cut.md#2026-09-29-正式短采执行本收尾轮head-723028d)。该代理对内容与运行条件敏感，均值低于 `4e0d9f7` 试采（23.3–24.2/s）而中位接近，**证据不足以归因产品丢帧**，也不自动等于 25fps 达标。
- **人工证据复用与真正剩余项**：agent 执行了正式入口短采并程序化读取像素，但未独立目视画面或听取声音。功能视听证据（真实画面、声音、主观 A/V sync）**复用**用户 2026-09-28 对正式 `movix` 的确认：核对 `0c016d8`→`723028d` 之间 Preview 执行代码与 `native/` 均未变、运行 native 二进制同为 SHA-256 `725574…`、机器/显示器/DPI/默认音频设备一致，intervening commits 仅 Media import/panel；故未受影响的功能视听证据不再列为必须重做。本轮短采 fixture 为 video-only，不新增声音/A-V sync 断言。**真正剩余项**只有严格 Preview present/surface cadence 证据（重开条件见 [ADR-0011 `Stage qualification`](../adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29)）；SSH/offscreen/截图/测试 harness 不能替代。
- **不新增门**：本阶段不新增数值 SLA，也不把试采的约 24/s 自动解释为“25fps 达标”。是否满足当前产品门，须结合正式入口观察、播放完整性、声音与 A/V sync 一并复审。
- **任务完成 vs 统一集成资格**：本节只完成 Preview 本地采集收尾；Diagnostics 全量失败与完整 Media 验收不在本任务范围，但**不因此预先免除统一集成门**。2026-09-29 当时父线保持“集成未完成，不得合并或发布”；**2026-11-05 最终集成复审已通过并关闭首个里程碑**（见本节开头），严格 present 仍按 ADR-0011 延期。

因此**首个里程碑在 2026-09-29 当时尚未关闭**：C01–C06 与 C07 已观察项目的功能验收已完成，ADR-0011 物理门此前缺失的 GPU 峰值证据已由 2026-09-28 正式采样补齐；present interval 事件已采集，但捕获到的 DXGI swapchain 经返修归属为 Timeline `QQuickView` 子窗口表面，Preview 呈现仍缺物理 present 证据（返修清洁段只给出 Timeline 表面 p50≈38ms），本阶段接受的区域级可见更新 cadence 代理的形式短采已于 2026-09-29 在正式入口执行（见上），但严格 present/surface/scanout 证据仍待后续研究，须在最终复审显式评估，且最终集成复审未完成；Qt `QAudioSink` 设备/transport 迁移与多视频/Transition/Effect compositor 属后续范围，**不是**当前合入前置。**2026-11-05 最终集成复审已显式评估并关闭首个里程碑**（见本节开头），严格 present 仍按 ADR-0011 重开条件 `DEFERRED`。

**已知限制与证据边界（不新增关闭门、不弱化既有契约）**：以下为已接受的物理层边界，不作为合入或里程碑关闭的阻塞条件，也不得据此新增“打开中断”实施任务：

- `av_read_frame`/`av_seek_frame` 已阻塞于 OS I/O 后再翻转 cancel flag 的中断时延未直接测得。FFmpeg 中断回调与 Movix 协作检查点是两条取消机制；现有测试不能确定在途阻塞 I/O 场景由回调还是后续协作检查点响应取消，因此不声称已验证该场景的中断时延。
- `avformat_open_input`/`find_stream_info` 在 callback 安装前执行，callback 安装前打开的阻塞不可中断。
- `close()` 保留有界等待与超时 detach，不能承诺所有阻塞情形都在 join bound 内立即回收。

有效契约要求保持不变：协作取消、旧结果接受权撤销、取消后精确 PTS 恢复与关闭安全性仍须验证（§27.3；已验证预置取消、长 GOP 扫描检查点取消与精确 PTS 恢复，`close()` 的超时 detach 是已登记的有界回收路径）。只有当现有限制确实违反有效契约时才新增门，且须指出具体条款与触发证据。证据边界见 [`native/README.md` 的 Cancellation evidence boundary](../../native/README.md#cancellation-evidence-boundary)。

累计人工验收清单与当前状态见 [hard-cut smoke](../../test/人工smoke/2026-09-24-preview-hard-cut.md#累计人工验收清单)。

### 27.6 会话级 monitor parameter draft（2026-10-28 交付）

Program Preview 允许显示尚未提交的参数草稿，用于拖动/离散步进时的实时反馈。owner 与规则由
[Effects Contract §7.4](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#74-会话级-monitor-parameter-draft2026-10-28-交付)
与 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 拥有，本节的 Preview 侧边界是：

- **唯一持有者**：`movix.app.monitor_draft` 提供 closed 值类型集（视频 Clip 参数、图形对象、音频电平，
  三者互斥），每个标签的 `AVPreviewCoordinator` 通过唯一入口 `set_monitor_draft(draft | None)`
  持有至多一个 live draft；`movix.ui.qt._WorkspacePreviewRuntime.set_monitor_draft` 是 Qt 侧唯一转发入口。
  不存在第二草稿状态、按 surface 缓存或 UI 直接改写 demand 的路径。
- **应用点**：draft 在 `_ProgramPreviewProjection` 内替换 Program 贡献值后再派生
  `PreviewLayerRequest` / `ResolvedPreviewAudioContent`，所以层/sample 一致性校验、generation/stale
  接受权、lookahead/cut-prewarm 判定、音频 decode/mix 与 meter 全部沿用同一条路径；草稿变化是一次
  正常 refresh，不新增 transport、decoder、mixer 或合成入口。
- **有界合并调度**：Workspace 只保留一个合并槽与一个窗口（120 ms）。首次变化开启窗口，后续变化只
  替换待处理候选，最新候选最迟在窗口开启后一个窗口内被消费；因此持续拖动时监视器/共享 mix 按窗口
  节奏收到草稿，不会因输入不断到来而无限延后，也不做无界逐事件渲染。取消（`None`）立即消费。
- **清除只作用于自己的草稿**：各面板只在确实发布过草稿后才发布清除，普通重投影或别的面板的生命
  周期通知不会冲刷当前待处理候选（否则一个外来清除会把别人的最新候选提前消费掉）。
- **接受权**：取消、目标或选择变化、project revision 变化、拒绝与切/关标签都清除草稿，迟到结果不得
  复活；关闭标签后 coordinator 关闭即丢弃。Export 从不读取草稿，仍只消费已接受值与其冻结输入。
- **不变量**：草稿不进入 Project/history/dirty/revision、Save/Reopen、recovery 候选或 Export，
  也不改变 audio clock、mute/solo、声道映射或设备音量；同值草稿不改变画面，且不产生第二份同义参数。
  scopes 仍只测量实际交付的 Program frame（因此与监视器像素一致），不额外读取草稿状态。
- **证据边界**：真实 Workspace 语义 Driver + 真实媒体像素（
  `tests/ui/test_qt_monitor_draft_pixels.py`、`tests/ui/test_qt_monitor_draft_semantic.py`）、连续输入
  回归（`tests/ui/test_qt_monitor_draft_continuous.py`：无静置窗口时视频像素已变化、音频草稿已进入
  正式共享 mix 请求）与真实 PyAV decode + 共享 mixer 的 PCM 峰值比
  （`tests/ui/test_qt_monitor_audio_draft_pcm.py`）覆盖自动回归；offscreen 结果不代表物理 DPI、
  设备声音或严格 present。

**后续范围（不属于首个里程碑）**：§27.1/§27.2 的完整全链路执行器尚未建立，包含：

- Qt `QAudioSink` 设备边界与（如适用）transport owner 迁移；设备 owner 迁移时仍须同批切换全部 consumer、删除旧实现并更新契约，不得另建第二 mix 算法、双 decoder 或 fallback。
- 多视频/Transition/Effect compositor；需先有正式 Program/Product 契约，不能以测试向量偷渡实现。
- 单一 CPU 呈现路径之外的 GPU/硬解/零拷贝，以及 proxy/pre-render。

在此之前不得声称 §27 完成、不得把逐帧 RGB24/Python/QImage 形状登记为长期引擎边界，也不得把首个里程碑完成等同于整个 Preview/Product 或发布完成。

provider 与构建证据见 [`native/README.md`](../../native/README.md)：Windows 采用 BtbN `ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip`（SHA-256 `92fabe2238defb168c0a65f7850398f9dd5dd69cac82a78ab25fa5c5ceb45c97`，FFmpeg 8.1 LGPL shared），`ffmpeg-next`/`ffmpeg-sys-next` 8.1.0 与 `pyo3` 0.29.2；与 PyAV 17.1.0 的 FFmpeg 8.0 同主 ABI 共存。

本批仍为单一 CPU 呈现路径，不声称硬解或零拷贝。正式 `movix PATH_TO_PROJECT` 的可见窗口、物理声音、主观 A/V sync、DPI/RHI 呈现与功能交互已由用户于 2026-09-28 经物理 Windows console 确认通过（**不是** `DEFERRED`）；**尚未测量**的物理性能指标（Preview 帧呈现的物理 present——PresentMon/DXGI 在本次配置下只捕获到 Timeline `QQuickView` 表面且未取得可归属 Preview 的呈现事件、音频设备端物理延迟、外部光学 present、正式进程内部 drop/rebuffer 计数）见 §27.5 与 [hard-cut smoke](../../test/人工smoke/2026-09-24-preview-hard-cut.md#物理性能门已有证据与最小剩余工作2026-09-28)。offscreen/QTest 结果不替代物理设备证据，也不证明物理流畅度。

## 28. 4K 交互：最新 seek 优先、后台暂停与 GOP 帧缓存（2026-11-08 交付）

本轮把用户在 4K 长 GOP 素材上的交互路径补齐为：只在最新目标上工作、交互期间彻底让后台扫描让位、
返回已解码区域直接命中缓存。既有 generation/serial/request identity 与 stale delivery 规则一字不改，
也没有第二个 Preview decoder owner。

### 28.1 最新 seek 优先

`_WorkspacePreviewRuntime` 的 scrub 合并沿用既有设计（`_scrub_target`/`_scrub_pending_target`/
`_scrub_submitted_target`/`_scrub_seek_in_flight`/`_scrub_in_flight_generation`）：

- 连续拖动只保留最新 target；in-flight 期间的中间 target 被合并，不重放。
- 合并窗口为 `_SCRUB_COALESCE_FLUSH_MS = 50`（要求区间 50–80 ms），不是固定 `sleep` 同步；释放路径
  不受窗口延迟影响。
- 旧请求按 generation 在交付边界丢弃；运行中的旧 seek 不覆盖最新 target（既有 stale 规则）。
- 鼠标释放立即提交尚未提交的精确最终 target（不等待 flush 定时器）。
- 播放中进入 scrub 会暂停播放，释放后恢复播放意图；scrub/暂停/失败都零 Project 副作用。

### 28.2 交互期间的后台解码暂停

Preview 在 scrub（含 in-flight seek）与 `requested_playing` 时各持有一个
`movix.media.BackgroundDecodePause` token：

- 暂停是进程级引用计数，多标签同时交互时后台工作保持停住，最后一个释放才恢复。
- 释放点：scrub release、`_reset_scrub_coalescing`、播放停止/暂停、失焦暂停、`close` 与 teardown。
  关闭标签必然释放，不存在遗留 token 卡住全应用后台扫描。
- 暂停只让位：不关闭、不取消、不回绕 decoder，也不取消观察任务；释放后同一 decoder 从原位置继续。
- 可见 Timeline 格子与 Program Preview 本身不受暂停影响；`FULL_SCAN`、Timeline 预取与代表缩略图
  让位（详见 [Media Probe / Import §11](../media/MEDIA_PROBE_IMPORT_V0_1.md#11-preview-交互期间的-full_scan-让位2026-11-08-交付)）。

### 28.3 GOP 帧缓存

`movix.media.preview_video.PreviewFrameCache` 是 revision 绑定的运行时帧缓存：

- 键 = source identity + media revision + stream binding + presentation PTS + raster scale +
  `PREVIEW_DECODER_IMPLEMENTATION_VERSION`；命中前重新校验 revision。
- 旧 generation 的解码结果不得覆盖当前 demand；命中发放精确 PTS 的原始帧，不冒充「最近帧」。
- 单源上限 64 帧、全局 256 MiB、LRU 淘汰、关闭标签/owner 即释放；不进入 Project JSON、不改变 Export。
- 生产 consumer 是精确转场 handle 校验（`TransitionHandleOwner`，绑定 `TransitionMediaRevision`
  signature+baseline）；主 Program Preview 的逐层解码仍由唯一 Rust `NativeVideoExecutor` 拥有（暖会话 +
  原位 seek），本缓存不新建第二路线。
- 同机 4K 实测：冷精确 seek 中位 225 ms，命中后回到同区域中位 0.02 ms；24 次采样命中率 0.833（全分辨率
  4K 帧受 256 MiB 预算约束，逐源 64 帧上限先被字节预算先命中）。

### 28.4 解码后端能力

`movix.media.preview_capability` 记录唯一 Preview owner 的能力选择（软件/硬件、支持状态、原因、实测
帧耗时），供 Diagnostics 读取：Windows 4K H.264 实测含 RGB24 读回为软件 5.75 ms vs `d3d11va`
5.95 ms（speedup 0.966），因此继续保持软件；`MIN_HARDWARE_SPEEDUP = 1.10` 防止噪声驱动的切换。
硬解初始化失败只回退同一 owner 的软件能力，不阻塞 Preview，也不产生第二条产品路线。

### 28.5 证据

`tests/ui/test_qt_preview_scrub_coalescing_semantic.py`（窗口区间、方向反复变化、释放精确落地、
迟到结果丢弃、播放中 scrub 恢复）、`tests/ui/test_qt_preview_background_pause_semantic.py`、
`tests/media/test_preview_frame_cache.py`、`tests/app/test_transition_admission.py`、
`tests/app/test_clip_copy_admission.py`、`tests/media/test_preview_decode_capability.py`，
同机测量脚本 `tools/perf/preview_4k_interaction/main.py`。

### 28.6 运行时解码源、代理 provenance 与主 Preview GOP 帧缓存（2026-11-08 交付）

本轮把「已生成且已验证的代理媒体」真正接进 Preview 解码边界，并把主 Program Preview 的 GOP 帧缓存
放进唯一 Rust `NativeVideoExecutor`。不改变 Program 语义、transport、generation 规则或 Export。

**唯一运行时解码源 owner（`movix.app`）**：`RuntimeDecodeSourceResolver` 是
「这一层用原始媒体还是代理」的唯一裁决者。它只读 Project 事实、fresh media observation 与
`movix.media.ProxyMediaOwner`，输出 typed `RuntimeDecodeBinding`：

| 字段 | 语义 |
| --- | --- |
| `source_kind` | `original` / `proxy`（closed enum） |
| `path` | 该层实际解码的物理文件 |
| `original_asset_id` / `original_media_revision` | 工程侧 identity 与 revision identity（runtime digest，不落盘） |
| `decode_source_identity` | `original:<asset>:<revision>` 或 `proxy:<binding key>:<proxy revision>` |
| `container_stream_index` / `format_stream_id` / `stream_kind` | proxy 使用代理文件自己的流（单一视频流，索引 0） |
| `coded_raster` / `pixel_aspect_ratio` / `display_transform` | 该解码源的物理事实 |
| `proxy_binding_key` / `proxy_revision` / `proxy_spec` / `generator_version` | 代理 provenance |
| `decision` / `fallback_reason` | `proxy` / `original` / `original_fallback` 与 typed 原因 |

解码源还受**该标签、该 Asset 的 session-only 代理策略**约束（`movix.app.proxy_policy`）：
`auto`（默认）由导入预判与真实播放反馈决定是否申请代理，`force` 覆盖预判，`off` 让本标签的
Preview/Timeline demand 一律使用原始媒体（typed `proxy_disabled`），并撤销本标签的生成兴趣而不取消
其他标签共享的任务。策略、阈值与真实素材证据见
[优化计划 §19](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#19-通用代理触发策略2026-11-08-交付)。
模式切换经 `ProxyPolicyOwner` 的 listener 让本标签重新解析同一 demand（`refresh_decode_source`），
不新增 timer，也不改变 Program 语义。

代理成为解码源的必要条件（全部满足，缺一即回退原始）：原始 media revision 仍匹配；metadata 完整
（含 facts、generator、spec）；payload SHA-256 与 metadata 一致；代理自身 probe 成功且事实可证明等价；
所需 source 时间范围被代理覆盖；generator/spec 仍受支持。任一项失败都返回 ORIGINAL 并带 typed
`DecodeFallbackReason`（`proxy_unavailable`/`proxy_generating`/`proxy_failed`/`proxy_stale`/
`proxy_checksum_mismatch`/`proxy_facts_incompatible`/`proxy_spec_unsupported`/
`proxy_range_insufficient`/`proxy_no_directory`/`not_proxied`），Preview 不等待、不失败、不写 Project。
`suspender`/`resume` 不存在：回退只是另一次 `bind`。

**代理 provenance**：代理 metadata 记录原始 identity/revision、generator version、spec、presentation
起点与映射位移、duration、cadence mode、declared frame rate、frame count、display transform、PAR、
primaries/transfer/matrix/range、coded raster、proxy raster、文件大小、metadata checksum 与 payload
checksum。发布顺序固定为「临时 payload → close → 重新 probe（完整 cadence）→ 临时 metadata →
校验 metadata/probe/原始事实等价 → `os.replace` payload → `os.replace` metadata → READY」；任一失败
删除临时文件、返回 typed failure 并保留原始路径。coded raster、bitrate、codec、GOP 结构与一个编辑帧
范围内的尾部 frame count 允许不同；presentation 起点（允许 rebase 到资产原点，位移入 metadata）、
duration（≤1 帧）、PTS 单调性、time base、display transform、PAR、颜色解释与可消费时间范围必须一致。

**Preview 侧接线**：`_WorkspacePreviewRuntime` 把同一次 observation delivery 的
`AssetObservedMedia` 投影成 `DecodeStreamFacts`（原始 path、revision identity、coded raster、PAR、
display transform、颜色、cadence），交给 `PyAVVideoDecoderAdapter` →
`_PreviewVideoDecodeThread` → `encode_native_video_demand(..., decode_source_resolver=...,
decode_source_facts=...)`。`encode_native_video_layer` 只替换 `media_path`、stream binding 与
`decode_source_kind`；sample/PTS、Transform、effects、颜色、opacity、blend、mask、transition、audio
与 Export 一律不变。native `WindowVideoContribution.decode_source_kind` 进入 `SourceIdentity`，
因此 session 复用、speculative promotion 与帧缓存都不可能把代理帧用于原始层（或反向）。

**源切换生命周期**：resolver 的 `epoch` 只在「这一层的解码源决定发生变化」时递增（代理变 READY/STALE、
原始 revision 变化）。adapter 的重复请求判定含该 epoch，因此同一 Program demand 会在代理就绪后被重新提交；
旧 serial 的帧只在更新的 demand 已提交时才按 epoch 丢弃（`_is_stale_decode_source`），未替换前照常显示，
所以切换不闪黑、旧原始帧不会覆盖新代理帧。切换是纯运行时状态，不进 Project/history/dirty/revision。
原始媒体 revision 变化时 `note_original_revision` 立即 `invalidate()` 该文件的代理并使所有在途帧失效。

**主 Preview GOP 帧缓存（Rust）**：`GopFrameCache` 由唯一 `NativeVideoExecutor` worker 拥有。

- 键 = `SourceIdentity`（path、stream index、format stream id、binding kind、media revision、
  decode source kind）+ exact demanded source sample time + preview raster scale +
  `DECODER_IMPLEMENTATION_VERSION` + 解码颜色策略 identity；缺任一即为不同画面，没有「近似命中」。
- 命中直接返回当时解码出的 RGB24 字节（与 miss 路径逐字节一致），随后仍走同一共享合成器；
  不使用邻近帧冒充 exact PTS：选择规则（PTS ≤ target 中最大者、target 早于首帧取首帧）对同一文件是纯函数。
- 解码策略不变：同 GOP 顺序前进、目标在缓存中直接返回、跨 GOP 从最近关键帧 seek 恢复、latest request
  替换旧 request、取消/关闭/identity 变化协作退出；旧 generation 或已取消任务的解码结果不入缓存。
- 有界：单源最多 64 帧、全局默认 256 MiB、按字节优先淘汰、executor/session 释放即清空；标签关闭后不
  保留 native decoder 或缓存。命中/未命中/淘汰/拒绝/字节/帧数与 seek 次数进入既有诊断计数器
  （`gop_cache_hits`/`gop_cache_misses`/`gop_cache_evictions`/`gop_cache_refused`/`gop_cache_bytes`/
  `gop_cache_frames`/`seek_count`）。
- 复位规则：新任务开始前清掉上一轮遗留的 interrupt flag；只有在此之后到达的取消才能中断本轮工作
  （否则一次历史取消会静默吞掉新 demand 的帧）。

**证据**：`tests/media/test_proxy_media.py`（facts 写入、metadata 原子发布/损坏检测、等价性拒绝、
截断与配额）、`tests/app/test_runtime_decode_source.py`（代理选择、revision/checksum/facts/range/spec
回退、epoch 语义）、`tests/app/test_proxy_generation.py`（排队/进行中/READY/失败/取消/stale、单飞与上限）、
`tests/ui/test_qt_preview_proxy_source.py`（layer 解编码源、demand 回退、GOP cache 命中逐字节一致、
source kind/revision/scale 隔离、executor 关闭释放）、`tests/ui/test_qt_media_panel_proxy_status.py`、
`tests/export/test_export_original_source_with_proxy.py`、原生 `cargo test`（249 passed，含 8 个
GOP cache 用例）。

## 29. Accepted后继：Audio PCM supply 与设备写入线程（2026-11-09 交付）

`PM-REQ-059`–`PM-REQ-072` 的播放连续性要求在真实窗口下被验证过一次：纯视频 29.5 fps / p95 33 ms，
带音轨却掉到 12–15 fps 并反复 `audio_output_underrun`。归因确认旧实现把**设备喂数据**放在 GUI 线程上
（`QtAudioDeviceAdapter` 的 5 ms `QTimer` + 100 ms sink），present 工作一挤占就断粮。

- **线程与所有权（已验证的 Qt 事实）**：Qt 6.11 `QAudioSink` 的 pull 模式 `QIODevice.readData` 在 **GUI
  线程**回调（GUI 阻塞 400 ms 内 0 次回调），因此不可用于解耦；push 模式 `start()` 返回
  `QIODeviceRingBufferWriter`，其 `writeData` 只做 wait-free SPSC ring 追加（源码核对 v6.11.1）。实测由
  独立线程写入时，GUI 分别被 C++ sleep、Python 死循环占 GIL、事件洪泛各阻塞 1 s，`processedUSecs` 仍
  按 1000/1000/1000 ms 推进。
- **唯一链路**：解码 worker → `PcmSupply`（线程安全、按字节有界、校验 generation/`device_epoch`、绝对帧
  连续、幂等重复提交）→ `_PcmWriterThread`（唯一设备写入者）→ `QAudioSink` ring。GUI 不执行任何设备
  I/O；`AudioDevicePort.accepts_worker_pcm` 只告诉 coordinator“这一窗口已由 worker 供给”，其记账路径
  只校验不写。coordinator 生成的静音也进入 `PcmSupply`，覆盖时间线空隙和静音区间。
  确定性 fake device 返回 `False`，由调用方提交解码结果。
- **暂停与入队失败**：暂停保留当前 epoch 和 worker 已在途的窗口，允许其完成记账，恢复前停止发起
  新窗口。seek/reset 仍淘汰旧 epoch。有效 epoch 内的入队异常通过播放错误交付，worker 继续可用。
- **主时钟与缓冲语义不变**：master clock 仍是设备 `processedUSecs`；绝对网格、preroll/high/low/hard cap、
  BUFFERING/`audio_output_underrun`/epoch 重建规则不变。新增
  `AudioDevicePort.supplied_frames(device_epoch=...)`：worker 先行入队后，设备可能已消费 GUI 尚未记账的
  帧，时钟钳制改用 `max(记账帧, 设备供给帧)`，否则会伪造 `audio_clock_ahead_clamped` 与无谓 epoch 重建。
- **有界与回收**：supply 上限为 `max(750 ms, 6 × 请求缓冲)`；`reset()` 丢弃整代 PCM（seek/reset 后旧
  PCM 不外泄），`close()` 清空并使 writer 退出；`suspend/stop/close` 先 join writer 再动 sink，不累积线程。
- **实测（同机真实 4K/240.98 s + 原音轨，真实窗口，鼠标拖动，拖动后 4 s 窗口）**：推进由
  2.50/1.50/1.00 s（30/120/220 s）提升到 3.73/3.57/3.69 s；buffering 次数由 11/7/5 降到 0/2/2；
  `audio_output_underrun` 事件由每档 1 次降到 0；220 s epoch 重建由 5 次降到 3 次。sink 缓冲 250/400 ms
  对照后为 3.70/3.73 s、buffering 0–1；首版默认 100 ms 保持不变作为对照。
- **仍未解决（下一增量，需单独授权）**：带音轨稳态 cadence 仍约 13–15 fps。分项计时显示瓶颈不在音频
  供给，而在 GUI 线程同步执行视频 demand 编码/提交：`_issue_video_request` 13.7 ms/次、
  `_sync_video_lookahead` 11.5 ms/次（视频单独播放时两者走重复请求快路径，几乎不触发）。修它属于
  “视频请求提交边界”，不改变视频架构/owner；在授权前不得据此宣称 Preview 流畅度问题已关闭。
- **证据**：`tests/app/test_audio_supply.py`、`tests/ui/test_qt_audio_supply.py`（writer 供给、GUI 阻塞
  期间持续消费、reset 不泄漏旧 PCM、pause/close 有界回收）、`tests/ui/test_qt_audio_playback.py`、
  `tests/ui/test_qt_preview_first_audio.py`、`tests/ui/test_qt_preview_audio_seek_recovery.py`；
  真实素材测量脚本在 `tests/.tmp/audio-supply-decouple-20261109/`。

## 30. Accepted后继：视频 demand 提交边界与代理解析去重（2026-11-09 交付）

§29 记录的分项计时（`_issue_video_request` 13.7 ms/次、`_sync_video_lookahead` 11.5 ms/次）把瓶颈指向
GUI 线程同步执行的视频 demand 提交。分阶段测量确认了真实构成，并按结果分层修复。

- **分项归因（同机真实 4K/240.98 s + 原音轨，真实窗口，同一 4K 代理）**：一次 `encode_native_video_demand`
  约 3.1 ms，其中 `RuntimeDecodeSourceResolver.bind` 占 3.0 ms；`native.submit`、租赁、请求身份记账各
  ≤0.02 ms，`encode_native_video_layer`（PyO3 逐字段构造）0.07 ms。`bind` 内部：READY 代理
  **每次 demand 重新读取并 JSON 解析 metadata 文档并两次 sha256**（`ProxyMediaOwner.record`），
  `ProxyBinding.key` 与 `ProxyMetadata.proxy_revision` 每次读取都重新 `Path.resolve` + sha256，
  `note_original_revision` 每次重新解析路径。这些都是同一身份的重复派生，不是绑定验证强度要求。
- **代理/解析修复（不改变验证强度）**：`ProxyBinding.key`、`ProxyMetadata.proxy_revision` 在构造时派生一次；
  `ProxyMediaOwner` 为 READY 记录保存派生文件的 `(size, mtime_ns)` 身份，身份未变时直接返回已验证记录，
  任一文件身份变化仍回落到原有的完整读取 + metadata checksum + payload checksum + facts/range 校验；
  `RuntimeDecodeSourceResolver` 记忆化“一个 (路径拼写, revision, spec) 的 binding”与“一个路径拼写的规范化”；
  `mark_generating`/`mark_failed`/`invalidate` 丢弃对应身份。`bind` 由 3.1 ms 降到约 0.2 ms（15×），
  验证项与回退原因集合逐值不变。
- **提交边界**：GUI 线程只发布不可变 `PreviewRequest` 快照到一个**每 lane 至多一条**的 latest-wins 邮箱
  （authoritative demand / same-source lookahead / cut prewarm），`movix.ui.qt.real_media` 的 bridge 线程
  解析 decode source、构造 native demand 并提交给唯一 `NativeVideoExecutor`。邮箱在 publish 顺序上应用，
  应用前重新核对“这一 serial 仍是权威”；`cancel`/`close` 清空邮箱与已准备编码，旧 generation 的迟到快照
  不会覆盖新结果。native 侧新增 `run_next_timeout`（有界等待，交付仍由同一 condvar 立即唤醒）、`wake`
  （不改变任何 executor 状态）与 `drop_lookahead`（只丢弃同源 lookahead 目标与已完成的 slot）。
- **不重复编码，且保留既有交付保证**：bridge 保留“speculative demand 的已编码 native 值”，当且仅当
  权威 demand 的**完整身份**（编辑帧、generation、贡献栈、媒体 revision、raster scale、全部 demand 字段）
  与它逐值相等且 resolver `epoch` 未变时才复用；否则重新解析编码。因此
  - 每帧只编码一次（lookahead 预取一次，权威 demand 复用其值）；
  - 已准备好的切点帧仍在 `submit` 调用内被提升并交付（不产生一次 `LOADING` 状态），
    §5 与响应性计划的“已准备切点不闪 loading”保证不变；
  - lookahead 的**替换**仍在调用内同步失效（`drop_lookahead`），`prewarm(None)` 仍在调用内同步清除
    （不需要解析即可执行），所以“被替换的预取不得被提升”“清除后不得保留/提升”两条保证不变。
- **受控对照（同一进程内交替三种构建状态，同一素材、同一 4K 代理，每块前 seek 回同一 20 s 位置，
  每变体 2 个 4 s 块）**：GUI 线程上整条 demand 路径（`_issue_video_request` + `_sync_video_lookahead` +
  `_sync_video_cut_prewarm`）由 **304.7 → 99.3（仅解析修复）→ 80.0 ms/s**，同窗口唯一交付帧 cadence
  中位由 **22.99 → 27.67 → 27.77 fps**，第二块达到 29.73–29.86 fps（编辑帧率 30）。
  结论必须连同场景读：**冷启动**（新进程头 6 s，同一脚本）仍为 11.9 → 19.0–21.5 fps，
  差异来自新可见区域首次波形聚合等 Timeline 工作，不在视频 demand 路径上（见下条）；
  提交边界本身主要降低 GUI 占用（99.3 → 80.0 ms/s），cadence 变化在噪声内。
- **仍未解决（超出本增量文件范围）**：带音轨播放的剩余 GUI 成本不在视频 demand 路径上——每帧接受的
  同步交付/显示链（约 1.9 ms/次，必须留在 GUI）以及 Preview 状态发布触发的 Timeline/waveform 投影重建
  （`timeline_waveform` 峰值聚合与 render projection，每 turn 约 2.5 次状态发布）。这些属于 Timeline
  渲染/投影 owner，须单独增量处理；本增量不据此宣称 Preview 流畅度问题整体关闭。
- **同时修复的既有缺陷**：`build_program_canvas_frame` 在 `HEAD`（`3e597f1` 引入）向 `AVPreviewFrame`
  传入未定义的 `decode_sources`，任何无视频层的 Program 画布帧（字幕/图文黑底帧）都会抛 `NameError` 并被
  上报为 `program_canvas_frame_failed`；现改为空元组（这类帧不解码任何物理源），
  `tests/ui/test_qt_preview_caption_black_gap.py` 因此恢复通过。
- **证据**：`tests/ui/test_qt_real_media.py`（调用线程不编码、lookahead 编码复用、不同身份不复用、
  epoch 变化丢弃已准备编码、邮箱有界 latest-wins、cancel/close 回收、旧 serial 快照不提交，
  以及既有预取/预热/取消/关闭语义全部保持）、`tests/media/test_proxy_media.py`（binding key 单次派生、
  READY 记录按文件身份复用、替换/截断仍 STALE、proxy_revision 单次派生）、
  `tests/app/test_runtime_decode_source.py`（重复 demand 复用 binding 与规范化、revision 变化不复用）、
  原生 `cargo test`（255 passed，含有界等待/唤醒/lookahead 失效三项新用例）；真实素材测量脚本在
  `tests/.tmp/preview-demand-offgui-20261109/`。

## 31. Accepted后继：实时追赶、有界未来窗口与 scrub 临时画面（2026-11-10 交付）

Product 锚点：`PM-REQ-026`、`PM-REQ-028A`/`028B`、`PM-REQ-064A`/`064B`/`064C` 与 Performance
`PPC-REQ-145`–`151`。本节的公开行为变化替换 §9 中“视频落后即 hard 条件”的旧表述；音频时钟、
buffer 水位、generation/epoch、Program 语义、Project/history/dirty/revision 与 Export 不变。

### 31.1 实测归因（修复前）

同机真实素材（3840×2088 / 30 fps / 240.98 s 屏幕录制 + 原音轨，READY 1280×696 代理）经正式
`WorkspaceWindow` 播放（offscreen，`tests/.tmp/preview-realtime-20261110/probe_playback.py`）：

- 带音轨播放的可见 cadence 为 18.8–23.4 fps，帧间隔 p95 105–146 ms、p99 128–183 ms；位置推进
  5.6–5.8 s / 6 s 窗口（差额主要是起始 buffering 而不是持续漂移）；纯视频为 29.8 fps / p95 43.8 ms。
- 冷启动（120 s 位置起播，20 s 窗口）出现**连续两次** `hard_video_rebuffer`（0.62 s 与 1.01 s），
  音频 `device_epoch` 1→2→3：每次都是视频短暂落后触发音频 epoch 重建，随后重填再冻结。
- 该路径的可见代价不在 decode：同一窗口 GUI 线程上 `transport_position` 190 ms/s（其中
  `publish_timeline_render` 114 ms/s，`target_for_tab` 73 ms/s、`command_tab_projection` 68 ms/s，
  各被同一事件重复 3 次）。
- 既有的 latest-wins 抽帧本身工作正常：demand 被更新 demand 取代而未产出画面（不是“解码后丢弃”），
  实测 `dropped_video_frames` 全程为 0。因此根因是**把“视频落后”当成失败**并重建音频时钟，
  而不是缺少丢帧。

### 31.2 实时追赶与恢复边界

- **唯一证据**：`_last_video_progress_at` 只在“画面被接受并显示”时更新（run 起点作为初值），
  `video_progress_window = 250 ms` 覆盖实测 p99 帧间隔（128–183 ms）与冷首帧（216–224 ms）的抖动；
  它不是帧计数，也不看 source frame 编号。
- `soft < lag ≤ hard`：显示并计入 `late_video_frames`（真实节目时间，不冒充当前精确帧）。
  `lag > hard`：丢弃并计入 `dropped_video_frames`；随后 demand 重新按当前位置发出，不会累积旧请求。
- 失去进展超过 progress window：发布一次 `video_stall`、清画面并进入 `LOADING`，**master clock 与
  音频 epoch 不动**，最新 demand 继续在飞。再持续 `video_stall_recovery = 1 s`（约 4×progress
  window，覆盖实测冷长 GOP seek p50 225–243 ms、最坏约 600 ms）才进入既有 `hard_video_rebuffer`
  边界（audio master 重建 epoch，silent run 冻结位置）。真实音频欠载、设备失败与媒体错误的既有
  路径不变，不被降级掩盖。
- 阈值依据与限制：两者都是 runtime tuning（`AVPlaybackTuning`），由真实素材分项测量确定，而不是
  抽象 SLA；换素材/硬件可能需要重新测量，见 [响应性计划](PREVIEW_RESPONSIVENESS_PLAN.md)。

### 31.3 有界未来帧窗口

- `VideoDecoderPort.prefetch` 现在接收一个**有序（最近优先）、有界**的同一物理来源未来 demand
  元组，空元组清除。Program 仍唯一决定合法贡献与精确时间：`resolve_video_lookaheads` 逐 edit frame
  解析，遇到另一来源（clip/asset/stream/media target/binding/source revision）、gap、EOS、窗口边界、
  `video_lookahead_frames`（默认 6，上界 8）或 `video_lookahead_span`（默认 250 ms）即停。
- Rust `NativeVideoExecutor` 只做有界执行：`MAX_LOOKAHEAD_FRAMES = 8`、`MAX_SPECULATIVE_SLOTS = 10`、
  每帧 `96 MiB` / 总计 `192 MiB` 的既有字节上限、最近优先出队、单一 token 整体替换；权威 demand
  仍最先调度，speculative 仍在权威到达时让出（`SpeculativeYield`）。取消/close/替换仍整体撤销。
- 该窗口不改变精确 PTS、接受权或 Export；它只让权威 demand 更常命中已解码帧。

### 31.4 连续 scrub 的临时画面与精确补交

- 只有 `seek(scrub=True)` 产生的 generation 才把 `approximate_scrub=True` 放进 demand 身份；release
  用同一 scrub 路径、`approximate=False` 立即请求精确最终目标（不重置音频设备、不新增时钟），
  暂停/逐帧/离散 seek 永远是精确 demand。
- 拖动仍受既有 50 ms 合并窗口约束：即使临时画面在 `seek` 调用内就交付，本次拖动也只会在该窗口
  边界提交下一个目标（其余指针样本只保留最新 pending），因此“临时画面让每个指针样本都变成新
  generation”不会发生。
- 近似只发生在**层内**：先查精确 GOP 缓存；未命中时取同一 `SourceIdentity`、同一 media
  revision/代理身份、同一 `preview_scale`、同一 decoder/颜色解释内、距离 `≤ 500 ms` 的最近缓存源帧；
  再没有则在该来源的**独立 lane** 上只读一个关键帧（`decode_keyframe_native`，不共享精确顺序游标，
  因此不会破坏 Long-GOP 参考包序列）。
- 结果帧仍按该 demand 的 Program 时刻、完整有序层栈、transform/blend/transition/effecting/字幕与
  图文求值合成：被借用的只是视频层的源像素。临时画面 `exact=False`，携带真实来源 PTS；精确帧
  在同一 Program 时刻与档位下总是胜出，`exact` demand 永不接受 `exact=False` 的画面，旧 generation
  的临时画面也不能覆盖新的精确结果。
- 明确不支持近似的场景：跨媒体 revision/代理切换、构图或贡献栈变化、需要精确转场权重/字幕/图文
  求值的最终画面（release、暂停、逐帧）。这些路径继续精确解码，临时画面只减少拖动期间的空白。

### 31.5 GUI 发布去重（本批）

- `_publish_timeline_render` 现在把自己已解析的 tab 投影传给 `_refresh_canvas_selection_editor`，
  同一接受位置不再各解析一次 target/投影。同机 6 s 窗口（120 s 起播）：`transport_position`
  190.5 → 160.8 ms/s，`publish_timeline_render` 114.5 → 78.4 ms/s，重复的
  `target_for_tab`/`command_tab_projection` 各降约 1/3。
- 仍未解决且属 Timeline 投影 owner：`timeline_set_envelope` 约 38–55 ms/s 与每次 playhead 变化的
  QML envelope 发布本身；本批不重构 Timeline，不把它记为 Preview 已达标。

### 31.6 证据与边界

- `tests/app/test_av_preview_coordinator.py`（追赶显示/硬预算丢弃/`video_stall` 不冻结时间/仍需
  恢复窗口才重建 epoch/窗口顺序与清除/scrub 临时画面与精确 release/精确 demand 拒收临时画面）、
  `tests/ui/test_qt_real_media.py`（窗口邮箱、已准备编码复用与有界替换）、
  `tests/ui/test_qt_preview_demand_mailbox.py`、`tests/ui/test_qt_preview_bounded_lookahead.py`、
  `tests/ui/test_qt_preview_scrub_coalescing_semantic.py`（真实控件拖动与 release 的 demand 身份）、
  `tests/ui/test_qt_preview_scrub_approximate.py`（真实解码器的借用帧与精确补交），原生
  `cargo test`（最近缓存帧同源/同档位/同 revision 约束、近似 demand 借帧并报告 `exact=false`、
  窗口有界/去重/清除）。
- 以上均为 offscreen `QGuiApplication` + 真实 native/音频 backend 的自动测量：不是物理 present、
  DPI/RHI、物理声音或严格设备性能证据；`late_video_frames` 只证明“被接受并显示”，不证明物理 present。

## 32. 同一节目帧的重复时钟观察去重与面板按职责发布（2026-11-11 交付）

音频主时钟下每次调度唤醒都会重新读取设备进度，但节目帧只在编辑帧边界变化。协调器因此区分
"必要的供给与记账" 和 "昂贵的解析、投影与发布"：前者每次唤醒都做，后者只在完整身份变化时做。

### 32.1 视觉解析身份

`_sync_visual` 只在下列完整身份变化时重新解析 Program demand：

```text
generation
已编译的有界执行窗口对象（_program_projection 本身，重新编译即视为变化）
floor(position) 得到的 video_time
resolved preview raster_scale
```

同一身份下仍执行与**当前接受位置**有关的廉价检查（显示帧选择、hard video lag/进展判定），
因此解码交付仍在 position 抵达该帧时立刻晋升画面，真正的停滞仍按 §9/§31 触发。以下边界通过
清空记忆、改变身份或强制解析保持新鲜度，不存在"同节目帧"单一键：

- seek/scrub/retry/refresh/edit 的新 generation（`_new_generation`）与 refresh waiting 阶段；
- monitor draft / effect bypass / color bypass（重建投影对象即身份变化）；
- 预览栅格档位变化（`set_preview_quality`、自动策略降/升档）与监视器尺寸引起的档位变化；
- `refresh_decode_source()`（代理就绪或策略切换：demand 值不变，但必须重新经过解析与提交）；
- 停滞路径清空画面（`video_stall` / `hard_video_rebuild`）时清空显示帧选择记忆，
  进展判定仍在每次唤醒执行。

有界未来窗口（lookahead）与切点预热（cut prewarm）在同一身份下同样不重复解析：它们是
`(demand, generation, projection)` 的纯函数，值变化时才向 decoder 端口提交。generation 与
refresh waiting 边界清空这两个记忆；`refresh_decode_source` 强制重新解析视觉 demand，
未改变的 Program lookahead/prewarm 值仍可复用，物理解码源变化由 adapter 的 resolver epoch 隔离。

### 32.2 显示帧选择

`_select_video_frame` 只在下列输入变化时重新选择：

```text
当前完整 demand（含 raster_scale 与近似 scrub 标记）
floor(position) 的 video_time
已接受交付的单调计数（每次新的 AVPreviewFrame 交付 +1）
```

任何在 `_select_video_frame` 之外写入 `visual_status`/`frame` 的路径（新的解析结果、`video_stall`、
`hard_video_rebuild`）都显式清空该记忆，因此"接受交付后仍停在 LOADING"不可能发生。

### 32.3 面板按职责发布

`ReferencePreviewPanel.set_av_preview_state` 始终采纳最新 `AVPreviewState`（画面接受、scope 失效与
后续最佳帧判定读取它），但每个部件按自己的输入发布：

| 部件 | 触发输入 |
| --- | --- |
| 画布几何 | `video_request.canvas` |
| 示波器失效 | generation 与 visual 状态；FRAME 也更新比较身份，再次离开 FRAME 必须重新失效 |
| 画面/占位文字 | generation、transport、visual、error、稳定帧标志、已接受 Qt 帧、demand、面板已接受帧 |
| 阶段徽标 | 计算后的 stage 键、transport、visual、error |
| 诊断文本 | generation/epoch/position/video_time/transport/visual/clock/device/error/demand/丢帧计数/buffer/诊断尾 |
| 时间码与播放头 | `position`、`duration`、`edit_rate` |
| 按钮与 enablement | `requested_playing`、closed/error/retryable |
| 质量档位镜像 | `preview_quality` 与 `preview_raster_scale` |

不降级任何部件的刷新频率，也不引入第二个新鲜度 oracle：每个键就是该部件真实读取的输入。

### 32.4 证据

- 真实素材（3840×2088 / 30 fps / 240.98 s + 原音轨、READY 1280×696 代理、真实
  `WorkspaceWindow`、固定 `完整` 档位）配对测量：`resolve_visual` 调用 245.7 → 159.3 /6 s
  （同身份重复解析 86 → 0.7），`_sync_visual` −21 %~−45 %、`pump` −25 %~−34 %、
  `set_av_preview_state` −29 %、主轴 CPU 占用 −4 %~−13 %；cadence 与帧间隔尾部在噪声内不变。
- 采集工具 `tools/perf/preview_av_cadence/`（有界、opt-in、不在 pytest 内、不扩张公共 API）。
- 回归：`tests/app/test_av_preview_coordinator.py` 的
  `test_clock_observations_inside_one_program_frame_do_not_re_resolve`、
  `test_crossing_a_program_frame_resolves_the_newest_demand_once`、
  `test_a_delivery_after_a_skipped_resolution_promotes_the_frame`、
  `test_decode_source_refresh_keeps_the_demand_and_the_picture`、
  `test_scrub_release_reissues_the_exact_demand_after_dedupe`；前二者在移除去重后失败。
- 证据边界：offscreen 与 `--native` QPA 都只是应用级接受节奏，不是物理 present、DPI/RHI、
  物理声音或严格设备性能证据。

## 33. Accepted后继：面板读出的按槽发布与画布内容发布边界（2026-11-11 交付）

§32 把"同一节目帧的重复解析/重复发布"去重后，带音轨播放仍约 22 fps，而纯视频约 29 fps。
分项归因（[响应性计划](PREVIEW_RESPONSIVENESS_PLAN.md#timelineqml-与面板发布的-gui-长-turn-归因2026-11-11-交付)）
确认剩余成本不在视频 demand、Timeline envelope 或 QML playhead，而在 Program Monitor 自身的
widget 内容发布：一次 `QLabel.setText`/`setPixmap` 会把该标签的尺寸提示变化沿 layout 链上推到
整窗重绘，而播放头时间码与诊断行每次状态推送都会变。

### 33.1 读出按槽发布

- 跟随已接受节目位置变化的两条读出（transport 时间码、diagnostics 行）仍是 `QLabel`：
  文本、绘制、QSS padding、鼠标选中与可访问文本逐像素不变。
- 它们各自住在一个**无 layout 的 slot**（`_ReadoutSlot`）内，slot 是 layout item 并沿用读出的
  size policy 与固定高度；读出的尺寸提示变化因此止于 slot，不再重新激活 Workspace layout 链。
- slot 只转交**放不下**的尺寸变化，此时行与面板正常重新布局，因此时间码永不被裁掉：
  - 文本增长（时间码跨小时多一位）只允许**补宽**，不允许逐帧收缩，所以一个状态推送不会改变行宽；
  - 不经过 `setText` 的度量变化——`QEvent.FontChange`、`StyleChange`、`ApplicationFontChange`
    （字体、QSS `font-size`/padding、应用字体）——重新度量同一段文本，允许补宽也允许缩回读出自身
    的显式最小宽度。该类事件在稳态播放中不出现（同一文本推送不产生它们），因此不削弱布局隔离。
  - `Ignored` 宽度的诊断行按设计裁剪，其文本长度永不改变行宽。
- 每个部件的新鲜度规则不变：时间码按 `position`/`duration`/`edit_rate`、诊断行按 §32.3 的
  输入键发布；不降频、不延后正确状态、不引入第二新鲜度 oracle。

### 33.2 画布内容发布

`_PreviewCanvasLabel` 的舞台像素与占位文本由它自己的 `paintEvent` 绘制（宽高比黑框 → 像素 →
选择/吸附/构图/Crop/Mask overlay）。因此该标签不再把内容交给 `QLabel` 的 pixmap/text 存储：
`set_canvas_pixmap`/`setText`/`clear` 只更新自身状态并重绘自己，`pixmap()`/`text()` 仍返回当前
实际绘制的内容（`has_preview_image` 与既有读取方语义不变）。像素、占位文本、可访问描述与
选中/手势 overlay 均与之前一致。

### 33.3 证据

- 真实素材（3840×2088 / 30 fps / 240.98 s + 原音轨、READY 1280×696 代理、真实 `WorkspaceWindow`、
  固定 `完整` 档位、Windows QPA、20 s 窗口）的样本、独立负载条件与结论边界见响应性计划同节；
  该节保留全部样本，且只把同一 run 内的机制比较（`--cut`、turn 占用、`Paint` 归属）当作证据，
  不宣称受控 cadence 收益。
- 回归：`tests/ui/test_qt_preview.py`
  `test_reference_panel_readout_text_updates_keep_the_layout_stable`（一条放得下的读出文本变化
  只把 `QEvent::LayoutRequest` 交给无 layout 的 slot，不得到达面板；真正放不下的增长仍转发给行）、
  `test_reference_panel_readout_metrics_change_reaches_the_layout`（字体/QSS 变化后时间码必须拿到
  所需宽度；修复前 `252` vs 所需 `434`）、
  `test_reference_panel_canvas_publish_keeps_the_layout_stable`（像素/占位文本发布不产生 layout
  请求，`pixmap()`/`text()` 仍返回当前内容）；三者均在修复前失败。
- 证据边界：仍是应用级接受节奏与 widget 绘制成本，不是物理 present、DPI/RHI、GPU 或物理声音证据。


## 34. 自动升档的真实余量门槛与显示端成本反馈（2026-11-09 交付）

上一轮交付后仍有一类用户可见错误：主窗口从普通大小最大化后，自动模式在约 0.4 s 内
从 `1/2` 升到 `完整`，随后在两者之间往返。根因不在上限，而在**升档证据**：旧实现的
升档条件只是"12 个样本里没有一个超预算"，于是连续 12 次 32 ms 交付（30 fps 下占
96 % 预算）也被当作余量，而 32 ms 正是机器已经在吃力的样子；同时"最大化"本身把交付
像素量提高到四倍，因此错误的升档决定立刻被现实推翻，形成往返。

### 34.1 规则

- `AutoPreviewQualityTuning.headroom`（默认 `1/2`）是**唯一**的升档门槛，且真正参与判定：
  `AutoPreviewQualityController.headroom_budget = budget × headroom`；只有**整个样本窗口**
  的每个样本都 `≤ headroom_budget` 时才能升一档。旧的"只要没超预算"不再是证据。
- 三态判定沿用同一有界窗口（`sample_window`、`over_budget_samples`）与既有冷却/保持窗口：
  持续超预算 → 降一档；样本落在 `(headroom_budget, budget]` → **保持**（这就是滞回带）；
  整窗在 headroom 以内 → 升一档。没有新增第二个冷却计时器或第二套样本窗口。
- 上限升高（窗口/监视器变大、monitor zoom）只抬高允许的最高档位，并**丢弃上一个几何的
  样本证据**：更大的监视器不是更快的机器。上限降低仍立即生效（`set_base_scale` 直接收敛
  当前档位）。暂停/交互稳定的补清晰语义与手动档位绕过策略都保持不变。
- 半预算不是拍出来的：相邻档位在本机实测的总成本比约 1.75–1.96 倍（交付像素减半但软件
  解码的固定成本不随之减半），因此"当前档位用掉半个预算"恰好是"下一步仍落在预算内"的
  最大门槛。门槛更松（如 `3/5`）会把 20 ms 级别的交付也当成余量；更紧（如 `2/5`）会让
  健康机器永远停在低档。

### 34.2 显示端成本进入同一样本

请求耗时只覆盖"发出 demand → 接受该帧"，接受之后的 `QImage`→`QPixmap`→平滑缩放不在其内，
而这段成本恰好随监视器变大而变大。现在：

- `PreviewDisplayCost`（owner `movix.app.preview_quality`）是该帧显示成本的唯一值类型：
  `generation` + `clip_id` + `presentation_time` + `raster_scale` + `canvas_pixels`
  （画布物理像素）+ `cost`（精确 `Time`）；`frame_key` 就是前四项组成的完整帧身份，
  与 Preview 判定“这帧是不是该 demand 的答案”用的是同一组字段。
- 测量点是 `ReferencePreviewPanel._render_preview_image` 中这一次调用的自身耗时（源图建立 +
  平滑缩放），**不是**两个事件之间的墙钟间隔，也**不包含**随后的 `paintEvent`（独立事件）。
  同一次几何只由 `_physical_canvas_pixels()` 一处派生，自动上限与成本身份不可能互相矛盾。
- 面板经 `preview_display_cost_measured` → `_WorkspacePreviewRuntime._preview_display_cost_measured`
  → `AVPreviewCoordinator.observe_preview_display_cost` 交付；协调器校验当前上报物理像素，
  其余（旧窗口尺寸、未上报几何）丢弃。
- **配对按帧身份逐值成立（2026-11-09 复审修复）**：上一版只按 `generation + raster_scale +
  几何`过滤，而同一 generation 内的连续两帧恰好共享这三项。真实 `AVPreviewCoordinator` +
  `FakeVideoDecoder` 已复现：帧 A（0 s）与帧 B（1/25 s）同 generation、同档位、同几何，B 接受后
  持有 10 ms 待配对请求耗时，此时 A 的迟到 200 ms 显示报告被配给 B，形成 210 ms 样本。
  现在待配对槽同时记录**该样本所属帧的 `frame_key`**，显示报告只有 `frame_key` 逐值相等才能
  完成它；旧帧报告、重复报告、已提交样本的报告都被拒绝且**不清空/不消耗**当前槽，因此被拒之后
  当前帧的合法报告仍能正确相加。`frame_key` 复用 Preview 已有的帧身份字段（generation、clip、
  精确 Program 时间、档位），没有第二套身份或第二个状态 owner。
- **generation 是硬边界（2026-11-09 复审补修）**：上一版在 generation 不连续时保留旧待配对槽。
  已复现：generation 1 的帧 B 持有 10 ms 待配对请求耗时，`seek` 之后 generation 变为 2 但旧槽仍在，
  此时提交 B 的迟到 200 ms 显示报告会新增 210 ms 样本；若不提交，下一次 `tick` 又会把该 10 ms
  按"仅请求耗时"提交——而那批 worker 已随旧 generation 取消。现在：①`observe_preview_display_cost`
  只接受 `generation` 等于当前 generation 的报告；②`_new_generation` 与 `_begin_refresh`
  在 generation 递增的同一处调用 `AutoPreviewQualityController.discard_pending_delivery()`，
  只结束未完成的待配对交付，**不清空**已完成样本（它们描述档位与机器，不描述已结束的 generation，
  也不改变既有 seek 质量策略）。`frame_key` 逐值配对与"拒绝不消耗新槽"规则不变。
- 策略侧仍然只有一个"待配对交付"槽（有界，不是队列，也不是第二个时钟）：显示成本追加到同一帧的
  同一样本；未等到报告（或报告被拒后没有后续）的交付在下一次交付或 `tick` 时按"仅请求耗时"
  提交，因此离屏/无面板的消费者不会饿死降档路径。`close`/几何变化/预算变化都清空证据与待配对槽，
  generation 不连续只清空待配对槽。

### 34.3 证据

- 确定性回归：`tests/app/test_preview_quality.py`（30 fps 下 12×32 ms 不是余量、整窗在
  headroom 内才升档、显示耗时相加后落入保持带、`discard_pending_delivery`、几何升高不绕过资格、上限降低立即生效、
  一次有界往返、显示报告无待配对交付时无效、预算/几何变化丢弃待配对证据）；
  `tests/app/test_av_preview_quality.py`（真实协调器上 25 fps 的 30 ms + 5 ms 保持 `1/2`、
  整窗余量升一档、手动档位忽略、close 后忽略；以及 2026-11-09 复审的帧身份配对回归：
  同 generation/档位/几何的 A/B 迟到误配、A 的重复报告不消耗 B、
  拒绝旧报告后 B 的合法报告仍只相加一次、未配对的交付仍由下一次 `tick` 按"仅请求耗时"提交、
  generation/档位/Program 时间/clip/几何任一不符都被丢弃；以及 generation 边界：
  `test_a_generation_change_discards_the_pending_delivery`（B 待配对 → `seek` → B 的旧报告被拒、
  已完成样本保留）、`test_a_superseded_generation_is_not_committed_by_the_next_tick`（`seek` 后的
  `tick` 不提交旧槽）、`test_the_current_generation_pairs_its_own_report_after_a_seek`
  （旧报告被拒后当前 generation 的交付与显示报告仍只相加一次）。前三项在"待配对槽只有 `Time`"
  的上一版规则下失败，后两项两版都成立；三条 generation 用例在"generation 变化不清空待配对槽"
  的上一版下全部失败）。
  两项负向对照：①HEAD（`2ea9073`）控制器源码在同样 12×32 ms 下得到 `1`，当前实现得到 `1/2`；
  ②协调器层在 `headroom = 1` 的"仅不超预算"门槛下升到 `1`，在当前门槛下保持 `1/2`；
  ③把 `observe_display_cost` 恢复为"任何报告都能完成当前待配对槽"的旧规则时，三条跨帧
  误配回归全部失败、其余两条仍通过。
- 真实 Workspace：`tests/ui/test_qt_preview_quality_semantic.py` 新增"真实窗口几何只抬升
  上限、不抬升档位"（播放中放大 → 上限 `1/2 → 1`、档位保持、画面不消失；恢复 → 上限回
  `1/2`）与"显示成本经真实面板/运行时到达策略且身份一致"；`tests/ui/test_qt_preview.py`
  新增面板单帧显示成本报告（身份完整、几何重绘不重报、新帧重报）。
- 同机窗口相位测量（独立负载条件、6 个合格样本）见
  [响应性计划](PREVIEW_RESPONSIVENESS_PLAN.md#最大化窗口的自动档位与显示端成本2026-11-09-交付)：
  普通 `1/2`（960×540 → 728×410 物理像素）源图+缩放 p50 0.79 ms、`paintEvent` 0.41 ms；
  最大化后 `完整`（1920×1080 → 1485×836）2.06 ms / 1.16 ms；最大化后手动 `1/4`
  （480×270 → 1485×836）3.39 ms / 0.98 ms。即"降档不一定更轻"，而这段成本以前完全不在证据里。
- 证据边界：以上是应用级接受节奏与 widget 绘制成本，不是物理 present、DPI/RHI、GPU 或物理声音
  证据；用户报告的外部 CPU 抢占条件（交付 32 ms、系统总 CPU 77–100 %）未在本环境复现，
  因此不宣称用户可见流畅度已解决，只宣称判定机制正确且被确定性回归锁定。

## 35. 代理逻辑栅格、解码 provenance 与取消代次的终态（2026-11-10 交付）

本节只补齐既有 owner 内的三处缺口，不新增解码路线、调度器、时钟或公共入口。

### 35.1 代理与原始占据同一 Program 显示矩形

几何与每轴映射规则由 [Effects Contract §7.6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有。
Preview 侧只有一条链：唯一 resolver（`movix.app.runtime_decode_source`）决定物理解码源 →
`encode_native_video_demand` 在**实际解码栅格≠准入栅格**时把准入 coded raster 作为
`source_logical_width_pixels`/`source_logical_height_pixels` 交给 native contribution →
唯一 executor → 唯一 compositor。Program 值（sample、`ClipTransform`、效果、颜色、混合、转场）
逐值不变，Project/history/dirty/revision 与 Export 质量路径不受影响。

### 35.2 每次交付都带 typed 解码 provenance

`PreviewDecodeSource`（`movix.app.playback`）在既有 `asset_id`/`kind`/`media_revision` 之外携带
该 demand 的 resolver 结论：`decision`（`PROXY`/`ORIGINAL`/`ORIGINAL_FALLBACK`）、
`fallback_reason`（`DecodeFallbackReason` 闭集，仅 fallback 时非空）与 `decode_source_identity`
（实际物理绑定：原始 revision 或 proxy binding + proxy revision）。

- 它是 runtime 诊断事实，不进入 Project、不改像素，也不是逐帧日志：语义只随已接受帧传递。
- 协调器只在接受帧时把“代理不可用”并入既有去重诊断码 `video_decode_original_fallback`
  （有界，不随 fallback 时长增长），具体 reason/绑定仍在该帧的 provenance 上。
- 归因用途：区分“慢 seek（原始媒体精确取样）”与“代理在用的请求生命周期问题”，
  禁止把强制原始路径的实验当作代理路径证据。

### 35.3 被取消代次的 demand 必须有终态

- worker 在提交前拒绝一个 demand 的唯一原因是“worker 已关闭”或“该 generation 已被取消”。
  两种情况都不再有 executor 任务，因此必须报告终态（`finished`，`cancelled=True`，无帧）：
  保留为 bridge 的 live request 会让下一次逐值相同的 demand 被 adapter 当作 duplicate 吞掉，
  该 Program 帧就再也无法被回答。
- 拒绝路径同时回收该 serial 的保留身份与交互 lease；旧 serial 完成仍不得清除新 pending
  （`_accepts`/`_task_finished` 的 serial 规则不变）。

### 35.4 证据与边界

- 确定性回归：`tests/ui/test_qt_real_media.py`（`test_a_cancelled_generation_demand_ends_as_a_terminal_outcome`、
  `test_a_refused_demand_does_not_swallow_the_next_demand`）、
  `tests/ui/test_qt_preview_proxy_source.py`（`test_proxy_raster_keeps_the_program_display_geometry`、
  `test_demand_carries_the_admitted_raster_of_a_smaller_proxy`、
  `test_demand_reports_the_typed_fallback_that_answered_it`）、
  `tests/app/test_av_preview_coordinator.py`（`test_accepted_original_fallback_is_recorded_once`）、
  native `compositor` 单测（见 Effects Contract §7.6）。
- 真实工程复测（正式 `application.main` + 语义 Driver + 真实 native/audio backend）：修正画面后
  代理被真实使用（每次 demand 的 provenance 均为 `proxy`，0 次 fallback），1/2 与 1/4 稳态约
  29.6–29.8 fps、无 loading episode、无 `audio_output_underrun`、epoch 不变；单帧合成成本
  1/2 约 2.3 ms、1/4 约 1.4 ms（960×540 与 480×270 画布）。
- 证据边界：该环境为 1024×768 虚拟桌面（Preview 舞台 290×163 物理像素），不能代表用户的
  最大化显示工作量；结果只说明“画面正确时的请求生命周期”与“代理 seek 首帧”成立，
  不构成物理 present、DPI/RHI 或性能验收。
- 已确认的剩余机制（不是本批缺陷）：该素材 7229 个视频包只有 0 秒一个关键帧，原始媒体
  120 s 首帧 7.95 s、0 s 首帧 47 ms；同一位置代理首帧 16 ms。因此“seek 后长时间加载”在
  证据上等于“该 demand 由原始媒体回答”（resolver fallback 或代理尚未生成），
  现在由 35.2 的 provenance 与诊断码直接可见。

## 36. 代理就绪后接管当前 demand、同刻新交付与有界身份（2026-11-12 交付）

本节只补齐既有 owner 内的三处缺口，不新增解码路线、调度器、时钟或公共入口；
代理验证强度（checksum、facts、revision、覆盖范围）逐项不变。

### 36.1 归因结论：长时间 LOADING 等于「该 demand 由原始媒体回答」

真实素材（3840×2088、30 fps、约 241 s、全部 7229 个视频包只有 0 秒一个关键帧）与真实工程
`测试.movix`，正式 `application.main`、真实 Workspace 控件、真实 native/audio backend、
最大化窗口、手动 1/2：

| 场景 | demand 的 provenance | 首个目标帧 | loading episode |
| --- | --- | --- | --- |
| 代理已验证为 READY（`%LOCALAPPDATA%/Movix/proxies`） | 全部 `PROXY`（27 710 次编码，0 fallback） | 0.3–16 ms | 37 段、最大 88 ms、p95 74 ms |
| 代理仍在生成（空代理目录） | 全部 `ORIGINAL_FALLBACK` + `proxy_generating`（7 522 次） | 跳 222 s = **22.70 s**；跳 120 s = **12.87 s** | 22.72 s、12.88 s |

同一素材强制原始路径（诊断对照）时 1/2 与 1/4 在 120 s / 220 s / 235 s 处同样不产出目标帧，
因此**档位不是解码来源差异**：档位只改变合成栅格与显示缩放成本；只要素材被原始媒体回答，
两档都要付长 GOP 正向补解。用户报告的“1/2 停在加载中、切 1/4 相对流畅”在本环境的可复现
机制是“代理尚未可用”，不是档位本身。

### 36.2 解码来源变化必须能作用于逐值相同的 demand

`AVPreviewCoordinator.refresh_decode_source()` 是解码来源变化的唯一入口（代理变为可用、
本标签切换 proxy 策略）。Program demand 的值在这种变化下**逐值不变**，因此：

- 刷新必须显式重新提交当前 demand（`_issue_video_request(..., resubmit=True)`），
  不能被“与 pending 相等”或“可并入 in-flight”两条合并规则吞掉；
- 新提交是一次新的 serial，旧 serial 的帧仍按既有 `_accepts`/`_task_finished` 规则丢弃，
  已接受画面不被清空（不闪黑）；
- 重新提交时**不得复用**上一次的解码编码值（prepared/prewarm）：它可能仍指向旧文件，
  因此 `submit_refreshed` 直接走 `demand` 邮箱在本线程重新解析与编码；
- adapter 的值去重规则（逐值相同 + 仍在飞行 + epoch 未变）对普通 `request` 完全不变，
  刷新的豁免只属于这一条显式路径。该路径是 port 契约的一部分
  （`movix.app.playback.VideoDecoderPort.request_refreshed`），不接受“port 没有这个方法就
  退回普通 `request`”的降级：退回会被值去重吞掉，正是本节要修的缺陷本身。

同刻（同 Program 时间、同栅格档位）的两份交付中，**最新的已接受交付**取代较旧的一份：
否则被取代来源的画面会永远留在屏幕上，`provenance` 与 Media Panel 的“Preview uses proxy media”
也会与真实解码来源矛盾。档位优先、exact 优先的顺序不变，因此旧档迟到帧仍不能覆盖当前档清晰帧。

### 36.3 代理变为可用时由既有 scheduler 通知，不轮询

`ProxyGenerationScheduler.add_status_listener` 是已有的状态投影通道。本标签的 Preview runtime
注册一个监听器，只在**当前 demand 的贡献素材**的状态变为 `READY`、且本标签策略不是 `off` 时，
经该 runtime 的 queued signal 回到 GUI 线程，再调用 `refresh_decode_source()`：

- 触发条件是 `coordinator.state.video_request.layers` 里的 `asset_id`，不是“本标签观察过的
  素材”：admission 观察的是整个 Program 的 Source 依赖，用观察集合判断会让“别的 Clip 的代理
  就绪”重新提交（并因此取消重解）用户正在看的那一帧；
- 已显示画面中该素材已来自代理时不重复提交：同一 `READY` 重发不构成新的解码来源变化；
- 它不决定“用哪个文件”：解析仍由唯一 resolver 完成，验证失败照样回退原始媒体；
- 它不启动、不取消、不评判生成任务，也不引入第二个 scheduler 或计时器；
- 关闭标签/运行时即移除监听器，迟到通知在 `_closed` 检查处零副作用。

### 36.4 有界身份：终态必须回收 request、epoch 与 lease

bridge 的 request 身份、解码来源 epoch 与交互 lease 都以 `_MAX_RETAINED_REQUESTS` 为界。
内联（准备好的投机帧直接成为权威帧）与拒绝路径都必须回收这三者，否则长会话里
`_request_epochs` 会随每个 demand 无限增长，破坏“有界”不变量。

### 36.5 证据与边界

- 确定性回归：`tests/app/test_av_preview_coordinator.py`
  （`test_decode_source_refresh_resubmits_the_value_identical_demand`、
  `test_refresh_resubmits_a_paused_seek_demand_that_is_still_pending`、
  `test_a_refreshed_delivery_replaces_the_same_program_frame` 断言同刻新交付取代旧交付；
  `test_decode_source_refresh_uses_the_refresh_entry_not_a_plain_request` 断言刷新走 port 的
  显式入口，`test_decode_source_refresh_keeps_the_transport_and_the_audio_epoch` 断言
  position/transport/设备 epoch 与音频请求不变）、
  `tests/ui/test_qt_preview_demand_mailbox.py`
  （`test_a_refreshed_demand_is_encoded_again_for_the_new_source`：已有的 prepared 编码与未变的
  epoch 都不得被复用；`test_a_late_outcome_of_the_superseded_source_leaves_the_new_request_intact`：
  旧 serial 的 frame/finished 被丢弃且不清除新 request）、
  `tests/ui/test_qt_preview_proxy_source.py`
  （`test_a_refreshed_demand_resolves_the_new_source_without_an_epoch_bump`）、
  `tests/ui/test_qt_real_media.py`
  （`test_completed_demands_leave_no_request_identity_behind`：`_requests`/`_request_epochs`/
  `_leases` 三者都保持有界；`test_a_late_outcome_of_a_refreshed_demand_cannot_reach_the_owner`：
  逐值相同的刷新里，旧 serial 的 error/finished 不进入 owner 也不结束新请求）、
  `tests/ui/test_qt_proxy_policy_semantic.py`
  （`test_a_finished_proxy_re_answers_the_frame_on_screen`：门控编码器保证先有原始帧、
  代理就绪后**无任何用户交互**即自动接管；
  `test_a_ready_proxy_takes_over_only_the_clip_it_belongs_to`：Program 含两个 Clip 时只有当前
  Clip 的 READY 产生一次重新提交；
  `test_a_repeated_ready_notification_does_not_resubmit_the_demand`：重发的 READY 不产生提交）。
- 负向验证（同一代码态）：移除 READY 接线、把刷新退回普通 `request`、撤销同刻“最新交付胜”
  或恢复“按观察集合判断素材”，上述用例分别以超时、`refreshed_requests == ()`、旧画面胜出与
  2 次重新提交明确失败；仅靠重复运行通过不能替代该证据。
- 证据边界：本环境桌面为 1024×768、DPR 1.0、96 DPI（2026-11-12 复审重新核验），因此不构成
  物理 present、DPI/RHI、GPU、声音或用户机器性能证据；用户现场的最大化显示工作量未复现，
  本批只证明“解码来源归因、代理就绪自动接管与请求身份有界”成立。
- 产品层剩余项（不是本批缺陷）：冷启动到代理可用之间（本素材实测超过 80 s）的精确 seek
  仍必须由原始媒体回答，首帧成本与素材 GOP 结构成正比；该事实现在由 provenance、
  `fallback_reason` 与 `video_decode_original_fallback` 诊断码直接可见，产品是否需要在
  该窗口给出显式“代理生成中”提示属于 Product 决定，不在本节范围内。

## 37. Accepted后继：帧所有权与内存复制账本（2026-11-13 交付）

本节拥有 Preview 帧路径的**帧所有权与复制记账边界**：哪些阶段复制像素、以什么身份
被记账、owner 在什么时序释放，以及跨语言/跨 Qt 存储的缓冲区生命周期不变量。像素语义、
generation/serial/stale/exact 接受权仍由上文各节拥有；本节的账本只观察，不参与接受。

### 37.1 唯一 owner 与开关

- `movix.app.preview_frame_ledger` 是应用级唯一账本 owner，导出 `PreviewFrameLedger`、
  `PreviewFrameIdentity`、`PreviewFrameStage`、`PreviewFrameEvent`、
  `PreviewFrameCopyRecord`、`PreviewFrameLifecycleRecord`、`PreviewFrameStageTotal`、
  `PreviewFrameLedgerSnapshot`、`preview_frame_ledger()`、
  `enable_preview_frame_ledger()`、`disable_preview_frame_ledger()`。
- 默认**关闭**。关闭时每个记录入口先看开关并直接返回，`start()` 返回 `None`、
  `elapsed(None)` 返回 `0`，pixmap 转换与缩放走原有语句、不构造任何记录结构；唯一额外
  工作是交付侧每帧一次的身份值（微秒级，不改变像素、时序或接受权）。账本从不读媒体文件、
  从不新增 decoder/renderer/clock/scheduler，也从不进入 Project/history/dirty/revision。
- 记录有界：最近 512 条记录（`max_records`）、最近 512 个帧的交付字节量
  （`max_frame_bytes`），并按窗口 drain（`snapshot(reset=True)`）。长会话不会累积。
- 记录入口同时被解码 worker（native → Python 交付）与 GUI 线程（pixmap、paint、接受）
  调用，内部用一把锁串行化；同一帧的复制只记一次。

### 37.2 阶段语义（哪些是复制、哪些不是）

| `PreviewFrameStage` | 语义 | 是否分配像素 |
| --- | --- | --- |
| `NATIVE_DELIVERY` | native 合成栅格成为 Python 交付缓冲（`PyByteArray`） | 是，`width*height*3` |
| `OVERLAY_RASTER` | 共享 graphics/caption 阶段返回了新的整幅栅格 | 是 |
| `QIMAGE_WRAP` | `QImage` 直接读交付缓冲 | 否，**必须记为 0 字节** |
| `QPIXMAP_CONVERSION` | `QPixmap.fromImage`（含 RGB24 → ARGB32_Premultiplied 转换） | 是 |
| `DISPLAY_SCALE` | 平滑重采样到监视器画布物理像素 | 是 |
| `CANVAS_PAINT` | 监视器 `paintEvent` 绘制（平台后备存储内部实现） | 只记时间 |

“零字节阶段”是本节的核心表达方式：`QIMAGE_WRAP` 记为 0 字节，才让“QImage 复用交付缓冲”
成为一次**测量**而不是一句注释；未发生的阶段在审计工具里是 `measured: false`（未知），
绝不折算成“免费”。

### 37.3 身份规则

- `PreviewFrameIdentity` 由帧自身事实构成：generation、contribution（`clip_id`）、
  精确 Program 时间、`raster_scale`、交付栅格宽高，另带交付 serial 与物理解码来源
  （`original` / `proxy` / 组合）。**不使用 Python `id`，不使用裸内存地址**。
- 交付缓冲由账本铸造单调递增 `buffer_token`；`QImage`/`QPixmap` 存储用 Qt 文档化的
  `cacheKey()`。两者都只在该存储存活期间有效，且都不暴露地址给产品逻辑或缓存 key。
- 跨站点 join 用 `PreviewFrameIdentity.key`（generation/contribution/Program 时间/档位）：
  解码 worker 记录时知道真实栅格与 serial，协调器记录时不知道，两者仍能对上同一帧，
  且另一档位、另一时刻或另一代次的帧永远不会被错误合并。

### 37.4 生命周期事件与保留量

| 事件 | 触发点 | `reason` |
| --- | --- | --- |
| `accepted` | `AVPreviewCoordinator.accept_video_frame` 接受后 | 空 |
| `dropped` | 代次不符 / 精确 demand 拒绝临时画面 / 落后硬同步预算 | `generation`、`closed`、`approximate_demand`、`beyond_hard_sync` |
| `replaced` | 同一 Program 时间与同档位已有缓冲帧时又到达新交付 | `same_time_tier` |
| `released` | 缓冲清理点（刷新、新代次、EOS、stall、硬等待、close、缓冲裁剪） | `refresh`、`cancelled_generation`、`end_of_stream`、`stall`、`hard_wait`、`close`、`buffer_trim` |

每个事件带 `retained_frames` 与 `retained_bytes`（协调器缓冲当前仍持有的交付字节量，
按 37.3 的 key 查得）。监视器自己的保留量由 `record_retention(owner, bytes)` 投影，
owner 为 `panel_source_pixmap`、`panel_scaled_pixmap`；释放像素缓存的唯一位置
（`_reset_preview_pixmap_cache`）写 0，因此“已释放”是可断言的证据而不是数字变小。

### 37.5 所有权不变量

1. **显示期间有效**：一次交付的 `QImage` 只读该次交付的缓冲；`QtAVPreviewFrame.raster`
   与图像同寿命，PySide6 也保留该缓冲对象的引用（2026-11-13 实测：帧对象被丢弃后
   图像仍读到同一缓冲内容）。
2. **不可写**：产品从不写交付缓冲；唯一允许的写入是测试里证明“共享”的变异探针。
3. **不跨界**：不同交付（另一 generation、另一档位、另一物理解码来源）永不共享像素缓冲；
   原始与代理即使回答同一 Program 时刻，也是两次交付、两个缓冲。
4. **过期即释放**：`dropped`/`released` 后协调器缓冲不再持有该帧，`close` 后
   `_video_frames` 为空且保留量为 0。
5. **Export 不读 Preview 缓冲**：`movix.export` 不导入账本、不引用 `QtAVPreviewFrame`，
   导出只从 Asset/plan 读取原始媒体。
6. **不改变接受权**：账本不参与 generation、serial、stale、exact、revision 判定，也不
   改变面板显示顺序；关闭账本后所有可观察行为逐值相同。

### 37.6 记录点（产品代码）

| 位置 | 记录 |
| --- | --- |
| `real_media._build_qt_frame` | `NATIVE_DELIVERY`、`OVERLAY_RASTER`（graphics/caption 各一次）、`QIMAGE_WRAP` |
| `real_media.build_program_canvas_frame` | 无视频层 Program 帧的 `NATIVE_DELIVERY` + `QIMAGE_WRAP` |
| `preview_panel._create_preview_source_pixmap` / `_scale_preview_pixmap` | `QPIXMAP_CONVERSION`、`DISPLAY_SCALE` 与两个 pixmap 保留量 |
| `preview_panel._reset_preview_pixmap_cache` | 两个 pixmap 保留量归零 |
| `preview_panel._PreviewCanvasLabel.paintEvent` | `CANVAS_PAINT` 耗时 |
| `av_preview.AVPreviewCoordinator` | `accepted`/`dropped`/`replaced`/`released` 及其保留量 |

`_PreviewCanvasLabel.set_canvas_pixmap(pixmap, identity=...)` 只携带“这些像素属于哪一帧”，
不改变绘制路径、布局或像素。

### 37.7 证据

- 账本自身（有界、默认关闭、窗口 drain、身份 join、线程安全、拒绝不诚实输入）：
  `tests/app/test_preview_frame_ledger.py`。
- 协调器生命周期事件与保留量：
  `tests/app/test_av_preview_coordinator.py` 的 Frame-ownership ledger 段（接受、代次丢弃、
  临时画面拒绝、新代次释放、close 释放、同刻同档替换、硬同步丢弃、反复 seek 有界缓冲）。
- 真实 Qt 路径的所有权与零复制证明、档位/窗口几何、
  close 释放与 Export 边界：`tests/ui/test_qt_preview_frame_ownership.py`。
- 审计工具与其纯聚合逻辑：`tests/tools/preview_frame_copy_audit/`、
  `tests/tools/test_preview_frame_copy_audit.py`。
- 负向验证（同一代码态）：把 `_build_qt_frame` 的 `QImage` 改成 `.copy()` 后
  “QImage 就地复用交付缓冲”与“帧对象丢弃后像素仍有效”两条用例失败；把
  `_release_video_frames` 改成不清空后，close/新代次/硬同步共 4 条用例失败。
- 证据边界：以上为 offscreen 正式 Workspace 组合与真实算子/解码；物理 present、DPI/RHI、
  GPU 与声音仍按本文既有规则处理，账本不提供这些证据。

## 38. Accepted后继：seek 等待期的保留画面与临时画面区分（2026-11-10 交付）

产品锚点：`PM-REQ-019`、`PM-REQ-024`、`PM-REQ-028A`/`028B`、新 `PM-REQ-028C`。本节只改
Program Monitor 在“精确帧尚未返回”这一区间内的显示与文案；不新增解码路线、临时帧来源、
缓存、载荷、计时器或状态 owner，不改变精确 seek 的解码成本、音频时钟、generation/epoch、
Program 语义、Project/history/dirty/revision，也不改 Export。

### 38.1 实测缺口（修复前）

真实素材与工程同 §36（3840×2088 / 30 fps / 约 241 s、只有 0 秒一个关键帧；
`C:/Users/xin/Videos/测试.movix`），offscreen 1920×1080 正式 `WorkspaceWindow`、真实
native/audio backend、代理目录为空（`auto` 正在生成）：

| 用户意图 | 修复前首个反馈 | 修复前 | 精确帧 |
| --- | --- | --- | --- |
| 离散 paused seek 到 120 s | 146 ms 时**清空画面**，占位文字 `LOADING / Media request in flight` | 12 209 ms 全黑 | 12 209 ms |
| 拖动并在 120 s 松手 | 拖动期间临时画面正常（~200 ms），但**松手瞬间清空**该临时画面 | 12 215 ms 全黑 | 12 215 ms |

即：`seek` 建立新 generation 会释放全部已接受帧（`cancelled_generation`），而面板的
“保留稳定画面”规则只覆盖连续拖动与 `PLAYING` 同代次追赶，于是每次 paused seek / 松手都
把画面清掉，用户只能看到一句通用的 `LOADING`。这与 `PM-REQ-019`（旧画面若保留必须说明是
最近稳定画面而非目标已到达）方向相反：产品允许保留，实现却选择清空且不说明原因。

### 38.2 决定：保留同一构图的画面，并显式区分三种状态

- **保留的合法性判据是完整像素依赖**（`_same_composed_picture`）：同一 Timeline、同一
  Canvas、同一有序层栈（Program 贡献身份、物理来源/binding/revision、display transform、
  source PAR、Transform、opacity、blend，以及**调色、效果栈、创作 LUT、转场权重与 Fade 颜色**），
  以及叠加在其上的 Title/Graphics 对象与主字幕 cue 全部相同，只允许精确 sample 不同。
  栅格档位不属于构图（它是同一画面被渲染的尺度，由 `_qt_av_frame_matches_state` 拥有），
  因此换档仍可保留像素。
- **保留**：`LOADING` 期间，凡画面满足上述判据且传输未请求播放，面板保留已显示的像素；
  该规则合并原有两条（连续拖动、`PLAYING` 同代次）并新增**无播放意图的 paused seek /
  构图不变的刷新 / scrub release**。`GAP`、`OUTSIDE`/EOS、`ERROR`、`CLOSED`、不同构图
  （调色、效果、LUT、转场、字幕/图文、Transform/blend 等编辑）、不同素材/Stream/binding/
  revision、代理失效或 relink 一律立即清空——编辑后的旧构图**绝不**以“目标精确画面”的身份
  留在画布上，这正是本次复审修正的缺陷。
- **同一 Program 时间的取样边界**：构图判据不含“选到哪个源取样”。当 demand 的节目时间不变、构图也完全相同时，任一视频层的精确源取样（`PreviewLayerRequest.sample_time`，即执行器帧缓存所用的同一身份）改变，旧帧就是“同一时刻的另一源取样”，不可能获得诚实标签——因此**清除旧像素、走既有 `Loading`**，直到新取样自己的精确帧到达；跨节目时间的 seek 仍按构图判据保留并显示 `Seeking exact frame`。判据只读既有 demand 的取样身份（`_same_exact_sample`），不新增状态、缓存或解码路线。
- **区分**：阶段徽标（原本 `frame` 状态为透明不可见）有三种可见含义：`Seeking exact frame`
  （画面是同一构图的另一节目时刻）、`Temporary picture`（画面就是该目标的临时画面，
  `exact=false`）、以及画面恰为目标同一节目时刻、构图与精确源取样都相同时继续不显示文字
  （`Frame` 透明）。徽标只由已接受状态与已显示帧派生，不读 scheduler、不声称“正在使用代理”。
- **唯一的徽标投影入口**：`set_av_preview_state` 与两个 provisional 校验 setter 都经
  `_publish_stage_status()` 发布，后者读取同一组实际显示证据（已显示帧、当前 demand、
  保留/临时性质）。校验提示是正交的第二段文本（`<画面性质> / <校验提示>`），
  **不替换**画面性质；校验结束也不会把“临时画面/定位中”退化成通用 `Loading`。
  两段文案都来自同一 Qt catalogue，不新增 translator owner。

### 38.3 显示规则（唯一 owner：`ReferencePreviewPanel`）

1. `_retain_previous_picture(state)` 只回答“已显示的像素能否继续代表这一状态”，判据是
   `_same_composed_picture`（完整构图）；它不回答“能否满足 demand”，coordinator 仍是唯一
   决定哪一帧被接受、哪个 demand 是当前目标的 owner。
2. `_retained_picture_stage(frame, state)` 只回答“屏幕上这些像素是什么”：非 `exact`
   → `temporary`；正在播放、或该画面恰为目标节目时刻**且构图与精确源取样（`_same_exact_sample`）
   都相同** → `frame`；否则 → `seeking`。`visual_status is FRAME` 且 `frame.exact is False`
   的实时临时画面同样归 `temporary`。Program 时间相同但构图或取样不同时永远不会回 `frame`。
3. `_same_layer_stack` 只拥有“有序层栈的合成输入身份”（含调色/效果/LUT/转场）；
   `_same_video_contribution` 在同一 generation 上复用它判断已接受帧是否仍描述当前状态；
   `_same_composed_picture` 在其之上再加入 Timeline/Canvas/字幕/图文（仍只允许 sample 不同）；
   `_same_exact_sample` 只比较每层的精确源取样身份（`sample_time`）。后两者组合用于“复用屏幕像素”
   的两处（保留与“同刻是否就是目标画面”）。
4. 精确帧被接受后 `_qt_av_frame` 被替换，徽标随即回到不可见的 `frame`；临时提示不会
   残留，也不存在第二条新鲜度 oracle（沿用 §32.3 的按输入发布键）。
5. 诊断全文新增 `frame_exact=`（`true`/`false`/`none`），可见诊断投影不变，不改变行宽
   行为（§33）；不新增轮询，不写入 Project/history/dirty/revision。

### 38.4 证据

真实素材、正式 Workspace、offscreen 1920×1080（同一代码态）：

| 场景 | 首个反馈 | 反馈内容 | 精确帧 | 徽标 |
| --- | --- | --- | --- | --- |
| 代理生成中，离散 seek 到 120 s | 218 ms | 保留 0 s 画面 | 12 416 ms | `Seeking exact frame` |
| 代理生成中，拖动 100→110→120 s | 238 / 248 / 26 ms | 临时画面 / 临时画面 / 精确缓存命中 | 松手 ~10 ms（目标已精确） | `Temporary picture` → `Frame` |
| 代理 READY，离散 seek 到 120 s | 10 ms | 保留 120 s 画面 | 113 ms（`proxy`） | `Frame` |
| 代理 READY，拖动 60→90 s | 12 / 15 ms | 保留上一画面 | 34 / 24 ms（`proxy`） | `Seeking exact frame` → `Frame` |
| 合法回退 ORIGINAL（`off`）拖动至 105 s 后松手 | 220 ms（临时画面） | 借用关键帧（真实来源 PTS 0 s，`exact=false`） | 10 402 ms | 松手后 10.4 s 一直显示 `Temporary picture`，随后 `Frame` |
| 同一次 105 s 松手，修复前对照 | — | **清空画面** | 12 215 ms | 无（`LOADING`） |
| READY 接管（`off`→`auto`，200 s 原始解码在飞） | — | 切换后 56.6 ms 得到 200 s 精确 `proxy` 帧，pending 清空 | 56.6 ms | `Frame` |

- 确定性回归：新增 `tests/ui/test_qt_preview_seek_feedback_semantic.py`（真实控件与真实
  面板：paused seek 保留画面 + `Seeking exact frame` + 目标时间/精确帧替换；
  拖动得临时画面（真实来源 PTS、`exact=false`）+ `Temporary picture`，松手后精确 demand
  仍在飞（`_video_request_pending.approximate_scrub is False`）、临时画面不得结束它，
  精确帧替换并清提示；Project/history/dirty/revision 逐次不变）、
  `tests/ui/test_qt_preview.py`（`test_reference_panel_keeps_the_last_picture_for_a_paused_seek`、
  `test_reference_panel_names_a_retained_temporary_picture`；并在
  `test_reference_panel_non_frame_state_clears_cache_and_rejects_stale_frame` 中删去
  `paused+loading` 一项——该形态现在按契约保留，GAP/OUTSIDE/ERROR/CLOSED 仍清空）、
  `tests/ui/test_qt_translation.py`（两条新文案的 zh_CN 与英文回退）。
- 复审修正（2026-11-10，同一任务内返修）：§38.2/§38.3 的保留判据由“同一 layer stack
  （缺调色/效果/LUT/转场）”收紧为 `_same_composed_picture`，并统一徽标投影入口。新增回归：
  `tests/ui/test_qt_preview.py`
  （`test_reference_panel_clears_an_edited_composition_instead_of_the_target` 参数化覆盖
  调色/效果栈/转场权重/字幕 cue：同 Program 时间改动后旧像素被清空、徽标不为 `frame`/
  `seeking`，改动后构图自己的精确帧再接管；同一用例先用“构图不变、仅 sample 变化”对照，
  证明没有过度收紧；
  `test_provisional_verification_keeps_the_picture_nature`：`Temporary picture / Verifying
  media`、暂停提示组合、校验结束后仍为 `Temporary picture` 而非 `Loading`、精确帧到达后
  回到不可见的 `Frame`）、
  `tests/ui/test_qt_preview_seek_feedback_semantic.py::test_a_same_time_colour_edit_never_keeps_the_old_picture`
  （真实 Color Inspector 字段 + 真实面板 + 端口注入延迟：同 Program 时间的调色编辑后
  `has_preview_image is False`、徽标不是 `frame`/`seeking`，随后该构图自己的精确帧接管）、
  `tests/ui/test_qt_translation.py::test_composed_stage_badge_keeps_the_picture_nature_in_zh`
  （`临时画面 / 正在完整校验素材`、`正在定位精确画面`）。
- 取样边界修正（2026-11-10，同一任务内第二次返修）：`_retain_previous_picture` 增加“同一 Program
  时间 + 不同精确源取样 → 不保留”，`_retained_picture_stage` 的 `frame` 判定同时要求
  `_same_exact_sample`。回归：`tests/ui/test_qt_preview.py`
  （`test_reference_panel_clears_a_new_exact_sample_at_the_same_program_time`：用真实
  `make_composite_scenario` + `TimelineEditor.slip_clip` 产生“同一节目时间、同素材/同构图、不同
  `sample_time`”的两份真实 demand，先断言只改了取样（其余合成输入逐值相同），再断言面板清空
  旧像素、徽标为 `loading`，新精确帧接管后回到 `frame`；同一用例末尾保留“跨时间 seek 仍保留并
  显示 `Seeking exact frame`”的对照）。
- 负向验证（同一代码态）：把 `_retain_previous_picture` 的 paused 分支改为 `return False`
  后，上述 4 条新用例全部失败（`has_preview_image is False`）；仅重复运行通过不算证据。
- 已有承重证据不变：`tests/ui/test_qt_preview_scrub_approximate.py`（借用帧与精确补交）、
  `tests/ui/test_qt_preview_scrub_coalescing_semantic.py`（合并与 release 落地）、
  `tests/app/test_av_preview_coordinator.py`（临时画面拒绝、新代次释放、有界缓冲）、
  `tests/ui/test_qt_proxy_policy_semantic.py`（代理 READY 无用户动作接管）。
- 证据边界：全部为 offscreen 接受节奏，不是物理 present、DPI/RHI、GPU 或声音证据。
  “显示旧画面更快”不是 seek 提速：同一目标在代理未可用时仍要付长 GOP 补解（120 s 约
  12.4 s、105 s 约 10.4 s），本批只消除这段等待里的闪黑与误导文案；用户报告的“代理已
  READY 但大窗口 1/2 档仍频繁加载”仍未被本批关闭。

## 39. Accepted后继：代理失败重试、回退 provenance 与重复 READY 的有界身份（2026-11-16 交付）

产品锚点：`PM-REQ-019`、`PM-REQ-024`、`PM-REQ-028A`/`028B`/`028C`。本节只补齐“代理生成
失败/回退/重复就绪通知”三类既有路径的可见性与有界性；不新增解码路线、状态 owner、时钟、
定时器、lease、兼容字段或第二产品路径，不改变代理触发策略、验证强度、解码超时、同步阈值、
质量档位、Project/history/dirty/revision/Recovery/Export，也不改变 Program/Timeline 的
既有播放头与 A/V 主时钟语义。

### 39.1 实测缺口（修复前）

- 代理生成失败只有 Media Panel 行徽标（`Proxy generation failed, using original media`），
  没有任何重试入口；用户只能改变代理模式或重新观察素材才可能再次请求。
- 回退原始媒体的 typed 事实（`decision`/`fallback_reason`/`decode_source_identity`）只存在于
  `AVPreviewFrame.decode_sources` 与内部策略反馈，Preview 诊断读出里看不到，用户与诊断文本
  无法区分“代理生成中/失败/不可用而回退”与“本来就没有代理”。
- 同一次 refresh 仍在飞时再次收到同一 `(Asset, proxy 制品)` 的 READY 会再提交一次，等于取消并
  重启正在回答当前画面的那次解码；请求数与解码工作量因此不再由 demand 决定。

### 39.2 决定

- **失败可重试，仍只有一个请求入口**：Media Panel 代理菜单新增 `Retry proxy generation`
  （`movix-media-panel-proxy-retry`）。它只在当前选择里存在 typed `failed` 状态的 Asset、且该
  标签对该 Asset 的模式不是 `off` 时可点；激活后逐 Asset 调既有
  `ProxyPolicyOwner.request_for(..., reason=ProxyTriggerReason.USER_RETRY)`，由既有
  scheduler/resolver/owner 重新生成与验证。`user_retry` 是既有闭合 reason 集新增的 typed
  token，只作诊断原因，不改变触发阈值；`off` 保持“只解码原始媒体”，不提供隐藏重试。
- **回退带 typed provenance**：`_av_diagnostics_text` 逐层追加
  `decode_source=<asset>:<original|proxy>`、`decision=`、`fallback=<typed reason>` 与
  `decode_source_identity=`，token 直接取既有 `DecodeSourceDecision`/`DecodeFallbackReason`；
  诊断文本是内部观察，按既有规则不翻译。`_av_diagnostics_projection` 在可见读出尾部追加
  同一来源的短投影（`source=<asset>:<kind>(<fallback>)`）。
- **诊断身份包含已接受画面**：诊断读出新增逐帧 provenance，所以 `diagnostics_key` 纳入
  `state.frame`；同一 demand 的原始/代理换源即使时钟与请求逐值相同也会重新发布读出。
- **重复 READY 按贡献有界**：守卫记录属于**当前 demand**（`_proxy_refresh_demand`），并按
  贡献 Asset 各存一项 `asset_id → 该 Asset 最近一次 READY 的 proxy_revision`
  （`_proxy_refresh_issued`），不是整个 demand 共用一个槽位。任一贡献的同一
  `(Asset, proxy_revision)` 重发 READY 在 refresh 仍未回答时不再提交；同一 demand 上
  A→B→A→B 交错通知也不会互相顶替。记录上限就是该 demand 的贡献数（同一 Asset 的新
  `proxy_revision` 覆盖旧项），demand 变化、`ERROR`/`CLOSED` 或关闭标签整体清空，画面已来自
  某 Asset 的代理时只清该 Asset 的项，因此不同 `proxy_revision`（重新生成的代理）、其他
  Asset 或后续 demand 的真实换源不受影响。

### 39.3 证据（真实 Workspace + 语义 Driver，offscreen）

- `tests/ui/test_qt_proxy_policy_semantic.py::test_a_failed_proxy_is_retried_from_the_media_panel`：
  第一次 encode 失败 → 行 `proxy_failed`；诊断读出含
  `decode_source=asset-uhd:original`、`decision=original_fallback`、`fallback=proxy_failed`；
  真实菜单动作 → 第二次 encode → `proxy_ready` → 已接受帧来源变 `proxy`；全程无 seek、无切档、
  无重新导入，Project 语义快照/history/revision/dirty 逐值不变。
- `tests/ui/test_qt_proxy_policy_semantic.py::test_a_repeated_ready_does_not_restart_the_refresh_it_already_asked_for`：
  解码 port 停驻时重复 READY 仍只有 1 次 refresh；关闭标签后守卫与 runtime 状态一起清空。
- `tests/ui/test_qt_proxy_policy_semantic.py::test_interleaved_ready_of_two_contributions_does_not_resubmit`：
  双轨重叠的两条贡献同时在 demand 中，解码 port 停驻后 A→B→A→B 逐条交错重发 READY 不增加
  refresh（仍为每个贡献各 1 次）；同 Asset 的新 proxy revision 仍触发一次刷新；切到下一帧
  （demand 变化）时记录整体释放，关闭标签后记录为空，Project 语义快照/history/revision/dirty
  逐值不变。
- `tests/app/test_proxy_policy_owner.py::test_a_failed_generation_is_retried_with_its_own_typed_reason`
  与 `::test_retry_is_refused_when_the_policy_is_off`：失败终态、重试 typed reason 与 `off` 拒绝。
- 文案：`tests/ui/test_qt_translation.py`（`重试生成代理`、失败提示、`user_retry` 原因）、
  `tests/ui/test_qt_ui_text_consistency.py`（catalogue 可达性与 `.qm` 一致）。
- 既有承重证据不变：`tests/ui/test_qt_preview_seek_feedback_semantic.py`、
  `tests/ui/test_qt_preview_stable_frame_semantic.py`、`tests/ui/test_qt_preview_proxy_source.py`、
  `tests/ui/test_qt_preview_demand_mailbox.py`。

### 39.4 负向对照（同一代码态，逐一撤销后回归失败，随后已恢复）

| 撤销 | 失败证据 |
| --- | --- |
| 移除 scheduler READY listener | `test_a_finished_proxy_re_answers_the_frame_on_screen` 与重试用例超时，最后观察到 `('original',)` |
| 把 `request_refreshed` 换回普通 `request()` | `test_a_ready_proxy_takes_over_only_the_clip_it_belongs_to` 的 refresh 计数为 0 |
| 删除 `_proxy_refresh_issued` 守卫 | 重复 READY 用例的 refresh 由 1 变 3 |
| 把按贡献的记录退回单槽位（整个 demand 只记最后一个 Asset） | 双贡献交错用例的 refresh 由 2 变 6（每个交错通知各取消并重启一次在途解码） |
| 把保留画面徽标固定为 `frame` | `test_a_blocked_paused_seek_keeps_the_last_picture_and_says_so`、`test_a_scrub_picture_stays_temporary_until_its_exact_frame_arrives` 失败 |
| 跳过失败终态发布（scheduler `_finish_failed` 不发状态） | 行永久停在 `Generating proxy media`，120 s 超时 |

### 39.5 边界

全部为本机 offscreen 接受节奏与真实媒体解码结果，不是物理 present、DPI/RHI、GPU、物理声音或
严格性能证据（`DEFERRED`）。“保留旧画面”不是 seek 提速；“代理 READY 自动接管”不是解码性能
提升。代理侧的策略与生成边界见
[优化计划 §19.9](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#199-代理失败重试与回退-provenance2026-11-16-交付)。

## 40. Accepted后继：有序层合成输入身份的唯一 owner 与两条规则（2026-11-17 交付）

产品锚点：`PM-REQ-019`、`PM-REQ-024`、`PM-REQ-064`/`064A`、`PM-UC-003`。本节收敛 AI runtime
接线前已经存在的同名重复判断；不新增状态、decoder、定时器、lease、兼容字段或第二产品路径，
不改变 Project/history/dirty/revision/Recovery/Export、Program 语义、解码 provenance、质量档位、
同步阈值或既有保留画面规则。

### 40.1 收敛前的重复与漂移

`app/av_preview.py`、`app/_program_preview.py` 与 `ui/qt/preview_panel.py` 各有一份
`_same_layer_stack`。三者都只比较“基础层身份 + 媒体身份 + Transform/Opacity”，但漂移为：

- A/V 版本遗漏 `transition_group`/`mix_weight`/`fade_color` 与 `effects`/`color`/`lut`；
- 两个 app 版本遗漏 `effects`/`color`/`lut`；
- 只有 `_program_preview` 的版本比较 `mix_weight`，而它正是 **lookahead 预取窗口**的唯一判据：
  一次 Cross Dissolve / Fade 期间逐帧权重都不同，于是转场内的同源预取窗口整体塌缩为 0，
  连续播放只依赖 in-flight merge 与解码余量。

### 40.2 决定：两条具名规则，一个 app owner

`movix.app.preview_identity` 唯一拥有有序层身份的两个判断，Qt 只消费不拥有：

| 规则 | 语义 | 使用的场景 |
| --- | --- | --- |
| `same_preview_compositing_inputs` | **相同合成输入**：逐层 Program 贡献身份、物理源身份、binding、observation revision、Core display transform、源 PAR 与**全部** Clip-owned 合成输入（Transform、Opacity、blend、effect stack、color、创意 LUT、transition group/**weight**/fade colour）逐值相等，只有精确源取样可不同 | Preview panel 的“保留同一构图画面”“同贡献已接受像素”；`AVPreviewCoordinator` 在同 Program 帧同档位重解出另一份 demand 时的重新提交判断 |
| `same_preview_decode_continuation` | **同一 decode 续跑**：同上，但允许精确取样**和** `mix_weight` 不同（转场逐帧权重不是不同的层栈） | lookahead 预取窗口、连续播放 in-flight merge、cut prewarm |

“相同精确源取样”（`sample_time` 逐层相等）、“当前 generation/Timeline/Canvas”与“屏幕像素是否
仍可保留”继续由各自消费方判断，不并入上述两条规则；`movix.ui` 的 demand 值不变。转场权重只对
“这是不是同一幅画”成立，对“同一批解码器能否续跑”不成立，因此严格像素相等条件不得施加到预取
或背压路径。

### 40.3 证据与边界

- `tests/app/test_preview_identity.py`：逐项合成输入（含 effect/color/LUT/transition 权重与
  fade colour、PAR、binding、revision、层序、层数）各自单独变化都判定为不同画面；仅取样变化时
  两条规则都为真；仅 `mix_weight` 变化时“相同合成输入”为假而“decode 续跑”为真。
- 同一文件内的真实 coordinator 回归：转场内部 lookahead 仍产生预取（每条预取 demand 都是同一
  `transition_group`、另一个 `mix_weight`），连续播放下一转场帧仍被 merge 而不是重新提交；
  把上述任一路径改回严格规则后这两个用例都失败（已作负向对照）。
- `tests/app/test_av_preview_coordinator.py`、`tests/app/test_preview_cut_prewarm.py`、
  `tests/app/test_preview_quality.py`、`tests/app/test_av_preview_quality.py` 与
  `tests/ui/test_qt_preview_stable_frame_semantic.py` 的既有语义不变。
- 全部为本机自动证据；物理 present、DPI/RHI、声音与严格性能仍为环境 `DEFERRED`。转场吞吐的
  提升是“预取窗口恢复”的推理结论，不作帧率或落帧量化声明。
