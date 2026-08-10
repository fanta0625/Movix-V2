"""Public API for the native Movix Project model."""

from ._project_json_v03 import (
    PROJECT_JSON_LEGACY_SCHEMAS,
    PROJECT_JSON_SCHEMA,
    PROJECT_JSON_SUPPORTED_SCHEMAS,
    ProjectFormatError,
    ProjectFormatErrorCode,
)
from ._project_migration import (
    ProjectMigrationError,
    ProjectMigrationErrorCode,
    ProjectMigrationIntent,
    ProjectMigrationKind,
    ProjectMigrationMode,
    ProjectMigrationResult,
    migrate_legacy_project,
)
from ._project_semantic_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from ._sequence_program import ProgramCanvas, ProgramSettings, Sequence
from ._target_project import Project
from ._target_timeline import Timeline, TimelineEditor
from ._types import EntityId, JSONValue, Metadata, SecondsValue
from .editor import (
    LinkedAVClips,
    LinkedAVSplitIds,
    LinkedAVSplitResult,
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
    resolve_video_at,
)
from ._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
)
from ._media_locator_codec import (
    MediaLocatorCodecError,
    ProjectDocumentContext,
    decode_legacy_media_locator,
)
from ._media_target import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    OpaqueLegacyMediaTarget,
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
    "CoreError",
    "EntityId",
    "ErrorCode",
    "FrameRate",
    "JSONValue",
    "LinkedAVClips",
    "LinkedAVSplitIds",
    "LinkedAVSplitResult",
    "LocalSemanticMediaTarget",
    "MediaLocatorCodecError",
    "MediaPathFlavor",
    "MediaClip",
    "Metadata",
    "OpaqueLegacyMediaTarget",
    "PhysicalStreamSignature",
    "ProgramCanvas",
    "ProgramSettings",
    "Project",
    "ProjectDocumentContext",
    "ProjectFormatError",
    "ProjectFormatErrorCode",
    "PROJECT_JSON_LEGACY_SCHEMAS",
    "PROJECT_JSON_SCHEMA",
    "PROJECT_JSON_SUPPORTED_SCHEMAS",
    "ProjectMigrationError",
    "ProjectMigrationErrorCode",
    "ProjectMigrationIntent",
    "ProjectMigrationKind",
    "ProjectMigrationMode",
    "ProjectMigrationResult",
    "ProjectSemanticSnapshot",
    "ResolvedVideoContent",
    "ResolvedVideoGap",
    "ResolvedVideoLayer",
    "ResolvedVideoOutsideTimeline",
    "SecondsValue",
    "SemanticMediaTarget",
    "Sequence",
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
    "decode_legacy_media_locator",
    "ExpectedMediaBaseline",
    "migrate_legacy_project",
    "resolve_video_at",
]
