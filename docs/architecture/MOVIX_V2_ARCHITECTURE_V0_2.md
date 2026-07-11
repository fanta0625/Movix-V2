# Movix v2 v0.2 模块架构历史记录

## 1. 文档状态

- 状态：v0.2 历史架构记录；当前模块边界以 `PROJECT_CONTEXT.md` 与 v0.6 记录为准
- 适用范围：已完成的 v0.2 只读 Timeline Viewer 阶段
- 前置成果：Timeline Core v0.1、Project JSON v0.1、Simple Plan Compiler v0.1

本文定义 Movix v2 在 v0.2 阶段的模块划分、依赖方向和最小 UI 边界。它不定义完整编辑器、不定义播放器、不定义渲染导出流程。

## 2. v0.2 前置阶段成果

v0.1-alpha 已经形成第一条核心链路：

```text
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON 保存 / 重新加载
```

这说明 Movix v2 已经具备最小 Timeline Engine 原型：

- 可以用代码创建工程。
- 可以从结构化计划生成工程。
- 可以校验工程是否合法。
- 可以保存和重新加载工程。
- 可以继续通过 Core API 编辑工程。

v0.2 的目标不是扩大 Core 语义，而是让工程第一次被可视化地看见。

## 3. v0.2 核心目标

v0.2 的目标是：

> 建立一个只读 Timeline Viewer，把 Timeline Core Project 渲染为可查看的时间轴界面。

最小链路：

```text
Project JSON / Simple Plan
        ↓
Timeline Core Project
        ↓
TimelineViewModel
        ↓
QGraphicsView Timeline Viewer
```

v0.2 只要求“能看见工程”，不要求“能编辑工程”。

## 4. 模块划分

建议项目结构：

```text
src/movix/
├── core/
│   ├── 时间、工程、素材、轨道、Clip、编辑操作
│   └── Project JSON
│
├── compiler/
│   └── Simple Plan JSON -> Core Project
│
├── ui/
│   ├── viewmodel/
│   │   └── timeline.py
│   └── qt/
│       ├── timeline_scene.py
│       └── timeline_view.py
│
└── app/
    └── 后续真正应用入口
```

v0.2 先新增 `movix.ui`，暂不急着新增完整 `movix.app`。当只读 Viewer 可以稳定展示 Project JSON 后，再考虑应用级窗口、菜单、项目控制器和命令栈。

## 5. 依赖方向

模块依赖必须保持单向：

```text
core
  ↑
compiler

core
  ↑
ui

core + compiler + ui
  ↑
app
```

更明确地说：

```text
movix.core      不依赖 movix.compiler、movix.ui、movix.app
movix.compiler  可以依赖 movix.core
movix.ui        可以依赖 movix.core
movix.app       可以依赖 movix.core、movix.compiler、movix.ui
```

禁止依赖：

```text
core -> ui
core -> compiler
compiler -> ui
compiler -> app
ui -> compiler
```

UI 可以展示 Compiler 生成的 Project，但 UI 不应该直接调用 Compiler 作为渲染依赖。Compiler 是生成工程的输入链路，UI 是显示和编辑工程的交互链路。

## 6. movix.core 边界

`movix.core` 是工程真相。

负责：

- `Time`
- `FrameRate`
- `TimeRange`
- `Project`
- `Asset`
- `AssetStream`
- `Timeline`
- `Track`
- `MediaClip`
- `TextClip`
- 基础编辑操作
- Project JSON 保存和加载

允许依赖：

```text
Python 标准库
```

禁止依赖：

```text
PySide6
QGraphicsItem
AI SDK
Timeline Compiler
UI 坐标
播放器
渲染器
```

核心规则：

```text
Core 不知道 UI 存在。
Core 不保存 UI 坐标。
Core 不直接读取或解码媒体文件。
Core 不为了某个视图调整领域语义。
```

## 7. movix.compiler 边界

`movix.compiler` 负责把外部结构化计划转换成 Core Project。

当前已有：

```text
Simple Plan JSON -> compile_simple_plan() -> Project
```

允许依赖：

```text
movix.core
Python 标准库
```

禁止依赖：

```text
PySide6
QGraphicsItem
TimelineViewModel
UI 坐标
```

核心规则：

```text
Compiler 只生成合法 Core Project。
Compiler 不生成 UI 位置。
Compiler 不绕过 Core API。
Compiler 不负责显示。
```

## 8. movix.ui 边界

`movix.ui` 负责把 Core Project 显示出来，并为后续用户交互提供界面层基础。

v0.2 只做只读 Viewer。

允许依赖：

```text
movix.core
PySide6
Python 标准库
```

暂不依赖：

```text
movix.compiler
AI SDK
播放器
视频解码器
导出器
```

核心规则：

```text
UI 是 Core 的视图。
QGraphicsItem 不是工程数据。
TimelineViewModel 不是工程真相。
所有真实工程状态来自 Project / Timeline。
```

## 9. movix.app 边界

`movix.app` 是后续应用组装层。

未来负责：

- MainWindow
- ProjectController
- CommandStack
- 菜单和工具栏
- 文件打开与保存
- Compiler 调用入口
- UI 刷新协调

v0.2 可以暂不创建 `movix.app`，先通过 `examples/timeline_viewer.py` 验证 UI 模块。

当出现以下需求时再引入 `movix.app`：

- 需要同时协调 Compiler 和 UI。
- 需要文件打开、保存和最近项目。
- 需要 undo/redo 命令栈。
- 需要多个面板共享同一个 Project 状态。

## 10. TimelineViewModel

v0.2 应先实现 `TimelineViewModel`，再实现 QGraphicsView。

目标：

```text
Timeline Core Project
        ↓
TimelineViewModel
        ↓
Renderer
```

`TimelineViewModel` 负责把 Core 数据转换为稳定的渲染数据：

```text
track rows
clip rectangles
clip labels
clip kinds
time ruler ticks
colors / display hints
timeline duration
```

当前实现位置：

```text
src/movix/ui/viewmodel/timeline.py
```

示例概念：

```python
TimelineViewModel
├── tracks: list[TrackView]
├── clips: list[ClipView]
├── ticks: list[TimeTick]
└── pixels_per_second
```

规则：

- ViewModel 可以包含像素尺寸和显示颜色。
- ViewModel 不修改 Core Project。
- ViewModel 不持有 QGraphicsItem。
- ViewModel 可以从 Core 重新生成。
- ViewModel 中的 ID 必须来自 Core 实体 ID。

## 11. QGraphicsView Renderer

v0.2 的 UI Renderer 可以使用 PySide6 / QGraphicsView。

负责：

- 绘制轨道背景。
- 绘制时间刻度。
- 绘制 MediaClip block。
- 绘制 TextClip block。
- 显示 Clip 名称。
- 显示 Track 名称。
- 支持基础缩放参数。

不负责：

- 保存工程数据。
- 修改 Clip source_range 或 timeline_range。
- 判断工程是否合法。
- 调用 Compiler。
- 直接创建 Core 实体。

Renderer 的输入应是 ViewModel，而不是直接把 Core 对象塞进 QGraphicsItem 后由 Item 自己计算业务逻辑。

## 12. v0.2 只读范围

v0.2 应支持：

1. 从 Project JSON 加载 Project。
2. 选择 main Timeline。
3. 生成 TimelineViewModel。
4. 用 QGraphicsView 显示轨道和 Clip。
5. 显示时间刻度。
6. 区分 video、audio、subtitle 轨道。
7. 区分 MediaClip 和 TextClip。
8. 提供一个 example viewer。

v0.2 不支持：

- 拖拽移动 Clip。
- 裁剪手柄。
- 分割操作 UI。
- 多选。
- undo/redo。
- 播放头。
- 视频预览。
- 音频波形。
- 缩略图。
- 导出视频。
- AI 调用。
- 复杂主题和停靠窗口系统。

这些能力属于后续阶段。v0.2 的价值是验证 Core Project 可以被清晰映射到可视化 Timeline。

## 13. 后续可编辑 UI 方向

v0.2 之后，编辑操作应遵循：

```text
用户交互
   ↓
UI Command
   ↓
TimelineEditor / Project API
   ↓
Core Project 更新
   ↓
重新生成 ViewModel
   ↓
刷新 Scene
```

禁止：

```text
拖动 QGraphicsItem 后只修改 item.x
把 QGraphicsItem 当作 Clip 数据源
绕过 TimelineEditor 直接改内部集合
```

后续编辑器中的命令可以是：

```text
MoveClipCommand
TrimClipStartCommand
TrimClipEndCommand
SplitClipCommand
DeleteClipCommand
AddTrackCommand
```

但 v0.2 不实现这些命令。

## 14. examples 边界

`examples/` 用于证明链路可运行，不是正式应用入口。

当前已有：

```text
examples/simple_plan_to_project.py
```

v0.2 建议新增：

```text
examples/timeline_viewer.py
```

建议流程：

```text
读取 Project JSON
        ↓
Project.load_json()
        ↓
project.get_timeline(project.main_timeline_id)
        ↓
TimelineViewModel.from_timeline(...)
        ↓
TimelineView 显示
```

如果没有输入文件，example 可以先调用 `simple_plan_to_project.py` 中的 demo plan 构建 Project，但这只是演示便利，不应该成为 `movix.ui` 的依赖。

## 15. 测试策略

v0.2 至少需要两类测试。

ViewModel 契约测试：

- Track 顺序与 Core Timeline 一致。
- Clip x 坐标由 timeline_range.start 和 scale 决定。
- Clip width 由 timeline_range.duration 和 scale 决定。
- Track y 坐标由 Track 顺序决定。
- MediaClip 和 TextClip 类型可区分。
- 空 Timeline 可生成空 ViewModel。

UI smoke test：

- 如果环境可用，创建 QApplication。
- 加载一个 demo Project。
- 构建 TimelineView。
- 确认 scene 中存在轨道和 clip items。

v0.2 不要求自动截图测试。等 UI 稳定后再考虑视觉回归。

## 16. 依赖管理

PySide6 不应成为 Core 或 Compiler 的依赖。

建议策略：

- `movix.core` 和 `movix.compiler` 保持无第三方依赖。
- `movix.ui` 可选依赖 PySide6。
- 文档中明确运行 viewer 需要安装 PySide6。

后续可以在 `pyproject.toml` 中加入 optional dependency：

```toml
[project.optional-dependencies]
ui = ["PySide6"]
```

v0.2 实现前可以先检查本地环境是否已有 PySide6，再决定是否加入依赖配置。

## 17. v0.2 验收标准

v0.2 完成时，应满足：

1. `movix.core` 不导入 PySide6。
2. `movix.compiler` 不导入 PySide6。
3. `movix.ui` 可以从 Core Timeline 生成只读 ViewModel。
4. `examples/timeline_viewer.py` 可以打开一个 Project JSON。
5. Viewer 能显示至少三条轨道：video、audio、subtitle。
6. Viewer 能显示 MediaClip 和 TextClip block。
7. Clip 的位置和宽度与 timeline_range 对应。
8. 修改 Project JSON 后重新打开，Viewer 显示随 Core 数据变化。
9. 现有 Core 和 Compiler 测试全部通过。

## 18. v0.2 设计决策摘要

- v0.2 从“能生成工程”推进到“能看见工程”。
- Core 继续保持无 UI 依赖。
- Compiler 继续只负责编译计划。
- UI 是 Core 的视图，不是工程真相。
- QGraphicsItem 只负责显示，不保存业务状态。
- 先做只读 Viewer，再做可编辑 Timeline。
- 先实现 ViewModel，再实现 QGraphicsView。
- `movix.app` 暂缓，等 UI Viewer 稳定后再作为组装层引入。
