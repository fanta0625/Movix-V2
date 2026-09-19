from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypeAlias
from uuid import uuid4

from movix.core import (
    AVClipLink,
    Asset,
    AssetStream,
    AudioStream,
    ClipMove,
    ConformPolicy,
    CoreError,
    EntityId,
    ErrorCode,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MarkerColor,
    SequenceMarker,
    Time,
    TimeRange,
    TimelineItem,
    TrackKind,
    VideoStream,
)
from movix.core._sequence_program import ProgramSettings
from movix.core._target_project import _TargetProject
from movix.core._target_timeline import _TargetTimeline

from ._project_history import (
    ProgramSettingsChange,
    AssetCollectionChange,
    ProjectChange,
    ProjectChangeSet,
    ProjectMutationTransaction,
    SequenceMarkerCollectionChange,
    SequenceMainTrackChange,
    TimelineGraphChange,
    TimelineGraphParticipantState,
    TimelineTrackOrderChange,
    TimelineTrackStructureChange,
)
from ._project_candidate import clone_target_project
from ._snapshots import (
    AVClipLinkSnapshot,
    ClipSnapshot,
    PlacedClipSnapshot,
    TrackSnapshot,
)
from .project_history import ProjectMutationOrigin
from .project_session import ProjectEditVersion


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string EntityId")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _require_time(value: object, *, field_name: str) -> Time:
    if not isinstance(value, Time):
        raise TypeError(f"{field_name} must be a Time")
    return value


@dataclass(frozen=True, slots=True)
class MoveClipEdit:
    clip_id: EntityId
    new_start: Time
    target_track_id: EntityId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "new_start",
            _require_time(self.new_start, field_name="new_start"),
        )
        if self.target_track_id is not None:
            object.__setattr__(
                self,
                "target_track_id",
                _require_entity_id(
                    self.target_track_id,
                    field_name="target_track_id",
                ),
            )


@dataclass(frozen=True, slots=True)
class MoveClipsEdit:
    """One atomic Timeline placement change for a complete selection."""

    moves: tuple[MoveClipEdit, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.moves, tuple):
            raise TypeError("moves must be a tuple")
        if not self.moves:
            raise ValueError("moves must be non-empty")
        if any(not isinstance(move, MoveClipEdit) for move in self.moves):
            raise TypeError("moves must contain only MoveClipEdit values")
        clip_ids = tuple(move.clip_id for move in self.moves)
        if len(set(clip_ids)) != len(clip_ids):
            raise ValueError("moves must not repeat a Clip ID")


@dataclass(frozen=True, slots=True)
class TrimClipStartEdit:
    clip_id: EntityId
    new_start: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "new_start",
            _require_time(self.new_start, field_name="new_start"),
        )


@dataclass(frozen=True, slots=True)
class TrimClipEndEdit:
    clip_id: EntityId
    new_end: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "new_end",
            _require_time(self.new_end, field_name="new_end"),
        )


@dataclass(frozen=True, slots=True)
class RippleTrimClipStartEdit:
    """Trim a single Clip's start and ripple subsequent Clips on sync-locked tracks."""

    clip_id: EntityId
    new_start: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "new_start",
            _require_time(self.new_start, field_name="new_start"),
        )


@dataclass(frozen=True, slots=True)
class RippleTrimClipEndEdit:
    """Trim a single Clip's end and ripple subsequent Clips on sync-locked tracks."""

    clip_id: EntityId
    new_end: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "new_end",
            _require_time(self.new_end, field_name="new_end"),
        )


@dataclass(frozen=True, slots=True)
class RollTrimEdit:
    """Adjust the shared cut point between two adjacent Clips (or linked A/V pairs).

    *delta* is the change to the left Clip's end: positive extends left / trims right,
    negative trims left / extends right.  No other Clips are moved.
    """

    clip_id: EntityId  # primary (left) Clip or Video Clip of left linked pair
    delta: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "delta",
            _require_time(self.delta, field_name="delta"),
        )


@dataclass(frozen=True, slots=True)
class SlipClipEdit:
    """Shift one Clip's source window without moving it in the Program.

    *delta* moves the source in/out points by the same exact amount; the
    Timeline range, duration, link and Track stay unchanged.
    """

    clip_id: EntityId
    delta: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "delta",
            _require_time(self.delta, field_name="delta"),
        )


@dataclass(frozen=True, slots=True)
class SlideClipEdit:
    """Move one Clip in the Program and adjust both adjacent Clips.

    *delta* is the change to the card's Timeline start.  The adjacent left and
    right Clips absorb the movement at the shared seams so the total Program
    duration is unchanged; a missing neighbour rejects the whole edit.
    """

    clip_id: EntityId
    delta: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(
            self,
            "delta",
            _require_time(self.delta, field_name="delta"),
        )


@dataclass(frozen=True, slots=True)
class DeleteClipEdit:
    clip_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )


@dataclass(frozen=True, slots=True)
class SplitClipEdit:
    clip_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))


@dataclass(frozen=True, slots=True)
class UnlinkAVClipsEdit:
    """Remove the AVClipLink that the referenced member Clip currently owns.

    The edit keeps both member Clips, their Tracks, time ranges, source
    mappings and media references byte-for-byte and only deletes the exact
    existing link. A Clip that is not linked is rejected instead of becoming
    a silent no-op.
    """

    clip_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )


@dataclass(frozen=True, slots=True)
class ReplaceProgramSettingsEdit:
    program_settings: ProgramSettings

    def __post_init__(self) -> None:
        if not isinstance(self.program_settings, ProgramSettings):
            raise TypeError("program_settings must be a ProgramSettings")


@dataclass(frozen=True, slots=True)
class ImportMediaAssetsEdit:
    assets: tuple[Asset, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.assets, tuple) or not self.assets:
            raise TypeError("assets must be a non-empty tuple")
        if any(type(asset) is not Asset for asset in self.assets):
            raise TypeError("assets must contain exact Asset values")
        asset_ids = tuple(asset.id for asset in self.assets)
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("assets must contain unique Asset IDs")


@dataclass(frozen=True, slots=True)
class RemoveMediaAssetEdit:
    """Remove one unreferenced Asset from the Project collection.

    The Core owner still enforces the reference invariant: any Asset that a
    ``MediaClip`` references is rejected with ``ENTITY_IN_USE`` instead of
    cascading into Clip, link, Track or Sequence mutations. The edit only
    changes the ordered Asset collection, so undo restores the exact Asset
    value and its original position.
    """

    asset_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )


@dataclass(frozen=True, slots=True)
class RelinkMediaAssetEdit:
    """Change one Asset's semantic location while preserving its identity."""

    asset_id: EntityId
    semantic_media_target: LocalSemanticMediaTarget

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(
            self.semantic_media_target,
            LocalSemanticMediaTarget,
        ):
            raise TypeError(
                "semantic_media_target must be a LocalSemanticMediaTarget"
            )


@dataclass(frozen=True, slots=True)
class ReplaceMediaAssetEdit:
    """Replace one Asset's content while preserving stream identities."""

    asset_id: EntityId
    semantic_media_target: LocalSemanticMediaTarget
    streams: tuple[AssetStream, ...]
    expected_media_baseline: ExpectedMediaBaseline

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(
            self.semantic_media_target,
            LocalSemanticMediaTarget,
        ):
            raise TypeError(
                "semantic_media_target must be a LocalSemanticMediaTarget"
            )
        if not isinstance(self.streams, tuple) or not self.streams:
            raise TypeError("streams must be a non-empty tuple")
        if any(
            not isinstance(stream, (VideoStream, AudioStream))
            for stream in self.streams
        ):
            raise TypeError("streams must contain AssetStream values")
        stream_ids = tuple(stream.id for stream in self.streams)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("streams must contain unique stream IDs")
        if not isinstance(self.expected_media_baseline, ExpectedMediaBaseline):
            raise TypeError(
                "expected_media_baseline must be an ExpectedMediaBaseline"
            )


@dataclass(frozen=True, slots=True)
class ReselectMediaStreamsEdit:
    """Change explicit physical bindings and confirmed stream selection."""

    asset_id: EntityId
    streams: tuple[AssetStream, ...]
    confirmed_stream_ids: tuple[EntityId, ...]
    expected_media_baseline: ExpectedMediaBaseline | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(self.streams, tuple) or not self.streams:
            raise TypeError("streams must be a non-empty tuple")
        if any(
            not isinstance(stream, (VideoStream, AudioStream))
            for stream in self.streams
        ):
            raise TypeError("streams must contain AssetStream values")
        stream_ids = tuple(stream.id for stream in self.streams)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("streams must contain unique stream IDs")
        confirmed = tuple(self.confirmed_stream_ids)
        if not confirmed or any(not isinstance(value, str) for value in confirmed):
            raise TypeError(
                "confirmed_stream_ids must contain at least one string"
            )
        if len(confirmed) != len(set(confirmed)):
            raise ValueError("confirmed_stream_ids must be unique")
        if not set(confirmed).issubset(set(stream_ids)):
            raise ValueError(
                "confirmed_stream_ids must refer to streams in the edit"
            )
        object.__setattr__(self, "confirmed_stream_ids", confirmed)
        if self.expected_media_baseline is not None and not isinstance(
            self.expected_media_baseline,
            ExpectedMediaBaseline,
        ):
            raise TypeError(
                "expected_media_baseline must be an ExpectedMediaBaseline or None"
            )


@dataclass(frozen=True, slots=True)
class RenameTrackEdit:
    track_id: EntityId
    new_name: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.new_name, str):
            raise TypeError("new_name must be a string")


@dataclass(frozen=True, slots=True)
class ReorderTrackEdit:
    track_id: EntityId
    target_ordinal: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if (
            isinstance(self.target_ordinal, bool)
            or not isinstance(self.target_ordinal, int)
            or self.target_ordinal < 0
        ):
            raise ValueError(
                "target_ordinal must be a non-bool non-negative integer"
            )


@dataclass(frozen=True, slots=True)
class AddTrackEdit:
    kind: TrackKind
    name: str
    track_id: EntityId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if self.kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
            raise ValueError("kind must be VIDEO or AUDIO")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not self.name.strip():
            raise ValueError("name must be non-empty")
        if self.track_id is not None:
            object.__setattr__(
                self,
                "track_id",
                _require_entity_id(self.track_id, field_name="track_id"),
            )


@dataclass(frozen=True, slots=True)
class RemoveTrackEdit:
    track_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )


@dataclass(frozen=True, slots=True)
class SetTrackLockEdit:
    track_id: EntityId
    locked: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.locked, bool):
            raise TypeError("locked must be a bool")


@dataclass(frozen=True, slots=True)
class SetTrackSyncLockEdit:
    track_id: EntityId
    sync_locked: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.sync_locked, bool):
            raise TypeError("sync_locked must be a bool")


@dataclass(frozen=True, slots=True)
class SetClipMuteEdit:
    """One persistent Clip-level audio mute change.

    The target must be a MediaClip on an Audio Track; a linked clip is
    addressed by its own exact ID, so the caller resolves the audio member.
    """

    clip_id: EntityId
    muted: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "clip_id",
            _require_entity_id(self.clip_id, field_name="clip_id"),
        )
        if not isinstance(self.muted, bool):
            raise TypeError("muted must be a bool")


@dataclass(frozen=True, slots=True)
class SetTrackMuteEdit:
    track_id: EntityId
    muted: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.muted, bool):
            raise TypeError("muted must be a bool")


@dataclass(frozen=True, slots=True)
class SetTrackSoloEdit:
    track_id: EntityId
    soloed: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.soloed, bool):
            raise TypeError("soloed must be a bool")


@dataclass(frozen=True, slots=True)
class AddSequenceMarkerEdit:
    """Create one Sequence-owned point marker."""

    time: Time
    name: str
    color: MarkerColor = MarkerColor.DEFAULT
    marker_id: EntityId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "time",
            _require_time(self.time, field_name="time"),
        )
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a visible non-empty string")
        if not isinstance(self.color, MarkerColor):
            raise TypeError("color must be a MarkerColor")
        if self.marker_id is not None:
            object.__setattr__(
                self,
                "marker_id",
                _require_entity_id(self.marker_id, field_name="marker_id"),
            )


@dataclass(frozen=True, slots=True)
class MoveSequenceMarkerEdit:
    marker_id: EntityId
    new_time: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )
        object.__setattr__(
            self,
            "new_time",
            _require_time(self.new_time, field_name="new_time"),
        )


@dataclass(frozen=True, slots=True)
class RenameSequenceMarkerEdit:
    marker_id: EntityId
    new_name: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )
        if not isinstance(self.new_name, str) or not self.new_name.strip():
            raise ValueError("new_name must be a visible non-empty string")


@dataclass(frozen=True, slots=True)
class RecolorSequenceMarkerEdit:
    marker_id: EntityId
    new_color: MarkerColor

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )
        if not isinstance(self.new_color, MarkerColor):
            raise TypeError("new_color must be a MarkerColor")


@dataclass(frozen=True, slots=True)
class DeleteSequenceMarkerEdit:
    marker_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )


@dataclass(frozen=True, slots=True)
class SetMainVideoTrackEdit:
    """Set, change or clear the Sequence-owned main video Track identity.

    ``track_id`` is either an existing ``VIDEO`` Track in the owned Timeline or
    ``None`` to clear the identity. It never moves, removes or reorders Clips
    or Tracks; Core re-checks the kind and identity before publishing.
    """

    track_id: EntityId | None

    def __post_init__(self) -> None:
        if self.track_id is not None:
            object.__setattr__(
                self,
                "track_id",
                _require_entity_id(self.track_id, field_name="track_id"),
            )


def _apply_main_track_operation(
    candidate: _TargetProject,
    operation: SetMainVideoTrackEdit,
) -> None:
    candidate._replace_main_video_track(operation.track_id)


def _is_main_track_operation(operation: object) -> bool:
    return isinstance(operation, SetMainVideoTrackEdit)


def _apply_marker_operation(
    candidate: _TargetProject,
    operation: AddSequenceMarkerEdit
    | MoveSequenceMarkerEdit
    | RenameSequenceMarkerEdit
    | RecolorSequenceMarkerEdit
    | DeleteSequenceMarkerEdit,
) -> None:
    markers = candidate.sequence.markers
    if isinstance(operation, AddSequenceMarkerEdit):
        marker_id = (
            f"marker-{uuid4().hex}"
            if operation.marker_id is None
            else operation.marker_id
        )
        if any(marker.id == marker_id for marker in markers):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Sequence marker ID already exists",
                entity_id=marker_id,
                path=f"sequence.markers.{marker_id}",
            )
        candidate._replace_sequence_markers(
            (
                *markers,
                SequenceMarker(
                    id=marker_id,
                    time=operation.time,
                    name=operation.name,
                    color=operation.color,
                ),
            )
        )
        return

    index = next(
        (i for i, marker in enumerate(markers) if marker.id == operation.marker_id),
        None,
    )
    if index is None:
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Sequence marker was not found",
            entity_id=operation.marker_id,
            path=f"sequence.markers.{operation.marker_id}",
            details={"entity_type": "sequence_marker"},
        )

    if isinstance(operation, DeleteSequenceMarkerEdit):
        candidate._replace_sequence_markers(
            markers[:index] + markers[index + 1 :]
        )
        return

    current = markers[index]
    if isinstance(operation, MoveSequenceMarkerEdit):
        replacement = SequenceMarker(
            id=current.id,
            time=operation.new_time,
            name=current.name,
            color=current.color,
        )
    elif isinstance(operation, RenameSequenceMarkerEdit):
        replacement = SequenceMarker(
            id=current.id,
            time=current.time,
            name=operation.new_name,
            color=current.color,
        )
    elif isinstance(operation, RecolorSequenceMarkerEdit):
        replacement = SequenceMarker(
            id=current.id,
            time=current.time,
            name=current.name,
            color=operation.new_color,
        )
    else:
        raise AssertionError("closed marker operation union was not exhausted")

    candidate._replace_sequence_markers(
        markers[:index] + (replacement,) + markers[index + 1 :]
    )


def _is_marker_operation(operation: object) -> bool:
    return isinstance(
        operation,
        (
            AddSequenceMarkerEdit,
            MoveSequenceMarkerEdit,
            RenameSequenceMarkerEdit,
            RecolorSequenceMarkerEdit,
            DeleteSequenceMarkerEdit,
        ),
    )


@dataclass(frozen=True, slots=True)
class AppendClipsEdit:
    asset_id: EntityId
    source_range: TimeRange
    video_track_id: EntityId | None = None
    video_stream_id: EntityId | None = None
    audio_track_id: EntityId | None = None
    audio_stream_id: EntityId | None = None
    video_clip_id: EntityId | None = None
    audio_clip_id: EntityId | None = None
    link_id: EntityId | None = None
    video_name: str = ""
    audio_name: str = ""
    video_conform: ConformPolicy = ConformPolicy.NONE

    def __post_init__(self) -> None:
        _validate_placement_fields(self, operation_name="AppendClipsEdit")


@dataclass(frozen=True, slots=True)
class PlaceClipsEdit:
    """Add confirmed media at one explicit, user-chosen Timeline position.

    Direct-manipulation placement (Media Panel drag onto a visible lane) adds
    content in the legal blank interval at the exact pointer time. It never
    moves or overwrites existing content; any participating-track collision,
    lock, or incompatible target rejects the whole atomic placement.
    """

    asset_id: EntityId
    source_range: TimeRange
    at: Time
    video_track_id: EntityId | None = None
    video_stream_id: EntityId | None = None
    audio_track_id: EntityId | None = None
    audio_stream_id: EntityId | None = None
    video_clip_id: EntityId | None = None
    audio_clip_id: EntityId | None = None
    link_id: EntityId | None = None
    video_name: str = ""
    audio_name: str = ""
    video_conform: ConformPolicy = ConformPolicy.NONE

    def __post_init__(self) -> None:
        _validate_placement_fields(self, operation_name="PlaceClipsEdit")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if self.at < Time.zero():
            raise ValueError("at must be non-negative")


def _validate_placement_fields(
    operation: AppendClipsEdit | PlaceClipsEdit,
    *,
    operation_name: str,
) -> None:
    """Validate the shared placement fields of Append and Place edits."""

    object.__setattr__(
        operation,
        "asset_id",
        _require_entity_id(operation.asset_id, field_name="asset_id"),
    )
    if not isinstance(operation.source_range, TimeRange):
        raise TypeError("source_range must be a TimeRange")
    if operation.source_range.start < Time.zero():
        raise ValueError("source_range start must be non-negative")
    if operation.source_range.duration <= Time.zero():
        raise ValueError("source_range duration must be positive")

    has_video = (
        operation.video_track_id is not None
        or operation.video_stream_id is not None
    )
    has_audio = (
        operation.audio_track_id is not None
        or operation.audio_stream_id is not None
    )
    if not has_video and not has_audio:
        raise ValueError(
            f"{operation_name} requires at least one video or audio component"
        )

    if (operation.video_track_id is None) != (operation.video_stream_id is None):
        raise ValueError(
            "video_track_id and video_stream_id must both be provided or both be None"
        )
    if (operation.audio_track_id is None) != (operation.audio_stream_id is None):
        raise ValueError(
            "audio_track_id and audio_stream_id must both be provided or both be None"
        )

    if operation.video_track_id is not None:
        object.__setattr__(
            operation,
            "video_track_id",
            _require_entity_id(
                operation.video_track_id, field_name="video_track_id"
            ),
        )
        object.__setattr__(
            operation,
            "video_stream_id",
            _require_entity_id(
                operation.video_stream_id, field_name="video_stream_id"
            ),
        )
    if operation.audio_track_id is not None:
        object.__setattr__(
            operation,
            "audio_track_id",
            _require_entity_id(
                operation.audio_track_id, field_name="audio_track_id"
            ),
        )
        object.__setattr__(
            operation,
            "audio_stream_id",
            _require_entity_id(
                operation.audio_stream_id, field_name="audio_stream_id"
            ),
        )

    if operation.video_clip_id is not None:
        object.__setattr__(
            operation,
            "video_clip_id",
            _require_entity_id(
                operation.video_clip_id, field_name="video_clip_id"
            ),
        )
    if operation.audio_clip_id is not None:
        object.__setattr__(
            operation,
            "audio_clip_id",
            _require_entity_id(
                operation.audio_clip_id, field_name="audio_clip_id"
            ),
        )
    if operation.video_clip_id is not None and operation.audio_clip_id is not None:
        if operation.video_clip_id == operation.audio_clip_id:
            raise ValueError("video_clip_id and audio_clip_id must be distinct")

    if operation.link_id is not None:
        object.__setattr__(
            operation,
            "link_id",
            _require_entity_id(operation.link_id, field_name="link_id"),
        )
    if not isinstance(operation.video_name, str):
        raise TypeError("video_name must be a string")
    if not isinstance(operation.audio_name, str):
        raise TypeError("audio_name must be a string")
    if not isinstance(operation.video_conform, ConformPolicy):
        raise TypeError("video_conform must be a ConformPolicy")


@dataclass(frozen=True, slots=True)
class InsertClipsEdit:
    asset_id: EntityId
    source_range: TimeRange
    record_time: Time
    video_track_id: EntityId | None = None
    video_stream_id: EntityId | None = None
    audio_track_id: EntityId | None = None
    audio_stream_id: EntityId | None = None
    video_clip_id: EntityId | None = None
    audio_clip_id: EntityId | None = None
    link_id: EntityId | None = None
    video_name: str = ""
    audio_name: str = ""
    video_conform: ConformPolicy = ConformPolicy.NONE
    sync_locked_track_ids: tuple[EntityId, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if self.source_range.start < Time.zero():
            raise ValueError("source_range start must be non-negative")
        if self.source_range.duration <= Time.zero():
            raise ValueError("source_range duration must be positive")
        if not isinstance(self.record_time, Time):
            raise TypeError("record_time must be a Time")
        if self.record_time < Time.zero():
            raise ValueError("record_time must be non-negative")

        has_video = self.video_track_id is not None or self.video_stream_id is not None
        has_audio = self.audio_track_id is not None or self.audio_stream_id is not None
        if not has_video and not has_audio:
            raise ValueError(
                "InsertClipsEdit requires at least one video or audio component"
            )

        if (self.video_track_id is None) != (self.video_stream_id is None):
            raise ValueError(
                "video_track_id and video_stream_id must both be provided or both be None"
            )
        if (self.audio_track_id is None) != (self.audio_stream_id is None):
            raise ValueError(
                "audio_track_id and audio_stream_id must both be provided or both be None"
            )

        if self.video_track_id is not None:
            object.__setattr__(
                self,
                "video_track_id",
                _require_entity_id(self.video_track_id, field_name="video_track_id"),
            )
            object.__setattr__(
                self,
                "video_stream_id",
                _require_entity_id(self.video_stream_id, field_name="video_stream_id"),
            )
        if self.audio_track_id is not None:
            object.__setattr__(
                self,
                "audio_track_id",
                _require_entity_id(self.audio_track_id, field_name="audio_track_id"),
            )
            object.__setattr__(
                self,
                "audio_stream_id",
                _require_entity_id(self.audio_stream_id, field_name="audio_stream_id"),
            )

        if self.video_clip_id is not None:
            object.__setattr__(
                self,
                "video_clip_id",
                _require_entity_id(self.video_clip_id, field_name="video_clip_id"),
            )
        if self.audio_clip_id is not None:
            object.__setattr__(
                self,
                "audio_clip_id",
                _require_entity_id(self.audio_clip_id, field_name="audio_clip_id"),
            )
        if self.video_clip_id is not None and self.audio_clip_id is not None:
            if self.video_clip_id == self.audio_clip_id:
                raise ValueError("video_clip_id and audio_clip_id must be distinct")

        if self.link_id is not None:
            object.__setattr__(
                self,
                "link_id",
                _require_entity_id(self.link_id, field_name="link_id"),
            )
        if not isinstance(self.video_name, str):
            raise TypeError("video_name must be a string")
        if not isinstance(self.audio_name, str):
            raise TypeError("audio_name must be a string")
        if not isinstance(self.video_conform, ConformPolicy):
            raise TypeError("video_conform must be a ConformPolicy")
        if self.sync_locked_track_ids is not None:
            resolved_sync_locked: list[EntityId] = []
            for tid in self.sync_locked_track_ids:
                resolved_sync_locked.append(
                    _require_entity_id(tid, field_name="sync_locked_track_ids")
                )
            object.__setattr__(
                self, "sync_locked_track_ids", tuple(resolved_sync_locked)
            )


@dataclass(frozen=True, slots=True)
class OverwriteClipsEdit:
    """One atomic overwrite of patched target Tracks at one record time.

    The source range replaces every target-track item intersecting
    ``[record_time, record_time + source_range.duration)``. Content after the
    range is never moved. Linked A/V members participate atomically.
    """

    asset_id: EntityId
    source_range: TimeRange
    record_time: Time
    video_track_id: EntityId | None = None
    video_stream_id: EntityId | None = None
    audio_track_id: EntityId | None = None
    audio_stream_id: EntityId | None = None
    video_clip_id: EntityId | None = None
    audio_clip_id: EntityId | None = None
    link_id: EntityId | None = None
    video_name: str = ""
    audio_name: str = ""
    video_conform: ConformPolicy = ConformPolicy.NONE

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if self.source_range.start < Time.zero():
            raise ValueError("source_range start must be non-negative")
        if self.source_range.duration <= Time.zero():
            raise ValueError("source_range duration must be positive")
        if not isinstance(self.record_time, Time):
            raise TypeError("record_time must be a Time")
        if self.record_time < Time.zero():
            raise ValueError("record_time must be non-negative")

        has_video = self.video_track_id is not None or self.video_stream_id is not None
        has_audio = self.audio_track_id is not None or self.audio_stream_id is not None
        if not has_video and not has_audio:
            raise ValueError(
                "OverwriteClipsEdit requires at least one video or audio component"
            )

        if (self.video_track_id is None) != (self.video_stream_id is None):
            raise ValueError(
                "video_track_id and video_stream_id must both be provided or both be None"
            )
        if (self.audio_track_id is None) != (self.audio_stream_id is None):
            raise ValueError(
                "audio_track_id and audio_stream_id must both be provided or both be None"
            )

        if self.video_track_id is not None:
            object.__setattr__(
                self,
                "video_track_id",
                _require_entity_id(self.video_track_id, field_name="video_track_id"),
            )
            object.__setattr__(
                self,
                "video_stream_id",
                _require_entity_id(self.video_stream_id, field_name="video_stream_id"),
            )
        if self.audio_track_id is not None:
            object.__setattr__(
                self,
                "audio_track_id",
                _require_entity_id(self.audio_track_id, field_name="audio_track_id"),
            )
            object.__setattr__(
                self,
                "audio_stream_id",
                _require_entity_id(self.audio_stream_id, field_name="audio_stream_id"),
            )

        if self.video_clip_id is not None:
            object.__setattr__(
                self,
                "video_clip_id",
                _require_entity_id(self.video_clip_id, field_name="video_clip_id"),
            )
        if self.audio_clip_id is not None:
            object.__setattr__(
                self,
                "audio_clip_id",
                _require_entity_id(self.audio_clip_id, field_name="audio_clip_id"),
            )
        if self.video_clip_id is not None and self.audio_clip_id is not None:
            if self.video_clip_id == self.audio_clip_id:
                raise ValueError("video_clip_id and audio_clip_id must be distinct")

        if self.link_id is not None:
            object.__setattr__(
                self,
                "link_id",
                _require_entity_id(self.link_id, field_name="link_id"),
            )
        if not isinstance(self.video_name, str):
            raise TypeError("video_name must be a string")
        if not isinstance(self.audio_name, str):
            raise TypeError("audio_name must be a string")
        if not isinstance(self.video_conform, ConformPolicy):
            raise TypeError("video_conform must be a ConformPolicy")


ProjectEditOperation: TypeAlias = (
    MoveClipEdit
    | MoveClipsEdit
    | TrimClipStartEdit
    | TrimClipEndEdit
    | RippleTrimClipStartEdit
    | RippleTrimClipEndEdit
    | RollTrimEdit
    | SlipClipEdit
    | SlideClipEdit
    | DeleteClipEdit
    | SplitClipEdit
    | UnlinkAVClipsEdit
    | ReplaceProgramSettingsEdit
    | ImportMediaAssetsEdit
    | RemoveMediaAssetEdit
    | RelinkMediaAssetEdit
    | ReplaceMediaAssetEdit
    | ReselectMediaStreamsEdit
    | RenameTrackEdit
    | ReorderTrackEdit
    | AddTrackEdit
    | RemoveTrackEdit
    | SetTrackLockEdit
    | SetTrackSyncLockEdit
    | SetClipMuteEdit
    | SetTrackMuteEdit
    | SetTrackSoloEdit
    | AppendClipsEdit
    | PlaceClipsEdit
    | InsertClipsEdit
    | OverwriteClipsEdit
    | AddSequenceMarkerEdit
    | MoveSequenceMarkerEdit
    | RenameSequenceMarkerEdit
    | RecolorSequenceMarkerEdit
    | DeleteSequenceMarkerEdit
    | SetMainVideoTrackEdit
)


_OPERATION_TYPES = (
    MoveClipEdit,
    MoveClipsEdit,
    TrimClipStartEdit,
    TrimClipEndEdit,
    RippleTrimClipStartEdit,
    RippleTrimClipEndEdit,
    RollTrimEdit,
    SlipClipEdit,
    SlideClipEdit,
    DeleteClipEdit,
    SplitClipEdit,
    UnlinkAVClipsEdit,
    ReplaceProgramSettingsEdit,
    ImportMediaAssetsEdit,
    RemoveMediaAssetEdit,
    RelinkMediaAssetEdit,
    ReplaceMediaAssetEdit,
    ReselectMediaStreamsEdit,
    RenameTrackEdit,
    ReorderTrackEdit,
    AddTrackEdit,
    RemoveTrackEdit,
    SetTrackLockEdit,
    SetTrackSyncLockEdit,
    SetClipMuteEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    AppendClipsEdit,
    PlaceClipsEdit,
    InsertClipsEdit,
    OverwriteClipsEdit,
    AddSequenceMarkerEdit,
    MoveSequenceMarkerEdit,
    RenameSequenceMarkerEdit,
    RecolorSequenceMarkerEdit,
    DeleteSequenceMarkerEdit,
    SetMainVideoTrackEdit,
)


@dataclass(frozen=True, slots=True)
class ProjectEditRequest:
    expected: ProjectEditVersion
    operations: tuple[ProjectEditOperation, ...]
    name: str
    impact_summary: tuple[str, ...] = ()
    origin: ProjectMutationOrigin = ProjectMutationOrigin.MANUAL
    transaction_id: EntityId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.operations, tuple):
            raise TypeError("operations must be a tuple")
        if not self.operations:
            raise ValueError("operations must be non-empty")
        if any(not isinstance(operation, _OPERATION_TYPES) for operation in self.operations):
            raise TypeError("operations must contain only ProjectEditOperation values")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not self.name.strip():
            raise ValueError("name must be non-empty after stripping whitespace")
        if not isinstance(self.impact_summary, tuple):
            raise TypeError("impact_summary must be a tuple")
        if any(not isinstance(item, str) for item in self.impact_summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")
        if self.transaction_id is not None:
            object.__setattr__(
                self,
                "transaction_id",
                _require_entity_id(self.transaction_id, field_name="transaction_id"),
            )


def _new_transaction_id() -> EntityId:
    return f"transaction-{uuid4().hex}"


def _add_track_placement_prefix(
    operations: tuple[ProjectEditOperation, ...],
) -> tuple[AddTrackEdit, ...] | None:
    """Return the leading ``AddTrackEdit`` ops of one composite placement.

    ``TE-REQ-052A`` empty-Timeline direct placement and ``TE-REQ-126`` linked
    A/V companion creation must create the required Tracks and place the Clips
    in one transaction. The generic request rule keeps Track structure edits
    alone, so this narrows the accepted composite to ``AddTrackEdit*`` followed
    by exactly one placement operation (``PlaceClipsEdit`` or
    ``InsertClipsEdit``); the builder then emits both a Track-structure change
    and a graph change in one entry. Timeline Clip Move also accepts one or
    more explicit AddTrack operations followed by one MoveClips that targets
    every new Track; its graph change can then be followed by emptied-source
    Track cleanup.
    Anything else stays rejected.
    """

    if len(operations) < 2:
        return None
    move_prefix = operations[:-1]
    if (
        move_prefix
        and all(
            isinstance(operation, AddTrackEdit)
            and operation.track_id is not None
            for operation in move_prefix
        )
        and isinstance(operations[-1], MoveClipsEdit)
    ):
        added_ids = {
            operation.track_id for operation in move_prefix
        }
        move_target_ids = {
            move.target_track_id for move in operations[-1].moves
        }
        if added_ids <= move_target_ids:
            return tuple(move_prefix)
    prefix = operations[:-1]
    if not isinstance(operations[-1], (PlaceClipsEdit, InsertClipsEdit)):
        return None
    add_ops = tuple(
        operation
        for operation in prefix
        if isinstance(operation, AddTrackEdit)
    )
    other = tuple(
        operation
        for operation in prefix
        if not isinstance(operation, AddTrackEdit)
    )
    if not add_ops:
        return None
    # TE-REQ-097: the empty-Timeline placement may also auto-designate the
    # newly created Video Track as the main video Track in the same entry.
    if other and not (
        len(other) == 1
        and isinstance(other[0], SetMainVideoTrackEdit)
    ):
        return None
    return add_ops


def _build_project_mutation_transaction(
    *,
    candidate: _TargetProject,
    session_id: EntityId,
    project_revision: int,
    request: ProjectEditRequest,
    transaction_id: EntityId,
) -> ProjectMutationTransaction:
    add_track_placement = _add_track_placement_prefix(request.operations)
    if (
        any(
            isinstance(operation, (ReorderTrackEdit, AddTrackEdit, RemoveTrackEdit))
            for operation in request.operations
        )
        and add_track_placement is None
        and len(request.operations) != 1
    ):
        raise ValueError(
            "Track operations must be the only operation in a ProjectEditRequest"
        )

    working = clone_target_project(candidate)
    track_structure_candidate: _TargetProject | None = None
    if add_track_placement is not None:
        # The new Tracks must exist (and stay empty) for the Track-structure
        # change that Undo replays; placement/Move contributes clips and links
        # to the graph change before any emptied-source cleanup.
        track_structure_candidate = clone_target_project(candidate)
        for operation in add_track_placement:
            _apply_graph_operation(track_structure_candidate, operation)
    family_order: list[str] = []

    for operation in request.operations:
        if isinstance(operation, ReplaceProgramSettingsEdit):
            if "settings" not in family_order:
                family_order.append("settings")
            working._replace_program_settings(operation.program_settings)
        elif isinstance(operation, ImportMediaAssetsEdit):
            if "assets" not in family_order:
                family_order.append("assets")
            working._replace_assets((*working.assets, *operation.assets))
        elif isinstance(operation, RemoveMediaAssetEdit):
            if "assets" not in family_order:
                family_order.append("assets")
            # The Core owner re-checks every persistent reference and rejects a
            # referenced Asset instead of cascading into Clips or links.
            working.remove_asset(operation.asset_id)
        elif isinstance(operation, RelinkMediaAssetEdit):
            if "assets" not in family_order:
                family_order.append("assets")
            current = working.get_asset(operation.asset_id)
            working._replace_asset(
                asset_id=operation.asset_id,
                replacement=Asset(
                    id=current.id,
                    name=current.name,
                    semantic_media_target=operation.semantic_media_target,
                    streams=current.streams,
                    expected_media_baseline=current.expected_media_baseline,
                    confirmed_stream_ids=current.confirmed_stream_ids,
                    metadata=current.metadata,
                ),
            )
        elif isinstance(operation, ReplaceMediaAssetEdit):
            if "assets" not in family_order:
                family_order.append("assets")
            current = working.get_asset(operation.asset_id)
            if tuple(stream.id for stream in operation.streams) != tuple(
                stream.id for stream in current.streams
            ) or tuple(stream.binding for stream in operation.streams) != tuple(
                stream.binding for stream in current.streams
            ):
                raise ValueError(
                    "ReplaceMediaAssetEdit must preserve stream IDs and bindings"
                )
            working._replace_asset(
                asset_id=operation.asset_id,
                replacement=Asset(
                    id=current.id,
                    name=current.name,
                    semantic_media_target=operation.semantic_media_target,
                    streams=operation.streams,
                    expected_media_baseline=operation.expected_media_baseline,
                    confirmed_stream_ids=current.confirmed_stream_ids,
                    metadata=current.metadata,
                ),
            )
        elif isinstance(operation, ReselectMediaStreamsEdit):
            if "assets" not in family_order:
                family_order.append("assets")
            current = working.get_asset(operation.asset_id)
            if tuple(stream.id for stream in operation.streams) != tuple(
                stream.id for stream in current.streams
            ):
                raise ValueError(
                    "ReselectMediaStreamsEdit must preserve Core stream IDs"
                )
            working._replace_asset(
                asset_id=operation.asset_id,
                replacement=Asset(
                    id=current.id,
                    name=current.name,
                    semantic_media_target=current.semantic_media_target,
                    streams=operation.streams,
                    expected_media_baseline=operation.expected_media_baseline,
                    confirmed_stream_ids=operation.confirmed_stream_ids,
                    metadata=current.metadata,
                ),
            )
        elif _is_marker_operation(operation):
            if "markers" not in family_order:
                family_order.append("markers")
            _apply_marker_operation(working, operation)
        elif _is_main_track_operation(operation):
            if "main_track" not in family_order:
                family_order.append("main_track")
            _apply_main_track_operation(working, operation)
        else:
            if "graph" not in family_order:
                family_order.append("graph")
            _apply_graph_operation(working, operation)

    # ``TE-REQ-017`` empty-Project cleanup: a confirmed Clip delete that leaves
    # the Project with no Clip at all clears every now-empty Track and the main
    # video Track identity in the same transaction. This is not a second delete
    # owner: it extends the one transaction this delete already builds, and it
    # never runs while any Clip remains or for non-delete requests.
    clear_tracks_candidate: _TargetProject | None = None
    if (
        track_structure_candidate is None
        and candidate.timeline.tracks
        and _request_deletes_clips(request.operations)
        and not _timeline_has_clips(working.timeline)
    ):
        clear_tracks_candidate = clone_target_project(working)
        working._replace_main_video_track(None)
        clear_editor = working.edit_timeline(working.timeline.id)
        for clear_track in tuple(working.timeline.tracks):
            clear_editor.remove_track(clear_track.id)

    # ``TE-REQ-124`` cross-Track Move cleanup: a successful Move that takes a
    # Clip to another Track removes every source Track it emptied in the same
    # ProjectSession transaction and the same history entry. This is not a
    # second delete owner: it extends the one Move transaction, follows the
    # pre-move Track order, and never runs for same-Track moves, non-move
    # requests or a Track that still holds content. Removing the main video
    # Track reuses the existing Remove Track identity rule without guessing a
    # replacement main Track.
    move_cleanup_candidate: _TargetProject | None = None
    if clear_tracks_candidate is None:
        move_sources = _move_source_track_ids(
            candidate,
            working,
            request.operations,
        )
        empty_sources = tuple(
            track_id
            for track_id in move_sources
            if not working.timeline.get_track(track_id).items
        )
        if empty_sources:
            move_cleanup_candidate = clone_target_project(working)
            for track_id in empty_sources:
                _apply_graph_operation(
                    working,
                    RemoveTrackEdit(track_id=track_id),
                )

    if track_structure_candidate is not None:
        graph_change = _graph_change(
            track_structure_candidate,
            move_cleanup_candidate or working,
        )
    elif clear_tracks_candidate is not None:
        graph_change = _graph_change(candidate, clear_tracks_candidate)
    elif move_cleanup_candidate is not None:
        graph_change = _graph_change(candidate, move_cleanup_candidate)
    elif isinstance(request.operations[0], ReorderTrackEdit):
        graph_change = _track_order_change(candidate, working)
    elif isinstance(request.operations[0], (AddTrackEdit, RemoveTrackEdit)):
        graph_change = _track_structure_change(candidate, working)
    else:
        graph_change = _graph_change(candidate, working)
    settings_change = (
        None
        if candidate.sequence.program_settings == working.sequence.program_settings
        else ProgramSettingsChange(
            sequence_id=candidate.sequence.id,
            before=candidate.sequence.program_settings,
            after=working.sequence.program_settings,
        )
    )
    assets_change = (
        None
        if candidate.assets == working.assets
        else AssetCollectionChange(
            project_id=candidate.id,
            before=candidate.assets,
            after=working.assets,
        )
    )
    markers_change = (
        None
        if candidate.sequence.markers == working.sequence.markers
        else SequenceMarkerCollectionChange(
            sequence_id=candidate.sequence.id,
            before=candidate.sequence.markers,
            after=working.sequence.markers,
        )
    )
    main_track_change = (
        None
        if candidate.sequence.main_video_track_id
        == working.sequence.main_video_track_id
        else SequenceMainTrackChange(
            sequence_id=candidate.sequence.id,
            before=candidate.sequence.main_video_track_id,
            after=working.sequence.main_video_track_id,
        )
    )
    changes_by_family: dict[str, ProjectChange | None] = {
        "assets": assets_change,
        "graph": graph_change,
        "settings": settings_change,
        "markers": markers_change,
        "main_track": main_track_change,
    }
    if track_structure_candidate is not None:
        structure_change = _track_structure_change(
            candidate, track_structure_candidate
        )
        ordered_changes = [
            change
            for change in (structure_change, graph_change)
            if change is not None
        ]
        if move_cleanup_candidate is not None:
            ordered_changes.extend(
                change
                for change in (
                    main_track_change,
                    _track_structure_change(move_cleanup_candidate, working),
                )
                if change is not None
            )
            changes_by_family["main_track"] = None
        ordered_changes.extend(
            change
            for family in ("assets", "settings", "markers", "main_track")
            if (change := changes_by_family[family]) is not None
        )
        changes = ProjectChangeSet(tuple(ordered_changes))
    elif clear_tracks_candidate is not None:
        # Application order is graph -> main_track -> structure: forward the
        # Clips leave first so every Track is empty before it is removed, and
        # Undo restores the Tracks and their identity before the Clips.
        structure_change = _track_structure_change(
            clear_tracks_candidate, working
        )
        changes = ProjectChangeSet(
            tuple(
                change
                for change in (
                    graph_change,
                    main_track_change,
                    structure_change,
                )
                if change is not None
            )
        )
    elif move_cleanup_candidate is not None:
        # ``TE-REQ-124``: the Move's graph change applies first so the emptied
        # source Tracks are empty before the structure change removes them, and
        # Undo restores the Tracks and the main identity before the Clips.
        structure_change = _track_structure_change(
            move_cleanup_candidate, working
        )
        changes = ProjectChangeSet(
            tuple(
                change
                for change in (
                    graph_change,
                    main_track_change,
                    structure_change,
                )
                if change is not None
            )
        )
    else:
        ordered_families = list(family_order)
        if "main_track" not in ordered_families:
            if working.sequence.main_video_track_id is None:
                # Clearing the identity must be applied before a Graph change
                # removes the Track, so Undo restores the Track first.
                ordered_families.insert(0, "main_track")
            else:
                ordered_families.append("main_track")
        changes = ProjectChangeSet(
            tuple(
                change
                for family in ordered_families
                if (change := changes_by_family[family]) is not None
            )
        )
    return ProjectMutationTransaction(
        session_id=session_id,
        project_id=candidate.id,
        sequence_id=candidate.sequence.id,
        graph_id=candidate.timeline.id if graph_change is not None else None,
        expected_project_revision=project_revision,
        transaction_id=transaction_id,
        name=request.name,
        impact_summary=request.impact_summary,
        origin=request.origin,
        changes=changes,
    )


def _apply_graph_operation(
    candidate: _TargetProject,
    operation: MoveClipEdit
    | MoveClipsEdit
    | TrimClipStartEdit
    | TrimClipEndEdit
    | RippleTrimClipStartEdit
    | RippleTrimClipEndEdit
    | RollTrimEdit
    | SlipClipEdit
    | SlideClipEdit
    | DeleteClipEdit
    | SplitClipEdit
    | UnlinkAVClipsEdit
    | RenameTrackEdit
    | ReorderTrackEdit
    | AddTrackEdit
    | RemoveTrackEdit
    | SetTrackLockEdit
    | SetTrackSyncLockEdit
    | SetClipMuteEdit
    | SetTrackMuteEdit
    | SetTrackSoloEdit,
) -> None:
    timeline = candidate.timeline
    if isinstance(operation, ReorderTrackEdit):
        candidate.edit_timeline(timeline.id).reorder_track(
            operation.track_id,
            operation.target_ordinal,
        )
        return
    if isinstance(operation, RenameTrackEdit):
        candidate.edit_timeline(timeline.id).rename_track(
            operation.track_id,
            operation.new_name,
        )
        return
    if isinstance(operation, AddTrackEdit):
        if operation.kind == TrackKind.VIDEO:
            index = next(
                (
                    i
                    for i, t in enumerate(timeline.tracks)
                    if t.kind != TrackKind.VIDEO
                ),
                len(timeline.tracks),
            )
        else:
            index = len(timeline.tracks)
        candidate.edit_timeline(timeline.id).add_track(
            name=operation.name,
            kind=operation.kind,
            index=index,
            track_id=operation.track_id,
        )
        return
    if isinstance(operation, RemoveTrackEdit):
        _ensure_tracks_unlocked(
            timeline,
            (operation.track_id,),
            operation="remove_track",
        )
        candidate.edit_timeline(timeline.id).remove_track(
            operation.track_id,
        )
        # TE-REQ-098: deleting the main video Track clears the Sequence-owned
        # main Track identity inside the same Project mutation.
        if candidate.sequence.main_video_track_id == operation.track_id:
            candidate._replace_main_video_track(None)
        return
    if isinstance(operation, SetTrackLockEdit):
        candidate.edit_timeline(timeline.id).set_track_lock(
            operation.track_id,
            operation.locked,
        )
        return
    if isinstance(operation, SetTrackSyncLockEdit):
        candidate.edit_timeline(timeline.id).set_track_sync_lock(
            operation.track_id,
            operation.sync_locked,
        )
        return
    if isinstance(operation, SetClipMuteEdit):
        candidate.edit_timeline(timeline.id).set_clip_mute(
            operation.clip_id,
            operation.muted,
        )
        return
    if isinstance(operation, SetTrackMuteEdit):
        candidate.edit_timeline(timeline.id).set_track_mute(
            operation.track_id,
            operation.muted,
        )
        return
    if isinstance(operation, SetTrackSoloEdit):
        candidate.edit_timeline(timeline.id).set_track_solo(
            operation.track_id,
            operation.soloed,
        )
        return
    if isinstance(operation, (MoveClipEdit, MoveClipsEdit)):
        entries = (
            (operation,)
            if isinstance(operation, MoveClipEdit)
            else operation.moves
        )
        _apply_move_entries(candidate, timeline, entries)
        return
    if isinstance(operation, (AppendClipsEdit, PlaceClipsEdit)):
        target_tracks: list[EntityId] = []
        if operation.video_track_id is not None:
            target_tracks.append(operation.video_track_id)
        if operation.audio_track_id is not None:
            target_tracks.append(operation.audio_track_id)
        _ensure_tracks_unlocked(
            timeline,
            target_tracks,
            operation=(
                "append" if isinstance(operation, AppendClipsEdit) else "place"
            ),
        )

        editor = candidate.edit_timeline(timeline.id)
        at = (
            timeline.duration
            if isinstance(operation, AppendClipsEdit)
            else operation.at
        )
        asset = candidate.get_asset(operation.asset_id)
        edit_rate = candidate.sequence.program_settings.edit_rate

        # Validate video component role and confirmation
        if operation.video_track_id is not None:
            video_track = timeline.get_track(operation.video_track_id)
            if video_track.kind != TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_track_id must refer to a video Track",
                    entity_id=video_track.id,
                    path=f"timelines.{timeline.id}.tracks.{video_track.id}",
                    details={"track_kind": video_track.kind.value},
                )
            video_stream = asset.get_stream(operation.video_stream_id)
            if not isinstance(video_stream, VideoStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_stream_id must refer to a VideoStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{operation.video_stream_id}",
                    details={
                        "stream_id": operation.video_stream_id,
                        "stream_kind": video_stream.kind.value,
                    },
                )
            if operation.video_stream_id not in asset.confirmed_stream_ids:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "video_stream_id must be in asset confirmed_stream_ids",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.confirmed_stream_ids",
                    details={"stream_id": operation.video_stream_id},
                )

        # Validate audio component role and confirmation
        if operation.audio_track_id is not None:
            audio_track = timeline.get_track(operation.audio_track_id)
            if audio_track.kind != TrackKind.AUDIO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_track_id must refer to an audio Track",
                    entity_id=audio_track.id,
                    path=f"timelines.{timeline.id}.tracks.{audio_track.id}",
                    details={"track_kind": audio_track.kind.value},
                )
            audio_stream = asset.get_stream(operation.audio_stream_id)
            if not isinstance(audio_stream, AudioStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_stream_id must refer to an AudioStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{operation.audio_stream_id}",
                    details={
                        "stream_id": operation.audio_stream_id,
                        "stream_kind": audio_stream.kind.value,
                    },
                )
            if operation.audio_stream_id not in asset.confirmed_stream_ids:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "audio_stream_id must be in asset confirmed_stream_ids",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.confirmed_stream_ids",
                    details={"stream_id": operation.audio_stream_id},
                )

        if (
            operation.video_track_id is not None
            and operation.audio_track_id is not None
        ):
            video_stream = asset.get_stream(operation.video_stream_id)
            audio_stream = asset.get_stream(operation.audio_stream_id)
            video_conform = operation.video_conform
            if (
                video_conform is ConformPolicy.NONE
                and isinstance(video_stream, VideoStream)
                and video_stream.frame_rate is not None
                and not video_stream.frame_rate.is_compatible_with(edit_rate)
            ):
                video_conform = ConformPolicy.NEAREST_FRAME

            editor.insert_linked_av_clips(
                video_track_id=operation.video_track_id,
                audio_track_id=operation.audio_track_id,
                asset_id=operation.asset_id,
                video_stream_id=operation.video_stream_id,
                audio_stream_id=operation.audio_stream_id,
                at=at,
                asset_source_range=operation.source_range,
                video_clip_id=operation.video_clip_id,
                audio_clip_id=operation.audio_clip_id,
                link_id=operation.link_id,
                video_conform=video_conform,
                video_name=operation.video_name,
                audio_name=operation.audio_name,
            )
            return

        if operation.video_track_id is not None:
            video_stream = asset.get_stream(operation.video_stream_id)
            video_conform = operation.video_conform
            if (
                video_conform is ConformPolicy.NONE
                and isinstance(video_stream, VideoStream)
                and video_stream.frame_rate is not None
                and not video_stream.frame_rate.is_compatible_with(edit_rate)
            ):
                video_conform = ConformPolicy.NEAREST_FRAME

            local_start = (
                operation.source_range.start - video_stream.presentation_offset
            )
            if local_start < Time.zero():
                raise CoreError(
                    ErrorCode.SOURCE_OUT_OF_BOUNDS,
                    "Asset presentation range starts before VideoStream is available",
                    entity_id=asset.id,
                )
            local_range = TimeRange(
                start=local_start,
                duration=operation.source_range.duration,
            )
            editor.insert_media_clip(
                track_id=operation.video_track_id,
                asset_id=operation.asset_id,
                stream_id=operation.video_stream_id,
                at=at,
                source_range=local_range,
                name=operation.video_name,
                conform=video_conform,
                clip_id=operation.video_clip_id,
            )
            return

        if operation.audio_track_id is not None:
            audio_stream = asset.get_stream(operation.audio_stream_id)
            local_start = (
                operation.source_range.start - audio_stream.presentation_offset
            )
            if local_start < Time.zero():
                raise CoreError(
                    ErrorCode.SOURCE_OUT_OF_BOUNDS,
                    "Asset presentation range starts before AudioStream is available",
                    entity_id=asset.id,
                )
            local_range = TimeRange(
                start=local_start,
                duration=operation.source_range.duration,
            )
            editor.insert_media_clip(
                track_id=operation.audio_track_id,
                asset_id=operation.asset_id,
                stream_id=operation.audio_stream_id,
                at=at,
                source_range=local_range,
                name=operation.audio_name,
                conform=ConformPolicy.NONE,
                clip_id=operation.audio_clip_id,
            )
            return
    if isinstance(operation, InsertClipsEdit):
        target_tracks: list[EntityId] = []
        if operation.video_track_id is not None:
            target_tracks.append(operation.video_track_id)
        if operation.audio_track_id is not None:
            target_tracks.append(operation.audio_track_id)
        _ensure_tracks_unlocked(
            timeline,
            target_tracks,
            operation="insert",
        )

        asset = candidate.get_asset(operation.asset_id)
        edit_rate = candidate.sequence.program_settings.edit_rate

        # Validate video component role and confirmation
        if operation.video_track_id is not None:
            video_track = timeline.get_track(operation.video_track_id)
            if video_track.kind != TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_track_id must refer to a video Track",
                    entity_id=video_track.id,
                    path=f"timelines.{timeline.id}.tracks.{video_track.id}",
                    details={"track_kind": video_track.kind.value},
                )
            video_stream = asset.get_stream(operation.video_stream_id)
            if not isinstance(video_stream, VideoStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_stream_id must refer to a VideoStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{operation.video_stream_id}",
                    details={
                        "stream_id": operation.video_stream_id,
                        "stream_kind": video_stream.kind.value,
                    },
                )
            if operation.video_stream_id not in asset.confirmed_stream_ids:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "video_stream_id must be in asset confirmed_stream_ids",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.confirmed_stream_ids",
                    details={"stream_id": operation.video_stream_id},
                )

        # Validate audio component role and confirmation
        if operation.audio_track_id is not None:
            audio_track = timeline.get_track(operation.audio_track_id)
            if audio_track.kind != TrackKind.AUDIO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_track_id must refer to an audio Track",
                    entity_id=audio_track.id,
                    path=f"timelines.{timeline.id}.tracks.{audio_track.id}",
                    details={"track_kind": audio_track.kind.value},
                )
            audio_stream = asset.get_stream(operation.audio_stream_id)
            if not isinstance(audio_stream, AudioStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_stream_id must refer to an AudioStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{operation.audio_stream_id}",
                    details={
                        "stream_id": operation.audio_stream_id,
                        "stream_kind": audio_stream.kind.value,
                    },
                )
            if operation.audio_stream_id not in asset.confirmed_stream_ids:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "audio_stream_id must be in asset confirmed_stream_ids",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.confirmed_stream_ids",
                    details={"stream_id": operation.audio_stream_id},
                )

        video_conform = operation.video_conform
        if operation.video_track_id is not None:
            video_stream = asset.get_stream(operation.video_stream_id)
            if (
                video_conform is ConformPolicy.NONE
                and isinstance(video_stream, VideoStream)
                and video_stream.frame_rate is not None
                and not video_stream.frame_rate.is_compatible_with(edit_rate)
            ):
                video_conform = ConformPolicy.NEAREST_FRAME

        editor = candidate.edit_timeline(timeline.id)
        editor.insert_clips(
            at=operation.record_time,
            asset_id=operation.asset_id,
            source_range=operation.source_range,
            video_track_id=operation.video_track_id,
            video_stream_id=operation.video_stream_id,
            audio_track_id=operation.audio_track_id,
            audio_stream_id=operation.audio_stream_id,
            shift_track_ids=operation.sync_locked_track_ids,
            video_clip_id=operation.video_clip_id,
            audio_clip_id=operation.audio_clip_id,
            link_id=operation.link_id,
            video_conform=video_conform,
            video_name=operation.video_name,
            audio_name=operation.audio_name,
        )
        return
    if isinstance(operation, OverwriteClipsEdit):
        target_tracks: list[EntityId] = []
        if operation.video_track_id is not None:
            target_tracks.append(operation.video_track_id)
        if operation.audio_track_id is not None:
            target_tracks.append(operation.audio_track_id)
        _ensure_tracks_unlocked(
            timeline,
            target_tracks,
            operation="overwrite",
        )

        asset = candidate.get_asset(operation.asset_id)
        edit_rate = candidate.sequence.program_settings.edit_rate

        # Validate video component role and confirmation
        if operation.video_track_id is not None:
            video_track = timeline.get_track(operation.video_track_id)
            if video_track.kind != TrackKind.VIDEO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_track_id must refer to a video Track",
                    entity_id=video_track.id,
                    path=f"timelines.{timeline.id}.tracks.{video_track.id}",
                    details={"track_kind": video_track.kind.value},
                )
            video_stream = asset.get_stream(operation.video_stream_id)
            if not isinstance(video_stream, VideoStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "video_stream_id must refer to a VideoStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{operation.video_stream_id}",
                    details={
                        "stream_id": operation.video_stream_id,
                        "stream_kind": video_stream.kind.value,
                    },
                )
            if operation.video_stream_id not in asset.confirmed_stream_ids:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "video_stream_id must be in asset confirmed_stream_ids",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.confirmed_stream_ids",
                    details={"stream_id": operation.video_stream_id},
                )

        # Validate audio component role and confirmation
        if operation.audio_track_id is not None:
            audio_track = timeline.get_track(operation.audio_track_id)
            if audio_track.kind != TrackKind.AUDIO:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_track_id must refer to an audio Track",
                    entity_id=audio_track.id,
                    path=f"timelines.{timeline.id}.tracks.{audio_track.id}",
                    details={"track_kind": audio_track.kind.value},
                )
            audio_stream = asset.get_stream(operation.audio_stream_id)
            if not isinstance(audio_stream, AudioStream):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "audio_stream_id must refer to an AudioStream",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.streams.{operation.audio_stream_id}",
                    details={
                        "stream_id": operation.audio_stream_id,
                        "stream_kind": audio_stream.kind.value,
                    },
                )
            if operation.audio_stream_id not in asset.confirmed_stream_ids:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "audio_stream_id must be in asset confirmed_stream_ids",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}.confirmed_stream_ids",
                    details={"stream_id": operation.audio_stream_id},
                )

        video_conform = operation.video_conform
        if operation.video_track_id is not None:
            video_stream = asset.get_stream(operation.video_stream_id)
            if (
                video_conform is ConformPolicy.NONE
                and isinstance(video_stream, VideoStream)
                and video_stream.frame_rate is not None
                and not video_stream.frame_rate.is_compatible_with(edit_rate)
            ):
                video_conform = ConformPolicy.NEAREST_FRAME

        editor = candidate.edit_timeline(timeline.id)
        editor.overwrite_clips(
            at=operation.record_time,
            asset_id=operation.asset_id,
            source_range=operation.source_range,
            video_track_id=operation.video_track_id,
            video_stream_id=operation.video_stream_id,
            audio_track_id=operation.audio_track_id,
            audio_stream_id=operation.audio_stream_id,
            video_clip_id=operation.video_clip_id,
            audio_clip_id=operation.audio_clip_id,
            link_id=operation.link_id,
            video_conform=video_conform,
            video_name=operation.video_name,
            audio_name=operation.audio_name,
        )
        return

    link = timeline.find_av_clip_link_for_clip(operation.clip_id)
    editor = candidate.edit_timeline(candidate.timeline.id)

    if isinstance(operation, TrimClipStartEdit):
        _ensure_tracks_unlocked(
            timeline,
            _clip_edit_track_ids(timeline, operation.clip_id, link),
            operation="trim",
        )
        if link is None:
            editor.trim_start(operation.clip_id, operation.new_start)
        else:
            editor.trim_linked_av_start(link.id, operation.new_start)
        return
    if isinstance(operation, TrimClipEndEdit):
        _ensure_tracks_unlocked(
            timeline,
            _clip_edit_track_ids(timeline, operation.clip_id, link),
            operation="trim",
        )
        if link is None:
            editor.trim_end(operation.clip_id, operation.new_end)
        else:
            editor.trim_linked_av_end(link.id, operation.new_end)
        return
    if isinstance(operation, DeleteClipEdit):
        _ensure_tracks_unlocked(
            timeline,
            _clip_edit_track_ids(timeline, operation.clip_id, link),
            operation="delete",
        )
        if link is None:
            editor.delete_clip(operation.clip_id)
        else:
            editor.delete_linked_av(link.id)
        return
    if isinstance(operation, UnlinkAVClipsEdit):
        # Unlink acts on the complete linked pair the target Clip currently
        # belongs to. A non-linked or unresolvable target is rejected so the
        # command never produces an empty history entry.
        if link is None:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "Unlink requires a Clip that belongs to an AVClipLink",
                entity_id=operation.clip_id,
                path=f"timelines.{timeline.id}.items.{operation.clip_id}",
                details={"clip_id": operation.clip_id},
            )
        _ensure_tracks_unlocked(
            timeline,
            _clip_edit_track_ids(timeline, operation.clip_id, link),
            operation="unlink",
        )
        editor.unlink_av_clips(link.id)
        return
    if isinstance(operation, SplitClipEdit):
        _ensure_tracks_unlocked(
            timeline,
            _clip_edit_track_ids(timeline, operation.clip_id, link),
            operation="split",
        )
        if link is None:
            editor.split(operation.clip_id, operation.at)
        else:
            editor.split_linked_av(link.id, operation.at)
        return
    if isinstance(operation, SlipClipEdit):
        _ensure_tracks_unlocked(
            timeline,
            _clip_edit_track_ids(timeline, operation.clip_id, link),
            operation="slip",
        )
        if link is None:
            editor.slip_clip(operation.clip_id, operation.delta)
        else:
            editor.slip_linked_av(link.id, operation.delta)
        return
    if isinstance(operation, SlideClipEdit):
        # The Core primitive resolves the card members and every adjacent
        # neighbour Track, then rejects any locked participant atomically.
        if link is None:
            editor.slide_clip(operation.clip_id, operation.delta)
        else:
            editor.slide_linked_av(link.id, operation.delta)
        return
    if isinstance(operation, RippleTrimClipStartEdit):
        # Ripple trim start: trim primary Clip, shift subsequent Clips on participating tracks.
        # Participating tracks = primary track + sync-locked non-locked tracks.
        primary_track_id = _item_track_id(timeline, operation.clip_id)
        shift_ids = [
            t.id
            for t in timeline.tracks
            if t.id != primary_track_id and t.sync_locked
        ]
        # Lock check is done inside ripple_trim_start; link resolution also inside.
        if link is None:
            editor.ripple_trim_start(
                operation.clip_id,
                operation.new_start,
                shift_track_ids=shift_ids,
            )
        else:
            editor.ripple_trim_linked_av_start(
                link.id,
                operation.new_start,
                shift_track_ids=shift_ids,
            )
        return
    if isinstance(operation, RippleTrimClipEndEdit):
        primary_track_id = _item_track_id(timeline, operation.clip_id)
        shift_ids = [
            t.id
            for t in timeline.tracks
            if t.id != primary_track_id and t.sync_locked
        ]
        if link is None:
            editor.ripple_trim_end(
                operation.clip_id,
                operation.new_end,
                shift_track_ids=shift_ids,
            )
        else:
            editor.ripple_trim_linked_av_end(
                link.id,
                operation.new_end,
                shift_track_ids=shift_ids,
            )
        return
    if isinstance(operation, RollTrimEdit):
        # Roll trim: find the right adjacent Clip and adjust the shared cut point.
        # Operation resolves the right-side Clip at execution time.
        right_item = _find_right_adjacent(timeline, operation.clip_id, link)
        if right_item is None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "roll_trim: no adjacent Clip found to the right",
                entity_id=operation.clip_id,
                details={"reason": "no_adjacent_right_clip"},
            )
        right_link = timeline.find_av_clip_link_for_clip(right_item.id)
        if link is None and right_link is None:
            editor.roll_trim(
                operation.clip_id,
                right_item.id,
                operation.delta,
            )
        elif link is not None and right_link is not None:
            editor.roll_trim_linked_av(
                link.id,
                right_link.id,
                operation.delta,
            )
        else:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "roll_trim: link status must match between left and right Clip",
                entity_id=operation.clip_id,
            )
        return
    raise AssertionError("closed ProjectEditOperation union was not exhausted")


def _apply_move_entries(
    candidate: _TargetProject,
    timeline: _TargetTimeline,
    entries: tuple[MoveClipEdit, ...],
) -> None:
    """Expand a selection move and commit it through the Core batch primitive."""

    resolved = _resolve_move_entries(timeline, entries)
    participants: list[EntityId] = []
    for entry in resolved:
        participants.append(_item_track_id(timeline, entry.clip_id))
        if entry.target_track_id is not None:
            participants.append(entry.target_track_id)
    _ensure_tracks_unlocked(
        timeline,
        tuple(dict.fromkeys(participants)),
        operation="move",
    )
    candidate.edit_timeline(timeline.id).move_clips(
        tuple(
            ClipMove(
                clip_id=entry.clip_id,
                new_start=entry.new_start,
                target_track_id=entry.target_track_id,
            )
            for entry in resolved
        )
    )


def _resolve_move_entries(
    timeline: _TargetTimeline,
    entries: tuple[MoveClipEdit, ...],
) -> tuple[MoveClipEdit, ...]:
    """Complete a move set with the link closure the editing owner resolves."""

    requested: dict[EntityId, MoveClipEdit] = {}
    order: list[EntityId] = []
    for entry in entries:
        if not isinstance(entry, MoveClipEdit):
            raise TypeError("move batch entries must be MoveClipEdit values")
        if entry.clip_id in requested:
            raise ValueError("move batch must not repeat a Clip ID")
        requested[entry.clip_id] = entry
        order.append(entry.clip_id)
    resolved: dict[EntityId, MoveClipEdit] = dict(requested)
    for entry in entries:
        link = timeline.find_av_clip_link_for_clip(entry.clip_id)
        if link is None:
            continue
        companion_id = (
            link.audio_clip_id
            if entry.clip_id == link.video_clip_id
            else link.video_clip_id
        )
        if companion_id not in resolved:
            resolved[companion_id] = MoveClipEdit(
                clip_id=companion_id,
                new_start=entry.new_start,
                target_track_id=None,
            )
            order.append(companion_id)
    return tuple(resolved[clip_id] for clip_id in order)


def _clip_edit_track_ids(
    timeline: _TargetTimeline,
    clip_id: EntityId,
    link: AVClipLink | None,
) -> tuple[EntityId, ...]:
    track_ids = [_item_track_id(timeline, clip_id)]
    if link is not None:
        companion_id = (
            link.audio_clip_id
            if clip_id == link.video_clip_id
            else link.video_clip_id
        )
        track_ids.append(_item_track_id(timeline, companion_id))
    return tuple(track_ids)


def _item_track_id(
    timeline: _TargetTimeline,
    item_id: EntityId,
) -> EntityId:
    for track in timeline.tracks:
        for item in track.items:
            if item.id == item_id:
                return track.id
    raise CoreError(
        ErrorCode.ENTITY_NOT_FOUND,
        "Timeline item was not found in any Track",
        entity_id=item_id,
        path=f"timelines.{timeline.id}.items.{item_id}",
        details={"entity_type": "timeline_item"},
    )

def _find_right_adjacent(
    timeline: _TargetTimeline,
    clip_id: EntityId,
    link: AVClipLink | None,
) -> TimelineItem | None:
    """Return the immediately adjacent right Clip on the same Track, or None.

    For a linked pair, uses the Video Clip's track to find the right-side Video Clip.
    Returns the Video Clip of the right pair (callers resolve the right link separately).
    """
    primary_id = (
        link.video_clip_id
        if link is not None and clip_id == link.audio_clip_id
        else clip_id
    )
    for track in timeline.tracks:
        for index, item in enumerate(track.items):
            if item.id == primary_id:
                if index + 1 < len(track.items):
                    return track.items[index + 1]
                return None
    return None


def _ensure_tracks_unlocked(
    timeline: _TargetTimeline,
    track_ids: Iterable[EntityId],
    *,
    operation: str,
) -> None:
    for track_id in sorted(set(track_ids)):
        track = timeline.get_track(track_id)
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot be edited",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={
                    "reason": "track_locked",
                    "operation": operation,
                    "track_id": track.id,
                },
            )


def _request_deletes_clips(
    operations: tuple[ProjectEditOperation, ...],
) -> bool:
    """Whether one request removes at least one Clip."""

    return any(
        isinstance(operation, DeleteClipEdit) for operation in operations
    )


def _move_source_track_ids(
    before: _TargetProject,
    after: _TargetProject,
    operations: tuple[ProjectEditOperation, ...],
) -> tuple[EntityId, ...]:
    """Ordered source Tracks of the Clips one successful Move changed.

    ``TE-REQ-124``: only a request that moves at least one Clip to a different
    Track participates, so a same-Track Move never clears its own Track. The
    returned Tracks follow the pre-move order, so several sources that became
    empty are removed atomically in a stable order.
    """

    moved_clip_ids: list[EntityId] = []
    for operation in operations:
        moves = (
            operation.moves
            if isinstance(operation, MoveClipsEdit)
            else (operation,)
            if isinstance(operation, MoveClipEdit)
            else ()
        )
        for move in moves:
            if move.clip_id not in moved_clip_ids:
                moved_clip_ids.append(move.clip_id)
    if not moved_clip_ids:
        return ()
    cross_track = any(
        _track_id_for_item(before.timeline, clip_id) is not None
        and _track_id_for_item(after.timeline, clip_id) is not None
        and _track_id_for_item(before.timeline, clip_id)
        != _track_id_for_item(after.timeline, clip_id)
        for clip_id in moved_clip_ids
    )
    if not cross_track:
        return ()
    moved = frozenset(moved_clip_ids)
    return tuple(
        track.id
        for track in before.timeline.tracks
        if any(item.id in moved for item in track.items)
    )


def _track_id_for_item(
    timeline: _TargetTimeline,
    item_id: EntityId,
) -> EntityId | None:
    for track in timeline.tracks:
        if any(item.id == item_id for item in track.items):
            return track.id
    return None


def _timeline_has_clips(timeline: _TargetTimeline) -> bool:
    """Whether any Track still holds an item (Clip, Text Clip or other)."""

    return any(track.items for track in timeline.tracks)


def _graph_change(
    before_candidate: _TargetProject,
    after_candidate: _TargetProject,
) -> TimelineGraphChange | None:
    before_timeline = before_candidate.timeline
    after_timeline = after_candidate.timeline
    before_clips = _placed_clips(before_timeline)
    after_clips = _placed_clips(after_timeline)
    before_links = _links(before_timeline)
    after_links = _links(after_timeline)
    before_tracks = _tracks(before_timeline)
    after_tracks = _tracks(after_timeline)

    participant_clip_ids = {
        clip_id
        for clip_id in before_clips.keys() | after_clips.keys()
        if before_clips.get(clip_id) != after_clips.get(clip_id)
    }
    participant_link_ids = {
        link_id
        for link_id in before_links.keys() | after_links.keys()
        if before_links.get(link_id) != after_links.get(link_id)
    }
    participant_track_ids = {
        track_id
        for track_id in before_tracks.keys() | after_tracks.keys()
        if _track_configuration(before_tracks.get(track_id))
        != _track_configuration(after_tracks.get(track_id))
    }
    for track_id in participant_track_ids:
        before_track = before_tracks.get(track_id)
        after_track = after_tracks.get(track_id)
        if before_track is not None:
            participant_clip_ids.update(before_track.item_ids)
        if after_track is not None:
            participant_clip_ids.update(after_track.item_ids)
    for link in (*before_links.values(), *after_links.values()):
        if (
            link.link_id in participant_link_ids
            or link.video_clip_id in participant_clip_ids
            or link.audio_clip_id in participant_clip_ids
        ):
            participant_link_ids.add(link.link_id)
            participant_clip_ids.update((link.video_clip_id, link.audio_clip_id))

    if not participant_clip_ids and not participant_link_ids and not participant_track_ids:
        return None
    before = TimelineGraphParticipantState(
        timeline_id=before_candidate.timeline.id,
        clips=tuple(
            before_clips[clip_id]
            for clip_id in participant_clip_ids
            if clip_id in before_clips
        ),
        links=tuple(
            before_links[link_id]
            for link_id in participant_link_ids
            if link_id in before_links
        ),
        tracks=tuple(
            before_tracks[track_id]
            for track_id in participant_track_ids
            if track_id in before_tracks
        ),
    )
    after = TimelineGraphParticipantState(
        timeline_id=after_candidate.timeline.id,
        clips=tuple(
            after_clips[clip_id]
            for clip_id in participant_clip_ids
            if clip_id in after_clips
        ),
        links=tuple(
            after_links[link_id]
            for link_id in participant_link_ids
            if link_id in after_links
        ),
        tracks=tuple(
            after_tracks[track_id]
            for track_id in participant_track_ids
            if track_id in after_tracks
        ),
    )
    return TimelineGraphChange(before=before, after=after)


def _track_order_change(
    before_candidate: _TargetProject,
    after_candidate: _TargetProject,
) -> TimelineTrackOrderChange | None:
    before_tracks = _tracks_in_order(before_candidate.timeline)
    after_tracks = _tracks_in_order(after_candidate.timeline)
    change = TimelineTrackOrderChange(
        timeline_id=before_candidate.timeline.id,
        before=before_tracks,
        after=after_tracks,
    )
    return None if change.is_no_op else change


def _track_structure_change(
    before_candidate: _TargetProject,
    after_candidate: _TargetProject,
) -> TimelineTrackStructureChange | None:
    before_tracks = _tracks_in_order(before_candidate.timeline)
    after_tracks = _tracks_in_order(after_candidate.timeline)
    change = TimelineTrackStructureChange(
        timeline_id=before_candidate.timeline.id,
        before=before_tracks,
        after=after_tracks,
    )
    return None if change.is_no_op else change


def _placed_clips(timeline: _TargetTimeline) -> dict[EntityId, PlacedClipSnapshot]:
    return {
        item.id: PlacedClipSnapshot(track.id, ClipSnapshot.from_item(item))
        for track in timeline.tracks
        for item in track.items
    }


def _links(timeline: _TargetTimeline) -> dict[EntityId, AVClipLinkSnapshot]:
    return {
        link.id: AVClipLinkSnapshot.from_link(link)
        for link in timeline.av_clip_links
        if isinstance(link, AVClipLink)
    }


def _tracks(timeline: _TargetTimeline) -> dict[EntityId, TrackSnapshot]:
    return {
        track.id: TrackSnapshot.from_track(track, index)
        for index, track in enumerate(timeline.tracks)
    }


def _tracks_in_order(timeline: _TargetTimeline) -> tuple[TrackSnapshot, ...]:
    return tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(timeline.tracks)
    )


def _track_configuration(
    snapshot: TrackSnapshot | None,
) -> tuple[object, ...] | None:
    if snapshot is None:
        return None
    return (
        snapshot.index,
        snapshot.name,
        snapshot.kind,
        snapshot.locked,
        snapshot.sync_locked,
        snapshot.muted,
        snapshot.soloed,
        snapshot.metadata,
    )
