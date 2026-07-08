from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Final

try:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QTransform
    from PySide6.QtWidgets import (
        QGraphicsItem,
        QGraphicsScene,
        QGraphicsSceneMouseEvent,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.core import EntityId, Time, TrackKind
from movix.ui.viewmodel import (
    ClipKind,
    ClipView,
    TimelineViewModel,
    TrackView,
    pixel_x_to_time,
)


GUTTER_WIDTH: Final[int] = 128
SCENE_MARGIN: Final[int] = 16
CLIP_INSET: Final[int] = 6
MIN_CLIP_WIDTH: Final[float] = 1.0

_BACKGROUND = QColor("#f8fafc")
_RULER_BACKGROUND = QColor("#e2e8f0")
_TRACK_BACKGROUND = QColor("#ffffff")
_TRACK_BACKGROUND_ALT = QColor("#f1f5f9")
_TRACK_BORDER = QColor("#cbd5e1")
_TICK_MAJOR = QColor("#94a3b8")
_TICK_GRID = QColor("#e2e8f0")
_TEXT_PRIMARY = QColor("#0f172a")
_TEXT_SECONDARY = QColor("#64748b")
_CLIP_TEXT = QColor("#ffffff")
_CLIP_SELECTED_BORDER = QColor("#0f172a")

_Z_GRID_LAYER: Final[int] = 0
_Z_CLIP: Final[int] = 10
_Z_SELECTED_CLIP: Final[int] = 20


@dataclass(frozen=True, slots=True)
class MoveClipIntent:
    clip_id: EntityId
    new_start: Time
    target_track_id: EntityId | None = None


@dataclass(slots=True)
class _DragState:
    item: _TimelineClipItem
    press_scene_x: Fraction
    original_pos_x: float
    original_pos_y: float


class _TimelineGridItem(QGraphicsItem):
    """Painted passive timeline grid, labels, and ruler."""

    def __init__(
        self,
        view_model: TimelineViewModel,
        *,
        timeline_left: float,
        timeline_top: float,
        content_width: float,
        content_height: float,
        scene_width: float,
        scene_height: float,
    ) -> None:
        super().__init__()
        self._view_model = view_model
        self._timeline_left = timeline_left
        self._timeline_top = timeline_top
        self._content_width = content_width
        self._content_height = content_height
        self._scene_rect = QRectF(0, 0, scene_width, scene_height)
        self.setZValue(_Z_GRID_LAYER)
        _disable_item_mouse_events(self)

    def boundingRect(self) -> QRectF:
        return self._scene_rect

    def paint(
        self,
        painter: QPainter,
        option: object,
        widget: object | None = None,
    ) -> None:
        del option, widget
        painter.save()
        self._paint_ruler(painter)
        self._paint_tracks(painter)
        painter.restore()

    def _paint_ruler(self, painter: QPainter) -> None:
        view_model = self._view_model
        ruler_height = float(view_model.ruler_height)
        full_width = GUTTER_WIDTH + self._content_width
        ruler_rect = QRectF(SCENE_MARGIN, self._timeline_top, full_width, ruler_height)
        painter.setPen(QPen(_TRACK_BORDER))
        painter.setBrush(QBrush(_RULER_BACKGROUND))
        painter.drawRect(ruler_rect)
        _paint_text(
            painter,
            view_model.timeline_name,
            x=SCENE_MARGIN + 8,
            y=self._timeline_top + 8,
            color=_TEXT_PRIMARY,
            point_size=9,
            bold=True,
        )

        content_bottom = self._timeline_top + self._content_height
        for tick in view_model.ticks:
            x = self._timeline_left + _fraction_to_float(tick.x)
            painter.setPen(QPen(_TICK_MAJOR))
            painter.drawLine(
                int(round(x)),
                int(round(self._timeline_top)),
                int(round(x)),
                int(round(self._timeline_top + ruler_height)),
            )
            painter.setPen(QPen(_TICK_GRID))
            painter.drawLine(
                int(round(x)),
                int(round(self._timeline_top + ruler_height)),
                int(round(x)),
                int(round(content_bottom)),
            )
            _paint_text(
                painter,
                tick.label,
                x=x + 4,
                y=self._timeline_top + 6,
                color=_TEXT_SECONDARY,
                point_size=8,
            )

    def _paint_tracks(self, painter: QPainter) -> None:
        for track in self._view_model.tracks:
            y = self._timeline_top + _fraction_to_float(track.y)
            background = (
                _TRACK_BACKGROUND
                if track.index % 2 == 0
                else _TRACK_BACKGROUND_ALT
            )
            track_rect = QRectF(
                SCENE_MARGIN,
                y,
                GUTTER_WIDTH + self._content_width,
                track.height,
            )
            painter.setPen(QPen(_TRACK_BORDER))
            painter.setBrush(QBrush(background))
            painter.drawRect(track_rect)
            painter.drawLine(
                int(round(self._timeline_left)),
                int(round(y)),
                int(round(self._timeline_left)),
                int(round(y + track.height)),
            )
            painter.drawLine(
                int(round(SCENE_MARGIN)),
                int(round(y)),
                int(round(self._timeline_left + self._content_width)),
                int(round(y)),
            )
            painter.drawLine(
                int(round(SCENE_MARGIN)),
                int(round(y + track.height)),
                int(round(self._timeline_left + self._content_width)),
                int(round(y + track.height)),
            )
            self._paint_track_label(painter, track, y)

    def _paint_track_label(
        self,
        painter: QPainter,
        track: TrackView,
        y: float,
    ) -> None:
        _paint_text(
            painter,
            track.name,
            x=SCENE_MARGIN + 8,
            y=y + 10,
            color=_TEXT_PRIMARY,
            point_size=9,
            bold=True,
        )
        _paint_text(
            painter,
            _track_kind_label(track.kind),
            x=SCENE_MARGIN + 8,
            y=y + 30,
            color=_TEXT_SECONDARY,
            point_size=8,
        )


class _TimelineClipItem(QGraphicsItem):
    """Rendered Clip block with a Core Clip ID for UI selection only."""

    def __init__(self, clip: ClipView, rect: QRectF) -> None:
        super().__init__()
        self._clip_id = clip.id
        self._timeline_x = clip.x
        self._label = clip.label
        self._rect = rect
        self._is_clip_selected = False
        self._normal_pen = QPen(_clip_border_color(clip), 1)
        self._selected_pen = QPen(_CLIP_SELECTED_BORDER, 3)
        self._brush = QBrush(QColor(clip.color))
        self.setZValue(_Z_CLIP)
        self.setFlag(
            QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape,
            True,
        )
        _disable_item_mouse_events(self)

    def boundingRect(self) -> QRectF:
        return self._rect.adjusted(-2, -2, 2, 2)

    def paint(
        self,
        painter: QPainter,
        option: object,
        widget: object | None = None,
    ) -> None:
        del option, widget
        painter.save()
        painter.setPen(self._selected_pen if self._is_clip_selected else self._normal_pen)
        painter.setBrush(self._brush)
        painter.drawRect(self._rect)
        _paint_elided_text(
            painter,
            self._label,
            self._rect.adjusted(8, 0, -8, 0),
            color=_CLIP_TEXT,
            point_size=9,
            bold=True,
        )
        painter.restore()

    def pen(self) -> QPen:
        return self._selected_pen if self._is_clip_selected else self._normal_pen

    @property
    def clip_id(self) -> EntityId:
        return self._clip_id

    @property
    def timeline_x(self) -> Fraction:
        return self._timeline_x

    @property
    def is_clip_selected(self) -> bool:
        return self._is_clip_selected

    def set_clip_selected(self, selected: bool) -> None:
        self._is_clip_selected = selected
        self.setZValue(_Z_SELECTED_CLIP if selected else _Z_CLIP)
        self.update()


class TimelineScene(QGraphicsScene):
    """Render a TimelineViewModel into an interactive QGraphicsScene."""

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)
        self._view_model: TimelineViewModel | None = None
        self._clip_items: dict[EntityId, _TimelineClipItem] = {}
        self._grid_item: _TimelineGridItem | None = None
        self._selected_clip_id: EntityId | None = None
        self._drag_state: _DragState | None = None
        self._last_move_intent: MoveClipIntent | None = None
        self._has_handled_left_press: bool = False
        self.setBackgroundBrush(QBrush(_BACKGROUND))
        if view_model is not None:
            self.set_view_model(view_model)

    @property
    def view_model(self) -> TimelineViewModel | None:
        return self._view_model

    @property
    def selected_clip_id(self) -> EntityId | None:
        return self._selected_clip_id

    @property
    def has_active_drag(self) -> bool:
        return self._drag_state is not None

    @property
    def last_move_intent(self) -> MoveClipIntent | None:
        return self._last_move_intent

    @property
    def has_handled_left_press(self) -> bool:
        return self._has_handled_left_press

    def take_move_intent(self) -> MoveClipIntent | None:
        intent = self._last_move_intent
        self._last_move_intent = None
        return intent

    def set_view_model(self, view_model: TimelineViewModel) -> None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        self._view_model = view_model
        self._render()

    def select_at(self, scene_pos: QPointF) -> EntityId | None:
        clip_item = _clip_item_from_graphics_item(
            self.itemAt(scene_pos, QTransform())
        )
        if clip_item is None:
            self.clear_clip_selection()
            return None
        self.select_clip(clip_item.clip_id)
        return clip_item.clip_id

    def select_clip(self, clip_id: EntityId) -> None:
        try:
            selected_item = self._clip_items[clip_id]
        except KeyError as error:
            raise ValueError(f"Clip is not visible in this scene: {clip_id}") from error

        for item in self._clip_items.values():
            item.set_clip_selected(item is selected_item)
        self._selected_clip_id = clip_id
        self._request_repaint()

    def clear_clip_selection(self) -> None:
        self._cancel_drag_feedback()
        for item in self._clip_items.values():
            item.set_clip_selected(False)
        self._selected_clip_id = None
        self._request_repaint()

    def handle_mouse_press(self, scene_pos: QPointF) -> bool:
        self._last_move_intent = None
        self._has_handled_left_press = True
        clip_item = _clip_item_from_graphics_item(
            self.itemAt(scene_pos, QTransform())
        )
        if clip_item is None:
            self.clear_clip_selection()
            return True

        was_selected = self._selected_clip_id == clip_item.clip_id
        self.select_clip(clip_item.clip_id)
        if was_selected:
            self._drag_state = _DragState(
                item=clip_item,
                press_scene_x=_scene_x_to_fraction(scene_pos),
                original_pos_x=float(clip_item.pos().x()),
                original_pos_y=float(clip_item.pos().y()),
            )
        else:
            self._drag_state = None
        return True

    def handle_mouse_move(self, scene_pos: QPointF) -> bool:
        drag_state = self._drag_state
        if drag_state is None:
            return False

        delta = _drag_delta(drag_state, scene_pos)
        drag_state.item.setPos(
            drag_state.original_pos_x + float(delta),
            drag_state.original_pos_y,
        )
        self._request_repaint()
        return True

    def handle_mouse_release(self, scene_pos: QPointF) -> MoveClipIntent | None:
        drag_state = self._drag_state
        if drag_state is None:
            self._has_handled_left_press = False
            return None

        delta = _drag_delta(drag_state, scene_pos)
        self._drag_state = None
        self._has_handled_left_press = False
        self._restore_drag_item(drag_state)
        if delta == 0:
            self._last_move_intent = None
            return None

        view_model = self._view_model
        if view_model is None:
            self._last_move_intent = None
            return None

        new_start = pixel_x_to_time(
            drag_state.item.timeline_x + delta,
            pixels_per_second=view_model.pixels_per_second,
            edit_rate=view_model.edit_rate,
        )
        intent = MoveClipIntent(
            clip_id=drag_state.item.clip_id,
            new_start=new_start,
            target_track_id=None,
        )
        self._last_move_intent = intent
        return intent

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handled = self.handle_mouse_press(event.scenePos())
            if handled:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self.handle_mouse_move(event.scenePos()) or self._has_handled_left_press:
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and (self.has_active_drag or self._has_handled_left_press)
        ):
            self.handle_mouse_release(event.scenePos())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _render(self) -> None:
        self.clear()
        self._clip_items.clear()
        self._grid_item = None
        self._selected_clip_id = None
        self._drag_state = None
        self._last_move_intent = None
        self._has_handled_left_press = False
        view_model = self._view_model
        if view_model is None:
            self.setSceneRect(QRectF(0, 0, 0, 0))
            return

        content_width = _fraction_to_float(view_model.content_width)
        content_height = _fraction_to_float(view_model.content_height)
        scene_width = GUTTER_WIDTH + content_width + SCENE_MARGIN * 2
        scene_height = content_height + SCENE_MARGIN * 2
        self.setSceneRect(QRectF(0, 0, scene_width, scene_height))

        timeline_left = SCENE_MARGIN + GUTTER_WIDTH
        timeline_top = SCENE_MARGIN
        self._add_grid_layer(
            view_model,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
            content_width=content_width,
            content_height=content_height,
            scene_width=scene_width,
            scene_height=scene_height,
        )
        self._add_clips(view_model, timeline_left, timeline_top)

    def _add_grid_layer(
        self,
        view_model: TimelineViewModel,
        *,
        timeline_left: float,
        timeline_top: float,
        content_width: float,
        content_height: float,
        scene_width: float,
        scene_height: float,
    ) -> None:
        grid_item = _TimelineGridItem(
            view_model,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
            content_width=content_width,
            content_height=content_height,
            scene_width=scene_width,
            scene_height=scene_height,
        )
        self._grid_item = grid_item
        self.addItem(grid_item)

    def _add_clips(
        self,
        view_model: TimelineViewModel,
        timeline_left: float,
        timeline_top: float,
    ) -> None:
        for clip in view_model.clips:
            x = timeline_left + _fraction_to_float(clip.x)
            y = timeline_top + _fraction_to_float(clip.y) + CLIP_INSET
            width = max(MIN_CLIP_WIDTH, _fraction_to_float(clip.width))
            height = max(1.0, float(clip.height - CLIP_INSET * 2))
            item = _TimelineClipItem(clip, QRectF(x, y, width, height))
            self._clip_items[clip.id] = item
            self.addItem(item)

    def _cancel_drag_feedback(self) -> None:
        drag_state = self._drag_state
        if drag_state is not None:
            self._restore_drag_item(drag_state)
            self._drag_state = None

    def _restore_drag_item(self, drag_state: _DragState) -> None:
        drag_state.item.setPos(
            drag_state.original_pos_x,
            drag_state.original_pos_y,
        )
        self._request_repaint()

    def _request_repaint(self) -> None:
        self.update(self.sceneRect())


def _paint_text(
    painter: QPainter,
    text: str,
    *,
    x: float,
    y: float,
    color: QColor,
    point_size: int,
    bold: bool = False,
) -> None:
    font = QFont()
    font.setPointSize(point_size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(QPen(color))
    metrics = painter.fontMetrics()
    painter.drawText(QPointF(x, y + metrics.ascent()), text)


def _paint_elided_text(
    painter: QPainter,
    text: str,
    rect: QRectF,
    *,
    color: QColor,
    point_size: int,
    bold: bool = False,
) -> None:
    if rect.width() <= 0 or rect.height() <= 0:
        return
    font = QFont()
    font.setPointSize(point_size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(QPen(color))
    metrics = painter.fontMetrics()
    label = metrics.elidedText(
        text,
        Qt.TextElideMode.ElideRight,
        max(0, int(rect.width())),
    )
    painter.drawText(rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)


def _disable_item_mouse_events(item: QGraphicsItem) -> None:
    # TimelineScene owns selection and drag handling; rendered items stay passive.
    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)


def _fraction_to_float(value: Fraction) -> float:
    return float(value)


def _scene_x_to_fraction(scene_pos: QPointF) -> Fraction:
    return Fraction(round(scene_pos.x()), 1)


def _drag_delta(drag_state: _DragState, scene_pos: QPointF) -> Fraction:
    delta = _scene_x_to_fraction(scene_pos) - drag_state.press_scene_x
    return max(delta, -drag_state.item.timeline_x)


def _track_kind_label(kind: TrackKind) -> str:
    return kind.value.upper()


def _clip_border_color(clip: ClipView) -> QColor:
    if clip.kind == ClipKind.TEXT:
        return QColor("#b45309")
    if clip.track_kind == TrackKind.AUDIO:
        return QColor("#047857")
    return QColor("#1d4ed8")


def _clip_item_from_graphics_item(
    item: QGraphicsItem | None,
) -> _TimelineClipItem | None:
    while item is not None:
        if isinstance(item, _TimelineClipItem):
            return item
        item = item.parentItem()
    return None


__all__ = [
    "GUTTER_WIDTH",
    "MoveClipIntent",
    "TimelineScene",
]
