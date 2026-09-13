# Timeline Core Python API v0.2 契约

## 1. 文档状态

- 状态：**Historical/Superseded v0.2 API增量快照**（v0.9.1/v0.9.3）。其中`AVClipLink`、binding、Stream与精确时间等仍存在的概念须以当前Core代码/Contract解释；v0.2 Project常量、plural Timeline、`TimelineEditSession`和示例不是当前API。2026-08-20的`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`以§12登记当前Core/Editing后继边界。
- 对应领域规格：`TIMELINE_CORE_V0_2.md`
- 前一版本：`TIMELINE_CORE_PYTHON_API_V0_1.md`
- 公共导入路径：`movix.core`
- 当前authority：package `__all__`、Project JSON v0.4、Sequence/Program Model与Project-level Unified History。v0.1-v0.3 reader/migration及旧Timeline history已经删除。

本文§§2–11只记录v0.2当时新增和演进的Python接口；其中“继续有效”“当前writer”与公共导入表均限定于该Historical版本。调用方不得从本历史快照推断当前公共面，当前准确名称只以package `__all__`为准。

## 2. Historical/Superseded v0.2公共导入快照

v0.2当时新增以下公开名称；该列表不是当前API Map或runtime manifest：

```python
from movix.core import (
    AVClipLink,
    ContainerStreamBinding,
    LinkedAVClips,
    LinkedAVSplitIds,
    LinkedAVSplitResult,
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

## 7. 关联 A/V 编辑 API

### 7.1 结果和值类型

```python
@dataclass(frozen=True, slots=True)
class LinkedAVSplitIds:
    right_video_clip_id: EntityId
    right_audio_clip_id: EntityId
    right_link_id: EntityId


@dataclass(frozen=True, slots=True)
class LinkedAVSplitResult:
    left: LinkedAVClips
    right: LinkedAVClips
```

`LinkedAVSplitIds` 的三个字段都必须是合法 ID，两个 Clip ID 必须不同。占用检查在 split 调用中执行；TimelineItem 和 link 仍使用各自既有 ID 命名空间。

### 7.2 聚合操作

```python
class TimelineEditor:
    def move_linked_av(
        self,
        link_id: EntityId,
        *,
        new_start: Time,
        target_video_track_id: EntityId | None = None,
        target_audio_track_id: EntityId | None = None,
    ) -> LinkedAVClips: ...

    def trim_linked_av_start(
        self,
        link_id: EntityId,
        new_start: Time,
    ) -> LinkedAVClips: ...

    def trim_linked_av_end(
        self,
        link_id: EntityId,
        new_end: Time,
    ) -> LinkedAVClips: ...

    def split_linked_av(
        self,
        link_id: EntityId,
        at: Time,
        *,
        right_ids: LinkedAVSplitIds | None = None,
    ) -> LinkedAVSplitResult: ...

    def merge_linked_av_split(
        self,
        left_link_id: EntityId,
        right_link_id: EntityId,
    ) -> LinkedAVClips: ...

    def delete_linked_av(self, link_id: EntityId) -> LinkedAVClips: ...
```

行为：

- `move_linked_av()` 同步移动两个成员；两个 target Track 独立可选，省略时各自保留原 Track。
- 两个 trim API 接收 Timeline 绝对时间。start trim 同步平移两个本地 source start，end trim 保持 source start；都保留精确逻辑 Time。
- split 左侧保留原 video/audio/link ID，右侧使用或生成三个可用 ID；返回值公开全部实际实体。
- strict merge 只接受当前可观察状态与合法 split 完全兼容的左右 pair，保留左侧 ID 并删除右侧实体。
- delete 返回删除前完整 pair。
- 所有操作在完整候选 Timeline 校验后只调用一次 replacement；任一 `CoreError` 下 Project 不变。
- binding 缺失或 mixed 不触发 CoreError；`presentation_offset` 继续参与共同 Asset presentation range。

### 7.3 单 Clip 防破坏边界

以下既有 API 若目标属于 `AVClipLink`，抛出 `linked_edit_required`，Project 不变：

```text
delete_clip
move
trim_start
trim_end
split
merge_split
```

未关联 Clip 的既有行为不变。调用方必须先用 `find_av_clip_link_for_clip()` 解析关系，再调用关联 API；不得通过依次操作两个成员模拟原子关联编辑。

### 7.4 Historical/Superseded `movix.editing`关联history API

本节旧command与`TimelineEditSession`已经从当前公共面和产品代码删除。当前唯一history owner是每标签`ProjectSession`，公开编辑能力通过`ProjectEditSession` façade提交；以下只保留历史回放语义证据。

以下类型通过 `movix.editing` 明确导出：

```python
from movix.editing import (
    AVClipLinkSnapshot,
    DeleteLinkedAVCommand,
    LinkedAVSnapshot,
    MoveLinkedAVCommand,
    PlacedClipSnapshot,
    SplitLinkedAVCommand,
    TimelineEditSession,
    TrimLinkedAVEndCommand,
    TrimLinkedAVStartCommand,
)
```

```python
@dataclass(frozen=True, slots=True)
class PlacedClipSnapshot:
    track_id: EntityId
    clip: ClipSnapshot


@dataclass(frozen=True, slots=True)
class AVClipLinkSnapshot:
    link_id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId


@dataclass(frozen=True, slots=True)
class LinkedAVSnapshot:
    link: AVClipLinkSnapshot
    video: PlacedClipSnapshot
    audio: PlacedClipSnapshot
```

`TimelineEditSession.move/trim_start/trim_end/delete/split` 接受任一成员 Clip ID。未关联 Clip 沿用单 Clip command；已关联成员自动映射到同一 link，并记录一个 `MoveLinkedAVCommand`、`TrimLinkedAVStartCommand`、`TrimLinkedAVEndCommand`、`DeleteLinkedAVCommand` 或 `SplitLinkedAVCommand`。move 的 `target_track_id` 只映射到被选成员的 video/audio 角色，另一成员保留原 Track。

关联 command 的回放只调用一个 Core 聚合 API。delete undo 用一次 `insert_linked_av_clips()` 恢复完整 pair；split undo 使用 strict merge，redo 通过保存的 `LinkedAVSplitIds` 复用三个右侧 ID。局部状态不匹配返回 `EditingError(code="history_conflict")`，不推进 cursor。binding 不进入 snapshot 或冲突比较。

## 8. Historical/Superseded v0.2 Project API与持久化

本节只描述v0.2当时的reader/writer。当前唯一格式与完整性规则见[Project JSON v0.4](../formats/PROJECT_JSON_V0_4.md)，不存在v0.1-v0.3 runtime reader或migration。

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

关联编辑继续复用 `invalid_time` / `invalid_time_range`、`duplicate_id`、`entity_not_found`、`track_type_mismatch`、`clip_overlap`、`source_out_of_bounds` 与视频 frame/conform 错误。strict merge 的结构兼容性失败使用 `invalid_av_link`。显式 split ID 在定位 link 前完成格式和占用检查；任何失败均不提交候选 Timeline。

## 10. Historical/Superseded v0.2最小示例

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

## 11. Historical v0.2不提供的API

- 不提供 cadence probe、Container 打开、Stream 自动选择或 binding 修复。
- v0.2当时不提供detach/unlink、通用group、audio resolver或sample mapping；这不是§12已接受后继行为的限制。
- `movix.core` 不保存 history、undo/redo、app intent、Qt 或 exporter 类型；平台无关的关联 undo/redo 由独立 `movix.editing` 包提供，且 history 不进入 Project JSON。

## 12. Accepted后继：编辑link与节目音频分离

`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`锁定以下当前Core/Editing Contract边界：

1. Audio Track上的Audio `MediaClip`无论是否属于`AVClipLink`都保持合法；audio-only Project内容和独立Audio Clip不需要新Core类型、兼容字段或持久schema。
2. `AVClipLink`只约束一个已存在的video/audio pair如何共同编辑。Timeline完整性只验证存在的link及其成员，不要求每个Audio Clip必须linked，也不把link变成Program inclusion、capability或decoder binding。
3. “解除音画关联”按exact link identity删除一项现有`AVClipLink`，保留两个member Clip、Track归属、Timeline/source ranges、Asset/Stream引用、binding与metadata逐值不变。它不复制、提取或删除音频。
4. unlink必须经当前Project级editing owner形成一次原子Project mutation/history entry；Undo恢复同一exact link identity，Redo再次只删除link。失败、取消、stale、成员缺失、lock或Project冲突时Project/history/cursor/dirty/revision全部不变。
5. Core/Editing不计算可听结果；Program负责证明unlink前后audio contributions逐值相同。Preview/Export不得借Core link query重建节目选择。
6. v0.4 serialization只通过`timeline.av_clip_links`是否包含该关系保存unlink结果；不增加`linked`布尔、audio role、Program DTO、mixer或migration字段。

当前代码已实现该能力：`movix.core.TimelineEditor.unlink_av_clips(link_id)`只删除exact `AVClipLink`；`movix.editing.UnlinkAVClipsEdit(clip_id)`把它接入唯一`ProjectEditRequest`/history事务，目标未linked、pair不完整、成员Track locked或Project版本stale时typed拒绝而不产生空entry；`movix.app.CommandId.EDIT_UNLINK`（`"edit.unlink"`）经唯一`WorkspaceCommandRouter`从当前primary解析完整pair，正式Qt入口为Product > Edit的`Unlink Audio and Video`。精确公共名称以package `__all__`为oracle。
