# Movix Sequence / Program Model v0.1 Contract

## 1. 状态、owner 与授权边界

- 契约版本：`movix.sequence_program_model.v0.1`。
- 状态：**Accepted，并由2026-07-29的`DEC-PJM-TARGET-001`作后继修订。** 原Accepted Model中“一个Sequence之外仍可存在其他可寻址graph”的宽松形状不再是目标。
- 日期：2026-07-27。
- 实施状态：**当前累计NPE-CUT工作树已经把本Contract的目标模型切入公共Core与产品调用链；结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布。** `movix.core.Project`恰有一个公开`sequence`和一个公开`timeline`，`Sequence.timeline_id`必须命中该exact graph；`ProgramCanvas`、`ProgramSettings`、`Sequence`、无rate `Timeline`与唯一`TimelineEditor`均已从`movix.core`公开。ProgramSettings是edit rate与完整Canvas的唯一持久owner，Compiler、v0.4 JSON、ProjectSession及真实调用方均消费同一目标Project。M1–M3与PJM-I1的private foundation状态仍作为下文有日期的历史实施证据保留，不代表当前可见性。
- 长期 owner：`movix.core` 拥有 Project、Sequence、ProgramSettings、Timeline graph 与领域合法性。
- v0.1–v0.3输入只作为历史文档回看；当前公共路径只读取和写入`movix.project.v0.4`，不保留runtime legacy reader、migration或公共迁移入口。
- 配套Accepted Contract：[Project-level Unified History v0.1](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)。History 契约拥有事务顺序、cursor、branch、revision 交接与回放；本文不重复定义这些语义。
- 已接受上位决定：[Sequence / Program Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) 与 [ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)。

本文固定子批次1的目标领域模型、合法性、构造、替换、mutation target、错误分类，以及当前`movix.project.v0.4` Project JSON 路径的Core模型边界。本文不重复定义Project JSON字段、schema、版本号、默认值或历史迁移算法。

真实来源优先级为：

```text
用户结果与产品下限      -> Accepted Product / Requirements
聚合、owner与依赖边界  -> Accepted Architecture + ADR-0004
目标Model公开行为       -> 本Accepted Contract
当前已公开模型行为      -> 本Contract + Project JSON v0.4 Contract + 契约测试
当前实际行为            -> 当前代码 + 测试
阶段状态                -> docs/PROJECT_CONTEXT.md
```

本文中明确标为历史foundation或“仅架构角色”的名称仍不构成公共API；但`Project`、`Sequence`、`ProgramCanvas`、`ProgramSettings`、`Timeline`和`TimelineEditor`的目标形状已经实现并从`movix.core`公开。Package API Map与阶段数量已经按当前代码`__all__`完成校准；代码`__all__`仍是当前公共面的oracle，地图只做导航。

## 2. 目标、非目标与固定不变量

### 2.1 目标

1. 第一代目标 Project 恰有一个产品 Sequence，不建立 current Sequence selector。
2. Sequence 拥有稳定产品 identity，并通过引用排他拥有 exactly one Timeline graph。
3. 第一代目标Project恰有一个Timeline graph；该graph由唯一Sequence排他拥有，额外未归属graph非法。
4. ProgramSettings 只拥有真正 Sequence-global 的根设置；首批最小值固定为 edit rate 与持久 Canvas。
5. ProgramSettings是edit rate的唯一owner；当前Timeline没有rate字段或constructor参数，TimelineEditor只从所属Project的ProgramSettings消费该值。
6. 固定构造、全量验证、替换、mutation target、错误分类与失败原子性。
7. 明确v0.1–v0.3只作为历史文档，不形成当前兼容Project owner、reader、migration、writer或产品路线。
8. 明确当前公共API、owner-internal seam 与仅架构角色。

### 2.2 非目标

- 多 Sequence、Sequence selector、nested、compound、multicam 或 graph 共享。
- 完整 effects、mask、keyframe、专业 mix、color、titles、graphics 或 captions 模型。
- Project JSON字段、版本、写入或恢复算法；这些由配套v0.4格式Contract拥有。历史v0.1–v0.3迁移分类只在历史文档中回看。
- `movix.program`、Program Semantic Evaluation、Consumer Preflight、Monitoring 或 ExportPlan vNext。
- Workspace、per-tab composition、Qt、AI 入口、Media 产品入口或 UI。
- API Map、PROJECT_CONTEXT、README或其他后继文档状态校准。

### 2.3 不变量

- Core Project 是唯一持久工程真相。Sequence、ProgramSettings 与 graph 不能在 app、Qt、Export preset 或 session state 中复制出第二份可写真相。
- 第一代目标 Project 的 Sequence 数量必须是 exactly one；`None`、空集合或多项都非法。
- Sequence 的 graph 引用必须命中同一 Project 内唯一存在的 exact Timeline identity；目标Project不得含第二个、额外未归属或共享的graph。
- Track、Clip、`AVClipLink` 及 trim、placement、Track 归属/顺序、audio、text/title/caption、cut/transition、对象 effect/mask/keyframe只有一份 graph 真相。Sequence 不复制这些对象。
- ProgramSettings 不含万能 metadata、开放字典、插件 payload 或“以后可能用”的模糊字段。
- edit rate 只能通过 ProgramSettings mutation 改变。目标调用方不得直接设置、替换或推断 `Timeline.edit_rate`。
- Canvas 必须显式、完整、持久；不能从媒体、窗口大小、session-only Canvas、Monitor zoom 或 Export preset 猜测。
- 所有工程时间继续使用 `Time`、`FrameRate` 与 `TimeRange`；Canvas 的像素几何使用精确整数和有理数，不使用 float。
- 任一构造、替换或 mutation 失败时，已发布 Project/Sequence/graph 与调用前规范等价。

## 3. 当前实施事实与legacy边界

当前代码、公共导入面与契约测试证明：

- 公共`Project`只观察单数`sequence`与单数`timeline`；构造、验证和exact lookup都拒绝零、多或identity不匹配的Sequence/graph形状。
- `Sequence`持有稳定identity、名称、exact `timeline_id`与完整`ProgramSettings`；该graph是Project中唯一Timeline并由唯一Sequence排他拥有。
- `Timeline`只持有稳定ID、name、Track/Clip graph、`AVClipLink`与metadata；其constructor、property及缓存均没有`edit_rate`。
- `TimelineEditor`继续以“构造完整候选Timeline，验证后一次replacement”保证graph primitive失败原子性，并从所属Project的`sequence.program_settings.edit_rate`取得校验输入。
- Project JSON当前schema与writer是`movix.project.v0.4`，持久化单数Sequence、ProgramSettings、Canvas、无rate Timeline、Asset semantic locator与nullable expected media baseline；v0.1–v0.3不再作为runtime输入。
- Compiler直接生成上述目标Project；每标签`ProjectSession`把graph与ProgramSettings mutation提交到同一Project history。
- 旧plural/main/rate形状只在带日期的历史foundation和旧格式文档中回看；它们不是当前产品Project、reader、migration或writer。

因此，下列推断全部禁止：

- 把`main_timeline_id`自动当成Sequence identity；
- 把所有`Project.timelines`自动变成产品Sequence；
- 从唯一或第一项Timeline静默生成Sequence；
- 从当前Export preset、private Canvas session、媒体metadata或窗口方向生成ProgramSettings；
- 在Project上增加长期`sequence: Sequence | None`并让旧路径继续忽略它；
- 同时保留可写`ProgramSettings.edit_rate`和可写`Timeline.edit_rate`。

## 4. 目标领域模型

### 4.1 `ProgramCanvas`

当前package-public值对象：

```python
@dataclass(frozen=True, slots=True)
class ProgramCanvas:
    width_pixels: int
    height_pixels: int
    pixel_aspect_ratio: Fraction
```

固定语义：

- 宽、高必须是非`bool`正整数；零、负数和非整数非法。
- pixel aspect ratio必须是大于零的有限精确有理数；不得用float近似。
- 三个字段都没有隐式默认。产品New可以根据已锁定产品流程提供明确的30/1与用户明确选择的Canvas，但不能让Core自行猜测。
- orientation是由宽高派生的显示信息，不是另一个可写字段。
- Core合法性不把当前renderer/provider能力当上限；超出当前consumer能力由后继preflight明确阻塞。

### 4.2 `ProgramSettings`

当前package-public值对象：

```python
@dataclass(frozen=True, slots=True)
class ProgramSettings:
    edit_rate: FrameRate
    canvas: ProgramCanvas
```

固定语义：

- 两项均必填，不允许`None`、默认Canvas、默认rate或开放metadata。
- edit rate是Sequence的唯一产品owner和全部frame-aligned节目语义的输入。
- Canvas是节目画面与像素几何真相；Monitor zoom、Export codec size和session layout不属于它。
- 首批不得预建audio/color/effects/text字典。未来只有经对应Contract证明为Sequence-global根的明确类型才能增加字段。

### 4.3 `Sequence` 候选

目标package-public候选：

```python
@dataclass(frozen=True, slots=True)
class Sequence:
    id: EntityId
    name: str
    timeline_id: EntityId
    program_settings: ProgramSettings
    markers: tuple[SequenceMarker, ...] = ()
    main_video_track_id: EntityId | None = None
```

固定语义：

- `id`是稳定产品identity，在一个Project生命周期内不因rename、settings修改、graph编辑、Save/Save As或View重建而改变。
- `timeline_id`是排他所有权引用，不是current selector；Sequence不内嵌或复制Track/Clip。
- 第一代没有`current_sequence_id`、`main_sequence_id`、active flag或selector状态。
- name是用户可见标签，不承担identity；改名不得重建Sequence或graph。
- ProgramSettings属于Sequence aggregate，不属于Project全局或Timeline metadata。
- `markers`是Sequence拥有的持久单点marker集合；它不进入Timeline graph，因此不延长节目内容、不制造隐含黑场，也不参与Track/Clip/`AVClipLink` graph真相。
- `main_video_track_id`是Sequence拥有的主视频轨身份（`TE-REQ-095`），可空。非`None`时必须命中同一Timeline中`kind`为Video的Track；引用缺失或非Video时Project验证拒绝。它只表达“哪条轨是主线”，不复制Track、不拥有内容、不改变Track order或item membership。轨道重排/重命名/lock/mute/solo与内容编辑不改变它；删除主轨必须在同一Project mutation内把它置回`None`。Core `TimelineEditor`与`Project`拥有显式设定/取消该身份的唯一 mutation，`movix.app`只解释产品命令，Qt只投影状态。

### 4.3.1 `SequenceMarker`

当前package-public值对象：

```python
@dataclass(frozen=True, slots=True)
class SequenceMarker:
    id: EntityId
    time: Time
    name: str
    color: MarkerColor = MarkerColor.DEFAULT
```

固定语义：

- `id`是Sequence内唯一且稳定的marker identity；rename/move/recolor不改变它。
- `time`是精确、非负的Sequence时间，且必须按`program_settings.edit_rate`帧对齐；Core禁止float近似。对齐校验由拥有edit rate的`Sequence`执行。
- `name`是可见的非空名称；marker之间允许重名，名称不承担identity。
- `color`是closed的`MarkerColor`受控token，不是raw RGB、Qt或主题值。Core只持久语义token，具体颜色由渲染owner映射。
- Sequence内部按`(time, id)`规范排序；同一Sequence内marker ID唯一。
- marker可以位于gap、Clip边缘、节目EOS、节目内容结束时间之后或空Sequence的任意合法非负时间。内容编辑不得静默移动、钳制或删除marker；ProgramSettings rate替换必须重新校验全部marker帧对齐，失败时原子保留旧Sequence。

### 4.4 目标 Project 聚合

目标Project语义必须提供：

```text
Project
├── Assets / Project-level persistent domains
├── exactly one Sequence
│   ├── stable Sequence identity
│   ├── ProgramSettings(edit_rate, ProgramCanvas)
│   └── exclusive timeline_id ───────┐
└── exactly one Timeline graph       │
    └── exact exclusively owned graph ◀┘
```

目标验证必须同时证明：

1. Sequence数量恰为1；
2. Sequence ID合法且在Project内唯一；
3. Timeline graph数量恰为1，`timeline_id`命中该exact graph；
4. 唯一graph由唯一Sequence排他拥有，不存在额外未归属graph；
5. graph内Track/Clip/link与Asset/Stream引用继续满足现有Core合法性；
6. graph所有frame-aligned时间与视频conform由所属Project的ProgramSettings edit rate验证；最终Timeline不存在需要同步的rate投影；
7. Project不含第二份ProgramSettings或Canvas owner。

`DEC-PJM-TARGET-001`进一步固定：即使底层容器技术上能寻址多个Timeline，第一代目标Project也只能拥有一个graph。未来多Sequence、nested或multicam若需要更多graph，必须版本化替换本Contract；不能把额外graph作为隐藏兼容库存留在目标Project。

### 4.5 目标模型修订：复合 Clip（产品已确定，技术契约待收口）

原 `OPEN-086` 显式 V/A Track 配对方案尚未实现，现已由 [Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) 替代，不再新增 `AVTrackPair`、`av_track_pairs` 或 set/clear 配对 API。

目标所有权为 Timeline → Track → Clip → Element，Core 仍唯一拥有 graph 与合法性；现有 `AVClipLink` 模型仅描述切换前代码。产品已确定 Media/Subtitle 轨、公共 Clip 时间、有序元素/primary、局部时间映射和 Detach identity/新轨行为。具体类型、codec、主轨字段、短元素 Trim/Split 与各 consumer 语义按 Product §26.8 在实施任务内收口；不得将本说明当作新公共 API 或已完成 schema。当前其它章节的旧模型约束在原子切换时同步替换。

## 5. graph内容与ProgramSettings分界

| 语义 | 唯一owner | ProgramSettings是否可复制 |
| --- | --- | --- |
| source trim、Program placement、Track归属/顺序 | Timeline graph / graph-owned对象 | 否 |
| MediaClip、TextClip、未来Title/Caption对象 | Timeline graph / graph-owned对象 | 否 |
| `AVClipLink`、cut/transition | Timeline graph / graph-owned对象 | 否 |
| 目标 Clip/Element 所有权（`OPEN-087`，待技术接线） | Timeline graph；产品规则见 §4.5 链接 | 否 |
| Clip/Track/transition/text对象effect、mask、keyframe | 对应graph-owned对象 | 否 |
| Sequence edit rate | ProgramSettings | 最终Timeline无rate；TimelineEditor从所属Project exact取得 |
| Program Canvas / pixel geometry | ProgramSettings | Export preset、Monitor或Qt不得复制为可写真相 |
| 未来Program audio/color root intent | 经后继Contract加入ProgramSettings | 本批不预建字段 |
| selection、playhead、scroll、zoom、track target/source patch | per-tab Runtime | 否；不进入Project |
| Export target、codec、container、range | Export request/job | 否；不能反向修改ProgramSettings |

## 6. 构造、替换与mutation target

### 6.1 构造

目标新Project构造必须一次接收并验证完整creation input：Project identity/name、explicit Sequence identity/name、explicit graph identity/name、ProgramSettings及初始唯一graph。构造过程中可以生成opaque ID，但生成结果必须先固化为明确值，再进入候选验证；Core不得根据main、数组顺序、媒体或UI状态补齐缺项。准确最终签名、公共观察面及JSON入口由[Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)冻结，PJM-I1不得自行选择。

构造只有两个结果：

- 完整合法Project，恰有一个Sequence及其graph owner；
- 结构化失败，调用方没有可发布的半Project、孤立Sequence或未归属graph。

### 6.2 替换

Sequence与ProgramSettings采用不可变值替换。owner-internal replacement必须：

1. 接收exact Project、Sequence与graph identity；
2. 验证当前参与状态与调用方声明的before状态相等；
3. 在未发布候选中替换Sequence、ProgramSettings或graph投影；
4. 对完整候选Project执行全部Model与既有Core校验；
5. 仅在全部成功后一次提交候选。

settings替换必须保留Sequence ID和graph ID。第一代不提供普通产品graph rebind；graph owner只在新建或后继JSON Migration的受控装配中建立。任何需要把Sequence改绑另一graph的需求都必须返回Contract审核，不能借通用replace偷偷实现。

### 6.3 edit rate替换

edit rate只能作为一次ProgramSettings替换的一部分提交：

- 所有既有`Time`值保持原精确值，不自动缩放、不按帧号重解释、不移动Clip。
- 候选graph使用新rate重新校验所有frame-aligned边界、视频conform与已有Core不变量。
- M3历史private candidate仍同步当前Timeline rate投影；该形状不进入PJM-I1目标。PJM-I1当时使用v0.3 Contract冻结的无rate private Timeline与唯一TimelineEditor；该历史形状已由v0.4-only cutover替代，旧字段和旧constructor已删除。
- 任一边界或conform不合法时整个settings mutation失败；旧settings、graph、history、dirty和revision不变。
- 第一代产品UI是否暴露运行中rate修改不由本文授权；Model只固定一旦发生该领域mutation时的唯一owner与原子语义。

### 6.4 mutation target

每个持久mutation至少绑定：

```text
exact Project Session identity
exact Project identity
exact Sequence identity
exact graph identity（graph mutation时必需）
expected Project revision
exact参与对象identity与before状态
```

Core Model只验证Project/Sequence/graph/对象identity和领域合法性；Session identity、expected revision、history与dirty由配套History Contract拥有。调用方不得只传`current=True`、`main`、Timeline数组位置或Qt selection来延迟解析target。

## 7. 失败原子性与错误分类

### 7.1 原子提交规则

构造和replacement必须遵循：

```text
验证输入形状与identity
        ↓
解析exact Project / Sequence / graph
        ↓
构造完整未发布候选
        ↓
验证ProgramSettings + graph owner + 全部Core不变量
        ↓
一次替换已发布Project状态
```

目标candidate只替换ProgramSettings并以新rate直接验证唯一graph的frame alignment/conform；目标Timeline没有需要同步或补偿的rate字段、缓存或投影。不得依赖调用方捕获异常后手动修复。

### 7.2 目标错误候选

以下是未来`ErrorCode`或等价Core错误分类候选，不是当前enum成员：

| 候选code | 含义 |
| --- | --- |
| `invalid_sequence` | Sequence字段、identity或类型非法 |
| `invalid_program_settings` | ProgramSettings字段或类型非法 |
| `invalid_program_canvas` | Canvas像素几何非法 |
| `sequence_count_mismatch` | 第一代目标Project不是exactly one Sequence |
| `sequence_graph_missing` | Sequence引用的graph不在同一Project |
| `graph_owner_conflict` | 同一可变graph有多个Sequence owner |
| `mutation_target_mismatch` | exact Project/Sequence/graph/参与对象不匹配 |

目标Core不定义`edit_rate_mismatch`：目标模型只有ProgramSettings一个rate owner，不存在两份目标值可比较。新rate与graph内容不合法时直接使用现有`invalid_time`、`frame_misaligned`、`conform_required`或`unsupported_conform`；`entity_not_found`、`duplicate_id`、`clip_overlap`等继续用于其既有领域失败。历史源Timeline rate与历史迁移ProgramSettings冲突只属于旧格式审计，不是当前目标Core或`_TargetTimeline`投影错误。调用方判断稳定code和结构化identity/path/details，不解析英文message。

## 8. 当前 API 可见性

### 8.1 当前package-public名称

以下名称已实现、已进入`movix.core.__all__`并由公共导入测试覆盖：

```text
ProgramCanvas
ProgramSettings
Sequence
SequenceMarker
MarkerColor
```

`Project`的单数`sequence`/`timeline`观察、create、exact lookup及JSON签名由[Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)冻结并已按该形状实现；当前没有`sequences`/`timelines`集合、optional字段、runtime migration或兼容constructor。

### 8.2 owner-internal / 历史test seam

以下名称表达首批纯Python foundation或内部职责，不进入package根或当前公共数量；其中legacy名称只作为历史实施说明：

```text
SequenceProgramModel
SequenceProgramCreationInput
LegacyV02ModelInput
build_sequence_program_model
validate_sequence_program_model
replace_program_settings
```

实现可以在保持本文字段和行为的前提下采用更明确的私有名称。seam不得接收`object`、开放mapping或任意回调来逃避类型边界。

### 8.3 仅架构角色

- Project内部graph owner index；
- 未发布candidate Project builder；
- legacy v0.2输入到隔离candidate的显式materializer与可写别名审计；
- Project/Sequence/graph mutation target；
- JSON Migration loader/serializer handoff；
- future graph-owned专业领域对象。

这些角色不承诺同名Python类型。

## 9. Project JSON Migration前兼容策略比较（历史设计记录）

本节记录PJM-I1与atomic cutover前采用的隔离策略；当前产品已经完成单一目标Project切换。这里的“当前v0.2”均指当时实施现场，不是本文件今日的运行事实。

| 策略 | 当前API/测试复用 | 内存与性能 | 失败原子性 | 对JSON Migration影响 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 直接改写现有公开`Project`并要求全量调用方同期迁移 | 可复用graph，但立即改变snapshot、Save/Open与Compiler | 常驻成本低 | 若任一调用方未完成会提交半模型 | 公开cutover前不可达；最终cutover必须原子完成 | 拒绝作为PJM-I1策略 |
| 隔离的private目标Project foundation | 复用可直接符合新模型的领域算法与测试向量；目标语义只在显式测试装配出现 | 准备期同时存在旧产品Project与不可达目标foundation | 两者没有产品selector、adapter或共享owner；最终同批替换 | 允许PJM-I1验证完整目标模型而保持仓库可运行 | **选择** |
| 在现有Project上增加长期optional Sequence或双写 | 表面改动小 | 长期持有两套状态和一致性检查 | optional、默认和双写会持续产生非法组合 | 把过渡状态固化进schema，后续清理困难 | 拒绝 |

### 9.1 选择后的安全seam（历史）

JSON Migration开始前，首批代码当时只能建立显式foundation，并满足：

1. 当时v0.2 `Project`、Project JSON、Compiler、DocumentSession及产品入口完全不变。
2. foundation构造必须显式传入`sequence_id`、`timeline_id`与完整ProgramSettings；不得读取或自动采用`main_timeline_id`。
3. 只接受**恰有一个Timeline**且explicit target命中该Timeline的v0.2输入；零Timeline或多Timeline返回明确`legacy_v02_shape_unsupported`内部错误，不删除、不选main、不取第一项。
4. ProgramSettings edit rate必须与输入Timeline edit rate相等；Canvas必须由调用方明确提供。任何不一致都拒绝。
5. foundation必须从v0.2输入建立隔离目标candidate。candidate Project、Timeline graph及其可变容器不得与legacy Project共享可写引用；安全共享仅限契约上真正不可变且不能经任何一侧反向修改的值对象。
6. 构造返回后，legacy输入的任何合法mutation都不能改变candidate；candidate上的任何合法mutation也不能改变legacy输入。成功和失败都必须保持输入Project及其可变容器与调用前相同，不能以“转换已成功”为由取得或转移输入ownership。
7. 本契约只锁定隔离结果，不强制`deepcopy`、逐字段重建、结构共享等具体机制；尤其不得要求或依赖Project JSON序列化/反序列化来获得副本。JSON API不可用时，foundation仍必须能够从显式领域输入构造candidate。
8. foundation对象不能调用当时`Project.save_json()`发布目标Sequence/ProgramSettings，也不能注入当时DocumentSession、bootstrap、Compiler、Preview或Export。
9. 当时v0.2 Project继续按旧Contract工作；目标foundation只在定向纯Python测试和后继授权代码内出现。
10. 历史[Project JSON v0.3 Contract](../formats/PROJECT_JSON_V0_3.md)曾冻结正式目标Project、zero/single/multi Timeline分类和显式迁移。现有M2只接受single-Timeline的seam仍是历史private foundation，不是当前目标迁移器；当前目标由[Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)拥有，不建立adapter。

该seam不是长期adapter：它没有optional Sequence、没有第二个产品owner、没有静默默认，也不会把未持久ProgramSettings伪装成可保存能力。

## 10. 与Unified History的交接

本文向History提供：

- immutable Sequence、ProgramSettings、Canvas及graph领域状态；
- 与legacy v0.2输入无可写别名的隔离candidate；
- exact Project/Sequence/graph identity解析；
- 参与对象before状态比较；
- 完整candidate构造、验证与一次replacement；
- 规范Project语义等价判断所需的完整领域值。

History向本文提供：

- execute/undo/redo顺序、branch、composite与history entry；
- expected session/project revision门禁；
- 每次成功commit后的Project revision推进；
- saved baseline、dirty、Save/Reopen与per-tab生命周期；
- no-op、cancel、stale与conflict结果。

Model不得直接追加history、推进revision或设置dirty；History不得绕过Model校验、修改Track/Clip副本或重定义edit rate/Canvas owner。

## 11. API、类与测试向量迁移结果

### 11.1 Core能力族

| 原API/类 | 当前结论 | 保留证据与迁移结果 |
| --- | --- | --- |
| `Project`、`Project.create()` | 已以v0.4目标签名破坏性替换 | 保留identity、Asset、graph合法性和失败原子语义；旧空Project constructor/shape没有兼容入口 |
| `Project.timelines` | 已删除 | 当前公共观察只有单数`sequence`与`timeline`；旧集合断言已退出产品测试 |
| `get_timeline()` | 保留exact ID取得语义 | 只接受唯一graph的exact ID；错误ID typed拒绝，不提供main/current/index形式 |
| `main_timeline_id`、`set_main_timeline()` | 已从目标Project删除 | 仅作为v0.1/v0.2历史输入字段；不映射Sequence、不进入v0.4 |
| `create_timeline()`、`remove_timeline()` | 已从目标Project删除 | graph只随目标Project create或显式legacy迁移原子装配；第一代无增删graph入口 |
| `Project.edit_timeline()`、`TimelineEditor` | 保留Core graph primitive，产品入口降级 | 保留完整candidate Timeline一次replacement、原子失败和现有编辑向量；统一事务内部使用，app不得旁路 |
| `Timeline` | 保留为唯一graph值；不改名为Sequence | `id/tracks/av_clip_links/duration/query`继续；当前公共/持久观察不含独立`edit_rate` owner，frame校验显式消费Project ProgramSettings |
| `Track`、`MediaClip`、`TextClip`、`AVClipLink` | 原样保留为唯一graph内容 | identity、排序、overlap、source bounds、linked A/V测试向量继续有效 |
| `Time`、`FrameRate`、`TimeRange`、`ConformPolicy` | 原样保留 | exact time、frame alignment与conform校验继续作为rate替换证据 |
| `CoreError`、`ErrorCode` | 保留并按实现所需扩展 | 既有值未重解释；当前错误行为以代码与契约测试为准 |
| `Project.to_dict/from_dict/save_json/load_json`与Project JSON常量 | 已按v0.4 Contract一次替换 | 当前公共writer只输出v0.4；没有双writer、runtime migration或schema selector |
| `resolve_video_at()`及media time结果 | 保留为当前resolver primitive | 本批不改为Program evaluator，也不让它拥有Canvas/Sequence |

### 11.2 实现与测试向量

| 当前实现/测试族 | 目标处理 |
| --- | --- |
| `Project._replace_timeline()`与`TimelineEditor._commit_*` | 复用“完整候选后一次replacement”思想；不得直接暴露为Project transaction |
| `tests/core/test_project.py` | 保留Project identity、Asset、exact lookup、validate与原子失败语义；旧空Project、多Timeline/main/create/remove形状断言在cutover删除或重写 |
| `tests/core/test_sequence_program_foundation.py` | 已更新为exactly one graph与公共目标模型fixture；旧额外graph断言不再是oracle |
| `tests/core/test_timeline.py` | 保留Track/Clip唯一性、排序、overlap、role、bounds、frame alignment与duration向量 |
| `tests/core/test_editor.py` | 保留move/trim/split/merge/delete/reorder及失败时Project不变向量 |
| linked A/V tests与语言无关vectors | 原样保留exact IDs、Time、pair原子、single-Clip保护与一次Timeline replacement证据 |
| Project JSON v0.1/v0.2 tests | 只作为历史格式回看；不构成当前reader、migration或writer证据 |
| Compiler tests | 已证明Compiler生成含唯一Sequence/graph和显式ProgramSettings的当前目标Project |

## 12. 未来纯Python契约测试矩阵

1. 新目标Project构造后恰有一个Sequence；零项、多项、optional `None`均拒绝且无半状态。
2. Sequence稳定ID在rename、settings替换、graph编辑和候选commit后保持；duplicate/invalid ID拒绝。
3. Project恰有一个graph且Sequence引用该exact graph；零graph、多graph、额外未归属graph、missing、cross-Project和错误identity全部拒绝。
4. 构造两个Sequence指向同一可变graph返回`graph_owner_conflict`；Project保持原候选前状态。
5. Track/Clip/link只存在于graph，Sequence与ProgramSettings没有复制内容字段。
6. ProgramSettings只含edit rate与ProgramCanvas；不存在metadata/open mapping或optional Canvas。
7. Canvas宽高/像素比例精确校验；横竖Canvas均可表达，能力上限不进入Core。
8. ProgramSettings是edit rate唯一产品owner；不存在第二个目标setter。
9. `_TargetTimeline`及最终公共/持久Timeline完全没有rate字段、参数、property、缓存或只读派生投影；结构与序列化扫描均证明零rate入口。
10. ProgramSettings rate替换保持所有`Time`不变；TimelineEditor从exact Project读取新rate并直接验证graph，合法graph原子成功，不对齐/conform失败时Project byte/领域等价不变。
11. settings替换保留exact Project/Sequence/graph identity；错误target无副作用。
12. 历史foundation曾只接受explicit、恰一Timeline的v0.2输入；不读取main、不取第一项；多Timeline安全阻塞。该向量只作历史记录。
13. 历史migration的Canvas缺失，或显式ProgramSettings rate与唯一legacy源Timeline rate冲突时安全阻塞；这是历史source/intent验证，不在当前目标Timeline建立rate投影。该向量只作历史记录。
14. 构造成功后分别mutation legacy输入与foundation candidate，证明双向互不影响且不存在可写Project/Timeline容器别名。
15. 禁用或故障注入Project JSON序列化入口时foundation仍能构造隔离candidate；测试不把JSON round trip当复制oracle。
16. `movix.core`继续不依赖editing/app/ui/export/PySide6/PyAV；foundation不引入平台对象。

与History交叉的交错Undo/Redo、revision、Save/Reopen、AI/manual与Media baseline场景由配套History测试矩阵拥有，本文只提供合法Model fixture和candidate验证oracle。

## 13. 首批代码拆分与停止线（历史实施证据）

下表是已接受拆分；截至2026-07-28，M1、M2与M3私有实现均已通过战略审核，其中M3由REVIEW-M3-001接受：

| 代码批 | 范围 | 独立验收 | 明确停止线 |
| --- | --- | --- | --- |
| M1 值对象与合法性foundation | private ProgramCanvas/ProgramSettings/Sequence、exact graph owner验证 | 纯Core定向测试覆盖字段、identity、唯一Sequence和排他owner | 不导出、不改Project/JSON/Compiler |
| M2 显式v0.2 foundation seam（legacy历史） | explicit single-Timeline输入、历史strict rate projection、隔离candidate构造 | 不读main、多Timeline/缺Canvas/不一致安全阻塞；输入/candidate双向mutation无影响；无可写别名且不依赖JSON复制 | 只记录已接受legacy历史实现；PJM-I1不复用其rate投影，不接DocumentSession、Save/Open、Preview/Export |
| M3 settings mutation adapter | 只在未发布candidate中原子替换Canvas/rate并调用完整Model/Core校验 | exact identity、合法rate成功、非法rate失败原子 | 只供统一History内部消费，不新增产品入口 |

以下M1–M3说明及2026-07-28数据是各批当时的授权、停止线和验收现场，不追溯改写。它们不表示当前公共可见性；后继PJM、PS与累计NPE-CUT已经推进Model、JSON、Compiler、ProjectSession和产品调用链，Program Semantic Evaluation等未在本Contract中完成。

`DEC-PJM-TARGET-001`是对上述已接受实现形状的后继破坏性裁决：产品目标v0.3优先，第一代目标Project只有一个Sequence和一个graph。M1的多`timeline_graph_ids`容器、允许额外未归属graph的测试，以及依赖该宽松形状的M2/M3/H1–H3私有fixture不再构成后继约束。PJM-I1必须在private目标owner中更新或放弃它们，并让当时公开v0.2产品路线继续可运行；不得用兼容层维持旧断言。公共替换后来只在atomic cutover发生。

2026-07-28验收证据：M1已在`movix.core`私有模块完成`ProgramCanvas`、`ProgramSettings`、`Sequence`及显式Sequence/graph集合合法性。有序输入门禁作为额外私有hardening保留，不是新增Accepted Contract要求。聚焦M1/H1测试共71 passed，`tests/core`与`tests/editing`组合367 passed，Project JSON + Compiler回归23 passed，全量2267 passed、0 skipped。当前公共API仍为`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且各自唯一；Project/Project JSON/Compiler和包级公共入口未修改。REVIEW-MH-003已接受该私有foundation；该结论不推进M2/M3或产品能力状态。

2026-07-28 M2实现及REVIEW-M2-001复现证据：`movix.core`私有legacy v0.2 materialization模块要求调用方显式提供Project、Sequence identity/name、Timeline identity与完整ProgramSettings；只接受exactly one Timeline，不读取或采用main，rate必须严格相等。隔离candidate逐领域构造Core Project并关联M1模型及exact identities，不调用Project JSON入口；测试以双向合法mutation和内部metadata/container引用审计证明Project、Asset/Stream、Timeline、Track、Clip、AVClipLink及metadata无可写别名。M1/M2聚焦47 passed，`tests/core` 312 passed，`tests/editing` 67 passed，Project JSON + Compiler回归23 passed，全量2279 passed、0 skipped；公共API仍为40/21/105且唯一，Core依赖扫描无反向依赖。REVIEW-M2-001已接受该私有实现；这不表示M2已成为公共API、持久化或产品能力。

2026-07-28 M3实现及REVIEW-M3-001独立复现证据：`movix.core`私有settings mutation adapter要求exact Project/Sequence/Timeline identity及调用方声明的before ProgramSettings；Canvas-only替换保持Sequence ID/name、graph identity与全部Timeline领域内容，rate替换在同一未发布candidate同步Timeline兼容投影并保持所有既有`Time`/`TimeRange`精确值。candidate在返回前执行SequenceProgramModel、Project、frame alignment、conform及既有Core校验；任一失败不修改输入candidate，成功结果与输入Project/Asset/Stream/Timeline/Track/Clip/link/metadata容器无可写别名。M1/M2/M3聚焦65 passed，`tests/core` 330 passed，`tests/editing` 67 passed，Project JSON + Compiler回归23 passed，全量2297 passed、0 skipped；公共API仍为40/21/105且唯一。REVIEW-M3-001已接受该M3私有实现；这不表示公共API、持久化、history或产品能力已经完成。

## 14. 风险、当前范围与下一战略门

- rate替换对大型graph需要全量frame/conform验证；首批正确性优先，增量优化必须证明与全量结果一致。
- legacy迁移若复用可写容器或直接挂入源Timeline，会使一侧mutation污染另一侧；当前迁移测试必须持续覆盖输入/目标隔离。
- 通过Project JSON round trip实现领域复制会倒置Model/格式依赖；复制机制继续保持为Core领域实现细节。
- 未来迁移实现若选择不同的内存装配方式，可以替换内部类，但不能放松exactly one Sequence、排他graph owner或单一edit rate owner。
- 多Sequence/nested需求未来可能触发新Contract/ADR；在此之前不能以扩展性为由增加optional集合、shared graph或万能metadata。
- 当前公开`Timeline`及其constructor没有`edit_rate`，TimelineEditor只消费ProgramSettings；继续以源码与测试扫描防止派生字段、缓存或双编辑器回流。
- `SequenceProgramModel`与目标Project均只接受exactly one graph；旧额外graph断言只保留在有日期的历史说明中。

2026-07-27战略总对话接受原Model基础；2026-07-29的`DEC-PJM-TARGET-001`进一步把第一代Project收紧为exactly one Sequence + exactly one exclusively owned graph。当前代码已完成目标Model、v0.4 JSON、Compiler、ProjectSession及产品调用方切换；Package API Map、PROJECT_CONTEXT、DOCUMENTATION_INDEX与相关详细Contract已经同步，结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布。本轮只同步当前实施状态，不改变任何公开行为。Program Semantic Evaluation、完整专业NLE语义与正式性能基线仍未由本批完成。
