# Movix Project-level Unified History v0.1 Contract

> 2026-10-18 当前音频增量：音频增量由 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 拥有：`SetAudioElementMixEdit` 与 `SetTrackAudioLevelEdit` 属于同一 operation family，可在一个 `ProjectEditRequest` 原子提交，复用 locked/stale/no-op/Undo/Redo；不建立独立音频历史。

**目标模型修订（2026-09-19）**：[Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) 已确定复合 Clip 与 Detach 产品语义。旧 OPEN-086 配对 Edit/清理豁免撤销；以下现行 linked editing 说明对应切换前代码。实施须在本 owner 收口 Detach、时间编辑、回放及 selection 契约，与 Core/consumer 原子切换，不新增第二 history。

## 1. 状态、owner 与授权边界

- 契约版本：`movix.project_unified_history.v0.1`。
- 状态：**Accepted；2026-07-27经战略总对话审核接受。**
- 日期：2026-07-27。
- 实施状态：**原始NPE-CUT已完成原生Project editing公共面与真实调用方切换，结果已提交为`21c54e4`；该提交的`movix.editing.__all__`为18项且不含`RenameTrackEdit`；`integration/expected-media-v04`尚未合并或发布。** 后续`007C1`新增第19项`RenameTrackEdit`，`007C2`新增第20项`ReorderTrackEdit`，正式 Media Import 新增第21项`ImportMediaAssetsEdit`，Strict Media Relink 新增第22项`RelinkMediaAssetEdit`，Strict Media Replace 新增第23项`ReplaceMediaAssetEdit`，Strict Stream Reselect 新增第24项`ReselectMediaStreamsEdit`，Timeline Track Add/Remove 新增第25项`AddTrackEdit`与第26项`RemoveTrackEdit`，Track Lock / Sync Lock 新增第27项`SetTrackLockEdit`与第28项`SetTrackSyncLockEdit`，跨兼容轨 Move 新增第29项`MoveClipsEdit`，Source → Timeline Append 新增第30项`AppendClipsEdit`，Source → Timeline Insert 新增第31项`InsertClipsEdit`，Source → Timeline Overwrite 新增第32项`OverwriteClipsEdit`，Sequence Point Marker 新增`AddSequenceMarkerEdit`、`MoveSequenceMarkerEdit`、`RenameSequenceMarkerEdit`、`RecolorSequenceMarkerEdit`、`DeleteSequenceMarkerEdit`，P1 Advanced Trim 新增`RippleTrimClipStartEdit`、`RippleTrimClipEndEdit`与`RollTrimEdit`，其后续 slip/slide 增量新增第36项`SlipClipEdit`与第37项`SlideClipEdit`；此后媒体面板拖放新增`PlaceClipsEdit`、解除音画关联新增`UnlinkAVClipsEdit`、Media Asset removal新增`RemoveMediaAssetEdit`；当前`movix.editing.__all__`共48个名称，以代码`__all__`为oracle，这些后续新增状态不属于`21c54e4`。每标签`movix.app.project_session.ProjectSession`是published Project、history、current semantic snapshot、saved baseline、dirty、Project revision与commit的唯一owner，`ProjectEditSession`只是同一owner的无独立状态façade。Timeline graph、ProgramSettings与Media Asset mutation共享一次transaction、一个entry和同一线性history；Save不进入history，dirty比较完整Core `ProjectSemanticSnapshot`与最近成功baseline。旧`TimelineEditSession`、`EditHistory`、`DocumentSession`及app旧`ProjectSnapshot`实现和产品调用均已删除。H1–H3、NPE-I1、PJM/PS/NPE-P1的有日期段落继续保留为当时private实施证据，不代表当前可见性。
- ProjectSession当前状态：公共ProjectSession lifecycle与Workspace取得路径已经实现，Compiler/storage/Router/coordinator/runtime/Qt/example等真实调用方均使用同一目标ProjectSession/editing owner；没有compatibility adapter、旧owner fallback或按标签混用。相关详细Contract、API Map、PROJECT_CONTEXT和DOCUMENTATION_INDEX已按对应变更批次同步；测试与人工验收证据归档于对应批次记录。
- 领域owner：`movix.editing`拥有平台无关Project mutation transaction、回放与单一线性history语义，只依赖`movix.core`和标准库；当前Media Import通过typed `ImportMediaAssetsEdit`、严格 Relink通过typed `RelinkMediaAssetEdit`、Strict Replace通过typed `ReplaceMediaAssetEdit`、Strict Stream Reselect通过typed `ReselectMediaStreamsEdit`接入同一事务，不建立Media私有history。
- 实例生命周期owner：每标签Project Session拥有history实例、完整saved baseline、dirty、Project revision、Save/Reopen与session stale接受域。
- Model交接：[Sequence / Program Model v0.1](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)拥有Project/Sequence/ProgramSettings/graph领域值、合法性与候选替换；本文不重复定义模型字段或graph ownership。
- 已接受上位决定：[Timeline / Editing §10](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Media §6.5](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、[Sequence / Program Architecture §7](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)、[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)与[Workspace Lifecycle / Command Delegation](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。

本文固定子批次1的Project级事务、execute/undo/redo、composite、branch、no-op、失败、取消、stale、冲突、dirty、revision、Save/Reopen与迁移边界。当前 Media Import、Strict Relink、Strict Replace 与 Strict Stream Reselect 已消费该边界；未来AI closed mutation仍须遵守同一事务规则。

本文§5.3列出的当前48个`movix.editing`名称已经实现并公开；其中原始NPE-CUT提交`21c54e4`只包含不含`RenameTrackEdit`的18项，第19项由其后的`007C1`新增，第20项`ReorderTrackEdit`由`007C2`新增，第21项`ImportMediaAssetsEdit`由正式 Media Import 批次新增，第22项`RelinkMediaAssetEdit`由 Strict Media Relink 批次新增，第23项`ReplaceMediaAssetEdit`由 Strict Media Replace 批次新增，第24项`ReselectMediaStreamsEdit`由 Strict Stream Reselect 批次新增，第25项`AddTrackEdit`与第26项`RemoveTrackEdit`由 Track Add/Remove 批次新增，第27项`SetTrackLockEdit`与第28项`SetTrackSyncLockEdit`由 Track Lock / Sync Lock 批次新增，第29项`MoveClipsEdit`由跨兼容轨 Move 批次新增，第30项`AppendClipsEdit`由 Source → Timeline Append 批次新增，第31项`InsertClipsEdit`由 Source → Timeline Insert 批次新增，第32项`OverwriteClipsEdit`由 Source → Timeline Overwrite 批次新增，5项Sequence marker编辑由Sequence Point Marker批次新增，第33项`RippleTrimClipStartEdit`、第34项`RippleTrimClipEndEdit`与第35项`RollTrimEdit`由P1 Advanced Trim批次新增，第36项`SlipClipEdit`与第37项`SlideClipEdit`由同族后续slip/slide增量新增，`PlaceClipsEdit`由媒体面板直接拖放批次新增，`UnlinkAVClipsEdit`由解除音画关联批次新增，Poly Asset removal批次新增`RemoveMediaAssetEdit`（另有typed result与会话名称随既有批次计入总计；当前总数以代码`__all__`为准）。owner-internal transaction/change/entry与prepared seam仍保持私有。Package API Map和阶段数量已经按当前代码`__all__`完成校准，代码`__all__`仍是当前公开面的oracle。

## 2. 目标、非目标与核心不变量

### 2.1 目标

1. 每标签Project Session恰有一条焦点无关的Project线性history。
2. Timeline、ProgramSettings、Media与未来accepted AI mutation按成功提交顺序进入同一序列。
3. 一次用户可理解的复合操作只形成一个history entry。
4. execute、undo、redo任一成功且真正改变Project时恰好推进一次Project revision。
5. no-op、失败、取消、stale和冲突不改变published editing state、Project、history、cursor、redo branch、dirty或Project revision；外层错误/operation观察及其revision遵守对应owner Contract。
6. dirty始终由完整规范Project与最近成功saved baseline决定，不退化为cursor比较。
7. Save不截断history；Reopen建立空history和新的clean baseline。
8. history entry只含平台无关领域数据，不持有Qt、PyAV、Widget、worker、文件句柄或媒体帧。
9. 未来领域baseline change的Undo/Redo只恢复history记录的exact before/after，不重新执行外部观察或写入。
10. 每个per-tab Project Session只有一个原子替换的published editing state；`movix.editing`不得提前修改其中的Project或history。

### 2.2 非目标

- 设计Media expected baseline字段、Project JSON schema或迁移算法。
- 设计AI candidate/diff/provider/网络/授权或产品入口。
- 实现Workspace、多标签composition、Qt command surface、history panel或UI。
- Program Semantic Evaluation、Consumer Preflight、Monitoring、ExportPlan vNext。
- 持久化history、跨重启恢复cursor、跨标签共享history或多Project原子事务。
- 为未来专业领域预建开放command registry、万能delta或序列化脚本语言。

### 2.3 不变量

- history属于一个exact Project Session；不同标签、session或Project即使实体ID相同也不能共享entries或cursor。
- current Project、history entries/cursor、Project revision、current semantic snapshot、saved baseline与dirty只能从同一个published editing state观察，不能由两个可变owner分别发布。
- AI没有私有Timeline、ProgramSettings或独立history。候选未接受前不进入Project/history；成功Accept与手动mutation使用相同commit语义。
- history不是Project内容，不进入Project JSON、Project snapshot或saved baseline。
- Project revision属于Project Session，在该session内单调递增；Sequence、ProgramSettings不建立独立revision。
- 所有持久mutation必须通过统一边界；任何直接绕过都会使history conflict或被composition/invariant测试捕获，不能被当作支持的第二入口。
- undo/redo是新一次Project commit，不是把revision倒回历史值。
- selection、playhead、scroll、zoom、focus、transport、cache与任务状态不是history内容；失败时它们按调用方产品契约保持，history层至少保证不主动修改。

## 3. Owner、依赖与交接

| 职责 | 唯一owner | 本契约边界 |
| --- | --- | --- |
| Project/Sequence/graph/ProgramSettings值与合法性 | `movix.core` | History只请求构造并验证candidate，不重写模型规则 |
| transaction/entry值、cursor/branch语义、candidate回放算法 | `movix.editing` | 平台无关、无I/O、无Qt/PyAV；只准备下一完整状态，不拥有published实例 |
| 单一published editing state及其原子commit | per-tab Project Session | 关联current Project、history/cursor、Project revision、current snapshot、saved baseline与dirty |
| history实例生命周期、session identity、Project revision | per-tab Project Session | 每标签独立；`movix.editing`不保存第二份可变Project/history |
| Project Session error/operation/status、command error/result observation | 已接受app/Workspace/command Contract规定的相应owner | 可以如实发布失败，但不是Project/history mutation |
| `session_revision`、`tab_revision`、`workspace_revision` | 已接受Workspace Lifecycle Contract规定的相应Project Session/tab/Workspace owner | 本文只声明Project/history、Save与失败观察的交接，不重新取得owner，也不要求真实错误观察保持revision不变 |
| Save/Save As publication | Project Session + storage边界 | 成功才推进baseline；不写history |
| Workspace target解析和command origin | `movix.app.workspace*`目标owner | 解析一次exact tab/session后委托，不拥有history |
| Timeline领域primitive | Core `TimelineEditor` | 只在transaction candidate内使用，不能旁路commit |
| Media/AI候选准备 | 对应领域owner | Media Import、Strict Relink与Strict Replace已交付pure candidate与closed editing operation；未来AI仍需各自Contract闭合 |

Project Session必须在调用`movix.editing`前完成session lifecycle mutation guard，并提供exact published editing state、Project/Sequence/graph identity与expected revision。`movix.editing`负责验证事务参与状态，并在未发布状态中纯构造candidate Project、下一history状态、完整规范snapshot与dirty结果。Project Session在最终guard仍成立后，以一次不可失败的内存commit原子替换整个published editing state；commit区间不得执行回调、I/O、媒体观察或其他可失败工作。准备失败或最终guard失效时不得发布其中任何Project/history部分；相应外层owner仍可在此后独立发布结构化失败观察。

### 3.1 唯一published editing state

每个per-tab Project Session恰有一个可原子替换的published editing state。它至少关联：

```text
opaque state identity / generation
current Project
history entries + cursor
Project revision
current complete semantic snapshot
saved baseline
dirty
```

该边界可以嵌入已接受Workspace Contract定义的更大Project Session状态，以便path、source、operation和session/tab revision在Save等事务中协同发布；但不能拆成可独立变化的“Project owner”和“history owner”。所有观察必须来自同一次published state读取，不能先读Project、后从另一可变对象读取cursor或dirty。

每次成功原子替换都产生fresh state identity，包括execute/undo/redo以及只更新baseline/dirty/session projection的Save/Save As。no-op、失败、取消、stale与冲突不更换identity。因此，Save后即使Project revision未变，Save前准备的Project mutation也会因base state identity失效而不能提交。

`movix.editing`只接收不可变base observation并返回完整的下一状态描述或`PreparedProjectCommit`。它不得在prepare期间修改published Project、entries、cursor或baseline，也不得缓存一份以后可独立推进的Project/history。Project Session是唯一commit owner。

## 4. History表示策略比较与选择

| 策略 | 内存/性能 | 跨领域扩展 | 失败原子性与冲突 | JSON Migration影响 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 每entry完整Project快照 | 成本随Project规模×entry数增长；Asset/metadata/graph大量重复 | 最容易覆盖新领域 | restore简单，但会频繁替换整个Project；难表达精确参与对象冲突和稳定外部引用 | 设计时若偷用v0.2 JSON bytes会漏掉当时尚未持久化的ProgramSettings | 不选作默认；只用于测试oracle/小型诊断 |
| inverse command journal | 常见编辑内存最小 | 每个新领域都需正确inverse；composite回滚链持续增长 | 当前Timeline向量成熟，但跨Asset/settings/AI任一中途失败容易形成补偿风险 | 与JSON弱耦合 | 不选作统一表示；既有command向量仅在可直接迁入新模型时作为语义证据 |
| 受控领域before/after snapshot或delta | 只保存参与对象；比全Project小，比纯inverse略大 | closed change family可逐领域增加，不共享实现细节 | before/after可精确conflict；在完整candidate上一次校验/commit | 不依赖JSON字段；后继迁移只需提供完整Model snapshot | **选择** |

### 4.1 选择结果

统一history entry保存一组**受控、不可变、平台无关的领域before/after变化**。每个变化包含exact target identity和完整参与状态，不保存可执行closure、任意回调、Qt signal、文件I/O动作或“调用某service”的脚本。

首批获授权实现时只需要两类closed change：

- Timeline graph change：复用现有Clip、link、Track identity与snapshot语义，并通过Core candidate API回放。
- ProgramSettings change：保存同一Sequence的exact before/after ProgramSettings。

Media change与AI Accept只定义接入义务，不在本批创建虚假DTO或空实现。后继领域Contract必须增加明确closed change类型及其合法性测试，不能把任意mapping塞进通用delta。

### 4.2 内存与性能政策

- entry不复制未参与的Asset、Timeline、Track或Clip，也不保存整个Project JSON。
- composite中同一target的连续变化在提交前规范为一个before/after对；禁止为drag中间反馈创建大量patch。
- 完整candidate Project用于单次execute/undo/redo的准备和验证，可以短暂占用内存，但不作为每entry常驻表示。
- 首批以正确性与失败原子性为准；只有性能证据证明必要时才引入结构共享、copy-on-write或压缩。优化前后必须产生相同完整规范Project和错误结果。

## 5. 目标事务与entry模型

### 5.1 target correlation

每次execute至少绑定：

```text
session_id
project_id
sequence_id
graph_id（含graph change时）
expected_project_revision
transaction_id
用户可区分name
immutable impact summary
origin classification
closed ordered changes
```

`origin`只用于摘要/审计分类，例如manual、media、accepted AI；它不改变commit、undo、redo、dirty或错误语义。

### 5.2 entry

一次成功、非no-op transaction形成一个entry。entry至少保存：

```text
entry_id
transaction_id
name + impact summary
origin
exact project / sequence / graph correlation
normalized tuple[ProjectChange, ...]
committed_from_revision
committed_to_revision
```

revision字段是历史相关性证据，不是undo时要恢复的revision值。undo/redo后Project revision继续向前推进。

### 5.3 原生Project editing公共面与可见性裁决

本节是2026-07-29形成、经`REVIEW-NPE-D1-001`要求返修并由`REVIEW-NPE-D1-002`接受的原生API设计；原始NPE-CUT提交`21c54e4`实现其中18项公共名称，`RenameTrackEdit`作为第19项由后续`007C1`加入，`ReorderTrackEdit`作为第20项由本批`007C2`加入。当前结构为：

```text
movix.app.project_session.ProjectSession
        └── editing: movix.editing.ProjectEditSession
```

`ProjectSession`是每标签唯一published state与commit owner；`ProjectEditSession`是不可直接实例化的公共`Protocol`能力façade，只能从同一个`ProjectSession.editing`取得。owner-internal实现可以保存指向唯一owner commit/observation port的窄引用，但不得保存Project、history、cursor、revision、baseline、dirty、terminal observation或其可独立推进的副本。一个Project Session生命周期内重复读取`editing`必须得到同一个façade identity；新session必须得到新identity。关闭或替换后的旧façade只能从原ProjectSession owner取得稳定terminal editing observation并以typed stale拒绝mutation，不能改投current tab或新session；terminal observation的唯一owner与生命周期见§13.3。

当前package-public的准确名称如下；它们全部存在于`movix.editing.__all__`且名称唯一：

| 能力族 | 当前公共名称 | owner module | 结论 |
| --- | --- | --- | --- |
| façade与相关性 | `ProjectEditSession`, `ProjectEditVersion`, `ProjectEditObservation` | `movix.editing.project_session` | `ProjectEditSession`是Protocol；另外两者是frozen/slotted只读值 |
| execute request | `ProjectEditRequest`, `ProjectEditOperation` | `movix.editing.project_edits` | request是typed intent集合，不是raw transaction/change；alias是closed union |
| Timeline intents | `AppendClipsEdit`, `InsertClipsEdit`, `OverwriteClipsEdit`, `MoveClipEdit`, `MoveClipsEdit`, `TrimClipStartEdit`, `TrimClipEndEdit`, `RippleTrimClipStartEdit`, `RippleTrimClipEndEdit`, `RollTrimEdit`, `SlipClipEdit`, `SlideClipEdit`, `DeleteClipEdit`, `SplitClipEdit`, `PlaceClipsEdit`, `UnlinkAVClipsEdit`, `RenameTrackEdit`, `ReorderTrackEdit`, `AddTrackEdit`, `RemoveTrackEdit`, `SetTrackLockEdit`, `SetTrackSyncLockEdit`, `SetMainVideoTrackEdit`, `SetClipMuteEdit`, `SetTrackMuteEdit`, `SetTrackSoloEdit` | `movix.editing.project_edits` | Clip operation的selected member与Track operation的Track ID只是显式目标；linked闭包由editing owner重新解析，Track rename只改变Core允许的`Track.name`；Track reorder使用目标 kind 子序列的最终 ordinal；Add/Remove创建合法固定视频/音频轨或删除空轨；Lock/Sync Lock toggle只改变该Track的持久控制状态，不做Clip/时间位移；`MoveClipsEdit`表达一次完整选择移动，单项`MoveClipEdit`立即归一到同一Core batch primitive，不复制校验或提交逻辑；`AppendClipsEdit`从当前Sequence内容结束时间原子追加已启用并明确映射的视频/音频分量（单Clip或linked A/V pair），共享同一起点并自动处理presentation offset与conform；`InsertClipsEdit`在当前Program playhead原子插入已启用并明确映射的视频/音频分量（单Clip或linked A/V pair），同时将参与轨道（patched目标轨及开启sync_locked的轨道）上后续内容精确后移，未开启sync_locked的非patched轨道保持不动；`OverwriteClipsEdit`在当前Program playhead原子替换patched目标轨上与record range相交的内容（分割/删除残片并放置新Clip），不移动范围之后内容，linked A/V member与companion共同参与并可在分割后产生新的右侧`AVClipLink`；`RippleTrimClipStartEdit`/`RippleTrimClipEndEdit`在单个或linked Clip上trim一边并把primary轨与全部`sync_locked=True`参与轨的后续内容按同一精确时间增量位移（`ripple_trim_start`把Clip起点钉在合法帧边界并位移下游，`ripple_trim_end`保持起点并同步改变两边），locked参与轨在确有内容需位移时整体拒绝，一次history entry；`RollTrimEdit`调整primary Clip与其紧邻右侧Clip（或相邻linked pair）的共享切点，只改变两侧Clip的范围与source映射，不移动其他Clip，gap/EOS/最小时长/source handle越界/锁定整体拒绝；`SlipClipEdit`只把单个或linked pair的source range按同一精确delta平移，Timeline range/duration/link/Track不变，因此节目位置、时长与EOS不变，source越界或锁定整体拒绝；`SlideClipEdit`按精确Timeline delta移动目标单Clip或linked card，card自身source mapping不变，同Track左右相邻Clip在共享切点分别改变end/start并随之调整source映射，缺少相邻（gap/起点/EOS）、最小时长或source handle越界、相邻linked成员未完整参与或任一参与Track locked时整体拒绝，左右外侧边界固定因此节目总时长与EOS不变，两个操作均一次history entry；`SetClipMuteEdit`只改变一个Audio Track Media Clip的持久`muted`，`SetTrackMuteEdit`/`SetTrackSoloEdit`只改变一个Audio Track的持久`muted`/`soloed`，三者不改变identity、source/timeline range、Track顺序、lock、sync lock、link或其他mix意图；非Audio目标、locked Track或same-value请求分别以typed拒绝或`NO_OP`处理，与§5.3其他编辑共享同一单事务、history、dirty与revision边界 |
| Sequence marker intents | `AddSequenceMarkerEdit`, `MoveSequenceMarkerEdit`, `RenameSequenceMarkerEdit`, `RecolorSequenceMarkerEdit`, `DeleteSequenceMarkerEdit` | `movix.editing.project_edits` | 各自是可理解的单point marker Project mutation，每个成功提交形成一个可撤销history entry；selection/hover不产生mutation |
| Media Import intent | `ImportMediaAssetsEdit` | `movix.editing.project_edits` | 一次 typed operation 追加全部已确认 Asset；candidate、baseline、confirmed Stream identity与全部 Asset Stream 一起进入同一 Project transaction，不创建 Clip、A/V link或Timeline编辑结果 |
| Media Asset Remove intent | `RemoveMediaAssetEdit` | `movix.editing.project_edits` | 一次 typed operation 从有序 Asset 集合移除一个未被任何 `MediaClip` 引用的 Asset；Core 引用不变量对已引用 Asset 返回 `ENTITY_IN_USE` 且不级联删除 Clip/link/Track/Sequence；其余 Asset 逐值与顺序保持；Undo 恢复 exact Asset 与其原始位置，Redo 再移除；不执行媒体 I/O 或磁盘文件操作 |
| Media Relink intent | `RelinkMediaAssetEdit` | `movix.editing.project_edits` | 一次 typed operation 只替换同一 Asset 的 local semantic target；保留baseline、Stream identity、binding、Clip范围与A/V link，不执行媒体I/O |
| Media Replace intent | `ReplaceMediaAssetEdit` | `movix.editing.project_edits` | 一次 typed operation 更新同一 Asset 的 semantic target、允许变化的 Stream媒体事实与expected baseline；保留Asset/Stream identity、binding、confirmed streams、Clip范围、Track与A/V link，不执行媒体I/O |
| Media Stream Reselect intent | `ReselectMediaStreamsEdit` | `movix.editing.project_edits` | 一次 typed operation 按用户明确映射更新同一 Asset 的全部受支持 Stream binding/媒体事实与confirmed set；保留Asset/Core Stream/Clip identity、范围、placement、Track与A/V link；成功时逐值保留已有baseline（`None`仍为`None`），baseline changed的fresh evidence拒绝并引导独立Strict Replace；不执行媒体I/O |
| Media bin intents | `CreateMediaBinEdit`, `RenameMediaBinEdit`, `MoveMediaBinEdit`, `DeleteMediaBinEdit` | `movix.editing.project_edits` | 受控层级素材箱的持久组织：创建追加一个 `MediaBin`，重命名/重挂由 Core 重新校验同级名称、层级上限与循环；删除非空箱在同一候选内把直接子箱与其直接 Asset 上移到父箱（根箱时未分类），**不**删除 Asset、Clip、Timeline 内容或磁盘文件。箱集合变化以单个 `MediaOrganizationChange` 同时携带箱与 Asset 集合，因此 Undo/Redo 不会出现引用已删箱的中间态 |
| Media organization intents | `MoveMediaAssetsToBinEdit`, `SetAssetUserMetadataEdit` | `movix.editing.project_edits` | 批量归属是一次原子候选：未知 Asset/箱使整批拒绝，同值批次为正式 `NO_OP`。低风险 metadata 只有 `AssetUserMetadata(display_name, notes, tags)`，只替换同一 Asset 的用户覆盖并保留 name、target、baseline、Stream、binding、confirmed set、归属与 Clip 引用；清除覆盖回到原始导入事实 |
| Settings intent | `ReplaceProgramSettingsEdit` | `movix.editing.project_edits` | 携带完整目标`ProgramSettings`，与graph intent可在同一request提交 |
| typed result/error | `ProjectEditResult`, `ProjectEditStatus`, `ProjectEditingError`, `ProjectEditingErrorCode` | `movix.editing.project_result` | result始终返回owner提供的非空current或terminal只读observation；领域拒绝不靠英文message |
| history observation | `ProjectHistoryObservation`, `ProjectHistoryItemMetadata`, `ProjectMutationOrigin` | `movix.editing.project_history` | 只公开cursor/capability和相邻Undo/Redo metadata，不公开entry change payload |
| per-tab唯一owner | `ProjectSession` | `movix.app.project_session` | 由Workspace owner-internal factory创建并从`movix.app`导出；调用方无公开constructor |

旧`AVClipLinkSnapshot`、`ClipSnapshot`、`LinkedAVSnapshot`、`PlacedClipSnapshot`只在迁移前作为公共纯值存在；当前如有复用也仅是owner-internal graph snapshot primitive，不再从package公共入口导出。旧21项已经全部退出，当前公共面只由上表40个原生名称组成。

owner-internal/test seam必须保持私有：

```text
ProjectMutationTransaction
ProjectChange / ProjectChangeSet
TimelineGraphChange / TimelineGraphParticipantState
TimelineTrackOrderChange
ProgramSettingsChange
ProjectHistoryEntry / mutable history state
CompositeProjectChangeBuilder
ProjectSemanticSnapshot
PreparedProjectCommit / prepare_project_execute / undo / redo
LegacyV02SequenceProgramCandidate
_BoundProjectEditSession / _ProjectEditingCommitPort
```

`ProjectHistoryEntry`与change细节明确不公开。P1历史面板首版只需要相邻Undo/Redo的`name`、`impact_summary`、`origin`、`entry_id`和`transaction_id`；公开完整entries或closed changes会把内部回放表示永久升级为UI契约，当前没有该长期价值。需要历史列表时应先增加分页/窗口化observation Contract，而不是暴露owner的全部entry对象。

owner-internal `PreparedProjectCommit`至少绑定exact `session_id`、opaque base state identity、base Project identity、expected Project revision、单次prepare identity与完整next published editing state。它只能提交一次：跨session、base state已替换、revision stale或成功后的重复应用都必须被最终guard拒绝且无副作用。该类型不包含commit callback、observer、I/O动作或“应用时重新计算”的closure。

## 6. execute状态机

### 6.1 顺序

```text
Project Session捕获exact published editing state + lifecycle guard
        ↓
校验exact session/base state/project/sequence/graph + expected revision
        ↓
校验transaction shape、参与对象before状态与composite闭包
        ↓
在未发布candidate Project上应用全部after变化
        ↓
Model完整验证 + 完整规范Project语义比较
        ↓
no-op：返回NO_OP，全部状态不变
        ↓
非no-op：纯构造包含完整next published editing state的PreparedProjectCommit
        ↓
最终session/base state/revision/single-use guard
        ↓
Session一次不可失败内存commit原子替换published editing state
        ↓
返回COMMITTED；随后才发送best-effort invalidation/observer通知
```

### 6.2 成功

- `COMMITTED`只用于Project真正改变且Project、entry、cursor、revision、snapshot与dirty已在同一次内存commit中全部同步发布的终态。
- 一次transaction无论含多少closed change都只形成一个entry、一次revision推进和一次dirty刷新。
- `ReorderTrackEdit`是单项Timeline request：builder记录完整Track顺序的
  `TimelineTrackOrderChange`，只以 Track 的 `item_ids` 做精确 membership 校验，
  不建立独立 Clip、AVClipLink 或 ProgramSettings participant。
- `TimelineTrackOrderChange`分别比较每个`TrackKind`的Track ID子序列；no-op可以有零个
  变化 kind，非no-op必须且只能有一个变化 kind。因此同时重排Video+Audio、
  Video+Subtitle等构造必须拒绝，不限制同一kind内目标ordinal形成的移动距离。
- 含`ReorderTrackEdit`的request若还有其他operation，必须在candidate应用前以
  `INVALID_REQUEST`拒绝，并保持Project、history、cursor、dirty与revision不变。
- execute成功后旧redo branch才被截断；commit前不得预先删除branch。
- commit成功是领域事务的不可回退点。之后View刷新、observer回调或invalidation发送失败只能记录诊断并允许消费者重新observe；不得回滚已提交state，也不得把结果伪报为`REJECTED`/失败。通知实现不能在commit区间内运行。

### 6.3 no-op

- 候选完整规范Project与current Project等价时返回`NO_OP`。
- no-op不追加entry、不移动cursor、不截断redo、不推进revision、不改变dirty。
- drag提交回原位、重复设置相同Canvas、重复应用已存在的exact state均是no-op。
- no-op不是错误；调用方可以反馈“没有变化”，但不能报告已创建可撤销操作。

## 7. undo、redo与branch

### 7.1 undo

1. cursor为0时返回`nothing_to_undo`，无副作用。
2. exact校验base published state、cursor前一entry及当前参与状态必须等于entry的after状态。
3. 在未发布candidate中原子应用全部before变化并执行完整Model校验。
4. 纯构造包含candidate、cursor减1、Project revision加1和新snapshot/dirty的prepared commit；最终session/base state/revision/single-use guard通过后由Session一次发布。
5. entry列表和redo branch保留；undo不删除entry。

### 7.2 redo

1. cursor等于entry数时返回`nothing_to_redo`，无副作用。
2. exact base published state与当前参与状态必须等于entry的before状态。
3. 在未发布candidate中应用记录的exact after变化，不重新执行外部观察、模型请求、媒体probe、文件读取或随机ID生成。
4. 纯构造包含candidate、cursor加1、Project revision加1和新snapshot/dirty的prepared commit；最终session/base state/revision/single-use guard通过后由Session一次发布。

### 7.3 branch截断

- Undo后第一次成功、非no-op execute删除`entries[cursor:]`，然后追加新entry。
- no-op、失败、取消、stale或冲突都保留原redo branch。
- saved baseline不位于history结构内；即使对应内容在被截断branch中，只要current完整规范Project与最近成功保存快照相等，dirty仍为false。

## 8. composite transaction

一次用户可理解的复合操作必须在commit前完成全部依赖闭合：

- linked A/V move/trim/split/delete；
- Add/Insert/Overwrite创建的多Clip、link与必要Track变化；
- 一次ProgramSettings多字段提交；
- 一批确认Import；
- 每次Accept All或成功Partial Accept；
- 未来Replace/Stream重选需要的全部引用更新。
- 同类Track reorder只改变目标 `TrackKind` 子序列的顺序；其他 kind 的全局槽位与顺序、
  Track ID/kind/name/metadata/item_ids均保持不变，且作为一个 Project mutation。
- 目标复合 Clip / Detach 的原子行为见 Product §26（下述修订状态）；旧 OPEN-086 pair family 与配对端点空轨清理豁免均撤销，不新增对应 Edit。

composite builder必须：

1. 拒绝空transaction或把空结果规范为no-op。
2. entry中的change tuple可以按exact domain target规范为稳定canonical表示，用于相等性、诊断与确定性观察；该排序**不是应用顺序**，不得被解释为按ID逐项修改Project。
3. 每个closed change family必须拥有自身的依赖闭包、before/after合法性与candidate应用语义。同一target多步变化要求`previous.after == next.before`，并可折叠为首before/末after。
4. 所有change都以同一个base Project进入一个未发布candidate；应用过程遵循family声明的领域依赖，而不是通用target排序。全部change应用完成后才对完整candidate执行统一Model/Core验证。
5. 跨领域依赖必须由一个明确composite coordinator或后继领域Contract闭合，例如Import后引用建立、Replace后的引用更新；不得依靠ID顺序、dict顺序或调用者UI顺序碰巧正确。本批不为这些后继领域虚构DTO。
6. 拒绝重复写、交叉不闭合依赖、缺少linked companion或不完整identity；不允许nested transaction自行commit，内层只能贡献change，外层唯一commit。
7. candidate构造或任一change失败时没有已发布副作用。不得发布部分candidate，也不得把任一中间应用或中间校验结果变成可观察Project/history状态。

## 9. 失败、取消、stale与冲突

### 9.1 共同失败原子性

execute/undo/redo任一步返回非成功结果时，必须区分以下两层状态。

**Project/history层必须与调用前相同：**

```text
published editing state identity
Project / Sequence / graph / ProgramSettings
history entries + cursor
redo branch
current semantic snapshot
saved baseline + dirty
Project revision
```

**外层观察允许按其owner Contract变化：**

```text
Project Session error / operation / status projection
command error / result observation
由上述真实观察变化触发的session / tab / workspace revision
```

`movix.editing`本身不得推进、保持一份或伪造任何Workspace revision，也不得借错误投影改写Project/history层。反过来，本契约不得要求外层owner为了满足Project失败原子性而隐藏真实错误或保持其revision不变。只有对应owner实际发布了可观察变化时才推进其revision；特别是application-global `workspace_revision`不因每次child失败必然推进。

selection、playhead和任务状态不由history写入；对应owner必须保持或按其独立取消/错误Contract处理。

prepare返回错误、最终guard拒绝、跨session应用、base state不匹配、revision stale和重复应用`PreparedProjectCommit`都遵守上述Project/history无副作用集合。commit成功后的observer/View通知失败不属于事务失败，按第6.2节处理。

### 9.2 stale

在读取参与对象或构造candidate前，任一exact session、base published state、Project、Sequence、graph identity或expected Project revision不匹配即返回stale。prepared commit在最终guard时发生同类不匹配也必须stale且不能发布。stale不能改投current tab、当前main Timeline、相同Project ID的新session或相似对象。

### 9.3 conflict

identity/revision门禁通过但参与对象的current状态不等于entry/transaction声明的before/after状态时返回`history_conflict`或`mutation_conflict`。这通常表示未统一的旁路mutation、调用方使用旧快照或内部不变量被破坏。无关对象变化若已通过合法统一事务发生，会有自己的entry和revision，因此不会被静默忽略为“仍可回放”。

### 9.4 领域失败

Core/Model拒绝、overlap、source bounds、rate alignment、graph owner、媒体引用或composite闭包失败保留其稳定领域code/details。History不得把全部失败折叠成`operation_failed`，也不得解析英文message。

### 9.5 取消

- 用户在提交前取消时，调用方不调用execute或提交显式cancelled结果；published editing state、Project/history/dirty和Project revision不变，外层cancel/result观察按其owner Contract发布。
- 异步prepare/apply在最终commit gate前再次检查cancel与exact correlation。
- 一旦一次原子commit已经成功，不能再报告“取消成功”并倒回；结果必须如实为committed。Close/Exit遇到AI applying时等待明确原子终态的Product规则保持。
- cancellation不是history entry，也不清理旧redo branch。

### 9.6 目标错误词汇

以下是AUTH-NPE-D1-001冻结的未来公共`ProjectEditingErrorCode`值，不是当前package-public enum：

```text
nothing_to_undo
nothing_to_redo
session_stale
session_not_editable
project_stale
target_stale
mutation_conflict
history_conflict
invalid_request
transaction_failed
```

历史private foundation中的`invalid_transaction`已在公开前直接改为`invalid_request`，没有兼容别名。`CANCELLED`和`NO_OP`属于typed status，不伪装成错误。Core/Model code通过结构化cause/details保留。

## 10. Project revision、Workspace revision交接、dirty、Save与Reopen

### 10.1 revision

- 每个新Project Session的`project_revision`从0开始；`session_id + project_revision`共同形成相关性，不能跨session比较裸revision。
- 每次成功、非no-op execute/undo/redo改变Project并使`project_revision`恰好加1；同一次Project Session commit还必须发布新的current snapshot/dirty，并按已接受Workspace Contract推进该标签相关的session/tab observation revision。纯child Project mutation不因此推进application-global `workspace_revision`。
- Save/Save As只改变path/source/baseline/dirty/session projection，不改变持久Project内容，因此不推进`project_revision`；成功时必须按已接受Workspace Contract推进`session_revision`、`tab_revision`及由path registry、operation或其他Workspace-owned observation实际变化所要求的`workspace_revision`。
- 本History Contract不拥有、重新定义、独立存储或直接推进`session_revision`、`tab_revision`、`workspace_revision`；它只向相应owner交付“Project已提交”“baseline/session projection已提交”或“Project/history未提交并返回失败”的事实。各owner是否发布operation/error/result变化及其revision的exact推进，仍以已接受[Workspace Lifecycle / Command Delegation Contract](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)和对应command/error Contract为准。
- no-op、失败、取消、stale、冲突、selection、playback、cache和job event不推进Project revision。外层owner可以因真实operation/error/result observation变化推进自己的session/tab revision；只有Workspace-owned observation实际变化时才推进`workspace_revision`。History既不能伪造这种推进，也不能要求它一律不发生。
- 不建立Sequence revision、ProgramSettings revision或history revision来替代Project revision；history observation可以有自己的cursor/entry count，但不是Project freshness。

### 10.2 完整规范Project snapshot

dirty的比较输入必须覆盖全部持久Project语义，包括Project-level Asset/expected baseline、唯一Sequence、ProgramSettings及完整graph。它是不可变领域快照或其完整规范表示，不是history entry、cursor或仅Timeline JSON。

当前由`movix.core._project_semantic_snapshot`提供唯一v0.3规范semantic document/snapshot算法，只做纯领域snapshot和round trip。editing与ProjectSession直接消费该Core类型；app旧`ProjectSnapshot`算法已删除。产品没有editing、app、Core三套baseline算法；path、source kind、Save As、publication与真实Open/Save失败原子性由当前ProjectSession/Workspace/storage边界协调。

### 10.3 dirty

```text
is_dirty = current_complete_project_semantics != saved_baseline
```

- Undo回到saved baseline时clean；继续Undo到另一内容时dirty；Redo回baseline再次clean。
- history cursor/saved cursor可作为兼容观察，但不能决定完整dirty。
- 非history旁路mutation在目标composition中禁止；迁移期若当前代码仍发生，Project Session完整snapshot仍必须发现dirty，不能因此创建伪entry。

### 10.4 Save

- Save不是history transaction，不追加entry、不移动cursor、不截断redo。
- prepublication plan correlation、external publication和actual receipt必须分层。plan验证、final stale guard及明确`NOT_PUBLISHED` outcome发生在可靠target改变前；actual publication报告`PUBLISHED`且receipt/identity一致后，Project Session才以准备好的不可失败commit更新saved baseline为实际published的exact完整Project snapshot，dirty重新计算为false；Save As还由Workspace组合更新path/source/registry projection。
- Save/Save As成功保持Project revision不变，但推进第10.1节所述相关session/tab/workspace revisions，使command state、标题dirty标记和Workspace观察能够刷新，不能因Project revision未变而继续缓存旧投影。
- 只有external publication前的失败/取消/stale/plan mismatch或明确`NOT_PUBLISHED`，才同时保证Project、history entries/cursor/redo branch、saved baseline、dirty、path、Project revision和旧可靠文件状态不变。`PUBLISHED`后的actual receipt/identity/composition矛盾与`OUTCOME_UNKNOWN`是Workspace invariant/quarantine；不得包装成普通receipt mismatch、自动重试或声称旧可靠文件未变。
- storage、operation或command error owner可以发布结构化失败/结果观察。ProjectSession详细error实际变化必须推进`session_revision`；只有tab-owned status/path/source/dirty/operation/attention投影实际变化时才推进`tab_revision`，不能仅因child详细error变化无条件推进。只有Workspace-owned operation或其他Workspace observation实际变化时才推进`workspace_revision`。这些外层观察不是Project/history副作用，History不得推进或伪造对应revision，也不得要求owner隐藏失败以保持revision不变。
- 所有source kind在clean时普通Save均返回无I/O `NO_OP`，不分配operation ID、不替换state或推进任何revision；dirty legacy/recovered才返回Save As required。
- Save成功后继续Undo/Redo合法；dirty始终相对新的baseline计算。

### 10.5 Reopen

- 成功Reopen创建新的Project Session、fresh session identity、空history、cursor=0、project_revision=0。
- canonical/legacy目标Project的初始saved baseline由后继JSON Migration与Project Session Contract确定；正常成功打开的规范Project为clean。
- history不从Project JSON、recovery或日志恢复。Recovery产品路径仍按其Contract以空history和明确dirty状态进入。

## 11. 历史Media baseline change事务语义（非当前规范）

本节只保留旧Media Accept设计的history边界，作为历史审计记录；当前产品路线不提供Accept Current Media入口，当前Media admission唯一规则见[Expected Media Baseline §18](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)与[Program Consumer Preflight §19](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)。本节不得作为当前Media命令、DTO或Project mutation入口。

历史设计中，后继Media Contract接入统一边界时必须满足：

1. transaction只包含目标Asset expected baseline的exact before/after领域数据及必要identity；不包含fresh observation对象、文件句柄、媒体帧或“再次probe”动作。
2. 成功形成一个独立、用户可识别的Project history entry并造成dirty。
3. 不创建或修改Clip、Timeline placement、Track或A/V link。
4. Undo恢复接受前的exact expected baseline；首次接受通常恢复为无baseline的`unverified`，Add、Program Preview与Export限制重新生效。
5. Redo恢复entry记录的exact accepted baseline，禁止读取当前磁盘或用fresh observation重新接受。
6. 外部媒体在Undo/Redo期间变化时，恢复旧baseline后由正常baseline/observation比较得到`changed`；history不把它自动改成match。
7. 失败、取消或stale时published editing state、Project、expected baseline、history、cursor、dirty、Project revision、Clip与Media任务领域状态全部不变；外层command/operation错误观察及其owner revision按第9.1节处理。

本批不定义expected baseline字段、签名算法、Media DTO、probe、CommandId或产品入口。

## 12. AI/manual共享提交语义

- AI running/candidate状态与Project隔离；生成、审阅、Reject和候选Preview不进入history。
- Accept All每次成功形成一个transaction；每次成功Partial Accept各形成一个transaction。仅调整候选选择不形成entry。
- Accept最终提交必须绑定exact session/Project/Sequence/graph/revision/scope baseline，并把已验证的closed domain changes交给同一execute。
- stale候选不rebase、不按相同ID/画面猜测，不调用execute。
- AI transaction与manual transaction只在origin/name/summary不同，原子性、branch、revision、dirty、undo/redo完全相同。
- Undo/Redo accepted AI entry只回放记录的领域before/after，不重新调用模型、provider、媒体分析或网络。
- AI Accept后manual edit、manual edit后AI Accept按实际成功顺序交错；没有AI私有cursor或第二条history。

## 13. 原生Project编辑入口与旧Timeline路线选择

| 方案 | 可保留语义/测试 | 风险 | JSON/后继影响 | 结论 |
| --- | --- | --- | --- | --- |
| 原类原地扩成Project级 | 方法和大部分测试可直接沿用 | `timeline_id`、`EditHistory`和command union名称会被静默重解释；破坏调用方且易继续偏Timeline | 后续Media/settings仍被迫塞进Timeline类 | 拒绝 |
| 外层Project history包装、内部TimelineEditSession保留独立栈 | 可快速复用当前实现 | 两个entries/cursor/branch/saved cursor，最容易产生双history和重复dirty | 迁移期难以证明单一顺序 | 拒绝 |
| 新Project级session加旧Timeline compatibility adapter或H3-backed双路线 | 可暂时维持旧方法、result与调用方 | compatibility history、legacy standalone构造和新旧分支会长期约束新owner，并扩大影子状态/双入口风险 | 迁移期难以证明真实产品只走一个owner | **撤回；由`DEC-PROJECT-EDIT-001`拒绝** |
| 原生Project编辑API，真实调用方直接迁移，完成后删除旧Timeline session/history | 只复用能直接符合新模型的领域primitive与测试语义 | 需要显式公共API、JSON前置、调用方cutover和删除批次；不能以旧API减少迁移成本 | 与Sequence/ProgramSettings/Workspace目标owner一致 | **选择** |

### 13.1 直接迁移规则

- per-tab Project Session的published editing state关联唯一history；目标`ProjectEditSession`只暴露该owner的原生Project级编辑能力，不是第二个state container。
- 没有实现`TimelineEditSession` compatibility adapter、H3-backed双构造路线、兼容history projection或legacy standalone保留策略。旧代码在切换前只描述当时运行事实，不是当前API或允许的新实现依赖。
- Timeline move/trim/delete/split等intent必须直接构造或请求原生Project transaction；`timeline_id`只作为显式graph target correlation，不能重新成为session/history owner。
- 真实composition、`DocumentSession`、Router、command-state/coordinator等调用方按已审核设计一次迁到原生入口；同一标签的有效产品路径不得同时实例化或选择新旧editing owner。
- 旧领域helper、snapshot或测试向量只有在不包装旧session、不保留旧command stack且直接验证新Project transaction/result/history时才复用；不能满足这些条件的旧实现和断言已经删除。
- `TimelineEditSession`、`EditHistory`及仅服务旧独立history的command/result/error实现已经在调用方迁移和引用扫描完成后删除，没有兼容层。
- 当前Project JSON v0.4持久化Sequence/ProgramSettings；真实Save/Open与composition直接消费目标Project，不从main、Timeline rate、Canvas session或UI状态猜出完整模型，也不保留runtime legacy migration。
- 原生Project编辑API与直接调用链已按已接受设计完成切换；结果已提交为`21c54e4`，但`integration/expected-media-v04`尚未合并或发布，不建立第二条editing路线。

### 13.2 准确签名与构造边界

以下签名是AUTH-NPE-D1-001已接受并在当前公共`movix.editing`实现的形状：

```python
class ProjectMutationOrigin(str, Enum):
    MANUAL = "manual"
    MEDIA = "media"
    ACCEPTED_AI = "accepted_ai"

@dataclass(frozen=True, slots=True)
class ProjectEditVersion:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    project_revision: int

@dataclass(frozen=True, slots=True)
class ProjectHistoryItemMetadata:
    entry_id: EntityId
    transaction_id: EntityId
    name: str
    impact_summary: tuple[str, ...]
    origin: ProjectMutationOrigin

@dataclass(frozen=True, slots=True)
class ProjectHistoryObservation:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    cursor: int
    entry_count: int
    can_undo: bool
    can_redo: bool
    next_undo: ProjectHistoryItemMetadata | None
    next_redo: ProjectHistoryItemMetadata | None

@dataclass(frozen=True, slots=True)
class ProjectEditObservation:
    version: ProjectEditVersion
    history: ProjectHistoryObservation

@dataclass(frozen=True, slots=True)
class MoveClipEdit:
    clip_id: EntityId
    new_start: Time
    target_track_id: EntityId | None = None

@dataclass(frozen=True, slots=True)
class MoveClipsEdit:
    moves: tuple[MoveClipEdit, ...]

@dataclass(frozen=True, slots=True)
class TrimClipStartEdit:
    clip_id: EntityId
    new_start: Time

@dataclass(frozen=True, slots=True)
class TrimClipEndEdit:
    clip_id: EntityId
    new_end: Time

@dataclass(frozen=True, slots=True)
class DeleteClipEdit:
    clip_id: EntityId

@dataclass(frozen=True, slots=True)
class SplitClipEdit:
    clip_id: EntityId
    at: Time

@dataclass(frozen=True, slots=True)
class ReplaceProgramSettingsEdit:
    program_settings: ProgramSettings

@dataclass(frozen=True, slots=True)
class RelinkMediaAssetEdit:
    asset_id: EntityId
    semantic_media_target: LocalSemanticMediaTarget

@dataclass(frozen=True, slots=True)
class ReselectMediaStreamsEdit:
    asset_id: EntityId
    streams: tuple[AssetStream, ...]
    confirmed_stream_ids: tuple[EntityId, ...]
    expected_media_baseline: ExpectedMediaBaseline | None

ProjectEditOperation: TypeAlias = (
    MoveClipEdit
    | TrimClipStartEdit
    | TrimClipEndEdit
    | DeleteClipEdit
    | SplitClipEdit
    | ReplaceProgramSettingsEdit
    | RelinkMediaAssetEdit
    | ReselectMediaStreamsEdit
)

@dataclass(frozen=True, slots=True)
class ProjectEditRequest:
    expected: ProjectEditVersion
    operations: tuple[ProjectEditOperation, ...]
    name: str
    impact_summary: tuple[str, ...] = ()
    origin: ProjectMutationOrigin = ProjectMutationOrigin.MANUAL
    transaction_id: EntityId | None = None

class ProjectEditSession(Protocol):
    @property
    def session_id(self) -> EntityId: ...
    @property
    def project_id(self) -> EntityId: ...
    @property
    def sequence_id(self) -> EntityId: ...
    @property
    def graph_id(self) -> EntityId: ...
    def observe(self) -> ProjectEditObservation: ...
    def execute(self, request: ProjectEditRequest) -> ProjectEditResult: ...
    def undo(self, *, expected: ProjectEditVersion) -> ProjectEditResult: ...
    def redo(self, *, expected: ProjectEditVersion) -> ProjectEditResult: ...
```

`ProjectEditSession`没有公开constructor。当前`movix.app.project_session.ProjectSession`是`movix.app`公共入口的唯一owner类型，但不开放调用方constructor；它只在Workspace/New/Open完成完整目标Project装配后由app owner-internal factory创建，并提供：

```python
class ProjectSession:
    @property
    def editing(self) -> ProjectEditSession: ...
```

因此取得链固定为`Workspace已发布tab -> Workspace.get_project_session(tab_id=..., session_id=...) -> 该tab唯一ProjectSession -> ProjectSession.editing`；不得从current tab隐式重定向已取得的引用，也不得由editing包反向查找Workspace。[Workspace Lifecycle / Command Delegation §12.5](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#125-projectsession-lifecycle边界auth-ps-d1-001)拥有准确查询签名、owner-internal staged factory、完整状态/错误、Save/Save As/Close事务与revision矩阵。`ProjectSession`没有公开constructor；factory只接收完整目标Project或显式legacy迁移结果，公共调用方不能取得owner-internal `_BoundProjectEditSession`。

`ProjectSession.editing`在一个session identity内每次返回同一个façade object；它只持窄owner port，不保存Project、history、baseline、dirty、revision或terminal observation副本。Save造成的published state replacement不替换façade identity，但会使Save前准备的edit因exact base state identity不再匹配而stale。Close terminal publication后，旧façade继续经旧owner port返回§13.3定义的同一个terminal observation，不得查找Workspace、current或successor session。

request校验固定为：所有identity非空，revision为非bool非负整数，`operations`是非空有序tuple且只含closed union；`name`去除空白后非空；summary为不可变字符串tuple；`transaction_id=None`时façade在一次execute内生成并在result/history中返回实际opaque identity，非None时只作correlation而不承诺跨调用幂等。wrong Python type/不合法DTO构造直接`TypeError`/`ValueError`；通过DTO后发生的session、stale、Core/Model或事务拒绝统一返回typed result。

### 13.3 result、error与observation状态矩阵

`ProjectEditResult`准确字段为：

```python
class ProjectEditStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    CANCELLED = "cancelled"
    REJECTED = "rejected"

class ProjectEditingErrorCode(str, Enum):
    NOTHING_TO_UNDO = "nothing_to_undo"
    NOTHING_TO_REDO = "nothing_to_redo"
    SESSION_STALE = "session_stale"
    SESSION_NOT_EDITABLE = "session_not_editable"
    PROJECT_STALE = "project_stale"
    TARGET_STALE = "target_stale"
    MUTATION_CONFLICT = "mutation_conflict"
    HISTORY_CONFLICT = "history_conflict"
    INVALID_REQUEST = "invalid_request"
    TRANSACTION_FAILED = "transaction_failed"

class ProjectEditingError:
    def __init__(
        self,
        code: ProjectEditingErrorCode,
        message: str,
        *,
        details: Mapping[str, JSONValue] | None = None,
        cause_code: str | None = None,
        cause_path: str | None = None,
    ) -> None: ...
    @property
    def code(self) -> ProjectEditingErrorCode: ...
    @property
    def message(self) -> str: ...
    @property
    def details(self) -> Mapping[str, JSONValue]: ...
    @property
    def cause_code(self) -> str | None: ...
    @property
    def cause_path(self) -> str | None: ...

@dataclass(frozen=True, slots=True)
class ProjectEditResult:
    status: ProjectEditStatus
    observation: ProjectEditObservation
    transaction_id: EntityId | None = None
    entry_id: EntityId | None = None
    error: ProjectEditingError | None = None
```

`ProjectEditingError`是frozen/slotted不可变错误值，不是通过异常控制正常领域拒绝的Exception。constructor对`details`执行有限JSON校验和递归防御复制，owner-internal保存冻结表示；`details`属性每次返回隔离的防御副本，调用方即使改写取得的嵌套容器也不能改变error或owner-internal状态。这样无需把private `FrozenJSONDict`、`FrozenJSONList`或`FrozenJSONValue`升级为公共API。当前code固定为：`nothing_to_undo`、`nothing_to_redo`、`session_stale`、`session_not_editable`、`project_stale`、`target_stale`、`mutation_conflict`、`history_conflict`、`invalid_request`、`transaction_failed`。历史private `invalid_transaction`已在公开前改为`invalid_request`，没有兼容别名。

| 操作结果 | transaction_id | entry_id | error | observation与状态副作用 |
| --- | --- | --- | --- | --- |
| `COMMITTED` execute | 必须为实际ID | 必须为新entry | None | revision恰好+1；cursor/Project/snapshot/dirty同一次发布 |
| `COMMITTED` undo/redo | 必须为被回放entry的原transaction ID | 必须为被回放entry | None | revision恰好+1；cursor移动，entries不变 |
| `NO_OP` | execute必须为实际ID；undo/redo不产生该状态 | None | None | 返回同一published observation；不换state identity、revision、cursor或redo branch |
| `CANCELLED` | 已生成/已知时携带，否则None | None | None | 只用于commit前明确取消；Project/history层完全不变；当前同步三方法没有独立public cancel入口 |
| `REJECTED`，非terminal领域/stale/conflict错误 | request/entry已知时携带 | None | 必须 | observation来自该exact ProjectSession拒绝门禁所见的fresh published state；Project/history层不变 |
| `REJECTED + SESSION_NOT_EDITABLE` | request已知时携带；undo/redo可为相邻entry原transaction ID | None | 必须 | 同一session仍active但mutation gate暂不可接受时返回owner的current observation；terminal publication成功后不再使用此code |
| `REJECTED + SESSION_STALE` | request已知时携带，否则None | None | 必须 | expected correlation错误但owner仍active时返回该owner的current observation；旧façade所属session已关闭/替换时返回该旧owner保留的terminal observation，绝不返回successor/current tab observation |

`ProjectHistoryObservation.next_undo`必须等于`entries[cursor - 1]`的metadata或None，`next_redo`必须等于`entries[cursor]`的metadata或None；`can_undo/can_redo`分别与这两个可选值严格一致。observation不包含Project、baseline、path、change payload或可写owner引用。完整目标Project只从同一次`ProjectSession`只读snapshot取得，不存在仅含legacy Timeline的公共read model。

`ProjectEditResult.observation`与`ProjectEditSession.observe()`保持非空，不引入terminal专用Optional分支。关闭、Reopen替换或tab移除必须按以下顺序闭合旧façade：

1. 原`ProjectSession`在仍拥有唯一published editing state时，从该exact state纯投影出最后一个immutable `ProjectEditObservation`；此步骤不执行I/O、callback或candidate构造。
2. owner在同一次lifecycle publication中关闭mutation acceptance、把该投影登记为自己的terminal editing observation，并使旧session identity退出Workspace活动集合；成功后该terminal observation不再推进。
3. 旧façade继续只持有窄owner port。`observe()`通过port读取owner的terminal observation；`execute/undo/redo`通过同一port返回`REJECTED + SESSION_STALE`及同一个terminal observation。façade自身不得缓存、复制或重建terminal observation。
4. 暂时不可编辑但尚未terminal的同一owner返回`SESSION_NOT_EDITABLE`及门禁时的current observation；一旦terminal publication完成，后续统一返回`SESSION_STALE`及terminal observation。
5. terminal observation只含最后的version/history只读投影，不含Project、baseline、path、published state或可写history。terminal publication后旧owner释放/失活其可写published editing state，只保留session identity、terminal lifecycle状态与该投影供旧引用拒绝；它不是第二个state container。owner只需保留到其façade/continuation引用全部释放。

terminal publication不能在未建立上述投影时宣告成功。关闭准备失败或取消时session仍active，旧façade继续观察current published state；不得制造半terminal observation，也不得把新ProjectSession的observation填入旧结果。

### 13.4 intent到内部transaction的唯一构造职责

Timeline UI intent到`MoveClipEdit`等公共operation的纯值翻译属于app `TimelineEditCoordinator`；**exact before/after snapshot、linked closure、内部`ProjectMutationTransaction`、change application order与history metadata规范化属于editing façade/owner-internal builder**。不新建公共Timeline adapter，也不让app coordinator构造`TimelineGraphChange`或直接调用H2 prepare函数。

| public operation | façade读取与重验 | owner-internal change | linked / ID / no-op规则 |
| --- | --- | --- | --- |
| `MoveClipEdit` | exact Sequence graph、Clip、Track、link与expected version | 一个`TimelineGraphChange` | selected member命中link时闭合link+两Clip；target Track只映射selected member角色；前后相同为NO_OP |
| `TrimClipStartEdit` / `TrimClipEndEdit` | exact边界、source、邻接overlap、rate alignment、link | 一个graph change | linked pair共同变化；app可作UX clamp，但façade/Core作最终授权且一次request最多一个entry |
| `DeleteClipEdit` | exact Clip/link参与闭包 | 一个graph change | linked member删除整对及link；unlinked只删目标Clip；无partner遗漏 |
| `SplitClipEdit` | strict内部时间、完整Clip/link与目标ID占用 | 一个graph change | candidate内生成并记录稳定right Clip/link IDs；Redo只回放记录值，不重新生成 |
| `UnlinkAVClipsEdit` | exact Clip、其当前`AVClipLink`、两成员Track与expected version | 一个graph change | 只删除该exact link，保留两个member Clip全部字段、Track归属、时间范围与source mapping；目标未linked时typed拒绝而非NO_OP |
| `RenameTrackEdit` | exact Timeline、Track、Track属性与expected version | 一个`TimelineGraphChange` | 只改变`Track.name`；保留Track ID、kind、metadata、items、顺序及所有Clip/link关系；相同名称为NO_OP |
| `ReorderTrackEdit` | exact Timeline、完整Track顺序与expected version | 一个`TimelineTrackOrderChange` | target是目标kind子序列最终 ordinal；只重排一个kind占据的全局槽位，允许同一kind内任意合法距离移动；完整before/after只保留TrackSnapshot，item_ids用于membership冲突校验；同 ordinal为NO_OP |
| `SetTrackLockEdit` | exact Timeline、Track与expected version | 一个`TimelineGraphChange` | 只改变该Track的`locked`持久布尔；保留Track ID、name、kind、metadata、items、顺序及所有Clip/link关系；同一值为NO_OP |
| `SetTrackSyncLockEdit` | exact Timeline、Track与expected version | 一个`TimelineGraphChange` | 只改变该Track的`sync_locked`持久布尔；不回放或伪造Insert/ripple位移；同一值为NO_OP |
| `SetMainVideoTrackEdit` | exact Sequence、可选Video Track identity与expected version | 一个`SequenceMainTrackChange` | 只改变`Sequence.main_video_track_id`；`track_id=None`清除身份，非None时Core重新校验其为同一Timeline的Video Track；不移动/删除/重排任何Clip或Track，也不补齐既有gap；同一值为NO_OP。删除主轨的`RemoveTrackEdit`在同一事务内附带该change并把身份清为`None`；空Timeline直接放置可在同一entry内附设新建Video轨为主轨 |
| `ReplaceProgramSettingsEdit` | exact Sequence、current settings、graph合法性 | 一个`ProgramSettingsChange` | 相同完整settings为NO_OP；TimelineEditor/Core从candidate ProgramSettings rate直接验证graph alignment/conform，不读取或同步Timeline rate投影 |

一个`ProjectEditRequest.operations`通常可以同时含graph与settings operation，但含`ReorderTrackEdit`时必须且只能含这一项。`TE-REQ-052A`空Timeline直接放置是受限例外：请求可同时包含一个或多个`AddTrackEdit`（必须在前）与恰好一个`PlaceClipsEdit`，builder先按`TimelineTrackStructureChange`在同一candidate创建空轨、再按`TimelineGraphChange`放入Clip与`AVClipLink`，仍只产生一个entry、一次commit；Undo按 `ProjectChangeSet.application_order`的反序先删除内容再删除新轨，Redo恢复相同Track identity/顺序与Clip身份。已有 Clip 新建副轨是另一受限例外（Timeline Requirements §24）：一个或多个显式 identity 的 `AddTrackEdit` 后接恰好一个 `MoveClipsEdit`，且每条新轨都必须被至少一个移动项作为目标；linked A/V 可因此同时创建直接 Video 轨与 Audio companion 轨，不允许任意 Track/Move 混合批或未使用的新轨。builder 在同一 candidate 内建轨、移动并清理本次变空源轨。内部 application order 为建轨 structure → Move graph → 必要的 main identity 清除 → 源轨清理 structure；Undo 严格逆序。仅此结构→graph→可选 main identity→结构形状允许同一 structure target 非连续出现，保留稳定 application order，不把两次结构变化跨 graph 合并；其余重复 target 规范化约束不变。其余Track结构operation仍不能被组合。façade只捕获一次base Project，按closed family声明的依赖顺序在同一未发布candidate执行，完成后构造一个内部change set、一个entry和一次commit。公开tuple顺序表达用户事务的领域意图，不等于canonical entry排序；如果edit-rate与graph conform需要特殊依赖，owner-internal builder必须先闭合依赖或typed拒绝，不能让app/Qt猜顺序。Media和accepted AI未来各自提供窄intent builder，最终仍只向同一内部commit port交付closed changes；不得公开raw transaction作为绕过领域owner的万能入口。

### 5.4 Track Lock / Sync Lock 第一代行为边界

`movix.core` 拥有 `Track.locked` / `Track.sync_locked` 的持久字段与setter，Project JSON v0.4拥有唯一编码；`movix.editing` 拥有操作矩阵与拒绝语义。第一代矩阵为：

| 操作 | locked Track 参与时的结果 |
| --- | --- |
| Move / Trim / Split / Delete Clip | 拒绝 |
| linked A/V 任一成员轨 locked | 整个原子操作拒绝 |
| Track Remove | 拒绝（即使为空） |
| Track Rename | 允许 |
| same-kind Reorder | 允许 |
| Lock / Sync Lock 显式切换 | 始终允许 |

Move 的参与者同时包含源 Track、linked companion Track 与新目标 Track；任一 locked 即在 Project mutation 前以 `ProjectEditingErrorCode.TRACK_LOCKED`（Core `ErrorCode.TRACK_LOCKED`、`cause_code=track_locked`）结构化拒绝。拒绝必须原子：Project、history cursor/branch、dirty、revision、selection 与 playhead 均保持提交前状态。

`sync_locked` 当前只持久化并由 Qt 轨头诚实显示；Insert/ripple 位移尚未实现，因此不得为它伪造任何内容或时间位移。Undo/Redo、Save/Reopen、dirty/revision 与 multi-tab 隔离对两个字段与普通 Track mutation 一致。

### 13.5 NPE-I1到NPE-CUT依赖图与当前结果

下图记录当时为避免半迁移而执行的依赖顺序；其中“private”“当前v0.2”均是各准备批当时的停止线。当前累计NPE-CUT已越过这些准备节点并完成单一路线公共切换，不得把历史节点重新解释成仍可并存的产品路线。

```text
M1-M3 + H1-H3（已接受private foundation）
        ↓
NPE-I1 private native intent façade foundation
  - 实现上述DTO/Protocol的owner-module形状
  - façade builder直接生成H2 internal transaction
  - 只用显式完整test candidate；不公开、不接产品
        ↓
PJM-D1 target Project / JSON Migration / complete snapshot Contract
        ↓
PJM-I1 private target Project + JSON Migration foundation
  v0.2 classification -> explicit Sequence/ProgramSettings/graph
  private target writer + Core唯一complete semantic snapshot
  不公开、不接产品；当时v0.2仍是唯一运行事实
        ↓
PS-D1 ProjectSession / Workspace lifecycle设计（AUTH-PS-D1-001已由REVIEW-PS-D1-003接受；当时未公开）
        ↓
PS-I1 private ProjectSession lifecycle owner test seam
  当时未公开staged factory/New/Open/Save/Save As/Close语义；只由测试显式装配
        ↓
NPE-P1 test-only internal caller composition
  私有adapter + 显式test harness；不注册产品bootstrap/composition
        ↓
NPE-CUT atomic public/caller cutover
  唯一一次publish + 产品可达迁移 + remove old public/owner route
```

NPE-I1的上述限制是历史停止线：它当时只允许内部typed intents、façade implementation、internal transaction mapping和不经JSON的纯Python contract tests，不允许提前公开或接产品。当前公共annotation、result、Protocol或factory均不暴露`LegacyV02SequenceProgramCandidate`；该历史类型也不构成当前产品取得路径。

PS-I1与NPE-P1也曾是未公开、测试专用的内部装配阶段；其限制和证据继续作为历史保留。当前唯一公共且产品可达的路线由NPE-CUT切换到ProjectSession/ProjectEditSession，产品bootstrap、composition、Qt与example不含runtime selector、feature flag、schema分流、异常回退、双factory或新旧owner开关。

Save/Save As仍不是editing execute。ProjectSession在mutation gate关闭后捕获exact published state identity、完整Project snapshot、session/project revision和operation/path correlation；Workspace/storage依次完成prepublication plan验证、external publication与actual receipt/outcome，再在§6.4/§6.5的prepared commit中更新baseline/path/source及registry。成功Save使Project revision和history完全不变，但必须替换published state identity、使Save前prepared edit stale，并推进真实变化要求的revision；clean任意source普通Save是无operation ID的NO_OP。只有发布前拒绝或明确NOT_PUBLISHED保证可靠文件不变，发布后矛盾进入invariant/quarantine。ProjectSession error变化必推进session revision，tab revision只在tab-owned投影实际变化时推进。

### 13.6 真实调用方逐项迁移矩阵（已执行的cutover清单）

| 原调用方/owner | 原子cutover后的当前结果 | 必改点 | 禁止保留 |
| --- | --- | --- | --- |
| `DocumentSession` | `movix.app.project_session.ProjectSession`每标签唯一owner | `_ActiveDocument`中的Project/history/baseline/revision合并进一个published state；`timeline_edit_session`改为稳定`editing` façade；New/Open只接完整目标Project | wrapper DocumentSession继续拥有Project、shadow baseline、callback refresh或兼容accessor |
| `CommandRouter` | fresh exact `ProjectSession` + 当前runtime | editing result直接消费`ProjectEditResult`；Core cause从typed error映射；A/B/C gate与origin target保持 | 捕获旧`EditingError`、读取old session、按current重新选target |
| `CommandStateCoordinator` | `ProjectSession`的同轮只读Project/edit observation | Undo/Redo只读`ProjectHistoryObservation.can_*`；selection/split从同一graph snapshot派生；semantic key保留session+project revision | 读取`EditHistory`、saved cursor或live mutableProject的另一时刻值 |
| `TimelineEditCoordinator` | 无状态app intent adapter，绑定exact `ProjectSession`和其稳定façade | clamp/ViewModel/preview刷新使用fresh owner snapshot；每个move/trim/delete/split只提交一次typed request；undo/redo直接委托façade | optional自建session、`project_json_path/save_project()`、旧result映射、第二history |
| `_CommandContextProvider` | 从Workspace/current tab解析exact ProjectSession与runtime bundle | 每次resolve取得同轮session observation；新READY建立只引用同session coordinator/façade的bundle | `document_session.current_project/timeline_edit_session`双读与fallback物化 |
| `_SessionRuntimeBundle` | 保存ProjectSession外键identity、TimelineEditCoordinator、preview/export runtime引用 | editing identity校验改为`coordinator.project_editing is project_session.editing`；Save保持同bundle | Project副本、history/cursor/baseline/dirty缓存，或新旧editing二选一字段 |
| bootstrap helpers | target Workspace/ProjectSession New/Open composition | `bootstrap_linked_av_project`和`open_project_for_editing`的产品调用改走完整装配及owner factory；返回session/runtime而非standalone coordinator | 直接`Project.load_json()`后构造旧coordinator、直接save/mark_saved |
| product bootstrap/composition root | Workspace拥有factory、tab/session/runtime发布 | staged完整Project -> ProjectSession -> runtime -> router/context一次发布；失败不暴露partial owner | service locator、H3/legacy选择开关、环境变量fallback |
| Qt入口/menu/toolbar/shortcut | 保持纯CommandId/UI intent，消费fresh result/projection | Timeline drag经current exact coordinator；Undo/Redo/Delete/Split仍走唯一Router；产品窗口不持有façade | Widget直接调用editing、缓存Project/version、第二command bus |
| `examples/timeline_viewer.py`及samples | 显式使用目标bootstrap/ProjectSession/runtime | 在public cutover同批更新；展示路径只能命中新owner | 为示例保留standalone legacy constructor或old save path |

Preview/Export当前通过同一ProjectSession发布的read snapshot/runtime binding取得Core Project；Preview与Export详细Contract已经由各自后继文档批同步，但这不表示Program Semantic Evaluation已经完成。目标Core Project仍是可变class，因此公开observation给调用方隔离副本，不能泄漏owner live alias。

### 13.7 每标签原子cutover与旧实现删除（历史实施记录）

本节登记已经完成的breaking cutover审计；其中schema、旧owner删除和停止线文字不构成当前第二路线或当前合并/发布状态。当前提交事实以PROJECT_CONTEXT为准。

“原子”既指repository公共面，也指运行时owner graph：cutover版本启动后，任一标签只能由目标factory创建`ProjectSession`；不存在按文件schema、feature flag、异常catch、环境变量或调用方类型回退旧owner。一个运行中的进程不热迁移旧session；版本升级后通过正常Open建立fresh ProjectSession与空history。

NPE-CUT必须在同一审核批、同一可测试changeset完成以下全部事项：

1. 替换公共`movix.core.Project`、目标`Timeline`和`TimelineEditor`，公开`Sequence`、`ProgramSettings`、v0.4 error及Core唯一snapshot名称；不保留旧/新Core owner并存。
2. 同批把Project JSON schema替换为v0.4 Contract准确值；reader/writer只走v0.4，不保留runtime legacy migration或双writer。
3. 迁移Compiler、app storage、`ProjectSession`、Document/session、Router、command-state、timeline coordinator、provider/bundle、bootstrap、composition、Qt入口、examples及全部真实调用方和测试fixture到唯一目标Project/TimelineEditor。
4. `movix.editing.__init__`加入第5.3节18个新名称并移除全部21个当时旧名称；app public面加入ProjectSession/lifecycle observation并移除或替换`DocumentSession`编辑owner相关公共面。
5. 删除旧Project constructor/create、plural `timelines`、`main_timeline_id`/main selector、`create_timeline()`、`remove_timeline()`和`set_main_timeline()`；删除Timeline独立/派生rate字段、旧兼容constructor和旧TimelineEditor。
6. 删除v0.2 writer产品路线、app旧`ProjectSnapshot/create_project_snapshot()`算法，以及`session.py`、`history.py`、`commands.py`中只服务旧Timeline编辑栈的实现、旧error/result/callback guard；允许保留的graph primitive必须只作为新owner私有实现。
7. 删除`src/tests/examples`中的旧owner、旧constructor、旧accessor、旧command/result/error导入和身份断言；旧owner-module direct import也必须为零，不能仅从`__all__`隐藏。文档命中必须逐项确认为历史或退役说明。
8. 禁止新增或保留按schema、feature flag、异常、环境变量、调用方类型或factory选择新旧Project/TimelineEditor/editing owner的路线；无fallback、双writer、双Project owner、双编辑器或deprecation双栈期。
9. 同批完成core/editing/app公共导入、全部相关`__all__`唯一性与identity测试、Package API Map、详细Contract、示例、breaking release note和全量测试；只有已实现且公共入口可导入的名称才能计数。
10. 普通英文`compat`、`compatibility`或`fallback`只做分类审计；codec、字体、平台兼容等无关命中可保留，但任何新路线失败后选择旧Project、writer或editing owner的语义均直接失败。

删除门禁是：目标Project/Timeline/TimelineEditor、v0.3 JSON和完整snapshot均已通过；ProgramSettings rate是所有Timeline编辑校验的唯一输入；New/Open/Save/Save As全部创建/保持同一ProjectSession；Compiler、storage及所有真实调用方与example已经迁移；Project graph/settings交错execute/undo/redo通过；`src/tests/examples` legacy可执行引用/导入为零，docs命中均已逐项归类为明确历史/退役说明；core/editing/app public import测试证明旧名称不可导入、新名称identity正确；API Map、breaking release和全量回归均通过。上述任一项未完成，整个cutover必须停止且不得提交；不得先删后补fallback，也不得先公开新入口形成双路线。

当前代码事实已满足上述Model/JSON/history/Compiler/app/真实调用方/旧owner删除部分：原始NPE-CUT提交`21c54e4`的`movix.editing.__all__`为18项且不含`RenameTrackEdit`；后续`007C1`新增第19项、`007C2`新增第20项、正式 Media Import 新增第21项、Strict Media Relink 新增第22项、Strict Media Replace 新增第23项、Strict Stream Reselect 新增第24项、Timeline Track Add/Remove 新增第25项`AddTrackEdit`与第26项`RemoveTrackEdit`，Track Lock / Sync Lock 新增第27项`SetTrackLockEdit`与第28项`SetTrackSyncLockEdit`，跨兼容轨 Move 新增第29项`MoveClipsEdit`，Sequence Point Marker 与 P1 Advanced Trim 继续新增marker与ripple/roll编辑并随后新增slip/slide的`SlipClipEdit`与`SlideClipEdit`，当前`__all__`为42项且准确唯一。旧21项及其owner module已退出，v0.4是唯一产品writer，graph/settings/media mutation共享同一transaction/history，产品源代码没有旧owner调用。API Map与最终公共数量、其余详细Contract、PROJECT_CONTEXT和DOCUMENTATION_INDEX已经同步；`21c54e4`不包含这些后续状态，`integration/expected-media-v04`尚未合并或发布。本节不重新声明本批未运行的全量测试或人工验收。

建议扫描清单：

```powershell
rg -n "\bTimelineEditSession\b|\bEditHistory\b|\bEditSessionResult\b|\bTimelineEditResult\b|\bEditingError\b" src tests examples docs
rg -n "\bTimelineEditSession\s*\(|\bEditHistory\s*\(" src tests examples
rg -n "movix\.editing\.(session|history|commands)" src tests examples
rg -n "MoveClipCommand|TrimClip(Start|End)Command|DeleteClipCommand|SplitClipCommand" src tests examples
rg -n "MoveLinkedAVCommand|TrimLinkedAV(Start|End)Command|DeleteLinkedAVCommand|SplitLinkedAVCommand" src tests examples
rg -n "\.timeline_edit_session\b|\.editing_session\b|\btimeline_edit_session\s*=|\bediting_session\s*=|\.history\.saved_cursor\b|\bsaved_cursor\b" src tests examples
rg -n "\b(create_timeline_edit_session|make_timeline_edit_session|timeline_edit_session_factory)\b" src tests examples
rg -n "\b(use_legacy_editing|use_timeline_edit_session|use_project_history|legacy_editing|editing_owner_selector)\b" src tests examples
rg -n "LegacyV02SequenceProgramCandidate" src tests docs

# 仅分类，不要求零命中；逐项确认没有“新editing失败后调用旧owner”的语义
rg -n "\bcompat(ibility)?\b|\bfallback\b" src tests examples docs
```

`LegacyV02SequenceProgramCandidate`在JSON Migration完成前允许命中明确private core/editing migration foundation；NPE-CUT验收时，任何命中产品`src/movix/app`、public annotation、package `__init__.py`、bootstrap、composition、Qt或example都直接失败。owner/constructor/command/accessor的`docs`命中必须生成审核清单并确认只描述历史或breaking迁移；“全仓扫描”不等于删除历史文档里的旧名。selector/flag/factory清单是禁止出现的准确identifier集合；若实施期间选择了另一个名称规避清单，同样属于契约违规，应由composition、identity和mutation路径测试捕获。

### 13.8 breaking API与测试迁移政策

这是已经执行的有意breaking migration，没有deprecation双栈期。原始NPE-CUT在`21c54e4`这个边界发布新API、删除旧API并迁移调用方；当时`movix.editing`公共数量为18，且不含`RenameTrackEdit`。后续`007C1`、`007C2`、正式 Media Import、Strict Media Relink、Strict Media Replace、Strict Stream Reselect 与 Track Add/Remove 依次新增第19至28项；因此当前29个名称均已实现、可从公共入口导入且旧21项均退出，但不得声称这些后续状态已经包含在`21c54e4`中。Package API Map已经按实际`__all__`完成校准，其中`movix.core`为58项、`movix.app`为154项；本文不复制名称清单，代码`__all__`仍是oracle。

| 旧测试族 | 处理 | 必须保留的语义证据 | 必须删除/改写的形状断言 |
| --- | --- | --- | --- |
| Core Sequence/Program与M2/M3 | 迁为目标Project fixture后保留 | 排他1:1、exact settings、rate/Time、失败原子性、无JSON依赖的领域mutation | `LegacyV02SequenceProgramCandidate`是公共/长期输入 |
| H1/H2/H3 private tests | 大部分保留并换目标Project owner | closed changes、application order、two-phase guard、alias隔离、Save baseline、observer failure、owner-held terminal editing observation | private candidate字段名、H3类名或owner-module import被当成公共承诺 |
| TimelineEditSession普通/linked tests | 按行为逐项重写到façade | move/trim/delete/split、linked一次entry、stable IDs、conflict、精确Time、redo branch | constructor/method名、accepted bool、EditHistory/saved_cursor、旧command class identity |
| DocumentSession tests | owner fixture重写 | mutation guard、verified publication、Save failure、stale old façade取得旧owner terminal observation、close/replace顺序 | `.timeline_edit_session`、façade缓存terminal值、callback refresh、application-global single active owner |
| Coordinator/CommandState/Router tests | 直接迁移 | A/B/C fresh gate、selection/link/split preflight、typed error、post-result refresh | `EditingError`映射、`TimelineEditResult`形状、`editing_session is ...` |
| bootstrap/example/Qt tests | public cutover同批更新 | 唯一owner identity、preview refresh、纯UI intent/CommandId | standalone coordinator/session、example-only fallback |

公共导入测试直接检查代码公开面：当前29项`__all__`准确、唯一、`from movix.editing import X` identity正确，全部21个旧名称从package根不可用，且旧session/history/command/result/error owner module不可导入；私有复用的snapshot实现只允许从私有owner module被内部测试定向导入。不得解析Markdown作为oracle。API Map与阶段数量已经按当前代码完成校准；历史40/21/105只属于其有日期的准备批证据。

### 13.9 未决项、风险与推荐裁决

`REVIEW-NPE-D1-002`接受并冻结以下AUTH-NPE-D1-001裁决：`ProjectSession`是唯一owner；`ProjectEditSession`是无独立状态且无公开constructor的能力façade；只公开typed intent/result/error与最小history observation；关闭/替换后由旧ProjectSession owner保留不可推进的terminal observation并保证result observation非空，façade不缓存；raw transaction/change/entry保持私有；Timeline coordinator只翻译intent；graph/settings共用一次execute/commit/history；Save只刷新baseline/path/session projection而不推进Project revision；最终以无双路线、无fallback的原子breaking cutover替换全部21个旧editing公共名。

以下事项在设计时是后继交接项；当前Model/JSON/ProjectSession/public editing、文档与API Map校准均已经实现，表中按当前结果区分已完成交接与仍属后继的领域工作：

| 事项 | 当前owner / 状态 | 仍阻塞什么 | 结论 |
| --- | --- | --- | --- |
| 目标Core Project/Timeline/Editor、Sequence装配、legacy多Timeline政策、v0.4与唯一snapshot | [Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)；当前已实现并用于产品 | 无Model/history实现阻塞 | 当前公共模型/schema/writer已切换；v0.1–v0.3只作历史回看 |
| Workspace按`tab_id/session_id`取得exact ProjectSession、owner-internal factory及完整lifecycle state | [Workspace Lifecycle §12.5](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#125-projectsession-lifecycle边界auth-ps-d1-001)；当前已实现 | Workspace详细Contract状态已经同步 | `ProjectSession`无公开constructor，exact getter与真实调用方使用同一owner |
| `movix.core`与`movix.app`最终公共名称和准确数量 | 当前代码`__all__`为oracle；API Map已经校准为58/154 | API Map与公共导入验证已经完成 | 本Contract只确认editing为29，不复制其他包名称清单 |
| Media、Import、Add/Insert/Overwrite与AI Accept的后继typed intent/change family | 各领域Contract | Media Import已进入统一history；其余能力按各自Contract接入 | 增加窄typed intent/builder；不开放raw transaction万能入口 |

上述AUTH/REVIEW编号继续说明各准备批当时的授权链；当前公共切换来自累计NPE-CUT，而不是任一private批次自动越权。现有公共取得路径不暴露Legacy candidate，也没有提前启用或并存的旧路线。

## 14. API、类与测试向量迁移结果（当前公共面；历史批次注明日期）

### 14.1 `movix.editing`已退役的21项公共名称

| 原名称/能力族 | 当前结论 | 已保留的语义与删除结果 |
| --- | --- | --- |
| `TimelineEditSession` | 已直接退役 | 没有H3-backed模式或旧方法族；公开导出、实现与真实调用方均已删除 |
| `EditHistory` | 已由`ProjectHistoryObservation`和唯一ProjectSession拥有的owner-internal Project history state替代 | 旧类已删除；没有compatibility view、独立entries/cursor或local saved cursor |
| `HistoryEntry`、`EditCommand` | 已由owner-internal Project entry/closed change直接替代 | 旧公开类已删除；内部表示不是开放跨领域union |
| `MoveClipCommand`、`TrimClipStartCommand`、`TrimClipEndCommand` | 旧类已删除；before/after语义和测试已迁入`TimelineGraphChange`路径 | 当前不保留旧构造器或result映射 |
| `DeleteClipCommand`、`SplitClipCommand` | 旧类已删除；完整Clip snapshot、稳定right ID和冲突语义由原生Project transaction测试覆盖 | 不经旧session |
| `MoveLinkedAVCommand`、`TrimLinkedAVStartCommand`、`TrimLinkedAVEndCommand` | 旧类已删除；单一composite graph change语义已迁入新入口 | 一次动作一个entry、exact pair与Time直接由新入口验证 |
| `DeleteLinkedAVCommand`、`SplitLinkedAVCommand` | 旧类已删除；link+两Clip snapshot、稳定IDs与strict merge语义已迁移 | 没有剩余直接使用者或旧command owner |
| `ClipEditState` | 旧公开名称已删除 | 不作为跨领域Project snapshot，也不因旧API兼容保留 |
| `ClipSnapshot`、`PlacedClipSnapshot`、`AVClipLinkSnapshot`、`LinkedAVSnapshot` | 仅作为受控graph snapshot primitive私有保留；已退出package公共面 | platform-free、deep immutable、exact identity；不扩成整个Project快照，也没有旧公共导入alias |
| `EditingError` | 已由`ProjectEditingError`直接替代 | 调用方使用typed Project error；没有compatibility映射层 |
| `EditSessionResult` | 已由typed `ProjectEditResult`直接替代 | 调用方直接区分COMMITTED/NO_OP/CANCELLED/REJECTED，不再以accepted bool承载 |

### 14.2 app/session迁移结果

| 原API/类 | 当前结论 | 保留/迁移结果 |
| --- | --- | --- |
| `DocumentSession` | 已由per-tab ProjectSession组合替代并删除 | mutation guard、完整snapshot dirty、save失败原子性、session stale语义已迁入新owner |
| `DocumentState.project_revision/is_dirty` | 旧类已删除，语义已迁入per-tab ProjectSession observation | Project revision按本契约成功Project事务推进；dirty继续完整snapshot比较；Save后的投影刷新使用accepted session/tab revision而非伪增Project revision |
| `timeline_edit_session` | 调用方已改取原生Project editing capability并删除 | 没有兼容访问器或新旧editing双owner |
| `guard_persistent_mutation()` | 旧helper名称已删除，前置门禁语义由ProjectSession直接拥有 | 门禁必须先于Project/history读取或改变执行 |
| `refresh_project_state()` | 旧helper名称已删除；统一commit直接发布snapshot/dirty | 正常事务不靠外部事后观察猜测是否变化 |
| `ProjectSnapshot/create_project_snapshot()` | 已删除旧算法并直接消费Core唯一`ProjectSemanticSnapshot` | baseline覆盖Sequence/ProgramSettings与graph；没有app第二算法 |
| `movix.editing._project_semantics.ProjectSemanticSnapshot/project_semantic_snapshot()` | PS-I1已把H1–H3/NPE private候选迁到target Project，全部调用点直接消费Core唯一v0.4 `ProjectSemanticSnapshot`并删除该模块/名称 | 不保留第二套字段选择、排序、序列化或hash算法；旧H3测试向量已迁到新app owner/Core snapshot fixture |
| `TimelineEditCoordinator` | 已重写为原生Project intent提交者 | 不包装`TimelineEditSession`；undo/redo直接进入Project-wide owner |
| `TimelineEditResult` | 已删除；调用方使用typed Project结果 | no-op、stale、conflict信息没有丢失，也没有旧结果兼容映射 |

### 14.3 可直接迁入新模型的语义与测试向量

- cursor初值、can undo/redo、成功回放、undo后新edit截断redo。
- no-op accepted但不record、不截断redo的行为；目标结果升级为显式`NO_OP`。
- saved branch失效的局部history证据；完整dirty改由Project snapshot断言。
- Clip/linked A/V participating state conflict、unrelated collision导致Core拒绝和失败原子性。
- delete/split完整snapshot、right ID稳定、linked pair一次entry、exact 30000/1001 + 48 kHz逻辑Time。
- persistent mutation guard先于Core/history、旧Project Session或旧command origin稳定stale。
- Timeline edit/undo/redo刷新完整snapshot和Project revision；非historymutation也能被dirty发现的迁移期证据。
- Save成功才推进baseline，Project revision不变但相关session/tab/workspace observation刷新；Save/Save As失败保留Project/history/baseline/path/revisions/files。

必须删除或改写的旧断言：`TimelineEditSession.is_dirty == document dirty`、`saved_cursor`是clean真相、一个Timeline history代表完整Project、Open自动main Timeline是目标mutation scope，以及旧公开类/方法/result形状必须保持。

## 15. 未来纯Python契约测试矩阵（Media旧向量已历史化）

本节第17–19项的Media baseline/Accept向量只保留为历史设计审计，不是当前Product路径或测试oracle；当前Media admission唯一规则见[Expected Media Baseline §18](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)与[Program Consumer Preflight §19](../program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md)。

1. 每个Project Session只有一个原子published editing state；Project、entries/cursor、Project revision、current snapshot、baseline与dirty来自同一次观察，A/B标签完全隔离。
2. Sequence唯一、排他graph owner和ProgramSettings合法性由Model fixture先证明。
3. edit rate只从exact Project的ProgramSettings读取和修改；目标Timeline没有字段、参数、property、缓存或派生投影，TimelineEditor每次校验都从candidate Project重新取得rate。
4. Timeline move -> Canvas修改 -> trim -> edit rate修改交错execute，Undo按严格反序，Redo按原序；每步只有一个统一entry。
5. Undo两项后成功新transaction截断redo；no-op/失败/stale不截断。
6. linked A/V move、Add多Clip/link、ProgramSettings多字段各自形成一个composite entry；所有change进入同一未发布candidate后统一验证，不出现中间published Project或entry。
7. composite任一change非法，published editing state identity、完整Project、entries、cursor、branch、snapshot、baseline、dirty和Project revision不变。
8. execute no-op返回`NO_OP`且保留redo；重复Canvas和drag回原位覆盖。
9. execute/undo/redo分别注入Core/Model失败，证明published editing state及Project revision不变；再由test owner注入外层command/Project Session error projection，证明详细error变化推进session revision、tab-owned投影变化时才推进tab revision，且不形成Project/history副作用；`workspace_revision`只在Workspace-owned observation实际变化时推进。
10. session/base state/project/sequence/graph/revision各自mismatch均stale；PreparedProjectCommit跨session、base已被execute或Save替换、或成功后重复应用均无副作用，exact identity错误不按main/current重定向。
11. history参与状态被旁路修改时undo/redo返回conflict；cursor和branch不动。
12. 每次成功execute/undo/redo Project revision恰好+1并刷新对应session/tab observation；no-op/失败/cancel/stale/conflict不推进Project revision，外层result/error observation的revision另按其owner Contract断言。
13. Save不追加entry、不移动cursor、不截断redo且Project revision不变；更新exact完整baseline后clean，并推进accepted Workspace Contract要求的session/tab/workspace相关revision。
14. Save后Undo到另一内容dirty、回baseline clean、继续Undo再次dirty、Redo回baseline再次clean。
15. Reopen是fresh session、空history、cursor 0、revision 0、正常规范Project clean；history不进JSON。
16. 非history迁移期mutation使完整snapshot dirty；目标composition扫描证明没有legacy cursor、旧session或其他合法旁路。
17. 历史Media向量（非当前规范）：旧“接受当前媒体”成功一个entry且只改expected baseline；Undo回接受前，Redo回exact recorded baseline且probe/read调用数为0。
18. 历史Media向量（非当前规范）：外部媒体变化后Redo旧accepted baseline，正常比较为changed，不把当前磁盘重新接受。
19. 历史Media向量（非当前规范）：接受媒体失败/取消/stale保持published editing state、Project/baseline/history/dirty、Project revision、Clip与Media任务领域状态不变；外层command error/result observation仍按其owner Contract处理。
20. manual -> AI Accept -> manual交错共享顺序；AI entry Undo/Redo不调用model/provider/network。
21. AI stale/Reject/候选Preview不建立entry；每次Accept All/Partial Accept成功各一entry。
22. transaction/entry递归检查不含QWidget/QObject/PyAV container/frame、worker/future/thread、文件句柄或可执行closure。
23. import dependency扫描证明`movix.editing`只依赖`movix.core`和标准库；core/editing无Qt/PyAV反向依赖。
24. 旧Core/editing/DocumentSession测试只按可直接符合新owner的语义迁移到原生Project API；不得为了让旧测试原样通过而增加compatibility adapter。当前公共导入测试验证新的`__all__`与调用方导入面，API Map已经按该代码事实完成校准。
25. canonical entry target顺序与test-only closed family声明的依赖应用顺序故意相反，仍按依赖语义得到正确candidate；证明通用ID排序不驱动应用。
26. commit成功后注入observer/View/invalidation发送失败，execute仍返回`COMMITTED`、state保持已提交且后续fresh observe可见；不回滚、不伪报失败。
27. `ProjectEditSession`及全部真实调用方只能观察/委托同一个published state；实例、引用、导入与mutation扫描证明产品路径不存在旧Timeline owner或第二份可独立推进的Project、entries、cursor。
28. H3 Save成功模拟中Project revision保持不变而session/tab及必要workspace revision推进，command projection与dirty标题刷新；不因只缓存Project revision而stale，也不要求application `workspace_revision`在没有Workspace-owned变化时推进。
29. H3 Save失败模拟只证明prepublication拒绝或明确`NOT_PUBLISHED`时Project、history、baseline、path、Project revision和可靠文件状态不变；PUBLISHED后矛盾/OUTCOME_UNKNOWN进入invariant测试。ProjectSession error变化推进session revision，tab revision只在tab-owned投影变化时推进，`workspace_revision`取决于Workspace-owned observation。
30. active owner因expected session correlation错误返回`SESSION_STALE`时携带该owner的fresh current observation；同一owner暂时关闭mutation gate时返回`SESSION_NOT_EDITABLE`及current observation，Project/history层均不变。
31. Close、Reopen替换和tab移除分别证明：旧owner在terminal publication前固化最后observation；旧façade的`observe/execute/undo/redo`都通过owner port取得同一个terminal observation，mutation结果为`REJECTED + SESSION_STALE`且`observation`非None；new/current ProjectSession observation绝不泄漏给旧façade。
32. 结构/alias检查证明façade没有Project、history、cursor、revision、baseline、dirty或terminal observation字段/cache；terminal projection只由旧ProjectSession owner保留且不可推进，释放全部旧façade/continuation后可随owner回收，不形成第二state container。

## 16. 建议首批代码拆分与停止线（历史实施记录）

下表记录已接受的H1–H3以及`DEC-PROJECT-EDIT-001`修订后的后继门。截至2026-07-28，H1–H3私有实现均已通过战略审核，H3最终由REVIEW-H3-002接受；原H4 compatibility adapter已撤回且不再是候选：

| 代码批 | 范围 | 独立验收 | 明确停止线 |
| --- | --- | --- | --- |
| H1 history value foundation | private Project entry/result/error、PreparedProjectCommit及closed Timeline/Settings change | cursor/branch/no-op/纯数据/single-use correlation/依赖测试 | 不建立published owner，不改当前`__all__`、TimelineEditSession、DocumentSession |
| H2 candidate transaction engine | execute/undo/redo/composite纯准备完整next state | interleaved settings/Timeline、canonical表示与依赖应用分离、失败/stale/conflict矩阵 | 不修改任何published state，不接Media/AI/Qt/Workspace/Save |
| H3 per-tab Project Session test seam | private session拥有单一原子published editing state与commit gate，并模拟accepted revision handoff | base-state/single-use gate、Project revision、execute/undo/redo失败与外层error projection分层、Save成功/失败revision刷新、observer失败、Reopen空history、多session隔离 | 不做真实storage/JSON；不替换当前DocumentSession，不重新定义或直接推进Workspace revision |
| NPE-D1 design（本次草案） | 冻结§5.3与§13.2–§13.9的façade、结果、前置、迁移、删除和后继阻塞政策 | Product/Architecture/ADR/Contract交叉审核；无文档冲突 | 只改既有设计文档；不改Python、测试、schema、API Map或调用方 |
| NPE-I1 private native foundation | owner-module-only DTO/Protocol implementation、intent builder到H2 internal transaction、graph/settings交错execute | 新签名shape、typed矩阵、无Legacy类型泄漏、无第二state、focused纯Python测试 | 前置为NPE-D1接受；不公开、不接app/JSON/storage/Qt/example，保持40/21/105 |
| PJM-D1 target Project / JSON / snapshot设计（Accepted） | Product与[Project JSON v0.3 Contract](../formats/PROJECT_JSON_V0_3.md)已同步目标映射、settings与legacy政策 | `REVIEW-PJM-D1-001`至`-004`均为Changes Required；`REVIEW-PJM-D1-005`已接受 | 接受不授权PJM-I1；不改当前Core、schema实现、NPE、调用方或API Map |
| PJM-I1 private target Project + JSON Migration foundation（已由REVIEW-PJM-I1-002接受） | 只在private owner实现目标Project、`_TargetTimeline`/`_TargetTimelineEditor`、显式迁移、v0.3 reader/writer与Core唯一snapshot | 聚焦87 passed；Core 382、editing 191、compiler 11 passed；保存校验失败不改变已有文件，ProgramSettings唯一rate消费、规范round trip、无损/阻塞与完整snapshot均有证据 | 当前公开Timeline/Editor不变，不公开、不加app产品测试、不接真实Save/Open，保持v0.2唯一产品事实 |
| PS-D1 ProjectSession / Workspace lifecycle设计（AUTH-PS-D1-001已由REVIEW-PS-D1-003接受） | 冻结owner-internal factory、New/Open/legacy continuation、exact session getter、Workspace lifecycle result、ProjectSession state/observation/error、prepared publication、Save/Close及revision handoff | 与Accepted Workspace Contract及PJM结果一致；New显式提供Sequence/Timeline名称；Close两类PENDING互斥；continuation不依赖全局Workspace revision；无Legacy constructor、current重定向、双snapshot、双path commit或workspace_commands反向依赖 | 设计已接受但未实施、未公开；不改Python、测试、schema、API Map、README或产品入口；不自动授权PS-I1 |
| PS-I1 private ProjectSession lifecycle owner test seam | `AUTH-PS-I1-001`已由`REVIEW-PS-I1-002`接受 | PreparedProjectCommit携带Core snapshot并在commit重验；active operation拒绝不替换state；factory严格执行来源矩阵；PJM/NPE/H1–H3/PS联合聚焦220项通过 | 不做真实I/O、Workspace/Router/Qt/composition接线，不公开API，保持40/21/105与v0.2 writer不变；后继NPE-P1已独立授权实施并待审核 |
| NPE-P1 test-only internal caller preparation（`AUTH-NPE-P1-001`已由`REVIEW-NPE-P1-002`接受） | 未导出`movix.app._project_session_caller`由测试显式装配exact ProjectSession/ProjectEditSession；private Router、command-state、coordinator、provider、bundle、内存publication seam及isolated test-only Qt-side adapter/harness协作不依赖legacy Timeline mutation | A/B隔离、move/trim/delete/split/settings/undo/redo、graph+settings单entry、同轮observation、Save/Close/stale/typed correlation、terminal旧façade，以及Qt侧捕获A后模拟current切B仍作用A、过期A correlation typed拒绝且不重定向B、结果与correlation不丢失均有聚焦证据 | 未改产品registration/bootstrap/composition/QMainWindow/menu/toolbar/shortcut/example或真实`movix.ui.qt`；真实产品Qt接线留到NPE-CUT；无runtime selector、feature flag、产品可达新路线、双factory或失败回退旧owner；`REVIEW-NPE-P1-001`为Changes Required，返修由`REVIEW-NPE-P1-002`接受 |
| NPE-CUT atomic public cutover + legacy removal（已完成；已提交，尚未合并/发布） | Core Project/Timeline/Editor、v0.4常量/writer/snapshot、Sequence/settings/ProjectSession、Compiler/app/全部真实调用方与editing 18进/21退均已切换；当时不含`RenameTrackEdit` | `21c54e4`记录该18项公共面、公共导入、legacy owner删除、API Map/详细Contract/PROJECT_CONTEXT同步和既有全量回归的历史证据 | 结果已提交为`21c54e4`；`integration/expected-media-v04`尚未合并或发布；当前无alias、fallback、双writer、双Project/Editor、兼容constructor或分标签混用；未夹带Program Semantic Evaluation |
| 007C1 Track Rename follow-up（实施与战略复审已完成） | 在`21c54e4`的18项公共闭集上新增`RenameTrackEdit`第19项，并闭合Track-only `TimelineGraphChange`形状 | 007C1代码、公共导入、Core/editing/ProjectSession/Coordinator/Save/Reopen测试验证第19项；该批不回溯修改`21c54e4`历史内容 | 007C1不是`21c54e4`的一部分；不得把第19项或其测试状态归入原始NPE-CUT；已完成独立战略复审并具备独立Git提交边界 |
| NPE-POST documentation/release audit | 只校准实际API数量、Package API Map、release note和历史文档状态 | 代码`__all__`为oracle，文档索引/上下文与已完成证据一致 | 不补行为、不恢复legacy；若发现漏迁移回到CUT bugfix而非文档掩盖 |

M1–M3、H1–H3及后继private批次按各自时间点审核接受；它们不曾自动授权公共切换。累计NPE-CUT现已按独立授权完成Project JSON、真实Save/Open、Workspace/per-tab composition、Router、Qt、Compiler、原生API调用方迁移和旧代码删除；这不追溯改变下列历史证据。Media/AI新change family、Program Semantic Evaluation及其Runtime/consumer演进仍须独立Contract与授权。

2026-07-28验收证据：H1已在`movix.editing`私有模块完成Project mutation/entry/result/error、合法history state、纯branch/no-op规范化、closed Timeline/ProgramSettings change、canonical表示与独立领域应用顺序，以及不含commit owner的prepared correlation/single-use identity数据。有序输入门禁与`ProjectEditingError.from_details()`非有限details校验作为额外私有hardening保留，不是新增Accepted Contract要求，也不改变通用snapshot语义。聚焦M1/H1测试共71 passed，`tests/core`与`tests/editing`组合367 passed，Project JSON + Compiler回归23 passed，全量2267 passed、0 skipped；当前公共API仍为`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且各自唯一，`TimelineEditSession`、`DocumentSession`和产品路径未修改。REVIEW-MH-003只接受该私有foundation；H2与H3随后分别经独立授权和审核接受，原H4路线后来由`DEC-PROJECT-EDIT-001`撤回。

2026-07-28 H2实施与审核证据：AUTH-H2-001范围内新增`movix.editing`私有candidate transaction engine，纯准备execute/undo/redo并扩展`PreparedProjectCommit`携带完整隔离`next_candidate`。execute/redo使用记录的领域application order，undo使用严格逆序；canonical representation与application order分离；Timeline graph回放按link/Clip依赖闭包构造，ProgramSettings严格消费M3 mutation seam，最终统一执行完整Model/Core校验。stale、mutation/history conflict、no-op和Core cause均为typed结果；任一失败不返回部分candidate，也不改变输入candidate/history/revision。M1–M3/H1/H2聚焦124 passed、`tests/core` 330 passed、`tests/editing` 90 passed、Project JSON + Compiler回归23 passed、全量2320 passed且0 skipped；公共API仍为40/21/105且唯一，现有TimelineEditSession、DocumentSession、Project JSON、Compiler、Product/Architecture/ADR和产品路径未修改。**REVIEW-H2-001已于2026-07-28接受该受限私有实现；该裁决本身不表示published owner、真实commit、公共API或用户产品能力。H3后来经独立AUTH-H3-001与REVIEW-H3-002接受；原H4 compatibility路线后来撤回。**

2026-07-28 H3实施与审核证据：AUTH-H3-001范围内新增私有`ProjectSession` owner与完整领域`ProjectSemanticSnapshot`，组合H2 prepare execute/undo/redo并拥有单一原子published editing state。初始化、prepare publication与observation均使用Core领域隔离复制且不经过Project JSON。REVIEW-H3-001是修复前的`Changes Required`裁决：其指出的final guard顺序随后改为两阶段，任何candidate clone/snapshot前先在锁内对同一current state执行无副作用preliminary exact guard，锁外完成可能失败的candidate隔离与immutable snapshot构造，再回锁重复完整final guard；final guard、single-use消费及一次published state引用替换仍在同一临界区，通知只在离开临界区后best-effort执行。成功Save模拟同样先拒绝明显stale、锁外隔离、回锁复核exact captured state后替换；Reopen建立fresh session、空history、revision 0和clean baseline。完整snapshot、saved baseline与dirty从同一published state观察，初始化、prepare、commit与observation保持可写alias隔离，多个session完全隔离。故障注入证明跨session、旧base、Save后旧base、已消费/取消和各identity错误均在clone/snapshot前返回typed结果，锁外隔离期间base被替换仍由第二次final guard拒绝，live prepared隔离失败保持`transaction_failed`且不消费prepare。M1–M3/H1–H3聚焦175 passed，`tests/core + tests/editing` 471 passed，Project JSON + Compiler回归23 passed，全量2371 passed且0 skipped；公共API保持`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且均唯一。**修复后的受限私有H3实现已由REVIEW-H3-002于2026-07-28通过战略审核；最终接受裁决是REVIEW-H3-002，不是REVIEW-H3-001。H3仍不是公共API、真实持久化或用户产品能力。** H3没有完成原生公共`ProjectEditSession` API、DocumentSession/Router/composition直接迁移、真实Save/Open/storage/path registry、Project JSON Migration、Workspace owner及真实revision推进、Compiler、Program Semantic Evaluation、Runtime、Monitoring、Qt或产品接线。Architecture、ADR、本Contract与REVIEW-H3-002不自动授权这些后继子批次。

2026-07-29 NPE-I1实施及`REVIEW-NPE-I1-001`、`REVIEW-NPE-I1-002`、`REVIEW-NPE-I1-003`返修证据：`AUTH-NPE-I1-001`在`movix.editing.project_session`、`project_edits`、`project_result`与`project_history`实现未公开的准确DTO/enum/Protocol形状；bound façade只保存唯一owner port引用，H3 private owner稳定持有同一façade identity。第一次返修后的H3 owner另提供只含exact published identity、revision与immutable history的轻量内部投影；observe、identity属性及execute/undo/redo stale门禁均不克隆candidate或执行semantic snapshot，只有相关性门禁全部通过后才克隆base candidate。第二次返修把该门禁捕获的private `state_id`继续传入H3 exact-state-bound execute/undo/redo入口；这些入口只在锁内捕获同一immutable published state引用，锁外完成H2 prepare、clone、builder与snapshot工作，并让`PreparedProjectCommit.base_state_id`及现有preliminary/final commit guard始终绑定该exact state。façade不再于transaction构造后调用会重新选择current state的通用execute/undo/redo。第三次返修把轻量观察中已知的相邻history entry `transaction_id`作为单次调用correlation传入exact-state undo/redo拒绝链，并在公开结果投影保留该fallback；它不缓存history metadata或增加状态，无相邻entry时`NOTHING_TO_UNDO/REDO`仍允许`transaction_id=None`。故障注入覆盖同时阻断H3与intent builder clone时wrong session/project/target/revision及stale undo/redo仍返回携带当前owner observation的typed结果且clone调用为0；builder完成后Save、undo/redo轻量门禁后Save及H2 prepare期间Save均返回`PROJECT_STALE`且不改变Project内容、history、cursor或Project revision；undo/redo在门禁后Save、H2 prepare期间Save、final commit guard拒绝及初始expected stale时均保留请求开始已知的相邻transaction correlation；H2 prepare注入能成功执行Save也证明owner锁未覆盖整个失败工作；无竞态execute/undo/redo仍正常提交。move/trim/delete/split在隔离candidate中直接调用Core graph primitive并从当前candidate重建exact before/after与linked closure；完整ProgramSettings replace复用M3；同一request的graph/settings归一为同一H2 transaction、一次commit和一个entry。第三次返修后聚焦NPE测试50 passed，M1–M3/H1–H3/NPE-I1联合聚焦最近一次219 passed，`tests/core + tests/editing` 521 passed，Project JSON + Compiler回归23 passed；非UI回归最近一次在排除一个HEAD已有文档一致性失败后1947 passed、1 deselected，`tests/ui`整体运行467 passed，0 skipped。公共API保持40/21/105且全部包`__all__`唯一、包根可导入，private `state_id`未进入计划公共DTO，NPE名称未进入任何package `__all__`或API Map，writer仍为`movix.project.v0.2`且不含Sequence/ProgramSettings。该实现仍是private foundation，未接app/DocumentSession/Router/bootstrap/composition/Qt/example/storage/Save/Open，未修改或包装legacy `TimelineEditSession`/`EditHistory`，也没有产品可达的新旧选择路线。`REVIEW-NPE-I1-004`已接受该受限实现；接受基线为`ace415e`，实现主体由`2f46772`引入。该接受不推进PJM、PS、NPE-P1、NPE-CUT与其余后继门。

2026-07-30 `AUTH-NPE-P1-001`实施与返修证据：新增未导出、未注册的`movix.app._project_session_caller`及纯Python聚焦测试，只由测试显式装配exact A/B tab/session bundle。private Router、command-state、provider、timeline coordinator和内存publication seam均委托bundle内同一个ProjectSession及其stable façade；bundle/lifecycle/storage不保存可独立推进的Project、history、baseline、dirty或revision。初版聚焦NPE-P1为11 passed；PJM-I1相关117、NPE-I1 5、PS-I1 38 passed；`tests/core + tests/editing + tests/app`为1762 passed并仅命中已声明的D2b2d3文档索引基线失败；全量为2426 passed加同一已知失败，排除该用例后2426 passed、1 deselected。`REVIEW-NPE-P1-001`裁决为**Changes Required**：初版错误地把Qt整体延期到NPE-CUT，缺少本Contract明确要求的isolated harness Qt adapter协作。返修在聚焦测试内新增产品不可达、只持有现有private Router引用的Qt-side adapter/harness；它原样转交带explicit `tab_id + session_id`的immutable invocation，不保存Project、history、baseline、dirty、revision、observation或current。新增测试证明捕获A调用后模拟current切换B仍只提交A，过期A correlation返回typed `SESSION_STALE`且A/B均不变，`ProjectEditResult`/`ProjectSessionOperationResult`与transaction/operation correlation保持。返修后NPE-P1聚焦14 passed；PJM-I1/NPE-I1/PS-I1/NPE-P1联合聚焦174 passed；`tests/app + tests/ui`为1754 passed加已声明的D2b2d3文档索引基线失败，排除该用例后1754 passed、1 deselected。`git diff --check`、新增文件尾随空白检查和`compileall`通过；产品/bootstrap/composition/Qt/UI/examples/package入口命中为0，private caller内selector/flag/fallback/factory registry/compatibility adapter/legacy owner/current tab-session重解析命中为0。公共API保持40/21/105且唯一、包根可导入，当前schema/writer仍为v0.2。真实bootstrap/composition/QMainWindow/menu/toolbar/shortcut/example及`movix.ui.qt`未修改并留到NPE-CUT，因此本返修无需PySide6 offscreen窗口或人工产品验收。`REVIEW-NPE-P1-002`独立复跑NPE-P1为14 passed、相关联合测试107 passed，确认唯一阻塞已解除且无新增阻塞，故接受`AUTH-NPE-P1-001`；该接受不授权NPE-CUT。

## 17. 风险、已接受范围与下一战略门

- domain snapshot过细会漏掉依赖，过粗会退化成高内存全Project快照；首批closed family必须以故障注入证明闭包完整。
- 把canonical target排序误作应用顺序会破坏跨对象/跨领域依赖；entry确定性与candidate application必须使用分离的测试oracle。
- candidate Project构造可能在大工程上昂贵；在没有性能证据前不得以in-place补偿换取速度。
- 原生`ProjectEditSession`若另存Project/history，或真实调用方仍可到达旧`TimelineEditSession`/`EditHistory`，都会形成第二个published owner或合法旁路；state identity、实例、引用、导入与composition扫描必须作为硬验收。
- PreparedProjectCommit若不绑定base state与single-use接受域，迟到或重复提交会覆盖更新；最终guard必须与原子替换属于同一Project Session owner临界区。
- commit后observer异常若穿透为领域失败，调用方可能重试已提交transaction；通知必须位于commit之后并与command结果隔离。
- 当前app与editing都直接消费Core唯一`ProjectSemanticSnapshot`；旧app snapshot算法已删除。后继修改仍须防止第二套字段覆盖、规范化或baseline比较回流。
- Media/AI后继可能需要新的closed change family；不得为省事引入开放mapping、任意callable或可I/O的command。
- 只比较Project revision会漏掉Save后的baseline/dirty/path投影变化；H3必须消费accepted session/tab/workspace revision交接而不篡改其owner规则。
- 把“Project/history失败无副作用”误写成“所有外层revision不变”会压制真实错误观察；反向让History直接推进Workspace revision又会越权。H3必须分别断言内层不变和外层owner条件推进。
- Project revision从每个新per-tab session的0开始；当前调用方始终携带session identity，后继也不能比较裸revision或改投current tab。

2026-07-27至2026-07-30的Accepted设计与private实施审核链继续作为历史真实来源；`DEC-PROJECT-EDIT-001`撤回compatibility adapter并选择直接迁移的决定已经在当前代码实现。累计NPE-CUT已完成原生Project editing公共面、真实调用方切换与旧owner删除，结果已提交为`21c54e4`；`integration/expected-media-v04`尚未合并或发布。Program Semantic Evaluation仍是独立后继门，不因本次状态同步而完成。

## 18. 复合 Clip / Element 运行时的原子编辑与分离（`OPEN-087`，技术契约已收口）

本节把 [Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 的模型收口为 `movix.editing` 的公开 operation、事务与回放语义。状态：**已实现并接线**。多视频 Element 合法性见 [Core §15.11 待决项 P1](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)。旧 `MediaClip`/`TextClip` + `AVClipLink` 为目标的所有 operation 已在本切换中删除，不存在并行 operation 或兼容入口。

### 18.1 operation 变化

| 现有名称 | 目标 |
| --- | --- |
| `UnlinkAVClipsEdit` | **删除**，由 `DetachClipElementsEdit` 取代 |
| `SplitClipEdit` | 保留，对 Element 容器分割（§15.6） |
| `SetClipMuteEdit` | 由 `SetElementMuteEdit` 取代，作用于音频 Element |
| `SetMainVideoTrackEdit` | 由 `SetMainMediaTrackEdit` 取代，作用于 Media Track；非空且不同于当前主轨时，将目标轨全部 Clip 按原开始时间排序，从精确 0 累加容器时长，无 gap 排列；身份与图变更同属一个 `TimelineChange` / history entry。Clip/Element identity、时长与源映射保持，其他轨内容不变；需移动 locked 内容则整体拒绝。清除身份不移动内容，同值为 NO_OP。取代 §14 旧身份-only 行为；正式 Qt 入口须按 `TE-REQ-096` 先确认 |
| `PlaceClipsEdit` / `InsertClipsEdit` / `OverwriteClipsEdit` / `AppendClipsEdit` | 保留名称，payload 从 “一组 Clip + companion 轨” 改为 “一个 Clip + 其全部 Element + 单目标 Media/Subtitle 轨” |
| `MoveClipEdit` / `MoveClipsEdit` / `TrimClipStartEdit` / `TrimClipEndEdit` / `RippleTrimClip*Edit` / `RollTrimEdit` / `SlipClipEdit` / `SlideClipEdit` / `DeleteClipEdit` | 保留名称与语义，实现改按 Clip 容器读写、按 Element 重算局部/源范围 |

新增：

- `DetachClipElementsEdit`：唯一分离 operation。payload 是 `(target Track/Clip identity, element_ids: tuple[EntityId, ...] | None)`，`None` 表示全部分离（`Detach All`），显式元组表示部分分离且必须按 `elements` 稳定顺序给出的非空子集。
- `SetElementMuteEdit`：设置单个音频 Element 的 `muted`。对视频/字幕 Element 结构化拒绝。
- `SetClipTransformEdit`：设置含视频 Element 的 Clip 的整组 Core `ClipTransform`（position/scale/rotation）。payload 使用 Core 单位（正方形显示像素 / 等比 / 顺时针角度），不得从视图像素、窗口 zoom、DPI 或编辑框坐标推断；目标必须显式 `(tab, sequence, clip_id)`，不能以“当前 selection”代替。
- `SetClipOpacityEdit`：只设置同一 Clip 的 `opacity`，不改变 blend mode。
- `SetClipBlendModeEdit`：只设置同一 Clip 的 closed `blend_mode`（`normal`/`multiply`/`screen`/`overlay`），保留 Transform、Opacity、animation 与 effect stack；未知 token、无视频 Element、locked Track 或 stale 结构化拒绝且零副作用；相同值为 unchanged。

- `AddClipEffectEdit` / `SetClipEffectParamsEdit`, `SetClipEffectRangeEdit` / `SetClipEffectEnabledEdit` / `MoveClipEffectEdit` / `SetClipEffectMaskEdit` / `RemoveClipEffectMaskEdit` / `RemoveClipEffectEdit`：按稳定 `effect_id` 修改同一 Clip 的 Clip-owned 有序 effect stack 与静态 mask。参数、mask 与 enabled 值在 operation 构造时已由 Core 校验；目标必须显式 `clip_id`，无视频 Element、locked Track、未知 effect、crop 带 mask 或非法值结构化拒绝且零副作用。Reset 由 app 提交对应默认值，no-op 返回 unchanged；Delete Effect 与关联 mask 是同一 atom operation，Undo 逐值恢复两者。详见 [Effects / Compositing Contract §3.6/§5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。
- `AddClipKeyframeEdit` / `UpdateClipKeyframeEdit` / `MoveClipKeyframeEdit` / `SetClipKeyframeInterpolationEdit` / `RemoveClipKeyframeEdit` / `ResetClipCompositingEdit`：按稳定 `keyframe_id` 与 closed `parameter` 修改同一 Clip 的 `compositing.animation`。值在 operation 构造与 `ClipCompositing` 构造时已由 Core 校验，非法值/locked Track/stale/未知目标结构化拒绝且零副作用；同一参数同一 local time 不得重复（Add/Move 到已占位时间拒绝）；删除最后一个点时该点值写入静态字段；no-op 返回 unchanged。每类成功提交各形成一个统一 history 事务。详见 [Effects / Compositing Contract §3.7/§5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。

三个 Clip compositing edit 复用同一 history engine 与 `ProjectChangeSet` 家族，不新建第二 history owner；目标无视频 Element、目标轨 `locked`/`sync_locked`、非法值或 stale 结构化拒绝且零副作用；提交值与当前值逐值相同时为 **unchanged**，不产生 entry、不推进 revision、不改变 dirty。`SetClipBlendModeEdit` 与 `SetClipOpacityEdit` 互不隐式改写对方字段。详见 [Effects / Compositing Contract §5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。

不新增 `SetPrimaryElement`、element 重排或 element 增删 operation：首版的 primary 变化只来源于 §15.7 的隐式重选与 §15.8 的 Detach，element 顺序只由 Detach/Split 派生，没有任何产品入口显式重排或插入 Element。

### 18.2 Detach 事务

一次 `DetachClipElementsEdit` 在唯一 `ProjectSession` transaction 内完成：

1. 校验 request 的目标 Track/Clip/Element identity、expected revision、Track `locked` 与 element 子集合法性；
2. 计算剩余容器、拆出结果、`primary_element_id` 重选与结果顺序（§15.8）；
3. 由 app 提供的放置计划决定源轨保留、需要为剩余容器迁出的兼容轨、以及每个拆出结果的新兼容轨与插入顺序；editing 只消费该计划并校验其可表达性，不在 Core/editing 内硬编码 UI 新轨搜索策略；
4. 构造完整候选 Timeline（含新增 Track 与位置），一次替换并发布；
5. 成功只产生一个 history entry、一次 revision 推进与一次 dirty 更新。

不变量：

- 源 Track 永不被本 operation 删除，即使分离后变空；`main_media_track_id` 不因 Detach 改变。
- 普通 Move 的空源轨清理（`TE-REQ-124`）与 Detach 无关，不得复用该清理路径。
- 同一 request 的元素集合必须来自同一 Clip；跨 Clip 或跨 Track 的 element_ids 结构化拒绝。
- 菜单打开后元素集合变化（元素数量/ID/顺序与 request 不符）时按陈旧 request 拒绝：不得按旧序号分离另一个元素（`TE-REQ-154`）。

### 18.3 失败、取消与 stale

Detach 与全部 Element 化 operation 继续遵守 §9：源轨 locked、Clip/Element 不存在、空结果、非法局部时间、非法媒体引用、目标不兼容、最终 collision、expected revision 不符、取消、切标签与 renderer revoke 均不发布半分离状态、不遗留孤立 Element、不遗留占位新轨。失败保留 Project、history、cursor、dirty、revision、selection 与 playhead 逐值不变。

### 18.4 selection 与结果投影

- 成功 commit 后，session 的 selection 投影到本次操作的**结果 Clip** 上：部分分离时选中原容器（保留原 Clip ID）；全部分离时选中原 primary 对应的结果（继承原 Clip ID）。不按本次新建 Track 或 pointer 位置推断选中项。
- 被分离出的其它结果保持未选中；hover/press 等 transient 状态清除。
- 分离结果之间不写入任何 group、link、轨道绑定或联动反向引用；`Undo`/`Redo` 保存的 before/after 状态不构成联动关系（`TE-REQ-149`）。

### 18.5 回放

- `Undo` 一次恢复原 Clip（含原 `elements` 顺序、`primary_element_id`、全部 `clip_range`/`source_range`/`muted`/文本）、原 Track 集合与顺序、以及被迁出/新建轨道的消失。
- `Redo` 恢复本次生成的**相同** Clip/Track/Element ID、相同元素顺序、相同 primary 与相同新轨顺序。
- Save/Reopen 保留 Track/Clip/Element ID、kind、元素顺序、primary、全部精确时间与内容属性；分离结果保存重开后完全独立。

### 18.6 其余编辑 operation 的 Element 义务

Move、Trim、Split、Slip、Slide、Delete 与全部放置/覆盖/追加 primitive 都必须以 Clip 为冲突与时间单位、以 Element 为映射单位，遵守 §15.5–§15.7；任一 operation 都不得产生零长 Element、空 `elements` 或非帧对齐的 `clip_range`。linked-only 的 `move_linked_av`/`trim_linked_av_*`/`split_linked_av`/`merge_linked_av_split`/`ripple_trim_linked_av_*`/`roll_trim_linked_av`/`slip_linked_av`/`slide_linked_av` 与对应 operation 在同一切换中删除，不保留第二路线。

### 18.7 反向检查

- `movix.editing` 公开面不含 `UnlinkAVClipsEdit`、`SetClipMuteEdit`、`SetMainVideoTrackEdit` 或任何 `*LinkedAV*` operation。
- 扫描确认无 `AVClipLink`、`av_clip_links`、`linked_groups`、`clip_groups` 引用。
- Detach 单事务、零副作用与 Undo/Redo exact identity 由聚焦 Core/editing 测试覆盖。

### 18.8 当前实现证据（同一 history owner，2026-09-19 起）

复合模型的 operation/transaction/history 已在**同一 history owner**（`movix.editing`）内实现，并已接入正式 `movix.app.project_session.ProjectSession` 的工程编辑与保存链：

- `CompositeTimelineChange` 加入 `ProjectChangeSet` closed family（`_project_history.py`），使 `ProjectMutationTransaction`/`ProjectHistoryEntry`/`ProjectHistoryState` 无需第二套 history state 即可记录复合图的 before/after。
- 既有 `_project_history_engine.prepare_project_execute/undo/redo` 原地泛化为接受 `_TargetProject | CompositeProject`，`_apply_change` 新增 `CompositeTimelineChange` 分支；复合图与 v0.4 图共用同一 prepare/replay/correlation/reject 路径。本轮曾新增的 `_composite_history_engine.py` 已删除，不存在第二套 engine。语义逐条对齐：no-op 不产生 entry、stale/correlation 结构化拒绝、失败零副作用、恰好一个 entry 与一次 revision 推进。
- `build_composite_transaction` 与全部复合 operation（`_composite_edits.py`）：放置族 `CompositeAppendEdit`/`CompositePlaceEdit`/`CompositeInsertEdit`/`CompositeOverwriteEdit`、`CompositeDetachEdit`，以及时间编辑族 `CompositeMoveEdit`/`CompositeTrimStartEdit`/`CompositeTrimEndEdit`/`CompositeSlipEdit`/`CompositeSlideEdit`/`CompositeSplitEdit`/`CompositeDeleteEdit`，均复用 Core 元素代数和 `_composite_operations` 候选，返回单事务。
- 本轮曾新增的 `_composite_session.py` 与 `movix.app.composite_placement_execution` 已删除：Project/history/saved baseline/dirty/revision 由**既有 app `ProjectSession`**（`movix.app.project_session`）唯一拥有；该 session 现同时承载复合 Project（`_clone_project`/`_project_snapshot` 分派），editing 只承担 operation/transaction/history。
- 正式产品链：`timeline_editing.TimelineEditCoordinator` 新增 `place_composite_plan`/`move_composite_clip`/`detach_composite_clip`，`project_edits._build_project_mutation_transaction` 对 composite 候选/复合 operation 走 `build_composite_transaction_for_operations`（多 operation 单事务）。`ProjectStorage` 对 composite 使用 v0.5 round-trip。

已通过聚焦测试：引擎层 `tests/editing/test_composite_history.py`、`test_composite_edit_operations.py`、`test_composite_track_operations.py`、`test_composite_sequence_operations.py`；**正式 session 层** `tests/app/test_composite_project_session.py`：Q1-A 计划→Video+两路 Audio 单卡、Move、指定 Element Detach 各一个 history entry，Undo/Redo 逐值恢复，编辑后 Undo 回保存内容时 `is_dirty` 恢复 False、revision 推进。

**保存证据范围（准确登记）**：上述 Save/Save As 验证覆盖的是 session 保存流程（`_prepare_save`/`_prepare_save_as`/`_complete_save`）+ `ProjectStorage` 发布 + 私有 v0.5 codec round-trip；**正式 Workspace 的 Open/Reopen 入口尚未接通 v0.5**，因此它不是完整的产品打开/重开证据。最终切换时补真实打开入口验证。

**仍未完成**：`movix.program` element_id DTO/求值、`movix.ui` 单卡投影/Qt、`movix.media` Element 取样、`movix.compiler`，以及 app `WorkspaceCommandRouter`/拖放/Q1-A 控件/`magnetic` 仍走 v0.4 图；产品 reader/writer 仍为 v0.4；selection 成功投影（§18.4）与 `TE-SC-061` 的 UI/人工部分未完成。`_composite_operations`/`_composite_edits` 仍为私有模块。“正式 session 已证明”仅指上段实际证据，不代表完整产品切换或全仓通过。

## 19. Clip 复制快照、Paste 与 Duplicate（`OPEN-055`，2026-10-21）

本节是 Copy / Paste / Duplicate 在统一 history 内的当前规范；产品结果见 [Timeline / Editing §14.4](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)，app 侧缓存与命令边界见 [Workspace Lifecycle §30](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。

### 19.1 operation 与 owner

- Copy 不是编辑：它不进入本 owner，不产生 history entry、revision 推进或 dirty 变化。路由层把当前 Timeline 选择封装成 app 侧不可变快照（§30）。
- Paste 与 Duplicate 各是一个 `ProjectEditRequest`，由同一 `ProjectMutationTransaction` 提交，不存在第二套事务或 history：
  - `PasteClipsEdit` 携带已经构造好的完整 `Clip` 值与其目标 Track（`PasteClipPlacement`）以及复制出的 Timeline 转场，由一个 operation 把 Clips 与转场落在同一事务里；
  - `build_paste_candidate` 是该 operation 的公开纯函数形态：admission 用它构造并校验候选图，提交路径用同一 operation 落地，因此“被证明的切点”与“被提交的图”永远是同一个；

- `build_edit_candidate(project, operations)` 是**多操作批**的同一候选图 owner：它把一串有序 operation 依次应用到同一候选克隆并做与提交相同的 Core/timeline 校验，返回该批次的完整候选 Project（不发布、不写 history）。提交路径 `build_transaction_for_operations` 与需要“先看再提交”的消费者（AI 粗剪候选预览）都用它，因此“被审阅的图”与“被提交的图”不会漂移；见 [AI Candidate Edit Plan](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md)。

  - 候选图（含转场）由共享 `validate_timeline_transitions`（edit rate + assets）校验；
  - 一次 Paste/Duplicate 恰好一个 history entry、一次 revision 推进和正常 dirty 更新。

### 19.2 identity 与内容保留

- app identity owner 为每个复制结果分配新 `Clip.id` 与逐 Element 新 ID；Core `copy_clip` 校验其唯一性，并保持 `elements` 稳定顺序与原 primary 的对应关系。
- 复制结果保留：`timeline_range.duration`、每个 Element 的 `clip_range` / `source_range` / `conform`、Audio Element 的 `muted` 与 `mix`、Clip-owned `compositing`（含 `animation`）、有序 effect stack（含 `enabled` 与静态 mask）、`color`、name 与 metadata。
- 新 Clip 的 effect entry 与 keyframe 使用独立 identity，keyframe local time 不重定基（隐藏点保持隐藏）；值与顺序逐值相同，原对象与副本后续编辑互不影响。
- 复用既有 Asset/Stream 引用；不复制媒体文件、不创建伪 Asset、不新增 schema 字段或兼容字段。

### 19.3 失败、取消与 stale

- 任一目标 Track 缺失、锁定、类型不兼容、粘贴起点为负、视频 Element 未落在 Sequence edit frame、最终 collision 或转场无法绑定时整组拒绝；Project/history/dirty/revision/selection 不变，不留下部分副本、孤儿转场或占位轨。
- 无 copy cache、跨标签/跨工程/跨 Sequence 来源、revision stale 与取消都在同一提交边界结构化拒绝；Core `CLIP_OVERLAP` / `TRACK_LOCKED` 以 typed cause 上报，调用方不解析英文异常文本。
- 含转场的计划不经 direct 路径提交：它必须带着 app admission 证明（fresh media observation + 可取消 handle 解码产出的 `TransitionAdmissionIdentity`）才允许进入本事务，否则为 `transition_admission_required`；admission 与提交之间的 revision、目标轨或媒体变化一律拒绝（`transition_admission_stale` / `paste_target_changed`），整组零副作用。

### 19.4 selection、播放头与回放

- 成功后 selection 变为本次新建的全部副本，primary 为 anchor 副本；播放头、zoom 与 viewport 不变（粘贴时间本身就来自用户到达的播放头）。
- Undo 删除整组副本以及同事务新增的转场；Redo 恢复相同 ID 与内容；Save/Reopen 后副本身份与内容保持。

### 19.5 当前实现证据

`tests/core/test_clip_copy.py`、`tests/editing/test_paste_clips_edit.py`、`tests/app/test_clip_copy_paste.py`、`tests/app/test_clip_copy_admission.py`、`tests/ui/test_qt_clip_clipboard_semantic.py`、`tests/export/test_clip_copy_export_backend.py`。
