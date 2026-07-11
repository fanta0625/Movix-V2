# Movix v2 v0.3 最小可编辑 Timeline 计划

## 1. 文档状态

- 状态：v0.3-alpha 已完成；历史记录，当前编辑与 dirty 语义以 v0.6 为准
- 前置成果：v0.2-alpha 最小只读 Timeline Viewer 已完成
- 适用范围：从只读 Timeline Viewer 推进到最小可编辑 Timeline

本文只定义 v0.3 的最小编辑闭环和模块边界，不替代 Core API 契约，不定义完整视频编辑器。

## 2. v0.3 目标

v0.3 的目标是：

> 在现有只读 Qt Timeline Viewer 基础上，实现最小可编辑 Timeline：用户选择一个 Clip，拖动改变它在 Timeline 上的位置，经由 Core `TimelineEditor.move()` 更新工程，再刷新视图并保存 Project JSON。

最小闭环：

```text
用户选择 Clip
        ↓
拖动移动 Clip
        ↓
ui.qt 发出移动意图
        ↓
TimelineEditor.move()
        ↓
Core Project 更新
        ↓
重新生成 TimelineViewModel
        ↓
刷新 Qt Scene
        ↓
保存 Project JSON
```

v0.3 的价值不是扩展编辑能力，而是验证 UI 编辑必须回到 Core 工程真相。

## 3. 明确范围

v0.3 只包括以下能力：

1. 选择单个 Clip。
2. 拖动移动该 Clip。
3. 调用 `TimelineEditor.move()`。
4. 根据更新后的 Core Timeline 重新生成 `TimelineViewModel`。
5. 用新的 ViewModel 刷新 Qt Scene。
6. 保存更新后的 Project JSON。

允许的最小移动语义：

- 同轨移动 Clip 的开始时间。
- 跨轨移动不作为 v0.3 验收要求；如果拖拽自然产生 `target_track_id`，也必须交给 `TimelineEditor.move()` 校验。
- 移动失败时展示或记录 Core 返回的领域错误，工程状态保持为 Core 拒绝前的状态。

所有真实合法性判断继续由 Core 负责，包括时间合法性、轨道类型、重叠检查和帧对齐规则。

## 4. 明确非目标

v0.3 不做：

- 裁剪手柄。
- 分割。
- 多选。
- undo/redo。
- 播放头。
- 视频预览。
- 导出。
- AI 调用。

这些能力不应以“顺手实现”的方式混入 v0.3。v0.3 只建立一个可靠的编辑闭环。

## 5. 模块边界

### 5.1 movix.core

`movix.core` 仍然是工程真相。

负责：

- 保存 Project / Timeline / Track / Clip 的真实状态。
- 提供 `Project.edit_timeline(timeline_id)`。
- 提供 `TimelineEditor.move(clip_id, new_start=..., target_track_id=...)`。
- 校验移动是否合法。
- 保存和加载 Project JSON。

禁止：

- 依赖 PySide6。
- 保存 UI 坐标。
- 感知 QGraphicsItem。
- 为拖拽界面绕过领域校验。

v0.3 不新增 Core 领域语义。移动 Clip 必须使用既有 `TimelineEditor.move()`：

```python
editor = project.edit_timeline(timeline_id)
editor.move(
    clip_id,
    new_start=new_start,
    target_track_id=target_track_id,
)
```

传入 Core 的时间必须是 `Time`，不能使用 float 作为工程时间。

### 5.2 movix.ui.viewmodel

`movix.ui.viewmodel` 仍然是显示数据层，不是工程真相。

负责：

- 从 Core Timeline 生成可渲染的 Track、Clip、刻度和几何信息。
- 暴露 Core 实体 ID，供 UI 选择和发出编辑意图。
- 在 Core Project 更新后重新生成。

禁止：

- 修改 Core Project。
- 持有 QGraphicsItem。
- 作为保存 Project JSON 的数据源。

v0.3 的刷新策略应保持简单：移动成功后丢弃旧 ViewModel，并从最新 Core Timeline 重新生成完整 ViewModel。

### 5.3 movix.ui.qt

`movix.ui.qt` 只负责显示和用户交互。

负责：

- 命中测试并选择 Clip。
- 在拖动时提供视觉反馈。
- 将拖动结果转换为“移动 Clip”用户意图。
- 刷新 Qt Scene。

`ui.qt` 只发出用户意图，不直接成为工程编辑入口。推荐意图内容：

```text
clip_id
new_start
target_track_id | None
```

禁止：

- 把 QGraphicsItem 当作 Clip 数据源。
- 只修改 item.x 就认为工程已编辑。
- 从 QGraphicsItem 反推出 Project JSON。
- 绕过 `TimelineEditor` 直接修改 Track / Clip 内部集合。

QGraphicsItem 可以保存 `clip_id` 作为选择和命中测试用的引用键，也可以保存当前显示矩形；这些都是 UI 状态，不是工程数据。

### 5.4 movix.app 组装层

v0.3 使用最小 `movix.app` 组装层连接 UI 意图、Core 编辑和 ViewModel 刷新。

依赖方向：

```text
movix.app -> movix.core
movix.app -> movix.ui.viewmodel
movix.app -> movix.ui.intents
movix.app 不依赖 PySide6
movix.ui.qt 不直接调用 TimelineEditor.move()
```

`MoveClipIntent` 是 UI 意图，不是 Qt 专有类型，应放在纯 Python 模块：

```text
src/movix/ui/intents.py
```

这样 `movix.ui.qt` 可以生成 intent，`movix.app` 可以消费 intent，而不会让 `movix.app` 导入 PySide6。

最小协调者使用一个很薄的 session/coordinator 对象：

```python
coordinator = TimelineEditCoordinator(
    project=project,
    timeline_id=timeline_id,
)

result = coordinator.apply_move_intent(intent)
```

`result` 至少表达：

```text
accepted: bool
view_model: TimelineViewModel
error: CoreError | None
```

最小协调者负责：

1. 持有当前 `Project` 和 `timeline_id`。
2. 接收 `MoveClipIntent`。
3. 调用 `project.edit_timeline(timeline_id).move(...)`。
4. 移动成功后，从最新 Core Timeline 重新生成 `TimelineViewModel`。
5. 移动失败时返回 `CoreError`，并提供从当前 Core 状态生成的 `TimelineViewModel`。

最小协调者不负责：

- 绘制 Qt Scene。
- 解释 QGraphicsItem 坐标。
- 复制 Core 的重叠、轨道类型或帧对齐校验。
- 自动保存 Project JSON。

调用方拿到 `result.view_model` 后，再调用 Qt View 或 Scene 的刷新方法。刷新动作发生在外层 glue code，不发生在 Core 或 ViewModel 内部。

这个协调者是 UI 意图和 Core 编辑之间的边界，不应把业务规则下沉到 QGraphicsItem。

## 6. 用户交互流程

### 6.1 选择 Clip

最小选择规则：

- 点击 Clip 后，该 Clip 进入选中状态。
- 任何时刻最多选中一个 Clip。
- 点击空白区域可以清除选择。
- 选中状态只存在于 UI，不写入 Core Project 或 Project JSON。

选择所需的唯一业务引用是 Core `clip_id`。

### 6.2 拖动 Clip

最小拖动规则：

- 在 Clip 上按下鼠标会立即选中该 Clip；如果按下后继续移动，同一手势直接进入拖动反馈。
- 点击 Clip 但没有移动时，只改变选中状态，不生成移动意图。
- 拖动期间可以显示临时位置反馈。
- 拖动结束时才提交移动意图。
- 取消或失败时，Scene 必须回到由最新 Core ViewModel 生成的位置。

拖动期间的临时 item 位置只是视觉反馈，不代表 Core 已更新。

### 6.3 提交移动

拖动结束后，组装层调用：

```python
project.edit_timeline(timeline_id).move(
    clip_id,
    new_start=new_start,
    target_track_id=target_track_id,
)
```

提交规则：

- `new_start` 必须是 Core `Time`。
- Qt 层可以使用像素坐标做临时反馈，但提交给 Core 的 `new_start` 必须先转换为对齐 Timeline `edit_rate` 的 `Time`。
- 像素到时间的转换必须使用精确有理数或整数计算；不能使用 float 作为工程时间。
- 如果 `target_track_id` 为空，表示同轨移动。
- 如果 Core 返回错误，不保存、不刷新为临时拖动位置，而是回滚到 Core 当前状态。
- 如果 Core 接受移动，以 Core 返回后的 Project 为唯一真实状态。

## 7. ViewModel 与 Scene 刷新

v0.3 不做局部增量更新。

成功移动后：

```text
Core Project
        ↓
重新读取 Timeline
        ↓
重新生成 TimelineViewModel
        ↓
清空并重建 Qt Scene
```

这样可以避免 QGraphicsItem 和 Core 状态分叉，也降低第一版可编辑 UI 的复杂度。

Qt Scene 重建后可以按 `clip_id` 恢复选中状态，但恢复失败不应影响工程数据。

## 8. 保存 Project JSON

v0.3.5 的目标是补齐显式保存闭环：

```text
拖动 Clip
        ↓
TimelineEditor.move()
        ↓
Core Project 内存更新
        ↓
ViewModel / Qt Scene 刷新
        ↓
用户显式保存
        ↓
重新打开 Project JSON 后位置保持一致
```

保存不是 `MoveClipIntent` 的一部分，也不是 `TimelineEditCoordinator.apply_move_intent()` 的副作用。移动成功只更新内存中的 Core Project 和显示数据；写入文件必须由用户显式触发。

最小保存策略：

- 组装层或 example 记录当前 Project JSON 路径。
- 移动成功后可以标记工程已修改，但不得自动写入文件。
- 用户触发保存后，调用 `Project.save_json(path)`。
- 保存成功后，重新打开同一路径的 Project JSON，Clip 位置必须与保存时的 Core Project 一致。
- 如果当前工程没有 Project JSON 路径，例如 demo 内存工程，最小实现可以禁用保存动作或给出提示；v0.3.5 不做 Save As。

Project JSON 启动初始化策略：

- example 未传入 Project JSON 路径时，创建内存 demo 工程；该工程没有保存路径，`Ctrl+S` 只给出提示。
- example 传入不存在的路径时，使用 demo 工程并通过 `Project.save_json(path)` 创建合法的 Project JSON，然后打开该工程。
- example 传入大小为零的文件时，将其视为尚未初始化的 Project JSON，按同一规则用 demo 工程初始化。
- example 传入已有且合法的 Project JSON 时，加载该文件并将其作为后续显式保存的原路径。
- example 传入非空但非法的 JSON 时，必须报错且不得覆盖原文件，避免把用户已有内容误当作新工程。

最小 dirty UI 状态：

- `TimelineEditCoordinator` 是 dirty 状态的唯一来源：成功移动后为 dirty，保存成功后恢复为 clean，Core 拒绝移动时不得改变状态。
- example 将 dirty 状态以窗口标题中的 `*` 标记展示；该标记不是独立的 UI 工程状态。
- Qt Scene、QGraphicsItem 和 TimelineViewModel 不得自行推断 dirty 状态。

v0.3.5 明确不做：

- 自动保存。
- Save As。
- 最近项目列表。
- 文件冲突检测。
- 自动恢复。
- 多文档窗口。
- 从 UI 状态推导保存内容。

保存边界：

- 保存来源只能是 Core `Project`。
- 保存入口只能调用 `Project.save_json(path)`。
- 不能从 `TimelineViewModel`、`TimelineScene`、`QGraphicsItem` 或任何 Qt item 反推出 Project JSON。
- Qt 层可以提供快捷键 `Ctrl+S` 或简单按钮作为用户触发入口，但实际保存仍由外层 glue code / app 层对 Core Project 调用 `save_json()`。
- Core 拒绝移动时不得保存；失败 UI 刷新只能回到当前 Core 状态。

v0.3.5 的最小 example 行为：

- 从 Project JSON 路径打开或初始化的工程支持显式保存。
- 不存在的路径和空文件会初始化为合法 demo Project JSON；非空但坏 JSON 会报错且不会被覆盖。
- 拖动 Clip 成功后，用户按 `Ctrl+S` 或点击最小保存按钮，写回原 Project JSON 路径。
- 拖动成功后窗口标题显示 `*`；保存成功后该标记消失。
- 保存后重新运行 example 打开同一文件，Clip 位置保持为保存后的 Core Project 状态。
- demo 内存工程可以不支持保存，或只提示没有 Project JSON 路径。

## 9. 错误处理

Core 拒绝移动时，常见原因包括：

- 新时间非法。
- 与同轨其他 Clip 重叠。
- 跨轨移动目标轨道类型不匹配。
- 视频时间没有对齐 Timeline edit rate。
- 找不到 Clip 或 Track。

v0.3 的最小处理：

- 捕获 `CoreError`。
- 不修改 Project JSON。
- 重新生成 ViewModel 并刷新 Scene，确保 UI 回到 Core 状态。
- 在 UI 或日志中给出可理解的失败信息。

不要在 Qt 层复制一套 Core 校验规则。Qt 层可以做基础交互约束，但最终合法性必须由 Core 决定。

## 10. 实现顺序建议

建议按以下顺序实现 v0.3：

1. 为 Clip Item 增加 `clip_id` 绑定和选中样式。
2. 在 Qt Timeline 中实现单选状态。
3. 实现拖动视觉反馈，拖动结束时生成移动意图。
4. 增加 `movix.app` 最小协调者，接收移动意图并调用 `TimelineEditor.move()`。
5. 移动成功后重新生成 ViewModel 并重建 Scene。
6. 增加 v0.3.5 显式 Project JSON 保存动作。
7. 补充最小契约测试或 smoke test。

如果第 3 步涉及像素到时间转换，Qt 层可以用像素坐标做临时反馈，但提交前必须用精确有理数或整数计算出对齐 Timeline `edit_rate` 的 `Time`，再进入 Core。

## 11. 验收标准

v0.3 完成时，应满足：

1. 可以打开一个 Project JSON 并显示 Timeline。
2. 可以点击选择一个 Clip。
3. 可以拖动该 Clip 到新的开始时间。
4. 移动提交必须调用 `TimelineEditor.move()`。
5. Core 拒绝的移动不会污染 UI 或 Project JSON。
6. 协调者不依赖 PySide6，`movix.ui.qt` 不直接调用 `TimelineEditor.move()`。
7. 移动成功后 Scene 显示来自重新生成的 ViewModel。
8. 显式保存后的 Project JSON 反映移动后的 Core Project。
9. 重新打开保存后的 Project JSON，Clip 位置与保存前一致。
10. `movix.core` 和 `movix.compiler` 不引入 PySide6 依赖。
11. QGraphicsItem 不是工程数据源。

## 12. 验收结果

v0.3 已完成以下验收：

- `python -m pytest`：150 passed。
- 已完成真实 Qt 手动 smoke test：窗口打开、Clip 选择、合法拖动、Core 拒绝后的回退、dirty 标记、显式保存、重新打开后的位置保持、静态标签和表格线稳定，以及无 traceback。

## 13. 设计决策摘要

- v0.3 从“能看见工程”推进到“能移动一个 Clip 并保存工程”。
- Core 继续是工程真相。
- `ui.qt` 只发出用户意图。
- `MoveClipIntent` 属于纯 Python `movix.ui.intents`，不是 Qt 专有类型。
- `movix.app` 承担 UI 意图到 Core 编辑、ViewModel 刷新的协调边界，并且不依赖 PySide6。
- 编辑必须通过 `TimelineEditor`。
- ViewModel 每次从 Core 重新生成。
- Qt Scene 每次从 ViewModel 刷新。
- Project JSON 只能由用户显式触发，并且只能从 Core Project 保存。
- 不引入裁剪、分割、多选、undo/redo、播放头、预览、导出或 AI。
