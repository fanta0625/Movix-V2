# Movix Program Consumer Preflight / Adapters v0.1 Contract

> 2026-10-18 音频声道增量：fresh physical `channel_count` 仍必须已知，
> 自动解释只支持 mono/stereo；显式源声道选择须逐个验证所有参与贡献的索引，
> 允许已知 1..64 声道中的显式二选通道，混有 automatic 的多声道贡献仍阻塞。
> 缺失/越界分别复用 typed layout unknown/unsupported，Preview/Export 共用此门。
> 语义与回归由 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 拥有。


## 1. 文档状态、授权与真实来源

- 契约标识：`movix.program_consumer_preflight.v0.1`。
- 初始设计任务：`DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001A`。
- 定向返修任务：`DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001B`。
- 微型返修任务：`DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C`。
- 授权：`AUTH-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001A = Granted`。
- 审核结论：`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`。
- 历史状态：001A–001C设计与返修已Accepted；当前代码实现了共享package与Preview/Export adapters。
- reset状态：**`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。** §19已supersede旧unverified-blocking、Accept恢复与legacy/opaque前置；001A完成Core/格式/compiler片段，001B完成五态shared preflight，001C1完成batch/provenance，001C2完成app storage/Open及旧链删除，001C3完成Qt Preview与Export真实consumer接线并删除轻量Media Panel/独立Recheck路线，001D1完成v0.4 artifact重建，001D2完整自动门通过，001D4正式`movix`入口人工复验通过。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；`integration/expected-media-v04`尚未合并或发布。完整Media Panel及完整Media Product仍未完成。
- 设计日期：2026-08-05。
- 当前代码事实：[`Program Semantic Evaluation v0.1`](PROGRAM_SEMANTIC_EVALUATION_V0_1.md)已经完成独立音频原子cutover并公开42项Program API；`movix.preflight`当前公开47项共同纯API，`movix.app`与`movix.export`各自拥有batch-only adapter，Qt Preview与Export runtime已由001C3接入唯一Workspace `MediaObservationOwner` batch路线。旧轻量Media Panel与独立Recheck路线已删除，当前Media Panel observation、Recheck与Strict Relink Review已由后续真实路径接入；完整Media Panel及完整Media Product仍未实现。`MediaObservationBatchPlan`与`build_media_observation_batch_plan`由`movix.app.media_observation_planning`拥有并从`movix.app`根入口公开；它们只做纯planning，不执行媒体I/O或Project mutation。工作树不得恢复legacy/opaque/Accept路线、fallback或兼容alias。

真实来源分工固定为：

```text
用户结果与恢复行为                 -> Product / Requirements
Sequence、Program与consumer边界    -> Accepted Architecture + ADR-0004
Program semantics/dependency/requirement -> Program Semantic Evaluation Contract
当前media/Preview/Export能力       -> 对应Contract + 代码 + 测试
本文                               -> 已接受preflight owner、候选DTO、状态、矩阵与实施门
```

本文优先服从：

- [Sequence / Program Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) §8–§10、§13–§17；
- [ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)；
- [Program Semantic Evaluation v0.1](PROGRAM_SEMANTIC_EVALUATION_V0_1.md)；
- [Project-level Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)与[Workspace Lifecycle / Command Delegation](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)；
- [Media / Asset Management Requirements](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)；
- [Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)；
- [Export / Delivery Requirements](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)。

`movix.preflight`的长期owner与依赖边已经由上述战略审核接受，并同步到Accepted Architecture、ADR-0004与仓库级依赖规则。当前package已实现且保持`preflight -> core + program + media公共纯值 + 标准库`；app/export只依赖其公共纯API，core/program/media不反向依赖它。

## 2. 白话目标、目标与非目标

### 2.1 白话目标

Program Semantic Evaluation已经回答“节目是什么”。本文只回答下一层问题：

> 对这一份完全不变的Program结果，在某次明确的Preview或Export请求、当前媒体观察和当前执行能力下，现在能否忠实执行？

Preview与Export可以因为realtime/offline能力、设备、Delivery设置或目标不同而得到不同`ready/blocked`结论，但不能改变Program的`semantics`、`source_dependencies`或`capability_requirements`。

### 2.2 目标

本文设计并关闭：

1. 共享Program资源/能力preflight词汇和纯判定的唯一owner；
2. Preview realtime policy与Export offline/delivery policy的分离owner；
3. exact request、origin、Program、media、capability、policy、target与Delivery相关性；
4. frozen/slotted request、evidence、result、status与typed issue；
5. media observation、Project expected baseline、strict binding、geometry与capability evidence进入preflight的唯一方式；
6. 完整状态矩阵、允许差异矩阵与`PSE-029`/`PSE-035`后继测试义务；
7. observation I/O、纯判定、执行启动与运行期失败之间的副作用边界；
8. revision推进、stale接受、Retry/Recheck和多标签隔离规则；
9. 实施前候选公共API与分批实施顺序，以及实施后当前公共面的收口。

### 2.3 初始设计非目标（历史）

以下约束描述001A–001C设计批当时不获授权的实施范围。后续002T曾实现既有preflight路线，但v0.4-only reset已supersede其中的unverified阻塞、Accept与legacy/opaque前置。以下条目只用于历史审计，当前唯一规则见§19–§20；当前cutover已提交为`21c54e4`，尚未合并或发布：

- 修改Core、Project JSON、editing、`movix.program`、Preview、Export、media或Qt代码；
- 新增、公开或登记任何Python API、`__all__`或Package API Map名称；
- 定义PyAV、PySide6、QObject、decoder、renderer、GPU、device、file handle或worker对象的公共形状；
- 执行probe、decode、render、play、encode、mux、publish、目标写入或Project mutation；
- 实现consumer preflight、旧resolver原子cutover、Monitoring、ExportPlan vNext或真实产品接线；
- 选择新的codec/provider、静默切换provider或批准development provider正式分发；
- 设计Application Entry、Welcome、完整Media Panel、Source Monitor或人工产品验收；
- 修改任何PM/EDL场景完成状态。

## 3. Product / PRD锚点与工程向量

### 3.1 直接Product锚点

| 领域 | 直接需求 | 重点场景 | 本文固定 | 本文仍不完成 |
| --- | --- | --- | --- | --- |
| Preview / Monitoring | `PM-REQ-073`–`PM-REQ-083` | `PM-SC-027`–`PM-SC-034` | 只落实fresh/stale、media分类、Retry/Recheck、device/visual-only的preflight/admission部分 | transport、恢复动作产品入口、媒体恢复UI、产品自动/人工验收 |
| Export / Delivery | `EDL-REQ-019`、`EDL-REQ-024`–`EDL-REQ-033` | `EDL-SC-003`–`EDL-SC-006` | 只落实empty/Canvas admission、media/binding/组合/provider/target/disk/permission preflight及禁止fallback | renderer、任务接线、目标publication和产品验收 |
| Media / Asset Management | `OPEN-050`、`OPEN-051-R`、`OPEN-053-R` | `MA-SC-042`–`MA-SC-050` | expected baseline、fresh observation admission与当前Open/Preview/Export边界 | 正式Import/Replace/Relink、完整Media Panel、baseline mutation实现和产品验收 |

上述Product锚点只界定本Contract的preflight/admission子集；它们还包含transport、恢复入口、publication、UI及人工验收等本文不实现的结果，不能因Contract Accepted而整体宣称完成。

### 3.2 工程一致性向量

- `PSE-029`：missing、unbound、changed或stale observation只能改变preflight，不得改变Program success值。
- `PSE-035`：同一Program success和相同共同证据下，两端共同要求的结论含义一致；能力证据不同只改变各自preflight结果。

`PSE-*`是工程测试向量，不是PRD编号。

## 4. Owner与依赖决定

### 4.1 已接受决定

本文接受一个明确、纯Python的顶级领域包`movix.preflight`作为共同纯子判定owner；该package现已实现，其当前公共类型与函数以代码`__all__`及Package API Map为准，§13保留最初设计候选与实施落点：

| 职责 | 唯一owner | 明确不拥有 |
| --- | --- | --- |
| 共享Program source/capability evidence词汇、规范化、共同纯判定、共同status/issue与freshness比较 | `movix.preflight` | Project、Program semantics、media I/O、consumer policy、job、transport、renderer |
| Preview最终realtime policy、audio device/visual-only决定、Preview最终结果与runtime lifecycle | `movix.app`的Program Monitor coordination | Program重解释、Export政策、Qt/PyAV对象 |
| Export最终offline/delivery policy、冻结Delivery request、target/settings/provider判定、Export最终结果与job lifecycle | `movix.export` coordination | Program重解释、Preview政策、Project truth |
| Project中expected media baseline的持久真相 | `movix.core.Project`领域模型；字段/schema须由独立Core/格式Contract设计 | 当前observation、device/backend能力、preflight结果 |
| expected baseline的closed change与pure prepare语义 | `movix.editing` | published Project/history/revision、I/O、media observation或独立commit |
| expected baseline的Project/history/revision/published state原子commit | 每标签唯一`ProjectSession` | `movix.editing`只返回prepared next state；preflight、media observer、Preview/Export runtime均不得提交 |
| immutable path/source context projection及`source_context_id/revision`发行 | 每标签唯一`ProjectSession` | Workspace只拥有canonical path registry/reservation及Save As外层协调；Preview/Export只能冻结和比较，不能发行或推进第二份source context |
| 当前物理media observation、strict binding检查、revision signature与纯比较 | `movix.media` | Program选择、consumer ready、Project baseline写入 |
| Preview device/renderer原始事实 | 对应app纯port与平台叶子adapter | 共享Program语义、Project truth |
| Export provider/backend/target原始事实 | `movix.export` backend/target observation边界 | 共享Program语义、Project truth |
| concrete PyAV/Qt/filesystem观察转换 | 最靠近具体backend的leaf adapter | 公共DTO中的Qt/PyAV/handle对象 |

关键细化：Accepted Architecture所说“Program Monitor与Export各自拥有preflight”继续成立。`movix.preflight`只拥有两端共同的Program资源/能力**子判定**与唯一common correlation comparator，不拥有Preview或Export最终ready、不拥有request lifecycle，也不把两种policy合成第三个consumer。`movix.editing`只能扩展closed baseline change与pure prepare语义；每标签`ProjectSession`继续是Project、history、revision和published state的唯一commit owner。

`source_context_id`由ProjectSession在该session建立source-context projection时发行，并在同一`session_id`生命周期内保持；`source_context_revision`只在ProjectSession成功发布会改变path/source解析事实的新state时推进。Save As仍由Workspace持有registry/reservation并协调与exact ProjectSession的双owner原子提交：Workspace只交换自己的canonical claim，ProjectSession同时交换自己的path/source与source-context revision；“组合提交”不把任一字段owner转给协调者。若未来需要关联Workspace claim，必须另设Workspace-owned、独立命名的correlation；不得复用或塞入`source_context_id/revision`。

### 4.2 已接受依赖图

```text
movix.program ----------> movix.core
movix.media ------------> movix.core
movix.preflight --------> movix.core + movix.program + movix.media公共纯值
movix.app --------------> movix.preflight + movix.program + movix.media
movix.export -----------> movix.preflight + movix.program + movix.media
ui.qt / private backend -> 各自consumer与平台leaf
```

精确约束：

```text
movix.preflight -> movix.core + movix.program + movix.media公共纯值 + Python标准库
movix.preflight -X-> movix.app / movix.export / Qt / PyAV / media具体backend
movix.program   -X-> movix.preflight / media / app / export / Qt / PyAV
movix.media     -X-> movix.preflight / app / export / Qt
movix.app       -X-> movix.export / PyAV / PySide6
movix.export    -X-> movix.app / editing / Qt
```

`movix.app`与`movix.export`现已依赖`movix.preflight`公共纯API和`movix.program`；该依赖已同步Accepted Architecture与仓库级依赖规则。Core、Program、Media、Project/history/dirty都没有第二owner，也不得反向依赖preflight；Qt叶子只通过app/export adapter消费结果，不直接依赖program/preflight。

### 4.3 Adapter位置

1. media observer先产生`movix.media`拥有的纯物理observation；该阶段可以I/O。
2. 唯一ProjectSession从其published path/source state发行immutable source-context projection及`source_context_id/revision`；Preview与Export只能把exact值冻结进request并比较，不能自行推进。Workspace只把canonical registry/reservation摘要交给Save As协调，不发行该pair。
3. Preview的纯app adapter按exact `ProgramSourceDependency`把media observation和app port能力转换成共享evidence；实际Qt/PyAV对象留在leaf，转换后立即退出DTO边界。
4. Export的export adapter把现有source revision observation、`CapabilityReport`、Delivery设置与target observation转换为共享evidence和Export专属evidence。
5. adapter只能按Program已列出的dependency/requirement做exact key join；不得读取Project graph来补充source、重新选择visible Clip/link/segment或改写requirement。
6. shared evaluator返回共同子结果；app/export各自再组合专属policy，形成最终consumer result。两端对既有result的acceptance必须先调用同一个common comparator，再且仅再比较各自device或Delivery/target扩展字段。

### 4.4 Alternatives considered

| 方案 | 结论 | 理由 |
| --- | --- | --- |
| 共享层放进`movix.program` | 拒绝 | 违反Program只拥有语义、不得接收media/backend observation或preflight的Accepted边界 |
| 共享层放进`movix.app` | 拒绝 | 迫使Export依赖app，形成Preview owner支配Export |
| 共享层放进`movix.export` | 拒绝 | 迫使Preview依赖Delivery，形成Export owner支配Preview |
| 共享层放进`movix.media` | 拒绝 | media只拥有物理观察；依赖Program并决定consumer readiness会反向污染media |
| 两端复制同名enum/判定并只靠文档约束 | 拒绝 | 没有共同代码owner，无法证明`PSE-035`，长期必然产生“同名能力、不同含义” |
| 只共享开放`dict`/Protocol payload | 拒绝 | 无法穷尽状态、稳定排序、跨语言测试或禁止message解析 |
| 新增纯`movix.preflight`共同子判定，最终policy仍各自owner | **采用** | 保持现有依赖方向，提供唯一共同词汇/算法owner，又不合并consumer lifecycle |

### 4.5 当前primitive的处置

| 当前primitive | 可复用 | 不可直接提升为新真相 |
| --- | --- | --- |
| `ProgramEvaluationSuccess`及47项Program公共面 | exact消费，不复制或重建 | adapter不得重新跑top-visible/link/segment算法 |
| media strict binding选择与稳定`MediaError.code` | 物理观察和错误映射 | 不能fallback唯一流或按message恢复 |
| Export `ObservedSourceStream`、`SourceMediaRevision`、signature比较 | 字段、排序与比较测试可迁移到media observation；job执行baseline仍可保留 | 当前类型绑定`job_id`且缺Project expected baseline/PAR，不能直接充当跨consumer accepted baseline |
| Export `CapabilityReport`与`ResolvedEncodingSpec` | exact provider/spec能力观察可由export adapter转换 | `message`/开放string code不能成为共享issue或更换provider依据 |
| Preview `AVPreviewState.generation`、device epoch与typed error | 可作为consumer generation/device observation输入 | 不能代替Program correlation、media evidence revision或shared preflight result |
| 当前ExportPlan/Preview resolver | grid、phase、backend执行primitive可复用 | 不能在cutover后继续解释Program或作为失败fallback |

当前Export在job启动时观察并保存的source baseline只证明“本job执行期间是否变化”。它不能替代Project中用户已经接受的expected media baseline；否则unverified媒体会在Export启动时自我接受，违反Product。

## 5. 共享与分离边界

| 判断 | 共享层 | Preview专属层 | Export专属层 |
| --- | --- | --- | --- |
| exact Program success/correlation/query | 必须 | 只引用 | 只引用并冻结 |
| dependency scope与hidden lower排除 | 必须 | 不扩写 | 不扩写 |
| media online/offline/missing/unverified/changed | 共同词汇与判定 | 恢复呈现/Retry policy | 冻结与任务恢复呈现 |
| strict binding global index/kind/format ID | 共同判定 | 不猜stream | 不猜stream |
| timing/coded raster/PAR facts | 共同判定 | realtime renderer消费 | offline renderer消费 |
| Program capability requirement含义 | 共同判定 | realtime evidence | offline evidence |
| play intent、deadline、audio device、explicit visual-only | 不拥有 | 拥有 | 不适用 |
| Delivery container/video/audio/size/rate/color/quality/caption | 不拥有 | 不适用 | 拥有 |
| provider选择 | 只看已适配的Program requirement support | realtime renderer identity | 冻结provider/spec且不得切换 |
| target/directory/permission/space/overwrite | 不拥有 | 不适用 | 拥有 |
| final ready/blocked/stale/invalid | 产生共同子结果 | 组合成Preview final | 组合成Export final |
| transport/job/worker/renderer | 不拥有 | app runtime | export coordination/backend |

相同共同输入必须得到相同共同子结果。最终结果差异只能来自上表明确属于consumer专属的证据或policy。

## 6. Request与correlation模型

### 6.1 公共request候选

以下是候选形状，不是当前API：

```python
@dataclass(frozen=True, slots=True)
class ProgramConsumerPreflightRequest:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    media_evidence: ProgramMediaEvidenceSet
    capability_evidence: ProgramCapabilityEvidenceSet
```

构造和判定必须满足：

- `program`必须是exact `ProgramEvaluationSuccess`；失败的Program union member不能进入preflight。
- request不得接收Project、Timeline、Track、Clip、renderer graph、callback、port或开放payload。
- `media_evidence`恰好覆盖`program.source_dependencies`，不多不少。
- `capability_evidence`恰好覆盖`program.capability_requirements`，不多不少。
- request保留并回传exact Program DTO；不得复制成consumer私有segment/plan后再判定。
- continuous Preview run与全/range Export必须使用覆盖exact执行scope的full/range Program success；单个Time success只授权该instant，不能授权后续连续播放或整个Export。

### 6.2 `ConsumerPreflightCorrelation`

```python
class ConsumerKind(str, Enum):
    PREVIEW = "preview"
    EXPORT = "export"


@dataclass(frozen=True, slots=True)
class ConsumerPreflightCorrelation:
    consumer_kind: ConsumerKind
    request_id: EntityId
    request_revision: int
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    consumer_generation: int
    program_correlation: ProgramInputCorrelation
    program_query: ProgramEvaluationQuery
    source_context_id: EntityId
    source_context_revision: int
    expected_media_set_id: EntityId
    expected_media_revision: int
    media_observation_set_id: EntityId
    media_observation_revision: int
    capability_observation_set_id: EntityId
    capability_observation_revision: int
    policy_id: EntityId
    policy_revision: int
```

所有ID非空；所有revision/generation为非`bool`非负整数。`source_context_id/revision`必须来自该exact `session_id`的唯一ProjectSession-issued immutable projection；Workspace claim不能写入这两个字段。裸整数不跨owner比较。完整接受域是整个DTO逐字段相等，不允许只比较`project_revision`、`runtime_generation`、hash或`request_id`。

内部一致性：

- `session_id == program.correlation.session_id`；
- `program_correlation == program.correlation`，包括完整`ProjectSemanticSnapshot.normalized_bytes`；
- `program_query == program.query`；
- `expected_media_set_id == program.correlation.project_id`且`expected_media_revision == program.correlation.project_revision`；baseline view没有独立于ProjectSession的可写revision owner；
- media/capability evidence内嵌的set identity/revision与correlation逐值相等；
- capability evidence声明其消费的media observation identity/revision，并与request相等；
- Preview/Export专属correlation的common部分必须等于本DTO。

### 6.3 Consumer专属correlation

```python
@dataclass(frozen=True, slots=True)
class PreviewPreflightCorrelation:
    common: ConsumerPreflightCorrelation
    audio_device_observation_id: EntityId
    audio_device_observation_revision: int


@dataclass(frozen=True, slots=True)
class ExportPreflightCorrelation:
    common: ConsumerPreflightCorrelation
    delivery_request_id: EntityId
    delivery_request_revision: int
    target_observation_set_id: EntityId
    target_observation_revision: int
```

consumer request候选只组合closed DTO：

```python
@dataclass(frozen=True, slots=True)
class PreviewPreflightRequest:
    common_request: ProgramConsumerPreflightRequest
    correlation: PreviewPreflightCorrelation
    policy: PreviewPolicySnapshot
    audio_device_evidence: AudioDeviceEvidence


@dataclass(frozen=True, slots=True)
class ExportPreflightRequest:
    common_request: ProgramConsumerPreflightRequest
    correlation: ExportPreflightCorrelation
    delivery_request: FrozenDeliveryRequest
    provider_evidence: DeliveryCapabilityEvidence
    target_observations: TargetObservationSet
```

Preview的`common.consumer_kind`只能是`PREVIEW`；Export只能是`EXPORT`。全部重复相关字段及唯一内部比较固定为：

| consumer | expected值 | actual重复值 | 唯一不一致code |
| --- | --- | --- | --- |
| Preview | `correlation.common` | `common_request.correlation`完整逐值 | `PREVIEW_COMMON_CORRELATION_MISMATCH` |
| Preview | `correlation.common.policy_id/revision` | `policy.policy_id/revision` | `PREVIEW_POLICY_CORRELATION_MISMATCH` |
| Preview | `correlation.audio_device_observation_id/revision` | `audio_device_evidence.observation_id/revision` | `PREVIEW_AUDIO_DEVICE_EVIDENCE_CORRELATION_MISMATCH` |
| Export | `correlation.common` | `common_request.correlation`完整逐值 | `EXPORT_COMMON_CORRELATION_MISMATCH` |
| Export | `correlation.common.policy_id/revision == correlation.delivery_request_id/revision` | `delivery_request.request_id/revision` | `EXPORT_DELIVERY_REQUEST_CORRELATION_MISMATCH` |
| Export | `common_request.program` | `delivery_request.program`完整`ProgramEvaluationSuccess`逐值 | `EXPORT_PROGRAM_MISMATCH` |
| Export | `correlation.common.source_context_id/revision` | `delivery_request.source_context_id/revision` | `EXPORT_SOURCE_CONTEXT_MISMATCH` |
| Export | `delivery_request.provider_id/revision/resolved_spec` | `provider_evidence.provider_id/revision/resolved_spec` | `EXPORT_PROVIDER_EVIDENCE_MISMATCH` |
| Export | `correlation.target_observation_set_id/revision` | `target_observations.set_id/revision` | `EXPORT_TARGET_OBSERVATION_CORRELATION_MISMATCH` |

表中每一比较只由对应consumer evaluator执行一次；多个不等可形成多个规范排序的invalid issues，但一个字段对不得投影到两个code。shared `CORRELATION_COMPONENT_MISMATCH`、`COMPONENT_REVISION_MISMATCH`与`FOREIGN_ORIGIN_COMPONENT`只检查`ProgramConsumerPreflightRequest`内部由common root拥有的组件；§6.3任一重复字段不等，无论实际值是older、ahead还是foreign，都只使用本表对应consumer-specific code。`ConsumerPreflightCorrelationField`只能定位shared common request自身拥有的字段；不得用于specialized common wrapper、audio-device、Delivery request/provider或target observation字段。Export active/frozen request的freshness接受域是该任务冻结的correlation，不是随后变化的current Project；Preview的接受域始终是当前exact tab/session/runtime/Program request。

### 6.4 Freshness判定

纯判定分两步：

```text
evaluate immutable request
    -> ready / blocked / invalid result
accept result against exact current-or-frozen expected correlation
    -> original result or new typed stale result
```

evaluator不能预知返回后的变化，因此`stale`由共同的纯acceptance函数在每次投影和执行前比较完整correlation产生。request内部引用的Program/media/capability/source-context以及consumer policy/device/Delivery/provider/target组件若与其root correlation或冻结request不一致，无论revision较旧还是较新都属于typed `INVALID`；不得在evaluator内部产生`STALE`。

```python
accept_program_preflight_result(
    result,
    *,
    expected_correlation,
) -> ProgramConsumerPreflightResult
```

该函数只接受共享`ConsumerPreflightCorrelation`。`movix.app`与`movix.export`不得复制一份“语义等价”的共同比较实现。`accept_preview_preflight_result()`与`accept_export_preflight_result()`必须先委托唯一`accept_program_preflight_result()`比较完整common字段；common返回stale时立即原样形成consumer stale，不再执行专属判定。common通过后，Preview只能追加比较audio-device字段，Export只能追加比较Delivery request与target字段；只通过common仍不能授权renderer/backend。

状态分类边界同时固定：request内部任一shared或consumer-specific重复字段若与§6.2–§6.3的expected值不一致，属于§8.2的`INVALID`，不是`STALE`；只有已经形成的result在对外投影或启动前与新的current/frozen expected correlation比较失败，才属于`STALE`。

规则：

- Preview只与当前exact origin/request比较；旧结果永不显示为当前ready/error。
- Export frozen job只与其冻结request比较；current Project后续编辑不使旧job自动stale，也不能让旧job冒充current Project结果。
- renderer/backend启动前再次比较final consumer correlation；任何字段不等立即拒绝启动。
- stale result只可用于诊断和显示“需重新检查”，永不授权执行、publication或恢复动作提交。

### 6.5 事件与失效矩阵

| 事件 | Program correlation | media/baseline | capability/policy/target | Preview旧结果 | 已冻结Export旧结果 |
| --- | --- | --- | --- | --- | --- |
| Save，同路径且Project语义不变 | 不变 | 不变 | 不变 | 可继续逐值接受 | 不变 |
| Save As | Program可不变 | ProjectSession在组合commit中推进自己的source context revision并重新观察；Workspace只更新registry claim | 对未来请求推进；旧Export保留冻结context | stale | 仍与旧冻结request比较，可继续；不跟随新路径 |
| Timeline/ProgramSettings编辑、Undo/Redo | Project revision/snapshot推进 | 相关evidence失效 | consumer request推进 | stale并重新evaluate | 既有冻结request不变；新Export使用新Program |
| rejected/no-op编辑 | Program值可不变 | 必须按Product重新观察当前请求接受域 | consumer generation/request推进 | 旧异步结果stale；可产生等值fresh新结果 | 无影响 |
| Relink成功 | URI等Project语义推进；不得建立或重置内容/revision预期 | ProjectSession source context与media observation推进；原内容/revision预期保持，必要的位置相关预期可随成功事务更新 | capability如依赖物理格式则推进 | stale，fresh recheck | 旧冻结媒体要求不跟随Relink |
| Replace成功 | Project revision/snapshot推进 | accepted baseline与observation均推进 | 相关capability推进 | stale | 旧冻结request不得跟随新媒体 |
| Stream重选成功 | Project/binding推进 | baseline、observation与binding evidence推进 | 相关capability推进 | stale | 旧冻结request不得重选stream |
| 接受当前媒体成功 | Project revision/snapshot与baseline推进 | baseline set推进，重新比较 | 相关capability可推进 | stale后新请求 | 旧冻结request不被回写 |
| Recheck/Retry取得fresh但值相同的观察 | Program不变 | 新observation attempt完成即推进revision | capability recheck同理推进 | 旧结果stale，新结果可等值 | 原请求Retry使用新执行/观察revision，不复用旧ready |
| 文件missing/offline/changed | Program不变 | observation推进 | 受影响capability可推进 | 旧ready stale，新结果blocked | 启动前stale/blocked；启动后稳定runtime error |
| Preview renderer/device变化 | Program不变 | 通常不变 | capability/device observation推进 | stale后重判 | 不适用 |
| Export provider能力变化 | Program不变 | 通常不变 | capability observation推进 | 不适用 | 旧ready stale；原provider不支持则blocked，不换provider |
| 显式进入/退出visual-only | Program及requirements不变 | 不变 | Preview policy revision推进 | stale后重判并持续标识policy | 不适用 |
| Delivery设置/provider/target修改 | Program不变 | 新request可重用fresh observation但需新correlation | delivery/target revision推进 | 无影响 | 旧preflight不得授权新request |
| target/目录/权限/空间/覆盖状态外部变化 | Program不变 | 不变 | target observation推进 | 无影响 | 旧ready/确认stale；重新观察/确认 |
| tab/session/runtime关闭或替换 | Program结果本身不可变 | set仍是历史值 | runtime generation推进 | 不跨origin投影 | 未启动请求stale；active job按lifecycle/运行期规则结束 |

## 7. Observation与capability evidence

### 7.1 四层证据必须分组，不能按dependency复制Asset事实

| 层级 | 值与唯一owner | 粒度 | 是否持久/可变 | preflight用途 |
| --- | --- | --- | --- | --- |
| Project expected baseline | Core Project持久真相；`movix.editing`只准备closed change，`ProjectSession`唯一commit | 每Asset恰好一份 | 持久；Import/Replace/明确接受可建立或改变内容/revision预期，成功Relink只更新URI/必要位置预期 | 证明“用户接受的应是哪份媒体” |
| source-context projection | 唯一ProjectSession从published path/source state发行 | 每次request一份immutable view | 非Project内容；ProjectSession只在成功发布真实path/source变化时推进revision | 把Project URI解析到本次exact位置；Workspace/consumer只协调或冻结/比较 |
| current Asset observation/comparison | `movix.media`只读I/O与纯比较结果 | 每Asset恰好一份 | 可重建；不dirty | 位置、revision、完整物理stream集合及baseline比较 |
| Program dependency stream evidence | `movix.preflight` exact-key adapter view | 每个Program dependency恰好一份 | 可重建；不dirty | 只选择该dependency声明的global stream index并附加decode状态 |
| Export execution baseline | Export冻结request/job私有matched observation | 每冻结任务一份 | 非Project内容 | 运行中重检同一任务媒体是否变化 |

无Project expected baseline时，只要同一Asset拥有fresh、完整的observation、strict binding、required stream facts与consumer capability evidence，Program Preview与Export可以`READY`；该结果不推进Project、history、dirty、revision或baseline。缺失、未知、失败和不完整观察仍按各自typed blocked结果处理。当前正式Import与Strict Relink由app/Workspace产品路线负责；Preview/Export仍只消费owner-issued evidence，Replace和完整Media Panel是后续Product缺口。

Core不得反向依赖`movix.media`。后继Core/格式Contract定义可持久baseline；adapter将其无损投影为下列`ExpectedAssetMediaBaselineView`。该view、current observation和comparison都不是第二份持久owner。

### 7.2 Asset级expected location、observation与comparison

以下是候选纯DTO，不是当前API：

```python
class MediaUriKind(str, Enum):
    PROJECT_RELATIVE = "project_relative"
    ABSOLUTE_LOCAL = "absolute_local"


@dataclass(frozen=True, slots=True)
class ExpectedMediaLocation:
    uri: str
    uri_kind: MediaUriKind
    resolved_location_key: str


@dataclass(frozen=True, slots=True)
class MediaLocationObservation:
    requested_uri: str
    uri_kind: MediaUriKind
    resolved_location_key: str


@dataclass(frozen=True, slots=True)
class PhysicalStreamSignature:
    container_stream_index: int
    format_stream_id: int | None
    kind: StreamKind
    time_base: Fraction | None
    first_presentation_time: Time | None
    presentation_offset: Time | None
    duration: Time | None
    frame_rate_mode: VideoFrameRateMode | None
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform | None
    coded_width_pixels: int | None
    coded_height_pixels: int | None
    pixel_aspect_ratio: Fraction | None
    sample_rate: int | None


@dataclass(frozen=True, slots=True)
class MediaRevisionSignature:
    file_identity: str | None
    size_bytes: int
    modified_time_ns: int
    physical_streams: tuple[PhysicalStreamSignature, ...]


@dataclass(frozen=True, slots=True)
class ExpectedAssetMediaBaselineView:
    asset_id: EntityId
    expected_location: ExpectedMediaLocation
    revision_signature: MediaRevisionSignature


class MediaObservationOutcome(str, Enum):
    OBSERVED = "observed"
    MISSING = "missing"
    OFFLINE = "offline"
    UNKNOWN = "unknown"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AssetObservedMedia:
    asset_id: EntityId
    location: MediaLocationObservation
    revision_signature: MediaRevisionSignature
    outcome: MediaObservationOutcome = field(init=False, default=OBSERVED)


@dataclass(frozen=True, slots=True)
class AssetUnavailableMedia:
    asset_id: EntityId
    location: MediaLocationObservation | None
    outcome: MediaObservationOutcome  # MISSING or OFFLINE only


@dataclass(frozen=True, slots=True)
class AssetUnresolvedMedia:
    asset_id: EntityId
    location: MediaLocationObservation | None
    outcome: MediaObservationOutcome  # UNKNOWN or FAILED only


AssetMediaObservation: TypeAlias = (
    AssetObservedMedia | AssetUnavailableMedia | AssetUnresolvedMedia
)


class MediaComparisonPurpose(str, Enum):
    CONSUMPTION = "consumption"
    RELINK_CANDIDATE = "relink_candidate"


class MediaBaselineMismatchCode(str, Enum):
    CONTENT_IDENTITY_CHANGED = "content_identity_changed"
    FILE_REVISION_CHANGED = "file_revision_changed"
    STREAM_SET_CHANGED = "stream_set_changed"
    STREAM_FACT_CHANGED = "stream_fact_changed"
    LOCATION_EXPECTATION_CHANGED = "location_expectation_changed"


@dataclass(frozen=True, slots=True)
class MediaBaselineUnverified:
    asset_id: EntityId
    purpose: MediaComparisonPurpose
    mismatches: tuple[()] = ()


@dataclass(frozen=True, slots=True)
class MediaBaselineMatch:
    asset_id: EntityId
    purpose: MediaComparisonPurpose
    mismatches: tuple[()] = ()


@dataclass(frozen=True, slots=True)
class MediaBaselineChanged:
    asset_id: EntityId
    purpose: MediaComparisonPurpose
    mismatches: tuple[MediaBaselineMismatchCode, ...]


MediaBaselineComparison: TypeAlias = (
    MediaBaselineUnverified | MediaBaselineMatch | MediaBaselineChanged
)
```

`ExpectedMediaLocation`是从Project持久URI/位置预期与本次ProjectSession-issued source context得到的closed view；`MediaLocationObservation`记录observer实际使用的同三元组。`LOCATION_EXPECTATION_CHANGED`当且仅当`uri`/`requested_uri`、`uri_kind`或`resolved_location_key`任一逐值不同，因而不需要message、path猜测或重新probe。`resolved_location_key`的规范与跨平台表示由baseline前置Contract版本化，不能是cwd相关临时字符串。

比较规则机械固定：

- 无expected baseline只可产生`MediaBaselineUnverified`；有baseline且全部location/content/revision/stream字段匹配只可产生`MediaBaselineMatch`；否则产生非空、规范排序的`MediaBaselineChanged`。
- `CONSUMPTION`下任何mismatch均阻塞；`RELINK_CANDIDATE`只允许“内容/revision/stream完全匹配、唯一差异为`LOCATION_EXPECTATION_CHANGED`”进入后继Relink prepare，Relink本身仍是独立Project事务。
- 无baseline的Relink候选仍为unverified；不得建立内容/revision预期。Import、Replace或明确接受才可通过closed baseline change建立它。
- `physical_streams`是该Asset一次观察的完整支持stream集合，按`container_stream_index`唯一升序；duplicate index或同index字段冲突唯一形成`INVALID + CONTRADICTORY_ASSET_EVIDENCE`。媒体中未被Program选择的其他物理stream可以保留在该Asset观察中，但不得形成`ProgramStreamEvidence`，也不得被扫描为替代binding。
- lightweight signature不是完整内容哈希；`match`只表示按版本化规则未发现变化。

### 7.3 dependency级stream/binding/decode evidence

```python
class MediaDecodeStatus(str, Enum):
    READY = "ready"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ProgramStreamEvidence:
    dependency: ProgramSourceDependency
    observed_container_stream_index: int | None
    decode_status: MediaDecodeStatus


@dataclass(frozen=True, slots=True)
class ProgramAssetEvidence:
    asset_id: EntityId
    expected_baseline: ExpectedAssetMediaBaselineView | None
    observation: AssetMediaObservation
    comparison: MediaBaselineComparison | None
    streams: tuple[ProgramStreamEvidence, ...]


@dataclass(frozen=True, slots=True)
class ProgramMediaEvidenceSet:
    set_id: EntityId
    revision: int
    program_correlation: ProgramInputCorrelation
    source_context_id: EntityId
    source_context_revision: int
    expected_media_set_id: EntityId
    expected_media_revision: int
    assets: tuple[ProgramAssetEvidence, ...]
```

一份set必须满足：

1. `assets`恰好覆盖Program dependency中的unique `asset_id`，按ID排序；同一Asset缺失、额外或重复分别是`MISSING_ASSET_EVIDENCE`、`UNEXPECTED_ASSET_EVIDENCE`、`DUPLICATE_ASSET_EVIDENCE`。
2. 同一`ProgramAssetEvidence`唯一承载该Asset的expected baseline、current observation与comparison；不得在每条video/audio dependency上复制。asset ID、baseline、observation或comparison互相不一致为`CONTRADICTORY_ASSET_EVIDENCE`。
3. 每个Program dependency在其Asset group中恰有一条逐值相同的`ProgramStreamEvidence.dependency`，无missing/extra/duplicate；跨Asset放置或引用另一Asset observation为contradictory evidence。
4. `AssetObservedMedia`要求comparison；非observed outcome不得携带comparison，且其全部stream evidence只允许`observed_container_stream_index=None + decode_status=UNKNOWN`，避免伪造下游错误。
5. dependency binding为`None`时index必须为`None`并产生`BINDING_MISSING`。有binding时只按其global index直接查`physical_streams`；index不存在为`BINDING_INDEX_MISMATCH`，存在后再逐值比较kind与optional format ID，绝不扫描替代流。
6. `decode_status`只在Asset observed且exact physical stream已按index定位后有意义；`FAILED/UNKNOWN`分别产生decode issue。

Program声明与physical stream的required/forbidden矩阵固定为：

| source kind | dependency必须有 | dependency必须无 | physical stream必须有 | physical stream必须无 |
| --- | --- | --- | --- | --- |
| VIDEO | `presentation_offset`、`frame_rate_mode`、`display_transform`；constant mode另需`frame_rate` | `declared_sample_rate` | video kind、`first_presentation_time`、`presentation_offset`、`frame_rate_mode`、`display_transform`、正coded width/height、正PAR；constant mode另需`frame_rate` | `sample_rate` |
| AUDIO | `presentation_offset`；`declared_sample_rate`可选 | `frame_rate_mode`、`frame_rate`、`display_transform` | audio kind、`first_presentation_time`、`presentation_offset`；`sample_rate`可观察为值或unknown | video cadence、display transform、coded raster、PAR |

`ProgramSourceFactField`是closed enum：`FIRST_PRESENTATION_TIME`、`PRESENTATION_OFFSET`、`DECLARED_DURATION`、`FRAME_RATE_MODE`、`FRAME_RATE`、`DISPLAY_TRANSFORM`、`DECLARED_SAMPLE_RATE`、`CODED_WIDTH_PIXELS`、`CODED_HEIGHT_PIXELS`、`PIXEL_ASPECT_RATIO`。`SOURCE_DECLARATION_MISMATCH`只由以下逐字段比较产生：

- 两类source：dependency `presentation_offset`对physical `presentation_offset`；dependency `declared_duration`非空时对physical `duration`；
- VIDEO：`frame_rate_mode`、conditional `frame_rate`与`VideoDisplayTransform`逐值比较；
- AUDIO：dependency `declared_sample_rate`非空时对physical `sample_rate`。

required physical字段为`None`时使用对应missing issue，不伪造mismatch：first presentation、presentation offset及conditional declared duration归`SOURCE_PRESENTATION_TIMING_MISSING`；cadence、conditional frame rate、display transform及conditional declared sample rate归`SOURCE_DECLARATION_FACT_MISSING`；coded raster与PAR使用各自specific code。字段存在且不等才是`SOURCE_DECLARATION_MISMATCH`。coded raster与PAR只判断required fact是否具备，不与Program中不存在的假字段比较。每个source-fact issue携带exact dependency、actual stream与一个`ProgramSourceFactField`，因此presentation offset、display transform、Relink结构比较、binding和全部media issue都可从冻结DTO机械计算，不依赖message、当前Project graph或重新probe。

### 7.4 capability evidence候选

```python
class CapabilityEvidenceScope(str, Enum):
    REALTIME = "realtime"
    OFFLINE = "offline"


class CapabilitySupport(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class CapabilityUnknownReason(str, Enum):
    NOT_OBSERVED = "not_observed"
    OBSERVATION_FAILED = "observation_failed"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True, slots=True)
class ProgramCapabilityEvidence:
    requirement: ProgramCapabilityRequirement
    scope: CapabilityEvidenceScope
    executor_id: EntityId
    executor_revision: int
    support: CapabilitySupport
    unknown_reason: CapabilityUnknownReason | None = None


@dataclass(frozen=True, slots=True)
class ProgramCapabilityEvidenceSet:
    set_id: EntityId
    revision: int
    consumer_kind: ConsumerKind
    scope: CapabilityEvidenceScope
    program_correlation: ProgramInputCorrelation
    media_observation_set_id: EntityId
    media_observation_revision: int
    requirements: tuple[ProgramCapabilityEvidence, ...]
```

规则：

- Preview只接受`REALTIME`，Export只接受`OFFLINE`。
- 每项exact requirement恰好一项evidence；结构缺失、重复、额外、requirement参数不等或support/reason组合矛盾一律`INVALID`，不按`kind`宽松匹配。尚未观察不是结构缺失：adapter必须提供exact requirement的`UNKNOWN + CapabilityUnknownReason` evidence，由环境判定形成`BLOCKED + CAPABILITY_UNKNOWN`。
- `SUPPORTED`/`UNSUPPORTED`不得携带`unknown_reason`；`UNKNOWN`必须携带。
- evidence只回答exact executor能否满足requirement，不修改requirement，也不包含provider默认options、GPU/PyAV/Qt对象或英文message。
- realtime deadline不足表现为该exact requirement在REALTIME evidence中`UNSUPPORTED`；offline支持仍可独立为`SUPPORTED`。
- provider/backend probe失败为`UNKNOWN/OBSERVATION_FAILED`，不能假设支持或自动换provider。

### 7.5 Preview专属evidence与policy

Preview候选输入至少包含：

```text
PreviewExecutionIntent: STILL / CONTINUOUS_PLAYBACK
PreviewAudioPolicy: REQUIRE_PROGRAM_AUDIO / EXPLICIT_VISUAL_ONLY
AudioDeviceAvailability: AVAILABLE / UNAVAILABLE / UNKNOWN
AudioDeviceUnknownReason: NOT_OBSERVED / OBSERVATION_FAILED / DEVICE_STATE_INDETERMINATE
```

候选`PreviewPolicySnapshot`是frozen/slotted DTO，字段固定为`policy_id`、非负`policy_revision`、`execution_intent`与`audio_policy`。候选`AudioDeviceEvidence`同样frozen/slotted，字段固定为`observation_id`、非负`observation_revision`、可空`selected_device_id`、`availability`与可空`unknown_reason`。

- `EXPLICIT_VISUAL_ONLY`只能来自用户明确操作或已明确保存的monitor-only policy，不由device error自动产生。
- visual-only不删除Program audio semantics、dependency或capability requirement；Preview final result可ready，但必须携带typed notice `VISUAL_ONLY_ACTIVE`并持续投影。
- `UNKNOWN`必须携带closed `AudioDeviceUnknownReason`，其他availability禁止携带；不得从device message推断状态。
- `REQUIRE_PROGRAM_AUDIO + UNAVAILABLE`为blocked，Recovery同时列出独立的`RETRY_AUDIO_DEVICE`与`ENTER_VISUAL_ONLY`；两个动作不能互相冒充。
- `STILL`不授权后续连续播放；Play必须形成覆盖连续scope的新request。

### 7.6 Export专属frozen request、capability与target evidence

Export-owned候选`FrozenDeliveryRequest`至少冻结：

```text
request_id / request_revision
program: exact ProgramEvaluationSuccess（内含query/range/correlation）
source_context_id / source_context_revision
exact accepted media baseline view and matched media revision signatures used as the frozen execution requirement
container / video codec / audio codec
output size / exact frame rate / color contract / quality
audio layout / caption delivery policy
explicit profile、provider_id/provider_revision与resolved_spec
exact target set、TargetWriteIntent与overwrite authorization
```

它不得冻结current Project引用、当前标签selector或旧ExportPlan节目partition。原冻结请求Retry可以产生新的preflight request/execution identity与fresh observation revision，但新观察必须匹配上述同一冻结media revision requirement；不得读取或接受新媒体来修补旧请求。现有profile/spec/grid/revision/backend primitive可以在Program-based vNext中复用，但节目选择只来自Program结果。

Export专属target evidence必须以closed DTO表达：

```text
TargetKind: ABSENT / EXISTING_FILE / EXISTING_OTHER / UNKNOWN
TargetWriteIntent: NO_OVERWRITE / ALLOW_OVERWRITE
TargetConflictReason: OVERWRITE_INTENT_FORBIDS_EXISTING_FILE / NON_REPLACEABLE_TARGET_KIND
TargetDirectoryStatus: AVAILABLE / MISSING / NOT_DIRECTORY / UNKNOWN
TargetPermissionStatus: ALLOWED / DENIED / UNKNOWN
TargetObservationUnknownField: TARGET_KIND / CURRENT_FILE_SIGNATURE / DIRECTORY / PERMISSION / AVAILABLE_BYTES
TargetObservationUnknownReason: NOT_OBSERVED / OBSERVATION_FAILED / INDETERMINATE
available bytes: non-negative integer or unknown
required-space estimate: proven lower bound + optional conservative upper bound
OverwriteAuthorizationStatus: ABSENT / CONFIRMED
confirmed target signature and current target signature
```

候选`TargetObservationSet`是frozen/slotted DTO，字段固定为非空`set_id`、非负`revision`与按target index规范排序的`targets`；其identity/revision只由export target observer发行。任一target字段为`UNKNOWN`时必须携带对应closed field/reason，非unknown禁止携带。`OverwriteAuthorizationStatus.ABSENT`禁止confirmed signature，`CONFIRMED`必须携带确认时exact file signature。

required-space不能无依据声称exact。候选`RequiredSpaceEstimateMethod`只含`PROFILE_LOWER_BOUND_V0_1`与`PROFILE_CONSERVATIVE_RANGE_V0_1`；前者必须令upper bound为`None`，后者必须提供upper bound。`RequiredSpaceEstimate`携带该method、非负`lower_bound_bytes`与可空`conservative_upper_bound_bytes`，后者存在时必须不小于lower bound：available低于lower bound才是`TARGET_SPACE_INSUFFICIENT`；available不低于已知upper bound才可证明通过；其余区间或upper bound未知均是`TARGET_SPACE_REQUIREMENT_UNKNOWN`并阻塞。具体估计公式由后继Export Contract版本化，不靠message。

target kind、intent、authorization与stale的机械互斥表如下。先按phase分区；fresh evaluator再按kind分区，仅`EXISTING_FILE`读取required current signature，且signature已知后才读取intent与authorization。各行谓词本身互斥，不依赖表序或优先级消歧：

| phase | fresh/expected条件 | 唯一结论 | 明确禁止同时产生 |
| --- | --- | --- | --- |
| result acceptance | 已形成result的actual target observation set identity/revision不等于外部expected | `STALE + TARGET_OBSERVATION_CHANGED`；不重新运行旧result的target evaluator | `TARGET_CONFLICT`、`TARGET_OVERWRITE_AUTHORIZATION_REQUIRED` |
| fresh evaluator | `TargetKind.UNKNOWN` | `BLOCKED + TARGET_OBSERVATION_UNKNOWN(TARGET_KIND)` | conflict、authorization required、ready |
| fresh evaluator | `TargetKind.ABSENT` | 不产生target-kind/overwrite issue，继续directory/permission/space等正交检查 | conflict、authorization required |
| fresh evaluator | `TargetKind.EXISTING_FILE`且required current signature为unknown | `BLOCKED + TARGET_OBSERVATION_UNKNOWN(CURRENT_FILE_SIGNATURE)`并携带closed reason | conflict、authorization required、ready |
| fresh evaluator | `TargetKind.EXISTING_FILE`且required current signature已知，`TargetWriteIntent.NO_OVERWRITE` | `BLOCKED + TARGET_CONFLICT(OVERWRITE_INTENT_FORBIDS_EXISTING_FILE)` | authorization required |
| fresh evaluator | `TargetKind.EXISTING_FILE`且required current signature已知，`TargetWriteIntent.ALLOW_OVERWRITE + CONFIRMED`且confirmed signature逐值等于current signature | 不产生target-kind/overwrite issue，继续其他检查 | conflict、authorization required |
| fresh evaluator | `TargetKind.EXISTING_FILE`且required current signature已知，`TargetWriteIntent.ALLOW_OVERWRITE`且authorization absent或confirmed signature不等 | `BLOCKED + TARGET_OVERWRITE_AUTHORIZATION_REQUIRED` | conflict |
| fresh evaluator | `TargetKind.EXISTING_OTHER`或其他不可覆盖kind | `BLOCKED + TARGET_CONFLICT(NON_REPLACEABLE_TARGET_KIND)` | authorization required |

因此`TARGET_CONFLICT`只表达kind/intent冲突；`TARGET_OVERWRITE_AUTHORIZATION_REQUIRED`只表达可覆盖existing file的授权缺失或签名不等；`TARGET_OBSERVATION_CHANGED`只表达已形成result的acceptance失败。三者没有共同输入域。

不支持的container/video/audio/size/frame-rate/color/quality/caption组合逐项形成typed issue。provider evidence只接受或拒绝冻结provider/spec；观察到另一provider可用不能使原request ready。目标观察可以I/O，但纯Export preflight只消费冻结值。

## 8. Result、status与typed issue模型

### 8.1 四态与phase唯一分类

```python
class ConsumerPreflightStatus(str, Enum):
    READY = "ready"
    BLOCKED = "blocked"
    STALE = "stale"
    INVALID = "invalid"
```

| phase | 输入情况 | 唯一结果 | 禁止的另一分类 |
| --- | --- | --- | --- |
| DTO构造 | 字段类型、局部enum/数值或单DTO required/forbidden组合错误 | constructor `TypeError`/`ValueError`；尚无request/result | 不构造`INVALID_REQUEST_SHAPE`结果 |
| request内部组合 | 各DTO局部合法，但consumer kind、Program、set、asset/source/requirement覆盖、component correlation或§6.3 consumer-specific重复字段互相矛盾 | `INVALID` | 不叫stale/blocked |
| same-owner revision | common request内部shared component owner identity相同，但actual revision小于或大于root声明 | `INVALID + COMPONENT_REVISION_MISMATCH + OLDER/AHEAD` | 不叫stale；不接受“较新也可用”；consumer专属字段走§6.3唯一code |
| foreign origin component | common request内部shared component来自另一tab/session/runtime/source-context owner | `INVALID + FOREIGN_ORIGIN_COMPONENT` | 不叫stale；不得跨origin比较裸revision；consumer专属字段走§6.3唯一code |
| 纯环境判定 | request组合合法，媒体/capability/device/Delivery/target事实不满足或未知 | `BLOCKED` | 不冒充Program unsupported/unknown |
| result acceptance | 已形成的ready/blocked/invalid result与调用方当前或冻结expected correlation不等 | 新`STALE` result | 不重新评价为invalid/blocked |
| result acceptance | 完整correlation逐值相等 | 原result不变 | 不生成stale |

因此纯evaluator只产生`READY/BLOCKED/INVALID`；`STALE`只由acceptance comparator产生。外层acceptance具有最终否决权，但不存在同一phase的`STALE > INVALID`竞赛：先evaluate，后accept；accept mismatch时只返回stale，否则保留原status。

本文不增加顶级`UNSUPPORTED`或`UNKNOWN`。Semantic failure不进入preflight；capability unsupported/unknown与observation unknown均是typed blocked issue。所有候选DTO必须frozen/slotted/closed，禁止开放payload、任意对象或message决策。

### 8.2 合法可构造的result union

```python
@dataclass(frozen=True, slots=True)
class ProgramPreflightReady:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[()] = ()
    status: ConsumerPreflightStatus = field(init=False, default=READY)


@dataclass(frozen=True, slots=True)
class ProgramPreflightBlocked:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[ProgramPreflightBlockedIssue, ...]
    status: ConsumerPreflightStatus = field(init=False, default=BLOCKED)


@dataclass(frozen=True, slots=True)
class ProgramPreflightInvalid:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[ProgramPreflightInvalidIssue, ...]
    status: ConsumerPreflightStatus = field(init=False, default=INVALID)


@dataclass(frozen=True, slots=True)
class ProgramPreflightStale:
    correlation: ConsumerPreflightCorrelation
    expected_correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[ProgramPreflightStaleIssue, ...]
    status: ConsumerPreflightStatus = field(init=False, default=STALE)


ProgramConsumerPreflightResult: TypeAlias = (
    ProgramPreflightReady
    | ProgramPreflightBlocked
    | ProgramPreflightInvalid
    | ProgramPreflightStale
)
```

`ProgramPreflightInvalid`不是捕获constructor异常的万能envelope。它只接收已经合法构造的root correlation和exact Program success，再用closed issues表达跨DTO组合违约，因此可合法、确定地构造。blocked/invalid/stale issues非空；ready为空。四者都回传exact Program success，且不返回partial renderer instruction、fallback或callback。

Preview与Export各自定义同形的四个concrete result member，并显式建立：

```python
PreviewPreflightResult: TypeAlias = (
    PreviewPreflightReady | PreviewPreflightBlocked
    | PreviewPreflightInvalid | PreviewPreflightStale
)
ExportPreflightResult: TypeAlias = (
    ExportPreflightReady | ExportPreflightBlocked
    | ExportPreflightInvalid | ExportPreflightStale
)
```

Preview/Export ready要求shared ready且专属blocking issue为空；blocked是shared blocked或专属blocked；invalid是合法request root上的shared/专属组合违约；stale必须保存actual与expected完整专属correlation。Preview ready可带closed `VISUAL_ONLY_ACTIVE` notice，Export ready不得带隐式设置修正。

### 8.3 closed shared invalid/stale issues

```python
class ProgramPreflightInvalidCode(str, Enum):
    CONSUMER_KIND_MISMATCH = "consumer_kind_mismatch"
    CORRELATION_COMPONENT_MISMATCH = "correlation_component_mismatch"
    FOREIGN_ORIGIN_COMPONENT = "foreign_origin_component"
    COMPONENT_REVISION_MISMATCH = "component_revision_mismatch"
    MISSING_ASSET_EVIDENCE = "missing_asset_evidence"
    DUPLICATE_ASSET_EVIDENCE = "duplicate_asset_evidence"
    UNEXPECTED_ASSET_EVIDENCE = "unexpected_asset_evidence"
    CONTRADICTORY_ASSET_EVIDENCE = "contradictory_asset_evidence"
    MISSING_STREAM_EVIDENCE = "missing_stream_evidence"
    DUPLICATE_STREAM_EVIDENCE = "duplicate_stream_evidence"
    UNEXPECTED_STREAM_EVIDENCE = "unexpected_stream_evidence"
    CONTRADICTORY_STREAM_EVIDENCE = "contradictory_stream_evidence"
    MISSING_CAPABILITY_EVIDENCE = "missing_capability_evidence"
    DUPLICATE_CAPABILITY_EVIDENCE = "duplicate_capability_evidence"
    UNEXPECTED_CAPABILITY_EVIDENCE = "unexpected_capability_evidence"
    CONTRADICTORY_CAPABILITY_EVIDENCE = "contradictory_capability_evidence"


class ConsumerPreflightCorrelationField(str, Enum):
    CONSUMER_KIND = "consumer_kind"
    REQUEST_ID = "request_id"
    REQUEST_REVISION = "request_revision"
    TAB_ID = "tab_id"
    SESSION_ID = "session_id"
    RUNTIME_ID = "runtime_id"
    RUNTIME_GENERATION = "runtime_generation"
    CONSUMER_GENERATION = "consumer_generation"
    PROGRAM_CORRELATION = "program_correlation"
    PROGRAM_QUERY = "program_query"
    SOURCE_CONTEXT_ID = "source_context_id"
    SOURCE_CONTEXT_REVISION = "source_context_revision"
    EXPECTED_MEDIA_SET_ID = "expected_media_set_id"
    EXPECTED_MEDIA_REVISION = "expected_media_revision"
    MEDIA_OBSERVATION_SET_ID = "media_observation_set_id"
    MEDIA_OBSERVATION_REVISION = "media_observation_revision"
    CAPABILITY_OBSERVATION_SET_ID = "capability_observation_set_id"
    CAPABILITY_OBSERVATION_REVISION = "capability_observation_revision"
    POLICY_ID = "policy_id"
    POLICY_REVISION = "policy_revision"


class CorrelationComponentOwnerKind(str, Enum):
    PROGRAM = "program"
    SOURCE_CONTEXT = "source_context"
    EXPECTED_MEDIA = "expected_media"
    MEDIA_OBSERVATION = "media_observation"
    CAPABILITY_OBSERVATION = "capability_observation"
    POLICY = "policy"


class RevisionRelation(str, Enum):
    OLDER = "older"
    AHEAD = "ahead"


class ProgramPreflightStaleCode(str, Enum):
    REQUEST_SUPERSEDED = "request_superseded"
    ORIGIN_SUPERSEDED = "origin_superseded"
    RUNTIME_GENERATION_CHANGED = "runtime_generation_changed"
    CONSUMER_GENERATION_CHANGED = "consumer_generation_changed"
    PROGRAM_CORRELATION_CHANGED = "program_correlation_changed"
    SOURCE_CONTEXT_CHANGED = "source_context_changed"
    EXPECTED_MEDIA_CHANGED = "expected_media_changed"
    MEDIA_OBSERVATION_CHANGED = "media_observation_changed"
    CAPABILITY_OBSERVATION_CHANGED = "capability_observation_changed"
    POLICY_CHANGED = "policy_changed"
```

逐code字段组合固定如下；result本身保存完整correlation/program，issue不得复制开放value：

| code | 唯一issue DTO | 必有字段 |
| --- | --- | --- |
| `CONSUMER_KIND_MISMATCH`、`CORRELATION_COMPONENT_MISMATCH` | `ProgramPreflightCombinationIssue` | code、closed `ConsumerPreflightCorrelationField` |
| `FOREIGN_ORIGIN_COMPONENT` | `ProgramPreflightOriginIssue` | code、field、expected owner ID、actual owner ID |
| `COMPONENT_REVISION_MISMATCH` | `ProgramPreflightRevisionIssue` | code、owner kind/ID、expected revision、actual revision、`RevisionRelation` |
| `MISSING/DUPLICATE/UNEXPECTED/CONTRADICTORY_ASSET_EVIDENCE` | `ProgramPreflightAssetSetIssue` | code、asset ID |
| `MISSING/DUPLICATE/UNEXPECTED/CONTRADICTORY_STREAM_EVIDENCE` | `ProgramPreflightStreamSetIssue` | code、exact `ProgramSourceKey` |
| `MISSING/DUPLICATE/UNEXPECTED/CONTRADICTORY_CAPABILITY_EVIDENCE` | `ProgramPreflightCapabilitySetIssue` | code、exact `ProgramCapabilityRequirement` |
| 任一common stale code | `ProgramPreflightStaleIssue` | code；actual/expected完整correlation由stale result承载 |

```python
ProgramPreflightInvalidIssue: TypeAlias = (
    ProgramPreflightCombinationIssue
    | ProgramPreflightOriginIssue
    | ProgramPreflightRevisionIssue
    | ProgramPreflightAssetSetIssue
    | ProgramPreflightStreamSetIssue
    | ProgramPreflightCapabilitySetIssue
)
```

### 8.4 closed shared blocked issues

```python
class ProgramPreflightBlockedCode(str, Enum):
    MEDIA_MISSING = "media_missing"
    MEDIA_OFFLINE = "media_offline"
    MEDIA_CHANGED = "media_changed"
    MEDIA_OBSERVATION_UNKNOWN = "media_observation_unknown"
    MEDIA_OBSERVATION_FAILED = "media_observation_failed"
    MEDIA_DECODE_FAILED = "media_decode_failed"
    MEDIA_DECODE_UNKNOWN = "media_decode_unknown"
    BINDING_MISSING = "binding_missing"
    BINDING_INDEX_MISMATCH = "binding_index_mismatch"
    BINDING_KIND_MISMATCH = "binding_kind_mismatch"
    BINDING_FORMAT_ID_MISMATCH = "binding_format_id_mismatch"
    SOURCE_PRESENTATION_TIMING_MISSING = "source_presentation_timing_missing"
    SOURCE_DECLARATION_FACT_MISSING = "source_declaration_fact_missing"
    SOURCE_DECLARATION_MISMATCH = "source_declaration_mismatch"
    VIDEO_CODED_RASTER_MISSING = "video_coded_raster_missing"
    VIDEO_PIXEL_ASPECT_RATIO_MISSING = "video_pixel_aspect_ratio_missing"
    CAPABILITY_UNSUPPORTED = "capability_unsupported"
    CAPABILITY_UNKNOWN = "capability_unknown"
```

| code | 唯一issue DTO | 必有字段/组合 |
| --- | --- | --- |
| `MEDIA_MISSING/OFFLINE/OBSERVATION_UNKNOWN/OBSERVATION_FAILED` | `ProgramPreflightAssetStateIssue` | code、asset ID |
| `MEDIA_CHANGED` | `ProgramPreflightAssetChangedIssue` | code、asset ID、exact `MediaBaselineChanged` |
| `MEDIA_DECODE_FAILED/UNKNOWN` | `ProgramPreflightDecodeIssue` | code、exact source、observed global index、decode status |
| `BINDING_MISSING` | `ProgramPreflightBindingMissingIssue` | code、source、exact dependency（binding为None） |
| `BINDING_INDEX_MISMATCH` | `ProgramPreflightBindingMismatchIssue` | code、source、expected binding、actual stream=`None` |
| `BINDING_KIND_MISMATCH/FORMAT_ID_MISMATCH` | `ProgramPreflightBindingMismatchIssue` | code、source、expected binding、exact actual `PhysicalStreamSignature` |
| `SOURCE_PRESENTATION_TIMING_MISSING`、`SOURCE_DECLARATION_FACT_MISSING`、`SOURCE_DECLARATION_MISMATCH`、`VIDEO_CODED_RASTER_MISSING`、`VIDEO_PIXEL_ASPECT_RATIO_MISSING` | `ProgramPreflightSourceFactIssue` | code、exact dependency、exact actual stream、closed `ProgramSourceFactField`；各code只接受§7.3限定字段 |
| `CAPABILITY_UNSUPPORTED` | `ProgramPreflightCapabilityUnsupportedIssue` | code、exact requirement、scope、executor ID/revision |
| `CAPABILITY_UNKNOWN` | `ProgramPreflightCapabilityUnknownIssue` | code、exact requirement、scope、executor ID/revision、**必有`CapabilityUnknownReason`** |

```python
ProgramPreflightBlockedIssue: TypeAlias = (
    ProgramPreflightAssetStateIssue
    | ProgramPreflightAssetChangedIssue
    | ProgramPreflightDecodeIssue
    | ProgramPreflightBindingMissingIssue
    | ProgramPreflightBindingMismatchIssue
    | ProgramPreflightSourceFactIssue
    | ProgramPreflightCapabilityUnsupportedIssue
    | ProgramPreflightCapabilityUnknownIssue
)
```

不存在一个带万能optional字段的`ProgramPreflightSourceIssue`。每个code只允许上表形状；`CAPABILITY_UNKNOWN`缺少reason或unsupported携带reason在DTO constructor阶段拒绝。

### 8.5 Consumer专属closed union

Preview codes：

```text
PreviewPreflightBlockedCode: PREVIEW_REALTIME_DEADLINE_UNSUPPORTED、PREVIEW_AUDIO_DEVICE_UNAVAILABLE、PREVIEW_AUDIO_DEVICE_UNKNOWN
PreviewPreflightInvalidCode: PREVIEW_COMMON_CORRELATION_MISMATCH、PREVIEW_POLICY_CORRELATION_MISMATCH、PREVIEW_AUDIO_DEVICE_EVIDENCE_CORRELATION_MISMATCH
PreviewPreflightStaleCode: PREVIEW_AUDIO_DEVICE_OBSERVATION_CHANGED
PreviewPreflightNoticeCode: VISUAL_ONLY_ACTIVE
```

Preview device issue必须携带exact device observation identity/revision与policy；deadline issue携带exact Program requirement和realtime executor；三类Preview correlation mismatch都只在内部组合phase产生。候选aliases固定为：

| code/family | 唯一issue DTO | 必有字段/组合 |
| --- | --- | --- |
| `PREVIEW_REALTIME_DEADLINE_UNSUPPORTED` | `PreviewRealtimeIssue` | code、exact Program requirement、realtime executor ID/revision |
| `PREVIEW_AUDIO_DEVICE_UNAVAILABLE` | `PreviewAudioDeviceIssue` | code、exact `AudioDeviceEvidence(UNAVAILABLE)`、exact Preview policy |
| `PREVIEW_AUDIO_DEVICE_UNKNOWN` | `PreviewAudioDeviceIssue` | code、exact `AudioDeviceEvidence(UNKNOWN + AudioDeviceUnknownReason)`、exact Preview policy |
| `PREVIEW_COMMON_CORRELATION_MISMATCH` | `PreviewCommonCorrelationMismatchIssue` | 固定code、expected `correlation.common`、actual `common_request.correlation` |
| `PREVIEW_POLICY_CORRELATION_MISMATCH` | `PreviewPolicyCorrelationMismatchIssue` | 固定code、expected policy ID/revision、actual policy ID/revision |
| `PREVIEW_AUDIO_DEVICE_EVIDENCE_CORRELATION_MISMATCH` | `PreviewAudioDeviceEvidenceCorrelationMismatchIssue` | 固定code、expected observation ID/revision、actual observation ID/revision |
| `PREVIEW_AUDIO_DEVICE_OBSERVATION_CHANGED` | `PreviewAudioDeviceStaleIssue` | code；actual/expected完整`PreviewPreflightCorrelation`由stale result承载 |
| `VISUAL_ONLY_ACTIVE` | `PreviewVisualOnlyNotice` | code、exact explicit policy ID/revision |

```python
PreviewPreflightBlockedIssue: TypeAlias = (
    ProgramPreflightBlockedIssue | PreviewRealtimeIssue | PreviewAudioDeviceIssue
)
PreviewPreflightInvalidIssue: TypeAlias = (
    ProgramPreflightInvalidIssue
    | PreviewCommonCorrelationMismatchIssue
    | PreviewPolicyCorrelationMismatchIssue
    | PreviewAudioDeviceEvidenceCorrelationMismatchIssue
)
PreviewPreflightStaleIssue: TypeAlias = (
    ProgramPreflightStaleIssue | PreviewAudioDeviceStaleIssue
)
PreviewPreflightNotice: TypeAlias = PreviewVisualOnlyNotice
```

Export codes：

```text
ExportPreflightBlockedCode: EXPORT_EMPTY_PROGRAM、DELIVERY_CONTAINER_UNSUPPORTED、
         DELIVERY_VIDEO_CODEC_UNSUPPORTED、DELIVERY_AUDIO_CODEC_UNSUPPORTED、
         DELIVERY_SIZE_UNSUPPORTED、DELIVERY_FRAME_RATE_UNSUPPORTED、
         DELIVERY_COLOR_UNSUPPORTED、DELIVERY_QUALITY_UNSUPPORTED、
         DELIVERY_AUDIO_LAYOUT_UNSUPPORTED、DELIVERY_CAPTION_UNSUPPORTED、
         DELIVERY_PROVIDER_UNSUPPORTED、
         TARGET_CONFLICT、TARGET_DIRECTORY_UNAVAILABLE、TARGET_PERMISSION_DENIED、
         TARGET_SPACE_INSUFFICIENT、TARGET_SPACE_REQUIREMENT_UNKNOWN、
         TARGET_OBSERVATION_UNKNOWN、TARGET_OVERWRITE_AUTHORIZATION_REQUIRED
ExportPreflightInvalidCode: EXPORT_COMMON_CORRELATION_MISMATCH、EXPORT_DELIVERY_REQUEST_CORRELATION_MISMATCH、EXPORT_PROGRAM_MISMATCH、EXPORT_SOURCE_CONTEXT_MISMATCH、EXPORT_PROVIDER_EVIDENCE_MISMATCH、EXPORT_TARGET_OBSERVATION_CORRELATION_MISMATCH
ExportPreflightStaleCode: DELIVERY_REQUEST_CHANGED、TARGET_OBSERVATION_CHANGED
```

逐code字段组合固定如下。每个Delivery字段使用独立DTO与`FrozenDeliveryRequest`中对应的强类型值，不存在`object`、dict或字符串payload：

| code/family | 唯一issue DTO | 必有字段/组合 |
| --- | --- | --- |
| `EXPORT_EMPTY_PROGRAM` | `ExportEmptyProgramIssue` | code、exact Program query与`is_empty=True` |
| `DELIVERY_CONTAINER_UNSUPPORTED` | `ExportContainerIssue` | code、冻结container值、provider spec ID/revision |
| `DELIVERY_VIDEO_CODEC_UNSUPPORTED` | `ExportVideoCodecIssue` | code、冻结video codec值、provider spec ID/revision |
| `DELIVERY_AUDIO_CODEC_UNSUPPORTED` | `ExportAudioCodecIssue` | code、冻结audio codec值、provider spec ID/revision |
| `DELIVERY_SIZE_UNSUPPORTED` | `ExportSizeIssue` | code、冻结宽高、Program Canvas intent、provider spec ID/revision |
| `DELIVERY_FRAME_RATE_UNSUPPORTED` | `ExportFrameRateIssue` | code、冻结exact `FrameRate`、Program edit rate、provider spec ID/revision |
| `DELIVERY_COLOR_UNSUPPORTED` | `ExportColorIssue` | code、冻结color contract、provider spec ID/revision |
| `DELIVERY_QUALITY_UNSUPPORTED` | `ExportQualityIssue` | code、冻结quality值、provider spec ID/revision |
| `DELIVERY_AUDIO_LAYOUT_UNSUPPORTED` | `ExportAudioLayoutIssue` | code、冻结audio layout、provider spec ID/revision |
| `DELIVERY_CAPTION_UNSUPPORTED` | `ExportCaptionIssue` | code、冻结caption policy、provider spec ID/revision |
| `DELIVERY_PROVIDER_UNSUPPORTED` | `ExportProviderIssue` | code、冻结provider identity/revision与exact spec |
| `EXPORT_COMMON_CORRELATION_MISMATCH` | `ExportCommonCorrelationMismatchIssue` | 固定code、expected `correlation.common`、actual `common_request.correlation` |
| `EXPORT_DELIVERY_REQUEST_CORRELATION_MISMATCH` | `ExportDeliveryRequestCorrelationMismatchIssue` | 固定code、expected common policy pair与delivery pair、actual frozen request ID/revision |
| `EXPORT_PROGRAM_MISMATCH` | `ExportProgramMismatchIssue` | 固定code、expected与actual exact `ProgramEvaluationSuccess` |
| `EXPORT_SOURCE_CONTEXT_MISMATCH` | `ExportSourceContextMismatchIssue` | 固定code、expected与actual source-context ID/revision |
| `EXPORT_PROVIDER_EVIDENCE_MISMATCH` | `ExportProviderEvidenceMismatchIssue` | 固定code、expected与actual provider ID/revision/resolved spec |
| `EXPORT_TARGET_OBSERVATION_CORRELATION_MISMATCH` | `ExportTargetObservationCorrelationMismatchIssue` | 固定code、expected与actual target observation set ID/revision |
| `TARGET_CONFLICT` | `ExportTargetConflictIssue` | code、target index、exact fresh target kind、`TargetWriteIntent`、closed `TargetConflictReason`；不含authorization字段 |
| `TARGET_DIRECTORY_UNAVAILABLE` | `ExportTargetDirectoryIssue` | code、target index、exact directory outcome |
| `TARGET_PERMISSION_DENIED` | `ExportTargetPermissionIssue` | code、target index、exact permission outcome |
| `TARGET_SPACE_INSUFFICIENT` | `ExportTargetSpaceIssue` | code、target index、available bytes、exact `RequiredSpaceEstimate`；available低于lower bound |
| `TARGET_SPACE_REQUIREMENT_UNKNOWN` | `ExportTargetSpaceIssue` | code、target index、available bytes或unknown、exact estimate；尚不能证明满足或不足 |
| `TARGET_OBSERVATION_UNKNOWN` | `ExportTargetObservationIssue` | code、target index、closed unknown field/reason |
| `TARGET_OVERWRITE_AUTHORIZATION_REQUIRED` | `ExportTargetAuthorizationIssue` | code、target index、固定`EXISTING_FILE + ALLOW_OVERWRITE`、fresh signature、authorization status、可空confirmed signature；不含conflict reason |
| `DELIVERY_REQUEST_CHANGED` | `ExportDeliveryStaleIssue` | code；actual/expected完整`ExportPreflightCorrelation`由stale result承载 |
| `TARGET_OBSERVATION_CHANGED` | `ExportTargetStaleIssue` | code；actual/expected完整`ExportPreflightCorrelation`由stale result承载 |

候选aliases固定为：

```python
ExportDeliveryIssue: TypeAlias = (
    ExportContainerIssue | ExportVideoCodecIssue | ExportAudioCodecIssue
    | ExportSizeIssue | ExportFrameRateIssue | ExportColorIssue
    | ExportQualityIssue | ExportAudioLayoutIssue | ExportCaptionIssue
)
ExportTargetIssue: TypeAlias = (
    ExportTargetConflictIssue | ExportTargetDirectoryIssue
    | ExportTargetPermissionIssue | ExportTargetSpaceIssue
    | ExportTargetObservationIssue | ExportTargetAuthorizationIssue
)
```

```python
ExportPreflightBlockedIssue: TypeAlias = (
    ProgramPreflightBlockedIssue
    | ExportEmptyProgramIssue | ExportDeliveryIssue
    | ExportProviderIssue | ExportTargetIssue
)
ExportPreflightInvalidIssue: TypeAlias = (
    ProgramPreflightInvalidIssue
    | ExportCommonCorrelationMismatchIssue
    | ExportDeliveryRequestCorrelationMismatchIssue
    | ExportProgramMismatchIssue
    | ExportSourceContextMismatchIssue
    | ExportProviderEvidenceMismatchIssue
    | ExportTargetObservationCorrelationMismatchIssue
)
ExportPreflightStaleIssue: TypeAlias = (
    ProgramPreflightStaleIssue | ExportDeliveryStaleIssue | ExportTargetStaleIssue
)
```

上述consumer-specific invalid DTO的表列字段全部required，且每个class的`code`固定为`init=False`；其他行字段全部forbidden，不允许用optional万能DTO合并。`PreviewPreflightInvalid.issues`与`ExportPreflightInvalid.issues`分别只能使用对应closed alias，因此这些内部违约已经进入各自result union。

`TARGET_OBSERVATION_CHANGED`只属于result acceptance的stale。fresh target按§7.6互斥表判定：kind/intent冲突只能是`TARGET_CONFLICT`，可覆盖file的授权缺失/签名不等只能是`TARGET_OVERWRITE_AUTHORIZATION_REQUIRED`；两者不得在同一phase互换。

### 8.6 Recovery action owner与code总映射

```python
# movix.preflight
class ProgramMediaRecoveryAction(str, Enum):
    RETRY_MEDIA = "retry_media"
    RECHECK_MEDIA = "recheck_media"
    RELINK = "relink"
    REPLACE = "replace"
    RESELECT_STREAM = "reselect_stream"
    SHOW_MEDIA_DETAILS = "show_media_details"

# movix.app
class PreviewRecoveryAction(str, Enum):
    NEW_PREVIEW_REQUEST = "new_preview_request"
    RECHECK_PREVIEW_CAPABILITY = "recheck_preview_capability"
    RETRY_AUDIO_DEVICE = "retry_audio_device"
    CHANGE_AUDIO_DEVICE = "change_audio_device"
    ENTER_VISUAL_ONLY = "enter_visual_only"
    EXIT_VISUAL_ONLY = "exit_visual_only"
    CHANGE_PREVIEW_POLICY = "change_preview_policy"
    SHOW_PREVIEW_DETAILS = "show_preview_details"

# movix.export
class ExportRecoveryAction(str, Enum):
    NEW_EXPORT_REQUEST = "new_export_request"
    RECHECK_PROVIDER_CAPABILITY = "recheck_provider_capability"
    RECHECK_TARGET = "recheck_target"
    CHANGE_DELIVERY_SETTINGS = "change_delivery_settings"
    CHANGE_PROVIDER = "change_provider"
    CHANGE_TARGET = "change_target"
    CHANGE_TARGET_WRITE_INTENT = "change_target_write_intent"
    FIX_DIRECTORY = "fix_directory"
    FIX_PERMISSION = "fix_permission"
    FREE_SPACE = "free_space"
    RECONFIRM_OVERWRITE = "reconfirm_overwrite"
    SHOW_EXPORT_DETAILS = "show_export_details"
```

这些enum只拥有typed恢复**建议词汇与规范映射**，不拥有动作执行或Project commit。`RELINK`当前由既有app command路由进入editing closed prepare与唯一ProjectSession commit；`REPLACE/RESELECT_STREAM`等其他动作仍须在获得Product授权后沿同一边界接入。当前preflight不提供Accept动作，device动作由app执行，Delivery/provider/target动作由export coordination执行。preflight result本身不得调用任何动作。

共同media code的唯一映射：

| code | exact actions |
| --- | --- |
| `MEDIA_MISSING` | `RECHECK_MEDIA, RELINK, REPLACE, SHOW_MEDIA_DETAILS` |
| `MEDIA_OFFLINE` | `RETRY_MEDIA, RECHECK_MEDIA, RELINK, SHOW_MEDIA_DETAILS` |
| `MEDIA_CHANGED` | `RECHECK_MEDIA, RELINK, REPLACE, SHOW_MEDIA_DETAILS` |
| `MEDIA_OBSERVATION_UNKNOWN`、`MEDIA_OBSERVATION_FAILED` | `RECHECK_MEDIA, SHOW_MEDIA_DETAILS` |
| `MEDIA_DECODE_FAILED` | `RETRY_MEDIA, RECHECK_MEDIA, SHOW_MEDIA_DETAILS` |
| `MEDIA_DECODE_UNKNOWN` | `RECHECK_MEDIA, SHOW_MEDIA_DETAILS` |
| `BINDING_MISSING` | `RESELECT_STREAM, SHOW_MEDIA_DETAILS` |
| `BINDING_INDEX_MISMATCH`、`BINDING_KIND_MISMATCH`、`BINDING_FORMAT_ID_MISMATCH` | `RECHECK_MEDIA, RELINK, RESELECT_STREAM, SHOW_MEDIA_DETAILS` |
| `SOURCE_PRESENTATION_TIMING_MISSING`、`SOURCE_DECLARATION_FACT_MISSING`、`SOURCE_DECLARATION_MISMATCH`、`VIDEO_CODED_RASTER_MISSING`、`VIDEO_PIXEL_ASPECT_RATIO_MISSING` | `RECHECK_MEDIA, RELINK, REPLACE, SHOW_MEDIA_DETAILS` |

共同`CAPABILITY_UNKNOWN/UNSUPPORTED`没有shared media recovery action；它们必须按final consumer进入下列app或export映射，不能错误投影为Relink/Replace等媒体动作。

Preview专属code的唯一映射：

| code | exact actions |
| --- | --- |
| 任一`ProgramPreflightStaleCode`或`PREVIEW_AUDIO_DEVICE_OBSERVATION_CHANGED` | `NEW_PREVIEW_REQUEST` |
| 任一`ProgramPreflightInvalidCode` | `SHOW_PREVIEW_DETAILS` |
| `PREVIEW_COMMON_CORRELATION_MISMATCH`、`PREVIEW_POLICY_CORRELATION_MISMATCH`、`PREVIEW_AUDIO_DEVICE_EVIDENCE_CORRELATION_MISMATCH` | `SHOW_PREVIEW_DETAILS` |
| `CAPABILITY_UNKNOWN` | `RECHECK_PREVIEW_CAPABILITY, SHOW_PREVIEW_DETAILS` |
| `CAPABILITY_UNSUPPORTED`、`PREVIEW_REALTIME_DEADLINE_UNSUPPORTED` | `CHANGE_PREVIEW_POLICY, SHOW_PREVIEW_DETAILS` |
| `PREVIEW_AUDIO_DEVICE_UNAVAILABLE` | `RETRY_AUDIO_DEVICE, CHANGE_AUDIO_DEVICE, ENTER_VISUAL_ONLY, SHOW_PREVIEW_DETAILS` |
| `PREVIEW_AUDIO_DEVICE_UNKNOWN` | `RETRY_AUDIO_DEVICE, CHANGE_AUDIO_DEVICE, SHOW_PREVIEW_DETAILS` |
| `VISUAL_ONLY_ACTIVE` notice | `RETRY_AUDIO_DEVICE, CHANGE_AUDIO_DEVICE, EXIT_VISUAL_ONLY, SHOW_PREVIEW_DETAILS` |

Export专属code的唯一映射：

| code | exact actions |
| --- | --- |
| 任一`ProgramPreflightStaleCode`或`DELIVERY_REQUEST_CHANGED` | `NEW_EXPORT_REQUEST` |
| `TARGET_OBSERVATION_CHANGED` | `NEW_EXPORT_REQUEST, RECHECK_TARGET` |
| 任一`ProgramPreflightInvalidCode` | `SHOW_EXPORT_DETAILS` |
| `EXPORT_COMMON_CORRELATION_MISMATCH`、`EXPORT_DELIVERY_REQUEST_CORRELATION_MISMATCH`、`EXPORT_PROGRAM_MISMATCH`、`EXPORT_SOURCE_CONTEXT_MISMATCH`、`EXPORT_PROVIDER_EVIDENCE_MISMATCH`、`EXPORT_TARGET_OBSERVATION_CORRELATION_MISMATCH` | `SHOW_EXPORT_DETAILS` |
| `EXPORT_EMPTY_PROGRAM` | `SHOW_EXPORT_DETAILS` |
| `CAPABILITY_UNKNOWN` | `RECHECK_PROVIDER_CAPABILITY, CHANGE_PROVIDER, SHOW_EXPORT_DETAILS` |
| `CAPABILITY_UNSUPPORTED` | `CHANGE_PROVIDER, CHANGE_DELIVERY_SETTINGS, SHOW_EXPORT_DETAILS` |
| `DELIVERY_CONTAINER_UNSUPPORTED`、`DELIVERY_VIDEO_CODEC_UNSUPPORTED`、`DELIVERY_AUDIO_CODEC_UNSUPPORTED`、`DELIVERY_SIZE_UNSUPPORTED`、`DELIVERY_FRAME_RATE_UNSUPPORTED`、`DELIVERY_COLOR_UNSUPPORTED`、`DELIVERY_QUALITY_UNSUPPORTED`、`DELIVERY_AUDIO_LAYOUT_UNSUPPORTED`、`DELIVERY_CAPTION_UNSUPPORTED` | `CHANGE_DELIVERY_SETTINGS, CHANGE_PROVIDER, SHOW_EXPORT_DETAILS` |
| `DELIVERY_PROVIDER_UNSUPPORTED` | `CHANGE_PROVIDER, CHANGE_DELIVERY_SETTINGS, SHOW_EXPORT_DETAILS` |
| `TARGET_CONFLICT(OVERWRITE_INTENT_FORBIDS_EXISTING_FILE)` | `CHANGE_TARGET_WRITE_INTENT, CHANGE_TARGET, SHOW_EXPORT_DETAILS` |
| `TARGET_CONFLICT(NON_REPLACEABLE_TARGET_KIND)` | `CHANGE_TARGET, SHOW_EXPORT_DETAILS` |
| `TARGET_DIRECTORY_UNAVAILABLE` | `FIX_DIRECTORY, CHANGE_TARGET, SHOW_EXPORT_DETAILS` |
| `TARGET_PERMISSION_DENIED` | `FIX_PERMISSION, CHANGE_TARGET, SHOW_EXPORT_DETAILS` |
| `TARGET_SPACE_INSUFFICIENT` | `FREE_SPACE, CHANGE_TARGET, SHOW_EXPORT_DETAILS` |
| `TARGET_SPACE_REQUIREMENT_UNKNOWN`、`TARGET_OBSERVATION_UNKNOWN` | `RECHECK_TARGET, CHANGE_TARGET, SHOW_EXPORT_DETAILS` |
| `TARGET_OVERWRITE_AUTHORIZATION_REQUIRED` | `RECONFIRM_OVERWRITE, CHANGE_TARGET, SHOW_EXPORT_DETAILS` |

每个无附加分支的code必须恰好出现在对应总映射一次；`TARGET_CONFLICT`则以`(code, TargetConflictReason)`作为closed mapping key且每个reason恰好一次。Final consumer result的actions是其shared与专属issue mapping结果按enum声明顺序的精确有序去重；不得由message、UI文案或provider建议追加。

### 8.7 排序与去重

规范排序固定为：

1. status family：stale、invalid、blocked、notice；
2. issue origin：request、program correlation、media、binding、geometry、capability、Preview policy/device、Delivery settings/provider、target；
3. source：`(source.kind.value, asset_id, stream_id)`；
4. capability：沿Program Contract §15.4的固定requirement rank及参数排序；
5. Delivery field：container、video codec、audio codec、size、frame rate、color、quality、audio layout、caption、provider；
6. target：规范target index后按Unicode scalar value比较路径；
7. code value及closed附加enum。

只对完整DTO逐值相同的issue精确去重。相同code但不同asset、source、requirement、origin、target或Delivery field不得折叠。actions按各owner enum声明顺序排序去重。实现不得泄漏dict/set、locale、hash seed、probe发现顺序或message文本。

## 9. 纯判定算法

共享纯算法固定顺序：

```text
1. DTO constructor只验证单DTO局部类型/closed组合；失败抛TypeError/ValueError且不调用evaluator
2. evaluator验证consumer kind、Program、source context及set的内部correlation组合
3. 对same-owner revision比较OLDER/AHEAD，对foreign origin逐字段分类；任一违约形成INVALID
4. 验证Asset evidence对unique Program asset exact一对一
5. 在每个Asset group内验证dependency stream evidence exact一对一；拒绝extra/duplicate/hidden source
6. 对每个Asset判断observation outcome、expected baseline、location与current comparison
7. 对每个dependency按declared global index判断binding、presentation offset、duration、cadence/sample rate、display transform、coded raster、PAR与decode
8. 验证requirement/evidence exact一对一及REALTIME/OFFLINE scope；结构违约INVALID，事实不足BLOCKED
9. 规范化共同issues；无invalid且有环境issue则BLOCKED，否则READY
10. consumer owner按§6.3逐项比较全部重复相关字段；任一不等只形成对应consumer-specific INVALID
11. 无consumer invalid时追加Preview或Export专属环境判定并形成final result
12. 每次投影及执行前由consumer委托唯一common comparator，再追加专属correlation比较；失配只产生STALE
```

结构性missing/extra/duplicate/contradictory evidence为invalid；观察任务尚未产出/失败必须显式给出closed unknown/failed Asset observation或capability evidence并产生blocked，不能靠缺字段表达等待。内部component revision不等即使actual较新也为invalid，因为request没有权利隐式升级自己；只有重新组装request才可消费新revision。

每个source按因果可判定性收集issue：missing/offline/unknown/observation failed时只报告已证明的上游事实，不伪造baseline、binding、geometry或decode issue；一旦`OBSERVED`，baseline、binding、declared facts、geometry与decode是正交检查，可同时返回多个真实issue。Capability与Delivery/target的独立事实同样完整列出，但不能从缺失证据推断更多错误。

任何一步都不得返回部分renderer request或“可先执行的segment”。多个blocking issue全部规范返回，使用户一次看见可证明的完整冲突集合。

## 10. 完整状态矩阵

本表中的“Program不变”表示exact `ProgramEvaluationSuccess`及其三组值逐值不变。`—`表示该consumer专属条件不适用，不表示另一个consumer结果被修改。所有失败、Retry、取消和恢复入口本身对Project/history/dirty均为“无”；只有表中明确指向的独立Media/Project事务成功后才可能改变Project。

| 条件 | Program结果 | Preview final | Export final | typed issue | 允许动作 | Project/history/dirty副作用 | 旧/stale结果可接受 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Program `invalid` | 保留原invalid；无semantics/dependency/requirement | 不运行preflight，投影Program错误 | 不运行preflight，阻止任务 | 原`ProgramInvalidCode`，不是preflight issue | 修正Project/request后新evaluate | 无 | 否 |
| Program `unsupported` | 保留原unsupported | 不运行，不fallback旧resolver | 不运行，不删减节目 | 原`ProgramUnsupportedCode` | 修改受支持的Project语义后新evaluate | 无 | 否 |
| Program `unknown` | 保留原unknown | 不运行，不猜 | 不运行，不猜 | 原`ProgramUnknownCode` | 升级Contract/实现或修改Project后新evaluate | 无 | 否 |
| 单DTO字段类型、enum、数值或required/forbidden组合错误 | 已有Program success不变 | constructor拒绝，不形成result | constructor拒绝，不形成result | 无issue；`TypeError`/`ValueError` | 修复DTO构造调用 | 无 | 不存在旧result |
| request内部consumer kind、Program、set或correlation组合矛盾 | Program不变 | `INVALID` | `INVALID` | `CONSUMER_KIND_MISMATCH`或`CORRELATION_COMPONENT_MISMATCH` | 修复adapter并重建request；仅Details | 无 | 否 |
| common request内部same-owner shared component revision较旧 | Program不变 | `INVALID` | `INVALID` | `COMPONENT_REVISION_MISMATCH + OLDER` | 丢弃组件，按root correlation重新观察/组装 | 无 | 否 |
| common request内部same-owner shared component revision较新 | Program不变 | `INVALID` | `INVALID` | `COMPONENT_REVISION_MISMATCH + AHEAD` | 丢弃组件，显式建立新root request；不得隐式升级 | 无 | 否 |
| common request内部shared component来自foreign tab/session/runtime/source context | Program不变 | `INVALID` | `INVALID` | `FOREIGN_ORIGIN_COMPONENT` | 修复adapter，仅在exact origin重建；consumer专属字段不得使用本code | 无 | 否 |
| Preview request的specialized common与common request correlation不等 | Program不变 | `INVALID` | — | `PREVIEW_COMMON_CORRELATION_MISMATCH` | 修复app adapter并重建Preview request | 无 | 否 |
| Preview request内部policy identity/revision与common correlation不等 | Program不变 | `INVALID` | — | `PREVIEW_POLICY_CORRELATION_MISMATCH` | 修复app adapter并重建Preview request | 无 | 否 |
| Preview audio-device evidence identity/revision与specialized correlation不等 | Program不变 | `INVALID` | — | `PREVIEW_AUDIO_DEVICE_EVIDENCE_CORRELATION_MISMATCH` | 丢弃evidence并按exact Preview request重建 | 无 | 否 |
| Export request的specialized common与common request correlation不等 | Program不变 | — | `INVALID` | `EXPORT_COMMON_CORRELATION_MISMATCH` | 修复export adapter并重建Export request | 无 | 否 |
| Export common policy pair、specialized delivery pair与FrozenDeliveryRequest identity/revision不等 | Program不变 | — | `INVALID` | `EXPORT_DELIVERY_REQUEST_CORRELATION_MISMATCH` | 修复export adapter并重建冻结request | 无 | 否 |
| FrozenDeliveryRequest中的Program与common request exact Program不等 | common request Program保持不变 | — | `INVALID` | `EXPORT_PROGRAM_MISMATCH` | 丢弃冻结request；不得择优或重新解释Program | 无 | 否 |
| FrozenDeliveryRequest source-context pair与common correlation不等 | Program不变 | — | `INVALID` | `EXPORT_SOURCE_CONTEXT_MISMATCH` | 丢弃冻结request并从ProjectSession-issued context重建 | 无 | 否 |
| provider evidence identity/revision/spec与FrozenDeliveryRequest不等 | Program不变 | — | `INVALID` | `EXPORT_PROVIDER_EVIDENCE_MISMATCH` | 丢弃evidence，按冻结provider/spec重新观察 | 无 | 否 |
| target observation set identity/revision与Export specialized correlation不等 | Program不变 | — | `INVALID` | `EXPORT_TARGET_OBSERVATION_CORRELATION_MISMATCH` | 丢弃target evidence并按exact request重新观察 | 无 | 否 |
| empty Program且black capability满足 | success不变，`is_empty=True`/EMPTY/EOS | `READY`，显示EMPTY/EOS，不造帧 | `BLOCKED` | `EXPORT_EMPTY_PROGRAM` | Export修改Project内容后新请求 | 无 | 否 |
| 全部共同事实和各自专属条件满足 | Program不变 | `READY` | `READY` | 无 | 启动前再校验correlation | 无 | 否 |
| source path missing | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_MISSING` | Recheck、Relink；不同内容走Replace | 无 | 否 |
| source明确offline | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_OFFLINE` | Retry/Recheck、恢复位置、Relink | 无 | 否 |
| current observation未完成/未知 | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_OBSERVATION_UNKNOWN` | Recheck | 无 | 否 |
| observation执行失败 | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_OBSERVATION_FAILED` | Retry/Recheck/Details | 无 | 否 |
| binding已通过但required媒体数据无法可靠decode | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_DECODE_FAILED` | Retry/Recheck/Details；不得当作offline或换stream | 无 | 否 |
| binding已通过但required decode尚未检查/结论未知 | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_DECODE_UNKNOWN` | Recheck/Details；不得假设ready | 无 | 否 |
| 无Project expected baseline，但fresh observation、strict binding、required facts与consumer capability完整 | Program不变 | `READY` | `READY` | 无 | 可直接消费；不建立baseline、不推进Project | 无 | 否 |
| current signature与expected baseline不同 | Program不变 | `BLOCKED` | `BLOCKED` | `MEDIA_CHANGED` | 恢复原媒体、Recheck、Replace；Relink候选须先证明相符，不能以重置内容/revision预期通过 | preflight无；Replace成功是独立事务 | 否 |
| 已形成result与投影/启动时外部current或frozen expected common correlation不等 | Program不变 | `STALE` | `STALE` | 按不等字段使用`REQUEST_SUPERSEDED`、`ORIGIN_SUPERSEDED`、`RUNTIME_GENERATION_CHANGED`、`CONSUMER_GENERATION_CHANGED`、`PROGRAM_CORRELATION_CHANGED`、`SOURCE_CONTEXT_CHANGED`、`EXPECTED_MEDIA_CHANGED`、`MEDIA_OBSERVATION_CHANGED`、`CAPABILITY_OBSERVATION_CHANGED`或`POLICY_CHANGED` | 委托common comparator拒绝旧result，再建fresh request | 无 | 否 |
| dependency `binding=None` | Program不变 | `BLOCKED` | `BLOCKED` | `BINDING_MISSING` | 严格Stream重选；不选唯一流 | preflight无；重选成功是独立事务 | 否 |
| physical global index不存在/不等 | Program不变 | `BLOCKED` | `BLOCKED` | `BINDING_INDEX_MISMATCH` | Recheck、Relink或严格重选 | 无 | 否 |
| physical kind不等 | Program不变 | `BLOCKED` | `BLOCKED` | `BINDING_KIND_MISMATCH` | Relink/严格重选 | 无 | 否 |
| optional format ID不等 | Program不变 | `BLOCKED` | `BLOCKED` | `BINDING_FORMAT_ID_MISMATCH` | Relink/严格重选 | 无 | 否 |
| declared timing/offset/duration/cadence/sample rate与物理事实冲突 | Program不变 | `BLOCKED` | `BLOCKED` | `SOURCE_DECLARATION_MISMATCH` | Recheck、Relink、Replace或修复Project | 无 | 否 |
| required video/audio presentation timing缺失 | Program不变 | `BLOCKED` | `BLOCKED` | `SOURCE_PRESENTATION_TIMING_MISSING` | Recheck/修复媒体 | 无 | 否 |
| cadence、conditional frame rate、display transform或conditional declared sample rate无法观察 | Program不变 | `BLOCKED` | `BLOCKED` | `SOURCE_DECLARATION_FACT_MISSING` | Recheck/修复媒体 | 无 | 否 |
| selected video coded raster缺失 | Program不变 | `BLOCKED` | `BLOCKED` | `VIDEO_CODED_RASTER_MISSING` | Recheck/修复媒体 | 无 | 否 |
| selected video PAR缺失 | Program不变 | `BLOCKED` | `BLOCKED` | `VIDEO_PIXEL_ASPECT_RATIO_MISSING` | Recheck/修复媒体 | 无 | 否 |
| realtime与offline evidence均支持全部Program requirements | Program不变 | 共同子结果`READY` | 共同子结果`READY` | 无共同issue | 各自继续专属policy | 无 | 否 |
| realtime Program capability不足、offline满足 | Program不变 | `BLOCKED` | 可`READY` | Preview exact requirement的`CAPABILITY_UNSUPPORTED` | Preview更换明确renderer/policy或等待能力；不降级节目 | 无 | 否 |
| Program realtime requirement支持，但continuous Preview deadline policy不能满足 | Program不变 | `BLOCKED` | 可`READY` | `PREVIEW_REALTIME_DEADLINE_UNSUPPORTED` | `CHANGE_PREVIEW_POLICY`；不得删除segment或降低Program要求 | 无 | 否 |
| realtime满足、offline不足 | Program不变 | 可`READY` | `BLOCKED` | Export exact requirement的`CAPABILITY_UNSUPPORTED` | 修改明确Delivery/provider后新请求 | 无 | 否 |
| 两端共同能力均不足 | Program不变 | `BLOCKED` | `BLOCKED` | 各自scope下exact `CAPABILITY_UNSUPPORTED` | 各自修正能力/request | 无 | 否 |
| capability尚未观察或probe失败 | Program不变 | `BLOCKED` | `BLOCKED` | `CAPABILITY_UNKNOWN` + typed unknown reason | Preview `RECHECK_PREVIEW_CAPABILITY`；Export `RECHECK_PROVIDER_CAPABILITY` | 无 | 否 |
| Preview播放需声音且audio device unavailable | Program不变，audio仍存在 | `BLOCKED` | — | `PREVIEW_AUDIO_DEVICE_UNAVAILABLE` | `RETRY_AUDIO_DEVICE`、`CHANGE_AUDIO_DEVICE`或明确`ENTER_VISUAL_ONLY` | 无 | 否 |
| Preview明确选择visual-only且其他条件满足 | Program及audio requirements不变 | `READY` + `VISUAL_ONLY_ACTIVE` notice | — | typed notice，不是silent fallback | `RETRY_AUDIO_DEVICE`或`EXIT_VISUAL_ONLY`形成新policy revision | 无 | 否 |
| audio device状态unknown | Program不变 | `BLOCKED` | — | `PREVIEW_AUDIO_DEVICE_UNKNOWN` | Recheck/Retry device | 无 | 否 |
| 已形成Preview result后audio-device observation identity/revision变化 | Program不变 | `STALE`且不得启动/继续投影 | — | `PREVIEW_AUDIO_DEVICE_OBSERVATION_CHANGED` | `NEW_PREVIEW_REQUEST`并取得fresh device evidence | 无 | 否 |
| Delivery container不支持 | Program不变 | — | `BLOCKED` | `DELIVERY_CONTAINER_UNSUPPORTED` | 修改设置并新请求 | 无 | 否 |
| Delivery video codec不支持 | Program不变 | — | `BLOCKED` | `DELIVERY_VIDEO_CODEC_UNSUPPORTED` | 修改设置/provider并新请求 | 无 | 否 |
| Delivery audio codec不支持 | Program不变 | — | `BLOCKED` | `DELIVERY_AUDIO_CODEC_UNSUPPORTED` | 修改设置/provider并新请求 | 无 | 否 |
| Delivery size不支持 | Program Canvas不变 | — | `BLOCKED` | `DELIVERY_SIZE_UNSUPPORTED` | 修改Delivery设置；不得改写Canvas | 无 | 否 |
| Delivery frame rate不支持 | Program edit rate不变 | — | `BLOCKED` | `DELIVERY_FRAME_RATE_UNSUPPORTED` | 修改Delivery设置/provider并新请求 | 无 | 否 |
| Delivery color不支持/冲突 | Program color/Canvas不变 | — | `BLOCKED` | `DELIVERY_COLOR_UNSUPPORTED` | 修复媒体/修改显式设置并新请求 | 无 | 否 |
| Delivery quality不支持 | Program不变 | — | `BLOCKED` | `DELIVERY_QUALITY_UNSUPPORTED` | 修改设置并新请求 | 无 | 否 |
| Delivery audio layout/组合不支持 | Program audio不变 | — | `BLOCKED` | `DELIVERY_AUDIO_LAYOUT_UNSUPPORTED` | 修改设置并新请求 | 无 | 否 |
| Delivery caption政策/组合不支持 | Program/caption语义不变 | — | `BLOCKED` | `DELIVERY_CAPTION_UNSUPPORTED` | 修改设置或Project后新evaluate/request | 无 | 否 |
| 冻结provider不支持 | Program不变 | — | `BLOCKED` | `DELIVERY_PROVIDER_UNSUPPORTED` | 显式选择provider/设置并新请求 | 无 | 否 |
| fresh target为`ABSENT`且其他Export条件满足 | Program不变 | — | 可`READY` | 无target-kind/overwrite issue | 启动前复核exact correlation | 无 | 否 |
| fresh target为`EXISTING_FILE`、required current signature已知、`ALLOW_OVERWRITE`且授权signature精确匹配 | Program不变 | — | 可`READY` | 无target-kind/overwrite issue | 启动前复核exact correlation | 无 | 否 |
| fresh target为`EXISTING_FILE`、required current signature已知且`NO_OVERWRITE` | Program不变 | — | `BLOCKED` | `TARGET_CONFLICT(OVERWRITE_INTENT_FORBIDS_EXISTING_FILE)` | `CHANGE_TARGET_WRITE_INTENT`或`CHANGE_TARGET` | 无 | 否 |
| fresh target为`EXISTING_OTHER`或其他不可覆盖kind | Program不变 | — | `BLOCKED` | `TARGET_CONFLICT(NON_REPLACEABLE_TARGET_KIND)` | `CHANGE_TARGET` | 无 | 否 |
| directory missing/not directory | Program不变 | — | `BLOCKED` | `TARGET_DIRECTORY_UNAVAILABLE` | `FIX_DIRECTORY`/`CHANGE_TARGET` | 无 | 否 |
| permission denied | Program不变 | — | `BLOCKED` | `TARGET_PERMISSION_DENIED` | `FIX_PERMISSION`/`CHANGE_TARGET` | 无 | 否 |
| 可用空间低于required-space已证明lower bound | Program不变 | — | `BLOCKED` | `TARGET_SPACE_INSUFFICIENT` | `FREE_SPACE`/`CHANGE_TARGET` | 无 | 否 |
| 可用空间未低于lower bound，但upper bound未知或可用空间低于已知upper bound | Program不变 | — | `BLOCKED` | `TARGET_SPACE_REQUIREMENT_UNKNOWN` | `RECHECK_TARGET`/`CHANGE_TARGET`；不得声称exact | 无 | 否 |
| fresh target kind为unknown，或kind为`EXISTING_FILE`且required current signature为unknown | Program不变 | — | `BLOCKED` | `TARGET_OBSERVATION_UNKNOWN` + exact unknown field/reason | `RECHECK_TARGET`或`CHANGE_TARGET`；不得同时报conflict/auth | 无 | 否 |
| fresh directory/permission/available-bytes观察unknown | Program不变 | — | `BLOCKED` | `TARGET_OBSERVATION_UNKNOWN` + exact unknown field/reason | `RECHECK_TARGET`或`CHANGE_TARGET` | 无 | 否 |
| 已形成Export result后target observation set identity/revision改变 | Program不变 | — | `STALE`且不得发布 | `TARGET_OBSERVATION_CHANGED` | 取得fresh target observation后新建/接受新result | 无，旧目标保持 | 否 |
| fresh target为`EXISTING_FILE`、required current signature已知且`ALLOW_OVERWRITE`，但授权absent或confirmed signature不匹配 | Program不变 | — | `BLOCKED` | `TARGET_OVERWRITE_AUTHORIZATION_REQUIRED` | `RECONFIRM_OVERWRITE`或`CHANGE_TARGET`；不得同时报conflict | 无，旧目标保持 | 否 |
| request被新seek/Retry/设置修正取代 | Program值可相同 | `STALE` | `STALE` | `REQUEST_SUPERSEDED` | 新request | 无 | 否 |
| runtime/consumer generation变化 | Program值可相同 | `STALE` | 未启动request `STALE`；active job走runtime边界 | `RUNTIME_GENERATION_CHANGED`/`CONSUMER_GENERATION_CHANGED` | 新request或lifecycle处理 | 无 | 否 |
| Program correlation变化 | 旧Program结果仍为历史精确值 | `STALE` | current新请求stale；冻结旧job可继续匹配旧输入 | `PROGRAM_CORRELATION_CHANGED` | current重新evaluate；旧job不冒充current | 无 | 否 |
| Delivery设置/request revision变化 | Program不变 | — | `STALE` | `DELIVERY_REQUEST_CHANGED` | 新preflight request | 无 | 否 |
| media/provider/target Retry | Program不变 | 新观察后重判 | 新执行identity、同冻结request但fresh evidence后重判 | 新observation revision；原issue或ready按事实重建 | Retry/Recheck，不解析message | 无 | 旧结果否 |
| unique Program asset缺少Asset evidence | Program不变 | `INVALID` | `INVALID` | `MISSING_ASSET_EVIDENCE` | 修复adapter；未观察必须构造closed unknown/failed observation | 无 | 否 |
| evidence含Program dependencies之外的Asset | Program不变 | `INVALID` | `INVALID` | `UNEXPECTED_ASSET_EVIDENCE` | 修复adapter；不得把Asset加入Program | 无 | 否 |
| 同一Asset出现两份Asset evidence | Program不变 | `INVALID` | `INVALID` | `DUPLICATE_ASSET_EVIDENCE` | 修复adapter；Asset级事实只保留唯一owner-issued view | 无 | 否 |
| 同一Asset的ID、baseline、observation、comparison或跨组引用互相矛盾 | Program不变 | `INVALID` | `INVALID` | `CONTRADICTORY_ASSET_EVIDENCE` | 修复adapter；不得择优 | 无 | 否 |
| Program dependency缺少stream evidence | Program不变 | `INVALID` | `INVALID` | `MISSING_STREAM_EVIDENCE` | 修复adapter；不得用unknown observation冒充结构缺失 | 无 | 否 |
| evidence包含hidden lower source或其他未选择dependency | Program dependencies不含它 | `INVALID` | `INVALID` | `UNEXPECTED_STREAM_EVIDENCE` | 修复adapter；不得把source加入Program | 无 | 否 |
| 同一exact Program dependency出现重复stream evidence | Program不变 | `INVALID` | `INVALID` | `DUPLICATE_STREAM_EVIDENCE` | 修复adapter；不得择优 | 无 | 否 |
| stream evidence的dependency、Asset group或observed index组合自相矛盾 | Program不变 | `INVALID` | `INVALID` | `CONTRADICTORY_STREAM_EVIDENCE` | 修复adapter；不得重新选stream | 无 | 否 |
| exact Program requirement缺少capability evidence | Program不变 | `INVALID` | `INVALID` | `MISSING_CAPABILITY_EVIDENCE` | 修复adapter；未观察必须显式`UNKNOWN + reason` | 无 | 否 |
| capability evidence含Program之外requirement | Program不变 | `INVALID` | `INVALID` | `UNEXPECTED_CAPABILITY_EVIDENCE` | 修复adapter；不得补写Program requirement | 无 | 否 |
| 同一exact requirement出现重复capability evidence | Program不变 | `INVALID` | `INVALID` | `DUPLICATE_CAPABILITY_EVIDENCE` | 修复adapter；不得择优 | 无 | 否 |
| capability requirement、scope、executor或support/unknown reason组合矛盾 | Program不变 | `INVALID` | `INVALID` | `CONTRADICTORY_CAPABILITY_EVIDENCE` | 修复adapter；不得猜测支持 | 无 | 否 |
| A标签已形成result投影到B或已关闭标签 | Program历史值不变 | `STALE`且不投影 | `STALE`且不释放/占用B的slot | `ORIGIN_SUPERSEDED` | 只在exact origin新请求 | 无 | 否 |
| preflight取消或等待离开 | Program不变 | 不伪造ready/blocked终态 | 不创建任务/不启动renderer | cancellation属于consumer request lifecycle，不是Program issue | 可重新请求 | 无 | 否 |

矩阵结论：所有列均可由closed DTO表达；没有需要开放payload、`message`判断、部分执行、silent fallback或第二Program owner的行。

## 11. PSE-035一致性与允许差异证明

### 11.1 必须逐值不变

任一Preview/Export request及result都必须保留：

```text
ProgramEvaluationSuccess.semantics
ProgramEvaluationSuccess.source_dependencies
ProgramEvaluationSuccess.capability_requirements
ProgramEvaluationSuccess.correlation
ProgramEvaluationSuccess.query
```

consumer不得过滤、补充、重排或用新DTO重建前三项。若最终执行需要backend-specific request，只能在ready后从这些exact值加上已冻结consumer request派生；派生值不是Program真相。

### 11.2 共同结论等义

后继契约测试必须取同一`PSE-035` success，建立两份除`consumer_kind/origin/scope`外共同事实逐值相同的request：

1. media evidence完全相同；
2. 每个exact requirement evidence的`support`与`unknown_reason`逐值相同；`SUPPORTED/UNSUPPORTED`两端均为`None`，`UNKNOWN`两端必须是同一个typed `CapabilityUnknownReason`；
3. 对共同issue去掉origin correlation后，common status、code、source、fact、requirement及typed unknown reason逐值相同；
4. 共同media code的recovery actions逐值相同；capability code的恢复动作可按§8.6分别投影为app realtime policy或export provider/settings action，但不得改变共同issue含义；
5. 任一端不能把共同blocked改名为semantic unsupported或consumer专属近似成功。

### 11.3 允许差异

| 差异来源 | Preview允许结果 | Export允许结果 | 不得变化 |
| --- | --- | --- | --- |
| REALTIME unsupported / OFFLINE supported | blocked | ready | Program及requirement |
| REALTIME supported / OFFLINE unsupported | ready | blocked | Program及requirement |
| audio device unavailable | blocked或用户已明确visual-only后ready+notice | 不适用 | Program audio语义/需求 |
| Delivery组合/provider/target失败 | 不适用 | blocked/stale | Program/Preview结果 |
| empty Program | ready EMPTY/EOS | blocked空交付 | empty semantics/Canvas requirement |
| current Project推进但Export已冻结 | Preview旧结果stale | 旧Export可继续匹配冻结request | 旧/新Program不得混合 |

### 11.4 禁止重新解释的可执行检查

- adapter/evaluator调用路径不得导入或调用`resolve_video_at()`、`resolve_preview_audio_at()`或旧`build_export_plan()`来决定节目。
- adapter只遍历Program `source_dependencies`和`capability_requirements`，不遍历Track/Clip/link。
- hidden lower source不在dependency，也不得出现在preflight evidence；extra evidence为invalid。
- Program failure不能调用旧resolver；Program success的preflight failure也不能调用旧resolver。
- 迁移期间允许旧产品路径在**原子cutover前**继续按当前Contract运行，但同一consumer request不得双跑新旧路线、择优或异常fallback。

## 12. 外部副作用、I/O与revision边界

### 12.1 observation阶段允许的I/O

以下动作可以在对应owner/adapter边界执行I/O：

- 解析明确URI与source context，stat/open/probe exact媒体并严格选binding；
- 观察媒体revision、timing、coded raster、PAR和必要decode capability；
- 观察realtime renderer/audio device能力；
- probe冻结Export provider/spec；
- stat target/directory、权限、可用空间及覆盖目标signature。

每次I/O完成后必须冻结为不可变纯DTO，关闭/释放handle，并绑定exact request/origin/observation revision。取消或异常只返回typed observation outcome或consumer cancellation，不修改Project。

### 12.2 纯preflight阶段禁止副作用

共享与consumer专属纯判定均不得：

- 访问filesystem/network/device/backend或clock；
- probe、decode、render、play、encode、mux、publish或创建target/temp；
- 修改Project、expected baseline、URI、binding、ProgramSettings、history、dirty或revision；
- 创建editing transaction、接受媒体、Relink、Replace或Stream重选；
- 切换provider/codec/stream/policy或生成fallback；
- 启动worker、renderer/backend或返回部分执行指令。

blocked、invalid、stale、Retry、Recheck和取消的Project/history/dirty副作用均为零。

### 12.3 revision推进条件

| revision/generation | owner | 推进条件 | 不推进条件 |
| --- | --- | --- | --- |
| Project revision/snapshot | ProjectSession | 成功Project mutation，包括未来baseline持久变化 | observation、preflight、Retry、Save本身 |
| runtime generation | Workspace/runtime owner | runtime替换、关闭/重新创建等既有lifecycle边界 | 单次observation或普通结果投影 |
| consumer generation | Preview/Export consumer | 新seek/refresh/Retry/request/execution identity | 重复读取同一state |
| source context revision | 唯一ProjectSession path/source published projection | ProjectSession成功发布改变path/source解析事实的state，包括Save As组合commit中的session侧交换 | Workspace registry读取/claim变更本身、consumer读取、同路径Save、preflight比较、Export仅冻结context |
| accepted baseline revision | ProjectSession；候选值直接使用同一Project revision，不另建counter | 任一成功Project mutation随Project revision推进；内容/revision预期只由未来正式Import/Replace改变，Relink只可改变URI/必要位置预期 | observation、Recheck、preflight |
| media observation revision | media observation owner | 每个完成的fresh观察attempt，即使signature等值；或结果状态变化 | 只读同一frozen DTO |
| capability observation revision | 对应backend/device observer | 每个完成的fresh capability attempt或executor变化 | 只读同一report |
| Preview policy revision | app Preview policy owner | 显式policy/visual-only intent实际变化 | device失败本身 |
| Delivery request revision | export owner | 用户确认的设置/provider/target request变化 | capability拒绝本身 |
| target observation revision | export target observer | 每个fresh target检查或目标事实变化 | 只读同一frozen observation |

owner-issued revision必须与owner identity一起比较；不得用wall-clock、随机hash或文件大小单独充当generation。

### 12.4 启动与运行期边界

renderer/backend只在以下条件全部满足时启动：

1. final consumer status是`READY`；
2. Program result仍是exact success；
3. result correlation与当前Preview或冻结Export expected correlation逐字段相等；
4. consumer在启动前要求的fresh observation复核已经完成；
5. 没有旧resolver fallback、第二provider或部分instruction。

启动后的外部变化不允许现场改写节目：

| 运行期变化 | 稳定处理 |
| --- | --- |
| media missing/changed/binding/decode失败 | Preview进入typed media/playback error；Export失败并遵守temp/旧目标原子保护 |
| audio device失败 | Preview停止有声执行并报typed device error；只有新明确policy可进入visual-only |
| realtime renderer能力丢失 | Preview typed runtime capability error，不降低画质/删除节目 |
| Export provider/codec能力失败 | task失败，不换provider/codec/pixel format |
| target/disk/permission变化 | Export typed runtime/publish error，旧目标与Project保持 |
| Project随后编辑/Save | Preview下一generation重新evaluate；active Export继续旧冻结输入 |

`READY`只证明当时开始条件，不承诺外部世界永不变化，符合`EDL-REQ-030`。

## 13. 原设计候选与当前公共API落点

本节保留001C接受时的设计候选，便于审计实现是否越界。002T已公开的名称必须同时存在于owner module、package `__all__`、Package API Map和公共导入测试；当前代码`__all__`仍是最终oracle。

### 13.1 `movix.preflight`

```text
ConsumerKind
ConsumerPreflightStatus
ConsumerPreflightCorrelation
ConsumerPreflightCorrelationField
CorrelationComponentOwnerKind
CapabilityEvidenceScope
CapabilitySupport
CapabilityUnknownReason
ProgramCapabilityEvidence
ProgramCapabilityEvidenceSet
MediaDecodeStatus
ProgramStreamEvidence
ProgramAssetEvidence
ProgramMediaEvidenceSet
ProgramSourceFactField
ProgramPreflightInvalidCode
ProgramPreflightStaleCode
ProgramPreflightBlockedCode
RevisionRelation
ProgramPreflightCombinationIssue
ProgramPreflightOriginIssue
ProgramPreflightRevisionIssue
ProgramPreflightAssetSetIssue
ProgramPreflightStreamSetIssue
ProgramPreflightCapabilitySetIssue
ProgramPreflightInvalidIssue
ProgramPreflightAssetStateIssue
ProgramPreflightAssetChangedIssue
ProgramPreflightDecodeIssue
ProgramPreflightBindingMissingIssue
ProgramPreflightBindingMismatchIssue
ProgramPreflightSourceFactIssue
ProgramPreflightCapabilityUnsupportedIssue
ProgramPreflightCapabilityUnknownIssue
ProgramPreflightBlockedIssue
ProgramPreflightStaleIssue
ProgramMediaRecoveryAction
ProgramConsumerPreflightRequest
ProgramPreflightReady
ProgramPreflightBlocked
ProgramPreflightStale
ProgramPreflightInvalid
ProgramConsumerPreflightResult
evaluate_program_consumer_preflight
accept_program_preflight_result
build_program_consumer_preflight_request
```

### 13.2 候选`movix.media`

```text
MediaUriKind
ExpectedMediaLocation
MediaLocationObservation
PhysicalStreamSignature
MediaRevisionSignature
ExpectedAssetMediaBaselineView
MediaObservationOutcome
AssetObservedMedia
AssetUnavailableMedia
AssetUnresolvedMedia
AssetMediaObservation
MediaComparisonPurpose
MediaBaselineMismatchCode
MediaBaselineUnverified
MediaBaselineMatch
MediaBaselineChanged
MediaBaselineComparison
compare_media_revision_signatures
```

当前Export source revision类型不能直接无损改名公开；后继设计必须明确兼容/替换与package API变更，不得让Preview依赖`movix.export`。

### 13.3 候选`movix.app`

```text
PreviewExecutionIntent
PreviewAudioPolicy
PreviewPolicySnapshot
AudioDeviceAvailability
AudioDeviceUnknownReason
AudioDeviceEvidence
PreviewPreflightCorrelation
PreviewPreflightRequest
PreviewPreflightBlockedCode
PreviewPreflightInvalidCode
PreviewPreflightStaleCode
PreviewPreflightNoticeCode
PreviewRealtimeIssue
PreviewAudioDeviceIssue
PreviewCommonCorrelationMismatchIssue
PreviewPolicyCorrelationMismatchIssue
PreviewAudioDeviceEvidenceCorrelationMismatchIssue
PreviewAudioDeviceStaleIssue
PreviewVisualOnlyNotice
PreviewPreflightBlockedIssue
PreviewPreflightInvalidIssue
PreviewPreflightStaleIssue
PreviewPreflightNotice
PreviewRecoveryAction
PreviewPreflightReady
PreviewPreflightBlocked
PreviewPreflightInvalid
PreviewPreflightStale
PreviewPreflightResult
evaluate_preview_preflight
accept_preview_preflight_result
```

### 13.4 候选`movix.export`

```text
FrozenDeliveryRequest
ExportPreflightCorrelation
ExportPreflightRequest
DeliveryCapabilityEvidence
TargetObservation
TargetObservationSet
RequiredSpaceEstimate
RequiredSpaceEstimateMethod
TargetKind
TargetWriteIntent
TargetConflictReason
TargetDirectoryStatus
TargetPermissionStatus
TargetObservationUnknownField
TargetObservationUnknownReason
OverwriteAuthorizationStatus
ExportPreflightBlockedCode
ExportPreflightInvalidCode
ExportPreflightStaleCode
ExportEmptyProgramIssue
ExportContainerIssue
ExportVideoCodecIssue
ExportAudioCodecIssue
ExportSizeIssue
ExportFrameRateIssue
ExportColorIssue
ExportQualityIssue
ExportAudioLayoutIssue
ExportCaptionIssue
ExportDeliveryIssue
ExportProviderIssue
ExportCommonCorrelationMismatchIssue
ExportDeliveryRequestCorrelationMismatchIssue
ExportProgramMismatchIssue
ExportSourceContextMismatchIssue
ExportProviderEvidenceMismatchIssue
ExportTargetObservationCorrelationMismatchIssue
ExportTargetConflictIssue
ExportTargetDirectoryIssue
ExportTargetPermissionIssue
ExportTargetSpaceIssue
ExportTargetObservationIssue
ExportTargetAuthorizationIssue
ExportTargetIssue
ExportDeliveryStaleIssue
ExportTargetStaleIssue
ExportPreflightBlockedIssue
ExportPreflightInvalidIssue
ExportPreflightStaleIssue
ExportRecoveryAction
ExportPreflightReady
ExportPreflightBlocked
ExportPreflightInvalid
ExportPreflightStale
ExportPreflightResult
evaluate_export_preflight
accept_export_preflight_result
```

当前`movix.preflight`公开47项；app/export另各公开`PreviewProgramPreflightResult`/`evaluate_preview_program_preflight`与`ExportProgramPreflightResult`/`evaluate_export_program_preflight`。两个adapter result都保存完整typed `result`，并且只在`ProgramPreflightReady`时通过`program`字段暴露同一exact `ProgramEvaluationSuccess` identity；blocked/invalid/stale或Program evaluation失败时`program is None`。其他候选仍不得据此推定为当前公共API。

## 14. 后继契约测试与语言向量计划

建议新增语言向量目录：

```text
tests/vectors/program_consumer_preflight/v0_1/
schema = movix.program_consumer_preflight.vector.v0.1
```

fixture只保存纯DTO值和明确expected，不保存PyAV/Qt对象、英文message、真实路径探测副作用或renderer instruction。

### 14.1 共同矩阵

- Program invalid/unsupported/unknown根本不调用preflight；
- empty、gap/content、selected dependency exact scope；
- missing/offline/unverified/changed/decode failure/unknown/observation failed；
- strict binding四种失败与无fallback；
- Asset missing/extra/duplicate/same-Asset contradiction与stream/capability三组exact set违约；
- `presentation_offset`、display transform等declared facts冲突，timing/declaration/raster/PAR缺失；
- exact capability supported/unsupported/unknown；
- `CAPABILITY_UNKNOWN`必须有closed reason，supported/unsupported禁止reason；
- issue排序、精确去重、不同`PYTHONHASHSEED`相同；
- frozen/slotted、输入只读、无Project/history/dirty变化；
- full/range/Time scope不能越权授权。

### 14.2 `PSE-029`/`PSE-035`

- 复用同一Program vector输出，只替换media observation，逐值断言Program结果未变；
- Preview/Export相同共同证据时共同status/issue语义相同，`support`、`unknown_reason`及`CAPABILITY_UNKNOWN` issue reason逐值相同；
- realtime unsupported/offline supported及反向只改变对应result；
- semantics/dependencies/requirements完整逐值相同；
- hidden lower不进入dependency/evidence/preflight；
- adapter导入/AST扫描证明不调用旧resolver；
- 新路径失败不调用旧resolver，禁止双跑择优。

### 14.3 Correlation与consumer专属矩阵

- Save、Save As、edit、rejected/no-op、Relink、Replace、Stream重选、接受媒体、device/provider/target/settings变化；
- new session裸revision相同、多标签A/B、runtime replacement、close和late result；
- Export冻结旧Project后current推进仍匹配旧request，但不能投影成current；
- Retry/Recheck新观察revision，即使事实值相同也拒绝旧结果；
- constructor错误不形成result；shared内部组合、same-owner OLDER/AHEAD、foreign origin及§6.3全部consumer-specific重复字段不等只能invalid；外部acceptance mismatch只能stale；
- Preview/Export acceptance必须调用同一个common comparator，且只能追加各自专属字段；
- visual-only必须显式、持续notice且Program audio不变；
- Delivery各字段冲突一次完整列出且不切provider；
- target互斥表逐行覆盖ABSENT、existing file exact authorization、intent conflict、authorization缺失/签名不等、existing other、unknown与旧result observation changed，证明conflict/auth/stale不重叠；
- required-space低于proven lower bound、落在不确定区间、upper bound unknown与达到已知upper bound分别验证。

### 14.4 I/O与运行期测试

- observer可以I/O但纯evaluator在AST/import/runtime fake下无I/O；
- result不含handle、Project、Qt/PyAV对象或partial instruction；
- ready后correlation变化在启动前拒绝；
- 启动后media/device/provider/target变化形成稳定runtime error，不修改Program/Project；
- Export失败/cancel保护旧目标并清晰报告temp；Preview失败不修改history/dirty。

## 15. 已执行的实施顺序

本节记录001C接受的历史实施顺序。002T曾获得既有路线的实施授权并产生代码，但该结果未完成本次v0.4-only reset；以下内容只作为历史恢复、审计和停止线记录，不能证明最终Media Admission完成，也不是当前实施规则。当前唯一规则见§19–§20。

| 顺序 | 单一主要目标 | 允许范围与交付 | 安全停止线 | 中间结果可提交/发布 |
| --- | --- | --- | --- | --- |
| 1 | baseline Contract/schema | 建立独立Accepted Contract，锁定Core owner、Project JSON字段、signature/location规则、legacy读取与Import/Replace/Accept/Relink语义 | schema、legacy或owner未唯一关闭则保留Draft | 只可提交文档，不宣称实现 |
| 2 | Core/Project JSON与legacy no-baseline | 实现持久baseline及round-trip；旧工程无baseline必须确定读成unverified，不能自接受 | 数据迁移或round-trip有损即停止 | 可独立提交基础能力，不可cutover |
| 3 | editing/ProjectSession原子mutation/history | `movix.editing`实现closed change/prepare；唯一`ProjectSession`原子commit Project/history/revision/published state | 出现第二commit owner、部分history或dirty不一致即停止 | 可提交事务基础，不可cutover |
| 4 | Import/Replace/Accept/Relink恢复闭环 | 至少打通一条ready路径，并覆盖Import/Replace/Accept/Relink所需恢复入口与Product限制；Relink不得建立/重置内容revision预期 | 无baseline项目仍无显式恢复入口或任一事务非原子即停止 | 可分批提交，仍不可cutover |
| 5 | media observation/comparison | `movix.media`实现Asset observation、expected/current comparison、binding/geometry DTO与Contract测试；无consumer判定 | same-Asset唯一性、location/Relink比较或现有Export revision迁移不闭合即停止 | 可提交foundation，不宣称preflight完成 |
| 6 | shared及两端preflight | 实现`movix.preflight`共同DTO/evaluator/comparator和语言向量，再实现Preview realtime与Export offline/delivery专属判定；不接产品执行路径 | 四态、correlation、`PSE-029/035`或无I/O边界失败即停止 | 可提交受控foundation，不可宣称cutover |
| 7 | 产品恢复动作与原子cutover | 接入各owner恢复动作，以一个最终集成门切Preview/Export到Program+preflight，删除旧节目owner/fallback并完成自动/人工验收 | baseline持久化或unverified恢复入口未完成、双跑/删除扫描/全量测试/人工验收失败即停在专用集成分支checkpoint，明确不得合并或发布 | 全门通过后才可整理或squash并建议合入稳定分支 |

历史记录：旧路线曾把baseline持久化与unverified显式Accept Current Media恢复入口列为Preview/Export cutover前置；该路线已由§19 supersede。当前代码以fresh完整observation admission为唯一规则，当前提交状态见§18。

## 16. 已知风险与战略复审结论

### 16.1 已知风险

1. **共同preflight已实现。** `movix.preflight`的owner、依赖边、47项公共API与导入面均已落地；剩余风险是后续变更不得让Qt、Core、Program或Media形成反向依赖。
2. **Project expected baseline已实现。** Core与Project JSON v0.4持久保存baseline；无baseline时，fresh完整observation在Preview/Export共同证据满足时可以READY，不建立baseline，Export job observation也不能写回Project expected baseline。
3. **媒体revision真相已迁出Export私有路线。** shared preflight只消费media公共纯观察；Export job baseline仍只服务单job外部变化检测，不能成为Project expected baseline。
4. **轻量signature漏检原地改写。** 本文继承已知风险，不虚构内容哈希；未来强化必须由Media Contract版本化。
5. **现有capability issue含message/string code。** adapter必须映射到closed typed evidence；不能直接把message/details公开到共同判定。
6. **运行期外部变化不可消除。** ready只是启动条件，仍需稳定runtime error与Export原子发布保护。
7. **visual-only易被误作降级。** 必须由显式policy revision驱动、持续notice，不能由audio error自动进入。
8. **原子cutover范围较大。** Preview与Export当前各自拥有成熟primitive；必须顺序准备、最终一个changeset删除旧Program owner和fallback。中间成果只允许保存为明确不得合并或发布的专用集成分支checkpoint，不得用兼容路线换取全仓绿色。

### 16.2 `001B`阻塞项逐项关闭表

| ID | 战略审核阻塞项 | 唯一关闭规则 | 位置 |
| --- | --- | --- | --- |
| O-1 | editing与commit owner混淆 | editing只拥有closed change/prepare；唯一ProjectSession commit Project/history/revision/published state | §4.1、§7.1、§15 |
| O-2 | source-context identity/revision owner不清 | 唯一ProjectSession发行immutable projection及pair；Workspace只拥有registry/reservation与Save As协调 | §4.1、§4.3、§6、§7.1、§12.3 |
| O-3 | 两端复制common freshness比较 | Preview/Export必须委托唯一`accept_program_preflight_result()`，只追加device或Delivery/target字段 | §4.3、§6.4、§9 |
| O-4 | recovery action owner混杂 | media action归preflight；device/visual-only归app；Delivery/provider/target归export；capability按final consumer映射 | §8.6 |
| E-1 | Asset事实按dependency复制 | baseline/location/current/comparison按Asset唯一，stream/binding/decode按dependency分组 | §7.1–§7.3 |
| E-2 | 同Asset完整性规则缺失 | missing/extra/duplicate/contradictory各有唯一invalid code，禁止择优 | §7.2–§7.3、§8.3、§10 |
| E-3 | expected location不可计算 | closed expected/current location三元组逐值产生`LOCATION_EXPECTATION_CHANGED` | §7.2 |
| E-4 | timing/transform与kind矩阵不完整 | DTO补入`presentation_offset`和`VideoDisplayTransform`，video/audio required/forbidden逐列固定 | §7.2–§7.3 |
| E-5 | media issue需message或重新probe | declaration、Relink、binding、baseline与missing fact全部只读冻结字段机械计算 | §7.2–§7.3、§9 |
| S-1 | phase分类缺失 | constructor、内部组合、same-owner revision、foreign origin、环境判定、外部acceptance分表固定 | §8.1、§10 |
| S-2 | INVALID与STALE可竞争 | evaluator只出ready/blocked/invalid；只有result acceptance能新建stale | §6.4、§8.1、§9 |
| S-3 | target外部修改混合两态 | target kind/intent/auth fresh真值表与旧result acceptance分phase，conflict/auth/stale互斥 | §7.6、§8.5、§10 |
| S-4 | union/code字段不closed | shared与两端result/issue aliases、consumer内部重复字段及每个code唯一DTO/必有字段均列明 | §6.3、§8.2–§8.5 |
| S-5 | capability unknown无typed原因 | `CAPABILITY_UNKNOWN`必须携带`CapabilityUnknownReason` | §7.4、§8.4 |
| S-6 | `INVALID_REQUEST_SHAPE`不可合法形成 | 删除该code；局部错误由constructor拒绝，跨DTO违约才形成closed invalid result | §8.1–§8.3 |
| S-7 | code到恢复动作非规范 | 每个code按最终consumer进入唯一owner enum映射，声明顺序精确去重 | §8.6–§8.7 |
| S-8 | required space伪称exact | lower bound/optional conservative upper bound产生insufficient、unknown或proven pass | §7.6、§8.5、§10 |
| I-1 | preflight主线缺前置顺序 | baseline Contract → Core/JSON → editing/session →恢复入口→media→两端preflight→cutover | §15 |
| I-2 | 无baseline恢复前可cutover | baseline持久化与unverified显式恢复入口是硬前置 | §7.1、§15 |
| I-3 | §15被误作立即授权 | §15明确仅为未来恢复preflight主线的内部顺序 | §15 |
| I-4 | 历史下一全局战略门不清 | 当时（001C）Contract Accepted/收口后曾暂停preflight并转`DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001`；该暂停后来解除并产生002T代码，v0.4-only reset复审、原子实施及最终验证也已完成 | §15、§18–§20、PROJECT_CONTEXT |
| I-5 | 阶段状态可能提前Accepted | 本文、索引与Context现在一致登记cutover、artifact、完整自动门和正式人工smoke已完成，同时继续明确完整Media Product尚未完成 | §1、§18–§20、导航文档 |

### 16.3 `001C`微型返修关闭表

| ID | 001B复审反例 | 001C唯一关闭规则 | 位置 |
| --- | --- | --- | --- |
| C-1 | Workspace可能被误写为source-context共同issuer | ProjectSession唯一发行pair；Workspace只协调Save As并交换自己的registry claim，未来claim correlation必须独立命名/owner | §4.1、§4.3、§6.5、§7.1、§12.3、§17 |
| C-2 | consumer专属内部重复字段缺少closed INVALID | Preview 3码、Export 6码逐字段一对一；每码唯一DTO、result alias、Details恢复和矩阵行 | §6.3、§8.5–§8.6、§10 |
| C-3 | target conflict与overwrite authorization输入可重叠 | fresh真值表按kind→intent→authorization分支；旧result变化只在acceptance产生stale | §7.6、§8.5–§8.6、§10 |
| C-4 | capability结构缺失可能写成unknown，PSE-035漏reason | 结构违约一律invalid；未观察必须显式unknown+reason并blocked；共同向量逐值比较support/reason | §7.4、§8.4、§10–§11、§14 |

### 16.4 战略复审结论

001C已把机械规则收敛为唯一方案，战略复审结论为`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`。已接受范围是：

1. 顶级纯Python `movix.preflight`作为共同Program资源/能力子判定与common comparator owner，现已实现；
2. Project/Core持久expected baseline、media observation/comparison、editing prepare与ProjectSession commit的分层owner；
3. 四态顶级status，unsupported/unknown只作typed blocking issue，stale只由result acceptance产生；
4. §15的历史硬前置与实施顺序；它已由Accepted §19替换为v0.4-only原子cutover，当前不得宣称完成。

001C结论当时只接受设计边界；002T是独立的后续实施授权。当前未发现违反Product、Accepted Architecture/ADR、Contract内部矛盾、不可实现、数据损坏或双owner的剩余阻塞性冲突。

## 17. 反向检查

| 检查问题 | 结论 | 依据 |
| --- | --- | --- |
| owner是否唯一 | 是；shared判定/comparator、Preview final、Export final、media observation、Core baseline、editing prepare、ProjectSession commit分别唯一；source-context pair也只由ProjectSession发行 | §4、§7.1、§12.3 |
| 是否改变Program owner或内容 | 否；exact success只读回传，adapter不遍历graph | §5、§6、§11 |
| DTO能否表达全部结果 | 是；ready/blocked/stale/invalid + shared/consumer typed issue/notice；Preview 3类与Export 6类内部不一致均有独立invalid DTO | §6.3、§8、§10 |
| Asset级与dependency级evidence是否可能重复owner | 否；每Asset唯一baseline/location/observation/comparison，每dependency唯一stream/binding/decode evidence | §7.1–§7.3 |
| 全部media issue是否可机械计算 | 是；expected/current、signature、dependency与closed fact field足以计算，不读取message、不重新probe | §7.2–§7.3 |
| semantic invalid/unsupported/unknown是否被混入preflight | 否；失败根本不运行，capability unsupported/unknown属于blocked | §8.1、§10 |
| INVALID与STALE是否可能对同一phase竞争 | 否；shared及consumer-specific内部比较只出invalid，已形成result的外部acceptance才出stale | §6.3–§6.4、§8.1、§9–§10 |
| target conflict/auth/stale是否可能重叠 | 否；fresh evaluator按kind/intent/authorization互斥，旧result只进入acceptance stale | §7.6、§8.5、§10 |
| 状态矩阵是否覆盖请求列出的所有情况 | 是；包含constructor/shared及consumer组合/origin/revision、empty、Asset/stream/capability集合、media/binding/geometry、四种能力组合、device/visual-only、Delivery/target互斥/stale/retry/多标签 | §10 |
| correlation能否防止旧结果冒充fresh | 是；完整owner-scoped correlation及§6.3全部重复字段逐值比较，Preview current与Export frozen接受域分离 | §6 |
| Save/Save As/编辑/媒体与设置变化是否有确定失效规则 | 是 | §6.5、§12.3 |
| observation与纯判定副作用是否分离 | 是；I/O先冻结，evaluator零I/O/零mutation | §12.1–§12.2 |
| renderer/backend启动边界是否明确 | 是；ready + exact correlation + fresh复核 | §12.4 |
| 运行期变化是否会改写节目或fallback | 否；全部转稳定runtime error | §12.4 |
| issue/action能否稳定排序、精确去重并完整映射 | 是；closed origin/key/rank与每code owner映射，无message/dict | §8.6–§8.7 |
| hidden lower与旧resolver是否可能回流 | Contract拒绝；extra evidence invalid，后继AST/调用扫描 | §9、§11.4、§14 |
| 多标签是否可能跨origin投影 | 否；tab/session/runtime/request完整接受域 | §6、§10 |
| 是否返回部分可执行指令 | 否 | §8.2、§9、§12.2 |
| 是否提前修改API Map/Product完成状态 | 否；只有已经实现并公开的名称进入API Map；代码cutover不等于全部PM/EDL/Media场景或Product完成 | §1–§3、§13 |
| cutover前置与全局下一门是否唯一 | 是；§19已supersede历史baseline/Accept前置，Open、Preview与Export全部真实consumer已按v0.4-only路线接线并删除轻量Media Panel/Recheck及旧路线；artifact与完整自动验证已通过，正式`movix`人工通过证据只属于历史v0.4-only Media cutover，不是本次Strict Relink GUI证据；本次Strict Relink GUI仍为`DEFERRED`。结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布 | §15、§18–§20 |

## 18. Accepted停止线与下一步

本文既有owner、依赖与preflight实现证据保留；其旧unverified/Accept/legacy媒体规则只作历史索引，已由§19 supersede。当前状态是**v0.4-only reset已接受；历史v0.4-only cutover人工门已通过，但本次Strict Relink GUI仍为`DEFERRED`**，已提交为`21c54e4`；`integration/expected-media-v04`尚未合并或发布，完整Media Product仍未完成。

当前实现结果（截至`IMPL-V04-ONLY-MEDIA-CUTOVER-001B-MEDIA-PREFLIGHT`）：

- `build_program_consumer_preflight_request()`是Program、Project、observation与capability evidence的唯一共享装配入口；共同判定只由`evaluate_program_consumer_preflight()`拥有。
- Preview使用realtime capability evidence，Export使用offline/delivery evidence；二者只在`ProgramPreflightReady`后创建runtime/plan/backend请求。
- fresh完整unverified与match在binding、required facts和consumer capability满足时返回READY；changed、missing、offline及unsupported/incomplete返回typed blocked；stale/invalid不执行外部副作用。
- `movix.media`、`movix.program`与`movix.preflight`只接受strict local target；共享adapter只消费唯一observation owner提供的冻结DTO，不执行probe或写回baseline。
- Export job execution baseline继续只证明单次job期间source未变化，不写回Project expected baseline。
- app package、Workspace、Qt与旧Accept链的原子删除/接线已由001C及后续001D批次完成；当前 Strict Relink 已由Media Panel、唯一ObservationOwner、Router与ProjectSession接入，自动门已通过。正式`movix`人工通过证据只属于历史v0.4-only Media cutover；本次Strict Relink正式GUI仍为`DEFERRED`。当前v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`但尚未合并或发布；Replace和完整Media Panel仍属于后续独立Media产品阶段。

## 19. v0.4-only Media Admission reset（Accepted）

本节与[Expected Media Baseline §18](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)共同组成唯一Accepted reset设计。前文旧的baseline阻塞、Accept恢复、legacy/opaque前置和相关标识符仅作为历史索引，均由本节supersede；本节以下内容是当前唯一规范。直接Product锚点为`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`、`MA-SC-042`–`MA-SC-050`、`PM-REQ-073`–`PM-REQ-083`与`EDL-REQ-024`–`EDL-REQ-033`。

### 19.1 共同evidence与结果变化

- `MediaBaselineUnverified`继续是合法、完整、可比较的typed结果；它不再产生blocking issue。只有同一Asset的fresh `AssetObservedMedia`、完整FULL_SCAN、strict binding、required stream facts与capability evidence全部满足时，unverified才可进入READY。
- `MediaBaselineMatch`继续允许；`MediaBaselineChanged`继续唯一产生`MEDIA_CHANGED`并阻塞。
- `AssetUnavailableMedia`继续产生`MEDIA_MISSING`或`MEDIA_OFFLINE`；`AssetUnresolvedMedia`及decode/capability不完整继续产生各自typed blocked。不得把unknown/failed解释成unverified success。
- 当前代码不再提供`ProgramPreflightBlockedCode.MEDIA_UNVERIFIED`或`ProgramMediaRecoveryAction.ACCEPT_MEDIA`；这两个旧标识符仅保留为删除审计文字，不是可用状态、恢复动作或公共API，不保留deprecated alias、隐藏fallback或message兼容。
- 当前request/evidence/result/comparator与两端adapter统一使用`expected_media_set_id/revision`；它们关联Project中“每Asset可空baseline集合”的exact Project revision，不暗示每个Asset已经accepted，不保留旧字段双写。
- `ProgramAssetEvidence.expected_baseline`继续允许`None`；`comparison`对fresh observed Asset必须非`None`，并机械为unverified/match/changed之一。missing/unsupported observation不伪造comparison。
- shared assembly及Preview/Export纯adapter只接受`MediaObservationOwner`冻结的`MediaObservationDelivery`，不接受裸`AssetMediaObservation`。每个Program dependency Asset逐值校验delivery request asset、Project exact local target、完整tab/session/runtime/project/source-context scope、request/result/target resolved location；expected location只从Project target与ProjectSession-issued source-context location projection建立，不从result location反向推导。所需证据等级由消费者声明的`ProvisionalMediaPolicy`决定：`REQUIRE_FULL_SCAN`要求`FULL_SCAN`证据，`ON_DEMAND_PTS`（仅Preview）与`CONSUMED_RANGE_PTS`（仅Export）允许非READY Asset使用quick index证据，策略与`ConsumerKind`的配对在装配与求值两侧都校验。`ProgramAssetEvidence`同时携带持久`validation`与可空的`validation_failure` token；只有`FULL_SCAN_FAILED`可携带token，未携带token的失败一律保守阻塞。
- `ProgramMediaEvidenceSet.set_id/revision`以及correlation和capability对它的引用必须逐值使用同一`MediaObservationOwner`发行的batch `evidence_set_id/revision`；每个Asset evidence另保留其physical work delivery的`evidence_id/evidence_set_id/revision`。不同physical work的work-level set/revision可以不同；consumer request ID/revision不得伪造media provenance；混合batch set/revision、foreign scope/target/location或其他矛盾组合在runtime前终止。

顶级`READY/BLOCKED/INVALID/STALE`四态不变。五类最终媒体状态由现有closed observation/comparison组合表达，不新增第二枚举owner：

| 状态 | DTO组合 | shared结果 | 当前Preview/Export与Accepted未来恢复方向 |
| --- | --- | --- | --- |
| unverified | `AssetObservedMedia + expected_baseline=None + MediaBaselineUnverified` | 其他共同证据满足时无media issue | 当前可按现有规则READY；不建立baseline |
| match | `AssetObservedMedia + expected_baseline!=None + MediaBaselineMatch` | 其他共同证据满足时无media issue | 当前可按现有规则READY；不改写baseline |
| changed | `AssetObservedMedia + MediaBaselineChanged` | `BLOCKED + MEDIA_CHANGED` | 当前Preview/Export仍typed blocked，当前无Media mutation恢复入口；Accepted未来恢复原媒体或明确Replace |
| missing | `AssetUnavailableMedia` | `BLOCKED + MEDIA_MISSING/OFFLINE`，保留exact reason | 当前Preview/Export仍typed blocked，当前无Media mutation恢复入口；Accepted未来恢复位置或严格Relink |
| unsupported | `AssetUnresolvedMedia`或stream/decode/capability typed unsupported/incomplete | 对应typed `BLOCKED`，不fallback | 当前Preview/Export仍typed blocked，当前无Media mutation恢复入口；Accepted未来修正输入、媒体或明确consumer设置 |

Observation lifecycle本身不等于上述五个final media state。`FAILED`若携带closed `AssetUnavailableMedia/AssetUnresolvedMedia`，其result仍投影为对应missing/unsupported typed blocked；worker failure无result、pending/cancelled/stale/closed及request invalid/stale全部在runtime启动前结束。这一分层保证DTO能表达全部结果而不把生命周期、环境阻塞和Project媒体状态塞进一个万能enum。

### 19.2 I/O、side effect与revision

media/capability/Export target observation可以在admission前I/O，完成后必须冻结closed DTO并释放handle。shared与consumer pure evaluator仍为零I/O、零Project mutation。Preview decoder/render/device start以及Export plan/backend/temp/publish只在final READY且完整correlation复核相等后发生。

`unverified` READY不推进Project、history、dirty、Project revision或expected-media correlation revision；只有media observation owner推进自身attempt revision，consumer创建新请求时推进自身generation。正式Import/Replace/Relink仍只能由ProjectSession在独立Project事务中推进Project；preflight永不调用这些事务。observation、Recheck、Preview/Export成功均不能建立baseline。

上述正式Import/Replace/Relink语义是已Accepted的产品行为，其中确认Import集合原子提交、建立baseline及进入统一history的正式 Import 已交付；Replace使用候选媒体的fresh完整证据原子替换baseline；Strict Relink只更新同一Asset semantic target，不建立、清空或重置baseline。所有mutation服从唯一`ProjectSession`与`movix.editing` history边界，成功恰有一个history entry并按既有Contract推进Project revision；failure/cancel/stale保持Project、history、dirty和revision不变，Undo/Redo不执行media I/O。当前剩余正式 Replace入口和其他Media mutation恢复入口尚未实现。

### 19.3 原子实施与停止线

preflight变更已与v0.4-only reader、strict local target、旧Accept路线删除、Preview/Export全部consumer、fixture/vector/example/smoke重建收口在同一提交。以下仅是删除审计，不是稳定分支的活跃双路线规则：

- 一端允许unverified、另一端仍阻塞；
- 同时存在旧baseline字段与`expected_media_*`字段；
- 旧unverified标识已删除但Qt/Media Panel仍提供Accept；
- 新evaluator失败后调用旧resolver、旧provider、旧stream或旧schema；
- 只有测试消费的新DTO/adapter，或通过compatibility alias保持旧oracle。

001C1已按§20实现batch/provenance并将当前公共面同步为47项；001C3已完成Qt Preview/Export真实consumer接线、删除旧轻量Media Panel/Recheck路线并将app planning边界公开。代码`__all__`、API地图、artifact与自动门均已完成校准和验证；正式产品人工通过证据仅属于历史v0.4-only Media cutover，本次Strict Relink GUI仍为`DEFERRED`。本批结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布。

实施状态：001B已完成media/program/shared preflight及Export直接adapter的五态切换，字段与enum按本节唯一命名收口，Program测试向量已重建为v0.4-only。001C1已实现同一owner发行的多Asset batch、physical work复用、逐Asset provenance及Preview/Export直接batch adapter；shared assembly验证exact target/scope/location并保留work-level evidence set/revision。001C2已删除Workspace旧Accept链，001C3已将Preview与Export真实Qt consumer接入唯一Workspace owner batch路线并删除旧轻量Media Panel/Recheck路线；`MediaObservationBatchPlan`及纯builder由`movix.app.media_observation_planning`拥有并从`movix.app`根入口公开。001D1完成当前v0.4 artifact重建，001D2完整自动门通过，001D4正式`movix`入口人工复验只覆盖历史v0.4-only Media cutover。本次Strict Relink自动回归已通过，正式GUI仍为`DEFERRED`。v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`但尚未合并或发布；完整Media Panel及完整Media Product仍未完成。

## 20. Observation batch provenance design（001，Accepted；001C1已实现，001C3已完成Qt consumer接线）

本节与[Expected Media Baseline §19](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)共同解决`OPEN-050`、`OPEN-051-R`、`OPEN-053-R`、`MA-SC-042`–`MA-SC-050`、`PM-REQ-079`–`PM-REQ-083`与`EDL-REQ-029`–`EDL-REQ-033`所要求的多Asset observation provenance。它只修正“一个Program必须有一个物理work set/revision”的不可实现前提；不改变Program语义、Project baseline owner、consumer专属policy或preflight纯判定边界。设计已Accepted，001C1已实现media/preflight及直接Preview/Export adapter边界，001C3已完成Workspace/Qt真实batch-only接线。

### 20.1 唯一输入与DTO

当前shared assembly的唯一媒体输入是同一个`MediaObservationOwner`发行的final batch DTO：

```python
MediaObservationBatchDelivery =
    PendingBatch
  | ReadyBatch
  | FailedBatch
  | TerminatedBatch       # CANCELLED | STALE | CLOSED
```

共同字段为`subscription_id`、batch owner-issued `evidence_set_id`和按`asset_id`排序的`members: tuple[MediaObservationDelivery, ...]`；`ReadyBatch`/`FailedBatch`另有batch owner-issued `revision`。`PendingBatch`与`TerminatedBatch`没有可用于preflight的batch revision。每个member仍保留exact request、work key、`evidence_id`、work-level `evidence_set_id/revision`、lifecycle、result和typed failure。这里的两个set/revision层级不可混用：batch set/revision证明“这一份consumer observation snapshot”，member set/revision证明“该Asset对应的physical work evidence”。

`ProgramMediaEvidenceSet.set_id/revision`、`ConsumerPreflightCorrelation.media_observation_set_id/revision`和`ProgramCapabilityEvidenceSet.media_observation_*`必须逐值等于batch set/revision。`ProgramAssetEvidence`必须增加只读`observation_provenance`，至少包含`work_key`、`evidence_id`、work-level `evidence_set_id`和work-level `revision`；不得只把member observation复制进去而丢掉来源。`ProgramAssetEvidence`仍恰好一条/Asset，`ProgramStreamEvidence`仍恰好一条/Program dependency。

#### 20.1.1 Public app planning boundary

`movix.app.media_observation_planning`是consumer batch planning的owner module，`movix.app`根入口公开以下两个名称：

```python
@dataclass(frozen=True, slots=True)
class MediaObservationBatchPlan:
    program: ProgramEvaluationSuccess | None
    scope: MediaObservationScope
    request: MediaObservationBatchRequest

build_media_observation_batch_plan(...)
```

`build_media_observation_batch_plan()`只读取当前Project并进行Program evaluation、scope冻结和请求集合计算；它按当前Program unique dependency Asset集合生成精确的`asset_id`排序，零Asset、单Asset、多Asset使用同一路线。该builder不执行媒体I/O、不修改Project/history/baseline/revision，也不持有owner终态缓存。Qt Preview/Export只能从`movix.app`公共入口导入这两个名称；不得恢复私有helper、alias或第二实现。

### 20.2 Assembly与owner边界

batch成员集合在owner订阅时冻结，恰好覆盖Program的unique dependency Asset集合，按Asset排序；零dependency Program也通过同一个batch入口提交空集合，单Asset不得走独立快捷路径。所有member request的完整`MediaObservationScope`必须逐值相等，`FULL_SCAN`、target、location和cadence仍逐member校验。

`MediaObservationOwner`仍是唯一owner：内部按`MediaObservationWorkKey`去重，多个不同Asset若指向同一work只执行一次物理观察，并为每个Asset保留独立member。不同work的member可以拥有不同work-level `evidence_set_id/revision`，这是正常情况；consumer不得将delivery tuple手工拼接，也不得制造batch set/revision。只有owner可以发行batch set ID和batch revision。

Preview与Export先通过上述公共planning boundary准备同一owner batch，再调用同一个纯`build_program_consumer_preflight_request(program, project, batch=...)`入口；shared evaluator不接受裸`AssetMediaObservation`、delivery tuple或consumer自行生成的set。两端后续只在同一common preflight结果为final READY时各自继续Preview/Export policy，不能各自重建媒体batch或解释物理work。

### 20.3 生命周期与revision规则

| batch输入/事件 | owner输出 | 能否构造Program preflight |
| --- | --- | --- |
| 任一member PENDING，含READY+PENDING | `PendingBatch` | 否，等待完整batch |
| 全部member READY | `ReadyBatch`，发行一次batch revision | 是 |
| READY与FAILED(closed `AssetUnavailableMedia`/`AssetUnresolvedMedia`)混合 | `FailedBatch`，发行一次batch revision | 是，逐Asset typed blocked |
| 全部FAILED且每项均有closed result | `FailedBatch`，发行一次batch revision | 是，逐Asset typed blocked |
| FAILED含worker failure且无result | `FailedBatch`诊断DTO | 否，不能伪造missing/unsupported/unverified |
| 任一member CANCELLED/STALE/CLOSED | `TerminatedBatch` | 否，整批终止 |
| scope、project/source-context或runtime generation变化 | 未封存batch原子转`STALE` | 否，late result丢弃并完整重发 |
| owner关闭 | `CLOSED` batch | 否 |

batch `evidence_set_id`在订阅创建时发行且永不改变；batch `revision`在最终batch snapshot封存时由owner自己的单调序列发行一次。它不等于任何member revision、最大member revision、hash、`request_id`或`consumer_generation`。终止batch没有可消费revision；work revision与batch revision属于不同domain，不跨域比较。consumer generation变化由app/export丢弃旧batch并新建batch，不能重标记旧batch。取消batch只取消当前consumer subscription及child subscription；没有其他subscriber时owner才取消physical work，因此不破坏共享work。

owner只保留尚未终止的pending batch。final DTO在owner锁内封存并从owner状态移除后，才在锁外通过continuation交给consumer；`observe_batch`不提供终态缓存查询，终态移交后的查询、重复cancel/stale均typed拒绝。late member callback只按subscription identity丢弃，不重建batch、不重复callback或revision；不得新增release、TTL、LRU或consumer清理API。

### 20.4 结果与不变量

`ReadyBatch`的所有Asset分别产生`unverified`或`match`；`FailedBatch`可以同时包含READY Asset和closed failure Asset，后者产生`MEDIA_MISSING/OFFLINE/OBSERVATION_*`等typed issue，整体结果为`ProgramPreflightBlocked`。worker failure无result、PENDING、CANCELLED、STALE、CLOSED、scope违约、Asset coverage违约和target/location违约均在runtime I/O前终止。任何一个Asset失败都不得丢弃其他Asset的ready证据或work provenance。

该设计替换§7.1、§7.2、§8.4、§10及§19中“所有delivery必须共享一个物理owner set/revision”的旧解释；保留“shared assembly只能接受owner冻结证据”“consumer不得伪造provenance”“final preflight零I/O”的不变量。不得用兼容字段、第二owner、shadow set、fallback、hash冒充revision或第二产品路线暂时维持旧调用方。

### 20.5 当前实施与最终验证结果

1. media/preflight：001B/001C1已完成batch request/subscription/delivery、work复用、batch revision、scope/generation失效、provenance和终态矩阵；单work订阅只保留为owner内部primitive。
2. app/Qt：001C2/001C3已完成Open、Preview与Export全部真实consumer的唯一Workspace owner batch-only接线，并删除轻量Media Panel与独立Recheck；planning DTO/builder已从`movix.app`根入口公开，零/单/多Asset与公共导入测试已覆盖。完整Media Panel尚未实现。
3. 删除扫描与聚焦验证：已删除Qt旧Accept/legacy/opaque及single-work调用；Strict Relink的Qt候选检查、stale/取消、Router事务与真实文件owner回归已加入；完整pytest、artifact/example/smoke重建和正式`movix`入口人工Preview/Export/Close/Exit复验均已通过。结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布；正式Replace和完整Media Product仍由后续阶段负责。

001C1已修改media/preflight及直接Preview/Export adapter的公共API和测试；001C2/001C3已完成Workspace/Qt旧链删除与唯一owner batch接线，001D4已完成正式入口人工复验。完整多Asset Media产品闭环仍不得据此宣称完成；本批结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布。本批不执行暂存或提交。

## 21. 独立节目音频原子接线（`IMPL-PROGRAM-INDEPENDENT-AUDIO-ATOMIC-CUTOVER-001`）

本节是当前shared consumer preflight对独立节目音频的实施状态补充，优先于早期仅描述linked-only消费者的历史段落：

- `ProgramEvaluationSuccess`的`audio_contributions`是Preview与Export共同输入。零项不创建decode request；一项只要求该项exact Audio Stream；多项要求单一`AUDIO_CONTRIBUTION_MIX` capability。
- shared evaluation继续由`MediaObservationOwner`/preflight拥有binding、物理首PTS、声明presentation offset、sample rate和source revision比较。声明或观察缺少sample rate、binding、首PTS或revision事实时，结果在READY前typed阻塞，不构造Audio decode request。
- Preview与Export各自的final capability evidence目前不支持`AUDIO_CONTRIBUTION_MIX`。多贡献因此分别进入`CAPABILITY_UNSUPPORTED`（future provider无法确定时保持typed `CAPABILITY_UNKNOWN`），不得启动coordinator、decoder、device、backend、temp file或output I/O。
- READY后的单贡献请求只携带批准的exact Audio binding、物理首PTS、source sample rate、timeline/source range和既有correlation/generation/device epoch；shared preflight之外的consumer不得遍历Timeline或查询`AVClipLink`。
- 取消、generation/device epoch变化和stale result继续沿用既有丢弃规则；Program/preflight/runtime不写Project、history、dirty或revision。mixer DSP、Timeline unlink入口、Diagnostics runtime/Entry grammar和完整Media Product仍属范围外或后续门。

本节对应的实现由`src/movix/preflight/_evaluation.py`、Preview/Export final preflight及其现有测试共同证明；本批不新增preflight DTO、compatibility alias或第二Diagnostics路线。
