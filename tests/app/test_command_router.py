from __future__ import annotations

import ast
import inspect
from dataclasses import FrozenInstanceError, fields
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
