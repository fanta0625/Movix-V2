"""Private nested splitter layout for the current Workspace product tab."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Callable

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QEvent,
        QEasingCurve,
        QObject,
        QPropertyAnimation,
        QSize,
        Signal,
        QTimer,
        Qt,
    )
    from PySide6.QtGui import QAction, QIcon
    from PySide6.QtWidgets import (
        QApplication,
        QFrame,
        QGraphicsOpacityEffect,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QSlider,
        QStackedWidget,
        QSplitter,
        QSplitterHandle,
        QSizePolicy,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. "
            "Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app._ai_provider import AiProviderGateway

from ._workspace_layout_preferences import (
    _DEFAULT_MEDIA_RATIO,
    _SCHEMA_VERSION as _LAYOUT_PREFERENCE_VERSION,
    _WorkspaceLayoutPreferenceRecord,
    _workspace_layout_preferences_for_current_application,
)
from ._workspace_assistant import (
    _AssistantPresentation,
    _WorkspaceAssistantHost,
    _WorkspaceAssistantLauncher,
)
from ._workspace_icons import _WorkspaceIcon, workspace_icon
from ._timeline_keyframe_lane import _TimelineKeyframeLane
from ._timeline_quick_adapter import (
    _MAX_HORIZONTAL_SCALE,
    _MIN_HORIZONTAL_SCALE,
)
from ._workspace_library import _WorkspaceLibrary


class _WorkspaceSizeClass(Enum):
    WIDE = "wide"
    MEDIUM = "medium"
    COMPACT = "compact"


# Private alias kept for the timeline tool button construction below.
_TimelineToolIcon = _WorkspaceIcon


_WORKSPACE_HANDLE_HOVER_PROPERTY = "movixWorkspaceHover"
_WORKSPACE_HANDLE_PRESSED_PROPERTY = "movixWorkspacePressed"
_WORKSPACE_HANDLE_DRAGGING_PROPERTY = "movixWorkspaceDragging"
_ROOT_HANDLE_KIND = "root"
_ASSISTANT_HANDLE_KIND = "assistant"
_MEDIA_HANDLE_KIND = "media"
_UPPER_HANDLE_KIND = "upper"
_WORKSPACE_HANDLE_OBJECT_NAMES = {
    _ROOT_HANDLE_KIND: "movix-workspace-root-handle",
    _ASSISTANT_HANDLE_KIND: "movix-workspace-assistant-handle",
    _MEDIA_HANDLE_KIND: "movix-workspace-media-handle",
    _UPPER_HANDLE_KIND: "movix-workspace-upper-handle",
}


@dataclass(slots=True)
class _WorkspaceOpacityMotion:
    effect: QGraphicsOpacityEffect
    animation: QPropertyAnimation


@dataclass(frozen=True, slots=True)
class _WorkspaceTaskLayoutSpec:
    """One built-in task layout: panel proportions, never Project content."""
    layout_id: str
    media_ratio: float | None
    dock_ratio: float | None
    root_ratio: float | None


#: The built-in task layouts. ``edit`` means "the accepted defaults": every
#: ratio is ``None`` so the existing size-class policy applies untouched. The
#: others only rebalance the same Media / Program / Dock / Timeline panes.
_TASK_LAYOUT_SPECS: dict[str, _WorkspaceTaskLayoutSpec] = {
    "edit": _WorkspaceTaskLayoutSpec("edit", None, None, None),
    "color": _WorkspaceTaskLayoutSpec("color", 0.18, 0.38, 0.62),
    "audio": _WorkspaceTaskLayoutSpec("audio", 0.18, 0.32, 0.45),
    "delivery": _WorkspaceTaskLayoutSpec("delivery", 0.22, 0.35, 0.60),
}
_TASK_LAYOUT_IDS: tuple[str, ...] = tuple(_TASK_LAYOUT_SPECS)
_DEFAULT_TASK_LAYOUT = "edit"


class _WorkspaceLayout(QObject):
    """Own the current product tab's private nested splitter composition."""

    audio_mix_requested = Signal()
    transition_inspection_requested = Signal()
    captions_requested = Signal()
    library_tool_requested = Signal(str, str)
    # One explicit pointer activation of a Timeline edit tool. The shell
    # establishes the Timeline command context and then triggers the very same
    # QAction the Product menu and the shortcut use.
    timeline_edit_tool_requested = Signal(str)
    # Every Timeline toolbar entry reports the press that will activate it. The
    # shell finishes the focused field's own commit boundary and moves the
    # keyboard into the Timeline before the entry dispatches, so history,
    # viewport, edit and mode entries all follow one rule.
    timeline_tool_pressed = Signal(str)
    # The single-player monitor cell switched between Source and Program. The
    # shell uses it to release the Source admissions/decode work started from
    # the now hidden panel and to restore the Program play intent that Source
    # playback had interrupted.
    monitor_segment_changed = Signal(str)
    # One explicit rough-cut candidate intent pair. The layout only forwards the
    # panel's request; the composition root owns the transaction and the
    # isolated candidate preview.
    assistant_candidate_apply_requested = Signal(object)
    assistant_candidate_preview_requested = Signal(object)

    _UPPER_MINIMUM_HEIGHT = 220
    _TIMELINE_MINIMUM_HEIGHT = 300
    _MEDIA_MINIMUM_WIDTH = 196
    _SOURCE_MINIMUM_WIDTH = 320
    _PROGRAM_MINIMUM_WIDTH = 480
    _DOCK_MINIMUM_WIDTH = 360
    _DEFAULT_DOCK_WIDTH = 380
    _ASSISTANT_EMBED_MINIMUM_WIDTH = 240
    _ASSISTANT_EMBED_DEFAULT_WIDTH = 300
    _ASSISTANT_EMBED_MAXIMUM_WIDTH = 420
    _PANEL_TITLE_HEIGHT = 24
    _SPLITTER_HANDLE_WIDTH = 8
    _HANDLE_MOTION_DURATION_MS = 120
    _HANDLE_BASE_OPACITY = 0.72
    _HANDLE_ACTIVE_OPACITY = 1.0
    _DOCK_MOTION_DURATION_MS = 140
    _DOCK_CONTENT_START_OPACITY = 0.0
    _DOCK_CONTENT_BASE_OPACITY = 1.0
    _TIMELINE_TOOL_BUTTON_WIDTH = 28
    _TIMELINE_TOOL_BUTTON_HEIGHT = 28
    _TIMELINE_TOOLBAR_HEIGHT = 40
    _TIMELINE_TOOL_ICON_SIZE = 18
    _TIMELINE_TOOL_SEPARATOR_WIDTH = 1
    _TIMELINE_TOOL_SEPARATOR_HEIGHT = 16
    # Combined layout pane indices. The geometry engine reasons about one
    # (media, program, dock) tuple: media lives in the outer column splitter
    # together with its optional assistant column, while program/dock live in
    # the upper splitter. The assistant column is a presentation of its own, so
    # it is not a layout pane and has no ratio.
    _MEDIA_INDEX = 0
    _PROGRAM_INDEX = 1
    _DOCK_INDEX = 2
    _LAYOUT_PANE_COUNT = 3
    _ASSISTANT_PANE_INDEX = 0
    _MEDIA_PANE_INDEX = 1
    _MAIN_PANE_INDEX = 2
    _UPPER_PROGRAM_PANE_INDEX = 0
    _UPPER_DOCK_PANE_INDEX = 1
    _UPPER_SPLITTER_PANE_COUNT = 2

    def __init__(
        self,
        page: QWidget,
        *,
        media_panel: QWidget,
        program: QWidget,
        source: QWidget | None = None,
        timeline: QWidget,
        program_settings: QWidget,
        export: QWidget,
        export_action: QAction,
        timeline_undo_action: QAction,
        timeline_redo_action: QAction,
        timeline_split_action: QAction,
        timeline_delete_action: QAction,
        timeline_clipboard_actions: dict[str, QAction],
        timeline_zoom_out_action: QAction,
        timeline_zoom_in_action: QAction,
        timeline_fit_sequence_action: QAction,
        timeline_fit_selection_action: QAction,
        assistant_ai_gateway: AiProviderGateway,
        assistant_speech_backend: object = None,
    ) -> None:
        super().__init__(page)
        self._page = page
        self._media_panel = media_panel
        self._program = program
        self._source_panel = source
        self._source_container: QWidget | None = None
        self._program_container: QWidget | None = None
        self._monitors_holder: QWidget | None = None
        self._monitor_segmented_control: QWidget | None = None
        self._source_segment_btn: QToolButton | None = None
        self._program_segment_btn: QToolButton | None = None
        self.source_title: QLabel | None = None
        self.program_title: QLabel | None = None
        self._active_monitor_segment = "program"
        self._active_rail_section = "media"
        self._rail_buttons: dict[str, QToolButton] = {}
        self._monitors_side_by_side = False
        self._timeline = timeline
        self._program_settings = program_settings
        self._export = export
        self._preferences = (
            _workspace_layout_preferences_for_current_application()
        )
        preference = self._preferences.read()
        self._root_preference_ratio = (
            None if preference is None else preference.root_ratio
        )
        self._root_user_ratio: float | None = None
        self._root_ratio = None if preference is None else preference.root_ratio
        self._root_last_visible_ratio = (
            None
            if preference is None
            else preference.root_last_visible_ratio
        )
        self._dock_ratio = None if preference is None else preference.dock_ratio
        self._last_visible_dock_ratio = (
            None
            if preference is None
            else preference.dock_last_visible_ratio
        )
        self._manual_dock_collapsed = (
            False if preference is None else preference.dock_manual_collapsed
        )
        self._media_ratio = (
            None if preference is None else preference.media_ratio
        )
        self._task_layout = (
            _DEFAULT_TASK_LAYOUT
            if preference is None or preference.task_layout not in _TASK_LAYOUT_SPECS
            else preference.task_layout
        )
        self._size_class: _WorkspaceSizeClass | None = None
        self._last_visible_dock_width = self._DEFAULT_DOCK_WIDTH
        self._dock_was_collapsed_for_export = False
        self._export_open_size_class: _WorkspaceSizeClass | None = None
        self._export_last_visible_ratio: float | None = None
        self._export_last_visible_width: int | None = None
        self._export_dock_ratio: float | None = None
        # Assistant presentation is session-only: neither the mode nor the
        # embedded width is persisted, and the panel draft never leaves it.
        self._assistant_requested = _AssistantPresentation.HIDDEN
        self._assistant_presented = _AssistantPresentation.HIDDEN
        self._assistant_embed_width = self._ASSISTANT_EMBED_DEFAULT_WIDTH
        self._assistant_layout_sync = False
        self._assistant_drag_start_width = 0
        self._setting_sizes = 0
        self._splitter_drag_active = False
        self._splitter_drag_handle: QObject | None = None
        self._splitter_drag_moved = False
        self._splitter_drag_start_position: float | None = None
        self._splitter_drag_delta = 0.0
        self._splitter_drag_start_sizes: tuple[int, ...] | None = None
        self._splitter_cancel_pending_release = False
        self._splitter_application_filter_installed = False
        self._handle_motion: dict[
            QSplitterHandle, _WorkspaceOpacityMotion
        ] = {}
        self._dock_motion: dict[QWidget, _WorkspaceOpacityMotion] = {}
        self._page_has_been_shown = False
        self._last_layout_geometry: tuple[int, int, int] | None = None
        # The Timeline adapter contains an intermediate native container and a
        # QQuickView surface. Both can be created after the adapter itself.
        self._assistant_timeline_surfaces: set[QObject] = set()
        self._assistant_launcher_destroyed = False
        self._layout_refresh_timer = QTimer(self)
        self._layout_refresh_timer.setSingleShot(True)
        self._layout_refresh_timer.timeout.connect(
            self._apply_current_size_class
        )

        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal, page)
        self.workspace_splitter.setObjectName(
            "movix-workspace-column-splitter"
        )
        self.workspace_splitter.setHandleWidth(self._SPLITTER_HANDLE_WIDTH)
        self.workspace_splitter.setChildrenCollapsible(False)

        self.root_splitter = QSplitter(
            Qt.Orientation.Vertical,
            self.workspace_splitter,
        )
        self.root_splitter.setObjectName("movix-workspace-root-splitter")
        self.root_splitter.setChildrenCollapsible(False)

        self.upper_splitter = QSplitter(
            Qt.Orientation.Horizontal,
            self.root_splitter,
        )
        self.upper_splitter.setObjectName("movix-workspace-upper-splitter")
        # Keep the collapsed dock separator reachable for a real drag.
        self.upper_splitter.setHandleWidth(self._SPLITTER_HANDLE_WIDTH)
        self.upper_splitter.setChildrenCollapsible(True)
        self.upper_splitter.setMinimumHeight(self._UPPER_MINIMUM_HEIGHT)

        # The assistant column is the leftmost workspace column and spans the
        # whole editing height, left of the asset/library lane. It stays hidden
        # whenever the assistant is collapsed or floating.
        self.assistant = _WorkspaceAssistantHost(
            page, assistant_ai_gateway, speech_backend=assistant_speech_backend
        )
        self.assistant.setVisible(False)
        self.assistant.sidebar_requested.connect(
            self._on_assistant_sidebar_requested
        )
        self.assistant.window_requested.connect(
            self._on_assistant_window_requested
        )
        self.assistant.collapse_requested.connect(
            self._on_assistant_collapse_requested
        )
        panel = self.assistant.panel
        panel.candidate_apply_requested.connect(
            self.assistant_candidate_apply_requested.emit
        )
        panel.candidate_preview_requested.connect(
            self.assistant_candidate_preview_requested.emit
        )

        self.media_reserved_shell = QWidget(self.workspace_splitter)
        self.media_reserved_shell.setObjectName(
            "movix-media-reserved-shell"
        )
        self.media_reserved_shell.setMinimumWidth(
            self._MEDIA_MINIMUM_WIDTH
        )
        self.media_reserved_shell.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.media_title = self._make_panel_title(
            self.tr("Media"),
            "movix-media-reserved-title",
            self.media_reserved_shell,
        )
        self.media_body = media_panel
        self.media_body.setObjectName("movix-media-reserved-body")
        self.media_body.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        media_layout = QGridLayout(self.media_reserved_shell)
        media_layout.setContentsMargins(0, 0, 0, 0)
        media_layout.setSpacing(0)
        self.library = _WorkspaceLibrary(media_panel, self.media_reserved_shell)
        self.workspace_rail = self.library.rail
        self._rail_buttons = self.library.buttons
        self.library.section_changed.connect(self._on_library_section_changed)
        self.library.tool_requested.connect(self.library_tool_requested.emit)
        self.media_title.hide()
        media_layout.addWidget(self.library, 0, 0)
        media_layout.setColumnStretch(0, 1)
        media_layout.setRowStretch(0, 1)

        self.secondary_dock = QWidget(self.upper_splitter)
        self.secondary_dock.setObjectName("movix-secondary-tool-dock")
        # QSplitter may collapse this pane completely, but an expanded
        # properties page must not squeeze its labels and input controls.
        self.secondary_dock.setMinimumWidth(self._DOCK_MINIMUM_WIDTH)
        self.secondary_dock.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Expanding,
        )
        self.dock_title = self._make_panel_title(
            self.tr("Properties"),
            "movix-secondary-tool-title",
            self.secondary_dock,
        )
        self.dock_title.setMinimumWidth(0)
        self.dock_title.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.export_return_button = QToolButton(self.secondary_dock)
        self.export_return_button.setObjectName("movix-export-back-button")
        self.export_return_button.setDefaultAction(export_action)
        self.export_return_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        self.export_return_button.setArrowType(Qt.ArrowType.LeftArrow)
        self.export_return_button.setAutoRaise(True)
        self.export_return_button.setFixedSize(24, 24)
        self.export_return_button.setToolTip(
            self.tr("Back to Properties")
        )
        self.export_return_button.setStatusTip(
            self.tr("Back to Properties")
        )
        self.export_return_button.setAccessibleName(
            self.tr("Back to Properties")
        )
        self.export_return_button.setVisible(False)
        self.panel_stack = QStackedWidget(self.secondary_dock)
        self.panel_stack.setObjectName("movix-secondary-tool-stack")
        self.panel_stack.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Expanding,
        )
        self.panel_stack.addWidget(program_settings)
        self.panel_stack.addWidget(export)
        self.panel_stack.setCurrentWidget(program_settings)
        self._configure_dock_motion(program_settings)
        self._configure_dock_motion(export)
        dock_layout = QGridLayout(self.secondary_dock)
        dock_layout.setContentsMargins(0, 0, 0, 0)
        dock_layout.setHorizontalSpacing(4)
        dock_layout.setVerticalSpacing(0)
        dock_layout.addWidget(self.dock_title, 0, 0)
        dock_layout.addWidget(
            self.export_return_button,
            0,
            1,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        dock_layout.addWidget(self.panel_stack, 1, 0, 1, 2)
        dock_layout.setColumnStretch(0, 1)

        program.setObjectName("movix-program-monitor")
        program.setMinimumWidth(self._PROGRAM_MINIMUM_WIDTH)
        monitor_minimum_height = (
            self._UPPER_MINIMUM_HEIGHT - self._PANEL_TITLE_HEIGHT
        )
        program.setMinimumHeight(monitor_minimum_height)
        self.program_panel = QWidget(self.upper_splitter)
        self.program_panel.setObjectName("movix-program-panel")
        self.program_panel.setMinimumWidth(self._PROGRAM_MINIMUM_WIDTH)

        if self._source_panel is not None:
            self._source_panel.setObjectName("movix-source-monitor")
            self._source_panel.setMinimumHeight(monitor_minimum_height)

            # Segmented switch bar for narrow viewport
            self._monitor_segmented_control = QWidget(self.program_panel)
            self._monitor_segmented_control.setObjectName(
                "movix-monitor-segmented-control"
            )
            self._monitor_segmented_control.setFixedHeight(
                self._PANEL_TITLE_HEIGHT
            )
            seg_layout = QHBoxLayout(self._monitor_segmented_control)
            seg_layout.setContentsMargins(4, 0, 4, 0)
            seg_layout.setSpacing(4)

            self._source_segment_btn = QToolButton(
                self._monitor_segmented_control
            )
            self._source_segment_btn.setObjectName(
                "movix-monitor-segment-source"
            )
            self._source_segment_btn.setText(self.tr("Source Monitor"))
            self._source_segment_btn.setCheckable(True)
            self._source_segment_btn.setAutoExclusive(True)
            self._source_segment_btn.clicked.connect(
                self._on_source_segment_clicked
            )
            seg_layout.addWidget(self._source_segment_btn)

            self._program_segment_btn = QToolButton(
                self._monitor_segmented_control
            )
            self._program_segment_btn.setObjectName(
                "movix-monitor-segment-program"
            )
            self._program_segment_btn.setText(self.tr("Program Monitor"))
            self._program_segment_btn.setCheckable(True)
            self._program_segment_btn.setAutoExclusive(True)
            self._program_segment_btn.setChecked(True)
            self._program_segment_btn.clicked.connect(
                self._on_program_segment_clicked
            )
            seg_layout.addWidget(self._program_segment_btn)
            seg_layout.addStretch(1)

            # Monitors container
            self._monitors_holder = QWidget(self.program_panel)
            self._monitors_holder.setObjectName("movix-monitors-holder")
            monitors_layout = QHBoxLayout(self._monitors_holder)
            monitors_layout.setContentsMargins(0, 0, 0, 0)
            monitors_layout.setSpacing(0)

            # Source container
            self._source_container = QWidget(self._monitors_holder)
            self._source_container.setObjectName("movix-source-container")
            self._source_container.setMinimumWidth(self._SOURCE_MINIMUM_WIDTH)
            self.source_title = self._make_panel_title(
                self.tr("Source Monitor"),
                "movix-source-monitor-title",
                self._source_container,
            )
            src_layout = QVBoxLayout(self._source_container)
            src_layout.setContentsMargins(0, 0, 0, 0)
            src_layout.setSpacing(0)
            src_layout.addWidget(self.source_title)
            src_layout.addWidget(self._source_panel, 1)
            monitors_layout.addWidget(self._source_container, 1)

            # Program container
            self._program_container = QWidget(self._monitors_holder)
            self._program_container.setObjectName("movix-program-container")
            self.program_title = self._make_panel_title(
                self.tr("Program Monitor"),
                "movix-program-monitor-title",
                self._program_container,
            )
            prg_layout = QVBoxLayout(self._program_container)
            prg_layout.setContentsMargins(0, 0, 0, 0)
            prg_layout.setSpacing(0)
            prg_layout.addWidget(self.program_title)
            prg_layout.addWidget(program, 1)
            monitors_layout.addWidget(self._program_container, 1)

            program_layout = QVBoxLayout(self.program_panel)
            program_layout.setContentsMargins(0, 0, 0, 0)
            program_layout.setSpacing(0)
            program_layout.addWidget(self._monitor_segmented_control)
            program_layout.addWidget(self._monitors_holder, 1)
        else:
            self.program_title = self._make_panel_title(
                self.tr("Program Monitor"),
                "movix-program-monitor-title",
                self.program_panel,
            )
            program_layout = QVBoxLayout(self.program_panel)
            program_layout.setContentsMargins(0, 0, 0, 0)
            program_layout.setSpacing(0)
            program_layout.addWidget(self.program_title)
            program_layout.addWidget(program, 1)

        timeline.setObjectName("movix-timeline")
        timeline.setMinimumHeight(self._TIMELINE_MINIMUM_HEIGHT)
        self.timeline_panel = QWidget(self.root_splitter)
        self.timeline_panel.setObjectName("movix-timeline-panel")
        self.timeline_title = self._make_panel_title(
            self.tr("Timeline"),
            "movix-timeline-title",
            self.timeline_panel,
        )
        self.timeline_tools = QWidget(self.timeline_panel)
        self.timeline_title.setFixedHeight(self._TIMELINE_TOOLBAR_HEIGHT)
        self.timeline_tools.setObjectName("movix-timeline-tools")
        timeline_tools_layout = QHBoxLayout(self.timeline_tools)
        timeline_tools_layout.setContentsMargins(0, 0, 10, 0)
        timeline_tools_layout.setSpacing(4)
        self.timeline_tool_buttons = (
            self._make_timeline_tool_button(
                "undo",
                timeline_undo_action,
                "timeline-undo-button",
                _TimelineToolIcon.UNDO,
            ),
            self._make_timeline_tool_button(
                "redo",
                timeline_redo_action,
                "timeline-redo-button",
                _TimelineToolIcon.REDO,
            ),
            self._make_timeline_tool_button(
                "zoom_out",
                timeline_zoom_out_action,
                "timeline-zoom-out-button",
                _TimelineToolIcon.ZOOM_OUT,
            ),
            self._make_timeline_tool_button(
                "zoom_in",
                timeline_zoom_in_action,
                "timeline-zoom-in-button",
                _TimelineToolIcon.ZOOM_IN,
            ),
            self._make_timeline_tool_button(
                "fit_sequence",
                timeline_fit_sequence_action,
                "timeline-fit-sequence-button",
                _TimelineToolIcon.FIT_SEQUENCE,
            ),
            self._make_timeline_tool_button(
                "fit_selection",
                timeline_fit_selection_action,
                "timeline-fit-selection-button",
                _TimelineToolIcon.FIT_SELECTION,
            ),
        )
        self.timeline_tool_button_keys = dict(
            zip(
                (
                    "undo",
                    "redo",
                    "zoom_out",
                    "zoom_in",
                    "fit_sequence",
                    "fit_selection",
                ),
                self.timeline_tool_buttons,
                strict=True,
            )
        )
        self.timeline_edit_tool_buttons = {
            "split": self._make_timeline_edit_tool_button(
                "split",
                timeline_split_action,
                "timeline-split-button",
                _TimelineToolIcon.SPLIT,
            ),
            "delete": self._make_timeline_edit_tool_button(
                "delete",
                timeline_delete_action,
                "timeline-delete-button",
                _TimelineToolIcon.REMOVE,
            ),
        }
        self.timeline_snap_button = self._make_timeline_snap_button(timeline)
        for key, icon in (
            ("copy", _TimelineToolIcon.COPY),
            ("paste", _TimelineToolIcon.PASTE),
            ("duplicate", _TimelineToolIcon.DUPLICATE),
        ):
            self.timeline_edit_tool_buttons[key] = (
                self._make_timeline_edit_tool_button(
                    key, timeline_clipboard_actions[key],
                    f"timeline-{key}-button", icon,
                )
            )
        self.timeline_blade_button = self._make_timeline_blade_button(timeline)
        self.timeline_zoom_slider = QSlider(
            Qt.Orientation.Horizontal, self.timeline_tools,
        )
        self.timeline_zoom_slider.setObjectName("timeline-zoom-slider")
        self.timeline_zoom_slider.setRange(
            round(_MIN_HORIZONTAL_SCALE * 100),
            round(_MAX_HORIZONTAL_SCALE * 100),
        )
        self.timeline_zoom_slider.setValue(100)
        self.timeline_zoom_slider.setFixedWidth(90)
        self.timeline_zoom_slider.setAccessibleName(self.tr("Timeline zoom"))
        self.timeline_zoom_slider.valueChanged.connect(
            lambda value: self._change_timeline_zoom(timeline, value)
        )
        timeline.render_envelope_changed.connect(self._project_timeline_zoom)
        # Histories, then the explicit one-shot edit entries, then the viewport
        # entries, then the two session-only mode toggles. The viewport button
        # tuple keeps its historical order so existing projections stay valid.
        self._timeline_tool_groups = (
            self.timeline_tool_buttons[0:2],
            (
                self.timeline_edit_tool_buttons["split"],
                self.timeline_edit_tool_buttons["delete"],
                self.timeline_edit_tool_buttons["copy"],
                self.timeline_edit_tool_buttons["paste"],
                self.timeline_edit_tool_buttons["duplicate"],
            ),
            (
                self.timeline_tool_buttons[2],
                self.timeline_zoom_slider,
                *self.timeline_tool_buttons[3:6],
            ),
            (self.timeline_snap_button, self.timeline_blade_button),
        )
        for group_index, group in enumerate(self._timeline_tool_groups):
            if group_index > 0:
                timeline_tools_layout.addWidget(
                    self._make_timeline_tool_separator()
                )
            for button in group:
                timeline_tools_layout.addWidget(button)
        timeline_tools_layout.activate()
        self.timeline_tools.setFixedSize(
            timeline_tools_layout.sizeHint().width(),
            self._TIMELINE_TOOLBAR_HEIGHT,
        )
        timeline_layout = QGridLayout(self.timeline_panel)
        timeline_layout.setContentsMargins(0, 0, 0, 0)
        timeline_layout.setSpacing(0)
        timeline_layout.addWidget(self.timeline_title, 0, 0)
        timeline_layout.addWidget(self.timeline_tools, 0, 1)
        self.timeline_keyframe_lane = _TimelineKeyframeLane(
            self.timeline_panel
        )
        timeline_layout.addWidget(self.timeline_keyframe_lane, 2, 0, 1, 2)
        timeline_layout.addWidget(timeline, 1, 0, 1, 2)
        timeline_layout.setColumnStretch(0, 1)

        self.upper_splitter.addWidget(self.program_panel)
        self.upper_splitter.addWidget(self.secondary_dock)
        self.root_splitter.addWidget(self.upper_splitter)
        self.root_splitter.addWidget(self.timeline_panel)
        self.workspace_splitter.addWidget(self.assistant)
        self.workspace_splitter.addWidget(self.media_reserved_shell)
        self.workspace_splitter.addWidget(self.root_splitter)

        self.root_splitter.setCollapsible(0, False)
        self.root_splitter.setCollapsible(1, False)
        self.workspace_splitter.setCollapsible(
            self._ASSISTANT_PANE_INDEX,
            True,
        )
        self.workspace_splitter.setCollapsible(self._MEDIA_PANE_INDEX, False)
        self.workspace_splitter.setCollapsible(2, False)
        self.upper_splitter.setCollapsible(
            self._UPPER_PROGRAM_PANE_INDEX,
            False,
        )
        self.upper_splitter.setCollapsible(self._UPPER_DOCK_PANE_INDEX, True)
        root_handle = self.root_splitter.handle(1)
        assistant_handle = self.workspace_splitter.handle(
            self._MEDIA_PANE_INDEX
        )
        media_handle = self.workspace_splitter.handle(self._MAIN_PANE_INDEX)
        dock_handle = self.upper_splitter.handle(1)
        self._configure_splitter_handle(root_handle, _ROOT_HANDLE_KIND)
        self._configure_splitter_handle(
            assistant_handle,
            _ASSISTANT_HANDLE_KIND,
        )
        self._configure_splitter_handle(
            media_handle,
            _MEDIA_HANDLE_KIND,
        )
        self._configure_splitter_handle(dock_handle, _UPPER_HANDLE_KIND)
        self.root_splitter.setMinimumHeight(
            self._UPPER_MINIMUM_HEIGHT
            + self._TIMELINE_MINIMUM_HEIGHT
            + self.root_splitter.handleWidth()
        )
        self.root_splitter.setStretchFactor(0, 1)
        self.root_splitter.setStretchFactor(1, 1)
        self.workspace_splitter.setStretchFactor(
            self._ASSISTANT_PANE_INDEX,
            0,
        )
        self.workspace_splitter.setStretchFactor(self._MEDIA_PANE_INDEX, 0)
        self.workspace_splitter.setStretchFactor(self._MAIN_PANE_INDEX, 1)
        self.upper_splitter.setStretchFactor(
            self._UPPER_PROGRAM_PANE_INDEX,
            1,
        )
        self.upper_splitter.setStretchFactor(self._UPPER_DOCK_PANE_INDEX, 0)

        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        page_layout.addWidget(self.workspace_splitter)
        # The one assistant entry floats over the editing area itself. It is a
        # plain child of the page: no overlay widget is inserted between the
        # pointer and the editor. It is a native child window because the
        # Timeline renderer is one too, and only native `raise_()` ordering can
        # keep the entry above that surface.
        self.assistant_launcher = _WorkspaceAssistantLauncher(page)
        self.assistant_launcher.destroyed.connect(
            lambda: setattr(self, "_assistant_launcher_destroyed", True)
        )
        self.assistant_launcher.set_excluded_widget(self.assistant)
        # The Timeline is an embedded native QQuick surface. Keep it as a hard
        # forbidden rectangle while leaving the full-height Media column
        # available for the convenient lower-left placement.
        self.assistant_launcher.set_restricted_widget(timeline)
        self.assistant_launcher.clicked.connect(self.open_assistant)
        self.assistant_launcher.raise_above_editing()
        page.installEventFilter(self)
        self.root_splitter.handle(1).installEventFilter(self)
        self.workspace_splitter.handle(1).installEventFilter(self)
        self.workspace_splitter.handle(2).installEventFilter(self)
        self.program_panel.installEventFilter(self)
        self.upper_splitter.handle(1).installEventFilter(self)
        # A rebuilt Timeline surface creates a new native child window, which
        # would otherwise be placed above the entry again.
        timeline.installEventFilter(self)
        self._watch_assistant_timeline_surfaces()
        QTimer.singleShot(0, self._keep_assistant_launcher_on_top)
        self.root_splitter.splitterMoved.connect(self._remember_root_ratio)
        self.upper_splitter.splitterMoved.connect(self._remember_dock_width)
        self.workspace_splitter.splitterMoved.connect(
            self._remember_assistant_width
        )
        self.upper_splitter.splitterMoved.connect(
            self._on_upper_splitter_moved
        )
        self._schedule_layout_refresh()

    def _project_timeline_zoom(self, envelope: object) -> None:
        scale = envelope.viewport.horizontal_scale
        slider = self.timeline_zoom_slider
        slider.blockSignals(True)
        try:
            slider.setValue(round(scale * 100))
        finally:
            slider.blockSignals(False)
        slider.setToolTip(
            self.tr("Timeline zoom: {scale}%").format(
                scale=round(scale * 100),
            )
        )

    def _change_timeline_zoom(self, timeline: QWidget, value: int) -> None:
        timeline._focus_input()
        timeline._propose_horizontal_scale(Fraction(value, 100))
        envelope = timeline._accepted_render_envelope
        if envelope is not None:
            self._project_timeline_zoom(envelope)

    def _make_timeline_tool_separator(self) -> QFrame:
        separator = QFrame(self.timeline_tools)
        separator.setObjectName("timeline-tool-separator")
        separator.setFrameShape(QFrame.Shape.NoFrame)
        separator.setFixedSize(
            self._TIMELINE_TOOL_SEPARATOR_WIDTH,
            self._TIMELINE_TOOL_SEPARATOR_HEIGHT,
        )
        separator.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return separator

    def _make_timeline_tool_button(
        self,
        key: str,
        action: QAction,
        object_name: str,
        icon_kind: _TimelineToolIcon,
    ) -> QToolButton:
        button = QToolButton(self.timeline_tools)
        button.setObjectName(object_name)
        icon = self._make_timeline_tool_icon(icon_kind)
        action.setIcon(icon)
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setAutoRaise(True)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setFixedSize(
            self._TIMELINE_TOOL_BUTTON_WIDTH,
            self._TIMELINE_TOOL_BUTTON_HEIGHT,
        )
        button.setIconSize(
            QSize(
                self._TIMELINE_TOOL_ICON_SIZE,
                self._TIMELINE_TOOL_ICON_SIZE,
            )
        )
        label = action.text().replace("&", "").replace("…", "")
        button.setToolTip(label)
        button.setStatusTip(label)
        button.setAccessibleName(label)
        # The default action still fires on release; the press is the point at
        # which the shell transfers command ownership to the Timeline, so the
        # dispatch sees fresh state.
        button.pressed.connect(
            lambda _pressed=False, name=key: self.timeline_tool_pressed.emit(name)
        )
        return button

    def _make_timeline_edit_tool_button(
        self,
        key: str,
        action: QAction,
        object_name: str,
        icon_kind: _TimelineToolIcon,
    ) -> QToolButton:
        """Build one direct Timeline edit entry for the current selection.

        Unlike the viewport/history entries this button never mirrors the
        action's own enabled state: activating it first moves the command
        context into the Timeline (the same context the shortcut and the Product
        menu need), so only the target-side reasons may disable it. The shell
        projects that state; this factory owns presentation only.
        """

        button = QToolButton(self.timeline_tools)
        button.setObjectName(object_name)
        button.setIcon(self._make_timeline_tool_icon(icon_kind))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setAutoRaise(True)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setFixedSize(
            self._TIMELINE_TOOL_BUTTON_WIDTH,
            self._TIMELINE_TOOL_BUTTON_HEIGHT,
        )
        button.setIconSize(
            QSize(
                self._TIMELINE_TOOL_ICON_SIZE,
                self._TIMELINE_TOOL_ICON_SIZE,
            )
        )
        label = action.text().replace("&", "").replace("…", "")
        button.setToolTip(label)
        button.setStatusTip(label)
        button.setAccessibleName(label)
        # The shell projects the real state from fresh tab facts; until then the
        # entry must not look usable.
        button.setEnabled(False)
        button.pressed.connect(
            lambda _pressed=False, name=key: self.timeline_tool_pressed.emit(name)
        )
        button.clicked.connect(
            lambda _checked=False: self.timeline_edit_tool_requested.emit(key)
        )
        return button

    def _make_timeline_snap_button(self, timeline: QWidget) -> QToolButton:
        button = QToolButton(self.timeline_tools)
        button.setObjectName("timeline-snap-button")
        button.setIcon(self._make_timeline_tool_icon(_TimelineToolIcon.SNAP))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setAutoRaise(True)
        button.setCheckable(True)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setFixedSize(
            self._TIMELINE_TOOL_BUTTON_WIDTH,
            self._TIMELINE_TOOL_BUTTON_HEIGHT,
        )
        button.setIconSize(
            QSize(
                self._TIMELINE_TOOL_ICON_SIZE,
                self._TIMELINE_TOOL_ICON_SIZE,
            )
        )
        label = QCoreApplication.translate("timeline_leaf", "Snap")
        button.setToolTip(label)
        button.setStatusTip(label)
        button.setAccessibleName(label)
        button.toggled.connect(timeline.set_snap_enabled)
        timeline.snap_enabled_changed.connect(button.setChecked)
        button.setChecked(timeline.snap_enabled)
        button.pressed.connect(
            lambda _pressed=False: self.timeline_tool_pressed.emit("snap")
        )
        return button

    def _make_timeline_blade_button(self, timeline: QWidget) -> QToolButton:
        button = QToolButton(self.timeline_tools)
        button.setObjectName("timeline-blade-button")
        button.setIcon(self._make_timeline_tool_icon(_TimelineToolIcon.BLADE))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setAutoRaise(True)
        button.setCheckable(True)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setFixedSize(
            self._TIMELINE_TOOL_BUTTON_WIDTH,
            self._TIMELINE_TOOL_BUTTON_HEIGHT,
        )
        button.setIconSize(
            QSize(
                self._TIMELINE_TOOL_ICON_SIZE,
                self._TIMELINE_TOOL_ICON_SIZE,
            )
        )
        label = QCoreApplication.translate("timeline_leaf", "Blade")
        button.setToolTip(label)
        button.setStatusTip(label)
        button.setAccessibleName(label)
        button.toggled.connect(timeline.set_blade_enabled)
        timeline.blade_enabled_changed.connect(button.setChecked)
        button.setChecked(timeline.blade_enabled)
        button.pressed.connect(
            lambda _pressed=False: self.timeline_tool_pressed.emit("blade")
        )
        return button

    def _make_timeline_tool_icon(
        self,
        icon_kind: _TimelineToolIcon,
    ) -> QIcon:
        return workspace_icon(
            icon_kind,
            self._page.palette(),
            icon_size=self._TIMELINE_TOOL_ICON_SIZE,
        )

    def _make_panel_title(
        self,
        text: str,
        object_name: str,
        parent: QWidget,
    ) -> QLabel:
        title = QLabel(text, parent)
        title.setObjectName(object_name)
        title.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title.setFixedHeight(self._PANEL_TITLE_HEIGHT)
        title.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        return title

    def _set_active_rail_section(self, section: str) -> None:
        if section not in self._rail_buttons:
            return
        self._active_rail_section = section
        button = self._rail_buttons.get(section)
        if button is not None:
            button.setChecked(True)
            self.library.select_section(section)

    def _on_library_section_changed(self, section: str) -> None:
        self._active_rail_section = section
        # Switching discovery categories is presentation-only. A card asks
        # the shell to reveal the existing parameter/admission editor.

    def active_rail_section(self) -> str:
        """Return the last rail section the user selected (presentation only)."""

        return self._active_rail_section

    def _configure_splitter_handle(
        self,
        handle: QSplitterHandle,
        kind: str,
    ) -> None:
        handle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        handle.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        handle.setObjectName(_WORKSPACE_HANDLE_OBJECT_NAMES[kind])
        handle.setProperty(_WORKSPACE_HANDLE_HOVER_PROPERTY, "false")
        handle.setProperty(_WORKSPACE_HANDLE_PRESSED_PROPERTY, "false")
        handle.setProperty(_WORKSPACE_HANDLE_DRAGGING_PROPERTY, "false")
        self._configure_handle_motion(handle)

    def _configure_handle_motion(self, handle: QSplitterHandle) -> None:
        effect = QGraphicsOpacityEffect(handle)
        effect.setOpacity(self._HANDLE_BASE_OPACITY)
        handle.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(self._handle_motion_duration())
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._handle_motion[handle] = _WorkspaceOpacityMotion(
            effect=effect,
            animation=animation,
        )

    def _configure_dock_motion(self, panel: QWidget) -> None:
        effect = QGraphicsOpacityEffect(panel)
        effect.setOpacity(self._DOCK_CONTENT_BASE_OPACITY)
        panel.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(self._dock_motion_duration())
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._dock_motion[panel] = _WorkspaceOpacityMotion(
            effect=effect,
            animation=animation,
        )

    def _handle_motion_target(self, handle: QSplitterHandle) -> float:
        if not handle.isEnabled():
            return self._HANDLE_BASE_OPACITY
        is_hovered = (
            handle.property(_WORKSPACE_HANDLE_HOVER_PROPERTY) == "true"
        )
        is_active = is_hovered or handle.property(
            _WORKSPACE_HANDLE_PRESSED_PROPERTY
        ) == "true" or handle.property(
            _WORKSPACE_HANDLE_DRAGGING_PROPERTY
        ) == "true"
        return (
            self._HANDLE_ACTIVE_OPACITY
            if is_active
            else self._HANDLE_BASE_OPACITY
        )

    @classmethod
    def _handle_motion_duration(cls) -> int:
        try:
            enabled = QApplication.isEffectEnabled(
                Qt.UIEffect.UI_General
            )
        except (RuntimeError, TypeError):
            enabled = False
        return cls._HANDLE_MOTION_DURATION_MS if enabled else 0

    @classmethod
    def _dock_motion_duration(cls) -> int:
        try:
            enabled = QApplication.isEffectEnabled(
                Qt.UIEffect.UI_General
            )
        except (RuntimeError, TypeError):
            enabled = False
        return cls._DOCK_MOTION_DURATION_MS if enabled else 0

    def _update_handle_motion(
        self,
        handle: QSplitterHandle,
        *,
        animate: bool = True,
    ) -> None:
        motion = self._handle_motion.get(handle)
        if motion is None:
            return
        target = self._handle_motion_target(handle)
        animation = motion.animation
        animation.stop()
        duration = self._handle_motion_duration()
        animation.setDuration(duration)
        active_modal = getattr(
            QApplication,
            "activeModalWidget",
            lambda: None,
        )()
        if (
            not animate
            or self._splitter_drag_active
            or not handle.isEnabled()
            or active_modal is not None
        ):
            motion.effect.setOpacity(target)
            return
        current = motion.effect.opacity()
        if abs(current - target) < 1e-6:
            motion.effect.setOpacity(target)
            return
        animation.setStartValue(current)
        animation.setEndValue(target)
        if duration == 0:
            motion.effect.setOpacity(target)
            return
        animation.start()

    def _stop_and_reset_handle_motion(self) -> None:
        self._cancel_splitter_drag()
        for handle in tuple(self._handle_motion):
            try:
                self._update_handle_motion(handle, animate=False)
            except RuntimeError:
                continue
        self._stop_and_reset_dock_motion()

    def _clear_splitter_drag_state(self) -> None:
        handle = self._splitter_drag_handle
        self._splitter_drag_active = False
        self._splitter_drag_handle = None
        self._splitter_drag_moved = False
        self._splitter_drag_start_position = None
        self._splitter_drag_delta = 0.0
        self._splitter_drag_start_sizes = None
        if isinstance(handle, QSplitterHandle):
            self._set_handle_visual_property(
                handle,
                _WORKSPACE_HANDLE_PRESSED_PROPERTY,
                False,
            )
            self._set_handle_visual_property(
                handle,
                _WORKSPACE_HANDLE_DRAGGING_PROPERTY,
                False,
            )

    def _install_splitter_application_filter(self) -> None:
        if self._splitter_application_filter_installed:
            return
        application = QCoreApplication.instance()
        if application is None:
            return
        application.installEventFilter(self)
        self._splitter_application_filter_installed = True

    def _remove_splitter_application_filter(self) -> None:
        if not self._splitter_application_filter_installed:
            return
        application = QCoreApplication.instance()
        if application is not None:
            application.removeEventFilter(self)
        self._splitter_application_filter_installed = False

    def _cancel_splitter_drag(self, *, restore: bool = True) -> None:
        if not self._splitter_drag_active:
            return
        handle = self._splitter_drag_handle
        start_sizes = self._splitter_drag_start_sizes
        if restore and handle is not None and start_sizes is not None:
            try:
                if handle is self.root_splitter.handle(1):
                    self._set_splitter_sizes(
                        self.root_splitter,
                        list(start_sizes),
                    )
                elif (
                    handle is self.workspace_splitter.handle(1)
                    or handle is self.workspace_splitter.handle(2)
                    or handle is self.upper_splitter.handle(1)
                ):
                    if handle is self.workspace_splitter.handle(1):
                        self._assistant_embed_width = (
                            self._assistant_drag_start_width
                        )
                    self._set_layout_sizes(list(start_sizes))
            except RuntimeError:
                pass
        if isinstance(handle, QSplitterHandle):
            self._splitter_cancel_pending_release = True
        self._clear_splitter_drag_state()
        if isinstance(handle, QSplitterHandle):
            try:
                self._update_handle_motion(handle, animate=False)
            except RuntimeError:
                pass

    def _stop_and_reset_dock_motion(self) -> None:
        for motion in tuple(self._dock_motion.values()):
            try:
                motion.animation.stop()
                motion.animation.setDuration(self._dock_motion_duration())
                motion.effect.setOpacity(self._DOCK_CONTENT_BASE_OPACITY)
            except RuntimeError:
                continue

    def _start_dock_motion(self, panel: QWidget) -> None:
        motion = self._dock_motion.get(panel)
        if motion is None:
            return
        animation = motion.animation
        animation.stop()
        duration = self._dock_motion_duration()
        animation.setDuration(duration)
        motion.effect.setOpacity(self._DOCK_CONTENT_START_OPACITY)
        if duration == 0:
            motion.effect.setOpacity(self._DOCK_CONTENT_BASE_OPACITY)
            return
        animation.setStartValue(self._DOCK_CONTENT_START_OPACITY)
        animation.setEndValue(self._DOCK_CONTENT_BASE_OPACITY)
        animation.start()

    @property
    def is_dock_collapsed(self) -> bool:
        sizes = self._layout_sizes()
        return (
            len(sizes) == self._LAYOUT_PANE_COUNT
            and sizes[self._DOCK_INDEX] <= 1
        )

    def set_export_visible(self, visible: bool) -> None:
        """Project the shared Dock as the Export page and keep one layout.

        Export still needs the Dock at its accepted minimum width. The assistant
        has no Export-specific mode: it stays where the user put it, and only
        the shared presentation rule decides whether the sidebar still fits.
        """

        self._cancel_splitter_drag()
        self._stop_and_reset_handle_motion()
        self._apply_current_size_class()
        if visible:
            self.export_return_button.setVisible(True)
            if self.panel_stack.currentWidget() is not self._export:
                self._dock_was_collapsed_for_export = self.is_dock_collapsed
                self._export_open_size_class = self._size_class
                self._export_last_visible_ratio = self._last_visible_dock_ratio
                self._export_last_visible_width = self._last_visible_dock_width
                self._export_dock_ratio = self._dock_ratio
                self.panel_stack.setCurrentWidget(self._export)
                self.dock_title.setText(self.tr("Export"))
                self._expand_dock(temporary=True)
                self._sync_assistant_presentation()
                self._start_dock_motion(self._export)
            else:
                self._expand_dock(temporary=True)
                self._sync_assistant_presentation()
            self._refresh_monitor_layout()
            return

        was_export_visible = self.panel_stack.currentWidget() is self._export
        self.export_return_button.setVisible(False)
        self.panel_stack.setCurrentWidget(self._program_settings)
        self.dock_title.setText(self.tr("Properties"))
        if not was_export_visible:
            self._dock_was_collapsed_for_export = False
            self._export_open_size_class = None
            self._sync_assistant_presentation()
            self._refresh_monitor_layout()
            return

        self._restore_export_geometry()
        self._dock_was_collapsed_for_export = False
        self._export_open_size_class = None
        self._export_last_visible_ratio = None
        self._export_last_visible_width = None
        self._export_dock_ratio = None
        self._sync_assistant_presentation()
        self._start_dock_motion(self._program_settings)
        self._refresh_monitor_layout()

    def current_task_layout(self) -> str:
        """Return the built-in task layout identity this workspace projects."""

        return self._task_layout

    def apply_task_layout(self, layout_id: str) -> bool:
        """Apply one built-in task layout to the existing panes.

        Only panel proportions change: Media / Program / Dock / Timeline keep
        their owners, the window keeps its Project, history, dirty state,
        selection, playhead and tasks, and nothing is added to Project JSON.
        """

        if layout_id not in _TASK_LAYOUT_SPECS:
            return False
        spec = _TASK_LAYOUT_SPECS[layout_id]
        self._cancel_splitter_drag()
        self._stop_and_reset_handle_motion()
        self._stop_and_reset_dock_motion()
        self._task_layout = spec.layout_id
        self._root_user_ratio = spec.root_ratio
        self._root_preference_ratio = spec.root_ratio
        self._root_ratio = spec.root_ratio
        self._dock_ratio = spec.dock_ratio
        self._last_visible_dock_ratio = spec.dock_ratio
        self._media_ratio = spec.media_ratio
        self._manual_dock_collapsed = False
        # Re-run the size-class projection so a hidden or already-sized pane
        # receives the new proportions on its next real layout pass too.
        self._size_class = None
        self._apply_current_size_class()
        self._persist_preferences()
        return True

    def collapse_dock(self) -> None:
        self._manual_dock_collapsed = True
        self._collapse_dock()
        self._persist_preferences()

    def expand_dock(self) -> None:
        self._manual_dock_collapsed = False
        self._expand_dock(temporary=False)
        self._persist_preferences()

    def assistant_presentation(self) -> str:
        """Return the presentation the user asked for.

        This is the request, never the result. Use ``assistant_presented()`` for
        the presentation the panel is really projected in.
        """

        return self._assistant_requested.value

    def assistant_presented(self) -> str:
        """Return the presentation the panel is actually projected in."""

        return self._assistant_presented.value

    def assistant_launcher_widget(self) -> QWidget:
        """Return the one floating assistant entry this tab owns."""

        return self.assistant_launcher

    def shutdown_assistant(self) -> None:
        """Retire the assistant and its conversation with this tab."""

        self.assistant.shutdown()

    def assistant_panel(self) -> QWidget:
        """Return the one assistant panel instance this tab owns."""

        return self.assistant.panel

    def bind_assistant_asset_context(
        self,
        *,
        project: Callable[[], object],
        selected_asset_ids: Callable[[], tuple[str, ...]],
    ) -> None:
        """Bind this tab's read-only Asset context sources to the assistant.

        The composition root supplies the tab's own Project and the Media Panel
        selection owner; the assistant never infers an authorization from
        Timeline clips, the playhead or the viewport.
        """

        self.assistant.panel.bind_asset_context_source(
            project=project,
            selected_asset_ids=selected_asset_ids,
        )

    def refresh_assistant_asset_context(
        self, project: object | None = None
    ) -> None:
        """Re-render the assistant's scope counts and data summary."""

        self.assistant.panel.refresh_asset_context(project)

    def bind_assistant_frame_observer(self, observer: object) -> None:
        """Bind this tab's media representative-frame port to the assistant.

        The media owner keeps owning decode; the assistant only subscribes to
        exact frozen frames after the user confirms the pre-send review.
        """

        self.assistant.panel.bind_frame_observer(observer)

    def refresh_assistant_analysis(self, project: object | None = None) -> None:
        """Re-check whether the assistant's analysis still matches the media."""

        self.assistant.panel.refresh_analysis(project)

    def invalidate_assistant_analysis(self, code: object) -> None:
        """Mark the assistant's analysis inapplicable and re-render it."""

        self.assistant.panel.invalidate_analysis(code)

    def bind_assistant_candidate(
        self,
        *,
        snapshot: Callable[[], object],
        edit_context: Callable[[], object] | None = None,
        undo_available: Callable[[], bool] | None = None,
    ) -> None:
        """Bind this tab's candidate target and interaction sources.

        The resolver decides tab/Project/Sequence/revision identity and whether
        a cut is allowed; ``edit_context`` supplies the accepted selection and
        playhead a Chat edit message is resolved against; ``undo_available``
        only reports whether one Undo could still revert the last history
        entry. The assistant panel never mints or guesses any of those facts.
        """

        self.assistant.panel.bind_candidate_source(
            snapshot=snapshot,
            edit_context=edit_context,
            undo_available=undo_available,
        )

    def refresh_assistant_candidate(self, project: object | None = None) -> None:
        """Re-check the assistant's candidate against the current Project."""

        self.assistant.panel.refresh_candidate(project)

    def set_assistant_candidate_preview(self, active: bool) -> None:
        """Mirror the Program Monitor's candidate-review state in the panel."""

        self.assistant.panel.set_candidate_preview_state(active)

    def invalidate_assistant_candidate(self, code: object) -> None:
        """Mark the assistant's candidate inapplicable and re-render it."""

        self.assistant.panel.invalidate_candidate(code)

    def begin_assistant_candidate_apply(self, candidate_id: str) -> object | None:
        """Reserve the one Apply of a candidate, or return the refusal code."""

        return self.assistant.panel.begin_candidate_apply(candidate_id)

    def authorize_assistant_candidate_apply(self, plan: object) -> bool:
        """Prove at the commit boundary that this Apply still owns its task.

        The composition root calls this after the Apply's last
        event-processing window and before its one editing transaction, so a
        Stop, a close, a replaced task, a changed destination or a stale target
        delivered in that window cannot be followed by a write.
        """

        return self.assistant.panel.authorize_task_apply(plan)

    def mark_assistant_candidate_applied(self, candidate_id: str) -> None:
        self.assistant.panel.mark_candidate_applied(candidate_id)

    def begin_assistant_chat_apply(self, candidate_id: str) -> None:
        """Re-enter the automatic Apply window of one admitted Chat edit."""

        self.assistant.panel.begin_chat_apply_window(candidate_id)

    def end_assistant_chat_apply(self) -> None:
        """Leave the re-entered automatic Apply window of one Chat edit."""

        self.assistant.panel.end_chat_apply_window()

    def mark_assistant_candidate_apply_failed(self, code: object) -> None:
        self.assistant.panel.mark_candidate_apply_failed(code)

    def assistant_sidebar_space(self) -> tuple[int, int]:
        """Return ``(available, required)`` logical width for the sidebar.

        Both numbers come from the same place the projection uses, so a caller
        can explain a fallback instead of silently keeping the floating window.
        """

        return (
            self.workspace_splitter.width(),
            self._assistant_sidebar_required_width(),
        )

    def open_assistant(self) -> None:
        """Open or activate the assistant from its floating entry.

        The first activation presents the floating window next to the entry. A
        later activation only raises that same window (or focuses the sidebar
        draft), so the entry can never create a second assistant.
        """

        if self._assistant_requested is _AssistantPresentation.HIDDEN:
            self._request_assistant(_AssistantPresentation.WINDOW)
            return
        if self.assistant.presented() is _AssistantPresentation.WINDOW:
            self.assistant.present_window(self.assistant_launcher)
            return
        self.assistant.panel.draft.setFocus(Qt.FocusReason.OtherFocusReason)

    def show_assistant_in_sidebar(self) -> None:
        self._request_assistant(_AssistantPresentation.SIDEBAR)

    def show_assistant_in_window(self) -> None:
        self._request_assistant(_AssistantPresentation.WINDOW)

    def collapse_assistant(self) -> None:
        self._request_assistant(_AssistantPresentation.HIDDEN)

    def _on_assistant_sidebar_requested(self) -> None:
        self.show_assistant_in_sidebar()

    def _on_assistant_window_requested(self) -> None:
        self.show_assistant_in_window()

    def _on_assistant_collapse_requested(self) -> None:
        self.collapse_assistant()

    def _request_assistant(self, presentation: _AssistantPresentation) -> None:
        self._assistant_requested = presentation
        self._sync_assistant_presentation()

    def _sync_assistant_presentation(self) -> None:
        """Project the requested presentation, falling back to the window.

        The sidebar needs real room for the assistant minimum plus the accepted
        Media/Program/Dock minimums. When the current workspace cannot give it
        without squeezing those controls, the same panel is presented in the
        floating window and the fallback is stated in the panel itself instead
        of leaving the click without a visible answer.
        """

        if self._assistant_layout_sync:
            return
        requested = self._assistant_requested
        if requested is _AssistantPresentation.SIDEBAR:
            self._expand_workspace_for_assistant()
        target = (
            self._embed_assistant_sizes()
            if requested is _AssistantPresentation.SIDEBAR
            else None
        )
        if requested is _AssistantPresentation.SIDEBAR:
            desired = (
                _AssistantPresentation.SIDEBAR
                if target is not None
                else _AssistantPresentation.WINDOW
            )
        else:
            desired = requested
        embedded = desired is _AssistantPresentation.SIDEBAR
        if (
            desired is self._assistant_presented
            and self.assistant.is_embedded() is embedded
        ):
            self._apply_assistant_notice(desired)
            return
        self._assistant_layout_sync = True
        try:
            if desired is _AssistantPresentation.HIDDEN:
                self.assistant.hide_assistant()
            elif desired is _AssistantPresentation.SIDEBAR:
                assert target is not None
                assistant_width, media, program, dock = target
                self.assistant.present_sidebar()
                self._assistant_embed_width = assistant_width
                self._set_layout_sizes([media, program, dock])
            else:
                was_embedded = self.assistant.is_embedded()
                self.assistant.present_window(self.assistant_launcher)
                if was_embedded:
                    self._set_layout_sizes(list(self._layout_sizes()))
            self._assistant_presented = desired
        finally:
            self._assistant_layout_sync = False
        self.assistant_launcher.sync_position()
        self._apply_assistant_notice(desired)

    def _apply_assistant_notice(
        self,
        presented: _AssistantPresentation,
    ) -> None:
        """Keep the one inline notice in sync with the real presentation."""

        panel = self.assistant.panel
        # Sidebar activation first tries to widen the Workspace. If the OS
        # cannot provide more room, the panel remains in the floating window
        # without interrupting the user's composition with an inline warning.
        panel.clear_notice()

    def _expand_workspace_for_assistant(self) -> bool:
        """Grow the top-level Workspace enough for the requested sidebar."""

        required = self._assistant_sidebar_required_width()
        available = self.workspace_splitter.width()
        if available >= required:
            return True
        window = self._page.window()
        if window is None or window.isMaximized() or window.isFullScreen():
            return False
        screen = window.screen()
        if screen is None:
            return False
        geometry = screen.availableGeometry()
        frame = window.frameGeometry()
        maximum_width = max(0, geometry.right() - frame.left() + 1)
        deficit = required - available
        target_width = min(window.width() + deficit + 4, maximum_width)
        if target_width <= window.width():
            return False
        window.resize(target_width, window.height())
        self._last_layout_geometry = None
        self._apply_current_size_class()
        return self.workspace_splitter.width() >= required

    def _keep_assistant_launcher_on_top(self) -> None:
        """Keep the one entry above the editing surfaces of this tab.

        Called after a layout projection, a tab activation and any change to the
        Timeline surface. The entry re-clamps itself and re-raises its native
        window, so nothing below it can cover it or take its pointer.
        """

        if self._assistant_launcher_destroyed:
            return
        self.assistant_launcher.raise_above_editing()

    def _watch_assistant_timeline_surfaces(self) -> None:
        """Watch native containers below Timeline and re-raise after creation."""

        surfaces: list[QObject] = [self._timeline]
        surfaces.extend(self._timeline.findChildren(QWidget))
        for surface in tuple(surfaces):
            if surface not in self._assistant_timeline_surfaces:
                self._assistant_timeline_surfaces.add(surface)
                surface.destroyed.connect(
                    lambda _obj=None, item=surface: (
                        self._assistant_timeline_surfaces.discard(item)
                    )
                )
                surface.installEventFilter(self)
            window_handle = getattr(surface, "windowHandle", lambda: None)()
            if (
                window_handle is not None
                and window_handle not in self._assistant_timeline_surfaces
            ):
                self._assistant_timeline_surfaces.add(window_handle)
                window_handle.destroyed.connect(
                    lambda _obj=None, item=window_handle: (
                        self._assistant_timeline_surfaces.discard(item)
                    )
                )
                window_handle.installEventFilter(self)
        QTimer.singleShot(0, self._keep_assistant_launcher_on_top)

    def _assistant_sidebar_required_width(self) -> int:
        """Return the logical width the embedded sidebar column needs."""

        sizes = self._layout_sizes()
        dock = sizes[self._DOCK_INDEX] if sizes else 0
        dock_minimum = self._DOCK_MINIMUM_WIDTH if dock > 0 else 0
        return (
            self._ASSISTANT_EMBED_MINIMUM_WIDTH
            + self._MEDIA_MINIMUM_WIDTH
            + self._PROGRAM_MINIMUM_WIDTH
            + dock_minimum
            + 2 * self.workspace_splitter.handleWidth()
            + self._upper_handle_width()
        )

    def _embed_assistant_sizes(self) -> tuple[int, int, int, int] | None:
        """Return (assistant, media, program, dock) that keeps every minimum."""

        width = self.workspace_splitter.width()
        if width <= 0:
            return None
        sizes = self._layout_sizes()
        if len(sizes) != self._LAYOUT_PANE_COUNT:
            return None
        if width < self._assistant_sidebar_required_width():
            return None
        media, program, dock = sizes
        available = (
            width
            - 2 * self.workspace_splitter.handleWidth()
            - self._upper_handle_width()
        )
        dock_minimum = self._DOCK_MINIMUM_WIDTH if dock > 0 else 0
        maximum = (
            available
            - self._MEDIA_MINIMUM_WIDTH
            - self._PROGRAM_MINIMUM_WIDTH
            - dock_minimum
        )
        if maximum < self._ASSISTANT_EMBED_MINIMUM_WIDTH:
            return None
        assistant_width = min(
            max(
                self._assistant_embed_width,
                self._ASSISTANT_EMBED_MINIMUM_WIDTH,
            ),
            self._ASSISTANT_EMBED_MAXIMUM_WIDTH,
            maximum,
        )
        upper_available = available - assistant_width
        maximum_media = (
            upper_available - self._PROGRAM_MINIMUM_WIDTH - dock_minimum
        )
        media_width = min(max(media, self._MEDIA_MINIMUM_WIDTH), maximum_media)
        if media_width < self._MEDIA_MINIMUM_WIDTH:
            return None
        dock_width = 0
        if dock > 0:
            dock_width = min(
                max(dock, self._DOCK_MINIMUM_WIDTH),
                upper_available - media_width - self._PROGRAM_MINIMUM_WIDTH,
            )
            if dock_width < self._DOCK_MINIMUM_WIDTH:
                return None
        return (
            assistant_width,
            media_width,
            upper_available - media_width - dock_width,
            dock_width,
        )

    def _apply_current_size_class(self) -> None:
        page_width = self._page.width()
        root_height = self.root_splitter.height()
        if page_width <= 0 or root_height <= 0:
            return
        size_class = self._size_class_for_width(page_width)
        self._apply_rail_layout_state(size_class)
        # The assistant sidebar is a presentation, not a size class: it is
        # re-evaluated first so the pane projection below already works with
        # the room it really has.
        self._sync_assistant_presentation()
        geometry = (
            self.workspace_splitter.width(),
            self.root_splitter.height(),
            self.workspace_splitter.height(),
        )
        if size_class is self._size_class:
            if geometry == self._last_layout_geometry:
                return
            self._set_root_default(size_class)
            if self.panel_stack.currentWidget() is self._export:
                self._expand_dock(temporary=True)
            else:
                self._apply_same_class_layout_state(size_class)
            self._sync_assistant_presentation()
            self._refresh_monitor_layout()
            self._last_layout_geometry = geometry
            self._keep_assistant_launcher_on_top()
            return
        self._size_class = size_class
        self._set_root_default(size_class)
        self._apply_dock_layout_state()
        if self.panel_stack.currentWidget() is self._export:
            self._expand_dock(temporary=True)
        self._sync_assistant_presentation()
        self._refresh_monitor_layout()
        self._last_layout_geometry = geometry
        self._keep_assistant_launcher_on_top()

    @property
    def source_panel(self) -> QWidget | None:
        return self._source_panel

    def show_source_monitor(self) -> None:
        changed = self._active_monitor_segment != "source"
        self._active_monitor_segment = "source"
        self._set_active_rail_section("source")
        self._refresh_monitor_layout()
        if changed:
            self.monitor_segment_changed.emit("source")

    def show_program_monitor(self) -> None:
        changed = self._active_monitor_segment != "program"
        self._active_monitor_segment = "program"
        self._set_active_rail_section("program")
        self._refresh_monitor_layout()
        if changed:
            self.monitor_segment_changed.emit("program")

    def active_monitor_segment(self) -> str:
        if self._monitors_side_by_side:
            return "both"
        return self._active_monitor_segment

    def _on_source_segment_clicked(self) -> None:
        self.show_source_monitor()

    def _on_program_segment_clicked(self) -> None:
        self.show_program_monitor()

    def _side_by_side_monitors_width(self) -> int:
        """Return the Program pane width both monitor cells need in one row.

        The two cells share the row with equal stretch, so the Program cell
        keeps its hard ``_PROGRAM_MINIMUM_WIDTH`` and the Source cell yields
        down to its own accepted ``_SOURCE_MINIMUM_WIDTH``.
        """

        return self._PROGRAM_MINIMUM_WIDTH + self._SOURCE_MINIMUM_WIDTH

    def _monitors_fit_side_by_side(self) -> bool:
        # One central player, with an explicit Source / Program switch.
        return False

    def _apply_rail_layout_state(
        self,
        size_class: _WorkspaceSizeClass,
    ) -> None:
        """Keep the rail labels readable and the Media lane usable when narrow."""

        # The horizontal library navigation scrolls when the pane is narrow;
        # labels remain visible at every supported window width.
        self.library.navigation.ensureWidgetVisible(
            self._rail_buttons.get(self._active_rail_section,
                                   self._rail_buttons["media"])
        )

    def _refresh_monitor_layout(self) -> None:
        """Project the monitor composition for the real Program pane width.

        Source and Program only share one row while each keeps its own
        minimum width; otherwise the accepted segmented switch is used so a
        monitor is never laid out wider than its cell or clipped by the
        adjacent Secondary Dock.
        """

        if self._source_panel is None:
            return
        self._monitors_side_by_side = self._monitors_fit_side_by_side()
        if self._monitors_side_by_side:
            if self._monitor_segmented_control is not None:
                self._monitor_segmented_control.hide()
            if self._source_container is not None:
                self._source_container.show()
            if self._program_container is not None:
                self._program_container.show()
            self._set_monitor_titles_visible(True)
            return
        if self._monitor_segmented_control is not None:
            self._monitor_segmented_control.show()
        self._update_narrow_monitor_visibility()

    def _set_monitor_titles_visible(self, visible: bool) -> None:
        for title in (self.source_title, self.program_title):
            if title is not None:
                title.setVisible(visible)

    def _refresh_monitor_minimum_height(self) -> None:
        """Reserve the current monitor's real rows before resizing Timeline."""
        minimum = max(
            self._UPPER_MINIMUM_HEIGHT,
            self.program_panel.layout().minimumSize().height(),
        )
        self.program_panel.setMinimumHeight(minimum)
        self.upper_splitter.setMinimumHeight(minimum)
        timeline_minimum = max(
            self._TIMELINE_MINIMUM_HEIGHT,
            self.timeline_panel.layout().minimumSize().height(),
        )
        self.timeline_panel.setMinimumHeight(timeline_minimum)
        self.root_splitter.setMinimumHeight(
            minimum + timeline_minimum
            + self.root_splitter.handleWidth()
        )

    def _on_upper_splitter_moved(self, _position: int, _index: int) -> None:
        """Re-project the monitor composition after any pane resize."""

        self._set_layout_sizes(list(self._layout_sizes()))
        self._refresh_monitor_layout()

    def _update_narrow_monitor_visibility(self) -> None:
        if self._source_panel is None:
            return
        is_source = self._active_monitor_segment == "source"
        self._set_monitor_titles_visible(False)
        if self._source_container is not None:
            self._source_container.setVisible(is_source)
        if self._program_container is not None:
            self._program_container.setVisible(not is_source)
        if self._source_segment_btn is not None:
            self._source_segment_btn.setChecked(is_source)
        if self._program_segment_btn is not None:
            self._program_segment_btn.setChecked(not is_source)

    def _apply_same_class_layout_state(
        self,
        size_class: _WorkspaceSizeClass,
    ) -> None:
        self._apply_dock_layout_state()

    def _apply_dock_layout_state(self) -> None:
        if self._manual_dock_collapsed:
            self._collapse_dock()
        else:
            self._expand_dock(temporary=True)

    def _set_root_default(self, size_class: _WorkspaceSizeClass) -> None:
        ratios = {
            _WorkspaceSizeClass.WIDE: 0.56,
            _WorkspaceSizeClass.MEDIUM: 0.55,
            _WorkspaceSizeClass.COMPACT: 0.48,
        }
        available = (
            self.root_splitter.height() - self.root_splitter.handleWidth()
        )
        available = max(
            available,
            self._UPPER_MINIMUM_HEIGHT + self._TIMELINE_MINIMUM_HEIGHT,
        )
        ratio = self._root_user_ratio or self._root_preference_ratio
        if not self._ratio_fits(
            available,
            ratio,
            self._UPPER_MINIMUM_HEIGHT,
            self._TIMELINE_MINIMUM_HEIGHT,
        ):
            ratio = ratios[size_class]
        upper = round(available * ratio)
        upper = max(
            self._UPPER_MINIMUM_HEIGHT,
            min(upper, available - self._TIMELINE_MINIMUM_HEIGHT),
        )
        self._set_splitter_sizes(
            self.root_splitter,
            [upper, available - upper],
        )
        sizes = self.root_splitter.sizes()
        if len(sizes) == 2 and sum(sizes) > 0:
            actual_ratio = sizes[0] / sum(sizes)
            self._root_ratio = actual_ratio
            self._root_last_visible_ratio = actual_ratio

    def _assistant_column_width(self) -> int:
        """Return the assistant sidebar width the workspace must reserve."""

        if not self.assistant.is_embedded():
            return 0
        return self._assistant_embed_width

    def _workspace_handle_count(self) -> int:
        return 2 if self.assistant.is_embedded() else 1

    def _available_upper_width(self) -> int:
        """Return the combined width of the Media/Program/Dock panes."""

        return max(
            0,
            self.workspace_splitter.width()
            - self._workspace_handle_count()
            * self.workspace_splitter.handleWidth()
            - self._upper_handle_width()
            - self._assistant_column_width(),
        )

    def _upper_handle_width(self) -> int:
        return self.upper_splitter.handle(1).sizeHint().width()

    def _layout_sizes(self) -> tuple[int, ...]:
        """Return the combined (media, program, dock) pane sizes."""

        workspace = self.workspace_splitter.sizes()
        upper = self.upper_splitter.sizes()
        if (
            len(workspace) != 3
            or len(upper) != self._UPPER_SPLITTER_PANE_COUNT
        ):
            return ()
        return (workspace[self._MEDIA_PANE_INDEX], upper[0], upper[1])

    def _set_layout_sizes(self, sizes: list[int]) -> None:
        """Apply one (media, program, dock) tuple to both splitters."""

        if len(sizes) != self._LAYOUT_PANE_COUNT:
            return
        media, _program, dock = sizes
        self.secondary_dock.setMinimumWidth(
            self._DOCK_MINIMUM_WIDTH if dock > 0 else 0
        )
        assistant_width = self._assistant_column_width()
        program = self._available_upper_width() - media - dock
        main_width = max(
            0,
            self.workspace_splitter.width()
            - self._workspace_handle_count()
            * self.workspace_splitter.handleWidth()
            - assistant_width
            - media,
        )
        self._setting_sizes += 1
        try:
            self.workspace_splitter.setSizes(
                [assistant_width, media, main_width]
            )
            self.upper_splitter.setSizes([program, dock])
        finally:
            self._setting_sizes -= 1
        self._refresh_monitor_layout()
        # Every layout projection can move or resize the surfaces the entry
        # floats over; re-clamp and re-raise it above them.
        self.assistant_launcher.raise_above_editing()

    def _remember_dock_width(self, _position: int, _index: int) -> None:
        if (
            self._setting_sizes
            or self.panel_stack.currentWidget() is self._export
        ):
            return
        sizes = self._layout_sizes()
        total = sum(sizes)
        if (
            len(sizes) == self._LAYOUT_PANE_COUNT
            and total > 0
            and sizes[self._DOCK_INDEX] >= self._DOCK_MINIMUM_WIDTH
        ):
            self._last_visible_dock_width = sizes[self._DOCK_INDEX]
            self._dock_ratio = sizes[self._DOCK_INDEX] / total
            self._last_visible_dock_ratio = self._dock_ratio

    def _remember_assistant_width(self, _position: int, _index: int) -> None:
        """Remember a user-dragged assistant width for this session only."""

        if self._setting_sizes or not self.assistant.is_embedded():
            return
        width = self.assistant.width()
        if (
            self._ASSISTANT_EMBED_MINIMUM_WIDTH
            <= width
            <= self._ASSISTANT_EMBED_MAXIMUM_WIDTH
        ):
            self._assistant_embed_width = width

    def _remember_root_ratio(self, _position: int, _index: int) -> None:
        if self._setting_sizes:
            return
        sizes = self.root_splitter.sizes()
        total = sum(sizes)
        if (
            len(sizes) == 2
            and total > 0
            and sizes[0] >= self._UPPER_MINIMUM_HEIGHT
            and sizes[1] >= self._TIMELINE_MINIMUM_HEIGHT
        ):
            self._root_ratio = sizes[0] / total
            self._root_last_visible_ratio = self._root_ratio
            self._root_user_ratio = self._root_ratio

    def _media_width_for_panes(
        self,
        available: int,
        *,
        dock_width: int,
    ) -> int | None:
        """Project the saved Media ratio around the other pane constraints."""

        maximum = available - self._PROGRAM_MINIMUM_WIDTH - dock_width
        if maximum < self._MEDIA_MINIMUM_WIDTH:
            return None
        ratio = self._media_ratio or _DEFAULT_MEDIA_RATIO
        desired = round(available * ratio)
        return min(max(desired, self._MEDIA_MINIMUM_WIDTH), maximum)

    def _collapse_dock(self) -> None:
        available = self._available_upper_width()
        if available <= 0:
            return
        media_width = self._media_width_for_panes(
            available,
            dock_width=0,
        )
        if media_width is None:
            return
        program_width = available - media_width
        if program_width < self._PROGRAM_MINIMUM_WIDTH:
            return
        self._set_layout_sizes([media_width, program_width, 0])

    def _visible_dock_width(self, available: int, current_width: int) -> int:
        """Return the last known visible Dock width for this geometry."""

        if current_width >= self._DOCK_MINIMUM_WIDTH:
            return current_width
        ratio = self._last_visible_dock_ratio or self._dock_ratio
        if ratio is not None:
            return round(available * ratio)
        return self._last_visible_dock_width

    def _expand_dock(self, *, temporary: bool) -> None:
        sizes = self._expanded_dock_sizes()
        if sizes is None and self.assistant.is_embedded():
            # The embedded sidebar is exactly what makes the Dock unreachable.
            # The same panel returns to its floating window so the Inspector or
            # Export page can never be silently hidden behind a squeezed pane.
            self._float_assistant_for_dock()
            sizes = self._expanded_dock_sizes()
        if sizes is None:
            return
        self._set_layout_sizes(list(sizes))
        sizes = self._layout_sizes()
        total = sum(sizes)
        if (
            len(sizes) == self._LAYOUT_PANE_COUNT
            and total > 0
            and sizes[self._DOCK_INDEX] >= self._DOCK_MINIMUM_WIDTH
        ):
            actual_ratio = sizes[self._DOCK_INDEX] / total
            if not temporary:
                self._dock_ratio = actual_ratio
                self._last_visible_dock_ratio = actual_ratio
                self._last_visible_dock_width = sizes[self._DOCK_INDEX]

    def _float_assistant_for_dock(self) -> None:
        """Return the sidebar panel to its window to free the Dock's room.

        The requested presentation stays untouched, so the panel moves back
        into the sidebar as soon as the Dock is collapsed again or the window
        has room for both.
        """

        if not self.assistant.is_embedded():
            return
        self._assistant_layout_sync = True
        try:
            self.assistant.present_window(self.assistant_launcher)
            self._assistant_presented = _AssistantPresentation.WINDOW
            self._set_layout_sizes(list(self._layout_sizes()))
        finally:
            self._assistant_layout_sync = False
        self.assistant_launcher.sync_position()
        self._apply_assistant_notice(_AssistantPresentation.WINDOW)

    def _expanded_dock_sizes(self) -> tuple[int, int, int] | None:
        available = self._available_upper_width()
        media_width = self._media_width_for_panes(
            available,
            dock_width=self._DOCK_MINIMUM_WIDTH,
        )
        if media_width is None:
            return None
        maximum_dock_width = (
            available - media_width - self._PROGRAM_MINIMUM_WIDTH
        )
        if maximum_dock_width < self._DOCK_MINIMUM_WIDTH:
            return None
        ratio = (
            self._last_visible_dock_ratio
            or self._dock_ratio
            or self._default_dock_ratio()
        )
        if not self._ratio_fits_width(
            ratio,
            available,
            self._DOCK_MINIMUM_WIDTH,
            maximum_dock_width,
        ):
            ratio = self._default_dock_ratio()
        dock_width = round(available * ratio)
        dock_width = min(
            max(dock_width, self._DOCK_MINIMUM_WIDTH),
            maximum_dock_width,
        )
        media_width = self._media_width_for_panes(
            available,
            dock_width=dock_width,
        )
        if media_width is None:
            return None
        return (
            media_width,
            available - media_width - dock_width,
            dock_width,
        )

    def _default_dock_ratio(self) -> float:
        available = max(self._available_upper_width(), 1)
        return min(
            max(self._DEFAULT_DOCK_WIDTH / available, 0.05),
            0.8,
        )

    @staticmethod
    def _ratio_fits_width(
        ratio: float | None,
        available: int,
        minimum: int,
        maximum: int,
    ) -> bool:
        if ratio is None or maximum < minimum or available <= 0:
            return False
        width = available * ratio
        return minimum <= width <= maximum

    def _restore_export_geometry(self) -> None:
        if self._export_last_visible_ratio is not None:
            self._last_visible_dock_ratio = self._export_last_visible_ratio
        if self._export_last_visible_width is not None:
            self._last_visible_dock_width = self._export_last_visible_width
        if self._export_dock_ratio is not None:
            self._dock_ratio = self._export_dock_ratio
        if self._dock_was_collapsed_for_export:
            self._collapse_dock()
        else:
            self._expand_dock(temporary=True)

    def _persist_preferences(self) -> bool:
        if self.panel_stack.currentWidget() is self._export:
            return False
        if self._root_ratio is None:
            return False
        dock_ratio = self._dock_ratio or self._default_dock_ratio()
        dock_last_visible_ratio = (
            self._last_visible_dock_ratio or dock_ratio
        )
        record = _WorkspaceLayoutPreferenceRecord(
            version=_LAYOUT_PREFERENCE_VERSION,
            root_ratio=self._root_ratio,
            root_last_visible_ratio=(
                self._root_last_visible_ratio or self._root_ratio
            ),
            dock_ratio=dock_ratio,
            dock_manual_collapsed=self._manual_dock_collapsed,
            dock_last_visible_ratio=dock_last_visible_ratio,
            media_ratio=self._media_ratio or _DEFAULT_MEDIA_RATIO,
            task_layout=self._task_layout,
        )
        return self._preferences.write(record)

    def _finish_upper_splitter_drag(self, *, changed: bool) -> None:
        """Persist manual state derived from a completed Upper drag."""

        if not changed or self.panel_stack.currentWidget() is self._export:
            return
        sizes = self._layout_sizes()
        if len(sizes) != self._LAYOUT_PANE_COUNT:
            return
        dock_size = sizes[self._DOCK_INDEX]
        if dock_size <= 1:
            self._manual_dock_collapsed = True
            return
        if dock_size < self._DOCK_MINIMUM_WIDTH:
            return
        self._manual_dock_collapsed = False
        self._remember_dock_width(0, 1)

    def _finish_media_splitter_drag(self, *, changed: bool) -> bool:
        """Update Media ratio only after a changed, valid Media drag."""

        if not changed or self.panel_stack.currentWidget() is self._export:
            return False
        sizes = self._layout_sizes()
        total = sum(sizes)
        if (
            len(sizes) != self._LAYOUT_PANE_COUNT
            or total <= 0
            or sizes[self._MEDIA_INDEX] < self._MEDIA_MINIMUM_WIDTH
            or sizes[self._PROGRAM_INDEX] < self._PROGRAM_MINIMUM_WIDTH
        ):
            return False
        self._media_ratio = sizes[self._MEDIA_INDEX] / total
        return True

    @classmethod
    def _project_dock_width(cls, width: int, maximum: int) -> int:
        if maximum < cls._DOCK_MINIMUM_WIDTH:
            return 0
        if width < cls._DOCK_MINIMUM_WIDTH:
            midpoint = cls._DOCK_MINIMUM_WIDTH / 2
            return (
                0
                if width < midpoint
                else cls._DOCK_MINIMUM_WIDTH
            )
        return min(width, maximum)

    def _project_upper_drag_sizes(
        self,
        handle: QSplitterHandle,
    ) -> tuple[int, int, int] | None:
        start_sizes = self._splitter_drag_start_sizes
        if start_sizes is None or len(start_sizes) != self._LAYOUT_PANE_COUNT:
            return None
        available = self._available_upper_width()
        delta = round(self._splitter_drag_delta)
        if available <= 0:
            return None
        media_handle = self.workspace_splitter.handle(self._MAIN_PANE_INDEX)
        dock_handle = self.upper_splitter.handle(1)

        if handle is media_handle:
            desired_media_width = start_sizes[self._MEDIA_INDEX] + delta
            maximum_media_width = (
                available
                - self._PROGRAM_MINIMUM_WIDTH
                - start_sizes[self._DOCK_INDEX]
            )
            if maximum_media_width < self._MEDIA_MINIMUM_WIDTH:
                return None
            media_width = min(
                max(desired_media_width, self._MEDIA_MINIMUM_WIDTH),
                maximum_media_width,
            )
            program_width = (
                available
                - media_width
                - start_sizes[self._DOCK_INDEX]
            )
            if program_width < self._PROGRAM_MINIMUM_WIDTH:
                return None
            return (
                media_width,
                program_width,
                start_sizes[self._DOCK_INDEX],
            )

        if handle is dock_handle:
            dock_width = self._project_dock_width(
                start_sizes[self._DOCK_INDEX] - delta,
                available
                - start_sizes[self._MEDIA_INDEX]
                - self._PROGRAM_MINIMUM_WIDTH,
            )
            program_width = (
                available - start_sizes[self._MEDIA_INDEX] - dock_width
            )
            if program_width < self._PROGRAM_MINIMUM_WIDTH:
                return None
            return (
                start_sizes[self._MEDIA_INDEX],
                program_width,
                dock_width,
            )

        return None

    def _project_assistant_drag_width(self) -> int | None:
        """Return the assistant width one column-handle drag can reach."""

        width = self.workspace_splitter.width()
        start_sizes = self._splitter_drag_start_sizes
        if (
            width <= 0
            or start_sizes is None
            or len(start_sizes) != self._LAYOUT_PANE_COUNT
        ):
            return None
        media, _program, dock = start_sizes
        available = (
            width
            - 2 * self.workspace_splitter.handleWidth()
            - self._upper_handle_width()
        )
        dock_minimum = self._DOCK_MINIMUM_WIDTH if dock > 0 else 0
        maximum = (
            available
            - self._MEDIA_MINIMUM_WIDTH
            - self._PROGRAM_MINIMUM_WIDTH
            - dock_minimum
        )
        if maximum < self._ASSISTANT_EMBED_MINIMUM_WIDTH:
            return None
        desired = self._assistant_drag_start_width + round(
            self._splitter_drag_delta
        )
        return min(
            max(desired, self._ASSISTANT_EMBED_MINIMUM_WIDTH),
            self._ASSISTANT_EMBED_MAXIMUM_WIDTH,
            maximum,
        )

    def _apply_user_assistant_drag(self) -> None:
        width = self._project_assistant_drag_width()
        if width is None:
            return
        start_sizes = self._splitter_drag_start_sizes
        if start_sizes is None:
            return
        self._assistant_embed_width = width
        media, _program, dock = start_sizes
        self._set_layout_sizes([media, 0, dock])

    def _apply_user_upper_drag(self, handle: QSplitterHandle) -> None:
        projected = self._project_upper_drag_sizes(handle)
        if projected is None:
            return
        if tuple(self._layout_sizes()) != projected:
            self._set_layout_sizes(list(projected))

    def _project_root_drag_sizes(self) -> tuple[int, int] | None:
        start_sizes = self._splitter_drag_start_sizes
        if start_sizes is None or len(start_sizes) != 2:
            return None
        available = sum(start_sizes)
        upper_minimum = max(
            self._UPPER_MINIMUM_HEIGHT,
            self.root_splitter.widget(0).minimumHeight(),
            self.root_splitter.widget(0).minimumSizeHint().height(),
        )
        timeline_minimum = max(
            self._TIMELINE_MINIMUM_HEIGHT,
            self.root_splitter.widget(1).minimumHeight(),
            self.root_splitter.widget(1).minimumSizeHint().height(),
        )
        if available <= upper_minimum + timeline_minimum:
            return None
        upper = round(start_sizes[0] + self._splitter_drag_delta)
        upper = min(
            max(upper, upper_minimum),
            available - timeline_minimum,
        )
        return upper, available - upper

    def _apply_user_root_drag(self) -> None:
        projected = self._project_root_drag_sizes()
        if projected is None:
            return
        if tuple(self.root_splitter.sizes()) != projected:
            self._set_splitter_sizes(
                self.root_splitter,
                list(projected),
            )

    def _set_splitter_sizes(
        self,
        splitter: QSplitter,
        sizes: list[int],
    ) -> None:
        self._setting_sizes += 1
        try:
            splitter.setSizes(sizes)
        finally:
            self._setting_sizes -= 1
        if splitter is self.root_splitter:
            return
        self._refresh_monitor_layout()

    def _schedule_layout_refresh(self) -> None:
        if not self._splitter_drag_active:
            self._layout_refresh_timer.start(0)

    @staticmethod
    def _ratio_fits(
        available: int,
        ratio: float | None,
        first_minimum: int,
        second_minimum: int,
    ) -> bool:
        if ratio is None or available <= first_minimum + second_minimum:
            return False
        return (
            available * ratio >= first_minimum
            and available * (1.0 - ratio) >= second_minimum
        )

    @classmethod
    def _dock_ratio_fits(
        cls,
        available: int,
        ratio: float | None,
        program_minimum: int,
        dock_minimum: int,
    ) -> bool:
        if ratio is None:
            return False
        return cls._ratio_fits(
            available,
            1.0 - ratio,
            program_minimum,
            dock_minimum,
        )

    @staticmethod
    def _size_class_for_width(width: int) -> _WorkspaceSizeClass:
        if width >= 1_600:
            return _WorkspaceSizeClass.WIDE
        if width >= 1_152:
            return _WorkspaceSizeClass.MEDIUM
        return _WorkspaceSizeClass.COMPACT

    def _set_handle_visual_property(
        self,
        handle: QSplitterHandle,
        property_name: str,
        enabled: bool,
    ) -> None:
        handle.setProperty(property_name, "true" if enabled else "false")
        style = handle.style()
        style.unpolish(handle)
        style.polish(handle)
        handle.update()
        self._update_handle_motion(handle)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.program_panel
            and event.type() is QEvent.Type.LayoutRequest
        ):
            self._refresh_monitor_minimum_height()
        if event.type() in {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonRelease,
        } and not isinstance(watched, QWidget):
            # Let Qt route window events to widgets first. Swallowing a window
            # release bypasses Qt's implicit grab and enter/leave bookkeeping,
            # leaving the splitter's default cursor active outside its handle.
            return False
        root_handle = self.root_splitter.handle(1)
        assistant_handle = self.workspace_splitter.handle(
            self._MEDIA_PANE_INDEX
        )
        media_handle = self.workspace_splitter.handle(self._MAIN_PANE_INDEX)
        dock_handle = self.upper_splitter.handle(1)
        is_handle = (
            watched is root_handle
            or watched is assistant_handle
            or watched is media_handle
            or watched is dock_handle
        )
        if (
            is_handle
            and not watched.isEnabled()
            and watched is not self._splitter_drag_handle
        ):
            return False
        if self._splitter_cancel_pending_release:
            if event.type() is QEvent.Type.MouseMove:
                if not event.buttons() & Qt.MouseButton.LeftButton:
                    self._splitter_cancel_pending_release = False
                    self._remove_splitter_application_filter()
                    return False
                return True
            if (
                event.type() is QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._splitter_cancel_pending_release = False
                self._remove_splitter_application_filter()
                return True
            if (
                is_handle
                and event.type() is QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._splitter_cancel_pending_release = False
        if (
            watched in self._assistant_timeline_surfaces
            and event.type() in {
            QEvent.Type.ChildAdded,
            QEvent.Type.ChildRemoved,
            QEvent.Type.Show,
            }
        ):
            # The renderer's native child window is created, rebuilt or shown
            # here; a fresh native window would sit above the entry again.
            # Ordinary Timeline layout requests are deliberately ignored so a
            # pointer gesture over the Timeline never re-raises per frame.
            self._keep_assistant_launcher_on_top()
            self._watch_assistant_timeline_surfaces()
        if watched is self._page and event.type() is QEvent.Type.Hide:
            # A hidden tab keeps its assistant presentation and draft, but its
            # floating window must not stay on screen for another tab.
            self.assistant.hide_for_page()
        if watched is self._page and event.type() is QEvent.Type.Show:
            self.assistant.restore_for_page()
            self._keep_assistant_launcher_on_top()
            if not self._page_has_been_shown:
                self._page_has_been_shown = True
                self._last_layout_geometry = None
                self._apply_current_size_class()
        elif (
            self._splitter_drag_active
            and event.type() is QEvent.Type.ShortcutOverride
            and event.key() == Qt.Key.Key_Escape
        ):
            event.accept()
            return True
        elif (
            self._splitter_drag_active
            and event.type() is QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Escape
        ):
            self._cancel_splitter_drag()
            return True
        elif (
            self._splitter_drag_active
            and event.type()
            in {
                QEvent.Type.Close,
                QEvent.Type.Destroy,
                QEvent.Type.Hide,
                QEvent.Type.WindowDeactivate,
            }
            and (
                watched is self._page
                or is_handle
                or watched is self._page.window()
            )
        ):
            self._cancel_splitter_drag()
        elif (
            is_handle
            and event.type() is QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._cancel_splitter_drag()
            self._stop_and_reset_handle_motion()
            self._splitter_cancel_pending_release = False
            self._splitter_drag_active = True
            self._splitter_drag_handle = watched
            self._splitter_drag_moved = False
            self._splitter_drag_start_sizes = tuple(
                self.root_splitter.sizes()
                if watched is root_handle
                else self._layout_sizes()
            )
            self._assistant_drag_start_width = (
                self.assistant.width()
                if watched is assistant_handle
                else 0
            )
            position = event.globalPosition()
            self._splitter_drag_start_position = (
                float(position.y())
                if watched is root_handle
                else float(position.x())
            )
            self._splitter_drag_delta = 0.0
            self._set_handle_visual_property(
                watched,
                _WORKSPACE_HANDLE_PRESSED_PROPERTY,
                True,
            )
            self._layout_refresh_timer.stop()
            if isinstance(watched, QSplitterHandle):
                # Qt owns the implicit button grab and the handle cursor.
                self._install_splitter_application_filter()
            return True
        elif (
            self._splitter_drag_active
            and event.type() is QEvent.Type.MouseMove
        ):
            handle = self._splitter_drag_handle
            if not isinstance(handle, QSplitterHandle):
                self._cancel_splitter_drag()
                return True
            self._set_handle_visual_property(
                handle,
                _WORKSPACE_HANDLE_DRAGGING_PROPERTY,
                True,
            )
            self._splitter_drag_moved = True
            if self._splitter_drag_start_position is not None:
                position = event.globalPosition()
                current_position = (
                    float(position.y())
                    if handle is root_handle
                    else float(position.x())
                )
                self._splitter_drag_delta = (
                    current_position - self._splitter_drag_start_position
                )
            if handle is root_handle:
                self._apply_user_root_drag()
            elif handle is assistant_handle:
                self._apply_user_assistant_drag()
            else:
                self._apply_user_upper_drag(handle)
            return True
        elif (
            self._splitter_drag_active
            and event.type() is QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            handle = self._splitter_drag_handle
            if not isinstance(handle, QSplitterHandle):
                self._cancel_splitter_drag()
                return True
            if self._splitter_drag_start_position is not None:
                position = event.globalPosition()
                current_position = (
                    float(position.y())
                    if handle is root_handle
                    else float(position.x())
                )
                self._splitter_drag_delta = (
                    current_position - self._splitter_drag_start_position
                )
                if abs(self._splitter_drag_delta) > 0.0:
                    self._splitter_drag_moved = True
            was_user_drag = self._splitter_drag_moved
            start_sizes = self._splitter_drag_start_sizes
            if was_user_drag and handle is root_handle:
                self._apply_user_root_drag()
            elif was_user_drag and handle is assistant_handle:
                self._apply_user_assistant_drag()
            elif was_user_drag:
                self._apply_user_upper_drag(handle)
            current_sizes = tuple(
                self.root_splitter.sizes()
                if handle is root_handle
                else self._layout_sizes()
            )
            changed = (
                was_user_drag
                and start_sizes is not None
                and current_sizes != start_sizes
            )
            self._splitter_drag_active = False
            if was_user_drag and handle is dock_handle:
                self._finish_upper_splitter_drag(changed=changed)
            elif was_user_drag and handle is assistant_handle:
                self._remember_assistant_width(
                    0,
                    self._MEDIA_PANE_INDEX,
                )
            media_ratio_before = self._media_ratio
            media_drag_committed = False
            if was_user_drag and handle is media_handle:
                media_drag_committed = self._finish_media_splitter_drag(
                    changed=changed
                )
            if was_user_drag and handle is root_handle and changed:
                self._remember_root_ratio(0, 1)
            self._remove_splitter_application_filter()
            self._clear_splitter_drag_state()
            self._update_handle_motion(handle, animate=False)
            if was_user_drag and handle is not assistant_handle and changed:
                if handle is media_handle:
                    if media_drag_committed and not self._persist_preferences():
                        self._media_ratio = media_ratio_before
                else:
                    self._persist_preferences()
            return True
        elif watched is self._page and event.type() is QEvent.Type.Resize:
            self._cancel_splitter_drag()
            self._stop_and_reset_handle_motion()
            # Apply the settled column sizes synchronously: the page's first
            # real geometry must reach the Timeline before its first render,
            # otherwise the default viewport is resolved from QSplitter's
            # hint-derived distribution.
            self._apply_current_size_class()
        elif watched is self._page and event.type() is QEvent.Type.Show:
            # Project the column sizes before the tab performs its first
            # render; QSplitter's hint-derived initial distribution is not a
            # stable editing-canvas width.
            if not self._splitter_drag_active:
                self._apply_current_size_class()
        elif is_handle:
            if not isinstance(watched, QSplitterHandle):
                return False
            if event.type() is QEvent.Type.Enter:
                self._set_handle_visual_property(
                    watched,
                    _WORKSPACE_HANDLE_HOVER_PROPERTY,
                    True,
                )
            elif event.type() is QEvent.Type.Leave:
                self._set_handle_visual_property(
                    watched,
                    _WORKSPACE_HANDLE_HOVER_PROPERTY,
                    False,
                )
        return False
