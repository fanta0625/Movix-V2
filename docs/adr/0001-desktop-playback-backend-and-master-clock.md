# ADR-0001：桌面 playback backend 与 master clock

- 状态：已接受
- 日期：2026-07-16
- 战略终审日期：2026-07-16
- 实施授权：v0.10.3“PyAV 连续音频后端与 Qt QAudioSink adapter”已获授权
- 实施状态：v0.10.3 已于 2026-07-16 完成，单设备验证记录见本文末
- 产品接入状态：v0.10.4 已完成并于 2026-07-16 通过用户真实窗口与可听验收；v0.10 全阶段完成，ADR 决策未变化
- 适用范围：Movix v2 第一代 Qt 桌面产品的 v0.10 带声音 A/V 同步预览
- 相关文档：`docs/architecture/MOVIX_V2_V0_10_PLAN.md`、`docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md`、`docs/app/AV_PREVIEW_COORDINATION_V0_1.md`

> 2026-09-23 后继方向：[ADR-0011](0011-independent-contribution-program-preview-engine.md) 接受独立视频/多音频贡献驱动的本地执行边界；未实施的 [ADR-0010](0010-rust-program-preview-video-decode-backend.md) 视频 session 单点切换方案已被取代。当前生产仍使用本文第一代 backend；只有后继方案原子接线并删除受影响旧路径时，对应视频/音频 backend 条款才按实际切换范围被 supersede。`processedUSecs` master observation、输出格式协商及 EOS/underrun 行为在各自替代前继续有效。不声称本文某个性能 replacement trigger 已触发。

## Context

v0.10.1 已固定平台无关的节目选择、sample ownership、绝对 Timeline output grid 与 resampler phase 契约；v0.10.2 已固定平台无关的 A/V transport、`processed_duration: Time` observation、buffer/sync/EOS、generation/device epoch 与 deterministic fakes。v0.10.3 将首次把这些纯契约接到真实 PyAV、Qt Multimedia 和桌面音频设备，因此需要在实施前明确第一代 backend、master clock、输出格式、替换条件与真实设备证据门槛。

本 ADR 只选择真实桌面 adapter 的实现边界，不创建新的领域或格式真相。以下既有契约不由本 ADR 改写：

- `Q_R(t) = ceil(t * R)` 与半开 sample ownership；
- 绝对 Timeline output grid；
- `timeline_time = T0 + ((p - physical_first_presentation_time) - S0)`；
- 每个 output frame `k` 必须对应既有 `source_time(k)`；
- Core Stream ID 不等于 container stream index，unbound 不回退唯一物理流；
- 音频 `source_range` 保持精确逻辑 `Time`，sample 量化不写回 Project/history；
- Project/history 不保存 decoder、resampler、PCM、device、clock、buffer 或 transport 状态。

官方 API 给出的事实边界是：

- Qt 6.8 的 [`QAudioSink`](https://doc.qt.io/qt-6.8/qaudiosink.html) 提供写入音频输出的接口；无参 `start()` 返回可由应用写入的内部 `QIODevice`，并暴露 `bytesFree()`、`bufferSize()`、`state()`、`error()`、`processedUSecs()` 与 `reset()`。请求的 buffer size 不保证等于启动后的实际 size；`reset()` 会立即停止并丢弃 pending audio。
- Qt 只把 `processedUSecs()` 定义为自 `start()` 起已经 processed 的音频数据时长。文档没有把它定义为精确 PCM frame counter，也没有承诺它等于声学 DAC/扬声器呈现时间。因此，把它限制为 processed-duration observation 是 Movix 对未承诺语义的保守适配，而不是对 Qt API 的额外精度推断。
- 同一份 Qt 文档说明 `elapsedUSecs()` 会包含 Idle 与 Suspend 时间，因此它不能替代 processed-duration master observation。
- `QAudioSink` 的 `IdleState` 可能由 underrun 产生，所以 sink idle 本身不足以证明 EOS。
- Qt 6.8 的 [`QTimer`](https://doc.qt.io/qt-6.8/qtimer.html#accuracy-and-timer-resolution) 可能因系统繁忙而晚触发，且超时积压时只发出一次 timeout；它适合调度唤醒，不适合成为媒体 master clock。
- [`QAudioDevice`](https://doc.qt.io/qt-6.8/qaudiodevice.html) 的 sample rate、channel count 与 sample format 支持组合取决于具体设备；范围查询不能证明某个组合可用，精确候选必须交给 `isFormatSupported()` 验证。
- PyAV 的 [`AudioResampler`](https://pyav.org/docs/stable/api/audio.html#audio-resamplers) 可转换 sample rate、channel layout 与 sample format；FFmpeg [`libswresample`](https://ffmpeg.org/libswresample.html) 提供底层 resampling、rematrixing 与 sample format/packing conversion。两者只提供媒体转换能力，不替 Movix 决定 Timeline phase、sample ownership 或 segment 边界。

## Decision

### 1. 第一代桌面 backend

第一代 Qt 桌面 playback backend 采用（当前仍是生产实现；未来按 [ADR-0011](0011-independent-contribution-program-preview-engine.md) 分 owner 原子替换）：

```text
PyAV decode/demux
        ↓
PyAV AudioResampler / FFmpeg libswresample
        ↓
bounded PCM blocks（纯 bytes + exact Time/sample-index DTO）
        ↓
PySide6 QAudioSink 无参 start() 返回的 QIODevice
        ↓
桌面默认音频输出设备
```

具体责任边界：

- `movix.media` 的私有 PyAV backend 负责严格物理 stream selection、decode、Timeline phase rebase、resample、sample-window crop 和连续 PCM block 生成；PyAV `Container`、`Stream`、`Frame`、`AudioResampler` 等对象不越过该边界。
- `movix.ui.qt` 通过 `movix.media` 的公开 playback/backend API 消费纯请求、PCM 与错误 DTO，并负责 `QAudioDevice`/`QAudioFormat` 协商、`QAudioSink`、内部 writable `QIODevice`、短小非阻塞 PCM pump、Qt state/error 转换与 QObject 生命周期；Qt 对象不进入 `movix.media` 或 `movix.app`。
- `movix.app` 只依赖 `movix.media` 的公开纯值/playback API 和纯端口，不直接导入 PyAV 或 PySide6。它继续拥有唯一 A/V transport 状态机、generation/device epoch、sync 与组合 EOS 判断。
- composition root 组装 app coordinator、PyAV backend 和 Qt adapter；QGraphicsItem、Qt timer、audio device 与 worker 均不是 Project 真相。
- decode/resample 在 worker 执行；`QAudioSink` 和 `QIODevice` 由 Qt GUI thread 拥有。跨线程只传 immutable request/result、detached image、PCM bytes、exact `Time`、absolute output indexes、generation/epoch 与错误 DTO。

本阶段使用 Qt 6.8 已有的无参 `QAudioSink.start()` + writable `QIODevice` push 路径。[Qt 6.11 `QAudioSink`](https://doc.qt.io/qt-6/qaudiosink.html) 才新增的 audio-thread callback API 不属于当前 `PySide6>=6.8,<7.0` 的共同 API，v0.10.3 不使用它。

### 2. 有声 run 的 master clock

只要本次 run 的剩余 Timeline 存在 linked original audio，有声 session 就以 audio device 的 `processed_duration: Time` observation 为 master。adapter 将当前 device epoch 的 `processedUSecs()` 转为纯值：

```text
raw_processed_duration = Time(processed_microseconds, 1_000_000)
```

app 只消费该 observation，并按 v0.10.2 契约做非负验证、单调钳制及 submitted-duration 上限钳制。明确 epoch discontinuity 时重建 `device_epoch`，不把跨 epoch 数值拼成伪连续设备计数。

该 observation 的语义严格限制为：

- 它不是精确 `played_frame_count`；
- 不从整数微秒反推出或命名为精确已播放 PCM frame 数；
- 它不是声学 DAC、扬声器或听者位置的 sample-exact presentation timestamp；
- pause 保存的是设备 observation 精度下的 exact continuous `Time`，不是声学 sample-exact 时间戳；
- absolute output sample indexes 只负责 PCM ownership、连续性、queue/buffer 校验与 submitted range，不负责报告已经听到的 sample。

deterministic fake device 可以在内部按精确 frame 推进，但对 app 必须通过同一个 `processed_duration: Time` observation 与纯 sink state 端口报告，不能让 fake-only frame counter 形成第二套公开 clock 语义。

`QTimer` 只触发 coordinator pump、状态采样和视频调度。QTimer timeout 的触发时间、wall clock 或 video frame arrival 都不得取代有声 run 的 master observation。只有整次剩余 run 不存在任何未来 linked audio 时，才使用 v0.10.2 已定义的 monotonic silent fallback。

### 3. 输出格式协商

候选顺序固定为：

1. `48_000 Hz / stereo / Int16`；
2. 若首选失败，只考虑当前设备 `preferredFormat()`：sample rate 必须为正，channel count 必须是 1 或 2，sample format 必须能明确映射为 `UInt8`、`Int16`、`Int32` 或 `Float`。

每个完整 `QAudioFormat` 候选，包括符合上述限制的 `preferredFormat()`，都必须逐一调用当前 `QAudioDevice.isFormatSupported(candidate)`。只有返回 true 的完整组合才可选择。实现不得从 min/max sample rate、min/max channel count 或 supported sample formats 推测笛卡尔积组合，也不得把 surround 静默降为 v0.10 承诺。

设备切换后必须取得新的 `QAudioDevice` snapshot 并重新逐候选验证，不沿用旧设备的成功结果。

### 4. EOS、underrun 与生命周期

有声 run 的 EOS 是组合条件，必须同时满足：

1. 计划到 Timeline duration 的全部 output range 已提交；
2. app/adapter 无待提交 PCM、无 pending decode/resample、无后续 segment；
3. 单调钳制后的 processed-duration observation 在其报告粒度内达到本 epoch submitted duration；
4. sink state 表示 drained/idle 或该 backend 的等价完成状态；
5. sink 没有 audio error。

缺少任一条件都不能仅凭 `IdleState`、submitted output 或 processed observation 单独宣布 EOS。`IdleState` 且仍有 pending/decode 或未满足 submitted/processed 条件时按 underrun 处理。seek、edit、refresh、retry 与 close 必须先 `reset()` 旧 sink/PCM，再建立新 generation/device epoch；stale PCM、frame、error 与 finished 事件不得改变当前状态。

### 5. 阶段调优默认

以下只是 v0.10 的初始工程调优值：

| 参数 | 初始值 |
| --- | --- |
| PCM block target | 20 ms |
| minimum preroll | 100 ms |
| low/high watermark | 60 / 250 ms |
| hard queue cap | 500 ms |
| requested sink ring | 100 ms 等价 bytes |
| soft sync | `max(1 video frame, 40 ms)` |
| hard sync | `max(3 video frames, 100 ms)`，持续 100 ms 才 hard rebuffer |

这些值没有真实设备验证证据，不是已验证结论，不进入 Project、Project JSON、Simple Plan、history 或永久公共/wire 格式。v0.10.3 可以凭可复现的设备证据调整；调整时必须同步本 ADR 的验证记录、实现默认与测试默认，并保留设备、OS、Qt/PyAV/FFmpeg 版本和测量方法。

### 6. 适用平台范围与依赖

本决定只约束第一代 Qt 桌面产品。它不决定 Android/iOS 或其他未来移动端媒体栈；移动端可以在保持 Core、Project、sample/phase 与 app 端口契约的前提下采用不同 native backend，并另做架构决策。

本决定不新增或升级依赖：

- PyAV 继续使用仓库现有 `av>=16.0,<18.0`；
- PySide6 继续使用仓库现有 `PySide6>=6.8,<7.0`；
- 未经战略确认，不得升级 PyAV、改变版本范围或引入 PortAudio/sounddevice、miniaudio binding 等新 package。

## Alternatives considered

### QMediaPlayer

[`QMediaPlayer`](https://doc.qt.io/qt-6.8/qmediaplayer.html) 适合播放单一 media source，但其公开 position 以毫秒表示，track 通过播放器内部列表和 active-track index 选择，buffer/seek/clock/resample 主要由 backend 内部拥有。Movix 需要跨多个 Asset、Clip、hard cut 与 gap 保持精确有理 Timeline、严格 container global binding、绝对 output grid 和可验证 phase；把这些规则适配到 QMediaPlayer 会引入第二套不可充分观察的 timeline/track/clock 真相。因此不选作 v0.10 backend，也不作为失败时的静默 fallback。

### PortAudio / python-sounddevice

PortAudio 提供 stream time 与 callback timing，官方也把它们用于音频与显示同步；[`Pa_GetStreamTime`](https://portaudio.com/docs/v19-doxydocs/utility_functions.html) 和 [`PaStreamCallbackTimeInfo`](https://files.portaudio.com/docs/v19-doxydocs-dev/structPaStreamCallbackTimeInfo.html) 比 QAudioSink 暴露更底层的设备时间边界。[`python-sounddevice` RawOutputStream](https://python-sounddevice.readthedocs.io/en/latest/api/raw-streams.html) 可通过 callback 或 raw buffer write 使用 PortAudio。

当前不选的原因不是能力不足，而是它会新增 Python/native runtime dependency、独立 device enumeration/lifecycle/thread callback 与发布负担，并让 Qt 桌面产品同时维护两套多媒体生命周期。现有 PySide6 已提供 QAudioSink，先验证现有栈更符合 v0.10 的最小依赖范围。若 QAudioSink observation 或稳定性触发下述替换条件，PortAudio/sounddevice 是优先 spike 候选之一，但引入前仍需单独战略确认与 ADR 修订。

### miniaudio

[`miniaudio`](https://miniaud.io/docs/manual/index.html) 提供跨平台低层 device callback、format/channel/rate 配置、buffer 与 PCM frame 级 engine 能力，decode 与 device 也可分离。当前不选是因为仓库没有其 Python binding/FFI 与发布链路；采用它会新增并重新拥有 native backend、device/thread callback、包装层和打包验证，且不能复用当前 Qt Multimedia 生命周期。它保留为未来独立 spike，而不是 v0.10 的同时备用 backend。

### QTimer 或 wall clock 作为有声 master

不选。QTimer 的触发可能晚于请求时间，wall clock 也无法观察设备实际 processed progress。二者只负责唤醒与诊断；silent-only run 的 monotonic fallback 是明确例外，不是有声 run 的降级 master。

## Consequences

正向后果：

- 复用仓库已有 PyAV/PySide6 optional runtime，不增加 package 或修改版本范围；
- PyAV/FFmpeg 负责成熟的 demux/decode/resample，Movix 只实现与 Timeline 强绑定的 selection、phase、ownership 和协调；
- app 的纯端口与 deterministic fakes 保持有效，真实 Qt/PyAV 对象不会污染 Core、Project 或 history；
- master observation、EOS 与 stale/reset 规则可以直接映射到 v0.10.2 已有状态机；
- Qt 桌面选择不会锁定未来移动端。

代价：

- v0.10.3 必须实现和验证两条真实异步 pipeline、bounded PCM queue、Qt GUI-thread pump 与严格取消/关闭；
- `processedUSecs()` 只给 processed-duration observation，无法声称 sample-exact acoustic clock，实际设备 latency 仍需 flash/tone 与可听 smoke；
- 不同 Qt platform backend 的 buffer、Idle/underrun、pause/reset 与 device-switch 行为可能不同；
- QIODevice push 需要按 `bytesFree()` 小步写入并记录实际 buffer，不能假定 requested ring 被采用；
- 格式 fallback 必须按设备逐个精确验证，测试和诊断比固定格式更复杂。

## Limitations

- v0.10.3 已取得一台 Windows USB 输出设备的技术测量结果，v0.10.4 正式产品路径与用户可听确认也已通过；但尚未形成多设备/多 Qt backend 矩阵，不能据此证明所有设备上的用户感知同步。
- `processed_duration` 不补偿未知的系统 mixer、driver、Bluetooth 或扬声器声学 latency；v0.10 不承诺专业校准或跨设备 sample-exact lip sync。
- 第一代 backend 只播放 visible linked original audio，不提供混音、音量、波形、J/L cut、变速追赶、audio-only program 或专业 transport。
- 本决定不处理恶意/损坏 codec 导致第三方调用长期不返回的进程级隔离；v0.10 仍采用 cooperative cancellation，不强杀 Python/FFmpeg worker。
- 本 ADR 已授权进入 v0.10.3 范围内的真实 backend、验证 fixture 与技术 smoke 实施；不授权改变依赖范围、改写非调优契约或提前实施 v0.10.4 正式 Qt UI 接入。

## Replacement triggers

只有在 v0.10.3 先完成可复现测量、尝试共同 API 内的正确 reset/epoch/buffer 调优并记录证据后，才评估替换 backend 或 clock。以下任一情况可触发新的 spike/ADR，而不是在实现中静默切换：

1. 在支持的 Windows/Qt 设备矩阵上，`processedUSecs()` 经合法单调钳制与 epoch 重建后仍持续不更新、产生不可解释 discontinuity，或无法稳定表达 pause/seek/EOS 所需的 processed progress。
2. 在 flash/tone fixture 上，经可复现的 buffer/scheduler 调优后仍反复超过当时采用的 hard-sync 门槛、产生持续可闻/可见漂移或频繁 hard rebuffer。初始 40/100 ms 数值是待调优起点，替换判断以 v0.10.3 有证据确认的阶段门槛为准。
3. 组合 submitted/pending/processed/sink-state 条件仍无法可靠区分 drain、underrun 与 EOS，导致提前结束、挂起或重复音频。
4. QIODevice push 在正常负载下仍出现不可恢复 underrun、无界 latency、阻塞 GUI、写入/`reset()` 后旧 PCM 可闻，或 rapid seek/edit/close 无法满足 generation/epoch 隔离和有界生命周期。
5. 逐候选 `isFormatSupported()` 后，目标桌面设备矩阵无法提供可接受的 mono/stereo 输出格式，且受限 fallback 不能在不改变产品契约的前提下覆盖。
6. `PySide6>=6.8,<7.0` 的最低/当前共同 API 或现有 `av>=16,<18` 范围无法实现已确认的 phase、lifecycle 与稳定性门槛；任何依赖范围变化必须先回流战略总对话。

触发后优先比较 PortAudio/sounddevice、miniaudio 或当时成熟的 Qt API，但替换不自动发生，也不改变既有 Core/app/sample-grid 契约。

## v0.10.3 validation obligations

v0.10.3 必须产生下列证据；任何关键假设失败都应停止实现扩张并回流战略总对话：

1. **版本与共同 API**：记录 OS、音频 backend/device、PySide6/Qt、PyAV 与 FFmpeg 版本；证明实现只使用 Qt 6.8 与当前允许版本的共同 QAudioSink/QIODevice API，不偷用更高最低版本。
2. **严格 binding 与 phase**：真实 PyAV fixture 覆盖 container global index/kind/format ID、unbound 不回退、非零/分数 `T0`/`S0`/first PTS/presentation offset、44.1↔48 kHz、相邻 hard-cut/segment phase；marker PCM 证明每个 output frame `k` 对应既有 `source_time(k)`，未重基 PTS 的反例必须失败。
3. **格式协商**：记录候选顺序和每次 `isFormatSupported()` 结果；证明 48 kHz stereo Int16 优先，fallback 只接受满足 rate/channel/sample-format 限制的当前设备 `preferredFormat()`，不使用范围笛卡尔积猜测；设备变化后重新验证。
4. **buffer 实际值**：记录 requested 与 start 后实际 QAudioSink buffer、block/preroll/watermark/cap；验证 queue 有界、audio refill 优先且 GUI pump 非阻塞。
5. **clock observation**：直接验证 `processedUSecs()` 到 `Time` 的 observation、轻微回退钳制、明确 discontinuity 重建 epoch、pause/resume 精度和 submitted-duration cap；测试、字段、日志都不得出现“精确 played frame”语义。
6. **EOS 与 underrun**：分别证明 output 已提交但 sink 未 drain 不提前 EOS、Idle 且仍 pending 是 underrun、真正 drain 的组合 EOS、短于一个 output sample 的零 frame window 可前进到下一 segment/EOS而不死循环。
7. **同步证据**：用可再生成的 flash/tone fixture 覆盖连续播放、hard cut、gap、相邻 Clip 与至少 30 秒 run；报告 skew、hard rebuffer/underrun 次数及测量方法。当前默认只能在这些证据后保留或调整，不能先写成“已验证”。
8. **取消与生命周期**：rapid play/pause/seek/edit/retry/close、device failure/切换与 stale result 测试证明先 reset 旧 PCM、旧 epoch PCM 不可写入/不可闻、worker cooperative close 有界且无 retained task。
9. **错误与只读性**：offline、decode/resample、format/device/open/write/fatal 错误按现有纯 DTO 映射；任何失败不改变 Project/history/dirty/cursor/saved_cursor，也不降级为静音或唯一流 fallback。
10. **决策回写**：把真实设备结果、保留或调整后的阶段 tuning 默认写回本 ADR、v0.10 计划和测试默认。若需要新增 package、升级 PyAV/PySide6、改变 version range 或改写非调优契约，立即停止并请求战略确认。

v0.10.3 的技术 smoke 与 v0.10.4 正式 Qt 产品路径/用户可听同步验收是互补证据；后者已于 2026-07-16 由用户确认通过。

## v0.10.3 validation record（2026-07-16）

本次实现与验证未改变本 ADR 的 backend、clock、依赖范围或非调优契约：

- 环境：Windows 11 `10.0.26200`、Python 3.13.14、PySide6/Qt 6.11.1、PyAV 17.1.0；FFmpeg libraries 为 libavutil 60.26.101、libavcodec 62.28.101、libavformat 62.12.101、libavdevice 62.3.101、libavfilter 11.14.101、libswscale 9.5.101、libswresample 6.3.101。
- 设备：`扬声器 (USB2.0 Device)`。逐候选验证的第一个完整格式 `48 kHz / stereo / Int16` 即由 `isFormatSupported()` 返回 true；未猜测能力范围组合，也未进入 fallback。
- buffer：请求 100 ms，即 19,200 bytes；`start()` 后实际值同为 19,200 bytes。20 ms block、100 ms preroll、60/250 ms 水位、500 ms cap 与现有 soft/hard sync 默认均保留，不因单设备结果升级为永久契约。
- fixture：可再生成的 32 秒 flash/tone MP4 及 30 秒 bound Project 覆盖连续播放、10 秒处 gap、10.48 秒恢复、20.48 秒相邻 hard cut 和组合 EOS。
- 真实 PyAV video + PyAV audio + QAudioSink 技术 smoke 连续运行 30.240 秒，实际解码 738 个视频帧并识别全部 30 个预期白闪 marker；run 包含 pause/resume、上述边界、EOS 后 20 次 rapid seek/reset 与 close。调度侧最大 video/master observation 差为 40 ms，underrun 0、hard rebuffer 0、warning 0、traceback 0，close 后 retained audio/video task 均为 0。该数值不是声学 latency 或 sample-exact 呈现测量。
- 自动测试覆盖严格 global binding/kind/format ID、unbound/offline、分数 `T0/S0` 与 first PTS/presentation offset、44.1↔48 kHz、相邻 segment phase、零 frame window、格式候选、processed-duration observation、stale generation/epoch、reset/close、真实短 QAudioSink drain，以及连续 PyAV video adapter 的实际 flash 解码与 replacement 过滤。

结论：当前证据没有触发 replacement trigger，也不支持调整阶段 tuning 默认。最低允许的 Qt 6.8 仅通过共同 API 约束与源码/契约检查，本机未安装 Qt 6.8；用户已确认本次正式产品 UI 可听体验通过，但其他 Windows 设备、Bluetooth/高延迟路径与设备热切换仍待后续矩阵验证。

## Official references

- Qt 6.8 [`QAudioSink`](https://doc.qt.io/qt-6.8/qaudiosink.html)
- Qt 6.8 [`QAudioDevice`](https://doc.qt.io/qt-6.8/qaudiodevice.html)
- Qt 6.8 [`QAudioFormat`](https://doc.qt.io/qt-6.8/qaudioformat.html)
- Qt 6.8 [`QTimer` accuracy and timer resolution](https://doc.qt.io/qt-6.8/qtimer.html#accuracy-and-timer-resolution)
- Qt 6.8 [`QMediaPlayer`](https://doc.qt.io/qt-6.8/qmediaplayer.html)
- PyAV [`AudioResampler` and `AudioFifo`](https://pyav.org/docs/stable/api/audio.html)
- PyAV [time model](https://pyav.org/docs/stable/api/time.html) and [stream model](https://pyav.org/docs/stable/api/stream.html)
- FFmpeg [`libswresample`](https://ffmpeg.org/libswresample.html)
- PortAudio [stream time](https://portaudio.com/docs/v19-doxydocs/utility_functions.html) and [`PaStreamCallbackTimeInfo`](https://files.portaudio.com/docs/v19-doxydocs-dev/structPaStreamCallbackTimeInfo.html)
- python-sounddevice [`RawOutputStream`](https://python-sounddevice.readthedocs.io/en/latest/api/raw-streams.html)
- miniaudio [device manual](https://miniaud.io/docs/manual/index.html)
