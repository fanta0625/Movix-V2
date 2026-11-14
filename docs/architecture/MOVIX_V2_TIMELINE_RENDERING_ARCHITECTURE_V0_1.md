# Movix v2 Timeline Rendering Architecture v0.1

## 1. 文档状态与范围

- `008F = VERIFIED`、`008FR1 = VERIFIED`、`008FR2 = VERIFIED`、`008G = VERIFIED`，且`008G3 = VERIFIED`（2026-08-27）：008F整屏复审、累计自动门及当时正式Windows累计GUI清单均已通过。用户确认发布清单全部通过；未登记截图、重复次数、实际DPI或逐尺寸日志。该记录形成时真实filmstrip/waveform、无障碍、完整Timeline Product及Qt Quick正式cutover仍为`DEFERRED`；该记录已纳入本次累计集成收口，当前 C4状态见§8.2。

- 状态：**Accepted（设计收口）；`IMPL-QTQUICK-TIMELINE-SINGLE-RENDERER-C4 = VERIFIED`（006D当前实现与证据收口）**。这不代表完整 Timeline Product、完整 Diagnostics、真实 media performance 或发布完成。
- 决策门：`INTEGRATE-TIMELINE-QTQUICK-GOAL-001 / QTQUICK_DECISION`。
- 日期：2026-08-21；embedding 与 consumer-ready 设计门于 2026-08-28 接受。
- 本文是 Desktop UI Foundation 的受限 Timeline 渲染叶子补充；[ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md) 记录长期选择、候选与替换条件。
- 当前正式 Product、Timeline editing、Audio/Preview/Export、Commands/Accessibility 与 Performance Contract 仍是行为真相。它们不因本文选择 Qt Quick 而改变技术中立性。
- `REVIEW-DESIGN-QTQUICK-TIMELINE-CUTOVER-READINESS-009B = Accepted`（2026-08-28）：正式接受唯一 embedding 目标、consumer-ready contract、当前用户结果保留矩阵、cutover 后延期范围及 QGraphics/API/test/composition 原子删除 manifest。本接受只授权后续 consumer-ready 任务规划；在009B形成时没有 Qt Quick production consumer，尚未 consumer-ready、未 cutover，也未证明 Qt Quick 与当时正式 QGraphics Timeline 的产品结果等价。本门不发布实现任务，不修改 Product、公开 API、代码、测试或 artifact。
- `REVIEW-DESIGN-TIMELINE-RESOURCE-STATE-005B = Accepted`：**正式设计接受**。本接受仍只收口 Timeline-specific media observation consumer 的唯一 owner、scope、隐私和状态矩阵；当前 `005C` 私有 consumer 实现已按本文 §5.3 原子接线并通过自动验证，本次正式`movix`累计人工矩阵也已由用户确认通过，但这不构成新的 Accepted 决定或完整 Timeline Product 完成。真实filmstrip/waveform、无障碍和其他完整Timeline Product能力继续为 **DEFERRED**。
- `REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`：正式将本文与006L中的keyboard-only、keyboard focus/trim、accessible action/text/adapter、非颜色合规、High Contrast、无障碍DPI/字体及NVDA/Narrator实现和验收标记为`DEFERRED`。普通pointer、hit、visual projection、现有命令/快捷键、文本/IME、当前标签隔离和已有Qt属性不变。
- `REVIEW-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-REOPEN-006S = Accepted`（2026-08-25）：复验006R并正式接受linked A/V单lane、单card projection；旧双member可见、分轨hit、跨轨frame、direct Video/Audio primary及non-adjacent替代cue不再是当前renderer Contract。
- `REPAIR-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-006S1 = Accepted`（2026-08-25）：显式重开并修复`TE-REQ-026`–`028`的selection语义与006S的binding门；完整结构link与共同range决定单卡成立，media binding只分别投影为per-Clip `V`/`A` resource visual。
- `REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`（2026-08-26；状态返修`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-STATUS-008A1 = VERIFIED`）：008A视觉决定保持不变；008A1状态返修已验证。显式`REOPEN REVIEW-DESIGN-TIMELINE-LINKED-AV-HANDLES-WAVEFORM-006L`，并将当前linked A/V视觉authority收口到第5.4a节的14 logical-px全卡高edge hit lane、居中4 x 30 logical-px grip和normal/card hover/edge hover/pressed/selected/active-trim矩阵；真实filmstrip/waveform、decoder/cache仍由未来`movix.media` owner负责。
- `IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B = VERIFIED`：当前源码与已登记测试已证明008A的单卡、14 logical-px全卡高edge hit lane、居中4 x 30 logical-px grip、状态矩阵与诚实placeholder视觉已接入；`008H = VERIFIED`已修复相邻Clip接缝命中并完成人工复验；当前正式`movix` GUI范围已由`008G3 = VERIFIED`覆盖。真实filmstrip/waveform、decoder/cache继续`DEFERRED`，不新增pair resource state、第二resource feed、公共API、Project/schema或媒体owner。
- `DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C = Accepted`、`REVIEW-DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C1 = Accepted`与`REPAIR-DESIGN-DESKTOP-WORKSPACE-VISUAL-FREEDOM-008C2 = Accepted`：本架构承接Timeline presentation边界。008C2不恢复QMenuBar/Main global toolbar、不物化Media/Source/AI workflow或第二Theme owner，但允许唯一Theme owner演进private semantic tokens，并允许Timeline private painting/style参与整屏收敛。008B继续为`VERIFIED`且用户结果不变；008D、008E、008E1与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`保持`VERIFIED`局部检查点，不写成`Accepted`或完整Desktop UI/Product完成。当前固定Dark正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。008E2收口Export标题的icon-only返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，返回Program Settings不取消active Export；Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。`008F`、`008FR1`、`008FR2`、`008G`与`008G3`均为`VERIFIED`，整屏复审、累计自动门及当前`007E`、`008B`、`008D–008F`累计正式Windows GUI门已完成；当前没有新的Desktop UI实现门。无障碍及真实filmstrip/waveform/decoder/cache继续`DEFERRED`；`008F`已完成的整屏调整不得改变008B用户结果。
- `CLOSEOUT-DESKTOP-WORKSPACE-CHROME-VISUALS-008D2 = VERIFIED`：008D只完成共享 Chrome、Project tabs 与 StatusBar 的既有视觉投影；四文件实现闭集、自动证据及正式`movix` Windows当前固定Dark runtime人工证据由 Desktop UI Foundation 第20.12.3节拥有。本登记不关闭正式 Timeline GUI矩阵或完整Product边界。
- `FOUNDATION-TIMELINE-DRAG-OVERLAY-004A` 的正式 `movix` 人工验收已由用户确认通过（**VERIFIED**）；该证据已纳入本次累计集成收口，不改变跨轨、lock、真实媒体与完整Product的延期边界。

本文的 005B 登记只关闭渲染路线与 owner 边界；005B形成时的 005C 实现是私有 QGraphics Timeline consumer，不修改 Project/schema/history/public API、selection/command owner 或正式 `movix` composition，不建立双 renderer，也不把当时实现写成 Product 完成。当前 C4 路线见 §8.2。

## 2. Product 锚点与非目标

Product 当前只提供可观察结果：Timeline visual projection、linked/unlink语义、zoom/scroll、pointer interaction、Preview/Export的一致Program结果和性能证据。`006N`已`SUPERSEDE`keyboard-only、DPI/字体无障碍投影、辅助技术和无障碍验收的当前效力为`DEFERRED`，仅在用户明确重开后才回到本架构的consumer范围。相关入口包括：

- Timeline：`TE-REQ-021A`、`TE-REQ-025`–`TE-REQ-030`、`TE-REQ-041`–`TE-REQ-045`、`TE-REQ-049`–`TE-REQ-051`、`TE-REQ-056`–`TE-REQ-065`、`TE-REQ-076`–`TE-REQ-086`、`TE-REQ-049A`、`TE-SC-003`、`TE-SC-007`–`TE-SC-011`、`TE-SC-014`–`TE-SC-015`、`TE-SC-019`–`TE-SC-024`；
- Performance：`PPC-REQ-039`–`PPC-REQ-043`、`PPC-REQ-050`–`PPC-REQ-053`、`PPC-SC-010`；
- Commands/Accessibility：相关`CKA-REQ`与`CKA-SC`当前为`DEFERRED`无障碍范围，不构成 renderer 或 adapter 实施门；
- Audio/Preview/Export：`AUD-REQ-025`、`AUD-REQ-046`、`AUD-REQ-095`、`PM-REQ-059`、`PM-REQ-062`、`EDL-REQ-019`、`EDL-REQ-133`、`EDL-REQ-135`。

这些锚点不指定 Qt Widgets、QGraphics、QML、QSG、RHI 或 GPU API。以下内容是满足它们时的工程边界，不是新的 Product 要求。

非目标：

- 009B设计形成阶段不实现 Timeline renderer、filmstrip、waveform、decoder、cache、media I/O 或正式入口接线；private spike 的彩色块和采样线只是固定纯投影，不是媒体性能证据。当前 C4实现不改变后续媒体能力的延期边界。
- 不把 Core/Program/Project/history/selection/viewport/command 的任何对象、状态或 owner 复制到 QML/QSG。
- 不承诺固定 OpenGL、移动平台、LoongArch 或国产 OS；Windows 是当前 Desktop 真实验证主门，其他平台由未来平台门决定。

## 3. 决策与候选

### 3.1 固定路线

用户已选择：**Qt Widgets 壳 + Qt Quick Timeline 叶子 renderer**。壳仍是当前 `movix.ui.qt` composition；Qt Quick 只能作为单一 Timeline 专用绘制叶子。该选择在形成时尚未接入正式 Timeline，也不产生第二生产渲染路线；006D已登记其当前唯一 production route。

Qt Quick 使用 Qt 的 RHI/scenegraph 抽象。实际 backend 必须从真实 Windows 运行时记录；设计不绑定 OpenGL，也不把某个 backend、GPU 或驱动写成公共承诺。

### 3.2 候选比较

| 候选 | 选择理由 | 主要风险 | 本门结论 |
| --- | --- | --- | --- |
| 现有 Qt `QGraphicsView` Timeline | 009B形成时的正式产品事实，owner 边界成熟 | 不能回答 Qt Quick 叶子在真实窗口、DPI、RHI 和冻结时间上的路线问题 | 作为历史事实保留；本 Goal 不新增 fallback，也不与 Qt Quick 双跑 |
| `QQuickWidget` | 直接嵌入 Widgets，壳的布局与生命周期接线较直观 | scenegraph 与 QWidget 渲染/resize/focus 交互、资源释放和冻结行为需实测 | 已完成 comparator；拒绝作为 production embedding、fallback、feature flag 或第二路径 |
| `QQuickView` + `QWidget.createWindowContainer()` | 原生 `QQuickWindow` 边界清晰，可观察真实 window/RHI 行为；历史同终点 spike 的 p50、p95 与 longest freeze 更低 | native child window、focus、DPI、resize、teardown 和容器布局更复杂；历史 D3D11 黑屏与较高 resize 样本仍是实施验证风险 | `009B = Accepted` 的唯一正式 embedding 设计目标；006D当前已完成单 renderer 原子切换并收口为`VERIFIED` |
| Qt Quick 全壳/QML application | 可统一 QML 页面 | 违反 Widgets 壳、composition 与 owner 约束，扩大 QML 真相面 | 拒绝 |

Spike形成时同时测量两个 Qt Quick embedding 候选，但这不是产品双 renderer。`009B` 基于两个候选共享相同 scenegraph synchronization/frame completion 终点、截图与 release 均通过的既有 artifact，选择 `QQuickView + QWidget.createWindowContainer()` 为唯一 Accepted embedding 设计目标。该选择同时服从更清晰的 native `QQuickWindow` 生命周期边界；它不把历史 D3D11 黑屏或 native container 的 focus/DPI/resize/teardown 风险改写为已解决，也不把 spike 写成真实 Timeline 产品证据。`QQuickWidget` 到此只保留 comparator 历史，不得成为 fallback、feature flag 或第二生产路径。009B形成时正式产品仍须在单一原子 cutover 中删除旧 QGraphics 路线；当前 C4已完成该删除，Widgets 壳保持不变。

## 4. Owner 与依赖边界

| 领域 | 唯一 owner | Qt Quick 允许看到的内容 |
| --- | --- | --- |
| Core 时间、FrameRate、Project/Timeline/Track/Clip 语义 | `movix.core` | 不可见；adapter 只读取已批准的纯投影 |
| Program、audio contributions、preflight、Preview/Export 结果 | `movix.program` 及各自 consumer | 不可见；renderer 不解释节目语义、不创建 I/O |
| Project JSON、editing history、dirty、revision、save/reopen | Core/editing/app 既有 owner | 不可见；视觉变化不构成 mutation |
| selection、command、Router、drag/trim/move proposal | 既有 app/editing/intent owner | QML/QSG 不拥有；adapter 只将当前 pointer proposal 交给既有 owner；keyboard/a11y 为`DEFERRED` |
| per-tab viewport/View State 与纯 Timeline ViewModel | `movix.ui` / `movix.ui.viewmodel` | 只通过不可变 projection 输入几何、缩放、滚动和可见状态 |
| Widgets 壳、Workspace composition、Qt 生命周期 | `movix.ui.qt` | 管理 embedding、focus、DPI、resize、resource 和 teardown |
| Timeline Qt Quick 叶子 | 私有 Qt adapter + QML/QSG scenegraph | 只绘制 projection；不返回业务 truth |
| RHI/backend/platform | Qt、OS 和运行时 capability probe | 记录真实 API/backend；不进入 Core、Project 或 Product API |

依赖方向保持：Core/Program/editing 不依赖 Qt；`movix.ui` 保持纯 Python；只有 `movix.ui.qt` 及私有 spike 接触 PySide6/Qt Quick。QML 文件是 renderer 资源，不是 Project 或公共 API。

## 5. Projection 与输入合同

### 5.1 纯 projection

adapter 在 Qt/QML 边界外完成 domain 到视觉的投影，输入为既有 ViewModel 的纯值，输出为固定字段的 immutable render snapshot。snapshot 可包含投影后的像素几何、颜色 token、短显示 label、semantic visual state、viewport scale/offset 和 adapter-minted visual key；不得包含 Core 对象、Project ID 的业务语义副本、媒体 bytes/path、exception chain、history command 或可回写 callback。

QML/QSG 只消费 snapshot 并执行绘制。它不读取 Project、调用 Program、查询 selection、修改 viewport 真相或决定 clip/track 的可见性规则。时间计算仍使用 `Time`、`FrameRate`、`TimeRange` 在纯 Python owner 中完成；不得在 QML 用 float 充当工程时间。

### 5.2 输入与交互

pointer、hover、hit test、zoom、scroll、resize 和 drag proposal 的事件接收与坐标映射属于 Qt adapter/纯 ViewModel 边界。adapter 先在 projection 上做 hit test 并生成 proposal，再调用既有 app/editing intent owner；keyboard focus 与 accessibility adapter 不在当前范围。QML/QSG 不发 command、不保存 selection、不提交 history。

取消或 stale 时，adapter 撤销 callback acceptance 并丢弃 proposal；renderer 销毁不影响 Project、history、dirty、revision 或活动 Preview/Export。

当前`006M`工作树中的keyboard focus/trim、accessible description/action及相应测试尚未接受，不能证明本架构的
无障碍范围完成；`006N`不删除或修改这些代码。006MR/006MR1/006P1R随后只接受pointer生命周期、原子编辑与
hard-stop证据；006S又替代其双member可见surface，历史006T随后完成单卡projection原子替换并登记为`VERIFIED`。
无障碍仍为`DEFERRED`。

### 5.3 Timeline-specific media observation consumer registration（`REVIEW-DESIGN-TIMELINE-RESOURCE-STATE-005B`，Accepted）

本登记把 `005C` 的 Timeline resource-state consumer 收口为一个每标签、私有、只读的 consumer。当前实现已经消费该边界；它不新增公开 API、DTO、Project/schema/history 字段、物理 I/O owner、Preview/Export policy、QML 路线或第二 feed，也不把自动验证解释为完整 Product 完成。

#### 5.3.1 观察集合与唯一物理 owner

- Workspace 只创建并拥有一个 `MediaObservationOwner`；它是唯一的物理 I/O 与 physical work owner，继续负责有界 work、owner-issued evidence/set/revision、typed delivery、取消、终止和 late-result discard。Qt、Timeline consumer、Preview、Export 均不得直接 probe、decode 或另建 work owner。
- 每个标签的 Timeline consumer 从该标签当前 Project 的当前 Sequence 收集**全部 `MediaClip` 引用的 Asset**，按 Asset identity 去重，再把同一 Asset 的观察结果展开到引用它的每个 Clip。该集合不是 Preview/Export 的 Program dependency 集合复用，也不是 viewport 可见范围、filmstrip 或 waveform 请求。
- Workspace owner 可以按 exact physical work key 在多个 subscription 间去重物理观察；这只是 owner 内部 work 复用。Timeline 不借用 Preview/Export 的 batch、delivery、set/revision 或 correlation，也不把多个其他 consumer 的 delivery 手工拼成自己的 feed。

#### 5.3.2 模块职责与接受门

| 边界 | 005B 固定职责 | 明确不拥有 |
| --- | --- | --- |
| Workspace `MediaObservationOwner` | 唯一物理 I/O/work、owner delivery、work/batch provenance、取消、终止与 late discard | Timeline resource truth、Project、history、Router |
| 每标签 Timeline consumer | 在 private Python envelope/acceptance gate 中持有 exact subscription 与 correlation，执行 revoke/stale gate，并只接受匹配的 owner envelope | 媒体真相、Project、history、dirty/revision、Router、物理 work |
| `movix.app` | 纯 planning/classification：计算当前 Sequence 的 Asset 集合、Clip-to-Asset 关联和 leaf 分类；零媒体 I/O、零 Project mutation | Qt/PyAV、物理观察、Project commit、history |
| `movix.ui.viewmodel` | 只把私有 Clip identity 映射为 opaque visual key | Media truth、Asset observation、分类、Project/Router、Qt/PySide6 |
| `movix.ui.qt` | 管理每标签 consumer 生命周期、订阅/撤销、exact correlation 校验和 accepted envelope publication | probe/decode、媒体真相、Project/history、第二 Router/feed |
| Timeline render leaf | 只接收 `opaque visual key`、闭集 leaf token、placeholder style 与短状态文本，再绘制 resource visual 与既有几何/组合视觉 | subscription、correlation、observation、Clip/Asset identity truth、command/history |

接受门至少逐值绑定 tab、session、runtime、runtime generation、Project/Sequence identity 与 revision、Clip-to-Asset scope、consumer generation，以及该 Timeline subscription 的 owner set/evidence identity 与 revision。上述 correlation 仅存在于 private Python envelope/acceptance gate，不进入 public DTO、QML 或 render leaf payload。任一项变化、标签切换/关闭、Sequence/Clip mutation、Replace/Relink/Stream 重选或 owner revoke 后，旧 subscription 只能进入 stale/drop 路径；`stale` 不是可发布的 leaf 状态，迟到 envelope 不得写入新 Clip、split side、错误标签或 renderer。

accepted envelope 是 private Python 中不可变的 runtime/view projection，不推进 Project revision，不写 history/dirty，不改变 Router/selection truth，也不携带媒体 bytes、path、Core object、Project object、exception chain 或可回写 callback。render leaf 只能从它取得 opaque visual key、闭集 leaf token、placeholder style 与短状态文本；不得取得 correlation 或其他 owner/context 字段。

#### 5.3.3 Leaf 状态词

以下是 Timeline resource visual 的固定 leaf vocabulary。它是 consumer projection 词汇，不扩张 Expected Media §18 的五态 final media DTO，也不为 Preview/Export 增加 policy：

| leaf 词 | 005B 语义 |
| --- | --- |
| `pending` | 当前 subscription 尚未形成可接受的最终观察 envelope；结构和 Clip identity 仍可见。 |
| `match` | accepted observation 与持久 expected baseline 匹配。 |
| `unverified` | accepted fresh observation 存在，但没有持久 baseline；它不是独立阻塞条件。 |
| `changed` | accepted observation 与持久 expected baseline 不匹配；不得用新字节静默替换旧节目语义。 |
| `missing` | Asset/target 没有可用的当前位置或目标。 |
| `offline` | 已知目标在当前主机/位置不可访问；与 `missing` 保持可区分的 leaf 反馈，但仍只映射既有 typed availability reason。 |
| `unsupported` | 仅当现有 `AssetUnresolvedMedia` 或 typed source-observation failure 明确给出 unsupported reason 时投影；不从不存在的 Timeline capability source 推断。 |
| `observation_failed` | owner observation/delivery 以 typed failure 结束，未形成可消费的媒体结果；不得改标为成功或伪造解码结果。 |

`unbound` 与 `binding_mismatch` 只是附加 binding 词：前者表示 Clip 没有可接受的 Asset/Stream 绑定，后者表示 Clip binding 与 accepted observation 不一致；二者不能被压成 `match` 或 `unverified`。`stale` 是丢弃门；`degraded` 是 renderer capability/state 的唯一降级词，不把 renderer 能力投影为 resource `unsupported`；`decode_failed` 延后给真实 decoder owner，005C 不创建或冒充该状态。TE-REQ-082 要求的区别仍由最终 decoder/filmstrip owner补齐。

| consumer outcome | 固定行为 |
| --- | --- |
| 正常 | 接受 exact owner envelope，为每个 `MediaClip` 发布唯一 resource visual；不改变 Project、history、dirty、revision、Router 或 selection。 |
| 观察失败 | 默认只在 consumer projection 中显示 `observation_failed`；只有 closed `AssetUnresolvedMedia` 或 typed source-observation failure 明确为 unsupported 时才显示 `unsupported`；不把失败变成成功证据，不启动 decoder/filmstrip/Preview/Export I/O。 |
| 取消、关闭或 stale | 先 revoke acceptance，再取消或放弃 subscription；不发布 `stale`，迟到结果直接丢弃，不能复活标签或新 Clip。 |
| renderer degraded | `degraded` 只由 renderer capability/state 表达；保持资源 leaf 语义，不用 fallback、双跑或第二 feed 伪造“绿色”。 |
| 隐私 | private Python envelope/acceptance gate 仅含必要 typed leaf 值、opaque visual key 和 correlation；render leaf 仅接收 opaque key、闭集 token、placeholder style 与短状态文本；不携带媒体 bytes/path、raw exception、Project JSON 或可上传数据。 |

#### 5.3.4 005C 原子删除与唯一 resource visual

`005C`已按本节原子条件完成：resource visual为**每个`MediaClip`一个且仅一个**，每个Clip的opaque visual key
是唯一资源关联入口；linked projection不拥有resource status或媒体feed。旧pair resource状态字段及其测试断言在
当前`src/tests`扫描中为零命中；现有`placeholder_style`是per-Clip leaf visual样式，不是旧pair resource state。

`006S`不重开上述owner或leaf闭集，只重开可见composition。历史`006S`工作树曾保留`_TimelineRenderPair`、
两member几何、两张可见Clip item和分轨hit surface；历史006T已将其原子替换为单卡，继续让Audio Clip的resource
visual存在于private snapshot并在单卡内部的`A`视觉区消费；不得因Audio Clip不再单独绘制而删除、复制或提升为
pair-level状态。

该切换的既有不变量保持不变：不得保留兼容字段、Preview/Export 借用、静态 placeholder 与 resource visual 双路线、异常 fallback、双跑或第二 observation feed。当前实现已通过旧路线扫描；resource/selection/drag/trim/cancel/Undo等当前实现子集已由正式`movix`人工矩阵确认，真实媒体artifact、filmstrip/waveform、无障碍及完整Timeline Product仍为 **DEFERRED**。

#### 5.3.5 未来真实 waveform owner 与接线门（`REVIEW-DESIGN-TIMELINE-LINKED-AV-HANDLES-WAVEFORM-006L`，由008A重开）

`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`（状态返修
`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-STATUS-008A1 = VERIFIED`）显式
`REOPEN REVIEW-DESIGN-TIMELINE-LINKED-AV-HANDLES-WAVEFORM-006L`，但只重开其linked A/V handle视觉条款。
006L的未来真实媒体owner、诚实placeholder、logical-px稳定性和无障碍`DEFERRED`边界保持有效；其旧
`10 logical-px full-card-height handle lane / 2px rail / 4px short cap`视觉规格已被008A正式`SUPERSEDE`，
当前几何与交互状态只见第5.4a节，不在本节形成并列规则。

本节不实现filmstrip或waveform，也不把它们并入当前 `MediaObservationOwner` 或 resource leaf vocabulary。
未来filmstrip/waveform decode、真实artifact、freshness和cache artifact的唯一领域owner是`movix.media`：它可以
在既有可选PyAV / 媒体I/O边界内工作，且不依赖app、ui或Qt。`MediaObservationOwner`继续只拥有观察；`match`或
fresh `unverified`最多许可请求未来媒体owner work，绝不表示filmstrip/waveform ready。

未来 `movix.ui.qt` 只拥有每标签 lifecycle、revoke/stale acceptance gate 和向现有单一 Timeline render envelope 的
publication。render leaf/Scene只取得opaque Clip visual key与已投影的filmstrip/waveform结果或诚实placeholder，
不取得path、PCM、decoder、cache、callback、correlation、Core/Project object或raw exception。该接线不创建pair
waveform/resource state、第二renderer、平行Timeline resource feed，也不得借用Preview decoder；Video/Audio Clip
继续各自拥有与source mapping对齐的artifact或诚实placeholder，但只在同一composite card内部的`V`/`A`视觉区消费，
不重复绘制linked Audio card。

接线前，每个请求必须能精确证明 Asset、Audio Stream、binding、media revision、source presentation mapping、Clip、
tab/runtime 和 request generation。trim、split、Replace、Relink、Stream 重选、revision 或 tab/runtime 变化后先 revoke
并丢弃迟到 projection；普通 move 或 unlink 在 source mapping 不变时才可复用 fresh artifact。队列必须有界，并服从
当前 Timeline 优先、Export 期间可降频及普通 cache 总预算；预算不足、清理、缺失或暂停不得阻止结构编辑。

| waveform outcome | Project / history | render-envelope 结果 |
| --- | --- | --- |
| ready | 不变 | 只绘制与该 member source mapping 对齐的真实 waveform。 |
| not present / pending | 不变 | 诚实 placeholder；可在预算允许时请求未来 owner work。 |
| stale / cancelled | 不变 | 先 revoke；迟到 artifact 直接丢弃。 |
| decode / cache failed | 不变 | future owner 的 typed failure placeholder 与恢复动作；不得冒充现有 `observation_failed`。 |
| resource / renderer degraded | 不变 | 保留底层Clip、单卡几何、唯一hit surface与既有per-Clip V/A resource state。 |
| privacy | 不变 | 本地处理；render leaf 无 path、PCM、exception chain 或上传数据。 |

真实 waveform 的 typed outcome、artifact codec、分辨率、DPR、容量/性能保证与缓存位置继续 **DEFERRED**，直到有真实
production consumer、明确 Product 保证或独立 Architecture / Contract 接线门；在此之前不得创建 test-only DTO、公共 API、
decoder/cache implementation 或静态装饰波形。

**Timeline filmstrip 当前状态（`TE-REQ-120`–`TE-REQ-123`）**：上述预测的 filmstrip 侧接线已完成。唯一领域 owner
是 `movix.media.timeline_filmstrip`（共享 `movix.media._frame_sampling` 解码与 `sample_state` 词汇），
Clip→source presentation time 由 Core `resolve_clip_video_sample` 提供；每标签 Qt consumer 仍在同一
`_WorkspaceTimelineResourceRuntime` 内（依赖同一 `MediaObservationOwner` 证据，不建立第二 observation feed），
通过既有 `_TimelineRenderProjectionOwner` 的 private acceptance gate 发布 leaf-safe
`filmstrip_visuals`（opaque token + `pending|ready|failed` + card-local 几何）。完整取样规格、缓存预算、调度/取消/迟到
规则、失效矩阵与延期项见 [Timeline Filmstrip Sampling](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)。

**Timeline waveform 当前状态（`TE-REQ-026B`、`TE-REQ-078`、`TE-REQ-085`–`TE-REQ-086`）**：上述预测的 waveform 侧接线也已完成。
唯一领域 owner 是 `movix.media.timeline_waveform`（共享 `movix.media._frame_sampling` 的 revision/stream-fact 校验、
`playback_audio.select_bound_pyav_stream` 的严格流选择与 `sample_state` 词汇）；每标签 Qt consumer 仍在同一
`_WorkspaceTimelineResourceRuntime` 内（依赖同一 `MediaObservationOwner` 证据，不建立第二 observation feed），
通过既有 `_TimelineRenderProjectionOwner` 的 private acceptance gate 发布 leaf-safe `waveform_visuals`
（`pending|ready|failed` + card-local 几何 + 真实归一化 `min`/`max`）。linked composite card 用同一份峰值数据画单边下缘约40%可用高度包络（标准64px轨高下波峰不低于20px，更矮卡片安全夹取），
独立 Audio Clip 画双边中线包络；Unlink/Undo 只改变绘制规则，不重新解码。完整取样网格、逐声道/固定振幅政策、
缓存预算、调度/取消/迟到规则、失效矩阵与延期项见 [Timeline Waveform Sampling](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)。
磁盘缓存、AI 上下文、变速与正式性能阈值仍 **DEFERRED**。

### 5.4 linked A/V single-card projection（006S与006S1，Accepted）

> **已被 §12 复合 Clip 单卡投影取代（composite cutover）**：本节记录的 private projection 曾从两个底层 Clip、两个 Track 与 `AVClipLink` 建立 pair，并发行 `primary`/`companion`/`member` 投影与 `linked` 卡面标记。复合单模型落地后，`AVClipLink`、双模型、pair 投影与 companion/linked 卡面路径已从生产代码整体删除；timeline render projection 的当前权威为本文件第 12 节。本节其余文字为形成时历史。

本登记复验006R，并显式`REOPEN TE-REQ-026A`、`REOPEN TE-REQ-026B`、`REOPEN TE-SC-003`、
`REOPEN TE-SC-007`、`REOPEN TE-SC-008`、`REOPEN TE-SC-009`、`REOPEN TE-SC-010`。它
`SUPERSEDE two visible members / two hit regions / cross-track shared frame / direct Video-or-Audio primary /
non-adjacent alternate cue WITH one visible composite card / one card hit surface`。

`REPAIR-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-006S1 = Accepted`进一步显式`REOPEN TE-REQ-026`、
`REOPEN TE-REQ-027`、`REOPEN TE-REQ-028`，并`SUPERSEDE direct member primary / modifier member toggle /
partial pair selection / exact media binding snapshot rejection WITH whole composite-card selection / fixed Video
Clip pointer primary / link-derived Audio companion / structural-link projection independent of media binding`。

private projection owner仍从底层两个Clip、两个Track、经Core验证的完整`AVClipLink`及共同Timeline/Asset
presentation range建立一个不可变pair projection，
但只发行一份可见card geometry，锚定Video Clip所在的可见Video lane。Audio Clip继续保留opaque visual key、
resource visual、source mapping及编辑identity，却不发行第二可见Clip item。pair不因Track相邻性切换形状或cue；
只有无法证明完整结构link或共同range时才拒绝该结构snapshot并走既有typed renderer failure/degraded边界，不猜测、
不自动unlink，也不回退到旧双绘制路线。media binding不参与单卡成立：双`unbound`、单侧bound的mixed binding、
`binding_mismatch`或两成员不同的resource outcome都继续发行同一张card，并按两个opaque Clip key分别显示真实的
`V`/`A` resource visual；不得因资源状态拆卡、拒绝结构snapshot或聚合为pair resource state。

可见Track集合也是private projection：只含linked companion的Audio Track被省略并从可见y布局中压缩；只要该Track
存在一个独立或已unlink Audio Clip，就发行真实Audio Track，但过滤同Track上的linked companion visual。该规则不
改变Core Track顺序、lock/mute/solo、collision、Project/history/dirty/revision或Program audio contribution。保存重开
从同一Project真相重建相同投影；unlink后Audio Clip变为独立并立即使其Track/card可见，Undo后再次组合。已经实现的
Audio Track非默认控制状态必须由既有Track owner投影到单lane轨头或现有等价表面；render leaf不得复制状态或把省略
Audio lane解释为省略Track语义。

单卡只有一个body与start/end两个handle lane。普通点击、修饰键点击、Shift范围选择与框选都把整张card作为
一个可见selection target；body和handles只映射到Video Clip visual key，Video Clip固定为pointer primary，Audio Clip
仅由当前link解析为companion。linked状态不得发行用户可见的Audio member selection、member toggle或partial pair
selection；卡内`V`/`A` resource视觉是非交互leaf，不能改变primary。unlink后两个Clip恢复独立selection target，
Undo恢复link后再次收敛为整卡选择；全过程不新增pair identity或pair selection truth。
当前private `_TimelineSelectionVisualPair`、`pair_highlight`及Audio member selection token属于旧双member视觉projection，
历史006T已将其原子删除；单卡selection visual只从Video Clip selection identity与当前link派生，不保存第二份
pair/member状态。
move/trim/split/delete proposal继续携带既有Clip identity并由app/editing owner原子扩展到pair；renderer不拥有lock、
source、collision、stale、history或hard-stop真相。trim只消费既有private bounds，使单卡geometry与底层两Clip proposal
共同停在最近合法边界。若Audio companion触发lock、collision、source或stale拒绝，adapter只消费既有owner的typed
结果，在同一张card上显示整个操作被拒绝及恢复反馈；不得把原因藏在未绘制的Audio member、发布半pair或复制校验。

| outcome | projection结果 | Project/history |
| --- | --- | --- |
| normal | 一张card、一个body、两个edge lanes及整卡selection；卡内分别消费V/A per-Clip leaf；Audio companion不重复绘制。 | 不变；成功编辑仍由既有owner一次提交。 |
| unbound / binding mismatch / mixed binding | 保留同一张card与整卡selection；分别显示两个Clip的真实V/A leaf，不拒绝结构snapshot。 | 不变；binding不进入link或history snapshot。 |
| invalid / locked / collision / source / stale | 不发布半pair或第二路线；在单卡显示整个操作被拒绝及既有typed原因/恢复反馈。 | 不变；无半selection、mutation/history/revision。 |
| cancel/close | revoke card/gesture acceptance并丢弃late projection，释放pointer capture。 | 不变。 |
| resource/renderer degraded | 保留稳定卡几何、linked标记、唯一hit surface及诚实V/A placeholder。 | 不变；不fallback、不伪造媒体。 |
| privacy | render leaf无path、bytes、PCM、raw exception、callback或correlation；HTML只作视觉参考。 | 无新增持久化、日志或上传。 |

本决定不新增公共API/DTO、Project schema、pair state、renderer/feed、QML路线或ADR。历史实现门
历史`VERIFIED`实现门`IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T`（按006S1重新发布）已在当前private projection与
`TimelineScene`内原子替换旧双可见路线，并只在既有private `workspace_timeline_drag` result与Qt composition中保留、
转发最终owner的typed rejection code到单卡瞬态反馈，当前状态为`VERIFIED`。当前StatusBar message可以继续作为
等价辅助反馈，但不得替代卡面反馈，也不得解析message反推原因；无需改变Core/editing语义、Project schema或公共API。
006S/006S1形成时，真实filmstrip/waveform/decoder/cache、keyboard/accessibility及Qt Quick cutover继续`DEFERRED`；当前 C4状态见§8.2。
`IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B`现为`VERIFIED`，只接入008A视觉到当前诚实placeholder；
当前正式`movix` GUI范围已由`008G3 = VERIFIED`覆盖。主界面参考视觉设计`008C`现为`Accepted`，其中Timeline外围视觉已由
`008F`、`008FR1`与`008FR2`完成并由`008G`累计自动门收口；008D实现与Windows验证为`VERIFIED`，`008E`、`008E1`与
`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`均为`VERIFIED`。008E生产实现与自动门已完成，当前固定Dark
正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。008E2收口Export标题
的icon-only返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，返回Program Settings不取消active Export；
Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。008C2允许的`008F` Timeline外围
及008B private painting/style调整已完成；`008F`、`008FR1`、`008FR2`与`008G`均为`VERIFIED`，整屏复审与
累计自动门已完成；当前没有新的Desktop UI实现门。调整保持008B单卡构图、grip/hit几何、placeholder诚实性或编辑语义。

### 5.4a `REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`

本节是Timeline Rendering Architecture中linked A/V参考视觉的唯一当前authority。直接Product锚点为
`TE-REQ-022`、`TE-REQ-026A`、`TE-REQ-026B`、`TE-REQ-034`、`TE-REQ-042`、`TE-REQ-049`以及
`TE-SC-003`、`TE-SC-008`。008A只重开006L的视觉条款；它不重开trim/move hard-stop、取消、stale、一次提交、
无障碍或媒体owner边界。

所有尺寸均为time-to-view映射之后的logical px，horizontal zoom不得改变视觉或命中宽度。composite card的
start/end精确edge各有一个全卡高、宽`14` logical-px的edge hit lane；命中带与视觉指示器分离，lane中央的
视觉抓手固定为`4 x 30` logical-px短条，抓手不扩大hit lane。card其余区域是唯一body。窄卡两条lane重叠时
优先距离精确edge最近的一端；正中等距不猜测trim，按body处理，用户可放大后精确操作。

同轨两个不同Clip首尾相接时只在两个候选属于同一接缝的`trim_end`/`trim_start`并列命中时启用共享接缝
消歧；接缝左侧命中左Clip end，右侧命中右Clip start，精确中心只沿用进入接缝前最后已证明的一侧，
无进入侧证据时按body/no-edge处理。selection不参与判定；press后以冻结的visual key与drag mode完成当前
手势，不在拖动中重新选择相邻Clip。snapshot replacement、owner revoke、cancel与leave清除临时进入侧状态。

卡内的 timed rectangle（Caption cue、Graphics 对象、Clip 特效条与转场块）使用同一套 `8` logical-px
两端裁剪通道（每端最宽为自定义矩形宽的 `1/3`）；绘制宽度小于 `16` logical-px 时只有**命中层**以
同一几何中心扩展到 `16` logical-px，宽矩形也向两侧各外扩 `2` logical-px 以覆盖可见的 4 px 抓手
（2026-11-02 建立，2026-11-03 修正）。命中层只决定**可达性**：指针在绘制矩形之外时一律解析为
最近一端的裁剪（因此可见边框、可见抓手和块外扩展区都不会变成主体移动），在绘制矩形内则按两端
通道解析，绘制宽度、候选范围与提交时长不变。扩展严格以该矩形中心为界，通道外按下不命中，因此
低缩放下的一帧转场仍可点击而视觉宽度不伪造时长。多个矩形重叠时，指针落在其绘制矩形内的那个
优先，其次取绘制中心最近者。证据：`tests/ui/test_transition_block_manipulation_semantic.py`
（默认密度实绘 7.95 logical px 的三种转场：实绘边框/抓手裁剪、实绘中心移动、Fade 锚定边不动、
拖手中实时草稿、释放一次事务、Undo 与宿主 Clip 不变，并证明可见块不被邻居扩展通道抢走）、
`tests/ui/test_qt_caption_timeline_semantic.py` 与 `tests/ui/test_qt_timeline_graphics_semantic.py`
（同一规则在短 caption cue 与短 Graphics 对象上）；`tests/ui/test_transition_seam_semantic.py`
与 `tests/ui/test_qt_caption_timeline_semantic.py` 的最小通道用例只证明扩展通道的可达性上下界，
不证明可见边框的裁剪语义。

| 状态 | 单卡可见表达 | cursor与作用 |
| --- | --- | --- |
| normal | 一张稳定card、linked标记和轻量边界；重型视觉抓手隐藏，但两侧14px全卡高hit lane仍可命中。 | arrow；不改变编辑语义 |
| card hover | card outline提升；两端同时显示居中的中性`4 x 30` grip，不显示紫色edge glow。 | arrow；move超过既有threshold后为`SizeAllCursor` |
| edge hover | 保留card hover表达，只把命中的一端grip强化为紫色glow；另一端保持中性。 | `SizeHorCursor`；只预告被命中的trim edge |
| pressed | 被按下的一端grip保持可见并轻微放大；放大只影响paint，不改变hit lane、card geometry或time mapping。 | `SizeHorCursor`；不产生中间提交 |
| selected | 只显示单卡selection轮廓；不产生第二Audio member轮廓、第二ghost或pair selection truth。抓手继续服从同一card/edge hover与pressed规则。 | body为arrow，edge为`SizeHorCursor` |
| active-trim | 只有被操作的一端保持active强化并继续可见；单卡几何预览与底层两Clip proposal共同hard-stop。 | `SizeHorCursor`；沿用既有一次提交/取消语义 |
| focus | `DEFERRED`：不在当前视觉批新增keyboard focus或accessibility projection。 | n/a |

Video Clip的真实filmstrip ready时，Video filmstrip覆盖整个card面；Audio Clip的真实waveform ready时，Audio
waveform在卡面下缘约`40%`可用高度（在标准64px轨高下波峰不低于20px，更矮卡片安全夹取）以透明叠加显示，背景仍是同一影片带。两者都ready时形成完整影片带/波形叠加构图。
Filmstrip与waveform分别是Video Clip与Audio Clip的per-Clip resource visual，不创建pair resource state、第二Audio
card或第二resource feed。任一资源未ready时只显示对应Clip自己的诚实placeholder；
`pending`、`match`、`unverified`、`changed`、`missing`、`offline`、`unsupported`、`observation_failed`、
`unbound`与`binding_mismatch`仍按各自leaf边界投影，任何一个都不得被静态或随机波形冒充ready。

波形呈现方式由card当前的linked/独立状态决定，不属于媒体identity：linked composite card在卡面下部约`40%`可用高度（标准64px轨高下波峰不低于20px，更矮卡片安全夹取）
只向上展开单边峰值 `max(|min|, |max|)`（negative瞬态也必须可见）；独立Audio Clip在可用区域以水平中线绘制双边包络，
分别保留真实`min`/`max`，不强制镜像对称。两种外观消费同一份逐声道归一化峰值，因此Unlink→双边、Undo→单边
只改变绘制规则而不重新解码；首版使用固定振幅比例，不逐Clip自动归一化，真实静音为平线，
`pending`/`offline`/`failed`不得伪装为静音或ready。linked单边基线落在visible裁剪区域内（距卡底至少1–2px，不被边框overlay覆盖），
真实静音画该基线上的平线；独立Audio双边以中线为基线、按真实`min`/`max`展开；`pending`/`failed`以基线处虚线短标记诚实区分，
不画成平线。波形颜色使用唯一 Theme owner 的语义 `waveform` token（对 `audio_clip`/`video_clip` 卡背景有清楚对比），
不新建theme owner、不恢复整卡染色遮罩、不遮挡selection/hover/rejection边框或拉手，也不改变card几何与hit surface。
完整取样网格、声道/振幅政策、artifact identity/缓存、有界调度与失效矩阵见
[Timeline Waveform Sampling](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)。

**Filmstrip 层级与状态片修正（`TE-REQ-082`、`TE-REQ-120`、`TE-REQ-121`）**：真实 filmstrip 接线后，per-Clip resource 状态不再以
跨整卡高的半透明条覆盖画面（该层会把真实像素染成状态色）。当前规则：filmstrip 像素画在 card 背景之上、文字/状态/拉手之下，
不降低不透明度；**selection/primary/hover/rejection 边框改为画在 filmstrip 之上的透明边框 overlay**，保留原有优先级，
不重新引入整卡染色遮罩；`V`/`A` 状态**始终**是底部紧凑圆角 chip（不跨卡，图片暂未完成时同样如此），无真实像素时由 card 自身
背景作为诚实占位而不是状态遮罩；filmstrip ready 时给整卡文字加深色 outline 保持可辨。选中/hover/drag/lock 反馈与拉手不受影响。
card 集合由 adapter 内私有 `QAbstractListModel` 驱动（Clip 的 opaque key 在 runtime 生命周期内稳定，不随遍历序号漂移）、
每张卡的样本由以投影 `sample_key` 为 row 身份的增量 `QAbstractListModel` 驱动，插入/删除/重排按最长公共子序列只发真正变化的行通知，
几何/状态/逐样本 token 变化只发对应 role 的 `dataChanged`，不重建或重置不受影响的已有 card/sample delegate。完整投影/缓存语义见
[Timeline Filmstrip Sampling §8](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)。

真实filmstrip、waveform、decoder与cache仍由未来`movix.media` owner提供；当前阶段不实现或伪造这些artifact。
`TimelineScene`及render leaf只消费已投影的opaque Clip visual key、闭集leaf结果与已投影资源/placeholder，不取得
媒体path、PCM、decoder、cache、Project真相、history、selection truth或raw exception。linked pair继续只发行一张
card、一套body/handles与一个Video primary；Audio Clip仍只由link派生为companion。任一companion的lock、collision、
source或stale拒绝仍由既有owner决定，并在整张card上显示typed拒绝与恢复反馈。

该视觉收口不新增公共API/DTO、Project schema、pair state、decoder、cache、第二renderer、fallback或无障碍入口。
006MR1R的press bounds、硬停止、Escape、close、stale、lock、图结构变化、最终拒绝与一次history/revision边界继续
有效；本次累计集成收口已完成，未改变上述长期边界。

### 5.4b `REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-STATUS-008A1 = VERIFIED`

本节登记阶段状态与008B实现结果，不增加008A视觉决定。当前实现状态矩阵如下：

| 阶段 | 状态 | 已验证/允许表述 | 未完成或延期 |
| --- | --- | --- | --- |
| `IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T` | `VERIFIED` | 源码与现有测试已证明单卡projection、Video primary、Audio companion、per-Clip V/A resource visual、整卡selection、单卡drag/typed拒绝反馈及旧双member oracle迁移；当前正式GUI范围由008G3覆盖。 | 不称`Accepted`或完整Timeline Product；无障碍仍`DEFERRED`。 |
| `REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A` | `Accepted` | 14 logical-px全卡高hit lane、居中`4 x 30` grip、normal/card hover/edge hover/pressed/selected/active-trim及影片带/waveform组合决定全部保留。 | 008A1状态返修已验证；真实filmstrip/waveform/decoder/cache继续`DEFERRED`。 |
| `IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B` | `VERIFIED` | 当前源码与已登记测试已证明008A单卡、拉手、交互视觉与诚实placeholder已接入；008H修复接缝消歧；当前正式GUI范围由008G3覆盖。 | 无障碍、真实filmstrip/waveform/decoder/cache继续`DEFERRED`；不新增pair state/feed、公共API、schema或owner。 |

008B不改变006MR1R与007H的hard-stop、取消、stale、一次提交、Project/history/dirty/revision边界；当前正式
`movix` GUI范围已由用户通过008G3累计人工门确认，源码或offscreen/自动测试未被用来替代。主界面参考视觉的Timeline外围
映射由已接受的`DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C`收口；008C2允许的008F整屏调整已在保持008B用户
结果与编辑语义的前提下完成，并已纳入整屏构图复审。

### 5.5 `DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C` 的 Timeline 边界（`Accepted`）

008C在本文只拥有Timeline渲染侧的视觉边界，已由`REVIEW-DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C1 = Accepted`正式接受；
`REPAIR-DESIGN-DESKTOP-WORKSPACE-VISUAL-FREEDOM-008C2 = Accepted`重开其presentation自由度。直接承接`NAV-003`、`WS-001`、`VIS-002`与`VIS-003`；
它不新增 Timeline requirement、renderer、Project/schema、公共API或编辑owner。008C/008F形成时的真实组件与已完成
范围如下：

| 参考区域 | 当前真实 Qt 组件 | 008F已完成的视觉范围 |
| --- | --- | --- |
| Timeline 外围 | 008C/008F形成时的 `_WorkspaceLayout.timeline_panel`、`TimelineView`、`TimelineScene`；当前由单一 Qt Quick adapter/container 承载 | 标题带、真实工具、标尺、轨头、网格、surface hierarchy、分隔与framing可以作为整屏编辑工作面共同调整。 |
| Clip 内容 | 008C/008F形成时的 `TimelineScene` 单卡 projection；当前由 Qt Quick leaf 消费同一 projection | 可以调整private painting/style、排版与semantic颜色以融入整屏；必须保持008B的单卡构图、整卡filmstrip/下缘waveform、14 logical-px hit lane、居中`4 x 30` grip、placeholder诚实性与状态矩阵。 |
| 参考稿媒体/波形 | 当前不存在对应真实 media artifact 的 Workspace pane | 不新增静态/随机媒体、waveform、Source Monitor、Media 面板或第二 resource feed。 |
| 参考稿 AI/工具按钮 | 当前 Timeline 无对应 workflow | 不新增 AI 聊天、消息、输入、在线状态、快捷操作、未实现工具按钮或第二 global toolbar。 |

008F必须消费唯一`_QtSemanticThemeOwner`与`movix.qss`，允许在同一owner内演进private semantic tokens，
不复制HTML原始色值、不写widget raw color、不新增第二palette、第二Theme owner、fallback或第二renderer。
008B的用户结果与编辑行为是前置不变量；修改private presentation code本身不再触发停止，只有改变单卡
构图、grip/hit几何、placeholder诚实性、状态矩阵、zoom、命中、drag/trim、selection或Project/history/
dirty/revision语义时才标记`CONFLICT`并停止。当前正式Timeline GUI范围已由`008G3 = VERIFIED`覆盖；
无障碍仍为`DEFERRED`。

008D的共享 Chrome、Project tabs 与 StatusBar 视觉实现及其正式`movix`入口下`1200 x 820`、`1024 x 680`
的当前固定Dark runtime验证现为`VERIFIED`，每种尺寸重复两次且均`PASS`，但不关闭本架构的正式 Timeline GUI矩阵。
`008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`均为`VERIFIED`；当前固定Dark正式`movix`
人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。008E2收口Export标题的icon-only
返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，返回Program Settings不取消active Export；Export期间AI处于
临时rail且AI toggle为disabled，返回后恢复现有可操作规则。008C2明确这些局部证据不等于整屏视觉完成；
`008F`、`008FR1`、`008FR2`与`008G`均为`VERIFIED`，整屏复审与累计自动门已完成。Timeline presentation
可以参与整屏调整，但不得改变008B用户结果或编辑owner；当前正式Windows累计GUI范围已由`008G3 = VERIFIED`
覆盖并纳入本次累计集成收口；真实filmstrip/waveform、无障碍及完整Timeline Product继续延期。

### 5.6 Qt Quick consumer-ready 设计合同（`009B = Accepted`）

`009B` 关闭的是后续 consumer-ready 任务的设计输入，不是 consumer-ready 实现、原子 cutover 或 Product 验收；在009B形成时生产代码不存在 Qt Quick Timeline consumer，正式 `movix` 使用 QGraphics Timeline。下列合同、保留矩阵、延期范围和删除 manifest构成当时的实施约束；006D已登记当前唯一 production route和原子切换结果。

#### 5.6.1 输入、输出与 owner

- 既有纯 Python `_TimelineRenderProjectionOwner` 继续是每标签 immutable render envelope 的唯一 publisher；snapshot、selection visual、drag overlay、viewport visual、resource visual、renderer epoch、render generation 与 viewport revision 均通过该 acceptance gate 发布。Qt adapter 不复制第二份 selection、command、history、resource observation 或 Project owner。
- 新 production consumer 是 `movix.ui.qt` 内的私有 Qt adapter。它唯一管理 `QQuickView`、`QWidget.createWindowContainer()`、QML/QSG leaf、Widgets/QQuickWindow 坐标映射、pointer capture、focus scope、viewport proposal、generation/epoch matching、acceptance revoke、stale discard 和 typed renderer failure。它只能把 edit intent、commit、cancel 与 rejection 送回既有 Python owner，不得直接改工程。
- QML/QSG 只消费 opaque visual key、像素几何、闭集 visual/theme/resource token、短 label/status、selection visual、drag overlay、viewport visual 和 resource leaf，并且只负责绘制。renderer lifecycle/capability 由私有 Python/Qt adapter 从 Qt 边界观测；QML/QSG 不报告业务结果，也不能将 renderer 状态提升为业务真相。
- Project、Project JSON、Core/Program 对象、`EntityId` 业务语义、selection truth、command/Router、collision、track lock、history、dirty、revision、媒体 path/URI/bytes、decode/probe/cache/I/O、callback 和 raw exception 不得进入 QML/QSG。opaque visual key 到 edit identity 的解析只留在 Python adapter/owner 边界。
- 私有 Qt adapter 的外向输出只能是 pointer/viewport proposal、renderer lifecycle/capability 结果、视觉完成信号，以及由当前accepted envelope解析后的轨头用户intent。QML轨头只可发opaque Track visual key与`rename/move_up/move_down`用户动作，不得取得或生成Core Track ID、Project/session/revision或command；Python adapter从当前immutable envelope解析exact目标，旧key、换tab、Project revision变化、close或renderer revoke后拒绝。所有Project edit、一次性commit、cancel、typed rejection、selection与command仍进入现有app/editing/Router/drag owner。

#### 5.6.2 生命周期、关闭与恢复

每个 ready tab 只创建一个 adapter、一个 `QQuickView` 和一个 container，并只接受该 tab/runtime/generation 的最新 envelope。adapter 在 Widgets 与 QQuickWindow 坐标之间完成 hit test、14 logical-px edge lane、pointer capture、drag threshold、zoom/scroll 和 viewport proposal；Python owner 接受 proposal 后才发布新 envelope。release 只能产生一次 edit intent；owner 仍决定合法边界、collision、commit、history、revision、dirty 与 typed rejection。

Esc、tab switch、modal/IME 阻断、stale、renderer revoke、tab close 和 window close 必须先关闭 proposal/callback acceptance、取消 pointer capture 与活动 drag binding，再释放 container、QML root、QSG/texture 与 `QQuickView`。late frame、late resource delivery、late viewport proposal 和 late release 一律丢弃，不得复活 tab/runtime 或提交 edit。renderer failure 只停止 renderer-owned work；恢复只能销毁并重建同一个 Qt Quick renderer family 和同一个 Accepted embedding，重新取得当前 owner envelope，不得切换 QGraphics 或 `QQuickWidget`。

#### 5.6.3 cutover 必须保留的当前用户结果

| 用户结果 | cutover 后必须保持的结果 | 当前/未来证据边界 |
| --- | --- | --- |
| linked A/V 构图 | 一张 Video-lane composite card；Video 是 primary，Audio 是 companion；每个底层 Clip 仍有独立 `V`/`A` resource visual | 009B形成时的 QGraphics 代码、测试与正式 GUI 结果为 `VERIFIED`；006D当前 Qt Quick 路线沿用该结果 |
| edge 与接缝 | 14 logical-px 全卡高 edge lane、居中 `4 x 30` logical-px grip；相邻 Clip 接缝按进入侧消歧，press 后冻结目标 | 009B形成时的 QGraphics 结果为 `VERIFIED`；006D当前正式路线已完成对应切换 |
| selection 与编辑 | 整卡 selection；move/trim 继续使用既有 Python hard-stop/collision bounds；QML 不拥有 selection 或合法性 | 既有 owner 结果在009B形成时为`VERIFIED`；当前 adapter仍只交付既有 proposal |
| 取消与撤销 | Esc、tab switch、tab/window close、stale、revoke 均取消 overlay/capture/binding，不产生 mutation | 既有 QGraphics 结果在009B形成时为`VERIFIED`；006D当前路线已完成 lifecycle/release接线 |
| 一次性提交 | 合法且非 no-op 的一次 pointer release 恰好产生一次 edit、一个 history entry、一次 revision 推进并按既有 owner 设置 dirty；拒绝、取消或 no-op 均零推进 | app/editing/Router/drag owner oracle 保留；Qt Quick adapter 需证明不重复 delivery |
| viewport 与资源 | zoom/scroll/viewport 继续 per-tab、current-tab gated；资源 placeholder/typed rejection 继续由 accepted envelope 驱动 | projection/resource observation/stale oracle 保留；Qt Quick leaf 需证明只消费 opaque visual state |

上述 `VERIFIED` 在009B形成时仅描述正式 QGraphics 实现和既有 owner 证据。006D已在约定 GUI范围和生产 RHI evidence内完成 Qt Quick 单 renderer 原子切换；该状态不关闭完整正式 `movix` GUI、Project save/reopen、Preview/Export 隔离、完整 Diagnostics 或真实 media performance。

#### 5.6.4 cutover 后仍为 `DEFERRED`

下列能力不得进入 consumer-ready 或 cutover 验收范围：跨兼容轨移动、track lock、snapping、marker、轨道增删/重排/命名等轨道操作；Source/Insert/Overwrite workflow；真实 filmstrip、waveform、decoder、cache 及其媒体 artifact/capacity/performance。它们必须由各自未来 Product 与 media/editing owner 独立重开，不得为填充 Qt Quick 画面而伪造，也不得成为第二 media feed。

后续状态：cross-compatible Track move已由`IMPL-TIMELINE-CROSS-TRACK-MOVE-056 = Accepted`（[Desktop UI Foundation §20.11.3b](MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)）重开并实现，track lock/snapping/track重排命名已分别由各自批次实现；本列表其余能力继续按各自owner保持`DEFERRED`。

#### 5.6.5 原子删除、公开 API、测试与 composition manifest

cutover 必须是一个破坏性原子批，至少同时完成下列删除和替换；任何 consumer 未迁移时都不得保留双 renderer 取得全仓绿色：

1. 删除 `movix.ui.qt.timeline_scene` 的 `TimelineScene`、全部 Timeline `QGraphicsItem`、QPainter paint/text/resource/grip 路径、QGraphics hit test/seam/pointer intent 路径和 direct-scene render owner；删除 `movix.ui.qt.timeline_view` 的 `TimelineView`、QGraphics viewport transform/scrollbar/pointer capture/key/resize 路径。不得留下 compatibility alias、wrapper 或隐藏 fallback。
2. 将 `product_shell.py` 的 `_TabRuntime.view`、`TimelineView` 构造、Scene signal、selection/rejection/drag/viewport、theme sink 与 revoke wiring 原子替换为唯一 private Qt Quick adapter；同步替换 `_workspace_command_interaction.py` 对 `TimelineView` 的直接 focus 类型判断以及 `_workspace_layout.py` 的 Timeline leaf composition。tab/window close 必须先 revoke acceptance，再释放 container/QML/QSG。
3. 从 `semantic_theme.py` 删除 `TimelineScene` sink alias/直接 Scene sink wiring，改由同一 `_QtSemanticThemeOwner` 向私有 adapter 投影视觉 token；从 `movix.qss` 删除 `QGraphicsView#movix-timeline` 和 Timeline 使用的 generic `QGraphicsView` selector，不保留 QGraphics selector。Timeline panel/title 等 Widgets shell selector只有在仍由 shell 消费时才保留。
4. 同批从 `movix.ui.qt` package import 与 `__all__` 删除 `TimelineScene`、`TimelineView`；同步更新 [Package API Maps](../PYTHON_PACKAGE_API_MAPS.md) 和公共导入/唯一性测试。Qt Quick adapter 保持私有，不以新公共名称抵消删除数量，不保留 compatibility alias。
5. 将 `tests/ui/test_timeline_render_projection.py`、`test_qt_timeline_resource_runtime.py`、`test_qt_workspace_window.py`、`test_qt_workspace_commands.py`、`test_qt_workspace_presentation.py` 和 `test_qt_semantic_theme.py` 中直接依赖 `TimelineScene`/`TimelineView`、`QGraphicsItem`、QPainter pixel/hit/paint、QGraphics capture/transform、scrollbar 或 QGraphics QSS 的 renderer-specific oracle，替换为正式 Qt Quick production consumer 的 adapter/QML/QSG、selected embedding、坐标、capture/focus、lifecycle/failure/rebuild 与视觉 oracle。`test_qt_workspace_presentation.py` 不得保留 `TimelineView`、QGraphics 私有字段、`horizontalScrollBar()`/`verticalScrollBar()` 或 scrollbar value 作为 compatibility test 入口；其正式 Qt Quick 替代 oracle 必须通过唯一 production adapter、selected embedding、immutable viewport envelope 与 acceptance gate 覆盖 `TE-REQ-041`–`TE-REQ-045`、`TE-SC-014`/`TE-SC-015`：每标签初始 framing、zoom/scroll、resize、hide/show、标签切换后的 viewport 保持，以及只有 current tab 可接受 viewport proposal。该替代不得为测试新增公开 API、compat adapter、fallback、双 renderer 或第二 owner。
6. 保留并继续通过纯 projection/immutable envelope、editing、WorkspaceCommandRouter、drag owner、history、resource observation、selection correlation、viewport、typed rejection、stale/revoke/late-discard、Project/history/dirty/revision 与 Preview/Export/audio/media owner 隔离测试；测试迁移不得改变这些长期 owner 来迁就 renderer。

原子批禁止 QGraphics fallback、`QQuickWidget` fallback、双 renderer、双 owner、双跑、feature flag、compatibility alias、第二 media feed 或 renderer 间状态同步。若其中任一项需要保留，cutover 不得开始。

#### 5.6.6 `DOC-QTQUICK-TIMELINE-TWO-AXIS-SCROLLBARS-C4-003A` 双轴 scrollbar、标尺与稳定 gutter（`DECIDED`）

本节形成时把 Timeline Product §7.2 revision `3` 的 viewport 决定落为下一实施批的 Architecture 边界；Product 仍是 viewport 参数与用户可观察语义的唯一 owner，Workspace Contract §27.7.3 负责 current-tab、focus 与生命周期契约。本节形成时不把当时 C4 frontier 的实现接线写成 `VERIFIED`，也不改变 `009B`/`010B` 的历史接受状态；当前 C4 状态见 §8.2。

- 唯一路径：每个 ready tab 由同一个私有 adapter 持有一对 Widgets `QScrollBar`（水平、垂直）以及一个 `QQuickView + QWidget.createWindowContainer()`。bar 的 widget geometry、输入和生命周期属于 adapter；QML leaf 只消费最终 immutable visual geometry 并绘制。QML 不导入 Controls、不手绘 scrollbar、不拥有范围、整数位置、可见性或启用状态。
- 唯一范围来源：水平 bar 的 scene extent 由当前 tab 的 navigation tail high-water 提供；垂直 bar 的 scene extent 由同一 immutable envelope 的 `snapshot.content_height` 提供。adapter 不从 linked Audio companion 推导第二轨道或高度；Audio 仍只是 composite card 的 companion visual。
- 稳定可见集合：adapter 先使用真实 Widgets bar 的实际 gutter/geometry 求解水平与垂直 overflow 的稳定可见 bar 集合，再从该集合得到最终 inner W/H。无 overflow 时对应 bar 必须同时 hidden、disabled，并贡献零 gutter；无 envelope、acceptance revoke、stale、关闭或 renderer failure 也必须在同一轮完成 hidden、disabled 与 gutter 移除。
- proposal 去振荡：只有稳定可见集合和最终 inner W/H 确定后才能生成 viewport proposal。以 `(acceptance, viewport revision, final inner size, visible bar set)` 为去重键，每个组合最多排队一次异步 proposal；acceptance、revision、inner-size 或可见集合变化会丢弃旧 token，不得用补偿 proposal 修正 gutter 振荡。
- 几何分层：Fit、resize、zoom 和 navigation tail extension 都在最终 inner W/H 上重算，并保留既有两侧 `32 logical px` framing inset。ruler 的纵向位置固定在 inner viewport 顶部，时间轴横向 offset 仍作用于 ruler；轨道、card、tick 位于 ruler 下方的 body layer，只在 body clip 内按垂直 offset 滚动。
- 输入与接受：普通 wheel 同时保留横向/纵向 navigation；Shift 在没有原生横向 delta 时把纵向 delta 映射为横向，原生横向 delta 始终走横向；Ctrl/Meta wheel 与 pinch 走连续时间密度 zoom；thumb drag 使用单调、端点精确的私有整数到 offset 映射；track click 只执行朝点击方向的一次 page-step。整数 slider value 不是 viewport 真相，bar action 必须在同一事件处理内通过 exact current-tab acceptance 后才保持新值，失败或 revoke 立即恢复最后 accepted value，不创建延迟纠正路径。
- 焦点与边界：scrollbar pointer press 先把焦点纳入 Timeline focus scope，不能产生 `FOCUS_OUTSIDE_SCOPE`；keyboard-only 与 accessibility 路径继续 `DEFERRED`。本路线不新增公开接口、Project/schema、history、dirty、selection、playhead、第二 renderer、第二 owner、第二 media feed 或 fallback。

该登记形成时的下一实现批最小允许文件为 `src/movix/ui/qt/_timeline_quick_adapter.py`、`src/movix/ui/qt/resources/timeline/timeline_leaf.qml` 与对应的 `tests/ui/test_qt_timeline_quick_adapter.py`、`tests/ui/test_qt_workspace_presentation.py`。只有在补充 immutable `content_height` 纯 projection 契约测试确有必要时，才允许触及 `tests/ui/test_timeline_render_projection.py`；不得因此修改 projection 公共面。`product_shell.py`、`_workspace_layout.py`、QSS、API Map、ADR、Project/schema 与 Workspace command surface 不属于该登记形成时的默认范围；若实现需要扩大范围，先回到战略门。当前 C4 已由 §8.2 登记为 `VERIFIED`。

### 5.7 Snap session projection 与 Trim 接线（`TE-REQ-061`–`TE-REQ-065`、`TE-SC-011`）

本节记录当前已实现的 Timeline snap 行为，直接锚点为[Timeline Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) §9.1 的 `TE-REQ-061`–`TE-REQ-065` 与 `TE-SC-011`，以及既有 `TE-REQ-057`/`TE-SC-008` trim 边界。Product 仍是用户结果与开关语义的唯一 owner；本节只固定 private adapter/Viewmodel 的 projection 边界，不新增 Project/schema、公共 API 或持久化 Snap 状态。

- 唯一 owner 与 session 语义：每标签唯一的 Qt adapter 持有该标签的非持久化 `snap enabled` 布尔；它随标签生命周期存在，关闭重开回到关闭。切换开关只更新 adapter 与 QML 反馈，不进入 Project、history、dirty 或 revision。
- 目标词汇与优先级：Viewmodel 的 private pure projection 从当前 immutable envelope 生成可见吸附目标，闭集为 `playhead`、`sequence_start`、`marker`、`content_eos`、`clip_edge`，优先级依次递增（playhead 最高）。目标时间与内容坐标均来自 projection 的纯值，不使用 QML/QGraphics item 作真相，也不引入隐藏目标。
- 可见性与排除：只有目标 guide 落在当前 `visible_scene_geometry` 内才参与；move/trim 排除当前被操作 card 自身，marker 拖动排除自身 marker。不可见、被过滤或无权影响的 Clip/marker 不吸附。
- 阈值与缩放：阈值固定为 `8 logical px` 的 pointer 屏幕距离，并在当前 viewport scale 下比较，因此 zoom 变化不会造成工程时间漂移；阈值不写入工程时间。
- modifier 反转：按住 `Alt` 只在当前 gesture 内反转有效 snap 状态（`enabled XOR inverted`），释放后恢复保存的开关；反转不产生持久状态、dirty、history 或第二 preference owner。应用级 `Alt` 组合键不被消费。
- 反馈一致性：私有 immutable proposal 同时携带 raw edge time、snapped time、目标 type/time 与当前 move/trim edge；QML 只绘制该 proposal。Trim 的 transient overlay、最终 commit 时间与反馈时间使用同一 snapped delta，必须逐值一致。已有 Clip Move 的手持 ghost 使用 raw pointer delta，并在 Timeline 0 对左缘硬停；独立落点框与最终 commit 使用同一 app final-state candidate，Snap guide 继续表示吸附目标。
- Trim 接线：`TRIM_START`/`TRIM_END` 与 body move 复用同一目标枚举与选择逻辑；candidate 只有在通过既有 `_effective_drag_delta`（source/collision/最小时长/locked press-time bounds）后才可选。linked A/V 单卡共同吸附、共同硬停，release 经既有 ProjectSession transaction 一次原子提交。snapped delta 为 `0` 或边界已在当前位置时不产生 intent/history。
- 取消与失效：Escape、切标签、关闭标签、stale revision、lock 变化、acceptance revoke 或 renderer failure 在同一轮清除 overlay、pointer capture、snap feedback 与临时反转标记；不产生 Project mutation 或 history entry。取消不是 failure。

#### 5.7a P1 Ripple / Roll trim 接线

在 §5.7 的 Snap/Trim 基础上，adapter 已接入 `TE-SC-025`/`OPEN-043` 方案 B 的 pointer 结果：

- `_PointerMode` 新增 `RIPPLE_TRIM_START`、`RIPPLE_TRIM_END` 与 `ROLL_TRIM`。按住 `Ctrl`（`_ADVANCED_TRIM_MODIFIER`）拖动单个 Clip 的 start/end edge lane 进入 ripple；拖动两个首尾相接 Clip 的共享 seam 进入 roll。`Ctrl` 在 edge/seam 上不再被当作纯选择修饰键，但 card body 上的 `Ctrl` 仍是多选切换。
- ripple 复用既有 edge overlay 几何与 `_trim_snap_edges` 吸附边缘；roll 在同一轮的 immutable overlay 中同时投影左侧延长与右侧收缩两张卡片。两者的 `_effective_drag_delta` 继续在 press 时冻结的 `_TimelineRippleTrimBounds`/`_TimelineRollTrimBounds` 内硬停。
- press 时冻结的绑定仍由既有唯一 drag owner 提供；release 最多交付一个 `RippleTrimClipStartIntent`/`RippleTrimClipEndIntent`/`RollTrimIntent`，经唯一 `WorkspaceCommandRouter` 与 `ProjectSession` transaction 一次原子提交。linked A/V 共同参与，snap、cancel、stale、tab 切换与关闭语义与基础 trim 完全一致。
- 本接线不新增第二 renderer、第二 owner、Project/schema、history 或持久化偏好；shared seam 优先于单边 ripple 是明确交互规则，不是隐藏吸附。

#### 5.7b P1 Slip / Slide 接线

同一 pointer 接线继续接入 `OPEN-043` 方案 B 的后续 P1 增量：

- `_PointerMode` 新增 `SLIP` 与 `SLIDE`。在 card body（非 edge/seam lane）上按住 `Ctrl` 并拖动进入 slip；同时按住 `Shift`（`_ADVANCED_SLIDE_MODIFIER`）进入 slide。`Ctrl`/`Ctrl+Shift` 在 body 上仍是多选切换：press 先发布 selection，只有拖动超过 `QApplication.startDragDistance()` 后才进入 slip/slide；release 未超过阈值时不产生 intent，也不产生 history。edge/seam lane 上的 `Ctrl` 继续只负责 ripple/roll。
- slip 复用 card body overlay 与 `_effective_drag_delta`，在 press 时冻结的 `_TimelineSlipBounds` 内按源时间硬停；slide 在 `_TimelineSlideBounds` 内按 Timeline 时间硬停，并在同一轮 immutable overlay 中同时投影移动 card 与左右相邻 card 的共享切点调整。`_TimelineSlideBounds` 同时携带左右相邻的 Clip ID；overlay 只把它们映射回当前 envelope 的视觉卡片，不建立第二投影或第二 owner。
- slip 不参与 Snap（无 Timeline edge 移动）；slide 复用当前每标签 Snap 开关、`Alt` 临时反转、可见目标与反馈，snap 候选必须在同一冻结 bounds 内合法。
- release 最多交付一个 `SlipClipIntent`/`SlideClipIntent`，经唯一 `WorkspaceCommandRouter` 与 `ProjectSession` transaction 一次原子提交。linked A/V 共同参与；cancel、stale、tab 切换、关闭与 renderer failure 语义与基础 trim 完全一致。
- 本接线不新增第二 renderer、第二 owner、Project/schema、history 或持久化偏好；slip/slide 不改轨、不改写其他 Clip 的 Program 位置，也不参与 sync lock 位移。

#### 5.7c P1 Blade 卡面命中接线

`TE-REQ-058` / `TE-SC-009` 的卡面 razor 在既有 Split 命令 owner 上补齐，不新增第二编辑路线：

- 唯一 Timeline 工具栏提供 checkable 的 `timeline-blade-button`（`_TimelineToolIcon.BLADE`）。Blade 开关是每标签、session-only 的 adapter 偏好，经 `blade_enabled_changed` 同步按钮，不进入 Project JSON、history、dirty、revision 或持久化偏好；关闭标签即丢弃。
- blade 开启时，press 先在命中卡面内部解析 opaque card visual key 与最近 edit frame；只有严格落在卡内部且未被 edge/seam lane、gap/EOS、locked primary 或 locked linked companion 拒绝时才发布 selection 并 arm 一个 `_PendingBlade`。invalid 命中保持最后合法状态：不改 selection，不产生 intent。
- 每次 press 都冻结一个 private `_BladePressCorrelation`（tab/session/runtime/generation、tab/session/project/runtime revision、render generation）。release 时，adapter 只在当前 accepted envelope 仍逐值匹配该 correlation 时才交付；否则静默取消。
- adapter 按命中卡的实际成员逐个解析所属 Track 锁：`_TimelineRenderProjection` 维护只以 opaque member visual key 为键的 private member→track-locked 映射，能区分同一视频卡下多个伴随音轨（A1/A2）各自的 locked 状态，不向 QML 泄露 Track/Clip 领域 ID。
- release 未超过 `QApplication.startDragDistance()` 时最多交付一个带 frozen correlation 的 typed razor request（内含 `SplitClipIntent(clip_id, at)`）；唯一 `WorkspaceCommandRouter` 在修改 selection/playhead 之前先把 correlation 与当前 runtime/tab/router revision 逐值校验，不匹配即拒绝，禁止用最新 target 绕过 stale。校验通过后才复用既有 `EDIT_SPLIT` / `SplitClipEdit` / Core `split`/`split_linked_av` 一次原子提交。linked A/V 使用同一 composite card 的单次 hit，不产生第二 Audio 命中面或第二可见卡。
- 拖动超过阈值、`Esc`、tab 切换/失焦、renderer revoke 与 envelope 移除命中卡都会取消 pending razor；取消不提交任何 mutation。razor 只在 pending press 期间以 `bladeVisual` 投影到 QML，其 x 由规范化后的帧对齐 `at` 而非原始 press 像素投影；QML 仍不拥有 selection、Project 或编辑真相。
- 本接线不新增 Core/editing/app owner、Project schema、公共 API 或第二 split 路线；菜单/快捷键 `Ctrl+B` 与卡面 razor 共享同一命令与结果。

#### 5.7d 跨轨 Move 三态与源轨清理接线

`TE-REQ-056`/`TE-REQ-124` 在同一 pointer 接线上把跨轨 Move 收口为三个分离状态，不新增 planner 或 transaction owner：

- `_TimelineQuickAdapter` 分别维护 `_hovered_track_id`（只由 `_target_track_at` 的真实 lane hit 决定）、`_commit_target_track_id`（app-owned candidate 判定为可提交时的 hovered track，否则为空）与连续 overlay。free drag overlay 的 primary X 由原始 pointer X 计算（允许越过 Timeline `0`；只有落点候选受非负时间约束）、Y 由按压点与当前 pointer 的连续偏移计算，因此卡片在任意轨道上真实经过并跨过已占用区间，不跳过、不粘住上一合法轨、不被 press-time 单空隙钳回。
- `commit candidate` 由 app 注入的 `set_move_candidate(callback)` 计算：适配器只传 hovered track 与当前精确帧时间，app `TimelineEditCoordinator._batch_move_candidate_at` 用同一 selection closure 构造精确 `MoveClipsEdit` 并用 Core `Track` 布局不变量返回结构化 blocker。hovered lane 为 locked、kind 不兼容或 collision 时 `commit candidate` 为空并复用既有 `rejectionVisual`（drag-time feedback 在 Esc/cancel 时撤销，离开非法范围后恢复）；release 仍把异于 primary 的 hovered 轨交给唯一 owner 结构化拒绝，不静默提交到最后合法轨，也不改投相邻可用轨。
- adapter 不再使用 `_ActiveMoveTargetBounds.start_min/start_max`、`_last_legal_target_track_id` 或 press-time 单空隙钳制普通 Move；trim/roll/ripple/slip/slide 的连续数值 hard-stop 与主轨磁性的 app-owned boundary 保持原有 owner。
- Move 落点为真实编辑轨或 [Timeline Requirements §24](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#24-timeline-已有-clip-拖入空白创建副轨) 的明确新建区：`_target_track_at` 只命中真实轨，adapter 在轨道集合下方空白区域使用 app press-time 冻结的直接新轨 identity/kind/name 建候选，手持 ghost 连续跟随鼠标；独立落点框标实际 Track Add 插入位置；linked composite 的 companion 新轨由同一 app plan 冻结并随单事务提交，不产生第二可见卡或 Qt 目标解析。Project/history 仍由原 exact drag binding 与单事务 owner 处理。标尺、轨头/gutter、滚动条、装饰缝隙与窗口外清空候选、松手零副作用；owner 无法评估的候选不得当作合法。取消释放 presentation-only 新建带，成功提交等待新 envelope 后按同一 reveal 路径展示新轨。
- 成功跨轨 Move 的源轨清理在既有 `project_edits._build_project_mutation_transaction` 内组合既有 graph/main-track/structure change，按移动前顺序删除变空源轨并复用 Remove Track 的 main 身份清除；不新增持久 provenance、不区分手工/自动轨、不后台扫描空轨。
- 本接线不新增第二 renderer、第二 planner、Project/schema、history 或持久化偏好；QML 仍只绘制 opaque overlay/rejection visual。已有 Clip Move 另投影 app 候选中被操作 Clip 的最终时间与目标 lane 几何为 `dragPlacementPreview`；不在 QML 重算布局。磁性重排时框使用计划中最终位置，而非磁性边界输入；非法候选清空框，保留 typed 拒绝。Esc、失效、release 清除手持 ghost、框与目标轨让位反馈。 Media Drop 的原始画布坐标投影为 `mediaDragVisual`，精确候选仍由 placement resolver 拥有；合法素材候选与 Move 候选经同一个 `dragPlacementPreview` publisher 和 QML Repeater 绘制。两种手持卡片复用 `DragFeedbackCard`，素材名称/类型仅为其内容。空 Timeline 候选框为 0 秒/首轨顶部，新增轨候选框为实际插入槽位；raw ghost 不占据该槽位，不把指针坐标写入 Project。

#### 5.7e Media drag 新建带的纵向 reveal

`TE-REQ-119` 的 Track-creating drop 在适配器内增加一个 presentation-only 的冻结与 reveal，不进入 Project/schema：

- release 且 placement 为合法 new-Track 时，适配器在释放 64px 新建带前冻结当时的纵向 `offset_y` 与轨道 ID 集合；`_new_track_band_active` 让滚动条布局与 `_clamp_viewport_offset` 在冻结存在期间继续预留该 band，因此不会立即按旧 `content_height` 钳回顶部。
- shell 在 drop gesture 终态调用 `finish_media_drop_reveal`：接受含新建轨的新 envelope 后清除冻结，按新 `content_height` 钳制并把新建轨滚动到可见区域；取消/拒绝/过期/失焦/revoke 仍按原内容安全钳制。冻结与 reveal 只改 adapter viewport 状态与 viewport proposal，不改 zoom、横向 offset、playhead、selection、Project 或 history。
- overlay、rejection、placement ghost 仍为 opaque visual；QML 不持有冻结、轨道 ID 或 reveal 真相。

#### 5.7f 播放头输入与 Program transport follow（`TE-REQ-035`–`TE-REQ-040`、`TE-REQ-039A`）

本能力把 Timeline 标尺/播放头接入既有 Program Preview transport，不新增第二条 transport、clock、decoder 或 collision 算法：

- 输入：标尺 band（含播放头 handle，`gutter` 与 marker 命中优先）由 adapter 把 pointer x 映射为精确、帧对齐的 `Time`。release 未越过 `QApplication.startDragDistance()` 时发出 `playhead_seek_requested(time)`；越过后发出 `playhead_scrub_started/updated/released`，并由 shell 转发到既有 per-tab `_WorkspacePreviewRuntime` 的 `start_scrub/update_scrub/release_scrub`。`Esc`、失焦、切标签、renderer revoke 只撤销 presentation gesture，`Project/history/dirty/revision/selection` 不变。
- 观察回投：`_WorkspacePreviewRuntime` 是唯一的 seek/scrub/playback 状态 observer。`QtAVPreviewController.state_observed` 在每次 `display_state` 后通知 runtime，runtime 以 coalesced Qt `singleShot` 分别转发 (a) transport position（任何 accepted position 变化，不限于 `PLAYING`）与 (b) 一般 observation（状态/命令可用性）。`WorkspaceWindow` 只在 current tab/session/runtime/generation 与 ready 状态全部匹配时，把 accepted Program position 写入既有 Command Router interaction 并重发 Timeline envelope。一般 observation 不移动 Timeline playhead，避免覆盖 blade split 等 Timeline-side playhead 变更。
- 手势/模态期间与补投：pending header intent、modal/IME、活动 pointer gesture 或（仅 `PLAYING`）打开的 Timeline action menu 期间不把播放进度写入 interaction revision，以免 stale 冻结 correlation；被屏蔽的最新 accepted position 记为 `pending_program_playhead`，在 gesture 结束、modal/menu 关闭、Pause/Play 或 scrub release 时经 `_flush_pending_program_playhead` 补投。连续播放头 scrub 不受屏蔽，实时跟随。
- 失败语义：真正失败的 seek/admission（非 `media_observation_pending` 的 blocked/`ERROR`）不移动 Timeline playhead、不触发 follow，并保持最近稳定位置；只有被接受的离散 seek 与显式 Play/Resume/Replay 重新 arm follow-ready。瞬时 pending admission 窗口不是失败，其 seek 目标在 admission 完成后继续生效。
- 跟随：`TE-REQ-039A` 的 follow-ready 为每标签 session-only 状态，存于 adapter。pause、手动 wheel/scroll、scrollbar、zoom/pinch 或 continuous scrub 立即 disarm 且不回拉；`Esc`/失焦/切标签/renderer revoke 同样零副作用。playhead 在最终 gutter、framing inset 与当前 `scale_x` 后的可见编辑画布到达 `75%` 时，adapter 启动一个短促（约 8×16ms）、以 smoothstep 插值的水平 pan，每步经既有 exact viewport proposal/acceptance 发布并每步重读当前 accepted playhead 以收敛到约 `35%`；只改变水平 `offset_x`，不插值 playhead，不改 zoom、tail、vertical offset 或 playhead。已在进行中的 pan 不因后续播放帧重启；恢复播放时若 accepted playhead 已在画布左侧之外，同样启动该 pan 回到约 `35%`，目标 offset 在工程起点钳制到 `0`，不能以“低于右侧触发线”为由忽略离屏播放头；暂停或 scrub 期间仍不回拉。不可表达、非 current-tab、stale、revoke、拖拽中或失败均零副作用。
- 边界：QML 仍只绘制 immutable projection 与 handle；offset pan 由 Python adapter 的 presentation-only `QTimer` 驱动（不推进 playhead，不是 QML timer），且不新增第二 transport/clock/owner。Core、Project JSON、history、公共 API、schema、导出面均不变。证据见 `tests/ui/test_qt_timeline_playhead_transport_semantic.py` 与 `tests/ui/test_qt_timeline_quick_adapter.py` 的 follow 用例。

## 6. 正常、失败、取消、降级与隐私矩阵

| 状态 | renderer 行为 | 业务不变量 | Diagnostics/隐私 |
| --- | --- | --- | --- |
| 正常 | 唯一 `QQuickView + QWidget.createWindowContainer()` adapter 接受 exact owner envelope，QML/QSG 只绘制 opaque visual state；pointer/viewport proposal 回到 Python owner，release 最多交付一次 edit intent | Project/history/dirty/revision、selection/command、collision/lock 与 resource truth 仍由既有 owner 决定；Preview/Export/audio/media 路径不变 | 只记录稳定 typed lifecycle/capability code；不记录视觉 payload |
| renderer 失败 | 初始化、QML load、RHI、scenegraph、texture 或 frame lifecycle 失败时，revoke acceptance 并只停止 renderer-side envelope application、renderer-derived request、texture/QSG 等 renderer-owned 工作 | Python projection owner、Project/history/dirty/revision 不变；Preview decoder/playback、Export、audio device、media observation、export backend 与 output I/O 不受影响；无 QGraphics/`QQuickWidget` fallback | 对外只投影闭集 `renderer_unavailable` / `renderer_failed`；恢复只能重建同一 Qt Quick renderer，不传播 raw exception |
| 取消/关闭 | Esc、tab switch、modal/IME、stale、revoke、tab close 或 window close 先关闭 callback/proposal acceptance并取消 capture/binding，再释放 container、QML/QSG 与 `QQuickView` | 不提交 mutation；late frame/resource/proposal/release 丢弃；不复活 tab/runtime/command，不重复 commit/cancel | 取消不是 failure；关闭阶段不得记录 payload、媒体位置或原始异常 |
| 降级 | adapter 可报告 software RHI、reduced projection 或其他闭集 capability degradation，但仍只运行同一个 Accepted embedding | 只能保留语义正确且明确标记的可观察投影；不得静默删减 Product 结果、启用第二 renderer 或把降级写成目标性能达标 | 记录真实 capability/backend 的安全元数据；software/offscreen 证据不冒充产品性能 |
| 隐私 | 生产只向 QML/QSG 发送 opaque visual key、几何、token、短 label/status、selection/drag/viewport/resource visual | QML/QSG、日志与 artifact 均无媒体 path/URI/bytes、Project JSON、Core/Program object、EntityId 业务语义、history/dirty/revision、selection truth、callback 或 raw exception | 文件落点、异常链和 provider/OS 原文只留在既有 Diagnostics owner 并按其 redaction policy 处理 |

失败时不以 QGraphics fallback 恢复“绿色”；ADR-0006 要求首次正式发布前的开发期路线在 cutover 中删除旧路线，不保留双 owner、双 writer、fallback 或兼容字段。

## 7. 平台、RHI 与验证边界

Windows 是当前 Desktop 主验证平台。private spike 如采集量化结果，应声明 Python、PySide6、Qt、Windows、实际 Qt Quick graphics API/RHI backend、屏幕/DPI、窗口模式、样本数、cold/warm 口径、p50、p95、最长冻结和失败；这些只是所声明环境下的描述性技术观察，不构成固定设备、数值 SLA 或 Product 性能门。既有 comparator 中 `QQuickView` 与 `QQuickWidget` 的结果必须分别标识，不能合并成一个平均数；两个 embedding 只有在相同的 `QQuickWindow.afterSynchronizing` 与 `QQuickWindow.afterFrameEnd` 终点、以及逐样本完整生命周期顺序都成立时才允许比较。`009B` 后的 production consumer 验证只覆盖唯一 Accepted embedding，不再要求持续运行 `QQuickWidget` comparator；只有 Architecture/ADR replacement review 重开候选时才可新增比较证据。

本次 spike 的帧门是：Python 记录目标 projection 更新，然后等待该更新之后的 `QQuickWindow.afterSynchronizing`，再等待对应的 `QQuickWindow.afterFrameEnd` 生命周期确认。每个样本记录 target generation、sync confirmation、frame completion 和事件顺序，并且只接受 `projection_update < scenegraph_synchronization < afterFrameEnd`；不读取 QML 属性，不把属性同步回显或 generation label 当作已渲染证明。`processEvents()` 只用于驱动事件循环，不是计时终点；该证据也不宣称 OS compositor/vsync presentation latency。

“Qt Quick”是渲染框架选择，不是“固定 OpenGL”。RHI/backend 由 Qt/OS runtime 选择并被观测；没有对移动或 LoongArch 的产品支持承诺。offscreen、静态 `py_compile`、unit test 或 example 不能替代 Windows 真实窗口、截图、focus/DPI/resize/release 检查。

## 8. 分阶段接线与单 renderer cutover

1. 稳定地基：纯 projection、typed capability/result、renderer port 和 private spike；不切 Product owner/schema。
2. 消费者就绪：真实 Timeline consumer 能消费最终 snapshot/port；仍不切正式 product path，不保留兼容 adapter。
3. 原子接线：同一批接入全部 Timeline consumer，固定一个 Qt Quick embedding，删除旧 QGraphics renderer、旧 writer/reader/fallback 和相关测试 oracle；跑完整 pytest、round-trip、公共 API 与旧路线删除扫描。
4. 产品闭环：正式 `movix` 入口验证选中、拖动 proposal、zoom/scroll、DPI/focus、failure/cancel/recovery、save/reopen、Preview/Export 与 Diagnostics。

原 Goal 完成 renderer-family 设计和 private spike；`009B = Accepted` 进一步关闭 embedding 与 consumer-ready 设计门。该接受只授权第 2 步的任务规划，未授权第 2 步实现，也未授权第 3、4 步、实施任务发布或任何 cutover；这些是009B形成时的状态，当前 C4见§8.2。

### 8.1 C1-C4 consumer-ready 分段登记（`REVIEW-DESIGN-QTQUICK-TIMELINE-CONSUMER-READY-STAGING-010B = Accepted`）

本登记把已复审的 C1-C4 顺序写入 `009B` 的既有合同，不增加新的 Product 结果、owner、公开 API、持久 schema 或实现授权。C1-C3 是 additive 的 consumer-ready 批次：它们的唯一目标是让最终的私有 Qt adapter 直接消费既有 `_TimelineRenderProjectionOwner` immutable envelope；在010B形成时不得接入 `ProductShell` 或替换当时正式 QGraphics 路径。该 adapter 是最终 production consumer，测试或临时窗口只能验证它，不能成为其唯一 consumer；当前 C4切换与证据已由006D登记。

| 分段 | 唯一可验证结果 | 固定边界与下一门 |
| --- | --- | --- |
| C1 私有渲染叶子 | 在 `movix.ui.qt` 内形成唯一 Accepted embedding 的私有 `QQuickView + QWidget.createWindowContainer()` adapter 与 QML/QSG leaf，直接绘制既有 immutable envelope 的 opaque visual state | additive；不接 `ProductShell`，不发布 public API；C2 只能在该同一 adapter 上补 lifecycle/failure |
| C2 生命周期/失败 | 该同一 adapter 处理初始化、QML/RHI/scenegraph/frame failure、acceptance revoke、close/late-discard 与同 family rebuild，保持 §6 的失败、取消、降级和隐私矩阵 | additive；failure 只停止 renderer-owned work，绝不改 Project/history/dirty/revision 或独立 Preview/Export/media owner；C3 在同一 adapter 上补输入/viewport |
| C3 输入/viewport | adapter 在既有 acceptance gate 上完成 Widgets/QQuickWindow 坐标映射、pointer/capture、proposal 与 per-tab current-tab-gated viewport input，并直接消费 owner 更新后的 immutable envelope | additive；所有 edit intent、commit、cancel、rejection、selection 与合法性仍回到既有 Python owner；完成后才可请求 C4 integration worktree 门 |
| C4 单 renderer 原子切换 | 该登记形成时在独立 integration worktree 中将全部真实 Timeline consumer 原子切到该私有 adapter，并执行 §5.6.5 的 QGraphics/API/test/composition 旧路线删除 manifest | 该登记形成时同批删除旧 renderer、owner/wiring、公开导出、QGraphics QSS 与 renderer-specific oracle；当时 C4 工程收口还需通过下述命名的 viewport engineering evidence 子门。完整 Product 性能门另按下述 Product 性能阶段跟踪，不由本行或该子门关闭；当前 C4状态见§8.2 |

C1-C3 不得引入 QGraphics 或 `QQuickWidget` fallback、双 renderer、双 owner、feature flag、公开 compatibility API 或第二媒体 feed；不得由测试、spike 或临时窗口形成第二产品路径。C4 同样不得用这些机制暂时维持全仓绿色。

#### 8.1.1 `DOC-QTQUICK-TIMELINE-C4-VIEWPORT-PERFORMANCE-GATE-005B`（`VERIFIED` 历史登记；006A 已 supersede 当前 gate）

005B 的 consumer boundary、当前 tab 的私有 adapter、viewport correctness 与 C4 局部证据仍作为历史工程记录保留。006A `SUPERSEDE 005B` 的当前 C4 campaign gate，当前不再要求该 campaign，也不把旧的 Product 性能门、设备条件或统计条件作为 C4 完成条件。

该 docs-only 登记当时不删除现有 C4 probe/tooling；随后 006B 已完成专用 evidence 接线清理。该登记形成时 C4 仍为 `FRONTIER`，待最终复审后才能关闭；跨轨、track lock、snapping、marker、Source workflow、真实 filmstrip/waveform/decoder/cache 及完整 Product、C5、发布继续按各自 owner 保持 `DEFERRED`。

#### 8.1.2 `DOC-QTQUICK-TIMELINE-VIEWPORT-PERFORMANCE-POLICY-005C1`（`DECIDED` 历史登记；006A 已 supersede 当前 gate）

005C1 的 viewport identity、真实输入关联、current-tab acceptance、stale/revoke、隐私边界和唯一 production consumer 作为历史工程记录保留。006A `SUPERSEDE 005C1` 的当前 C4 campaign gate，删除固定设备、固定样本/轮次、fingerprint、artifact digest 和阈值对当前 C4 的约束；不再要求该 campaign。

现有 C4 probe、manifest、generator、validator 和相关测试已由 006B 清理；006D 只同步该已完成清理，不重复执行删除，也不把其历史规则写成当前 Product 或 C4 完成条件。单一 QQuickView/container、单 renderer、RHI 隔离、无 fallback、viewport/frame 正确性和全部 Project/history/dirty/revision 不变量继续由本 Architecture、ADR-0007 与相应 owner 保持。

#### 8.1.3 `DOC-QTQUICK-TIMELINE-VIEWPORT-EVIDENCE-CAPABILITY-FREEZE-C4-005E`（`DECIDED` 历史登记；006A 已 supersede 当前 gate）

005E、005E1 和 005E2 的 capability、lifecycle、viewport identity、stale/revoke、privacy 与单 owner 工程边界作为历史记录保留。006A `SUPERSEDE 005E/005E1/005E2` 的当前 C4 campaign gate，不再要求固定设备、fingerprint、样本/轮次、campaign digest、阶段统计或阈值；Timeline Product §7.2 仍独占 viewport 的用户可观察语义，Local Diagnostics §40 的 backend/device 仍只表示通用诊断事实。

现有 probe、validator、manifest、generator、artifact 及其测试已由 006B 清理；006D 只同步该已完成清理，不重复执行删除，也不把它们的历史规则写成当前 Product 或 C4 完成条件。任何未来技术观察必须沿唯一正常 `movix` composition、同一 private adapter、真实 Qt input 与对应 frame lifecycle 诚实记录，且不新增第二 composition、renderer、owner、feed、public API、CLI、环境变量、fallback、双 writer 或兼容字段。

**Capability 与环境观察。**`renderer_state`、`backend`、`device_state`、console、fixture 和 RHI 观察仍是技术事实，必须各自从真实 source 取得，不能互相推导、改名或用 fallback 补齐。它们可以用于诊断 renderer 是否处于 ready/degraded/unavailable，以及解释一次技术观察的环境；本 Architecture 不把它们组合成固定资格 oracle、fingerprint、digest、参考设备或 Product 性能门。

若未来需要技术证据，记录实际环境、fixture identity、canonical input、accepted envelope、`afterSynchronizing`/`afterFrameEnd` 生命周期、stale/revoke/close/failure 和失败原因；只保留必要的非敏感结果。`backend`/`device_state` 的隔离、QQuickView/container、单 renderer、RHI 隔离和无 fallback 路线继续有效，但任何统计仅是所声明环境下的描述性证据。

**Retired campaign implementation boundary.**旧 005E 系列的 operation protocol、continuous closure、artifact 字段和统计聚合不再是当前 Architecture 规则。后续若有独立技术观察，只能使用同一真实 Qt adapter 已接受的 input/envelope/frame lifecycle，并在记录中保留 stale、revoke、close、failure 和 resource 竞争的真实结果；不能将技术观察升级为 Product SLA 或 C4 完成门。

在006D之前 C4 仍为 `FRONTIER`，原因是最终复审尚未完成，而不是等待一项已撤销的性能 campaign。006B 已删除专用 probe/campaign tooling；该阶段仍保持单一 `QQuickView + QWidget.createWindowContainer()`、单 renderer、RHI 隔离、无 fallback、唯一 owner 和真实 viewport/frame/Project 正确性边界。

#### 8.1.4 `005H` 正式 Windows GUI evidence（`VERIFIED`）

本登记只记录已通过的正式入口人工观察，不新增 Product/Contract/ADR 决定、公开 API、Project/schema、第二 renderer、第二 owner、performance artifact 或新的产品路径。用户在正式 `movix` 入口、本地物理 Windows console、`3840x2160`、约 `200%` DPI、PySide6/Qt `6.11.1` 下，完成以下当前累计 GUI 清单且全部通过：启动单 renderer、viewport、Fit/rejection、DPI/resize/focus、双标签 revoke、Save/reopen、Preview/Export/Diagnostics。

Save 后的任务副本保持 `v0.4`、5 轨和 3 个 linked A/V composite；另一个对照副本未变化。console 无 traceback、fatal、卡死或重复窗口，最终进程退出。该证据未使用 Computer Use、自动输入、RDP、offscreen 或临时 GUI harness；未启动 performance campaign，也未生成正式 artifact。登记不包含用户名、C 盘绝对路径、临时目录随机 ID 或文件 hash；后续测试临时路径规则由 `b2159cb` 所属提交拥有，本登记不重复定义。

`005H` 只关闭当时累计 GUI evidence 项，并保持 `VERIFIED`。005H登记时 C4 总体仍为 `FRONTIER`，原因是最终复审尚未完成；006A 已撤销旧 R 档、固定数值响应和相关 campaign gate，不再等待或要求该 campaign。真实 media performance、C5、完整 Product 与发布继续为 `DEFERRED`；本证据不改变 §8.1.3 的 artifact、privacy、正确性或 stop-line 规则。当前 C4状态见§8.2。

### 8.2 `DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`（`VERIFIED`，2026-09-02）

`C5`、完整 Timeline/Product、完整 Diagnostics、真实 media performance 与发布继续保持 `DEFERRED`。

006B 清理与 006C 正式 Windows GUI/RHI evidence 已在当前 owner 收口。C4 唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`；旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 均不存在。`005H` 正式 Windows GUI evidence 保持 `VERIFIED`；006B 已删除 C4 专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。

006C 正式证据保持 `VERIFIED`：Normal run=`5ecb63214413409aa574ecd36682577e`，Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`。两次 run 均为 `embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期均为 `initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无 `typed_failure`。File/Debug 技术元数据一致，`run_id` 不同；`826dab3f...` 不属于最终配对。

`direct3d11` 与 `device_state=null` 只是本次技术观察，不是硬件承诺、性能 SLA 或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign 已撤销，不构成 C4 门。本 `VERIFIED` 仅表示 Qt Quick Timeline 单 renderer 原子切换、当前约定 GUI 范围、006B 清理和生产 RHI evidence 闭合；不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance 或发布完成。相关 Product 锚点为 `TE-REQ-025–030、041–045、049–051、056、076–086`、`TE-SC-003、007、008、014、015、019–024`，Diagnostics 设计锚点为 `RDI-REQ-080–090`、`RDI-SC-043–047`。

## 9. 替换条件与下一门

重新打开本文和 ADR-0007 的条件包括：

- 唯一 Accepted embedding `QQuickView + QWidget.createWindowContainer()` 无法在真实 Windows production consumer 中满足 owner、focus、DPI、resize、release、交互正确性或冻结上限；该失败不会自动启用 `QQuickWidget`；
- 实际 RHI/backend 依赖迫使 Core、Program、Project/history、selection、viewport 或 command 进入 QML/QSG；
- 需要第二 production renderer、QGraphics fallback、双 writer、兼容字段或非原子切换才能维持运行；
- 真实 Product/Contract 结果无法由 projection + 既有 owner 边界满足。

替换只能重新走 Architecture/ADR 决策门。不得把失败隐藏为 offscreen 通过，也不得未经新门授权接入正式 Timeline。
历史上先执行006S锁定的`IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T`，并已原子删除QGraphics正式
路径中的旧双可见member与分轨hit oracle；该局部Product projection当前为`VERIFIED`，其当前正式GUI矩阵已由用户确认通过，完整Product仍为
`DEFERRED`。`IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B`现为`VERIFIED`，只接入008A视觉到当前
诚实placeholder；`009B = Accepted` 已关闭真实 Timeline consumer-ready 的设计输入，但未完成实现。下一安全门只是在战略总对话中规划并复审 consumer-ready 任务；实现完成并通过 projection、focus/DPI/窗口矩阵和失败/取消/恢复门后，仍须由独立战略门决定是否授权单 renderer 原子 cutover。主界面参考视觉`008C`为`Accepted`，
历史实施顺序中，Timeline外围的008F曾排在共享Chrome、Project tabs、StatusBar、Program/Dock与AI shell视觉批次之后；这段顺序
不改变008B的owner或视觉契约。

## 10. PRIVATE_SPIKE-001 真实 Windows 证据

### 10.1 最新 artifact 状态

最新证据来源为 [all.json](../../tools/perf/timeline_qtquick_spike/artifacts/all.json)，对应的 per-mode JSON/PNG 为 [QQuickWidget JSON](../../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.json)、[QQuickWidget PNG](../../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.png)、[QQuickView container JSON](../../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.json) 和 [QQuickView container PNG](../../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.png)。最新 `all.json` 的 aggregate 状态为 `PRIVATE_SPIKE = VERIFIED`，`embedding_endpoint_match=true`，`embedding_performance_comparison_allowed=true`，`preferred_candidate=qquickview-container`。artifact 本身只记录 preferred candidate；`009B` 在保留其历史证据边界的前提下，将 `QQuickView + QWidget.createWindowContainer()` 接受为唯一 embedding 设计目标。该接受不是正式 Timeline 接线、production renderer、consumer-ready、Product 性能验收或 Product 结果等价证明；下述样本和分位数也只是该历史 spike 的描述性记录。

验证命令为：

```powershell
python tools/perf/timeline_qtquick_spike/main.py --mode all --iterations 32
```

共同运行环境和窗口证据（两种 embedding 的 JSON 相同）：Windows `Windows-11-10.0.26200-SP0`、Python `3.13.14`、PySide6/Qt `6.11.1`、`AMD64`、`P275MV` screen、screen geometry `[0, 0, 1920, 1080]`、logical DPI `[96.0, 96.0]`、physical DPI `[81.82550335570468, 81.8865671641791]`、device pixel ratio `2.0`、window size `[1000, 620]`、真实可见窗口和 native window handle。Qt runtime 与 renderer interface 均报告 `Direct3D11`；`qt_quick_backend_env` 与 `qsg_rhi_backend_env` 均为 `auto`，未设置 backend override。共同 lifecycle endpoint 为 `QQuickWindow.afterSynchronizing` -> `QQuickWindow.afterFrameEnd`，`process_events_is_measurement_endpoint=false`。

| embedding | frame samples | complete matches | lifecycle records | p50 ms | p95 ms | longest freeze ms | screenshot | release |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| `QQuickWidget` | `32/32` | `32` | 35 records; all event stage lists length `3`; invalid `0` | `17.42745` | `17.950004999999997` | `18.0649` | `1856x1000`, `sample_colors=10`, final generation `54` visible | passed; source cleared; wrappers alive `0` |
| `QQuickView + QWidget.createWindowContainer()` | `32/32` | `32` | 35 records; all event stage lists length `3`; invalid `0` | `16.6101` | `16.79973` | `17.231` | `1856x1000`, `sample_colors=10`, final generation `61` visible | passed; source cleared; wrappers alive `0` |

The JSON also records `cold_p50/warm_p50/resize_p50/resize_p95` as `17.80745/17.406399999999998/1.5698/15.516109999999998` ms for `QQuickWidget` and `16.1599/16.61815/17.059/17.067999999999998` ms for the native container. Synchronization/frame signal totals are `52/52` and `49/49`; these totals include runtime lifecycle signals and do not replace the per-sample three-stage gate. Both screenshot checks have `passed=true`, `frame_gate_match=true`, and `generation_visible_in_projection=true`; both release checks have `passed=true`, `window_visible_after_close=false`, `renderer_source_cleared=true`, and `renderer_wrappers_valid_after_deferred_delete=0`.

### 10.2 历史运行事实与覆盖关系

先前真实 Windows 会话中，native container 曾发生 DirectComposition/D3D11 swapchain 创建失败，截图为黑屏且最终 generation 不可见；当时 aggregate gate 未通过，性能字段被抑制。该黑屏是保留的历史运行事实，不被删除或改写；它已被后续真实 Windows rerun 的最新 `all.json` 覆盖为当前证据，当前两个 embedding 均通过 32/32、截图和 release gate。

### 10.3 当前边界与下一门

PRIVATE_SPIKE-001形成时，Widgets 壳、当时正式 QGraphics Timeline、Preview、全 QML 主壳和生产入口均未因该 spike 或 `009B` 设计接受而改变；全 QML 主壳与 Preview 的 Qt Quick 迁移保持 `DEFERRED`。该历史证据不修改 Product 需求，也不宣称当时已有 Qt Quick consumer-ready 或 Timeline Product 完成。当时 QGraphics 实现的正式`movix` GUI验收已由用户确认通过；`009B` 只允许后续规划 consumer-ready 任务，尚未发布实现任务。当前 C4已由006D完成唯一 Qt Quick production route的单 renderer 原子切换和旧路线清理；全量 Product、真实 media performance、C5与发布仍按各自 owner 延期。

## 11. 主轨道与磁性剪辑投影（`OPEN-085`）

主轨道与首版磁性剪辑不新增 renderer、第二投影 owner 或 Qt 侧领域算法：

- `TimelineViewModel.main_video_track_id` 由 `movix.app.TimelineEditCoordinator.build_view_model()` 从
  `Sequence.main_media_track_id` 传入；`_TimelineRenderProjection` 在 immutable `_TimelineRenderTrack` 上投影
  `is_main_track`，Qt adapter 只把它转成 QML 的 `isMainTrack` 布尔。
- 轨头 `MAIN` 标识只消费该投影；每条 MEDIA Track 的磁性按钮消费 adapter 的 session-only 逐轨状态（`magneticDisabledTracks` opaque 映射），SUBTITLE Track 不显示。没有显式覆盖时，adapter 从当前主轨身份投影默认值：主轨开启、副轨关闭，新建副轨同样关闭；显式开关覆盖按 Track ID 保留到标签关闭，Save/Reopen 回到默认。QML 不读取 Project、不判断主轨身份、不持久化状态。
- 主轨磁性拖入/换序、跨轨磁性 Move 与逐轨磁性插入的落点边界由 app `movix.app.magnetic` 唯一计算。adapter 通过
  `set_magnetic_snap(callback)` 调用该 app 回调（不是重新实现），拖入 ghost、拖动期几何与释放后的
  `EDIT_PLACE`/`plan_magnetic_move` 使用同一 app 规则；目标 MEDIA Track 磁性开启且非空时落点框吸附其最近边界，空轨落点保持精确 pointer 时间；手持 ghost 在时间 0 左边界内自由跟随指针。跨轨磁性 Move 复用同一 app 规则与唯一 drag binding：
  同一磁性轨内 Move 压缩源区间后按边界重插，任何开启磁性的源轨移出时闭合移走区间；目标尾部连续排列，关闭磁性的源轨保留原时间；ghost 与 release candidate 都由同一 `plan_magnetic_move` final-state 计划与 Core collision owner 求值，不使用 press-time 单空隙钳制，精确时间重叠时结构化拒绝；
  释放统一经 `plan_magnetic_move` 的 final-state batch 与既有 `MoveClipsEdit` 单事务提交，adapter
  不重算位移集合、不静默回退普通精确 move。
- 拖动期磁性插入预演：adapter 从同一个 app candidate 的 `MoveClipsEdit` 直接派生被推动 Clip 的 presentation-only content-space 偏移（`cardMovePreview`），不复制碰撞/边界/位移算法；leaf 让**真实卡片**用 160ms OutCubic 移动到最终位置并重排，不再叠加第二块半透明 overlay；被拖 selection 仍由跟随 pointer 的 ghost 表达。主轨拖离时只预演目标轨位移，不预演源主轨压缩（两阶段反馈例外）。ghost 与预演在 release 后与提交逐值一致；Esc/离开轨道/stale/失败清除全部预演且零副作用。
- 磁性 Delete/Trim 不在 adapter 生成第二算法：Delete 由 app `_timeline_edit_request` 构造
  `plan_magnetic_delete` 请求，端部 Trim 由 app drag binding 路由到既有 ripple 编辑。
- 所有边界仍使用精确 `Time`/`FrameRate`/`TimeRange`；cancelled/stale/切标签/renderer failure 清除 ghost 且零副作用。
- 自动证据见 `tests/ui/test_qt_main_track_magnetic_semantic.py` 与 `tests/app/test_magnetic_main_track.py`；
  正式 Windows 物理 GUI 验收 `DEFERRED`。

### 11.1 Track 视觉层级、显示顺序与卡片资源布局

- 每个 Track 的显示高度由纯 Python ViewModel/render projection 按 `TrackKind` 与内容推导，QML 不读取 Core、不自行扫描 Element：以调用方标准轨高（默认 64 logical px）为基准，主 MEDIA Track `+16`、含 Video Element 的副 MEDIA Track `+0`、audio-only 或空的副 MEDIA Track `-8`、SUBTITLE Track `-16`。基准 64 时得到 80/64/56/48。
- **显示顺序（2026-11-13；视频带内部顺序 2026-11-18 修正）**：同一 ViewModel 推导纵向显示顺序，自上而下为「含 Video Element 的副 MEDIA 轨 → 主 MEDIA 轨 → 不含 Video Element 的 MEDIA 轨（Project 顺序）→ GRAPHICS 轨（Project 顺序）→ CAPTION 轨（Project 顺序）」。主 MEDIA 轨位置由 `Sequence.main_media_track_id` 决定，不参与“上/下移动”。**视频带内部**按规范层序的逆序投影：`timeline.tracks` 索引升序逐层合成（最后一项在顶层），所以显示自上而下是视频副轨的 Core 索引降序，显示在上方的 lane 就是覆盖上方的层；音频、GRAPHICS 与 CAPTION 带内部仍是 Project 顺序，因此 graphics 叠放优先级与 Track reorder 仍可解释。这是展示层的 permutation：`timeline.tracks` 顺序、`track_id` 身份、`Project`/history/schema 均不变，不新增独立显示顺序或 z-index 字段；投影在不可变 `TrackView` 上同时输出显示位置 `index`、Core 位置 `persistent_index` 与 `lane_group`，轨头菜单的 reorder ordinal 也用 Core index 而不用显示序号。
- 推导结果同时驱动每轨 `y`、`content_height`、卡片几何、轨头、ghost、预演与命中区域，因此 Track 内容变化（例如 Detach 掉最后一个 Audio Element）导致层级变化时重新投影完整一致，不出现卡片与命中错位。不新增 Project/schema/history 字段。空 Media 轨的 `lane_group` 也是内容派生的：没有 Video Element 时属于音频带，放入 Video Clip 后下一帧投影就进入视频带，Clip 移除后又回到音频带；同一推导也拥有显示高度，因此卡片、命中与 ghost 始终跟随真实内容，不需要第二份“轨道类型”状态。
- 删除最后一个 Clip 时，接受后的 Project 已无当前 Clip：Router 归一化 selection 后，Card（连同其 filmstrip/waveform 图元）与空轨一起消失，Inspector 的对象上下文回到“未选择对象”，任何面板都不再持有已删除 Clip 的投影。
- 新建 Track 的 ghost 槽位按同一推导预测：底部空白画布创建的带 Video 的新 MEDIA 轨被追加到规范层序末尾，也就是最高视频层，因此出现在视频带最上方（投影的第一 lane）；audio-only 新轨出现在音频带末尾。提交后真实 envelope 才是真相。
- **视频带顶部新建带（2026-11-18，`TE-REQ-156`）**：同一 ViewModel 在视频带之上额外推导 `TimelineViewModel.new_track_band`（`NewTrackBandView`，固定 28 逻辑像素）。它不是 Track：没有 `track_id`、不进入 Project/schema/history，但拥有真实纵向空间，因此所有 lane 的 `y` 从 `ruler_height + band.height` 开始累加，`content_height`、卡片、轨头、命中、playhead 与滚动钳制自动一致，任何缩放下都在、滚到轨道栈顶部即可到达。空 `timeline.tracks` 时不预留该带（零轨首放仍按既有规则）。`_TimelineRenderProjection` 把它投到 snapshot 的 `new_track_band`（场景矩形），Qt 再转成 `projection.newTrackZone`：leaf 画背景条（悬停有效素材时以 `playhead` 高亮、拒绝时用 `error`）与固定 gutter 内的提示行。命中先于 lane 命中判定，ghost 落在新建 lane 真正会占用的槽位（轨道栈第一 lane，高度取 `_TimelineRenderProjection.track_height` 基线），不是指针 y；提交在同一批次里以 `AddTrackEdit` + `ReorderTrackEdit` 把新建 MEDIA 轨放到视频带内最高 Core 索引（也就是最高视频层），所以“显示在最上方”与“最后合成”来自同一个真实 Core 顺序，不存在视觉反转的第二套顺序，也不需要 Preview 或 Export 单独翻转层列表。
- 卡片资源布局：含 Video Element 且有 Audio Element 的卡保持上部约 65% filmstrip、下部 35% 音频区；video-only（含 video + subtitle）或 audio-only 卡使用整卡高度。投影在 immutable card 上输出 `has_audio`，QML 只据此选择区域，不扫描 Element。
- 波形幅度保持真实归一化 `min`/`max`，不做每 Clip 或每 lane 峰值归一化；满幅信号在垂直方向使用几乎全部 lane 高度（仅保留 1–2px 边界），低电平仍如实显示较低。规则由 [Timeline Waveform Sampling](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md) 拥有。

## 12. 复合 Clip / Element 的单卡投影与分离菜单（`OPEN-087`，技术契约已收口）

本节把 [Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 与 [Workspace Lifecycle §29](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 收口为 Timeline renderer 的投影、命中与菜单边界。状态：**单卡投影与分离菜单已收口；多音频波形布局的完整规则由 [Timeline Waveform Sampling §12](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md) 唯一拥有，本节只链接**。既有第 5 节投影合同、输入/viewport/资源边界与 [ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md) 的 owner 边界不变。

### 12.1 投影

- Timeline 上一张卡严格对应一个 Core `Clip`。投影为每个 Clip 输出一个不可变 envelope：`clip_id`、公共 `timeline_range`、名称、Track identity、`primary_element_id`、以及只读的 element 摘要列表（`element_id`、kind、`clip_range`、只读媒体/文本摘要）。摘要列表顺序等于 Core `elements` 顺序。
- 删除 `LINKED` composite 卡面语义与 “primary/companion 两成员” 投影；不再有 `linked` 标记、companion 隐藏成员、第二命中面或 `single`/`double` 波形成员推导。独立 Audio 与复合 Clip 内音频 Element 都从同一 element 摘要读取。
- QML 只消费 envelope，不拥有 Project、Clip、Element 或编辑真相，不重新排序元素、不推断层序、不计算碰撞或落轨。
- 卡片内容选择：`primary_element_id` 命中视频 Element 时使用其 filmstrip；命中音频 Element 时使用其 waveform；命中字幕 Element 时使用文字呈现。**不要求** 为纯音频/字幕 Clip 伪造视频缩略图（`TE-REQ-141`）。
- 多音频布局（含 Video Element 的卡上部 65% filmstrip / 底部 35% 音频区、audio-only 整卡、多 lane 叠加、固定卡高与紧凑概览）由 [Timeline Waveform Sampling §12](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md) 唯一拥有；本节不复制这些规则。

### 12.1.1 多音频波形分层

- 一个卡片可在固定音频区内按 `Clip.elements` 顺序携带多个独立 Audio Element lane；lane 只属于这一张卡，不成为第二命中面、独立选择/拖动实体或第二张可见卡。
- 投影为每张卡输出 `layout`（`full`/`band`）、`mode`（`detailed`/`compact`）、`lane_count` 与逐 sample 的 `lane_index`/`lane_count`；leaf 只消费这些值定位 lane，不重排元素、不计算媒体映射。
- Track/Card 高度不因 lane 数量变化；空间不足时 leaf 显示压缩 lane 概览与路数文本，不隐藏 lane、不伪造混合波形。

### 12.2 命中与输入

- 单一卡面命中区域即 Clip 容器；Element 不拥有独立命中区域、独立拖动把手或独立选择状态（`TE-REQ-139`）。
- Move/Trim/Blade/Slip/Slide/Delete 的 pointer intent 继续以 Clip 为对象；渲染层不把 Element 作为意图载荷，只有分离菜单携带 Element ID。
- 轨道纵向落点解析从 “兼容 Video/Audio 轨” 改为 “兼容 Media/Subtitle 轨”：以 Core Track kind 与目标 Clip 的元素构成判定，不允许渲染层按 y 坐标或相邻轨名推断。
- 既有 press-time correlation 冻结、revision/stale 逐值校验、Escape/切标签/renderer failure 零副作用与 transient overlay 规则全部保留。

### 12.3 分离菜单

- 右键菜单由渲染层从 envelope 生成意图，不在 QML 内直接修改 Project：单元素 Clip 不显示分离入口；多元素 Clip 显示 “分离 / Detach” 子菜单与 “全部分离 / Detach All”。
- 子项按 envelope 的 element 顺序列出，标签使用本地化的类型名 + 用户可区分的名称（同类重名追加稳定显示序号）；子项载荷是 Element ID，不是序号或 index。
- 点击子项发送 `EDIT_DETACH` intent 到唯一 Router；渲染层不计算新轨、不预览新轨位置以外的 Project 状态、不缓存将被分离的元素作为可写状态。
- 菜单打开期间收到新的 Project envelope 时，菜单必须按新 envelope 重建或关闭；不得用旧 envelope 的序号提交。
- 静态文案（“分离”“全部分离”、类型名、禁用原因）走既有 Qt i18n 路径；媒体名称与文本不翻译。

### 12.4 资源与生命周期

- filmstrip/waveform 的请求 identity 从 Clip 改为 Element（见 [Timeline Filmstrip Sampling §12](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Timeline Waveform Sampling §12](../media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)）；渲染层只按 element 摘要请求与接受样本。
- 分离后旧 Clip 不再存在，其迟到样本必须被丢弃且不得贴到任何结果 Element；同一 Element ID 在新 Clip 中继续有效时，若其 `source_range`/`clip_range`/`stream_id` 逐值未变，可继续复用已接受样本。
- Media/Subtitle 混排后轨道头投影只显示 `MEDIA`/`SUBTITLE` kind 与既有控制（main、lock、sync lock、mute/solo、target/patch）；`muted`/`soloed` 在 Subtitle 轨上不可编辑（Core/JSON 已拒绝 `true`）。

### 12.5 反向检查

- 投影与 QML 中不存在 `linked`/`companion`/`AVClipLink`/`Unlink` 路径、第二命中面或按元素独立拖动。
- 单元素 Clip 不产生分离菜单节点；多元素 Clip 产生且只产生一条 `EDIT_DETACH` intent。
- offscreen 回归继续只作为自动证据；可见窗口、真实鼠标/hover/焦点、DPI、RHI 与声音人工验收按 PRD §26.9 `TE-SC-056`–`TE-SC-062` 记录。

### 7.1 基线可复现的 `tests/ui` 失败登记（2026-09-19）

本登记只记录一次可复现的观测事实、命令与环境，**不断言根因**，也不把失败说成产品缺陷或已修复。

```text
branch/HEAD : integration/composite-clip-elements / d6e3f10（登记时该分支只新增了
              Core 私有 foundation 与文档，未修改任何 ui/app/editing/program 代码）
环境        : Windows、SSH 会话；Python 3.13；PySide6 6.11.1；QT_QPA_PLATFORM=offscreen
命令        : QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q --tb=no -rf \
                --basetemp=tests/.tmp/<task>/pytest
```

同一分支、同一命令的两次完整运行结果不同，说明该失败集合在本环境下不稳定：

| 运行 | 结果 |
| --- | --- |
| 第 1 次 | 18 failed / 1249 passed；成员包含 `test_qt_workspace_window.py::test_program_preview_stays_inside_its_pane_across_dock_states[1024-680]` |
| 第 2 次 | 17 failed / 1250 passed；上表成员不再失败，改为出现 blade/marker/refresh 用例 |

**两次都失败的稳定子集（9 项）**：

```text
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_trim_end_inward_is_one_transaction
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_trim_start_inward_keeps_source_mapping
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_trim_multi_step_hard_stop_then_recovers
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_linked_trim_keeps_one_card_link_and_common_range
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_trim_escape_cancel_and_undo_redo
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_trim_save_reopen_round_trip
tests/ui/test_qt_workspace_commands.py::test_real_qquick_clip_click_refreshes_timeline_tools_without_toolbar_focus
tests/ui/test_qt_workspace_commands.py::test_real_move_path_updates_qml_right_edge_and_natural_ticks
tests/ui/test_qt_workspace_window.py::test_timeline_viewport_effect_uses_exact_origin_after_current_switch
```

**只在第 2 次失败的可变子集（8 项）**：

```text
tests/ui/test_program_monitor_refresh.py::test_program_monitor_refresh_audio_only_real_edit_and_invariants
tests/ui/test_qt_sequence_marker_semantic.py::test_semantic_marker_add_select_move_recolor_delete
tests/ui/test_qt_sequence_marker_semantic.py::test_semantic_marker_drag_cancels_with_escape
tests/ui/test_qt_timeline_blade_semantic.py::test_blade_single_clip_click_splits_at_the_hit_frame
tests/ui/test_qt_timeline_blade_semantic.py::test_blade_click_normalizes_the_hit_position_to_the_nearest_edit_frame
tests/ui/test_qt_timeline_blade_semantic.py::test_blade_drag_cancels_the_razor_without_history
tests/ui/test_qt_timeline_blade_semantic.py::test_blade_does_not_split_the_playhead_or_duplicate_the_audio_card
tests/ui/test_qt_timeline_blade_semantic.py::test_blade_razor_matches_the_normalized_split_point
```

**基线复现证据（只覆盖下列 3 项）**：在 `tests/.tmp/<task>/baseline` 用 `git worktree add ... d6e3f10` 建立干净基线，并以 `PYTHONPATH=<worktree>/src` 运行（已确认 `movix.__file__` 落在 worktree），下列三项**同样失败**：

```text
tests/ui/test_qt_timeline_trim_semantic.py::test_semantic_trim_end_inward_is_one_transaction
tests/ui/test_qt_workspace_commands.py::test_real_qquick_clip_click_refreshes_timeline_tools_without_toolbar_focus
tests/ui/test_qt_workspace_window.py::test_timeline_viewport_effect_uses_exact_origin_after_current_switch
```

因此只有这 3 项可以称为“在干净基线上可复现”，且它们同时属于上表的稳定子集。**不得**把该结论推广到其余 14–15 项：它们只登记为“本机在该次运行中失败”，未做基线对照，既不能称为基线可复现，也不能称为本分支引入的回归。三项的 `_composite_clip` / `ElementKind` 零引用事实只用于说明本分支未引入这些失败，不构成根因结论。

**已观察到的断言形态**：多项失败落在 `_TimelineViewportPayload.horizontal_scale` 一类由真实控件几何决定的值上（例如 `251/6250` 与期望 `6/5`），不是领域逻辑断言。部分用例单独重跑会通过、部分仍失败。

**对验收的影响**：本环境下 `tests/ui` **不是全绿**。上表两次完整运行的原始结果（18 failed / 1249 passed、17 failed / 1250 passed）必须如实引用；**排除或忽略失败后的运行不得称为“完整 pytest 通过”或“全量通过”**。这些失败不阻塞 owner 边界独立、无 Qt 依赖的实现与验证，也不构成关闭 Timeline/Workspace 正式 GUI 门的证据。正式可见窗口、物理鼠标/hover/焦点、DPI、RHI/backend/device 与声音的人工验收仍按 Product 要求保持 `DEFERRED`。本登记不把任何一项称为“环境缺陷”“SSH 根因”或“已解决”，也不在缺少证据时重新跑整套 UI；应在相关 consumer 接线后按影响范围重新验证并更新本表。

### 12.6 Source patch AUDIO 多选控件（Q1-A，2026-09-19）

用户已确认 **Q1-A**：复用现有 Source patch 区的 AUDIO 流选择器，改为多选；**不新增**“附加音频流”面板、对话框或第二份选择状态。精确时间换算与拒绝边界由 [Workspace Lifecycle §29.8](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 拥有。

- **候选**：当前 Asset 的已确认音频流（`confirmed_stream_ids` 中的 Audio 流），按 Asset 的 Stream 物理顺序排列。
- **默认**：与今天逐值相同（无歧义时即那一条；有歧义时仍要求显式选择，不猜测）。
- **选中集合语义**：有序，按稳定候选流顺序排列，**不按点击先后排序**；`AUDIO` patch 关闭时解析为空集合并且不放置任何音频 Element。
- **呈现**：选择器必须显示已选数量，并让每条流可辨认（技术标识/流序号等用户数据不翻译）。
- **两个状态必须分离**：`参与放置的选中集合` 与 `当前查看/编辑 In/Out 的那一条流` 是两个独立状态；切换查看对象**不得**丢失或改写选中集合，也不得把选中集合收敛为单选。
- **逐流 In/Out**：每条选中流使用其在 `SourceRangeLibrary` 中自己的 In/Out；UI 只指向该既有 owner，不建立第二份范围缓存。
- **投影而不是真相**：选择器状态是 per-tab session state（与既有 patch/target 同类），不进入 Project、history、dirty 或 revision；Timeline 仍是单卡，不因选中多条音频流而变成多卡或多命中面。
- **不在本轮扩展**：多音频的逐流独立落轨、逐流独立轨道音量/声道路由、以及“先 Detach 才能编辑元素属性”要求均不引入。
- **控件形态（已选定，已接正式面板）**：`movix.ui.qt._source_audio_selection.SourceAudioSelectionControl` 用标准 `QComboBox`（viewed stream）+ 逐流 checkable `QPushButton`（放置集合）+ 已选数量 `QLabel`。“切换查看流”与“修改放置集合”是两个独立 intent（`set_viewed_audio_stream` / `set_audio_stream_selected`），查看不修改放置默认 stream，也不得把集合收敛为单选。控件已接入正式 `SourceMonitorPanel`，旧标量单选 combo 已删除；不新增 feature flag、兼容模式或第二套面板。查看流 → 实际 Source 编辑目标的运行时重定向（复用既有 coordinator/`SourceRangeSession`，不改参与放置集合）已接入。完整“用户选择查看流 → 设置 In/Out → 多音频放置”语义证据见 `tests/ui/test_qt_source_composite_creation_semantic.py`。
- **`QComboBox` 弹层驱动的 access violation（已登记，限定结论）**：环境为 `QT_QPA_PLATFORM=offscreen`、Windows、Python 3.13 + PySide6；已复现的具体控件是 checkable `QComboBox`，具体事件路径是向 `combo.view()`（弹层 view）发送 QTest 鼠标/键盘事件（`QTest.mouseClick(view.viewport(), …)` / `QTest.keyClick(view, …)`），表现为 access violation（进程崩溃，非断言失败）。结论**仅**限定为“该具体控件 + 该具体事件路径在当前 offscreen 环境下不可驱动”，**不**推广为“整个平台都不能驱动 combo 弹层”，也不推广为“offscreen 不可用”或“控件在真实平台不可用”。本次选用无弹层组合只是规避该已复现路径，未使用直接设值或测试后门。

当前 Move 与 Media Drop 的边界及尾部排列由 `movix.app.magnetic` 共用；adapter 经 app callback 消费 `plan_magnetic_insert` 的纯 MoveClipEdit 投影，Media Drop 与既有 Clip Move 均为轨道局部拖动，不使用显式 Source Insert 的跨轨 sync policy。
