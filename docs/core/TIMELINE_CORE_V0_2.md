# Timeline Core v0.2 规格

## 1. 文档状态

- 状态：v0.2 已实现领域契约与关联 A/V 原子编辑（v0.9.1 / v0.9.3）
- 前一版本：`TIMELINE_CORE_V0_1.md`
- Python 公共接口：`TIMELINE_CORE_PYTHON_API_V0_2.md`
- 持久化格式：`../formats/PROJECT_JSON_V0_2.md`

本文只定义 v0.2 相对 v0.1 新增或演进的领域语义。未被本文修改的时间、Asset、Track、MediaClip、TextClip、编辑和媒体时间解析规则继续继承 v0.1。

## 2. 目标与非目标

v0.2 建立：

1. Core Stream 与物理容器流之间的显式、平台无关绑定。
2. Stream 在共同 Asset presentation-time 坐标中的起点。
3. 视频恒定、可变与未知帧率的显式状态，以及正交显示变换。
4. Timeline 内一对一的同源视频/原声音频关系实体。
5. 关联 pair 的查询、已有 Clip 关联和原子创建 API。
6. 连续、精确的音频逻辑 source time。
7. Project JSON v0.2 与 v0.1 单向迁移。
8. 关联 A/V 的跨 Track 原子 move、trim、split、strict merge 和 delete。

v0.2 不实现：

- PyAV、媒体探测、文件访问或真实媒体导入。
- cadence scan；Core 只保存调用方已经明确提供的帧率状态。
- editing history、undo/redo、app/Qt 接入或通用 transaction/batch。
- 音频解析、播放、物理 sample 选择、重采样或导出。
- Qt、app、Compiler schema 演进、通用 ClipGroup、detach 或 J/L cut。

`movix.core` 继续只保存标准库可表达的纯领域值，不包含 `Path`、container、decoder、PyAV、Qt 或文件句柄。

## 3. AssetStream v0.2

### 3.1 `ContainerStreamBinding`

```python
@dataclass(frozen=True, slots=True)
class ContainerStreamBinding:
    container_stream_index: int
    kind: StreamKind
    format_stream_id: int | None = None
```

规则：

- `container_stream_index` 是容器全部流中的全局 index，必须为非负整数；bool 非法。
- `kind` 必须是 `StreamKind`，不接受等价裸字符串。
- `format_stream_id` 是可选的二次校验值；非空时必须是 int，bool 非法。
- Core `AssetStream.id` 与 `container_stream_index` 是独立命名空间。任何消费者都不得解析 Stream ID、使用数组位置或按类型序号反推物理流。
- v0.2 只支持 container stream binding。未来新增 binding 类型必须提升领域和 Project JSON schema。

binding 可以为 `None`。unbound Stream、引用它的 MediaClip 和合法 `AVClipLink` 都是有效领域状态；只有未来需要访问物理媒体的消费者才应报告 `media_binding_missing`。

### 3.2 `presentation_offset`

所有 VideoStream 和 AudioStream 新增：

```text
presentation_offset: Time
```

它表示 Stream 本地 source time 0 在所属 Asset 共同 presentation-time 坐标中的位置。

规则：

- 必须是非负 `Time`，默认 `Time.zero()`。
- 它与 binding 独立，bound 和 unbound Stream 都可以保存非零 offset。
- Stream `duration` 仍表示本地 source-time 长度，不包含 offset。
- Core 不保存容器原始 PTS 或 Asset origin，也不访问媒体来验证 offset。

本地 source range 到 Asset presentation range 的映射为：

```text
asset_start = stream.presentation_offset + clip.source_range.start
asset_range = [asset_start, asset_start + clip.source_range.duration)
```

### 3.3 视频帧率状态

```python
class VideoFrameRateMode(str, Enum):
    CONSTANT = "constant"
    VARIABLE = "variable"
    UNKNOWN = "unknown"
```

组合不变量：

| mode | `frame_rate` |
| --- | --- |
| `constant` | 必须是合法 `FrameRate` |
| `variable` | 必须为 `None` |
| `unknown` | 必须为 `None` |

兼容构造规则：调用方省略 `frame_rate_mode` 时，非空 `frame_rate` 推导为 `constant`，空 `frame_rate` 推导为 `unknown`。进入 Core 后 mode 始终是显式枚举。

Core 不根据 header、平均帧率、metadata 或 Clip 内容推断 cadence，也不执行扫描。`variable` 和 `unknown` 继续使用既有精确 source-time 解析，并且没有整数 `source_frame`。

### 3.4 视频显示变换

```python
@dataclass(frozen=True, slots=True)
class VideoDisplayTransform:
    rotation_degrees_cw: int = 0
    mirrored_horizontally: bool = False
```

规则：

- rotation 只允许 `0`、`90`、`180`、`270`。
- mirror 必须是 bool。
- 语义固定为先在 coded-image 坐标中水平镜像，再顺时针旋转。
- 默认值是 identity。
- 任意浮点矩阵、shear、缩放和非正交角度不进入 Core。

### 3.5 Stream 完整字段

```text
VideoStream
  id
  duration
  presentation_offset
  frame_rate
  frame_rate_mode
  display_transform
  binding
  metadata

AudioStream
  id
  duration
  presentation_offset
  sample_rate
  binding
  metadata
```

非空 binding 必须自身合法，且 `binding.kind` 必须与所属 Stream 类型一致。`AudioStream.sample_rate` 非空时仍必须是正整数，但只描述媒体采样率，不定义 Core 编辑网格。

## 4. 连续精确的音频逻辑时间

AudioClip 的 `source_range` 是精确有理数 `TimeRange` 表达的连续、左闭右开逻辑媒体区间。

v0.2 明确取消 v0.1 的物理 sample 对齐限制：

- `sample_rate` 不得拒绝、舍入或重写 AudioClip source start/end。
- 合法逻辑边界可以位于两个物理 samples 之间。
- insert、比较、link、Project JSON 和后续 history 必须保留原始 `Time`。
- `30000/1001` Timeline frame cut 与 48 kHz 音频不需要拥有共同整数 sample 边界。

未来 audio resolver 或 renderer 必须在非 Core 边界另行定义物理 sample 的选择、边缘裁剪或重采样规则。消费时的量化结果不得回写 Project 或改变 link 的共同 Asset presentation range。v0.2 不承诺 sample-exact 播放或导出结果。

## 5. `AVClipLink`

```python
@dataclass(frozen=True, slots=True)
class AVClipLink:
    id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId
```

Timeline 新增：

```text
av_clip_links: tuple[AVClipLink, ...]
```

关系本身不包含 metadata、Track index、Stream binding 或渲染状态。规范顺序按 link ID。

### 5.1 关系不变量

一个合法 link 必须满足：

1. link ID 在 Timeline 内唯一，两个成员 ID 不同并引用同一 Timeline 中存在的 MediaClip。
2. video member 位于 video Track 并引用 VideoStream；audio member 位于 audio Track 并引用 AudioStream。
3. 两个成员引用同一个 Asset。
4. 一个 Clip 最多属于一个 link。
5. 两个成员的 `timeline_range` 完全相等。
6. 两个成员映射后的 Asset presentation range 完全相等。
7. 每个 Clip 仍独立满足 MediaClip 的正时长、1x、引用和已知 Stream duration 边界规则。

binding 是否存在不参与 link 合法性。双 bound、双 unbound、video-only bound 和 audio-only bound 的 pair 使用完全相同的 link 校验。

`AVClipLink` 不表达 Timeline offset、J/L cut、增益、pan、mute、声道、物理 sample 或播放同步状态。

### 5.2 查询与创建

Timeline 提供：

```python
get_av_clip_link(link_id) -> AVClipLink
find_av_clip_link_for_clip(clip_id) -> AVClipLink | None
```

第二个 API 要求 Clip 存在；存在但未关联时返回 `None`。

TimelineEditor 提供：

```python
link_av_clips(...)
insert_linked_av_clips(...)
```

`link_av_clips()` 为两个已有 MediaClip 建立关系。`insert_linked_av_clips()` 接收共同 Asset presentation-time `asset_source_range`，分别减去两个 Stream 的 `presentation_offset` 得到本地 source range，然后一次提交两个 Clip 和一个 link。

两个 API 都不要求 binding，不访问 URI 或媒体文件，也不猜测 Stream。

### 5.3 关联 A/V 原子编辑

TimelineEditor 提供专用聚合操作：

```text
move_linked_av(...)
trim_linked_av_start(...)
trim_linked_av_end(...)
split_linked_av(...)
merge_linked_av_split(...)
delete_linked_av(...)
```

共同规则：

- API 以 link ID 定位完整 pair；两个成员可以位于不同的 video/audio Track。
- move 同时改变两个 Timeline start，可分别选择新的 video/audio Track，source range 不变。
- trim_start 对两个成员应用相同 Timeline delta，并等量改变各自本地 source start；trim_end 保持 start 不变并同步改变 duration。
- 所有 source time 都是精确逻辑 `Time`。音频不按 `sample_rate` 舍入，`presentation_offset` 即使位于 unbound Stream 也参与共同 Asset range 校验。
- binding 可双 bound、双 unbound 或 mixed，不改变任何关联编辑结果。
- Core 不执行 cadence scan；VFR/unknown 等显式 Stream 状态原样保留。

`split_linked_av()` 要求切点严格位于共同 Timeline range 内部。左侧 video/audio/link 保留原三个 ID；右侧使用 `LinkedAVSplitIds` 中的三个显式 ID，或在 `right_ids=None` 时生成三个当前可用 ID。返回的 `LinkedAVSplitResult` 同时包含左右完整 pair，调用方可记录实际 ID 做稳定重放。

`merge_linked_av_split()` 是 split 的严格结构性逆操作，不是通用 merge。左右两个完整 link 必须具有相同成员 Track、Asset/Stream、name、metadata、conform，且 Timeline、各成员本地 source range 与共同 Asset presentation range 连续。成功后保留左侧三个 ID 并删除右侧三个实体；Core 只证明当前可观察状态兼容，不保存或推断 split 血缘。

`delete_linked_av()` 一次删除 link 和两个成员，并返回删除前的完整 `LinkedAVClips`。v0.2 不提供 detach、保留单侧成员、J/L cut 或通用 ClipGroup。

为防止关系被绕过，对已关联成员调用单 Clip `move`、`trim_start`、`trim_end`、`split`、`delete_clip` 或 `merge_split` 仍返回 `linked_edit_required`，Project 不变。未关联 Clip 的既有行为不变；调用方不得顺序调用两个单 Clip API 模拟关联编辑。

### 5.4 atomic batch move primitive

`TimelineEditor.move_clips(moves)` 接收完整 `ClipMove` 集合（每项含 `clip_id`、精确 `new_start` 与可选 `target_track_id`），并只从同一个 before Timeline 构造与验证唯一 final Timeline：

- 先在 before 状态中定位全部参与者并校验唯一性、非负 `new_start`、Track 类型、source/Asset 约束与 frame 对齐；
- 再从 final track 集合中先移除全部参与者的旧 placement，再按各自 target 加入一次，因此同批正在移动的旧 placement 不会制造虚假的中间 collision；
- 最终通过唯一 `Timeline` 构造一次性验证 final-state collision、`AVClipLink` 共同范围与 identity 保持；任一参与者失败时 Project 不变。
- 已关联成员必须在同一 batch 内完整出现，否则返回 `linked_edit_required`；pair 成员的 `new_start` 必须共同满足 link 的相同 Timeline range 不变量。
- 批量 move 只改变 Timeline placement，source range、Clip ID 与 link identity 保持不变。

`move_clips()` 是单项 `move()` 与关联 `move_linked_av()` 之外唯一的批量原子入口；它不替代 `move_linked_av()` 的显式双轨聚合语义，也不建立第二校验或中间状态路线。

### 5.4a atomic ripple and roll trim primitives

`TimelineEditor` 新增四个 atomic ripple primitive 与两个 roll primitive：

```text
ripple_trim_start(clip_id, new_start, *, shift_track_ids=None)
ripple_trim_end(clip_id, new_end, *, shift_track_ids=None)
ripple_trim_linked_av_start(link_id, new_start, *, shift_track_ids=None)
ripple_trim_linked_av_end(link_id, new_end, *, shift_track_ids=None)
roll_trim(left_clip_id, right_clip_id, delta)
roll_trim_linked_av(left_link_id, right_link_id, delta)
```

共同规则：

- 所有时间都是精确逻辑 `Time`；一个 call 只从同一个 before Timeline 构造并验证唯一 final Timeline，任一失败时 Project 不变。
- `ripple_trim_end` 保持 primary Clip 的 Timeline/source start，把 end 改为 `new_end`，并把 primary Track 与全部传入 `shift_track_ids` 上起点≥旧 end 的后续 Item 按同一 `delta = new_end - old_end` 位移；`ripple_trim_start` 把 source in-point 与 duration 按 `delta = new_start - old_start` 调整，保持 Timeline start 钉在合法帧边界并把下游按 `-delta` 位移，以关闭头部 gap。
- 参与的 secondary Track 只有在 `locked=True` 且确有 Item 需要位移时整体拒绝（`track_locked`）；primary/pair Track 只要 locked 即拒绝。该规则与 `insert_clips` 的 sync-lock 位移规则一致。
- `ripple_trim_linked_av_*` 把完整 pair 的两个成员作为 primary，共同应用同一 delta，下游位移覆盖参与轨道；任一成员 Track locked 即拒绝。
- `roll_trim` 要求左右 Clip 在同一 Track 且严格首尾相接（无 gap）；`delta` 是左侧 end 的增量，正数拉长左 Clip并缩短右 Clip，负数相反。两侧都保留至少一帧，MediaClip 的来源 handle 不得越界（`invalid_time_range`）。它不移动任何其他 Clip，也不改变节目总时长。
- `roll_trim_linked_av` 要求两个完整 pair 在同一 video/audio Track 上各自首尾相接；一次调整两个共享切点，四个成员共同更新。
- 返回 `RippleTrimResult`/`RippleTrimLinkedAVResult`/`RollTrimResult`/`RollTrimLinkedAVResult` 描述实际结果。

### 5.4b atomic slip and slide primitives

`TimelineEditor` 新增两个 slip primitive 与两个 slide primitive：

```text
slip_clip(clip_id, delta)
slip_linked_av(link_id, delta)
slide_clip(clip_id, delta)
slide_linked_av(link_id, delta)
```

共同规则：

- 所有时间都是精确逻辑 `Time`；一个 call 只从同一个 before Timeline 构造并验证唯一 final Timeline，任一失败时 Project 不变。
- `slip_clip`/`slip_linked_av` 只把 source range 的 start/end 按同一 `delta` 平移；Timeline range、duration、Track、Clip identity 与 link 保持不变，因此节目位置、时长、下游内容与节目 EOS 都不变。单个 MediaClip 的 `delta` 必须使 `source_range` 保持在 `[0, Stream.duration]` 内；linked pair 的两个成员共用同一 delta，任一成员越界或任一成员 Track locked（`track_locked`）时整体拒绝。已关联成员必须经 `slip_linked_av` 修改，否则返回 `linked_edit_required`；非 MediaClip 返回 `invalid_clip`。
- `slide_clip`/`slide_linked_av` 把目标 card 的 Timeline range 按精确 `delta` 平移，card 自身的 source range 不变；每个被占用 Track 上必须存在严格首尾相接的左右相邻 Clip，左相邻改变其 end、右相邻改变其 start，两侧 source range 随共享切点调整。因为左右相邻的外侧边界固定，节目总时长与节目 EOS 保持不变。
- slide 缺少相邻 Clip（gap、Track 起点或节目 EOS）返回 `invalid_time_range`；两侧都必须保留至少一帧；MediaClip 的 source handle 越界返回 `source_out_of_bounds`；任一参与 Track locked 返回 `track_locked`。
- 相邻 Clip 若属于 linked A/V pair，其 companion 必须是另一参与 Track 上同一侧的相邻 Clip，整张 neighbour card 共同调整；不允许只 trim linked neighbour 的单个成员，否则返回 `invalid_clip`。
- 返回 `SlipResult`/`SlipLinkedAVResult`/`SlideResult`/`SlideLinkedAVResult` 描述实际结果。

### 5.5 editing 层的关联快照与回放边界

`movix.editing` 消费上述 Core 聚合 API，但不改变 Core 模型。`LinkedAVSnapshot` 只保存一个 link、两个完整 `ClipSnapshot` 及各自 Track ID；不保存整个 Track/Project、相邻 Clip、binding、PyAV/Qt 对象或文件路径。音频 `source_range` 以精确逻辑 `TimeRange` 进入快照、相等比较和 undo/redo，不按 `sample_rate` 量化。

Session 收到任一成员的 move、双向 trim、delete 或 split 请求时，先通过 `find_av_clip_link_for_clip()` 解析关系，再只调用一个对应 Core 聚合 API。一次用户动作只产生一个 `HistoryEntry`；split command 永久记录首次成功产生的右侧 video/audio/link 三 ID，redo 显式复用。

undo/redo 只比较 command 参与的 link、Clip 内容和 Track ID。参与实体变化返回 `history_conflict`；无关 Clip 不直接构成冲突，但可能由 Core 最终校验返回 `clip_overlap`。Stream binding 不属于快照差异，bound/unbound/mixed pair 的领域 history 结果相同。任何 Core 拒绝或 history conflict 都不得改变 Project、entries、cursor 或保存基线。

## 6. 原子性与校验顺序

link 创建、pair 插入和每个关联编辑都遵循：

1. 校验参数类型、显式 ID，并定位完整 link、成员、Track、Asset 和 Stream。
2. 校验目标 Track、时间范围、source bounds、视频 frame/conform 与 strict merge 兼容性。
3. 在内存中构造全部候选 Clip、Track、link 集合和一个完整候选 Timeline；Track 构造器校验规范排序与同轨重叠。
4. 校验完整 Timeline 的引用、角色、唯一性、共同 Timeline/Asset presentation range 和 link 成员唯一性。
5. 只有全部成功后调用一次 Timeline replacement。

任何 `CoreError` 下，调用前后的 `project.to_dict()` 必须等价。禁止先编辑 video、再编辑 audio、最后修复 link，也不提供通用 transaction/batch 或失败后的自动 detach。

`Project.validate()` 校验所有 MediaClip 引用、Track/Stream 角色、已知 source bounds 和全部 `AVClipLink`。binding 缺失不是 Project 或 link 错误。

## 7. 错误语义

v0.2 新增稳定错误代码：

| code | 语义 |
| --- | --- |
| `invalid_stream_binding` | 非空 binding 字段非法或 kind 与 Stream 不匹配 |
| `invalid_av_link` | link 成员唯一性、同 Asset、范围或 presentation time 不变量失败 |
| `linked_edit_required` | 单 Clip API 试图修改已关联成员 |

缺失实体继续使用 `entity_not_found`，ID 冲突使用 `duplicate_id`，角色错误使用 `track_type_mismatch`，已知 source 越界使用 `source_out_of_bounds`，未知 binding 类型或不支持的显示变换使用 `unsupported_operation`。

## 8. 兼容性与验收

- 既有 Python Stream 构造调用保持兼容；新增字段均有默认值。
- Simple Plan JSON v0.1 不变；Compiler 生成 offset 0、unbound、无 link 的合法 Core v0.2 Project。
- Project JSON reader 接受 v0.1/v0.2，writer 只输出 v0.2。
- v0.1 不推断 binding、offset、display transform 或 link。
- v0.1 已合法工程迁移后继续合法；v0.2 可以表达更多连续音频逻辑边界。
- media-time resolver 的 content/gap/outside、layer 顺序和 conform 语义未改变。

v0.2 契约测试必须覆盖 binding 值校验、frame-rate mode 组合、显示变换、bound/unbound/mixed link、offset 映射、关联 move/双向 trim/split/strict merge/delete、跨 Track overlap、显式三 ID、single-Clip 保护、失败原子性、v0.1 migration、v0.2 round-trip，以及 `30000/1001 + 48 kHz` 精确逻辑时间。该精确时间用例不计算或持久化物理 sample index。
