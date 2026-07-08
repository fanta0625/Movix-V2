from __future__ import annotations

from fractions import Fraction
from typing import Final

try:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QPen, QTransform
    from PySide6.QtWidgets import (
        QGraphicsItem,
        QGraphicsRectItem,
        QGraphicsScene,
        QGraphicsSceneMouseEvent,
        QGraphicsSimpleTextItem,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.core import EntityId, TrackKind
from movix.ui.viewmodel import ClipKind, ClipView, TimelineViewModel, TrackView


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


class _TimelineClipItem(QGraphicsRectItem):
    """Rendered Clip block with a Core Clip ID for UI selection only."""

    def __init__(self, clip: ClipView, rect: QRectF) -> None:
        super().__init__(rect)
        self._clip_id = clip.id
        self._normal_pen = QPen(_clip_border_color(clip), 1)
        self._selected_pen = QPen(_CLIP_SELECTED_BORDER, 3)
        self.setBrush(QBrush(QColor(clip.color)))
        self.setPen(self._normal_pen)
        self.setZValue(10)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(
            QGraphicsItem.GraphicsItemFlag.ItemClipsChildrenToShape,
            True,
        )

    @property
    def clip_id(self) -> EntityId:
        return self._clip_id

    def set_clip_selected(self, selected: bool) -> None:
        self.setSelected(selected)
        self.setPen(self._selected_pen if selected else self._normal_pen)
        self.setZValue(20 if selected else 10)


class TimelineScene(QGraphicsScene):
    """Render a TimelineViewModel into a read-only QGraphicsScene."""

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)
        self._view_model: TimelineViewModel | None = None
        self._clip_items: dict[EntityId, _TimelineClipItem] = {}
        self._selected_clip_id: EntityId | None = None
        self.setBackgroundBrush(QBrush(_BACKGROUND))
        if view_model is not None:
            self.set_view_model(view_model)

    @property
    def view_model(self) -> TimelineViewModel | None:
        return self._view_model

    @property
    def selected_clip_id(self) -> EntityId | None:
        return self._selected_clip_id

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

    def clear_clip_selection(self) -> None:
        for item in self._clip_items.values():
            item.set_clip_selected(False)
        self._selected_clip_id = None

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.select_at(event.scenePos())

    def _render(self) -> None:
        self.clear()
        self._clip_items.clear()
        self._selected_clip_id = None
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
        self._add_ruler(view_model, timeline_left, timeline_top, content_width)
        self._add_tracks(view_model, timeline_left, timeline_top, content_width)
        self._add_clips(view_model, timeline_left, timeline_top)

    def _add_ruler(
        self,
        view_model: TimelineViewModel,
        timeline_left: float,
        timeline_top: float,
        content_width: float,
    ) -> None:
        ruler_height = float(view_model.ruler_height)
        full_width = GUTTER_WIDTH + content_width
        self.addRect(
            QRectF(SCENE_MARGIN, timeline_top, full_width, ruler_height),
            QPen(_TRACK_BORDER),
            QBrush(_RULER_BACKGROUND),
        )
        _add_text(
            self,
            view_model.timeline_name,
            x=SCENE_MARGIN + 8,
            y=timeline_top + 8,
            color=_TEXT_PRIMARY,
            point_size=9,
            bold=True,
        )

        content_bottom = timeline_top + _fraction_to_float(view_model.content_height)
        for tick in view_model.ticks:
            x = timeline_left + _fraction_to_float(tick.x)
            self.addLine(
                x,
                timeline_top,
                x,
                timeline_top + ruler_height,
                QPen(_TICK_MAJOR),
            )
            self.addLine(
                x,
                timeline_top + ruler_height,
                x,
                content_bottom,
                QPen(_TICK_GRID),
            )
            _add_text(
                self,
                tick.label,
                x=x + 4,
                y=timeline_top + 6,
                color=_TEXT_SECONDARY,
                point_size=8,
            )

    def _add_tracks(
        self,
        view_model: TimelineViewModel,
        timeline_left: float,
        timeline_top: float,
        content_width: float,
    ) -> None:
        for track in view_model.tracks:
            y = timeline_top + _fraction_to_float(track.y)
            background = (
                _TRACK_BACKGROUND
                if track.index % 2 == 0
                else _TRACK_BACKGROUND_ALT
            )
            self.addRect(
                QRectF(SCENE_MARGIN, y, GUTTER_WIDTH + content_width, track.height),
                QPen(_TRACK_BORDER),
                QBrush(background),
            )
            self.addLine(
                timeline_left,
                y,
                timeline_left,
                y + track.height,
                QPen(_TRACK_BORDER),
            )
            self._add_track_label(track, y)

    def _add_track_label(self, track: TrackView, y: float) -> None:
        _add_text(
            self,
            track.name,
            x=SCENE_MARGIN + 8,
            y=y + 10,
            color=_TEXT_PRIMARY,
            point_size=9,
            bold=True,
        )
        _add_text(
            self,
            _track_kind_label(track.kind),
            x=SCENE_MARGIN + 8,
            y=y + 30,
            color=_TEXT_SECONDARY,
            point_size=8,
        )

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
            rect = _TimelineClipItem(clip, QRectF(x, y, width, height))
            self._clip_items[clip.id] = rect
            self.addItem(rect)

            label = QGraphicsSimpleTextItem(clip.label, rect)
            font = QFont()
            font.setPointSize(9)
            font.setBold(True)
            label.setFont(font)
            label.setBrush(QBrush(_CLIP_TEXT))
            label_height = label.boundingRect().height()
            label.setPos(8, max(2.0, (height - label_height) / 2))


def _add_text(
    scene: QGraphicsScene,
    text: str,
    *,
    x: float,
    y: float,
    color: QColor,
    point_size: int,
    bold: bool = False,
) -> QGraphicsSimpleTextItem:
    item = QGraphicsSimpleTextItem(text)
    font = QFont()
    font.setPointSize(point_size)
    font.setBold(bold)
    item.setFont(font)
    item.setBrush(QBrush(color))
    item.setPos(x, y)
    scene.addItem(item)
    return item


def _fraction_to_float(value: Fraction) -> float:
    return float(value)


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
    "TimelineScene",
]
