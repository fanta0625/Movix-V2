from __future__ import annotations

import ast
import inspect
from dataclasses import FrozenInstanceError, fields, replace
from pathlib import Path

import pytest

import movix.app as app
import movix.app.command_router as command_router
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
    CommandStateSnapshot,
    ExportCommandObservation,
    FocusScope,
    SelectionSummary,
)
from movix.app.document_session import (
    DocumentSession,
    ExitExportAction,
)
from movix.app.playback_fakes import FakePlaybackClock
from movix.app.project_storage_fakes import FakeProjectStorage
from movix.app.av_preview import AVPreviewCoordinator
from movix.app.timeline_editing import TimelineEditCoordinator

from tests.core.support import make_scenario


_FOUNDATION_NAMES = (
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
    "CommandResult",
    "CommandExportPort",
    "CommandRouteContext",
    "CommandRouterContextProvider",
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
    def __init__(self) -> None:
        self.calls: list[str] = []

    @property
    def session_id(self) -> str:
        return "session-1"

    @property
    def project_id(self) -> str:
        return "project-1"

    @property
    def timeline_id(self) -> str:
        return "timeline-1"

    def observe(self) -> ExportCommandObservation:
        self.calls.append("observe")
        return ExportCommandObservation(None, False, None, None)

    def start(
        self,
        *,
        target: Path,
        replace_existing: bool,
    ) -> CommandOwnerError | None:
        self.calls.append("start")
        return None

    def cancel(self) -> CommandOwnerError | None:
        self.calls.append("cancel")
        return None

    def retry(self) -> CommandOwnerError | None:
        self.calls.append("retry")
        return None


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


def test_owner_module_contains_only_the_22_internal_foundation_names() -> None:
    assert all(hasattr(command_router, name) for name in _FOUNDATION_NAMES)
    assert not hasattr(command_router, "CommandRouter")
    assert "__all__" not in command_router.__dict__


def test_foundation_stays_out_of_the_movix_app_public_entrypoint() -> None:
    assert len(app.__all__) == 82
    assert len(set(app.__all__)) == 82
    assert all(name not in app.__all__ for name in _FOUNDATION_NAMES)
    assert all(not hasattr(app, name) for name in _FOUNDATION_NAMES)
    assert "CommandRouter" not in app.__all__
    assert not hasattr(app, "CommandRouter")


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
    assert all(name in annotation for name in _FOUNDATION_NAMES[5:12])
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
        for module in imported_modules
    )
    assert "ExportCoordinator" not in source
    assert "ExportState" not in source
    assert "ExportStatus" not in source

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
        "PySide6",
        "PyAV",
        "QWidget",
        "QAction",
    ):
        assert forbidden not in annotation_text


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
        "_dispatch_invocation_gate",
        "_continuation_invocation_gate",
        "_normalize_project_name",
        "_stale_result",
        "_payload_rejection",
        "_router_rejection",
        "_router_error_result",
        "_dialog_cancelled_result",
    )
    assert all(hasattr(command_router, name) for name in private_names)
    assert all(name not in app.__all__ for name in private_names)
    assert all(not hasattr(app, name) for name in private_names)
    assert len(app.__all__) == len(set(app.__all__)) == 82
    assert not hasattr(command_router, "CommandRouter")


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
