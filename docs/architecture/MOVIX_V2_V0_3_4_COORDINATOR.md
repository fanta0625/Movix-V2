# Movix v2 v0.3.4 最小编辑协调者设计

## 1. 文档状态

- 状态：v0.3.4-alpha 已实现
- 前置成果：v0.3.3 已完成 Clip 选择、拖动视觉反馈和移动意图生成
- 适用范围：把 UI 移动意图接入 Core 编辑，并刷新显示数据

本文只定义 v0.3.4 的最小协调边界，不定义完整应用框架，也不新增 Core 编辑语义。

## 2. 核心目标

v0.3.4 的目标是打通内存中的最小编辑链路：

```text
MoveClipIntent
        ↓
TimelineEditor.move()
        ↓
重新生成 TimelineViewModel
        ↓
Qt Scene 显示最新 ViewModel
```

v0.3.4 验证的核心原则是：

```text
用户操作可以来自 UI，但工程真相只能来自 Core Project。
```

## 3. 模块边界

v0.3.4 建议引入最小 `movix.app` 组装层。

依赖方向：

```text
movix.app -> movix.core
movix.app -> movix.ui.viewmodel
movix.app 不应依赖 PySide6
movix.ui.qt 不应直接调用 TimelineEditor.move()
```

`MoveClipIntent` 不应长期放在 `movix.ui.qt` 中。它是 UI 意图，不是 Qt 专有类型。v0.3.4 实现前应将它上移到纯 Python 模块，例如：

```text
src/movix/ui/intents.py
```

这样 `movix.ui.qt` 可以生成 intent，`movix.app` 也可以消费 intent，而不会让 `movix.app` 导入 PySide6。

## 4. 最小协调者职责

最小协调者负责：

1. 持有 `Project` 和当前 `timeline_id`。
2. 接收 `MoveClipIntent`。
3. 调用 `project.edit_timeline(timeline_id).move(...)`。
4. 移动成功后，从最新 Core Timeline 重新生成 `TimelineViewModel`。
5. 移动失败时返回 Core 错误，并提供从当前 Core 状态生成的 `TimelineViewModel`。

最小协调者不负责：

- 绘制 Qt Scene。
- 保存 Project JSON。
- 解释 QGraphicsItem 坐标。
- 复制 Core 的重叠、轨道类型或帧对齐校验。

## 5. 推荐最小 API 形状

v0.3.4 使用一个很薄的 session/coordinator 对象：

```python
coordinator = TimelineEditCoordinator(
    project=project,
    timeline_id=timeline_id,
)

result = coordinator.apply_move_intent(intent)
```

`result` 至少应表达：

```text
accepted: bool
view_model: TimelineViewModel
error: CoreError | None
```

调用方拿到 `result.view_model` 后，再调用 Qt View 或 Scene 的刷新方法。刷新动作发生在外层 glue code，不发生在 Core 或 ViewModel 内部。

## 6. 成功流程

移动成功时：

1. Core 接受 `TimelineEditor.move()`。
2. Project 内存状态更新。
3. 重新生成 `TimelineViewModel`。
4. Qt Scene 使用新的 ViewModel 重建显示。
5. Project JSON 文件不自动保存。

v0.3.4 只要求内存工程可编辑，不要求持久化。保存动作留到后续步骤。

## 7. 失败流程

移动失败时：

1. 捕获 `CoreError`。
2. 不保存 Project JSON。
3. 不保留拖动期间的临时 item 位置。
4. 从当前 Core Project 重新生成 `TimelineViewModel`。
5. 调用方用该 ViewModel 刷新 Scene，使 UI 回到 Core 状态。

Qt 层可以展示错误信息，但不能绕过 Core 再尝试自行修正工程。

## 8. v0.3.4 非目标

v0.3.4 不做：

- 保存按钮。
- 自动保存 Project JSON。
- undo/redo。
- 跨轨拖动。
- 裁剪、分割、多选。
- 播放头、预览、导出。
- AI Planner。

这些能力不要以“顺手实现”的方式混入最小协调者。

## 9. 测试和验收

自动测试至少覆盖：

1. 合法 `MoveClipIntent` 会修改 Core Project，并返回新的 `TimelineViewModel`。
2. Core 拒绝移动时返回错误，Project 状态不被污染。
3. 协调者不依赖 PySide6。
4. `movix.ui.qt` 不直接调用 `TimelineEditor.move()`。
5. Project JSON 不会在 v0.3.4 自动保存。

涉及 Qt 刷新后的交互表现，仍需要手动 smoke test：

```powershell
python examples\timeline_viewer.py
```
