# ADR-0009：本地 Rust 引擎与 AI relay 边界

- 状态：**Accepted**
- 日期：2026-09-22
- 决策类型：跨平台生产 owner、本地执行与 AI 服务边界
- Product 锚点：[Movix v2 Product](../product/MOVIX_V2_PRODUCT.md)、[AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md)、[Preview Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[Performance Requirements](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)
- Architecture owner：[Portability Strategy](../architecture/MOVIX_V2_PORTABILITY_STRATEGY.md)
- 相关决定：[ADR-0001](0001-desktop-playback-backend-and-master-clock.md)、[ADR-0003](0003-workspace-per-tab-session-and-composition-ownership.md)、[ADR-0004](0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)、[ADR-0006](0006-pre-release-breaking-cutover-compatibility-policy.md)、[ADR-0008](0008-composite-clip-element-aggregate.md)

## Context

Movix 是 desktop-first、not desktop-only。移动端因屏幕尺寸可以只暴露较少的 Timeline 直接操作，但 AI 生成的编辑仍必须保留与桌面端相同的专业 Project、精确时间、事务、Program、Preview 与 Export 语义。

服务器边界被明确限制为：中转经用户授权的 AI 请求并返回候选响应。服务器不托管 Project mutation、editing history、Preview、Export、远程渲染、云工程或另一套 canonical Movix engine。因此，任何被接受的 AI 修改以及产品需要的媒体结果，都必须在用户设备本地校验和执行。

如果桌面端长期以 Python 为领域 owner，而 Android、iOS 分别重写 editing 和 Program 语义，就会形成多个生产 owner。把 Project 执行移到 relay 会违背本地产品与隐私边界。要求所有移动平台永久嵌入当前 Python/PySide6 进程形态，也会把平台 runtime、打包、生命周期和原生媒体接入固定成长期产品约束。

当前 Python 实现仍是唯一生产 owner。本决定定义目标 owner 和迁移规则，不表示 Rust 引擎、移动 UI、AI workflow 或原生媒体 backend 已经实现。

## Decision

### 1. 本地执行与 relay 边界

AI relay 只能传输当前请求已授权的数据类别和范围，可以返回不可信的候选计划、引用、解释和 provider metadata。它不得：

- 拥有、持久化、修改、校验或发布 canonical Project；
- 拥有 history、dirty、revision、saved baseline 或接受事务；
- 决定 Program composition、Preview frame、Export output 或 media binding truth；
- 远程应用候选，或用不可编辑的渲染结果替代 Project 内容。

本地引擎必须重新校验候选 schema、scope、Project baseline、stale correlation、实体身份、media revision、binding、capability、精确时间和事务合法性。只有成功的本地接受事务可以修改 Project/history/dirty/revision。

断网可以阻止生成新的远端 AI 候选，但不得阻止本地工程打开与保存、手动编辑、Preview、Export，或执行已经取得且仍通过当前本地校验的候选。

### 2. 长期生产 owner

长期跨平台 Movix engine 采用本地 Rust 实现。每个相关 owner 完成 cutover 后，Rust 是该能力的唯一生产 owner，包括：

- canonical Project 值、校验与 Project JSON codec；
- 精确 `Time`、`FrameRate` 与 `TimeRange` 行为；
- editing operation、原子 transaction/history、dirty、revision 与 saved baseline；
- AI candidate 校验、编译、依赖闭合与本地应用；
- Program semantic evaluation 以及平台无关的 Preview/Export render plan。

桌面 Python 和未来平台应用通过 typed binding 调用该引擎，不复制其校验或 mutation 规则。Qt、PyAV、原生 decoder object、GPU resource 和 Rust 实现对象都不得进入 Project JSON 或 editing history。

### 3. 移动产品形状

移动端可以减少直接控件、手势、Inspector 和 Timeline 视图，但仍打开并保留完整专业 Project。移动 UI 未暴露的内容或参数在编辑、保存、重开和桌面交接中保持不变。

不得建立 `MobileProject`、lite schema、lite history、lite compiler 或移动专属 Program truth。移动命令只是同一合法编辑面的 typed 子集，不能从当前可见 UI 状态有损重建 Project。

### 4. Preview、Export 与平台媒体

Preview 和 Export 在本地执行，并消费相同 canonical Program 与 render-plan 语义。decoder、audio device、codec provider、GPU API、surface transport 和 lifecycle adapter 可以按平台不同，但不得因此选择不同 Clip/Element contribution、transition progress、effect parameter、source time 或 output order。

当前桌面 PyAV/QAudioSink backend 在独立替换 cutover 前继续服从 ADR-0001。本 ADR 不选择 FFmpeg 分发、硬件 decoder、GPU API、移动 UI toolkit 或 binding generator。

### 5. Binding 与迁移规则

跨语言边界只传递 typed command、immutable snapshot/result、精确有理时间、稳定 identity、revision 和 structured error，不暴露 Python dataclass 布局、Qt object、native texture ownership、decoder handle 或借用的平台内存作为领域 Contract。

当前实现、binding、打包、性能与发布验证只建立 Windows x64 门。上述边界保持跨平台可表达，但在真实 consumer 和平台验证完成前，不声明 Linux、macOS、Android 或 iOS 已兼容、受支持或可发布，也不预建其 binding 与媒体 adapter。

迁移服从 ADR-0006 与仓库原子 cutover 规则：

1. 冻结待迁移 owner 的语言无关行为向量；
2. 准备目标实现和全部生产 consumer，但不得提前改变活动 owner；
3. 在一个受控 cutover 中切换该 owner 的全部 consumer；
4. 同批删除被替代的 Python owner、fallback、compatibility adapter、dual writer 和旧测试 oracle；
5. 通过聚焦 Contract/dependency、完整回归、打包检查和必要平台证据后才可集成。

生产应用不得双跑 Python/Rust 并选择成功者。integration branch 上的 checkpoint 只有满足仓库明确 checkpoint 规则时才能记录未完成迁移，且不得合并或发布。

## Consequences

正面后果：

- 桌面与移动端共享一个确定性专业 editing/Program engine，同时可以提供不同 UI 深度；
- AI provider 变化不会把 Project authority 或接受安全移到网络；
- Preview/Export 可以使用平台原生媒体加速，而不复制剪辑语义；
- 简化移动工作流不会丢失未显示的专业状态；
- 同一行为向量可以验证 Python 到 Rust 迁移及每个平台 binding。

代价与风险：

- 当前 Python owner 的迁移是大型跨模块 cutover，需要明确 integration staging；
- native packaging、toolchain、ABI policy、FFmpeg/provider licensing 与 device testing 会进入发布责任；
- Rust 本身不保证实时播放，decode session、有界调度、presentation、GPU transfer、媒体复杂度与声明设备/负载仍须测量；
- iOS/Android 媒体生命周期、硬件解码、音频路由与热压力需要独立平台 adapter 和证据；
- 项目必须拒绝方便但会重新制造重复语义的 mobile-only 路径或 Python fallback。

## Alternatives considered

1. **Python 永久作为共享移动引擎。** 不作为长期目标，因为它会把移动部署和原生媒体接入固定到当前解释器/进程形态；在受控 cutover 前，Python 仍是生产实现。
2. **canonical engine 运行在服务器。** 拒绝；当前服务器只中转 AI 请求，且手动编辑、Project 安全、Preview 与 Export 必须本地可用。
3. **Kotlin/Swift 分别实现移动领域引擎。** 拒绝；多个 Project/edit/Program owner 会产生漂移并扩大 Contract 与事务风险。
4. **使用简化移动 Project 格式。** 拒绝；AI 创建的专业状态会被小屏客户端丢失或扁平化。
5. **把所有 UI 与应用职责迁入 Rust。** 拒绝；平台 UI、workspace presentation、provider orchestration 与设备 adapter 应按其职责留在 canonical domain owner 之外。

## Replacement conditions

只有至少一项以下条件经过 Product 与工程证据确认后才重新评估：

- 移动产品永久缩减为只读远程渲染 viewer，不再本地打开、编辑、预览或保存 canonical Project；
- 另一共享原生 runtime 以更低总成本满足相同 single-owner、本地执行、binding、打包和平台要求；
- 平台政策使共享原生引擎不可行，且替代方案仍能保持一个 canonical implementation，不把 Project authority 交给 AI relay。

任何替换都必须显式 supersede 本 ADR；除非 Product 本身改变，否则仍须保留无 lite schema、无远端 Project owner、精确时间、事务与 Preview/Export 一致性要求。
