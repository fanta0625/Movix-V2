# Movix Sequence / Program Model v0.1 Contract

> 2026-10-18 当前音频增量：Audio Element `mix`、Media Track `audio_level_db` 与相关编辑/继承由 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 拥有；当前唯一格式为 [Project JSON v0.7](../formats/PROJECT_JSON_V0_7.md)，本页旧格式状态由它取代。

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

## 15. 复合 Clip / Element 目标模型（`OPEN-087`，已实现）

### 15.1 状态与取代关系

本节把[Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087)的产品规则整理为 Core 契约。状态：**已实现并接线**（Core 值对象、v0.5 codec、语义快照与编辑 primitive 均在 `movix.core` 生产入口；editing/history、app、Program 与 Qt 均只消费单模型）。所有权：Clip 为聚合根、持有有序 Element、Element 不独立存在。本节取代：`MediaClip`/`TextClip` 双类型 `items`、`Timeline.av_clip_links`/`AVClipLink`、`TrackKind.VIDEO`/`AUDIO`、`Sequence.main_video_track_id`、`link_av_clips`/`unlink_av_clips` 及全部 `*-linked-av` primitive。这些旧名称在生产代码中已删除。

持久编码由 [Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md) 唯一拥有；本节不复制 JSON 字段名，字段名以该 Contract 与实现后的 package `__all__` 为准。

### 15.2 聚合与身份

- `Track.items` 的唯一元素类型是 `Clip`。`Clip` 恰属于一条 Track，持有稳定 `id`、`name`、唯一公共 `timeline_range`、有序 `elements` 与 `primary_element_id`。
- `Clip.id` 在 Timeline 内唯一；`Element.id` 在所属 Clip 内唯一。二者共享同一 `EntityId` 命名空间但各自校验唯一性：Element ID 不得与任何 Clip ID 或同 Clip 内其它 Element ID 冲突，也不得被其它 Clip 的 Element 复用（分离后 Element 移到新 Clip，ID 保持）。
- `elements` 非空、有序、顺序稳定且有语义。集合按写入顺序保存，不按 ID、类型或 hash 排序。
- `primary_element_id` 必须逐值命中 `elements` 中一个 Element。primary 只决定默认呈现与名称来源，不决定 Clip identity，也不让其它 Element 停止参与节目输出。
- `Clip` 持有容器属性（名称、公共范围、Track 归属）；Element 持有种类、媒体引用或文本、`clip_range` 与适用参数。媒体型 Element 引用既有 Asset/Stream，不复制媒体。

### 15.3 Element 种类与支持矩阵

首版实现且必须有真实生产 consumer 的种类：

| 种类 | 内容 | 真实 consumer |
| --- | --- | --- |
| 视频 Element | Asset/Stream + `source_range` + `clip_range` + `conform` | 放置/导入、Program top-visible、Preview/Export、filmstrip |
| 音频 Element | Asset/Stream + `source_range` + `clip_range` + `conform` + `muted` | 放置/导入、Program 音频贡献与 mixer、waveform |
| 字幕 Element | 文本 cue + `clip_range` | Core/JSON、editing、Qt 单卡与 Detach 保真 |

明确延期（不得建立空壳或空枚举值）：图片 Element（无 Image Stream、无导入路径）、视频 Element 的合成/alpha 叠加、字幕的渲染/导出消费、变速与冻结帧。延期的重开条件是出现真实导入路径与 Program/Export consumer。

**P1 已决定（2026-09-19，选择 A）：首版每个 Clip 至多包含一个视频 Element，允许多个音频 Element。** 该不变量由 Core `Clip` 构造统一校验，构造、编辑与 JSON reader 复用同一条不变量，不在 codec 或 app 放置 gate 单独限制。容器仍采用稳定有序 `elements`；不为多视频建立额外持久层序字段、空枚举或预留 API。多视频合成、图片 Element、文字/字幕内部属性编辑与真实渲染均属后续任务，重开条件是出现真实生产路径与对应 consumer（分层与 Acceptance 见 §15.11、§15.13）。

字幕 Element 在第一版不产生 Program video/audio 贡献、不进入 preflight capability、不被 Preview/Export 绘制；它必须能被保存、读取、整体移动、分离与 Undo/Redo 逐值恢复。此延期不得使字幕 Element 在 reader/Core 中非法。

### 15.4 Track 分类与主轨

- `TrackKind` 收敛为 `MEDIA` 与 `SUBTITLE`。含至少一个非 Subtitle Element 的 Clip 属于 Media；全部 Element 为 Subtitle 的 Clip 属于 Subtitle。Track 只接受与其 kind 兼容的 Clip，空 Element 集合非法。
- Track kind 不因其中单个 Clip 被编辑而改变。Media Track 接受 video-only、audio-only 与混合 Clip；Subtitle Track 只接受 Subtitle-only Clip。
- `Track.muted`/`Track.soloed` 对 `SUBTITLE` Track 必须为 `false`；对 `MEDIA` Track 合法，语义是过滤该轨 Audio Element 的节目音频贡献，不改变视频贡献、不改变任何持久字段、不改变内容 EOS。普通裁剪/移动/分割不修改这两个值。
- **Detach 承接轨的控制状态按目标 TrackKind 决定，不无条件继承**：Media 承接轨继承源轨的 `muted`/`soloed`（保留音频可听性与 solo 集合等价，见 [Program §27.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)）；Subtitle 承接轨取 `muted=false`、`soloed=false`（这是 Subtitle Track 的唯一合法值）。Subtitle 承接轨按构造只含 Subtitle Element，不产生任何音频贡献，所以强制 `false` 不可能改变输出。两类承接轨都取 `locked=false`、`sync_locked` 沿用源轨当前值。验证必须覆盖：从 `muted`、`soloed`、`muted+soloed` 三种 Media 轨拆出字幕，以及剩余容器变为 Subtitle-only 时，Track 合法性、其它轨音频贡献与全局 solo 行为均与分离前一致。
- `Sequence.main_video_track_id` 由 `Sequence.main_media_track_id` 取代，引用一条 `MEDIA` Track；非 `null` 时引用不存在或非 Media 非法。指定、更换、取消、删除与 `Undo`/`Redo`/`Save`/`Reopen` 语义与现有主轨条款一致。任一 track 集合或顺序变化后必须重新验证该引用。

### 15.5 时间与源映射

- `Clip.timeline_range` 是唯一公共节目范围，`start >= 0`、`duration > 0`。
- Element 的 `clip_range` 是相对 Clip 起点的局部有效范围：`start >= 0`、`duration > 0`、`end <= Clip.timeline_range.duration`。Element 在其 `clip_range` 之外对该 Clip 不产生贡献，不自动补帧、延长声音或铺满字幕。
- 媒体型 Element 的 `source_range.duration` 必须等于 `clip_range.duration`；**`source_range` 是流内坐标**（从该流自身起点算起的 0 基区间），不是 Asset presentation range：`start >= 0`、`end <= stream.duration`（已知时），并满足现有 `conform` 校验。Asset presentation range → 流内 source range 的换算唯一 owner 是 `movix.core._source_mapping.local_source_range`（`asset_range.start − presentation_offset`，与 `TimelineEditor` 同一实现）；`clip_range` 是同一坐标系内相减得到的局部偏移，无需换算。
- Element 在节目时间上的绝对有效范围恒为 `[Clip.timeline_range.start + clip_range.start, Clip.timeline_range.start + clip_range.end)`。
- **对齐规则按 Element 种类与 stream 分别成立，不得泛化**：只有视频 Element 与 Subtitle Element 的绝对边界（`Clip.timeline_range.start + clip_range.start/end`）必须按 `edit_rate` 帧对齐；含至少一个视频或字幕 Element 的 Clip，其 `timeline_range` 两端必须按 `edit_rate` 帧对齐。**音频 Element 的 `clip_range`、其绝对时间与 `source_range` 都不要求 `edit_rate` 或 sample rate 对齐**，只要求 `source_range.duration == clip_range.duration` 与 Stream 边界合法；纯音频 Clip 的 `timeline_range` 同样不要求帧对齐。这与现有 v0.4 行为逐值一致：`_validate_media_clip_for_edit_rate` 只对 Video 分支要求 `edit_rate`/源帧对齐，Audio 分支没有对齐校验；[Timeline Core §4](TIMELINE_CORE_V0_2.md) 已明确取消音频的物理 sample 对齐限制，任何 consumer 的量化结果不得回写 Project。
- 属于视频 Element 的源映射额外要求：`conform == NONE` 且 stream 帧率已知时，`source_range.start/end` 必须按源 `frame_rate` 对齐；帧率不兼容时需要 `conform`；未知帧率不得伪造 frame number。
- 全部工程时间继续使用 `Time`/`FrameRate`/`TimeRange`，不使用 float 或示意整数毫秒。
- Move 只平移 `Clip.timeline_range`，逐值保持 Element ID、顺序、`clip_range`、`source_range`、文本、`conform`、`muted` 与 primary；它不解析 companion 落轨。
- 同轨禁止重叠按完整 `Clip.timeline_range` 判定：不能用 Element 之间的内部无贡献区绕开。

### 15.6 Trim、Split、Slip 与 Slide 对 Element 的规则

全部编辑以 Clip 为单位读取与提交；Element 只在需要重新计算局部/源范围时参与，不得产生零长 Element 或空 `elements`。

- **Trim start**（新起点 `new_start`，`delta = 原 start - new_start`；`delta > 0` 为向外，`< 0` 为向内）：容器变为 `[new_start, 原 end)`。对每个 Element 计算 `s = clip_range.start + delta`、`retained_end = clip_range.end + delta`：
  - `retained_end <= 0` → 该 Element 完全落在新起点之前，**从结果 Clip 中移除**（不保留零长 Element）；
  - `s >= 0` → 该 Element 与容器起点不相接，只按容器位移重定位：`clip_range = [s, retained_end)`，`source_range` 与文本不变；
  - `s < 0` → 该 Element 原本与容器起点相接并被向内截断：左截量 `-s`，`clip_range = [0, retained_end)`，媒体 `source_range.start += (-s)`。
  向外 Trim（`delta > 0`）时，只有原 `clip_range.start == 0`（与容器起点相接）的媒体 Element 会被向前延伸并消耗 source handle；内部已有 gap 的 Element（`clip_range.start > 0`）保持其绝对位置与局部长度不变，**不自动补帧或延长声音**（`TE-REQ-143`）。
- **Trim end**（`new_end`，`epsilon = new_end - 原 end`）：与 start 对称。`clip_range.end > 新 duration` 的 Element 被右截断（媒体同时缩短 `source_range.duration`）；`clip_range.end == 原 duration` 的 Element 在向外 Trim 时向后延伸并消耗 source handle；结束早于原容器末尾的内部 Element 保持不变。
- **拒绝边界**：任一结果的 `elements` 为空、任一媒体 Element 的 `source_range.start < 0` 或终点超出 Stream 时长、任一视频/字幕 Element 的新绝对边界不按 `edit_rate` 对齐（或视频源边界不按源帧率对齐）、或结果 Clip 的 kind 不再兼容所在 Track，整个原子操作结构化拒绝且零副作用。
- **反向 Trim 不等于 Undo**：Trim 只保存容器与每个 Element 的当前状态，不保存“被移除 Element”的历史。因此向内 Trim 后反向 Trim 只能恢复**仍存在且与边界重新相接**的 Element 到其 source handle 允许的程度；已被完全移除的 Element 不会回来，且重新延伸的 flush Element 可能揭示原本不在容器内的前后媒体。精确恢复唯一手段是 Undo（见 [Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)）。
- **Ripple trim / Roll trim**：复用同一 Element 截断算法；参与轨位移与拒绝条件（locked、sync lock、collision、source handle）不变，元素层不新增参与规则。
- **Split**（切点 `at` 必须严格落在 `Clip.timeline_range` 内部）：左侧结果保留原 Clip ID、原名称与原 `timeline_range.start`；右侧得到调用方提供的新 Clip ID。对每个 Element 按 `at` 与它的绝对有效范围求交：
  - 完全在左 → 只进左侧，`Element.id` 不变；
  - 完全在右 → 只进右侧，`Element.id` 不变；
  - 完全覆盖切点 → 两侧各得一段：**左侧保留原 `Element.id`**，右侧使用调用方提供的新 `Element.id`（与 Clip 的左侧保留/右侧新建规则一致），两侧 `clip_range`/`source_range` 同步切分，右侧媒体的 `source_range.start` 按切点增量平移；
  - 恰好结束于切点 → 只进左侧；恰好开始于切点 → 只进右侧；两者都不产生零长 Element。
  primary：左右两侧各自独立选择——原 primary 所在的一侧保留原 primary，另一侧的 primary 是该侧 `elements` 中的第一个；若原 primary 两侧都存在（切在 primary 内部），左侧（保留原 Clip ID 的一侧）保留原 primary，右侧新 Clip 的 primary 是它自己的第一个 Element。
  拒绝边界：任一侧 `elements` 为空、切点非 `edit_rate` 对齐、媒体切分导致 `source_range` 端点不按源帧率对齐或越出 Stream、或任一侧结果 Clip 的 kind 不再兼容所在 Track。
- **裁剪/分割后成为 Subtitle-only（或不再兼容所在 Track）的结果不隐式换轨**：Trim 与 Split 都只修改 Clip 内容，不创建或迁移 Track。会使结果 Clip 的 kind 与所在 Track 不再兼容的 Trim/Split 在到达该边界前结构化拒绝（拖动手势停在最后一个合法位置），Hint 由 app 反馈；改变 kind 只能经用户显式 Detach 或显式 Track 操作，不静默建轨。
- **Slip**：只按同一精确增量平移全部媒体 Element 的 `source_range`，逐值保持 `Clip.timeline_range`、`clip_range`、primary、顺序与字幕 Element 的文本与 `clip_range`；任一媒体 Element 越出 Stream 范围则整体拒绝。
- **Slide**：只移动 `Clip.timeline_range`，逐值保持全部 Element 的内部映射；左右相邻 Clip 的反向补偿复用现有 Slide 规则与拒绝条件。
- **Delete**：删除整个 Clip。若删除后 Timeline 无任何 Clip，继续按 `TE-REQ-017` 在同一事务清除全部空轨并清空 `main_media_track_id`。

### 15.6.1 具体输入/输出例子

下列例子的 `edit_rate = 25`、无向内容重叠，时间均为精确有理数。

**例 A·向内 Trim 与延迟短音频**

```text
容器 [100s, 110s)；元素：
  V(primary) video  clip_range [0.000s, 10.000s)  source_range [20s, 30s)
  A          audio  clip_range [0.500s,  9.500s)  source_range [5s, 14s)
  S          subtitle clip_range [1.000s, 4.000s)

Trim start → 102s（delta = -2s）：
  V: s = -2.000 < 0 → clip_range [0.000, 8.000)  source [22s, 30s)
  A: s = -1.500 < 0 → clip_range [0.000, 7.500)  source [6.5s, 14s)
  S: retained_end = 2.000 > 0，s = -1.000 < 0 → clip_range [0.000, 2.000)
容器 [102s, 110s)，primary 仍为 V。

再 Trim start → 105s（delta = -3s，相对 [102s,110s)）：
  S: retained_end = 2.000 - 3.000 = -1.000 <= 0 → S 被移除
  A: s = -3.000 < 0 → clip_range [0.000, 4.500)
  V: clip_range [0.000, 5.000)
容器 [105s, 110s)，primary 仍为 V。

再反向 Trim start → 102s（delta = +3s）：
  V/A 均与起点相接 → 向前延伸并消耗 handle：V clip_range [0,8.000)、A clip_range [0,7.500)
  S 不会回来（已被移除）
容器 [102s, 110s)，但 elements = [V, A]，与第 2 步不同。
```

结论：反向 Trim 只恢复仍存在的 flush Element；被移除的 Element 只能靠 Undo 恢复。

**例 B·向外 Trim 不自动延长内部短元素**

```text
容器 [100s, 110s)；V clip_range [0, 10s)、A clip_range [2s, 8s)（内部，不接边界）

Trim end → 112s（epsilon = +2s）：
  V 与末尾相接 → clip_range [0, 12s)、source +2s handle
  A 结束于 8s < 10s → 不变，clip_range 仍 [2s, 8s)、绝对仍在 [102s, 108s)
容器 [100s, 112s)，不存在“把 A 拉长到 12s”的隐式补声。
```

**例 C·Split 的 ID 与 primary**

```text
容器 [100s, 110s)；primary = V；elements = [V(0—10s), A(0.5—9.5s), S(1—4s)]
Split at 102s，调用方提供新 clip_id=clip-b 与三个新 element_id（e-v2、e-a2、e-s2）：
  左侧 clip-a（原 ID）：primary V（原 ID），elements = [V(0—2s), A(0.5—2s), S(1—2s)]
  右侧 clip-b（新 ID）：primary = e-v2（右侧第一个），elements = [e-v2(0—8s), e-a2(0—7.5s), e-s2(0—1s)]
  V、A、S 三者都跨切点，因此左右各得一段、右侧各取一个新 ID；左侧保留全部原 ID。
  右侧元素的 source_range 从切点继续（A: 原 [5s,14s) → 右 [6.5s,14s)）。
  若某元素完全落在一侧，则该侧保留其原 element_id，且不消耗新 ID。
Split at 103s（落在 S 内部、落在 V 与 A 内部）：
  左侧保留原 primary V；右侧 primary = 其第一个 Element（同样是 V 的右段新 ID）。
Split at 99s 或 111s：不在容器内部，拒绝。
```

**例 D·成为 Subtitle-only 的 Trim/Split**

```text
Media Track 上的容器 [100s, 110s)；elements = [A(0—10s), S(0—4s)]（A 为 primary）
Trim start → 101s：A 被移除后只剩 S → 结果 Clip 为 Subtitle-only → 不兼容 Media Track → 整体拒绝，
拖动手势停在可保留 A 的最后一个合法帧；用户需用 Detach 才能把 S 拆到 Subtitle 轨。
```

### 15.7 primary 丢失与重选

只有下面情况会隐式改变 primary：primary 所指 Element 不再存在于结果 Clip 中（Trim 截断导致该 Element 被移除，或 Detach 不保留它）。此时新 primary 是结果 Clip `elements` 中的**第一个** Element，不按媒体类型、primary 类型、ID 或 hash 顺序猜测。

- Trim：只可能因“primary Element 被整段裁掉”而重选；被截断但仍在的 primary 不改变。
- Split：左右两侧各自独立确定 primary，规则见 15.6 的 Split 条；保留原 Clip ID 的一侧优先保留原 primary。
- Detach：显式分离的 primary 规则由 15.8 拥有。
- 任何情形都不得产生 `primary_element_id` 不命中 `elements` 的 Clip。

### 15.8 Detach 的 Core 语义

Core 只提供确定性领域 primitive；放置计划、命令与菜单由 app/Qt 拥有，但 Core 必须能表达并验证分离结果，且同一次分离只产生一个不可分割的候选 Timeline。

- **部分分离**：从原 Clip 移除指定 Element，剩余容器保留原 Clip ID、原名称、原 `timeline_range`、原 primary（若 primary 未被移除）与剩余 Element 顺序；拆出 Element 保持自身 ID，进入一个持有原 `timeline_range` 的新 Clip，该新 Clip 的唯一 Element 就是它且为其 primary。
- **全部分离**：每个 Element 各成为一个单元素 Clip，各自持有原 `timeline_range`。原 primary 对应的结果继承原 Clip ID，其余结果获得新 Clip ID；结果顺序严格按原 `elements` 顺序，禁按类型优先级或无序遍历决定。原 Clip ID 优先跟随剩余实体，仅在无剩余实体时由原 primary 对应结果继承。
- 分离不改变任何 `clip_range`、`source_range`、文本、`conform`、`muted` 或 `timeline_range`；不自动收紧短 Element 容器，不把延迟音频贴到容器起点。
- 分离结果之间没有持久 group、link、轨道绑定或联动来源反向引用。共同引用同一 Asset/Stream 不建立任何共同编辑关系。
- Core 不决定新轨的插入位置或默认控制状态；该放置契约由 [Workspace Lifecycle §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 拥有，但源轨保留与“Detach 不触发空源轨清理”是 Core 可验证的不变量：分离 primitive 不得移除源 Track。

### 15.9 校验与错误

切换后的 `Project` 构造、`TimelineEditor` 替换与 reader 必须整体拒绝：空 `elements`、`primary_element_id` 未命中、Element ID 冲突、`clip_range` 越界或非帧对齐、`source_range` 与 `clip_range` 时长不等或越出 Stream 范围、非法 `conform`、Subtitle Element 携带媒体字段、媒体 Element 携带文本、Subtitle-only Clip 落在 Media 或 Subtitle Track 的 kind 错配、Media Clip 落在 Subtitle Track、Track overlap、`main_media_track_id` 未命中、以及任何残留 `AVClipLink`/`av_clip_links`。错误继续使用 `CoreError`/`ErrorCode` 与既有 `ProjectFormatError` 边界，不新增与 `ErrorCode` 并列的第二错误枚举体系。

### 15.10 consumer 义务

- `movix.editing`：全部编辑 operation 与 Detach 以单事务提交，见 [Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)。
- `movix.app`：单容器放置计划、source patch/target 与菜单/命令，见 [Workspace Lifecycle §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。
- `movix.program`/`preflight`：多视觉层序、多 Audio 贡献、字幕有效期与控制状态等价，见 [Program Semantic Evaluation §27](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。
- `movix.ui.qt`：单卡投影、命中与分离菜单，见 [Timeline Rendering Architecture §12](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)。
- `movix.media`：Element 级 sample identity 与迟到隔离，见 [Timeline Filmstrip Sampling §12](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) 与 [Timeline Waveform Sampling §12](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)。
- `movix.compiler`：Simple Plan 输出同一 v0.5 目标 Project；选择范围内多分量装入一个 Clip，见 [Simple Plan JSON v0.1](../formats/SIMPLE_PLAN_JSON_V0_1.md)。

### 15.11 P1 决定与 2026-09-19 复审修正

#### P1 已决定（选择 A）

**首版每个 Clip 至多包含一个视频 Element，允许零个或多个音频 Element 与字幕 Element。**

不变量归属：由 Core `Clip.__init__` 统一校验并拒绝第二个视频 Element。构造、编辑 primitive 与 v0.5 reader 都通过同一类型构造 Clip，因此复用同一条不变量；**不得**只在 codec 或 app 放置 gate 限制，也不得为此新增持久层序字段、空枚举值或预留 API。容器仍保持稳定有序 `elements`。

决策依据（已复核的最小反例）：源 Media Track `t` 上的 Clip `elements = [V1(primary), V2, V3]` 同时有效，层序按 `(track index, element index)` 升序且 `visible = layers[-1]`，原可见画面 = V3。部分分离 V2 到源轨正下方新轨后，层序变为 `[V1, V3]`（轨 t）+ `[V2]`（轨 t+1）= `[V1, V3, V2]`，`visible` 变为 V2。

原因是结构性的：同一 Track 的全部 Element 在全局层序中是**连续一段**，把其中任一 Element 移到另一条 Track 必然改变它与同 Clip 其余 Element 的相对顺序。所以“紧邻新轨放置 + 完全独立（无 group/link/第二层序 owner）+ 任意多视频分离输出不变”在当前层序模型下不能同时成立；只有被分离的视觉 Element 构成原视觉顺序的前缀/后缀，或全部分离时才等价。**因此“全部分离多视频必然保持画面”是无效推论，不属于首版支持范围，也不得作为承诺。**

选择 A 后为何等价（覆盖首版全部可达输入）：Clip 含 0 或 1 个视频 Element。把该唯一视频移到源轨正下方新轨后，源轨不再有视频贡献，而新轨仍位于原先位于源轨下方的各轨之前；因此“是否存在更靠后的视频贡献”这一条件逐时刻不变，可见画面与分离前相同。含 0 个视频的 Clip 分离只影响音频/字幕，视频贡献不受影响。

首版每条可达路径至多一个视频 Element，因此 A 不缩减任何当前可达能力；它只是把不可达的多视频输入从“合法但无定义等价性”改为明确非法。未被采纳的备选：

- **（B）保留多视频合法并声明分离可能改变可见画面**：直接违反 `TE-REQ-145`“分离不得因轨道位置改变用户看到的内容”，不采用。
- **（C）为视觉 Element 引入持久全局层序序号**：能保留多视频 Detach 层序，但新增一个与 Track 顺序并行的持久层序 owner，与已定规则直接矛盾。若未来重新提案多视频，必须先在一个 Accepted owner 中解决层序归属。

#### 后续分层（不属本次交付）

| 能力 | 状态 | 重开条件 |
| --- | --- | --- |
| 多视频 Element 与合成/alpha 叠加 | 明确非法（Core 拒绝第二个视频 Element） | 真实合成 consumer + 已 Accepted 的层序 owner |
| 图片 Element | 不实现（无 Image Stream/导入路径） | 真实图片导入路径 + Program/Export consumer |
| 文字/字幕内部属性编辑、布局、样式 | 不实现 | 独立 Product 场景 |
| 字幕真实渲染/导出 | 不实现（保持 unsupported） | 同上；在此之前不得成功导出却静默丢字幕 |
| 多音频 Element 创建 | **本次实施范围内**：模型/JSON/editing/Program 支持，且真实用户入口必须接通（最小路径与接线计划见 §15.12） | 唯一待确认的产品选择为 Q1（控件形态：Q1-A 有序多选 vs Q1-B 附加列表） |

#### 本次已修正（相对首版草稿）

- **C1 Subtitle 承接轨控制状态**：承接轨控制状态改为按目标 TrackKind 分别成立（见 15.4），不再无条件继承源轨 `muted`/`soloed`。
- **C2 音频对齐**：删除“所有 Element `clip_range` 按 `edit_rate` 对齐”的泛化表述，改为只有视频/字幕 Element 与含它们的 Clip 需要帧对齐，音频不受 `edit_rate`/sample rate 对齐约束（见 15.5），与 v0.4 实际行为和 [Timeline Core §4](TIMELINE_CORE_V0_2.md) 逐值一致。
- **C3 时间编辑与 ID**：补齐 Trim 向内/向外、内部 gap、移除语义、反向 Trim 与 Undo 的区别、Split 的 Clip/Element ID 分配、两侧 primary、Subtitle-only 不隐式换轨，并给出具体例子（见 15.6、15.6.1、15.7）。
- **C4 字幕能力边界**：删除“含字幕 Element 的 Project 求值成功且字幕被忽略”的说法，改为字幕 Element 使 Program 求值为 **Unsupported**（与现有 `TextClip` → `ProgramUnsupportedCode.TEXT_CLIP` 行为一致），保存/编辑支持与播放/导出支持分开声明（见 [Program §27.4](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)）。
- **C5 源坐标契约（2026-09-19 复审后修正）**：首版草稿把 Source Monitor 的 Asset presentation range 原样当作 `Element.source_range`，**错误**。已按 `TimelineEditor._local_source_range` 与 `_target_project` 的真实行为修正为：app 提供 **Asset presentation range**，容器并集在 presentation 坐标中计算，`Element.source_range` 是**流内**坐标（`asset_range.start − presentation_offset`，并受 `end <= stream.duration` 约束）。换算提取为唯一 owner `movix.core._source_mapping.local_source_range`，`TimelineEditor` 与放置装配共用；契约与测试同步修正，并用与 `TimelineEditor` 的逐值对照（而非只比装配数字）验证实际选取的源区间。
- **C6 Element 身份**：`assemble_clip` 不再用 `stream_id` 充当 Element ID。每次放置由 app 计划的现有身份分配 owner 生成独立 Clip/Element ID 并在计划冻结后于重试与 Undo/Redo 回放中保持稳定；媒体引用（`asset_id`/`stream_id`）与实例身份分离；显式 primary 解析的是 `primary_element_id`，不得用 `stream_id` 命中。

#### 元素算法完成清单（原子切换前必须全部就位）

- **已完成**：Detach（`_composite_detach` + 承接轨计划）；Trim start/end；Split；Slip；§15.7 的 Trim/Split primary 重选；Slide（同轨左右邻居反向补偿）；Ripple trim start/end（下游位移，参与者 = 本轨 + `sync_locked_track_ids`，锁定参与者整体拒绝）；Roll trim（共享切点）。
- **尚未实现**：无（本节范围内已全部实现）。
- 所有已实现算法共用同一元素代数（`_composite_clip_edit`），并通过 `CompositeTimelineEditor` 的 Core 编辑器入口发布：单次提交、全量校验、失败零副作用。**这些是 Core 层证据，不是 editing/history/session 或产品接线证据。**

#### 接线状态

本节、[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md)、[Program §27](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Workspace §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Rendering §12](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 与两份取样契约的本节增量均已实现并接入生产入口；v0.4 模型、reader/writer 与 `AVClipLink` 已删除。自动证据见各节列出的聚焦测试与 `python -m pytest` 全绿。剩余 `DEFERRED` 证据仅为正式物理 Windows GUI 人工验收。逐节 Acceptance 状态见 §15.13。

### 15.12 多音频 Element 的创建入口（本次实施范围内）

P1 = A 允许一个 Clip 含多个 Audio Element。**该能力的真实创建入口属于本次实施范围**，不是后续任务；没有用户路径的“允许”不成立。本节固定现状事实、缺失接线与最小可用路径；下一接线点写在末尾。

#### 已核实的现有积木

- **Asset 已能确认多个音频流**：Import Review 的 `selected_stream_ids` 本身就是集合（`_workspace_media_import.py`），`Asset.confirmed_stream_ids` 是元组，因此“同一素材确认两条音频流”今天已经可保存。
- **逐流精确映射已存在**：`movix.app.source_range.SourceRangeLibrary` 以 `(asset_id, stream_id)` 为键保存每个流的 Source In/Out（`set_range` / `set_in_point` / `set_out_point` / `get_range`），即“逐流精确映射”的 owner 已在。
- **patch 只有两个分量**：`PatchComponent` 恰为 `VIDEO` / `AUDIO`；`SourceComponent` 持有候选 `stream_ids` 与**单个** `selected_stream_id`，`resolved_stream_id` 是标量。
- **放置链路是标量**：`AppendCommandPayload` / `InsertCommandPayload` / `OverwriteCommandPayload` / `PlaceCommandPayload` 与四个 `*ClipsEdit` 都只有标量 `video_stream_id`、`audio_stream_id`。

#### 缺失的接线（本批要做完的部分）

1. **Source 选择（Q1-A，已确认）**：`PatchComponent.AUDIO` 的解析从“选中一个流”改为“按稳定候选流顺序选中一个或多个已确认音频流”；默认解析结果与今天完全相同，关闭 AUDIO patch 时不放置任何音频 Element。选择器显示已选数量，并把“参与放置的选中集合”与“当前查看/编辑 In/Out 的那一条流”作为两个独立状态；切换查看对象不得丢失选中集合。控件形态由 [Rendering §12.6](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 拥有。
2. **放置载荷**：四个 Command payload 与四个 `*ClipsEdit` 把标量 `audio_stream_id` 替换为有序的音频分量集合，每项携带 `(stream_id, source_range)`；`video_*` 保持标量（P1 = A）。`source_range` 逐流取 `SourceRangeLibrary` 的该流范围，缺失时回落到本次placement 的有效共同范围——这正是现有“逐流精确映射”的消费点，不新增第二套范围语义。
3. **app 计划**：`TargetPatchSession` 与放置计划输出该有序音频分量集合；歧义（同一批出现重复流、未确认流、目标不可证明）继续按现有 `TE-REQ-019` / `TE-REQ-047` 结构化阻塞，不猜测。
4. **Core/editing**：一次放置构造**一个** `Clip` = 1 个 Video Element（如有）+ N 个 Audio Element。容器 `timeline_range` 取本次 placement 的公共有效范围；每个 Audio Element 的 `clip_range`/`source_range` 由它自己的流范围推导，比容器短的流保留自身起点偏移，不拉伸、不补帧（`TE-REQ-143`）。单事务、一个 history entry。
5. **Qt**：Source patch 区的音频选择控件与 placement ghost 投影该集合；Timeline 仍是单卡。

#### 唯一需要产品选择的问题（Q1）—— 已确认 Q1-A（2026-09-19）

用户已确认 **Q1-A**：复用现有 Source patch 区 AUDIO 流选择器改为多选，不新增“附加音频流”面板或第二份选择状态。派生的精度约束（默认保持单流行为、选中集合按稳定候选流顺序、显示已选数量并逐流可辨认、区分“选中参与放置”与“当前查看/编辑 In/Out”、切换查看对象不丢集合、逐流 In/Out 存于 `SourceRangeLibrary`、关闭 AUDIO patch 不放置音频）与**精确的 source_range / presentation offset / 容器 / `clip_range` 换算**由 [Workspace Lifecycle §29.8](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 拥有；§29.8 已按逐例（默认单流、延迟+短音频、不同 In/Out、video 偏移非帧对齐拒绝）固定换算与拒绝边界。第 1 项与第 5 项的控件形态随之确定。

曾被比较但未采用的 Q1-B（保留单选并另加“附加音频流”列表）不再作为候选，也不得在实现中保留第二份选择状态。

#### 下一接线点与禁止项

- 下一接线点：`Track`/`Timeline`/`Project` 目标形状与 semantic snapshot → Core 放置 primitive（多音频 Element）→ `movix.editing` 四个 placement operation → `movix.app` plan/payload → Qt 控件。每一步都以上一步的类型为输入，不在 consumer 就绪前切换全局 `TrackKind` 或产品 reader。
- 禁止：用手写 fixture、直接构造 `Clip(...)` 或测试专用入口冒充用户路径并宣称多音频产品完成；在用户路径接通前，多音频 Element 只按“模型/JSON/editing/Program 支持”声明。

### 15.13 Acceptance 状态（按章节，不整体宣称）

| 章节 | 状态 |
| --- | --- |
| Core `Clip`/`Element` 值对象、单一归属、primary、`clip_range`/`source_range` 不变量、至多一个视频 Element、元素级对齐规则 | **Accepted**：已实现为 `movix.core._composite_clip`，聚焦测试 `tests/core/test_composite_clip.py` |
| 源坐标换算（Asset presentation ↔ 流内 source range） | **Accepted**：实现为 `movix.core._source_mapping.local_source_range`，`TimelineEditor` 与新装配 primitive 共用；聚焦测试覆盖非零且逐流不同的 `presentation_offset`、合法源尾边界与越界拒绝，并与 `TimelineEditor` 逐值对照 |
| 目标 graph（`CompositeTrack`/`CompositeTimeline`）与 Clip/Track/Timeline 文档 codec | 已实现并有聚焦测试；**私有，未接入产品 reader** |
| 源坐标换算、放置装配 `assemble_clip`、分离 `detach_clip_elements` | 已实现并有聚焦测试；**尚未被 editing/app/Qt 消费** |
| 元素代数 `_composite_clip_edit`（Trim start/end：逐元素截断/移除、flush-only 外延、源锚定与同步时长；Slip；Split：两侧身份分配与 primary 重选；`ripple_head_trim`：只改内容入点、容器起点不动）与轨道级 `CompositeTimelineEditor` 编辑（`trim_clip_*`/`slip_clip`/`split_clip`/`slide_clip`/`ripple_trim_clip_start`/`ripple_trim_clip_end`/`roll_trim`） | **Accepted（按实际验证范围）**：已实现并有聚焦测试，验证入口是 **Core 编辑器入口**（非 editing/session 或产品接线证据）。普通 Trim 保持“禁止负 Timeline 起点”约束；Ripple 的容器定位规则不同（`new_start` 表示入点编辑增量，容器起点不变），因此 Timeline 0 处可向左恢复。Ripple 参与规则**沿用既有 owner**（`TimelineEditor._resolve_ripple_participants` 与 `TE-REQ-105`）：主编辑轨锁定即拒绝，额外 sync-lock 参与轨仅在实际有阈值处/之后内容要移动时拒绝；`§15.6`“参与规则不变”与 `TE-REQ-105` 继续有效，本批未新增产品语义。帧对齐与源边界由同一 `validate_clip_media_bindings` 强制，失败零副作用 |
| 目标聚合 `CompositeProject`/`CompositeSequence`（`main_media_track_id`）、v0.5 整文档 codec、目标 semantic snapshot | 已实现并有聚焦测试；**未接入产品 reader/writer 与 ProjectSession** |
| Core 编辑 primitive `CompositeTimelineEditor`（Track add/remove/reorder/rename/lock/sync/mute/solo、Clip insert/move、Element mute、`detach_clip` 含承接轨计划与控制状态继承）与完整数据操作链（装配 → 入 Project → 编辑/分离 → 序列化 → 重读逐值对照） | 已实现并有聚焦测试；**已接入既有 `movix.editing` history engine**（`CompositeTimelineChange` + `prepare_project_execute/undo/redo`，单一 engine、无平行 replay），真 Undo/Redo、revision；**产品 ProjectSession 仍是 v0.4 owner，切换未完成** |
| Detach 结果到实际归属轨的完整映射（`CompositeDetachPlacement`：身份继承者按 `Clip.id` 查找、留源轨者也可定位）、Detach All primary 位于中间/末尾与 Subtitle primary 的轨道计划 | 已实现并有聚焦测试 |
| 删除空主轨与 `main_media_track_id` 清除的单候选原子发布（`_replace_timeline_and_main_media_track`）：候选 Sequence **在修改任何状态之前**于局部变量中构造，随后图与 Sequence 一起赋值、统一校验、失败一起回滚；**不关闭校验、不吞掉程序错误** | 已实现并有聚焦测试（含“有效候选 Timeline + 格式非法主轨 ID → 构造拒绝后 Timeline/Sequence/snapshot 均原样”的回归） |
| v0.5 reader 的统一 `CoreError` → `ProjectFormatError` 转换边界（保留既有 `ProjectFormatError`、不吞程序错误）与非法 Sequence ID/重复标记/非法主轨引用拒绝 | 已实现并有聚焦测试 |
| Element 级取样解析 `resolve_element_video_sample`/`resolve_element_audio_sample`（`movix.core._composite_sampling`，只解析请求的 Element、遮挡仍按自身映射、未命中返回 `None`、错误 kind/未知 ID 结构化拒绝） | 已实现并有聚焦测试；**尚未接入 `movix.media` filmstrip/waveform**（样本身份 `element_id` 与 UI 迟到接受身份属原子接线批） |
| §15.6 Trim/Split/Slip/Slide Element 算法、§15.7 primary 重选（Trim/Split 部分） | 已实现并有聚焦测试（Core 编辑器入口与复合 operation 候选），验证范围见 §15.11“元素算法完成清单”；**未接入产品编辑命令** |
| §15.9 校验、§15.10 consumer 义务、Project JSON v0.5 / Unified History §18 / Program §27 / Workspace §29 / Rendering §12 / Filmstrip §12 / Waveform §12 | 已实现并接线 |
| 全量模型切换、fixture 重建、`TE-SC-056`–`062` 人工验收 | 自动与 fixture 重建已完成；正式物理 Windows GUI 人工验收 `DEFERRED` |

#### 已形成的 Core 数据操作链与下一接线门

已验证的链（`tests/core/test_composite_project_chain.py`）：装配复合 Clip → `insert_clip` 纳入 `CompositeProject` → `move_clip` 编辑 → `detach_clip`（含承接轨计划）→ 每个状态经 v0.5 bytes 序列化后重读，逐值对照 Clip/Element/Track/Sequence 身份、精确时间映射（`clip_range` 与流内 `source_range`）、轨道归属、控制状态与 primary；snapshot 在序列化边界前后 sha256 相同，并能检测 Element 级变化；失败路径（轨道数不符、locked 轨）在快照上零副作用。

下一接线门（按依赖顺序）：

1. `movix.editing`：`_composite_operations` 已实现**私有候选构造**（`append`/`place`/`insert`/`overwrite`/`detach` 单候选，复用 Core `assemble_clip` + `CompositeTimelineEditor` 元素算法：Append 落点=Timeline 内容 EOS、Place 显式时间且重叠即冲突、Insert 对参与轨（target + sync_locked/显式）下游同增量位移、Overwrite 用 Core 元素算法就地裁切交叉内容：只落一侧用 `trim_clip_start`/`trim_clip_end`，两侧都有残留用 `split_clip_residues` **直接构造保留的左右残片**（不建注定删除的空中间 Clip、不放宽非空不变量，身份按实际保留结果分配）；返回新 `CompositeProject`，输入不被改写、失败零副作用；detach 候选同时保留 Core 返回的 Clip→Track 映射，供 selection/history 直接消费，不按轨序/ID 再猜；聚焦测试 `tests/editing/test_composite_operations.py`）。这**不是**正式 operation/session/history 接线，**尚未**接 ProjectSession 与 history。下一步把 `insert_clip`/`move_clip`/`detach_clip` 包成 `PlaceClipsEdit`/`MoveClipEdit`/`DetachClipElementsEdit` 并接 ProjectSession 与 history（真 Undo/Redo、dirty、revision）。既有 history 引擎以 delta change 记录（`TimelineGraphChange`/`TimelineTrackOrderChange`/`TimelineTrackStructureChange`/`SequenceMainTrackChange` 等）+ 每对象 before/after `*Snapshot` + 严格 correlation 门禁构成；复合模型需要等价的一组 change 类型与 `CompositeProject` 应用/回放路径，**不得建立第二套 history owner**，必须在同一引擎内扩展。**序列化重放只能称为保存重开/状态恢复**；真 Undo/Redo 必须经 operation/session 验证一个 history entry、dirty/revision、身份与时间映射精确恢复以及失败不入历史；
2. `movix.program`：多音频 Element 全参与混音、每 Clip 至多一个视频 Element 的层序、字幕 unsupported 边界；
3. `movix.app`：多音频分量集合的 plan/payload、Source patch Q1-A 多选、分离菜单与放置 ghost；
4. `movix.ui.qt`：单卡投影、多选选择器、分离菜单；
5. 原子切换：`TrackKind`、产品 reader/writer、fixture 重建、删除 `AVClipLink`/companion/配对路线。

#### 已完成的编辑/history 私有路径（2026-09-19 起）

`movix.editing` 现已在**同一 history owner** 内实现复合模型的正式事务与回放：

- `CompositeTimelineChange`（`_project_history.py`）作为 `ProjectChangeSet` 的 closed change 成员，携带 before/after `CompositeTimeline` 与 `main_media_track_id`；correlation 与合并规则沿用既有 `ProjectMutationTransaction`/`ProjectHistoryEntry`。
- 既有 `_project_history_engine.prepare_project_execute/undo/redo` 直接接受 `_TargetProject | CompositeProject` 并在同一函数内分派 clone/snapshot/apply；`_apply_change` 增加 `CompositeTimelineChange` 分支。**没有第二套 prepare/replay/correlation 实现**（本轮曾新增的 `_composite_history_engine.py` 已删除）。失败不入历史、no-op 不产生 entry、stale/correlation 结构化拒绝均与 v0.4 一致。
- `build_composite_transaction` 与全部复合 operation：`CompositeAppendEdit`/`CompositePlaceEdit`/`CompositeInsertEdit`/`CompositeOverwriteEdit`/`CompositeDetachEdit` 及 `CompositeMoveEdit`/`CompositeTrimStartEdit`/`CompositeTrimEndEdit`/`CompositeSlipEdit`/`CompositeSlideEdit`/`CompositeSplitEdit`/`CompositeDeleteEdit`（`_composite_edits.py`）把一次 intent 变成单事务。
- 本轮曾新增的 `_composite_session.py` 与 `movix.app.composite_placement_execution` 已删除：复合模型的生命周期/saved baseline/dirty/revision 继续由**既有 app `ProjectSession`**（`movix.app.project_session`）拥有，editing 只承担事务与历史。切换后该 session 改为持有复合 Project 并调用同一 engine。

聚焦证据：`tests/editing/test_composite_history.py`、`test_composite_edit_operations.py`、`test_composite_track_operations.py`、`test_composite_sequence_operations.py`（引擎层：单 entry、revision、精确 Undo/Redo、no-op、stale、失败不入历史）。

**正式 app `ProjectSession` 工程编辑/保存链（2026-09-19 起）**：既有 `movix.app.project_session.ProjectSession` 现同时承载复合 Project（clone/snapshot 分派），`project_edits._build_project_mutation_transaction` 在候选为 composite 或请求含复合 operation 时走单一 `build_composite_transaction_for_operations`；`movix.app.timeline_editing.TimelineEditCoordinator` 新增 `place_composite_plan`/`move_composite_clip`/`detach_composite_clip` 真实 consumer。证据 `tests/app/test_composite_project_session.py`：经正式 session 完成 Q1-A 计划→放置 Video+两路 Audio→Move→指定 Element Detach 各一个 history entry、Undo/Redo 逐值恢复、编辑后 Undo 回保存内容时 `is_dirty` 恢复 False、revision 正常推进、Save/Save As 经 `ProjectStorage` v0.5 round-trip 重开逐值一致。这些经正式 session 的证据覆盖 `TE-SC-061` 的编辑/Undo/dirty/Save 部分。**Program evaluator（2026-09-19 起，部分迁移）**：`movix.program.evaluation` 现消费复合 Project——`_admit_program_evaluation` 接受 `CompositeProject` 与复合 semantic snapshot；视频/音频选择改用 `_element_evaluation`（`select_visible_video`/`video_contribution`/`select_audio_contributions`/`collect_boundaries`），分段求值、多音频贡献、视频时间顺序与 Element mute/solo 均按 Element 解释；`ProgramVideoSpan`/`ProgramAudioSpan`/`ProgramInstantVideo`/`ProgramInstantAudio` 新增必填真实 `element_id`；`_scan_program_unsupported` 改用 `subtitle_unsupported_targets`（Subtitle Element 保持 `TEXT_CLIP` 阻塞）；`ProgramInputCorrelation.project_snapshot` 接受复合快照。正向证据 `tests/program/test_composite_program_evaluation.py`：经正式 session 创建的 Video+两路 Audio 复合 Project → evaluator → 两路 Audio 的 `element_id` span、单段双贡献与三路 source dependency。

**Program 输出链迁移进展（已收敛套件）**：

- **向量与加载器**：`tests/vectors/program_semantics/v0_1/*.json` 已迁为 `movix.project.v0.5`（每个旧 Clip 成为一个含真实 Element 的复合 Clip，保留 product 场景与 Clip/Track ID），预期 span/instant 补上真实 `element_id`；`test_program_semantic_vectors` 改用 `composite_project_from_dict`，`tests/program` 共 **198 passed**。`test_program_semantics_models` 的 DTO 字段单测同步到 `element_id`。
- **preflight**：`movix.preflight._assembly` 与 `movix.app.preview_preflight`/`movix.export.preflight` 接受 `CompositeProject` 并使用复合 semantic snapshot；`tests/preflight` 共 **58 passed**。
- **Preview/Export**：`movix.app.media_observation_planning` 对复合 Clip 逐 Element 产出 asset/stream 绑定；`tests/export` 共 **118 passed**（含 `test_pyav_export_backend` 的共享 mixer/两源导出、绝对音频网格与硬切；`tests/vectors/export_plan/v0_1/basic_program.json` 迁为 v0.5，`audio_contribution_clip_ids` 从 `audio-a` 修正为单卡 `video-a`）。
- **Detach 输出等价**：`tests/program/test_composite_program_evaluation.py` 经正式 session 放置 Video+两路 Audio → evaluator → Detach 一个 Element 后，按时间投影的 video/audio source mapping 逐段相等，且被拆 Element 保持原 `element_id`、归属新 Clip。

**已继续收敛的 consumer**：`tests/app/test_av_preview_coordinator.py`（44→0，改用 `make_composite_scenario`/`make_composite_linked_av_scenario` 与复合快照）、`tests/app/test_preview_coordinator.py`（3→0）、`tests/app/test_audio_playback_vectors.py`（11→0，`tests/vectors/audio_playback/v0_1` 的嵌入 project 迁 v0.5）、`tests/media/test_independent_audio_product_fixtures.py`（19→0，`tests/fixtures/media/generate_project_fixtures.py` 迁 v0.5 并重建 committed fixture 与 hash）与 `tests/media/test_av_sync_smoke.py`（1→0）；`movix.app.media_relink`/`media_replace` 的引用扫描改为逐 Element（`_iter_asset_media`/`_iter_asset_elements`），`media_observation_planning` 逐 Element 产出 asset/stream 绑定。

**仍未完成（已登记）**：产品 reader/writer 仍为 v0.4，因此**正式 Workspace `DOCUMENT_OPEN`/Open/Reopen 仍未接 v0.5**；`tests/app/test_workspace_commands.py` 的 3 个 fixture-based drag 用例（7 个参数化）与 `tests/app/test_workspace_native_cutover.py::test_open_accepts_v04_media_smoke_fixture_with_json_suffix`、`tests/app/test_media_relink_product.py::test_relink_router_uses_fresh_affected_clip_ids_for_history_metadata`、`tests/app/test_media_replace_product.py::test_same_path_changed_replace_updates_baseline_and_stream_facts_atomically` 因 reader 未切而失败，归属「产品 reader/schema 切换」而非 e2e 缺陷。`movix.ui`（单卡投影/Qt）、`movix.media` Element 取样、`movix.compiler`、app 命令/拖放/Q1-A 控件与 `magnetic` 仍未迁移。不得据此宣称完整产品切换或全仓通过。

**在该顺序完成前，`CompositeProject`/codec/snapshot/editor 都只是私有 foundation；产品可观察的 Undo/Redo 仍只在 v0.4 图上存在，复合 operation 与 session 尚未被任何产品入口消费。**

**私有模块互相调用只证明目标模块依赖已经建立**：它不等于产品接线完成，也不构成功能完成声明。在 `movix.editing` 的 placement operation、`movix.app` 的 plan/payload/Source patch 与 Qt 控件真正消费这些类型之前，本节所有增量只能按“已实现且聚焦验证的私有 foundation”登记。

2026-07-27战略总对话接受原Model基础；2026-07-29的`DEC-PJM-TARGET-001`进一步把第一代Project收紧为exactly one Sequence + exactly one exclusively owned graph。当前代码已完成目标Model、v0.4 JSON、Compiler、ProjectSession及产品调用方切换；Package API Map、PROJECT_CONTEXT、DOCUMENTATION_INDEX与相关详细Contract已经同步，结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布。本轮只同步当前实施状态，不改变任何公开行为。Program Semantic Evaluation、完整专业NLE语义与正式性能基线仍未由本批完成。
