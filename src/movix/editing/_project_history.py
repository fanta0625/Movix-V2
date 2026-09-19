from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import TypeAlias, TypeVar

from movix.core import Asset, EntityId, TrackKind
from movix.core._project_semantic_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._sequence_marker import SequenceMarker
from movix.core._target_project import _TargetProject
from movix.core._sequence_program import ProgramSettings
from movix.core._validation import validate_entity_id

from ._snapshots import (
    AVClipLinkSnapshot,
    FrozenJSONDict,
    PlacedClipSnapshot,
    TrackSnapshot,
    freeze_json,
)
from .project_history import ProjectMutationOrigin


_T = TypeVar("_T")


def _require_non_negative_int(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-bool non-negative integer")
    return value


def _require_string(value: object, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    return value


def _require_ordered_sequence(
    value: Sequence[_T],
    *,
    field_name: str,
) -> tuple[_T, ...]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        raise TypeError(f"{field_name} must be an ordered non-string Sequence")
    return tuple(value)


def _validate_finite_error_details(value: object, *, path: str) -> None:
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError(f"{path} must contain only finite numbers")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_finite_error_details(item, path=f"{path}[{index}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _validate_finite_error_details(item, path=f"{path}.{key!s}")


@dataclass(frozen=True, slots=True, init=False)
class TimelineGraphParticipantState:
    timeline_id: EntityId
    clips: tuple[PlacedClipSnapshot, ...]
    links: tuple[AVClipLinkSnapshot, ...]
    tracks: tuple[TrackSnapshot, ...]

    def __init__(
        self,
        *,
        timeline_id: EntityId,
        clips: Sequence[PlacedClipSnapshot] = (),
        links: Sequence[AVClipLinkSnapshot] = (),
        tracks: Sequence[TrackSnapshot] = (),
    ) -> None:
        resolved_timeline_id = validate_entity_id(timeline_id)
        clip_values = _require_ordered_sequence(clips, field_name="clips")
        link_values = _require_ordered_sequence(links, field_name="links")
        track_values = _require_ordered_sequence(tracks, field_name="tracks")

        clip_ids: set[EntityId] = set()
        for clip in clip_values:
            if not isinstance(clip, PlacedClipSnapshot):
                raise TypeError("clips must contain PlacedClipSnapshot values")
            validate_entity_id(clip.track_id)
            clip_id = validate_entity_id(clip.clip.clip_id)
            if clip_id in clip_ids:
                raise ValueError("Timeline participant Clip IDs must be unique")
            clip_ids.add(clip_id)

        link_ids: set[EntityId] = set()
        for link in link_values:
            if not isinstance(link, AVClipLinkSnapshot):
                raise TypeError("links must contain AVClipLinkSnapshot values")
            link_id = validate_entity_id(link.link_id)
            if link_id in link_ids:
                raise ValueError("Timeline participant link IDs must be unique")
            link_ids.add(link_id)
            if link.video_clip_id not in clip_ids or link.audio_clip_id not in clip_ids:
                raise ValueError(
                    "Timeline participant links require both member Clip snapshots"
                )

        track_ids: set[EntityId] = set()
        track_indices: set[int] = set()
        clip_ids_by_track: dict[EntityId, set[EntityId]] = {}
        for clip in clip_values:
            clip_ids_by_track.setdefault(clip.track_id, set()).add(
                clip.clip.clip_id
            )
        for track in track_values:
            if not isinstance(track, TrackSnapshot):
                raise TypeError("tracks must contain TrackSnapshot values")
            track_id = validate_entity_id(track.track_id)
            if track_id in track_ids:
                raise ValueError("Timeline participant Track IDs must be unique")
            if track.index in track_indices:
                raise ValueError("Timeline participant Track indexes must be unique")
            if set(track.item_ids) != clip_ids_by_track.get(track_id, set()):
                raise ValueError(
                    "Track snapshots must match participant Clip membership"
                )
            track_ids.add(track_id)
            track_indices.add(track.index)

        object.__setattr__(self, "timeline_id", resolved_timeline_id)
        object.__setattr__(
            self,
            "clips",
            tuple(sorted(clip_values, key=lambda value: (value.track_id, value.clip.clip_id))),
        )
        object.__setattr__(
            self,
            "links",
            tuple(sorted(link_values, key=lambda value: value.link_id)),
        )
        object.__setattr__(
            self,
            "tracks",
            tuple(sorted(track_values, key=lambda value: (value.index, value.track_id))),
        )


@dataclass(frozen=True, slots=True)
class TimelineGraphChange:
    before: TimelineGraphParticipantState
    after: TimelineGraphParticipantState

    def __post_init__(self) -> None:
        if not isinstance(self.before, TimelineGraphParticipantState) or not isinstance(
            self.after, TimelineGraphParticipantState
        ):
            raise TypeError("TimelineGraphChange states must be participant states")
        if self.before.timeline_id != self.after.timeline_id:
            raise ValueError("TimelineGraphChange must keep the same Timeline identity")
        before_tracks = {track.track_id: track for track in self.before.tracks}
        after_tracks = {track.track_id: track for track in self.after.tracks}
        if set(before_tracks) != set(after_tracks):
            raise ValueError(
                "TimelineGraphChange Track participant IDs must be unchanged"
            )
        for track_id, before_track in before_tracks.items():
            after_track = after_tracks[track_id]
            if (
                before_track.index != after_track.index
                or before_track.kind != after_track.kind
                or before_track.metadata != after_track.metadata
                or before_track.item_ids != after_track.item_ids
            ):
                raise ValueError(
                    "TimelineGraphChange may only change Track.name, "
                    "Track.locked, or Track.sync_locked"
                )

    @property
    def timeline_id(self) -> EntityId:
        return self.before.timeline_id

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("timeline_graph", self.timeline_id)


@dataclass(frozen=True, slots=True, init=False)
class TimelineTrackOrderChange:
    timeline_id: EntityId
    before: tuple[TrackSnapshot, ...]
    after: tuple[TrackSnapshot, ...]

    def __init__(
        self,
        *,
        timeline_id: EntityId,
        before: Sequence[TrackSnapshot],
        after: Sequence[TrackSnapshot],
    ) -> None:
        resolved_timeline_id = validate_entity_id(timeline_id)
        before_values = _require_ordered_sequence(before, field_name="before")
        after_values = _require_ordered_sequence(after, field_name="after")
        if any(not isinstance(track, TrackSnapshot) for track in before_values):
            raise TypeError("before must contain TrackSnapshot values")
        if any(not isinstance(track, TrackSnapshot) for track in after_values):
            raise TypeError("after must contain TrackSnapshot values")
        if len(before_values) != len(after_values):
            raise ValueError("Track order changes must preserve Track count")

        for side_name, tracks in (("before", before_values), ("after", after_values)):
            if tuple(track.index for track in tracks) != tuple(range(len(tracks))):
                raise ValueError(
                    f"{side_name} must contain the complete contiguous Track order"
                )
            track_ids = [track.track_id for track in tracks]
            if len(track_ids) != len(set(track_ids)):
                raise ValueError(f"{side_name} Track IDs must be unique")

        before_by_id = {track.track_id: track for track in before_values}
        after_by_id = {track.track_id: track for track in after_values}
        if set(before_by_id) != set(after_by_id):
            raise ValueError("Track order changes must preserve Track IDs")
        if any(
            before_track.kind != after_track.kind
            for before_track, after_track in zip(
                before_values,
                after_values,
                strict=True,
            )
        ):
            raise ValueError("Track order changes must preserve kind slots")
        for track_id, before_track in before_by_id.items():
            after_track = after_by_id[track_id]
            if (
                before_track.kind != after_track.kind
                or before_track.name != after_track.name
                or before_track.locked != after_track.locked
                or before_track.sync_locked != after_track.sync_locked
                or before_track.metadata != after_track.metadata
                or before_track.item_ids != after_track.item_ids
            ):
                raise ValueError(
                    "Track order changes may only change Track index/order"
                )

        before_ids_by_kind: dict[TrackKind, tuple[EntityId, ...]] = {
            kind: tuple(
                track.track_id for track in before_values if track.kind == kind
            )
            for kind in {track.kind for track in before_values}
        }
        after_ids_by_kind: dict[TrackKind, tuple[EntityId, ...]] = {
            kind: tuple(
                track.track_id for track in after_values if track.kind == kind
            )
            for kind in {track.kind for track in after_values}
        }
        changed_kinds = {
            kind
            for kind in before_ids_by_kind.keys() | after_ids_by_kind.keys()
            if (
                before_ids_by_kind.get(kind, ())
                != after_ids_by_kind.get(kind, ())
            )
        }
        if len(changed_kinds) > 1 or (
            before_values != after_values and not changed_kinds
        ):
            raise ValueError(
                "A non-no-op Track order change must change at most one "
                "TrackKind sub-sequence"
            )

        object.__setattr__(self, "timeline_id", resolved_timeline_id)
        object.__setattr__(self, "before", before_values)
        object.__setattr__(self, "after", after_values)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("timeline_track_order", self.timeline_id)


@dataclass(frozen=True, slots=True, init=False)
class TimelineTrackStructureChange:
    timeline_id: EntityId
    before: tuple[TrackSnapshot, ...]
    after: tuple[TrackSnapshot, ...]

    def __init__(
        self,
        *,
        timeline_id: EntityId,
        before: Sequence[TrackSnapshot],
        after: Sequence[TrackSnapshot],
    ) -> None:
        resolved_timeline_id = validate_entity_id(timeline_id)
        before_values = _require_ordered_sequence(before, field_name="before")
        after_values = _require_ordered_sequence(after, field_name="after")
        if any(not isinstance(track, TrackSnapshot) for track in before_values):
            raise TypeError("before must contain TrackSnapshot values")
        if any(not isinstance(track, TrackSnapshot) for track in after_values):
            raise TypeError("after must contain TrackSnapshot values")

        for side_name, tracks in (("before", before_values), ("after", after_values)):
            if tuple(track.index for track in tracks) != tuple(range(len(tracks))):
                raise ValueError(
                    f"{side_name} must contain the complete contiguous Track order"
                )
            track_ids = [track.track_id for track in tracks]
            if len(track_ids) != len(set(track_ids)):
                raise ValueError(f"{side_name} Track IDs must be unique")

        object.__setattr__(self, "timeline_id", resolved_timeline_id)
        object.__setattr__(self, "before", before_values)
        object.__setattr__(self, "after", after_values)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("timeline_track_structure", self.timeline_id)


@dataclass(frozen=True, slots=True, init=False)
class SequenceMarkerCollectionChange:
    """One atomic replacement of the complete Sequence-owned marker set."""

    sequence_id: EntityId
    before: tuple[SequenceMarker, ...]
    after: tuple[SequenceMarker, ...]

    def __init__(
        self,
        *,
        sequence_id: EntityId,
        before: Sequence[SequenceMarker],
        after: Sequence[SequenceMarker],
    ) -> None:
        resolved_sequence_id = validate_entity_id(sequence_id)
        before_values = _require_ordered_sequence(before, field_name="before")
        after_values = _require_ordered_sequence(after, field_name="after")
        for side_name, markers in (
            ("before", before_values),
            ("after", after_values),
        ):
            if any(not isinstance(marker, SequenceMarker) for marker in markers):
                raise TypeError(f"{side_name} must contain SequenceMarker values")
            marker_ids = [marker.id for marker in markers]
            if len(marker_ids) != len(set(marker_ids)):
                raise ValueError(f"{side_name} marker IDs must be unique")
        object.__setattr__(self, "sequence_id", resolved_sequence_id)
        object.__setattr__(
            self,
            "before",
            tuple(sorted(before_values, key=lambda m: (m.time, m.id))),
        )
        object.__setattr__(
            self,
            "after",
            tuple(sorted(after_values, key=lambda m: (m.time, m.id))),
        )

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("sequence_markers", self.sequence_id)


@dataclass(frozen=True, slots=True)
class ProgramSettingsChange:
    sequence_id: EntityId
    before: ProgramSettings
    after: ProgramSettings

    def __post_init__(self) -> None:
        sequence_id = validate_entity_id(self.sequence_id)
        if not isinstance(self.before, ProgramSettings) or not isinstance(
            self.after, ProgramSettings
        ):
            raise TypeError("ProgramSettingsChange states must be ProgramSettings")
        object.__setattr__(self, "sequence_id", sequence_id)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("program_settings", self.sequence_id)


@dataclass(frozen=True, slots=True)
class SequenceMainTrackChange:
    """One atomic replacement of the Sequence-owned main video Track identity."""

    sequence_id: EntityId
    before: EntityId | None
    after: EntityId | None

    def __post_init__(self) -> None:
        sequence_id = validate_entity_id(self.sequence_id)
        before = (
            None if self.before is None else validate_entity_id(self.before)
        )
        after = None if self.after is None else validate_entity_id(self.after)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "before", before)
        object.__setattr__(self, "after", after)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("sequence_main_video_track", self.sequence_id)


@dataclass(frozen=True, slots=True, init=False)
class AssetCollectionChange:
    project_id: EntityId
    before: tuple[Asset, ...]
    after: tuple[Asset, ...]

    def __init__(
        self,
        *,
        project_id: EntityId,
        before: Sequence[Asset],
        after: Sequence[Asset],
    ) -> None:
        resolved_project_id = validate_entity_id(project_id)
        before_values = _require_ordered_sequence(before, field_name="before")
        after_values = _require_ordered_sequence(after, field_name="after")
        for side_name, assets in (("before", before_values), ("after", after_values)):
            if any(type(asset) is not Asset for asset in assets):
                raise TypeError(f"{side_name} must contain exact Asset values")
            asset_ids = [asset.id for asset in assets]
            if len(asset_ids) != len(set(asset_ids)):
                raise ValueError(f"{side_name} Asset IDs must be unique")
        object.__setattr__(self, "project_id", resolved_project_id)
        object.__setattr__(self, "before", before_values)
        object.__setattr__(self, "after", after_values)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("assets", self.project_id)


ProjectChange: TypeAlias = (
    AssetCollectionChange
    | TimelineGraphChange
    | TimelineTrackOrderChange
    | TimelineTrackStructureChange
    | ProgramSettingsChange
    | SequenceMarkerCollectionChange
    | SequenceMainTrackChange
)


def _merge_changes(
    previous: ProjectChange,
    current: ProjectChange,
) -> ProjectChange | None:
    if isinstance(previous, TimelineGraphChange) and isinstance(
        current, TimelineGraphChange
    ):
        if previous.after != current.before:
            raise ValueError("Consecutive Timeline changes must have a continuous state")
        return TimelineGraphChange(before=previous.before, after=current.after)
    if isinstance(previous, TimelineTrackOrderChange) and isinstance(
        current, TimelineTrackOrderChange
    ):
        if previous.timeline_id != current.timeline_id:
            raise ValueError(
                "Consecutive Track order changes must keep Timeline identity"
            )
        if previous.after != current.before:
            raise ValueError("Consecutive Timeline changes must have a continuous state")
        return TimelineTrackOrderChange(
            timeline_id=previous.timeline_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, TimelineTrackStructureChange) and isinstance(
        current, TimelineTrackStructureChange
    ):
        if previous.timeline_id != current.timeline_id:
            raise ValueError(
                "Consecutive Track structure changes must keep Timeline identity"
            )
        if previous.after != current.before:
            raise ValueError("Consecutive Timeline changes must have a continuous state")
        return TimelineTrackStructureChange(
            timeline_id=previous.timeline_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, ProgramSettingsChange) and isinstance(
        current, ProgramSettingsChange
    ):
        if previous.after != current.before:
            raise ValueError("Consecutive settings changes must have a continuous state")
        return ProgramSettingsChange(
            sequence_id=previous.sequence_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, AssetCollectionChange) and isinstance(
        current, AssetCollectionChange
    ):
        if previous.project_id != current.project_id:
            raise ValueError("Asset changes must keep Project identity")
        if previous.after != current.before:
            raise ValueError("Consecutive Asset changes must have a continuous state")
        return AssetCollectionChange(
            project_id=previous.project_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, SequenceMarkerCollectionChange) and isinstance(
        current, SequenceMarkerCollectionChange
    ):
        if previous.sequence_id != current.sequence_id:
            raise ValueError("Marker changes must keep Sequence identity")
        if previous.after != current.before:
            raise ValueError("Consecutive marker changes must have a continuous state")
        return SequenceMarkerCollectionChange(
            sequence_id=previous.sequence_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, SequenceMainTrackChange) and isinstance(
        current, SequenceMainTrackChange
    ):
        if previous.sequence_id != current.sequence_id:
            raise ValueError("Main Track changes must keep Sequence identity")
        if previous.after != current.before:
            raise ValueError("Consecutive Main Track changes must be continuous")
        return SequenceMainTrackChange(
            sequence_id=previous.sequence_id,
            before=previous.before,
            after=current.after,
        )
    raise ValueError("Only changes from the same closed family can be merged")


@dataclass(frozen=True, slots=True, init=False)
class ProjectChangeSet:
    application_order: tuple[ProjectChange, ...]
    canonical_changes: tuple[ProjectChange, ...]

    def __init__(self, application_order: Sequence[ProjectChange]) -> None:
        values = _require_ordered_sequence(
            application_order,
            field_name="application_order",
        )
        normalized: list[ProjectChange] = []
        seen_targets: set[tuple[str, EntityId]] = set()

        for change in values:
            if not isinstance(
                change,
                (
                    TimelineGraphChange,
                    TimelineTrackOrderChange,
                    TimelineTrackStructureChange,
                    ProgramSettingsChange,
                    AssetCollectionChange,
                    SequenceMarkerCollectionChange,
                    SequenceMainTrackChange,
                ),
            ):
                raise TypeError("ProjectChangeSet accepts only closed Project changes")
            if change.is_no_op:
                continue

            target = change.canonical_target
            if normalized and normalized[-1].canonical_target == target:
                merged = _merge_changes(normalized[-1], change)
                if merged is None or merged.is_no_op:
                    normalized.pop()
                    if not any(
                        value.canonical_target == target
                        for value in normalized
                    ):
                        seen_targets.remove(target)
                else:
                    normalized[-1] = merged
                continue
            # A Move to a new Track creates its destination before the graph
            # move and removes emptied sources afterwards. These two structure
            # changes bracket the graph and must retain their application order
            # (including during Undo); merging them would remove a nonempty
            # source or reference a destination that does not exist yet.
            structure_after_move = (
                isinstance(change, TimelineTrackStructureChange)
                and len(normalized) in (2, 3)
                and isinstance(normalized[0], TimelineTrackStructureChange)
                and isinstance(normalized[1], TimelineGraphChange)
                and normalized[0].timeline_id == change.timeline_id
                and normalized[1].timeline_id == change.timeline_id
                and (
                    len(normalized) == 2
                    or isinstance(normalized[2], SequenceMainTrackChange)
                )
            )
            if target in seen_targets and not structure_after_move:
                raise ValueError(
                    "Repeated Project change targets must be consecutive for normalization"
                )
            normalized.append(change)
            seen_targets.add(target)

        application_values = tuple(normalized)
        canonical_values = tuple(
            sorted(application_values, key=lambda value: value.canonical_target)
        )
        object.__setattr__(self, "application_order", application_values)
        object.__setattr__(self, "canonical_changes", canonical_values)

    @property
    def is_no_op(self) -> bool:
        return not self.application_order


def _validate_change_correlation(
    *,
    project_id: EntityId,
    sequence_id: EntityId,
    graph_id: EntityId | None,
    changes: ProjectChangeSet,
) -> EntityId | None:
    asset_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, AssetCollectionChange)
    )
    timeline_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(
            change,
            (
                TimelineGraphChange,
                TimelineTrackOrderChange,
                TimelineTrackStructureChange,
            ),
        )
    )
    settings_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, ProgramSettingsChange)
    )
    marker_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, SequenceMarkerCollectionChange)
    )
    main_track_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, SequenceMainTrackChange)
    )
    if any(change.sequence_id != sequence_id for change in settings_changes):
        raise ValueError("Settings changes must match the correlated Sequence")
    if any(change.sequence_id != sequence_id for change in marker_changes):
        raise ValueError("Marker changes must match the correlated Sequence")
    if any(change.sequence_id != sequence_id for change in main_track_changes):
        raise ValueError("Main Track changes must match the correlated Sequence")
    if any(change.project_id != project_id for change in asset_changes):
        raise ValueError("Asset changes must match the correlated Project")

    if timeline_changes:
        if graph_id is None:
            raise ValueError("graph_id is required for Timeline graph changes")
        resolved_graph_id = validate_entity_id(graph_id)
        if any(change.timeline_id != resolved_graph_id for change in timeline_changes):
            raise ValueError("Timeline changes must match the correlated graph")
        return resolved_graph_id
    if graph_id is not None:
        raise ValueError("graph_id must be omitted when no Timeline graph changes exist")
    return None


@dataclass(frozen=True, slots=True)
class ProjectMutationTransaction:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId | None
    expected_project_revision: int
    transaction_id: EntityId
    name: str
    impact_summary: tuple[str, ...]
    origin: ProjectMutationOrigin
    changes: ProjectChangeSet

    def __post_init__(self) -> None:
        session_id = validate_entity_id(self.session_id)
        project_id = validate_entity_id(self.project_id)
        sequence_id = validate_entity_id(self.sequence_id)
        transaction_id = validate_entity_id(self.transaction_id)
        revision = _require_non_negative_int(
            self.expected_project_revision,
            field_name="expected_project_revision",
        )
        name = _require_string(self.name, field_name="name")
        summary = _require_ordered_sequence(
            self.impact_summary,
            field_name="impact_summary",
        )
        if any(not isinstance(item, str) for item in summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")
        if not isinstance(self.changes, ProjectChangeSet):
            raise TypeError("changes must be a ProjectChangeSet")
        graph_id = _validate_change_correlation(
            project_id=project_id,
            sequence_id=sequence_id,
            graph_id=self.graph_id,
            changes=self.changes,
        )

        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "project_id", project_id)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "graph_id", graph_id)
        object.__setattr__(self, "expected_project_revision", revision)
        object.__setattr__(self, "transaction_id", transaction_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "impact_summary", summary)

    @property
    def is_no_op(self) -> bool:
        return self.changes.is_no_op


@dataclass(frozen=True, slots=True)
class ProjectHistoryEntry:
    entry_id: EntityId
    transaction_id: EntityId
    name: str
    impact_summary: tuple[str, ...]
    origin: ProjectMutationOrigin
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId | None
    change_set: ProjectChangeSet
    committed_from_revision: int
    committed_to_revision: int

    def __post_init__(self) -> None:
        entry_id = validate_entity_id(self.entry_id)
        transaction_id = validate_entity_id(self.transaction_id)
        project_id = validate_entity_id(self.project_id)
        sequence_id = validate_entity_id(self.sequence_id)
        name = _require_string(self.name, field_name="name")
        summary = _require_ordered_sequence(
            self.impact_summary,
            field_name="impact_summary",
        )
        if any(not isinstance(item, str) for item in summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")
        if not isinstance(self.change_set, ProjectChangeSet):
            raise TypeError("change_set must be a ProjectChangeSet")
        if self.change_set.is_no_op:
            raise ValueError("A no-op transaction cannot become a history entry")
        graph_id = _validate_change_correlation(
            project_id=project_id,
            sequence_id=sequence_id,
            graph_id=self.graph_id,
            changes=self.change_set,
        )
        from_revision = _require_non_negative_int(
            self.committed_from_revision,
            field_name="committed_from_revision",
        )
        to_revision = _require_non_negative_int(
            self.committed_to_revision,
            field_name="committed_to_revision",
        )
        if to_revision != from_revision + 1:
            raise ValueError("A committed history entry must advance revision exactly once")

        object.__setattr__(self, "entry_id", entry_id)
        object.__setattr__(self, "transaction_id", transaction_id)
        object.__setattr__(self, "project_id", project_id)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "graph_id", graph_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "impact_summary", summary)
        object.__setattr__(self, "committed_from_revision", from_revision)
        object.__setattr__(self, "committed_to_revision", to_revision)

    @property
    def changes(self) -> tuple[ProjectChange, ...]:
        return self.change_set.canonical_changes

    @property
    def changes_in_application_order(self) -> tuple[ProjectChange, ...]:
        return self.change_set.application_order


@dataclass(frozen=True, slots=True, init=False)
class ProjectHistoryState:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    entries: tuple[ProjectHistoryEntry, ...]
    cursor: int

    def __init__(
        self,
        *,
        session_id: EntityId,
        project_id: EntityId,
        sequence_id: EntityId,
        entries: Sequence[ProjectHistoryEntry] = (),
        cursor: int = 0,
    ) -> None:
        resolved_session_id = validate_entity_id(session_id)
        resolved_project_id = validate_entity_id(project_id)
        resolved_sequence_id = validate_entity_id(sequence_id)
        entry_values = _require_ordered_sequence(entries, field_name="entries")
        resolved_cursor = _require_non_negative_int(cursor, field_name="cursor")
        if resolved_cursor > len(entry_values):
            raise ValueError("cursor must be within the history entry range")

        entry_ids: set[EntityId] = set()
        for entry in entry_values:
            if not isinstance(entry, ProjectHistoryEntry):
                raise TypeError("entries must contain ProjectHistoryEntry values")
            if entry.project_id != resolved_project_id:
                raise ValueError("History entries must match the history Project")
            if entry.sequence_id != resolved_sequence_id:
                raise ValueError("History entries must match the history Sequence")
            if entry.entry_id in entry_ids:
                raise ValueError("History entry IDs must be unique")
            entry_ids.add(entry.entry_id)

        object.__setattr__(self, "session_id", resolved_session_id)
        object.__setattr__(self, "project_id", resolved_project_id)
        object.__setattr__(self, "sequence_id", resolved_sequence_id)
        object.__setattr__(self, "entries", entry_values)
        object.__setattr__(self, "cursor", resolved_cursor)

    @property
    def can_undo(self) -> bool:
        return self.cursor > 0

    @property
    def can_redo(self) -> bool:
        return self.cursor < len(self.entries)

    def append(self, entry: ProjectHistoryEntry) -> ProjectHistoryState:
        if not isinstance(entry, ProjectHistoryEntry):
            raise TypeError("entry must be a ProjectHistoryEntry")
        next_entries = (*self.entries[: self.cursor], entry)
        return ProjectHistoryState(
            session_id=self.session_id,
            project_id=self.project_id,
            sequence_id=self.sequence_id,
            entries=next_entries,
            cursor=len(next_entries),
        )

    def after_undo(self) -> ProjectHistoryState:
        if not self.can_undo:
            raise ValueError("nothing_to_undo")
        return ProjectHistoryState(
            session_id=self.session_id,
            project_id=self.project_id,
            sequence_id=self.sequence_id,
            entries=self.entries,
            cursor=self.cursor - 1,
        )

    def after_redo(self) -> ProjectHistoryState:
        if not self.can_redo:
            raise ValueError("nothing_to_redo")
        return ProjectHistoryState(
            session_id=self.session_id,
            project_id=self.project_id,
            sequence_id=self.sequence_id,
            entries=self.entries,
            cursor=self.cursor + 1,
        )


class ProjectEditingErrorCode(str, Enum):
    NOTHING_TO_UNDO = "nothing_to_undo"
    NOTHING_TO_REDO = "nothing_to_redo"
    SESSION_STALE = "session_stale"
    PROJECT_STALE = "project_stale"
    TARGET_STALE = "target_stale"
    MUTATION_CONFLICT = "mutation_conflict"
    HISTORY_CONFLICT = "history_conflict"
    INVALID_TRANSACTION = "invalid_transaction"
    TRANSACTION_FAILED = "transaction_failed"


@dataclass(frozen=True, slots=True)
class ProjectEditingError:
    code: ProjectEditingErrorCode
    message: str
    details: FrozenJSONDict

    def __post_init__(self) -> None:
        if not isinstance(self.code, ProjectEditingErrorCode):
            raise TypeError("code must be a ProjectEditingErrorCode")
        _require_string(self.message, field_name="message")
        if not isinstance(self.details, FrozenJSONDict):
            raise TypeError("details must be a FrozenJSONDict")

    @classmethod
    def from_details(
        cls,
        code: ProjectEditingErrorCode,
        message: str,
        details: Mapping[str, object] | None = None,
    ) -> ProjectEditingError:
        source = dict(details or {})
        _validate_finite_error_details(source, path="details")
        frozen = freeze_json(source)
        if not isinstance(frozen, FrozenJSONDict):
            raise AssertionError("Project error details must be an object")
        return cls(code=code, message=message, details=frozen)


class ProjectEditStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ProjectEditResult:
    status: ProjectEditStatus
    transaction_id: EntityId | None = None
    entry_id: EntityId | None = None
    error: ProjectEditingError | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ProjectEditStatus):
            raise TypeError("status must be a ProjectEditStatus")
        if self.error is not None and not isinstance(
            self.error, ProjectEditingError
        ):
            raise TypeError("error must be a ProjectEditingError")
        if self.transaction_id is not None:
            object.__setattr__(
                self,
                "transaction_id",
                validate_entity_id(self.transaction_id),
            )
        if self.status == ProjectEditStatus.COMMITTED:
            if self.entry_id is None or self.error is not None:
                raise ValueError("COMMITTED requires entry_id and no error")
            object.__setattr__(self, "entry_id", validate_entity_id(self.entry_id))
        elif self.status == ProjectEditStatus.REJECTED:
            if self.error is None or self.entry_id is not None:
                raise ValueError("REJECTED requires an error and no entry_id")
        elif self.entry_id is not None or self.error is not None:
            raise ValueError("NO_OP and CANCELLED cannot carry entry or error")


@dataclass(frozen=True, slots=True)
class PreparedProjectCommit:
    session_id: EntityId
    base_state_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId | None
    expected_project_revision: int
    prepare_id: EntityId
    transaction_id: EntityId
    next_candidate: _TargetProject
    next_candidate_snapshot: ProjectSemanticSnapshot
    next_project_revision: int
    next_history: ProjectHistoryState

    def __post_init__(self) -> None:
        session_id = validate_entity_id(self.session_id)
        base_state_id = validate_entity_id(self.base_state_id)
        project_id = validate_entity_id(self.project_id)
        sequence_id = validate_entity_id(self.sequence_id)
        graph_id = (
            None if self.graph_id is None else validate_entity_id(self.graph_id)
        )
        prepare_id = validate_entity_id(self.prepare_id)
        transaction_id = validate_entity_id(self.transaction_id)
        if not isinstance(self.next_candidate, _TargetProject):
            raise TypeError("next_candidate must be a target Project")
        if not isinstance(self.next_candidate_snapshot, ProjectSemanticSnapshot):
            raise TypeError(
                "next_candidate_snapshot must be a Core ProjectSemanticSnapshot"
            )
        if (
            create_project_semantic_snapshot(self.next_candidate)
            != self.next_candidate_snapshot
        ):
            raise ValueError(
                "next_candidate_snapshot must match the prepared target Project"
            )
        expected_revision = _require_non_negative_int(
            self.expected_project_revision,
            field_name="expected_project_revision",
        )
        next_revision = _require_non_negative_int(
            self.next_project_revision,
            field_name="next_project_revision",
        )
        if next_revision != expected_revision + 1:
            raise ValueError("Prepared commit must advance Project revision exactly once")
        if not isinstance(self.next_history, ProjectHistoryState):
            raise TypeError("next_history must be a ProjectHistoryState")
        if (
            self.next_history.session_id != session_id
            or self.next_history.project_id != project_id
            or self.next_history.sequence_id != sequence_id
        ):
            raise ValueError("Prepared history must match exact commit correlation")
        if (
            self.next_candidate.id != project_id
            or self.next_candidate.sequence.id != sequence_id
        ):
            raise ValueError("Prepared candidate must match exact commit correlation")
        if (
            graph_id is not None
            and self.next_candidate.timeline.id != graph_id
        ):
            raise ValueError("Prepared candidate graph must match commit correlation")

        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "base_state_id", base_state_id)
        object.__setattr__(self, "project_id", project_id)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "graph_id", graph_id)
        object.__setattr__(self, "expected_project_revision", expected_revision)
        object.__setattr__(self, "prepare_id", prepare_id)
        object.__setattr__(self, "transaction_id", transaction_id)
        object.__setattr__(self, "next_project_revision", next_revision)

    @property
    def acceptance_key(self) -> tuple[EntityId, EntityId, EntityId, int, EntityId]:
        return (
            self.session_id,
            self.base_state_id,
            self.project_id,
            self.expected_project_revision,
            self.prepare_id,
        )
