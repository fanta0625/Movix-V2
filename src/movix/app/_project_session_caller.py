from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol, TypeAlias, get_args

from movix.core import EntityId, Time
from movix.core._sequence_program import ProgramSettings
from movix.editing.project_edits import (
    DeleteClipEdit,
    MoveClipEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ReplaceProgramSettingsEdit,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from movix.editing.project_result import ProjectEditResult
from movix.editing.project_session import ProjectEditSession

from .project_session import (
    ProjectSession,
    ProjectSessionObservation,
    ProjectSessionOperationResult,
    ProjectSessionOperationStatus,
    ProjectSessionStatus,
    _PreparedClose,
    _PreparedSave,
)
from .project_storage import ProjectStorageError


def _require_identity(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


class _PrivateCallerCommand(str, Enum):
    EXECUTE = "execute"
    UNDO = "undo"
    REDO = "redo"
    SAVE = "save"
    CLOSE = "close"


class _PrivateCallerTargetErrorCode(str, Enum):
    TAB_UNKNOWN = "private_caller_tab_unknown"
    SESSION_STALE = "private_caller_session_stale"


@dataclass(frozen=True, slots=True)
class _PrivateCallerTargetError(Exception):
    code: _PrivateCallerTargetErrorCode
    tab_id: EntityId
    session_id: EntityId
    message: str

    def __post_init__(self) -> None:
        if not isinstance(self.code, _PrivateCallerTargetErrorCode):
            raise TypeError("code must be a _PrivateCallerTargetErrorCode")
        _require_identity(self.tab_id, field_name="tab_id")
        _require_identity(self.session_id, field_name="session_id")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be non-empty")
        Exception.__init__(self, self.message)


@dataclass(frozen=True, slots=True)
class _PrivateCallerCommandState:
    tab_id: EntityId
    session_id: EntityId
    project_id: EntityId
    project_revision: int
    session_revision: int
    status: ProjectSessionStatus
    is_dirty: bool
    can_edit: bool
    can_undo: bool
    can_redo: bool
    can_save: bool
    can_close: bool


class _PrivateCallerCommandStateCoordinator:
    """Pure projection from one exact ProjectSession observation."""

    __slots__ = ()

    def project(
        self,
        *,
        tab_id: EntityId,
        session: ProjectSession,
        observation: ProjectSessionObservation,
    ) -> _PrivateCallerCommandState:
        _require_identity(tab_id, field_name="tab_id")
        if not isinstance(session, ProjectSession):
            raise TypeError("session must be a ProjectSession")
        if not isinstance(observation, ProjectSessionObservation):
            raise TypeError("observation must be a ProjectSessionObservation")
        state = observation.state
        if state.session_id != session.session_id:
            raise ValueError("observation must belong to the exact ProjectSession")
        history = observation.editing.history
        ready = state.status is ProjectSessionStatus.READY
        return _PrivateCallerCommandState(
            tab_id=tab_id,
            session_id=state.session_id,
            project_id=state.project_id,
            project_revision=state.project_revision,
            session_revision=state.session_revision,
            status=state.status,
            is_dirty=state.is_dirty,
            can_edit=ready,
            can_undo=ready and history.can_undo,
            can_redo=ready and history.can_redo,
            can_save=ready,
            can_close=ready,
        )


class _PrivateTimelineEditCoordinator:
    """Stateless app intent adapter bound to one exact owner and façade."""

    __slots__ = ("_editing", "_owner", "_session_id", "_tab_id")

    def __init__(self, *, tab_id: EntityId, owner: ProjectSession) -> None:
        self._tab_id = _require_identity(tab_id, field_name="tab_id")
        if not isinstance(owner, ProjectSession):
            raise TypeError("owner must be a ProjectSession")
        self._owner = owner
        self._session_id = owner.session_id
        self._editing = owner.editing

    @property
    def tab_id(self) -> EntityId:
        return self._tab_id

    @property
    def session_id(self) -> EntityId:
        return self._session_id

    @property
    def project_editing(self) -> ProjectEditSession:
        return self._editing

    def execute(
        self,
        *,
        observation: ProjectSessionObservation,
        operations: tuple[ProjectEditOperation, ...],
        name: str,
        impact_summary: tuple[str, ...] = (),
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        self._validate_observation(observation)
        return self._editing.execute(
            ProjectEditRequest(
                expected=observation.editing.version,
                operations=operations,
                name=name,
                impact_summary=impact_summary,
                transaction_id=transaction_id,
            )
        )

    def move(
        self,
        *,
        clip_id: EntityId,
        new_start: Time,
        target_track_id: EntityId | None = None,
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        return self._execute_fresh(
            (MoveClipEdit(clip_id, new_start, target_track_id),),
            name="Move clip",
            transaction_id=transaction_id,
        )

    def trim_start(
        self,
        *,
        clip_id: EntityId,
        new_start: Time,
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        return self._execute_fresh(
            (TrimClipStartEdit(clip_id, new_start),),
            name="Trim clip start",
            transaction_id=transaction_id,
        )

    def trim_end(
        self,
        *,
        clip_id: EntityId,
        new_end: Time,
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        return self._execute_fresh(
            (TrimClipEndEdit(clip_id, new_end),),
            name="Trim clip end",
            transaction_id=transaction_id,
        )

    def delete(
        self,
        *,
        clip_id: EntityId,
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        return self._execute_fresh(
            (DeleteClipEdit(clip_id),),
            name="Delete clip",
            transaction_id=transaction_id,
        )

    def split(
        self,
        *,
        clip_id: EntityId,
        at: Time,
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        return self._execute_fresh(
            (SplitClipEdit(clip_id, at),),
            name="Split clip",
            transaction_id=transaction_id,
        )

    def replace_program_settings(
        self,
        *,
        program_settings: ProgramSettings,
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        return self._execute_fresh(
            (ReplaceProgramSettingsEdit(program_settings),),
            name="Replace Program settings",
            transaction_id=transaction_id,
        )

    def undo(self, *, observation: ProjectSessionObservation) -> ProjectEditResult:
        self._validate_observation(observation)
        return self._editing.undo(expected=observation.editing.version)

    def redo(self, *, observation: ProjectSessionObservation) -> ProjectEditResult:
        self._validate_observation(observation)
        return self._editing.redo(expected=observation.editing.version)

    def _execute_fresh(
        self,
        operations: tuple[ProjectEditOperation, ...],
        *,
        name: str,
        transaction_id: EntityId | None,
    ) -> ProjectEditResult:
        return self.execute(
            observation=self._owner.observe(),
            operations=operations,
            name=name,
            transaction_id=transaction_id,
        )

    def _validate_observation(self, observation: ProjectSessionObservation) -> None:
        if not isinstance(observation, ProjectSessionObservation):
            raise TypeError("observation must be a ProjectSessionObservation")
        if observation.state.session_id != self._session_id:
            raise ValueError("observation does not belong to the bound ProjectSession")
        version = observation.editing.version
        if (
            version.session_id != self._session_id
            or version.project_id != self._owner.project_id
            or version.sequence_id != self._owner.sequence_id
            or version.graph_id != self._owner.graph_id
        ):
            raise ValueError("observation editing correlation is not exact")


class _PrivateProjectPublicationPort(Protocol):
    def publish(self, prepared: _PreparedSave) -> ProjectStorageError | None: ...


@dataclass(frozen=True, slots=True)
class _PrivatePublicationReceipt:
    operation_id: EntityId
    session_id: EntityId
    project_revision: int
    semantic_sha256: str


class _PrivateInMemoryProjectStorage:
    """Test-only publication evidence without filesystem or Project ownership."""

    __slots__ = ("_receipts", "_rejections")

    def __init__(
        self,
        *,
        rejections: tuple[ProjectStorageError, ...] = (),
    ) -> None:
        if not isinstance(rejections, tuple) or any(
            not isinstance(value, ProjectStorageError) for value in rejections
        ):
            raise TypeError("rejections must be tuple[ProjectStorageError, ...]")
        if len({value.operation_id for value in rejections}) != len(rejections):
            raise ValueError("storage rejection operation_id values must be unique")
        self._rejections = rejections
        self._receipts: tuple[_PrivatePublicationReceipt, ...] = ()

    @property
    def receipts(self) -> tuple[_PrivatePublicationReceipt, ...]:
        return self._receipts

    def publish(self, prepared: _PreparedSave) -> ProjectStorageError | None:
        if not isinstance(prepared, _PreparedSave):
            raise TypeError("prepared must be a _PreparedSave")
        rejection = next(
            (
                value
                for value in self._rejections
                if value.operation_id == prepared.operation_id
            ),
            None,
        )
        if rejection is not None:
            return rejection
        self._receipts = (
            *self._receipts,
            _PrivatePublicationReceipt(
                operation_id=prepared.operation_id,
                session_id=prepared.session_id,
                project_revision=prepared.project_revision,
                semantic_sha256=prepared.semantic_snapshot.sha256,
            ),
        )
        return None


class _PrivateProjectLifecycleAdapter:
    """PS-I1-only Save/Close caller; it owns no Project lifecycle state."""

    __slots__ = ("_owner", "_storage")

    def __init__(
        self,
        *,
        owner: ProjectSession,
        storage: _PrivateProjectPublicationPort,
    ) -> None:
        if not isinstance(owner, ProjectSession):
            raise TypeError("owner must be a ProjectSession")
        if not callable(getattr(storage, "publish", None)):
            raise TypeError("storage must provide publish(prepared)")
        self._owner = owner
        self._storage = storage

    def save(self, *, operation_id: EntityId) -> ProjectSessionOperationResult:
        operation_id = _require_identity(operation_id, field_name="operation_id")
        prepared = self._owner._prepare_save(operation_id=operation_id)
        if isinstance(prepared, ProjectSessionOperationResult):
            return prepared
        error = self._storage.publish(prepared)
        if error is not None:
            if not isinstance(error, ProjectStorageError):
                raise TypeError("storage rejection must be a ProjectStorageError")
            return self._owner._complete_save(prepared, error=error)
        return self._owner._complete_save(prepared, succeeded=True)

    def close(self, *, operation_id: EntityId) -> ProjectSessionOperationResult:
        operation_id = _require_identity(operation_id, field_name="operation_id")
        prepared = self._owner._prepare_close(operation_id=operation_id)
        if isinstance(prepared, ProjectSessionOperationResult):
            return prepared
        if not isinstance(prepared, _PreparedClose):
            raise TypeError("ProjectSession returned an invalid Close preparation")
        begun = self._owner._begin_close(prepared)
        if begun.status is not ProjectSessionOperationStatus.COMMITTED:
            return begun
        return self._owner._commit_close(operation_id=operation_id)


@dataclass(frozen=True, slots=True)
class _PrivateSessionRuntimeBundle:
    tab_id: EntityId
    session_id: EntityId
    project_session: ProjectSession
    timeline_editing: _PrivateTimelineEditCoordinator
    lifecycle: _PrivateProjectLifecycleAdapter

    def __post_init__(self) -> None:
        _require_identity(self.tab_id, field_name="tab_id")
        _require_identity(self.session_id, field_name="session_id")
        if not isinstance(self.project_session, ProjectSession):
            raise TypeError("project_session must be a ProjectSession")
        if self.session_id != self.project_session.session_id:
            raise ValueError("bundle session_id must match its exact ProjectSession")
        if not isinstance(self.timeline_editing, _PrivateTimelineEditCoordinator):
            raise TypeError("timeline_editing must be a private coordinator")
        if self.timeline_editing.tab_id != self.tab_id:
            raise ValueError("coordinator tab_id must match bundle tab_id")
        if self.timeline_editing.session_id != self.session_id:
            raise ValueError("coordinator session_id must match bundle session_id")
        if self.timeline_editing.project_editing is not self.project_session.editing:
            raise ValueError("bundle must use the ProjectSession stable editing façade")
        if not isinstance(self.lifecycle, _PrivateProjectLifecycleAdapter):
            raise TypeError("lifecycle must be a private lifecycle adapter")
        if self.lifecycle._owner is not self.project_session:
            raise ValueError("lifecycle must use the bundle ProjectSession")


class _PrivateCallerComposition:
    """Explicit test-only set of exact tab/session bundles."""

    __slots__ = ("_bundles",)

    def __init__(self, bundles: tuple[_PrivateSessionRuntimeBundle, ...]) -> None:
        if not isinstance(bundles, tuple) or not bundles:
            raise ValueError("bundles must be a non-empty tuple")
        if any(not isinstance(value, _PrivateSessionRuntimeBundle) for value in bundles):
            raise TypeError("bundles must contain private runtime bundles")
        if len({value.tab_id for value in bundles}) != len(bundles):
            raise ValueError("tab_id values must be unique")
        if len({value.session_id for value in bundles}) != len(bundles):
            raise ValueError("session_id values must be unique")
        self._bundles = bundles

    def get_bundle(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
    ) -> _PrivateSessionRuntimeBundle:
        tab_id = _require_identity(tab_id, field_name="tab_id")
        session_id = _require_identity(session_id, field_name="session_id")
        bundle = next((value for value in self._bundles if value.tab_id == tab_id), None)
        if bundle is None:
            raise _PrivateCallerTargetError(
                _PrivateCallerTargetErrorCode.TAB_UNKNOWN,
                tab_id,
                session_id,
                "Private caller tab is unknown",
            )
        if bundle.session_id != session_id:
            raise _PrivateCallerTargetError(
                _PrivateCallerTargetErrorCode.SESSION_STALE,
                tab_id,
                session_id,
                "Private caller session correlation is stale",
            )
        return bundle


@dataclass(frozen=True, slots=True)
class _PrivateCallerContext:
    bundle: _PrivateSessionRuntimeBundle
    observation: ProjectSessionObservation
    command_state: _PrivateCallerCommandState


class _PrivateCommandContextProvider:
    __slots__ = ("_command_state", "_composition")

    def __init__(self, *, composition: _PrivateCallerComposition) -> None:
        if not isinstance(composition, _PrivateCallerComposition):
            raise TypeError("composition must be a _PrivateCallerComposition")
        self._composition = composition
        self._command_state = _PrivateCallerCommandStateCoordinator()

    def resolve(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
    ) -> _PrivateCallerContext:
        bundle = self._composition.get_bundle(tab_id=tab_id, session_id=session_id)
        observation = bundle.project_session.observe()
        command_state = self._command_state.project(
            tab_id=tab_id,
            session=bundle.project_session,
            observation=observation,
        )
        return _PrivateCallerContext(bundle, observation, command_state)


@dataclass(frozen=True, slots=True)
class _PrivateCallerInvocation:
    command: _PrivateCallerCommand
    tab_id: EntityId
    session_id: EntityId
    operation_id: EntityId | None = None
    operations: tuple[ProjectEditOperation, ...] = ()
    name: str = ""
    impact_summary: tuple[str, ...] = ()
    transaction_id: EntityId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.command, _PrivateCallerCommand):
            raise TypeError("command must be a _PrivateCallerCommand")
        _require_identity(self.tab_id, field_name="tab_id")
        _require_identity(self.session_id, field_name="session_id")
        if self.command is _PrivateCallerCommand.EXECUTE:
            if self.operation_id is not None:
                raise ValueError("EXECUTE cannot carry operation_id")
            if not isinstance(self.operations, tuple) or not self.operations:
                raise ValueError("EXECUTE operations must be a non-empty tuple")
            if any(
                not isinstance(value, get_args(ProjectEditOperation))
                for value in self.operations
            ):
                raise TypeError("EXECUTE operations contain an invalid edit type")
            if not isinstance(self.name, str) or not self.name.strip():
                raise ValueError("EXECUTE name must be non-empty")
            if not isinstance(self.impact_summary, tuple) or any(
                not isinstance(value, str) for value in self.impact_summary
            ):
                raise TypeError("impact_summary must be tuple[str, ...]")
            if self.transaction_id is not None:
                _require_identity(self.transaction_id, field_name="transaction_id")
        else:
            if self.operations or self.name or self.impact_summary:
                raise ValueError("non-EXECUTE invocation cannot carry edit payload")
            if self.transaction_id is not None:
                raise ValueError("non-EXECUTE invocation cannot carry transaction_id")
            if self.command in {_PrivateCallerCommand.SAVE, _PrivateCallerCommand.CLOSE}:
                if self.operation_id is None:
                    raise ValueError("lifecycle invocation requires operation_id")
                _require_identity(self.operation_id, field_name="operation_id")
            elif self.operation_id is not None:
                raise ValueError("history invocation cannot carry operation_id")


_PrivateCallerOwnerResult: TypeAlias = ProjectEditResult | ProjectSessionOperationResult


@dataclass(frozen=True, slots=True)
class _PrivateCallerResult:
    command: _PrivateCallerCommand
    tab_id: EntityId
    session_id: EntityId
    owner_result: _PrivateCallerOwnerResult

    def __post_init__(self) -> None:
        if not isinstance(self.command, _PrivateCallerCommand):
            raise TypeError("command must be a _PrivateCallerCommand")
        _require_identity(self.tab_id, field_name="tab_id")
        _require_identity(self.session_id, field_name="session_id")
        if isinstance(self.owner_result, ProjectEditResult):
            actual_session_id = self.owner_result.observation.version.session_id
        elif isinstance(self.owner_result, ProjectSessionOperationResult):
            actual_session_id = self.owner_result.session_id
        else:
            raise TypeError("owner_result must preserve a typed owner result")
        if actual_session_id != self.session_id:
            raise ValueError("owner result must match caller session_id")


class _PrivateCallerRouter:
    __slots__ = ("_provider",)

    def __init__(self, *, provider: _PrivateCommandContextProvider) -> None:
        if not isinstance(provider, _PrivateCommandContextProvider):
            raise TypeError("provider must be a _PrivateCommandContextProvider")
        self._provider = provider

    def dispatch(self, invocation: _PrivateCallerInvocation) -> _PrivateCallerResult:
        if not isinstance(invocation, _PrivateCallerInvocation):
            raise TypeError("invocation must be a _PrivateCallerInvocation")
        context = self._provider.resolve(
            tab_id=invocation.tab_id,
            session_id=invocation.session_id,
        )
        bundle = context.bundle
        if invocation.command is _PrivateCallerCommand.EXECUTE:
            result = bundle.timeline_editing.execute(
                observation=context.observation,
                operations=invocation.operations,
                name=invocation.name,
                impact_summary=invocation.impact_summary,
                transaction_id=invocation.transaction_id,
            )
        elif invocation.command is _PrivateCallerCommand.UNDO:
            result = bundle.timeline_editing.undo(observation=context.observation)
        elif invocation.command is _PrivateCallerCommand.REDO:
            result = bundle.timeline_editing.redo(observation=context.observation)
        elif invocation.command is _PrivateCallerCommand.SAVE:
            if invocation.operation_id is None:
                raise AssertionError("validated Save invocation lacks operation_id")
            result = bundle.lifecycle.save(operation_id=invocation.operation_id)
        elif invocation.command is _PrivateCallerCommand.CLOSE:
            if invocation.operation_id is None:
                raise AssertionError("validated Close invocation lacks operation_id")
            result = bundle.lifecycle.close(operation_id=invocation.operation_id)
        else:
            raise AssertionError("private caller command is not routed")
        return _PrivateCallerResult(
            invocation.command,
            invocation.tab_id,
            invocation.session_id,
            result,
        )
