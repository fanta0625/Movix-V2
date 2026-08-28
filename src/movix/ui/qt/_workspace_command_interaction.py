from __future__ import annotations

try:
    from PySide6.QtCore import QEvent, QObject, QTimer
    from PySide6.QtGui import QInputMethodEvent, QWindow
    from PySide6.QtWidgets import (
        QApplication,
        QAbstractSpinBox,
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
        QTextEdit,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import FocusScope

from ._timeline_quick_adapter import _TimelineQuickAdapter
from .preview_panel import ReferencePreviewPanel


class _WorkspaceCommandInteraction(QObject):
    """Observe Qt focus/modal/IME facts and notify the single app projection."""

    def __init__(self, parent: QWidget, callback) -> None:
        super().__init__(parent)
        self._callback = callback
        self._ime_composing = False
        self._delivery_pending = False
        self._delivery_running = False
        self._successor_requested = False
        self._delivery_enabled = True
        self._tab_transition_depth = 0
        self._tab_transition_delivery_requested = False
        self._tab_transition_flush_pending = False
        application = QApplication.instance()
        if application is None:
            raise RuntimeError("QApplication must exist before WorkspaceWindow")
        application.installEventFilter(self)

    def observe(self) -> tuple[FocusScope, bool, bool]:
        application = QApplication.instance()
        widget = None if application is None else application.focusWidget()
        modal = application is not None and application.activeModalWidget() is not None
        return _focus_scope(widget), modal, self._ime_composing

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type = event.type()
        if (
            event_type == QEvent.Type.FocusOut
            and isinstance(watched, QWidget)
            and _focus_scope(watched) is FocusScope.TIMELINE
        ):
            return False
        if event_type in {
            QEvent.Type.FocusIn,
            QEvent.Type.FocusOut,
        } and not isinstance(watched, QWidget):
            return False
        if event_type in {
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
        }:
            if not _is_window_activation_source(watched):
                return False
        changed = event_type in {
            QEvent.Type.FocusIn,
            QEvent.Type.FocusOut,
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.Show,
            QEvent.Type.Hide,
        }
        if isinstance(event, QInputMethodEvent):
            composing = bool(event.preeditString())
            changed = changed or composing != self._ime_composing
            self._ime_composing = composing
        if changed:
            self._request_delivery()
        return False

    def _request_delivery(self) -> None:
        if not self._delivery_enabled:
            return
        if self._tab_transition_depth:
            self._tab_transition_delivery_requested = True
            return
        if self._delivery_running:
            self._successor_requested = True
            return
        if self._delivery_pending:
            return
        self._delivery_pending = True
        try:
            QTimer.singleShot(0, self._deliver)
        except BaseException:
            self._delivery_pending = False
            raise

    def _suspend_delivery(self) -> None:
        self._delivery_enabled = False
        self._delivery_pending = False
        self._successor_requested = False
        self._tab_transition_delivery_requested = False
        self._tab_transition_flush_pending = False

    def _resume_delivery(self) -> None:
        self._delivery_enabled = True

    def _begin_tab_transition(self) -> None:
        self._tab_transition_depth += 1

    def _end_tab_transition(self) -> None:
        if self._tab_transition_depth == 0:
            return
        self._tab_transition_depth -= 1
        if self._tab_transition_depth:
            return
        self._tab_transition_flush_pending = True
        QTimer.singleShot(0, self._flush_tab_transition)

    def _flush_tab_transition(self) -> None:
        if self._tab_transition_depth or not self._delivery_enabled:
            return
        self._tab_transition_flush_pending = False
        if not (
            self._tab_transition_delivery_requested
            or self._delivery_pending
        ):
            return
        self._tab_transition_delivery_requested = False
        self._delivery_pending = True
        QTimer.singleShot(0, self._deliver)

    def _deliver(self) -> None:
        if (
            not self._delivery_pending
            or not self._delivery_enabled
            or self._delivery_running
        ):
            return
        if self._tab_transition_flush_pending:
            self._delivery_pending = False
            self._tab_transition_delivery_requested = True
            return
        if self._tab_transition_depth:
            self._delivery_pending = False
            self._tab_transition_delivery_requested = True
            return
        self._delivery_pending = False
        self._delivery_running = True
        before = self.observe()
        try:
            self._callback()
        finally:
            self._delivery_running = False
            if self._successor_requested and self._delivery_enabled:
                self._successor_requested = False
                if self.observe() != before:
                    self._request_delivery()
            else:
                self._successor_requested = False


def _focus_scope(widget: QWidget | None) -> FocusScope:
    current = widget
    while current is not None:
        if isinstance(current, _TimelineQuickAdapter):
            return FocusScope.TIMELINE
        if isinstance(current, ReferencePreviewPanel):
            return FocusScope.PREVIEW
        if isinstance(
            current,
            (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox),
        ):
            return FocusScope.TEXT_INPUT
        current = current.parentWidget()
    return FocusScope.GLOBAL


def _is_window_activation_source(watched: QObject) -> bool:
    if isinstance(watched, QWidget):
        return watched.window() is watched
    if isinstance(watched, QWindow):
        return watched.parent() is None
    return False


__all__: list[str] = []
