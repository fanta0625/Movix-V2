# Movix v2 项目上下文

本文是 Movix v2 的短上下文入口。开始新任务时优先读本文，再按需读取详细文档。

## 1. 项目定位

Movix v2 是：

```text
AI 可编程的视频编辑引擎 + 可视化时间轴编辑器
```

核心目标：

```text
让 AI 根据素材和用户意图生成可继续编辑的 Timeline 工程，
而不是直接生成最终视频。
```

核心链路：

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
后续 UI 查看和编辑
```

## 2. 当前状态

当前阶段：

```text
v0.1-alpha 至 v0.5-alpha 均已完成；v0.5 双向裁剪通过自动测试和真实 Qt 手动 smoke 验收。v0.6 可撤销编辑基础设施已实现并通过自动测试，待真实 Qt 手动 smoke 验收。
```

已经完成：

- `movix.core`
- 精确时间模型：`Time`、`FrameRate`、`TimeRange`
- Core 实体：`Project`、`Asset`、`AssetStream`、`Timeline`、`Track`、`MediaClip`、`TextClip`
- 基础编辑操作：插入、移动、裁剪、分割、删除
- Project JSON v0.1 保存和加载
- Simple Plan JSON v0.1 文档
- `compile_simple_plan(plan)` 编译器
- `examples/simple_plan_to_project.py`
- `movix.ui.viewmodel.TimelineViewModel` 纯 Python 显示数据
- `movix.ui.intents.MoveClipIntent` 纯 Python UI 意图
- `movix.ui.qt` QGraphicsView Timeline Viewer、选择、拖动反馈和移动意图信号
- `movix.app.TimelineEditCoordinator` 最小编辑协调者
- v0.3.1 Clip 选择与 UI 身份绑定
- v0.3.2 像素位置到 Core Time 精确转换
- v0.3.3 拖动视觉反馈与 `MoveClipIntent` 生成
- v0.3.4 `MoveClipIntent` 迁移与最小 app 协调者
- v0.3.5 显式保存 Project JSON、启动初始化路径与最小 dirty 标记
- `examples/timeline_viewer.py`
- `docs/architecture/MOVIX_V2_V0_3_PLAN.md`
- 契约测试

当前核心闭环已经成立：

```text
Simple Plan JSON -> Compiler -> Core Project -> Project JSON
```

v0.3 编辑与保存闭环已通过自动测试和真实 Qt 手动 smoke test：

```text
MoveClipIntent -> TimelineEditor.move() -> TimelineViewModel -> Qt Scene refresh -> Ctrl+S -> Project JSON reload
```

## 3. 当前模块边界

当前已有模块：

```text
movix.core
movix.compiler
movix.ui.viewmodel
movix.ui.qt
movix.app
```

依赖规则：

```text
core 不依赖 compiler、ui、app
compiler 可以依赖 core
ui.viewmodel 可以依赖 core，但不能依赖 PySide6
ui.qt 可以依赖 core、ui.viewmodel、PySide6
app 可以依赖 core、ui.viewmodel 和纯 Python ui intents，但不能依赖 PySide6
```

重要原则：

```text
Core 是工程真相。
ViewModel 是显示数据。
QGraphicsItem 只是渲染结果。
```

## 4. 当前下一步

下一步：

```text
v0.6：独立、纯 Python、平台无关的可撤销编辑基础设施已实现；覆盖 move、trim_start、trim_end、cursor/redo 分支与保存基线。下一步进行 Qt 手动 smoke 验收。
```

TimelineViewModel 已经先按纯 Python 实现，不依赖 PySide6。

当前 UI / App 结构：

```text
src/movix/app/
├── __init__.py
└── timeline_editing.py
src/movix/ui/
├── __init__.py
├── intents.py
├── viewmodel/
│   ├── __init__.py
│   ├── timeline.py
│   └── time_mapping.py
└── qt/
    ├── __init__.py
    ├── timeline_scene.py
    └── timeline_view.py
```

第一版 ViewModel 只负责：

- Track 顺序。
- Clip 位置。
- Clip 宽度。
- Track 行高。
- MediaClip / TextClip 类型区分。
- 时间刻度。

不负责：

- PySide6。
- QGraphicsItem。
- 拖拽编辑。
- 播放器。
- 视频预览。
- AI 调用。

v0.3 最小编辑闭环只包括：

- 选择 Clip。
- 拖动移动 Clip。
- 调用 `TimelineEditor.move()`。
- 重新生成 `TimelineViewModel`。
- 刷新 Qt Scene。
- 保存 Project JSON。

v0.3 明确不做：

- 裁剪手柄。
- 分割。
- 多选。
- undo/redo。
- 播放头。
- 视频预览。
- 导出。
- AI 调用。

## 5. 开发时该读哪些文档

修改 Core：

```text
docs/core/TIMELINE_CORE_V0_1.md
docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md
```

修改 Project JSON：

```text
docs/formats/PROJECT_JSON_V0_1.md
```

修改 Simple Plan 或 Compiler：

```text
docs/formats/SIMPLE_PLAN_JSON_V0_1.md
```

设计 UI / ViewModel / App 协调者：

```text
docs/architecture/MOVIX_V2_ARCHITECTURE_V0_2.md
docs/architecture/MOVIX_V2_V0_3_PLAN.md
docs/architecture/MOVIX_V2_V0_4_PLAN.md
docs/architecture/MOVIX_V2_V0_5_PLAN.md
docs/architecture/MOVIX_V2_V0_6_PLAN.md
```

讨论产品方向：

```text
docs/product/MOVIX_V2_PRODUCT.md
```

讨论移动端、平台边界或未来原生 Core：

```text
docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md
```

## 6. 测试命令

当前测试命令：

```powershell
python -m pytest
```

最近已知测试规模：

```text
164 tests OK
```

## 7. 文档维护规则

- 本文必须保持短。
- 阶段变化时先更新本文。
- 不把详细规格塞进本文。
- 新增长文档后，在 `docs/DOCUMENTATION_INDEX.md` 登记。
- 旧决策被替代时，明确标记，不让读者猜。
