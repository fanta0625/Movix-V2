# Movix v2

Movix v2 是一个 AI 可编程的视频编辑引擎和可编辑视频工程系统。

当前目标不是直接生成最终视频，而是生成：

```text
素材 + 用户意图
        ↓
可继续编辑的 Timeline 工程
```

这个仓库仍处于早期开发阶段。本文是开发期入口，不是最终产品说明书。

## 当前状态

当前阶段：

```text
v0.2-alpha
```

已完成：

- Timeline Core v0.1
- Project JSON v0.1 保存和加载
- Simple Plan JSON v0.1 契约
- Simple Plan compiler
- 纯 Python `TimelineViewModel`
- 最小只读 Qt Timeline Viewer
- 契约测试

当前已跑通的链路：

```text
Simple Plan JSON
        ↓
compile_simple_plan()
        ↓
Timeline Core Project
        ↓
Project JSON save / load
        ↓
TimelineViewModel
        ↓
Readonly Qt Timeline Viewer
```

## 仓库结构

```text
src/movix/core/          Timeline Core 和 Project JSON
src/movix/compiler/      Simple Plan compiler
src/movix/ui/viewmodel/  不依赖具体 UI 框架的 timeline 显示数据
src/movix/ui/qt/         PySide6 / QGraphicsView 只读 viewer
tests/                   契约测试
examples/                可运行示例
docs/                    产品、架构、Core、格式文档
```

## 开发上下文

开始开发前先读：

```text
AGENTS.md
docs/PROJECT_CONTEXT.md
docs/DOCUMENTATION_INDEX.md
```

详细契约文档在：

```text
docs/core/
docs/formats/
docs/architecture/
docs/product/
```

## 运行测试

安装开发依赖：

```powershell
python -m pip install -e ".[dev]"
```

默认测试命令：

```powershell
python -m pytest
```

最近已知结果：

```text
150 tests passed
```

如果未安装 PySide6，Qt smoke test 跳过是预期行为。

## 运行桌面编辑器

安装桌面预览运行时依赖：

```powershell
python -m pip install -e ".[desktop-preview]"
```

启动当前产品编辑器：

```powershell
movix
movix PROJECT
```

无参数启动显示 Welcome；传入 `PROJECT` 时打开指定工程。产品窗口、菜单、toolbar、shortcut、native dialog、主题、Window Chrome、lifecycle 和 composition 的人工验收使用 `movix`。

## 运行开发/兼容示例

将 demo Simple Plan 编译成 Project JSON：

```powershell
python examples\simple_plan_to_project.py
```

运行开发/兼容用的只读 timeline viewer：

```powershell
python examples\timeline_viewer.py
```

`examples\timeline_viewer.py` 只保留开发/兼容薄委托，不是当前产品 UI 或正式人工验收入口。该 example 需要 `desktop-preview`；它包含 PySide6 和媒体运行时依赖。

`core`、`compiler` 和 `ui.viewmodel` 不依赖 PySide6。

## 设计边界

Core 是工程真相：

```text
Project / Timeline / Track / Clip
```

ViewModel 是显示数据：

```text
TrackView / ClipView / TimeTick
```

Qt 对象只是渲染细节：

```text
QGraphicsScene / QGraphicsItem / QGraphicsView
```

依赖规则：

```text
core 不能 import compiler 或 UI
compiler 可以 import core
ui.viewmodel 可以 import core，但不能 import PySide6
ui.qt 可以 import core、ui.viewmodel 和 PySide6
```

## 下一步

可能的下一步：

- 在已安装 `desktop-preview` 的环境中通过 `movix` 实际验证桌面编辑器入口。
- 增加更多 Project JSON demo fixtures。
- 准备第一条可编辑 UI command 路径。
- 持续更新 `docs/PROJECT_CONTEXT.md`，保持项目上下文不过期。
