# Movix PyAV Export Backend v0.1 契约

## 1. 状态与范围

- 契约版本：`movix.export_backend.v0.1`
- 历史实现阶段：Movix v2 v0.11.2；source color profile V2于v0.11.3人工验收bugfix补充
- 历史状态：backend与V2 bugfix已于2026-07-16通过自动、真实PyAV编码与Windows交互桌面最终验收；v0.11.3及v0.11全阶段最终完成
- 当前状态：backend、Program Canvas与Workspace产品composition已经存在；当前产品writer/schema为`movix.project.v0.6`。v0.4-only Media Admission reset已经**Accepted**，001C3已完成Export的唯一owner batch-only admission接线，001D2完整自动门及001D4正式`movix`入口人工复验均已通过；它不改变backend/profile/provider/receipt契约，完整artifact与正式发布门仍属于后续产品发布范围。
- Python 公共入口：`movix.export`
- 架构决策：[Accepted ADR-0002](../adr/0002-desktop-export-codec-provider-and-distribution.md)

本契约固定第一代离线MP4 reference backend的纯策略、输入时间、颜色、capability、source revision、编码/mux、验证与原子发布行为。v0.11.2是同步、协作取消的bounded pipeline；Movix自有decoded frame/audio block/descriptor/验证状态不随输出时长线性累计，但不把该证据扩大为第三方FFmpeg muxer内部或整个进程RSS的严格常量上限。v0.11.3接入公开job/Qt并在人工验收bugfix中增加profile V2；两个provider revision、编码参数和`OutputColorContract`没有改变。该段是历史时点说明：当时实施没有修改旧Project JSON；当前产品Project writer/schema已经是 [`movix.project.v0.6`](../formats/PROJECT_JSON_V0_6.md)，且当前`ExportPlan`的精确raster来自`ProgramSettings.canvas`。job行为见[`EXPORT_COORDINATION_V0_1.md`](EXPORT_COORDINATION_V0_1.md)。

> 2026-07-17阶段重划：本文backend公开行为与证据保持不变。受控build、wheel/DLL、installer、SBOM、notices、对应源码、平台矩阵和法律/发布审批已从v0.12延后到用户决定正式发布时的独立阶段；ADR-0002的门槛继续有效。本次同步不批准当前wheel、libx264或h264_mf正式分发，不改变profile/provider revision、receipt、颜色、时间或原子输出契约。

backend只消费启动时已经冻结的不可变`ExportBackendRequest`：`ExportPlan`、resolved spec、source context、`LocalFileObservation` target与execution policy。它不持有或修改Project、Sequence、ProgramSettings/Canvas、history、ProjectSession、Workspace或Qt；不会从当前标签重读或重建节目真相。PyAV/FFmpeg对象、frame、PCM、packet、container与file handle只存在于private `_pyav_backend.py`生命周期。

v0.4-only Media Admission不向backend增加兼容或baseline职责：只有最终Export READY后才允许构造并提交`ExportBackendRequest`。backend的source revision复核只保护单次job，不能建立Project expected baseline；`unverified`首次消费是否READY由上游admission根据fresh完整证据决定，backend不得回读Project、尝试legacy/opaque输入或fallback。

## 2. 四段式编码边界

```text
ExportPlan
    + EncoderProfileFamily / explicit ProviderVariant
        ↓ resolve_encoding_spec()：纯函数
ResolvedEncodingSpec
        ↓ inspect_pyav_capability()：只接受或拒绝
CapabilityReport / private prepared context
        ↓
export_with_pyav() / private PyAV backend
```

### 2.1 ExportPlan

`ExportPlan`继续是该job的成片语义真相，包含一个从启动时Program Canvas冻结的精确raster、精确CFR、duration、frame/sample counts、节目partition和`OutputColorContract`。历史两个landscape/portrait preset ID仍是交付族标识及v0.11.1基础raster，但当前plan builder会以精确Program Canvas宽高替换基础尺寸；backend不拥有第二Canvas，也不按preset、source、窗口或provider改写尺寸。非方形像素或奇数尺寸在plan层以`export_preset_unsupported`拒绝，不能进入backend fallback。`ExportPlan`不包含provider、CRF、FFmpeg options、runtime capability、设备或文件handle。

### 2.2 Profile family 与 provider variant

第一代固定：

```text
profile_family   = movix.standard-h264-sdr
profile_revision = 1（严格声明）或 2（受限HD未声明假设）

reference provider_id       = ffmpeg.libx264
reference provider_revision = 1

Windows candidate provider_id       = ffmpeg.h264_mf
Windows candidate provider_revision = 1
```

`source_color_policy`归属`EncoderProfileFamily`：V1为`REQUIRE_DECLARED_SUPPORTED_SDR`，V2为`ASSUME_UNSPECIFIED_HD_BT709_LIMITED`。V1 只接受全部声明为 BT.709 limited 的源，或由持久用户解释显式 confirm 的缺失字段。V2 在同一确认路径之外，另外把 [Color Contract §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 的**唯一默认解释**实现为可审计决定：8-bit、4:2:0、coded 栅格 ≥1280×720（横竖互换）、且只有缺失（无 conflict/unsupported）时，未声明字段作为 `SourceColorDecision.assumed_fields` 被 BT.709 limited 补齐，并在 `ExportReceipt.color_assumptions` 写入 `code=assumed_bt709_limited`、字段列表、Asset/Stream 身份与栅格。除该条件外的缺失字段仍需显式 confirm。policy 是类型化不可变值，不公开无约束 FFmpeg options 字典。显式 provider 失败只返回结构化错误；同一 job 不切换 provider、codec、pixel format、硬件或 CLI。

当前Workspace产品构造点唯一显式使用：

```text
STANDARD_H264_SDR_V2 + LIBX264_REFERENCE_V1
```

这是development/reference组合，不是正式发布批准。`H264_MF_SOFTWARE_CANDIDATE_V1`仍只保留为技术candidate；产品调用链没有provider fallback或feature flag。

### 2.3 ResolvedEncodingSpec

纯 resolver 完整确定 provider identity、encoder、画布、精确 time base、输入 pixel/sample format、`source_color_policy`、颜色转换、rate control、GOP、B-frame、profile/level、scene-cut、AAC-LC/bitrate、MP4/faststart、timestamp 与 metadata policy。capability 不参与填充或修改 spec。

spec 不进入 Project JSON、Simple Plan、history 或 dirty；它原样进入 `ExportBackendRequest` 与 `ExportReceipt`，使输出可追溯到 profile/provider revision。

### 2.4 CapabilityReport

`inspect_pyav_capability()` 先检查 exact encoder format、native AAC、MP4 muxer与required filters，再在系统临时目录执行 exact-canvas 最小 encoder open/encode/flush/mux/reopen probe。该 probe 在读取正式源媒体和创建目标 sibling temp 前完成。

report 只返回 supported，或 issues + provider/PyAV/FFmpeg identity；不修改 spec，也不 fallback。

## 3. 完整输出颜色合同

`OutputColorContract` 已在 v0.11.2 补入 ExportPlan v0.1：

```text
dynamic range       = SDR
primaries           = BT.709
transfer            = BT.709
matrix              = BT.709
range               = limited
sample aspect ratio = 1:1
bit depth           = 8
chroma subsampling  = 4:2:0
```

四个概念保持独立：

- `output_color_contract`：ExportPlan 成片语义；
- `SourceColorObservation`：真实 decoded frame/stream metadata；
- `ColorConversionPolicy.EXPLICIT_BT709_LIMITED`：backend 明确转换；
- `encoder_input_pixel_format`：libx264 为 `yuv420p`，h264_mf 为 `nv12`。

`STANDARD_H264_SDR_V1(profile_revision=1)`执行严格颜色政策：primaries、transfer、matrix、range要么全部明确为BT.709 limited，要么其中缺失的字段全部由该Asset/Stream的持久`VideoColorInterpretation`在该媒体revision上显式confirm。`STANDARD_H264_SDR_V2(profile_revision=2)`在此基础上额外接受 §4.3 默认解释覆盖的缺失字段并把它写进 receipt assumption；该 assumption 不冒充用户确认，`origin=confirmed` 的持久解释优先。冲突、不支持、未知、旧revision或绑定不匹配一律返回`export_source_color_unsupported`。

`SourceColorObservation`以`UNSPECIFIED/TARGET/CONFLICTING`三态保存dynamic-range派生、primaries、transfer、matrix与range，并保留原始FFmpeg整数值；不得再把缺失和明确冲突都压成`None`。缺失字段的确认必须满足：

- 确认来自`origin=confirmed`的持久解释，且`confirmed_fields`覆盖当前每个UNSPECIFIED字段；
- 解释的Asset/Stream与render source一致，`source_size_bytes`/`source_modified_time_ns`与当前媒体revision一致；否则在render前以typed color失败拒绝；
- decoded source仍须为8-bit 4:2:0，source PAR在`1/16`–`16`；这些物理envelope条件不可由确认覆盖。

任一明确full range、BT.2020/P3/其他广色域、PQ/HLG/其他HDR transfer、10/12-bit、4:2:2/4:4:4/RGB或超出`1/16`–`16`的source PAR继续结构化拒绝。source PAR是物理源事实，不覆盖Program Canvas：当前profile仍只接受square-pixel Program Canvas（非1:1 Canvas PAR在plan层以`export_preset_unsupported`拒绝），因此anamorphic parity只覆盖source侧。FFmpeg把unknown/BT.709/BT.2020/P3、PQ/HLG和limited/full表达为不同值；Movix先分类再决策，不能依赖filter/provider默认值。

admission成功后不再产生`assumed_bt709_limited`；`ExportReceipt.color_assumptions`恒为空。`receipt.source_color_policy`仍从完整spec公开，但不能作为覆盖用户确认的授权。通过政策检查后，backend仍显式指定input/output BT.709 limited并验证输出metadata。

## 4. 固定 provider revision 1

### 4.1 libx264 reference v1

```text
encoder              = libx264
input pixel format   = yuv420p
rate control         = CRF 20
preset               = fast
H.264 profile        = high
level                = 4.2
GOP                  = ceil(2 seconds × exact output rate)
max B-frames         = 2
scene cut            = disabled
AAC encoder/profile  = native aac / LC
AAC input            = fltp, stereo, 48 kHz
AAC bitrate          = 128000
MP4                   = ordinary, non-fragmented, faststart
metadata             = minimal deterministic Movix profile/provider identity
```

### 4.2 h264_mf software candidate v1

```text
encoder              = h264_mf
hw_encoding          = 0
input pixel format   = nv12
rate control         = quality
quality              = 70
GOP                  = ceil(2 seconds × exact output rate)
max B-frames         = 0
level / scene cut    = DERIVE_AND_VALIDATE
AAC / MP4            = 与 reference profile 相同外部合同
```

`DERIVE_AND_VALIDATE` 是显式政策，不允许 capability 填写 spec；backend 接受 provider 的受限派生结果并通过重新打开的共同输出合同验证。该 candidate 已通过当前 Windows 开发机的基础技术 spike，但仍不是正式分发 provider，详见 ADR-0002。

## 5. Canonical 输入与时间

### 5.1 视频

公共 `VideoFrameDescriptor` 只包含：

```text
frame_index = 0, 1, 2, ...
pts         = frame_index
duration    = 1 tick
time_base   = frame_rate.denominator / frame_rate.numerator
```

第一帧 PTS=0，后续严格单调。`resolve_export_video_frame()` 决定每一输出 frame 的 Timeline/source target。private source session 按 bound physical stream 的真实 frame PTS 做 zero-order hold；25→30、25→50、50→25 和 VFR→CFR 均不使用 average-rate 索引。provider 不补、丢、插帧或重新解释 Timeline。

display pipeline 固定为 Core mirror/rotation → fit → 居中 black pad → explicit BT.709 limited conversion → provider input format，不 crop、不 stretch。

### 5.2 音频

公共 `AudioBlockDescriptor` 只包含 `start_sample/sample_count`。所有 block 在 absolute 48 kHz stereo grid 上从 0 连续、无重叠、无空洞；最后一块可短于 AAC frame size。backend只保存当前连续性cursor与累计count，每个block产生时增量校验，不保留随Timeline时长线性增长的descriptor序列。

content chunk 经共享`movix.media.audio_mix`执行：每项有声contribution复用 v0.10 `decode_audio_with_pyav()`解码为headroom-preserving归一化float32（strict binding、physical first PTS、presentation-offset验证、44.1/48 kHz resample、fractional Timeline phase重基、absolute output crop），再在absolute grid上按冻结的 Element+Track dB 增益与源声道意图执行 float64 求和并在最终转换时saturate到Int16。gap、unlinked 与 CFR tail padding写 stereo Int16 zero。编码前只把 bounded Int16 interleaved block转换为 spec 的 `fltp`；不改变逻辑 sample index。

AAC priming/end padding不由 packet count推断。临时 MP4重新 decode 后要求第一有效 audio PTS=0、frame PTS落在48 kHz grid且连续，decoded tail相对逻辑 count为 `0..1024` samples；超界结构化失败。

## 6. Source revision 与 strict binding

`PyAVSourceRevisionObserver(job_id)`：

- 相对 URI 只相对 `SourceRevisionContext.project_directory`；缺失时返回 `relative_media_uri_without_project`，不使用 cwd；
- 绝对 path/file URI无需 Project目录；
- canonical path、file identity、size、mtime与selected stream signature进入观察；observation time不参与比较；
- Core Stream ID从不当作container index；复用 `select_bound_pyav_stream()` 严格检查global index、kind与可选format ID；
- 当前observer不执行视频cadence完整扫描，和`CadenceProbeMode.NONE`策略一致：每条selected video明确记录`VideoFrameRateMode.UNKNOWN`与`frame_rate=None`；两字段进入canonical selected-stream signature，不使用header average/base/guessed rate推断；
- 每个source在preflight建立baseline，在首次消费、每次reopen和publish前复核；变化返回`media_changed_during_export`。
- 观察不要求全片 cadence：provisional 源的 plan 只有精确 source time，backend 以“首 presentation
  time + source time”为目标按真实 PTS 选择拥有该时刻的帧。

### 6.1 消费区间验证（2026-11-07 交付）

导出准入只证明与本次任务相关的当前事实（quick index + 持久 Stream 事实 + capability/颜色/LUT/目标），
不扫描整段素材。被实际消费的区间由同一 backend 在渲染时证明：

- 帧选择是纯真实 PTS zero-order hold：目标时刻由最后一条 `pts <= target` 的帧承担，合法 VFR 间隔因此
  不会被判成缺帧；已证明 cadence 的源仍按 nearest-frame 贴合到帧网格，未证明 cadence 的源直接用精确
  source time，`source_frame` 保持 `None`。
- 解码器到达 EOF 后，只允许继续复用**可证明**的最后区间：最后帧自身的 presentation interval 与已批准
  的声明 stream duration 共同给出边界（取更保守者，另加一个 stream time base tick 的量化容差）。需求
  超出该边界返回 `export_source_eof_early`（`render` phase），不再无限重复最后一帧掩盖提前 EOF。
- **“未知帧时长”的闭合定义**：只有严格为正的 `frame.duration × frame.time_base` 才构成末帧
  presentation interval 证据。缺失（`None`）、PyAV 未提供时的默认 `0`、其他非正值或不可解析值一律
  视为“未提供帧时长”，绝不能当作零长度区间收紧边界（否则合法的尾部采样会被误判为提前 EOF）；
  此时边界只由已批准的声明 stream duration 给出。两者都无法证明结束时，只承认末帧自身 PTS，
  超出的保持仍以 `export_source_eof_early` 拒绝。
- 消费区间内的解码失败、缺失 PTS/time base、非单调 PTS、文件缺失或 revision 变化、非空 binding 不符，
  以及同一 source 的帧几何/像素格式/颜色信号在区间内发生变化（`export_source_attribute_changed`）
  都是 typed 失败。
- 音频侧维持既有 bounded window 语义：每个 block 只 seek 到“窗口起点减 preroll”、“窗口终点加 preroll”，
  不足量时由共享 native 解码返回 `media_resample_output_short`，不会用静音或重复样本补足；未使用区间
  因此不会被完整解码。
- 任一类失败都走既有失败路径：保留 typed error/phase/publication cleanup report，清理 sibling temp，
  不发布残缺成品；成功路径仍是“写 temp → 完整输出验证 → source revision 复核 → fsync → 原子发布”。

不做完整内容哈希，因此保留同size/mtime/stream signature原地改写可能漏检的v0.11.1风险。

### 6.2 Render 期的 source revision 复核节奏（2026-11-13 交付）

§6 的“每个 source 在首次消费、每次 reopen 和 publish 前复核”在实现上分为两种成本不同的复核。
两者的**消费检查点**是同一个：每个真正消费了该物理源的输出 video frame（逐帧，且与是否复用既有解码
session 无关）与每个 audio block；一个检查点内同一物理源只复核一次，与该 block 里有几个该源的
Element 无关。`BLACK` 且无任何 layer 的输出帧不消费源，因此不是该源的检查点。

- **轻量事实复核（每个检查点）**：由 `PyAVSourceRevisionObserver.observe_file_facts` 做一次 canonical
  path 解析 + 一次 stat，比对 `file_identity`、
  `size_bytes`、`modified_time_ns`；任一不同即以 `media_changed_during_export` 失败。被替换、截断、
  追加或 touch 的源在下一个检查点失败，不再需要为 100 ms 音频块重新打开一次容器。
- **整文件 stream observation（每个 source 的容器级检查点）**：打开容器并逐 selected stream 观察
  header 事实。它在“距该源上一次容器级 observation 已达到 `2.0 s`”的**第一个检查点**执行，并在
  `PUBLISH` 前无条件重跑一次。

`2.0 s` 是检查点上的**复核间隔**，不是阻塞操作的墙钟期限：单个渲染步若本身很慢（4K 解码、flush），
不会被中途打断，因此两次容器级 observation 的实际间距可以大于该值；该保证只声明“在检查点上按此间隔
补做”。

**检测边界（与 §6 的 revision 模型一致，不是内容哈希）**：

- stat 事实的变化在下一次检查点被发现；
- 容器 stream 事实（stream 布局、time base、时长、cadence 模式/值、display transform、coded 尺寸、
  PAR、采样率、声道数）的变化在下一次容器级检查点被发现，且一定在发布前被发现；
- **同 size、同 mtime、同 file identity 且 selected stream 事实不变的原地内容改写不可检测**——这与
  拆分前的 per-block observation 相同，是本契约既有的漏检边界，不因本轮节奏调整而新增或扩大。

失败语义不变：任一复核失败仍走 §8 的失败路径——typed error/phase/publication cleanup report、清理
sibling temp、**不发布任何成品**；成功路径仍是“写 temp → 完整输出验证 → source revision 复核 → fsync
→ 原子发布”。原始 per-block 实现的成本与拆分理由（1 GB / 7227 帧素材上单次 observation 约 45–70 ms，
10 blocks/s × 2 个贡献使复核成本与渲染本身同量级）见
[`MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md` §20](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#20-重开与导出真实工程对照2026-11-13-交付)。

## 7. Pipeline、取消和内存边界

v0.11.2 在调用线程执行一个同步 pipeline，不建立公开worker/job状态机。视频最多保留当前/下一source frame与一个converted output frame；音频按`ExecutionPolicy.audio_block_frames`切块，默认4,800 samples。A/V按absolute presentation time交错提交，不让muxer等待整条stream。发布前的MP4验证也逐个decode并只保留count、前一PTS、首帧颜色字段和audio cursor，不`list()`整条video/audio输出。

当前支持的执行政策固定为一个调用线程、两个前瞻值、sibling temp；其他worker/queue/temp目录组合明确拒绝。取消在resolve/preflight、逐frame、逐audio block、flush、verify和publish边界协作检查；内部取消只负责携带实际`ExportPhase`，离开backend前统一转换为公开`ExportBackendError(CANCELLED)`，不得泄漏private异常。不强杀第三方调用。失败/取消清理本job temp，不发布target。

## 8. 原子文件策略

1. preflight provider、source revision、target intent；
2. 目标规范路径不得等于冻结 plan 中任一输入媒体规范路径（含 symlink 解析与平台路径大小写语义）；否则 `export_target_invalid`、`reason=target_is_source_media`，Start/Retry 在 worker 提交前拒绝，backend 同样复核，不能以覆盖确认授权替换输入媒体。源路径无法解析时 typed 拒绝（`source_path_unresolvable`）。随后 exclusive reserve同目录随机sibling `.<target>.movix-<job>-<uuid>.tmp.mp4`；
3. encode/mux/flush/close；
4. 重新打开验证完整输出；
5. publish前再次复核全部source revision；
6. temp `fsync`，读取temp size并构造完整receipt；
7. 最后一次publish取消检查；publication只接受`ExportBackendRequest.target_observation`这一个确认基线，并在发布前复核它是否仍匹配当前目标；
8. 已有目标仅在显式确认的 observation 仍匹配且为 regular file 时覆盖：提交前与 publication 紧邻的最后复查发现变化时返回 `export_target_stale`；未变化时以同目录 temp 调用 `os.replace` 原子替换。最后复查与替换之间存在已由用户接受的外部竞争窗口，不承诺条件替换/CAS。新目标继续使用 no-clobber primitive（Windows 同文件系统 rename；其他平台 hard-link 后 unlink temp），不升级为无条件 replace。publication 成功后不再 stat/open 目标或清理已被 rename 消耗的 temp，不做 rollback。

`movix.core.LocalFileObservation`是唯一、平台无关、无I/O的纯观察值，表达canonical absolute path、existence/file type、device/file id、size与mtime/ctime。`movix.export`是唯一从真实文件系统捕获（`observe_local_file`）、比较（`local_file_stale_reason`、`local_file_publication_issue`、`local_file_matches_current`）、判定stale reason与overwrite authorization、并执行publication/cleanup的owner；它不使用`ReplaceFileW`交换/恢复；已有 regular target 按 EDL-REQ-028 在最后复查后执行常规 `os.replace`，明确保留竞争窗口。`ExportBackendRequest`只携带该观察值，`replace_existing`已从请求与命令payload删除，存在性由observation推导。

捕获失败是Export-owned结构化失败，不是missing：`observe_local_file`的`resolve`/`stat`遇到OSError（如PermissionError）时抛出`ExportTargetObservationError`（`code=export_target_unobservable`，携带准确path与diagnostics），不构造缺少metadata的existing值，也不放宽Core。该失败沿同一Start/Retry命令路径（确认时payload携带准确`unobservable_path`）由runtime映射为稳定`CommandOwnerError`；不创建job/worker/temp，目标与Project不变，权限恢复后可重新尝试。

2026-10-18 覆盖政策已按用户明确选择与 `EDL-REQ-028` 更新：常规原子覆盖替代已有目标全平台 fail-closed。这不提供条件替换/CAS；显式确认、冻结 observation、Start/Retry 复查与发布前复查均保留。所有检测到的 stale、非 regular target、权限/文件系统错误仍 typed 失败；不引入 capture/tombstone/backup/restore 路线。Windows 替换原语的能力边界见 [ReplaceFileW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew) 与 [FILE_RENAME_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_rename_info)，普通原子替换不是对冻结身份的比较交换。

`LocalFilePublicationIssue` 只表达已检测的 stale 原因；旧 `OVERWRITE_UNSUPPORTED` 成员已删除，unchanged existing 返回 `None`。非 regular target 由 backend/runtime 返回 `export_target_invalid`；`export_atomic_publish_unsupported` 仅用于真实文件系统无法执行所需发布操作，不再因目标存在直接返回。

observation不哈希内容：同size且恢复时间戳的原地改写仍不可检测。权限、disk full、validation、source变化、取消或atomic capability失败仍不得把未验证temp冒充成功target。Windows不虚报directory fsync；正式分发所需的完整durability/installer矩阵留待未来独立发布阶段。

### 8.1 typed publication/cleanup report

`movix.export`公开`ExportPublicationReport`、`ExportArtifact`、`ExportArtifactKind`与`ExportCleanupCode`。成功覆盖的 `target_preserved=False` 表示旧目标被授权替换，成功新建仍为 True；失败/取消/stale 的 True 表示未改动既有目标。report固定包含canonical `target_path`、`target_preserved`、`temporary_cleaned`、`unpublished_output_path`与存留artifact元组；`ExportArtifact`记录artifact kind（temporary output / publication sibling / displaced，仅真实存在时出现）、精确绝对path、是否cleaned与失败时的稳定cleanup code。cleanup失败不再被吞掉：成功发布后的非关键cleanup失败保留成功receipt并把typed报告放入`ExportReceipt.publication`；失败/取消/stale时`ExportBackendError.publication`携带同一typed状态，coordinator原样转换为`ExportError.publication`，正式`ExportPanel`从typed字段渲染稳定文案与准确残留路径，不解析message或diagnostics。

意外（非`ExportBackendError`）后端异常在临时输出已创建后发生时，backend先形成typed cleanup报告并把原始异常与报告一起交给coordinator；coordinator转换为`export_backend_unexpected`时保留该报告且不泄漏原始诊断到公开error；`KeyboardInterrupt`/`SystemExit`不被转换为普通业务错误。方案A的no-clobber正常路径不产生displaced artifact。

## 9. OutputValidationReport

临时文件发布前必须以流式decode验证，不得保留全部decoded video/audio frame：

- top-level MP4 atoms合法、`moov`早于`mdat`、无`moof`；
- 恰好一条H.264 video，按plan有零或一条AAC-LC audio；
- exact canvas、frame count、first PTS=0、严格CFR presentation grid；
- decoded `yuv420p`/`nv12`为8-bit 4:2:0，BT.709 primaries/transfer/matrix、limited、SAR 1:1；
- 48 kHz stereo、audio sample grid连续、priming/end padding在门槛内；
- video-only没有伪造audio stream。

receipt保存完整spec、baseline revisions、validation、输出bytes、wall-clock耗时和bounded buffer峰值估计；这些都在atomic publication前准备完成，且不写回Project/history。

## 10. 稳定错误与阶段

内部阶段固定为 `RESOLVE/PREFLIGHT/RENDER/FLUSH/VERIFY/PUBLISH`。任一阶段的协作取消均返回公开`ExportBackendErrorCode.CANCELLED`并保留触发检查的真实phase；private取消异常不得越过backend入口。其他`ExportBackendError`同样以稳定code、phase、path/entity/details为上层真相；PyAV/FFmpeg文本只进入diagnostics。

错误覆盖profile/provider/color、binding/offline/revision、encoder/muxer/filter、open/options、timestamp/count、decode/resample/encode/mux、消费区间 EOF/属性变化、validation、target/disk/permission/target-stale/atomic publish与cancelled。不得解析英文message或用black/silence掩盖bound content失败。

## 11. Fixture、spike与证据

新增CC0可再生成fixtures：

- `export_bt709_multistream.mp4`：25/50 fps BT.709 video + 44.1/48 kHz stereo audio，四个物理global indexes；
- `export_bt709_vfr.mp4`：显式非均匀真实PTS。

生成脚本、README、许可说明与SHA-256均在`tests/fixtures/media/`。

2026-07-16 current-machine spike：Windows 11 `10.0.26200`、AMD Ryzen 5 5600X 6C/12T、Python 3.13.14、PyAV 17.1.0、FFmpeg 8.1.1。required encoders/muxer/filters实际可用。

libx264用320×180/180×320、25/30/30000/1001、1.2秒合成talking-head gradient proxy、高运动checker、screen-detail lines、暗场gradient、静态、tone覆盖候选：

| candidate | output bytes范围 | encode realtime范围 | Python tracked peak | RGB round-trip PSNR范围 |
| --- | ---: | ---: | ---: | ---: |
| CRF18/medium/AAC160k | 56,998–60,557 | 6.30–6.53× | 216–416 KB | 25.56–26.56 dB |
| CRF20/medium/AAC128k | 49,411–54,035 | 6.61–6.92× | 196–416 KB | 25.62–26.45 dB |
| CRF20/fast/AAC128k | 49,739–53,759 | 6.52–6.91× | 196–416 KB | 25.99–26.45 dB |
| CRF23/medium/AAC96k | 40,830–44,541 | 6.56–7.01× | 196–416 KB | 25.65–26.66 dB |

RGB round-trip指标受colorspace conversion主导，只作可重复回归证据，不宣称感知质量绝对值。v1选择CRF20/fast/AAC128k，在CRF18体积成本与CRF23压缩风险之间保守取中；benchmark不进入普通CI。

真实backend 1秒1920×1080、25fps、44.1→48k reference样例：0.325秒、58,397 bytes、25 frames、48,000逻辑samples、AAC tail 128、buffer峰值约3.11 MB，全部output验证通过。

`h264_mf hw_encoding=0` exact-canvas probe在1920×1080与1080×1920、25/30/30000/1001全部通过。quality 50/70/90的10-frame真实MP4比较均通过共同合同；横屏文件65,744/66,354/69,198 bytes，竖屏65,776/65,938/67,230 bytes，耗时约0.196–0.230秒。candidate v1固定quality 70；正式build、Windows矩阵、system-player与发布/法律审批仍须在未来独立发布阶段完成。

自动证据：export/media定向`155 passed`；全量`663 passed、0 skipped`。常量状态测试覆盖20,000个decoded video frame、20,000个decoded audio frame和100,000个audio descriptor；六个backend phase的取消、verify/publish失败、发布后无I/O、旧目标保护和job temp清理均有回归。真实PyAV/libx264/h264_mf/MP4测试均实际执行。

> 2026-10-20 起上述 V2 "未确认 assumption" 路径已被 Color admission 收紧：Profile 不再授权未确认缺失字段，Export 对缺失颜色在用户 Confirm 前 typed 拒绝，确认后按持久解释放行。以下为历史证据，仅保留当时行为记录。

v0.11.3颜色bugfix证据：全量`705 passed、0 skipped`。V1继续拒绝无标记HD；V2接受全部/部分缺失的合格HD字段，逐项拒绝明确full/BT.2020/PQ、10-bit、4:2:2、RGB、非方形像素与未标记SD；冲突失败不发布target。`export_unspecified_hd_720p.mp4`由脚本生成并让四个颜色字段保持unspecified，libx264 v1与h264_mf software candidate v1均实际通过V2共同输出合同，provider revision未升级。重新生成的160×96 sync fixture显式声明BT.709 limited，完整30秒Project真实导出750帧且assumption为空。用户本机未入Git的2560×1440 H.264/AAC `test1.mp4`完整导出315帧，receipt记录四字段`assumed_bt709_limited`，输出重新打开验证为1920×1080 H.264/AAC、BT.709 limited、首PTS 0、faststart。

同一最终基线中PySide6、PyAV、libx264与h264_mf相关测试均实际执行。2026-07-16 Windows系统播放器人工验收确认：`test1` V2输出无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长与结束行为正常；sync fixture的闪白/提示音、gap和hard cut正确；横屏与竖屏输出均通过，竖屏采用完整fit与black padding，不crop、不stretch。

## 12. 限制与下一阶段

- `test1`已提供一次真实素材的本机系统播放器主观颜色/A/V验收，但不等同获许可、多内容、多机器的广泛感知质量与兼容性矩阵。
- 当前只证明本机h264_mf基础技术合同，不证明正式Windows build、installer或跨Windows版本/播放器兼容。
- AAC tail门槛已验证当前FFmpeg组合；跨允许版本仍需CI/发布矩阵。
- 常量状态回归只约束Movix持有的decoded frame/audio descriptor/验证对象；尚无覆盖任意长真实MP4与不同FFmpeg构建的进程RSS上限证据。
- 无完整source内容哈希；无directory-fsync portability保证；无subprocess强取消。
- v0.11.3公开coordinator/worker/progress/Qt入口与Windows人工验收是历史证据；当前Workspace job/lifecycle行为见[`EXPORT_COORDINATION_V0_1.md`](EXPORT_COORDINATION_V0_1.md)。Program Canvas多层视频现已由`RenderSegment`的有序`video_layers`与`movix.media`唯一共享compositor（`compose_program_canvas_layers`）合成：Export backend在PyAV decode后调用该共享入口得到Canvas RGB24，再转yuv420p/BT.709 limited编码，不再用filtergraph做合成；[Effects Contract §6–§8](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)拥有精确像素阶段。非1:1 Program Canvas PAR仍在plan层拒绝；Preview与Export共消费同一compositor，跨端只在“相同归一化RGB24输入→相同Canvas RGB24”阶段承诺一致（颜色归一化本批不统一）。
- backend只执行冻结`ExportPlan`的可选video与有序audio contributions，并在音频侧调用共享`movix.media` mixer；完整Program Semantic Evaluation/mix/effects/titles/captions/color与完整Product preflight/媒体恢复面仍未完成，不能由真实MP4成功推断完整Export / Delivery Product完成。
- overwrite 已支持常规原子覆盖：确认时冻结 `LocalFileObservation`，Start/Retry 及发布前复查；检测到 stale 时保留目标并拒绝，确认且未变化的 regular file 通过同目录 temp 原子替换。新目标保持 no-clobber，无法观察仍 `export_target_unobservable`；cleanup 与意外异常保留 typed report。最后复查与替换的竞争窗口按 `EDL-REQ-028` 明确接受，不能声明 CAS 或全平台物理验证已完成。
- 当前libx264仍只用于development/reference；h264_mf仍只是当前单机非分发candidate。按ADR-0002，受控build、wheel/DLL/installer、SBOM、notices、对应源码、Windows矩阵和正式法律/发布审批是正式分发硬门禁；两者均未获正式发布批准。
