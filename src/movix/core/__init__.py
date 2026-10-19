"""Public API for the native Movix Project model.

The sole production model is the composite
``Timeline -> Track -> Clip -> Element`` aggregate. ``Project``, ``Sequence``,
``Timeline``, ``Track``, ``Clip`` and the Element types below are the only
public graph types; there is no second v0.4 model, reader, writer or alias.
"""

from ._audio_mix import (
    AUDIO_LEVEL_MAX_DB,
    AUDIO_LEVEL_MIN_DB,
    AudioElementMix,
)
from ._animation import (
    AnimatableParameter,
    ClipAnimation,
    Keyframe,
    KeyframeInterpolation,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
    evaluate_track_value,
    interpolation_progress,
)
from ._clip import (
    CLIP_TRANSFORM_POSITION_LIMIT,
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    AudioElement,
    Clip,
    ClipAnimation,
    ClipCompositing,
    ClipElement,
    ClipTransform,
    MediaElement,
    SubtitleElement,
    VideoElement,
    absolute_element_range,
    validate_clip_media_bindings,
)
from ._detach import (
    DetachResult,
    OriginalIdOwner,
    detach_clip_elements,
)
from ._effects import (
    CLIP_EFFECT_BLUR_RADIUS_MAX,
    BlurEffectParams,
    ClipEffect,
    CropEffectParams,
    EffectMask,
    EffectParams,
    SharpenEffectParams,
    default_effect_params,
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
from ._local_file_observation import LocalFileObservation, LocalFileType
from ._placement import PlacementComponent, assemble_clip
from ._project import Project, Sequence
from ._project_codec import PROJECT_JSON_V09_SCHEMA as PROJECT_JSON_SCHEMA
from ._project_document_fields import ProjectFormatError, ProjectFormatErrorCode
from ._project_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from ._sampling import (
    ResolvedElementSample,
    resolve_element_audio_sample,
    resolve_element_video_sample,
)
from ._sequence_marker import MarkerColor, SequenceMarker
from ._sequence_program import ProgramCanvas, ProgramSettings
from ._timeline import Timeline, Track
from ._transition import (
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionIssue,
    TransitionKind,
    timeline_transition_issues,
    transition_program_range,
    transition_required_handles,
    validate_timeline_transitions,
)
from ._timeline_editor import (
    DetachPlacement,
    DetachTrackResult,
    TimelineEditor,
    crossing_insert_track_ids,
    participating_track_ids,
)
from ._types import EntityId, JSONValue, Metadata, SecondsValue
from .enums import (
    ClipBlendMode,
    ClipEffectKind,
    ConformPolicy,
    EffectMaskShape,
    ElementKind,
    StreamKind,
    TrackKind,
    VideoFrameRateMode,
)
from .errors import CoreError, ErrorCode
from .models import (
    Asset,
    AssetStream,
    AudioStream,
    ContainerStreamBinding,
    VideoDisplayTransform,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange

__all__ = [
    "AUDIO_LEVEL_MIN_DB",
    "AUDIO_LEVEL_MAX_DB",
    "AudioElementMix",
    "AnimatableParameter",
    "CLIP_EFFECT_BLUR_RADIUS_MAX",
    "CLIP_TRANSFORM_POSITION_LIMIT",
    "CLIP_TRANSFORM_SCALE_MAX",
    "CLIP_TRANSFORM_SCALE_MIN",
    "Asset",
    "AssetStream",
    "AudioElement",
    "AudioStream",
    "BlurEffectParams",
    "Clip",
    "ClipAnimation",
    "ClipBlendMode",
    "ClipCompositing",
    "Keyframe",
    "KeyframeInterpolation",
    "ParameterTrack",
    "PositionKeyframe",
    "PositionValue",
    "ScalarKeyframe",
    "evaluate_track_value",
    "interpolation_progress",
    "ClipEffect",
    "ClipEffectKind",
    "ClipElement",
    "ClipTransform",
    "ConformPolicy",
    "ContainerStreamBinding",
    "CoreError",
    "DetachPlacement",
    "DetachResult",
    "CropEffectParams",
    "DetachTrackResult",
    "EffectMask",
    "EffectMaskShape",
    "EffectParams",
    "ElementKind",
    "EntityId",
    "ErrorCode",
    "ExpectedMediaBaseline",
    "FrameRate",
    "JSONValue",
    "LocalFileObservation",
    "LocalFileType",
    "LocalSemanticMediaTarget",
    "MarkerColor",
    "MediaElement",
    "MediaLocatorCodecError",
    "MediaPathFlavor",
    "Metadata",
    "OriginalIdOwner",
    "PROJECT_JSON_SCHEMA",
    "PhysicalStreamSignature",
    "PlacementComponent",
    "ProgramCanvas",
    "ProgramSettings",
    "Project",
    "ProjectDocumentContext",
    "ProjectFormatError",
    "ProjectFormatErrorCode",
    "ProjectSemanticSnapshot",
    "ResolvedElementSample",
    "SecondsValue",
    "SemanticMediaTarget",
    "SharpenEffectParams",
    "Sequence",
    "SequenceMarker",
    "StreamKind",
    "SubtitleElement",
    "Time",
    "TimeRange",
    "Timeline",
    "TimelineEditor",
    "Track",
    "Transition",
    "TransitionAlignment",
    "TransitionColor",
    "TransitionIssue",
    "TransitionKind",
    "TrackKind",
    "VideoDisplayTransform",
    "VideoElement",
    "VideoFrameRateMode",
    "VideoStream",
    "absolute_element_range",
    "assemble_clip",
    "create_project_semantic_snapshot",
    "crossing_insert_track_ids",
    "decode_local_media_locator",
    "default_effect_params",
    "detach_clip_elements",
    "participating_track_ids",
    "resolve_element_audio_sample",
    "resolve_element_video_sample",
    "timeline_transition_issues",
    "transition_program_range",
    "transition_required_handles",
    "validate_clip_media_bindings",
    "validate_timeline_transitions",
]
