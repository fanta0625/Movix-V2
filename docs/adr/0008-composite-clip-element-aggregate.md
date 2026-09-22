# ADR-0008：复合 Clip 聚合根与 Element 组成模型

- 状态：**Accepted 且已实现（生产模型）。聚合方向与 P1（每 Clip 至多一个视频 Element）已定，各 owner 技术契约已收口，并已按 ADR-0006 原子切换为唯一 `movix.project.v0.5` 生产模型（2026-09-30 收口复审）。** 后续能力分层与逐节 Acceptance 见 [Core §15.11–15.13](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)
- 日期：2026-09-19
- 决策类型：Core 聚合形状、Track 分类与跨 owner 交接
- Product 锚点：[Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) `TE-REQ-139`–`TE-REQ-155`、`TE-SC-056`–`TE-SC-062`
- 直接取代：`OPEN-086`（显式 V/A Track 配对）的未实现候选模型；`TE-REQ-026`–`TE-REQ-028`、`TE-REQ-049`、`TE-REQ-056`、`TE-REQ-104`、§21.7 中“两个 Clip + `AVClipLink` 构成一张单卡”的底层解释
- 相关文档：[Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md)、[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Program Semantic Evaluation §27](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Workspace Lifecycle §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Timeline Rendering Architecture §12](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[ADR-0006](0006-pre-release-breaking-cutover-compatibility-policy.md)

## Context

当前 Core graph 把一张用户在 Timeline 上看到的“linked A/V 卡片”表达为两个持久 Clip（`MediaClip` 视频成员 + `MediaClip` 音频成员）分别位于 `kind="video"` 与 `kind="audio"` 的两条 Track 上，再由 `Timeline.av_clip_links` 中的 `AVClipLink` 建立一对一关系。单卡呈现、selection、Move/Trim/Split/Delete/Unlink 原子性都由这层“两 Clip + link”解释派生。

这一形状带来三类长期成本：

1. **身份分裂**：用户操作的最小实体是卡片，但工程真相里是两个可独立存在、必须有相同 `timeline_range`、且一个 Clip 至多属于一个 link 的对象。任何新能力（多音频元素、字幕与画面同容器、图片、元素级参数）都必须继续扩大 link 的匹配规则，而不是扩大一个真正的容器。
2. **轨道分类把内容形状固定在工程里**：`TrackKind.VIDEO/AUDIO/SUBTITLE` 要求每个媒体分量先决定自己的轨道。于是“同一次选定的 A/V 内容”必须同时在两条轨上建两个 Clip，`main_video_track_id`、source patch/target、媒体放置的 companion 解析都要逆向推断这两条轨的对应关系。`OPEN-086` 正是为修补这个不可靠推断而提出的显式配对方案，其产品范围已由 §26 撤销。
3. **输出等价的解释成本**：Detach/Unlink、Move、Trim、mute/solo、视频层序与音频混合都要在两 Clip 之间维持同步；每新增一类元素都会增加一份跨对象不变量。

Timeline Requirements §26 已经确定目标产品模型：`Timeline → Track → Clip → Elements`，用户选择/移动/裁剪/分割/删除的最小实体始终是 Clip，元素只有被分离后才获得独立 Timeline 生命周期。目标模型明确不包含 `AVClipLink`、`AVTrackPair`、`linked_groups`、`clip_groups`、`track_bundles` 或 `Track.linked_tracks` 作为联动真相。

需要在此之上选择长期聚合形状、Track 分类、主轨身份与跨 owner 交接，使 Core 只有一个内容真相，且 Program/editing/app/Qt 各自消费同一解释。

## Decision

采用“**Clip 为唯一内容聚合根并持有有序 Element 集合**”，并让 Track 分类退化为内容兼容性分类。

1. **聚合根**：`Track.items` 中的元素类型从 `MediaClip | TextClip` 收敛为唯一 `Clip`。一个 Clip 恰属于一条 Track，持有稳定 ID、名称、唯一公共 `timeline_range`、有序 `elements` 与 `primary_element_id`；Element 不再出现在 `items` 中，没有独立全局起点或独立卡片命中区域。
2. **Element 与种类**：Element 是 Clip 内的组成项，持有种类、媒体引用或文本、Clip 内局部有效范围（`clip_range`）与适用的源时间映射。首版实现且必须有真实生产 consumer 的种类是 Video、Audio、Subtitle。**首版每个 Clip 至多一个 Video Element，可含多个 Audio Element与字幕 Element（P1 = A，2026-09-19 已定）**，由 Core `Clip` 构造统一校验，构造/编辑/reader 复用同一不变量；容器仍为稳定有序 `elements`，不为多视频新增持久层序字段、空枚举或预留 API。图片 Element、多视频合成与 alpha 叠加为明确延期项，不建立只为未来准备的生产空壳。
3. **Track 分类**：`TrackKind` 收敛为 `MEDIA` 与 `SUBTITLE`。含至少一个非 Subtitle 元素的 Clip 属于 Media；全部元素为 Subtitle 的 Clip 属于 Subtitle。Media 接受 video-only、audio-only 及混合内容。旧的固定 Video/Audio 轨分类与“视频区/音频区分隔”不再作为工程不变量。
4. **主轨身份**：`Sequence.main_video_track_id` 由 `main_media_track_id` 取代，引用一条 `MEDIA` Track。纯音频、图片或字幕优先的 Timeline 不再因缺少视频轨而无法命名主轨；选择/更换/取消/删除的原子性与 `Undo`/`Redo`/`Save`/`Reopen` 语义保持。
5. **一次选定内容 = 一个 Clip**：同一次选定的 A/V 内容装入一个 Clip 并落在一条兼容 Track；新建区域只为该 Clip 建一条轨。`§22`–`§24` 的双轨建轨、`§23` 的三层 companion 解析、source patch/target 的视频/音频分量分轨落点都由“单容器”语义取代：一次放置计划中的全部分量必须落在同一目标 Track 上，不能证明时结构化拒绝而不是拆分到两条轨。
6. **联动真相删除**：`Timeline.av_clip_links`、`AVClipLink`、`link_av_clips`、`unlink_av_clips`、`*-linked-av` 编辑路线、Qt `Unlink` 命令与 `LINKED` 卡面语义在同一原子切换中删除，不保留兼容字段、双 reader/writer、fallback 或第二产品路线。Detach 是后续唯一的“解除组成”用户动作。
7. **输出等价按 Element 解释**：Program 语义由 Element 产生贡献，而不是由 link 推导。视觉元素按 Track 顺序与 Clip 内 `elements` 顺序决定层序；Audio Element 全部参与混合；Subtitle Element 不让 Program 求值“成功但静默丢弃字幕”，而是保留现有 `TextClip` 的 unsupported 语义（见 [Program §27.4](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)）。分离不得改变用户看到/听到的内容，因此承接 Track 的控制状态与 Element 参数必须由技术契约明确继承规则，不得盲用新建默认值。
8. **owner 交接不变**：`movix.core` 拥有合法数据、聚合不变量、精确时间与领域修改；`movix.editing` 拥有唯一原子事务与 history；`movix.app` 拥有意图解析、放置计划与命令协调；`movix.ui.qt` 只投影并发送 intent；`movix.program`/`preflight` 是唯一节目解释；`movix.media` 拥有取样、解码与混音。Qt 与 PyAV 对象仍不进入 Core/Project/history。
9. **兼容与切换**：目标 schema 编号提升为 `movix.project.v0.5`。按 [ADR-0006](0006-pre-release-breaking-cutover-compatibility-policy.md)，迁移由重建 fixture/example/smoke 完成，不提供 v0.4 reader、migration、兼容字段或 fallback；旧 `av_clip_links` 与新 `elements` 不得同时存在。
10. **分离放置**：Detach 首版总是为拆出结果在源轨正下方新建兼容 Track，不复用已有空轨；源轨即使变空也保留，普通 Move 的空轨清理规则不被 Detach 触发。

## Consequences

正面后果：

- 工程真相与用户操作实体一致：Core 中一个 Clip 就是 Timeline 上一张卡，第二身份与同步不变量消失。
- 多元素、字幕同容器、元素级参数、图片与多视觉层序拥有自然的扩展点，不需要继续扩张 link 匹配规则。
- Track 分类不再是内容形状的前置约束，放置/导入/Detach 不必逆向推断“哪条音频轨属于哪条视频轨”。
- Program/Preview/Export 的等价性可以在单一 Element 贡献层定义，Detach 前/后可用同一语义验证。

代价与风险：

- 这是一次全 owner 破坏性切换：Core 模型与 editor、Project JSON、Compiler、semantic snapshot、editing 全部编辑 operation、app placement/patch/target、Qt 投影与命中、Program/preflight、Preview/Export、filmstrip/waveform 取样 identity 与 fixture/example/smoke 必须同批迁移。
- 现有 `tests` 中大量以“两 Clip + link”为 oracle 的断言不再是有效 oracle，必须在切换同批重建；旧测试通过只能证明旧行为。
- 视频/音频在同一 Track 上混排后，用户熟悉的“上下视频轨、下方音频轨”布局改变；Detach 的新轨排序与类型改变规则必须由 PRD §26.5 与放置契约共同保证可理解性。
- `main_video_track_id` → `main_media_track_id` 会改变持久字段名与主轨合法性判定；外部 `.movix` 文件按 ADR-0006 不承诺可读。
- 首版不含 Image 与多视频合成，支持矩阵必须诚实登记，不得用 JSON 数组表示成已完成能力。

## Alternatives considered

1. **保留两 Clip + `AVClipLink`，只把 UI 卡片概念化为聚合视图。** 拒绝：工程真相与用户实体继续分裂，任何新元素类别都要求 link 承载更多类型组合；`primary`、元素级参数、字幕同容器都没有自然归属。这正是 §26 明确撤销的形状。
2. **保留两 Clip，引入通用 `ClipGroup`/`linked_groups` 作为联动真相。** 拒绝：§26 明确排除 group 作为目标模型，且 group 会引入第二个可写 owner、部分成员的失败原子性与不确定的成员顺序语义；它是“把联动关系再包一层”，不是内容所有权改变。
3. **实现 `OPEN-086` 显式 V/A Track 配对作为过渡。** 拒绝：§26.7 已整体撤销该方案。它只修补 companion 推断，不解决身份分裂，且会引入新的持久字段与配对生命周期。
4. **把 Element 设为可独立存在、由 Clip 引用。** 拒绝：Element 只有被分离后才获得独立生命周期（`TE-REQ-139`），独立存在的 Element 会产生孤立对象、双 owner 与二次引用清理路径。
5. **为视觉 Element 引入与 Track 顺序并行的持久全局层序序号。** 已拒绝（P1 = A，2026-09-19）：它能保留多视频 Detach 的层序，但会新增一个与 Track 顺序并行的持久层序 owner，与“不得增加第二层序 owner”直接矛盾。多视频输入在 v0.5 被 Core 拒绝；若未来重新提案多视频，需先以新 ADR 显式 supersede 本项并在一个 Accepted owner 中解决层序归属。

## Replacement conditions

以下任一条件成立时重新评估本决定，并在新的 ADR 中显式 supersede 本 ADR：

- 产品需要一个 Element 同时属于多个 Clip，或需要跨 Clip 共享 Element identity。
- 需要嵌套 Clip（compound/nesting）或 Element 级时间轴（多层合成）超过“Track 顺序 + 元素顺序”的层序能力。
- 出现真实外部数据/集成要求读取 v0.4 `av_clip_links` 工程，且该要求已按 ADR-0006 登记为兼容义务。
- 多视频合成或 Image 支持要求 Element 拥有跨 Clip 的共享渲染状态。
