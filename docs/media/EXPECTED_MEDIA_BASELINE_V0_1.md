# Expected Media Baseline Contract v0.1

## 1. 状态与授权边界

- 契约版本：`movix.expected_media_baseline.v0.1`。
- 上游设计状态：**`REVIEW-DESIGN-PROGRAM-EXPECTED-MEDIA-BASELINE-CONTRACT-001C = Accepted`**；该状态不包含本次 compiler context 增补。
- `REPAIR-DESIGN-SIMPLE-PLAN-MEDIA-CONTEXT-002F1` 与 `REPAIR-AND-CLOSEOUT-SIMPLE-PLAN-MEDIA-CONTEXT-002F2` 状态：**Accepted**；本增补只锁定 Simple Plan v0.1 locator 到 Core semantic target 的编译边界，未授权 `002G` 或任何生产代码、公共导出、API Map、Context 状态更新。
- 实施状态：**002A–002C/002C1私有 locator foundation 已实现并通过复审。** 两个Core私有模块和三份Core契约测试覆盖semantic target、legacy reader及v0.4 context-aware URI codec；当前`movix.core.Project`、`movix.project.v0.3` reader/writer、semantic snapshot、`movix.editing`、`ProjectSession`和产品入口仍没有本文候选字段或mutation API。
- 授权边界：本批只实现并验证私有 locator foundation；不授权Asset nullable baseline、semantic snapshot、v0.4 Project reader/writer、Open/Save As接线、editing mutation、media comparison、`movix.preflight` package、consumer preflight、Preview/Export cutover或产品接线，也不登记公共API。
- 决策状态：原`U-001`已由`DEC-EXPECTED-MEDIA-SAVE-AS-001 = Confirmed`关闭；001C进一步关闭legacy URI grammar、跨宿主path flavor与resolver owner切换，规范模型见§4.2、§5、§7、§12与§14。002F1/002F2已关闭Simple Plan context补充；下一批为`002G`，顺序2–7仍须分别授权。

上位真实来源：

- [Media Asset Management Requirements](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)：`OPEN-050`、`OPEN-051`、`OPEN-053`、`MA-SC-042`–`MA-SC-044`、`MA-SC-048`–`MA-SC-050`；
- [Program Consumer Preflight / Adapters](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)：expected baseline、observation、comparison与consumer只读边界；
- [Project Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)：唯一Project history、dirty、revision、Undo/Redo与ProjectSession commit；
- [Project JSON v0.3](../formats/PROJECT_JSON_V0_3.md)：当前closed schema、legacy migration与唯一writer策略；
- [Sequence / Program Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)及[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)：长期owner与依赖方向。

下游`PM-REQ-073`–`PM-REQ-083`与`EDL-REQ-024`–`EDL-REQ-033`只能消费本文后继实现形成的证据；本文不使这些需求完成。

## 2. 目标与非目标

### 2.1 目标

1. 让Project持久记住用户曾明确接受的媒体内容/revision轻量证据。
2. 重开Project后，以持久expected baseline和fresh current observation区分`match`、`changed`与`unverified`。
3. 固定Project JSON候选字段、closed shape、规范顺序、legacy无baseline读取与未来writer升级策略。
4. 固定Import、Replace、Accept Current Media、Relink、Recheck的baseline效果及统一history/dirty/revision条件。
5. 固定Undo/Redo、stale、cancel、failure与consumer只读边界。
6. 给后继Core/schema、editing/ProjectSession、media observation/comparison及consumer preflight提供机械测试向量。
7. 分离target-independent Core semantic media target与target-specific Project JSON URI编码，使Save As保持物理目标但不改变Project语义。
8. 在不丢失合法legacy Project的前提下，将任意历史非空locator无I/O地恢复为Core-owned本地或opaque semantic target，并固定未来resolver原子cutover。

白话含义是：Project记住的是“用户当时接受的文件证据”，不是“这次刚看到的文件”。观察磁盘不能顺手改写这份记忆。

### 2.2 非目标

- 完整内容哈希、密码学同一性、媒体指纹、proxy或cache identity。
- 当前文件observation、probe I/O、decode状态或thumbnail持久化。
- `movix.preflight` DTO/实现、Preview/Export最终policy或cutover。
- Qt命令、dialog、Recovery UI、Source Monitor或产品文案。
- 多URI mirror、网络媒体、cloud locator、package/copy media。
- 修改当前`movix.project.v0.3`、当前writer、公共API或任何生产代码。

## 3. Owner、依赖与单一真相

| 责任 | 唯一owner | 可以做 | 禁止做 |
| --- | --- | --- | --- |
| semantic media target及expected baseline持久值 | `movix.core.Project` | 校验、复制、target-independent semantic snapshot | probe磁盘、依赖media/preflight/app、保存document base |
| Project JSON URI decode/encode与migration | `movix.core`格式边界 | 消费调用方提供的source/target document context，构造/编码Core semantic target | 依赖app/Workspace、持久拥有context、修改Project |
| Simple Plan v0.1 locator编译 | `movix.compiler`，只依赖Core最终公开纯API | 接收显式`ProjectDocumentContext`，调用唯一legacy locator codec，将可解释输入编译为local semantic target；新Project生成入口拒绝opaque | 读取filesystem、probe媒体、建立baseline、导入Core私有模块、把Simple Plan URI写成Asset位置字段 |
| 当前物理observation、signature采集、纯比较 | `movix.media` | I/O后冻结值；按本文字段逐值比较 | 写Project、history、dirty或revision |
| closed baseline change与pure prepare | `movix.editing` | 产生exact before/after候选 | I/O、发布Project、单独提交 |
| Project/history/dirty/revision原子提交 | exact per-tab `ProjectSession` | final stale gate及一次published swap | Workspace、media或preflight代为提交 |
| path registry、document context提供与Save As外层协调 | `Workspace` | canonical claim/reservation；把source/target document context作为纯输入交给Core codec | 拥有媒体位置、baseline、codec或第二份semantic target |
| Program消费判定 | 未来`movix.preflight` | 只读消费冻结证据 | 接受媒体、Relink、Replace或写回baseline |

依赖方向固定为：

```text
movix.core            <- movix.editing
movix.core public API <- movix.media comparison input
core + media values   -> future movix.preflight
ProjectSession        -> core + editing + media public boundaries
```

`movix.core`不得依赖`movix.media`；因此Core持久类型必须只由Core值、标准库值和本文closed enum组成。media adapter负责在Core持久值与未来`ExpectedAssetMediaBaselineView`之间无损投影，不建立第二owner。

Project locator resolver的唯一owner是`movix.core`格式边界：它只在Open/Save codec中解释JSON grammar并产生/消费Core semantic target。Workspace、ProjectSession、Program、media、Preview、Export和Qt均不得再次解析JSON locator。media把已形成的local target交给宿主I/O backend属于访问适配，不是第二locator resolver；known foreign-host flavor若当前backend不可寻址，只能返回typed运行时不可用结果，不能回头重解析字符串。

## 4. 持久领域形状

### 4.1 每Asset cardinality

每个Project Asset恰有一个baseline槽位：

```text
expected_media_baseline: ExpectedMediaBaseline | None
```

- `None`是合法、显式的“没有用户接受证据”，运行时只能投影为`unverified`。
- 非`None`是该Asset唯一持久content/revision expected baseline。
- 不允许同一Asset保存baseline列表、active selector、旧版fallback或metadata影子副本。
- baseline随Asset删除；不得脱离Asset成为孤立记录。

### 4.2 semantic target、document URI与signature分层

未来v0.4 Core Project中，每个Asset的唯一位置真相是target-independent的closed union `semantic_media_target`：

```text
SemanticMediaTarget = LocalSemanticMediaTarget | OpaqueLegacyMediaTarget
```

`LocalSemanticMediaTarget`表达规范绝对本地目标及path flavor；`OpaqueLegacyMediaTarget`精确保留不能按已知本地grammar安全解释的合法legacy locator。两者都不保存Project document path、相对base或source/target context。候选名称尚不是当前公共API；当前v0.3 `Asset.uri` API事实不因本Contract改变。

v0.4 JSON的`assets[].uri_kind`与`assets[].uri`不是第二份Project语义，也不直接进入semantic snapshot。它们是同一`semantic_media_target`的规范传输编码：本地target由reader/writer结合document context解码/编码；opaque target使用显式tag并逐值保留exact locator。成功decode后Core不保留本地URI原始拼写；opaque locator本身就是其exact语义值。

`expected_media_baseline`只保存content/revision signature，不重复保存semantic target、URI、`uri_kind`、绝对路径、project目录或`resolved_location_key`。

未来只读投影机械组合为：

```text
ExpectedAssetMediaBaselineView
├── asset_id                  <- Asset.id
├── expected_location
│   ├── local: uri            <- local target按published document context的规范编码
│   ├── local: uri_kind       <- project_relative | absolute_local
│   ├── local: resolved key   <- local target的§5.5规范key
│   └── opaque: unsupported   <- typed opaque locator evidence，不伪造local location
└── revision_signature        <- Asset.expected_media_baseline
```

这样只有一份媒体位置真相。Save As只改变target-specific local document encoding或逐值保留opaque locator，不改变semantic target；Relink/Replace可通过Project事务把opaque target恢复为local target；Recheck不得改变任一持久字段。opaque target不能被observer、Preview、Export或preflight猜成本地path，也不能建立baseline。

### 4.3 signature领域字段

候选Core值形状如下；名称尚不是当前公共API：

```python
ExpectedMediaBaseline(
    signature_kind: "lightweight_file_stream.v0.1",
    file_identity: str | None,
    size_bytes: int,
    modified_time_ns: int,
    physical_streams: tuple[PhysicalStreamSignature, ...],
)
```

`PhysicalStreamSignature`字段与未来media evidence逐值对应：

```text
container_stream_index
format_stream_id
kind
time_base
first_presentation_time
presentation_offset
duration
frame_rate_mode
frame_rate
display_transform
coded_width_pixels
coded_height_pixels
pixel_aspect_ratio
sample_rate
```

signature是保守的轻量变化证据：`match`只表示按`signature_kind`版本化字段未发现差异；不得对用户、日志或下游宣称密码学内容相同、bit-identical或不可碰撞。

## 5. Semantic target、legacy reader与v0.4 writer grammar

### 5.1 Core semantic target union

候选Core值均不可变且与Project document path无关：

```text
LocalSemanticMediaTarget
    path_flavor: windows | posix
    normalized_absolute_path: str

OpaqueLegacyMediaTarget
    locator: str
```

- local path必须按对应flavor为绝对本地路径；不得含NUL、未解析`.`/`..`或不完整root。
- Windows规范路径使用`/`输出分隔符并大写drive letter；除此之外不case-fold、不做Unicode normalization。drive与UNC均属于已知`windows` flavor。
- POSIX规范路径以单个`/`root开始并使用`/`分隔。
- opaque locator是历史合法非空字符串的exact值；允许未知scheme、历史语法及当前consumer不支持的协议。Core不解析其媒体含义。
- opaque不携带provenance字段：Project不持久化“来自哪个legacy schema/文件”的证明，reader也不验证或伪造历史来源证据。
- Core Project、semantic snapshot、history、dirty、revision及Relink/Replace before/after都使用该union，不使用JSON URI拼写。
- local与opaque是互斥union member；不得同时保存“最佳猜测path”和原locator两份位置。

### 5.2 Host-independent纯词法规则

Core codec不得用宿主`Path.is_absolute()`、宿主`url2pathname()`、cwd、filesystem stat、symlink resolution或平台默认case规则决定locator含义。Windows grammar必须能在POSIX宿主解析，POSIX grammar也必须能在Windows宿主解析。

已知flavor规则固定为：

| 输入 | flavor/结果 |
| --- | --- |
| `C:/x/y`、`C:\\x\\y` | Windows drive absolute |
| `//server/share/x`、`\\\\server\\share\\x` | Windows UNC absolute |
| `/x/y` | POSIX absolute |
| `file:///C:/x/y` | Windows drive absolute |
| `file://server/share/x` | Windows UNC absolute |
| `file:///x/y` | POSIX absolute |
| relative locator | 使用source document context的known flavor做纯词法resolve |

URI scheme按ASCII大小写不敏感比较；`file:` local解析要求合法percent triplet、无query/fragment、decode后无NUL并形成上述绝对grammar。`localhost`等价空authority；其他authority按UNC server处理。不能形成绝对本地目标的`file:` locator在legacy读取时保留为opaque，不使Project Open失败。

`unsupported_path_flavor`只用于context或tag包含既非`windows`也非`posix`的未知值。已知Windows flavor运行在POSIX宿主、已知POSIX flavor运行在Windows宿主、不同Windows drive或UNC都不是unsupported。

### 5.2.1 Core public candidate naming

为关闭 Simple Plan compiler 的依赖边界，最终切换所需的最小 Core public candidate names 固定如下：

```text
MediaPathFlavor
ProjectDocumentContext
LocalSemanticMediaTarget
OpaqueLegacyMediaTarget
SemanticMediaTarget
ExpectedMediaBaseline
PhysicalStreamSignature
MediaLocatorCodecError
decode_legacy_media_locator
```

其中：

- `MediaPathFlavor` 是 `windows` / `posix` 的 closed enum；它不是宿主运行平台的推断结果。
- `ProjectDocumentContext` 表达预期生成或保存的 Project document 规范 absolute path 及 flavor；其 directory 从 absolute `document_path` 机械派生。
- `LocalSemanticMediaTarget`、`OpaqueLegacyMediaTarget` 和 `SemanticMediaTarget` 是 Core 唯一的媒体位置 union；成功的 Simple Plan 编译不得保留第二份 raw URI。
- `ExpectedMediaBaseline` 和 `PhysicalStreamSignature` 是 Core baseline 值对象；Simple Plan 新建 Asset 固定传入 `None`，不从 Plan 字段构造它们。
- `decode_legacy_media_locator(locator, source_context)` 是唯一 legacy locator 词法入口，且只返回 `LocalSemanticMediaTarget | OpaqueLegacyMediaTarget`。对于 Project reader，它可以返回 local 或 exact opaque target；对于 Simple Plan compiler，compiler 必须把 opaque 结果转换为 `INVALID_ASSET` 的 `unsupported_locator` structured rejection，不得把 opaque target 写入新Project。
- `OpaqueLegacyMediaTarget` 只保存 exact `locator`。它不保存 scheme、解析失败原因、legacy schema provenance 或任何“最佳猜测”local path。
- `MediaLocatorCodecError` 是 context/locator 结构化失败的最小公共候选，至少提供稳定 `field` 和 closed `reason`。`ProjectDocumentContext` 构造和 `decode_legacy_media_locator` 的结构化失败均使用该错误；最终切换时将现有 `_MediaLocatorCodecError` 重命名为该唯一名称，不保留私有/公共双异常别名。compiler 只能捕获该公开候选，不能导入或检查私有异常。

上述名称在本批 Accepted 后仍只是最终切换候选，不得在实现前进入 `movix.core.__all__`、package root export 或 API Map。`MediaUriKind`、`EncodedMediaLocator`、`_PathFlavor` 及任何 v0.4 writer helper 保持 Core 内部名称。不得增加 `_PathFlavor` 或 `decode_legacy_locator` 公共别名；最终 compiler 直接依赖唯一名称 `MediaPathFlavor`、`ProjectDocumentContext`、`MediaLocatorCodecError` 和 `decode_legacy_media_locator`。

### 5.3 Legacy v0.1–v0.3 reader grammar

历史Project JSON只要求`assets[].uri`为非空字符串。legacy reader必须先按历史schema确认该条件，再按以下有序规则构造唯一Core target：

1. 可按§5.2证明为absolute `file:` URI或原始absolute Windows/POSIX path时，构造local target。
2. 无scheme的relative locator按source document context的known flavor纯词法解析；历史`.`、`..`和Windows反斜杠均可作为reader输入。`..`可以解析到document directory之外，得到的仍是local absolute target。
3. 已知非`file` scheme、不能安全解释的`file:`、drive-relative path、含NUL或其他历史非空locator，构造exact opaque target。
4. 不stat/open/probe目标；不存在、offline、changed、权限不足、无法decode或consumer不支持都不能使Project Open失败。
5. 只有历史schema本身非法、source context缺失/unknown flavor导致relative locator无法解析，或其他非URI Project错误才拒绝Open。不得使用cwd fallback。

legacy grammar只属于v0.1–v0.3显式读取/migration。它不放宽v0.4 local canonical grammar，也不把opaque locator宣称为可消费媒体。

### 5.4 v0.4 canonical writer/reader grammar

Core codec消费的纯值`ProjectDocumentContext`至少包含known `path_flavor`与规范absolute `document_path`；parent directory机械派生。该值只是一轮decode/encode输入，不进入Project、semantic snapshot、JSON或baseline。Workspace提供canonical source/target path事实；Core独立校验且不依赖app。

v0.4候选`uri_kind`是closed enum：

```text
project_relative
absolute_local
opaque_legacy
```

writer规则：

1. local target位于同flavor target document directory内且能以非空、`/`分隔、无`.`/`..`的相对URI path表示时，写`project_relative`。
2. 其他local target写`absolute_local`，且`uri`必须是规范absolute `file:` URI：Windows drive为`file:///C:/...`，UNC为`file://server/share/...`，POSIX为`file:///...`。工程外、跨drive和跨root绝不写原始absolute path或越界relative；target恰好是document directory、其祖先或flavor root时因不能形成非空relative，也由writer产生`absolute_local`。
3. URI path按UTF-8 percent-encoding的规范大写hex输出；scheme固定小写`file`，separator固定`/`。具体而言，URI path各segment先编码为UTF-8字节，仅RFC 3986 unreserved字节`A-Z`、`a-z`、`0-9`、`-`、`.`、`_`、`~`保持字面值，其余字节均写成大写`%HH`；`/`只作为segment separator保留。Windows drive root的`:`仅在`file:///C:/...`的drive标记位置按canonical grammar保留字面值，其他segment中的`:`仍按`%3A`编码。UNC server位于authority位置，并对其UTF-8字节使用同一规则编码。reader必须通过canonical重编码逐byte相等检查拒绝lowercase escape、encoded unreserved、raw reserved或encoded separator等非规范拼写；同一target/context逐byte稳定。
4. opaque target写`opaque_legacy`并逐值输出exact locator；writer不得解析、规范化、探测、删除或转换它。legacy migration可以首次构造opaque target；v0.4 reader可以从已持久化的`opaque_legacy`重新载入同一target。Import、Relink及其他产品mutation不能创建opaque target，后续明确Relink/Replace只能将既有opaque替换为local target。
5. writer只构造target-specific document bytes，不替换Core Project。context缺失或unknown flavor在publication前typed拒绝。

v0.4 reader按`uri_kind`执行closed校验：local两类只接受上述canonical grammar，并且local target成功解析后必须在同一source context下重新经过writer，只有writer返回的`uri_kind`与`uri`和输入逐值完全相同才接受；因此同一document directory内writer会产生`project_relative`的target若输入`absolute_local`，必须以`document_invalid`拒绝，不规范化或fallback。opaque只接受非空exact字符串，不调用local resolver，也不要求或验证该locator曾来自legacy文档。kind与value矛盾、raw absolute path冒充`absolute_local`、relative含`..`或未知kind均拒绝v0.4，不回退legacy grammar。UNC server按ASCII大小写不敏感比较等价`localhost`时无法与Contract的empty-authority POSIX语义无歧义区分，reader和writer均返回`target_not_representable`。

### 5.5 `resolved_location_key` v0.1

local target的运行时closed comparison key为：

```text
local-path.v0.1|<path-flavor>|<normalized-absolute-path>
```

key由Core local target直接机械形成，不读取文件系统、不使用cwd。不同flavor的key永不相等。opaque target没有`resolved_location_key`，只能投影typed `unsupported_locator`/unresolved evidence；不得哈希locator冒充local key。

Save As后local target-specific URI可以改变，新的source context和location projection会使旧consumer result stale，但不会造成Project mutation或媒体changed。opaque locator逐值保持，source context变化仍使旧consumer correlation stale。

### 5.6 Simple Plan v0.1 locator编译边界

Simple Plan v0.1 的 `assets[].uri` 保持必填、非空字符串，但它是新Project生成入口的 legacy locator 输入，不是未来 Core `Asset` 字段。Simple Plan 不增加 `uri_kind` 或 `expected_media_baseline`；编译成功后，Core Asset 只保存 `SemanticMediaTarget`，新建 Asset 的 baseline 固定为 `None`。

未来 `compile_simple_plan` 的唯一新增参数为 required keyword-only `project_document_context: ProjectDocumentContext`：

```python
def compile_simple_plan(
    plan: object,
    *,
    sequence_id: str,
    sequence_name: str,
    program_settings: ProgramSettings,
    project_document_context: ProjectDocumentContext,
) -> Project:
    ...
```

该 context 表达预期生成或保存的 Project document 规范 absolute path 和 `MediaPathFlavor`。relative locator 只相对该 document 的 directory 解析；不相对 Simple Plan 文件、进程 cwd、example 目录、当前 Workspace 或任何隐式目录。legacy `../` 可以形成 document directory 外的 local target；后续 v0.4 writer 对这种 target 必须写 canonical `absolute_local`，不得保留越界 `project_relative` 或原始 `..`。

raw Windows/POSIX absolute path及合法 `file:` URI按 `decode_legacy_media_locator` 得到 local target。unknown scheme、不能安全解释的 `file:`、drive-relative path、NUL 或其他不能形成 local target 的 locator由该 decoder返回 exact `OpaqueLegacyMediaTarget`；Simple Plan compiler 对所有该类型统一以 `INVALID_ASSET`、path `assets[i].uri`、`details["locator_reason"] == "unsupported_locator"` 拒绝。只有 v0.1–v0.3 Project reader/migration 可以保留该 opaque target；Simple Plan 不得创建 opaque target。

compiler 不访问 filesystem、不probe媒体、不读取 Project JSON bytes、不建立 expected baseline，并且只能依赖 Core 最终公开纯 API，不能导入 Core 私有模块、私有异常或私有 codec helper。context 缺失或 Python 类型错误是 public API 调用错误；`MediaLocatorCodecError` 的结构化失败统一映射为 `CoreError(INVALID_ASSET)`，path 为 `assets[i].uri`，并携带 `context_invalid` 或 `locator_invalid`。调用方只读取 code、path 和结构化 details，不解析英文 message，也不解析私有异常。

Simple Plan 编译的 closed locator reason 至少包括：

```text
context_invalid
locator_invalid
unsupported_locator
```

`context_invalid`只表示已传入 context 的值不满足 closed path/context contract；未传入 context 或传入错误 Python 类型仍是 `TypeError`。Core 返回 `OpaqueLegacyMediaTarget` 的所有情况，包括 unknown scheme、坏 `file:`、drive-relative、NUL 及其他 opaque locator，统一使用 `unsupported_locator`。缺失、非字符串或空 `uri` 以及 Core codec/context 结构化异常分别使用 `locator_invalid` 或 `context_invalid`。`target_not_representable` 仍只属于 Project document/v0.4 encode rejection，不属于 compiler-facing reason。这些 reason 不泄漏 opaque provenance、私有异常或英文 message。

## 6. 未来Project JSON候选

### 6.1 writer版本策略

当前`movix.project.v0.3`是closed shape，不能追加optional字段。后继实现若接受本文，必须执行一次原子schema cutover：

- 新唯一writer候选为`movix.project.v0.4`；
- v0.4除Asset新增字段外继承v0.3全部顶层、Sequence、Timeline及既有领域语义；
- v0.3成为显式legacy输入，读取后每个Asset的baseline槽位为`None`；
- 不提供v0.3/v0.4 writer selector、双writer、fallback写入或metadata旁路；
- 本Contract不把`movix.project.v0.4`写成当前已实现schema。

### 6.2 Semantic snapshot与target document分离

后继Core必须明确区分两个纯产物：

| 产物 | 输入 | 是否target-dependent | 用途与owner |
| --- | --- | --- | --- |
| `ProjectSemanticSnapshot` | exact Core Project | 否 | Core唯一完整语义快照；ProjectSession用于dirty、saved baseline与stale correlation |
| target document candidate/bytes | exact Core Project + target document context | 是 | Core格式边界为一次Save/Save As publication准备的v0.4 JSON |

二者共享同一Core字段validator、`SemanticMediaTarget` validator及§5 URI codec规则，但document candidate不是第二Project snapshot、dirty oracle或持久owner。target context和编码URI不得进入semantic snapshot；document bytes也不得被反向解析后与Project比较来决定dirty。

Save As前后只要Core Project未变，semantic snapshot必须逐值相等；target document bytes允许且通常会因URI从relative变absolute或反向变化而不同。普通Save对同一Project和同一target context必须产生稳定规范bytes。

### 6.3 Asset closed shape与顺序

v0.4候选规范Asset字段全部必填，顺序固定为：

```text
id
name
uri_kind
uri
expected_media_baseline
metadata
streams
```

`uri_kind`与`uri`由§5 writer针对target document context编码；二者都不是semantic snapshot字段。`expected_media_baseline`值必须为`null`或§6.4 object。v0.4 writer即使没有baseline也必须写`null`，不得省略字段。

### 6.4 Baseline JSON closed shape

字段顺序固定为：

```text
signature_kind
file_identity
size_bytes
modified_time_ns
physical_streams
```

每个physical stream字段顺序固定为：

```text
container_stream_index
format_stream_id
kind
time_base
first_presentation_time
presentation_offset
duration
frame_rate_mode
frame_rate
display_transform
coded_width_pixels
coded_height_pixels
pixel_aspect_ratio
sample_rate
```

规范示例：

```json
{
  "id": "asset-camera-a",
  "name": "Camera A",
  "uri_kind": "project_relative",
  "uri": "media/camera-a.mov",
  "expected_media_baseline": {
    "signature_kind": "lightweight_file_stream.v0.1",
    "file_identity": "windows-volume-file:v1:00112233:44556677",
    "size_bytes": 48219374,
    "modified_time_ns": 1770000123456789000,
    "physical_streams": [
      {
        "container_stream_index": 0,
        "format_stream_id": 1,
        "kind": "video",
        "time_base": { "numerator": 1, "denominator": 90000 },
        "first_presentation_time": { "value": 0, "timescale": 90000 },
        "presentation_offset": { "value": 0, "timescale": 90000 },
        "duration": { "value": 900000, "timescale": 90000 },
        "frame_rate_mode": "constant",
        "frame_rate": { "numerator": 30000, "denominator": 1001 },
        "display_transform": {
          "rotation_degrees_cw": 0,
          "mirrored_horizontally": false
        },
        "coded_width_pixels": 1920,
        "coded_height_pixels": 1080,
        "pixel_aspect_ratio": { "numerator": 1, "denominator": 1 },
        "sample_rate": null
      },
      {
        "container_stream_index": 1,
        "format_stream_id": 2,
        "kind": "audio",
        "time_base": { "numerator": 1, "denominator": 48000 },
        "first_presentation_time": { "value": 0, "timescale": 48000 },
        "presentation_offset": { "value": 0, "timescale": 48000 },
        "duration": { "value": 480000, "timescale": 48000 },
        "frame_rate_mode": null,
        "frame_rate": null,
        "display_transform": null,
        "coded_width_pixels": null,
        "coded_height_pixels": null,
        "pixel_aspect_ratio": null,
        "sample_rate": 48000
      }
    ]
  },
  "metadata": {},
  "streams": [
    {
      "kind": "video",
      "id": "stream-video-1",
      "duration": { "value": 900000, "timescale": 90000 },
      "presentation_offset": { "value": 0, "timescale": 90000 },
      "frame_rate_mode": "constant",
      "frame_rate": { "numerator": 30000, "denominator": 1001 },
      "display_transform": {
        "rotation_degrees_cw": 0,
        "mirrored_horizontally": false
      },
      "binding": {
        "type": "container_stream",
        "container_stream_index": 0,
        "kind": "video",
        "format_stream_id": 1
      },
      "metadata": {}
    },
    {
      "kind": "audio",
      "id": "stream-audio-1",
      "duration": { "value": 480000, "timescale": 48000 },
      "presentation_offset": { "value": 0, "timescale": 48000 },
      "sample_rate": 48000,
      "binding": {
        "type": "container_stream",
        "container_stream_index": 1,
        "kind": "audio",
        "format_stream_id": 2
      },
      "metadata": {}
    }
  ]
}
```

该片段是合法Asset候选形状，但不是包含顶层schema、Sequence与Timeline的完整Project文档。

opaque legacy字段的规范组合示例：

```json
{
  "uri_kind": "opaque_legacy",
  "uri": "s3://legacy-bucket/camera-a.mov",
  "expected_media_baseline": null
}
```

该组合只证明locator无损保留；不表示Movix支持该scheme，也不允许observer执行I/O。

### 6.5 验证规则

- `uri_kind`/`uri`组合必须满足§5.4；`opaque_legacy`只能配`expected_media_baseline=null`。
- `signature_kind`当前只接受exact值`lightweight_file_stream.v0.1`。
- `file_identity`为`null`或非空字符串；它是observer提供的opaque平台identity，不由Core解析。
- `size_bytes`为非`bool`非负整数；`modified_time_ns`为非`bool`整数。
- `physical_streams`至少一项，包含该次被接受observation的完整受支持物理stream集合，按`container_stream_index`严格升序且index唯一。
- `container_stream_index`为非负整数；`format_stream_id`为整数或`null`；`kind`只为`video`或`audio`。
- rational使用约分后的正`numerator`与正`denominator`；Time复用Core `{value, timescale}`，`timescale`为正整数。
- nullable timing字段缺失事实必须写`null`，不得省略；后续preflight可据此形成typed missing issue。
- video要求`frame_rate_mode`非空；仅`constant`时`frame_rate`非空。video的display transform与正coded dimensions/PAR必须成组存在；`sample_rate`必须为`null`。
- audio要求正`sample_rate`；全部video-only字段必须为`null`。
- 所有object closed；未知字段、重复JSON key、错误类型、非法组合或未知enum均拒绝整个Project，不把坏baseline降级为`null`。

## 7. Legacy、malformed与future输入

| 输入 | Core target结果 | baseline/消费语义 | v0.4 writer结果 |
| --- | --- | --- | --- |
| legacy absolute `file:` URI | host-independent decode为local target | `None`、unverified；offline不影响Open | 按target context写canonical relative或absolute `file:` URI |
| legacy原始absolute Windows/POSIX path | host-independent decode为local target | 同上 | 不再写raw path；按canonical local grammar |
| legacy relative | 按source context flavor得到local target | 同上 | 工程内relative，否则absolute `file:` URI |
| legacy relative `../media/x` | 允许越出source document directory并得到local target | 同上 | target在writer document directory外，写absolute `file:` URI，不重写`..` |
| legacy未知/不支持scheme | exact opaque target | `None`、unverified + typed unsupported locator；不I/O | `opaque_legacy` + exact locator |
| legacy不能安全解释的`file:`或其他非空locator | exact opaque target | 同上；合法Project正常Open | 同上 |
| 合法v0.1/v0.2/v0.3，无论目标offline/changed/不可decode | 显式migration后得到上述local/opaque target | 每个Asset baseline为`None`，Project Open成功且clean | 后继cutover后只写v0.4且显式`null` |
| v0.3私自带`expected_media_baseline` | 按v0.3 closed shape拒绝 | 不猜测future字段 | 不写 |
| v0.4缺少`uri_kind`/其他字段 | 拒绝整个Project | 不部分加载 | 不写 |
| v0.4 local kind使用raw path、未知kind或relative含`..` | 按v0.4 canonical grammar拒绝 | 不回退legacy reader | 不写 |
| v0.4 opaque target携带非`null` baseline | 拒绝矛盾Project | opaque不能伪造可观察signature | 不写 |
| v0.4 malformed baseline | typed path错误并拒绝整个Project | 不降级为unverified | 不写 |
| 未知`signature_kind` | 拒绝整个Project | 不按相近版本比较 | 不写 |
| 未知future Project schema | unknown schema拒绝 | 不按v0.4猜测 | 不写 |

Open由调用方提供source document context，Core reader按对应schema grammar构造semantic target并恢复持久Project；不得在loader中stat/probe媒体。合法legacy Open成功且clean，随后独立observation才能报告missing/offline/unverified/unsupported locator；Open不能用当次observation补baseline。只有调用契约缺少解析relative所需context/known flavor或Project文档自身非法时才在发布前typed拒绝，不保留半Project。

## 8. Observation与比较

1. media observer接收exact Asset semantic target、ProjectSession-issued source context/location projection和correlation；不得从JSON bytes或cwd另解一份位置。
2. local target才允许执行I/O并冻结observation；opaque target不调用backend，机械形成typed unsupported/unresolved outcome且保持unverified。
3. known但foreign-host的local target仍是合法local target；若backend不能寻址，必须在I/O前或打开阶段返回typed `target_not_addressable_on_host`/offline outcome，不得使用`unsupported_path_flavor`、不得使Project Open失败。
4. 每次completed fresh observation可以推进media observation owner自己的revision；不推进Project/history/dirty。
5. 无baseline时只可得到`MediaBaselineUnverified`，即使当前文件可打开且所有stream事实完整。
6. 有baseline且location、file identity、size、mtime及全部physical stream字段逐值相等时得到`MediaBaselineMatch`。
7. 其他差异得到非空、按enum声明顺序去重的`MediaBaselineChanged`；至少区分content identity、file revision、stream set、stream fact和location expectation。
8. `file_identity=None`与`None`相等；`None`与非`None`不等。不得忽略缺失identity后只比较文件名。
9. observation失败、missing、offline、unknown、foreign-host unavailable或unsupported locator不是`match`/`changed`的替代值；consumer按typed outcome处理。

## 9. Mutation状态矩阵

`baseline`列只指content/revision signature；`target`列指Core `SemanticMediaTarget`。JSON URI只是Save/Open codec表示，不是mutation字段。

| 动作 | 前置证据 | 成功变化 | no-op | rejected/cancelled/stale/failure |
| --- | --- | --- | --- | --- |
| Import | fresh local target observation、确认stream/binding、exact origin | 创建Asset、local semantic target与baseline；一个Project transaction | 不适用 | 不创建部分Asset/baseline/history；不能Import opaque target |
| Replace | fresh local candidate、影响摘要、全部引用合法、明确确认 | 原子更新必要semantic target/Stream/binding及baseline；可从opaque恢复；一个Project transaction | exact next Project等于current | 旧target/baseline/Stream/Clip/history完整保持 |
| Accept Current Media | Asset baseline为`None`、fresh observation、strict binding、明确确认 | 只把当次signature写入baseline；一个独立history entry | 不适用 | 已有baseline拒绝并引导Replace；其余无副作用 |
| Relink（有baseline） | candidate严格结构合法，且content/revision/stream与旧baseline exact match，唯一允许差异为location | 只更新semantic target；baseline exact不变；一个Project transaction | 规范target与current相同 | revision不匹配拒绝，不覆盖baseline |
| Relink（无baseline或opaque） | local candidate严格结构合法 | 只更新local semantic target，baseline仍`None`并保持unverified；一个Project transaction | 规范target与current相同 | 不借candidate建立baseline |
| Recheck | exact scope/correlation | 只发布fresh observation/comparison | fresh policy可返回等值observation结果，但仍无Project mutation | cancel/stale/failure均不改Project/history/dirty |

Accept Current Media不是changed媒体的Replace捷径；baseline已经存在时，即使当前signature恰好相等也返回typed rejected，而不是新增history或刷新mtime。
opaque target上的Accept Current Media与Recheck不得调用媒体backend：Accept以`unsupported_locator`拒绝；Recheck返回同一typed unresolved结果。用户只能通过明确Relink/Replace选择可解析local target，成功时仍遵守各自动作的原子/history规则。

## 10. Closed结果DTO要求

以下是后继实现必须覆盖的候选closed词汇，不是当前公共API：

```text
ExpectedMediaOperation = import | replace | accept_current | relink | recheck
ExpectedMediaMutationStatus = committed | no_op | rejected | cancelled | stale | failed
ExpectedMediaMutationReason =
    exact_state_unchanged
  | baseline_already_present
  | baseline_required
  | observation_not_fresh
  | observation_unavailable
  | binding_mismatch
  | stream_structure_mismatch
  | media_revision_mismatch
  | invalid_location
  | unsupported_locator
  | target_not_addressable_on_host
  | user_cancelled
  | project_revision_changed
  | source_context_changed
  | observation_changed
  | invalid_request
  | transaction_failed
```

结果必须是tagged union而不是带大量optional字段的万能DTO：

| member | required结构化字段 |
| --- | --- |
| `Committed` | operation、asset id、exact before/after expectation state、project revision before/after |
| `NoOp` | operation、asset id、exact unchanged state、`exact_state_unchanged` |
| `Rejected` | operation、asset id、closed reason、可选typed field/code details |
| `Cancelled` | operation、asset id或预分配identity、`user_cancelled` |
| `Stale` | operation、asset id、closed reason、expected与actual完整correlation |
| `Failed` | operation、asset id或预分配identity、closed reason、结构化domain cause |

`ExpectationState`必须能表达`asset absent`（Import before）、`semantic_media_target`及`baseline | None`，因此同一DTO可证明Relink只改target、Accept只改baseline和failure没有partial state。调用方不得解析英文`message`决定status、recovery、history或revision。

Recheck使用独立observation result union；它不得伪装成`Committed` baseline mutation。

Project document codec另用closed、非mutation结果：

```text
ProjectDocumentCodecOperation = decode | encode
ProjectDocumentCodecRejectionReason =
    document_context_missing
  | unsupported_path_flavor
  | context_path_flavor_mismatch
  | invalid_uri_kind
  | invalid_document_uri
  | relative_uri_escapes_document_directory
  | opaque_baseline_conflict
  | semantic_target_invalid
  | target_not_representable
  | document_invalid
```

| codec member | required结构化字段 | forbidden字段 |
| --- | --- | --- |
| `DecodedProject` | source context correlation、schema、exact Core Project、semantic snapshot | target bytes、publication receipt |
| `EncodedProjectDocument` | target context correlation、schema、input semantic snapshot correlation、规范document value/bytes | replacement Project、history/revision变化 |
| `ProjectDocumentCodecRejected` | operation、closed reason、exact JSON/Core field path、context correlation（若已提供） | partial Project、partial document bytes、publication intent |

context缺失、编码拒绝与成功因此可由DTO机械区分。codec结果不是editing result；`EncodedProjectDocument`只允许进入后继publication plan，不能被投影为Project committed。

`unsupported_path_flavor`只表示DTO携带未知flavor enum/value；known cross-host Windows/POSIX、UNC和跨drive不得使用该code。legacy locator无法安全解释但仍满足历史非空字符串grammar时返回成功`DecodedProject`并包含opaque target，不得错误返回`invalid_document_uri`。

## 11. History、dirty、revision与Undo/Redo

- Import、Replace、Accept或Relink成功且Project语义实际变化时，恰好形成一个Project history entry，Project revision恰好`+1`。
- 同一次commit原子交换Project、history/cursor、完整semantic snapshot、dirty及published projection；观察者看不到一半状态。
- dirty仍为完整target-independent current Project semantics与saved baseline比较；expected baseline及semantic media target都属于比较输入，target-specific JSON URI/document bytes不属于。
- `NO_OP`、rejected、cancelled、stale、failed与Recheck均不新增entry、不截断redo、不推进Project revision。
- prepare或final commit gate发现stale时，published Project、history、cursor、redo branch、dirty及Project revision全部保持。
- Undo恢复entry记录的exact before state；Redo恢复exact after state。二者禁止stat、probe、读取磁盘或重新计算signature。
- Undo首次Accept通常把baseline恢复为`None`并重新得到unverified；Redo即使磁盘已变化也只恢复旧accepted signature，随后fresh比较应得到changed。
- successful undo/redo每次各推进Project revision恰好一次；no-op/failure不推进。

## 12. Save、Open与工程位置

### 12.1 Open

Open接收source project path/context和document bytes：

```text
legacy locator或v0.4 tagged URI
    -> Core reader + source document context
    -> target-independent Core local/opaque SemanticMediaTarget
```

- legacy relative locator只相对source document directory解析，允许历史`..`越界；v0.4 `project_relative`禁止`.`/`..`。cwd均不参与。
- reader只做JSON、path和Core领域构造，不访问媒体内容、不生成observation、不自建expected baseline。
- v0.1–v0.3 legacy无baseline仍恢复为`None`并在后续观察中成为unverified。
- 已知本地grammar跨宿主纯词法解析；不能解释的历史非空locator恢复为opaque target，不因unsupported scheme、offline或decode失败拒绝Open。
- decode成功后创建fresh ProjectSession、空history、`project_revision=0`，semantic snapshot成为saved baseline且Project clean。
- context缺失、unknown flavor导致relative无法解析，或document自身malformed时在Project publication前typed拒绝；不暴露半Project。

### 12.2 Save与Save As编码

Save和Save As都从同一exact Core Project出发：

```text
Core local/opaque SemanticMediaTarget
    -> Core writer + target document context
    -> JSON project-relative/absolute-local/opaque-legacy tagged URI
    -> target-specific canonical document bytes
```

- 普通Save使用当前exact project path作为target context；相同Project/context产生稳定规范bytes。
- Save As使用候选target project path作为target context重新编码全部Asset URI，但不替换、clone或mutate Core Project。
- target在新工程目录内时编码relative；旧媒体没有随单独Save As移动，因而移到其他目录的Save As通常编码absolute-local。
- 工程外local target始终编码canonical absolute `file:` URI；opaque target逐值保留，不尝试转成本地path。
- 不复制、移动、重命名或打包媒体；Copy/Package Media仍是独立未来动作。
- expected baseline继续只保存signature；不保存URI、source base或target base。

### 12.3 Save As语义与目录移动

| 场景 | JSON URI结果 | Core semantic target | Project/history/revision | 运行时结果 |
| --- | --- | --- | --- | --- |
| 同路径普通Save | 与相同输入的既有规范编码逐byte稳定 | 不变 | 不变 | saved baseline按既有Save规则刷新 |
| Save As到同一目录 | 按新文件所在同一directory规范重编码，通常不变 | 不变 | 不变 | path/source及相关session层projection更新 |
| Save As到子目录/其他目录 | 新目录内目标用relative；其余目标用absolute-local | 每Asset逐值不变 | 不加history，`project_revision`不推进 | resolved physical target逐项保持 |
| Save As到其他Windows drive | 不能安全relative，必须absolute-local | 不变 | 不变 | 不生成跨drive `..`或silent retarget |
| 任意Save/Save As包含opaque target | exact `opaque_legacy` locator逐值保持 | 不变 | 不变 | Project可保存；消费继续typed unsupported，绝不I/O猜测 |
| 整体移动project文件及其相对media目录后再Open | 原relative bytes相对新document directory解析 | 新session恢复为随目录移动后的absolute semantic target | fresh session revision从0开始 | relative媒体跟随整体目录移动 |
| 只移动project文件后Open | relative bytes相对新位置解析；absolute保持 | 由document bytes和新source context唯一恢复 | fresh session | 结果可解释，可能missing/changed，但不按cwd猜测或自接受 |

“整体移动”是外部文件系统操作后重新Open，不是对已打开Project执行隐式mutation。Save As则是应用内对同一semantic Project产生另一份target-specific文档，两者不能混为同一事件。

### 12.4 Publication边界与revision

| 阶段/结果 | external target | Core Project/history/project revision | path/source/saved baseline | session/tab/workspace revision |
| --- | --- | --- | --- | --- |
| codec rejected | 未触碰 | 全不变 | 全不变 | 仅既有owner可因真实typed error observation按其Contract推进 |
| publication前cancel/stale/failure | 未触碰，旧可靠文件不变 | 全不变 | 全不变 | 按既有operation/error owner规则 |
| publication `NOT_PUBLISHED` | 未改变可靠target | 全不变 | 全不变 | 按既有operation result规则 |
| publication `PUBLISHED`且receipt/identity验证成功 | target bytes已发布 | Project/history/`project_revision`不变 | 原子更新path/source与target-independent saved semantic baseline，dirty重算 | 按既有Contract推进实际变化的session/tab/workspace revision |
| `PUBLISHED`后receipt矛盾或`OUTCOME_UNKNOWN` | 不得声称旧文件未变 | Project不得被伪装回滚或重复发布 | 进入既有Workspace invariant/quarantine流程 | 完全沿用既有Contract，不由本文另建状态 |

writer/codec及所有final stale guard必须在external publication前完成。只有可靠`PUBLISHED` receipt之后，Workspace协调其canonical claim与exact ProjectSession的path/source/saved-baseline pointer swap；这不是Project mutation，也不创建history或推进`project_revision`。

## 13. Consumer只读与cutover硬门

- future `movix.preflight`只能消费`ExpectedAssetMediaBaselineView | None`、current observation与pure comparison。
- Preview/Export不得把job-start observation、resolver结果、decode成功或同路径文件当作accepted baseline。
- preflight result不得调用Accept、Relink、Replace、Import或Project commit。
- baseline持久实现、legacy显式unverified、至少一个Accept Current Media恢复入口、统一history/Undo/Redo和stale原子测试全部通过前，Preview/Export不得cutover。
- cutover必须删除旧resolver的自接受或双判定路线；不得保留fallback、双schema或第二baseline owner。

### 13.1 当前v0.3到未来v0.4的owner cutover/supersession

下表只设计后继同步范围，不修改或否定这些文档描述的当前事实：

| 边界 | 当前v0.3/已Accepted事实 | 未来v0.4目标 | 原子cutover与supersession要求 |
| --- | --- | --- | --- |
| Core Project/semantic snapshot | `Asset.uri: str`原样属于Project与snapshot | Core-owned local/opaque semantic target；target-specific URI不进snapshot | Core model、snapshot、migration与全部构造调用方同批切换，不保留shadow `uri` semantic owner |
| Project JSON | v0.3唯一writer；v0.1/v0.2显式迁移；uri历史grammar为非空字符串 | v0.4唯一writer、tagged canonical grammar；v0.1–v0.3使用独立legacy reader grammar | v0.4 writer切入后不再写v0.3；v0.3只保留legacy read/migrate，不设writer selector或closest-schema fallback |
| Simple Plan Compiler | 当前`assets[].uri`是必填字符串并直接传入当前Core Asset API | 保持`assets[].uri`必填且不增加`uri_kind`/baseline；用显式`ProjectDocumentContext`调用唯一Core legacy locator API；新Project拒绝opaque | `002F1/002F2 = Accepted`；`002G`前置context、closed rejection和测试向量已锁定；compiler不得导入Core私有模块或建立第二parser |
| Program Semantic Evaluation | 当前`ProgramSourceDependency.uri`携带Project字符串 | dependency/location projection消费Core target identity或closed local/opaque view | 后继必须同步Program Contract/DTO/向量；不能让Program复制legacy parser或把opaque当local URI |
| Program Consumer Preflight | Accepted候选`MediaUriKind`只有relative/absolute，source-context投影由ProjectSession发行 | local evidence沿用两种可消费kind；opaque形成独立typed unsupported locator evidence | 实施前先同步Accepted Contract；common comparator仍唯一，opaque不得被归入missing/changed或通过message识别 |
| Export revision/plan | 当前`SourceRevisionRequest.uri`、`SourceRevisionContext`及backend `_resolve_media_path`解析字符串；job-private execution baseline保留 | plan/observer接收Core-issued local target/location evidence；opaque在backend前typed blocked | 同批删除/停止调用Export URI resolver与host `Path/urlsplit`猜测；job execution baseline仍只证明任务期间变化，不成为Project baseline |
| Preview/Qt旧resolver | 当前decoder adapter按project directory解析URI | 消费同一Core-issued local target；opaque在decoder前typed blocked | 与产品consumer cutover同批删除/停止调用Preview独立URI resolver，不保留Qt fallback |
| media observation/comparison | 尚无共同expected baseline observer/comparator | `movix.media`只对local target I/O；opaque机械返回unsupported；比较仍纯值 | media不解析Project JSON、不写target/baseline；Preview/Export只能消费同一结果 |

过渡批不得出现以下任一状态：Core target与`Asset.uri`双写、v0.3/v0.4双writer、Program/Preview/Export各自保留可达resolver、opaque由consumer临时转path，compiler对Simple Plan使用opaque fallback或隐式cwd/context fallback，或失败后回退旧URI路线。稳定分支的每个可合并、可发布检查点必须只有一条完整产品路径；无法原子完成时必须在专用`integration/*`分支继续拆分验证。该分支可以在聚焦测试和归属审计通过后保存集成中checkpoint commit，但必须明确标记不得合并或发布、登记预期失败和剩余调用方，并继续禁止双owner、双writer、兼容字段、fallback或第二产品路径。只有本节全部cutover条件及最终集成门通过后，才能整理或squash并合入稳定分支。

## 14. Save As与001C关闭记录

原`U-001`已关闭，采用的唯一模型为：

```text
Open(source project path):
JSON URI -> Core codec(source context) -> Core semantic media target

Save/Save As(target project path):
Core semantic media target -> Core codec(target context) -> JSON URI/document bytes
```

该决定同时保留`OPEN-050`和既有Save As revision规则：Save As保持每个semantic target，不复制/移动媒体；只重编码target-specific document bytes，不改变Project semantic snapshot、history、dirty输入或`project_revision`。Workspace只提供context和协调publication，不持久拥有媒体位置。整体移动工程目录后，原relative document encoding在新source context中自然恢复随目录移动的目标。

001C在此基础上固定：legacy non-empty locator grammar与v0.4 tagged canonical grammar分离；known local grammar跨宿主纯词法解析；不能安全解释的legacy locator成为Core-owned opaque target并可无损写入v0.4；Project locator resolver在未来只属于Core格式边界，consumer旧resolver按§13.1原子supersede。

001C战略复审已接受上述设计且未发现新的设计未决问题。002A–002C/002C1已实现私有 locator foundation 并通过复审；该实现不进入`movix.core`公共导出、API Map、Project/schema或产品路径，不表示Asset baseline、semantic snapshot、v0.4 reader/writer、editing、media comparison、consumer preflight或cutover完成。

## 15. 后继测试向量

### 15.1 Core与JSON

1. v0.4 `null` baseline round trip保持exact字段顺序；运行时投影unverified。
2. 单video、单audio、A/V、多stream及nullable fact signature round trip逐值相等。
3. v0.3/v0.2/v0.1读取均得到每Asset `None`，不执行media I/O。
4. malformed、unknown field、unknown signature kind、duplicate index、乱序stream及conditional字段错误逐path拒绝整个Project。
5. semantic snapshot对semantic target或baseline任一字段变化敏感；不包含document context、JSON URI、document bytes或current observation。
6. 当前writer在cutover前仍只写v0.3；后继原子cutover后只写v0.4，无selector或双writer。
7. source/target context缺失、unknown path flavor、flavor mismatch、v0.4 relative越界及不可编码target分别返回closed codec reason且无partial Project/document。
8. Windows/POSIX、relative/absolute-local组合100%覆盖；同一输入在Windows/POSIX宿主得到相同target/bytes，known cross-host flavor绝不返回`unsupported_path_flavor`。
9. legacy `file:///C:/...`、`file://server/share/...`、`file:///posix/...`、raw drive/UNC/POSIX absolute path分别得到exact local target。
10. legacy relative与`../`按source context纯词法解析；外部目标由v0.4 writer转canonical absolute `file:` URI且不生成`..`。
11. legacy未知scheme、不能解释的`file:`及其他历史非空locator得到opaque target；Open/semantic snapshot/v0.4 `opaque_legacy` round trip exact，不调用media backend。
12. v0.4 local reader拒绝raw absolute path、kind/value矛盾和relative `..`且不回退legacy；同一source context下writer产生`project_relative`的target不得以`absolute_local`读取，document directory及其祖先/root等不能形成非空relative的target仍按writer exact pair接受；UNC server大小写等价`localhost`返回`target_not_representable`；v0.4 opaque + baseline矛盾拒绝。

### 15.2 media纯比较

1. no baseline + perfect observation仍为unverified。
2. 全字段相等为match；每个signature字段单独变化形成对应typed mismatch。
3. physical stream reorder在规范化前拒绝；set增删与stream fact变化可区分。
4. URI、kind、resolved key任一变化产生location mismatch。
5. signature相等不产生“密码学相同”声明。

### 15.3 mutation/history

1. Import/Replace/Accept/Relink各自成功一个entry、一次Project revision推进并按完整snapshot计算dirty。
2. Accept只改baseline；不改Clip、Timeline、Track或A/V link。
3. Relink有/无baseline分别证明baseline exact保持或仍为`None`。
4. Relink revision mismatch拒绝且semantic target/baseline/history/dirty全不变。
5. 每个动作的no-op/rejected/cancelled/stale/failed结果均有typed status/reason，不解析message。
6. Undo/Redo exact before/after且media I/O调用数为0。
7. prepare后Project revision、source context或observation变化时final commit stale且无partial state。

### 15.4 Save/Open/cutover

1. Save/reopen后未变媒体match；原地替换后changed，不自接受。
2. legacy Open clean但unverified；Recheck不dirty。
3. Preview/Export在baseline缺失时`BLOCKED + MEDIA_UNVERIFIED`。
4. 同目录普通Save和同目录Save As产生稳定规范URI/bytes。
5. Save As到子目录、其他目录及其他Windows drive后，每Asset resolved physical target与Save As前逐项相等；工程内/外media混合分别选择relative/absolute。
6. Save As前后Core Project与semantic snapshot逐值相等，history/cursor/`project_revision`不变；document bytes允许因target context变化而不同。
7. Save As成功按既有Contract更新path/source/saved baseline及实际变化的session/tab/workspace revision；publication前cancel/stale/failure全不变。
8. 整体移动project文件及media目录后relative目标随目录移动；只移动project文件时按新source context得到可解释结果，不使用cwd。
9. codec rejected保证external target未触碰；`PUBLISHED`后矛盾走既有quarantine，不包装为publication前失败。
10. legacy v0.1–v0.3无baseline在所有source context下仍为unverified，不因URI decode成功自接受。
11. local目标不存在、权限拒绝、changed或不可decode时Project Open仍成功；后续observation分别报告typed offline/missing/failed/changed。
12. known foreign-host local target在Open、snapshot和Save中保持local，绝不返回`unsupported_path_flavor`；不能访问时只由observation报告`target_not_addressable_on_host`/offline。
13. opaque target的Preview/Export/preflight在I/O前typed blocked；Relink/Replace到local target后按正常Project mutation恢复，Recheck/Accept不绕过。
14. Save As包含local与opaque混合Asset时，local resolved target逐项相等、opaque locator逐值相等，semantic snapshot/history/`project_revision`不变。
15. cutover扫描证明v0.4产品路径不再调用Program/Preview/Export旧URI resolver，不存在host `Path`猜测、双writer或fallback；v0.3 reader只作为legacy migration入口保留。

### 15.5 Simple Plan locator/context

以下向量属于 `002F1` 的 compiler Contract；实现时必须覆盖 Windows/POSIX flavor，不访问filesystem：

1. `assets[0].uri = "media/camera-a.mp4"`，Windows context `C:/work/demo.movix`：成功，得到 `LocalSemanticMediaTarget(windows, "C:/work/media/camera-a.mp4")`，baseline 为 `None`。
2. `assets[0].uri = "../media/camera-a.mp4"`，POSIX context `/work/project/demo.movix`：成功，得到 `/work/media/camera-a.mp4`；后续 v0.4 writer 必须输出 `absolute_local`，不能输出含 `..` 的 `project_relative`。
3. raw `C:/media/camera-a.mp4`、raw `\\server\share\camera-a.mp4`、raw `/media/camera-a.mp4`：分别按 Windows drive、Windows UNC、POSIX absolute grammar成功得到 local target，与宿主平台无关。
4. `file:///C:/media/camera-a.mp4`、`file://server/share/camera-a.mp4`、`file:///media/camera-a.mp4`：按合法 `file:` grammar成功得到 local target。
5. `s3://bucket/camera-a.mp4`、`http://host/camera-a.mp4` 或其他 unknown scheme：Core 返回 opaque，Simple Plan compiler 以 `CoreError(INVALID_ASSET)`、path `assets[0].uri`、`details["locator_reason"] == "unsupported_locator"` 拒绝。
6. 不能安全解释的 `file:`、drive-relative `C:camera-a.mp4`、含NUL或其他 opaque locator：同样使用 `unsupported_locator`；不得访问filesystem或fallback到opaque。
7. 缺失、非字符串或空 `uri`：以 `INVALID_ASSET`、准确 field path 和 `locator_invalid` structured reason 拒绝。
8. 缺少 `project_document_context` 或传入错误 Python 类型：public API `TypeError`；不伪装为 `INVALID_ASSET`。
9. context 的 flavor/path不一致、非规范absolute document path或其他context值错误：以 `INVALID_ASSET`、path `assets[0].uri`、`context_invalid` structured reason 拒绝整个Plan。
10. Simple Plan 输入不含 `uri_kind`、`expected_media_baseline`；编译结果 baseline固定为 `None`，不得从metadata或其他字段影射baseline。
11. Save As使用另一个 document context 后，Core semantic target逐值不变，仅target-specific document bytes可能改变；compiler不重新执行、不改变snapshot/history/dirty或Project revision。

## 16. 后继拆分建议（不构成授权）

严格按已接受Program Consumer Preflight顺序继续拆分，每批仍需独立授权：

1. `REPAIR-DESIGN-SIMPLE-PLAN-MEDIA-CONTEXT-002F1`与`REPAIR-AND-CLOSEOUT-SIMPLE-PLAN-MEDIA-CONTEXT-002F2`已Accepted；下一批为`IMPL-EXPECTED-MEDIA-CORE-ASSET-TARGET-002G`。002G尚未开始，不得把其实现或Asset/schema切换写成当前状态。
2. Core local/opaque semantic target、baseline槽位、target-independent semantic snapshot与v0.4 context-aware reader/writer原子cutover。
3. editing closed change与exact ProjectSession commit/history/dirty/revision。
4. Import、Replace、Accept Current Media、Relink产品operation接线。
5. media observation、signature adapter、resolved key、Recheck与pure comparison；Recheck只属于media observation/comparison任务，不属于editing任务。
6. `movix.preflight` package及Preview/Export adapters。
7. 明确恢复入口、旧resolver删除扫描、consumer原子cutover与产品验收。

每一步都不得把下一步未实现能力登记为当前公共API或阶段完成事实。

## 17. Accepted设计边界

`REVIEW-DESIGN-PROGRAM-EXPECTED-MEDIA-BASELINE-CONTRACT-001C = Accepted`确认以下设计检查已经闭合：

- `DEC-EXPECTED-MEDIA-SAVE-AS-001`的semantic target/context-aware codec模型反向检查通过；
- Core local/opaque owner、legacy/v0.4独立grammar、host-independent parser、v0.4候选shape、signature/location分层和五类动作矩阵无冲突；
- mutation与codec DTO能机械表达全部结果，history/revision/dirty与Undo/Redo状态矩阵闭合；
- semantic snapshot、target-specific document bytes、saved baseline和publication receipt边界不混淆；
- §13.1的Program Consumer、Export、Project JSON和旧resolver supersession范围可原子实施且没有双owner窗口；
- Product、Accepted Architecture/ADR、Project JSON与Unified History反向检查通过；
- 以上接受结论属于001C设计；002A–002C/002C1只完成私有 locator foundation，不连带授权公共API、Asset/schema、package或cutover。002F1/002F2只关闭 Simple Plan context 设计门，不表示002G、Asset槽位、v0.4、公共API或Media场景已实现；后续每个顺序仍按§16独立授权。
