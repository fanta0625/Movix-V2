from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from threading import Lock
from typing import Callable, TypeAlias
from uuid import uuid4

from movix.core import (
    CoreError,
    EntityId,
    MediaPathFlavor,
    Project,
    ProjectDocumentContext,
    PROJECT_JSON_SCHEMA,
)
from movix.editing import (
    AddCaptionTrackEdit,
    AddGraphicsTrackEdit,
    AddTrackEdit,
    AppendClipsEdit,
    DeleteClipEdit,
    DuplicateGraphicsObjectEdit,
    ImportMediaAssetsEdit,
    InsertCaptionCuesEdit,
    InsertClipsEdit,
    InsertGraphicsObjectsEdit,
    OverwriteClipsEdit,
    PasteClipsEdit,
    PlaceClipsEdit,
    RelinkMediaAssetEdit,
    RemoveCaptionCuesEdit,
    RemoveCaptionTrackEdit,
    RemoveGraphicsObjectsEdit,
    RemoveMediaAssetEdit,
    RemoveTrackEdit,
    ReorderTrackEdit,
    ReplaceMediaAssetEdit,
    ReselectMediaStreamsEdit,
)
from movix.core._validation import validate_entity_id
from movix.core._project_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.editing._project_history import (
    PreparedProjectCommit,
    ProjectEditResult as _InternalProjectEditResult,
    ProjectHistoryState,
)
from movix.editing._project_history_engine import (
    ProjectPreparationResult,
    prepare_project_execute,
    prepare_project_redo,
    prepare_project_undo,
)
from movix.editing.project_edits import (
    ProjectEditRequest,
    _build_project_mutation_transaction,
    _new_transaction_id,
)
from movix.editing.project_result import (
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditResult,
)
from movix.editing.project_session import (
    ProjectEditObservation,
    ProjectEditSession,
    ProjectEditVersion,
    _bind_project_edit_session,
    _core_rejected,
    _editing_observation,
    _public_result,
    _rejected,
    _version_mismatch,
)

from .project_storage import ProjectStorageError


ProjectLike: TypeAlias = Project
ProjectSnapshotLike: TypeAlias = (
    ProjectSemanticSnapshot
)


def _clone_project(project: ProjectLike) -> ProjectLike:
    """Clone the Project without a second session/owner."""
    return project._clone_for_edit()


def _project_snapshot(project: ProjectLike) -> ProjectSnapshotLike:
    """Canonical semantic snapshot of the Project."""
    return create_project_semantic_snapshot(project)


def _is_project(value: object) -> bool:
    return isinstance(value, Project)


def _is_project_snapshot(value: object) -> bool:
    return isinstance(
        value, ProjectSemanticSnapshot
    )


class DocumentSourceKind(str, Enum):
    CANONICAL = "canonical"
    RECOVERED = "recovered"


class ProjectSessionStatus(str, Enum):
    READY = "ready"
    SAVING = "saving"
    CLOSE_PREPARING = "close_preparing"
    CLOSING = "closing"
    CLOSED = "closed"


class ProjectSessionOperationStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class ProjectSessionErrorCode(str, Enum):
    SESSION_NOT_READY = "project_session_not_ready"
    OPERATION_ACTIVE = "project_session_operation_active"
    OPERATION_STALE = "project_session_operation_stale"
    PROJECT_STALE = "project_session_project_stale"
    SAVE_AS_REQUIRED = "project_session_save_as_required"
    PUBLICATION_PLAN_MISMATCH = "project_session_publication_plan_mismatch"


@dataclass(frozen=True, slots=True)
class ProjectSessionError:
    code: ProjectSessionErrorCode
    message: str
    phase: str
    operation_id: EntityId | None = None
    path: Path | None = None
    cause_code: str | None = None
    cause_path: str | None = None
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, ProjectSessionErrorCode):
            raise TypeError("code must be a ProjectSessionErrorCode")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be non-empty")
        if not isinstance(self.phase, str) or not self.phase.strip():
            raise ValueError("phase must be non-empty")
        if self.operation_id is not None:
            validate_entity_id(self.operation_id)
        if self.path is not None and not isinstance(self.path, Path):
            raise TypeError("path must be a Path or None")
        if self.path is not None and not self.path.is_absolute():
            raise ValueError("path must be absolute when present")
        for field_name in ("cause_code", "cause_path"):
            value = getattr(self, field_name)
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{field_name} must be non-empty when present")
        if not isinstance(self.details, tuple) or any(
            not isinstance(item, tuple)
            or len(item) != 2
            or not all(isinstance(value, str) for value in item)
            for item in self.details
        ):
            raise TypeError("details must be tuple[tuple[str, str], ...]")


@dataclass(frozen=True, slots=True)
class ProjectSessionState:
    status: ProjectSessionStatus
    session_id: EntityId
    operation_id: EntityId | None
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    display_name: str
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str
    project_revision: int
    session_revision: int
    is_dirty: bool
    last_error: ProjectSessionError | ProjectStorageError | None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ProjectSessionStatus):
            raise TypeError("status must be a ProjectSessionStatus")
        for field_name in ("session_id", "project_id", "sequence_id", "graph_id"):
            validate_entity_id(getattr(self, field_name))
        if self.operation_id is not None:
            validate_entity_id(self.operation_id)
        if not isinstance(self.display_name, str):
            raise TypeError("display_name must be a string")
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError("path must be an absolute Path")
        if not isinstance(self.source_kind, DocumentSourceKind):
            raise TypeError("source_kind must be a DocumentSourceKind")
        if not isinstance(self.source_schema, str) or not self.source_schema.strip():
            raise ValueError("source_schema must be non-empty")
        for field_name in ("project_revision", "session_revision"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-bool non-negative integer")
        if not isinstance(self.is_dirty, bool):
            raise TypeError("is_dirty must be a bool")
        if self.last_error is not None and not isinstance(
            self.last_error, (ProjectSessionError, ProjectStorageError)
        ):
            raise TypeError("last_error must be a session or storage error")


@dataclass(frozen=True, slots=True)
class ProjectSessionObservation:
    state: ProjectSessionState
    project: Project | None
    semantic_snapshot: ProjectSemanticSnapshot | None
    editing: ProjectEditObservation

    def __post_init__(self) -> None:
        if not isinstance(self.state, ProjectSessionState):
            raise TypeError("state must be a ProjectSessionState")
        if not isinstance(self.editing, ProjectEditObservation):
            raise TypeError("editing must be a ProjectEditObservation")
        version = self.editing.version
        if (
            version.session_id != self.state.session_id
            or version.project_id != self.state.project_id
            or version.sequence_id != self.state.sequence_id
            or version.graph_id != self.state.graph_id
            or version.project_revision != self.state.project_revision
        ):
            raise ValueError("editing correlation must match ProjectSession state")
        if self.state.status is ProjectSessionStatus.CLOSED:
            if self.project is not None or self.semantic_snapshot is not None:
                raise ValueError("CLOSED observation cannot expose Project or snapshot")
            return
        if not isinstance(
            self.project, Project
        ) or not isinstance(
            self.semantic_snapshot,
            ProjectSemanticSnapshot,
        ):
            raise TypeError(
                "active observation requires target Project and Core snapshot"
            )
        self.project.validate()
        if (
            self.project.id != self.state.project_id
            or self.project.sequence.id != self.state.sequence_id
            or self.project.timeline.id != self.state.graph_id
            or self.project.name != self.state.display_name
        ):
            raise ValueError("active Project identity must match ProjectSession state")
        if _project_snapshot(self.project) != self.semantic_snapshot:
            raise ValueError("semantic_snapshot must match the active target Project")


@dataclass(frozen=True, slots=True)
class ProjectSessionOperationResult:
    status: ProjectSessionOperationStatus
    operation_id: EntityId | None
    session_id: EntityId
    observation: ProjectSessionObservation
    error: ProjectSessionError | ProjectStorageError | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ProjectSessionOperationStatus):
            raise TypeError("status must be a ProjectSessionOperationStatus")
        validate_entity_id(self.session_id)
        if not isinstance(self.observation, ProjectSessionObservation):
            raise TypeError("observation must be a ProjectSessionObservation")
        if self.observation.state.session_id != self.session_id:
            raise ValueError("observation must match result session_id")
        if self.status is ProjectSessionOperationStatus.NO_OP:
            if self.operation_id is not None or self.error is not None:
                raise ValueError("NO_OP cannot carry operation_id or error")
        else:
            if self.operation_id is None:
                raise ValueError("terminal operation result requires operation_id")
            validate_entity_id(self.operation_id)
        if self.status is ProjectSessionOperationStatus.REJECTED:
            if not isinstance(self.error, (ProjectSessionError, ProjectStorageError)):
                raise ValueError("REJECTED requires a typed error")
            if self.error.operation_id != self.operation_id:
                raise ValueError(
                    "REJECTED error operation_id must match result operation_id"
                )
        elif self.error is not None:
            raise ValueError("non-REJECTED result cannot carry error")


@dataclass(frozen=True, slots=True)
class _StageProjectSessionRequest:
    operation_id: EntityId
    session_id: EntityId
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot
    source_kind: DocumentSourceKind
    source_schema: str
    path: Path
    saved_baseline: ProjectSemanticSnapshot | None

    def __post_init__(self) -> None:
        validate_entity_id(self.operation_id)
        validate_entity_id(self.session_id)
        if not isinstance(self.project, Project):
            raise TypeError("project must be a target Project")
        if not isinstance(self.semantic_snapshot, ProjectSemanticSnapshot):
            raise TypeError("semantic_snapshot must be a Core ProjectSemanticSnapshot")
        if self.saved_baseline is not None and not isinstance(
            self.saved_baseline,
            ProjectSemanticSnapshot,
        ):
            raise TypeError("saved_baseline must be a Core ProjectSemanticSnapshot or None")
        if not isinstance(self.source_kind, DocumentSourceKind):
            raise TypeError("source_kind must be a DocumentSourceKind")
        if not isinstance(self.source_schema, str) or not self.source_schema.strip():
            raise ValueError("source_schema must be non-empty")
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError("path must be an absolute Path")


@dataclass(frozen=True, slots=True)
class _ProjectSessionPublication:
    session: ProjectSession


@dataclass(frozen=True, slots=True)
class _EditingStateObservation:
    state_id: EntityId
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    project_revision: int
    history: ProjectHistoryState


@dataclass(frozen=True, slots=True)
class _PublishedSessionState:
    state_id: EntityId
    project: Project
    history: ProjectHistoryState
    semantic_snapshot: ProjectSemanticSnapshot
    saved_baseline: ProjectSemanticSnapshot | None
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str
    source_context_id: EntityId
    source_context_revision: int
    project_revision: int
    session_revision: int
    status: ProjectSessionStatus
    operation_id: EntityId | None
    last_error: ProjectSessionError | ProjectStorageError | None

    @property
    def dirty(self) -> bool:
        return self.saved_baseline is None or self.semantic_snapshot != self.saved_baseline


class _SessionPersistenceKind(str, Enum):
    """Closed set of durable transitions an internal observer may depend on."""

    PERSISTENT_EDIT = "persistent_edit"
    SAVE = "save"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class _SessionPersistenceFact:
    """Immutable, Project-free fact published after one durable transition.

    It deliberately carries no live Project, history object or storage
    reference, so an observer can never become a second owner of the session.
    """

    kind: _SessionPersistenceKind
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    display_name: str
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str
    project_revision: int
    session_revision: int
    is_dirty: bool
    semantic_sha256: str
    saved_baseline_sha256: str | None
    important: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.kind, _SessionPersistenceKind):
            raise TypeError("kind must be a _SessionPersistenceKind")
        for field_name in (
            "session_id",
            "project_id",
            "sequence_id",
            "graph_id",
        ):
            validate_entity_id(getattr(self, field_name))
        if not isinstance(self.display_name, str):
            raise TypeError("display_name must be a string")
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError("path must be an absolute Path")
        if not isinstance(self.source_kind, DocumentSourceKind):
            raise TypeError("source_kind must be a DocumentSourceKind")
        if not isinstance(self.source_schema, str) or not self.source_schema.strip():
            raise ValueError("source_schema must be non-empty")
        for field_name in ("project_revision", "session_revision"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    f"{field_name} must be a non-bool non-negative integer"
                )
        if not isinstance(self.is_dirty, bool):
            raise TypeError("is_dirty must be a bool")
        if not isinstance(self.important, bool):
            raise TypeError("important must be a bool")
        _validate_sha256(self.semantic_sha256, field_name="semantic_sha256")
        if self.saved_baseline_sha256 is not None:
            _validate_sha256(
                self.saved_baseline_sha256, field_name="saved_baseline_sha256"
            )


@dataclass(frozen=True, slots=True)
class _RecoverySnapshotCapture:
    """One complete, consistent Project version taken under the session lock."""

    fact: _SessionPersistenceFact
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot


@dataclass(frozen=True, slots=True)
class _ProjectSessionSourceContext:
    session_id: EntityId
    source_context_id: EntityId
    source_context_revision: int
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str
    document_context: ProjectDocumentContext

    def __post_init__(self) -> None:
        validate_entity_id(self.session_id)
        validate_entity_id(self.source_context_id)
        if (
            isinstance(self.source_context_revision, bool)
            or not isinstance(self.source_context_revision, int)
            or self.source_context_revision < 0
        ):
            raise ValueError(
                "source_context_revision must be a non-bool non-negative integer"
            )
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError("path must be an absolute Path")
        if not isinstance(self.source_kind, DocumentSourceKind):
            raise TypeError("source_kind must be a DocumentSourceKind")
        if not isinstance(self.source_schema, str) or not self.source_schema.strip():
            raise ValueError("source_schema must be non-empty")
        if not isinstance(self.document_context, ProjectDocumentContext):
            raise TypeError("document_context must be a ProjectDocumentContext")
        if self.document_context != _document_context_from_path(self.path):
            raise ValueError("document_context must match the exact ProjectSession path")


@dataclass(frozen=True, slots=True)
class _ProjectSessionExitObservation:
    session_id: EntityId
    status: ProjectSessionStatus
    operation_id: EntityId | None
    display_name: str
    path: Path
    source_kind: DocumentSourceKind
    project_revision: int
    session_revision: int
    semantic_sha256: str
    is_dirty: bool
    has_attention: bool


@dataclass(frozen=True, slots=True)
class _FrozenSaveCandidate:
    operation_id: EntityId
    session_id: EntityId
    captured: _PublishedSessionState
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot
    path: Path


@dataclass(frozen=True, slots=True)
class _SaveAdmissionRejection:
    capture: _SessionRejectionCapture
    operation_id: EntityId


@dataclass(frozen=True, slots=True)
class _CompletedSaveState:
    operation_id: EntityId
    state: _PublishedSessionState
    status: ProjectSessionOperationStatus
    error: ProjectSessionError | ProjectStorageError | None


@dataclass(frozen=True, slots=True)
class _PreparedSave:
    operation_id: EntityId
    session_id: EntityId
    saving_state_id: EntityId
    project_revision: int
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot
    history: ProjectHistoryState
    saved_baseline: ProjectSemanticSnapshot | None
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str


@dataclass(frozen=True, slots=True)
class _PreparedClose:
    operation_id: EntityId
    session_id: EntityId
    state_id: EntityId


@dataclass(frozen=True, slots=True)
class _FrozenCloseSaveCandidate:
    prepared_close: _PreparedClose
    captured: _PublishedSessionState
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot


@dataclass(frozen=True, slots=True)
class _PreparedCloseSave:
    operation_id: EntityId
    session_id: EntityId
    saving_state_id: EntityId
    project_revision: int
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot
    history: ProjectHistoryState
    saved_baseline: ProjectSemanticSnapshot | None
    path: Path
    source_kind: DocumentSourceKind
    source_schema: str


@dataclass(frozen=True, slots=True)
class _CloseStateRejection:
    capture: _SessionRejectionCapture
    operation_id: EntityId


@dataclass(frozen=True, slots=True)
class _CompletedCloseState:
    operation_id: EntityId
    status: ProjectSessionOperationStatus
    state: _PublishedSessionState | None
    terminal_observation: ProjectSessionObservation | None
    error: ProjectSessionError | ProjectStorageError | None


_SaveCandidatePreparation: TypeAlias = (
    _FrozenSaveCandidate | ProjectSessionOperationResult
)
_SaveAdmission: TypeAlias = _PreparedSave | _SaveAdmissionRejection
_SaveStateCompletion: TypeAlias = _CompletedSaveState | _SaveAdmissionRejection
_SavePreparation: TypeAlias = _PreparedSave | ProjectSessionOperationResult
_ClosePreparation: TypeAlias = _PreparedClose | ProjectSessionOperationResult
_CloseStatePreparation: TypeAlias = _PreparedClose | _CloseStateRejection
_CloseSaveCandidatePreparation: TypeAlias = (
    _FrozenCloseSaveCandidate | _CloseStateRejection
)
_CloseSaveAdmission: TypeAlias = _PreparedCloseSave | _CloseStateRejection
_CloseStateCompletion: TypeAlias = _CompletedCloseState | _CloseStateRejection
_CloseSavePreparation: TypeAlias = (
    _PreparedCloseSave | ProjectSessionOperationResult
)
_SessionRejectionCapture: TypeAlias = tuple[
    _PublishedSessionState | None,
    ProjectSessionObservation | None,
    ProjectSessionError,
]
_CONSTRUCTION_TOKEN = object()


class ProjectSession:
    """Private PS-I1 owner for one exact target Project session."""

    __slots__ = (
        "_editing",
        "_graph_id",
        "_lock",
        "_persistence_listeners",
        "_project_id",
        "_prepared_edits",
        "_published",
        "_sequence_id",
        "_session_id",
        "_terminal_editing",
        "_terminal_observation",
        "_terminal_source_context",
    )

    def __init__(
        self,
        *,
        _token: object,
        session_id: EntityId,
        project: Project,
        semantic_snapshot: ProjectSemanticSnapshot,
        saved_baseline: ProjectSemanticSnapshot | None,
        path: Path,
        source_kind: DocumentSourceKind,
        source_schema: str,
    ) -> None:
        if _token is not _CONSTRUCTION_TOKEN:
            raise TypeError("ProjectSession has no public constructor")
        self._lock = Lock()
        self._session_id = session_id
        self._project_id = project.id
        self._sequence_id = project.sequence.id
        self._graph_id = project.timeline.id
        history = ProjectHistoryState(
            session_id=session_id,
            project_id=project.id,
            sequence_id=project.sequence.id,
        )
        self._published: _PublishedSessionState | None = _PublishedSessionState(
            state_id=_new_id("state"),
            project=project,
            history=history,
            semantic_snapshot=semantic_snapshot,
            saved_baseline=saved_baseline,
            path=path,
            source_kind=source_kind,
            source_schema=source_schema,
            source_context_id=_new_id("source-context"),
            source_context_revision=0,
            project_revision=0,
            session_revision=0,
            status=ProjectSessionStatus.READY,
            operation_id=None,
            last_error=None,
        )
        self._terminal_editing: ProjectEditObservation | None = None
        self._terminal_observation: ProjectSessionObservation | None = None
        self._terminal_source_context: _ProjectSessionSourceContext | None = None
        self._prepared_edits: dict[EntityId, PreparedProjectCommit] = {}
        self._persistence_listeners: dict[
            int, Callable[[_SessionPersistenceFact], None]
        ] = {}
        self._editing = _bind_project_edit_session(self)

    @property
    def session_id(self) -> EntityId:
        return self._session_id

    @property
    def project_id(self) -> EntityId:
        return self._project_id

    @property
    def sequence_id(self) -> EntityId:
        return self._sequence_id

    @property
    def graph_id(self) -> EntityId:
        return self._graph_id

    @property
    def editing(self) -> ProjectEditSession:
        return self._editing

    def _observe_source_context(self) -> _ProjectSessionSourceContext:
        """Return the session-owned immutable source-context projection."""
        with self._lock:
            state = self._published
            if state is not None:
                return _source_context_from_state(state, self._session_id)
            if self._terminal_source_context is None:
                raise AssertionError("terminal ProjectSession source context is missing")
            return self._terminal_source_context

    def _subscribe_persistence(
        self,
        listener: Callable[[_SessionPersistenceFact], None],
    ) -> Callable[[], None]:
        """Register one internal observer of committed durable transitions.

        The observer receives Project-free immutable facts after the state
        replacement has already been published. Consumers may only schedule
        their own work from a fact; a fact never grants mutation authority, and
        a raising observer can never fail an already committed edit or Save.
        """

        if not callable(listener):
            raise TypeError("listener must be callable")
        token = id(listener)
        with self._lock:
            previous = self._persistence_listeners.get(token)
            if previous is not None and previous is not listener:
                raise ValueError("persistence listener identity is ambiguous")
            self._persistence_listeners[token] = listener

        def dispose() -> None:
            with self._lock:
                current = self._persistence_listeners.get(token)
                if current is listener:
                    del self._persistence_listeners[token]

        return dispose

    def _recovery_fact(self) -> _SessionPersistenceFact | None:
        """Return the current durable fact, or ``None`` once terminal."""
        with self._lock:
            state = self._published
        if state is None:
            return None
        return _persistence_fact_from_state(
            state,
            self._session_id,
            _SessionPersistenceKind.PERSISTENT_EDIT,
        )

    def _capture_recovery_snapshot(self) -> _RecoverySnapshotCapture | None:
        """Clone one complete Project version for an external read-only copy.

        The clone is taken from a single published state under the session
        lock, so the returned version is internally consistent even when
        editing continues immediately afterwards.
        """
        with self._lock:
            state = self._published
            if state is None or not state.dirty:
                return None
            if state.status is ProjectSessionStatus.CLOSED:
                return None
            snapshot = state.semantic_snapshot
            try:
                project = _clone_project(state.project)
            except (CoreError, TypeError, ValueError):
                return None
            fact = _persistence_fact_from_state(
                state,
                self._session_id,
                _SessionPersistenceKind.PERSISTENT_EDIT,
            )
        return _RecoverySnapshotCapture(
            fact=fact,
            project=project,
            semantic_snapshot=snapshot,
        )

    def _publish_persistence(self, fact: _SessionPersistenceFact | None) -> None:
        """Deliver one fact to the current internal observers, never raising."""
        if fact is None:
            return
        with self._lock:
            listeners = tuple(self._persistence_listeners.values())
        for listener in listeners:
            try:
                listener(fact)
            except BaseException:
                # A broken observer must never fail a committed edit or Save,
                # nor replace the session's own error projection.
                continue

    def observe(self) -> ProjectSessionObservation:
        with self._lock:
            state = self._published
            terminal = self._terminal_observation
        if state is None:
            if terminal is None:
                raise AssertionError("terminal ProjectSession observation is missing")
            return terminal
        return _observation_from_state(state, self._session_id)

    def _observe_exit(self) -> _ProjectSessionExitObservation:
        """Project-free immutable projection for Workspace lifecycle admission."""
        with self._lock:
            state = self._published
            if state is None:
                raise RuntimeError("closed ProjectSession cannot join Exit admission")
            return _ProjectSessionExitObservation(
                session_id=self._session_id,
                status=state.status,
                operation_id=state.operation_id,
                display_name=state.project.name,
                path=state.path,
                source_kind=state.source_kind,
                project_revision=state.project_revision,
                session_revision=state.session_revision,
                semantic_sha256=state.semantic_snapshot.sha256,
                is_dirty=state.dirty,
                has_attention=state.last_error is not None,
            )

    def observe_editing(self) -> ProjectEditObservation:
        with self._lock:
            state = self._published
            terminal = self._terminal_editing
            if state is not None:
                return _editing_observation(_editing_state(state, self._session_id))
        if terminal is None:
            raise AssertionError("terminal editing observation is missing")
        return terminal

    def execute_editing(self, request: ProjectEditRequest) -> ProjectEditResult:
        prepared = self._prepare_execute(request)
        if isinstance(prepared, ProjectEditResult):
            return prepared
        return self._commit_edit(
            prepared,
            important=_request_is_important_mutation(request),
        )

    def undo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._replay(expected=expected, undo=True)

    def redo_editing(self, *, expected: ProjectEditVersion) -> ProjectEditResult:
        return self._replay(expected=expected, undo=False)

    def _prepare_execute(
        self,
        request: ProjectEditRequest,
    ) -> PreparedProjectCommit | ProjectEditResult:
        if not isinstance(request, ProjectEditRequest):
            raise TypeError("request must be a ProjectEditRequest")
        captured = self._capture_editable()
        transaction_id = request.transaction_id or _new_transaction_id()
        if isinstance(captured, ProjectEditResult):
            return _with_transaction(captured, transaction_id)
        state, observation = captured
        mismatch = _version_mismatch(request.expected, observation.version)
        if mismatch is not None:
            return _rejected(
                mismatch,
                "Project edit request correlation is stale",
                observation,
                transaction_id=transaction_id,
            )
        try:
            project = _clone_project(state.project)
            transaction = _build_project_mutation_transaction(
                candidate=project,
                session_id=self._session_id,
                project_revision=state.project_revision,
                request=request,
                transaction_id=transaction_id,
            )
        except CoreError as error:
            return _core_rejected(error, observation, transaction_id=transaction_id)
        except (TypeError, ValueError) as error:
            return _rejected(
                ProjectEditingErrorCode.INVALID_REQUEST,
                "Project edit request could not form one valid transaction",
                observation,
                details={"exception_type": type(error).__name__},
                transaction_id=transaction_id,
            )
        prepared = prepare_project_execute(
            candidate=state.project,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            transaction=transaction,
            entry_id=_new_id("entry"),
            prepare_id=_new_id("prepare"),
        )
        return self._finish_preparation(prepared, state.state_id)

    def _replay(self, *, expected: ProjectEditVersion, undo: bool) -> ProjectEditResult:
        if not isinstance(expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        captured = self._capture_editable()
        if isinstance(captured, ProjectEditResult):
            return captured
        state, observation = captured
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
        prepare = prepare_project_undo if undo else prepare_project_redo
        prepared = prepare(
            candidate=state.project,
            history=state.history,
            project_revision=state.project_revision,
            session_id=self._session_id,
            base_state_id=state.state_id,
            prepare_id=_new_id("prepare"),
        )
        finished = self._finish_preparation(prepared, state.state_id)
        if isinstance(finished, ProjectEditResult):
            return _with_transaction(finished, transaction_id)
        return self._commit_edit(finished, fallback_transaction_id=transaction_id)

    def _capture_editable(
        self,
    ) -> tuple[_PublishedSessionState, ProjectEditObservation] | ProjectEditResult:
        with self._lock:
            state = self._published
            terminal = self._terminal_editing
            if state is None:
                if terminal is None:
                    raise AssertionError("terminal editing observation is missing")
                return _rejected(
                    ProjectEditingErrorCode.SESSION_STALE,
                    "Project Session is terminal",
                    terminal,
                )
            observation = _editing_observation(_editing_state(state, self._session_id))
            if state.status is not ProjectSessionStatus.READY:
                return _rejected(
                    ProjectEditingErrorCode.SESSION_NOT_EDITABLE,
                    "Project Session is not accepting edits",
                    observation,
                )
            return state, observation

    def _finish_preparation(
        self,
        result: ProjectPreparationResult,
        expected_state_id: EntityId,
    ) -> PreparedProjectCommit | ProjectEditResult:
        with self._lock:
            state = self._published
            if state is None or state.state_id != expected_state_id:
                observation = (
                    self._terminal_editing
                    if state is None
                    else _editing_observation(_editing_state(state, self._session_id))
                )
                if observation is None:
                    raise AssertionError("editing observation is missing")
                return _rejected(
                    ProjectEditingErrorCode.PROJECT_STALE,
                    "Exact Project editing state was replaced",
                    observation,
                    transaction_id=result.transaction_id,
                )
            observation = _editing_observation(_editing_state(state, self._session_id))
            if isinstance(result, _InternalProjectEditResult):
                return _public_result(result, observation)
            if result.prepare_id in self._prepared_edits:
                return _rejected(
                    ProjectEditingErrorCode.INVALID_REQUEST,
                    "Project edit prepare identity was already issued",
                    observation,
                    transaction_id=result.transaction_id,
                )
            self._prepared_edits[result.prepare_id] = result
        return result

    def _commit_edit(
        self,
        prepared: PreparedProjectCommit,
        *,
        fallback_transaction_id: EntityId | None = None,
        important: bool = False,
    ) -> ProjectEditResult:
        with self._lock:
            state = self._published
            prepared_is_owned = self._prepared_edits.get(prepared.prepare_id) is prepared
            invalid = (
                state is None
                or state.status is not ProjectSessionStatus.READY
                or prepared.session_id != self._session_id
                or (
                    state is not None
                    and prepared.base_state_id != state.state_id
                )
                or (
                    state is not None
                    and prepared.expected_project_revision != state.project_revision
                )
                or not prepared_is_owned
            )
            if invalid:
                observation = (
                    self._terminal_editing
                    if state is None
                    else _editing_observation(_editing_state(state, self._session_id))
                )
                if observation is None:
                    raise AssertionError("editing observation is missing")
                if prepared_is_owned:
                    del self._prepared_edits[prepared.prepare_id]
                if state is None:
                    error_code = ProjectEditingErrorCode.SESSION_STALE
                    error_message = "Project Session is terminal"
                    error_details = {"reason": "session_closed"}
                elif state.status is not ProjectSessionStatus.READY:
                    error_code = ProjectEditingErrorCode.PROJECT_STALE
                    error_message = "Prepared Project edit is stale"
                    error_details = {}
                else:
                    error_code = ProjectEditingErrorCode.PROJECT_STALE
                    error_message = "Prepared Project edit is stale"
                    error_details = {}
                return _rejected(
                    error_code,
                    error_message,
                    observation,
                    details=error_details,
                    transaction_id=prepared.transaction_id or fallback_transaction_id,
                )
            captured = state
        try:
            project = _clone_project(prepared.next_candidate)
            snapshot = _project_snapshot(project)
        except (CoreError, TypeError, ValueError) as error:
            return _rejected(
                ProjectEditingErrorCode.TRANSACTION_FAILED,
                "Prepared Project edit could not be isolated",
                self.observe_editing(),
                details={"exception_type": type(error).__name__},
                transaction_id=prepared.transaction_id,
            )
        with self._lock:
            current = self._published
            if current is not captured:
                observation = (
                    self._terminal_editing
                    if current is None
                    else _editing_observation(_editing_state(current, self._session_id))
                )
                if observation is None:
                    raise AssertionError("editing observation is missing")
                if self._prepared_edits.get(prepared.prepare_id) is prepared:
                    del self._prepared_edits[prepared.prepare_id]
                if current is None:
                    error_code = ProjectEditingErrorCode.SESSION_STALE
                    error_message = "Project Session is terminal"
                    error_details = {"reason": "session_closed"}
                elif current.status is not ProjectSessionStatus.READY:
                    error_code = ProjectEditingErrorCode.PROJECT_STALE
                    error_message = "Prepared Project edit base state was replaced"
                    error_details = {}
                else:
                    error_code = ProjectEditingErrorCode.PROJECT_STALE
                    error_message = "Prepared Project edit base state was replaced"
                    error_details = {}
                return _rejected(
                    error_code,
                    error_message,
                    observation,
                    details=error_details,
                    transaction_id=prepared.transaction_id,
                )
            if snapshot != prepared.next_candidate_snapshot:
                return _rejected(
                    ProjectEditingErrorCode.TRANSACTION_FAILED,
                    (
                        "Prepared Project candidate no longer matches its "
                        "semantic snapshot"
                    ),
                    _editing_observation(_editing_state(current, self._session_id)),
                    details={"reason": "prepared_candidate_snapshot_mismatch"},
                    transaction_id=prepared.transaction_id,
                )
            next_state = replace(
                current,
                state_id=_new_id("state"),
                project=project,
                history=prepared.next_history,
                semantic_snapshot=snapshot,
                project_revision=prepared.next_project_revision,
                session_revision=current.session_revision + 1,
                last_error=None,
            )
            self._published = next_state
            del self._prepared_edits[prepared.prepare_id]
            observation = _editing_observation(_editing_state(next_state, self._session_id))
            fact = _persistence_fact_from_state(
                next_state,
                self._session_id,
                _SessionPersistenceKind.PERSISTENT_EDIT,
                important=important,
            )
        self._publish_persistence(fact)
        return _public_result(
            _InternalProjectEditResult(
                status=_internal_committed_status(),
                transaction_id=prepared.transaction_id,
                entry_id=_committed_entry_id(captured.history, prepared.next_history),
            ),
            observation,
            fallback_transaction_id=fallback_transaction_id,
        )

    def _freeze_save_candidate(
        self,
        *,
        operation_id: EntityId,
        target: Path | None = None,
    ) -> _SaveCandidatePreparation:
        operation_id = validate_entity_id(operation_id)
        if target is not None and (
            not isinstance(target, Path) or not target.is_absolute()
        ):
            raise ValueError("target must be an absolute Path")
        rejection: _SessionRejectionCapture | None = None
        clean_state: _PublishedSessionState | None = None
        with self._lock:
            captured = self._published
            if captured is None:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.SESSION_NOT_READY,
                    (
                        "Project Session is not ready to Save As"
                        if target is not None
                        else "Project Session is not ready to save"
                    ),
                    "save_as_admission" if target is not None else "save_admission",
                    operation_id,
                )
            elif captured.status is not ProjectSessionStatus.READY:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_ACTIVE,
                    "Project Session already has an active operation",
                    "save_as_admission" if target is not None else "save_admission",
                    operation_id,
                )
            elif target is None and not captured.dirty:
                clean_state = captured
            elif (
                target is None
                and captured.source_kind is not DocumentSourceKind.CANONICAL
            ):
                rejection = self._record_session_error_locked(
                    ProjectSessionErrorCode.SAVE_AS_REQUIRED,
                    "Dirty recovered Project requires Save As",
                    "save_admission",
                    operation_id,
                )
        if rejection is not None:
            return self._session_rejection_result(rejection, operation_id)
        if clean_state is not None:
            return ProjectSessionOperationResult(
                status=ProjectSessionOperationStatus.NO_OP,
                operation_id=None,
                session_id=self._session_id,
                observation=_observation_from_state(clean_state, self._session_id),
            )
        if captured is None:
            raise AssertionError("active Save state is missing")
        try:
            frozen_project = _clone_project(captured.project)
            frozen_snapshot = _project_snapshot(frozen_project)
        except (CoreError, TypeError, ValueError):
            with self._lock:
                rejection = self._record_session_error_locked(
                    ProjectSessionErrorCode.PROJECT_STALE,
                    (
                        "Project could not be frozen for Save As"
                        if target is not None
                        else "Project could not be frozen for Save"
                    ),
                    "save_as_prepare" if target is not None else "save_prepare",
                    operation_id,
                )
            return self._session_rejection_result(rejection, operation_id)
        return _FrozenSaveCandidate(
            operation_id=operation_id,
            session_id=self._session_id,
            captured=captured,
            project=frozen_project,
            semantic_snapshot=frozen_snapshot,
            path=captured.path if target is None else target,
        )

    def _admit_frozen_save(
        self,
        candidate: _FrozenSaveCandidate,
    ) -> _SaveAdmission:
        if not isinstance(candidate, _FrozenSaveCandidate):
            raise TypeError("candidate must be a _FrozenSaveCandidate")
        rejection: _SessionRejectionCapture | None = None
        with self._lock:
            captured = candidate.captured
            if (
                candidate.session_id != self._session_id
                or self._published is not captured
                or captured.status is not ProjectSessionStatus.READY
            ):
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.PROJECT_STALE,
                    "Project changed while Save was being prepared",
                    "save_prepare",
                    candidate.operation_id,
                )
                prepared = None
            else:
                saving = replace(
                    captured,
                    state_id=_new_id("state"),
                    status=ProjectSessionStatus.SAVING,
                    operation_id=candidate.operation_id,
                    session_revision=captured.session_revision + 1,
                    last_error=None,
                )
                self._published = saving
                prepared = _PreparedSave(
                    operation_id=candidate.operation_id,
                    session_id=self._session_id,
                    saving_state_id=saving.state_id,
                    project_revision=saving.project_revision,
                    project=candidate.project,
                    semantic_snapshot=candidate.semantic_snapshot,
                    history=saving.history,
                    saved_baseline=saving.saved_baseline,
                    path=candidate.path,
                    source_kind=saving.source_kind,
                    source_schema=saving.source_schema,
                )
        if rejection is not None:
            return _SaveAdmissionRejection(
                rejection,
                candidate.operation_id,
            )
        if prepared is None:
            raise AssertionError("Save preparation did not produce a result")
        return prepared

    def _resolve_save_admission(
        self,
        admission: _SaveAdmission,
    ) -> _SavePreparation:
        if isinstance(admission, _PreparedSave):
            return admission
        if not isinstance(admission, _SaveAdmissionRejection):
            raise TypeError("admission must be a Save admission result")
        return self._session_rejection_result(
            admission.capture,
            admission.operation_id,
        )

    def _prepare_save(self, *, operation_id: EntityId) -> _SavePreparation:
        candidate = self._freeze_save_candidate(operation_id=operation_id)
        if isinstance(candidate, ProjectSessionOperationResult):
            return candidate
        return self._resolve_save_admission(self._admit_frozen_save(candidate))

    def _complete_save_state(
        self,
        prepared: _PreparedSave,
        *,
        succeeded: bool = False,
        cancelled: bool = False,
        error: ProjectSessionError | ProjectStorageError | None = None,
    ) -> _SaveStateCompletion:
        if not isinstance(prepared, _PreparedSave):
            raise TypeError("prepared must be a _PreparedSave")
        if sum((succeeded, cancelled, error is not None)) != 1:
            raise ValueError("exactly one Save outcome must be selected")
        if error is not None:
            if not isinstance(error, (ProjectSessionError, ProjectStorageError)):
                raise TypeError("error must be a session or storage error")
            if error.operation_id != prepared.operation_id:
                raise ValueError(
                    "Save error operation_id must match prepared operation_id"
                )
        rejection: _SessionRejectionCapture | None = None
        fact: _SessionPersistenceFact | None = None
        with self._lock:
            state = self._published
            if (
                state is None
                or state.status is not ProjectSessionStatus.SAVING
                or state.state_id != prepared.saving_state_id
                or state.operation_id != prepared.operation_id
                or prepared.session_id != self._session_id
                or state.project_revision != prepared.project_revision
            ):
                if succeeded:
                    raise RuntimeError(
                        "published Save no longer matches its prepared ProjectSession state"
                    )
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Prepared Save does not match the exact active operation",
                    "save_commit",
                    prepared.operation_id,
                )
                next_error = None
            else:
                next_error = error
                next_state = replace(
                    state,
                    state_id=_new_id("state"),
                    status=ProjectSessionStatus.READY,
                    operation_id=None,
                    saved_baseline=(
                        state.semantic_snapshot if succeeded else state.saved_baseline
                    ),
                    session_revision=state.session_revision + 1,
                    last_error=next_error,
                )
                self._published = next_state
                if succeeded:
                    fact = _persistence_fact_from_state(
                        next_state,
                        self._session_id,
                        _SessionPersistenceKind.SAVE,
                    )
                else:
                    fact = None
        if rejection is not None:
            return _SaveAdmissionRejection(rejection, prepared.operation_id)
        self._publish_persistence(fact)
        status = (
            ProjectSessionOperationStatus.COMMITTED
            if succeeded
            else ProjectSessionOperationStatus.CANCELLED
            if cancelled
            else ProjectSessionOperationStatus.REJECTED
        )
        return _CompletedSaveState(
            operation_id=prepared.operation_id,
            state=next_state,
            status=status,
            error=next_error,
        )

    def _resolve_save_completion(
        self,
        completion: _SaveStateCompletion,
    ) -> ProjectSessionOperationResult:
        if isinstance(completion, _SaveAdmissionRejection):
            return self._session_rejection_result(
                completion.capture,
                completion.operation_id,
            )
        if not isinstance(completion, _CompletedSaveState):
            raise TypeError("completion must be a Save state completion")
        return ProjectSessionOperationResult(
            status=completion.status,
            operation_id=completion.operation_id,
            session_id=self._session_id,
            observation=_observation_from_state(completion.state, self._session_id),
            error=completion.error,
        )

    def _complete_save(
        self,
        prepared: _PreparedSave,
        *,
        succeeded: bool = False,
        cancelled: bool = False,
        error: ProjectSessionError | ProjectStorageError | None = None,
    ) -> ProjectSessionOperationResult:
        completion = self._complete_save_state(
            prepared,
            succeeded=succeeded,
            cancelled=cancelled,
            error=error,
        )
        return self._resolve_save_completion(completion)

    def _prepare_save_as(
        self,
        *,
        operation_id: EntityId,
        target: Path,
    ) -> _SavePreparation:
        candidate = self._freeze_save_candidate(
            operation_id=operation_id,
            target=target,
        )
        if isinstance(candidate, ProjectSessionOperationResult):
            return candidate
        return self._resolve_save_admission(self._admit_frozen_save(candidate))

    def _commit_save_as_state(
        self,
        prepared: _PreparedSave,
    ) -> _CompletedSaveState:
        if not isinstance(prepared, _PreparedSave):
            raise TypeError("prepared must be a _PreparedSave")
        with self._lock:
            state = self._published
            if (
                state is None
                or state.status is not ProjectSessionStatus.SAVING
                or state.state_id != prepared.saving_state_id
                or state.operation_id != prepared.operation_id
                or prepared.session_id != self._session_id
                or state.project_revision != prepared.project_revision
            ):
                raise RuntimeError(
                    "published Save As no longer matches its prepared ProjectSession state"
                )
            next_state = replace(
                state,
                state_id=_new_id("state"),
                status=ProjectSessionStatus.READY,
                operation_id=None,
                saved_baseline=state.semantic_snapshot,
                path=prepared.path,
                source_kind=DocumentSourceKind.CANONICAL,
                source_schema=PROJECT_JSON_SCHEMA,
                source_context_revision=(
                    state.source_context_revision
                    + (
                        1
                        if _source_context_facts_changed(
                            state,
                            path=prepared.path,
                            source_kind=DocumentSourceKind.CANONICAL,
                            source_schema=PROJECT_JSON_SCHEMA,
                        )
                        else 0
                    )
                ),
                session_revision=state.session_revision + 1,
                last_error=None,
            )
            self._published = next_state
            fact = _persistence_fact_from_state(
                next_state,
                self._session_id,
                _SessionPersistenceKind.SAVE,
            )
        self._publish_persistence(fact)
        return _CompletedSaveState(
            operation_id=prepared.operation_id,
            state=next_state,
            status=ProjectSessionOperationStatus.COMMITTED,
            error=None,
        )

    def _commit_save_as(
        self,
        prepared: _PreparedSave,
    ) -> ProjectSessionOperationResult:
        return self._resolve_save_completion(
            self._commit_save_as_state(prepared)
        )

    def _prepare_close_state(
        self,
        *,
        operation_id: EntityId,
    ) -> _CloseStatePreparation:
        operation_id = validate_entity_id(operation_id)
        rejection: _SessionRejectionCapture | None = None
        with self._lock:
            state = self._published
            if state is None:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.SESSION_NOT_READY,
                    "Project Session is not ready to close",
                    "close_admission",
                    operation_id,
                )
                prepared = None
            elif state.status is not ProjectSessionStatus.READY:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_ACTIVE,
                    "Project Session already has an active operation",
                    "close_admission",
                    operation_id,
                )
                prepared = None
            else:
                next_state = replace(
                    state,
                    state_id=_new_id("state"),
                    status=ProjectSessionStatus.CLOSE_PREPARING,
                    operation_id=operation_id,
                    session_revision=state.session_revision + 1,
                    last_error=None,
                )
                self._published = next_state
                prepared = _PreparedClose(
                    operation_id,
                    self._session_id,
                    next_state.state_id,
                )
        if rejection is not None:
            return _CloseStateRejection(rejection, operation_id)
        if prepared is None:
            raise AssertionError("Close preparation did not produce a result")
        return prepared

    def _resolve_close_preparation(
        self,
        preparation: _CloseStatePreparation,
    ) -> _ClosePreparation:
        if isinstance(preparation, _PreparedClose):
            return preparation
        if not isinstance(preparation, _CloseStateRejection):
            raise TypeError("preparation must be a Close state preparation")
        return self._session_rejection_result(
            preparation.capture,
            preparation.operation_id,
        )

    def _prepare_close(self, *, operation_id: EntityId) -> _ClosePreparation:
        return self._resolve_close_preparation(
            self._prepare_close_state(operation_id=operation_id)
        )

    def _freeze_close_save_candidate(
        self,
        prepared_close: _PreparedClose,
    ) -> _CloseSaveCandidatePreparation:
        if not isinstance(prepared_close, _PreparedClose):
            raise TypeError("prepared_close must be a _PreparedClose")
        rejection: _SessionRejectionCapture | None = None
        with self._lock:
            captured = self._published
            if (
                captured is None
                or prepared_close.session_id != self._session_id
                or captured.status is not ProjectSessionStatus.CLOSE_PREPARING
                or captured.state_id != prepared_close.state_id
                or captured.operation_id != prepared_close.operation_id
            ):
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Prepared Close does not match the exact active operation",
                    "close_save_prepare",
                    prepared_close.operation_id,
                )
            elif not captured.dirty:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Close Save requires an exact dirty Project",
                    "close_save_prepare",
                    prepared_close.operation_id,
                )
            elif captured.source_kind is not DocumentSourceKind.CANONICAL:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.SAVE_AS_REQUIRED,
                    "Dirty recovered Project requires Save As",
                    "close_save_prepare",
                    prepared_close.operation_id,
                )
        if rejection is not None:
            return _CloseStateRejection(
                rejection, prepared_close.operation_id
            )
        if captured is None:
            raise AssertionError("active Close Save state is missing")
        try:
            frozen_project = _clone_project(captured.project)
            frozen_snapshot = _project_snapshot(frozen_project)
        except (CoreError, TypeError, ValueError):
            with self._lock:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.PROJECT_STALE,
                    "Project could not be frozen for Close Save",
                    "close_save_prepare",
                    prepared_close.operation_id,
                )
            return _CloseStateRejection(
                rejection, prepared_close.operation_id
            )
        return _FrozenCloseSaveCandidate(
            prepared_close=prepared_close,
            captured=captured,
            project=frozen_project,
            semantic_snapshot=frozen_snapshot,
        )

    def _admit_frozen_close_save_state(
        self,
        candidate: _FrozenCloseSaveCandidate,
    ) -> _CloseSaveAdmission:
        if not isinstance(candidate, _FrozenCloseSaveCandidate):
            raise TypeError("candidate must be a _FrozenCloseSaveCandidate")
        prepared_close = candidate.prepared_close
        captured = candidate.captured
        rejection: _SessionRejectionCapture | None = None
        with self._lock:
            if self._published is not captured:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Close changed while Save was being prepared",
                    "close_save_prepare",
                    prepared_close.operation_id,
                )
                prepared_save = None
            elif candidate.semantic_snapshot != captured.semantic_snapshot:
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.PROJECT_STALE,
                    "Frozen Close Save Project does not match its semantic snapshot",
                    "close_save_prepare",
                    prepared_close.operation_id,
                )
                prepared_save = None
            else:
                saving = replace(
                    captured,
                    state_id=_new_id("state"),
                    status=ProjectSessionStatus.SAVING,
                    session_revision=captured.session_revision + 1,
                    last_error=None,
                )
                self._published = saving
                prepared_save = _PreparedCloseSave(
                    operation_id=prepared_close.operation_id,
                    session_id=self._session_id,
                    saving_state_id=saving.state_id,
                    project_revision=saving.project_revision,
                    project=candidate.project,
                    semantic_snapshot=candidate.semantic_snapshot,
                    history=saving.history,
                    saved_baseline=saving.saved_baseline,
                    path=saving.path,
                    source_kind=saving.source_kind,
                    source_schema=saving.source_schema,
                )
        if rejection is not None:
            return _CloseStateRejection(
                rejection, prepared_close.operation_id
            )
        if prepared_save is None:
            raise AssertionError("Close Save preparation did not produce a result")
        return prepared_save

    def _resolve_close_save_admission(
        self,
        admission: _CloseSaveAdmission,
    ) -> _CloseSavePreparation:
        if isinstance(admission, _PreparedCloseSave):
            return admission
        if not isinstance(admission, _CloseStateRejection):
            raise TypeError("admission must be a Close Save admission")
        return self._session_rejection_result(
            admission.capture,
            admission.operation_id,
        )

    def _prepare_close_save(
        self,
        prepared_close: _PreparedClose,
    ) -> _CloseSavePreparation:
        candidate = self._freeze_close_save_candidate(prepared_close)
        if isinstance(candidate, _CloseStateRejection):
            return self._resolve_close_save_admission(candidate)
        return self._resolve_close_save_admission(
            self._admit_frozen_close_save_state(candidate)
        )

    def _complete_close_save_state(
        self,
        prepared: _PreparedCloseSave,
        *,
        succeeded: bool = False,
        continue_preparing: bool = False,
        cancelled: bool = False,
        error: ProjectSessionError | ProjectStorageError | None = None,
    ) -> _CloseStateCompletion:
        if not isinstance(prepared, _PreparedCloseSave):
            raise TypeError("prepared must be a _PreparedCloseSave")
        if sum((succeeded, cancelled, error is not None)) != 1:
            raise ValueError("exactly one Close Save outcome must be selected")
        if not isinstance(continue_preparing, bool):
            raise TypeError("continue_preparing must be bool")
        if continue_preparing and not succeeded:
            raise ValueError("continue_preparing requires a successful Close Save")
        if error is not None:
            if not isinstance(error, (ProjectSessionError, ProjectStorageError)):
                raise TypeError("error must be a session or storage error")
            if error.operation_id != prepared.operation_id:
                raise ValueError(
                    "Close Save error operation_id must match prepared operation_id"
                )
        rejection: _SessionRejectionCapture | None = None
        with self._lock:
            state = self._published
            if (
                state is None
                or state.status is not ProjectSessionStatus.SAVING
                or state.state_id != prepared.saving_state_id
                or state.operation_id != prepared.operation_id
                or prepared.session_id != self._session_id
                or state.project_revision != prepared.project_revision
                or state.semantic_snapshot != prepared.semantic_snapshot
                or state.history != prepared.history
                or state.saved_baseline != prepared.saved_baseline
                or state.path != prepared.path
                or state.source_kind is not prepared.source_kind
                or state.source_schema != prepared.source_schema
            ):
                if succeeded:
                    raise RuntimeError(
                        "published Close Save no longer matches its prepared "
                        "ProjectSession state"
                    )
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Prepared Close Save does not match the exact active operation",
                    "close_save_commit",
                    prepared.operation_id,
                )
                next_error = None
            else:
                next_error = error
                next_state = replace(
                    state,
                    state_id=_new_id("state"),
                    status=(
                        ProjectSessionStatus.CLOSE_PREPARING
                        if succeeded and continue_preparing
                        else ProjectSessionStatus.CLOSING
                        if succeeded
                        else ProjectSessionStatus.READY
                    ),
                    operation_id=(state.operation_id if succeeded else None),
                    saved_baseline=(
                        state.semantic_snapshot
                        if succeeded
                        else state.saved_baseline
                    ),
                    session_revision=state.session_revision + 1,
                    last_error=next_error,
                )
                self._published = next_state
        if rejection is not None:
            return _CloseStateRejection(rejection, prepared.operation_id)
        status = (
            ProjectSessionOperationStatus.COMMITTED
            if succeeded
            else ProjectSessionOperationStatus.CANCELLED
            if cancelled
            else ProjectSessionOperationStatus.REJECTED
        )
        return _CompletedCloseState(
            status=status,
            operation_id=prepared.operation_id,
            state=next_state,
            terminal_observation=None,
            error=next_error,
        )

    def _complete_close_save(
        self,
        prepared: _PreparedCloseSave,
        *,
        succeeded: bool = False,
        cancelled: bool = False,
        error: ProjectSessionError | ProjectStorageError | None = None,
    ) -> ProjectSessionOperationResult:
        return self._resolve_close_completion(
            self._complete_close_save_state(
                prepared,
                succeeded=succeeded,
                cancelled=cancelled,
                error=error,
            )
        )

    def _cancel_close_state(
        self,
        prepared: _PreparedClose,
        *,
        error: ProjectSessionError | ProjectStorageError | None = None,
    ) -> _CloseStateCompletion:
        return self._transition_close_state(
            prepared,
            expected=ProjectSessionStatus.CLOSE_PREPARING,
            target=ProjectSessionStatus.READY,
            result=(
                ProjectSessionOperationStatus.CANCELLED
                if error is None
                else ProjectSessionOperationStatus.REJECTED
            ),
            error=error,
        )

    def _refresh_close_preparation_state(
        self,
        *,
        operation_id: EntityId,
    ) -> _PreparedClose:
        operation_id = validate_entity_id(operation_id)
        with self._lock:
            state = self._published
            if (
                state is None
                or state.status is not ProjectSessionStatus.CLOSE_PREPARING
                or state.operation_id != operation_id
            ):
                raise RuntimeError(
                    "Close preparation cannot be refreshed outside its exact operation"
                )
            return _PreparedClose(operation_id, self._session_id, state.state_id)

    def _cancel_close(
        self,
        prepared: _PreparedClose,
        *,
        error: ProjectSessionError | ProjectStorageError | None = None,
    ) -> ProjectSessionOperationResult:
        return self._resolve_close_completion(
            self._cancel_close_state(prepared, error=error)
        )

    def _begin_close_state(
        self,
        prepared: _PreparedClose,
    ) -> _CloseStateCompletion:
        return self._transition_close_state(
            prepared,
            expected=ProjectSessionStatus.CLOSE_PREPARING,
            target=ProjectSessionStatus.CLOSING,
            result=ProjectSessionOperationStatus.COMMITTED,
            error=None,
        )

    def _begin_close(self, prepared: _PreparedClose) -> ProjectSessionOperationResult:
        return self._resolve_close_completion(
            self._begin_close_state(prepared)
        )

    def _commit_close_state(
        self,
        *,
        operation_id: EntityId,
    ) -> _CloseStateCompletion:
        operation_id = validate_entity_id(operation_id)
        rejection: _SessionRejectionCapture | None = None
        fact: _SessionPersistenceFact | None = None
        with self._lock:
            state = self._published
            if (
                state is None
                or state.status is not ProjectSessionStatus.CLOSING
                or state.operation_id != operation_id
            ):
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Close terminal correlation is stale",
                    "close_commit",
                    operation_id,
                )
                terminal = None
            else:
                terminal_editing = _editing_observation(
                    _editing_state(state, self._session_id)
                )
                terminal_state = replace(
                    _state_projection(state, self._session_id),
                    status=ProjectSessionStatus.CLOSED,
                    session_revision=state.session_revision + 1,
                    operation_id=operation_id,
                )
                # The terminal close is the one durable transition that ends a
                # tab. It publishes the same CLOSED fact as the prepared-close
                # transition, so an internal observer (the recovery owner) can
                # tell "closed dirty, so the user discarded" from "closed
                # clean" without reading the session again.
                fact = _persistence_fact_from_state(
                    state,
                    self._session_id,
                    _SessionPersistenceKind.CLOSED,
                )
                terminal = ProjectSessionObservation(
                    state=terminal_state,
                    project=None,
                    semantic_snapshot=None,
                    editing=terminal_editing,
                )
                self._terminal_editing = terminal_editing
                self._terminal_observation = terminal
                self._terminal_source_context = _source_context_from_state(
                    state,
                    self._session_id,
                )
                self._published = None
                self._prepared_edits.clear()
        if rejection is not None:
            return _CloseStateRejection(rejection, operation_id)
        if terminal is None:
            raise AssertionError("Close commit did not produce a terminal observation")
        self._publish_persistence(fact)
        return _CompletedCloseState(
            status=ProjectSessionOperationStatus.COMMITTED,
            operation_id=operation_id,
            state=None,
            terminal_observation=terminal,
            error=None,
        )

    def _commit_close(self, *, operation_id: EntityId) -> ProjectSessionOperationResult:
        return self._resolve_close_completion(
            self._commit_close_state(operation_id=operation_id)
        )

    def _transition_close_state(
        self,
        prepared: _PreparedClose,
        *,
        expected: ProjectSessionStatus,
        target: ProjectSessionStatus,
        result: ProjectSessionOperationStatus,
        error: ProjectSessionError | ProjectStorageError | None,
    ) -> _CloseStateCompletion:
        if not isinstance(prepared, _PreparedClose):
            raise TypeError("prepared must be a _PreparedClose")
        if error is not None:
            if not isinstance(error, (ProjectSessionError, ProjectStorageError)):
                raise TypeError("error must be a session or storage error")
            if error.operation_id != prepared.operation_id:
                raise ValueError(
                    "Close error operation_id must match prepared operation_id"
                )
        rejection: _SessionRejectionCapture | None = None
        fact: _SessionPersistenceFact | None = None
        with self._lock:
            state = self._published
            if (
                state is None
                or prepared.session_id != self._session_id
                or state.state_id != prepared.state_id
                or state.operation_id != prepared.operation_id
                or state.status is not expected
            ):
                rejection = self._capture_session_rejection_locked(
                    ProjectSessionErrorCode.OPERATION_STALE,
                    "Prepared Close is stale",
                    "close_commit",
                    prepared.operation_id,
                )
            else:
                next_state = replace(
                    state,
                    state_id=_new_id("state"),
                    status=target,
                    operation_id=(
                        None
                        if target is ProjectSessionStatus.READY
                        else state.operation_id
                    ),
                    session_revision=state.session_revision + 1,
                    last_error=error,
                )
                self._published = next_state
                fact = (
                    _persistence_fact_from_state(
                        next_state,
                        self._session_id,
                        _SessionPersistenceKind.CLOSED,
                    )
                    if target is ProjectSessionStatus.CLOSED
                    else None
                )
        if rejection is not None:
            return _CloseStateRejection(rejection, prepared.operation_id)
        self._publish_persistence(fact)
        return _CompletedCloseState(
            status=result,
            operation_id=prepared.operation_id,
            state=next_state,
            terminal_observation=None,
            error=error,
        )

    def _resolve_close_completion(
        self,
        completion: _CloseStateCompletion,
    ) -> ProjectSessionOperationResult:
        if isinstance(completion, _CloseStateRejection):
            return self._session_rejection_result(
                completion.capture,
                completion.operation_id,
            )
        if not isinstance(completion, _CompletedCloseState):
            raise TypeError("completion must be a Close state completion")
        if (completion.state is None) == (completion.terminal_observation is None):
            raise AssertionError("Close completion must contain one observation source")
        observation = (
            completion.terminal_observation
            if completion.state is None
            else _observation_from_state(completion.state, self._session_id)
        )
        if observation is None:
            raise AssertionError("Close completion observation is missing")
        return ProjectSessionOperationResult(
            status=completion.status,
            operation_id=completion.operation_id,
            session_id=self._session_id,
            observation=observation,
            error=completion.error,
        )

    def _record_session_error_locked(
        self,
        code: ProjectSessionErrorCode,
        message: str,
        phase: str,
        operation_id: EntityId,
    ) -> _SessionRejectionCapture:
        state = self._published
        if state is None:
            observation = self._terminal_observation
            if observation is None:
                raise AssertionError("terminal observation is missing")
            error = ProjectSessionError(code, message, phase, operation_id)
            return None, observation, error
        error = ProjectSessionError(
            code,
            message,
            phase,
            operation_id,
            state.path,
        )
        if error != state.last_error:
            state = replace(
                state,
                state_id=_new_id("state"),
                session_revision=state.session_revision + 1,
                last_error=error,
            )
            self._published = state
        return state, None, error

    def _capture_session_rejection_locked(
        self,
        code: ProjectSessionErrorCode,
        message: str,
        phase: str,
        operation_id: EntityId,
    ) -> _SessionRejectionCapture:
        state = self._published
        terminal = self._terminal_observation if state is None else None
        if state is None and terminal is None:
            raise AssertionError("terminal observation is missing")
        error = ProjectSessionError(
            code,
            message,
            phase,
            operation_id,
            None if state is None else state.path,
        )
        return state, terminal, error

    def _session_rejection_result(
        self,
        captured: _SessionRejectionCapture,
        operation_id: EntityId,
    ) -> ProjectSessionOperationResult:
        state, terminal, error = captured
        observation = (
            terminal
            if state is None
            else _observation_from_state(state, self._session_id)
        )
        if observation is None:
            raise AssertionError("rejection observation is missing")
        if error.operation_id != operation_id:
            raise AssertionError("rejection error operation correlation is invalid")
        return ProjectSessionOperationResult(
            ProjectSessionOperationStatus.REJECTED,
            operation_id,
            self._session_id,
            observation,
            error,
        )


class _StagedProjectSession:
    __slots__ = ("_operation_id", "_session", "_terminal")

    def __init__(self, *, operation_id: EntityId, session: ProjectSession) -> None:
        self._operation_id = operation_id
        self._session: ProjectSession | None = session
        self._terminal = False

    @property
    def session(self) -> ProjectSession:
        if self._session is None:
            raise RuntimeError("staged ProjectSession is no longer available")
        return self._session

    def _consume_for_workspace_commit(
        self,
        *,
        operation_id: EntityId,
    ) -> _ProjectSessionPublication:
        validate_entity_id(operation_id)
        if operation_id != self._operation_id or self._terminal or self._session is None:
            raise RuntimeError("staged ProjectSession correlation is invalid")
        session = self._session
        self._session = None
        self._terminal = True
        return _ProjectSessionPublication(session)

    def discard(self, *, operation_id: EntityId) -> None:
        validate_entity_id(operation_id)
        if operation_id != self._operation_id:
            raise RuntimeError("staged ProjectSession correlation is invalid")
        if self._terminal:
            return
        session = self.session
        prepared = session._prepare_close(operation_id=operation_id)
        if isinstance(prepared, _PreparedClose):
            session._begin_close(prepared)
            session._commit_close(operation_id=operation_id)
        self._session = None
        self._terminal = True


def _stage_project_session(
    request: _StageProjectSessionRequest,
    /,
) -> _StagedProjectSession:
    if not isinstance(request, _StageProjectSessionRequest):
        raise TypeError("request must be a _StageProjectSessionRequest")
    operation_id = validate_entity_id(request.operation_id)
    session_id = validate_entity_id(request.session_id)
    if not isinstance(request.project, Project):
        raise TypeError("project must be a target Project")
    if not isinstance(request.semantic_snapshot, ProjectSemanticSnapshot):
        raise TypeError("semantic_snapshot must be a Core ProjectSemanticSnapshot")
    if request.saved_baseline is not None and not isinstance(
        request.saved_baseline,
        ProjectSemanticSnapshot,
    ):
        raise TypeError("saved_baseline must be a Core ProjectSemanticSnapshot or None")
    if not isinstance(request.source_kind, DocumentSourceKind):
        raise TypeError("source_kind must be a DocumentSourceKind")
    if not isinstance(request.source_schema, str) or not request.source_schema.strip():
        raise ValueError("source_schema must be non-empty")
    if not isinstance(request.path, Path) or not request.path.is_absolute():
        raise ValueError("path must be an absolute Path")
    request.project.validate()
    actual = _project_snapshot(request.project)
    if actual != request.semantic_snapshot:
        raise ValueError("semantic_snapshot must match the exact target Project")
    canonical_schema = PROJECT_JSON_SCHEMA
    if request.source_kind is DocumentSourceKind.CANONICAL:
        if request.source_schema != canonical_schema:
            raise ValueError(
                f"canonical source_schema must be {canonical_schema}"
            )
        if request.saved_baseline != request.semantic_snapshot:
            raise ValueError(
                "canonical saved_baseline must equal the current semantic snapshot"
            )
    elif request.saved_baseline is not None:
        raise ValueError("recovered saved_baseline must be None")
    isolated = _clone_project(request.project)
    isolated_snapshot = _project_snapshot(isolated)
    session = ProjectSession(
        _token=_CONSTRUCTION_TOKEN,
        session_id=session_id,
        project=isolated,
        semantic_snapshot=isolated_snapshot,
        saved_baseline=request.saved_baseline,
        path=request.path,
        source_kind=request.source_kind,
        source_schema=request.source_schema,
    )
    return _StagedProjectSession(operation_id=operation_id, session=session)


def _editing_state(
    state: _PublishedSessionState,
    session_id: EntityId,
) -> _EditingStateObservation:
    return _EditingStateObservation(
        state.state_id,
        session_id,
        state.project.id,
        state.project.sequence.id,
        state.project.timeline.id,
        state.project_revision,
        state.history,
    )


def _state_projection(
    state: _PublishedSessionState,
    session_id: EntityId,
) -> ProjectSessionState:
    project = state.project
    return ProjectSessionState(
        state.status,
        session_id,
        state.operation_id,
        project.id,
        project.sequence.id,
        project.timeline.id,
        project.name,
        state.path,
        state.source_kind,
        state.source_schema,
        state.project_revision,
        state.session_revision,
        state.dirty,
        state.last_error,
    )


def _observation_from_state(
    state: _PublishedSessionState,
    session_id: EntityId,
) -> ProjectSessionObservation:
    """Project one published session state into an immutable observation.

    The Project handed to the consumer is a fresh clone, so no consumer can
    mutate the session's own tree through an observation. The canonical
    semantic snapshot is the one the session already derived when it published
    exactly this Project: re-deriving it here would repeat a full Project
    serialization for a value that cannot differ, and the playhead path reads
    this observation once per command consumer per accepted frame.

    The observation's own guard still re-derives the snapshot of the delivered
    Project and compares it with this one, so the pair stays *verified* rather
    than assumed: a state whose snapshot did not describe its Project would
    raise there instead of being reported.
    """

    project = _clone_project(state.project)
    return ProjectSessionObservation(
        _state_projection(state, session_id),
        project,
        state.semantic_snapshot,
        _editing_observation(_editing_state(state, session_id)),
    )


def _source_context_from_state(
    state: _PublishedSessionState,
    session_id: EntityId,
) -> _ProjectSessionSourceContext:
    return _ProjectSessionSourceContext(
        session_id=session_id,
        source_context_id=state.source_context_id,
        source_context_revision=state.source_context_revision,
        path=state.path,
        source_kind=state.source_kind,
        source_schema=state.source_schema,
        document_context=_document_context_from_path(state.path),
    )


def _document_context_from_path(path: Path) -> ProjectDocumentContext:
    """Build Core's document context from the already-canonical Path facts."""
    if not isinstance(path, Path) or not path.is_absolute():
        raise ValueError("Project document path must be an absolute Path")
    document_path = path.as_posix()
    if (
        len(document_path) >= 3
        and document_path[1] == ":"
        and document_path[2] == "/"
        and _is_ascii_alpha(document_path[0])
    ):
        document_path = document_path[0].upper() + document_path[1:]
        flavor = MediaPathFlavor.WINDOWS
    elif document_path.startswith("//"):
        flavor = MediaPathFlavor.WINDOWS
    elif document_path.startswith("/"):
        flavor = MediaPathFlavor.POSIX
    else:
        raise ValueError("Project document path has no known absolute path flavor")
    return ProjectDocumentContext(flavor, document_path)


def _source_context_facts_changed(
    state: _PublishedSessionState,
    *,
    path: Path,
    source_kind: DocumentSourceKind,
    source_schema: str,
) -> bool:
    return (
        state.path != path
        or state.source_kind is not source_kind
        or state.source_schema != source_schema
    )


def _is_ascii_alpha(value: str) -> bool:
    return ("A" <= value <= "Z") or ("a" <= value <= "z")


def _with_transaction(
    result: ProjectEditResult,
    transaction_id: EntityId | None,
) -> ProjectEditResult:
    if result.transaction_id is not None or transaction_id is None:
        return result
    return ProjectEditResult(
        result.status,
        result.observation,
        transaction_id=transaction_id,
        entry_id=result.entry_id,
        error=result.error,
    )


def _committed_entry_id(before: ProjectHistoryState, after: ProjectHistoryState) -> EntityId:
    if after.cursor > before.cursor:
        return after.entries[after.cursor - 1].entry_id
    if after.cursor < before.cursor:
        return after.entries[after.cursor].entry_id
    raise AssertionError("committed edit must move history cursor")


def _internal_committed_status():
    from movix.editing._project_history import ProjectEditStatus

    return ProjectEditStatus.COMMITTED


def _new_id(prefix: str) -> EntityId:
    return f"{prefix}-{uuid4().hex}"


def _validate_sha256(value: object, *, field_name: str) -> None:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _persistence_fact_from_state(
    state: _PublishedSessionState,
    session_id: EntityId,
    kind: _SessionPersistenceKind,
    *,
    important: bool = False,
) -> _SessionPersistenceFact:
    baseline = state.saved_baseline
    return _SessionPersistenceFact(
        kind=kind,
        session_id=session_id,
        project_id=state.project.id,
        sequence_id=state.project.sequence.id,
        graph_id=state.project.timeline.id,
        display_name=state.project.name,
        path=state.path,
        source_kind=state.source_kind,
        source_schema=state.source_schema,
        project_revision=state.project_revision,
        session_revision=state.session_revision,
        is_dirty=state.dirty,
        semantic_sha256=state.semantic_snapshot.sha256,
        saved_baseline_sha256=None if baseline is None else baseline.sha256,
        important=important,
    )


_IMPORTANT_MUTATION_OPERATIONS: tuple[type, ...] = (
    ImportMediaAssetsEdit,
    RelinkMediaAssetEdit,
    ReplaceMediaAssetEdit,
    ReselectMediaStreamsEdit,
    RemoveMediaAssetEdit,
    AppendClipsEdit,
    PasteClipsEdit,
    PlaceClipsEdit,
    InsertClipsEdit,
    OverwriteClipsEdit,
    DeleteClipEdit,
    AddTrackEdit,
    RemoveTrackEdit,
    ReorderTrackEdit,
    AddCaptionTrackEdit,
    RemoveCaptionTrackEdit,
    InsertCaptionCuesEdit,
    RemoveCaptionCuesEdit,
    AddGraphicsTrackEdit,
    InsertGraphicsObjectsEdit,
    DuplicateGraphicsObjectEdit,
    RemoveGraphicsObjectsEdit,
)


def _request_is_important_mutation(request: ProjectEditRequest) -> bool:
    """Classify the durable mutations that deserve an early recovery copy.

    The closed set is the product's "important persistent mutation" list:
    media import/relink/replace/reselect/removal, bulk clip placement and
    deletion, track structure changes, and caption/graphics bulk edits.
    Ordinary fine-grained edits stay on the periodic protection schedule.
    """
    return any(
        isinstance(operation, _IMPORTANT_MUTATION_OPERATIONS)
        for operation in request.operations
    )
