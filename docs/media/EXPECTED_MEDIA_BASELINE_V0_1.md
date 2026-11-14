# Expected Media Baseline Contract v0.1

## 1. 状态与授权边界

- 契约版本：`movix.expected_media_baseline.v0.1`。
- 上游历史设计状态：`REVIEW-DESIGN-PROGRAM-EXPECTED-MEDIA-BASELINE-CONTRACT-001C = Accepted`；其legacy/opaque、unverified-blocking与Accept Current Media部分仅作历史记录，已由§18 reset supersede。
- 当前设计状态：**`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。** §18–§20是当前唯一规范路线。
- 当前代码事实：001A已删除Core/Project JSON/Simple Plan中的v0.1-v0.3 reader/migration、opaque compatibility与旧locator入口；001C2已删除app layer的Accept Current Media、unverified-blocking、legacy/opaque路线，并将app storage/Open切到v0.4-only；001C3完成Qt Preview/Export的唯一owner batch-only runtime接线；当前 Media Panel 已提供按标签的Asset观察、Recheck、Strict Relink、Strict Replace与Strict Stream Reselect review；后三类mutation均通过唯一MediaObservationOwner、WorkspaceCommandRouter、ProjectSession与editing transaction接入。当前 Stream Reselect 聚焦自动回归覆盖已有baseline changed拒绝、Replace引导和原expected baseline逐值保留（含`None`）；正式 Windows console GUI 仍为`DEFERRED`；001D4正式`movix`入口人工复验属于历史v0.4-only Media cutover范围，不能替代本次GUI证据。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；`integration/expected-media-v04`尚未合并或发布。本记录不扩写为Expected Media或完整Media产品已完成。
- 当前集成状态：正式产品路线保留Open、Preview、Export、Media Import Review、Strict Media Relink Review、Strict Media Replace Review与Strict Stream Reselect Review，Preview/Export/Relink/Replace/Reselect各自在启动或提交前取得fresh observation。当前Media Panel按标签隔离并提供选中项Recheck、changed状态Replace、所有既有且非checking状态的Reselect与严格候选检查；Replace/Reselect自动回归覆盖原子提交、保存重开、Undo/Redo与派生观察刷新，其中Reselect对已有baseline changed只拒绝并引导独立Replace，成功时保留原baseline。正式`movix`物理窗口的Strict Relink/Replace/Reselect人工验收仍为`DEFERRED`，不由历史v0.4-only Media cutover人工证据替代；完整Media Panel仍未完成。
- 决策状态：`DEC-EXPECTED-MEDIA-SAVE-AS-001 = Confirmed`；当前只保留v0.4 local semantic target、唯一writer/reader与consumer原子cutover。legacy URI grammar、旧resolver和migration文字只解释历史过程，不覆盖§18当前事实。

上位真实来源：

- [Media Asset Management Requirements](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)：`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`、`MA-SC-042`–`MA-SC-044`、`MA-SC-048`–`MA-SC-050`；
- [Program Consumer Preflight / Adapters](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)：expected baseline、observation、comparison与consumer只读边界；
- [Project Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)：唯一Project history、dirty、revision、Undo/Redo与ProjectSession commit；
- [Project JSON v0.4](../formats/PROJECT_JSON_V0_4.md)：当前closed schema、v0.4-only reader/writer与唯一writer策略；v0.1-v0.3 runtime reader/migration已删除；
- [Sequence / Program Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)及[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)：长期owner与依赖方向。

下游`PM-REQ-073`–`PM-REQ-083`与`EDL-REQ-024`–`EDL-REQ-033`现在只消费本文实现形成的Program、preflight与semantic target证据；本批完整自动门及正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`但尚未合并或发布。本证据仍不代表完整Product完成或后续独立Media产品入口已经实现。

## 2. 目标与非目标

### 2.1 目标

1. 让Project以可空expected baseline持久保存跨请求变化比较所需的轻量证据。
2. 在重开Project后，以持久expected baseline和fresh current observation区分`match`、`changed`与`unverified`。
3. 固定当前Project JSON v0.4 closed shape、规范顺序和唯一reader/writer；v0.1-v0.3只作历史回看。
4. 固定当前Open、Preview与Export的fresh observation admission和consumer只读边界；正式 Media Import、Strict Relink、Strict Replace 与 Strict Stream Reselect 已接入各自独立 Project mutation 实现路径，完整Media Panel仍是后续Product缺口。
5. 固定Undo/Redo、stale、cancel、failure与owner revision边界，不在preflight中执行Project mutation。
6. 给当前Core、editing/ProjectSession、media observation/comparison及consumer preflight提供机械测试向量。
7. 分离target-independent Core semantic media target与target-specific Project JSON URI编码，使Save As保持物理目标但不改变Project语义。
8. 将产品格式收敛为v0.4-only local semantic target，删除legacy/opaque兼容路线并固定consumer原子cutover。

白话含义是：Project记住的是“用户当时接受的文件证据”，不是“这次刚看到的文件”。观察磁盘不能顺手改写这份记忆。

### 2.2 非目标

- 完整内容哈希、密码学同一性、媒体指纹、proxy或cache identity。
- 当前文件observation、probe I/O、decode状态或thumbnail持久化。
- `movix.preflight` DTO/实现、Preview/Export最终policy或cutover。
- Qt命令、dialog、Recovery UI、Source Monitor或产品文案。
- 多URI mirror、网络媒体、cloud locator、package/copy media。
- 修改当前`movix.project.v0.4`、公共API或任何生产代码；v0.1-v0.3只作为历史格式回看。

## 3. Owner、依赖与单一真相

| 责任 | 唯一owner | 可以做 | 禁止做 |
| --- | --- | --- | --- |
| semantic media target及expected baseline持久值 | `movix.core.Project` | 校验、复制、target-independent semantic snapshot | probe磁盘、依赖media/preflight/app、保存document base |
| Project JSON URI decode/encode | `movix.core`格式边界 | 消费调用方提供的source/target document context，构造/编码v0.4 Core local semantic target | 依赖app/Workspace、持久拥有context、执行runtime migration、修改Project |
| Simple Plan v0.1 locator编译 | `movix.compiler`，只依赖Core最终公开纯API | 接收显式`ProjectDocumentContext`，调用唯一strict local codec，将可解释输入编译为local semantic target；unsupported locator在Project生成前typed拒绝 | 读取filesystem、probe媒体、建立baseline、导入Core私有模块、把Simple Plan URI写成Asset位置字段 |
| 当前物理observation、signature采集、纯比较 | `movix.media` | I/O后冻结值；按本文字段逐值比较 | 写Project、history、dirty或revision |
| closed baseline change与pure prepare | `movix.editing` | 产生exact before/after候选 | I/O、发布Project、单独提交 |
| Project/history/dirty/revision原子提交 | exact per-tab `ProjectSession` | final stale gate及一次published swap | Workspace、media或preflight代为提交 |
| path registry、document context提供与Save As外层协调 | `Workspace` | canonical claim/reservation；把source/target document context作为纯输入交给Core codec | 拥有媒体位置、baseline、codec或第二份semantic target |
| Program消费判定 | `movix.preflight` | 只读消费冻结证据 | 接受媒体、Relink、Replace或写回baseline |

依赖方向固定为：

```text
movix.core            <- movix.editing
movix.core public API <- movix.media comparison input
core + media values   -> future movix.preflight
ProjectSession        -> core + editing + media public boundaries
```

`movix.core`不得依赖`movix.media`；因此Core持久类型必须只由Core值、标准库值和本文closed enum组成。media adapter负责在Core持久值与未来`ExpectedAssetMediaBaselineView`之间无损投影，不建立第二owner。

Project locator codec的唯一owner是`movix.core`格式边界：它只在v0.4 Open/Save codec中解释canonical JSON grammar并产生/消费Core local semantic target。Workspace、ProjectSession、Program、media、Preview、Export和Qt均不得再次解析JSON locator，也不存在runtime legacy reader/migration。media把已形成的local target交给宿主I/O backend属于访问适配，不是第二locator resolver；known foreign-host flavor若当前backend不可寻址，只能返回typed运行时不可用结果，不能回头重解析字符串。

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

### 4.2 semantic target、document URI与signature分层（历史设计记录，非当前规范）

本小节及其旧union/opaque说明只保留历史设计依据，当前唯一产品语义见§18.1–§18.4；不得据此恢复legacy reader、opaque target或第二条Project路径。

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
channel_count
```

signature是保守的轻量变化证据：`match`只表示按`signature_kind`版本化字段未发现差异；不得对用户、日志或下游宣称密码学内容相同、bit-identical或不可碰撞。

## 5. Semantic target、legacy reader与v0.4 writer grammar（历史设计记录，非当前规范）

本章保留迁移前的跨宿主locator设计和候选命名，全部属于历史审计，不是当前运行规则。当前唯一规则见§18；当前代码仅保留v0.4-only reader/writer与strict local codec。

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

## 6. 未来Project JSON候选（历史设计记录，非当前规范）

本章只记录v0.4 cutover前的候选schema与实现前置，不能作为当前Project JSON行为、reader/migration入口或公共API来源。当前唯一Project JSON路径见§18.2。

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
channel_count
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
        "sample_rate": null,
        "channel_count": null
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
        "sample_rate": 48000,
        "channel_count": 2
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
- `file_identity`为`null`或非空字符串；它是observer提供的opaque平台identity，不由Core解析。该字符串只有唯一生产owner：`movix.media.media_file_identity(stat_result)` 把平台 `stat` 的 device/inode 转成同一身份（平台不提供整数时为`null`，零值仍是真实身份），observation、采样、runtime decode source、Export revision复核与导入review全部经它读取；`movix.media.media_file_revision_changed(before, after)` 是同一 owner 的 stat 事实比较（非普通文件、size、mtime 或 identity 变化）。`movix.media.proxy` 与发布目标各自同名的派生时间戳/路径身份是不同语义，不属于该 owner。
- `size_bytes`为非`bool`非负整数；`modified_time_ns`为非`bool`整数。
- `physical_streams`至少一项，包含该次被接受observation的完整受支持物理stream集合，按`container_stream_index`严格升序且index唯一。
- `container_stream_index`为非负整数；`format_stream_id`为整数或`null`；`kind`只为`video`或`audio`。
- rational使用约分后的正`numerator`与正`denominator`；Time复用Core `{value, timescale}`，`timescale`为正整数。
- nullable timing字段缺失事实必须写`null`，不得省略；后续preflight可据此形成typed missing issue。
- video要求`frame_rate_mode`非空；仅`constant`时`frame_rate`非空。video的display transform与正coded dimensions/PAR必须成组存在；`sample_rate`必须为`null`。持久baseline中的video PAR始终为正有理数：容器未声明sample aspect ratio时由observation owner按[MEDIA_PROBE_IMPORT §4.5](MEDIA_PROBE_IMPORT_V0_1.md)规范为显式`1/1`，不是缺失事实。
- audio要求正`sample_rate`；`channel_count`必填但可为显式`null`：正整数表示观察到的声道数（物理媒体事实，不进入Program mix intent），`null`表示未知；全部video-only字段（含`channel_count`）必须为`null`。
- 所有object closed；未知字段、重复JSON key、错误类型、非法组合或未知enum均拒绝整个Project，不把坏baseline降级为`null`。

## 7. Legacy、malformed与future输入（历史设计记录，非当前规范）

本章只用于回看旧输入矩阵。v0.1–v0.3 runtime reader/migration、opaque compatibility与旧Open语义均已删除；当前唯一输入规则见§18.2。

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

## 8. Observation与比较（历史设计记录，当前纯比较边界以§18为准）

本章保留早期observation/comparison设计向量；其中legacy/opaque和旧恢复语义不构成当前规范。当前唯一Media admission、owner与revision规则见§18.3–§18.6。

1. media observer接收exact Asset semantic target、ProjectSession-issued source context/location projection和correlation；不得从JSON bytes或cwd另解一份位置。
2. local target才允许执行I/O并冻结observation；opaque target不调用backend，机械形成typed unsupported/unresolved outcome且保持unverified。
3. known但foreign-host的local target仍是合法local target；若backend不能寻址，必须在I/O前或打开阶段返回typed `target_not_addressable_on_host`/offline outcome，不得使用`unsupported_path_flavor`、不得使Project Open失败。
4. 每次completed fresh observation可以推进media observation owner自己的revision；不推进Project/history/dirty。
5. 无baseline时只可得到`MediaBaselineUnverified`，即使当前文件可打开且所有stream事实完整。
6. 有baseline且location、file identity、size、mtime及全部physical stream字段逐值相等时得到`MediaBaselineMatch`。
7. 其他差异得到非空、按enum声明顺序去重的`MediaBaselineChanged`；至少区分content identity、file revision、stream set、stream fact和location expectation。
8. `file_identity=None`与`None`相等；`None`与非`None`不等。不得忽略缺失identity后只比较文件名。
9. observation失败、missing、offline、unknown、foreign-host unavailable或unsupported locator不是`match`/`changed`的替代值；consumer按typed outcome处理。

### 8.1 异步 observation owner 与 FULL_SCAN evidence

真实 Accept Current Media 只通过`MediaObservationOwner`取得`FULL_SCAN` evidence；Qt不直接调用`probe_local_media()`或`observe_media_target()`。owner由Workspace唯一创建并在Workspace关闭时关闭，使用固定上限的worker执行物理观察。

- `MediaObservationWorkKey`只由semantic target、resolved physical location key和`FULL_SCAN`组成，不包含Asset、tab、session、runtime或correlation。
- `MediaObservationScope`只保存opaque的tab/session/runtime/runtime-generation、Project identity/revision和source-context identity/revision；字段不持有Project、Qt、PyAV或其他可变对象。每次`MediaObservationRequest`都有独立`MediaObservationSubscription`，其subscription identity与work identity分离；request中的source-context revision必须与scope一致。
- exact physical request共享一次FULL_SCAN；取消一个subscription只发布该subscription的`CANCELLED`，仍有其他subscriber时worker继续，最后一个subscriber离开才取消worker。
- delivery是immutable typed DTO，发布`evidence_id`、`evidence_set_id`和owner `revision`。同一物理work的subscriber共享同一evidence identity/set/revision，但保留各自asset和scope correlation。
- 不同物理work的delivery可以拥有不同的`evidence_set_id/revision`；这些值是work-level provenance，不能被强行合并为一个跨work物理set，也不能由consumer request ID、hash或`max(revision)`替代。
- 生命周期闭合为`PENDING`、`READY`、`FAILED`、`CANCELLED`、`STALE`、`CLOSED`。每个生命周期只接受对应的result/failure/evidence组合；cancel、stale、close和late delivery不进入ProjectSession。终态投递后owner释放subscriber continuation，并只保留immutable delivery查询值。
- owner将cooperative cancellation token传入media observation、video/audio decode loop；最后一个subscriber取消或owner关闭后，worker尽快停止，任何late result均被丢弃。worker和continuation异常只记录带traceback的诊断，不转换为用户可见异常。
- `READY`只允许完整FULL_SCAN结果。任何视频stream的cadence仍为`unknown`时返回typed `cadence_evidence_incomplete`；不使用`header_frame_rate_candidates`建立baseline。CFR/VFR分别由`MEDIA_PROBE_IMPORT`的精确presentation PTS规则给出。
- Qt通过queued continuation接收immutable delivery；panel只显示checking、committed或稳定typed reason，不显示DTO repr。Undo/Redo只复用history evidence，不重新probe。
- 2026-11-04 起owner另持有有界in-memory retained observation cache：命中前在worker线程按现有revision模型重新stat校验，命中交付仍异步经过同一接受流程与逐订阅identity；`force_refresh`请求不读缓存也不并入较早扫描。缓存策略、计数与同机基线由[Media Probe / Import §10](MEDIA_PROBE_IMPORT_V0_1.md#10-性能对齐与-retained-observation-cache2026-11-04-交付)拥有，本节不重复字段。

## 9. Mutation状态矩阵（历史设计记录，非当前产品入口）

本章旧Import/Replace/Relink/Accept矩阵只用于审计；当前正式 Media Import、Strict Relink、独立 Strict Replace 与 Strict Stream Reselect 已接入 Review 与 ProjectSession transaction 路径，完整Media Panel仍未实现。已Accepted的Media mutation语义固定于§18.2与§18.5。

`baseline`列只指content/revision signature；`target`列指Core `SemanticMediaTarget`。JSON URI只是Save/Open codec表示，不是mutation字段。

| 动作 | 前置证据 | 成功变化 | no-op | rejected/cancelled/stale/failure |
| --- | --- | --- | --- | --- |
| Import | fresh local target observation、确认stream/binding、exact origin | 创建Asset、local semantic target与baseline；一个Project transaction | 不适用 | 不创建部分Asset/baseline/history；不能Import opaque target |
| Replace | fresh local candidate、影响摘要、全部引用合法、明确确认 | 原子更新必要semantic target、映射后的Stream媒体事实及baseline；保留既有Stream/binding identity；一个Project transaction | exact next Project等于current | 旧target/baseline/Stream/Clip/history完整保持 |
| Accept Current Media | Asset baseline为`None`、fresh observation、strict binding、明确确认 | 只把当次signature写入baseline；一个独立history entry | 不适用 | 已有baseline拒绝并引导Replace；其余无副作用 |
| Relink（有baseline） | candidate严格结构合法，且content/revision/stream与旧baseline exact match，唯一允许差异为location | 只更新semantic target；baseline exact不变；一个Project transaction | 规范target与current相同 | revision不匹配拒绝，不覆盖baseline |
| Relink（无baseline或opaque） | local candidate严格结构合法 | 只更新local semantic target，baseline仍`None`并保持unverified；一个Project transaction | 规范target与current相同 | 不借candidate建立baseline |
| Recheck | exact scope/correlation | 只发布fresh observation/comparison | fresh policy可返回等值observation结果，但仍无Project mutation | cancel/stale/failure均不改Project/history/dirty |

Import、Relink、Replace、Stream Reselect 与移除都**逐值保留** Asset 的工程内组织与用户覆盖（`media_bin_id`、`user_metadata`）：它们只改媒体位置/流/baseline 或 Asset 集合，不会重新分类、改名或清空备注/标签；成功导入的新 Asset 按发起导入的 Media Panel 浏览范围获得默认箱。组织与展示覆盖的持久语义由 [素材箱与素材元数据 Contract](MEDIA_BINS_AND_ASSET_METADATA_V0_1.md) 拥有。

Accept Current Media不是changed媒体的Replace捷径；baseline已经存在时，即使当前signature恰好相等也返回typed rejected，而不是新增history或刷新mtime。
opaque target上的Accept Current Media与Recheck不得调用媒体backend：Accept以`unsupported_locator`拒绝；Recheck返回同一typed unresolved结果。用户只能通过明确Relink/Replace选择可解析local target，成功时仍遵守各自动作的原子/history规则。

## 10. Closed结果DTO要求（历史设计记录，当前结果以§18.4为准）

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

## 11. History、dirty、revision与Undo/Redo（历史设计记录，当前owner以Unified History为准）

- Import、Replace、Accept或Relink成功且Project语义实际变化时，恰好形成一个Project history entry，Project revision恰好`+1`。
- 同一次commit原子交换Project、history/cursor、完整semantic snapshot、dirty及published projection；观察者看不到一半状态。
- dirty仍为完整target-independent current Project semantics与saved baseline比较；expected baseline及semantic media target都属于比较输入，target-specific JSON URI/document bytes不属于。
- `NO_OP`、rejected、cancelled、stale、failed与Recheck均不新增entry、不截断redo、不推进Project revision。
- prepare或final commit gate发现stale时，published Project、history、cursor、redo branch、dirty及Project revision全部保持。
- Undo恢复entry记录的exact before state；Redo恢复exact after state。二者禁止stat、probe、读取磁盘或重新计算signature。
- Undo首次Accept通常把baseline恢复为`None`并重新得到unverified；Redo即使磁盘已变化也只恢复旧accepted signature，随后fresh比较应得到changed。
- successful undo/redo每次各推进Project revision恰好一次；no-op/failure不推进。

## 12. Save、Open与工程位置（历史设计记录，当前Open/Save以§18.2为准）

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

## 13. Consumer只读与cutover硬门（历史实施记录，当前规则以§18为准）

- future `movix.preflight`只能消费`ExpectedAssetMediaBaselineView | None`、current observation与pure comparison。
- Preview/Export不得把job-start observation、resolver结果、decode成功或同路径文件当作accepted baseline。
- preflight result不得调用Accept、Relink、Replace、Import或Project commit。
- baseline持久实现、legacy显式unverified与Accept Current Media恢复入口已由001A–001C2删除；001C3已完成Preview/Export的唯一owner batch-only cutover；001C4删除的旧Import/Replace/Relink mutation/history foundation已由正式 Media Import、Strict Relink 与本次 Strict Replace 的新 owner 边界替代。正式 Import、Relink 与 Replace 已在当前标签 Review 后经 Router/ProjectSession 原子实现并验收自动回归；正式物理窗口验收仍按本任务smoke记录为`DEFERRED`。
- cutover必须删除旧resolver的自接受或双判定路线；不得保留fallback、双schema或第二baseline owner。

### 13.1 v0.3到v0.4的owner cutover/supersession

下表保留cutover设计依据；当前结果是“未来v0.4目标”列已经实施，“当前v0.3”列仅为迁移前历史：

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

## 14. Save As与001C关闭记录（历史实施记录，当前状态以§18为准）

原`U-001`已关闭，采用的唯一模型为：

```text
Open(source project path):
JSON URI -> Core codec(source context) -> Core semantic media target

Save/Save As(target project path):
Core semantic media target -> Core codec(target context) -> JSON URI/document bytes
```

该决定同时保留`OPEN-050`和既有Save As revision规则：Save As保持每个semantic target，不复制/移动媒体；只重编码target-specific document bytes，不改变Project semantic snapshot、history、dirty输入或`project_revision`。Workspace只提供context和协调publication，不持久拥有媒体位置。整体移动工程目录后，原relative document encoding在新source context中自然恢复随目录移动的目标。

001C在此基础上固定：legacy non-empty locator grammar与v0.4 tagged canonical grammar分离；known local grammar跨宿主纯词法解析；不能安全解释的legacy locator成为Core-owned opaque target并可无损写入v0.4；Project locator resolver在未来只属于Core格式边界，consumer旧resolver按§13.1原子supersede。

001C战略复审曾接受上述旧设计。该段只保留迁移前的设计依据；当前代码已由001B/001C1实现唯一`MediaObservationOwner` batch/provenance，001C2删除app层Accept/legacy/opaque链，001C3完成Qt Preview/Export的最终batch consumer接线，后续正式Media Panel observation、Strict Relink与Strict Replace Review已接入，本批删除的轻量路线不再是当前owner。001D1完成当前artifact重建；正式`movix`入口人工复验属于历史v0.4-only Media cutover，本次Strict Relink/Replace自动回归已通过但正式GUI仍为`DEFERRED`。§18继续约束当前Strict Relink与Strict Replace；不得把本轮直接锚点证据扩写为完整Media产品完成声明。

## 15. 后继测试向量（历史实施记录，当前测试oracle以代码和§18为准）

### 15.1 Core与JSON

1. v0.4 `null` baseline round trip保持exact字段顺序；运行时投影unverified。
2. 单video、单audio、A/V、多stream及nullable fact signature round trip逐值相等。
3. v0.3/v0.2/v0.1读取均得到每Asset `None`，不执行media I/O。
4. malformed、unknown field、unknown signature kind、duplicate index、乱序stream及conditional字段错误逐path拒绝整个Project。
5. semantic snapshot对semantic target或baseline任一字段变化敏感；不包含document context、JSON URI、document bytes或current observation。
6. 当前writer只写v0.4；v0.1–v0.3只读迁移，无selector或双writer。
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

## 16. 后继拆分建议（历史记录，不构成当前授权）

严格按已接受Program Consumer Preflight顺序继续拆分，每批仍需独立授权：

1. `REPAIR-DESIGN-SIMPLE-PLAN-MEDIA-CONTEXT-002F1`与`REPAIR-AND-CLOSEOUT-SIMPLE-PLAN-MEDIA-CONTEXT-002F2`已Accepted；下一批为`IMPL-EXPECTED-MEDIA-CORE-ASSET-TARGET-002G`。002G尚未开始，不得把其实现或Asset/schema切换写成当前状态。
2. Core local/opaque semantic target、baseline槽位、target-independent semantic snapshot与v0.4 context-aware reader/writer原子cutover。
3. editing closed change与exact ProjectSession commit/history/dirty/revision。
4. Import、Replace、Accept Current Media、Relink产品operation接线。
5. media observation、signature adapter、resolved key、Recheck与pure comparison；Recheck只属于media observation/comparison任务，不属于editing任务。
6. `movix.preflight` package及Preview/Export adapters。
7. 明确恢复入口、旧resolver删除扫描、consumer原子cutover与产品验收。

每一步都不得把下一步未实现能力登记为当前公共API或阶段完成事实。

## 17. Accepted设计边界（历史设计记录，非当前规范）

`REVIEW-DESIGN-PROGRAM-EXPECTED-MEDIA-BASELINE-CONTRACT-001C = Accepted`确认以下设计检查已经闭合：

- `DEC-EXPECTED-MEDIA-SAVE-AS-001`的semantic target/context-aware codec模型反向检查通过；
- Core local/opaque owner、legacy/v0.4独立grammar、host-independent parser、v0.4候选shape、signature/location分层和五类动作矩阵无冲突；
- mutation与codec DTO能机械表达全部结果，history/revision/dirty与Undo/Redo状态矩阵闭合；
- semantic snapshot、target-specific document bytes、saved baseline和publication receipt边界不混淆；
- §13.1的Program Consumer、Export、Project JSON和旧resolver supersession范围可原子实施且没有双owner窗口；
- Product、Accepted Architecture/ADR、Project JSON与Unified History反向检查通过；
- 以上接受结论属于001C设计；002A–002C/002C1只完成私有 locator foundation，不连带授权公共API、Asset/schema、package或cutover。002F1/002F2只关闭 Simple Plan context 设计门，不表示002G、Asset槽位、v0.4、公共API或Media场景已实现；后续每个顺序仍按§16独立授权。

## 18. v0.4-only Media Admission reset（Accepted）

### 18.1 Supersession与唯一解释顺序

本节由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001`接受，并显式supersede本文中以下旧决定：

- §2.1第4、8项及§4.2、§5.1–§5.4、§7中关于legacy/opaque兼容路线的决定；
- §9的Accept Current Media行，§10的`accept_current` operation与Accept专用reason/DTO，§11的Accept Undo/Redo语义；
- §12.1的v0.1-v0.3 Open、§12.2–§12.3的opaque round-trip，§13把Accept恢复入口作为cutover硬前置的决定；
- §13.1、§14、§15、§16、§17中继续保留legacy reader/migration、opaque compatibility target、unverified blocking、Accept产品入口或“002T已完成”的部分。

旧段落只保留历史设计与已有代码来源解释。出现冲突时，按“§18 -> Project JSON v0.4 -> Program Consumer Preflight reset段 -> 其他历史段”解释；不得组合新旧规则形成双reader、双owner、fallback或第二产品路径。

### 18.2 最终产品边界

1. `movix.project.v0.4`是唯一产品Project格式。v0.1-v0.3是首次正式发布前开发artifact，不登记真实外部数据、用户、集成、支持期或退出条件，因此不保留runtime reader、migration、公共入口或测试oracle。
2. v0.4 Asset只持有local semantic target和`ExpectedMediaBaseline | None`。`OpaqueLegacyMediaTarget`、`opaque_legacy`、legacy locator decoder及其兼容字段均不属于当前代码；Simple Plan使用唯一strict local codec，unsupported locator在Project产生前typed拒绝。
3. `baseline=None`只表示没有持久的跨请求/跨重开变化比较基准，运行时状态必须是`unverified`且不得显示`match`。它不是Source、Add、Program Preview或Export的独立阻塞条件。
4. fresh完整observation、严格binding、全部required stream facts、decode/capability及consumer专属policy满足时，本次消费可以READY。该observation只进入immutable request evidence，不进入Project、JSON、history、dirty或Project revision。
5. `OPEN-051-R`/`OPEN-053-R`已Accepted以下Media mutation行为；当前正式 Media Import 已实现确认集合原子提交与baseline建立，严格 Relink 已通过 Media Panel 的候选检查、唯一 `WorkspaceCommandRouter` 与 `ProjectSession` transaction 接入，Strict Replace 使用候选媒体的fresh完整证据原子替换同一Asset的target、映射Stream媒体事实与baseline并保持既有identity与引用合法性，Strict Stream Reselect 使用当前Asset全部受支持物理Stream的fresh完整证据、用户明确映射和confirmed set原子更新binding/媒体事实；已有baseline且fresh comparison为`MediaBaselineChanged`时必须拒绝Reselect并引导独立Strict Replace，成功Reselect逐值保留原expected baseline（原值为`None`仍为`None`）。所有mutation只经过每标签唯一`ProjectSession`与`movix.editing` history边界；成功恰有一个history entry并按既有Contract推进Project revision，failure/cancel/stale保持Project、history、dirty和revision不变，Undo/Redo不执行media I/O。
6. observation、Recheck、decoder成功、Preview frame与Preview/Export preflight或job execution baseline不得建立、覆盖或刷新baseline；observation、Recheck、Preview与Export均不修改Project。
7. 当前代码已删除`Accept Current Media`命令、registry项、recovery action、coordinator、editing change、ProjectSession事务、Undo/Redo oracle、Qt continuation和所有Accept专用fixture/example/smoke。每标签私有Media Panel runtime可以选择Asset、请求只读Recheck并进入严格 Relink/Replace/Stream Reselect review；Recheck不建立命令或history，Relink、Replace与Stream Reselect只在新鲜候选证据和明确二次确认后经唯一Router进入各自editing transaction；完整Media Panel恢复能力仍由后续产品阶段负责。

Simple Plan固定生成`baseline=None`是有意边界：compiler只做纯结构编译，没有media I/O或用户Import/Replace确认，因此没有证据或权限建立持久预期。生成的Project仍可立即Preview/Export，因为每个consumer在启动前对exact依赖取得fresh完整observation；首次消费不修改Project。

### 18.3 最终admission矩阵

下表只描述完成observation与纯比较后的**最终媒体状态**。`PENDING/CANCELLED/STALE/CLOSED`属于observation/request lifecycle，不构造最终媒体状态；`INVALID`属于DTO/correlation违约。它们都不得启动consumer I/O。

| 最终状态 | 可机械证明的输入 | Source / Add | Program Preview | Export | Project/history/dirty/revision | 当前恢复入口与Accepted未来方向 |
| --- | --- | --- | --- | --- | --- | --- |
| `unverified` | local target；fresh FULL_SCAN完整observation；baseline为`None`；strict binding、required facts与当前consumer能力满足 | 允许，持续非仅颜色标识unverified | 允许；READY前仍完成Program与realtime policy检查 | 允许；READY前仍完成Delivery/provider/target检查 | 全不变；observation revision由media owner推进 | 可直接消费；严格 Relink 可恢复位置但不建立baseline，Replace才改变baseline |
| `match` | baseline非空；fresh完整observation与baseline全部版本化字段匹配；其余证据满足 | 允许 | 允许 | 允许 | 全不变 | 正常消费；`match`不宣称密码学同一 |
| `changed` | baseline非空；任一content/revision/physical stream expected字段不匹配 | 当前媒体消费阻塞 | typed `BLOCKED` | typed `BLOCKED` | 全不变 | 可从当前Asset进入严格 Relink 候选检查；Reselect对changed evidence拒绝并引导独立 Strict Replace 或恢复原媒体 |
| `missing` | local target不存在、离线、不可访问或当前host不可寻址，并携带closed typed reason | 当前媒体消费阻塞 | typed `BLOCKED` | typed `BLOCKED` | 全不变 | 可从当前Asset进入严格 Relink/Replace 候选检查；候选不兼容时恢复原媒体或安全返回 |
| `unsupported` | 当前媒体/required stream/decode/capability有closed unsupported/incomplete reason，或输入在Project生成前被typed拒绝 | 阻塞受影响消费 | typed `BLOCKED` | typed `BLOCKED` | 全不变 | 当前无Media mutation恢复入口；Accepted未来修正输入、媒体或明确consumer设置；不得换stream/provider或fallback |

矩阵不把unknown/failed吞并为成功：observation尚未形成完整证据时返回typed pending/failed/invalid并阻塞。`changed/missing/unsupported`没有Source-to-Program、cache、旧frame、proxy、provider、unique stream或旧resolver fallback。

### 18.4 DTO完整性与I/O边界

不新增第二份持久Media admission owner。现有closed DTO族按以下约束收口即可表达全部结果：

- `AssetObservedMedia + MediaBaselineUnverified`唯一表达`unverified`；共同preflight不得产生`MEDIA_UNVERIFIED` blocking issue；
- `AssetObservedMedia + MediaBaselineMatch`唯一表达`match`；
- `AssetObservedMedia + MediaBaselineChanged`唯一表达`changed`，保留规范排序的typed mismatch；
- `AssetUnavailableMedia`表达`missing`并保留missing/offline/not-addressable typed reason；
- `AssetUnresolvedMedia`或consumer capability/decode evidence表达`unsupported`、incomplete、unknown或failed exact reason；它们均形成typed blocked而不是message解析；
- `MediaObservationDelivery`作为batch member继续表达`PENDING/READY/FAILED/CANCELLED/STALE/CLOSED`；owner只在全部member终态后发行final `ReadyBatch`或可消费`FailedBatch`。fresh `READY + FULL_SCAN + AssetObservedMedia`可以进入pure preflight，`FAILED`只有携带closed `AssetUnavailableMedia/AssetUnresolvedMedia`时才可进入并形成对应typed blocked，worker failure无result及其余lifecycle使整个batch在runtime前不可消费；
- shared assembly与Preview/Export纯adapter只消费同一个owner发行的final batch DTO，不接受delivery tuple或裸observation。每个Program dependency Asset必须逐值匹配batch member request的asset、Project exact local target、tab/session/runtime/project/source-context scope、`FULL_SCAN`及request/result/target resolved location关系；expected location只由Project target与ProjectSession-issued source-context location projection形成，不从observation反向构造；
- `ProgramMediaEvidenceSet`及其correlation/capability引用逐值保留同一个`MediaObservationOwner`发行的batch `evidence_set_id/revision`；每个Asset evidence同时保留其所属physical work的`evidence_id/evidence_set_id/revision`。不同physical work之间的work-level provenance可以不同，只有不同batch provenance或batch scope混入才不得进入runtime；consumer request ID/revision不得制造或替代任一owner provenance；
- `ProgramPreflightReady/Blocked/Invalid/Stale`及两端final result继续表达请求phase。当前代码不提供`MEDIA_UNVERIFIED` code或`ACCEPT_MEDIA` recovery action；这些名称仅作为删除审计标记，保留`MEDIA_CHANGED/MISSING/OFFLINE/OBSERVATION_*/DECODE_*/CAPABILITY_*`等真实typed失败。

允许的pre-admission I/O只包括media observation、capability observation，以及Export target/directory/permission/space observation。每次完成后立即冻结DTO并释放handle。以下I/O只能在final consumer `READY`且完整correlation再次相等后发生：

- Preview decoder/controller创建、frame/audio decode、device start、render/play；
- Export plan/backend执行、source reopen、decode、encode、mux、temp target创建、verify与publish。

pure preflight不访问filesystem、PyAV、Qt、device或backend，不创建partial plan/instruction，不修改Project。`changed/missing/unsupported/invalid/stale/cancelled`均在上述runtime I/O前终止。

### 18.5 owner与revision推进

| 状态变化 | 唯一owner | Project/history/dirty/Project revision | owner自身revision |
| --- | --- | --- | --- |
| observation attempt完成、失败或取消 | `movix.media.MediaObservationOwner` | 全不变 | 按owner Contract推进observation revision/lifecycle |
| pure comparison/preflight及blocked/invalid/stale | `movix.media` pure comparison / `movix.preflight` pure evaluator | 全不变 | 不伪造Project revision；consumer新request才推进自身generation |
| 正式Media mutation committed | 每标签唯一`ProjectSession`与`movix.editing` history边界 | Relink成功只更新同一Asset semantic target；Replace成功更新同一Asset target、映射Stream媒体事实与baseline并保留Asset/Stream/binding/Clip identity；Stream Reselect成功按用户明确映射更新同一Asset的全部Stream binding/媒体事实与confirmed set，保留Asset/Core Stream/Clip/timeline/A/V identity并逐值保留原expected baseline（原值为`None`仍为`None`）；已有baseline的changed evidence不产生Reselect commit并引导Replace；成功恰有一个history entry并按既有Contract推进Project revision；failure/cancel/stale保持Project、history、dirty和revision不变 | candidate fresh evidence、唯一事务与完整stale gate；Undo/Redo不执行media I/O；成功后Panel/Preview/Export从fresh Project重建 |
| Recheck、Preview、Export、Save | 各自runtime或Save owner | 不创建media Project mutation；Save本身不进history、不推进Project revision | 只推进各自真实operation/context/task state |

任一prepare后Project revision、source context、Asset/Stream identity、observation evidence或origin变化，都必须在外部副作用前返回typed stale。Undo/Redo只重放未来已记录的exact Project before/after，不执行media I/O；Accept专用history不存在。

### 18.6 保留能力与真实consumer

| 生产能力 | 保留理由与唯一owner | 当前/最终真实consumer | 删除条件 |
| --- | --- | --- | --- |
| `LocalSemanticMediaTarget`、`MediaPathFlavor`、`ProjectDocumentContext`与v0.4 codec | Core唯一local target与Save As编码 | Project v0.4 reader/writer、Simple Plan strict locator、ProjectSession source-context projection | 只在被新的Accepted local target Contract完整替代时删除 |
| `ExpectedMediaBaseline | None`及codec/semantic snapshot | 正式Import/Replace的持久变化检测 | Project JSON v0.4、media pure comparison、Preview/Export evidence assembly | 若Product显式删除跨请求变化检测才删除 |
| complete probe/signature、strict binding与pure comparison | media唯一物理事实owner | 正式Import/Replace/Relink、Preview、Export | 不得仅为测试存在；失去全部真实consumer时删除 |
| `MediaObservationOwner`的有界共享work、subscription、cancel与typed delivery | Preview/Export/Import/Replace/Relink/Stream Reselect对同一exact物理请求的唯一异步owner | Workspace composition中的Preview/Export与正式Import、Replace、Relink、Stream Reselect | 若composition改用另一个Accepted唯一owner时原子替换 |
| `movix.preflight`共同correlation/evidence/evaluator/comparator | 两端共享纯admission与无fallback证明 | app Preview adapter、export adapter | 不得复制回两端；仅在共同owner被Accepted替代时删除 |
| Export job execution baseline | 只检测单job运行期间外部变化 | Export backend/job | 不得写回Project baseline；job终态后按job lifecycle释放 |

删除审计确认：当前代码已删除全部legacy schema/migration/opaque compatibility、Accept Current Media全链路、`MEDIA_UNVERIFIED` blocked/recovery专用分支，以及只验证这些旧路线的production seam。

### 18.7 原子实施changeset（历史实施记录）

本小节只登记已经完成的v0.4-only cutover审计；不定义当前分支是否可合并、可发布或可继续提交。当前真实Git状态以PROJECT_CONTEXT为准。

历史实施曾在`integration/expected-media-v04`上按内部检查点顺序工作，并形成一个不可拆分的changeset；以下只记录已完成的切换范围：

1. Core/格式：v0.4-only reader/writer与local target收口；删除v0.1-v0.3 reader/migration/schema集合/opaque类型和公共导出。
2. Compiler/storage/Workspace：Simple Plan切strict local codec；删除legacy Open decision/continuation/source kind与storage分派；所有真实Open/Save只走v0.4。
3. Media/preflight：保留唯一observation owner与pure comparison；把unverified改为可admit，删除`MEDIA_UNVERIFIED`/`ACCEPT_MEDIA`并覆盖五态矩阵。
4. App/Export/Qt：Preview与Export共同使用唯一observation owner和最终preflight；删除Accept coordinator、command、registry、Panel动作、confirmation/continuation与editing/session commit路径。
5. 测试与开发artifact：删除或重建legacy/Accept/unverified-block oracle；所有Project/Program/media/export vectors、fixture、example与smoke只生成/读取v0.4。`B-relative.movix`是开发期smoke工程，可直接重建或删除，不得当作客户数据迁移。
6. 文档与API：实现完成后按代码`__all__`同步API Map、详细Contract、Context与索引；设计阶段不提前登记计划名称或数量。
7. 历史最终门：删除扫描、依赖扫描、完整pytest、v0.4 migration-free round-trip、Save As、正式`movix` Preview/Export/Close/Exit人工smoke全部通过；当时checkpoint必须明确“集成未完成，不得合并或发布”。

当前顺序实施状态：001A已完成第1项及Simple Plan的strict v0.4输出；001B已完成五态pure boundary及单Asset provenance。`IMPL-V04-ONLY-MEDIA-CUTOVER-001C1-BATCH-PROVENANCE`已在唯一`MediaObservationOwner`中实现batch DTO、work复用、batch set/revision、终态矩阵及preflight/Preview/Export直接adapter的batch-only输入；其聚焦测试已通过。001C2已完成第2项storage/Workspace的v0.4-only Open与旧Accept/legacy/opaque路线删除；001C3已完成剩余Qt真实runtime batch-only接线并删除Qt旧调用方；001C4删除的旧Import mutation/history链已由正式 Review/Router/ProjectSession 路径替代；Strict Relink 与本次 Strict Replace 已接入当前 Media Panel、唯一ObservationOwner与ProjectSession；自动门已通过，正式`movix`物理窗口验收仍为 `DEFERRED`，不由历史v0.4 cutover人工证据替代。

禁止为了中间绿色保留双reader、双owner、双writer、schema selector、opaque compatibility字段、Accept alias、feature flag、异常fallback、旧fixture oracle或只被测试消费的adapter。若某一步无法在最终范围内删除旧路线，安全停止并保留不可合入checkpoint，不发布第二候选。

### 18.8 被supersede决定与未决项

- Product：旧`DOC-002/DOC-008` legacy支持、旧`OPEN-051`/`OPEN-053`通过条件（均为**SUPERSEDED**历史决定；唯一后继是`OPEN-051-R`/`OPEN-053-R`），以及Preview/Timeline/Export中“unverified必须阻止/通过Accept恢复”的对应文字均为历史索引；当前直接锚点是`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`与`MA-SC-042`–`MA-SC-050`。
- Contract：Project JSON v0.1-v0.3 runtime/migration、v0.4 legacy/opaque段、本文§18.1列出的旧Expected Media决定、Program Consumer Preflight的`MEDIA_UNVERIFIED`/`ACCEPT_MEDIA`及相关矩阵/完成状态、Workspace Accept命令/Panel事务和Preview/Export unverified-blocking状态。
- ADR：[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)不被supersede；本reset执行其首次发布前破坏性cutover政策。ADR-0003/0004的Workspace、ProjectSession、Program/preflight owner与依赖方向保持不变。

当前没有需要保留第二候选的未决reader范围或原子边界问题；多Asset observation batch设计已Accepted并由001C1实现。001C2已完成app storage/Open的v0.4-only切换与旧Accept/legacy/opaque旧链删除，001C3已完成Qt真实runtime batch-only接线并删除Qt旧调用方，旧Import mutation/history链已由正式路径替代，Strict Relink与Strict Replace已由当前Media Panel/ObservationOwner/Router/ProjectSession接入。自动门已通过，正式`movix`物理窗口验收仍为 `DEFERRED`，不由历史v0.4 cutover人工证据替代；完整Media Panel仍未完成。

## 19. Observation batch provenance design（001，Accepted；001C1已实现）

本节直接响应`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`、`MA-SC-042`–`MA-SC-050`、`PM-REQ-079`–`PM-REQ-083`与`EDL-REQ-029`–`EDL-REQ-033`。它固定 observation batch DTO 的一般 cardinality/provenance 规则，不替各 consumer 解释 declared scope，也不改变Project baseline、Program语义、Preview/Export专属policy或物理work的I/O owner。设计已由`REVIEW-DESIGN-MEDIA-OBSERVATION-BATCH-PROVENANCE-001 = Accepted`接受；001C1实现其media/preflight及直接adapter边界，001C3已完成Workspace/Qt真实batch-only接线。

### 19.1 唯一owner与批次组成

继续由一个Workspace级`MediaObservationOwner`同时拥有physical work和consumer observation batch；不新增batch owner、consumer adapter owner或Project持久set owner。001C1已提供唯一的batch订阅入口：

```python
MediaObservationBatchRequest:
    requests: tuple[MediaObservationRequest, ...]
    # 每个声明 consumer scope 的 Asset 恰好一条；按 asset_id 规范排序。

MediaObservationBatchDelivery =
    PendingBatch
  | ReadyBatch
  | FailedBatch
  | TerminatedBatch       # CANCELLED | STALE | CLOSED
```

每个batch DTO都包含`subscription_id`、owner-issued `evidence_set_id`和规范排序的`members: tuple[MediaObservationDelivery, ...]`；`ReadyBatch`与`FailedBatch`另包含owner-issued `revision`，`PendingBatch`与`TerminatedBatch`不携带可用于preflight的batch revision。`members`逐Asset保留原有delivery的`request`、`work_key`、`evidence_id`、work-level `evidence_set_id/revision`、lifecycle、result与typed failure；不得只保存聚合后的observation。

这里的 declared scope 是 consumer 在创建 batch 时明确声明的 Asset 集合，不由 batch DTO 反推。Preview/Export 的 declared scope 才是 Program 的 unique dependency Asset 集合；Timeline 的 declared scope 只由 §19.5 定义为当前 Sequence 的全部 `MediaClip` Asset。batch的成员集合在订阅时冻结，必须恰好覆盖该请求声明的 consumer scope；空 scope 也通过同一batch入口提交空tuple并取得owner-issued empty batch，不得为单Asset或空scope保留第二快捷路径。所有成员的完整`MediaObservationScope`必须逐值相同，`FULL_SCAN`、target、location与cadence要求仍按每个request单独验证。

owner按`MediaObservationWorkKey`去重和复用物理work；不同Asset只要work key相同，就共享一次物理观察，但在batch中保留每个Asset自己的member/request/result/provenance。不同work可以并行完成，完成顺序不影响成员排序或batch identity。consumer不能把多个单work delivery手工拼成batch。

### 19.2 set、revision与生命周期

- `evidence_set_id`在owner接受batch订阅时发行一次，独立于`request_id`、Asset id、work key和任何content hash，并在该batch整个生命周期内不变。
- batch `revision`由同一`MediaObservationOwner`在batch被封存为不可变终态时发行一次，使用owner自己的单调batch revision序列；它不是成员revision的最大值、hash或consumer revision。work-level `evidence_set_id/revision`继续由physical work完成时发行，属于另一revision domain，不跨域比较。
- 所有成员仍为`PENDING`时batch保持`PendingBatch`；部分成员READY、其余仍PENDING也仍是Pending，不能提前进入preflight。任一成员完成后，owner等待batch的全部成员完成或被终止，再一次性发布final batch snapshot。
- 全部成员为READY时发布`ReadyBatch`；至少一个成员为FAILED且每个FAILED成员都携带closed `AssetUnavailableMedia`或`AssetUnresolvedMedia`时发布`FailedBatch`，同时保留其他READY成员。该FailedBatch是可进入pure preflight的闭合证据，但最终结果必须按Asset产生typed blocked。
- FAILED成员没有closed result（例如worker failure）时仍是owner的FailedBatch诊断结果，但不得进入Program preflight；不得把缺失证据转换为missing、unsupported或unverified。`CANCELLED`、`STALE`、`CLOSED`以及仍存在`PENDING`的batch均不构成final consumer evidence。
- batch订阅的取消只取消该consumer subscription及其child subscriptions；只有某个physical work不再有任何其他subscriber时，owner才可以取消该work。batch取消绝不取消或修改共享physical work，也不改变其他Preview/Export batch。
- batch所属scope中的`project_revision`、`source_context_revision`、`runtime_generation`或其他scope字段变化时，owner把未封存batch原子终止为`STALE`，取消其continuation并丢弃late work result。`consumer_generation`属于preflight correlation；它变化时app/export必须丢弃该batch并新建batch，不能重标记旧batch。
- owner关闭发布`CLOSED`；终止batch不发行可消费的batch revision。任何终止或late delivery都不能进入ProjectSession、history、dirty或Project revision。
- owner只保留尚未终止的`PendingBatch`状态；final `ReadyBatch`/`FailedBatch`及`CANCELLED`/`STALE`/`CLOSED` DTO在同一owner锁内完成封存后立即从owner状态移除，再在锁外通过continuation交给consumer。`observe_batch`只服务仍被owner持有的pending subscription；终态移交后不提供terminal cache或consumer release API，查询必须typed拒绝。移除后的late member callback按subscription identity直接丢弃，不重建batch、不重复回调、不推进batch revision。

### 19.3 多Asset状态矩阵

| 成员集合 | batch DTO | 能否进入共同preflight | 共同结果/处理 |
| --- | --- | --- | --- |
| 全部PENDING，或READY与PENDING混合 | `PendingBatch` | 否 | 等待；不创建decoder、plan或backend I/O |
| 全部READY | `ReadyBatch`，有batch set/revision | 是 | 每个Asset独立比较为`unverified`或`match`，共同证据满足时可READY |
| READY与FAILED(closed result)混合 | `FailedBatch`，有batch set/revision | 是 | READY Asset保留完整证据；失败Asset形成对应`MEDIA_MISSING/OFFLINE/OBSERVATION_*`，整体typed BLOCKED |
| 全部FAILED(closed result) | `FailedBatch`，有batch set/revision | 是 | 每个Asset分别形成typed blocked，不短路、不丢失work provenance |
| FAILED含worker failure且无result | `FailedBatch` | 否 | 在assembly前终止；不能伪造closed media outcome |
| 任一CANCELLED/STALE/CLOSED | `TerminatedBatch` | 否 | 整个consumer batch终止；scope/generation需重新发起完整batch |
| scope不一致、Asset覆盖不完整/重复、target/location不符 | 不发布final batch | 否 | request/DTO typed invalid；不靠message、fallback或重新选择work修复 |

### 19.4 下游消费与原子实施范围

Preview与Export都只消费同一个final `ReadyBatch | FailedBatch` DTO，并调用同一个纯`build_program_consumer_preflight_request`；两端不再分别接收delivery tuple、裸observation或自行发行set。这里的 Preview/Export 的 declared scope 正是 Program unique dependency Asset 集合；现有 Program Preflight 的 exact dependency coverage、builder 与 assembly 规则保持不变，Timeline scope 不进入该 builder/assembly。构造后的`ProgramMediaEvidenceSet.set_id/revision`与`ConsumerPreflightCorrelation.media_observation_set_id/revision`逐值等于batch set/revision；每个`ProgramAssetEvidence`增加一个只读`observation_provenance`（work key、evidence id、work evidence set id、work revision），因此聚合不会丢失物理来源。capability evidence引用batch set/revision，不能引用某个Asset的work revision。

后继原子实施必须同时完成：

1. media owner的batch request/subscription/delivery、work复用、batch revision与scope/generation失效；单work订阅只保留为owner内部primitive，不作为consumer第二入口。
2. preflight assembly、Preview adapter、Export adapter改为单batch输入；删除`deliveries` tuple入口及“所有Asset必须共享物理work set/revision”的旧校验；保留exact Asset coverage、scope、target/location、FULL_SCAN和per-work provenance校验。
3. app/Workspace/Qt把Preview、Export接到同一batch路线；正式后继media入口未来复用该唯一owner，取消只影响subscription，旧batch不得复用；不增加compatibility field、双owner、双writer、fallback或consumer伪造set。
4. 测试覆盖：不同work独立work provenance但同一batch；相同work跨Asset只执行一次；单Asset与零Asset同一路线；READY+closed FAILED、全FAILED、worker failure；PENDING/取消/stale/close/late result；scope、project/source-context/runtime/consumer generation变化；batch revision发行与不可变性；取消batch不破坏共享work；Preview/Export相同batch DTO和相同common result；旧deliveries tuple、裸observation和混合batch provenance均被拒绝。

001C1已将实际由media/preflight及直接Preview/Export adapter消费的batch/provenance名称同步到`__all__`和Package API Map；001C2已把app storage/Open接到唯一v0.4路线并删除Accept/legacy/opaque，001C3已把Qt真实runtime接到唯一owner batch路线并删除Qt旧调用方，001D1已完成当前artifact重建与聚焦跨domain测试，本批完整pytest自动门及正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`，结果已提交为`21c54e4`但`integration/expected-media-v04`尚未合并或发布。本证据只覆盖直接smoke子集，不扩写为完整Preview/Export/Product完成。

### 19.5 Timeline-specific media observation consumer registration（`REVIEW-DESIGN-TIMELINE-RESOURCE-STATE-005B`，Accepted）

本节为 Timeline 定义唯一的 declared scope：当前 Sequence 的全部 `MediaClip` 引用 Asset（按 Asset identity 去重）；该边界已由 `REVIEW-DESIGN-TIMELINE-RESOURCE-STATE-005B = Accepted` 正式接受。它不重开 §19.1–§19.4 的 Preview/Export Program batch 规则。它复用同一个 Workspace `MediaObservationOwner` 的物理 work owner 边界，但不复用 Preview/Export 的 Program dependency 集合、batch delivery、evidence set/revision 或 consumer correlation，也不改变 §18 的 final media DTO 矩阵。

- Workspace `MediaObservationOwner` 是唯一物理 I/O/work owner，继续拥有 physical work、owner-issued evidence/provenance、typed delivery、subscription lifecycle、cancel/revoke、stale/closed/late-result 处理和 observation revision。Timeline consumer 不直接 probe、decode、读取 Project JSON 或创建第二 owner。
- 每个标签的 Timeline consumer 观察当前 Sequence 的**全部 `MediaClip` 引用 Asset**，按 Asset identity 去重；相同 Asset 的观察结果再按 Clip-to-Asset 关联展开给每个引用它的 Clip。它不按 Preview/Export Program dependency 过滤，不按 viewport/visible range 过滤，也不把 filmstrip/waveform 请求当作观察集合。
- app 只做纯 planning/classification，计算 Asset 集合、Clip-to-Asset 关联和 leaf 分类；`ui.viewmodel` 只把私有 Clip identity 映射为 opaque visual key；`ui.qt` 只管理每标签 consumer 生命周期、subscription/correlation/revoke 和 accepted envelope publication。三者都不拥有媒体真相、Project、history 或 Router。
- owner 可以为多个精确 subscription 去重相同 physical work，但 Timeline 必须拥有自己的 subscription/correlation/acceptance gate；不能借用 Preview/Export 的结果或手工拼接其他 consumer 的 delivery。correlation 仅存在于 private Python envelope/acceptance gate；accepted envelope 只是不变的 runtime/view projection，不写 Project/history/dirty/revision，也不携带媒体 bytes/path、Core/Project object 或 raw exception。

Timeline consumer 的 private Python correlation 至少覆盖 tab、session、runtime、runtime generation、Project/Sequence identity 与 revision、Clip-to-Asset scope、consumer generation，以及本 subscription 的 owner evidence/set identity 与 revision；它只用于 acceptance gate。scope、Clip/Asset/Stream binding、Project/source context、generation 或 owner identity 任一变化后，consumer 必须 revoke 当前接受权并丢弃迟到结果；`stale` 是丢弃门，不是 final media state，也不得下传 render leaf。

Timeline resource visual 的 leaf vocabulary 固定为：`pending`、`match`、`unverified`、`changed`、`missing`、`offline`、`unsupported`、`observation_failed`；`unbound` 与 `binding_mismatch` 是附加 binding 词。`offline` 是对既有 typed unavailable reason 的可区分 leaf 投影，不新增 §18 final state；`unsupported` 仅投影现有 `AssetUnresolvedMedia` 或 typed source-observation failure 中明确的 unsupported reason，不从不存在的 Timeline capability source 推断；`observation_failed` 表示其他 observation/delivery failure，不伪造 `missing`、`unsupported` 或成功结果。`degraded` 只属于 renderer capability/state，`decode_failed` 延后至真实 decoder owner，`stale` 不得发布为 leaf 状态。

当前 `005C` 实现已按本节原子条件完成：Timeline projection 为每个 `MediaClip` 提供唯一 resource visual，linked pair 的组合 cue 仅保留视觉语义，pair 不拥有 resource status 或媒体 feed。旧 pair resource 状态字段及其测试断言在当前 `src/tests` 扫描中为零命中；不得引入兼容字段、Preview/Export 借用、静态 placeholder 与 resource visual 双路线、fallback 或第二 feed。自动验证已通过，正式 Timeline 全状态 GUI 人工矩阵仍为 **DEFERRED**。

### 19.6 Media Panel representative thumbnail（`OPEN-008` / `MED-005`，当前产品契约）

Media representative thumbnail 是 `movix.media` 唯一拥有的解码、artifact 与有界内存缓存能力。`MediaObservationOwner` 只发行 fresh `FULL_SCAN` observation；Panel 只有在同一 Asset 的 observation 已被当前 tab/session/runtime generation 接受、且本次 Asset presentation revision、Stream binding 和 revision signature 仍相等时，才可提交 thumbnail request。request 必须冻结 tab、session、runtime、runtime generation、Asset、Core Stream、global container index/kind/format ID、owner media revision、revision signature、精确 source `Time`、display size、display transform 与 implementation revision；QImage/QPixmap 只允许出现在 `movix.ui.qt` presentation。

代表身份采用唯一确定政策：confirmed set 中恰有一个已确认 `VideoStream` 时，该 Stream 是 representative；没有任何视频 Stream 时投影 `audio-only`；存在视频但没有恰好一个已确认视频 Stream（包括多个已确认视频）时投影 `no-representative-stream` 并要求明确代表视频，不按 `confirmed_stream_ids` 顺序、显示顺序或“唯一可解码同类”猜测。所有其他异常保持独立的 `offline`、`changed`、`unbound`、`binding-mismatch`、`unsupported` 与 `decode-failure` 状态；占位图不是成功 artifact，也不得清除原媒体 observation 状态。

v1 采样政策固定为选定视频 Stream 的第一个可解码 presentation frame。request 的 source time 使用 Asset presentation timeline 中该 Stream 的精确 `presentation_offset`；decoder 将它映射回物理 PTS，artifact 保存实际选中帧的精确 presentation `Time`。选择按 PTS floor/first-available 规则完成，不生成 CFR frame number，因此 VFR 与 unknown cadence 不伪造帧号；Panel observation 的 `FULL_SCAN` 仍必须先证明 cadence。decoder 严格按 global container index、kind 和 format ID 选择 PyAV Stream，并复核 fresh revision 的文件身份、size/mtime、time base、首个 presentation time、duration、尺寸、pixel aspect ratio 与 display transform。display transform 在 media 层应用，输出按 display size 等比缩放，不拉伸或错误旋转。

artifact 是 immutable RGB24 bytes、尺寸、实际 source presentation time 及完整 request identity 的值；缓存只在内存中使用 bounded LRU，支持清空、可删除和重建，不进入 Project JSON、history、dirty 或 Project revision。relink、replace、reselect、media revision、binding、confirmed set、display transform、tab close、Panel runtime close 或 generation 变化会撤销旧 acceptance；旧 artifact 被丢弃，迟到 delivery 不得更新其他 tab、覆盖新状态或复活已关闭 runtime。Panel 隐藏只改变 presentation 可见性，不取消或修改 Project。

Project revision 变化**本身不是撤销条件**：只要 Asset semantic target、expected baseline、confirmed set 与 Stream/binding/presentation offset/display transform 等媒体事实未变（例如 Timeline move、选择、Track 重排或其它不改变媒体事实的编辑），Panel 必须保留已接受的 observation、当前 artifact、卡片与在途 request，不退回 `loading`、不重复提交或重复解码；已提交的在途 request 只需随新的 acceptance generation 重新关联，不需重新解码。只有上述媒体事实变化、显式 Recheck/Reopen 或 tab/runtime close 才重新观察与取样。`project_revision` 仍冻结在 request 上作为关联信息，但不单独构成 thumbnail acceptance 的撤销依据。

display size 是每个 request 冻结的 presentation 参数，本 Contract 不固定单一像素值。当前 Media Panel 的请求上限为 `256x256` logical px，因此单条 RGB24 artifact 最多 `256 * 256 * 3 = 192 KiB`（16:9 来源实际约 108 KiB）。owner cache 只按条目数有界（默认 128 条），所以 owner 的字节上限是 `条目上限 * 单条 artifact 上限`；它不约束消费方自己保存的 presentation 状态。当前唯一消费方 Media Panel 按 Asset identity 各保留至多一条当前 artifact 用于重绘（按 Asset 数量有界，不复制），只在卡片位于可见显示带时保留拟合图，离屏、tab 隐藏、Asset 移除或缩略图失效即释放，不保留与 artifact 等大的全尺寸副本。新增或提高 display size 上限或消费方持有策略必须在同一变更中说明它对这两项上限的影响；本文不声明任何具体项目规模下的总内存数字。

## 20. 001D4正式产品人工证据与已提交状态（Accepted）

删除轻量Media Panel/Recheck后，用户已使用正式GUI入口重新确认当前代码态：

- `movix`；
- `movix "E:\Movix-NPE-Smoke-001\projects\B\B-relative.movix"` 的无migration Open；
- 菜单无Media入口，Open、Preview、Export、多标签、Close、Exit均正常；
- 未报告异常。

本节只登记本批实际覆盖的人工证据。当前正式 Media Import、Strict Relink 与 Strict Replace 自动闭环已由后续批次实现；本次 Strict Relink/Replace 物理 Windows console 验收仍为 `DEFERRED`，不得用历史v0.4证据替代，也不得扩写为完整Media Product完成。完整Media Panel仍属于后续独立Media产品阶段。

### 20.1 REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8（FDL-03）Accepted

`REVIEW-DESIGN-DEBUG-TECHNICAL-PROJECTION-TYPED-OBSERVATION-001F8 = Accepted` 只为本 Contract 的异步 observation owner 收口 Diagnostics source 边界。它 `REOPEN` 既有 worker/continuation 异常只作为 raw logging side effect、以及 Debug 只能得到已接纳产品事件的解释；它 `SUPERSEDE WITH runtime-owned private structured observation source through the Local Diagnostics Runtime §25 canonical pipeline`。本节的 `MediaObservationOwner`、work/batch provenance、delivery、revision、取消、stale、closed、subscriber release 与“不重投、不复活终态”规则不重开。

`movix.media` 不导入 `movix.app`。FDL-05 中 Media 只能向 stdlib source logger 发出固定登记 message、已验证结构字段和瞬时 `exc_info`；它不得发送自由文本、`args`、`stack_info`、未登记属性、路径/Project/AI/媒体原文或自行格式化的 stack。runtime-owned private `LogRecord` input adapter 在格式化前拒绝这些非法材料，并且是唯一 consuming handler、redactor、terminal/file writer owner。source logger 为 no-runtime 场景可有 `NullHandler` 阻止 root/`lastResort` raw 输出，但它不是 sink、writer、redactor、adapter 或第二异常出口；runtime handler 禁止 root/raw propagation，关闭时 exactly-once 移除且不改写应用 root logging 配置。

| 异常阶段 | Media owner 与业务结果 | 结构化 observation | 产品 sink | Debug sink | 取消、stale、closed 与迟到异常 |
| --- | --- | --- | --- | --- | --- |
| worker execution | `MediaObservationOwner` 保持既有 worker-failed delivery 规则 | `media_worker_execution_failure` | file/View/Copy 仅稳定受限摘要；普通 Media/Preview UI 无 traceback | 允许经过唯一过滤的 chain、frame metadata、完整本机路径、origin/revision/phase/code | cancel 不交付；stale/closed 不改终态；late-discarded 仅受限观察 |
| delivery construction | owner 保持既有 typed fallback failed delivery | `media_delivery_construction_failure` | 同上 | 同上 | 不重投、不复活；release/revision 保持既有规则 |
| continuation dispatch | owner 已发布 delivery；consumer callback 不能破坏 owner state | `media_continuation_dispatch_failure` | 只受限摘要，不改已发布的 UI/业务 delivery | 同上 | 不重试；exactly-once release 与终态不变 |
| batch continuation dispatch | owner 已发布 batch；callback 不能破坏 batch state | `media_batch_continuation_dispatch_failure` | 只受限摘要，不改已发布 batch | 同上 | 不重试、不复活；late callback 不改终态 |

四类异常不得因删除 raw logging 而静默消失，且不得把 traceback 放入普通 Media、Preview 或 Workspace UI。Debug 仍禁止 frame locals、source line、原始 `repr`/`args`/`notes`、secret/token/credential/certificate、媒体字节、完整 Project/JSON、AI 原文和未经处理 provider/OS 原文；资源超限必须有显式截断标记。file/View/Copy 绝不接收 Debug 原文，也没有自动 file、Copy、上传或遥测副作用。

本节的设计时状态曾保留四处 raw Media logger bypass，故 §20.1 本身不是实现完成声明。其 FDL-05 原子删除条件现已由 §20.2 的 001G0 接受；FDL-06 才能让 Workspace/Preview/Export 消费稳定 observation，FDL-07 才能运行全量、四 sink 和正式 GUI/Debug smoke。

### 20.2 REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0（FDL-05）Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-MEDIA-ADAPTER-001G0 = Accepted`（2026-08-17）。`MediaObservationOwner` 已在同一 changeset 将 worker execution、delivery construction、continuation dispatch 与 batch continuation dispatch 四处 raw `_LOGGER.exception` bypass 原子替换为固定 message、封闭结构字段及瞬时 `exc_info`；当前 raw bypass 为零。`movix.media` 不导入 `movix.app`，无 runtime 时 source `NullHandler` 与禁止 propagation 阻止 root、`lastResort` 或 stderr raw 泄露，但不构成 sink、writer、redactor、adapter 或第二异常出口。

四类异常只增加受限 observation，不改变本 Contract 的业务 owner 与结果。worker failure 继续按既有规则构造 delivery；delivery construction failure 继续产生原有 typed failed fallback；continuation 与 batch continuation failure 不重试、不重投、不破坏已发布 delivery。cancel 不交付，stale/closed、late callback、revision、batch provenance、subscriber release 与终态规则保持；worker 的 stale/closed late exception 只记录 `late_discarded`，不会复活 delivery、batch、revision 或 callback。

唯一 runtime private adapter 与四 profile 的准入、过滤和输出细节归 Local Diagnostics Runtime §27；file/View/Copy 只获得稳定受限摘要，Debug 才可获得过滤后的 exception chain、frame metadata 与完整安全本机路径，既定敏感禁止项和显式截断保持。本接受不包含 Workspace/Preview/Export adapter、完整 typed domain、完整 Product、正式 smoke，或仓库中非 Media stdlib logging 的清理。FDL-05R 的既有回流证据为聚焦 pytest `160 passed`、相关生产文件 `py_compile` 与 diff 检查通过；本次文档复审未重新运行 pytest、GUI、`movix` 或 `movix --debug`。唯一下一门是尚未开始的 FDL-06。
