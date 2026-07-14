# Movix v2 v0.5 双向裁剪完成记录

## 1. 文档状态

- 状态：v0.5-alpha 已完成（自动测试与真实 Qt 手动 smoke 均通过）；历史记录，当前编辑历史以 v0.6 为准
- 前置成果：v0.4-alpha 最小裁剪闭环已完成，并通过自动测试和真实 Qt 手动 smoke
- 适用范围：扩展既有单 Clip、非波纹裁剪，使 Clip 的左右 Timeline 边界均可向内缩短或向外扩展

本文定义 v0.5 的目标、Core 语义、模块边界和验收顺序。`docs/core/TIMELINE_CORE_V0_1.md` 与 `docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md` 已同步为双向裁剪契约。

## 2. 决策

v0.5 优先实现双向裁剪，优先级高于 undo/redo。

继续复用既有公开 API：

```python
editor.trim_start(clip_id, new_start=Time(...))
editor.trim_end(clip_id, new_end=Time(...))
```

不新增 `extend_start()`、`extend_end()` 或 UI / app 的新 intent、协调者方法。API 表达的是修改指定边界；向内或向外由新边界相对原边界的位置决定。

因此，既有 `TrimClipStartIntent`、`TrimClipEndIntent`、`TimelineEditCoordinator` 和 Scene 信号保持不变。UI 继续只提交对齐后的 Timeline 绝对时间，Core 是范围与合法性的唯一真相。为避免鼠标轻微越过素材尾或相邻 Clip 后整次手势回弹，app 协调器可根据当前 Project 把向外目标保守收敛到 Timeline 0、Source 0、已知 Source duration 或同轨相邻边界；收敛后的目标仍必须交给 Core 最终验证，不改变 `TimelineEditor` 对直接非法调用的原子拒绝语义。

## 3. Core 双向裁剪语义

裁剪保持非波纹 `trim in place`：只改变目标 Clip，不移动同轨或其他轨道的 item。

所有 Clip 使用半开 Timeline 范围：

```text
timeline_range = [start, end)
```

`trim_start(clip_id, new_start)` 改变左边界，并始终保持右边界不变；`trim_end(clip_id, new_end)` 改变右边界，并始终保持左边界不变。新的边界必须仍使范围严格为正。

### 3.1 MediaClip

MediaClip 的 `source_range.duration` 必须持续等于 `timeline_range.duration`。左、右边界按相同 Timeline / Source 偏移同步改变：

| 操作 | Timeline | Source |
| --- | --- | --- |
| 左侧向内缩短 | `timeline_range.start` 更晚 | `source_range.start` 同步更晚 |
| 左侧向外扩展 | `timeline_range.start` 更早 | `source_range.start` 同步更早 |
| 右侧向内缩短 | `timeline_range.end` 更早 | `source_range.end` 同步更早 |
| 右侧向外扩展 | `timeline_range.end` 更晚 | `source_range.end` 同步更晚 |

等价地，令 `delta = new_start - old_start`：`trim_start()` 的 Source start 和 Timeline start 都加 `delta`，两个 end 不变。令 `delta = new_end - old_end`：`trim_end()` 的 Source end 和 Timeline end 都加 `delta`，两个 start 不变。

### 3.2 TextClip

TextClip 不包含 `source_range`。两个 API 只改变对应的 `timeline_range` 边界，仍受 Timeline 边界、正时长、同轨重叠和 Timeline 帧对齐约束。

## 4. Core 拒绝与原子性

Core 必须继续完整成功或工程完全不变。向外扩展不再因方向本身返回 `unsupported_operation`，但以下情况仍必须拒绝：

1. 左侧扩展后 `timeline_range.start < Time.zero()`。
2. MediaClip 左侧扩展后 `source_range.start < Time.zero()`。
3. MediaClip 右侧扩展超过已知 AssetStream `duration`；未知源时长不构成该项拒绝理由。
4. 任意方向裁剪后与同一 Track 的其他 Clip 重叠。
5. 视频 Timeline 边界不对齐 Timeline `edit_rate`，或 MediaClip 的源边界不对齐既有视频帧 / 音频采样点规则。
6. 新边界与另一边界相等或越过，形成零长度或负时长范围。

实现应复用既有校验和错误代码语义：时间 / 范围问题使用 `invalid_time` 或 `invalid_time_range`，源越界使用 `source_out_of_bounds`，同轨冲突使用 `clip_overlap`，对齐问题使用 `frame_misaligned`。不要为了方向增加新的错误码。

## 5. 模块边界

### 5.1 movix.core

- 修改 `TimelineEditor.trim_start()` 与 `trim_end()` 的方向限制和 range 计算。
- 复用既有 MediaClip、Track、AssetStream、帧率与采样率校验。
- 不改 `Project JSON v0.1`、`TimeRange`、实体数据模型或公开 API 签名。

### 5.2 movix.ui.intents 与 movix.app

- 不新增或修改裁剪 intent 的字段。
- 不新增协调者方法；既有方法对有实际扩展空间的向外过量 intent 做保守边界收敛，随后继续委托 Core，并在成功 / 拒绝后重建 ViewModel。
- 不引入 undo/redo、命令历史或扩展专用状态。

### 5.3 movix.ui.qt

- 复用 v0.4 的左、右手柄、`pixel_x_to_time()` 与 trim intent 信号。
- 允许手柄临时向外反馈；不得在 Qt 中预先复制 Timeline、Source、重叠或对齐校验。
- app 将有剩余空间的过量向外手势收敛到保守合法边界；成功后从 Core / ViewModel 刷新。没有扩展空间或 Core 最终仍拒绝时恢复原几何并沿用结构化控制台错误。
- 普通区域拖动继续生成 `MoveClipIntent`。

## 6. 明确非目标

v0.5 不做：

- ripple trim、roll trim、slip、slide 或多 Clip 联动。
- 多选、批量裁剪、吸附、分割或播放头。
- undo/redo、命令历史或新的协调者。
- 新 Project JSON 字段、保存格式升级或迁移。
- Qt Scene 自行维护 Source range、Project 副本或最终合法性。

## 7. 测试与验收

先修改 Core 契约文档，再写 Core 契约测试，然后实现 Core；Core 测试通过前不修改 Qt 手柄逻辑。

自动测试至少覆盖：

1. MediaClip 左、右向内与向外时 Timeline / Source range 的同步变化。
2. TextClip 双向变化只影响 Timeline range。
3. Timeline 0、Source 0、已知 Source duration、同轨重叠、零长度和帧 / 采样点不对齐均被拒绝且原子。
4. 未知 Media source duration 的右扩展不因未知上界被拒绝。
5. API、intent 与协调者接口没有变化；app 不依赖 PySide6，Qt 不直接调用 Core。
6. Qt smoke：左右手柄向内与向外均能提供临时反馈并生成原有 trim intent，普通区域仍移动。
7. 内缩后可恢复原边界；有实际扩展空间的过量向外手势停在素材或相邻 Clip 的保守边界，并只记录一次可撤销编辑。
8. 成功 / 拒绝后 Scene 由 Core ViewModel 刷新，保存并重开 Project JSON 保持合法工程。

完成自动测试后必须执行真实 Qt 手动 smoke：

```powershell
python examples\timeline_viewer.py save\v0_5_smoke.json
```

手动检查：

- MediaClip 左、右向内和向外均在合法范围内生效。
- 有实际扩展空间时，拖过 Source 0、已知源结尾、Timeline 0 或同轨相邻边界会停在保守合法帧；完全没有扩展空间或 Core 最终拒绝时恢复原状且不误标 dirty。
- TextClip 双向裁剪正常，普通区域移动仍可用。
- Ctrl+S 后重开工程，双向裁剪结果存在。
- 网格与 `VIDEO` / `AUDIO` / `SUBTITLE` 标签稳定，控制台无 traceback。

## 8. 实现顺序

1. 已完成：更新 Core 规格和 Python API 契约，裁剪从仅向内改为双向边界修改。
2. 已完成：添加 / 更新 Core 裁剪契约测试，覆盖范围同步、边界、重叠、对齐与原子性。
3. 已完成：实现 `TimelineEditor.trim_start()` 和 `trim_end()` 的双向范围计算及既有校验复用。
4. 已完成：运行 Core 与完整 pytest；确认 intent 和协调者接口无需变更。
5. 已完成：增加 Qt 向外拖动的 smoke 测试，保持普通移动测试。
6. 已完成：确认 example 的既有拒绝提示适用于范围错误，执行完整 pytest。
7. 已完成：真实 Qt 手动 smoke 已通过，双向裁剪、普通移动、保存重开和静态网格/标签均正常。
8. v0.8.3 最终验收补充：修复短 Clip 向外过量拖拽整次回弹；真实 `QGraphicsView` 回归覆盖内缩、恢复原边界、素材尾收敛、同轨相邻边界和 undo。
