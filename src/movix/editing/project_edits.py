from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias
from uuid import uuid4

from movix.core import (
    AVClipLink,
    EntityId,
    Time,
    Timeline,
)
from movix.core._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
)
from movix.core._sequence_program import ProgramSettings
from movix.core._sequence_program_mutation import replace_program_settings

from ._project_history import (
    ProgramSettingsChange,
    ProjectChange,
    ProjectChangeSet,
    ProjectMutationTransaction,
    TimelineGraphChange,
    TimelineGraphParticipantState,
)
from ._project_semantics import clone_project_candidate
from ._snapshots import AVClipLinkSnapshot, ClipSnapshot, PlacedClipSnapshot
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
class ReplaceProgramSettingsEdit:
    program_settings: ProgramSettings

    def __post_init__(self) -> None:
        if not isinstance(self.program_settings, ProgramSettings):
            raise TypeError("program_settings must be a ProgramSettings")


ProjectEditOperation: TypeAlias = (
    MoveClipEdit
    | TrimClipStartEdit
    | TrimClipEndEdit
    | DeleteClipEdit
    | SplitClipEdit
    | ReplaceProgramSettingsEdit
)


_OPERATION_TYPES = (
    MoveClipEdit,
    TrimClipStartEdit,
    TrimClipEndEdit,
    DeleteClipEdit,
    SplitClipEdit,
    ReplaceProgramSettingsEdit,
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


def _build_project_mutation_transaction(
    *,
    candidate: LegacyV02SequenceProgramCandidate,
    session_id: EntityId,
    project_revision: int,
    request: ProjectEditRequest,
    transaction_id: EntityId,
) -> ProjectMutationTransaction:
    working = clone_project_candidate(candidate)
    family_order: list[str] = []

    for operation in request.operations:
        if isinstance(operation, ReplaceProgramSettingsEdit):
            if "settings" not in family_order:
                family_order.append("settings")
            working = replace_program_settings(
                candidate=working,
                project_id=working.project_id,
                sequence_id=working.sequence_id,
                timeline_id=working.timeline_id,
                before_program_settings=working.program_settings,
                after_program_settings=operation.program_settings,
            )
        else:
            if "graph" not in family_order:
                family_order.append("graph")
            _apply_graph_operation(working, operation)

    graph_change = _graph_change(candidate, working)
    settings_change = (
        None
        if candidate.program_settings == working.program_settings
        else ProgramSettingsChange(
            sequence_id=candidate.sequence_id,
            before=candidate.program_settings,
            after=working.program_settings,
        )
    )
    changes_by_family: dict[str, ProjectChange | None] = {
        "graph": graph_change,
        "settings": settings_change,
    }
    changes = ProjectChangeSet(
        tuple(
            change
            for family in family_order
            if (change := changes_by_family[family]) is not None
        )
    )
    return ProjectMutationTransaction(
        session_id=session_id,
        project_id=candidate.project_id,
        sequence_id=candidate.sequence_id,
        graph_id=candidate.timeline_id if graph_change is not None else None,
        expected_project_revision=project_revision,
        transaction_id=transaction_id,
        name=request.name,
        impact_summary=request.impact_summary,
        origin=request.origin,
        changes=changes,
    )


def _apply_graph_operation(
    candidate: LegacyV02SequenceProgramCandidate,
    operation: MoveClipEdit | TrimClipStartEdit | TrimClipEndEdit | DeleteClipEdit | SplitClipEdit,
) -> None:
    timeline = candidate.project.get_timeline(candidate.timeline_id)
    link = timeline.find_av_clip_link_for_clip(operation.clip_id)
    editor = candidate.project.edit_timeline(candidate.timeline_id)

    if isinstance(operation, MoveClipEdit):
        if link is None:
            editor.move(
                operation.clip_id,
                new_start=operation.new_start,
                target_track_id=operation.target_track_id,
            )
            return
        video_track_id = (
            operation.target_track_id
            if operation.clip_id == link.video_clip_id
            else None
        )
        audio_track_id = (
            operation.target_track_id
            if operation.clip_id == link.audio_clip_id
            else None
        )
        editor.move_linked_av(
            link.id,
            new_start=operation.new_start,
            target_video_track_id=video_track_id,
            target_audio_track_id=audio_track_id,
        )
        return
    if isinstance(operation, TrimClipStartEdit):
        if link is None:
            editor.trim_start(operation.clip_id, operation.new_start)
        else:
            editor.trim_linked_av_start(link.id, operation.new_start)
        return
    if isinstance(operation, TrimClipEndEdit):
        if link is None:
            editor.trim_end(operation.clip_id, operation.new_end)
        else:
            editor.trim_linked_av_end(link.id, operation.new_end)
        return
    if isinstance(operation, DeleteClipEdit):
        if link is None:
            editor.delete_clip(operation.clip_id)
        else:
            editor.delete_linked_av(link.id)
        return
    if isinstance(operation, SplitClipEdit):
        if link is None:
            editor.split(operation.clip_id, operation.at)
        else:
            editor.split_linked_av(link.id, operation.at)
        return
    raise AssertionError("closed ProjectEditOperation union was not exhausted")


def _graph_change(
    before_candidate: LegacyV02SequenceProgramCandidate,
    after_candidate: LegacyV02SequenceProgramCandidate,
) -> TimelineGraphChange | None:
    before_timeline = before_candidate.project.get_timeline(before_candidate.timeline_id)
    after_timeline = after_candidate.project.get_timeline(after_candidate.timeline_id)
    before_clips = _placed_clips(before_timeline)
    after_clips = _placed_clips(after_timeline)
    before_links = _links(before_timeline)
    after_links = _links(after_timeline)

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
    for link in (*before_links.values(), *after_links.values()):
        if (
            link.link_id in participant_link_ids
            or link.video_clip_id in participant_clip_ids
            or link.audio_clip_id in participant_clip_ids
        ):
            participant_link_ids.add(link.link_id)
            participant_clip_ids.update((link.video_clip_id, link.audio_clip_id))

    if not participant_clip_ids and not participant_link_ids:
        return None
    before = TimelineGraphParticipantState(
        timeline_id=before_candidate.timeline_id,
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
    )
    after = TimelineGraphParticipantState(
        timeline_id=after_candidate.timeline_id,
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
    )
    return TimelineGraphChange(before=before, after=after)


def _placed_clips(timeline: Timeline) -> dict[EntityId, PlacedClipSnapshot]:
    return {
        item.id: PlacedClipSnapshot(track.id, ClipSnapshot.from_item(item))
        for track in timeline.tracks
        for item in track.items
    }


def _links(timeline: Timeline) -> dict[EntityId, AVClipLinkSnapshot]:
    return {
        link.id: AVClipLinkSnapshot.from_link(link)
        for link in timeline.av_clip_links
        if isinstance(link, AVClipLink)
    }
