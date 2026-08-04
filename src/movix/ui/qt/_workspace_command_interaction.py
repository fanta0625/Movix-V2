from __future__ import annotations

try:
    from PySide6.QtCore import QEvent, QObject, QTimer
    from PySide6.QtGui import QInputMethodEvent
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

from .timeline_view import TimelineView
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

    def _deliver(self) -> None:
        if not self._delivery_pending or self._delivery_running:
            return
        self._delivery_pending = False
        self._delivery_running = True
        try:
            self._callback()
        finally:
            self._delivery_running = False
            if self._successor_requested:
                self._successor_requested = False
                self._request_delivery()


def _focus_scope(widget: QWidget | None) -> FocusScope:
    current = widget
    while current is not None:
        if isinstance(current, TimelineView):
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


__all__: list[str] = []
