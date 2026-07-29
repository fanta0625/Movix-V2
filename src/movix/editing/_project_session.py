from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from threading import Lock
from typing import TYPE_CHECKING
from uuid import uuid4

from movix.core import CoreError, EntityId
from movix.core._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
)
from movix.core._validation import validate_entity_id

from ._project_history import (
    PreparedProjectCommit,
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryState,
    ProjectMutationTransaction,
)
from ._project_history_engine import (
    ProjectPreparationResult,
    prepare_project_execute,
    prepare_project_redo,
    prepare_project_undo,
)
from ._project_semantics import (
    ProjectSemanticSnapshot,
    clone_project_candidate,
    project_semantic_snapshot,
)

if TYPE_CHECKING:
    from .project_session import ProjectEditSession


@dataclass(frozen=True, slots=True)
class _PublishedProjectState:
    state_id: EntityId
    candidate: LegacyV02SequenceProgramCandidate
    history: ProjectHistoryState
    project_revision: int
    current_snapshot: ProjectSemanticSnapshot
    saved_baseline: ProjectSemanticSnapshot
    dirty: bool


@dataclass(frozen=True, slots=True)
class ProjectSessionObservation:
    session_id: EntityId
    state_id: EntityId
    candidate: LegacyV02SequenceProgramCandidate
    history: ProjectHistoryState
    project_revision: int
    current_snapshot: ProjectSemanticSnapshot
    saved_baseline: ProjectSemanticSnapshot
    dirty: bool

    @property
    def project_id(self) -> EntityId:
        return self.candidate.project_id

    @property
    def sequence_id(self) -> EntityId:
        return self.candidate.sequence_id

    @property
    def graph_id(self) -> EntityId:
        return self.candidate.timeline_id


@dataclass(frozen=True, slots=True)
class _ProjectEditingStateObservation:
    state_id: EntityId
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    project_revision: int
    history: ProjectHistoryState


class ProjectSaveSimulationStatus(str, Enum):
    SAVED = "saved"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class ProjectSaveSimulationResult:
    status: ProjectSaveSimulationStatus
    state_id: EntityId
    project_revision: int


@dataclass(frozen=True, slots=True)
class ProjectSessionInvalidation:
    session_id: EntityId
    state_id: EntityId
    project_revision: int
    reason: str


@dataclass(frozen=True, slots=True)
class _PreparedRecord:
    prepared: PreparedProjectCommit
    acceptance_key: tuple[EntityId, EntityId, EntityId, int, EntityId]
    sequence_id: EntityId
    graph_id: EntityId | None
    transaction_id: EntityId
    next_project_revision: int
    next_snapshot: ProjectSemanticSnapshot
    next_history: ProjectHistoryState


@dataclass(frozen=True, slots=True)
class _PreparedPublication:
    candidate: LegacyV02SequenceProgramCandidate
    snapshot: ProjectSemanticSnapshot
    state_id: EntityId


@dataclass(frozen=True, slots=True)
class _PreliminaryCommitGuard:
    state: _PublishedProjectState
    record: _PreparedRecord


ProjectSessionObserver = Callable[[ProjectSessionInvalidation], object]


class ProjectSession:
    """Private in-memory H3 owner for one exact per-tab Project Session."""

    def __init__(
        self,
        *,
        candidate: LegacyV02SequenceProgramCandidate,
        session_id: EntityId,
    ) -> None:
        resolved_session_id = validate_entity_id(session_id)
        isolated_candidate = clone_project_candidate(candidate)
        snapshot = project_semantic_snapshot(isolated_candidate)
        history = ProjectHistoryState(
            session_id=resolved_session_id,
            project_id=isolated_candidate.project_id,
            sequence_id=isolated_candidate.sequence_id,
        )
        self._lock = Lock()
        self._session_id = resolved_session_id
        self._published = _PublishedProjectState(
            state_id=_new_id("state"),
            candidate=isolated_candidate,
            history=history,
            project_revision=0,
            current_snapshot=snapshot,
            saved_baseline=snapshot,
            dirty=False,
        )
        self._prepared: dict[EntityId, _PreparedRecord] = {}
        self._closed_prepare_ids: set[EntityId] = set()
        from .project_session import (
            _H3ProjectEditingCommitPort,
            _bind_project_edit_session,
        )

        self._editing = _bind_project_edit_session(
            _H3ProjectEditingCommitPort(self)
        )

    @classmethod
    def reopen(
        cls,
        *,
        candidate: LegacyV02SequenceProgramCandidate,
        session_id: EntityId,
    ) -> ProjectSession:
        """Create a fresh clean session from an already constructed candidate."""
        return cls(candidate=candidate, session_id=session_id)

    @property
    def session_id(self) -> EntityId:
        return self._session_id

    @property
    def editing(self) -> ProjectEditSession:
        """Return the stable private NPE façade bound to this exact H3 owner."""
        return self._editing

    def observe(self) -> ProjectSessionObservation:
        with self._lock:
            state = self._published
        isolated_candidate = clone_project_candidate(state.candidate)
        return ProjectSessionObservation(
            session_id=self._session_id,
            state_id=state.state_id,
            candidate=isolated_candidate,
            history=state.history,
            project_revision=state.project_revision,
            current_snapshot=state.current_snapshot,
            saved_baseline=state.saved_baseline,
            dirty=state.dirty,
        )

    def _observe_editing_state(self) -> _ProjectEditingStateObservation:
        """Project-free immutable projection for the bound editing façade."""
        with self._lock:
            state = self._published
            candidate = state.candidate
            return _ProjectEditingStateObservation(
                state_id=state.state_id,
                session_id=self._session_id,
                project_id=candidate.project_id,
                sequence_id=candidate.sequence_id,
                graph_id=candidate.timeline_id,
                project_revision=state.project_revision,
                history=state.history,
            )

    def _capture_editing_candidate(
        self,
        *,
        expected_state_id: EntityId,
    ) -> LegacyV02SequenceProgramCandidate | None:
        """Clone the exact base candidate only after façade correlation succeeds."""
        state = self._capture_exact_editing_state(
            expected_state_id=expected_state_id,
        )
        if state is None:
            return None
        candidate = state.candidate
        return clone_project_candidate(candidate)

    def _execute_editing_for_exact_state(
        self,
        transaction: ProjectMutationTransaction,
        *,
        expected_state_id: EntityId,
    ) -> ProjectEditResult:
        prepared = self._prepare_execute_for_exact_state(
            transaction,
            expected_state_id=expected_state_id,
        )
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self.commit(prepared)

    def _undo_editing_for_exact_state(
        self,
        *,
        expected_state_id: EntityId,
        transaction_id: EntityId | None,
    ) -> ProjectEditResult:
        prepared = self._prepare_undo_for_exact_state(
            expected_state_id=expected_state_id,
            transaction_id=transaction_id,
        )
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self.commit(prepared)

    def _redo_editing_for_exact_state(
        self,
        *,
        expected_state_id: EntityId,
        transaction_id: EntityId | None,
    ) -> ProjectEditResult:
        prepared = self._prepare_redo_for_exact_state(
            expected_state_id=expected_state_id,
            transaction_id=transaction_id,
        )
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self.commit(prepared)

    def _prepare_execute_for_exact_state(
        self,
        transaction: ProjectMutationTransaction,
        *,
        expected_state_id: EntityId,
    ) -> ProjectPreparationResult:
        state = self._capture_exact_editing_state(
            expected_state_id=expected_state_id,
        )
        if state is None:
            return _exact_editing_state_replaced(
                transaction_id=transaction.transaction_id,
            )
        result = prepare_project_execute(
            candidate=state.candidate,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            transaction=transaction,
            entry_id=_new_id("entry"),
            prepare_id=_new_id("prepare"),
        )
        return self._finish_exact_editing_preparation(
            result,
            expected_state_id=expected_state_id,
        )

    def _prepare_undo_for_exact_state(
        self,
        *,
        expected_state_id: EntityId,
        transaction_id: EntityId | None,
    ) -> ProjectPreparationResult:
        state = self._capture_exact_editing_state(
            expected_state_id=expected_state_id,
        )
        if state is None:
            return _exact_editing_state_replaced(
                transaction_id=transaction_id,
            )
        result = prepare_project_undo(
            candidate=state.candidate,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            prepare_id=_new_id("prepare"),
        )
        return self._finish_exact_editing_preparation(
            result,
            expected_state_id=expected_state_id,
            fallback_transaction_id=transaction_id,
        )

    def _prepare_redo_for_exact_state(
        self,
        *,
        expected_state_id: EntityId,
        transaction_id: EntityId | None,
    ) -> ProjectPreparationResult:
        state = self._capture_exact_editing_state(
            expected_state_id=expected_state_id,
        )
        if state is None:
            return _exact_editing_state_replaced(
                transaction_id=transaction_id,
            )
        result = prepare_project_redo(
            candidate=state.candidate,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            prepare_id=_new_id("prepare"),
        )
        return self._finish_exact_editing_preparation(
            result,
            expected_state_id=expected_state_id,
            fallback_transaction_id=transaction_id,
        )

    def _capture_exact_editing_state(
        self,
        *,
        expected_state_id: EntityId,
    ) -> _PublishedProjectState | None:
        with self._lock:
            state = self._published
            if state.state_id != expected_state_id:
                return None
            return state

    def _finish_exact_editing_preparation(
        self,
        result: ProjectPreparationResult,
        *,
        expected_state_id: EntityId,
        fallback_transaction_id: EntityId | None = None,
    ) -> ProjectPreparationResult:
        if isinstance(result, PreparedProjectCommit):
            return self._register_prepared(result)
        with self._lock:
            if self._published.state_id != expected_state_id:
                return _exact_editing_state_replaced(
                    transaction_id=(
                        result.transaction_id or fallback_transaction_id
                    ),
                )
            return result

    def prepare_execute(
        self,
        transaction: ProjectMutationTransaction,
    ) -> ProjectPreparationResult:
        state = self._capture_state()
        result = prepare_project_execute(
            candidate=state.candidate,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            transaction=transaction,
            entry_id=_new_id("entry"),
            prepare_id=_new_id("prepare"),
        )
        return self._register_prepared(result)

    def prepare_undo(self) -> ProjectPreparationResult:
        state = self._capture_state()
        result = prepare_project_undo(
            candidate=state.candidate,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            prepare_id=_new_id("prepare"),
        )
        return self._register_prepared(result)

    def prepare_redo(self) -> ProjectPreparationResult:
        state = self._capture_state()
        result = prepare_project_redo(
            candidate=state.candidate,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            prepare_id=_new_id("prepare"),
        )
        return self._register_prepared(result)

    def execute(
        self,
        transaction: ProjectMutationTransaction,
        *,
        observer: ProjectSessionObserver | None = None,
    ) -> ProjectEditResult:
        prepared = self.prepare_execute(transaction)
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self.commit(prepared, observer=observer)

    def undo(
        self,
        *,
        observer: ProjectSessionObserver | None = None,
    ) -> ProjectEditResult:
        prepared = self.prepare_undo()
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self.commit(prepared, observer=observer)

    def redo(
        self,
        *,
        observer: ProjectSessionObserver | None = None,
    ) -> ProjectEditResult:
        prepared = self.prepare_redo()
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self.commit(prepared, observer=observer)

    def cancel(self, prepared: PreparedProjectCommit) -> ProjectEditResult:
        if not isinstance(prepared, PreparedProjectCommit):
            return _reject(
                ProjectEditingErrorCode.INVALID_TRANSACTION,
                "Only a PreparedProjectCommit can be cancelled",
                {"reason": "invalid_prepared_type"},
            )
        with self._lock:
            record = self._prepared.get(prepared.prepare_id)
            if prepared.session_id != self._session_id or record is None:
                return _reject(
                    ProjectEditingErrorCode.SESSION_STALE,
                    "Prepared commit is not live in this Project Session",
                    {"reason": "prepared_not_live"},
                    transaction_id=prepared.transaction_id,
                )
            if record.prepared is not prepared:
                return _reject(
                    ProjectEditingErrorCode.INVALID_TRANSACTION,
                    "Prepared commit identity does not match the issued value",
                    {"reason": "prepare_identity_mismatch"},
                    transaction_id=prepared.transaction_id,
                )
            del self._prepared[prepared.prepare_id]
            self._closed_prepare_ids.add(prepared.prepare_id)
        return ProjectEditResult(
            status=ProjectEditStatus.CANCELLED,
            transaction_id=prepared.transaction_id,
        )

    def commit(
        self,
        prepared: PreparedProjectCommit,
        *,
        observer: ProjectSessionObserver | None = None,
    ) -> ProjectEditResult:
        if not isinstance(prepared, PreparedProjectCommit):
            return _reject(
                ProjectEditingErrorCode.INVALID_TRANSACTION,
                "Commit requires a PreparedProjectCommit",
                {"reason": "invalid_prepared_type"},
            )
        with self._lock:
            preliminary = self._preliminary_guard_locked(prepared)
            if isinstance(preliminary, ProjectEditResult):
                return preliminary

        publication = self._prepare_publication(prepared)
        if isinstance(publication, ProjectEditResult):
            return publication

        with self._lock:
            guard_error = self._final_guard(prepared, preliminary, publication)
            if guard_error is not None:
                return guard_error
            current = self._published
            entry_id = _committed_entry_id(current.history, prepared.next_history)
            next_state = _PublishedProjectState(
                state_id=publication.state_id,
                candidate=publication.candidate,
                history=prepared.next_history,
                project_revision=prepared.next_project_revision,
                current_snapshot=publication.snapshot,
                saved_baseline=current.saved_baseline,
                dirty=publication.snapshot != current.saved_baseline,
            )
            self._closed_prepare_ids.add(prepared.prepare_id)
            del self._prepared[prepared.prepare_id]
            self._published = next_state

        result = ProjectEditResult(
            status=ProjectEditStatus.COMMITTED,
            transaction_id=prepared.transaction_id,
            entry_id=entry_id,
        )
        _notify_best_effort(
            observer,
            ProjectSessionInvalidation(
                session_id=self._session_id,
                state_id=next_state.state_id,
                project_revision=next_state.project_revision,
                reason="project_committed",
            ),
        )
        return result

    def simulate_save(
        self,
        *,
        outcome: ProjectSaveSimulationStatus,
        expected_state_id: EntityId,
        expected_project_revision: int,
        observer: ProjectSessionObserver | None = None,
    ) -> ProjectSaveSimulationResult:
        if not isinstance(outcome, ProjectSaveSimulationStatus):
            raise TypeError("outcome must be a ProjectSaveSimulationStatus")
        validate_entity_id(expected_state_id)
        if (
            isinstance(expected_project_revision, bool)
            or not isinstance(expected_project_revision, int)
            or expected_project_revision < 0
        ):
            raise ValueError("expected_project_revision must be non-negative")

        if outcome in (
            ProjectSaveSimulationStatus.FAILED,
            ProjectSaveSimulationStatus.CANCELLED,
        ):
            state = self._capture_state()
            return ProjectSaveSimulationResult(
                status=outcome,
                state_id=state.state_id,
                project_revision=state.project_revision,
            )
        if outcome is ProjectSaveSimulationStatus.STALE:
            raise ValueError("STALE is a result, not a requested Save outcome")

        with self._lock:
            captured = self._published
            if (
                captured.state_id != expected_state_id
                or captured.project_revision != expected_project_revision
            ):
                return ProjectSaveSimulationResult(
                    status=ProjectSaveSimulationStatus.STALE,
                    state_id=captured.state_id,
                    project_revision=captured.project_revision,
                )

        isolated_candidate = clone_project_candidate(captured.candidate)
        isolated_snapshot = project_semantic_snapshot(isolated_candidate)
        next_state_id = _new_id("state")
        with self._lock:
            current = self._published
            if (
                current is not captured
                or current.state_id != expected_state_id
                or current.project_revision != expected_project_revision
            ):
                return ProjectSaveSimulationResult(
                    status=ProjectSaveSimulationStatus.STALE,
                    state_id=current.state_id,
                    project_revision=current.project_revision,
                )
            next_state = _PublishedProjectState(
                state_id=next_state_id,
                candidate=isolated_candidate,
                history=current.history,
                project_revision=current.project_revision,
                current_snapshot=isolated_snapshot,
                saved_baseline=isolated_snapshot,
                dirty=False,
            )
            self._published = next_state

        result = ProjectSaveSimulationResult(
            status=ProjectSaveSimulationStatus.SAVED,
            state_id=next_state.state_id,
            project_revision=next_state.project_revision,
        )
        _notify_best_effort(
            observer,
            ProjectSessionInvalidation(
                session_id=self._session_id,
                state_id=next_state.state_id,
                project_revision=next_state.project_revision,
                reason="baseline_committed",
            ),
        )
        return result

    def _capture_state(self) -> _PublishedProjectState:
        with self._lock:
            return self._published

    def _register_prepared(
        self,
        result: ProjectPreparationResult,
    ) -> ProjectPreparationResult:
        if not isinstance(result, PreparedProjectCommit):
            return result
        record = _PreparedRecord(
            prepared=result,
            acceptance_key=result.acceptance_key,
            sequence_id=result.sequence_id,
            graph_id=result.graph_id,
            transaction_id=result.transaction_id,
            next_project_revision=result.next_project_revision,
            next_snapshot=project_semantic_snapshot(result.next_candidate),
            next_history=result.next_history,
        )
        with self._lock:
            if (
                result.prepare_id in self._prepared
                or result.prepare_id in self._closed_prepare_ids
            ):
                return _reject(
                    ProjectEditingErrorCode.INVALID_TRANSACTION,
                    "Prepare identity was already used in this Project Session",
                    {"reason": "duplicate_prepare_identity"},
                    transaction_id=result.transaction_id,
                )
            self._prepared[result.prepare_id] = record
        return result

    def _prepare_publication(
        self,
        prepared: PreparedProjectCommit,
    ) -> _PreparedPublication | ProjectEditResult:
        try:
            candidate = clone_project_candidate(prepared.next_candidate)
            snapshot = project_semantic_snapshot(candidate)
        except (CoreError, TypeError, ValueError) as error:
            return _reject(
                ProjectEditingErrorCode.TRANSACTION_FAILED,
                "Prepared candidate could not be isolated for publication",
                {
                    "reason": "prepared_candidate_invalid",
                    "exception_type": type(error).__name__,
                },
                transaction_id=prepared.transaction_id,
            )
        return _PreparedPublication(
            candidate=candidate,
            snapshot=snapshot,
            state_id=_new_id("state"),
        )

    def _preliminary_guard_locked(
        self,
        prepared: PreparedProjectCommit,
    ) -> _PreliminaryCommitGuard | ProjectEditResult:
        current = self._published
        if prepared.session_id != self._session_id:
            return _reject(
                ProjectEditingErrorCode.SESSION_STALE,
                "Prepared commit belongs to another Project Session",
                {"reason": "session_identity_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if prepared.prepare_id in self._closed_prepare_ids:
            return _reject(
                ProjectEditingErrorCode.PROJECT_STALE,
                "Prepared commit has already reached a terminal acceptance result",
                {"reason": "prepared_already_consumed"},
                transaction_id=prepared.transaction_id,
            )
        if prepared.base_state_id != current.state_id:
            return _reject(
                ProjectEditingErrorCode.PROJECT_STALE,
                "Prepared commit base state has been replaced",
                {"reason": "base_state_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if prepared.expected_project_revision != current.project_revision:
            return _reject(
                ProjectEditingErrorCode.PROJECT_STALE,
                "Prepared commit Project revision is stale",
                {"reason": "project_revision_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if (
            prepared.project_id != current.candidate.project_id
            or prepared.next_candidate.project_id != current.candidate.project_id
        ):
            return _reject(
                ProjectEditingErrorCode.PROJECT_STALE,
                "Prepared commit Project identity is stale",
                {"reason": "project_identity_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if (
            prepared.sequence_id != current.candidate.sequence_id
            or prepared.next_candidate.sequence_id != current.candidate.sequence_id
        ):
            return _reject(
                ProjectEditingErrorCode.TARGET_STALE,
                "Prepared commit Sequence identity is stale",
                {"reason": "sequence_identity_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if (
            prepared.next_candidate.timeline_id != current.candidate.timeline_id
            or (
                prepared.graph_id is not None
                and prepared.graph_id != current.candidate.timeline_id
            )
        ):
            return _reject(
                ProjectEditingErrorCode.TARGET_STALE,
                "Prepared commit graph identity is stale",
                {"reason": "graph_identity_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if prepared.next_project_revision != current.project_revision + 1:
            return _reject(
                ProjectEditingErrorCode.PROJECT_STALE,
                "Prepared commit next Project revision is invalid",
                {"reason": "next_project_revision_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        record = self._prepared.get(prepared.prepare_id)
        if record is None or record.prepared is not prepared:
            return _reject(
                ProjectEditingErrorCode.INVALID_TRANSACTION,
                "Prepared commit identity does not match an issued prepare value",
                {"reason": "prepare_identity_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if (
            record.acceptance_key != prepared.acceptance_key
            or record.sequence_id != prepared.sequence_id
            or record.graph_id != prepared.graph_id
            or record.transaction_id != prepared.transaction_id
            or record.next_project_revision != prepared.next_project_revision
        ):
            return _reject(
                ProjectEditingErrorCode.INVALID_TRANSACTION,
                "Prepared commit correlation changed after prepare",
                {"reason": "prepared_correlation_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        return _PreliminaryCommitGuard(state=current, record=record)

    def _final_guard(
        self,
        prepared: PreparedProjectCommit,
        preliminary: _PreliminaryCommitGuard,
        publication: _PreparedPublication,
    ) -> ProjectEditResult | None:
        repeated = self._preliminary_guard_locked(prepared)
        if isinstance(repeated, ProjectEditResult):
            return repeated
        current = self._published
        record = repeated.record
        if repeated.state is not preliminary.state or record is not preliminary.record:
            return _reject(
                ProjectEditingErrorCode.PROJECT_STALE,
                "Prepared commit preliminary state was replaced",
                {"reason": "preliminary_state_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if (
            publication.candidate.project_id != current.candidate.project_id
            or publication.candidate.sequence_id != current.candidate.sequence_id
            or publication.candidate.timeline_id != current.candidate.timeline_id
        ):
            return _reject(
                ProjectEditingErrorCode.INVALID_TRANSACTION,
                "Isolated publication candidate changed commit correlation",
                {"reason": "publication_correlation_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        if (
            record.next_snapshot != publication.snapshot
            or record.next_history != prepared.next_history
            or prepared.next_history.session_id != self._session_id
            or prepared.next_history.project_id != current.candidate.project_id
            or prepared.next_history.sequence_id != current.candidate.sequence_id
        ):
            return _reject(
                ProjectEditingErrorCode.INVALID_TRANSACTION,
                "Prepared commit payload changed after prepare",
                {"reason": "prepared_payload_mismatch"},
                transaction_id=prepared.transaction_id,
            )
        return None


def _committed_entry_id(
    before: ProjectHistoryState,
    after: ProjectHistoryState,
) -> EntityId:
    if after.cursor > before.cursor:
        return after.entries[after.cursor - 1].entry_id
    if after.cursor < before.cursor:
        return after.entries[after.cursor].entry_id
    raise AssertionError("A committed Project change must move the history cursor")


def _notify_best_effort(
    observer: ProjectSessionObserver | None,
    invalidation: ProjectSessionInvalidation,
) -> None:
    if observer is None:
        return
    try:
        observer(invalidation)
    except Exception:
        return


def _reject(
    code: ProjectEditingErrorCode,
    message: str,
    details: dict[str, object],
    *,
    transaction_id: EntityId | None = None,
) -> ProjectEditResult:
    return ProjectEditResult(
        status=ProjectEditStatus.REJECTED,
        transaction_id=transaction_id,
        error=ProjectEditingError.from_details(code, message, details),
    )


def _exact_editing_state_replaced(
    *,
    transaction_id: EntityId | None = None,
) -> ProjectEditResult:
    return _reject(
        ProjectEditingErrorCode.PROJECT_STALE,
        "Exact Project editing state has been replaced",
        {"reason": "exact_editing_state_replaced"},
        transaction_id=transaction_id,
    )


def _new_id(prefix: str) -> EntityId:
    return f"{prefix}-{uuid4().hex}"
