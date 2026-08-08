# ADR-0004：Sequence 聚合与共享 Program Semantic Evaluation owner

- 状态：**Accepted；2026-07-27经战略总对话审核接受，2026-07-28由`DEC-PROJECT-EDIT-001`修订编辑迁移路线，2026-08-06由`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`接受consumer preflight owner增量**
- 接受范围：方案B及本ADR所列owner、依赖与直接替换边界
- 日期：2026-07-27
- 实施授权：ADR自身不提供blanket授权；Model/History、JSON/NPE-CUT已按各自独立授权完成，`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`由用户于2026-08-04独立授权，并于2026-08-05由`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`完成最终战略审核；Consumer Preflight/Adapters Contract虽已Accepted，但`movix.preflight` package、baseline/schema、preflight实现、cutover与产品接线仍未授权或实现
- 适用范围：Movix v2 第一代 Sequence、ProgramSettings、统一 Program Semantic Evaluation 及 Preview/Export consumer preflight边界
- 相关文档：`docs/architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md`、`docs/program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md`、`docs/architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md`、`docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md`、`docs/product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`、`docs/product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`

## Context

当前 Core `Project` 可以持有多个 `Timeline`，并以可空 `main_timeline_id` 指向一个技术主 Timeline。每个 Timeline 已经拥有稳定 ID、edit rate、Track/Clip graph、精确时间、binding/display transform和A/V link。Simple Plan Compiler只创建一个Timeline并设为main；editing、Preview与Export都显式绑定一个`timeline_id`。

这些基础已经验证Track/Clip、精确时间、关联A/V原子编辑、有限top-visible + linked original audio Program、Preview/Export边界比较、Export freeze与媒体revision语义。但当前模型没有持久Sequence/ProgramSettings；Canvas是session-only；Timeline history只覆盖有限Clip编辑；Preview和Export分别直接读取当前resolver。

已接受Product / Requirements同时要求：

- 第一代每工程只有一个用户可见、可编辑、可交付Sequence；
- Sequence的节目设置持久化并进入统一Project history、dirty、Save/Reopen；
- Timeline、Program Monitor与Export解释同一个节目；
- Source Monitor不成为Program真相；
- 未来audio、color、effects、titles/captions继续扩展同一Program语义；
- AI与手动编辑作用于同一Core Project和线性history；
- Workspace只选择标签，不拥有Sequence或Program真相。

需要选择长期Sequence/Timeline关系、ProgramSettings owner及Preview/Export共享求值owner，避免把当前技术`main_timeline_id`或有限resolver提升为专业Program上限。

产品负责人进一步确认，AI与人工必须共同操作一套标准Timeline结构：视频source trim、Program位置、Track位置，以及audio、text/title/caption、transition/cut和有时间或对象归属的effects/mask/keyframe，都属于同一graph或graph-owned领域对象。Sequence-global设置与这些对象内容必须有明确分界。

## Decision

采用并接受方案B：“**Sequence aggregate通过引用排他拥有唯一Timeline/Track/Clip graph并拥有ProgramSettings；独立平台无关`movix.program`领域层拥有共享Program Semantic Evaluation**”。该决定已于2026-07-27经战略总对话审核接受。

具体决定为：

1. Core Project持久拥有产品Sequence；第一代恰好一个用户可见Sequence，因此它自动是唯一Program，不建立session-only current Sequence selector。
2. Sequence拥有稳定产品identity，并通过引用排他拥有exactly one现有Timeline graph；同一可变graph在一个Project内最多归属一个Sequence。Project容器可寻址graph不代表共享所有权。
3. Track/Clip只保存在该graph中。视频source trim、Program位置、Track归属/顺序、audio、text/title/caption、transition/cut，以及有时间或Clip/Track/transition/text对象归属的effects、mask、keyframe都属于同一graph或graph-owned领域对象。
4. Sequence拥有ProgramSettings。ProgramSettings只覆盖真正Sequence-global根设置：至少包括edit rate、Canvas/pixel geometry、Program audio intent、Program color intent，以及未来经Contract确认且不承载可编辑对象内容的全局policy/root selection。Sequence-master effect若具有stack顺序、参数、mask或keyframe，仍是graph-owned节目对象；ProgramSettings不得吸收这些内容。
5. edit rate的目标唯一产品owner是ProgramSettings。当前Timeline字段属于迁移事实；后继Contract不得保留两个可独立修改的rate。
6. `Project.timelines`与`main_timeline_id`继续被承认为v0.2技术事实和迁移输入，但不定义Product Sequence数量、current Sequence或长期Program identity。
7. Timeline edit和ProgramSettings修改通过同一个Project mutation/history边界提交。`movix.editing`拥有平台无关Project transaction/history语义；per-tab Project Session拥有history生命周期、完整saved baseline、dirty和Project revision。
8. AI候选只有成功Accept后才通过同一mutation边界成为普通Sequence/Program内容；不建立AI私有Timeline或history。
9. 新的明确领域包`movix.program`拥有只读、确定性、平台无关Program Semantic Evaluation，只依赖`movix.core`和标准库。它从Project/Sequence/time解释节目语义及共同能力需求，不接收media/backend readiness，不拥有Project、不修改history、不执行preflight、媒体I/O或渲染。
10. Program Monitor负责realtime transport/scheduling、realtime preflight与前台显示；Export负责冻结、offline preflight/scheduling和文件交付。两者共同消费同一节目语义和能力需求，但可以因实际实时/离线能力不同得到不同的显式preflight结果。
11. consumer/media/backend preflight与semantic evaluation严格分离。media/backend提供物理观察，consumer adapter负责转换；能力差异、missing或stale只能改变preflight结果，不能改变节目内容、能力需求或另建consumer私有语义。
12. renderer/backend只在preflight允许后执行evaluation，不重新决定节目语义。PyAV、Qt、decoder、audio device、GPU texture、frame/sample cache、字体句柄与文件句柄不得进入core或program领域层。
13. graph内unsupported/unknown/invalid语义由semantic evaluation明确拒绝；媒体缺失、stale或backend能力不足由对应consumer preflight明确阻塞或按已授权政策确认，任何一端都不能静默跳过。
14. cache只保存与exact输入revision及相应能力/媒体证据绑定的可重建派生结果；cache状态不进入Project/history/dirty。
15. 首个Sequence/Program产品闭环拆为Model/History、JSON Migration、Program Semantic Evaluation、Consumer Preflight/Adapters、产品接线/验收五个独立授权和验收子批次；前一批完成不能由后一批集成结果代替。
16. 原生Project级编辑入口与per-tab Project Session/unified history是唯一目标编辑边界。旧`TimelineEditSession`、`EditHistory`及其独立command stack不演进为compatibility adapter，不保留H3-backed双构造路线，也不与新owner长期并存；只复用能够直接符合新模型且不引入影子Project/history/cursor的领域语义和测试向量。真实调用方直接迁移后删除旧实现。
17. 已接受但尚未实现的纯Python顶级领域包`movix.preflight`拥有共享Program source/capability evidence词汇、规范化、共同纯子判定和唯一common correlation comparator。其固定依赖是`movix.core + movix.program + movix.media`公共纯值与标准库；它不得依赖app、export、Qt、PyAV或具体backend，core、program和media也不得反向依赖preflight。
18. `movix.app`继续拥有Program Monitor最终realtime policy、result与lifecycle；`movix.export`继续拥有最终offline/delivery policy、result与lifecycle。两者只可在`movix.preflight`实现并公开后依赖其公共纯API；共享子判定不成为第三个consumer，也不接管最终ready。
19. expected media baseline的持久真相属于Core Project；当前物理media observation与纯比较属于`movix.media`；`movix.editing`只拥有closed baseline change与pure prepare；每标签唯一ProjectSession原子提交Project/history/revision/published state，并独家发行和推进immutable path/source context projection及`source_context_id/revision`。Workspace只拥有canonical path registry/reservation与Save As外层协调，不成为第二个source-context issuer或commit owner。
20. consumer preflight只能读取exact Program结果并结合冻结证据判定，不得重新遍历graph、改写Program semantics/dependencies/requirements、修改Project/baseline/history，或在失败时回退旧resolver。baseline持久化和unverified媒体显式恢复入口完成前，Preview与Export均不得cutover。

未来nested、multicam、compound或复用能力不得默认让多个Sequence共享同一可变graph。若未来产品确需其他ownership模型，必须作为本ADR的显式替换评审，而不是在实现中放松1:1约束。

以上名称是架构角色，不是公共API登记。Consumer preflight的候选类型、状态、错误与correlation由已接受的Program Consumer Preflight / Adapters Contract约束；baseline字段/schema、迁移规则及最终公开API仍须由对应后继Contract与独立实施审核决定。

上述17–20项只接受长期owner与依赖边；`movix.preflight` package当前不存在，本ADR不据此提供blanket implementation授权，也不允许提前登记候选API或改变当前公共数量。

## Alternatives considered

### 方案 A：当前 Timeline 直接演进为产品 Sequence

优点是最大复用现有对象且不会天然复制Track/Clip。拒绝原因是Timeline将同时承担编辑graph、ProgramSettings、产品identity、多Sequence生命周期和跨video/audio/color/effects/text的求值根，职责会持续膨胀；也难以区分技术/legacy Timeline graph与用户产品Sequence。当前timeline-scoped history还会继续妨碍Project级统一history。

### 方案 B：Sequence aggregate排他拥有唯一Timeline graph和ProgramSettings

采用，并已由产品负责人确认。它保留现有graph、精确时间和编辑测试价值，以排他1:1 ownership防止可变graph alias，同时给持久节目设置、产品identity、未来多Sequence与共享semantic evaluation清晰owner。代价是需要新聚合、Project级history、JSON迁移、semantic evaluator与consumer preflight Contract，但这些工作建立的是长期边界而非临时拼接。

### 方案 C：ProgramSettings放在Project全局，继续用`main_timeline_id`代表节目

拒绝。该方案初期改动最少，但把legacy locator、current selector和Program identity混在一个指针上。未来多Sequence必须把全局settings拆回Sequence；Preview/Export freeze需要拼装Project global settings与main Timeline；settings和Timeline edit容易继续分属两条history，长期返工最大。

### 方案 D：保留旧Timeline session并以compatibility adapter或双路线迁移

拒绝。该方案即使让adapter委托Project Session，也会把旧方法族、旧result/error、兼容history projection和legacy standalone构造继续变成新架构的约束，并在迁移期扩大双owner、影子状态和调用方分叉风险。`DEC-PROJECT-EDIT-001`明确选择原生Project编辑API与调用方直接迁移：旧代码只按可直接复用的领域primitive和测试向量评估，不建立长期兼容层。

## Consequences

正向后果：

- Track/Clip只有一份真相，同一可变graph最多一个Sequence owner，同时Sequence获得稳定产品identity和持久ProgramSettings；
- AI与人工共享的标准Timeline可以统一承载trim、placement、Track、audio、text/caption、cut/transition及对象effect/mask/keyframe；ProgramSettings保持为Sequence-global根而非内容杂物箱；
- 第一代无需current Sequence session state，也不会提前暴露多Sequence；
- 当前Core graph、精确Time、binding/display transform/A/V link、editing原子性及Preview/Export hard-cut向量可以迁移复用；
- Program Monitor与Export有单一平台无关节目解释owner和共同能力需求；各自preflight可以反映realtime/offline能力差异而不分叉节目；
- 共享preflight证据、共同纯子判定和freshness比较有唯一未来owner，同时app/export保留最终consumer policy/result/lifecycle；
- Core baseline、media observation、editing prepare、ProjectSession commit/source-context发行边界保持分层，不形成第二truth或第二commit owner；
- Core/program保持无Qt/PyAV/GPU依赖，renderer和第三方库可以在叶子边界替换；
- Workspace/per-tab Runtime继续只拥有生命周期与瞬时状态，不拥有Program真相。

代价：

- Core/Project JSON需要显式Sequence与ProgramSettings演进，并解决Timeline edit rate过渡；
- 现有`TimelineEditSession`、`EditHistory`及其独立command stack必须由原生Project级编辑入口直接替代，并在真实调用方迁移完成后删除；
- Preview与Export需要迁移为Program Semantic Evaluation消费者，并分别建立realtime/offline preflight与media/backend adapter；
- v0.2多Timeline输入需要独立无损迁移政策，JSON Migration子批次不能只取main后覆盖；
- 新`movix.program`增加一个领域边界，需要Contract、语言无关向量和依赖测试；consumer preflight还需要共同能力词汇和跨consumer一致性证据。
- 首个产品闭环需要五个独立子批次及真实产品接线验收，不能用单一大批次掩盖未完成边界。

## Limitations

- 本ADR不定义公开API、DTO、Protocol、字段、schema、错误码、migration算法或renderer instruction格式；
- 不授权五个产品闭环子批次中的任何Contract或实现，也不授权多Sequence、Monitoring、ExportPlan vNext、renderer、GPU/DSP/font库、proxy/cache、AI入口或Qt composition；
- 不修改当前Core/Project JSON/Preview/Export Contract；当前运行行为仍是多个技术Timeline可能存在、session-only Canvas和有限top-visible + linked original audio；
- 不决定`OPEN-041`或Interchange / Extensibility候选；
- ProgramSettings不是万能字典，未来领域对象owner仍需各自Contract固定；consumer preflight结果也不是ProgramSettings或Project内容。
- `movix.preflight` package、其候选API、baseline/schema、Preview/Export preflight与cutover均尚未实现；本ADR及Accepted Contract都不自动授权这些工作。

## Replacement triggers

只有出现以下证据才重新评审，不能在实现中静默偏离：

1. Product正式要求一种不能由“Sequence排他拥有唯一Timeline graph”表达的节目结构，并且通过新的graph-owned对象仍无法满足；
2. 未来nested/multicam或多Sequence出现经产品确认的共享需求，并有证据证明snapshot、copy-on-write或新的compound owner均不能满足；在新ADR接受前不得共享同一可变graph；
3. 共享Program Semantic Evaluation无法在保持平台无关和确定性的前提下承载已锁定专业语义，需要拆分新的稳定领域层；
4. 可靠性能证据证明纯Program语义边界必须与renderer共同演进；即使如此，也不得让Qt/PyAV/GPU对象进入Core或让Preview/Export各自解释节目；
5. v0.2合法多Timeline迁移无法在不丢数据的前提下进入第一代单Sequence模型，需要新的存量内容产品政策。

## Verification obligations

后继Contract和实现至少证明：

- 新工程一个持久Sequence/ProgramSettings，保存重开identity和内容不变；
- Sequence排他拥有exactly one graph、同一可变graph最多一个Sequence owner；没有重复Track/Clip，ProgramSettings与Timeline没有可分叉edit rate；
- trim/placement/Track、audio、text/title/caption、transition/cut和有时间或对象归属的effect/mask/keyframe只存在于同一graph或graph-owned对象；ProgramSettings只包含Sequence-global根；
- Timeline edit与ProgramSettings修改共享单一history、dirty和Project revision；
- AI/手动提交、Undo/Redo、no-op、失败和stale保持原子；
- Program Monitor/Export对hard-cut fixture共享Canvas、video、audio、time、节目语义和能力需求；
- realtime/offline能力相同时preflight结论一致；能力不同时可以产生不同的显式preflight结果，但semantic evaluation不变且任何consumer都不静默删改节目；
- Export freeze后编辑不改变job；Source Monitor不修改ProgramSettings；
- monitor-only偏好和cache不进入Project JSON；
- v0.2全部Track/Clip、Time、binding、display transform与A/V link无损或安全阻塞；
- 多标签Sequence/runtime/job严格隔离；Qt View重建不改变真相；
- core、compiler、editing、program无Qt/PyAV/GPU反向依赖；
- 对`resolve_video_at()`、AVPreviewCoordinator、ExportPlan、PyAV capability observation与session-only Canvas的复用/降级/替代均有明确回归证据；
- Model/History、JSON Migration、Program Semantic Evaluation、Consumer Preflight/Adapters、产品接线/验收五个子批次各自拥有完成证据，最终产品路径完成针对性人工smoke。

## Accepted scope and next gate

本ADR与Sequence / Program Architecture已于2026-07-27经战略总对话审核接受；2026-07-28的`DEC-PROJECT-EDIT-001`只修订编辑迁移策略，白话含义是“直接建设并切换到原生Project编辑入口，不再维护旧Timeline兼容路线”。ADR本身不自动授权代码、迁移或产品接线，也不得据此恢复旧接线路径。

M1–M3/H1–H3及累计NPE-CUT已经通过各自独立实施与最终战略审核；`AUTH-H4-001`已撤回且未产生提交，旧兼容路线不得恢复。`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`已经按独立用户授权实现纯`movix.program`、47项package-root API和`PSE-001`–`PSE-036`语言向量；它没有修改本ADR的owner、依赖或替换边界，并已由`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`完成最终战略审核。

Program Consumer Preflight / Adapters设计已经由`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`接受，preflight主线暂停已经解除；Expected Media Baseline顺序1 Contract已Accepted，顺序2已启动并完成002A–002C/002C1私有 locator foundation 复审但整体未完成。顺序3及后续仍须独立授权，并继续服从持久baseline、editing/ProjectSession事务、unverified显式恢复入口及media observation等Contract §15前置，之后才可实现preflight并执行旧resolver原子cutover。该状态不授权consumer读取媒体/backend事实后改写语义，也不表示任何PM/EDL/Media场景已经完成；真实产品人工验收仍未完成。
