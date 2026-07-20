from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import Enum
from inspect import getattr_static
from pathlib import Path
from uuid import uuid4

from movix.core import (
    PROJECT_JSON_SCHEMA,
    CoreError,
    FrameRate,
    Project,
    TrackKind,
)
from movix.editing import EditingError, TimelineEditSession

from .document_child_lifecycle import (
    DocumentExportLifecyclePort,
    DocumentPreviewLifecyclePort,
)
from .project_snapshot import ProjectSnapshot, create_project_snapshot
from .project_storage import (
    LoadedProjectCandidate,
    ProjectLoadRequest,
    ProjectPublicationReceipt,
    ProjectPublishRequest,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    ProjectStoragePort,
)


class DocumentStatus(str, Enum):
    NO_DOCUMENT = "no_document"
    OPENING = "opening"
    READY = "ready"
    SAVING = "saving"
    CLOSING = "closing"
    CLOSED = "closed"


class DocumentSourceKind(str, Enum):
    CANONICAL = "canonical"
    LEGACY = "legacy"
    RECOVERED = "recovered"


class DocumentSessionErrorCode(str, Enum):
    OPERATION_ACTIVE = "document_operation_active"
    OPERATION_STALE = "document_operation_stale"
    SAVING = "document_saving"
    CLEAN = "document_clean"
    SAVE_AS_REQUIRED = "document_save_as_required"
    DIRTY_CONFIRMATION_REQUIRED = "document_dirty_confirmation_required"
    MAIN_TIMELINE_MISSING = "document_main_timeline_missing"
    NO_ACTIVE_PROJECT = "document_no_active_project"
    INVALID_PATH = ProjectStorageErrorCode.INVALID_PATH.value
    TARGET_EXISTS = ProjectStorageErrorCode.TARGET_EXISTS.value
    SOURCE_NOT_FILE = ProjectStorageErrorCode.SOURCE_NOT_FILE.value
    ACCESS_DENIED = ProjectStorageErrorCode.ACCESS_DENIED.value
    INVALID_JSON = ProjectStorageErrorCode.INVALID_JSON.value
    SCHEMA_UNSUPPORTED = ProjectStorageErrorCode.SCHEMA_UNSUPPORTED.value
    PROJECT_INVALID = ProjectStorageErrorCode.PROJECT_INVALID.value
    TEMP_CREATE_FAILED = ProjectStorageErrorCode.TEMP_CREATE_FAILED.value
    WRITE_FAILED = ProjectStorageErrorCode.WRITE_FAILED.value
    VERIFY_FAILED = ProjectStorageErrorCode.VERIFY_FAILED.value
    DISK_FULL = ProjectStorageErrorCode.DISK_FULL.value
    PERMISSION_DENIED = ProjectStorageErrorCode.PERMISSION_DENIED.value
    SHARING_VIOLATION = ProjectStorageErrorCode.SHARING_VIOLATION.value
    REPLACE_FAILED = ProjectStorageErrorCode.REPLACE_FAILED.value
    ATOMIC_PUBLISH_UNSUPPORTED = (
        ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED.value
    )
    EXPORT_ACTIVE = "export_active"
    EXPORT_EXIT_CONFIRMATION_REQUIRED = (
        "document_export_exit_confirmation_required"
    )
    CHILD_CLOSE_PENDING = "document_child_close_pending"
    OPERATION_FAILED = "document_operation_failed"


DocumentErrorDetails = tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class DocumentError:
    code: str
    message: str
    phase: str
    operation_id: str | None = None
    path: Path | None = None
    cause_code: str | None = None
    cause_path: str | None = None
    details: DocumentErrorDetails = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("DocumentError code must be non-empty")
        if not isinstance(self.message, str):
            raise TypeError("DocumentError message must be a string")
        if not isinstance(self.phase, str) or not self.phase:
            raise ValueError("DocumentError phase must be non-empty")
        if self.operation_id is not None:
            _validate_identity(self.operation_id, "operation_id")
        if self.path is not None and not isinstance(self.path, Path):
            object.__setattr__(self, "path", Path(self.path))
        object.__setattr__(self, "details", _freeze_details(self.details))


@dataclass(frozen=True, slots=True)
class DocumentSessionError(Exception):
    code: DocumentSessionErrorCode
    message: str
    phase: str
    operation_id: str | None = None
    path: Path | None = None
    cause_code: str | None = None
    cause_path: str | None = None
    details: DocumentErrorDetails = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, DocumentSessionErrorCode):
            raise TypeError("DocumentSessionError code is invalid")
        if not isinstance(self.message, str):
            raise TypeError("DocumentSessionError message must be a string")
        if not isinstance(self.phase, str) or not self.phase:
            raise ValueError("DocumentSessionError phase must be non-empty")
        if self.operation_id is not None:
            _validate_identity(self.operation_id, "operation_id")
        if self.path is not None and not isinstance(self.path, Path):
            object.__setattr__(self, "path", Path(self.path))
        object.__setattr__(self, "details", _freeze_details(self.details))
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class CloseProjectRequest:
    discard_dirty: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.discard_dirty, bool):
            raise TypeError("CloseProjectRequest discard_dirty must be bool")


class ExitExportAction(str, Enum):
    WAIT = "wait"
    CANCEL = "cancel"


@dataclass(frozen=True, slots=True)
class ExitApplicationRequest:
    discard_dirty: bool = False
    active_export_action: ExitExportAction | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.discard_dirty, bool):
            raise TypeError("ExitApplicationRequest discard_dirty must be bool")
        if self.active_export_action is not None and not isinstance(
            self.active_export_action,
            ExitExportAction,
        ):
            raise TypeError(
                "ExitApplicationRequest active_export_action must be "
                "an ExitExportAction or None"
            )


@dataclass(frozen=True, slots=True)
class NewProjectRequest:
    target: Path
    project_name: str
    replace_existing: bool
    discard_dirty: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "target", _absolute_path(self.target, "target"))
        if not isinstance(self.project_name, str):
            raise TypeError("NewProjectRequest project_name must be a string")
        if not isinstance(self.replace_existing, bool):
            raise TypeError("NewProjectRequest replace_existing must be bool")
        if not isinstance(self.discard_dirty, bool):
            raise TypeError("NewProjectRequest discard_dirty must be bool")


@dataclass(frozen=True, slots=True)
class OpenProjectRequest:
    path: Path
    discard_dirty: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", _absolute_path(self.path, "path"))
        if not isinstance(self.discard_dirty, bool):
            raise TypeError("OpenProjectRequest discard_dirty must be bool")


@dataclass(frozen=True, slots=True)
class SaveAsProjectRequest:
    target: Path
    replace_existing: bool

    def __post_init__(self) -> None:
        absolute = _absolute_path(self.target, "target")
        object.__setattr__(
            self, "target", absolute.with_name(_normalize_save_as_filename(absolute))
        )
        if not isinstance(self.replace_existing, bool):
            raise TypeError("SaveAsProjectRequest replace_existing must be bool")


@dataclass(frozen=True, slots=True)
class DocumentState:
    status: DocumentStatus
    state_revision: int
    session_id: str | None
    operation_id: str | None
    project_id: str | None
    timeline_id: str | None
    display_name: str | None
    path: Path | None
    source_kind: DocumentSourceKind | None
    observed_schema: str | None
    project_revision: int
    is_dirty: bool
    last_error: DocumentError | None

    def __post_init__(self) -> None:
        if not isinstance(self.status, DocumentStatus):
            raise TypeError("DocumentState status must be a DocumentStatus")
        for name, value in (
            ("state_revision", self.state_revision),
            ("project_revision", self.project_revision),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"DocumentState {name} must be non-negative")
        if self.session_id is not None:
            _validate_identity(self.session_id, "session_id")
        if self.operation_id is not None:
            _validate_identity(self.operation_id, "operation_id")
        if self.path is not None and not isinstance(self.path, Path):
            object.__setattr__(self, "path", Path(self.path))
        if self.source_kind is not None and not isinstance(
            self.source_kind, DocumentSourceKind
        ):
            raise TypeError("DocumentState source_kind is invalid")
        if not isinstance(self.is_dirty, bool):
            raise TypeError("DocumentState is_dirty must be bool")
        if self.last_error is not None and not isinstance(
            self.last_error, DocumentError
        ):
            raise TypeError("DocumentState last_error is invalid")


@dataclass(frozen=True, slots=True)
class _ActiveDocument:
    project: Project
    timeline_id: str
    path: Path
    source_kind: DocumentSourceKind
    observed_schema: str
    current_snapshot: ProjectSnapshot
    saved_baseline: ProjectSnapshot
    editing_session: TimelineEditSession


@dataclass(frozen=True, slots=True)
class _PreparedActivation:
    active: _ActiveDocument
    session_id: str
    project_revision: int


@dataclass(frozen=True, slots=True)
class _PreparedSave:
    active_before: _ActiveDocument
    active_after: _ActiveDocument
    snapshot: ProjectSnapshot
    session_id: str
    operation_id: str
    target: Path
    request: ProjectPublishRequest


class _CloseStep(str, Enum):
    EXPORT = "export"
    PREVIEW = "preview"
    RELEASE = "release"


class _CloseDestination(str, Enum):
    NO_DOCUMENT = "no_document"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class _PendingClose:
    active_before: _ActiveDocument
    session_id: str
    operation_id: str
    export: DocumentExportLifecyclePort | None
    preview: DocumentPreviewLifecyclePort | None
    destination: _CloseDestination
    export_action: ExitExportAction | None
    cancel_intent_sent: bool
    step: _CloseStep


class _DocumentSwitchKind(str, Enum):
    NEW = "new_project"
    OPEN = "open_project"


class _DocumentSwitchStep(str, Enum):
    EXPORT = "export"
    PREVIEW = "preview"
    ACTIVATE = "activate"


@dataclass(frozen=True, slots=True)
class _DocumentSwitchOrigin:
    kind: _DocumentSwitchKind
    previous_status: DocumentStatus
    previous_error: DocumentError | None
    active_before: _ActiveDocument | None
    session_id: str | None
    operation_id: str
    export: DocumentExportLifecyclePort | None
    preview: DocumentPreviewLifecyclePort | None


@dataclass(frozen=True, slots=True)
class _PendingDocumentSwitch:
    origin: _DocumentSwitchOrigin
    prepared: _PreparedActivation
    publication_receipt: ProjectPublicationReceipt | None
    publication_committed: bool
    candidate_path: Path
    export: DocumentExportLifecyclePort | None
    preview: DocumentPreviewLifecyclePort | None
    step: _DocumentSwitchStep


class DocumentSession:
    """Own the active Project, its saved baseline, and one editing history."""

    def __init__(
        self,
        *,
        storage: ProjectStoragePort,
        operation_id_factory: Callable[[], str] | None = None,
        session_id_factory: Callable[[], str] | None = None,
    ) -> None:
        for method_name in ("load_candidate", "publish"):
            if not callable(getattr(storage, method_name, None)):
                raise TypeError(
                    f"storage must provide a callable {method_name}() method"
                )
        if operation_id_factory is not None and not callable(operation_id_factory):
            raise TypeError("operation_id_factory must be callable or None")
        if session_id_factory is not None and not callable(session_id_factory):
            raise TypeError("session_id_factory must be callable or None")
        self._storage = storage
        self._operation_id_factory = operation_id_factory or _new_operation_id
        self._session_id_factory = session_id_factory or _new_session_id
        self._used_operation_ids: set[str] = set()
        self._used_session_ids: set[str] = set()
        self._status = DocumentStatus.NO_DOCUMENT
        self._state_revision = 0
        self._project_revision = 0
        self._session_id: str | None = None
        self._operation_id: str | None = None
        self._active: _ActiveDocument | None = None
        self._last_error: DocumentError | None = None
        self._export_child: DocumentExportLifecyclePort | None = None
        self._preview_child: DocumentPreviewLifecyclePort | None = None
        self._pending_close: _PendingClose | None = None
        self._pending_switch: _PendingDocumentSwitch | None = None
        self._close_in_progress = False
        self._switch_in_progress = False

    @property
    def state(self) -> DocumentState:
        active = self._active
        return DocumentState(
            status=self._status,
            state_revision=self._state_revision,
            session_id=self._session_id,
            operation_id=self._operation_id,
            project_id=None if active is None else active.project.id,
            timeline_id=None if active is None else active.timeline_id,
            display_name=None if active is None else active.project.name,
            path=None if active is None else active.path,
            source_kind=None if active is None else active.source_kind,
            observed_schema=None if active is None else active.observed_schema,
            project_revision=self._project_revision,
            is_dirty=self._is_dirty(),
            last_error=self._last_error,
        )

    @property
    def current_project(self) -> Project | None:
        return None if self._active is None else self._active.project

    @property
    def timeline_edit_session(self) -> TimelineEditSession | None:
        return None if self._active is None else self._active.editing_session

    def attach_child_coordinators(
        self,
        *,
        session_id: str,
        export: DocumentExportLifecyclePort | None = None,
        preview: DocumentPreviewLifecyclePort | None = None,
    ) -> DocumentState:
        self._reject_closed(phase="attach_child")
        active = self._active
        if export is None and preview is None:
            raise _child_registration_error(
                "At least one document child coordinator is required",
                path=None if active is None else active.path,
                details=(("reason", "empty_registration"),),
            )
        _validate_child_port(
            export,
            child_kind="export",
            path=None if active is None else active.path,
        )
        _validate_child_port(
            preview,
            child_kind="preview",
            path=None if active is None else active.path,
        )
        if active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available for child registration",
                phase="attach_child",
            )
        if self._status is DocumentStatus.SAVING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVING,
                message="Document child registration is disabled during Save",
                phase="attach_child",
                operation_id=self._operation_id,
                path=active.path,
            )
        if self._operation_id is not None or self._status is not DocumentStatus.READY:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Document child registration requires a ready document",
                phase="attach_child",
                operation_id=self._operation_id,
                path=active.path,
            )
        if not isinstance(session_id, str) or not session_id.strip():
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_STALE,
                message="Document child registration session identity is invalid",
                phase="attach_child",
                path=active.path,
                details=(("actual_session_id", repr(session_id)),),
            )
        if session_id != self._session_id:
            raise _stale_session_error(
                session_id,
                actual_session_id=self._session_id,
                operation_id="attach-child",
                path=active.path,
            )
        duplicate_kinds = tuple(
            kind
            for kind, candidate, attached in (
                ("export", export, self._export_child),
                ("preview", preview, self._preview_child),
            )
            if candidate is not None and attached is not None
        )
        if duplicate_kinds:
            raise _child_registration_error(
                "A document child coordinator of this kind is already attached",
                path=active.path,
                details=(("child_kinds", ",".join(duplicate_kinds)),),
            )

        if export is not None:
            self._export_child = export
        if preview is not None:
            self._preview_child = preview
        self._state_revision += 1
        return self.state

    def new_project(self, request: NewProjectRequest) -> DocumentState:
        self._reject_closed(phase="gate")
        if not isinstance(request, NewProjectRequest):
            raise TypeError("request must be a NewProjectRequest")
        self._prepare_document_switch_gate(
            discard_dirty=request.discard_dirty,
            kind=_DocumentSwitchKind.NEW,
        )
        origin = self._begin_opening(kind=_DocumentSwitchKind.NEW)
        operation_id = origin.operation_id
        try:
            if request.target.suffix.casefold() != ".movix":
                raise DocumentSessionError(
                    code=DocumentSessionErrorCode.INVALID_PATH,
                    message="New Project target must use the .movix extension",
                    phase="prepare",
                    operation_id=operation_id,
                    path=request.target,
                )
            normalized_target = _normalize_publication_target(
                request.target,
                operation_id=operation_id,
            )
            if (
                origin.active_before is not None
                and normalized_target == origin.active_before.path
            ):
                raise DocumentSessionError(
                    code=DocumentSessionErrorCode.INVALID_PATH,
                    message=(
                        "New Project target cannot replace the active document"
                    ),
                    phase="prepare",
                    operation_id=operation_id,
                    path=normalized_target,
                    details=(("reason", "target_is_active_document"),),
                )
            project = _create_empty_project(request.project_name)
            snapshot = create_project_snapshot(project)
            timeline_id = project.main_timeline_id
            if timeline_id is None:
                raise AssertionError("New Project must have a main Timeline")
            prepared = self._prepare_activation(
                project=project,
                timeline_id=timeline_id,
                path=normalized_target,
                source_kind=DocumentSourceKind.CANONICAL,
                observed_schema=PROJECT_JSON_SCHEMA,
                snapshot=snapshot,
                operation_id=operation_id,
            )
            receipt = self._storage.publish(
                ProjectPublishRequest(
                    snapshot=snapshot,
                    target=normalized_target,
                    replace_existing=request.replace_existing,
                    operation_id=operation_id,
                )
            )
            self._validate_publication_receipt(
                receipt,
                snapshot=snapshot,
                target=normalized_target,
                replace_existing=request.replace_existing,
                operation_id=operation_id,
            )
            pending = self._install_pending_switch(
                origin,
                prepared=prepared,
                publication_receipt=receipt,
                publication_committed=True,
            )
        except ProjectStorageError as error:
            document_error = self._handle_storage_failure(
                error,
                operation_id=operation_id,
                previous_status=origin.previous_status,
                previous_error=origin.previous_error,
            )
            raise document_error from error
        except DocumentSessionError as error:
            self._finish_failure(
                operation_id,
                previous_status=origin.previous_status,
                error=(
                    origin.previous_error
                    if error.code is DocumentSessionErrorCode.OPERATION_STALE
                    else _document_error(error)
                ),
            )
            raise
        except CoreError as error:
            wrapped = _project_invalid_error(
                error,
                operation_id=operation_id,
                phase="prepare",
                path=request.target,
            )
            self._finish_failure(
                operation_id,
                previous_status=origin.previous_status,
                error=_document_error(wrapped),
            )
            raise wrapped from error
        except Exception as error:
            self._finish_unexpected_failure(
                error,
                operation_id=operation_id,
                previous_status=origin.previous_status,
                path=request.target,
            )
            raise
        return self._continue_pending_switch(pending)

    def open_project(self, request: OpenProjectRequest) -> DocumentState:
        self._reject_closed(phase="gate")
        if not isinstance(request, OpenProjectRequest):
            raise TypeError("request must be an OpenProjectRequest")
        self._prepare_document_switch_gate(
            discard_dirty=request.discard_dirty,
            kind=_DocumentSwitchKind.OPEN,
        )
        origin = self._begin_opening(kind=_DocumentSwitchKind.OPEN)
        operation_id = origin.operation_id
        try:
            candidate = self._storage.load_candidate(
                ProjectLoadRequest(path=request.path, operation_id=operation_id)
            )
            snapshot, timeline_id = self._validate_loaded_candidate(
                candidate,
                requested_path=request.path,
                operation_id=operation_id,
            )
            prepared = self._prepare_activation(
                project=candidate.project,
                timeline_id=timeline_id,
                path=candidate.resolved_path,
                source_kind=_source_kind(candidate),
                observed_schema=candidate.observed_schema,
                snapshot=snapshot,
                operation_id=operation_id,
            )
            pending = self._install_pending_switch(
                origin,
                prepared=prepared,
                publication_receipt=None,
                publication_committed=False,
            )
        except ProjectStorageError as error:
            document_error = self._handle_storage_failure(
                error,
                operation_id=operation_id,
                previous_status=origin.previous_status,
                previous_error=origin.previous_error,
            )
            raise document_error from error
        except DocumentSessionError as error:
            self._finish_failure(
                operation_id,
                previous_status=origin.previous_status,
                error=(
                    origin.previous_error
                    if error.code is DocumentSessionErrorCode.OPERATION_STALE
                    else _document_error(error)
                ),
            )
            raise
        except CoreError as error:
            wrapped = _project_invalid_error(
                error,
                operation_id=operation_id,
                phase="validate_candidate",
                path=request.path,
            )
            self._finish_failure(
                operation_id,
                previous_status=origin.previous_status,
                error=_document_error(wrapped),
            )
            raise wrapped from error
        except Exception as error:
            self._finish_unexpected_failure(
                error,
                operation_id=operation_id,
                previous_status=origin.previous_status,
                path=request.path,
            )
            raise
        return self._continue_pending_switch(pending)

    def continue_document_switch(self) -> DocumentState:
        self._reject_closed(phase="continue_switch")
        active = self._active
        if self._pending_close is not None:
            raise _stale_continuation_purpose_error(
                expected_purpose="document_switch",
                actual_purpose=_close_purpose(self._pending_close),
                operation_id=self._pending_close.operation_id,
                path=self._pending_close.active_before.path,
            )
        if self._status is not DocumentStatus.OPENING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Document Switch continuation requires OPENING status",
                phase="continue_switch",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        pending = self._pending_switch
        if pending is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_STALE,
                message="No pending Document Switch continuation is available",
                phase="continue_switch",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
                details=(
                    ("expected_purpose", "document_switch"),
                    ("actual_purpose", "none"),
                ),
            )
        return self._continue_pending_switch(pending)

    def close_project(self, request: CloseProjectRequest) -> DocumentState:
        self._reject_closed(phase="gate")
        if not isinstance(request, CloseProjectRequest):
            raise TypeError("request must be a CloseProjectRequest")
        active = self._require_close_candidate()
        export = self._export_child
        if export is not None and self._read_export_active(
            export,
            path=active.path,
            phase="gate",
        ):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.EXPORT_ACTIVE,
                message="Project Close is disabled while an export job is active",
                phase="gate",
                path=active.path,
            )
        try:
            observed_snapshot = create_project_snapshot(active.project)
        except CoreError as error:
            raise _project_invalid_error(
                error,
                operation_id=None,
                phase="prepare_close",
                path=active.path,
            ) from error
        self._accept_observed_snapshot(observed_snapshot)
        active = self._active
        if active is None:
            raise AssertionError("Close candidate must remain active")
        if (
            not request.discard_dirty
            and not active.current_snapshot.matches(active.saved_baseline)
        ):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED,
                message="Dirty Project close requires confirmation",
                phase="gate",
                path=active.path,
            )

        pending = self._begin_closing(
            active,
            destination=_CloseDestination.NO_DOCUMENT,
            export_action=None,
        )
        return self._continue_pending_close(
            pending,
            expected_destination=_CloseDestination.NO_DOCUMENT,
        )

    def continue_close_project(self) -> DocumentState:
        self._reject_closed(phase="continue_close")
        active = self._active
        if self._pending_switch is not None:
            raise _stale_continuation_purpose_error(
                expected_purpose="close_project",
                actual_purpose=self._pending_switch.origin.kind.value,
                operation_id=self._pending_switch.origin.operation_id,
                path=self._pending_switch.candidate_path,
            )
        if self._status is not DocumentStatus.CLOSING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Document Close continuation requires CLOSING status",
                phase="continue_close",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        pending = self._pending_close
        if pending is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_STALE,
                message="No pending Document Close continuation is available",
                phase="continue_close",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        self._require_pending_destination(
            pending,
            expected=_CloseDestination.NO_DOCUMENT,
            phase="continue_close",
        )
        return self._continue_pending_close(
            pending,
            expected_destination=_CloseDestination.NO_DOCUMENT,
        )

    def exit_application(
        self,
        request: ExitApplicationRequest,
    ) -> DocumentState:
        self._reject_closed(phase="gate_exit")
        if not isinstance(request, ExitApplicationRequest):
            raise TypeError("request must be an ExitApplicationRequest")
        if self._status is DocumentStatus.NO_DOCUMENT and self._active is None:
            if self._operation_id is not None:
                raise DocumentSessionError(
                    code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                    message="Another document operation is already active",
                    phase="gate_exit",
                    operation_id=self._operation_id,
                )
            self._commit_empty_exit()
            return self.state

        active = self._require_exit_candidate()
        export = self._export_child
        if export is not None:
            export_active = self._read_export_active(
                export,
                path=active.path,
                phase="gate_exit_export",
            )
            if export_active and request.active_export_action is None:
                raise DocumentSessionError(
                    code=DocumentSessionErrorCode.EXPORT_EXIT_CONFIRMATION_REQUIRED,
                    message=(
                        "Application Exit requires an active export decision"
                    ),
                    phase="gate_exit_export",
                    path=active.path,
                )

        try:
            observed_snapshot = create_project_snapshot(active.project)
        except CoreError as error:
            raise _project_invalid_error(
                error,
                operation_id=None,
                phase="prepare_exit",
                path=active.path,
            ) from error
        self._accept_observed_snapshot(observed_snapshot)
        active = self._active
        if active is None:
            raise AssertionError("Exit candidate must remain active")
        if (
            not request.discard_dirty
            and not active.current_snapshot.matches(active.saved_baseline)
        ):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED,
                message="Dirty Project exit requires confirmation",
                phase="gate",
                path=active.path,
            )

        pending = self._begin_closing(
            active,
            destination=_CloseDestination.CLOSED,
            export_action=request.active_export_action,
        )
        return self._continue_pending_close(
            pending,
            expected_destination=_CloseDestination.CLOSED,
        )

    def continue_exit_application(self) -> DocumentState:
        self._reject_closed(phase="continue_exit")
        active = self._active
        if self._pending_switch is not None:
            raise _stale_continuation_purpose_error(
                expected_purpose="exit_application",
                actual_purpose=self._pending_switch.origin.kind.value,
                operation_id=self._pending_switch.origin.operation_id,
                path=self._pending_switch.candidate_path,
            )
        if self._status is not DocumentStatus.CLOSING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Application Exit continuation requires CLOSING status",
                phase="continue_exit",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        pending = self._pending_close
        if pending is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_STALE,
                message="No pending Application Exit continuation is available",
                phase="continue_exit",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        self._require_pending_destination(
            pending,
            expected=_CloseDestination.CLOSED,
            phase="continue_exit",
        )
        return self._continue_pending_close(
            pending,
            expected_destination=_CloseDestination.CLOSED,
        )

    def save_project(self) -> DocumentState:
        self._reject_closed(phase="gate")
        active = self._require_save_candidate()
        try:
            observed_snapshot = create_project_snapshot(active.project)
        except CoreError as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.PROJECT_INVALID,
                message="Project failed Core validation before Save",
                phase="prepare_save",
                path=active.path,
                cause_code=error.code.value,
                cause_path=error.path,
                details=_mapping_details(dict(error.details)),
            ) from error
        self._accept_observed_snapshot(observed_snapshot)
        active = self._active
        if active is None:
            raise AssertionError("Save candidate must remain active")
        if observed_snapshot.matches(active.saved_baseline):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.CLEAN,
                message="Project has no persistent changes to save",
                phase="gate",
                path=active.path,
            )
        if active.source_kind is not DocumentSourceKind.CANONICAL:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVE_AS_REQUIRED,
                message="This Project source requires Save As",
                phase="gate",
                path=active.path,
            )

        operation_id, previous_status, previous_error = self._begin_saving()
        try:
            snapshot = create_project_snapshot(active.project)
            self._accept_observed_snapshot(snapshot)
            active = self._active
            if active is None:
                raise AssertionError("Save candidate must remain active")
            target = _normalize_publication_target(
                active.path,
                operation_id=operation_id,
            )
            prepared = self._prepare_save(
                active=active,
                snapshot=snapshot,
                operation_id=operation_id,
                target=target,
                replace_existing=True,
                resulting_path=active.path,
                resulting_source_kind=active.source_kind,
                resulting_observed_schema=active.observed_schema,
            )
            receipt = self._storage.publish(prepared.request)
            self._validate_publication_receipt(
                receipt,
                snapshot=prepared.snapshot,
                target=prepared.target,
                replace_existing=True,
                operation_id=prepared.operation_id,
            )
            self._validate_save_identity(prepared)
            self._commit_save(prepared)
            return self.state
        except ProjectStorageError as error:
            document_error = self._handle_storage_failure(
                error,
                operation_id=operation_id,
                previous_status=previous_status,
                previous_error=previous_error,
            )
            raise document_error from error
        except DocumentSessionError as error:
            self._finish_failure(
                operation_id,
                previous_status=previous_status,
                error=(
                    previous_error
                    if error.code is DocumentSessionErrorCode.OPERATION_STALE
                    else _document_error(error)
                ),
            )
            raise
        except CoreError as error:
            wrapped = _project_invalid_error(
                error,
                operation_id=operation_id,
                phase="prepare_save",
                path=active.path,
            )
            self._finish_failure(
                operation_id,
                previous_status=previous_status,
                error=_document_error(wrapped),
            )
            raise wrapped from error
        except Exception as error:
            self._finish_unexpected_failure(
                error,
                operation_id=operation_id,
                previous_status=previous_status,
                path=active.path,
            )
            raise

    def save_project_as(self, request: SaveAsProjectRequest) -> DocumentState:
        self._reject_closed(phase="gate")
        if not isinstance(request, SaveAsProjectRequest):
            raise TypeError("request must be a SaveAsProjectRequest")
        active = self._require_save_candidate()
        try:
            observed_snapshot = create_project_snapshot(active.project)
        except CoreError as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.PROJECT_INVALID,
                message="Project failed Core validation before Save As",
                phase="prepare_save",
                path=active.path,
                cause_code=error.code.value,
                cause_path=error.path,
                details=_mapping_details(dict(error.details)),
            ) from error
        self._accept_observed_snapshot(observed_snapshot)
        active = self._active
        if active is None:
            raise AssertionError("Save As candidate must remain active")

        operation_id, previous_status, previous_error = self._begin_saving()
        try:
            snapshot = create_project_snapshot(active.project)
            self._accept_observed_snapshot(snapshot)
            active = self._active
            if active is None:
                raise AssertionError("Save As candidate must remain active")
            normalized_target = _normalize_save_as_target(
                request.target,
                operation_id=operation_id,
            )
            prepared = self._prepare_save(
                active=active,
                snapshot=snapshot,
                operation_id=operation_id,
                target=normalized_target,
                replace_existing=request.replace_existing,
                resulting_path=normalized_target,
                resulting_source_kind=DocumentSourceKind.CANONICAL,
                resulting_observed_schema=PROJECT_JSON_SCHEMA,
            )
            receipt = self._storage.publish(prepared.request)
            self._validate_publication_receipt(
                receipt,
                snapshot=prepared.snapshot,
                target=prepared.target,
                replace_existing=request.replace_existing,
                operation_id=prepared.operation_id,
            )
            self._validate_save_identity(prepared)
            self._commit_save(prepared)
            return self.state
        except ProjectStorageError as error:
            document_error = self._handle_storage_failure(
                error,
                operation_id=operation_id,
                previous_status=previous_status,
                previous_error=previous_error,
            )
            raise document_error from error
        except DocumentSessionError as error:
            self._finish_failure(
                operation_id,
                previous_status=previous_status,
                error=(
                    previous_error
                    if error.code is DocumentSessionErrorCode.OPERATION_STALE
                    else _document_error(error)
                ),
            )
            raise
        except CoreError as error:
            wrapped = _project_invalid_error(
                error,
                operation_id=operation_id,
                phase="prepare_save",
                path=active.path,
            )
            self._finish_failure(
                operation_id,
                previous_status=previous_status,
                error=_document_error(wrapped),
            )
            raise wrapped from error
        except Exception as error:
            self._finish_unexpected_failure(
                error,
                operation_id=operation_id,
                previous_status=previous_status,
                path=active.path,
            )
            raise

    def guard_persistent_mutation(self) -> None:
        self._reject_closed(phase="gate")
        active = self._active
        if self._status is DocumentStatus.SAVING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVING,
                message="Persistent Project mutation is disabled during Save",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available to mutate",
                phase="gate",
            )
        if self._operation_id is not None or self._status is not DocumentStatus.READY:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Persistent Project mutation is disabled during document I/O",
                phase="gate",
                operation_id=self._operation_id,
                path=active.path,
            )

    def refresh_project_state(self) -> bool:
        self._reject_closed(phase="refresh")
        active = self._active
        if active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available to refresh",
                phase="refresh",
            )
        self.guard_persistent_mutation()
        snapshot = create_project_snapshot(active.project)
        return self._accept_observed_snapshot(snapshot)

    @staticmethod
    def _read_export_active(
        export: DocumentExportLifecyclePort,
        *,
        path: Path,
        phase: str,
    ) -> bool:
        try:
            value = export.has_active_job
        except Exception as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Export activity could not be observed",
                phase=phase,
                path=path,
                details=(("failure_type", type(error).__name__),),
            ) from error
        if type(value) is not bool:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Export activity observation must be bool",
                phase=phase,
                path=path,
                details=(("actual_type", type(value).__name__),),
            )
        return value

    def _require_save_candidate(self) -> _ActiveDocument:
        active = self._active
        if self._status is DocumentStatus.SAVING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVING,
                message="A Project Save is already active",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if self._status is DocumentStatus.NO_DOCUMENT and active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available to save",
                phase="gate",
            )
        if self._operation_id is not None or self._status is not DocumentStatus.READY:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Another document operation is already active",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available to save",
                phase="gate",
            )
        return active

    def _require_close_candidate(self) -> _ActiveDocument:
        active = self._active
        if self._status is DocumentStatus.SAVING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVING,
                message="Project Close is disabled during Save",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if self._status is DocumentStatus.NO_DOCUMENT and active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available to close",
                phase="gate",
            )
        if self._operation_id is not None or self._status is not DocumentStatus.READY:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Another document operation is already active",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available to close",
                phase="gate",
            )
        return active

    def _require_exit_candidate(self) -> _ActiveDocument:
        active = self._active
        if self._status is DocumentStatus.SAVING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVING,
                message="Application Exit is disabled during Save",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if self._operation_id is not None or self._status is not DocumentStatus.READY:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Another document operation is already active",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="No active Project is available for Application Exit",
                phase="gate",
            )
        return active

    def _install_pending_switch(
        self,
        origin: _DocumentSwitchOrigin,
        *,
        prepared: _PreparedActivation,
        publication_receipt: ProjectPublicationReceipt | None,
        publication_committed: bool,
    ) -> _PendingDocumentSwitch:
        self._validate_switch_origin(origin, path=prepared.active.path)
        if origin.kind is _DocumentSwitchKind.NEW:
            if publication_receipt is None or not publication_committed:
                raise DocumentSessionError(
                    code=DocumentSessionErrorCode.OPERATION_FAILED,
                    message="New Project switch requires accepted publication",
                    phase="prepare_switch",
                    operation_id=origin.operation_id,
                    path=prepared.active.path,
                    details=(("purpose", origin.kind.value),),
                )
        elif publication_receipt is not None or publication_committed:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Open Project switch cannot own publication evidence",
                phase="prepare_switch",
                operation_id=origin.operation_id,
                path=prepared.active.path,
                details=(("purpose", origin.kind.value),),
            )
        export = origin.export
        preview = origin.preview
        pending = _PendingDocumentSwitch(
            origin=replace(origin, export=None, preview=None),
            prepared=prepared,
            publication_receipt=publication_receipt,
            publication_committed=publication_committed,
            candidate_path=prepared.active.path,
            export=export,
            preview=preview,
            step=_DocumentSwitchStep.EXPORT,
        )
        self._pending_switch = pending
        self._validate_switch_identity(pending)
        return pending

    def _continue_pending_switch(
        self,
        pending: _PendingDocumentSwitch,
    ) -> DocumentState:
        if self._switch_in_progress:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Document Switch continuation is already running",
                phase="continue_switch",
                operation_id=pending.origin.operation_id,
                path=pending.candidate_path,
                details=(("purpose", pending.origin.kind.value),),
            )
        self._validate_switch_identity(pending)
        self._switch_in_progress = True
        try:
            while True:
                if pending.step is _DocumentSwitchStep.EXPORT:
                    if pending.export is not None:
                        try:
                            export_active = self._read_export_active(
                                pending.export,
                                path=pending.candidate_path,
                                phase="switch_export",
                            )
                        except DocumentSessionError as error:
                            self._fail_switch_child(
                                pending,
                                child_kind="export",
                                reason="active_query_failed",
                                cause=error,
                            )
                        if export_active:
                            self._fail_switch_child(
                                pending,
                                child_kind="export",
                                reason="export_became_active",
                            )
                        try:
                            pending.export.close()
                        except Exception as error:
                            self._fail_switch_child(
                                pending,
                                child_kind="export",
                                reason="close_failed",
                                cause=error,
                            )
                    next_pending = replace(
                        pending,
                        export=None,
                        step=_DocumentSwitchStep.PREVIEW,
                    )
                    self._advance_switch_step(
                        pending,
                        next_pending,
                        completed_child_kind="export",
                    )
                    pending = next_pending
                    continue

                if pending.step is _DocumentSwitchStep.PREVIEW:
                    if pending.preview is not None:
                        try:
                            pending.preview.close()
                        except Exception as error:
                            self._fail_switch_child(
                                pending,
                                child_kind="preview",
                                reason="close_failed",
                                cause=error,
                            )
                    next_pending = replace(
                        pending,
                        preview=None,
                        step=_DocumentSwitchStep.ACTIVATE,
                    )
                    self._advance_switch_step(
                        pending,
                        next_pending,
                        completed_child_kind="preview",
                    )
                    pending = next_pending
                    continue

                self._commit_document_switch(pending)
                return self.state
        finally:
            self._switch_in_progress = False

    def _advance_switch_step(
        self,
        pending: _PendingDocumentSwitch,
        next_pending: _PendingDocumentSwitch,
        *,
        completed_child_kind: str,
    ) -> None:
        self._validate_switch_identity(pending)
        if completed_child_kind == "export":
            if pending.step is not _DocumentSwitchStep.EXPORT:
                raise AssertionError("Export switch step is not current")
            self._export_child = None
        elif completed_child_kind == "preview":
            if pending.step is not _DocumentSwitchStep.PREVIEW:
                raise AssertionError("Preview switch step is not current")
            self._preview_child = None
        else:
            raise AssertionError("Document switch child kind is invalid")
        self._pending_switch = next_pending
        self._validate_switch_identity(next_pending)

    def _fail_switch_child(
        self,
        pending: _PendingDocumentSwitch,
        *,
        child_kind: str,
        reason: str,
        cause: Exception | None = None,
    ) -> None:
        details = [
            ("purpose", pending.origin.kind.value),
            ("switch_step", pending.step.value),
            ("child_kind", child_kind),
            ("reason", reason),
            (
                "publication_committed",
                "true" if pending.publication_committed else "false",
            ),
            ("candidate_path", str(pending.candidate_path)),
        ]
        if cause is not None:
            details.append(("failure_type", type(cause).__name__))
        error = DocumentSessionError(
            code=DocumentSessionErrorCode.CHILD_CLOSE_PENDING,
            message="Document switch child coordinator close is pending",
            phase="switch_child",
            operation_id=pending.origin.operation_id,
            path=pending.candidate_path,
            details=tuple(details),
        )
        self._validate_switch_identity(pending)
        projected = _document_error(error)
        if self._last_error != projected:
            self._last_error = projected
            self._state_revision += 1
        if cause is None:
            raise error
        raise error from cause

    def _validate_switch_origin(
        self,
        origin: _DocumentSwitchOrigin,
        *,
        path: Path,
    ) -> None:
        if self._status is not DocumentStatus.OPENING:
            raise _stale_switch_operation_error(
                origin,
                actual_operation_id=self._operation_id,
                actual_purpose=_current_continuation_purpose(self),
                path=path,
            )
        if self._operation_id != origin.operation_id:
            raise _stale_switch_operation_error(
                origin,
                actual_operation_id=self._operation_id,
                actual_purpose=_current_continuation_purpose(self),
                path=path,
            )
        if (
            self._active is not origin.active_before
            or self._session_id != origin.session_id
        ):
            raise _stale_switch_session_error(
                origin,
                actual_session_id=self._session_id,
                actual_purpose=_current_continuation_purpose(self),
                operation_id=origin.operation_id,
                path=path,
            )
        if (
            self._export_child is not origin.export
            or self._preview_child is not origin.preview
        ):
            raise _stale_switch_child_error(origin, path=path)
        if self._pending_close is not None or self._pending_switch is not None:
            raise _stale_continuation_purpose_error(
                expected_purpose=origin.kind.value,
                actual_purpose=(
                    _close_purpose(self._pending_close)
                    if self._pending_close is not None
                    else "document_switch"
                ),
                operation_id=origin.operation_id,
                path=path,
            )

    def _validate_switch_identity(
        self,
        pending: _PendingDocumentSwitch,
    ) -> None:
        origin = pending.origin
        if self._status is not DocumentStatus.OPENING:
            raise _stale_switch_operation_error(
                origin,
                actual_operation_id=self._operation_id,
                actual_purpose=_current_continuation_purpose(self),
                path=pending.candidate_path,
            )
        if self._pending_switch is not pending:
            raise _stale_switch_operation_error(
                origin,
                actual_operation_id=(
                    None
                    if self._pending_switch is None
                    else self._pending_switch.origin.operation_id
                ),
                actual_purpose=_current_continuation_purpose(self),
                path=pending.candidate_path,
            )
        if self._operation_id != origin.operation_id:
            raise _stale_switch_operation_error(
                origin,
                actual_operation_id=self._operation_id,
                actual_purpose=_current_continuation_purpose(self),
                path=pending.candidate_path,
            )
        if (
            self._active is not origin.active_before
            or self._session_id != origin.session_id
        ):
            raise _stale_switch_session_error(
                origin,
                actual_session_id=self._session_id,
                actual_purpose=_current_continuation_purpose(self),
                operation_id=origin.operation_id,
                path=pending.candidate_path,
            )
        if (
            self._export_child is not pending.export
            or self._preview_child is not pending.preview
        ):
            raise _stale_switch_child_error(origin, path=pending.candidate_path)
        if self._pending_close is not None:
            raise _stale_continuation_purpose_error(
                expected_purpose=origin.kind.value,
                actual_purpose=_close_purpose(self._pending_close),
                operation_id=origin.operation_id,
                path=pending.candidate_path,
            )

    def _commit_document_switch(
        self,
        pending: _PendingDocumentSwitch,
    ) -> None:
        self._validate_switch_identity(pending)
        if pending.step is not _DocumentSwitchStep.ACTIVATE:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document Switch activation step is not ready",
                phase="commit_switch",
                operation_id=pending.origin.operation_id,
                path=pending.candidate_path,
                details=(("purpose", pending.origin.kind.value),),
            )
        prepared = pending.prepared
        self._active = prepared.active
        self._export_child = None
        self._preview_child = None
        self._pending_switch = None
        self._session_id = prepared.session_id
        self._project_revision = prepared.project_revision
        self._operation_id = None
        self._status = DocumentStatus.READY
        self._last_error = None
        self._state_revision += 1

    def _begin_closing(
        self,
        active: _ActiveDocument,
        *,
        destination: _CloseDestination,
        export_action: ExitExportAction | None,
    ) -> _PendingClose:
        session_id = self._session_id
        try:
            _validate_identity(session_id, "session_id")
            operation_id = self._next_identity(
                self._operation_id_factory,
                self._used_operation_ids,
                "operation_id",
            )
        except (TypeError, ValueError) as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document Close identity preparation failed",
                phase="prepare_close",
                path=active.path,
                details=(("failure_type", type(error).__name__),),
            ) from error
        if session_id is None:
            raise AssertionError("Validated session identity cannot be None")
        pending = _PendingClose(
            active_before=active,
            session_id=session_id,
            operation_id=operation_id,
            export=self._export_child,
            preview=self._preview_child,
            destination=destination,
            export_action=export_action,
            cancel_intent_sent=False,
            step=_CloseStep.EXPORT,
        )
        self._pending_close = pending
        self._operation_id = operation_id
        self._status = DocumentStatus.CLOSING
        self._state_revision += 1
        return pending

    def _continue_pending_close(
        self,
        pending: _PendingClose,
        *,
        expected_destination: _CloseDestination,
    ) -> DocumentState:
        if self._close_in_progress:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Document Close continuation is already running",
                phase="continue_close",
                operation_id=pending.operation_id,
                path=pending.active_before.path,
            )
        self._require_pending_destination(
            pending,
            expected=expected_destination,
            phase="continue_close",
        )
        self._validate_close_identity(pending)
        self._close_in_progress = True
        try:
            while True:
                if pending.step is _CloseStep.EXPORT:
                    if pending.export is not None:
                        try:
                            export_active = self._read_export_active(
                                pending.export,
                                path=pending.active_before.path,
                                phase="close_export",
                            )
                        except DocumentSessionError as error:
                            self._fail_child_close(
                                pending,
                                child_kind="export",
                                reason="active_query_failed",
                                cause=error,
                            )
                        if export_active:
                            if pending.destination is _CloseDestination.NO_DOCUMENT:
                                self._fail_child_close(
                                    pending,
                                    child_kind="export",
                                    reason="export_became_active",
                                )
                            if (
                                pending.export_action is ExitExportAction.CANCEL
                                and not pending.cancel_intent_sent
                            ):
                                try:
                                    pending.export.cancel()
                                except Exception as error:
                                    self._fail_child_close(
                                        pending,
                                        child_kind="export",
                                        reason="cancel_failed",
                                        cause=error,
                                    )
                                next_pending = replace(
                                    pending,
                                    cancel_intent_sent=True,
                                )
                                self._advance_close_step(pending, next_pending)
                                pending = next_pending
                                try:
                                    export_active = self._read_export_active(
                                        pending.export,
                                        path=pending.active_before.path,
                                        phase="wait_exit_export",
                                    )
                                except DocumentSessionError as error:
                                    self._fail_child_close(
                                        pending,
                                        child_kind="export",
                                        reason="active_query_failed",
                                        cause=error,
                                    )
                            if export_active:
                                return self.state
                        try:
                            pending.export.close()
                        except Exception as error:
                            self._fail_child_close(
                                pending,
                                child_kind="export",
                                reason="close_failed",
                                cause=error,
                            )
                    next_pending = replace(
                        pending,
                        export=None,
                        step=_CloseStep.PREVIEW,
                    )
                    self._advance_close_step(pending, next_pending)
                    if self._export_child is pending.export:
                        self._export_child = None
                    pending = next_pending
                    continue

                if pending.step is _CloseStep.PREVIEW:
                    if pending.preview is not None:
                        try:
                            pending.preview.close()
                        except Exception as error:
                            self._fail_child_close(
                                pending,
                                child_kind="preview",
                                reason="close_failed",
                                cause=error,
                            )
                    next_pending = replace(
                        pending,
                        preview=None,
                        step=_CloseStep.RELEASE,
                    )
                    self._advance_close_step(pending, next_pending)
                    if self._preview_child is pending.preview:
                        self._preview_child = None
                    pending = next_pending
                    continue

                self._commit_close(pending)
                return self.state
        finally:
            self._close_in_progress = False

    def _advance_close_step(
        self,
        pending: _PendingClose,
        next_pending: _PendingClose,
    ) -> None:
        if self._pending_close is not pending:
            raise _stale_operation_error(
                pending.operation_id,
                actual_operation_id=(
                    None
                    if self._pending_close is None
                    else self._pending_close.operation_id
                ),
                path=pending.active_before.path,
            )
        self._pending_close = next_pending
        self._validate_close_identity(next_pending)

    def _fail_child_close(
        self,
        pending: _PendingClose,
        *,
        child_kind: str,
        reason: str,
        cause: Exception | None = None,
    ) -> None:
        details = [
            ("child_kind", child_kind),
            ("close_step", pending.step.value),
            ("reason", reason),
        ]
        if cause is not None:
            details.append(("failure_type", type(cause).__name__))
        error = DocumentSessionError(
            code=DocumentSessionErrorCode.CHILD_CLOSE_PENDING,
            message="Document child coordinator close is pending",
            phase="close_child",
            operation_id=pending.operation_id,
            path=pending.active_before.path,
            details=tuple(details),
        )
        self._validate_close_identity(pending)
        projected = _document_error(error)
        if self._last_error != projected:
            self._last_error = projected
            self._state_revision += 1
        if cause is None:
            raise error
        raise error from cause

    def _validate_close_identity(self, pending: _PendingClose) -> None:
        if self._status is not DocumentStatus.CLOSING:
            raise _stale_operation_error(
                pending.operation_id,
                actual_operation_id=self._operation_id,
                path=pending.active_before.path,
            )
        if self._pending_close is not pending:
            raise _stale_operation_error(
                pending.operation_id,
                actual_operation_id=(
                    None
                    if self._pending_close is None
                    else self._pending_close.operation_id
                ),
                path=pending.active_before.path,
            )
        if self._operation_id != pending.operation_id:
            raise _stale_operation_error(
                pending.operation_id,
                actual_operation_id=self._operation_id,
                path=pending.active_before.path,
            )
        if (
            self._session_id != pending.session_id
            or self._active is not pending.active_before
        ):
            raise _stale_session_error(
                pending.session_id,
                actual_session_id=self._session_id,
                operation_id=pending.operation_id,
                path=pending.active_before.path,
            )

    def _require_pending_destination(
        self,
        pending: _PendingClose,
        *,
        expected: _CloseDestination,
        phase: str,
    ) -> None:
        if pending.destination is expected:
            return
        expected_purpose = (
            "close_project"
            if expected is _CloseDestination.NO_DOCUMENT
            else "exit_application"
        )
        raise DocumentSessionError(
            code=DocumentSessionErrorCode.OPERATION_STALE,
            message="Document Close continuation destination is stale",
            phase=phase,
            operation_id=pending.operation_id,
            path=pending.active_before.path,
            details=(
                ("expected_purpose", expected_purpose),
                ("actual_purpose", _close_purpose(pending)),
                ("expected_destination", expected.value),
                ("actual_destination", repr(pending.destination)),
            ),
        )

    def _commit_close(self, pending: _PendingClose) -> None:
        self._validate_close_identity(pending)
        if self._pending_switch is not None:
            raise _stale_continuation_purpose_error(
                expected_purpose=_close_purpose(pending),
                actual_purpose=self._pending_switch.origin.kind.value,
                operation_id=pending.operation_id,
                path=pending.active_before.path,
            )
        if pending.step is not _CloseStep.RELEASE:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document Close release step is not ready",
                phase="commit_close",
                operation_id=pending.operation_id,
                path=pending.active_before.path,
            )
        self._active = None
        self._export_child = None
        self._preview_child = None
        self._pending_close = None
        self._session_id = None
        self._operation_id = None
        self._status = DocumentStatus(pending.destination.value)
        self._last_error = None
        self._state_revision += 1

    def _commit_empty_exit(self) -> None:
        if self._status is not DocumentStatus.NO_DOCUMENT or self._active is not None:
            raise AssertionError("Empty Application Exit requires NO_DOCUMENT")
        if self._pending_switch is not None:
            raise AssertionError("Empty Application Exit cannot own a switch pending")
        self._export_child = None
        self._preview_child = None
        self._pending_close = None
        self._session_id = None
        self._operation_id = None
        self._status = DocumentStatus.CLOSED
        self._last_error = None
        self._state_revision += 1

    def _reject_closed(self, *, phase: str) -> None:
        if self._status is not DocumentStatus.CLOSED:
            return
        raise DocumentSessionError(
            code=DocumentSessionErrorCode.OPERATION_ACTIVE,
            message="DocumentSession is permanently closed",
            phase=phase,
        )

    def _begin_saving(
        self,
    ) -> tuple[str, DocumentStatus, DocumentError | None]:
        operation_id = self._next_identity(
            self._operation_id_factory,
            self._used_operation_ids,
            "operation_id",
        )
        previous_status = self._status
        previous_error = self._last_error
        self._operation_id = operation_id
        self._status = DocumentStatus.SAVING
        self._state_revision += 1
        return operation_id, previous_status, previous_error

    def _accept_observed_snapshot(self, snapshot: ProjectSnapshot) -> bool:
        active = self._active
        if active is None:
            raise AssertionError("A Project snapshot requires an active document")
        if active.current_snapshot.matches(snapshot):
            return False
        self._active = _ActiveDocument(
            project=active.project,
            timeline_id=active.timeline_id,
            path=active.path,
            source_kind=active.source_kind,
            observed_schema=active.observed_schema,
            current_snapshot=snapshot,
            saved_baseline=active.saved_baseline,
            editing_session=active.editing_session,
        )
        self._project_revision += 1
        self._state_revision += 1
        return True

    def _require_switch_candidate(self) -> _ActiveDocument | None:
        active = self._active
        if self._status is DocumentStatus.SAVING:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.SAVING,
                message="Project switching is disabled during Save",
                phase="gate",
                operation_id=self._operation_id,
                path=None if self._active is None else self._active.path,
            )
        if self._operation_id is not None or self._status not in (
            DocumentStatus.NO_DOCUMENT,
            DocumentStatus.READY,
        ):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_ACTIVE,
                message="Another document operation is already active",
                phase="gate",
                operation_id=self._operation_id,
                path=None if active is None else active.path,
            )
        if self._status is DocumentStatus.READY and active is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.NO_ACTIVE_PROJECT,
                message="A ready document switch requires an active Project",
                phase="gate",
            )
        return active

    def _prepare_document_switch_gate(
        self,
        *,
        discard_dirty: bool,
        kind: _DocumentSwitchKind,
    ) -> None:
        active = self._require_switch_candidate()
        if active is None:
            return
        export = self._export_child
        if export is not None and self._read_export_active(
            export,
            path=active.path,
            phase="gate_switch_export",
        ):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.EXPORT_ACTIVE,
                message="Project switching is disabled while an export job is active",
                phase="gate_switch_export",
                path=active.path,
                details=(("purpose", kind.value),),
            )
        try:
            observed_snapshot = create_project_snapshot(active.project)
        except CoreError as error:
            raise _project_invalid_error(
                error,
                operation_id=None,
                phase="prepare_switch",
                path=active.path,
            ) from error
        self._accept_observed_snapshot(observed_snapshot)
        active = self._active
        if active is None:
            raise AssertionError("Document switch candidate must remain active")
        if (
            not discard_dirty
            and not active.current_snapshot.matches(active.saved_baseline)
        ):
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.DIRTY_CONFIRMATION_REQUIRED,
                message="Dirty Project replacement requires discard confirmation",
                phase="gate",
                path=active.path,
                details=(("purpose", kind.value),),
            )

    def _begin_opening(
        self,
        *,
        kind: _DocumentSwitchKind,
    ) -> _DocumentSwitchOrigin:
        active = self._active
        session_id = self._session_id
        try:
            if active is not None:
                _validate_identity(session_id, "session_id")
            elif session_id is not None:
                raise ValueError(
                    "session_id must be None without an active document"
                )
            operation_id = self._next_identity(
                self._operation_id_factory,
                self._used_operation_ids,
                "operation_id",
            )
        except (TypeError, ValueError) as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document Switch identity preparation failed",
                phase="prepare_switch",
                path=None if active is None else active.path,
                details=(
                    ("purpose", kind.value),
                    ("failure_type", type(error).__name__),
                ),
            ) from error
        previous_status = self._status
        previous_error = self._last_error
        origin = _DocumentSwitchOrigin(
            kind=kind,
            previous_status=previous_status,
            previous_error=previous_error,
            active_before=active,
            session_id=session_id,
            operation_id=operation_id,
            export=self._export_child,
            preview=self._preview_child,
        )
        self._operation_id = operation_id
        self._status = DocumentStatus.OPENING
        self._state_revision += 1
        return origin

    def _validate_loaded_candidate(
        self,
        candidate: LoadedProjectCandidate,
        *,
        requested_path: Path,
        operation_id: str,
    ) -> tuple[ProjectSnapshot, str]:
        if not isinstance(candidate, LoadedProjectCandidate):
            raise TypeError("Project storage returned an invalid load candidate")
        if candidate.operation_id != operation_id:
            raise _stale_operation_error(
                operation_id,
                actual_operation_id=candidate.operation_id,
                path=requested_path,
            )
        snapshot = create_project_snapshot(candidate.project)
        if not snapshot.matches(candidate.snapshot):
            raise ProjectStorageError(
                code=ProjectStorageErrorCode.VERIFY_FAILED,
                message="Loaded Project candidate snapshot does not match its Project",
                phase=ProjectStoragePhase.VERIFY,
                operation_id=operation_id,
                path=candidate.resolved_path,
                details=(
                    ("candidate_sha256", candidate.snapshot.sha256),
                    ("actual_sha256", snapshot.sha256),
                ),
            )
        timeline_id = candidate.main_timeline_id
        if timeline_id is None:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.MAIN_TIMELINE_MISSING,
                message="Project has no main Timeline",
                phase="validate_candidate",
                operation_id=operation_id,
                path=candidate.resolved_path,
            )
        if timeline_id != candidate.project.main_timeline_id:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.PROJECT_INVALID,
                message="Loaded Project candidate main Timeline identity is inconsistent",
                phase="validate_candidate",
                operation_id=operation_id,
                path=candidate.resolved_path,
            )
        candidate.project.get_timeline(timeline_id)
        return snapshot, timeline_id

    def _validate_publication_receipt(
        self,
        receipt: ProjectPublicationReceipt,
        *,
        snapshot: ProjectSnapshot,
        target: Path,
        replace_existing: bool,
        operation_id: str,
    ) -> None:
        if not isinstance(receipt, ProjectPublicationReceipt):
            raise TypeError("Project storage returned an invalid publication receipt")
        if receipt.operation_id != operation_id:
            raise _stale_operation_error(
                operation_id,
                actual_operation_id=receipt.operation_id,
                path=target,
            )
        if (
            receipt.published_sha256 != snapshot.sha256
            or receipt.replace_existing is not replace_existing
            or not receipt.target.is_absolute()
            or receipt.target != target
        ):
            raise ProjectStorageError(
                code=ProjectStorageErrorCode.VERIFY_FAILED,
                message="Project publication receipt does not match the request",
                phase=ProjectStoragePhase.PUBLISH,
                operation_id=operation_id,
                path=receipt.target,
                details=(
                    ("expected_sha256", snapshot.sha256),
                    ("actual_sha256", receipt.published_sha256),
                    ("requested_target", str(target)),
                    ("receipt_target", str(receipt.target)),
                ),
            )

    def _prepare_save(
        self,
        *,
        active: _ActiveDocument,
        snapshot: ProjectSnapshot,
        operation_id: str,
        target: Path,
        replace_existing: bool,
        resulting_path: Path,
        resulting_source_kind: DocumentSourceKind,
        resulting_observed_schema: str,
    ) -> _PreparedSave:
        if self._operation_id != operation_id:
            raise _stale_operation_error(
                operation_id,
                actual_operation_id=self._operation_id,
                path=active.path,
            )
        session_id = self._session_id
        try:
            _validate_identity(session_id, "session_id")
        except ValueError as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document Save session identity preparation failed",
                phase="prepare_save",
                operation_id=operation_id,
                path=active.path,
                details=(("failure_type", type(error).__name__),),
            ) from error
        if session_id is None:
            raise AssertionError("Validated session identity cannot be None")
        active_after = _ActiveDocument(
            project=active.project,
            timeline_id=active.timeline_id,
            path=resulting_path,
            source_kind=resulting_source_kind,
            observed_schema=resulting_observed_schema,
            current_snapshot=snapshot,
            saved_baseline=snapshot,
            editing_session=active.editing_session,
        )
        request = ProjectPublishRequest(
            snapshot=snapshot,
            target=target,
            replace_existing=replace_existing,
            operation_id=operation_id,
        )
        return _PreparedSave(
            active_before=active,
            active_after=active_after,
            snapshot=snapshot,
            session_id=session_id,
            operation_id=operation_id,
            target=target,
            request=request,
        )

    def _validate_save_identity(self, prepared: _PreparedSave) -> None:
        if self._operation_id != prepared.operation_id:
            raise _stale_operation_error(
                prepared.operation_id,
                actual_operation_id=self._operation_id,
                path=prepared.target,
            )
        if self._session_id != prepared.session_id:
            raise _stale_session_error(
                prepared.session_id,
                actual_session_id=self._session_id,
                operation_id=prepared.operation_id,
                path=prepared.target,
            )
        if self._active is not prepared.active_before:
            raise _stale_session_error(
                prepared.session_id,
                actual_session_id=self._session_id,
                operation_id=prepared.operation_id,
                path=prepared.target,
            )

    def _commit_save(self, prepared: _PreparedSave) -> None:
        prepared.active_before.editing_session.mark_saved()
        self._active = prepared.active_after
        self._operation_id = None
        self._status = DocumentStatus.READY
        self._last_error = None
        self._state_revision += 1

    def _editing_mutation_error(self, project: Project) -> EditingError | None:
        active = self._active
        if active is None or active.project is not project:
            return EditingError(
                DocumentSessionErrorCode.OPERATION_STALE.value,
                "Editing session no longer belongs to the active document",
            )
        try:
            self.guard_persistent_mutation()
        except DocumentSessionError as error:
            return EditingError(error.code.value, error.message)
        return None

    def _prepare_activation(
        self,
        *,
        project: Project,
        timeline_id: str,
        path: Path,
        source_kind: DocumentSourceKind,
        observed_schema: str,
        snapshot: ProjectSnapshot,
        operation_id: str,
    ) -> _PreparedActivation:
        if self._operation_id != operation_id:
            raise _stale_operation_error(
                operation_id,
                actual_operation_id=self._operation_id,
                path=path,
            )
        project.get_timeline(timeline_id)
        try:
            session_id = self._next_identity(
                self._session_id_factory,
                self._used_session_ids,
                "session_id",
            )
        except (TypeError, ValueError) as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document activation identity preparation failed",
                phase="prepare_activation",
                operation_id=operation_id,
                path=path,
                details=(("failure_type", type(error).__name__),),
            ) from error
        try:
            editing_session = TimelineEditSession(
                project=project,
                timeline_id=timeline_id,
                persistent_mutation_guard=(
                    lambda: self._editing_mutation_error(project)
                ),
                persistent_change_callback=self.refresh_project_state,
            )
        except (CoreError, TypeError, ValueError, RuntimeError) as error:
            raise DocumentSessionError(
                code=DocumentSessionErrorCode.OPERATION_FAILED,
                message="Document editing session preparation failed",
                phase="prepare_activation",
                operation_id=operation_id,
                path=path,
                cause_code=(
                    error.code.value if isinstance(error, CoreError) else None
                ),
                cause_path=error.path if isinstance(error, CoreError) else None,
                details=(("failure_type", type(error).__name__),),
            ) from error
        previous_snapshot = (
            None if self._active is None else self._active.current_snapshot
        )
        active = _ActiveDocument(
            project=project,
            timeline_id=timeline_id,
            path=path,
            source_kind=source_kind,
            observed_schema=observed_schema,
            current_snapshot=snapshot,
            saved_baseline=snapshot,
            editing_session=editing_session,
        )
        project_revision = self._project_revision + int(
            previous_snapshot is None or not previous_snapshot.matches(snapshot)
        )
        return _PreparedActivation(
            active=active,
            session_id=session_id,
            project_revision=project_revision,
        )

    def _handle_storage_failure(
        self,
        error: ProjectStorageError,
        *,
        operation_id: str,
        previous_status: DocumentStatus,
        previous_error: DocumentError | None,
    ) -> DocumentSessionError:
        if error.operation_id != operation_id:
            stale = _stale_operation_error(
                operation_id,
                actual_operation_id=error.operation_id,
                path=error.path,
            )
            self._finish_failure(
                operation_id,
                previous_status=previous_status,
                error=previous_error,
            )
            raise stale from error
        self._finish_failure(
            operation_id,
            previous_status=previous_status,
            error=_document_error(error),
        )
        return _document_session_error_from_storage(error)

    def _finish_unexpected_failure(
        self,
        error: Exception,
        *,
        operation_id: str,
        previous_status: DocumentStatus,
        path: Path,
    ) -> None:
        self._finish_failure(
            operation_id,
            previous_status=previous_status,
            error=DocumentError(
                code=DocumentSessionErrorCode.OPERATION_FAILED.value,
                message="Document operation failed unexpectedly",
                phase="operation",
                operation_id=operation_id,
                path=path,
                details=(("exception_type", type(error).__name__),),
            ),
        )

    def _finish_failure(
        self,
        operation_id: str,
        *,
        previous_status: DocumentStatus,
        error: DocumentError | None,
    ) -> None:
        if self._operation_id != operation_id:
            return
        if (
            self._pending_switch is not None
            and self._pending_switch.origin.operation_id == operation_id
        ):
            self._pending_switch = None
        self._operation_id = None
        self._status = previous_status
        self._last_error = error
        self._state_revision += 1

    def _is_dirty(self) -> bool:
        active = self._active
        return active is not None and not active.current_snapshot.matches(
            active.saved_baseline
        )

    @staticmethod
    def _next_identity(
        factory: Callable[[], str],
        used: set[str],
        field: str,
    ) -> str:
        value = factory()
        _validate_identity(value, field)
        if value in used:
            raise ValueError(f"{field} factory returned a duplicate identity")
        used.add(value)
        return value


def _create_empty_project(project_name: str) -> Project:
    project = Project.create(name=project_name)
    timeline = project.create_timeline(
        name="Main",
        edit_rate=FrameRate(30, 1),
    )
    project.set_main_timeline(timeline.id)
    editor = project.edit_timeline(timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO)
    editor.add_track(name="A1", kind=TrackKind.AUDIO)
    project.validate()
    return project


def _source_kind(candidate: LoadedProjectCandidate) -> DocumentSourceKind:
    if (
        candidate.observed_schema == PROJECT_JSON_SCHEMA
        and candidate.resolved_path.suffix.casefold() == ".movix"
    ):
        return DocumentSourceKind.CANONICAL
    return DocumentSourceKind.LEGACY


def _new_operation_id() -> str:
    return f"document-operation-{uuid4().hex}"


def _new_session_id() -> str:
    return f"document-session-{uuid4().hex}"


def _absolute_path(value: object, field: str) -> Path:
    try:
        path = Path(value)  # type: ignore[arg-type]
    except TypeError as error:
        raise TypeError(f"{field} must be path-like") from error
    if not path.is_absolute():
        raise ValueError(
            f"{field} must be absolute; relative paths are not resolved from cwd"
        )
    return path


def _normalize_publication_target(
    path: Path,
    *,
    operation_id: str,
) -> Path:
    try:
        return path.parent.resolve(strict=False) / path.name
    except (OSError, RuntimeError) as error:
        code = (
            DocumentSessionErrorCode.PERMISSION_DENIED
            if isinstance(error, PermissionError)
            else DocumentSessionErrorCode.INVALID_PATH
        )
        raise DocumentSessionError(
            code=code,
            message="Project publication target could not be normalized",
            phase="prepare",
            operation_id=operation_id,
            path=path,
            details=(
                ("failure_type", type(error).__name__),
                ("errno", repr(getattr(error, "errno", None))),
                ("winerror", repr(getattr(error, "winerror", None))),
            ),
        ) from error


def _normalize_save_as_filename(path: Path) -> str:
    """Return the canonical lowercase ``.movix`` filename for ``path``.

    This is a pure string operation. It never touches the filesystem and must
    not call ``resolve()``/``exists()``/``stat()``. Extension rules:

      - ``project``                  -> ``project.movix``  (append)
      - ``project.MOVIX``            -> ``project.movix``  (casefold suffix)
      - ``project.json``             -> ``project.movix``  (replace suffix)
      - ``project.movix.json``       -> ``project.movix``  (strip .json, casefold)
      - any other suffix             -> ``project.movix``  (replace suffix)

    The final product extension is always lowercase ``.movix``. Relative paths
    must be rejected earlier by ``SaveAsProjectRequest``.
    """
    name = path.name
    lower_name = name.casefold()
    if lower_name.endswith(".movix.json"):
        stem = name[: -len(".movix.json")]
        return f"{stem}.movix"
    if not path.suffix:
        return f"{name}.movix"
    return f"{path.stem}.movix"


def _normalize_save_as_target(
    path: Path,
    *,
    operation_id: str,
) -> Path:
    """Resolve the parent directory of an already filename-normalized target.

    The filename must already be canonical lowercase ``.movix`` (typically via
    ``_normalize_save_as_filename`` at DTO construction time). The parent
    directory is resolved the same way as ``_normalize_publication_target`` so
    that structural path errors map to ``DocumentSessionError``.
    """
    return _normalize_publication_target(path, operation_id=operation_id)


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


_MISSING_CHILD_ATTRIBUTE = object()


def _validate_child_port(
    child: object | None,
    *,
    child_kind: str,
    path: Path | None,
) -> None:
    if child is None:
        return
    try:
        close = getattr(child, "close")
    except Exception as error:
        raise _child_registration_error(
            "Document child coordinator does not provide close()",
            path=path,
            details=(
                ("child_kind", child_kind),
                ("failure_type", type(error).__name__),
            ),
        ) from error
    if not callable(close):
        raise _child_registration_error(
            "Document child coordinator close must be callable",
            path=path,
            details=(("child_kind", child_kind),),
        )
    if child_kind == "export":
        if (
            getattr_static(
                child,
                "has_active_job",
                _MISSING_CHILD_ATTRIBUTE,
            )
            is _MISSING_CHILD_ATTRIBUTE
        ):
            raise _child_registration_error(
                "Document export coordinator must provide has_active_job",
                path=path,
                details=(("child_kind", child_kind),),
            )
        try:
            cancel = getattr(child, "cancel")
        except Exception as error:
            raise _child_registration_error(
                "Document export coordinator does not provide cancel()",
                path=path,
                details=(
                    ("child_kind", child_kind),
                    ("failure_type", type(error).__name__),
                ),
            ) from error
        if not callable(cancel):
            raise _child_registration_error(
                "Document export coordinator cancel must be callable",
                path=path,
                details=(("child_kind", child_kind),),
            )


def _child_registration_error(
    message: str,
    *,
    path: Path | None,
    details: DocumentErrorDetails,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_FAILED,
        message=message,
        phase="attach_child",
        path=path,
        details=details,
    )


def _freeze_details(value: object) -> DocumentErrorDetails:
    try:
        pairs = tuple(tuple(pair) for pair in value)  # type: ignore[arg-type]
    except TypeError as error:
        raise TypeError("Document error details must contain string pairs") from error
    if any(
        len(pair) != 2
        or not isinstance(pair[0], str)
        or not isinstance(pair[1], str)
        for pair in pairs
    ):
        raise TypeError("Document error details must contain string pairs")
    return tuple(sorted(pairs))


def _mapping_details(value: Mapping[str, object]) -> DocumentErrorDetails:
    return tuple(
        sorted(
            (key, item if isinstance(item, str) else repr(item))
            for key, item in value.items()
        )
    )


def _document_session_error_from_storage(
    error: ProjectStorageError,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode(error.code.value),
        message=error.message,
        phase=error.phase.value,
        operation_id=error.operation_id,
        path=error.path,
        cause_code=error.cause_code,
        cause_path=error.cause_path,
        details=error.details,
    )


def _document_error(
    error: ProjectStorageError | DocumentSessionError,
) -> DocumentError:
    if isinstance(error, ProjectStorageError):
        return DocumentError(
            code=error.code.value,
            message=error.message,
            phase=error.phase.value,
            operation_id=error.operation_id,
            path=error.path,
            cause_code=error.cause_code,
            cause_path=error.cause_path,
            details=error.details,
        )
    return DocumentError(
        code=error.code.value,
        message=error.message,
        phase=error.phase,
        operation_id=error.operation_id,
        path=error.path,
        cause_code=error.cause_code,
        cause_path=error.cause_path,
        details=error.details,
    )


def _project_invalid_error(
    cause: CoreError,
    *,
    operation_id: str | None,
    phase: str,
    path: Path,
) -> DocumentSessionError:
    details = dict(cause.details)
    if cause.entity_id is not None:
        details["cause_entity_id"] = cause.entity_id
    return DocumentSessionError(
        code=DocumentSessionErrorCode.PROJECT_INVALID,
        message="Project failed Core validation",
        phase=phase,
        operation_id=operation_id,
        path=path,
        cause_code=cause.code.value,
        cause_path=cause.path,
        details=_mapping_details(details),
    )


def _close_purpose(pending: _PendingClose) -> str:
    if pending.destination is _CloseDestination.NO_DOCUMENT:
        return "close_project"
    return "exit_application"


def _current_continuation_purpose(session: DocumentSession) -> str:
    if session._pending_switch is not None:
        return session._pending_switch.origin.kind.value
    if session._pending_close is not None:
        return _close_purpose(session._pending_close)
    if session._status is DocumentStatus.OPENING:
        return "document_switch"
    if session._status is DocumentStatus.CLOSING:
        return "document_close"
    return "none"


def _stale_continuation_purpose_error(
    *,
    expected_purpose: str,
    actual_purpose: str,
    operation_id: str | None,
    path: Path | None,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_STALE,
        message="Document continuation purpose is stale",
        phase="continue_operation",
        operation_id=operation_id,
        path=path,
        details=(
            ("expected_purpose", expected_purpose),
            ("actual_purpose", actual_purpose),
        ),
    )


def _stale_switch_operation_error(
    origin: _DocumentSwitchOrigin,
    *,
    actual_operation_id: str | None,
    actual_purpose: str,
    path: Path | None,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_STALE,
        message="Document Switch operation identity is stale",
        phase="accept_result",
        operation_id=origin.operation_id,
        path=path,
        details=(
            ("expected_operation_id", origin.operation_id),
            ("actual_operation_id", repr(actual_operation_id)),
            ("expected_purpose", origin.kind.value),
            ("actual_purpose", actual_purpose),
        ),
    )


def _stale_switch_session_error(
    origin: _DocumentSwitchOrigin,
    *,
    actual_session_id: str | None,
    actual_purpose: str,
    operation_id: str,
    path: Path | None,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_STALE,
        message="Document Switch session identity is stale",
        phase="accept_result",
        operation_id=operation_id,
        path=path,
        details=(
            ("expected_session_id", repr(origin.session_id)),
            ("actual_session_id", repr(actual_session_id)),
            ("expected_purpose", origin.kind.value),
            ("actual_purpose", actual_purpose),
        ),
    )


def _stale_switch_child_error(
    origin: _DocumentSwitchOrigin,
    *,
    path: Path | None,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_STALE,
        message="Document Switch child identity is stale",
        phase="accept_result",
        operation_id=origin.operation_id,
        path=path,
        details=(
            ("expected_purpose", origin.kind.value),
            ("actual_purpose", origin.kind.value),
            ("reason", "child_identity_mismatch"),
        ),
    )


def _stale_operation_error(
    expected_operation_id: str,
    *,
    actual_operation_id: str | None,
    path: Path | None,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_STALE,
        message="Document operation result identity is stale",
        phase="accept_result",
        operation_id=expected_operation_id,
        path=path,
        details=(
            ("expected_operation_id", expected_operation_id),
            ("actual_operation_id", repr(actual_operation_id)),
        ),
    )


def _stale_session_error(
    expected_session_id: str,
    *,
    actual_session_id: str | None,
    operation_id: str,
    path: Path | None,
) -> DocumentSessionError:
    return DocumentSessionError(
        code=DocumentSessionErrorCode.OPERATION_STALE,
        message="Document operation session identity is stale",
        phase="accept_result",
        operation_id=operation_id,
        path=path,
        details=(
            ("expected_session_id", expected_session_id),
            ("actual_session_id", repr(actual_session_id)),
        ),
    )


__all__ = [
    "CloseProjectRequest",
    "DocumentError",
    "DocumentErrorDetails",
    "DocumentSession",
    "DocumentSessionError",
    "DocumentSessionErrorCode",
    "DocumentSourceKind",
    "DocumentState",
    "DocumentStatus",
    "ExitApplicationRequest",
    "ExitExportAction",
    "NewProjectRequest",
    "OpenProjectRequest",
    "SaveAsProjectRequest",
]
