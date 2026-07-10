# Movix v2 v0.6 可撤销编辑基础设施计划

## 文档状态

- 状态：实现已完成，自动测试通过；待真实 Qt 手动 smoke 验收
- 前置成果：v0.1 至 v0.5 已完成；move、双向 trim、显式保存、dirty 与 Qt 编辑闭环均已验收
- 范围：单 Timeline 的 move、`trim_start`、`trim_end` 可撤销编辑

## 目标与模块边界

```text
UI Intent -> movix.app -> movix.editing -> movix.core
```

新增纯 Python 包：

```text
src/movix/editing/
├── __init__.py
├── commands.py
├── history.py
└── session.py
```

`core` 不实现 undo/redo，也不依赖 editing、app 或 UI。`editing` 只依赖标准库和 core，禁止 PySide6、ViewModel、QGraphicsItem、UI intent 与 app。app 负责 intent 适配、保存与刷新；Qt 只生成 intent、接收 ViewModel。

不新增第三方依赖：本能力是平台无关的领域历史，GUI 命令栈会污染边界。

初期支持 move（含跨轨）、`trim_start`、`trim_end` 的内存 undo/redo、redo 分支和保存基线。不做 split/delete 历史、跨会话持久化、事务、连续编辑合并、AI 批量历史、完整工具栏或历史面板。

## 命令与历史数据

命令和 HistoryEntry 必须为不可变、`slots=True` 的纯领域数据。例如：

```python
@dataclass(frozen=True, slots=True)
class ClipEditState:
    track_id: EntityId
    timeline_range: TimeRange
    source_range: TimeRange | None

@dataclass(frozen=True, slots=True)
class MoveClipCommand:
    timeline_id: EntityId
    clip_id: EntityId
    before: ClipEditState
    after: ClipEditState
```

另有 `TrimClipStartCommand`、`TrimClipEndCommand` 与持有命令的 `HistoryEntry`。每条 entry 保存 Timeline/Clip/Track ID、操作类型、前后 Timeline 边界及 MediaClip 前后 Source 边界（TextClip 为 `None`）。不得保存 float、像素、Qt 状态、选择状态、ViewModel、Scene 快照、closure、callback、TimelineEditor 或 Core 内部集合引用。

正向回放使用 `after`，逆向回放使用 `before`，且只能调用既有 API：

- `TimelineEditor.move(clip_id, new_start=..., target_track_id=...)`
- `TimelineEditor.trim_start(clip_id, new_start=...)`
- `TimelineEditor.trim_end(clip_id, new_end=...)`

`source_range` 是领域快照和回放后断言依据；不得直接替换 Clip/Track。新编辑在 Core 调用前捕获 before，成功后捕获 after 并记录 entry。`before == after` 是 no-op：不写 entry、不改变 cursor 或 dirty、不清 redo。

## History、分支与保存基线

`EditHistory` 的 `cursor` 是已应用 entry 数：`cursor=0` 时全为 redo，`cursor=len(entries)` 时全已应用。`saved_cursor: int | None`：新 Session 为 0；文件成功保存后设为当前 cursor；唯一 dirty 规则为：

```text
is_dirty = saved_cursor is None or cursor != saved_cursor
```

`can_undo = cursor > 0`，`can_redo = cursor < len(entries)`。记录新 entry 时：丢弃 `entries[cursor:]`；若 `saved_cursor > cursor`，基线位于被清除 redo 分支，设为 `None`；追加 entry 并递增 cursor。故 undo 后新编辑必清 redo，若保存状态已不可达，工程持续 dirty 至再次保存。

undo 先逆向回放 `entries[cursor - 1]`，成功后 cursor 减一；redo 先正向回放 `entries[cursor]`，成功后 cursor 加一。Core 拒绝时 Project、entries、cursor、saved_cursor 必须全部不变。

## TimelineEditSession 与 app

`TimelineEditSession` 持有 Project、绑定 Timeline ID 与 EditHistory，不持有 UI。它执行三种编辑、记录 entry、执行 undo/redo，暴露 `can_undo`、`can_redo`、cursor、saved_cursor、派生 `is_dirty`，并只提供在文件成功写入后调用的 `mark_saved()`。

Session 结果是纯 Python 的成功/拒绝与可选 `CoreError`，不含 ViewModel；不负责路径、`Project.save_json()`、窗口、快捷键或 Scene。每次操作按 clip ID 读取当前 Clip/Track，构造 `ClipEditState`；回放前应验证实际状态和预期 before/after 一致，不一致时拒绝且 history 不变。

`TimelineEditCoordinator` 改为 Session 适配层：三种 intent 转调 Session；`is_dirty` 委托 Session 并移除 `_is_dirty`；`save_project()` 成功后才 `mark_saved()`；新增 `undo()`/`redo()`，成功或拒绝均重建 ViewModel。Qt Scene 不直接调用 Core/editing。example 将接入最小 Ctrl+Z/Ctrl+Shift+Z；不新增工具栏。

## 测试与验收

1. move、左右 trim 的执行/undo/redo；MediaClip Timeline/Source 与 TextClip Timeline 正确。
2. 跨轨 move 可 undo 回原轨、redo 回目标轨。
3. 初始、编辑、保存、undo、redo 的 cursor、能力标志与 dirty。
4. undo 后新编辑清 redo；基线在被清分支时保持 dirty。
5. Core 拒绝的新编辑或回放，Project 与 History 原子不变。
6. no-op 不创建历史、不改变 dirty、不清 redo。
7. 回放只走 TimelineEditor；editing/app 无 PySide6；entry 无 UI/closure/快照字段。
8. app 每次成功或拒绝重建 ViewModel；Project JSON 不保存历史，重开为空历史和干净基线。

若接入 example 快捷键，自动测试后须真实 Qt smoke：编辑、undo、redo、保存、重开、redo 分支清除、Scene 刷新且无 traceback。

## 已确认的实现决策

1. 回放状态不一致时，使用新的纯 Python、结构化 editing 回放冲突错误；不伪造或复用 `CoreError` 错误码。
2. 在 `examples/timeline_viewer.py` 接入最小 Ctrl+Z/Ctrl+Shift+Z；不新增工具栏。
3. `EditHistory.entries` 公开为不可变 tuple，供调试和测试读取；外部不得修改历史。

## 关键决策

- undo/redo 是独立 editing 基础设施，不是 Core 或 Qt 协调器临时逻辑。
- 历史只保存可移植领域数据及可重放语义。
- dirty 从 cursor 与保存基线派生，不再是独立 bool。
- 回放只走 TimelineEditor，继承 Core 校验、错误与原子性。
- 历史不进入 Project JSON；重开工程即新建干净 Session。
