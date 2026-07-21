from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, fields, replace
from pathlib import Path

import pytest

import movix.app as app
from movix.app import (
    CommandId,
    CommandInteractionContext,
    CommandReasonCode,
    CommandState,
    CommandStateCoordinator,
    CommandStateSnapshot,
    DocumentError,
    DocumentSourceKind,
    DocumentState,
    DocumentStatus,
    ExportCommandObservation,
    FocusScope,
    PlaybackStatus,
    PreviewCommandObservation,
    SelectionSummary,
)
from movix.core import FrameRate, Project, Time, TimeRange
from movix.editing import TimelineEditSession

from tests.core.support import make_linked_av_scenario, make_scenario


_PUBLIC_NAMES = (
    "CommandId",
    "CommandReasonCode",
    "CommandState",
    "CommandStateSnapshot",
    "FocusScope",
    "SelectionSummary",
    "CommandInteractionContext",
    "PreviewCommandObservation",
    "ExportCommandObservation",
    "CommandStateCoordinator",
)
_HIDDEN_COMMANDS = frozenset(
    {
        CommandId.DOCUMENT_OPEN_RECENT,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
        CommandId.PLAYBACK_PREVIOUS_FRAME,
        CommandId.PLAYBACK_NEXT_FRAME,
    }
)
_AVAILABLE_COMMANDS = tuple(
    command for command in CommandId if command not in _HIDDEN_COMMANDS
)


@dataclass(frozen=True, slots=True)
class _ActiveInputs:
    project: Project
    editing: TimelineEditSession
    state: DocumentState


def _active_inputs(
    *,
    status: DocumentStatus = DocumentStatus.READY,
    linked: bool = False,
    empty: bool = False,
    dirty: bool = True,
    source_kind: DocumentSourceKind = DocumentSourceKind.CANONICAL,
    project_revision: int = 0,
) -> _ActiveInputs:
    if linked:
        scenario = make_linked_av_scenario()
    else:
        scenario = make_scenario()
        if not empty:
            scenario.editor.insert_media_clip(
                clip_id="clip-video",
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.zero(),
                source_range=TimeRange(Time.zero(), Time.seconds(4)),
            )
    editing = TimelineEditSession(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    state = DocumentState(
        status=status,
        state_revision=0,
        session_id="session-1",
        operation_id=(
            "operation-1"
            if status
            in {
                DocumentStatus.OPENING,
                DocumentStatus.SAVING,
                DocumentStatus.CLOSING,
            }
            else None
        ),
        project_id=scenario.project.id,
        timeline_id=scenario.timeline.id,
        display_name="Project",
        path=Path("C:/movix/project.movix"),
        source_kind=source_kind,
        observed_schema="movix.project.v0.2",
        project_revision=project_revision,
        is_dirty=dirty,
        last_error=None,
    )
    return _ActiveInputs(scenario.project, editing, state)


def _document_without_active(status: DocumentStatus) -> DocumentState:
    return DocumentState(
        status=status,
        state_revision=0,
        session_id=None,
        operation_id="operation-1" if status is DocumentStatus.OPENING else None,
        project_id=None,
        timeline_id=None,
        display_name=None,
        path=None,
        source_kind=None,
        observed_schema=None,
        project_revision=0,
        is_dirty=False,
        last_error=None,
    )


def _interaction(**changes: object) -> CommandInteractionContext:
    value = CommandInteractionContext(
        focus_scope=FocusScope.TIMELINE,
        modal_active=False,
        timeline_drag_active=False,
        selection=SelectionSummary("clip-video"),
        media_panel_visible=True,
        export_panel_visible=False,
        theme_light_active=True,
        canvas_preset_selected=True,
    )
    return replace(value, **changes)


def _preview(
    status: PlaybackStatus = PlaybackStatus.PAUSED,
    *,
    requested_playing: bool = False,
    video_time: Time = Time.seconds(1),
) -> PreviewCommandObservation:
    return PreviewCommandObservation(status, requested_playing, video_time)


def _export(
    *,
    active_job_id: str | None = None,
    cancel_available: bool = False,
    retry_job_id: str | None = None,
    output_path: str | None = None,
) -> ExportCommandObservation:
    return ExportCommandObservation(
        active_job_id=active_job_id,
        cancel_available=cancel_available,
        retry_job_id=retry_job_id,
        output_path=output_path,
    )


def _project(
    coordinator: CommandStateCoordinator,
    active: _ActiveInputs,
    *,
    interaction: CommandInteractionContext | None = None,
    preview: PreviewCommandObservation | None = None,
    export: ExportCommandObservation | None = None,
) -> CommandStateSnapshot:
    return coordinator.project(
        document_state=active.state,
        project=active.project,
        editing_session=active.editing,
        interaction=_interaction() if interaction is None else interaction,
        preview=_preview() if preview is None else preview,
        export=export,
    )


def _state(
    snapshot: CommandStateSnapshot,
    command_id: CommandId,
) -> CommandState:
    return snapshot.state_for(command_id)


def _manual_states() -> tuple[CommandState, ...]:
    checkable = {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
    return tuple(
        CommandState(command, True, None, None, True, command in checkable)
        if command in checkable
        else CommandState(command, True, None, None, True, None)
        for command in CommandId
    )


def test_public_imports_and_app_all_are_complete_and_unique() -> None:
    assert len(app.__all__) == 105
    assert len(set(app.__all__)) == 105
    assert all(name in app.__all__ for name in _PUBLIC_NAMES)
    assert all(getattr(app, name) is globals()[name] for name in _PUBLIC_NAMES)


def test_command_id_values_and_order_are_locked() -> None:
    assert [(member.name, member.value) for member in CommandId] == [
        ("DOCUMENT_NEW", "document.new"),
        ("DOCUMENT_OPEN", "document.open"),
        ("DOCUMENT_OPEN_RECENT", "document.open_recent"),
        ("DOCUMENT_CLOSE", "document.close"),
        ("DOCUMENT_SAVE", "document.save"),
        ("DOCUMENT_SAVE_AS", "document.save_as"),
        ("APPLICATION_EXIT", "application.exit"),
        ("EDIT_UNDO", "edit.undo"),
        ("EDIT_REDO", "edit.redo"),
        ("EDIT_SPLIT", "edit.split"),
        ("EDIT_DELETE", "edit.delete"),
        ("VIEW_MEDIA_PANEL", "view.media_panel"),
        ("VIEW_TIMELINE_ZOOM_IN", "view.timeline_zoom_in"),
        ("VIEW_TIMELINE_ZOOM_OUT", "view.timeline_zoom_out"),
        ("VIEW_TIMELINE_ZOOM_RESET", "view.timeline_zoom_reset"),
        ("VIEW_THEME_LIGHT", "view.theme_light"),
        ("VIEW_THEME_DARK", "view.theme_dark"),
        ("PLAYBACK_TOGGLE", "playback.toggle"),
        ("PLAYBACK_BEGIN", "playback.begin"),
        ("PLAYBACK_PREVIOUS_FRAME", "playback.previous_frame"),
        ("PLAYBACK_NEXT_FRAME", "playback.next_frame"),
        ("PLAYBACK_RETRY", "playback.retry"),
        ("EXPORT_OPEN_PANEL", "export.open_panel"),
        ("EXPORT_START", "export.start"),
        ("EXPORT_CANCEL", "export.cancel"),
        ("EXPORT_RETRY", "export.retry"),
        ("EXPORT_OPEN_OUTPUT", "export.open_output"),
        ("HELP_ABOUT", "help.about"),
    ]


def test_reason_code_values_and_order_are_locked() -> None:
    assert [member.value for member in CommandReasonCode] == [
        "no_document",
        "document_closed",
        "document_opening",
        "document_saving",
        "document_closing",
        "document_clean",
        "document_save_as_required",
        "modal_active",
        "timeline_drag_active",
        "export_active",
        "export_job_active",
        "export_job_inactive",
        "no_selection",
        "focus_outside_scope",
        "nothing_to_undo",
        "nothing_to_redo",
        "preview_closed",
        "preview_error",
        "preview_retry_unavailable",
        "timeline_empty",
        "canvas_unselected",
        "export_retry_unavailable",
        "export_output_unavailable",
        "feature_unavailable",
        "command_state_stale",
    ]


def test_focus_scope_values_are_locked() -> None:
    assert [member.value for member in FocusScope] == [
        "global",
        "timeline",
        "preview",
        "media",
        "text_input",
    ]


def test_value_dtos_are_frozen_and_slotted() -> None:
    snapshot = CommandStateSnapshot("session-1", 0, 0, _manual_states())
    values = (
        SelectionSummary("clip-1"),
        _interaction(),
        _preview(),
        _export(),
        CommandState(CommandId.DOCUMENT_NEW, True, None, None, True, None),
        snapshot,
    )
    for value in values:
        assert "__slots__" in type(value).__dict__
        assert not hasattr(value, "__dict__")
        with pytest.raises(FrozenInstanceError):
            setattr(value, fields(value)[0].name, None)


@pytest.mark.parametrize("value", ["", "   ", 1, object()])
def test_selection_summary_rejects_invalid_identity(value: object) -> None:
    expected = ValueError if isinstance(value, str) else TypeError
    with pytest.raises(expected):
        SelectionSummary(value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "field",
    [
        "modal_active",
        "timeline_drag_active",
        "media_panel_visible",
        "export_panel_visible",
        "theme_light_active",
        "canvas_preset_selected",
    ],
)
def test_interaction_context_rejects_int_for_every_bool(field: str) -> None:
    with pytest.raises(TypeError):
        replace(_interaction(), **{field: 1})
    with pytest.raises(TypeError):
        replace(_interaction(), focus_scope="timeline")
    with pytest.raises(TypeError):
        replace(_interaction(), selection=object())


def test_preview_observation_validates_status_bool_and_time() -> None:
    with pytest.raises(TypeError):
        PreviewCommandObservation("paused", False, Time.zero())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PreviewCommandObservation(PlaybackStatus.PAUSED, 1, Time.zero())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PreviewCommandObservation(PlaybackStatus.PAUSED, False, 0)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "observation",
    [
        lambda: _export(active_job_id=None, cancel_available=True),
        lambda: _export(
            active_job_id="active", cancel_available=False, retry_job_id="retry"
        ),
        lambda: _export(active_job_id="active", output_path="out.mp4"),
        lambda: _export(retry_job_id="retry", output_path="out.mp4"),
    ],
)
def test_export_observation_rejects_invalid_mutual_states(observation) -> None:
    with pytest.raises(ValueError):
        observation()


@pytest.mark.parametrize("field", ["active_job_id", "retry_job_id", "output_path"])
def test_export_observation_rejects_empty_and_non_string_values(field: str) -> None:
    values = {
        "active_job_id": None,
        "cancel_available": False,
        "retry_job_id": None,
        "output_path": None,
    }
    values[field] = ""
    with pytest.raises(ValueError):
        ExportCommandObservation(**values)
    values[field] = 1
    with pytest.raises(TypeError):
        ExportCommandObservation(**values)
    with pytest.raises(TypeError):
        _export(cancel_available=1)  # type: ignore[arg-type]


def test_command_state_validates_invariants_hidden_shape_and_checked_shape() -> None:
    with pytest.raises(TypeError):
        CommandState("document.new", True, None, None, True, None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandState(CommandId.DOCUMENT_NEW, 1, None, None, True, None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CommandState(CommandId.DOCUMENT_NEW, True, CommandReasonCode.NO_DOCUMENT, None, True, None)
    with pytest.raises(ValueError):
        CommandState(CommandId.DOCUMENT_NEW, False, None, None, True, None)
    with pytest.raises(ValueError):
        CommandState(CommandId.DOCUMENT_NEW, False, CommandReasonCode.NO_DOCUMENT, None, False, None)
    with pytest.raises(TypeError):
        CommandState(CommandId.VIEW_MEDIA_PANEL, True, None, None, True, None)
    with pytest.raises(ValueError):
        CommandState(CommandId.DOCUMENT_NEW, True, None, None, True, False)


def test_snapshot_rejects_missing_duplicate_and_out_of_order_states() -> None:
    states = _manual_states()
    with pytest.raises(ValueError, match="exactly 28"):
        CommandStateSnapshot(None, 0, 0, states[:-1])
    duplicate = list(states)
    duplicate[1] = duplicate[0]
    with pytest.raises(ValueError, match="exactly once"):
        CommandStateSnapshot(None, 0, 0, tuple(duplicate))
    reversed_states = tuple(reversed(states))
    with pytest.raises(ValueError, match="declaration order"):
        CommandStateSnapshot(None, 0, 0, reversed_states)
    with pytest.raises(TypeError):
        CommandStateSnapshot(None, 0, 0, list(states))  # type: ignore[arg-type]


def test_snapshot_validates_identity_revisions_and_state_for() -> None:
    snapshot = CommandStateSnapshot("session-1", 2, 3, _manual_states())
    assert snapshot.state_for(CommandId.EDIT_SPLIT).command_id is CommandId.EDIT_SPLIT
    with pytest.raises(TypeError):
        snapshot.state_for("edit.split")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CommandStateSnapshot("", 0, 0, _manual_states())
    with pytest.raises(TypeError):
        CommandStateSnapshot(None, True, 0, _manual_states())
    with pytest.raises(ValueError):
        CommandStateSnapshot(None, 0, -1, _manual_states())


def test_available_commands_are_validated_frozen_and_control_hidden_state() -> None:
    commands = list(_AVAILABLE_COMMANDS)
    coordinator = CommandStateCoordinator(available_commands=iter(commands))
    commands.clear()
    no_document = _document_without_active(DocumentStatus.NO_DOCUMENT)
    snapshot = coordinator.project(
        document_state=no_document,
        project=None,
        editing_session=None,
        interaction=_interaction(selection=SelectionSummary()),
        preview=None,
        export=None,
    )
    assert len(snapshot.states) == 28
    assert all(state.user_text is None for state in snapshot.states)
    assert _state(snapshot, CommandId.VIEW_MEDIA_PANEL).checked is True
    assert _state(snapshot, CommandId.EXPORT_OPEN_PANEL).checked is False
    assert _state(snapshot, CommandId.VIEW_THEME_LIGHT).checked is True
    assert _state(snapshot, CommandId.VIEW_THEME_DARK).checked is False
    assert _state(snapshot, CommandId.PLAYBACK_TOGGLE).checked is False
    for command in _HIDDEN_COMMANDS:
        state = _state(snapshot, command)
        assert state == CommandState(
            command,
            False,
            CommandReasonCode.FEATURE_UNAVAILABLE,
            None,
            False,
            None,
        )
    assert sum(state.visible for state in snapshot.states) == 22
    with pytest.raises(ValueError):
        CommandStateCoordinator(
            available_commands=(CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_NEW)
        )
    with pytest.raises(TypeError):
        CommandStateCoordinator(available_commands=("document.new",))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        CommandStateCoordinator(available_commands=1)  # type: ignore[arg-type]
    for command in CommandId:
        if command in _HIDDEN_COMMANDS:
            with pytest.raises(ValueError, match=command.value.replace(".", r"\.")):
                CommandStateCoordinator(available_commands=(command,))
    with pytest.raises(ValueError) as raised:
        CommandStateCoordinator(available_commands=tuple(CommandId))
    assert str(raised.value) == (
        "available_commands contains currently unavailable CommandId values: "
        "document.open_recent, view.timeline_zoom_in, view.timeline_zoom_out, "
        "view.timeline_zoom_reset, playback.previous_frame, playback.next_frame"
    )

    subset = CommandStateCoordinator(
        available_commands=(CommandId.DOCUMENT_NEW,)
    ).project(
        document_state=no_document,
        project=None,
        editing_session=None,
        interaction=_interaction(selection=SelectionSummary()),
        preview=None,
        export=None,
    )
    assert _state(subset, CommandId.DOCUMENT_NEW).enabled
    assert _state(subset, CommandId.DOCUMENT_NEW).visible
    assert all(
        not state.visible
        and state.reason_code is CommandReasonCode.FEATURE_UNAVAILABLE
        for state in subset.states
        if state.command_id is not CommandId.DOCUMENT_NEW
    )


def test_closed_no_document_and_opening_without_old_document_matrix() -> None:
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    no_document = coordinator.project(
        document_state=_document_without_active(DocumentStatus.NO_DOCUMENT),
        project=None,
        editing_session=None,
        interaction=_interaction(selection=SelectionSummary()),
        preview=None,
        export=None,
    )
    for command in {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.APPLICATION_EXIT,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.HELP_ABOUT,
    }:
        assert _state(no_document, command).enabled
    for command in {
        CommandId.DOCUMENT_CLOSE,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.EDIT_DELETE,
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }:
        assert _state(no_document, command).reason_code is CommandReasonCode.NO_DOCUMENT

    opening = coordinator.project(
        document_state=_document_without_active(DocumentStatus.OPENING),
        project=None,
        editing_session=None,
        interaction=_interaction(selection=SelectionSummary()),
        preview=None,
        export=None,
    )
    for command in {
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.HELP_ABOUT,
    }:
        assert _state(opening, command).enabled
    assert _state(opening, CommandId.EXPORT_OPEN_PANEL).reason_code is CommandReasonCode.DOCUMENT_OPENING

    closed = coordinator.project(
        document_state=_document_without_active(DocumentStatus.CLOSED),
        project=None,
        editing_session=None,
        interaction=_interaction(modal_active=True, selection=SelectionSummary()),
        preview=None,
        export=None,
    )
    assert all(
        not state.visible
        or state.reason_code is CommandReasonCode.DOCUMENT_CLOSED
        for state in closed.states
    )


@pytest.mark.parametrize(
    ("status", "operation_reason"),
    [
        (DocumentStatus.OPENING, CommandReasonCode.DOCUMENT_OPENING),
        (DocumentStatus.SAVING, CommandReasonCode.DOCUMENT_SAVING),
        (DocumentStatus.CLOSING, CommandReasonCode.DOCUMENT_CLOSING),
    ],
)
def test_operation_task_local_positive_precedes_operation_reason(
    status: DocumentStatus,
    operation_reason: CommandReasonCode,
) -> None:
    active = _active_inputs(status=status)
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    cancel = _project(
        coordinator,
        active,
        export=_export(active_job_id="job-1", cancel_available=True),
    )
    assert _state(cancel, CommandId.EXPORT_OPEN_PANEL).enabled
    assert _state(cancel, CommandId.EXPORT_CANCEL).enabled
    assert _state(cancel, CommandId.EXPORT_OPEN_OUTPUT).reason_code is operation_reason
    assert _state(cancel, CommandId.EXPORT_RETRY).reason_code is operation_reason
    output = _project(
        coordinator,
        active,
        export=_export(output_path="C:/output.mp4"),
    )
    assert _state(output, CommandId.EXPORT_OPEN_OUTPUT).enabled


def test_saving_allow_list_and_closing_matrix_are_deterministic() -> None:
    saving = _active_inputs(status=DocumentStatus.SAVING)
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    snapshot = _project(coordinator, saving)
    for command in {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.PLAYBACK_BEGIN,
        CommandId.HELP_ABOUT,
    }:
        assert _state(snapshot, command).enabled
    for command in {
        CommandId.DOCUMENT_SAVE,
        CommandId.APPLICATION_EXIT,
        CommandId.EDIT_DELETE,
        CommandId.EXPORT_START,
        CommandId.EXPORT_RETRY,
    }:
        assert _state(snapshot, command).reason_code is CommandReasonCode.DOCUMENT_SAVING

    closing = _active_inputs(status=DocumentStatus.CLOSING)
    closed_snapshot = _project(coordinator, closing)
    assert all(
        not state.visible
        or state.command_id is CommandId.EXPORT_OPEN_PANEL
        or state.reason_code is CommandReasonCode.DOCUMENT_CLOSING
        for state in closed_snapshot.states
    )


def test_hidden_terminal_modal_drag_export_and_family_precedence() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    modal = _project(
        coordinator,
        active,
        interaction=_interaction(modal_active=True, timeline_drag_active=True),
        preview=_preview(PlaybackStatus.ERROR),
        export=_export(active_job_id="job-1", cancel_available=True),
    )
    assert _state(modal, CommandId.DOCUMENT_NEW).reason_code is CommandReasonCode.MODAL_ACTIVE
    assert _state(modal, CommandId.DOCUMENT_OPEN_RECENT).reason_code is CommandReasonCode.FEATURE_UNAVAILABLE

    dragged = _project(
        coordinator,
        active,
        interaction=_interaction(timeline_drag_active=True),
        export=_export(active_job_id="job-1", cancel_available=True),
    )
    assert _state(dragged, CommandId.DOCUMENT_NEW).reason_code is CommandReasonCode.TIMELINE_DRAG_ACTIVE
    assert _state(dragged, CommandId.DOCUMENT_SAVE).reason_code is CommandReasonCode.TIMELINE_DRAG_ACTIVE
    assert _state(dragged, CommandId.EDIT_DELETE).reason_code is CommandReasonCode.TIMELINE_DRAG_ACTIVE
    assert _state(dragged, CommandId.APPLICATION_EXIT).reason_code is CommandReasonCode.TIMELINE_DRAG_ACTIVE

    exporting = _project(
        coordinator,
        active,
        export=_export(active_job_id="job-1", cancel_available=True),
    )
    for command in {CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN, CommandId.DOCUMENT_CLOSE}:
        assert _state(exporting, command).reason_code is CommandReasonCode.EXPORT_ACTIVE
    assert _state(exporting, CommandId.APPLICATION_EXIT).enabled
    assert _state(exporting, CommandId.DOCUMENT_SAVE_AS).enabled
    assert _state(exporting, CommandId.EDIT_DELETE).enabled


@pytest.mark.parametrize("source_kind", list(DocumentSourceKind))
@pytest.mark.parametrize("dirty", [False, True])
def test_save_matrix_is_source_agnostic_but_dirty_sensitive(
    source_kind: DocumentSourceKind,
    dirty: bool,
) -> None:
    active = _active_inputs(source_kind=source_kind, dirty=dirty)
    snapshot = _project(
        CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS), active
    )
    save = _state(snapshot, CommandId.DOCUMENT_SAVE)
    assert save.enabled is dirty
    assert save.reason_code is (
        None if dirty else CommandReasonCode.DOCUMENT_CLEAN
    )
    assert _state(snapshot, CommandId.DOCUMENT_SAVE_AS).enabled


@pytest.mark.parametrize(
    ("scope", "edit_enabled", "playback_enabled"),
    [
        (FocusScope.TIMELINE, True, True),
        (FocusScope.PREVIEW, False, True),
        (FocusScope.GLOBAL, False, False),
        (FocusScope.MEDIA, False, False),
        (FocusScope.TEXT_INPUT, False, False),
    ],
)
def test_focus_scope_only_gates_timeline_edit_and_playback_content_commands(
    scope: FocusScope,
    edit_enabled: bool,
    playback_enabled: bool,
) -> None:
    active = _active_inputs()
    snapshot = _project(
        CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS),
        active,
        interaction=_interaction(focus_scope=scope),
    )
    assert _state(snapshot, CommandId.EDIT_DELETE).enabled is edit_enabled
    assert _state(snapshot, CommandId.PLAYBACK_TOGGLE).enabled is playback_enabled
    assert _state(snapshot, CommandId.DOCUMENT_SAVE).enabled


def test_undo_and_redo_are_read_from_editing_session() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    initial = _project(coordinator, active)
    assert _state(initial, CommandId.EDIT_UNDO).reason_code is CommandReasonCode.NOTHING_TO_UNDO
    assert _state(initial, CommandId.EDIT_REDO).reason_code is CommandReasonCode.NOTHING_TO_REDO

    assert active.editing.move("clip-video", new_start=Time.seconds(5)).accepted
    after_edit = _project(coordinator, active)
    assert _state(after_edit, CommandId.EDIT_UNDO).enabled
    assert _state(after_edit, CommandId.EDIT_REDO).reason_code is CommandReasonCode.NOTHING_TO_REDO
    assert active.editing.undo().accepted
    after_undo = _project(coordinator, active)
    assert _state(after_undo, CommandId.EDIT_REDO).enabled


def test_selection_missing_stale_unlinked_and_linked_targets() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    missing = _project(
        coordinator,
        active,
        interaction=_interaction(selection=SelectionSummary()),
    )
    stale = _project(
        coordinator,
        active,
        interaction=_interaction(selection=SelectionSummary("stale-clip")),
    )
    selected = _project(coordinator, active)
    assert _state(missing, CommandId.EDIT_DELETE).reason_code is CommandReasonCode.NO_SELECTION
    assert _state(stale, CommandId.EDIT_DELETE).reason_code is CommandReasonCode.NO_SELECTION
    assert _state(selected, CommandId.EDIT_DELETE).enabled

    linked = _active_inputs(linked=True)
    video = _project(
        coordinator,
        linked,
        interaction=_interaction(
            selection=SelectionSummary("clip-video-left")
        ),
    )
    audio = _project(
        coordinator,
        linked,
        interaction=_interaction(
            selection=SelectionSummary("clip-audio-left")
        ),
    )
    assert _state(video, CommandId.EDIT_DELETE).enabled
    assert _state(audio, CommandId.EDIT_DELETE).enabled
    assert audio.command_revision == video.command_revision


@pytest.mark.parametrize(
    ("video_time", "enabled"),
    [
        (Time.seconds(-1), False),
        (Time.zero(), False),
        (Time.seconds(1), True),
        (Time.seconds(4), False),
        (Time.seconds(5), False),
    ],
)
def test_split_uses_strict_clip_internal_range(
    video_time: Time,
    enabled: bool,
) -> None:
    active = _active_inputs()
    snapshot = _project(
        CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS),
        active,
        preview=_preview(video_time=video_time),
    )
    split = _state(snapshot, CommandId.EDIT_SPLIT)
    assert split.enabled is enabled
    assert split.reason_code is (
        None if enabled else CommandReasonCode.NO_SELECTION
    )


def test_family_precedence_for_empty_selection_preview_error_and_export_start() -> None:
    empty = _active_inputs(empty=True)
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    focused_out = _project(
        coordinator,
        empty,
        interaction=_interaction(
            focus_scope=FocusScope.TEXT_INPUT,
            selection=SelectionSummary(),
            canvas_preset_selected=False,
        ),
        preview=_preview(PlaybackStatus.ERROR),
        export=_export(active_job_id="job-1", cancel_available=False),
    )
    assert _state(focused_out, CommandId.EDIT_SPLIT).reason_code is CommandReasonCode.FOCUS_OUTSIDE_SCOPE
    assert _state(focused_out, CommandId.PLAYBACK_TOGGLE).reason_code is CommandReasonCode.PREVIEW_ERROR
    assert _state(focused_out, CommandId.EXPORT_START).reason_code is CommandReasonCode.EXPORT_JOB_ACTIVE

    no_active_export = _project(
        coordinator,
        empty,
        interaction=_interaction(selection=SelectionSummary(), canvas_preset_selected=False),
    )
    assert _state(no_active_export, CommandId.EDIT_SPLIT).reason_code is CommandReasonCode.TIMELINE_EMPTY
    assert _state(no_active_export, CommandId.PLAYBACK_TOGGLE).reason_code is CommandReasonCode.TIMELINE_EMPTY
    assert _state(no_active_export, CommandId.EXPORT_START).reason_code is CommandReasonCode.TIMELINE_EMPTY

    nonempty = _active_inputs()
    canvas_missing = _project(
        coordinator,
        nonempty,
        interaction=_interaction(canvas_preset_selected=False),
    )
    assert _state(canvas_missing, CommandId.EXPORT_START).reason_code is CommandReasonCode.CANVAS_UNSELECTED


@pytest.mark.parametrize(
    ("preview", "toggle_reason", "retry_reason"),
    [
        (None, CommandReasonCode.PREVIEW_CLOSED, CommandReasonCode.PREVIEW_CLOSED),
        (_preview(PlaybackStatus.CLOSED), CommandReasonCode.PREVIEW_CLOSED, CommandReasonCode.PREVIEW_CLOSED),
        (_preview(PlaybackStatus.ERROR), CommandReasonCode.PREVIEW_ERROR, None),
        (_preview(PlaybackStatus.PAUSED), None, CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE),
        (_preview(PlaybackStatus.PLAYING, requested_playing=True), None, CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE),
        (_preview(PlaybackStatus.ENDED), None, CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE),
    ],
)
def test_preview_family_matrix(
    preview: PreviewCommandObservation | None,
    toggle_reason: CommandReasonCode | None,
    retry_reason: CommandReasonCode | None,
) -> None:
    active = _active_inputs()
    snapshot = CommandStateCoordinator(
        available_commands=_AVAILABLE_COMMANDS
    ).project(
        document_state=active.state,
        project=active.project,
        editing_session=active.editing,
        interaction=_interaction(),
        preview=preview,
        export=None,
    )
    assert _state(snapshot, CommandId.PLAYBACK_TOGGLE).reason_code is toggle_reason
    assert _state(snapshot, CommandId.PLAYBACK_BEGIN).reason_code is toggle_reason
    assert _state(snapshot, CommandId.PLAYBACK_RETRY).reason_code is retry_reason
    assert _state(snapshot, CommandId.PLAYBACK_TOGGLE).checked is (
        False if preview is None else preview.requested_playing
    )


def test_export_cancel_retry_output_panel_and_canvas_matrix() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    inactive = _project(coordinator, active)
    assert _state(inactive, CommandId.EXPORT_OPEN_PANEL).enabled
    assert _state(inactive, CommandId.EXPORT_CANCEL).reason_code is CommandReasonCode.EXPORT_JOB_INACTIVE
    assert _state(inactive, CommandId.EXPORT_RETRY).reason_code is CommandReasonCode.EXPORT_RETRY_UNAVAILABLE
    assert _state(inactive, CommandId.EXPORT_OPEN_OUTPUT).reason_code is CommandReasonCode.EXPORT_OUTPUT_UNAVAILABLE

    active_job = _project(
        coordinator,
        active,
        export=_export(active_job_id="job-1", cancel_available=True),
    )
    assert _state(active_job, CommandId.EXPORT_CANCEL).enabled
    assert _state(active_job, CommandId.EXPORT_START).reason_code is CommandReasonCode.EXPORT_JOB_ACTIVE

    retry = _project(coordinator, active, export=_export(retry_job_id="retry-1"))
    assert _state(retry, CommandId.EXPORT_RETRY).enabled
    output = _project(coordinator, active, export=_export(output_path="C:/out.mp4"))
    assert _state(output, CommandId.EXPORT_OPEN_OUTPUT).enabled


def test_first_revision_is_zero_and_equivalent_projection_is_stable() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    first = _project(coordinator, active)
    second = _project(coordinator, active)
    assert first.command_revision == second.command_revision == 0


def test_equivalent_focus_and_linked_member_changes_do_not_advance_revision() -> None:
    active = _active_inputs(linked=True)
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    first = _project(
        coordinator,
        active,
        interaction=_interaction(
            focus_scope=FocusScope.GLOBAL,
            selection=SelectionSummary("clip-video-left"),
        ),
    )
    equivalent_focus = _project(
        coordinator,
        active,
        interaction=_interaction(
            focus_scope=FocusScope.MEDIA,
            selection=SelectionSummary("clip-video-left"),
        ),
    )
    other_member = _project(
        coordinator,
        active,
        interaction=_interaction(
            focus_scope=FocusScope.MEDIA,
            selection=SelectionSummary("clip-audio-left"),
        ),
    )
    assert first.command_revision == equivalent_focus.command_revision == 0
    assert other_member.command_revision == 0


@pytest.mark.parametrize(
    "status",
    [
        PlaybackStatus.PAUSED,
        PlaybackStatus.SEEKING,
        PlaybackStatus.BUFFERING,
        PlaybackStatus.PLAYING,
    ],
)
def test_ready_preview_transport_phases_do_not_advance_revision(
    status: PlaybackStatus,
) -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    first = _project(coordinator, active, preview=_preview(PlaybackStatus.PAUSED))
    current = _project(coordinator, active, preview=_preview(status))
    assert first.command_revision == current.command_revision == 0


def test_requested_playing_preview_mode_split_and_project_revision_advance_monotonically() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    revision = _project(coordinator, active).command_revision
    requested = _project(
        coordinator,
        active,
        preview=_preview(requested_playing=True),
    )
    assert requested.command_revision == revision + 1
    ended = _project(
        coordinator,
        active,
        preview=_preview(PlaybackStatus.ENDED, requested_playing=True),
    )
    assert ended.command_revision == requested.command_revision + 1
    ready = _project(
        coordinator,
        active,
        preview=_preview(PlaybackStatus.PAUSED, requested_playing=True),
    )
    assert ready.command_revision == ended.command_revision + 1
    split_invalid = _project(
        coordinator,
        active,
        preview=_preview(PlaybackStatus.PAUSED, requested_playing=True, video_time=Time.zero()),
    )
    assert split_invalid.command_revision == ready.command_revision + 1
    moved_inside = _project(
        coordinator,
        active,
        preview=_preview(PlaybackStatus.PAUSED, requested_playing=True, video_time=Time.seconds(2)),
    )
    assert moved_inside.command_revision == split_invalid.command_revision + 1
    moved_inside_again = _project(
        coordinator,
        active,
        preview=_preview(PlaybackStatus.PAUSED, requested_playing=True, video_time=Time.seconds(3)),
    )
    assert moved_inside_again.command_revision == moved_inside.command_revision
    project_changed = replace(
        active,
        state=replace(active.state, project_revision=1),
    )
    changed = _project(
        coordinator,
        project_changed,
        preview=_preview(PlaybackStatus.PAUSED, requested_playing=True, video_time=Time.seconds(3)),
    )
    assert changed.command_revision == moved_inside_again.command_revision + 1


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (
            _export(active_job_id="active-1", cancel_available=True),
            _export(active_job_id="active-2", cancel_available=True),
        ),
        (_export(retry_job_id="retry-1"), _export(retry_job_id="retry-2")),
        (_export(output_path="C:/one.mp4"), _export(output_path="C:/two.mp4")),
    ],
)
def test_export_execution_target_identity_advances_revision(
    first: ExportCommandObservation,
    second: ExportCommandObservation,
) -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    before = _project(coordinator, active, export=first)
    after = _project(coordinator, active, export=second)
    assert after.command_revision == before.command_revision + 1


def test_document_state_revision_and_last_error_update_snapshot_without_command_revision() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    first = _project(coordinator, active)
    observed = replace(
        active,
        state=replace(
            active.state,
            state_revision=7,
            last_error=DocumentError("io", "failed", "save"),
        ),
    )
    second = _project(coordinator, observed)
    assert second.document_revision == 7
    assert second.command_revision == first.command_revision


def test_session_path_source_and_distinct_clip_target_advance_revision() -> None:
    active = _active_inputs()
    active.project.edit_timeline(active.editing.timeline_id).insert_media_clip(
        clip_id="clip-audio",
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
    )
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    first = _project(coordinator, active)
    audio_target = _project(
        coordinator,
        active,
        interaction=_interaction(selection=SelectionSummary("clip-audio")),
    )
    assert audio_target.command_revision == first.command_revision + 1
    path_changed = replace(
        active,
        state=replace(active.state, path=Path("C:/movix/renamed.movix")),
    )
    path_snapshot = _project(
        coordinator,
        path_changed,
        interaction=_interaction(selection=SelectionSummary("clip-audio")),
    )
    assert path_snapshot.command_revision == audio_target.command_revision + 1
    source_changed = replace(
        path_changed,
        state=replace(
            path_changed.state,
            source_kind=DocumentSourceKind.LEGACY,
        ),
    )
    source_snapshot = _project(
        coordinator,
        source_changed,
        interaction=_interaction(selection=SelectionSummary("clip-audio")),
    )
    assert source_snapshot.command_revision == path_snapshot.command_revision + 1
    session_changed = replace(
        source_changed,
        state=replace(source_changed.state, session_id="session-2"),
    )
    session_snapshot = _project(
        coordinator,
        session_changed,
        interaction=_interaction(selection=SelectionSummary("clip-audio")),
    )
    assert session_snapshot.command_revision == source_snapshot.command_revision + 1


@pytest.mark.parametrize("status", [DocumentStatus.NO_DOCUMENT, DocumentStatus.CLOSED])
def test_no_active_document_rejects_project_child_and_selection_composition(
    status: DocumentStatus,
) -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    document = _document_without_active(status)
    with pytest.raises(ValueError):
        coordinator.project(
            document_state=document,
            project=active.project,
            editing_session=active.editing,
            interaction=_interaction(selection=SelectionSummary()),
            preview=None,
            export=None,
        )
    with pytest.raises(ValueError):
        coordinator.project(
            document_state=document,
            project=None,
            editing_session=None,
            interaction=_interaction(),
            preview=None,
            export=None,
        )
    with pytest.raises(ValueError):
        coordinator.project(
            document_state=document,
            project=None,
            editing_session=None,
            interaction=_interaction(selection=SelectionSummary()),
            preview=_preview(),
            export=None,
        )


def test_active_identity_and_editing_session_composition_are_strictly_validated() -> None:
    active = _active_inputs()
    other = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    with pytest.raises(ValueError):
        coordinator.project(
            document_state=replace(active.state, project_id="wrong"),
            project=active.project,
            editing_session=active.editing,
            interaction=_interaction(),
            preview=_preview(),
            export=None,
        )
    with pytest.raises(ValueError):
        coordinator.project(
            document_state=active.state,
            project=active.project,
            editing_session=other.editing,
            interaction=_interaction(),
            preview=_preview(),
            export=None,
        )
    with pytest.raises(TypeError):
        coordinator.project(
            document_state=active.state,
            project=object(),  # type: ignore[arg-type]
            editing_session=active.editing,
            interaction=_interaction(),
            preview=_preview(),
            export=None,
        )


def test_opening_accepts_complete_old_active_document_or_no_active_document() -> None:
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    old = _active_inputs(status=DocumentStatus.OPENING)
    assert _project(coordinator, old).session_id == "session-1"
    no_active = _document_without_active(DocumentStatus.OPENING)
    snapshot = coordinator.project(
        document_state=no_active,
        project=None,
        editing_session=None,
        interaction=_interaction(selection=SelectionSummary()),
        preview=None,
        export=None,
    )
    assert snapshot.session_id is None


def test_failed_composition_does_not_advance_revision_or_replace_semantic_key() -> None:
    active = _active_inputs()
    coordinator = CommandStateCoordinator(available_commands=_AVAILABLE_COMMANDS)
    first = _project(coordinator, active)
    with pytest.raises(ValueError):
        coordinator.project(
            document_state=replace(active.state, project_id="wrong"),
            project=active.project,
            editing_session=active.editing,
            interaction=_interaction(),
            preview=_preview(),
            export=None,
        )
    repeated = _project(coordinator, active)
    changed = _project(
        coordinator,
        active,
        interaction=_interaction(modal_active=True),
    )
    assert first.command_revision == repeated.command_revision == 0
    assert changed.command_revision == 1


def test_projection_does_not_mutate_project_history_or_input_dtos() -> None:
    active = _active_inputs(linked=True)
    interaction = _interaction(
        selection=SelectionSummary("clip-video-left")
    )
    preview = _preview()
    export = _export(retry_job_id="retry-1")
    project_before = active.project.to_dict()
    history_before = (
        active.editing.history.entries,
        active.editing.can_undo,
        active.editing.can_redo,
        active.editing.is_dirty,
    )
    inputs_before = (active.state, interaction, preview, export)

    snapshot = CommandStateCoordinator(
        available_commands=_AVAILABLE_COMMANDS
    ).project(
        document_state=active.state,
        project=active.project,
        editing_session=active.editing,
        interaction=interaction,
        preview=preview,
        export=export,
    )

    assert snapshot.command_revision == 0
    assert active.project.to_dict() == project_before
    assert (
        active.editing.history.entries,
        active.editing.can_undo,
        active.editing.can_redo,
        active.editing.is_dirty,
    ) == history_before
    assert (active.state, interaction, preview, export) == inputs_before
