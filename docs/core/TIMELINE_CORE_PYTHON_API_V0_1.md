# Timeline Core Python API v0.1 契约

## 1. 文档状态

- 状态：v0.1-alpha API 契约
- 对应领域规格：`TIMELINE_CORE_V0_1.md`
- 公共导入路径：`movix.core`

本文固定 Timeline Core v0.1 的 Python 公共接口和可观察行为，不规定内部文件拆分、数据结构或算法。

领域语义以 `TIMELINE_CORE_V0_1.md` 为准；Python 名称、参数、返回值和异常以本文为准。两份文档发生冲突时，必须先修订文档，不能由实现自行选择。

## 2. API 边界

调用方只依赖以下公共入口：

```python
from movix.core import (
    Asset,
    AssetStream,
    AudioStream,
    ConformPolicy,
    CoreError,
    ErrorCode,
    EntityId,
    FrameRate,
    JSONValue,
    MediaClip,
    Metadata,
    Project,
    PROJECT_JSON_SCHEMA,
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoLayer,
    ResolvedVideoOutsideTimeline,
    SecondsValue,
    SplitResult,
    StreamKind,
    TextClip,
    Time,
    Timeline,
    TimelineEditor,
    TimelineItem,
    TimeRange,
    Track,
    TrackKind,
    VideoStream,
    VideoTimeResolution,
    resolve_video_at,
)
```

内部子模块不是公共 API。调用方不得依赖 `movix.core` 之外的实现路径。

Core 不导入或暴露：

- PySide6 或其他 UI 类型。
- `.movix` ZIP 容器或外部工程格式序列化器。
- 媒体探测、解码、播放状态、画面呈现和文件系统类型。
- AI Planner 或 Timeline Compiler 类型。

Core 暴露 Project JSON v0.1 的最小持久化 API，具体格式见 `../formats/PROJECT_JSON_V0_1.md`。

## 3. 通用约定

### 3.1 ID

```python
EntityId = str
```

- ID 必须是非空字符串。
- 工厂方法中省略 ID 时，由 Core 生成稳定 ID。
- 调用方提供 ID 时，Core 原样保留；重复 ID 返回 `duplicate_id`。
- 调用方不能依赖自动 ID 的具体 UUID 版本或文本格式。
- Asset ID 和 Timeline ID 在 Project 内唯一，Stream ID 在 Asset 内唯一，Track ID 和 TimelineItem ID 在 Timeline 内唯一。

### 3.2 只读状态

- Project 是唯一可修改的聚合根。
- Asset、Timeline、Track、MediaClip 和 TextClip 对调用方只读。
- 集合属性返回 tuple 或只读 Mapping，不返回可直接修改的内部 list 或 dict。
- 调用方不能依赖 Python 对象身份；实体身份只由 ID 决定。
- 修改操作返回修改后的最新实体。旧引用不保证反映后续修改，调用方可以通过 ID 重新查询。

### 3.3 原子修改

所有修改操作必须满足：

```text
完整成功，或工程状态完全不变
```

发生 CoreError 时，不得留下部分插入、部分裁剪、错误排序或已分配但可见的右侧 Split 片段。

### 3.4 Metadata

```python
JSONValue = None | bool | int | float | str | list[JSONValue] | dict[str, JSONValue]
Metadata = Mapping[str, JSONValue]
```

- Core 在接收 metadata 时执行深拷贝。
- 对外返回只读快照，调用方修改原始 dict 不得影响 Core。
- NaN、Infinity 和其他非标准 JSON 值非法。
- 顶层命名空间遵循 `movix.*`、`plugin.<plugin_id>` 或 `adapter.<format_name>`。
- 非法 metadata 返回 `invalid_metadata`。
- v0.1 只在实体创建时接收 metadata，不提供独立 metadata 修改 API。

## 4. 枚举

所有枚举值使用稳定的小写字符串。

```python
class StreamKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


class TrackKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"


class ConformPolicy(str, Enum):
    NONE = "none"
    NEAREST_FRAME = "nearest_frame"
```

v0.1 不接受枚举之外的字符串作为等价输入。

## 5. 时间 API

### 5.1 Time

```python
SecondsValue = int | str | Decimal | Fraction


@dataclass(frozen=True, slots=True)
class Time:
    value: int
    timescale: int

    @classmethod
    def zero(cls) -> Time: ...

    @classmethod
    def seconds(cls, value: SecondsValue) -> Time: ...

    @classmethod
    def frames(cls, frame_count: int, rate: FrameRate) -> Time: ...

    def to_fraction(self) -> Fraction: ...

    def __add__(self, other: Time) -> Time: ...
    def __sub__(self, other: Time) -> Time: ...
    def __neg__(self) -> Time: ...
```

契约：

- `timescale` 必须大于 0。
- value 和 timescale 必须是 int，bool 不视为合法 int。
- `Time.seconds()` 接受 int、str、Decimal 和 Fraction，拒绝 float 与 bool。
- 加减、排序、相等判断和 hash 都按精确有理数值工作。
- `Time(1, 2) == Time(2, 4)` 必须为 True。
- `to_fraction()` 返回 Fraction，不提供隐式 float 转换。

```python
Time.seconds(5)       # Time(5, 1)
Time.seconds("2.5")   # Time(5, 2)
Time.seconds(2.5)     # invalid_time
```

### 5.2 FrameRate

```python
@dataclass(frozen=True, slots=True)
class FrameRate:
    numerator: int
    denominator: int = 1

    @property
    def frame_duration(self) -> Time: ...

    def is_compatible_with(self, other: FrameRate) -> bool: ...
    def is_aligned(self, time: Time) -> bool: ...
```

契约：

- numerator 和 denominator 必须是正整数。
- FrameRate 的相等判断与 hash 使用精确有理数值，`FrameRate(50, 2) == FrameRate(25, 1)`。
- 相同帧率或整数倍帧率兼容，使用有理数精确判断。
- `is_aligned(time)` 当且仅当 `time_seconds * frame_rate` 是整数。

### 5.3 TimeRange

```python
@dataclass(frozen=True, slots=True)
class TimeRange:
    start: Time
    duration: Time

    @classmethod
    def from_start_end(cls, start: Time, end: Time) -> TimeRange: ...

    @property
    def end(self) -> Time: ...

    def contains(self, time: Time) -> bool: ...
    def contains_strict(self, time: Time) -> bool: ...
    def overlaps(self, other: TimeRange) -> bool: ...
    def is_adjacent_to(self, other: TimeRange) -> bool: ...
```

契约：

- duration 必须大于 0。
- `contains()` 使用左闭右开语义。
- `contains_strict()` 不包含 start 和 end。
- 首尾相接的范围不重叠，但互相 adjacent。
- TimeRange 值对象允许负 start；放入实体时再拒绝负的实体时间范围。

## 6. 素材流 API

AssetStream 是封闭联合类型：

```python
AssetStream = VideoStream | AudioStream
```

### 6.1 VideoStream

```python
@dataclass(frozen=True, slots=True)
class VideoStream:
    id: EntityId
    duration: Time | None = None
    frame_rate: FrameRate | None = None
    metadata: Metadata | None = None

    @property
    def kind(self) -> StreamKind: ...  # VIDEO
```

### 6.2 AudioStream

```python
@dataclass(frozen=True, slots=True)
class AudioStream:
    id: EntityId
    duration: Time | None = None
    sample_rate: int | None = None
    metadata: Metadata | None = None

    @property
    def kind(self) -> StreamKind: ...  # AUDIO
```

共同契约：

- duration 非空时必须大于 0。
- frame_rate 非空时必须有效。
- sample_rate 非空时必须是正整数。
- Stream ID 在所属 Asset 中唯一。

## 7. 实体只读接口

以下实体由 Project 或 TimelineEditor 创建，调用方不直接实例化。

```python
class Asset:
    id: EntityId
    name: str
    uri: str
    streams: tuple[AssetStream, ...]
    metadata: Metadata

    def get_stream(self, stream_id: EntityId) -> AssetStream: ...


class MediaClip:
    id: EntityId
    name: str
    asset_id: EntityId
    stream_id: EntityId
    source_range: TimeRange
    timeline_range: TimeRange
    conform: ConformPolicy
    metadata: Metadata


class TextClip:
    id: EntityId
    name: str
    text: str
    timeline_range: TimeRange
    metadata: Metadata


TimelineItem = MediaClip | TextClip


class Track:
    id: EntityId
    name: str
    kind: TrackKind
    items: tuple[TimelineItem, ...]
    metadata: Metadata


class Timeline:
    id: EntityId
    name: str
    edit_rate: FrameRate
    tracks: tuple[Track, ...]
    metadata: Metadata

    @property
    def duration(self) -> Time: ...

    def get_track(self, track_id: EntityId) -> Track: ...
    def get_item(self, item_id: EntityId) -> TimelineItem: ...
```

Clip 契约：

- MediaClip 和 TextClip 的 id 必须是非空字符串，name 必须是字符串。
- 所有实体 TimeRange 的 start 必须不小于 0。
- MediaClip 的 source_range.duration 与 timeline_range.duration 必须相等。
- MediaClip conform 必须是 ConformPolicy，不接受等价裸字符串。
- TextClip text 必须是字符串，可以为空。

Track 契约：

- id 必须是非空字符串，name 必须是字符串。
- kind 必须是 TrackKind，不接受等价裸字符串。
- items 对外暴露为 tuple，并按 `(timeline_range.start, item.id)` 排序。
- video/audio Track 只接受 MediaClip，subtitle Track 只接受 TextClip。
- 同一 Track 内 Item ID 唯一且时间范围不能重叠。

Asset 契约：

- id 必须是非空字符串。
- name 必须是字符串，可以为空。
- uri 必须是非空字符串；Core 不检查其指向的资源是否存在。
- streams 至少包含一个 VideoStream 或 AudioStream，并保持输入顺序。
- Stream ID 在 Asset 内唯一。
- get_stream() 查询不存在的 ID 时返回 `entity_not_found`。

查询不存在的 ID 返回 `entity_not_found`。空 Timeline 的 duration 为 `Time.zero()`；非空 Timeline 的 duration 是所有 Item timeline_range.end 的最大值。

## 8. Project 聚合 API

```python
class Project:
    id: EntityId
    name: str
    assets: tuple[Asset, ...]
    timelines: tuple[Timeline, ...]
    main_timeline_id: EntityId | None
    metadata: Metadata

    @classmethod
    def create(
        cls,
        *,
        name: str,
        project_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Project: ...

    def add_asset(
        self,
        *,
        name: str,
        uri: str,
        streams: Sequence[AssetStream],
        asset_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Asset: ...

    def remove_asset(self, asset_id: EntityId) -> Asset: ...

    def create_timeline(
        self,
        *,
        name: str,
        edit_rate: FrameRate,
        timeline_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Timeline: ...

    def remove_timeline(self, timeline_id: EntityId) -> Timeline: ...

    def set_main_timeline(self, timeline_id: EntityId | None) -> None: ...

    def get_asset(self, asset_id: EntityId) -> Asset: ...
    def get_timeline(self, timeline_id: EntityId) -> Timeline: ...
    def edit_timeline(self, timeline_id: EntityId) -> TimelineEditor: ...
    def validate(self) -> None: ...

    def to_dict(self) -> dict[str, JSONValue]: ...

    @classmethod
    def from_dict(cls, data: object) -> Project: ...

    def save_json(self, path: str | PathLike[str]) -> None: ...

    @classmethod
    def load_json(cls, path: str | PathLike[str]) -> Project: ...
```

契约：

- `add_asset()` 至少需要一个 Stream，Stream ID 不能重复。
- 被 MediaClip 引用的 Asset 不能删除，返回 `entity_in_use`。
- main Timeline 不能直接删除，返回 `entity_in_use`。
- `set_main_timeline(None)` 显式清空 main Timeline。
- 删除非 main Timeline 时，其拥有的 Track 和 Item 一同移除。
- `validate()` 按 Project、Asset、Timeline、Track、Item 的确定顺序执行完整校验；合法时返回 None，发现首个错误时抛出 CoreError。
- `to_dict()` 返回 Project JSON v0.1 字典，schema 为 `PROJECT_JSON_SCHEMA`。
- `from_dict()` 从 Project JSON v0.1 字典构建 Project，并执行完整校验。
- `save_json()` 使用 UTF-8 写入 Project JSON v0.1。
- `load_json()` 使用 UTF-8 读取 Project JSON v0.1，并执行完整校验。
- Project JSON 的格式契约由 `../formats/PROJECT_JSON_V0_1.md` 定义。

## 9. 只读视频媒体时间解析 API

结果类型是不可变、带 slots 的纯值对象，不保存 Core 实体引用或媒体后端对象：

```python
@dataclass(frozen=True, slots=True)
class ResolvedVideoLayer:
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy


@dataclass(frozen=True, slots=True)
class ResolvedVideoContent:
    timeline_id: EntityId
    timeline_time: Time
    layers: tuple[ResolvedVideoLayer, ...]  # bottom -> top，非空

    @property
    def visible(self) -> ResolvedVideoLayer: ...


@dataclass(frozen=True, slots=True)
class ResolvedVideoGap:
    timeline_id: EntityId
    timeline_time: Time


@dataclass(frozen=True, slots=True)
class ResolvedVideoOutsideTimeline:
    timeline_id: EntityId
    timeline_time: Time
    timeline_duration: Time


VideoTimeResolution = (
    ResolvedVideoContent
    | ResolvedVideoGap
    | ResolvedVideoOutsideTimeline
)


def resolve_video_at(
    project: Project,
    timeline_id: EntityId,
    at: Time,
) -> VideoTimeResolution: ...
```

共同契约：

- 调用方只从 `movix.core` 导入这些名称，不依赖内部 `media_time` 模块。
- API 必须显式接收 `timeline_id`，不隐式使用 `main_timeline_id`。
- resolver 是纯只读函数；调用前后 `project.to_dict()` 完全等价，不产生 history 或 dirty。
- `at` 必须是非负 `Time`。有效范围 `[0, timeline.duration)` 内还必须对齐 `timeline.edit_rate`。
- `at >= timeline.duration` 返回 `ResolvedVideoOutsideTimeline`；空 Timeline 的 `at == 0` 同样返回 outside。
- 有效范围内没有 video Clip 命中时返回 `ResolvedVideoGap`，不把 gap 建模为 TimelineItem。
- content `layers` 按 Timeline 中 video Track 的原顺序 bottom -> top 返回全部命中层；`visible is layers[-1]` 的等价语义只表示当前完全覆盖规则。
- audio 与 subtitle Track 不进入 layers，但其 Item 可以决定 Timeline duration。

命中层映射：

```text
source_time = clip.source_range.start + (at - clip.timeline_range.start)
```

- `conform=none` 时 `sample_time == source_time`。已知 source frame rate 时 source time 必须对齐且返回绝对整数 `source_frame`；未知时返回 `None`。
- `conform=nearest_frame` 要求已知 source frame rate；最近帧平局选择较早帧。`sample_time` 可以位于 source range 边缘外不足半帧，但已知 Stream duration 时必须满足 `sample_time < duration`。
- 未知 frame rate 的 nearest-frame 与其他未支持 conform 返回 `unsupported_conform`。
- 缺失 Timeline、Asset 或 Stream 引用返回 `entity_not_found`；video Track 命中非视频 Stream 返回 `track_type_mismatch`；有效范围内查询未对齐返回 `frame_misaligned`。
- resolver 不读取 Asset URI，不报告文件或 decoder 错误，也不修改 Project JSON schema。

## 10. TimelineEditor 修改 API

TimelineEditor 是无 UI 依赖的领域编辑服务。它绑定 Project 和一个 Timeline ID，但自身不属于可序列化工程数据。

```python
class TimelineEditor:
    @property
    def timeline(self) -> Timeline: ...

    def add_track(
        self,
        *,
        name: str,
        kind: TrackKind,
        index: int | None = None,
        track_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Track: ...

    def remove_track(self, track_id: EntityId) -> Track: ...

    def reorder_track(self, track_id: EntityId, target_ordinal: int) -> Track: ...

    def insert_media_clip(
        self,
        *,
        track_id: EntityId,
        asset_id: EntityId,
        stream_id: EntityId,
        at: Time,
        source_range: TimeRange,
        name: str = "",
        conform: ConformPolicy = ConformPolicy.NONE,
        clip_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> MediaClip: ...

    def insert_text_clip(
        self,
        *,
        track_id: EntityId,
        text: str,
        timeline_range: TimeRange,
        name: str = "",
        clip_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> TextClip: ...

    def delete_clip(self, clip_id: EntityId) -> TimelineItem: ...

    def move(
        self,
        clip_id: EntityId,
        *,
        new_start: Time,
        target_track_id: EntityId | None = None,
    ) -> TimelineItem: ...

    def trim_start(self, clip_id: EntityId, new_start: Time) -> TimelineItem: ...
    def trim_end(self, clip_id: EntityId, new_end: Time) -> TimelineItem: ...
    def split(
        self,
        clip_id: EntityId,
        at: Time,
        *,
        right_clip_id: EntityId | None = None,
    ) -> SplitResult: ...

    def merge_split(
        self,
        left_clip_id: EntityId,
        right_clip_id: EntityId,
    ) -> TimelineItem: ...
```

### 10.1 Track 操作

- add_track() 的 index 为空时追加到末尾。
- add_track() 的 index 合法范围是 `0 <= index < track_count`；追加时允许
  `index == track_count`。
- remove_track() 只允许删除空 Track，非空时返回 `entity_in_use`。
- reorder_track() 的 target_ordinal 是目标 TrackKind 子序列中的最终 ordinal，合法范围是
  `0 <= target_ordinal < same_kind_count`；bool、非整数和越界值返回
  `invalid_track_order`。它只重排该 kind 占据的全局槽位，其他 kind 的槽位与顺序不变；
  Track ID、kind、name、metadata 和 items 不变，同 ordinal 为 no-op。

### 10.2 插入 MediaClip

- timeline_range.start 等于 at。
- timeline_range.duration 等于 source_range.duration。
- TrackKind 必须与 AssetStream kind 一致。
- at 和 source_range.start 必须不小于 0。
- 已知源 duration 时，source_range.end 不能越界。
- 视频 Timeline 边界必须对齐 edit_rate。
- `conform=none` 时，已知视频源帧率必须兼容且源边界对齐源帧。
- 不兼容帧率使用默认 NONE 时返回 `conform_required`。
- `nearest_frame` 只允许已知 source frame_rate 的视频流。
- 音频 source_range 边界必须对齐已知 sample_rate。
- 与同轨片段重叠时返回 `clip_overlap`。

### 10.3 插入 TextClip

- 只允许插入 subtitle Track。
- timeline_range.start 必须不小于 0。
- text 必须是 str，可以为空。
- 与同轨片段重叠时返回 `clip_overlap`。

### 10.4 移动

- move() 使用 Timeline 绝对时间，采用非波纹语义。
- timeline_range.start 改为 new_start，duration 保持不变。
- MediaClip source_range 完全不变。
- target_track_id 为空时保留原 Track。
- 跨轨移动必须满足目标 Track 类型。
- 移动期间 Clip ID 保持不变，不修改其他 Item。
- `move_clips(moves: Sequence[ClipMove])` 是单项 `move()` 之外的批量原子入口：它接收完整 `ClipMove` 集合，并从同一个 before Timeline 构造与验证唯一 final Timeline。同批全部参与者的旧 placement 先被移除再按各自 target 加入，因此 final 布局合法时不会因中间态重叠被拒绝；参与者唯一、非负且 frame 对齐、target 类型兼容、link range 与 final-state collision 全部通过才提交，任一失败时 Project 不变。已关联成员必须成对出现在同一 batch，否则返回 `linked_edit_required`。

### 10.5 裁剪

- trim_start() 与 trim_end() 使用 Timeline 绝对时间。
- 两个 API 均可向内缩短或向外扩展指定边界；新的范围必须保持正时长。
- trim_start() 同步增加 MediaClip 的 source_range.start，并保持两个 end 不变。
- trim_end() 保持两个 start 不变，同步缩短两个 duration。
- TextClip 只修改 timeline_range。
- 裁剪采用非波纹语义，不移动其他 Item。
- 返回值是裁剪后的最新 TimelineItem。

示例：

```text
裁剪前：source [5s, 9s), timeline [0s, 4s)
trim_start(clip_id, 1s)
裁剪后：source [6s, 9s), timeline [1s, 4s)
```

### 10.6 分割

```python
@dataclass(frozen=True, slots=True)
class SplitResult:
    left: TimelineItem
    right: TimelineItem
```

- at 必须严格位于原 timeline_range 内部。
- 左侧保留原 ID。right_clip_id 为空时，右侧自动获得新的可用 ID；非空时，右侧必须使用该合法、未占用且不同于左侧 ID 的值。
- MediaClip 按相同 offset 拆分 source_range 和 timeline_range。
- TextClip 左右两侧保留相同 text。
- name、metadata、Asset 引用和 conform 按领域规格复制。
- 两侧留在原 Track，其他 Item 不变。
- 返回的 left 和 right 都是分割后的最新实体。

### 10.7 严格 split-compatible 合并

- merge_split() 是结构性编辑历史回放的严格逆操作，不是通用 Clip merge。
- Core 不记录 split 血缘；它只验证调用时可观察到的 split-compatible pair，不声称两个 Clip 必然来自同一次历史 split。
- 两个 ID 必须不同，两个 Clip 必须位于同一 Track，且左侧 timeline_range.end 必须等于右侧 timeline_range.start。
- 两者必须同类型。MediaClip 的 name、asset_id、stream_id、conform、metadata 必须相等，且 source_range 连续；TextClip 的 name、text、metadata 必须相等。
- 成功时移除右侧 Clip，以保持左侧 ID 的 Clip 覆盖两个连续范围；MediaClip 的 source_range 同步合并。
- Core 在所有兼容性与领域校验完成后单次提交 Track 更新。非 split-compatible pair 返回 `invalid_clip`，缺失实体仍返回 `entity_not_found`，任何失败均不改变 Project。

## 11. 错误 API

```python
class ErrorCode(str, Enum):
    DUPLICATE_ID = "duplicate_id"
    INVALID_ID = "invalid_id"
    ENTITY_NOT_FOUND = "entity_not_found"
    INVALID_TIME = "invalid_time"
    INVALID_TIME_RANGE = "invalid_time_range"
    INVALID_PROJECT = "invalid_project"
    INVALID_ASSET = "invalid_asset"
    INVALID_TIMELINE = "invalid_timeline"
    INVALID_TRACK = "invalid_track"
    INVALID_CLIP = "invalid_clip"
    SOURCE_OUT_OF_BOUNDS = "source_out_of_bounds"
    TRACK_TYPE_MISMATCH = "track_type_mismatch"
    CLIP_OVERLAP = "clip_overlap"
    FRAME_MISALIGNED = "frame_misaligned"
    CONFORM_REQUIRED = "conform_required"
    UNSUPPORTED_CONFORM = "unsupported_conform"
    ENTITY_IN_USE = "entity_in_use"
    INVALID_METADATA = "invalid_metadata"
    INVALID_OPERATION = "invalid_operation"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    INVALID_TRACK_ORDER = "invalid_track_order"


class CoreError(Exception):
    code: ErrorCode
    message: str
    entity_id: EntityId | None
    path: str | None
    details: Mapping[str, JSONValue]
```

契约：

- 调用方使用 code 判断错误类型，不解析 message。
- 所有公开构造、查询和修改 API 的领域校验失败都抛出 CoreError，不使用 assert 表达可预期错误。
- message 面向开发者，可以改进措辞但不能改变 code 语义。
- details 只包含 JSON 可序列化值。
- path 使用点分路径，例如 `timelines.t1.tracks.v1.items.c1`。
- 不支持的变速、转场或嵌套时间线返回 `unsupported_operation`。
- 操作参数组合本身非法（例如未提供任何 video/audio component、track 与 stream 只提供其一时不完整配对、要求参与位移的轨道不满足参与条件）返回 `invalid_operation`，不误报为媒体缺失、轨道锁定、时间越界或 Clip 重叠。

## 12. 完整使用示例

```python
from movix.core import (
    AudioStream,
    ConformPolicy,
    FrameRate,
    Project,
    ResolvedVideoContent,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    resolve_video_at,
)

project = Project.create(name="Demo")

asset = project.add_asset(
    name="Camera A",
    uri="media/camera-a.mp4",
    streams=(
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
    ),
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
    source_range=TimeRange(
        start=Time.seconds(5),
        duration=Time.seconds(4),
    ),
    conform=ConformPolicy.NONE,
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

trimmed = editor.trim_start(video_clip.id, Time.seconds(1))
parts = editor.split(trimmed.id, Time.seconds(2))

assert parts.left.id == video_clip.id
assert parts.right.id != video_clip.id
project.validate()

resolution = resolve_video_at(project, timeline.id, Time.seconds(1))
assert isinstance(resolution, ResolvedVideoContent)
assert resolution.visible.clip_id == video_clip.id
```

## 13. 契约测试清单

实现进入完成状态前，至少固定以下行为：

1. Time 精确运算、等价 hash 和 float 拒绝。
2. FrameRate 兼容性与帧对齐。
3. TimeRange 左闭右开、重叠和相邻判断。
4. ID 自动生成、显式保留和重复拒绝。
5. AssetStream 类型、时长、帧率与采样率校验。
6. Track 类型约束和同轨重叠拒绝。
7. 不兼容视频帧率要求显式 conform。
8. MediaClip 插入时的源范围和时间线范围推导。
9. move() 不改变 source_range，也不产生 ripple。
10. trim_start() 和 trim_end() 的同步范围变化与原子失败。
11. MediaClip split 的 offset、ID 和引用规则。
12. TextClip split 后左右文本相同。
13. 非空 Track、被引用 Asset 和 main Timeline 的删除拒绝。
14. Track 重排和非法索引拒绝。
15. metadata 深拷贝、只读暴露和命名空间校验。
16. 任意失败操作前后的 Project 状态完全一致。
17. resolver 的 content、gap、outside、半开边界、空 Timeline 与 edit-rate 对齐校验。
18. move、trim、split 后 source time 映射和 Project JSON 往返前后结果一致。
19. `conform=none` 已知/未知帧率与 `nearest_frame` 向上、向下、平局、source range/Stream 边缘。
20. 多 video Track layers 的 bottom -> top 顺序、非视频 Track 排除和 `visible`。
21. resolver 的非法引用、错误 Stream kind、未支持 conform 结构化失败和调用前后 Project 等价。
22. `tests/vectors/media_time/v0_1` 的语言无关 JSON 向量由 Python 适配器全部通过。

## 14. v0.1 不提供的 API

- 不提供 Transition、Effect、Keyframe、Speed 或 Nested Timeline API。
- 不提供 ripple trim、ripple delete 或自动移动其他片段。
- 不提供 ripple trim、roll trim、slip 或 slide。
- 不提供音视频 link group。
- Core 不提供 undo/redo Command；当前由 `movix.editing` 在 Core 外组合本文操作，Core 不依赖该模块。
- 不提供事件总线或 UI 通知机制。
- 不提供 `.movix` ZIP 容器。
- 不提供 OTIO 类型或适配器。
- 不提供媒体读取、解码、播放状态、画面呈现或媒体 I/O 错误；只提供纯只读媒体时间解析。
- 不保证多线程并发修改安全。
