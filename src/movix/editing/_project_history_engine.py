from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeAlias

from movix.core import (
    AVClipLink,
    CoreError,
    EntityId,
    ErrorCode,
    Track,
    TrackKind,
)
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._target_project import _TargetProject
from movix.core._target_timeline import _TargetTimeline
from movix.core._validation import validate_entity_id

from ._project_history import (
    AssetCollectionChange,
    PreparedProjectCommit,
    ProgramSettingsChange,
    ProjectChange,
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryEntry,
    ProjectHistoryState,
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


ProjectPreparationResult: TypeAlias = PreparedProjectCommit | ProjectEditResult


@dataclass(frozen=True, slots=True)
class _EngineRejection(Exception):
    code: ProjectEditingErrorCode
    message: str
    details: Mapping[str, object]


def prepare_project_execute(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    transaction: ProjectMutationTransaction,
    entry_id: EntityId,
    prepare_id: EntityId,
) -> ProjectPreparationResult:
    """Purely prepare one execute without publishing or consuming the result."""
    transaction_id = (
        transaction.transaction_id
        if isinstance(transaction, ProjectMutationTransaction)
        else None
    )
    common_error = _validate_common_correlation(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        prepare_id=prepare_id,
        transaction_id=transaction_id,
    )
    if common_error is not None:
        return common_error
    if not isinstance(transaction, ProjectMutationTransaction):
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "Transaction must be a ProjectMutationTransaction",
            {"value_type": type(transaction).__name__},
        )

    correlation_error = _validate_transaction_correlation(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=session_id,
        transaction=transaction,
    )
    if correlation_error is not None:
        return correlation_error
    try:
        validate_entity_id(entry_id)
    except CoreError as error:
        return _reject_core(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "History entry identity is invalid",
            error,
            transaction_id=transaction.transaction_id,
        )

    if transaction.is_no_op:
        return ProjectEditResult(
            status=ProjectEditStatus.NO_OP,
            transaction_id=transaction.transaction_id,
        )

    try:
        next_candidate = clone_target_project(candidate)
        for change in transaction.changes.application_order:
            next_candidate = _apply_change(
                next_candidate,
                change,
                forward=True,
                conflict_code=ProjectEditingErrorCode.MUTATION_CONFLICT,
                invalid_code=ProjectEditingErrorCode.INVALID_TRANSACTION,
            )
        next_candidate.validate()
    except _EngineRejection as rejection:
        return _reject(
            rejection.code,
            rejection.message,
            rejection.details,
            transaction_id=transaction.transaction_id,
        )
    except CoreError as error:
        return _reject_core(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Core or Sequence Model rejected the execute candidate",
            error,
            transaction_id=transaction.transaction_id,
        )
    except (TypeError, ValueError) as error:
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "Transaction could not be normalized into a history entry",
            {"reason": "invalid_transaction_shape", "exception_type": type(error).__name__},
            transaction_id=transaction.transaction_id,
        )

    if create_project_semantic_snapshot(
        next_candidate
    ) == create_project_semantic_snapshot(candidate):
        return ProjectEditResult(
            status=ProjectEditStatus.NO_OP,
            transaction_id=transaction.transaction_id,
        )

    entry = ProjectHistoryEntry(
        entry_id=entry_id,
        transaction_id=transaction.transaction_id,
        name=transaction.name,
        impact_summary=transaction.impact_summary,
        origin=transaction.origin,
        project_id=transaction.project_id,
        sequence_id=transaction.sequence_id,
        graph_id=transaction.graph_id,
        change_set=transaction.changes,
        committed_from_revision=project_revision,
        committed_to_revision=project_revision + 1,
    )
    try:
        next_history = history.append(entry)
    except (TypeError, ValueError) as error:
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "Transaction produced an invalid history entry",
            {"reason": "invalid_history_entry", "exception_type": type(error).__name__},
            transaction_id=transaction.transaction_id,
        )
    return _prepared(
        candidate=next_candidate,
        history=next_history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        graph_id=transaction.graph_id,
        prepare_id=prepare_id,
        transaction_id=transaction.transaction_id,
    )


def prepare_project_undo(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    prepare_id: EntityId,
) -> ProjectPreparationResult:
    """Purely prepare the entry before the cursor in inverse domain order."""
    common_error = _validate_common_correlation(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        prepare_id=prepare_id,
        transaction_id=None,
    )
    if common_error is not None:
        return common_error
    if not history.can_undo:
        return _reject(
            ProjectEditingErrorCode.NOTHING_TO_UNDO,
            "No Project history entry is available to undo",
            {"cursor": history.cursor, "entry_count": len(history.entries)},
        )
    entry = history.entries[history.cursor - 1]
    entry_error = _validate_entry_correlation(candidate, history, entry)
    if entry_error is not None:
        return entry_error
    return _prepare_replay(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        prepare_id=prepare_id,
        entry=entry,
        undo=True,
    )


def prepare_project_redo(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    prepare_id: EntityId,
) -> ProjectPreparationResult:
    """Purely prepare the entry at the cursor in recorded domain order."""
    common_error = _validate_common_correlation(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        prepare_id=prepare_id,
        transaction_id=None,
    )
    if common_error is not None:
        return common_error
    if not history.can_redo:
        return _reject(
            ProjectEditingErrorCode.NOTHING_TO_REDO,
            "No Project history entry is available to redo",
            {"cursor": history.cursor, "entry_count": len(history.entries)},
        )
    entry = history.entries[history.cursor]
    entry_error = _validate_entry_correlation(candidate, history, entry)
    if entry_error is not None:
        return entry_error
    return _prepare_replay(
        candidate=candidate,
        history=history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        prepare_id=prepare_id,
        entry=entry,
        undo=False,
    )


def _prepare_replay(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    prepare_id: EntityId,
    entry: ProjectHistoryEntry,
    undo: bool,
) -> ProjectPreparationResult:
    try:
        next_candidate = clone_target_project(candidate)
        ordered_changes = entry.changes_in_application_order
        replay_changes = reversed(ordered_changes) if undo else ordered_changes
        for change in replay_changes:
            next_candidate = _apply_change(
                next_candidate,
                change,
                forward=not undo,
                conflict_code=ProjectEditingErrorCode.HISTORY_CONFLICT,
                invalid_code=ProjectEditingErrorCode.TRANSACTION_FAILED,
            )
        next_candidate.validate()
    except _EngineRejection as rejection:
        return _reject(
            rejection.code,
            rejection.message,
            rejection.details,
            transaction_id=entry.transaction_id,
        )
    except CoreError as error:
        return _reject_core(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Core or Sequence Model rejected the history replay candidate",
            error,
            transaction_id=entry.transaction_id,
        )

    if create_project_semantic_snapshot(
        next_candidate
    ) == create_project_semantic_snapshot(candidate):
        return _reject(
            ProjectEditingErrorCode.HISTORY_CONFLICT,
            "History replay would not change the complete Project candidate",
            {"reason": "history_replay_no_op", "entry_id": entry.entry_id},
            transaction_id=entry.transaction_id,
        )
    next_history = history.after_undo() if undo else history.after_redo()
    return _prepared(
        candidate=next_candidate,
        history=next_history,
        project_revision=project_revision,
        session_id=session_id,
        base_state_id=base_state_id,
        graph_id=entry.graph_id,
        prepare_id=prepare_id,
        transaction_id=entry.transaction_id,
    )


def _apply_change(
    candidate: _TargetProject,
    change: ProjectChange,
    *,
    forward: bool,
    conflict_code: ProjectEditingErrorCode,
    invalid_code: ProjectEditingErrorCode,
) -> _TargetProject:
    if isinstance(change, AssetCollectionChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if candidate.id != change.project_id:
            raise _EngineRejection(
                ProjectEditingErrorCode.TARGET_STALE,
                "Asset change does not match the candidate Project",
                {"reason": "project_identity_mismatch"},
            )
        if candidate.assets != expected:
            raise _EngineRejection(
                conflict_code,
                "Current Project Assets do not match the declared expected state",
                {
                    "reason": "asset_collection_state_mismatch",
                    "project_id": change.project_id,
                },
            )
        candidate._replace_assets(target)
        return candidate
    if isinstance(change, ProgramSettingsChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if candidate.sequence.program_settings != expected:
            raise _EngineRejection(
                conflict_code,
                "Current ProgramSettings do not match the declared expected state",
                {
                    "reason": "program_settings_state_mismatch",
                    "sequence_id": change.sequence_id,
                },
            )
        if change.sequence_id != candidate.sequence.id:
            raise _EngineRejection(
                ProjectEditingErrorCode.TARGET_STALE,
                "ProgramSettings change does not match the candidate Sequence",
                {"reason": "sequence_identity_mismatch"},
            )
        candidate._replace_program_settings(target)
        return candidate
    if isinstance(change, SequenceMarkerCollectionChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if change.sequence_id != candidate.sequence.id:
            raise _EngineRejection(
                ProjectEditingErrorCode.TARGET_STALE,
                "Marker change does not match the candidate Sequence",
                {"reason": "sequence_identity_mismatch"},
            )
        if candidate.sequence.markers != expected:
            raise _EngineRejection(
                conflict_code,
                "Current Sequence markers do not match the declared expected state",
                {
                    "reason": "sequence_markers_state_mismatch",
                    "sequence_id": change.sequence_id,
                },
            )
        candidate._replace_sequence_markers(target)
        return candidate
    if isinstance(change, SequenceMainTrackChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if change.sequence_id != candidate.sequence.id:
            raise _EngineRejection(
                ProjectEditingErrorCode.TARGET_STALE,
                "Main Track change does not match the candidate Sequence",
                {"reason": "sequence_identity_mismatch"},
            )
        if candidate.sequence.main_video_track_id != expected:
            raise _EngineRejection(
                conflict_code,
                "Current main video Track does not match the declared state",
                {
                    "reason": "sequence_main_video_track_state_mismatch",
                    "sequence_id": change.sequence_id,
                },
            )
        candidate._replace_main_video_track(target)
        return candidate
    if isinstance(change, TimelineGraphChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        _validate_graph_participation(
            candidate,
            change,
            expected=expected,
            conflict_code=conflict_code,
            invalid_code=invalid_code,
        )
        _apply_timeline_target(candidate, change, target=target)
        return candidate
    if isinstance(change, TimelineTrackOrderChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        _validate_track_order_participation(
            candidate,
            change,
            expected=expected,
            conflict_code=conflict_code,
        )
        _apply_timeline_track_order(candidate, target=target)
        return candidate
    if isinstance(change, TimelineTrackStructureChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        _validate_track_structure_participation(
            candidate,
            change,
            expected=expected,
            conflict_code=conflict_code,
        )
        _apply_timeline_track_structure(candidate, target=target)
        return candidate
    raise _EngineRejection(
        invalid_code,
        "Project change family is not supported by the editing engine",
        {"reason": "unsupported_project_change", "value_type": type(change).__name__},
    )


def _validate_track_order_participation(
    candidate: _TargetProject,
    change: TimelineTrackOrderChange,
    *,
    expected: tuple[TrackSnapshot, ...],
    conflict_code: ProjectEditingErrorCode,
) -> None:
    if change.timeline_id != candidate.timeline.id:
        raise _EngineRejection(
            ProjectEditingErrorCode.TARGET_STALE,
            "Timeline Track order change does not match the candidate graph",
            {
                "reason": "timeline_identity_mismatch",
                "expected_graph_id": candidate.timeline.id,
                "change_graph_id": change.timeline_id,
            },
        )
    current = tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(candidate.timeline.tracks)
    )
    if current != expected:
        raise _EngineRejection(
            conflict_code,
            "Current Timeline Track order does not match the expected side",
            {
                "reason": "timeline_track_order_state_mismatch",
                "timeline_id": candidate.timeline.id,
            },
        )


def _apply_timeline_track_order(
    candidate: _TargetProject,
    *,
    target: tuple[TrackSnapshot, ...],
) -> None:
    editor = candidate.edit_timeline(candidate.timeline.id)
    track_ids_by_kind: dict[object, list[EntityId]] = {}
    for track in target:
        track_ids_by_kind.setdefault(track.kind, []).append(track.track_id)
    for track_ids in track_ids_by_kind.values():
        for target_ordinal, track_id in enumerate(track_ids):
            editor.reorder_track(track_id, target_ordinal)
    current = tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(candidate.timeline.tracks)
    )
    if current != target:
        raise _EngineRejection(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Core Track reorder did not produce the declared target order",
            {
                "reason": "timeline_track_order_apply_mismatch",
                "timeline_id": candidate.timeline.id,
            },
        )


def _validate_track_structure_participation(
    candidate: _TargetProject,
    change: TimelineTrackStructureChange,
    *,
    expected: tuple[TrackSnapshot, ...],
    conflict_code: ProjectEditingErrorCode,
) -> None:
    if change.timeline_id != candidate.timeline.id:
        raise _EngineRejection(
            conflict_code,
            "Timeline Track structure change does not match target Timeline",
            {
                "reason": "timeline_identity_mismatch",
                "expected_graph_id": candidate.timeline.id,
                "change_graph_id": change.timeline_id,
            },
        )
    current = tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(candidate.timeline.tracks)
    )
    if current != expected:
        raise _EngineRejection(
            conflict_code,
            "Current Timeline Track structure does not match the expected side",
            {
                "reason": "timeline_track_structure_state_mismatch",
                "timeline_id": candidate.timeline.id,
            },
        )


def _apply_timeline_track_structure(
    candidate: _TargetProject,
    *,
    target: tuple[TrackSnapshot, ...],
) -> None:
    editor = candidate.edit_timeline(candidate.timeline.id)
    target_track_ids = {t.track_id for t in target}
    current_track_ids = [t.id for t in candidate.timeline.tracks]

    for track_id in current_track_ids:
        if track_id not in target_track_ids:
            editor.remove_track(track_id)

    for target_index, t in enumerate(target):
        existing = [track.id for track in candidate.timeline.tracks]
        if t.track_id not in existing:
            editor.add_track(
                name=t.name,
                kind=t.kind,
                index=target_index,
                track_id=t.track_id,
                metadata=t.thaw_metadata(),
                locked=t.locked,
                sync_locked=t.sync_locked,
                muted=t.muted,
                soloed=t.soloed,
            )

    track_ids_by_kind: dict[object, list[EntityId]] = {}
    for track in target:
        track_ids_by_kind.setdefault(track.kind, []).append(track.track_id)
    for track_ids in track_ids_by_kind.values():
        for target_ordinal, track_id in enumerate(track_ids):
            editor.reorder_track(track_id, target_ordinal)

    for t in target:
        editor.rename_track(t.track_id, t.name)
        editor.set_track_sync_lock(t.track_id, t.sync_locked)
        if t.kind is TrackKind.AUDIO:
            editor.set_track_lock(t.track_id, False)
            editor.set_track_mute(t.track_id, t.muted)
            editor.set_track_solo(t.track_id, t.soloed)
        editor.set_track_lock(t.track_id, t.locked)

    current = tuple(
        TrackSnapshot.from_track(track, index)
        for index, track in enumerate(candidate.timeline.tracks)
    )
    if current != target:
        raise _EngineRejection(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Core Track structure change did not produce the declared target structure",
            {
                "reason": "timeline_track_structure_apply_mismatch",
                "timeline_id": candidate.timeline.id,
            },
        )


def _validate_graph_participation(
    candidate: _TargetProject,
    change: TimelineGraphChange,
    *,
    expected: TimelineGraphParticipantState,
    conflict_code: ProjectEditingErrorCode,
    invalid_code: ProjectEditingErrorCode,
) -> None:
    if change.timeline_id != candidate.timeline.id:
        raise _EngineRejection(
            ProjectEditingErrorCode.TARGET_STALE,
            "Timeline graph change does not match the candidate graph",
            {
                "reason": "timeline_identity_mismatch",
                "expected_graph_id": candidate.timeline.id,
                "change_graph_id": change.timeline_id,
            },
        )
    timeline = candidate.timeline
    before_clip_ids = {value.clip.clip_id for value in change.before.clips}
    after_clip_ids = {value.clip.clip_id for value in change.after.clips}
    participant_clip_ids = before_clip_ids | after_clip_ids
    before_link_ids = {value.link_id for value in change.before.links}
    after_link_ids = {value.link_id for value in change.after.links}
    participant_link_ids = before_link_ids | after_link_ids
    before_track_ids = {value.track_id for value in change.before.tracks}
    after_track_ids = {value.track_id for value in change.after.tracks}
    participant_track_ids = before_track_ids | after_track_ids
    expected_clips = {value.clip.clip_id: value for value in expected.clips}
    expected_links = {value.link_id: value for value in expected.links}
    expected_tracks = {value.track_id: value for value in expected.tracks}

    for track_id in participant_track_ids:
        current = _find_track_snapshot(timeline, track_id)
        if current != expected_tracks.get(track_id):
            raise _EngineRejection(
                conflict_code,
                "Current Timeline Track participation does not match the expected side",
                {
                    "reason": "timeline_track_state_mismatch",
                    "timeline_id": timeline.id,
                    "track_id": track_id,
                },
            )

    for clip_id in participant_clip_ids:
        current = _find_placed_clip(timeline, clip_id)
        if current != expected_clips.get(clip_id):
            raise _EngineRejection(
                conflict_code,
                "Current Timeline Clip participation does not match the expected side",
                {
                    "reason": "timeline_clip_state_mismatch",
                    "timeline_id": timeline.id,
                    "clip_id": clip_id,
                },
            )
        if current is not None:
            current_link = _find_link_for_clip(timeline, clip_id)
            if current_link is not None and current_link.id not in participant_link_ids:
                raise _EngineRejection(
                    invalid_code,
                    "Timeline graph change omits a linked companion dependency",
                    {
                        "reason": "linked_companion_missing",
                        "timeline_id": timeline.id,
                        "clip_id": clip_id,
                        "link_id": current_link.id,
                    },
                )

    for link_id in participant_link_ids:
        current_link = _find_link(timeline, link_id)
        current_snapshot = (
            None
            if current_link is None
            else _link_snapshot(current_link)
        )
        if current_snapshot != expected_links.get(link_id):
            raise _EngineRejection(
                conflict_code,
                "Current Timeline link participation does not match the expected side",
                {
                    "reason": "timeline_link_state_mismatch",
                    "timeline_id": timeline.id,
                    "link_id": link_id,
                },
            )

    for placed in (*change.before.clips, *change.after.clips):
        try:
            timeline.get_track(placed.track_id)
        except CoreError as error:
            raise _EngineRejection(
                invalid_code,
                "Timeline graph change references an unavailable Track",
                {
                    "reason": "track_identity_mismatch",
                    "timeline_id": timeline.id,
                    "track_id": placed.track_id,
                    "core_code": error.code.value,
                },
            ) from error


def _apply_timeline_target(
    candidate: _TargetProject,
    change: TimelineGraphChange,
    *,
    target: TimelineGraphParticipantState,
) -> None:
    project = candidate
    timeline = project.timeline
    participant_clip_ids = {
        value.clip.clip_id for value in (*change.before.clips, *change.after.clips)
    }
    participant_link_ids = {
        value.link_id for value in (*change.before.links, *change.after.links)
    }

    without_links = _TargetTimeline(
        id=timeline.id,
        name=timeline.name,
        tracks=timeline.tracks,
        metadata=timeline.metadata,
        av_clip_links=tuple(
            link for link in timeline.av_clip_links if link.id not in participant_link_ids
        ),
    )
    project._replace_timeline(without_links)

    without_clips = _TargetTimeline(
        id=without_links.id,
        name=without_links.name,
        tracks=tuple(
            Track(
                id=track.id,
                name=track.name,
                kind=track.kind,
                items=tuple(
                    item for item in track.items if item.id not in participant_clip_ids
                ),
                metadata=track.metadata,
                locked=track.locked,
                sync_locked=track.sync_locked,
                muted=track.muted,
                soloed=track.soloed,
            )
            for track in without_links.tracks
        ),
        metadata=without_links.metadata,
        av_clip_links=without_links.av_clip_links,
    )
    project._replace_timeline(without_clips)

    editor = project.edit_timeline(candidate.timeline.id)
    for track in target.tracks:
        editor.rename_track(track.track_id, track.name)
        editor.set_track_sync_lock(track.track_id, track.sync_locked)
        if track.kind is TrackKind.AUDIO:
            # Restore persistent Audio mix state before the final lock so a
            # snapshot that is both locked and muted/soloed round-trips.
            editor.set_track_lock(track.track_id, False)
            editor.set_track_mute(track.track_id, track.muted)
            editor.set_track_solo(track.track_id, track.soloed)
        editor.set_track_lock(track.track_id, track.locked)

    for placed in target.clips:
        snapshot = placed.clip
        metadata = snapshot.thaw_metadata()
        if snapshot.clip_type == "media":
            if (
                snapshot.asset_id is None
                or snapshot.stream_id is None
                or snapshot.source_range is None
                or snapshot.conform is None
            ):
                raise CoreError(
                    code=ErrorCode.INVALID_CLIP,
                    message="Media Clip snapshot is incomplete",
                    entity_id=snapshot.clip_id,
                    path="timeline_graph_change.clips",
                    details={"reason": "incomplete_media_clip_snapshot"},
                )
            editor.insert_media_clip(
                track_id=placed.track_id,
                asset_id=snapshot.asset_id,
                stream_id=snapshot.stream_id,
                at=snapshot.timeline_range.start,
                source_range=snapshot.source_range,
                name=snapshot.name,
                conform=snapshot.conform,
                clip_id=snapshot.clip_id,
                metadata=metadata,
                muted=snapshot.muted,
            )
        elif snapshot.clip_type == "text":
            if snapshot.text is None:
                raise CoreError(
                    code=ErrorCode.INVALID_CLIP,
                    message="Text Clip snapshot is incomplete",
                    entity_id=snapshot.clip_id,
                    path="timeline_graph_change.clips",
                    details={"reason": "incomplete_text_clip_snapshot"},
                )
            editor.insert_text_clip(
                track_id=placed.track_id,
                text=snapshot.text,
                timeline_range=snapshot.timeline_range,
                name=snapshot.name,
                clip_id=snapshot.clip_id,
                metadata=metadata,
            )
        else:
            raise AssertionError("Closed Clip snapshots only support media and text")

    for link in target.links:
        editor.link_av_clips(
            video_clip_id=link.video_clip_id,
            audio_clip_id=link.audio_clip_id,
            link_id=link.link_id,
        )


def _find_placed_clip(timeline: Timeline, clip_id: EntityId) -> PlacedClipSnapshot | None:
    for track in timeline.tracks:
        for item in track.items:
            if item.id == clip_id:
                return PlacedClipSnapshot(track.id, ClipSnapshot.from_item(item))
    return None


def _find_track_snapshot(timeline: Timeline, track_id: EntityId) -> TrackSnapshot | None:
    for index, track in enumerate(timeline.tracks):
        if track.id == track_id:
            return TrackSnapshot.from_track(track, index)
    return None


def _find_link_for_clip(timeline: Timeline, clip_id: EntityId) -> AVClipLink | None:
    for link in timeline.av_clip_links:
        if clip_id in (link.video_clip_id, link.audio_clip_id):
            return link
    return None


def _find_link(timeline: Timeline, link_id: EntityId) -> AVClipLink | None:
    for link in timeline.av_clip_links:
        if link.id == link_id:
            return link
    return None


def _link_snapshot(link: AVClipLink) -> AVClipLinkSnapshot:
    return AVClipLinkSnapshot.from_link(link)


def _validate_common_correlation(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    prepare_id: EntityId,
    transaction_id: EntityId | None,
) -> ProjectEditResult | None:
    try:
        validate_entity_id(session_id)
        validate_entity_id(base_state_id)
        validate_entity_id(prepare_id)
        if (
            isinstance(project_revision, bool)
            or not isinstance(project_revision, int)
            or project_revision < 0
        ):
            raise ValueError("project_revision must be a non-bool non-negative integer")
    except (CoreError, TypeError, ValueError) as error:
        details: dict[str, object] = {
            "reason": "invalid_prepare_correlation",
            "exception_type": type(error).__name__,
        }
        if isinstance(error, CoreError):
            details["core_code"] = error.code.value
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "Prepare correlation input is invalid",
            details,
            transaction_id=transaction_id,
        )
    if not isinstance(candidate, _TargetProject):
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "Candidate must be a target Project",
            {"value_type": type(candidate).__name__},
            transaction_id=transaction_id,
        )
    if not isinstance(history, ProjectHistoryState):
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "History must be a ProjectHistoryState",
            {"value_type": type(history).__name__},
            transaction_id=transaction_id,
        )
    if history.session_id != session_id:
        return _reject(
            ProjectEditingErrorCode.SESSION_STALE,
            "History does not belong to the exact Project Session",
            {
                "expected_session_id": session_id,
                "history_session_id": history.session_id,
            },
            transaction_id=transaction_id,
        )
    if candidate.id != history.project_id:
        return _reject(
            ProjectEditingErrorCode.PROJECT_STALE,
            "Candidate Project identity does not match history correlation",
            {
                "history_project_id": history.project_id,
                "candidate_project_id": candidate.id,
            },
            transaction_id=transaction_id,
        )
    sequence = candidate.sequence
    if sequence.id != history.sequence_id:
        return _reject(
            ProjectEditingErrorCode.TARGET_STALE,
            "Candidate Sequence identity does not match history correlation",
            {
                "history_sequence_id": history.sequence_id,
                "candidate_sequence_id": sequence.id,
            },
            transaction_id=transaction_id,
        )
    if (
        candidate.timeline.id != sequence.timeline_id
    ):
        return _reject(
            ProjectEditingErrorCode.TARGET_STALE,
            "Candidate graph identity is not the exact Sequence-owned graph",
            {
                "candidate_graph_id": candidate.timeline.id,
                "sequence_graph_id": sequence.timeline_id,
            },
            transaction_id=transaction_id,
        )
    try:
        candidate.validate()
    except CoreError as error:
        return _reject_core(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Current candidate failed complete Core or Sequence Model validation",
            error,
            transaction_id=transaction_id,
        )
    return None


def _validate_transaction_correlation(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    transaction: ProjectMutationTransaction,
) -> ProjectEditResult | None:
    if transaction.session_id != session_id:
        return _reject(
            ProjectEditingErrorCode.SESSION_STALE,
            "Transaction belongs to another Project Session",
            {
                "expected_session_id": session_id,
                "transaction_session_id": transaction.session_id,
            },
            transaction_id=transaction.transaction_id,
        )
    if (
        transaction.project_id != candidate.id
        or transaction.project_id != history.project_id
    ):
        return _reject(
            ProjectEditingErrorCode.PROJECT_STALE,
            "Transaction Project identity is stale",
            {
                "candidate_project_id": candidate.id,
                "transaction_project_id": transaction.project_id,
            },
            transaction_id=transaction.transaction_id,
        )
    if transaction.expected_project_revision != project_revision:
        return _reject(
            ProjectEditingErrorCode.PROJECT_STALE,
            "Transaction Project revision is stale",
            {
                "current_project_revision": project_revision,
                "expected_project_revision": transaction.expected_project_revision,
            },
            transaction_id=transaction.transaction_id,
        )
    if transaction.sequence_id != candidate.sequence.id:
        return _reject(
            ProjectEditingErrorCode.TARGET_STALE,
            "Transaction Sequence identity is stale",
            {
                "candidate_sequence_id": candidate.sequence.id,
                "transaction_sequence_id": transaction.sequence_id,
            },
            transaction_id=transaction.transaction_id,
        )
    if transaction.graph_id is not None and transaction.graph_id != candidate.timeline.id:
        return _reject(
            ProjectEditingErrorCode.TARGET_STALE,
            "Transaction graph identity is stale",
            {
                "candidate_graph_id": candidate.timeline.id,
                "transaction_graph_id": transaction.graph_id,
            },
            transaction_id=transaction.transaction_id,
        )
    return None


def _validate_entry_correlation(
    candidate: _TargetProject,
    history: ProjectHistoryState,
    entry: ProjectHistoryEntry,
) -> ProjectEditResult | None:
    if entry.project_id != candidate.id or entry.project_id != history.project_id:
        return _reject(
            ProjectEditingErrorCode.PROJECT_STALE,
            "History entry Project identity is stale",
            {"entry_id": entry.entry_id, "entry_project_id": entry.project_id},
            transaction_id=entry.transaction_id,
        )
    if entry.sequence_id != candidate.sequence.id:
        return _reject(
            ProjectEditingErrorCode.TARGET_STALE,
            "History entry Sequence identity is stale",
            {"entry_id": entry.entry_id, "entry_sequence_id": entry.sequence_id},
            transaction_id=entry.transaction_id,
        )
    if entry.graph_id is not None and entry.graph_id != candidate.timeline.id:
        return _reject(
            ProjectEditingErrorCode.TARGET_STALE,
            "History entry graph identity is stale",
            {"entry_id": entry.entry_id, "entry_graph_id": entry.graph_id},
            transaction_id=entry.transaction_id,
        )
    return None


def _prepared(
    *,
    candidate: _TargetProject,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    graph_id: EntityId | None,
    prepare_id: EntityId,
    transaction_id: EntityId,
) -> PreparedProjectCommit:
    return PreparedProjectCommit(
        session_id=session_id,
        base_state_id=base_state_id,
        project_id=candidate.id,
        sequence_id=candidate.sequence.id,
        graph_id=graph_id,
        expected_project_revision=project_revision,
        prepare_id=prepare_id,
        transaction_id=transaction_id,
        next_candidate=candidate,
        next_candidate_snapshot=create_project_semantic_snapshot(candidate),
        next_project_revision=project_revision + 1,
        next_history=history,
    )


def _reject(
    code: ProjectEditingErrorCode,
    message: str,
    details: Mapping[str, object],
    *,
    transaction_id: EntityId | None = None,
) -> ProjectEditResult:
    return ProjectEditResult(
        status=ProjectEditStatus.REJECTED,
        transaction_id=transaction_id,
        error=ProjectEditingError.from_details(code, message, details),
    )


def _reject_core(
    code: ProjectEditingErrorCode,
    message: str,
    error: CoreError,
    *,
    transaction_id: EntityId | None = None,
) -> ProjectEditResult:
    core_details: dict[str, object] = dict(error.details)
    details: dict[str, object] = {
        "core_code": error.code.value,
        "reason": core_details.get("reason", error.code.value),
        "core_details": core_details,
    }
    if error.entity_id is not None:
        details["entity_id"] = error.entity_id
    if error.path is not None:
        details["path"] = error.path
    return _reject(code, message, details, transaction_id=transaction_id)
