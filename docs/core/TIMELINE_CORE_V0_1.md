# Timeline Core v0.1 规格

## 1. 文档状态

- 状态：v0.1 已实现领域契约（Python 为当前参考实现）
- 目标版本：Timeline Core v0.1
- 适用范围：Movix v2 第一阶段

本文定义 Timeline Core v0.1 的领域语义和最小公共能力。本文是当前实现的领域契约；公开行为由契约测试与 Python 参考实现共同固定。它不定义 UI、AI、渲染器或 `.movix` 文件格式的具体实现。

Python 公共接口见 `TIMELINE_CORE_PYTHON_API_V0_1.md`。

## 2. 目标

Timeline Core v0.1 必须能够：

1. 在不启动 UI 的情况下创建视频剪辑工程。
2. 表达素材、素材流、时间线、轨道和片段。
3. 精确表达素材时间与时间轴时间。
4. 执行添加、移动、裁剪、分割和删除片段等基础编辑。
5. 拒绝结构不完整或时间关系非法的工程数据。
6. 为工程保存、Timeline Compiler 和可视化编辑器提供统一数据源。

## 3. 非目标

v0.1 不包含：

- PySide6、QGraphicsItem 或任何 UI 坐标。
- AI 模型、Prompt 或剪辑计划解析。
- 媒体文件读取、视频解码、播放状态、画面呈现和导出。
- 转场、特效、关键帧和变速。
- 嵌套时间线和复合片段。
- 音视频联动编辑。
- 多人协作和操作同步。
- OpenTimelineIO 导入与导出。
- `.movix` ZIP 容器的具体格式。

## 4. 核心边界

```text
AI Planner / JSON Plan
          ↓
  Timeline Compiler
          ↓
    Timeline Core
      ↙       ↘
Project Format  UI Adapter
```

Timeline Core 是工程数据的唯一真实来源。

- Compiler 只能通过 Core API 创建合法时间线。
- UI 只能通过 Core API 修改工程，不能直接修改显示对象来代替工程修改。
- Project Format 负责序列化 Core 数据，不改变其领域语义。
- Core 不读取媒体文件，不检查文件是否存在，也不依赖外部服务。
- Core 可以依据 Project 工程数据执行纯只读媒体时间解析；该解析不访问或解码媒体。

## 5. 时间模型

### 5.1 Time

所有内部时间使用精确有理数，不使用 `float`。

```python
Time(value: int, timescale: int)
```

实际秒数为：

```text
value / timescale
```

约束：

- `timescale` 必须大于 0。
- `value` 可以为负数，但实体时间范围会施加更严格限制。
- 不同 `timescale` 的 Time 必须能够精确比较和运算。
- `Time.seconds()` 可以接受 int、str、Decimal 或 Fraction，但不能接受 float。

```python
Time.seconds(5)       # 合法
Time.seconds("2.5")   # 合法
Time.seconds(2.5)     # 非法
```

示例：

```text
5 秒              = Time(5, 1)
25 fps 的第 125 帧 = Time(125, 25)
29.97 fps 的 1 帧  = Time(1001, 30000)
```

### 5.2 FrameRate

帧率使用有理数表达：

```python
FrameRate(numerator: int, denominator: int)
```

示例：

```text
25 fps     = FrameRate(25, 1)
29.97 fps  = FrameRate(30000, 1001)
```

每个 Timeline 拥有一个 `edit_rate`。视频轨上的片段边界必须对齐该 Timeline 的帧边界。

两个帧率满足以下任一条件时，视为 v0.1 中的兼容帧率：

- 两者相等。
- 一个帧率是另一个帧率的整数倍。

兼容性必须通过有理数精确计算，不能比较四舍五入后的小数值。例如 25 与 50 兼容，`24000/1001` 与 `48000/1001` 兼容，24 与 25 不兼容。

### 5.3 TimeRange

```python
TimeRange(start: Time, duration: Time)
```

时间范围采用左闭右开区间：

```text
[start, start + duration)
```

约束：

- 实体中的 `start` 不得小于 0。
- `duration` 必须大于 0。
- 两个范围首尾相接不算重叠。

## 6. 核心实体

### 6.1 Project

Project 是完整工程的根对象。

```text
Project
├── AssetLibrary
│   └── Asset[]
└── Timeline[]
    └── Track[]
        └── TimelineItem[]
```

最小字段：

```text
id
name
assets
timelines
main_timeline_id | null
metadata
```

规则：

- `id` 创建后保持稳定。
- `main_timeline_id` 非空时必须引用存在的 Timeline。
- 空 Project 合法。

### 6.2 Asset

Asset 表达一个外部媒体来源，不代表时间线上的片段。

最小字段：

```text
id
name
uri
streams
metadata
```

规则：

- `uri` 只是媒体定位信息，Core 不访问该地址。
- `uri` 必须是非空字符串，但允许指向当前不可用的资源。
- 多个 Asset 可以使用相同 URI。
- 媒体离线不影响 Project 和 Timeline 的结构有效性。
- 一个容器文件可以包含多个 AssetStream。
- v0.1 中一个 Asset 至少包含一个 AssetStream。

### 6.3 AssetStream

AssetStream 表达 Asset 中可被时间线片段引用的视频流或音频流。

最小字段：

```text
id
kind: video | audio
duration: Time | null
frame_rate: FrameRate | null
sample_rate: int | null
metadata
```

规则：

- Stream ID 在所属 Asset 内唯一。
- 视频流可以声明 `frame_rate`。
- 音频流可以声明 `sample_rate`。
- `duration` 未知时可以为 null；已知时必须大于 0。

### 6.4 Timeline

Timeline 表达一条独立的可编辑时间线。

最小字段：

```text
id
name
edit_rate
tracks
metadata
```

规则：

- Timeline 使用绝对时间放置片段。
- Timeline 时长不单独存储，由所有片段的最大结束时间计算得到。
- 空 Timeline 合法，时长为 0。
- v0.1 不允许 Timeline 引用另一个 Timeline。

### 6.5 Track

Track 是同类 TimelineItem 的有序集合。

最小字段：

```text
id
name
kind: video | audio | subtitle
items: list[MediaClip | TextClip]
metadata
```

规则：

- Track 在 Timeline 中按列表顺序排列，不额外保存可漂移的轨道序号。
- 重排 Track 时，目标值是目标 `TrackKind` 子序列中的最终 ordinal，必须满足
  `0 <= target_ordinal < same_kind_count`；bool、非整数和越界值返回
  `invalid_track_order`。
- 重排只改该 kind 已占据的全局槽位；其他 kind 的槽位与相对顺序不变，不能跨 kind
  重排。同 ordinal 是 no-op。
- 视频轨中只能放置引用视频流的 MediaClip。
- 音频轨中只能放置引用音频流的 MediaClip。
- 字幕轨中只能放置 TextClip。
- 同一轨道内的片段不允许重叠。
- 不同轨道之间允许重叠。
- 轨道空白是隐式时间，不创建 Gap 实体。
- 视频轨列表中位置更靠后的轨道覆盖位置更靠前的轨道。
- 音频轨同时参与混音，轨道顺序不表达音量优先级。

Track 中的 items 按以下顺序保持稳定排列：

```text
(timeline_range.start, item.id)
```

### 6.6 TimelineItem

v0.1 中 TimelineItem 是一个封闭联合类型：

```text
TimelineItem = MediaClip | TextClip
```

- TimelineItem 本身不能被直接实例化。
- v0.1 不存在 Transition、Gap、EffectClip、NestedTimelineClip 或其他 Item 类型。
- 后续新增 Item 类型必须提升 Core 模型版本并补充迁移与校验规则。

### 6.7 MediaClip

MediaClip 是 AssetStream 在 Timeline 上的一次使用。

最小字段：

```text
id
name
asset_id
stream_id
source_range
timeline_range
conform: none | nearest_frame
metadata
```

语义：

- `source_range` 表达使用源素材的哪一段。
- `timeline_range` 表达该片段出现在 Timeline 的哪里。
- 一个 MediaClip 只引用一个 AssetStream。

v0.1 不支持变速。`conform` 不改变播放速度，因此始终满足：

```text
source_range.duration == timeline_range.duration
```

如果 AssetStream 的 duration 已知，则：

```text
source_range.end <= stream.duration
```

- 视频流声明 frame_rate 且使用 `conform=none` 时，源帧率必须与 Timeline edit_rate 兼容，source_range 的边界也必须对齐源视频帧。
- 视频流声明 frame_rate 但与 Timeline edit_rate 不兼容时，必须显式使用 `conform=nearest_frame`，否则拒绝插入。
- `nearest_frame` 保持源时长和时间线时长相等。播放每个 Timeline 帧时，选择时间位置最近的源视频帧；距离相同时选择较早的源帧。
- 使用 `nearest_frame` 时，source_range 边界可以不对齐源视频帧，因为实际取帧由 conform 规则确定。
- 视频流未声明 frame_rate 时，Core 无法执行帧率兼容检查；允许使用 `conform=none`，但仍要求 Timeline 边界对齐 edit_rate。
- 音频流声明 sample_rate 时，source_range 的边界必须对齐源音频采样点。
- v0.1 的 conform 只适用于视频流，音频 MediaClip 必须使用 `conform=none`。

MediaClip 的类型由其引用的 AssetStream 决定，而不是由文件扩展名或 `name` 决定。

`nearest_frame` 只定义 Timeline 与源视频帧之间的确定性映射，不要求 Core 执行解码或生成画面。

### 6.8 TextClip

TextClip 表达时间线上的基础字幕文本。

最小字段：

```text
id
name
text
timeline_range
metadata
```

规则：

- TextClip 只能放在字幕轨。
- `text` 可以为空，但必须是字符串。
- v0.1 不定义字体、位置、动画和字幕样式。

### 6.9 只读视频媒体时间解析

Core 提供纯函数 `resolve_video_at(project, timeline_id, at)`，把 Timeline 绝对时间解析为以下封闭结果之一：

```text
ResolvedVideoContent | ResolvedVideoGap | ResolvedVideoOutsideTimeline
```

解析器只读取 Project，不修改工程、不产生编辑历史、不读取媒体文件、不解码、不缓存，也不持有 playhead、play/pause 或 seek 状态。解析结果只包含稳定 ID、精确 `Time`、可选整数源帧和 `ConformPolicy`，不进入 Project JSON。

查询和边界规则：

- 必须显式传入 Timeline ID，不回退到 main Timeline。
- `at` 必须是非负 `Time`；Timeline 有效范围为 `[0, timeline.duration)`。
- 空 Timeline 的 `at == 0`、`at == timeline.duration` 及更晚时间返回 `ResolvedVideoOutsideTimeline`，不钳制到最后一帧。
- 只有位于有效范围内的 `at` 才必须对齐 Timeline `edit_rate`；未对齐返回 `frame_misaligned`。
- 只扫描 video Track；audio 与 subtitle Track 不参与视频结果，但它们仍可以延长 Timeline duration。
- Clip 命中使用 `timeline_range.contains(at)` 的左闭右开语义。有效范围内没有任何 video Clip 命中时返回 `ResolvedVideoGap`。

每个命中层的逻辑源时间唯一计算为：

```text
clip_offset = at - clip.timeline_range.start
source_time = clip.source_range.start + clip_offset
```

因此 move 只改变 Timeline 位置而不改变源映射；trim 后新起点映射到新的 source start；split 边界左右映射连续。解析器不读取或推断编辑历史。

`conform=none`：

- `sample_time == source_time`。
- source frame rate 已知时，`source_time` 必须对齐源帧，`source_frame = source_time_seconds * frame_rate`。
- source frame rate 未知时解析仍成功，`source_frame=None`。

`conform=nearest_frame`：

- 要求已知 source frame rate，否则返回 `unsupported_conform`。
- 将 `source_time * frame_rate` 量化到最近的非负整数帧；距离相同时选择较早的较小帧号。
- `sample_time = Time.frames(source_frame, source_frame_rate)`。
- Stream duration 已知时，只允许 `sample_time < stream.duration`，不得选择 duration 位置或更后的帧。
- 最近帧允许位于 Clip `source_range` 边缘外不足半个源帧，但不得位于已知 Stream 范围外。
- 其他未支持 conform 返回 `unsupported_conform`，不得从 metadata 推断替代语义。

多个 video Track 同时命中时，content 返回全部 layer，顺序严格复用 Timeline Track 列表的前到后顺序，即 bottom -> top；最后一层是当前完全覆盖语义下的 visible layer。解析器不执行 alpha、blend、transition、字幕或多路合成。

命中 Clip 的 Asset 或 Stream 引用缺失时返回 `entity_not_found`；video Track 引用非视频 Stream 时返回 `track_type_mismatch`。媒体 URI 是否可访问、实际媒体是否可解码不影响 Core 解析，且不新增媒体 I/O ErrorCode。

## 7. ID 与引用

- Project、Asset、AssetStream、Timeline、Track 和 TimelineItem 都拥有稳定 ID。
- ID 在创建时生成，保存和重新加载后不得改变。
- 推荐默认生成 UUID，但 Core 不依赖 UUID 的具体版本。
- Asset ID 和 Timeline ID 在所属 Project 内唯一。
- AssetStream ID 在所属 Asset 内唯一，并通过 `(asset_id, stream_id)` 引用。
- Track ID 和 TimelineItem ID 在所属 Timeline 内唯一。
- 名称用于显示，不参与引用，也不要求唯一。
- 删除被引用的 Asset 或 AssetStream 时必须明确失败。
- v0.1 不提供级联删除。

## 8. Metadata

所有实体可以拥有可选的 `metadata`：

```python
dict[str, JSONValue]
```

规则：

- metadata 只能包含 JSON 可序列化值。
- metadata 不参与 Core 的基础时间和引用校验。
- Core 的必要语义不能只存在于 metadata 中。
- 扩展方应使用命名空间键，避免字段冲突。
- `movix.*` 是 Movix 官方功能的保留命名空间。
- 第三方插件使用 `plugin.<plugin_id>` 命名空间。
- 外部格式适配器使用 `adapter.<format_name>` 命名空间。

示例：

```json
{
  "movix.ai": {
    "plan_item_id": "scene-01",
    "confidence": "high"
  },
  "adapter.otio": {},
  "plugin.auto_caption": {}
}
```

## 9. 基础编辑操作

v0.1 至少提供以下领域操作：

### Project

- 添加和移除 Asset。
- 创建和移除 Timeline。
- 设置 main Timeline。
- 被 MediaClip 引用的 Asset 不能删除。
- `main_timeline_id` 指向的 Timeline 不能直接删除；必须先显式修改或清空 main Timeline。

### Timeline

- 添加、移除和重新排列 Track。
- 插入 MediaClip。
- 插入 TextClip。
- 删除 Clip。
- 在兼容轨道之间移动 Clip。
- 修改 Clip 的时间位置。
- 裁剪 MediaClip 的开始或结束。
- 分割 MediaClip 或 TextClip。
- 非空 Track 不能删除；v0.1 不提供强制删除或级联删除选项。

操作规则：

- 所有修改必须通过公开 Core API 完成，外部不能直接修改内部集合。
- 每次操作要么完整成功，要么不改变工程状态。
- 移动和裁剪保留原 Clip ID。
- 分割后左侧 Clip 保留原 ID，右侧 Clip 获得新 ID。
- 跨轨移动必须满足目标轨道类型约束。
- 移动、分割等操作中的时间参数默认使用 Timeline 绝对时间；源素材时间必须通过明确命名的 source 参数传入。
- 非法操作必须返回结构化错误，不能静默修正。

UI 的 Command 和 Compiler 的批量构建位于 Core 之外，但最终必须调用相同的领域操作和校验规则。

### 9.1 裁剪语义

v0.1 将裁剪定义为两个独立操作，参数 `to` 始终是 Timeline 绝对时间：

```python
trim_start(clip_id, new_start)
trim_end(clip_id, new_end)
```

Core 不允许调用方在一次裁剪中分别提交互相独立的 source_range 和 timeline_range。MediaClip 的两个范围必须由同一个裁剪增量同步计算。

裁剪采用非波纹的 `trim in place` 语义：只修改目标 Clip，不移动目标 Clip 之外的任何 TimelineItem。

假设裁剪前：

```text
source_range   = [10s, 20s)
timeline_range = [ 5s, 15s)
```

#### 裁剪开始位置

调用：

```python
trim_start(clip_id, new_start=Time.seconds(7))
```

计算：

```text
delta = 7s - 5s = 2s

new timeline_range = [ 7s, 15s)
new source_range   = [12s, 20s)
```

开始位置向右裁剪时，两个范围的 start 增加相同 delta，原 end 保持不变。

trim_start() 可向内缩短或向外扩展。new_start 必须严格早于原 end；向左扩展时，timeline_range.start 与 source_range.start 同步提前，两个 end 保持不变。

#### 裁剪结束位置

调用：

```python
trim_end(clip_id, new_end=Time.seconds(13))
```

计算：

```text
delta = 13s - 15s = -2s

new timeline_range = [5s, 13s)
new source_range   = [10s, 18s)
```

结束位置裁剪时，两个范围的 end 增加相同 delta，原 start 保持不变。trim_end() 可向内缩短或向外扩展，new_end 必须严格晚于原 start。

#### TextClip 裁剪

TextClip 没有 source_range：

- `trim_start` 只改变 timeline_range.start，并保持原 end。
- `trim_end` 只改变 timeline_range.end，并保持原 start。

#### 裁剪校验

裁剪结果必须满足：

- duration 大于 0。
- trim 可缩短或扩展片段，但新边界必须与另一边界形成正时长范围。
- Timeline 边界对齐 edit_rate。
- MediaClip 的 source_range 不越界。
- `conform=none` 时视频源边界对齐源帧。
- 音频源边界对齐采样点。
- 同轨片段不重叠。

任一条件失败时，裁剪操作整体失败，Clip 保持原状态。

### 9.2 分割语义

分割操作使用 Timeline 绝对时间：

```python
split(clip_id, at, *, right_clip_id=None)
```

`at` 必须严格位于 Clip 的 timeline_range 内部：

```text
timeline_range.start < at < timeline_range.end
```

`at` 等于 start 或 end 时必须失败，不产生零长度 Clip。分割不移动或修改同轨的其他 Clip。

假设 MediaClip 分割前：

```text
source_range   = [5s, 9s)
timeline_range = [0s, 4s)
at             = 2s
offset         = at - timeline_range.start = 2s
```

分割结果：

```text
left.source_range    = [5s, 7s)
left.timeline_range  = [0s, 2s)

right.source_range   = [7s, 9s)
right.timeline_range = [2s, 4s)
```

等价计算规则：

```text
left.source_range.start    = old.source_range.start
left.source_range.duration = offset
left.timeline_range.start  = old.timeline_range.start
left.timeline_range.duration = offset

right.source_range.start    = old.source_range.start + offset
right.source_range.duration = old.source_range.duration - offset
right.timeline_range.start  = at
right.timeline_range.duration = old.timeline_range.duration - offset
```

MediaClip 分割后：

- 左侧 Clip 保留原 ID。
- 未传入 `right_clip_id` 时，右侧 Clip 自动获得新的可用 ID；传入时必须使用该合法、未占用且不同于左侧 Clip ID 的值。
- 两侧引用相同的 Asset 和 AssetStream。
- 两侧保留相同的 conform 策略。
- name 和 metadata 复制到两侧；复制后的 metadata 独立修改，不能互相影响。

TextClip 分割使用相同的 timeline_range 拆分规则。左右两个 TextClip 的 text 保持相同，不在 Core 中按字符或字幕语义拆分文本。

分割结果必须继续满足帧对齐、采样点对齐和 conform 规则。任一条件失败时，分割操作整体失败，原 Clip 保持不变。显式右侧 ID 非法或已被 TimelineItem 占用时同样整体失败，不改变工程。

### 9.3 严格 split-compatible 合并语义

```python
merge_split(left_clip_id, right_clip_id)
```

`merge_split()` 是供结构性编辑历史回放使用的严格逆操作，不是 UI 中的通用 Clip merge。Core 不保存 split 血缘，因而只校验调用时可观察到的 **split-compatible pair**，不声称能够证明两个 Clip 来自同一次历史 split。

调用必须传入两个不同、位于同一 Track 的 Clip，并满足：

- 左侧 Timeline 范围的 end 等于右侧 Timeline 范围的 start。
- 两者属于同一 Clip 类型。
- MediaClip 的 name、asset_id、stream_id、conform、metadata 相等，且左侧 source_range 的 end 等于右侧 source_range 的 start。
- TextClip 的 name、text、metadata 相等。

成功时，Core 移除右侧 Clip，并用保持左侧 ID 的 Clip 替换左侧；合并后的 Timeline 范围覆盖两者连续的范围，MediaClip 的 source_range 同样连续合并。Core 先完成全部兼容性和领域校验，再单次提交 Track 更新；任一条件不满足时返回既有 `invalid_clip`（缺失实体仍为 `entity_not_found`），Project 完全不变。

## 10. 数据不变量

任何可被接受的 Project 必须满足：

1. 所有实体 ID 在其作用域内唯一。
2. 所有引用都指向存在且类型兼容的实体。
3. 所有实体 TimeRange 的 start 不小于 0，duration 大于 0。
4. 同一 Track 内不存在重叠片段。
5. MediaClip 的 Track 类型与 AssetStream 类型一致。
6. MediaClip 的 source_range 不超出已知素材时长。
7. v0.1 中 MediaClip 的源时长与时间线时长相等。
8. 视频轨片段边界对齐 Timeline edit_rate。
9. 视频源帧率不兼容时必须声明受支持的显式 conform 策略。
10. `conform=none` 的已知视频源帧率和音频源采样率必须满足对应源时间网格对齐规则。
11. TimelineItem 只能是 MediaClip 或 TextClip。
12. 内部集合顺序稳定且可以确定性重建。
13. Core 模型中不存在 UI 对象、文件句柄或不可序列化状态。
14. 媒体时间解析结果不进入 Project JSON；解析调用前后 Project 完全等价。
15. content layers 顺序复用 Timeline Track 顺序，gap 与 outside Timeline 始终区分。

## 11. 校验与错误

Core 必须支持：

- 操作时的局部校验。
- 对整个 Project 执行完整校验。
- 加载外部数据前构建草稿，校验通过后再产生有效 Project。

错误至少应包含：

```text
code
message
entity_id | null
path | null
details
```

建议的稳定错误代码：

```text
duplicate_id
invalid_id
entity_not_found
invalid_time
invalid_time_range
invalid_project
invalid_asset
invalid_timeline
invalid_track
invalid_clip
source_out_of_bounds
track_type_mismatch
clip_overlap
frame_misaligned
conform_required
unsupported_conform
entity_in_use
invalid_metadata
unsupported_operation
invalid_track_order
```

异常消息可以调整，但错误代码应保持稳定，供 Compiler、UI 和测试判断。

## 12. API 使用草案

以下代码只表达预期使用方式，不锁定具体 Python 类签名：

```python
project = Project.create(name="Demo")

asset = project.add_asset(
    name="Camera A",
    uri="media/camera-a.mp4",
    streams=[
        VideoStream(
            id="video-0",
            duration=Time.seconds(20),
            frame_rate=FrameRate(25, 1),
        ),
        AudioStream(
            id="audio-0",
            duration=Time.seconds(20),
            sample_rate=48_000,
        ),
    ],
)

timeline = project.create_timeline(
    name="Main",
    edit_rate=FrameRate(25, 1),
)
project.set_main_timeline(timeline.id)

editor = project.edit_timeline(timeline.id)
v1 = editor.add_track(name="V1", kind=TrackKind.VIDEO)
a1 = editor.add_track(name="A1", kind=TrackKind.AUDIO)
s1 = editor.add_track(name="S1", kind=TrackKind.SUBTITLE)

video_clip = editor.insert_media_clip(
    track_id=v1.id,
    asset_id=asset.id,
    stream_id="video-0",
    at=Time.seconds(0),
    conform=ConformPolicy.NONE,
    source_range=TimeRange(
        start=Time.seconds(5),
        duration=Time.seconds(4),
    ),
)

editor.insert_media_clip(
    track_id=a1.id,
    asset_id=asset.id,
    stream_id="audio-0",
    at=Time.seconds(0),
    source_range=TimeRange(
        start=Time.seconds(5),
        duration=Time.seconds(4),
    ),
)

editor.insert_text_clip(
    track_id=s1.id,
    text="Movix v2",
    timeline_range=TimeRange(
        start=Time.seconds(1),
        duration=Time.seconds(2),
    ),
)

editor.split(video_clip.id, at=Time.seconds(2))
project.validate()

resolution = resolve_video_at(
    project,
    timeline.id,
    at=Time.seconds(1),
)
```

## 13. v0.1 验收场景

给定一个包含视频流和音频流的素材：

1. 创建一个 25 fps Timeline。
2. 创建 V1、A1 和 S1 三条轨道。
3. 将素材的视频流和音频流分别放入对应轨道。
4. 在 S1 添加一个 TextClip。
5. 移动、裁剪并分割视频片段。
6. 验证相邻片段合法、重叠片段被拒绝。
7. 验证越界 source_range 被拒绝。
8. 验证错误类型的 Stream 不能放入 Track。
9. 对完整 Project 执行校验并得到确定结果。
10. 将该模型交给后续 Project Format 后能够无损保存和恢复。
11. 在 Clip start、内部帧、最后一帧、相邻切点与 end 得到半开区间确定结果。
12. 区分 content、gap、空 Timeline 和 outside Timeline。
13. 验证 move、trim、split 后的 source time 映射连续且只读。
14. 验证 `conform=none` 的已知/未知帧率与 `nearest_frame` 的舍入、平局和 Stream 边缘规则。
15. 多 video Track 返回 bottom -> top 的全部层，非视频 Track 不参与。
16. Project JSON 往返前后解析结果等价，非法引用和未支持 conform 结构化失败。

## 14. 未来兼容性边界

v0.1 不实现 OpenTimelineIO，但保留未来编写适配器所需的基本条件：

- 使用精确时间与时间范围。
- 明确区分素材时间和时间轴时间。
- 明确表达 Asset、Track 和 Clip。
- 不把 UI 状态写入领域模型。
- 不让外部格式类型进入 Core API。

Movix 轨道使用绝对时间，空白区域隐式存在。未来 OTIO 适配器可以在导出时生成 Gap，在导入时将顺序项目转换为绝对时间。Core 不为此提前加入 Gap 或复制 OTIO 类型体系。

## 15. v0.1 设计决策摘要

- 时间线采用绝对时间定位。
- 时间范围采用左闭右开语义。
- 同一轨道默认禁止重叠。
- 空白区域隐式存在。
- 一个 MediaClip 引用一个 AssetStream。
- 字幕使用独立 TextClip。
- TimelineItem 只包含 MediaClip 和 TextClip。
- 不兼容视频帧率必须使用显式 conform 策略。
- 裁剪通过 Timeline 绝对时间驱动，并同步修改 source_range。
- Timeline 时长由内容计算。
- 修改通过受控 Core API 完成。
- 非法状态被拒绝，不自动修复。
- OTIO 兼容留给未来独立适配层。
- Core 只解析媒体时间，不读取、解码或呈现媒体。
- 媒体时间解析显式区分 content、gap 与 outside，并返回 bottom -> top 的全部视频层。
