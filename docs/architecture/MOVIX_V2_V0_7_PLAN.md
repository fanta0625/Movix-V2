# Movix v2 v0.7 结构性编辑可撤销闭环计划

## 文档状态

- 状态：已完成；自动测试与真实 Qt smoke 均已通过。
- 前置成果：v0.1 至 v0.6 已完成。Core 已有确定性 `TimelineEditor.split(..., right_clip_id=...)`、严格原子 `merge_split()` 与 `delete_clip()`；`movix.editing` 已支持 move、双向 trim、delete、split 的平台无关 undo/redo、redo 分支和保存基线。
- 本阶段定位：为 delete 与 split 建立可撤销、可重放、可移植的结构性编辑闭环。它是 v0.6 单 Clip 属性编辑历史的自然后续，不拆分为 `V0_7_1`、`V0_7_2` 等独立设计文档。
- 真实来源：本计划已确认 v0.7 的设计方向；确定性 `right_clip_id` 与严格 `merge_split()` 已实现，并由 Core 规格、Python API 契约和契约测试固定。其余 v0.7 行为仍以本计划、后续契约测试和实现为准。

## 1. 目标、非目标与验收边界

### 1.1 目标

1. delete 能 undo/redo，并精确恢复被删 Clip 的类型、稳定 ID、所有领域字段、原 Track 及 Track 内 Item 顺序。
2. split 能 undo/redo；同一条 history entry 每次 redo 都使用确定的右侧 Clip ID，而非重新随机生成。
3. split 的“两实体变一实体”回放是 Project 级原子操作：任何冲突或 Core 拒绝均不留下半完成工程。
4. `HistoryEntry` 只保存可移植、不可变的领域数据；回放只调用公开 `TimelineEditor` API。
5. 保留 v0.6 的 cursor、redo 分支和 `saved_cursor` 语义；失败的正向编辑、undo 或 redo 不改变 Project、entries、cursor 或 `saved_cursor`。
6. 建立从纯数据 UI intent、app 协调、ViewModel 重建到最小 Qt 交互的验收边界。

### 1.2 非目标

- 不在本阶段持久化 history，或将 history 写入 Project JSON。
- 不引入通用事务、批量编辑、连续编辑合并、历史面板、ripple delete、通用 merge、协作并发合并或跨会话 undo/redo。
- 不让 editing 直接替换 `Project`、`Timeline`、`Track` 或 Clip 内部集合；不使用 Core 私有方法或私有字段回放。
- 不让 Qt、`TimelineViewModel`、QGraphicsItem、像素坐标、选择态、closure、callback 或 UI 临时状态进入 `HistoryEntry`。
- 不在本设计任务中改代码、改契约、加测试或新增依赖。

## 2. 模块边界与总链路

```text
Qt / 其他平台 UI
  └─ 纯领域 Intent（Clip ID、Timeline 绝对 Time）
       └─ movix.app
            └─ movix.editing（HistoryEntry + 回放前置校验）
                 └─ movix.core.TimelineEditor（唯一写入工程的入口）
                      └─ Project
            └─ 从 Project 重建 TimelineViewModel
                 └─ Qt Scene / 其他平台视图
```

- `movix.core` 继续是工程真相，负责所有结构变换、领域校验与单操作原子性；它不依赖 editing、app 或 UI。
- `movix.editing` 只依赖 Core 与标准库。它拥有 history 语义、冲突检测和何时推进 cursor，但不拥有工程数据的写入捷径。
- `movix.app` 将 intent 适配到 Session，在每个成功或拒绝结果后从 Project 重建 ViewModel；它不把 UI 状态写入 history。
- `movix.ui.viewmodel` 只由最新 Core Timeline 投影布局数据，不缓存可编辑工程真相。
- Qt 只负责把用户操作转换为领域 intent、显示刷新后的 ViewModel 与管理临时选择/拖拽反馈。移动端或其他 UI 可发出同义 intent，不复用 Qt 实现。

## 3. 已确认的 API 结论与最小 Core 变更

`Track.items` 已由 Core 固定按 `(timeline_range.start, item.id)` 规范化排序。虽然现有插入 API 在 editor 层追加候选 Item，Track 构造时会恢复这一唯一的规范顺序。因此 delete undo 只要以原稳定 ID、原 `timeline_range` 和完整 ClipSnapshot 插回原 Track，就会恢复完全相同的可观察顺序；**不得**添加 `index` 参数、`TrackPlacement.item_index` 或第二套手工顺序语义。

delete 的回放现有公开 insert/delete API 已足够。split 仍有确定性 ID 与原子逆操作两个缺口。以下是已确认、待实现时同步写入两份 Core 契约文档和 Core 契约测试的最小公开变更；本计划本身不替代这些改动。

| 拟议 API 变更 | 解决的问题 | 关键契约 |
| --- | --- | --- |
| `split(clip_id, at, *, right_clip_id: EntityId | None = None)` | redo 固定重放同一个右侧 ID | `None` 保持当前自动生成行为；显式 ID 必须合法、与左侧 ID 不同且在 Timeline 内可用；成功时 `SplitResult.right.id == right_clip_id`。 |
| 新增严格的 `merge_split(left_clip_id, right_clip_id) -> TimelineItem` | split undo 不得以“删除右侧，再扩展左侧”造成半完成 Project | 只接受同 Track、相邻且规范顺序为 left/right、类型及复制字段一致、Timeline 范围连续（Media 的 source_range 也连续）的 split-compatible pair；Core 不声称能验证其历史来源。原子地移除右侧并把左侧恢复为合并范围，左侧 ID 保持不变。任何不满足条件的情况均拒绝且 Project 不变。 |

`merge_split` 是 split 的严格结构性逆操作，不应在 v0.7 扩展为用户可对任意相邻 Clip 使用的通用剪辑 merge。editing 在调用它之前仍须检查 history 快照；Core 的严格校验是第二道防线和跨调用方的契约。

## 4. 平台无关领域数据模型

### 4.1 快照原则

历史记录的是领域值，不记录 Python/Core 对象引用或 UI 对象。推荐新增不可变、`slots=True` 的纯数据 DTO（名称仅为实现建议）：

```text
ClipSnapshot
  clip_kind: "media" | "text"
  clip_id: EntityId
  name: str
  metadata: 深度不可变、JSON 可表示的值
  timeline_range: TimeRange
  media 时：asset_id、stream_id、source_range、conform
  text 时：text

```

`ClipSnapshot` 必须足以仅通过 `insert_media_clip()` 或 `insert_text_clip()` 重建同类型、同 ID、同可观察领域字段的实体。metadata 必须在记录时复制并冻结为 JSON 领域值，不能保存对实体 metadata 的可变引用。`Time` 与 `TimeRange` 继续是精确值对象，禁止 float。

metadata 使用 editing 内部的递归冻结 JSON 树：`freeze_json()` 将 dict/list 等普通 JSON 值转为不可变、可比较的树；`thaw_json()` 在调用 Core insert API 前恢复为普通 JSON metadata。不得直接保存 `MappingProxyType`、可变 dict/list 或 Core 实体上的 metadata 引用。Track 内 Item 顺序同样是 Project JSON 和 `Track.items` 的可观察状态，但由既有排序不变量唯一推导，不属于 history 数据。

### 4.2 Delete 命令

```text
DeleteClipCommand
  timeline_id
  track_id
  deleted: ClipSnapshot
```

执行 delete 前，Session 读取完整 snapshot 与所在 Track ID；调用 `TimelineEditor.delete_clip(deleted.clip_id)` 成功后才写入 entry。

- undo 前置条件：被删 ID 不存在、目标 Track 存在；随后按 snapshot 类型调用公开 insert API，传入原 ID、字段和 Track ID。Core 的规范排序与重叠校验决定最终合法状态。
- redo 前置条件：该 Clip 与 snapshot 完整一致且位于记录的 Track；随后调用 `delete_clip()`。
- 插入或删除被 Core 拒绝时，不推进 cursor；不清 redo 分支；不修改保存基线。

history conflict 只校验参与实体的完整 snapshot 与 Track ID，不保存完整 Track 序列或相邻锚点。无关 Clip 的外部修改不应阻断历史；目标 Clip 被修改、移动、替换或缺失时才冲突。Core 仍负责最后的重叠、ID 和结构校验，拒绝时不得“尽力插入”。

### 4.3 Split 命令

```text
SplitClipCommand
  timeline_id
  track_id
  split_at: Time
  before: ClipSnapshot
  left_after: ClipSnapshot
  right_after: ClipSnapshot
```

其中 `left_after.clip_id == before.clip_id`，`right_after.clip_id` 是首次正向 split 成功后由 Core 返回并永久记录的稳定 ID；左右实体在同一 Track 内按既有规范排序相邻。`left_after` 与 `right_after` 都保存，而非只保存分割时间，因为它们同时是多实体冲突检测和实现/跨平台测试的完整领域依据。

- 首次执行：Session 读取 `before` 与位置，调用现有形式的 `split()`；从 `SplitResult` 读取左右实体构建 after snapshots 并记录 entry。首个自动生成的右侧 ID 因而成为该 entry 的事实。
- redo：验证 `before` 与 Track ID 精确匹配，调用 `split(before.clip_id, split_at, right_clip_id=right_after.clip_id)`；Core 单操作创建预期的两个实体，再验证返回值与两个 after snapshots 一致。
- undo：验证左右 after snapshots 与 Track ID 精确匹配，调用 `merge_split(left_after.clip_id, right_after.clip_id)`；Core 单操作恢复 `before`。不得用 `delete_clip(right)` 加 `trim_end(left)` 模拟。

split 的正向首次执行无需由 UI 分配 ID；redo 必须由 history 提供第一次得到的右侧 ID。这样保留现有自动 ID 的常规 Core 调用体验，同时使历史回放可确定、可跨平台描述。

## 5. 原子性、冲突和保存基线

### 5.1 统一不变量

对每一次 delete、split、undo 或 redo，结果只能是：

```text
成功：Project 完整到达目标领域状态；随后 history 完整推进一次。
失败：Project、entries、cursor、saved_cursor 都与操作前完全相同。
```

`is_dirty` 仍且仅仍由下式派生：

```text
is_dirty = saved_cursor is None or cursor != saved_cursor
```

`HistoryEntry` 不持有 `saved_cursor`；保存成功后由 Session 的既有 `mark_saved()` 记录当前 cursor。历史仍不进入 Project JSON，重新打开工程时历史为空且保存基线为 0。

### 5.2 正向编辑

1. Session 以只读方式捕获执行前 snapshot 与 Track ID；此步失败即拒绝，无历史变化。
2. Session 调用**一个**公开 Core mutator。Core 先完成所有校验，再提交完整替换；失败时 Project 不变。
3. 成功后，Session 从返回值或只读 Project 捕获实际 after snapshot；只有此时才 `history.record()`。
4. `record()` 的 redo 截断、`saved_cursor=None` 规则沿用 v0.6，且绝不提前于 Core 成功执行。

delete 不是 no-op；split 只要 Core 接受就必然产生结构变化。若未来某个结构命令可能产生 no-op，必须沿用 v0.6 的“不记录、不清 redo、不改变 dirty”规则。

### 5.3 Undo / redo 回放

1. 从 history 取候选 entry，但不先移动 cursor。
2. 只读校验所有参与实体的完整 snapshot 与 Track ID。缺失或不一致返回结构化 `EditingError(code="history_conflict")`，不调用 Core；无关 Clip 的变化不构成 conflict。
3. 调用一个公开、原子的 `TimelineEditor` 操作。Core 拒绝则透传 `CoreError`，Project 和 history 都不变。
4. 仅当 Core 成功返回且目标 snapshot 与 Track ID 匹配时，调用 `complete_undo()` 或 `complete_redo()`；`saved_cursor` 不变。

这条顺序同时覆盖外部 Core 修改、ID 占用、Track 被删除、类型/范围不匹配与 merge 条件不成立。特别是 split undo 必须拒绝不完整或被编辑过的左右 pair，而不是删除其中一侧后再报错。

## 6. 阶段子章节

### v0.7.1 Delete undo/redo

- 状态：editing/app 的纯数据 delete 历史、`DeleteClipIntent` 与 Coordinator 适配已完成；Qt Delete 交互留待 v0.7.3。
- 复用既有的 `delete_clip()`、`insert_media_clip()` 与 `insert_text_clip()`；不增加 Clip 插入 index。
- editing 增加完整 `ClipSnapshot`、递归 `freeze_json()` / `thaw_json()` 与 `DeleteClipCommand`；Session 增加 delete 正向执行和回放。
- 引入 `DeleteClipIntent`（只含 `clip_id`），app 负责适配和 ViewModel 重建。
- 不改变删除的非 ripple 领域语义；只删除目标 Clip，不删除 Track，不移动其他 Clip。

### v0.7.2 Split undo/redo

- 状态：Core、editing/app 的确定性 split 历史、`SplitClipIntent` 与 Coordinator 适配已完成；不接入 Qt split 交互。
- 按已确认的 Core API 实现显式 `right_clip_id` 的 split 重放能力和严格、原子的 split 逆操作。
- editing 增加 `SplitClipCommand`、多实体前置校验和 Session 的 split/undo/redo。
- 引入 `SplitClipIntent`（`clip_id`、`at: Time`）；其 `at` 永远是 Timeline 绝对时间。
- 不实现通用 Clip merge、自动 ripple、批量 split 或跨 Track split。

### v0.7.3 App、ViewModel、Qt 交互与验收

- 状态：已完成；选中 Clip 的 Delete 键 intent、example 协调、自动测试与真实 Qt smoke 均已通过。split 不接入 Qt。
- Coordinator 将两个纯数据 intent 委托给 Session，统一返回由当前 Project 重建的 ViewModel；拒绝也要重建，避免显示陈旧状态。
- ViewModel 不增加历史存储或可编辑副本，只投影 split/delete 后的 Track 与 Clip。
- Qt 在本阶段只将选中 Clip 的 Delete 键转换为 `DeleteClipIntent`；delete 成功后清除选择，并继续保持 Ctrl+Z / Ctrl+Shift+Z 的既有入口。
- split 仅交付 `SplitClipIntent`、app 协调和自动测试，不接入 Qt 手势、快捷键或菜单。当前没有 playhead 或时间选择领域模型，Qt 不得凭空决定 split 的 `at`；以后该领域输入稳定后再设计用户可理解的入口。
- 像素只可在未来 UI 事件边界转换为领域 `Time`，不得进入 editing/history；选择态始终归 Qt，且不写入 history。

## 7. 测试与验收计划

实现阶段必须在代码改动同一任务中同步更新契约文档和以下测试；本设计任务不新增测试。

| 层级 | 必须覆盖的自动测试 |
| --- | --- |
| Core | delete 后以原 ID、字段和原 `timeline_range` 重新插入时恢复既有规范排序；split 显式右侧 ID、重复/非法 ID 拒绝及默认自动 ID 兼容；严格 `merge_split` 对 MediaClip 与 TextClip 的恢复；不同 Track、不相邻、范围不连续、字段不一致、已编辑 pair 的拒绝及 Project 不变。 |
| editing | MediaClip 与 TextClip 的 delete/split 执行、undo、redo；同一 split entry 多次 redo 的右侧 ID 恒定；完整 snapshot（冻结 metadata、引用、text、conform、source/timeline range）恢复；`freeze_json()` / `thaw_json()` 的不可变、可比较与恢复正确性；外部无关 Clip 变化不阻断历史，参与实体变更、缺失或换轨则冲突；Core 拒绝时 Project、entries、cursor、saved_cursor 全不变；redo 分支、保存基线和 dirty 延续 v0.6；history 条目不含 UI、float、closure、ViewModel 或 Core 私有引用。 |
| app | 两种 intent 类型校验与 Session 委托；成功和拒绝均由 Project 重建 ViewModel；save 成功才更新基线；delete/split/undo/redo 后 `can_undo`、`can_redo`、dirty 与错误传播正确；app 不绕过 Session 或直接写 Core 集合。 |
| UI / ViewModel | Delete 键只对选中 Clip 创建 `DeleteClipIntent`；delete、undo、redo 后 Scene 与 ViewModel 一致且选择态不引用已删 Clip；split 仅测试纯 intent/app 语义，不测试不存在的 Qt split 交互；offscreen 测试不能代替人工视觉验收。 |

若 v0.7.3 接入 Qt，自动测试后必须执行真实 Qt smoke：

```powershell
python examples\timeline_viewer.py
```

人工检查：窗口正常打开；选中 MediaClip/TextClip 后 Delete 键删除、undo、redo 与重复 redo 后显示稳定；Ctrl+Z/Ctrl+Shift+Z、保存、undo 后另行编辑清除 redo 分支；ViewModel/Scene 刷新不残留已删 Clip，成功 delete 后选择被清除；静态网格和文字不消失；控制台无 traceback。本阶段不手动验收 Qt split 入口。若 PySide6 缺失，Qt 自动测试可标记跳过，但真实 Qt smoke 仍是交付前必须补做的验收。

## 8. 推荐设计与关键权衡

推荐选择“显式领域快照 + Core 原子结构操作”，而不是保存 Project/Track 副本或以多次 API 调用拼接回放。

- 优点：ID、范围、媒体引用、文本、metadata 和 Track 顺序均可审计；Track 规范排序消除了位置快照和第二套顺序语义；历史跨 Qt/移动端可复用；Core 仍是唯一写入点；多实体失败不会产生半完成状态。
- 代价：只需两个公开 Core 契约扩展（split 的 `right_clip_id`、严格 split 逆操作），但 editing 需要维护递归 JSON 冻结/解冻；Core 测试面增加。
- 不选“history 直接替换 Track 快照”：它绕过 Core 校验，耦合 Python 内部数据结构，也无法形成未来原生 Core 的可移植契约。
- 不选“undo split 先 delete right 再 trim left”：两次 Core 调用之间无法保证 Project 原子性，第二步失败会留下错误工程。

## 9. 已确认决策与实施前提

1. 否决 `insert_*_clip(index=...)`、`TrackPlacement.item_index`、完整 Track 序列和相邻锚点。delete history 只保存 Timeline ID、Track ID 和完整 ClipSnapshot；排序由 Core 的 `(timeline_range.start, item.id)` 不变量恢复。
2. 确认 `split(clip_id, at, *, right_clip_id=None)`：首次 split 自动生成右侧 ID，redo 传入 history 记录的 ID。
3. 确认严格、公开、单次原子的 `merge_split(left_clip_id, right_clip_id)`；它不是通用 merge。
4. 确认 history conflict 只检查参与实体的完整快照与 Track ID；无关 Clip 的变化不阻断回放，Core 负责最后结构校验。
5. 确认 metadata 使用 editing 内部递归 `freeze_json()` / `thaw_json()`，而非 `MappingProxyType` 或可变容器。
6. 确认 Qt 仅接入选中 Clip 的 Delete 键及真实 smoke；split 只交付 Core/editing/app 的 `SplitClipIntent` 语义与自动测试，等待播放头或时间选择领域模型后再设计 UI 入口。

第 1 至第 6 项的代码、自动测试与真实 Qt smoke 均已完成。`PROJECT_CONTEXT.md` 应反映 v0.7 已完成并验收；下一阶段在战略总对话确认前不开始实现。
