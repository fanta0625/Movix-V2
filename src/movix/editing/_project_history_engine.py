from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeAlias

from movix.core import CoreError, EntityId, ErrorCode
from movix.core._project import Project
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.core._validation import validate_entity_id

from ._project_history import (
    AnimationResourceCollectionChange,
    AssetCollectionChange,
    MediaOrganizationChange,
    SequenceChange,
    TimelineChange,
    PreparedProjectCommit,
    ProjectChange,
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryEntry,
    ProjectHistoryState,
    ProjectMutationTransaction,
)


ProjectPreparationResult: TypeAlias = PreparedProjectCommit | ProjectEditResult


def _clone_candidate(candidate: Project):
    """Clone the Project candidate without a second history/replay path."""

    return candidate._clone_for_edit()


def _candidate_snapshot(candidate: Project):
    """Canonical semantic snapshot of the candidate Project."""

    return create_project_semantic_snapshot(candidate)


@dataclass(frozen=True, slots=True)
class _EngineRejection(Exception):
    code: ProjectEditingErrorCode
    message: str
    details: Mapping[str, object]


def prepare_project_execute(
    *,
    candidate: Project,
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
        next_candidate = _clone_candidate(candidate)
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

    if _candidate_snapshot(next_candidate) == _candidate_snapshot(candidate):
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
    candidate: Project,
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
    candidate: Project,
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
    candidate: Project,
    history: ProjectHistoryState,
    project_revision: int,
    session_id: EntityId,
    base_state_id: EntityId,
    prepare_id: EntityId,
    entry: ProjectHistoryEntry,
    undo: bool,
) -> ProjectPreparationResult:
    try:
        next_candidate = _clone_candidate(candidate)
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

    if _candidate_snapshot(next_candidate) == _candidate_snapshot(candidate):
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
    candidate: Project,
    change: ProjectChange,
    *,
    forward: bool,
    conflict_code: ProjectEditingErrorCode,
    invalid_code: ProjectEditingErrorCode,
) -> Project:
    if isinstance(change, TimelineChange):
        return _apply_timeline_change(
            candidate,
            change,
            forward=forward,
            conflict_code=conflict_code,
            invalid_code=invalid_code,
        )
    if isinstance(change, SequenceChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if not isinstance(candidate, Project):
            raise _EngineRejection(
                invalid_code,
                "Composite Sequence change requires a composite Project",
                {"reason": "project_backend_mismatch"},
            )
        if candidate.sequence != expected:
            raise _EngineRejection(
                conflict_code,
                "Current composite Sequence does not match the declared state",
                {
                    "reason": "composite_sequence_state_mismatch",
                    "sequence_id": change.sequence_id,
                },
            )
        candidate._replace_sequence(target)
        return candidate
    if isinstance(change, AnimationResourceCollectionChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if not isinstance(candidate, Project):
            raise _EngineRejection(
                invalid_code,
                "Animation resource change requires a composite Project",
                {"reason": "project_backend_mismatch"},
            )
        if change.project_id != candidate.id:
            raise _EngineRejection(
                conflict_code,
                "Current Project does not match the declared animation "
                "resource change",
                {
                    "reason": "project_identity_mismatch",
                    "project_id": change.project_id,
                },
            )
        if candidate.animation_resources != expected:
            raise _EngineRejection(
                conflict_code,
                "Current animation resource set does not match the declared "
                "state",
                {
                    "reason": "animation_resource_collection_state_mismatch",
                    "project_id": change.project_id,
                },
            )
        candidate._replace_animation_resources(target)
        return candidate
    if isinstance(change, MediaOrganizationChange):
        expected_bins = change.before_bins if forward else change.after_bins
        expected_assets = (
            change.before_assets if forward else change.after_assets
        )
        target_bins = change.after_bins if forward else change.before_bins
        target_assets = (
            change.after_assets if forward else change.before_assets
        )
        if not isinstance(candidate, Project):
            raise _EngineRejection(
                invalid_code,
                "Media organization change requires a composite Project",
                {"reason": "project_backend_mismatch"},
            )
        if change.project_id != candidate.id:
            raise _EngineRejection(
                conflict_code,
                "Current Project does not match the declared media "
                "organization change",
                {
                    "reason": "project_identity_mismatch",
                    "project_id": change.project_id,
                },
            )
        if (
            candidate.media_bins != expected_bins
            or candidate.assets != expected_assets
        ):
            raise _EngineRejection(
                conflict_code,
                "Current media organization does not match the declared state",
                {
                    "reason": "media_organization_state_mismatch",
                    "project_id": change.project_id,
                },
            )
        candidate._replace_media_bins_and_assets(target_bins, target_assets)
        return candidate
    if isinstance(change, AssetCollectionChange):
        expected = change.before if forward else change.after
        target = change.after if forward else change.before
        if not isinstance(candidate, Project):
            raise _EngineRejection(
                invalid_code,
                "Composite Asset change requires a composite Project",
                {"reason": "project_backend_mismatch"},
            )
        if change.project_id != candidate.id:
            raise _EngineRejection(
                conflict_code,
                "Current Project does not match the declared Asset change",
                {
                    "reason": "project_identity_mismatch",
                    "project_id": change.project_id,
                },
            )
        if candidate.assets != expected:
            raise _EngineRejection(
                conflict_code,
                "Current Asset collection does not match the declared state",
                {
                    "reason": "asset_collection_state_mismatch",
                    "project_id": change.project_id,
                },
            )
        candidate._replace_assets(target)
        return candidate
    raise _EngineRejection(
        invalid_code,
        "Project change family is not supported by the editing engine",
        {"reason": "unsupported_project_change", "value_type": type(change).__name__},
    )


def _apply_timeline_change(
    candidate: Project,
    change: TimelineChange,
    *,
    forward: bool,
    conflict_code: ProjectEditingErrorCode,
    invalid_code: ProjectEditingErrorCode,
) -> Project:
    """Apply one whole-graph composite change to a composite candidate."""

    if not isinstance(candidate, Project):
        raise _EngineRejection(
            invalid_code,
            "Composite Timeline change requires a composite Project",
            {"reason": "project_backend_mismatch"},
        )
    expected_timeline = change.before_timeline if forward else change.after_timeline
    target_timeline = change.after_timeline if forward else change.before_timeline
    expected_main = (
        change.before_main_media_track_id
        if forward
        else change.after_main_media_track_id
    )
    target_main = (
        change.after_main_media_track_id
        if forward
        else change.before_main_media_track_id
    )
    expected_caption = (
        change.before_main_caption_track_id
        if forward
        else change.after_main_caption_track_id
    )
    target_caption = (
        change.after_main_caption_track_id
        if forward
        else change.before_main_caption_track_id
    )
    if change.sequence_id != candidate.sequence.id:
        raise _EngineRejection(
            ProjectEditingErrorCode.TARGET_STALE,
            "Composite Timeline change does not match the candidate Sequence",
            {"reason": "sequence_identity_mismatch"},
        )
    if candidate.timeline != expected_timeline:
        raise _EngineRejection(
            conflict_code,
            "Current composite Timeline does not match the declared expected state",
            {
                "reason": "composite_timeline_state_mismatch",
                "timeline_id": change.timeline_id,
            },
        )
    if candidate.sequence.main_media_track_id != expected_main:
        raise _EngineRejection(
            conflict_code,
            "Current main Media Track does not match the declared state",
            {
                "reason": "sequence_main_media_track_state_mismatch",
                "sequence_id": change.sequence_id,
            },
        )
    if candidate.sequence.main_caption_track_id != expected_caption:
        raise _EngineRejection(
            conflict_code,
            "Current main Caption Track does not match the declared state",
            {
                "reason": "sequence_main_caption_track_state_mismatch",
                "sequence_id": change.sequence_id,
            },
        )
    candidate._replace_timeline_and_main_tracks(
        target_timeline,
        target_main,
        target_caption,
    )
    return candidate


def _validate_common_correlation(
    *,
    candidate: Project,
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
    if not isinstance(candidate, Project):
        return _reject(
            ProjectEditingErrorCode.INVALID_TRANSACTION,
            "Candidate must be a target or composite Project",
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
    candidate: Project,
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
    candidate: Project,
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
    candidate: Project,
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
        next_candidate_snapshot=_candidate_snapshot(candidate),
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
