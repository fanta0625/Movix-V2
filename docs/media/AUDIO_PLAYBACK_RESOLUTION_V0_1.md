# Movix Audio Playback Resolution v0.1 契约

> 2026-10-18 当前音频增量：共享 Rust DSP 已消费 Element/Track 合并电平和显式源声道意图，并在最终饱和前生成随 PCM block 的 Track/master sample peaks。自动 mono/stereo 与显式物理索引选择的边界、增益、meter 和失败规则由 [Audio Mix Controls](AUDIO_MIX_CONTROLS_V0_1.md) 拥有；旧 unity-only 与全部多声道拒绝描述由本增量取代，waveform 多声道支持不在本次范围。

## 1. 文档状态与范围

- 状态：§§2–12保留为Movix v0.10.1-v0.10.4 linked-only历史路径；**§13及本任务已完成source-independent Audio Stream原子cutover；§14已实现共享多贡献mixer，Preview与Export在同一算法上执行完整有序audio contributions；§15固定共享decode/resample/mix的语言无关执行向量与证据分类；§16记录decode/resample/mix执行owner原子迁移到唯一Rust `movix._native.NativeAudioMixer`。** 当前decoder只消费Program/Media preflight批准的exact Audio Stream，不打开关联video，也不执行跨视频offset验证；完整Audio Product、meter、level/pan与正式GUI/声音验收不属于本批。
- 公共导入路径：`movix.app` 的 preview audio policy，以及 `movix.media` 的纯 sample/time API。
- 前置契约：当前Core/v0.4 Project Contract、`PROGRAM_SEMANTIC_EVALUATION_V0_1.md`、`PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md`与`MEDIA_PROBE_IMPORT_V0_1.md`。旧`TIMELINE_CORE_V0_2.md`及v0.1-v0.3格式只作Historical/Superseded背景。
- 阶段来源：`MOVIX_V2_V0_10_PLAN.md` 第 3、5、9、17 节。
- 真实来源：本文、`tests/app/test_preview_audio.py`、`tests/media/test_audio_time.py` 与 `tests/vectors/audio_playback/v0_1/` 共同固定公开行为。

本文只定义平台无关的节目解析、精确 sample-grid ownership 与 resampler 时间相位。它不定义 app transport/state machine、decoder、PyAV `AudioResampler` 接法、Qt、`QAudioSink`、设备时钟、PCM buffer、真实声卡、混音、导出或波形。

## 2. 模块与依赖边界

```text
Core Project + exact transport Time
        ↓
movix.app.resolve_preview_audio_at()       第一代产品节目政策
        ↓
immutable content / silence / outside
        ↓
movix.media.resolve_audio_sample_window()  纯 sample/time 消费计算
```

- `movix.core` 不依赖 `movix.app`、`movix.media`、PyAV、Qt 或音频设备。
- `movix.app` 的解析实现只依赖 Core 纯值与查询；它不导入 PyAV 或 PySide6。
- `movix.media.audio_time` 只依赖 Core 的 `Time` / `TimeRange` 和本包稳定错误类型，不导入 PyAV 或 Qt。
- 节目选择属于 app preview policy；sample window 和 physical PTS 映射属于 media 纯计算。
- 所有返回值均为不可变纯值，不返回 Project 实体引用、decoder、frame、buffer、device 或 clock。

## 3. 时间与 sample 术语

对一个已解析的 linked audio segment：

```text
Timeline range:        [T0, T1)
Audio local range:     [S0, S1)
Asset presentation:    [presentation_offset + S0,
                        presentation_offset + S1)

S1 - S0 == T1 - T0
```

本文区分：

1. Project 中的连续逻辑 `Time` / `TimeRange`；
2. 一次物理流消费中的 source PCM sample ownership；
3. 一次具体 `AudioOutputSpec` 上的 output PCM frame ownership。

多声道同一采样时刻的全部 channel sample 合称一个 output frame。第 2、3 类只存在于消费结果，不能写回 Project 或 history。

## 4. Preview audio resolution

### 4.1 公共 API

```python
class PreviewAudioSilenceReason(str, Enum):
    VIDEO_GAP = "video_gap"
    VISIBLE_VIDEO_UNLINKED = "visible_video_unlinked"
    VIDEO_ONLY_ASSET = "video_only_asset"


def resolve_preview_audio_at(
    project: Project,
    timeline_id: EntityId,
    at: Time,
) -> PreviewAudioResolution: ...
```

`PreviewAudioResolution` 是以下不可变纯值的联合：

- `ResolvedPreviewAudioContent`
- `ResolvedPreviewAudioSilence`
- `ResolvedPreviewOutsideTimeline`

### 4.2 节目选择

解析器只选择 `at` 处当前 visible video 的 `AVClipLink` original audio：

1. 视频层顺序沿用 `resolve_video_at()` 的 bottom → top 语义，最后一层为 visible video。
2. visible video 有合法 link 时，返回该 link 的 audio member；被覆盖的 lower linked audio 不播放。
3. visible video 未 link 时返回 `VISIBLE_VIDEO_UNLINKED` silence；同 Asset 中存在音频 Stream 也不得自行配对。
4. video-only Asset 返回 `VIDEO_ONLY_ASSET` silence。
5. 没有 visible video 返回 `VIDEO_GAP` silence。
6. unlinked audio、audio-only Track 和其他音频 Clip 不参与 v0.1 节目选择。

这是一项产品政策，不是 Core 的自动配对规则。

### 4.3 精确 transport position 与最大 segment

- `at` 必须是非负精确 `Time`，不要求对齐 Timeline edit rate。
- 实现只为调用既有 `resolve_video_at()` 把 `at` floor 到 edit-rate frame；返回的 audio `timeline_range.start` 和 `source_range.start` 必须重新精确裁到原始 `at`。
- content 的 `source_range.start` 为 `audio_clip.source_range.start + (at - audio_clip.timeline_range.start)`。
- result range 为从 `at` 到下一次 visible video 选择变化或 Timeline end 的最大连续半开区间。上层遮挡开始/结束、hard cut 和 gap 边界都会截断当前结果。
- `at >= timeline.duration` 返回 outside；`at == duration` 不属于 Timeline。

因此 pause/resume 或后续重锚不会把音频退回同一视频帧的起点。

### 4.4 Content 结果与 binding

`ResolvedPreviewAudioContent` 固定以下信息：

```text
timeline/link/track/clip/asset/stream IDs
linked video stream ID
URI
exact timeline/source/asset-presentation ranges
declared audio sample rate
audio/video ContainerStreamBinding | None
audio/video presentation offset
```

- Core Stream ID 只作为领域 ID，绝不能当作 container stream index。
- bound、unbound 和 mixed link 在领域解析层同样返回 content；解析器不推断或回退物理流。
- 后续物理消费者遇到 audio binding 缺失必须以既有严格 binding 语义返回 `media_binding_missing`，不能回退唯一 audio stream。
- `presentation_offset` 是 Core 保存的 Asset 相对偏移，不是重新打开媒体后观察到的物理首 PTS。

## 5. Output spec

```python
class AudioSampleFormat(str, Enum):
    UINT8 = "uint8"
    INT16 = "int16"
    INT32 = "int32"
    FLOAT32 = "float32"


@dataclass(frozen=True, slots=True)
class AudioOutputSpec:
    sample_rate: int
    channel_count: int
    sample_format: AudioSampleFormat
```

- `sample_rate` 必须是正整数。
- v0.1 只表达 mono 或 stereo；`channel_count` 必须为 1 或 2。
- `sample_format` 必须是 `AudioSampleFormat` 枚举实例。
- 本纯值不表示设备已经支持该格式。v0.10.3 的 Qt adapter 必须按阶段契约对每个候选调用 `QAudioDevice.isFormatSupported()`，不得从能力范围猜组合。
- 协商结果仅属于当前 playback session，不进入 Project/JSON。

## 6. 精确 sample-grid 契约

### 6.1 唯一量化规则

```python
def audio_sample_index_at_or_after(at: Time, sample_rate: int) -> int: ...
```

对非负精确 `Time t` 和正整数 rate `R`：

```text
Q_R(t) = ceil(t * R)
```

计算直接使用有理数整数 ceil，不得先转 float、毫秒或微秒。半开区间 `[a,b)` 在 rate `R` 上的规范 index range 为：

```text
[Q_R(a), Q_R(b))
count = Q_R(b) - Q_R(a)
```

这选择所有满足 `a <= n/R < b` 的 sample/frame。相邻 `[a,b)` 与 `[b,c)` 共享同一个 `Q_R(b)`，既不重叠也不产生累计一 sample 空洞。

例如：

```text
Q_48000(1001/30000) = ceil(1601.6) = 1602
```

Project 中的切点仍是 `1001/30000`，不会被改写为 `1602/48000`。

### 6.2 `AudioSampleWindow`

```python
def resolve_audio_sample_window(
    *,
    timeline_range: TimeRange,
    source_range: TimeRange,
    source_sample_rate: int,
    output_spec: AudioOutputSpec,
) -> AudioSampleWindow: ...
```

两个 range 必须从非负时间开始且 duration 完全相等。结果固定：

```text
source_start_sample = Q_Rsrc(S0)
source_end_sample   = Q_Rsrc(S1)
output_start_frame  = Q_Rout(T0)
output_end_frame    = Q_Rout(T1)
```

`source_sample_count` 和 `output_frame_count` 分别为对应 end-start。所有 index 均为非负整数，end 不属于窗口。

output grid 锚定绝对 Timeline，而不是每个 Clip 的局部 duration：

```text
timeline_time(k) = k / Rout
source_time(k)   = S0 + (timeline_time(k) - T0)
```

公开方法：

```python
window.timeline_time_for_output_frame(k) -> Time
window.source_time_for_output_frame(k) -> Time
window.physical_phase_time_for_output_frame(
    k,
    physical_first_presentation_time=first_pts,
) -> Time
window.timeline_time_for_physical_time(
    p,
    physical_first_presentation_time=first_pts,
) -> Time
```

`k` 必须满足 `output_start_frame <= k < output_end_frame`。绝对 output index 负责 PCM ownership、连续性和 buffer 校验，不表示设备已精确播放的 frame count。

`source_start_sample/source_end_sample` 只有在物理流已证明从首 presentation 起形成连续 sample grid 时，才能解释为物理 sample ordinal；否则 backend 必须按逐 sample PTS 判断 ownership 或失败。

## 7. Physical PTS 与 resampler phase

```python
def map_audio_physical_time_to_timeline(
    *,
    physical_time: Time,
    physical_first_presentation_time: Time,
    timeline_range: TimeRange,
    source_range: TimeRange,
) -> Time: ...
```

设物理 source sample 的精确 presentation time 为 `p`，重新打开且严格选择绑定流后验证的首 presentation time 为 `physical_first_presentation_time`：

```text
timeline_time = T0 + ((p - physical_first_presentation_time) - S0)
```

反向得到 output frame `k` 应对应的物理相位：

```text
p(k) = physical_first_presentation_time + source_time(k)
```

契约要求：

1. PyAV backend 后续送入 `AudioResampler` 的 input PTS/time base 必须按上述 Timeline 映射重基，或用测试证明数学等价。
2. 只选择 `[Q_Rsrc(S0), Q_Rsrc(S1))` 并把输出裁为目标 count，不足以证明 phase 正确。
3. 首个 owned source sample 的时间通常不等于首个 output frame 的 `source_time(k)`；语言向量明确保留此未重基反例。
4. hard cut 两侧可以 reset resampler，但每侧都必须从各自 `T0/S0/first PTS` 建立相位。
5. 连续引用同一 source 的相邻 segment 必须与一次连续映射具有相同边界 phase。
6. 本契约固定时间、ownership、count 和 phase，不要求不同重采样实现产生 bit-exact PCM 数值。

`physical_first_presentation_time` 可以为负或非零；它是一次物理媒体观察，不保存进 `AudioSampleWindow`、Project 或 history。Core `presentation_offset` 仍是独立的 Asset 相对逻辑值。

## 8. 错误语义

| 条件 | 稳定错误 |
| --- | --- |
| preview `at` 为负或不是 `Time` | Core `invalid_time` |
| Project/timeline/实体或既有 link 领域状态非法 | 对应既有 `CoreError` |
| sample boundary/rate 非法，range 起点为负或 duration 不同 | `media_audio_sample_mapping_invalid` |
| output rate、channel count 或 sample format 非法 | `media_audio_output_spec_invalid` |
| 查询的 output frame 不在窗口半开范围 | `media_audio_output_frame_out_of_range` |
| content 的物理 audio binding 缺失 | 本解析仍返回 content；后续物理消费返回 `media_binding_missing` |

本文不把媒体离线、decode、resample、设备或 sink 错误映射为 silence。这些错误在 v0.10.3 backend 契约中实现；gap、unlinked 和 video-only 才是规范 silence。

## 9. 只读、持久化与线程语义

- 所有 v0.1 API 都是同步纯计算，不启动线程、不打开文件、不缓存 decoder，也不访问音频设备。
- 调用前后 `Project.to_dict()` 必须相等。
- `AudioClip.source_range` 保持原始精确逻辑 `TimeRange`；sample 量化只出现在 `AudioSampleWindow`。
- Project JSON v0.2 与 Simple Plan JSON v0.1 均不增加字段。
- Project/history 不保存 resolution、window、binding 推断、output spec、physical first PTS、decoder、resampler、buffer、device、clock 或播放状态。

## 10. 语言无关向量与验收范围

向量目录：

```text
tests/vectors/audio_playback/v0_1/*.json
```

schema 固定为 `movix.audio_playback.vector.v0.1`。向量覆盖：

- exact ceil、半开区间与 30000/1001 + 48 kHz = 1602；
- 绝对 Timeline output grid 与相邻 partition；
- 44.1 kHz ↔ 48 kHz 双向 rate conversion；
- 非零/分数 `T0`、`S0`、physical first PTS 与 Core presentation offset；
- `source_time(k)`、physical phase、相邻连续 source phase；
- 未重基 PTS 但 output count 正确的反例；
- Program贡献不受top-visible video overlay、link或unlink影响；零贡献、gap、video-only与outside保持区分；
- exact Audio Stream的bound/unbound resolution、source sample rate、physical first PTS与Project只读；mixed binding另由直接单测固定；
- 负时间、非法 rate/spec、duration mismatch 与 output end-exclusive 错误。

Python 参考适配器位于 `tests/app/test_audio_playback_vectors.py`。向量不是服务 wire format，也不承诺 PCM bit-exact。

## 11. v0.10.3 PyAV 消费结果

v0.10.3 已在 `movix.media` 公开以下纯值/入口：

- `PyAVAudioDecodeRequest`：一个已解析 content segment 的严格物理 binding、精确 Timeline/source range、presentation offset、输出格式与 block target；
- `DecodedPCMBlock`：半开、连续的 absolute output frame indexes 与 immutable bytes；
- `DecodedAudioSegment`：规范 `AudioSampleWindow`、物理 A/V first PTS、phase time base、首个重基 input time 与完整 bounded blocks；
- `decode_audio_with_pyav()`：同步 worker-side decode/resample 函数；PyAV 对象不越过调用边界；
- `AudioDecodeCancelled`：协作取消信号，不映射为媒体失败。

backend 按 binding 的 container global index、kind 与可选 format ID 严格选流；unbound、offline、sample-rate/presentation-offset mismatch、decode/resample/PTS/内容不足均结构化失败，不回退唯一流或填充内容静音。每个 input frame PTS 按本文 Timeline 映射重基后送入 `AudioResampler`，最终只保留绝对 output grid 的规范窗口；不同 resampler 的 PCM bit pattern 仍不属于契约。

零 output-frame window 返回合法空 block tuple；非空窗口必须由从 `output_start_frame` 到 `output_end_frame` 的连续 blocks 完整覆盖。默认 block target 为 20 ms，只是 v0.10 工程调优值。

## 12. 后续阶段边界

- v0.10.2 已实现 app A/V transport/state machine、fake clock/device/decoder、processed-duration observation、sync 和组合 EOS；公开行为见 `docs/app/AV_PREVIEW_COORDINATION_V0_1.md`。
- v0.10.3 已实现 PyAV decode/resample phase、严格物理 binding、QAudioSink adapter、设备格式逐候选验证、buffer/worker/cancel 生命周期和真实 fixture；Qt adapter 不改变本文纯映射契约。
- v0.10.4 已接入正式 Qt transport并通过自动/offscreen、短真实 QAudioSink controller测试，以及用户于 2026-07-16 确认的真实窗口/audible sync人工验收；v0.10 已最终完成。
- 桌面 playback backend/master clock ADR 是 v0.10.3 前置门槛，不阻塞本 v0.1 契约或已完成的纯 v0.10.2 状态机。

## 13. Accepted后继：source-independent Audio Stream decode

### 13.1 owner与输入交接

`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`锁定以下单向交接：

```text
Program exact audio contribution
    -> MediaObservationOwner + shared consumer preflight
       （binding、首PTS、presentation offset、sample rate、revision比较）
    -> final consumer READY
    -> movix.media exact Audio Stream decoder
       （只解码已批准binding并执行sample/time映射）
```

- Program拥有哪项Audio Clip/Stream在何时贡献；它不打开媒体。
- Workspace唯一`MediaObservationOwner`拥有物理观察；shared preflight把Program dependency与冻结observation逐字段比较，并继续使用现有`SOURCE_PRESENTATION_TIMING_MISSING`、`SOURCE_DECLARATION_FACT_MISSING`、`SOURCE_DECLARATION_MISMATCH`及binding/revision issue。
- `movix.media` decoder只拥有READY后一个exact Audio Stream的同步decode/resample执行。它不选择Program contribution、不执行admission、不更新observation/baseline，也不打开或验证任何关联Video Stream。
- Preview与Export可以传入不同`AudioOutputSpec`并使用不同realtime/offline executor，但两者必须从同一Program contribution及同一Media/preflight事实生成请求。

### 13.2 同一decode DTO家族的目标形状

后继原子cutover修改现有`PyAVAudioDecodeRequest`与`DecodedAudioSegment`，不创建兼容request、adapter或第二decoder：

```python
@dataclass(frozen=True, slots=True)
class PyAVAudioDecodeRequest:
    media_path: Path
    timeline_range: TimeRange
    source_range: TimeRange
    binding: ContainerStreamBinding
    physical_first_presentation_time: Time
    source_sample_rate: int
    output_spec: AudioOutputSpec
    block_target: Time = Time(1, 50)
```

`binding`必须是preflight已批准的exact AUDIO binding；`physical_first_presentation_time`与`source_sample_rate`必须来自同一次冻结physical observation并已完成presentation offset、declaration与revision比较。request删除`presentation_offset`、`linked_video_presentation_offset`、`declared_sample_rate`、`linked_video_binding`；decoder不得从container顺序、唯一流或extension fallback选流。

目标`DecodedAudioSegment`继续返回`AudioSampleWindow`、该Audio Stream的`physical_first_presentation_time`、phase time base、首个重基input time和bounded blocks，但删除`linked_video_first_presentation_time`。物理frame PTS仍用于该Audio Stream内部的phase、continuity与bounded ownership；观察到的frame违反冻结首PTS/sample rate或PTS连续性时是runtime decode失败，不触发关联video检查，也不得反写Project或MediaObservationOwner。

### 13.3 timing与旧跨视频校验处置

`physical_first_presentation_time`继续是source local time `0`的物理基准，目标映射仍为：

```text
timeline_time = timeline_range.start
              + ((physical_pts - physical_first_presentation_time)
                 - source_range.start)
```

Core `presentation_offset`继续是Asset内的声明事实，但其与物理observation的比较只在Media admission/shared preflight完成；decoder不再携带或比较该字段。sample rate与expected/observed revision同理。

旧`media_presentation_offset_mismatch`曾由`movix.media.playback_audio`通过“audio first PTS - linked video first PTS”与两条Core offset之差比较产生。source-independent decoder原子cutover已删除media producer、Preview/Export consumer mapping与旧测试oracle，不迁移到Program、Preview、Export或Diagnostics，也不新增替代错误码；application entry和Local Diagnostics的既有非目标allowlist按本批边界保持不变。缺失/不匹配继续由现存Media/preflight timing、declaration、binding、sample rate与revision issue拥有；READY后的audio PTS/decode/discontinuity错误继续由现有runtime错误拥有。

本设计批不修改`LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md`或Diagnostics源码。后继删除旧producer时仍复用唯一observer/runtime/writer/redactor、四profile和strict Entry grammar；不得借删除旧code建立第二日志路线。

### 13.4 执行结果矩阵

| 情况 | 结果 |
| --- | --- |
| exact Audio binding、冻结timing/rate/revision全部通过 | decoder只打开该container并严格选择该Audio Stream |
| audio-only、独立audio或linked audio | decoder请求形状完全相同；`AVClipLink`和video不存在于输入 |
| binding缺失/错kind/错index/错format，或timing/rate/revision未通过 | final preflight BLOCKED；不得调用decoder |
| READY后文件消失、selected audio stream改变、decode/resample/PTS失败 | structured media/runtime failure；不fallback、不填静音、不打开video复核 |
| cancellation | `AudioDecodeCancelled`，不是媒体失败，不产生Project/history/dirty变化 |
| 零贡献 | 不创建decode request；由Program规范静音拥有 |
| 两项及以上且mixer未ready | final preflight因`AUDIO_CONTRIBUTION_MIX`阻塞；不得逐项启动decoder后丢弃或选择结果 |

### 13.5 当前实施与剩余停止线

Program最终DTO、Preview/Export consumer、shared preflight和source-independent decoder request/backend已在同一破坏性cutover完成：`PyAVAudioDecodeRequest`只接收批准的Audio binding、物理首PTS、source sample rate及既有时间范围，`DecodedAudioSegment`不再携带关联video事实。多贡献mixer已由§14在同一`movix.media` owner内实现并接入Preview/Export；正式产品/GUI/物理声音验收仍是剩余停止线。

物理 decode/resample 执行已从 PyAV 原子迁移到唯一 Rust DSP owner `native/movix_native/src/audio.rs`（公开为 `movix._native.NativeAudioMixer.decode_segment`）。`movix.media.playback_audio.decode_audio_with_pyav` 保留同名公共 DTO 与入口，但只把已校准请求映射到 native decoder，不再包含任何 PyAV audio decode/resample 算法；`select_bound_pyav_stream` 仍由 Export video 路径消费。

## 14. Accepted后继：共享多贡献节目混音

### 14.1 owner、公共API与依赖方向

共享DSP的公共API与编排owner为`movix.media.audio_mix`，从`movix.media`根公开；decode/resample/mix的**执行**owner现为唯一Rust `movix._native.NativeAudioMixer`（`native/movix_native/src/audio.rs`，见§15、§16）：

```text
movix.program           贡献选择/顺序/source mapping（不改变）
        ↓  有序 exact Audio contributions + capability
movix.app Preview final realtime      movix.export final offline
        ↓ READY                              ↓ READY
movix.media.audio_mix   公共API与编排（无DSP算术）
        ↓  decode_audio_with_pyav / mix_pcm_payloads（纯值薄适配器）
NativeAudioMixer        Rust movix._native：唯一decode/resample/mix执行owner
```

- `movix.media.audio_mix`只依赖`movix.core`、`movix.media`既有纯值和可选`movix._native`；不依赖program/preflight/app/export/Qt。native缺失时由Preview/Export final preflight在启动前`BLOCKED`，不fallback到第二实现。
- Program继续拥有“哪些贡献、按什么顺序、各自source mapping”；mixer只执行已确定的贡献，不遍历Project、Timeline或`AVClipLink`，不重新解释mute/solo。
- Preview与Export分别持有device/codec/scheduling/cancel/lifecycle；它们向同一`AudioMixRequest`提供同一`AudioOutputSpec`、同一Timeline range与各自贡献；不建立第二mixer实现。
- mix不写Project、history、dirty、revision或内容EOS。

公共名称：`AudioMixContribution`、`AudioMixRequest`、`MixedAudioChunk`、`mix_pcm_payloads()`、`decode_and_mix_audio()`、`bytes_per_output_frame()`。

### 14.2 request与grid契约

```python
@dataclass(frozen=True, slots=True)
class AudioMixContribution:
    media_path: Path
    source_range: TimeRange
    binding: ContainerStreamBinding   # exact AUDIO
    physical_first_presentation_time: Time
    source_sample_rate: int

@dataclass(frozen=True, slots=True)
class AudioMixRequest:
    timeline_range: TimeRange
    output_spec: AudioOutputSpec
    contributions: tuple[AudioMixContribution, ...]
    block_target: Time = Time(1, 50)
```

- 每个`source_range`必须与`timeline_range`等长；source mapping由Program的affine规则在consumer侧算出后传入，mixer不再派生。
- 每项贡献由既有`decode_audio_with_pyav()`用同一`timeline_range`、同一`output_spec`、各自`binding`/`physical_first_presentation_time`/`source_sample_rate`解码；输出frame ownership继续使用§6的绝对`Q_R(t)=ceil(t*R)` grid与§7 phase重基。
- 贡献数量为0时返回同一grid上的规范静音`bytes`；1项时为该贡献的精确结果；2项及以上为其逐frame和。block边界只影响`DecodedPCMBlock`切分，不改变样本值。
- 解码或求和任一步失败都使整个`decode_and_mix_audio()`以`MediaError`失败，不用零填充冒充成功。

### 14.3 求和、headroom与量化政策

- 每项贡献先由`decode_audio_with_pyav()`解码/重采样为**归一化`float32`**内部PCM（与consumer `AudioOutputSpec`同rate、同channel count）；内部不提前量化或削波。
- 贡献在unity增益下于float64累加器中求和；不加入limiter、loudness normalization、内容相关自动增益或任何会改变节目集合的增益。因此单项的headroom（例如`1.5`）在与其他贡献相减前不会被截断，反相信号可以正确抵消。
- 求和完成后只做一次`AudioOutputSpec`转换：整数格式按四舍五入（ties away from zero）后saturate到可表示范围（无整数回绕/溢出）；`UINT8`以128为静音中心；`FLOAT32`输出clamp到`[-1.0, 1.0]`，使不同设备采样格式下同一节目PCM一致。
- 以上是静态、内容无关的最终full-scale饱和；它是产品可见政策，若要引入动态limiter或保留>1.0的float输出必须另走Product/Contract评审。
- `mix_pcm_payloads()`是唯一kernel：输入N个归一化`float32` payload（同一window、同rate/channel count），输出目标`AudioOutputSpec`的混合payload；`()`为规范静音。

### 14.4 实时/离线复用与能力

- 语义与算法只实现一次（`decode_and_mix_audio()` + `mix_pcm_payloads()`）；两者的执行现由唯一 Rust DSP owner `native/movix_native/src/audio.rs` 承担（`NativeAudioMixer.decode_segment` 与 `mix_pcm_payloads`），`movix.media` 只保留纯值 DTO 与薄适配器。Preview的`PyAVAudioDecoderAdapter`在worker线程经该适配器调用native DSP，Export的PyAV backend在render循环同样调用该适配器；二者绝不各自实现求和。
- `AUDIO_CONTRIBUTION_MIX`由Preview/Export各自final preflight evidence独立声明`SUPPORTED`；任一端backend缺失或依赖不可用时由自身preflight`BLOCKED`。当前两端evidence：Preview `movix.qt.pyav-preview.v0.1`、Export `movix.export.pyav.v0.1`。构建evidence时必须检查真实执行栈：Preview 的视频/音频执行均为 `movix._native`，故以 `native_module_available()` 门控（PyAV 只用于导入时的媒体 observation，不是 Preview 执行依赖）；Export 的编码/mux 仍用 PyAV、解码/混音用 `movix._native`，故要求 `find_spec("av")` 与 `native_module_available()` 同时可用。任一缺失在启动前 `BLOCKED`，不会先进入 READY 再在执行阶段失败。
- 当前可证明范围：任意source sample rate的重采样到consumer`AudioOutputSpec`、`UINT8/INT16/INT32/FLOAT32`输出、mono/stereo source layout、任意贡献数量与任意block切分。
- **已知/未知layout启动前阻塞**：observed AUDIO `PhysicalStreamSignature.channel_count`为已知值且不在`SUPPORTED_AUDIO_CHANNEL_COUNTS`（mono/stereo）内时，shared preflight以`media_audio_layout_unsupported`在启动前`BLOCKED`；显式`null`（未知）时以`media_audio_layout_unknown`同样在启动前`BLOCKED`（`RECHECK_MEDIA`恢复）。两者都不创建coordinator/decoder/job，不取前两声道、不fallback。`channel_count`是owner-issued media evidence（Core expected baseline与`movix.media` observation共同拥有），不是Program mix intent；JSON必须包含该键，缺字段由codec拒绝。
- 贡献顺序来自Program规范tuple；求和按该顺序逐样本进行，结果对同一冻结输入与同一block/输出spec可重复。

### 14.5 失败、取消与资源

| 情况 | 结果 |
| --- | --- |
| 任一贡献decode/resample/PTS/内容不足失败 | 整个chunk以`MediaError`失败；不填零、不静默丢弃、不播其余贡献 |
| `AudioDecodeCancelled` | 协作取消，不映射为媒体失败，不产生Project/history/dirty |
| 贡献duration与Timeline range不等长，或payload长度与window不符 | `media_audio_mix_invalid` |
| 零贡献 | 同一grid的规范静音，不创建decoder |
| 容器/decoder | `decode_audio_with_pyav()` 由调用方决定是否提供长生命周期的 `NativeAudioMixer`；提供时，同一 source/binding 的连续请求复用已打开的 container（有界 LRU，预算 2，超出按最近使用淘汰），`close()`/切标签/关闭时显式释放；**每次 decode 仍新建 decoder/resampler**，因此解码器打开语义（codec priming/delay）与逐次打开完全一致。未提供 mixer 的调用（Export 默认路径）保持每次打开并在调用结束关闭 container |

### 14.6 验证入口

- `tests/media/test_audio_mix.py`：0/1/2/3+贡献、求和非平均/非首项/非重复、**above-full-scale headroom在求和后保留**、反相抵消、最终整数饱和无回绕、float clamp、block切分无关、subrange与连续mix对齐、不同source sample rate、真实float WAV 1.5+(-0.75)回归、取消、失败不补零。
- `tests/app/test_preview_audio.py`、`tests/media/test_independent_audio_product_fixtures.py`：Preview解析出有序mix、final preflight READY，以及已知>2声道observed layout启动前`media_audio_layout_unsupported`阻塞。
- `tests/ui/test_qt_audio_playback.py`：真实worker（共享native DSP）、真实coordinator把多贡献混合为一个`PCMBuffered`并写入device port，且与独立逐项解码和相等。
- `tests/export/test_pyav_export_backend.py`：Export对多贡献plan以同一mixer生成编码前PCM，并新增**两个可区分真实音源**的audio-only导出：解码最终MP4，用基于源包络的独立oracle检查两份贡献、时序窗口、时长与尾块误差（AAC有损容差）。

## 15. Accepted后继：共享 decode/resample/mix 的语言无关执行向量

### 15.1 范围、schema 与证据分类

`tests/vectors/audio_playback/v0_1/` 继续使用唯一的 `movix.audio_playback.vector.v0.1` schema，不新增版本或平行体系；新增文档以 `evidence` 字段区分证据强度，缺省为 `contract_exact`：

- `contract_exact`（缺省）：Contract 直接要求的精确值，任何实现之间必须一致。操作包括既有 `sample_index`、`sample_window`、`physical_time_to_timeline`、`partition`、`resolve_preview_audio`，以及新增 `mix_pcm`。
- 解析/合成结果并入 `contract_exact` 的 `mix_pcm` 用例：DC/常量、反相抵消、above-full-scale headroom、整数饱和无回绕、`uint8` 无符号中心与 `float32` clamp。预期由独立参考实现按 §14.3 生成，不是当前 owner 输出的回放。
- `provider_reference`：`decode_reference.json` 固定特定 provider/build 的执行参考。每个 case 分离 provider-independent 的 `expected`（规范 `window`/`payload_bytes` 与稳定错误 `code`）和 provider/build 相关的 `reference`（PCM `payload_sha256`、`phase_time_base`、`first_rebased_input_time`）。环境指纹只门控 `reference`；规范 window/count、完整连续覆盖与稳定错误码只要 decoder 可用就始终断言，不因环境漂移跳过。fixture SHA-256 由独立 provenance 断言比对，不匹配是明确失败而非 skip。参考不引入浮点容差，也不要求跨 provider PCM 逐位一致；它不是 PCM 契约，缺失 bit-exact 不构成失败。

生成器 `tests/vectors/audio_playback/generate_audio_execution_candidates.py` 只把候选结果写到显式 `--out` 目录；正常 pytest 只读冻结向量，不运行生成器、不重写 golden。

### 15.2 `mix_pcm` 执行向量

`mix_pcm` 直接执行唯一 kernel `mix_pcm_payloads()`：输入 N 个归一化 `float32` 小端 payload（十六进制）、`frame_count` 与 `output_spec`，预期为按 §14.3 在 float64 累加器中按贡献顺序求和、再做一次四舍五入与饱和/clamp 后的 payload 及解码样本值。它覆盖 mono/stereo 交织、0..N 独立有序贡献、求和非平均/非首项/非重复、headroom 保留、反相抵消与最终量化；0 项为同一 grid 的规范静音。`payload` 长度不符为 `media_audio_mix_invalid`，`output_spec` 非法为 `media_audio_output_spec_invalid`。该操作不打开媒体、不依赖 provider，是 Rust cutover 最直接复用的 oracle。

### 15.3 指定非零 PTS 案例的 Contract 推导

以 `decode_reference` 的 `nonzero_first_pts_48000_to_44100_mono` 为例：`T0 = 1/30000`、`S0 = 1/88200`、`duration = 1/5`、`Rsrc = 48000`、`Rout = 44100`、`physical_first_presentation_time = 1/4`。start/end/count 完全由 §6 的 `Q_R(t) = ceil(t * R)` 推导，与 first PTS 无关：

```text
source_start = Q_48000(1/88200)      = ceil(48000/88200)   = 1
source_end   = Q_48000(1/88200+1/5)  = ceil(9600.544...)   = 9601   -> count 9600
out_start    = Q_44100(1/30000)      = ceil(1.47)          = 2
out_end      = Q_44100(1/30000+1/5)  = ceil(8821.47)       = 8822   -> count 8820
```

`physical_first_presentation_time` 只进入 §7 的重基：首个被喂入的 source frame `p = first_pts` 得到 `first_rebased_input_time = T0 - S0 = 97/4410000`，而每个 output frame 的物理相位仍为 `p(k) = first_pts + source_time(k)`。因此非零/分数 first PTS 不改写 ownership count，也不被写回 Project；它只平移 resampler 的输入时间基准。

### 15.4 仍依赖具体 resampler 的属性与证据缺口

Contract 固定时间、ownership、count 与相位，但以下属性仍依赖 provider/build，不作为跨实现要求：

- 44.1k↔48k rate conversion 的实际 PCM 样本值（libswresample filter/cutoff/phase 相关）；`provider_reference` 只对冻结环境记录 SHA-256。
- `DecodedPCMBlock` 的 block 切分与 `first_rebased_input_time` 的 provider 侧取值：Contract 只要求 block 非空、连续且完整覆盖 `[output_start_frame, output_end_frame)`，允许任意合法切分，不冻结 `block_count`；`first_rebased_input_time` 属 build 相关元数据。`source_time(k)` 与物理相位仍由 §7 固定。
- `phase_time_base` 是 Python backend 为 `AudioResampler` 选择内部精确有理时间基的实现细节；Contract 只固定 §7 的 `source_time(k)` 与物理相位，Rust 实现可用不同分母，参考向量不把它作为跨实现要求。

当前证据缺口（未覆盖，需 crafted/corrupt media 或 FFmpeg rational 溢出，暂不作为本批向量）：

- `media_audio_pts_discontinuity`：需要的解码帧 PTS 无法确定、非严格递增或非 sample-contiguous。
  当 AAC 包的首个解码帧 PTS 与包 PTS 相符，且包有正时长时，包内缺 PTS 的续帧可从上一帧的样本结束时刻接续。
  续帧必须完整落在该包的时长内，后续已有 PTS 的帧仍须通过原有连续性校验。
- `media_audio_sample_unavailable`、`media_resample_failed`、`media_decode_failed`：需要 seek/解码失败或空内容的可控注入口。
- `media_resample_phase_unrepresentable`：需要 lcm 分母超过 `2_147_483_647` 的时间基组合。

`layout`/`short-output` 已由运行时可触发路径覆盖：`decode_reference` 以超出媒体时长得到 `media_resample_output_short`，`tests/media/test_audio_decode_reference_vectors.py` 以真实 6 声道 WAV 得到 `media_audio_layout_unsupported`。`binding`/`rate`/first-`PTS` 错误以结构化参考向量固定稳定 `code`。所有错误向量只比较稳定 `code`，不比较 message 或 backend 诊断文本。

### 15.5 验证入口

- `tests/app/test_audio_playback_vectors.py`：`contract_exact` 向量（含 `mix_pcm`）的逐值断言、schema 良构与全局唯一 name。向量执行唯一 kernel `mix_pcm_payloads()`，该 kernel 现由 Rust owner 提供。
- `tests/media/test_audio_decode_reference_vectors.py`：fixture SHA-256 provenance、纯 §6 window 校验、decoder 可用时始终运行的规范 window/count/完整连续覆盖与稳定错误码断言、环境指纹门控的 `provider_reference` PCM SHA-256 与实现元数据，以及 multichannel layout 错误。`decode_reference.json` 的 PCM digest 是该 provider 的历史 build 参考；Rust cutover 后 `_actual_environment()` 记录 `provider = movix._native`，因此该 digest 断言对旧 PyAV build 明确 skip，不要求跨实现逐位一致，也不改写 golden。
- `native/movix_native/src/audio.rs` 的 `cargo test`：`mix_pcm` kernel 求和/headroom/饱和/量化/静音与长度失败；真实 fixture 上的精确 output grid、非零首 PTS phase 重基、分片 decode 与连续 decode 的逐字节 phase 一致性（不是仅比较 count）、`UINT8/INT16/INT32/FLOAT32` 目标样本值与独立量化参考逐字节一致、单贡献 INT16 decode 与 `mix_pcm_payloads` 一致，以及 open 失败分类（`EACCES`/`EPERM`→`media_access_denied`，其余→`media_open_failed`）。
- `tests/media/test_playback_audio.py::test_real_decode_quantizes_samples_to_the_requested_format`：公共 API 上验证整数目标样本值是 float32 decode 的量化，防回归“float32 字节误标为 int16”。
- `tests/media/test_independent_audio_product_fixtures.py::test_missing_native_dsp_blocks_audio_mix_before_start` 及 `test_export_missing_pyav_blocks_before_start`：Preview/Export preflight 在 `movix._native` 或 PyAV 缺失时于启动前 `BLOCKED`。
- `tests/media/test_native_audio_executor.py::test_native_decode_segment_int16_output_reuses_one_session`：在真实消费的 `decode_segment` 边界以 INT16 输出解码，结果宽度为整数目标、重复解码确定，且复用单个 open container 并由 `close()` 释放。
- `tests/media/test_playback_audio.py`、`tests/media/test_audio_mix.py`：当前唯一生产 owner 的直接回归。

## 16. Rust 共享 decode/DSP owner 切换实施记录

`movix.media.playback_audio` 与 `movix.media.audio_mix` 的 decode/resample/mix **算法**已原子切换到 `native/movix_native/src/audio.rs`，由 `movix._native` 暴露：

- `NativeAudioMixer.decode_segment`：单贡献 exact-Audio-Stream demux/decode、严格 binding、冻结首 PTS、绝对 `Q_R(t)` grid、§7 phase 重基（`swr_next_pts` 延时补偿与 libavfilter `aresample` 对齐）、preroll 与有界连续 block。它 seek 到含 preroll 的 decode 窗口起点，使分片 decode 与连续 decode 相位一致。容器/路径 open 失败区分权限拒绝（`media_access_denied`）与一般 open 失败（`media_open_failed`），与 Preview `audio_worker` typed-code 闭集一致。重采样固定输出**未钳位 packed float32**；`Float32` 目标直接输出该信号以保留 headroom，`UINT8/INT16/INT32` 目标按唯一量化政策（round half away from zero 后饱和）单次转换，不再按目标字节数截断 float32 字节。
- `NativeAudioMixer.mix_pcm_payloads`：唯一求和/量化 kernel（unity float64 累加、单次四舍五入与饱和/clamp）。
- `NativeAudioMixer` 还拥有一个有界（预算 2、LRU）的 **open decode session 缓存**：同一 `media_path` + container stream index + format stream id 的连续请求复用已打开的 container，避免连续播放时反复解析同一容器（并把容器元数据提示限制为每个 source 打开一次）；`close()` 显式清空。每次 decode 仍从缓存的 stream parameters 新建 decoder，因此与逐次打开的解码结果逐字节一致；请求的冻结 first PTS/sample rate 在复用命中时仍逐值校验，不匹配即结构化失败而不重开。`NativeAudioMixer.decode_segment` 在 `av_read_frame`/`av_seek_frame` 与容器打开、解码、重采样边界释放 GIL（`DetachedIo`），取消谓词仍在 GIL 持有下求值。
- `movix.media.decode_and_mix_audio` 逐项调用 `decode_segment` 后再调用该 kernel（Preview 传入长生命周期 mixer，Export 使用逐次打开），不存在第二个原生组合入口。
- preflight capability evidence 与真实执行栈一致：Preview 以 `movix._native` 可用性门控，Export 要求 PyAV 与 `movix._native` 同时可用，缺依赖在启动前 `BLOCKED`。
- `movix.media` 只保留纯值 DTO（`PyAVAudioDecodeRequest`、`DecodedAudioSegment`、`DecodedPCMBlock`、`AudioMixRequest`、`MixedAudioChunk`）与薄适配器；PyAV audio decode/resample 与 Python mix 算术已删除，不存在双 decoder、双 mixer 或 fallback。
- `PyAVAudioDecoderAdapter`（Preview调度桥）与 Export PyAV backend 消费同一适配器；Rust `NativeAudioExecutor` 仍是 Preview work 队列/latest-wins/cancel/结果接受 owner，Qt `QAudioSink` 仍是唯一设备与 `processed_duration` master 来源。Export H.264/AAC 编码、mux 与 profile/provider 政策不在本批变化。

## 17. 音频解码会话的 demux 流选择（2026-11-08 修复）

本节的实现事实与 §16 相同 owner，修正的是**解封装层**行为：§13.4/§13.5 的「严格选择该 Audio Stream」此前只体现在「读入 packet 后按 `stream_index` 丢弃」，容器与 seek 仍把无关流当作活动流。

- 唯一 decode session 在**首次 seek/read 之前**把本请求绑定的 Audio Stream 设为 `AVDISCARD_DEFAULT`，把同一 `AVFormatContext` 内其余全部流设为 `AVDISCARD_ALL`（`native/movix_native/src/audio.rs::restrict_demux_to_stream`）。目标流不用 `AVDISCARD_NONE`，保留 demuxer 既有的「无用 packet」政策。
- 依据是 FFmpeg 8.1 的 `AVStream.discard` 语义（本机 provider `ffmpeg-n8.1-latest-win64-lgpl-shared-8.1`；参考 `FFmpeg/FFmpeg` tag `n8.1` `a65b3bfe9dacc3b20597ef199d0afdd8bc8128e2` 的 `libavformat/avformat.h`、`mov.c`、`seek.c`）：`av_read_frame` 不返回丢弃流的 packet；MP4/MOV demuxer 在 `discard == AVDISCARD_ALL` 时连 sample 字节都不读（`mov_read_packet` 的 `avio_seek` 由 `discard != AVDISCARD_ALL` 保护），只推进索引游标。`av_seek_frame` 与 `avformat_seek_file` 必须区分："所有活动流（`discard < AVDISCARD_ALL`）都能呈现的最近点"是 `avformat_seek_file` 的保证；`av_seek_frame` 只是以指定流为时间基 seek，MP4 实现 `read_seek` 而无 `read_seek2`，因此走 `seek_frame_internal` → `mov_read_seek`，把每条流各自移到目标前的索引项。本修复依赖的是随后 packet 路径上的丢弃语义，不依赖任何 seek 保证，也不改变 seek 目标。做法与 mpv `demux/demux_lavf.c::select_tracks`（`8bc468896ec711cc5a3ac33dae9cbc0e266bcfa4`）和 MLT `src/modules/avformat/producer_avformat.c::set_up_discard`（`2a51ed9cca0b7edca5f1c34749bad67b76b0051a`）一致：按实际消费的轨道设置 `AVDISCARD_DEFAULT`/`AVDISCARD_ALL`；ffplay 打开时先把每条流置 `AVDISCARD_ALL` 再启用所选流。这些是能力参考，不是照搬的播放器架构。
- 作用范围只限**本 session 自己的** `AVFormatContext`：不修改其他会话、不改其他音轨绑定、不触达 Native Video executor 的容器；不存在共享「视频＋音频」context 的启用流被整体关闭的路径。绑定校验（global stream index、format stream id、kind、sample rate、冻结首 PTS）与 sample/PTS/phase 语义不变。
- 有界诊断：`movix._native.NativeAudioMixer.demux_stats` 返回 `(consumed_packets, consumed_payload_bytes, foreign_packets, foreign_payload_bytes)`，统计 `av_read_frame` 真正交回的 packet 数与 `AVPacket.size` payload 字节，可用 `reset_demux_stats()` 清零。它是**demux 计数，不是物理 I/O，也不含计时**；不写日志、不进 Project、不进 `movix.media` 公共 API，Preview 不在高频路径打印。
- 证据：`av_long_seek.mp4`（250 s、视频仅 0 s 一个关键帧）在 0/30/120/220 s 的 250 ms 窗口，非目标 packet 由 2/32/122/222 降为 0，`av_read_frame` 调用由 11/44/134/233 降为 9/12/12/12（不再随位置增长）；同机真实 4K 素材（3840×2088、30 fps、240.98 s、AAC 48 kHz）同一窗口 warm decode 中位由 191 ms 降为 1.05 ms，解码 PCM SHA-256 与修复前逐字节一致。回归见 `native/movix_native/src/audio.rs`（`session_discards_every_stream_it_does_not_consume`、`late_audio_window_demuxes_only_the_bound_stream`、`bound_non_default_audio_track_is_the_only_one_demuxed`）与 `tests/media/test_playback_audio.py`、`tests/ui/test_qt_preview_audio_seek_recovery.py`。
