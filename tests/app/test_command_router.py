from __future__ import annotations

import ast
import inspect
import json
from dataclasses import FrozenInstanceError, fields, replace
from pathlib import Path

import pytest

import movix.app as app
from movix.app._command_context import _CommandContextProvider
import movix.app.command_router as command_router
from movix.core import CoreError, ErrorCode, FrameRate, Time, TimeRange, Timeline
from movix.editing import EditingError
from movix.ui import DeleteClipIntent, SplitClipIntent
from movix.app.command_router import (
    CloseProjectCommandPayload,
    CommandContinuation,
    CommandContinuationKind,
    CommandDialogCancelledPayload,
    CommandDialogKind,
    CommandDialogRequest,
    CommandExportPort,
    CommandInvocation,
    CommandOwnerError,
    CommandPayload,
    CommandResult,
    CommandResultStatus,
    CommandRouteContext,
    CommandRouter,
    CommandRouterContextProvider,
    CommandShellEffect,
    CommandShellEffectKind,
    DocumentDirtyAction,
    ExitApplicationCommandPayload,
    ExportStartCommandPayload,
    NewProjectCommandPayload,
    OpenProjectCommandPayload,
    SaveAsCommandPayload,
)
from movix.app.command_state import (
    CommandId,
    CommandInteractionContext,
    CommandReasonCode,
    CommandState,
    CommandStateCoordinator,
    CommandStateSnapshot,
    ExportCommandObservation,
    FocusScope,
    PreviewCommandObservation,
    SelectionSummary,
)
from movix.app.document_session import (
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
from movix.app.project_storage import ProjectStoragePhase
from movix.app.playback import (
    AVPreviewState,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
)
from movix.app.playback_fakes import FakePlaybackClock
from movix.app.project_storage_fakes import FakeProjectStorage
from movix.app.av_preview import AVPreviewCoordinator
from movix.app.timeline_editing import TimelineEditCoordinator, TimelineEditResult

from tests.core.support import make_linked_av_scenario, make_scenario


_ROUTER_PUBLIC_NAMES = (
    "CommandResultStatus",
    "CommandDialogKind",
    "CommandShellEffectKind",
    "DocumentDirtyAction",
    "CommandContinuationKind",
    "NewProjectCommandPayload",
    "OpenProjectCommandPayload",
    "SaveAsCommandPayload",
    "CloseProjectCommandPayload",
    "ExitApplicationCommandPayload",
    "ExportStartCommandPayload",
    "CommandDialogCancelledPayload",
    "CommandPayload",
    "CommandInvocation",
    "CommandOwnerError",
    "CommandDialogRequest",
    "CommandShellEffect",
    "CommandContinuation",
    "CommandExportPort",
    "CommandRouteContext",
    "CommandRouterContextProvider",
    "CommandRouter",
    "CommandResult",
)
_CHECKABLE_COMMANDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)


def _absolute(name: str) -> Path:
    return Path.cwd() / name


def _interaction() -> CommandInteractionContext:
    return CommandInteractionContext(
        focus_scope=FocusScope.GLOBAL,
        modal_active=False,
        timeline_drag_active=False,
        selection=SelectionSummary(),
        media_panel_visible=True,
        export_panel_visible=False,
        theme_light_active=True,
        canvas_preset_selected=True,
    )


def _snapshot() -> CommandStateSnapshot:
    states = tuple(
        CommandState(
            command_id=command_id,
            enabled=True,
            reason_code=None,
            user_text=None,
            visible=True,
            checked=False if command_id in _CHECKABLE_COMMANDS else None,
        )
        for command_id in CommandId
    )
    return CommandStateSnapshot(
        session_id="session-1",
        document_revision=3,
        command_revision=5,
        states=states,
    )


class _ExportPort:
    def __init__(
        self,
        *,
        session_id: str = "session-1",
        project_id: str = "project-1",
        timeline_id: str = "timeline-1",
        observation: ExportCommandObservation | object | None = None,
        name: str = "export",
        events: list[str] | None = None,
    ) -> None:
        self.calls: list[str] = []
        self.start_calls: list[tuple[Path, bool]] = []
        self.results: dict[str, object | None] = {
            "start": None,
            "cancel": None,
            "retry": None,
        }
        self._session_id = session_id
        self._project_id = project_id
        self._timeline_id = timeline_id
        self._name = name
        self._events = events
        self.observation = (
            ExportCommandObservation(None, False, None, None)
            if observation is None
            else observation
        )

    def _record(self, call: str) -> None:
        self.calls.append(call)
        if self._events is not None:
            self._events.append(f"{self._name}.{call}")

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def project_id(self) -> str:
        return self._project_id

    @property
    def timeline_id(self) -> str:
        return self._timeline_id

    def observe(self) -> ExportCommandObservation:
        self._record("observe")
        return self.observation  # type: ignore[return-value]

    def start(
        self,
        *,
        target: Path,
        replace_existing: bool,
    ) -> CommandOwnerError | None:
        self._record("start")
        self.start_calls.append((target, replace_existing))
        return self.results["start"]  # type: ignore[return-value]

    def cancel(self) -> CommandOwnerError | None:
        self._record("cancel")
        return self.results["cancel"]  # type: ignore[return-value]

    def retry(self) -> CommandOwnerError | None:
        self._record("retry")
        return self.results["retry"]  # type: ignore[return-value]


def _document_session() -> DocumentSession:
    return DocumentSession(storage=FakeProjectStorage())


def _context(export: object | None = None) -> CommandRouteContext:
    return CommandRouteContext(
        document_session=_document_session(),
        timeline_editing=None,
        preview=None,
        export=export,
        interaction=_interaction(),
    )


class _ContextProvider:
    def __init__(self, *contexts: object) -> None:
        self._contexts = contexts
        self.calls = 0

    def resolve(self) -> CommandRouteContext:
        if self.calls >= len(self._contexts):
            raise AssertionError("resolve() was called more often than expected")
        context = self._contexts[self.calls]
        self.calls += 1
        return context  # type: ignore[return-value]


class _LiveDocumentContextProvider:
    def __init__(
        self,
        session: DocumentSession,
        *,
        export: object | None = None,
    ) -> None:
        self._session = session
        self._export = export
        self.calls = 0

    def resolve(self) -> CommandRouteContext:
        self.calls += 1
        timeline_editing = (
            None
            if self._session.timeline_edit_session is None
            else _editing_for(self._session)
        )
        return CommandRouteContext(
            document_session=self._session,
            timeline_editing=timeline_editing,
            preview=None,
            export=(
                None if self._session.current_project is None else self._export
            ),
            interaction=_interaction(),
        )


class _FailingDocumentPreview:
    def __init__(self, *, failures: int = 1) -> None:
        self.failures = failures
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError("preview close is pending")


def _command_state() -> CommandStateCoordinator:
    return CommandStateCoordinator(
        available_commands=tuple(
            route.command_id
            for route in command_router._COMMAND_ROUTES
            if route.visible
        )
    )


def _ready_session(
    *,
    linked: bool = False,
    preview_content: bool = False,
) -> DocumentSession:
    if linked and preview_content:
        raise ValueError("linked and preview_content are mutually exclusive fixtures")
    if linked:
        project = make_linked_av_scenario().project
    else:
        scenario = make_scenario()
        if preview_content:
            scenario.editor.insert_text_clip(
                track_id=scenario.subtitle_track.id,
                text="Preview gap",
                timeline_range=TimeRange(Time.zero(), Time.seconds(4)),
                clip_id="preview-text",
            )
        project = scenario.project
    source = _absolute("router-ready.movix")
    storage = FakeProjectStorage(
        {
            source: json.dumps(
                project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")
        }
    )
    session = DocumentSession(
        storage=storage,
        operation_id_factory=lambda: "operation-1",
        session_id_factory=lambda: "session-1",
    )
    session.open_project(OpenProjectRequest(source))
    return session


def _document_route_session(
    *,
    source_name: str,
    source_kind: DocumentSourceKind,
    dirty: bool,
) -> tuple[DocumentSession, FakeProjectStorage]:
    project = make_linked_av_scenario().project
    source = _absolute(source_name)
    storage = FakeProjectStorage(
        {
            source: json.dumps(
                project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")
        }
    )
    operation_ids = iter(("open-operation", "save-operation"))
    session_ids = iter(("session-1", "session-2"))
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids.__next__,
        session_id_factory=session_ids.__next__,
    )
    session.open_project(OpenProjectRequest(source))
    if dirty:
        editing_session = session.timeline_edit_session
        assert editing_session is not None
        assert editing_session.move(
            "clip-video-left",
            new_start=Time.seconds(1),
        ).accepted
    if source_kind is DocumentSourceKind.RECOVERED:
        active = session._active  # type: ignore[attr-defined]
        assert active is not None
        session._active = replace(  # type: ignore[attr-defined]
            active,
            source_kind=DocumentSourceKind.RECOVERED,
        )
    assert session.state.source_kind is source_kind
    assert session.state.is_dirty is dirty
    return session, storage


def _editing_for(
    session: DocumentSession,
    *,
    preview: AVPreviewCoordinator | None = None,
) -> TimelineEditCoordinator:
    state = session.state
    project = session.current_project
    editing_session = session.timeline_edit_session
    assert project is not None
    assert state.timeline_id is not None
    assert editing_session is not None
    return TimelineEditCoordinator(
        project=project,
        timeline_id=state.timeline_id,
        av_preview=preview,
        editing_session=editing_session,
    )


def _preview_for(session: DocumentSession) -> AVPreviewCoordinator:
    state = session.state
    project = session.current_project
    assert project is not None
    assert state.timeline_id is not None
    return AVPreviewCoordinator(
        project=project,
        timeline_id=state.timeline_id,
        clock=FakePlaybackClock(),
    )


def _ready_context(
    session: DocumentSession,
    *,
    timeline_editing: TimelineEditCoordinator | None,
    preview: AVPreviewCoordinator | None = None,
    export: object | None = None,
    interaction: CommandInteractionContext | None = None,
) -> CommandRouteContext:
    return CommandRouteContext(
        document_session=session,
        timeline_editing=timeline_editing,
        preview=preview,
        export=export,
        interaction=_interaction() if interaction is None else interaction,
    )


def _export_for(
    session: DocumentSession,
    observation: ExportCommandObservation | object | None = None,
    *,
    name: str = "export",
    events: list[str] | None = None,
) -> _ExportPort:
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    return _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
        observation=observation,
        name=name,
        events=events,
    )


def _owner_error() -> CommandOwnerError:
    return CommandOwnerError("router", "code", "diagnostic")


def test_enum_members_and_values_are_exact() -> None:
    assert [(item.name, item.value) for item in CommandResultStatus] == [
        ("EXECUTED", "executed"),
        ("REJECTED", "rejected"),
        ("COMMAND_STATE_STALE", "command_state_stale"),
        ("DIALOG_REQUIRED", "dialog_required"),
        ("EFFECT_REQUIRED", "effect_required"),
        ("DIALOG_CANCELLED", "dialog_cancelled"),
        ("PENDING", "pending"),
        ("OWNER_ERROR", "owner_error"),
    ]
    assert [(item.name, item.value) for item in CommandDialogKind] == [
        ("NEW_PROJECT_TARGET", "new_project_target"),
        ("OPEN_PROJECT_PATH", "open_project_path"),
        ("SAVE_AS_TARGET", "save_as_target"),
        ("DOCUMENT_DIRTY", "document_dirty"),
        ("EXIT_EXPORT", "exit_export"),
        ("EXPORT_TARGET", "export_target"),
    ]
    assert [(item.name, item.value) for item in CommandShellEffectKind] == [
        ("SET_MEDIA_PANEL_VISIBLE", "set_media_panel_visible"),
        ("SET_EXPORT_PANEL_VISIBLE", "set_export_panel_visible"),
        ("ACTIVATE_LIGHT_THEME", "activate_light_theme"),
        ("ACTIVATE_DARK_THEME", "activate_dark_theme"),
        ("SHOW_ABOUT", "show_about"),
        ("OPEN_OUTPUT", "open_output"),
        ("CLOSE_APPLICATION", "close_application"),
    ]
    assert [(item.name, item.value) for item in DocumentDirtyAction] == [
        ("SAVE", "save"),
        ("DISCARD", "discard"),
    ]
    assert [(item.name, item.value) for item in CommandContinuationKind] == [
        ("REINVOKE_COMMAND", "reinvoke_command"),
        ("DOCUMENT_SWITCH", "document_switch"),
        ("CLOSE_PROJECT", "close_project"),
        ("EXIT_APPLICATION", "exit_application"),
        ("EXPORT_JOB", "export_job"),
    ]


def test_owner_module_contains_locked_router_public_surface() -> None:
    assert len(_ROUTER_PUBLIC_NAMES) == len(set(_ROUTER_PUBLIC_NAMES)) == 23
    assert all(hasattr(command_router, name) for name in _ROUTER_PUBLIC_NAMES)
    assert command_router.CommandRouter is CommandRouter
    assert "__all__" not in command_router.__dict__


def test_router_public_entrypoint_exports_exact_locked_names() -> None:
    from movix.app import (
        CloseProjectCommandPayload as PublicCloseProjectCommandPayload,
        CommandContinuation as PublicCommandContinuation,
        CommandContinuationKind as PublicCommandContinuationKind,
        CommandDialogCancelledPayload as PublicCommandDialogCancelledPayload,
        CommandDialogKind as PublicCommandDialogKind,
        CommandDialogRequest as PublicCommandDialogRequest,
        CommandExportPort as PublicCommandExportPort,
        CommandInvocation as PublicCommandInvocation,
        CommandOwnerError as PublicCommandOwnerError,
        CommandPayload as PublicCommandPayload,
        CommandResult as PublicCommandResult,
        CommandResultStatus as PublicCommandResultStatus,
        CommandRouteContext as PublicCommandRouteContext,
        CommandRouter as PublicCommandRouter,
        CommandRouterContextProvider as PublicCommandRouterContextProvider,
        CommandShellEffect as PublicCommandShellEffect,
        CommandShellEffectKind as PublicCommandShellEffectKind,
        DocumentDirtyAction as PublicDocumentDirtyAction,
        ExitApplicationCommandPayload as PublicExitApplicationCommandPayload,
        ExportStartCommandPayload as PublicExportStartCommandPayload,
        NewProjectCommandPayload as PublicNewProjectCommandPayload,
        OpenProjectCommandPayload as PublicOpenProjectCommandPayload,
        SaveAsCommandPayload as PublicSaveAsCommandPayload,
    )

    public_objects = (
        PublicCommandResultStatus,
        PublicCommandDialogKind,
        PublicCommandShellEffectKind,
        PublicDocumentDirtyAction,
        PublicCommandContinuationKind,
        PublicNewProjectCommandPayload,
        PublicOpenProjectCommandPayload,
        PublicSaveAsCommandPayload,
        PublicCloseProjectCommandPayload,
        PublicExitApplicationCommandPayload,
        PublicExportStartCommandPayload,
        PublicCommandDialogCancelledPayload,
        PublicCommandPayload,
        PublicCommandInvocation,
        PublicCommandOwnerError,
        PublicCommandDialogRequest,
        PublicCommandShellEffect,
        PublicCommandContinuation,
        PublicCommandExportPort,
        PublicCommandRouteContext,
        PublicCommandRouterContextProvider,
        PublicCommandRouter,
        PublicCommandResult,
    )
    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert all(name in app.__all__ for name in _ROUTER_PUBLIC_NAMES)
    assert all(
        public_object is getattr(app, name) is getattr(command_router, name)
        for name, public_object in zip(_ROUTER_PUBLIC_NAMES, public_objects, strict=True)
    )
    assert len(set(app.__all__) - set(_ROUTER_PUBLIC_NAMES)) == 82


def test_all_value_dtos_are_frozen_and_slotted() -> None:
    export = _ExportPort()
    values = (
        NewProjectCommandPayload(_absolute("project.MOVIX"), False),
        OpenProjectCommandPayload(_absolute("source.movix")),
        SaveAsCommandPayload(_absolute("save.any"), True, 1),
        CloseProjectCommandPayload(DocumentDirtyAction.DISCARD, 2),
        ExitApplicationCommandPayload(),
        ExportStartCommandPayload(_absolute("output.mp4"), False),
        CommandDialogCancelledPayload(CommandDialogKind.DOCUMENT_DIRTY),
        CommandInvocation(CommandId.DOCUMENT_NEW, None, 0, 0),
        _owner_error(),
        CommandDialogRequest(
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
        ),
        CommandShellEffect(CommandShellEffectKind.SHOW_ABOUT),
        CommandContinuation(
            CommandContinuationKind.REINVOKE_COMMAND,
            CommandId.DOCUMENT_NEW,
            "session-1",
        ),
        CommandResult(
            CommandResultStatus.EXECUTED,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
        ),
        _context(export),
    )
    assert export.calls == []
    for value in values:
        assert "__slots__" in type(value).__dict__
        assert not hasattr(value, "__dict__")
        with pytest.raises(FrozenInstanceError):
            setattr(value, fields(value)[0].name, None)


def test_payloads_accept_all_seven_legal_shapes_and_convert_paths() -> None:
    new = NewProjectCommandPayload(
        str(_absolute("new.MOVIX")),
        True,
        DocumentDirtyAction.SAVE,
        7,
    )
    opened = OpenProjectCommandPayload(
        str(_absolute("open.json")),
        DocumentDirtyAction.DISCARD,
        8,
    )
    save_as = SaveAsCommandPayload(str(_absolute("save.json")), False, 9)
    close = CloseProjectCommandPayload(DocumentDirtyAction.SAVE, 10)
    exit_payload = ExitApplicationCommandPayload(
        DocumentDirtyAction.DISCARD,
        11,
        ExitExportAction.WAIT,
        "job-1",
    )
    export = ExportStartCommandPayload(str(_absolute("video.mp4")), True)
    cancelled = CommandDialogCancelledPayload(CommandDialogKind.EXIT_EXPORT)

    assert isinstance(new.target, Path)
    assert isinstance(opened.path, Path)
    assert isinstance(save_as.target, Path)
    assert close.dirty_project_revision == 10
    assert exit_payload.active_export_job_id == "job-1"
    assert isinstance(export.target, Path)
    assert cancelled.dialog_kind is CommandDialogKind.EXIT_EXPORT


@pytest.mark.parametrize(
    "filename",
    ["project.movix", "project.MOVIX", ".movix", ".MOVIX"],
)
def test_new_payload_validates_the_final_filename_text(
    filename: str,
) -> None:
    payload = NewProjectCommandPayload(_absolute(filename), False)
    assert payload.target.name == filename
    assert not hasattr(payload, "project_name")


@pytest.mark.parametrize("filename", ["output.mp4", ".mp4"])
def test_export_payload_validates_the_final_filename_text(
    filename: str,
) -> None:
    payload = ExportStartCommandPayload(_absolute(filename), False)
    assert payload.target.name == filename


@pytest.mark.parametrize(
    "factory",
    [
        lambda: NewProjectCommandPayload(_absolute("new.movix"), 1),
        lambda: SaveAsCommandPayload(_absolute("save.movix"), 1, 0),
        lambda: ExportStartCommandPayload(_absolute("video.mp4"), 1),
    ],
)
def test_payload_bool_fields_strictly_reject_integer(factory) -> None:
    with pytest.raises(TypeError):
        factory()


@pytest.mark.parametrize(
    "factory",
    [
        lambda: NewProjectCommandPayload(Path("new.movix"), False),
        lambda: OpenProjectCommandPayload(Path("open.movix")),
        lambda: SaveAsCommandPayload(Path("save.movix"), False, 0),
        lambda: ExportStartCommandPayload(Path("video.mp4"), False),
    ],
)
def test_payload_paths_must_be_absolute(factory) -> None:
    with pytest.raises(ValueError):
        factory()


@pytest.mark.parametrize(
    "factory",
    [
        lambda: NewProjectCommandPayload(_absolute("new.json"), False),
        lambda: ExportStartCommandPayload(_absolute("video.mov"), False),
    ],
)
def test_payload_extensions_are_strictly_validated(factory) -> None:
    with pytest.raises(ValueError):
        factory()


@pytest.mark.parametrize(
    "factory",
    [
        lambda: NewProjectCommandPayload(
            _absolute("new.movix"),
            False,
            DocumentDirtyAction.SAVE,
            None,
        ),
        lambda: OpenProjectCommandPayload(
            _absolute("open.movix"),
            None,
            1,
        ),
        lambda: ExitApplicationCommandPayload(
            DocumentDirtyAction.DISCARD,
            None,
        ),
    ],
)
def test_optional_dirty_fields_must_coexist(factory) -> None:
    with pytest.raises(ValueError):
        factory()


@pytest.mark.parametrize("revision", [True, -1, 1.5, "1"])
def test_payload_revisions_reject_bool_negative_and_non_integer(revision: object) -> None:
    expected = ValueError if revision == -1 else TypeError
    with pytest.raises(expected):
        SaveAsCommandPayload(_absolute("save.movix"), False, revision)  # type: ignore[arg-type]
    with pytest.raises(expected):
        CloseProjectCommandPayload(DocumentDirtyAction.SAVE, revision)  # type: ignore[arg-type]


def test_dirty_action_has_no_cancel_path_and_requires_the_enum() -> None:
    assert not hasattr(DocumentDirtyAction, "CANCEL")
    with pytest.raises(TypeError):
        CloseProjectCommandPayload("save", 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        NewProjectCommandPayload(
            _absolute("new.movix"),
            False,
            "discard",  # type: ignore[arg-type]
            0,
        )


@pytest.mark.parametrize(
    "payload",
    [
        ExitApplicationCommandPayload(active_export_action=None),
        ExitApplicationCommandPayload(
            active_export_action=ExitExportAction.CANCEL,
            active_export_job_id="job-1",
        ),
    ],
)
def test_exit_payload_accepts_absent_or_complete_export_choice(payload) -> None:
    assert isinstance(payload, ExitApplicationCommandPayload)


def test_exit_payload_rejects_partial_or_invalid_export_choice() -> None:
    with pytest.raises(ValueError):
        ExitApplicationCommandPayload(active_export_action=ExitExportAction.WAIT)
    with pytest.raises(ValueError):
        ExitApplicationCommandPayload(active_export_job_id="job-1")
    with pytest.raises(TypeError):
        ExitApplicationCommandPayload(
            active_export_action="wait",  # type: ignore[arg-type]
            active_export_job_id="job-1",
        )
    with pytest.raises(ValueError):
        ExitApplicationCommandPayload(
            active_export_action=ExitExportAction.WAIT,
            active_export_job_id="  ",
        )


def test_dialog_cancelled_payload_requires_dialog_enum() -> None:
    with pytest.raises(TypeError):
        CommandDialogCancelledPayload("document_dirty")  # type: ignore[arg-type]


def test_command_payload_alias_is_the_closed_union() -> None:
    annotation = str(CommandPayload)
    assert all(name in annotation for name in _ROUTER_PUBLIC_NAMES[5:12])
    invocation = CommandInvocation(
        CommandId.DOCUMENT_NEW,
        "session-1",
        2,
        3,
        payload=NewProjectCommandPayload(_absolute("new.movix"), False),
        continuation_id="opaque-token",
    )
    assert invocation.payload is not None
    assert invocation.continuation_id == "opaque-token"
    with pytest.raises(TypeError):
        CommandInvocation(CommandId.DOCUMENT_NEW, None, 0, 0, payload=object())


def test_invocation_strictly_validates_identity_revisions_and_enum() -> None:
    with pytest.raises(TypeError):
        CommandInvocation("document.new", None, 0, 0)  # type: ignore[arg-type]
    for session_id in ("", "   "):
        with pytest.raises(ValueError):
            CommandInvocation(CommandId.DOCUMENT_NEW, session_id, 0, 0)
    with pytest.raises(TypeError):
        CommandInvocation(CommandId.DOCUMENT_NEW, 1, 0, 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandInvocation(CommandId.DOCUMENT_NEW, None, True, 0)
    with pytest.raises(ValueError):
        CommandInvocation(CommandId.DOCUMENT_NEW, None, 0, -1)
    with pytest.raises(ValueError):
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            None,
            0,
            0,
            continuation_id="  ",
        )
    with pytest.raises(TypeError):
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            None,
            0,
            0,
            continuation_id=1,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    "owner",
    ["router", "document", "core", "editing", "preview", "export"],
)
def test_owner_error_accepts_only_the_six_fixed_owners(owner: str) -> None:
    error = CommandOwnerError(
        owner,
        "stable_code",
        "diagnostic text",
        phase="execute",
        details=[("z", "2"), ("a", "3"), ("a", "1")],  # type: ignore[arg-type]
    )
    assert error.details == (("a", "1"), ("a", "3"), ("z", "2"))


def test_owner_error_validates_owner_code_message_phase_and_details() -> None:
    with pytest.raises(ValueError):
        CommandOwnerError("storage", "code", "message")
    with pytest.raises(ValueError):
        CommandOwnerError(" ", "code", "message")
    with pytest.raises(TypeError):
        CommandOwnerError(1, "code", "message")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CommandOwnerError("router", " ", "message")
    with pytest.raises(TypeError):
        CommandOwnerError("router", 1, "message")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandOwnerError("router", "code", object())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CommandOwnerError("router", "code", "message", phase=" ")
    with pytest.raises(TypeError):
        CommandOwnerError("router", "code", "message", phase=1)  # type: ignore[arg-type]
    for details in (
        [("key", 1)],
        [("key",)],
        ["ab"],
        {"ab": "value"},
        None,
    ):
        with pytest.raises(TypeError):
            CommandOwnerError(
                "router",
                "code",
                "message",
                details=details,  # type: ignore[arg-type]
            )


_DIALOG_CASES = (
    (CommandDialogKind.NEW_PROJECT_TARGET, CommandId.DOCUMENT_NEW),
    (CommandDialogKind.OPEN_PROJECT_PATH, CommandId.DOCUMENT_OPEN),
    (CommandDialogKind.SAVE_AS_TARGET, CommandId.DOCUMENT_SAVE),
    (CommandDialogKind.SAVE_AS_TARGET, CommandId.DOCUMENT_SAVE_AS),
    (CommandDialogKind.SAVE_AS_TARGET, CommandId.DOCUMENT_NEW),
    (CommandDialogKind.SAVE_AS_TARGET, CommandId.DOCUMENT_OPEN),
    (CommandDialogKind.SAVE_AS_TARGET, CommandId.DOCUMENT_CLOSE),
    (CommandDialogKind.SAVE_AS_TARGET, CommandId.APPLICATION_EXIT),
    (CommandDialogKind.DOCUMENT_DIRTY, CommandId.DOCUMENT_NEW),
    (CommandDialogKind.DOCUMENT_DIRTY, CommandId.DOCUMENT_OPEN),
    (CommandDialogKind.DOCUMENT_DIRTY, CommandId.DOCUMENT_CLOSE),
    (CommandDialogKind.DOCUMENT_DIRTY, CommandId.APPLICATION_EXIT),
    (CommandDialogKind.EXIT_EXPORT, CommandId.APPLICATION_EXIT),
    (CommandDialogKind.EXPORT_TARGET, CommandId.EXPORT_START),
)


@pytest.mark.parametrize(("kind", "command_id"), _DIALOG_CASES)
def test_dialog_request_accepts_every_kind_command_mapping(
    kind: CommandDialogKind,
    command_id: CommandId,
) -> None:
    values: dict[str, object] = {}
    if kind in {
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandDialogKind.OPEN_PROJECT_PATH,
        CommandDialogKind.SAVE_AS_TARGET,
        CommandDialogKind.EXPORT_TARGET,
    }:
        values["suggested_path"] = str(_absolute("suggested.target"))
    if kind in {
        CommandDialogKind.SAVE_AS_TARGET,
        CommandDialogKind.DOCUMENT_DIRTY,
    }:
        values["document_project_revision"] = 4
    if kind is CommandDialogKind.EXIT_EXPORT:
        values["export_job_id"] = "job-1"
    request = CommandDialogRequest(kind, command_id, **values)  # type: ignore[arg-type]
    if request.suggested_path is not None:
        assert isinstance(request.suggested_path, Path)


@pytest.mark.parametrize(
    ("kind", "command_id"),
    [
        (CommandDialogKind.NEW_PROJECT_TARGET, CommandId.DOCUMENT_OPEN),
        (CommandDialogKind.OPEN_PROJECT_PATH, CommandId.DOCUMENT_NEW),
        (CommandDialogKind.SAVE_AS_TARGET, CommandId.EXPORT_START),
        (CommandDialogKind.DOCUMENT_DIRTY, CommandId.DOCUMENT_SAVE),
        (CommandDialogKind.EXIT_EXPORT, CommandId.DOCUMENT_CLOSE),
        (CommandDialogKind.EXPORT_TARGET, CommandId.DOCUMENT_SAVE_AS),
    ],
)
def test_dialog_request_rejects_wrong_command_mapping(
    kind: CommandDialogKind,
    command_id: CommandId,
) -> None:
    with pytest.raises(ValueError):
        CommandDialogRequest(kind, command_id)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: CommandDialogRequest(
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
            document_project_revision=1,
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.OPEN_PROJECT_PATH,
            CommandId.DOCUMENT_OPEN,
            export_job_id="job-1",
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.SAVE_AS_TARGET,
            CommandId.DOCUMENT_SAVE_AS,
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.SAVE_AS_TARGET,
            CommandId.DOCUMENT_SAVE_AS,
            document_project_revision=1,
            export_job_id="job-1",
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.DOCUMENT_DIRTY,
            CommandId.DOCUMENT_CLOSE,
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.DOCUMENT_DIRTY,
            CommandId.DOCUMENT_CLOSE,
            suggested_path=_absolute("suggested.movix"),
            document_project_revision=1,
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.EXIT_EXPORT,
            CommandId.APPLICATION_EXIT,
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.EXIT_EXPORT,
            CommandId.APPLICATION_EXIT,
            document_project_revision=1,
            export_job_id="job-1",
        ),
        lambda: CommandDialogRequest(
            CommandDialogKind.EXPORT_TARGET,
            CommandId.EXPORT_START,
            export_job_id="job-1",
        ),
    ],
)
def test_dialog_request_rejects_every_invalid_field_shape(factory) -> None:
    with pytest.raises(ValueError):
        factory()


def test_dialog_request_strictly_validates_field_types() -> None:
    with pytest.raises(TypeError):
        CommandDialogRequest("new_project_target", CommandId.DOCUMENT_NEW)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandDialogRequest(CommandDialogKind.NEW_PROJECT_TARGET, "document.new")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CommandDialogRequest(
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
            suggested_path=Path("relative.movix"),
        )
    with pytest.raises(TypeError):
        CommandDialogRequest(
            CommandDialogKind.SAVE_AS_TARGET,
            CommandId.DOCUMENT_SAVE_AS,
            document_project_revision=True,
        )
    with pytest.raises(ValueError):
        CommandDialogRequest(
            CommandDialogKind.EXIT_EXPORT,
            CommandId.APPLICATION_EXIT,
            export_job_id=" ",
        )


_EFFECT_CASES = (
    (
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
        {"target_visible": True},
    ),
    (
        CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
        {"target_visible": False},
    ),
    (CommandShellEffectKind.ACTIVATE_LIGHT_THEME, {}),
    (CommandShellEffectKind.ACTIVATE_DARK_THEME, {}),
    (CommandShellEffectKind.SHOW_ABOUT, {}),
    (CommandShellEffectKind.OPEN_OUTPUT, {"output_path": _absolute("out.mp4")}),
    (CommandShellEffectKind.CLOSE_APPLICATION, {}),
)


@pytest.mark.parametrize(("kind", "values"), _EFFECT_CASES)
def test_shell_effect_accepts_every_legal_field_shape(
    kind: CommandShellEffectKind,
    values: dict[str, object],
) -> None:
    effect = CommandShellEffect(kind, **values)  # type: ignore[arg-type]
    if kind is CommandShellEffectKind.OPEN_OUTPUT:
        assert isinstance(effect.output_path, Path)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: CommandShellEffect(
            CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE
        ),
        lambda: CommandShellEffect(
            CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
            target_visible=1,  # type: ignore[arg-type]
        ),
        lambda: CommandShellEffect(
            CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
            target_visible=True,
            output_path=_absolute("out.mp4"),
        ),
        lambda: CommandShellEffect(CommandShellEffectKind.OPEN_OUTPUT),
        lambda: CommandShellEffect(
            CommandShellEffectKind.OPEN_OUTPUT,
            target_visible=False,
            output_path=_absolute("out.mp4"),
        ),
        lambda: CommandShellEffect(
            CommandShellEffectKind.SHOW_ABOUT,
            target_visible=True,
        ),
        lambda: CommandShellEffect(
            CommandShellEffectKind.CLOSE_APPLICATION,
            output_path=_absolute("out.mp4"),
        ),
    ],
)
def test_shell_effect_rejects_every_invalid_field_shape(factory) -> None:
    with pytest.raises((TypeError, ValueError)):
        factory()


def test_shell_effect_validates_kind_and_absolute_output_path() -> None:
    with pytest.raises(TypeError):
        CommandShellEffect("show_about")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CommandShellEffect(
            CommandShellEffectKind.OPEN_OUTPUT,
            output_path=Path("out.mp4"),
        )


_CONTINUATION_CASES = (
    (
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandId.DOCUMENT_NEW,
        "token-1",
    ),
    (
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandId.DOCUMENT_OPEN,
        "token-1",
    ),
    (
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "token-1",
    ),
    (
        CommandContinuationKind.EXIT_APPLICATION,
        CommandId.APPLICATION_EXIT,
        "token-1",
    ),
    (
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.DOCUMENT_NEW,
        None,
    ),
    (
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.DOCUMENT_OPEN,
        None,
    ),
    (
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.DOCUMENT_CLOSE,
        None,
    ),
    (
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.APPLICATION_EXIT,
        None,
    ),
    (CommandContinuationKind.EXPORT_JOB, CommandId.EXPORT_START, None),
    (CommandContinuationKind.EXPORT_JOB, CommandId.EXPORT_CANCEL, None),
    (CommandContinuationKind.EXPORT_JOB, CommandId.EXPORT_RETRY, None),
)


@pytest.mark.parametrize(
    ("kind", "command_id", "token"),
    _CONTINUATION_CASES,
)
def test_continuation_accepts_every_kind_command_token_mapping(
    kind: CommandContinuationKind,
    command_id: CommandId,
    token: str | None,
) -> None:
    continuation = CommandContinuation(
        kind,
        command_id,
        "session-1",
        token,
    )
    assert continuation.command_id is command_id


@pytest.mark.parametrize(
    ("kind", "command_id"),
    [
        (CommandContinuationKind.DOCUMENT_SWITCH, CommandId.DOCUMENT_CLOSE),
        (CommandContinuationKind.CLOSE_PROJECT, CommandId.DOCUMENT_OPEN),
        (CommandContinuationKind.EXIT_APPLICATION, CommandId.DOCUMENT_CLOSE),
        (CommandContinuationKind.REINVOKE_COMMAND, CommandId.DOCUMENT_SAVE),
        (CommandContinuationKind.EXPORT_JOB, CommandId.EXPORT_OPEN_OUTPUT),
    ],
)
def test_continuation_rejects_wrong_command_mapping(
    kind: CommandContinuationKind,
    command_id: CommandId,
) -> None:
    with pytest.raises(ValueError):
        CommandContinuation(kind, command_id, None, "token")


def test_continuation_strictly_validates_tokens_identities_and_enums() -> None:
    with pytest.raises(ValueError):
        CommandContinuation(
            CommandContinuationKind.DOCUMENT_SWITCH,
            CommandId.DOCUMENT_NEW,
            None,
        )
    with pytest.raises(ValueError):
        CommandContinuation(
            CommandContinuationKind.REINVOKE_COMMAND,
            CommandId.DOCUMENT_NEW,
            None,
            "token",
        )
    with pytest.raises(ValueError):
        CommandContinuation(
            CommandContinuationKind.DOCUMENT_SWITCH,
            CommandId.DOCUMENT_NEW,
            None,
            " ",
        )
    with pytest.raises(ValueError):
        CommandContinuation(
            CommandContinuationKind.REINVOKE_COMMAND,
            CommandId.DOCUMENT_NEW,
            " ",
        )
    with pytest.raises(TypeError):
        CommandContinuation(
            "document_switch",  # type: ignore[arg-type]
            CommandId.DOCUMENT_NEW,
            None,
            "token",
        )
    with pytest.raises(TypeError):
        CommandContinuation(
            CommandContinuationKind.DOCUMENT_SWITCH,
            "document.new",  # type: ignore[arg-type]
            None,
            "token",
        )


def _valid_result_values(
    status: CommandResultStatus,
) -> tuple[CommandId, dict[str, object]]:
    if status in {
        CommandResultStatus.REJECTED,
        CommandResultStatus.COMMAND_STATE_STALE,
        CommandResultStatus.OWNER_ERROR,
    }:
        return CommandId.DOCUMENT_NEW, {"error": _owner_error()}
    if status is CommandResultStatus.DIALOG_REQUIRED:
        return CommandId.DOCUMENT_NEW, {
            "dialog": CommandDialogRequest(
                CommandDialogKind.NEW_PROJECT_TARGET,
                CommandId.DOCUMENT_NEW,
            )
        }
    if status is CommandResultStatus.EFFECT_REQUIRED:
        return CommandId.HELP_ABOUT, {
            "effect": CommandShellEffect(CommandShellEffectKind.SHOW_ABOUT)
        }
    if status is CommandResultStatus.PENDING:
        return CommandId.DOCUMENT_NEW, {
            "continuation": CommandContinuation(
                CommandContinuationKind.DOCUMENT_SWITCH,
                CommandId.DOCUMENT_NEW,
                "session-1",
                "token-1",
            )
        }
    return CommandId.DOCUMENT_NEW, {}


@pytest.mark.parametrize("status", list(CommandResultStatus))
def test_result_accepts_every_status_field_shape(status: CommandResultStatus) -> None:
    command_id, values = _valid_result_values(status)
    result = CommandResult(status, command_id, _snapshot(), **values)  # type: ignore[arg-type]
    assert result.status is status


def test_pending_result_may_also_carry_an_owner_error() -> None:
    continuation = CommandContinuation(
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandId.DOCUMENT_OPEN,
        "session-1",
        "token-1",
    )
    result = CommandResult(
        CommandResultStatus.PENDING,
        CommandId.DOCUMENT_OPEN,
        _snapshot(),
        error=CommandOwnerError("document", "child_pending", "diagnostic"),
        continuation=continuation,
    )
    assert result.error is not None


@pytest.mark.parametrize(
    "factory",
    [
        lambda: CommandResult(
            CommandResultStatus.EXECUTED,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
            error=_owner_error(),
        ),
        lambda: CommandResult(
            CommandResultStatus.DIALOG_CANCELLED,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
            dialog=CommandDialogRequest(
                CommandDialogKind.NEW_PROJECT_TARGET,
                CommandId.DOCUMENT_NEW,
            ),
        ),
        lambda: CommandResult(
            CommandResultStatus.REJECTED,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
        ),
        lambda: CommandResult(
            CommandResultStatus.OWNER_ERROR,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
            error=_owner_error(),
            effect=CommandShellEffect(CommandShellEffectKind.SHOW_ABOUT),
        ),
        lambda: CommandResult(
            CommandResultStatus.DIALOG_REQUIRED,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
        ),
        lambda: CommandResult(
            CommandResultStatus.EFFECT_REQUIRED,
            CommandId.HELP_ABOUT,
            _snapshot(),
        ),
        lambda: CommandResult(
            CommandResultStatus.PENDING,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
        ),
        lambda: CommandResult(
            CommandResultStatus.PENDING,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
            dialog=CommandDialogRequest(
                CommandDialogKind.NEW_PROJECT_TARGET,
                CommandId.DOCUMENT_NEW,
            ),
            continuation=CommandContinuation(
                CommandContinuationKind.DOCUMENT_SWITCH,
                CommandId.DOCUMENT_NEW,
                "session-1",
                "token-1",
            ),
        ),
    ],
)
def test_result_rejects_every_invalid_status_field_shape(factory) -> None:
    with pytest.raises(ValueError):
        factory()


def test_result_requires_command_id_consistency_for_dialog_effect_and_continuation() -> None:
    with pytest.raises(ValueError):
        CommandResult(
            CommandResultStatus.DIALOG_REQUIRED,
            CommandId.DOCUMENT_OPEN,
            _snapshot(),
            dialog=CommandDialogRequest(
                CommandDialogKind.NEW_PROJECT_TARGET,
                CommandId.DOCUMENT_NEW,
            ),
        )
    with pytest.raises(ValueError):
        CommandResult(
            CommandResultStatus.EFFECT_REQUIRED,
            CommandId.VIEW_THEME_DARK,
            _snapshot(),
            effect=CommandShellEffect(CommandShellEffectKind.SHOW_ABOUT),
        )
    with pytest.raises(ValueError):
        CommandResult(
            CommandResultStatus.PENDING,
            CommandId.DOCUMENT_OPEN,
            _snapshot(),
            continuation=CommandContinuation(
                CommandContinuationKind.DOCUMENT_SWITCH,
                CommandId.DOCUMENT_NEW,
                "session-1",
                "token-1",
            ),
        )


def test_result_strictly_validates_top_level_types() -> None:
    with pytest.raises(TypeError):
        CommandResult("executed", CommandId.DOCUMENT_NEW, _snapshot())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandResult(CommandResultStatus.EXECUTED, "document.new", _snapshot())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandResult(
            CommandResultStatus.EXECUTED,
            CommandId.DOCUMENT_NEW,
            object(),  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        CommandResult(
            CommandResultStatus.REJECTED,
            CommandId.DOCUMENT_NEW,
            _snapshot(),
            error=object(),  # type: ignore[arg-type]
        )


def test_export_protocol_signatures_are_exact() -> None:
    for property_name in ("session_id", "project_id", "timeline_id"):
        value = CommandExportPort.__dict__[property_name]
        assert isinstance(value, property)
        assert tuple(inspect.signature(value.fget).parameters) == ("self",)

    observe = inspect.signature(CommandExportPort.observe)
    assert tuple(observe.parameters) == ("self",)
    start = inspect.signature(CommandExportPort.start)
    assert tuple(start.parameters) == ("self", "target", "replace_existing")
    assert start.parameters["target"].kind is inspect.Parameter.KEYWORD_ONLY
    assert (
        start.parameters["replace_existing"].kind
        is inspect.Parameter.KEYWORD_ONLY
    )
    assert tuple(inspect.signature(CommandExportPort.cancel).parameters) == (
        "self",
    )
    assert tuple(inspect.signature(CommandExportPort.retry).parameters) == (
        "self",
    )


def test_context_provider_declares_only_resolve_with_the_contract_signature() -> None:
    public_members = {
        name
        for name in CommandRouterContextProvider.__dict__
        if not name.startswith("_")
    }
    assert public_members == {"resolve"}
    assert tuple(
        inspect.signature(CommandRouterContextProvider.resolve).parameters
    ) == ("self",)


def test_route_context_accepts_actual_owner_types_without_cross_owner_preflight() -> None:
    scenario = make_scenario()
    preview = AVPreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        clock=FakePlaybackClock(),
    )
    editing = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        av_preview=preview,
    )
    export = _ExportPort()
    context = CommandRouteContext(
        document_session=_document_session(),
        timeline_editing=editing,
        preview=preview,
        export=export,
        interaction=_interaction(),
    )
    assert context.timeline_editing is editing
    assert context.preview is preview
    assert context.export is export
    assert export.calls == []


@pytest.mark.parametrize(
    "values",
    [
        {"document_session": object()},
        {"timeline_editing": object()},
        {"preview": object()},
        {"interaction": object()},
    ],
)
def test_route_context_strictly_validates_concrete_owner_types(values) -> None:
    arguments = {
        "document_session": _document_session(),
        "timeline_editing": None,
        "preview": None,
        "export": None,
        "interaction": _interaction(),
    }
    arguments.update(values)
    with pytest.raises(TypeError):
        CommandRouteContext(**arguments)


class _BlankExportIdentity(_ExportPort):
    @property
    def project_id(self) -> str:
        return " "


class _NonCallableObserve(_ExportPort):
    observe = None  # type: ignore[assignment]


class _WrongStartSignature(_ExportPort):
    def start(self) -> CommandOwnerError | None:  # type: ignore[override]
        return None


@pytest.mark.parametrize(
    ("export", "expected"),
    [
        (object(), TypeError),
        (_BlankExportIdentity(), ValueError),
        (_NonCallableObserve(), TypeError),
        (_WrongStartSignature(), TypeError),
    ],
)
def test_route_context_rejects_invalid_narrow_export_shapes(
    export: object,
    expected: type[Exception],
) -> None:
    with pytest.raises(expected):
        _context(export)


def test_router_module_has_no_forbidden_imports_or_public_annotations() -> None:
    source = Path(command_router.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    imported_modules.update(
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    )
    assert not any(
        module == "av"
        or module.startswith("PySide6")
        or module.startswith("movix.export")
        or module.startswith("movix.ui.qt")
        for module in imported_modules
    )
    assert "ProjectStorageError" not in source
    assert "ProjectStoragePort" not in source
    for forbidden in (
        "ExportCoordinator",
        "ExportState",
        "ExportStatus",
        "ExportRequest",
        "ExportReceipt",
    ):
        assert forbidden not in source

    annotation_text = " ".join(
        str(annotation)
        for value in command_router.__dict__.values()
        if inspect.isclass(value) and value.__module__ == command_router.__name__
        for annotation in inspect.get_annotations(value).values()
    )
    for forbidden in (
        "ExportCoordinator",
        "ExportState",
        "ExportStatus",
        "ExportRequest",
        "ExportReceipt",
        "PySide6",
        "PyAV",
        "QWidget",
        "QAction",
    ):
        assert forbidden not in annotation_text


def test_command_router_has_only_the_authorized_internal_runtime_surface() -> None:
    constructor = inspect.signature(CommandRouter.__init__)
    assert tuple(constructor.parameters) == (
        "self",
        "command_state",
        "context_provider",
    )
    assert all(
        constructor.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        for name in ("command_state", "context_provider")
    )
    assert tuple(inspect.signature(CommandRouter.snapshot).parameters) == ("self",)
    assert tuple(inspect.signature(CommandRouter.dispatch).parameters) == (
        "self",
        "invocation",
    )
    assert tuple(inspect.signature(CommandRouter.continue_pending).parameters) == (
        "self",
        "invocation",
    )
    assert tuple(inspect.signature(CommandRouter._fresh_projection).parameters) == (
        "self",
    )
    assert callable(CommandRouter.continue_pending)
    assert command_router.CommandRouter is CommandRouter
    assert app.CommandRouter is CommandRouter
    assert len(app.__all__) == len(set(app.__all__)) == 105


def test_command_router_constructor_validates_dependencies_without_resolving() -> None:
    class _NonCallableProvider:
        resolve = None

    class _RequiredArgumentProvider:
        def resolve(self, required: object) -> CommandRouteContext:
            raise AssertionError(required)

    coordinator = _command_state()
    provider = _ContextProvider()
    router = CommandRouter(
        command_state=coordinator,
        context_provider=provider,
    )
    assert router._command_state is coordinator
    assert router._context_provider is provider
    assert provider.calls == 0
    assert not hasattr(router, "__dict__")

    with pytest.raises(TypeError):
        CommandRouter(command_state=object(), context_provider=provider)  # type: ignore[arg-type]
    for invalid_provider in (
        object(),
        _NonCallableProvider(),
        _RequiredArgumentProvider(),
    ):
        with pytest.raises(TypeError):
            CommandRouter(
                command_state=coordinator,
                context_provider=invalid_provider,  # type: ignore[arg-type]
            )
    assert provider.calls == 0


def test_snapshot_rejects_provider_return_type_as_composition_error() -> None:
    provider = _ContextProvider(object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    with pytest.raises(TypeError):
        router.snapshot()
    assert provider.calls == 1


def test_snapshot_resolves_and_projects_afresh_without_revision_churn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _document_session()
    first_context = CommandRouteContext(
        session,
        None,
        None,
        None,
        _interaction(),
    )
    second_context = CommandRouteContext(
        session,
        None,
        None,
        None,
        _interaction(),
    )
    provider = _ContextProvider(first_context, second_context)
    coordinator = _command_state()
    project_calls: list[CommandStateCoordinator] = []
    original_project = CommandStateCoordinator.project

    def recording_project(self, **kwargs):
        project_calls.append(self)
        return original_project(self, **kwargs)

    monkeypatch.setattr(CommandStateCoordinator, "project", recording_project)
    router = CommandRouter(
        command_state=coordinator,
        context_provider=provider,
    )

    first = router.snapshot()
    second = router.snapshot()

    assert provider.calls == 2
    assert project_calls == [coordinator, coordinator]
    assert first_context is not second_context
    assert first.command_revision == second.command_revision == 0
    assert first.document_revision == second.document_revision == 0


def test_fresh_interaction_change_advances_command_revision() -> None:
    session = _document_session()
    visible = _interaction()
    hidden = replace(visible, media_panel_visible=False)
    provider = _ContextProvider(
        CommandRouteContext(session, None, None, None, visible),
        CommandRouteContext(session, None, None, None, hidden),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    first = router.snapshot()
    second = router.snapshot()

    assert first.state_for(CommandId.VIEW_MEDIA_PANEL).checked is True
    assert second.state_for(CommandId.VIEW_MEDIA_PANEL).checked is False
    assert second.command_revision == first.command_revision + 1


def test_fresh_selection_change_advances_command_revision() -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    unselected = replace(
        _interaction(),
        focus_scope=FocusScope.TIMELINE,
        selection=SelectionSummary(),
    )
    selected = replace(
        unselected,
        selection=SelectionSummary("clip-video-left"),
    )
    provider = _ContextProvider(
        _ready_context(
            session,
            timeline_editing=editing,
            interaction=unselected,
        ),
        _ready_context(
            session,
            timeline_editing=editing,
            interaction=selected,
        ),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    first = router.snapshot()
    second = router.snapshot()

    assert second.state_for(CommandId.EDIT_DELETE).enabled
    assert second.command_revision == first.command_revision + 1


def test_preview_projection_uses_only_the_three_command_observation_fields() -> None:
    session = _ready_session(linked=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
    )
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    first = router._fresh_projection()
    state = preview.state
    assert first.preview == PreviewCommandObservation(
        state.playback_status,
        state.requested_playing,
        state.video_time,
    )
    preview._state = replace(state, generation=state.generation + 1)
    generation_only = router.snapshot()
    preview._state = replace(preview.state, requested_playing=True)
    requested = router.snapshot()

    assert generation_only.command_revision == first.snapshot.command_revision
    assert requested.command_revision == generation_only.command_revision + 1
    assert tuple(field.name for field in fields(PreviewCommandObservation)) == (
        "playback_status",
        "requested_playing",
        "video_time",
    )


def test_export_observation_is_fresh_and_advances_execution_target_revision() -> None:
    session = _ready_session()
    editing = _editing_for(session)
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
    )
    context = _ready_context(
        session,
        timeline_editing=editing,
        export=export,
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    first = router.snapshot()
    export.observation = ExportCommandObservation("job-1", True, None, None)
    second = router.snapshot()

    assert export.calls == ["observe", "observe"]
    assert second.state_for(CommandId.EXPORT_CANCEL).enabled
    assert second.command_revision == first.command_revision + 1


def test_document_revision_alone_is_fresh_without_command_revision_change() -> None:
    session = _ready_session()
    editing = _editing_for(session)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    first = router.snapshot()
    session._state_revision += 1
    second = router.snapshot()

    assert second.document_revision == first.document_revision + 1
    assert second.command_revision == first.command_revision


@pytest.mark.parametrize("owner_name", ("editing", "preview", "export"))
def test_context_without_active_document_rejects_every_owner(
    owner_name: str,
) -> None:
    scenario = make_scenario()
    preview = AVPreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        clock=FakePlaybackClock(),
    )
    editing = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    values: dict[str, object | None] = {
        "timeline_editing": None,
        "preview": None,
        "export": None,
    }
    values[{"editing": "timeline_editing"}.get(owner_name, owner_name)] = {
        "editing": editing,
        "preview": preview,
        "export": _ExportPort(),
    }[owner_name]
    export = values["export"]
    context = CommandRouteContext(
        document_session=_document_session(),
        timeline_editing=values["timeline_editing"],  # type: ignore[arg-type]
        preview=values["preview"],  # type: ignore[arg-type]
        export=export,
        interaction=_interaction(),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    with pytest.raises(ValueError):
        router.snapshot()
    if isinstance(export, _ExportPort):
        assert export.calls == []


def test_ready_active_document_requires_timeline_editing_before_projection() -> None:
    session = _ready_session()
    valid = _ready_context(
        session,
        timeline_editing=_editing_for(session),
    )
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=None),
        valid,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(ValueError):
        router.snapshot()
    assert router.snapshot().command_revision == 0


@pytest.mark.parametrize(
    "status",
    (DocumentStatus.OPENING, DocumentStatus.SAVING, DocumentStatus.CLOSING),
)
def test_operation_status_allows_timeline_editing_to_be_temporarily_missing(
    status: DocumentStatus,
) -> None:
    session = _ready_session()
    session._status = status
    session._operation_id = "operation-2"
    context = _ready_context(session, timeline_editing=None)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    snapshot = router.snapshot()

    assert snapshot.session_id == session.state.session_id
    assert snapshot.document_revision == session.state.state_revision


@pytest.mark.parametrize("mismatch", ("project", "timeline", "editing_session"))
def test_timeline_editing_identity_mismatch_is_rejected_before_projection(
    mismatch: str,
) -> None:
    session = _ready_session()
    project = session.current_project
    state = session.state
    assert project is not None
    assert state.timeline_id is not None
    if mismatch == "project":
        other = make_scenario()
        editing = TimelineEditCoordinator(
            project=other.project,
            timeline_id=other.timeline.id,
        )
    elif mismatch == "timeline":
        other_timeline = project.create_timeline(
            name="Other",
            edit_rate=FrameRate(25, 1),
            timeline_id="timeline-other",
        )
        editing = TimelineEditCoordinator(
            project=project,
            timeline_id=other_timeline.id,
        )
    else:
        editing = TimelineEditCoordinator(
            project=project,
            timeline_id=state.timeline_id,
        )
    context = _ready_context(session, timeline_editing=editing)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    with pytest.raises(ValueError):
        router.snapshot()


def test_timeline_editing_preview_identity_must_match_context_preview() -> None:
    session = _ready_session()
    editing_preview = _preview_for(session)
    context_preview = _preview_for(session)
    editing = _editing_for(session, preview=editing_preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=context_preview,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    with pytest.raises(ValueError):
        router.snapshot()


@pytest.mark.parametrize("mismatch", ("project", "timeline"))
def test_preview_project_or_timeline_mismatch_is_rejected(
    mismatch: str,
) -> None:
    session = _ready_session()
    project = session.current_project
    assert project is not None
    editing = _editing_for(session)
    if mismatch == "project":
        other = make_scenario()
        preview = AVPreviewCoordinator(
            project=other.project,
            timeline_id=other.timeline.id,
            clock=FakePlaybackClock(),
        )
    else:
        other_timeline = project.create_timeline(
            name="Other",
            edit_rate=FrameRate(25, 1),
            timeline_id="timeline-other",
        )
        preview = AVPreviewCoordinator(
            project=project,
            timeline_id=other_timeline.id,
            clock=FakePlaybackClock(),
        )
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    with pytest.raises(ValueError):
        router.snapshot()


@pytest.mark.parametrize("mismatch", ("session_id", "project_id", "timeline_id"))
def test_export_identity_mismatch_is_rejected_without_observing(
    mismatch: str,
) -> None:
    session = _ready_session()
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    identities = {
        "session_id": state.session_id,
        "project_id": state.project_id,
        "timeline_id": state.timeline_id,
    }
    identities[mismatch] = f"wrong-{mismatch}"
    export = _ExportPort(**identities)
    context = _ready_context(
        session,
        timeline_editing=_editing_for(session),
        export=export,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    with pytest.raises(ValueError):
        router.snapshot()
    assert export.calls == []


@pytest.mark.parametrize(
    ("observation", "expected"),
    (
        (object(), TypeError),
        (ExportCommandObservation(None, False, None, "relative/out.mp4"), ValueError),
    ),
)
def test_export_observation_contract_violations_fail_before_projection(
    observation: object,
    expected: type[Exception],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def guard_resolve(*args, **kwargs):
        raise AssertionError("Path.resolve() must not interpret export output paths")

    monkeypatch.setattr(Path, "resolve", guard_resolve)
    session = _ready_session()
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
        observation=observation,
    )
    context = _ready_context(
        session,
        timeline_editing=_editing_for(session),
        export=export,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    with pytest.raises(expected):
        router.snapshot()
    assert export.calls == ["observe"]


def test_absolute_export_output_path_is_preserved_in_fresh_projection() -> None:
    session = _ready_session()
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    observation = ExportCommandObservation(
        None,
        False,
        None,
        str(_absolute("completed.mp4")),
    )
    export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
        observation=observation,
    )
    context = _ready_context(
        session,
        timeline_editing=_editing_for(session),
        export=export,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )

    projected = router._fresh_projection()

    assert projected.context is context
    assert projected.export is observation
    assert projected.snapshot.state_for(CommandId.EXPORT_OPEN_OUTPUT).enabled


def test_composition_failure_does_not_advance_command_revision() -> None:
    session = _ready_session()
    editing = _editing_for(session)
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    valid_export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
    )
    invalid_export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
        observation=ExportCommandObservation(
            None,
            False,
            None,
            "relative/out.mp4",
        ),
    )
    valid_context = _ready_context(
        session,
        timeline_editing=editing,
        export=valid_export,
    )
    invalid_context = _ready_context(
        session,
        timeline_editing=editing,
        export=invalid_export,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(
            valid_context,
            invalid_context,
            valid_context,
        ),
    )

    first = router.snapshot()
    with pytest.raises(ValueError):
        router.snapshot()
    repeated = router.snapshot()

    assert first.command_revision == repeated.command_revision == 0


def test_snapshot_reads_only_projection_surfaces_and_mutates_no_owner() -> None:
    session = _ready_session(linked=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)
    state = session.state
    project = session.current_project
    editing_session = session.timeline_edit_session
    assert project is not None
    assert editing_session is not None
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
    )
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        export=export,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=_ContextProvider(context),
    )
    document_before = session.state
    project_before = project.to_dict()
    history_before = editing_session.history
    preview_before = preview.state

    snapshot = router.snapshot()

    assert snapshot.session_id == state.session_id
    assert session.state == document_before
    assert project.to_dict() == project_before
    assert editing_session.history == history_before
    assert preview.state is preview_before
    assert export.calls == ["observe"]
    runtime_source = inspect.getsource(CommandRouter._fresh_projection)
    for forbidden_call in (
        ".new_project(",
        ".open_project(",
        ".save_project(",
        ".save_project_as(",
        ".close_project(",
        ".exit_application(",
        ".undo(",
        ".redo(",
        ".play(",
        ".pause(",
        ".seek(",
        ".start(",
        ".cancel(",
        ".retry(",
    ):
        assert forbidden_call not in runtime_source


_GATE_HIDDEN_COMMANDS = frozenset(
    {
        CommandId.DOCUMENT_OPEN_RECENT,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
        CommandId.PLAYBACK_PREVIOUS_FRAME,
        CommandId.PLAYBACK_NEXT_FRAME,
    }
)


def _gate_snapshot(
    *,
    session_id: str | None = "session-1",
    document_revision: int = 3,
    command_revision: int = 5,
    disabled_command: CommandId | None = None,
    disabled_reason: CommandReasonCode = CommandReasonCode.MODAL_ACTIVE,
) -> CommandStateSnapshot:
    states: list[CommandState] = []
    for command_id in CommandId:
        if command_id in _GATE_HIDDEN_COMMANDS:
            states.append(
                CommandState(
                    command_id,
                    False,
                    CommandReasonCode.FEATURE_UNAVAILABLE,
                    None,
                    False,
                    None,
                )
            )
            continue
        disabled = command_id is disabled_command
        states.append(
            CommandState(
                command_id,
                not disabled,
                disabled_reason if disabled else None,
                None,
                True,
                False if command_id in _CHECKABLE_COMMANDS else None,
            )
        )
    return CommandStateSnapshot(
        session_id,
        document_revision,
        command_revision,
        tuple(states),
    )


def _gate_invocation(
    command_id: CommandId,
    snapshot: CommandStateSnapshot,
    *,
    payload: CommandPayload = None,
    continuation_id: str | None = None,
) -> CommandInvocation:
    return CommandInvocation(
        command_id,
        snapshot.session_id,
        snapshot.document_revision,
        snapshot.command_revision,
        payload,
        continuation_id,
    )


_VISIBLE_ROUTE_CASES = (
    (CommandId.DOCUMENT_NEW, "document", "document_new", None),
    (CommandId.DOCUMENT_OPEN, "document", "document_open", None),
    (CommandId.DOCUMENT_CLOSE, "document", "document_close", None),
    (CommandId.DOCUMENT_SAVE, "document", "document_save", None),
    (CommandId.DOCUMENT_SAVE_AS, "document", "document_save_as", None),
    (
        CommandId.APPLICATION_EXIT,
        "document",
        "application_exit",
        CommandShellEffectKind.CLOSE_APPLICATION,
    ),
    (CommandId.EDIT_UNDO, "editing", "edit_undo", None),
    (CommandId.EDIT_REDO, "editing", "edit_redo", None),
    (CommandId.EDIT_SPLIT, "editing", "edit_split", None),
    (CommandId.EDIT_DELETE, "editing", "edit_delete", None),
    (
        CommandId.VIEW_MEDIA_PANEL,
        "shell",
        "view_media_panel",
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
    ),
    (
        CommandId.VIEW_THEME_LIGHT,
        "shell",
        "view_theme_light",
        CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
    ),
    (
        CommandId.VIEW_THEME_DARK,
        "shell",
        "view_theme_dark",
        CommandShellEffectKind.ACTIVATE_DARK_THEME,
    ),
    (CommandId.PLAYBACK_TOGGLE, "preview", "playback_toggle", None),
    (CommandId.PLAYBACK_BEGIN, "preview", "playback_begin", None),
    (CommandId.PLAYBACK_RETRY, "preview", "playback_retry", None),
    (
        CommandId.EXPORT_OPEN_PANEL,
        "shell",
        "export_open_panel",
        CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
    ),
    (CommandId.EXPORT_START, "export", "export_start", None),
    (CommandId.EXPORT_CANCEL, "export", "export_cancel", None),
    (CommandId.EXPORT_RETRY, "export", "export_retry", None),
    (
        CommandId.EXPORT_OPEN_OUTPUT,
        "export",
        "export_open_output",
        CommandShellEffectKind.OPEN_OUTPUT,
    ),
    (
        CommandId.HELP_ABOUT,
        "shell",
        "help_about",
        CommandShellEffectKind.SHOW_ABOUT,
    ),
)


def test_private_route_classification_is_complete_ordered_and_fixed() -> None:
    routes = command_router._COMMAND_ROUTES
    assert len(routes) == 28
    assert tuple(route.command_id for route in routes) == tuple(CommandId)
    assert len({route.command_id for route in routes}) == 28
    assert sum(route.visible for route in routes) == 22
    assert {
        route.command_id for route in routes if not route.visible
    } == _GATE_HIDDEN_COMMANDS
    for route in routes:
        assert command_router._route_for(route.command_id) is route
        if route.visible:
            assert route.owner is not None
            assert route.target is not None
            assert not callable(route.target)
        else:
            assert route.owner is None
            assert route.target is None
            assert route.effect_kind is None
            assert route.payload_types == ()
    with pytest.raises(FrozenInstanceError):
        routes[0].visible = False


@pytest.mark.parametrize(
    ("command_id", "owner", "target", "effect_kind"),
    _VISIBLE_ROUTE_CASES,
)
def test_each_visible_route_has_the_exact_internal_execution_classification(
    command_id: CommandId,
    owner: str,
    target: str,
    effect_kind: CommandShellEffectKind | None,
) -> None:
    route = command_router._route_for(command_id)
    assert route.visible
    assert route.owner.value == owner
    assert route.target.value == target
    assert route.effect_kind is effect_kind


def test_private_kernel_names_stay_out_of_the_public_entrypoint() -> None:
    private_names = (
        "_FreshCommandProjection",
        "_DocumentContinuationRecord",
        "_CommandRouteOwner",
        "_CommandRouteTarget",
        "_CommandRoute",
        "_COMMAND_ROUTES",
        "_COMMAND_IDS",
        "_ROUTER_OWNER",
        "_COMMAND_STATE_STALE_CODE",
        "_COMMAND_CONTINUATION_INVALID_CODE",
        "_COMMAND_PAYLOAD_INVALID_CODE",
        "_CommandGateOutcome",
        "_route_for",
        "_shell_effect_result",
        "_dispatch_invocation_gate",
        "_continuation_invocation_gate",
        "_normalize_project_name",
        "_stale_result",
        "_payload_rejection",
        "_router_rejection",
        "_router_error_result",
        "_dialog_cancelled_result",
        "_validate_context_provider",
        "_validate_fresh_owner_identity",
        "_observe_preview",
        "_observe_export",
    )
    assert all(hasattr(command_router, name) for name in private_names)
    assert all(name not in app.__all__ for name in private_names)
    assert all(not hasattr(app, name) for name in private_names)
    for name in ("_continuation_registry", "_used_continuation_ids"):
        assert name not in app.__all__
        assert not hasattr(app, name)
    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert hasattr(command_router, "CommandRouter")
    assert app.CommandRouter is command_router.CommandRouter


@pytest.mark.parametrize(
    ("session_id", "command_revision"),
    (("session-2", 5), ("session-1", 6)),
)
def test_dispatch_gate_rejects_only_stale_session_or_command_revision(
    session_id: str,
    command_revision: int,
) -> None:
    snapshot = _gate_snapshot()
    invocation = CommandInvocation(
        CommandId.DOCUMENT_NEW,
        session_id,
        99,
        command_revision,
        payload=CommandDialogCancelledPayload(
            CommandDialogKind.NEW_PROJECT_TARGET
        ),
        continuation_id="token-1",
    )
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert not outcome.passed
    assert outcome.result is not None
    assert outcome.result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert outcome.result.snapshot is snapshot
    assert outcome.result.error is not None
    assert outcome.result.error.owner == "router"
    assert outcome.result.error.code == "command_state_stale"
    assert outcome.result.dialog is None
    assert outcome.result.effect is None
    assert outcome.result.continuation is None


def test_document_revision_alone_never_makes_dispatch_stale() -> None:
    snapshot = _gate_snapshot(document_revision=20)
    invocation = _gate_invocation(CommandId.DOCUMENT_NEW, snapshot)
    invocation = replace(invocation, document_revision=19)
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert outcome.passed
    assert outcome.result is None


def test_dispatch_token_precedes_cancel_state_and_payload_gates() -> None:
    snapshot = _gate_snapshot(
        disabled_command=CommandId.DOCUMENT_NEW,
        disabled_reason=CommandReasonCode.MODAL_ACTIVE,
    )
    invocation = _gate_invocation(
        CommandId.DOCUMENT_NEW,
        snapshot,
        payload=CommandDialogCancelledPayload(
            CommandDialogKind.NEW_PROJECT_TARGET
        ),
        continuation_id="token-1",
    )
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert outcome.result is not None
    assert outcome.result.status is CommandResultStatus.REJECTED
    assert outcome.result.snapshot is snapshot
    assert outcome.result.error is not None
    assert outcome.result.error.code == "command_continuation_invalid"


_CANCEL_CASES = tuple(
    (
        kind,
        command_id,
        (kind, command_id) in _DIALOG_CASES,
    )
    for kind in CommandDialogKind
    for command_id in CommandId
)


@pytest.mark.parametrize(("kind", "command_id", "valid"), _CANCEL_CASES)
def test_every_legal_and_illegal_dialog_cancel_mapping(
    kind: CommandDialogKind,
    command_id: CommandId,
    valid: bool,
) -> None:
    snapshot = _gate_snapshot()
    invocation = _gate_invocation(
        command_id,
        snapshot,
        payload=CommandDialogCancelledPayload(kind),
    )
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert outcome.result is not None
    assert outcome.result.snapshot is snapshot
    if valid:
        assert outcome.result.status is CommandResultStatus.DIALOG_CANCELLED
        assert outcome.result.error is None
        assert outcome.result.dialog is None
        assert outcome.result.effect is None
        assert outcome.result.continuation is None
        return
    assert outcome.result.status is CommandResultStatus.REJECTED
    assert outcome.result.error is not None
    expected = (
        "feature_unavailable"
        if command_id in _GATE_HIDDEN_COMMANDS
        else "command_payload_invalid"
    )
    assert outcome.result.error.code == expected


def test_stale_precedes_a_legal_dialog_cancel() -> None:
    snapshot = _gate_snapshot()
    invocation = _gate_invocation(
        CommandId.DOCUMENT_OPEN,
        snapshot,
        payload=CommandDialogCancelledPayload(
            CommandDialogKind.OPEN_PROJECT_PATH
        ),
    )
    invocation = replace(invocation, session_id="old-session")
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert outcome.result is not None
    assert outcome.result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert outcome.result.snapshot is snapshot


def test_invalid_cancel_reaches_a_fresh_disabled_reason() -> None:
    snapshot = _gate_snapshot(
        disabled_command=CommandId.DOCUMENT_SAVE,
        disabled_reason=CommandReasonCode.DOCUMENT_CLEAN,
    )
    invocation = _gate_invocation(
        CommandId.DOCUMENT_SAVE,
        snapshot,
        payload=CommandDialogCancelledPayload(
            CommandDialogKind.OPEN_PROJECT_PATH
        ),
    )
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert outcome.result is not None
    assert outcome.result.snapshot is snapshot
    assert outcome.result.error is not None
    assert outcome.result.error.code == "document_clean"


@pytest.mark.parametrize(
    ("command_id", "disabled_reason", "expected_code"),
    (
        (
            CommandId.DOCUMENT_OPEN_RECENT,
            None,
            "feature_unavailable",
        ),
        (
            CommandId.EDIT_UNDO,
            CommandReasonCode.NOTHING_TO_UNDO,
            "nothing_to_undo",
        ),
    ),
)
def test_hidden_or_disabled_state_precedes_a_wrong_payload(
    command_id: CommandId,
    disabled_reason: CommandReasonCode | None,
    expected_code: str,
) -> None:
    snapshot = _gate_snapshot(
        disabled_command=command_id if disabled_reason is not None else None,
        disabled_reason=(
            disabled_reason
            if disabled_reason is not None
            else CommandReasonCode.MODAL_ACTIVE
        ),
    )
    invocation = _gate_invocation(
        command_id,
        snapshot,
        payload=NewProjectCommandPayload(_absolute("wrong.movix"), False),
    )
    outcome = command_router._dispatch_invocation_gate(invocation, snapshot)
    assert outcome.result is not None
    assert outcome.result.snapshot is snapshot
    assert outcome.result.error is not None
    assert outcome.result.error.code == expected_code


_PAYLOAD_ROUTE_CASES = (
    (
        CommandId.DOCUMENT_NEW,
        (
            None,
            NewProjectCommandPayload(_absolute("new.movix"), False),
            SaveAsCommandPayload(_absolute("save.movix"), False, 3),
            CommandDialogCancelledPayload(
                CommandDialogKind.NEW_PROJECT_TARGET
            ),
        ),
        OpenProjectCommandPayload(_absolute("open.movix")),
    ),
    (
        CommandId.DOCUMENT_OPEN,
        (
            None,
            OpenProjectCommandPayload(_absolute("open.movix")),
            SaveAsCommandPayload(_absolute("save.movix"), False, 3),
            CommandDialogCancelledPayload(
                CommandDialogKind.OPEN_PROJECT_PATH
            ),
        ),
        NewProjectCommandPayload(_absolute("new.movix"), False),
    ),
    (
        CommandId.DOCUMENT_CLOSE,
        (
            None,
            CloseProjectCommandPayload(DocumentDirtyAction.DISCARD, 3),
            SaveAsCommandPayload(_absolute("save.movix"), False, 3),
            CommandDialogCancelledPayload(CommandDialogKind.DOCUMENT_DIRTY),
        ),
        OpenProjectCommandPayload(_absolute("open.movix")),
    ),
    (
        CommandId.DOCUMENT_SAVE,
        (
            None,
            SaveAsCommandPayload(_absolute("save.movix"), False, 3),
            CommandDialogCancelledPayload(CommandDialogKind.SAVE_AS_TARGET),
        ),
        NewProjectCommandPayload(_absolute("new.movix"), False),
    ),
    (
        CommandId.DOCUMENT_SAVE_AS,
        (
            None,
            SaveAsCommandPayload(_absolute("save.movix"), False, 3),
            CommandDialogCancelledPayload(CommandDialogKind.SAVE_AS_TARGET),
        ),
        OpenProjectCommandPayload(_absolute("open.movix")),
    ),
    (
        CommandId.APPLICATION_EXIT,
        (
            None,
            ExitApplicationCommandPayload(),
            SaveAsCommandPayload(_absolute("save.movix"), False, 3),
            CommandDialogCancelledPayload(CommandDialogKind.EXIT_EXPORT),
        ),
        NewProjectCommandPayload(_absolute("new.movix"), False),
    ),
    (
        CommandId.EXPORT_START,
        (
            None,
            ExportStartCommandPayload(_absolute("output.mp4"), False),
            CommandDialogCancelledPayload(CommandDialogKind.EXPORT_TARGET),
        ),
        NewProjectCommandPayload(_absolute("new.movix"), False),
    ),
)


@pytest.mark.parametrize(
    ("command_id", "allowed_payloads", "wrong_payload"),
    _PAYLOAD_ROUTE_CASES,
)
def test_seven_payload_routes_have_exact_closed_static_shapes(
    command_id: CommandId,
    allowed_payloads: tuple[CommandPayload, ...],
    wrong_payload: CommandPayload,
) -> None:
    snapshot = _gate_snapshot()
    route = command_router._route_for(command_id)
    assert route.payload_types == tuple(
        type(payload) for payload in allowed_payloads if payload is not None
    )
    for payload in allowed_payloads:
        outcome = command_router._dispatch_invocation_gate(
            _gate_invocation(command_id, snapshot, payload=payload),
            snapshot,
        )
        if isinstance(payload, CommandDialogCancelledPayload):
            assert outcome.result is not None
            assert outcome.result.status is CommandResultStatus.DIALOG_CANCELLED
        else:
            assert outcome.passed
    rejected = command_router._dispatch_invocation_gate(
        _gate_invocation(command_id, snapshot, payload=wrong_payload),
        snapshot,
    )
    assert rejected.result is not None
    assert rejected.result.snapshot is snapshot
    assert rejected.result.error is not None
    assert rejected.result.error.code == "command_payload_invalid"


_PAYLOAD_COMMANDS = frozenset(case[0] for case in _PAYLOAD_ROUTE_CASES)
_NONE_ONLY_VISIBLE_COMMANDS = tuple(
    command_id
    for command_id in CommandId
    if command_id not in _GATE_HIDDEN_COMMANDS
    and command_id not in _PAYLOAD_COMMANDS
)


@pytest.mark.parametrize("command_id", _NONE_ONLY_VISIBLE_COMMANDS)
def test_every_other_visible_route_accepts_only_none_payload(
    command_id: CommandId,
) -> None:
    snapshot = _gate_snapshot()
    accepted = command_router._dispatch_invocation_gate(
        _gate_invocation(command_id, snapshot),
        snapshot,
    )
    assert accepted.passed
    rejected = command_router._dispatch_invocation_gate(
        _gate_invocation(
            command_id,
            snapshot,
            payload=NewProjectCommandPayload(_absolute("wrong.movix"), False),
        ),
        snapshot,
    )
    assert rejected.result is not None
    assert rejected.result.snapshot is snapshot
    assert rejected.result.error is not None
    assert rejected.result.error.code == "command_payload_invalid"


@pytest.mark.parametrize(
    ("filename", "expected"),
    (
        ("My Edit.movix", "My Edit"),
        ("Archive.movix.MOVIX", "Archive.movix"),
        ("UnchangedCase.MOVIX", "UnchangedCase"),
    ),
)
def test_new_project_name_removes_only_the_final_case_insensitive_suffix(
    filename: str,
    expected: str,
) -> None:
    snapshot = _gate_snapshot()
    payload = NewProjectCommandPayload(_absolute(filename), False)
    outcome = command_router._dispatch_invocation_gate(
        _gate_invocation(CommandId.DOCUMENT_NEW, snapshot, payload=payload),
        snapshot,
    )
    assert outcome.passed
    assert outcome.project_name == expected
    assert not hasattr(payload, "project_name")


@pytest.mark.parametrize("filename", (".movix", ".MOVIX"))
def test_empty_new_project_basename_is_a_structured_payload_rejection(
    filename: str,
) -> None:
    snapshot = _gate_snapshot()
    payload = NewProjectCommandPayload(_absolute(filename), False)
    outcome = command_router._dispatch_invocation_gate(
        _gate_invocation(CommandId.DOCUMENT_NEW, snapshot, payload=payload),
        snapshot,
    )
    assert not outcome.passed
    assert outcome.project_name is None
    assert outcome.result is not None
    assert outcome.result.status is CommandResultStatus.REJECTED
    assert outcome.result.snapshot is snapshot
    assert outcome.result.error is not None
    assert outcome.result.error.owner == "router"
    assert outcome.result.error.code == "command_payload_invalid"


def test_continuation_structure_gate_has_the_fixed_priority_and_no_state_gate() -> None:
    snapshot = _gate_snapshot()
    payload = NewProjectCommandPayload(_absolute("new.movix"), False)

    stale = _gate_invocation(CommandId.DOCUMENT_NEW, snapshot, payload=payload)
    stale = replace(stale, session_id="old-session")
    stale_outcome = command_router._continuation_invocation_gate(stale, snapshot)
    assert stale_outcome.result is not None
    assert stale_outcome.result.snapshot is snapshot
    assert stale_outcome.result.error is not None
    assert stale_outcome.result.error.code == "command_state_stale"

    missing = _gate_invocation(
        CommandId.DOCUMENT_NEW,
        snapshot,
        payload=payload,
    )
    missing_outcome = command_router._continuation_invocation_gate(
        missing,
        snapshot,
    )
    assert missing_outcome.result is not None
    assert missing_outcome.result.error is not None
    assert missing_outcome.result.error.code == "command_continuation_invalid"

    token_with_payload = replace(missing, continuation_id="token-1")
    payload_outcome = command_router._continuation_invocation_gate(
        token_with_payload,
        snapshot,
    )
    assert payload_outcome.result is not None
    assert payload_outcome.result.error is not None
    assert payload_outcome.result.error.code == "command_payload_invalid"

    hidden_with_token = _gate_invocation(
        CommandId.DOCUMENT_OPEN_RECENT,
        snapshot,
        continuation_id="token-1",
    )
    passed = command_router._continuation_invocation_gate(
        hidden_with_token,
        snapshot,
    )
    assert passed.passed
    assert passed.result is None


def test_dispatch_gate_is_stateless_and_reusable_for_snapshot_a_and_b() -> None:
    snapshot_a = _gate_snapshot()
    invocation = _gate_invocation(CommandId.DOCUMENT_NEW, snapshot_a)
    states_before = snapshot_a.states

    first = command_router._dispatch_invocation_gate(invocation, snapshot_a)
    repeated = command_router._dispatch_invocation_gate(invocation, snapshot_a)
    assert first.passed and repeated.passed
    assert first is not repeated
    assert snapshot_a.states is states_before

    revision_b = _gate_snapshot(command_revision=6)
    stale = command_router._dispatch_invocation_gate(invocation, revision_b)
    assert stale.result is not None
    assert stale.result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert stale.result.snapshot is revision_b

    document_b = _gate_snapshot(document_revision=4)
    document_fresh = command_router._dispatch_invocation_gate(
        invocation,
        document_b,
    )
    assert document_fresh.passed

    disabled_b = _gate_snapshot(
        disabled_command=CommandId.DOCUMENT_NEW,
        disabled_reason=CommandReasonCode.MODAL_ACTIVE,
    )
    disabled = command_router._dispatch_invocation_gate(
        invocation,
        disabled_b,
    )
    assert disabled.result is not None
    assert disabled.result.snapshot is disabled_b
    assert disabled.result.error is not None
    assert disabled.result.error.code == "modal_active"

    wrong_payload = replace(
        invocation,
        payload=OpenProjectCommandPayload(_absolute("open.movix")),
    )
    revalidated = command_router._dispatch_invocation_gate(
        wrong_payload,
        snapshot_a,
    )
    assert revalidated.result is not None
    assert revalidated.result.snapshot is snapshot_a
    assert revalidated.result.error is not None
    assert revalidated.result.error.code == "command_payload_invalid"


def test_private_result_helpers_build_exact_structured_results() -> None:
    snapshot = _gate_snapshot()
    invocation = _gate_invocation(CommandId.DOCUMENT_NEW, snapshot)
    stale = command_router._router_error_result(
        CommandResultStatus.COMMAND_STATE_STALE,
        invocation,
        snapshot,
        command_router._COMMAND_STATE_STALE_CODE,
        "diagnostic only",
    )
    continuation = command_router._router_rejection(
        invocation,
        snapshot,
        command_router._COMMAND_CONTINUATION_INVALID_CODE,
        "diagnostic only",
    )
    payload = command_router._payload_rejection(invocation, snapshot)
    cancelled = command_router._dialog_cancelled_result(invocation, snapshot)
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert stale.error is not None
    assert stale.error.code == "command_state_stale"
    assert continuation.error is not None
    assert continuation.error.code == "command_continuation_invalid"
    assert payload.error is not None
    assert payload.error.code == "command_payload_invalid"
    assert cancelled.status is CommandResultStatus.DIALOG_CANCELLED
    for result in (stale, continuation, payload):
        assert result.snapshot is snapshot
        assert result.error is not None
        assert result.error.owner == "router"
        assert result.dialog is None
        assert result.effect is None
        assert result.continuation is None
    assert cancelled.snapshot is snapshot
    assert cancelled.error is None
    assert cancelled.dialog is None
    assert cancelled.effect is None
    assert cancelled.continuation is None


def test_private_gates_cannot_resolve_context_or_call_any_owner() -> None:
    dispatch_signature = inspect.signature(
        command_router._dispatch_invocation_gate
    )
    continuation_signature = inspect.signature(
        command_router._continuation_invocation_gate
    )
    assert tuple(dispatch_signature.parameters) == ("invocation", "snapshot")
    assert tuple(continuation_signature.parameters) == (
        "invocation",
        "snapshot",
    )
    kernel_source = "\n".join(
        (
            inspect.getsource(command_router._dispatch_invocation_gate),
            inspect.getsource(command_router._continuation_invocation_gate),
            inspect.getsource(command_router._stale_result),
            inspect.getsource(command_router._router_error_result),
        )
    )
    for forbidden_call in (
        ".resolve(",
        ".project(",
        ".observe(",
        ".start(",
        ".cancel(",
        ".retry(",
        ".undo(",
        ".redo(",
        ".play(",
        ".pause(",
        ".seek(",
    ):
        assert forbidden_call not in kernel_source


def _no_document_context(
    session: DocumentSession,
    *,
    interaction: CommandInteractionContext | None = None,
) -> CommandRouteContext:
    return CommandRouteContext(
        session,
        None,
        None,
        None,
        _interaction() if interaction is None else interaction,
    )


@pytest.mark.parametrize("invocation", (None, {}, object()))
def test_dispatch_requires_command_invocation_before_resolving(
    invocation: object,
) -> None:
    provider = _ContextProvider()
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError):
        router.dispatch(invocation)  # type: ignore[arg-type]

    assert provider.calls == 0


@pytest.mark.parametrize(
    ("session_id", "command_revision"),
    (("stale-session", 0), (None, 1)),
)
def test_dispatch_stale_identity_stops_after_snapshot_a(
    session_id: str | None,
    command_revision: int,
) -> None:
    session = _document_session()
    provider = _ContextProvider(_no_document_context(session))
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.HELP_ABOUT,
        session_id,
        99,
        command_revision,
    )

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert result.effect is None
    assert provider.calls == 1


def test_dispatch_ignores_document_revision_for_both_fresh_gates() -> None:
    session = _document_session()
    provider = _ContextProvider(
        _no_document_context(session),
        _no_document_context(session),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(CommandId.HELP_ABOUT, None, 99, 0)

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.snapshot.document_revision == 0
    assert provider.calls == 2


def test_dispatch_continuation_token_stops_after_snapshot_a() -> None:
    session = _document_session()
    provider = _ContextProvider(_no_document_context(session))
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.HELP_ABOUT,
        None,
        0,
        0,
        continuation_id="token-1",
    )

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_continuation_invalid"
    assert result.effect is None
    assert provider.calls == 1


def test_dispatch_legal_dialog_cancel_uses_only_snapshot_a() -> None:
    session = _document_session()
    provider = _ContextProvider(_no_document_context(session))
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.DOCUMENT_NEW,
        None,
        0,
        0,
        CommandDialogCancelledPayload(CommandDialogKind.NEW_PROJECT_TARGET),
    )

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.DIALOG_CANCELLED
    assert result.snapshot.session_id is None
    assert result.snapshot.command_revision == 0
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert provider.calls == 1


@pytest.mark.parametrize(
    ("command_id", "interaction", "expected_code"),
    (
        (
            CommandId.DOCUMENT_OPEN_RECENT,
            _interaction(),
            "feature_unavailable",
        ),
        (
            CommandId.HELP_ABOUT,
            replace(_interaction(), modal_active=True),
            "modal_active",
        ),
        (CommandId.HELP_ABOUT, _interaction(), "command_payload_invalid"),
    ),
)
def test_dispatch_illegal_cancel_obeys_state_then_payload_order(
    command_id: CommandId,
    interaction: CommandInteractionContext,
    expected_code: str,
) -> None:
    session = _document_session()
    provider = _ContextProvider(
        _no_document_context(session, interaction=interaction)
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        command_id,
        None,
        0,
        0,
        CommandDialogCancelledPayload(CommandDialogKind.NEW_PROJECT_TARGET),
    )

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == expected_code
    assert result.effect is None
    assert provider.calls == 1


@pytest.mark.parametrize(
    "payload",
    (
        None,
        NewProjectCommandPayload(_absolute("hidden.movix"), False),
        CommandDialogCancelledPayload(CommandDialogKind.NEW_PROJECT_TARGET),
    ),
)
def test_dispatch_hidden_command_is_stably_feature_unavailable(
    payload: CommandPayload,
) -> None:
    session = _document_session()
    provider = _ContextProvider(_no_document_context(session))
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.DOCUMENT_OPEN_RECENT,
        None,
        0,
        0,
        payload,
    )

    result = router.dispatch(invocation)

    assert result.error is not None
    assert result.error.code == "feature_unavailable"
    assert result.effect is None
    assert provider.calls == 1


def test_dispatch_disabled_state_precedes_wrong_payload() -> None:
    session = _document_session()
    interaction = replace(_interaction(), modal_active=True)
    provider = _ContextProvider(
        _no_document_context(session, interaction=interaction)
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.HELP_ABOUT,
        None,
        0,
        0,
        NewProjectCommandPayload(_absolute("wrong.movix"), False),
    )

    result = router.dispatch(invocation)

    assert result.error is not None
    assert result.error.code == "modal_active"
    assert result.effect is None
    assert provider.calls == 1


def test_dispatch_wrong_payload_stops_before_snapshot_b() -> None:
    session = _document_session()
    provider = _ContextProvider(_no_document_context(session))
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.HELP_ABOUT,
        None,
        0,
        0,
        NewProjectCommandPayload(_absolute("wrong.movix"), False),
    )

    result = router.dispatch(invocation)

    assert result.error is not None
    assert result.error.code == "command_payload_invalid"
    assert result.effect is None
    assert provider.calls == 1


def test_dispatch_semantic_change_between_gates_returns_snapshot_b_stale() -> None:
    session = _ready_session()
    editing = _editing_for(session)
    state = session.state
    context_a = _ready_context(session, timeline_editing=editing)
    context_b = _ready_context(
        session,
        timeline_editing=editing,
        interaction=replace(_interaction(), media_panel_visible=False),
    )
    provider = _ContextProvider(context_a, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.VIEW_MEDIA_PANEL,
        state.session_id,
        state.state_revision,
        0,
    )

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.snapshot.command_revision == 1
    assert result.snapshot.state_for(CommandId.VIEW_MEDIA_PANEL).checked is False
    assert result.effect is None
    assert provider.calls == 2


def test_dispatch_snapshot_b_disabled_reason_wins_when_identity_is_still_fresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot_a = _gate_snapshot(
        session_id=None,
        document_revision=0,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=None,
        document_revision=0,
        command_revision=0,
        disabled_command=CommandId.VIEW_MEDIA_PANEL,
        disabled_reason=CommandReasonCode.MODAL_ACTIVE,
    )
    snapshots = iter((snapshot_a, snapshot_b))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    session = _document_session()
    provider = _ContextProvider(
        _no_document_context(session),
        _no_document_context(session),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(CommandId.VIEW_MEDIA_PANEL, None, 0, 0)
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.snapshot is snapshot_b
    assert result.error is not None
    assert result.error.code == "modal_active"
    assert result.effect is None
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("command_id", "field_name", "visible"),
    (
        (CommandId.VIEW_MEDIA_PANEL, "media_panel_visible", False),
        (CommandId.VIEW_MEDIA_PANEL, "media_panel_visible", True),
        (CommandId.EXPORT_OPEN_PANEL, "export_panel_visible", False),
        (CommandId.EXPORT_OPEN_PANEL, "export_panel_visible", True),
    ),
)
def test_dispatch_panel_effect_reads_target_from_fresh_context_b(
    command_id: CommandId,
    field_name: str,
    visible: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot_a = _gate_snapshot(
        session_id=None,
        document_revision=0,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=None,
        document_revision=0,
        command_revision=0,
    )
    snapshots = iter((snapshot_a, snapshot_b))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    session = _document_session()
    interaction_a = replace(_interaction(), **{field_name: not visible})
    interaction_b = replace(_interaction(), **{field_name: visible})
    context_a = _no_document_context(session, interaction=interaction_a)
    context_b = _no_document_context(session, interaction=interaction_b)
    provider = _ContextProvider(context_a, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(CommandInvocation(command_id, None, 0, 0))

    assert context_a is not context_b
    assert result.snapshot is snapshot_b
    assert result.effect is not None
    assert result.effect.target_visible is not visible
    assert provider.calls == 2


_SHELL_DISPATCH_CASES = (
    (
        CommandId.VIEW_MEDIA_PANEL,
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
        False,
    ),
    (
        CommandId.VIEW_THEME_LIGHT,
        CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
        None,
    ),
    (
        CommandId.VIEW_THEME_DARK,
        CommandShellEffectKind.ACTIVATE_DARK_THEME,
        None,
    ),
    (
        CommandId.EXPORT_OPEN_PANEL,
        CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
        True,
    ),
    (CommandId.HELP_ABOUT, CommandShellEffectKind.SHOW_ABOUT, None),
)


@pytest.mark.parametrize(
    ("command_id", "effect_kind", "target_visible"),
    _SHELL_DISPATCH_CASES,
)
def test_dispatch_five_shell_routes_return_exact_effect_result(
    command_id: CommandId,
    effect_kind: CommandShellEffectKind,
    target_visible: bool | None,
) -> None:
    session = _ready_session()
    editing = _editing_for(session)
    state = session.state
    context_a = _ready_context(session, timeline_editing=editing)
    context_b = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context_a, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(command_id, state.session_id, 91, 0)
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.command_id is command_id
    assert result.snapshot.session_id == state.session_id
    assert result.snapshot.document_revision == state.state_revision
    assert result.snapshot.command_revision == 0
    assert result.effect == CommandShellEffect(
        effect_kind,
        target_visible=target_visible,
    )
    assert result.error is result.dialog is result.continuation is None
    assert provider.calls == 2


def test_dispatch_uses_the_same_gate_twice_and_returns_snapshot_b(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _document_session()
    provider = _ContextProvider(
        _no_document_context(session),
        _no_document_context(session),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    snapshots: list[CommandStateSnapshot] = []
    original_gate = command_router._dispatch_invocation_gate

    def recording_gate(
        invocation: CommandInvocation,
        snapshot: CommandStateSnapshot,
    ):
        snapshots.append(snapshot)
        return original_gate(invocation, snapshot)

    monkeypatch.setattr(command_router, "_dispatch_invocation_gate", recording_gate)

    result = router.dispatch(
        CommandInvocation(CommandId.HELP_ABOUT, None, 0, 0)
    )

    assert len(snapshots) == 2
    assert snapshots[0] is not snapshots[1]
    assert result.snapshot is snapshots[1]
    assert provider.calls == 2


def test_dispatch_shell_routes_do_not_call_any_owner_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)
    state = session.state
    assert state.session_id is not None
    assert state.project_id is not None
    assert state.timeline_id is not None
    export = _ExportPort(
        session_id=state.session_id,
        project_id=state.project_id,
        timeline_id=state.timeline_id,
    )
    provider = _ContextProvider(
        _ready_context(
            session,
            timeline_editing=editing,
            preview=preview,
            export=export,
        ),
        _ready_context(
            session,
            timeline_editing=editing,
            preview=preview,
            export=export,
        ),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    mutation_calls: list[str] = []

    def forbidden(name: str):
        def record(*args, **kwargs):
            mutation_calls.append(name)
            raise AssertionError(f"unexpected owner mutation: {name}")

        return record

    for owner_type, method_names in (
        (
            DocumentSession,
            (
                "new_project",
                "open_project",
                "save_project",
                "save_project_as",
                "close_project",
                "exit_application",
            ),
        ),
        (
            TimelineEditCoordinator,
            ("undo", "redo", "apply_delete_intent", "apply_split_intent"),
        ),
        (AVPreviewCoordinator, ("play", "pause", "seek", "retry")),
    ):
        for method_name in method_names:
            monkeypatch.setattr(
                owner_type,
                method_name,
                forbidden(f"{owner_type.__name__}.{method_name}"),
            )

    result = router.dispatch(
        CommandInvocation(
            CommandId.HELP_ABOUT,
            state.session_id,
            state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert mutation_calls == []
    assert export.calls == ["observe", "observe"]
    assert provider.calls == 2


def test_application_exit_dispatch_replaces_the_old_route_checkpoint() -> None:
    session = _document_session()
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(CommandInvocation(CommandId.APPLICATION_EXIT, None, 0, 0))

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.effect == CommandShellEffect(
        CommandShellEffectKind.CLOSE_APPLICATION
    )
    assert session.state.status is DocumentStatus.CLOSED
    assert provider.calls == 3


def test_dispatch_export_start_dialog_uses_b_port_without_handler_or_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    events: list[str] = []
    export_a = _export_for(session, name="a", events=events)
    export_b = _export_for(session, name="b", events=events)
    snapshot_a = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=10,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=11,
        command_revision=0,
    )
    snapshots = iter((snapshot_a, snapshot_b))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export_a),
        _ready_context(session, timeline_editing=editing, export=export_b),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EXPORT_START,
            snapshot_a.session_id,
            snapshot_a.document_revision,
            snapshot_a.command_revision,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.snapshot is snapshot_b
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.EXPORT_TARGET,
        CommandId.EXPORT_START,
        suggested_path=None,
    )
    assert result.error is result.effect is result.continuation is None
    assert events == ["a.observe", "b.observe"]
    assert export_a.start_calls == export_b.start_calls == []
    assert provider.calls == 2


def test_dispatch_export_start_dialog_cancel_uses_only_snapshot_a_port() -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(session)
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export)
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EXPORT_START,
            session.state.session_id,
            session.state.state_revision,
            0,
            CommandDialogCancelledPayload(CommandDialogKind.EXPORT_TARGET),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_CANCELLED
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert export.calls == ["observe"]
    assert export.start_calls == []
    assert provider.calls == 1


@pytest.mark.parametrize(
    ("command_id", "method_name", "observation_ab", "observation_c", "payload"),
    (
        (
            CommandId.EXPORT_START,
            "start",
            ExportCommandObservation(None, False, None, None),
            ExportCommandObservation("job-started", True, None, None),
            ExportStartCommandPayload(_absolute("routed-start.mp4"), True),
        ),
        (
            CommandId.EXPORT_CANCEL,
            "cancel",
            ExportCommandObservation("job-active", True, None, None),
            ExportCommandObservation("job-active", False, None, None),
            None,
        ),
        (
            CommandId.EXPORT_RETRY,
            "retry",
            ExportCommandObservation(None, False, "job-failed", None),
            ExportCommandObservation("job-retry", True, None, None),
            None,
        ),
    ),
)
def test_dispatch_export_mutations_use_only_b_port_and_return_pending_c(
    command_id: CommandId,
    method_name: str,
    observation_ab: ExportCommandObservation,
    observation_c: ExportCommandObservation,
    payload: CommandPayload,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    events: list[str] = []
    export_a = _export_for(
        session,
        observation_ab,
        name="a",
        events=events,
    )
    export_b = _export_for(
        session,
        observation_ab,
        name="b",
        events=events,
    )
    export_c = _export_for(
        session,
        observation_c,
        name="c",
        events=events,
    )
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export_a),
        _ready_context(session, timeline_editing=editing, export=export_b),
        _ready_context(session, timeline_editing=editing, export=export_c),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.error is result.dialog is result.effect is None
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.EXPORT_JOB,
        command_id,
        result.snapshot.session_id,
        continuation_id=None,
    )
    assert result.continuation.continuation_id is None
    assert result.snapshot.command_revision == 1
    assert events == [
        "a.observe",
        "b.observe",
        f"b.{method_name}",
        "c.observe",
    ]
    assert export_a.calls == ["observe"]
    assert export_c.calls == ["observe"]
    if method_name == "start":
        assert export_b.start_calls == [(_absolute("routed-start.mp4"), True)]
    else:
        assert export_b.start_calls == []
    assert provider.calls == 3


def test_export_pending_continuation_session_identity_comes_from_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(session)
    snapshot_a = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=1,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=2,
        command_revision=0,
    )
    snapshot_c = _gate_snapshot(
        session_id="snapshot-c-session",
        document_revision=3,
        command_revision=1,
    )
    snapshots = iter((snapshot_a, snapshot_b, snapshot_c))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    context = _ready_context(session, timeline_editing=editing, export=export)
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        _gate_invocation(
            CommandId.EXPORT_START,
            snapshot_a,
            payload=ExportStartCommandPayload(_absolute("session-c.mp4"), False),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.snapshot is snapshot_c
    assert result.continuation is not None
    assert result.continuation.session_id == "snapshot-c-session"
    assert result.continuation.continuation_id is None
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("command_id", "method_name", "observation", "payload"),
    (
        (
            CommandId.EXPORT_START,
            "start",
            ExportCommandObservation(None, False, None, None),
            ExportStartCommandPayload(_absolute("owner-error.mp4"), False),
        ),
        (
            CommandId.EXPORT_CANCEL,
            "cancel",
            ExportCommandObservation("job-active", True, None, None),
            None,
        ),
        (
            CommandId.EXPORT_RETRY,
            "retry",
            ExportCommandObservation(None, False, "job-failed", None),
            None,
        ),
    ),
)
def test_export_owner_error_is_preserved_exactly_and_uses_snapshot_c(
    command_id: CommandId,
    method_name: str,
    observation: ExportCommandObservation,
    payload: CommandPayload,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    error = CommandOwnerError(
        "export",
        "target_unavailable",
        "目标暂不可用",
        phase="submission",
        details=(("target", "locked.mp4"), ("retryable", "true")),
    )
    export = _export_for(session, observation)
    export.results[method_name] = error
    context_ab = _ready_context(
        session,
        timeline_editing=editing,
        export=export,
    )
    context_c = _ready_context(
        session,
        timeline_editing=editing,
        export=export,
        interaction=replace(_interaction(), media_panel_visible=False),
    )
    provider = _ContextProvider(context_ab, context_ab, context_c)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is error
    assert result.error == CommandOwnerError(
        "export",
        "target_unavailable",
        "目标暂不可用",
        phase="submission",
        details=(("retryable", "true"), ("target", "locked.mp4")),
    )
    assert result.snapshot.state_for(CommandId.VIEW_MEDIA_PANEL).checked is False
    assert export.calls == ["observe", "observe", method_name, "observe"]
    assert provider.calls == 3


@pytest.mark.parametrize(
    "invalid_result",
    (
        CommandOwnerError("router", "wrong_owner", "Wrong owner"),
        object(),
    ),
)
def test_export_handler_contract_violations_raise_type_error_without_snapshot_c(
    invalid_result: object,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(session)
    export.results["start"] = invalid_result
    context = _ready_context(session, timeline_editing=editing, export=export)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError):
        router.dispatch(
            CommandInvocation(
                CommandId.EXPORT_START,
                session.state.session_id,
                session.state.state_revision,
                0,
                ExportStartCommandPayload(_absolute("invalid-result.mp4"), False),
            )
        )

    assert export.calls == ["observe", "observe", "start"]
    assert provider.calls == 2


def test_unknown_export_handler_exception_propagates_without_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(session)
    error = RuntimeError("unexpected export adapter bug")

    def explode(*, target: Path, replace_existing: bool) -> None:
        export._record("start")
        raise error

    monkeypatch.setattr(export, "start", explode)
    context = _ready_context(session, timeline_editing=editing, export=export)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(RuntimeError) as raised:
        router.dispatch(
            CommandInvocation(
                CommandId.EXPORT_START,
                session.state.session_id,
                session.state.state_revision,
                0,
                ExportStartCommandPayload(_absolute("explode.mp4"), True),
            )
        )

    assert raised.value is error
    assert export.calls == ["observe", "observe", "start"]
    assert provider.calls == 2


def test_export_post_handler_projection_failure_propagates_at_third_resolve() -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(session)
    context = _ready_context(session, timeline_editing=editing, export=export)
    provider = _ContextProvider(context, context, object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                CommandId.EXPORT_START,
                session.state.session_id,
                session.state.state_revision,
                0,
                ExportStartCommandPayload(_absolute("projection-fails.mp4"), False),
            )
        )

    assert export.calls == ["observe", "observe", "start"]
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("command_id", "payload"),
    (
        (CommandId.EXPORT_START, None),
        (CommandId.EXPORT_CANCEL, None),
        (CommandId.EXPORT_RETRY, None),
        (CommandId.EXPORT_OPEN_OUTPUT, None),
    ),
)
def test_missing_export_port_rejects_with_snapshot_b(
    command_id: CommandId,
    payload: CommandPayload,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot_a = _gate_snapshot(
        session_id=None,
        document_revision=1,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=None,
        document_revision=2,
        command_revision=0,
    )
    snapshots = iter((snapshot_a, snapshot_b))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    session = _document_session()
    context = _no_document_context(session)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        _gate_invocation(command_id, snapshot_a, payload=payload)
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.snapshot is snapshot_b
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_owner_unavailable"
    assert result.dialog is result.effect is result.continuation is None
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("command_id", "observation", "expected_code"),
    (
        (
            CommandId.EXPORT_START,
            ExportCommandObservation("job-active", True, None, None),
            "export_job_active",
        ),
        (
            CommandId.EXPORT_CANCEL,
            ExportCommandObservation(None, False, None, None),
            "export_job_inactive",
        ),
        (
            CommandId.EXPORT_RETRY,
            ExportCommandObservation(None, False, None, None),
            "export_retry_unavailable",
        ),
    ),
)
def test_export_state_gate_rejections_do_not_call_port_handlers(
    command_id: CommandId,
    observation: ExportCommandObservation,
    expected_code: str,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(session, observation)
    context = _ready_context(session, timeline_editing=editing, export=export)
    provider = _ContextProvider(context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == expected_code
    assert export.calls == ["observe"]
    assert export.start_calls == []
    assert provider.calls == 1


@pytest.mark.parametrize(
    ("command_id", "observation_a", "observation_b"),
    (
        (
            CommandId.EXPORT_START,
            ExportCommandObservation(None, False, None, None),
            ExportCommandObservation("job-active", True, None, None),
        ),
        (
            CommandId.EXPORT_RETRY,
            ExportCommandObservation(None, False, "job-failed-a", None),
            ExportCommandObservation(None, False, "job-failed-b", None),
        ),
        (
            CommandId.EXPORT_OPEN_OUTPUT,
            ExportCommandObservation(
                None,
                False,
                None,
                str(_absolute("output-a.mp4")),
            ),
            ExportCommandObservation(
                None,
                False,
                None,
                str(_absolute("output-b.mp4")),
            ),
        ),
    ),
)
def test_export_target_change_between_a_and_b_is_stale_without_side_effect(
    command_id: CommandId,
    observation_a: ExportCommandObservation,
    observation_b: ExportCommandObservation,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export_a = _export_for(session, observation_a)
    export_b = _export_for(session, observation_b)
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export_a),
        _ready_context(session, timeline_editing=editing, export=export_b),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert result.effect is None
    assert export_a.calls == export_b.calls == ["observe"]
    assert export_a.start_calls == export_b.start_calls == []
    assert provider.calls == 2


def test_export_open_output_uses_only_b_path_and_revalidates_absolute_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    output_a = str(_absolute("open-a.mp4"))
    output_b = str(_absolute("open-b.mp4"))
    events: list[str] = []
    export_a = _export_for(
        session,
        ExportCommandObservation(None, False, None, output_a),
        name="a",
        events=events,
    )
    export_b = _export_for(
        session,
        ExportCommandObservation(None, False, None, output_b),
        name="b",
        events=events,
    )
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    absolute_checks: list[tuple[object, str]] = []
    original_absolute_path = command_router._absolute_path

    def recording_absolute_path(value: object, field: str) -> Path:
        absolute_checks.append((value, field))
        return original_absolute_path(value, field)

    monkeypatch.setattr(
        command_router,
        "_absolute_path",
        recording_absolute_path,
    )
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export_a),
        _ready_context(session, timeline_editing=editing, export=export_b),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        _gate_invocation(CommandId.EXPORT_OPEN_OUTPUT, snapshot)
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.snapshot is snapshot
    assert result.effect == CommandShellEffect(
        CommandShellEffectKind.OPEN_OUTPUT,
        output_path=Path(output_b),
    )
    assert result.error is result.dialog is result.continuation is None
    assert events == ["a.observe", "b.observe"]
    assert export_a.calls == export_b.calls == ["observe"]
    assert [
        value
        for value, field in absolute_checks
        if field == "export observation output_path"
    ] == [output_a, output_b, output_b]
    assert provider.calls == 2


def test_export_open_output_relative_b_path_raises_without_effect_or_c() -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export_a = _export_for(
        session,
        ExportCommandObservation(
            None,
            False,
            None,
            str(_absolute("valid-output.mp4")),
        ),
    )
    export_b = _export_for(
        session,
        ExportCommandObservation(None, False, None, "relative/output.mp4"),
    )
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export_a),
        _ready_context(session, timeline_editing=editing, export=export_b),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(ValueError, match="must be an absolute path"):
        router.dispatch(
            CommandInvocation(
                CommandId.EXPORT_OPEN_OUTPUT,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert export_a.calls == export_b.calls == ["observe"]
    assert provider.calls == 2


def test_export_open_output_rejects_payload_path_before_snapshot_b() -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    export = _export_for(
        session,
        ExportCommandObservation(
            None,
            False,
            None,
            str(_absolute("completed-output.mp4")),
        ),
    )
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing, export=export)
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EXPORT_OPEN_OUTPUT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExportStartCommandPayload(_absolute("qt-submitted.mp4"), False),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_payload_invalid"
    assert result.effect is None
    assert export.calls == ["observe"]
    assert provider.calls == 1


def _timeline_interaction(selected_clip_id: str | None) -> CommandInteractionContext:
    return replace(
        _interaction(),
        focus_scope=FocusScope.TIMELINE,
        selection=SelectionSummary(selected_clip_id),
    )


def _rejected_timeline_result(
    editing: TimelineEditCoordinator,
    error: CoreError | EditingError,
) -> TimelineEditResult:
    return TimelineEditResult(
        False,
        editing.build_view_model(),
        editing.preview.refresh(),
        error,
    )


def _force_router_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: CommandStateSnapshot,
) -> None:
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: snapshot,
    )


@pytest.mark.parametrize(
    ("command_id", "method_name"),
    (
        (CommandId.EDIT_UNDO, "undo"),
        (CommandId.EDIT_REDO, "redo"),
    ),
)
def test_dispatch_undo_redo_use_only_b_owner_and_return_snapshot_c(
    command_id: CommandId,
    method_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing_a = _editing_for(session)
    editing_b = _editing_for(session)
    editing_session = session.timeline_edit_session
    assert editing_session is not None
    assert editing_b.apply_delete_intent(
        DeleteClipIntent("clip-video-left")
    ).accepted
    if command_id is CommandId.EDIT_REDO:
        assert editing_b.undo().accepted
    state_before = session.state
    original_handler = getattr(editing_b, method_name)
    calls: list[str] = []

    def forbidden_a():
        calls.append("a")
        raise AssertionError("Snapshot A owner must not be called")

    def call_b():
        calls.append("b")
        return original_handler()

    monkeypatch.setattr(editing_a, method_name, forbidden_a)
    monkeypatch.setattr(editing_b, method_name, call_b)
    context_a = _ready_context(
        session,
        timeline_editing=editing_a,
        interaction=_timeline_interaction(None),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing_b,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context_a, context_b, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            state_before.session_id,
            state_before.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert calls == ["b"]
    assert provider.calls == 3
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.snapshot.document_revision == state_before.state_revision + 1
    if command_id is CommandId.EDIT_UNDO:
        assert not session.state.is_dirty
        assert not editing_session.can_undo
        assert editing_session.can_redo
        assert not result.snapshot.state_for(CommandId.EDIT_UNDO).enabled
        assert result.snapshot.state_for(CommandId.EDIT_REDO).enabled
    else:
        assert session.state.is_dirty
        assert editing_session.can_undo
        assert not editing_session.can_redo
        assert result.snapshot.state_for(CommandId.EDIT_UNDO).enabled
        assert not result.snapshot.state_for(CommandId.EDIT_REDO).enabled


@pytest.mark.parametrize("command_id", (CommandId.EDIT_DELETE, CommandId.EDIT_SPLIT))
def test_dispatch_structural_edit_success_uses_real_owner_and_snapshot_c(
    command_id: CommandId,
) -> None:
    session = _ready_session(linked=True)
    preview = _preview_for(session) if command_id is CommandId.EDIT_SPLIT else None
    if preview is not None:
        preview.seek(Time.seconds(2))
    editing = _editing_for(session, preview=preview)
    interaction = _timeline_interaction("clip-video-left")
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=interaction,
    )
    provider = _ContextProvider(context, context, context)
    state_before = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            state_before.session_id,
            state_before.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.error is None
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.snapshot.document_revision == state_before.state_revision + 1
    assert session.state.is_dirty
    assert result.snapshot.state_for(CommandId.EDIT_UNDO).enabled
    assert provider.calls == 3


@pytest.mark.parametrize("error_kind", ("editing", "core"))
def test_dispatch_returned_owner_error_maps_and_uses_snapshot_c(
    error_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    assert editing.apply_delete_intent(DeleteClipIntent("clip-video-left")).accepted
    error: CoreError | EditingError
    if error_kind == "editing":
        error = EditingError("history_conflict", "History changed")
    else:
        error = CoreError(
            ErrorCode.INVALID_CLIP,
            "Invalid Clip",
            path="timelines.timeline-1.items.clip-video-left",
            details={"reason": "changed"},
        )
    monkeypatch.setattr(
        editing,
        "undo",
        lambda: _rejected_timeline_result(editing, error),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(None),
    )
    context_c = _ready_context(
        session,
        timeline_editing=editing,
        interaction=replace(
            _timeline_interaction(None),
            media_panel_visible=False,
        ),
    )
    provider = _ContextProvider(context_b, context_b, context_c)
    state = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_UNDO,
            state.session_id,
            state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is not None
    assert result.error.owner == error_kind
    assert result.error.code == (
        "history_conflict" if error_kind == "editing" else "invalid_clip"
    )
    assert result.snapshot.state_for(CommandId.VIEW_MEDIA_PANEL).checked is False
    assert provider.calls == 3


@pytest.mark.parametrize("error_kind", ("editing", "core"))
def test_dispatch_thrown_known_owner_error_maps_after_snapshot_c(
    error_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    assert editing.apply_delete_intent(DeleteClipIntent("clip-video-left")).accepted
    error: CoreError | EditingError = (
        EditingError("guarded", "Editing is guarded")
        if error_kind == "editing"
        else CoreError(ErrorCode.INVALID_TIMELINE, "Timeline invalid")
    )

    def raise_known():
        raise error

    monkeypatch.setattr(editing, "undo", raise_known)
    context = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context, context)
    state = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_UNDO,
            state.session_id,
            state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is not None
    assert result.error.owner == error_kind
    assert provider.calls == 3


def test_core_error_mapping_preserves_path_and_stably_stringifies_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    assert editing.apply_delete_intent(DeleteClipIntent("clip-video-left")).accepted
    error = CoreError(
        ErrorCode.INVALID_CLIP,
        "Invalid Clip",
        entity_id="clip-video-left",
        path="timelines.timeline-1.items.clip-video-left",
        details={
            "string": "原值",
            "number": 7,
            "bool": True,
            "null": None,
            "list": ["b", 2, False, None],
            "dict": {"z": 1, "a": "甲"},
        },
    )

    def raise_core():
        raise error

    monkeypatch.setattr(editing, "undo", raise_core)
    context = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context, context)
    state = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_UNDO,
            state.session_id,
            state.state_revision,
            0,
        )
    )

    assert result.error == CommandOwnerError(
        "core",
        "invalid_clip",
        "Invalid Clip",
        phase="timelines.timeline-1.items.clip-video-left",
        details=(
            ("bool", "true"),
            ("dict", '{"a":"甲","z":1}'),
            ("list", '["b",2,false,null]'),
            ("null", "null"),
            ("number", "7"),
            ("string", "原值"),
        ),
    )
    assert all(key != "entity_id" for key, _ in result.error.details)
    assert provider.calls == 3


def test_unknown_editing_handler_exception_propagates_without_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    assert editing.apply_delete_intent(DeleteClipIntent("clip-video-left")).accepted

    def explode():
        raise RuntimeError("unexpected owner bug")

    monkeypatch.setattr(editing, "undo", explode)
    context = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context)
    state = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(RuntimeError, match="unexpected owner bug"):
        router.dispatch(
            CommandInvocation(
                CommandId.EDIT_UNDO,
                state.session_id,
                state.state_revision,
                0,
            )
        )

    assert provider.calls == 2


def test_post_handler_projection_failure_propagates_instead_of_returning_b(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    assert editing.apply_delete_intent(DeleteClipIntent("clip-video-left")).accepted
    context = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context, object())
    state = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                CommandId.EDIT_UNDO,
                state.session_id,
                state.state_revision,
                0,
            )
        )

    assert editing.can_redo
    assert provider.calls == 3


@pytest.mark.parametrize("violation", ("return_type", "error_type"))
def test_editing_handler_result_contract_violations_raise_type_error(
    violation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    assert editing.apply_delete_intent(DeleteClipIntent("clip-video-left")).accepted
    returned: object
    if violation == "return_type":
        returned = object()
    else:
        returned = _rejected_timeline_result(
            editing,
            EditingError("controlled", "Controlled"),
        )
        object.__setattr__(returned, "error", ValueError("wrong error type"))
    monkeypatch.setattr(editing, "undo", lambda: returned)
    context = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context)
    state = session.state
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError):
        router.dispatch(
            CommandInvocation(
                CommandId.EDIT_UNDO,
                state.session_id,
                state.state_revision,
                0,
            )
        )

    assert provider.calls == 2


def test_missing_partial_lifecycle_editing_owner_rejects_with_snapshot_b(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    session._status = DocumentStatus.SAVING
    session._operation_id = "operation-2"
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    context = _ready_context(session, timeline_editing=None)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_UNDO,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.snapshot is snapshot
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_owner_unavailable"
    assert provider.calls == 2


@pytest.mark.parametrize("selected_member_id", (None, "missing-clip"))
def test_delete_fresh_missing_or_stale_selection_rejects_before_owner(
    selected_member_id: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing = _editing_for(session)
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    calls: list[DeleteClipIntent] = []
    monkeypatch.setattr(
        editing,
        "apply_delete_intent",
        lambda intent: calls.append(intent),
    )
    context = _ready_context(
        session,
        timeline_editing=editing,
        interaction=_timeline_interaction(selected_member_id),
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_DELETE,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.snapshot is snapshot
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "no_selection"
    assert calls == []
    assert provider.calls == 2


@pytest.mark.parametrize(
    "selected_member_id",
    ("clip-video-left", "clip-audio-left"),
)
def test_delete_uses_b_selected_member_and_rechecks_core_link(
    selected_member_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    editing_a = _editing_for(session)
    editing_b = _editing_for(session)
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    link_queries: list[str] = []
    original_link_query = Timeline.find_av_clip_link_for_clip

    def record_link_query(timeline: Timeline, clip_id: str):
        link_queries.append(clip_id)
        return original_link_query(timeline, clip_id)

    monkeypatch.setattr(Timeline, "find_av_clip_link_for_clip", record_link_query)
    intents: list[DeleteClipIntent] = []
    returned_error = EditingError("controlled", "Controlled rejection")

    def record_delete(intent: DeleteClipIntent) -> TimelineEditResult:
        intents.append(intent)
        return _rejected_timeline_result(editing_b, returned_error)

    monkeypatch.setattr(editing_b, "apply_delete_intent", record_delete)
    other_member = (
        "clip-audio-left"
        if selected_member_id == "clip-video-left"
        else "clip-video-left"
    )
    context_a = _ready_context(
        session,
        timeline_editing=editing_a,
        interaction=_timeline_interaction(other_member),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing_b,
        interaction=_timeline_interaction(selected_member_id),
    )
    provider = _ContextProvider(context_a, context_b, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_DELETE,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert intents == [DeleteClipIntent(selected_member_id)]
    assert link_queries == [selected_member_id]
    assert tuple(field.name for field in fields(intents[0])) == ("clip_id",)
    assert provider.calls == 3


@pytest.mark.parametrize("missing", ("selection", "preview"))
def test_split_missing_fresh_selection_or_preview_rejects_before_owner(
    missing: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    preview = None if missing == "preview" else _preview_for(session)
    if preview is not None:
        preview.seek(Time.seconds(2))
    editing = _editing_for(session, preview=preview)
    selected = None if missing == "selection" else "clip-video-left"
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    calls: list[SplitClipIntent] = []
    monkeypatch.setattr(
        editing,
        "apply_split_intent",
        lambda intent: calls.append(intent),
    )
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(selected),
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_SPLIT,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "no_selection"
    assert calls == []
    assert provider.calls == 2


@pytest.mark.parametrize("position", ("before", "start", "end", "after"))
def test_split_strictly_rejects_boundaries_and_outside_range(
    position: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)
    project = session.current_project
    assert project is not None
    timeline = project.get_timeline("timeline-1")
    item = timeline.get_item("clip-video-left")
    positions = {
        "before": item.timeline_range.start - Time.seconds(1),
        "start": item.timeline_range.start,
        "end": item.timeline_range.end,
        "after": item.timeline_range.end + Time.seconds(1),
    }
    at = positions[position]
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    monkeypatch.setattr(
        command_router,
        "_observe_preview",
        lambda owner: PreviewCommandObservation(
            PlaybackStatus.PAUSED,
            False,
            at,
        ),
    )
    calls: list[SplitClipIntent] = []
    monkeypatch.setattr(
        editing,
        "apply_split_intent",
        lambda intent: calls.append(intent),
    )
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction("clip-video-left"),
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_SPLIT,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "no_selection"
    assert calls == []
    assert provider.calls == 2


@pytest.mark.parametrize(
    "selected_member_id",
    ("clip-video-left", "clip-audio-left"),
)
def test_split_uses_only_b_preview_and_selected_member_after_core_link_recheck(
    selected_member_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(linked=True)
    preview_a = _preview_for(session)
    preview_b = _preview_for(session)
    editing_a = _editing_for(session, preview=preview_a)
    editing_b = _editing_for(session, preview=preview_b)
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    observations = iter((Time.seconds(1), Time.seconds(2), Time.seconds(3)))
    monkeypatch.setattr(
        command_router,
        "_observe_preview",
        lambda owner: PreviewCommandObservation(
            PlaybackStatus.PAUSED,
            False,
            next(observations),
        ),
    )
    link_queries: list[str] = []
    original_link_query = Timeline.find_av_clip_link_for_clip

    def record_link_query(timeline: Timeline, clip_id: str):
        link_queries.append(clip_id)
        return original_link_query(timeline, clip_id)

    monkeypatch.setattr(Timeline, "find_av_clip_link_for_clip", record_link_query)
    intents: list[SplitClipIntent] = []

    def record_split(intent: SplitClipIntent) -> TimelineEditResult:
        intents.append(intent)
        return _rejected_timeline_result(
            editing_b,
            EditingError("controlled", "Controlled rejection"),
        )

    monkeypatch.setattr(editing_b, "apply_split_intent", record_split)
    other_member = (
        "clip-audio-left"
        if selected_member_id == "clip-video-left"
        else "clip-video-left"
    )
    context_a = _ready_context(
        session,
        timeline_editing=editing_a,
        preview=preview_a,
        interaction=_timeline_interaction(other_member),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing_b,
        preview=preview_b,
        interaction=_timeline_interaction(selected_member_id),
    )
    provider = _ContextProvider(context_a, context_b, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.EDIT_SPLIT,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert intents == [SplitClipIntent(selected_member_id, Time.seconds(2))]
    assert link_queries == [selected_member_id]
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("requested_playing_b", "expected_method"),
    ((False, "play"), (True, "pause")),
)
def test_dispatch_toggle_uses_only_b_owner_and_b_requested_playing(
    requested_playing_b: bool,
    expected_method: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview_a = _preview_for(session)
    preview_b = _preview_for(session)
    if requested_playing_b:
        preview_b.play()
    else:
        preview_a.play()
    assert preview_a.state.requested_playing is not requested_playing_b
    assert preview_b.state.requested_playing is requested_playing_b
    editing_a = _editing_for(session, preview=preview_a)
    editing_b = _editing_for(session, preview=preview_b)
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    calls: list[str] = []

    def forbidden_a() -> AVPreviewState:
        calls.append("a")
        raise AssertionError("Snapshot A preview owner must not be called")

    def forbidden_b() -> AVPreviewState:
        calls.append("wrong-b-method")
        raise AssertionError("toggle selected the wrong B owner method")

    original_b = getattr(preview_b, expected_method)

    def call_b() -> AVPreviewState:
        calls.append(expected_method)
        return original_b()

    monkeypatch.setattr(preview_a, "play", forbidden_a)
    monkeypatch.setattr(preview_a, "pause", forbidden_a)
    monkeypatch.setattr(
        preview_b,
        "pause" if expected_method == "play" else "play",
        forbidden_b,
    )
    monkeypatch.setattr(preview_b, expected_method, call_b)
    context_a = _ready_context(
        session,
        timeline_editing=editing_a,
        preview=preview_a,
        interaction=_timeline_interaction(None),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing_b,
        preview=preview_b,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context_a, context_b, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_TOGGLE,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert calls == [expected_method]
    assert provider.calls == 3


def test_dispatch_toggle_success_returns_c_with_fresh_requested_playing() -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_TOGGLE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert preview.state.requested_playing
    assert result.snapshot.command_revision == 1
    assert result.snapshot.state_for(CommandId.PLAYBACK_TOGGLE).checked is True
    assert provider.calls == 3


def test_dispatch_toggle_ended_uses_real_play_restart_from_zero() -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    ended = preview.seek(Time.seconds(10_000))
    assert ended.playback_status is PlaybackStatus.ENDED
    editing = _editing_for(session, preview=preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_TOGGLE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert preview.state.generation == ended.generation + 1
    assert preview.state.position == Time.zero()
    assert preview.state.requested_playing
    assert provider.calls == 3


def test_dispatch_begin_calls_only_b_seek_with_time_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview_a = _preview_for(session)
    preview_b = _preview_for(session)
    preview_a.seek(Time.seconds(1))
    preview_b.seek(Time.seconds(2))
    editing_a = _editing_for(session, preview=preview_a)
    editing_b = _editing_for(session, preview=preview_b)
    calls: list[Time] = []

    def forbidden_a(at: Time) -> AVPreviewState:
        raise AssertionError(f"Snapshot A seek must not be called: {at}")

    original_seek = preview_b.seek

    def seek_b(at: Time) -> AVPreviewState:
        calls.append(at)
        return original_seek(at)

    monkeypatch.setattr(preview_a, "seek", forbidden_a)
    monkeypatch.setattr(preview_b, "seek", seek_b)
    context_a = _ready_context(
        session,
        timeline_editing=editing_a,
        preview=preview_a,
        interaction=_timeline_interaction(None),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing_b,
        preview=preview_b,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context_a, context_b, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_BEGIN,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert calls == [Time.zero()]
    assert preview_b.state.position == Time.zero()
    assert provider.calls == 3


def test_dispatch_retry_calls_only_b_owner_and_c_reflects_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview_a = _preview_for(session)
    preview_b = _preview_for(session)
    preview_a.seek(Time(-1, 100))
    preview_b.seek(Time(-1, 100))
    editing_a = _editing_for(session, preview=preview_a)
    editing_b = _editing_for(session, preview=preview_b)
    calls: list[str] = []

    def forbidden_a() -> AVPreviewState:
        calls.append("a")
        raise AssertionError("Snapshot A retry must not be called")

    original_retry = preview_b.retry

    def retry_b() -> AVPreviewState:
        calls.append("b")
        return original_retry()

    monkeypatch.setattr(preview_a, "retry", forbidden_a)
    monkeypatch.setattr(preview_b, "retry", retry_b)
    context_a = _ready_context(
        session,
        timeline_editing=editing_a,
        preview=preview_a,
        interaction=_timeline_interaction(None),
    )
    context_b = _ready_context(
        session,
        timeline_editing=editing_b,
        preview=preview_b,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context_a, context_b, context_b)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_RETRY,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    retry_state = result.snapshot.state_for(CommandId.PLAYBACK_RETRY)
    assert result.status is CommandResultStatus.EXECUTED
    assert calls == ["b"]
    assert preview_b.state.playback_status is not PlaybackStatus.ERROR
    assert not retry_state.enabled
    assert retry_state.reason_code is CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE
    assert result.snapshot.state_for(CommandId.PLAYBACK_TOGGLE).enabled
    assert provider.calls == 3


def test_dispatch_retry_non_error_is_rejected_by_state_gate_without_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)

    def forbidden_retry() -> AVPreviewState:
        raise AssertionError("retry owner must not be called outside ERROR")

    monkeypatch.setattr(preview, "retry", forbidden_retry)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_RETRY,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "preview_retry_unavailable"
    assert provider.calls == 1


def test_missing_preview_owner_rejects_with_b_without_projecting_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    editing = _editing_for(session)
    snapshot = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=session.state.state_revision,
        command_revision=0,
    )
    _force_router_snapshot(monkeypatch, snapshot)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=None,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_TOGGLE,
            snapshot.session_id,
            snapshot.document_revision,
            snapshot.command_revision,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.snapshot is snapshot
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_owner_unavailable"
    assert provider.calls == 2


def test_preview_error_mapping_is_exact_and_uses_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    preview.seek(Time(-1, 100))
    error = PlaybackError(
        preview.state.generation,
        preview.state.device_epoch,
        PlaybackErrorKind.MEDIA,
        "media_decode_failed",
        "媒体解码失败",
        details=(("stream", "audio-2"), ("attempt", "retry")),
    )
    returned = replace(preview.state, error=error)
    monkeypatch.setattr(preview, "retry", lambda: returned)
    editing = _editing_for(session, preview=preview)
    context_b = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    context_c = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=replace(
            _timeline_interaction(None),
            media_panel_visible=False,
        ),
    )
    provider = _ContextProvider(context_b, context_b, context_c)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.PLAYBACK_RETRY,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "preview",
        "media_decode_failed",
        "媒体解码失败",
        phase="media",
        details=(("attempt", "retry"), ("stream", "audio-2")),
    )
    assert all(
        key not in {"generation", "device_epoch"}
        for key, _ in result.error.details
    )
    assert result.snapshot.state_for(CommandId.VIEW_MEDIA_PANEL).checked is False
    assert provider.calls == 3


@pytest.mark.parametrize(
    "violation",
    ("return_type", "error_missing", "error_on_non_error"),
)
def test_preview_handler_contract_violations_raise_without_snapshot_c(
    violation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    error = PlaybackError(
        preview.state.generation,
        preview.state.device_epoch,
        PlaybackErrorKind.PLAYBACK,
        "controlled",
        "Controlled failure",
    )
    returned: object
    if violation == "return_type":
        returned = object()
    elif violation == "error_missing":
        returned = replace(
            preview.state,
            playback_status=PlaybackStatus.ERROR,
            error=None,
        )
    else:
        returned = replace(preview.state, error=error)
    monkeypatch.setattr(preview, "play", lambda: returned)
    editing = _editing_for(session, preview=preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError):
        router.dispatch(
            CommandInvocation(
                CommandId.PLAYBACK_TOGGLE,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert provider.calls == 2


def test_unknown_preview_handler_exception_propagates_without_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    error = RuntimeError("unexpected preview bug")

    def explode() -> AVPreviewState:
        raise error

    monkeypatch.setattr(preview, "play", explode)
    editing = _editing_for(session, preview=preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(RuntimeError) as raised:
        router.dispatch(
            CommandInvocation(
                CommandId.PLAYBACK_TOGGLE,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert raised.value is error
    assert provider.calls == 2


def test_preview_post_handler_projection_failure_propagates_at_third_resolve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _ready_session(preview_content=True)
    preview = _preview_for(session)
    editing = _editing_for(session, preview=preview)
    context = _ready_context(
        session,
        timeline_editing=editing,
        preview=preview,
        interaction=_timeline_interaction(None),
    )
    provider = _ContextProvider(context, context, object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                CommandId.PLAYBACK_TOGGLE,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert preview.state.requested_playing
    assert provider.calls == 3


def test_canonical_save_uses_only_projection_b_document_owner_and_returns_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_a, storage_a = _document_route_session(
        source_name="save-owner-a.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    session_b, storage_b = _document_route_session(
        source_name="save-owner-b.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    editing_a = _editing_for(session_a)
    editing_b = _editing_for(session_b)
    snapshot_a = _gate_snapshot(
        session_id=session_a.state.session_id,
        document_revision=10,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=session_b.state.session_id,
        document_revision=11,
        command_revision=0,
    )
    snapshot_c = _gate_snapshot(
        session_id=session_b.state.session_id,
        document_revision=12,
        command_revision=1,
        disabled_command=CommandId.DOCUMENT_SAVE,
        disabled_reason=CommandReasonCode.DOCUMENT_CLEAN,
    )
    snapshots = iter((snapshot_a, snapshot_b, snapshot_c))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    calls: list[DocumentSession] = []
    original_save = DocumentSession.save_project

    def record_save(self: DocumentSession):
        calls.append(self)
        return original_save(self)

    monkeypatch.setattr(DocumentSession, "save_project", record_save)
    effects_a = storage_a.effects
    source_b = session_b.state.path
    assert source_b is not None
    bytes_b = storage_b.read_file(source_b)
    provider = _ContextProvider(
        _ready_context(session_a, timeline_editing=editing_a),
        _ready_context(session_b, timeline_editing=editing_b),
        _ready_context(session_b, timeline_editing=editing_b),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        _gate_invocation(CommandId.DOCUMENT_SAVE, snapshot_a)
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot is snapshot_c
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert calls == [session_b]
    assert storage_a.effects == effects_a
    assert storage_b.read_file(source_b) != bytes_b
    assert not session_b.state.is_dirty
    assert session_a.state.is_dirty
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "save-dialog-legacy.movix.json"),
        (DocumentSourceKind.RECOVERED, "save-dialog-recovered.movix"),
    ),
)
def test_legacy_and_recovered_save_request_save_as_without_overwriting_source(
    source_kind: DocumentSourceKind,
    source_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    editing = _editing_for(session)
    source = session.state.path
    assert source is not None
    source_bytes = storage.read_file(source)
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("Save dialog must not call DocumentSession storage entrypoints")

    monkeypatch.setattr(DocumentSession, "save_project", forbidden)
    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_SAVE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.DOCUMENT_SAVE,
        document_project_revision=session.state.project_revision,
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.effect is result.continuation is None
    assert storage.effects == effects
    assert storage.read_file(source) == source_bytes
    assert session.state.source_kind is source_kind
    assert session.state.is_dirty
    assert provider.calls == 2


def test_save_as_without_payload_requests_target_from_snapshot_b(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="save-as-dialog.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    editing = _editing_for(session)
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("Save As dialog must not call DocumentSession")

    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_SAVE_AS,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.DOCUMENT_SAVE_AS,
        suggested_path=None,
        document_project_revision=session.state.project_revision,
    )
    assert result.error is result.effect is result.continuation is None
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("command_id", "source_kind", "source_name", "dirty"),
    (
        (
            CommandId.DOCUMENT_SAVE,
            DocumentSourceKind.LEGACY,
            "matching-save.movix.json",
            True,
        ),
        (
            CommandId.DOCUMENT_SAVE_AS,
            DocumentSourceKind.CANONICAL,
            "matching-save-as.movix",
            False,
        ),
    ),
)
def test_save_routes_pass_matching_target_and_replace_to_projection_b_owner(
    command_id: CommandId,
    source_kind: DocumentSourceKind,
    source_name: str,
    dirty: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=dirty,
    )
    editing = _editing_for(session)
    source = session.state.path
    assert source is not None
    source_bytes = storage.read_file(source)
    target = _absolute(f"{command_id.name.casefold()}-target.movix")
    calls: list[tuple[DocumentSession, SaveAsProjectRequest]] = []
    original_save_as = DocumentSession.save_project_as

    def record_save_as(
        self: DocumentSession,
        request: SaveAsProjectRequest,
    ):
        calls.append((self, request))
        return original_save_as(self, request)

    monkeypatch.setattr(DocumentSession, "save_project_as", record_save_as)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    source_revision = session.state.project_revision

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(target, True, source_revision),
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert calls == [
        (
            session,
            SaveAsProjectRequest(target, replace_existing=True),
        )
    ]
    assert result.snapshot.document_revision == session.state.state_revision
    assert session.state.path == target
    assert session.state.source_kind is DocumentSourceKind.CANONICAL
    assert not session.state.is_dirty
    assert storage.read_file(source) == source_bytes
    assert target in storage.paths
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("command_id", "source_kind", "source_name", "dirty"),
    (
        (
            CommandId.DOCUMENT_SAVE,
            DocumentSourceKind.LEGACY,
            "stale-save.movix.json",
            True,
        ),
        (
            CommandId.DOCUMENT_SAVE_AS,
            DocumentSourceKind.CANONICAL,
            "stale-save-as.movix",
            False,
        ),
    ),
)
def test_save_routes_re_request_dialog_when_source_revision_changed(
    command_id: CommandId,
    source_kind: DocumentSourceKind,
    source_name: str,
    dirty: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=dirty,
    )
    editing = _editing_for(session)
    effects = storage.effects
    target = _absolute(f"{command_id.name.casefold()}-stale-target.movix")

    def forbidden(*args, **kwargs):
        raise AssertionError("stale source revision must not call a document owner")

    monkeypatch.setattr(DocumentSession, "save_project", forbidden)
    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    current_revision = session.state.project_revision

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(target, False, current_revision + 1),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        command_id,
        document_project_revision=current_revision,
    )
    assert result.error is result.effect is result.continuation is None
    assert storage.effects == effects
    assert target not in storage.paths
    assert provider.calls == 2


def test_canonical_save_rejects_save_as_payload_as_wrong_phase(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="canonical-wrong-phase.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    editing = _editing_for(session)
    effects = storage.effects
    target = _absolute("canonical-wrong-phase-target.movix")

    def forbidden(*args, **kwargs):
        raise AssertionError("wrong-phase payload must not call a document owner")

    monkeypatch.setattr(DocumentSession, "save_project", forbidden)
    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_SAVE,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                target,
                False,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_payload_invalid"
    assert result.dialog is result.effect is result.continuation is None
    assert storage.effects == effects
    assert target not in storage.paths
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("session_id_b", "command_revision_b"),
    (("changed-session", 0), ("session-1", 1)),
)
def test_save_as_dialog_resume_obeys_fresh_b_stale_gate(
    session_id_b: str,
    command_revision_b: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="save-as-dialog-stale.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    editing = _editing_for(session)
    snapshot_a = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=20,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=session_id_b,
        document_revision=21,
        command_revision=command_revision_b,
    )
    snapshots = iter((snapshot_a, snapshot_b))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("stale dialog response must not call DocumentSession")

    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    target = _absolute("save-as-dialog-stale-target.movix")

    result = router.dispatch(
        _gate_invocation(
            CommandId.DOCUMENT_SAVE_AS,
            snapshot_a,
            payload=SaveAsCommandPayload(
                target,
                False,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.snapshot is snapshot_b
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert target not in storage.paths
    assert provider.calls == 2


@pytest.mark.parametrize(
    "command_id",
    (CommandId.DOCUMENT_SAVE, CommandId.DOCUMENT_SAVE_AS),
)
def test_save_dialog_cancel_uses_only_snapshot_a_and_has_no_side_effect(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="save-dialog-cancel.movix.json",
        source_kind=DocumentSourceKind.LEGACY,
        dirty=True,
    )
    editing = _editing_for(session)
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("dialog cancel must not call DocumentSession")

    monkeypatch.setattr(DocumentSession, "save_project", forbidden)
    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    provider = _ContextProvider(
        _ready_context(session, timeline_editing=editing)
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            CommandDialogCancelledPayload(CommandDialogKind.SAVE_AS_TARGET),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_CANCELLED
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert storage.effects == effects
    assert session.state.is_dirty
    assert provider.calls == 1


def test_document_session_error_maps_all_router_fields_and_returns_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name="document-owner-error.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    editing = _editing_for(session)
    snapshot_a = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=30,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=31,
        command_revision=0,
    )
    snapshot_c = _gate_snapshot(
        session_id=session.state.session_id,
        document_revision=32,
        command_revision=1,
    )
    snapshots = iter((snapshot_a, snapshot_b, snapshot_c))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.WRITE_FAILED,
        "document write failed",
        "write",
        operation_id="save-operation",
        path=_absolute("document-owner-error.movix"),
        cause_code="winerror_32",
        cause_path="locked-target.movix",
        details=(("retryable", "true"), ("attempt", "1")),
    )

    def raise_owner_error(self: DocumentSession):
        assert self is session
        raise owner_error

    monkeypatch.setattr(DocumentSession, "save_project", raise_owner_error)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        _gate_invocation(CommandId.DOCUMENT_SAVE, snapshot_a)
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.snapshot is snapshot_c
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.WRITE_FAILED.value,
        "document write failed",
        phase="write",
        details=(
            ("attempt", "1"),
            ("cause_code", "winerror_32"),
            ("cause_path", "locked-target.movix"),
            ("retryable", "true"),
        ),
    )
    assert not hasattr(result.error, "operation_id")
    assert not hasattr(result.error, "path")
    assert result.dialog is result.effect is result.continuation is None
    assert provider.calls == 3


def test_real_document_storage_failure_reaches_router_only_as_document_error() -> None:
    session, storage = _document_route_session(
        source_name="real-storage-failure.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    editing = _editing_for(session)
    source = session.state.path
    assert source is not None
    source_bytes = storage.read_file(source)
    storage.fail_next(
        ProjectStoragePhase.WRITE,
        message="simulated router storage write failure",
    )
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_SAVE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.WRITE_FAILED.value,
        "simulated router storage write failure",
        phase=ProjectStoragePhase.WRITE.value,
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert session.state.is_dirty
    assert storage.read_file(source) == source_bytes
    assert provider.calls == 3


def test_unknown_document_handler_exception_propagates_without_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="unknown-save-as-error.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    editing = _editing_for(session)
    error = RuntimeError("unexpected document owner bug")

    def explode(
        self: DocumentSession,
        request: SaveAsProjectRequest,
    ) -> DocumentState:
        raise error

    monkeypatch.setattr(DocumentSession, "save_project_as", explode)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    target = _absolute("unknown-save-as-error-target.movix")

    with pytest.raises(RuntimeError) as raised:
        router.dispatch(
            CommandInvocation(
                CommandId.DOCUMENT_SAVE_AS,
                session.state.session_id,
                session.state.state_revision,
                0,
                SaveAsCommandPayload(
                    target,
                    False,
                    session.state.project_revision,
                ),
            )
        )

    assert raised.value is error
    assert target not in storage.paths
    assert provider.calls == 2


def test_document_handler_return_contract_violation_raises_without_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name="invalid-save-return.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    editing = _editing_for(session)
    monkeypatch.setattr(DocumentSession, "save_project", lambda self: object())
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return DocumentState"):
        router.dispatch(
            CommandInvocation(
                CommandId.DOCUMENT_SAVE,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert provider.calls == 2


def test_document_post_handler_projection_failure_propagates_at_third_resolve() -> None:
    session, storage = _document_route_session(
        source_name="save-as-post-projection.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    editing = _editing_for(session)
    context = _ready_context(session, timeline_editing=editing)
    provider = _ContextProvider(context, context, object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    target = _absolute("save-as-post-projection-target.movix")

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                CommandId.DOCUMENT_SAVE_AS,
                session.state.session_id,
                session.state.state_revision,
                0,
                SaveAsCommandPayload(
                    target,
                    False,
                    session.state.project_revision,
                ),
            )
        )

    assert target in storage.paths
    assert session.state.path == target
    assert provider.calls == 3


# ---------------------------------------------------------------------------
# New/Open document routes and DOCUMENT_SWITCH token installation (D2b2c1b1)
# ---------------------------------------------------------------------------


def _document_switch_payload(
    command_id: CommandId,
    path: Path,
    *,
    dirty_action: DocumentDirtyAction | None = None,
    dirty_project_revision: int | None = None,
) -> NewProjectCommandPayload | OpenProjectCommandPayload:
    if command_id is CommandId.DOCUMENT_NEW:
        return NewProjectCommandPayload(
            path,
            False,
            dirty_action,
            dirty_project_revision,
        )
    if command_id is CommandId.DOCUMENT_OPEN:
        return OpenProjectCommandPayload(
            path,
            dirty_action,
            dirty_project_revision,
        )
    raise AssertionError("document switch test command is invalid")


@pytest.mark.parametrize(
    ("command_id", "dialog_kind"),
    (
        (CommandId.DOCUMENT_NEW, CommandDialogKind.NEW_PROJECT_TARGET),
        (CommandId.DOCUMENT_OPEN, CommandDialogKind.OPEN_PROJECT_PATH),
    ),
)
def test_new_open_none_request_target_dialog_from_b_without_owner_or_token(
    command_id: CommandId,
    dialog_kind: CommandDialogKind,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _document_session()
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("target dialog must not call DocumentSession")

    monkeypatch.setattr(DocumentSession, "new_project", forbidden)
    monkeypatch.setattr(DocumentSession, "open_project", forbidden)

    result = router.dispatch(CommandInvocation(command_id, None, 0, 0))

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(dialog_kind, command_id)
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.effect is result.continuation is None
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert router._used_continuation_ids == set()  # type: ignore[attr-defined]
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("command_id", "has_document"),
    (
        (CommandId.DOCUMENT_NEW, False),
        (CommandId.DOCUMENT_OPEN, False),
        (CommandId.DOCUMENT_NEW, True),
        (CommandId.DOCUMENT_OPEN, True),
    ),
)
def test_new_open_clean_or_no_document_reject_dirty_pair_without_owner(
    command_id: CommandId,
    has_document: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if has_document:
        session, storage = _document_route_session(
            source_name=f"clean-pair-{command_id.name.casefold()}.movix",
            source_kind=DocumentSourceKind.CANONICAL,
            dirty=False,
        )
    else:
        storage = FakeProjectStorage()
        session = DocumentSession(storage=storage)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("wrong dirty phase must not call DocumentSession")

    monkeypatch.setattr(DocumentSession, "new_project", forbidden)
    monkeypatch.setattr(DocumentSession, "open_project", forbidden)
    path = _absolute(f"clean-pair-{command_id.name.casefold()}-target.movix")

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            _document_switch_payload(
                command_id,
                path,
                dirty_action=DocumentDirtyAction.DISCARD,
                dirty_project_revision=session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_payload_invalid"
    assert result.dialog is result.effect is result.continuation is None
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
@pytest.mark.parametrize("revision_delta", (None, 1), ids=("missing", "stale"))
def test_new_open_dirty_missing_or_stale_decision_requests_dirty_dialog_b(
    command_id: CommandId,
    revision_delta: int | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"dirty-gate-{command_id.name.casefold()}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("dirty dialog must not call a document owner")

    for method_name in ("new_project", "open_project", "save_project"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    revision = session.state.project_revision
    payload = (
        _document_switch_payload(
            command_id,
            _absolute(f"dirty-gate-{command_id.name.casefold()}-target.movix"),
        )
        if revision_delta is None
        else _document_switch_payload(
            command_id,
            _absolute(f"dirty-gate-{command_id.name.casefold()}-target.movix"),
            dirty_action=DocumentDirtyAction.DISCARD,
            dirty_project_revision=revision + revision_delta,
        )
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.DOCUMENT_DIRTY,
        command_id,
        document_project_revision=revision,
    )
    assert result.error is result.effect is result.continuation is None
    assert storage.effects == effects
    assert session.state.is_dirty
    assert provider.calls == 2


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_discard_calls_only_projection_b_owner_with_exact_request(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_a, _ = _document_route_session(
        source_name=f"discard-a-{command_id.name.casefold()}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    session_b, _ = _document_route_session(
        source_name=f"discard-b-{command_id.name.casefold()}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    editing_a = _editing_for(session_a)
    editing_b = _editing_for(session_b)
    snapshot_a = _gate_snapshot(
        session_id=session_a.state.session_id,
        document_revision=40,
        command_revision=0,
    )
    snapshot_b = _gate_snapshot(
        session_id=session_b.state.session_id,
        document_revision=41,
        command_revision=0,
    )
    snapshot_c = _gate_snapshot(
        session_id=session_b.state.session_id,
        document_revision=42,
        command_revision=1,
    )
    snapshots = iter((snapshot_a, snapshot_b, snapshot_c))
    monkeypatch.setattr(
        CommandStateCoordinator,
        "project",
        lambda self, **kwargs: next(snapshots),
    )
    path = _absolute(f"discard-{command_id.name.casefold()}-target.movix")
    requests: list[tuple[DocumentSession, object]] = []

    if command_id is CommandId.DOCUMENT_NEW:
        def record_new(
            self: DocumentSession,
            request: NewProjectRequest,
        ) -> DocumentState:
            requests.append((self, request))
            return self.state

        monkeypatch.setattr(DocumentSession, "new_project", record_new)
    else:
        def record_open(
            self: DocumentSession,
            request: OpenProjectRequest,
        ) -> DocumentState:
            requests.append((self, request))
            return self.state

        monkeypatch.setattr(DocumentSession, "open_project", record_open)

    provider = _ContextProvider(
        _ready_context(session_a, timeline_editing=editing_a),
        _ready_context(session_b, timeline_editing=editing_b),
        _ready_context(session_b, timeline_editing=editing_b),
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    revision = session_b.state.project_revision

    result = router.dispatch(
        _gate_invocation(
            command_id,
            snapshot_a,
            payload=_document_switch_payload(
                command_id,
                path,
                dirty_action=DocumentDirtyAction.DISCARD,
                dirty_project_revision=revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot is snapshot_c
    assert len(requests) == 1 and requests[0][0] is session_b
    request = requests[0][1]
    if command_id is CommandId.DOCUMENT_NEW:
        assert request == NewProjectRequest(
            path,
            "discard-document_new-target",
            replace_existing=False,
            discard_dirty=True,
        )
    else:
        assert request == OpenProjectRequest(path, discard_dirty=True)
    assert session_a.state.is_dirty and session_b.state.is_dirty
    assert provider.calls == 3


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_canonical_save_returns_reinvoke_c_without_parent_handler(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"save-parent-{command_id.name.casefold()}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    parent_calls: list[str] = []

    def forbidden_parent(*args, **kwargs):
        parent_calls.append("parent")
        raise AssertionError("Save success must not continue the parent command")

    monkeypatch.setattr(DocumentSession, "new_project", forbidden_parent)
    monkeypatch.setattr(DocumentSession, "open_project", forbidden_parent)
    revision = session.state.project_revision

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            _document_switch_payload(
                command_id,
                _absolute(f"save-parent-{command_id.name.casefold()}-target.movix"),
                dirty_action=DocumentDirtyAction.SAVE,
                dirty_project_revision=revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.REINVOKE_COMMAND,
        command_id,
        session.state.session_id,
    )
    assert result.continuation.continuation_id is None
    assert result.error is result.dialog is result.effect is None
    assert not session.state.is_dirty
    assert parent_calls == []
    assert sum(
        phase is ProjectStoragePhase.PUBLISH
        for _, phase in storage.effects
    ) == 1
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "legacy.movix.json"),
        (DocumentSourceKind.RECOVERED, "recovered.movix"),
    ),
)
def test_new_open_legacy_recovered_save_requests_save_as_without_owner(
    command_id: CommandId,
    source_kind: DocumentSourceKind,
    source_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"{command_id.name.casefold()}-{source_name}",
        source_kind=source_kind,
        dirty=True,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("legacy/recovered Save must request Save As first")

    for method_name in (
        "save_project",
        "save_project_as",
        "new_project",
        "open_project",
    ):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    revision = session.state.project_revision

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            _document_switch_payload(
                command_id,
                _absolute(f"legacy-parent-{command_id.name.casefold()}.movix"),
                dirty_action=DocumentDirtyAction.SAVE,
                dirty_project_revision=revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        command_id,
        document_project_revision=revision,
    )
    assert storage.effects == effects
    assert session.state.path is not None
    assert session.state.source_kind is source_kind
    assert session.state.is_dirty
    assert provider.calls == 2


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_save_as_substep_uses_matching_b_revision_and_reinvokes(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"parent-save-as-{command_id.name.casefold()}.movix.json",
        source_kind=DocumentSourceKind.LEGACY,
        dirty=True,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    source = session.state.path
    assert source is not None
    source_bytes = storage.read_file(source)
    target = _absolute(f"parent-save-as-{command_id.name.casefold()}-target.json")
    parent_calls: list[str] = []

    def forbidden_parent(*args, **kwargs):
        parent_calls.append("parent")
        raise AssertionError("Save As success must not continue the parent command")

    monkeypatch.setattr(DocumentSession, "new_project", forbidden_parent)
    monkeypatch.setattr(DocumentSession, "open_project", forbidden_parent)

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                target,
                True,
                session.state.project_revision,
            ),
        )
    )

    normalized_target = target.with_suffix(".movix")
    assert result.status is CommandResultStatus.PENDING
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.REINVOKE_COMMAND,
        command_id,
        session.state.session_id,
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert session.state.path == normalized_target
    assert session.state.source_kind is DocumentSourceKind.CANONICAL
    assert not session.state.is_dirty
    assert storage.read_file(source) == source_bytes
    assert normalized_target in storage.paths
    assert parent_calls == []
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_save_as_stale_revision_re_requests_b_without_owner(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"parent-save-as-stale-{command_id.name.casefold()}.movix.json",
        source_kind=DocumentSourceKind.LEGACY,
        dirty=True,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("stale Save As payload must not call a document owner")

    for method_name in ("save_project_as", "new_project", "open_project"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    revision = session.state.project_revision

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                _absolute(f"parent-save-as-stale-{command_id.name.casefold()}-target.movix"),
                False,
                revision + 1,
            ),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        command_id,
        document_project_revision=revision,
    )
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("command_id", "source_kind", "dirty"),
    (
        (CommandId.DOCUMENT_NEW, DocumentSourceKind.CANONICAL, True),
        (CommandId.DOCUMENT_OPEN, DocumentSourceKind.CANONICAL, True),
        (CommandId.DOCUMENT_NEW, DocumentSourceKind.CANONICAL, False),
        (CommandId.DOCUMENT_OPEN, DocumentSourceKind.LEGACY, False),
    ),
)
def test_new_open_save_as_wrong_phase_is_payload_invalid_without_owner(
    command_id: CommandId,
    source_kind: DocumentSourceKind,
    dirty: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = ".movix" if source_kind is DocumentSourceKind.CANONICAL else ".movix.json"
    session, storage = _document_route_session(
        source_name=f"wrong-save-as-{command_id.name.casefold()}{suffix}",
        source_kind=source_kind,
        dirty=dirty,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("wrong Save As phase must not call a document owner")

    for method_name in ("save_project_as", "new_project", "open_project"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)

    result = router.dispatch(
        CommandInvocation(
            command_id,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                _absolute(f"wrong-save-as-{command_id.name.casefold()}-target.movix"),
                False,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_payload_invalid"
    assert result.dialog is result.effect is result.continuation is None
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_real_terminal_success_returns_executed_c(
    command_id: CommandId,
) -> None:
    target = _absolute(f"terminal-{command_id.name.casefold()}.MOVIX")
    storage = FakeProjectStorage()
    if command_id is CommandId.DOCUMENT_OPEN:
        storage.add_file(
            target,
            json.dumps(
                make_scenario().project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    operation_ids = iter(("terminal-operation",))
    session_ids = iter(("terminal-session",))
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids.__next__,
        session_id_factory=session_ids.__next__,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            None,
            0,
            0,
            _document_switch_payload(command_id, target),
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot.session_id == "terminal-session"
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert session.state.status is DocumentStatus.READY
    assert session.state.path == target
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    if command_id is CommandId.DOCUMENT_NEW:
        assert session.current_project is not None
        assert session.current_project.name == "terminal-document_new"
    assert provider.calls == 3


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_private_provider_materializes_direct_terminal_snapshot_c_owner(
    command_id: CommandId,
) -> None:
    target = _absolute(f"private-provider-{command_id.name.casefold()}.movix")
    storage = FakeProjectStorage()
    if command_id is CommandId.DOCUMENT_OPEN:
        storage.add_file(
            target,
            json.dumps(
                make_scenario().project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    session_ids = iter(("private-terminal-session",))
    session = DocumentSession(
        storage=storage,
        session_id_factory=session_ids.__next__,
    )
    provider = _CommandContextProvider(
        document_session=session,
        interaction_provider=_interaction,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            None,
            0,
            0,
            _document_switch_payload(command_id, target),
        )
    )

    bundle = provider._bundle  # type: ignore[attr-defined]
    assert result.status is CommandResultStatus.EXECUTED
    assert session.state.status is DocumentStatus.READY
    assert bundle is not None
    assert bundle.session_id == result.snapshot.session_id
    assert bundle.timeline_editing.project is session.current_project
    assert bundle.timeline_editing.editing_session is session.timeline_edit_session
    assert bundle.preview is bundle.timeline_editing.av_preview is None


def test_private_provider_handoff_uses_new_owner_at_switch_terminal_snapshot_c() -> None:
    session, storage = _document_route_session(
        source_name="private-provider-switch-old.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    provider = _CommandContextProvider(
        document_session=session,
        interaction_provider=_interaction,
    )
    old_context = provider.resolve()
    old_bundle = provider._bundle  # type: ignore[attr-defined]
    old_editing = old_context.timeline_editing
    assert old_bundle is not None and old_editing is not None
    preview = _FailingDocumentPreview()
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        preview=preview,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    target = _absolute("private-provider-switch-new.movix")
    state = session.state

    pending = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            state.session_id,
            state.state_revision,
            0,
            _document_switch_payload(CommandId.DOCUMENT_NEW, target),
        )
    )

    assert pending.status is CommandResultStatus.PENDING
    assert session.state.status is DocumentStatus.OPENING
    assert provider._bundle is old_bundle  # type: ignore[attr-defined]
    assert provider.resolve().timeline_editing is old_editing

    terminal = router.continue_pending(_continue_invocation(pending))

    bundle = provider._bundle  # type: ignore[attr-defined]
    assert terminal.status is CommandResultStatus.EXECUTED
    assert session.state.status is DocumentStatus.READY
    assert bundle is not None and bundle is not old_bundle
    assert bundle.timeline_editing is not old_editing
    assert bundle.timeline_editing.editing_session is session.timeline_edit_session
    assert terminal.snapshot.session_id == session.state.session_id
    assert preview.close_calls == 2


@pytest.mark.parametrize(
    ("command_id", "expected_code", "expected_phase"),
    (
        (
            CommandId.DOCUMENT_NEW,
            DocumentSessionErrorCode.WRITE_FAILED,
            ProjectStoragePhase.WRITE.value,
        ),
        (
            CommandId.DOCUMENT_OPEN,
            DocumentSessionErrorCode.INVALID_JSON,
            ProjectStoragePhase.LOAD.value,
        ),
    ),
)
def test_new_open_real_storage_failure_maps_only_document_error_and_c(
    command_id: CommandId,
    expected_code: DocumentSessionErrorCode,
    expected_phase: str,
) -> None:
    target = _absolute(f"storage-failure-{command_id.name.casefold()}.movix")
    storage = FakeProjectStorage()
    if command_id is CommandId.DOCUMENT_NEW:
        storage.fail_next(ProjectStoragePhase.WRITE, message="router write failed")
    else:
        storage.add_file(target, b"not-json")
    session = DocumentSession(storage=storage)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            None,
            0,
            0,
            _document_switch_payload(command_id, target),
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == expected_code.value
    assert result.error.phase == expected_phase
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.dialog is result.effect is result.continuation is None
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.current_project is None
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_child_pending_installs_bound_document_switch_token_c(
    command_id: CommandId,
) -> None:
    session, storage = _document_route_session(
        source_name=f"pending-old-{command_id.name.casefold()}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    old_session_id = session.state.session_id
    old_path = session.state.path
    old_project = session.current_project
    preview = _FailingDocumentPreview()
    assert old_session_id is not None
    session.attach_child_coordinators(
        session_id=old_session_id,
        preview=preview,
    )
    target = _absolute(f"pending-{command_id.name.casefold()}-target.movix")
    if command_id is CommandId.DOCUMENT_OPEN:
        storage.add_file(
            target,
            json.dumps(
                make_scenario().project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            old_session_id,
            session.state.state_revision,
            0,
            _document_switch_payload(command_id, target),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value
    assert result.continuation is not None
    assert result.continuation.kind is CommandContinuationKind.DOCUMENT_SWITCH
    assert result.continuation.command_id is command_id
    assert result.continuation.session_id == result.snapshot.session_id == old_session_id
    token = result.continuation.continuation_id
    assert token is not None and len(token) == 32
    assert int(token, 16) >= 0
    registry = router._continuation_registry  # type: ignore[attr-defined]
    assert tuple(registry) == (token,)
    record = registry[token]
    assert record.continuation_id == token
    assert record.command_id is command_id
    assert record.session_id == old_session_id
    assert record.operation_id == session.state.operation_id
    assert record.purpose is CommandContinuationKind.DOCUMENT_SWITCH
    assert session.state.status is DocumentStatus.OPENING
    assert session.state.path == old_path
    assert session.current_project is old_project
    assert preview.close_calls == 1
    assert provider.calls == 3


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_direct_opening_return_also_installs_token_without_error(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"direct-opening-old-{command_id.name.casefold()}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    old_session_id = session.state.session_id
    preview = _FailingDocumentPreview()
    assert old_session_id is not None
    session.attach_child_coordinators(
        session_id=old_session_id,
        preview=preview,
    )
    target = _absolute(f"direct-opening-{command_id.name.casefold()}-target.movix")
    if command_id is CommandId.DOCUMENT_OPEN:
        storage.add_file(
            target,
            json.dumps(
                make_scenario().project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    method_name = (
        "new_project"
        if command_id is CommandId.DOCUMENT_NEW
        else "open_project"
    )
    original = getattr(DocumentSession, method_name)

    def return_opening(self: DocumentSession, request: object) -> DocumentState:
        try:
            original(self, request)
        except DocumentSessionError as error:
            assert error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
            return self.state
        raise AssertionError("failing preview must keep the switch OPENING")

    monkeypatch.setattr(DocumentSession, method_name, return_opening)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            command_id,
            old_session_id,
            session.state.state_revision,
            0,
            _document_switch_payload(command_id, target),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.error is None
    assert result.continuation is not None
    assert result.continuation.kind is CommandContinuationKind.DOCUMENT_SWITCH
    assert result.continuation.command_id is command_id
    assert result.continuation.continuation_id in router._continuation_registry  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.OPENING
    assert provider.calls == 3


def test_document_continuation_record_is_private_immutable_and_purpose_bound() -> None:
    record_type = command_router._DocumentContinuationRecord
    record = record_type(
        "a" * 32,
        CommandId.DOCUMENT_NEW,
        "session-1",
        "operation-1",
        CommandContinuationKind.DOCUMENT_SWITCH,
    )

    assert tuple(field.name for field in fields(record)) == (
        "continuation_id",
        "command_id",
        "session_id",
        "operation_id",
        "purpose",
    )
    assert record_type.__slots__ == (
        "continuation_id",
        "command_id",
        "session_id",
        "operation_id",
        "purpose",
    )
    with pytest.raises(FrozenInstanceError):
        record.command_id = CommandId.DOCUMENT_OPEN  # type: ignore[misc]
    close_record = record_type(
        "b" * 32,
        CommandId.DOCUMENT_CLOSE,
        "session-1",
        "operation-2",
        CommandContinuationKind.CLOSE_PROJECT,
    )
    assert close_record.purpose is CommandContinuationKind.CLOSE_PROJECT
    exit_record = record_type(
        "c" * 32,
        CommandId.APPLICATION_EXIT,
        "session-1",
        "operation-3",
        CommandContinuationKind.EXIT_APPLICATION,
    )
    assert exit_record.purpose is CommandContinuationKind.EXIT_APPLICATION
    with pytest.raises(ValueError, match="command_id"):
        record_type(
            "d" * 32,
            CommandId.DOCUMENT_OPEN,
            "session-1",
            "operation-1",
            CommandContinuationKind.EXIT_APPLICATION,
        )
    with pytest.raises(ValueError, match="command_id"):
        record_type(
            "d" * 32,
            CommandId.DOCUMENT_CLOSE,
            "session-1",
            "operation-1",
            CommandContinuationKind.DOCUMENT_SWITCH,
        )
    assert "_DocumentContinuationRecord" not in app.__all__


def test_same_switch_operation_reuses_one_live_token_and_rejects_cross_command() -> None:
    session, storage = _document_route_session(
        source_name="same-operation-old.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    session_id = session.state.session_id
    assert session_id is not None
    preview = _FailingDocumentPreview()
    session.attach_child_coordinators(session_id=session_id, preview=preview)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    target = _absolute("same-operation-new.movix")

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            session_id,
            session.state.state_revision,
            0,
            NewProjectCommandPayload(target, False),
        )
    )
    assert result.continuation is not None
    token = result.continuation.continuation_id
    projection = router._fresh_projection()  # type: ignore[attr-defined]

    assert (
        router._install_document_switch_continuation(  # type: ignore[attr-defined]
            CommandId.DOCUMENT_NEW,
            projection,
        )
        == token
    )
    assert len(router._continuation_registry) == 1  # type: ignore[attr-defined]
    with pytest.raises(RuntimeError, match="conflicting correlation"):
        router._install_document_switch_continuation(  # type: ignore[attr-defined]
            CommandId.DOCUMENT_OPEN,
            projection,
        )
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert sum(
        phase is ProjectStoragePhase.PUBLISH
        for _, phase in storage.effects
    ) == 1


def test_document_switch_tokens_are_never_reused_across_router_lifetime() -> None:
    old_path = _absolute("token-lifetime-old.movix")
    new_path = _absolute("token-lifetime-new.movix")
    open_path = _absolute("token-lifetime-open.movix")
    project_bytes = json.dumps(
        make_scenario().project.to_dict(),
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    storage = FakeProjectStorage(
        {
            old_path: project_bytes,
            open_path: project_bytes,
        }
    )
    operation_ids = iter(("open-old", "new-switch", "open-switch"))
    session_ids = iter(("old-session", "new-session", "open-session"))
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids.__next__,
        session_id_factory=session_ids.__next__,
    )
    session.open_project(OpenProjectRequest(old_path))
    first_preview = _FailingDocumentPreview()
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        preview=first_preview,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    first = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            session.state.session_id,
            session.state.state_revision,
            0,
            NewProjectCommandPayload(new_path, False),
        )
    )
    assert first.continuation is not None
    first_token = first.continuation.continuation_id
    assert first_token is not None
    assert session.continue_document_switch().status is DocumentStatus.READY

    second_preview = _FailingDocumentPreview()
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        preview=second_preview,
    )
    latest = router.snapshot()
    second = router.dispatch(
        _gate_invocation(
            CommandId.DOCUMENT_OPEN,
            latest,
            payload=OpenProjectCommandPayload(open_path),
        )
    )

    assert second.status is CommandResultStatus.PENDING
    assert second.continuation is not None
    second_token = second.continuation.continuation_id
    assert second_token is not None and second_token != first_token
    assert set(router._continuation_registry) == {  # type: ignore[attr-defined]
        first_token,
        second_token,
    }
    assert router._used_continuation_ids == {  # type: ignore[attr-defined]
        first_token,
        second_token,
    }
    assert router._continuation_registry[first_token].command_id is CommandId.DOCUMENT_NEW  # type: ignore[attr-defined]
    assert router._continuation_registry[second_token].command_id is CommandId.DOCUMENT_OPEN  # type: ignore[attr-defined]
    assert first_preview.close_calls == 2
    assert second_preview.close_calls == 1


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_child_pending_without_opening_is_owner_error_and_installs_no_token(
    command_id: CommandId,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _document_session()
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.CHILD_CLOSE_PENDING,
        "inconsistent pending",
        "switch_child",
        operation_id="not-installed",
    )

    def raise_pending(*args, **kwargs):
        raise owner_error

    method_name = (
        "new_project"
        if command_id is CommandId.DOCUMENT_NEW
        else "open_project"
    )
    monkeypatch.setattr(DocumentSession, method_name, raise_pending)

    result = router.dispatch(
        CommandInvocation(
            command_id,
            None,
            0,
            0,
            _document_switch_payload(
                command_id,
                _absolute(f"inconsistent-{command_id.name.casefold()}.movix"),
            ),
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value,
        "inconsistent pending",
        phase="switch_child",
    )
    assert result.continuation is None
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("command_id", "behavior"),
    (
        (CommandId.DOCUMENT_NEW, "exception"),
        (CommandId.DOCUMENT_OPEN, "return"),
    ),
)
def test_new_open_unknown_exception_and_return_violation_propagate_without_c(
    command_id: CommandId,
    behavior: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _document_session()
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    error = RuntimeError("unknown document switch failure")

    def invalid_handler(*args, **kwargs):
        if behavior == "exception":
            raise error
        return object()

    method_name = (
        "new_project"
        if command_id is CommandId.DOCUMENT_NEW
        else "open_project"
    )
    monkeypatch.setattr(DocumentSession, method_name, invalid_handler)
    invocation = CommandInvocation(
        command_id,
        None,
        0,
        0,
        _document_switch_payload(
            command_id,
            _absolute(f"invalid-owner-{command_id.name.casefold()}.movix"),
        ),
    )

    if behavior == "exception":
        with pytest.raises(RuntimeError) as raised:
            router.dispatch(invocation)
        assert raised.value is error
    else:
        with pytest.raises(TypeError, match="must return DocumentState"):
            router.dispatch(invocation)

    assert provider.calls == 2
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert router._continuation_registry == {}  # type: ignore[attr-defined]


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_new_open_post_handler_projection_failure_propagates_at_third_resolve(
    command_id: CommandId,
) -> None:
    target = _absolute(f"post-projection-{command_id.name.casefold()}.movix")
    storage = FakeProjectStorage()
    if command_id is CommandId.DOCUMENT_OPEN:
        storage.add_file(
            target,
            json.dumps(
                make_scenario().project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    session = DocumentSession(storage=storage)
    context = _no_document_context(session)
    provider = _ContextProvider(context, context, object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                command_id,
                None,
                0,
                0,
                _document_switch_payload(command_id, target),
            )
        )

    assert provider.calls == 3
    assert session.state.status is DocumentStatus.READY
    assert session.state.path == target


def test_open_owner_failure_preserves_old_active_project() -> None:
    session, storage = _document_route_session(
        source_name="open-failure-old.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    old_state = session.state
    old_project = session.current_project
    old_editing = session.timeline_edit_session
    target = _absolute("open-failure-invalid.movix")
    storage.add_file(target, b"not-json")
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_OPEN,
            old_state.session_id,
            old_state.state_revision,
            0,
            OpenProjectCommandPayload(target),
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is not None
    assert result.error.code == DocumentSessionErrorCode.INVALID_JSON.value
    assert session.state.status is DocumentStatus.READY
    assert session.state.session_id == old_state.session_id
    assert session.state.path == old_state.path
    assert session.current_project is old_project
    assert session.timeline_edit_session is old_editing
    assert provider.calls == 3


# ---------------------------------------------------------------------------
# Close Project route and CLOSE_PROJECT token installation (D2b2d1)
# ---------------------------------------------------------------------------


def test_clean_close_calls_fresh_owner_with_exact_request_and_returns_terminal_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="close-clean.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    effects = storage.effects
    calls: list[tuple[DocumentSession, CloseProjectRequest]] = []
    original = DocumentSession.close_project

    def record_close(
        self: DocumentSession,
        request: CloseProjectRequest,
    ) -> DocumentState:
        calls.append((self, request))
        return original(self, request)

    monkeypatch.setattr(DocumentSession, "close_project", record_close)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot.session_id is None
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert calls == [(session, CloseProjectRequest(discard_dirty=False))]
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert session.current_project is None
    assert storage.effects == effects
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


def test_clean_close_rejects_dirty_payload_without_calling_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="close-clean-payload.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("clean Close must reject a dirty decision")

    monkeypatch.setattr(DocumentSession, "close_project", forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            CloseProjectCommandPayload(
                DocumentDirtyAction.DISCARD,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_payload_invalid"
    assert session.state.status is DocumentStatus.READY
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize("revision_delta", (None, 1), ids=("missing", "stale"))
def test_dirty_close_missing_or_stale_decision_requests_fresh_dirty_dialog_b(
    revision_delta: int | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"close-dirty-{revision_delta}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("dirty dialog must not call Close or Save")

    monkeypatch.setattr(DocumentSession, "close_project", forbidden)
    monkeypatch.setattr(DocumentSession, "save_project", forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    revision = session.state.project_revision
    payload = (
        None
        if revision_delta is None
        else CloseProjectCommandPayload(
            DocumentDirtyAction.DISCARD,
            revision + revision_delta,
        )
    )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.DOCUMENT_CLOSE,
        document_project_revision=revision,
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.effect is result.continuation is None
    assert session.state.is_dirty
    assert storage.effects == effects
    assert provider.calls == 2


def test_dirty_close_discard_constructs_exact_request_without_storage_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="close-discard.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    effects = storage.effects
    calls: list[CloseProjectRequest] = []
    original = DocumentSession.close_project

    def record_close(
        self: DocumentSession,
        request: CloseProjectRequest,
    ) -> DocumentState:
        assert self is session
        calls.append(request)
        return original(self, request)

    monkeypatch.setattr(DocumentSession, "close_project", record_close)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            CloseProjectCommandPayload(
                DocumentDirtyAction.DISCARD,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert calls == [CloseProjectRequest(discard_dirty=True)]
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert storage.effects == effects
    assert provider.calls == 3


def test_dirty_canonical_close_save_reinvokes_without_calling_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="close-save.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    close_calls: list[str] = []

    def forbidden_close(*args, **kwargs):
        close_calls.append("close")
        raise AssertionError("Save success must not Close in the same dispatch")

    monkeypatch.setattr(DocumentSession, "close_project", forbidden_close)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            CloseProjectCommandPayload(
                DocumentDirtyAction.SAVE,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.DOCUMENT_CLOSE,
        session.state.session_id,
    )
    assert result.continuation.continuation_id is None
    assert not session.state.is_dirty
    assert session.state.status is DocumentStatus.READY
    assert close_calls == []
    assert sum(
        phase is ProjectStoragePhase.PUBLISH for _, phase in storage.effects
    ) == 1
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "close-legacy.movix.json"),
        (DocumentSourceKind.RECOVERED, "close-recovered.movix"),
    ),
)
def test_dirty_legacy_recovered_close_save_requests_save_as_b_without_owner(
    source_kind: DocumentSourceKind,
    source_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("legacy/recovered Close Save must request Save As")

    for method_name in ("save_project", "save_project_as", "close_project"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    revision = session.state.project_revision
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            CloseProjectCommandPayload(DocumentDirtyAction.SAVE, revision),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.DOCUMENT_CLOSE,
        document_project_revision=revision,
    )
    assert session.state.source_kind is source_kind
    assert session.state.is_dirty
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "close-save-as-legacy.movix.json"),
        (DocumentSourceKind.RECOVERED, "close-save-as-recovered.movix"),
    ),
)
def test_dirty_legacy_recovered_close_save_as_reinvokes_without_close(
    source_kind: DocumentSourceKind,
    source_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )

    def forbidden_close(*args, **kwargs):
        raise AssertionError("Save As success must not Close in the same dispatch")

    monkeypatch.setattr(DocumentSession, "close_project", forbidden_close)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    target = _absolute(f"{source_kind.value}-close-target.json")
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                target,
                True,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.DOCUMENT_CLOSE,
        session.state.session_id,
    )
    assert session.state.path == target.with_suffix(".movix")
    assert session.state.source_kind is DocumentSourceKind.CANONICAL
    assert not session.state.is_dirty
    assert target.with_suffix(".movix") in storage.paths
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "close-save-as-stale.movix.json"),
        (DocumentSourceKind.RECOVERED, "close-save-as-stale-recovered.movix"),
    ),
)
def test_close_save_as_stale_revision_re_requests_fresh_target_without_owner(
    source_kind: DocumentSourceKind,
    source_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("stale Close Save As target must call no owner")

    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    monkeypatch.setattr(DocumentSession, "close_project", forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    revision = session.state.project_revision
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                _absolute("close-save-as-stale-target.movix"),
                False,
                revision + 1,
            ),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.DOCUMENT_CLOSE,
        document_project_revision=revision,
    )
    assert session.state.source_kind is source_kind
    assert session.state.is_dirty
    assert storage.effects == effects
    assert provider.calls == 2


@pytest.mark.parametrize("save_kind", ("canonical", "save_as"))
def test_close_save_failure_returns_owner_error_and_never_calls_close(
    save_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_kind = (
        DocumentSourceKind.CANONICAL
        if save_kind == "canonical"
        else DocumentSourceKind.LEGACY
    )
    source_name = (
        "close-save-failure.movix"
        if save_kind == "canonical"
        else "close-save-as-failure.movix.json"
    )
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    storage.fail_next(
        ProjectStoragePhase.WRITE,
        message=f"{save_kind} failed",
    )

    def forbidden_close(*args, **kwargs):
        raise AssertionError("failed Save/Save As must never call Close")

    monkeypatch.setattr(DocumentSession, "close_project", forbidden_close)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    payload: CloseProjectCommandPayload | SaveAsCommandPayload
    if save_kind == "canonical":
        payload = CloseProjectCommandPayload(
            DocumentDirtyAction.SAVE,
            session.state.project_revision,
        )
    else:
        payload = SaveAsCommandPayload(
            _absolute("close-save-as-failure-target.movix"),
            False,
            session.state.project_revision,
        )

    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == DocumentSessionErrorCode.WRITE_FAILED.value
    assert result.error.message == f"{save_kind} failed"
    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


def test_close_dialog_cancel_uses_snapshot_a_and_never_calls_document_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="close-dialog-cancel.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("dialog cancel must not call a document owner")

    for method_name in ("save_project", "save_project_as", "close_project"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
            CommandDialogCancelledPayload(CommandDialogKind.DOCUMENT_DIRTY),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_CANCELLED
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert storage.effects == effects
    assert provider.calls == 1


def test_close_document_error_maps_every_field_and_uses_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name="close-owner-error.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.OPERATION_FAILED,
        "close owner failed",
        "close_child",
        operation_id="close-operation",
        path=_absolute("close-owner-error.movix"),
        cause_code="preview_close_failed",
        cause_path="audio/device",
        details=(("child_kind", "preview"), ("retryable", "true")),
    )

    def fail_close(
        self: DocumentSession,
        request: CloseProjectRequest,
    ) -> DocumentState:
        assert self is session
        assert request == CloseProjectRequest()
        raise owner_error

    monkeypatch.setattr(DocumentSession, "close_project", fail_close)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.OPERATION_FAILED.value,
        "close owner failed",
        phase="close_child",
        details=(
            ("cause_code", "preview_close_failed"),
            ("cause_path", "audio/device"),
            ("child_kind", "preview"),
            ("retryable", "true"),
        ),
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert session.state.status is DocumentStatus.READY
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize("normal_return", (False, True), ids=("child-error", "normal"))
def test_close_closing_installs_bound_token_with_optional_child_error(
    normal_return: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name=f"close-pending-{normal_return}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    session_id = session.state.session_id
    assert session_id is not None
    preview = _FailingDocumentPreview()
    session.attach_child_coordinators(session_id=session_id, preview=preview)
    if normal_return:
        original = DocumentSession.close_project

        def return_closing(
            self: DocumentSession,
            request: CloseProjectRequest,
        ) -> DocumentState:
            try:
                original(self, request)
            except DocumentSessionError as error:
                assert error.code is DocumentSessionErrorCode.CHILD_CLOSE_PENDING
                return self.state
            raise AssertionError("failing preview must keep Close CLOSING")

        monkeypatch.setattr(DocumentSession, "close_project", return_closing)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.continuation is not None
    assert result.continuation.kind is CommandContinuationKind.CLOSE_PROJECT
    assert result.continuation.command_id is CommandId.DOCUMENT_CLOSE
    assert result.continuation.session_id == result.snapshot.session_id == session_id
    token = result.continuation.continuation_id
    assert token is not None and len(token) == 32
    record = router._continuation_registry[token]  # type: ignore[attr-defined]
    assert record.command_id is CommandId.DOCUMENT_CLOSE
    assert record.session_id == session_id
    assert record.operation_id == session.state.operation_id
    assert record.purpose is CommandContinuationKind.CLOSE_PROJECT
    assert (result.error is None) is normal_return
    if result.error is not None:
        assert result.error.owner == "document"
        assert result.error.code == DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value
    assert session.state.status is DocumentStatus.CLOSING
    assert preview.close_calls == 1
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == 3


def test_close_is_rejected_by_snapshot_a_export_gate_without_owner_or_exit_dialog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name="close-export-active.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    editing = _editing_for(session)
    export = _export_for(
        session,
        ExportCommandObservation("active-job", True, None, None),
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("export gate must stop before DocumentSession Close")

    monkeypatch.setattr(DocumentSession, "close_project", forbidden)
    context = _ready_context(
        session,
        timeline_editing=editing,
        export=export,
    )
    provider = _ContextProvider(context)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == CommandReasonCode.EXPORT_ACTIVE.value
    assert result.dialog is None
    assert session.state.status is DocumentStatus.READY
    assert export.calls == ["observe"]
    assert provider.calls == 1


@pytest.mark.parametrize("failure", ("unknown", "return", "result_mismatch", "status"))
def test_close_owner_protocol_failures_propagate_without_token(
    failure: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name=f"close-protocol-{failure}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    original_state = session.state
    unknown = LookupError("unknown close failure")

    def invalid(
        self: DocumentSession,
        request: CloseProjectRequest,
    ) -> object:
        if failure == "unknown":
            raise unknown
        if failure == "return":
            return object()
        if failure == "result_mismatch":
            DocumentSession.close_project(self, request)
            return original_state
        return self.state

    original = DocumentSession.close_project
    if failure == "result_mismatch":
        def mismatch(
            self: DocumentSession,
            request: CloseProjectRequest,
        ) -> DocumentState:
            original(self, request)
            return original_state

        handler = mismatch
    else:
        handler = invalid
    monkeypatch.setattr(DocumentSession, "close_project", handler)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.DOCUMENT_CLOSE,
        session.state.session_id,
        session.state.state_revision,
        0,
    )

    if failure == "unknown":
        with pytest.raises(LookupError) as raised:
            router.dispatch(invocation)
        assert raised.value is unknown
        assert provider.calls == 2
    elif failure == "return":
        with pytest.raises(TypeError, match="must return DocumentState"):
            router.dispatch(invocation)
        assert provider.calls == 2
    elif failure == "result_mismatch":
        with pytest.raises(RuntimeError, match="does not match"):
            router.dispatch(invocation)
        assert provider.calls == 3
    else:
        with pytest.raises(RuntimeError, match="CLOSING or NO_DOCUMENT"):
            router.dispatch(invocation)
        assert provider.calls == 3
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert router._used_continuation_ids == set()  # type: ignore[attr-defined]


def test_close_post_handler_projection_failure_propagates_without_token() -> None:
    session, _ = _document_route_session(
        source_name="close-post-projection.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    context = _ready_context(session, timeline_editing=_editing_for(session))
    provider = _ContextProvider(context, context, object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                CommandId.DOCUMENT_CLOSE,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert router._used_continuation_ids == set()  # type: ignore[attr-defined]
    assert provider.calls == 3


# ---------------------------------------------------------------------------
# DOCUMENT_SWITCH continuation routing and token lifecycle (D2b2c1b2)
# ---------------------------------------------------------------------------


class _DocumentLifecycleExport:
    def __init__(self, *, active: bool = False) -> None:
        self.active = active
        self.active_queries = 0
        self.cancel_calls = 0
        self.close_calls = 0

    @property
    def has_active_job(self) -> bool:
        self.active_queries += 1
        return self.active

    def cancel(self) -> None:
        self.cancel_calls += 1

    def close(self) -> None:
        self.close_calls += 1


def _start_router_document_switch_pending(
    command_id: CommandId,
    *,
    label: str,
    preview_failures: int = 1,
    attach_export: bool = False,
) -> tuple[
    DocumentSession,
    FakeProjectStorage,
    _LiveDocumentContextProvider,
    CommandRouter,
    CommandResult,
    _FailingDocumentPreview,
    _DocumentLifecycleExport | None,
    Path,
]:
    session, storage = _document_route_session(
        source_name=f"{label}-old.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    session_id = session.state.session_id
    assert session_id is not None
    preview = _FailingDocumentPreview(failures=preview_failures)
    export = _DocumentLifecycleExport() if attach_export else None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    target = _absolute(f"{label}-target.movix")
    if command_id is CommandId.DOCUMENT_OPEN:
        storage.add_file(
            target,
            json.dumps(
                make_scenario().project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    pending = router.dispatch(
        CommandInvocation(
            command_id,
            session_id,
            session.state.state_revision,
            0,
            _document_switch_payload(command_id, target),
        )
    )
    assert pending.status is CommandResultStatus.PENDING
    assert pending.continuation is not None
    assert pending.continuation.continuation_id is not None
    assert session.state.status is DocumentStatus.OPENING
    return (
        session,
        storage,
        provider,
        router,
        pending,
        preview,
        export,
        target,
    )


def _continue_invocation(
    pending: CommandResult,
    *,
    command_id: CommandId | None = None,
    session_id: str | None | object = Ellipsis,
    document_revision: int | None = None,
    command_revision: int | None = None,
    payload: CommandPayload = None,
    continuation_id: str | None | object = Ellipsis,
) -> CommandInvocation:
    continuation = pending.continuation
    assert continuation is not None
    actual_session_id = (
        pending.snapshot.session_id if session_id is Ellipsis else session_id
    )
    actual_continuation_id = (
        continuation.continuation_id
        if continuation_id is Ellipsis
        else continuation_id
    )
    return CommandInvocation(
        pending.command_id if command_id is None else command_id,
        actual_session_id,  # type: ignore[arg-type]
        (
            pending.snapshot.document_revision
            if document_revision is None
            else document_revision
        ),
        (
            pending.snapshot.command_revision
            if command_revision is None
            else command_revision
        ),
        payload,
        actual_continuation_id,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("invocation", (None, {}, object()))
def test_continue_pending_requires_invocation_before_resolving(
    invocation: object,
) -> None:
    provider = _ContextProvider()
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="CommandInvocation"):
        router.continue_pending(invocation)  # type: ignore[arg-type]

    assert provider.calls == 0


@pytest.mark.parametrize("stale_field", ("session", "command_revision"))
def test_document_switch_continuation_stale_returns_a_without_owner_or_consumption(
    stale_field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label=f"continue-stale-{stale_field}",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("stale continuation must not call its owner")

    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    invocation = _continue_invocation(
        pending,
        session_id=(
            "stale-session"
            if stale_field == "session"
            else pending.snapshot.session_id
        ),
        command_revision=(
            pending.snapshot.command_revision + 1
            if stale_field == "command_revision"
            else pending.snapshot.command_revision
        ),
    )

    result = router.continue_pending(invocation)

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert result.snapshot == pending.snapshot
    assert token in router._continuation_registry  # type: ignore[attr-defined]
    assert token in router._used_continuation_ids  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.OPENING
    assert provider.calls == calls_before + 1


def test_document_revision_change_does_not_stale_and_opening_disabled_does_not_gate() -> None:
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-document-revision",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert not pending.snapshot.state_for(CommandId.DOCUMENT_NEW).enabled
    assert (
        pending.snapshot.state_for(CommandId.DOCUMENT_NEW).reason_code
        is CommandReasonCode.DOCUMENT_OPENING
    )
    calls_before = provider.calls

    result = router.continue_pending(
        _continue_invocation(
            pending,
            document_revision=pending.snapshot.document_revision + 100,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot.session_id == session.state.session_id
    assert session.state.status is DocumentStatus.READY
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert token in router._used_continuation_ids  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_continuation_structure_gate_priority_preserves_live_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, provider, router, pending, _, _, target = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-structure",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("invalid continuation structure must not call owner")

    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    stale = router.continue_pending(
        _continue_invocation(
            pending,
            session_id="stale-session",
            payload=NewProjectCommandPayload(target, False),
            continuation_id=None,
        )
    )
    missing = router.continue_pending(
        _continue_invocation(pending, continuation_id=None)
    )
    with_payload = router.continue_pending(
        _continue_invocation(
            pending,
            payload=NewProjectCommandPayload(target, False),
        )
    )

    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert stale.error is not None and stale.error.code == "command_state_stale"
    assert missing.status is CommandResultStatus.REJECTED
    assert missing.error is not None
    assert missing.error.code == "command_continuation_invalid"
    assert with_payload.status is CommandResultStatus.REJECTED
    assert with_payload.error is not None
    assert with_payload.error.code == "command_payload_invalid"
    assert all(result.snapshot == pending.snapshot for result in (stale, missing, with_payload))
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.OPENING
    assert provider.calls == 6


@pytest.mark.parametrize(
    "invalid_case",
    (
        "unknown",
        "swap_new_open",
        "document_close",
        "application_exit",
        "other_command",
        "record_session",
        "record_operation",
        "record_purpose",
        "record_token",
    ),
)
def test_invalid_document_switch_correlation_never_calls_owner_or_mutates_tokens(
    invalid_case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    command_id = (
        CommandId.DOCUMENT_OPEN
        if invalid_case == "swap_new_open"
        else CommandId.DOCUMENT_NEW
    )
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label=f"continue-invalid-{invalid_case}",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert token is not None
    invocation_token = token
    if invalid_case == "unknown":
        invocation_token = "f" * 32
    elif invalid_case == "document_close":
        command_id = CommandId.DOCUMENT_CLOSE
    elif invalid_case == "application_exit":
        command_id = CommandId.APPLICATION_EXIT
    elif invalid_case == "other_command":
        command_id = CommandId.PLAYBACK_TOGGLE
    elif invalid_case in {
        "record_session",
        "record_operation",
        "record_purpose",
        "record_token",
    }:
        record = router._continuation_registry[token]  # type: ignore[attr-defined]
        if invalid_case == "record_session":
            object.__setattr__(record, "session_id", "another-session")
        elif invalid_case == "record_operation":
            object.__setattr__(record, "operation_id", "another-operation")
        elif invalid_case == "record_purpose":
            object.__setattr__(
                record,
                "purpose",
                CommandContinuationKind.CLOSE_PROJECT,
            )
        else:
            object.__setattr__(record, "continuation_id", "e" * 32)

    registry_before = dict(router._continuation_registry)  # type: ignore[attr-defined]
    used_before = set(router._used_continuation_ids)  # type: ignore[attr-defined]
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("invalid correlation must not call document owner")

    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    result = router.continue_pending(
        _continue_invocation(
            pending,
            command_id=command_id,
            continuation_id=invocation_token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_continuation_invalid"
    assert result.snapshot == pending.snapshot
    assert router._continuation_registry == registry_before  # type: ignore[attr-defined]
    assert router._used_continuation_ids == used_before  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.OPENING
    assert provider.calls == calls_before + 1


def test_non_opening_live_record_is_invalid_without_owner_or_consumption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-non-opening",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert session.continue_document_switch().status is DocumentStatus.READY
    latest = router.snapshot()
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("terminal state must reject before owner")

    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    result = router.continue_pending(
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            latest.session_id,
            latest.document_revision,
            latest.command_revision,
            continuation_id=token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_continuation_invalid"
    assert token in router._continuation_registry  # type: ignore[attr-defined]
    assert token in router._used_continuation_ids  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 1


@pytest.mark.parametrize("command_id", (CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN))
def test_real_document_switch_continuation_reaches_ready_and_consumes_live_record(
    command_id: CommandId,
) -> None:
    session, storage, provider, router, pending, preview, _, target = (
        _start_router_document_switch_pending(
            command_id,
            label=f"continue-real-{command_id.name.casefold()}",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    old_session_id = pending.snapshot.session_id
    old_editing = session.timeline_edit_session
    load_calls = sum(
        phase is ProjectStoragePhase.LOAD for _, phase in storage.effects
    )
    publish_calls = sum(
        phase is ProjectStoragePhase.PUBLISH for _, phase in storage.effects
    )
    calls_before = provider.calls

    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot.session_id == session.state.session_id
    assert result.snapshot.session_id != old_session_id
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert session.state.status is DocumentStatus.READY
    assert session.state.path == target
    assert session.timeline_edit_session is not old_editing
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert token in router._used_continuation_ids  # type: ignore[attr-defined]
    assert preview.close_calls == 2
    assert sum(
        phase is ProjectStoragePhase.LOAD for _, phase in storage.effects
    ) == load_calls
    assert sum(
        phase is ProjectStoragePhase.PUBLISH for _, phase in storage.effects
    ) == publish_calls
    if command_id is CommandId.DOCUMENT_NEW:
        assert publish_calls == 1
        assert target in storage.paths
    else:
        assert load_calls == 2
    assert provider.calls == calls_before + 2


def test_consumed_document_switch_token_is_stably_invalid_and_never_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-consumed",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert router.continue_pending(_continue_invocation(pending)).status is CommandResultStatus.EXECUTED
    latest = router.snapshot()
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("consumed token must not call owner")

    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    result = router.continue_pending(
        CommandInvocation(
            CommandId.DOCUMENT_NEW,
            latest.session_id,
            latest.document_revision,
            latest.command_revision,
            continuation_id=token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_continuation_invalid"
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 1


def test_child_pending_reuses_exact_token_and_only_retries_remaining_child() -> None:
    session, _, provider, router, pending, preview, export, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-retry",
            preview_failures=2,
            attach_export=True,
        )
    )
    assert export is not None
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert export.close_calls == 1
    assert preview.close_calls == 1
    calls_before = provider.calls

    still_pending = router.continue_pending(_continue_invocation(pending))

    assert still_pending.status is CommandResultStatus.PENDING
    assert still_pending.error is not None
    assert still_pending.error.owner == "document"
    assert (
        still_pending.error.code
        == DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value
    )
    assert still_pending.continuation == CommandContinuation(
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandId.DOCUMENT_NEW,
        still_pending.snapshot.session_id,
        token,
    )
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert export.close_calls == 1
    assert preview.close_calls == 2
    assert provider.calls == calls_before + 2

    completed = router.continue_pending(_continue_invocation(still_pending))

    assert completed.status is CommandResultStatus.EXECUTED
    assert session.state.status is DocumentStatus.READY
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert export.close_calls == 1
    assert preview.close_calls == 3
    assert provider.calls == calls_before + 4


def test_child_pending_document_error_mapping_preserves_all_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_OPEN,
            label="continue-error-fields",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.CHILD_CLOSE_PENDING,
        "mapped child pending",
        "switch_child_custom",
        operation_id=session.state.operation_id,
        path=_absolute("continue-error-fields-target.movix"),
        cause_code="decoder_close_failed",
        cause_path="audio/decoder",
        details=(("purpose", "open_project"), ("child_kind", "preview")),
    )

    def fail(self: DocumentSession) -> DocumentState:
        raise owner_error

    monkeypatch.setattr(DocumentSession, "continue_document_switch", fail)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == owner_error.code.value
    assert result.error.message == owner_error.message
    assert result.error.phase == owner_error.phase
    assert dict(result.error.details) == {
        "cause_code": "decoder_close_failed",
        "cause_path": "audio/decoder",
        "child_kind": "preview",
        "purpose": "open_project",
    }
    assert result.continuation is not None
    assert result.continuation.continuation_id == token
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_normal_opening_return_reuses_token_without_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-normal-opening",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]

    def remain_opening(self: DocumentSession) -> DocumentState:
        return self.state

    monkeypatch.setattr(
        DocumentSession,
        "continue_document_switch",
        remain_opening,
    )
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is None
    assert result.continuation is not None
    assert result.continuation.continuation_id == token
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_non_child_document_error_returns_owner_error_c_without_consumption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-owner-error",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.OPERATION_FAILED,
        "structured continuation failure",
        "continue_switch",
        details=(("reason", "test_failure"),),
    )

    def fail(self: DocumentSession) -> DocumentState:
        raise owner_error

    monkeypatch.setattr(DocumentSession, "continue_document_switch", fail)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.OPERATION_FAILED.value,
        "structured continuation failure",
        phase="continue_switch",
        details=(("reason", "test_failure"),),
    )
    assert result.continuation is None
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


@pytest.mark.parametrize("behavior", ("wrong_return", "unknown_exception"))
def test_continuation_owner_protocol_failures_propagate_without_c_or_consumption(
    behavior: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label=f"continue-owner-protocol-{behavior}",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    unknown = LookupError("unknown continuation failure")

    def invalid(self: DocumentSession) -> object:
        if behavior == "unknown_exception":
            raise unknown
        return object()

    monkeypatch.setattr(DocumentSession, "continue_document_switch", invalid)
    calls_before = provider.calls
    if behavior == "unknown_exception":
        with pytest.raises(LookupError) as raised:
            router.continue_pending(_continue_invocation(pending))
        assert raised.value is unknown
    else:
        with pytest.raises(TypeError, match="must return DocumentState"):
            router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 1


def test_continuation_post_projection_failure_propagates_without_consumption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, _, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label="continue-post-projection",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    context = CommandRouteContext(
        session,
        _editing_for(session),
        None,
        None,
        _interaction(),
    )
    failing_provider = _ContextProvider(context, object())
    router._context_provider = failing_provider  # type: ignore[attr-defined]

    def remain_opening(self: DocumentSession) -> DocumentState:
        return self.state

    monkeypatch.setattr(
        DocumentSession,
        "continue_document_switch",
        remain_opening,
    )
    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert failing_provider.calls == 2


@pytest.mark.parametrize("violation", ("result_mismatch", "illegal_status"))
def test_continuation_projection_contract_violation_does_not_consume_token(
    violation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, provider, router, pending, _, _, _ = (
        _start_router_document_switch_pending(
            CommandId.DOCUMENT_NEW,
            label=f"continue-contract-{violation}",
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    opening = session.state
    original = DocumentSession.continue_document_switch

    def violate(self: DocumentSession) -> DocumentState:
        if violation == "result_mismatch":
            assert original(self).status is DocumentStatus.READY
            return opening
        self._status = DocumentStatus.SAVING  # type: ignore[attr-defined]
        return self.state

    monkeypatch.setattr(DocumentSession, "continue_document_switch", violate)
    calls_before = provider.calls
    match = "does not match" if violation == "result_mismatch" else "OPENING or READY"
    with pytest.raises(RuntimeError, match=match):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


# ---------------------------------------------------------------------------
# CLOSE_PROJECT continuation routing and token lifecycle (D2b2d1)
# ---------------------------------------------------------------------------


def _start_router_close_pending(
    *,
    label: str,
    preview_failures: int = 1,
    attach_export: bool = False,
) -> tuple[
    DocumentSession,
    _LiveDocumentContextProvider,
    CommandRouter,
    CommandResult,
    _FailingDocumentPreview,
    _DocumentLifecycleExport | None,
]:
    session, _ = _document_route_session(
        source_name=f"{label}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    session_id = session.state.session_id
    assert session_id is not None
    preview = _FailingDocumentPreview(failures=preview_failures)
    export = _DocumentLifecycleExport() if attach_export else None
    session.attach_child_coordinators(
        session_id=session_id,
        export=export,
        preview=preview,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    pending = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session_id,
            session.state.state_revision,
            0,
        )
    )
    assert pending.status is CommandResultStatus.PENDING
    assert pending.continuation is not None
    assert pending.continuation.kind is CommandContinuationKind.CLOSE_PROJECT
    assert pending.continuation.continuation_id is not None
    assert session.state.status is DocumentStatus.CLOSING
    return session, provider, router, pending, preview, export


@pytest.mark.parametrize("stale_field", ("session", "command_revision"))
def test_close_continuation_stale_returns_a_without_owner_or_consumption(
    stale_field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _ = _start_router_close_pending(
        label=f"close-continue-stale-{stale_field}"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("stale Close continuation must not call owner")

    monkeypatch.setattr(DocumentSession, "continue_close_project", forbidden)
    result = router.continue_pending(
        _continue_invocation(
            pending,
            session_id=(
                "stale-session"
                if stale_field == "session"
                else pending.snapshot.session_id
            ),
            command_revision=(
                pending.snapshot.command_revision + 1
                if stale_field == "command_revision"
                else pending.snapshot.command_revision
            ),
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert result.snapshot == pending.snapshot
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSING
    assert provider.calls == calls_before + 1


def test_close_continuation_ignores_document_revision_and_disabled_command_state() -> None:
    session, provider, router, pending, preview, _ = _start_router_close_pending(
        label="close-continue-document-revision"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert not pending.snapshot.state_for(CommandId.DOCUMENT_CLOSE).enabled
    assert (
        pending.snapshot.state_for(CommandId.DOCUMENT_CLOSE).reason_code
        is CommandReasonCode.DOCUMENT_CLOSING
    )
    calls_before = provider.calls

    result = router.continue_pending(
        _continue_invocation(
            pending,
            document_revision=pending.snapshot.document_revision + 100,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot.session_id is None
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert preview.close_calls == 2
    assert provider.calls == calls_before + 2


def test_close_continuation_structure_gate_preserves_live_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _ = _start_router_close_pending(
        label="close-continue-structure"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("invalid Close continuation must not call owner")

    monkeypatch.setattr(DocumentSession, "continue_close_project", forbidden)
    stale = router.continue_pending(
        _continue_invocation(
            pending,
            session_id="stale-session",
            payload=CloseProjectCommandPayload(DocumentDirtyAction.DISCARD, 0),
            continuation_id=None,
        )
    )
    missing = router.continue_pending(
        _continue_invocation(pending, continuation_id=None)
    )
    with_payload = router.continue_pending(
        _continue_invocation(
            pending,
            payload=CloseProjectCommandPayload(DocumentDirtyAction.DISCARD, 0),
        )
    )

    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert stale.error is not None and stale.error.code == "command_state_stale"
    assert missing.status is CommandResultStatus.REJECTED
    assert missing.error is not None
    assert missing.error.code == "command_continuation_invalid"
    assert with_payload.status is CommandResultStatus.REJECTED
    assert with_payload.error is not None
    assert with_payload.error.code == "command_payload_invalid"
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSING
    assert provider.calls == 6


@pytest.mark.parametrize(
    "invalid_case",
    (
        "unknown",
        "cross_command",
        "record_session",
        "record_operation",
        "record_purpose",
        "record_token",
    ),
)
def test_invalid_close_correlation_never_calls_owner_or_mutates_tokens(
    invalid_case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _ = _start_router_close_pending(
        label=f"close-continue-invalid-{invalid_case}"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert token is not None
    command_id = CommandId.DOCUMENT_CLOSE
    invocation_token = token
    record = router._continuation_registry[token]  # type: ignore[attr-defined]
    if invalid_case == "unknown":
        invocation_token = "f" * 32
    elif invalid_case == "cross_command":
        command_id = CommandId.APPLICATION_EXIT
    elif invalid_case == "record_session":
        object.__setattr__(record, "session_id", "another-session")
    elif invalid_case == "record_operation":
        object.__setattr__(record, "operation_id", "another-operation")
    elif invalid_case == "record_purpose":
        object.__setattr__(
            record,
            "purpose",
            CommandContinuationKind.DOCUMENT_SWITCH,
        )
    elif invalid_case == "record_token":
        object.__setattr__(record, "continuation_id", "e" * 32)
    registry_before = dict(router._continuation_registry)  # type: ignore[attr-defined]
    used_before = set(router._used_continuation_ids)  # type: ignore[attr-defined]
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("invalid Close correlation must not call owner")

    monkeypatch.setattr(DocumentSession, "continue_close_project", forbidden)
    result = router.continue_pending(
        _continue_invocation(
            pending,
            command_id=command_id,
            continuation_id=invocation_token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.owner == "router"
    assert result.error.code == "command_continuation_invalid"
    assert router._continuation_registry == registry_before  # type: ignore[attr-defined]
    assert router._used_continuation_ids == used_before  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSING
    assert provider.calls == calls_before + 1


def test_close_child_retry_reuses_exact_token_and_only_retries_remaining_child() -> None:
    session, provider, router, pending, preview, export = (
        _start_router_close_pending(
            label="close-continue-retry",
            preview_failures=2,
            attach_export=True,
        )
    )
    assert export is not None
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert export.close_calls == 1
    assert preview.close_calls == 1
    calls_before = provider.calls

    still_pending = router.continue_pending(_continue_invocation(pending))

    assert still_pending.status is CommandResultStatus.PENDING
    assert still_pending.error is not None
    assert still_pending.error.owner == "document"
    assert still_pending.error.code == DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value
    assert still_pending.continuation == CommandContinuation(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        still_pending.snapshot.session_id,
        token,
    )
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert export.close_calls == 1
    assert preview.close_calls == 2
    assert provider.calls == calls_before + 2

    completed = router.continue_pending(_continue_invocation(still_pending))

    assert completed.status is CommandResultStatus.EXECUTED
    assert completed.snapshot.session_id is None
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert export.close_calls == 1
    assert preview.close_calls == 3
    assert provider.calls == calls_before + 4


def test_close_child_pending_error_preserves_all_fields_and_same_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _ = _start_router_close_pending(
        label="close-continue-error-fields"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.CHILD_CLOSE_PENDING,
        "mapped Close child pending",
        "close_child_custom",
        operation_id=session.state.operation_id,
        path=_absolute("close-continue-error-fields.movix"),
        cause_code="audio_device_close_failed",
        cause_path="audio/device",
        details=(("purpose", "close_project"), ("child_kind", "preview")),
    )

    def fail(self: DocumentSession) -> DocumentState:
        raise owner_error

    monkeypatch.setattr(DocumentSession, "continue_close_project", fail)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == owner_error.code.value
    assert result.error.message == owner_error.message
    assert result.error.phase == owner_error.phase
    assert dict(result.error.details) == {
        "cause_code": "audio_device_close_failed",
        "cause_path": "audio/device",
        "child_kind": "preview",
        "purpose": "close_project",
    }
    assert result.continuation is not None
    assert result.continuation.continuation_id == token
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_normal_closing_return_reuses_close_token_without_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, provider, router, pending, _, _ = _start_router_close_pending(
        label="close-continue-normal-closing"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]

    def remain_closing(self: DocumentSession) -> DocumentState:
        return self.state

    monkeypatch.setattr(DocumentSession, "continue_close_project", remain_closing)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is None
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        result.snapshot.session_id,
        token,
    )
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_close_terminal_calls_only_close_owner_and_consumes_live_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, preview, _ = _start_router_close_pending(
        label="close-continue-terminal"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("Close token must not call another continuation owner")

    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    monkeypatch.setattr(DocumentSession, "continue_exit_application", forbidden)

    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.EXECUTED
    assert result.snapshot.session_id is None
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert preview.close_calls == 2
    assert provider.calls == calls_before + 2


def test_consumed_close_token_is_invalid_without_calling_any_continuation_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _ = _start_router_close_pending(
        label="close-continue-consumed"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert router.continue_pending(_continue_invocation(pending)).status is CommandResultStatus.EXECUTED
    latest = router.snapshot()
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("consumed Close token must not call an owner")

    monkeypatch.setattr(DocumentSession, "continue_close_project", forbidden)
    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    result = router.continue_pending(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            latest.session_id,
            latest.document_revision,
            latest.command_revision,
            continuation_id=token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_continuation_invalid"
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.NO_DOCUMENT
    assert provider.calls == calls_before + 1


def test_close_non_child_owner_error_uses_snapshot_c_without_consuming_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, provider, router, pending, _, _ = _start_router_close_pending(
        label="close-continue-owner-error"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.OPERATION_FAILED,
        "structured Close continuation failure",
        "continue_close",
        details=(("reason", "test_failure"),),
    )

    def fail(self: DocumentSession) -> DocumentState:
        raise owner_error

    monkeypatch.setattr(DocumentSession, "continue_close_project", fail)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.OPERATION_FAILED.value,
        "structured Close continuation failure",
        phase="continue_close",
        details=(("reason", "test_failure"),),
    )
    assert result.continuation is None
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


@pytest.mark.parametrize("behavior", ("wrong_return", "unknown_exception"))
def test_close_continuation_owner_protocol_failure_does_not_consume_token(
    behavior: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, provider, router, pending, _, _ = _start_router_close_pending(
        label=f"close-continue-protocol-{behavior}"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    unknown = LookupError("unknown Close continuation failure")

    def invalid(self: DocumentSession) -> object:
        if behavior == "unknown_exception":
            raise unknown
        return object()

    monkeypatch.setattr(DocumentSession, "continue_close_project", invalid)
    calls_before = provider.calls
    if behavior == "unknown_exception":
        with pytest.raises(LookupError) as raised:
            router.continue_pending(_continue_invocation(pending))
        assert raised.value is unknown
    else:
        with pytest.raises(TypeError, match="must return DocumentState"):
            router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 1


def test_close_continuation_post_projection_failure_does_not_consume_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, router, pending, _, _ = _start_router_close_pending(
        label="close-continue-post-projection"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    context = CommandRouteContext(
        session,
        _editing_for(session),
        None,
        None,
        _interaction(),
    )
    failing_provider = _ContextProvider(context, object())
    router._context_provider = failing_provider  # type: ignore[attr-defined]

    def remain_closing(self: DocumentSession) -> DocumentState:
        return self.state

    monkeypatch.setattr(DocumentSession, "continue_close_project", remain_closing)
    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert failing_provider.calls == 2


@pytest.mark.parametrize("violation", ("result_mismatch", "illegal_status"))
def test_close_continuation_projection_violation_does_not_consume_token(
    violation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _ = _start_router_close_pending(
        label=f"close-continue-contract-{violation}"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    closing = session.state
    original = DocumentSession.continue_close_project

    def violate(self: DocumentSession) -> DocumentState:
        if violation == "result_mismatch":
            assert original(self).status is DocumentStatus.NO_DOCUMENT
            return closing
        self._status = DocumentStatus.SAVING  # type: ignore[attr-defined]
        return self.state

    monkeypatch.setattr(DocumentSession, "continue_close_project", violate)
    calls_before = provider.calls
    match = (
        "does not match"
        if violation == "result_mismatch"
        else "CLOSING or NO_DOCUMENT"
    )
    with pytest.raises(RuntimeError, match=match):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_same_document_operation_cannot_overwrite_close_token_with_other_purpose() -> None:
    _, _, router, pending, _, _ = _start_router_close_pending(
        label="close-continuation-conflict"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    projection = router._fresh_projection()  # type: ignore[attr-defined]

    assert router._install_close_project_continuation(projection) == token  # type: ignore[attr-defined]
    close_record = router._continuation_registry[token]  # type: ignore[attr-defined]
    router._continuation_registry[token] = command_router._DocumentContinuationRecord(  # type: ignore[attr-defined]
        token,
        CommandId.DOCUMENT_NEW,
        close_record.session_id,
        close_record.operation_id,
        CommandContinuationKind.DOCUMENT_SWITCH,
    )
    with pytest.raises(RuntimeError, match="conflicting correlation"):
        router._install_close_project_continuation(projection)  # type: ignore[attr-defined]

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]


def test_close_tokens_are_unique_and_never_reused_across_router_lifetime() -> None:
    first_path = _absolute("close-token-first.movix")
    second_path = _absolute("close-token-second.movix")
    project_bytes = json.dumps(
        make_scenario().project.to_dict(),
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    storage = FakeProjectStorage(
        {
            first_path: project_bytes,
            second_path: project_bytes,
        }
    )
    operation_ids = iter(("open-first", "close-first", "open-second", "close-second"))
    session_ids = iter(("session-first", "session-second"))
    session = DocumentSession(
        storage=storage,
        operation_id_factory=operation_ids.__next__,
        session_id_factory=session_ids.__next__,
    )
    session.open_project(OpenProjectRequest(first_path))
    first_preview = _FailingDocumentPreview()
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        preview=first_preview,
    )
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    first = router.dispatch(
        CommandInvocation(
            CommandId.DOCUMENT_CLOSE,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )
    first_token = first.continuation.continuation_id  # type: ignore[union-attr]
    assert router.continue_pending(_continue_invocation(first)).status is CommandResultStatus.EXECUTED

    session.open_project(OpenProjectRequest(second_path))
    second_preview = _FailingDocumentPreview()
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        preview=second_preview,
    )
    latest = router.snapshot()
    second = router.dispatch(
        _gate_invocation(CommandId.DOCUMENT_CLOSE, latest)
    )
    second_token = second.continuation.continuation_id  # type: ignore[union-attr]

    assert first_token is not None
    assert second_token is not None and second_token != first_token
    assert tuple(router._continuation_registry) == (second_token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {  # type: ignore[attr-defined]
        first_token,
        second_token,
    }
    assert first_preview.close_calls == 2
    assert second_preview.close_calls == 1


# ---------------------------------------------------------------------------
# Application Exit dispatch and EXIT_APPLICATION token installation (D2b2d2a)
# ---------------------------------------------------------------------------


def _active_exit_context(
    session: DocumentSession,
    *,
    job_id: str | None,
) -> tuple[_DocumentLifecycleExport, _ExportPort, _LiveDocumentContextProvider]:
    lifecycle_export = _DocumentLifecycleExport(active=job_id is not None)
    session_id = session.state.session_id
    assert session_id is not None
    session.attach_child_coordinators(
        session_id=session_id,
        export=lifecycle_export,
    )
    command_export = _export_for(
        session,
        ExportCommandObservation(
            job_id,
            job_id is not None,
            None,
            None,
        ),
    )
    provider = _LiveDocumentContextProvider(session, export=command_export)
    return lifecycle_export, command_export, provider


@pytest.mark.parametrize("active_document", (False, True), ids=("none", "clean"))
def test_exit_direct_closed_returns_close_application_effect_from_snapshot_c(
    active_document: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if active_document:
        session, _ = _document_route_session(
            source_name="exit-direct-clean.movix",
            source_kind=DocumentSourceKind.CANONICAL,
            dirty=False,
        )
    else:
        session = _document_session()
    initial = session.state
    requests: list[ExitApplicationRequest] = []
    original = DocumentSession.exit_application

    def record_exit(
        self: DocumentSession,
        request: ExitApplicationRequest,
    ) -> DocumentState:
        requests.append(request)
        return original(self, request)

    monkeypatch.setattr(DocumentSession, "exit_application", record_exit)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            initial.session_id,
            initial.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.effect == CommandShellEffect(
        CommandShellEffectKind.CLOSE_APPLICATION
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.snapshot.document_revision > initial.state_revision
    assert result.snapshot.session_id is None
    assert result.error is result.dialog is result.continuation is None
    assert requests == [ExitApplicationRequest(discard_dirty=False)]
    assert session.state.status is DocumentStatus.CLOSED
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


def test_clean_exit_rejects_dirty_pair_without_calling_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name="exit-clean-dirty-pair.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("clean Exit must reject a dirty decision")

    monkeypatch.setattr(DocumentSession, "exit_application", forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                DocumentDirtyAction.DISCARD,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_payload_invalid"
    assert session.state.status is DocumentStatus.READY
    assert provider.calls == 2


@pytest.mark.parametrize(
    "document_case",
    ("no_document", "clean_canonical", "dirty_canonical"),
)
def test_exit_save_as_payload_is_rejected_outside_dirty_legacy_recovered_phase(
    document_case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if document_case == "no_document":
        session = _document_session()
    else:
        session, _ = _document_route_session(
            source_name=f"exit-save-as-invalid-{document_case}.movix",
            source_kind=DocumentSourceKind.CANONICAL,
            dirty=document_case == "dirty_canonical",
        )

    def forbidden(*args, **kwargs):
        raise AssertionError("invalid Exit Save As phase must call no owner")

    monkeypatch.setattr(DocumentSession, "save_project_as", forbidden)
    monkeypatch.setattr(DocumentSession, "exit_application", forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(
                _absolute(f"{document_case}-exit-invalid-target.movix"),
                False,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_payload_invalid"
    assert provider.calls == 2


@pytest.mark.parametrize("revision_delta", (None, 1), ids=("missing", "stale"))
def test_dirty_exit_missing_or_stale_decision_requests_fresh_dirty_dialog_b(
    revision_delta: int | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"exit-dirty-{revision_delta}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("dirty Exit dialog must not call an owner")

    for method_name in ("save_project", "exit_application"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    revision = session.state.project_revision
    payload = (
        None
        if revision_delta is None
        else ExitApplicationCommandPayload(
            DocumentDirtyAction.DISCARD,
            revision + revision_delta,
        )
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.APPLICATION_EXIT,
        document_project_revision=revision,
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert session.state.is_dirty
    assert storage.effects == effects
    assert provider.calls == 2


def test_dirty_exit_discard_constructs_exact_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="exit-discard.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    effects = storage.effects
    requests: list[ExitApplicationRequest] = []
    original = DocumentSession.exit_application

    def record_exit(
        self: DocumentSession,
        request: ExitApplicationRequest,
    ) -> DocumentState:
        requests.append(request)
        return original(self, request)

    monkeypatch.setattr(DocumentSession, "exit_application", record_exit)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                DocumentDirtyAction.DISCARD,
                session.state.project_revision,
            ),
        )
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert requests == [ExitApplicationRequest(discard_dirty=True)]
    assert session.state.status is DocumentStatus.CLOSED
    assert storage.effects == effects
    assert provider.calls == 3


def test_dirty_canonical_exit_save_reinvokes_before_exit_or_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name="exit-save.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id="job-save",
    )

    def forbidden_exit(*args, **kwargs):
        raise AssertionError("Save success must not Exit in the same dispatch")

    monkeypatch.setattr(DocumentSession, "exit_application", forbidden_exit)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                DocumentDirtyAction.SAVE,
                session.state.project_revision,
                ExitExportAction.CANCEL,
                "job-save",
            ),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.REINVOKE_COMMAND,
        CommandId.APPLICATION_EXIT,
        session.state.session_id,
    )
    assert not session.state.is_dirty
    assert session.state.status is DocumentStatus.READY
    assert lifecycle_export.cancel_calls == 0
    assert command_export.calls == ["observe", "observe", "observe"]
    assert sum(
        phase is ProjectStoragePhase.PUBLISH for _, phase in storage.effects
    ) == 1
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "exit-save-legacy.movix.json"),
        (DocumentSourceKind.RECOVERED, "exit-save-recovered.movix"),
    ),
)
def test_dirty_legacy_recovered_exit_save_requests_save_as_after_export_choice(
    source_kind: DocumentSourceKind,
    source_name: str,
) -> None:
    session, _ = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    lifecycle_export, _, provider = _active_exit_context(
        session,
        job_id="job-save-as-dialog",
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                DocumentDirtyAction.SAVE,
                session.state.project_revision,
                ExitExportAction.CANCEL,
                "job-save-as-dialog",
            ),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.APPLICATION_EXIT,
        document_project_revision=session.state.project_revision,
    )
    assert lifecycle_export.cancel_calls == 0
    assert session.state.is_dirty
    assert provider.calls == 2


@pytest.mark.parametrize("revision_delta", (0, 1), ids=("save", "stale"))
@pytest.mark.parametrize(
    ("source_kind", "source_name"),
    (
        (DocumentSourceKind.LEGACY, "exit-save-as-legacy.movix.json"),
        (DocumentSourceKind.RECOVERED, "exit-save-as-recovered.movix"),
    ),
)
def test_exit_save_as_substep_ignores_active_export_and_reinvokes_or_reprompts(
    source_kind: DocumentSourceKind,
    source_name: str,
    revision_delta: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    lifecycle_export, _, provider = _active_exit_context(
        session,
        job_id="job-save-as",
    )

    def forbidden_exit(*args, **kwargs):
        raise AssertionError("Save As substep must not Exit")

    monkeypatch.setattr(DocumentSession, "exit_application", forbidden_exit)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    revision = session.state.project_revision
    target = _absolute(f"{source_kind.value}-exit-target.json")
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            SaveAsCommandPayload(target, True, revision + revision_delta),
        )
    )

    assert lifecycle_export.cancel_calls == 0
    assert session.state.status is DocumentStatus.READY
    if revision_delta:
        assert result.status is CommandResultStatus.DIALOG_REQUIRED
        assert result.dialog == CommandDialogRequest(
            CommandDialogKind.SAVE_AS_TARGET,
            CommandId.APPLICATION_EXIT,
            document_project_revision=revision,
        )
        assert session.state.source_kind is source_kind
        assert session.state.is_dirty
        assert target.with_suffix(".movix") not in storage.paths
        assert provider.calls == 2
    else:
        assert result.status is CommandResultStatus.PENDING
        assert result.continuation == CommandContinuation(
            CommandContinuationKind.REINVOKE_COMMAND,
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
        )
        assert session.state.path == target.with_suffix(".movix")
        assert session.state.source_kind is DocumentSourceKind.CANONICAL
        assert not session.state.is_dirty
        assert provider.calls == 3


@pytest.mark.parametrize("save_kind", ("canonical", "save_as"))
def test_exit_save_failure_returns_document_error_without_exit_or_cancel(
    save_kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_kind = (
        DocumentSourceKind.CANONICAL
        if save_kind == "canonical"
        else DocumentSourceKind.LEGACY
    )
    source_name = (
        "exit-save-failure.movix"
        if save_kind == "canonical"
        else "exit-save-as-failure.movix.json"
    )
    session, storage = _document_route_session(
        source_name=source_name,
        source_kind=source_kind,
        dirty=True,
    )
    storage.fail_next(ProjectStoragePhase.WRITE, message=f"{save_kind} failed")
    lifecycle_export, _, provider = _active_exit_context(
        session,
        job_id="job-save-failure",
    )

    def forbidden_exit(*args, **kwargs):
        raise AssertionError("failed Save must not Exit")

    monkeypatch.setattr(DocumentSession, "exit_application", forbidden_exit)
    if save_kind == "canonical":
        payload: ExitApplicationCommandPayload | SaveAsCommandPayload = (
            ExitApplicationCommandPayload(
                DocumentDirtyAction.SAVE,
                session.state.project_revision,
                ExitExportAction.CANCEL,
                "job-save-failure",
            )
        )
    else:
        payload = SaveAsCommandPayload(
            _absolute("exit-save-as-failure-target.movix"),
            False,
            session.state.project_revision,
        )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == DocumentSessionErrorCode.WRITE_FAILED.value
    assert lifecycle_export.cancel_calls == 0
    assert session.state.status is DocumentStatus.READY
    assert session.state.is_dirty
    assert provider.calls == 3


@pytest.mark.parametrize(
    "dialog_kind",
    (CommandDialogKind.EXIT_EXPORT, CommandDialogKind.DOCUMENT_DIRTY),
)
def test_exit_dialog_cancel_uses_only_snapshot_a_and_has_no_side_effect(
    dialog_kind: CommandDialogKind,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, storage = _document_route_session(
        source_name=f"exit-cancel-{dialog_kind.value}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id="job-dialog-cancel",
    )
    effects = storage.effects

    def forbidden(*args, **kwargs):
        raise AssertionError("dialog cancel must not call a document owner")

    for method_name in ("save_project", "save_project_as", "exit_application"):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            CommandDialogCancelledPayload(dialog_kind),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_CANCELLED
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.dialog is result.effect is result.continuation is None
    assert lifecycle_export.cancel_calls == 0
    assert command_export.calls == ["observe"]
    assert storage.effects == effects
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 1


@pytest.mark.parametrize("choice", (None, "wrong-job"), ids=("missing", "mismatch"))
def test_exit_active_export_requests_fresh_job_identity_before_dirty(
    choice: str | None,
) -> None:
    session, _ = _document_route_session(
        source_name=f"exit-export-{choice}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id="fresh-job",
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    payload = (
        None
        if choice is None
        else ExitApplicationCommandPayload(
            DocumentDirtyAction.DISCARD,
            session.state.project_revision,
            ExitExportAction.CANCEL,
            choice,
        )
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            payload,
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.EXIT_EXPORT,
        CommandId.APPLICATION_EXIT,
        export_job_id="fresh-job",
    )
    assert lifecycle_export.cancel_calls == 0
    assert lifecycle_export.active_queries == 0
    assert command_export.calls == ["observe", "observe"]
    assert session.state.is_dirty
    assert provider.calls == 2


def test_exit_export_job_change_advances_command_revision_and_stales_old_invocation() -> None:
    session, _ = _document_route_session(
        source_name="exit-export-command-revision.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id="job-before",
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    observed = router.snapshot()
    command_export.observation = ExportCommandObservation(
        "job-after",
        True,
        None,
        None,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            observed.session_id,
            observed.document_revision,
            observed.command_revision,
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.WAIT,
                active_export_job_id="job-before",
            ),
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert result.snapshot.command_revision > observed.command_revision
    assert lifecycle_export.active_queries == 0
    assert lifecycle_export.cancel_calls == 0
    assert command_export.calls == ["observe", "observe"]
    assert provider.calls == 2


def test_exit_matched_cancel_choice_reaches_dirty_gate_before_cancel_side_effect() -> None:
    session, _ = _document_route_session(
        source_name="exit-export-before-dirty.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=True,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id="job-before-dirty",
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.CANCEL,
                active_export_job_id="job-before-dirty",
            ),
        )
    )

    assert result.status is CommandResultStatus.DIALOG_REQUIRED
    assert result.dialog == CommandDialogRequest(
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.APPLICATION_EXIT,
        document_project_revision=session.state.project_revision,
    )
    assert lifecycle_export.cancel_calls == 0
    assert lifecycle_export.active_queries == 0
    assert command_export.calls == ["observe", "observe"]
    assert provider.calls == 2


@pytest.mark.parametrize("action", tuple(ExitExportAction))
def test_exit_wait_cancel_are_non_blocking_and_install_exit_token(
    action: ExitExportAction,
) -> None:
    session, _ = _document_route_session(
        source_name=f"exit-active-{action.value}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id=f"job-{action.value}",
    )
    preview = _FailingDocumentPreview(failures=0)
    session.attach_child_coordinators(
        session_id=session.state.session_id or "",
        preview=preview,
    )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                active_export_action=action,
                active_export_job_id=f"job-{action.value}",
            ),
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.error is None
    assert result.continuation is not None
    assert result.continuation.kind is CommandContinuationKind.EXIT_APPLICATION
    token = result.continuation.continuation_id
    assert token is not None
    assert session.state.status is DocumentStatus.CLOSING
    assert lifecycle_export.cancel_calls == (
        1 if action is ExitExportAction.CANCEL else 0
    )
    assert lifecycle_export.close_calls == 0
    assert preview.close_calls == 0
    assert session.current_project is not None
    assert session.timeline_edit_session is not None
    assert command_export.calls == ["observe", "observe", "observe"]
    assert "cancel" not in command_export.calls
    record = router._continuation_registry[token]  # type: ignore[attr-defined]
    assert record.command_id is CommandId.APPLICATION_EXIT
    assert record.session_id == result.snapshot.session_id
    assert record.operation_id == session.state.operation_id
    assert record.purpose is CommandContinuationKind.EXIT_APPLICATION
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize("action", tuple(ExitExportAction))
def test_exit_terminal_old_export_choice_is_safely_accepted(
    action: ExitExportAction,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name=f"exit-terminal-{action.value}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id=None,
    )
    requests: list[ExitApplicationRequest] = []
    original = DocumentSession.exit_application

    def record_exit(
        self: DocumentSession,
        request: ExitApplicationRequest,
    ) -> DocumentState:
        requests.append(request)
        return original(self, request)

    monkeypatch.setattr(DocumentSession, "exit_application", record_exit)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                active_export_action=action,
                active_export_job_id="old-terminal-job",
            ),
        )
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.effect == CommandShellEffect(
        CommandShellEffectKind.CLOSE_APPLICATION
    )
    assert requests == [ExitApplicationRequest(active_export_action=action)]
    assert lifecycle_export.cancel_calls == 0
    assert lifecycle_export.close_calls == 1
    assert command_export.calls == ["observe", "observe"]
    assert session.state.status is DocumentStatus.CLOSED
    assert provider.calls == 3


def test_exit_child_pending_error_installs_token_and_maps_every_field() -> None:
    session, _ = _document_route_session(
        source_name="exit-child-pending.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    session_id = session.state.session_id
    assert session_id is not None
    preview = _FailingDocumentPreview()
    session.attach_child_coordinators(session_id=session_id, preview=preview)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.PENDING
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value
    assert result.error.phase == "close_child"
    assert dict(result.error.details) == {
        "child_kind": "preview",
        "close_step": "preview",
        "failure_type": "RuntimeError",
        "reason": "close_failed",
    }
    assert result.continuation is not None
    assert result.continuation.kind is CommandContinuationKind.EXIT_APPLICATION
    assert session.state.status is DocumentStatus.CLOSING
    assert preview.close_calls == 1
    assert provider.calls == 3


def test_exit_non_child_document_error_preserves_fields_and_uses_snapshot_c(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name="exit-owner-error.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.OPERATION_FAILED,
        "exit owner failed",
        "exit_child",
        operation_id="exit-operation",
        path=_absolute("exit-owner-error.movix"),
        cause_code="preview_close_failed",
        cause_path="audio/device",
        details=(("purpose", "exit_application"), ("child_kind", "preview")),
    )

    def fail(self: DocumentSession, request: ExitApplicationRequest) -> DocumentState:
        self._state_revision += 1  # type: ignore[attr-defined]
        raise owner_error

    monkeypatch.setattr(DocumentSession, "exit_application", fail)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    result = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
        )
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.OPERATION_FAILED.value,
        "exit owner failed",
        phase="exit_child",
        details=(
            ("cause_code", "preview_close_failed"),
            ("cause_path", "audio/device"),
            ("child_kind", "preview"),
            ("purpose", "exit_application"),
        ),
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.continuation is None
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert provider.calls == 3


@pytest.mark.parametrize(
    "behavior",
    (
        "wrong_return",
        "result_mismatch",
        "illegal_status",
        "session_mismatch",
        "unknown_exception",
    ),
)
def test_exit_owner_protocol_failures_propagate_without_token(
    behavior: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _ = _document_route_session(
        source_name=f"exit-protocol-{behavior}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    old_state = session.state
    original = DocumentSession.exit_application
    unknown = LookupError("unknown Exit failure")

    def violate(
        self: DocumentSession,
        request: ExitApplicationRequest,
    ) -> object:
        if behavior == "wrong_return":
            return object()
        if behavior == "unknown_exception":
            raise unknown
        if behavior == "result_mismatch":
            assert original(self, request).status is DocumentStatus.CLOSED
            return old_state
        if behavior == "session_mismatch":
            self._status = DocumentStatus.CLOSING  # type: ignore[attr-defined]
            self._operation_id = "exit-session-mismatch"  # type: ignore[attr-defined]
            self._session_id = "another-session"  # type: ignore[attr-defined]
            return self.state
        return self.state

    monkeypatch.setattr(DocumentSession, "exit_application", violate)
    provider = _LiveDocumentContextProvider(session)
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    invocation = CommandInvocation(
        CommandId.APPLICATION_EXIT,
        old_state.session_id,
        old_state.state_revision,
        0,
    )
    if behavior == "wrong_return":
        expectation = pytest.raises(TypeError, match="must return DocumentState")
    elif behavior == "unknown_exception":
        expectation = pytest.raises(LookupError)
    elif behavior == "result_mismatch":
        expectation = pytest.raises(RuntimeError, match="does not match")
    elif behavior == "session_mismatch":
        expectation = pytest.raises(RuntimeError, match="session identity changed")
    else:
        expectation = pytest.raises(RuntimeError, match="CLOSING or CLOSED")
    with expectation as raised:
        router.dispatch(invocation)
    if behavior == "unknown_exception":
        assert raised.value is unknown
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert router._used_continuation_ids == set()  # type: ignore[attr-defined]
    assert provider.calls == (
        3
        if behavior in {"result_mismatch", "illegal_status", "session_mismatch"}
        else 2
    )


def test_exit_post_handler_projection_failure_propagates_without_token() -> None:
    session, _ = _document_route_session(
        source_name="exit-post-projection.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    context = _ready_context(session, timeline_editing=_editing_for(session))
    provider = _ContextProvider(context, context, object())
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )

    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.dispatch(
            CommandInvocation(
                CommandId.APPLICATION_EXIT,
                session.state.session_id,
                session.state.state_revision,
                0,
            )
        )

    assert session.state.status is DocumentStatus.CLOSED
    assert router._continuation_registry == {}  # type: ignore[attr-defined]
    assert router._used_continuation_ids == set()  # type: ignore[attr-defined]
    assert provider.calls == 3


def _start_router_exit_pending(
    *,
    label: str,
    action: ExitExportAction = ExitExportAction.WAIT,
    preview_failures: int | None = None,
) -> tuple[
    DocumentSession,
    _LiveDocumentContextProvider,
    CommandRouter,
    CommandResult,
    _DocumentLifecycleExport,
    _ExportPort,
    _FailingDocumentPreview | None,
]:
    session, _ = _document_route_session(
        source_name=f"{label}.movix",
        source_kind=DocumentSourceKind.CANONICAL,
        dirty=False,
    )
    lifecycle_export, command_export, provider = _active_exit_context(
        session,
        job_id=f"{label}-job",
    )
    preview = (
        None
        if preview_failures is None
        else _FailingDocumentPreview(failures=preview_failures)
    )
    if preview is not None:
        session.attach_child_coordinators(
            session_id=session.state.session_id or "",
            preview=preview,
        )
    router = CommandRouter(
        command_state=_command_state(),
        context_provider=provider,
    )
    pending = router.dispatch(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            session.state.session_id,
            session.state.state_revision,
            0,
            ExitApplicationCommandPayload(
                active_export_action=action,
                active_export_job_id=f"{label}-job",
            ),
        )
    )
    assert pending.status is CommandResultStatus.PENDING
    assert pending.continuation is not None
    assert pending.continuation.kind is CommandContinuationKind.EXIT_APPLICATION
    assert pending.continuation.continuation_id is not None
    assert session.state.status is DocumentStatus.CLOSING
    return (
        session,
        provider,
        router,
        pending,
        lifecycle_export,
        command_export,
        preview,
    )


@pytest.mark.parametrize("stale_field", ("session", "command_revision"))
def test_exit_continuation_stale_returns_snapshot_a_without_owner_or_consumption(
    stale_field: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, lifecycle_export, command_export, _ = (
        _start_router_exit_pending(label=f"exit-stale-{stale_field}")
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    registry_before = dict(router._continuation_registry)  # type: ignore[attr-defined]
    used_before = set(router._used_continuation_ids)  # type: ignore[attr-defined]
    calls_before = provider.calls
    export_queries_before = lifecycle_export.active_queries
    command_calls_before = list(command_export.calls)

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("stale Exit continuation must not call an owner")

    monkeypatch.setattr(DocumentSession, "continue_exit_application", forbidden)
    result = router.continue_pending(
        _continue_invocation(
            pending,
            session_id=(
                "stale-session"
                if stale_field == "session"
                else pending.snapshot.session_id
            ),
            command_revision=(
                pending.snapshot.command_revision + 1
                if stale_field == "command_revision"
                else pending.snapshot.command_revision
            ),
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.error is not None
    assert result.error.code == "command_state_stale"
    assert result.snapshot == pending.snapshot
    assert router._continuation_registry == registry_before  # type: ignore[attr-defined]
    assert router._used_continuation_ids == used_before  # type: ignore[attr-defined]
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSING
    assert lifecycle_export.active_queries == export_queries_before
    assert command_export.calls == command_calls_before + ["observe"]
    assert provider.calls == calls_before + 1


def test_exit_continuation_ignores_document_revision_and_global_disabled_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, lifecycle_export, _, _ = (
        _start_router_exit_pending(label="exit-document-revision")
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert not pending.snapshot.state_for(CommandId.APPLICATION_EXIT).enabled
    assert (
        pending.snapshot.state_for(CommandId.APPLICATION_EXIT).reason_code
        is CommandReasonCode.DOCUMENT_CLOSING
    )
    lifecycle_export.active = False
    calls: list[str] = []
    original = DocumentSession.continue_exit_application

    def record_exit(self: DocumentSession) -> DocumentState:
        calls.append("continue_exit_application")
        return original(self)

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("Exit token must not call another continuation owner")

    monkeypatch.setattr(DocumentSession, "continue_exit_application", record_exit)
    monkeypatch.setattr(DocumentSession, "continue_close_project", forbidden)
    monkeypatch.setattr(DocumentSession, "continue_document_switch", forbidden)
    calls_before = provider.calls
    result = router.continue_pending(
        _continue_invocation(
            pending,
            document_revision=pending.snapshot.document_revision + 100,
        )
    )

    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.effect == CommandShellEffect(
        CommandShellEffectKind.CLOSE_APPLICATION
    )
    assert result.snapshot.session_id is None
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.error is result.dialog is result.continuation is None
    assert calls == ["continue_exit_application"]
    assert session.state.status is DocumentStatus.CLOSED
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert token in router._used_continuation_ids  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_exit_continuation_structure_gate_priority_preserves_live_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _, _ = _start_router_exit_pending(
        label="exit-structure"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("invalid Exit continuation must not call owner")

    monkeypatch.setattr(DocumentSession, "continue_exit_application", forbidden)
    stale = router.continue_pending(
        _continue_invocation(
            pending,
            session_id="stale-session",
            payload=ExitApplicationCommandPayload(),
            continuation_id=None,
        )
    )
    missing = router.continue_pending(
        _continue_invocation(pending, continuation_id=None)
    )
    with_payload = router.continue_pending(
        _continue_invocation(
            pending,
            payload=ExitApplicationCommandPayload(),
        )
    )

    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert stale.error is not None and stale.error.code == "command_state_stale"
    assert missing.status is CommandResultStatus.REJECTED
    assert missing.error is not None
    assert missing.error.code == "command_continuation_invalid"
    assert with_payload.status is CommandResultStatus.REJECTED
    assert with_payload.error is not None
    assert with_payload.error.code == "command_payload_invalid"
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSING
    assert provider.calls == 6


@pytest.mark.parametrize(
    "invalid_case",
    (
        "unknown",
        "cross_command",
        "record_session",
        "record_operation",
        "record_purpose",
        "record_token",
        "record_type",
    ),
)
def test_invalid_exit_correlation_never_calls_owner_or_mutates_tokens(
    invalid_case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _, _ = _start_router_exit_pending(
        label=f"exit-invalid-{invalid_case}"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert token is not None
    command_id = CommandId.APPLICATION_EXIT
    invocation_token = token
    record = router._continuation_registry[token]  # type: ignore[attr-defined]
    if invalid_case == "unknown":
        invocation_token = "f" * 32
    elif invalid_case == "cross_command":
        command_id = CommandId.DOCUMENT_CLOSE
    elif invalid_case == "record_session":
        object.__setattr__(record, "session_id", "another-session")
    elif invalid_case == "record_operation":
        object.__setattr__(record, "operation_id", "another-operation")
    elif invalid_case == "record_purpose":
        object.__setattr__(
            record,
            "purpose",
            CommandContinuationKind.CLOSE_PROJECT,
        )
    elif invalid_case == "record_token":
        object.__setattr__(record, "continuation_id", "e" * 32)
    elif invalid_case == "record_type":
        router._continuation_registry[token] = object()  # type: ignore[attr-defined]
    registry_before = dict(router._continuation_registry)  # type: ignore[attr-defined]
    used_before = set(router._used_continuation_ids)  # type: ignore[attr-defined]
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("invalid Exit token must not call an owner")

    for method_name in (
        "continue_document_switch",
        "continue_close_project",
        "continue_exit_application",
    ):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    result = router.continue_pending(
        _continue_invocation(
            pending,
            command_id=command_id,
            continuation_id=invocation_token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_continuation_invalid"
    assert router._continuation_registry == registry_before  # type: ignore[attr-defined]
    assert router._used_continuation_ids == used_before  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSING
    assert provider.calls == calls_before + 1


@pytest.mark.parametrize("action", tuple(ExitExportAction))
def test_exit_wait_cancel_continuation_is_non_blocking_and_reuses_exact_token(
    action: ExitExportAction,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, lifecycle_export, command_export, _ = (
        _start_router_exit_pending(
            label=f"exit-active-continue-{action.value}",
            action=action,
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    cancel_calls_before = lifecycle_export.cancel_calls
    close_calls_before = lifecycle_export.close_calls
    command_calls_before = list(command_export.calls)
    calls_before = provider.calls
    wait_calls: list[str] = []

    def forbidden_wait(*args, **kwargs) -> None:
        wait_calls.append("wait_for_terminal")
        raise AssertionError("Exit continuation must not wait for terminal")

    monkeypatch.setattr(
        lifecycle_export,
        "wait_for_terminal",
        forbidden_wait,
        raising=False,
    )
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is result.dialog is result.effect is None
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.EXIT_APPLICATION,
        CommandId.APPLICATION_EXIT,
        result.snapshot.session_id,
        token,
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert lifecycle_export.cancel_calls == cancel_calls_before
    assert lifecycle_export.close_calls == close_calls_before
    assert wait_calls == []
    assert command_export.calls == command_calls_before + ["observe", "observe"]
    assert session.state.status is DocumentStatus.CLOSING
    assert provider.calls == calls_before + 2


def test_exit_child_pending_error_preserves_all_fields_and_same_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _, _ = _start_router_exit_pending(
        label="exit-continue-error-fields"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.CHILD_CLOSE_PENDING,
        "mapped Exit child pending",
        "exit_child_custom",
        operation_id=session.state.operation_id,
        path=_absolute("exit-continue-error-fields.movix"),
        cause_code="audio_device_close_failed",
        cause_path="audio/device",
        details=(("purpose", "exit_application"), ("child_kind", "preview")),
    )

    def fail(self: DocumentSession) -> DocumentState:
        raise owner_error

    monkeypatch.setattr(DocumentSession, "continue_exit_application", fail)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is not None
    assert result.error.owner == "document"
    assert result.error.code == owner_error.code.value
    assert result.error.message == owner_error.message
    assert result.error.phase == owner_error.phase
    assert dict(result.error.details) == {
        "cause_code": "audio_device_close_failed",
        "cause_path": "audio/device",
        "child_kind": "preview",
        "purpose": "exit_application",
    }
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.EXIT_APPLICATION,
        CommandId.APPLICATION_EXIT,
        result.snapshot.session_id,
        token,
    )
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_normal_closing_return_reuses_exit_token_without_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, provider, router, pending, _, _, _ = _start_router_exit_pending(
        label="exit-normal-closing"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]

    def remain_closing(self: DocumentSession) -> DocumentState:
        return self.state

    monkeypatch.setattr(
        DocumentSession,
        "continue_exit_application",
        remain_closing,
    )
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.PENDING
    assert result.error is None
    assert result.continuation == CommandContinuation(
        CommandContinuationKind.EXIT_APPLICATION,
        CommandId.APPLICATION_EXIT,
        result.snapshot.session_id,
        token,
    )
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_exit_child_retry_only_advances_remaining_steps_and_terminal_consumes_token() -> None:
    session, provider, router, pending, lifecycle_export, _, preview = (
        _start_router_exit_pending(
            label="exit-child-retry",
            preview_failures=2,
        )
    )
    assert preview is not None
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    lifecycle_export.active = False
    calls_before = provider.calls

    first_retry = router.continue_pending(_continue_invocation(pending))

    assert first_retry.status is CommandResultStatus.PENDING
    assert first_retry.error is not None
    assert first_retry.error.code == DocumentSessionErrorCode.CHILD_CLOSE_PENDING.value
    assert first_retry.continuation is not None
    assert first_retry.continuation.continuation_id == token
    assert lifecycle_export.close_calls == 1
    assert preview.close_calls == 1
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]

    second_retry = router.continue_pending(_continue_invocation(first_retry))

    assert second_retry.status is CommandResultStatus.PENDING
    assert second_retry.error is not None
    assert second_retry.continuation is not None
    assert second_retry.continuation.continuation_id == token
    assert lifecycle_export.close_calls == 1
    assert preview.close_calls == 2
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]

    completed = router.continue_pending(_continue_invocation(second_retry))

    assert completed.status is CommandResultStatus.EFFECT_REQUIRED
    assert completed.effect == CommandShellEffect(
        CommandShellEffectKind.CLOSE_APPLICATION
    )
    assert completed.snapshot.session_id is None
    assert completed.error is completed.dialog is completed.continuation is None
    assert session.state.status is DocumentStatus.CLOSED
    assert lifecycle_export.close_calls == 1
    assert preview.close_calls == 3
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 6


def test_consumed_exit_token_is_stably_invalid_without_calling_any_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, lifecycle_export, _, _ = (
        _start_router_exit_pending(label="exit-consumed")
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    lifecycle_export.active = False
    completed = router.continue_pending(_continue_invocation(pending))
    assert completed.status is CommandResultStatus.EFFECT_REQUIRED
    latest = router.snapshot()
    calls_before = provider.calls

    def forbidden(self: DocumentSession) -> DocumentState:
        raise AssertionError("consumed Exit token must not call an owner")

    for method_name in (
        "continue_document_switch",
        "continue_close_project",
        "continue_exit_application",
    ):
        monkeypatch.setattr(DocumentSession, method_name, forbidden)
    result = router.continue_pending(
        CommandInvocation(
            CommandId.APPLICATION_EXIT,
            latest.session_id,
            latest.document_revision,
            latest.command_revision,
            continuation_id=token,
        )
    )

    assert result.status is CommandResultStatus.REJECTED
    assert result.error is not None
    assert result.error.code == "command_continuation_invalid"
    assert token not in router._continuation_registry  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert session.state.status is DocumentStatus.CLOSED
    assert provider.calls == calls_before + 1


def test_exit_non_child_owner_error_uses_snapshot_c_without_consuming_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, _, _, _ = _start_router_exit_pending(
        label="exit-continue-owner-error"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    owner_error = DocumentSessionError(
        DocumentSessionErrorCode.OPERATION_FAILED,
        "structured Exit continuation failure",
        "continue_exit",
        details=(("reason", "test_failure"),),
    )

    def fail(self: DocumentSession) -> DocumentState:
        self._state_revision += 1  # type: ignore[attr-defined]
        raise owner_error

    monkeypatch.setattr(DocumentSession, "continue_exit_application", fail)
    calls_before = provider.calls
    result = router.continue_pending(_continue_invocation(pending))

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.error == CommandOwnerError(
        "document",
        DocumentSessionErrorCode.OPERATION_FAILED.value,
        "structured Exit continuation failure",
        phase="continue_exit",
        details=(("reason", "test_failure"),),
    )
    assert result.snapshot.document_revision == session.state.state_revision
    assert result.continuation is None
    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


@pytest.mark.parametrize("behavior", ("wrong_return", "unknown_exception"))
def test_exit_continuation_owner_protocol_failure_does_not_consume_token(
    behavior: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, provider, router, pending, _, _, _ = _start_router_exit_pending(
        label=f"exit-continue-protocol-{behavior}"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    unknown = LookupError("unknown Exit continuation failure")

    def invalid(self: DocumentSession) -> object:
        if behavior == "unknown_exception":
            raise unknown
        return object()

    monkeypatch.setattr(DocumentSession, "continue_exit_application", invalid)
    calls_before = provider.calls
    if behavior == "unknown_exception":
        with pytest.raises(LookupError) as raised:
            router.continue_pending(_continue_invocation(pending))
        assert raised.value is unknown
    else:
        with pytest.raises(TypeError, match="must return DocumentState"):
            router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 1


def test_exit_continuation_post_projection_failure_does_not_consume_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, _, router, pending, _, command_export, _ = (
        _start_router_exit_pending(label="exit-continue-post-projection")
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    context = CommandRouteContext(
        session,
        _editing_for(session),
        None,
        command_export,
        _interaction(),
    )
    failing_provider = _ContextProvider(context, object())
    router._context_provider = failing_provider  # type: ignore[attr-defined]

    def remain_closing(self: DocumentSession) -> DocumentState:
        return self.state

    monkeypatch.setattr(
        DocumentSession,
        "continue_exit_application",
        remain_closing,
    )
    with pytest.raises(TypeError, match="must return CommandRouteContext"):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert failing_provider.calls == 2


@pytest.mark.parametrize("violation", ("result_mismatch", "illegal_status"))
def test_exit_continuation_projection_violation_does_not_consume_token(
    violation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, provider, router, pending, lifecycle_export, _, _ = (
        _start_router_exit_pending(
            label=f"exit-continue-contract-{violation}"
        )
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    closing = session.state
    original = DocumentSession.continue_exit_application
    lifecycle_export.active = False

    def violate(self: DocumentSession) -> DocumentState:
        if violation == "result_mismatch":
            assert original(self).status is DocumentStatus.CLOSED
            return closing
        self._status = DocumentStatus.SAVING  # type: ignore[attr-defined]
        return self.state

    monkeypatch.setattr(DocumentSession, "continue_exit_application", violate)
    calls_before = provider.calls
    match = (
        "does not match"
        if violation == "result_mismatch"
        else "CLOSING or CLOSED"
    )
    with pytest.raises(RuntimeError, match=match):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


@pytest.mark.parametrize("phase", ("closing", "terminal"))
def test_exit_continuation_correlation_change_does_not_consume_token(
    phase: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, provider, router, pending, lifecycle_export, _, _ = (
        _start_router_exit_pending(label=f"exit-correlation-{phase}")
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    record = router._continuation_registry[token]  # type: ignore[attr-defined]
    original = DocumentSession.continue_exit_application
    if phase == "terminal":
        lifecycle_export.active = False

    def change_correlation(self: DocumentSession) -> DocumentState:
        result = self.state if phase == "closing" else original(self)
        object.__setattr__(record, "operation_id", "changed-operation")
        return result

    monkeypatch.setattr(
        DocumentSession,
        "continue_exit_application",
        change_correlation,
    )
    calls_before = provider.calls
    match = (
        "CLOSING without matching correlation"
        if phase == "closing"
        else "correlation changed before terminal consumption"
    )
    with pytest.raises(RuntimeError, match=match):
        router.continue_pending(_continue_invocation(pending))

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]
    assert provider.calls == calls_before + 2


def test_same_operation_cannot_mix_exit_close_or_switch_purposes() -> None:
    _, _, router, pending, _, _, _ = _start_router_exit_pending(
        label="exit-purpose-conflict"
    )
    token = pending.continuation.continuation_id  # type: ignore[union-attr]
    assert token is not None
    projection = router._fresh_projection()  # type: ignore[attr-defined]

    assert router._install_exit_application_continuation(projection) == token  # type: ignore[attr-defined]
    with pytest.raises(RuntimeError, match="conflicting correlation"):
        router._install_close_project_continuation(projection)  # type: ignore[attr-defined]

    exit_record = router._continuation_registry[token]  # type: ignore[attr-defined]
    router._continuation_registry[token] = command_router._DocumentContinuationRecord(  # type: ignore[attr-defined]
        token,
        CommandId.DOCUMENT_NEW,
        exit_record.session_id,
        exit_record.operation_id,
        CommandContinuationKind.DOCUMENT_SWITCH,
    )
    with pytest.raises(RuntimeError, match="conflicting correlation"):
        router._install_exit_application_continuation(projection)  # type: ignore[attr-defined]

    assert tuple(router._continuation_registry) == (token,)  # type: ignore[attr-defined]
    assert router._used_continuation_ids == {token}  # type: ignore[attr-defined]


def test_command_router_has_no_not_implemented_checkpoint() -> None:
    source = Path(command_router.__file__).read_text(encoding="utf-8")
    assert source.count("NotImplementedError") == 0
    assert "EXIT_APPLICATION continuation is not implemented" not in source
    assert "Command route {invocation.command_id.value} is not implemented" not in source


def test_d2b2d3_documentation_status_is_consistent_and_public() -> None:
    repository = Path(command_router.__file__).parents[3]
    paths = {
        "index": repository / "docs" / "DOCUMENTATION_INDEX.md",
        "context": repository / "docs" / "PROJECT_CONTEXT.md",
        "routing": repository / "docs" / "app" / "COMMAND_ROUTING_V0_1.md",
        "lifecycle": repository / "docs" / "app" / "DOCUMENT_LIFECYCLE_V0_1.md",
        "plan": repository / "docs" / "architecture" / "MOVIX_V2_V0_12_PLAN.md",
    }
    text = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}

    for name, content in text.items():
        assert "D2b2d3已完成" in content, name
        assert "105个唯一名称" in content, name
        assert "23项Router API已一次性公开" in content, name
        assert "D2b2d3仍未完成" not in content, name
    assert "D2b2c1b已完成" not in text["index"].split("## 3.", 1)[0]
    assert "CommandRouter`现在可从`movix.app`导入" in text["context"]
    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert app.CommandRouter is CommandRouter is command_router.CommandRouter
