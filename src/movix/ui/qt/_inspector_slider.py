"""One horizontal slider bound to an existing Inspector numeric editor.

The editor keeps owning parse, range, validation and the single commit; the
slider only writes candidate values into it and then asks the same editor to
finish its field. That keeps one commit path per value and one history entry per
operation, without a second draft owner.

Three operation kinds share that boundary:

* a pointer drag on the handle or the groove — press captures the origin, moves
  only write the field, release commits exactly once;
* a discrete operation (arrow keys, Home/End, PageUp/PageDown, the wheel) — the
  first step captures the origin, a short burst coalesces into one operation and
  commits once when the burst rests;
* losing focus — a still-pending discrete operation commits so no draft can hang.

Escape restores the value the operation started from, ends the operation exactly
once (so the owning preview and the window-level Escape shortcut are released)
and never emits a command. A projection that adopts a new value (another target,
a revision change) simply drops any pending state instead of submitting it to the
new object.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Callable

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QSlider,
    QWidget,
)


class _InspectorSliderField(QWidget):
    """Bind one slider to one already-committing numeric editor.

    ``editor`` is the Inspector's own ``QLineEdit`` or spin box: the panel's
    existing ``editingFinished`` handler stays the only commit boundary.
    """

    # True while an operation owns Escape (drag or a pending discrete step).
    gesture_changed = Signal(bool)

    # The operation was cancelled (Escape/pointer abort) and the field went
    # back to the value the operation started from. Owners use this to reclaim
    # any preview they published for the cancelled operation; an ordinary end
    # (release or a committed discrete burst) never emits it.
    gesture_cancelled = Signal()

    #: A held key or wheel burst pauses this long before it commits once.
    _DISCRETE_IDLE_MILLISECONDS = 350

    def __init__(
        self,
        editor: QWidget,
        *,
        minimum: float,
        maximum: float,
        steps: int,
        formatter: Callable[[float], str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(editor, (QLineEdit, QAbstractSpinBox)):
            raise TypeError(
                "slider field requires a QLineEdit or a spin box editor"
            )
        if maximum <= minimum or steps <= 0:
            raise ValueError("slider range must be positive and bounded")
        self._editor = editor
        self._minimum = float(minimum)
        self._maximum = float(maximum)
        self._steps = int(steps)
        self._formatter = formatter if formatter is not None else _plain
        self._gesture_origin: object | None = None
        self._dragging = False
        self._discrete_pending = False
        self._discrete_timer = QTimer(self)
        self._discrete_timer.setObjectName("movix-inspector-slider-idle")
        self._discrete_timer.setSingleShot(True)
        self._discrete_timer.setInterval(self._DISCRETE_IDLE_MILLISECONDS)
        self._discrete_timer.timeout.connect(self._commit_discrete)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setMinimumWidth(40)
        self.slider.setMaximumWidth(180)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.slider.setRange(0, self._steps)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.slider)
        # The field keeps the slider's own minimum so the grid can never give it
        # a zero-width cell that the slider would overflow.
        self.setMinimumWidth(40)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.slider.sliderPressed.connect(self._begin_drag)
        self.slider.valueChanged.connect(self._preview_value)
        self.slider.sliderReleased.connect(self._commit_drag)
        self.slider.actionTriggered.connect(self._on_action_triggered)
        self.slider.installEventFilter(self)
        self.sync_from_editor()

    def set_range(
        self, *, minimum: float, maximum: float, steps: int
    ) -> None:
        """Rebind the slider to a new bounded range (dynamic target scale).

        The editor keeps owning the value; this only replaces the slider's own
        discrete grid, so a shorter Clip can make its fade sliders cover
        exactly the visible range without a second validation owner.
        """

        if maximum <= minimum or steps <= 0:
            raise ValueError("slider range must be positive and bounded")
        self._minimum = float(minimum)
        self._maximum = float(maximum)
        self._steps = int(steps)
        self.slider.blockSignals(True)
        try:
            self.slider.setRange(0, self._steps)
        finally:
            self.slider.blockSignals(False)
        self.sync_from_editor()

    def set_enabled(self, enabled: bool) -> None:
        if not enabled:
            self._discard_pending()
        self.slider.setEnabled(bool(enabled))
        self.setEnabled(bool(enabled))

    @property
    def editor(self) -> QWidget:
        """The Inspector editor this slider writes into."""

        return self._editor

    def is_dragging(self) -> bool:
        return self._dragging

    def has_pending_operation(self) -> bool:
        """True while a discrete operation still owes its single commit."""

        return self._discrete_pending

    def has_active_operation(self) -> bool:
        """True while any operation still owns Escape and the field's draft."""

        return self._dragging or self._discrete_pending

    def sync_from_editor(self) -> None:
        """Adopt the editor's accepted value and drop any pending operation.

        A projection reaching this point means the field now shows the value
        another owner accepted (this commit, Undo, another surface, or a new
        target), so a pending operation must never be submitted afterwards.
        """

        if not self._dragging:
            self._discard_pending()
        self._set_slider_from_editor()

    def _set_slider_from_editor(self) -> None:
        """Place the handle on the editor's current value without feedback."""

        value = self._editor_value()
        if value is None:
            return
        self.slider.blockSignals(True)
        self.slider.setValue(self._position_for(value))
        self.slider.blockSignals(False)

    def _value_for(self, position: int) -> float:
        span = self._maximum - self._minimum
        return self._minimum + span * position / self._steps

    def _position_for(self, value: float) -> int:
        span = self._maximum - self._minimum
        ratio = (value - self._minimum) / span if span > 0 else 0.0
        return max(0, min(self._steps, round(ratio * self._steps)))

    def _editor_value(self) -> float | None:
        if isinstance(self._editor, QAbstractSpinBox):
            return float(self._editor.value())
        return _parse_number(self._editor.text())

    def _editor_snapshot(self) -> object:
        if isinstance(self._editor, QAbstractSpinBox):
            return self._editor.value()
        return self._editor.text()

    # -- drag ------------------------------------------------------------

    def _begin_drag(self) -> None:
        self._discard_pending()
        self._dragging = True
        self._gesture_origin = self._editor_snapshot()
        self.sync_from_editor()
        self.gesture_changed.emit(True)

    def _commit_drag(self) -> None:
        if not self._dragging:
            return
        self._dragging = False
        origin = self._gesture_origin
        self._gesture_origin = None
        self.gesture_changed.emit(False)
        if origin is None or self._editor_snapshot() == origin:
            # Same value: no command and no history.
            return
        self._editor.editingFinished.emit()

    # -- discrete operations ---------------------------------------------

    def _on_action_triggered(self, _action: int) -> None:
        """One keyboard/wheel/groove step: burst-coalesced single commit."""

        if self._dragging or not self.slider.isEnabled():
            return
        if not self._discrete_pending:
            self._discrete_pending = True
            # ``actionTriggered`` precedes the value change, so this is the
            # value the operation started from.
            self._gesture_origin = self._editor_snapshot()
            self.gesture_changed.emit(True)
        self._discrete_timer.start()

    def _commit_discrete(self) -> None:
        if not self._discrete_pending:
            return
        self._discrete_pending = False
        self._discrete_timer.stop()
        origin = self._gesture_origin
        self._gesture_origin = None
        self.gesture_changed.emit(False)
        if origin is None or self._editor_snapshot() == origin:
            return
        # The editor's own boundary is the single commit path for this step.
        self._editor.editingFinished.emit()

    def _discard_pending(self) -> None:
        """Drop any pending discrete operation without touching the editor."""

        if not self._discrete_pending:
            return
        self._discrete_pending = False
        self._discrete_timer.stop()
        self._gesture_origin = None
        self.gesture_changed.emit(False)

    def _preview_value(self, position: int) -> None:
        if not self.has_active_operation():
            # Nothing owns this value: for example the pointer kept moving after
            # Escape cancelled the operation. Put the handle back on the accepted
            # value instead of leaving an unowned draft in the field.
            self._set_slider_from_editor()
            return
        text = self._formatter(self._value_for(position))
        if isinstance(self._editor, QAbstractSpinBox):
            self._editor.blockSignals(True)
            try:
                self._editor.setValue(float(text))
            finally:
                self._editor.blockSignals(False)
            return
        self._editor.setText(text)

    def cancel_gesture(self) -> None:
        """Restore the value the operation started from, with no command.

        The cancel ends an active operation exactly once: the restored field, the
        cleared preview and the released window-level Escape shortcut all follow
        from that single end notification. A cancel with no active operation is a
        no-op and never reports an end.
        """

        was_active = self.has_active_operation()
        origin = self._gesture_origin
        self._dragging = False
        self._discrete_pending = False
        self._discrete_timer.stop()
        self._gesture_origin = None
        if origin is not None:
            if isinstance(self._editor, QAbstractSpinBox):
                self._editor.blockSignals(True)
                try:
                    self._editor.setValue(float(origin))
                finally:
                    self._editor.blockSignals(False)
            else:
                self._editor.setText(str(origin))
        self.sync_from_editor()
        if was_active:
            self.gesture_cancelled.emit()
            self.gesture_changed.emit(False)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.has_active_operation():
            self.cancel_gesture()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """React to Escape and to losing focus while the slider owns the keys."""

        if watched is not self.slider:
            return super().eventFilter(watched, event)
        kind = event.type()
        if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            if self.has_active_operation():
                self.cancel_gesture()
                event.accept()
                return True
        elif kind == QEvent.Type.FocusOut:
            # Leaving the control never leaves a draft behind: a finished
            # discrete operation commits through the editor's own boundary.
            self._commit_discrete()
        return super().eventFilter(watched, event)


def _plain(value: float) -> str:
    """Format one slider value without a trailing float tail."""

    rounded = round(value, 4)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:g}".rstrip("0").rstrip(".")


def _parse_number(text: str) -> float | None:
    """Parse one editor value, accepting the exact fraction text Inspector uses."""

    candidate = text.strip()
    if not candidate:
        return None
    try:
        return float(Fraction(candidate))
    except (ValueError, ZeroDivisionError, ArithmeticError):
        return None


__all__: list[str] = []
