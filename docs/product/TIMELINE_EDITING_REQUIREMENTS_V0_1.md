# Movix v2 Timeline / Editing 与第一代 Sequence 详细产品需求 v0.1

## 1. 文档状态与职责

**目标模型修订（2026-09-19）**：用户已确认 §26 `OPEN-087` 的 `Timeline → Track → Clip → Elements` 产品方向及分离行为。本节以下既有实现登记描述切换前行为；涉及独立 Video/Audio 轨、跨轨 linked companion、轨道配对和旧 Unlink 的目标要求，按 §26.7 的明确替代范围执行。§25 `OPEN-086` 尚未实现，已撤销为实施目标；不得先实现该方案再迁移。§26 是已确定的产品基线，不代表 Core/JSON 技术契约、实现或 GUI 验收完成。

- 状态：**R1c Timeline / Editing 与第一代 Sequence 详细产品需求基线已于 2026-07-24 通过战略审核，九项 Timeline 产品决定保持锁定；2026-07-29的`DEC-PJM-TARGET-001`作为`TE-REQ-004`后继修订，已同步第一代单Sequence/单graph产品映射。2026-08-20的`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`进一步接受默认 linked A/V 的混合体验与独立节目音频边界：素材仍以一个带原声的视频理解，Timeline 保持独立视频/音频轨与可见关联，P0 提供明确解除关联；关联成员优先以“视觉一体、结构分离”的派生组合呈现，但不建立新的持久Clip、group或工程真相。`AVClipLink`只拥有编辑关系；解除关联不改变节目声音。当前实现的正式`movix`累计GUI smoke已由用户确认通过；该登记仍不宣称完整Preview、Export、decoder、mixer或GUI Product已经完成。**
- linked A/V 单卡重开状态：**`REVIEW-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-REOPEN-006S = Accepted`（2026-08-25）已复验006R。它显式`REOPEN TE-REQ-026A`、`REOPEN TE-REQ-026B`、`REOPEN TE-SC-003`、`REOPEN TE-SC-007`、`REOPEN TE-SC-008`、`REOPEN TE-SC-009`、`REOPEN TE-SC-010`，并`SUPERSEDE two visible members / two hit regions / cross-track frame / direct Video-or-Audio primary / non-adjacent alternate cue WITH one visible composite card / one card hit surface`。底层仍是两个Clip/Track；本登记不新增pair selection/resource state、Project schema、公共API或实现完成声明。**
- linked A/V 单卡契约修复状态：**`REPAIR-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-006S1 = Accepted`（2026-08-25）。它显式`REOPEN TE-REQ-026`、`REOPEN TE-REQ-027`、`REOPEN TE-REQ-028`，并`SUPERSEDE direct member primary / modifier member toggle / partial pair selection / exact media binding snapshot rejection WITH whole composite-card selection / fixed Video Clip pointer primary / link-derived Audio companion / structural-link projection independent of media binding`。完整结构link与共同range决定单卡成立；`unbound`、`binding_mismatch`及mixed binding只改变各自per-Clip `V`/`A` resource visual，不拆卡，也不建立pair selection/resource state。**
- linked A/V 参考视觉返修状态：**`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`（`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-STATUS-008A1 = VERIFIED`，2026-08-26）。**008A的全部视觉决定保持不变；008A1状态返修已验证。它显式`REOPEN REVIEW-DESIGN-TIMELINE-LINKED-AV-HANDLES-WAVEFORM-006L`，并`SUPERSEDE 10 logical-px full-card-height handle lane / 2px rail / 4px short cap WITH 14 logical-px full-card-height edge hit lane / centered 4 x 30 logical-px visual grip`。命中带与视觉抓手分离；normal、card hover、edge hover、pressed、selected与active-trim只按本登记的单卡状态矩阵表达。真实filmstrip、waveform、decoder与cache仍由`movix.media`未来owner提供；本登记不伪造媒体、不建立pair resource state、不改变006MR1R的trim/move hard-stop、取消、stale或一次提交语义。当前视觉authority只见[Desktop UI Foundation第20.6a节](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)与[Timeline Rendering Architecture第5.4a节](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)。**
- linked A/V 参考卡视觉实现状态：**`IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B = VERIFIED`。**当前源码与已登记测试已证明008A的单卡、14 logical-px全卡高edge hit lane、居中`4 x 30` logical-px grip及状态矩阵已接入诚实placeholder；当前正式`movix` GUI范围已由`008G3 = VERIFIED`累计人工门覆盖。真实filmstrip、waveform、decoder与cache仍为`DEFERRED`，无障碍仍为`DEFERRED`。008B不新增pair resource state、第二resource feed、公共API、Project/schema或媒体owner。008C2允许的008F Timeline外围及008B private painting/style调整已完成，并保持单卡构图、整卡filmstrip/下缘waveform、grip/hit几何、placeholder诚实性、状态矩阵与编辑语义。**
- 桌面 Workspace 状态同步：**`REPAIR-IMPL-DESKTOP-AI-SPLITTER-ADJACENT-BOUNDARY-007G2 = VERIFIED`（2026-08-26）。**007G与007G1继续为`VERIFIED`，不改写为`Accepted`；007G2只修复当前AI splitter相邻Dock边界的pointer结果，不改变Timeline编辑、Project/history/revision/dirty或长期`TE-REQ-056`结果。**
- 主界面参考视觉接受登记：**`DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C = Accepted`、`REVIEW-DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C1 = Accepted`与`REPAIR-DESIGN-DESKTOP-WORKSPACE-VISUAL-FREEDOM-008C2 = Accepted`（2026-08-27）。**008C2不改变008B的`VERIFIED`用户结果、Product锚点或Requirement/Open数量；它只允许Timeline presentation与其他真实Workspace区域共同收敛。008D、008E、008E1与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`保持`VERIFIED`局部检查点，不写成`Accepted`或完整Desktop UI/Product完成。`008F`、`008FR1`、`008FR2`、`008G`与`008G3`均为`VERIFIED`，整屏复审、累计自动门与当前累计正式Windows GUI门已完成；当前没有新的Desktop UI实现门。无障碍、真实filmstrip/waveform/decoder/cache及完整Product继续`DEFERRED`。**
- Track Lock / Sync Lock 持久化产品闭环登记：**`IMPL-TIMELINE-TRACK-LOCK-SYNC-LOCK-001 = VERIFIED`。** 第一代按`TE-REQ-016`–`TE-REQ-021A`与`TE-REQ-046`–`TE-REQ-059`设计实现：`movix.core`的`Track.locked`/`Track.sync_locked`是唯一持久真相（v0.4必填布尔，新建默认`locked=false`、`sync_locked=true`），每次显式切换是当前标签`ProjectSession`单一history事务并支持Undo/Redo、dirty、revision、Save/Reopen与multi-tab隔离；Track Lock对Move/Trim/Split/Delete Clip、linked A/V任一成员轨与Track Remove结构化拒绝，允许Track Rename、same-kind Reorder与Lock/Sync Lock切换；Sync Lock当前只持久化并由Qt Quick轨头诚实显示，Insert/ripple尚未实现且不伪造。正式Windows物理console可见窗口人工验收继续标记`DEFERRED`。
- pointer hard-stop 统一设计接受登记：**`REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`（2026-08-25）。** 本登记把明确合法范围的 pointer 直接操作统一为拖动期间持续钳制到最近合法边界；直接锚点为`TE-REQ-049`、`TE-REQ-050`、`TE-REQ-056`、`TE-REQ-057`及`TE-SC-007`、`TE-SC-008`。006MR1R 已接受的 linked A/V trim hard-stop 保持`VERIFIED`，不重新实现；当前水平同轨 body move 的拖动期 hard-stop已由`007H = VERIFIED`实现。`REPAIR-DESIGN-TIMELINE-BODY-MOVE-HARD-STOP-SCOPE-007H0 = Accepted`只把该当前路径交给[Desktop UI Foundation第20.11.3a节](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)，不降低`TE-REQ-056`的跨兼容轨要求；跨兼容轨 move 继续`DEFERRED`，Track Lock拒绝由`IMPL-TIMELINE-TRACK-LOCK-SYNC-LOCK-001 = VERIFIED`覆盖。2026-09-29 随 `TE-REQ-056` free drag visual 收口，同轨与非主轨基础 body Move 的拖动期 collision hard-stop 及其 press-time 共同合法区间已`SUPERSEDE`（仅 Timeline `0` 仍为拖动期硬边界，collision/lock/不兼容/离散空隙为 release candidate）；trim、roll、ripple、slip、slide 与主轨磁性 Move 的连续数值/app-owned boundary 不受影响。
- Media Admission同步状态：fresh unverified Add与删除Accept history事务的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001C3已完成Preview/Export运行时consumer的唯一owner batch-only接线，正式Import/Replace/Relink与Timeline transaction入口仍是后续Product范围，Timeline transaction owner不变。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md)、[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)、已审核的 [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) 与 [`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)。
- 目标：定义第一代单 Sequence 专业 Timeline、多轨编辑、选择与导航、基础编辑工具、历史、媒体异常、filmstrip，以及 P1/P2 专业能力的用户可观察行为。
- 非目标：不设计 Core 类型、Project JSON 字段、owner、Protocol、DTO、runtime provider、composition root、Qt Widget/QGraphicsItem、signal、timer、线程、decoder 或缓存算法；不修改 Architecture、ADR、Contract、Plan、代码或测试；不授权实现。
- 编号说明：本文使用 `TE-REQ-###` 标识 R1c 内部详细要求，使用 `TE-SC-###` 标识详细验收场景。它们不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement、优先级或行级状态。

本文继承 R0、R1a、R1b 已审核结论。战略总对话已经锁定 `OPEN-007`、`OPEN-029`、`OPEN-031`、`OPEN-043`、`OPEN-044`、`OPEN-045`，并把原两项决策问题分别登记并锁定为 `OPEN-054`、`OPEN-055`，同时新增并锁定 `OPEN-056`。这九项决定的正文结论均为权威产品要求，但锁定交付层次不授权当前实现，也不改变 Requirement 优先级或行级状态。`OPEN-005`、`OPEN-030` 的 Preview/Monitoring 部分继续待决，本文只登记 Timeline 侧依赖。

## 2. 目标、非目标与长期不变量

### 2.1 第一代目标

第一代 Timeline / Editing 应让用户能够：

1. 在当前工程唯一用户可见的 Sequence 中建立多视频轨、多音频轨节目；
2. 从 Media/Source Monitor 的已确认 Asset、Stream 与可选 source range 执行 Append、Insert 或 Overwrite；
3. 使用精确选择、move、双向 trim、blade/split、delete、snapping 与 sequence marker 完成基础专业编辑；
4. 明确理解 track target、source patch、track lock、sync lock 与 linked A/V 的不同作用；
5. 通过 playhead、标尺、滚动与缩放定位节目，并向 Preview 发出可拒绝陈旧结果的 seek intent；
6. 把 Import、Media 持久变化、Timeline 编辑及未来 AI mutation 放入用户可理解的工程历史与 dirty 语义；
7. 在 offline、changed、unverified、decode failure 或后台 filmstrip 结果迟到时继续安全工作；
8. 保存重开后让 Timeline、Program Preview 与 Export 解释同一 Sequence 内容和节目设置。

### 2.2 非目标

- 第一代不暴露多 Sequence、nested/compound、multicam editing、任意重新关联/多成员 link、group、ripple/roll/slip/slide、工程内变速或完整工具模式；这些不是永久 OUT，分层见第 14 节。默认 linked A/V 与其明确解除关联属于 P0，不等于上述通用 link/relink/group 能力。
- 本文不决定播放中移动 playhead 的 transport 后果、scrub 音频、逐帧 VFR 选择、Source/Program Monitor 控件深度或 decoder 恢复；这些继续属于 `OPEN-005`、`OPEN-030` 与 Preview/Monitoring 详细需求。
- 本文不锁定轨道数、Clip 数、Timeline 时长、缩略图采样密度、响应阈值或缓存预算；viewport policy 参数由第 7 节固定，Performance 只量化响应证据。
- 本文不把当前公开Core Timeline直接重命名为Product Sequence。`DEC-PJM-TARGET-001`冻结的第一代Project恰有一个Sequence和一个由其排他拥有的Timeline graph；当前准确类型与完整性由[Project JSON v0.4 Contract](../formats/PROJECT_JSON_V0_4.md)和当前Core Contract拥有，v0.1-v0.3只作为Historical/Superseded格式回看。
- 本文不实现或修改任何公开 API、Package API Map、Project JSON schema、Qt 产品入口或测试；除第 7.2 节已锁定的 Timeline viewport 路线外，不新增其他 renderer 或状态 owner。本轮只同步指定文档，不修改源码、测试、GUI 或 Git 状态，也不授权 scrollbar 实现。

### 2.3 不得破坏的不变量

- 每个工程标签拥有独立 Project、history、selection、playhead、scroll、zoom、焦点、任务和 session identity；全局命令只作用当前标签。
- 第一代每个工程恰有一个Sequence和一个由其排他拥有的Timeline graph；不得隐藏额外未归属graph。Timeline、Program Preview与Export使用同一节目语义和节目设置。
- Sequence 内容与节目设置属于持久工程真相；selection、playhead、scroll、zoom、焦点、drag feedback、thumbnail/cache 和 Preview 状态是每标签会话或可重建状态，不进入 Project JSON，也不直接造成 dirty。
- 工程时间使用精确时间与帧率语义；不得以模糊 float 秒、像素坐标、Widget 状态或 decoder position 作为工程真相。
- UI、ViewModel、QGraphicsItem、selection model、filmstrip cache 和播放器都不是 Project/Sequence 真相。
- 第一代禁止跨标签复制、粘贴或拖放 Asset、Clip、Timeline/Sequence；`OPEN-055` 仅在 P1 支持当前工程、当前 Sequence 内的 Clip copy/paste/duplicate，不放宽 `OPEN-025` 的跨标签禁令。
- Media selection、Source range、Timeline selection、Program playhead、track target 与 source patch 是不同概念，任何一个都不能暗中改写另一个。
- unverified Media必须持续标识；fresh完整observation、严格binding及consumer能力满足时允许Add、Program Preview和Export，source range与任何消费成功都不建立baseline。
- 任一用户编辑完整成功后才改变 Project、history 和 dirty；失败、取消、stale 或部分资源失败不得留下半 Clip、半 link、半轨道变化或半个 history entry。
- 每次异步结果必须能证明仍属于同一标签、Sequence、Project/媒体版本和请求语义；不能证明时丢弃，不得“尽量显示”。

### 2.4 `REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`

本登记同时接受 pointer hard-stop 的统一用户结果与其当前实现分层。它正式
`SUPERSEDE bounded pointer visual overshoot followed by release-time rebound WITH continuous
nearest-legal-boundary hard stop during pointer movement and an equivalent clamped release intent`。

- `VERIFIED`：linked A/V trim 已由`REVIEW-IMPL-TIMELINE-TRIM-BOUNDARY-HARD-STOP-006MR1R = Accepted`
  接受。press时冻结的私有 bounds、单跳/多步/release-only等价、边界 no-op、Escape/stale/close 取消和
  linked 原子提交边界继续有效；007F 不重新实现或扩大该 trim owner。
- `DEFERRED`：当前 Timeline body move 已证明 exact binding、drag threshold 和release时的最终原子
  拒绝；当前真实 pointer路径固定为水平同轨，尚未证明其越过collision或负时间连续边界时的拖动期
  hard-stop。不得把最终拒绝或当前负时间几何保护写成 move hard-stop完成；007H的唯一实施范围见
  [Desktop UI Foundation第20.11.3a节](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)。
- `DECIDED`：连续数值边界使用最近合法值；locked、collision、不兼容轨等离散非法目标保留最后
  可证明合法的 projection，release 不产生 mutation。该区分不新增第二 Timeline 编辑路线、公共 API、
  Project/schema、history owner 或 UI 自有领域校验。
- `SUPERSEDE`（2026-09-29，随 `TE-REQ-056` free drag visual 收口）：旧登记中
  “同轨 body move 对邻居 collision 的整个手势持续 hard-stop”以及“批量 plan 以 press 时共同合法时间
  区间硬停止”不再适用于基础 body Move。基础 body Move 的拖动期唯一硬边界是 Timeline `0`；目标轨
  collision、locked/kind 不兼容与离散空隙属于 release candidate 阶段，由同一 app candidate 与最终
  `MoveClipsEdit` 校验决定。该 supersede 只限基础 body Move：`TE-REQ-057` 的 trim、roll、ripple、
  slip、slide 既有连续数值 hard-stop 不受影响，`TE-REQ-104` 主轨磁性的 app-owned boundary 与
  最近边界插入也不受影响。trim 与磁性 owner 继续按各自 Contract 消费真实 owner 边界。

统一验收语义如下：对 trim、roll、ripple、slip、slide 以及主轨磁性 Move 等仍存在连续数值边界的操作，pointer 越出合法范围时，可见几何和值固定在最近合法边界；继续向外移动不改变组件，返回合法范围后立即恢复跟随；release 只提交一次钳制后的合法 intent，已经位于边界时不产生空提交、history、revision 或偏好写入。基础 body Move 不同：它按 `TE-REQ-056` 的 free drag visual 连续跟随 pointer，只有 Timeline `0` 是拖动期硬边界，collision/lock/不兼容/离散空隙在 release candidate 阶段判断。快速、慢速、单跳、多步与 release-only 在可比较场景中结果一致。cancel、Escape、stale、close 或 owner 失效恢复最后确认状态，不产生回弹动画。UI 只消费真实 owner 给出的边界，不复制 Project、collision、source、lock 或时间领域校验。

## 3. Sequence 与时间真相

### 3.1 第一代单一当前 Sequence

| 详细要求 | 产品行为 |
| --- | --- |
| `TE-REQ-001` | 第一代每个工程创建、打开或恢复后恰有一个用户可见的当前 Sequence；没有创建、删除、复制、切换或嵌套 Sequence 的入口。底层存在多个 Timeline 不能自动变成多个 Product Sequence。 |
| `TE-REQ-002` | New 显式选择并持久化唯一 Sequence 的节目设置；edit rate 当前固定为 `30/1`，不得从媒体、窗口、Timeline zoom 或导出 preset 猜测。 |
| `TE-REQ-003` | Timeline、Program Preview 与 Export 必须使用同一当前 Sequence 的内容、edit rate、节目内容结束时间与节目设置；任何区域无法解释该 Sequence 时应明确阻塞，而不是选择另一对象或默认值。Timeline 可导航范围不得被误用为节目 EOS 或 Export 时长。 |
| `TE-REQ-004` | 经`DEC-PJM-TARGET-001`后继修订，第一代Project必须是exactly one Sequence + exactly one由其排他拥有的Timeline graph；不得保留额外未归属graph。当前v0.4 reader/writer只接受这一完整映射，不猜main、不取第一项、不丢弃内容。v0.1-v0.3 migration与plural Timeline属于Historical/Superseded开发路径，不是当前runtime authority。 |

### 3.2 时间范围、帧边界、gap 与 EOS

- `TE-REQ-005`：Sequence 的节目起点为精确时间 `0`；持久 Clip 边界、marker 时间和所有帧对齐编辑结果必须落在 Sequence edit rate 的合法帧边界上。
- `TE-REQ-006`：Sequence **节目内容结束时间**是当前所有持久节目内容的最大结束时间；空 Sequence 的节目内容结束时间为 `0`。删除、move 或向内 trim 最末内容可以缩短该时间；普通 gap、尾部 marker 与当前 playhead 都不延长节目内容，也不制造隐含黑场输出。
- `TE-REQ-007`：节目内容时间域使用左闭右开语义 `[0, 节目内容结束时间)`；节目内容结束时间是默认全 Sequence Program Preview/Export 的节目 EOS，不是最后一帧的第二个名字。最后一个可见帧的起点严格早于 EOS。Timeline 可导航范围是独立的会话/视图语义，其上界至少覆盖节目内容、全部 sequence marker 与当前 playhead；具体 viewport 参数、增长/滚动边界、边界反馈和 Fit 例外由第 7 节唯一 Timeline Product policy 固定，Performance 只定义响应测量。
- `TE-REQ-008`：轨道没有内容覆盖的合法区间是 gap。gap 保持可导航、可放置、可标记；Program Preview 必须显示明确空节目状态，不能保留上一帧冒充内容。
- `TE-REQ-009`：持续 Program transport 可以拥有帧间连续位置，但所有 frame-aligned edit intent 必须使用当前 Sequence edit rate 上可解释的帧边界。Timeline 不从像素或连续 transport 位置自行创造近似工程时间。

### 3.3 Playhead 合法位置

- `TE-REQ-010`：Program playhead 是每标签会话状态，可以停在任意非负、合法帧对齐且可精确表达的 Sequence time，包括空白、Clip 边缘、gap、节目 EOS 与尾部 marker。Timeline 可导航范围必须随合法的当前 playhead 扩展，不能把 playhead 静默钳制到节目内容结束时间。
- `TE-REQ-011`：空 Sequence 在没有尾部 marker 且用户未导航到更晚合法时间时，初始 playhead 为 `0`，同时也是节目 EOS；它仍不得伪造可播放帧。用户导航到 `0` 之后的合法 Sequence time 只扩展 Timeline 导航范围，不创造节目内容。
- `TE-REQ-012`：来自时间读数、标尺或其他非播放输入的负值规范到 `0` 并给出边界反馈；合法的非负帧对齐时间可以成为 playhead 并扩展当前 Timeline 可导航范围。NaN、无限、无法解析、未帧对齐且无法按明确规范处理，或无法用精确工程时间表达的输入被拒绝且原位置不变。
- `TE-REQ-013`：在 Clip 边缘，playhead 精确停在该边界；左闭右开内容命中由当前节目语义解释。停在节目 EOS 或其后的尾部 gap/marker 时，Program Monitor 必须显示明确的节目结束后/gap 状态，不得保留最后一帧冒充当前位置画面。

`TE-REQ-010`–`TE-REQ-013` 只固定 Timeline 的位置与边界语义。播放中 seek、快速 scrub、EOS replay、迟到 frame 以及逐帧显示继续依赖 `OPEN-005`、`OPEN-030`，本任务不锁定其 Preview 部分。

### 3.4 `OPEN-056` Sequence 尾部与 marker

`OPEN-056` 已锁定：节目内容结束时间与 Timeline 可导航范围是两个不同概念。默认全 Sequence Program Preview/Export 在节目内容结束时间到达节目 EOS；尾部 marker、尾部 playhead 或可导航视口不延长输出、不制造黑场，也不承担 Sequence In/Out、work area 或 Export range 的职责。将来若支持这些显式范围，由 Preview/Delivery 详细需求独立定义。删除、trim 或 move 内容后，既有 marker 始终保留原绝对 Sequence time；Timeline 可继续导航到节目结束后的 marker，而 Program Monitor 必须投影明确的节目结束后/gap 状态。该决定不改变第 7 节唯一 Timeline viewport policy；显式 In/Out、work area 和 Export range 仍由 Preview/Delivery 详细需求独立定义。

## 4. Timeline 工作区与轨道

### 4.1 轨道排列与视觉层级

- `TE-REQ-014`：视频轨位于分隔区上方，音频轨位于下方；同类轨道有稳定、可见的名称与顺序。字幕或未来专用轨道不得伪装成视频/音频轨。
- `TE-REQ-014A`（当前显示顺序，2026-11-13；视频带内部顺序 2026-11-18 修正）：`MEDIA` 轨按内容分类后自上而下显示为“视频副轨 → 主 Media 轨 → 纯音频/空 Media 轨”，`GRAPHICS` 轨位于音频带之下，`CAPTION` 轨始终在最下方。视频带的**内部**顺序是规范层序的确定性投影：`timeline.tracks` 索引升序合成（最后一项在顶层），因此显示自上而下为视频副轨的索引降序，主 Media 轨仍按身份固定在视频带底部；音频、`GRAPHICS` 与 `CAPTION` 带内部保持 Project 轨道顺序。这是 Timeline 的**显示顺序**，由唯一 ViewModel 从现有 `TrackKind` 与 Element 内容推导，不改变持久 `timeline.tracks` 顺序、不新增独立显示顺序/z-index 字段/第二套 owner、不新增 `TrackKind`、不改 `Sequence.main_media_track_id` 语义；`track_id` 仍是唯一身份，重排、锁轨、同步锁、拖放、分离、命中与取样都继续按真实 `track_id` 定位，重排序号仍是 Core 索引。主 Media 轨不参与“上/下移动”，其显示位置由身份决定。空 Media 轨在音频带显示，且它的分带不被持久化：同一轨之后放入 Video Clip 即在下一帧投影中进入视频带（主轨身份与持久顺序不变），该 Clip 被移除后又回到底部音频带；这是内容派生的显示结果，不是第二种轨道类型或第二份状态。
- `TE-REQ-014B`（顶部新建副轨的层序，2026-11-18）：视频带顶部投放带新建的副轨既是视频带显示最上方的 lane，也是位于全部既有视频内容之上的合成层；连续两次投放后最新副轨同时覆盖前一条副轨与主轨，降低其透明度按同一层级透出下层。实现方式是让新建轨占有视频带内最高的 `timeline.tracks` 索引（唯一层序 owner 不变），显示顺序由该规范层序投影，Preview 与 Export 都不单独翻转层列表。
- `TE-REQ-015`：视频层级从用户可见轨道顺序可解释；更高视频层对节目画面的覆盖优先级必须一致——视频带显示在上方的 lane 即规范层序中最后合成的层。实际合成、透明度、效果与转场仍属于 Effects/Preview，不由 Timeline UI 私算。
- `TE-REQ-016`：依据已锁定的 `OPEN-029` 方案 A，第一代可以任意创建固定视频类型或固定音频类型轨道、重命名、重排同类轨道，并删除空轨道；删除有持久引用的轨道必须拒绝并定位内容，不能级联删除 Clip。每类允许同时启用多个 track target，每个已启用源视频/音频分量拥有可见 source patch；上述持久轨道操作成功时作为单一 Project mutation 进入统一历史并造成 dirty。
- `TE-REQ-017`：空轨道合法；轨道为空、被引用、锁定或有后台 filmstrip/波形任务时，用户仍能识别真实状态。删除空轨道可以放弃其可重建任务；任务不能反过来阻止已合法提交的轨道操作。当一次用户确认的 Clip 删除使其所在轨道不再拥有任何内容时，系统必须在同一 ProjectSession transaction、同一 history entry 内移除该轨道，即使其他轨道仍有 Clip。未参与本次 Clip 删除的手动新建空轨保留；若删除后完整 Timeline 已不存在任何 Clip，则继续清除所有已空轨道（包括空的 Media/Caption/Graphics 轨）。主 Media 轨被移除时同步清除 `Sequence.main_media_track_id`；不得删除仍有内容的轨道，不得留下半清理状态。“已空轨道”指不拥有任何内容的轨道：仍有 caption cue 的 Caption 轨与仍有对象的 Graphics 轨不是空轨，删除最后一个 Clip 时既不报错也不得静默丢弃其内容；空的主 Caption 轨被移除时同步清除 `main_caption_track_id`。Undo 必须一次恢复原 Clip、轨道集合/顺序与主轨身份，Redo 再次执行相同清理。§25 的历史显式 V/A 配对豁免已被 §26 替代，不适用于当前模型。
- `TE-REQ-018`：具体轨道数量、建议规模、极端轨道高度和性能降级不在 R1c 锁定，由 Performance 详细需求与真实设备证据决定。

### 4.2 轨道控制概念

| 概念 | 决定什么 | 不决定什么 |
| --- | --- | --- |
| track target | 当前 Sequence 内 Timeline-local 命令的一个或多个目标轨道或默认目的地，例如 P1 paste/duplicate 以及需要目标轨的选择性命令 | 不选择源物理 Stream，不替代显式 source patch，不绕过 lock，不自动选择 Clip |
| source patch | Source/Media 提供的 video/audio Stream 如何映射到目标 Timeline 轨；关闭某个 patch 表示该源分量不参与本次 Add/Insert/Overwrite | 不等于 track target，不改变 Asset 的已确认 Stream，不是声道混音路由 |
| track lock | 禁止该轨上的持久编辑，包括直接编辑和会改变其内容/时间位置的联动编辑 | 不等于隐藏/静音，不表示保持同步，不被 target/patch 覆盖 |
| sync lock | 在 Insert、ripple 等会移动后续时间的操作中，该轨是否参与保持节目同步 | 不是编辑保护；关闭 sync lock 不允许直接编辑一个已 track-locked 的轨道 |
| video visible | Program 中是否包含该视频轨的节目投影 | 不删除 Clip；是否持久、如何进入历史需与 Effects/Preview 后续契约一致 |
| mute / solo / audible | Audio 监听与节目混音中该轨是否可听 | 不改变物理 Stream、source patch 或 Clip link；level/meter/channel 细节属于 Audio 详细需求 |

- `TE-REQ-019`：target、patch、lock、sync lock、visible、mute 与 solo 必须有不同名称、图形/文字反馈和可解释禁用原因；不能仅靠相似颜色区分。
- track target 与 source patch 是当前标签的 Timeline 会话状态；同类可有多个 target，每个启用的 patched 源分量必须明确映射到兼容目标轨。切换标签分别保留，关闭重开可以清空，不进入 Project/history，也不造成 dirty。它们不能被缓存成跨标签默认目标。
- `TE-REQ-020`：依据已锁定的 `OPEN-029` 方案 A，track lock 与 sync lock 状态属于持久 Project 内容；每次明确改变作为一个 Project mutation 进入 `OPEN-054` 的统一历史并造成 dirty，保存重开后恢复。仅 hover、临时目标预览或 meter 不造成 dirty；具体持久字段不由本文设计。video visible、audio mute/solo 等节目/监听控制的持久深度仍由对应 Preview/Audio 详细需求锁定。
- `TE-REQ-021`：Audio track level、mute、solo、metering 和基础声道控制由 `AUD-001`/`OPEN-036` 的 Audio 详细需求最终锁定；R1c 只要求 Timeline 轨头提供一致入口/投影，不复制混音真相。
- `TE-REQ-021A`：带可用视频与原声分量的 Asset 在 Media/Source 侧仍以一个素材理解。恰有一组可用 video/audio 分量且具有共同可解释 presentation range 时，两个对应 source patch 默认同时启用并映射到当前兼容目标，Append、Insert 或 Overwrite 默认在独立 video/audio Track 放置一个 linked A/V pair；用户仍可明确关闭任一 patch 后只放置单 Clip。多路音频、多路视频或无共同范围的素材不得按显示顺序、第一流或扩展名猜测应关联的分量，必须由用户明确 patch 后才可放置。

### 4.3 后台任务期间

- `TE-REQ-022`：filmstrip、waveform 或媒体检查运行时，轨道与 Clip 的结构性编辑仍可进行；编辑提交后旧任务变为 stale，不能要求用户等待可重建派生结果。
- `TE-REQ-023`：保存期间持久编辑按 Workspace 已锁定规则被阻止或等待；只读导航、selection、scroll、zoom 和已有稳定 filmstrip 可以继续。
- `TE-REQ-024`：active Export 使用启动时冻结的节目状态；之后的 Timeline edit/undo/redo/save 不改变该任务，也不能让 Export 状态反向锁死正常编辑。

## 5. Selection、焦点与命令目标

### 5.1 Selection 模型

- `TE-REQ-025`：Timeline selection 是当前标签内的会话状态，包含零个或多个显式选择对象，以及其中一个 primary selection。primary 是最后一次直接选择、明确指定或操作保留的对象。
- `TE-REQ-026`：linked状态下，普通点击或修饰键点击composite card时，选择目标始终是整张card。用户可见selection、高亮与默认编辑作用范围覆盖完整linked pair；底层只以Video Clip作为pointer primary，Audio Clip只由当前有效link解析为companion，不存在可直接选择的Audio member、第二个primary或部分pair selection。该规则不创建pair selection truth；unlink成功后两个Clip立即恢复为可独立选择的普通Clip，Undo恢复link后重新按整卡选择。
- `TE-REQ-026A`：默认 linked A/V pair 在未选中时也必须以**一条可见lane中的一张composite card**被辨认为一个带原声的视频。卡内显示一个稳定素材名称或等价摘要、明确的非颜色 linked A/V 标记，以及分别属于底层Video Clip与Audio Clip的`V`/`A` resource visual；不能把两个Clip重复画成两张可见member card或两个pointer hit region。hover、selection、drag、trim、split与delete feedback覆盖整张卡及其唯一一组body/start/end handles，让用户在操作前看见完整原子作用范围。两端各有一个全卡高、宽`14` logical-px的edge hit lane；命中带与视觉指示器分离，lane中央的视觉抓手固定为`4 x 30` logical-px短条。normal隐藏重型抓手，card hover显示两端中性抓手，edge hover只强化命中的一端为紫色glow，pressed保持可见并轻微放大，selected只产生单卡selection而不产生第二Audio member轮廓，active-trim只强化正在操作的一端。同轨两个不同Clip首尾相接且两个edge lane同时命中同一接缝时，接缝左侧只命中左Clip的end handle，右侧只命中右Clip的start handle；精确中心只沿用鼠标进入该接缝前最后已证明的一侧，无进入侧证据时不猜测trim。selection不得改变该判定，press后冻结目标直到release或cancel。
- `TE-REQ-026B`：composite card固定投影在linked Video Clip所在的可见Video lane；底层Video Clip、Audio Clip、各自Track、identity、TimeRange、source mapping与媒体引用保持分离。卡的body和左右handle共同构成一个card hit surface，pointer命中始终以Video Clip为primary、Audio Clip为linked companion；不得创建pair selection truth。只含linked companion的Audio Track不单独显示；Audio Track含任一独立或已unlink Audio Clip时正常显示，但linked Audio Clip仍不重复绘制。省略独立Audio lane/card不得让`TE-REQ-019`的Audio Track lock、mute、solo或其他已实现的非默认控制状态静默消失；这些状态必须由同一Track owner在单lane轨头或既有等价表面保持可辨，不建立第二份控制真相。卡内的`V`/`A`状态、filmstrip/waveform或诚实占位仍分别由各Clip的可重建resource visual派生，不聚合为pair resource state。Video Clip的真实资源ready时，Video filmstrip覆盖整张卡面；Audio Clip的真实waveform ready时，Audio waveform在卡面下缘约`40%`的可用高度以透明叠加显示（在标准64 logical-px轨高下波峰可用高度不低于20 logical px，更矮卡片按实际卡高安全夹取），背景仍是同一影片带。两者都ready时形成完整影片带/波形叠加构图；任一Clip未ready时只显示对应Clip自己的诚实placeholder，不得画随机或静态装饰波形。宽度不足时可依次减少真实派生媒体细节和次要文字，但必须保留稳定卡几何、唯一body/handles、linked标记及可区分的`V`/`A`诚实状态。成员Track是否相邻不产生第二视觉规则。unlink成功后立即显示两个独立Clip及其Track；Undo恢复link后立即重新组合为单卡，两个Clip的位置、范围、source mapping和可听结果不因此改变。
- `TE-REQ-027`：普通单击选择可见目标并清除原多选；单击 Timeline 空白清除 Timeline selection；修饰键单击切换整个可见目标。linked composite card在普通、修饰键、Shift范围选择与框选中都只计为一个可见目标，不提供member toggle；未linked的Video Clip与Audio Clip仍各自独立参与选择。Shift范围选择只在可解释的同类顺序内扩展；框选按可见几何命中并在release时形成一次选择结果。
  当前 Qt Quick Clip 框选从轨道正文空白按下并跨过系统拖动阈值开始，矩形按当前可见几何命中 Clip 卡片；松手一次更新选择，Ctrl/Meta/Shift 修饰键按现有选择修饰规则追加。普通空白单击清空 Clip 选择，不 seek；框选不更改 playhead、Project、history 或视口。Escape、标签/工程 revision/viewport/renderer 身份失效取消并保留原选择。轨头、标尺、滚动条、Clip 拉手及 Caption/Graphics/特效覆盖条保留各自命中优先级，后几类不纳入 Clip 多选。

- `TE-REQ-028`：linked状态的selection与编辑反馈始终覆盖整张composite card，不得制造用户可见的Audio member选择、只选一侧或其他partial pair selection。提交前可证明的共同作用范围、拖动/裁剪后两Clip预期位置都在单卡上显示；若Audio companion的lock、collision、source或stale约束导致最终owner拒绝，单卡必须立即显示整个操作被拒绝及既有typed原因/恢复反馈，不得只在隐藏Audio member上表达，也不得留下半selection、半mutation或history。
- `TE-REQ-029`：选中 Clip 不自动 seek、不改变 Source range、Media selection、track target 或 source patch；选择 marker 也不自动改变 Clip selection，除非用户执行明确的导航动作。
- `TE-REQ-030`：Media selection、Timeline selection、Source range、Program playhead 与 track target 可以同时存在，各自投影清楚；Panel 焦点决定当前快捷键语境，而不是强迫清空其他领域状态。

### 5.2 命令如何确定对象

| 命令 | 目标规则 |
| --- | --- |
| Delete | Timeline 有焦点时删除当前 Timeline selection；linked companion 按 link 共同处理；无 selection 时不以 playhead 猜对象。Media 有焦点时不得删除 Timeline Clip。 |
| Blade/Split | 明确 blade 点击位置时作用于该位置命中的合法、未锁定 Clip；快捷键 Split 作用于 selected Clip 与 frame-aligned playhead。多选批量 split 只有在所有参与者可预见且整体原子时才可纳入第一代。 |
| Trim | 由用户抓取的 primary Clip 边缘决定；linked companion 同步参与。多选不隐式变成多边缘 trim。 |
| Move | 拖动 primary 带动当前明确选择集合，保持集合内相对偏移与 link；任一目标非法则整体不提交。 |
| Copy/Paste/Duplicate | P0 不提供；P1 依据 `OPEN-055` 只复制当前工程、当前 Sequence 的明确 Clip selection 及 linked companion。Paste 使用当前合法 target/playhead并分配新 identity；marker、track、group、effect 与跨 Sequence 复制不自动纳入首次范围。跨标签始终禁止。 |
| Undo/Redo | 应用级 Undo/Redo 不以 selection 或焦点领域为目标；依据 `OPEN-054` 作用于当前标签单一线性用户历史中最近可撤销/重做的已提交事务。正在编辑的未提交文本草稿只使用文本本地历史，不建立第二条 Project 历史。 |

### 5.3 焦点与标签切换

- `TE-REQ-031`：Timeline 或其非文本子区域获得焦点时，Delete、Split、Trim/Move 工具快捷键解释为 Timeline 命令；Preview 焦点解释 transport；Media 焦点解释 Media 操作；正在编辑的文本输入优先消费文字编辑、方向、Delete 与未提交文本草稿的本地 Undo/Redo。文本草稿历史不是第二条 Project 用户历史；文本提交形成持久 mutation 时仍按 `OPEN-054` 进入当前标签单一线性历史。
- `TE-REQ-032`：modal 对话框或正在确认的编辑绑定发起标签与事务；切换意图不得把结果提交给另一标签。
- `TE-REQ-033`：标签切换后 selection/focus 可以恢复该标签最近合法会话状态，但所有命令必须使用新标签 fresh 状态。旧标签 selection、drag、dialog 或 key repeat 不得继续执行。
- `TE-REQ-034`：active drag 期间冲突的 Delete、Split、Undo/Redo、zoom 和标签切换应禁用或先明确取消 drag；Esc 取消未提交反馈且 Project/history/dirty 不变。

## 6. Playhead、标尺与导航

- `TE-REQ-035`：标尺单击把精确、规范化后的时间作为 seek intent；不命中 Clip 也合法。标尺拖动或 playhead 拖动持续产生最新导航意图和明确位置反馈；轨道区域内的可见播放头线也可用鼠标定位和拖动，线两侧各 5 个逻辑像素为命中范围，悬停显示水平拖动光标，复用同一导航 owner，不改变 Clip selection、工程或 history。标尺及轨道内播放头连续拖动限制在 `[0, Timeline.duration]`：上限为所有轨道最后 Clip 的尾端，不包含尾部空白或 Marker，空 Timeline 为 0；越界时导航意图与临时指针反馈均停在边界，反向拖动可立即返回范围内。离散 seek 的既有尾部导航语义保持不变。
- `TE-REQ-036`：Timeline 导航只表达“用户想查看当前 Sequence 的某个节目时间”，不得指定 decoder、物理帧、线程或缓存对象。
- `TE-REQ-037`：快速连续导航以最新仍有效意图为准。迟到 frame、gap、error 或 finished 只有同时匹配发起标签、Sequence、Project/Preview generation 与最新 seek intent 才可显示。
- `TE-REQ-038`：切换或关闭标签后，旧 Timeline seek 结果不能投影到新标签或复活旧标签；切回原标签时使用其最近稳定 playhead 与当前 fresh 请求。
- `TE-REQ-039`：program playback 期间用户移动 playhead 后是暂停、继续播放还是进入 scrub，继续由 `OPEN-005` 的 Preview 详细需求决定；R1c 不把当前“seek 后暂停”实现提升为产品决定。
- `TE-REQ-039A`（播放头边缘跟随，2026-09-22 用户决定）：Timeline 在每标签 session-only 的 follow-ready 状态下观察当前 Program playback 的已接受 playhead；当 playback 正在推进且播放头到达最终可见编辑画布时间宽度的 `75%` 时，Timeline 平滑平移**水平**视口，使同一播放头回到该宽度的约 `35%`。跟随只改变当前标签 viewport offset，不改变 playhead、Project、history、dirty、revision、selection、zoom、navigation tail 或节目 EOS；不得由 QML timer、像素或第二 transport 真相推进播放头。暂停、用户主动滚动、缩放或开始 continuous scrub 时立即解除本轮 follow，且不把用户视口拉回播放头；下一次明确 Program Play/Resume/Replay 或被接受的离散 seek 重新进入 follow-ready。恢复播放后，若已接受的播放头位于可见编辑画布左侧之外，也须经同一水平平滑 pan 将其带回约 `35%`；接近工程起点时 offset 钳制到 `0`。暂停或 scrub 本身不触发回拉。切换/关闭标签、stale Preview 结果、seek/scrub 失败、renderer revoke 或不可表达的 viewport proposal 一律不滚动、不改变其它会话状态；只有匹配当前标签、Sequence、runtime、Preview generation 与已接受 Program position 的推进结果可触发跟随。
- `TE-REQ-040`：逐帧、Source/Program timecode、VFR/gap/无可见帧表达和 Source range 深度继续依赖 `OPEN-030`；Timeline 必须消费最终节目位置，不越权选择 Source/Preview 算法。

## 7. Timeline 滚动与缩放 — `OPEN-007`

### 7.1 已锁定产品行为

- `TE-REQ-041`：水平/垂直滚动与时间缩放只改变当前标签 Timeline 视图；不改变 Project、history、dirty、playhead 时间、selection 身份、Clip 边界或 marker 时间。
- `TE-REQ-042`：缩放只改变横向时间密度，不缩放轨高、文字、图标、trim handle 或焦点指示；linked card的`14` logical-px全卡高hit lane与居中的`4 x 30` logical-px视觉抓手保持逻辑像素稳定，不随zoom缩放；滚动后仍能定位全部合法时间。
- `TE-REQ-043`：鼠标、触控板、双轴 scrollbar 的 navigation 交互，以及快捷键和可见工具栏入口的 zoom 交互，必须分别遵循一致语义；普通滚动不被无提示劫持为 zoom。
- `TE-REQ-044`：缩放后 playhead、selection、Clip edge、marker 与 filmstrip 必须按同一时间映射对齐；旧 filmstrip 可先显示占位，但不能错位冒充 fresh 结果。
- `TE-REQ-045`：最小/最大缩放与极端时长必须保留可操作的 Clip/边缘和反馈；普通手动范围、步进、Fit 规则、导航增长与边界反馈由本节唯一 Timeline viewport policy 固定。Fit 不设置独立固定倍率范围：有限且底层可表达的范围必须精确Fit；不可表达或无可用 viewport 宽度时必须给出稳定边界反馈并保持全部 viewport/session 与 Project 状态不变。Performance 只引用该 policy 记录响应证据，不拥有 viewport 参数。
- `OPEN-007` 已锁定方案 A：时间密度连续变化；指针位于 Timeline 时以 pointer time 为锚点，否则依次锚定可见 playhead、viewport center。P0 同时提供 Fit Sequence 与 Fit Selection；Fit Sequence 覆盖当前 Timeline 可导航范围，Fit Selection 覆盖当前可解释选择范围，二者均不改变节目 EOS、Project、history 或 dirty。

### 7.2 唯一 Timeline viewport policy（revision 4）

本节是所有 Timeline viewport 参数的唯一 Product owner；所有 viewport、zoom、scroll 与 navigation tail high-water 状态均为每标签 session-only，不进入 Project 或 history。该 policy revision 为 `4`。

- 双轴生产 surface：Timeline 只使用 adapter 内的一对 Widgets `QScrollBar` 作为水平和垂直 scrollbar，并置于唯一 `QQuickView + QWidget.createWindowContainer()` 路径中。QML 不导入 Controls、不手绘 scrollbar，也不拥有 scrollbar 的范围、位置、可见性或启用状态；bar 的整数位置只是输入/反馈，不是 viewport 真相。
- 范围与 owner：水平范围来自当前标签的 navigation tail high-water；垂直范围只来自 immutable projection 的 `content_height`。linked Audio companion 继续属于同一张 composite card，不产生第二条轨道或第二个高度 owner。
- Overflow 与失效：只有对应方向发生 overflow 时，bar 才可见且启用。无 overflow、无 envelope、acceptance revoke、stale、关闭或 renderer failure 时，必须在同一轮隐藏并禁用对应 bar，且不保留任何 gutter。
- 稳定 gutter：先用真实 Widgets bar 的 gutter 求出稳定的可见 bar 集合，再由该集合计算最终 inner W/H 并生成 viewport proposal；不得先用临时集合发布 proposal。每个 `(acceptance, viewport revision, final inner size, visible bar set)` 组合最多生成一次异步 proposal；组合变化会使旧 proposal 失效，不得因 H/V 互相占用 gutter 发生振荡。
- 固定标尺与滚动内容：标尺在 inner viewport 顶部纵向固定，横向随时间 offset 滚动；轨道、card 和 tick 位于标尺下方的 body layer，受 body clip 裁剪并随垂直 offset 滚动。
- 播放头线连续覆盖：播放头指示头（handle）位于标尺层，播放头线（line）从指示头下端连续延伸至可见编辑画布底部；标尺与 body 交界处不出现断口；无论无轨、单轨、多轨垂直滚动或轨道下方存在空白，指针线均连续覆盖整个可见编辑画布高度，不随垂直内容滚走；水平滚动时与同一时间映射对齐；resize、轨道增删、缩放与滚动条显隐后均正确；不延伸到工具栏、轨头或 scrollbar，Clip 裁剪拉手保持命中优先级；其余可见播放头线两侧各 5 个逻辑像素内优先接受左键导航，线外区域不拦截 Clip、菜单与滚动操作；轨头及 scrollbar 不属于播放头命中区；不增加第二个播放头状态 owner。
- 最终尺寸重算：Fit、resize、zoom 和 navigation tail extension 都必须使用最终 gutter 后的 inner W/H 重新计算；既有两侧各 `32 logical px` 的 framing inset 保持不变，不能被 scrollbar gutter 取代或重复计算。
- 播放头边缘跟随：`TE-REQ-039A` 的 `75%` 触发线与约 `35%` 回置点均在最终 gutter、framing inset 和当前时间密度确定后的可见编辑画布内计算。视口平移消费既有 exact viewport proposal/acceptance 路径；“平滑”只描述连续、可见的 offset 过渡，不允许插值出未接受的 playhead 或绕过 current-tab/stale 校验。手动 navigation 或 scrub 解除 follow 后，现有 viewport 保持用户最后确认的位置。
- 输入映射：普通 wheel 保持二维 navigation，横向 delta 作用于时间轴、纵向 delta 作用于轨道；只有纵向 delta 时，Shift 将其映射到横向 navigation，原生横向 delta 始终作用于横向 navigation。Ctrl/Meta wheel 与 pinch 只改变连续时间密度并按既有 pointer anchor 计算；thumb drag 使用同一私有映射提交 viewport proposal；track click 使用向点击方向的一次 page-step，不跳到未接受的任意位置。
- Exact acceptance：bar 的整数位置不是 viewport 真相，必须使用单调且端点精确的私有映射（最小值对应左/上边界，最大值对应各自最大 offset）。bar action 在同一事件处理内以 exact current-tab acceptance 验证成功后才保留新值；失败、stale、revoke 或撤销时立即恢复最后 accepted 值，不建立延迟纠正路线。scrollbar pointer press 先进入 Timeline focus scope，不能产生 `FOCUS_OUTSIDE_SCOPE`；keyboard 与 accessibility 路径继续 `DEFERRED`。
- 以上 scrollbar、gutter、ruler 与 viewport 状态均不新增公开 API、Project/schema、history、dirty、selection、playhead、第二 renderer、第二 owner、第二 media feed 或 fallback。

- 默认视野与初始密度：新建或重开标签，在首次有效布局完成后，默认编辑画布可见时间跨度约为 120 秒（约 2 分钟），根据最终可用编辑画布宽度（扣除轨头、scrollbar gutter、两侧 framing inset）计算；不按素材长度自动 Fit（1 分钟素材在默认视野中约占一半宽度）；首次布局的暂态尺寸不固化错误倍率，初始化仅在首次有效布局时执行一次；后续导入、编辑、删除、切换标签、异步缩略图交付不重置用户 zoom；用户调整 zoom 后，窗口 resize 不得强制恢复 120 秒；切换标签保留每标签独立 viewport，关闭重开仍按默认规则初始化，不新增持久偏好或 schema。
- 基准与普通范围：`1x = 100 logical px/s`；为配合默认约 120 秒视野并保持连续放大与缩小可用，普通时间密度范围调整为 `0.01x–16x`（确保默认倍率位于普通范围内部，首次 Zoom In/Out 不跳变且正常 Zoom Out 可用）。`+/-` 是稳定步进，向外每次乘以 `1.2x`、向内每次除以 `1.2x`；普通边界处继续向外操作只给出边界反馈。
- Route 2：Fit 的时间密度可以位于普通 `0.01x–16x` 范围之外；低于 `0.01x` 时手动 Zoom In、高于 `16x` 时手动 Zoom Out，均按一个 `1.2x` 步进逐次向普通范围回归。继续向外操作只显示边界反馈，不提交会改变 viewport 的 proposal，viewport 保持不变。
- 连续输入映射：Ctrl/Meta wheel 的每个正/负 `120 angle-delta` 增量分别使时间密度乘以/除以 `1.2x`；pixel wheel 与 native pinch 按实际连续位移施加连续乘法比例，不做阈值量化；普通 wheel 仍只负责导航。
- Fit：Fit Sequence 与 Fit Selection 对目标有限时间范围进行精确Fit，内容屏幕映射左右各保留 `32 logical px`。Fit 使用实际可用 viewport 宽度减去两侧 framing inset 计算精确倍率，不设置独立固定倍率上限或下限；范围从 `0` 开始时左侧 scroll 语义仍为 `0`，framing 只属于 private viewport/projection visual。空 Sequence 的 Fit Sequence 范围固定为 `[0, 1s]`。无选择执行 Fit Selection 时返回 `NO_SELECTION`，并保持 viewport、zoom、scroll、navigation range/high-water 及其他 session 状态零变化。
- Fit boundary：当目标范围、计算结果或 viewport 尺寸不能被底层标量和可用宽度有限表达时，必须在 proposal 前检查 Qt/QML 实际消费的 `offset*scale`、范围端点映射、pixel scroll、content extent*scale 与可见几何；任何非有限结果都不提交 proposal，不改变 viewport、high-water、Project、history、dirty、revision、selection 或 playhead，只显示稳定的不可用边界反馈。
- Navigation range 与内容缩短重算：Fit Sequence 与普通 navigation 的基础范围至少覆盖 `max(program EOS/content, 当前合法 playhead)`。一次成功编辑使整个节目结束时间从 `old_end` 缩短为 `new_end` 后（结束时间使用现有唯一节目时间语义，纳入音频、字幕等全部有效内容）：
  - 若 `playhead > new_end`，移到 `new_end`；若 `playhead <= new_end`，保持原位；删除全部内容时回到时间 0；
  - 同步撤销由旧内容撑大的尾部导航范围，重新以当前新内容范围计算 high-water，必要时钳制 offset，并使被修正的播放头可见；
  - 不改变当前 zoom，保留至少一个可见视口所需空间；若播放头原在合法范围内且 offset 仍合法，offset 不无故跳动；
  - 该规则覆盖 Delete、Trim 缩短等所有导致节目缩短的成功编辑及 Undo/Redo；编辑失败、取消、stale 或 no-op 不触发；
  - 普通滚动、主动定位、播放或选择不得持续强制把用户拉回 EOS，用户仍可主动导航到节目结束之后；
  - 明确区分用户主动导航扩展与内容缩短后的范围重算，避免下一次普通 layout 恢复旧 high-water；导航与播放头调整属于既有 session owner，不增加第二次 Project mutation、额外 history entry 或 dirty 变化；播放头修正接通现有 Program Preview 协调路径。
- Navigation tail：右侧 navigation tail high-water 按每标签 session-only 维护；仅当用户主动向右导航越界时才扩展，单次扩展恰好增加一个当前 viewport 时间宽度与 `10s` 两者较大值，不因超大输入跨越多个扩展步长，超出新边界的请求钳制在该边界。左侧边界固定为 `0`，到达该边界只给出边界反馈。扩展 viewport 或 high-water 不改变 Project、history、dirty、revision、selection 或 playhead。
- 边界反馈：触达普通 zoom 范围边界、Fit 不可用边界、左侧滚动 `0` 边界或右侧导航扩展边界时，Timeline 显示简短状态反馈；该反馈不产生 Project、history、dirty、revision、selection 或 playhead 变化。

### 7.3 历史取舍记录

| 选项 | 行为 | P0/P1 与验收差异 | 历史/架构影响 |
| --- | --- | --- | --- |
| A 连续时间密度 | 触控板 pinch/受控滚轮连续缩放；快捷键与工具栏按稳定倍率步进；指针位于 Timeline 时锚定 pointer time，否则依次锚定可见 playhead、viewport center；P0 含 Fit Sequence 与 Fit Selection | 精细定位最好；必须验证连续输入、极端时长和锚点不漂移 | session-only scale/viewport；需要稳定 time-to-view 映射，不要求离散档位进入工程 |
| B 离散档位 | 所有入口只在有限预设档位间切换；锚定可见 playhead，否则 viewport center；P0 只含 Fit Sequence，Fit Selection 为 P1 | 更可重复、测试面较小，但触控板手感和精确构图受限 | session 保存档位而非连续值；后续 filmstrip 密度容易按档位预算 |
| C 混合离散吸附 | gesture 连续，停止后吸附最近档位；pointer 锚定；Fit Sequence/Selection 均为 P0 | 容易出现手势结束跳动，需额外验收吸附前后位置 | 同时维护连续反馈与档位规范，复杂度最高 |

**已锁定 A。** 普通滚轮/触控板滚动负责导航，带 zoom 修饰键的滚轮或 pinch 负责连续缩放，`+/-` 与工具栏负责稳定倍率步进；Fit Sequence 和 Fit Selection 均进入 P0。B/C 仅保留为历史取舍，不再构成实现或验收的权威可能性。

## 8. 第一代基础编辑闭环

### 8.1 共同前置与提交规则

- `TE-REQ-046`：Add/Append、Insert、Overwrite 只消费当前标签已提交、已确认且允许消费的 Asset/Stream 与可选 source range；Media 不计算 placement、目标轨、patch 或 link。
- `TE-REQ-047`：依据已锁定的 `OPEN-031` 方案 B，用户提供明确 source range 时必须严格使用该非空、精确范围；它须位于所有启用的 patched 分量各自合法范围内，并能按当前 Sequence edit rate 得到可解释的 Clip 映射。未提供明确范围时，只有当所有启用的 patched 分量存在唯一、共同、非空的完整合法 presentation range，才使用该共同范围；无法建立时阻止编辑并引导用户先在 Source Monitor 设置范围。禁止第一流、显示顺序、扩展名、各分量不同范围或其他 fallback。该要求只锁定 Timeline 消费政策，不决定 Source Monitor 控件或 transport；非法范围在 Project mutation 前拒绝。
- `TE-REQ-048`：source patch 决定本次参与的视频/音频源分量及目标轨；track target 只提供 Timeline-local 命令目标/受控默认，不得暗中重写显式 patch。
- `TE-REQ-049`：linked A/V placement、move、trim、split 与 delete 以用户可见关系为一个原子编辑；任一成员的轨道、source、collision 或 lock 校验失败，全部不变。
- `TE-REQ-049A`：用户执行明确的“解除音画关联”时，操作对象是当前完整 linked A/V pair；成功后保留两个现有 Clip、各自 Track、当前时间范围、source mapping 与媒体引用，只删除两者的关联。它不提取或复制音频、不创建新 Asset、不删除任一成员，也不改变该Audio Clip对节目的贡献、操作前后的可听结果、audio mix、mute/solo 或 source patch。解除关联与其 Undo/Redo 各自是一个可理解的 Project mutation，保存重开后保持结果；任何成员 stale、locked 或无法证明完整 pair 时整个操作拒绝且不留下半解除状态。
- `TE-REQ-050`：一次用户提交只产生一个可理解 history entry。实时 drag/trim 中间反馈、snap 候选、对话草稿和 seek 不产生 history。
- `TE-REQ-051`：编辑成功后 selection、playhead 与视口按各操作的明确规则保持或更新；它们自身不进入历史。失败时三者与 Project/history/dirty 均保持提交前状态，错误说明阻塞对象和恢复动作。

成功后的会话反馈固定为：Add/Append/Insert/Overwrite 选择本次新建的 linked pair 或单 Clip，primary 优先为用户直接提交的视频分量、否则为首个实际分量，并把焦点交给 Timeline；move/trim 保留仍存在的 selection；split（含 Blade）保留左侧原 identity，但仅选择新建右侧 Clip 并将其设为 primary，后续 Delete 只作用于右侧；delete 清除已删除对象并保留其余仍有效的多选。上述操作均不自动移动 Program playhead；视口只做足以让主要结果可见的最小滚动，不改变 zoom。

### 8.2 Append、Insert 与 Overwrite

- `TE-REQ-052`：Append 把已 patch 的源分量放到当前 Sequence 节目内容结束时间；尾部 marker 或位于节目 EOS 之后的 playhead 不改变 Append 起点。多条目标轨共同使用同一节目起点。目标轨未准备、锁定、发生 collision 或 source range 非法时整体拒绝。
- `TE-REQ-052A`：Add 由用户在正式 Media Panel 拖动当前工程已提交 Asset 到可见 Timeline 轨道发起，鼠标落点唯一决定精确帧时间与直接放置分量的目标轨。内容放入该轨合法空白区间；不移动、不覆盖既有 Clip，也不把落点静默改为节目 EOS 或 Program playhead（那是 Append）。该 Asset 的显式 source patch 决定参与分量与各自 stream；伴随分量目标复用唯一 target 解析规则，不按第一轨或 ordinal 猜测，目标不唯一时引导用户在 Source Monitor patch 区域明确选择。source range 与选流按 `TE-REQ-046`/`TE-REQ-047` 消费被拖 Asset。任一参与轨 collision、locked、缺轨/不兼容、范围或 stream 无法证明时整体拒绝且不留下半 pair/半事务；成功时一次原子提交、一个 history entry 并造成 dirty。拖动期间只显示与最终 placement 一致的目标轨/时间/合法反馈，不写 Project/history、不创建临时真实 Clip 或 Track；拖动期可另有一张跟随指针的只读预览卡片，只说明“正在拖什么”（代表缩略图与省略后的名称），不表达合法性、目标轨、时间或时长，这些仍由 placement ghost 唯一表达，进入 Timeline 编辑画布后该卡片隐藏并由同一 placement ghost 以接近最终 Clip 卡面的外观呈现（轨道、时间、宽度、参与分量与合法性仍全部来自既有 app placement 投影），移出画布后恢复；取消或结束时该卡片与 ghost 立即移除；Esc、拖出、切标签、关闭标签、换源或 renderer 失效可取消且零副作用；跨标签拖放始终拒绝。真正零轨（完整 `timeline.tracks` 为空）时拖动期 ghost 在编辑画布内纵向随鼠标自由移动并按画布上下界夹取，不固定于画布顶部；该纵向位置仅为拖动期展示，不表示也不创建真实轨道、不进入 Project/schema/history，松手后仍由 app 计划按默认所需轨道落卡且纵向预览位置不作为新轨道坐标。ghost 必须明确表达“将在新建默认轨道放置”，不得让用户以为指针处已存在一条真实轨道。横向精确 release 时间、时长、参与分量与合法性仍与 app 计划逐值一致，时间尺、轨头/gutter、工具栏与画布外仍非合法落区；已有轨道（含仅字幕轨等完整 tracks 非空）时仍按鼠标悬停的兼容真实轨道贴轨预览与放置，不强制回第一轨、不改变现有多轨/主轨磁性规则；轨道集合之外的可见空白画布按 §22 的新建副轨区域处理，仍不把轨内 gap 当作建轨请求。
- `TE-REQ-113`（空 Timeline 的主轨顺序放置）：当完整 `timeline.tracks` 为空时，Media Panel 首次拖入的 Video 分量必须从精确 `Time.zero()` 开始，并在同一事务内创建默认 Video 主轨（linked A/V 按现有规则同时创建所需 Audio companion 轨）。后续 Media Panel 拖入的素材若目标仍是该主轨的顺序追加上下文，必须自动吸附到主轨当前节目内容 EOS，紧邻前一 Clip 放置，不使用鼠标横向位置制造 gap；linked companion 使用相同节目时间范围。该规则只适用于 Media Panel direct Add，不改变 Source Insert、Overwrite、显式目标轨放置或 Timeline 内已有 Clip Move。
- `TE-REQ-114`（副轨范围）：已有副轨的纵向目标拖放与跨轨 Clip Move 保持既有规则。Media Panel 拖入已有轨道时按兼容轨、source patch、companion 唯一性、lock、collision 与 sync-lock 规则处理；拖到轨道之外明确的新建区域时，按 §22 的 `TE-REQ-115`–`TE-REQ-119` 预览并原子创建 Video/Audio 副轨（已实现）。显式 Track Add 仍保留；字幕轨正式新增入口、副轨独立磁性排列开关、B-roll/字幕/配音依附模型与批量自动建轨不属于本增量。

  **空 Timeline 例外（本增量）**：仅当当前 Project 的 `timeline.tracks` 为空时，同一 Add 允许在松手时自动创建实际参与分量所需的 Video/Audio Track，并在同一 `ProjectSession` transaction、同一 history entry 中完成建轨与落卡：单一已确认视频+音频创建 Video+Audio 两轨并放入共享范围的 linked A/V pair；Video-only、No Audio 或 Audio-only 只创建实际启用分量所需的轨。接受的放置区域是真实 Timeline 编辑画布，时间尺、轨头、工具栏和其他面板都不接受落卡；轨道命名、identity、顺序与默认 lock/sync lock/mute/solo 复用既有 Track Add 规则，不引入第二套默认值。ghost 的合法性与宽度、承诺的分量与最终提交使用同一 app 有效范围/参与分量投影（显式 Source In/Out 优先于唯一共同范围），范围或分量无法证明时 ghost 不显示合法。空 Timeline 判定必须基于完整 `project.timeline.tracks`（包含非音视频轨，如字幕轨），不得只凭过滤后的可见音视频轨集合为空；app 命令入口与拖动期 ghost 都适用该完整判定。editing 只保留通用的原子组合能力；app 最终 gate 的完整规则（包括 §22 非空新建区域）见 Workspace Lifecycle §28.13。只要 `timeline.tracks` 非空且落点不在 §22 的新建区域，仍按既有目标解析，不在任意空白处自动补轨；`TE-REQ-016` 的显式 Track Add 仍是用户主动新增轨道的通用路径。空 Timeline 建轨不绕过 locked/collision/不兼容/缺伴随目标：这些情形在空 Timeline 下不存在既有目标轨，但 `TE-REQ-021A` 的分量、stream 与范围校验仍整体拒绝并零副作用，且不因空 Timeline 忽略用户明确关闭的音频分量。
- `TE-REQ-053`：依据已锁定的 `OPEN-031` 方案 B，Insert 在明确 record time 放入 source range；patched 目标轨从 record time 起的后续内容及启用 sync lock 的相关轨道参与同量时间位移，关闭 sync lock 的非 patched 轨道不被暗中移动。所有位移保持精确时间与 linked A/V 语义；任一参与轨道 locked、collision 或无法保持原子关系时整体拒绝。
- `TE-REQ-054`：Overwrite 在明确 record time 替换 patched 目标轨上与插入范围相交的节目内容，不移动插入范围之后的内容；被覆盖 Clip 的分割/删除结果必须可预见，locked 参与者导致整体拒绝。
- `TE-REQ-055`：Insert/Overwrite 的 record time 默认可来自 Program playhead；当用户设置了 explicit record In/Out 时，record time 严格使用该 record range（见 `TE-REQ-090`–`TE-REQ-094`）。Source range 与 Program playhead 始终分离。
- `TE-REQ-090`：Source In/Out 与 Record In/Out 是两个独立范围：前者是 source presentation range，后者是 Program/Timeline 节目位置 range。Record In/Out 是当前标签的 session-only 状态，不进入 Project JSON、history、dirty 或 Project revision；切换标签保留各自范围，关闭重开丢弃。时间必须使用精确 `Time`/`FrameRate`/`TimeRange`，禁止 float 秒、像素或显示序号。
- `TE-REQ-091`：三点编辑在 Source In/Out 已确定且恰有一个 Record 点已设置时，按精确 source 时长与当前 Sequence edit rate 帧对齐推导缺失的 Record 点（缺 Record Out = Record In + 源时长；缺 Record In = Record Out − 源时长）。推导值必须非负且帧对齐；越界或非帧对齐时结构化拒绝并保留用户已设范围，不修正、不圆整、不交换。
- `TE-REQ-092`：四点编辑在 Source In/Out 与 Record In/Out 同时确定时，Insert 与 Overwrite 均要求 source 时长等于 record 时长。两者不等时按结构化错误整体拒绝，不静默改变任一用户范围，也不以速度、变速或 conform 改写用户范围时长（clip 内部最近帧 conform 仍按既有规则）。
- `TE-REQ-093`：无 Record 点时 Insert/Overwrite 按 `TE-REQ-055` 使用当前 Program playhead；有 Record 点时使用推导或明确的 Record In 作为 record time。Program playhead、marker、Timeline EOS、Timeline viewport 或拖放落点都不得冒充缺失 Record 点。Insert 只在 record time 放置，Overwrite 的替换范围为 `[Record In, Record In + source 时长)`（四点等时长时即 `[Record In, Record Out)`）。
- `TE-REQ-094`：三点/四点编辑复用既有单一 `ProjectSession` 原子事务与 `TE-REQ-049`–`TE-REQ-051`、`TE-REQ-053`–`TE-REQ-054` 的目标解析、linked A/V 原子性、locked/collision/source/stale 整体拒绝、一次 history entry、selection/focus/playhead/viewport 规则与 Program fresh refresh；不新增第二套 source/record range、Router 或 placement owner。

### 8.3 Move、基础 trim、blade 与 delete

- `TE-REQ-056`：基础 move 改变明确 selection 的 Timeline placement，可跨兼容同类轨；保持 source mapping、选中集合相对位置与 linked A/V 同步。它不自动 ripple；目标 collision、负时间、不兼容轨或 lock 使整个 move 拒绝。基础 body Move 按连续 pointer 位置自由绘制：`free drag visual` 的 primary 卡片按鼠标连续 X/Y 绘制，X 只受 Timeline `0` 约束，Y 连续经过每条轨道（包括 locked、kind 不兼容或 collision 的轨道），不得跳过、粘住上一合法轨或停在原始空隙边界；Timeline `0` 是唯一拖动期硬边界，collision、lock、kind 不兼容与离散空隙都是 release candidate 阶段判断，不得作为整个手势的 hard-stop。拖动使用三个分离状态：`hovered track` 只由 pointer hit 决定；`free drag visual` 由原始 pointer 位置绘制；`commit candidate` 由 app 对当前 hovered track 与当前精确帧时间的 final-state 结果计算（兼容性、lock、collision、magnetic/snap）。非法候选复用既有 rejection 视觉但不回退卡片，移回合法范围即恢复；按住期间不修改 Project/history/dirty/revision。轨道集合之外、时间尺以下且 gutter 以右的空白编辑画布允许已有 Video/Audio Clip 创建同类副轨，细则见 §24；标尺、轨头/gutter、滚动条、装饰缝隙与窗口外仍为禁区，hovered 与 commit candidate 均为空，松手整体取消且零副作用，不允许回退到原始/上一合法轨道；重新进入合法轨后恢复候选并正常提交。press 冻结 selection 闭包、members、source tracks、兼容且未锁定的候选目标轨集合与 revision，但不冻结“包含原始位置的单个连续空隙”，也不以单一时间区间硬停止整个手势。release 只按当前 hovered track 与当前 pointer 精确帧时间构一次 Move intent：app 用与提交完全相同的 selection closure 构造精确 `MoveClipsEdit`，并由同一 final-state collision owner 判定；兼容、未锁定且所有参与 Clip 最终范围无 collision 时提交该精确结果；hovered 轨道 locked、kind 不兼容、负时间或任一成员 final-state collision 时整体结构化拒绝并回原位，零副作用；不得自动改到最近空隙、前后边界、上一合法位置或相邻可用轨，也不得提交到最后合法候选。跨兼容轨 move 由`IMPL-TIMELINE-CROSS-TRACK-MOVE-056 = Accepted`（自动回归已通过）实现：纵向换轨只作用于 pointer primary，linked companion 与其余多选成员保持各自原 Track（磁性主轨 Move 移出的 linked companion 按 `TE-REQ-104` 移到目标 Video 轨真实配对的副音频轨），所有参与成员使用同一个精确 Timeline 时间增量；linked pair 保持 link、source mapping、共同时间关系与原子性；不通过 ordinal 配对或不可见换轨修改隐藏 Audio Track。每次成功 release 只产生一个 ProjectSession history entry，支持 Undo/Redo。批量提交唯一 owner 为 Core `move_clips` batch primitive 与 editing `MoveClipsEdit`，单项`MoveClipEdit`只归一到同一 primitive，不顺序调用单 Clip move 制造中间状态；UI 不拥有第二 planner、第二校验或 fallback。007H 形成的“同轨 body move 整个手势持续 hard-stop 到最近合法边界”已由本 free drag visual 显式 supersede，仅 Timeline `0` 仍是拖动期硬边界。
- `TE-REQ-057`：基础双向 trim 支持从 Clip 左/右边缘向内或在可证明 source/轨道空间内向外延伸；linked A/V 保持共同节目范围和可解释 source 对应。pointer 越过当前手势开始时可证明的 source、collision 或最小时长边界时，单张composite card的transient几何与底层两个Clip的proposal必须共同硬停止在最近合法边界，不得先跟随pointer形变再在释放时回弹；释放提交该边界且只产生一个history entry。pointer越界本身不是校验失败；若手势期间Project/lock/图结构失效，或最终校验仍失败，则整体取消且Project/history/revision不变。该行为只依赖press起点与release/latest pointer位置，不要求卡预先选中，也不暗中变成roll/ripple trim。
- `TE-REQ-057A`（Slip，`OPEN-043`后续P1增量）：slip 在保持目标 Clip 的节目位置、时长、Track 与 link 关系不变的前提下，只把 source 窗口的 in/out 按同一精确增量移动。linked A/V pair 的两个成员共同移动同一 source 增量，保持音画相对同步与共同节目范围。source 窗口必须始终位于可证明的 source range 内；越过 source 起点或已知 Stream 时长、非 MediaClip、linked 成员未走 pair 入口、或任一成员 Track locked 时整体拒绝，Project/history/dirty/revision/selection/playhead 不变。slip 不改动其他 Clip、不改变节目内容结束时间、不参与 sync lock 位移，也不使用 Snap 吸附。一次成功 release 只产生一个 history entry；Undo/Redo、Save/Reopen 与 linked 原子性同基础 trim。
- `TE-REQ-057B`（Slide，`OPEN-043`后续P1增量）：slide 在保持目标 card 自身 source mapping 与时长不变的前提下，按精确 Timeline 增量移动其节目位置；每个被 card 占用的 Track 上，紧邻的左侧 Clip 在共享切点改变 end、紧邻的右侧 Clip 在共享切点改变 start，两侧 source mapping 随边界调整。左右相邻的外侧边界固定，因此节目总时长与节目内容结束时间不变。缺少任一相邻 Clip（gap、Sequence 起点或节目内容结束时间）、两侧不足一帧、相邻 source handle 越界、相邻为 linked 成员而其 companion 不在同一侧参与集合中、或任一参与 Track locked 时整体拒绝，Project/history/dirty/revision/selection/playhead 不变。slide 只在同一 Track 内移动目标 card，不改轨、不参与 sync lock 位移、不位移其他内容；它复用当前每标签 Snap 开关、`Alt` 临时反转与既有目标反馈，并同样支持取消与 stale 零副作用。一次成功 release 只产生一个 history entry；Undo/Redo、Save/Reopen 与 linked 原子性同基础 trim。
- `TE-REQ-058`：blade/split 只在 Clip 严格内部的合法帧边界成功；边缘、gap、EOS、locked Clip 或 source mapping 不可证明时不产生零长 Clip 或 history entry。linked pair 一次分割并保持两侧关系。
- `TE-REQ-058A`（直接入口）：播放头处的单次分割与删除片段必须在 Timeline 工具区各有一个显式入口，与 Product > Edit 的 `QAction` 和 `Ctrl+B` 共用同一命令、enabled/reason 与事务。显式点击这两个入口即建立 Timeline 命令语境（等价于把焦点移入 Timeline），不要求用户先点击标尺，且不改变播放头或 selection；普通分割不改变 Blade（切刀）模式。文本/IME 输入焦点下的 Delete、Space、Ctrl+Z 仍由输入控件优先处理。规则与证据见 [Desktop UI Foundation §4.1](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md#41-主窗口线框) 与 [基础剪辑交互调查 §7.1](DESKTOP_EDITING_INTERACTION_AUDIT.md#71-时间线直接分割与删除)。
- `TE-REQ-059`：基础 delete 删除明确 selection 并留下 gap；不自动 ripple。linked companion 共同删除；任一锁定成员或引用约束失败则全部不变。
- `TE-REQ-060`：同轨 Clip collision 不被静默层叠、覆盖或挪位。只有明确 Overwrite、Insert/ripple 或未来允许同轨重叠的独立领域语义才能改变此底线。
- `TE-REQ-124`（跨轨 Move 后清理本次变空的源轨）：一次成功的跨轨 Clip Move 必须在同一最终计划内检查“移动前实际包含被移动 Clip 的源轨”；若这些源轨在 Move 后变空，则在同一个 `ProjectSession` transaction、同一个 history entry 中删除它们。多个参与源轨同时变空时按移动前的稳定轨道原顺序原子删除。目标轨、仍有 Clip 的源轨、以及原本就空且未参与本次 Move 的轨道一律保留。显式 V/A 配对（§25）的端点轨道不因本次 Move 变空而被删除：配对是独立于 Clip 的持久用户意图，保留空配对轨与其配对关系，从而支持 `V1/A1 -> V3/A3 -> V1/A1` 的可逆拖放；未配对的变空源轨仍按本条删除。same-track Move、取消、拒绝、stale、collision 与 Media Panel drag 不触发清理。若被清理轨是 main video track，复用现有 Remove Track 规则在同一事务内清除 `Sequence.main_video_track_id`，不自动猜测或提升新主轨。Undo 一次恢复精确轨道 identity、顺序、主轨身份与 Clip 原位置；Redo 再次完成移动与清理。不新增持久 provenance 字段，不区分手工轨/自动轨，不后台扫描空轨。

### 8.4 `OPEN-031` 历史取舍记录

| 选项 | P0 范围 | 用户体验与验收差异 | 历史/后续架构影响 |
| --- | --- | --- | --- |
| A 最小确定性 | Append；Insert只移动 patched 目标轨；Overwrite替换 patched 轨；单选基础 trim/blade/delete；snap只到playhead/Clip edge；sequence marker仅名称 | 可完成基础闭环，但 sync lock、marker吸附与专业多轨Insert解释较弱 | 历史条目最小；后续升级会改变 Insert 参与范围 |
| B 专业基础 | Append/Insert/Overwrite；source patch + target；Insert由patched轨开始并让启用sync lock的相关轨参与；linked A/V；多选move/delete；双向trim；blade；snap到playhead/Clip edge/Sequence start/节目内容结束时间/marker；sequence point marker含名称/颜色 | P0 专业语义较完整；须覆盖多轨原子性、锁与同步矩阵 | 需要统一事务表达，但不预选 owner/API；与 P1 ripple/roll 有自然边界 |
| C 完整源/录制编辑 | B 加 source/record In/Out 的三点/四点决策、多轨批量blade、可配置snap target、marker详情与更完整工具模式 | 操作最专业，但与 `OPEN-030` Monitoring 深度强耦合，P0 评审和实现面最大 | 提前要求更完整 Monitoring/历史/命令模型 |

**已锁定 B。** P0 权威范围包含专业基础编辑、多选、框选、sync-lock Insert 参与、Sequence start/节目内容结束时间与 marker snapping，以及带名称/颜色的 sequence point marker。A/C 仅保留为历史取舍；C 中完整 Monitoring 深度未被纳入，`OPEN-030` 的 Preview/Monitoring 部分继续待决。Source/Record In-Out 与三点/四点编辑由 2026-09-22 增量扩入（`TE-REQ-090`–`TE-REQ-094`），不等于完整 C 方案或多轨批量 blade、可配置 snap target、marker 详情与更完整工具模式。

## 9. Snapping 与 Marker

### 9.1 Snapping

- `TE-REQ-061`：snapping 有明确开关和 checked 状态；开关属于每标签会话或应用偏好，不修改 Project、history 或 dirty。
- `TE-REQ-062`：按住约定修饰键临时反转当前 snapping 状态，release 后恢复；反转只影响当前 gesture，不修改保存的开关。
- `TE-REQ-063`：依据已锁定的 `OPEN-031` 方案 B，P0 吸附目标包含可见 playhead、可见/参与轨上的 Clip edge、Sequence start、节目内容结束时间以及可见 sequence point marker。除此之外的目标必须在后续要求中显式纳入；不得存在不可见或无法解释的隐藏吸附。
- `TE-REQ-064`：进入吸附范围时显示目标类型、目标时间和被移动/裁剪边缘的反馈；提交时间必须与反馈一致。不可见、被过滤、无权影响或无法解释的隐藏目标不得吸附。
- `TE-REQ-065`：吸附阈值以一致指针体验表达，不进入工程时间；缩放变化后阈值不能导致工程时间漂移。具体像素/设备阈值由 UI/Performance 后续设计。

### 9.2 Sequence marker

- `TE-REQ-066`：P0 marker 是当前 Sequence 拥有的单点 marker，至少具有精确时间、可见名称和受控颜色；可以新增、选择、移动、重命名、改色和删除。
- `TE-REQ-067`：sequence marker 是持久工程内容。新增、移动、重命名、改色、删除均造成 dirty，并作为各自一个可理解事务进入 Undo/Redo；selection/hover 不造成 dirty。
- `TE-REQ-068`：依据 `OPEN-056`，marker 可以位于 gap、Clip 边缘、节目 EOS 或节目内容结束时间之后，但必须是非负、合法帧对齐的 Sequence time。尾部 marker 不延长节目内容、不制造黑场输出，也不阻止删除、move 或向内 trim 最后内容。编辑使 marker 位于新的节目内容结束时间之后时，marker 保持原绝对 Sequence time，不被静默删除、移动或钳制；Timeline 与 playhead 仍可导航到它。空 Sequence 也可以拥有 `0` 之后的合法 marker。
- `TE-REQ-069`：clip marker、range marker、章节/评论/审核 marker、marker payload 和批量管理不隐式进入 P0；它们属于后续 Timeline/Interchange/Collaboration 需求。

## 10. Undo/Redo、dirty 与失败原子性

### 10.1 `OPEN-054` 单一线性用户历史

- `TE-REQ-070`：P0 每个工程标签拥有一条焦点无关的单一线性 Project 用户历史。用户只看到当前标签的应用级 Undo/Redo；history 不持久化、不跨标签共享，关闭重开后为空。Timeline、Media、Preview、AI 等领域焦点变化都不改变下一项可撤销/重做事务；未提交文本草稿的控件本地历史不属于 Project mutation，提交后仍进入这条单一序列。
- `TE-REQ-071`：保存不是可撤销编辑，不截断 history。保存只推进完整 Project 的 clean baseline；保存后继续 Undo/Redo 时，dirty 由当前持久内容与该 baseline 是否规范等价决定。
- `TE-REQ-072`：Undo 回到保存快照时 clean；继续撤销到保存前的另一内容时重新 dirty；Redo 再回保存快照时再次 clean。不能只用 Timeline history cursor代表完整 document dirty。
- `TE-REQ-073`：Undo 后提交新编辑会丢弃 redo branch；如果保存基线位于被丢弃分支，只有当前 Project 规范内容仍等于最近成功保存快照时才可 clean。
- `TE-REQ-074`：Timeline编辑、正式Import、Relink、Replace、Stream重选、marker/track持久变化及未来已接受的AI mutation，按成功提交顺序进入同一用户Undo/Redo序列，并以用户能区分的事务名称和影响摘要呈现。不存在Accept Current Media事务。P1增加可视历史面板，但过滤、定位或摘要展示不改变单一线性Undo/Redo顺序。
- `TE-REQ-075`：事务 apply、undo、redo 任一步失败或发现参与对象/Project revision 已变化时，Project、history cursor、redo branch、dirty 和 selection 都保持操作前状态；不得部分回放。

内部 history owner、command、transaction、revision 和 API 留给后续 Architecture/Contract；`OPEN-054` 只锁定用户可观察顺序、原子性与 dirty 一致性。

### 10.2 `OPEN-054` 历史取舍记录

问题：R1b 已锁定 Import 是 Project Undo/Redo 事务，而当前稳定实现只有 Timeline Clip history。需要决定用户看到的跨领域顺序，但不能在 R1c 选择内部 owner 或 transaction 类型。

| 选项 | 用户行为 | P0/历史一致性 | 后续架构影响 |
| --- | --- | --- | --- |
| A 每标签单一线性 Project 历史 | 所有已提交持久 mutation 按发生顺序进入同一 Undo/Redo；焦点不改变下一项 | 最容易预测，Import -> Timeline edit -> Replace 可按反序逐项撤销 | 需要让多个领域提交同一用户序列，但不要求它们共享内部命令实现 |
| B 按领域分栈、焦点敏感 Undo | Timeline、Media、AI 各自回退最近本领域事务 | 实现可分离，但同一快捷键结果取决于焦点；dirty、redo branch和跨领域依赖难解释 | 多 owner/多 cursor 协调复杂，容易与 R1b Import 历史产生冲突 |
| C 单一线性历史 + P1 可视历史面板 | P0 行为同 A；P1 提供按领域过滤、定位和摘要，但 Undo 仍按全局顺序 | P0 一致且为专业审计留入口；P1 额外产品面 | 需要稳定事务摘要与影响信息，但不预选序列化或 API |

**已锁定 C。** P0 采用 A 的单一线性、焦点无关行为，P1 增加可视历史面板，但 Undo/Redo 顺序仍保持单一线性。A/B 仅保留为历史取舍；尤其 B 的按领域分栈、焦点敏感 Undo 不再是权威可能性。该决定不选择内部 history owner 或事务实现。

## 11. Offline、changed 与 unverified Media

| 状态 | Timeline 中的结构编辑 | 画面/声音与交付 | 恢复后观察 |
| --- | --- | --- | --- |
| offline | 已存在 Clip 仍显示占位、可选择；凡仅依赖已持久结构即可证明的 move、向内trim、split、delete、marker与轨道操作允许。需要读取源媒体或证明新增source范围的操作明确阻塞 | Program Preview/Export 对受影响内容明确阻塞或错误，不用旧缓存冒充；Source恢复走严格Relink | 成功Relink后使旧frame/filmstrip失效，按新位置和同一预期revision重建 |
| changed | 已存在 Clip 不被静默改写；结构编辑可基于未改变的Project语义继续，但受影响内容持续标记，不能把新字节当作既有节目 | 未明确Replace/恢复原文件前，Program Preview/Export阻塞；旧图不冒充当前 | Replace成功后所有受影响映射、frame与filmstrip按新media revision失效并重建 |
| unverified | 已存在合法Project结构可显示和选择；fresh完整observation与严格binding通过时允许Add。结构编辑不得被解释为建立baseline | 持续标识；consumer能力满足时Source/Program Preview/Export允许 | fresh observation只更新可重建投影，不创建/移动Clip、不修改Project/history/dirty/revision |
| decode failure | 结构编辑不依赖解码时可继续，Clip显示区别于offline/unverified的占位 | Source/Program/filmstrip按失败范围显示Retry/Details；Export preflight明确失败 | fresh decode成功只更新可重建投影，不dirty |

- `TE-REQ-076`：offline/changed/unverified Clip 仍保留 identity、轨道位置、source mapping 摘要与可选择性；不能因画面不可用让结构消失或变成不可编辑黑盒。
- `TE-REQ-077`：Relink、Replace 或 Stream 重选成功后，Timeline 从同一 Project 观察 Asset/Stream/revision 变化并重建投影；R1c 不设计通知协议或 schema。
- `TE-REQ-078`：媒体 revision 改变期间，所有 thumbnail/frame/waveform/analysis 结果必须 stale-safe；旧缓存可以被丢弃，不能使 Project dirty。

## 12. Timeline filmstrip 产品语义

- `TE-REQ-079`：filmstrip 只服务 Timeline Video Clip 的内容识别，基于该 Clip 已确认视频 Stream、精确 source mapping 与当前可见 Timeline 范围；不能直接复用 Media representative thumbnail 冒充。
- `TE-REQ-080`：filmstrip 随 viewport 可见范围、zoom、trim、未来 speed/time mapping 改变而重新采样；普通 move 保持 source mapping时可以复用有效样本，但必须在新位置准确对齐。
- `TE-REQ-081`：每个采样画面必须能解释其 Timeline time 到 source presentation time 的映射；VFR/unknown cadence 不伪造 CFR frame number，source offset 必须参与映射，display transform 必须应用。
- `TE-REQ-082`：gap 不绘制素材画面；offline、unverified、changed、unbound、binding mismatch 与 decode failure 使用可区分占位/状态。占位不能清除错误，也不能冒充成功解码。
- `TE-REQ-083`：filmstrip 请求至少绑定工程标签、Sequence、Clip identity、Project/媒体 revision、已确认 Stream/binding、source mapping、可见范围、zoom/显示规格与请求 generation。任一变化后迟到结果必须拒绝。
- `TE-REQ-084`：Clip 被 trim、split、delete、Replace、Stream 重选，标签被切换/关闭，或 Sequence 被未来切换后，旧结果不得写入已变化 Clip、错误的 split side 或当前标签。
- `TE-REQ-085`：filmstrip、waveform及其cache是本地、可清理、可重建状态，不进入 Project、history 或 dirty；结果缺失、stale或缓存失败时显示诚实占位，不阻止结构编辑，也不拆散仍有效的linked组合视觉。
- `TE-REQ-086`：filmstrip与waveform的采样密度、跨 Clip/标签复用、分辨率、DPR、降级、内存/磁盘预算和性能阈值留给后续 UI/Architecture 与 Performance 需求；R1c 只固定可观察正确性、映射归属、组合呈现和 stale 边界。

### 12.1 连续影片带与渐进取样

以下条款细化`TE-REQ-079`–`TE-REQ-086`，共享取样与编码关键帧边界见[Media §11.5](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#115-共享媒体取样与证据复用)。本节不改变既有媒体owner或Qt单一render-envelope边界，不表示filmstrip已实现。

- `TE-REQ-120`：可见Video Clip应按自身source mapping显示连续采样画面，空间不足时减少样本并保留名称、选中态与编辑命中面；被上层视频遮挡的Clip仍展示自己的素材，不使用Program合成画面代替。linked A/V继续使用同一composite card，不因影片带增加第二Audio卡。
- `TE-REQ-121`：打开工程、滚动与缩放时，卡片结构、选择与合法编辑不等待影片带完整生成。可见区域优先以附近关键帧临时图铺满，再自动替换为准确时刻的图片；临时图须有可见状态标记，不改变请求时刻、剪辑与播放精度。已有图片只有在新时间映射与生成条件仍可证明有效时才可继续使用，否则显示诚实占位。滚动不应改变同一Clip在相同zoom下既定取样位置；不得以生成整个素材的影片带作为显示当前区域的前提。
- `TE-REQ-122`：Move可在source mapping不变时复用样本，但须在新节目位置正确排列；Trim、Slip、Split等已交付编辑后按新范围重新接受样本，不能把旧请求结果贴到错误Clip或split side。源offset、conform及display transform必须参与正确映射；未来speed/time mapping接入时沿用该要求，本条不新增变速能力。
- `TE-REQ-123`：快速滚动、缩放、切标签、关闭、媒体变更及Preview/Export竞争期间，派生工作有界，等待/失败/降级可辨，迟到结果不回跳覆盖当前画面；取消和清缓存不阻塞已合法的结构编辑。具体采样密度、尺寸/DPR、批量策略、内存或磁盘缓存范围及预算仍由`TE-REQ-086`所指设计确定，不在此锁定线程数、数据库、provider或固定性能阈值。
- `TE-REQ-124`（2026-11-05）：用户连续滚动、缩放、拖动或播放时，交互不得等待派生媒体队列：当前视口与当前交互优先；已撤销的格不得继续解码；正在进行的旧视口精修必须能让出新视口所需的临时图；可证明有效的既有图片继续显示并在原位替换，媒体变化或来源失效时诚实撤销。可返回已加载区域时，有效缓存立即可见。本条不锁定线程数、缓存字节或 provider，也不降低最终准确取样、播放或导出口径。

音频波形（waveform）用户结果：可见的 linked A/V composite card 在影片带之上以卡面下部约40%可用高度的连续填充峰值包络叠加显示其 linked Audio member（在标准64 logical-px轨高下波峰可用高度不低于20 logical px，对更矮卡片按实际高度安全夹取不越界）；基线靠近卡底、单边只向上展开，每个时间桶取 `max(|min|, |max|)`，负向瞬态与静音线清晰可读。独立 Audio Clip 在其卡片可用区域内以水平中线绘制上下双边包络，分别保留真实 `min`/`max`，不强制镜像对称。两种外观消费同一份底层峰值数据，因此 Unlink 后切换为双边、Undo 后恢复单边，仅呈现方式变化不触发重复媒体解码，也不改变 source mapping、内容或声音。首版使用固定振幅比例，不逐 Clip 自动归一化；真实静音显示平线，`pending`/`offline`/`failed` 不得伪装为静音或 ready。波形使用唯一 Theme owner 的语义 `waveform` token，与底部 V/A 状态标签、selection/hover/rejection 边框及拉手共存，不恢复整卡染色遮罩、不遮挡边框、不改变 card/hit surface/编辑几何。取样网格（精确源采样值 + base bucket 聚合极值 + 逐采样覆盖位图）、声道/振幅政策、artifact identity/缓存与失效由[Timeline Waveform Sampling](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)拥有。

验收场景（正式GUI仍须经`movix`入口验证）：

| 场景 | 操作 | 通过条件 |
| --- | --- | --- |
| `TE-SC-046` 每Clip影片带 | 使用可辨认内容/时刻的素材建立重叠多Video轨、linked卡及同源不同offset的Clip；滚动、缩放 | 每张卡展示自身范围的真实画面，图片与卡片时间对齐；遮挡不改变取样来源，linked保持单卡；代表图不重复冒充影片带 |
| `TE-SC-047` 编辑与迟到结果 | 延迟取样完成，同时执行Move、Trim、Slip、Split、Delete、Undo/Redo及切/关标签 | 编辑不等待派生图；新映射正确，旧结果无接受权；缓存复用不增加编辑history、不改变selection/playhead，也不复活删除对象 |
| `TE-SC-048` 冷加载与资源压力 | 冷打开长素材工程，快速滚动/缩放，运行Preview或Export，清理派生缓存后返回原范围 | 结构先可操作、图片渐进出现；可重建工作及图片驻留有界；状态真实、恢复后重新取得fresh画面；无错图或Project内容变化 |

## 13. Track target、source patch、lock 与 sync lock 决策 — `OPEN-029`

### 13.1 已锁定产品行为

- 第一代必须支持多个视频轨和多个音频轨，并让 target、patch、track lock、sync lock、visible/audible 控制的区别可理解。
- A/V link、target 或 patch 都不能覆盖 track lock；sync lock 只参与时间位移，不是编辑保护。
- 音频 level、mute/solo、metering 与声道路由最终必须与 Audio 详细需求一致，不能在 Timeline 和 Audio 建两份真相。
- `OPEN-029` 已锁定方案 A：第一代采用固定轨类型的专业多轨基础，支持任意创建轨道、删除空轨、同类重排、命名、每类多个 target、逐源 video/audio patch、track lock、sync lock、video visible 以及 audio mute/solo。具体轨道数量和规模上限仍由 Performance 详细需求决定。

### 13.2 历史取舍记录

| 选项 | 第一代范围 | 用户体验/P0-P1差异 | 历史与后续架构影响 |
| --- | --- | --- | --- |
| A 固定轨类型的专业基础 | 任意创建/删除空轨/重排/命名；每类多个target；逐源video/audio patch；track lock、sync lock、video visible、audio mute/solo；clip/track level与meter由Audio提供 | 足以解释多轨Insert/Overwrite和基础混音；复杂声道路由、submix延后P1 | 需持久轨道控制与统一事务，但不需要首代通用routing graph |
| B 简化单目标 | 每类只有一个target；source patch只支持一组video+audio；lock/sync lock仍有；可见/可听基础 | UI简单，但多流和多轨编辑频繁改目标，专业效率较低 | 后续扩展多target/patch会改变命令默认与历史摘要 |
| C 完整专业路由 | A 加多源channel patch、轨道类型模板、显式channel mapping/输出bus与更完整轨头控制 | P0最强但与Audio `OPEN-036` 强耦合，验收面显著扩大 | 提前要求路由/混音长期模型，不适合由Timeline单独决定 |

**已锁定 A。** B/C 仅保留为历史取舍，不再限制 P0 的多 target、逐源 patch 或专业轨道控制；复杂声道路由、submix 与具体轨道规模仍未被 `OPEN-029` 纳入。

## 14. P1/P2 专业能力边界

### 14.1 `OPEN-043` 高级修剪

所有选项都必须保持精确时间、locked/sync-locked轨道、linked A/V、collision、失败原子性和一次用户操作一个历史事务。

| 选项 | 首次 P1 深度 | 验收差异 | 后续影响 |
| --- | --- | --- | --- |
| A 四项同时交付 | ripple、roll、slip、slide 全部进入首次P1 | 专业完整但矩阵最大；需分别显示保持项、双边界和源handle | 一次要求完整高级trim领域语义 |
| B 分两批 | 首次P1交付ripple trim + roll；随后P1增量交付slip + slide | 先解决节目时长/剪切点调整，再补source mapping与双Clip位移 | 可在同一长期工具族渐进，不把slip/slide降为OUT |
| C 只交付ripple | roll/slip/slide延期到未定后续 | 范围最小，但首次P1专业修剪深度偏弱 | 后续仍需再次建立相邻Clip和source handle模型 |

**已锁定 B。** 首次 P1 交付 ripple trim 与 roll；slip、slide 作为同一能力族的后续 P1 增量，不降为 P2 或永久 OUT。该层次不授权当前实现，也不改变对应 Requirement 优先级。两个增量现均已交付：ripple/roll 见 §8.3 `TE-REQ-057` 相关实现，slip/slide 的保持项、边界与失败原子性见 `TE-REQ-057A`、`TE-REQ-057B`。

### 14.2 `OPEN-044` 多 Sequence 与 nesting/compound

| 选项 | P1 多 Sequence | P2 复杂组织 | 验收与影响 |
| --- | --- | --- | --- |
| A 最小节目集合 | 创建、命名、切换、删除空Sequence、保存；明确一个当前Sequence | P2 先支持把Sequence作为nested节目引用 | 边界清楚，P1不含duplicate；第一代工程需可靠迁移 |
| B 可生产节目集合 | A 加同工程duplicate Sequence与受控rename/delete影响检查；Program/Timeline/Export/AI明确当前Sequence | P2 支持nested Sequence，compound作为其受控便捷表达或后续增量 | 专业版本工作更实用；需要历史、Export冻结与当前Sequence切换规则 |
| C P1直接包含compound | P1多Sequence同时允许选区转compound | P2再扩展任意nesting | 过早混合管理与嵌套，循环引用、时间映射和媒体影响面最大 |

**已锁定 B。** P1 建立可生产的同工程多 Sequence 集合，包含创建、命名、切换、duplicate 与受控删除影响检查；P2 优先建立可审计 nested Sequence，compound 是否作为同模型便捷操作再评审。P2 必须处理循环引用、节目内容结束时间/映射、历史、offline 与 Export 冻结，但本文不设计数据结构。该层次不授权当前实现，也不改变对应 Requirement 优先级。

### 14.3 `OPEN-045` 工程内变速

| 选项 | 首次 P1 深度 | 音频/映射验收差异 | 后续影响 |
| --- | --- | --- | --- |
| A 仅恒定正向速度 | 慢放/快放，保持明确source mapping；不含reverse/freeze | 范围最小，但R0已纳入的reverse/freeze缺少近期入口 | 后续需多次扩展mapping |
| B 基础完整常量变速 | 恒定慢/快、reverse、freeze；speed ramp/time remapping作为后续P1增量 | 每项都明确Clip节目时长、source handles、linked audio保留/静音/处理政策，Preview/filmstrip/Export一致 | 先建立分段可证明mapping，再扩展连续曲线 |
| C 完整time remapping | B 加speed ramp、可编辑时间曲线和关键点 | 首次体验完整，但与keyframe、audio stretch、render/Preview深度强耦合 | 提前锁定复杂mapping与参数历史 |

**已锁定 B。** 首次 P1 支持恒定慢/快、reverse 与 freeze；speed ramp/time remapping 作为同一能力族的后续 P1 增量，不降为 P2 或永久 OUT。音频是否变调、time-stretch 或静音必须与 Audio 详细需求共同锁定。该层次不授权当前实现，也不改变对应 Requirement 优先级。

### 14.4 高级 link/relink/group、工具系统、copy 与 multicam

- `TE-REQ-087`：P1 应提供显式重新关联，以及超出默认单视频/单原声 pair 的通用 link；关联变化成为可撤销、可保存、可审计的 Project mutation，且 link 不等于 group。P0 的默认 linked A/V 创建和“解除音画关联”仅覆盖同一 Asset、共同 presentation range 的完整 pair，不替代 P1 对任意合法独立 Clip、多音频成员或重新关联的范围、兼容性和冲突规则。
- `TE-REQ-088`：group 与更完整 selection/tool mode 属于 P1 后续深度；group 成员、嵌套组、跨轨移动与 lock 冲突必须在交付前明确，不能用 UI 多选临时状态冒充持久 group。
- `TE-REQ-089`：P2 multicam Timeline/Program Monitor 消费 R1b 已准备的素材组、角度标签和同步依据，负责多角度监看、实时/离线角度切换、切点、精修、历史与节目输出；Media 不拥有这些结果。

#### `OPEN-055`：同工程 copy/paste/duplicate

| 选项 | 行为 | P0/P1 与历史影响 | 后续架构影响 |
| --- | --- | --- | --- |
| A P1纳入Clip copy/paste + duplicate | 只在当前工程、当前Sequence；复制明确selection，粘贴到target/playhead并分配新identity；一次粘贴一个事务 | 专业效率明显提升；跨标签仍由`OPEN-025`禁止 | 需定义Asset引用复用、link/group/marker和collision，但不需要跨Project identity |
| B P0仅duplicate，P1再paste | 当前Sequence就地duplicate选中Clip；系统剪贴板与跨位置paste延后 | P0面扩大但规则仍不完整；用户易期待Ctrl+C/V | 后续仍需第二套clipboard语义 |
| C 全部延后 | 第一代和首次P1不提供Copy/Paste/Duplicate | 范围最小，但专业重复编辑效率缺口持续 | 不新增近期模型，但不能显示失效入口 |

**已锁定 A。** P1 只在当前工程、当前 Sequence 内复制明确 Clip selection 及其 linked companion；paste 使用当前合法 target/playhead 并为结果分配新 identity。每次 paste 或 duplicate 都是一个原子、可撤销事务。sequence marker、track、group、effect 与跨 Sequence 复制不自动纳入首次范围，`OPEN-025` 的跨标签禁令保持不变。B/C 仅保留为历史取舍；该层次不授权当前实现。

**已交付（2026-10-21，方案 A 的第一代产品闭环）**：当前复合 Clip 是唯一复制单位（Video/Audio Element 不拆散），Copy 捕获复制时刻的完整内容快照并在本标签内保持。Paste 把 anchor 映射到播放头所在编辑帧并落在用户显式指定的目标 Media Track（多轨选择按 Media 轨序差保持相对关系；没有目标轨、多于一个目标轨、目标轨不合法或某个成员算不出合法目标轨时整组拒绝，不回退来源轨、不新建轨道），Duplicate 保持自己的来源轨落地策略并把副本紧随原对象之后放下。含转场的整组在提交前必须先通过真实媒体与 handle 校验（fresh observation + 可取消后台解码），校验失败、源素材变化、取消或过期一律零副作用；每次 Paste/Duplicate 一个原子可撤销事务，成功后选择新副本，Undo/Redo 与 Save/Reopen 精确恢复。跨标签、跨工程（含同一文件被两个标签打开）与跨 Sequence 粘贴始终拒绝，系统剪贴板不参与。复制/粘贴与副本的当前实现契约见 [Workspace Lifecycle §30](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 与 [Unified History §19](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)。

## 15. 跨模块产品责任矩阵

| 领域 | 提供/拥有的产品语义 | Timeline / Editing 的消费或责任 | 明确不属于 Timeline |
| --- | --- | --- | --- |
| Media | 当前标签 Asset、全部支持Stream、已确认默认集合、strict binding、source可用范围、offline/changed/unverified/revision | 决定placement、edit mode、target/patch、A/V link与编辑事务；拒绝不可消费状态 | probe算法、Relink/Replace/Stream重选、代表图政策 |
| Source Monitor | 当前Asset/Stream、source position、用户明确确认的source range和Add intent | 把source intent与record time/patch结合为Append/Insert/Overwrite；无明确range时只接受所有启用patched分量唯一共同完整范围；source range选择本身不改Sequence | decoder、scrub、VFR逐帧、Source控件与transport |
| Program Preview | 当前Sequence的frame/gap/error、transport与精确节目位置 | 产生seek intent并投影同一playhead；编辑后请求当前Sequence fresh投影；节目EOS或其后显示明确结束后/gap状态 | master clock、decoder、播放中seek最终政策 |
| Export | 启动时冻结当前标签、当前Sequence、媒体revision和交付设置的节目状态；默认全Sequence节目EOS为节目内容结束时间 | 确保正在编辑的Project版本可被明确冻结；后续编辑、尾部marker或导航范围不改任务节目边界 | 编码、provider、文件publication、显式Export range与队列 |
| AI | 读取用户授权的当前Sequence/selection/track/范围；提交候选或mutation | 显示影响scope，应用时服从stale、确认、lock、历史与失败原子性 | 模型、Prompt、云/本地执行和候选协议 |
| Workspace | 每标签Project/session、前台命令、dirty baseline、dialog/task归属与关闭权 | selection/playhead/scroll/zoom按标签隔离；结果只提交发起标签 | 多标签owner/composition对象图 |
| Audio | track/clip level、mute/solo、metering、channel/routing与最终混音 | 轨头投影同一控制，编辑保持A/V与时间关系 | 混音图、设备监听、time-stretch算法 |
| Effects/Color | 视频层合成、效果、色彩与参数随时间语义 | 维护轨道层级、Clip时间范围和未来参数编辑入口 | render graph、色彩变换、scopes |

## 16. 决策总表

| 决策 | 当前状态 | 已锁定结论或交叉依赖 | 边界/后续影响 |
| --- | --- | --- | --- |
| `OPEN-007` zoom | 已锁定，方案A | 连续时间密度；pointer、可见playhead、viewport center分级锚定；P0含Fit Sequence与Fit Selection；具体 viewport policy 见§7.2 | Performance 只记录引用 policy revision、fixture 与响应证据 |
| `OPEN-029` 多轨控制 | 已锁定，方案A | 固定轨类型的专业多轨基础；任意轨道管理、多target、逐源patch、track/sync lock | 复杂Audio路由与规模上限未纳入 |
| `OPEN-031` 基础编辑深度 | 已锁定，方案B；后续增量已扩入 source/record 三点四点 | 专业基础编辑、多选/框选、sync-lock Insert、完整P0 snap target与名称/颜色marker；2026-09-22 增量锁定 Source/Record In-Out 与三点/四点编辑（`TE-REQ-090`–`TE-REQ-094`、`PM-REQ-109`–`PM-REQ-111`） | 完整Monitoring仍待决；速度/变速不用于解决四点时长不等 |
| `OPEN-043` 高级修剪 | 已锁定，方案B | 首次P1交付ripple/roll，slip/slide为后续P1增量 | 交付层次不授权实现；工具契约后续设计 |
| `OPEN-044` 多Sequence/nesting | 已锁定，方案B | P1可生产多Sequence集合；P2优先可审计nested Sequence | compound关系与数据映射后续设计 |
| `OPEN-045` 变速 | 已锁定，方案B | 首次P1恒定慢/快、reverse、freeze；ramp/remapping为后续P1 | Audio处理与时间映射架构后续设计 |
| `OPEN-054` 统一历史 | 已锁定，方案C | P0每标签焦点无关单一线性历史；P1加可视历史面板且顺序不变 | 不选择内部owner、command、transaction、revision或API |
| `OPEN-055` 同工程复制 | 已锁定，方案A | P1当前工程/当前Sequence Clip copy/paste/duplicate；linked companion共同复制，paste使用合法target/playhead，结果获新identity，每次paste/duplicate原子可撤销 | marker/track/group/effect/跨Sequence首次不纳入；跨标签仍禁止 |
| `OPEN-056` Sequence尾部 | 已锁定 | 区分节目内容结束时间与Timeline可导航范围；尾部marker不延长节目或阻止缩短内容 | viewport policy 见§7.2；显式In/Out、work area、Export range及性能证据由对应详细需求定义 |
| `OPEN-085` 主轨道与磁性剪辑 | 已锁定，方案A | 每Sequence至多一条持久视频主轨；每标签session-only磁性开关默认开启；主轨拖入/Delete/换序/Trim按最近边界插入、按精确增量压缩并让参与轨（`sync_locked=True`）同步位移；显式Insert/Overwrite不受影响 | 受影响的隐藏主轨、音频主轨、B-roll/字幕/配音依附模型与副轨磁性排列开关均不在首版；详见§21 |
| `OPEN-086` 显式 V/A 轨道配对 | Superseded，未实现 | 不再作为实现目标；旧设计仅保留于 §25 | 由 §26 `OPEN-087` 替代 |
| `OPEN-087` 复合 Clip 与元素分离 | 产品规则已确定；技术契约及实现未完成 | Timeline → Track → Clip → Elements；Media/Subtitle 兼容、有序元素/primary、公共时间与局部映射、部分/全部 Detach、新轨放置及单事务 | 需求与验收见 §26，技术收口见 §26.8 |
| `OPEN-005` Preview seek | 交叉依赖，待决 | R1c只固定seek intent与stale拒绝 | 播放中seek/scrub/失败恢复不由本文锁定 |
| `OPEN-030` Monitoring | 交叉依赖，待决 | R1c只固定Timeline消费source range与节目位置 | Source/Program控件、逐帧、timecode与transport不由本文锁定 |

R1c共锁定九项Timeline产品决定：六项既有决定`OPEN-007`、`OPEN-029`、`OPEN-031`、`OPEN-043`、`OPEN-044`、`OPEN-045`，以及新增`OPEN-054`、`OPEN-055`、`OPEN-056`。继续继承`OPEN-008` filmstrip/代表图分离、`OPEN-025`禁止跨标签复制拖放、`OPEN-039`第一代唯一Sequence设置、`OPEN-048` Import进入Project Undo/Redo、`OPEN-052`严格原子Stream重选。旧`OPEN-053` unverified消费限制已由Accepted reset以`OPEN-053-R` supersede；旧全局统计只解释此前基线，本次不追溯重新计数。

## 17. R0 Requirement 追踪

| R0 Requirement | R1c 覆盖位置 | 主要场景 |
| --- | --- | --- |
| `TL-001` | §5、§8 | `TE-SC-005`–`TE-SC-011` |
| `TL-002` | §10 | `TE-SC-016`–`TE-SC-018` |
| `TL-003` | §5 | `TE-SC-003`–`TE-SC-004` |
| `TL-004`、`TL-005` | §3.3、§6 | `TE-SC-012`–`TE-SC-013` |
| `TL-006` | §7 | `TE-SC-014`–`TE-SC-015` |
| `TL-007` | §12 | `TE-SC-023`–`TE-SC-024` |
| `TL-008` | §14.4 | `TE-SC-028` |
| `TL-009` | §4、§13 | `TE-SC-001`–`TE-SC-002`、`TE-SC-005`–`TE-SC-006` |
| `TL-010` | §8.2 | `TE-SC-005`–`TE-SC-006` |
| `TL-011` | §14.1 | `TE-SC-025` |
| `TL-012` | §8.3、§9 | `TE-SC-008`–`TE-SC-011` |
| `TL-013` | §12、§14.3 | `TE-SC-027` |
| `SEQ-001`、`SEQ-002` | §14.2 | `TE-SC-026`、`TE-SC-029` |
| `SEQ-003` | §3.1 | `TE-SC-030` |
| `MED-006` | §8.1、§15 | `TE-SC-005`–`TE-SC-006` |
| `MED-007`、`MED-008` | §11 | `TE-SC-019`–`TE-SC-022` |
| `PRE-001`、`PRE-004`、`PRE-005`、`PRE-007`、`PRE-010` | §3.2–3.3、§6、§15 | `TE-SC-012`–`TE-SC-013`、`TE-SC-021` |
| `CMD-002` | §5.3 | `TE-SC-003`–`TE-SC-004` |
| `FB-003`、`FB-004`、`PRO-001` | §8、§10–12 | `TE-SC-018`、`TE-SC-022`、`TE-SC-024` |
| `AUD-001` | §4.2、§13 | `TE-SC-002` |
| `MC-001` | §14.4 | `TE-SC-029` |

## 18. 端到端验收场景

所有场景只固定产品可观察结果，不规定类、字段、线程、Qt 控件或实现对象。场景引用的 `TE-REQ`、R0 Requirement 与 OPEN 均在本文或 R0 基线中存在。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `TE-SC-001` 多轨创建与管理 | 新工程 -> 创建多条video/audio轨 -> 命名/重排 -> 删除空轨与尝试删除非空轨 | 视频/音频层级清楚；成功动作一个历史事务并dirty；非空轨拒绝且定位内容；数量阈值未被R1c写死 | `TL-009`、`TE-REQ-014`–`TE-REQ-018`、`OPEN-029` |
| `TE-SC-002` target/patch/lock/sync lock | 确认多流素材 -> 设置source patch与track target -> 分别切换track lock/sync lock/mute/solo -> 执行编辑 | 各控制名称、状态和作用不同；target/patch不越过lock；sync lock只影响时间位移；Audio投影不建立第二份混音真相；多流素材不猜测默认关联分量 | `TL-009`、`AUD-001`、`TE-REQ-019`–`TE-REQ-021A`、`OPEN-029` |
| `TE-SC-003` selection、单卡呈现与解除关联 | 放置默认linked pair -> 检查单lane composite card及隐藏的companion-only Audio Track -> 再在同一Audio Track加入独立Audio Clip -> 依次制造双unbound、单侧bound/mixed binding与`binding_mismatch` -> 缩窄卡宽并制造frame或waveform未就绪 -> 普通/修饰键点击card body或handles -> drag或trim -> 解除音画关联 -> 分别选择两个Clip -> Undo -> 空白点击 | 完整结构link与共同range始终只绘制一张card；普通/修饰键点击只选择整卡，Video Clip固定为pointer primary且Audio Clip只作为link-derived companion，不存在Audio member或partial pair selection；binding状态只分别改变卡内V/A诚实visual而不拆卡；Audio Track仅在含独立/已unlink音频时显示且不重复绘制linked audio；一组body/handles稳定命中并显示完整原子作用范围与任一companion拒绝；unlink恢复两个Clip独立选择且节目声音不变，Undo重新组合；空白点击不移动playhead | `TL-003`、`TL-007`、`CMD-002`、`TE-REQ-021A`、`TE-REQ-025`–`TE-REQ-030`、`TE-REQ-042`、`TE-REQ-049A`、`TE-REQ-078`、`TE-REQ-085`–`TE-REQ-086` |
| `TE-SC-004` 焦点与标签切换 | A/B标签拥有不同selection/playhead -> Timeline/Preview/Media/文本框分别按Delete/Space/Ctrl+Z -> 切换时保持按键或旧dialog返回 | 命令只作用当前标签与正确焦点；文本优先；旧标签无副作用，dialog结果不改投B | `TL-003`、`CMD-002`、`TE-REQ-031`–`TE-REQ-034` |
| `TE-SC-005` 多轨Insert与source range | Source先提供同一Asset的明确A/V range并patch到目标轨执行Insert；再分别以无明确range但patched分量有唯一共同完整范围、无共同范围、多路音频但仅一条明确patch三种素材重试；切换某轨sync lock | 明确range严格使用；唯一共同完整范围可用且形成默认linked A/V pair；多路素材只放置用户明确patch的分量；无法建立时引导先设range且不fallback；合法Insert按方案B移动patched目标轨与启用sync lock的相关轨；lock/collision任一失败全不变；成功一个历史事务 | `TL-001`、`TL-009`、`TL-010`、`TE-REQ-046`–`TE-REQ-053`、`OPEN-029`、`OPEN-031` |
| `TE-SC-006` 多轨Overwrite与Append | 同一source range分别执行Append/Overwrite，覆盖跨Clip边界并包含locked目标；再放置尾部marker后Append | Append从节目内容结束时间共同起点且不受尾部marker影响；Overwrite不移动范围后内容；覆盖结果可预见；locked参与者导致Project/history/dirty全不变 | `MED-006`、`TL-010`、`TE-REQ-052`、`TE-REQ-054`–`TE-REQ-055`、`OPEN-031`、`OPEN-056` |
| `TE-SC-007` linked A/V move | 多选composite card与另一Clip -> 从card body拖到兼容轨/负时间/碰撞/锁轨 | 唯一body反馈驱动底层linked pair原子move；纵向换轨只作用于pointer primary，companion与其余多选成员保留原Track并共享同一精确时间增量；free drag visual连续跟随pointer X/Y，只有Timeline `0`是拖动期硬边界，collision/锁轨/不兼容/离散空隙在release candidate阶段由同一app final-state判定；非法候选显示既有rejection且release整体结构化拒绝、零mutation、不改投相邻轨；合法move保持source mapping、相对偏移和link，drag反馈不产生中间历史；Audio companion不出现第二ghost或命中面。实现与自动回归由`IMPL-TIMELINE-CROSS-TRACK-MOVE-056 = Accepted`覆盖；正式Windows物理GUI验收保持`DEFERRED`。 | `TL-001`、`TE-REQ-049`–`TE-REQ-051`、`TE-REQ-056` |
| `TE-SC-008` linked A/V双向trim | 不预选card，分别抓取单卡左右handle向内/向外trim；以单跳、多步和无中间move的release越过source/collision/最小时长边界；再制造lock或stale | 单跳、多步与release-only得到同一结果；单卡preview与底层两Clip proposal在最近合法边界硬停止，释放原子提交且history只增加1；边界已是当前位置时不形变、不提交；Escape、lock、stale或最终校验失败全不变；基础trim不暗中ripple/roll | `TL-001`、`TL-012`、`TE-REQ-049`–`TE-REQ-050`、`TE-REQ-057`、`OPEN-031` |
| `TE-SC-009` blade/split | 在composite card内部帧、边缘、gap、EOS分别blade，并用快捷键对selected card split | 唯一卡面命中在严格内部合法帧时一次分割底层linked pair并保持两侧单卡关系；边缘/gap/EOS不产生零长Clip/history或第二Audio命中面 | `TL-001`、`TL-012`、`TE-REQ-058`、`OPEN-031` |
| `TE-SC-010` delete与gap | 删除单Clip、多选、selected composite card、locked companion -> Undo | 选择单卡后delete原子删除底层linked pair并留下gap且不ripple；任一底层成员locked则整体失败；Undo完整恢复identity/placement/link及单卡投影 | `TL-001`、`TL-002`、`TE-REQ-059`–`TE-REQ-060`、`TE-REQ-070`–`TE-REQ-075` |
| `TE-SC-011` snapping与marker | 开关snapping -> gesture中临时反转 -> 靠近playhead/Clip edge/Sequence start/节目内容结束时间/marker -> 新增/移动/重命名/改色/删除marker | 反馈与提交时间一致；关闭或反转后无隐式吸附；五类P0目标均可解释；marker持久、dirty且逐事务Undo/Redo；无隐藏吸附 | `TL-012`、`TE-REQ-061`–`TE-REQ-069`、`OPEN-031` |
| `TE-SC-012` playhead、节目尾部与标尺 | 空Sequence、gap、Clip边缘、最后一帧、节目EOS和尾部marker点击/拖动；输入负值、合法节目结束后时间与非法文本；再删除/trim最后内容 | 合法非负帧时间可扩展导航范围；节目EOS与最后一帧可区分；负值规范到0、非法输入不改位置；尾部marker保持绝对时间且不延长节目，Program明确显示结束后/gap而非最后一帧 | `TL-004`、`TL-005`、`PRE-005`、`TE-REQ-005`–`TE-REQ-013`、`TE-REQ-035`–`TE-REQ-036`、`TE-REQ-068`、`OPEN-056` |
| `TE-SC-013` 快速seek stale | A连续拖playhead -> frame迟到 -> 切B/关闭A -> 旧error/finished到达 | 只显示最新且匹配标签/Sequence/generation/intent的结果；B无A画面错误；不锁定播放中seek终态 | `TL-005`、`PRE-007`、`TE-REQ-037`–`TE-REQ-040`、`OPEN-005`、`OPEN-030` |
| `TE-SC-014` 连续zoom与锚点 | 新建/重开标签先检查初始密度，再在pointer、可见playhead、均不可见三种状态下使用鼠标/触控板/快捷键/工具栏；分别发送普通wheel、Ctrl/Meta wheel的正/负`120 angle-delta`、pixel wheel与native pinch，并触达普通zoom范围边界；同时操作水平/垂直 scrollbar 的 thumb 与 track click | 初始密度为`1x`且关闭后不持久化；`1x = 100 logical px/s`；普通范围`0.5x–16x`；`+/-`按`1.2x`稳定步进；每个正/负`120 angle-delta`分别使密度乘/除`1.2x`；pixel wheel与native pinch按连续乘法比例变化且无阈值量化；普通wheel只导航；连续时间密度按pointer、可见playhead、viewport center分级锚定；Fit 位于普通范围外时按 Route 2 由手动缩放逐步回归普通范围，继续向外只反馈且 viewport 不变；锚点时间不漂移；轨高文字不缩放；普通边界显示简短Timeline状态反馈；对应方向无overflow时 bar 隐藏/禁用且不占 gutter；bar action 通过单调端点精确映射并在同一事件内经 exact current-tab acceptance 后保持，失败立即恢复最后 accepted 值；track click 只执行一次 page-step；scrollbar press 先进入 Timeline focus scope；Project/history/dirty/revision/selection/playhead不变 | `TL-006`、`TE-REQ-041`–`TE-REQ-045`、`OPEN-007` |
| `TE-SC-015` Fit与极端时长 | 空Sequence、有限的极短/极长Sequence、极短Clip、多选、无选择及全部sequence marker（含进入真实marker projection的尾部marker）分别Fit Sequence/Fit Selection；再测试不可表达范围、无可用宽度、左侧`0`滚动边界与右侧导航扩展边界，并覆盖水平/垂直 overflow 组合、revoke/stale/关闭与 renderer failure | P0两种Fit入口均可用；Fit每侧`32 logical px`且实际屏幕映射准确；空Sequence范围为`[0, 1s]`；有限且可表达范围按实际宽度精确Fit，不受独立固定倍率范围限制；Fit 位于普通范围外时按 Route 2 允许手动缩放逐步回归，继续向外只反馈且 viewport/high-water 不变；Fit expressibility 在 proposal 前覆盖 `offset*scale`、范围端点映射、pixel scroll、content extent*scale 及可见几何，任何非有限结果均稳定拒绝且零状态变化；无选择Fit Selection返回`NO_SELECTION`且零状态变化；不可表达或无可用宽度时显示稳定反馈且 viewport/high-water/Project/history/dirty/revision/selection/playhead 全不变；Fit Sequence覆盖当前navigation range且不改节目EOS，Fit Selection覆盖选择；左侧`0`边界与右侧扩展边界均显示简短Timeline状态反馈；右侧tail high-water每次恰好增加`max(viewport时间宽度, 10s)`一个步长，超大delta钳制在新边界；这些反馈不改变Project/history/dirty/revision/selection/playhead；marker进入真实projection后扩展同一navigation range；无marker projection的consumer不得声称完整marker Fit；边缘可操作、filmstrip不错误错位；最终 gutter 后 inner W/H 被用于 Fit/resize/zoom/tail extension；ruler 纵向固定、横向随时间滚动；无 envelope、revoke、stale、关闭或 failure 时两个 bar 同轮隐藏/禁用且不保留 gutter | `TL-006`、`TE-REQ-041`–`TE-REQ-045`、`OPEN-007`、`OPEN-056` |
| `TE-SC-016` 保存后dirty | 编辑A -> Save -> 编辑B -> Undo到保存点 -> 再Undo -> Redo回保存点 | 只在内容等于保存snapshot时clean；保存不截断history；history本身不持久 | `TL-002`、`TE-REQ-070`–`TE-REQ-073` |
| `TE-SC-017` redo branch | 连续编辑 -> Undo两项 -> 新建marker或move -> 尝试Redo | 新事务使旧redo失效；若保存点在丢弃分支，dirty仍由完整snapshot判断 | `TL-002`、`TE-REQ-067`、`TE-REQ-073` |
| `TE-SC-018` Import后统一历史 | Import有效集合 -> Add/Insert -> move -> Undo/Redo -> 焦点在Media/Timeline间切换 | 依据`OPEN-054`依次撤销move、Add、Import，焦点不改变顺序；Redo按同一线性序列恢复；每步失败原子 | `MED-001`、`TL-002`、`OPEN-048`、`OPEN-054`、`TE-REQ-070`、`TE-REQ-074`–`TE-REQ-075` |
| `TE-SC-019` offline结构编辑 | 已入Sequence媒体offline -> 选择占位Clip -> move/inward trim/split/delete -> 尝试需要新source读取的编辑 | 可由持久结构证明的操作继续；占位可选；需要读取/证明新增source的操作阻塞；Program/Export不冒充可用 | `MED-007`、`TL-001`、`TE-REQ-076`–`TE-REQ-078` |
| `TE-SC-020` changed媒体 | 已入Sequence文件changed -> 查看旧Clip/filmstrip -> 结构编辑 -> Replace失败/成功 | 新字节不静默替换节目；失败保持全部旧语义；成功后受影响派生结果失效并按新revision重建 | `MED-007`、`PRO-001`、`OPEN-009`、`TE-REQ-076`–`TE-REQ-078` |
| `TE-SC-021` unverified媒体 | 打开含既有unverified Clip的v0.4工程 -> fresh完整观察 -> 尝试Add/Program/Export | Source持续标识；strict binding与能力满足时Add/Program/Export允许；结构可见可选；无Project/history/dirty/revision变化 | `MED-006`、`MED-007`、`PRE-010`、`OPEN-053-R`、`TE-REQ-076`–`TE-REQ-078` |
| `TE-SC-022` 编辑失败原子性 | linked A/V编辑同时遇到collision、locked track、非法source range或stale Project revision | Project规范内容、history cursor/branch、dirty、selection与playhead均保持提交前状态；错误说明失败对象 | `FB-003`、`PRO-001`、`TE-REQ-047`–`TE-REQ-051`、`TE-REQ-075` |
| `TE-SC-023` filmstrip映射 | 同一Asset不同source range的多个Clip -> zoom/scroll/trim/move -> VFR/source offset/display transform | 每个可见样本对应自身Clip mapping；trim/zoom重采样，move可合法复用但准确对齐；代表图不冒充filmstrip | `TL-007`、`OPEN-008`、`TE-REQ-079`–`TE-REQ-082` |
| `TE-SC-024` filmstrip stale | 请求filmstrip -> trim/split/delete/Replace/Stream重选 -> 切标签 -> 旧结果到达 | 旧结果不写入新mapping、split另一侧、删除Clip或新标签；占位诚实；cache丢弃不dirty | `TL-007`、`FB-004`、`PRO-001`、`TE-REQ-083`–`TE-REQ-086` |
| `TE-SC-025` P1 advanced trim | 分别执行ripple/roll与slip/slide，并检查sync lock、source handle、gap/EOS、collision、locked与stale失败 | P1高级修剪已交付两批：ripple/roll与slip/slide；每个操作保持项/变化项可预见、一个事务、失败全不变；slip保持节目位置/时长/内容结束时间，slide保持节目总时长/内容结束时间并由两侧相邻吸收位移；`Ctrl`+边缘为ripple、`Ctrl`+共享seam为roll、`Ctrl`+body为slip、`Ctrl+Shift`+body为slide，`Ctrl`在body单独使用时仍为多选切换 | `TL-011`、`OPEN-043` |
| `TE-SC-026` P1 multi Sequence | 第一代检查无伪入口 -> P1创建/命名/切换/duplicate/delete影响检查 -> Save重开 | 第一代始终唯一Sequence；P1恢复可生产的多个独立节目，Timeline/Program/Export/AI只解释当前Sequence；P2前不伪装nesting | `SEQ-001`、`SEQ-003`、`OPEN-039`、`OPEN-044` |
| `TE-SC-027` P1 speed | 对linked A/V应用恒定慢/快、reverse、freeze并检查未纳入的ramp/remapping -> Preview/filmstrip/Save/Export/Undo | 首次P1只展示已锁定四类；ramp/remapping保留后续P1且当前无伪入口；节目时长/source/audio政策明确；四处映射一致；失败/Undo完整恢复 | `TL-013`、`OPEN-045`、`TE-REQ-080`–`TE-REQ-081` |
| `TE-SC-028` P1高级link/group/copy | 重新关联、通用link与group候选、同工程同Sequence copy/paste/duplicate、跨Sequence与跨标签paste | P0默认pair的解除关联已可用；P1的重新关联/通用link只在完整兼容性规则满足时提交。复制明确Clip selection及linked companion；paste使用合法target/playhead，paste/duplicate结果获得新identity且各为一个原子可撤销事务；marker/track/group/effect/跨Sequence不自动复制；跨标签始终拒绝 | `TL-008`、`OPEN-025`、`OPEN-055`、`TE-REQ-087`–`TE-REQ-088` |
| `TE-SC-029` P2 nesting与multicam | 使用P1多Sequence -> 建nested/compound候选 -> Media准备多机位 -> Program切角与精修 | P2边界按`OPEN-044`保持可审计nesting；Media只准备角度，Timeline/Program拥有切点/精修/历史/输出；未交付前无伪入口 | `SEQ-002`、`MC-001`、`OPEN-044`、`OPEN-046`、`TE-REQ-089` |
| `TE-SC-030` 单Sequence保存重开 | New选择30/1节目设置 -> 多轨编辑/marker -> Save重开 -> Timeline/Program/Export | 唯一Sequence内容、轨道、marker和设置恢复且三处一致；selection/playhead/scroll/zoom/history/cache不伪装持久 | `SEQ-003`、`SET-003`、`OPEN-039`、`TE-REQ-001`–`TE-REQ-004` |
| `TE-SC-031` Media Panel 拖放放置 | 新建工程 → 正式 Import → 空 Timeline 直接拖到画布非零时间并确认自动建轨落卡（A/V、Video-only、No Audio、Audio-only）→ 正式建轨后在指定轨道拖放 → 再拖一次制造 collision/locked/缺伴随目标/第二次拖放不误建轨 → Undo/Redo、Save/Reopen | 正式 Media Panel 指针按下并跨控件落到 Timeline，ghost 与最终结果使用同一精确目标轨/时间；越过既有 start 距离后跟随指针显示一张只说明被拖 Asset 的预览卡片（代表缩略图与省略名称），它不表达合法性与落点；进入编辑画布后该卡片隐藏、改由同一 placement ghost 以接近最终 Clip 的外观与宽度呈现，移出画布恢复，release、取消或结束时两者立即消失；空 `timeline.tracks` 时同一事务创建实际参与分量所需轨并落卡（linked A/V 单卡语义与 Video primary），真正零轨时拖动期 ghost 在编辑画布内纵向随鼠标自由移动并按画布上下界夹取且明确标注将新建默认轨道，松手后该纵向位置不作为新轨道坐标；已有轨道时不高估不自动补轨；合法空白区间 Add 不移动/不覆盖既有内容，落点不静默改为 EOS/playhead；collision、locked、缺轨/不兼容、范围/stream 不可证明、changed/missing 与 stale 整体拒绝或取消且零副作用；一次 history entry、Undo/Redo、Save/Reopen；pending 期间新增轨道或 revision 变化按冻结 correlation 拒绝旧计划；pending 期间 GUI 响应，取消与迟到 delivery 不污染 observation/pending/selection/playhead/Project；跨标签拒绝与多标签隔离 | `MED-006`、`TL-001`、`TE-REQ-021A`、`TE-REQ-046`–`TE-REQ-052A`、`OPEN-025`、`OPEN-031` |
| `TE-SC-032` Source/Record In-Out 与三点/四点编辑 | Source 设 In/Out → Program 设 Record In（三点）分别在 gap/边界执行 Insert/Overwrite → 再设 Record Out 制造等时长与不等时长（四点）→ 清除任一范围、非法顺序、多标签切换 → Undo/Redo、Save/Reopen | Source 与 Record 范围独立且均不 dirty；三点按精确源时长推导缺失点并拒绝越界/非帧对齐；四点时长不等结构化拒绝且不静默改变用户范围、不引入变速；无 Record 点时使用 Program playhead 且不用 marker/EOS/拖放落点冒充缺失点；成功后一次 history entry、Undo/Redo、Save/Reopen，selection/focus/playhead/viewport 与 Program fresh refresh 与既有 Insert/Overwrite 一致 | `TL-001`、`TL-010`、`MED-006`、`TE-REQ-046`–`TE-REQ-055`、`TE-REQ-090`–`TE-REQ-094`、`OPEN-031` |
| `TE-SC-033` 主轨道身份 | 空工程导入视频 → 检查自动主轨 → 轨头`⋮`设为主轨道/取消/更换 → 重排该轨 → Undo/Redo → Save/Reopen | 每 Sequence 至多一条主 Media 轨且带明确标识；指定/更换先弹确认提示，取消零副作用；确认后目标轨全部 Clip 按原时间顺序从 0 连续排列，保留时长与源映射，其他轨内容不动；需移动 locked 内容时整体拒绝；取消主轨身份不移动内容；轨道重排不改变身份；身份切换与 Clip 重排共一个 history 事务，Undo 恢复原身份和全部原位置，Redo 与 Save/Reopen 保持结果；删除主轨时同一事务清除身份 | `TE-REQ-095`–`TE-REQ-098`、`TE-REQ-108`–`TE-REQ-112`、`OPEN-085` |
| `TE-SC-034` 主轨磁性拖入 | 主轨已有 A/B/C 与含 `sync_locked` 开/关的其他轨 → 分别落在 Clip 前半/后半、共享边界、gap、内容EOS之后 → 观察 ghost 与释放结果 → 关闭磁性重复 | 磁性开启时按最近主轨边界插入，参与轨起点不早于 p 的项整体右移 D，既有gap整体随其后内容右移；ghost 的插入位置/宽度与被推动内容与释放结果逐值一致；内容EOS之后落为追加；磁性关闭时精确时间放置、不位移；取消/Esc/切标签/stale零副作用 | `TE-REQ-099`–`TE-REQ-102`、`TE-REQ-107`、`TE-REQ-109`、`TE-REQ-052A`、`OPEN-085` |
| `TE-SC-035` 主轨Delete/换序/Trim | 删除主轨B → 缩短A → 把C移到A前 → Undo/Redo；对同步锁定开/关的音频与字幕轨逐值检查位移；再对linked pair执行同一操作 | 删除按精确区间压缩参与轨下游；缩短A使下游同步位移；C移前等价于源区间压缩后按目标边界插入，主轨总时长与内容EOS不变；`sync_locked=False`轨保持绝对时间；linked A/V共同参与且音画同步；每次一个history entry、Undo/Redo精确恢复 | `TE-REQ-101`、`TE-REQ-103`–`TE-REQ-105`、`TE-REQ-107`、`OPEN-085` |
| `TE-SC-036` 磁性拒绝与显式编辑边界 | 对锁定参与轨、非连续/混合轨多选、无法保持link或source/collision的操作执行磁性Delete/换序/Trim；再执行显式Insert、Ctrl+边缘ripple/roll与Overwrite | 任一不合法操作结构化拒绝且Project/history/revision/dirty/selection/playhead零副作用；显式Insert保持既有ripple语义且不因磁性开关改变；Ctrl+边缘显式ripple/roll不再叠加磁性位移；Overwrite不位移、不受磁性影响 | `TE-REQ-106`–`TE-REQ-107`、`TE-REQ-053`–`TE-REQ-054`、`TE-REQ-057`、`OPEN-085` |
| `TE-SC-037` 跨轨磁性移出主轨 | 主轨 `A[0,3) B[3,7) C[7,9)`，`A1`/`S1` `sync_locked=True`，`V2` 叠加轨含 `X1[7,9)` → 分别把 V2、A1/S1 设为 `sync_locked` 开/关后把 A 拖到 V2 的指针精确时间 `t` → 观察 ghost、释放结果、Undo/Redo | 源区间只压缩主轨下游；目标轨和无关 Audio/字幕内容均保持绝对时间，与 `sync_locked` 无关；主轨下游 linked companion 只随对应主轨成员位移；被拖集合从位移中排除、不被二次位移；ghost 与提交共享同一 final-state 合法区间、逐值一致；一次 history、Undo/Redo 精确恢复 | `TE-REQ-101`、`TE-REQ-104`、`TE-REQ-107`、`TE-REQ-109`、`OPEN-085` |
| `TE-SC-038` 跨轨磁性移入主轨 | 主轨 `A[0,3) B[3,7) C[7,9)`，`V2` 非主视频轨含 `X1[7,9)`（`sync_locked=False`）→ 把 X1 拖到主轨落点 `t≈3.5s` → 观察 ghost、释放结果、Undo/Redo → 关闭磁性重复 | 磁性开启时 X1 按最近主轨边界 `3` 插入，主轨起点不早于 `3` 的 B/C 及其 linked companion 右移 2，源副轨与其它轨无关内容不动；源轨 V2 不压缩、留 gap；主轨总时长/EOS 增加插入跨度；ghost 插入位置/宽度与结果一致；关闭磁性时按精确时间放置、不位移、碰撞整体拒绝 | `TE-REQ-102`、`TE-REQ-104`、`TE-REQ-107`、`TE-REQ-109`、`OPEN-085` |
| `TE-SC-039` 跨轨磁性linked、同步锁与拒绝 | linked pair（Video 在主轨、Audio companion 在 `sync_locked` 轨）分别移出/移入主轨；移出目标副视频轨与对应副音频轨有/无真实 linked 配对、对应音频轨锁定/碰撞；目标和无关轨 `sync_locked=True`；锁定源/目标/被移动 companion/无关轨；主轨与非主轨混合多选、非连续多选；拖动期 Escape/切标签/stale | pair 不拆散、两成员共享同一精确时间；移出时 companion 按目标 Video 轨真实配对移到对应副音频轨，无唯一对应音频轨或对应轨 locked/collision 时整体结构化拒绝，不猜测、不拆分；移入时若主视频轨存在唯一真实配对的音频轨，companion 回迁至该轨，未建立唯一配对时保持原轨；移出/移入只位移主轨下游及其 linked companion，目标和无关轨不因 `sync_locked` 位移；无关锁轨不阻止 Move，源/目标/实际移动 companion 锁定仍结构化拒绝；混合/非连续多选零副作用；取消/stale/切标签零副作用；一次操作一个 history | `TE-REQ-049`、`TE-REQ-050`、`TE-REQ-101`、`TE-REQ-104`、`TE-REQ-107`、`TE-REQ-111`、`OPEN-085` |
| `TE-SC-040` 删除 Clip 后清理空轨道 | 建立多个 Video/Audio/字幕轨道并放入 linked、独立 Audio 与字幕内容 → 分别删除单轨最后一个 Clip 和整个 Timeline 最后一个 Clip → 检查每次删除后的 Timeline → Undo/Redo、Save/Reopen | 删除使所在轨道变空时立即移除该轨，其他未参与删除的空轨保留；完整 Timeline 无 Clip 时清除所有空轨道；移除主轨同步清除其身份；仍有内容的轨道保留；Undo 一次恢复最后事务涉及的 Clip、轨道集合/顺序与主轨身份，Redo 再次清空；整个删除动作不产生半事务 | `TE-REQ-016`、`TE-REQ-017`、`TE-REQ-049`–`TE-REQ-051` |
| `TE-SC-041` 空 Timeline 主轨顺序放置 | 新建空工程 → 依次从 Media Panel 拖入两个 Video 或 linked A/V 素材 → 观察首个和后续落点 → Undo/Redo、Save/Reopen | 首个 Video 从精确 `0` 秒开始并自动成为主轨；后续素材按主轨当前 EOS 紧邻追加，不使用鼠标横向位置制造 gap；linked companion 与 Video 共享节目范围；每次一次 history，Undo/Redo/Save/Reopen 保持顺序与 identity | `TE-REQ-052A`、`TE-REQ-099`–`TE-REQ-102`、`TE-REQ-109`、`TE-REQ-113` |
| `TE-SC-042` 副轨显式创建与放置边界 | 通过轨头菜单显式创建第二 Video/Audio 轨 → 从 Media Panel 将兼容素材拖到指定副轨 → 在副轨之间上下切换 → 拖到轨道外新建区域 | 已有副轨保持精确目标放置；新建区域按 §22 创建副轨，不把已有轨道内的 gap 当作建轨请求；副轨独立磁性开关、字幕轨新增入口与依附模型不出现伪入口 | `TE-REQ-016`、`TE-REQ-019`、`TE-REQ-021A`、`TE-REQ-114`–`TE-REQ-119` |
| `TE-SC-049` 跨轨 Move 三态与源轨清理 | V2/V3/V4 均有 Clip，从 V2 拖一个 Clip 视觉连续经过 V3 到 V4，在合法 V4 松手；V3 改为与落点碰撞后重复；V3 为空时松手到 V3；V2 仍有其他 Clip 时移出一个；保持一个原本为空且未参与的轨道；Undo/Redo | 按住时 primary card 连续跟随鼠标 X/Y，经过 V3 时视觉真实经过；hovered lane 为 V3（碰撞/不兼容/locked）时显示既有 rejection 且 commit candidate 为空，release 整体拒绝回到原位、零副作用、不改投 V4；合法 V4 松手一次精确/磁性 move；跨轨移出后变空的 V2 在同一事务、同一 history 内删除，仍有 Clip 的 V2、目标轨与原本为空的未参与轨保留；Undo 恢复精确轨道 identity/顺序/主轨身份/Clip 原位置，Redo 再次移动与清理；linked、多选、main-track、locked、selection 与 Save/Reopen 回归保持 | `TE-REQ-056`、`TE-REQ-104`、`TE-REQ-107`、`TE-REQ-124` |
| `TE-SC-050` 新建第 5 轨的纵向 reveal | 正好 4 条轨道填满 Timeline body 且无垂直滚动条 → Media Panel 拖入素材保持在画布底边触发自动滚动 → 松手一次 atom 建第 5 轨并落卡 → Undo/Redo；Esc 取消；移回第 4 轨松手 | release 后纵向视口不按旧 4 轨高度钳回顶部；成功提交并接受含第 5 轨的新 envelope 后才按新 `content_height` 钳制并确保第 5 轨及 Clip 可见；横向位置不回零、zoom/playhead/selection 不变；Undo 回到 4 轨安全钳制为 0，Redo 后第 5 轨仍可到达；Esc/拒绝/失焦/revoke 撤销新建带并按原内容安全钳制，零 Project/history 副作用 | `TE-REQ-115`–`TE-REQ-119` |
| `TE-SC-053` 逐轨磁性插入与两阶段反馈 | V1（主轨）`A[0,3) B[3,7) C[7,9)`，V2 磁性开启含 `X1[7,9)` → 把 A 拖入 V2 的 `t=7s`，观察拖动期 ghost 与 X1 右移预演；再把 A 拖回主轨；对 V2 关闭磁性后拖入碰撞位置；再从主轨拖出并在 release 前观察源轨 | 目标轨磁性开启时 A 按最近边界 `7` 插入，X1 右移 2，拖动期即显示 X1 的 presentation-only 右移预览；release 后一次 transaction/一个 history entry，预览与提交几何逐值一致；主轨拖离时拖动期源主轨保持原布局、不显示压缩预演，目标轨仍显示插入与让位，release 后同一事务压缩主轨源区间；目标轨磁性关闭时精确落点，碰撞结构化拒绝且零副作用；Esc/离开轨道/stale 撤销全部预览且零 Project/history/dirty/revision 副作用；逐轨开关互不影响、不 dirty，主轨默认开启、副轨默认关闭，Save/Reopen 恢复该默认 | `TE-REQ-099`–`TE-REQ-100`、`TE-REQ-104A`、`TE-REQ-104B`、`TE-REQ-107` |

## 19. 当前来源冲突与产品缺口

| 冲突/缺口 | R1c 产品要求 | 当前来源或实际行为 | 本任务处理 |
| --- | --- | --- | --- |
| 专业多轨 vs 当前 Core/editing | P0多视频/音频轨、target/patch/lock/sync lock、Insert/Overwrite、marker/snapping | Core有多轨容器、同轨无重叠与基础轨操作；editing history只覆盖有限Clip/linked A/V move/trim/split/delete | 显式登记；不以已有primitive宣称产品完成，不修改Contract |
| 第一代单Sequence vs Historical plural Timeline | 第一代Project恰有一个Sequence和一个排他graph | 当前v0.4 Core/reader/writer已是exactly one Sequence + one owned Timeline graph；plural Timeline、`main_timeline_id`和v0.1-v0.3 migration是Historical/Superseded开发路径 | 冲突已关闭；当前runtime authority是v0.4与当前Core Contract |
| 统一用户历史 vs Historical Timeline history | Import、Timeline、Media mutation、未来AI需要可预测顺序 | 当前由Project级统一history owner接收已接线mutation；`TimelineEditSession`是Historical/Superseded API，已经删除 | 冲突已关闭；未接入统一history的未来mutation仍各自作为实现缺口，不恢复第二history owner |
| linked编辑关系 vs 独立节目音频 | linked A/V共同编辑并组合显示；解除关联不改变声音；audio-only与独立Audio Clip是合法节目内容 | 当前Program/Preview/Export解析可选video与有序audio contributions；零贡献为规范静音，多贡献由共享`movix.media` mixer求和；能力缺失时启动前阻塞 | `PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`接受独立节目音频目标；原子接线与共享mixer已实现，完整Audio Product仍延期 |
| 专业选择/工具 vs Qt Timeline | P0 primary+linked companion+多选/框选、标尺/playhead、snap/marker、专业zoom | 当前Qt主要为单primary选择、linked反馈、基础drag/trim/Delete/Split；zoom直接二维scale且无完整产品playhead/filmstrip | 作为实际差距；不决定Widget/QGraphicsItem |
| 完整Preview目标 vs暂停seek方案 | Timeline发seek intent，Preview需处理快速seek、播放中seek、stale frame | 当前AVPreview有generation/stale与seek基础；v0.12历史曾采用有限暂停/seek表达 | `OPEN-005`/`OPEN-030`继续待决，不把历史实现锁定为产品 |
| filmstrip目标 vs单图/无实现 | filmstrip随visible range/zoom/trim/source mapping | v0.12历史Plan只承诺入点单图并明确不做密集filmstrip；当前无完整产品缩略图闭环 | 继承`OPEN-008`的新Product决定；Plan只解释历史包络 |
| speed/multiSequence/multicam | P1/P2保持明确入口 | 当前没有完整产品模型、Preview/Export/历史闭环 | `OPEN-044`/`OPEN-045`已锁定P1/P2层次；multicam按P2边界登记，不降为OUT |
| offline/changed/unverified | 结构可见可选，消费限制与恢复后stale-safe | 当前Core离线仍结构合法，但changed/unverified长期产品状态与Timeline投影未实现 | 继承R1b，不设计schema或observation owner |
| v0.12历史Plan vs R1c | R1c定义AI-first专业NLE的详细产品目标 | v0.12按有限硬切、轻量单工程、单图缩略图排期 | Plan不替代Product；不修改历史Plan或恢复暂停composition |

这些冲突必须回流战略总对话。R1c 通过审核也只建立 Product / Requirements 基线，不授权 Architecture、ADR、Contract、Project JSON、composition 或代码实施。

## 20. 评审结论与阶段影响

- R0、R1a、R1b 已审核；R1c Timeline / Editing 与第一代 Sequence 详细产品需求基线已于 2026-07-24 通过战略审核，九项 Timeline 产品决定保持锁定。
- `DEC-PJM-TARGET-001`已作为`TE-REQ-004`后继修订同步到Product；当前v0.4与统一Project history已取代Historical/Superseded的v0.3、plural Timeline和`TimelineEditSession`描述。
- 六项既有决定 `OPEN-007`、`OPEN-029`、`OPEN-031`、`OPEN-043`、`OPEN-044`、`OPEN-045` 已由待决转为锁定；原两项决策问题已分别登记并锁定为 `OPEN-054`、`OPEN-055`，并新增锁定 `OPEN-056`。稳定决策统计为 56 项、已锁定 33 项、待决 23 项。
- `OPEN-005`、`OPEN-030` 等非 R1c 独占决策继续待决；本文不锁定其 Preview/Monitoring 行为。
- 本文不改变任何公开行为、数据格式、模块边界、Architecture、ADR、Contract、Plan、Python、测试、example 或 `__all__`。
- `IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T = VERIFIED`：当前源码与现有契约测试已证明单卡projection、Video primary/Audio companion、per-Clip V/A resource visual、整卡selection、单卡drag/拒绝反馈及旧双member oracle迁移；当前正式`movix`单卡GUI范围已由`008G3 = VERIFIED`覆盖。该实现登记不扩写为`Accepted`或完整Timeline Product完成。
- `REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`已保留 linked A/V composite card 的影片带、waveform叠加与 start/end trim handle 视觉决定；它不宣称当前已实现真实媒体artifact、decoder/cache或完整Product验收。`IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B = VERIFIED`：当前源码与已登记测试已证明单卡、拉手、14 logical-px全卡高hit lane、008A交互视觉与诚实placeholder已接入；`REPAIR-IMPL-TIMELINE-ADJACENT-SEAM-HANDLE-DISAMBIGUATION-008H = VERIFIED`进一步固定相邻Clip接缝的进入侧命中与press目标冻结，用户已完成正式入口复验。当前GUI范围由`008G3 = VERIFIED`覆盖；真实filmstrip/waveform/decoder/cache及无障碍继续`DEFERRED`。008B不改变006MR1R与007H的hard-stop、取消、stale、一次提交、Project/history/dirty/revision边界。008C2允许的008F private presentation调整已完成，不改变008A/008B用户结果。
- `008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`均为`VERIFIED`局部检查点；当前固定Dark正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。008E2只收口既有Export标题返回控件的icon-only呈现与`EXPORT_OPEN_PANEL` QAction/Router复用；返回Program Settings不取消active Export，Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。`008F`、`008FR1`、`008FR2`、`008G`与`008G3`均为`VERIFIED`，整屏复审、累计自动门与当前累计正式Windows GUI门已完成；当前没有新的Desktop UI实现门。无障碍和真实filmstrip/waveform/decoder/cache继续为`DEFERRED`。
- `PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`已接受linked编辑关系与节目音频贡献分离的产品结果；当前实现、公共API、Preview/Export consumer与source-independent decoder已完成对应原子cutover并通过自动门，正式入口人工验证已由用户确认通过；真实mixer、Timeline unlink产品入口及完整Preview/Export Product仍为`DEFERRED`。
- Workspace architecture、composition、E2b2d2c3f1 与所有代码实施继续暂停；E、v0.12.2 与 v0.12 仍未完成，尚未进入 v0.12.3。本次累计收口只登记已有实现和正式入口验证，不改变这些未来Product边界。

## 21. 主轨道与首版磁性剪辑 — `OPEN-085`

### 21.1 状态与范围

用户在战略确认中锁定方案 A：第一代提供一个明确的视频主轨道身份与可关闭的磁性剪辑行为，让导入视频后容易顺序组织成故事线，同时保留其他轨道的自由编辑能力。本节新增 `TE-REQ-095`–`TE-REQ-112` 与 `TE-SC-033`–`TE-SC-036`，并在 21.6 显式 supersede 受影响条款。

**首版范围**：主视频轨身份；每条 MEDIA Track 的独立 session-only 磁性开关；主轨拖入/Delete/换序/Trim 的磁性整理；逐轨磁性插入与拖动期让位预演；主轨标识与逐轨开关呈现。**明确非目标**：主音频轨；B-roll/字幕/配音的依附、连接或 group 模型；跨标签拖放；多选非连续磁性批量操作；把 Insert 的单一增量规则套用到所有操作；用磁性识别素材“属于哪个主轨 Clip”。

| 选项 | 行为 | 差异 | 架构影响 |
| --- | --- | --- | --- |
| A（已锁定） | 每Sequence至多一条持久视频主轨；每标签session-only磁性开关默认开启；主轨拖入/Delete/换序/Trim按最近边界插入与精确增量压缩，参与轨由既有`sync_locked`决定 | 故事线连续、可预测、可关闭；复用既有ripple/sync-lock与linked原子语义 | 需要一个持久Sequence身份字段与一个session开关；不新增依附模型 |
| B | 主轨仅作视觉标识，所有轨道行为不变 | 零风险但无非线性整理收益 | 无 |
| C | 自动按内容推断主轨与依附关系 | 不可预测、难以审计 | 需要第二套推断owner，违反不建议 |

### 21.2 主轨道身份

- `TE-REQ-095`：每个 Sequence 至多一条主视频轨。主轨道身份是 Sequence 的持久意图，唯一 owner 为 `movix.core` 的 `Sequence.main_video_track_id`（可空）。它必须引用同一 Sequence/Timeline 中存在的 Video Track；引用缺失或非 Video 时整个 Project/document 以 typed 错误拒绝。轨道重排、重命名、锁定或内容编辑不改变身份。没有主轨道是合法状态（纯音频工程、尚未导入视频）。
- `TE-REQ-096`：显式指定或更换主轨道前，弹框提示该轨道将成为主轨道、其全部 Clip 将紧挨着重新排列；默认取消，确认后按当前 Timeline 开始时间顺序，从精确 0 开始依次排列并消除全部 gap。只移动目标轨上的 Clip，保留 Clip/Element identity、时长、源映射及轨道顺序，其他轨内容不动。身份切换与重排同属一次 Project mutation、一个 history entry，支持 Undo/Redo 与 Save/Reopen；取消提示框、关闭提示框及 stale 确认均零副作用。需移动 locked 轨上的内容时整体拒绝。取消主轨身份不移动内容；重复指定同一条轨或对无主轨执行取消是 no-op。
- `TE-REQ-097`：空 Timeline 首次通过正式 Media Panel 拖入视频（`TE-REQ-052A`）时，同一事务内创建的 Video Track 成为主轨道；纯音频拖入不建立主视频轨。若已存在主轨道，拖入不改变它。打开工程、恢复工程、切换标签或渲染投影都不指定主轨道。
- `TE-REQ-098`：删除主轨道必须在同一 mutation 内清除身份；删除被持久引用的轨道仍按 `TE-REQ-016` 拒绝；删除空轨道与其身份清除是同一个 history entry。字幕轨、音频轨不能成为主轨道。

### 21.3 磁性开关与会话状态

- `TE-REQ-099`：每条 MEDIA Track 拥有独立的磁性开关，属于每标签 session-only 状态；没有显式开关覆盖时，当前主轨默认开启，其余副轨默认关闭（包括菜单、拖放等入口新建的副轨）；不进入 Project JSON、history、dirty 或 revision。切标签保留，关闭重开恢复默认。它与 Snap（`TE-REQ-061`）是两个独立控制：Snap 对齐边缘，磁性整理编辑后的内容；两者状态、名称与行为不混用。SUBTITLE Track 不显示也不消费该开关。
- `TE-REQ-100`：磁性按目标 Track 独立生效。开关开启且该 MEDIA Track 有内容时，进入该 Track 的 Move 解析为最近边界插入并让该 Track 起点不早于插入边界的项右移；同一 Track 内 Move 压缩源区间后按边界重新插入。开关关闭时按 `TE-REQ-056` 精确 Move，碰撞结构化拒绝，不自动寻找空位。主视频轨仍保留 `TE-REQ-101`–`TE-REQ-105` 的主轨规则；副轨不再只是被动参与，而是拥有各自的磁性插入。字幕轨不参与磁性位移，其参与仍只由 `sync_locked` 决定。

### 21.4 精确规则

- `TE-REQ-101`（参与轨与位移范围）：除 `TE-REQ-104` 跨轨主轨 Move 的局部压缩/插入外，一次磁性位移的参与轨 = 被编辑 Clip 自身所在的 Track + 其 linked companion 所在 Track + 所有 `sync_locked=True` 的 Track；`sync_locked=False` 的 Track 保持绝对时间。位移只作用于“起点不早于本次编辑区间端点”的项，因此不得仅因某 Audio 轨含一个 companion 就让该轨无关内容一起移动。linked A/V 成员始终共同参与，不因任一成员所在轨 `sync_locked=False` 而拆分。
- `TE-REQ-102`（主轨拖入）：磁性开启且落点主轨为主视频轨时，插入边界 p 取主轨候选边界集合（Sequence `0`、每个主轨 item 的 start 与 end）中与帧对齐落点 t 最近者；t 在 Clip 内部时按前半/后半决定其 start/end；t 位于 gap 时取较近的相邻边界；t 不早于主轨内容结束时间时 p = 主轨内容结束时间；空主轨 p = `0`。新内容占 `[p, p+D)`，参与轨上起点不早于 p 的项整体右移 D；既有 gap 作为整体随其后内容右移，不被删除或合并。磁性关闭时不插入、不位移，按 `TE-REQ-052A` 精确时间放置。拖动期 ghost 必须与该插入边界、宽度与被推动内容逐值一致；取消/Esc/拖出/切标签/关闭标签/stale 零副作用。
- `TE-REQ-103`（主轨 Delete）：磁性开启时，Delete 只接受“selection 完全位于主视频轨（含其 linked companion）且构成单个 Clip 或主轨上连续一段”。删除区间 `R = [s, e)`；删除后参与轨上所有起点不早于 e 的项左移 `(e − s)`，起点早于 s 的项不变；R 之前的既有 gap 保留。selection 含非主轨成员或构成非连续多段时结构化拒绝且零副作用。磁性关闭时按 `TE-REQ-059` 删除并留 gap。
- `TE-REQ-104`（主轨 Move/换序与跨轨磁性 Move）：磁性开启且存在主视频轨时，Move 的目标轨由 pointer 落轨唯一决定，按源轨与目标轨分为三类；不允许把需要磁性处理的手势静默回退为普通精确 move。
  - **主轨内换序**（源与目标都是主轨）：主轨内单 Clip（含 linked companion）或连续一段的移动等价于“先按 `TE-REQ-103` 压缩源区间，再把目标边界映射到压缩后的时间轴并按 `TE-REQ-102` 插入”。目标边界同样取落点最近的主轨边界。完成后主轨节目总时长与内容结束时间不变（换序不改变总量）。
  - **跨轨移出主轨**（源在主轨、目标为其他同类轨）：源区间只在主轨内按 `TE-REQ-103` 压缩；主轨中起点不早于源区间 end 的后续 Clip 左移，且这些 Clip 的 linked companion 同步左移。被移动的 Clip 集按 pointer 精确帧时间放到目标轨，pointer primary 换到目标轨；被移动 linked pair 的 Audio companion 按目标 Video 轨的显式持久配对（§25）移到其配对音频轨，两成员共享同一精确时间增量。目标 Video 轨没有显式配对时 companion 保持当前 Audio Track，不按序号、名称、相邻位置、`AVClipLink` 或历史顺序猜测，不拒绝、不另建轨。目标轨、其它 Video/Audio/字幕轨及其内容都保持绝对时间，不因 `sync_locked=True` 参与本次压缩；被移动集合从位移集合中排除，任一参与项只位移一次。拖动 ghost 连续跟随 pointer 精确时间（不因目标轨单空隙硬停），release 与提交使用同一 final-state 磁性计划与 Core collision owner；精确时间重叠或无法合法完成时整体结构化拒绝，不自动改投最近空隙或相邻轨。
  - **跨轨移入主轨**（源在非主轨、目标为主轨）：目标边界按 `TE-REQ-102` 取落点最近的主轨边界；被移动的 Clip 集按该边界插入，只将主轨起点不早于该边界的项及这些项的 linked companion 右移插入跨度。源副轨及其它轨的无关内容保持绝对时间，不因 `sync_locked=True` 参与本次位移；源轨不压缩，按其精确 move 留下 gap。被拖 linked pair 仍按同一增量移动；companion 目标是主视频轨的显式持久配对（§25），未配对时保持原轨；其 final-state collision 不得以移动无关内容绕过。
  - 磁性关闭、或源与目标都在非主轨时，按 `TE-REQ-056` 精确 move，无 ripple。跨轨磁性 Move 的坐标基准、求值顺序、linked companion、selection 边界、Snap 优先级与 gap 保留细则见 21.7。
- 已有 Clip Move 与 Media Panel drop 的统一拖动反馈（2026-10-04 用户决定）：按住鼠标时 Clip/selection 的手持 ghost 在 Timeline 内容区域按原始指针连续自由移动，磁性、Snap 与新建轨道槽位不钳制 ghost；已有 Clip Move 的左缘仍受下述 Timeline 0 硬边界约束；另显示透明落点方框，按现有磁性、Snap、帧网格、目标轨、新轨及 collision/locked 规则投影 app 候选的最终位置。非法候选不显示可提交框，保留拒绝反馈；松手确认该候选，Esc 取消且零副作用。目标轨让位仍按原规则预演。此条 supersede `TE-REQ-104A` 中“dragged Clip/selection 占据预览槽位”的手持视觉，以及旧 Move overlay 与提交几何一致的表述；一致性由落点框承担。已有 Clip Move 保留 Timeline 0 硬边界：手持卡片左缘到达 0 后停止，鼠标继续向左且仍在真实画布内时，候选与合法提交均停在 0；不把负时间手持位置当作非法落点。同样适用于 Media Panel drop：素材卡片在画布内按原始指针连续移动，合法落点框按素材插入计划显示；空 Timeline 的框固定 0 秒和首轨位置，新建区的框显示实际新增轨槽位。此条同时 supersede 旧素材 placement ghost 直接吸附落点及空画布 ghost 整体边界夹取的视觉表述；内容仍由画布裁剪。两种拖动共用手持卡片组件及落点框投影/渲染，不改变各自 Move/Place 计划、Trim 或编辑事务规则。
- `TE-REQ-104A`（逐轨磁性插入与拖动期预演，2026-09-30 用户决定）：启用磁性的目标 MEDIA Track 在 pointer 进入其两个 Clip 之间、或进入某 Clip 前/后半部且意图可解析为相邻插入边界时，解析为磁性插入：dragged Clip/selection 占据预览槽位，目标轨插入边界及其后的 Clip 在拖动期显示右移后的 presentation-only 预览；释放成功后用同一个 final-state 计划在单次手势、单个 `ProjectSession` transaction、单个 history entry 内原子提交，预览不修改 Project/history/dirty/revision。同一磁性轨内 Move 压缩原位置并在目标边界重新插入形成换序；从副轨移入另一条磁性轨时源副轨留下 gap、目标轨后续 Clip 右移；移入主轨继续复用 `TE-REQ-104` 主轨规则；目标轨磁性关闭时保持 `TE-REQ-056` 精确 Move，碰撞结构化拒绝。
- `TE-REQ-104B`（主轨拖离的两阶段反馈例外，2026-09-30 用户决定）：从主轨拖离时，拖动尚未提交期间源主轨保持原布局和空位，不显示源轨压缩预演；目标轨若磁性开启，仍显示目标插入与后续内容让位预演。释放成功后在同一事务内压缩主轨源区间并完成目标插入。该例外只影响拖动期反馈，不改变最终提交的原子性与几何一致性；文档与 UI 不得宣称源轨拖动预览与提交完全一致。
- `TE-REQ-105`（主轨 Trim）：磁性开启时，主轨 Clip 的 end 边缘 trim 使参与轨上起点不早于该 Clip 原 end 的项同步位移同一精确增量；start 边缘 trim 采用既有 ripple start 语义：左边缘既能够向右缩短，也能够在 source handle 允许范围内向左恢复，覆盖同一次手势往返以及松手后再次拖动恢复；首个 Clip 位于 Timeline 0 时同样可恢复，不得将有效恢复误当成工程负时间而拒绝。最小时长、source handle、collision 与 locked 边界不变。`Ctrl`+边缘的显式 ripple/roll（`TE-REQ-057`）保持独立，显式高级 trim 不再额外叠加磁性位移。磁性关闭时按 `TE-REQ-057` 精确 trim。
- `TE-REQ-106`（与显式编辑的关系）：显式 Insert（`TE-REQ-053`）与 Source/Record 三点四点编辑的 ripple 语义不因磁性关闭而改变；Overwrite 不位移、不受磁性影响。一次用户操作只执行一次位移规则，不得把磁性位移与既有 ripple 位移重复执行。
- `TE-REQ-107`（原子性与拒绝）：每个磁性操作是一个 `ProjectSession` 事务、一个 history entry；任一参与 Clip/Track 的 locked、link 完整性、source handle、collision、越界或 stale 导致整个操作结构化拒绝，Project/history/revision/dirty/selection/playhead 零副作用。linked A/V 任一成员失败即整体失败。不支持的组合（非连续多选、混合轨多选、非主轨成员混入磁性 Delete/换序）明确拒绝，不部分提交。
- `TE-REQ-108`（呈现与入口）：每条 MEDIA Track 的轨头必须有独立磁性开关，开启时高亮、hover 说明用途，且不与名称、`⋮` 菜单、lock/mute/solo 等控件重叠；主轨同时保留非颜色的明确“主轨”标识。SUBTITLE Track 不显示磁性开关。`⋮` 菜单提供“设为主轨道”与“取消主轨道”。这些反馈只消费 owner 投影，不拥有第二套磁性算法或 Project。
- `TE-REQ-109`（禁止隐式修改）：打开/保存/重开工程、取消主轨道、开关磁性、滚动/缩放/选择/hover、显示预览与 ghost 都不移动、不删除、不合并既有内容或 gap。指定/更换主轨道只在 `TE-REQ-096` 的显式确认后重排目标轨内容；不受磁性开关影响。只有用户明确提交的编辑才改变内容。
- `TE-REQ-110`（音频）：独立音频工程与纯音频 Project 不因本能力自动获得主轨道；主音频轨不作（`FRONTIER`）。linked 音画保持原子。
- `TE-REQ-111`（标签与 stale）：命令只作用发起标签；切换标签后旧 ghost、旧 intent 或迟到结果不得提交给另一标签。
- `TE-REQ-112`（时间）：所有边界使用 `Time`/`FrameRate`/`TimeRange` 精确表达，禁止 float 秒与像素参与工程时间。

### 21.5 前后示例

基线（磁性开启）：主视频轨 `V1` = `A[0,3) B[3,7) C[7,9)`；`A1`（音频）与 `S1`（字幕）`sync_locked=True`；`X1`（叠加）`sync_locked=False`。

| 操作 | V1 结果 | A1/S1 | X1 | 说明 |
| --- | --- | --- | --- | --- |
| 删除 B（`[3,7)`，D=4） | `A[0,3) C[3,5)` | 起点 ≥7 的项左移 4 | 不变 | C 顶到 A 之后；内容 EOS 5 |
| 缩短 A（end 3→2，δ=−1） | `A[0,2) B[2,6) C[6,8)` | 起点 ≥3 的项左移 1 | 不变 | A 之后的全部内容同步前移 |
| 把 C 移到 A 前 | `C[0,2) A[2,5) B[5,9)` | 起点 ≥7 的项左移 2（C 槽位压缩），随后起点 ≥0 的项右移 2（在 `0` 插入） | 不变 | 主轨总时长与内容 EOS 仍为 9 |
| 在 A/B 间拖入 D（1s，落点≈3） | `A[0,3) D[3,4) B[4,8) C[8,10)` | 起点 ≥3 的项右移 1 | 不变 | ghost 显示插入点 3、宽度 1s 与右移后的 B/C |

对照（磁性关闭）：删除 B 得到 `A[0,3) C[7,9)` 与 gap `[3,7)`；把 C 移到 A 前只是精确 move，其它项不动；拖入 D 精确落在落点帧，不位移既有内容且发生 overlap 时整体拒绝。

跨轨示例沿用同一基线，并新增非主视频轨 `V2`（`sync_locked=False`）含 `X1[7,9)`：

| 操作 | 结果 | 说明 |
| --- | --- | --- |
| 把 B（`[3,7)`）拖出主轨到 V2，指针精确时间 `t=1s` | `V1 = A[0,3) C[3,5)`；`A1`/`S1` 保持原时间；`V2 = B[1,5) X1[7,9)` | 源区间只压缩主轨，B 精确落在目标轨；其它轨内容不因 `sync_locked` 左移 |
| 把 X1（`[7,9)`，V2）拖入主轨，落点 `t≈3.5s` | `V1 = A[0,3) X1[3,5) B[5,9) C[9,11)`；`A1`/`S1` 起点 ≥3 的项右移 2；`V2` 留 gap | 最近主轨边界为 `3`，插入跨度 2；主轨内容 EOS `9→11`；源轨不压缩 |
| 把 linked pair（Video B 与 Audio companion `Ba`）拖出主轨到副视频轨 `V2`，`V2`/`A2` 是真实 linked 对（`Ba` 原在 A1），`t=10` | `V2 = B[10,14) X2[7,9)`；`A2 = Ba[10,14)`；`A1` 保持原时间；`V1 = A[0,3) C[3,5)`；`S1` 保持原时间 | pair 不拆散，两成员共享同一精确时间，Audio companion 由 A1 移到与 V2 真实配对的 A2；无关轨不参与源压缩 |
| 把 linked pair 拖出主轨到没有唯一可证明对应音频轨的副视频轨 | 结构化拒绝；Project/history/revision/dirty 不变 | 无 linked Clip、companion 分散或多重配对时不猜测目标、不拆分 pair |
| 把 A（`[0,3)`）拖出主轨到 `sync_locked=True` 的 V3（含 `Y1[7,9)`），`t=0` | `V1 = B[0,4) C[4,6)`；`V3 = A[0,3) Y1[7,9)`；`A1`/`S1` 保持原时间 | `sync_locked` 不扩大跨轨移出的位移范围；Y1 与其它轨内容不动，A 精确落在 `[0,3)` |
| 锁定 `A1` 后把 B 拖出主轨 | 结构化拒绝；Project/history/revision/dirty/selection/playhead 不变 | 任一参与轨 locked 整体失败 |
| 把 B 拖出主轨到已有内容占据落点的 V2 | 结构化拒绝 | 精确 move 碰撞整体失败，不静默覆盖 |
| 主轨与非主轨混合多选、或主轨非连续多选后拖出主轨 | 结构化拒绝 | 不支持组合不部分提交 |

### 21.6 supersede 关系

本节显式 `SUPERSEDE` 以下条款在“存在主视频轨且磁性开启”范围内的默认行为，其余范围继续有效：

- `TE-REQ-052A`：主轨磁性拖入按 `TE-REQ-102` 在边界插入并右移既有内容，取代“不移动既有 Clip”；落点不得静默改为 EOS/playhead 的部分继续有效。
- `TE-REQ-056`：主轨磁性 move/换序按 `TE-REQ-104` 压缩与插入，取代“不自动 ripple”；非主轨与磁性关闭时继续有效。
- `TE-REQ-057`：主轨磁性 end trim 按 `TE-REQ-105` 同步位移下游，取代“不暗中 ripple/roll”；显式 `Ctrl`+边缘路径保持独立。
- `TE-REQ-059`：主轨磁性 Delete 按 `TE-REQ-103` 压缩下游，取代“留下 gap、不自动 ripple”；非主轨与磁性关闭时继续有效。
- `TE-REQ-060`：不静默层叠/覆盖/挪位的底线继续有效；磁性位移是用户明确编辑产生的可预测位移，不属静默挪位。

`TE-REQ-049`（linked 原子）、`TE-REQ-050`（一个 history entry）、`TE-REQ-051`（失败零副作用）、`TE-REQ-016`/`TE-REQ-020`（Track owner 与 sync lock）、`TE-REQ-053`（Insert 参与轨）继续作为本节的原子性、锁与同步基础。

### 21.7 跨轨磁性 Move 细则

以下规则由 `TE-REQ-104` 与 21.4 的参与轨/原子性条款推导，固定跨轨磁性 Move 的坐标基准、求值顺序与拒绝边界：

- **坐标基准与求值顺序**：一次跨轨磁性 Move 在同一个 final-state batch 内完成。源压缩与目标插入都在**移动前**的 Timeline 坐标上求值：源压缩以源区间 end 为 pivot，把参与轨上起点不早于该 end 的项按精确 delta 位移；目标插入以 `magnetic_boundary` 返回的边界为 pivot，把参与轨上起点不早于该边界的项按插入跨度右移。被移动的 Clip 集显式放置到目标轨/边界，且从所有位移集合中排除，因此任一参与项只被位移一次。
- **目标轨与 sync-lock**：移出主轨只压缩主轨下游及这些 Clip 的 linked companion；目标轨、源 companion 轨上的无关内容和其它轨保持原位，与其 `sync_locked` 值无关。移入主轨同样只推动主轨下游及这些 Clip 的 linked companion。被移动 Clip 同样排除，任一参与项只位移一次、不被二次位移。拖动 ghost 与 release candidate 都由 `plan_magnetic_move` 的同一 final-state 计划求值（不再用单一拖动期合法区间），并由 Core collision owner 在 release 判定；精确时间重叠或无法合法完成时整体拒绝。
- **linked companion**：pointer primary 是换轨的唯一成员。移出主轨时，被移动 linked pair 的 Audio companion 按目标 Video 轨的显式持久配对（§25）移到其配对音频轨（同批新建 companion 轨时使用同一计划冻结的新轨 identity），按 primary 的同一精确时间增量放置，pair 的 link、source mapping 与共同时间关系不变；目标 Video 轨未配对时 companion 保持当前 Audio Track，不拒绝、不另建轨。移入主轨时，若主视频轨存在显式配对，Audio companion 迁移到该配对音频轨；未配对时保持原轨。任何层都绝不按轨道序号、名称、视觉位置、`AVClipLink` 或拖入历史猜测配对。主轨下游被压缩 Clip 的 linked companion 只随其对应主轨成员位移。companion 轨上的无关内容不因 `sync_locked=True` 参与跨轨主轨 Move。
- **selection 支持与拒绝**：源在主轨（换序/移出）时，selection 的 representatives 必须全部位于主轨并构成单个 Clip 或连续一段；源在非主轨且目标为主轨（移入）时，representatives 必须全部位于 primary 的源轨并连续。任一非连续多选、跨多轨混合多选、或非主轨成员混入主轨磁性操作，均结构化拒绝且不部分提交。源与目标都在非主轨、或磁性关闭时，不进入磁性路径，按 `TE-REQ-056` 精确 move。
- **locked、collision、source 与最小时长**：源主轨、目标轨、被移动 companion 轨或因对应主轨成员位移而实际参与的 companion 轨 locked 时整体拒绝；其它 `sync_locked=True` 轨的 lock 不扩大本次跨轨主轨 Move 的拒绝范围。目标轨或参与轨的 final-state collision、负时间或无法保持 link 完整性时整体拒绝。Move 不改变被移动 Clip 的 source range 与 duration，因此最小时长与 source handle 边界与 `TE-REQ-056` 一致；越界不产生半事务。
- **目标边界、Snap 与精确位置优先级**：磁性开启且有效目标为主轨时，app `magnetic_boundary` 是唯一目标边界，优先级高于 Snap；Snap 不得把落点移出最近主轨边界。磁性开启但目标为非主轨（移出）或磁性关闭时，按 pointer 精确帧时间放置，既有 Snap（`TE-REQ-061`–`TE-REQ-065`）行为不变。指针像素与缩放不进入工程时间。
- **预览与提交一致**：拖动期 ghost 的落点轨与横向位置必须与提交的同一 app 计划一致：目标为主轨时吸附最近主轨边界并允许进入将被推动的槽位；移出主轨时使用目标轨的精确合法区间。adapter 不重算位移集合或第二套边界。取消、Esc、拖出、切标签、关闭标签、stale 或最终校验失败时清除 ghost 且零副作用；一次成功操作只产生一个 `ProjectSession` 事务与一个 history entry。
- **gap 保留**：源压缩只位移起点不早于源区间 end 的项，源区间之前的既有 gap 保留；目标插入把边界及其后的 gap 作为整体随内容右移，不删除、不合并、不为跨轨操作整理无关历史空隙。

## 22. Media Panel 拖入空白区域创建副轨

状态：2026-09-16 用户确认产品目标；2026-09-27 实现与自动验证完成（owner、gate 与验证见 [Workspace Lifecycle §28.13](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)），正式 GUI 验收待执行；2026-11-18 追加 §22.5 视频带顶部新建副轨带。此增量面向“已有主轨时，把素材拖到主轨之外的空白画布，看到 Clip 预览，松手直接形成副轨”的工作流；不要求先用菜单创建副轨。

### 22.1 区域、时间与呈现

- `TE-REQ-115`（三类目标）：拖动必须区分已有真实轨道、完整零轨画布、非空 Timeline 的新建副轨区域。已有轨道内即使没有 Clip，也属于已有轨目标，不创建新轨。轨道集合之外、时间尺以下且 gutter 以右的可见空白编辑画布提供明确的新建区域；没有足够空白时，拖动期须提供可达的新建轨道带，不要求先建轨或缩小所有轨道。轨道间装饰缝隙、时间尺、轨头、工具栏、滚动条与窗口外不作为新建目标。
- `TE-REQ-116`（单一 Clip 预览）：进入新建区域时隐藏画布外的素材浮动卡片，复用同一 placement ghost 显示 Clip 外观、有效时长、参与分量及“新建视频轨道”或“新建音频轨道”提示。指针纵向用于选择新建区域，最终新轨按既有 Track Add 的同类默认顺序插入（即追加 Core 索引；带 Video 的新轨因此是该时刻最高的视频层，显示在视频带最上方，符合 `TE-REQ-014B`；视频带顶部新建带是 §22.5 的另一入口，它把新轨放到视频带内最高 Core 索引）；ghost 必须标明实际插入位置，不能承诺任意像素 y 将持久化。移回已有轨道恢复贴轨预览，移出编辑画布恢复素材浮动卡片；一次拖动只能有一个落点计划。
- `TE-REQ-117`（精确副轨时间）：新副轨按鼠标横向位置经既有时间映射得到的非负精确帧时间放置，不套用主轨 EOS、最近主轨插入边界或从零开始规则，不移动既有内容。真正零轨首放继续按 `TE-REQ-113` 从零开始并自动指定主视频轨；已有主轨上的后续放置继续按其既有规则。新建副轨不指定、更换或清除主轨身份，也不改变主轨顺序追加会话状态。

### 22.2 分量与原子性

- `TE-REQ-118`（建轨计划）：Video-only / No Audio 创建一条 Video 轨；Audio-only 创建一条 Audio 轨；linked A/V 默认以 Video 为直接分量，创建新的 Video 轨，音频目标若已有显式 source patch 则严格使用该目标并校验，否则为本次 pair 创建新的 Audio companion 轨，不猜测或覆盖已有 Audio 轨。显式关闭的分量不得重新启用，未确认流、多流歧义与不可证明范围仍整体阻塞。已有真实轨目标继续复用既有 companion 默认解析，不因本增量改变。轨道命名、identity、同类顺序、lock/sync-lock/mute/solo 默认值复用 Track Add；一手势只新建实际所需轨，不创建占位空轨链。
- `TE-REQ-119`（提交与失败）：hover 不写 Project、不创建真实轨或 Clip、不增 history。release 经 fresh admission、当前标签/session/revision 校验和最终目标校验，由唯一 Router/ProjectSession 在一个事务内完成建轨、Clip 与 link 放置；任一 explicit companion locked/collision、source 不合法或计划过期则整体拒绝并给出既有结构化原因与恢复动作，不改投主轨或其它轨。Esc、离开后在窗口外松手、切/关标签、renderer revoke 与迟到结果均零副作用。release 后不得立即按旧 Project 高度把纵向视口钳回顶部：本次新轨 placement 与期望 reveal 被冻结，成功提交并接受包含新轨的新 render envelope 后，才按新 `content_height` 钳制并确保新建轨及 Clip 可见；取消、拒绝、过期、失焦与 renderer revoke 仍撤销 presentation-only 新建带并按原内容安全钳制。Undo 一次撤销本次内容与新轨，保留此前已有轨；Redo 恢复 exact identity/顺序，Save/Reopen 保留轨道、Clip、link 与主轨身份。成功只做足够让结果可见的滚动，不改变 zoom、不跳回零点，不移动 playhead；Undo 回到更少轨道时安全钳制，Redo 后新轨仍可到达。

### 22.3 Owner、替代范围与实现停止线

`movix.app.target_patch` 继续拥有分量、范围和目标计划；Qt 只报告命中区域与指针，并消费同一计划的 ghost。`movix.editing` 复用受限 AddTrack + Place 原子组合与统一 history，Core 仍是工程真相；不新增第二 drag/placement/transaction owner，不把像素写入 schema。本节的实现与验证记录见 [Workspace Lifecycle §28.13](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#2813-media-panel-拖入新副轨区域accepted2026-09-27)。

本节显式 SUPERSEDE `TE-REQ-052A` 空 Timeline 例外段、`TE-REQ-114` 与旧 `TE-SC-031/042` 中“已有任何轨道时一律不得自动建轨”的限制，仅扩大到上述明确新建副轨区域；其它普通落轨、禁区与原子校验继续有效。Workspace Lifecycle §28.10/§28.12 的仅零轨允许 `new_tracks` 限制已由 §28.13 同批放开：app 最终 gate、共享 placement 计划与契约测试已更新，非空 Timeline 的新建区域只建实际所需轨且把直接放置分量放在新建 Track 上。

### 22.4 验收

| 场景 | 操作与预期 |
| --- | --- |
| `TE-SC-043` 新建副轨 | 已有主轨及内容，拖 Video-only 到轨道外空白区域的 2 秒处；显示“新建视频轨道”Clip ghost，hover 零事务；release 只新增一条副轨与 Clip，起点精确 2 秒，主轨身份及内容不变 |
| `TE-SC-044` linked / Audio-only | linked A/V 无显式音频目标时新增 Video+Audio 与完整 link；有显式音频目标时复用该轨且碰撞/锁定整体拒绝；Audio-only 仅新增 Audio。每次一次 history，Undo/Redo/Save-Reopen 保持完整关系 |
| `TE-SC-045` 区域切换与拒绝 | 同一手势在主轨、已有副轨、新建带、画布外切换，ghost/时间规则与最终目标一致；已有轨 gap 不误建轨；取消、stale、跨标签、非法范围无副作用；滚动缩放及 100%/150%/200% DPI 下命中正确，不跳左 |

自动验证必须覆盖 app 最终准入、editing 原子事务、真实 Qt 语义拖动及旧路径回归；正式 `movix --debug` 下由用户执行上述三场景并确认 Clip/新轨可见、控制台无 traceback，才关闭对应 GUI 门。SSH/offscreen 通过不能代替该证据。当前自动覆盖见 [Workspace Lifecycle §28.13](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#2813-media-panel-拖入新副轨区域accepted2026-09-27)。

### 22.5 视频带顶部新建副轨带（2026-11-18）

本节是 §22 的一个增量：从“轨道之外的空白画布”扩展到“视频带最上方一条始终可见的投放带”。它不新增第二拖放/排序/轨道身份 owner，建轨计划、事务、history 与主轨身份仍由 §22.3/§28.13 的同一 owner 拥有。

- `TE-REQ-156`（顶部入口与建轨）：Timeline 只要拥有至少一条 Track，就必须在视频带最上方保留一条可见、可拖入的新建副轨带：只有主轨时该带位于主轨上方，已有视频副轨时该带位于最上方视频副轨之上。该带拥有真实纵向空间（随轨道栈一起滚动，任何缩放下都存在），不需要先手动创建空轨，也不依赖偶然剩余的画布空白；完整空 Timeline 不预留该带，首放继续按 `TE-REQ-113`。常态下该带以既有 Timeline 样式留白并显示本地化轻量提示；拖入有效视频素材时高亮该带并给出既有 Clip ghost（ghost 占据新建轨真正插入的槽位），非法投放沿用既有拒绝反馈，仅悬停不得提前创建轨道。
- `TE-REQ-157`（投放结果）：在该带释放含视频内容的素材时，每次在同一个 `ProjectSession` transaction、同一个 history entry 内创建一条新的视频副轨并插入 Clip，新建副轨是现有视频轨中最上方的一条，同时占有视频带内最高的 `timeline.tracks` 索引，因此既是显示在最上方的 lane 也是最后合成的层（`TE-REQ-014B`），`Sequence.main_media_track_id` 不变；横向落点沿用 `TE-REQ-117` 的精确帧时间、Snap 与 source range 规则；新建副轨的磁性默认关闭（`TE-REQ-099`）；重复拖入该带总是创建新的最上方副轨，不复用上一次创建的轨道；拖到已有轨道时继续使用既有落轨规则。纯音频素材在该带整体拒绝，不改变音频布局；音视频复合素材仍是同一复合 Clip 与其同步关系（`TE-REQ-118`、ADR-0008），不恢复配对轨路线也不拆出伴随音轨。该带是 presentation 目标，不是 Track：不进入 Project/schema/history。Undo 一次撤销 Clip 与新轨，Redo 恢复相同内容与轨道顺序，Save/Reopen 保持内容、顺序与主轨身份；Esc、拒绝、stale、失败与仅悬停都不得留下空轨或改变工程。
- 实现边界：顶部入口必须是**真实 Core 轨道顺序**的结果（`AddTrackEdit` 与 `ReorderTrackEdit` 在同一批次内），不得靠视觉反转制造第二套轨道顺序；新建轨借“视频带内最高 Core 索引”与显示投影（视频带索引降序）同时取得“显示最上”与“最后合成”，因此不得只在 Preview 或 Export 单独反转层列表，也不得新增独立显示顺序或 z-index 字段。带的高度、位置、命中区域与显示顺序由唯一 `TimelineViewModel` 推导，Qt adapter 只消费该投影，建轨计划仍由 `movix.app.target_patch` 产出并由 `TimelineEditCoordinator` 在唯一 transaction 内组合。底部空白画布（`TE-REQ-115`）与显式 Track Add 的既有插入顺序不因本节改变。

| 场景 | 操作与预期 |
| --- | --- |
| `TE-SC-063` 顶部新建副轨 | 只有主轨时该带在主轨上方可见并可投放；连续两次投放各建一条新的最上方副轨，不复用前一条，且两条副轨在同一节目时间都有可见内容时最新那条同时覆盖前一条与主轨，降低其透明度按同一层级透出下层；多轨、滚动与缩放下入口可到达且 ghost 与提交位置逐值一致；新轨磁性默认关闭、主轨身份与其他轨顺序不变；video-only 与复合 A/V 素材内容正确；拖到已有轨不误建轨；取消、拒绝、stale 零副作用；Undo/Redo 与 Save/Reopen 精确恢复；删除新副轨最后一个 Clip 后按 `TE-REQ-017` 同批移除该空轨 |

自动验证见 [Workspace Lifecycle §28.24](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#2824-视频带顶部新建副轨带2026-11-18) 与 `tests/ui/test_qt_media_drop_top_track_semantic.py`。

## 23. 已有 Video 轨的伴随音频目标

状态：2026-10-01 用户确认产品规则；实现与自动验证见 [Workspace Lifecycle §28.14](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#2814-已有-video-轨的伴随音频目标accepted2026-10-01)，正式 Windows GUI 验收待执行。本节解决“Media Panel 把带声音素材拖到已有 Clip 的副轨时因伴随音频目标不唯一而报 `patch_target_missing`”的用户反馈，只改变已有 Video 轨落点的伴随目标规则。§25（`OPEN-086`）接受显式持久 V/A 配对后，本节第 23.1 条的第 2/3 优先级改由该持久配对决定，不再从 Clip 的 `AVClipLink` 推导；`TE-REQ-126`–`TE-REQ-128` 的建轨、最终 gate、预览一致与失败/stale 边界继续有效。

### 23.1 范围与分量

- `TE-REQ-125`（范围、分量与伴随优先级）：本节适用于 Media Panel → Timeline Add 且直接落在已有 Video Track 的素材；主轨与副轨使用同一规则，分别保留各自既有时间、磁性与插入语义。视频目标始终是鼠标当前命中的真实 Video Track；音频目标按以下优先级解析，不按轨道序号、名称、相邻位置、可见行号、第一条 Audio Track 或历史拖入顺序猜测：
  1. 用户在正式 source patch 区域显式声明并启用的 Audio target（`TargetPatchSession.patch_target_is_explicit`）被严格尊重；缺失、类型不符或 locked 时结构化拒绝，不静默改用别轨也不新建轨；多个显式目标无法唯一确定时保持明确歧义拒绝。`apply_default_patches` 自动解析出的目标不算显式声明。
  2. 无显式 Audio target 时，读取鼠标目标 Video Track 的显式持久配对（§25）：存在配对且配对 Audio Track 存在、kind 正确、未 locked 且最终无 collision 时复用该轨；配对轨 locked 或最终 collision 时明确拒绝，且不另建轨逃避约束。目标 Video Track 为空但已配对时同样复用其配对轨。
  3. 目标 Video Track 没有显式配对时（含空轨），在同一事务内为本次素材新建一条 Audio companion Track 并同时建立该 Video 轨与新 Audio 轨的配对，使后续 linked 跨轨 Move 可稳定路由；不读取、不推断既有 `AVClipLink`，也不按序号、名称或位置猜测。
- `TE-REQ-126`（受限伴随建轨与最终 gate）：Video-only / Audio patch 显式关闭只放 Video，不新建 Audio Track；Audio-only，以及 linked 素材直接拖到已有 Audio Track 的伴随 Video 行为保持既有契约，不镜像扩展建轨规则。新建 Audio companion Track 复用 Track Add 的 identity、命名、同类顺序与 lock/sync-lock/mute/solo 默认值，视频仍落在已有目标 Video Track。app 最终 gate 不得无条件放行 `new_tracks`：非空 Timeline 只额外接受“直接 Video 分量落在已有、由鼠标明确指定的 Video Track，且仅新建 Audio companion 轨”这一精确场景；建 Track、放两个 Clip 与建 `AVClipLink` 属于同一 `ProjectSession` transaction、同一 history entry，并同时建立该 Video 轨与新 companion 轨的显式配对（§25）；Source Monitor Append/Insert/Overwrite 的目标规则与 Timeline 内 Clip Move 不因此改变。主轨磁性开启且直接 Video 落在主轨时，本次 drop 仍按既有磁性插入语义提交，只把新建的 Audio companion 并入同一事务。
- `TE-REQ-127`（预览与提交一致）：hover 必须准确区分“复用已有 companion”与“新建 companion”；新建伴随 Audio 轨时必须用既有 ghost/提示路径让用户理解松手会新增音频轨，静态文案走既有 Qt i18n。指针移到不同 Video Track 时按当前真实目标重新解析 companion，不沿用上一轨结果；ghost 的视频落轨、时间、参与分量、伴随目标与新建轨计划必须与提交一致。hover 不创建真实 Track/Clip，不写 Project/history/dirty/revision。
- `TE-REQ-128`（失败、stale 与生命周期）：缺流、多流歧义、不可证明 source range、offline/changed、stale、locked、source 不合法等既有阻塞不放宽；显式目标或唯一伴随轨 locked/collision、视频目标 collision 时整体拒绝且不留下孤立 Audio Track。admission pending 期间目标 Track、linked 关系、patch/target、Project revision 或标签变化时按既有 correlation 取消/拒绝旧计划。Esc、窗口外松手、切/关标签、失焦、renderer revoke、失败与迟到结果零副作用。Undo 一次撤销两个 Clip、`AVClipLink` 及本次新建的伴随轨，复用的已有伴随轨不删除；Redo 恢复精确 identity 与顺序，Save/Reopen 保持结果；新增隐藏 Audio companion 不得使视口跳顶、横向回零或把视线移离视频落点。

### 23.2 替代范围

本节显式替代 `TE-REQ-114` 与 §13/§21 相关文字、以及 [Workspace Lifecycle §28.10](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#2810-media-panel--timeline-direct-placementaccepted2026-09-13) 中“已有 Video 轨落点的 companion 不唯一时一律 `patch_target_missing` 拒绝”的旧规则，替代范围仅限已有 Video Track 落点的 Audio companion 解析；已有 Audio Track 直接落点、Source Monitor 的 Append/Insert/Overwrite 目标规则、以及 §22 的新建副轨区域规则继续有效。`TE-REQ-121`–`TE-REQ-124` 属影片带增量，与本规则无关。

### 23.3 验收

| 场景 | 操作与预期 |
| --- | --- |
| `TE-SC-051` 复用唯一 linked companion | V2 上已有 linked Clip 且其 Audio companion 在 A2，工程同时有 A1/A2/A3 且无显式目标 → 把带声音素材拖到 V2 的合法空隙：ghost 合法且不宣告新建音频轨，release 后视频落 V2、音频复用 A2，A1/A3 不变，一次 history；多个 linked Clip 的 Audio companion 都在同一轨仍唯一复用；unlinked/video-only 与 linked 混合时仍按 linked 关系复用；把指针移到没有 linked 关系的 V3 时 ghost 改宣告新建音频轨并按当前视频轨提交 |
| `TE-SC-052` 显式目标与失败边界 | 显式 Audio 目标 A3 与 V2 既有 companion A2 不同时尊重 A3；显式目标 missing/locked/collision、推导出的唯一伴随轨 locked/collision、视频目标 collision、非法 `new_tracks` payload 均精确拒绝且不新建轨、不留残留 Audio Track；Audio disabled/video-only 不新建伴随轨；主轨磁性 on/off 的落点与 final-state 音频碰撞校验不退化；Undo/Redo、Save/Reopen、pending-stale、Esc/失焦/切标签零副作用 |

自动验证由 app 计划/最终 gate 测试与真实 Qt 语义拖放覆盖；正式 `movix` / `movix PATH_TO_PROJECT` 下由用户执行上述场景并确认轨道/Clip 身份、视口不跳顶与控制台无 traceback，才关闭对应 GUI 门。SSH/offscreen 通过不能代替该证据。


## 24. Timeline 已有 Clip 拖入空白创建副轨

> 2026-10-04 当前拖动规则补充：既有 Clip Move 与 Media Panel Drop 共用 app 的磁性边界和尾部排列计划。每条 MEDIA Track 独立决定磁性参与；目标为开启磁性的非空轨时，按最近边界插入，内部 gap 的后侧起点映射到前一个 Clip 的末端，插入后目标下游按顺序连续排列，因此 `A gap B` 插入 C 得到 `A C B`。保留首个 Clip 前的原有留白；空轨/新轨按指针时间落位。Move 移出任何开启磁性的源轨时闭合移走区间；关闭磁性的源轨保留原时间。拖动编辑只改变源轨和目标轨，不以其他轨的 sync lock 推动或拒绝落位；显式 Source Insert/Delete 的同步规则不变。本条 supersede TE-REQ-104A/本节旧“副轨源不动”及“Media Drop 仅主轨磁性 Insert”的拖动描述。Move 和 Drop 的手持卡片左边界均止于时间 0；落点框与提交位置一致，非法位置无落点框，取消零副作用。


用户确认的结果：副轨已有三个 Clip 时，可拖其中一个到轨道集合下方的空白编辑画布，松手直接形成新副轨。此规则扩展 `TE-REQ-056` 的目标区域；§22 的 Media Panel 放置仍走原有入口。跨轨主轨 Move 的局部位移规则已原位更新 §21.4/§21.7；显式 Insert、Media Panel 磁性插入、主轨换序/Delete/Trim 的 sync-lock 规则不变。

- 新建区域复用 §22 的可见空白与可达新建带；真实空轨仍是已有轨目标，装饰缝隙、ruler/gutter/scrollbar/窗口外不建轨。轨道铺满窗口时保留可滚动到达的新建带，Move 手势中允许纵向 wheel navigation；横向 offset 与 zoom 保持冻结。滚动仍通过当前 exact drag binding 的 focus/selection/Project revision gate，不改变 Project/history，也不放开其它编辑手势或 viewport 命令的拖动门禁。Video/Audio 新轨沿用 Track Add 的命名、默认控制状态与同类顺序。ghost 标识实际插入位置并通过既有 i18n 提示新建轨道；移回已有轨即恢复已有 Move 候选。
- pointer primary 进入同类新轨；其它未关联选中成员保持原轨并共享同一精确时间增量。linked composite 必须整体离开原轨组：除 primary 的同类新轨外，同一计划为 companion 创建所需的 Video/Audio 新轨并把 companion 共同移入，避免主轨源压缩后 companion 与下游 linked 内容在旧轨碰撞；不复制 Clip、不改变 source mapping/link，仍只投影一张 composite card。新轨不成为主轨。横向落点按既有精确帧时间与 Snap 规则；移出主轨仍按 §21.4 压缩源区间。
- app 在 press-time 冻结未发布的直接新轨及可选 companion 新轨 identity/kind/name，Qt 只映射区域与指针并消费 app final-state 候选。hover 不建真实轨、不增 history。release 经唯一 exact drag binding 和 ProjectSession，一次事务完成 `AddTrack* + MoveClips` 及 `TE-REQ-124` 的变空源轨清理；每条新增轨都必须被本次 Move 使用，禁止遗留占位空轨。Undo 一次恢复完整旧状态，Redo 恢复 exact identity/顺序，Save/Reopen 保留结果。
- locked/source/collision/负时间/stale 整体拒绝，不遗留空轨；Esc、失焦、切标签、renderer revoke 与窗口外松手零副作用。提交成功后新轨/Clip 可见，zoom、横向视口和 playhead 不变；取消撤销 presentation-only 新建带。

验收：V2 含三个 Clip，分别移动头/中/尾 Clip 到新建区，V2 其余 Clip 不动；覆盖 Video-only、Audio-only、linked A/V、保留/清理源轨、已有轨↔新建区切换、取消、锁定/碰撞、滚动及 Undo/Redo/Save-Reopen。把 V2 的一个 Clip 移入磁性主轨，只有主轨下游及其 linked companion 让位，V2 剩余两个 Clip 原位；不改变其它磁性操作。

正式 GUI 验收待用户通过 `movix PATH_TO_PROJECT` 执行上述操作，检查新建提示、落轨位置、音画关联、窗口/轨道/Clip 可见、文字与轨道线、Undo/Redo、保存重开及控制台无 traceback。自动 Qt/offscreen 回归不替代该证据。

## 25. 显式 V/A 轨道配对 — `OPEN-086`（Superseded）

**历史设计，未实现、不得继续实施**：本节以及它对 §4.1、§8.3、§21、§23 的配对增量，已被 §26 `OPEN-087` 的复合 Clip 模型替代。下文保留方案取舍背景；其中“设计接受”、配对菜单、空配对轨豁免及 `TE-REQ-129`–`TE-REQ-138`、`TE-SC-053`–`TE-SC-055` 不再作为新实现的验收依据。

状态：**`REVIEW-DESIGN-TIMELINE-EXPLICIT-TRACK-PAIRING-086 = Accepted`（设计接受，实现、迁移与 UI 未开始）**。本节锁定用户可观察行为；数据模型、不变量、owner、JSON 编码与事务边界由 [Sequence / Program Model §4.5](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.4 §3](../formats/PROJECT_JSON_V0_4.md) 与 [Workspace Lifecycle §28.16](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 拥有。本节不新增 renderer、第二 placement/move owner 或 UI 细节。

### 25.1 目标与范围

用户需要能建立稳定的轨道配对（例如 `V1 <-> A1`、`V2 <-> A2`、`V3 <-> A3`），使 linked A/V Clip 在已配对视频轨之间自由、可逆地拖放。当前从现有 Clip 的 `AVClipLink` 反推视频轨对应音频轨的做法不稳定：视频轨为空时无法得出配对；同一视频轨的 linked companion 分散在多条音频轨时配对歧义；Clip 被移动或删除会改变配对依据。因此该关系必须独立于 Clip 是否存在、是否 linked、是否被移动或删除，并持久化到 `.movix`。

**首版范围**：一对一显式持久 V/A 配对；建立/更换/解除；linked A/V 跨轨 Move 的 companion 迁移；建轨/删轨/重排/主轨独立；locked/collision/stale 拒绝；保存重开与 Undo/Redo。**明确非目标（延后）**：一条视频轨对多条音频轨、辅助音轨、配音/送话、channel/总线路由、跨 kind 配对、配对组（group）、按媒体内容自动推断配对、从轨道视觉位置推断配对。

### 25.2 用户可观察行为

- `TE-REQ-129`（显式配对与独立性）：视频轨与音频轨之间可以建立一条显式、持久的 V/A 配对。配对只由两条 Track 的稳定 identity 决定，独立于任何 Clip、`AVClipLink`、`Sequence.main_video_track_id`、`locked`/`sync_locked`/`muted`/`soloed`、轨道名称、书写顺序与可见位置；两条空轨同样可以配对。建立/解除配对不创建、移动或删除任何 Clip，不改变任何 link、source mapping、Timeline 时间、节目内容或声音。
- `TE-REQ-130`（一对一）：第一代每条 Track 至多属于一条配对。同一条 Video Track 不能同时与两条 Audio Track 配对，反之亦然；同一 kind 的两条 Track、字幕或未来专用轨与音视频轨、以及 Track 与自身都不能配对。需要多音频或路由的结果明确不在首版，也不得用“多条一对多配对”伪造。
- `TE-REQ-131`（建立、更换与解除）：用户可在 Video 轨轨头把该轨与一条 Audio 轨配对，或在 Audio 轨轨头把该轨与一条 Video 轨配对；也可解除当前配对。每次成功是可理解的一个事务：一次 history entry、造成 dirty、支持 Undo/Redo 与 Save/Reopen。更换配对时，若任一端点已属于另一条配对，同一事务内先解除涉及的旧配对再建立新配对，Undo 一次精确恢复原配对集合，Redo 再应用；选择伙伴的界面必须显示各候选轨当前配对状态及本次会解除的旧配对，不得静默解除。解除配对只删除配对关系，不 unlink 任何 Clip，不删除、移动或静音化任何内容。失败、取消、stale、切标签均零副作用。
- `TE-REQ-132`（建轨与同批伴随建轨）：显式 Track Add 只创建一条未配对轨道，不自动配对。当同一次放置事务同时新建 Video 轨与其 Audio companion 轨时（空 Timeline 首次 linked A/V 拖入、§22 新建区域、§23 已有 Video 轨落点新建 companion），该事务必须同时为这两条轨建立配对，使松手后的持久状态与用户手动配对各一次 Undo 一致。新建轨不成为主轨，配对不改变主轨身份与顺序追加上下文。
- `TE-REQ-133`（删轨与隐式空轨清理）：显式删除一条已空的已配对 Track 时，同一事务内删除该配对，存活的伙伴轨恢复未配对；删除仍有 Clip 的 Track 继续按 `TE-REQ-016` 拒绝。隐式空轨清理（`TE-REQ-017`、`TE-REQ-124`）不得删除任何显式配对的端点轨道，也不得因而移除其配对与主轨身份；未配对的空轨仍按各自条款清理。同类重排、重命名、lock/sync lock/mute/solo 切换与内容编辑都不改变配对。配对与解除配对不改变 Clip、时间或 link，因此允许作用于 locked 轨（与 Rename/Reorder 同类），但 locked 配对轨仍按 `TE-REQ-135` 成为后续 Move 的合法拒绝原因。
- `TE-REQ-134`（主轨身份独立）：`Sequence.main_video_track_id` 与配对互不影响。指定、更换、取消主轨，删除主轨，以及主轨上的内容编辑都不建立、更换或删除配对；配对不要求任一端是主轨，主轨也可以是未配对轨道，非主轨视频轨也可以是配对端点。
- `TE-REQ-135`（linked A/V 跨轨 Move 的目标决策）：当被拖动 linked A/V pair 的 pointer primary 是 Video 成员，且纵向目标 Video Track 与源 Video Track 不同时，Audio companion 的目标轨按以下唯一规则解析：
  1. 目标 Video Track 存在显式配对 → companion 目标 = 该配对 Audio Track（自动同步迁移）；
  2. 目标 Video Track 未配对 → companion 保持当前 Audio Track，不按序号、名称、相邻、可见行号、`AVClipLink` 或拖入历史猜测，也不拒绝、不另建轨。
  磁性与非磁性（`TE-REQ-056` 基础 body Move）使用同一 companion 规则；磁性只额外决定 Video primary 的时间、插入边界、源压缩与下游位移。两成员与其余多选成员共享同一精确时间增量并一次原子提交。规则 1 成立时，若配对 Audio Track 不存在、kind 不符、locked 或 final-state collision，整个 Move 结构化拒绝且零副作用；规则 2 成立时，若当前 companion 轨 locked 或 final-state collision，同样整体拒绝。Move 不改变配对本身；把同一 linked pair 从 V1 移到已配对的 V3 再移回 V1，companion 必须分别迁到 A3、回迁 A1，形成可逆结果。
- `TE-REQ-136`（独立 Clip Move 不受影响）：未 linked 的 Video 或 Audio Clip 的普通同轨/跨轨 Move 不因源轨或目标轨是否配对而改变行为、时间、轨或 selection。配对不是 Clip link：它不移动、不创建、不删除任何独立 Clip，也不让 video-only Clip 自动获得音频 companion。linked pair 的 selection、单卡、link、source mapping 与原子性继续由 `TE-REQ-026`、`TE-REQ-049` 拥有。
- `TE-REQ-137`（owner 与禁止猜测）：配对数据与查询的唯一 owner 是 `movix.core` 的 Timeline graph；`movix.editing` 拥有唯一 mutation 与事务；`movix.app` 拥有命令、放置计划与 companion 解析；Qt 只投影轨头配对状态与菜单可用性并发送 opaque track intent，不得从轨道序号、名称、可见相邻、y 坐标、拖入历史或现有 `AVClipLink` 推导配对。`TE-REQ-125` 第 2/3 条的 `AVClipLink` 推导与 `movix.app.linked_audio_companion_track_ids` 路线在本能力接线时同批删除，不保留 fallback、第二 reader 或兼容字段（删除条件见 [Workspace Lifecycle §28.16](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)）。
- `TE-REQ-138`（呈现与可理解性）：轨头必须以非颜色方式显示配对状态与伙伴轨名称/标识，并与 `MAIN`、lock、sync lock、mute/solo、target/patch 视觉不混用；`⋮` 菜单提供建立/解除配对入口，菜单项在无法配对的 kind 上禁用并给出原因。hover、选择、菜单打开与配对预览不写 Project、不 dirty；只有用户明确提交才产生 mutation。

### 25.3 与既有条款的关系

- `TE-REQ-104`（跨轨移出/移入主轨）与 §21.7 **linked companion** 的 companion 目标解析由“目标 Video 轨真实 `AVClipLink` 配对”改为“目标 Video 轨显式持久配对（§25）”；目标未配对时 companion 保持当前 Audio Track，不再整体拒绝。`TE-REQ-104` 的源压缩范围、目标精确落点、主轨边界插入、selection 支持边界、Snap 优先级与 gap 保留条款继续有效。
- `TE-REQ-125` 的伴随优先级第 2/3 条由显式配对与“未配对时新建 companion 并同批配对”取代；`TE-REQ-126`–`TE-REQ-128` 的受限建轨、最终 gate、预览一致与失败/stale 边界继续有效。
- `TE-REQ-056` 的“companion 与其余多选成员保留各自原 Track”在目标 Video 轨存在显式配对时由 `TE-REQ-135` 规则 1 取代；其余情形（未配对目标、非 Video primary、独立 Clip）保持原规则。
- `TE-REQ-049`（linked 原子）、`TE-REQ-050`（一个 history entry）、`TE-REQ-051`（失败零副作用）、`TE-REQ-016`/`TE-REQ-020`（Track owner 与 lock）、`TE-REQ-107`（磁性原子性与拒绝）继续作为本节的事务、锁与原子性基础。
- `TE-REQ-017`（删除最后 Clip 后清空空轨道）与 `TE-REQ-124`（跨轨 Move 后清理变空源轨）对**已配对**轨道被本节取代：隐式空轨清理不再删除配对端点，也不因此移除配对与主轨身份；未配对轨道继续按各自条款清理。显式 Track Remove 仍同时删除轨道与其配对。

### 25.4 验收

| 场景 | 操作与预期 |
| --- | --- |
| `TE-SC-053` 显式配对与可逆跨轨 Move | 建立 `V1 <-> A1` 与 `V3 <-> A3`（两条空轨也可配对）；V1 上放置 linked A/V pair（V1 只有这一个 Clip），把 Video primary 拖到 V3 → Audio companion 由 A1 迁到 A3，两成员共享同一精确时间与 link，移出后变空但已配对的 V1/A1 保留；再拖回 V1 → companion 回迁 A1；Undo/Redo、Save/Reopen 保持配对与 Clip 位置；目标 Video 轨为空但已配对时同样成功 |
| `TE-SC-054` 建轨/删轨/重排/解除/主轨独立 | 显式 Track Add 产生未配对轨；同一事务新建 companion 时自动配对；删除已配对空轨同事务删除配对且伙伴恢复未配对，删除非空轨拒绝；同类重排/重命名/lock/mute/solo 不改配对；解除配对不动任何 Clip/link/声音；主轨身份与配对互不影响；locked 轨仍可配对，但 Move 到 locked 配对轨整体拒绝 |
| `TE-SC-055` 未配对目标、独立 Clip 与拒绝 | 目标 Video 轨未配对 → companion 保持当前 Audio Track 且不报错；未 linked 的 Video/Audio Clip 跨轨 Move 不受配对影响；配对 Audio Track locked 或 final-state collision → Move 整体结构化拒绝、零副作用；取消、Esc、切标签、stale 零副作用；不存在按序号/名称/相邻/`AVClipLink` 的隐式配对 |

自动验证必须覆盖 Core 配对不变量与查询、editing 单事务与 Undo/Redo/Save-Reopen、app companion 解析与放置计划、以及真实 Qt 语义拖拽与轨头菜单；正式 `movix` / `movix PATH_TO_PROJECT` 下由用户执行上述场景并确认配对标识、companion 迁移、窗口/轨道/Clip 可见、Undo/Redo/Save-Reopen 与控制台无 traceback，才关闭对应 GUI 门。SSH/offscreen 通过不能代替该证据。

## 26. 复合 Clip 与元素分离 — `OPEN-087`

### 26.1 目标、状态与范围

状态：**产品方向已确定（2026-09-19）；已按 [ADR-0008](../adr/0008-composite-clip-element-aggregate.md) 原子实现并切换为 v0.5 生产模型（Core/JSON/editing/app/Qt/Program 均只消费 `Timeline → Track → Clip → Element`）**。各 owner 技术契约已收口，见 [ADR-0008](../adr/0008-composite-clip-element-aggregate.md) 及 [Core §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md)、[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[Program §27](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Workspace §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Rendering §12](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[Filmstrip §12](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Waveform §12](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)。首版每 Clip 至多一个 Video Element（P1 = A），多视频输入的 Detach 层序等价不在首版范围（Core/reader 拒绝）。用户在 Timeline 直接选择、拖动、裁剪和删除的最小实体始终是 Clip。

### 26.1.1 首版支持范围决定（2026-09-19，用户确认）

首版每个 Clip **至多包含一个 Video Element**，允许零个或多个 Audio Element 与 Subtitle Element。该不变量由 Core 统一校验，构造、编辑与 JSON reader 复用同一不变量，不在 codec 或 app 放置 gate 单独限制；容器仍为稳定有序 `elements`，不为未来多视频建立额外持久层序字段、空枚举或预留 API。

因此：

- `TE-REQ-150`“多个结果按原元素顺序排列”在首版只会在“一个 Video 结果 + 一个或多个 Audio/Subtitle 结果”上发生；**不存在多视频结果，也不存在“全部分离多个视频结果后画面必然不变”的承诺**。该推论在层序模型下不成立（同一 Track 的全部 Element 在全局层序中是连续一段，移到另一条 Track 必然改变相对顺序），因此不得作为验收预期或等价性证据。
- **多音频 Element 的真实创建入口属于本次实施范围**（当前不存在：四个放置 edit 与 Source patch 均为单 video/单 audio 标量）。用户已确认 **Q1-A（2026-09-19）**：复用现有 Source patch 区 AUDIO 流选择器改为多选，候选为该 Asset 已确认的音频流，默认保持现有单流行为，选中集合按稳定候选流顺序排列，不新增第二份选择状态；关闭 AUDIO patch 时不放置音频 Element。精确换算与拒绝边界见 [Core §15.12](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 与 [Workspace Lifecycle §29.8](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。不允许用手写 fixture 或直接构造 Core 对象冒充用户路径。
- 多视频合成、图片 Element、文字/字幕内部属性编辑与真实渲染属后续任务；重开条件与分层见 [Core §15.11–15.12](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)。
- 已存在的 Text/Subtitle 存储、编辑与分离能力保留并迁移，不因本轮聚焦 A/V 而删除；但在出现真实字幕渲染 consumer 之前，其画面等价验收保持未完成，不能用“同为 unsupported”代替真正的字幕渲染验收。Video、Audio、Image、Subtitle 是 Clip 内的组成元素；多元素 Clip 具有一份公共节目位置，表现为一张卡片。元素只有被分离为独立 Clip 后，才获得独立的 Timeline 编辑生命周期。

```text
Timeline
└── Track（Media / Subtitle）
    ├── Clip A（公共时间范围、稳定 identity）
    │   ├── Video
    │   ├── Audio
    │   └── Subtitle
    ├── Clip B
    │   ├── Video
    │   └── Audio
    └── Clip C
        └── Image
```

这是内容所有权的改变，不能仅把旧 linked pair 改名或增加一层 UI group。目标模型不包含 `AVClipLink`、`AVTrackPair`、`linked_groups`、`clip_groups`、`track_bundles` 或 `Track.linked_tracks` 作为联动真相。一个 Clip 只属于一条 Track；一个 Element 只属于一个 Clip。

本节确定支持多元素的产品模型，以及右键按元素分离/全部分离的工作流。多视频、多音频、字幕与图片可作为元素类别，但本节不等于其全部导入、字幕编辑、合成、效果和播放能力已经完成。具体支持矩阵、同 Clip 多视觉元素叠放、多音频混合与现有 consumer 的落地范围须按 §26.8 收口；不能仅有 JSON 数组就宣称支持。变速、冻结帧、嵌套 Clip、通用分组、重新组合独立 Clip 和自动复用邻轨不在本次已冻结操作范围内。

### 26.2 Clip、Element 与 Track 的职责

- `TE-REQ-139`（唯一编辑实体）：每个 Clip 有稳定 ID、名称、一份公共 `timeline_range` 和至少一个 Element。选择、Move、Delete、基础 Trim、Split 和 Timeline 碰撞以 Clip 为单位；Element 不单独出现在轨道 `items` 中，不拥有独立全局 Timeline 起点或独立卡片命中区域。selection/hover 等交互状态仍由 session 拥有，不因 Clip 成为聚合根而写进工程文件。
- `TE-REQ-140`（内容与共同属性）：Clip 持有公共节目放置和容器属性，Element 持有类型、媒体引用或文本、源时间映射以及适用的元素属性。媒体型元素引用既有 Asset/Stream，不复制媒体文件；文本与静态图片不伪造不存在的媒体流或 source duration。元素 ID 在分离前后保持。类型、效果、mute/gain 等字段的确切归属由对应 Core/Program Contract 定义，本 PRD 不新增通用效果或公共 API。
- `TE-REQ-141`（有序元素与 primary）：`elements` 为稳定有序集合；`primary_element_id` 必须命中其中一个元素，代表卡片默认呈现/名称来源的首选，不代表 Clip identity，也不让其他元素停止播放或混合。原 primary 保留时不改；它被分离后，原 Clip 剩余集合中的第一个元素成为新 primary，不按媒体类型或 hash/map 顺序猜测。纯 Audio/Subtitle 的卡片使用适用的波形/文字呈现，不要求伪造视频缩略图。
- `TE-REQ-142`（轨道兼容）：`TrackKind` 的目标类型为 `Media`、`Subtitle`。含至少一个非 Subtitle 元素的 Clip 属于 Media；全部元素均为 Subtitle 的 Clip 属于 Subtitle。Media 接受 Video-only、Audio-only、Image-only 及包含 Subtitle 的混合 Clip；Subtitle 只接受 Subtitle-only Clip。空元素集合非法。Track kind 不因单个 Clip 被编辑而改变，否则会影响同轨其他内容。

### 26.3 时间与普通编辑

- `TE-REQ-143`（公共放置与局部映射）：`Clip.timeline_range` 决定全局开始时间和容器时长；元素具有相对 Clip 起点的局部有效范围（设计名 `clip_range`）及适用的 source mapping。局部范围必须在容器时长内，局部开始不早于零。元素有效期之外没有该元素的媒体贡献；不能自动补帧、延长声音或把字幕铺满容器。所有工程时间使用既有精确 Time/TimeRange，不用浮点或示意整数毫秒作为持久编码。
- `TE-REQ-144`（整体移动）：拖动只改变 Clip 的所属 Track 和公共开始时间，内部顺序、ID、局部范围及源映射不变。Video、Audio、Subtitle 因而共享同一移动增量，不再解析 companion 落轨。跨兼容轨和新建轨区使用同一最终计划；碰撞按完整 Clip 容器范围判断，不能利用内部无贡献区绕开同轨禁止重叠的规则。磁性移出/移入主轨继续只改变主轨规定的下游 Clip，无关轨内容不随本次跨轨 Move 漂移。
- `TE-REQ-145`（分离的时间等价）：Detach 仅改变 Element → Clip → Track 的归属。每个结果 Clip 继承原公共 `timeline_range`，全部元素的局部范围、source mapping、文本 cue 相对时间与适用参数保持；不能自动把短元素贴到零点或收紧结果 Clip 时长。例：Clip 从 100 秒开始，Audio 局部从 0.5 秒起贡献 9 秒，分离后该 Audio 仍从节目 100.5 秒开始，结果 Clip 仍保持原容器范围。分离不得因轨道位置/混音控制改变而意外改变用户听到或看到的内容；实现前须按 §26.8 定义控制状态与视觉层级的等价规则。

普通 Move 不改变局部映射；Trim/Split 则必须按局部有效范围计算相交、裁剪和重新定位，不能把 Detach 的“映射原样保留”机械套到它们。Split 不得制造零长元素或空 Clip；短元素、内部 gap、切点不命中某元素、source handle 不足、primary 未落入某侧的规则须在对应 editing/Core Contract 定义并验证。已有裁剪能力不得被静默删去或以 unsupported 假装接线完成。

### 26.4 右键分离与 identity

- `TE-REQ-146`（入口）：多元素 Clip 的右键菜单提供“分离 / Detach”，子项按 `elements` 稳定顺序列出具体元素（类型加用户可区分的名称，同类重名时追加稳定显示序号），并提供“全部分离 / Detach All”。单元素 Clip 不显示分离菜单。首版每次分离一个指定元素或全部元素；不隐含“拆出所有 Audio”或多元素勾选模式。静态文案走既有 Qt i18n，媒体名称等用户数据不翻译。
- `TE-REQ-147`（部分分离）：剩余容器保留原 Clip ID、原公共范围、原名称和未拆元素的顺序；指定元素获得新 Clip 容器与新 Clip ID，元素自身 ID 不变。即使拆出的是 primary，原 Clip ID 仍跟随剩余容器，新的 primary 按 `TE-REQ-141` 选择。
- `TE-REQ-148`（全部分离）：每个元素成为一个单元素 Clip；原 primary 对应的结果继承原 Clip ID，其余结果获得新 Clip ID。每个结果的 primary 是它唯一的元素。结果顺序按原 `elements` 顺序确定，禁止由类型优先级或无序遍历决定。原 Clip ID 优先跟随剩余实体，仅在没有剩余实体时由原 primary 对应结果继承。
- `TE-REQ-149`（彻底独立）：分离结果之间没有持久 group、link、轨道绑定或用于联动的来源反向引用。它们可以引用同一 Asset，但后续选择、移动、Trim、Split、静音或删除某一 Clip 不得因此作用于其它结果。统一 history 中保存可逆 before/after 状态不属于联动关系；Undo/Redo 继续合法。

### 26.5 分离后的新轨放置

- `TE-REQ-150`（首版总是新建）：每个拆出结果进入源 Track 正下方新建的兼容 Track，同一事务内连续插入；多个结果按原元素顺序排列，公共时间保持，仅纵向位置改变。首版不搜索、复用或覆盖已有空轨。Media/Subtitle 允许在此排列中混排，替代旧“视频区/音频区分隔”对该工作流的限制；Subtitle 结果不能被静默送到远处字幕区。
- `TE-REQ-151`（剩余容器类型改变）：如果剩余 Clip（或 Detach All 中继承原 ID 的结果）仍兼容源轨，保留在源轨；不兼容时，为它在源轨正下方先创建兼容 Track 并迁入，然后依次插入其它结果的新轨。例如 Media 轨的 `{Audio + Subtitle}` 拆出 Audio 后，保留原 ID 的 `{Subtitle}` 迁到新 Subtitle 轨，拆出的 `{Audio}` 进入随后新建的 Media 轨。原 Track 的类型、其它 Clip 和主轨身份均不改。
- `TE-REQ-152`（轨道生命周期）：Detach 不触发普通跨轨 Move 的变空源轨清理；源轨即使变空也保留，尤其不能因此删除主轨或提升新主轨。新轨使用 Track Add 的合法默认配置及唯一 identity；为保证分离前后可见/可听等价，需要承接的控制状态由技术契约明确，不得盲用默认值改变效果。一次 Undo 同时恢复原 Clip、元素和轨道集合/顺序；Redo 恢复本次生成的相同 ID。自动复用最近兼容轨是后续放置策略，不持久化策略 enum，不预先公开尚无生产 consumer 的选项。

示例（所有结果保持相同公共时间范围）：

```text
源 Media Track：Clip A { Video(primary), Audio, Subtitle }

部分分离 Video：
源 Media Track：Clip A { Audio(new primary), Subtitle }
新 Media Track：Clip B { Video }

全部分离：
源 Media Track：Clip A { Video }
新 Media Track：Clip B { Audio }
新 Subtitle Track：Clip C { Subtitle }
```

### 26.6 原子性、失败与持久化

- `TE-REQ-153`（一个历史操作）：验证、拆分元素、分配 Clip/Track ID、选定 primary、计算兼容轨和最终放置，在唯一 ProjectSession transaction 中提交，成功只产生一个 history entry、一次 revision 推进和正常 dirty 更新。hover/菜单打开/预览不写工程。Core 拥有合法数据与领域修改，app 解析放置意图，editing 组织原子执行，Qt 只投影并发送 intent；不存在 Qt 自建 Clip 或第二 history。
- `TE-REQ-154`（失败零副作用）：源轨 locked、Clip/Element 不存在、空结果、非法时间或媒体引用、目标不兼容、最终碰撞、过期 revision、取消/切标签均不得发布半拆分状态、孤立 Element 或占位新轨。失败保留 Project、history、dirty、revision、selection 和 playhead；成功结果在视口可见，不无故跳顶或横向回零。菜单打开后元素变化时，不得按旧菜单序号分离另一个元素。
- `TE-REQ-155`（保存与回放）：Save/Reopen 保留 Track/Clip/Element ID、kind、元素顺序、primary、所有精确时间和内容属性；Undo/Redo 精确恢复归属、范围和新轨顺序。分离后保存重开仍完全独立。schema 原子切换遵守 ADR-0006，不引入旧 link/pair 的兼容 owner、双 reader/writer 或猜测恢复。

### 26.7 明确替代范围

本节是目标产品语义，已在 v0.5 原子切换中生效；旧 `AVClipLink`/“两 Clip + link”路线已整体删除。下表保留替代范围以供对照，旧实现测试只证明旧行为，不作为新行为的 oracle。

| 旧条款/路线 | 目标行为 |
| --- | --- |
| §25 `OPEN-086`，`TE-REQ-129`–`138`，`TE-SC-053`–`055` | 整个未实现的 V/A Track 配对方案撤销；无配对菜单、配对字段或配对端点清理豁免 |
| §1、`TE-REQ-026`–`028`、`TE-REQ-049` 中“两 Clip/Track + AVClipLink”单卡解释 | 一条 Track 中一个持久 Clip 拥有多个 Element；保留单卡用户体验，替换底层关系与 selection/命中 oracle |
| `TE-REQ-014`、`016` 及固定 Video/Audio 轨分类/分隔、同类型重排 | 采用 Media/Subtitle 兼容规则；分离插入允许两类轨紧邻混排；普通重排与控制投影在实现契约同步适配 |
| `TE-REQ-056`、`104`、§21.7 与 `TE-SC-039` 的 companion 落轨规则 | 整体移动一个 Clip；无跨轨 companion、配对查询或缺配对拒绝；既有磁性时间规则保留 |
| §22–§24 的 A/V 双轨建轨、§23 的 companion 三层解析 | 同次选定的 A/V 内容装入一个 Clip，落在一条兼容 Track；新建区域只为该 Clip 建一条轨，按现有明确落点和磁性规则放置 |
| 旧 Unlink 只删除 AVClipLink | 按 §26.4–§26.6 分离容器、创建新轨并放置；不保留成员关联 |
| `TE-REQ-017` / `TE-SC-040` 的配对豁免增量 | 撤销豁免；删除最后 Clip 后仍按原要求清除全部空轨及主轨身份 |
| `TE-REQ-124` / `TE-SC-049` 的配对豁免增量 | 撤销豁免；普通 Move 源轨清理继续有效，Detach 按 `TE-REQ-152` 单独处理 |

普通 Move 后源轨被清理时，“回拖”指可拖到仍存在的兼容轨或新建轨区；不承诺恢复已被删除的 Track identity，精确恢复用 Undo。字幕、图片、混音、效果与 Preview/Export 的其它有效要求不被笼统撤销；涉及新模型的 owner 适配须在对应契约原位收口。

### 26.8 实现入口、受影响 owner 与技术收口

各 owner 契约已按本节完成收口并切换到生产模型；本节不再实现 OPEN-086。PRD 中 `elements`、`clip_range`、`primary_element_id` 为语义设计名，不是已公开 Python API 或最终 JSON 编码示例。

| owner / 来源 | 必须明确的内容及真实 consumer |
| --- | --- |
| [Core Model](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Timeline Core](../core/TIMELINE_CORE_V0_2.md) | Track/Clip/Element 类型与引用约束、primary、精确局部/source mapping、Trim/Split/Slip/Slide 对短元素和空结果的规则；Core editor、Compiler、editing、Program 为真实 consumer |
| [Project JSON](../formats/PROJECT_JSON_V0_4.md)、[Simple Plan](../formats/SIMPLE_PLAN_JSON_V0_1.md) | 唯一最终 closed schema、时间编码、主轨字段及 Media 主轨合法性、默认值/错误、reader/writer/semantic snapshot、Compiler 输出；旧 av_clip_links 与候选 av_track_pairs 删除，fixture/vector/example 同批替换 |
| [Unified History](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md) | Detach 单事务、identity、stale/no-op、selection 成功后的结果投影、全部编辑 operation 与回放、源轨保留；不在 Core 内硬编码 UI 新轨搜索策略 |
| [Workspace](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Rendering](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) | 菜单/Router/放置计划、单卡资源/命中、primary 展示、Media/Subtitle 混排；主轨选择与纯音频/图片首放、Source patch/target 的单容器语义；保持既有取消/迟到隔离 |
| [Program](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Sequence Architecture](../architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) | 多视觉元素层序、多 Audio 贡献、字幕有效期；分离跨轨后的层序、Track mute/solo 与 Element 参数如何保持输出等价；preflight、Preview、Export 共用同一解释，不各自拼装 |
| [Filmstrip](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Waveform](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md) | Clip/Element/source sample identity、局部范围、缓存与迟到接受；分离不能把旧结果贴给错误元素 |

上表列出的字段/算法收口已完成，见本节开头列出的各 owner 章节；本 PRD 不重复它们。首版支持矩阵：视频、音频、字幕 Element 已有真实生产 consumer（字幕在第一版只做保存/移动/分离保真，不进入 Program/Preview/Export）；图片 Element 与多视频合成明确延期，重开条件是出现真实导入路径与对应 consumer（`TE-REQ-150` 的混排仍按 Media/Subtitle 两类轨执行）。

### 26.9 可观察验收与交付门

| 场景 | 操作与预期 |
| --- | --- |
| `TE-SC-056` 复合 Clip 整体移动 | 含 Video/Audio/Subtitle 的 Clip 以一张卡显示；主轨→已有副轨→仍存在的主轨，以及拖到新建区；所有元素随公共时间一起移动，源映射不变，无 companion 轨，无关轨时间不漂移；磁性开/关分别覆盖 |
| `TE-SC-057` 分离非 primary | 在源轨同一时间段有其它轨内容的条件下，通过真实右键菜单拆出指定 Audio；原 ID 和其它元素保留，Audio 在正下方新 Media 轨生成新 Clip，原轨其它 Clip 不动；分别移动/删改两结果互不影响 |
| `TE-SC-058` 分离 primary 与全分离 | 部分拆 Video primary，剩余容器保留 ID，剩余首元素成为 primary；另一次 Detach All 时原 primary 继承原 ID，其余逐元素新建兼容轨，稳定顺序且没有元素丢失/重复 |
| `TE-SC-059` 类型改变与混排 | Media 上 `{Audio + Subtitle}` 拆 Audio，剩余原 ID Clip 迁到紧邻新 Subtitle 轨，Audio 到随后新 Media 轨；源轨即使空也保留，主轨身份不自动转移，其它 Clip 与轨道相对顺序保持 |
| `TE-SC-060` 时间与输出等价 | 覆盖 Audio 晚 0.5 秒、短 Audio、字幕短 cue、容器内部 gap；分离前后精确局部/source mapping 逐值相同，节目画面/声音/字幕出现时刻保持；Track mute/solo 和多视觉元素场景按技术契约补齐，Preview 与 Export 一致 |
| `TE-SC-061` 原子拒绝与历史 | 源轨 locked、菜单期间 revision/元素改变、取消、切标签和非法候选均零副作用；成功只有一个 history entry；Undo 撤销全部新轨并还原原 Clip，Redo 恢复 exact ID；Save/Reopen 后各结果独立 |
| `TE-SC-062` 既有工作流回归 | 覆盖导入/Source 放置、普通与磁性 Move/Delete/Trim、Split/Slip/Slide、主轨、空轨清理、filmstrip/waveform、Preview/Export；不得因模型替换丢失已支持能力；单元素 Clip 无分离菜单 |

自动门：Core/JSON round-trip 和非法输入、editing 单事务及时间映射、app 最终计划、现有 Qt 语义 Driver 真菜单/拖拽回归、Program/Preview/Export 等价、公共导入面、旧路线删除扫描及完整 pytest。新增候选公共名仅在实现并导出后进入 API Map。

首版范围边界（`26.1.1`）：等价性用例只在“每 Clip 至多一个视频 Element”的合法输入上验证；多视频输入由 Core/reader 拒绝。多音频 Element 的“多个 Audio 结果”可按元素级等价验证，其创建入口为正式 Source patch AUDIO 有序多选与四类 placement（[Workspace §29.8](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)、[Timeline Requirements §26.1.1](#2611-首版支持范围决定2026-09-19用户确认)），已接线；不得用手写 fixture 冒充用户路径并宣称产品完成。

人工门当前为 **DEFERRED（已实现，待正式 Windows GUI 验收）**。需在本地 Windows 正式入口 `movix PATH_TO_PROJECT` 打开按最终 schema 位于 `tests/` 的验收 fixture，逐项执行 `TE-SC-056`–`062`：检查单卡、右键菜单、紧邻新轨、纯垂直分离、真实拖动、波形/影片带、Undo/Redo/Save-Reopen，并实际听看 `TE-SC-060` 的输出、核对 Export 和控制台无 traceback。fixture 精确路径及执行结果由实现交付登记；offscreen 仅为自动回归证据，不代替这些人工结果。多批次硬切换按根规则使用 integration 分支或独立 worktree，最终 consumer/schema 原子接线并删除旧路线后才可关闭功能门。

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### TE-UC-001 恒定正向变速

细化 OPEN-045 的恒定慢/快子范围，不撤销原长期 reverse 目标；本增量不含 reverse、曲线变速或自动换轨。
- 输入正向恒定速度后，提交前能理解新节目时长与源范围；速度范围、精确舍入、尾部余量及碰撞政策在实施契约中闭合，非法值不得静默钳制。
- Clip、关联音频、filmstrip、waveform、Preview 与 Export 消费一致时间映射；遵守 AUD-REQ-113 默认保调，无可用处理能力时明确失败。
- 只改 timeline duration 不构成交付；成功一次事务，锁轨、碰撞、stale 或源范围不足整组拒绝；不暗移到其他轨。
- 验收：1/2×、2×、恢复 1×，音视频同步与音高证据，split/trim/slip 后映射、Undo/Redo、Save/Reopen 和真实导出。

### TE-UC-002 定格帧

细化 OPEN-045 freeze 子范围；可从当前有效视频画面创建用户指定时长的定格结果，且保留可解释的来源时刻。
- 实施前确定唯一正式 freeze 时间映射或受管理图片资源路线，并明确插入/替换对节目时长与原 Clip 的影响；不得用临时截图路径或 UI-only 帧缓存冒充持久结果。
- 遵守 AUD-REQ-113：定格区间关联声音明确静音，不能循环冻结前声音。精确源帧身份、颜色、显示方向与 Preview/Export 一致。
- 验收：有效帧、gap/EOS/离线拒绝，插入边界、锁轨/碰撞、一次 Undo/Redo、保存重开及导出；若生成资源，取消/失败、Undo 引用及清理生命周期必须可验证。
