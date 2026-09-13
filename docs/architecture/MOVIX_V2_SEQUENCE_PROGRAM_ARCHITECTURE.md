# Movix v2 Sequence / Program 长期架构

## 1. 文档状态、范围与真实来源

- 架构版本：`movix.sequence-program.v0.1`。
- 状态：**Accepted；2026-07-27经战略总对话审核接受，2026-07-28由`DEC-PROJECT-EDIT-001`修订编辑迁移路线，2026-07-29的AUTH-NPE-D1-001增量由`REVIEW-NPE-D1-002`接受；2026-08-20的`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`由§19接受独立节目音频、source-independent decoder、共同preflight与Diagnostics复用边界；§19.3的`FRONTIER-MIXER-DSP-OWNER-001`已由后继`movix.media`共享mixer收口（见[Audio Playback Resolution §14](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)）。**
- Media Admission reset状态：**Accepted，原子cutover已完成并通过最终人工门**。Sequence/Program owner与依赖方向继续Accepted；v0.4-only reader、baseline目的和consumer admission修订见第18节。v0.4-only Media cutover已提交为`21c54e4`；完整Media Product仍未完成。
- 实施状态：本文的Architecture接受本身不提供blanket实施授权；当前代码已经有Project/Sequence/ProgramSettings、v0.4 writer、统一Project history、Compiler、ProjectSession、`movix.program`、`movix.preflight`及Preview/Export consumer接线。Expected Media/observation代码已切到唯一最终observation owner，Accept/legacy路线已删除；v0.4-only reset的本批原子实现和正式`movix`入口人工复验均已完成，完整Media产品闭环仍未完成。
- 相关 ADR：[`ADR-0004`](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)，已于2026-07-27经战略总对话审核接受；Architecture/ADR自身不授权实现，001G来自2026-08-04用户独立明确授权。
- 已接受前置：[`Workspace 与 Composition 长期架构`](MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)、[`ADR-0003`](../adr/0003-workspace-per-tab-session-and-composition-ownership.md) 与 [`Workspace Lifecycle / Command Delegation`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。
- 直接产品来源：[`Workspace / Project`](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`Timeline / Editing`](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`Preview / Monitoring`](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[`Export / Delivery`](../product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)、[`Audio / Mixing`](../product/AUDIO_MIXING_REQUIREMENTS_V0_1.md) 与 [`Color Management`](../product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md)。
- 当前模型、格式与history行为来源：[`Sequence / Program Model`](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[`Project JSON v0.4`](../formats/PROJECT_JSON_V0_4.md)、[`Project-level Unified History`](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)及对应代码和测试。当前代码使用v0.4唯一reader/writer，v0.1-v0.3 runtime reader/migration已删除；Preview/Export仍以[`A/V Preview Coordination v0.1`](../app/AV_PREVIEW_COORDINATION_V0_1.md)、[`ExportPlan v0.1`](../export/EXPORT_PLAN_V0_1.md)及其代码测试描述当前有限语义。

本文拥有以下长期架构决定：产品Sequence与Core Timeline graph的聚合关系、ProgramSettings的持久owner、Project级mutation/history/revision交接、平台无关Program Semantic Evaluation的owner，以及Preview/Export consumer preflight边界。

本文不拥有公开API、DTO、Protocol、enum、错误码、Project JSON字段、schema版本或迁移算法。`Sequence`、`ProgramSettings`、Project mutation/history、`movix.program`及当前`movix.preflight`已经由各自详细Contract/代码实现并公开；准确公共面以代码`__all__`为准。§18只提出破坏性修订，不得提前登记目标API或cutover事实。

真实来源优先级固定为：

```text
产品目标、用户结果和长期能力下限 -> 当前 Product / Requirements
Sequence / Program owner 与依赖边界 -> 本 Architecture + ADR-0004
当前公开行为与格式             -> 当前 Contract + 契约测试
当前实际运行行为               -> 代码 + 测试结果
阶段状态与下一步               -> docs/PROJECT_CONTEXT.md
v0.12 Canvas / composition      -> 只解释历史 foundation
```

因此，本文只建立长期边界。Core Model、Project JSON与Unified History的当前状态由已实现详细Contract和代码测试描述；Preview与Export详细Contract已经由后继文档批同步，但不因Model/history切换自动演进为完整Program Semantic Evaluation。

## 2. 目标、非目标与关键不变量

### 2.1 目标

本架构必须回答并固定：

1. 产品 Sequence 如何以排他的1:1所有权、在不复制 Track/Clip 内容的前提下复用当前 Timeline graph。
2. 第一代每工程唯一用户可见 Sequence 的 identity、current-program 决定和持久设置 owner。
3. edit rate、Canvas、节目音频、节目色彩以及未来节目级 effects/text 语义由谁持久拥有。
4. Timeline 编辑、ProgramSettings 修改、AI 接受与手动提交如何进入同一 Project 线性 history、dirty、revision、Save/Reopen 和 stale 模型。
5. Program Semantic Evaluation 如何把同一 Core Project/Sequence 解释成平台无关节目语义与共同能力需求，以及consumer/media/backend preflight如何在不改变节目内容的前提下验证实时或离线执行能力。
6. Source Monitor、Program Monitor、Export request、application settings、per-tab Runtime 与 renderer/backend 的职责如何隔离。
7. 当前 Core/JSON/editing/Compiler/Preview/Export 成果如何复用、降为 primitive、改变 owner 或被正式替代。
8. 首个Sequence/Program产品闭环的完成条件及五个独立可验收子批次，但不授权Contract或实现。

### 2.2 非目标

本文不设计或决定：

- Project JSON vNext 的 schema 名称、版本号、字段、默认值、ID 生成或迁移算法；
- Sequence、ProgramSettings 或 Evaluation 的公开 Python API、DTO、Protocol、enum 或错误码；
- 多 Sequence 产品交互、Sequence bin、nested Sequence、multicam 或当前 Sequence 切换；
- 完整 P1/P2 effects、keyframes、专业混音、调色、titles、graphics、captions 或字体排版实现；
- GPU renderer、音频 DSP、视频解码、字体/排版、代理/cache、硬件 API 或第三方库选择；
- Source/Program Monitoring Contract、ExportPlan vNext Contract 或 Qt composition；
- AI 产品入口、Release/Packaging、Interchange / Extensibility 或 `OPEN-041`；
- 对当前 Contract、代码、测试、`__all__`、Package API Map 或当前公开数量的任何修改。

### 2.3 不得破坏的不变量

- Core Project 是每个工程标签唯一持久工程真相；Workspace、Runtime、Monitor、Export job、renderer、cache 与 Qt 都不是第二份真相。
- `DEC-PJM-TARGET-001`后，第一代目标Project恰有一个Sequence和一个Timeline/Track/Clip graph；唯一Sequence通过exact引用排他拥有该唯一graph。额外未归属graph、共享graph或第二graph均非法，Project级容器或JSON表示不得以“可寻址”为由保留隐藏graph。
- 未来nested Sequence、multicam、compound或复用场景不得默认让多个Sequence共享同一可变graph；若未来确需共享、snapshot、copy-on-write或新的复合对象，必须另行通过产品、Architecture和Contract审核。
- 视频source trim、Program时间位置、轨道归属/顺序、audio、text/title/caption、transition/cut，以及具有时间或对象归属的effects、mask和keyframe都属于同一Timeline graph或graph-owned领域对象；ProgramSettings只容纳真正Sequence-global根设置。
- 第一代一个工程恰好一个用户可见、可编辑、可交付 Sequence；不能因 Core 当前支持多个 Timeline 就提前暴露多 Sequence。
- ProgramSettings 是 Sequence 聚合内的持久节目设置，不是 session-only Canvas、Export preset、Monitor 偏好或 application setting。
- ProgramSettings 与 Timeline editing 通过同一 Project mutation/history 边界提交；AI 不拥有私有 Timeline、私有 ProgramSettings 或独立 history。
- Program Monitor 与 Export 对同一冻结 Project/Sequence/settings 使用同一Program Semantic Evaluation及同一平台无关能力需求；两端不得分别重解释Track、Canvas、audio、color、effects或text。
- Source Monitor 只观察明确 Asset/Stream/source range，不把 Sequence Program 当作 Source 真相。
- evaluator 只读、无 owner side effect；不拥有 Project、不修改 history、不持有 Qt/PyAV/GPU 对象。
- renderer/backend 执行已决定的节目语义，不重新选择可见 Clip、音频贡献、Canvas、color、effects 或 text。
- cache 只保存可重建派生结果；删除、失效或命中 cache 都不能改变 Project/Sequence/history/dirty。
- 语义未知或不能可靠求值必须由semantic evaluation明确拒绝；媒体缺失、stale或consumer/backend能力不足必须由相应preflight明确阻塞或要求授权确认。实时与离线能力可以不同，但差异只能改变preflight结果，不能改变节目语义或能力需求。
- 工程时间继续使用 `Time`、`FrameRate` 与 `TimeRange`；不得用 float 秒、像素位置、decoder PTS 或播放器时钟替代工程时间。

## 3. 当前技术事实、产品解释与有意差距

### 3.1 当前 Core / Project JSON 事实

当前代码和 Contract 明确证明：

- 公共`Project`恰有一个稳定`Sequence`和一个Timeline graph；`Sequence.timeline_id`必须命中该exact graph，零、多或额外未归属graph非法。
- `Sequence`持有稳定identity、名称与完整`ProgramSettings`；ProgramSettings是edit rate和持久`ProgramCanvas`的唯一owner。
- `Timeline`持有稳定ID、name、`Track`集合、`AVClipLink`集合及graph内容，但没有`edit_rate`字段、constructor参数、property、缓存或派生投影。
- Project JSON v0.4保存单数`sequence`和单数`timeline`，是当前唯一reader/writer；v0.1-v0.3的`main_timeline_id`、plural `timelines`、Timeline rate及migration只是Historical/Superseded开发路径，当前runtime不读取。
- Simple Plan Compiler接收显式ProgramSettings并直接生成当前目标Project/Sequence/graph，不再生成v0.2 main Timeline产品形状。

Historical v0.1/v0.2可以描述plural Timeline和技术main指针，但这些已删除输入形状**不能**直接推出：

- 用户已经拥有多个 Product Sequence；
- `main_timeline_id` 就是长期 current Sequence identity；
- 非 main Timeline 已经具有可编辑、可监看、可交付的产品生命周期；
- legacy Timeline的`edit_rate`足以表达完整 ProgramSettings；
- Workspace 或 session 应拥有 current Sequence 真相。

### 3.2 当前 editing / dirty / revision 事实

- 每标签`ProjectSession`拥有唯一原子published Project、Project history/cursor、完整Core semantic snapshot、saved baseline、dirty、Project revision和commit边界。
- 公共`ProjectEditSession`只是同一owner的能力façade；Timeline graph与ProgramSettings mutation可以在同一request、同一candidate、同一entry和一次commit中提交。
- execute/undo/redo成功且有语义变化时Project revision恰好推进一次；no-op、失败、取消、stale或conflict不改变Project/history。
- Save不进入history、不改变Project revision；成功只更新同一published state中的baseline/path/session projection。dirty由完整Project semantic snapshot与baseline比较，不由cursor决定。
- 旧`TimelineEditSession`、`EditHistory`、`DocumentSession`和app旧`ProjectSnapshot`已从产品代码及公共面删除，没有第二history或baseline owner。

因此，旧snapshot/dirty/revision、线性cursor、redo branch、失败原子性与stale的可用领域语义和测试向量已经迁入原生Project级入口；旧类和timeline-scoped owner没有被包装或适配为兼容路线。

### 3.3 当前 Preview / Export / Canvas 事实

- `resolve_video_at()` 按 Track 顺序返回 bottom-to-top 视频层，并把最后一层作为当前 `visible`；它不执行透明度、blend、effects、titles 或 color。
- `resolve_preview_audio_at()` 只投影Program已选的audio contributions；audio-only、独立Audio Clip与linked/unlink关系均由Program结果统一表达。
- `AVPreviewCoordinator` 构造时绑定显式 Project/Timeline，负责 transport、buffer、sync、generation、epoch 与 stale；节目解释仍直接依赖当前有限 resolver。
- `build_export_plan()` 构造不可变 `ExportPlan`，消费Program的可选video与有序audio contributions，并固定当前两个输出 preset、Canvas、48 kHz stereo 和有限 color contract。
- Preview与Export的当前契约测试直接比较同一segment边界的有限选择结果；这是一组有价值的共享语义测试向量，但不是完整专业Program Semantic Evaluation，也没有独立consumer preflight。
- `ProgramCanvas`当前由唯一Sequence的ProgramSettings持久拥有，进入v0.4 JSON、完整snapshot、统一history和dirty；Historical session-only `_CanvasSessionState`不再是Program设置owner。

共享`movix.program` Program Semantic Evaluation已经建立并公开，当前实现支持可选video + ordered audio contributions节目解释及共同capability requirements；Preview与Export已只消费exact Program结果并经共享`movix.preflight`分别执行realtime与offline/delivery admission，旧consumer resolver、双跑和fallback已删除。多贡献的`AUDIO_CONTRIBUTION_MIX`当前由两端final preflight fail-closed，Canvas仍是持久ProgramSettings真相。

## 4. Sequence / Timeline 聚合方案比较

### 4.1 方案总表

本节保留2026-07决策现场的Historical方案比较；表内“当前Core / JSON”和`Project.timelines`只指当时v0.2/v0.3输入，不是今日v0.4模型或runtime事实。当前authority以§2、§5.3、§12和§17.3为准。

| 比较项 | 方案 A：Timeline 直接演进为产品 Sequence | 方案 B：Sequence aggregate排他拥有唯一Timeline graph + ProgramSettings | 方案 C：ProgramSettings 放在 Project 全局，继续以 `main_timeline_id` 代表节目 |
| --- | --- | --- | --- |
| 用户最终看到什么 | 一个改名或扩展后的 Sequence/Timeline 对象 | 一个产品 Sequence；内部复用现有 Timeline graph，设置与内容同属一个聚合 | 用户仍看到“主 Timeline”，Program 设置看似工程全局 |
| 两套节目真相 | 可避免两套 Track/Clip；但 Timeline 同时承担 graph、节目设置、产品聚合与未来多 Sequence 生命周期 | 无；Track/Clip 只存在于被引用的唯一 Timeline graph，Sequence 不复制内容 | Track/Clip 仍一套，但节目 identity 被 Project 全局设置与 main pointer 拼接，owner 分裂 |
| 当前 Core / JSON 复用 | graph 复用最高；需要把大量 Program 责任塞进 Timeline，并重新解释现有名称/API | graph、精确时间、binding、A/V link 与大部分编辑测试直接复用；新增薄聚合与设置边界 | 代码改动看似最少；直接沿用 `Project.timelines` 与 `main_timeline_id` |
| editing / Compiler 复用 | editing 可继续按 Timeline；Compiler 继续建一个对象 | editing primitive 继续作用同一 Timeline graph，但入口升级为 exact Sequence；Compiler 创建一个合法聚合 | editing 继续按 Timeline，Compiler 只设 main pointer；无法自然提交 Sequence-owned settings |
| history / dirty / revision owner | 容易继续把 history 锁在 Timeline；Project 级 Media/settings mutation 仍需另补 | per-tab Project Session 拥有 revision/baseline，`movix.editing` 提供一个 Project 级线性事务语义；Sequence mutation 与 Timeline mutation同流 | settings mutation看似 Project 级，Timeline edit仍是 timeline-scoped，统一历史容易长期分叉 |
| Program Monitor / Export 一致性 | 可在 Timeline 上建 evaluator，但 Timeline owner 会不断吸收跨域 Program 责任 | `movix.program` 对 exact Sequence 聚合求值，Preview/Export 共同消费同一语义 | 两端必须同时读取 Project global settings + main Timeline；current pointer与冻结语义容易分叉 |
| 第一代唯一 Sequence | 可以；但对象名与当前多 Timeline 技术能力容易混同 | 可以；Project 结构不暴露选择器，唯一 Sequence 自动是 current Program | 表面最简单；实际把技术 main pointer误当产品选择器 |
| 未来多 Sequence | 每个 Timeline 都可能被误认成 Sequence，难区分技术 graph、legacy graph 与产品聚合 | 自然增加多个 Sequence aggregate；每个仍只引用一份 graph和自己的 settings | Project global settings必须拆回各Sequence，main pointer语义也要重做 |
| 迁移与返工风险 | 中到高：需扩张Timeline职责，现有API命名与未来领域都可能反复调整 | 中：需要新聚合、统一history和迁移；但owner稳定、旧graph可保留 | 初期低、长期最高：ProgramSettings owner和identity迟早迁移，保存/冻结/history全面返工 |
| 第一批实现复杂度 | 中 | 中；比A多一层聚合，但能一次建立正确owner | 低表象；大量正确性被推迟而非消失 |

### 4.2 选择

**选择并接受方案 B：Sequence aggregate通过引用排他拥有唯一Timeline/Track/Clip graph，并拥有ProgramSettings。** 该决定已随本文与ADR-0004于2026-07-27经战略总对话审核接受。

白话含义是：用户编辑的是一个 Sequence；这个 Sequence 的“剪辑内容”就是现有 Timeline graph，不复制 Track/Clip。Sequence 还拥有这档节目的持久设置。Timeline 继续专注精确时间、Track、Clip、link 与结构编辑；Sequence 负责把内容 graph、节目设置和稳定产品 identity 组合为一个可编辑、可监看、可交付的节目。

结构关系固定为：

```text
Core Project
    └── 第一代唯一 Sequence（稳定产品 identity）
            ├── exclusively owns exactly one Timeline / Track / Clip graph
            └── ProgramSettings
```

“引用”只描述当前Core/未来JSON可能通过identity定位graph，不表示共享所有权。长期领域约束固定为：

```text
Sequence 1 ──owns── 1 mutable Timeline graph
mutable Timeline graph 1 ──belongs to── at most 1 Sequence in the Project
```

第一代目标Project内部即使使用受约束集合实现graph存储，该集合cardinality也必须始终严格为1，且唯一元素就是唯一Sequence exact引用并排他拥有的graph。不得为查找、迁移或序列化保留额外未归属graph、隐藏graph或第二容器。未来多Sequence、nested、multicam、compound或模板复用需要更多graph时，必须另行版本化Product、Architecture、Model与schema设计；不得放松第一代不变量或共享当前可变graph。

禁止以下双写：

```text
Sequence.tracks + Timeline.tracks
Sequence.clips  + Timeline.items
ProgramSettings.edit_rate 与可独立修改的 Timeline.edit_rate
Project global Canvas 与 Sequence Canvas
Export preset Canvas 与 Program Canvas
```

legacy v0.1/v0.2 `Timeline.edit_rate`只在历史reader与显式迁移输入中存在。当前模型中edit rate的唯一owner是ProgramSettings：公共Timeline没有rate字段或constructor参数，唯一TimelineEditor只从exact所属Project的ProgramSettings取得alignment/conform输入；没有受约束投影、兼容constructor或双编辑器。

### 4.3 产品负责人确认的标准Timeline结构

Timeline graph是AI与人工共同编辑的标准节目结构。以下内容必须存在于同一graph或由graph拥有、可从graph稳定到达的领域对象中：

| 编辑语义 | graph归属 |
| --- | --- |
| 视频裁剪 | Clip的精确source trim/source mapping；不得只存在于decoder或UI像素状态 |
| Program位置 | Clip/对象在节目时间轴上的精确位置、duration和半开边界 |
| 轨道位置 | Track成员关系、Track顺序、layer/role等经Contract确认的graph语义；QGraphicsItem坐标不是owner |
| audio | Audio Clip、A/V link及未来Track/Clip级mix、automation等对象局部语义 |
| text/title/caption | Text、Title、Graphic、Caption Track/Clip/cue及其时间范围和对象局部样式/内容 |
| transition/cut | cut关系及Transition对象；不能由Preview或Export临时猜测 |
| effects/mask/keyframe | 凡具有时间范围、关键时间或明确Clip/Track/transition/text对象归属者，属于graph-owned领域对象 |

ProgramSettings只容纳真正作用于整个Sequence的根设置，例如edit rate、Canvas/pixel geometry、Program audio/color intent，以及未来经独立Contract确认的全局policy或root selection。即使是Sequence-master effect，只要它是可编辑effect对象、具有顺序、参数、mask或keyframe，也应属于graph-owned节目对象；ProgramSettings最多保存不含这些对象内容的全局启用/选择意图。不能因为某能力会影响最终画面，就把Clip effect、mask、keyframe、transition、title或audio automation塞进ProgramSettings。

该归属保证AI和手动操作修改的是同一结构：拆分Clip、改变source trim、移动到另一Track、添加音频/文本/转场/对象effect，均是同一Project history中的graph mutation；AI不存在私有Timeline或旁路Program模型。

### 4.4 拒绝方案 A

方案 A 不会天然复制 Track/Clip，但会让 Timeline 同时拥有 graph、ProgramSettings、产品 identity、未来多 Sequence 生命周期和 evaluator root。随着 audio、color、effects、titles/captions 增长，Timeline 会从清晰的编辑 graph 变成跨域万能对象。它也无法清楚区分当前技术 Timeline、legacy Timeline graph 与用户产品 Sequence。

### 4.5 拒绝方案 C

方案 C 把最少改动误当作稳定 owner。ProgramSettings 一旦放在 Project 全局，就无法自然支持未来每 Sequence 不同 Canvas/edit rate/mix/color；`main_timeline_id` 也会同时承担 legacy locator、current selector 和 Program identity。Preview/Export freeze 需要拼装多个 owner，Timeline edit与settings mutation更容易形成两条 history。未来拆回 Sequence 的返工会同时触及 Core、JSON、history、Preview 和 Export，因此拒绝。

## 5. 第一代 Sequence identity 与 current Program

### 5.1 稳定 identity owner

- Sequence 的稳定 identity 由 Core Project 持久拥有，随 Save/Reopen 恢复。
- Timeline graph 保留自身技术 identity；Sequence identity 与 Timeline identity 是两个不同概念，不能靠字符串相等或命名约定隐式绑定。
- Sequence到Timeline graph的关联同时表达排他owner；Project合法性必须阻止两个Sequence指向同一可变graph，也必须阻止一个Sequence同时拥有多个graph。
- Workspace/tab/runtime 只携带 exact Sequence identity 作为外键和 stale correlation，不生成、不替换、不拥有该 identity。
- QWidget、TimelineView、Program panel、ExportPanel 或 QGraphicsItem 重建不影响 Sequence identity。

### 5.2 第一代 current Program

第一代 Project 只有一个用户可见 Sequence，因此“当前节目”由以下持久不变量决定：

```text
Project contains exactly one product Sequence
=> that Sequence is the only editable/monitorable/deliverable Program
```

第一代不需要 session-only `current_sequence_id`，也不需要 Sequence selector。per-tab Runtime 可以缓存/携带 exact identity 以拒绝 stale callback，但无权选择另一个 Sequence。只有未来多 Sequence 产品需求和 Contract 获批后，才评审 per-tab current Sequence selection；不得提前实现隐藏选择器。

### 5.3 Historical/Superseded `Project.timelines` 与 `main_timeline_id`

- legacy Core v0.2 `Project.timelines`是历史Timeline graph容器；不能把数组长度解释成Product Sequence数量，也不是当前公共Project形状。
- v0.2历史Contract曾要求reader解析并校验`main_timeline_id`；该reader/migration已经删除，只用于解释历史文档，不是当前runtime或目标迁移选择器。
- `main_timeline_id`绝不作为目标Sequence identity、owned graph选择或迁移证据，也不从它派生任何目标ID/name。
- 新建第一代目标Project由唯一Sequence排他拥有唯一graph，不依赖session current，也不为查找、迁移或序列化保留额外graph容器。
- Historical v0.1/v0.2迁移曾只接受`ProjectMigrationIntent.timeline_id`与唯一Timeline exact identity相等；这条已删除路线不读取main、不选择数组第一项，也不得恢复为当前兼容路径。
- v0.1/v0.2含多个Timeline时始终返回typed migration阻塞，不猜测、不丢弃、不选择main，也不自动公开成多Sequence；源文件保持不变。

## 6. ProgramSettings 长期 owner 与设置分类

### 6.1 ProgramSettings owner

ProgramSettings 属于 `movix.core` 内的 Sequence 聚合，是可保存、可审计、可撤销的持久节目语义。把它留在 Core 的原因是：Timeline、Program Monitor、Export、AI/手动 mutation 和 Save/Reopen 都必须依赖同一平台无关值；它不能由 app session、Qt、Export preset 或 renderer 代管。

ProgramSettings 至少拥有以下概念族，但本架构不定义字段：

| 概念族 | 唯一持久 owner 与边界 |
| --- | --- |
| edit rate | ProgramSettings 是产品 owner；Timeline 的时间/帧校验消费这一设置，不允许另一个可写 rate |
| Canvas / raster / pixel geometry | ProgramSettings 拥有节目画面尺寸、像素几何和构图栅格意图；Monitor zoom和Export codec规格不拥有它 |
| Program audio intent | ProgramSettings 拥有节目输出声道/基础混音根意图；Clip/Track level、mute/solo、pan、automation等对象局部内容仍由对应Clip/Track/Audio领域持久对象拥有 |
| Program color intent | ProgramSettings 拥有统一节目色彩目标；Media raw observation/input interpretation与Clip grading仍由Media/Color对应持久对象拥有 |
| effects / compositing节目级根 | ProgramSettings只为未来真正Sequence-global且不承载可编辑对象内容的policy/root selection保留归属；实际effect stack、参数、顺序、mask、keyframe及有时间/对象归属的语义均由graph拥有 |
| titles / captions节目级根 | ProgramSettings只拥有未来经Contract确认的全局选择或节目根意图；Title/Graphic/Caption Track、Clip、cue、局部样式和时间语义均由graph拥有 |

ProgramSettings 不是未来所有专业数据的万能字典。对象局部内容靠近其稳定 owner；只有真正影响整个 Sequence Program 的设置或根选择进入 ProgramSettings。后继领域 Contract 必须继续防止同义字段在 ProgramSettings、Track、Clip、Export request 和 UI state 中重复出现。

### 6.2 状态分类

| 状态类别 | 示例概念 | 是否持久 / 影响 history、dirty |
| --- | --- | --- |
| Core Project / Sequence | Sequence identity、唯一 graph 关联、ProgramSettings、Track/Clip/links、持久媒体/领域内容 | 持久；成功 mutation进入统一Project history并影响dirty |
| per-tab Project Runtime | selection、playhead、transport、当前工具、未提交drag/audition、runtime generation、任务/错误观察 | 不持久；不直接进入history/dirty |
| Source Monitor | 当前Asset/Stream、source position/range、source transport、受限unverified观察 | 不属于Sequence；range若只用于浏览不持久，显式Add后由Timeline mutation消费 |
| Program Monitor monitor-only偏好 | zoom/Fit、safe areas、overlay、channel inspection、bypass、scope布局、held/degraded观察 | 不进入Project/JSON/Export；不dirty |
| Export request / job | 目标路径、覆盖意图、交付preset/codec/container、输出范围、字幕交付选择、job identity/progress/report | request/job冻结但不成为ProgramSettings；不得覆盖节目Canvas/mix/color/effects/text真相 |
| application settings | theme、窗口布局、最近路径、默认目录、设备/缓存偏好、快捷键等 | 属于应用设置；不进入Project history/dirty |

Export 可以拥有“如何交付”的选择，不能拥有“节目本身是什么”。若交付规格需要缩放、编码或封装适配，它必须明确从已冻结 Program Canvas/semantics 派生，不能反向修改 Sequence。

## 7. 统一 Project mutation、history、dirty 与 stale

### 7.1 长期 owner

- Core Project/Sequence 持有规范持久状态和领域合法性。
- `movix.editing` 拥有平台无关 Project mutation transaction、command replay 与单一线性 history 语义，只依赖 core 和标准库。
- 每标签 Project Session 拥有该 history 实例的生命周期、完整 Project saved baseline、Project revision、dirty、Save/Reopen 和 session stale boundary。
- 第一代不建立独立 Sequence revision 或 ProgramSettings revision。所有持久 mutation 推进同一个 Project revision；需要更细 freshness 时由后继 Contract引用目标对象 identity与规范前后状态，而不是另建可分叉真相。

### 7.2 提交规则

Timeline edit、ProgramSettings 修改、Media mutation、未来 Color/Effects/Titles/Audio mutation和AI Accept都必须通过同一事务入口：

```text
manual intent 或 accepted AI candidate
        ↓
exact tab/session + Project + Sequence + expected Project revision
        ↓
一个 Project mutation transaction
        ↓
Core 构造并校验完整候选 Project/Sequence
        ↓
完整成功：提交一次、追加一个线性 history entry、推进 Project revision
失败/取消/stale/no-op：Project/history/cursor/dirty/revision 全不变
```

具体事务 DTO、错误和API留给后继 Contract。架构只固定：

- 一次用户可理解的 ProgramSettings 提交形成一个 Project history事务；多字段同一提交不拆成隐藏步骤。
- Timeline edit与ProgramSettings提交按实际成功顺序进入同一history；Undo始终撤销最近一次Project事务，不按Panel或焦点分线。
- Undo/Redo恢复ProgramSettings后，Program Monitor与新Export都从当前Project重新evaluation；旧evaluation/cache失去fresh资格。
- Save不是history事务，只推进完整Project clean baseline；history不写入Project JSON，重开建立空history和clean baseline。
- ProgramSettings保存重开后恢复；monitor-only偏好、runtime、job、history和cache不伪装为持久内容。
- dirty由完整规范Project与saved baseline决定，不能只比较history cursor；history cursor仍用于Undo/Redo顺序。
- AI只产生隔离候选；每次成功Accept通过同一mutation boundary进入普通Sequence/Program内容与同一history。AI provider、Compiler或候选区不得持有私有Timeline/history。

### 7.3 stale 与冻结

- mutation、evaluation、Preview结果和Export请求都必须绑定准确tab/session、Project、Sequence identity、Project revision、相关媒体revision及请求语义。
- 任一 identity/revision/目标不匹配时拒绝应用或显示为current，不得按相同ID、相似画面或当前标签重新定向。
- Program Monitor每次只投影当前Project revision的fresh evaluation；结果stale不改变Project。
- Export start冻结发起标签的Project snapshot、exact Sequence identity、ProgramSettings、节目范围、媒体revision要求和已支持语义；之后edit/undo/redo/save或切换标签不改变已启动任务。
- retry旧任务继续使用旧冻结语义；按当前Project导出必须新建请求。该边界沿用现有ExportCoordinator测试向量。

## 8. Program Semantic Evaluation 与 Consumer Preflight

### 8.1 纯节目语义数据流

```text
Core Project snapshot
    + exact Sequence identity
    + exclusively Sequence-owned Timeline graph
    + ProgramSettings
    + exact evaluation time or range
                    ↓
      movix.program Program Semantic Evaluation
                    ↓
immutable platform-independent program semantics
    ├── ordered video layers / compositing intent
    ├── audio program contributions / mix intent
    ├── Canvas / pixel geometry intent
    ├── color / effects / text semantics
    ├── exact source/time/resource dependencies
    └── platform-independent capability requirements
```

Semantic Evaluation只回答“这个Sequence在该时间或范围内是什么节目、忠实执行它需要什么”。它不接收当前decoder是否打开、GPU是否支持某效果、设备是否在线或文件是否存在等consumer/backend观察，也不因当前机器能力不同而改写节目内容。

### 8.2 semantic evaluator 负责什么

Program semantic evaluator负责平台无关、确定性的节目解释：

- 定位exact Sequence及其排他拥有的唯一graph/settings，并拒绝identity或1:1 owner不一致；
- 解释精确节目时间/range、Track层级、Clip可见/可听范围、source mapping、gap、cut/transition和节目边界；
- 形成统一视频层级与合成顺序、音频贡献与mix intent、Canvas/pixel geometry、color、effects、mask、keyframe、titles/captions语义；
- 声明所需Asset/Stream/binding、媒体revision约束及平台无关执行能力需求；
- 对graph内未知、非法或当前Program语义Contract无法解释的内容产生明确semantic unsupported/invalid结果，而不是删除未知对象后继续；
- 产生Program Monitor与Export共同消费的不可变节目语义和相同能力需求。

本批不定义上述结果的具体DTO、字段、错误码或render instruction格式。

### 8.3 semantic evaluator 不负责什么

semantic evaluator：

- 不拥有、缓存或修改Project；
- 不提交mutation、不推进history/dirty/revision；
- 不管理playhead、transport、worker、job、窗口、device或文件发布；
- 不探测文件是否存在、媒体是否fresh、decoder/backend是否可用，也不执行consumer capability preflight；
- 不打开媒体、不decode/encode、不执行音频DSP、字体塑形、GPU渲染或container I/O；
- 不持有或导入`movix.media`具体backend、PyAV、PySide6、QObject、GPU texture、decoder、frame、packet、PCM、font handle或file handle；
- 不把cache命中、设备能力、consumer性能预算或renderer近似结果写回ProgramSettings或语义结果。

### 8.4 Consumer / Media / Backend Preflight

Program Monitor与Export各自在consumer边界执行preflight：

```text
the same immutable program semantics + capability requirements
                         +
adapted media readiness / revision observations
                         +
adapted common renderer/backend capability evidence
                         ↓
   movix.preflight shared evidence vocabulary
     + common pure subdecision + comparator
                         ↓
Program Monitor final preflight    Export final preflight
    + realtime policy                 + offline/delivery policy
                         ↓
explicit executable / blocked / confirmation-required result
                         ↓
consumer scheduler + renderer/backend adapter
```

- 已实现并公开的纯`movix.preflight`拥有两端共享的Program source/capability evidence词汇、规范化、共同纯子判定和唯一common correlation comparator；它不拥有任何consumer最终ready、policy、result或lifecycle。
- Program Monitor preflight由`movix.app`的Program Monitor coordination拥有最终realtime policy、result与lifecycle，验证实时deadline、前台设备和realtime renderer能否忠实执行同一节目语义。
- Export preflight由`movix.export` coordination拥有最终offline/delivery policy、result与lifecycle，针对冻结request验证离线renderer、codec/container、目标和媒体条件。
- `movix.media`与backend只提供物理观察和能力事实；consumer adapter把具体PyAV/device/GPU状态转换成已接受Preflight Contract定义的平台无关证据。
- expected media baseline的持久真相属于`movix.core.Project`；当前物理media observation与纯比较属于`movix.media`；`movix.editing`只准备closed baseline change，唯一ProjectSession原子提交Project/history/revision/published state。baseline字段/schema、semantic snapshot、mutation与consumer接线已经按v0.4-only路线实现；preflight观察或结果仍不得反向写入。
- immutable path/source context projection及`source_context_id/revision`只由每标签唯一ProjectSession从其published state发行和推进；Workspace只拥有canonical path registry/reservation并协调Save As，Preview与Export只能冻结、比较，不得发行第二份source context。
- baseline持久化与unverified消费政策已经完成Preview/Export cutover；一次当前observation仍不得自我接受成Project baseline，完整Import/Replace/Relink产品入口继续由Media阶段拥有。
- 实时与离线能力可以不同。例如离线backend可以满足某能力而实时backend不能；此时Export可以通过、Program Monitor必须明确blocked或按已授权monitor-only政策提示，不能生成另一份简化节目冒充同一Program。
- 相反，实时可执行而所选Export provider不支持时，Program Monitor可以通过而Export明确阻塞；Export不得删除effect、caption、audio贡献或改变Canvas后继续。
- capability差异、missing media、stale revision和I/O条件只改变各consumer的preflight结果，不改变semantic evaluation、节目内容或共同能力需求。
- 两类preflight可以有不同性能策略、provider和错误呈现，但对同一能力需求的含义、证据来源和“不得静默忽略”规则必须由共同Contract约束。

### 8.5 renderer/backend 负责什么

renderer/backend只在相应preflight允许后，根据semantic evaluation执行像素、sample和I/O工作：

- 严格选择已声明物理Stream，执行decode、resample、DSP、color transform、compositing、字体塑形/栅格化、GPU/CPU render、encode、mux与设备输出；
- 使用成熟媒体、DSP、字体/排版和GPU库，不在Core或semantic evaluator中重写这些基础设施；
- 报告capability、missing resource、decode/render失败和精确执行证据，供consumer更新preflight/runtime状态；
- 可以选择满足相同语义的实时或离线执行策略、proxy或cache，但不能改变节目内容或静默跳过不支持语义。

renderer不得重新决定visible Clip、Track层级、audio inclusion/mix、Canvas、program color、effect order、caption选择或text可见性。执行期间发现能力或媒体条件不满足时，必须失败并回到consumer preflight/runtime错误边界，不能现场改写节目。

### 8.6 cache 边界

- semantic evaluation cache、preflight observation cache、decoded frame/sample cache、render cache、scope或proxy都只保存可重建派生结果，且不得混淆各自owner。
- cache key必须至少能区分Project/Sequence/revision、time/range、ProgramSettings、媒体revision、consumer capability/实现revision与请求语义；具体key/字段留给后继Contract。
- stale cache不得供Program Monitor或Export冒充fresh；删除cache不改变Project/history/dirty或semantic evaluation含义。
- Export job只能使用与其冻结输入及已通过preflight证据相符的cache；当前Project的新cache不能改变旧job。

## 9. 模块与依赖边界

### 9.1 目标模块图

```text
movix.compiler ───────────────→ movix.core
movix.editing  ───────────────→ movix.core
movix.program  ───────────────→ movix.core
movix.media    ───────────────→ movix.core
movix.preflight（Accepted、已实现）
    ──→ movix.core + movix.program + movix.media公共纯值
movix.app ──→ core + program + media + preflight公共纯API
    └── Program Monitor final realtime policy / result / lifecycle
movix.export ──→ core + program + media + preflight公共纯API
    └── Export final offline/delivery policy / result / lifecycle
renderer / platform leaf adapters
    └──→ app / export + Qt / PyAV / device / GPU / font / file I/O
```

精确依赖固定为：

```text
movix.preflight -> movix.core + movix.program + movix.media公共纯值 + Python标准库
movix.app / movix.export -> movix.preflight公共纯API
movix.core / movix.program / movix.media -X-> movix.preflight
movix.preflight -X-> movix.app / movix.export / Qt / PyAV / 具体backend
```

### 9.2 owner 与依赖决定

- `movix.core`：拥有Project、Sequence、ProgramSettings、Timeline graph及领域合法性；不依赖program、editing、compiler、app、ui、export、PyAV、Qt或GPU。
- `movix.compiler`：只依赖core和标准库；生成合法的第一代唯一Sequence及graph/settings，不持有节目真相，不自行发明unsupported专业语义。
- `movix.editing`：只依赖core和标准库；拥有统一Project transaction/history语义，不依赖Program evaluator、Qt或backend。
- 当前明确领域包`movix.program`只依赖core和标准库；拥有跨Preview/Export的只读Program Semantic Evaluation及平台无关能力需求，不拥有consumer preflight。
- 已实现的明确领域包`movix.preflight`只依赖core、program、media公共纯值与标准库；拥有共享evidence词汇、共同纯子判定和common comparator，不依赖app、export、Qt、PyAV或具体backend。
- `movix.app`的Program Monitor coordination依赖core、program、media纯端口与`movix.preflight`公共纯API；拥有realtime transport/scheduling、最终realtime preflight policy/result/lifecycle与前台投影，不拥有节目解释。
- `movix.export`依赖core、program、media公开纯能力与`movix.preflight`公共纯API；拥有freeze、最终offline/delivery preflight policy/result/lifecycle、scheduling、job、发布与report，不重解释graph/settings。
- `movix.media`继续拥有physical observation、binding选择、decode/resample等纯值或后端；它不拥有Program，也不反向依赖program或preflight。具体媒体/backend事实由consumer adapter转换后进入preflight，不进入semantic evaluator。
- `movix.core`和`movix.program`也不得反向依赖preflight；共享层不能靠Protocol、回调或开放payload把app/export/backend注入进来。
- renderer/backend是叶子消费者，可以依赖program语义与media/platform库；program不反向依赖任何renderer。
- UI/ViewModel只消费Core/Program/runtime的不可变投影并发送intent；Qt不得持有Sequence、ProgramSettings、history、evaluation或renderer truth。

### 9.3 为什么新增 `movix.program`

Program Semantic Evaluation同时跨越video、audio、Canvas、color、effects和text，并被Preview与Export共同消费。继续放在`movix.app`会让Export依赖app或复制语义；继续放在`movix.export`会让Program Monitor依赖Delivery；全部塞进core会扩大Core责任并诱使媒体/render依赖污染core。

明确的`movix.program`解决“谁拥有共享只读节目解释”这一长期owner问题。它不是`utils.py`、`helpers.py`或杂项容器，也不预建renderer/plugin万能接口。若未来仅有少量函数，模块仍以领域责任而不是代码量成立。

本批不建议同时新建公共`movix.render`。renderer API、共享GPU/CPU执行图和第三方库尚未形成Contract；当前应把backend保持为program语义的叶子消费者，等出现稳定跨Preview/Export执行owner后再独立评审。

## 10. Program Monitor、Export 与 Source Monitor

### 10.1 Program Monitor

Program Monitor：

- 观察当前标签唯一Sequence在当前Program position/range的evaluation；
- 拥有play/pause/seek/frame step、realtime scheduling、foreground audio device、fresh/held/degraded/error投影；
- 可以请求逐时刻或有界窗口evaluation并使用派生cache；
- 对共享节目语义和能力需求执行realtime preflight；媒体/backend能力不足时明确阻塞或呈现已授权的monitor-only状态，不改写节目；
- 只把monitor-only zoom/overlay/bypass/scope偏好应用于显示，不改变evaluation的节目真相；
- 不直接遍历Track选择visible Clip，不自行重建mix/color/effects/text。

### 10.2 Export

Export：

- start时冻结origin tab、Project snapshot/revision、exact Sequence、ProgramSettings、节目range、媒体revision要求与delivery request；
- 使用与Program Monitor相同的Program Semantic Evaluation Contract解释节目；
- 对同一节目语义和能力需求执行独立offline preflight，并拥有离线分段/帧sample调度、encode/mux、目标/覆盖、原子publication、job/report；
- 后续编辑不改变active job；旧语义retry与当前Project新任务保持可区分；
- 不把Export preset、codec、target或renderer默认值反写Sequence。

共享semantic evaluation不要求Preview与Export共享同一worker、cache实例、renderer、provider或性能策略。必须相同的是节目语义、时间边界和平台无关能力需求；realtime/offline preflight结果可以因实际能力不同而不同，但都必须显式、可解释且不得修改节目内容。

### 10.3 Source Monitor

Source Monitor不消费Sequence Program Semantic Evaluation，因为它回答的是“这条Asset/Stream在source time是什么”，不是“当前节目在Program time是什么”。它拥有独立source position/range/transport及unverified受限观察，不读取ProgramSettings、Track层级、Program mix、effects stack、主要Caption或Export范围。

Source与Program可以共享：

- 严格binding和媒体revision观察；
- decoder、source-time/PTS/sample mapping primitive；
- display transform、受控input color interpretation；
- audio/video device/backend能力；
- 按准确Asset/Stream/revision/time区分的可重建cache。

它们不共享Sequence truth、Program playhead、Program range、Track选择、mix、Canvas、Program color/effects/text或history。

## 11. 当前成果的复用、降级、改 owner 与替代

| 当前成果 | 长期处理 | 说明 |
| --- | --- | --- |
| `Time` / `FrameRate` / `TimeRange` | 直接复用 | 继续是Sequence/Program精确时间基础，不引入float工程时间 |
| Project/Timeline/Track/Clip/AVClipLink | graph语义已复用并纳入Sequence排他1:1所有权 | Track/Clip仍只有一份；同一可变graph不得归属多个Sequence；当前Project/Timeline公共形状由详细Contract拥有 |
| Clip trim/placement、Track顺序、audio/text/cut及未来对象effect | 统一归入Timeline graph或graph-owned领域对象 | 当前已有精确时间/Track/TextClip/A/V link直接复用；transition、title/caption、mask/keyframe等按未来领域Contract扩展同一graph，不进入ProgramSettings杂项 |
| binding、presentation offset、display transform、exact source mapping | 直接复用 | v0.2迁移必须无损保留；供evaluation依赖和backend执行 |
| `resolve_video_at()` | 降为Core低层time/layer primitive与首个闭环hard-cut测试向量 | 可被初始evaluator内部复用；`visible`不再代表完整Program上限 |
| `resolve_preview_audio_at()` / audio sample mapping | 只消费Program贡献并复用exact grid/phase primitive | 共享mixer由`movix.media`拥有；sample/PTS仍由media/backend执行 |
| `TimelineEditSession` / `EditHistory` | 可复用语义和测试向量已落入原生Project mutation/history；旧类和owner已由原生Project级入口替代 | 没有compatibility adapter、双构造路线、影子Project/history/cursor或兼容history projection；旧实现已删除 |
| `DocumentSession` snapshot/dirty/project_revision/save | 完整baseline、revision、stale与publication向量已迁入per-tab ProjectSession | 旧单active类已删除；Workspace不拥有Program truth |
| Simple Plan Compiler | 已复用单graph生成基础并生成一个合法Sequence | Compiler只产生Core Project，不成为AI/Program真相 |
| `AVPreviewCoordinator` | 复用transport、generation/epoch、buffer/sync、stale/close向量；Program解析改由semantic evaluator，媒体/backend检查改由realtime preflight/adapter | coordinator/class可替换；不再直接定义节目选择或共享支持性上限 |
| `ExportPlan` / ExportCoordinator | 复用immutable freeze、grid、partition、revision、job/cancel/retry/publication向量；计划构造改为消费semantic evaluation并执行offline preflight | ExportPlan v0.1继续是当前Contract，vNext另建Contract；不能因provider差异改写节目 |
| PyAV Preview/Export backend | 保留为decode/resample/render/encode/I/O primitive和capability observation来源 | consumer adapter转换其能力供preflight；不进入Core/program，不决定Program语义；第三方库选择仍服从独立评审 |
| 历史session-only Canvas foundation | 已由持久ProgramSettings正式替代；只复用strict semantic intent、session stale和UI测试思想 | 不再是Project truth或ProgramSettings owner；其历史Contract不追溯改写 |
| 现有Preview/Export一致性测试 | 拆为共同hard-cut semantic向量与consumer preflight/adapter向量 | 保留top-visible、linked audio、gap、半开边界、freeze和失败原子性；新增“相同语义/需求、不同能力可得不同显式preflight结果”证据 |

## 12. Project JSON v0.4当前边界与Historical/Superseded迁移背景

### 12.1 v0.4已承载与未来版本需扩展的概念边界

当前v0.4已经无损表达Project/Sequence/ProgramSettings/唯一graph、expected media baseline及既有内容；未来schema版本只有在相应领域Contract接受后才扩展专业持久节目语义。边界包括：

- Project拥有的稳定Sequence identity及第一代唯一Sequence不变量；
- Sequence与exactly one Timeline/Track/Clip graph的排他所有权关联，以及同一可变graph在Project内最多一个Sequence owner的不变量；
- Sequence-owned ProgramSettings当前edit rate与Canvas，以及未来经Contract接受的概念族；
- 未来已经通过Contract的节目级effects/text/audio/color声明及其owner关系，能区分Sequence-global根设置与graph-owned时间/对象语义；
- 所有现有Asset/Stream/binding/display transform/A/V link/精确Time与Track/Clip内容；
- 对未知或不支持持久内容的保留/阻塞政策。

本文不定义字段、schema字符串、版本号、规范顺序、默认值或ID生成；当前准确值由[Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)拥有。

Project JSON仍不得保存：

- editing history/cursor、dirty、saved baseline或Project revision；
- per-tab Runtime、selection、playhead、Source/Program transport；
- monitor-only preference、Preview frame、scope、decoder/device；
- Program Semantic Evaluation、consumer preflight结果、renderer指令、cache/proxy；
- Export/AI job、progress、candidate或receipt。

### 12.2 Historical/Superseded v0.2迁移输入

以下仅记录已删除迁移路线当时的完整性政策，不是当前runtime authority或支持窗口：

- 单Timeline成功迁移必须保留该Timeline/Track/Clip、实体identity、精确Time、edit rate语义、metadata、binding、presentation offset、display transform与A/V link；多Timeline不迁移并保留全部源内容；
- 不从数组位置、名称、唯一性、URI、Stream ID或相似画面推断Sequence、binding或link；
- v0.2历史reader当时必须按历史Contract解析并校验`main_timeline_id`，但迁移器不得把它用于目标Sequence identity、owned graph选择或迁移证据；
- 单Timeline迁移只接受`ProjectMigrationIntent.timeline_id`与源Timeline exact identity相等；多Timeline无论main值或intent内容如何都typed阻塞并保持源文件不变；
- 迁移后ProgramSettings的初始语义必须由后继Contract显式决定，不能从当前Export preset、窗口、Canvas session或媒体metadata猜测；
- 迁移完成后再保存才写目标格式；加载或检测本身不自动覆盖v0.2源文件。

Historical [Project JSON v0.3 Contract](../formats/PROJECT_JSON_V0_3.md)曾冻结该迁移政策；v0.4-only cutover已经删除v0.1-v0.3 reader/migration。当前Open只接受v0.4，不得恢复迁移器、双reader或兼容fallback。

## 13. 概念归属矩阵

| 概念 | 唯一 owner | 持久化 | history / dirty | revision owner | Program Monitor / Export消费 | Qt能否持有真相 |
| --- | --- | --- | --- | --- | --- | --- |
| Core Project | 每标签Core Project | 是 | 所有规范mutation影响dirty并进入统一history | per-tab Project Session的Project revision | 两者只读冻结/观察 | 否 |
| Sequence | Core Project内Sequence聚合；通过引用排他拥有graph | 是 | identity/关联/设置变化为Project事务 | 同一Project revision，无独立current revision | 两者必须携带exact Sequence identity | 否 |
| Timeline/Track/Clip graph | exactly one Sequence的排他Core所有物；同一可变graph最多一个owner | 是 | trim/placement/Track、audio/text/cut及对象effect等mutation进入统一Project history | 同一Project revision | semantic evaluator读取，消费者不直接各自遍历 | 否 |
| ProgramSettings | Sequence聚合；仅Sequence-global根设置 | 是 | 修改一次一个Project事务并dirty | 同一Project revision | semantic evaluator统一解释；Export冻结 | 否 |
| Project-level history | per-tab Project Session生命周期；语义由`movix.editing`拥有 | 否 | 自身就是唯一线性历史；Save不截断 | history cursor由history owner；Project revision由Project Session | Undo/Redo后两者重新evaluation | 否 |
| per-tab Project Runtime | 每标签稳定Project Runtime | 否 | 否 | runtime generation自身；不替代Project revision | 保存Monitor/任务协调外键与freshness | 否，Qt只投影 |
| Source Monitor | per-tab Source Monitor runtime | 否 | 浏览/range本身否 | source request/generation + media revision | 不消费Program；Export不读取其状态 | 否 |
| Program Monitor | per-tab Program Monitor runtime及coordination | 否 | monitor-only状态否 | monitor generation；引用Project revision | realtime消费同一semantics/requirements并拥有realtime preflight | 否 |
| Export request/job | origin tab的Export coordination；并发由Workspace全局仲裁 | job/report按Delivery政策，非Project JSON | 否，不反写Project | job identity/frozen request revision | 离线消费同一semantics/requirements并拥有offline preflight | 否 |
| Program semantic evaluator | `movix.program`领域服务 | 否 | 否、只读 | 无可写revision；结果绑定输入revision | 生产共享平台无关节目语义与能力需求，不执行preflight | 否 |
| Consumer preflight / adapters | 已实现的`movix.preflight`拥有共享evidence/共同纯子判定/common comparator；app/export各自拥有最终policy/result/lifecycle | 否 | 否 | consumer request/generation或frozen job revision；source context只由ProjectSession发行 | 结合media/backend事实产生各自显式执行结果，不改节目 | 否 |
| renderer/backend | Preview或Export叶子执行owner | 否 | 否 | request/job generation | preflight通过后执行semantics，不重解释 | 否 |
| cache | 对应派生数据/cache manager | 否 | 否 | cache generation/key；不拥有Project revision | 只提供fresh可重建加速 | 否 |
| Qt View | `movix.ui.qt` composition leaf | 只保存应用/UI设置，不保存Program | 否 | 无业务revision | 显示state并发送intent | **不能** |

## 14. 首个 Sequence / Program 产品闭环与当前进度

第一阶段目标不再表述为一个可无限扩张的“第一批实现”，而是一个用户可验证的首个Sequence/Program产品闭环。闭环完成时，用户在真实产品路径创建/打开一个工程、编辑同一标准Timeline、修改持久节目设置、保存重开、Program Monitor查看并从同一节目语义启动Export；任何未支持或consumer能力不足均明确报告。

该闭环拆成以下五个有顺序依赖、但各自拥有Contract/实现范围、自动测试和完成证据的子批次。子批次1–4及v0.4-only Media/consumer cutover已经实现并通过对应审核；子批次5只完成了当前有限产品路径，完整专业Product闭环仍未完成。本文本身不替代各批独立授权和验收。

### 14.1 五个独立可验收子批次

| 子批次 | 受控目标 | 独立验收证据 | 不得偷带 |
| --- | --- | --- | --- |
| 1. Model / History（当前已实现） | 每Project唯一Sequence、排他1:1 graph ownership、Sequence-global ProgramSettings；Canvas/edit rate及Timeline mutation进入同一Project history/dirty/revision | Core合法性、graph owner排他、settings与Timeline edit交错Undo/Redo、失败/no-op/stale原子测试 | 不包含evaluator、backend、多Sequence |
| 2. v0.4-only JSON（当前已实现并通过NPE-CUT/Media cutover审核） | v0.4唯一持久边界与Save/Reopen；v0.1-v0.3 reader/migration已删除 | identity/graph/settings/baseline round trip、全部精确Time/binding/display transform/A/V link保留、单reader/writer扫描 | 不恢复migration、双reader、兼容字段或顺带定义Program DTO |
| 3. Program Semantic Evaluation（001G及独立音频原子cutover已完成） | 建立纯`movix.program`求值，支持可选video、有序audio contributions、gap、精确时间、display transform与首个闭环Canvas，并声明共同能力需求 | 当前Program专项测试证明三类入口、audio-only/独立audio、unlink等值与Preview/Export投影共享相同semantics/requirements；非法或unknown graph语义明确拒绝；无Qt/PyAV/media backend依赖 | media readiness、provider选择、decode/render、consumer preflight |
| 4. Consumer Preflight / Adapters（设计Accepted，实现与v0.4-only接线已完成） | `movix.preflight`提供共同纯子判定；Program Monitor和Export已把media/backend观察适配到最终realtime/offline preflight，并接到共同semantics | 相同节目语义与能力需求下，能力相同结论一致；能力不同时允许不同显式preflight结果但语义不变；freeze/stale/failure证据 | QWidget产品布局、完整renderer、静默降级或consumer私有节目解释 |
| 5. 产品接线 / 验收 | 在真实产品入口把Project Session、Timeline intent、Program Monitor和Export接成最小可见闭环，执行自动回归与针对性人工验收 | 新建/打开、Timeline编辑、Canvas/edit rate修改、Undo/Redo、Save/Reopen、Program显示、Export冻结及错误gate的产品路径证据；Qt smoke检查无traceback | 借机实现完整Workspace、多Sequence、P1/P2专业能力、release或AI产品入口 |

子批次5可以依赖另行接受并实现的Workspace/composition前置，但不得以“产品接线”为名补做完整Workspace架构。若前置尚未就绪，应明确等待，不能以临时窗口冒充真实产品验收。

### 14.2 闭环完成条件

只有五个子批次全部独立验收后，才可以宣称首个Sequence/Program产品闭环完成：

1. 新Project拥有持久Sequence、排他graph owner和ProgramSettings，保存重开不变。
2. 标准Timeline结构与ProgramSettings mutation共享统一history、dirty和Project revision。
3. Program Monitor与Export消费同一semantic evaluation及能力需求。
4. realtime/offline能力差异只产生显式preflight差异，不改变节目内容。
5. 用户能在真实产品路径完成编辑、监看、冻结导出和错误处理；自动测试不能替代最终UI smoke。

### 14.3 明确不包含

- 多Sequence、Sequence selector、nested Sequence或隐藏current Sequence；
- P1/P2 effects/keyframes、专业mix、grading、titles/captions完整模型或执行；
- 完整GPU renderer、节点/render graph、proxy/cache系统；
- AI产品入口、候选UI或provider；
- 完整Workspace Qt composition、旧E/E2b2d2c3f1或旧v0.12.3接线；子批次5只消费另行接受并实现的真实产品composition前置；
- Release/Packaging、Interchange / Extensibility或`OPEN-041`；
- 未经Contract审核的公开API、schema、字段或错误码。

## 15. 架构验收场景

后继Contract与实现至少应能把以下场景转成可执行证据：

1. 新工程具有一个明确、持久的Sequence和ProgramSettings；Sequence排他拥有exactly one graph，无session current Sequence selector。
2. 修改Canvas或其他节目设置造成同一工程dirty，并形成一个Project history事务。
3. Undo/Redo节目设置后，Program Monitor与新Export对当前Project同步变化。
4. Timeline edit与ProgramSettings修改按成功顺序进入同一线性history。
5. 尝试让两个Sequence引用同一可变graph或让一个Sequence拥有两个graph时，Project合法性明确拒绝；未来nested/multicam不会绕过此约束。
6. 视频拆分、source trim、Program位置和Track移动，以及audio/text/cut或对象effect mutation都落在同一graph/history；ProgramSettings中没有这些对象的副本。
7. 保存重开后Sequence identity、排他graph关联、Timeline内容和ProgramSettings恢复，history为空且工程clean。
8. Program Monitor与Export对同一hard-cut fixture得到相同Canvas、视频选择、音频节目、半开时间边界和平台无关能力需求。
9. 对同一semantic evaluation，realtime backend能力不足而offline backend满足时，Program Monitor preflight明确阻塞、Export preflight可以通过；两端的节目语义和能力需求保持相同。
10. Export provider不满足要求而realtime renderer满足时，Export明确阻塞且不删除effect/audio/text或改变Canvas；Program Monitor可继续消费原节目。
11. Export启动后继续编辑、Undo/Redo或Save不改变已冻结任务；按当前工程需要新建任务。
12. Source Monitor的range/transport不修改Sequence ProgramSettings或Program playhead。
13. Program Monitor的zoom、overlay、bypass、scope布局或其他monitor-only偏好不进入Project JSON，也不改semantic evaluation。
14. A/B工程标签具有独立Sequence、history、Project revision、Program runtime与Export归属；切换不改写任一节目。
15. 缺失或不可信颜色/媒体信息时，semantic evaluator仍产生同一节目语义和依赖需求；Source可按产品规则受限查看，而可靠Program/Export分别通过preflight阻塞或要求已授权确认。
16. 未来加入effects、titles、captions或audio mix时，扩展同一graph与semantic evaluation，不新建第二套Preview/Export节目求值；consumer只扩展preflight/adapter能力证据。
17. v0.2迁移不会丢失任何Track/Clip、精确Time、binding、display transform或A/V link；不能无损处理时阻止写回。
18. QWidget、Preview panel、ExportPanel或QGraphicsItem销毁重建不改变Sequence/Program真相；Core、Compiler、editing与Program语义层没有Qt/PyAV/GPU反向依赖，renderer失败不修改Project/history/dirty。

## 16. Contract、ADR 与实施顺序

### 16.1 详细Contract状态

依赖顺序与当前状态如下：

1. **Sequence / Program Model Contract（当前已实现）**：固定并描述当前Sequence/ProgramSettings公开行为、唯一Sequence不变量、排他1:1 graph ownership、标准Timeline graph内容归属、合法性和mutation目标；不混入JSON字段。
2. **Project-level Unified History Contract（当前已实现）**：固定并描述当前跨Timeline/settings事务、cursor/branch/no-op/failure、dirty/revision与stale交接；Media/AI新增change family仍需各自Contract。
3. **Project JSON Migration Contract（当前已实现）**：[Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)固定严格单graph表示、无rate Timeline、唯一rate消费TimelineEditor、v0.4唯一reader/writer与Core唯一snapshot及破坏性cutover；当前schema/writer和产品调用链已经切换。
4. **Program Semantic Evaluation Contract（当前实现与最终战略审核已完成）**：固定纯Project/Sequence输入、节目语义、能力需求、时间/range、revision correlation和平台无关测试向量；明确排除media/backend preflight。
5. **Consumer Preflight / Adapters Contract（Accepted设计，实现与v0.4-only接线已完成）**：[Program Consumer Preflight / Adapters v0.1](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)固定`movix.preflight`共同纯子判定、app/export最终policy、分层baseline/media/editing/ProjectSession owner、允许的结果差异及不得改写节目规则；`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`。v0.4-only Media cutover已通过001D2自动门与001D4正式`movix`入口人工复验；完整Media Product仍未完成。
6. **Monitoring Contract**：在semantic evaluation与preflight边界稳定后固定Source/Program transport、monitor-only状态、realtime调度、错误与多标签runtime。
7. **ExportPlan vNext Contract**：改为冻结Sequence/program semantics、capability requirements与Delivery request，并执行offline preflight，继承当前grid/revision/job/publication证据。

子批次5“产品接线/验收”通常不需要新的长期领域Contract；它应依据上述已接受Contract、Workspace/composition前置及一份范围明确的实施计划完成真实产品接线和人工验收。若接线中发现新的长期owner问题，必须返回Architecture/ADR审核，不能埋入Qt adapter。

这些Contract不得把Markdown API Map当运行时manifest。Program完整实现和精确公共导入测试已经通过后，47项名称才进入当前公共导入面；后继计划名称仍不得提前登记。

### 16.2 ADR 与Architecture分工

- ADR-0004记录不可逆的聚合与owner选择：方案B、排他1:1 graph ownership、ProgramSettings只拥有Sequence-global根、共享semantic evaluator由独立平台无关`movix.program`拥有；已实现的`movix.preflight`拥有共同纯子判定/common comparator，app/export各自拥有最终policy/result/lifecycle，consumer preflight不得改写节目。
- 本Architecture记录当前事实、标准Timeline结构、设置分类、semantic/preflight数据流、模块边界、迁移约束、首个产品闭环拆批和验收场景。
- 未来Contract拥有具体类型、字段、状态、错误、revision、continuation与行为矩阵。
- Project JSON字段/schema/迁移算法只属于格式与迁移Contract。
- renderer/GPU/audio DSP/font/第三方库只有形成长期不可逆选择时才另建ADR；本批不提前选择。

### 16.3 原生Project编辑入口与直接迁移修订

`DEC-PROJECT-EDIT-001`的白话含义是：新`Project` / `Sequence` / per-tab `ProjectSession` / unified history是唯一真相，不再花工程成本把旧`TimelineEditSession`改造成兼容层。当前实现与后继修改都必须遵守：

- 原生Project级编辑入口直接绑定唯一per-tab Project Session published state与commit边界，不另存Project、history、cursor、baseline、dirty或revision；
- Timeline intent只是构造显式graph change的调用语义，不再对应独立Timeline session或history owner；
- 现有类、方法和测试只有能直接消费原生入口且不引入兼容状态时才复用，不能直接复用的实现允许放弃；
- `DocumentSession`、Router、composition及其他真实调用方已经按明确批次迁到原生Project入口；同一标签不得重新引入新旧editing双owner；
- 旧`TimelineEditSession`、`EditHistory`及仅服务其独立command stack的实现已在调用方迁移和引用扫描完成后删除；删除不是另建兼容期的理由；
- Project JSON v0.4已覆盖Sequence/ProgramSettings/expected baseline，ProjectSession baseline直接使用Core完整snapshot；不得恢复v0.1-v0.3 snapshot、reader、migration或第二算法。

#### 16.3.1 AUTH-NPE-D1-001 owner与依赖裁决

2026-07-29的AUTH-NPE-D1-001设计选择`ProjectSession`唯一owner加`ProjectEditSession`能力façade：

```text
Workspace / per-tab lifecycle owner
        -> movix.app.project_session.ProjectSession
               ├── one atomic published Project/session state
               ├── Project/history/revision/baseline/dirty/path
               └── editing -> movix.editing.ProjectEditSession Protocol
                                  -> owner-internal commit port
```

façade只能由`ProjectSession.editing`取得，不能直接构造，也不能保存独立Project/history/revision或terminal observation。公开operation是move/trim/delete/split/完整ProgramSettings replace等typed intent；exact before/after、linked closure、raw transaction/change和完整history entry保持editing owner-internal。公开history只观察cursor、can undo/redo及相邻entry metadata。关闭/替换后的旧ProjectSession owner保留不可推进的terminal editing observation，使旧façade的typed stale result仍携带非空旧session observation；façade只经owner port读取，不形成第二state container。准确签名、状态矩阵、迁移删除清单与后继未决项由[Project-level Unified History §5.3、§13.2–§13.9](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)拥有，本文不重复字段。

以下依赖和公开停止线记录准备批的历史顺序：

```text
private M/H foundation（已接受）
    -> private native editing façade foundation
    -> target Project / JSON / complete snapshot Contract
    -> private target Project + JSON Migration foundation
    -> ProjectSession / Workspace lifecycle Contract
    -> private ProjectSession lifecycle owner test seam
    -> test-only internal caller composition（不注册产品路径）
    -> one atomic public/caller cutover and legacy removal
```

在PJM-I1、PS-I1与NPE-P1期间，目标Project/JSON/ProjectSession只能作为private测试foundation，旧v0.2路线当时仍是产品事实；这段限制不追溯改写。当前累计NPE-CUT已完成唯一公共及产品可达切换：公共Project/Timeline/TimelineEditor、schema/writer/snapshot、Compiler、ProjectSession、Router、CommandStateCoordinator、TimelineEditCoordinator、runtime bundle/provider、bootstrap、composition、Qt和example均使用同一路线；旧Project plural/main、Timeline rate、v0.2产品writer与旧editing owner已删除。当前不存在schema分流、exception fallback、双Project owner、双writer、双TimelineEditor、双constructor、per-tab新旧混用或deprecation双栈期；API Map、其余详细文档、全量回归、最终代码态人工证据和最终战略审核均已完成，对应NPE-CUT门已经关闭。

Save不是editing transaction。它在ProjectSession/Workspace已接受publication transaction内更新完整baseline、path/source和必要registry observation；history与Project revision不变，但published state identity及真实变化要求的session/tab/workspace revision刷新。Save前prepared edit因此stale，不能在Save后提交旧base。

该修订不改变ProgramSettings owner、unified history语义、Program Semantic Evaluation或consumer preflight决定。Sequence排他1:1关系由`DEC-PJM-TARGET-001`进一步收紧为第一代目标Project恰有一个graph；M1–M3/H1–H3的历史接受仍成立，但冲突private shape和测试不再约束PJM-I1，可直接更新或删除而不提供兼容行为。

## 17. 当前有意差距、风险与NPE-CUT关闭状态

### 17.1 当前代码状态、NPE-CUT关闭与目标架构的有意差距

- Core、Project JSON与Compiler已经实现唯一Sequence、排他graph和持久ProgramSettings；Timeline没有rate，v0.4是当前唯一schema/reader/writer。
- per-tab ProjectSession和原生Project editing已经实现统一graph/settings history、完整snapshot/baseline/dirty、revision与Save交接；旧DocumentSession/TimelineEditSession/EditHistory已退出。
- `movix.program`已经实现并公开共享Program Semantic Evaluation v0.1；它只依赖Core与标准库，三个入口共享全graph admission、选择、聚合、dependency和capability算法。
- Consumer Preflight / Adapters设计已经Accepted；`movix.preflight`、Expected Media baseline/schema、分离的consumer preflight与对`movix.program`的原子cutover已经实现并接线；001D2自动门和001D4正式`movix`入口人工复验均通过，Preview/Export继续注入Workspace唯一observation owner。完整Media Product仍未完成。
- Canvas已经持久进入ProgramSettings并进入Program evaluator intent；Program Monitor已通过当前产品路径消费该结果，但完整Color/Mix/Effects/Text语义仍未完成。
- AVPreviewCoordinator、ExportPlan与PyAV backend继续按现有Contract运行；本文未修改它们。
- API Map、`PROJECT_CONTEXT`、其余详细Contract、全量测试、最终代码态人工证据与最终战略审核均已随累计NPE-CUT完成；`REVIEW-NPE-CUT-FINAL-001 = Accepted`，v0.4-only Media cutover已通过001D2自动门和001D4正式`movix`入口人工复验，已提交为`21c54e4`。README按项目策略延期至产品阶段完成或用户另行明确授权后集中同步，不属于本次NPE-CUT门禁。

这些差距是后继设计和实现工作，不是当前Contract错误，也不能通过静默改文档状态掩盖。

### 17.2 未决风险

- Historical v0.2 Project可以含多个Timeline，而当前v0.4只允许一个Product Sequence；旧迁移路线已经删除。未来若重新建立导入旧格式的产品能力，必须版本化设计并保护源文件，不能恢复当前reader中的猜测或fallback。
- 排他1:1 graph ownership必须同时约束Core合法性、history mutation和JSON加载；只在某一层检查会留下alias或双写入口。未来nested/multicam需求可能触发新owner模型评审，但不能提前弱化当前约束。
- ProgramSettings与graph-owned对象的分界会随effects/audio/text领域增长；若把有时间或对象归属的数据提升成global设置，会形成新的双重真相。
- edit rate已经迁到ProgramSettings唯一owner；后继代码必须持续扫描并测试，防止Timeline字段、缓存或迁移后双写回流。
- 统一Project history当前覆盖Timeline与ProgramSettings；Media、AI及未来专业对象加入时，事务快照粒度、冲突检测和内存成本仍需要各领域Contract与性能证据。
- Program Semantic Evaluation跨video/audio/color/effects/text增长后可能需要增量求值；性能优化不得让Preview/Export语义分叉。
- `movix.preflight`共同纯子判定owner已经实现；新增capability仍必须同步共同词汇、两端evidence和跨consumer向量，防止“同名能力、不同含义”。
- 当前Program/consumer测试已覆盖可选video、有序audio contributions、audio-only、独立audio与unlink等值；共享mixer由图后§14 owner实现，完整产品和正式GUI/物理声音验收仍未完成，不能由代码路径完成倒推Product完成。
- 字体、DSP、GPU和color执行能力仍未选择；缺少可靠backend时相应consumer preflight必须阻塞，可能暂时缩小可监看或可交付fixture，但不能静默降级语义。
- 五个子批次跨Core、JSON、program、consumer和真实产品接线；任何一批未独立验收都不能用后续集成结果倒推其完成，Workspace/composition前置延迟也可能阻塞最终产品闭环。

### 17.3 已接受状态与下一战略门

本文与ADR-0004已于2026-07-27接受；`DEC-PROJECT-EDIT-001`和`DEC-PJM-TARGET-001`随后固定原生Project入口直接迁移、exactly one Sequence + exactly one排他graph及不得提交半迁移状态。M1–M3/H1–H3、NPE-I1、PJM-I1、PS-I1与NPE-P1的private范围、审核号和当时不可公开结论继续作为历史证据，不因后继cutover追溯改写。

以下保留Architecture修订与private准备批在当时现场的授权/停止线证据；其中“不得开始”“未接产品”“仍只建立private”等措辞只描述当时范围，不是今日运行事实：

- 该Architecture修订本身不自动授权代码或产品接线；当时不得仅据此开始新的Core、Compiler、editing、app、export、Qt、测试或API Map修改。
- 当时不得仅据此开始Project JSON Migration实现、Program Semantic Evaluation、Consumer Preflight/Adapters、Monitoring或产品接线；Project JSON设计须经独立授权和审核。
- 不得恢复旧E/E2b2d2c3f1或旧v0.12.3接线。

M1–M3/H1–H3已分别通过战略审核；`AUTH-H4-001`已在产生任何提交前撤回，compatibility adapter不再是候选路线。`AUTH-NPE-D1-001`已于2026-07-29形成§16.3.1及Unified History对应章节的设计，`REVIEW-NPE-D1-001`要求的契约返修已由`REVIEW-NPE-D1-002`接受。`AUTH-NPE-I1-001`已由`REVIEW-NPE-I1-004`接受；接受基线为`ace415e`，NPE私有实现主体由`2f46772`引入。该范围当时仍只含未公开typed intent/observation/result/Protocol、无独立状态façade、到H2 transaction的映射和纯Python测试，保持当时公共API与Project JSON不变，未接app、真实调用方、Qt或产品路径，也未恢复compatibility adapter。

`REVIEW-PJM-D1-001`至`REVIEW-PJM-D1-004`均已裁决Changes Required；`AUTH-PJM-D1-001`同步Product与设计状态后已由`REVIEW-PJM-D1-005`接受。`AUTH-PJM-I1-001`已由`REVIEW-PJM-I1-002`接受。该批当时仍只建立private目标Project、无rate Timeline/Editor、v0.3 reader/writer/migration与Core snapshot，不公开、不接产品；ProjectSession/Workspace lifecycle、test-only private caller preparation和atomic cutover在该时间点仍须分别设计、授权与审核。

当前累计NPE-CUT已经实现目标Model、v0.4 JSON、Compiler、ProjectSession/unified history、真实调用方和旧路线删除；公开editing为准确18项，legacy只保留历史说明。其后`IMPL-PROGRAM-SEMANTIC-EVALUATION-001G`已经实现并公开47项`movix.program` API与`PSE-001`–`PSE-036`向量，并由`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`完成最终战略审核。Consumer Preflight / Adapters、Expected Media observation owner与v0.4-only Media cutover也已完成001D2自动门和001D4正式`movix`入口人工复验；这不宣称完整Media Product、Monitoring/ExportPlan vNext或完整专业NLE能力已经完成，也不得恢复旧E/E2b2d2c3f1、旧v0.12.3接线或任何compatibility/fallback路线。

NPE-CUT所需详细Contract、API Map/`PROJECT_CONTEXT`校准、全量测试、最终代码态人工证据和最终战略审核均已完成；`REVIEW-NPE-CUT-FINAL-001 = Accepted`。README继续按项目策略延期。001G最终战略审核也已由`REVIEW-IMPL-PROGRAM-SEMANTIC-EVALUATION-001G = Accepted`关闭；Consumer Preflight / Adapters设计已由`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`关闭，preflight主线暂停已经解除。Expected Media Baseline、Asset/schema、唯一observation owner与v0.4-only Media cutover已实现并通过001D2自动门和001D4正式`movix`入口人工复验；完整Media Panel、Import/Replace/Relink、完整平台/产品验收与完整专业NLE能力仍是后继工作，并继续服从其Accepted Contract §15顺序。

## 18. v0.4-only Media Admission架构修订（Accepted）

本节只修订Project格式入口、Expected Media目的和consumer admission，不改变已接受的Sequence aggregate、Program Semantic Evaluation、ProjectSession、Workspace或preflight依赖方向。该Accepted修订已经显式Supersede本文中把v0.1-v0.3 migration当作未来产品路线、把unverified baseline视为consumer硬前置，或把002T描述为最终完成的段落。

```text
movix.project.v0.4 Project
        + exact ProgramEvaluationSuccess
        + fresh complete MediaObservation
        ↓
movix.preflight shared pure admission
        ├── Preview policy -> READY | typed blocked
        └── Export policy  -> READY | typed blocked
```

- `movix.project.v0.4`是唯一产品Project格式；Core/storage/Workspace只保留一个reader和一个writer，不含legacy/opaque/migration/fallback。
- Core Project持有optional expected baseline；它只用于“后续fresh observation是否变化”的比较，不是首次消费许可证。正式Import首次建立，显式Replace替换，Relink不重置。
- `movix.media.MediaObservationOwner`唯一拥有当前物理观察的异步生命周期、freshness和correlation；observation本身不写Project，也不能自我建立baseline。
- `movix.preflight`保持纯判定owner。完整DTO必须表达`unverified/match/changed/missing/unsupported`五类结果；unverified与match在其他条件通过时可READY，后三类必须typed blocked。
- app Preview和export各自拥有最终policy/lifecycle。观察I/O可以在admission中发生；Preview decoder/render/play与Export plan/backend/temp/publish只能在最终READY后发生。
- `ProjectSession`继续是Project/history/dirty/revision的唯一提交owner；admission、observation与runtime不推进这些状态。

v0.4-only实现门已原子切换schema/reader/writer、Workspace Open、Compiler/Simple Plan以及Preview、Export全部真实consumer，并删除Accept、legacy、opaque、migration、fallback、兼容字段、旧oracle及轻量Media Panel/Recheck路线。完整Media Panel不属于本次实现门，仍是后续独立Media产品阶段的需求。当前代码不得恢复双reader、shadow baseline、feature flag、只被测试消费的production中间层或第二产品路线。

## 19. 独立节目音频架构修订（Accepted）

### 19.1 决定与Product锚点

`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`（2026-08-20）。直接Product锚点是Timeline `TE-REQ-021A`、`TE-REQ-026A`、`TE-REQ-026B`、`TE-REQ-049A`、`TE-SC-003`，Audio `AUD-REQ-001`、`AUD-REQ-025`、`AUD-REQ-035`、`AUD-REQ-046`、`AUD-REQ-095`、`AUD-SC-028`，Preview `PM-REQ-059`–`PM-REQ-072`，Export `EDL-REQ-019`、`EDL-REQ-133`、`EDL-REQ-135`与`EDL-SC-038`。

本修订锁定：

- linked A/V继续是Timeline共同编辑和组合显示关系；`AVClipLink`只由Core/editing拥有，不决定节目声音。
- audio-only与独立Audio Clip是合法节目内容。unlink只删除编辑关系，不改变Clip、Program contribution或可听结果。
- `movix.program`以可选video和有序audio contributions表达唯一节目语义；Preview/Export不得私自遍历graph或link。
- 零贡献是规范静音；一项由exact Audio Stream decoder执行；任一时刻两项及以上声明共同`AUDIO_CONTRIBUTION_MIX`能力，由共享`movix.media` mixer执行。
- mixer实现前，app Preview与export通过现有最终preflight明确`BLOCKED`；实现后两端分别提供自己的`SUPPORTED` evidence。任何未支持环境仍fail-closed，不允许第一项、Track优先、静默丢弃、假混音或无声fallback。

这不需要Project JSON字段或新持久owner：当前v0.4 Core已经持久表达Audio Track/Clip、source range、exact Stream和可选link。Program/plan/runtime DTO仍是派生纯值，不进入Project/history/dirty。

### 19.2 owner与依赖流

```text
Core v0.4 Project / Sequence / Timeline
    ├── Audio Track/Clip/Stream          持久节目输入
    └── AVClipLink                       仅编辑关系
                    ↓
movix.program                           唯一节目贡献与capability owner
                    ↓
movix.preflight                         共同source/capability纯判定
        ┌───────────┴───────────┐
movix.app final realtime     movix.export final offline
preflight/lifecycle          preflight/lifecycle
        ↓ READY                  ↓ READY
exact Audio decoder          exact Audio decoder
        └──── shared movix.media mixer/DSP ────┘
```

- `movix.media.MediaObservationOwner`继续拥有binding、首PTS、presentation offset、sample rate和revision观察；shared preflight拥有声明/观察比较。
- `movix.media` physical decoder只依赖Core/media纯值和optional PyAV，严格消费已批准的exact Audio Stream；不依赖program/preflight/app/export，不打开关联video。
- app/export adapter只把各自realtime/offline executor evidence投影到同一Program requirement；能力差异只改变各自READY/BLOCKED，不改变contributions。
- renderer/backend只执行Program决定；不能以性能、codec或设备约束重新选择Track/Clip。

### 19.3 共享mixer owner（`FRONTIER-MIXER-DSP-OWNER-001` 已收口）

Program拥有“哪些贡献必须共同合成”及其顺序，但不拥有DSP实现。Preview可以是未来mixer的首个真实consumer，却不能私有化contribution选择、mix含义或建立只供Preview使用的Program DTO。

`FRONTIER-MIXER-DSP-OWNER-001`已由后继批次收口，长期选择记录在[Audio Playback Resolution §14](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)：

- 共享DSP owner是`movix.media.audio_mix`（从`movix.media`根公开），只依赖`movix.core`、`movix.media`既有纯值与标准库；Preview与Export都已依赖`movix.media`公共API，因此没有新增模块依赖边，也没有把mixer放进Core、Program evaluator或任一consumer的私有helper。
- 内部sample format/rate/channel layout均由consumer已有的`AudioOutputSpec`决定（Export固定48 kHz stereo Int16，Preview由设备协商）；精确节目时间到输出sample grid的映射继续复用既有`Q_R(t)=ceil(t*R)`与phase重基；block边界不改变节目时间关系。
- 求和、headroom与最终量化政策：每项先解码为归一化`float32`（内部不提前量化/削波），在float64中unity增益求和，最后只做一次目标`AudioOutputSpec`转换：整数格式四舍五入后saturate（无回绕/溢出），`float32` clamp到`[-1,1]`；不加入limiter、loudness normalization或内容相关自动增益。above-full-scale headroom在求和后保留，反相信号可正确抵消。
- 已知不支持或未知（显式`null`）的observed AUDIO `channel_count`在shared preflight以`media_audio_layout_unsupported`/`media_audio_layout_unknown`启动前阻塞；`channel_count`是owner-issued media evidence的一部分（JSON必填键），不属于Program mix intent。
- 实时/离线核心语义与算法只实现一次；设备/codec/调度/取消/lifecycle仍由Preview与Export各自的adapter拥有。
- 能力：Preview与Export各自final preflight evidence对`AUDIO_CONTRIBUTION_MIX`声明`SUPPORTED`；缺依赖、缺证据或backend不支持仍fail-closed。

未完成该设计前不得把mixer放入Preview private helper、Export backend分支或Core；当前不存在第二实现。

### 19.4 Diagnostics与旧cross-video校验

Diagnostics不增加owner、runtime、writer、profile、redactor、category或日志路线：

- READY前的Program/media/capability问题继续使用既有Preview admission或Export preflight/plan failure。
- READY后的独立audio decode/runtime问题优先复用`preview_playback_failure`；Export backend执行问题优先复用`export_backend_failure`。
- cancellation、stale、closed、success和正常late result不升级为failure；terminal late继续只按现有Debug规则处理。
- 所有Entry继续服从Local Diagnostics authority的四profile、strict grammar、safe alias与隐私redaction；业务owner只交出typed failure，不能直接写日志。

旧`media_presentation_offset_mismatch`由linked-only decoder跨video验证产生。source-independent decoder cutover时删除其producer、Preview/Export映射与测试oracle，不迁移owner、不新增替代code；单Audio Stream的binding、timing、sample rate和revision问题继续由既有Media/shared preflight边界拥有。Local Diagnostics authority及源码在本设计批保持不变。

### 19.5 ADR判断、cutover与完成线

ADR-0004已经接受共享`movix.program` owner、audio contributions由同一evaluator解释、renderer不重决策及consumer能力差异只影响preflight。本修订没有改变Sequence aggregate、持久schema或模块依赖方向，因此不新增ADR；source-independent decoder与共享mixer是该既有决定下的Contract细化（mixer owner记录在[Audio Playback Resolution §14](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)，复用`movix.media`既有公共依赖边，未形成新的难逆转跨consumer执行owner或重大第三方依赖）。

本任务已完成步骤1–3的原子接线：

1. 在现有owner内准备最终Program算法/DTO与exact-stream decoder foundation，不提前公开API或切schema。已完成。
2. Preview/Export consumer就绪，能消费完整tuple并为mix requirement提供closed evidence；不建立第二节目路线。已完成。
3. 同批切Program DTO/capability、两端consumer、decoder request与backend，删除linked-only resolver、link字段、audio-only unsupported、cross-video验证和旧测试oracle；同步`__all__`/API Map/Contract测试，不保留兼容字段、双跑或fallback。已完成。
4. 通过正式`movix`入口完成linked共同编辑/组合显示、unlink声音不变、audio-only、独立audio、零/一/多贡献。人工物理声音验收见`test/人工smoke/`相应日期文档，当前`DEFERRED`。

独立音频代码路径与共享`movix.media` mixer已完成；完整Audio Product、Timeline unlink产品入口和正式GUI/物理声音验收仍未完成。Diagnostics/application entry属于本批非目标，保持既有owner与grammar不变。
