# ADR-0007: Widgets Shell with a Qt Quick Timeline Leaf Renderer

- 状态：**Accepted（设计决策）；`IMPL-QTQUICK-TIMELINE-SINGLE-RENDERER-C4 = VERIFIED`（`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`当前实现与证据收口）**。不代表完整 Timeline Product、完整 Diagnostics、真实 media performance 或发布完成。
- 日期：2026-08-21；embedding 与 consumer-ready 设计门于 2026-08-28 接受
- 决策门：`INTEGRATE-TIMELINE-QTQUICK-GOAL-001 / QTQUICK_DECISION`
- 正式复审：`REVIEW-DESIGN-QTQUICK-TIMELINE-CUTOVER-READINESS-009B = Accepted`；009B形成时只授权后续 consumer-ready 任务规划，未实现、未 consumer-ready、未 cutover、未证明 Qt Quick 产品结果等价，也未发布实现任务；当前 C4状态由006D登记
- 相关：[Desktop UI Foundation](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)、[Timeline Rendering Architecture](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)、[Workspace Composition](../architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)、[ADR-0003](0003-workspace-per-tab-session-and-composition-ownership.md)、[ADR-0005](0005-spectrum-visual-and-fluent-window-behavior-authority.md)、[ADR-0006](0006-pre-release-breaking-cutover-compatibility-policy.md)

## Context

Desktop UI Foundation 原先规定全局“No QML”，而009B形成时正式 Timeline 是 Qt/QGraphics View 路线。Timeline 的 visual projection、zoom/scroll、hit test 和交互响应需要评估 Qt Quick 在真实 Windows 窗口、DPI、focus、resize、RHI 和释放路径上的可行性。用户已选择保留 Widgets 壳，并把 Qt Quick 限定为 Timeline 叶子；本决定不能把 QML/QSG 变成 Core、Program、Project/history、selection、viewport 或 command 的新 owner。当前单 renderer production route及证据不改变这些 owner。

Product 要求技术中立，ADR-0003/0005 已固定 Qt composition 与视觉/Window Chrome owner，ADR-0006 禁止首次正式发布前为开发期路线保留双路线、fallback 或兼容字段。本 ADR 因此只关闭设计方向，不授权正式 Timeline migration。

## Decision

### 1. Widgets 壳与单一 Qt Quick 叶子

保留现有 Qt Widgets `QApplication`、`QMainWindow`、Workspace/per-tab composition、普通控件、Theme、命令入口和生命周期。Timeline 的候选 renderer 只能作为一个 Qt Quick leaf；正式接线时只能存在一个 production renderer，不能与 QGraphics 双跑或以 QGraphics fallback 兜底。

Qt Quick/QML/QSG 只接收 Qt-independent ViewModel/adapter 生成的 immutable pure render snapshot。Core/Program/Project JSON/editing history/dirty/revision/selection/viewport/command/Router/continuation 不进入 QML/QSG，也不由 renderer 复制或拥有。pointer/hover/hit/drag proposal/keyboard focus 在 adapter 和既有 intent/command owner 处理，QML 只绘制。

### 2. RHI 与平台边界

Qt Quick 通过 Qt RHI/scenegraph 抽象运行。实现和 spike 必须记录真实 graphics API/backend，但不固定 OpenGL，不把 Direct3D、Vulkan、Metal 或 software backend 写成稳定产品承诺。Windows 是当前 Desktop 真实验证主门；本 ADR 不建立移动、LoongArch 或国产 OS 承诺。

### 3. embedding 选择

- 现有 QGraphicsView：保留为009B形成时的正式产品事实；不作为新的 Qt Quick fallback，也不与候选双跑。
- `QQuickWidget`：已完成 Widgets embedding comparator；拒绝作为 production embedding、fallback、feature flag 或第二产品路径。
- `QQuickView + QWidget.createWindowContainer()`：`009B` 选择为唯一 Accepted embedding 设计目标。它保持 native `QQuickWindow` 生命周期/RHI 边界清晰，且历史同终点 spike 的 p50、p95 与 longest freeze 低于 comparator；native child window、focus、DPI、resize、teardown、历史 D3D11 黑屏和较高 resize 样本继续作为形成时的实施验证风险，006D已登记当前证据闭合。
- Qt Quick 全壳/QML application：拒绝。它扩大 QML owner 面，违反 Widgets shell、Workspace composition 和普通控件边界。

本 ADR 选择 Qt Quick **renderer family**，`009B` 在 private spike comparator 已完成后进一步选择 `QQuickView + QWidget.createWindowContainer()`。artifact 的 `preferred_candidate` 本身仍只是当时的历史 PROPOSAL；正式 embedding 接受来自本 ADR 与 [Timeline Rendering Architecture §5.6](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 的 `009B` 登记。009B形成时该选择不是 production renderer、consumer-ready、cutover 或 Product 验收；006D已登记当前 production renderer与切换证据。若唯一选择无法满足后续替换条件，状态回到 Architecture/ADR replacement review；不得自动启用 `QQuickWidget` 或 QGraphics fallback。

### 4. 生命周期与失败处理

consumer-ready 输入/输出、生命周期、保留矩阵、延期范围与原子删除 manifest 以 [Timeline Rendering Architecture §5.6](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 为准；正常、失败、取消、降级和隐私行为矩阵以该文 §6 为准。关键不变量是：renderer failure boundary 只停止 renderer-owned projection updates、renderer-derived requests、texture 与 QSG 资源；独立 consumer owner 继续管理 Preview decoder/playback、Export、audio device、media observation、export backend 与 output I/O；tab/window close 先 revoke acceptance 再释放 container/QML/QSG；恢复只重建同一 Qt Quick renderer；任何状态不改 Project/history/dirty/revision、不泄露媒体 path、Project JSON 或 raw exception。

## Rejected Alternatives

| 方案 | 拒绝理由 |
| --- | --- |
| 全部保留 QGraphics 并停止评估 | 不能回答 Qt Quick 叶子在真实窗口/RHI/DPI/focus/resize/release 下的路线问题；且不符合已选 Qt Quick 方向 |
| Qt Quick 全应用/QML 壳 | 违反 Foundation、Workspace 和 ADR-0003/0005 的 composition/owner 边界，扩大迁移 blast radius |
| `QQuickWidget` production embedding | comparator 虽通过既有 spike，但会形成第二可选生产路径；`009B` 已选择 native `QQuickWindow` 边界，不保留 fallback 或 feature flag |
| 两个 renderer 同时运行或按异常 fallback | 形成双 owner/双 writer/双路线，制造不一致和隐性兼容义务，违反 ADR-0006 |
| 固定 OpenGL 或为移动/LoongArch预先承诺 | 把 runtime backend/未来平台决定错误提升为稳定产品契约，且没有真实证据 |
| 把媒体 waveform/filmstrip 直接塞入 QML | 越过 media/Program/Project 边界，将数据、缓存或 I/O 真相移入 renderer |

## Consequences

正面结果：Widgets 壳、现有 app composition 和领域 owner 保持稳定；Qt Quick 只能通过纯 projection 消费 Timeline 视觉；唯一 native `QQuickWindow` embedding 清除了 production 候选歧义，RHI/backend、真实窗口和释放风险仍可按同一边界验证。006D已登记单 renderer 原子切换闭合。

代价：native child window 的 focus、DPI、resize 和 teardown 必须在真实 production consumer 中处理；这些是009B形成时的待完成门，当前由006D登记约定 GUI范围与生产 RHI evidence已闭合。既有 comparator artifact 保留为历史证据，但不形成持续支持矩阵；synthetic projection 不能证明真实 filmstrip/waveform 吞吐。

## Cutover and Replacement Conditions

009B形成时正式 cutover 必须满足：

1. Windows 真实窗口证实固定 projection 的 zoom/scroll、hit test、hover、drag proposal、keyboard focus、DPI、resize、release 与冻结数据；
2. 只实现 `QQuickView + QWidget.createWindowContainer()`；如记录 Qt/PySide、真实 RHI/backend、samples、p50/p95、最长冻结和失败，只作为所声明环境下的描述性技术观察，不形成固定设备、固定阈值、性能 SLA或 campaign 门；
3. 009B形成时全部真实 Timeline consumer 在同一批接入，并按 Architecture §5.6.5 将 `TimelineScene`、`TimelineView`、QGraphics items/QPainter hit/paint、ProductShell 旧 wiring、QGraphics QSS、两项公开导出与旧 renderer oracle 同批删除；006D登记该旧路线已不存在；
4. 既有 selection/viewport/command/history/Project/Preview/Export/Diagnostics 不变量、公共 API、Project round-trip 和完整 pytest 门通过；
5. 正式 `movix` 入口完成针对性 Windows smoke，且不把 offscreen/unit/example 当作替代。

若出现 owner 逆转、必须引入 fallback/双路线、真实窗口交互或 release 反复失败、RHI 依赖无法隔离，或 Product/Contract 结果无法由 pure projection 满足，则替换本文和 Architecture，而不是偷偷接入旧路线或保留兼容层。

## Verification Status

本 ADR 的 renderer-family 设计门与 `009B` embedding/consumer-ready 设计门均已关闭；本次只同步文档，没有重跑 spike、pytest 或 GUI。当前 C4 `VERIFIED`：唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`，旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 均不存在；`005H` 正式 Windows GUI evidence保持`VERIFIED`，`006B`已删除 C4专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。`006C` Normal run=`5ecb63214413409aa574ecd36682577e`、Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`，两次均为`embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期为`initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无`typed_failure`；File/Debug技术元数据一致、`run_id`不同，`826dab3f...`不属于最终配对。`direct3d11`与`device_state=null`只是本次技术观察，不是硬件承诺、性能 SLA或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign已撤销。本状态仅表示单 renderer 原子切换、当前约定 GUI范围、清理和生产 RHI evidence闭合，不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance或发布完成。

`C5`、完整 Timeline/Product、完整 Diagnostics、真实 media performance 与发布继续保持 `DEFERRED`。

## Private Spike Result（PRIVATE_SPIKE-001历史证据）

PRIVATE_SPIKE-001形成时的证据来源为 [all.json](../../tools/perf/timeline_qtquick_spike/artifacts/all.json)，per-mode artifact 为 [QQuickWidget JSON](../../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.json)、[QQuickWidget PNG](../../tools/perf/timeline_qtquick_spike/artifacts/qquickwidget.png)、[QQuickView container JSON](../../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.json) 和 [QQuickView container PNG](../../tools/perf/timeline_qtquick_spike/artifacts/qquickview-container.png)。运行命令为：

```powershell
python tools/perf/timeline_qtquick_spike/main.py --mode all --iterations 32
```

共同环境为 Windows `Windows-11-10.0.26200-SP0`、Python `3.13.14`、PySide6/Qt `6.11.1`、`AMD64`、`P275MV` screen、screen geometry `[0, 0, 1920, 1080]`、logical DPI `[96.0, 96.0]`、physical DPI `[81.82550335570468, 81.8865671641791]`、device pixel ratio `2.0`、window size `[1000, 620]`、真实可见窗口和 native window handle。Qt runtime 与 renderer interface 均为 `Direct3D11`；`qt_quick_backend_env` 和 `qsg_rhi_backend_env` 均为 `auto`。共同帧终点为 `QQuickWindow.afterSynchronizing` -> `QQuickWindow.afterFrameEnd`，`process_events_is_measurement_endpoint=false`，QML 没有回读属性或 generation echo 证明。

| embedding | frame samples | complete matches | lifecycle records | p50 ms | p95 ms | longest freeze ms | screenshot | release |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| `QQuickWidget` | `32/32` | `32` | 35 records; all event stage lists length `3`; invalid `0` | `17.42745` | `17.950004999999997` | `18.0649` | `1856x1000`, `sample_colors=10`, final generation `54` visible | passed; source cleared; wrappers alive `0` |
| `QQuickView + QWidget.createWindowContainer()` | `32/32` | `32` | 35 records; all event stage lists length `3`; invalid `0` | `16.6101` | `16.79973` | `17.231` | `1856x1000`, `sample_colors=10`, final generation `61` visible | passed; source cleared; wrappers alive `0` |

The JSON also records `cold_p50/warm_p50/resize_p50/resize_p95` as `17.80745/17.406399999999998/1.5698/15.516109999999998` ms for `QQuickWidget` and `16.1599/16.61815/17.059/17.067999999999998` ms for the native container. Synchronization/frame signal totals are `52/52` and `49/49`; per-sample lifecycle remains exactly three stages. Both screenshot checks have `passed=true`, `frame_gate_match=true`, and `generation_visible_in_projection=true`; both release checks have `passed=true`, `window_visible_after_close=false`, `renderer_source_cleared=true`, and `renderer_wrappers_valid_after_deferred_delete=0`.

An earlier real Windows run did encounter a DirectComposition/D3D11 swapchain creation failure for the native container, with a black screenshot and no visible final generation. That remains a historical run fact and is not deleted; the latest real Windows rerun superseded it as the current PRIVATE_SPIKE-001 artifact evidence and recorded both comparators as passing. The artifact itself records `qquickview-container` as its preferred candidate; `009B` accepted `QQuickView + QWidget.createWindowContainer()` as the sole design target while leaving the historical failure as an implementation risk. At PRIVATE_SPIKE-001 formation time, it was not implemented and was not a production renderer; current production wiring and C4 status are recorded in `Verification Status` above.

PRIVATE_SPIKE-001形成时 Widgets shell and the formal QGraphics Timeline remained unchanged. Full QML shell and Preview Qt Quick migration remain `DEFERRED`. `009B`当时 only authorized subsequent consumer-ready task planning in the strategic conversation；当前 formal wiring、single-renderer atomic cutover and old-route deletion已由006D登记。该历史 spike 不替代当前生产 RHI evidence，也不扩大为完整 Timeline/Product、真实 media performance或发布完成。
