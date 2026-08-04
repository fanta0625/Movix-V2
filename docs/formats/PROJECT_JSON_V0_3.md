# Project JSON v0.3 与 Legacy Migration Contract

## 1. 状态、owner 与授权边界

- 契约版本：`movix.project_json.v0.3`。
- schema：`movix.project.v0.3`。
- 状态：**Accepted；`REVIEW-PJM-D1-001`至`REVIEW-PJM-D1-004`结论均为Changes Required，完成Product真实来源同步后由`REVIEW-PJM-D1-005`接受。**
- 实施状态：**当前累计NPE-CUT工作树已经把本Contract切入公共Core、storage、ProjectSession与产品调用链；changeset仍处于集成未完成、不可提交状态。** `PROJECT_JSON_SCHEMA`和当前writer均为`movix.project.v0.3`；公共`Project.to_dict/from_dict/save_json/load_json`读写单数Sequence、完整ProgramSettings和无rate Timeline。v0.1/v0.2仅是`PROJECT_JSON_LEGACY_SCHEMAS`中的显式迁移输入，直接交给目标reader会要求调用`migrate_legacy_project()`；当前没有v0.2产品writer、schema selector、fallback、compatibility adapter或双snapshot owner。PJM-I1/NPS-I1的private状态和审核号仍在§17按当时现场保留为历史证据。
- 格式与迁移owner：`movix.core`拥有目标Project装配、Project JSON语义、合法性和legacy到目标Project的纯领域迁移；`movix.app`后继ProjectSession/storage只协调path、source kind、原子publication、baseline和Save/Save As，不重定义字段或迁移结果。
- 上位决定：[Sequence / Program Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)、[Sequence / Program Model](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)、[Workspace Composition Architecture](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)与[ADR-0003](../adr/0003-workspace-per-tab-session-and-composition-ownership.md)。
- 历史格式：[Project JSON v0.2](PROJECT_JSON_V0_2.md)与[Project JSON v0.1](PROJECT_JSON_V0_1.md)继续拥有各自既有字段和历史reader语义；本文不追溯改写它们。
- 后继战略裁决：`DEC-PJM-TARGET-001`固定“目标v0.3与新产品需求优先”。冲突的旧Contract、private foundation、旧公共API形状和旧测试断言允许修改或放弃，不建设兼容层；任何实施批仍必须保持仓库可运行，不能提交新旧模型各完成一半的产品状态。

本文冻结第一代目标Core Project、v0.3规范表示、v0.1/v0.2输入分类、显式单向迁移、完整Project snapshot/baseline和typed错误边界。上述模型、schema、writer、migration和snapshot已经公开并由产品调用链使用；API Map、PROJECT_CONTEXT、DOCUMENTATION_INDEX及相关详细Contract已经按当前代码事实同步。代码`__all__`仍是公共面的oracle，最终阶段裁决仍由人工证据确认和战略审核完成。

## 2. 产品锚点、目标与非目标

`PJM-D1`是工程批次，不是PRD编号。直接产品需求为：

- [Desktop Editor Requirements](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`SEQ-003`、`SET-003`、`CAN-001`、`DOC-002`、`DOC-003`、`DOC-008`、`OPEN-039`、`OPEN-054`；
- [Workspace / Project Requirements](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：`WP-SC-006`、`WP-SC-007`、`WP-SC-018`及§6六类持久化分类；
- [Timeline / Editing Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：`TE-REQ-001`–`TE-REQ-004`、`TE-REQ-070`–`TE-REQ-075`、`TE-SC-016`、`TE-SC-030`。

### 2.1 目标

1. 目标Project恰有一个持久Sequence、完整ProgramSettings和该Sequence排他拥有的exactly one Timeline graph。
2. v0.3无损保存Project identity、metadata、全部Asset/Stream、唯一Sequence identity、ProgramSettings、Timeline/Track/Clip graph、binding、display transform、A/V link和精确时间。
3. ProgramSettings是edit rate和Canvas的持久唯一产品owner；目标JSON不保存可独立分叉的第二份设置。
4. v0.1/v0.2只通过显式、单向、可验证迁移进入v0.3；不从legacy locator、数组位置或运行时状态补齐目标语义。
5. 迁移失败、Save失败或歧义输入不得修改源文件，也不得暴露半Project。
6. 完整saved baseline覆盖Project、Sequence、ProgramSettings和graph的全部持久语义。

白话含义是：`.movix`文件以后能真正带回唯一节目、剪辑结构和节目设置；旧文件缺少的信息必须由调用方明确提供，无法无损说明的内容就安全停住。

### 2.2 非目标

- 多Sequence、Sequence selector、nested、compound、multicam或共享可变graph。
- Program Semantic Evaluation、Preview/Export preflight、renderer、media I/O或Qt产品接线。
- ProjectSession/Workspace公开lifecycle API、真实New/Open/Save/Save As或path registry实现。
- NPE公开、DocumentSession/Router/coordinator迁移、legacy Timeline editing删除或NPE-CUT。
- Compiler演进、Simple Plan vNext、Recovery格式、Interchange或Release/Packaging。
- 修改v0.1/v0.2既有字段、默认值、reader行为或历史合法性。

## 3. 目标Core Project装配与不变量

目标第一代Project逻辑结构固定为：

```text
Project
├── identity / name / metadata
├── Assets / Streams
├── exactly one Sequence
│   ├── stable Sequence identity / name
│   ├── ProgramSettings
│   │   ├── edit_rate
│   │   └── ProgramCanvas
│   └── timeline_id ──────────────┐
└── exactly one Timeline graph   │
    └── exact same identity <────┘
        └── Tracks / Clips / links / graph-owned content
```

固定不变量：

1. 目标Project的Sequence和Timeline graph数量都必须恰为1；零项、多项、`None`或额外未归属graph均非法。
2. `Sequence.timeline_id`必须与同一Project内唯一Timeline的exact identity相等。它不是current/main selector，也不能跨Project引用。
3. 同一可变graph最多一个Sequence owner；第一代不允许额外unowned graph、共享graph或graph rebind。
4. Sequence identity在rename、graph编辑、settings修改、Save/Save As和重开后保持。
5. ProgramSettings固定包含`edit_rate`与完整`ProgramCanvas`；两者都没有隐式默认。
6. `ProgramSettings.edit_rate`是持久及运行时编辑校验的唯一owner。目标`Timeline`不拥有、不构造、不观察、不缓存也不序列化派生或独立`edit_rate`；所有frame alignment与conform输入只能经所属Project的唯一Sequence取得。
7. Track、Clip、link、trim、placement和graph-owned内容只存在于唯一Timeline graph；Sequence和ProgramSettings不复制这些对象。
8. 完整Project候选在发布前一次执行v0.3结构、Sequence/graph owner及全部既有Core合法性校验；失败不返回部分对象。

目标Core可以在实现内部继续用受约束集合保存唯一graph，但公共领域语义与v0.3格式均为单数装配。多Sequence产品阶段若需要多个graph，必须另行版本化设计，不能放松本契约的第一代cardinality。

## 4. v0.3 顶层与规范表示

### 4.1 顶层结构

规范最小输出：

```json
{
  "schema": "movix.project.v0.3",
  "id": "project-demo",
  "name": "Demo",
  "metadata": {},
  "assets": [],
  "sequence": {
    "id": "sequence-main",
    "name": "Main",
    "timeline_id": "timeline-main",
    "program_settings": {
      "edit_rate": { "numerator": 30, "denominator": 1 },
      "canvas": {
        "width_pixels": 1920,
        "height_pixels": 1080,
        "pixel_aspect_ratio": { "numerator": 1, "denominator": 1 }
      }
    }
  },
  "timeline": {
    "id": "timeline-main",
    "name": "Main",
    "metadata": {},
    "tracks": [],
    "av_clip_links": []
  }
}
```

v0.3顶层没有`main_timeline_id`、`current_sequence_id`、`sequences`数组或`timelines`数组。`sequence`与`timeline`都是必填object，且`sequence.timeline_id == timeline.id`。

Asset、Stream、binding、display transform、Track、MediaClip、TextClip、`AVClipLink`、Time和TimeRange字段继承v0.2的值语义。继承不表示v0.3文档可以混入v0.2顶层或Timeline字段；每个schema仍按自己的closed shape校验。

### 4.2 Sequence与ProgramSettings

`sequence`字段固定顺序和语义：

```text
id
name
timeline_id
program_settings
```

`program_settings`首批只允许：

```text
edit_rate
canvas
```

`canvas`只允许：

```text
width_pixels
height_pixels
pixel_aspect_ratio
```

- width/height必须是非`bool`正整数。
- pixel aspect ratio使用正的规范有理数`{numerator, denominator}`，分母为正、分子为正并约分；不接受float。
- orientation由宽高派生，不持久化。
- 不允许settings、canvas或sequence开放metadata/任意mapping；未来新增Program全局根必须经Contract和schema版本审核。

### 4.3 Timeline graph

v0.3 `timeline`继承v0.2 Timeline的`id`、`name`、`metadata`、`tracks`和`av_clip_links`语义，但**不包含`edit_rate`**。loader分别构造无rate字段的目标Timeline和完整ProgramSettings；Timeline编辑校验在操作时从所属Project的`sequence.program_settings.edit_rate`取得唯一输入，不向Timeline复制投影。

在v0.3中出现`timeline.edit_rate`、`main_timeline_id`或其他v0.2 selector/lookalike字段属于typed格式错误，reader不得选择其中一份或静默忽略。

### 4.4 Closed shape与未知内容

- schema拥有的object只接受本契约及继承的v0.2领域字段；未知字段返回稳定格式错误和JSON path。
- 扩展数据只能位于既有明确`metadata`字段，并继续满足有限JSON值契约。
- reader不得把未知顶层、Sequence、settings、Canvas或Timeline字段塞入metadata后继续。
- 未知schema安全拒绝；不得按“最接近的版本”解析。

## 5. 当前 Core API

本节冻结并描述当前公共形状；累计NPE-CUT已经按相同语义完成atomic cutover，没有optional兼容入口或旧Project公共形状。

### 5.1 Owner module与当前公开名称

| 能力 | owner module | 当前公共入口 |
| --- | --- | --- |
| 目标`Project`聚合 | `movix.core._target_project.Project` | `movix.core.Project` |
| 无独立rate的目标Timeline与唯一编辑器 | `movix.core._target_timeline`中的`Timeline`、`TimelineEditor` | `movix.core.Timeline`、`movix.core.TimelineEditor` |
| `ProgramCanvas`、`ProgramSettings`、`Sequence` | `movix.core._sequence_program` | `movix.core`同名导出 |
| v0.3 reader/writer、格式错误与schema常量 | `movix.core._project_json_v03` | `movix.core`对应名称及`Project`方法 |
| legacy migration intent/result/error | `movix.core._project_migration` | `movix.core`同名导出及`migrate_legacy_project` |
| 唯一规范semantic snapshot | `movix.core._project_semantic_snapshot` | `movix.core.ProjectSemanticSnapshot`与`create_project_semantic_snapshot` |

以上名称已经进入`movix.core.__init__`/`__all__`，Compiler、app、Qt、example与产品composition使用同一公共目标类型。准确公共数量只按实际`__all__`登记，且Package API Map已经完成当前校准；本Contract不替代API Map的导航职责。

### 5.2 持久字段与公共观察属性

当前`Project`只拥有以下持久字段和只读观察：

```python
class Project:
    @property
    def id(self) -> EntityId: ...
    @property
    def name(self) -> str: ...
    @property
    def metadata(self) -> Metadata: ...
    @property
    def assets(self) -> tuple[Asset, ...]: ...
    @property
    def sequence(self) -> Sequence: ...
    @property
    def timeline(self) -> Timeline: ...
```

`metadata`及集合观察继续返回无可写owner alias的值/快照。最终目标没有`sequences`、`timelines`、`main_timeline_id`、current selector、optional Sequence或额外graph容器。Project不得为查找、迁移、编辑或序列化保留第二个Timeline容器。

当前`Timeline`准确value shape和constructor固定为：

```python
@dataclass(frozen=True, slots=True, init=False)
class Timeline:
    id: EntityId
    name: str
    tracks: tuple[Track, ...]
    av_clip_links: tuple[AVClipLink, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        tracks: Sequence[Track] = (),
        metadata: Metadata | None = None,
        *,
        av_clip_links: Sequence[AVClipLink] = (),
    ) -> None: ...

    @property
    def metadata(self) -> Metadata: ...
```

该类型没有`edit_rate`字段、property、constructor参数、replace参数或JSON字段。Timeline自身继续拥有Track/Clip/link合法性；需要rate的frame alignment、视频conform和文本边界校验由§5.4唯一TimelineEditor结合所属Project执行。

### 5.3 原子 create 与exact取得

当前创建签名固定为：

```python
@classmethod
def create(
    cls,
    *,
    name: str,
    sequence_name: str,
    timeline_name: str,
    program_settings: ProgramSettings,
    project_id: EntityId | None = None,
    sequence_id: EntityId | None = None,
    timeline_id: EntityId | None = None,
    metadata: Metadata | None = None,
) -> Project: ...
```

- 三个可选ID为`None`时各生成一次opaque ID并在candidate验证前固化；它们互不派生。
- name和完整ProgramSettings均显式；Core不从媒体、main、数组、窗口或preset补值。
- create一次建立空Assets集合、唯一Sequence及其唯一空Timeline graph；只有完整合法Project可以返回。
- `Project(...)`直接constructor不是公共构造Contract；当前调用方使用create、v0.3 reader或显式legacy migration。

当前Project领域方法面固定为：

```python
def add_asset(
    self,
    *,
    name: str,
    uri: str,
    streams: Sequence[AssetStream],
    asset_id: EntityId | None = None,
    metadata: Metadata | None = None,
) -> Asset: ...
def remove_asset(self, asset_id: EntityId) -> Asset: ...
def get_asset(self, asset_id: EntityId) -> Asset: ...
def get_sequence(self, sequence_id: EntityId) -> Sequence: ...
def get_timeline(self, timeline_id: EntityId) -> Timeline: ...
def edit_timeline(self, timeline_id: EntityId) -> TimelineEditor: ...
def validate(self) -> None: ...
```

`get_sequence()`和`get_timeline()`只在ID分别等于唯一Sequence/graph identity时成功，否则返回既有typed Core not-found错误。`edit_timeline()`同样先要求ID命中唯一graph，再返回§5.4的唯一编辑器。当前Project只保留上列Asset、exact lookup、edit和validate方法，以及§5.5的四个JSON方法；没有无参数current/main取得、index取得、fallback或rebind。`create_timeline()`、`remove_timeline()`、`set_main_timeline()`、plural `timelines`和`main_timeline_id`已经删除。

### 5.4 TimelineEditor唯一rate消费与取得

当前公共构造边界固定为：

```python
class TimelineEditor:
    def __init__(self, project: Project, timeline_id: EntityId) -> None: ...

    @property
    def timeline(self) -> Timeline: ...
```

- constructor要求已完整通过目标Model验证的Project，并要求`timeline_id == project.sequence.timeline_id == project.timeline.id`；不接受Timeline实例、`FrameRate`、settings副本或optional selector。
- 产品及领域调用方的规范取得方式只有`project.edit_timeline(exact_timeline_id)`；没有第二factory、无参数current editor或直接从Timeline创建编辑器。
- editor只保存所属Project引用和exact timeline identity，不缓存Timeline或rate。每次需要frame alignment、视频stream conform、TextClip边界或其他edit-rate校验时，都从exact当前`project.sequence.program_settings.edit_rate`取得输入。
- mutation构造replacement Timeline时使用§5.2无rate constructor；不把rate写回Timeline，不接受调用方提供的派生rate，也不通过`Timeline.edit_rate`观察。
- 当前`Project.edit_timeline()`返回公共`movix.core.TimelineEditor`，其`timeline`返回公共`movix.core.Timeline`；PJM-I1时期的`_Target*`名称只属于历史private实现证据。

当前公开`Timeline`与`TimelineEditor`已经按目标形状替换并由所有调用方共享同一identity；独立/派生rate字段、旧兼容constructor和旧编辑器已删除，没有双Timeline或双TimelineEditor产品路线。

### 5.5 JSON方法准确签名

```python
def to_dict(self) -> dict[str, JSONValue]: ...

@classmethod
def from_dict(
    cls,
    data: object,
    *,
    legacy_migration: ProjectMigrationIntent | None = None,
) -> Project: ...

def save_json(self, path: str | PathLike[str]) -> None: ...

@classmethod
def load_json(
    cls,
    path: str | PathLike[str],
    *,
    legacy_migration: ProjectMigrationIntent | None = None,
) -> Project: ...
```

- v0.3输入要求`legacy_migration is None`；非None抛出`ProjectMigrationError(ProjectMigrationErrorCode.PARAMETER_INVALID)`，不能用migration intent修复目标格式。
- v0.1/v0.2输入要求显式intent；缺失抛出`ProjectMigrationError(ProjectMigrationErrorCode.PARAMETERS_REQUIRED)`。
- `from_dict()`/`load_json()`在legacy成功时返回`ProjectMigrationResult.project`；需要source schema/kind证据的app/storage后继必须显式调用§5.7的migration函数，不从Project猜测。
- `to_dict()`与`save_json()`无schema或legacy选项，只输出v0.3；不存在downgrade、双writer或按Project来源选择writer。
- `load_json()`只负责读取bytes、parse和领域装配，不拥有path/source kind、Save As或publication。

### 5.6 当前schema常量

atomic cutover后的准确值固定为：

```python
PROJECT_JSON_SCHEMA = "movix.project.v0.3"
PROJECT_JSON_LEGACY_SCHEMAS = (
    "movix.project.v0.2",
    "movix.project.v0.1",
)
PROJECT_JSON_SUPPORTED_SCHEMAS = (
    "movix.project.v0.3",
    "movix.project.v0.2",
    "movix.project.v0.1",
)
```

公共常量和导入identity已经在atomic cutover一次替换为上述值；`V02_SCHEMA`不构成产品选择器，v0.1/v0.2只出现在legacy schema集合与迁移边界。

### 5.7 Legacy migration准确类型与调用

当前public形状固定如下；PJM-I1曾以同形private实现验证：

```python
class ProjectMigrationMode(str, Enum):
    USE_EXISTING_GRAPH = "use_existing_graph"
    CREATE_EMPTY_GRAPH = "create_empty_graph"

@dataclass(frozen=True, slots=True)
class ProjectMigrationIntent:
    mode: ProjectMigrationMode
    sequence_id: EntityId
    sequence_name: str
    timeline_id: EntityId
    timeline_name: str | None
    program_settings: ProgramSettings

class ProjectMigrationKind(str, Enum):
    LOSSLESS_EXISTING_GRAPH = "lossless_existing_graph"
    EXPLICIT_EMPTY_GRAPH = "explicit_empty_graph"

@dataclass(frozen=True, slots=True)
class ProjectMigrationResult:
    project: Project
    source_schema: str
    target_schema: str
    kind: ProjectMigrationKind
    source_timeline_id: EntityId | None

def migrate_legacy_project(
    data: object,
    *,
    intent: ProjectMigrationIntent,
) -> ProjectMigrationResult: ...
```

intent规则：`USE_EXISTING_GRAPH`要求`timeline_name is None`并保留源graph name；`CREATE_EMPTY_GRAPH`要求显式字符串`timeline_name`。所有ID、name、mode和完整ProgramSettings在读取legacy实体前完成shape校验。DTO Python类型错误用`TypeError`，值不合法用`ValueError`；通过DTO后发生的schema、shape、rate、identity、无损性或candidate验证失败只抛§13定义的typed格式/迁移异常，不返回`None`、bool或partial result。

`ProjectMigrationResult`只含领域迁移证据，不含path、source kind、bytes、baseline、dirty、publication receipt或UI提示。失败不返回result，输入mapping/legacy Project/source bytes保持不变。

### 5.8 格式与迁移异常准确形状

owner分别为`movix.core._project_json_v03`与`movix.core._project_migration`：

```python
class ProjectFormatErrorCode(str, Enum): ...
class ProjectMigrationErrorCode(str, Enum): ...

class ProjectFormatError(Exception):
    code: ProjectFormatErrorCode
    message: str
    path: str | None
    entity_id: EntityId | None
    details: Mapping[str, JSONValue]
    cause_code: str | None
    cause_path: str | None

class ProjectMigrationError(Exception):
    code: ProjectMigrationErrorCode
    message: str
    path: str | None
    entity_id: EntityId | None
    details: Mapping[str, JSONValue]
    cause_code: str | None
    cause_path: str | None
```

两类异常的`details`在构造时验证为有限JSON并防御复制，对外观察不可改变错误对象。v0.3 parse/shape/reference/完整Model失败抛`ProjectFormatError`；legacy历史schema自身非法先抛带历史Core cause的`ProjectFormatError`，显式迁移阶段失败抛`ProjectMigrationError`。调用方只判断enum、path/identity/details/cause，不解析message。它们不是兼容包装旧`CoreError`的fallback；atomic cutover时相关旧reader错误断言按新公共Contract重写。

## 6. 规范 writer 与确定性顺序

目标writer固定为：

```text
Core target Project -> movix.project.v0.3 only
```

不存在v0.2/v0.1 downgrade writer，也不存在根据source schema选择旧writer。规范输出使用UTF-8、`ensure_ascii=False`、`allow_nan=False`、2空格缩进和结尾换行。

确定性顺序：

1. 顶层字段按`schema, id, name, metadata, assets, sequence, timeline`。
2. Sequence、ProgramSettings和Canvas按§4所列顺序。
3. Asset及AssetStream保持Core Project的规范持久顺序；Track保持Timeline规范顺序。
4. Track item沿用v0.2的`(timeline_range.start, item.id)`顺序；`av_clip_links`按link ID。
5. 继承对象字段沿用v0.2示例顺序；Time和有理数固定`numerator/value`在前、`denominator/timescale`在后。
6. metadata及其嵌套mapping按Unicode code point升序递归输出；list/tuple成员顺序不改变。

调用方不能把object字段顺序或数组位置当实体引用。顺序只服务规范bytes、diff、snapshot和测试；identity/reference仍以稳定ID为准。

writer在生成bytes前必须验证完整目标Project；不得把不完整Project、legacy Project或private foundation candidate序列化成v0.3。

## 7. Reader方向与输入分类

目标reader的内容方向固定为：

```text
v0.3 -> validate -> target Project
v0.2 -> validate as historical v0.2 -> explicit migration -> target Project
v0.1 -> validate/migrate by historical v0.1->v0.2 rules -> explicit migration -> target Project
other -> typed unsupported schema
```

schema分类只读JSON内容，不凭扩展名。v0.1先应用[Project JSON v0.2 §11](PROJECT_JSON_V0_2.md#11-v01-单向迁移)已经固定的presentation offset、binding、display transform、frame-rate mode、link及音频时间映射，再进入与v0.2相同的目标迁移分类；该历史映射不是ProgramSettings或Sequence推断。

v0.3输入必须自足。对v0.3缺字段、冲突引用或非法settings不得接受legacy迁移参数“修复”；它是损坏/非法目标文件，必须typed拒绝。

## 8. 显式 legacy 迁移输入

legacy v0.1/v0.2都不含Sequence identity和完整ProgramSettings，因此没有“零参数自动迁移”。迁移调用方必须提供§5.7已经冻结准确名称与字段的closed、typed、不可变`ProjectMigrationIntent`。

共同必填值：

```text
sequence_id
sequence_name
complete ProgramSettings(edit_rate, ProgramCanvas)
timeline_mode = use_existing_graph | create_empty_graph
exact timeline identity
```

规则：

- ID与name由调用方明确提供；不得从Project ID、Timeline ID/name、`main_timeline_id`、数组位置或UI label生成。
- `use_existing_graph`要求输入恰有一个Timeline，并要求显式`timeline_id`与该exact identity相等；Timeline identity/name及全部graph内容原样保留。
- `create_empty_graph`只允许零Timeline输入，要求显式提供新`timeline_id`和`timeline_name`；生成的graph为空且使用显式ProgramSettings rate装配。
- 完整Canvas必须显式提供；不得从媒体、Export preset、窗口、session-only Canvas、orientation或默认分辨率生成。
- `use_existing_graph`时ProgramSettings edit rate必须与legacy Timeline edit rate严格相等；不相等拒绝，不以任一边覆盖另一边。
- migration intent不包含“选择main”“选择第一项”“丢弃其他Timeline”“每Timeline建Sequence”或任意callback。

产品New不是legacy迁移：它按`DOC-001`/`TE-REQ-002`显式创建30/1的新目标Project和用户选择的Canvas，不能借`create_empty_graph`绕过New的path-first和原子publication流程。

## 9. 零、单、多 Timeline 与设置处理矩阵

| 输入 | 显式参数 | 结果 | 分类 |
| --- | --- | --- | --- |
| v0.3，恰一Sequence/graph，settings完整且引用一致 | 不需要也不接受migration参数 | 直接加载目标Project | target valid |
| v0.3缺Sequence/settings/Canvas，或`timeline_id`冲突 | 参数不能修复 | typed格式拒绝 | target invalid |
| v0.1/v0.2，零Timeline | 无参数或`use_existing_graph` | typed要求参数/target不匹配 | migration required/rejected |
| v0.1/v0.2，零Timeline | 完整参数 + `create_empty_graph` | 保留Project/Assets并显式新增空Sequence/graph | explicit augmenting migration |
| v0.1/v0.2，恰一Timeline | 无完整参数 | 不加载成目标Project | migration parameters required |
| v0.1/v0.2，恰一Timeline | `use_existing_graph`、exact ID、完整settings且rate一致 | 保留全部legacy持久语义并装配唯一Sequence | lossless migration |
| v0.1/v0.2，恰一Timeline | Canvas缺失、ID不匹配或rate冲突 | 不修复、不发布candidate | typed migration rejection |
| v0.1/v0.2，多Timeline | 任意参数，包括main/某ID selector | 一律阻塞；保留所有源内容 | unrepresentable in v0.3 |

零Timeline显式迁移不是“无损等价迁移”，而是用户/调用方明确授权的增补迁移；receipt和诊断必须如实区分。多Timeline不能通过选择其中一项进入v0.3，因为这会丢弃其余合法graph；也不能自动变成多个Sequence，因为第一代目标模型不允许。

## 10. 无损迁移与验证义务

单Timeline成功迁移必须逐项证明：

- Project ID/name/metadata不变；
- Asset、Stream、URI、duration、presentation offset、frame-rate mode/rate、binding、display transform、sample rate和metadata不变；
- Timeline ID/name/metadata、Track顺序/identity、Clip identity/source/timeline range/conform/metadata及A/V link不变；
- 全部`Time`、`FrameRate`和`TimeRange`保持精确值，不经过float或帧号重解释；
- legacy Timeline edit rate与显式ProgramSettings rate相等，v0.3只写ProgramSettings owner；
- 新增内容仅为调用方明确提供的Sequence identity/name、ProgramSettings及排他owner关联；
- 迁移结果通过完整Model/Core验证，并能v0.3 write/read后规范等价；
- legacy输入对象和源bytes在成功与失败后都保持不变，target candidate与输入无可写别名。

任一项目无法证明时返回迁移拒绝，不得输出“尽力而为”的部分v0.3文档。

## 11. Legacy源文件保护与Save As

1. Open、schema分类、迁移准备、内存迁移和验证都不得写源文件。
2. v0.1/v0.2按内容始终是legacy产品来源，即使路径扩展名已经是`.movix`；v0.3位于非规范`.movix`路径时仍按既有产品lifecycle视为需Save As的来源。
3. 成功legacy迁移后，内存目标Project可以以其完整v0.3 semantic snapshot作为clean baseline，但source kind仍为legacy，不能把“内存已是v0.3”误作原地覆盖授权。
4. clean legacy普通Save可以诚实返回“无更改”且不执行I/O；任何需要publication的Save必须返回typed `save_as_required`并引导显式Save As。
5. Save As必须选择规范`.movix`目标、独立确认覆盖，并只写v0.3；成功后新路径成为canonical目标，旧源文件保持byte-for-byte不变。
6. Save As取消、失败、receipt不匹配或stale时，原path/source kind/baseline/dirty/history、legacy源文件和既有target按各owner的原子publication契约保持。
7. 本文只冻结lifecycle必须满足的行为；当前`ProjectSession`、storage port与Workspace registry的准确状态由其owner Contract和代码拥有，旧`DocumentSession`已在NPE-CUT删除。

## 12. 完整 Project snapshot / baseline

### 12.1 覆盖范围

目标完整semantic snapshot必须覆盖v0.3规范Project的全部持久字段：

```text
Project identity/name/metadata
Assets/Streams及全部持久子字段
exactly one Sequence identity/name/timeline association
complete ProgramSettings(edit_rate + ProgramCanvas)
exactly one Timeline/Track/Clip/link graph及全部持久子字段
```

不得进入snapshot：

```text
editing history、entries、cursor、redo branch
dirty boolean、saved cursor、Project/session/tab/workspace revision
path、source kind、canonical registry、reservation、Recent
selection、playhead、focus、scroll、zoom、panel或QWidget状态
Preview/Export/AI/media/background task、progress、error、receipt、cache
recovery index或应用设置
```

history不是持久内容；Undo/Redo改变Project后重算完整snapshot。Save不进入history，成功Save只把本次实际published snapshot设为baseline。

### 12.2 规范化与等价

目标snapshot算法固定为：

1. 对完整目标Project执行Model/Core验证；
2. 生成v0.3规范语义document；
3. 使用UTF-8、`ensure_ascii=False`、`allow_nan=False`、object key递归排序和紧凑separator生成normalized bytes；
4. 计算SHA-256作快速签名；
5. 等价判断先比签名，再比完整normalized bytes，签名相等不能替代bytes比较。

数组顺序按§6的领域规范顺序参与语义。pretty writer bytes与normalized snapshot bytes用途不同，但两者必须从同一完整v0.3语义document生成。

### 12.3 唯一算法、准确类型与交接

当前`movix.core._project_semantic_snapshot`提供唯一规范算法，准确公共形状为：

```python
@dataclass(frozen=True, slots=True)
class ProjectSemanticSnapshot:
    schema: str
    normalized_bytes: bytes
    sha256: str

def create_project_semantic_snapshot(
    project: Project,
) -> ProjectSemanticSnapshot: ...
```

- `schema`固定为`movix.project.v0.3`，`sha256`是`normalized_bytes`的64字符小写十六进制SHA-256；构造结果不可变且不保留Project或可写document引用。
- 等价判断由调用方比较`schema`、`sha256`和完整`normalized_bytes`，不得只比较hash，也不另外维护结构化baseline算法。
- Core只拥有纯Project的规范document、snapshot与v0.3 round trip；path、source kind、Save As、publication receipt、真实Open/Save I/O或失败原子性由app/Workspace/storage协调。
- editing与ProjectSession直接使用Core `ProjectSemanticSnapshot`，没有editing自有序列化/比较算法。
- app旧`ProjectSnapshot/create_project_snapshot`已经删除；session baseline直接消费Core `ProjectSemanticSnapshot`。
- 当前产品只有这一套规范semantic document/snapshot算法；editing或app可以持有snapshot值，但不能再次定义字段覆盖、规范化或等价规则。

## 13. Typed格式与迁移错误

错误必须使用§5.8冻结的`ProjectFormatError`或`ProjectMigrationError`准确形状，提供稳定enum code、JSON path或相关entity identity、有限JSON details及可选底层Core cause；调用方不得解析英文message。它们不是`CoreError`别名、result union或可由PJM-I1自行替换的DTO。

### 13.1 格式错误code

| code | 含义 |
| --- | --- |
| `project_format_invalid_json` | bytes不是合法JSON |
| `project_format_unsupported_schema` | schema不受支持 |
| `project_format_missing_field` | 当前schema必填字段缺失 |
| `project_format_unknown_field` | closed object出现未知字段或混合版本lookalike |
| `project_format_invalid_field` | 字段类型、值或精确数值非法 |
| `project_format_reference_error` | Sequence/Timeline或其他实体引用缺失/冲突 |
| `project_format_model_invalid` | 文档可解析但完整Core/Model不合法 |

以上字符串分别是`ProjectFormatErrorCode.INVALID_JSON`、`UNSUPPORTED_SCHEMA`、`MISSING_FIELD`、`UNKNOWN_FIELD`、`INVALID_FIELD`、`REFERENCE_ERROR`、`MODEL_INVALID`的准确值。

### 13.2 迁移错误code

| code | 含义 |
| --- | --- |
| `project_migration_parameters_required` | legacy缺少目标装配所需显式参数 |
| `project_migration_parameter_invalid` | 参数shape、ID、name、mode或settings非法 |
| `project_migration_timeline_target_mismatch` | mode/explicit timeline identity与legacy shape不匹配 |
| `project_migration_edit_rate_mismatch` | **仅legacy输入边界：** 显式ProgramSettings rate与唯一v0.1/v0.2源Timeline rate冲突；目标Timeline没有rate投影 |
| `project_migration_timeline_count_unsupported` | 多Timeline无法进入第一代目标模型 |
| `project_migration_content_unrepresentable` | 某项合法legacy持久语义无法由v0.3无损表达 |
| `project_migration_verification_failed` | candidate完整校验或规范round trip不等价 |

以上字符串分别是`ProjectMigrationErrorCode.PARAMETERS_REQUIRED`、`PARAMETER_INVALID`、`TIMELINE_TARGET_MISMATCH`、`EDIT_RATE_MISMATCH`、`TIMELINE_COUNT_UNSUPPORTED`、`CONTENT_UNREPRESENTABLE`、`VERIFICATION_FAILED`的准确值。`EDIT_RATE_MISMATCH`只比较legacy source与显式intent，迁移成功后不进入目标Project，也不对应目标Core `ErrorCode`。

legacy文档本身若不满足其历史schema，先返回带原始path/cause的格式/Core错误，不进入迁移分类。任一错误都不修改输入Project、source bytes、已发布Project、baseline或history。

## 14. PRD追踪

| Product需求/场景 | 本Contract条款 | 可验收含义 |
| --- | --- | --- |
| `SEQ-003`、`OPEN-039`、`TE-REQ-001`–`004` | §3、§4、§5.2–§5.4、§7–§10 | 唯一Sequence/graph和节目设置显式持久；无额外容器、main/数组/UI推断 |
| `CAN-001`、`WP-SC-018`、`TE-SC-030` | §3、§4.2、§4.3、§5.2、§5.4、§9、§10、§12 | Canvas/rate与graph一起保存重开；Timeline无rate，Editor只消费ProgramSettings真相 |
| `SET-003`、Workspace §6六类状态 | §3、§4.2、§5.2、§5.4、§12 | ProgramSettings唯一拥有rate/Canvas并进入完整snapshot；UI/history/task/path不进入 |
| `DOC-002`、`DOC-008`、`WP-SC-006` | §7–§11 | 内容schema分类、legacy显式迁移、源文件保护和Save As |
| `DOC-003`、`WP-SC-007` | §11、§12 | 后继成功publication后才换baseline；失败保留内存状态和旧文件 |
| `OPEN-054`、`TE-REQ-070`–`075`、`TE-SC-016` | §12 | history不持久，dirty只比较完整Project与最近成功baseline |

Program Monitor与Export真正共同解释节目属于后继Program Semantic Evaluation/consumer批次；本批只确保它们未来读取的持久输入完整且唯一，不能据此宣称监看或导出闭环已完成。

## 15. 批次前置关系、历史停止线与当前cutover状态

下图与§15.1记录private准备批当时的依赖和停止线；它们不是当前产品仍运行v0.2的声明。累计NPE-CUT已经完成图末端的公共/调用方切换、当前文档与API Map同步及全量自动测试；仍待本次现时事实重验证、最终代码态人工证据覆盖确认和战略审核，战略审核前不可提交。

```text
AUTH-PJM-D1-001 design
        ↓ REVIEW-PJM-D1-001 = Changes Required
        ↓ REVIEW-PJM-D1-002 = Changes Required
        ↓ REVIEW-PJM-D1-003 = Changes Required
        ↓ REVIEW-PJM-D1-004 = Changes Required
        ↓ REVIEW-PJM-D1-005 = Accepted
        ↓ AUTH-PJM-I1-001（REVIEW-PJM-I1-002 = Accepted）
PJM-I1 private target Project + v0.3 reader/writer/migration/snapshot foundation
        ├── PS-D1可以在PJM-D1接受后设计
        └── PS-I1必须等待PJM-I1完成且PS-D1接受
                ↓
NPE-P1 test-only explicit private caller preparation
                ↓
NPE-CUT atomic public/caller cutover + legacy removal
```

### 15.1 PJM-I1允许范围（历史）

- 只在§5.1冻结的private owner module实现目标Project、v0.3规范reader/writer、显式v0.1/v0.2迁移和唯一完整snapshot；
- 只增加纯Core领域、格式、迁移、snapshot及round-trip定向测试；不增加app测试，不进入package `__init__.py`、`__all__`、API Map或当前产品入口；
- PJM-I1当时公开v0.2 `Project`、schema常量、writer、Compiler/app真实调用方继续作为唯一产品运行事实；private目标foundation不被任何schema、flag、factory、异常或fallback产品选择；
- 保持NPE private，不建立真实ProjectSession/Workspace产品入口，不实现path/source kind/Save As/publication或真实Open/Save失败原子性。

private目标foundation是为保持每批仓库可运行而隔离的最终模型实现，不是legacy `Project` compatibility adapter、fallback、双owner或第二条产品路线。PS-I1/NPE-P1获各自授权后，也只能通过显式测试装配消费它，不能注册产品factory或让真实调用方可达。

### 15.2 Atomic cutover与破坏性迁移政策

cutover必须在同一实施批完成以下全部变化，否则整批不得提交：

1. 替换公共`movix.core.Project`、`Timeline`和`TimelineEditor`为§5最终形状，并公开`Sequence`、`ProgramSettings`、v0.3 migration/error及唯一snapshot名称；
2. 同批把`PROJECT_JSON_SCHEMA`、`PROJECT_JSON_LEGACY_SCHEMAS`和`PROJECT_JSON_SUPPORTED_SCHEMAS`替换为§5.6准确值，reader按显式legacy migration读取，writer只输出v0.3；
3. 同批迁移Compiler、app storage、ProjectSession以及Router、coordinator、runtime、Qt、example等全部真实调用方到唯一目标Project/TimelineEditor；
4. 删除旧Project constructor/create、plural `timelines`/`main_timeline_id`、Timeline独立rate形状、旧TimelineEditor、v0.2 writer产品路线、app旧snapshot算法及过期测试断言；
5. 只保留v0.1/v0.2作为显式reader/migration输入，不保留旧Project runtime owner、downgrade writer、派生rate字段、兼容constructor、双编辑器或公开compatibility adapter；
6. 同批完成core/editing/app公共导入、各包`__all__`、API Map、breaking release说明和全量测试，使代码、测试和文档同时反映新事实。

当前代码已经完成1–5项的目标Model/schema/writer/Compiler/app/真实调用方切换与旧产品路线删除；第6项中属于当前NPE-CUT门禁的公共导入、API Map、详细Contract状态说明和全量测试也已经完成，完整`pytest`证据为1465 passed、0 skipped。README按项目策略延期且不属于本门禁。整个changeset仍待本次现时事实重验证、最终代码态人工证据覆盖确认和战略审核，因此继续不可提交。当前产品不按schema、feature flag、factory、调用方类型或异常结果选择新旧Project/TimelineEditor，也不存在一部分调用方写v0.3、另一部分修改v0.2的路线。

### 15.3 历史前置与持续停止线

- PJM-D1未接受前不得开始PJM-I1（历史前置，已满足）。
- 多Timeline没有无损目标表示时必须停在typed migration error，不得增加selector、隐藏graph或多Sequence。
- PS-I1不得在PJM-I1前以private legacy candidate伪装完整Project（历史前置，已满足）。
- NPE-CUT的PJM-I1、PS-D1/PS-I1、NPE-P1前置已经满足；最终文档、API Map和全量自动测试已经完成。当前仍须通过本次现时事实重验证、最终代码态人工证据覆盖确认和战略审核；任一剩余门不足，整批仍须停止且不得提交。
- PJM-I1当时不得顺手公开NPE、迁移调用方或删除legacy editing；这些后继变化只由当前累计NPE-CUT统一完成。
- Program Semantic Evaluation、consumer preflight、Monitoring、Export vNext及产品接线仍需各自Contract/授权。

本设计没有引入新的第三方依赖，也不需要新增ADR：目标聚合、owner与单向替换边界已由ADR-0004/0003决定；若后继要求多Sequence、共享graph或改变Workspace/ProjectSession owner，才触发新的Architecture/ADR审核。

## 16. PJM-I1验收矩阵（历史private批次）

PJM-I1当时至少证明：

1. 新目标Project与v0.3 round trip保留Project/Sequence/ProgramSettings/graph exact identity和全部内容。
2. v0.3零/多Sequence、零/多graph、引用冲突、缺Canvas/settings、hybrid v0.2字段typed拒绝且无半状态。
3. v0.1/v0.2零Timeline无参数阻塞，显式create-empty成功且如实分类为增补迁移。
4. v0.1/v0.2单Timeline无参数阻塞；exact显式参数成功无损迁移；ID/rate/Canvas错误安全拒绝。
5. v0.1/v0.2多Timeline即使有main或显式selector也阻塞，全部源内容和文件保持。
6. 全部Time、binding、display transform、A/V link及metadata在单Timeline迁移和v0.3 round trip中不变。
7. writer只输出v0.3，字段/实体/metadata顺序确定；reader不按扩展名猜schema。
8. `_TargetTimeline`无rate字段/参数/观察，`_TargetTimelineEditor`只通过exact目标Project的ProgramSettings rate验证alignment/conform；不同rate的显式fixture证明不存在Timeline副本或缓存。
9. 完整snapshot任一Project/Sequence/settings/graph持久变化都改变；纯领域测试证明非持久输入不进入算法，但不为path/UI/task建立app fixture。
10. hash碰撞模拟仍以normalized bytes区分；pretty writer与snapshot来自同一语义document。
11. 输入mapping、legacy Project替身与source bytes在成功/失败迁移后不变；不以真实Open/Save、path或publication测试冒充PJM-I1验收。
12. 当时公开v0.1/v0.2产品测试继续证明旧运行事实未在PJM-I1中改变；private迁移测试独立证明目标行为，冲突的M1额外graph目标断言改写或删除。
13. `movix.core`不引入editing/app/ui/export/Qt/PyAV反向依赖；PJM-I1当时保持公共API、API Map和产品调用方不变。

## 17. 当前实现事实、历史证据与剩余差距

当前累计NPE-CUT代码、公共导入面与契约测试证明：

- `PROJECT_JSON_SCHEMA == "movix.project.v0.3"`，公共writer只输出v0.3；目标reader直接接受v0.3并对v0.1/v0.2明确要求`migrate_legacy_project()`。
- 公共Core `Project`只有单数`sequence`/`timeline`装配；`Sequence`持有完整ProgramSettings，`Timeline`没有`edit_rate`字段、property、constructor参数或缓存。
- `SequenceProgramModel`与Project合法性都要求exactly one graph，旧额外graph断言已经退出，没有兼容行为。
- editing、ProjectSession和storage直接消费Core唯一v0.3 `ProjectSemanticSnapshot`；app旧`ProjectSnapshot`算法已删除，没有第二或第三套baseline算法。
- Compiler、真实Save/Open、Workspace/ProjectSession、Router、Qt、example和产品composition均已切到目标模型；旧`DocumentSession`和v0.2产品writer调用链已删除。
- `movix.editing.__all__`当前为准确且唯一的18项；`movix.core`和`movix.app`当前数量分别为54和132，并且已经按各自代码`__all__`登记到Package API Map。本Contract不复制旧40/105现场清单，代码`__all__`仍是oracle。
- API Map、PROJECT_CONTEXT、DOCUMENTATION_INDEX与Sequence/History/JSON/Workspace/Preview/Export详细Contract已经同步；完整`pytest`为1465 passed、0 skipped，compileall、diff check、链接、owner、legacy、fallback、双writer、双Router和依赖扫描均已通过。当前只剩本次现时事实重验证、最终代码态人工证据覆盖确认和战略审核，因此累计NPE-CUT仍不可提交；这不是schema、writer或owner的双路线。README按项目策略延期至产品阶段完成或用户另行明确授权后集中同步，不属于本次NPE-CUT门禁。

以下两段保留PJM-I1与NPS-I1在2026年7月的private实施现场，不追溯改写当时范围、数量或产品可达性：

`AUTH-PJM-I1-001`实施证据：private owner module已实现`_TargetProject`、`_TargetTimeline`、`_TargetTimelineEditor`、v0.3 closed reader/writer、显式legacy migration、typed错误与Core唯一目标semantic snapshot。`REVIEW-PJM-I1-001`指出writer在完整校验前打开路径会截断已有文件；返修已改为先取得完整pretty bytes再打开写入，并以领域校验失败时旧文件byte-for-byte不变覆盖。返修后聚焦PJM-I1测试87 passed，`tests/core` 382 passed，`tests/editing` 191 passed，`tests/compiler` 11 passed。返修前全量测试只命中HEAD已有`tests/app/test_command_router.py::test_d2b2d3_documentation_status_is_consistent_and_public`文档一致性失败；该基线结论未因本次返修扩大。Windows Store Python在部分pytest进程退出后另打印无关的临时目录cleanup权限traceback，但成功命令退出码仍为0。

`AUTH-NPS-I1-001`实施证据：`movix.app.project_storage`新增未导出的target Project/Core snapshot prepare request、single-use plan、三态publication outcome、prepared port与标准库真实I/O实现；prepare在任何可靠target cutover前完成exact snapshot匹配、v0.3 pretty serialization、sibling temp exclusive create、write/flush/fsync/close与完整v0.3验证。`REVIEW-NPS-I1-001 = Changes Required`指出初版把atomic helper已replace后报错错误归为`NOT_PUBLISHED`，且prepublication snapshot与普通replace之间无法发现竞争者覆盖。返修后，atomic调用开始后的异常必须以fresh target identity、exact pretty bytes、prepared temp object及displaced object共同审计：证明确切发布才`PUBLISHED`，证明target和temp均未变才`NOT_PUBLISHED`，其余均`OUTCOME_UNKNOWN`且禁止discard/retry。replace-existing在Windows使用带backup的atomic replace、Linux使用atomic exchange保留被替换对象，从而检测postcheck race；identity seam解析symlink/junction最终目标并查询实际目录大小写规则，不再使用`normcase`或leaf `lstat`，无法证明能力时typed拒绝。fake同步覆盖确定性竞态。它不经过旧`ProjectSnapshot`/v0.2 writer，未进入bootstrap、composition、ProjectSession、Router、Qt或example；上述返修已由`REVIEW-NPS-I1-002`接受，Linux exchange目标平台实测仍是非阻塞残余风险。

因此，PJM-I1与NPS-I1段落只是private准备批的历史真实来源；当前公共产品事实应以上述NPE-CUT状态为准。当前v0.3/schema/writer/model/history切换及后继API Map、PROJECT_CONTEXT和全量回归均已完成，但不等于最终Accepted；最终代码态人工证据覆盖确认和战略审核仍未完成。
