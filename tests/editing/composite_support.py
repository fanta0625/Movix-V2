"""Test-only harness that drives composite edits through the shared engine.

This is **not** a production session owner: it only threads ``ProjectHistoryState``
and a revision counter through the single editing engine
(``movix.editing._project_history_engine``) so operations can be exercised
without the app ``ProjectSession``. Lifecycle, saved baseline, dirty and revision
are owned by the app ``ProjectSession`` (``movix.app.project_session``); this
harness must never be imported from ``src``.
"""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import CoreError
from movix.core import Project
from movix.editing._edits import (
    GraphEditOperation,
    build_transaction,
)
from movix.editing._project_history import (
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryState,
)
from movix.editing._project_history_engine import (
    PreparedProjectCommit,
    prepare_project_execute,
    prepare_project_redo,
    prepare_project_undo,
)

__all__ = ("CompositeEngineState", "execute", "fresh_state", "redo", "undo")


@dataclass(frozen=True)
class CompositeEngineState:
    session_id: str
    project: Project
    history: ProjectHistoryState
    revision: int


def fresh_state(project: Project, *, session_id: str) -> CompositeEngineState:
    return CompositeEngineState(
        session_id=session_id,
        project=project,
        history=ProjectHistoryState(
            session_id=session_id,
            project_id=project.id,
            sequence_id=project.sequence.id,
        ),
        revision=0,
    )


def _publish(state: CompositeEngineState, prepared: PreparedProjectCommit) -> CompositeEngineState:
    return CompositeEngineState(
        session_id=state.session_id,
        project=prepared.next_candidate,
        history=prepared.next_history,
        revision=prepared.next_project_revision,
    )


def _rejected(error: CoreError) -> ProjectEditResult:
    details: dict[str, object] = {
        "core_code": error.code.value,
        "reason": error.details.get("reason", error.code.value),
    }
    if error.entity_id is not None:
        details["entity_id"] = error.entity_id
    if error.path is not None:
        details["path"] = error.path
    return ProjectEditResult(
        status=ProjectEditStatus.REJECTED,
        error=ProjectEditingError.from_details(
            ProjectEditingErrorCode.TRANSACTION_FAILED,
            "Core rejected the composite operation",
            details,
        ),
    )


def execute(
    state: CompositeEngineState,
    operation: GraphEditOperation,
    *,
    entry_id: str,
    prepare_id: str,
) -> CompositeEngineState | ProjectEditResult:
    try:
        transaction = build_transaction(
            project=state.project,
            session_id=state.session_id,
            expected_project_revision=state.revision,
            operation=operation,
        )
    except CoreError as error:
        return _rejected(error)
    prepared = prepare_project_execute(
        candidate=state.project,
        history=state.history,
        project_revision=state.revision,
        session_id=state.session_id,
        base_state_id=f"state-{state.revision}",
        transaction=transaction,
        entry_id=entry_id,
        prepare_id=prepare_id,
    )
    if isinstance(prepared, PreparedProjectCommit):
        return _publish(state, prepared)
    return prepared


def undo(
    state: CompositeEngineState, *, prepare_id: str
) -> CompositeEngineState | ProjectEditResult:
    prepared = prepare_project_undo(
        candidate=state.project,
        history=state.history,
        project_revision=state.revision,
        session_id=state.session_id,
        base_state_id=f"state-{state.revision}",
        prepare_id=prepare_id,
    )
    if isinstance(prepared, PreparedProjectCommit):
        return _publish(state, prepared)
    return prepared


def redo(
    state: CompositeEngineState, *, prepare_id: str
) -> CompositeEngineState | ProjectEditResult:
    prepared = prepare_project_redo(
        candidate=state.project,
        history=state.history,
        project_revision=state.revision,
        session_id=state.session_id,
        base_state_id=f"state-{state.revision}",
        prepare_id=prepare_id,
    )
    if isinstance(prepared, PreparedProjectCommit):
        return _publish(state, prepared)
    return prepared
