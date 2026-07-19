from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from movix.core import CoreError, EntityId, ErrorCode, Project, Time, Timeline
from movix.editing import TimelineEditSession

from .document_session import DocumentState, DocumentStatus
from .playback import PlaybackStatus


class CommandId(str, Enum):
    DOCUMENT_NEW = "document.new"
    DOCUMENT_OPEN = "document.open"
    DOCUMENT_OPEN_RECENT = "document.open_recent"
    DOCUMENT_CLOSE = "document.close"
    DOCUMENT_SAVE = "document.save"
    DOCUMENT_SAVE_AS = "document.save_as"
    APPLICATION_EXIT = "application.exit"
    EDIT_UNDO = "edit.undo"
    EDIT_REDO = "edit.redo"
    EDIT_SPLIT = "edit.split"
    EDIT_DELETE = "edit.delete"
    VIEW_MEDIA_PANEL = "view.media_panel"
    VIEW_TIMELINE_ZOOM_IN = "view.timeline_zoom_in"
    VIEW_TIMELINE_ZOOM_OUT = "view.timeline_zoom_out"
    VIEW_TIMELINE_ZOOM_RESET = "view.timeline_zoom_reset"
    VIEW_THEME_LIGHT = "view.theme_light"
    VIEW_THEME_DARK = "view.theme_dark"
    PLAYBACK_TOGGLE = "playback.toggle"
    PLAYBACK_BEGIN = "playback.begin"
    PLAYBACK_PREVIOUS_FRAME = "playback.previous_frame"
    PLAYBACK_NEXT_FRAME = "playback.next_frame"
    PLAYBACK_RETRY = "playback.retry"
    EXPORT_OPEN_PANEL = "export.open_panel"
    EXPORT_START = "export.start"
    EXPORT_CANCEL = "export.cancel"
    EXPORT_RETRY = "export.retry"
    EXPORT_OPEN_OUTPUT = "export.open_output"
    HELP_ABOUT = "help.about"


class CommandReasonCode(str, Enum):
    NO_DOCUMENT = "no_document"
    DOCUMENT_CLOSED = "document_closed"
    DOCUMENT_OPENING = "document_opening"
    DOCUMENT_SAVING = "document_saving"
    DOCUMENT_CLOSING = "document_closing"
    DOCUMENT_CLEAN = "document_clean"
    DOCUMENT_SAVE_AS_REQUIRED = "document_save_as_required"
    MODAL_ACTIVE = "modal_active"
    TIMELINE_DRAG_ACTIVE = "timeline_drag_active"
    EXPORT_ACTIVE = "export_active"
    EXPORT_JOB_ACTIVE = "export_job_active"
    EXPORT_JOB_INACTIVE = "export_job_inactive"
    NO_SELECTION = "no_selection"
    FOCUS_OUTSIDE_SCOPE = "focus_outside_scope"
    NOTHING_TO_UNDO = "nothing_to_undo"
    NOTHING_TO_REDO = "nothing_to_redo"
    PREVIEW_CLOSED = "preview_closed"
    PREVIEW_ERROR = "preview_error"
    PREVIEW_RETRY_UNAVAILABLE = "preview_retry_unavailable"
    TIMELINE_EMPTY = "timeline_empty"
    CANVAS_UNSELECTED = "canvas_unselected"
    EXPORT_RETRY_UNAVAILABLE = "export_retry_unavailable"
    EXPORT_OUTPUT_UNAVAILABLE = "export_output_unavailable"
    FEATURE_UNAVAILABLE = "feature_unavailable"
    COMMAND_STATE_STALE = "command_state_stale"


class FocusScope(str, Enum):
    GLOBAL = "global"
    TIMELINE = "timeline"
    PREVIEW = "preview"
    MEDIA = "media"
    TEXT_INPUT = "text_input"


@dataclass(frozen=True, slots=True)
class SelectionSummary:
    selected_clip_id: EntityId | None = None

    def __post_init__(self) -> None:
        if self.selected_clip_id is not None:
            _validate_identity(self.selected_clip_id, "selected_clip_id")


@dataclass(frozen=True, slots=True)
class CommandInteractionContext:
    focus_scope: FocusScope
    modal_active: bool
    timeline_drag_active: bool
    selection: SelectionSummary
    media_panel_visible: bool
    export_panel_visible: bool
    theme_light_active: bool
    canvas_preset_selected: bool

    def __post_init__(self) -> None:
        if not isinstance(self.focus_scope, FocusScope):
            raise TypeError("focus_scope must be a FocusScope")
        if not isinstance(self.selection, SelectionSummary):
            raise TypeError("selection must be a SelectionSummary")
        for name in (
            "modal_active",
            "timeline_drag_active",
            "media_panel_visible",
            "export_panel_visible",
            "theme_light_active",
            "canvas_preset_selected",
        ):
            _validate_bool(getattr(self, name), name)


@dataclass(frozen=True, slots=True)
class PreviewCommandObservation:
    playback_status: PlaybackStatus
    requested_playing: bool
    video_time: Time

    def __post_init__(self) -> None:
        if not isinstance(self.playback_status, PlaybackStatus):
            raise TypeError("playback_status must be a PlaybackStatus")
        _validate_bool(self.requested_playing, "requested_playing")
        if not isinstance(self.video_time, Time):
            raise TypeError("video_time must be a Time")


@dataclass(frozen=True, slots=True)
class ExportCommandObservation:
    active_job_id: str | None
    cancel_available: bool
    retry_job_id: str | None
    output_path: str | None

    def __post_init__(self) -> None:
        for name in ("active_job_id", "retry_job_id", "output_path"):
            value = getattr(self, name)
            if value is not None:
                _validate_identity(value, name)
        _validate_bool(self.cancel_available, "cancel_available")
        if self.cancel_available and self.active_job_id is None:
            raise ValueError("cancel_available requires active_job_id")
        if self.active_job_id is not None and self.retry_job_id is not None:
            raise ValueError("retry_job_id cannot coexist with active_job_id")
        if self.output_path is not None and (
            self.active_job_id is not None or self.retry_job_id is not None
        ):
            raise ValueError(
                "output_path cannot coexist with active or retry job identity"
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


@dataclass(frozen=True, slots=True)
class CommandState:
    command_id: CommandId
    enabled: bool
    reason_code: CommandReasonCode | None
    user_text: str | None
    visible: bool
    checked: bool | None

    def __post_init__(self) -> None:
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        _validate_bool(self.enabled, "enabled")
        if self.reason_code is not None and not isinstance(
            self.reason_code, CommandReasonCode
        ):
            raise TypeError("reason_code must be a CommandReasonCode or None")
        if self.user_text is not None and not isinstance(self.user_text, str):
            raise TypeError("user_text must be a string or None")
        _validate_bool(self.visible, "visible")
        if self.checked is not None:
            _validate_bool(self.checked, "checked")
        if self.enabled != (self.reason_code is None):
            raise ValueError("enabled must be true exactly when reason_code is None")
        if not self.visible:
            if (
                self.enabled
                or self.reason_code is not CommandReasonCode.FEATURE_UNAVAILABLE
                or self.user_text is not None
                or self.checked is not None
            ):
                raise ValueError("hidden CommandState must use the hidden state")
            return
        if self.reason_code is CommandReasonCode.FEATURE_UNAVAILABLE:
            raise ValueError("feature_unavailable CommandState must be hidden")
        if self.command_id in _CHECKABLE_COMMANDS:
            if not isinstance(self.checked, bool):
                raise TypeError("visible checkable CommandState requires checked bool")
        elif self.checked is not None:
            raise ValueError("non-checkable CommandState must use checked=None")


@dataclass(frozen=True, slots=True)
class CommandStateSnapshot:
    session_id: str | None
    document_revision: int
    command_revision: int
    states: tuple[CommandState, ...]

    def __post_init__(self) -> None:
        if self.session_id is not None:
            _validate_identity(self.session_id, "session_id")
        _validate_revision(self.document_revision, "document_revision")
        _validate_revision(self.command_revision, "command_revision")
        if not isinstance(self.states, tuple):
            raise TypeError("states must be a tuple")
        if any(not isinstance(state, CommandState) for state in self.states):
            raise TypeError("states must contain CommandState values")
        expected = tuple(CommandId)
        actual = tuple(state.command_id for state in self.states)
        if len(actual) != len(expected):
            raise ValueError("states must contain exactly 28 CommandState values")
        if len(set(actual)) != len(actual):
            raise ValueError("states must contain each CommandId exactly once")
        if actual != expected:
            raise ValueError("states must follow CommandId declaration order")

    def state_for(self, command_id: CommandId) -> CommandState:
        if not isinstance(command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        return self.states[tuple(CommandId).index(command_id)]


@dataclass(frozen=True, slots=True)
class _ProjectionFacts:
    timeline: Timeline | None
    timeline_empty: bool
    selection_target: tuple[str, str] | None
    split_available: bool


_DOCUMENT_DRAG_COMMANDS = frozenset(
    {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.DOCUMENT_CLOSE,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.APPLICATION_EXIT,
    }
)
_EDIT_COMMANDS = frozenset(
    {
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
        CommandId.EDIT_SPLIT,
        CommandId.EDIT_DELETE,
    }
)
_ZOOM_COMMANDS = frozenset(
    {
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
    }
)
_CURRENTLY_UNAVAILABLE_COMMANDS = frozenset(
    {
        CommandId.DOCUMENT_OPEN_RECENT,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
        CommandId.PLAYBACK_PREVIOUS_FRAME,
        CommandId.PLAYBACK_NEXT_FRAME,
    }
)
_OPENING_ALLOW_LIST = frozenset(
    {
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.HELP_ABOUT,
    }
)
_SAVING_ALLOW_LIST = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.PLAYBACK_BEGIN,
        CommandId.PLAYBACK_PREVIOUS_FRAME,
        CommandId.PLAYBACK_NEXT_FRAME,
        CommandId.PLAYBACK_RETRY,
        CommandId.HELP_ABOUT,
    }
)


class CommandStateCoordinator:
    __slots__ = ("_available_commands", "_command_revision", "_semantic_key")

    def __init__(
        self,
        *,
        available_commands: Iterable[CommandId],
    ) -> None:
        try:
            commands = tuple(available_commands)
        except TypeError as error:
            raise TypeError("available_commands must be an Iterable") from error
        if any(not isinstance(command, CommandId) for command in commands):
            raise TypeError("available_commands must contain CommandId values")
        if len(set(commands)) != len(commands):
            raise ValueError("available_commands must not contain duplicates")
        unavailable = tuple(
            command
            for command in CommandId
            if command in commands and command in _CURRENTLY_UNAVAILABLE_COMMANDS
        )
        if unavailable:
            values = ", ".join(command.value for command in unavailable)
            raise ValueError(
                "available_commands contains currently unavailable CommandId "
                f"values: {values}"
            )
        self._available_commands = frozenset(commands)
        self._command_revision: int | None = None
        self._semantic_key: tuple[object, ...] | None = None

    def project(
        self,
        *,
        document_state: DocumentState,
        project: Project | None,
        editing_session: TimelineEditSession | None,
        interaction: CommandInteractionContext,
        preview: PreviewCommandObservation | None,
        export: ExportCommandObservation | None,
    ) -> CommandStateSnapshot:
        _validate_projection_types(
            document_state=document_state,
            project=project,
            editing_session=editing_session,
            interaction=interaction,
            preview=preview,
            export=export,
        )
        facts = _derive_projection_facts(
            document_state=document_state,
            project=project,
            editing_session=editing_session,
            interaction=interaction,
            preview=preview,
            export=export,
        )
        states = tuple(
            self._state_for(
                command_id,
                document_state=document_state,
                editing_session=editing_session,
                interaction=interaction,
                preview=preview,
                export=export,
                facts=facts,
            )
            for command_id in CommandId
        )
        semantic_key = _semantic_key(
            states=states,
            document_state=document_state,
            project=project,
            selection_target=facts.selection_target,
            preview=preview,
            export=export,
        )
        if self._semantic_key is None:
            next_revision = 0
        elif semantic_key == self._semantic_key:
            if self._command_revision is None:
                raise AssertionError("cached semantic key requires command revision")
            next_revision = self._command_revision
        else:
            if self._command_revision is None:
                raise AssertionError("cached semantic key requires command revision")
            next_revision = self._command_revision + 1
        snapshot = CommandStateSnapshot(
            session_id=document_state.session_id,
            document_revision=document_state.state_revision,
            command_revision=next_revision,
            states=states,
        )
        self._semantic_key = semantic_key
        self._command_revision = next_revision
        return snapshot

    def _state_for(
        self,
        command_id: CommandId,
        *,
        document_state: DocumentState,
        editing_session: TimelineEditSession | None,
        interaction: CommandInteractionContext,
        preview: PreviewCommandObservation | None,
        export: ExportCommandObservation | None,
        facts: _ProjectionFacts,
    ) -> CommandState:
        if command_id not in self._available_commands:
            return CommandState(
                command_id=command_id,
                enabled=False,
                reason_code=CommandReasonCode.FEATURE_UNAVAILABLE,
                user_text=None,
                visible=False,
                checked=None,
            )
        reason = _reason_for_command(
            command_id,
            document_state=document_state,
            editing_session=editing_session,
            interaction=interaction,
            preview=preview,
            export=export,
            facts=facts,
        )
        return CommandState(
            command_id=command_id,
            enabled=reason is None,
            reason_code=reason,
            user_text=None,
            visible=True,
            checked=_checked_for_command(command_id, interaction, preview),
        )


def _validate_projection_types(
    *,
    document_state: object,
    project: object,
    editing_session: object,
    interaction: object,
    preview: object,
    export: object,
) -> None:
    if not isinstance(document_state, DocumentState):
        raise TypeError("document_state must be a DocumentState")
    if project is not None and not isinstance(project, Project):
        raise TypeError("project must be a Project or None")
    if editing_session is not None and not isinstance(
        editing_session, TimelineEditSession
    ):
        raise TypeError("editing_session must be a TimelineEditSession or None")
    if not isinstance(interaction, CommandInteractionContext):
        raise TypeError("interaction must be a CommandInteractionContext")
    if preview is not None and not isinstance(preview, PreviewCommandObservation):
        raise TypeError("preview must be a PreviewCommandObservation or None")
    if export is not None and not isinstance(export, ExportCommandObservation):
        raise TypeError("export must be an ExportCommandObservation or None")


def _derive_projection_facts(
    *,
    document_state: DocumentState,
    project: Project | None,
    editing_session: TimelineEditSession | None,
    interaction: CommandInteractionContext,
    preview: PreviewCommandObservation | None,
    export: ExportCommandObservation | None,
) -> _ProjectionFacts:
    status = document_state.status
    has_active_identity = all(
        value is not None
        for value in (
            document_state.session_id,
            document_state.project_id,
            document_state.timeline_id,
        )
    )
    has_partial_identity = any(
        value is not None
        for value in (
            document_state.session_id,
            document_state.project_id,
            document_state.timeline_id,
        )
    )
    has_active_objects = project is not None and editing_session is not None
    has_partial_objects = project is not None or editing_session is not None

    if status in (DocumentStatus.NO_DOCUMENT, DocumentStatus.CLOSED):
        if has_partial_identity or has_partial_objects:
            raise ValueError(f"{status.value} cannot include an active document")
        if preview is not None or export is not None:
            raise ValueError(f"{status.value} cannot include child observations")
        if interaction.selection.selected_clip_id is not None:
            raise ValueError(f"{status.value} cannot include a selected Clip")
        return _ProjectionFacts(None, True, None, False)

    if status is DocumentStatus.OPENING:
        if has_partial_identity != has_active_identity:
            raise ValueError("OPENING active document identity must be complete")
        if has_partial_objects != has_active_objects:
            raise ValueError("OPENING active document objects must be complete")
        if has_active_identity != has_active_objects:
            raise ValueError(
                "OPENING identity and active document objects must coexist"
            )
        if not has_active_objects:
            if preview is not None or export is not None:
                raise ValueError(
                    "OPENING without an active document cannot include children"
                )
            if interaction.selection.selected_clip_id is not None:
                raise ValueError(
                    "OPENING without an active document cannot include selection"
                )
            return _ProjectionFacts(None, True, None, False)
    elif status in (
        DocumentStatus.READY,
        DocumentStatus.SAVING,
        DocumentStatus.CLOSING,
    ):
        if not has_active_identity or not has_active_objects:
            raise ValueError(f"{status.value} requires one active document")
    else:
        raise ValueError("document_state status is unsupported")

    if project is None or editing_session is None:
        raise AssertionError("active document validation must provide both objects")
    project.validate()
    if project.id != document_state.project_id:
        raise ValueError("project identity does not match document_state")
    if editing_session.project is not project:
        raise ValueError("editing_session must own the active Project instance")
    if editing_session.timeline_id != document_state.timeline_id:
        raise ValueError("editing_session Timeline does not match document_state")
    timeline = project.get_timeline(document_state.timeline_id)

    selected_id = interaction.selection.selected_clip_id
    selection_target: tuple[str, str] | None = None
    selected_item = None
    if selected_id is not None:
        try:
            selected_item = timeline.get_item(selected_id)
        except CoreError as error:
            if error.code is not ErrorCode.ENTITY_NOT_FOUND:
                raise
        if selected_item is not None:
            link = timeline.find_av_clip_link_for_clip(selected_id)
            selection_target = (
                ("clip", selected_id)
                if link is None
                else ("av_link", link.id)
            )

    timeline_empty = not any(track.items for track in timeline.tracks)
    split_available = (
        selected_item is not None
        and preview is not None
        and selected_item.timeline_range.contains_strict(preview.video_time)
    )
    return _ProjectionFacts(
        timeline=timeline,
        timeline_empty=timeline_empty,
        selection_target=selection_target,
        split_available=split_available,
    )


def _reason_for_command(
    command_id: CommandId,
    *,
    document_state: DocumentState,
    editing_session: TimelineEditSession | None,
    interaction: CommandInteractionContext,
    preview: PreviewCommandObservation | None,
    export: ExportCommandObservation | None,
    facts: _ProjectionFacts,
) -> CommandReasonCode | None:
    status = document_state.status
    if status is DocumentStatus.CLOSED:
        return CommandReasonCode.DOCUMENT_CLOSED
    if interaction.modal_active:
        return CommandReasonCode.MODAL_ACTIVE

    if status in (
        DocumentStatus.OPENING,
        DocumentStatus.SAVING,
        DocumentStatus.CLOSING,
    ) and document_state.session_id is not None:
        if command_id is CommandId.EXPORT_OPEN_PANEL:
            return None
        if command_id is CommandId.EXPORT_OPEN_OUTPUT and (
            export is not None and export.output_path is not None
        ):
            return None
        if command_id is CommandId.EXPORT_CANCEL and (
            export is not None and export.cancel_available
        ):
            return None

    if status is DocumentStatus.OPENING:
        if command_id not in _OPENING_ALLOW_LIST:
            return CommandReasonCode.DOCUMENT_OPENING
    elif status is DocumentStatus.SAVING:
        if command_id not in _SAVING_ALLOW_LIST:
            return CommandReasonCode.DOCUMENT_SAVING
    elif status is DocumentStatus.CLOSING:
        return CommandReasonCode.DOCUMENT_CLOSING

    if status is DocumentStatus.NO_DOCUMENT:
        if command_id in {
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.APPLICATION_EXIT,
            CommandId.VIEW_THEME_LIGHT,
            CommandId.VIEW_THEME_DARK,
            CommandId.HELP_ABOUT,
        }:
            return None
        return CommandReasonCode.NO_DOCUMENT

    if interaction.timeline_drag_active and command_id in (
        _DOCUMENT_DRAG_COMMANDS | _EDIT_COMMANDS | _ZOOM_COMMANDS
    ):
        return CommandReasonCode.TIMELINE_DRAG_ACTIVE

    if (
        status is DocumentStatus.READY
        and command_id
        in {
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
        }
        and export is not None
        and export.active_job_id is not None
    ):
        return CommandReasonCode.EXPORT_ACTIVE

    return _family_reason(
        command_id,
        document_state=document_state,
        editing_session=editing_session,
        interaction=interaction,
        preview=preview,
        export=export,
        facts=facts,
    )


def _family_reason(
    command_id: CommandId,
    *,
    document_state: DocumentState,
    editing_session: TimelineEditSession | None,
    interaction: CommandInteractionContext,
    preview: PreviewCommandObservation | None,
    export: ExportCommandObservation | None,
    facts: _ProjectionFacts,
) -> CommandReasonCode | None:
    if command_id in {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.DOCUMENT_CLOSE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.APPLICATION_EXIT,
    }:
        return None
    if command_id is CommandId.DOCUMENT_SAVE:
        return None if document_state.is_dirty else CommandReasonCode.DOCUMENT_CLEAN
    if command_id is CommandId.EDIT_UNDO:
        if interaction.focus_scope is not FocusScope.TIMELINE:
            return CommandReasonCode.FOCUS_OUTSIDE_SCOPE
        if editing_session is None or not editing_session.can_undo:
            return CommandReasonCode.NOTHING_TO_UNDO
        return None
    if command_id is CommandId.EDIT_REDO:
        if interaction.focus_scope is not FocusScope.TIMELINE:
            return CommandReasonCode.FOCUS_OUTSIDE_SCOPE
        if editing_session is None or not editing_session.can_redo:
            return CommandReasonCode.NOTHING_TO_REDO
        return None
    if command_id in {CommandId.EDIT_SPLIT, CommandId.EDIT_DELETE}:
        if interaction.focus_scope is not FocusScope.TIMELINE:
            return CommandReasonCode.FOCUS_OUTSIDE_SCOPE
        if facts.timeline_empty:
            return CommandReasonCode.TIMELINE_EMPTY
        if facts.selection_target is None:
            return CommandReasonCode.NO_SELECTION
        if command_id is CommandId.EDIT_SPLIT and not facts.split_available:
            return CommandReasonCode.NO_SELECTION
        return None
    if command_id in {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.HELP_ABOUT,
    }:
        return None
    if command_id in {CommandId.PLAYBACK_TOGGLE, CommandId.PLAYBACK_BEGIN}:
        if preview is None or preview.playback_status is PlaybackStatus.CLOSED:
            return CommandReasonCode.PREVIEW_CLOSED
        if preview.playback_status is PlaybackStatus.ERROR:
            return CommandReasonCode.PREVIEW_ERROR
        if facts.timeline_empty:
            return CommandReasonCode.TIMELINE_EMPTY
        if interaction.focus_scope not in {
            FocusScope.TIMELINE,
            FocusScope.PREVIEW,
        }:
            return CommandReasonCode.FOCUS_OUTSIDE_SCOPE
        return None
    if command_id is CommandId.PLAYBACK_RETRY:
        if preview is None or preview.playback_status is PlaybackStatus.CLOSED:
            return CommandReasonCode.PREVIEW_CLOSED
        if preview.playback_status is PlaybackStatus.ERROR:
            return None
        return CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE
    if command_id is CommandId.EXPORT_OPEN_PANEL:
        return None
    if command_id is CommandId.EXPORT_START:
        if export is not None and export.active_job_id is not None:
            return CommandReasonCode.EXPORT_JOB_ACTIVE
        if facts.timeline_empty:
            return CommandReasonCode.TIMELINE_EMPTY
        if not interaction.canvas_preset_selected:
            return CommandReasonCode.CANVAS_UNSELECTED
        return None
    if command_id is CommandId.EXPORT_CANCEL:
        if export is not None and export.cancel_available:
            return None
        return CommandReasonCode.EXPORT_JOB_INACTIVE
    if command_id is CommandId.EXPORT_RETRY:
        if export is not None and export.retry_job_id is not None:
            return None
        return CommandReasonCode.EXPORT_RETRY_UNAVAILABLE
    if command_id is CommandId.EXPORT_OPEN_OUTPUT:
        if export is not None and export.output_path is not None:
            return None
        return CommandReasonCode.EXPORT_OUTPUT_UNAVAILABLE
    raise AssertionError(f"visible CommandId has no family rule: {command_id.value}")


def _checked_for_command(
    command_id: CommandId,
    interaction: CommandInteractionContext,
    preview: PreviewCommandObservation | None,
) -> bool | None:
    if command_id is CommandId.VIEW_MEDIA_PANEL:
        return interaction.media_panel_visible
    if command_id is CommandId.VIEW_THEME_LIGHT:
        return interaction.theme_light_active
    if command_id is CommandId.VIEW_THEME_DARK:
        return not interaction.theme_light_active
    if command_id is CommandId.PLAYBACK_TOGGLE:
        return False if preview is None else preview.requested_playing
    if command_id is CommandId.EXPORT_OPEN_PANEL:
        return interaction.export_panel_visible
    return None


def _semantic_key(
    *,
    states: tuple[CommandState, ...],
    document_state: DocumentState,
    project: Project | None,
    selection_target: tuple[str, str] | None,
    preview: PreviewCommandObservation | None,
    export: ExportCommandObservation | None,
) -> tuple[object, ...]:
    state_key = tuple(
        (
            state.command_id,
            state.visible,
            state.enabled,
            state.reason_code,
            state.checked,
        )
        for state in states
    )
    has_active_document = project is not None
    return (
        state_key,
        document_state.session_id,
        document_state.project_id,
        document_state.timeline_id,
        document_state.project_revision,
        document_state.path if has_active_document else None,
        document_state.source_kind if has_active_document else None,
        selection_target,
        _normalized_preview_mode(preview),
        False if preview is None else preview.requested_playing,
        None if export is None else export.active_job_id,
        None if export is None else export.retry_job_id,
        None if export is None else export.output_path,
    )


def _normalized_preview_mode(
    preview: PreviewCommandObservation | None,
) -> str:
    if preview is None or preview.playback_status is PlaybackStatus.CLOSED:
        return "closed"
    if preview.playback_status is PlaybackStatus.ERROR:
        return "error"
    if preview.playback_status is PlaybackStatus.ENDED:
        return "ended"
    return "ready"


def _validate_bool(value: object, field: str) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty")


def _validate_revision(value: object, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an integer")
    if value < 0:
        raise ValueError(f"{field} must be non-negative")


__all__ = [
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
]
