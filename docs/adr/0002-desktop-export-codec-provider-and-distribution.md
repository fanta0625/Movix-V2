# ADR-0002：桌面 MP4 导出的 codec provider、编码策略与分发边界

- 状态：Accepted
- 日期：2026-07-16
- 战略终审日期：2026-07-16
- 实施授权：v0.11.2与v0.11.3均已实现并于2026-07-16完成最终验收；Accepted本身不授权v0.12实现
- 适用范围：Movix v2 第一代桌面产品的 v0.11 最小硬切 MP4 导出、开发/reference backend，以及未来正式分发门槛
- 相关文档：`docs/architecture/MOVIX_V2_V0_11_PLAN.md`、`docs/export/EXPORT_PLAN_V0_1.md`、`docs/export/EXPORT_COORDINATION_V0_1.md`、`docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md`

> 2026-07-17阶段重划：本文原先将受控build、installer、SBOM和法律/发布审批分配给v0.12。用户已明确v0.12不发布产品；这些义务及验证门槛本身保持不变，但统一延后到用户明确决定发布时的独立阶段。下文出现的“v0.12 release”保留为历史责任分配，不再是当前v0.12完成条件。

## Context

v0.11.1 已固定平台无关 `ExportPlan`、top-visible + linked original audio、绝对 CFR/48 kHz grids、source revision observation 与两个显式 1080p 横/竖屏 preset。v0.11.2 随后通过 PyAV/FFmpeg 落实 decode、display transform、scale/color conversion、audio resample、H.264/AAC encode 与 MP4 mux，并保持以下分离：

1. Project/Timeline 决定的成片语义；
2. Movix 版本化的编码产品政策与显式 provider variant；
3. 单次 job 的完整执行规格；
4. 当前机器只负责接受或拒绝该规格的 capability，以及私有 backend 调用。

还必须区分开发环境能发现 provider、v0.11.2 用什么建立 reference backend，以及 v0.12 正式安装包实际分发哪些 PyAV/FFmpeg/provider binaries。不能把某台开发机可用、PyPI wheel 可安装或系统 codec 名称可枚举，写成正式发布保证。

PyAV 是 FFmpeg libraries 的 Python binding。PyAV 官方说明 PyPI wheels 会链接 FFmpeg，也允许使用自行构建的 FFmpeg；PyAV 本身采用 BSD-3-Clause，但这不替代对随 wheel 分发的 FFmpeg 与 external codec libraries 的审计：

- [PyAV official repository / installation](https://github.com/PyAV-Org/PyAV#installation)
- [PyAV license](https://pyav.org/docs/stable/development/license.html)

FFmpeg 大部分代码为 LGPL 2.1+；启用 GPL components 或把 libx264 等 GPL library 组合进 FFmpeg 时，FFmpeg build 进入 GPL。FFmpeg 官方列出动态链接、对应源码、build configuration与notice等合规事项，并明确把libx264列为GPL external library：

- [FFmpeg License and Legal Considerations](https://ffmpeg.org/legal.html)
- [FFmpeg source license and external libraries](https://ffmpeg.org/doxygen/trunk/md_LICENSE.html)
- [FFmpeg x264 build/licensing note](https://ffmpeg.org/general.html#x264)
- [VideoLAN x264 licensing](https://www.videolan.org/developers/x264.html)

本 ADR 不是法律意见。GPL/LGPL解释、动态链接、EULA、对应源码提供方式，以及H.264/AAC在目标分发地区的专利责任，必须由发布主体的合规/法律责任人正式审查。系统codec或开源实现都不自动证明Movix已取得全部地区性权利：

- [Via LA AVC/H.264 licensing program](https://via-la.com/licensing-programs/avc-h-264/)

### 当前开发环境证据

2026-07-16 在当前 Windows 开发机执行只读 PyAV capability inspection：

| 项目 | 当前观察 |
| --- | --- |
| OS / Python | Windows 11 `10.0.26200` / Python 3.13.14 |
| PyAV | 17.1.0；`av.ffmpeg_version_info == 8.1.1` |
| FFmpeg libraries | libavutil 60.26.101、libavcodec 62.28.101、libavformat 62.12.101、libavdevice 62.3.101、libavfilter 11.14.101、libswscale 9.5.101、libswresample 6.3.101 |
| H.264 encoders discoverable | `libx264`、`h264_mf`、`h264_nvenc`、`h264_qsv`、`h264_amf` |
| H.264 encoder absent | `libopenh264` |
| AAC | native `aac`；`fltp`；包含48 kHz |
| container | writable `mp4`/MOV-family muxer |
| required filters | `scale`、`format`、`hflip`、`transpose`、`pad`、`aresample`、`aformat`可发现 |
| wheel payload | `av.libs`包含FFmpeg DLL与单独libx264 DLL；wheel metadata只证明PyAV本身BSD-3-Clause，不是完整分发provenance |

`libx264` 当前报告支持 `yuv420p`；`h264_mf` 当前报告支持 `yuv420p`、`nv12`与`d3d11`。FFmpeg与Microsoft官方文档证明 Media Foundation wrapper/encoder存在，但名称可发现不证明两个画布、PTS、AAC priming、faststart和播放器兼容性已经通过：

- [FFmpeg MediaFoundation encoders](https://ffmpeg.org/ffmpeg-codecs.html#MediaFoundation)
- [Microsoft Media Foundation H.264 encoder](https://learn.microsoft.com/en-us/windows/win32/medfound/h-264-video-encoder)

## Decision

### 1. Provider、API 与分发分层

v0.11.2 使用 PyAV direct library API。开发/reference backend 显式使用：

```text
H.264 provider    = libx264
audio encoder     = FFmpeg native aac（AAC-LC）
container muxer   = FFmpeg mp4
```

当前携带libx264 DLL的PyAV wheel只允许开发和自动测试，不进入第一代正式Windows安装包。保持仓库依赖范围：

```text
av>=16.0,<18.0
```

第一代 Windows release candidate 是 Movix-controlled no-GPL/no-nonfree FFmpeg/PyAV build 加：

```text
provider    = h264_mf
hw_encoding = 0
```

`h264_mf`只是release candidate：v0.11.2 已在当前 Windows 开发机完成非分发真实编码验证，但它不是法律或发布批准的artifact。正式Windows build、wheel/DLL、installer、SBOM和法律审批属于v0.12，不是v0.11.2完成门槛。

provider只能由显式、版本化的 build/job profile选择；同一job运行期间禁止静默fallback。OpenH264、NVENC/QSV/AMF等硬件provider和ffmpeg CLI只是replacement candidates。选择另一provider必须创建新job并生成新的执行规格，不能在失败job内部切换。

macOS/Linux正式export provider以后单独决策，不得自动使用development libx264 profile。本决定不改变未来移动端媒体栈。

FFmpeg native AAC、MP4 muxer、required filters、PyAV与FFmpeg libraries属于同一个 capability/build/distribution责任范围。使用Windows系统codec不等于自动解决H.264/AAC地区性专利责任。

### 2. 四段式编码契约

```text
ExportPlan
    成片语义
        +
EncoderProfileFamily / ProviderVariant
    Movix 产品政策与 provider 版本化策略
        ↓ 纯解析
ResolvedEncodingSpec
    本次导出的最终执行真相
        ↓ capability 只接受或拒绝
CapabilityReport / PreparedSession
        ↓
ProviderAdapter + private backend
    映射并调用 PyAV / FFmpeg
```

该结构保持轻量：不建立plugin system、动态provider发现、公开provider SDK、通用render framework、复杂DI container或`movix.render`。

#### 2.1 ExportPlan

`ExportPlan`继续是成片语义真相，至少描述：

- width/height与square-pixel画布；
- exact frame rate、duration、video frame count；
- video codec family、audio codec family；
- audio sample rate、channel layout、audio sample count；
- 固定的输出颜色合同。

`ExportPlan`不得包含provider选择、`libx264`/`h264_mf`私有参数、CRF、FFmpeg AVOptions字典、runtime capability、hardware device、worker、buffer或file handle。

历史 v0.11.1 完成时的`ExportPlan v0.1`尚未拥有完整颜色DTO，不得追溯声称当时已经实现。v0.11.2 已先以纯Python API、vectors、tests和`EXPORT_PLAN_V0_1.md`增量补齐颜色合同，再实现真实backend输出；该增量没有修改Core、Project JSON、Simple Plan或history。

#### 2.2 EncoderProfileFamily / ProviderVariant

`EncoderProfileFamily`是Movix内置、不可变、版本化的产品政策；`ProviderVariant`是同一产品目标到特定provider的版本化映射。必须至少区分：

```text
profile_family
profile_revision
provider_id
provider_revision
```

首个概念identity：

```text
profile_family   = movix.standard-h264-sdr
profile_revision = 1（严格声明）或 2（受限HD未声明颜色假设）

provider_id       = ffmpeg.libx264  或 ffmpeg.h264_mf
provider_revision = 1
```

`source_color_policy`归属`EncoderProfileFamily`并进入`ResolvedEncodingSpec/ExportReceipt`，不归属provider。V1保留`REQUIRE_DECLARED_SUPPORTED_SDR`且不追溯改变。V2使用`ASSUME_UNSPECIFIED_HD_BT709_LIMITED`：仅对8-bit 4:2:0、明确SAR 1:1、至少1280×720（横竖可互换），且primaries/transfer/matrix/range已声明字段全部与BT.709 limited相容的source，补齐真正UNSPECIFIED的字段。成功必须以结构化`assumed_bt709_limited`写入receipt。

V2继续拒绝明确full range、BT.2020/P3/其他广色域、PQ/HLG/其他HDR transfer、10/12-bit、4:2:2/4:4:4/RGB、非方形像素与未声明颜色的SD/低分辨率素材。`SourceColorObservation`必须保留`UNSPECIFIED/TARGET/CONFLICTING`三态及原始FFmpeg值，不能把明确冲突压成缺失。BT.709输出合同、preset、ExportPlan、Project JSON与两个provider variant/revision均不改变；这只是经战略授权的profile family政策升级，不需要新ADR。

共同profile family表达相同外部输出目标；provider variant可使用不同rate-control与私有参数，不要求参数等价。明确禁止建立 `libx264 CRF 20 == h264_mf quality 70` 之类跨provider等价假设。

policy必须类型化表达rate-control、quality/bitrate、GOP、B-frame、H.264 profile/level、scene-cut、encoder input pixel format、AAC、mux与metadata政策；不得把无约束 `dict[str, str]` 或AVOptions字典作为公共政策真相。

#### 2.3 ResolvedEncodingSpec

每次导出必须通过纯解析：

```text
ExportPlan + EncoderProfileFamily + explicit ProviderVariant
    -> immutable ResolvedEncodingSpec
```

当前机器capability不得参与填充或修改spec。`ResolvedEncodingSpec`至少完整确定：

- profile family/revision与provider ID/revision；
- exact video encoder name、width/height、frame rate与video time base；
- encoder input pixel format与输出颜色合同；
- rate-control mode及全部参数；
- GOP size或明确推导结果、B-frame、H.264 profile、level policy、scene-cut；
- audio encoder、AAC-LC、48 kHz stereo、encoder input sample format、audio bitrate；
- MP4 muxer、faststart、stream time-base/timescale、timestamp origin与negative timestamp政策；
- metadata政策。

所有影响输出结果的字段必须有确定值，或使用类型化 `DERIVE_AND_VALIDATE` 政策；不得用“未设置所以交给provider默认”作为决定。spec可以包含`libx264`、`h264_mf`、`nv12`、`yuv420p`等执行值。

`ResolvedEncodingSpec`不进入Project JSON、Simple Plan、editing history，也不改变dirty。它必须进入`ExportJob`、`ExportReceipt`或结构化诊断记录，用于解释同一工程在不同Movix/profile/provider revision下结果为何变化。

#### 2.4 CapabilityReport / PreparedSession

capability只负责接受或拒绝完整spec：

```text
ResolvedEncodingSpec -> CapabilityReport(supported)
ResolvedEncodingSpec -> CapabilityReport(unsupported + stable reasons)
```

它可以报告unsupported field、provider/muxer/filter缺失、context open失败、format不兼容和可供UI展示的其他provider信息，但不得自动换provider、pixel format、bitrate/quality，不得启用hardware、启动CLI或输出无声文件。

static inspection与最小encoder open/round-trip probe必须在消费正式源媒体和创建目标temp之前完成；不能只依赖名称枚举。成功后才建立持有PyAV/FFmpeg对象的私有`PreparedSession`。

#### 2.5 ProviderAdapter + backend

provider adapter只把已解析spec映射到PyAV/FFmpeg API。PyAV `Container`、`CodecContext`、`FilterGraph`、frame/packet、PCM和file handle保持backend私有，不进入公共DTO。首版只有两个内置variant，不建立动态provider目录；等两个provider出现稳定重复后，再评估私有`_providers/`。

### 3. 第一代输出颜色合同

v0.11.2开始时新增到`ExportPlan`的固定`output_color_contract`为：

```text
dynamic range       = SDR
color primaries     = BT.709
transfer            = BT.709
matrix              = BT.709
range               = limited
sample aspect ratio = 1:1
bit depth           = 8
chroma subsampling  = 4:2:0
```

必须区分：

- `output_color_contract`：属于`ExportPlan`；
- `source_color_observation`：v0.11.2真实probe/decode观察；
- `color_conversion`：`ResolvedEncodingSpec`中的明确转换政策；
- `encoder_input_pixel_format`：provider variant执行输入，例如libx264的`yuv420p`或h264_mf的`nv12`。

`nv12`与`yuv420p`是不同内存布局，但可服务同一输出颜色合同。backend/filter必须显式完成转换并写正确输出metadata；不得依赖FFmpeg/provider默认猜测。

V1只接受能够被证明归一化到目标的受支持SDR source observation。source primaries/transfer/matrix/range缺失、未知、矛盾或属于HDR/unsupported color时必须由类型化政策明确拒绝并返回稳定错误；v0.11.2不得临时加入无记录的FFmpeg默认。人工验收后，真实素材所需的“缺失metadata时显式假定BT.709”已先回流战略总对话，并以本ADR 2.2节所述V2版本化政策和tests实施；这不改写V1。

### 4. Canonical视频帧与音频输入合同

#### 视频

```text
frame_index = 0, 1, 2, ...
PTS         = frame_index
time_base   = frame_rate.denominator / frame_rate.numerator
duration    = 1 tick
first PTS   = 0
PTS         strictly increasing
```

每个输出帧由Movix Timeline/render scheduler产生。backend不得自行补帧、丢帧、插帧或改变输出frame rate，只能执行spec明确的time-base换算。`25→30`、`25→50`、`50→25`与`VFR→CFR`选择由上层根据真实source PTS、Core conform和ExportPlan CFR grid完成；provider不得重新解释Timeline时间。

公共纯描述符可以表达`VideoFrameDescriptor(frame_index, pts, duration)`，但不得持有`av.VideoFrame`、QImage或其他可变payload。实际图像留在私有backend。

#### 音频

```text
start_sample is continuous
sample_count is a non-negative integer
adjacent blocks do not overlap
adjacent blocks have no hole
absolute Timeline grid = 48 kHz stereo
```

音频时间以absolute sample index表达，不使用float秒。最后一个逻辑block可以短于AAC encoder frame size；AAC priming/end padding由encoder/muxer表达并通过重新decode验证。backend不得改变逻辑音频起点、插入未授权gap或重新决定A/V同步。

公共纯描述符可以表达`AudioBlockDescriptor(start_sample, sample_count)`，但不得持有可变AudioBuffer/PyAV AudioFrame。

第一代不把RGBA固定为长期公共render格式：上层拥有frame index、PTS、sample index与节目语义；私有PyAV backend执行decode、display transform、scale、color conversion和encoder input conversion。`ResolvedEncodingSpec`记录实际输入格式；`fltp`等audio encoder input同样必须明确。

### 5. EncodingSpec 与 ExecutionPolicy

影响最终媒体结果的字段进入`ResolvedEncodingSpec`。只影响执行性能/资源的字段进入`ExecutionPolicy`，例如worker/thread数量、thread model、queue depth、memory pool、temporary directory、GPU/device identity和internal chunk size。

`ExecutionPolicy`通常不触发profile revision；若证据证明某字段改变可观察输出，则必须迁入spec并升级profile/provider revision。`h264_mf hw_encoding=0`会改变provider行为，因此属于`ProviderVariant/ResolvedEncodingSpec`，不是普通ExecutionPolicy。

### 6. 内部参数由v0.11.2 spike固化

本ADR不拍脑袋固定libx264 CRF/preset、h264_mf quality/VBR、video bitrate、GOP秒数、B-frame、scene-cut或AAC bitrate。v0.11.2开始时必须先做小型真实编码spike：`libx264`至少比较2–3组候选；`h264_mf`先通过基础open/encode/flush/mux门槛，通过后再比较至少2–3组候选。覆盖：

- 横屏/竖屏；25、30、30000/1001代表rate；
- 真人讲话、高运动、屏幕文字/细节、暗场/渐变、静态画面；
- hard cut/gap、有声/video-only与奇数时长。

记录encoder open/flush/mux、文件大小、耗时/实时倍率、峰值内存、provider/environment、可重复SSIM/PSNR或等价基础指标、人工块状/模糊/色偏/黑位/运动伪影、系统播放器兼容性、A/V sync、frame count和duration。

spike完成后才把具体参数写入profile/provider revision、长期backend契约和解析/输出合规测试。同一revision不得静默改参数。benchmark只在profile固化或升级时运行，不是普通CI每次必跑。

### 7. Capability与错误边界

不建立第二套公开job状态机。v0.11.2可以有内部/诊断`ExportPhase`：`RESOLVE`、`PREFLIGHT`、`RENDER`、`FLUSH`、`VERIFY`、`PUBLISH`；v0.11.3继续拥有公开`ExportStatus`、progress、cancel、retry与close。

现有`ExportPlanErrorCode`继续描述纯plan错误。backend稳定错误层优先复用v0.11既有code，再补齐profile/provider/color/timestamp/output validation所需语义，至少覆盖：

```text
profile_not_found
provider_unavailable
provider_unsupported_plan
invalid_color_contract
encoder_open_failed
option_rejected
timestamp_violation
frame_count_mismatch
muxer_write_failed
output_validation_failed
media_changed_during_export
export_cancelled
```

不得机械创建同义重复code。PyAV/FFmpeg文本只进入diagnostics/cause，上层不解析英文message。

### 8. v0.11.2 与 v0.12 责任边界

v0.11.2负责：

- 先补齐纯output color contract、profile/provider/spec/capability与frame/audio descriptors；
- 完成libx264 reference backend；
- 实现PyAV decode、transform、scale/color conversion、resample、H.264/AAC encode、MP4 mux、verify和atomic publication；
- 每个job产生完整`ResolvedEncodingSpec`、capability manifest与结构化错误；
- 在当前Windows开发环境对`h264_mf hw_encoding=0`做非分发技术spike；
- 尽可能让libx264与h264_mf运行同一输出合规测试；
- 验证`25→30`、`25→50`、`50→25`、`VFR→CFR`真实PTS选择、两个画布、hard cut、gap、video-only、linked A/V、display transform、audio phase、AAC priming与faststart；
- h264_mf基础open/encode/flush/mux或共同时间契约失败时停止并回流，不运行时fallback。

v0.12负责正式发布：

- Movix-controlled no-GPL/no-nonfree FFmpeg/PyAV build、wheel/DLL和Windows installer；
- build recipe、source、patch、configure line、hash、签名、SBOM与binary inventory；
- license notice、对应源码提供方式、下载/EULA/安装包合规材料；
- 目标Windows版本/架构矩阵，安装/卸载/升级/回滚与DLL load path；
- 正式GPL/LGPL审查与H.264/AAC目标地区法律/发布审批；
- 正式批准或替换h264_mf release candidate。

完整受控release artifact、SBOM、installer与法律终审不是v0.11.2完成条件，但全部是v0.12正式发布硬门槛。

### 9. 文件与模块边界

v0.11.2 保持在现有 `movix.export` 边界内，优先扩展职责明确的文件：

```text
planning.py       既有 ExportPlan 构造
models.py         公开纯 DTO
errors.py         plan/backend 稳定错误
revision.py       既有 source revision 纯契约
profiles.py       类型化 profile family / provider variant
resolving.py      纯 ResolvedEncodingSpec 解析
validation.py     纯输入/spec/output 验证
_pyav_backend.py  私有 PyAV/FFmpeg 执行边界
```

这只是职责边界，不要求为文件数量机械拆分。不得建立 `movix.render`、plugin system、动态 provider 发现、公开 provider SDK、复杂 DI container，也不得创建含义模糊的 `contracts.py`、`utils.py`、`helpers.py` 或 `common.py`。等至少两个 provider 出现真实、稳定、重复的私有实现后，再评估 `_providers/` 目录。

## Alternatives considered

### 当前PyAV wheel + libx264正式分发

拒绝。当前wheel适合development/reference，因为libx264 software encode可重复；但payload含libx264 DLL，FFmpeg官方说明这使FFmpeg build进入GPL。当前没有与Movix产品license、source offering、installer/EULA和地区专利责任匹配的正式批准。

### OpenH264 / libopenh264

保留为replacement candidate。FFmpeg需要build时显式启用libopenh264，当前wheel没有。Cisco OpenH264 source为BSD-2-Clause，但Cisco代付条件只适用于Cisco binary，并要求separate download、用户控制与完整notice。它不是隐藏fallback：

- [FFmpeg libopenh264](https://ffmpeg.org/ffmpeg-codecs.html#libopenh264)
- [Cisco OpenH264 FAQ](https://www.openh264.org/faq.html)
- [Cisco OpenH264 binary license](https://www.openh264.org/BINARY_LICENSE.txt)

### Windows Media Foundation `h264_mf`

接受为Windows release candidate，不是已批准provider。优势是Windows提供provider，正式FFmpeg build不必携带libx264。风险是OS/MFT版本差异、software性能、profile/packet/time-base、color与PyAV wrapper行为尚需spike。v0.11固定`hw_encoding=0`；hardware不作fallback。

### NVENC/QSV/AMF等hardware provider

不选。GPU/driver/session、surface/pixel format、质量和错误矩阵超出v0.11；仅能发现wrapper不证明runtime可用。

### 独立ffmpeg CLI

不选。它不能消除binary/license责任，反而新增executable定位、escaping、stderr parsing、进程取消、source reopen与第二套PTS/filter配置。只在replacement trigger后重新ADR。

### 暂缓backend

v0.11.2 已获得单独授权并完成；其 h264_mf spike 没有推翻共同契约。若后续平台证据推翻当前结果，仍必须停止并回流，不得用development artifact冒充release build。

## Consequences

正向后果：

- `ExportPlan`、产品policy、job执行spec、machine capability与backend对象职责清晰；
- libx264可建立reference baseline，又不会自动进入正式安装包；
- h264_mf风险在v0.11.2技术spike暴露，发行工程/法律门槛留在v0.12；
- provider差异由同一输出合同约束，不进入Project/JSON/history；
- native AAC、MP4、filters与FFmpeg libraries没有审计缺口。

代价：

- v0.11.2先做纯颜色/profile/spec契约，再做backend，工作量高于直接拼AVOptions；
- 两个provider不要求bitstream/参数等价，但需共同合规测试与profile spike；
- 正式Windows分发仍需受控build、installer与法律审批；
- macOS/Linux正式export延后。

## Distribution responsibilities

### v0.11.2 engineering

负责reference backend、typed profiles、resolved spec、capability/preflight、time/color/audio不变量、结构化错误、同一conformance suite、真实MP4 verify与Project/history只读。

### v0.12 release engineering

负责build recipe/source/patch/toolchain、artifact/hash/signature、SBOM/DLL inventory、reproducibility、Windows矩阵、installer lifecycle、安全更新与对应源码交付。

### Compliance/legal owner

负责正式解释和批准PyAV notice、FFmpeg LGPL/GPL状态、动态链接/替换/reverse-engineering条款、对应源码/build instructions、external library notices，以及H.264/AAC目标地区专利/许可。该责任不能由ADR、测试或Microsoft/Cisco网页替代。

### Product/release owner

负责目标Windows版本/架构、渠道和地区，以及是否批准h264_mf candidate。新平台、hardware、online codec download或provider变化必须重新决策。

## Verification obligations

### v0.11.2

1. 纯解析测试证明`ExportPlan + family + variant -> ResolvedEncodingSpec`完整、确定且capability不改变spec；
2. libx264 reference与h264_mf spike记录profile/provider revision、PyAV/FFmpeg identity和environment；
3. capability用actual context open与最小round-trip接受/拒绝spec，不只枚举名称；
4. 实际MP4验证container、H.264、可选AAC-LC、分辨率、rate/count/duration、8-bit 4:2:0 BT.709 limited、SAR 1:1、48 kHz stereo、首帧PTS 0、严格video PTS、连续audio grid、hard cut/gap、priming/end padding与尾部误差；
5. 两provider不要求binary相同，但尽可能运行同一合规suite；
6. 两个画布、代表rates、真实PTS cadence conversion、VFR、transform、phase、video-only、media revision、atomic publish和错误原子性有证据；
7. spike固化每个provider revision的具体rate-control/GOP/B-frame/profile/level/scene-cut/AAC/mux/metadata参数；
8. h264_mf失败不fallback，触发回流；
9. 不修改依赖范围，不实施Qt正式入口或installer。

### v0.12 release

1. 受控no-GPL/no-nonfree PyAV/FFmpeg artifact与完整build provenance；
2. wheel/DLL/installer hashes、signatures、SBOM、inventory、source/patch/configure/build instructions；
3. 目标Windows安装、升级、卸载、回滚、DLL load、安全更新和系统播放器矩阵；
4. 正式GPL/LGPL、notices、对应源码与H.264/AAC地区性法律/发布审批；
5. 正式批准h264_mf，或触发新ADR选择replacement。

## v0.11.2 implementation evidence（2026-07-16）

- `OutputColorContract`、typed profile/provider、纯 `ResolvedEncodingSpec`、只接受/拒绝的 `CapabilityReport` 与 canonical frame/audio descriptors 已实现；
- libx264 reference v1 固定 CRF20、fast、2秒GOP、2 B-frame、High/Level 4.2、scene-cut disabled、AAC-LC 128 kb/s；
- private PyAV backend 已实现 strict binding、保守`UNKNOWN/None`视频cadence revision observation、真实PTS CFR选择、display/color conversion、phase-correct 48 kHz audio、H.264/AAC/faststart MP4、流式验证、六阶段取消映射与发布前receipt/原子发布；
- `h264_mf hw_encoding=0` 在当前 Windows/PyAV 17.1.0/FFmpeg 8.1.1 环境，对两个画布及25/30/30000/1001完成exact-canvas open/encode/flush/mux/reopen；quality 50/70/90真实输出均通过共同合同，candidate revision 1固定quality 70；
- 自动证据为export/media定向155 passed、全量663 passed、0 skipped；真实libx264/h264_mf编码测试均实际执行；
- 没有改变`av>=16,<18`，没有新增依赖，也没有构建正式wheel/DLL/installer/SBOM或执行法律审批。

详细参数、输出验证和剩余风险见`docs/export/EXPORT_BACKEND_V0_1.md`。这些证据补充ADR，不改变Accepted决策正文和v0.12责任。

## Limitations

- 当前开发机已证明h264_mf software基础open/encode/flush/mux/reopen与共同输出合同，但这只是单机非分发技术证据，不等于正式批准或Windows兼容矩阵。
- 完整颜色DTO、typed profile、ResolvedEncodingSpec与libx264 reference backend已在v0.11.2实现；长期行为见`docs/export/EXPORT_BACKEND_V0_1.md`。
- 当前没有受控Windows FFmpeg/PyAV build、installer、SBOM或正式法律审批；这些属于v0.12。
- Windows system provider减少随包携带libx264需求，但不构成H.264/AAC专利无责任声明。
- development libx264与h264_mf不承诺质量、速度、bitrate或packet ordering相同。
- source revision仍是轻量observation，没有完整媒体内容哈希，保留原地改写漏检风险。
- 决定不覆盖macOS/Linux正式export、hardware、移动端或cloud render。

## Replacement triggers

以下任一情况触发停止并回流/新ADR，不静默fallback：

1. libx264 reference无法满足v0.11输出/时序合同；
2. h264_mf software在当前spike无法基础open/encode/flush/mux，或无法通过共同time/color/output contract；
3. 两provider差异迫使改写ExportPlan、absolute grids、MP4/H.264/AAC格式或已确认产品合同；
4. native AAC priming/padding、MP4 time-base/faststart无法可靠表达/验证；
5. required filter、swscale/swresample或muxer在允许范围不可固定；
6. v0.12无法构建/固定no-GPL/no-nonfree Windows artifact或提供provenance/SBOM/source/notices；
7. 正式法律/合规不接受FFmpeg处理、Media Foundation使用方式或H.264/AAC地区责任；
8. 产品要求macOS/Linux、hardware或online codec download；
9. PyAV/FFmpeg更新使profile不可维持；
10. 需要改变`av>=16,<18`、引入OpenH264/CLI/new package或接受libx264正式分发。

## Accepted 的含义

Accepted表示战略总对话已经接受：

- development/reference libx264与正式Windows发行分层；
- 薄的版本化`EncoderProfileFamily/ProviderVariant`策略层；
- `ResolvedEncodingSpec`作为单次job执行真相；
- capability只接受/拒绝完整spec；
- `h264_mf hw_encoding=0`作为Windows release candidate；
- 当前libx264-enabled wheel不进入正式安装包；
- 无静默fallback；
- 本ADR所述v0.11.2/v0.12责任边界。

Accepted不表示：

- h264_mf已经跨Windows版本/架构/播放器验证或正式批准；
- 正式Windows PyAV/FFmpeg build、wheel/DLL或installer已经存在；
- GPL/LGPL或H.264/AAC地区审批已经完成；
- v0.11.2的实现自动授权后续阶段；v0.11.3曾由战略总对话另行授权并已完成，v0.12实现仍未授权。

v0.11.2与v0.11.3实施证据已回流本ADR。人工验收颜色bugfix新增`STANDARD_H264_SDR_V2(profile_revision=2)`：只对合格HD source真正缺失的颜色字段显式承担BT.709 limited假设，V1与两个provider revision保持不变，假设进入结构化receipt。最终自动证据为705 passed、0 skipped，PySide6、PyAV、libx264与h264_mf相关测试均实际执行；显式标记sync fixture、无标记HD fixture与不入Git的`test1.mp4`均完成真实导出。2026-07-16 Windows人工验收确认`test1`无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长和结束行为正常；正式Qt横/竖屏、覆盖确认、取消清理、快速关闭与结构化unbound错误均通过。v0.11.3与v0.11全阶段最终完成。libx264仍仅为development/reference，h264_mf仍为当前单机非分发candidate；正式build、installer、SBOM、许可证与法律/发布审批延后到未来正式发布阶段。当前v0.12只做桌面产品UI、工程生命周期与错误恢复。

## Official references

- ITU-R [Recommendation BT.709](https://www.itu.int/rec/R-REC-BT.709/en)
- FFmpeg [color metadata/range/filter definitions](https://www.ffmpeg.org/ffmpeg-all.html)
- PyAV [official repository / installation](https://github.com/PyAV-Org/PyAV#installation)
- PyAV [license](https://pyav.org/docs/stable/development/license.html)
- FFmpeg [License and Legal Considerations](https://ffmpeg.org/legal.html)
- FFmpeg [source license and external libraries](https://ffmpeg.org/doxygen/trunk/md_LICENSE.html)
- FFmpeg [x264 build/licensing note](https://ffmpeg.org/general.html#x264)
- VideoLAN [x264 licensing](https://www.videolan.org/developers/x264.html)
- FFmpeg [`libx264`](https://ffmpeg.org/ffmpeg-codecs.html#libx264_002c-libx264rgb)
- FFmpeg [`libopenh264`](https://ffmpeg.org/ffmpeg-codecs.html#libopenh264)
- Cisco OpenH264 [FAQ](https://www.openh264.org/faq.html) and [binary license](https://www.openh264.org/BINARY_LICENSE.txt)
- FFmpeg [MediaFoundation encoders](https://ffmpeg.org/ffmpeg-codecs.html#MediaFoundation)
- Microsoft [H.264 Video Encoder](https://learn.microsoft.com/en-us/windows/win32/medfound/h-264-video-encoder)
- Microsoft [Supported Media Formats in Media Foundation](https://learn.microsoft.com/en-us/windows/win32/medfound/supported-media-formats-in-media-foundation)
- FFmpeg [native AAC encoder](https://ffmpeg.org/ffmpeg-codecs.html#aac)
- FFmpeg [MOV/MP4 muxer and faststart](https://ffmpeg.org/ffmpeg-formats.html#mov_002c-mp4_002c-ismv)
- Via LA [AVC/H.264 licensing program](https://via-la.com/licensing-programs/avc-h-264/)
