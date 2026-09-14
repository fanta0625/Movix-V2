# Movix Media Probe / Import v0.1 契约

## 1. 文档状态与范围

- 状态：已实现（Movix v0.9.2）。
- 公共导入路径：`movix.media`。
- Core 前置契约：`TIMELINE_CORE_V0_2.md`、`TIMELINE_CORE_PYTHON_API_V0_2.md`。
- 真实来源：本文与 `tests/media/` 契约测试共同固定公开行为；PyAV 实际兼容性以真实 fixture 测试为准。

本文固定本地媒体只读探测、规范化纯数据 probe、真实 Asset 原子导入和严格物理流选择边界。
不定义 Qt、播放器、波形、导出、relink、代理、资产库或云媒体行为。

## 2. 模块与依赖边界

```text
local filesystem path
        ↓
movix.media + optional PyAV
        ↓
immutable MediaProbe
        ↓
movix.media.import_probed_asset()
        ↓
movix.core Project.add_asset()（一次提交）
```

- `movix.media` 可以依赖 `movix.core` 的纯值类型，并在真正 probe 时延迟导入 PyAV。
- `movix.core` 不依赖 `movix.media`、PyAV、`Path`、Qt 或 decoder。
- `[media]` 是 optional runtime extra，声明 `av>=16.0,<18.0`；Core 的基础 runtime dependency 仍为空。
- `[desktop-preview]` 继续独立声明 PySide6 和同一 PyAV 范围，既有安装命令不依赖 extra 自引用。
- v0.9.2 已用 PyAV 17.1.0 及其 bundled FFmpeg 62.x 库验收。版本范围内其他 wheel、codec 和平台仍须各自 smoke。
- `Path` / `PathLike` 只进入 I/O 函数参数；PyAV container、stream、frame、side data 和文件句柄都不进入 `MediaProbe`、Core 或 Project JSON。

PyAV API 依据：

- <https://pyav.org/docs/stable/api/stream.html>
- <https://pyav.org/docs/stable/api/time.html>
- <https://pyav.org/docs/stable/api/container.html>

## 3. 公开纯数据 API

### 3.1 Cadence 请求

```python
class CadenceProbeMode(str, Enum):
    NONE = "none"
    FULL_SCAN = "full_scan"
```

只接受枚举实例，不接受等价裸字符串。该枚举属于 probe 请求，不进入 Core 或 Project JSON。

### 3.2 Probe stream

```python
@dataclass(frozen=True, slots=True)
class ProbedVideoStream:
    container_stream_index: int
    format_stream_id: int | None
    duration: Time | None
    first_presentation_time: Time
    presentation_offset: Time
    frame_rate_mode: VideoFrameRateMode
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform


@dataclass(frozen=True, slots=True)
class ProbedAudioStream:
    container_stream_index: int
    format_stream_id: int | None
    duration: Time | None
    first_presentation_time: Time
    presentation_offset: Time
    sample_rate: int | None


ProbedStream = ProbedVideoStream | ProbedAudioStream
```

- `container_stream_index` 是整个 container 的非负全局 index，不是 video/audio 类型相对序号。
- `format_stream_id` 是格式特定二次校验值；缺失时为 `None`，不能取代全局 index。
- `first_presentation_time` 是归一化前的精确物理首 presentation time，可以为负或非零。
- `presentation_offset` 是相对同一 Asset 最早可用 A/V 首 presentation time 的非负精确差值。
- `duration` 是 Stream 本地 source-time 长度，不包含 offset；header 无可信正时长时为 `None`。
- Audio `sample_rate` 只描述物理采样率，不量化任何逻辑 `Time`。
- 所有字段都是纯 Core 值或标量；对象可比较、可 hash、不可修改。

### 3.3 Probe aggregate、忽略项与诊断

```python
@dataclass(frozen=True, slots=True)
class IgnoredStream:
    container_stream_index: int
    stream_type: str
    format_stream_id: int | None
    reason: str


@dataclass(frozen=True, slots=True)
class MediaDiagnostic:
    code: str
    message: str
    container_stream_index: int | None = None
    details: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class MediaProbe:
    cadence_probe_mode: CadenceProbeMode
    streams: tuple[ProbedStream, ...]
    ignored_streams: tuple[IgnoredStream, ...] = ()
    diagnostics: tuple[MediaDiagnostic, ...] = ()
```

- `streams` 严格按全局 index 升序且 index 唯一；至少包含一条可用 A/V Stream。
- `ignored_streams` 同样按全局 index 升序，不能与 `streams` 重叠。
- subtitle、data、attachment、attached picture 或其他 v0.9 不支持的类型不会成为 Core Stream；其存在和原因保留在 `ignored_streams`。
- diagnostic 是可观察信息，不是 Core 工程真相；details 规范化为按 key 排序的不可变 string pairs。

## 4. `probe_local_media()`

```python
def probe_local_media(
    path: str | PathLike[str],
    *,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.NONE,
    cancel_event: Event | None = None,
) -> MediaProbe: ...
```

`cancel_event`是异步 observation owner 使用的 cooperative cancellation port；为`None`时保持同步 probe 行为。设置后，函数在文件 I/O、视频 frame scan 和音频 frame scan 的可中断检查点抛出内部取消控制流，调用方不得把它映射为媒体失败或用户可见错误。

### 4.1 文件与 Stream 规则

- 只读一个已经存在的本地普通文件；本函数不解析或保存 Asset URI，也不修改 Project。
- 保留全部可解码、非 attached-picture 的 video/audio streams，不自动选择第一条。
- 只要至少有一条可用 video 或 audio，video-only、audio-only 和无音频视频均合法。
- 零可用 A/V Stream 返回 `media_has_no_supported_streams`。

### 4.2 精确 presentation time

对每条可用 Stream：

```text
physical_start = stream.start_time * stream.time_base
```

header timing 缺失时，只向前解码到首个同时具有 PTS 和 time base 的 frame/sample；仍无法取得时返回
`media_timing_unavailable`，不得假设零。随后：

```text
asset_origin        = min(all supported A/V physical_start)
presentation_offset = physical_start - asset_origin
```

原始负/非零时间只保留在 probe；导入 Core 的 offset 始终非负。音频时间全程使用 `Fraction` / `Time`，
不按 sample rate 舍入。

### 4.3 cadence

- 默认 `NONE` 最多做首 PTS/display 所需的最小前向读取，绝不为了 cadence 解码完整视频；每条视频固定为 `unknown` / `frame_rate=None`。
- `average_rate`、`base_rate`、`guessed_rate` 只进入 `header_frame_rate_candidates` diagnostic。
- 只有显式 `FULL_SCAN` 才解码视频到流结束并按 presentation order 比较精确 PTS。
- 所有 frame 均有可比较 PTS、扫描完整、至少两个严格正 delta 且全部相等时为 `constant`；精确 `frame_rate` 是共同 delta 的倒数。
- 完整扫描实际观察到至少两个不同的严格正 delta 时为 `variable` / `None`。
- 解码未完整、任一 PTS 缺失、重复/非单调 PTS 或 delta 不足时均为 `unknown` / `None`，不得猜测。
- `cancel_event`在视频和音频 decode loop 的每个 frame 检查；取消时关闭当前 container 并停止后续 stream，不生成部分 probe。
- v0.4-only admission的异步media observation owner只把`FULL_SCAN`视为完整消费证据；任一视频stream仍为`unknown`时以typed `cadence_evidence_incomplete`失败，不能用`header_frame_rate_candidates`或其他header rate fallback取得READY。observation本身永不建立baseline。

### 4.4 display transform

- 优先读取 decoded frame 的 FFmpeg `DISPLAYMATRIX` side data；不存在 matrix 时才读取兼容 `rotate` tag。
- FFmpeg 九元素顺序是 `(a, b, u, c, d, v, x, y, w)`；`a/b/c/d/x/y` 使用 16.16，`u/v/w` 使用 2.30。`u`、`v` 非零或 `w != 1 << 30` 属于 Core 无法表达的 perspective；`x`、`y` 非零属于 Core 无法无损保存的 translation，两类都返回 `unsupported_display_transform`。
- matrix 规范化到 Core“先水平镜像，再顺时针旋转”的八种正交方向。
- matrix 与 tag 冲突时 matrix 胜出，并产生 `display_transform_conflict` diagnostic。
- 非 0/90/180/270 tag、shear、任意角度、perspective、translation 或其他不能精确表示的 matrix 返回 `unsupported_display_transform`，不能降级 identity。

### 4.5 pixel aspect ratio

- 优先读取 `AVStream.sample_aspect_ratio`，为空时读取 codec context 的同一字段。
- 容器或 VUI 未声明 sample aspect ratio 时，AVFormat 报告为未指定（PyAV `None`）；`av_guess_sample_aspect_ratio` 在无法判定时同样返回未定义 `0/1`。因此显式 `1/1` 是 Movix observation owner 自己声明的规范化政策，不是 FFmpeg 的默认值；未声明 PAR 不把整条视频流当作 probe 失败。
- 显式非 `1/1` 的 PAR 逐值保留，不得规范化、取整或猜测。
- coded raster（`coded_width_pixels`/`coded_height_pixels`）无法读取仍是真实文件/Stream 失败；只有 PAR 未声明才使用 `1/1`。
- 规范化结果同时进入 probe Stream、`expected_media_baseline` 与代表缩略图校验，不能出现同一物理流在 baseline 与 fresh observation 之间取值不一致。

## 5. `import_probed_asset()`

v0.4-only reset已经Accepted：底层`import_probed_asset()`只负责在隔离candidate Project中把fresh FULL_SCAN转换为完整Core Asset；它不拥有live Project、ProjectSession或history。正式产品Import已接入`WorkspaceCommandRouter -> ProjectSession.editing`：用户在Review中确认有效集合后，candidate Asset、全部受支持Stream、`expected_media_baseline`和`confirmed_stream_ids`作为一个统一Project transaction提交；失败、取消、重复冲突或stale不留下部分Asset/baseline/history。

```python
def import_probed_asset(
    project: Project,
    probe: MediaProbe,
    *,
    asset_id: EntityId,
    name: str,
    semantic_media_target: SemanticMediaTarget,
    stream_ids: Mapping[int, EntityId] | None = None,
    expected_media_baseline: ExpectedMediaBaseline | None = None,
    confirmed_stream_ids: Sequence[EntityId] | None = None,
    metadata: Metadata | None = None,
) -> Asset: ...
```

- `asset_id` 必须显式提供；`semantic_media_target` 原样交给 Core 保存，与 probe I/O path 分离。
- 先为 probe 中全部 Stream 构造 Core 值和合法 `ContainerStreamBinding`，再调用一次 `Project.add_asset()`。
- 默认 ID 为 `video-stream-<global_index>` / `audio-stream-<global_index>`。
- `stream_ids` 可以只覆盖部分 Stream；key 必须是 probe 中支持的全局 index，未覆盖项仍用默认 ID。
- `expected_media_baseline`和`confirmed_stream_ids`只影响candidate Asset的Core值；正式提交仍由ProjectSession统一校验并原子发布。
- 输出顺序继续按全局 index；每条新导入真实 Stream 必须 bound，绝不降级为 unbound。
- Video 只复制 probe 已证明的 cadence/display；Audio 精确保留 offset/sample rate，不做 sample quantization。
- 不创建 Timeline、MediaClip 或 `AVClipLink`，不自动选择原声音频。
- mapping、Core 构造或 `add_asset()` 任一步失败时，Project 与失败前 `to_dict()` 完全相同。

## 6. 严格物理流选择

```python
def select_bound_stream(
    probe: MediaProbe,
    stream: AssetStream,
) -> ProbedStream: ...
```

该纯数据 API 固定所有 binding-aware 媒体消费者必须复用的选择顺序：

1. Core Stream `binding=None` 立即返回 `media_binding_missing`；即使 probe 只有一条同类型流也不能回退。
2. 只按整个 probe/container 的 `container_stream_index` 查找；缺失返回 `media_binding_index_missing`。
3. probe kind、binding kind、Core Stream kind 必须一致，否则 `media_binding_kind_mismatch`。
4. binding 的 `format_stream_id` 非空时必须与实际 probe 值一致，否则 `media_binding_id_mismatch`。
5. 任一失败不扫描替代流、不解析 Core Stream ID、不修改 binding/Project/link。

`select_bound_stream()` 返回纯 `ProbedStream`，不泄露 PyAV 对象。decoder/exporter 打开真实 container 后必须执行同一全局 index/kind/optional ID 校验。

v0.11.2 将v0.10 playback decoder中已有的同序校验提炼为公开optional-backend API `select_bound_pyav_stream(container, binding)`，供media/export private PyAV模块复用。它按global index、kind和optional format ID严格返回PyAV-like stream，失败仍使用同一`media_binding_*`错误且绝不fallback。该API不是纯probe/plan值，不得进入Core、Project JSON、app状态或公开DTO payload。

v0.9.4 的 Qt `RealMediaAdapter` 已迁移到该边界：app 构造的纯 `PreviewRequest` 携带目标 VideoStream 的 `binding` 与 `display_transform`；adapter 在完整 `container.streams` 中按全局 index 定位，并校验 kind 与可选 format ID。`binding=None` 在打开或扫描容器前返回 `media_binding_missing`，即使文件只有一条视频流也不回退。解码得到 `QImage` 后按 Core 语义先水平镜像、再顺时针旋转；Qt 不查询或改写 Project。

## 7. 结构化错误

```python
@dataclass(frozen=True, slots=True)
class MediaError(Exception):
    code: str
    message: str
    container_stream_index: int | None = None
    details: tuple[tuple[str, str], ...] = ()
```

调用方判断稳定 string `code`，不解析英文 message：

| code | 当前使用场景 |
| --- | --- |
| `media_dependency_missing` | 未安装 optional PyAV |
| `media_file_missing` / `media_not_file` / `media_access_denied` | 本地 path 不可读 |
| `media_open_failed` | PyAV/FFmpeg 无法打开容器 |
| `media_probe_failed` | stream table、解码或 probe DTO 无法可靠建立 |
| `media_has_no_supported_streams` | 没有可导入的 A/V Stream |
| `media_timing_unavailable` | 无法取得精确首 presentation time |
| `unsupported_display_transform` | display 信息不能无损归一化 |
| `media_stream_selection_required` | 自定义 Core Stream ID mapping 非法 |
| `media_binding_missing` | Core Stream 没有物理 binding |
| `media_binding_index_missing` | 保存的全局 index 不存在 |
| `media_binding_kind_mismatch` | 物理/binding/Core kind 不一致 |
| `media_binding_id_mismatch` | 非空 format-specific ID 不一致 |

`unsupported_media_scheme`、`relative_media_uri_without_project`、`media_decode_failed` 等已在 v0.9 计划中为未来 URI/decoder 消费者保留；本地 path probe/import 不伪造这些错误。
MediaError 不扩张 Core `ErrorCode`，也不使合法 unbound Stream 或 `AVClipLink` 失效。

## 8. 向量、fixtures 与已知风险

- 语言无关 normalized-probe 向量：`tests/vectors/media_import/v0_1/`。
- 真实媒体与 SHA-256：`tests/fixtures/media/README.md`、`SHA256SUMS`。
- 真实覆盖：`30000/1001 + 48 kHz` A/V offset、多视频/多音频、video-only、VFR、多种 PTS delta、90° display matrix。
- fixture 是程序生成的 CC0-1.0 内容，生成器只使用 PyAV wheel，不调用系统 `ffmpeg`。

已知边界：不同容器/codec 可缺失 duration、PTS 或暴露不同 side data；PyAV/FFmpeg patch 版本可能产生字节不同的编码；同一路径被另一份 stream table 相同的内容替换无法由 binding 发现；v0.9.2 不做 content hash identity、relink、进度/取消、代理或生产分发许可审计。
