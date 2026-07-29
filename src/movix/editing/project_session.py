from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from movix.core import CoreError, EntityId, JSONValue

from .project_history import (
    ProjectHistoryItemMetadata,
    ProjectHistoryObservation,
)
from .project_result import (
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
)


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string EntityId")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _require_non_negative_int(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-bool non-negative integer")
    return value


@dataclass(frozen=True, slots=True)
class ProjectEditVersion:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    project_revision: int

    def __post_init__(self) -> None:
        for field_name in ("session_id", "project_id", "sequence_id", "graph_id"):
            object.__setattr__(
                self,
                field_name,
                _require_entity_id(getattr(self, field_name), field_name=field_name),
            )
        object.__setattr__(
            self,
            "project_revision",
            _require_non_negative_int(
                self.project_revision,
                field_name="project_revision",
            ),
        )


@dataclass(frozen=True, slots=True)
class ProjectEditObservation:
    version: ProjectEditVersion
    history: ProjectHistoryObservation

    def __post_init__(self) -> None:
        if not isinstance(self.version, ProjectEditVersion):
            raise TypeError("version must be a ProjectEditVersion")
        if not isinstance(self.history, ProjectHistoryObservation):
            raise TypeError("history must be a ProjectHistoryObservation")
        if (
            self.history.session_id != self.version.session_id
            or self.history.project_id != self.version.project_id
            or self.history.sequence_id != self.version.sequence_id
        ):
            raise ValueError("history correlation must match version correlation")


@runtime_checkable
class ProjectEditSession(Protocol):
    @property
    def session_id(self) -> EntityId: ...

    @property
    def project_id(self) -> EntityId: ...

    @property
    def sequence_id(self) -> EntityId: ...

    @property
    def graph_id(self) -> EntityId: ...

    def observe(self) -> ProjectEditObservation: ...

    def execute(self, request: ProjectEditRequest) -> ProjectEditResult: ...

    def undo(self, *, expected: ProjectEditVersion) -> ProjectEditResult: ...

    def redo(self, *, expected: ProjectEditVersion) -> ProjectEditResult: ...


class _ProjectEditingCommitPort(Protocol):
    @property
    def session_id(self) -> EntityId: ...

    @property
    def project_id(self) -> EntityId: ...

    @property
    def sequence_id(self) -> EntityId: ...

    @property
    def graph_id(self) -> EntityId: ...

    def observe_editing(self) -> ProjectEditObservation: ...

    def execute_editing(self, request: ProjectEditRequest) -> ProjectEditResult: ...

    def undo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult: ...

    def redo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult: ...


class _BoundProjectEditSession:
    __slots__ = ("_port",)

    def __init__(self, port: _ProjectEditingCommitPort) -> None:
        self._port = port

    @property
    def session_id(self) -> EntityId:
        return self._port.session_id

    @property
    def project_id(self) -> EntityId:
        return self._port.project_id

    @property
    def sequence_id(self) -> EntityId:
        return self._port.sequence_id

    @property
    def graph_id(self) -> EntityId:
        return self._port.graph_id

    def observe(self) -> ProjectEditObservation:
        return self._port.observe_editing()

    def execute(self, request: ProjectEditRequest) -> ProjectEditResult:
        return self._port.execute_editing(request)

    def undo(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._port.undo_editing(expected=expected)

    def redo(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._port.redo_editing(expected=expected)


def _bind_project_edit_session(
    port: _ProjectEditingCommitPort,
) -> ProjectEditSession:
    return _BoundProjectEditSession(port)


class _H3ProjectEditingCommitPort:
    __slots__ = ("_owner",)

    def __init__(self, owner: object) -> None:
        from ._project_session import ProjectSession

        if not isinstance(owner, ProjectSession):
            raise TypeError("owner must be the private H3 ProjectSession")
        self._owner = owner

    @property
    def session_id(self) -> EntityId:
        return self._owner.session_id

    @property
    def project_id(self) -> EntityId:
        return self._owner._observe_editing_state().project_id

    @property
    def sequence_id(self) -> EntityId:
        return self._owner._observe_editing_state().sequence_id

    @property
    def graph_id(self) -> EntityId:
        return self._owner._observe_editing_state().graph_id

    def observe_editing(self) -> ProjectEditObservation:
        return _editing_observation(self._owner._observe_editing_state())

    def execute_editing(self, request: ProjectEditRequest) -> ProjectEditResult:
        from .project_edits import (
            ProjectEditRequest,
            _build_project_mutation_transaction,
            _new_transaction_id,
        )

        if not isinstance(request, ProjectEditRequest):
            raise TypeError("request must be a ProjectEditRequest")
        current = self._owner._observe_editing_state()
        current_observation = _editing_observation(current)
        transaction_id = request.transaction_id or _new_transaction_id()
        mismatch = _version_mismatch(request.expected, current_observation.version)
        if mismatch is not None:
            return _rejected(
                mismatch,
                "Project edit request correlation is stale",
                current_observation,
                transaction_id=transaction_id,
            )
        try:
            candidate = self._owner._capture_editing_candidate(
                expected_state_id=current.state_id,
            )
            if candidate is None:
                return _rejected(
                    ProjectEditingErrorCode.PROJECT_STALE,
                    "Project edit base state was replaced after correlation",
                    self.observe_editing(),
                    transaction_id=transaction_id,
                )
            transaction = _build_project_mutation_transaction(
                candidate=candidate,
                session_id=current.session_id,
                project_revision=current.project_revision,
                request=request,
                transaction_id=transaction_id,
            )
        except CoreError as error:
            return _core_rejected(
                error,
                current_observation,
                transaction_id=transaction_id,
            )
        except (TypeError, ValueError) as error:
            return _rejected(
                ProjectEditingErrorCode.INVALID_REQUEST,
                "Project edit request could not form one valid transaction",
                current_observation,
                details={"exception_type": type(error).__name__},
                transaction_id=transaction_id,
            )
        internal = self._owner._execute_editing_for_exact_state(
            transaction,
            expected_state_id=current.state_id,
        )
        return _public_result(internal, self.observe_editing())

    def undo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._replay(expected=expected, undo=True)

    def redo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._replay(expected=expected, undo=False)

    def _replay(
        self,
        *,
        expected: ProjectEditVersion,
        undo: bool,
    ) -> ProjectEditResult:
        if not isinstance(expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        current = self._owner._observe_editing_state()
        observation = _editing_observation(current)
        metadata = observation.history.next_undo if undo else observation.history.next_redo
        transaction_id = None if metadata is None else metadata.transaction_id
        mismatch = _version_mismatch(expected, observation.version)
        if mismatch is not None:
            return _rejected(
                mismatch,
                "Project history request correlation is stale",
                observation,
                transaction_id=transaction_id,
            )
        if undo:
            internal = self._owner._undo_editing_for_exact_state(
                expected_state_id=current.state_id,
                transaction_id=transaction_id,
            )
        else:
            internal = self._owner._redo_editing_for_exact_state(
                expected_state_id=current.state_id,
                transaction_id=transaction_id,
            )
        return _public_result(
            internal,
            self.observe_editing(),
            fallback_transaction_id=transaction_id,
        )


def _editing_observation(owner_observation: object) -> ProjectEditObservation:
    history = owner_observation.history  # type: ignore[attr-defined]
    entries = history.entries
    next_undo_entry = entries[history.cursor - 1] if history.cursor > 0 else None
    next_redo_entry = entries[history.cursor] if history.cursor < len(entries) else None
    return ProjectEditObservation(
        version=ProjectEditVersion(
            session_id=owner_observation.session_id,  # type: ignore[attr-defined]
            project_id=owner_observation.project_id,  # type: ignore[attr-defined]
            sequence_id=owner_observation.sequence_id,  # type: ignore[attr-defined]
            graph_id=owner_observation.graph_id,  # type: ignore[attr-defined]
            project_revision=owner_observation.project_revision,  # type: ignore[attr-defined]
        ),
        history=ProjectHistoryObservation(
            session_id=history.session_id,
            project_id=history.project_id,
            sequence_id=history.sequence_id,
            cursor=history.cursor,
            entry_count=len(entries),
            can_undo=history.can_undo,
            can_redo=history.can_redo,
            next_undo=(
                None if next_undo_entry is None else _metadata(next_undo_entry)
            ),
            next_redo=(
                None if next_redo_entry is None else _metadata(next_redo_entry)
            ),
        ),
    )


def _metadata(entry: object) -> ProjectHistoryItemMetadata:
    return ProjectHistoryItemMetadata(
        entry_id=entry.entry_id,  # type: ignore[attr-defined]
        transaction_id=entry.transaction_id,  # type: ignore[attr-defined]
        name=entry.name,  # type: ignore[attr-defined]
        impact_summary=entry.impact_summary,  # type: ignore[attr-defined]
        origin=entry.origin,  # type: ignore[attr-defined]
    )


def _version_mismatch(
    expected: ProjectEditVersion,
    current: ProjectEditVersion,
) -> ProjectEditingErrorCode | None:
    if expected.session_id != current.session_id:
        return ProjectEditingErrorCode.SESSION_STALE
    if (
        expected.project_id != current.project_id
        or expected.project_revision != current.project_revision
    ):
        return ProjectEditingErrorCode.PROJECT_STALE
    if (
        expected.sequence_id != current.sequence_id
        or expected.graph_id != current.graph_id
    ):
        return ProjectEditingErrorCode.TARGET_STALE
    return None


def _public_result(
    internal: object,
    observation: ProjectEditObservation,
    *,
    fallback_transaction_id: EntityId | None = None,
) -> ProjectEditResult:
    from ._project_history import (
        ProjectEditingErrorCode as InternalErrorCode,
        ProjectEditStatus as InternalStatus,
    )

    status_map = {
        InternalStatus.COMMITTED: ProjectEditStatus.COMMITTED,
        InternalStatus.NO_OP: ProjectEditStatus.NO_OP,
        InternalStatus.CANCELLED: ProjectEditStatus.CANCELLED,
        InternalStatus.REJECTED: ProjectEditStatus.REJECTED,
    }
    internal_status = internal.status  # type: ignore[attr-defined]
    error = internal.error  # type: ignore[attr-defined]
    mapped_error = None
    if error is not None:
        code_map = {
            InternalErrorCode.NOTHING_TO_UNDO: ProjectEditingErrorCode.NOTHING_TO_UNDO,
            InternalErrorCode.NOTHING_TO_REDO: ProjectEditingErrorCode.NOTHING_TO_REDO,
            InternalErrorCode.SESSION_STALE: ProjectEditingErrorCode.SESSION_STALE,
            InternalErrorCode.PROJECT_STALE: ProjectEditingErrorCode.PROJECT_STALE,
            InternalErrorCode.TARGET_STALE: ProjectEditingErrorCode.TARGET_STALE,
            InternalErrorCode.MUTATION_CONFLICT: ProjectEditingErrorCode.MUTATION_CONFLICT,
            InternalErrorCode.HISTORY_CONFLICT: ProjectEditingErrorCode.HISTORY_CONFLICT,
            InternalErrorCode.INVALID_TRANSACTION: ProjectEditingErrorCode.INVALID_REQUEST,
            InternalErrorCode.TRANSACTION_FAILED: ProjectEditingErrorCode.TRANSACTION_FAILED,
        }
        from ._snapshots import thaw_json

        details_value = thaw_json(error.details)
        details = details_value if isinstance(details_value, dict) else {}
        cause_code = details.get("core_code")
        cause_path = details.get("path")
        mapped_error = ProjectEditingError(
            code_map[error.code],
            error.message,
            details=details,
            cause_code=cause_code if isinstance(cause_code, str) else None,
            cause_path=cause_path if isinstance(cause_path, str) else None,
        )
    transaction_id = internal.transaction_id  # type: ignore[attr-defined]
    return ProjectEditResult(
        status=status_map[internal_status],
        observation=observation,
        transaction_id=transaction_id or fallback_transaction_id,
        entry_id=internal.entry_id,  # type: ignore[attr-defined]
        error=mapped_error,
    )


def _core_rejected(
    error: CoreError,
    observation: ProjectEditObservation,
    *,
    transaction_id: EntityId,
) -> ProjectEditResult:
    details: dict[str, JSONValue] = dict(error.details)
    if error.entity_id is not None:
        details["entity_id"] = error.entity_id
    return _rejected(
        ProjectEditingErrorCode.TRANSACTION_FAILED,
        "Core or Sequence Model rejected the Project edit request",
        observation,
        details=details,
        cause_code=error.code.value,
        cause_path=error.path,
        transaction_id=transaction_id,
    )


def _rejected(
    code: ProjectEditingErrorCode,
    message: str,
    observation: ProjectEditObservation,
    *,
    details: dict[str, JSONValue] | None = None,
    cause_code: str | None = None,
    cause_path: str | None = None,
    transaction_id: EntityId | None = None,
) -> ProjectEditResult:
    return ProjectEditResult(
        status=ProjectEditStatus.REJECTED,
        observation=observation,
        transaction_id=transaction_id,
        error=ProjectEditingError(
            code,
            message,
            details=details,
            cause_code=cause_code,
            cause_path=cause_path,
        ),
    )


from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .project_edits import ProjectEditRequest
