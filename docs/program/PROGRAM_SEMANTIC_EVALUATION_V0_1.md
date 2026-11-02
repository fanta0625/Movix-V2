# Movix Program Semantic Evaluation v0.1 Contract

> 2026-10-18 当前音频增量：音频贡献新增 exact `level_db`（Element + Track 电平之和）与 `channels`；full/instant/window 保留同一参数，合并连续贡献时参数也必须相同。选择顺序与 mute/solo 不变。详见 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md)；旧 unity-only 描述由该增量取代。

## 1. 文档状态、真实来源与授权边界

- 契约标识：`movix.program_semantic_evaluation.v0.1`。
- 设计任务：`DESIGN-PROGRAM-SEMANTIC-EVALUATION-001`。
- 状态：**Accepted。** 2026-08-04经战略总对话审核接受；`REVIEW-PROGRAM-SEMANTIC-EVALUATION-001 = Accepted`。
- 后继接受：**`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`（2026-08-20）。** §26接受独立节目音频、source-independent decoder交接、共同preflight与mixer延期边界。§§2–25保留为linked-only实现的历史记录；其中“audio-only/独立audio unsupported”、singular audio DTO、`AVClipLink`能力和linked-only选择规则均已由§26及本次原子cutover Supersede，不得再作为当前Program行为引用。
- 长期 owner：`movix.program`。
- 实施状态：**Program独立音频原子cutover已实现。** `IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`的Program基础实现与本任务`IMPL-PROGRAM-INDEPENDENT-AUDIO-ATOMIC-CUTOVER-001`共同形成当前路线：三个公共evaluator使用可选video与有序audio contributions，package-root公开面为48项（含执行窗口API，§28）；旧silence/link/audio-only oracle已删除，既有30份语言无关语义向量已迁移到最终DTO。共享多贡献mixer的DSP执行已由后继Rust `movix._native.NativeAudioMixer`拥有并接入Preview/Export（`movix.media`保留纯值DTO与编排入口；见[Audio Playback Resolution §14](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)）；完整Product与正式GUI/物理声音验收仍未完成。
- 本文接受本身不授权代码实现；`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`与本次`IMPL-PROGRAM-INDEPENDENT-AUDIO-ATOMIC-CUTOVER-001`均来自用户独立明确授权。该授权不包含mixer DSP、Timeline unlink产品入口、Project schema/history、application entry、Diagnostics路线或Qt Quick。
- 后继设计状态：[Program Consumer Preflight / Adapters v0.1](PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)的001C历史设计与v0.4-only admission reset均已Accepted；Preview与Export已接入Workspace唯一`MediaObservationOwner`，轻量Media Panel/Recheck已删除，完整Media Product仍未完成。

直接Product需求与验收锚点是：

| 领域 | Product文档 | 直接ID |
| --- | --- | --- |
| Preview / Monitoring | [Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | `PM-REQ-005`–`PM-REQ-006`、`PM-REQ-059`–`PM-REQ-072`、`PM-REQ-091`–`PM-REQ-098`；`PM-SC-017`–`PM-SC-025`、`PM-SC-040`–`PM-SC-043` |
| Export / Delivery | [Export / Delivery Requirements](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | `EDL-REQ-019`、`EDL-REQ-133`、`EDL-REQ-135`；`EDL-SC-038` |
| Timeline / Editing | [Timeline / Editing Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | `TE-REQ-021A`、`TE-REQ-026A`、`TE-REQ-026B`、`TE-REQ-049A`；`TE-SC-003` |
| Audio / Mixing | [Audio / Mixing Requirements](../product/AUDIO_MIXING_REQUIREMENTS_V0_1.md) | `AUD-REQ-001`、`AUD-REQ-025`、`AUD-REQ-035`、`AUD-REQ-046`、`AUD-REQ-095`；`AUD-SC-028` |

用于划清后继consumer preflight、但不由本批实现的锚点是`PM-REQ-073`–`PM-REQ-083`、`EDL-REQ-029`–`EDL-REQ-033`和`EDL-SC-006`。

`DESIGN-PROGRAM-SEMANTIC-EVALUATION-001`和`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`只是工程任务ID，不是PRD编号。Contract与Program实现完成也不表示上述Product需求或场景已经通过产品自动验收或人工验收。

上位长期决定是[Sequence / Program Architecture §8–§10、§14–§17](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)和[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)。当前输入模型、revision和消费者事实分别见[Sequence / Program Model](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project-level Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Project JSON v0.4](../formats/PROJECT_JSON_V0_4.md)、[A/V Preview Coordination](../app/AV_PREVIEW_COORDINATION_V0_1.md)、[ExportPlan v0.1](../export/EXPORT_PLAN_V0_1.md)和[Export Coordination](../export/EXPORT_COORDINATION_V0_1.md)。v0.1-v0.3格式、plural Timeline和`TimelineEditSession`只作为Historical/Superseded背景，不是当前runtime authority。

真实来源分工保持不变：Product定义用户结果，Architecture/ADR定义owner与依赖，本文定义Program求值公开行为与不变量；`src/movix/program/`、`tests/program/`及§26说明当前Program实现事实，旧linked-only章节与已删除向量只作为历史证据。

## 2. 白话目标、非目标与首版范围

### 2.1 目标

本文建立唯一一套平台无关规则，回答：

> 对同一份exact Core Project、同一ProjectSession版本、同一Sequence和同一节目时间或范围，当前节目是什么，以及忠实执行它需要哪些资源事实和平台无关能力？

首版必须使Preview与Export逐值消费相同的：

- Program起点、内容结束时间和EOS；
- 有序多层视频选择与精确source time mapping；
- linked original audio或有因果理由的规范静音；
- empty、gap、content、EOS和after-EOS状态；
- 持久Program Canvas、source display transform及逐层ClipTransform/opacity/blend参数；
- source/resource dependencies；
- platform-independent capability requirements；
- exact输入与ProjectSession revision correlation。

### 2.2 首版成功支持

`v0.1`只成功求值以下节目语义：

1. 当前第一代exactly one Sequence + exactly one排他Timeline graph；
2. `ProgramSettings.edit_rate`与完整`ProgramCanvas`；
3. Video Track上的`MediaClip`；
4. 多Video Track重叠时的有序多层选择（bottom-to-top）；
5. visible video对应exact `AVClipLink`的linked original audio；
6. video-only、visible video unlinked、节目gap及其规范静音；
7. `ConformPolicy.NONE`和`ConformPolicy.NEAREST_FRAME`；
8. Core持久`VideoDisplayTransform`；
9. full、指定Time、指定range三类求值；
10. 资源缺失、binding、media revision、显示几何和backend能力尚未观察时，仍完整输出节目语义、依赖和能力需求。

### 2.3 首版明确不支持

以下是合法但`v0.1`不能忠实解释的节目语义，必须返回typed `unsupported`，不能伪装为gap、黑场、静音或成功的部分节目：

- audio-only Program；
- 未属于任何`AVClipLink`的独立Audio Track `MediaClip`；
- `TextClip`及当前Subtitle/Text节目内容。

后继Core若未经本文同步就接受新的节目对象或enum，v0.1按§10返回typed `unknown`；只有本文closed词汇已经明确认识且列入`ProgramUnsupportedCode`的合法语义才是`unsupported`。正常演进必须在Core新对象进入产品Project前同步Program Contract，不能长期依赖forward-unknown。

首版允许top-visible unlinked video成功并输出规范静音；“unlinked”与“独立audio贡献”不是同一情况。

### 2.4 非目标

本文不定义或实现：

- media readiness、文件存在、binding物理匹配、media revision freshness或relink/replace；
- decoder、provider、GPU、audio device、codec/container、目标路径、磁盘或publication readiness；
- transport、playhead owner、buffer、clock、worker、job、retry、close或Qt状态；
- decode、render、play、encode、mux、I/O、媒体probe、字体塑形或DSP；
- Project JSON字段/schema、Core模型、history、dirty、baseline或revision推进；
- audio mix、color、effects、titles/captions的假实现或万能扩展payload；
- cache实现或性能承诺；
- `movix.program`以外package的公共API或任何consumer package `__all__`修改。

## 3. 唯一owner、owner module与依赖

### 3.1 唯一owner

`movix.program`是Program Semantic Evaluation及共同capability requirement词汇的唯一owner。Core继续拥有Project、Sequence、ProgramSettings和Timeline graph；每个标签的`ProjectSession`继续拥有Project revision。`movix.program`不拥有Project、session、revision、cache、preflight或renderer。

目标依赖固定为：

```text
movix.program -> movix.core + Python标准库

movix.core    -X-> movix.program
movix.program -X-> movix.editing / movix.media / movix.export /
                  movix.app / movix.ui / PyAV / PySide6 / platform backend
```

Preview和Export可以依赖`movix.program`。`movix.program`不得反向依赖任一consumer，也不得通过Protocol参数、回调或`object` payload把consumer/backend重新注入求值层。

### 3.2 owner module

当前实现按以下明确职责分层；稳定公共入口仍是package root：

```text
movix.program.models       immutable DTO、closed enum与构造不变量
movix.program.evaluation   full / Time / range纯求值入口
```

不得创建`utils.py`、`helpers.py`、`common.py`、plugin payload或renderer graph杂物层。若实现证明一个模块足够，可以合并为更少文件，但不能改变owner和依赖方向。

### 3.3 纯函数与副作用边界

一次求值只允许：读取传入的exact Core Project、创建不可变纯值、调用Core纯校验/规范snapshot能力并返回结果。它不得：

- 修改Project、Sequence、Timeline、Asset、Stream、Clip或link；
- 创建或提交editing transaction，移动history cursor，改变dirty/baseline或推进任何revision；
- 执行回调、通知observer、读取clock、生成随机ID、启动线程或访问环境变量；
- 访问文件系统、网络、媒体文件、decoder、GPU、audio device或Qt对象；
- probe、decode、render、play、encode、mux或publish；
- 把异常后的补偿写回输入。

## 4. 四类输出事实必须分离

| 类别 | 回答的问题 | 本文中的承载 | 不能混入 |
| --- | --- | --- | --- |
| Program semantics | 这个Sequence在时间/range内是什么节目 | header、instant、ordered segments、video/audio选择、Canvas intent | 当前机器、provider或文件状态 |
| Source/resource dependency | 忠实执行引用哪些source以及还需证明哪些资源事实 | `ProgramSourceDependency` | “当前已online/可decode”等observation |
| Capability requirement | 任何实现忠实执行该语义必须具备什么平台无关能力 | `ProgramCapabilityRequirement` | PyAV、GPU型号、codec provider、device名称 |
| Consumer readiness/preflight observation | 某次realtime/offline请求在当前环境是否可执行 | 后继Preview/Export preflight Contract | 不得反写或改变前三类事实 |

资源依赖未满足不等于Program语义unknown；capability暂不可用也不等于Program unsupported。只有§10定义的semantic result分类可以决定`success / invalid / unsupported / unknown`。

## 5. 完整输入根与revision correlation

### 5.1 输入根

每次调用必须显式携带：

1. 一个调用开始前已由owner捕获、调用期间不会被并发修改的exact Core `Project`；
2. exact Project、Sequence和graph identity；
3. 该Project中的完整`ProgramSettings`，只从`Project.sequence.program_settings`读取，不作为第二个可分叉参数传入；
4. full、Time或range求值请求；
5. 调用方提供的ProjectSession revision correlation；
6. 对该exact Project计算的Core `ProjectSemanticSnapshot`。

求值结果不保留Project引用。Project对象是被读取的graph snapshot，`ProjectSemanticSnapshot`是其完整持久语义的精确相关性证明；二者必须匹配。

### 5.2 `ProgramInputCorrelation`

```python
@dataclass(frozen=True, slots=True)
class ProgramInputCorrelation:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    project_revision: int
    project_snapshot: ProjectSemanticSnapshot
```

构造约束：

- 四个ID均为非空`EntityId`；`graph_id`就是当前`Sequence.timeline_id`所指Timeline ID，不建立第二个graph identity。
- `project_revision`是非`bool`、非负整数。
- `project_snapshot`使用Core现有`ProjectSemanticSnapshot`；比较必须逐值比较`schema`、`sha256`和完整`normalized_bytes`，不能只比hash。
- evaluator使用Core现有`create_project_semantic_snapshot()`重新计算传入Project的snapshot，再验证snapshot和三层identity；任一不匹配返回typed `invalid`。
- `session_id`和`project_revision`只能由ProjectSession调用方提供；Project本身不保存它们，evaluator不猜测、不推进，也不声称能验证它们是否仍fresh。

### 5.3 freshness接受规则

evaluator原样回传整个correlation。Preview、Export、cache或后继preflight只有在结果correlation与它当前明确接受的correlation逐字段相等时才能消费：

```text
session_id
+ project_id / sequence_id / graph_id
+ project_revision
+ complete ProjectSemanticSnapshot equality
```

裸`project_revision`不能跨session比较。旧结果即使revision数字相同，也不能投影到新session。evaluator不返回`is_fresh`，因为freshness属于consumer当前接受域，不属于纯Program语义。

Save/Save As不改变持久Project内容和`project_revision`时，Program correlation仍可表示同一节目语义；path/source context、media observation和session/tab投影变化由consumer preflight相关性另行拥有，不能塞进Program revision。

## 6. 三类求值入口与输入模式矩阵

### 6.1 公共签名

```python
@dataclass(frozen=True, slots=True)
class FullProgramQuery:
    mode: ProgramEvaluationMode = field(
        init=False, default=ProgramEvaluationMode.FULL
    )


@dataclass(frozen=True, slots=True)
class ProgramTimeQuery:
    at: Time
    mode: ProgramEvaluationMode = field(
        init=False, default=ProgramEvaluationMode.TIME
    )


def evaluate_full_program(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
) -> ProgramEvaluationResult: ...


def evaluate_program_at(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    at: Time,
) -> ProgramEvaluationResult: ...


@dataclass(frozen=True, slots=True)
class ProgramRangeRequest:
    start: Time
    duration: Time
    mode: ProgramEvaluationMode = field(
        init=False, default=ProgramEvaluationMode.RANGE
    )


def evaluate_program_range(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    request: ProgramRangeRequest,
) -> ProgramEvaluationResult: ...


ProgramEvaluationQuery: TypeAlias = (
    FullProgramQuery | ProgramTimeQuery | ProgramRangeRequest
)
```

`ProgramRangeRequest`只是typed admission request，不是另一套工程时间值。它只允许Core `Time`字段，并故意允许零/负duration进入evaluator，以便返回typed `invalid`；成功后必须立即规范为Core `TimeRange`，所有成功语义只保存`TimeRange`。已有合法`TimeRange`的调用方使用其`start`和`duration`构造request。这样不使用float，也不要求调用方先构造一个Core明确禁止的空`TimeRange`。

### 6.2 输入模式矩阵

| 模式 | 输入 | 成功输出 | 典型consumer用途 | 是否足以做完整节目preflight |
| --- | --- | --- | --- | --- |
| full | exact Project + correlation | `ProgramFullSemantics` | Export冻结、Preview run预检、完整节目partition | 是 |
| Time | 上述输入 + exact `Time` | `ProgramInstantSemantics` | seek、frame/sample请求、状态投影 | 否，只覆盖该时刻 |
| range | 上述输入 + `ProgramRangeRequest` | `ProgramRangeSemantics` | bounded realtime window、显式范围 | 只覆盖该range |

任何consumer若需要保证整个未来播放/导出区间可执行，必须求值对应full/range；不得用一个成功instant冒充完整节目支持。

### 6.3 时间类型

- Program时间、source时间、起止点和duration只用Core `Time`/`TimeRange`。
- edit rate只用Core `FrameRate`，唯一来源是`ProgramSettings.edit_rate`。
- Canvas和source pixel aspect只用正整数及精确`Fraction`。
- API、DTO、fixture和排序键不得把时间转成float秒。

## 7. Program起点、内容结束时间、EOS与半开区间

### 7.1 唯一边界

```text
program_start = Time.zero()
content_end   = validated Timeline.duration
EOS           = content_end
program domain = [program_start, EOS)
```

Timeline marker、playhead、viewport、Fit Sequence导航范围、cache、窗口大小和Export preset都不改变`content_end`或EOS。空Sequence的三者均为`0`。

首版成功Project中，Timeline duration只能由首版已支持graph内容形成。若`TextClip`、独立audio或其他未支持对象参与duration，整个相应Project求值返回`unsupported`，不能忽略该对象后仍使用它延长EOS。

### 7.2 半开规则

- Clip和segment均使用`[start, end)`。
- `at == clip.start`命中右侧Clip；`at == clip.end`不再命中左侧Clip。
- 相邻hard cut的exact切点选择右侧Clip及其exact link。
- `at == EOS`不是最后一帧，也不是gap；它是`EOS`状态。
- `at > EOS`是`AFTER_EOS`。
- full/range segments无重叠、无遗漏、无零长度并按开始时间严格递增。

### 7.3 任意精确Time与视频frame ownership

`evaluate_program_at()`接受任意非负精确Time，不要求调用方先对齐edit frame。对于`0 <= at < EOS`：

```text
video_frame_time = floor(at * edit_rate) / edit_rate
audio_program_time = at
```

Core graph边界本身按Program edit rate对齐，因此`video_frame_time`和`at`不会在同一合法edit frame内选择不同Clip。视频sample按`video_frame_time`和Core conform规则解析；linked audio source time按exact `at`连续映射。Preview和Export不得各自选择不同floor/round政策。

### 7.4 时间状态矩阵

下表的success状态行以Project已经通过§10.4的全graph admission为前提；query非法先按固定分类顺序返回`invalid`，通过query校验但含已知unsupported/unknown对象的Project仍返回对应失败，而不是以EOS或gap状态绕过全graph检查。

| Project/query | 条件 | typed结果 | 成功`ProgramTimeState` | content/audio |
| --- | --- | --- | --- | --- |
| empty + full | `EOS == 0` | success | full的`is_empty=True` | 无segment |
| empty + Time | `at == 0` | success | `EMPTY` | 无video/audio |
| empty + Time | `at > 0` | success | `AFTER_EOS` | 无video/audio |
| non-empty + Time | `0 <= at < EOS`且有visible video | success | `CONTENT` | video-only或video+audio |
| non-empty + Time | `0 <= at < EOS`且无visible video | success | `GAP` | 无video，规范静音 |
| non-empty + Time | `at == EOS` | success | `EOS` | 无video/audio，不保留最后帧 |
| non-empty + Time | `at > EOS` | success | `AFTER_EOS` | 无video/audio |
| 任意 + Time | `at < 0` | invalid | 无 | `negative_time` |
| non-empty + range | `start >= 0`、`duration > 0`、`start < EOS`、`end <= EOS` | success | range segments | ending at EOS合法 |
| 任意 + range | `duration == 0` | invalid | 无 | `range_empty` |
| 任意 + range | `duration < 0` | invalid | 无 | `range_reversed` |
| 任意 + range | `start < 0` | invalid | 无 | `negative_time` |
| empty + range | 任意正duration | invalid | 无 | `range_starts_at_or_after_eos` |
| non-empty + range | `start >= EOS` | invalid | 无 | `range_starts_at_or_after_eos` |
| non-empty + range | `start < EOS < end` | invalid | 无部分结果 | `range_crosses_eos` |

range不钳制、不裁剪、不自动交换。跨cut或gap但仍完全位于`[0, EOS]`内是合法成功range；跨EOS是invalid且没有`[start, EOS)`部分成功。

## 8. 有序多层视频语义

### 8.1 Track层级与确定性

Core `Timeline.tracks`的规范tuple顺序就是bottom-to-top节目层级。求值规则固定为：

1. 按tuple从前到后扫描，仅考虑`TrackKind.MEDIA`，收集`at`处所有有效Video Element；
2. 每个Video Track在`at`最多有一个命中item；同Track重叠由Core合法性拒绝，evaluator不建立tie-break；
3. 命中Element必须引用`VideoStream`；否则按§10分类；
4. `at`处的全部命中video形成一个**有序层集合**，顺序为`(track index, element index)`升序，最后一项为顶层；
5. Track名称、Clip名称、ID字典序、容器迭代顺序、对象地址、创建线程、cache或consumer都不参与选择。

调整`Timeline.tracks`的规范顺序是持久graph编辑，会改变节目；只改变metadata/object key顺序不会改变节目。

### 8.2 Clip边界、重叠与source mapping

- `MediaClip.timeline_range.contains(at)`使用半开规则。
- 对Clip内任一exact Program time `t`，未量化source mapping为：

```text
raw_source_time(t) = clip.source_range.start + (t - clip.timeline_range.start)
```

- instant先按§7.3取得`frame_time`，再令`ProgramInstantVideo.source_time = raw_source_time(frame_time)`；它不是`raw_source_time(at)`。`ConformPolicy.NONE`令`sample_time = source_time`；已知source frame rate时source time必须满足Core合法性，未知cadence保留`source_frame=None`和presentation-timing dependency。
- `ConformPolicy.NEAREST_FRAME`从上述`source_time`使用Core已固定的nearest、half tie取earlier和known duration末帧clamp规则产生`sample_time / source_frame`。
- full/range `ProgramVideoLayer.source_range`保存其`timeline_range`按`raw_source_time(t)`得到的连续、未量化range；其duration与span timeline duration相同。若range起点不对齐edit frame，首个实际video sample可以早于该连续range起点：准确raw sample仍由`span.source_range.start + (frame_time - span.timeline_range.start)`得到，不能把range起点当成新的frame phase。
- 送往物理source presentation domain的video sample time固定为`ProgramSourceDependency.presentation_offset + sample_time`。presentation offset来自同一exact Core Stream dependency；consumer不得把raw source time直接冒充container PTS，也不得回读graph重算。

### 8.3 多层重叠

多个Video Track（以及同一范围的多层）重叠在首版就是合法成功，且**不再collapsing为单个top-visible**。每个命中video层都进入`ProgramSegment.video_layers` / `ProgramInstantSemantics.video_layers`，自底向上排列；每层携带其Clip的静态`ClipTransform`、`opacity`与`blend_mode`（closed token：`normal`/`multiply`/`screen`/`overlay`，不fallback Normal）。`ProgramContentKind`的“有视频”判据是层集合非空。

Program不做像素合成、不决定某层是否覆盖某画布像素：层外透出下层、全部层未覆盖处为节目黑底属于consumer共享compositor的职责（[Effects Contract §6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)）。Program只声明层集合、层序与逐层参数，并以`VIDEO_LAYER_COMPOSITE` capability要求consumer在任一求值instant存在≥2个重叠层、任一视频层`opacity < 1`或任一视频层`blend_mode != normal`时提供合成证据；consumer缺证据时按§15进入`BLOCKED`，不得静默丢层或只显示下层。

## 9. linked original audio与规范静音

### 9.1 exact link规则

对每个top-visible video：

1. 只查找以该exact video Clip为video member的`AVClipLink`；
2. link存在时，选择其exact audio Clip、Track、Asset和AudioStream；
3. audio Clip必须在Audio Track、与video Clip引用同一Asset、`conform == NONE`，并与video Clip具有相同Timeline range和相同未量化Asset presentation range；否则是`invalid`；
4. audio source mapping按exact Program time连续计算：`audio_source_time(t) = audio_element.source_range.start + clip_source_offset(audio_clip.time_map, t - element绝对节目起点)`（1× 时即 `source_range.start + (t - timeline_range.start)`）；`ClipConstantSpeed` 按精确 `speed` 缩放，`ClipFreeze` 区间没有音频贡献，映射完整规则由 [Clip 时间映射契约](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md) 拥有；`ProgramAudioSpan.source_range`是其exact裁剪range，`ProgramInstantAudio.source_time`就是该函数在原始`at`的值，不使用video `frame_time`；
5. audio Asset presentation time固定为`audio_stream.presentation_offset + audio_source_time(t)`；Core link不变量保证它在同一exact `t`等于video的未量化Asset presentation time，video sample conform不改变共同Program clock；
6. sample grid、物理PTS和resampler phase属于media/backend执行；evaluator不量化audio source range，也不从文件观察反写它；
7. link/binding/source identity逐值进入semantics/dependency，binding为`None`也不改变Program选择。

### 9.2 无link规则

| visible video情况 | Program audio | silence reason |
| --- | --- | --- |
| exact link存在 | linked original audio | 无 |
| exact link不存在，Asset声明至少一个AudioStream | canonical silence | `visible_video_unlinked` |
| exact link不存在，Asset不含AudioStream | canonical silence | `video_only_asset` |
| Program gap | canonical silence | `program_gap` |

top-visible unlinked video绝不回退到lower visible/hidden video的linked audio，也不扫描“唯一audio stream”或按container index猜测。gap、video-only、unlinked和节目内尾部静音都是成功节目语义；静音原因必须保留，不能合并成无因果的`None`。

“节目内尾部静音”没有第四种模糊原因：若最后一个visible video以video-only或unlinked状态持续到EOS，继续使用对应`video_only_asset`或`visible_video_unlinked`；若合法gap区间延伸到EOS，使用`program_gap`。实际媒体提前耗尽、decode失败或sample不足不是规范尾部静音，而是resource/runtime失败，不能用silence掩盖。evaluator也不得用marker、缓存或输出preset人为延长EOS来制造尾部gap。

到EOS后不再产生节目静音：EOS终止Program。CFR尾部padding、audio device drain或container尾部sample属于consumer execution，不是Program segment。

### 9.3 audio-only与独立audio

- Project有Program内容但完全没有video、只有独立audio时，返回`unsupported / audio_only_program`。
- 同时有video和未属于任何link的独立audio Clip时，返回`unsupported / independent_audio_clip`。
- 两类都不能当成video gap或成功静音，因为那会删除合法音频节目意图。
- `ProgramContentKind.AUDIO_ONLY`保留为typed检测值，只出现在unsupported issue；`v0.1` success segment不得构造audio-only组合。

这不缩小Product目标：`PM-SC-019`仍要求未来audio-only Program工作；本文只如实记录首版尚未支持，Contract完成不等于该场景通过。

## 10. typed结果：success、invalid、unsupported与unknown

### 10.1 closed状态

```python
class ProgramEvaluationStatus(str, Enum):
    SUCCESS = "success"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"
```

`invalid`、`unsupported`和`unknown`含义不可互换：

| 状态 | 含义 | 首版例子 | consumer是否可继续执行 |
| --- | --- | --- | --- |
| `invalid` | 输入、identity、snapshot、query或Core graph违反现有合法性 | Project/Sequence/graph不匹配、missing引用、错误Stream kind、同Track overlap、负Time、非法range | 否 |
| `unsupported` | Project合法且语义已知，但本文首版明确不支持 | audio-only、独立audio、TextClip | 否 |
| `unknown` | Core已接受一个当前Program Contract无法识别的对象/enum，或缺少且不能建模为资源依赖的语义决定事实 | forward Core对象、未知closed enum、真正缺失的Program决定事实 | 否 |
| `success` | Program语义完整；资源/能力是否ready尚未判断 | hard-cut A/V、video-only、gap、empty、EOS | 是，但仍须consumer preflight |

缺文件、binding为`None`、media revision stale、source geometry尚未观察、decoder/GPU/device/provider不可用都不是semantic `invalid/unsupported/unknown`；它们按§14作为成功结果的依赖/需求，并在后继preflight阻塞。

### 10.2 closed issue code

```python
class ProgramInvalidCode(str, Enum):
    INVALID_PROJECT_TYPE = "invalid_project_type"
    CORE_GRAPH_INVALID = "core_graph_invalid"
    PROJECT_SNAPSHOT_MISMATCH = "project_snapshot_mismatch"
    PROJECT_ID_MISMATCH = "project_id_mismatch"
    SEQUENCE_ID_MISMATCH = "sequence_id_mismatch"
    GRAPH_ID_MISMATCH = "graph_id_mismatch"
    NEGATIVE_TIME = "negative_time"
    RANGE_EMPTY = "range_empty"
    RANGE_REVERSED = "range_reversed"
    RANGE_STARTS_AT_OR_AFTER_EOS = "range_starts_at_or_after_eos"
    RANGE_CROSSES_EOS = "range_crosses_eos"


class ProgramUnsupportedCode(str, Enum):
    AUDIO_ONLY_PROGRAM = "audio_only_program"
    INDEPENDENT_AUDIO_CLIP = "independent_audio_clip"
    TEXT_CLIP = "text_clip"


class ProgramUnknownCode(str, Enum):
    UNRECOGNIZED_CORE_OBJECT = "unrecognized_core_object"
    UNRECOGNIZED_CORE_ENUM = "unrecognized_core_enum"
    REQUIRED_SEMANTIC_FACT_MISSING = "required_semantic_fact_missing"
```

新Core节目对象进入仓库时，必须先裁决为新增supported语义或新增明确unsupported code；不能长期依赖`unrecognized_*`代替设计。当前v0.4合法模型没有必须产生`unknown`的正常路径；保留typed unknown是forward-safety，不是当前能力假实现。

### 10.3 issue DTO

```python
@dataclass(frozen=True, slots=True)
class ProgramEvaluationIssue:
    code: ProgramInvalidCode | ProgramUnsupportedCode | ProgramUnknownCode
    path: str
    entity_id: EntityId | None = None
    at: Time | None = None
    time_range: TimeRange | None = None
    expected_id: EntityId | None = None
    actual_id: EntityId | None = None
    detected_content_kind: ProgramContentKind | None = None
    related_entity_ids: tuple[EntityId, ...] = ()
```

`path`是稳定领域路径，不是英文message。issue不提供开放`details: dict`。各code允许字段见§13.4；`related_entity_ids`去重后按ID排序。

### 10.4 完整结果union与部分结果政策

```python
ProgramEvaluationResult: TypeAlias = (
    ProgramEvaluationSuccess
    | ProgramEvaluationInvalid
    | ProgramEvaluationUnsupported
    | ProgramEvaluationUnknown
)
```

四类都是独立不可变DTO并原样回传correlation和query：

```python
@dataclass(frozen=True, slots=True)
class ProgramEvaluationSuccess:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    semantics: ProgramSemantics
    source_dependencies: tuple[ProgramSourceDependency, ...]
    capability_requirements: tuple[ProgramCapabilityRequirement, ...]
    issues: tuple[ProgramEvaluationIssue, ...] = ()
    status: ProgramEvaluationStatus = field(
        init=False, default=ProgramEvaluationStatus.SUCCESS
    )


@dataclass(frozen=True, slots=True)
class ProgramEvaluationInvalid:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    issues: tuple[ProgramEvaluationIssue, ...]
    semantics: None = field(init=False, default=None)
    source_dependencies: tuple[ProgramSourceDependency, ...] = field(
        init=False, default=()
    )
    capability_requirements: tuple[ProgramCapabilityRequirement, ...] = field(
        init=False, default=()
    )
    status: ProgramEvaluationStatus = field(
        init=False, default=ProgramEvaluationStatus.INVALID
    )


@dataclass(frozen=True, slots=True)
class ProgramEvaluationUnsupported:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    issues: tuple[ProgramEvaluationIssue, ...]
    semantics: None = field(init=False, default=None)
    source_dependencies: tuple[ProgramSourceDependency, ...] = field(
        init=False, default=()
    )
    capability_requirements: tuple[ProgramCapabilityRequirement, ...] = field(
        init=False, default=()
    )
    status: ProgramEvaluationStatus = field(
        init=False, default=ProgramEvaluationStatus.UNSUPPORTED
    )


@dataclass(frozen=True, slots=True)
class ProgramEvaluationUnknown:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    issues: tuple[ProgramEvaluationIssue, ...]
    semantics: None = field(init=False, default=None)
    source_dependencies: tuple[ProgramSourceDependency, ...] = field(
        init=False, default=()
    )
    capability_requirements: tuple[ProgramCapabilityRequirement, ...] = field(
        init=False, default=()
    )
    status: ProgramEvaluationStatus = field(
        init=False, default=ProgramEvaluationStatus.UNKNOWN
    )
```

`status`、失败的`semantics/dependencies/requirements`均由具体DTO固定，调用方不能传入其他值。失败DTO的`issues`构造后必须非空；success的`issues`必须保持空tuple。

| DTO | 固定status | semantics | dependencies/requirements | issues |
| --- | --- | --- | --- | --- |
| `ProgramEvaluationSuccess` | `success` | 必有且与query mode匹配 | 完整、有序 | 空tuple |
| `ProgramEvaluationInvalid` | `invalid` | `None` | 空tuple | 非空且code只来自`ProgramInvalidCode` |
| `ProgramEvaluationUnsupported` | `unsupported` | `None` | 空tuple | 非空且code只来自`ProgramUnsupportedCode` |
| `ProgramEvaluationUnknown` | `unknown` | `None` | 空tuple | 非空且code只来自`ProgramUnknownCode` |

失败结果不允许部分semantics、部分segment、部分dependency或“已知部分”。成功结果中的unresolved resource dependency不是部分成功，而是本文有意分离的完整Program语义 + 尚待preflight证明的资源事实。

分类顺序固定为：

```text
输入/Project/correlation合法性
    -> query合法性
    -> 全graph unknown扫描
    -> 全graph已知unsupported扫描
    -> success求值
```

同一阶段多个issue全部按§15排序返回；前一阶段失败后不进入后一阶段。这样非法graph不会被包装成unsupported，unknown也不会因同时发现TextClip而降为已知unsupported。

unsupported issue的形成也固定：graph含至少一个Audio `MediaClip`且完全没有Video `MediaClip`时，整个Timeline只产生一项`AUDIO_ONLY_PROGRAM`，不再为其中每个Clip重复产生`INDEPENDENT_AUDIO_CLIP`；只要graph存在Video `MediaClip`，每个未属于link的Audio `MediaClip`各产生一项`INDEPENDENT_AUDIO_CLIP`。每个`TextClip`各产生一项`TEXT_CLIP`。它们与同阶段其他unsupported issue共同规范排序。

## 11. Canvas与构图意图

### 11.1 `ProgramCanvasIntent`

```python
class ProgramAlignment(str, Enum):
    CENTER = "center"


class ProgramBackground(str, Enum):
    BLACK = "black"


@dataclass(frozen=True, slots=True)
class ProgramCanvasIntent:
    canvas: ProgramCanvas
    alignment: ProgramAlignment
    background: ProgramBackground
```

首版唯一合法组合是`CENTER + BLACK`。`canvas`逐值来自`ProgramSettings.canvas`；窗口、DPI、Monitor zoom、Export preset、素材方向或backend默认都不能覆盖它。

**不再携带自动 fit 语义**：Program只表达节目画布几何（持久光栅与pixel aspect）与背景/对齐意图。每个视频层的默认原尺寸居中、小素材不放大、大素材由Canvas裁切，由Core的`ClipTransform`（默认identity）与consumer共享compositor（[Effects Contract §6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)）共同表达；Program不再输出`VIDEO_CANVAS_FIT`，也不拥有source-to-canvas的自动fit公式。旧的`fit_mode`/`crop`/`stretch`字段与`ProgramFitMode`已随本批删除。

### 11.2 source display语义

- `VideoDisplayTransform`逐值来自Core `VideoStream`，顺序固定为先horizontal mirror、再clockwise rotation。
- 当前Core `VideoStream`不持久化coded width/height或source pixel aspect；evaluator不得probe媒体、读文件或从Canvas/preset猜测。
- 每个被选择video source因此输出`video_coded_raster`和`video_pixel_aspect_ratio`资源事实依赖，并输出`video_clip_transform`能力需求（逐值携带该层的`ClipTransform`，含默认identity）。
- 静态Transform、PAR几何、画布取样、边缘alpha与四种blend模式合成都由consumer的共享compositor按[Effects Contract §6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)执行；Program只提供层参数，不成为像素owner。源PAR只作用一次，缺失时按Effects Contract §6.4/§6.6的政策取值。

### 11.3 black语义不得混淆

| 可见黑色来源 | Program语义 | video source | 状态/依赖 |
| --- | --- | --- | --- |
| gap/empty | `GAP`或`EMPTY` | 无 | 整幅Canvas背景；没有假frame |
| exact EOS / after-EOS | `EOS`或`AFTER_EOS` | 无 | 已清除Program内容；consumer可显示Canvas背景和独立状态，但不存在EOS frame |
| 真实黑色视频帧 | `CONTENT` | 有exact source | evaluator不decode，不能把像素内容判成gap |
| aspect-fit黑边 | `CONTENT` | 有exact source | Canvas未覆盖背景，content仍存在 |
| media/backend错误占位 | 不属于Program语义 | 原semantics不变 | consumer readiness/runtime错误 |

Preview可以叠加状态文字，Export不能把monitor overlay烧入；overlay不进入本文DTO。

## 12. 语义DTO

以下名称已经由`movix.program.models`实现，并从`movix.program`package root公开。

### 12.1 closed enum

```python
class ProgramEvaluationMode(str, Enum):
    FULL = "full"
    TIME = "time"
    RANGE = "range"


class ProgramTimeState(str, Enum):
    EMPTY = "empty"
    GAP = "gap"
    CONTENT = "content"
    EOS = "eos"
    AFTER_EOS = "after_eos"


class ProgramContentKind(str, Enum):
    GAP = "gap"
    VIDEO_ONLY = "video_only"
    AUDIO_ONLY = "audio_only"
    VIDEO_AUDIO = "video_audio"


class ProgramAudioKind(str, Enum):
    LINKED_ORIGINAL = "linked_original"
    CANONICAL_SILENCE = "canonical_silence"


class ProgramSilenceReason(str, Enum):
    PROGRAM_GAP = "program_gap"
    VISIBLE_VIDEO_UNLINKED = "visible_video_unlinked"
    VIDEO_ONLY_ASSET = "video_only_asset"
```

### 12.2 common header与source key

```python
PROGRAM_SEMANTICS_VERSION = "movix.program_semantic_evaluation.v0.1"


@dataclass(frozen=True, slots=True)
class ProgramHeader:
    semantics_version: str
    program_start: Time
    content_end: Time
    eos: Time
    edit_rate: FrameRate
    canvas_intent: ProgramCanvasIntent


@dataclass(frozen=True, slots=True)
class ProgramSourceKey:
    asset_id: EntityId
    stream_id: EntityId
    kind: StreamKind
```

`semantics_version`必须等于`PROGRAM_SEMANTICS_VERSION`，`program_start == 0`且`content_end == eos`。source key以Core identity和kind确定，不使用URI、binding或container index作为identity。

`ProgramSourceKey.asset_id/stream_id`必须是非空Core `EntityId`，`kind`只允许当前`StreamKind.VIDEO/AUDIO`，并必须逐值匹配该Asset中的exact Stream；同一key不得指向两种kind。URI、binding和媒体观察变化不会另造source identity。

### 12.3 历史linked-only span DTO（已由§26/§8.3替换）

以下类型与字段是历史公共实现事实（当前已由有序`ProgramVideoLayer`/`video_layers`与独立有序音频贡献取代）；其中singular audio、`link_id`和`linked_video_source`不是后继独立音频目标。

```python
@dataclass(frozen=True, slots=True)
class ProgramVideoSpan:
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange
    conform: ConformPolicy


@dataclass(frozen=True, slots=True)
class ProgramAudioSpan:
    link_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    linked_video_source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange


@dataclass(frozen=True, slots=True)
class ProgramAudioSilence:
    timeline_range: TimeRange
    reason: ProgramSilenceReason


ProgramSegmentAudio: TypeAlias = ProgramAudioSpan | ProgramAudioSilence


@dataclass(frozen=True, slots=True)
class ProgramSegment:
    timeline_range: TimeRange
    content_kind: ProgramContentKind
    video: ProgramVideoSpan | None
    audio: ProgramSegmentAudio
```

相邻segment只有在content kind、全部非range字段、video/audio Clip/source/link identity和silence reason逐值相同，且各source range在同一affine mapping下首尾连续时才能合并；合并后只扩展timeline/source ranges。不同Clip或link identity的hard cut不能合并，即使URI和source时间表面连续。

### 12.4 instant DTO

```python
@dataclass(frozen=True, slots=True)
class ProgramInstantVideo:
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    frame_time: Time
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy


@dataclass(frozen=True, slots=True)
class ProgramInstantAudio:
    link_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    linked_video_source: ProgramSourceKey
    program_time: Time
    source_time: Time
    kind: ProgramAudioKind = field(
        init=False, default=ProgramAudioKind.LINKED_ORIGINAL
    )


@dataclass(frozen=True, slots=True)
class ProgramInstantSilence:
    reason: ProgramSilenceReason
    program_time: Time
    kind: ProgramAudioKind = field(
        init=False, default=ProgramAudioKind.CANONICAL_SILENCE
    )


@dataclass(frozen=True, slots=True)
class ProgramInstantSemantics:
    header: ProgramHeader
    at: Time
    state: ProgramTimeState
    content_kind: ProgramContentKind | None
    video: ProgramInstantVideo | None
    audio: ProgramInstantAudio | ProgramInstantSilence | None
```

`ProgramInstantAudio.kind`必须为`LINKED_ORIGINAL`；`ProgramInstantSilence.kind`必须为`CANONICAL_SILENCE`。gap instant使用`ProgramInstantSilence(reason=PROGRAM_GAP)`；video-only/unlinked使用相应silence reason。`EMPTY/EOS/AFTER_EOS`的content kind、video和audio全部为`None`。

### 12.5 full与range DTO

```python
@dataclass(frozen=True, slots=True)
class ProgramFullSemantics:
    header: ProgramHeader
    is_empty: bool
    segments: tuple[ProgramSegment, ...]


@dataclass(frozen=True, slots=True)
class ProgramRangeSemantics:
    header: ProgramHeader
    requested_range: TimeRange
    segments: tuple[ProgramSegment, ...]


ProgramSemantics: TypeAlias = (
    ProgramFullSemantics
    | ProgramInstantSemantics
    | ProgramRangeSemantics
)
```

`ProgramFullSemantics.is_empty`当且仅当`header.eos == 0 and segments == ()`；非空full的`is_empty=False`且segments严格partition `[0, EOS)`。`ProgramRangeSemantics.requested_range`必须是§7.4已经验证的正duration Core `TimeRange`，其segments严格partition该range且永不为空。三类semantics的header都描述完整Project Program边界，不把range终点或instant `at`冒充EOS。

### 12.6 历史linked-only公共面汇总（已由§26替换）

以下47项是已由§26替换的历史package-root公共面；当前47项公共面以API Map、`src/movix/program/__init__.py`和§26.8为准：

```text
constant
  PROGRAM_SEMANTICS_VERSION

evaluation
  evaluate_full_program
  evaluate_program_at
  evaluate_program_range

query / correlation
  ProgramInputCorrelation
  FullProgramQuery
  ProgramTimeQuery
  ProgramRangeRequest
  ProgramEvaluationQuery

semantic enum
  ProgramEvaluationMode
  ProgramEvaluationStatus
  ProgramTimeState
  ProgramContentKind
  ProgramAudioKind
  ProgramSilenceReason
  ProgramFitMode
  ProgramAlignment
  ProgramBackground

semantic DTO / aliases
  ProgramCanvasIntent
  ProgramHeader
  ProgramSourceKey
  ProgramVideoSpan
  ProgramAudioSpan
  ProgramAudioSilence
  ProgramSegmentAudio
  ProgramSegment
  ProgramInstantVideo
  ProgramInstantAudio
  ProgramInstantSilence
  ProgramInstantSemantics
  ProgramFullSemantics
  ProgramRangeSemantics
  ProgramSemantics

dependency / capability
  ProgramResourceFact
  ProgramMediaRevisionConstraint
  ProgramSourceDependency
  ProgramCapabilityKind
  ProgramCapabilityRequirement

typed result
  ProgramInvalidCode
  ProgramUnsupportedCode
  ProgramUnknownCode
  ProgramEvaluationIssue
  ProgramEvaluationSuccess
  ProgramEvaluationInvalid
  ProgramEvaluationUnsupported
  ProgramEvaluationUnknown
  ProgramEvaluationResult
```

纯构造/扫描helper保持owner-internal；consumer必须逐值检查的字段均由上述公共DTO承载，不由adapter重建语义。package根显式导出、精确`__all__`与公共导入测试是当前公开面oracle，API Map只做导航。

## 13. 历史linked-only DTO不变量与允许组合矩阵（已由§26 Supersede）

### 13.1 `ProgramSegment`组合

| `content_kind` | video | audio | v0.1 success允许 | 语义 |
| --- | --- | --- | --- | --- |
| `GAP` | `None` | `ProgramAudioSilence(PROGRAM_GAP)` | 是 | 节目gap |
| `VIDEO_ONLY` | `ProgramVideoSpan` | `ProgramAudioSilence(VIDEO_ONLY_ASSET或VISIBLE_VIDEO_UNLINKED)` | 是 | 视频+规范静音 |
| `VIDEO_AUDIO` | `ProgramVideoSpan` | `ProgramAudioSpan` | 是 | top-visible video + exact linked original audio |
| `AUDIO_ONLY` | `None` | audio content | 否 | 返回typed unsupported，不构造success segment |
| 任意其他组合 | 任意 | 任意 | 否 | DTO构造拒绝 |

所有非`None`video/audio/silence span的`timeline_range`必须与segment完全相等，且每个source range的duration必须等于segment duration；source range起点必须满足§8.2/§9.1的exact mapping。video source kind必须为`VIDEO`，audio source kind必须为`AUDIO`；`ProgramAudioSpan.linked_video_source`必须等于同segment的video source。silence不得携带source/link。

### 13.2 instant组合

| state | content kind | video | audio | 允许 |
| --- | --- | --- | --- | --- |
| `EMPTY` | `None` | `None` | `None` | 仅`EOS==0 and at==0` |
| `GAP` | `GAP` | `None` | `ProgramInstantSilence(PROGRAM_GAP)` | `0 <= at < EOS` |
| `CONTENT` | `VIDEO_ONLY` | 必有 | `ProgramInstantSilence`及两种非gap reason | 是 |
| `CONTENT` | `VIDEO_AUDIO` | 必有 | `ProgramInstantAudio` | 是 |
| `CONTENT` | `AUDIO_ONLY` | 不适用 | 不适用 | v0.1返回unsupported |
| `EOS` | `None` | `None` | `None` | 仅非空且`at==EOS` |
| `AFTER_EOS` | `None` | `None` | `None` | `at>EOS`；empty亦适用 |

所有instant中，`at`必须等于query的exact `Time`。`ProgramInstantVideo.frame_time/source_time/sample_time/source_frame`必须满足§7.3和§8.2；`ProgramInstantAudio.program_time`及`ProgramInstantSilence.program_time`必须等于`at`，linked audio source time必须满足§9.1。`EMPTY/EOS/AFTER_EOS`不得保留旧content引用，且该instant没有source dependency。

### 13.3 success/failure组合

| status | correlation/query | semantics | dependencies | requirements | issues |
| --- | --- | --- | --- | --- | --- |
| success | 必有 | 必有且mode准确 | 完整有序tuple | 完整有序tuple | 空 |
| invalid | 能形成typed调用时必回传 | `None` | 空 | 空 | 非空invalid issues |
| unsupported | 必回传 | `None` | 空 | 空 | 非空unsupported issues |
| unknown | 必回传 | `None` | 空 | 空 | 非空unknown issues |

不得构造`success + issues`、`failure + partial semantics`或`unknown + guessed dependency`。

### 13.4 issue字段组合

| code族 | 必填定位 | 允许的附加字段 |
| --- | --- | --- |
| snapshot/identity mismatch | `path` | `expected_id/actual_id`；snapshot mismatch不复制bytes到issue |
| Core graph invalid | Core稳定`path` | `entity_id`、`related_entity_ids` |
| Time/range invalid | `path` | `at`；合法可构造部分才可带`time_range` |
| audio-only/independent/TextClip | graph `path` | `entity_id`、`detected_content_kind`、有序related IDs |
| unknown object/enum/fact | graph `path` | `entity_id`、有序related IDs |

任何code都不允许provider message、exception repr、对象地址或开放mapping参与相等性。

## 14. source/resource dependency

### 14.1 closed资源事实词汇

```python
class ProgramResourceFact(str, Enum):
    MEDIA_BYTES = "media_bytes"
    EXACT_STREAM_BINDING = "exact_stream_binding"
    STABLE_MEDIA_REVISION = "stable_media_revision"
    VIDEO_PRESENTATION_TIMING = "video_presentation_timing"
    VIDEO_CODED_RASTER = "video_coded_raster"
    VIDEO_PIXEL_ASPECT_RATIO = "video_pixel_aspect_ratio"
    AUDIO_PRESENTATION_TIMING = "audio_presentation_timing"


class ProgramMediaRevisionConstraint(str, Enum):
    MATCH_EXPECTED_MEDIA_BASELINE = "match_expected_media_baseline"
```

这些值说明consumer必须证明什么，不说明当前是否已证明。

### 14.2 dependency DTO

```python
@dataclass(frozen=True, slots=True)
class ProgramSourceDependency:
    source: ProgramSourceKey
    semantic_media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    presentation_offset: Time
    declared_duration: Time | None
    frame_rate_mode: VideoFrameRateMode | None
    frame_rate: FrameRate | None
    declared_sample_rate: int | None
    display_transform: VideoDisplayTransform | None
    media_revision_constraint: ProgramMediaRevisionConstraint
    required_facts: tuple[ProgramResourceFact, ...]
```

允许组合：

| source kind | video字段 | audio字段 | required facts |
| --- | --- | --- | --- |
| VIDEO | frame rate/mode与display transform按Core逐值；sample rate为`None` | 不适用 | bytes、binding、revision、video timing、coded raster、source PAR |
| AUDIO | video字段与transform均为`None` | declared sample rate按Core逐值 | bytes、binding、revision、audio timing |

`semantic_media_target`直接逐值投影Core `Asset.semantic_media_target`，且唯一合法值为`LocalSemanticMediaTarget`；不创建Program target DTO、字符串shadow field或兼容别名。Program不解析locator、不访问filesystem或执行probe。`binding=None`原样保留；preflight必须阻塞或要求正确恢复，不能猜流。`declared_* = None`是Core声明事实，必要物理信息由required facts交给preflight，不产生semantic unknown。`semantic_media_target`不包含expected media baseline。

首版唯一revision constraint是`MATCH_EXPECTED_MEDIA_BASELINE`：执行时的exact source必须按该consumer请求冻结的Project expected media baseline进行比较；baseline为`None`时由fresh完整observation形成unverified，不能自动阻塞。evaluator不得从metadata或文件猜baseline；expected baseline、observation及比较结果由Core、media和consumer preflight的既定owner分层拥有。该constraint保证两端使用同一个expected-media政策，而不是Preview/Export各自发明revision政策。

dependency只包含求值scope内真正被Program选择的source；hidden lower layer不产生依赖。相同source逐值去重。

## 15. platform-independent capability requirements

### 15.1 closed词汇

```python
class ProgramCapabilityKind(str, Enum):
    VIDEO_DECODE_EXACT_STREAM = "video_decode_exact_stream"
    VIDEO_SAMPLE_CONFORM = "video_sample_conform"
    VIDEO_DISPLAY_TRANSFORM = "video_display_transform"
    VIDEO_CLIP_TRANSFORM = "video_clip_transform"
    VIDEO_LAYER_COMPOSITE = "video_layer_composite"
    BLACK_CANVAS_BACKGROUND = "black_canvas_background"
    VIDEO_HARD_CUT = "video_hard_cut"
    AUDIO_DECODE_EXACT_STREAM = "audio_decode_exact_stream"
    AUDIO_CONTRIBUTION_MIX = "audio_contribution_mix"
    CANONICAL_SILENCE = "canonical_silence"
```

旧`VIDEO_CANVAS_FIT`已随自动fit语义删除。

### 15.2 requirement DTO与参数矩阵

```python
@dataclass(frozen=True, slots=True)
class ProgramCapabilityRequirement:
    kind: ProgramCapabilityKind
    source: ProgramSourceKey | None = None
    conform: ConformPolicy | None = None
    display_transform: VideoDisplayTransform | None = None
    transform: ClipTransform | None = None
```

| kind | source | conform | display_transform | transform |
| --- | --- | --- | --- | --- |
| video decode | exact VIDEO | `None` | `None` | `None` |
| video sample conform | exact VIDEO | exact Core conform | `None` | `None` |
| display transform | exact VIDEO | `None` | exact Core transform | `None` |
| clip transform | exact VIDEO | `None` | `None` | exact `ClipTransform`（含identity） |
| layer composite | `None` | `None` | `None` | `None` |
| black background | `None` | `None` | `None` | `None` |
| hard cut | `None` | `None` | `None` | `None` |
| audio decode | exact AUDIO | `None` | `None` | `None` |
| audio mix | `None` | `None` | `None` | `None` |
| canonical silence | `None` | `None` | `None` | `None` |

其他参数组合构造即拒绝。Canvas、source ranges和silence reason已经在semantics中，不复制为自由参数。

requirement描述忠实执行需要的能力，不描述当前机器、实时deadline或交付设置。它不得包含PyAV、FFmpeg、codec provider、GPU型号、CPU feature、audio device ID、window handle、file handle或“available”布尔值。

### 15.3 requirement产生规则

| scope内语义 | 必须产生的requirement |
| --- | --- |
| 任一success，包括EMPTY/EOS/AFTER_EOS | 一项`black_canvas_background`，固定Canvas背景意图 |
| 每个实际选择的video层 | decode、sample conform、display transform、clip transform各一项；clip transform逐值携带该层`ClipTransform`（含默认identity） |
| 任一求值instant存在≥2个重叠视频层，或任一视频层`opacity < 1` | 整个scope一项无参数`video_layer_composite` |
| full/range存在相邻segment且video层identity/source或gap/content在边界改变 | 一项`video_hard_cut` |
| 每个实际选择的unique audio source | audio decode一项 |
| 任一instant两项及以上audio贡献 | 一项`audio_contribution_mix` |
| scope内任一gap、video-only或unlinked silence | 一项`canonical_silence` |

单层、identity Transform、opacity=1仍产生`video_clip_transform`；单层的移动/缩放/旋转不触发`video_layer_composite`。相同source、无参数能力按exact DTO去重；同一source的不同`ClipTransform`各自保留一项。Time求值只声明该instant所需能力，不因query之外未来cut增加hard-cut requirement；完整run preflight必须使用full或对应range。

### 15.4 规范排序

所有输出tuple都有唯一顺序：

1. segment按`timeline_range.start`；相同start非法，不设tie-break；
2. dependency按`(source.kind.value, asset_id, stream_id)`；
3. requirement先按以下固定rank，再按`asset_id, stream_id, display transform, conform.value, ClipTransform`：

```text
1 video_decode_exact_stream
2 video_sample_conform
3 video_display_transform
4 video_clip_transform
5 video_layer_composite
6 black_canvas_background
7 video_hard_cut
8 audio_decode_exact_stream
9 audio_contribution_mix
10 canonical_silence
```

4. issue按`(path, code.value, entity_id or "", related_entity_ids)`；
5. exact重复dependency/requirement/issue去重后保留一次。

每个dependency内部`required_facts`按§14.1的`ProgramResourceFact`声明顺序排序并去重；不得按调用方发现顺序输出。

上述所有字符串键按Unicode scalar value序列逐项升序比较，不使用locale、case folding或平台collation。optional requirement参数先规范为总序键：缺失ID/enum为`""`，缺失transform为`(-1, -1)`，存在transform为`(rotation_degrees_cw, 0或1的mirror)`；`Time`按精确有理数值比较。`ClipTransform`由精确`Fraction`四元组`(position_x, position_y, scale, rotation_degrees_cw)`加闭合布尔`mirror_horizontal`（规范为`0`/`1`）参与该总序；因此同一source的两个Clip只在镜像上不同时是两条不同requirement，不会被去重。由于每个capability rank的允许字段组合已经closed，这些sentinel只固定跨语言表示，不能形成新的合法DTO组合。

实现可以内部用dict/set加速，但不得把其迭代顺序泄漏到DTO。

## 16. 求值算法与确定性

### 16.1 固定阶段

三类入口共享以下阶段：

```text
1. 验证Project类型和Core完整合法性
2. 重算ProjectSemanticSnapshot并验证完整correlation/identity
3. 验证Time/range request
4. 按Timeline规范顺序扫描全graph的unknown语义
5. 按Timeline规范顺序扫描全graph的已知unsupported语义
6. 取得ProgramHeader和求值scope
7. 建立全部video边界、Audio Clip边界、scope边界 + EOS候选
8. 每个半开区间左端按§8选择全部有序video层
9. 按§26选择有序exact Audio contributions或规范静音
10. 生成最大连续segments或instant sample
11. 收集实际选择的dependency和requirement
12. 规范排序、去重、验证DTO组合并返回
```

步骤4–5扫描全graph，而不只扫描query命中的对象；这防止Time/range求值通过忽略其他合法节目对象而返回虚假成功。输出dependency仍只覆盖实际scope选择，因为unsupported/unknown Project不会产生success。

### 16.2 full、range、Time一致性

- full segment在任一`at`的选择必须与独立`evaluate_program_at(at)`逐值一致。
- range是full semantics与requested range的精确交集；首尾可裁剪span和source range，但不能改变content kind、source/link或能力含义。
- TimeRange跨hard cut/gap会输出相同顺序的多个segment；跨EOSinvalid。
- Preview和Export若对同一输入采用不同求值mode，其重叠部分仍必须逐值一致。

### 16.3 确定性定义

相同exact Project值、相同完整correlation和相同query必须逐值产生相同结果。结果不得依赖：

- dict/set迭代、JSON object key顺序或metadata插入顺序；
- Python对象地址、hash随机化、线程调度或调用次数；
- wall clock、随机数、process current directory、filesystem或网络；
- cache命中、consumer类型、realtime/offline政策、backend/provider或设备；
- error message文本。

Program metadata当前没有被Accepted Contract赋予节目语义；evaluator不得从任意metadata key发明effect、opacity、mix或geometry。未来赋予语义时必须通过同一program owner和closed DTO版本化扩展。

## 17. 历史linked-only semantic evaluation与consumer preflight分界（已由§26 Supersede）

| 情况 | semantic evaluation | resource dependency / requirement | Preview preflight | Export preflight |
| --- | --- | --- | --- | --- |
| Project/Sequence/graph identity错 | `invalid` | 无 | 不运行 | 不运行 |
| graph引用、Track kind、link、overlap非法 | `invalid` | 无 | 不运行 | 不运行 |
| audio-only、独立audio、TextClip | `unsupported` | 无部分结果 | 不运行 | 不运行 |
| 当前Contract不能认识的Core节目事实 | `unknown` | 无猜测 | 不运行 | 不运行 |
| empty Sequence | success，EMPTY且`EOS=0` | Canvas intent，无source | 可显示empty/EOS | 按`EDL-REQ-019`在Export preflight阻塞空交付 |
| source文件缺失/offline | success且语义不变 | exact source dependency | blocked/恢复面 | blocked/恢复面 |
| binding为`None`或物理binding mismatch | success并保留exact声明 | `exact_stream_binding` | blocked，不猜流 | blocked，不猜流 |
| media revision changed/stale/unverified | success且不改source选择 | `stable_media_revision` | changed/stale阻塞；unverified在fresh完整evidence下可admit | Export同样只阻塞changed/stale/不完整证据，不因baseline为空单独阻塞 |
| Core缺coded size/source PAR | success且Canvas意图完整 | geometry facts + Canvas fit capability | 观察后通过或阻塞 | 观察后通过或阻塞 |
| decoder/provider不可用 | success且requirements不变 | decode capability | realtime可blocked | offline可blocked或由另一明确能力通过 |
| GPU不满足 | success且requirements不变 | transform/fit/cut能力 | 可blocked | 可由CPU/offline实现通过；语义不变 |
| audio device不可用 | success且audio语义不变 | audio/silence requirements | blocked或仅按独立已授权monitor政策处理 | 与设备无关，仍检查offline audio执行 |
| delivery codec/size/color/caption能力不足 | success且Program不变 | 共同Program requirements不变；Delivery request专属要求不进入Program | 通常不适用 | Delivery preflight blocked，不改节目/设置 |
| target/磁盘/权限/覆盖变化 | success且Program不变 | 不属于Program dependency | 不适用 | Delivery preflight/runtime处理 |

realtime与offline结果可以不同，只因为它们观察的能力和policy不同。两端不得改变semantics/dependencies/requirements，也不得以“Preview近似”或“Export fallback”生成第二份节目。

## 18. revision correlation与cache矩阵

### 18.1 correlation矩阵

| 场景 | 结果correlation | consumer接受规则 | 结论 |
| --- | --- | --- | --- |
| 同session、同revision、同snapshot | 与expected逐值相等 | 可进入preflight | fresh语义输入 |
| 同session已有新revision | 旧result仍回传旧revision/snapshot | 与current expected不等，拒绝 | 旧结果不能覆盖新Project |
| 新session、裸revision数字相同 | `session_id`不同 | 拒绝 | 不跨session比较裸revision |
| Save后Project语义未变 | Program correlation可相同 | Program可复用；path/media context另行preflight | 不伪增Project revision |
| Export冻结旧输入，当前session后来推进 | job保存旧Project + 旧完整correlation | 只与job frozen expected比较，可接受 | 旧job合法但不是current Project fresh结果 |
| Retry旧Export request | 继续使用原frozen correlation | 与原request比较 | 不读取当前Project |
| cache保存旧结果 | key含旧完整correlation/query | current key不匹配即miss/拒绝 | 不能冒充fresh |

### 18.2 cache不是owner

本Contract不要求实现cache。未来cache必须：

- 可完全删除并由exact输入重建；
- key至少包含Contract版本、完整`ProgramInputCorrelation`、evaluation mode及exact Time/range request；
- snapshot比较遵守完整bytes规则，不能只用sha256；
- 命中与否不改变结果值、排序、错误分类或副作用；
- 不保存可变Project、file handle、decoder、GPU、device或consumer readiness作为Program真相；
- Export frozen input与current Project使用不同接受域，不共享可冒充fresh的key。

## 19. Preview与Export消费义务及现有primitive处置

### 19.1 共同消费义务

Preview和Export必须消费同一`ProgramEvaluationSuccess.semantics`、`source_dependencies`和`capability_requirements`。adapter只可以：

- 把media/backend观察转换为后继preflight证据；
- 把已经通过preflight的Program DTO交给调度/renderer；
- 应用明确的monitor-only观察偏好或Delivery request；
- 映射错误呈现，但不得解析英文message决定节目。

adapter不得重新遍历Track/Clip/link来选择visible video、audio、gap、EOS、Canvas或source mapping。

### 19.2 当前有限primitive

| 当前能力 | 当前价值 | Program实现后的唯一允许定位 | 禁止定位 |
| --- | --- | --- | --- |
| Core `resolve_video_at()` | 已验证frame mapping、conform与bottom-to-top layers | 可由`movix.program.evaluation`内部复用；必须先服从本文全graph admission和统一结果DTO | Preview/Export直接组合它形成最终节目真相 |
| app `resolve_preview_audio_at()` | 已验证Program contribution投影、规范静音、半开边界 | app只消费Program结果并把零/一项投影到执行请求；多项必须等待shared mixer capability | 作为app私有Program owner、Timeline/link遍历或fallback |
| Export `build_export_plan()` partition | 已验证grid、最大segment、source revision request与冻结 | ExportPlan vNext复用grid/preset/revision/execution primitive，但节目partition和source选择改消费Program语义 | Export继续直接遍历graph建立最终节目真相 |
| 当前`ExportPlan`/Preview coordinator | 当前产品运行事实 | 消费Program结果、shared preflight与既有lifecycle；多贡献缺mixer时明确阻塞 | 与新program路线长期双跑、异常fallback或按consumer选择owner |

迁移必须是明确cutover：不得在新evaluator失败时调用旧resolver“尽量返回”，不得按Project schema、feature flag、consumer或异常类型保留双Program owner。本任务已完成cutover；旧路线只保留在带有Historical/Superseded标记的章节与Git记录。

## 20. 语言无关fixture格式

### 20.1 schema

当前向量目录：

```text
tests/vectors/program_semantics/v0_1/
```

固定schema：

```text
movix.program_semantic_evaluation.vector.v0.1
```

每个fixture自包含。下列JSON只展示固定外层shape和test-control位置，为避免复制完整Project/DTO而有意缩略，**不是可执行fixture**；真实文件不得保留缩略`project`或部分`expected`：

```json
{
  "vector_schema": "movix.program_semantic_evaluation.vector.v0.1",
  "name": "linked_av_hard_cut",
  "project": { "schema": "movix.project.v0.4" },
  "correlation": {
    "session_id": "session-a",
    "project_revision": 7,
    "project_id": "project-a",
    "sequence_id": "sequence-main",
    "graph_id": "timeline-main",
    "snapshot_mode": "computed_exact"
  },
  "cases": [
    {
      "name": "cut_selects_right",
      "pse_ids": ["PSE-009"],
      "operation": "time",
      "query": { "at": { "value": 2, "timescale": 1 } },
      "assert_read_only": true,
      "expected": { "status": "success", "state": "content" },
      "consumer_assertion": "preview_export_same_program"
    }
  ]
}
```

fixture外层恰有`vector_schema`、`name`、`project`、`correlation`和`cases`；不再保存document级`pse_ids`。每个case必须包含`name`、非空`pse_ids`、`operation`、`query`、`assert_read_only`和完整`expected`。`pse_ids`中的每项必须是`PSE-001`–`PSE-036`之一，同一case内不得重复；它只建立Contract矩阵行与实际case/operation的精确关联，不进入`project`、`expected`、Program API或consumer字段。

`snapshot_mode`、`input_variant`、`consumer_assertion`、`correlation_overrides`、`geometry_cases`、`additional_evaluations`和`resource_observation_variants`只属于测试adapter控制，不是Program API或Project JSON字段：

- `computed_exact`要求adapter用Core规范算法计算并传入完整snapshot；
- `snapshot_mismatch`构造合法但不匹配的correlation；
- `core_corruption`只用于验证invalid，沿用现有media-time vector的测试内存破坏约定；
- `forward_unknown`注入一个“Core验证可接受、Program v0.1不认识”的测试double，只验证unknown拒绝，不伪装当前Project JSON支持该对象；
- `preview_export_same_program`要求两个consumer projection adapter消费同一个success DTO并逐值保持semantics/requirements；
- `geometry_cases`显式执行`PSE-023`的纯公式矩阵，`consumer_assertion`显式执行`PSE-024`的projection证明；二者不得仅借普通evaluator operation冒充已执行；
- `additional_evaluations`在同一case内保存额外完整Project与完整expected并实际求值；`resource_observation_variants`显式执行资源观察矩阵。它们都不建立第二种fixture schema。

### 20.2 基础表示规则

- Time固定为最简`{"value": int, "timescale": positive-int}`。
- TimeRange固定为`{"start": Time, "duration": positive-Time}`；invalid range query仍使用独立`start/duration`请求字段。
- FrameRate和Fraction固定为`numerator/denominator`，不使用float。
- enum比较wire value；ID、URI、path逐字符串比较，不做本地平台规范化。
- 每个case重新加载Project，禁止case间共享mutation。
- `assert_read_only: true`比较求值前后重新创建的完整Core semantic snapshot，逐值验证`schema`、`sha256`和`normalized_bytes`，不得比较同一snapshot引用。对Core snapshot按设计拒绝的corruption测试seam，必须在应用变体后以完整规范Project document bytes作为等价oracle，并在测试中说明原因。
- expected必须比较完整result kind、correlation echo、header、segments/instant、dependencies、requirements及issue code/path；不比较英文message。
- `expected`按本文DTO字段名直接投影：concrete result DTO不增加隐藏wrapper，`None`写`null`、tuple写有序JSON array、enum写wire value、固定default字段也不得省略；`correlation: "echo_input_exact"`可以作为test adapter断言指令，但不能替代逐字段比较实际echo。
- tuple顺序必须逐项比较，不能转set后比较。

## 21. 历史linked-only实现的平台无关测试矩阵（已由§26 Supersede）

| 向量ID | 输入重点 | mode | 期望 |
| --- | --- | --- | --- |
| `PSE-001` | 空Sequence | full/Time | full empty；`at=0`为EMPTY；`at>0`为AFTER_EOS |
| `PSE-002` | 首个video前gap、两个video间gap | full/Time | gap segment/instant，black Canvas intent + program_gap silence |
| `PSE-003` | 非空节目exact EOS与EOS之后 | Time | EOS与AFTER_EOS分离，无最后帧残留 |
| `PSE-004` | video-only Asset持续到EOS | full/Time | VIDEO_ONLY + video_only_asset silence覆盖节目尾部，到EOS即停止 |
| `PSE-005` | Asset有audio stream但visible video未link且持续到EOS | full/Time | VIDEO_ONLY + visible_video_unlinked silence覆盖节目尾部，不猜stream |
| `PSE-006` | 一个或多个audio Clip且无video Clip的audio-only Project | full/Time | 恰一项unsupported/audio_only_program，不重复独立audio issue，不伪装gap |
| `PSE-007` | video + 独立audio Clip | full | unsupported/independent_audio_clip，无部分video结果 |
| `PSE-008` | 含非零video/audio presentation offset的linked A/V | full/Time | VIDEO_AUDIO，exact link/source/Asset presentation mapping |
| `PSE-009` | 相邻linked A/V hard cut | full/Time | 左闭右开，切点选右link，不合并identity |
| `PSE-010` | 两个Video Track重叠 | full/Time | Timeline tuple后项top-visible；输出顺序稳定 |
| `PSE-011` | top-visible unlinked遮住lower linked | full/Time | 上层video + silence；lower audio不穿透 |
| `PSE-012` | top layer结束后lower恢复 | full/Time | 新segment恢复lower video/exact link |
| `PSE-013` | `ConformPolicy.NONE` known/unknown cadence | Time | exact sample；unknown cadence保留dependency/source_frame None |
| `PSE-014` | nearest down/up/half earlier/end clamp | Time | 与Core既有规则逐值一致 |
| `PSE-015` | range跨hard cut | range | 成功，多segment连续partition |
| `PSE-016` | range跨gap | range | 成功，content/gap/content顺序准确 |
| `PSE-017` | range ending at EOS | range | 成功且不产生EOS segment |
| `PSE-018` | range跨EOS、start==EOS、after EOS | range | 分别typed invalid，无裁剪/部分结果 |
| `PSE-019` | zero/negative duration、negative start/time | Time/range | `range_empty/range_reversed/negative_time` |
| `PSE-020` | horizontal/vertical Canvas | full | exact ProgramCanvas，方向不由preset/window改写 |
| `PSE-021` | rotation/mirror source | full/Time | transform逐值保留；mirror后rotate语义 |
| `PSE-022` | Core无coded size/source PAR | full | success + geometry dependencies + video_canvas_fit requirement |
| `PSE-023` | fit/center/black公式 | pure DTO/formula | 横竖、旋转与非方形PAR；不crop/stretch |
| `PSE-024` | gap、真实黑frame标记、fit黑边 | projection | 三类状态依据semantic kind/source存在性区分 |
| `PSE-025` | wrong Project/Sequence/graph identity | all | typed invalid，对应expected/actual identity |
| `PSE-026` | snapshot mismatch、非法graph/link/reference | all | typed invalid，无部分结果，输入只读 |
| `PSE-027` | TextClip | all | **Historical / Superseded（v0.11）**：`TextClip` 与 Subtitle-only Clip 已随 Caption cutover 删除，`ProgramUnsupportedCode`/`ProgramEvaluationUnsupported` 与 `pse_027_text.json` 同批移除；字幕不再是 unsupported Program 内容，改由 `ProgramCaptionLayer` 表达（[Caption Contract §8](../captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)）。本行只保留历史语义，当前 reader/求值器不接受该输入 |
| `PSE-028` | forward Core object/enum | all | typed unknown，不fallback |
| `PSE-029` | unbound、missing media、stale observation | full | semantic success逐值不变；差异只在后继preflight向量 |
| `PSE-030` | 同session同revision/new revision | all | exact correlation接受/拒绝矩阵 |
| `PSE-031` | 新session裸revision相同 | all | session mismatch使旧结果stale |
| `PSE-032` | Export冻结旧输入/current Project推进 | full | frozen job仍匹配旧correlation，不能冒充current |
| `PSE-033` | cache旧结果 | all | key mismatch；命中/未命中结果等值 |
| `PSE-034` | Unicode ID、metadata key顺序、内部dict/set discovery顺序及optional排序字段变化 | full | 按固定scalar/sentinel规则得到逐值相同DTO及tuple顺序 |
| `PSE-035` | 同一success供Preview/Export projection | full/range/Time | semantics/dependencies/requirements完全相同 |
| `PSE-036` | range起点不对齐edit frame | range/Time | 首个video sample保持Sequence绝对frame phase；range裁剪不重置source/sample mapping |

本表中的`all`固定表示`full`、`Time`和`range`三种operation全部实际执行。向量测试必须维护显式expected coverage matrix，并验证无缺号、无未知ID、case名称全局唯一、case内`pse_ids`唯一，以及不存在重复的`PSE ID + operation + canonical query`；仅比较PSE ID集合不构成覆盖证明。

consumer preflight后继矩阵还必须在同一`PSE-035`Program结果上覆盖：能力相同则结论含义一致；realtime不足/offline满足及其反向场景只改变各自preflight结果。

## 22. 未来扩展点与版本纪律

- audio mix、color、effects、titles/captions必须扩展同一个`movix.program` owner、相同correlation和共同consumer路径。
- 新能力必须新增明确领域类型、closed enum、组合不变量、capability词汇和语言向量；不得向现有DTO塞万能dict、plugin payload、opaque callable或假字段。
- 首版没有audio mix bus、color pipeline、effect stack、title/caption render instruction；本文不得被引用为这些能力已支持。
- 新语义如果改变ProgramSettings/graph owner、持久schema或依赖方向，先回到对应Contract/Architecture/ADR；不能埋入consumer adapter。
- 扩展后Preview和Export仍必须消费同一program结果；不得以专业能力复杂为由拆成两套最终节目解释。

## 23. Product追踪、当前差距与实施停止线

| Product锚点 | 本Contract固定什么 | 本Contract仍不完成什么 |
| --- | --- | --- |
| `PM-REQ-005`–`006` | exact current Sequence、ProgramSettings/Canvas与Program truth owner | Program Monitor接线与可见体验 |
| `PM-REQ-059`–`072` | 同一节目时间、hard cut、video-only/audio-only分类、gap/EOS/empty | transport、clock、buffer、device、完整audio-only执行 |
| `PM-REQ-091`–`098` | Canvas、transform、fit/center/black与Preview/Export共同语义 | 实际pixel render、color/effects/text |
| `PM-SC-017`–`025` | 可转为语言向量的hard cut、A/V、gap/EOS状态 | 产品播放验收；当前Core未提供独立节目duration，因此不宣称已能author `PM-SC-025`的contentless trailing gap |
| `PM-SC-040`–`043` | Canvas构图意图、geometry dependency和状态区分 | Qt视觉接线与人工smoke |
| `EDL-REQ-016`–`025` | exact Sequence、`[0,EOS)`、冻结correlation、Canvas/program semantics | Delivery request、目标确认、preflight、publication |
| `EDL-SC-001`–`003` | full semantics、empty/unsupported typed输入 | 实际Export阻塞UI和文件结果 |

本文已经Accepted；当前实施顺序与状态是：

1. `movix.program`实现与语言向量：`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`实现完成，`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`；
2. Preview/Export Consumer Preflight / Adapters Contract设计：已经Accepted；baseline、`movix.preflight`实现、consumer preflight与v0.4-only cutover已完成，001D2自动门与001D4正式`movix`入口人工复验均通过；
3. 当前preflight与Expected Media代码已存在，v0.4-only reset已经Accepted，唯一observation owner及全部consumer原子cutover已完成并通过001D4正式`movix`入口人工复验；完整Media Product仍未完成；
4. 后继preflight已服从其§19 reset：v0.4-only reader、unverified fresh admission、Accept路线删除与全部consumer已在同一原子changeset收口；完整Media Product仍是后续独立产品能力；
5. Monitoring与ExportPlan vNext的完整Product范围仍未完成；本批v0.4-only consumer接线、自动回归和正式`movix`入口人工复验已通过。

本文已经Accepted，但接受本身不授权实现；本次独立实施授权已经完成`movix.program`完整实现、公开导出和公共导入测试，因此已同步package `__init__.py`、精确47项`__all__`及[Python Package API Maps](../PYTHON_PACKAGE_API_MAPS.md)。代码`__all__`始终是当前公开面的oracle。

## 24. 当前linked-only实现的反向检查（目标由§26 Supersede）

| 检查问题 | 结论 | Contract依据 |
| --- | --- | --- |
| 状态/结果矩阵是否穷尽合法组合 | 是；Time、range、segment、instant和四类结果均有closed矩阵 | §7.4、§10、§13 |
| DTO能否表达video-only、audio-only、gap、empty、EOS及非法/未知 | 是；audio-only以typed unsupported检测值表达，不能伪成功 | §9.3、§10、§12–§13 |
| 外部副作用边界是否明确 | 是；只读、无回调/I/O/revision推进 | §3.3 |
| revision correlation能否防止旧结果冒充fresh | 是；session + identities + revision +完整snapshot逐值接受 | §5、§18 |
| Canvas意图是否与媒体/backend观察分离 | 是；Core transform/Canvas留在语义，coded raster/PAR为依赖 | §11、§14、§17 |
| Preview/Export是否仍可能借adapter建立私有节目解释 | Contract禁止；旧primitive有明确降级/cutover定位 | §19 |
| 是否存在fallback、双owner或静默删减 | 否；失败无部分结果，旧路线不得作为fallback | §10.4、§19.2 |
| Contract是否能直接转化为平台无关测试向量 | 是；schema、表示和36项矩阵已固定 | §20–§21 |
| 是否有关键决定以TBD/implementation-defined逃避 | 否；首版范围、排序、range、audio-only、geometry和结果优先级均已关闭 | §2、§7–§16 |

## 25. 已知风险与审核结论

- Core当前不拥有source coded raster/PAR，因此首版所有selected video都会携带geometry dependency；consumer preflight未完成前不能宣称Canvas已可执行。
- 当前Core以`Timeline.duration`的最大item end为EOS，且没有独立节目duration。本文关闭的政策是绝不由marker、preset或cache合成尾部；当前supported graph可表达内部gap及持续到EOS的video-only/unlinked静音，但不据此宣称已能author `PM-SC-025`的contentless trailing gap。该Product模型缺口不影响首批共享求值Contract，但会继续阻塞对应Product完成状态；若未来补充duration owner，必须先更新Core/Product Contract，再由同一program owner消费。
- 当前合法v0.4 Project没有正常`unknown`路径；unknown DTO与forward fixture只防止未来Core扩展被静默忽略，不代表当前存在未知成功语义。
- 全graph admission会把当前旧resolver曾忽略的TextClip/独立audio明确升级为unsupported；这是防止静默删减的有意Contract差异，后继consumer cutover必须以新向量证明，不得双跑fallback。
- 纯求值初版可能需要扫描全graph；没有性能证据前不得以增量cache换取语义分叉。cache不是实现前置。
- 本批Preview/Export consumer preflight及真实产品接线已完成；renderer和完整Preview/Export/Media Product仍未完成。这些后继状态不影响本文作为Program领域Contract的既有Accepted状态，也不得被扩写为完整Product完成。

Program Semantic Evaluation本身不存在需要保留的TBD、第二owner、兼容双路线或数据损坏风险；`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`的Program实现、公开面、语言向量与战略接受保持有效。后继preflight/Expected Media代码已经完成v0.4-only reset、唯一observation owner接线、Accept/legacy删除及最终consumer cutover，并通过001D4正式`movix`入口人工复验；不能由Program或本批cutover完成倒推完整Media Product完成。

## 26. Accepted后继：独立节目音频

### 26.1 状态、Supersede范围与owner

`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`接受以下后继边界，并在目标行为上Supersede §§2.2–2.3、§§8.3–10、§§12–17、§§19–25中依赖linked original audio、singular audio或audio-only unsupported的规定：

- `movix.program`仍是Program语义、audio contributions集合、source dependency和平台无关capability requirement的唯一owner；不建立第二Program DTO、Preview私有节目解释或Export私有节目解释。
- Core仍拥有Project、唯一Sequence/Timeline graph、Track、Clip、Stream与`AVClipLink`。`AVClipLink`只表达共同编辑关系，不进入Program contribution、dependency、capability或执行DTO。
- Media admission/preflight仍拥有exact Stream binding、物理首PTS、Core presentation offset、sample rate、expected/observed revision及其比较；Program只声明每项exact Audio Stream及其所需事实。
- Preview与Export继续逐值消费同一Program结果；实时与离线backend可给出不同能力证据，但不能改变贡献集合或节目时间映射。
- 本接受登记不新增持久schema。v0.4中合法Audio Track `MediaClip`已经足以表达audio-only、独立audio和linked audio；unlink只删除既有link关系，不改Clip、Track、range、source或Asset引用。

§§2–25及其中的47项公共面是**VERIFIED historical linked-only implementation**，不是当前公开路线；它们已在本任务的单次破坏性cutover中按ADR-0006替换。当前代码只保留本节定义的DTO/enum/capability与全部consumer唯一路线，不保留兼容字段、双跑、fallback或第二DTO。

### 26.2 唯一节目选择与有序贡献

对full、range和Time三类求值，视频继续按§8选择可选的有序`ProgramVideoLayer`/`ProgramInstantVideo`集合（含多层叠加）。音频独立执行以下规则：

1. 在query scope内扫描全部Audio Track的合法Audio `MediaClip`，不先选择video，也不遍历`AVClipLink`。
2. 当前节目时刻覆盖的每个合法、按当前Project节目控制仍可听的Audio Clip形成一项贡献。当前Project节目控制为持久Clip/Track `muted`与Track `soloed`：Clip mute只排除该Clip；Track mute排除整条Audio Track；任一Audio Track soloed时只保留solo Track。mute优先于solo，派生筛除不得写回其他Track。solo scope是本Sequence的全部Audio Track（含空Track），不受query范围、可见lane或linked显示压缩限制。未设置任何Audio mix控制时，每个覆盖时刻的Audio Clip均形成贡献。
3. 每项贡献的source必须是该Clip引用Asset中的exact Audio Stream；source mapping固定为`clip.source_range.start + (program_time - clip.timeline_range.start)`，不借用video frame、video presentation offset或link identity。
4. contribution tuple按Core `Timeline.tracks`的规范tuple顺序排列；同一Track内按规范item顺序，稳定tie-break为`timeline_range.start`后`clip_id`。同轨重叠仍由Core完整性规则拒绝，不能靠排序选择赢家。
5. segment边界是query边界、video选择变化以及所有Audio Clip起止边界的有序并集。相邻segment只有在video、全部贡献identity与各自affine source mapping均连续时才能合并。
6. unlink前后Clip与Track未变，因此有序贡献、source dependency、capability requirement和可听节目结果必须逐值不变；只有Core编辑关系及Timeline组合显示改变。

target content组合固定为：

| video | `audio_contributions` | `ProgramContentKind` | 结果 |
| --- | --- | --- | --- |
| `None` | `()` | `GAP` | 规范静音 |
| 有 | `()` | `VIDEO_ONLY` | 视频 + 规范静音 |
| `None` | 非空 | `AUDIO_ONLY` | 合法成功节目内容 |
| 有 | 非空 | `VIDEO_AUDIO` | 合法成功节目内容；是否linked不参与分类 |

空Project仍以`eos == 0`和空segments表达；EOS/AFTER_EOS不携带旧贡献。零贡献是absence的规范静音，不再需要`visible_video_unlinked`等依赖link的silence reason。

### 26.3 同一DTO家族的原子目标形状

后继cutover修改现有Program DTO家族，不并列创建v2/adapter/shadow DTO。目标形状锁定为：

```python
@dataclass(frozen=True, slots=True)
class ProgramAudioSpan:
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange


@dataclass(frozen=True, slots=True)
class ProgramSegment:
    timeline_range: TimeRange
    content_kind: ProgramContentKind
    video: ProgramVideoSpan | None
    audio_contributions: tuple[ProgramAudioSpan, ...]


@dataclass(frozen=True, slots=True)
class ProgramInstantAudio:
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    program_time: Time
    source_time: Time


@dataclass(frozen=True, slots=True)
class ProgramInstantSemantics:
    header: ProgramHeader
    at: Time
    state: ProgramTimeState
    content_kind: ProgramContentKind | None
    video: ProgramInstantVideo | None
    audio_contributions: tuple[ProgramInstantAudio, ...]
```

因此目标`ProgramAudioSpan`/`ProgramInstantAudio`不含`link_id`、`linked_video_source`或linked kind。`ProgramAudioKind`、`ProgramSilenceReason`、`ProgramAudioSilence`、`ProgramSegmentAudio`与`ProgramInstantSilence`已随原子cutover删除；`AUDIO_ONLY_PROGRAM`和`INDEPENDENT_AUDIO_CLIP`已从`ProgramUnsupportedCode`删除，`TEXT_CLIP`继续按当前Contract typed阻塞。当前精确公开面已由owner module、package `__all__`、Contract测试和API Map同步为42项（§28执行窗口另加6项，合计48项）。

### 26.4 dependency与capability

每项scope内实际贡献产生exact AUDIO `ProgramSourceDependency`，包含现有`MEDIA_BYTES`、`EXACT_STREAM_BINDING`、`STABLE_MEDIA_REVISION`和`AUDIO_PRESENTATION_TIMING`事实；相同source按现有规则去重。link、关联video及其资源事实不得因音频贡献而加入dependency。

目标capability规则固定为：

| scope内贡献数量 | capability requirement |
| --- | --- |
| 任一时刻零项 | `CANONICAL_SILENCE`，按当前无参数规则去重 |
| 每个unique exact Audio source | `AUDIO_DECODE_EXACT_STREAM` |
| 任一时刻恰有一项 | 不要求mixer；该项可由exact-stream decoder执行 |
| 任一时刻两项及以上 | 整个求值scope恰一项`AUDIO_CONTRIBUTION_MIX` |

`AUDIO_CONTRIBUTION_MIX`加入同一`ProgramCapabilityKind` closed词汇，且`source/link_id/conform/display_transform`均为`None`。`LINKED_AUDIO_TIME_MAPPING`及requirement DTO的`link_id`参数随原子cutover删除。Program只声明多贡献必须共同合成，不决定DSP算法、sample format、latency、线程或provider。

### 26.5 Preview/Export最终preflight与执行边界

- Preview与Export的共同preflight接收完全相同的contributions、dependencies和requirements。每项exact requirement仍需一项对应evidence。
- 已知不支持或未知（显式`null`）的observed Audio `channel_count`由shared media evidence/preflight以typed `media_audio_layout_unsupported`/`media_audio_layout_unknown`在任何decoder/coordinator/backend启动前阻塞；Program不改变contributions，consumer不自行取前两声道或fallback。
- Preview realtime与Export offline evidence对`AUDIO_CONTRIBUTION_MIX`均可为`SUPPORTED`；共享`movix.media` mixer编排入口（DSP执行owner为Rust `movix._native.NativeAudioMixer`；见[Audio Playback Resolution §14](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)）已真实执行完整有序贡献。任一consumer仍须提供自己的executor evidence，缺证据、缺依赖或自身backend不支持时以existing`CAPABILITY_UNSUPPORTED`或`CAPABILITY_UNKNOWN`进入`BLOCKED`。
- 被阻塞的consumer不得启动coordinator、decoder、renderer/backend或输出I/O；不得选择第一项、顺序播放各项、让lower/upper Track静默消失，也不得把多项误当规范静音。
- realtime与offline可以独立达到`SUPPORTED`，所以一端可READY而另一端BLOCKED；READY端仍执行同一Program集合，不得改变语义以迁就自身backend。
- Preview与Export都是共享mixer的真实consumer但不拥有Program语义：mixer不重新解释contributions。共享DSP owner、算法、内部格式、latency和依赖选择已在[Audio Playback Resolution §14](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)收口`FRONTIER-MIXER-DSP-OWNER-001`。

### 26.6 失败、取消、降级与隐私矩阵

| 情况 | owner与结果 | Diagnostics/恢复 |
| --- | --- | --- |
| audio-only或独立Audio Clip，零/一贡献且全部事实与能力ready | Program success；对应consumer可执行 | 不产生失败日志；零项规范静音、一项exact decode |
| 两项及以上且mixer evidence unsupported/unknown | Program success + `AUDIO_CONTRIBUTION_MIX`；对应final preflight `BLOCKED` | 复用现有Preview admission或Export preflight/plan失败入口及既有恢复动作，不启动runtime |
| READY后exact audio decode或共享mixer执行失败 | Program不变；由对应runtime/backend失败 | Preview优先复用`preview_playback_failure`，Export优先复用`export_backend_failure`；不得新增audio日志路线 |
| 用户取消、切标签、关闭或请求stale | 对应consumer按既有generation/correlation取消或丢弃 | 取消不是失败；不得写Project/history/dirty或产生误导性failure |
| Preview明确进入既有visual-only政策 | Program audio及requirements保持不变，显式notice | 只允许既有可见降级；不得把mixer缺失或decode失败静默降成无声成功。Export无对应降级 |
| binding、timing、sample rate或revision不匹配 | Media admission/preflight阻塞，不改变Program选择 | 复用现有typed source fact issue与既有Diagnostics grammar |
| 日志与导出支持包 | 只记录既有strict Entry允许字段 | 复用唯一observer/runtime/writer/redactor和四profile；URI、路径、binding、provider message与媒体内容继续按现有redaction/grammar处理 |

### 26.7 cutover、验证与完成线

后继实现必须遵守以下顺序；本任务已完成步骤1–3：

1. 稳定地基：在现有owner内准备最终贡献算法、DTO构造不变量和exact-stream decoder port；不得公开候选API或切换consumer。
2. 消费者就绪：Preview/Export真实consumer能够读取最终tuple并对`AUDIO_CONTRIBUTION_MIX`提供closed evidence；仍不改变当前公共Program DTO。
3. 原子接线：已同批替换Program DTO/enum/capability及全部consumer，切换source-independent decoder请求，删除linked-only resolver、link-derived dependency、旧unsupported oracle和cross-video audio验证；已同步`__all__`、API Map、Contract测试与测试向量，不保留兼容字段或fallback。
4. 产品闭环：通过正式`movix`入口验证linked A/V共同编辑/组合显示、unlink前后声音一致、audio-only/独立audio、零/一贡献，以及多贡献按同一共享mixer在Preview/Export执行。

独立音频代码路径已实现，多贡献共享mixer已由后继`movix.media`实现并接入两端；步骤4的正式`movix`入口人工验收仍是Product完成门。Timeline unlink产品入口、Diagnostics/application entry和完整Audio/Preview/Export Product不属于本次实现。

### 26.8 当前实现证据

- 当前`movix.program.__all__`为48项（含§28执行窗口6项）；公开面不含`ProgramAudioKind`、`ProgramSilenceReason`、旧silence DTO或`link_id`/关联video字段。
- full、range和Time求值均扫描独立Audio Track，按Timeline规范顺序产生零、一或多项贡献；多项只产生一个`AUDIO_CONTRIBUTION_MIX` requirement，由共享`movix.media` mixer编排入口在Preview/Export各自READY后执行完整有序贡献（DSP执行owner为Rust `movix._native.NativeAudioMixer`）。
- 当前测试覆盖audio-only、独立Audio Clip、linked/unlink等值、贡献边界、instant、dependency、capability、source revision、取消/stale及公共导入；多贡献求与/饱和/block独立/失败不补零由`tests/media/test_audio_mix.py`覆盖。完整自动门和正式入口人工门仍按本任务验证计划执行。

### 26.9 当前语言无关向量覆盖

§20的`movix.program_semantic_evaluation.vector.v0.1`与30份fixture继续作为当前跨语言oracle；原子cutover迁移其完整`expected`，没有删除runner或以Python单测替代。§21旧linked-only矩阵只保留历史编号背景，下列行是这些PSE编号的当前音频解释：

| 向量ID | 当前期望 |
| --- | --- |
| `PSE-002`、`PSE-004`、`PSE-005` | 零audio contribution以空tuple表达规范静音，不再输出link-derived silence DTO/reason |
| `PSE-006` | audio-only full/Time均成功；video为空，Audio Clip按Timeline范围形成有序contributions |
| `PSE-007` | video与独立Audio Clip共同成功；audio不要求link |
| `PSE-008`、`PSE-009` | hard cut与presentation mapping逐项来自Audio Clip/Stream；link不进入DTO、dependency或capability |
| `PSE-010`、`PSE-011`、`PSE-012` | top-visible规则只选择video；独立audio contribution不因video overlay被压制或恢复 |

runner必须继续逐值比较tuple顺序、exact rational、dependency、capability、issues与correlation；任何`audio` singular字段、silence DTO/reason、Program `link_id`、linked-video字段或audio-only/independent-audio unsupported oracle均为非法旧路线。

## 27. 复合 Clip / Element 的节目语义（`OPEN-087`，技术契约已收口）

本节把 [Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 的复合 Clip 模型收口为 Program 语义。状态：**已实现并接线**（内建 Element 级贡献算法）。本节取代 §8、§9、§26 中按 “linked original audio” 解释贡献的部分：贡献由 Element 产生，不再由 link 推导。

### 27.1 贡献来源

- 视频贡献只来自 `kind="video"` Element；音频贡献只来自 `kind="audio"` Element；字幕 Element 在第一版不产生任何 Program 贡献（§15.3 延期）。
- `ProgramVideoSpan` 与 `ProgramAudioSpan` 增加必填 `element_id`，与 `clip_id`、`track_id` 一起构成贡献 identity。`clip_id` 仍是容器 identity，只用于定位 Clip 与持久引用；不得用 `clip_id` 替代 `element_id` 做 capability、dependency、缓存或诊断的 key。
- 音频 Element 的 `muted=true` 使其不产生贡献；该过滤与 `Track.muted`、`Track.soloed` 过滤独立叠加，结果只影响贡献集合，不改变内容 EOS、视频贡献或任何持久字段。
- 一个 Clip 中若有多个音频 Element，它们各自产生贡献并全部进入共享 `movix.media` mixer 编排入口（DSP执行owner为Rust `NativeAudioMixer`）；不再有 “linked original audio / canonical silence” 的推导分支。

### 27.2 视觉层序

- 同一 Timeline instant 的视觉候选按 `(track 在 `timeline.tracks` 中的索引升序, Element 在 Clip `elements[]` 中的索引升序)` 排列；最后一项是顶层。当前实现已从单 top-visible 切换为**有序多层集合**：`ProgramSegment.video_layers` / `ProgramInstantSemantics.video_layers` 携带全部重叠视频层，每层含其 Clip 的静态 `ClipTransform`/`opacity`/`blend_mode`（§8.3）。这与 Core display transform 先执行、再应用用户 Clip Transform 的固定顺序一致。
- 多视频不再只是“合法但不参与画面”：多层重叠是 Program 的合法成功语义，并由 `VIDEO_LAYER_COMPOSITE` capability 声明共享合成需求；层外透出下层、全部层未覆盖为黑底由 consumer 共享 compositor 执行（[Effects Contract §6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)）。
- `primary_element_id` 不参与层序计算，也不让其它视频 Element 停止参与节目输出；它只服务默认呈现与名称来源（`TE-REQ-141`）。
- Core `resolve_video_at` 与 `resolve_clip_video_sample` 的查找必须从 `TrackKind.VIDEO` 改为 `TrackKind.MEDIA` 并遍历 Clip 内的视频 Element；`ResolvedVideoLayer` 增加 `element_id`。filmstrip/resolver 的逐值一致性测试继续作为同一 oracle。

### 27.3 音频混合与 Track 控制等价

- `Track.muted`/`Track.soloed` 对 `MEDIA` Track 的语义是过滤该轨音频 Element 的贡献；对视频贡献与字幕无影响。`SUBTITLE` Track 的这两个值必须为 `false`（Core/JSON 已拒绝 `true`）。
- solo 语义保持现状：任一 Track `soloed=true` 时，只有 `soloed=true` 的轨音频 Element 产生贡献；`muted=true` 的 Track 即使 soloed 也不产生贡献；Clip/Element 级 `muted` 在 solo 轨内仍生效。
- **Detach 输出等价规则（按目标 TrackKind）**：Media 承接轨必须继承源 Media 轨的 `muted` 与 `soloed`，使分离前/后同一 Audio Element 的可听性与是否参与 solo 集合逐值不变。Subtitle 承接轨必须取 `muted=false`、`soloed=false`（Subtitle Track 的唯一合法值）；由于它按构造只含 Subtitle Element、不产生音频贡献，强制 `false` 不改变任何输出。两类都取 `locked=false` 并沿用源轨 `sync_locked`。该继承是 Core 放置契约的输入（见 [Workspace Lifecycle §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)），不得用“新建默认值”代替。
- 验证必须覆盖：从 `muted`、`soloed`、`muted+soloed` 三种 Media 轨拆出字幕，以及剩余容器变为 Subtitle-only 时，Track 合法性与其它轨音频贡献、全局 solo 行为均与分离前一致。
- 分离不改变任何 Element 的 `conform`、`source_range`、`clip_range` 或 `muted`，因此同一 Element 在分离前/后产生的 `ProgramAudioSpan`（除 `track_id`/`clip_id`）必须逐值相同；该等值性是 `TE-SC-060` 的自动 oracle。

### 27.4 字幕能力边界

保存/编辑支持与播放/导出支持是两个不同的声明，不得混用：

- **已支持（保存/编辑）**：字幕 Element 能被 Core 构造与校验、写入/读回 JSON、整体移动、Trim/Split/Detach 与 Undo/Redo 逐值恢复；它在其 `clip_range` 内有效，之外无内容。
- **未支持（播放/导出）**：第一版没有任何字幕渲染、合成或导出 consumer，`movix.program` 不产出字幕贡献。因此 `movix.program` 在当前代码中的实际行为必须保留：Timeline 中存在 `TextClip`（切换后为 Subtitle Element）时产生 `ProgramUnsupportedCode.TEXT_CLIP`，整个 Program 求值为 **unsupported**，Preview/Export 在启动前以该 capability 阻塞并给出诚实反馈。
- **禁止**：“Program 求值成功但静默丢弃字幕”不是字幕支持，也不是输出等价证明。不得因为它让“其它部分继续导出”而把它当作完整导出成功；不得把未渲染的字幕计入导出内容，也不得静默降级为“无字幕导出”。
- **Detach 前后等价性的边界**：含字幕 Element 的 Project 在分离前后都处于同一 unsupported 状态（同 `TEXT_CLIP` issue 集合，只换 Track/Clip/Element 归属），因此“输出等价”只能表述为**同 unsupported 状态**，不得表述为画面/声音/字幕出现时刻的等价。真正的声音/画面等价只在不含字幕 Element 的 Clip 上验证。
- 重开条件：出现真实字幕渲染/导出 consumer 与对应 Product 场景，且该 consumer 被接入同一 Program/preflight 路径。

### 27.5 preflight、Preview 与 Export

- 三者继续消费同一 `movix.program` 语义与同一 `movix.preflight` capability 需求；不得各自重新解释 Element、层序或 mute/solo。
- capability/dependency key 从 `clip_id` 迁移到 `(track_id, clip_id, element_id)`；同一 Clip 的多个媒体 Element 各自产生自己的 source dependency 与 capability requirement。
- 分离前后 `ProgramEvaluationSuccess` 的视频可见层 source、音频贡献集合与出现时刻必须逐值等价（除 identity 的 Track/Clip 归属），这是 Preview/Export 的等价门。

### 27.6 反向检查

- Program 语义不读取 `av_clip_links`、`AVClipLink` 或任何 link 派生字段。
- 贡献 identity 与 capability key：每个视频 Element 最多一个，而音频 Element 可多个且每个都必须参与混音。
- Detach 前后同一无字幕 Element 的节目出现时刻、源时间映射与可听性不变；含字幕 Element 的 Project 在 Detach 前后同为 unsupported。
- 含字幕 Element 的 Project 在 Preview/Export 启动前以 `TEXT_CLIP` capability 阻塞，不出现“成功但无字幕”的导出结果。
- 多视频 Element 的 Project 在 Core/reader 层就已非法，因此 Program 无需为其定义层序结果，也不得用“层序规则存在”暗示它被支持。

### 27.7 最终 Element 级算法（已实现并有聚焦测试，尚未接入 evaluator）

`movix.program._element_evaluation` 已实现最终算法，插入点与本 Contract 的既有函数一一对应：`collect_boundaries`（admission 边界，额外包含每个 Element 的绝对起止，以覆盖延迟/短元素/内部 gap）、`select_visible_video`（层序 `(track index, element index)` 升序、后者可见；只在该视频 Element 自身有效区间内贡献）、`video_contribution`、`select_audio_contributions`（每个 Audio Element 一个贡献，元素 `muted` × 轨 `muted`/`soloed` 叠加）、`merge_video_contributions`/`merge_audio_contributions`/`merge_contributions`（只合并同一 Element 且相接者，**不同 Element 绝不合并**）、`subtitle_unsupported_targets`（任何 Subtitle Element 保持 `TEXT_CLIP` unsupported）、`presentation_source_range`（`presentation_offset` 的唯一应用点，且只加一次）。

坐标口径按 [Core §15.5](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)：`Element.source_range` 是**流内**坐标，`clip_range` 是容器内局部偏移，绝对节目区间 = `clip.timeline_range.start + clip_range.start/end`。聚焦测试 `tests/program/test_element_evaluation.py` 以手算期望固定该口径（同一 Asset：video offset 1 / a1 offset 2 / a2 offset 2.5，容器 `[100,104)`，a2 局部 `[0.5,3.0)`、流内 `[1,3.5)`），并覆盖子区间映射、半开边界、视频内部空白与层序、mute/solo、合并不丢 Element 身份、Detach 保持 Element ID 与媒体映射、字幕 unsupported。

**已接线**：`_element_evaluation` 已被 evaluator 调用；视频为 `ProgramVideoLayer`/`video_layers` 有序层集合，音频为独立有序 0..N 贡献；`element_id`、§20 语言无关向量、向量夹具、字段集合断言、preflight/Preview/Export/媒体请求消费者已同批切换，旧 Clip 级 top-visible 选择路径已删除。实际播放/导出与共享 compositor 证据见 [AV Preview §27](../app/AV_PREVIEW_COORDINATION_V0_1.md#27-accepted独立贡献驱动的-program-preview-执行边界) 与 [Effects Contract §6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。

**分段是必要条件**（2026-09-19 补）：`select_audio_contributions` 要求元素覆盖整个查询区间，因此最终 evaluator **必须**先用 `collect_boundaries` 分段、再逐段调用贡献选择（`segment_element_program` 即该形状）；直接拿整个容器区间查询会漏掉延迟/短元素。`video_contribution` 同样只能消费合法分段，不得跨越元素结束点或层序变化点。分段结果的合并按 **Element 分组**进行（`merge_contributions`）：平坦列表相邻合并在两个元素交错时会漏并，这一点已由聚焦测试捕获并修正。

**视频与音频的合并/排序契约不同**（2026-09-19 补）：视频是**一条可见画面时间序列**，输出必须严格按时间排列，`A → B → A` 遮挡（下层 A 覆盖整个 scope、上层 B 只覆盖中段）必须得到三段，且 A 的两段**不得跨 B 合并**；只有紧邻的同一 Element 段才可合并（`sequence_video_contributions`）。音频是**并行贡献者**，同一 Element 的段可以在分段结果中与其它 Element 交错，因此先按 Program owner 的规范顺序（`timeline.tracks` → `track.items` → `clip.elements`，`element_contributor_order`）排序、再单遍合并相邻同 Element 段（`sequence_audio_contributions`）——**先排序再合并**；按输入扫描顺序合并会让结果依赖调用方的段顺序。最终排序遵循该 owner 顺序，不以“确定性”替代契约。

## 28. Accepted后继：不可变 Program 执行窗口（`integration/preview-engine` 集成中间态）

本节落实 [ADR-0011 §1](../adr/0011-independent-contribution-program-preview-engine.md) 与 [AV Preview §27](../app/AV_PREVIEW_COORDINATION_V0_1.md)。状态：**已实现并由正式 Workspace Program Preview 真实消费**；分支仍为集成中间态，不得合并或发布。

### 28.1 owner 与边界

- `movix.program` 仍是 Project/Timeline、视频可见性、独立有序音频贡献、source mapping、层序与精确时间的唯一解释者。它在现有 `ProgramEvaluationSuccess`（FULL semantics）之上编译一个半开、有界的不可变执行窗口；窗口不是第二 Program 模型，也不重新解释 Track/Clip。
- `movix.program.execution_window` 只依赖 `movix.core`、`movix.program.models` 与标准库；不依赖 `movix.media`/`movix.preflight`/`movix.app`/`movix.ui`/Qt/PyAV。它不执行媒体 I/O、不拥有 scheduler/decoder/transport，也不修改 Project/history/dirty/revision/selection。
- 窗口是运行时数据：不进入 Project JSON、Save/Reopen 或任何持久字段。调用方提供纯值 `asset_id → media observation revision` 映射；窗口只记录，不观察媒体。窗口同时携带 Program 语义已冻结的 `canvas_intent`；每个视频贡献的 source pixel aspect 仍是 admission/preflight 取得的资源事实，由调用方按绑定的 container stream 作为纯值映射提供给 Preview 需求，缺失时执行器结构化拒绝而非猜方形像素。

### 28.2 公共形状

```python
def compile_program_execution_window(
    program: ProgramEvaluationSuccess,
    *,
    window_range: TimeRange | None = None,
    source_revisions: Mapping[str, int] | None = None,
) -> ProgramExecutionWindow: ...
```

- `ProgramExecutionWindow` 携带 `correlation`（Program/project identity 与 `project_revision`）、`range: TimeRange | None`、`edit_rate`、`duration`、来自 `ProgramHeader` 的 `canvas_intent: ProgramCanvasIntent`、有序 `video: tuple[ProgramExecutionWindowVideo, ...]`、`audio: tuple[ProgramExecutionWindowAudioSegment, ...]` 与 `has_audio_after_range: bool`。`video` 现在是按区间划分的**有序多层**，同一 instant 可以有多个重叠层；同一 segment 内自底向上排列。
- `ProgramExecutionWindowVideo` 记录 `(track_id, clip_id, element_id)`、`ProgramSourceKey`、窗口裁剪后的 `timeline_range`/`source_range`、`conform`、`frame_rate`、`declared_duration`、`display_transform`、静态 `transform`/`opacity`/`blend_mode`、严格 `binding`、`media_target` 与 `media_revision: int | None`。
- `ProgramExecutionWindowAudioSegment` 记录一个连续 Program-time 子区间与其按 Program 规范顺序排列的 `ProgramExecutionWindowAudio`；每项记录 `(track_id, clip_id, element_id)`、`ProgramSourceKey`、覆盖整段的 `source_range`、`binding`、`media_target`、`media_revision`、`presentation_offset` 与 `sample_rate`。
- `ProgramExecutionWindowVideoSample` 由 `video_samples_at(at)` 返回**该时刻全部有序层样本的 tuple**（自底向上，最后一项为顶层），每项记录 `program_time`、`source_time`、`sample_time` 与 `source_frame`；空 tuple 表示该时刻无视频层覆盖。音频的 source time 由窗口 `source_range` 与段 `timeline_range` 的仿射差一次性得到，消费方只做平移，不重新选择贡献。

### 28.3 不变量

- 非空 Program 的窗口 `range` 严格位于 `[0, EOS)`；空 Program（`EOS == 0`）编译为 `range is None` 的空窗口。
- `audio` 段按时间有序并严格 partition `range`（含 gap/零贡献 silence）；每个贡献的 `source_range.duration` 等于其段 `timeline_range.duration`。`video` 按 `timeline_range.start` 非递减有序、都位于 `range` 内；同一 instant 允许重叠层，`video_samples_at` 按窗口元组顺序（同一 segment 内即自底向上）返回全部层。
- 窗口裁剪一个跨边界 segment 时，`source_range` 起点按同一偏移平移，保证同一 Program time 的 source time 与 canonical semantics 逐值一致。
- `video_samples_at` 使用与 canonical §26.4/§27.7 相同的取帧规则：`conform=none` 必须精确对齐 `frame_rate`，否则 `CoreError(FRAME_MISALIGNED)`；`nearest_frame` 按半帧取最近帧（ties 向下）并在有 `declared_duration` 时钳制最后一帧；未知 conform 为 `CoreError(UNSUPPORTED_CONFORM)`。
- `has_future_audio(at)` 由窗口内 `at` 之后的贡献或 `has_audio_after_range` 决定，因此一个有界窗口仍能正确回答 Program 级“之后是否还有音频”，不需要消费方回退到完整 semantics。
- 缺少 observation revision 的贡献记录 `media_revision=None`；需要 revision 的视频消费者必须结构化拒绝，不得猜测。
- 窗口是短时有界值：其 `range.duration` 不超过消费方的有界 horizon，且不随播放时长或 tick 数增长。连续播放复用同一窗口；只有真实播放位置加 forward reserve（单帧 lookahead 与音频 high-watermark 的较大者）超出窗口末端时才编译下一窗口。Preview 消费方额外用一个有界的切点预热前向余量（`_PREVIEW_PREWARM_LEAD`）扩大 horizon，使当前时间之后确定存在的下一视频贡献在切点前进入窗口；它只扩大有界 horizon，不改变窗口左边界、不随播放增长。
- 窗口左边界由真实播放位置决定（`playhead - frame`），不以任何前方查询时间推导；一个位于播放头前方的音频 cursor 只能把右边界扩展到包含该 cursor，不得把左边界前移，也不得对 cursor 重复叠加 high-watermark。因此当前帧、下一帧 lookahead 与音频预填目标在同一窗口内同时成立。

### 28.4 消费者义务

- Preview/Export executor 只消费窗口贡献：把视频贡献映射到视频 decode 需求、把音频段贡献映射到音频 decode/mix 需求。它不得重新遍历 Track/Clip、从视频推导音频或重算层序/Transition。视频需求携带窗口贡献的 `display_transform` 与窗口 `canvas_intent`，以及绑定 stream 的已接受 source pixel aspect；`movix._native.NativeVideoExecutor` 在结果入槽/交付前先应用 Core display transform（先水平镜像、再顺时针旋转），再按 §11 精确有理数公式做 canvas fit/center/black（含 90/270° 的 display extent 交换与非方形 source/canvas PAR，只在取样边界舍入），产出可选 0..1 视频贡献的最终 canvas 显示帧；Qt 边界只做 `QImage` 格式桥接与呈现区适配，不再重做 display transform 或第二次节目 fit。Export backend 消费同一 §11 语义，先按显示轴把 source PAR 计入等比 fit，再 `setsar=1` 归一到已接受的 square-pixel `OutputColorContract`。Preview 音频的 work 队列/latest-wins/取消/结果接受由 `movix._native.NativeAudioExecutor` 直接消费窗口的有序 0..N 音频贡献（`NativeAudioDemand`/`NativeAudioContribution`）；共享 `movix.media.decode_and_mix_audio` 编排入口由 Qt 线程桥接为该 executor 选中的 work item 调用，decode/resample/mix 算术由 Rust `movix._native.NativeAudioMixer` 执行，Export 离线调度不受影响。
- 正式 Workspace admission 仍提供同一批已接受的 per-asset media observation revision；`AVPreviewCoordinator` 用有界窗口服务当前视频、同源 lookahead、跨源切点预热与音频 high-watermark 填充。切点预热仅取窗口内与当前视频贡献**直接相邻**（`next.timeline_range.start == current.timeline_range.end`）的下一贡献在其起点的精确样本（`resolve_video_cut_prewarm`），V1→gap→V2、无下一视频/EOS、缺 binding 或 revision、窗口尚未覆盖切点均返回 `None`，不得猜测、跨 gap 预热或填上一贡献的帧。窗口在左边界 `playhead - frame` 与右需求 `playhead + reserve`（`reserve = max(high_watermark, edit-frame duration)`）都落在窗口内时逐帧复用；音频 cursor 只影响右需求的包含判断，预填终点始终由 `playhead` 导出。每次续窗的 `range` 以 `playhead - frame` 为起点、以有界 horizon 为终点，因此编译频率是每 horizon 量级。音视频交错查询在窗口覆盖全部实际需求时不触发重编译，不会前后振荡。seek/scrub/retry/refresh 使 generation 失效并丢弃旧窗口，不得复用。
- 视频 hard cut 不重选、不静音、不重启独立音频 clock；失败的实际音频贡献不得降级为零贡献 silence。

### 28.5 当前实现与验证证据

- `movix.program.__all__` 为47项；执行窗口6项由 `movix.program.execution_window` 拥有，并由 `tests/program/test_program_public_api.py` 的 owner 映射验证。
- `tests/program/test_program_execution_window.py` 逐值比较窗口与 canonical `ProgramEvaluationSuccess`（可选视频、0..N 独立音频、严格 binding、精确 source range、裁剪边界、空 Program、缺 revision、`has_future_audio`、conform 取帧）。
- `tests/app/test_av_preview_coordinator.py` 覆盖窗口有界性与按播放位置重编译；`tests/app/test_preview_audio.py`、`tests/app/test_preview_program_preflight_adapter.py`、`tests/ui/test_qt_preview*.py`、`tests/ui/test_program_monitor_refresh.py` 覆盖 app 映射、lookahead/取消/refresh 与真实 Workspace semantic Driver。
- `tests/ui/test_qt_audio_playback.py` 覆盖 native work 队列经真实 PyAV 共享 DSP 的多贡献混合、latest-wins/取消/离线错误与关闭；`tests/media/test_native_audio_executor.py` 覆盖有序 0..N 贡献与零贡献 demand、latest-wins、A→B→A serial stale、generation cancel 与 close 释放阻塞 `acquire_work`。
- 正式 `movix PATH_TO_PROJECT` 的可见画面、声音/A-V sync、present interval、DPI/RHI 与持续资源表现仍 `DEFERRED`；offscreen 结果不替代。
