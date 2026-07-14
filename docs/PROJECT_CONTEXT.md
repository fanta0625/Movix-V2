# Movix v2 项目上下文

本文是 Movix v2 的短上下文入口。开始新任务时优先读本文，再按需读取详细文档。

## 1. 项目定位

Movix v2 第一阶段已建立 AI 可编程的视频编辑引擎与可视化时间轴编辑器基础。已确认的长期原则是：让 AI 根据素材和用户意图生成可继续编辑的 Timeline 工程，而不是只生成不可审计的最终视频。

第二阶段战略方向已确认：Movix 是 mobile-first、not mobile-only，普通手机创作者是唯一首要用户；AI 完成主要剪辑，用户通过手机预览、确认和少量修正。当前继续建设平台无关的 Timeline Core、真实媒体接入、音视频剪辑和后续输出能力；Python Core 继续承担领域实现和未来服务端基础，Qt 只用于契约验证、诊断和参考预览，不发展成完整桌面 NLE。未来移动产品投入仍需单独的价值与技术门槛，但不再作为继续建设视频编辑引擎的前置条件。具体边界见 `docs/product/MOVIX_V2_PRODUCT.md` 与 `docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md`。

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

v0.1 至 v0.8 已完成。此前未提交的 v0.9 AI/concierge 研究提案已撤回，不属于当前开发主线；下一顶级技术阶段尚待设计确认。

当前已具备：

- `movix.core`：精确时间、工程模型、Project JSON 与 insert/move/双向 trim/split/delete 编辑 API。
- `movix.core` 媒体时间解析：纯只读 `resolve_video_at()`、content/gap/outside、bottom -> top 视频层、精确 source/sample time 与可选 source frame。
- `movix.compiler`：Simple Plan JSON 编译为合法 Core Project。
- `movix.ui`：纯 Python ViewModel / intent 与 PySide6 Timeline Viewer。
- `movix.app`：纯数据 UI intent、编辑 Session、ViewModel 刷新与显式保存的协调。
- `movix.app` 预览协调：持有当前 Project/Timeline、精确 playhead 与 play/pause/seek，构造不可变 PreviewRequest，并用单调 generation 丢弃陈旧 frame/error。
- `movix.editing`：纯 Python、平台无关的 move / trim / delete / split undo/redo、redo 分支和保存基线。
- `movix.ui.qt`：除 Timeline 编辑视图外，已有只消费纯数据 PreviewState/Request 的参考预览面板、fake adapter 与 Qt 私有 PyAV 真实媒体 adapter；真实 `QImage` 不进入平台无关 DTO。
- `examples/timeline_viewer.py`：拖动、双向裁剪、Delete、Ctrl+S、Ctrl+Z、Ctrl+Shift+Z，以及静音真实媒体 content/gap/outside/error、play/pause/seek 的最小闭环；`--fake-media` 保留无媒体路径。

当前自动测试基线：288 tests passed；PySide6、PyAV 与真实媒体测试均实际执行，0 skip。

## 3. 当前架构与不变量

```text
UI Intent -> movix.app -> movix.editing -> movix.core
                                  ↓
                         TimelineViewModel -> Qt Scene

Qt transport/seek Intent -> movix.app PreviewCoordinator -> resolve_video_at()
                                      ↓
                          PreviewState / PreviewRequest
                                      ↓
                  Qt Panel / FakeMediaAdapter / RealMediaAdapter
```

依赖规则：

```text
movix.core      不依赖 compiler、editing、app 或 UI
movix.compiler  可以依赖 core
movix.editing   只依赖 core 和标准库
movix.ui.viewmodel 可以依赖 core，但不依赖 PySide6
movix.ui.qt     可以依赖 core、ui.viewmodel、PySide6 和 optional PyAV
movix.app       可以依赖 core、editing、ui.viewmodel 和纯 Python ui intents，但不依赖 PySide6
```

关键不变量：

- Core 是工程真相；ViewModel 和 QGraphicsItem 都不是数据源。
- editing history 只保存平台无关领域数据；回放只能调用 `TimelineEditor` API。
- dirty 由 history cursor 与保存基线派生；编辑历史不写入 Project JSON。
- 每次编辑、undo 或 redo 后，由 app 从 Core 重建 ViewModel 并刷新 Scene。
- app 对有实际扩展空间的过量向外 trim intent 做保守边界收敛，Core 仍执行最终合法性验证；Qt Scene 不持有 Source range 或 Project 副本。
- 每次编辑、undo 或 redo 后，app 还必须从当前 Project 重新解析 playhead；PreviewRequest 使用单调 generation，陈旧 frame/error 不得覆盖当前状态。
- Qt 不查询 Project、不计算 source/sample time；playhead、播放、加载、frame 与错误保持瞬时，不进入 Project JSON/history。

## 4. 当前下一步

v0.7 结构性编辑可撤销闭环已完成，并通过自动测试和真实 Qt smoke，见 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`。Core 的确定性 `split(..., right_clip_id=...)`、严格原子 `merge_split()`、editing/app 的 delete/split 可撤销历史，以及 Qt 的选中 Clip Delete intent 闭环均已验收。split 暂不接入 Qt，等待播放头或时间选择领域模型。

v0.8 已完成“平台无关的媒体时间解析与桌面参考预览”，见 `docs/architecture/MOVIX_V2_V0_8_PLAN.md`。Core resolver、语言无关媒体时间向量、app/fake preview、Qt 私有 PyAV 真实媒体参考预览和最终裁剪回归均已有实现与验收记录；v0.8 的完成不代表移动体验、AI 首稿价值或生产媒体能力已经成立。

当前下一步是设计新的工程阶段，继续补齐真实视频编辑能力。按现有实现缺口，优先评估真实素材导入与物理流绑定、同一素材的视频/原声音频关联，以及 move/trim/split/delete 的同步原子编辑和 undo/redo；音频预览、A/V sync 与最小硬切输出应在这些领域契约稳定后继续推进。该路线继续保持 Core 为工程真相，不把 PyAV、Qt 或平台播放器对象引入 Core。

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
python examples\timeline_viewer.py tests\fixtures\media\preview_project.movix.json
```

UI、Qt、鼠标交互或快捷键改动完成后，自动测试之外必须执行真实 Qt 手动 smoke。

## 7. 文档维护规则

- 本文只保留当前事实、架构不变量、下一步和阅读导航；不追加阶段历史。
- 行为或格式变更时同步更新对应契约；新增长文档时登记到 `DOCUMENTATION_INDEX.md`。
- 完成阶段文档保留为历史设计记录；被替代的结论必须显式标注。
