# Movix ExportPlan v0.1 契约

> 2026-10-18 当前音频增量：冻结 `AudioRenderSource` 新增 exact 合并电平与源声道意图；backend 只消费 plan，通过 Preview 共用的 Rust DSP 执行，不查询实时 Project 或监听音量。详见 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md)。

## 1. 状态与范围

- 契约版本：`movix.export_plan.v0.1`
- 历史实现阶段：Movix v2 v0.11.1；完整颜色纯契约于 v0.11.2 补齐
- 历史状态：已实现并通过自动测试，2026-07-16；当时的preset、测试数据和Project/Timeline输入语义见下文历史说明
- 当前状态：002T已将plan输入原子切换为exact `ProgramEvaluationSuccess`；`build_export_plan(program, preset_id)`不再读取Project/Timeline或解析URI，不改变`movix.export_plan.v0.1` wire/DTO版本
- 后继接受：**`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`（2026-08-20）。** §13及本任务已完成audio-only/独立Audio Clip、有序audio contributions、source-independent backend交接；共享mixer缺失时阻塞的边界已由后续`movix.media` mixer实现替代；它在目标行为上Supersede §§5–11依赖singular linked audio、`AVClipLink`、linked-only `has_audio_stream`及无video即失败的规定。旧段落继续作为VERIFIED/Historical v0.11.1机制，不是当前consumer/backend路线。
- Media Admission reset状态：**Accepted；001C3已完成Export batch-only admission cutover，001D2完整自动门已通过（`2371 passed、1 skipped`，退出码`0`，唯一skip为`WinError 1314` symlink权限环境项），001D4正式`movix`入口人工复验已通过；v0.4-only Media cutover = Accepted，已提交为`21c54e4`**。plan的纯输入与owner不变；只有最终Export admission READY后才能建立plan，fresh完整`unverified` observation可以READY，`changed/missing/unsupported`不得建立plan。完整Media Product仍未完成。
- Python 公共入口：`movix.export`

本契约定义从exact Program Semantic Evaluation成功结果到不可变离线导出节目计划的纯 Python 边界。当前Project writer/schema为[`movix.project.v0.6`](../formats/PROJECT_JSON_V0_6.md)；Program已经冻结节目帧率、Canvas、segment、source dependency与capability requirement。Export plan不回读Project，也不拥有第二份节目解析或媒体locator。

本阶段不执行媒体 I/O、decode、resample、scale、encode、mux、文件发布或 Qt 交互。`ExportPlan`只冻结调用`build_export_plan()`时的Program语义与Core-issued local target；不复制、不锁定，也不声称冻结目标指向的媒体字节。

当前状态只证明[`Export / Delivery`](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)中与单Sequence、启动时冻结和当前有限节目解析相符的实施子集；不得由EDL需求编号范围反推完整产品已经交付。

## 1.1 显式范围（2026-11-01）

`build_export_plan` 接受一个与 Program RANGE 结果配对的 `timeline_range`。范围导出的 RenderSegment 被平移到以 0 起始的输出
时间线，`ExportPlan.program_start` 保留绝对节目起点；caption/graphics layer 保留绝对节目时间，并在
`resolve_export_video_frame` 中以 `program_start + timeline_index_time` 选取。`program_start` 默认 `Time.zero()`，全 Sequence
导出的 plan 语义与既有契约完全一致。范围与冻结请求的 owner 见
[Delivery Queue and Report](DELIVERY_QUEUE_AND_REPORT_V0_1.md)。

## 2. 模块与依赖边界

```text
movix.export
    ├──→ movix.core：Time、FrameRate、TimeRange与semantic media target
    ├──→ movix.program：exact Program Evaluation结果
    ├──→ movix.preflight：共享纯admission
    └──→ movix.media：公开观察与exact audio sample-grid纯API

movix.core   不依赖 movix.export
movix.media  不依赖 movix.export
```

`models.py`、`planning.py` 与 `revision.py` 纯契约不导入 PyAV、PySide6 或平台文件 API。`SourceRevisionObserver` 是 I/O port；plan builder 不调用它。v0.11.2 private backend 与本纯 plan 层的边界见 `EXPORT_BACKEND_V0_1.md`。

`ExportPlan`、`RenderSegment`、source DTO、preset、revision request/observation都不进入Project JSON、Simple Plan、editing history或dirty计算。`SourceRevisionRequest`不含URI；job execution baseline只用于单次任务内变化检测，绝不成为Project expected baseline。

## 3. 公开 preset 与当前 Program Canvas

v0.11.1建立并保留以下两个公开`ExportPresetId`。`get_export_preset()`仍以表中raster建立版本化基础preset；该表也是原v0.11.1 preset含义和历史测试数据，不能追溯改写：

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
- video CFR：精确等于当前`Project.sequence.program_settings.edit_rate`。

v0.1 只接受以下节目 edit rate：

```text
24000/1001, 24/1, 25/1, 30000/1001, 30/1,
50/1, 60000/1001, 60/1
```

这些字段是plan intent，不证明本机存在对应encoder/muxer。codec provider、编码策略与分发边界以已接受的ADR-0002为准；v0.11.2 backend对完整resolved spec执行capability preflight。

当前NPE-CUT语义中，两个ID是横向/纵向**交付族标识**，不再是第二个可写Canvas owner。`build_export_plan()`的顺序固定为：

1. 从`Project.sequence.program_settings.edit_rate`取得节目帧率，并以传入ID建立相应基础preset；
2. 从同一`ProgramSettings.canvas`取得完整`ProgramCanvas`；
3. 要求`pixel_aspect_ratio == 1/1`，否则结构化返回`export_preset_unsupported`并报告精确PAR；
4. 要求`width_pixels`与`height_pixels`均为偶数，否则结构化返回`export_preset_unsupported`并报告精确尺寸；
5. 用精确Program Canvas宽高替换基础preset的video raster，再把结果冻结进`ExportPlan`。

因此，即使调用方传入portrait交付族，1920×1080 Program Canvas仍生成1920×1080 plan；ID不能覆盖、缩放、交换或重写持久Canvas。当前产品入口`_start_for_program()`只按持久Canvas方向选择上述既有交付族（正方形与横向选择landscape，纵向选择portrait），产品`ExportPanel`不显示第二个Canvas/preset selector；最终尺寸仍只来自Program Canvas。当前唯一产品Qt Export链是`_WorkspaceExportRuntime -> ExportCoordinator`；`ExportPanel`只承担投影与intent，不拥有第二writer、relay、timer或coordinator。历史`QtExportController`独立adapter及其standalone测试oracle已由001D2删除，不属于当前公共API或Canvas owner。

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
    program: ProgramEvaluationSuccess,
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
ExportPresetId / ExportPreset
ExportLayerFrameTarget / ExportVideoFrameKind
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

当前`build_export_plan()`执行以下只读步骤；Project/Timeline直读步骤是Historical/Superseded v0.11.1实现，不再是当前API：

1. 校验exact `ProgramEvaluationSuccess`及其full semantics/correlation；
2. 从`ProgramHeader`固定节目edit rate、EOS与精确Program Canvas，再固定交付族preset及完整输出颜色/fit intent；
3. 逐值消费Program segments、source dependencies与capability requirements，不重新求值video/audio；
4. 将当前Program DTO投影到`RenderSegment`、精确输出counts与source revision requests；
5. 保留Program给出的source identity、逻辑source range、binding、presentation offset、cadence和display transform；
6. 返回不引用可变 Project 的纯 DTO graph。

plan建立后发生的edit/undo/redo、Program Settings Apply、Save/Save As或标签切换不改变已返回DTO。上述动作只会改变同一标签未来的新Start；retry继续使用上一次失败或取消任务的冻结request。plan不保存Project、history、Workspace、decoder、codec context、文件handle、buffer、worker、clock、Qt/PyAV对象或进度。

这只是 Project 语义 snapshot。URI 指向的文件可能在导出期间离线、被替换或原地变化；v0.11.2 必须按第 10 节观察和重新验证，不能把 immutable DTO 等同于媒体 byte snapshot。

## 6. 节目选择与 segment partition（v0.11.1选择算法为Historical/Superseded）

当前002T builder不再执行本节旧resolver；它逐值消费Program partition。以下§6.1–§6.2保留v0.11.1/当前linked-only DTO的实现背景，后继独立音频目标以§13为准。

### 6.1 video

Historical v0.11.1算法以Timeline `0/duration` 与所有video Clip的start/end为候选边界，并在每个半开候选区间左端调用Core `resolve_video_at()`：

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

这与旧Preview的top-visible + linked original audio有限策略相同，但导出边界不依赖`movix.app`。这些契约测试只证明Historical有限子集，不能限制§13的Accepted目标。

该Historical算法不是[`Program Semantic Evaluation`](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。当前002T已经删除Project/Timeline重解析并消费exact Program结果；当前Program/plan DTO已切换到可选video与有序audio contributions，不得恢复旧resolver或以历史限制audio-only/独立audio。

当前实现只要任一segment有audio contribution即`has_audio_stream=True`；零贡献全程不创建纯静音audio stream；unlink不得改变Program contribution或该值。

unbound 仍是合法 Core/plan 状态。source DTO 与 `SourceStreamRequirement` 保留 `binding=None`；v0.11.2 preflight 必须返回明确 `media_binding_missing`，不得用 Core Stream ID、唯一物理流或类型序号回退。

## 7. 绝对视频 frame grid

令Timeline duration为`D`、`Sequence.program_settings.edit_rate`为`F`：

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

`VideoDisplayTransform`、source pixel aspect 与 Clip-owned 静态 `ClipTransform`/`opacity`/`blend_mode` 原样进入 source DTO；前者表达先 horizontal mirror、再 clockwise rotation 的 Core intent，后者表达用户 Transform。Program Canvas 光栅与 program 构图几何在 plan 的 preset video spec 中表达，但默认原尺寸居中/裁切语义由 `ClipTransform`（默认 identity）与共享 compositor 承担，preset ID 不是第二 Canvas owner；plan 不执行 pixel 运算。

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
| `export_frame_rate_unsupported` | `ProgramSettings.edit_rate`不在v0.11 allowlist |
| `export_preset_unsupported` | preset未显式选择/不受支持，或当前profile不接受Program Canvas的非方形像素/奇数尺寸 |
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

既有语言无关vector与Python adapter已在独立音频原子cutover中迁移：segment使用有序`audio_contribution_clip_ids`数组，零项为空数组，不再出现singular `audio_clip_id`或`audio_silence_reason`。直接单测继续补充audio-only、多贡献preflight与shared mixer执行。

v0.1 固定以下可观察行为：

- 两个显式 preset 与相同节目/grid；
- 交付族preset ID不能覆盖Project v0.6的精确Program Canvas；
- top-visible linked content、gap black/silence 与半开边界；
- 25 和 30000/1001 CFR ceil counts及尾部 padding；
- 48 kHz absolute windows、44.1 kHz source ownership与 `source_time(k)`；
- hard cut不合并、无关 lower-layer 边界最大合并；
- video-only、VFR target、display transform、unbound；
- source revision request/observation/context 纯值、canonical signature comparison、顺序无关与重复/缺失拒绝；
- 完整 `OutputColorContract` 的精确纯值与语言无关vector；
- `build_export_plan()` 完整只读和 DTO immutability。

本契约及v0.11.2颜色补充通过不单独代表Qt导出入口、完整Program Semantic Evaluation、Preview/Export Canvas视觉一致性或Export / Delivery Product完成。PyAV backend、MP4与原子发布的当前公开行为见[`EXPORT_BACKEND_V0_1.md`](EXPORT_BACKEND_V0_1.md)；v0.11.3历史job/Qt证据与当前Workspace lifecycle见[`EXPORT_COORDINATION_V0_1.md`](EXPORT_COORDINATION_V0_1.md)。

## 12. v0.4-only Media Admission reset（Accepted；001D2完整自动门已通过）

- Project expected baseline为`None`不阻止首次Export。fresh完整observation加严格binding、stream事实、decode/capability与delivery policy足以通过；结果仍标记`unverified`，不能伪装为`match`。
- `match`可以通过；`changed`、`missing`、`unsupported`必须在`build_export_plan()`前typed blocked，不能以旧URI、opaque target、其他stream或其他文件fallback。
- `SourceRevisionObservation`及job execution baseline仍只属于单个Export job，用于开始到发布前的变化复核；它们不建立或更新Project expected baseline，不推进Project/history/dirty/revision。
- observation/probe I/O可以在admission中发生；plan构建、backend prepare、decode、encode、mux、临时输出、验证与publish只能在最终Export READY后发生。

本节supersede本文中任何把Project baseline存在当作Export首次消费前提、把legacy输入当作当前产品路线或把002T描述为已完成最终Media Admission的结论。001D2完整自动门及001D4正式`movix`入口人工复验已验证当前代码允许fresh完整`unverified` admission并删除旧输入路线；v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`，但不得据此宣称完整Media Product。

## 13. Accepted后继：独立节目音频Export消费

### 13.1 Product锚点与共同Program输入

本节直接追踪[Export / Delivery Requirements](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)的`EDL-REQ-019`、`EDL-REQ-133`、`EDL-REQ-135`与`EDL-SC-038`，并消费[Program Semantic Evaluation §26](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)的Accepted结果。

- audio-only和独立Audio Clip是受支持的Program内容，不得再触发`export_no_video_program`。`video is None`的节目区间按既有Program Canvas black background生成视频帧；audio contribution仍正常进入成片。
- 空Program仍由`eos == 0`、无segments和无贡献在preflight阻塞；不得生成成功空文件。仅无video不等于empty，仅无audio也不等于empty。
- Export plan逐值消费Program给出的可选video与有序audio contributions；不遍历Timeline、不查询`AVClipLink`、不按Track或container顺序重新选择。
- unlink前后Program contributions不变，因此plan、source revision requests、`has_audio_stream`与最终声音必须不变。

### 13.2 同一plan DTO家族的目标形状

后继cutover修改现有`AudioRenderSource`和`RenderSegment`，不创建v2 plan、compat field、adapter或第二wire路线。目标`AudioRenderSource`删除`link_id`、`linked_video_stream_id`、`linked_video_binding`与`linked_video_presentation_offset`，保留exact Audio contribution需要的：

```text
track_id / clip_id / asset_id / stream_id
media_target / exact audio binding
audio presentation_offset / source_range / declared_sample_rate
source_sample_window（可在现有规则下为None并由READY observation补足）
```

目标segment核心形状为：

```python
@dataclass(frozen=True, slots=True)
class RenderSegment:
    timeline_range: TimeRange
    video_layers: tuple[VideoRenderSource, ...]
    audio_contributions: tuple[AudioRenderSource, ...]
    audio_output_window: AudioOutputWindow
```

`audio_contributions`顺序与Program逐值相同；零项就是该window的规范静音，不再用link-derived `ExportAudioSilenceReason`建立第二节目解释。`video_layers`按Program层序bottom-to-top逐值相同，每项携带identity、`source_range`、`display_transform`、`ClipTransform`、`opacity`、`blend_mode`；零项表示该window无视频层（节目黑背景），多项由Export backend解码后调用`movix.media`共享compositor合成。多项的每个source time均按其自身`source_range`和相同absolute output grid计算；任何source-time helper必须显式指定contribution identity/index，不能沿用singular `segment.audio`暗中选择一项。

`ExportPlan.has_audio_stream`当且仅当任一segment存在至少一项audio contribution。若为true，backend创建覆盖完整encoded duration的audio stream，并对零贡献segment及CFR padding写规范silence；若全程零贡献则不创建纯静音audio stream。

这些字段已经作为同一DTO家族的当前公共实现；没有v2 plan、compat field、adapter或第二wire路线。当前`movix.export.__all__`已删除`ExportAudioSilenceReason`、singular audio字段与`ExportFitMode`；名称与数量以[API Map](../PYTHON_PACKAGE_API_MAPS.md)为准。

### 13.3 final preflight、plan与backend

Export顺序固定为：

```text
frozen Program
    -> batch Media observation
    -> offline shared preflight（含全部Program capability evidence）
    -> READY
    -> build_export_plan()
    -> backend prepare/render/verify/publish
```

| Program audio | offline evidence | 结果 |
| --- | --- | --- |
| 零贡献 | 不要求decode/mixer | 可按video/black节目建立plan；无audio stream |
| 任一时刻最多一项 | exact Audio Stream及offline decode能力ready | 建立有序single-contribution plan并严格解码 |
| 任一时刻两项及以上 | `AUDIO_CONTRIBUTION_MIX=SUPPORTED` | 建立完整tuple plan，由共享`movix.media` offline mixer执行 |
| 任一时刻两项及以上 | mixer unsupported/unknown | 现有`CAPABILITY_UNSUPPORTED`/`CAPABILITY_UNKNOWN`使final Export preflight BLOCKED；不建plan、不创建job/backend/temp file |

不得选第一项、选择top/bottom Track、串行覆盖、输出部分Track或把多贡献写成silence。Preview realtime可与Export offline拥有不同evidence，但Export不得修改Program集合以取得READY。

### 13.4 source-independent backend与Diagnostics

- 每项`AudioRenderSource`只生成exact Audio Stream decode request；backend不打开关联video验证首PTS/offset。binding、first PTS、presentation offset、sample rate和revision比较继续由Media observation/shared preflight拥有。
- READY后backend可以使用已冻结observation建立source-independent request；物理执行不得用unique stream/container order fallback，也不得让解码失败变成silence。
- READY前的media/mixer capability blocked或plan typed failure继续复用现有`export_preflight_or_plan_failure` observation。
- READY后的exact audio decode、resample、共享mixer、encode/mux/verify/publish typed failure优先复用现有`export_backend_failure` handoff、job/lease/lifecycle和Retry；不得新增audio日志路线、writer或observer。
- 共享mixer执行映射到既有closed Export backend error/phase与strict Entry grammar（decode/失败一律typed `MediaError`），不新增第二Diagnostics category。
- success、用户取消/拒绝覆盖、stale、closed与正常late result继续不建立泛化observation；terminal late只按既有Debug-only规则丢弃。
- 唯一observer/runtime/writer/redactor、四profile、safe alias、隐私过滤与Entry grammar保持冻结。本设计批不修改Local Diagnostics authority、application entry或Diagnostics源码。

### 13.5 cutover与完成线

实现必须与Program DTO、Preview consumer和source-independent decoder同一原子cutover，删除singular `audio`、link/video字段、`ExportAudioSilenceReason`、无video即失败oracle、linked-only vector expected及旧backend request；既有语言无关vector/runner必须迁移到最终tuple，不能删除或以Python-only测试替代，不保留compat字段、双跑或fallback。自动门还必须覆盖audio-only black+audio、独立audio、unlink等值、零/一贡献、offline mixer supported与unsupported/unknown矩阵、round-trip source revision请求和取消/stale/late隔离。

Export consumer、source-independent backend request与plan DTO已完成原子cutover；自动测试覆盖audio-only black+audio、独立audio、unlink等值、零/一贡献、多贡献preflight READY与共享mixer执行（编码前PCM与逐项解码和相等）、source revision和取消/stale隔离。`EDL-SC-038`完整Product和正式GUI/入口验收仍未完成。
