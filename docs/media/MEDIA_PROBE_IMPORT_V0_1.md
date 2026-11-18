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
- 逐帧证据与有界读取（2026-11-06 修订）：matrix 仍按**每一帧**读取原始 FFmpeg side data，因此后续帧
  才出现的 matrix、rotation 相同但 matrix 变化、镜像变化、以及 translation/shear/perspective 等不支持
  变换都在当帧被发现并按原有 `unsupported_display_transform` 拒绝，检测能力与语义不因内存优化改变。
  读取路径是唯一变化点：PyAV 的 `Frame.side_data` 属性会在 frame 上缓存 `SideDataContainer`，而该容器
  又持有该 frame，形成只能由循环 GC 回收的引用环（4K 每帧约 12 MiB，一次 `FULL_SCAN` 因此保留数 GB
  已解码帧）。因此本模块直接构造同一视图类（`av.sidedata.sidedata.SideDataContainer(frame)`），不写回
  frame 的缓存，视图与 frame 随循环迭代按引用计数释放；不调用任何周期性 `gc.collect`，也不改变
  `FULL_SCAN` 的流式消费。实测：4K/241 s 素材完整校验峰值从 5586 MB 降到 167 MB（仅 decoder 工作集），
  50 帧序列读取后存活 frame 2 个（旧路径 51 个）。证据见[优化计划 §16](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#16-4k-播放内存调查与修复2026-11-06-交付)。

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

## 9. 临时素材与后台完整校验（2026-11-04 交付）

本节把[优化计划](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md) §10 的设计方向收敛为可实施
语义，并固定产品管线：**快速索引导入 + 后台完整校验**。Contract owner 仍是本文；持久字段形状由
[Project JSON v0.19](../formats/PROJECT_JSON_V0_19.md) 拥有。

### 9.1 证据等级（单一 owner）

每条 Asset 恰有一个持久 `MediaValidationRecord`（Core `validation`）：

```text
FULL_SCAN_PENDING   只有容器索引 + header 事实；可编辑，不可被 Preview/Export 消费
FULL_SCAN_READY     完整扫描已证明 cadence/duration/display，baseline 为完整签名
FULL_SCAN_FAILED    完整校验失败；保留 Asset 与已有编辑，只更新 typed failure
```

`QUICK_READY` 是**候选观察等级**而不是持久 Project 状态：它只存在于导入 review 的候选上，
确认时同一个事务直接写入 `FULL_SCAN_PENDING`。因此不存在“候选状态被偷偷当成最终事实”的第二
路线，也不需要在文档里保存临时状态。

record 只绑定 `state`、未证明的 `declared_frame_rate` 与闭合 `failure`。物理 revision 绑定由
Asset 的 `expected_media_baseline` 拥有；observation/decoder token 不持久化（见 §9.6）。

### 9.2 快速索引（`CadenceProbeMode.NONE`）

- 导入 review 只做快速索引：容器/stream table、精确首 presentation time、duration、coded
  raster、display transform、PAR、首帧颜色事实与 header rate 候选。
- 快速索引**不**产生 cadence：provisional Asset 的每个 `VideoStream` 都是
  `frame_rate_mode=unknown` / `frame_rate=None`；Core 拒绝 provisional Asset 携带已证明 cadence。
- `declared_frame_rate` 只来自 `header_frame_rate_candidates` diagnostic（依次取
  `average_rate`、`base_rate`、`guessed_rate`）；多条视频流声明不一致时整条 Asset 记为 `None`，
  不选择其一。
- `declared_frame_rate` 只用于放置时的 conform 决策：声明存在且与 edit rate 不兼容时，放置候选
  使用 `ConformPolicy.NEAREST_FRAME`（与已证明 cadence 的既有规则一致）；它**不**用于帧号映射、
  不参与 Preview/Export 的完整证据，也不写入 Stream。

### 9.3 导入与后台校验

1. review 确认后，candidate Asset、受支持 Stream、quick baseline、`FULL_SCAN_PENDING` 与
   provenance 作为一次 Project transaction 提交；history/dirty/revision 只发生一次。
2. Workspace 为该标签启动后台完整校验（`movix.app.media_validation`）：每个未验证 Asset 一个
   `FULL_SCAN` 请求，work key 为 `(target, resolved location, FULL_SCAN)`。同一物理工作的重复
   请求只增加 subscriber，不重复 decode。
3. 已在进行中的同一 Asset（同 target + 同 baseline）不因普通 Project 编辑重复订阅；切换标签、
   关闭标签会取消该 scope 的 pending work。
4. 成功后先在**候选 Project**上验证完整事实（`build_media_validation_candidate`，与提交同一
   `SetAssetMediaValidationEdit`）；只有候选被 Core 接受时才构建完整 Stream 事实 + 完整 baseline
   + `FULL_SCAN_READY` 的一次事务更新（stream ID、binding、confirmed set、bins 与用户 metadata
   原样保留）。
5. 失败后保持 Asset/Clip，写成 `FULL_SCAN_FAILED` + typed `failure`；失败不会被自动重扫（避免
   永久损坏文件在每个 Project revision 反复整片解码），同一文件的新一轮校验只由显式 Retry
   （Media Panel Recheck）触发。`FULL_SCAN_PENDING` 则会在工程重开或该标签 refresh 时继续。

全片校验不能耗尽快速观察的执行资源。`MediaObservationOwner` 在 `max_workers >= 2`
时从同一总预算保留一个 worker 给 `CadenceProbeMode.NONE`，其余 worker 执行 `FULL_SCAN`。
默认两个 worker 因此为一个快速观察槽和一个全片校验槽；显式配置一个 worker 时仍为串行。
此隔离覆盖 Media Panel 的代理预判与 Source/Timeline 放置准入，不绕过 fresh observation、
不降低证据等级、不取消或重启正在运行的扫描。两类工作仍共用同一 owner 的去重、缓存、
订阅、取消、stale 与关闭边界。回归见 `tests/media/test_observation_owner.py` 与
`tests/ui/test_qt_media_quick_admission_semantic.py`。

### 9.4 freshness 与 stale

- 完整校验结果只有在 Asset 仍等于订阅时捕获的 `semantic_media_target` 与
  `expected_media_baseline` 时才可发布；Relink/Replace/Reselect/删除或任何 baseline 变化都让迟到
  结果成为 stale，零副作用。
- 完整 baseline 与快速 baseline 除 cadence 字段外必须逐值相同（identity、size、mtime、stream
  集合与其余 Stream 事实）；否则整次校验视为 stale，不覆盖当前 Asset。
- 完整校验必须按保存的 binding 找到每条 Stream：index 缺失、kind 不符或 format ID 不符都是
  `binding_mismatch`，绝不回退到第一条同类型流。

### 9.5 与编辑/时间语义的边界

- 临时素材可以放置、移动与普通 trim：Core 在 `VideoStream.frame_rate is None` 时按 Time 语义接受
  边界，不伪造帧号。Timeline filmstrip/waveform 使用快速观察的 `source_presentation_time` 取样，
  不需要 cadence。
- 完整校验会写入已证明 cadence。若该 Asset 上已有 Clip 的 conform/source 边界无法与新事实共存，
  候选 Project 被 Core 拒绝，本次校验**在同一次更新里**改为 `FULL_SCAN_FAILED` +
  `validation_incompatible_with_edits`：Clip、Stream 与 baseline 保持逐值不变，不存在部分写入，
  也不静默改变 conform；用户得到可重试的 typed 失败（Media Panel 显示失败、Preview/Export 以
  `media_validation_failed` 阻塞）。
- 决策与提交之间若 Project 已变化（竞争窗口），标签运行时**不静默丢弃**：先复核候选是否仍可被
  Core 接受，不可接受时发布上述 typed 失败；其他竞争只在状态栏明确提示需要从 Media Panel 重试，
  不修改证据。已 `FULL_SCAN_READY` 的 Asset 不会被迟到失败降级。

### 9.6 持久与不持久

持久：`state`、`declared_frame_rate`、`failure`、quick 或完整 baseline、Stream 事实。
不持久：PyAV/Qt 对象、decoder、observation token、evidence revision、worker/取消状态。

### 9.7 消费门禁

| 消费者 | PENDING | READY | FAILED |
| --- | --- | --- | --- |
| Media Panel 卡片 | 可用，显示 `Verifying media` | 可用（quick index 复核，不再重扫） | 可用，显示 `Media verification failed` 与重试提示 |
| Source 放置 admission（Append/Insert/Overwrite、Media Panel drop） | 可用（不声明 verified） | 可用（quick index 复核） | 可用 |
| Timeline 放置/移动/普通 trim/filmstrip | 可用（不声明 verified） | 可用（quick index 复核，卡片可声明 verified） | 可用 |
| Preview（`ON_DEMAND_PTS`，见 §10.3） | 可用：唯一生产解码会话按真实 PTS 播放，并显示 `Verifying media` | 可用（quick index 复核，播放期按真实 PTS 证明） | 阻塞 `media_validation_failed` |
| Preview（`REQUIRE_FULL_SCAN`） | 阻塞 `media_validation_pending` | 完整路径 | 阻塞 `media_validation_failed` |
| Export / Burn-in / delivery（`CONSUMED_RANGE_PTS`，见 §9.7a） | 可用：只做 quick index 预检，导出时按真实 PTS 验证实际消费区间 | 可用（quick index，不再重扫） | 按 `failure` token 分流：见 §9.7a |
| 转场 handle 精确 admission（`_inspect_transition_media`，含 Paste 转场） | 阻塞 `media_validation_pending` | 完整路径（FULL_SCAN） | 阻塞 `media_validation_failed` |

输入颜色不是本节的证据等级：颜色 admission 由 [Color Contract §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md)
独立决定。普通可支持 SDR 素材（8-bit、≥1280×720）缺失颜色 metadata 时使用唯一 BT.709 limited 默认
解释，因此导入后即可预览；明确的 HDR/不支持/冲突仍独立阻塞。媒体证据等级不足与颜色阻塞互为独立门禁，
不得把其中一个当成另一个的替代。

Preview/Export 门禁由共享 `movix.preflight` 在 Program 消费者 evidence 上执行
（`ProgramAssetEvidence.validation` 与消费者声明的 `ProvisionalMediaPolicy`）。预览的受限路线用
`REQUIRE_FULL_SCAN` 表示，Export/Delivery/Burn-in 用 `CONSUMED_RANGE_PTS`（§9.7a），精确转场 handle
仍用 `REQUIRE_FULL_SCAN`；`ON_DEMAND_PTS` 只允许 `ConsumerKind.PREVIEW` 声明，`CONSUMED_RANGE_PTS`
只允许 `ConsumerKind.EXPORT` 声明，装配与求值两侧都校验这一配对。精确转场 handle 另由 app 的
`_inspect_transition_media` 在请求任何 handle 取帧前以同一状态拒绝。Timeline 的 provisional 媒体卡片
显示 `unverified`，不把 quick 事实写成 `match`。

**证据等级与请求等级是两件事（2026-11-19 交付）**：`ready` 只表示持久记录的 cadence 已证明，
不等于每次准入都要重读整文件的 cadence。交互消费者（Media Panel 卡片、Source 放置、Timeline 卡片、
`ON_DEMAND_PTS` Preview）一律用 quick index 复核 `FULL_SCAN_READY` 素材，cadence 证据来自
持久 `MediaValidationRecord`，实际消费的帧由各自运行时按真实 PTS 证明（§10.8）；只有后台完整校验、
显式 Recheck 与精确转场 handle admission 会为已验证素材请求 `FULL_SCAN`。

### 9.7a 导出证据规则（2026-11-07 交付）

导出不为准入扫描整段素材。唯一的导出证据规则是：**准入只证明与本次导出需求相关的当前事实，
实际消费的区间在渲染时按真实 PTS 证明，完整成功后才原子发布。**它由同一份
`movix.preflight` 证据与唯一 PyAV backend 执行，不是第二路线或降级兼容路径。

准入（§9.7 的 `CONSUMED_RANGE_PTS`）：

- 每份被引用 Asset 仍需 fresh `MediaObservation`（quick index）：文件可访问、revision、stream table
  与精确 binding、首 presentation time、声明 duration、coded raster、PAR、display transform、
  颜色事实、采样率/声道。cadence 不是导出需求：quick index 的 `frame_rate_mode=unknown` /
  `frame_rate=None` 保持原样，既不伪造 `FULL_SCAN_READY`，也不把 header 声明当作已证明 cadence。
- `FULL_SCAN_READY` 的 Asset 也用 quick index 复核，不再为准入重扫整段；`compare_media_revision_signatures`
  只在**观察侧**没有 cadence 证据时跳过 cadence 字段比较，其余物理事实仍逐值比较。
- `FULL_SCAN_PENDING` 不阻塞导出。
- `FULL_SCAN_FAILED` 按持久 `failure` token 分流，不一律放行也不一律阻塞：

| 失败 token | 对 `CONSUMED_RANGE_PTS` 的含义 | 导出 |
| --- | --- | --- |
| `location_unsupported`、`media_file_missing`、`media_access_denied`、`media_not_file`、`media_open_failed`、`media_probe_failed`、`media_dependency_missing` | 源本身不可读，bounded 消费同样不可能 | 阻塞 `media_validation_failed` |
| `binding_mismatch` | 保存的 binding 在文件中找不到，导出同样只能按该 binding 取帧 | 阻塞 `media_validation_failed` |
| `observation_changed` | 完整扫描与文件变化竞争，没有持久的文件结论 | 放行；导出仍要求自己的 fresh observation 与 revision 一致 |
| `cadence_evidence_incomplete` | 只表示拿不到全片 cadence 证据 | 放行 |
| `validation_incompatible_with_edits` | 只表示全片 cadence 与既有 Clip 边界无法共存 | 放行；导出按既有 Clip 边界与真实 PTS 取帧 |
| 无 token（历史/未知） | 无法分类 | 保守阻塞 |

放行不等于“媒体完整有效”：持久 `FULL_SCAN_FAILED` 记录、Media Panel 的失败投影与后台/显式 Retry
全部保留，导出成功也不改写 Asset、Stream、baseline、Clip、history、dirty 或 revision。

执行期（唯一 backend）：每个输出帧解析到精确 source time（`Clip` conform/`time_map`/`source_range`
结果）再加该源的首 presentation time，按真实 PTS 选择拥有该时刻的帧（zero-order hold），因此合法
VFR 间隔不会被误判为缺帧。cadence 未证明的源不做 source frame index 贴合，`source_frame` 保持
`None`；已证明 cadence 的源保持原有 nearest-frame 贴合。区间内的解码失败、缺失 PTS/time base、
非单调 PTS、帧几何/像素格式/颜色信号的区间内变化、文件缺失或 revision 变化、以及需求超出可证明
源结尾，都是 typed 失败且不发布残缺成品；不存在的帧不会被“重复最后一帧”掩盖。可证明结尾与
“未知帧时长”（缺失、PyAV 默认 0 与其他非正值都不算零长度区间证据）的精确定义见
[Export Backend §6.1](../export/EXPORT_BACKEND_V0_1.md)。

预览（§10.3 `ON_DEMAND_PTS`）与精确转场 handle admission（`REQUIRE_FULL_SCAN`）的语义不变。
后台完整校验仍按 §9.3 在导入后自动进行；本规则只取消它对导出准入的前置性质。

### 9.8 公共 API 增量

```text
movix.core     MediaValidationRecord, MediaValidationState, MediaValidationFailure
movix.media    import_media_validation, probe_declared_frame_rate,
               finalize_asset_media, FinalizedAssetMedia,
               quick_evidence_is_consistent, media_validation_failure_for,
               binding_mismatch_failure
movix.app      build_media_validation_work, build_media_validation_requests,
               media_validation_work, media_validation_request,
               evaluate_media_validation_delivery, apply_media_validation_update,
               MediaValidationWork, MediaValidationUpdate,
               MediaValidationDecision, MediaValidationDecisionCode
movix.editing  SetAssetMediaValidationEdit
```

### 9.9 验证与未覆盖

自动证据：`tests/core/test_media_validation.py`、`tests/editing/test_asset_media_validation_edit.py`、
`tests/app/test_media_validation.py`（真实 PyAV quick probe / full observation / stale / 失败 / 文档
往返）、`tests/preflight/test_media_validation_gate.py`、
`tests/ui/test_qt_media_validation_semantic.py`（真实 Workspace：可编辑、阻塞、后台完成后解锁、
失败保留编辑，provisional filmstrip 正常取样，以及“完整事实与已有 Clip 不兼容”时的 typed 失败在
Preview 与 Media Panel 均可见）、`tests/editing/test_asset_media_validation_edit.py`
（候选择优与拒绝零副作用）、`tests/app/test_transition_media_inspection.py`
（精确转场 handle 的 provisional/failed 拒绝）。

未覆盖：observation 结果跨编辑复用已在 §10.1 交付（有界 retained cache），其测时见 §10.4；
代理媒体、磁盘级 filmstrip cache、FilmCraft 同机比较、正式 4K Windows GUI 计时、物理窗口/DPI
与严格性能证据仍 `DEFERRED`。

## 10. 性能对齐与 retained observation cache（2026-11-04 交付）

本节把[优化计划](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md) §11 的快速路线收敛为可实施
语义：同一批次完成 Contract 收敛、实现与同机基线。Owner 仍是本文（消费门禁与证据等级）与
[Expected Media Baseline §8.1](EXPECTED_MEDIA_BASELINE_V0_1.md#81-异步-observation-owner-与-full_scan-evidence)（observation
owner）；filmstrip 调度归 [Timeline Filmstrip §6](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md#6-调度去重取消与迟到丢弃)。

### 10.1 retained observation cache

`MediaObservationOwner` 持有一个有界（默认 64 项，`max_retained_observations` 可配置，0 关闭）的
内存 LRU，键是**物理 work key**（`target`、`resolved_location_key`、
`cadence_probe_mode`），值是 backend-free 的不可变 `AssetObservedMedia`：

- 只缓存成功 observation；失败、不可用、未解析结果从不进入缓存。
- 命中前在 owner 的 worker 线程重新 stat 目标文件并按现有 revision 模型
  （`size_bytes`/`modified_time_ns`/`file_identity`）比对捕获时的 baseline；不一致即丢弃该项并
  重新做物理 observation。缓存承诺的 freshness **不高于**当前 revision 模型：stat 相同不等于
  内容绝对相同，这一点与既有消费门禁一致，不构成新的完整性声明。
- 缓存交付仍是**异步**的：命中会变成一个受限后台「校验 + 交付」work，经与真实扫描完全相同的
  接受流程、投递路径与逐订阅 identity/evidence 产出，绝不在调用线程同步返回，也绝不把某个
  consumer 的 Asset identity 或 evidence 泄漏给另一个 consumer。
- 缓存复用不改变 Project、history、dirty、revision、selection 或任何持久字段；owner `close`
  清空缓存。可观察计数：`retained_observation_count`、`retained_observation_hits`、
  `retained_observation_misses`、`retained_observation_bypasses`、`physical_scan_count`。
- 显式强制请求（`MediaObservationRequest.force_refresh`）**不读缓存、也不并入**任何此前启动的
  同 key 扫描：每次独立发起的强制重查拥有**各自的**物理 work slot（含唯一 token），因此连续两次
  Recheck 会产生两次物理扫描与两个 evidence set，第二次既不会加入第一次仍在运行的强制扫描，也不会
  加入普通扫描。同一次订阅批次内针对同一 target 的多个强制请求共享该次扫描；取消/迟到交付按各自
  slot 独立处理，互不误伤。普通请求仍按 work key 去重并保留 retained cache 复用。
- 内存 LRU 之外还有一个可选的**跨进程 persisted tier**（同 owner、同 freshness 证明），见 §10.7。
- 强制语义是消费者声明的一部分，随 request 进入 plan/acceptance 身份：Media Panel 的显式 Recheck
  其后续 refresh 仍按强制重建同一 plan（不会在用户等待期间退化为缓存复用）；已存在 Asset 的
  Relink/Replace/Stream Reselect（media facts 变化）同样按强制重新观察，而**新导入**的 Asset
  不是强制请求——同一未变文件的重复导入仍可复用 retained 结果，这是本批的性能目标之一。
- Media Panel 对未完成完整校验的 Asset 使用 `NONE` 快速 observation，立即异步生成卡片首帧，
  不等待后台 `FULL_SCAN`。Media Panel 卡片、Source Monitor 与普通放置（拖放、Append/Insert/Overwrite）
  同属交互准入：两者都对同一尺寸的容器索引请求 `MediaObservationRequest(cadence_probe_mode=NONE)`，
  不等 READY 素材的整文件扫描（cadence 证据来自持久记录，§10.8）；快速事实仅准入 unverified 素材，
  不声明自证 cadence。显式 Recheck 仍强制 `FULL_SCAN`。后台完整校验由既有
  validation owner 订阅，READY 后卡片重规划直接复用 retained 完整 observation。

### 10.2 显式重试（Media Panel Recheck）

`movix.app.media_validation_retry_work` 是唯一能重新验证 `FULL_SCAN_FAILED` 的入口：请求为
`FULL_SCAN` + `force_refresh`，目标 Asset 只需不是 `FULL_SCAN_READY`。自动的
`build_media_validation_work` 仍只为 `FULL_SCAN_PENDING` 启动工作，因此永久损坏的文件不会因每个
Project revision 反复整片解码。重试期间持久状态不伪造成 `PENDING`；只有成功 finalize 才写入
`FULL_SCAN_READY`，再次失败保持 `FULL_SCAN_FAILED` 与 typed `failure`。

### 10.3 Preview 门禁决策（`ProvisionalMediaPolicy`）

同机基线（§10.4）显示 `FULL_SCAN` 对 4K 素材约 50 s，而 Quick Index 约 0.31 s。若继续要求
Preview 等待完整校验，「可播放时间」就是整个编辑体验的主要差距，因此本批按数据放宽 Preview 门禁：

- 共享 preflight 的 `ProgramConsumerPreflightRequest` 增加闭合策略 `ProvisionalMediaPolicy`：
  `REQUIRE_FULL_SCAN`（默认）、`ON_DEMAND_PTS` 与后续 §9.7a 交付的 `CONSUMED_RANGE_PTS`。
- 只有 `ConsumerKind.PREVIEW` 可以声明 `ON_DEMAND_PTS`，只有 `ConsumerKind.EXPORT` 可以声明
  `CONSUMED_RANGE_PTS`（装配期与求值期校验，其他 consumer 声明即拒绝）。
  在该策略下 `FULL_SCAN_PENDING` 不再阻塞 Preview，`FULL_SCAN_FAILED` 仍然阻塞 Preview。
- `ON_DEMAND_PTS` 的含义不是降低事实标准，而是**改用运行时验证**：Preview 只用已确认 binding
  打开唯一生产解码会话，逐帧按真实 presentation time 求值（`movix.media.preview_video` 返回被选帧
  的实际 `presentation_time`），从不把 header 声明当作 cadence；解码失败、binding 不符或文件
  revision 变化都是既有 typed 失败，不会静默播出。
- Preview 的 observation 批次对任何证据等级的素材都只用 quick index（`CadenceProbeMode.NONE`）：
  `ON_DEMAND_PTS` 按真实 PTS 逐帧证明实际消费的画面，`FULL_SCAN_READY` 素材的 cadence 证据来自
  持久 `MediaValidationRecord`，不为“已 READY 却只有 quick 证据”重扫整段（§10.8）；源事实比较只在
  观察侧没有 cadence 证据时跳过 cadence 字段，其余物理事实仍逐值比较，真实冲突照旧阻塞。
  Export 同理：它一律用 quick 证据并在渲染期按真实 PTS 证明消费区间（§9.7a），两种消费者各自声明，
  不是同一份证据。
- 该策略只解除「完整校验」这一档：输入颜色确认、LUT 解析、capability、binding 与时间事实等既有门禁
  仍由各自 owner 独立判定，provisional 素材在这些条件不满足时照旧以它们自己的 typed reason 阻塞
  Preview。真实 Workspace 证据见 §10.6 的 provisional 预览用例（先经正式 Color 控件确认输入颜色，
  再在 `FULL_SCAN` 被人为阻塞时得到真实画面）。
- 完整校验完成后的 Project revision 会让 Preview 重新接受同一套证据（既有 refresh 路径）；
  因此在 PENDING 窗口播放的界面必须显式标注：Preview 舞台状态位显示 `Verifying media`，该提示
  来自已接受的 delivery 与 Project 中这些 Asset 的持久记录（任一被接受 Asset 的 `validation` 不是
  `FULL_SCAN_READY` 即 provisional），全 READY 后自动清除，只影响显示，不写 Project/history/revision。
- Export、Delivery、Burn-in 声明 `CONSUMED_RANGE_PTS` 并按 §9.7a 只证明实际消费区间；
  Transitions 精确 handle admission 与其余消费者继续使用 `REQUIRE_FULL_SCAN`。三种策略共用同一份
  preflight 实现，差别只是消费者声明与其自己的运行时证据。

### 10.4 同机基线与证据边界

工具 `tools/perf/media_interaction_baseline/measure_media_interaction.py`（非 pytest、无阈值、
不被 `src/` 引用）。素材 `C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`（1.02 GB，4K H.264，
30 fps，240.9 s），Windows / Python 3.13.14 / PyAV 17.1.0，cold 进程。实测：Quick Index 310 ms 中位
（5 次，最慢 387 ms）；卡片首帧 184 ms cold；`FULL_SCAN` 50.1 s；retained hit 10.5 ms（3 次，0 次
重扫）；filmstrip P0 161 ms cold / 5.7 ms 暖；10 个可见样本 1.33 s cold / 6.2 ms 暖、1 次 decoder
打开；滚动 12 s 后新视口 2.51 s 完成并取消 4 个过期订阅。这些是 Movix 单机测得的交互数据。

**未覆盖**：FilmCraft 未运行（需先构建 `E:\projects\filmcraft` 的 egui 桌面程序并在同一机器人工
驱动），因此本轮不宣称达到 FilmCraft，也不使用估计值；正式物理窗口/DPI、严格性能门与磁盘级
filmstrip 缓存仍为独立范围。

### 10.5 公共 API 增量

```text
movix.media  MediaObservationRequest.force_refresh,
             MediaObservationOwner(max_retained_observations, disk_cache_directory,
                                   retained_observation_*, persisted_observation_hits,
                                   persisted_observation_writes, physical_scan_count),
             default_media_observation_cache_root,
             TimelineFilmstripSamplePriority, TimelineFilmstripSampleRequest.priority,
             TimelineFilmstripOwner(decoder_open_count, cancelled_subscription_count)
movix.preflight  ProvisionalMediaPolicy, ProgramConsumerPreflightRequest.provisional_media_policy,
                 build_program_consumer_preflight_request(provisional_media_policy)
movix.app    media_validation_retry_work
```

### 10.6 验证

自动证据：`tests/media/test_observation_owner.py`（retained 命中/失效/强制绕过/上限/关闭清理）、
`tests/media/test_timeline_filmstrip.py`（P0 先于排队可见样本、暖 decoder 与打开计数）、
`tests/preflight/test_media_validation_gate.py`（Preview `ON_DEMAND_PTS` 放行 PENDING、Export 仍阻塞、
FAILED 对 Preview 仍阻塞）、`tests/app/test_media_validation.py`（重试 work 强制刷新、FAILED 不被
自动重扫、READY 不重试）、`tests/ui/test_qt_preview.py`（provisional 提示替换状态位）、
`tests/ui/test_qt_media_validation_semantic.py`（真实 Workspace：provisional 素材可编辑、在
`FULL_SCAN` 被人为阻塞时 Preview 仍给出真实画面并显示 `Verifying media`、后台完成后提示自动清除、
失败保留编辑）、`tests/ui/test_qt_media_panel_timeline_edit_semantic.py`（显式 Recheck 在移动/Undo
后仍是同一强制检查、真实文件变化后重新观察）、`tests/ui/test_qt_timeline_resource_runtime.py`
（播放头 cell 选为 P0）。性能数据由 §10.4 工具产生，属诊断证据而非自动门禁。

### 10.7 跨进程 persisted observation cache（2026-11-13 交付）

问题：§10.1 的内存 LRU 只帮助同一进程内的再次观察。用户“关闭再打开工程”（新进程）时缓存为空，
于是 `FULL_SCAN_READY` 素材仍按 §10.3 的 Preview 证据要求重跑一次整文件 cadence 校验：1 GB / 7227
帧真实素材上约 25 s，期间 Media Panel 卡片、Timeline filmstrip 与 Preview 首帧一起等待。实测见
[优化计划 §20](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#20-重开与导出真实工程对照2026-11-13-交付)。

实施：`MediaObservationOwner(disk_cache_directory=...)` 在内存 LRU 之下增加一个由
`movix.media._observation_disk_cache` 拥有的有界磁盘层。它只保存**与内存层完全相同的 backend-free
`AssetObservedMedia`**，不保存任何新的证据等级：

| 方面 | 规则 |
| --- | --- |
| 键 | 物理 `MediaObservationWorkKey`（target、`resolved_location_key`、`cadence_probe_mode`）的 SHA-256；Asset identity 不属于键，命中后仍经既有 `_retarget_observation` 逐订阅重定向 |
| freshness | 命中前在 worker 线程重新 stat，并按既有 revision 模型（`file_identity`/`size_bytes`/`modified_time_ns`）比对；任一不同即视为 miss、删除该记录并重跑物理扫描 |
| 不增强的承诺 | 持久记录**不是**当前物理文件的证明，也不把持久 `FULL_SCAN_READY` 当作文件可信证据；只缓存成功 observation，失败/不可用/未解析结果从不写入 |
| 失效 | 文件任一 revision 事实变化、记录格式/键/摘要不符、截断或超 1 MiB、目录不可写、`force_refresh`（Recheck、Relink/Replace/Reselect）均回落到真实扫描 |
| 边界 | 默认 512 项 / 16 MiB，按最旧记录淘汰；临时文件 + `os.replace` 原子发布；整个目录是可删除派生资源（删除只意味着重新扫描一次） |
| 交付 | 命中仍走与真实扫描完全相同的异步接受流程、revision 计数与逐订阅 evidence id，不在调用线程同步返回 |
| 开关 | 未注入目录时完全关闭（测试/工具默认关闭）；正式入口 `movix.ui.qt.application` 注入 `default_media_observation_cache_root()`（Windows 为 `%LOCALAPPDATA%/Movix/observations`，可用 `MOVIX_MEDIA_OBSERVATION_CACHE_DIR` 覆盖以清理或隔离） |
| 可观察 | `persisted_observation_hits`、`persisted_observation_writes`、`physical_scan_count` |

未关闭的代价：**变更后的第一次**打开（新安装、素材被改、缓存被清）仍需一次整文件 cadence 校验，
约 25 s。该代价已由 §10.8 消除：交互消费者不再为已验证素材请求整文件 cadence，只做 quick index
复核。本文保留本节作为缓存层的语义与证据；缓存命中仍只在同一 `MediaObservationWorkKey` 上生效。

自动证据：`tests/media/test_observation_disk_cache.py`（往返、Asset 重定向、cadence 分键、五种损坏
记录即 miss 并删除、截断、目录缺失、项/字节上限淘汰、`discard`/`clear`、默认根目录覆盖）、
`tests/media/test_observation_owner.py`（新 owner 复用持久记录且零物理扫描、文件变化后重扫、
`force_refresh` 绕过、关闭时逐次扫描）。

### 10.8 交互准入不为已验证素材重扫（2026-11-19 交付）

用户结果：AI 粗剪应用后（同样适用于手动落轨与重开工程），Timeline 卡片不再长时间停在
`V pending`，Program Monitor 不再显示零时长 / “时间线已结束”，且可立即播放。真实工程
`C:\Users\xin\Videos\测试.movix`（3 段各 20 s、Program 60 s；素材 21.92 GB / 10.51 GB /
25.46 GB，中间 10.51 GB 素材为 `FULL_SCAN_READY`）上，交互观察只做 quick index；该工程三个
素材各一次快查，没有整文件扫描。

根因：§10.3 旧规则要求 Preview “对 `FULL_SCAN_READY` 素材仍要 `FULL_SCAN` 证据”，装配期还显式
拒绝“已 READY 却只有 quick 证据”的请求；Timeline 卡片与 Source/Media Panel 准入同样按证据等级
请求 `FULL_SCAN`。于是每次刷新、应用或重开都会为一个已验证素材重读整文件：真实素材只有两份快查
能完成，整批要等那一次全片解码，卡片停在 `pending`、Preview 没有可接受的 Program，时长为零。

实施（同一规则，四个交互消费者 + 共享 preflight）：

| 位置 | 规则 |
| --- | --- |
| `movix.app.media_observation_planning` | Timeline 卡片计划固定请求 `CadenceProbeMode.NONE`；`ready_cadence_mode` 参数保留给精确转场 handle admission，它仍对已验证素材请求 `FULL_SCAN` |
| `movix.preflight` 装配 | `ON_DEMAND_PTS` + `PREVIEW` 接受 quick index，不再按 `MediaValidationState` 拒绝已验证素材的 quick 交付；`REQUIRE_FULL_SCAN` 与 `CONSUMED_RANGE_PTS` 的既有配对与拒绝不变 |
| `movix.preflight` 求值 | quick index 缺少 cadence 时，只有声明按需采样的消费者（`ON_DEMAND_PTS` Preview、`CONSUMED_RANGE_PTS` Export）跳过该字段比较；其他消费者仍以 `source_declaration_fact_missing` / `source_declaration_mismatch` 阻塞 |
| `_WorkspacePreviewRuntime` | 观察批次对两种证据等级都请求 quick index；舞台 `Verifying media` 提示改由**被接受 Asset 的持久 `validation`** 派生（任一不是 `FULL_SCAN_READY` 即 provisional），不再按请求 cadence 推断 |
| `_WorkspaceTimelineResourceRuntime` | 卡片状态投影对已验证素材可由 quick index 得到 `match`（`Media verified`），provisional 仍为 `unverified`（`Media verifying`）；`pending` 只在交付前出现 |
| `_WorkspaceSourceRuntime` / Media Panel 卡片 | 放置准入与卡片观察固定 quick index；Media Panel 的 `force_refresh`（Recheck）仍是唯一强制 `FULL_SCAN` 的交互入口 |

保持不变的语义：后台完整校验仍是唯一自动 `FULL_SCAN` 的 owner（仍只为未验证素材启动，失败不自动
重扫）；持久 baseline/comparison（cadence 之外逐值比较）、绑定不符、文件替换/缺失、迟到结果 stale、
`FULL_SCAN_FAILED` 分流与精确转场 handle 的 `FULL_SCAN` 证据全部不变；Export/Delivery/Burn-in 仍按
§9.7a 只证明实际消费区间。差别只是“已验证素材的交互准入”不再重读整文件。

自动证据：`tests/app/test_timeline_media_observation_planning.py`（两种证据等级都只请求 `NONE`，
quick index 投影 `match`/`unverified`）、`tests/app/test_preview_program_preflight_adapter.py`
（已验证素材 + quick index → Ready，真实源事实冲突仍 `media_changed`）、
`tests/preflight/test_media_validation_gate.py`（`ON_DEMAND_PTS` 放行 quick index，`REQUIRE_FULL_SCAN`
仍以源事实缺失阻塞）、`tests/ui/test_qt_timeline_resource_runtime.py`（已验证素材 + quick 交付投影
`match`，且端口从不收到 `FULL_SCAN`）、`tests/ui/test_qt_verified_media_interactive_semantic.py`
（真实 Workspace + 脚本化 provider：混合证据等级的 AI 粗剪在 `FULL_SCAN` 未完成时即有真实节目时长、
首帧、跨剪点帧与可见缩略图像素，且 Undo/Redo 与保存后重开一致；全 READY 工程不显示
`Verifying media`）。真实工程只读复核（offscreen 正式 Workspace）：60 s 节目时长、三张卡片缩略图
ready+visible、22 s/45 s 真实画面与跨首个剪点播放，观察端口只收到 `none`，工程字节不变。

未覆盖：物理窗口/DPI/present/RHI 与严格性能仍 `DEFERRED`（§10.4 与优化计划 §20 的测量仍是那一
代码态的历史证据）；Media Panel 的显式 Recheck 与后台完整校验仍会为一个未验证素材解码整文件，
那是它们的语义，不是交互准入。

## 11. Preview 交互期间的 FULL_SCAN 让位（2026-11-08 交付）

后台完整校验不再是「导入后必然持续跑满」：用户正在 scrub、拖动播放头或播放时，物理解码让位给
Preview，但证据等级、观察 owner 与事务边界完全不变。

### 11.1 唯一暂停闸门

`movix.media._decode_budget` 的 `BackgroundDecodePause`（`background_decode_pause(reason)`）是进程级、
可嵌套、可释放的暂停。它与 `InteractiveDecodeLease` 不同：租约只把后台解码压后一个有界窗口，暂停
在交互期间完全不让后台推进下一次物理解码。

| 消费者 | 交互/暂停期间的行为 | 依据 |
| --- | --- | --- |
| `FULL_SCAN`（后台完整校验） | 停在该帧的闸门处，不再解码；释放后从原 decoder 位置继续，证据等级/事务不变 | `_probe_video` 每帧检查暂停状态 |
| Timeline 预取（P2） | 让位，暂停期间不开始新的解码 | `timeline_filmstrip` 的 prefetch 路径 |
| Media Panel 代表缩略图 | 让位 | `representative_thumbnail` |
| Timeline 可见格子（P0/P1） | 不受暂停影响，照常解码交付 | 用户正在看的内容 |
| Program Preview | 不受暂停影响；它自己持有暂停 | `_WorkspacePreviewRuntime` |
| 精确转场 handle admission | 仍要求完整证据，不被普通 Preview 跳过 | §9.7 / AV Preview §27 |

### 11.2 不变量

- 暂停不关闭、不取消、不回绕 decoder，也不取消观察任务；释放后同一观察继续。
- 闸门等待永远同时检查调用方的 `cancel_event`：取消中的 worker 不会永久阻塞，也不会替其他 owner
  释放暂停。
- 多标签同时交互为引用计数：最后一个释放才恢复后台工作；关闭标签必然释放该标签持有的暂停。
- 暂停是运行时状态：不进入 Project、history、dirty、revision、Recovery 或 Project JSON。
- Media Panel 显式 `Recheck` 仍是 `FULL_SCAN_FAILED` 的唯一重验入口；暂停不改变它的语义。
- `FULL_SCAN` 仍保留给声明完整证据的消费者（精确转场等），普通 Preview 不再等待它。

### 11.2.1 代理预判用的 header-only 事实（2026-11-08 交付）

快速观察（`CadenceProbeMode.NONE`）现在同时记录每个视频流的 header-only 解码复杂度事实，仍不要求全片
扫描、不打开 decoder 循环、不进入 Core baseline 或 Project JSON：

- `ProbedVideoStream.codec` / `bit_depth` / `chroma_subsampling`：来自容器 codec parameters
  （例如 `h264` / 8 / `4:2:0`）；backend 无法命名时保持 `None`。
- `ProbedVideoStream.declared_frame_rate`：容器声明的帧率，**只是 hint**：快速观察不证明 cadence，
  因此它不写进 `frame_rate`、不声称 constant cadence；`frame_rate_proven` 仍为 false。
- `ObservedVideoStreamDecodeFacts` 把这些值随 observation 一起交给运行时消费者（代理预判与既有解码能力
  判断），因此 Media Panel/Preview 可以解释“为什么这个素材建议代理”，而无需第二次探测。
- 未知值保持未知：预判把它记为 unknown 风险，绝不当作“必然轻量”。

### 11.3 代理事实、`verification_paused` 与消费者规则（2026-11-08 交付）

代理是 `movix.media.ProxyMediaOwner` 拥有的运行时派生媒体，不是工程事实：路径、状态、spec 与
generator version 都不进入 Project/history/dirty/revision/Recovery/Export。它的可用性由**代理文件自身
再次 probe 并证明与原始媒体等价**决定：

- metadata 必须包含原始 identity/revision、generator version、spec、presentation 起点与映射位移、
  duration、cadence mode、declared frame rate、frame count、display transform、PAR、
  primaries/transfer/matrix/range、coded raster、proxy raster、文件大小、metadata checksum 与
  payload checksum；缺项即 `stale`，绝不当成可用代理。
- 允许不同：coded raster、bitrate、codec、GOP 结构、尾部一个编辑帧以内的 frame count。
- 必须一致或可证明映射：presentation 起点（允许 rebase 到资产原点并记录位移）、duration、
  PTS 单调性（完整 cadence 扫描证明）、time base、display transform、PAR、颜色解释、可消费时间范围。
- revision identity 只由物理文件事实派生（file identity、size、mtime、每流 time_base/首 PTS/
  presentation offset/display transform/coded raster/PAR/sample rate/channels）。cadence 与实测 duration
  属于**证据等级**，provisional → verified 不得表现为新 revision，否则每次完成 `FULL_SCAN` 都会让代理
  （和在途 Preview 帧）失效。

消费者规则：

| 消费者 | 规则 |
| --- | --- |
| Program Preview | 经唯一 `movix.app.RuntimeDecodeSourceResolver` 选择 ORIGINAL/PROXY；不可用/过期/事实不匹配即回退原始，不等待、不阻塞 |
| Timeline filmstrip | 目前仍只读原始媒体（代理 provenance 接入未完成，见 [Filmstrip §13.4](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)） |
| Media Panel | 只投影 typed 状态（排队/生成中/READY/失败）与 `verification_paused`，不写 Project |
| Export / Delivery / Burn-in | 永不读取代理，永远使用原始媒体与其既有 PTS/颜色/质量契约 |

`verification_paused` 是 Media Panel 与 Program Monitor 对「`FULL_SCAN_PENDING` 且
`BackgroundDecodePause` 生效」的同一只读组合（持久 record、后台暂停、Preview 可用性与代理状态）：
行状态显示 `Preview available · background verification paused`（zh_CN：预览可用 · 后台校验已暂停），
tooltip 说明停止播放或拖动后将继续完整校验。它不改证据等级、不取消观察、不写 Project；暂停释放后下一次
行投影即恢复 `Verifying media`。Program Monitor 的 provisional 舞台徽标用同一组合显示该非阻塞提示，暂停
释放后经一个有界 idle 窗口（250 ms，一次 deferred 投影，不是轮询或新调度器）恢复 `Verifying media`；
它只更新徽标文案，不清除当前已接受画面，也不重新提交 decode demand。代理状态同样只是运行时投影
（`Generating proxy media` / `Proxy media queued` / `Proxy media ready` /
`Proxy generation failed, using original media`），真实媒体失败等门禁优先于代理状态显示。
scheduler 的 `READY` 只表示代理文件已验证并可用，**不**表示 resolver 已为该帧选择 `PROXY`：resolver
仍按需逐次裁决并可能回退原始媒体，因此 Media Panel 的 READY 文案与 tooltip 不宣称当前 Preview 或
Timeline 正在使用代理；由 resolver 选出代理的层仍可在 Preview/Timeline 内部诊断中看到实际解码源。

### 11.4 证据

`tests/media/test_background_decode_pause.py`、`tests/media/test_timeline_filmstrip.py`
（可见格不被暂停 / 预取让位 / 卡住租约下仍交付）、
`tests/ui/test_qt_preview_background_pause_semantic.py`（播放与 scrub 持有暂停、Media Panel 与舞台文案、
失败不被暂停覆盖、双标签引用计数、关标签必然释放、Project/history/dirty/revision 不变）、
`tests/ui/test_qt_media_panel_proxy_status.py`（状态组合与四种代理文案），同机 4K 暂停实测见
[优化计划 §18.7](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#187-同机-4k-实测12-s-4k30-长-gop-合成素材windows)。
