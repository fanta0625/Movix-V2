# Movix Sequence / Program Model v0.1 Contract

## 1. 状态、owner 与授权边界

- 契约版本：`movix.sequence_program_model.v0.1`。
- 状态：**Accepted；2026-07-27经战略总对话审核接受。**
- 日期：2026-07-27。
- 实施状态：**M1私有foundation已由REVIEW-MH-003通过战略审核；M2私有实现已由REVIEW-M2-001通过战略审核；M3私有实现已由REVIEW-M3-001于2026-07-28通过战略审核。** M2只建立explicit legacy v0.2 single-Timeline materialization seam与隔离candidate；M3只在该未发布candidate中按exact identity和调用方声明的before state原子替换ProgramSettings、同步Timeline rate投影并执行完整Model/Core校验。M1–M3都不是包级公共API、持久化或产品能力；Project JSON、Package API Map、`__init__.py`、`__all__`、Program Semantic Evaluation、Runtime、Monitoring、Export、Workspace、Qt及产品接线仍未授权。
- 长期 owner：`movix.core` 拥有 Project、Sequence、ProgramSettings、Timeline graph 与领域合法性。
- legacy v0.2输入仍由调用方拥有；foundation只拥有从输入值构造出的隔离目标candidate，不接管、不原地升级也不回写输入Project。
- 配套Accepted Contract：[Project-level Unified History v0.1](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)。History 契约拥有事务顺序、cursor、branch、revision 交接与回放；本文不重复定义这些语义。
- 已接受上位决定：[Sequence / Program Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) 与 [ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)。

本文固定子批次1的目标领域模型、合法性、构造、替换、mutation target、错误分类，以及 Project JSON Migration 开始前的受控实施 seam。本文不定义 Project JSON 字段、schema、版本号、默认值或迁移算法。

真实来源优先级为：

```text
用户结果与产品下限      -> Accepted Product / Requirements
聚合、owner与依赖边界  -> Accepted Architecture + ADR-0004
目标Model公开行为       -> 本Accepted Contract
当前已公开行为          -> Timeline Core v0.2 Contract + 契约测试
当前实际行为            -> 当前代码 + 测试
阶段状态                -> docs/PROJECT_CONTEXT.md
```

本文中的候选类型、字段、方法和错误值都不是当前 API。Contract Accepted不等于已经实现或公开；只有后续实现、导出和契约测试同时完成后，才能更新 Package API Map 与当前公开数量。

## 2. 目标、非目标与固定不变量

### 2.1 目标

1. 第一代目标 Project 恰有一个产品 Sequence，不建立 current Sequence selector。
2. Sequence 拥有稳定产品 identity，并通过引用排他拥有 exactly one Timeline graph。
3. 同一可变 graph 在一个 Project 内最多一个 Sequence owner。
4. ProgramSettings 只拥有真正 Sequence-global 的根设置；首批最小值固定为 edit rate 与持久 Canvas。
5. ProgramSettings 是 edit rate 的唯一产品 owner；当前 `Timeline.edit_rate` 只能作为受约束兼容投影。
6. 固定构造、全量验证、替换、mutation target、错误分类与失败原子性。
7. 在不修改 Project JSON v0.2 的前提下建立不会污染当前产品路径的显式 foundation seam。
8. 明确未来目标公共 API 候选、owner-internal seam 与仅架构角色。

### 2.2 非目标

- 多 Sequence、Sequence selector、nested、compound、multicam 或 graph 共享。
- 完整 effects、mask、keyframe、专业 mix、color、titles、graphics 或 captions 模型。
- Project JSON 表示、迁移分类、字段、版本、写入或恢复算法。
- `movix.program`、Program Semantic Evaluation、Consumer Preflight、Monitoring 或 ExportPlan vNext。
- Workspace、per-tab composition、Qt、AI 入口、Media 产品入口或 UI。
- 修改当前 `Project`、`Timeline`、`TimelineEditor`、公开导入面或测试。

### 2.3 不变量

- Core Project 是唯一持久工程真相。Sequence、ProgramSettings 与 graph 不能在 app、Qt、Export preset 或 session state 中复制出第二份可写真相。
- 第一代目标 Project 的 Sequence 数量必须是 exactly one；`None`、空集合或多项都非法。
- Sequence 的 graph 引用必须命中同一 Project 内存在的 exact Timeline identity，并且一个 graph identity 最多被一个 Sequence 引用。
- Track、Clip、`AVClipLink` 及 trim、placement、Track 归属/顺序、audio、text/title/caption、cut/transition、对象 effect/mask/keyframe只有一份 graph 真相。Sequence 不复制这些对象。
- ProgramSettings 不含万能 metadata、开放字典、插件 payload 或“以后可能用”的模糊字段。
- edit rate 只能通过 ProgramSettings mutation 改变。目标调用方不得直接设置、替换或推断 `Timeline.edit_rate`。
- Canvas 必须显式、完整、持久；不能从媒体、窗口大小、session-only Canvas、Monitor zoom 或 Export preset 猜测。
- 所有工程时间继续使用 `Time`、`FrameRate` 与 `TimeRange`；Canvas 的像素几何使用精确整数和有理数，不使用 float。
- 任一构造、替换或 mutation 失败时，已发布 Project/Sequence/graph 与调用前规范等价。

## 3. 当前 v0.2 事实与目标差距

当前事实必须诚实保留：

- `Project.timelines` 可以为空、单项或多项；`main_timeline_id` 可空且只是技术 locator。
- `Timeline` 持有稳定 ID、`edit_rate`、Track/Clip graph、`AVClipLink` 与 metadata。
- `Project.create_timeline()`、`set_main_timeline()`、`get_timeline()`、`edit_timeline()` 与 `_replace_timeline()` 共同构成当前 Timeline 容器和编辑路径。
- `TimelineEditor` 已以“构造完整候选 Timeline，验证后一次 replacement”证明单次 graph primitive 的失败原子性。
- `DocumentSession` 当前 New 创建30/1的main Timeline，Open自动激活`main_timeline_id`；该行为是当前单文档实现事实，不是目标Sequence选择器。
- Project JSON v0.2只持久化Timeline edit rate，没有Sequence、ProgramSettings或持久Canvas。

因此，下列推断全部禁止：

- 把`main_timeline_id`自动当成Sequence identity；
- 把所有`Project.timelines`自动变成产品Sequence；
- 从唯一或第一项Timeline静默生成Sequence；
- 从当前Export preset、private Canvas session、媒体metadata或窗口方向生成ProgramSettings；
- 在Project上增加长期`sequence: Sequence | None`并让旧路径继续忽略它；
- 同时保留可写`ProgramSettings.edit_rate`和可写`Timeline.edit_rate`。

## 4. 目标领域模型

### 4.1 `ProgramCanvas` 候选

目标package-public候选值对象：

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

### 4.2 `ProgramSettings` 候选

首批最小目标package-public候选：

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
```

固定语义：

- `id`是稳定产品identity，在一个Project生命周期内不因rename、settings修改、graph编辑、Save/Save As或View重建而改变。
- `timeline_id`是排他所有权引用，不是current selector；Sequence不内嵌或复制Track/Clip。
- 第一代没有`current_sequence_id`、`main_sequence_id`、active flag或selector状态。
- name是用户可见标签，不承担identity；改名不得重建Sequence或graph。
- ProgramSettings属于Sequence aggregate，不属于Project全局或Timeline metadata。

### 4.4 目标 Project 聚合

目标Project语义必须提供：

```text
Project
├── Assets / Project-level persistent domains
├── exactly one Sequence
│   ├── stable Sequence identity
│   ├── ProgramSettings(edit_rate, ProgramCanvas)
│   └── exclusive timeline_id ───────┐
└── addressable Timeline graphs      │
    └── exact owned graph <──────────┘
```

目标验证必须同时证明：

1. Sequence数量恰为1；
2. Sequence ID合法且在Project内唯一；
3. `timeline_id`命中exact graph；
4. graph owner index中每个graph最多一个Sequence owner；
5. graph内Track/Clip/link与Asset/Stream引用继续满足现有Core合法性；
6. ProgramSettings edit rate与graph所有frame-aligned时间、视频conform及当前兼容投影一致；
7. Project不含第二份ProgramSettings或Canvas owner。

即使第一代只有一个Sequence，也必须实现graph owner排他校验，不能把“当前只有一个”当作未来放松alias的理由。

## 5. graph内容与ProgramSettings分界

| 语义 | 唯一owner | ProgramSettings是否可复制 |
| --- | --- | --- |
| source trim、Program placement、Track归属/顺序 | Timeline graph / graph-owned对象 | 否 |
| MediaClip、TextClip、未来Title/Caption对象 | Timeline graph / graph-owned对象 | 否 |
| `AVClipLink`、cut/transition | Timeline graph / graph-owned对象 | 否 |
| Clip/Track/transition/text对象effect、mask、keyframe | 对应graph-owned对象 | 否 |
| Sequence edit rate | ProgramSettings | Timeline仅可保留受约束兼容投影 |
| Program Canvas / pixel geometry | ProgramSettings | Export preset、Monitor或Qt不得复制为可写真相 |
| 未来Program audio/color root intent | 经后继Contract加入ProgramSettings | 本批不预建字段 |
| selection、playhead、scroll、zoom、track target/source patch | per-tab Runtime | 否；不进入Project |
| Export target、codec、container、range | Export request/job | 否；不能反向修改ProgramSettings |

## 6. 构造、替换与mutation target

### 6.1 构造

目标新Project构造必须一次接收并验证完整creation input：Project identity/name、explicit Sequence identity/name、explicit graph identity、ProgramSettings及初始graph。构造过程中可以生成opaque ID，但生成结果必须先固化为明确值，再进入候选验证；Core不得根据main、数组顺序、媒体或UI状态补齐缺项。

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
- 当前`Timeline.edit_rate`若仍存在，必须在同一未发布候选中更新为只读兼容投影并与ProgramSettings严格相等。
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

不得先改ProgramSettings、再改Timeline投影并在失败时补偿；不得依赖调用方捕获异常后手动修复。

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
| `edit_rate_mismatch` | ProgramSettings与兼容Timeline投影分叉 |
| `mutation_target_mismatch` | exact Project/Sequence/graph/参与对象不匹配 |

现有`invalid_time`、`frame_misaligned`、`conform_required`、`unsupported_conform`、`entity_not_found`、`duplicate_id`、`clip_overlap`等继续用于其既有领域失败。调用方判断稳定code和结构化identity/path/details，不解析英文message。

## 8. 候选 API 可见性

### 8.1 未来目标package-public候选

以下名称只有在后续实现、公共导出和测试获批后才可能进入`movix.core`：

```text
ProgramCanvas
ProgramSettings
Sequence
```

目标`Project`还需要单一Sequence观察、exact lookup与窄构造/替换能力，但本文不提前冻结最终方法名或签名。原因是Project JSON Migration尚未决定目标Project的装配与加载接口；现在冻结`Project.sequences`或builder签名会把格式工作倒灌到Model Contract。

### 8.2 owner-internal / test seam候选

以下名称表达首批纯Python foundation职责，不进入package根、API Map或当前公开数量：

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

## 9. Project JSON Migration前兼容策略比较

| 策略 | 当前API/测试复用 | 内存与性能 | 失败原子性 | 对JSON Migration影响 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 直接改写现有`Project`并要求全量迁移 | 可复用graph，但立即改变构造、snapshot、Save/Open与Compiler | 常驻成本低 | 若JSON、DocumentSession与调用方不能同批完成，会暴露半模型 | 强迫本批设计schema和所有迁移；违反授权 | 拒绝 |
| 显式目标模型/受控foundation seam | 完整复用Timeline graph语义、Core校验与编辑向量；新语义只在显式入口出现 | 首批测试会有一个与legacy输入隔离的额外聚合/candidate；可控 | 候选完整验证后一次替换；现有产品路径不接入，输入不被修改 | 为迁移Contract提供明确输入/输出，不预选字段或复制机制 | **选择** |
| 在现有Project上增加长期optional Sequence或双写 | 表面改动小 | 长期持有两套状态和一致性检查 | optional、默认和双写会持续产生非法组合 | 把过渡状态固化进schema，后续清理困难 | 拒绝 |

### 9.1 选择后的安全seam

JSON Migration开始前，首批代码若获授权只能建立显式foundation，并满足：

1. 当前v0.2 `Project`、Project JSON、Compiler、DocumentSession及产品入口完全不变。
2. foundation构造必须显式传入`sequence_id`、`timeline_id`与完整ProgramSettings；不得读取或自动采用`main_timeline_id`。
3. 只接受**恰有一个Timeline**且explicit target命中该Timeline的v0.2输入；零Timeline或多Timeline返回明确`legacy_v02_shape_unsupported`内部错误，不删除、不选main、不取第一项。
4. ProgramSettings edit rate必须与输入Timeline edit rate相等；Canvas必须由调用方明确提供。任何不一致都拒绝。
5. foundation必须从v0.2输入建立隔离目标candidate。candidate Project、Timeline graph及其可变容器不得与legacy Project共享可写引用；安全共享仅限契约上真正不可变且不能经任何一侧反向修改的值对象。
6. 构造返回后，legacy输入的任何合法mutation都不能改变candidate；candidate上的任何合法mutation也不能改变legacy输入。成功和失败都必须保持输入Project及其可变容器与调用前相同，不能以“转换已成功”为由取得或转移输入ownership。
7. 本契约只锁定隔离结果，不强制`deepcopy`、逐字段重建、结构共享等具体机制；尤其不得要求或依赖Project JSON序列化/反序列化来获得副本。JSON API不可用时，foundation仍必须能够从显式领域输入构造candidate。
8. foundation对象不能调用当前`Project.save_json()`发布目标Sequence/ProgramSettings，也不能注入当前DocumentSession、bootstrap、Compiler、Preview或Export。
9. 当前v0.2 Project继续按旧Contract工作；目标foundation只在定向纯Python测试和后继授权代码内出现。
10. JSON Migration Contract以后负责把受支持v0.2输入转为正式目标Project、定义多Timeline/歧义政策并建立Save/Reopen；不得把foundation约束误写成最终迁移算法。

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

## 11. 当前API、类与测试向量迁移表

### 11.1 Core能力族

| 当前API/类 | 目标结论 | 保留证据与迁移义务 |
| --- | --- | --- |
| `Project`、`Project.create()` | 保留并演进；当前行为不变直到正式迁移 | 保留ID、Asset、Timeline、validate与失败原子测试；目标Project装配须由后继JSON批次接入 |
| `Project.timelines`、`get_timeline()` | 保留为graph寻址primitive | 不能代表Sequence集合或current Program；目标产品路径必须先解析exact Sequence owner |
| `main_timeline_id`、`set_main_timeline()` | 降为v0.2兼容/迁移事实，目标上替代 | 不自动映射Sequence，不静默删除；最终持久迁移由JSON Contract决定 |
| `create_timeline()`、`remove_timeline()` | 降为graph容器primitive | 不得成为第一代产品Sequence创建/删除入口；排他owner建立后需由聚合门禁保护 |
| `Project.edit_timeline()`、`TimelineEditor` | 保留Core graph primitive，产品入口降级 | 保留完整candidate Timeline一次replacement、原子失败和现有编辑向量；统一事务内部使用，app不得旁路 |
| `Timeline` | 保留graph值；不改名为Sequence | `id/tracks/av_clip_links/duration/query`继续；`edit_rate`降为受约束兼容投影 |
| `Track`、`MediaClip`、`TextClip`、`AVClipLink` | 原样保留为唯一graph内容 | identity、排序、overlap、source bounds、linked A/V测试向量继续有效 |
| `Time`、`FrameRate`、`TimeRange`、`ConformPolicy` | 原样保留 | exact time、frame alignment与conform校验继续作为rate替换证据 |
| `CoreError`、`ErrorCode` | 保留并在获批实现时扩展 | 现有值不重解释；候选code不得提前加入当前enum/API Map |
| `Project.to_dict/from_dict/save_json/load_json`与Project JSON常量 | 本批完全不变 | 目标Sequence/ProgramSettings不伪装已持久；后继JSON Migration独立设计和验收 |
| `resolve_video_at()`及media time结果 | 保留为当前resolver primitive | 本批不改为Program evaluator，也不让它拥有Canvas/Sequence |

### 11.2 实现与测试向量

| 当前实现/测试族 | 目标处理 |
| --- | --- |
| `Project._replace_timeline()`与`TimelineEditor._commit_*` | 复用“完整候选后一次replacement”思想；不得直接暴露为Project transaction |
| `tests/core/test_project.py` | 保留Project identity、只读集合、duplicate/missing、validate与原子失败向量 |
| `tests/core/test_timeline.py` | 保留Track/Clip唯一性、排序、overlap、role、bounds、frame alignment与duration向量 |
| `tests/core/test_editor.py` | 保留move/trim/split/merge/delete/reorder及失败时Project不变向量 |
| linked A/V tests与语言无关vectors | 原样保留exact IDs、Time、pair原子、single-Clip保护与一次Timeline replacement证据 |
| Project JSON v0.1/v0.2 tests | 本批不改；证明当前格式不受本Contract影响，不作为目标Model persistence证据 |
| Compiler tests | 本批不改；Compiler继续生成当前v0.2 Project，不能声称已生成Sequence |

## 12. 未来纯Python契约测试矩阵

1. 新目标Project构造后恰有一个Sequence；零项、多项、optional `None`均拒绝且无半状态。
2. Sequence稳定ID在rename、settings替换、graph编辑和候选commit后保持；duplicate/invalid ID拒绝。
3. Sequence恰好引用一个存在graph；missing、cross-Project、错误graph identity拒绝。
4. 构造两个Sequence指向同一可变graph返回`graph_owner_conflict`；Project保持原候选前状态。
5. Track/Clip/link只存在于graph，Sequence与ProgramSettings没有复制内容字段。
6. ProgramSettings只含edit rate与ProgramCanvas；不存在metadata/open mapping或optional Canvas。
7. Canvas宽高/像素比例精确校验；横竖Canvas均可表达，能力上限不进入Core。
8. ProgramSettings是edit rate唯一产品owner；不存在第二个目标setter。
9. 当前Timeline兼容投影与ProgramSettings rate严格相等；不一致构造、加载候选或替换全部拒绝。
10. rate替换保持所有`Time`不变；新rate下合法graph原子成功，不对齐/conform失败时Project byte/领域等价不变。
11. settings替换保留exact Project/Sequence/graph identity；错误target无副作用。
12. foundation只接受explicit、恰一Timeline的v0.2输入；不读取main、不取第一项；多Timeline安全阻塞。
13. foundation Canvas缺失或rate不匹配安全阻塞；成功和失败均不修改输入Project及其Timeline/Track/Clip/link容器。
14. 构造成功后分别mutation legacy输入与foundation candidate，证明双向互不影响且不存在可写Project/Timeline容器别名。
15. 禁用或故障注入Project JSON序列化入口时foundation仍能构造隔离candidate；测试不把JSON round trip当复制oracle。
16. `movix.core`继续不依赖editing/app/ui/export/PySide6/PyAV；foundation不引入平台对象。

与History交叉的交错Undo/Redo、revision、Save/Reopen、AI/manual与Media baseline场景由配套History测试矩阵拥有，本文只提供合法Model fixture和candidate验证oracle。

## 13. 建议首批代码拆分与停止线

下表是已接受拆分；截至2026-07-28，M1、M2与M3私有实现均已通过战略审核，其中M3由REVIEW-M3-001接受：

| 代码批 | 范围 | 独立验收 | 明确停止线 |
| --- | --- | --- | --- |
| M1 值对象与合法性foundation | private ProgramCanvas/ProgramSettings/Sequence、exact graph owner验证 | 纯Core定向测试覆盖字段、identity、唯一Sequence和排他owner | 不导出、不改Project/JSON/Compiler |
| M2 显式v0.2 foundation seam | explicit single-Timeline输入、strict rate projection、隔离candidate构造 | 不读main、多Timeline/缺Canvas/不一致安全阻塞；输入/candidate双向mutation无影响；无可写别名且不依赖JSON复制 | 不接DocumentSession、Save/Open、Preview/Export，不接管或修改legacy输入 |
| M3 settings mutation adapter | 只在未发布candidate中原子替换Canvas/rate并调用完整Model/Core校验 | exact identity、合法rate成功、非法rate失败原子 | 只供统一History内部消费，不新增产品入口 |

M1–M3是本Contract接受的候选拆分，不代表同时获得实施授权。M1与History H1、M2、M3分别通过对应战略审核；REVIEW-M3-001只接受本轮未发布candidate中的私有settings mutation adapter，不自动授权任何后继实现。H2/H3/H4、正式Project公共演进、Project JSON Migration与round trip、多Timeline迁移、Compiler演进与输出、Program Semantic Evaluation、Runtime、Workspace、Qt、产品New/Open、产品接线及API公开仍未授权，必须留给后继独立审核。

2026-07-28验收证据：M1已在`movix.core`私有模块完成`ProgramCanvas`、`ProgramSettings`、`Sequence`及显式Sequence/graph集合合法性。有序输入门禁作为额外私有hardening保留，不是新增Accepted Contract要求。聚焦M1/H1测试共71 passed，`tests/core`与`tests/editing`组合367 passed，Project JSON + Compiler回归23 passed，全量2267 passed、0 skipped。当前公共API仍为`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且各自唯一；Project/Project JSON/Compiler和包级公共入口未修改。REVIEW-MH-003已接受该私有foundation；该结论不推进M2/M3或产品能力状态。

2026-07-28 M2实现及REVIEW-M2-001复现证据：`movix.core`私有legacy v0.2 materialization模块要求调用方显式提供Project、Sequence identity/name、Timeline identity与完整ProgramSettings；只接受exactly one Timeline，不读取或采用main，rate必须严格相等。隔离candidate逐领域构造Core Project并关联M1模型及exact identities，不调用Project JSON入口；测试以双向合法mutation和内部metadata/container引用审计证明Project、Asset/Stream、Timeline、Track、Clip、AVClipLink及metadata无可写别名。M1/M2聚焦47 passed，`tests/core` 312 passed，`tests/editing` 67 passed，Project JSON + Compiler回归23 passed，全量2279 passed、0 skipped；公共API仍为40/21/105且唯一，Core依赖扫描无反向依赖。REVIEW-M2-001已接受该私有实现；这不表示M2已成为公共API、持久化或产品能力。

2026-07-28 M3实现及REVIEW-M3-001独立复现证据：`movix.core`私有settings mutation adapter要求exact Project/Sequence/Timeline identity及调用方声明的before ProgramSettings；Canvas-only替换保持Sequence ID/name、graph identity与全部Timeline领域内容，rate替换在同一未发布candidate同步Timeline兼容投影并保持所有既有`Time`/`TimeRange`精确值。candidate在返回前执行SequenceProgramModel、Project、frame alignment、conform及既有Core校验；任一失败不修改输入candidate，成功结果与输入Project/Asset/Stream/Timeline/Track/Clip/link/metadata容器无可写别名。M1/M2/M3聚焦65 passed，`tests/core` 330 passed，`tests/editing` 67 passed，Project JSON + Compiler回归23 passed，全量2297 passed、0 skipped；公共API仍为40/21/105且唯一。REVIEW-M3-001已接受该M3私有实现；这不表示公共API、持久化、history或产品能力已经完成。

## 14. 风险、已接受范围与下一战略门

- rate替换对大型graph需要全量frame/conform验证；首批正确性优先，增量优化必须证明与全量结果一致。
- owner-internal foundation若被产品路径提前引用，会出现不可保存ProgramSettings；依赖扫描与composition禁入测试必须阻止。
- shallow copy、容器复用或把legacy Timeline直接挂入candidate会使一侧mutation污染另一侧；可写别名审计必须是M2硬验收，不能只比较构造时相等。
- 通过Project JSON round trip复制会把尚未持久的ProgramSettings/Canvas排除在外并倒置Model/格式依赖；复制机制必须保持为Core领域实现细节。
- 未来JSON Migration若选择不同的内存装配方式，可以替换foundation类，但不能放松exactly one Sequence、排他graph owner或单一edit rate owner。
- 多Sequence/nested需求未来可能触发新Contract/ADR；在此之前不能以扩展性为由增加optional集合、shared graph或万能metadata。
- 当前`Timeline.edit_rate`兼容投影仍是迁移风险；任何直接写入口或加载后不一致都必须失败，而不是以某一边为准自动修复。

2026-07-27战略总对话已经接受：目标值对象最小字段、strict且与legacy输入无可写别名的v0.2 foundation seam、rate替换的“保持exact Time并重新验证”语义、错误分类及M1–M3拆分/停止线。M1、M2与M3私有实现均已通过战略审核，其中M3由REVIEW-M3-001于2026-07-28接受。Architecture、ADR、Contract及既有审核结论都不会自动授权后续实现；下一战略门仍须由战略总对话另行选择。H2/H3/H4、Project JSON Migration、Compiler演进、Program Semantic Evaluation、Runtime、Workspace、Qt及产品接线仍未授权。
