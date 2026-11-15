"""Private Workspace assistant presentation: entry, window and sidebar host.

The assistant has no runtime. It owns one session-local draft and one set of
local writing suggestions; suggestions only fill that draft, and the Send
entry stays disabled because no AI execution path exists in this build.

One panel instance is reused for both presentations. Moving between the
floating window and the left sidebar therefore keeps the draft, the scroll
position and every control state. The same module owns the one floating entry
of a tab, its non-modal window and the sidebar host that moves the panel
between them. Nothing here touches Project, history, dirty, revision, recovery
or Export, and no presentation state is persisted.
"""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPainter, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QStyle,
    QStyleOption,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ._workspace_icons import _WorkspaceIcon, workspace_icon


class _AssistantPresentation(Enum):
    """Where the one assistant panel is currently projected."""

    HIDDEN = "hidden"
    WINDOW = "window"
    SIDEBAR = "sidebar"


#: Style-sheet property that marks the presentation touching the window frame.
_FLOATING_FRAME_PROPERTY = "assistantFloating"


class _WorkspaceAssistantPanel(QWidget):
    """The single assistant surface, shared by both presentations.

    The panel never decides where it lives; the host moves it and tells it how
    to label the presentation switch.
    """

    sidebar_requested = Signal()
    window_requested = Signal()
    collapse_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-panel")
        self.setMinimumWidth(0)
        self._presentation = _AssistantPresentation.SIDEBAR

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = QFrame(self)
        self.header.setObjectName("movix-assistant-header")
        self.header.setFixedHeight(36)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(10, 0, 6, 0)
        header_layout.setSpacing(6)
        self.title = QLabel(self.tr("Movix Assistant"), self.header)
        self.title.setObjectName("movix-assistant-title")
        # The title bar is the drag surface; the label must not swallow the
        # pointer press that starts moving the floating window.
        self.title.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )
        # The header must not force a wide sidebar: the title yields first, so
        # the mode and collapse entries stay reachable at the minimum width.
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        # Only the floating presentation touches the rounded outer frame, so
        # the header rounds its own top corners there and stays square while
        # the same panel is a flush sidebar column.
        self.header.setProperty(_FLOATING_FRAME_PROPERTY, False)
        self.mode_button = QToolButton(self.header)
        self.mode_button.setObjectName("movix-assistant-mode-toggle")
        self.mode_button.setAutoRaise(True)
        self.mode_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.mode_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        self.mode_button.clicked.connect(self._request_mode_change)
        self.collapse_button = QToolButton(self.header)
        self.collapse_button.setObjectName("movix-assistant-collapse")
        self.collapse_button.setText("✕")
        self.collapse_button.setAutoRaise(True)
        self.collapse_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.collapse_button.setFixedSize(26, 26)
        self.collapse_button.clicked.connect(
            self.collapse_requested.emit
        )
        header_layout.addWidget(self.title, 1)
        header_layout.addWidget(self.mode_button)
        header_layout.addWidget(self.collapse_button)

        self.body = QScrollArea(self)
        self.body.setObjectName("movix-assistant-body")
        self.body.setWidgetResizable(True)
        self.body.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        # The body is inside the panel frame: its own rectangle must never add
        # a second outline around the assistant.
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget(self.body)
        content.setObjectName("movix-assistant-content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(14, 14, 14, 12)
        content_layout.setSpacing(10)
        self.welcome = QLabel(self.tr("Plan the edit in words."), content)
        self.welcome.setObjectName("movix-assistant-welcome")
        self.welcome.setWordWrap(True)
        self.intro = QLabel(
            self.tr(
                "AI editing is not connected yet. Keep ideas and notes here; "
                "nothing is sent, and your Project stays untouched."
            ),
            content,
        )
        self.intro.setObjectName("movix-assistant-intro")
        self.intro.setWordWrap(True)
        self.suggestions_title = QLabel(
            self.tr("Writing ideas"),
            content,
        )
        self.suggestions_title.setObjectName(
            "movix-assistant-suggestions-title"
        )
        content_layout.addWidget(self.welcome)
        content_layout.addWidget(self.intro)
        content_layout.addWidget(self.suggestions_title)
        # Suggestion copy is a UI writing aid only. Activating one writes the
        # draft and never dispatches a task, command or AI request.
        suggestions = (
            (
                self.tr("Highlight reel"),
                self.tr("Turn these clips into a short highlight reel."),
            ),
            (
                self.tr("Opening hook"),
                self.tr("Suggest a tighter three-second opening hook."),
            ),
            (
                self.tr("Subtitle pass"),
                self.tr("Describe the subtitles this sequence needs."),
            ),
        )
        self.suggestion_buttons: list[QToolButton] = []
        for index, (label, suggestion) in enumerate(suggestions):
            button = QToolButton(content)
            button.setObjectName(f"movix-assistant-suggestion-{index}")
            button.setProperty("assistantSuggestion", True)
            button.setText(label)
            button.setToolTip(suggestion)
            button.setAccessibleName(label)
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextOnly
            )
            button.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(
                lambda _checked=False, text=suggestion: self._apply_suggestion(
                    text
                )
            )
            self.suggestion_buttons.append(button)
            content_layout.addWidget(button)
        content_layout.addStretch(1)
        self.body.setWidget(content)

        self.footer = QWidget(self)
        self.footer.setObjectName("movix-assistant-footer")
        footer_layout = QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(12, 10, 12, 10)
        footer_layout.setSpacing(6)
        self.draft = QPlainTextEdit(self.footer)
        self.draft.setObjectName("movix-assistant-draft")
        self.draft.setPlaceholderText(
            self.tr("Describe the edit you want…")
        )
        self.draft.setAccessibleName(self.tr("Assistant draft"))
        self.draft.setFixedHeight(72)
        self.draft.setTabChangesFocus(True)
        self.status = QLabel(self.footer)
        self.status.setObjectName("movix-assistant-status")
        self.status.setText(
            self.tr(
                "AI editing is not connected, so Send stays disabled."
            )
        )
        self.status.setWordWrap(True)
        self.send_button = QPushButton(self.tr("Send"), self.footer)
        self.send_button.setObjectName("movix-assistant-send")
        self.send_button.setEnabled(False)
        self.send_button.setAccessibleName(self.tr("Send"))
        self.send_button.setToolTip(
            self.tr("AI editing is not connected in this build.")
        )
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(6)
        action_row.addWidget(self.status, 1)
        action_row.addWidget(self.send_button)
        footer_layout.addWidget(self.draft)
        footer_layout.addLayout(action_row)

        # One restrained inline notice band. It is the visible answer when an
        # explicit presentation request cannot be honoured, and it never covers
        # the draft or the header controls.
        self.notice = QLabel(self)
        self.notice.setObjectName("movix-assistant-notice")
        self.notice.setWordWrap(True)
        self.notice.setVisible(False)

        root.addWidget(self.header)
        root.addWidget(self.notice)
        root.addWidget(self.body, 1)
        root.addWidget(self.footer)
        self._apply_presentation_copy()

    def set_presentation(self, presentation: _AssistantPresentation) -> None:
        """Label the mode switch for the presentation the panel is shown in."""

        if presentation is self._presentation:
            return
        self._presentation = presentation
        self._apply_presentation_copy()
        self._apply_frame_rounding()

    def show_notice(self, text: str) -> None:
        """Show one translated explanation above the assistant body."""

        self.notice.setText(text)
        self.notice.setVisible(True)

    def clear_notice(self) -> None:
        self.notice.clear()
        self.notice.setVisible(False)

    def _apply_frame_rounding(self) -> None:
        floating = self._presentation is _AssistantPresentation.WINDOW
        if bool(self.header.property(_FLOATING_FRAME_PROPERTY)) is floating:
            return
        self.header.setProperty(_FLOATING_FRAME_PROPERTY, floating)
        style = self.header.style()
        style.unpolish(self.header)
        style.polish(self.header)
        self.header.update()

    def _apply_suggestion(self, suggestion: str) -> None:
        """Fill the draft with one suggestion; never start a task."""

        existing = self.draft.toPlainText().strip()
        text = self.tr(suggestion)
        self.draft.setPlainText(text if not existing else f"{existing}\n{text}")
        self.draft.moveCursor(QTextCursor.MoveOperation.End)

    def _request_mode_change(self) -> None:
        if self._presentation is _AssistantPresentation.WINDOW:
            self.sidebar_requested.emit()
        else:
            self.window_requested.emit()

    def _apply_presentation_copy(self) -> None:
        floating = self._presentation is _AssistantPresentation.WINDOW
        text = self.tr("Sidebar") if floating else self.tr("Window")
        action = (
            self.tr("Open in Sidebar")
            if floating
            else self.tr("Open in Window")
        )
        self.mode_button.setText(text)
        self.mode_button.setToolTip(action)
        self.mode_button.setStatusTip(action)
        self.mode_button.setAccessibleName(action)
        collapse = self.tr("Collapse assistant")
        self.collapse_button.setToolTip(collapse)
        self.collapse_button.setStatusTip(collapse)
        self.collapse_button.setAccessibleName(collapse)


class _WorkspaceAssistantWindow(QWidget):
    """The non-modal floating assistant window for the current Workspace.

    The window is frameless so the shared panel header stays the only title
    row. It can be dragged by that header, resized with its size grip and never
    shrinks below the accepted minimum. Closing it collapses the assistant.

    The outer frame is painted by this top-level widget itself: it is
    translucent, so the theme's rounded background and its single 1px border
    are the only outline the user sees. The panel, header, resize row and body
    inside it stay 1px inside that border, and the two regions that actually
    reach the rounded corners round themselves, so no square corner can show
    through.
    """

    collapse_requested = Signal()

    _MINIMUM_SIZE = QSize(360, 420)
    _DEFAULT_SIZE = QSize(420, 620)
    _PLACEMENT_GAP = 10

    def __init__(self, page: QWidget) -> None:
        super().__init__(page, Qt.WindowType.Window)
        self.setObjectName("movix-assistant-window")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        # Without a translucent top level the platform still fills the whole
        # window rectangle, so a border-radius on the panel alone would never
        # produce rounded window corners.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(self.tr("Movix Assistant"))
        self.setMinimumSize(self._MINIMUM_SIZE)
        self.resize(self._DEFAULT_SIZE)
        self.panel: _WorkspaceAssistantPanel | None = None
        self._drag_offset: QPoint | None = None
        self._placed = False
        layout = QVBoxLayout(self)
        # One logical pixel for the single 1px border the theme draws.
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        # The size grip lives in its own bottom row instead of floating over
        # the panel, so no control can ever be covered by it.
        self.resize_row = QWidget(self)
        self.resize_row.setObjectName("movix-assistant-resize-row")
        self.resize_row.setFixedHeight(18)
        resize_layout = QHBoxLayout(self.resize_row)
        resize_layout.setContentsMargins(0, 1, 3, 0)
        resize_layout.setSpacing(0)
        resize_layout.addStretch(1)
        self.size_grip = QSizeGrip(self.resize_row)
        self.size_grip.setObjectName("movix-assistant-size-grip")
        resize_layout.addWidget(self.size_grip)
        layout.addWidget(self.resize_row)

    def paintEvent(self, event: object) -> None:
        """Paint the theme's rounded frame as the one and only outline.

        A ``QWidget`` subclass does not draw a style-sheet box by itself, so
        the documented ``PE_Widget`` projection is what makes the accepted
        ``background``/``border``/``border-radius`` real. The translucent top
        level keeps everything outside that rounded shape see-through.
        """

        option = QStyleOption()
        option.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_Widget,
            option,
            painter,
            self,
        )

    def place_near(self, anchor: QWidget) -> None:
        """Place the first floating presentation next to its entry.

        The window opens over the editing area next to the entry the user just
        used instead of at an arbitrary screen corner, and it stays inside the
        Workspace window so the user never has to hunt for it.
        """

        if self._placed:
            return
        host = anchor.window()
        area = QRect(host.mapToGlobal(QPoint(0, 0)), host.size())
        origin = anchor.mapToGlobal(QPoint(0, 0))
        x = origin.x()
        y = origin.y() - self.height() - self._PLACEMENT_GAP
        x = max(area.left(), min(x, area.right() + 1 - self.width()))
        y = max(area.top(), min(y, area.bottom() + 1 - self.height()))
        self.move(x, y)
        self._placed = True

    def set_panel(self, panel: _WorkspaceAssistantPanel) -> None:
        if self.panel is panel:
            return
        self.panel = panel
        layout = self.layout()
        assert layout is not None
        layout.insertWidget(0, panel)
        panel.set_presentation(_AssistantPresentation.WINDOW)
        panel.header.installEventFilter(self)
        layout.setStretch(0, 1)
        layout.setStretch(1, 0)

    def detach_panel(self) -> _WorkspaceAssistantPanel | None:
        panel = self.panel
        if panel is None:
            return None
        panel.header.removeEventFilter(self)
        layout = self.layout()
        assert layout is not None
        layout.removeWidget(panel)
        panel.setParent(None)
        self.panel = None
        return panel

    def closeEvent(self, event: object) -> None:
        # Closing the assistant only collapses it: the Workspace, the Project
        # and the current draft all stay exactly as they were. A window that is
        # already hidden is being torn down with its page, so it reports
        # nothing back to the layout.
        event.accept()
        was_visible = self.isVisible()
        self.hide()
        if was_visible:
            self.collapse_requested.emit()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        panel = self.panel
        if panel is None or watched is not panel.header or not self.isVisible():
            return False
        if event.type() is QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag_offset = (
                    event.globalPosition().toPoint()
                    - self.frameGeometry().topLeft()
                )
                return True
        elif event.type() is QEvent.Type.MouseMove:
            if self._drag_offset is not None:
                self.move(
                    event.globalPosition().toPoint() - self._drag_offset
                )
                return True
        elif event.type() is QEvent.Type.MouseButtonRelease:
            if self._drag_offset is not None:
                self._drag_offset = None
                return True
        return False


class _WorkspaceAssistantLauncher(QToolButton):
    """The one floating assistant entry inside a tab's editing area.

    The entry floats over the current editing area instead of sitting in an
    asset-panel footer, so it can be put anywhere the user wants inside the
    Workspace, including on top of the Timeline. It is a real, small child
    widget of the tab page: no transparent layer is added over the editor,
    therefore every pointer event outside the button keeps reaching the panels,
    the splitters and every drop target.

    The Timeline renderer is an embedded ``QQuickView`` native child window
    (``QWidget.createWindowContainer``), and a plain Qt child widget always
    paints below a native sibling: the entry would be covered by the Timeline
    surface and would lose the pointer to it. The entry is therefore a native
    child window itself, which is what makes ``raise_()`` meaningful against
    the renderer window and gives the press an OS-level mouse capture that
    keeps the moves and the release coming back to the button.

    Qt's own drag distance threshold separates the two gestures. A press that
    never passes the threshold is a normal click that opens or activates the
    assistant; a drag only moves the button and never opens it. While a press
    is held, this widget is the only application-level event filter: that
    bounded capture forwards a release that the platform delivered to another
    surface back into this gesture and never filters anything outside it.

    The button is clamped to the editing area. While the assistant sidebar owns
    the full-height left column, that column is excluded from the allowed area,
    so the entry can never cover the assistant it belongs to. Positions are
    session-only: nothing is persisted and no second schema is added.
    """

    _MARGIN = 8
    _EDGE = 40

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        # Must be set before the widget is shown: ``raise_()`` can only order
        # native windows against the renderer's native window.
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setObjectName("movix-assistant-entry")
        label = self.tr("Open the Movix assistant")
        self.setToolTip(label)
        self.setStatusTip(label)
        self.setAccessibleName(label)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setIcon(workspace_icon(_WorkspaceIcon.ASSISTANT, self.palette()))
        self.setIconSize(QSize(20, 20))
        self.setFixedSize(self._EDGE, self._EDGE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._excluded: QWidget | None = None
        self._restricted: QWidget | None = None
        self._press_global: QPoint | None = None
        self._press_position = QPoint()
        self._dragging = False
        self._capture_installed = False
        # An entry the user never moved stays anchored to the bottom-left of
        # the editing area, so a window resize cannot strand it off screen.
        self._anchored = True
        self._position = QPoint()
        parent.installEventFilter(self)

    @property
    def dragging(self) -> bool:
        """True while this entry owns the pointer for one move gesture."""

        return self._dragging

    @property
    def capturing(self) -> bool:
        """True while the bounded capture of one gesture is installed."""

        return self._capture_installed

    def set_excluded_widget(self, widget: QWidget | None) -> None:
        """Exclude one full-height column from the allowed placement area."""

        self._excluded = widget
        self.sync_position()

    def set_restricted_widget(self, widget: QWidget | None) -> None:
        """Keep placement out of one forbidden editing-region widget."""

        self._restricted = widget
        self.sync_position()

    def allowed_rect(self) -> QRect:
        """Return the editing area this entry may occupy, in parent pixels."""

        host = self.parentWidget()
        if host is None:
            return QRect()
        rect = host.rect().adjusted(
            self._MARGIN,
            self._MARGIN,
            -self._MARGIN,
            -self._MARGIN,
        )
        restricted = self._restricted
        if restricted is not None and restricted.isVisible():
            origin = restricted.mapTo(host, QPoint(0, 0))
        excluded = self._excluded
        if excluded is None or not excluded.isVisible():
            return rect
        origin = excluded.mapTo(host, QPoint(0, 0))
        size = excluded.size()
        # Only a column spanning the whole editing height is trimmed away; any
        # other presentation leaves the whole area available.
        if size.height() < host.height():
            return rect
        left = origin.x() + size.width() + self._MARGIN
        if left >= rect.right():
            return rect
        return QRect(QPoint(left, rect.top()), rect.bottomRight())

    def sync_position(self) -> None:
        """Re-apply the session position inside the current editing area.

        Also re-raises the entry, so a layout pass, a tab switch or a rebuilt
        Timeline surface can never leave another native sibling above it.
        """

        if self._press_global is not None:
            # A held gesture owns the position; a layout pass must not fight it.
            self.raise_()
            return
        area = self.allowed_rect()
        if area.width() < self.width() or area.height() < self.height():
            # A degenerate area must never strand the entry: fall back to the
            # whole tab page so it stays visible and clickable.
            host = self.parentWidget()
            if host is None:
                return
            area = host.rect()
            if area.width() < self.width() or area.height() < self.height():
                return
        if self._anchored:
            self._position = self._default_position(area)
        self.move(self._clamp(self._position, area))
        self.raise_()

    def raise_above_editing(self) -> None:
        """Keep the entry above every editing surface this tab contains."""

        self.sync_position()

    def _default_position(self, area: QRect) -> QPoint:
        return QPoint(area.left(), area.bottom() + 1 - self.height())

    def _clamp(self, position: QPoint, area: QRect) -> QPoint:
        maximum_x = max(area.left(), area.right() + 1 - self.width())
        maximum_y = max(area.top(), area.bottom() + 1 - self.height())
        clamped = QPoint(
            max(area.left(), min(position.x(), maximum_x)),
            max(area.top(), min(position.y(), maximum_y)),
        )
        restricted = self._restricted
        host = self.parentWidget()
        if restricted is None or host is None or not restricted.isVisible():
            return clamped
        origin = restricted.mapTo(host, QPoint(0, 0))
        forbidden = QRect(origin, restricted.size())
        candidate = QRect(clamped, self.size())
        if not candidate.intersects(forbidden):
            return clamped
        # Keep the button in the same column when possible and place it on the
        # Timeline's upper edge. This leaves the full Media column available,
        # including its lower area, while making Timeline a hard boundary.
        above_y = forbidden.top() - self.height()
        if above_y >= area.top():
            return QPoint(clamped.x(), above_y)
        return QPoint(
            max(area.left(), min(clamped.x(), forbidden.left() - self.width())),
            clamped.y(),
        )

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        kind = event.type()
        if watched is self.parentWidget() and kind in {
            QEvent.Type.Resize,
            QEvent.Type.Show,
        }:
            self.sync_position()
            return False
        if not self._capture_installed:
            return False
        if kind in {
            QEvent.Type.ShortcutOverride,
            QEvent.Type.KeyPress,
        } and event.key() == Qt.Key.Key_Escape:
            # Escape belongs to the held gesture wherever the keyboard focus is,
            # and it must not also trigger an unrelated Workspace shortcut.
            event.accept()
            self.cancel_drag()
            return True
        if watched is self:
            # The button's own window keeps handling its gesture normally; the
            # capture only rescues events the platform delivered elsewhere.
            return False
        # Bounded capture: only the gesture this button started is observed.
        if kind is QEvent.Type.MouseMove:
            if self._press_global is None:
                return False
            if not event.buttons() & Qt.MouseButton.LeftButton:
                if event.spontaneous():
                    # The platform reports no held button, so the release was
                    # lost: never keep following a pointer we no longer own.
                    self.cancel_drag()
                return True
            self._drag_to(event.globalPosition().toPoint())
            return True
        if (
            kind is QEvent.Type.MouseButtonRelease
            and event.button() is Qt.MouseButton.LeftButton
        ):
            if self._dragging:
                self._finish_drag()
            else:
                # A release that never became a drag is still this button's
                # click when the pointer ended on it, so the entry behaves the
                # same on every platform capture implementation.
                inside = self.rect().contains(
                    self.mapFromGlobal(event.globalPosition().toPoint())
                )
                self.cancel_drag()
                if inside:
                    self.click()
            return True
        if kind is QEvent.Type.MouseButtonPress:
            # A foreign press means the platform dropped our release; the stale
            # gesture must never keep the entry pressed.
            self.cancel_drag()
            return False
        if kind is QEvent.Type.ApplicationDeactivate:
            self.cancel_drag()
            return False
        return False

    def hideEvent(self, event: object) -> None:
        # A hidden tab or hidden Workspace owns no pointer anymore.
        self.cancel_drag()
        super().hideEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self._press_global is not None:
            self.cancel_drag()
            event.accept()
            return
        super().keyPressEvent(event)

    def cancel_drag(self) -> None:
        """Drop any held gesture without activating the assistant."""

        self._dragging = False
        self._press_global = None
        self.setDown(False)
        self._end_capture()

    def _begin_capture(self) -> None:
        """Install the one application-level filter for this press only."""

        if self._capture_installed:
            return
        application = QApplication.instance()
        if application is None:
            return
        application.installEventFilter(self)
        self._capture_installed = True

    def _end_capture(self) -> None:
        if not self._capture_installed:
            return
        application = QApplication.instance()
        if application is not None:
            application.removeEventFilter(self)
        self._capture_installed = False

    def _drag_to(self, global_position: QPoint) -> None:
        press = self._press_global
        if press is None:
            return
        offset = global_position - press
        if not self._dragging:
            if offset.manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            self._anchored = False
            # Cancel the pending click of the press that started the drag.
            self.setDown(False)
        self.move(
            self._clamp(self._press_position + offset, self.allowed_rect())
        )

    def _finish_drag(self) -> None:
        """A completed drag only stores the new position."""

        self._dragging = False
        self._press_global = None
        self._position = self.pos()
        self._end_capture()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._press_global = event.globalPosition().toPoint()
        self._press_position = self.pos()
        self._dragging = False
        self._begin_capture()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press_global is None:
            super().mouseMoveEvent(event)
            return
        # ``QAbstractButton`` reports the held press through its own down state,
        # which keeps the gesture honest even when a synthetic move does not
        # carry button flags.
        if not (self._dragging or self.isDown()):
            super().mouseMoveEvent(event)
            return
        self._drag_to(event.globalPosition().toPoint())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if not self._dragging:
            self._press_global = None
            self._end_capture()
            super().mouseReleaseEvent(event)
            return
        # A completed drag only stores the new position and never opens the
        # assistant, so a move can never be mistaken for an activation.
        event.accept()
        self._finish_drag()


class _WorkspaceAssistantHost(QWidget):
    """The left sidebar column plus the one floating window it can host.

    The host owns the single panel instance and moves it between the embedded
    column and the window. Both presentations keep the same widget, so draft
    text, scroll position and control state survive every switch.
    """

    sidebar_requested = Signal()
    window_requested = Signal()
    collapse_requested = Signal()

    def __init__(self, page: QWidget) -> None:
        super().__init__(page)
        self.setObjectName("movix-assistant-sidebar")
        self.setMinimumWidth(0)
        self._panel_in_sidebar = True
        self._presented = _AssistantPresentation.HIDDEN
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.panel = _WorkspaceAssistantPanel(self)
        layout.addWidget(self.panel)
        self.floating_window = _WorkspaceAssistantWindow(page)
        self.panel.sidebar_requested.connect(self.sidebar_requested.emit)
        self.panel.window_requested.connect(self.window_requested.emit)
        self.panel.collapse_requested.connect(self.collapse_requested.emit)
        self.floating_window.collapse_requested.connect(
            self.collapse_requested.emit
        )
        self.hide()

    def is_embedded(self) -> bool:
        """True while the sidebar column is the assistant's presentation."""

        return self._presented is _AssistantPresentation.SIDEBAR

    def presented(self) -> _AssistantPresentation:
        return self._presented

    def present_sidebar(self) -> None:
        self._move_panel(embedded=True)
        self._presented = _AssistantPresentation.SIDEBAR
        self.floating_window.hide()
        self.show()

    def present_window(self, anchor: QWidget | None = None) -> None:
        self._move_panel(embedded=False)
        self._presented = _AssistantPresentation.WINDOW
        self.hide()
        self.floating_window.place_near(
            self if anchor is None else anchor
        )
        self.floating_window.show()
        self.floating_window.raise_()

    def hide_assistant(self) -> None:
        self._presented = _AssistantPresentation.HIDDEN
        self.floating_window.hide()
        self.hide()

    def hide_for_page(self) -> None:
        """Keep the presentation but remove the floating window from view."""

        if self._presented is _AssistantPresentation.WINDOW:
            self.floating_window.hide()

    def restore_for_page(self) -> None:
        """Show the floating window again for the page that owns it."""

        if self._presented is _AssistantPresentation.WINDOW:
            self.floating_window.show()
            self.floating_window.raise_()

    def _move_panel(self, *, embedded: bool) -> None:
        if embedded == self._panel_in_sidebar:
            return
        if embedded:
            panel = self.floating_window.detach_panel()
            if panel is None:
                return
            layout = self.layout()
            assert layout is not None
            layout.addWidget(panel)
            panel.set_presentation(_AssistantPresentation.SIDEBAR)
        else:
            layout = self.layout()
            assert layout is not None
            layout.removeWidget(self.panel)
            self.floating_window.set_panel(self.panel)
        self._panel_in_sidebar = embedded


__all__ = []
