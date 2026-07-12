"""Public API for Timeline Core v0.1."""

from ._project_json import PROJECT_JSON_SCHEMA
from ._types import EntityId, JSONValue, Metadata, SecondsValue
from .editor import SplitResult, TimelineEditor
from .enums import ConformPolicy, StreamKind, TrackKind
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
    Asset,
    AssetStream,
    AudioStream,
    MediaClip,
    Project,
    TextClip,
    Timeline,
    TimelineItem,
    Track,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange

__all__ = [
    "Asset",
    "AssetStream",
    "AudioStream",
    "ConformPolicy",
    "CoreError",
    "EntityId",
    "ErrorCode",
    "FrameRate",
    "JSONValue",
    "MediaClip",
    "Metadata",
    "Project",
    "PROJECT_JSON_SCHEMA",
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
    "VideoStream",
    "VideoTimeResolution",
    "resolve_video_at",
]
