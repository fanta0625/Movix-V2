# Movix v2 项目上下文

本文是 Movix v2 的短上下文入口。开始新任务时优先读本文，再按需读取详细文档。

## 1. 项目定位

Movix v2 是 AI 可编程的视频编辑引擎与可视化时间轴编辑器。目标是让 AI 根据素材和用户意图生成可继续编辑的 Timeline 工程，而不是直接生成最终视频。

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
- `movix.compiler`：Simple Plan JSON 编译为合法 Core Project。
- `movix.ui`：纯 Python ViewModel / intent 与 PySide6 Timeline Viewer。
- `movix.app`：纯数据 UI intent、编辑 Session、ViewModel 刷新与显式保存的协调。
- `movix.editing`：纯 Python、平台无关的 move / trim / delete / split undo/redo、redo 分支和保存基线。
- `examples/timeline_viewer.py`：拖动、双向裁剪、Delete、Ctrl+S、Ctrl+Z、Ctrl+Shift+Z 的最小闭环。

当前自动测试基线：200 tests passed。

## 3. 当前架构与不变量

```text
UI Intent -> movix.app -> movix.editing -> movix.core
                                  ↓
                         TimelineViewModel -> Qt Scene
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

## 4. 当前下一步

v0.7 结构性编辑可撤销闭环已完成，并通过自动测试和真实 Qt smoke，见 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`。Core 的确定性 `split(..., right_clip_id=...)`、严格原子 `merge_split()`、editing/app 的 delete/split 可撤销历史，以及 Qt 的选中 Clip Delete intent 闭环均已验收。split 暂不接入 Qt，等待播放头或时间选择领域模型。下一阶段尚未确认；开始实现前先在战略总对话明确目标、非目标和验收边界。

## 5. 按任务阅读文档

- 修改 Core 语义或 API：`docs/core/TIMELINE_CORE_V0_1.md`、`docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md`
- 修改 Project JSON：`docs/formats/PROJECT_JSON_V0_1.md`
- 修改 Simple Plan 或 Compiler：`docs/formats/SIMPLE_PLAN_JSON_V0_1.md`
- 修改 UI、app、editing 或实现 v0.7：优先读 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`，并按需回顾 `docs/architecture/MOVIX_V2_V0_6_PLAN.md`、`docs/architecture/MOVIX_V2_ARCHITECTURE_V0_2.md`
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
