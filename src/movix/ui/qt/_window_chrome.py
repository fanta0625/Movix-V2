"""Private Qt Window Chrome for the single Movix workspace window."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import sys
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QAction, QCursor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QLabel,
    QMenu,
    QApplication,
    QPlainTextEdit,
    QSizePolicy,
    QStyle,
    QTabBar,
    QTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ._workspace_icons import _WorkspaceIcon, workspace_icon
from ._windows_dwm_corner import (
    _DWMWCP_DONOTROUND,
    _DWMWCP_ROUND,
    _WindowsDwmRoundCornerAdapter,
)
from ._windows_window_style import _WindowsResizableStyleAdapter
from ._windows_window_state import _WindowsShowStateAdapter

if TYPE_CHECKING:
    from .product_shell import WorkspaceWindow


class _WindowTitleBar(QFrame):
    """The fixed-height titlebar projection and window command surface."""

    _HEIGHT = 40
    _BUTTON_SIZE = 40

    def __init__(
        self,
        window: WorkspaceWindow,
        actions: Mapping[str, QAction],
        parent: QWidget,
        *,
        toggle_maximized_callback: Callable[[], object],
        restore_callback: Callable[[], object],
        fullscreen_restore_callback: Callable[[bool], None],
        shortcut_reference: QAction | None = None,
        history_action: QAction | None = None,
        task_layout_actions: Mapping[str, QAction] | None = None,
        restore_layout_action: QAction | None = None,
    ) -> None:
        super().__init__(parent)
        self._window = window
        self.setObjectName("movix-window-titlebar")
        self.setFixedHeight(self._HEIGHT)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._brand_mark = QFrame(self)
        self._brand_mark.setObjectName("movix-window-brand-mark")
        self._brand_mark.setFrameShape(QFrame.Shape.NoFrame)
        self._brand_mark.setFixedSize(16, 16)
        self._brand_mark.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._brand = QLabel("Movix", self)
        self._brand.setObjectName("movix-window-brand")
        self._brand.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._brand.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._product_menu_button = QToolButton(self)
        self._product_menu_button.setObjectName("movix-product-menu-button")
        self._product_menu_button.setFixedSize(self._BUTTON_SIZE, self._BUTTON_SIZE)
        self._product_menu_button.setText("☰")
        self._product_menu_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        menu_label = self.tr("Menu")
        self._product_menu_button.setAccessibleName(menu_label)
        self._product_menu_button.setToolTip(menu_label)
        self._product_menu_button.setStatusTip(menu_label)
        self._product_menu_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._product_menu_button.setAutoRaise(True)
        self._product_menu_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.MenuButtonPopup
        )
        self._product_menu_button.setArrowType(Qt.ArrowType.NoArrow)

        self._project_title = QLabel("Movix", self)
        self._project_title.setObjectName("movix-window-project-title")
        self._project_title.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._project_title.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._project_title.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self._project_title.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )

        self._save_status = QLabel(self)
        self._save_status.setObjectName("movix-window-save-status")
        self._save_status.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._save_status.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._save_status.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )
        self._save_status.setVisible(False)

        self._title_box = QWidget(self)
        self._title_box.setObjectName("movix-window-title-box")
        box_layout = QHBoxLayout(self._title_box)
        box_layout.setContentsMargins(8, 0, 10, 0)
        box_layout.setSpacing(6)
        box_layout.addWidget(self._save_status)
        box_layout.addWidget(self._project_title)

        self._export_action = actions["export"]
        self._export_button = QToolButton(self)
        self._export_button.setObjectName("movix-window-export-button")
        self._export_button.setText(self.tr("Export"))
        self._export_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        self._export_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._export_button.setAutoRaise(True)
        self._export_button.setAccessibleName(self.tr("Export"))
        self._export_button.clicked.connect(self._export_action.trigger)
        self._export_action.changed.connect(self._sync_export_button_state)
        self._sync_export_button_state()

        self._drag_surface = QWidget(self)
        self._drag_surface.setObjectName("movix-window-drag-surface")
        self._drag_surface.setProperty("movixDragSurface", True)
        self._drag_surface.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._drag_surface.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )

        self._minimize_button = self._make_button(
            _WorkspaceIcon.WINDOW_MINIMIZE,
            self.tr("Minimize window"),
            self.tr("Minimize window"),
            "movix-window-minimize-button",
        )
        self._maximize_button = self._make_button(
            _WorkspaceIcon.WINDOW_MAXIMIZE,
            self.tr("Maximize window"),
            self.tr("Maximize window"),
            "movix-window-maximize-button",
        )
        self._close_button = self._make_button(
            _WorkspaceIcon.WINDOW_CLOSE,
            self.tr("Close window"),
            self.tr("Close window"),
            "movix-window-close-button",
        )
        self._close_button.clicked.connect(self._on_close_clicked)
        self._minimize_button.clicked.connect(self._window.showMinimized)
        self._maximize_button.clicked.connect(toggle_maximized_callback)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._brand)
        row.addSpacing(6)
        row.addWidget(self._brand_mark)
        row.addSpacing(6)
        row.addWidget(self._product_menu_button)
        row.addSpacing(8)
        row.addWidget(self._title_box)
        row.addWidget(self._drag_surface, 1)
        row.addWidget(self._export_button)
        row.addSpacing(8)
        row.addWidget(self._minimize_button)
        row.addWidget(self._maximize_button)
        row.addWidget(self._close_button)
        layout.addLayout(row)

        self._product_menu = QMenu(self)
        self._product_menu.setObjectName("movix-product-menu")
        self._product_menu.setTitle(self.tr("Product Menu"))
        self._file_menu = self._product_menu.addMenu(self.tr("&File"))
        for key in (
            "new",
            "open",
            "import_media",
            "save",
            "save_as",
            "export",
            "close",
            "exit",
        ):
            self._file_menu.addAction(actions[key])
        self._edit_menu = self._product_menu.addMenu(self.tr("&Edit"))
        if history_action is not None:
            self._edit_menu.addAction(history_action)
            self._edit_menu.addSeparator()
        for key in (
            "undo",
            "redo",
            "copy",
            "paste",
            "duplicate",
            "delete",
            "split",
            "detach",
            "mute_audio",
            "add_video_track",
            "add_audio_track",
        ):
            self._edit_menu.addAction(actions[key])
        # The submenu is reached through its own menu action: holding a second
        # Python wrapper for the same owned QMenu is fragile when another
        # caller also resolves ``action.menu()``.
        self._workspace_menu_action: QAction | None = None
        if task_layout_actions:
            workspace_menu = QMenu(self.tr("&Workspace"), self._product_menu)
            workspace_menu.setObjectName("movix-workspace-layout-menu")
            self._product_menu.addMenu(workspace_menu)
            self._workspace_menu_action = workspace_menu.menuAction()
            for key in ("edit", "color", "audio", "delivery"):
                action = task_layout_actions.get(key)
                if action is not None:
                    workspace_menu.addAction(action)
            if restore_layout_action is not None:
                workspace_menu.addSeparator()
                workspace_menu.addAction(restore_layout_action)
        self._product_menu.addSeparator()
        self._product_menu.addAction(actions["recovery"])
        self._product_menu.addAction(actions["diagnostics"])
        self._shortcut_reference_action = shortcut_reference
        if shortcut_reference is not None:
            self._product_menu.addAction(shortcut_reference)

        self._system_window_menu = QMenu(self)
        self._system_window_menu.setObjectName("movix-system-window-menu")
        self._system_window_menu.setTitle(self.tr("Window"))
        self._minimize_action = self._system_window_menu.addAction(
            self.tr("Minimize window")
        )
        self._minimize_action.setIcon(
            workspace_icon(_WorkspaceIcon.WINDOW_MINIMIZE, self.palette())
        )
        self._minimize_action.triggered.connect(self._window.showMinimized)
        self._maximize_action = self._system_window_menu.addAction(
            self.tr("Maximize window")
        )
        self._maximize_action.setIcon(
            workspace_icon(_WorkspaceIcon.WINDOW_MAXIMIZE, self.palette())
        )
        self._maximize_action.triggered.connect(toggle_maximized_callback)
        self._restore_action = self._system_window_menu.addAction(
            self.tr("Restore window")
        )
        self._restore_action.setIcon(
            workspace_icon(_WorkspaceIcon.WINDOW_RESTORE, self.palette())
        )
        self._restore_action.triggered.connect(restore_callback)
        self._system_window_menu.addSeparator()
        self._close_action = self._system_window_menu.addAction(
            self.tr("Close window")
        )
        self._close_action.setIcon(
            workspace_icon(_WorkspaceIcon.WINDOW_CLOSE, self.palette())
        )
        self._close_action.triggered.connect(self._on_close_clicked)

        self._product_menu_focus: QWidget | None = None
        self._system_menu_focus: QWidget | None = None
        self._last_non_fullscreen_maximized = False
        self._fullscreen_restore_callback = fullscreen_restore_callback
        self._was_fullscreen = False
        self._fullscreen_escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), window)
        self._fullscreen_escape.setContext(
            Qt.ShortcutContext.WindowShortcut
        )
        self._fullscreen_escape.activated.connect(self._restore_from_fullscreen)
        self._product_menu_shortcut = QShortcut(QKeySequence("Alt+M"), window)
        self._product_menu_shortcut.setObjectName("movix-product-menu-shortcut")
        self._product_menu_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._product_menu_shortcut.activated.connect(self._show_product_menu)
        self._system_window_menu_shortcut = QShortcut(
            QKeySequence("Alt+Space"), window
        )
        self._system_window_menu_shortcut.setObjectName(
            "movix-system-window-menu-shortcut"
        )
        self._system_window_menu_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._system_window_menu_shortcut.activated.connect(
            self._show_system_window_menu
        )
        # Keep the old private test seam as an alias; the visible button is gone.
        self._window_menu_shortcut = self._system_window_menu_shortcut
        self._product_menu_button.setMenu(self._product_menu)
        self._product_menu_button.pressed.connect(self._capture_product_menu_focus)
        self._product_menu_button.clicked.connect(self._show_product_menu)
        self._product_menu.aboutToShow.connect(self._on_product_menu_about_to_show)
        self._product_menu.aboutToHide.connect(self._restore_product_menu_focus)
        self._system_window_menu.aboutToShow.connect(self._sync_menu_state)
        self._system_window_menu.aboutToHide.connect(self._restore_system_menu_focus)
        self._sync_menu_state()

    @property
    def project_title(self) -> QLabel:
        return self._project_title

    @property
    def brand(self) -> QLabel:
        return self._brand

    @property
    def drag_surface(self) -> QWidget:
        return self._drag_surface

    @property
    def save_status(self) -> QLabel:
        return self._save_status

    @property
    def export_button(self) -> QToolButton:
        return self._export_button

    @property
    def menu_button(self) -> QToolButton:
        return self._product_menu_button

    @property
    def product_menu_button(self) -> QToolButton:
        return self._product_menu_button

    @property
    def minimize_button(self) -> QToolButton:
        return self._minimize_button

    @property
    def maximize_button(self) -> QToolButton:
        return self._maximize_button

    @property
    def close_button(self) -> QToolButton:
        return self._close_button

    @property
    def window_menu(self) -> QMenu:
        return self._system_window_menu

    @property
    def system_window_menu(self) -> QMenu:
        return self._system_window_menu

    @property
    def product_menu(self) -> QMenu:
        return self._product_menu

    @property
    def file_menu(self) -> QMenu:
        return self._file_menu

    @property
    def edit_menu(self) -> QMenu:
        return self._edit_menu

    @property
    def workspace_menu(self) -> QMenu | None:
        action = self._workspace_menu_action
        return None if action is None else action.menu()

    def _make_button(
        self,
        icon_kind: _WorkspaceIcon,
        accessible_name: str,
        tool_tip: str,
        object_name: str,
    ) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName(object_name)
        button.setFixedSize(self._BUTTON_SIZE, self._BUTTON_SIZE)
        button.setIcon(workspace_icon(icon_kind, self.palette()))
        icon_size = button.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize)
        button.setIconSize(QSize(icon_size, icon_size))
        button.setAccessibleName(accessible_name)
        button.setToolTip(tool_tip)
        button.setStatusTip(tool_tip)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setAutoRaise(True)
        return button

    def _on_close_clicked(self) -> None:
        self._window.close()

    def _sync_export_button_state(self) -> None:
        action = self._export_action
        label = self.tr("Export")
        self._export_button.setEnabled(action.isEnabled())
        self._export_button.setVisible(action.isVisible())
        tip = action.toolTip() or label
        self._export_button.setToolTip(tip)
        self._export_button.setStatusTip(action.statusTip() or tip)

    def _menu_open_allowed(self) -> bool:
        application = QApplication.instance()
        return (
            not self._window.isFullScreen()
            and not self._window.isMinimized()
            and application is not None
            and application.activeModalWidget() is None
        )

    def _focus_is_legal(self, widget: QWidget | None) -> bool:
        if widget is None:
            return False
        application = QApplication.instance()
        try:
            return (
                application is not None
                and application.activeModalWidget() is None
                and not self._window.isFullScreen()
                and not self._window.isMinimized()
                and widget.window() is self._window
                and widget.isVisible()
                and widget.isEnabled()
                and widget.focusPolicy() is not Qt.FocusPolicy.NoFocus
            )
        except RuntimeError:
            return False

    def _capture_focus(self) -> QWidget | None:
        focus = QApplication.focusWidget()
        return focus if self._focus_is_legal(focus) else None

    def _capture_product_menu_focus(self) -> None:
        if self._product_menu_focus is None:
            self._product_menu_focus = self._capture_focus()

    def diagnostics_focus_target(self) -> QWidget | None:
        """Return the content focus captured before the Product Menu opened."""

        return self._product_menu_focus or self._capture_focus()

    def _on_product_menu_about_to_show(self) -> None:
        if not self._menu_open_allowed():
            self._product_menu.hide()
            return
        self._capture_product_menu_focus()

    def _restore_product_menu_focus(self) -> None:
        focus = self._product_menu_focus
        self._product_menu_focus = None
        if self._focus_is_legal(focus):
            focus.setFocus(Qt.FocusReason.OtherFocusReason)

    def _capture_system_menu_focus(self) -> None:
        self._system_menu_focus = self._capture_focus()

    def _restore_system_menu_focus(self) -> None:
        focus = self._system_menu_focus
        self._system_menu_focus = None
        if self._focus_is_legal(focus):
            focus.setFocus(Qt.FocusReason.OtherFocusReason)

    def _show_product_menu(self) -> None:
        if (
            not self._menu_open_allowed()
            or self._product_menu.isVisible()
            or self._system_window_menu.isVisible()
        ):
            return
        self._capture_product_menu_focus()
        self._product_menu.popup(
            self._product_menu_button.mapToGlobal(
                self._product_menu_button.rect().bottomLeft()
            )
        )

    def _show_system_window_menu(self, position: QPoint | None = None) -> None:
        if (
            not self._menu_open_allowed()
            or self._system_window_menu.isVisible()
            or self._product_menu.isVisible()
        ):
            return
        self._sync_menu_state()
        self._capture_system_menu_focus()
        if position is None:
            position = self._titlebar_position_below_left()
        self._system_window_menu.popup(position)

    def _show_window_menu(self) -> None:
        self._show_system_window_menu()

    def _titlebar_position_below_left(self) -> QPoint:
        return self.mapToGlobal(QPoint(0, self.height()))

    def _sync_menu_state(self) -> None:
        maximized = self._window.isMaximized()
        minimized = self._window.isMinimized()
        fullscreen = self._window.isFullScreen()
        modal = QApplication.activeModalWidget() is not None
        enabled = not fullscreen and not minimized and not modal
        self._product_menu_button.setEnabled(enabled)
        self._product_menu.setEnabled(enabled)
        self._minimize_button.setEnabled(not fullscreen and not modal)
        self._maximize_button.setEnabled(enabled)
        self._close_button.setEnabled(not fullscreen and not modal)
        self._system_window_menu.setEnabled(enabled)
        self._minimize_action.setEnabled(not fullscreen and not modal)
        self._maximize_action.setVisible(not maximized)
        self._maximize_action.setEnabled(enabled)
        self._restore_action.setVisible(maximized)
        self._restore_action.setEnabled(enabled)
        self._close_action.setEnabled(not fullscreen and not modal)
        if maximized:
            self._maximize_button.setIcon(
                workspace_icon(_WorkspaceIcon.WINDOW_RESTORE, self.palette())
            )
            restore_label = self.tr("Restore window")
            self._maximize_button.setAccessibleName(restore_label)
            self._maximize_button.setToolTip(restore_label)
            self._maximize_button.setStatusTip(restore_label)
            self._maximize_action.setText(restore_label)
            self._maximize_action.setIcon(
                workspace_icon(_WorkspaceIcon.WINDOW_RESTORE, self.palette())
            )
        else:
            self._maximize_button.setIcon(
                workspace_icon(_WorkspaceIcon.WINDOW_MAXIMIZE, self.palette())
            )
            maximize_label = self.tr("Maximize window")
            self._maximize_button.setAccessibleName(maximize_label)
            self._maximize_button.setToolTip(maximize_label)
            self._maximize_button.setStatusTip(maximize_label)
            self._maximize_action.setText(maximize_label)
            self._maximize_action.setIcon(
                workspace_icon(_WorkspaceIcon.WINDOW_MAXIMIZE, self.palette())
            )
        self.setProperty(
            "movixWindowState",
            "fullscreen"
            if fullscreen
            else "minimized"
            if minimized
            else "maximized"
            if maximized
            else "normal",
        )
        self._system_window_menu.setProperty(
            "movixWindowState",
            self.property("movixWindowState"),
        )

    def set_project_projection(
        self,
        title: str,
        *,
        dirty: bool,
        has_project: bool = True,
        attention: bool = False,
    ) -> None:
        self._project_title.setText(title)
        self._project_title.setToolTip(title)
        self._project_title.setAccessibleName(title)
        self._project_title.setProperty("movixDirty", dirty)
        self._project_title.style().unpolish(self._project_title)
        self._project_title.style().polish(self._project_title)
        self._save_status.setVisible(has_project)
        if attention:
            save_text = self.tr("Save failed - unsaved changes remain")
        elif dirty:
            save_text = self.tr("Unsaved changes")
        else:
            save_text = self.tr("Saved")
        self._save_status.setText(save_text)
        self._save_status.setProperty("movixDirty", dirty)
        self._save_status.setProperty("movixAttention", attention)
        self._save_status.style().unpolish(self._save_status)
        self._save_status.style().polish(self._save_status)

    def sync_window_state(self) -> None:
        fullscreen = self._window.isFullScreen()
        if fullscreen and not self._was_fullscreen:
            self._was_fullscreen = True
            self.setVisible(False)
        elif not fullscreen and self._was_fullscreen:
            self._was_fullscreen = False
            self.setVisible(True)
        if not fullscreen:
            self._last_non_fullscreen_maximized = self._window.isMaximized()
        self._sync_menu_state()

    @property
    def is_fullscreen(self) -> bool:
        return self._was_fullscreen

    def _restore_from_fullscreen(self) -> None:
        if not self._window.isFullScreen():
            return
        if QApplication.activeModalWidget() is not None:
            return
        self._fullscreen_restore_callback(self._last_non_fullscreen_maximized)


class _WindowChrome(QWidget):
    """Private titlebar shell shared by Welcome and Editor pages."""

    _RESIZE_HIT_ZONE = 8
    _HIT_TEST_REFRESH_EVENTS = frozenset(
        {
            QEvent.Type.DevicePixelRatioChange,
            QEvent.Type.FontChange,
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.ScreenChangeInternal,
            QEvent.Type.Show,
            QEvent.Type.StyleChange,
            QEvent.Type.WindowStateChange,
        }
    )

    def __init__(
        self,
        window: WorkspaceWindow,
        actions: Mapping[str, QAction],
        parent: QWidget | None = None,
        *,
        shortcut_reference: QAction | None = None,
        history_action: QAction | None = None,
        task_layout_actions: Mapping[str, QAction] | None = None,
        restore_layout_action: QAction | None = None,
    ) -> None:
        super().__init__(parent or window)
        self._window = window
        self._window_state_adapter = _WindowsShowStateAdapter()
        self.setObjectName("movix-window-chrome")
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._titlebar = _WindowTitleBar(
            window,
            actions,
            self,
            toggle_maximized_callback=self._toggle_maximized,
            restore_callback=self._request_restore,
            fullscreen_restore_callback=self._restore_from_fullscreen,
            shortcut_reference=shortcut_reference,
            history_action=history_action,
            task_layout_actions=task_layout_actions,
            restore_layout_action=restore_layout_action,
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._titlebar)

        application = QApplication.instance()
        if application is None:
            raise RuntimeError("QApplication must exist before Window Chrome")
        self._connected_window_handle = None
        self._native_configuration_active = False
        self._window_style_adapter = _WindowsResizableStyleAdapter()
        self._dwm_corner_adapter = _WindowsDwmRoundCornerAdapter()
        application.installEventFilter(self)
        self._connect_window_handle()

    @property
    def titlebar(self) -> _WindowTitleBar:
        return self._titlebar

    @property
    def product_menu(self) -> QMenu:
        return self._titlebar.product_menu

    @property
    def file_menu(self) -> QMenu:
        return self._titlebar.file_menu

    @property
    def edit_menu(self) -> QMenu:
        return self._titlebar.edit_menu

    @property
    def workspace_menu(self) -> QMenu | None:
        return self._titlebar.workspace_menu

    def set_project_projection(
        self,
        title: str,
        *,
        dirty: bool,
        has_project: bool = True,
        attention: bool = False,
    ) -> None:
        self._titlebar.set_project_projection(
            title,
            dirty=dirty,
            has_project=has_project,
            attention=attention,
        )

    def eventFilter(self, watched, event: QEvent) -> bool:
        if watched is self._connected_window_handle:
            if event.type() in self._HIT_TEST_REFRESH_EVENTS:
                self._clear_resize_cursor()
                self._connect_window_handle()
            return False
        try:
            if not self._belongs_to_window(watched):
                return False
        except RuntimeError:
            # Qt can deliver the final deferred-delete event after the
            # WorkspaceWindow C++ object has gone away.
            return False

        event_type = event.type()
        if watched is self._window and event_type is QEvent.Type.WinIdChange:
            self._connect_window_handle()
            self._apply_native_window_configuration()
        if event_type is QEvent.Type.MouseMove:
            self._project_resize_cursor(watched, event.globalPosition().toPoint())
            return False
        if event_type is QEvent.Type.Leave:
            self._clear_resize_cursor()
            return False
        if event_type is QEvent.Type.MouseButtonPress:
            if event.button() is Qt.MouseButton.RightButton:
                if (
                    self._is_titlebar_noninteractive_widget(watched)
                    and not self._resize_edges_for_global_position(
                        event.globalPosition().toPoint(), watched
                    )
                ):
                    self._titlebar._show_system_window_menu(
                        event.globalPosition().toPoint()
                    )
                    return True
                return False
            if event.button() is not Qt.MouseButton.LeftButton:
                return False
            edges = self._resize_edges_for_global_position(
                event.globalPosition().toPoint(), watched
            )
            if edges:
                self._start_system_resize(edges)
                return True
            if watched is self._titlebar.drag_surface:
                self._start_system_move()
                return True
            return False
        if event_type is QEvent.Type.MouseButtonDblClick:
            if event.button() is not Qt.MouseButton.LeftButton:
                return False
            if (
                watched is self._titlebar.drag_surface
                and not self._resize_edges_for_global_position(
                    event.globalPosition().toPoint(), watched
                )
            ):
                self._toggle_maximized()
                return True
            return False
        if event_type in self._HIT_TEST_REFRESH_EVENTS:
            self._clear_resize_cursor()
            self._connect_window_handle()
        return False

    def sync_window_state(self) -> None:
        active = self._window.isActiveWindow()
        self.setProperty("movixWindowActive", active)
        self._titlebar.setProperty("movixWindowActive", active)
        self._titlebar.system_window_menu.setProperty("movixWindowActive", active)
        self._titlebar.product_menu.setProperty("movixWindowActive", active)
        self._titlebar.sync_window_state()
        self._clear_resize_cursor()
        self.setVisible(not self._titlebar.is_fullscreen)
        self._apply_native_window_configuration()

    def _connect_window_handle(self) -> None:
        handle = self._window.windowHandle()
        if handle is None or handle is self._connected_window_handle:
            return
        self._connected_window_handle = handle
        handle.installEventFilter(self)
        handle.screenChanged.connect(self._on_screen_changed)

    def _apply_native_window_configuration(self) -> None:
        if self._native_configuration_active:
            return
        self._native_configuration_active = True
        try:
            hwnd = self._native_hwnd()
            self._window_style_adapter.apply(hwnd)
            preference = self._current_dwm_corner_preference()
            if preference is not None:
                self._dwm_corner_adapter.apply(hwnd, preference)
        except Exception:
            # Native capability failure must not affect the Qt event stack.
            return
        finally:
            self._native_configuration_active = False

    def _current_dwm_corner_preference(self) -> int | None:
        if self._window.isMinimized():
            return None
        if self._window.isMaximized() or self._window.isFullScreen():
            return _DWMWCP_DONOTROUND
        return _DWMWCP_ROUND

    def _native_hwnd(self) -> int:
        handle = self._window.windowHandle()
        return 0 if handle is None else int(handle.winId())

    def _on_screen_changed(self, _screen) -> None:
        self._clear_resize_cursor()

    def _belongs_to_window(self, watched) -> bool:
        try:
            self._window.windowHandle()
        except RuntimeError:
            return False
        if not isinstance(watched, QWidget):
            return False
        try:
            return watched.window() is self._window
        except RuntimeError:
            return False

    def _window_is_restored(self) -> bool:
        return not (
            self._window.isMaximized()
            or self._window.isMinimized()
            or self._window.isFullScreen()
        )

    def _window_can_interact(self) -> bool:
        application = QApplication.instance()
        return (
            self._window_is_restored()
            and application is not None
            and application.activeModalWidget() is None
        )

    def _resize_edges_for_global_position(
        self,
        global_position: QPoint,
        watched: QWidget,
    ) -> Qt.Edge:
        if not self._window_can_interact():
            return Qt.Edge(0)
        position = self._window.mapFromGlobal(global_position)
        width = self._window.width()
        height = self._window.height()
        if not (0 <= position.x() < width and 0 <= position.y() < height):
            return Qt.Edge(0)

        zone = self._RESIZE_HIT_ZONE
        left = position.x() < zone
        right = position.x() >= width - zone
        top = position.y() < zone
        bottom = position.y() >= height - zone

        # Corner checks are intentionally composed before single-edge checks.
        if top and left:
            return Qt.Edge.TopEdge | Qt.Edge.LeftEdge
        if top and right:
            return Qt.Edge.TopEdge | Qt.Edge.RightEdge
        if bottom and left:
            return Qt.Edge.BottomEdge | Qt.Edge.LeftEdge
        if bottom and right:
            return Qt.Edge.BottomEdge | Qt.Edge.RightEdge
        if top:
            return Qt.Edge.TopEdge
        if bottom:
            return Qt.Edge.BottomEdge
        if left:
            return Qt.Edge.LeftEdge
        if right:
            return Qt.Edge.RightEdge
        return Qt.Edge(0)

    def _is_interactive_widget(self, widget: QWidget) -> bool:
        current: QWidget | None = widget
        interactive_types = (
            QAbstractButton,
            QAbstractItemView,
            QAbstractSpinBox,
            QComboBox,
            QLineEdit,
            QPlainTextEdit,
            QTabBar,
            QTextEdit,
            QToolBar,
        )
        while current is not None and current is not self._window:
            if current is self._titlebar.drag_surface:
                return False
            if current.property("movixInteractive") is True:
                return True
            if isinstance(current, interactive_types):
                return True
            if current.focusPolicy() is not Qt.FocusPolicy.NoFocus:
                return True
            current = current.parentWidget()
        return False

    def _is_titlebar_noninteractive_widget(self, widget: QWidget) -> bool:
        current: QWidget | None = widget
        while current is not None and current is not self._window:
            if current is self._titlebar:
                return not self._is_interactive_widget(widget)
            current = current.parentWidget()
        return False

    def _project_resize_cursor(self, watched: QWidget, global_position: QPoint) -> None:
        edges = self._resize_edges_for_global_position(global_position, watched)
        if not edges:
            self._clear_resize_cursor()
            return
        horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if horizontal and vertical:
            # The explicit corner mapping keeps the projection independent of
            # platform cursor theme naming.
            if edges in {
                Qt.Edge.TopEdge | Qt.Edge.LeftEdge,
                Qt.Edge.BottomEdge | Qt.Edge.RightEdge,
            }:
                diagonal = Qt.CursorShape.SizeFDiagCursor
            else:
                diagonal = Qt.CursorShape.SizeBDiagCursor
            self._window.setCursor(QCursor(diagonal))
        elif horizontal:
            self._window.setCursor(QCursor(Qt.CursorShape.SizeHorCursor))
        elif vertical:
            self._window.setCursor(QCursor(Qt.CursorShape.SizeVerCursor))

    def _clear_resize_cursor(self) -> None:
        self._window.unsetCursor()

    def _start_system_move(self) -> bool:
        if not self._window_can_interact():
            return False
        handle = self._window.windowHandle()
        if handle is None:
            return False
        return bool(handle.startSystemMove())

    def _start_system_resize(self, edges: Qt.Edge) -> bool:
        if not self._window_can_interact() or not edges:
            return False
        handle = self._window.windowHandle()
        if handle is None:
            return False
        return bool(handle.startSystemResize(edges))

    def _toggle_maximized(self) -> None:
        if self._window.isMaximized():
            self._request_restore()
        else:
            self._request_maximize()

    def _request_maximize(self, *, fullscreen_exit: bool = False) -> bool:
        if not self._window_state_command_allowed(fullscreen_exit=fullscreen_exit):
            return False
        if self._native_show_state_enabled():
            return self._window_state_adapter.maximize(self._native_hwnd())
        self._window.showMaximized()
        return True

    def _request_restore(self, *, fullscreen_exit: bool = False) -> bool:
        if not self._window_state_command_allowed(fullscreen_exit=fullscreen_exit):
            return False
        if self._native_show_state_enabled():
            return self._window_state_adapter.restore(self._native_hwnd())
        self._window.showNormal()
        return True

    def _restore_from_fullscreen(self, restore_maximized: bool) -> None:
        if restore_maximized:
            self._request_maximize(fullscreen_exit=True)
        else:
            self._request_restore(fullscreen_exit=True)

    def _window_state_command_allowed(self, *, fullscreen_exit: bool) -> bool:
        application = QApplication.instance()
        return (
            application is not None
            and application.activeModalWidget() is None
            and not self._window.isMinimized()
            and (fullscreen_exit or not self._window.isFullScreen())
        )

    def _native_show_state_enabled(self) -> bool:
        return sys.platform == "win32" and QGuiApplication.platformName() == "windows"
