"""Private nested splitter layout for the current Workspace product tab."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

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
        QVariantAnimation,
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

from ._workspace_layout_preferences import (
    _DEFAULT_MEDIA_RATIO,
    _SCHEMA_VERSION as _LAYOUT_PREFERENCE_VERSION,
    _WorkspaceLayoutPreferenceRecord,
    _workspace_layout_preferences_for_current_application,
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
_MEDIA_HANDLE_KIND = "media"
_UPPER_HANDLE_KIND = "upper"
_AI_HANDLE_KIND = "ai"
_WORKSPACE_HANDLE_OBJECT_NAMES = {
    _ROOT_HANDLE_KIND: "movix-workspace-root-handle",
    _MEDIA_HANDLE_KIND: "movix-workspace-media-handle",
    _UPPER_HANDLE_KIND: "movix-workspace-upper-handle",
    _AI_HANDLE_KIND: "movix-workspace-ai-handle",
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


@dataclass(frozen=True, slots=True)
class _WorkspaceAIMotionSnapshot:
    sizes: tuple[int, ...]
    manual_collapsed: bool
    auto_collapsed: bool
    ai_ratio: float | None
    ai_last_visible_ratio: float | None
    last_visible_width: int
    expanded: bool


class _UpperSplitterHandle(QSplitterHandle):
    """Remove inactive boundaries from both geometry and mouse interaction."""

    available = True

    def sizeHint(self) -> QSize:
        return super().sizeHint() if self.available else QSize(0, 0)


class _UpperSplitter(QSplitter):
    def createHandle(self) -> QSplitterHandle:
        return _UpperSplitterHandle(self.orientation(), self)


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

    _UPPER_MINIMUM_HEIGHT = 220
    _TIMELINE_MINIMUM_HEIGHT = 300
    _MEDIA_MINIMUM_WIDTH = 196
    _SOURCE_MINIMUM_WIDTH = 320
    _PROGRAM_MINIMUM_WIDTH = 480
    _DOCK_MINIMUM_WIDTH = 360
    _DEFAULT_DOCK_WIDTH = 380
    _AI_RAIL_WIDTH = 36
    _AI_EXPANDED_MINIMUM_WIDTH = 280
    _AI_DEFAULT_WIDTH = 300
    _AI_EXPANDED_MAXIMUM_WIDTH = 320
    _PANEL_TITLE_HEIGHT = 24
    _SPLITTER_HANDLE_WIDTH = 8
    _HANDLE_MOTION_DURATION_MS = 120
    _HANDLE_BASE_OPACITY = 0.72
    _HANDLE_ACTIVE_OPACITY = 1.0
    _DOCK_MOTION_DURATION_MS = 140
    _DOCK_CONTENT_START_OPACITY = 0.0
    _DOCK_CONTENT_BASE_OPACITY = 1.0
    _AI_CONTENT_START_OPACITY = 0.0
    _AI_CONTENT_BASE_OPACITY = 1.0
    _AI_MOTION_DURATION_MS = 180
    _TIMELINE_TOOL_BUTTON_WIDTH = 28
    _TIMELINE_TOOL_BUTTON_HEIGHT = 28
    _TIMELINE_TOOLBAR_HEIGHT = 40
    _TIMELINE_TOOL_ICON_SIZE = 18
    _TIMELINE_TOOL_SEPARATOR_WIDTH = 1
    _TIMELINE_TOOL_SEPARATOR_HEIGHT = 16
    # Combined layout pane indices. The geometry engine reasons about one
    # (media, program, dock, ai) tuple even though media now lives in the outer
    # column splitter while program/dock/ai live in the upper splitter.
    _MEDIA_INDEX = 0
    _PROGRAM_INDEX = 1
    _DOCK_INDEX = 2
    _AI_INDEX = 3
    _LAYOUT_PANE_COUNT = 4
    _MEDIA_PANE_INDEX = 0
    _UPPER_PROGRAM_PANE_INDEX = 0
    _UPPER_DOCK_PANE_INDEX = 1
    _UPPER_AI_PANE_INDEX = 2
    _UPPER_SPLITTER_PANE_COUNT = 3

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
        self._ai_ratio = None if preference is None else preference.ai_ratio
        self._ai_last_visible_ratio = (
            None
            if preference is None
            else preference.ai_last_visible_ratio
        )
        self._manual_ai_collapsed = (
            False if preference is None else preference.ai_manual_collapsed
        )
        self._media_ratio = (
            None if preference is None else preference.media_ratio
        )
        self._task_layout = (
            _DEFAULT_TASK_LAYOUT
            if preference is None or preference.task_layout not in _TASK_LAYOUT_SPECS
            else preference.task_layout
        )
        self._persisted_ai_ratio = self._ai_ratio
        self._persisted_ai_last_visible_ratio = self._ai_last_visible_ratio
        self._persisted_ai_manual_collapsed = self._manual_ai_collapsed
        self._size_class: _WorkspaceSizeClass | None = None
        self._last_visible_dock_width = self._DEFAULT_DOCK_WIDTH
        self._last_visible_ai_width = self._AI_DEFAULT_WIDTH
        self._ai_auto_collapsed = False
        self._dock_was_collapsed_for_export = False
        self._ai_was_collapsed_for_export = False
        self._export_open_size_class: _WorkspaceSizeClass | None = None
        self._export_ai_open_size_class: _WorkspaceSizeClass | None = None
        self._export_last_visible_ratio: float | None = None
        self._export_last_visible_width: int | None = None
        self._export_dock_ratio: float | None = None
        self._export_ai_ratio: float | None = None
        self._export_ai_last_visible_ratio: float | None = None
        self._export_ai_width: int | None = None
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
        self._ai_motion: dict[QWidget, _WorkspaceOpacityMotion] = {}
        self._ai_content_target_expanded: bool | None = None
        self._ai_geometry_animation = QVariantAnimation(self)
        self._ai_geometry_animation.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )
        self._ai_geometry_animation.valueChanged.connect(
            self._apply_ai_geometry_animation_value
        )
        self._ai_geometry_animation.finished.connect(
            self._finish_ai_geometry_motion
        )
        self._ai_geometry_active = False
        self._ai_geometry_snapshot: _WorkspaceAIMotionSnapshot | None = None
        self._ai_geometry_target_sizes: tuple[int, ...] | None = None
        self._ai_geometry_target_expanded = False
        self._ai_geometry_record_last_visible = False
        self._ai_geometry_commit_pending = False
        self._ai_geometry_pending_dock_restore_width: int | None = None
        self._ai_expansion_dock_restore_width: int | None = None
        self._page_has_been_shown = False
        self._last_layout_geometry: tuple[int, int, int] | None = None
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

        self.upper_splitter = _UpperSplitter(
            Qt.Orientation.Horizontal,
            self.root_splitter,
        )
        self.upper_splitter.setObjectName("movix-workspace-upper-splitter")
        # Keep the collapsed dock separator reachable for a real drag.
        self.upper_splitter.setHandleWidth(self._SPLITTER_HANDLE_WIDTH)
        self.upper_splitter.setChildrenCollapsible(True)
        self.upper_splitter.setMinimumHeight(self._UPPER_MINIMUM_HEIGHT)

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

        self.ai_reserved_shell = QWidget(self.upper_splitter)
        self.ai_reserved_shell.setObjectName("movix-ai-reserved-shell")
        self.ai_reserved_shell.setMinimumWidth(self._AI_RAIL_WIDTH)
        self.ai_reserved_shell.setMaximumWidth(
            self._AI_EXPANDED_MAXIMUM_WIDTH
        )
        self.ai_reserved_shell.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.ai_title = QLabel(
            self.tr("Movix AI"),
            self.ai_reserved_shell,
        )
        self.ai_title.setObjectName("movix-ai-reserved-title")
        self.ai_title.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.ai_title.setFixedHeight(self._PANEL_TITLE_HEIGHT)
        self.ai_title.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )
        self.ai_unavailable = QLabel(
            self.tr("AI is unavailable in this build."),
            self.ai_reserved_shell,
        )
        self.ai_unavailable.setObjectName("movix-ai-reserved-unavailable")
        self.ai_unavailable.setWordWrap(True)
        self.ai_unavailable.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )
        self.ai_rail_control = QWidget(self.ai_reserved_shell)
        self.ai_rail_control.setObjectName("movix-ai-rail-control")
        self.ai_rail_control.setFixedWidth(26)
        rail_layout = QVBoxLayout(self.ai_rail_control)
        rail_layout.setContentsMargins(0, 0, 0, 0)
        rail_layout.setSpacing(0)
        self.ai_rail_label = QLabel(
            self.tr("AI"),
            self.ai_rail_control,
        )
        self.ai_rail_label.setObjectName("movix-ai-reserved-rail-label")
        self.ai_rail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ai_rail_label.setFixedSize(24, 20)
        self.ai_rail_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )
        self.ai_toggle = QToolButton(self.ai_rail_control)
        self.ai_toggle.setObjectName("movix-ai-reserved-toggle")
        self.ai_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.ai_toggle.setAutoRaise(True)
        self.ai_toggle.setFixedSize(24, 24)
        self.ai_toggle.setToolTip(
            self.tr("Collapse Movix AI reserved shell")
        )
        self.ai_toggle.clicked.connect(self._toggle_ai_shell)
        rail_layout.addWidget(self.ai_rail_label)
        rail_layout.addWidget(self.ai_toggle)
        ai_layout = QVBoxLayout(self.ai_reserved_shell)
        ai_layout.setContentsMargins(4, 4, 4, 4)
        ai_layout.setSpacing(4)
        ai_layout.addWidget(self.ai_title)
        ai_layout.addWidget(self.ai_unavailable)
        ai_layout.addStretch(1)
        ai_layout.addWidget(
            self.ai_rail_control,
            0,
            Qt.AlignmentFlag.AlignHCenter,
        )
        self._configure_ai_motion(self.ai_title)
        self._configure_ai_motion(self.ai_unavailable)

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
        self.upper_splitter.addWidget(self.ai_reserved_shell)
        self.root_splitter.addWidget(self.upper_splitter)
        self.root_splitter.addWidget(self.timeline_panel)
        self.workspace_splitter.addWidget(self.media_reserved_shell)
        self.workspace_splitter.addWidget(self.root_splitter)

        self.root_splitter.setCollapsible(0, False)
        self.root_splitter.setCollapsible(1, False)
        self.workspace_splitter.setCollapsible(self._MEDIA_PANE_INDEX, False)
        self.workspace_splitter.setCollapsible(1, False)
        self.upper_splitter.setCollapsible(
            self._UPPER_PROGRAM_PANE_INDEX,
            False,
        )
        self.upper_splitter.setCollapsible(self._UPPER_DOCK_PANE_INDEX, True)
        self.upper_splitter.setCollapsible(self._UPPER_AI_PANE_INDEX, False)
        root_handle = self.root_splitter.handle(1)
        media_handle = self.workspace_splitter.handle(1)
        dock_handle = self.upper_splitter.handle(1)
        ai_handle = self.upper_splitter.handle(2)
        self._configure_splitter_handle(root_handle, _ROOT_HANDLE_KIND)
        self._configure_splitter_handle(
            media_handle,
            _MEDIA_HANDLE_KIND,
        )
        self._configure_splitter_handle(dock_handle, _UPPER_HANDLE_KIND)
        self._configure_splitter_handle(ai_handle, _AI_HANDLE_KIND)
        self.root_splitter.setMinimumHeight(
            self._UPPER_MINIMUM_HEIGHT
            + self._TIMELINE_MINIMUM_HEIGHT
            + self.root_splitter.handleWidth()
        )
        self.root_splitter.setStretchFactor(0, 1)
        self.root_splitter.setStretchFactor(1, 1)
        self.workspace_splitter.setStretchFactor(self._MEDIA_PANE_INDEX, 0)
        self.workspace_splitter.setStretchFactor(1, 1)
        self.upper_splitter.setStretchFactor(
            self._UPPER_PROGRAM_PANE_INDEX,
            1,
        )
        self.upper_splitter.setStretchFactor(self._UPPER_DOCK_PANE_INDEX, 0)
        self.upper_splitter.setStretchFactor(self._UPPER_AI_PANE_INDEX, 0)

        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        page_layout.addWidget(self.workspace_splitter)
        page.installEventFilter(self)
        self.root_splitter.handle(1).installEventFilter(self)
        self.workspace_splitter.handle(1).installEventFilter(self)
        self.program_panel.installEventFilter(self)
        self.upper_splitter.handle(1).installEventFilter(self)
        self.upper_splitter.handle(2).installEventFilter(self)
        self.root_splitter.splitterMoved.connect(self._remember_root_ratio)
        self.upper_splitter.splitterMoved.connect(self._remember_dock_width)
        self.upper_splitter.splitterMoved.connect(self._remember_ai_width)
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

    def _configure_ai_motion(self, panel: QWidget) -> None:
        effect = QGraphicsOpacityEffect(panel)
        effect.setOpacity(self._AI_CONTENT_BASE_OPACITY)
        panel.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(self._ai_motion_duration())
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(self._finish_ai_content_motion)
        self._ai_motion[panel] = _WorkspaceOpacityMotion(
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

    @classmethod
    def _ai_motion_duration(cls) -> int:
        try:
            enabled = QApplication.isEffectEnabled(
                Qt.UIEffect.UI_General
            )
        except (RuntimeError, TypeError):
            enabled = False
        return cls._AI_MOTION_DURATION_MS if enabled else 0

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
        self._stop_and_reset_ai_motion()

    def _clear_splitter_drag_state(self) -> None:
        handle = self._splitter_drag_handle
        self._splitter_drag_active = False
        self._splitter_drag_handle = None
        if isinstance(handle, _UpperSplitterHandle):
            handle.setEnabled(handle.available)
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
                    or handle is self.upper_splitter.handle(1)
                    or handle is self.upper_splitter.handle(2)
                ):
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

    def _stop_and_reset_ai_motion(self) -> None:
        self._cancel_ai_geometry_motion()
        collapsed = self.is_ai_collapsed
        for panel, motion in tuple(self._ai_motion.items()):
            try:
                motion.animation.stop()
                motion.animation.setDuration(0)
                motion.effect.setOpacity(
                    self._AI_CONTENT_START_OPACITY
                    if collapsed
                    else self._AI_CONTENT_BASE_OPACITY
                )
                panel.setVisible(not collapsed)
            except RuntimeError:
                continue
        self._ai_content_target_expanded = None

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

    def _start_ai_motion(self, *, expanded: bool, animate: bool = True) -> None:
        duration = self._ai_motion_duration() if animate else 0
        self._ai_content_target_expanded = expanded
        for panel, motion in tuple(self._ai_motion.items()):
            try:
                motion.animation.stop()
                motion.animation.setDuration(duration)
                panel.setVisible(True)
                target = (
                    self._AI_CONTENT_BASE_OPACITY
                    if expanded
                    else self._AI_CONTENT_START_OPACITY
                )
                current = motion.effect.opacity()
                if not animate or duration == 0:
                    motion.effect.setOpacity(target)
                    panel.setVisible(expanded)
                    continue
                motion.animation.setStartValue(current)
                motion.animation.setEndValue(target)
                motion.animation.start()
            except RuntimeError:
                continue

    def _finish_ai_content_motion(self) -> None:
        sender = self.sender()
        panel = next(
            (
                panel
                for panel, motion in self._ai_motion.items()
                if motion.animation is sender
            ),
            None,
        )
        if panel is None or self._ai_content_target_expanded is not False:
            return
        try:
            if self.is_ai_collapsed:
                panel.setVisible(False)
        except RuntimeError:
            return

    def _capture_ai_motion_snapshot(self) -> _WorkspaceAIMotionSnapshot:
        sizes = tuple(self._layout_sizes())
        return _WorkspaceAIMotionSnapshot(
            sizes=sizes,
            manual_collapsed=self._manual_ai_collapsed,
            auto_collapsed=self._ai_auto_collapsed,
            ai_ratio=self._ai_ratio,
            ai_last_visible_ratio=self._ai_last_visible_ratio,
            last_visible_width=self._last_visible_ai_width,
            expanded=not self.is_ai_collapsed,
        )

    def _restore_ai_motion_snapshot(
        self,
        snapshot: _WorkspaceAIMotionSnapshot,
    ) -> None:
        self._manual_ai_collapsed = snapshot.manual_collapsed
        self._ai_auto_collapsed = snapshot.auto_collapsed
        self._ai_ratio = snapshot.ai_ratio
        self._ai_last_visible_ratio = snapshot.ai_last_visible_ratio
        self._last_visible_ai_width = snapshot.last_visible_width
        if len(snapshot.sizes) == self._LAYOUT_PANE_COUNT:
            self._set_layout_sizes(list(snapshot.sizes))
        self._set_ai_shell_content(expanded=snapshot.expanded)

    def _start_ai_geometry_motion(
        self,
        target_sizes: tuple[int, ...],
        *,
        expanded: bool,
        animate: bool,
        commit: bool,
        record_last_visible: bool,
        snapshot: _WorkspaceAIMotionSnapshot | None = None,
    ) -> bool:
        if len(target_sizes) != self._LAYOUT_PANE_COUNT:
            return False
        if self._ai_geometry_active:
            self._cancel_ai_geometry_motion()
        start_sizes = tuple(self._layout_sizes())
        if len(start_sizes) != self._LAYOUT_PANE_COUNT:
            return False

        duration = self._ai_motion_duration() if animate else 0
        self._ai_geometry_animation.stop()
        self._ai_geometry_animation.setDuration(duration)
        motion_snapshot = snapshot or self._capture_ai_motion_snapshot()
        self._ai_geometry_active = True
        self._ai_geometry_snapshot = motion_snapshot
        self._ai_geometry_target_sizes = target_sizes
        self._ai_geometry_target_expanded = expanded
        self._ai_geometry_record_last_visible = record_last_visible
        self._ai_geometry_commit_pending = commit
        if expanded and not motion_snapshot.expanded:
            self._ai_geometry_pending_dock_restore_width = (
                None
                if self._manual_dock_collapsed
                else self._visible_dock_width(
                    sum(start_sizes),
                    start_sizes[self._DOCK_INDEX],
                )
            )
        else:
            self._ai_geometry_pending_dock_restore_width = None
        self._ai_geometry_animation.setStartValue(
            start_sizes[self._AI_INDEX]
        )
        self._ai_geometry_animation.setEndValue(
            target_sizes[self._AI_INDEX]
        )

        if duration == 0:
            self._apply_ai_geometry_animation_value(
                target_sizes[self._AI_INDEX]
            )
            self._finish_ai_geometry_motion()
        else:
            self._ai_geometry_animation.start()
        return True

    def _apply_ai_geometry_animation_value(self, value: object) -> None:
        if not self._ai_geometry_active:
            return
        start_sizes = None
        snapshot = self._ai_geometry_snapshot
        target_sizes = self._ai_geometry_target_sizes
        if snapshot is not None:
            start_sizes = snapshot.sizes
        if (
            target_sizes is None
            or start_sizes is None
            or len(start_sizes) != self._LAYOUT_PANE_COUNT
        ):
            return
        try:
            ai_width = int(round(float(value)))
        except (TypeError, ValueError):
            return
        start_ai_width = start_sizes[self._AI_INDEX]
        target_ai_width = target_sizes[self._AI_INDEX]
        if target_ai_width == start_ai_width:
            progress = 1.0
        else:
            progress = (ai_width - start_ai_width) / (
                target_ai_width - start_ai_width
            )
        progress = min(max(progress, 0.0), 1.0)
        dock_width = round(
            start_sizes[self._DOCK_INDEX]
            + (
                target_sizes[self._DOCK_INDEX]
                - start_sizes[self._DOCK_INDEX]
            )
            * progress
        )
        available = sum(target_sizes)
        media_width = start_sizes[self._MEDIA_INDEX]
        program_width = available - media_width - dock_width - ai_width
        self._set_layout_sizes(
            [media_width, program_width, dock_width, ai_width]
        )

    def _finish_ai_geometry_motion(self) -> None:
        if not self._ai_geometry_active:
            return
        target_sizes = self._ai_geometry_target_sizes
        if target_sizes is None:
            self._cancel_ai_geometry_motion()
            return
        target_expanded = self._ai_geometry_target_expanded
        snapshot = self._ai_geometry_snapshot
        pending_dock_restore_width = (
            self._ai_geometry_pending_dock_restore_width
        )
        self._set_layout_sizes(list(target_sizes))
        if target_expanded:
            sizes = self._layout_sizes()
            total = sum(sizes)
            if len(sizes) == self._LAYOUT_PANE_COUNT and total > 0:
                self._last_visible_ai_width = sizes[self._AI_INDEX]
                if self._ai_geometry_record_last_visible:
                    # Only a user-committed expansion owns the remembered AI
                    # ratio. An automatic layout pass can observe a transient
                    # width (for example before the page is shown) and turning
                    # that into the ratio would resize the shell on the next
                    # geometry pass.
                    self._ai_ratio = sizes[self._AI_INDEX] / total
                    self._ai_last_visible_ratio = self._ai_ratio
            if (
                snapshot is not None
                and not snapshot.expanded
                and pending_dock_restore_width is not None
                and len(snapshot.sizes) == self._LAYOUT_PANE_COUNT
                and target_sizes[self._DOCK_INDEX]
                != snapshot.sizes[self._DOCK_INDEX]
            ):
                self._ai_expansion_dock_restore_width = (
                    pending_dock_restore_width
                )
            elif snapshot is not None and not snapshot.expanded:
                self._ai_expansion_dock_restore_width = None
        else:
            for panel in tuple(self._ai_motion):
                try:
                    panel.setVisible(False)
                except RuntimeError:
                    continue
            self._ai_expansion_dock_restore_width = None
        commit = self._ai_geometry_commit_pending
        self._ai_geometry_active = False
        self._ai_geometry_snapshot = None
        self._ai_geometry_target_sizes = None
        self._ai_geometry_target_expanded = False
        self._ai_geometry_record_last_visible = False
        self._ai_geometry_commit_pending = False
        self._ai_geometry_pending_dock_restore_width = None
        if commit:
            self._commit_ai_preference()
        self._refresh_monitor_layout()

    def _cancel_ai_geometry_motion(self) -> None:
        if not self._ai_geometry_active:
            return
        self._ai_geometry_animation.stop()
        snapshot = self._ai_geometry_snapshot
        self._ai_geometry_active = False
        self._ai_geometry_snapshot = None
        self._ai_geometry_target_sizes = None
        self._ai_geometry_target_expanded = False
        self._ai_geometry_record_last_visible = False
        self._ai_geometry_commit_pending = False
        self._ai_geometry_pending_dock_restore_width = None
        self._ai_geometry_animation.setDuration(0)
        if snapshot is not None:
            self._restore_ai_motion_snapshot(snapshot)

    @property
    def is_dock_collapsed(self) -> bool:
        sizes = self._layout_sizes()
        return (
            len(sizes) == self._LAYOUT_PANE_COUNT
            and sizes[self._DOCK_INDEX] <= 1
        )

    @property
    def is_ai_collapsed(self) -> bool:
        sizes = self._layout_sizes()
        return (
            len(sizes) == self._LAYOUT_PANE_COUNT
            and sizes[self._AI_INDEX] <= self._AI_RAIL_WIDTH + 1
        )

    def set_export_visible(self, visible: bool) -> None:
        self._cancel_splitter_drag()
        self._stop_and_reset_handle_motion()
        self._apply_current_size_class()
        if visible:
            self.export_return_button.setVisible(True)
            if self.panel_stack.currentWidget() is not self._export:
                self._dock_was_collapsed_for_export = self.is_dock_collapsed
                self._ai_was_collapsed_for_export = self.is_ai_collapsed
                self._export_open_size_class = self._size_class
                self._export_ai_open_size_class = self._size_class
                self._export_last_visible_ratio = self._last_visible_dock_ratio
                self._export_last_visible_width = self._last_visible_dock_width
                self._export_dock_ratio = self._dock_ratio
                self._export_ai_ratio = self._ai_ratio
                self._export_ai_last_visible_ratio = (
                    self._ai_last_visible_ratio
                )
                self._export_ai_width = self._last_visible_ai_width
                self.panel_stack.setCurrentWidget(self._export)
                self.dock_title.setText(self.tr("Export"))
                self.ai_toggle.setEnabled(False)
                self._collapse_ai(temporary=True, animate=False)
                self._expand_dock(temporary=True)
                self._start_dock_motion(self._export)
            else:
                self.ai_toggle.setEnabled(False)
                self._collapse_ai(temporary=True, animate=False)
                self._expand_dock(temporary=True)
            self._refresh_monitor_layout()
            return

        was_export_visible = self.panel_stack.currentWidget() is self._export
        self.export_return_button.setVisible(False)
        self.panel_stack.setCurrentWidget(self._program_settings)
        self.dock_title.setText(self.tr("Properties"))
        self.ai_toggle.setEnabled(True)
        if not was_export_visible:
            self._dock_was_collapsed_for_export = False
            self._ai_was_collapsed_for_export = False
            self._export_open_size_class = None
            self._export_ai_open_size_class = None
            self._refresh_monitor_layout()
            return

        self._restore_export_geometry()
        self._dock_was_collapsed_for_export = False
        self._ai_was_collapsed_for_export = False
        self._export_open_size_class = None
        self._export_ai_open_size_class = None
        self._export_last_visible_ratio = None
        self._export_last_visible_width = None
        self._export_dock_ratio = None
        self._export_ai_ratio = None
        self._export_ai_last_visible_ratio = None
        self._export_ai_width = None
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
        self._stop_and_reset_ai_motion()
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
        self._ai_expansion_dock_restore_width = None
        self._manual_dock_collapsed = True
        self._collapse_dock()
        self._persist_preferences()

    def expand_dock(self) -> None:
        self._ai_expansion_dock_restore_width = None
        self._manual_dock_collapsed = False
        self._expand_dock(temporary=False)
        self._persist_preferences()

    def collapse_ai(self) -> None:
        self._stop_and_reset_ai_motion()
        snapshot = self._capture_ai_motion_snapshot()
        self._manual_ai_collapsed = True
        self._ai_auto_collapsed = False
        if not self._collapse_ai(
            temporary=False,
            animate=True,
            commit=True,
            snapshot=snapshot,
        ):
            self._restore_ai_motion_snapshot(snapshot)

    def expand_ai(self) -> None:
        self._stop_and_reset_ai_motion()
        snapshot = self._capture_ai_motion_snapshot()
        self._manual_ai_collapsed = False
        self._ai_auto_collapsed = False
        if not self._expand_ai(
            temporary=False,
            animate=True,
            commit=True,
            snapshot=snapshot,
        ):
            self._restore_ai_motion_snapshot(snapshot)

    def _toggle_ai_shell(self) -> None:
        if self.panel_stack.currentWidget() is self._export:
            return
        self._layout_refresh_timer.stop()
        self._apply_current_size_class()
        self._layout_refresh_timer.stop()
        if self._ai_geometry_active:
            self._stop_and_reset_ai_motion()
            return
        if self.is_ai_collapsed:
            self.expand_ai()
        else:
            self.collapse_ai()

    def _apply_current_size_class(self) -> None:
        page_width = self._page.width()
        root_height = self.root_splitter.height()
        if page_width <= 0 or root_height <= 0:
            return
        size_class = self._size_class_for_width(page_width)
        self._apply_rail_layout_state(size_class)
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
                self._collapse_ai(temporary=True, animate=False)
                self._expand_dock(temporary=True)
            else:
                self._apply_same_class_layout_state(size_class)
            self._refresh_monitor_layout()
            self._last_layout_geometry = geometry
            return
        self._size_class = size_class
        self._set_root_default(size_class)
        self._apply_automatic_ai_state(size_class)
        self._apply_dock_layout_state()
        self._refresh_monitor_layout()
        if self.panel_stack.currentWidget() is self._export:
            self._collapse_ai(temporary=True, animate=False)
            self._expand_dock(temporary=True)
        self._last_layout_geometry = geometry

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

        if self._ai_geometry_active:
            return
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
        if (
            not self._manual_ai_collapsed
            and not self._ai_auto_collapsed
        ):
            self._expand_ai(temporary=True, animate=False)
        elif self._ai_auto_collapsed:
            self._collapse_ai(automatic=True, animate=False)
        self._apply_dock_layout_state()

    def _apply_dock_layout_state(self) -> None:
        if self._manual_dock_collapsed:
            self._collapse_dock()
        else:
            self._expand_dock(temporary=True)

    def _apply_automatic_ai_state(
        self,
        size_class: _WorkspaceSizeClass,
    ) -> None:
        if (
            size_class is _WorkspaceSizeClass.WIDE
            and not self._manual_ai_collapsed
        ):
            self._ai_auto_collapsed = False
            self._expand_ai(temporary=True, animate=False)
            return
        self._ai_auto_collapsed = (
            size_class is not _WorkspaceSizeClass.WIDE
        )
        self._collapse_ai(automatic=True, animate=False)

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

    def _available_upper_width(self) -> int:
        """Return the combined width of the Media/Program/Dock/AI panes."""

        return max(
            0,
            self.workspace_splitter.width()
            - self.workspace_splitter.handleWidth()
            - self._upper_handle_width(),
        )

    def _upper_handle_width(self) -> int:
        return sum(
            self.upper_splitter.handle(index).sizeHint().width()
            for index in (1, 2)
        )

    def _set_upper_boundary(self, *, dock: int, ai: int) -> None:
        """Keep one resize boundary in both expanded and folded states."""

        active_index = (
            1 if dock > 0 and ai <= self._AI_RAIL_WIDTH else 2
        )
        for index in (1, 2):
            handle = self.upper_splitter.handle(index)
            assert isinstance(handle, _UpperSplitterHandle)
            available = index == active_index
            handle.setEnabled(
                available or handle is self._splitter_drag_handle
            )
            if handle.available == available:
                continue
            handle.available = available
            handle.updateGeometry()

    def _layout_sizes(self) -> tuple[int, ...]:
        """Return the combined (media, program, dock, ai) pane sizes."""

        workspace = self.workspace_splitter.sizes()
        upper = self.upper_splitter.sizes()
        if (
            len(workspace) != 2
            or len(upper) != self._UPPER_SPLITTER_PANE_COUNT
        ):
            return ()
        return (workspace[0], upper[0], upper[1], upper[2])

    def _set_layout_sizes(self, sizes: list[int]) -> None:
        """Apply one (media, program, dock, ai) tuple to both splitters."""

        if len(sizes) != self._LAYOUT_PANE_COUNT:
            return
        media, program, dock, ai = sizes
        self.secondary_dock.setMinimumWidth(
            self._DOCK_MINIMUM_WIDTH if dock > 0 else 0
        )
        self._set_upper_boundary(dock=dock, ai=ai)
        program = self._available_upper_width() - media - dock - ai
        main_width = max(
            0,
            self.workspace_splitter.width()
            - self.workspace_splitter.handleWidth()
            - media,
        )
        self._setting_sizes += 1
        try:
            self.workspace_splitter.setSizes([media, main_width])
            self.upper_splitter.setSizes([program, dock, ai])
        finally:
            self._setting_sizes -= 1
        if not self._ai_geometry_active:
            self._refresh_monitor_layout()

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

    def _remember_ai_width(self, _position: int, _index: int) -> None:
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
            and sizes[self._AI_INDEX] >= self._AI_EXPANDED_MINIMUM_WIDTH
        ):
            self._last_visible_ai_width = sizes[self._AI_INDEX]
            self._ai_ratio = sizes[self._AI_INDEX] / total
            self._ai_last_visible_ratio = self._ai_ratio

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
        ai_width: int,
    ) -> int | None:
        """Project the saved Media ratio around the other pane constraints."""

        maximum = (
            available
            - self._PROGRAM_MINIMUM_WIDTH
            - dock_width
            - ai_width
        )
        if maximum < self._MEDIA_MINIMUM_WIDTH:
            return None
        ratio = self._media_ratio or _DEFAULT_MEDIA_RATIO
        desired = round(available * ratio)
        return min(max(desired, self._MEDIA_MINIMUM_WIDTH), maximum)

    def _collapse_dock(self) -> None:
        available = self._available_upper_width()
        if available <= 0:
            return
        ai_width = self._current_ai_width()
        ai_width = min(
            max(ai_width, self._AI_RAIL_WIDTH),
            self._AI_EXPANDED_MAXIMUM_WIDTH,
        )
        media_width = self._media_width_for_panes(
            available,
            dock_width=0,
            ai_width=ai_width,
        )
        if media_width is None:
            ai_width = self._AI_RAIL_WIDTH
            media_width = self._media_width_for_panes(
                available,
                dock_width=0,
                ai_width=ai_width,
            )
        if media_width is None:
            return
        program_width = available - media_width - ai_width
        if program_width < self._PROGRAM_MINIMUM_WIDTH:
            return
        self._set_layout_sizes(
            [media_width, program_width, 0, ai_width]
        )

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

    def _expanded_dock_sizes(self) -> tuple[int, int, int, int] | None:
        available = self._available_upper_width()
        ai_width = self._current_ai_width()
        media_width = self._media_width_for_panes(
            available,
            dock_width=self._DOCK_MINIMUM_WIDTH,
            ai_width=ai_width,
        )
        if media_width is None:
            return None
        maximum_dock_width = (
            available
            - media_width
            - self._PROGRAM_MINIMUM_WIDTH
            - ai_width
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
            ai_width=ai_width,
        )
        if media_width is None:
            return None
        return (
            media_width,
            available - media_width - dock_width - ai_width,
            dock_width,
            ai_width,
        )

    def _collapse_ai(
        self,
        *,
        automatic: bool = False,
        temporary: bool = False,
        animate: bool = False,
        commit: bool = False,
        snapshot: _WorkspaceAIMotionSnapshot | None = None,
    ) -> bool:
        available = self._available_upper_width()
        if available <= 0:
            return False
        sizes = self._layout_sizes()
        dock_width = (
            sizes[self._DOCK_INDEX]
            if len(sizes) == self._LAYOUT_PANE_COUNT
            else self._DOCK_MINIMUM_WIDTH
        )
        if self._manual_dock_collapsed:
            dock_width = 0
        elif self._ai_expansion_dock_restore_width is not None:
            dock_width = self._ai_expansion_dock_restore_width
        else:
            dock_width = self._visible_dock_width(available, dock_width)
        maximum_dock_width = (
            available
            - self._MEDIA_MINIMUM_WIDTH
            - self._PROGRAM_MINIMUM_WIDTH
            - self._AI_RAIL_WIDTH
        )
        if not self._manual_dock_collapsed:
            if maximum_dock_width < self._DOCK_MINIMUM_WIDTH:
                return False
            dock_width = min(
                max(dock_width, self._DOCK_MINIMUM_WIDTH),
                maximum_dock_width,
            )
        else:
            dock_width = min(max(dock_width, 0), maximum_dock_width)
        media_width = self._media_width_for_panes(
            available,
            dock_width=dock_width,
            ai_width=self._AI_RAIL_WIDTH,
        )
        if media_width is None:
            return False
        program_width = (
            available
            - media_width
            - dock_width
            - self._AI_RAIL_WIDTH
        )
        if program_width < self._PROGRAM_MINIMUM_WIDTH:
            return False
        target_sizes = (
            media_width,
            program_width,
            dock_width,
            self._AI_RAIL_WIDTH,
        )
        self._set_ai_shell_content(expanded=False)
        if automatic:
            self._ai_auto_collapsed = (
                self._size_class is not _WorkspaceSizeClass.WIDE
            )
        started = self._start_ai_geometry_motion(
            target_sizes,
            expanded=False,
            animate=animate and not temporary,
            commit=commit,
            record_last_visible=False,
            snapshot=snapshot,
        )
        if not started:
            return False
        self._start_ai_motion(
            expanded=False,
            animate=animate and not temporary,
        )
        return True

    def _expand_ai(
        self,
        *,
        temporary: bool,
        animate: bool = False,
        commit: bool = False,
        snapshot: _WorkspaceAIMotionSnapshot | None = None,
    ) -> bool:
        available = self._available_upper_width() - max(
            0, self._SPLITTER_HANDLE_WIDTH - self._upper_handle_width()
        )
        if available <= 0:
            return False
        sizes = self._layout_sizes()
        current_dock_width = (
            sizes[self._DOCK_INDEX]
            if len(sizes) == self._LAYOUT_PANE_COUNT
            else 0
        )
        if self._manual_dock_collapsed:
            dock_width = 0
            minimum_dock_width = 0
        else:
            dock_width = self._visible_dock_width(
                available,
                current_dock_width,
            )
            minimum_dock_width = self._DOCK_MINIMUM_WIDTH
        maximum_ai_with_visible_dock = (
            available
            - self._MEDIA_MINIMUM_WIDTH
            - self._PROGRAM_MINIMUM_WIDTH
            - minimum_dock_width
        )
        if maximum_ai_with_visible_dock < self._AI_EXPANDED_MINIMUM_WIDTH:
            return False
        ratio = (
            self._ai_last_visible_ratio
            or self._ai_ratio
            or self._default_ai_ratio()
        )
        ai_width = min(
            max(round(available * ratio), self._AI_EXPANDED_MINIMUM_WIDTH),
            self._AI_EXPANDED_MAXIMUM_WIDTH,
            maximum_ai_with_visible_dock,
        )
        maximum_dock_width = available - self._PROGRAM_MINIMUM_WIDTH - ai_width
        maximum_dock_width -= self._MEDIA_MINIMUM_WIDTH
        if self._manual_dock_collapsed:
            dock_width = 0
        else:
            if maximum_dock_width < self._DOCK_MINIMUM_WIDTH:
                return False
            dock_width = min(
                max(dock_width, self._DOCK_MINIMUM_WIDTH),
                maximum_dock_width,
            )
        media_width = self._media_width_for_panes(
            available,
            dock_width=dock_width,
            ai_width=ai_width,
        )
        if media_width is None:
            return False
        program_width = available - media_width - dock_width - ai_width
        if program_width < self._PROGRAM_MINIMUM_WIDTH:
            return False
        target_sizes = (media_width, program_width, dock_width, ai_width)
        self._set_ai_shell_content(expanded=True)
        started = self._start_ai_geometry_motion(
            target_sizes,
            expanded=True,
            animate=animate and not temporary,
            commit=commit,
            record_last_visible=not temporary,
            snapshot=snapshot,
        )
        if not started:
            return False
        self._start_ai_motion(
            expanded=True,
            animate=animate and not temporary,
        )
        return True

    def _set_ai_shell_content(self, *, expanded: bool) -> None:
        self.ai_rail_label.setVisible(not expanded)
        self.ai_toggle.setArrowType(
            Qt.ArrowType.RightArrow if expanded else Qt.ArrowType.LeftArrow
        )
        self.ai_toggle.setToolTip(
            self.tr("Collapse Movix AI reserved shell")
            if expanded
            else self.tr("Expand Movix AI reserved shell")
        )

    def _current_ai_width(self) -> int:
        sizes = self._layout_sizes()
        if len(sizes) != self._LAYOUT_PANE_COUNT:
            return self._AI_RAIL_WIDTH
        return min(
            max(sizes[self._AI_INDEX], self._AI_RAIL_WIDTH),
            self._AI_EXPANDED_MAXIMUM_WIDTH,
        )

    def _default_dock_ratio(self) -> float:
        available = max(self._available_upper_width(), 1)
        return min(
            max(self._DEFAULT_DOCK_WIDTH / available, 0.05),
            0.8,
        )

    def _default_ai_ratio(self) -> float:
        available = max(self._available_upper_width(), 1)
        return min(
            max(self._AI_DEFAULT_WIDTH / available, 0.05),
            0.5,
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
        if self._export_ai_ratio is not None:
            self._ai_ratio = self._export_ai_ratio
        if self._export_ai_last_visible_ratio is not None:
            self._ai_last_visible_ratio = self._export_ai_last_visible_ratio
        if self._export_ai_width is not None:
            self._last_visible_ai_width = self._export_ai_width

        if self._size_class is not None:
            self._apply_automatic_ai_state(self._size_class)
        elif self._ai_was_collapsed_for_export:
            self._collapse_ai(temporary=True, animate=False)
        else:
            self._expand_ai(temporary=True, animate=False)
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
        if self._persisted_ai_ratio is None:
            ai_ratio = (
                self._ai_last_visible_ratio
                or self._ai_ratio
                or self._default_ai_ratio()
            )
            ai_last_visible_ratio = self._ai_last_visible_ratio or ai_ratio
            ai_manual_collapsed = self._manual_ai_collapsed
        else:
            ai_ratio = self._persisted_ai_ratio
            ai_last_visible_ratio = (
                self._persisted_ai_last_visible_ratio or ai_ratio
            )
            ai_manual_collapsed = bool(self._persisted_ai_manual_collapsed)
        record = _WorkspaceLayoutPreferenceRecord(
            version=_LAYOUT_PREFERENCE_VERSION,
            root_ratio=self._root_ratio,
            root_last_visible_ratio=(
                self._root_last_visible_ratio or self._root_ratio
            ),
            dock_ratio=dock_ratio,
            dock_manual_collapsed=self._manual_dock_collapsed,
            dock_last_visible_ratio=dock_last_visible_ratio,
            ai_ratio=ai_ratio,
            ai_manual_collapsed=ai_manual_collapsed,
            ai_last_visible_ratio=ai_last_visible_ratio,
            media_ratio=self._media_ratio or _DEFAULT_MEDIA_RATIO,
            task_layout=self._task_layout,
        )
        return self._preferences.write(record)

    def _commit_ai_preference(self) -> None:
        if self.panel_stack.currentWidget() is self._export:
            return
        ratio = (
            self._ai_last_visible_ratio
            or self._ai_ratio
            or self._default_ai_ratio()
        )
        self._persisted_ai_ratio = ratio
        self._persisted_ai_last_visible_ratio = (
            self._ai_last_visible_ratio or ratio
        )
        self._persisted_ai_manual_collapsed = self._manual_ai_collapsed
        self._persist_preferences()

    def _finish_upper_splitter_drag(self, *, changed: bool) -> None:
        """Persist manual state derived from a completed Upper drag."""

        if not changed or self.panel_stack.currentWidget() is self._export:
            return
        self._ai_expansion_dock_restore_width = None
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

    def _finish_ai_splitter_drag(self, *, changed: bool) -> None:
        """Persist AI state only after a completed Upper AI drag."""

        if not changed or self.panel_stack.currentWidget() is self._export:
            return
        sizes = self._layout_sizes()
        if len(sizes) != self._LAYOUT_PANE_COUNT:
            return
        ai_size = sizes[self._AI_INDEX]
        if ai_size < self._AI_EXPANDED_MINIMUM_WIDTH:
            self._manual_ai_collapsed = True
            self._collapse_ai(temporary=False, animate=False)
        else:
            self._manual_ai_collapsed = False
            self._remember_ai_width(0, self._AI_INDEX)
            self._set_ai_shell_content(expanded=True)
            self._start_ai_motion(expanded=True, animate=False)
        self._commit_ai_preference()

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

    @classmethod
    def _project_ai_width(cls, width: int, maximum: int) -> int:
        maximum = min(maximum, cls._AI_EXPANDED_MAXIMUM_WIDTH)
        if maximum < cls._AI_EXPANDED_MINIMUM_WIDTH:
            return cls._AI_RAIL_WIDTH
        if width < cls._AI_EXPANDED_MINIMUM_WIDTH:
            midpoint = (
                cls._AI_RAIL_WIDTH + cls._AI_EXPANDED_MINIMUM_WIDTH
            ) / 2
            return (
                cls._AI_RAIL_WIDTH
                if width < midpoint
                else cls._AI_EXPANDED_MINIMUM_WIDTH
            )
        return min(max(width, cls._AI_EXPANDED_MINIMUM_WIDTH), maximum)

    def _project_upper_drag_sizes(
        self,
        handle: QSplitterHandle,
    ) -> tuple[int, int, int, int] | None:
        start_sizes = self._splitter_drag_start_sizes
        if start_sizes is None or len(start_sizes) != self._LAYOUT_PANE_COUNT:
            return None
        available = self._available_upper_width()
        delta = round(self._splitter_drag_delta)
        if available <= 0:
            return None
        media_handle = self.workspace_splitter.handle(1)
        dock_handle = self.upper_splitter.handle(1)
        ai_handle = self.upper_splitter.handle(2)

        if handle is media_handle:
            desired_media_width = start_sizes[self._MEDIA_INDEX] + delta
            maximum_media_width = (
                available
                - self._PROGRAM_MINIMUM_WIDTH
                - start_sizes[self._DOCK_INDEX]
                - start_sizes[self._AI_INDEX]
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
                - start_sizes[self._AI_INDEX]
            )
            if program_width < self._PROGRAM_MINIMUM_WIDTH:
                return None
            return (
                media_width,
                program_width,
                start_sizes[self._DOCK_INDEX],
                start_sizes[self._AI_INDEX],
            )

        if handle is dock_handle:
            ai_width = self._project_ai_width(
                start_sizes[self._AI_INDEX],
                available
                - start_sizes[self._MEDIA_INDEX]
                - self._PROGRAM_MINIMUM_WIDTH,
            )
            dock_width = self._project_dock_width(
                start_sizes[self._DOCK_INDEX] - delta,
                available
                - start_sizes[self._MEDIA_INDEX]
                - self._PROGRAM_MINIMUM_WIDTH
                - ai_width,
            )
            program_width = (
                available
                - start_sizes[self._MEDIA_INDEX]
                - dock_width
                - ai_width
            )
            if program_width < self._PROGRAM_MINIMUM_WIDTH:
                ai_width = self._AI_RAIL_WIDTH
                maximum_dock_width = (
                    available
                    - start_sizes[self._MEDIA_INDEX]
                    - self._PROGRAM_MINIMUM_WIDTH
                    - ai_width
                )
                dock_width = self._project_dock_width(
                    start_sizes[self._DOCK_INDEX] - delta,
                    maximum_dock_width,
                )
                program_width = (
                    available
                    - start_sizes[self._MEDIA_INDEX]
                    - dock_width
                    - ai_width
                )
            if program_width < self._PROGRAM_MINIMUM_WIDTH:
                return None
            return (
                start_sizes[self._MEDIA_INDEX],
                program_width,
                dock_width,
                ai_width,
            )

        if handle is ai_handle:
            media_width = start_sizes[self._MEDIA_INDEX]
            program_width = start_sizes[self._PROGRAM_INDEX]
            available_for_dock_and_ai = (
                available - media_width - program_width
            )
            desired_ai_width = start_sizes[self._AI_INDEX] - delta
            if (
                start_sizes[self._DOCK_INDEX] == 0
                and start_sizes[self._AI_INDEX] == self._AI_RAIL_WIDTH
            ):
                maximum_ai_width = (
                    available - media_width - self._PROGRAM_MINIMUM_WIDTH
                )
                ai_width = self._project_ai_width(
                    desired_ai_width, maximum_ai_width
                )
                return (
                    media_width,
                    available - media_width - ai_width,
                    0,
                    ai_width,
                )
            if self._manual_dock_collapsed:
                dock_width = 0
                maximum_ai_width = available_for_dock_and_ai
            else:
                maximum_ai_width = (
                    available_for_dock_and_ai
                    - self._DOCK_MINIMUM_WIDTH
                )
            if maximum_ai_width < self._AI_EXPANDED_MINIMUM_WIDTH:
                return start_sizes
            ai_width = self._project_ai_width(
                desired_ai_width,
                maximum_ai_width,
            )
            if ai_width == start_sizes[self._AI_INDEX]:
                return start_sizes
            if not self._manual_dock_collapsed:
                dock_width = available_for_dock_and_ai - ai_width
                if dock_width < self._DOCK_MINIMUM_WIDTH:
                    return None
            return media_width, program_width, dock_width, ai_width

        return None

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
        if not self._ai_geometry_active:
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
        media_handle = self.workspace_splitter.handle(1)
        dock_handle = self.upper_splitter.handle(1)
        ai_handle = self.upper_splitter.handle(2)
        is_handle = (
            watched is root_handle
            or watched is media_handle
            or watched is dock_handle
            or watched is ai_handle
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
        if watched is self._page and event.type() is QEvent.Type.Show:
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
            elif was_user_drag and handle is ai_handle:
                self._finish_ai_splitter_drag(changed=changed)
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
            if was_user_drag and handle is not ai_handle and changed:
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
