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
- `QQuickView + QWidget.createWindowContainer()`：作为 native `QQuickWindow` 嵌入候选，重点测 native child window、focus、DPI、resize、freeze 和 release；最新 spike 仅将其标记为 preferred candidate / PROPOSAL。
- Qt Quick 全壳/QML application：拒绝。它扩大 QML owner 面，违反 Widgets shell、Workspace composition 和普通控件边界。

本 ADR 选择 Qt Quick **renderer family**，并把两个 embedding 实现留给 private spike 做证据比较；最新 artifact 的 `preferred_candidate` 只能作为 PROPOSAL，不能视为 Accepted embedding 或 production renderer。spike 只能推荐一个最终 embedding，不在本 ADR 之外生成第二产品路径。若两个候选都不满足门槛，状态回到 Architecture/ADR replacement review，不增加 QGraphics fallback。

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

本 ADR 的设计门已关闭；`DOCUMENT_CLOSEOUT` 只验证文档一致性。`AUDIO_PRODUCT_SMOKE` 的正式入口证据仍受 Windows Computer Use native pipe 阻塞，不能由本 ADR 或 offscreen 证据替代。最新真实 Windows artifact 已将当前状态收口为 `PRIVATE_SPIKE = VERIFIED`：两个 embedding 共享同一 synchronization/frame lifecycle 终点，各自 32/32 sample、截图和 release gate 均通过。该状态不等于 consumer-ready、正式 Timeline 接线或 Product 验收。

## Private Spike Result

最新证据来源为 [all.json](../../tools/perf/timeline_qtquick_spike/artifacts/all.json)，per-mode artifact 为 [QQuickWidget JSON](../../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.json)、[QQuickWidget PNG](../../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.png)、[QQuickView container JSON](../../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.json) 和 [QQuickView container PNG](../../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.png)。运行命令为：

```powershell
python tools/perf/timeline_qtquick_spike/main.py --mode all --iterations 32
```

共同环境为 Windows `Windows-11-10.0.26200-SP0`、Python `3.13.14`、PySide6/Qt `6.11.1`、`AMD64`、`P275MV` screen、screen geometry `[0, 0, 1920, 1080]`、logical DPI `[96.0, 96.0]`、physical DPI `[81.82550335570468, 81.8865671641791]`、device pixel ratio `2.0`、window size `[1000, 620]`、真实可见窗口和 native window handle。Qt runtime 与 renderer interface 均为 `Direct3D11`；`qt_quick_backend_env` 和 `qsg_rhi_backend_env` 均为 `auto`。共同帧终点为 `QQuickWindow.afterSynchronizing` -> `QQuickWindow.afterFrameEnd`，`process_events_is_measurement_endpoint=false`，QML 没有回读属性或 generation echo 证明。

| embedding | frame samples | complete matches | lifecycle records | p50 ms | p95 ms | longest freeze ms | screenshot | release |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| `QQuickWidget` | `32/32` | `32` | 35 records; all event stage lists length `3`; invalid `0` | `17.42745` | `17.950004999999997` | `18.0649` | `1856x1000`, `sample_colors=10`, final generation `54` visible | passed; source cleared; wrappers alive `0` |
| `QQuickView + QWidget.createWindowContainer()` | `32/32` | `32` | 35 records; all event stage lists length `3`; invalid `0` | `16.6101` | `16.79973` | `17.231` | `1856x1000`, `sample_colors=10`, final generation `61` visible | passed; source cleared; wrappers alive `0` |

The JSON also records `cold_p50/warm_p50/resize_p50/resize_p95` as `17.80745/17.406399999999998/1.5698/15.516109999999998` ms for `QQuickWidget` and `16.1599/16.61815/17.059/17.067999999999998` ms for the native container. Synchronization/frame signal totals are `52/52` and `49/49`; per-sample lifecycle remains exactly three stages. Both screenshot checks have `passed=true`, `frame_gate_match=true`, and `generation_visible_in_projection=true`; both release checks have `passed=true`, `window_visible_after_close=false`, `renderer_source_cleared=true`, and `renderer_wrappers_valid_after_deferred_delete=0`.

An earlier real Windows run did encounter a DirectComposition/D3D11 swapchain creation failure for the native container, with a black screenshot and no visible final generation. That remains a historical run fact and is not deleted; the latest real Windows rerun supersedes it as the current artifact evidence and now records both embeddings as passing. `QQuickView + QWidget.createWindowContainer()` remains preferred candidate / PROPOSAL only; it is not Accepted, not a formal embedding, and not a production renderer.

Widgets shell and the current formal QGraphics Timeline remain unchanged. Full QML shell and Preview Qt Quick migration remain `DEFERRED`. 正式接线仍需 real Timeline consumer-ready review, single-renderer atomic cutover, old-route deletion, full pytest, Project/API/dependency gates, and formal `movix` GUI acceptance. Until those gates close, this ADR does not authorize a Qt Quick consumer, formal Timeline migration, or production renderer.
