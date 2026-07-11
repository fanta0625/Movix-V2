# Movix v2 v0.4 最小裁剪闭环计划

## 1. 文档状态

- 状态：v0.4-alpha 已完成（自动测试与真实 Qt 手动 smoke 均通过）；历史记录，双向 trim 语义以 v0.5 为准
- 前置成果：v0.3-alpha 最小可编辑 Timeline 已完成并通过自动测试和真实 Qt 手动 smoke test
- 适用范围：在既有移动与保存闭环上增加单 Clip 的非波纹裁剪

本文定义 v0.4 的 UI、app 与既有 Core 裁剪 API 的协作边界；不修改或替代 Timeline Core v0.1 的裁剪契约。

## 2. v0.4 目标

v0.4 的目标是：

> 用户选中单个 Clip 后，拖动其左或右裁剪手柄；Qt 层发出纯 Python 裁剪意图，app 层调用既有 `TimelineEditor.trim_start()` 或 `TimelineEditor.trim_end()`，随后从 Core 刷新视图并由用户显式保存工程。

最小闭环：

```text
选择 Clip
        ↓
拖动左 / 右裁剪手柄
        ↓
TrimClipStartIntent / TrimClipEndIntent
        ↓
TimelineEditor.trim_start() / trim_end()
        ↓
Core Project 更新
        ↓
重新生成 TimelineViewModel
        ↓
刷新 Qt Scene
        ↓
dirty + Ctrl+S 保存 Project JSON
```

v0.4 的价值是验证 `source_range` 和 `timeline_range` 的既有 Core 裁剪语义可以由 UI 安全驱动，而不是让 Qt item 成为裁剪数据源。

## 3. 已有 Core 裁剪契约

v0.4 必须直接复用 Core v0.1 的公开 API：

```python
editor.trim_start(clip_id, new_start=Time(...))
editor.trim_end(clip_id, new_end=Time(...))
```

参数是 Timeline 绝对时间，不是 source 时间，也不是像素坐标。

Core 语义固定如下：

- 裁剪为非波纹 `trim in place`：只改变目标 Clip，不移动其他 item。
- `trim_start` 只允许新的开始时间严格位于原 `timeline_range` 内部。MediaClip 的 `timeline_range.start` 与 `source_range.start` 同时增加相同增量，两个 range 的 end 保持不变。
- `trim_end` 只允许新的结束时间严格位于原 `timeline_range` 内部。MediaClip 的 `timeline_range.end` 与 `source_range.end` 同时增加相同增量，两个 range 的 start 保持不变。
- TextClip 没有 `source_range`，裁剪只改变其 `timeline_range` 对应边界。
- 向外扩展 Clip 不属于 v0.4；Core 应以既有错误拒绝，工程保持原状。
- Core 继续负责帧对齐、源范围、轨道重叠和原子性校验。

Qt、ViewModel 和 app 不得各自维护或提交独立的 `source_range`。

## 4. 明确范围

v0.4 只包括：

1. 已选中 Clip 的左、右裁剪手柄或等价的边缘命中区域。
2. 左手柄生成开始裁剪意图，右手柄生成结束裁剪意图。
3. 鼠标像素位置通过既有 `pixel_x_to_time()` 转换为对齐 Timeline `edit_rate` 的 `Time`。
4. 拖动期间只提供临时 Qt 视觉反馈；释放鼠标后恢复到由 Core / ViewModel 决定的位置。
5. `TimelineEditCoordinator` 调用既有 Core trim API，并返回既有 `TimelineEditResult`。
6. 裁剪成功后标记 dirty、重建 ViewModel、刷新 Scene，并复用 v0.3.5 的 `Ctrl+S` 保存。
7. 裁剪失败后保留原 Core Project、恢复 Scene，并沿用现有控制台错误输出。
8. MediaClip 和 TextClip 均可使用裁剪手柄，最终合法性由 Core 决定。

## 5. 明确非目标

v0.4 不做：

- 向外扩展 Clip。
- ripple trim、roll trim、slip、slide 或多 Clip 联动。
- 多选或批量裁剪。
- 分割。
- undo/redo。
- 新的 Project JSON 字段或保存格式。
- 播放头、预览、波形、吸附到其他 Clip 边缘。
- 在窗口内新增复杂错误面板或状态中心。

v0.4 不因实现裁剪而修改 Core 数据模型、`TimeRange` 语义或 Project JSON v0.1。

## 6. 模块边界

### 6.1 movix.core

Core 是裁剪的唯一工程真相。

负责：

- `TimelineEditor.trim_start()` 与 `TimelineEditor.trim_end()`。
- 计算 MediaClip 的 `source_range` 和 `timeline_range`。
- 校验时间、帧对齐、源边界、重叠与原子性。

v0.4 不新增 Core API，也不让 UI 直接修改 Clip、Track 或 Timeline 的内部集合。

### 6.2 movix.ui.intents

新增两个不可变纯 Python 意图，并由 `movix.ui.__init__` 明确导出：

```python
@dataclass(frozen=True, slots=True)
class TrimClipStartIntent:
    clip_id: EntityId
    new_start: Time

@dataclass(frozen=True, slots=True)
class TrimClipEndIntent:
    clip_id: EntityId
    new_end: Time
```

约束：

- 不依赖 PySide6。
- 不包含像素坐标、`QGraphicsItem`、`source_range` 或 dirty 状态。
- `new_start` / `new_end` 必须是已经映射到 Timeline 时间的 `Time`。
- 不引入含义重复的通用 `EditIntent` 基类或 `utils` 模块；当前三个意图类型保持显式。

### 6.3 movix.app

`TimelineEditCoordinator` 继续作为 UI 意图进入 Core 的唯一最小协调边界。

新增明确方法：

```python
apply_trim_start_intent(intent: TrimClipStartIntent) -> TimelineEditResult
apply_trim_end_intent(intent: TrimClipEndIntent) -> TimelineEditResult
```

处理规则：

1. 验证意图类型。
2. 调用 `project.edit_timeline(timeline_id)` 的对应 Core trim API。
3. Core 成功后将 `is_dirty` 设为 `True`，并从最新 Core Timeline 创建新的 ViewModel。
4. Core 抛出 `CoreError` 后，返回 `accepted=False` 和当前 Core 生成的 ViewModel；不得标记 dirty。
5. 不自动保存，不依赖 PySide6，不从 ViewModel 或 Qt Scene 反推工程数据。

`TimelineEditResult` 与 `save_project()` 保持不变。v0.4 不创建第二个协调者，也不引入 command history。

### 6.4 movix.ui.viewmodel

v0.4 不给 ViewModel 添加裁剪状态或手柄坐标。

理由：手柄只在 Qt 交互期、且依赖当前选择和命中测试；这些不是工程数据或稳定显示模型。裁剪成功或失败后仍完整重建 `TimelineViewModel`。

### 6.5 movix.ui.qt

Qt 层负责命中测试和临时反馈，不负责裁剪语义。

要求：

- 只有当前选中的 Clip 显示或响应左右边缘的裁剪手柄。
- 鼠标按下时优先判断是否命中裁剪手柄；未命中时保留 v0.3 的移动拖拽路径。
- 左手柄拖动时，临时改变 item 左边界，右边界保持固定；右手柄拖动时，临时改变右边界，左边界保持固定。
- 释放时用 `pixel_x_to_time()` 生成 `Time`，创建对应纯 Python trim intent，并恢复临时 item 几何。
- Scene 分别发出 `trim_start_intent_created` 或 `trim_end_intent_created`；Qt 层不直接调用 `TimelineEditor` 或保存 Project JSON。
- 无论成功或失败，example 都以协调者返回的新 ViewModel 刷新 Scene。

允许 Qt 层做基本命中测试和临时几何约束；不得复制 Core 的时间、帧对齐、source 边界或重叠校验。

## 7. 交互与边界语义

Clip 的两个 Timeline 边界使用半开区间：

```text
timeline_range = [start, end)
```

- 左手柄提交 `new_start`。
- 右手柄提交 `new_end`。
- 手柄释放在原边界、另一端或 Clip 外部时，仍应由 Core 处理为拒绝或无有效变更；Qt item 不得把临时几何当作完成结果。
- 释放后 Scene 先恢复 ViewModel 对应几何，再等待外层协调者返回新 ViewModel；不会把未提交的临时位置写入 Project JSON。
- 右裁剪后，Clip 的左侧 `x` 不变、宽度缩短；左裁剪后，右侧边界在临时反馈中保持不变，成功刷新后由新 Core `timeline_range` 决定 `x` 与宽度。

v0.4 继续使用既有的最近帧映射策略，禁止 float 工程时间进入 Core。

## 8. 示例与保存

`examples/timeline_viewer.py` 负责连接 Qt 信号与协调者：

```text
trim_start_intent_created -> apply_trim_start_intent()
trim_end_intent_created   -> apply_trim_end_intent()
```

成功路径复用 v0.3.5：

```text
成功裁剪 -> 窗口标题显示 * -> Ctrl+S -> Project.save_json(path) -> * 消失
```

拒绝路径复用现有行为：打印结构化 Core 错误、用当前 Core ViewModel 刷新 Scene、不写文件、不改变 dirty 状态。

## 9. 测试与验收

先写契约测试，再实现 Qt 交互。

自动测试至少覆盖：

1. 两个 intent 的字段、不可变性和公共导出。
2. coordinator 的开始裁剪成功：Core range 正确变化、ViewModel 刷新、dirty 变为 `True`。
3. coordinator 的结束裁剪成功。
4. coordinator 的 Core 拒绝：`accepted=False`、工程不变、dirty 不变。
5. app 不依赖 PySide6，Qt 层不直接调用 Core trim API。
6. Qt smoke：选中 Clip 后左右手柄命中、临时几何反馈、释放生成正确 intent、普通区域仍执行移动拖拽。
7. Qt 刷新后 Clip 几何来自新的 ViewModel，静态标签与表格线不消失。

完成自动测试后必须进行真实 Qt 手动 smoke test：

```powershell
python examples\timeline_viewer.py save\v0_4_smoke.json
```

手动验收：

- 选中 MediaClip 和 TextClip 后都能辨识左右裁剪手柄。
- 向内拖左、右手柄时临时视觉反馈正确。
- 释放后 Clip 只按 Core 允许的范围缩短；MediaClip 的保存结果可重新打开。
- 向外拖动或裁剪到非法边界时，工程不变、dirty 不误标、无 traceback。
- 普通区域拖动仍移动 Clip；网格和 `VIDEO` / `AUDIO` / `SUBTITLE` 标签稳定。

## 10. 实现顺序

1. 已完成：在现有 `movix.ui.intents` 中添加并导出裁剪意图，并补充 pytest 契约测试。
2. 已完成：为 `TimelineEditCoordinator` 添加两个显式处理方法及成功/拒绝测试。
3. 已完成：在 Qt Scene 中加入选中 Clip 的手柄命中与临时裁剪反馈。
4. 已完成：释放鼠标时映射像素时间并发出裁剪意图；保留普通区域移动行为。
5. 已完成：在 example 中连接意图到协调者并复用刷新、dirty 与保存。
6. 已完成：补齐 Qt smoke test，执行完整 pytest。
7. 已完成：真实 Qt 手动 smoke test 已通过；裁剪、普通移动、保存重开以及网格/轨道标签稳定。

## 11. 完成标准

v0.4 完成时，应满足：

1. Clip 裁剪只通过纯 Python intent、app 协调者和 Core trim API 发生。
2. Core 仍是 `source_range`、`timeline_range` 与合法性的唯一来源。
3. 不存在 PySide6 对 Core 或 app 的反向依赖。
4. 裁剪成功后 ViewModel 和 Scene 均从 Core 重建，工程可显式保存并重新打开。
5. 裁剪失败不会污染工程、Scene 或 dirty 状态。
6. 普通区域移动交互仍然可用。
7. 自动 pytest 与真实 Qt 手动 smoke test 均通过。