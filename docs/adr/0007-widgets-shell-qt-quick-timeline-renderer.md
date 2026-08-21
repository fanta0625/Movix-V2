# ADR-0007: Widgets Shell with a Qt Quick Timeline Leaf Renderer

- 状态：**Accepted（设计决策；不代表正式 Timeline 实现或 Product 验收）**
- 日期：2026-08-21
- 决策门：`INTEGRATE-TIMELINE-QTQUICK-GOAL-001 / QTQUICK_DECISION`
- 相关：[Desktop UI Foundation](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)、[Timeline Rendering Architecture](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[Workspace Composition](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)、[ADR-0003](0003-workspace-per-tab-session-and-composition-ownership.md)、[ADR-0005](0005-spectrum-visual-and-fluent-window-behavior-authority.md)、[ADR-0006](0006-pre-release-breaking-cutover-compatibility-policy.md)

## Context

Desktop UI Foundation 原先规定全局“No QML”，而当前正式 Timeline 是 Qt/QGraphics View 路线。Timeline 的 visual projection、zoom/scroll、hit test 和交互响应需要评估 Qt Quick 在真实 Windows 窗口、DPI、focus、resize、RHI 和释放路径上的可行性。用户已选择保留 Widgets 壳，并把 Qt Quick 限定为 Timeline 叶子；本决定不能把 QML/QSG 变成 Core、Program、Project/history、selection、viewport 或 command 的新 owner。

Product 要求技术中立，ADR-0003/0005 已固定 Qt composition 与视觉/Window Chrome owner，ADR-0006 禁止首次正式发布前为开发期路线保留双路线、fallback 或兼容字段。本 ADR 因此只关闭设计方向，不授权正式 Timeline migration。

## Decision

### 1. Widgets 壳与单一 Qt Quick 叶子

保留现有 Qt Widgets `QApplication`、`QMainWindow`、Workspace/per-tab composition、普通控件、Theme、命令入口和生命周期。Timeline 的候选 renderer 只能作为一个 Qt Quick leaf；正式接线时只能存在一个 production renderer，不能与 QGraphics 双跑或以 QGraphics fallback 兜底。

Qt Quick/QML/QSG 只接收 Qt-independent ViewModel/adapter 生成的 immutable pure render snapshot。Core/Program/Project JSON/editing history/dirty/revision/selection/viewport/command/Router/continuation 不进入 QML/QSG，也不由 renderer 复制或拥有。pointer/hover/hit/drag proposal/keyboard focus 在 adapter 和既有 intent/command owner 处理，QML 只绘制。

### 2. RHI 与平台边界

Qt Quick 通过 Qt RHI/scenegraph 抽象运行。实现和 spike 必须记录真实 graphics API/backend，但不固定 OpenGL，不把 Direct3D、Vulkan、Metal 或 software backend 写成稳定产品承诺。Windows 是当前 Desktop 真实验证主门；本 ADR 不建立移动、LoongArch 或国产 OS 承诺。

### 3. 候选与选择规则

- 现有 QGraphicsView：保留为当前正式产品事实；不作为新的 Qt Quick fallback，也不与候选双跑。
- `QQuickWidget`：作为 Widgets 嵌入候选，重点测 scenegraph/QWidget 交互、focus、DPI、resize、freeze 和 release。
- `QQuickView + QWidget.createWindowContainer()`：作为 native `QQuickWindow` 嵌入候选，重点测 native child window、focus、DPI、resize、freeze 和 release。
- Qt Quick 全壳/QML application：拒绝。它扩大 QML owner 面，违反 Widgets shell、Workspace composition 和普通控件边界。

本 ADR 选择 Qt Quick **renderer family**，并把两个 embedding 实现留给 private spike 做证据比较；spike 只能推荐一个最终 embedding，不在本 ADR 之外生成第二产品路径。若两个候选都不满足门槛，状态回到 Architecture/ADR replacement review，不增加 QGraphics fallback。

### 4. 生命周期与失败处理

正常、失败、取消、降级和隐私行为矩阵以 [Timeline Rendering Architecture §6](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 为准。关键不变量是：renderer failure boundary 只停止 renderer-owned projection updates、renderer-derived requests、texture 与 QSG 资源；独立 consumer owner 继续管理 Preview decoder/playback、Export、audio device、export backend 与 output I/O；取消释放并 revoke callback；degraded 明确是能力状态而非性能达标；任何状态不改 Project/history/dirty/revision、不泄露媒体/path/raw exception。

## Rejected Alternatives

| 方案 | 拒绝理由 |
| --- | --- |
| 全部保留 QGraphics 并停止评估 | 不能回答 Qt Quick 叶子在真实窗口/RHI/DPI/focus/resize/release 下的路线问题；且不符合已选 Qt Quick 方向 |
| Qt Quick 全应用/QML 壳 | 违反 Foundation、Workspace 和 ADR-0003/0005 的 composition/owner 边界，扩大迁移 blast radius |
| 两个 renderer 同时运行或按异常 fallback | 形成双 owner/双 writer/双路线，制造不一致和隐性兼容义务，违反 ADR-0006 |
| 固定 OpenGL 或为移动/LoongArch预先承诺 | 把 runtime backend/未来平台决定错误提升为稳定产品契约，且没有真实证据 |
| 把媒体 waveform/filmstrip 直接塞入 QML | 越过 media/Program/Project 边界，将数据、缓存或 I/O 真相移入 renderer |

## Consequences

正面结果：Widgets 壳、现有 app composition 和领域 owner 保持稳定；Qt Quick 只能通过纯 projection 评估 Timeline 叶子；RHI/backend、真实窗口和释放风险可以在私有 spike 中量化。

代价：需要维护一个 private spike 和两个 embedding 的独立证据；正式接线前仍必须完成 consumer-ready、单 renderer atomic cutover、旧路线删除、全量测试和正式 `movix` 人工验收。Spike 的 synthetic projection 不能证明真实 filmstrip/waveform 吞吐。

## Cutover and Replacement Conditions

正式 cutover 必须满足：

1. Windows 真实窗口证实固定 projection 的 zoom/scroll、hit test、hover、drag proposal、keyboard focus、DPI、resize、release 与冻结数据；
2. 只选择一个 embedding，并记录 Qt/PySide、真实 RHI/backend、samples、p50/p95、最长冻结和失败；
3. 全部真实 Timeline consumer 在同一批接入，旧 QGraphics renderer、旧 owner/reader/writer/fallback 和旧测试 oracle 同批删除；
4. 既有 selection/viewport/command/history/Project/Preview/Export/Diagnostics 不变量、公共 API、Project round-trip 和完整 pytest 门通过；
5. 正式 `movix` 入口完成针对性 Windows smoke，且不把 offscreen/unit/example 当作替代。

若出现 owner 逆转、必须引入 fallback/双路线、真实窗口交互或 release 反复失败、RHI 依赖无法隔离，或 Product/Contract 结果无法由 pure projection 满足，则替换本文和 Architecture，而不是偷偷接入旧路线或保留兼容层。

## Verification Status

本 ADR 的设计门已关闭；`DOCUMENT_CLOSEOUT` 只验证文档一致性。`AUDIO_PRODUCT_SMOKE` 的正式入口证据仍受 Windows Computer Use native pipe 阻塞，不能由本 ADR 或 offscreen 证据替代。当前 `PRIVATE_SPIKE = BLOCKED`：两个 embedding 都有共同的 synchronization/frame lifecycle 与 32/32 sample records，但 native container 在当前 Windows 会话的 DirectComposition/D3D11 swapchain 失败，真实截图为黑屏，不能完成两张截图 gate。

## Private Spike Result

2026-08-21 的 Windows private spike 在 PySide6/Qt `6.11.1`、实际 `Direct3D11` RHI、`WinDisc` screen、logical DPI `96`、device pixel ratio `1.0` 下运行。`QQuickWidget` 与 `QQuickView + createWindowContainer` 各执行 `32` 个 frame sample；每个 sample 都记录 target generation、`QQuickWindow.afterSynchronizing`、`QQuickWindow.afterFrameEnd` 和严格的 `projection_update < scenegraph_synchronization < afterFrameEnd` 顺序。QML 没有同步回显属性，Python 也不在 `afterFrameEnd` 读取 projection generation；`processEvents()` 只驱动事件循环。

两边 frame lifecycle 都达到 32/32，四轨多 item hit identity、hover、drag proposal、keyboard focus、DPI、resize 和 deferred-delete release 通过；`QQuickWidget` 截图非空且最终 target generation 可见。native container 的 DirectComposition/D3D11 swapchain 在当前会话创建失败，截图为单色黑屏，因此 aggregate `PRIVATE_SPIKE = BLOCKED`，`all.json` 的性能比较为 false、preferred candidate 为 null，p50/p95 字段被抑制。不要用该 partial evidence 推断 embedding 优劣；后续 consumer-ready 必须在可见 native child composition 的真实 Windows 会话重跑。renderer failure 只停止 renderer-owned projection updates、renderer-derived requests、texture 与 QSG 资源；独立 Preview decoder/playback、Export、audio device、export backend 与 output I/O 不受其生命周期控制。
