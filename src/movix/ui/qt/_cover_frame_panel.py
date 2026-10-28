"""Sequence cover-frame editor for the Export panel (EDL-UC-001).

Owner: ``movix.ui.qt``. The panel is a pure presentation surface: it shows the
persisted cover selection of the current Sequence, one uncommitted capture
candidate, and the resource/freshness state. It emits intents only - it never
captures a frame, never publishes an image and never writes Project state.

The pending candidate is session-only: Cancel drops it with zero side effects,
and nothing enters Project/history/dirty/revision/Save/Recovery/Export before
the explicit Confirm.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)


def _time_text(value: object) -> str:
    """Render one exact Program time as ``mm:ss.mmm`` without float drift."""

    to_fraction = getattr(value, "to_fraction", None)
    if to_fraction is None:
        return "—"
    total = to_fraction()
    milliseconds = round(total * 1000)
    minutes, remainder = divmod(milliseconds, 60_000)
    seconds, millis = divmod(remainder, 1000)
    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


class CoverFramePanel(QWidget):
    """Persisted cover state, one capture candidate and explicit intents."""

    capture_requested = Signal()
    confirm_requested = Signal()
    cancel_requested = Signal()
    clear_requested = Signal()
    seek_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-cover-frame-panel")
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        heading = QLabel(self.tr("Cover frame"), self)
        heading.setObjectName("movix-cover-frame-heading")
        self._preview = QLabel(self)
        self._preview.setObjectName("movix-cover-frame-preview")
        self._preview.setAccessibleName(self.tr("Cover frame preview"))
        self._preview.setFixedSize(160, 90)
        self._preview.setFrameShape(QFrame.Shape.StyledPanel)
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setScaledContents(False)
        self._time = QLabel("", self)
        self._time.setObjectName("movix-cover-frame-time")
        self._state = QLabel("", self)
        self._state.setObjectName("movix-cover-frame-state")
        self._state.setWordWrap(True)
        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-cover-frame-feedback")
        self._feedback.setWordWrap(True)
        self._capture = QPushButton(self.tr("Use current frame"), self)
        self._capture.setObjectName("movix-cover-frame-capture")
        self._confirm = QPushButton(self.tr("Confirm cover"), self)
        self._confirm.setObjectName("movix-cover-frame-confirm")
        self._cancel = QPushButton(self.tr("Cancel"), self)
        self._cancel.setObjectName("movix-cover-frame-cancel")
        self._clear = QPushButton(self.tr("Clear cover"), self)
        self._clear.setObjectName("movix-cover-frame-clear")
        self._seek = QPushButton(self.tr("Go to cover frame"), self)
        self._seek.setObjectName("movix-cover-frame-seek")
        self._capture.clicked.connect(self.capture_requested.emit)
        self._confirm.clicked.connect(self.confirm_requested.emit)
        self._cancel.clicked.connect(self.cancel_requested.emit)
        self._clear.clicked.connect(self.clear_requested.emit)
        self._seek.clicked.connect(self.seek_requested.emit)

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(6)
        layout.addWidget(heading, 0, 0, 1, 3)
        layout.addWidget(self._preview, 1, 0, 2, 1)
        layout.addWidget(self._time, 1, 1, 1, 2)
        layout.addWidget(self._state, 2, 1, 1, 2)
        layout.addWidget(self._capture, 3, 0, 1, 3)
        layout.addWidget(self._confirm, 4, 0, 1, 3)
        layout.addWidget(self._cancel, 5, 0, 1, 3)
        layout.addWidget(self._clear, 6, 0, 1, 3)
        layout.addWidget(self._seek, 7, 0, 1, 3)
        layout.addWidget(self._feedback, 8, 0, 1, 3)
        for label in (self._time, self._state, self._feedback):
            label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
        self._pending_frame: object | None = None
        self._has_cover = False
        self._refresh_buttons()

    # -- projections -----------------------------------------------------

    def set_projection(
        self,
        *,
        frame: object | None,
        image: bytes | None,
        state_text: str,
        is_current: bool,
    ) -> None:
        """Show the persisted selection (or the empty state)."""

        self._pending_frame = None
        self._has_cover = frame is not None
        self._set_image(image)
        self._time.setText("" if frame is None else _time_text(frame))
        self._state.setText(state_text)
        self._state.setProperty("movixCoverState", "current" if is_current else "")
        self._feedback.clear()
        self._refresh_buttons()

    def set_pending(self, *, frame: object, image: bytes) -> None:
        """Show one uncommitted captured candidate."""

        self._pending_frame = frame
        self._set_image(image)
        self._time.setText(_time_text(frame))
        self._state.setText(
            self.tr(
                "Candidate cover from the accepted Program frame. "
                "Confirm to keep it; Cancel changes nothing."
            )
        )
        self._state.setProperty("movixCoverState", "pending")
        self._feedback.clear()
        self._refresh_buttons()

    def discard_pending(self) -> None:
        self._pending_frame = None
        self._refresh_buttons()

    def has_pending(self) -> bool:
        return self._pending_frame is not None

    def pending_frame(self) -> object | None:
        return self._pending_frame

    def show_feedback(self, text: str) -> None:
        self._feedback.setText(text if isinstance(text, str) else "")

    def feedback_text(self) -> str:
        return self._feedback.text()

    def state_text(self) -> str:
        return self._state.text()

    def frame_text(self) -> str:
        return self._time.text()

    def has_preview(self) -> bool:
        return not self._preview.pixmap().isNull()

    def _set_image(self, image: bytes | None) -> None:
        if not image:
            self._preview.clear()
            self._preview.setText(self.tr("No cover yet"))
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(image, "PNG"):
            self._preview.clear()
            self._preview.setText(self.tr("Cover image unavailable"))
            return
        self._preview.setText("")
        self._preview.setPixmap(
            pixmap.scaled(
                self._preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _refresh_buttons(self) -> None:
        pending = self._pending_frame is not None
        self._capture.setEnabled(not pending)
        self._confirm.setEnabled(pending)
        self._cancel.setEnabled(pending)
        self._clear.setEnabled(self._has_cover and not pending)
        self._seek.setEnabled(self._has_cover and not pending)


__all__ = ["CoverFramePanel"]
