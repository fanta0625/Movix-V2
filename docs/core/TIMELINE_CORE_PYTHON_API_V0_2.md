# Timeline Core Python API v0.2 契约

## 1. 文档状态

- 状态：v0.2 API 已实现（v0.9.1）
- 对应领域规格：`TIMELINE_CORE_V0_2.md`
- 前一版本：`TIMELINE_CORE_PYTHON_API_V0_1.md`
- 公共导入路径：`movix.core`

本文只列出 v0.2 新增和演进的 Python 公共接口。未修改的 v0.1 名称、签名和行为继续有效。调用方不得依赖 `movix.core` 内部子模块。

## 2. 公共导入

v0.2 新增以下公开名称：

```python
from movix.core import (
    AVClipLink,
    ContainerStreamBinding,
    LinkedAVClips,
    PROJECT_JSON_LEGACY_SCHEMAS,
    PROJECT_JSON_SUPPORTED_SCHEMAS,
    VideoDisplayTransform,
    VideoFrameRateMode,
)
```

既有 `PROJECT_JSON_SCHEMA` 仍是公开常量，但值演进为当前 writer schema：

```python
PROJECT_JSON_SCHEMA == "movix.project.v0.2"
PROJECT_JSON_LEGACY_SCHEMAS == ("movix.project.v0.1",)
PROJECT_JSON_SUPPORTED_SCHEMAS == (
    "movix.project.v0.2",
    "movix.project.v0.1",
)
```

`PROJECT_JSON_SUPPORTED_SCHEMAS` 表达 reader 支持范围，不表示 writer 可以输出 legacy schema。

## 3. 新枚举和值对象

### 3.1 `VideoFrameRateMode`

```python
class VideoFrameRateMode(str, Enum):
    CONSTANT = "constant"
    VARIABLE = "variable"
    UNKNOWN = "unknown"
```

公共构造 API 不接受等价裸字符串。

### 3.2 `ContainerStreamBinding`

```python
@dataclass(frozen=True, slots=True)
class ContainerStreamBinding:
    container_stream_index: int
    kind: StreamKind
    format_stream_id: int | None = None
```

构造失败抛出 `CoreError(code=invalid_stream_binding)`。

- index 必须是非负 int，bool 非法。
- kind 必须是 `StreamKind`。
- format ID 为 `None` 或 int，bool 非法。
- 值对象可比较、可 hash、不可修改。

### 3.3 `VideoDisplayTransform`

```python
@dataclass(frozen=True, slots=True)
class VideoDisplayTransform:
    rotation_degrees_cw: int = 0
    mirrored_horizontally: bool = False
```

只接受四个正交 rotation；mirror 必须是 bool。非法或不支持的变换抛出 `unsupported_operation`。

### 3.4 `AVClipLink`

```python
@dataclass(frozen=True, slots=True)
class AVClipLink:
    id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId
```

三个 ID 均须合法，两个成员 ID 必须不同。完整关系不变量由所属 Timeline 与 Project 校验。

## 4. Stream 构造器演进

### 4.1 `VideoStream`

```python
class VideoStream:
    def __init__(
        self,
        id: EntityId,
        duration: Time | None = None,
        frame_rate: FrameRate | None = None,
        metadata: Metadata | None = None,
        *,
        presentation_offset: Time = Time.zero(),
        frame_rate_mode: VideoFrameRateMode | None = None,
        display_transform: VideoDisplayTransform = VideoDisplayTransform(),
        binding: ContainerStreamBinding | None = None,
    ) -> None: ...

    id: EntityId
    duration: Time | None
    presentation_offset: Time
    frame_rate: FrameRate | None
    frame_rate_mode: VideoFrameRateMode
    display_transform: VideoDisplayTransform
    binding: ContainerStreamBinding | None
    metadata: Metadata
```

省略 `frame_rate_mode` 时，构造器根据 `frame_rate` 兼容推导。显式 mode 与 rate 的合法组合由领域规格固定。新增参数为 keyword-only，既有前三个值参数和 metadata 位置保持兼容。

### 4.2 `AudioStream`

```python
class AudioStream:
    def __init__(
        self,
        id: EntityId,
        duration: Time | None = None,
        sample_rate: int | None = None,
        metadata: Metadata | None = None,
        *,
        presentation_offset: Time = Time.zero(),
        binding: ContainerStreamBinding | None = None,
    ) -> None: ...

    id: EntityId
    duration: Time | None
    presentation_offset: Time
    sample_rate: int | None
    binding: ContainerStreamBinding | None
    metadata: Metadata
```

`sample_rate` 仍校验为正 int，但不再参与 AudioClip `source_range` 边界合法性判断。

### 4.3 binding 与 offset 共同规则

- `presentation_offset` 必须是非负 `Time`。
- `binding=None` 合法。
- 非空 binding 的 kind 必须与 Stream 类型一致。
- Core Stream ID 不会从 binding 生成，也不会被解析为物理 index。

## 5. Timeline 查询接口

Timeline 新增只读属性和查询：

```python
class Timeline:
    av_clip_links: tuple[AVClipLink, ...]

    def get_av_clip_link(self, link_id: EntityId) -> AVClipLink: ...

    def find_av_clip_link_for_clip(
        self,
        clip_id: EntityId,
    ) -> AVClipLink | None: ...
```

- `av_clip_links` 按 link ID 排序并以 tuple 暴露。
- `get_av_clip_link()` 对缺失 ID 返回 `entity_not_found`。
- `find_av_clip_link_for_clip()` 先要求 Clip 存在；存在但未关联时返回 `None`。
- 调用方不得维护第二份 link cache；修改后应通过 Project/Timeline 重新查询最新实体。

## 6. TimelineEditor 创建接口

### 6.1 关联已有 Clip

```python
class TimelineEditor:
    def link_av_clips(
        self,
        *,
        video_clip_id: EntityId,
        audio_clip_id: EntityId,
        link_id: EntityId | None = None,
    ) -> AVClipLink: ...
```

行为：

- 两个 Clip 必须已存在并满足全部 link 不变量。
- `link_id=None` 时生成当前 Timeline 中可用的稳定 ID；调用方不能依赖 UUID 具体格式。
- 显式 ID 原样保留；冲突返回 `duplicate_id`。
- 成功时只新增关系，不修改两个 Clip。
- 任一失败不改变 Project。

### 6.2 原子插入 pair

```python
@dataclass(frozen=True, slots=True)
class LinkedAVClips:
    link: AVClipLink
    video: MediaClip
    audio: MediaClip


class TimelineEditor:
    def insert_linked_av_clips(
        self,
        *,
        video_track_id: EntityId,
        audio_track_id: EntityId,
        asset_id: EntityId,
        video_stream_id: EntityId,
        audio_stream_id: EntityId,
        at: Time,
        asset_source_range: TimeRange,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_conform: ConformPolicy = ConformPolicy.NONE,
        video_name: str = "",
        audio_name: str = "",
        video_metadata: Metadata | None = None,
        audio_metadata: Metadata | None = None,
    ) -> LinkedAVClips: ...
```

`asset_source_range` 位于共同 Asset presentation-time 坐标。Core 精确计算：

```text
video local start = asset start - video presentation_offset
audio local start = asset start - audio presentation_offset
```

规则：

- 必须显式提供同一 Asset 中一个 VideoStream ID 和一个 AudioStream ID。
- video/audio Track 角色必须匹配。
- 两个本地 source range 都必须落入各自 Stream 的可用范围。
- audio source range 不按 `sample_rate` 量化。
- video conform 沿用 v0.1 规则；audio conform 固定为 `none`。
- 两个 Clip 和 link 的自动 ID 独立生成，显式 ID 必须可用。
- Core 先构造完整候选 Timeline，全部通过后一次替换；不暴露部分 pair。

## 7. 已关联成员的单 Clip API

v0.9.1 没有公开 linked move/trim/split/delete。以下既有 API 若目标属于 `AVClipLink`，抛出 `linked_edit_required`，Project 不变：

```text
delete_clip
move
trim_start
trim_end
split
merge_split
```

未关联 Clip 的既有行为不变。调用方不得通过依次操作两个成员模拟原子关联编辑。

## 8. Project API 与持久化

既有接口签名不变：

```python
project.to_dict()
Project.from_dict(data)
project.save_json(path)
Project.load_json(path)
project.validate()
```

行为演进：

- `to_dict()` / `save_json()` 只产生 `movix.project.v0.2`。
- `from_dict()` / `load_json()` 接受 v0.1 和 v0.2。
- v0.1 输入迁移到内存默认值，后续输出为 v0.2。
- `validate()` 额外验证 Stream/Track 角色、source bounds 和全部 link。
- Project JSON 格式见 `../formats/PROJECT_JSON_V0_2.md`。

## 9. 错误 API 演进

`ErrorCode` 新增：

```python
INVALID_STREAM_BINDING = "invalid_stream_binding"
INVALID_AV_LINK = "invalid_av_link"
LINKED_EDIT_REQUIRED = "linked_edit_required"
```

调用方继续只判断 `CoreError.code`，不解析英文 message。link 错误 details 会尽可能包含 link/member/Track/Stream ID；路径使用稳定实体路径或 Project JSON 字段路径。

## 10. 最小示例

```python
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)

project = Project.create(name="Linked A/V")
asset = project.add_asset(
    name="Camera",
    uri="media/camera.mp4",
    streams=(
        VideoStream(
            id="video-main",
            duration=Time.seconds(10),
            frame_rate=FrameRate(25, 1),
            presentation_offset=Time.seconds(1),
            binding=ContainerStreamBinding(2, StreamKind.VIDEO),
        ),
        AudioStream(
            id="audio-main",
            duration=Time.seconds(11),
            sample_rate=48_000,
        ),
    ),
)
timeline = project.create_timeline(name="Main", edit_rate=FrameRate(25, 1))
editor = project.edit_timeline(timeline.id)
v1 = editor.add_track(name="V1", kind=TrackKind.VIDEO)
a1 = editor.add_track(name="A1", kind=TrackKind.AUDIO)

pair = editor.insert_linked_av_clips(
    video_track_id=v1.id,
    audio_track_id=a1.id,
    asset_id=asset.id,
    video_stream_id="video-main",
    audio_stream_id="audio-main",
    at=Time.zero(),
    asset_source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
)

assert pair.video.source_range.start == Time.seconds(1)
assert pair.audio.source_range.start == Time.seconds(2)
assert editor.timeline.find_av_clip_link_for_clip(pair.video.id) == pair.link
```

## 11. v0.2 不提供的 API

- 不提供 cadence probe、Container 打开、Stream 自动选择或 binding 修复。
- 不提供 linked move/trim/split/delete/merge。
- 不提供 detach/unlink、通用 group、audio resolver 或 sample mapping。
- 不提供 history、undo/redo、app intent、Qt 或 exporter 类型。
