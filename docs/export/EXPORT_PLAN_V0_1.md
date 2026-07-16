# Movix ExportPlan v0.1 契约

## 1. 状态与范围

- 契约版本：`movix.export_plan.v0.1`
- 实现阶段：Movix v2 v0.11.1；完整颜色纯契约于 v0.11.2 补齐
- 状态：已实现并通过自动测试，2026-07-16
- Python 公共入口：`movix.export`

本契约定义从合法 Core `Project`/`Timeline` 到不可变离线导出节目计划的纯 Python 边界。它固定节目选择、输出 preset、segment partition、CFR 视频 grid、48 kHz 音频 grid、结构化 plan error，以及后端建立源媒体 revision observation 所需的纯端口和值类型。

本阶段不执行媒体 I/O、decode、resample、scale、encode、mux、文件发布或 Qt 交互。`ExportPlan` 只冻结调用 `build_export_plan()` 时的 Project 语义，不复制、不锁定，也不声称冻结 URI 指向的媒体字节。

## 2. 模块与依赖边界

```text
movix.export
    ├──→ movix.core：Project、Time、FrameRate、TimeRange、resolver、binding
    └──→ movix.media：公开的 exact audio sample-grid 纯 API

movix.core   不依赖 movix.export
movix.media  不依赖 movix.export
```

`models.py`、`planning.py` 与 `revision.py` 纯契约不导入 PyAV、PySide6 或平台文件 API。`SourceRevisionObserver` 是 I/O port；plan builder 不调用它。v0.11.2 private backend 与本纯 plan 层的边界见 `EXPORT_BACKEND_V0_1.md`。

`ExportPlan`、`RenderSegment`、source DTO、preset、revision request/observation 都不进入 Project JSON、Simple Plan、editing history 或 dirty 计算。

## 3. 公开 preset

调用方必须显式传入 `ExportPresetId`，不得按源画面、metadata、文件名或窗口尺寸自动猜测方向：

| ID | 画布 |
| --- | --- |
| `movix.mp4.h264_aac.landscape_1080p.v0_1` | 1920 × 1080 |
| `movix.mp4.h264_aac.portrait_1080p.v0_1` | 1080 × 1920 |

两者共享：

- container intent：`mp4`；
- video codec intent：`h264`；
- audio codec intent：`aac_lc`；
- pixel format：`yuv420p`；
- output color：SDR、BT.709 primaries/transfer/matrix、limited range、square pixel、8-bit 4:2:0；
- display：完整 fit、居中、黑底，不 crop、不 stretch；
- audio logical grid：48,000 Hz、stereo；
- video CFR：精确等于 Timeline `edit_rate`。

v0.1 只接受以下 Timeline edit rate：

```text
24000/1001, 24/1, 25/1, 30000/1001, 30/1,
50/1, 60000/1001, 60/1
```

这些字段是 plan intent，不证明本机存在对应 encoder/muxer。codec provider、编码策略与分发边界以已接受的 ADR-0002 为准；v0.11.2 backend 对完整 resolved spec 执行 capability preflight。

### 3.1 完整输出颜色契约

v0.11.2 已按战略前置要求为 ExportPlan v0.1 增加类型化、不可变 `OutputColorContract`，固定 SDR、BT.709 primaries/transfer/matrix、limited range、square pixel、8-bit 4:2:0。历史 v0.11.1 完成时尚无该字段；本节是 v0.11.2 的显式纯契约补充，不追溯改写当时实现状态。必须区分：

- 属于 ExportPlan 成片语义的 `output_color_contract`；
- v0.11.2 真实 decode 得到的 `SourceColorObservation`；
- private backend 执行的 `color_conversion`；
- `ResolvedEncodingSpec` 固定的 `encoder_input_pixel_format`。

纯 DTO/API、语言无关 vectors与自动测试均已同步；该补充没有修改 Core、Project JSON、Simple Plan 或 history。missing、unknown、HDR/广色域或不受支持的 source color 由 backend 结构化拒绝，不能交给 FFmpeg 默认猜测。

## 4. 公开 API

主要入口：

```python
def get_export_preset(
    preset_id: ExportPresetId,
    frame_rate: FrameRate,
) -> ExportPreset: ...

def build_export_plan(
    project: Project,
    timeline_id: EntityId,
    preset_id: ExportPresetId,
) -> ExportPlan: ...

def video_frame_index_at_or_after(
    at: Time,
    frame_rate: FrameRate,
) -> int: ...

def resolve_export_video_frame(
    plan: ExportPlan,
    frame_index: int,
) -> ExportVideoFrameTarget: ...
```

主要不可变纯值：

```text
ExportPresetId / ExportFitMode / ExportPreset
ExportVideoSpec / ExportAudioSpec
VideoRenderSource / AudioRenderSource
AudioOutputWindow / RenderSegment / ExportPlan
ExportVideoFrameTarget / ExportVideoFrameKind
SourceStreamRequirement / SourceRevisionRequest
ObservedSourceStream / SourceMediaRevision
SourceRevisionContext / SourceRevisionSignature / SourceRevisionComparison
SourceRevisionObserver（Protocol）
ExportPlanError / ExportPlanErrorCode
```

revision comparison 公开入口：

```python
def source_revision_signature(
    revision: SourceMediaRevision,
    *,
    request: SourceRevisionRequest,
) -> SourceRevisionSignature: ...

def compare_source_revisions(
    baseline: SourceMediaRevision,
    current: SourceMediaRevision,
    *,
    request: SourceRevisionRequest,
) -> SourceRevisionComparison: ...
```

所有公共符号由 `movix.export.__init__` 明确导出。类型布局是 Python API，不是 Project JSON 或跨语言 wire format；语言无关行为由第 11 节 JSON vectors 固定。

## 5. ExportPlan snapshot

`build_export_plan()` 执行以下只读步骤：

1. 校验 Project 和目标 Timeline；
2. 固定显式 preset 与 Timeline edit rate；
3. 读取当前 video item 边界和 top-visible 结果；
4. 读取 linked original audio、逻辑 source range、binding、presentation offset、cadence 和 display transform；
5. 建立最大连续 `RenderSegment`、精确输出 counts 和 source revision requests；
6. 返回不引用可变 Project 的纯 DTO graph。

plan 建立后发生的 edit/undo/redo/save 不改变已返回 DTO。plan 不保存 Project、decoder、codec context、文件 handle、buffer、worker、clock、Qt/PyAV 对象或进度。

这只是 Project 语义 snapshot。URI 指向的文件可能在导出期间离线、被替换或原地变化；v0.11.2 必须按第 10 节观察和重新验证，不能把 immutable DTO 等同于媒体 byte snapshot。

## 6. 节目选择与 segment partition

### 6.1 video

候选边界是 Timeline `0/duration` 与所有 video Clip 的 start/end。每个半开候选区间在左端调用 Core `resolve_video_at()`：

- content 选择 `ResolvedVideoContent.visible`，即 bottom-to-top layers 中最后一个 top-visible Clip；
- gap 保存 `video=None`，后端输出黑场；
- 不合成 lower layer，不处理透明度、特效、转场或字幕；
- Timeline 全程没有任何 video content 时返回 `export_no_video_program`。

相邻区间只有在 top-visible Clip identity、video source identity、linked-audio 选择、silence reason 都相同，并且逻辑 source range 连续时才合并。由 lower layer 边界造成但不影响 top-visible 节目的区间会合并；hard cut 两侧 Clip/Link identity 不同，不能合并。

最终 `segments` 无 overlap、无遗漏、无零长度并连续 partition：

```text
[0, timeline_duration)
```

### 6.2 linked original audio

对每个 visible video Clip：

- 有 `AVClipLink`：选择该 link 的 audio member；
- 无 link 且同 Asset 声明 audio stream：`visible_video_unlinked`；
- 无 link 且 Asset 没有 audio stream：`video_only_asset`；
- video gap：`video_gap`。

这与 preview 的 top-visible + linked original audio 产品策略相同，但导出边界不依赖 `movix.app`。契约测试直接比较两个边界在相同 segment 左端的选择结果，防止策略静默分叉。

只要任一 segment 有 linked audio，`has_audio_stream=True`；后端必须创建覆盖完整 encoded duration 的 audio stream，并在 gap、unlinked、video-only 与尾部写 silence。全程无 linked audio 时 `has_audio_stream=False`，最终文件不创建纯静音 audio stream。

unbound 仍是合法 Core/plan 状态。source DTO 与 `SourceStreamRequirement` 保留 `binding=None`；v0.11.2 preflight 必须返回明确 `media_binding_missing`，不得用 Core Stream ID、唯一物理流或类型序号回退。

## 7. 绝对视频 frame grid

令 Timeline duration 为 `D`、edit rate 为 `F`：

```text
N = ceil(D × F)
t(n) = n / F,  0 <= n < N
encoded_duration = N / F
```

`video_frame_index_at_or_after()` 是精确有理 ceil，不接受 float。`resolve_export_video_frame()` 以绝对 frame index 解析：

- gap 返回 `kind=black`；
- content 返回冻结 source mapping 的 `source_time`、`sample_time` 和可选 `source_frame`；
- known CFR + `conform=none` 保持精确对齐；
- `nearest_frame` 使用 Core 已有的 earlier-tie 和 stream-duration clamp 语义；
- VFR/unknown cadence 保持 `sample_time=source_time`、`source_frame=None`，后端以后按 raw physical PTS zero-order hold；
- 超出 `[0,N)` 返回 `export_frame_index_out_of_range`。

`VideoRenderSource` 同时冻结 Core Stream ID 与 `ContainerStreamBinding`。前者只作领域 identity，后者才允许用于物理 stream 选择。

`VideoDisplayTransform` 原样进入 source DTO；它表达先 horizontal mirror、再 clockwise rotation 的 Core intent。fit/居中和所选画布在 preset 中表达，v0.11.1 不执行 pixel 运算。

## 8. 绝对 48 kHz audio grid 与 phase

所有 segment 使用既有 media 规则：

```text
Q_R(t) = ceil(t × R), R = 48000
segment [a,b) owns [Q_R(a), Q_R(b))
```

`AudioOutputWindow` 保存绝对 `start_frame/end_frame`。相邻窗口严格连续。linked content 若 Core 声明 source sample rate，还保存既有 `AudioSampleWindow`，用于 source PCM ownership；若声明 rate 为 unknown，则 `source_sample_window=None`，等待 strict probe 后解析，不能猜 sample rate。

不论 source sample rate是否已知，content segment 的：

```text
source_time(k) = S0 + (k / 48000 - T0)
```

始终可由 `RenderSegment.source_time_for_output_frame(k)` 精确得到。它使用既有绝对 Timeline phase，不能用 segment-local sample count 替代。物理 PTS 映射和 resampler rebase 继续遵守 `AUDIO_PLAYBACK_RESOLUTION_V0_1.md`，v0.11.1 不量化或写回 Clip `source_range`。

plan 同时保存：

```text
timeline_audio_frame_count = Q_48000(D)
audio_frame_count = Q_48000(encoded_duration)
```

若 `D < encoded_duration`，`audio_padding_window` 显式拥有：

```text
[Q_48000(D), Q_48000(encoded_duration))
```

它不是 Project 节目 segment，只是 CFR 尾部的规范 silence ownership；若无尾部则为 `None`。这样 `segments` 仍严格 partition Project 的 `[0,D)`，同时 segment windows 加 padding window 完整覆盖 encoded audio grid。

即使 `has_audio_stream=False`，上述 canonical counts/window 仍可计算；后端不得因此创建全静音 audio stream。

## 9. 结构化 plan errors

| code | 条件 |
| --- | --- |
| `export_invalid_project` | Project/Core 语义不能形成合法 plan，或纯 grid/source mapping 不合法 |
| `export_no_video_program` | `[0,D)` 没有任何 video content |
| `export_unsupported_item` | 第一代节目出现不支持的 video item |
| `export_frame_rate_unsupported` | Timeline edit rate 不在 v0.11 allowlist |
| `export_preset_unsupported` | preset 未显式选择或不受支持 |
| `export_frame_index_out_of_range` | video frame index 不在 `[0,N)` |
| `export_segment_index_out_of_range` | segment index 越界（为后续消费者保留） |
| `export_audio_frame_out_of_range` | source-time 查询不属于 content segment 的 output window |

错误只描述 plan 层失败。offline、binding mismatch、revision、decode、format、encoder、muxer、磁盘与发布错误属于后续 backend/job 层。

## 10. Source revision observation 端口

`ExportPlan.source_revision_requests` 按 URI 聚合每个实际被节目引用的 Core stream requirement。每项同时保存：

- `asset_id` 与 `core_stream_id`：领域 identity；
- `kind`；
- 完整 `ContainerStreamBinding | None`。

`SourceRevisionObserver.observe(request, *, context)` 是 v0.11.2 backend 实现的端口。`context` 是不可变纯值 `SourceRevisionContext(project_directory: str | None)`，由 composition root 为每个 job 显式提供：

- 相对 URI 必须相对 `project_directory` 解析；
- 相对 URI 且 `project_directory=None` 时，后续 backend 必须返回 `relative_media_uri_without_project`；
- 不得使用 process current working directory 作为隐式 fallback；
- 绝对本地 path 或绝对 `file:` URI 不要求 project directory，可使用 `SourceRevisionContext(None)`；
- context 不进入 `ExportPlan`、Project JSON、history、source identity 或 revision signature。

成功结果 `SourceMediaRevision` 是 job-private 纯 observation，包含 job ID、逻辑 URI、canonical path、可用 file identity、size、mtime、observation time，以及严格 probe 后所选物理 stream 的 binding、time base、first presentation time、duration和相关视频/audio字段。每个 `ObservedSourceStream` 以 `(asset_id, core_stream_id)` 对应 `SourceRevisionRequest` 中一个 selected stream；物理 binding 是该 stream signature 的一部分，不得用 Core Stream ID 作为 container index。

当前v0.11.2 `PyAVSourceRevisionObserver`采用与媒体探测`CadenceProbeMode.NONE`相同的保守政策，不为revision observation完整扫描视频：selected video固定记录`frame_rate_mode=VideoFrameRateMode.UNKNOWN`与`frame_rate=None`。这两个明确值仍属于下述canonical signature；header average/base/guessed rate不成为cadence事实。

### 10.1 revision signature 与比较

不得用 `SourceMediaRevision` dataclass 的普通 `==` 作为“媒体是否变化”的契约，因为 observation DTO 仍保留诊断用 `observed_at_ns`。调用方必须使用 `source_revision_signature()` 或 `compare_source_revisions()`：

| 字段 | 比较规则 |
| --- | --- |
| `observed_at_ns` | 只作诊断，不进入 signature，不影响 match |
| `job_id` | 精确字符串相等；不同 job 返回 `changed`，防止跨 job 混用 baseline |
| `uri` | Project 中的逻辑 URI 精确字符串相等；纯层不做 case folding 或路径猜测 |
| `canonical_path` | backend 规范化后的路径精确字符串相等；规范化方法须在同一 backend/job 内稳定 |
| `file_identity` | 精确相等，包括 `None`；`None` 与已取得 identity 不匹配 |
| `size_bytes` / `modified_time_ns` | 整数精确相等 |
| selected stream signature | 下面所有字段逐项相等 |

selected stream 先以 `asset_id / core_stream_id` 作稳定选择 identity；其可比较的物理 signature 包含：

```text
ContainerStreamBinding(global index, kind, optional format ID)
time_base / first_presentation_time / duration
width / height / frame_rate_mode / frame_rate / sample_rate
```

比较先按稳定 `(asset_id, core_stream_id)` identity 验证 observation：request 中每个 selected stream 必须且只能出现一次；identity 改变表现为缺失/额外 selected observation，和显式重复一样被拒绝，不能当作 match。随后按 identity 排序，因此 backend 返回 stream 的 tuple 顺序不同不会产生假 `changed`。任一物理 signature 字段不同均返回 `SourceRevisionComparison.CHANGED`；全部相同则返回 `MATCH`。

该 observation：

- 不进入 Project/plan snapshot/history；
- 不改变 source identity；
- 不包含或暗示完整内容哈希；
- 只为 preflight、reopen/首次消费和发布前重新验证提供比较输入；比较必须使用上述公开 API。

如果 file identity、size、mtime 和 probe signature 都没有变化但文件内容被刻意原地改写，轻量 observation 仍可能漏检。这是 v0.11 已确认的剩余风险，后端不能私自增加 Project 字段来掩盖。

## 11. 语言无关向量与验收

向量位于：

```text
tests/vectors/export_plan/v0_1/
```

schema：

```text
movix.export_plan.vector.v0.1
```

Python adapter：`tests/export/test_export_plan_vectors.py`。

v0.1 固定以下可观察行为：

- 两个显式 preset 与相同节目/grid；
- top-visible linked content、gap black/silence 与半开边界；
- 25 和 30000/1001 CFR ceil counts及尾部 padding；
- 48 kHz absolute windows、44.1 kHz source ownership与 `source_time(k)`；
- hard cut不合并、无关 lower-layer 边界最大合并；
- video-only、VFR target、display transform、unbound；
- source revision request/observation/context 纯值、canonical signature comparison、顺序无关与重复/缺失拒绝；
- 完整 `OutputColorContract` 的精确纯值与语言无关vector；
- `build_export_plan()` 完整只读和 DTO immutability。

本契约及v0.11.2颜色补充通过不单独代表Qt导出入口或v0.11全阶段完成。PyAV backend、MP4与原子发布的当前公开行为见 `EXPORT_BACKEND_V0_1.md`；已获授权并实施中的v0.11.3 job/Qt行为见 `EXPORT_COORDINATION_V0_1.md`。
