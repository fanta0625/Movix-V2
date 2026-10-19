"""Timeline keyframe lane overlay for the current Clip and parameter.

Owner: ``movix.ui.qt``. This widget renders the keyframe points of the current
parameter as a projection of the Clip-owned animation and turns real mouse
events into select/move intent. It owns no keyframe data and never writes the
Project: the points come from
:class:`movix.ui._keyframe_editor.ClipKeyframeProjection`, and a drop is
submitted through the same app command the Inspector uses.

The lane is deliberately simple: it shows the visible points of one parameter,
supports selecting and moving a single point, snaps a drop to the Sequence
edit frame, refuses an occupied target, and cancels on Escape or a stale
projection. It is not a curve editor.
"""

from __future__ import annotations

from fractions import Fraction

try:
    from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
    from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
    from PySide6.QtWidgets import QWidget
except ModuleNotFoundError as error:  # pragma: no cover - PySide6 required
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.core import AnimatableParameter, Time
from movix.ui._keyframe_editor import ClipKeyframeProjection, KeyframeLanePoint

__all__ = ["_TimelineKeyframeLane"]

_HIT_HALF_WIDTH_PX = 6.0
_DIAMOND_HALF_PX = 4.0


class _TimelineKeyframeLane(QWidget):
    """A one-parameter keyframe lane bound to the current Timeline viewport."""

    point_selected = Signal(str)
    move_committed = Signal(object, object, object)
    move_preview_changed = Signal(object)
    modify_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-timeline-keyframe-lane")
        self.setAccessibleName(self.tr("Keyframe lane"))
        self.setFixedHeight(18)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._projection: ClipKeyframeProjection | None = None
        self._pixels_per_second = 100
        self._content_offset_x = Fraction(0)
        self._selected_id: str | None = None
        self._drag_id: str | None = None
        self._drag_preview_time: Time | None = None
        self._press_x = 0.0
        self.setVisible(False)

    def set_projection(
        self, projection: ClipKeyframeProjection | None
    ) -> None:
        if projection is not None and not isinstance(
            projection, ClipKeyframeProjection
        ):
            raise TypeError(
                "projection must be a ClipKeyframeProjection or None"
            )
        self._projection = projection
        if projection is None:
            self._selected_id = None
            self._cancel_drag()
            self.setVisible(False)
            self.update()
            return
        lane = projection.lane
        if lane is None:
            self.setVisible(False)
            self.update()
            return
        self.setVisible(True)
        if self._selected_id is not None and not any(
            point.keyframe_id == self._selected_id for point in lane.points
        ):
            self._selected_id = None
        self.update()

    def set_viewport(
        self,
        *,
        pixels_per_second: int,
        content_offset_x: Fraction,
    ) -> None:
        """Bind the exact Timeline viewport geometry for lane mapping."""

        if (
            isinstance(pixels_per_second, bool)
            or not isinstance(pixels_per_second, int)
            or pixels_per_second <= 0
        ):
            raise ValueError("pixels_per_second must be a positive integer")
        if not isinstance(content_offset_x, Fraction):
            raise TypeError("content_offset_x must be an exact Fraction")
        if (
            pixels_per_second != self._pixels_per_second
            or content_offset_x != self._content_offset_x
        ):
            self._pixels_per_second = pixels_per_second
            self._content_offset_x = content_offset_x
            self.update()

    def projection(self) -> ClipKeyframeProjection | None:
        return self._projection

    def selected_keyframe_id(self) -> str | None:
        return self._selected_id

    def drag_preview_time(self) -> Time | None:
        return self._drag_preview_time

    def is_dragging(self) -> bool:
        return self._drag_id is not None

    def point_positions(self) -> tuple[tuple[str, float], ...]:
        """Return each visible point's x position for semantic assertions."""

        projection = self._projection
        if projection is None or projection.lane is None:
            return ()
        return tuple(
            (point.keyframe_id, self._x_for_time(point.program_time))
            for point in projection.lane.points
        )

    # ---- geometry ----------------------------------------------------------

    def _x_for_time(self, time: Time) -> float:
        seconds = float(time.to_fraction())
        return (
            seconds * self._pixels_per_second
            - float(self._content_offset_x)
        )

    def _time_for_x(self, x: float) -> Time:
        seconds = (Fraction(x) + self._content_offset_x) / Fraction(
            self._pixels_per_second
        )
        return Time.seconds(seconds)

    def _hit(self, x: float) -> KeyframeLanePoint | None:
        projection = self._projection
        if projection is None or projection.lane is None:
            return None
        best: KeyframeLanePoint | None = None
        best_distance = _HIT_HALF_WIDTH_PX
        for point in projection.lane.points:
            distance = abs(self._x_for_time(point.program_time) - x)
            if distance <= best_distance:
                best = point
                best_distance = distance
        return best

    # ---- pointer -----------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        projection = self._projection
        if projection is None or projection.lane is None:
            return
        position = event.position()
        point = self._hit(position.x())
        if point is None:
            self._cancel_drag()
            self._selected_id = None
            self.point_selected.emit("")
            self.update()
            return
        if (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ) or event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self._selected_id = point.keyframe_id
            self.point_selected.emit(point.keyframe_id)
            self.modify_clicked.emit()
            self.update()
            return
        self._selected_id = point.keyframe_id
        self.point_selected.emit(point.keyframe_id)
        self._drag_id = point.keyframe_id
        self._drag_preview_time = point.program_time
        self._press_x = position.x()
        self.move_preview_changed.emit(point.program_time)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_id is None:
            super().mouseMoveEvent(event)
            return
        preview = self._time_for_x(event.position().x())
        if preview != self._drag_preview_time:
            self._drag_preview_time = preview
            self.move_preview_changed.emit(preview)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_id is None or event.button() is not Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        point_id = self._drag_id
        preview = self._drag_preview_time
        self._drag_id = None
        self._drag_preview_time = None
        projection = self._projection
        if (
            projection is None
            or preview is None
            or projection.lane is None
        ):
            self.move_preview_changed.emit(None)
            self.update()
            return
        self.move_committed.emit(projection.clip_id, point_id, preview)
        self.update()

    def keyPressEvent(self, event: object) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_drag()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: object) -> None:
        self.cancel_drag()
        super().focusOutEvent(event)

    def cancel_drag(self) -> None:
        """Drop an in-flight drag without emitting any Project intent."""

        if self._drag_id is None and self._drag_preview_time is None:
            return
        self._cancel_drag()
        self.update()

    def _cancel_drag(self) -> None:
        self._drag_id = None
        self._drag_preview_time = None
        self.move_preview_changed.emit(None)

    # ---- painting ----------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        projection = self._projection
        if projection is None or projection.lane is None:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            lane = projection.lane
            preview = self._drag_preview_time
            for point in lane.points:
                x = self._x_for_time(point.program_time)
                if preview is not None and point.keyframe_id == self._drag_id:
                    x = self._x_for_time(preview)
                self._draw_point(
                    painter,
                    x,
                    point.keyframe_id == self._selected_id,
                    point.keyframe_id == self._drag_id,
                )
        finally:
            painter.end()

    def _draw_point(
        self,
        painter: QPainter,
        x: float,
        selected: bool,
        dragging: bool,
    ) -> None:
        center = QPointF(x, self.height() / 2.0)
        color = QColor("#f5c451") if not selected else QColor("#ffd873")
        painter.setBrush(color)
        painter.setPen(QPen(QColor("#1b1b1b"), 1))
        painter.save()
        painter.translate(center)
        painter.rotate(45)
        half = _DIAMOND_HALF_PX + (1.0 if dragging else 0.0)
        painter.drawRect(QRectF(-half, -half, half * 2, half * 2))
        painter.restore()
