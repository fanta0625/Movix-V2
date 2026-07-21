from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from inspect import signature
from pathlib import Path
from typing import Protocol, TypeAlias
from uuid import uuid4

from movix.core import CoreError, ErrorCode, MediaClip, Project, TextClip, Time
from movix.editing import EditingError, TimelineEditSession
from movix.ui import DeleteClipIntent, SplitClipIntent

from .av_preview import AVPreviewCoordinator
from .command_state import (
    CommandId,
    CommandInteractionContext,
    CommandStateCoordinator,
    CommandStateSnapshot,
    ExportCommandObservation,
    PreviewCommandObservation,
)
from .document_session import (
    CloseProjectRequest,
    DocumentSession,
    DocumentSessionError,
    DocumentSessionErrorCode,
    DocumentSourceKind,
    DocumentState,
    DocumentStatus,
    ExitApplicationRequest,
    ExitExportAction,
    NewProjectRequest,
    OpenProjectRequest,
    SaveAsProjectRequest,
)
from .playback import AVPreviewState, PlaybackError, PlaybackStatus
from .timeline_editing import TimelineEditCoordinator, TimelineEditResult


class CommandResultStatus(str, Enum):
    EXECUTED = "executed"
    REJECTED = "rejected"
    COMMAND_STATE_STALE = "command_state_stale"
    DIALOG_REQUIRED = "dialog_required"
    EFFECT_REQUIRED = "effect_required"
    DIALOG_CANCELLED = "dialog_cancelled"
    PENDING = "pending"
    OWNER_ERROR = "owner_error"


class CommandDialogKind(str, Enum):
    NEW_PROJECT_TARGET = "new_project_target"
    OPEN_PROJECT_PATH = "open_project_path"
    SAVE_AS_TARGET = "save_as_target"
    DOCUMENT_DIRTY = "document_dirty"
    EXIT_EXPORT = "exit_export"
    EXPORT_TARGET = "export_target"


class CommandShellEffectKind(str, Enum):
    SET_MEDIA_PANEL_VISIBLE = "set_media_panel_visible"
    SET_EXPORT_PANEL_VISIBLE = "set_export_panel_visible"
    ACTIVATE_LIGHT_THEME = "activate_light_theme"
    ACTIVATE_DARK_THEME = "activate_dark_theme"
    SHOW_ABOUT = "show_about"
    OPEN_OUTPUT = "open_output"
    CLOSE_APPLICATION = "close_application"


class DocumentDirtyAction(str, Enum):
    SAVE = "save"
    DISCARD = "discard"


class CommandContinuationKind(str, Enum):
    REINVOKE_COMMAND = "reinvoke_command"
    DOCUMENT_SWITCH = "document_switch"
    CLOSE_PROJECT = "close_project"
    EXIT_APPLICATION = "exit_application"
    EXPORT_JOB = "export_job"


@dataclass(frozen=True, slots=True)
class NewProjectCommandPayload:
    target: Path
    replace_existing: bool
    dirty_action: DocumentDirtyAction | None = None
    dirty_project_revision: int | None = None

    def __post_init__(self) -> None:
        target = _absolute_path(self.target, "target")
        if not target.name.casefold().endswith(".movix"):
            raise ValueError("target must use the .movix extension")
        object.__setattr__(self, "target", target)
        _validate_bool(self.replace_existing, "replace_existing")
        _validate_dirty_pair(
            self.dirty_action,
            self.dirty_project_revision,
        )


@dataclass(frozen=True, slots=True)
class OpenProjectCommandPayload:
    path: Path
    dirty_action: DocumentDirtyAction | None = None
    dirty_project_revision: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", _absolute_path(self.path, "path"))
        _validate_dirty_pair(
            self.dirty_action,
            self.dirty_project_revision,
        )


@dataclass(frozen=True, slots=True)
class SaveAsCommandPayload:
    target: Path
    replace_existing: bool
    source_project_revision: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "target", _absolute_path(self.target, "target"))
        _validate_bool(self.replace_existing, "replace_existing")
        _validate_revision(
            self.source_project_revision,
            "source_project_revision",
        )


@dataclass(frozen=True, slots=True)
class CloseProjectCommandPayload:
    dirty_action: DocumentDirtyAction
    dirty_project_revision: int

    def __post_init__(self) -> None:
        _validate_dirty_action(self.dirty_action, "dirty_action")
        _validate_revision(
            self.dirty_project_revision,
            "dirty_project_revision",
        )


@dataclass(frozen=True, slots=True)
class ExitApplicationCommandPayload:
    dirty_action: DocumentDirtyAction | None = None
    dirty_project_revision: int | None = None
    active_export_action: ExitExportAction | None = None
    active_export_job_id: str | None = None

    def __post_init__(self) -> None:
        _validate_dirty_pair(
            self.dirty_action,
            self.dirty_project_revision,
        )
        if self.active_export_action is not None and not isinstance(
            self.active_export_action,
            ExitExportAction,
        ):
            raise TypeError("active_export_action must be an ExitExportAction or None")
        if self.active_export_job_id is not None:
            _validate_identity(
                self.active_export_job_id,
                "active_export_job_id",
            )
        if (self.active_export_action is None) != (
            self.active_export_job_id is None
        ):
            raise ValueError(
                "active_export_action and active_export_job_id must coexist"
            )


@dataclass(frozen=True, slots=True)
class ExportStartCommandPayload:
    target: Path
    replace_existing: bool

    def __post_init__(self) -> None:
        target = _absolute_path(self.target, "target")
        if not target.name.endswith(".mp4"):
            raise ValueError("target must use the .mp4 extension")
        object.__setattr__(self, "target", target)
        _validate_bool(self.replace_existing, "replace_existing")


@dataclass(frozen=True, slots=True)
class CommandDialogCancelledPayload:
    dialog_kind: CommandDialogKind

    def __post_init__(self) -> None:
        if not isinstance(self.dialog_kind, CommandDialogKind):
            raise TypeError("dialog_kind must be a CommandDialogKind")


CommandPayload: TypeAlias = (
    NewProjectCommandPayload
    | OpenProjectCommandPayload
    | SaveAsCommandPayload
    | CloseProjectCommandPayload
    | ExitApplicationCommandPayload
    | ExportStartCommandPayload
    | CommandDialogCancelledPayload
    | None
)


_COMMAND_PAYLOAD_TYPES = (
    NewProjectCommandPayload,
    OpenProjectCommandPayload,
    SaveAsCommandPayload,
    CloseProjectCommandPayload,
    ExitApplicationCommandPayload,
    ExportStartCommandPayload,
    CommandDialogCancelledPayload,
)


@dataclass(frozen=True, slots=True)
class CommandInvocation:
    command_id: CommandId
    session_id: str | None
    document_revision: int
    command_revision: int
    payload: CommandPayload = None
    continuation_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if self.session_id is not None:
            _validate_identity(self.session_id, "session_id")
        _validate_revision(self.document_revision, "document_revision")
        _validate_revision(self.command_revision, "command_revision")
        if self.payload is not None and not isinstance(
            self.payload,
            _COMMAND_PAYLOAD_TYPES,
        ):
            raise TypeError("payload must belong to the closed CommandPayload union")
        if self.continuation_id is not None:
            _validate_identity(self.continuation_id, "continuation_id")


_OWNER_NAMES = frozenset(
    {"router", "document", "core", "editing", "preview", "export"}
)


@dataclass(frozen=True, slots=True)
class CommandOwnerError:
    owner: str
    code: str
    message: str
    phase: str | None = None
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        _validate_identity(self.owner, "owner")
        if self.owner not in _OWNER_NAMES:
            raise ValueError("owner is not a recognized command owner")
        _validate_identity(self.code, "code")
        if not isinstance(self.message, str):
            raise TypeError("message must be a string")
        if self.phase is not None:
            _validate_identity(self.phase, "phase")
        object.__setattr__(self, "details", _freeze_details(self.details))


_DIALOG_COMMAND_IDS = {
    CommandDialogKind.NEW_PROJECT_TARGET: frozenset({CommandId.DOCUMENT_NEW}),
    CommandDialogKind.OPEN_PROJECT_PATH: frozenset({CommandId.DOCUMENT_OPEN}),
    CommandDialogKind.SAVE_AS_TARGET: frozenset(
        {
            CommandId.DOCUMENT_SAVE,
            CommandId.DOCUMENT_SAVE_AS,
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
            CommandId.APPLICATION_EXIT,
        }
    ),
    CommandDialogKind.DOCUMENT_DIRTY: frozenset(
        {
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
            CommandId.APPLICATION_EXIT,
        }
    ),
    CommandDialogKind.EXIT_EXPORT: frozenset({CommandId.APPLICATION_EXIT}),
    CommandDialogKind.EXPORT_TARGET: frozenset({CommandId.EXPORT_START}),
}


@dataclass(frozen=True, slots=True)
class CommandDialogRequest:
    dialog_kind: CommandDialogKind
    command_id: CommandId
    suggested_path: Path | None = None
    document_project_revision: int | None = None
    export_job_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.dialog_kind, CommandDialogKind):
            raise TypeError("dialog_kind must be a CommandDialogKind")
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if self.command_id not in _DIALOG_COMMAND_IDS[self.dialog_kind]:
            raise ValueError("dialog_kind is not valid for command_id")
        if self.suggested_path is not None:
            object.__setattr__(
                self,
                "suggested_path",
                _absolute_path(self.suggested_path, "suggested_path"),
            )
        if self.document_project_revision is not None:
            _validate_revision(
                self.document_project_revision,
                "document_project_revision",
            )
        if self.export_job_id is not None:
            _validate_identity(self.export_job_id, "export_job_id")
        _validate_dialog_fields(self)


_EFFECT_COMMAND_IDS = {
    CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE: CommandId.VIEW_MEDIA_PANEL,
    CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE: CommandId.EXPORT_OPEN_PANEL,
    CommandShellEffectKind.ACTIVATE_LIGHT_THEME: CommandId.VIEW_THEME_LIGHT,
    CommandShellEffectKind.ACTIVATE_DARK_THEME: CommandId.VIEW_THEME_DARK,
    CommandShellEffectKind.SHOW_ABOUT: CommandId.HELP_ABOUT,
    CommandShellEffectKind.OPEN_OUTPUT: CommandId.EXPORT_OPEN_OUTPUT,
    CommandShellEffectKind.CLOSE_APPLICATION: CommandId.APPLICATION_EXIT,
}


@dataclass(frozen=True, slots=True)
class CommandShellEffect:
    kind: CommandShellEffectKind
    target_visible: bool | None = None
    output_path: Path | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, CommandShellEffectKind):
            raise TypeError("kind must be a CommandShellEffectKind")
        if self.target_visible is not None:
            _validate_bool(self.target_visible, "target_visible")
        if self.output_path is not None:
            object.__setattr__(
                self,
                "output_path",
                _absolute_path(self.output_path, "output_path"),
            )
        panel_kinds = {
            CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
            CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
        }
        if self.kind in panel_kinds:
            if self.target_visible is None or self.output_path is not None:
                raise ValueError("panel effects require only target_visible")
        elif self.kind is CommandShellEffectKind.OPEN_OUTPUT:
            if self.output_path is None or self.target_visible is not None:
                raise ValueError("OPEN_OUTPUT requires only output_path")
        elif self.target_visible is not None or self.output_path is not None:
            raise ValueError("this effect kind does not accept an additional value")


_CONTINUATION_COMMAND_IDS = {
    CommandContinuationKind.REINVOKE_COMMAND: frozenset(
        {
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
            CommandId.APPLICATION_EXIT,
        }
    ),
    CommandContinuationKind.DOCUMENT_SWITCH: frozenset(
        {CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN}
    ),
    CommandContinuationKind.CLOSE_PROJECT: frozenset({CommandId.DOCUMENT_CLOSE}),
    CommandContinuationKind.EXIT_APPLICATION: frozenset(
        {CommandId.APPLICATION_EXIT}
    ),
    CommandContinuationKind.EXPORT_JOB: frozenset(
        {
            CommandId.EXPORT_START,
            CommandId.EXPORT_CANCEL,
            CommandId.EXPORT_RETRY,
        }
    ),
}
_TOKEN_CONTINUATION_KINDS = frozenset(
    {
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandContinuationKind.CLOSE_PROJECT,
        CommandContinuationKind.EXIT_APPLICATION,
    }
)


@dataclass(frozen=True, slots=True)
class CommandContinuation:
    kind: CommandContinuationKind
    command_id: CommandId
    session_id: str | None
    continuation_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, CommandContinuationKind):
            raise TypeError("kind must be a CommandContinuationKind")
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if self.command_id not in _CONTINUATION_COMMAND_IDS[self.kind]:
            raise ValueError("continuation kind is not valid for command_id")
        if self.session_id is not None:
            _validate_identity(self.session_id, "session_id")
        if self.continuation_id is not None:
            _validate_identity(self.continuation_id, "continuation_id")
        if self.kind in _TOKEN_CONTINUATION_KINDS:
            if self.continuation_id is None:
                raise ValueError("this continuation kind requires continuation_id")
        elif self.continuation_id is not None:
            raise ValueError("this continuation kind does not accept continuation_id")


@dataclass(frozen=True, slots=True)
class CommandResult:
    status: CommandResultStatus
    command_id: CommandId
    snapshot: CommandStateSnapshot
    error: CommandOwnerError | None = None
    dialog: CommandDialogRequest | None = None
    effect: CommandShellEffect | None = None
    continuation: CommandContinuation | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, CommandResultStatus):
            raise TypeError("status must be a CommandResultStatus")
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if not isinstance(self.snapshot, CommandStateSnapshot):
            raise TypeError("snapshot must be a CommandStateSnapshot")
        if self.error is not None and not isinstance(self.error, CommandOwnerError):
            raise TypeError("error must be a CommandOwnerError or None")
        if self.dialog is not None and not isinstance(
            self.dialog,
            CommandDialogRequest,
        ):
            raise TypeError("dialog must be a CommandDialogRequest or None")
        if self.effect is not None and not isinstance(self.effect, CommandShellEffect):
            raise TypeError("effect must be a CommandShellEffect or None")
        if self.continuation is not None and not isinstance(
            self.continuation,
            CommandContinuation,
        ):
            raise TypeError("continuation must be a CommandContinuation or None")
        _validate_result_fields(self)
        if self.dialog is not None and self.dialog.command_id is not self.command_id:
            raise ValueError("dialog command_id must match result command_id")
        if self.effect is not None and (
            _EFFECT_COMMAND_IDS[self.effect.kind] is not self.command_id
        ):
            raise ValueError("effect command_id must match result command_id")
        if self.continuation is not None and (
            self.continuation.command_id is not self.command_id
        ):
            raise ValueError("continuation command_id must match result command_id")


class CommandExportPort(Protocol):
    @property
    def session_id(self) -> str: ...

    @property
    def project_id(self) -> str: ...

    @property
    def timeline_id(self) -> str: ...

    def observe(self) -> ExportCommandObservation: ...

    def start(
        self,
        *,
        target: Path,
        replace_existing: bool,
    ) -> CommandOwnerError | None: ...

    def cancel(self) -> CommandOwnerError | None: ...

    def retry(self) -> CommandOwnerError | None: ...


@dataclass(frozen=True, slots=True)
class CommandRouteContext:
    document_session: DocumentSession
    timeline_editing: TimelineEditCoordinator | None
    preview: AVPreviewCoordinator | None
    export: CommandExportPort | None
    interaction: CommandInteractionContext

    def __post_init__(self) -> None:
        if not isinstance(self.document_session, DocumentSession):
            raise TypeError("document_session must be a DocumentSession")
        if self.timeline_editing is not None and not isinstance(
            self.timeline_editing,
            TimelineEditCoordinator,
        ):
            raise TypeError(
                "timeline_editing must be a TimelineEditCoordinator or None"
            )
        if self.preview is not None and not isinstance(
            self.preview,
            AVPreviewCoordinator,
        ):
            raise TypeError("preview must be an AVPreviewCoordinator or None")
        if not isinstance(self.interaction, CommandInteractionContext):
            raise TypeError("interaction must be a CommandInteractionContext")
        _validate_export_port(self.export)


class CommandRouterContextProvider(Protocol):
    def resolve(self) -> CommandRouteContext: ...


@dataclass(frozen=True, slots=True)
class _FreshCommandProjection:
    context: CommandRouteContext
    document_state: DocumentState
    project: Project | None
    editing_session: TimelineEditSession | None
    preview: PreviewCommandObservation | None
    export: ExportCommandObservation | None
    snapshot: CommandStateSnapshot


@dataclass(frozen=True, slots=True)
class _DocumentContinuationRecord:
    continuation_id: str
    command_id: CommandId
    session_id: str | None
    operation_id: str
    purpose: CommandContinuationKind

    def __post_init__(self) -> None:
        _validate_identity(self.continuation_id, "continuation_id")
        if self.session_id is not None:
            _validate_identity(self.session_id, "session_id")
        _validate_identity(self.operation_id, "operation_id")
        command_ids = {
            CommandContinuationKind.DOCUMENT_SWITCH: {
                CommandId.DOCUMENT_NEW,
                CommandId.DOCUMENT_OPEN,
            },
            CommandContinuationKind.CLOSE_PROJECT: {
                CommandId.DOCUMENT_CLOSE,
            },
            CommandContinuationKind.EXIT_APPLICATION: {
                CommandId.APPLICATION_EXIT,
            },
        }
        if self.purpose not in command_ids:
            raise ValueError("document continuation purpose is invalid")
        if self.command_id not in command_ids[self.purpose]:
            raise ValueError("document continuation command_id is invalid")


class CommandRouter:
    __slots__ = (
        "_command_state",
        "_context_provider",
        "_continuation_registry",
        "_used_continuation_ids",
    )

    def __init__(
        self,
        *,
        command_state: CommandStateCoordinator,
        context_provider: CommandRouterContextProvider,
    ) -> None:
        if not isinstance(command_state, CommandStateCoordinator):
            raise TypeError("command_state must be a CommandStateCoordinator")
        _validate_context_provider(context_provider)
        self._command_state = command_state
        self._context_provider = context_provider
        self._continuation_registry: dict[str, _DocumentContinuationRecord] = {}
        self._used_continuation_ids: set[str] = set()

    def snapshot(self) -> CommandStateSnapshot:
        return self._fresh_projection().snapshot

    def dispatch(self, invocation: CommandInvocation) -> CommandResult:
        if not isinstance(invocation, CommandInvocation):
            raise TypeError("invocation must be a CommandInvocation")

        projection_a = self._fresh_projection()
        gate_a = _dispatch_invocation_gate(invocation, projection_a.snapshot)
        if gate_a.result is not None:
            return gate_a.result

        projection_b = self._fresh_projection()
        gate_b = _dispatch_invocation_gate(invocation, projection_b.snapshot)
        if gate_b.result is not None:
            return gate_b.result

        if gate_b.route.owner is _CommandRouteOwner.SHELL:
            return _shell_effect_result(
                invocation,
                projection_b,
                gate_b.route,
            )
        if gate_b.route.owner is _CommandRouteOwner.EDITING:
            return self._dispatch_editing(
                invocation,
                projection_b,
                gate_b.route,
            )
        if gate_b.route.owner is _CommandRouteOwner.PREVIEW:
            return self._dispatch_preview(
                invocation,
                projection_b,
                gate_b.route,
            )
        if gate_b.route.owner is _CommandRouteOwner.EXPORT:
            return self._dispatch_export(
                invocation,
                projection_b,
                gate_b.route,
            )
        if (
            gate_b.route.owner is _CommandRouteOwner.DOCUMENT
            and gate_b.route.target
            in {
                _CommandRouteTarget.DOCUMENT_SAVE,
                _CommandRouteTarget.DOCUMENT_SAVE_AS,
            }
        ):
            return self._dispatch_document_save(
                invocation,
                projection_b,
                gate_b.route,
            )
        if (
            gate_b.route.owner is _CommandRouteOwner.DOCUMENT
            and gate_b.route.target
            in {
                _CommandRouteTarget.DOCUMENT_NEW,
                _CommandRouteTarget.DOCUMENT_OPEN,
            }
        ):
            return self._dispatch_document_switch(
                invocation,
                projection_b,
                gate_b.route,
                project_name=gate_b.project_name,
            )
        if (
            gate_b.route.owner is _CommandRouteOwner.DOCUMENT
            and gate_b.route.target is _CommandRouteTarget.DOCUMENT_CLOSE
        ):
            return self._dispatch_document_close(invocation, projection_b)
        if (
            gate_b.route.owner is _CommandRouteOwner.DOCUMENT
            and gate_b.route.target is _CommandRouteTarget.APPLICATION_EXIT
        ):
            return self._dispatch_application_exit(invocation, projection_b)
        raise AssertionError(
            f"Command route {invocation.command_id.value} has no dispatch "
            "implementation"
        )

    def continue_pending(
        self,
        invocation: CommandInvocation,
    ) -> CommandResult:
        if not isinstance(invocation, CommandInvocation):
            raise TypeError("invocation must be a CommandInvocation")

        projection_a = self._fresh_projection()
        gate = _continuation_invocation_gate(invocation, projection_a.snapshot)
        if gate.result is not None:
            return gate.result

        continuation_id = invocation.continuation_id
        if continuation_id is None:
            raise AssertionError("continuation gate must require a token")
        record = self._continuation_registry.get(continuation_id)
        if not self._document_continuation_matches(
            invocation,
            projection_a,
            record,
        ):
            return _router_rejection(
                invocation,
                projection_a.snapshot,
                _COMMAND_CONTINUATION_INVALID_CODE,
                "Continuation token does not match a live document operation",
            )

        if record is None:
            raise AssertionError("document correlation requires a record")
        if record.purpose is CommandContinuationKind.DOCUMENT_SWITCH:
            return self._continue_document_switch(
                invocation,
                projection_a,
                record,
            )
        if record.purpose is CommandContinuationKind.CLOSE_PROJECT:
            return self._continue_close_project(
                invocation,
                projection_a,
                record,
            )
        if record.purpose is CommandContinuationKind.EXIT_APPLICATION:
            return self._continue_exit_application(
                invocation,
                projection_a,
                record,
            )
        raise AssertionError("document continuation purpose has no implementation")

    def _continue_document_switch(
        self,
        invocation: CommandInvocation,
        projection_a: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
    ) -> CommandResult:
        continuation_id = record.continuation_id
        try:
            owner_result = (
                projection_a.context.document_session.continue_document_switch()
            )
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            if (
                error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                and self._document_continuation_matches(
                    invocation,
                    projection_c,
                    record,
                )
            ):
                return self._continued_document_switch_pending_result(
                    invocation,
                    projection_c,
                    record,
                    error=error,
                )
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError(
                "DocumentSession document switch continuation must return "
                "DocumentState"
            )
        projection_c = self._fresh_projection()
        if owner_result != projection_c.document_state:
            raise RuntimeError(
                "DocumentSession document switch continuation result does not "
                "match the fresh projection"
            )
        if projection_c.document_state.status is DocumentStatus.OPENING:
            if not self._document_continuation_matches(
                invocation,
                projection_c,
                record,
            ):
                raise RuntimeError(
                    "DocumentSession document switch continuation returned "
                    "OPENING without matching correlation"
                )
            return self._continued_document_switch_pending_result(
                invocation,
                projection_c,
                record,
            )
        if projection_c.document_state.status is not DocumentStatus.READY:
            raise RuntimeError(
                "DocumentSession document switch continuation must project "
                "OPENING or READY"
            )
        if not self._document_terminal_correlation_matches(
            invocation, projection_a, record
        ):
            raise RuntimeError(
                "Document switch continuation correlation changed before "
                "terminal consumption"
            )
        del self._continuation_registry[continuation_id]
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            projection_c.snapshot,
        )

    def _continue_close_project(
        self,
        invocation: CommandInvocation,
        projection_a: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
    ) -> CommandResult:
        continuation_id = record.continuation_id
        try:
            owner_result = (
                projection_a.context.document_session.continue_close_project()
            )
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            if (
                error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                and self._document_continuation_matches(
                    invocation,
                    projection_c,
                    record,
                )
            ):
                return self._continued_close_project_pending_result(
                    invocation,
                    projection_c,
                    record,
                    error=error,
                )
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError(
                "DocumentSession Close Project continuation must return "
                "DocumentState"
            )
        projection_c = self._fresh_projection()
        if owner_result != projection_c.document_state:
            raise RuntimeError(
                "DocumentSession Close Project continuation result does not "
                "match the fresh projection"
            )
        if projection_c.document_state.status is DocumentStatus.CLOSING:
            if not self._document_continuation_matches(
                invocation,
                projection_c,
                record,
            ):
                raise RuntimeError(
                    "DocumentSession Close Project continuation returned "
                    "CLOSING without matching correlation"
                )
            return self._continued_close_project_pending_result(
                invocation,
                projection_c,
                record,
            )
        if projection_c.document_state.status is not DocumentStatus.NO_DOCUMENT:
            raise RuntimeError(
                "DocumentSession Close Project continuation must project "
                "CLOSING or NO_DOCUMENT"
            )
        if not self._document_terminal_correlation_matches(
            invocation, projection_a, record
        ):
            raise RuntimeError(
                "Close Project continuation correlation changed before "
                "terminal consumption"
            )
        del self._continuation_registry[continuation_id]
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            projection_c.snapshot,
        )

    def _continue_exit_application(
        self,
        invocation: CommandInvocation,
        projection_a: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
    ) -> CommandResult:
        continuation_id = record.continuation_id
        try:
            owner_result = (
                projection_a.context.document_session.continue_exit_application()
            )
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            if (
                error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                and self._document_continuation_matches(
                    invocation,
                    projection_c,
                    record,
                )
            ):
                return self._continued_exit_application_pending_result(
                    invocation,
                    projection_c,
                    record,
                    error=error,
                )
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError(
                "DocumentSession Application Exit continuation must return "
                "DocumentState"
            )
        projection_c = self._fresh_projection()
        if owner_result != projection_c.document_state:
            raise RuntimeError(
                "DocumentSession Application Exit continuation result does not "
                "match the fresh projection"
            )
        if projection_c.document_state.status is DocumentStatus.CLOSING:
            if not self._document_continuation_matches(
                invocation,
                projection_c,
                record,
            ):
                raise RuntimeError(
                    "DocumentSession Application Exit continuation returned "
                    "CLOSING without matching correlation"
                )
            return self._continued_exit_application_pending_result(
                invocation,
                projection_c,
                record,
            )
        if projection_c.document_state.status is not DocumentStatus.CLOSED:
            raise RuntimeError(
                "DocumentSession Application Exit continuation must project "
                "CLOSING or CLOSED"
            )
        if not self._document_terminal_correlation_matches(
            invocation, projection_a, record
        ):
            raise RuntimeError(
                "Application Exit continuation correlation changed before "
                "terminal consumption"
            )
        del self._continuation_registry[continuation_id]
        return CommandResult(
            CommandResultStatus.EFFECT_REQUIRED,
            invocation.command_id,
            projection_c.snapshot,
            effect=CommandShellEffect(
                CommandShellEffectKind.CLOSE_APPLICATION
            ),
        )

    def _document_continuation_matches(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        record: _DocumentContinuationRecord | None,
    ) -> bool:
        if not self._document_record_matches_invocation(
            invocation,
            record,
        ):
            return False
        if record is None:
            raise AssertionError("document correlation requires a record")
        expected_status = {
            CommandContinuationKind.DOCUMENT_SWITCH: DocumentStatus.OPENING,
            CommandContinuationKind.CLOSE_PROJECT: DocumentStatus.CLOSING,
            CommandContinuationKind.EXIT_APPLICATION: DocumentStatus.CLOSING,
        }.get(record.purpose)
        return (
            expected_status is not None
            and record.session_id == projection.snapshot.session_id
            and projection.document_state.status is expected_status
            and projection.document_state.operation_id == record.operation_id
        )

    def _document_record_matches_invocation(
        self,
        invocation: CommandInvocation,
        record: _DocumentContinuationRecord | None,
    ) -> bool:
        continuation_id = invocation.continuation_id
        return (
            continuation_id is not None
            and isinstance(record, _DocumentContinuationRecord)
            and self._continuation_registry.get(continuation_id) is record
            and record.continuation_id == continuation_id
            and record.command_id is invocation.command_id
            and record.purpose
            in {
                CommandContinuationKind.DOCUMENT_SWITCH,
                CommandContinuationKind.CLOSE_PROJECT,
                CommandContinuationKind.EXIT_APPLICATION,
            }
            and invocation.command_id in _CONTINUATION_COMMAND_IDS[record.purpose]
        )

    def _document_terminal_correlation_matches(
        self,
        invocation: CommandInvocation,
        projection_a: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
    ) -> bool:
        return (
            self._document_record_matches_invocation(invocation, record)
            and record.session_id == projection_a.snapshot.session_id
            and record.operation_id == projection_a.document_state.operation_id
        )

    def _continued_document_switch_pending_result(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
        *,
        error: DocumentSessionError | None = None,
    ) -> CommandResult:
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection.snapshot,
            error=None if error is None else _owner_error(error),
            continuation=CommandContinuation(
                CommandContinuationKind.DOCUMENT_SWITCH,
                invocation.command_id,
                projection.snapshot.session_id,
                record.continuation_id,
            ),
        )

    def _continued_close_project_pending_result(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
        *,
        error: DocumentSessionError | None = None,
    ) -> CommandResult:
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection.snapshot,
            error=None if error is None else _owner_error(error),
            continuation=CommandContinuation(
                CommandContinuationKind.CLOSE_PROJECT,
                invocation.command_id,
                projection.snapshot.session_id,
                record.continuation_id,
            ),
        )

    def _continued_exit_application_pending_result(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        record: _DocumentContinuationRecord,
        *,
        error: DocumentSessionError | None = None,
    ) -> CommandResult:
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection.snapshot,
            error=None if error is None else _owner_error(error),
            continuation=CommandContinuation(
                CommandContinuationKind.EXIT_APPLICATION,
                invocation.command_id,
                projection.snapshot.session_id,
                record.continuation_id,
            ),
        )

    def _dispatch_document_switch(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        route: _CommandRoute,
        *,
        project_name: str | None,
    ) -> CommandResult:
        document_session = projection.context.document_session
        document_state = projection.document_state
        payload = invocation.payload

        if payload is None:
            return _document_switch_target_dialog_result(invocation, projection, route)

        if isinstance(payload, SaveAsCommandPayload):
            if (
                not document_state.is_dirty
                or document_state.source_kind
                not in {
                    DocumentSourceKind.LEGACY,
                    DocumentSourceKind.RECOVERED,
                }
            ):
                return _payload_rejection(invocation, projection.snapshot)
            if payload.source_project_revision != document_state.project_revision:
                return _save_as_target_dialog_result(invocation, projection)
            request = SaveAsProjectRequest(
                payload.target,
                replace_existing=payload.replace_existing,
            )
            return self._save_document_for_reinvoke(
                invocation,
                lambda: document_session.save_project_as(request),
            )

        if route.target is _CommandRouteTarget.DOCUMENT_NEW:
            if not isinstance(payload, NewProjectCommandPayload):
                raise AssertionError("New gate must provide NewProjectCommandPayload")
        elif route.target is _CommandRouteTarget.DOCUMENT_OPEN:
            if not isinstance(payload, OpenProjectCommandPayload):
                raise AssertionError("Open gate must provide OpenProjectCommandPayload")
        else:
            raise AssertionError("document switch route target has no implementation")

        dirty_action = payload.dirty_action
        dirty_project_revision = payload.dirty_project_revision
        if not document_state.is_dirty:
            if dirty_action is not None or dirty_project_revision is not None:
                return _payload_rejection(invocation, projection.snapshot)
            discard_dirty = False
        else:
            if dirty_action is None or dirty_project_revision is None:
                return _document_dirty_dialog_result(invocation, projection)
            if dirty_project_revision != document_state.project_revision:
                return _document_dirty_dialog_result(invocation, projection)
            if dirty_action is DocumentDirtyAction.SAVE:
                if document_state.source_kind is DocumentSourceKind.CANONICAL:
                    return self._save_document_for_reinvoke(
                        invocation,
                        document_session.save_project,
                    )
                if document_state.source_kind in {
                    DocumentSourceKind.LEGACY,
                    DocumentSourceKind.RECOVERED,
                }:
                    return _save_as_target_dialog_result(invocation, projection)
                raise AssertionError("dirty document must have a source kind")
            if dirty_action is not DocumentDirtyAction.DISCARD:
                raise AssertionError("dirty action is not implemented")
            discard_dirty = True

        if route.target is _CommandRouteTarget.DOCUMENT_NEW:
            if project_name is None:
                raise AssertionError("New gate must provide normalized project_name")
            request = NewProjectRequest(
                payload.target,
                project_name,
                replace_existing=payload.replace_existing,
                discard_dirty=discard_dirty,
            )
            handler = lambda: document_session.new_project(request)
        else:
            request = OpenProjectRequest(
                payload.path,
                discard_dirty=discard_dirty,
            )
            handler = lambda: document_session.open_project(request)

        try:
            owner_result = handler()
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            if (
                error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                and projection_c.document_state.status is DocumentStatus.OPENING
            ):
                return self._document_switch_pending_result(
                    invocation,
                    projection_c,
                    error=error,
                )
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError("DocumentSession New/Open handlers must return DocumentState")
        projection_c = self._fresh_projection()
        if owner_result.status is DocumentStatus.OPENING:
            if projection_c.document_state.status is not DocumentStatus.OPENING:
                raise RuntimeError(
                    "DocumentSession returned OPENING without an OPENING projection"
                )
            return self._document_switch_pending_result(
                invocation,
                projection_c,
            )
        if projection_c.document_state.status is not DocumentStatus.READY:
            raise RuntimeError(
                "DocumentSession New/Open terminal result must project READY"
            )
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            projection_c.snapshot,
        )

    def _dispatch_document_close(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
    ) -> CommandResult:
        document_session = projection.context.document_session
        document_state = projection.document_state
        payload = invocation.payload

        if isinstance(payload, SaveAsCommandPayload):
            if (
                not document_state.is_dirty
                or document_state.source_kind
                not in {
                    DocumentSourceKind.LEGACY,
                    DocumentSourceKind.RECOVERED,
                }
            ):
                return _payload_rejection(invocation, projection.snapshot)
            if payload.source_project_revision != document_state.project_revision:
                return _save_as_target_dialog_result(invocation, projection)
            request = SaveAsProjectRequest(
                payload.target,
                replace_existing=payload.replace_existing,
            )
            return self._save_document_for_reinvoke(
                invocation,
                lambda: document_session.save_project_as(request),
            )

        if payload is None:
            if document_state.is_dirty:
                return _document_dirty_dialog_result(invocation, projection)
            discard_dirty = False
        else:
            if not isinstance(payload, CloseProjectCommandPayload):
                raise AssertionError(
                    "Close Project gate must provide CloseProjectCommandPayload"
                )
            if not document_state.is_dirty:
                return _payload_rejection(invocation, projection.snapshot)
            if payload.dirty_project_revision != document_state.project_revision:
                return _document_dirty_dialog_result(invocation, projection)
            if payload.dirty_action is DocumentDirtyAction.SAVE:
                if document_state.source_kind is DocumentSourceKind.CANONICAL:
                    return self._save_document_for_reinvoke(
                        invocation,
                        document_session.save_project,
                    )
                if document_state.source_kind in {
                    DocumentSourceKind.LEGACY,
                    DocumentSourceKind.RECOVERED,
                }:
                    return _save_as_target_dialog_result(invocation, projection)
                raise AssertionError("dirty document must have a source kind")
            if payload.dirty_action is not DocumentDirtyAction.DISCARD:
                raise AssertionError("dirty action is not implemented")
            discard_dirty = True

        request = CloseProjectRequest(discard_dirty=discard_dirty)
        try:
            owner_result = document_session.close_project(request)
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            if (
                error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                and projection_c.document_state.status is DocumentStatus.CLOSING
            ):
                return self._close_project_pending_result(
                    invocation,
                    projection_c,
                    error=error,
                )
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError(
                "DocumentSession Close Project handler must return DocumentState"
            )
        projection_c = self._fresh_projection()
        if owner_result != projection_c.document_state:
            raise RuntimeError(
                "DocumentSession Close Project result does not match the fresh "
                "projection"
            )
        if projection_c.document_state.status is DocumentStatus.CLOSING:
            return self._close_project_pending_result(invocation, projection_c)
        if projection_c.document_state.status is not DocumentStatus.NO_DOCUMENT:
            raise RuntimeError(
                "DocumentSession Close Project handler must project CLOSING or "
                "NO_DOCUMENT"
            )
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            projection_c.snapshot,
        )

    def _save_document_for_reinvoke(
        self,
        invocation: CommandInvocation,
        handler: Callable[[], DocumentState],
    ) -> CommandResult:
        try:
            owner_result = handler()
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            return _owner_error_result(invocation, projection_c.snapshot, error)
        if not isinstance(owner_result, DocumentState):
            raise TypeError("DocumentSession Save handlers must return DocumentState")
        projection_c = self._fresh_projection()
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection_c.snapshot,
            continuation=CommandContinuation(
                CommandContinuationKind.REINVOKE_COMMAND,
                invocation.command_id,
                projection_c.snapshot.session_id,
            ),
        )

    def _dispatch_application_exit(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
    ) -> CommandResult:
        document_session = projection.context.document_session
        document_state = projection.document_state
        payload = invocation.payload

        if isinstance(payload, SaveAsCommandPayload):
            if (
                not document_state.is_dirty
                or document_state.source_kind
                not in {
                    DocumentSourceKind.LEGACY,
                    DocumentSourceKind.RECOVERED,
                }
            ):
                return _payload_rejection(invocation, projection.snapshot)
            if payload.source_project_revision != document_state.project_revision:
                return _save_as_target_dialog_result(invocation, projection)
            request = SaveAsProjectRequest(
                payload.target,
                replace_existing=payload.replace_existing,
            )
            return self._save_document_for_reinvoke(
                invocation,
                lambda: document_session.save_project_as(request),
            )

        if payload is not None and not isinstance(
            payload,
            ExitApplicationCommandPayload,
        ):
            raise AssertionError(
                "Application Exit gate must provide ExitApplicationCommandPayload"
            )

        active_export_action = (
            None if payload is None else payload.active_export_action
        )
        active_export_job_id = (
            None if payload is None else payload.active_export_job_id
        )
        fresh_export_job_id = (
            None if projection.export is None else projection.export.active_job_id
        )
        if fresh_export_job_id is not None and (
            active_export_action is None
            or active_export_job_id != fresh_export_job_id
        ):
            return _exit_export_dialog_result(
                invocation,
                projection,
                export_job_id=fresh_export_job_id,
            )

        dirty_action = None if payload is None else payload.dirty_action
        dirty_project_revision = (
            None if payload is None else payload.dirty_project_revision
        )
        if not document_state.is_dirty:
            if dirty_action is not None or dirty_project_revision is not None:
                return _payload_rejection(invocation, projection.snapshot)
            discard_dirty = False
        else:
            if dirty_action is None or dirty_project_revision is None:
                return _document_dirty_dialog_result(invocation, projection)
            if dirty_project_revision != document_state.project_revision:
                return _document_dirty_dialog_result(invocation, projection)
            if dirty_action is DocumentDirtyAction.SAVE:
                if document_state.source_kind is DocumentSourceKind.CANONICAL:
                    return self._save_document_for_reinvoke(
                        invocation,
                        document_session.save_project,
                    )
                if document_state.source_kind in {
                    DocumentSourceKind.LEGACY,
                    DocumentSourceKind.RECOVERED,
                }:
                    return _save_as_target_dialog_result(invocation, projection)
                raise AssertionError("dirty document must have a source kind")
            if dirty_action is not DocumentDirtyAction.DISCARD:
                raise AssertionError("dirty action is not implemented")
            discard_dirty = True

        request = ExitApplicationRequest(
            discard_dirty=discard_dirty,
            active_export_action=active_export_action,
        )
        try:
            owner_result = document_session.exit_application(request)
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            if (
                error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                and projection_c.document_state.status is DocumentStatus.CLOSING
            ):
                return self._exit_application_pending_result(
                    invocation,
                    projection_c,
                    error=error,
                )
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError(
                "DocumentSession Application Exit handler must return DocumentState"
            )
        projection_c = self._fresh_projection()
        if owner_result != projection_c.document_state:
            raise RuntimeError(
                "DocumentSession Application Exit result does not match the fresh "
                "projection"
            )
        if projection_c.document_state.status is DocumentStatus.CLOSING:
            return self._exit_application_pending_result(invocation, projection_c)
        if projection_c.document_state.status is not DocumentStatus.CLOSED:
            raise RuntimeError(
                "DocumentSession Application Exit handler must project CLOSING or "
                "CLOSED"
            )
        return CommandResult(
            CommandResultStatus.EFFECT_REQUIRED,
            invocation.command_id,
            projection_c.snapshot,
            effect=CommandShellEffect(CommandShellEffectKind.CLOSE_APPLICATION),
        )

    def _document_switch_pending_result(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        *,
        error: DocumentSessionError | None = None,
    ) -> CommandResult:
        continuation_id = self._install_document_switch_continuation(
            invocation.command_id,
            projection,
        )
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection.snapshot,
            error=None if error is None else _owner_error(error),
            continuation=CommandContinuation(
                CommandContinuationKind.DOCUMENT_SWITCH,
                invocation.command_id,
                projection.snapshot.session_id,
                continuation_id,
            ),
        )

    def _install_document_switch_continuation(
        self,
        command_id: CommandId,
        projection: _FreshCommandProjection,
    ) -> str:
        return self._install_document_continuation(
            command_id,
            projection,
            purpose=CommandContinuationKind.DOCUMENT_SWITCH,
        )

    def _close_project_pending_result(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        *,
        error: DocumentSessionError | None = None,
    ) -> CommandResult:
        continuation_id = self._install_close_project_continuation(
            projection,
        )
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection.snapshot,
            error=None if error is None else _owner_error(error),
            continuation=CommandContinuation(
                CommandContinuationKind.CLOSE_PROJECT,
                invocation.command_id,
                projection.snapshot.session_id,
                continuation_id,
            ),
        )

    def _install_close_project_continuation(
        self,
        projection: _FreshCommandProjection,
    ) -> str:
        return self._install_document_continuation(
            CommandId.DOCUMENT_CLOSE,
            projection,
            purpose=CommandContinuationKind.CLOSE_PROJECT,
        )

    def _exit_application_pending_result(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        *,
        error: DocumentSessionError | None = None,
    ) -> CommandResult:
        if projection.snapshot.session_id != invocation.session_id:
            raise RuntimeError(
                "Application Exit session identity changed before continuation "
                "installation"
            )
        continuation_id = self._install_exit_application_continuation(projection)
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection.snapshot,
            error=None if error is None else _owner_error(error),
            continuation=CommandContinuation(
                CommandContinuationKind.EXIT_APPLICATION,
                invocation.command_id,
                projection.snapshot.session_id,
                continuation_id,
            ),
        )

    def _install_exit_application_continuation(
        self,
        projection: _FreshCommandProjection,
    ) -> str:
        return self._install_document_continuation(
            CommandId.APPLICATION_EXIT,
            projection,
            purpose=CommandContinuationKind.EXIT_APPLICATION,
        )

    def _install_document_continuation(
        self,
        command_id: CommandId,
        projection: _FreshCommandProjection,
        *,
        purpose: CommandContinuationKind,
    ) -> str:
        required_status = {
            CommandContinuationKind.DOCUMENT_SWITCH: DocumentStatus.OPENING,
            CommandContinuationKind.CLOSE_PROJECT: DocumentStatus.CLOSING,
            CommandContinuationKind.EXIT_APPLICATION: DocumentStatus.CLOSING,
        }.get(purpose)
        if required_status is None:
            raise ValueError("document continuation purpose is not routable")
        document_state = projection.document_state
        if document_state.status is not required_status:
            raise RuntimeError(
                "Document continuation requires its pending lifecycle projection"
            )
        operation_id = document_state.operation_id
        if operation_id is None:
            raise RuntimeError(
                "Document continuation requires an operation identity"
            )

        for record in self._continuation_registry.values():
            if record.operation_id != operation_id:
                continue
            if (
                record.command_id is not command_id
                or record.session_id != projection.snapshot.session_id
                or record.purpose is not purpose
            ):
                raise RuntimeError(
                    "Document operation already has conflicting correlation"
                )
            return record.continuation_id

        continuation_id = uuid4().hex
        while continuation_id in self._used_continuation_ids:
            continuation_id = uuid4().hex
        record = _DocumentContinuationRecord(
            continuation_id=continuation_id,
            command_id=command_id,
            session_id=projection.snapshot.session_id,
            operation_id=operation_id,
            purpose=purpose,
        )
        self._continuation_registry[continuation_id] = record
        self._used_continuation_ids.add(continuation_id)
        return continuation_id

    def _dispatch_document_save(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        route: _CommandRoute,
    ) -> CommandResult:
        document_session = projection.context.document_session
        document_state = projection.document_state
        payload = invocation.payload

        if route.target is _CommandRouteTarget.DOCUMENT_SAVE:
            if document_state.source_kind is DocumentSourceKind.CANONICAL:
                if payload is not None:
                    return _payload_rejection(invocation, projection.snapshot)
                handler = document_session.save_project
            elif document_state.source_kind in {
                DocumentSourceKind.LEGACY,
                DocumentSourceKind.RECOVERED,
            }:
                if payload is None:
                    return _save_as_target_dialog_result(invocation, projection)
                if not isinstance(payload, SaveAsCommandPayload):
                    raise AssertionError(
                        "legacy Save gate must provide SaveAsCommandPayload"
                    )
                if (
                    payload.source_project_revision
                    != document_state.project_revision
                ):
                    return _save_as_target_dialog_result(invocation, projection)
                request = SaveAsProjectRequest(
                    payload.target,
                    replace_existing=payload.replace_existing,
                )
                handler = lambda: document_session.save_project_as(request)
            else:
                raise AssertionError(
                    "enabled Save route must have a document source kind"
                )
        elif route.target is _CommandRouteTarget.DOCUMENT_SAVE_AS:
            if payload is None:
                return _save_as_target_dialog_result(invocation, projection)
            if not isinstance(payload, SaveAsCommandPayload):
                raise AssertionError(
                    "Save As gate must provide SaveAsCommandPayload"
                )
            if payload.source_project_revision != document_state.project_revision:
                return _save_as_target_dialog_result(invocation, projection)
            request = SaveAsProjectRequest(
                payload.target,
                replace_existing=payload.replace_existing,
            )
            handler = lambda: document_session.save_project_as(request)
        else:
            raise AssertionError("document save route target has no implementation")

        try:
            owner_result = handler()
        except DocumentSessionError as error:
            projection_c = self._fresh_projection()
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, DocumentState):
            raise TypeError(
                "DocumentSession Save handlers must return DocumentState"
            )
        projection_c = self._fresh_projection()
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            projection_c.snapshot,
        )

    def _dispatch_editing(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        route: _CommandRoute,
    ) -> CommandResult:
        editing = projection.context.timeline_editing
        if (
            editing is None
            or projection.project is None
            or projection.editing_session is None
            or projection.document_state.timeline_id is None
        ):
            return _router_rejection(
                invocation,
                projection.snapshot,
                _COMMAND_OWNER_UNAVAILABLE_CODE,
                "Editing owner is not available in the current lifecycle",
            )

        intent: DeleteClipIntent | SplitClipIntent | None = None
        if route.target in {
            _CommandRouteTarget.EDIT_DELETE,
            _CommandRouteTarget.EDIT_SPLIT,
        }:
            selected_member_id = (
                projection.context.interaction.selection.selected_clip_id
            )
            if selected_member_id is None:
                return _no_selection_rejection(invocation, projection.snapshot)
            timeline = projection.project.get_timeline(
                projection.document_state.timeline_id
            )
            try:
                item = timeline.get_item(selected_member_id)
            except CoreError as error:
                if error.code is ErrorCode.ENTITY_NOT_FOUND:
                    return _no_selection_rejection(invocation, projection.snapshot)
                raise
            if not isinstance(item, (MediaClip, TextClip)):
                return _no_selection_rejection(invocation, projection.snapshot)
            try:
                timeline.find_av_clip_link_for_clip(selected_member_id)
            except CoreError as error:
                if error.code is ErrorCode.ENTITY_NOT_FOUND:
                    return _no_selection_rejection(invocation, projection.snapshot)
                raise

            if route.target is _CommandRouteTarget.EDIT_DELETE:
                intent = DeleteClipIntent(selected_member_id)
            else:
                preview = projection.preview
                if preview is None:
                    return _no_selection_rejection(invocation, projection.snapshot)
                at = preview.video_time
                if not (
                    item.timeline_range.start < at < item.timeline_range.end
                ):
                    return _no_selection_rejection(invocation, projection.snapshot)
                intent = SplitClipIntent(selected_member_id, at)

        try:
            if route.target is _CommandRouteTarget.EDIT_UNDO:
                owner_result = editing.undo()
            elif route.target is _CommandRouteTarget.EDIT_REDO:
                owner_result = editing.redo()
            elif route.target is _CommandRouteTarget.EDIT_DELETE:
                if not isinstance(intent, DeleteClipIntent):
                    raise AssertionError("delete route must provide DeleteClipIntent")
                owner_result = editing.apply_delete_intent(intent)
            elif route.target is _CommandRouteTarget.EDIT_SPLIT:
                if not isinstance(intent, SplitClipIntent):
                    raise AssertionError("split route must provide SplitClipIntent")
                owner_result = editing.apply_split_intent(intent)
            else:
                raise AssertionError("editing route target has no handler implementation")
        except (CoreError, EditingError) as error:
            projection_c = self._fresh_projection()
            return _owner_error_result(invocation, projection_c.snapshot, error)

        if not isinstance(owner_result, TimelineEditResult):
            raise TypeError(
                "TimelineEditCoordinator editing handlers must return "
                "TimelineEditResult"
            )
        if owner_result.accepted:
            if owner_result.error is not None:
                raise TypeError(
                    "accepted TimelineEditResult cannot include an error"
                )
            projection_c = self._fresh_projection()
            return CommandResult(
                CommandResultStatus.EXECUTED,
                invocation.command_id,
                projection_c.snapshot,
            )
        if not isinstance(owner_result.error, (CoreError, EditingError)):
            raise TypeError(
                "rejected TimelineEditResult must include CoreError or EditingError"
            )
        projection_c = self._fresh_projection()
        return _owner_error_result(
            invocation,
            projection_c.snapshot,
            owner_result.error,
        )

    def _dispatch_preview(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        route: _CommandRoute,
    ) -> CommandResult:
        preview = projection.context.preview
        observation = projection.preview
        if preview is None or observation is None:
            return _router_rejection(
                invocation,
                projection.snapshot,
                _COMMAND_OWNER_UNAVAILABLE_CODE,
                "Preview owner is not available in the current lifecycle",
            )

        if route.target is _CommandRouteTarget.PLAYBACK_TOGGLE:
            owner_result = (
                preview.pause()
                if observation.requested_playing
                else preview.play()
            )
        elif route.target is _CommandRouteTarget.PLAYBACK_BEGIN:
            owner_result = preview.seek(Time.zero())
        elif route.target is _CommandRouteTarget.PLAYBACK_RETRY:
            owner_result = preview.retry()
        else:
            raise AssertionError("preview route target has no handler implementation")

        if not isinstance(owner_result, AVPreviewState):
            raise TypeError(
                "AVPreviewCoordinator preview handlers must return AVPreviewState"
            )
        if owner_result.playback_status is PlaybackStatus.ERROR:
            if not isinstance(owner_result.error, PlaybackError):
                raise TypeError(
                    "ERROR AVPreviewState must include a PlaybackError"
                )
            projection_c = self._fresh_projection()
            return _owner_error_result(
                invocation,
                projection_c.snapshot,
                owner_result.error,
            )
        if owner_result.error is not None:
            raise TypeError(
                "non-ERROR AVPreviewState cannot include a PlaybackError"
            )
        projection_c = self._fresh_projection()
        return CommandResult(
            CommandResultStatus.EXECUTED,
            invocation.command_id,
            projection_c.snapshot,
        )

    def _dispatch_export(
        self,
        invocation: CommandInvocation,
        projection: _FreshCommandProjection,
        route: _CommandRoute,
    ) -> CommandResult:
        export = projection.context.export
        observation = projection.export
        if export is None or observation is None:
            return _router_rejection(
                invocation,
                projection.snapshot,
                _COMMAND_OWNER_UNAVAILABLE_CODE,
                "Export owner is not available in the current lifecycle",
            )

        if route.target is _CommandRouteTarget.EXPORT_OPEN_OUTPUT:
            if observation.output_path is None:
                return _router_rejection(
                    invocation,
                    projection.snapshot,
                    _COMMAND_OWNER_UNAVAILABLE_CODE,
                    "Export output is not available in the current lifecycle",
                )
            output_path = _absolute_path(
                observation.output_path,
                "export observation output_path",
            )
            return CommandResult(
                CommandResultStatus.EFFECT_REQUIRED,
                invocation.command_id,
                projection.snapshot,
                effect=CommandShellEffect(
                    CommandShellEffectKind.OPEN_OUTPUT,
                    output_path=output_path,
                ),
            )

        if route.target is _CommandRouteTarget.EXPORT_START:
            payload = invocation.payload
            if payload is None:
                return CommandResult(
                    CommandResultStatus.DIALOG_REQUIRED,
                    invocation.command_id,
                    projection.snapshot,
                    dialog=CommandDialogRequest(
                        CommandDialogKind.EXPORT_TARGET,
                        invocation.command_id,
                    ),
                )
            if not isinstance(payload, ExportStartCommandPayload):
                raise AssertionError(
                    "export start gate must provide its typed payload"
                )
            owner_result = export.start(
                target=payload.target,
                replace_existing=payload.replace_existing,
            )
        elif route.target is _CommandRouteTarget.EXPORT_CANCEL:
            owner_result = export.cancel()
        elif route.target is _CommandRouteTarget.EXPORT_RETRY:
            owner_result = export.retry()
        else:
            raise AssertionError("export route target has no handler implementation")

        if owner_result is not None and not isinstance(
            owner_result,
            CommandOwnerError,
        ):
            raise TypeError(
                "CommandExportPort mutation handlers must return "
                "CommandOwnerError or None"
            )
        if owner_result is not None and owner_result.owner != "export":
            raise TypeError(
                "CommandExportPort mutation errors must use the export owner"
            )

        projection_c = self._fresh_projection()
        if owner_result is not None:
            return CommandResult(
                CommandResultStatus.OWNER_ERROR,
                invocation.command_id,
                projection_c.snapshot,
                error=owner_result,
            )
        return CommandResult(
            CommandResultStatus.PENDING,
            invocation.command_id,
            projection_c.snapshot,
            continuation=CommandContinuation(
                CommandContinuationKind.EXPORT_JOB,
                invocation.command_id,
                projection_c.snapshot.session_id,
            ),
        )

    def _fresh_projection(self) -> _FreshCommandProjection:
        context = self._context_provider.resolve()
        if not isinstance(context, CommandRouteContext):
            raise TypeError("context_provider.resolve() must return CommandRouteContext")

        document_session = context.document_session
        document_state = document_session.state
        project = document_session.current_project
        editing_session = document_session.timeline_edit_session
        _validate_fresh_owner_identity(
            context=context,
            document_state=document_state,
            project=project,
            editing_session=editing_session,
        )
        preview = _observe_preview(context.preview)
        export = _observe_export(context.export)
        snapshot = self._command_state.project(
            document_state=document_state,
            project=project,
            editing_session=editing_session,
            interaction=context.interaction,
            preview=preview,
            export=export,
        )
        return _FreshCommandProjection(
            context=context,
            document_state=document_state,
            project=project,
            editing_session=editing_session,
            preview=preview,
            export=export,
            snapshot=snapshot,
        )


class _CommandRouteOwner(str, Enum):
    DOCUMENT = "document"
    EDITING = "editing"
    PREVIEW = "preview"
    EXPORT = "export"
    SHELL = "shell"


class _CommandRouteTarget(str, Enum):
    DOCUMENT_NEW = "document_new"
    DOCUMENT_OPEN = "document_open"
    DOCUMENT_CLOSE = "document_close"
    DOCUMENT_SAVE = "document_save"
    DOCUMENT_SAVE_AS = "document_save_as"
    APPLICATION_EXIT = "application_exit"
    EDIT_UNDO = "edit_undo"
    EDIT_REDO = "edit_redo"
    EDIT_SPLIT = "edit_split"
    EDIT_DELETE = "edit_delete"
    VIEW_MEDIA_PANEL = "view_media_panel"
    VIEW_THEME_LIGHT = "view_theme_light"
    VIEW_THEME_DARK = "view_theme_dark"
    PLAYBACK_TOGGLE = "playback_toggle"
    PLAYBACK_BEGIN = "playback_begin"
    PLAYBACK_RETRY = "playback_retry"
    EXPORT_OPEN_PANEL = "export_open_panel"
    EXPORT_START = "export_start"
    EXPORT_CANCEL = "export_cancel"
    EXPORT_RETRY = "export_retry"
    EXPORT_OPEN_OUTPUT = "export_open_output"
    HELP_ABOUT = "help_about"


@dataclass(frozen=True, slots=True)
class _CommandRoute:
    command_id: CommandId
    visible: bool
    owner: _CommandRouteOwner | None
    target: _CommandRouteTarget | None
    effect_kind: CommandShellEffectKind | None = None
    payload_types: tuple[type[object], ...] = ()


_COMMAND_ROUTES = (
    _CommandRoute(
        CommandId.DOCUMENT_NEW,
        True,
        _CommandRouteOwner.DOCUMENT,
        _CommandRouteTarget.DOCUMENT_NEW,
        payload_types=(
            NewProjectCommandPayload,
            SaveAsCommandPayload,
            CommandDialogCancelledPayload,
        ),
    ),
    _CommandRoute(
        CommandId.DOCUMENT_OPEN,
        True,
        _CommandRouteOwner.DOCUMENT,
        _CommandRouteTarget.DOCUMENT_OPEN,
        payload_types=(
            OpenProjectCommandPayload,
            SaveAsCommandPayload,
            CommandDialogCancelledPayload,
        ),
    ),
    _CommandRoute(CommandId.DOCUMENT_OPEN_RECENT, False, None, None),
    _CommandRoute(
        CommandId.DOCUMENT_CLOSE,
        True,
        _CommandRouteOwner.DOCUMENT,
        _CommandRouteTarget.DOCUMENT_CLOSE,
        payload_types=(
            CloseProjectCommandPayload,
            SaveAsCommandPayload,
            CommandDialogCancelledPayload,
        ),
    ),
    _CommandRoute(
        CommandId.DOCUMENT_SAVE,
        True,
        _CommandRouteOwner.DOCUMENT,
        _CommandRouteTarget.DOCUMENT_SAVE,
        payload_types=(SaveAsCommandPayload, CommandDialogCancelledPayload),
    ),
    _CommandRoute(
        CommandId.DOCUMENT_SAVE_AS,
        True,
        _CommandRouteOwner.DOCUMENT,
        _CommandRouteTarget.DOCUMENT_SAVE_AS,
        payload_types=(SaveAsCommandPayload, CommandDialogCancelledPayload),
    ),
    _CommandRoute(
        CommandId.APPLICATION_EXIT,
        True,
        _CommandRouteOwner.DOCUMENT,
        _CommandRouteTarget.APPLICATION_EXIT,
        CommandShellEffectKind.CLOSE_APPLICATION,
        (
            ExitApplicationCommandPayload,
            SaveAsCommandPayload,
            CommandDialogCancelledPayload,
        ),
    ),
    _CommandRoute(
        CommandId.EDIT_UNDO,
        True,
        _CommandRouteOwner.EDITING,
        _CommandRouteTarget.EDIT_UNDO,
    ),
    _CommandRoute(
        CommandId.EDIT_REDO,
        True,
        _CommandRouteOwner.EDITING,
        _CommandRouteTarget.EDIT_REDO,
    ),
    _CommandRoute(
        CommandId.EDIT_SPLIT,
        True,
        _CommandRouteOwner.EDITING,
        _CommandRouteTarget.EDIT_SPLIT,
    ),
    _CommandRoute(
        CommandId.EDIT_DELETE,
        True,
        _CommandRouteOwner.EDITING,
        _CommandRouteTarget.EDIT_DELETE,
    ),
    _CommandRoute(
        CommandId.VIEW_MEDIA_PANEL,
        True,
        _CommandRouteOwner.SHELL,
        _CommandRouteTarget.VIEW_MEDIA_PANEL,
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
    ),
    _CommandRoute(CommandId.VIEW_TIMELINE_ZOOM_IN, False, None, None),
    _CommandRoute(CommandId.VIEW_TIMELINE_ZOOM_OUT, False, None, None),
    _CommandRoute(CommandId.VIEW_TIMELINE_ZOOM_RESET, False, None, None),
    _CommandRoute(
        CommandId.VIEW_THEME_LIGHT,
        True,
        _CommandRouteOwner.SHELL,
        _CommandRouteTarget.VIEW_THEME_LIGHT,
        CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
    ),
    _CommandRoute(
        CommandId.VIEW_THEME_DARK,
        True,
        _CommandRouteOwner.SHELL,
        _CommandRouteTarget.VIEW_THEME_DARK,
        CommandShellEffectKind.ACTIVATE_DARK_THEME,
    ),
    _CommandRoute(
        CommandId.PLAYBACK_TOGGLE,
        True,
        _CommandRouteOwner.PREVIEW,
        _CommandRouteTarget.PLAYBACK_TOGGLE,
    ),
    _CommandRoute(
        CommandId.PLAYBACK_BEGIN,
        True,
        _CommandRouteOwner.PREVIEW,
        _CommandRouteTarget.PLAYBACK_BEGIN,
    ),
    _CommandRoute(CommandId.PLAYBACK_PREVIOUS_FRAME, False, None, None),
    _CommandRoute(CommandId.PLAYBACK_NEXT_FRAME, False, None, None),
    _CommandRoute(
        CommandId.PLAYBACK_RETRY,
        True,
        _CommandRouteOwner.PREVIEW,
        _CommandRouteTarget.PLAYBACK_RETRY,
    ),
    _CommandRoute(
        CommandId.EXPORT_OPEN_PANEL,
        True,
        _CommandRouteOwner.SHELL,
        _CommandRouteTarget.EXPORT_OPEN_PANEL,
        CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
    ),
    _CommandRoute(
        CommandId.EXPORT_START,
        True,
        _CommandRouteOwner.EXPORT,
        _CommandRouteTarget.EXPORT_START,
        payload_types=(
            ExportStartCommandPayload,
            CommandDialogCancelledPayload,
        ),
    ),
    _CommandRoute(
        CommandId.EXPORT_CANCEL,
        True,
        _CommandRouteOwner.EXPORT,
        _CommandRouteTarget.EXPORT_CANCEL,
    ),
    _CommandRoute(
        CommandId.EXPORT_RETRY,
        True,
        _CommandRouteOwner.EXPORT,
        _CommandRouteTarget.EXPORT_RETRY,
    ),
    _CommandRoute(
        CommandId.EXPORT_OPEN_OUTPUT,
        True,
        _CommandRouteOwner.EXPORT,
        _CommandRouteTarget.EXPORT_OPEN_OUTPUT,
        CommandShellEffectKind.OPEN_OUTPUT,
    ),
    _CommandRoute(
        CommandId.HELP_ABOUT,
        True,
        _CommandRouteOwner.SHELL,
        _CommandRouteTarget.HELP_ABOUT,
        CommandShellEffectKind.SHOW_ABOUT,
    ),
)
_COMMAND_IDS = tuple(CommandId)

_ROUTER_OWNER = "router"
_COMMAND_STATE_STALE_CODE = "command_state_stale"
_COMMAND_CONTINUATION_INVALID_CODE = "command_continuation_invalid"
_COMMAND_PAYLOAD_INVALID_CODE = "command_payload_invalid"
_COMMAND_OWNER_UNAVAILABLE_CODE = "command_owner_unavailable"
_NO_SELECTION_CODE = "no_selection"


@dataclass(frozen=True, slots=True)
class _CommandGateOutcome:
    route: _CommandRoute
    result: CommandResult | None = None
    project_name: str | None = None

    @property
    def passed(self) -> bool:
        return self.result is None


def _route_for(command_id: CommandId) -> _CommandRoute:
    return _COMMAND_ROUTES[_COMMAND_IDS.index(command_id)]


def _shell_effect_result(
    invocation: CommandInvocation,
    projection: _FreshCommandProjection,
    route: _CommandRoute,
) -> CommandResult:
    if route.owner is not _CommandRouteOwner.SHELL or route.effect_kind is None:
        raise AssertionError("route must be a pure shell effect route")

    target_visible: bool | None = None
    if route.target is _CommandRouteTarget.VIEW_MEDIA_PANEL:
        target_visible = not projection.context.interaction.media_panel_visible
    elif route.target is _CommandRouteTarget.EXPORT_OPEN_PANEL:
        target_visible = not projection.context.interaction.export_panel_visible
    elif route.target not in {
        _CommandRouteTarget.VIEW_THEME_LIGHT,
        _CommandRouteTarget.VIEW_THEME_DARK,
        _CommandRouteTarget.HELP_ABOUT,
    }:
        raise AssertionError("shell route target has no effect implementation")

    effect = CommandShellEffect(
        route.effect_kind,
        target_visible=target_visible,
    )
    return CommandResult(
        CommandResultStatus.EFFECT_REQUIRED,
        invocation.command_id,
        projection.snapshot,
        effect=effect,
    )


def _save_as_target_dialog_result(
    invocation: CommandInvocation,
    projection: _FreshCommandProjection,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        invocation.command_id,
        projection.snapshot,
        dialog=CommandDialogRequest(
            CommandDialogKind.SAVE_AS_TARGET,
            invocation.command_id,
            document_project_revision=projection.document_state.project_revision,
        ),
    )


def _document_switch_target_dialog_result(
    invocation: CommandInvocation,
    projection: _FreshCommandProjection,
    route: _CommandRoute,
) -> CommandResult:
    if route.target is _CommandRouteTarget.DOCUMENT_NEW:
        dialog_kind = CommandDialogKind.NEW_PROJECT_TARGET
    elif route.target is _CommandRouteTarget.DOCUMENT_OPEN:
        dialog_kind = CommandDialogKind.OPEN_PROJECT_PATH
    else:
        raise AssertionError("document switch target dialog route is invalid")
    return CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        invocation.command_id,
        projection.snapshot,
        dialog=CommandDialogRequest(dialog_kind, invocation.command_id),
    )


def _document_dirty_dialog_result(
    invocation: CommandInvocation,
    projection: _FreshCommandProjection,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        invocation.command_id,
        projection.snapshot,
        dialog=CommandDialogRequest(
            CommandDialogKind.DOCUMENT_DIRTY,
            invocation.command_id,
            document_project_revision=projection.document_state.project_revision,
        ),
    )


def _exit_export_dialog_result(
    invocation: CommandInvocation,
    projection: _FreshCommandProjection,
    *,
    export_job_id: str,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        invocation.command_id,
        projection.snapshot,
        dialog=CommandDialogRequest(
            CommandDialogKind.EXIT_EXPORT,
            invocation.command_id,
            export_job_id=export_job_id,
        ),
    )


def _dispatch_invocation_gate(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
) -> _CommandGateOutcome:
    route = _route_for(invocation.command_id)
    stale = _stale_result(invocation, snapshot)
    if stale is not None:
        return _CommandGateOutcome(route, stale)
    if invocation.continuation_id is not None:
        return _CommandGateOutcome(
            route,
            _router_rejection(
                invocation,
                snapshot,
                _COMMAND_CONTINUATION_INVALID_CODE,
                "Normal dispatch does not accept a continuation token",
            ),
        )
    if isinstance(invocation.payload, CommandDialogCancelledPayload) and (
        invocation.command_id
        in _DIALOG_COMMAND_IDS[invocation.payload.dialog_kind]
    ):
        return _CommandGateOutcome(
            route,
            _dialog_cancelled_result(invocation, snapshot),
        )

    state = snapshot.state_for(invocation.command_id)
    if not state.visible or not state.enabled:
        if state.reason_code is None:
            raise AssertionError("disabled command state must provide a reason")
        return _CommandGateOutcome(
            route,
            _router_rejection(
                invocation,
                snapshot,
                state.reason_code.value,
                "Command is not available in the current state",
            ),
        )
    if isinstance(invocation.payload, CommandDialogCancelledPayload):
        return _CommandGateOutcome(
            route,
            _payload_rejection(invocation, snapshot),
        )
    if invocation.payload is not None and not isinstance(
        invocation.payload,
        route.payload_types,
    ):
        return _CommandGateOutcome(
            route,
            _payload_rejection(invocation, snapshot),
        )

    project_name: str | None = None
    if isinstance(invocation.payload, NewProjectCommandPayload):
        project_name = _normalize_project_name(invocation.payload.target)
        if project_name is None:
            return _CommandGateOutcome(
                route,
                _payload_rejection(invocation, snapshot),
            )
    return _CommandGateOutcome(route, project_name=project_name)


def _continuation_invocation_gate(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
) -> _CommandGateOutcome:
    route = _route_for(invocation.command_id)
    stale = _stale_result(invocation, snapshot)
    if stale is not None:
        return _CommandGateOutcome(route, stale)
    if invocation.continuation_id is None:
        return _CommandGateOutcome(
            route,
            _router_rejection(
                invocation,
                snapshot,
                _COMMAND_CONTINUATION_INVALID_CODE,
                "Continuation dispatch requires a continuation token",
            ),
        )
    if invocation.payload is not None:
        return _CommandGateOutcome(
            route,
            _payload_rejection(invocation, snapshot),
        )
    return _CommandGateOutcome(route)


def _normalize_project_name(target: Path) -> str | None:
    basename = target.name
    suffix = ".movix"
    if basename.casefold().endswith(suffix):
        basename = basename[: -len(suffix)]
    return basename or None


def _stale_result(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
) -> CommandResult | None:
    if (
        invocation.session_id == snapshot.session_id
        and invocation.command_revision == snapshot.command_revision
    ):
        return None
    return _router_error_result(
        CommandResultStatus.COMMAND_STATE_STALE,
        invocation,
        snapshot,
        _COMMAND_STATE_STALE_CODE,
        "Command state identity is stale",
    )


def _payload_rejection(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
) -> CommandResult:
    return _router_rejection(
        invocation,
        snapshot,
        _COMMAND_PAYLOAD_INVALID_CODE,
        "Payload is not valid for the command and phase",
    )


def _router_rejection(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
    code: str,
    message: str,
) -> CommandResult:
    return _router_error_result(
        CommandResultStatus.REJECTED,
        invocation,
        snapshot,
        code,
        message,
    )


def _no_selection_rejection(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
) -> CommandResult:
    return _router_rejection(
        invocation,
        snapshot,
        _NO_SELECTION_CODE,
        "A fresh executable Clip selection is required",
    )


def _owner_error_result(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
    error: CoreError | DocumentSessionError | EditingError | PlaybackError,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.OWNER_ERROR,
        invocation.command_id,
        snapshot,
        error=_owner_error(error),
    )


def _owner_error(
    error: CoreError | DocumentSessionError | EditingError | PlaybackError,
) -> CommandOwnerError:
    if isinstance(error, DocumentSessionError):
        details = list(error.details)
        if error.cause_code is not None:
            details.append(("cause_code", error.cause_code))
        if error.cause_path is not None:
            details.append(("cause_path", error.cause_path))
        return CommandOwnerError(
            "document",
            error.code.value,
            error.message,
            phase=error.phase,
            details=tuple(details),
        )
    if isinstance(error, EditingError):
        return CommandOwnerError(
            "editing",
            error.code,
            error.message,
        )
    if isinstance(error, CoreError):
        return CommandOwnerError(
            "core",
            error.code.value,
            error.message,
            phase=error.path,
            details=tuple(
                (key, _stringify_core_detail(value))
                for key, value in error.details.items()
            ),
        )
    if isinstance(error, PlaybackError):
        return CommandOwnerError(
            "preview",
            error.code,
            error.message,
            phase=error.kind.value,
            details=error.details,
        )
    raise TypeError(
        "error must be a CoreError, DocumentSessionError, EditingError, "
        "or PlaybackError"
    )


def _stringify_core_detail(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _router_error_result(
    status: CommandResultStatus,
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
    code: str,
    message: str,
) -> CommandResult:
    return CommandResult(
        status,
        invocation.command_id,
        snapshot,
        error=CommandOwnerError(_ROUTER_OWNER, code, message),
    )


def _dialog_cancelled_result(
    invocation: CommandInvocation,
    snapshot: CommandStateSnapshot,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.DIALOG_CANCELLED,
        invocation.command_id,
        snapshot,
    )


def _validate_bool(value: object, field: str) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")


def _validate_revision(value: object, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an integer")
    if value < 0:
        raise ValueError(f"{field} must be non-negative")


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty")


def _absolute_path(value: object, field: str) -> Path:
    try:
        path = Path(value)  # type: ignore[arg-type]
    except TypeError as error:
        raise TypeError(f"{field} must be path-like") from error
    if not path.is_absolute():
        raise ValueError(f"{field} must be an absolute path")
    return path


def _validate_dirty_action(value: object, field: str) -> None:
    if not isinstance(value, DocumentDirtyAction):
        raise TypeError(f"{field} must be a DocumentDirtyAction")


def _validate_dirty_pair(
    action: DocumentDirtyAction | None,
    revision: int | None,
) -> None:
    if action is not None:
        _validate_dirty_action(action, "dirty_action")
    if revision is not None:
        _validate_revision(revision, "dirty_project_revision")
    if (action is None) != (revision is None):
        raise ValueError("dirty_action and dirty_project_revision must coexist")


def _freeze_details(value: object) -> tuple[tuple[str, str], ...]:
    try:
        raw_pairs = tuple(value)  # type: ignore[arg-type]
    except TypeError as error:
        raise TypeError("details must contain string pairs") from error
    pairs: list[tuple[str, str]] = []
    for raw_pair in raw_pairs:
        if isinstance(raw_pair, str):
            raise TypeError("details must contain string pairs")
        try:
            pair = tuple(raw_pair)  # type: ignore[arg-type]
        except TypeError as error:
            raise TypeError("details must contain string pairs") from error
        if (
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
        ):
            raise TypeError("details must contain string pairs")
        pairs.append((pair[0], pair[1]))
    return tuple(sorted(pairs))


def _validate_dialog_fields(request: CommandDialogRequest) -> None:
    kind = request.dialog_kind
    if kind in {
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandDialogKind.OPEN_PROJECT_PATH,
        CommandDialogKind.EXPORT_TARGET,
    }:
        if (
            request.document_project_revision is not None
            or request.export_job_id is not None
        ):
            raise ValueError("target/path dialogs only accept suggested_path")
        return
    if kind is CommandDialogKind.SAVE_AS_TARGET:
        if (
            request.document_project_revision is None
            or request.export_job_id is not None
        ):
            raise ValueError(
                "SAVE_AS_TARGET requires document_project_revision only"
            )
        return
    if kind is CommandDialogKind.DOCUMENT_DIRTY:
        if (
            request.suggested_path is not None
            or request.document_project_revision is None
            or request.export_job_id is not None
        ):
            raise ValueError(
                "DOCUMENT_DIRTY requires document_project_revision only"
            )
        return
    if kind is CommandDialogKind.EXIT_EXPORT:
        if (
            request.suggested_path is not None
            or request.document_project_revision is not None
            or request.export_job_id is None
        ):
            raise ValueError("EXIT_EXPORT requires export_job_id only")
        return
    raise AssertionError("CommandDialogKind has no field validation")


def _validate_result_fields(result: CommandResult) -> None:
    status = result.status
    if status in {
        CommandResultStatus.EXECUTED,
        CommandResultStatus.DIALOG_CANCELLED,
    }:
        if any(
            value is not None
            for value in (
                result.error,
                result.dialog,
                result.effect,
                result.continuation,
            )
        ):
            raise ValueError(f"{status.value} does not accept additional fields")
        return
    if status in {
        CommandResultStatus.REJECTED,
        CommandResultStatus.COMMAND_STATE_STALE,
        CommandResultStatus.OWNER_ERROR,
    }:
        if (
            result.error is None
            or result.dialog is not None
            or result.effect is not None
            or result.continuation is not None
        ):
            raise ValueError(f"{status.value} requires only error")
        return
    if status is CommandResultStatus.DIALOG_REQUIRED:
        if (
            result.dialog is None
            or result.error is not None
            or result.effect is not None
            or result.continuation is not None
        ):
            raise ValueError("dialog_required requires only dialog")
        return
    if status is CommandResultStatus.EFFECT_REQUIRED:
        if (
            result.effect is None
            or result.error is not None
            or result.dialog is not None
            or result.continuation is not None
        ):
            raise ValueError("effect_required requires only effect")
        return
    if status is CommandResultStatus.PENDING:
        if (
            result.continuation is None
            or result.dialog is not None
            or result.effect is not None
        ):
            raise ValueError("pending requires continuation and optional error")
        return
    raise AssertionError("CommandResultStatus has no field validation")


def _validate_export_port(value: object | None) -> None:
    if value is None:
        return
    for name in ("session_id", "project_id", "timeline_id"):
        try:
            identity = getattr(value, name)
        except Exception as error:
            raise TypeError(f"export must provide readable {name}") from error
        _validate_identity(identity, f"export.{name}")
    method_calls = {
        "observe": (),
        "start": (),
        "cancel": (),
        "retry": (),
    }
    for name in method_calls:
        try:
            method = getattr(value, name)
        except Exception as error:
            raise TypeError(f"export must provide {name}()") from error
        if not callable(method):
            raise TypeError(f"export.{name} must be callable")
        try:
            method_signature = signature(method)
            if name == "start":
                method_signature.bind(
                    target=Path("unused"),
                    replace_existing=False,
                )
            else:
                method_signature.bind()
        except (TypeError, ValueError) as error:
            raise TypeError(f"export.{name} has an incompatible signature") from error


def _validate_context_provider(value: object) -> None:
    try:
        resolve = getattr(value, "resolve")
    except Exception as error:
        raise TypeError("context_provider must provide resolve()") from error
    if not callable(resolve):
        raise TypeError("context_provider.resolve must be callable")
    try:
        signature(resolve).bind()
    except (TypeError, ValueError) as error:
        raise TypeError(
            "context_provider.resolve has an incompatible signature"
        ) from error


def _validate_fresh_owner_identity(
    *,
    context: CommandRouteContext,
    document_state: DocumentState,
    project: Project | None,
    editing_session: TimelineEditSession | None,
) -> None:
    if not isinstance(document_state, DocumentState):
        raise TypeError("document_session.state must be a DocumentState")
    if project is not None and not isinstance(project, Project):
        raise TypeError("document_session.current_project must be a Project or None")
    if editing_session is not None and not isinstance(
        editing_session,
        TimelineEditSession,
    ):
        raise TypeError(
            "document_session.timeline_edit_session must be a "
            "TimelineEditSession or None"
        )

    editing = context.timeline_editing
    preview = context.preview
    export = context.export
    if project is None:
        if editing_session is not None or any(
            value is not None for value in (editing, preview, export)
        ):
            raise ValueError("a context without an active document cannot include owners")
        return

    if document_state.status not in {
        DocumentStatus.OPENING,
        DocumentStatus.READY,
        DocumentStatus.SAVING,
        DocumentStatus.CLOSING,
    }:
        raise ValueError("an active document requires an active lifecycle status")
    if any(
        value is None
        for value in (
            document_state.session_id,
            document_state.project_id,
            document_state.timeline_id,
        )
    ):
        raise ValueError("active document identity must be complete")
    if project.id != document_state.project_id:
        raise ValueError("Project identity does not match DocumentState")
    if not any(
        timeline.id == document_state.timeline_id for timeline in project.timelines
    ):
        raise ValueError("Timeline identity does not match the active Project")
    if editing_session is None:
        raise ValueError("an active document requires its TimelineEditSession")
    if editing_session.project is not project:
        raise ValueError("DocumentSession editing session must use the active Project")
    if editing_session.timeline_id != document_state.timeline_id:
        raise ValueError("DocumentSession editing session must use the active Timeline")

    if document_state.status is DocumentStatus.READY and editing is None:
        raise ValueError("READY active document requires timeline_editing")
    if editing is not None:
        if editing.project is not project:
            raise ValueError("timeline_editing must use the active Project")
        if editing.timeline_id != document_state.timeline_id:
            raise ValueError("timeline_editing must use the active Timeline")
        if editing.editing_session is not editing_session:
            raise ValueError(
                "timeline_editing must use the DocumentSession editing session"
            )
        if editing.av_preview is not preview:
            raise ValueError(
                "timeline_editing.av_preview must match the context preview"
            )

    if preview is not None:
        if preview.project is not project:
            raise ValueError("preview must use the active Project")
        if preview.timeline_id != document_state.timeline_id:
            raise ValueError("preview must use the active Timeline")

    if export is not None:
        expected_identities = {
            "session_id": document_state.session_id,
            "project_id": document_state.project_id,
            "timeline_id": document_state.timeline_id,
        }
        for name, expected in expected_identities.items():
            try:
                actual = getattr(export, name)
            except Exception as error:
                raise TypeError(f"export must provide readable {name}") from error
            _validate_identity(actual, f"export.{name}")
            if actual != expected:
                raise ValueError(f"export.{name} does not match the active document")


def _observe_preview(
    preview: AVPreviewCoordinator | None,
) -> PreviewCommandObservation | None:
    if preview is None:
        return None
    state = preview.state
    return PreviewCommandObservation(
        playback_status=state.playback_status,
        requested_playing=state.requested_playing,
        video_time=state.video_time,
    )


def _observe_export(
    export: CommandExportPort | None,
) -> ExportCommandObservation | None:
    if export is None:
        return None
    observation = export.observe()
    if not isinstance(observation, ExportCommandObservation):
        raise TypeError("export.observe() must return ExportCommandObservation")
    if observation.output_path is not None:
        _absolute_path(observation.output_path, "export observation output_path")
    return observation
