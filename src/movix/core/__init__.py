"""Public API for Timeline Core v0.2."""

from ._project_json import (
    PROJECT_JSON_LEGACY_SCHEMAS,
    PROJECT_JSON_SCHEMA,
    PROJECT_JSON_SUPPORTED_SCHEMAS,
)
from ._types import EntityId, JSONValue, Metadata, SecondsValue
from .editor import (
    LinkedAVClips,
    LinkedAVSplitIds,
    LinkedAVSplitResult,
    SplitResult,
    TimelineEditor,
)
from .enums import ConformPolicy, StreamKind, TrackKind, VideoFrameRateMode
from .errors import CoreError, ErrorCode
from .media_time import (
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoLayer,
    ResolvedVideoOutsideTimeline,
    VideoTimeResolution,
    resolve_video_at,
)
from .models import (
    AVClipLink,
    Asset,
    AssetStream,
    AudioStream,
    ContainerStreamBinding,
    MediaClip,
    Project,
    TextClip,
    Timeline,
    TimelineItem,
    Track,
    VideoDisplayTransform,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange

__all__ = [
    "AVClipLink",
    "Asset",
    "AssetStream",
    "AudioStream",
    "ConformPolicy",
    "ContainerStreamBinding",
    "CoreError",
    "EntityId",
    "ErrorCode",
    "FrameRate",
    "JSONValue",
    "LinkedAVClips",
    "LinkedAVSplitIds",
    "LinkedAVSplitResult",
    "MediaClip",
    "Metadata",
    "Project",
    "PROJECT_JSON_LEGACY_SCHEMAS",
    "PROJECT_JSON_SCHEMA",
    "PROJECT_JSON_SUPPORTED_SCHEMAS",
    "ResolvedVideoContent",
    "ResolvedVideoGap",
    "ResolvedVideoLayer",
    "ResolvedVideoOutsideTimeline",
    "SecondsValue",
    "SplitResult",
    "StreamKind",
    "TextClip",
    "Time",
    "Timeline",
    "TimelineEditor",
    "TimelineItem",
    "TimeRange",
    "Track",
    "TrackKind",
    "VideoDisplayTransform",
    "VideoFrameRateMode",
    "VideoStream",
    "VideoTimeResolution",
    "resolve_video_at",
]
