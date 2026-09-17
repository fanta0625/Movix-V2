"""Public API for the native Movix Project model."""

from ._project_document_fields import ProjectFormatError, ProjectFormatErrorCode
from ._project_json_v04 import (
    PROJECT_JSON_V04_SCHEMA as PROJECT_JSON_SCHEMA,
    target_project_from_v04_bytes,
    target_project_from_v04_dict,
    target_project_to_v04_bytes,
    target_project_to_v04_dict,
)
from ._project_semantic_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from ._sequence_marker import MarkerColor, SequenceMarker
from ._sequence_program import ProgramCanvas, ProgramSettings, Sequence
from ._target_project import Project
from ._target_timeline import Timeline, TimelineEditor
from ._types import EntityId, JSONValue, Metadata, SecondsValue
from .editor import (
    ClipMove,
    LinkedAVClips,
    LinkedAVSplitIds,
    LinkedAVSplitResult,
    RippleTrimLinkedAVResult,
    RippleTrimResult,
    RollTrimLinkedAVResult,
    RollTrimResult,
    SlideLinkedAVResult,
    SlideResult,
    SlipLinkedAVResult,
    SlipResult,
    SplitResult,
)
from .enums import ConformPolicy, StreamKind, TrackKind, VideoFrameRateMode
from .errors import CoreError, ErrorCode
from .media_time import (
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoLayer,
    ResolvedVideoOutsideTimeline,
    VideoTimeResolution,
    resolve_clip_video_sample,
    resolve_video_at,
)
from ._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
)
from ._media_locator_codec import (
    MediaLocatorCodecError,
    ProjectDocumentContext,
    decode_local_media_locator,
)
from ._media_target import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    SemanticMediaTarget,
)
from .models import (
    AVClipLink,
    Asset,
    AssetStream,
    AudioStream,
    ContainerStreamBinding,
    MediaClip,
    TextClip,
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
    "ClipMove",
    "CoreError",
    "EntityId",
    "ErrorCode",
    "FrameRate",
    "JSONValue",
    "LinkedAVClips",
    "LinkedAVSplitIds",
    "LinkedAVSplitResult",
    "LocalSemanticMediaTarget",
    "MarkerColor",
    "MediaLocatorCodecError",
    "MediaPathFlavor",
    "MediaClip",
    "Metadata",
    "PhysicalStreamSignature",
    "RippleTrimLinkedAVResult",
    "RippleTrimResult",
    "RollTrimLinkedAVResult",
    "RollTrimResult",
    "SlideLinkedAVResult",
    "SlideResult",
    "SlipLinkedAVResult",
    "SlipResult",
    "ProgramCanvas",
    "ProgramSettings",
    "Project",
    "ProjectDocumentContext",
    "ProjectFormatError",
    "ProjectFormatErrorCode",
    "PROJECT_JSON_SCHEMA",
    "ProjectSemanticSnapshot",
    "ResolvedVideoContent",
    "ResolvedVideoGap",
    "ResolvedVideoLayer",
    "ResolvedVideoOutsideTimeline",
    "SecondsValue",
    "SemanticMediaTarget",
    "Sequence",
    "SequenceMarker",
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
    "create_project_semantic_snapshot",
    "decode_local_media_locator",
    "ExpectedMediaBaseline",
    "resolve_clip_video_sample",
    "resolve_video_at",
    "target_project_from_v04_bytes",
    "target_project_from_v04_dict",
    "target_project_to_v04_bytes",
    "target_project_to_v04_dict",
]
