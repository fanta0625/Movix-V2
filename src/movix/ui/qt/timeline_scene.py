from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Final

try:
    from PySide6.QtCore import QPointF, QRectF, Qt, Signal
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

from shiboken6 import isValid

from movix.core import EntityId, TrackKind
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import (
    ClipKind,
    ClipView,
    TimelineViewModel,
    TrackView,
    pixel_x_to_time,
)

from .semantic_theme import _LIGHT_TOKENS, _SemanticThemeTokens


GUTTER_WIDTH: Final[int] = 128
SCENE_MARGIN: Final[int] = 16
CLIP_INSET: Final[int] = 6
MIN_CLIP_WIDTH: Final[float] = 1.0
TRIM_HANDLE_WIDTH: Final[float] = 8.0

_Z_GRID_LAYER: Final[int] = 0
_Z_CLIP: Final[int] = 10
_Z_SELECTED_CLIP: Final[int] = 20


class _DragMode(str, Enum):
    MOVE = "move"
    TRIM_START = "trim_start"
    TRIM_END = "trim_end"


@dataclass(slots=True)
class _DragState:
    item: _TimelineClipItem
    mode: _DragMode
    press_scene_x: Fraction
    original_pos_x: float
    original_pos_y: float
    original_rect: QRectF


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
        tokens: _SemanticThemeTokens,
    ) -> None:
        super().__init__()
        self._view_model = view_model
        self._timeline_left = timeline_left
        self._timeline_top = timeline_top
        self._content_width = content_width
        self._content_height = content_height
        self._scene_rect = QRectF(0, 0, scene_width, scene_height)
        self._tokens = tokens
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
        tokens = self._tokens
        painter.setPen(QPen(QColor(tokens.border)))
        painter.setBrush(QBrush(QColor(tokens.timeline_ruler)))
        painter.drawRect(ruler_rect)
        _paint_text(
            painter,
            view_model.timeline_name,
            x=SCENE_MARGIN + 8,
            y=self._timeline_top + 8,
            color=QColor(tokens.text_primary),
            point_size=9,
            bold=True,
        )

        content_bottom = self._timeline_top + self._content_height
        for tick in view_model.ticks:
            x = self._timeline_left + _fraction_to_float(tick.x)
            painter.setPen(QPen(QColor(tokens.border)))
            painter.drawLine(
                int(round(x)),
                int(round(self._timeline_top)),
                int(round(x)),
                int(round(self._timeline_top + ruler_height)),
            )
            painter.setPen(QPen(QColor(tokens.timeline_grid)))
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
                color=QColor(tokens.text_secondary),
                point_size=8,
            )

    def _paint_tracks(self, painter: QPainter) -> None:
        tokens = self._tokens
        for track in self._view_model.tracks:
            y = self._timeline_top + _fraction_to_float(track.y)
            background = (
                tokens.surface
                if track.index % 2 == 0
                else tokens.elevated_surface
            )
            track_rect = QRectF(
                SCENE_MARGIN,
                y,
                GUTTER_WIDTH + self._content_width,
                track.height,
            )
            painter.setPen(QPen(QColor(tokens.border)))
            painter.setBrush(QBrush(QColor(background)))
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
            color=QColor(self._tokens.text_primary),
            point_size=9,
            bold=True,
        )
        _paint_text(
            painter,
            _track_kind_label(track.kind),
            x=SCENE_MARGIN + 8,
            y=y + 30,
            color=QColor(self._tokens.text_secondary),
            point_size=8,
        )


class _TimelineClipItem(QGraphicsItem):
    """Rendered Clip block with a Core Clip ID for UI selection only."""

    def __init__(
        self,
        clip: ClipView,
        rect: QRectF,
        tokens: _SemanticThemeTokens,
    ) -> None:
        super().__init__()
        self._clip_id = clip.id
        self._timeline_x = clip.x
        self._timeline_width = clip.width
        self._label = clip.label
        self._is_linked = clip.is_linked
        self._linked_partner_clip_id = clip.linked_partner_clip_id
        self._rect = rect
        self._is_clip_selected = False
        self._clip_kind = clip.kind
        self._track_kind = clip.track_kind
        self._tokens = tokens
        self._normal_pen = QPen()
        self._selected_pen = QPen()
        self._brush = QBrush()
        self._refresh_theme_brushes()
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
        if self._is_clip_selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(self._selected_color())))
            handle_width = min(TRIM_HANDLE_WIDTH, self._rect.width() / 2)
            painter.drawRect(
                QRectF(self._rect.left(), self._rect.top(), handle_width, self._rect.height())
            )
            painter.drawRect(
                QRectF(self._rect.right() - handle_width, self._rect.top(), handle_width, self._rect.height())
            )
        _paint_elided_text(
            painter,
            self._label,
            self._rect.adjusted(8, 0, -8, 0),
            color=QColor(self._tokens.text_on_accent),
            point_size=9,
            bold=True,
        )
        if self._is_linked and self._rect.width() >= 34:
            _paint_text(
                painter,
                "AV",
                x=self._rect.right() - 24,
                y=self._rect.top() + 4,
                color=QColor(self._tokens.text_on_accent),
                point_size=7,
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
    def timeline_width(self) -> Fraction:
        return self._timeline_width

    @property
    def is_clip_selected(self) -> bool:
        return self._is_clip_selected

    @property
    def linked_partner_clip_id(self) -> EntityId | None:
        return self._linked_partner_clip_id

    def set_clip_selected(self, selected: bool) -> None:
        self._is_clip_selected = selected
        self.setZValue(_Z_SELECTED_CLIP if selected else _Z_CLIP)
        self.update()

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None:
        self._tokens = tokens
        self._refresh_theme_brushes()
        self.update()

    def _refresh_theme_brushes(self) -> None:
        self._normal_pen = QPen(QColor(self._tokens.border), 1)
        self._selected_pen = QPen(QColor(self._selected_color()), 3)
        self._brush = QBrush(QColor(self._fill_color()))

    def _fill_color(self) -> str:
        if self._clip_kind is ClipKind.TEXT:
            return self._tokens.accent
        if self._track_kind == TrackKind.AUDIO:
            return self._tokens.audio_clip
        return self._tokens.video_clip

    def _selected_color(self) -> str:
        if self._is_linked:
            return self._tokens.linked_selection
        return self._tokens.selection

    def trim_handle_at(self, scene_pos: QPointF) -> _DragMode | None:
        if not self._is_clip_selected:
            return None
        local_pos = self.mapFromScene(scene_pos)
        if not self.boundingRect().contains(local_pos):
            return None
        if local_pos.x() <= self._rect.left() + TRIM_HANDLE_WIDTH:
            return _DragMode.TRIM_START
        if local_pos.x() >= self._rect.right() - TRIM_HANDLE_WIDTH:
            return _DragMode.TRIM_END
        return None

    def rect(self) -> QRectF:
        return QRectF(self._rect)

    def set_temporary_rect(self, rect: QRectF) -> None:
        self.prepareGeometryChange()
        self._rect = rect
        self.update()


class TimelineScene(QGraphicsScene):
    """Render a TimelineViewModel into an interactive QGraphicsScene."""

    move_intent_created = Signal(object)
    trim_start_intent_created = Signal(object)
    trim_end_intent_created = Signal(object)
    selected_clip_id_changed = Signal(object)
    drag_active_changed = Signal(bool)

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
        self._last_trim_start_intent: TrimClipStartIntent | None = None
        self._last_trim_end_intent: TrimClipEndIntent | None = None
        self._has_handled_left_press: bool = False
        # Direct TimelineScene construction retains its existing visual family
        # without introducing a product theme mode. The private owner replaces
        # this value atomically whenever the product path provides one.
        self._semantic_theme_tokens = _LIGHT_TOKENS
        self.setBackgroundBrush(
            QBrush(QColor(self._semantic_theme_tokens.timeline_background))
        )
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
    def last_trim_start_intent(self) -> TrimClipStartIntent | None:
        return self._last_trim_start_intent

    @property
    def last_trim_end_intent(self) -> TrimClipEndIntent | None:
        return self._last_trim_end_intent

    @property
    def has_handled_left_press(self) -> bool:
        return self._has_handled_left_press

    def take_move_intent(self) -> MoveClipIntent | None:
        intent = self._last_move_intent
        self._last_move_intent = None
        return intent

    def take_trim_start_intent(self) -> TrimClipStartIntent | None:
        intent = self._last_trim_start_intent
        self._last_trim_start_intent = None
        return intent

    def take_trim_end_intent(self) -> TrimClipEndIntent | None:
        intent = self._last_trim_end_intent
        self._last_trim_end_intent = None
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

        selected_ids = {clip_id}
        if selected_item.linked_partner_clip_id is not None:
            selected_ids.add(selected_item.linked_partner_clip_id)
        for item_id, item in self._clip_items.items():
            item.set_clip_selected(item_id in selected_ids)
        self._request_repaint()
        self._set_selected_clip_id(clip_id)

    def clear_clip_selection(self) -> None:
        self._cancel_drag_feedback()
        for item in self._clip_items.values():
            item.set_clip_selected(False)
        self._request_repaint()
        self._set_selected_clip_id(None)

    def cancel_active_drag(self) -> None:
        """Cancel the current visual gesture without creating an edit intent."""

        self._cancel_drag_feedback()
        self._has_handled_left_press = False

    def handle_mouse_press(self, scene_pos: QPointF) -> bool:
        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        self._has_handled_left_press = True
        clip_item = _clip_item_from_graphics_item(
            self.itemAt(scene_pos, QTransform())
        )
        if clip_item is None:
            self.clear_clip_selection()
            return True

        drag_mode = clip_item.trim_handle_at(scene_pos) or _DragMode.MOVE
        self.select_clip(clip_item.clip_id)
        self._set_drag_state(
            _DragState(
                item=clip_item,
                mode=drag_mode,
                press_scene_x=_scene_x_to_fraction(scene_pos),
                original_pos_x=float(clip_item.pos().x()),
                original_pos_y=float(clip_item.pos().y()),
                original_rect=clip_item.rect(),
            )
        )
        return True

    def handle_mouse_move(self, scene_pos: QPointF) -> bool:
        drag_state = self._drag_state
        if drag_state is None:
            return False

        delta = _drag_delta(drag_state, scene_pos)
        if drag_state.mode == _DragMode.MOVE:
            drag_state.item.setPos(
                drag_state.original_pos_x + float(delta),
                drag_state.original_pos_y,
            )
        else:
            drag_state.item.set_temporary_rect(_trim_feedback_rect(drag_state, delta))
        self._request_repaint()
        return True

    def handle_mouse_release(
        self, scene_pos: QPointF
    ) -> MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | None:
        drag_state = self._drag_state
        if drag_state is None:
            self._has_handled_left_press = False
            return None

        delta = _drag_delta(drag_state, scene_pos)
        self._set_drag_state(None)
        self._has_handled_left_press = False
        self._restore_drag_item(drag_state)
        if delta == 0:
            return None

        view_model = self._view_model
        if view_model is None:
            return None

        if drag_state.mode == _DragMode.MOVE:
            intent = MoveClipIntent(
                clip_id=drag_state.item.clip_id,
                new_start=pixel_x_to_time(
                    drag_state.item.timeline_x + delta,
                    pixels_per_second=view_model.pixels_per_second,
                    edit_rate=view_model.edit_rate,
                ),
                target_track_id=None,
            )
            self._last_move_intent = intent
            self.move_intent_created.emit(intent)
            return intent

        new_edge = pixel_x_to_time(
            _trimmed_timeline_x(drag_state, delta),
            pixels_per_second=view_model.pixels_per_second,
            edit_rate=view_model.edit_rate,
        )
        if drag_state.mode == _DragMode.TRIM_START:
            intent = TrimClipStartIntent(
                clip_id=drag_state.item.clip_id,
                new_start=new_edge,
            )
            self._last_trim_start_intent = intent
            self.trim_start_intent_created.emit(intent)
            return intent

        intent = TrimClipEndIntent(
            clip_id=drag_state.item.clip_id,
            new_end=new_edge,
        )
        self._last_trim_end_intent = intent
        self.trim_end_intent_created.emit(intent)
        return intent

    def _semantic_theme_sink_available(self) -> bool:
        return isValid(self)

    def _capture_semantic_theme_snapshot(self) -> object:
        return self._semantic_theme_tokens

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None:
        if not isinstance(tokens, _SemanticThemeTokens):
            raise TypeError("tokens must be _SemanticThemeTokens")
        self._semantic_theme_tokens = tokens
        self.setBackgroundBrush(QBrush(QColor(tokens.timeline_background)))
        if self._grid_item is not None:
            self._grid_item._tokens = tokens
            self._grid_item.update()
        for item in self._clip_items.values():
            item._apply_semantic_theme_tokens(tokens)
        self._request_repaint()

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        if not isinstance(snapshot, _SemanticThemeTokens):
            raise TypeError("timeline theme snapshot must be _SemanticThemeTokens")
        self._apply_semantic_theme_tokens(snapshot)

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
        self.clear_clip_selection()
        self.clear()
        self._clip_items.clear()
        self._grid_item = None
        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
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
            tokens=self._semantic_theme_tokens,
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
        tokens: _SemanticThemeTokens,
    ) -> None:
        grid_item = _TimelineGridItem(
            view_model,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
            content_width=content_width,
            content_height=content_height,
            scene_width=scene_width,
            scene_height=scene_height,
            tokens=tokens,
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
            item = _TimelineClipItem(
                clip,
                QRectF(x, y, width, height),
                self._semantic_theme_tokens,
            )
            self._clip_items[clip.id] = item
            self.addItem(item)

    def _cancel_drag_feedback(self) -> None:
        drag_state = self._drag_state
        if drag_state is not None:
            self._set_drag_state(None)
            self._restore_drag_item(drag_state)

    def _set_selected_clip_id(self, clip_id: EntityId | None) -> None:
        if self._selected_clip_id == clip_id:
            return
        self._selected_clip_id = clip_id
        self.selected_clip_id_changed.emit(clip_id)

    def _set_drag_state(self, drag_state: _DragState | None) -> None:
        was_active = self._drag_state is not None
        is_active = drag_state is not None
        self._drag_state = drag_state
        if was_active != is_active:
            self.drag_active_changed.emit(is_active)

    def _restore_drag_item(self, drag_state: _DragState) -> None:
        drag_state.item.setPos(
            drag_state.original_pos_x,
            drag_state.original_pos_y,
        )
        drag_state.item.set_temporary_rect(drag_state.original_rect)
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
    if drag_state.mode == _DragMode.MOVE:
        return max(delta, -drag_state.item.timeline_x)
    return delta


def _trim_feedback_rect(drag_state: _DragState, delta: Fraction) -> QRectF:
    original_rect = drag_state.original_rect
    if drag_state.mode == _DragMode.TRIM_START:
        left = min(
            original_rect.left() + float(delta),
            original_rect.right() - MIN_CLIP_WIDTH,
        )
        return QRectF(
            left,
            original_rect.top(),
            original_rect.right() - left,
            original_rect.height(),
        )
    right = max(
        original_rect.right() + float(delta),
        original_rect.left() + MIN_CLIP_WIDTH,
    )
    return QRectF(
        original_rect.left(),
        original_rect.top(),
        right - original_rect.left(),
        original_rect.height(),
    )


def _trimmed_timeline_x(drag_state: _DragState, delta: Fraction) -> Fraction:
    if drag_state.mode == _DragMode.TRIM_START:
        return drag_state.item.timeline_x + delta
    return drag_state.item.timeline_x + drag_state.item.timeline_width + delta


def _track_kind_label(kind: TrackKind) -> str:
    return kind.value.upper()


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
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
