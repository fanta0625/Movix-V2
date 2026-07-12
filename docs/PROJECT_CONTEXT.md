# Movix v2 项目上下文

本文是 Movix v2 的短上下文入口。开始新任务时优先读本文，再按需读取详细文档。

## 1. 项目定位

Movix v2 第一阶段已建立 AI 可编程的视频编辑引擎与可视化时间轴编辑器基础。已确认的长期原则是：让 AI 根据素材和用户意图生成可继续编辑的 Timeline 工程，而不是只生成不可审计的最终视频。

第二阶段战略方向已确认：Movix 是 mobile-first、not mobile-only，普通手机创作者是唯一首要用户；AI 完成主要剪辑，用户通过手机预览、确认和少量修正。当前 Python Core 继续承担领域实现和未来服务端基础；Qt 只用于契约验证、诊断、真实媒体预览和 AI 首稿验证，不发展成完整桌面 NLE。v0.8 桌面验证完成后停止扩张 Qt，并进入 AI/concierge 首稿价值战略门；达到既定门槛才设计最小移动客户端，未达到则先验证首稿价值。具体指标和在线约束见 `docs/product/MOVIX_V2_PRODUCT.md` 与 `docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md`。

当前主链路：

```text
素材 + 用户意图
        ↓
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON 保存 / 加载
        ↓
Qt Timeline 编辑
```

## 2. 当前状态

v0.1 至 v0.7 已完成；v0.4、v0.5、v0.6、v0.7 均已通过自动测试和真实 Qt 手动 smoke 验收。

当前已具备：

- `movix.core`：精确时间、工程模型、Project JSON 与 insert/move/双向 trim/split/delete 编辑 API。
- `movix.core` 媒体时间解析：纯只读 `resolve_video_at()`、content/gap/outside、bottom -> top 视频层、精确 source/sample time 与可选 source frame。
- `movix.compiler`：Simple Plan JSON 编译为合法 Core Project。
- `movix.ui`：纯 Python ViewModel / intent 与 PySide6 Timeline Viewer。
- `movix.app`：纯数据 UI intent、编辑 Session、ViewModel 刷新与显式保存的协调。
- `movix.app` 预览协调：持有当前 Project/Timeline、精确 playhead 与 play/pause/seek，构造不可变 PreviewRequest，并用单调 generation 丢弃陈旧 fake frame/error。
- `movix.editing`：纯 Python、平台无关的 move / trim / delete / split undo/redo、redo 分支和保存基线。
- `movix.ui.qt`：除 Timeline 编辑视图外，已有只消费纯数据 PreviewState/Request 的无媒体参考预览面板与 fake adapter。
- `examples/timeline_viewer.py`：拖动、双向裁剪、Delete、Ctrl+S、Ctrl+Z、Ctrl+Shift+Z，以及 fake content/gap/outside/error、play/pause/seek 的最小闭环。

当前自动测试基线：265 tests passed。

## 3. 当前架构与不变量

```text
UI Intent -> movix.app -> movix.editing -> movix.core
                                  ↓
                         TimelineViewModel -> Qt Scene

Qt transport/seek Intent -> movix.app PreviewCoordinator -> resolve_video_at()
                                      ↓
                          PreviewState / PreviewRequest
                                      ↓
                         Qt Panel / FakeMediaAdapter
```

依赖规则：

```text
movix.core      不依赖 compiler、editing、app 或 UI
movix.compiler  可以依赖 core
movix.editing   只依赖 core 和标准库
movix.ui.viewmodel 可以依赖 core，但不依赖 PySide6
movix.ui.qt     可以依赖 core、ui.viewmodel、PySide6
movix.app       可以依赖 core、editing、ui.viewmodel 和纯 Python ui intents，但不依赖 PySide6
```

关键不变量：

- Core 是工程真相；ViewModel 和 QGraphicsItem 都不是数据源。
- editing history 只保存平台无关领域数据；回放只能调用 `TimelineEditor` API。
- dirty 由 history cursor 与保存基线派生；编辑历史不写入 Project JSON。
- 每次编辑、undo 或 redo 后，由 app 从 Core 重建 ViewModel 并刷新 Scene。
- 每次编辑、undo 或 redo 后，app 还必须从当前 Project 重新解析 playhead；PreviewRequest 使用单调 generation，陈旧 frame/error 不得覆盖当前状态。
- Qt 不查询 Project、不计算 source/sample time；playhead、播放、加载、frame 与错误保持瞬时，不进入 Project JSON/history。

## 4. 当前下一步

v0.7 结构性编辑可撤销闭环已完成，并通过自动测试和真实 Qt smoke，见 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`。Core 的确定性 `split(..., right_clip_id=...)`、严格原子 `merge_split()`、editing/app 的 delete/split 可撤销历史，以及 Qt 的选中 Clip Delete intent 闭环均已验收。split 暂不接入 Qt，等待播放头或时间选择领域模型。

v0.8 已正式定义为“平台无关的媒体时间解析与桌面参考预览”，见 `docs/architecture/MOVIX_V2_V0_8_PLAN.md`。v0.8.1 已完成：`movix.core` 的纯只读 video time resolver 显式返回 content、gap 或 outside Timeline；content 返回 bottom -> top 的全部 video layers，并固定 Timeline 到 source/sample time、可选 source frame、nearest-frame 边缘、结构化错误和 Project 只读性。

语言无关契约向量位于 `tests/vectors/media_time/v0_1`，Python 参考适配器与 Core 单元测试共同覆盖有效范围帧对齐、半开 Clip 边界、编辑后映射、已知/未知 frame rate、nearest-frame、多 Track、非法引用、Project JSON 往返和 resolver 只读性。

v0.8.2 app 协调和 fake-media Qt 预览壳已完成：纯 Python coordinator、不可变 PreviewRequest/State、play/pause/seek、gap/outside/Core/media error、编辑后重解析、generation 陈旧结果过滤和 Qt 参考面板已有自动测试证据。当前下一步是 v0.8.3；届时才评估并接入成熟媒体库、真实媒体 fixture、静音真实视频 seek/显示和完整真实 Qt 验收。v0.8 完成后进入首稿价值战略门，不继续扩张桌面 NLE；技术完成本身不授权移动端、Rust、跨平台 UI 或最终服务架构实现。

## 5. 按任务阅读文档

- 修改 Core 语义或 API：`docs/core/TIMELINE_CORE_V0_1.md`、`docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md`
- 修改 Project JSON：`docs/formats/PROJECT_JSON_V0_1.md`
- 修改 Simple Plan 或 Compiler：`docs/formats/SIMPLE_PLAN_JSON_V0_1.md`
- 修改 UI、app、editing 或回顾 v0.7：优先读 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`，并按需回顾 `docs/architecture/MOVIX_V2_V0_6_PLAN.md`、`docs/architecture/MOVIX_V2_ARCHITECTURE_V0_2.md`
- 设计或实现媒体时间解析、playhead、Qt 参考预览：`docs/architecture/MOVIX_V2_V0_8_PLAN.md`
- 讨论平台边界或未来原生 Core：`docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md`
- 讨论产品方向：`docs/product/MOVIX_V2_PRODUCT.md`

完整地图见 `docs/DOCUMENTATION_INDEX.md`。

## 6. 测试命令

```powershell
python -m pytest
python -m pytest tests\editing
python examples\timeline_viewer.py
```

UI、Qt、鼠标交互或快捷键改动完成后，自动测试之外必须执行真实 Qt 手动 smoke。

## 7. 文档维护规则

- 本文只保留当前事实、架构不变量、下一步和阅读导航；不追加阶段历史。
- 行为或格式变更时同步更新对应契约；新增长文档时登记到 `DOCUMENTATION_INDEX.md`。
- 完成阶段文档保留为历史设计记录；被替代的结论必须显式标注。
