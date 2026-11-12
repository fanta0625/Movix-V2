"""The Program monitor's position timecode input field.

Owner: ``movix.ui.qt`` (private). One ``HH:MM:SS:FF`` editor per Program
monitor. It owns only the user's uncommitted text; the accepted Program
position stays owned by the Preview transport and is shown by the readout next
to this field.

Why a separate field and not an editable readout: the readout follows the
accepted position once per pushed state and per delivered frame, and it is
hosted by a layout-free slot so a text change never re-activates the Workspace
layout. This field never publishes the transport position into its own text, so
editing, selection and the cursor stay exactly what the user typed until the
edit is committed (PM-REQ-057). A commit is the only path that emits a seek.

The field parses through the single formatter/parser owner
(``movix.ui._timecode``) at the current edit rate; it never assumes ``30/1``.
Rejections stay closed problem tokens owned by that module: this widget only
reports them, and the owning panel translates them.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QLineEdit, QWidget

from movix.core import FrameRate

from .._timecode import _parse_timecode


_PLACEHOLDER = "HH:MM:SS:FF"


class _TimecodeField(QLineEdit):
    """One position input: user text in, one exact ``Time`` out."""

    # (accepted exact Program time, whether a negative label was normalized)
    committed = Signal(object, bool)
    # One closed problem token of ``movix.ui._timecode``.
    rejected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edit_rate: FrameRate | None = None
        self.setObjectName("movix-preview-timecode-input")
        self.setAccessibleName(self.tr("Program position timecode"))
        self.setToolTip(
            self.tr(
                "Type HH:MM:SS:FF (or MM:SS:FF, SS:FF) and press Enter to move "
                "the Program position. Editing, selecting and moving the "
                "cursor never move it, and a rejected label keeps the current "
                "position."
            )
        )
        self.setPlaceholderText(_PLACEHOLDER)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(96)
        self.setMaximumWidth(120)
        self.setEnabled(False)
        # Enter is the only commit boundary. Losing focus (clicking another
        # control, switching tabs, closing the panel) keeps the candidate text
        # and never emits a transport intent: an uncommitted label must not move
        # the Program position, and a tab switch must not seek in the tab the
        # user just left (PM-REQ-057).
        self.returnPressed.connect(self.commit)

    @property
    def edit_rate(self) -> FrameRate | None:
        return self._edit_rate

    def set_edit_rate(self, edit_rate: FrameRate | None) -> None:
        """Configure the rate every label is parsed against."""

        if edit_rate is not None and not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate or None")
        self._edit_rate = edit_rate

    def commit(self) -> None:
        """Submit the typed text once, or keep it and report the problem."""

        if self._edit_rate is None:
            return
        text = self.text()
        if not text.strip():
            # An empty field submits nothing: the readout stays the only
            # position display and no seek is emitted.
            return
        result = _parse_timecode(text, self._edit_rate)
        if result.at is None:
            self.rejected.emit(result.problem or "")
            return
        self.committed.emit(
            result.at,
            result.normalized_from_negative,
        )
        # After an accepted submission the readout is the position truth, so
        # the field keeps no second copy of it.
        self.clear()

    def discard(self) -> None:
        """Drop the uncommitted text without emitting any intent."""

        self.clear()

    def event(self, event: QEvent) -> bool:  # noqa: N802 - Qt override
        """Claim Escape so the window's fullscreen shortcut cannot fire here."""

        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.key() == Qt.Key.Key_Escape
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        if event.key() == Qt.Key.Key_Escape:
            self.discard()
            event.accept()
            return
        super().keyPressEvent(event)


__all__: list[str] = []
