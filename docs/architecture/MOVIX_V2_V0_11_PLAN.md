# Movix v2 v0.11 最小硬切 MP4 导出与第一代桌面端到端闭环计划

## 文档状态

- 状态：设计已于2026-07-16经战略总对话确认；v0.11.1、v0.11.2与v0.11.3均已完成。用户已于同日确认`STANDARD_H264_SDR_V2`颜色bugfix及Windows交互桌面人工验收全部通过，因此v0.11全阶段最终完成。
- 设计日期：2026-07-16。
- 特殊阶段状态：v0.10.1–v0.10.4 已完成；用户已于 2026-07-16 确认真实窗口、扬声器同步和操作手感人工验收通过，v0.10 最终关闭。
- 实施门槛：v0.11.1已完成；ADR-0002已接受；v0.11.2已完成；v0.11.3及V2颜色政策bugfix已完成自动、真实导出和Windows交互人工验收。v0.12总设计已于2026-07-17确认，实施仍未授权。
- 依赖状态：本设计不新增或修改依赖；继续评估现有 `av>=16,<18` 与 bundled FFmpeg。任何依赖范围、encoder provider 或非调优契约变化必须重新战略确认。
- 真实来源：本计划记录战略确认后的 v0.11 目标架构与阶段契约；当前 Core/Project/media 行为仍分别以现有契约、代码与测试为准。实施后形成的公开行为必须另写长期契约并由测试固定。H.264 encoder provider、编码策略与分发边界以已接受的 ADR-0002 为准。

> 2026-07-17阶段重划：本历史计划原先把正式build、installer、SBOM与法律/发布审批分配给v0.12。用户已明确v0.12不发布产品；相关正式分发义务保持不变，但延后到未来独立发布阶段。本文其他“v0.12正式发布”表述只解释当时责任分配，不覆盖当前v0.12计划。

## 1. 目标、非目标与用户闭环

### 1.1 目标

v0.11 建立从合法 Core `Project`/`Timeline` 到本地可播放 MP4 的最小离线导出闭环：

1. 输出当前 top-visible video program，以及该可见视频的 linked original audio。
2. 支持 source trim、相邻 Clip、hard cut、gap、video-only、linked A/V 与 EOS。
3. 把 Timeline 精确时间映射到单一 CFR 视频 grid 和 48 kHz 音频 grid。
4. 严格消费物理 stream binding、presentation offset、display transform 与 v0.10 audio phase 契约。
5. 使用成熟的 PyAV/FFmpeg decode、scale、resample、encode 和 mux 能力，不自行实现 codec、muxer、resampler 或 scaler。
6. 提供平台无关、不可变的 export plan、状态、进度、取消与错误语义。
7. 只在完整文件关闭、校验与原子发布成功后报告完成；失败或取消不修改 Project，也不破坏已有成功输出。
8. 在第一代 Qt Viewer 中提供最小路径选择、开始/取消、进度与错误展示，形成创建/打开工程到 MP4 输出的桌面闭环。

### 1.2 非目标

v0.11 不做：

- 转场、字幕烧录、TextClip 渲染、特效、调色、LUT 或专业色彩管理；
- 多路混音、音量、pan、ducking、波形、J/L cut 或 loudness normalization；
- crop 模式、自由/方形画布、自动猜测横竖方向、关键帧、画中画或合成参数 UI；
- 硬件编码、两遍编码、多分辨率预设、编码队列或后台服务；
- VFR 输出、image sequence、MOV/WebM、专业中间格式或行业工程互操作；
- 导出结果、job、进度、临时文件或 codec 配置写回 Project JSON/history；
- 移动端 exporter、云渲染、上传、分享或发布打包；
- v0.12 的完整设备/磁盘恢复 UX。

若 top-visible layer 是当前不能渲染的 `TextClip` 或未来效果对象，第一代 exporter 明确失败，不静默忽略或生成与 Timeline 不一致的画面。

### 1.3 用户可验证闭环

```text
打开合法 bound 工程
        ↓
选择“导出 MP4”和目标路径
        ↓
预检 Project、媒体、binding、encoder/muxer 与目标目录
        ↓
后台生成 CFR 视频 + 可选 AAC 音频
        ↓
关闭并校验临时 MP4
        ↓
原子发布目标文件
        ↓
外部播放器可播放，画面、声音、hard cut、gap 与 Timeline 一致
```

## 2. 必须复用的现有契约

### 2.1 Core 与节目选择

- `Project` 是唯一工程真相；exporter 只读。
- `resolve_video_at()` 固定 bottom-to-top layer 顺序，`ResolvedVideoContent.visible` 是 top-visible layer。
- `MediaClip.source_range`、`timeline_range`、`ConformPolicy`、`VideoDisplayTransform` 与 `AVClipLink` 不由 exporter 重新解释。
- 第一代音频节目继续采用 v0.10 的政策：当前可见视频的 linked original audio。未 linked、video-only 或 gap 输出规范 silence；linked audio 的 binding/媒体失败不能静音降级。
- Core Stream ID 永远不能当作 container stream index；只能按 `ContainerStreamBinding.container_stream_index`、kind 与可选 format ID 严格选流。

### 2.2 精确时间与音频 phase

- 全部工程时间使用 `Time`、`TimeRange`、`FrameRate` 和 `Fraction`；不得用 float 决定 ownership、PTS 或边界。
- 区间一律半开 `[start, end)`。
- 音频继续使用 `Q_R(t) = ceil(t * R)` 与绝对 Timeline output grid。
- 对输出 sample `k`，`source_time(k)` 与 v0.10 契约一致；不能按每个 Clip duration 独立 round。
- resampler 输入 PTS 必须满足：

```text
timeline_time = T0 + ((p - physical_first_presentation_time) - S0)
```

或提供逐 sample 可证明等价的重基方法。不能只选择 source sample ownership 后裁成目标长度。

### 2.3 不允许复用的瞬时对象

preview decoder、QAudioSink、device clock、PCM queue、QImage、worker task 与 `AVPreviewState` 都不是离线导出真相。v0.11 可以复用纯时间函数、binding selector、错误映射模式和 fixture 生成方式，但不能把实时 transport 状态机变成 export job。

## 3. 推荐架构与模块边界

### 3.1 推荐模块

新增顶级 `movix.export`，而不是把离线输出塞进 `movix.media`、`movix.app.preview` 或 `movix.ui.qt`：

```text
Project + Timeline + ExportPreset
              ↓
movix.export.plan
  immutable ExportPlan / RenderSegment / exact grids
              ↓
movix.export.coordination
  ExportCoordinator / ports / state / progress / cancel
              ↓
movix.export._pyav_backend（private PyAV boundary）
  decode → transform/scale → resample → encode → mux → verify
              ↓
sibling temporary MP4 → atomic publication

movix.ui.qt
  path chooser + start/cancel + state/error projection only
```

第一代不新建 `movix.render`：当前没有第二个稳定消费者，提前拆出通用 render graph 会扩大抽象面。若 v0.12 或后续出现缩略图、代理、服务端 render 等至少两个真实消费者，再从 `movix.export.plan` 提炼共享 render 层。

### 3.2 依赖方向

```text
movix.core       标准库 only
movix.media      → movix.core + optional PyAV（既有 probe/decode/time 能力）
movix.export     → movix.core + movix.media public pure/binding/time API
                  PyAV 仅限 private backend 模块
movix.app        → movix.export public plan/coordinator/state API
                  不直接导入 PyAV/PySide6
movix.ui.qt      → movix.app / movix.export public API + PySide6
                  不解析 Project、source time、sample grid 或 mux PTS
composition root → 组装 export coordinator、backend、worker 与 Qt panel
```

`movix.core`、Project JSON、Simple Plan、editing 和 history 均不依赖 `movix.export`。PyAV `Container`、`Stream`、`Frame`、`Packet`、codec context 与 scaler/resampler 对象不得进入公开 DTO。

v0.11.2 优先在现有 `planning.py`、`models.py`、`errors.py`、`revision.py` 上增量扩展，并按稳定职责新增 `profiles.py`、`resolving.py`、`validation.py` 与 private `_pyav_backend.py`。这不是机械文件配额；不得预建 `contracts.py`、`utils.py`、`helpers.py`、`common.py` 或 `_providers/`。只有至少两个 provider 出现真实稳定重复后，才评估私有 provider 子目录。

### 3.3 为什么不是其他模块

| 候选 | 结论 | 原因 |
| --- | --- | --- |
| `movix.media` | 不作为 export job 所有者 | media 负责物理媒体与时间/采样原语；目标文件、进度、取消和发布是独立产品能力 |
| `movix.render` | v0.11 不建立 | 尚无稳定的多消费者 render graph，容易提前抽象特效/合成 |
| `movix.app` | 只负责应用组装 | app 不应持有 codec/muxer，也不应把后台 job 状态混入 Project session |
| `movix.ui.qt` | 只做 adapter/UI | Qt 不持有 export truth，不计算 Timeline/source/sample time |
| `movix.export` | 推荐 | 能同时容纳纯 plan/coordinator 和可替换 backend，并保持 Core/media/UI 边界清晰 |

## 4. 第一代输出产品包络

### 4.1 推荐 preset

v0.11 只公开两个受限、版本化产品 preset；Qt 后续必须让用户明确选择，不按第一条素材、窗口尺寸、metadata 或文件名自动猜测方向：

| preset ID | 画布 | 产品语义 |
| --- | --- | --- |
| `movix.mp4.h264_aac.landscape_1080p.v0_1` | 1920 × 1080 | 横屏 1080p |
| `movix.mp4.h264_aac.portrait_1080p.v0_1` | 1080 × 1920 | 竖屏 1080p |

两者共享下列格式包络：

| 项目 | v0.11 推荐值 |
| --- | --- |
| container | ISO BMFF/MP4，普通非 fragmented 文件，`faststart` |
| video codec | H.264/AVC；具体 encoder provider 由 ADR-0002 决定 |
| video pixel format | 8-bit 4:2:0；libx264输入`yuv420p`，h264_mf候选输入`nv12`，共同输出合同不以内存layout混同 |
| output color | SDR、BT.709 primaries/transfer/matrix、limited range、square pixel、8-bit 4:2:0 |
| canvas | 由所选 preset 精确给出 1920×1080 或 1080×1920；square-pixel，黑色背景 |
| scaling | keep aspect ratio、完整 fit、居中 letterbox/pillarbox；不 crop |
| output frame rate | 与 Timeline `edit_rate` 相同，限第 4.2 节 allowlist |
| audio codec | FFmpeg native AAC-LC |
| audio | 48,000 Hz、stereo、encoder 接受的 planar format；逻辑输入 grid 仍为精确 48 kHz stereo PCM |
| audio presence | 整段存在任一可见 linked audio 时创建一条 AAC stream；否则不创建 audio stream |
| metadata | 最小确定 metadata；不得写入 Project 私有状态或本地绝对源路径 |

两个 preset 都不写入 Project，也没有隐式默认方向。Qt 选择结果作为纯 `preset_id` 进入 export request，并完整冻结在该 job 的 `ExportPlan`。v0.11 不支持任意画布、方形 preset、用户自定义尺寸或专业 bitrate/profile/GOP 参数。测试可以显式使用更小的同语义画布以降低成本，但测试 override 不是用户 preset。

历史 v0.11.1 完成时 ExportPlan v0.1 尚未包含完整、类型化的 `output_color_contract`，不得追溯声称当时已实现。v0.11.2 已先完成纯 DTO、公开API、语言无关vectors、契约和测试补充，再开始真实backend输出；该补充没有进入Core、Project JSON、Simple Plan或history。

### 4.2 CFR allowlist

输出 rate 等于 Timeline `edit_rate`，第一代只接受：

```text
24000/1001, 24/1, 25/1, 30000/1001, 30/1,
50/1, 60000/1001, 60/1
```

不做隐式 rate conversion。其他 edit rate 返回 `export_frame_rate_unsupported`，由后续产品版本显式扩张。

### 4.3 codec capability 与 ADR 门槛

ADR-0002 已接受开发与正式分发分层：v0.11.2 的开发/reference backend 通过 PyAV direct library API 显式使用 `libx264`、FFmpeg native `aac` 与 MP4 muxer；当前含 `libx264` DLL 的 PyAV wheel 只用于开发和自动测试，不进入第一代正式 Windows 安装包。`h264_mf` + `hw_encoding=0` 已通过当前开发机非分发真实输出spike，仍只是Windows release candidate；受控构建、安装包、跨Windows/播放器兼容性及法律/发布审批尚未完成，不得描述为已批准正式provider。

因此：

1. 每次 job 在创建临时文件前精确打开/探测 `mp4` muxer、ADR-0002 选定的 H.264 encoder、`aac` encoder 及所需 pixel/sample format。
2. 缺少任一能力时返回结构化错误；不得自动退到 MPEG-4 Part 2、无声文件、其他 H.264 provider 或 ffmpeg CLI。
3. 开发与正式 release provider 必须由显式 build/job profile 固定，运行中不得在 `libx264`、`h264_mf`、硬件 encoder 或 CLI 间 fallback。PyAV wheel/FFmpeg 构建来源、native AAC/MP4、filters、桌面分发责任与替换条件见已接受的 ADR-0002。
4. 本计划不升级或修改 `av>=16,<18`，也不把当前环境的 encoder 集合写成依赖范围保证。
5. ADR-0002 的接受、v0.11.2 与 v0.11.3 的单独授权已分别完成；这不授权v0.12。正式受控no-GPL/no-nonfree build、wheel/DLL、installer、SBOM、许可证材料与法律/发布审批属于v0.12。

参考官方资料：

- [PyAV output container / add_stream / mux API](https://pyav.org/docs/stable/api/container.html#output-containers)
- [PyAV stream encode 与 time base](https://pyav.org/docs/stable/api/stream.html#transcoding)
- [PyAV encoding time-base 说明](https://pyav.org/docs/stable/api/time.html#encoding)
- [FFmpeg libx264 encoder](https://ffmpeg.org/ffmpeg-codecs.html#libx264_002c-libx264rgb)
- [FFmpeg MediaFoundation encoders](https://ffmpeg.org/ffmpeg-codecs.html#MediaFoundation)
- [Microsoft Media Foundation H.264 encoder](https://learn.microsoft.com/en-us/windows/win32/medfound/h-264-video-encoder)
- [FFmpeg native AAC encoder](https://ffmpeg.org/ffmpeg-codecs.html#aac)
- [FFmpeg MOV/MP4 muxer 与 faststart](https://ffmpeg.org/ffmpeg-formats.html#mov_002c-mp4_002c-ismv)
- [FFmpeg license 与可选 GPL 组件](https://ffmpeg.org/legal.html)

## 5. ExportPlan 与 RenderSegment 契约

### 5.1 两阶段、Project 语义 snapshot

`build_export_plan()` 在 UI thread 或纯 app 层从某一时刻的 Project 读取完整不可变语义 snapshot。job 启动后的编辑不改变该 job；下一次导出重新建 plan。

```text
mutable Project at start
        ↓ read-only snapshot
immutable ExportPlan
        ↓ backend preflight（I/O/capability）
private PreparedExportSession
```

公开 `ExportPlan` 不保存 PyAV/Qt 对象、文件 handle、decoder、encoder、buffer、clock、worker 或 progress。backend 的物理 first PTS、codec context 与临时路径只存在于 job 生命周期。

这里的 immutable 只冻结 Project 语义：Timeline、Clip/source range、binding、display transform、preset 与精确 grids。它不复制、不锁定，也不以完整内容哈希冻结 URI 指向的源媒体字节。源媒体在 job 期间仍可能离线、被替换或原地改变，必须按第 5.2 节单独观察和复核。

### 5.2 源媒体 revision observation

backend preflight 对 `ExportPlan` 中每个唯一 URI 建立 job-private `SourceMediaRevision` observation。它不是 Project 字段或长期媒体 identity，至少记录：

- 规范本地路径及平台可取得的 file identity；
- file size 与高精度 modification time；
- 严格 re-probe 后被引用物理 stream 的 global index、kind、可选 format ID、time base、first PTS、duration，以及相关视频尺寸/cadence或音频 sample rate；v0.11.2 `PyAVSourceRevisionObserver`不执行`FULL_SCAN`，因此selected video明确观察为`VideoFrameRateMode.UNKNOWN`与`frame_rate=None`，不得从header rate候选推断；
- observation 建立时间和对应 job ID。

composition root 还必须为 job 建立纯 `SourceRevisionContext(project_directory: str | None)` 并在每次 observe 时显式传入。它不进入 `ExportPlan`、Project JSON、history 或 source identity。相对 URI 只能相对该目录解析；缺少目录返回 `relative_media_uri_without_project`，不得回退 process current working directory。绝对本地 path/`file:` URI不要求该目录。

revision 是否变化必须使用 v0.11.1 公开的 canonical signature/comparison API，不能直接依赖 observation dataclass equality：

- `observed_at_ns` 只作诊断，不参与变化判断；
- `job_id`、逻辑 URI、canonical path、file identity、size、mtime 精确比较；
- selected stream 以稳定 `(asset_id, core_stream_id)` 对应 plan requirement；identity 缺失/重复/额外被拒绝，binding、time base、first PTS、duration和视频/audio格式字段完整比较；
- stream 顺序规范化；重复、缺失或额外 selected observation 被拒绝；任一 signature 字段不同返回 `changed`。

`frame_rate_mode/frame_rate`是selected stream signature字段；即使当前轻量observer固定产生`UNKNOWN/None`也必须参与稳定比较，不能在canonicalization时丢弃。

验证顺序固定：

1. temp 创建前 stat + strict probe，建立初始 observation；无法建立则 `media_revision_unverifiable`。
2. 每个 source 首次消费和每次重新打开 container 前重新 stat/probe；与初始 observation 不同则 `media_changed_during_export`。
3. 尽量对同一消费 session 保持已经验证的 input handle；不能用 Core URI 在中途静默切换到新文件。
4. 所有 source 消费结束、临时 MP4 校验完成且原子发布之前，再次复核每个 observation；变化即失败并删除 temp，不发布 target。
5. offline、binding mismatch、PTS/stream table变化继续使用更具体的既有 media error；明确的文件 revision变化使用 `media_changed_during_export`。

v0.11 不要求对每个大媒体做完整内容哈希，因为它会增加一次完整 I/O pass 和启动延迟。剩余风险必须公开：若文件被原地改写但平台 file identity、size、mtime 和所选 stream probe signature 全部保持不变，轻量 observation 可能漏检；已读字节也不能被事后证明与 preflight 完全一致。若真实测试显示该风险不可接受，应以 content hash、稳定文件 snapshot/lease 或导入时 fingerprint 设计回流战略总对话，不能在 backend 私自增加 Project 字段。

### 5.3 DTO 草案

```python
class ExportPresetId(str, Enum):
    LANDSCAPE_1080P_V0_1 = "movix.mp4.h264_aac.landscape_1080p.v0_1"
    PORTRAIT_1080P_V0_1 = "movix.mp4.h264_aac.portrait_1080p.v0_1"

@dataclass(frozen=True, slots=True)
class ExportVideoSpec:
    width: int
    height: int
    frame_rate: FrameRate
    pixel_format: str
    fit_mode: ExportFitMode

@dataclass(frozen=True, slots=True)
class ExportAudioSpec:
    sample_rate: int
    channels: int

@dataclass(frozen=True, slots=True)
class ExportPreset:
    id: ExportPresetId
    container: str
    video_codec: str
    audio_codec: str
    video: ExportVideoSpec
    audio: ExportAudioSpec

@dataclass(frozen=True, slots=True)
class RenderSource:
    asset_id: EntityId
    stream_id: EntityId
    clip_id: EntityId
    uri: str
    binding: ContainerStreamBinding | None
    presentation_offset: Time
    source_range: TimeRange

@dataclass(frozen=True, slots=True)
class RenderSegment:
    timeline_range: TimeRange
    video: RenderSource | None
    audio: RenderSource | None
    video_display_transform: VideoDisplayTransform | None
    audio_silence_reason: str | None

@dataclass(frozen=True, slots=True)
class ExportPlan:
    plan_version: str
    project_id: EntityId
    timeline_id: EntityId
    timeline_duration: Time
    encoded_duration: Time
    video_frame_count: int
    timeline_audio_frame_count: int
    audio_frame_count: int
    has_audio_stream: bool
    preset: ExportPreset
    segments: tuple[RenderSegment, ...]
    audio_padding_window: AudioOutputWindow | None

def build_export_plan(
    project: Project,
    timeline_id: EntityId,
    preset_id: ExportPresetId,
) -> ExportPlan: ...
```

字段名称是 API 草案，实施前可按仓库风格收敛；长期语义是 immutable Project snapshot、显式 `preset.id`、半开 segment、严格 source identity 和精确输出 counts。`ExportPlan` 不进入 Project JSON，也不承诺以 Python dataclass 布局作为跨语言 wire format。`SourceMediaRevision` 是 backend/job-private observation，不进入该长期 DTO。

### 5.4 segment 构造

1. 候选边界来自 Timeline `0/duration` 与所有 video item 的 start/end。
2. 每个候选区间左端在 Timeline edit grid 上调用现有 `resolve_video_at()`。
3. top-visible Clip 不变且 linked-audio 选择结果不变的相邻区间合并为最大连续 `RenderSegment`。
4. video gap 的 `video=None`，输出黑场；audio gap/unlinked/video-only 的 `audio=None`，若全局存在 audio stream 则输出 silence。
5. content segment 保存 Core Stream ID 仅作领域 identity，同时保存 binding；backend 只能用 binding 选择物理流。
6. 相邻 segment 必须完整 partition `[0, timeline_duration)`，不得 overlap、遗漏、零长度或不前进。

如果 Timeline 没有任何 video content，第一代返回 `export_no_video_program`；不以纯黑视频猜测画布或节目。

## 6. 视频 frame grid、source 映射与显示规则

### 6.1 绝对 CFR grid

令输出 rate 为 `F`，Timeline duration 为 `D`：

```text
N = ceil(D * F)
t(n) = n / F,  0 <= n < N
encoded_duration = N / F
```

每个 output frame `n` 拥有 `[t(n), t(n+1))`，其画面在左端 `t(n)` 解析。由于输出 rate 等于 Timeline edit rate，所有 `t(n)` 都能直接进入现有 Core resolver，不在 exporter 复制帧对齐算法。

若 `D` 不对齐 `F`，最后一帧只覆盖剩余 Timeline 内容，其编码 packet duration 仍为一整帧；`[D, encoded_duration)` 输出黑场和 silence，尾部扩展严格小于一帧。该规则避免生成非 CFR 尾帧。需要战略总对话确认它是第一代可接受的时长语义。

### 6.2 source frame 选择

对 content frame：

1. 调用 `resolve_video_at(project, timeline_id, t(n))` 得到既有 `sample_time` 与 conform 结果。
2. 严格打开 bound physical video stream。
3. 目标物理呈现时刻为：

```text
p_target = physical_first_presentation_time + sample_time
```

4. 从此前关键帧 seek 后顺序 decode，以 frame PTS 为真相；不得使用 container frame count 或平均 rate 推算物理 frame。
5. CFR/已知 source frame 可用 Core `source_frame` 作额外一致性检查，但不能替代 PTS。
6. VFR/unknown cadence 使用 zero-order hold：选择 PTS 最大且 `p_frame <= p_target` 的 frame，并要求下一 frame PTS `> p_target`；若目标处于首帧之前、PTS 缺失/倒退或无法证明 ownership，结构化失败。
7. hard cut 在 Timeline 左边界立即切到右侧 segment，不做 dissolve、crossfade 或跨 Clip frame hold。

### 6.3 display transform 与画布

处理顺序固定：

```text
decoded coded image
  → Core VideoDisplayTransform（先水平镜像，再顺时针旋转）
  → 按比例缩放到所选 1920×1080 或 1080×1920 画布内
  → 黑底居中 letterbox/pillarbox
  → 显式转换到 output_color_contract
  → provider variant 指定的 encoder input pixel format
```

不允许 stretch 或 crop。正交 mirror/rotation 使用 PyAV `Filter.Graph` 驱动 FFmpeg `hflip`/`transpose` 等成熟 filter；缩放与 pixel-format/color conversion 使用 PyAV/FFmpeg 成熟能力。不能在 Python 中手写逐 pixel 旋转、缩放或颜色转换。PyAV 官方 API支持 [filter graph](https://pyav.org/docs/stable/api/filter.html) 以及 [明确 width、height、format 与 interpolation 的 reformat](https://pyav.org/docs/stable/api/video.html#video-reformatters)。输出宽高必须为正偶数；所需 filter 在 preflight 中缺失时结构化失败。

必须区分 `output_color_contract`、真实 probe/decode 得到的 `source_color_observation`、backend 执行的 `color_conversion` 与 `encoder_input_pixel_format`。输出合同固定为 SDR BT.709 primaries/transfer/matrix、limited range、square pixel、8-bit 4:2:0；`libx264` variant 可使用 `yuv420p`，`h264_mf` variant 可使用 `nv12`，两者内存布局不同但必须满足同一外部颜色合同。原V1对缺失、未知、HDR/广色域、alpha、非 square-pixel 或无法安全归一化的source observation一律结构化拒绝。后续人工验收已按本句门槛获得战略授权，以profile V2增加受限HD未声明假设；V1历史行为不改，详见20.1节。

## 7. linked original audio、sample grid 与 AAC

### 7.1 是否创建 audio stream

- 若 `[0,D)` 存在任一 top-visible video 的 linked original audio，创建一条 AAC stream，并覆盖完整 `[0, encoded_duration)`。
- 该 stream 在 video gap、可见视频 unlinked/video-only 以及尾部 CFR 扩展中写规范 digital silence。
- 若整段没有 linked audio，则输出真正 video-only MP4，不创建全静音 audio stream。
- 只要选择结果是 linked content，unbound、offline、stream mismatch、decode 或 resample 失败都使 job 失败；不得降级为 silence。

### 7.2 绝对 output sample grid

输出 rate `R=48000`：

```text
A = Q_R(encoded_duration) = ceil(encoded_duration * R)
segment [a,b) owns [Q_R(a), Q_R(b))
```

所有 Project segment 的 output windows 必须连续 partition `[0,Q_R(D))`。若 `D < encoded_duration`，独立 `audio_padding_window` 拥有 `[Q_R(D),A)` 并写 stereo zero；它不是 Project 节目 segment。两者合计完整 partition `[0,A)`。每个 content output sample `k` 使用 v0.10 已有 `source_time(k)`；gap sample 写 stereo zero。hard cut 处 reset/flush resampler，随后裁到右侧绝对 window，但相位仍由 Timeline grid 决定，不能从零重新 round duration。

### 7.3 physical PTS 与 phase

每个 content segment严格复用 v0.10：

```text
timeline_time = T0 + ((p - physical_first_presentation_time) - S0)
```

`AudioResampler` 输入 PTS必须重基到该 Timeline 仿射映射，或用向量证明等价。presentation offset 用于验证 linked A/V 物理起点关系；它不允许替代 physical frame PTS，也不允许写回量化后的 source range。

### 7.4 AAC frame、priming 与 padding

逻辑 PCM 输入严格为 `A` 个 48 kHz stereo frames。AAC encoder 可能按自身 `frame_size` 缓冲，并产生 priming/end padding；因此：

- 必须给 audio frames 设置 sample-index PTS，并 flush encoder；
- mux 后以实际 stream/packet time base 为准，不假定 header 后 time base 不变；
- 不把 AAC packet 数 × frame_size 声称为逻辑节目 sample count；
- 技术验收需要重新 decode 输出，验证有效呈现区间、tone/cut/gap 与 A/V marker，而不是只数压缩 packet；
- 若当前 MP4 mux/encoder 组合不能将 priming/padding 表达为满足第 12 节门槛的有效时间线，返回 `export_audio_timing_unsupported`，不得用人工常量猜偏移。

## 8. encode、mux 与 PTS 规则

### 8.1 time base

- video codec frame time base 设为 `1/F`；输入 frame PTS 为绝对 frame index `n`。
- audio codec frame time base 设为 `1/48000`；输入 frame PTS 为绝对 output sample index。
- output stream time base 只作 muxer hint；写 header 后必须读取实际 codec/stream time base。
- packet 在 mux 前按 PyAV/FFmpeg 要求从 codec time base rescale 到 stream time base。
- 所有 muxed DTS 必须单调，PTS 必须保留呈现顺序；不能用 float seconds 赋值。
- 两条 stream 都从逻辑 0 开始。B-frame reorder 允许 DTS 与 PTS 不同，但不允许负的可见节目起点或不可解释的 A/V offset。

### 8.2 encode/mux 顺序

backend 可以按有界队列交错 render 音视频，但最终必须：

1. 先完成 capability/preflight，再创建临时输出；
2. video/audio 分别按绝对 index 连续提交；
3. 对两 encoder 显式 flush；
4. mux 所有尾 packet并写 trailer；
5. 关闭 container 与文件 handle；
6. 重新打开临时 MP4 做最小结构校验；
7. `faststart` 完成后才允许原子发布。

FFmpeg MP4 muxer 的 `faststart` 会执行第二遍移动 `moov` atom，可能增加耗时；该步骤属于临时文件构建，不属于发布后的后台修补。

### 8.3 四段式编码契约

编码边界固定为：

```text
ExportPlan（成片语义）
    + EncoderProfileFamily / 显式 ProviderVariant（版本化产品政策）
        ↓ 纯解析，不读取本机 capability
ResolvedEncodingSpec（本 job 的完整执行真相）
        ↓ capability 只接受或拒绝
CapabilityReport / PreparedSession
        ↓
ProviderAdapter + private PyAV/FFmpeg backend
```

`ExportPlan` 只描述画布、精确 frame rate、H.264/AAC codec family、48 kHz stereo、duration、frame/sample count 与输出颜色合同，不包含 `libx264`/`h264_mf` 私有参数、CRF、FFmpeg options 字典、provider、hardware device 或 runtime capability。

`EncoderProfileFamily` 与 `ProviderVariant` 是 Movix 内置、不可变、版本化的类型化政策，至少分别记录 `profile_family/profile_revision` 与 `provider_id/provider_revision`。第一代 family 为 `movix.standard-h264-sdr`；开发 variant 为 `ffmpeg.libx264`，Windows release candidate 为 `ffmpeg.h264_mf` 且显式固定 software mode。共同 family 表达相同外部输出、兼容性、质量与性能门槛，不建立 `libx264 CRF 20 == h264_mf quality 70` 一类参数等价假设。

纯 resolver 必须从 `ExportPlan + EncoderProfileFamily + ProviderVariant` 产生完整、不可变的 `ResolvedEncodingSpec`。它至少确定 profile/provider identity 与 revision、encoder names、画布、精确 frame rate/time base、输入 pixel/sample format、output color、完整 rate-control、GOP、B-frame、H.264 profile/level、scene-cut、AAC-LC/bitrate、MP4/faststart、stream time-base/timescale、timestamp origin/negative timestamp 与 metadata policy。所有影响输出的字段必须有确定值或显式 `DERIVE_AND_VALIDATE`，不能留给 provider 默认；capability 不得参与填充或修改 spec。

`ResolvedEncodingSpec` 不进入 Project JSON、Simple Plan、history 或 dirty，但必须进入 `ExportJob`、`ExportReceipt` 或结构化诊断，用于解释不同 Movix/profile/provider revision 的输出差异。`CapabilityReport` 只能返回 supported，或 unsupported + 稳定原因/字段；不得自动换 provider、pixel format、码率、硬件、CLI 或无声输出。若上层明确改选 provider，必须创建新 job 和新 spec。

### 8.4 canonical 输入与 ExecutionPolicy

视频输入不变量固定为：

```text
frame_index = 0, 1, 2, ...
PTS = frame_index
time_base = frame_rate.denominator / frame_rate.numerator
duration = 1 tick
```

第一帧 PTS 为 0 且严格单调递增。Timeline/render scheduler 负责按真实 source PTS 完成 25→30、25→50、50→25 与 VFR→CFR 选择；backend 不得补帧、丢帧、插帧或重新解释 Timeline，只能按 spec 明确换算 time base。公共 `VideoFrameDescriptor` 可只携带 `frame_index/pts/duration`，实际 `av.VideoFrame` payload 留在 private backend。

音频逻辑输入以连续的 absolute 48 kHz stereo sample grid 表达。每个公共 `AudioBlockDescriptor` 只携带非负 `start_sample/sample_count`；相邻 block 不重叠、无空洞，最后一块可小于 AAC encoder frame size。AAC priming/end padding 由 encoder/muxer 表达并通过重新 decode 验证；backend 不得改变逻辑起点、插入未授权 gap 或重定 A/V 同步。公开 DTO 不持有 PyAV frame 或可变 PCM buffer。

第一代不把 RGBA 固定为长期公共 render 格式。private backend 负责 decode、display transform、scale、颜色转换和 encoder input conversion；实际输入格式由 spec 固定。仅影响性能/资源的 worker/thread、queue depth、memory pool、temporary directory、GPU/device identity 与 chunk size 属于 `ExecutionPolicy`，通常不触发 profile revision；会改变 provider 行为的 `h264_mf hw_encoding=0` 属于 provider variant/spec，不属于普通执行策略。

## 9. job、进度、取消与生命周期

### 9.1 状态 DTO

```python
class ExportStatus(str, Enum):
    IDLE = "idle"
    PREFLIGHT = "preflight"
    RUNNING = "running"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    ERROR = "error"
    CLOSED = "closed"

@dataclass(frozen=True, slots=True)
class ExportProgress:
    completed_video_frames: int
    total_video_frames: int
    completed_audio_frames: int
    total_audio_frames: int
    rendered_through: Time

@dataclass(frozen=True, slots=True)
class ExportState:
    job_id: str | None
    status: ExportStatus
    progress: ExportProgress | None
    target_path: str | None
    error: ExportError | None
```

progress 是可丢弃 observation，不写 Project。百分比由整数 counts 派生；不得用 packet bytes 或 wall-clock 猜 Timeline 进度。

v0.11.2 只增加内部/诊断 `ExportPhase`：`RESOLVE`、`PREFLIGHT`、`RENDER`、`FLUSH`、`VERIFY`、`PUBLISH`。它用于错误定位和 receipt，不是第二套公开 job 状态机；v0.11.3已统一建立公开 `ExportStatus`、progress、cancel、retry 与 close，长期行为见`docs/export/EXPORT_COORDINATION_V0_1.md`。

v0.11.2 backend的协作取消在上述每个phase边界检查；内部取消异常必须在同步backend入口统一转换为公开`ExportBackendError(CANCELLED)`并保留真实phase，不得向调用方泄漏private异常或把所有取消误报为`RENDER`。

### 9.2 端口草案

```python
class ExportBackendPort(Protocol):
    def run(self, request: ExportBackendRequest, callbacks: ExportCallbacks) -> None: ...
    def cancel(self, job_id: str) -> None: ...
    def close(self) -> None: ...

class ExportCoordinator:
    def start(self, project: Project, timeline_id: EntityId,
              target_path: str, *, preset_id: ExportPresetId,
              replace_existing: bool) -> ExportState: ...
    def cancel(self) -> ExportState: ...
    def retry(self) -> ExportState: ...
    def close(self) -> ExportState: ...
```

实际 API 应把 `build_export_plan()` 与后台 start 分开，使纯计划可以独立测试；Qt 只提交 timeline identity、目标路径和已确认的 overwrite intent。

### 9.3 worker 与取消

- 同一 coordinator 第一代只允许一个 active job；再次 start 返回 `export_job_active`。
- job 使用唯一 `job_id`；所有 progress/error/finished 事件必须匹配，stale event 无效。
- GUI thread 不执行 probe/decode/scale/resample/encode/mux/fsync 或验证。
- 内部队列必须 bounded；视频 frame、PCM 和 encoded packet 都不能随 duration 无界积累。
- cancel 是协作式：在 demux/decode/frame/encode/mux 边界检查；停止产生新工作，关闭 backend并删除 temp，不发布 target。
- 不强杀正在执行的第三方调用。若本地文件上的 PyAV 调用不能在可接受时间返回，未来以 replacement trigger 评估 subprocess，不在 v0.11 预建。
- close 顺序：拒绝新 intent → 请求 cancel → 等待 worker 有界退出 → 清理 temp/handle → 状态 CLOSED。不得留下 non-daemon worker、retained task 或退出挂起。

### 9.4 编辑并发

job 使用 start 时生成的 `ExportPlan` Project 语义 snapshot。后续 edit/undo/redo/save 不改变正在导出的 Timeline 语义，也不取消 job；UI 明确显示“导出的是启动时工程版本”。这不保证源媒体字节不可变；媒体 revision 按第 5.2 节复核，发生变化时 job 失败。导出成功/失败不得移动 history cursor、`saved_cursor` 或 dirty。

## 10. 目标文件、临时文件与原子发布

### 10.1 基本策略

临时文件必须位于目标文件同一目录，使用不可预测 job identity，例如：

```text
.<target-name>.movix-<job-id>.tmp.mp4
```

流程：

1. 验证父目录、目标 intent 与可用基本权限；磁盘空间只能做提示，不能替代写入错误处理。
2. 以 exclusive create 建立 sibling temp。
3. 完成全部 encode/mux/close/流式verify，对 temp 文件 flush + `fsync`；verify逐个消费decoded video/audio frame，只保留计数、相邻PTS/audio cursor与首帧合同字段。
4. `replace_existing=True` 时才允许使用原子 replace 覆盖目标。
5. `replace_existing=False` 时必须使用同文件系统的 atomic no-clobber publication；不能用 `exists()` 后 `replace()` 的竞态序列。建议优先尝试 hard-link publish 后 unlink temp；平台/文件系统不支持时返回 `export_atomic_publish_unsupported`。
6. 发布前读取temp size并构造完整receipt；atomic publication helper返回后不得再stat/open目标或执行可能导致“目标已发布但调用失败”的文件系统操作。支持的平台若要提供directory fsync，必须在不破坏该结果一致性的独立设计中明确；当前Windows实现不虚报该durability保证。

成功事件只能在 publish 后发出。当前Windows no-clobber使用目标存在即失败的atomic rename，成功后不再执行文件I/O；rename会覆盖目标的平台使用hard-link，创建目标后的temp unlink cleanup不得把已commit成功重新报告为失败。正常路径仍清除temp。取消、codec/mux、磁盘、fsync、校验或 publish commit前失败只清理本 job temp；已有目标保持 byte-for-byte 不变，除非用户显式授权 replace 且 atomic replace 已成功。

### 10.2 crash 恢复边界

v0.11 启动时可识别自身命名的 stale temp 并提示/安全清理，但不能按模糊 glob 删除任意文件。完整 crash-recovery UX 属于 v0.12。目标 MP4 一旦原子发布即视为成功输出，不依赖 Project 记录来证明。

## 11. 错误语义

`ExportError` 是纯值，至少包含 `code`、`message`、`phase`、可选 asset/stream/clip ID、path 与 backend diagnostics。UI 按 code 显示恢复建议，不解析英文 message。

| code | phase | 语义 | 是否可 retry |
| --- | --- | --- | --- |
| `export_invalid_project` | plan | Project/Timeline 不合法或发生不可能的 plan partition | 修复工程后 |
| `export_no_video_program` | plan | 没有可导出 video content | 否，需编辑 |
| `export_unsupported_item` | plan | top-visible 内容不是 v0.11 支持的 MediaClip | 否，需编辑/后续版本 |
| `export_frame_rate_unsupported` | plan | edit rate 不在 allowlist | 否，需显式新 preset |
| `media_binding_missing` | preflight | 被消费的 Core stream unbound | 重新导入/修复 binding |
| `media_binding_index_missing` | preflight | global index 不存在 | 重新绑定 |
| `media_binding_kind_mismatch` | preflight | 物理 kind 不符 | 重新绑定 |
| `media_binding_id_mismatch` | preflight | format ID 不符 | 重新绑定 |
| `media_offline` | preflight/decode | URI 不可访问 | 媒体恢复后 |
| `relative_media_uri_without_project` | preflight | 相对媒体 URI 缺少显式 Project JSON 目录；不得按 current working directory 猜测 | 从已保存工程启动或提供工程目录 |
| `media_revision_unverifiable` | preflight | 无法为本地源建立最低 revision observation | 修复路径/文件系统后 |
| `media_changed_during_export` | preflight/render/verify | file identity、size、mtime 或所选 stream probe signature 相对初始 observation 变化 | 恢复稳定媒体后重新开始 |
| `export_decoder_failed` | render | decode/PTS/corrupt media 失败 | 视素材 |
| `export_video_format_unsupported` | render | transform/SAR/pixel/color 无法在包络内安全处理 | 否或换素材 |
| `export_audio_timing_unsupported` | render | PTS discontinuity、phase 或 AAC timing 无法证明 | 视素材/backend |
| `export_encoder_unavailable` | preflight | ADR 选定的 H.264 provider 或 `aac` 不可写/不支持完整格式 | 安装受支持构建后 |
| `export_muxer_unavailable` | preflight | MP4 muxer 不可写 | 安装受支持构建后 |
| `export_encode_failed` | encode | encoder open/submit/flush 失败 | 视 backend |
| `export_mux_failed` | mux | packet/time base/trailer/faststart 失败 | 可重试 |
| `export_target_exists` | publish | 未授权 overwrite 且 target 已存在 | 换路径/显式确认 |
| `export_target_invalid` | preflight | 路径、父目录或扩展名不合法 | 修正路径 |
| `export_disk_full` | write/publish | 写入或 fsync 报磁盘空间不足 | 释放空间后 |
| `export_permission_denied` | write/publish | temp/target 无权限 | 修正权限后 |
| `export_atomic_publish_unsupported` | publish | 无法满足 no-clobber 原子发布 | 换支持文件系统/显式策略 |
| `export_verification_failed` | verify | 临时 MP4 stream table/PTS/duration 不满足契约 | 视 backend |
| `export_cancelled` | any | 用户协作取消；不是 media error | 可重新开始 |
| `export_job_active` | coordination | 已有 active job | 等待/取消当前 job |
| `export_internal_error` | any | 未映射异常 | 保留 diagnostics |

失败一律不改变 Project、history、dirty、cursor 或 `saved_cursor`。不得用黑场/silence 掩盖 bound content 的物理失败。

v0.11.2 的稳定 backend 错误层至少覆盖 `PROFILE_NOT_FOUND`、`PROVIDER_UNAVAILABLE`、`PROVIDER_UNSUPPORTED_PLAN`、`INVALID_COLOR_CONTRACT`、`ENCODER_OPEN_FAILED`、`OPTION_REJECTED`、`TIMESTAMP_VIOLATION`、`FRAME_COUNT_MISMATCH`、`MUXER_WRITE_FAILED`、`OUTPUT_VALIDATION_FAILED`、`MEDIA_CHANGED` 与 `CANCELLED`。其中媒体变化、取消、验证失败等应映射到上表已有公共语义，不机械复制同义 public code。底层 PyAV/FFmpeg 文本只进入 diagnostics/cause，上层不得解析英文 message。

## 12. 自动测试、fixture 与实际导出验收

### 12.1 纯 plan/向量

建立版本化、语言无关 export-plan vectors，覆盖：

- top-visible layer、相邻 hard cut、source trim、gap、video-only、linked A/V；
- 25、30000/1001 及 allowlist 边界；`N=ceil(D*F)` 与尾部小于一帧 pad；
- maximal segment partition、零长度防护、outside/EOS；
- display transform identity/90/180/270/mirror；
- linked audio content/silence 选择和全局 `has_audio_stream`；
- 48 kHz absolute windows、相邻 partition、分数 T0/S0/first PTS/presentation offset 与 `source_time(k)`；
- VFR/unknown cadence 输出 frame target time，不把平均帧率当 ownership；
- unbound 在纯 plan 中保留合法值，但 physical preflight 明确失败；
- 横屏/竖屏两个 preset ID、精确画布、显式选择和无自动方向推断；
- v0.11.2 开始时先为固定 SDR BT.709 limited、square-pixel、8-bit 4:2:0 `output_color_contract` 增加纯 DTO/API/vectors；明确当前 v0.1 未实现该字段；
- `ExportPlan + EncoderProfileFamily + ProviderVariant -> ResolvedEncodingSpec` 纯解析完整、确定，profile/provider revision 可观察，相同输入产生相同 spec；
- capability 只接受或拒绝完整 spec，不能改 provider、pixel/sample format、rate control 或任何输出字段；spec 不进入 Project/history/dirty；
- build plan 前后规范 Project JSON 完全相同，history/session state 不变。

### 12.2 backend fixture

可再生成 fixture 至少包含：

1. flash/tone linked A/V，含相邻 hard cut、gap、EOS；
2. 30000/1001 video + 48 kHz audio，非零/分数 presentation origin；
3. 44.1→48 kHz 与 48→48 kHz相邻音频 segment marker；
4. VFR/unknown cadence，明显颜色/编号 frame PTS；
5. 90°/mirror display transform；
6. multi-video/multi-audio，非首个 global index binding；
7. video-only；
8. unbound、offline、corrupt、PTS discontinuity 错误工程。

真实 PTS cadence fixture 还必须覆盖 25→30、25→50、50→25 与 VFR→CFR；颜色fixture覆盖显式BT.709、V1 missing拒绝、V2合格HD missing假设，以及明确HDR/full/unsupported observation拒绝。

生成脚本、README、许可来源和 SHA-256 必须提交；测试不依赖用户私有媒体。

### 12.3 输出文件结构验证

用 PyAV 重新打开实际 MP4，验证：

- container 可读，恰有一条 H.264 video；按计划有零或一条 AAC audio；
- 分别实际生成横屏 1920×1080 与竖屏 1080×1920；codec names/profile、yuv420p、CFR rate 与 48 kHz stereo 符合所选 preset；
- video decoded frame count恰为 `N`，frame presentation times 覆盖 `n/F`；
- stream/packet DTS 单调，PTS/time base 可精确换算，首个可见 presentation 为 0；
- decoded output duration 等于 `encoded_duration`，允许的容器报告误差必须由精确 time base 界定；
- hard cut 两侧画面 marker 在预期 frame index切换，gap 是黑场；
- 有声项目的逻辑 PCM 输入数为 `A`；重新 decode 后通过 marker/correlation 验证 tone、silence、cut 和 A/V skew，不用压缩 packet count 代替有效 sample 验证；
- video-only 没有 audio stream；linked unbound/missing 不产生“成功的静音 MP4”。
- 输出 H.264 stream 标记 BT.709 primaries/transfer/matrix、limited range、8-bit 4:2:0 与 sample aspect ratio 1:1；
- video input 第一帧 PTS=0、PTS严格单调、每帧 duration=1 tick，frame count精确；audio logical block 的 start sample 连续且无重叠/空洞；
- `libx264` 与 `h264_mf`（若 spike 达到基础门槛）运行同一长期输出合规测试，但不要求生成二进制相同文件。

### 12.4 coordinator、I/O 与生命周期测试

- fake backend 覆盖 start/progress/cancel/retry/error/close 与 stale job event；
- bounded queue 和长 timeline 不线性增长内存；
- rapid start/cancel/close 无 retained worker 或 temp；
- disk full、permission、encoder/muxer unavailable、verify failure、fsync/publish failure；
- existing target + no replace 保持 byte-for-byte；显式 replace 只在完整成功后原子切换；
- cancel 或任一失败不发布部分 MP4，不修改 Project/history/dirty；
- 编辑发生在 job 期间时，输出继续使用启动时 Project 语义 snapshot；
- preflight 后、首次消费前、两次 container open 之间及发布前替换/修改媒体均得到 `media_changed_during_export`，不发布 temp；
- fake/stat/probe observation 覆盖 file identity、size、mtime、stream table/PTS变化，以及无法建立 observation；
- 增加“相同 size/mtime/probe signature 的模拟原地改写可能漏检”测试或契约性风险断言，不把轻量 observation误称为内容完整性证明。

### 12.5 Qt/offscreen 与人工验收

Qt 自动测试只证明 intent/state projection：选择 `.mp4`、overwrite confirmation、start/cancel、progress/error、关闭窗口。Qt 不读取 Project、不计算 PTS。

真实 Windows 桌面验收至少检查：

- bound sync fixture 与普通相机/手机素材能导出并由系统播放器播放；
- source trim、相邻 cut、gap、EOS 的画面/声音位置；
- multi-stream 严格输出指定物理流；
- 分别明确选择横屏和竖屏 preset，确认 UI 不自动猜测方向且输出画布正确；
- video-only 没有异常静音轨；unbound/offline 明确失败；
- 导出期间编辑不会改变正在进行的 Project 语义 snapshot；替换/修改源媒体则明确失败且不发布；
- 取消、磁盘错误、已有目标和关闭窗口不留下误报成功或挂起；
- 控制台无 traceback、worker/QObject 销毁警告；
- 记录 OS、PyAV、FFmpeg library versions、encoder/muxer、输出 stream table、时长、frame/sample 验证、峰值内存和实际耗时。

### 12.6 完成门槛

v0.11 只有同时满足以下条件才完成：

1. v0.10 已由用户完成人工验收并最终关闭；
2. 本计划已战略确认，codec/provider ADR-0002 已终审接受；
3. 纯 plan/time/audio 契约、PyAV backend、atomic publication、job/coordinator 与 Qt入口全部实现；
4. 定向、全量 pytest、compileall 与 `git diff --check` 通过，所有 skip 已解释；
5. 真实 MP4 自动结构/内容验证和 Windows 人工导出通过；
6. Project/history/dirty/已有输出失败原子性，以及 source revision preflight/复核/变化失败有证据；
7. Context、索引、长期 export 契约和 ADR状态同步。

## 13. 第三方方案比较

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 现有 PyAV + bundled FFmpeg | 已有依赖与 strict binding/PTS/resampler经验；库内直接传精确 Fraction/Frame/Packet；可统一 decode/scale/encode/mux | encoder 集合依构建；API/time-base 与 codec delay需集成验证；libx264 分发许可需确认 | 推荐第一代 backend |
| 直接调用 ffmpeg CLI | filter graph、codec/mux覆盖成熟，进程取消/隔离较强 | 仓库未声明可执行文件依赖；部署、命令转义、进度协议与 stream binding映射形成第二套边界 | 不选；若 PyAV encode/mux稳定性触发替换条件再评估 |
| Qt Multimedia | 与桌面 UI 同栈 | 主要面向 capture/playback；难以表达当前精确离线 Timeline、严格 per-stream binding、sample phase 和 atomic mux plan | 不选 |
| 自研 codec/mux/scaler/resampler | 无 | 风险和范围不可接受，重复成熟库 | 禁止 |
| 其他 Python 编码库 | 可能简化单项 API | 新依赖、能力/维护/打包未知，仍需 FFmpeg 类底层 | v0.11 不引入 |

## 14. 风险、限制与 replacement triggers

| 风险/限制 | 影响 | 缓解或触发条件 |
| --- | --- | --- |
| `h264_mf` release candidate 无法满足两个画布、PTS、flush/mux、AAC priming、faststart或播放器兼容性 | 第一代 Windows release provider 需替换 | v0.11.2 software-mode spike；基础 open/encode/flush/mux 或共同时间契约失败即停止回流，不切换运行中 provider |
| 正式受控 FFmpeg/PyAV build、GPL/LGPL/codec patent/分发证据未完成 | v0.12 无法安全发布 | 当前 libx264 wheel 仅开发/测试；v0.12 完成 build、SBOM、notices 与正式法律/发布审批；ADR 不是法律意见 |
| PyAV encode/time-base API 在 16/17 差异 | 最低版本失败或 PTS错误 | 只用版本范围共同 API；至少两端版本 CI/定向验证，否则提升版本需战略确认 |
| AAC priming/padding | 开头/结尾或 A/V offset错误 | decoded-output marker验证；无法表达则 timing error，不猜常量 |
| VFR source frame ownership错误 | 重复/跳过错误画面 | raw frame PTS + zero-order hold；禁止 average-rate索引 |
| 长 GOP seek/decode成本 | hard cut多时慢 | segment内顺序 decode、按 source locality复用私有 decode session；先正确后优化 |
| 1080p 横/竖屏对低配机成本高 | letterbox或导出慢 | 两个受限 preset 均实测峰值内存/耗时；不自动猜方向；更多画布留后续 |
| source color metadata 缺失、未知或不受支持 | 常见HD素材无法导出，或错误假设HDR/full source | V1保持严格；V2只补合格HD的UNSPECIFIED三态，CONFLICTING始终拒绝；assumption进入结构化receipt，不让FFmpeg默认猜测 |
| hard cut resampler状态泄漏 | 跨 cut 音频污染 | 每 segment reset/flush/crop，absolute grid marker测试 |
| no-clobber跨文件系统能力差异 | 无法保证目标不被竞态覆盖 | same-dir temp + atomic no-clobber capability；不支持即失败 |
| PyAV第三方调用不可取消 | close慢或挂起 | cooperative checkpoints；重复证据超门槛时评估 subprocess/CLI |
| plan 与 preview节目政策分叉 | 预览和导出不同 | 契约向量共享 expected policy；后续有第二消费者时再提炼 shared program resolver |
| immutable plan 被误解为媒体字节 snapshot | 导出期间替换素材可能混入不同 revision | stat + strict probe observation、每次 reopen与发布前复核；明确不做完整 hash 的剩余风险 |
| 原地改写保持 size/mtime/probe signature | 轻量 observation 可能漏检 | 文档与测试不得声称内容完整性；证据不足时触发 hash/snapshot/lease 新设计 |
| 单机成功被误当发布闭环 | 其他OS/播放器失败 | 多文件/播放器实际导出矩阵；v0.12再处理打包 |

建议 backend replacement triggers：

- 在支持的 `av>=16,<18`/目标 OS 上无法稳定取得 H.264/AAC/MP4 能力；
- PyAV 无法可靠表达 codec/stream time-base rescale、AAC priming 或 trailer/faststart；
- cooperative cancel/close 多次出现不可接受挂起；
- 直接库模式无法满足原子输出或可诊断错误门槛；
- `h264_mf` software mode 无法通过共同输出合规门槛，或正式受控构建/许可/地区性审批无法接受候选 provider。

触发后先做 ADR，不在实现中悄悄切 CLI、硬件 encoder 或其他 codec。

## 15. v0.11.x 实施拆分

### v0.11.1 平台无关 ExportPlan、frame grid 与节目契约

目标：实现 `movix.export` 纯 DTO/plan builder、top-visible + linked original audio segment、CFR/48 kHz grids、错误和语言无关向量。无 PyAV、Qt、worker或文件写入。

完成门槛：两个显式 preset、所有 plan partition、frame/sample counts、VFR target、display intent、gap/video-only/unbound只读与 Project/history不变有确定测试；长期 export plan 契约明确只冻结 Project 语义，并定义 source revision port/observation 输入。

状态：已于 2026-07-16 完成并完成 source revision 契约收尾。实现位于 `movix.export`，长期公开行为见 `docs/export/EXPORT_PLAN_V0_1.md`，语言无关 vectors 位于 `tests/vectors/export_plan/v0_1/`。export 定向共 42 项；全量基线为 632 passed、0 skipped。未接入 PyAV、Qt、真实媒体或输出文件。

### v0.11.2 PyAV offline render、encode/mux 与原子文件

前置：ADR-0002 已接受；v0.11.2 已于2026-07-16获得单独实现授权。实现按门槛先补齐ExportPlan `output_color_contract`纯DTO/API/vectors/测试和长期契约，再消费真实媒体或创建目标临时文件。

目标：

1. 建立薄的、类型化、版本化 `EncoderProfileFamily`/`ProviderVariant`，纯解析完整 `ResolvedEncodingSpec`，并以只接受/拒绝的 `CapabilityReport` 做 preflight；禁止隐式 provider 默认和运行中 fallback。
2. 完成 `libx264` + native AAC + MP4 的 reference backend：strict binding-aware decode、revision revalidation、真实 PTS frame selection、两个画布的 transform/fit/color conversion、phase-correct audio、encode/mux/verify 与 atomic publication。
3. 在当前 Windows 开发环境对 `h264_mf hw_encoding=0` 做非分发 spike；尽可能与 `libx264` 运行共同输出合规测试。若其无法完成基础 open/encode/flush/mux 或共同时间契约，停止并回流战略总对话，不在 job 内切换 provider。
4. 以 2–3 组候选调研 `libx264` 的 rate control/quality、GOP、B-frame、AAC bitrate等参数；`h264_mf` 只有通过基础 open/encode/flush/mux 后才进入同样的 2–3 组比较。矩阵覆盖横/竖屏、25/30/30000/1001、讲话、高运动、屏幕文字、暗场/渐变、静态、hard cut/gap、有声/video-only与奇数时长；记录 capability、文件大小、耗时/实时倍率、峰值内存、SSIM/PSNR或可重复指标、人工伪影、播放器兼容性、A/V同步、帧数和时长。证据完成后固定具体 profile/provider revision，不能静默改同一 revision。

完成门槛：真实 fixtures 覆盖两个画布、25→30/25→50/50→25/VFR→CFR、hard cut/gap/transform/multistream/audio phase/AAC priming/faststart与导出期间媒体替换；错误和取消不发布部分文件；实际 MP4 的 stream table、BT.709 limited颜色标记、PTS、frame count、audio marker 与 duration 通过。v0.11.2 不以正式 wheel/DLL、installer、SBOM、许可证/对应源码材料或法律终审为完成条件。

状态：已于2026-07-16完成，并在提交阻塞复核后补齐流式output verify、audio descriptor增量校验、六阶段取消phase、发布前receipt与轻量视频cadence observation。长期公开行为见`docs/export/EXPORT_BACKEND_V0_1.md`。完整颜色、typed profile/spec/capability、strict source revision、libx264 reference backend、两个可再生成BT.709 fixtures、真实MP4 verify/atomic publish均已实现；Windows `h264_mf hw_encoding=0` 对两个画布及25/30/30000/1001完成基础与共同合同spike。全量自动证据为663 passed、0 skipped。没有新增依赖、修改Core/Project JSON/history或实现Qt/coordinator。

### v0.11.3 ExportCoordinator、Qt入口与阶段验收

状态：已于2026-07-16完成自动实现、V2颜色bugfix、真实导出与Windows交互桌面最终人工验收；v0.11.3与v0.11全阶段最终完成。

目标：实现 job identity、progress/cancel/retry/close、composition root 与最小 Qt UI，完成自动和真实 Windows 导出闭环。

完成门槛：rapid cancel/close无 retained worker/temp；target原子性、Project 语义 snapshot、媒体 revision变化、结构化错误与横/竖屏人工系统播放器验收通过；v0.11 文档最终收尾。

首轮自动证据：新增平台无关`ExportCoordinator`、公开纯state/progress/error/port、`FakeExportBackend`与单worker；PyAV backend按实际video frame/audio sample counts报告进度；formal Qt composition提供无默认方向的横/竖屏选择、MP4路径、overwrite确认、取消/重试、结构化错误和系统播放器入口。20,000-frame状态、rapid start/cancel/close、stale event、Project/history只读、edit/undo/redo snapshot、Qt offscreen和真实backend coordinator均已覆盖。首轮v0.11/export/app/UI定向103 passed；全量685 passed、0 skipped；后续V2证据见20.1节。

最终人工证据：用户在Windows交互桌面确认正式Qt横屏与竖屏导出、bound sync、multistream、video-only、unbound/offline/媒体变化、existing target覆盖确认与取消、取消清理、快速关闭和unbound `media_binding_missing`清单全部通过；系统播放器确认`test1` V2输出无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长和结束行为正常；sync fixture的闪白/提示音、gap与hard cut正确；控制台无影响验收的traceback、线程销毁警告或退出挂起。

不为文件数量机械拆分更多子版本。若 v0.11.2 的 codec/provider证据推翻 ADR，停止并回流，不进入 Qt接入。

### 后续正式构建、安装包与合规发布门槛（原计划分配给 v0.12）

未来用户明确决定发布时的独立阶段负责 Movix-controlled no-GPL/no-nonfree FFmpeg/PyAV build、正式 wheel/DLL/installer、可复现 build recipe/source/patch/configure line/hash/signature、SBOM/binary inventory、license notices与对应源码提供方式、目标系统版本/架构矩阵、安装/卸载/升级/回滚/DLL加载路径，以及正式GPL/LGPL审查和H.264/AAC目标地区法律/发布审批。`h264_mf` 只有在这些证据和真实输出门槛全部满足后才可正式批准；否则必须通过新战略决定替换。Windows、macOS与Linux正式 provider 均在发布阶段按目标平台单独决策，不能自动沿用开发 `libx264` profile。

## 16. 可复制实施提示词

v0.10人工验收以及v0.11.1–v0.11.3全部自动与人工验收均已通过。v0.11.1、ADR-0002和v0.11.2提示词保留作历史实施记录；v0.11已最终完成。v0.12总设计后续已确认，但实现仍需逐段单独授权。

### 16.1 v0.11.1 提示词

~~~text
请为 Movix v2 实现 v0.11.1“平台无关 ExportPlan、frame grid 与节目契约”。

前置门槛：v0.10 已完成人工验收并最终关闭；v0.11 设计已战略确认，v0.11.1 已获得实现授权。若任一门槛未满足，只报告阻塞，不实施。

目标：新增 movix.export 纯 Python 边界，实现两个显式版本化preset（1920×1080横屏、1080×1920竖屏）、immutable ExportPlan/RenderSegment、top-visible video + linked original audio、最大连续 segment、CFR absolute video grid、48 kHz absolute audio grid、gap black/silence、video-only与结构化 plan error；建立长期 export plan 契约和语言无关 JSON vectors。明确plan只冻结Project语义，并定义backend source revision observation所需纯端口/值，不声称冻结媒体字节。

非目标：不接 PyAV encode/decode、Qt、worker、真实文件、临时文件或 codec capability；不修改 Core、Project JSON、Simple Plan、history或依赖。

优先阅读：docs/PROJECT_CONTEXT.md、MOVIX_V2_V0_11_PLAN.md、Core v0.2/API、PROJECT_JSON_V0_2、AUDIO_PLAYBACK_RESOLUTION_V0_1、v0.10计划，以及现有 resolve_video_at、resolve_preview_audio_at、binding/sample-window tests。开始前用 rg 搜索 plan/render/export/resolution/grid helper，不创建 utils.py。

边界与不变量：Core保持无第三方依赖；movix.export依赖core和media公开纯值；复用top-visible和linked original audio语义；Core Stream ID不作物理index；Time/Fraction和半开区间唯一；音频Q_R=ceil、absolute grid与source_time(k)不变；所有API只读，plan不进入Project/history。

交付：公开纯DTO/API与__init__导出、契约文档、tests/vectors/export_plan/v0_1及适配器、单元/向量测试；覆盖两个preset显式选择、25与30000/1001、尾帧pad、hard cut/gap/video-only/linked、多层、transform、VFR target、unbound、source revision observation输入和只读。同步v0.11计划、Context和索引。

验收：定向测试、全量python -m pytest、compileall、git diff --check；不运行Qt或真实导出。不提交Git，除非用户明确要求。完成后回流战略总对话，不能自行开始v0.11.2。
~~~

### 16.2 ADR-0002 提示词（已完成记录）

~~~text
请为 Movix v2 完成 v0.11.2 前置 ADR：“第一代 MP4 export codec/provider 与分发边界”。本任务只修改文档，不实现代码、测试、fixture、Qt或依赖。

当前阶段：v0.10已最终完成，v0.11设计已战略确认，v0.11.1已实现并通过自动验收；ADR纯文档设计与终审可独立推进。优先阅读PROJECT_CONTEXT、v0.11计划、长期export契约、ADR-0001、pyproject与当前PyAV/FFmpeg版本证据，并仅用PyAV/FFmpeg官方资料核对。

必须决策：MP4 + H.264/AVC + AAC-LC；是否接受libx264作为第一代encoder provider；encoder/muxer精确capability preflight；无静默codec fallback；av>=16,<18范围；GPL/FFmpeg构建与未来桌面分发责任；缺失能力、许可不可接受、time-base/AAC timing不稳定时的replacement triggers。ADR不是法律意见，但不得掩盖发布合规门槛。

交付：docs/adr/0002-...，包含Context、Decision、Alternatives、Consequences、Limitations、Replacement triggers和v0.11.2验证义务；同步索引/Context/计划。git diff --check；不跑pytest或实际编码；不提交Git。ADR需战略终审接受后才能授权v0.11.2。
~~~

### 16.3 v0.11.2 提示词

~~~text
请为 Movix v2 实现 v0.11.2“PyAV offline render、H.264/AAC MP4 与原子文件”。

前置门槛：v0.10已最终关闭；v0.11.1已完成；codec/provider ADR已战略接受；v0.11.2已明确授权。若需要新增依赖或改变av>=16,<18，立即停止回流。

目标：先为 ExportPlan 增加固定 SDR BT.709 limited、square-pixel、8-bit 4:2:0 `output_color_contract` 纯 DTO/API/vectors/测试；实现类型化版本化 ProfileFamily/ProviderVariant、纯 ResolvedEncodingSpec 与只接受/拒绝的 capability；随后按 plan 实现严格 binding-aware PyAV decode、source revision复核、真实PTS CFR选择、两个preset的transform/fit/color conversion、连续48k stereo audio、`libx264`/native AAC/faststart MP4 reference backend、verify与atomic publish。在当前Windows环境单独执行`h264_mf hw_encoding=0`非分发spike，无运行中fallback。

非目标：不接正式Qt UI，不做转场/字幕/特效/混音/硬件编码/任意画布/更多preset；不做完整媒体内容哈希；不修改Core、Project JSON、history或产品范围；不构建正式wheel/DLL/installer/SBOM或完成法律审批，这些属于v0.12。

优先阅读：PROJECT_CONTEXT、v0.11计划与长期export契约、ADR-0002、ADR-0001、AUDIO_PLAYBACK_RESOLUTION_V0_1、MEDIA_PROBE_IMPORT_V0_1，以及现有PyAV audio/video binding/phase adapters和fixtures。先rg复用strict selector、phase、atomic save和error helper。

不变量：Stream ID不作container index；physical PTS为真相；上层拥有连续video frame index/PTS和audio sample index；backend不补/丢/插帧；VFR zero-order hold；video/audio绝对grid；resampler PTS重基；linked physical失败不黑/静音降级；spec完整且capability不修改；provider显式且不fallback；ExportPlan只冻结Project语义；媒体revision变化结构化失败且不发布；PyAV对象不越过private backend；失败/取消不改Project/history且不触碰已有成功target；close不强杀第三方调用。

交付：颜色纯契约补充、profile/provider/spec解析、capability manifest、`libx264` reference backend/纯request-result、`h264_mf` software spike记录、source revision observation/revalidation、atomic publisher、可再生成fixtures/README/SHA-256、PyAV与I/O测试、实际MP4结构/颜色/PTS/frame/audio marker验证、文档状态。覆盖两个画布、25→30/25→50/50→25/VFR→CFR、hard cut、gap、EOS、transform、44.1↔48k、fractional phase、AAC priming、multistream、unbound/offline、媒体替换/修改、provider/encoder缺失、disk full、cancel/close，并明确无完整hash及未完成正式分发的剩余风险。

验收：定向和全量pytest、compileall、git diff --check；实际执行PyAV关键测试并报告skip、版本、codec/muxer、耗时/内存。无需正式Qt产品验收。不提交Git。完成后回流，不能自行开始v0.11.3。
~~~

### 16.4 v0.11.3 提示词

~~~text
请为 Movix v2 实现并最终验收 v0.11.3“ExportCoordinator、正式Qt入口与桌面端到端闭环”。

前置：v0.10已最终关闭；v0.11.1/.2及ADR已验收；本任务已获实现授权。

目标：建立平台无关job state/progress/cancel/retry/close和bounded worker；接入正式timeline_viewer composition root；Qt只选择路径、确认overwrite、开始/取消并显示纯state/error；完成Project到系统播放器可播放MP4的第一代桌面闭环。

非目标：不做编码队列、两个已确认preset以外的画布、发布打包、完整恢复UX、移动端、特效/字幕/混音；不改Core、Project JSON、Simple Plan或history；不新增依赖。

优先阅读：PROJECT_CONTEXT、v0.11计划/契约/ADR、v0.10正式Qt composition、session/editing state和现有worker close tests。先rg现有job/generation/progress/dialog/atomic/close能力，避免第二套状态或timer。

不变量：job使用启动时immutable Project语义snapshot，但不声称冻结媒体字节；stale job event无效；GUI thread不做媒体/文件I/O；Qt只明确提交横屏或竖屏preset ID，不猜方向；导出失败不改dirty/history；媒体变化或其他失败不发布target；target只在完整verify后原子发布；关闭不留worker/temp；Qt不解析Project/source/sample/PTS。

交付：coordinator/ports/fakes、Qt最小入口、offscreen测试、错误/取消/overwrite/lifecycle覆盖、自动MP4和真实Windows人工验收记录、Context/索引/计划/ADR最终状态。

验收：v0.11定向测试、全量pytest、compileall、git diff --check，报告所有skip；分别真实导出横屏/竖屏、bound sync、multistream、video-only、unbound/offline、媒体变化、cancel/existing target/close并用外部播放器检查。人工确认前不得把v0.11标记完成或进入v0.12。不执行Git commit，除非用户明确要求。完成后回流战略总对话。
~~~

## 17. 战略总对话已确认的选择与剩余实施门槛

战略总对话已于 2026-07-16 确认：

1. `movix.export` 是新顶级边界，v0.11 不提前建立通用 `movix.render`。
2. 第一代格式包络是 MP4 + H.264/AVC + AAC-LC、8-bit yuv420p、48 kHz stereo。
3. 公开两个显式、版本化 preset：1920×1080 横屏和 1080×1920 竖屏；两者 fit/居中、不 crop、不 stretch。Qt 不自动猜方向，不支持任意/方形画布或专业编码参数。
4. 输出 CFR 等于 Timeline edit rate并采用第 4.2 节 allowlist；不隐式换帧率。
5. `N=ceil(D*F)`；非帧对齐 Timeline 尾部补黑/静音到 `N/F`，扩展小于一帧。
6. VFR/unknown source 按 raw PTS zero-order hold 到 CFR grid。
7. 任一可见 linked audio 则全片一条 AAC、gap/unlinked处 silence；全片无 linked audio 则无 audio stream。
8. encoder/muxer精确 preflight，缺失即失败且无静默 codec fallback。
9. 显式 overwrite intent、同目录 temp、verify 后 atomic replace/no-clobber；不支持安全 no-clobber 的文件系统明确失败。
10. job 使用启动时 immutable Project 语义 snapshot；导出期间编辑不影响当前 job。该 snapshot 不冻结源媒体字节，backend 必须执行第 5.2 节 revision observation/revalidation，并公开无完整内容哈希的剩余风险。
11. v0.11.1/.2/.3 三段实施；v0.10 人工验收曾是任何 v0.11 代码的硬门槛，并已于 2026-07-16 由用户确认满足。
12. ADR-0002 已接受：PyAV direct API；开发/reference 使用显式 `libx264` + native AAC + MP4；当前含 libx264 wheel 不进入正式 Windows 安装包；`h264_mf hw_encoding=0` 是当前单机技术spike通过、但未获正式分发批准的release candidate；provider显式选择且无静默fallback。
13. 编码采用 `ExportPlan + EncoderProfileFamily/ProviderVariant -> ResolvedEncodingSpec -> CapabilityReport/PreparedSession -> ProviderAdapter/backend` 四段式契约。capability 只能接受或拒绝完整 spec。
14. 第一代输出颜色合同固定为 SDR BT.709 primaries/transfer/matrix、limited、square pixel、8-bit 4:2:0；v0.11.2 已补齐纯DTO/vectors/tests/contract并落实显式转换/验证。
15. v0.11.2 负责 reference backend、编码政策/spec、实际输出合规与 `h264_mf` 非分发 spike；受控 build、正式 installer/SBOM/许可证材料、法律/发布审批和最终批准或替换 release candidate 已从原 v0.12 分配延后到未来正式发布阶段。
16. v0.11.3人工验收颜色bugfix新增`STANDARD_H264_SDR_V2`：只对合格HD source的真正UNSPECIFIED字段承担BT.709 limited假设；V1严格政策与两个provider revision均保持不变，假设进入结构化receipt。

ADR-0002长期决策与v0.11.2实施均已完成。v0.11.3与v0.11全阶段已完成Windows交互人工验收并最终关闭。当前h264_mf单机技术验证不代表正式build/installer已存在、跨平台/播放器矩阵或法律审批已完成；这些发布责任延后。v0.12实现仍未授权。

## 18. v0.11.1 实施验收记录

2026-07-16 完成的平台无关范围：

- `movix.export` 只依赖 Core 与 media 公开纯值/API，没有新增依赖；
- 两个显式 versioned preset、immutable plan/source/revision DTO、结构化 plan errors；
- top-visible + linked original audio、最大连续半开 segment、gap black/silence、video-only；
- 25 与 30000/1001 absolute CFR grid、48 kHz absolute audio grid、fractional tail padding；
- 44.1 kHz source ownership、unknown source rate、VFR target、display transform、hard cut 与 unbound preservation；
- backend revision request/context/observation与 canonical comparison API只表达轻量观察；observation time不参与比较，selected stream顺序规范化且重复/缺失被拒绝，不声称内容哈希或媒体 byte snapshot；
- `build_export_plan()` Project 只读与所有公开 DTO immutable。

source revision 收尾新增 canonical signature/comparison、显式 Project directory job context、selected observation规范化与验证。自动证据：export 定向 42 passed；全量 632 passed、0 skipped。`compileall` 与 `git diff --check` 结果随本子版本交付记录。

当时阶段结论：v0.11.1完成时，MP4、PyAV encode/mux、真实文件、worker和Qt均未开始；随后ADR-0002接受并单独授权了v0.11.2。该历史记录不覆盖下方v0.11.2当前验收状态。

## 19. v0.11.2 实施验收记录

2026-07-16完成：

- ExportPlan v0.1增量加入完整`OutputColorContract`，历史v0.11.1状态保持可追溯；
- `EncoderProfileFamily/ProviderVariant`、纯`ResolvedEncodingSpec`、只接受/拒绝的`CapabilityReport`、`VideoFrameDescriptor/AudioBlockDescriptor`与`ExecutionPolicy`；
- libx264 reference v1固定CRF20/fast、2秒GOP、2 B-frame、High/Level 4.2、scene-cut disabled、AAC-LC 128 kb/s；
- strict binding/source revision、真实PTS CFR选择、Core transform、fit/pad、显式BT.709 limited、v0.10 audio phase、bounded A/V交错、flush/verify/faststart与atomic replace/no-clobber；
- output video/audio流式decode验证、audio descriptor常量状态校验、`PyAVSourceRevisionObserver`视频`UNKNOWN/None`及其canonical signature参与；
- CC0 `export_bt709_multistream.mp4`和`export_bt709_vfr.mp4`及generator/README/SHA-256；
- 25→30、25→50、50→25、VFR→CFR、两个画布、hard cut/gap、44.1→48k、fractional phase、AAC tail、video-only、multistream、unbound/offline/color、媒体变化、六个phase的cancel、disk/permission模拟、verify/publish失败、existing target与replace、发布后无额外I/O；
- Windows h264_mf software对两个画布、25/30/30000/1001基础probe，以及quality50/70/90真实输出比较；candidate v1固定quality70，仍非正式分发批准。

验收：export/media定向155 passed；全量663 passed、0 skipped；`compileall`与`git diff --check`通过，真实PyAV/libx264/h264_mf测试实际执行。依赖仍为`av>=16,<18`，未修改Core、Project JSON、Simple Plan、history、Qt或依赖。pytest进程退出码为0，但当前Windows环境在测试总结后仍输出pytest临时目录清理`PermissionError`，不计为测试失败，也不声称已修复该环境问题。详细环境、参数、耗时/内存、输出合同和风险见`docs/export/EXPORT_BACKEND_V0_1.md`。

阶段结论（当时）：v0.11.2完成时，v0.11.3 ExportCoordinator/Qt入口尚未开始且未获授权。v0.11.3后续已另行授权并完成自动实现，当前状态见下节。

## 20. v0.11.3 实施与最终验收记录

2026-07-16完成自动范围：

- `movix.export`新增不可变`ExportState/ExportProgress/ExportError`、`ExportBackendPort/ExportCallbacks`、唯一job identity、单active job、单bounded worker、stale过滤、cancel/retry/close与公开fake；
- v0.11.2 PyAV backend新增六阶段observation及按实际video frame/audio sample累计的确定性progress callback，不改变profile/provider revision；
- retry复用同一immutable plan/spec并生成新job identity；start之后的edit/undo/redo/save不改变正在导出的Project语义；
- `ExportPanel/QtExportController`只提交显式横/竖屏preset、MP4 path与确认后的replace intent，轮询纯state并映射结构化错误；completed目标可按用户点击交给系统播放器；
- `examples/timeline_viewer.py`首轮composition显式组装profile/provider、Project目录context、export worker和close顺序；V2 bugfix后正式profile更新为`STANDARD_H264_SDR_V2`，provider仍为`LIBX264_REFERENCE_V1`；app未导入PyAV/PySide6，Qt未读取Project或解析source/sample/PTS/codec；
- cancel/backend failure不改变Project/history/dirty，existing target/no-clobber/replace仍由既有atomic backend守护；rapid lifecycle无retained Future、thread或fake job；
- 新增长期契约`docs/export/EXPORT_COORDINATION_V0_1.md`并登记索引。

首轮自动验收：v0.11/export/app/UI定向103 passed；全量685 passed、0 skipped。V2颜色bugfix完成后基线为705 passed、0 skipped，详见20.1节。pytest进程退出码为0，但测试总结后仍出现既有Windows临时目录清理`PermissionError`，不计为测试失败，也不声称已修复该环境问题。

阶段结论（首轮自动实现）：v0.11.3自动实现完成后进入Windows交互人工验收。人工验收发现严格V1颜色政策拒绝自有未标记低分辨率fixture与常见未标记HD真实素材；战略总对话随后授权V2受限假设bugfix。修复和重新人工确认前不得把v0.11标记完成或进入v0.12。

### 20.1 人工验收颜色政策 bugfix（最终完成）

战略授权新增`STANDARD_H264_SDR_V2(profile_revision=2)`，颜色政策归属`EncoderProfileFamily`并进入`ResolvedEncodingSpec/ExportReceipt`；V1严格政策保持不变，既有两个provider revision不变。V2只可对8-bit 4:2:0、明确SAR 1:1、至少1280×720（允许横竖互换）的素材，将缺失的primaries/transfer/matrix/range显式补作BT.709 limited；任何已声明字段必须相容。明确full range、BT.2020/P3/其他广色域、PQ/HLG/HDR、10/12-bit、4:2:2/4:4:4/RGB、非方形像素与未声明颜色的SD/低分辨率继续拒绝。

`SourceColorObservation`必须区分`UNSPECIFIED/TARGET/CONFLICTING`，成功假设必须以结构化`assumed_bt709_limited`进入receipt/诊断。自有160×96 sync fixture应重新生成并显式标记BT.709 limited；另增可再生成无标记1280×720短fixture。用户本机`E:\projects\movix-test\test1.mp4`只作真实回归，不进入Git。

实现与证据：

- `SourceColorPolicy`已移入`EncoderProfileFamily`；V1为严格声明，V2为受限HD假设，完整policy进入`ResolvedEncodingSpec`并可从`ExportReceipt.source_color_policy`读取；
- observation保留五项`UNSPECIFIED/TARGET/CONFLICTING`状态和四个原始FFmpeg整数；V2只补真正缺失字段，任一冲突、full/PQ/BT.2020、高位深、非4:2:0/RGB、非方形像素或未标记SD均拒绝；
- `ExportReceipt.color_assumptions`以`SourceColorAssumption(code="assumed_bt709_limited", ...)`结构化记录source identity、字段、宽高；
- `STANDARD_H264_SDR_V1`、`LIBX264_REFERENCE_V1`、`H264_MF_SOFTWARE_CANDIDATE_V1`保持原revision/参数；正式Qt composition只把profile family切到V2；OutputColorContract、preset、ExportPlan与Project JSON未改；
- 自有160×96 sync fixture已重新生成并显式写入BT.709 limited，SHA-256更新；新增2帧1280×720无颜色标记fixture及生成脚本/SHA；
- V1继续拒绝无标记HD；V2接受全部/部分缺失，逐项冲突和包络外输入拒绝且不发布；libx264/h264_mf均实际完成V2无标记HD共同合同；
- 完整sync Project真实导出750帧且assumption为空；不入Git的`test1.mp4`真实导出315帧H.264/AAC，receipt记录四字段假设并重新打开验证为BT.709 limited、首PTS 0、faststart；
- 全量705 passed、0 skipped；v0.11/export/app/UI定向124 passed；PySide6、PyAV、libx264与h264_mf相关测试均实际执行；`python -m compileall -q src tests examples`与`git diff --check`通过。pytest退出码0，仍有既有Windows临时目录清理`PermissionError`。

2026-07-16 Windows交互桌面最终人工验收结论：

- `test1-movix-v0113-v2.mp4`无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长和结束行为正常；
- sync fixture的闪白/提示音、gap与hard cut正确；
- 正式Qt UI横屏与竖屏、bound sync、multistream、video-only、unbound/offline和媒体变化清单全部通过；竖屏采用完整fit与black padding，不crop、不stretch；
- existing target取消覆盖与确认覆盖、取消不留目标/temp、快速开始/取消/关闭均通过；
- unbound工程明确显示`media_binding_missing`；控制台无影响验收的traceback、线程销毁警告或退出挂起。

阶段结论：v0.11.3与v0.11全阶段最终验收完成。source revision仍无完整内容哈希；当前预览尚不模拟所选导出画布，画布感知预览已进入后续v0.12产品UX边界。libx264仍只用于development/reference，h264_mf仍只是单机非分发candidate；正式build、installer、SBOM、许可证与法律/发布审批已延后到未来发布阶段。v0.12总设计已确认，实现仍未授权。
