from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Final

try:
    from PySide6.QtCore import QPointF, QRectF, Qt, Signal
    from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QTransform
    from PySide6.QtWidgets import (
        QApplication,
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

from movix.core import EntityId, Time
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    TIMELINE_GUTTER_WIDTH,
    _DRAG_OVERLAY_Z_ORDER,
    _PixelGeometry,
    _TimelineRenderClip,
    _TimelineRenderEnvelope,
    _TimelineRenderCard,
    _TimelineRenderPlayhead,
    _TimelineRenderProjection,
    _TimelineRenderProjectionOwner,
    _TimelineRenderSnapshot,
    _TimelineRenderTrack,
    _TimelineResourceVisual,
    _TimelineDragOverlay,
    _TimelineDragOverlayVisual,
    _TimelineSelectionVisual,
    _selection_visual,
)

from .semantic_theme import _SemanticThemeTokens, _default_theme_tokens


GUTTER_WIDTH: Final[int] = TIMELINE_GUTTER_WIDTH
SCENE_MARGIN: Final[int] = 16
CLIP_INSET: Final[int] = 6
MIN_CLIP_WIDTH: Final[float] = 1.0
TRIM_HANDLE_WIDTH: Final[float] = 14.0
_PLAYHEAD_LABEL_RESERVE: Final[Fraction] = Fraction(112, 1)
_CLIP_TEXT_INSET_X: Final[float] = 8.0
_CLIP_TEXT_INSET_Y: Final[float] = 2.0
_RESOURCE_STATUS_ROW_HEIGHT: Final[float] = 12.0
_EDGE_GRIP_WIDTH: Final[float] = 4.0
_EDGE_GRIP_HEIGHT: Final[float] = 30.0
_EDGE_GRIP_PRESSED_SCALE: Final[float] = 1.1
_EDGE_GRIP_NEUTRAL_ALPHA: Final[int] = 140
_EDGE_GRIP_GLOW_ALPHA: Final[int] = 120
_TITLE_VISIBLE_WIDTH: Final[float] = 64.0
_STATUS_TEXT_VISIBLE_WIDTH: Final[float] = 120.0
_HIT_TIE_EPSILON: Final[float] = 1e-7

_Z_SELECTED_CLIP: Final[int] = 20


class _DragMode(str, Enum):
    MOVE = "move"
    TRIM_START = "trim_start"
    TRIM_END = "trim_end"


@dataclass(slots=True)
class _DragState:
    visual_key: str
    mode: _DragMode
    press_scene_x: Fraction
    feedback_active: bool


@dataclass(frozen=True, slots=True)
class _TrimBounds:
    clip_id: EntityId
    start_min: Time
    start_max: Time
    end_min: Time
    end_max: Time | None


@dataclass(frozen=True, slots=True)
class _MoveBounds:
    clip_id: EntityId
    start_min: Time
    start_max: Time | None


@dataclass(frozen=True, slots=True)
class _HoverState:
    visual_key: str
    edge: _DragMode | None


@dataclass(frozen=True, slots=True)
class _SharedSeamEntry:
    seam_x: Fraction
    visual_key: str
    edge: _DragMode


@dataclass(frozen=True, slots=True)
class _HitResult:
    item: _TimelineClipItem
    edge: _DragMode | None


class _TimelineGridItem(QGraphicsItem):
    """Painted passive timeline grid, labels, and ruler."""

    def __init__(
        self,
        snapshot: _TimelineRenderSnapshot,
        *,
        timeline_left: float,
        timeline_top: float,
        scene_width: float,
        scene_height: float,
        tokens: _SemanticThemeTokens,
        selection_visual: _TimelineSelectionVisual,
        drag_overlay: _TimelineDragOverlay,
    ) -> None:
        super().__init__()
        self._snapshot = snapshot
        self._timeline_left = timeline_left
        self._timeline_top = timeline_top
        self._scene_rect = QRectF(0, 0, scene_width, scene_height)
        self._tokens = tokens
        self._selection_visual = selection_visual
        self._drag_overlay = drag_overlay
        self._drag_overlay_by_key: dict[str, _TimelineDragOverlayVisual] = {}
        self._refresh_visual_state()
        self.setZValue(snapshot.ruler.z_order)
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
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.fillRect(
            self._scene_rect,
            QColor(self._tokens.timeline_background),
        )
        self._paint_ruler(painter)
        self._paint_tracks(painter)
        self._paint_empty_workspace(painter)
        self._paint_time_grid(painter)
        self._paint_frame(painter)
        painter.restore()

    def _paint_ruler(self, painter: QPainter) -> None:
        ruler = self._snapshot.ruler
        ruler_height = float(ruler.geometry.height)
        ruler_left = SCENE_MARGIN + _fraction_to_float(ruler.geometry.x)
        ruler_width = max(
            _fraction_to_float(ruler.geometry.width),
            self._scene_rect.right() - ruler_left - SCENE_MARGIN,
        )
        ruler_rect = QRectF(
            ruler_left,
            self._timeline_top + _fraction_to_float(ruler.geometry.y),
            ruler_width,
            ruler_height,
        )
        tokens = self._tokens
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(_theme_color(tokens, ruler.theme_token))))
        painter.drawRect(ruler_rect)
        gutter_right = min(self._timeline_left, ruler_rect.right())
        gutter_rect = QRectF(
            ruler_rect.left(),
            ruler_rect.top(),
            max(0.0, gutter_right - ruler_rect.left()),
            ruler_rect.height(),
        )
        painter.setBrush(QBrush(QColor(tokens.panel)))
        painter.drawRect(gutter_rect)
        _paint_elided_text(
            painter,
            ruler.label,
            QRectF(
                ruler_rect.left() + 8,
                ruler_rect.top() + 2,
                max(0.0, gutter_right - ruler_rect.left() - 16),
                max(0.0, ruler_rect.height() - 4),
            ),
            color=QColor(tokens.text_primary),
            point_size=9,
            bold=True,
        )

        tick_positions = tuple(
            (
                tick,
                self._timeline_left
                + _fraction_to_float(tick.geometry.x),
            )
            for tick in self._snapshot.ticks
        )
        for index, (tick, x) in enumerate(tick_positions):
            painter.setPen(
                _cosmetic_pen(
                    QColor(tokens.divider),
                    1.0,
                    Qt.PenStyle.SolidLine,
                )
            )
            painter.drawLine(
                int(round(x)),
                int(round(self._timeline_top)),
                int(round(x)),
                int(round(self._timeline_top + ruler_height)),
            )
            next_x = (
                tick_positions[index + 1][1]
                if index + 1 < len(tick_positions)
                else ruler_rect.right()
            )
            label_left = x + 4
            label_width = max(0.0, next_x - x - 8)
            if label_width <= 0 and index > 0:
                previous_x = tick_positions[index - 1][1]
                label_width = max(
                    0.0,
                    min(_TITLE_VISIBLE_WIDTH, x - previous_x - 8),
                )
                label_left = x - label_width
            _paint_elided_text(
                painter,
                tick.label,
                QRectF(
                    label_left,
                    ruler_rect.top() + 2,
                    label_width,
                    max(0.0, ruler_rect.height() - 4),
                ),
                color=QColor(tokens.text_secondary),
                point_size=8,
            )

    def _paint_time_grid(self, painter: QPainter) -> None:
        content_bottom = self._content_bottom()
        ruler_bottom = self._timeline_top + _fraction_to_float(
            self._snapshot.ruler.geometry.height
        )
        for tick in self._snapshot.ticks:
            x = self._timeline_left + _fraction_to_float(tick.geometry.x)
            painter.setPen(
                _cosmetic_pen(
                    QColor(_theme_color(self._tokens, tick.theme_token)),
                    1.0,
                    Qt.PenStyle.SolidLine,
                )
            )
            painter.drawLine(
                int(round(x)),
                int(round(ruler_bottom)),
                int(round(x)),
                int(round(content_bottom)),
            )

    def _paint_empty_workspace(self, painter: QPainter) -> None:
        model_content_bottom = self._timeline_top + _fraction_to_float(
            self._snapshot.content_height
        )
        workspace_bottom = self._scene_rect.bottom() - SCENE_MARGIN
        if workspace_bottom <= model_content_bottom:
            return
        workspace_left = self._timeline_left
        workspace_right = self._scene_rect.right() - SCENE_MARGIN
        workspace_rect = QRectF(
            workspace_left,
            model_content_bottom,
            max(0.0, workspace_right - workspace_left),
            workspace_bottom - model_content_bottom,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(self._tokens.surface)))
        painter.drawRect(workspace_rect)
        painter.setPen(
            _cosmetic_pen(
                QColor(self._tokens.divider),
                1.0,
                Qt.PenStyle.SolidLine,
            )
        )
        painter.drawLine(
            int(round(workspace_left)),
            int(round(model_content_bottom)),
            int(round(workspace_right)),
            int(round(model_content_bottom)),
        )

    def _content_bottom(self) -> float:
        model_content_bottom = self._timeline_top + _fraction_to_float(
            self._snapshot.content_height
        )
        return max(
            model_content_bottom,
            self._scene_rect.bottom() - SCENE_MARGIN,
        )

    def _paint_tracks(self, painter: QPainter) -> None:
        tokens = self._tokens
        rows: list[tuple[float, float, float, float]] = []
        for track in self._snapshot.tracks:
            y = self._timeline_top + _fraction_to_float(track.geometry.y)
            track_x = SCENE_MARGIN + _fraction_to_float(track.geometry.x)
            track_width = max(
                _fraction_to_float(track.geometry.width),
                self._scene_rect.right() - track_x - SCENE_MARGIN,
            )
            track_height = _fraction_to_float(track.geometry.height)
            background = _theme_color(tokens, track.theme_token)
            track_rect = QRectF(
                track_x,
                y,
                track_width,
                track_height,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(background)))
            painter.drawRect(track_rect)
            gutter_right = min(self._timeline_left, track_rect.right())
            gutter_rect = QRectF(
                track_rect.left(),
                track_rect.top(),
                max(0.0, gutter_right - track_rect.left()),
                track_rect.height(),
            )
            painter.setBrush(QBrush(QColor(tokens.panel)))
            painter.drawRect(gutter_rect)
            self._paint_track_label(
                painter,
                track,
                y,
                track_x=track_x,
                track_width=track_width,
                track_height=track_height,
            )
            rows.append(
                (
                    y,
                    track_height,
                    track_x,
                    track_x + track_width,
                )
            )

        divider_pen = _cosmetic_pen(
            QColor(tokens.divider),
            1.0,
            Qt.PenStyle.SolidLine,
        )
        painter.setPen(divider_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index, (y, height, track_x, track_right) in enumerate(rows):
            if index == 0:
                boundary_y = y
            else:
                previous_y, previous_height, _, _ = rows[index - 1]
                previous_bottom = previous_y + previous_height
                boundary_y = (previous_bottom + y) / 2
            painter.drawLine(
                int(round(track_x)),
                int(round(boundary_y)),
                int(round(track_right)),
                int(round(boundary_y)),
            )
        if rows:
            last_y, last_height, track_x, track_right = rows[-1]
            painter.drawLine(
                int(round(track_x)),
                int(round(last_y + last_height)),
                int(round(track_right)),
                int(round(last_y + last_height)),
            )

    def _paint_track_label(
        self,
        painter: QPainter,
        track: _TimelineRenderTrack,
        y: float,
        *,
        track_x: float,
        track_width: float,
        track_height: float,
    ) -> None:
        gutter_right = min(self._timeline_left, track_x + track_width)
        label_width = max(0.0, gutter_right - track_x - 16)
        _paint_elided_text(
            painter,
            track.label,
            QRectF(
                track_x + 8,
                y + 4,
                label_width,
                max(0.0, min(22.0, track_height - 4)),
            ),
            color=QColor(self._tokens.text_primary),
            point_size=9,
            bold=True,
        )
        _paint_elided_text(
            painter,
            _track_kind_label(track.visual_kind),
            QRectF(
                track_x + 8,
                y + 26,
                label_width,
                max(0.0, track_height - 26),
            ),
            color=QColor(self._tokens.text_secondary),
            point_size=8,
        )

    def _paint_frame(self, painter: QPainter) -> None:
        ruler = self._snapshot.ruler
        ruler_left = SCENE_MARGIN + _fraction_to_float(ruler.geometry.x)
        ruler_width = max(
            _fraction_to_float(ruler.geometry.width),
            self._scene_rect.right() - ruler_left - SCENE_MARGIN,
        )
        ruler_rect = QRectF(
            ruler_left,
            self._timeline_top + _fraction_to_float(ruler.geometry.y),
            ruler_width,
            _fraction_to_float(ruler.geometry.height),
        )
        content_bottom = self._content_bottom()
        frame_rect = QRectF(
            ruler_rect.left(),
            ruler_rect.top(),
            ruler_rect.width(),
            max(0.0, content_bottom - ruler_rect.top()),
        )
        painter.setPen(
            _cosmetic_pen(
                QColor(self._tokens.border),
                1.0,
                Qt.PenStyle.SolidLine,
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame_rect)
        painter.setPen(
            _cosmetic_pen(
                QColor(self._tokens.divider),
                1.0,
                Qt.PenStyle.SolidLine,
            )
        )
        painter.drawLine(
            int(round(self._timeline_left)),
            int(round(ruler_rect.top())),
            int(round(self._timeline_left)),
            int(round(content_bottom)),
        )

    def set_selection_visual(self, selection_visual: _TimelineSelectionVisual) -> None:
        if not isinstance(selection_visual, _TimelineSelectionVisual):
            raise TypeError("selection_visual must be _TimelineSelectionVisual")
        self._selection_visual = selection_visual
        self._refresh_visual_state()
        self.update()

    def set_drag_overlay(self, drag_overlay: _TimelineDragOverlay) -> None:
        if not isinstance(drag_overlay, _TimelineDragOverlay):
            raise TypeError("drag_overlay must be a _TimelineDragOverlay")
        self._drag_overlay = drag_overlay
        self._refresh_visual_state()
        self.update()

    def _refresh_visual_state(self) -> None:
        self._drag_overlay_by_key = {
            item.visual_key: item for item in self._drag_overlay.clips
        }

    def _geometry_for_visual(
        self,
        visual_key: str,
        geometry: _PixelGeometry,
    ) -> _PixelGeometry:
        overlay = self._drag_overlay_by_key.get(visual_key)
        return geometry if overlay is None else overlay.geometry


class _TimelinePlayheadItem(QGraphicsItem):
    """Paint one immutable playhead leaf visual above grid and clips."""

    def __init__(
        self,
        visual: _TimelineRenderPlayhead,
        *,
        timeline_left: float,
        timeline_top: float,
        tokens: _SemanticThemeTokens,
    ) -> None:
        super().__init__()
        self._visual = visual
        self._timeline_left = timeline_left
        self._timeline_top = timeline_top
        self._tokens = tokens
        self._bounds = self._build_bounds()
        self.setZValue(visual.z_order)
        _disable_item_mouse_events(self)

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(
        self,
        painter: QPainter,
        option: object,
        widget: object | None = None,
    ) -> None:
        del option, widget
        line = self._geometry_rect(self._visual.line_geometry)
        handle = self._geometry_rect(self._visual.handle_geometry)
        color = QColor(_theme_color(self._tokens, self._visual.theme_token))

        painter.save()
        line_pen = QPen(
            color,
            max(1.0, _fraction_to_float(self._visual.line_geometry.width)),
        )
        line_pen.setStyle(_playhead_line_style(self._visual.temporal_token))
        painter.setPen(line_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        center_x = (line.left() + line.right()) / 2
        painter.drawLine(
            QPointF(center_x, line.top()),
            QPointF(center_x, line.bottom()),
        )

        handle_pen = QPen(color, 1)
        if self._visual.temporal_token == "after_eos":
            handle_pen.setStyle(Qt.PenStyle.DashLine)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            handle_pen.setStyle(Qt.PenStyle.SolidLine)
            painter.setBrush(QBrush(color))
        painter.setPen(handle_pen)
        painter.drawRect(handle)
        if self._visual.temporal_token == "at_eos":
            painter.drawLine(
                QPointF(handle.left(), handle.bottom()),
                QPointF(handle.right(), handle.bottom()),
            )

        _paint_text(
            painter,
            self._visual.label,
            x=handle.right() + 4,
            y=self._timeline_top + 4,
            color=QColor(self._tokens.text_primary),
            point_size=8,
            bold=True,
        )
        painter.restore()

    def _geometry_rect(self, geometry: _PixelGeometry) -> QRectF:
        return QRectF(
            self._timeline_left + _fraction_to_float(geometry.x),
            self._timeline_top + _fraction_to_float(geometry.y),
            max(1.0, _fraction_to_float(geometry.width)),
            max(1.0, _fraction_to_float(geometry.height)),
        )

    def _build_bounds(self) -> QRectF:
        line = self._geometry_rect(self._visual.line_geometry)
        handle = self._geometry_rect(self._visual.handle_geometry)
        return line.united(handle).adjusted(
            -2,
            -2,
            _fraction_to_float(_PLAYHEAD_LABEL_RESERVE),
            2,
        )

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None:
        self._tokens = tokens
        self.update()


class _TimelineClipItem(QGraphicsItem):
    """Rendered Clip block addressed by an opaque visual key."""

    def __init__(
        self,
        card: _TimelineRenderCard,
        rect: QRectF,
        tokens: _SemanticThemeTokens,
        *,
        resource_visuals: tuple[_TimelineResourceVisual, ...] = (),
    ) -> None:
        super().__init__()
        self._visual_key = card.visual_key
        self._timeline_x = card.geometry.x
        self._timeline_width = card.geometry.width
        self._label = card.label
        self._linked_card_key = (
            card.visual_key if card.companion_visual_key is not None else None
        )
        self._resource_roles = {card.primary_visual_key: card.primary_role}
        if card.companion_visual_key is not None and card.companion_role is not None:
            self._resource_roles[card.companion_visual_key] = card.companion_role
        self._resource_visuals = tuple(resource_visuals)
        if any(
            visual.visual_key not in card.member_visual_keys
            for visual in self._resource_visuals
        ):
            raise ValueError("resource visual key must belong to the card")
        self._resource_visual = (
            self._resource_visuals[0] if len(self._resource_visuals) == 1 else None
        )
        self._theme_token = card.theme_token
        self._z_order = card.z_order
        self._base_rect = QRectF(rect)
        self._rect = QRectF(rect)
        self._drag_overlay: _TimelineDragOverlayVisual | None = None
        self._feedback_code: str | None = None
        self._selection_tokens: frozenset[str] = frozenset()
        self._interaction_highlighted = False
        self._interaction_primary = False
        self._interaction_edge: _DragMode | None = None
        self._interaction_pressed = False
        self._tokens = tokens
        self._normal_pen = QPen()
        self._selected_pen = QPen()
        self._brush = QBrush()
        self._refresh_theme_brushes()
        self.setZValue(card.z_order)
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
        painter.setPen(self._outline_pen())
        painter.setBrush(self._brush)
        painter.drawRect(self._rect)
        if self._resource_visuals or self._resource_visual is not None:
            self._paint_resource_visual(painter)
        horizontal_scale = _horizontal_painter_scale(painter)
        visible_width = self._rect.width() * horizontal_scale
        title_rect, status_rect = self._text_layout(
            horizontal_scale=horizontal_scale
        )
        title_color, title_point_size, title_bold = self._title_style()
        _paint_elided_text(
            painter,
            self._label,
            title_rect,
            color=QColor(title_color),
            point_size=title_point_size,
            bold=title_bold,
        )
        status_text = self._status_text()
        if status_rect is not None and status_text is not None:
            _paint_elided_text(
                painter,
                status_text,
                status_rect,
                color=QColor(self._tokens.text_secondary),
                point_size=7,
            )
        if self._linked_card_key is not None:
            mark_x = (
                self._rect.center().x() - 3
                if visible_width < 34
                else self._rect.right() - 14 / horizontal_scale
            )
            _paint_text(
                painter,
                "AV",
                x=max(self._rect.left() + 2, mark_x),
                y=self._rect.top() + 4,
                color=QColor(self._tokens.text_on_accent),
                point_size=7,
                bold=True,
            )
        if self._feedback_code is not None:
            feedback_rect = self._rect.adjusted(4, 4, -4, -4)
            _paint_elided_text(
                painter,
                self._feedback_code,
                feedback_rect,
                color=QColor(self._tokens.text_on_accent),
                point_size=7,
                bold=True,
            )
        self._paint_handles(painter)
        painter.restore()

    def _text_layout(
        self,
        *,
        horizontal_scale: float | None = None,
    ) -> tuple[QRectF, QRectF | None]:
        if horizontal_scale is None:
            horizontal_scale = self._horizontal_view_scale()
        visible_width = self._rect.width() * horizontal_scale
        if visible_width < _TITLE_VISIBLE_WIDTH:
            return QRectF(), None
        horizontal_inset = _CLIP_TEXT_INSET_X / horizontal_scale
        text_rect = self._rect.adjusted(
            horizontal_inset,
            _CLIP_TEXT_INSET_Y,
            -horizontal_inset,
            -_CLIP_TEXT_INSET_Y,
        )
        has_resource_status = (
            visible_width >= _STATUS_TEXT_VISIBLE_WIDTH
            and self._status_text() is not None
        )
        if not has_resource_status or text_rect.height() <= 0:
            return self._title_rect(text_rect, horizontal_scale), None

        status_height = min(
            _RESOURCE_STATUS_ROW_HEIGHT,
            text_rect.height() / 2,
        )
        title_height = text_rect.height() - status_height
        if title_height <= 0 or status_height <= 0:
            return self._title_rect(text_rect, horizontal_scale), None
        title_rect = self._title_rect(
            QRectF(
                text_rect.left(),
                text_rect.top(),
                text_rect.width(),
                title_height,
            ),
            horizontal_scale,
        )
        status_rect = QRectF(
            text_rect.left(),
            text_rect.top() + title_height,
            text_rect.width(),
            status_height,
        )
        return title_rect, status_rect

    def _title_style(self) -> tuple[str, int, bool]:
        return self._tokens.text_on_accent, 9, True

    def _title_rect(
        self,
        text_rect: QRectF,
        horizontal_scale: float,
    ) -> QRectF:
        del horizontal_scale
        return text_rect

    def _paint_resource_visual(self, painter: QPainter) -> None:
        resource_rect = self._rect.adjusted(2, 2, -2, -2)
        if resource_rect.width() <= 0 or resource_rect.height() <= 0:
            return
        entries = self._resource_paint_entries(resource_rect)
        for role, visual, visual_rect in entries:
            if visual.placeholder_style == "none":
                continue
            color = QColor(self._tokens.thumbnail_placeholder)
            fill = QColor(color)
            if visual.placeholder_style == "pending":
                fill_alpha = 56
                line_style = Qt.PenStyle.DashLine
            elif visual.placeholder_style == "unverified":
                fill_alpha = 44
                line_style = Qt.PenStyle.DashLine
            else:
                fill_alpha = 72
                line_style = Qt.PenStyle.DotLine
            fill.setAlpha(fill_alpha)
            painter.save()
            painter.setPen(QPen(color, 1, line_style))
            painter.setBrush(QBrush(fill, Qt.BrushStyle.BDiagPattern))
            painter.drawRect(visual_rect)
            if role in {"video", "audio"}:
                _paint_text(
                    painter,
                    role[0].upper(),
                    x=visual_rect.left() + 3,
                    y=visual_rect.top() + 3,
                    color=QColor(self._tokens.text_on_accent),
                    point_size=7,
                    bold=True,
                )
            painter.restore()

    def _status_text(self) -> str | None:
        values = []
        for role, visual in self._resource_visual_entries():
            if visual.placeholder_style != "none":
                values.append(f"{role.upper()}: {visual.status_text}")
        if self._feedback_code is not None:
            values.append(f"Edit rejected: {self._feedback_code}")
        return " | ".join(values) if values else None

    def _resource_visual_entries(
        self,
    ) -> tuple[tuple[str, _TimelineResourceVisual], ...]:
        visuals = self._resource_visuals
        if len(visuals) <= 1:
            visuals = (
                ()
                if self._resource_visual is None
                else (self._resource_visual,)
            )
        entries: list[tuple[str, _TimelineResourceVisual]] = []
        used_keys: set[str] = set()
        for role in ("video", "audio", "member"):
            for visual in visuals:
                if visual.visual_key in used_keys:
                    continue
                visual_role = self._resource_roles.get(
                    visual.visual_key,
                    "member",
                )
                if visual_role == role:
                    entries.append((role, visual))
                    used_keys.add(visual.visual_key)
        for visual in visuals:
            if visual.visual_key not in used_keys:
                entries.append(
                    (
                        self._resource_roles.get(
                            visual.visual_key,
                            "member",
                        ),
                        visual,
                    )
                )
        return tuple(entries)

    def _resource_paint_entries(
        self,
        resource_rect: QRectF,
    ) -> tuple[tuple[str, _TimelineResourceVisual, QRectF], ...]:
        entries = self._resource_visual_entries()
        visuals_by_role = {role: visual for role, visual in entries}
        video = visuals_by_role.get("video")
        audio = visuals_by_role.get("audio")
        if video is not None and audio is not None:
            audio_height = resource_rect.height() / 4
            return (
                ("video", video, resource_rect),
                (
                    "audio",
                    audio,
                    QRectF(
                        resource_rect.left(),
                        resource_rect.bottom() - audio_height,
                        resource_rect.width(),
                        audio_height,
                    ),
                ),
            )
        return tuple(
            (role, visual, resource_rect)
            for role, visual in entries
        )

    def pen(self) -> QPen:
        return self._selected_pen if self.is_clip_selected else self._normal_pen

    @property
    def visual_key(self) -> str:
        return self._visual_key

    @property
    def timeline_x(self) -> Fraction:
        return self._timeline_x

    @property
    def timeline_width(self) -> Fraction:
        return self._timeline_width

    @property
    def is_clip_selected(self) -> bool:
        return bool(self._selection_tokens)

    @property
    def selection_visual_tokens(self) -> frozenset[str]:
        return self._selection_tokens

    @property
    def linked_card_key(self) -> str | None:
        return self._linked_card_key

    @property
    def resource_visual(self) -> _TimelineResourceVisual | None:
        return self._resource_visual

    @property
    def resource_visuals(self) -> tuple[_TimelineResourceVisual, ...]:
        return self._resource_visuals

    @property
    def rejection_code(self) -> str | None:
        return self._feedback_code

    def set_rejection_feedback(self, code: str | None) -> None:
        if code is not None and (not isinstance(code, str) or not code.strip()):
            raise ValueError("rejection code must be a non-empty string or None")
        self._feedback_code = code
        self.update()

    def set_selection_visual(self, tokens: frozenset[str]) -> None:
        if not isinstance(tokens, frozenset):
            raise TypeError("tokens must be a frozenset")
        if any(type(token) is not str for token in tokens):
            raise TypeError("tokens must contain strings")
        self._selection_tokens = tokens
        self._refresh_z_order()
        self.update()

    def set_interaction_visual(
        self,
        *,
        highlighted: bool,
        primary: bool,
        edge: _DragMode | None,
        pressed: bool = False,
    ) -> None:
        next_state = (highlighted, primary, edge, pressed)
        current_state = (
            self._interaction_highlighted,
            self._interaction_primary,
            self._interaction_edge,
            self._interaction_pressed,
        )
        if next_state == current_state:
            return
        self._interaction_highlighted = highlighted
        self._interaction_primary = primary
        self._interaction_edge = edge
        self._interaction_pressed = pressed
        self.update()

    @property
    def drag_overlay(self) -> _TimelineDragOverlayVisual | None:
        return self._drag_overlay

    def set_drag_overlay(
        self,
        overlay: _TimelineDragOverlayVisual | None,
        rect: QRectF | None,
    ) -> None:
        if overlay is not None and not isinstance(
            overlay, _TimelineDragOverlayVisual
        ):
            raise TypeError("overlay must be a _TimelineDragOverlayVisual or None")
        if overlay is None:
            next_rect = self._base_rect
        else:
            if not isinstance(rect, QRectF):
                raise TypeError("rect must be a QRectF for an active overlay")
            next_rect = rect
        self.prepareGeometryChange()
        self._drag_overlay = overlay
        self._rect = QRectF(next_rect)
        self._refresh_z_order()
        self.update()

    def _refresh_z_order(self) -> None:
        if self._drag_overlay is not None:
            self.setZValue(self._drag_overlay.z_order)
        else:
            self.setZValue(_Z_SELECTED_CLIP if self._selection_tokens else self._z_order)

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None:
        self._tokens = tokens
        self._refresh_theme_brushes()
        self.update()

    def _refresh_theme_brushes(self) -> None:
        self._normal_pen = _cosmetic_pen(
            QColor(self._tokens.border),
            1,
            Qt.PenStyle.SolidLine,
        )
        self._selected_pen = _cosmetic_pen(
            QColor(self._selected_color()),
            2,
            Qt.PenStyle.SolidLine,
        )
        self._brush = QBrush(QColor(self._fill_color()))

    def _fill_color(self) -> str:
        return _theme_color(self._tokens, self._theme_token)

    def _selected_color(self) -> str:
        if self._linked_card_key is not None:
            return self._tokens.linked_selection
        return self._tokens.selection

    def _outline_pen(self) -> QPen:
        if not (
            self.is_clip_selected
            or self._interaction_highlighted
            or self._drag_overlay is not None
        ):
            return self._normal_pen
        if self._is_primary_visual:
            return self._selected_pen
        return _cosmetic_pen(
            QColor(self._selected_color()),
            1,
            Qt.PenStyle.DashLine,
        )

    @property
    def _is_primary_visual(self) -> bool:
        return "primary" in self._selection_tokens or self._interaction_primary

    def _paint_handles(self, painter: QPainter) -> None:
        overlay_mode = (
            None if self._drag_overlay is None else self._drag_overlay.mode
        )
        if overlay_mode == _DragMode.MOVE.value:
            return
        if overlay_mode in {
            _DragMode.TRIM_START.value,
            _DragMode.TRIM_END.value,
        }:
            self._paint_edge_handle(
                painter,
                _DragMode(overlay_mode),
                active=True,
                pressed=True,
            )
            return
        if self._interaction_pressed and self._interaction_edge is not None:
            self._paint_edge_handle(
                painter,
                self._interaction_edge,
                active=True,
                pressed=True,
            )
            return
        if not self._interaction_highlighted:
            return
        for mode in (_DragMode.TRIM_START, _DragMode.TRIM_END):
            self._paint_edge_handle(
                painter,
                mode,
                active=mode is self._interaction_edge,
                pressed=False,
            )

    def _paint_edge_handle(
        self,
        painter: QPainter,
        mode: _DragMode,
        *,
        active: bool,
        pressed: bool,
    ) -> None:
        horizontal_scale = _horizontal_painter_scale(painter)
        grip_rect = _edge_grip_rect(
            self._rect,
            mode,
            horizontal_scale=horizontal_scale,
            pressed=pressed,
        )
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        grip_color = QColor(self._tokens.text_on_accent)
        grip_color.setAlpha(_EDGE_GRIP_NEUTRAL_ALPHA)
        if active:
            glow_color = QColor(self._tokens.accent_violet)
            glow_color.setAlpha(_EDGE_GRIP_GLOW_ALPHA)
            glow_inset_x = 2 / horizontal_scale
            glow_rect = grip_rect.adjusted(
                -glow_inset_x,
                -2,
                glow_inset_x,
                2,
            )
            painter.setBrush(QBrush(glow_color))
            painter.drawRoundedRect(
                glow_rect,
                2 / horizontal_scale,
                2,
            )
        painter.setBrush(QBrush(grip_color))
        painter.drawRoundedRect(
            grip_rect,
            1 / horizontal_scale,
            1,
        )
        painter.restore()

    def edge_hit_candidates(
        self,
        scene_pos: QPointF,
        *,
        horizontal_scale: float,
    ) -> tuple[tuple[_DragMode, float], ...]:
        local_pos = self.mapFromScene(scene_pos)
        if not self._rect.top() <= local_pos.y() <= self._rect.bottom():
            return ()
        half_lane = TRIM_HANDLE_WIDTH / (2 * horizontal_scale)
        candidates = []
        for mode, edge_x in (
            (_DragMode.TRIM_START, self._rect.left()),
            (_DragMode.TRIM_END, self._rect.right()),
        ):
            distance = abs(local_pos.x() - edge_x)
            if distance <= half_lane:
                candidates.append((mode, distance))
        return tuple(candidates)

    def contains_body_at(self, scene_pos: QPointF) -> bool:
        return self._rect.contains(self.mapFromScene(scene_pos))

    def _horizontal_view_scale(self) -> float:
        scene = self.scene()
        if scene is None or not scene.views():
            return 1.0
        scale = abs(scene.views()[0].transform().m11())
        return scale if scale > 0 else 1.0

    def trim_handle_at(self, scene_pos: QPointF) -> _DragMode | None:
        candidates = self.edge_hit_candidates(
            scene_pos,
            horizontal_scale=self._horizontal_view_scale(),
        )
        if len(candidates) != 1:
            return None
        return candidates[0][0]

    def rect(self) -> QRectF:
        return QRectF(self._rect)

class TimelineScene(QGraphicsScene):
    """Render a private Timeline projection into an interactive QGraphicsScene.

    A supplied TimelineViewModel is consumed to build the projection; the
    scene retains only projection data, adapter EntityId mappings, and
    transient interaction state.
    """

    move_intent_created = Signal(object)
    trim_start_intent_created = Signal(object)
    trim_end_intent_created = Signal(object)
    selected_clip_id_changed = Signal(object)
    selection_changed = Signal(object)
    drag_active_changed = Signal(bool)
    render_envelope_changed = Signal(object)

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)
        self._render_owner: _TimelineRenderProjectionOwner | None = None
        self._render_envelope: _TimelineRenderEnvelope | None = None
        self._projection: _TimelineRenderProjection | None = None
        self._clip_items: dict[EntityId, _TimelineClipItem] = {}
        self._grid_item: _TimelineGridItem | None = None
        self._playhead_item: _TimelinePlayheadItem | None = None
        self._selection_visual = _TimelineSelectionVisual(())
        self._drag_overlay = _TimelineDragOverlay(())
        self._selected_clip_id: EntityId | None = None
        self._drag_state: _DragState | None = None
        self._active_move_bounds: _MoveBounds | None = None
        self._active_trim_bounds: _TrimBounds | None = None
        self._hover_state: _HoverState | None = None
        self._shared_seam_entry: _SharedSeamEntry | None = None
        self._last_hit_scene_x: Fraction | None = None
        self._last_move_intent: MoveClipIntent | None = None
        self._last_trim_start_intent: TrimClipStartIntent | None = None
        self._last_trim_end_intent: TrimClipEndIntent | None = None
        self._has_handled_left_press: bool = False
        self._feedback_clip_id: EntityId | None = None
        self._feedback_code: str | None = None
        # Direct construction still consumes the same package resource as the
        # application owner; it does not create an application or theme owner.
        self._semantic_theme_tokens = _default_theme_tokens()
        self.setBackgroundBrush(
            QBrush(QColor(self._semantic_theme_tokens.timeline_background))
        )
        if view_model is not None:
            self.set_view_model(view_model)

    @property
    def selected_clip_id(self) -> EntityId | None:
        return self._selected_clip_id

    @property
    def _content_origin(self) -> tuple[Fraction, Fraction]:
        return (
            Fraction(SCENE_MARGIN + GUTTER_WIDTH, 1),
            Fraction(SCENE_MARGIN, 1),
        )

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

    def _set_timeline_rejection_feedback(
        self,
        clip_id: EntityId | None,
        code: str | None,
    ) -> bool:
        if clip_id is None or code is None:
            return False
        projection = self._projection
        if projection is None:
            return False
        try:
            primary_clip_id = projection._pointer_primary_clip_id(clip_id)
        except (KeyError, TypeError):
            return False
        item = self._clip_items.get(primary_clip_id)
        if item is None:
            return False
        self._feedback_clip_id = primary_clip_id
        self._feedback_code = code
        item.set_rejection_feedback(code)
        self._request_repaint()
        return True

    def _clear_timeline_rejection_feedback(self) -> None:
        self._feedback_clip_id = None
        self._feedback_code = None
        for item in self._clip_items.values():
            item.set_rejection_feedback(None)
        self._request_repaint()

    def _set_active_trim_bounds(
        self,
        *,
        clip_id: EntityId,
        start_min: Time,
        start_max: Time,
        end_min: Time,
        end_max: Time | None,
    ) -> bool:
        drag_state = self._drag_state
        projection = self._projection
        if (
            drag_state is None
            or projection is None
            or projection._resolve_clip_id(drag_state.visual_key) != clip_id
        ):
            return False
        if drag_state.mode is _DragMode.MOVE:
            return True
        self._active_trim_bounds = _TrimBounds(
            clip_id,
            start_min,
            start_max,
            end_min,
            end_max,
        )
        return True

    def _set_active_move_bounds(
        self,
        *,
        clip_id: EntityId,
        start_min: Time,
        start_max: Time | None,
    ) -> bool:
        drag_state = self._drag_state
        projection = self._projection
        if (
            drag_state is None
            or projection is None
            or projection._resolve_clip_id(drag_state.visual_key) != clip_id
        ):
            return False
        if drag_state.mode is not _DragMode.MOVE:
            return True
        self._active_move_bounds = _MoveBounds(
            clip_id,
            start_min,
            start_max,
        )
        return True

    def set_view_model(self, view_model: TimelineViewModel) -> None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        owner = self._render_owner
        if owner is None:
            owner = _TimelineRenderProjectionOwner(
                tab_id="__direct_timeline_scene__",
                session_id="__direct_timeline_scene__",
                runtime_id="__direct_timeline_scene__",
                runtime_generation=0,
            )
            self._render_owner = owner
        current = owner.envelope
        if current is None:
            tab_id = "__direct_timeline_scene__"
            session_id = "__direct_timeline_scene__"
            runtime_id = "__direct_timeline_scene__"
            runtime_generation = 0
            tab_revision = 0
            session_revision = 0
            project_revision = 0
            runtime_revision = 0
            selection_correlation = "__direct_selection__"
            expected_renderer_epoch = owner.renderer_epoch
            expected_render_generation = owner.render_generation
        else:
            tab_id = current.tab_id
            session_id = current.session_id
            runtime_id = current.runtime_id
            runtime_generation = current.runtime_generation
            tab_revision = current.tab_revision
            session_revision = current.session_revision
            project_revision = current.project_revision
            runtime_revision = current.runtime_revision
            selection_correlation = current.selection_correlation
            expected_renderer_epoch = owner.renderer_epoch
            expected_render_generation = owner.render_generation
        envelope = owner.publish_view_model(
            view_model,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )
        if envelope is None or not self._set_render_envelope(envelope):
            raise RuntimeError("Timeline render envelope publication was rejected")

    def _set_render_owner(self, owner: _TimelineRenderProjectionOwner) -> None:
        if not isinstance(owner, _TimelineRenderProjectionOwner):
            raise TypeError("owner must be a _TimelineRenderProjectionOwner")
        if self._render_owner is not None and self._render_owner is not owner:
            raise RuntimeError("Timeline render owner cannot be replaced")
        self._render_owner = owner
        self._projection = owner.projection
        if owner.envelope is not None:
            self._set_render_envelope(owner.envelope)

    def _set_render_envelope(self, envelope: _TimelineRenderEnvelope) -> bool:
        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        owner = self._render_owner
        projection = None if owner is None else owner.projection
        if (
            owner is None
            or projection is None
            or not owner.accepts(envelope)
        ):
            return False
        previous = self._render_envelope
        snapshot_changed = (
            previous is not None and previous.snapshot is not envelope.snapshot
        )
        if snapshot_changed:
            self._clear_shared_seam_state()
            self._hover_state = None
            self._set_drag_state(None)
            self._has_handled_left_press = False
        if self.has_active_drag and not envelope.drag_overlay.clips:
            self._set_drag_state(None)
        self._projection = projection
        self._render_envelope = envelope
        self._selection_visual = envelope.selection_visual
        self._drag_overlay = envelope.drag_overlay
        self._render(emit_selection=False)
        self._apply_render_selection(envelope)
        self._apply_drag_overlay(envelope.drag_overlay)
        self._apply_interaction_visuals()
        self.render_envelope_changed.emit(envelope)
        return True

    def _revoke_render_envelope(self) -> None:
        self._clear_shared_seam_state()
        self._set_drag_state(None)
        self._hover_state = None
        self._render_envelope = None
        self._projection = None
        self._selection_visual = _TimelineSelectionVisual(())
        self._drag_overlay = _TimelineDragOverlay(())
        self._selected_clip_id = None
        self._feedback_clip_id = None
        self._feedback_code = None
        self._has_handled_left_press = False
        self._render(emit_selection=False)
        self._set_view_cursor(Qt.CursorShape.ArrowCursor)

    def select_at(
        self,
        scene_pos: QPointF,
        *,
        modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> EntityId | None:
        hit = self._hit_test_at(scene_pos)
        if hit is None:
            self.clear_clip_selection()
            return None
        clip_id = self._clip_id_for_item(hit.item)
        self.select_clip(clip_id, modifiers=modifiers)
        return clip_id

    def select_clip(
        self,
        clip_id: EntityId,
        *,
        modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        projection = self._projection
        if projection is None:
            raise RuntimeError("Timeline scene has no render projection")
        primary_clip_id = projection._pointer_primary_clip_id(clip_id)
        try:
            self._clip_items[primary_clip_id]
        except KeyError as error:
            raise ValueError(
                f"Clip is not visible in this scene: {clip_id}"
            ) from error
        selected_clip_ids = self._selection_pointer_ids()
        selection_modifier = _selection_modifier_active(modifiers)
        if selection_modifier and primary_clip_id in selected_clip_ids:
            selected_clip_ids = tuple(
                selected
                for selected in selected_clip_ids
                if selected != primary_clip_id
            )
        elif selection_modifier:
            selected_clip_ids = (*selected_clip_ids, primary_clip_id)
        else:
            selected_clip_ids = (primary_clip_id,)
        next_primary = (
            primary_clip_id
            if primary_clip_id in selected_clip_ids
            else (selected_clip_ids[-1] if selected_clip_ids else None)
        )
        selection_visual = _selection_visual(
            projection,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=next_primary,
        )
        if selection_visual is None:
            raise ValueError(f"Clip is not visible in this scene: {clip_id}")
        self._apply_selection_visual(selection_visual, emit_selection=True)

    def clear_clip_selection(self) -> None:
        self._clear_clip_selection(emit_selection=True)

    def _clear_clip_selection(self, *, emit_selection: bool) -> None:
        self._cancel_drag_feedback()
        self._apply_selection_visual(
            _TimelineSelectionVisual(()),
            emit_selection=emit_selection,
        )

    def _apply_render_selection(self, envelope: _TimelineRenderEnvelope) -> None:
        self._apply_selection_visual(
            envelope.selection_visual,
            emit_selection=False,
        )

    def _apply_selection_visual(
        self,
        selection_visual: _TimelineSelectionVisual,
        *,
        emit_selection: bool,
    ) -> None:
        if not isinstance(selection_visual, _TimelineSelectionVisual):
            raise TypeError("selection_visual must be _TimelineSelectionVisual")
        self._selection_visual = selection_visual
        clip_tokens_by_key = {
            item.visual_key: item.tokens for item in selection_visual.clips
        }
        for item in self._clip_items.values():
            item.set_selection_visual(
                clip_tokens_by_key.get(item.visual_key, frozenset())
            )
        if self._grid_item is not None:
            self._grid_item.set_selection_visual(selection_visual)
        primary_clip_id = None
        projection = self._projection
        if projection is not None:
            primary_visual = next(
                (
                    item.visual_key
                    for item in selection_visual.clips
                    if "primary" in item.tokens
                ),
                None,
            )
            if primary_visual is not None:
                primary_clip_id = projection._resolve_clip_id(primary_visual)
        self._set_selected_clip_id(primary_clip_id, emit=emit_selection)
        if emit_selection:
            self.selection_changed.emit(self._selection_pointer_ids())
        self._apply_interaction_visuals()
        self._request_repaint()

    def cancel_active_drag(self) -> None:
        """Cancel the current visual gesture without creating an edit intent."""

        self._clear_shared_seam_state()
        self._cancel_drag_feedback()
        self._has_handled_left_press = False
        self._set_hover_state(None)
        self._set_view_cursor(Qt.CursorShape.ArrowCursor)

    def _publish_drag_overlay(self, drag_overlay: _TimelineDragOverlay) -> bool:
        if not isinstance(drag_overlay, _TimelineDragOverlay):
            raise TypeError("drag_overlay must be a _TimelineDragOverlay")
        owner = self._render_owner
        envelope = self._render_envelope
        if owner is None or envelope is None:
            self._drag_overlay = _TimelineDragOverlay(())
            self._apply_drag_overlay(self._drag_overlay)
            return False
        accepted = owner.publish_drag_overlay(
            drag_overlay,
            selection_visual=self._selection_visual,
            selection_identity=self._selection_identity_payload(),
            expected_renderer_epoch=envelope.renderer_epoch,
            expected_render_generation=envelope.render_generation,
        )
        if accepted is None:
            self._drag_overlay = _TimelineDragOverlay(())
            self._apply_drag_overlay(self._drag_overlay)
            return False
        if accepted is envelope:
            self._drag_overlay = accepted.drag_overlay
            self._apply_drag_overlay(self._drag_overlay)
            return True
        return self._set_render_envelope(accepted)

    def _selection_identity_payload(self) -> tuple[tuple[str, ...], str | None]:
        selected = self._selection_pointer_ids()
        return selected, (
            None if self._selected_clip_id is None else str(self._selected_clip_id)
        )

    def _selection_pointer_ids(self) -> tuple[EntityId, ...]:
        projection = self._projection
        if projection is None:
            return ()
        return tuple(
            projection._resolve_clip_id(item.visual_key)
            for item in self._selection_visual.clips
        )

    def handle_mouse_press(
        self,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> bool:
        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._has_handled_left_press = True
        hit = self._hit_test_at(scene_pos)
        if hit is None:
            self.clear_clip_selection()
            self._set_hover_state(None)
            self._set_view_cursor(Qt.CursorShape.ArrowCursor)
            return True

        clip_item = hit.item
        clip_id = self._clip_id_for_item(clip_item)
        drag_mode = hit.edge or _DragMode.MOVE
        self.select_clip(clip_id, modifiers=modifiers)
        # Selection is synchronously accepted by the shell, which can publish
        # a fresh envelope and rebuild this QGraphicsScene. Never retain the
        # pre-signal QGraphicsItem after that boundary.
        clip_item = self._clip_items.get(clip_id)
        if clip_item is None:
            return True
        if _selection_modifier_active(modifiers):
            self._set_view_cursor(Qt.CursorShape.ArrowCursor)
            return True
        self._set_drag_state(
            _DragState(
                visual_key=clip_item.visual_key,
                mode=drag_mode,
                press_scene_x=_scene_x_to_fraction(scene_pos),
                feedback_active=drag_mode != _DragMode.MOVE,
            )
        )
        self._set_hover_state(
            _HoverState(
                visual_key=clip_item.visual_key,
                edge=hit.edge,
            )
        )
        self._set_view_cursor(
            Qt.CursorShape.SizeHorCursor
            if hit.edge is not None
            else Qt.CursorShape.ArrowCursor
        )
        return True

    def _clip_item_at(self, scene_pos: QPointF) -> _TimelineClipItem | None:
        hit = self._hit_test_at(scene_pos)
        return None if hit is None else hit.item

    def _hit_test_at(self, scene_pos: QPointF) -> _HitResult | None:
        if self._drag_state is not None:
            item = next(
                (
                    candidate
                    for candidate in self._clip_items.values()
                    if candidate.visual_key == self._drag_state.visual_key
                ),
                None,
            )
            if item is None:
                return None
            edge = (
                None
                if self._drag_state.mode is _DragMode.MOVE
                else self._drag_state.mode
            )
            return _HitResult(item=item, edge=edge)

        horizontal_scale = self._horizontal_view_scale()
        current_x = _scene_x_to_fraction(scene_pos)
        previous_x = self._last_hit_scene_x
        self._last_hit_scene_x = current_x
        items = tuple(reversed(tuple(self._clip_items.values())))
        body_item = next(
            (item for item in items if item.contains_body_at(scene_pos)),
            None,
        )
        edge_candidates: list[
            tuple[float, _TimelineClipItem, _DragMode, Fraction]
        ] = []
        for item in items:
            edge_candidates.extend(
                (
                    distance,
                    item,
                    mode,
                    _edge_scene_x(item, mode),
                )
                for mode, distance in item.edge_hit_candidates(
                    scene_pos,
                    horizontal_scale=horizontal_scale,
                )
            )
        if edge_candidates:
            nearest_distance = min(
                distance
                for distance, _item, _mode, _edge_x in edge_candidates
            )
            nearest = tuple(
                (item, mode, edge_x)
                for distance, item, mode, edge_x in edge_candidates
                if abs(distance - nearest_distance) <= _HIT_TIE_EPSILON
            )
            shared_seam_hit = self._shared_seam_hit(
                nearest,
                current_x=current_x,
                previous_x=previous_x,
                horizontal_scale=horizontal_scale,
            )
            if shared_seam_hit is not None:
                return shared_seam_hit
            if len(nearest) == 1:
                self._clear_shared_seam_state()
                return _HitResult(item=nearest[0][0], edge=nearest[0][1])
        self._clear_shared_seam_state()
        if body_item is None:
            return None
        return _HitResult(item=body_item, edge=None)

    def _shared_seam_hit(
        self,
        nearest: tuple[
            tuple[_TimelineClipItem, _DragMode, Fraction], ...
        ],
        *,
        current_x: Fraction,
        previous_x: Fraction | None,
        horizontal_scale: float,
    ) -> _HitResult | None:
        candidates_by_seam: dict[
            Fraction, list[tuple[_TimelineClipItem, _DragMode]]
        ] = {}
        for item, mode, edge_x in nearest:
            candidates_by_seam.setdefault(edge_x, []).append((item, mode))

        shared_groups = []
        for seam_x, candidates in candidates_by_seam.items():
            if len(candidates) != 2:
                continue
            items = {item.visual_key for item, _mode in candidates}
            modes = {mode for _item, mode in candidates}
            if (
                len(items) != 2
                or modes != {_DragMode.TRIM_START, _DragMode.TRIM_END}
                or not _same_clip_lane(candidates[0][0], candidates[1][0])
            ):
                continue
            shared_groups.append((seam_x, tuple(candidates)))

        if len(shared_groups) != 1:
            return None
        seam_x, candidates = shared_groups[0]
        if len(candidates) != len(nearest):
            return None

        if float(current_x - seam_x) < -_HIT_TIE_EPSILON:
            preferred_edge = _DragMode.TRIM_END
            preferred_visual_key = None
        elif float(current_x - seam_x) > _HIT_TIE_EPSILON:
            preferred_edge = _DragMode.TRIM_START
            preferred_visual_key = None
        else:
            entry = self._shared_seam_entry
            lane_half_width = TRIM_HANDLE_WIDTH / (2 * horizontal_scale)
            if (
                entry is None
                or entry.seam_x != seam_x
                or previous_x is None
                or abs(float(previous_x - seam_x))
                > lane_half_width + _HIT_TIE_EPSILON
            ):
                return None
            preferred_edge = entry.edge
            preferred_visual_key = entry.visual_key

        selected = next(
            (
                (item, mode)
                for item, mode in candidates
                if mode is preferred_edge
                and (
                    preferred_visual_key is None
                    or item.visual_key == preferred_visual_key
                )
            ),
            None,
        )
        if selected is None:
            return None
        item, edge = selected
        self._shared_seam_entry = _SharedSeamEntry(
            seam_x=seam_x,
            visual_key=item.visual_key,
            edge=edge,
        )
        return _HitResult(item=item, edge=edge)

    def _clip_id_for_item(self, item: _TimelineClipItem) -> EntityId:
        projection = self._projection
        if projection is None:
            raise RuntimeError("Timeline scene has no render projection")
        return projection._resolve_clip_id(item.visual_key)

    def handle_mouse_move(self, scene_pos: QPointF) -> bool:
        drag_state = self._drag_state
        if drag_state is None:
            self.update_hover(scene_pos)
            return False

        requested_delta = _drag_delta(drag_state, scene_pos)
        if (
            drag_state.mode == _DragMode.MOVE
            and not drag_state.feedback_active
            and self._logical_drag_distance(requested_delta)
            < QApplication.startDragDistance()
        ):
            self._set_view_cursor(Qt.CursorShape.ArrowCursor)
            return True
        if not drag_state.feedback_active:
            drag_state = _DragState(
                visual_key=drag_state.visual_key,
                mode=drag_state.mode,
                press_scene_x=drag_state.press_scene_x,
                feedback_active=True,
            )
            self._set_drag_state(drag_state)
        delta = self._effective_drag_delta(
            drag_state,
            requested_delta,
        )
        if not self._publish_drag_overlay(
            self._build_drag_overlay(drag_state, delta)
        ):
            self.cancel_active_drag()
        else:
            self._set_view_cursor(
                Qt.CursorShape.SizeAllCursor
                if drag_state.mode == _DragMode.MOVE
                else Qt.CursorShape.SizeHorCursor
            )
        return True

    def handle_mouse_release(
        self, scene_pos: QPointF
    ) -> MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | None:
        drag_state = self._drag_state
        if drag_state is None:
            self._has_handled_left_press = False
            return None

        requested_delta = _drag_delta(drag_state, scene_pos)
        if (
            drag_state.mode == _DragMode.MOVE
            and not drag_state.feedback_active
            and self._logical_drag_distance(requested_delta)
            < QApplication.startDragDistance()
        ):
            self._set_drag_state(None)
            self._has_handled_left_press = False
            self._publish_drag_overlay(_TimelineDragOverlay(()))
            self.update_hover(scene_pos)
            return None
        delta = self._effective_drag_delta(
            drag_state,
            requested_delta,
        )
        self._set_drag_state(None)
        self._has_handled_left_press = False
        self._publish_drag_overlay(_TimelineDragOverlay(()))
        self.update_hover(scene_pos)
        if delta == 0:
            return None

        return self._create_intent(drag_state, delta)

    def _create_intent(
        self,
        drag_state: _DragState,
        delta: Fraction,
    ) -> MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | None:

        projection = self._projection
        if projection is None:
            return None
        clip = self._render_clip_for_key(drag_state.visual_key)
        if clip is None:
            return None

        if drag_state.mode == _DragMode.MOVE:
            intent = MoveClipIntent(
                clip_id=projection._resolve_clip_id(drag_state.visual_key),
                new_start=projection._time_for_content_x(
                    clip.geometry.x + delta,
                ),
                target_track_id=None,
            )
            self._last_move_intent = intent
            self.move_intent_created.emit(intent)
            return intent

        new_edge = projection._time_for_content_x(
            (
                clip.geometry.x + delta
                if drag_state.mode == _DragMode.TRIM_START
                else clip.geometry.x + clip.geometry.width + delta
            ),
        )
        clip_id = projection._resolve_clip_id(drag_state.visual_key)
        if drag_state.mode == _DragMode.TRIM_START:
            intent = TrimClipStartIntent(
                clip_id=clip_id,
                new_start=new_edge,
            )
            self._last_trim_start_intent = intent
            self.trim_start_intent_created.emit(intent)
            return intent

        intent = TrimClipEndIntent(
            clip_id=clip_id,
            new_end=new_edge,
        )
        self._last_trim_end_intent = intent
        self.trim_end_intent_created.emit(intent)
        return intent

    def update_hover(self, scene_pos: QPointF) -> Qt.CursorShape:
        if self.has_active_drag:
            cursor = (
                Qt.CursorShape.SizeAllCursor
                if self._drag_state is not None
                and self._drag_state.mode == _DragMode.MOVE
                else Qt.CursorShape.SizeHorCursor
            )
            self._set_view_cursor(cursor)
            return cursor
        hit = self._hit_test_at(scene_pos)
        if hit is None:
            self._set_hover_state(None)
            cursor = Qt.CursorShape.ArrowCursor
        else:
            self._set_hover_state(
                _HoverState(
                    visual_key=hit.item.visual_key,
                    edge=hit.edge,
                )
            )
            cursor = (
                Qt.CursorShape.SizeHorCursor
                if hit.edge is not None
                else Qt.CursorShape.ArrowCursor
            )
        self._set_view_cursor(cursor)
        return cursor

    def clear_hover(self) -> None:
        self._clear_shared_seam_state()
        if self.has_active_drag:
            return
        self._set_hover_state(None)
        self._set_view_cursor(Qt.CursorShape.ArrowCursor)

    def _set_hover_state(self, state: _HoverState | None) -> None:
        if self._hover_state == state:
            return
        self._hover_state = state
        self._apply_interaction_visuals()

    def _clear_shared_seam_state(self) -> None:
        self._shared_seam_entry = None
        self._last_hit_scene_x = None

    def _apply_interaction_visuals(self) -> None:
        direct_visual_key: str | None = None
        edge: _DragMode | None = None
        if self._drag_state is not None:
            direct_visual_key = self._drag_state.visual_key
            if self._drag_state.mode != _DragMode.MOVE:
                edge = self._drag_state.mode
        elif self._hover_state is not None:
            direct_visual_key = self._hover_state.visual_key
            edge = self._hover_state.edge

        affected_keys: frozenset[str] = frozenset()
        if direct_visual_key is not None:
            affected = self._affected_render_clips(direct_visual_key)
            affected_keys = frozenset(clip.visual_key for clip in affected)
        for item in self._clip_items.values():
            is_primary = item.visual_key == direct_visual_key
            item.set_interaction_visual(
                highlighted=item.visual_key in affected_keys,
                primary=is_primary,
                edge=edge if item.visual_key in affected_keys else None,
                pressed=(
                    self._drag_state is not None
                    and self._drag_state.mode is not _DragMode.MOVE
                    and item.visual_key in affected_keys
                ),
            )
        self._request_repaint()

    def _horizontal_view_scale(self) -> float:
        views = self.views()
        if not views:
            return 1.0
        scale = abs(views[0].transform().m11())
        return scale if scale > 0 else 1.0

    def _logical_drag_distance(self, delta: Fraction) -> float:
        return abs(float(delta)) * self._horizontal_view_scale()

    def _set_view_cursor(self, cursor: Qt.CursorShape) -> None:
        for view in self.views():
            view.viewport().setCursor(cursor)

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
        if self._playhead_item is not None:
            self._playhead_item._apply_semantic_theme_tokens(tokens)
        for item in self._clip_items.values():
            item._apply_semantic_theme_tokens(tokens)
        self._request_repaint()

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        if not isinstance(snapshot, _SemanticThemeTokens):
            raise TypeError("timeline theme snapshot must be _SemanticThemeTokens")
        self._apply_semantic_theme_tokens(snapshot)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handled = self.handle_mouse_press(
                event.scenePos(),
                event.modifiers(),
            )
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

    def _render(self, *, emit_selection: bool = True) -> None:
        del emit_selection
        self.clear()
        self._clip_items.clear()
        self._grid_item = None
        self._playhead_item = None
        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        projection = self._projection
        if projection is None:
            self.setSceneRect(QRectF(0, 0, 0, 0))
            return

        snapshot = projection.snapshot
        playhead_right = max(
            snapshot.playhead.line_geometry.x
            + snapshot.playhead.line_geometry.width,
            snapshot.playhead.handle_geometry.x
            + snapshot.playhead.handle_geometry.width,
        )
        visual_content_width = max(
            snapshot.content_width,
            playhead_right + (
                _PLAYHEAD_LABEL_RESERVE
                if snapshot.playhead.temporal_token == "after_eos"
                else Fraction(0)
            ),
        )
        content_width = _fraction_to_float(visual_content_width)
        content_height = _fraction_to_float(snapshot.content_height)
        content_origin_x, content_origin_y = self._content_origin
        timeline_left = _fraction_to_float(content_origin_x)
        timeline_top = _fraction_to_float(content_origin_y)
        scene_width = timeline_left + content_width + SCENE_MARGIN
        scene_width = max(scene_width, self._workspace_scene_width(scene_width))
        scene_height = timeline_top + content_height + SCENE_MARGIN
        scene_height = max(
            scene_height,
            self._workspace_scene_height(scene_height),
        )
        self.setSceneRect(QRectF(0, 0, scene_width, scene_height))

        self._add_grid_layer(
            snapshot,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
            scene_width=scene_width,
            scene_height=scene_height,
            tokens=self._semantic_theme_tokens,
            selection_visual=self._selection_visual,
            drag_overlay=self._drag_overlay,
        )
        self._add_clips(
            snapshot,
            projection,
            timeline_left,
            timeline_top,
        )
        if self._feedback_clip_id is not None and self._feedback_code is not None:
            feedback_item = self._clip_items.get(self._feedback_clip_id)
            if feedback_item is not None:
                feedback_item.set_rejection_feedback(self._feedback_code)
        self._add_playhead(
            snapshot.playhead,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
        )
        self._apply_drag_overlay(self._drag_overlay)
        self._apply_interaction_visuals()

    def _workspace_scene_width(self, scene_width: float) -> float:
        views = tuple(self.views())
        view = next(
            (
                candidate
                for candidate in views
                if candidate.objectName() == "movix-timeline"
            ),
            None,
        )
        if view is None or view.viewport().width() <= 0:
            return scene_width
        envelope = self._render_envelope
        scale = (
            1.0
            if envelope is None
            else float(envelope.viewport.horizontal_scale)
        )
        if scale <= 0:
            return scene_width
        return max(scene_width, view.viewport().width() / scale)

    def _workspace_scene_height(self, scene_height: float) -> float:
        view = next(
            (
                candidate
                for candidate in self.views()
                if candidate.objectName() == "movix-timeline"
            ),
            None,
        )
        if view is None or view.viewport().height() <= 0:
            return scene_height
        envelope = self._render_envelope
        if (
            not view._workspace_content_framed
            and (
                envelope is None
                or envelope.viewport.horizontal_scale == Fraction(1, 1)
            )
        ):
            return scene_height
        return max(scene_height, float(view.viewport().height()))

    def _add_grid_layer(
        self,
        snapshot: _TimelineRenderSnapshot,
        *,
        timeline_left: float,
        timeline_top: float,
        scene_width: float,
        scene_height: float,
        tokens: _SemanticThemeTokens,
        selection_visual: _TimelineSelectionVisual,
        drag_overlay: _TimelineDragOverlay,
    ) -> None:
        grid_item = _TimelineGridItem(
            snapshot,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
            scene_width=scene_width,
            scene_height=scene_height,
            tokens=tokens,
            selection_visual=selection_visual,
            drag_overlay=drag_overlay,
        )
        self._grid_item = grid_item
        self.addItem(grid_item)

    def _add_clips(
        self,
        snapshot: _TimelineRenderSnapshot,
        projection: _TimelineRenderProjection,
        timeline_left: float,
        timeline_top: float,
    ) -> None:
        resources_by_visual_key = {
            visual.visual_key: visual
            for visual in snapshot.resource_visuals
        }
        for card in snapshot.cards:
            clip_id = projection._resolve_clip_id(card.visual_key)
            resource_visuals = tuple(
                resources_by_visual_key[key]
                for key in card.member_visual_keys
                if key in resources_by_visual_key
            )
            item = _TimelineClipItem(
                card,
                _clip_scene_rect(
                    card.geometry,
                    timeline_left=timeline_left,
                    timeline_top=timeline_top,
                ),
                self._semantic_theme_tokens,
                resource_visuals=resource_visuals,
            )
            self._clip_items[clip_id] = item
            self.addItem(item)

    def _add_playhead(
        self,
        visual: _TimelineRenderPlayhead,
        *,
        timeline_left: float,
        timeline_top: float,
    ) -> None:
        item = _TimelinePlayheadItem(
            visual,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
            tokens=self._semantic_theme_tokens,
        )
        self._playhead_item = item
        self.addItem(item)

    def _cancel_drag_feedback(self) -> None:
        if self._drag_state is not None:
            self._set_drag_state(None)
        self._publish_drag_overlay(_TimelineDragOverlay(()))

    def _set_selected_clip_id(
        self,
        clip_id: EntityId | None,
        *,
        emit: bool = True,
    ) -> None:
        if self._selected_clip_id == clip_id:
            return
        self._selected_clip_id = clip_id
        if emit:
            self.selected_clip_id_changed.emit(clip_id)

    def _set_drag_state(self, drag_state: _DragState | None) -> None:
        was_active = self.has_active_drag
        self._drag_state = drag_state
        if drag_state is None:
            self._active_move_bounds = None
            self._active_trim_bounds = None
        is_active = self.has_active_drag
        if was_active != is_active:
            self.drag_active_changed.emit(is_active)
        self._apply_interaction_visuals()

    def _render_clip_for_key(self, visual_key: str) -> _TimelineRenderClip | None:
        envelope = self._render_envelope
        if envelope is None:
            return None
        return next(
            (clip for clip in envelope.snapshot.clips if clip.visual_key == visual_key),
            None,
        )

    def _affected_render_clips(
        self,
        visual_key: str,
    ) -> tuple[_TimelineRenderClip, ...]:
        envelope = self._render_envelope
        if envelope is None:
            return ()
        selected = self._render_clip_for_key(visual_key)
        if selected is None:
            return ()
        return (selected,)

    def _effective_drag_delta(
        self,
        drag_state: _DragState,
        delta: Fraction,
    ) -> Fraction:
        clips = self._affected_render_clips(drag_state.visual_key)
        if not clips:
            return delta
        move_bounds = self._active_move_bounds
        trim_bounds = self._active_trim_bounds
        projection = self._projection
        if (
            move_bounds is not None
            and projection is not None
            and drag_state.mode is _DragMode.MOVE
        ):
            selected = self._render_clip_for_key(drag_state.visual_key)
            if selected is None:
                return delta
            pixels_per_second = Fraction(projection._pixels_per_second, 1)
            requested = selected.geometry.x + delta
            bounded = max(
                requested,
                move_bounds.start_min.to_fraction() * pixels_per_second,
            )
            if move_bounds.start_max is not None:
                bounded = min(
                    bounded,
                    move_bounds.start_max.to_fraction() * pixels_per_second,
                )
            return bounded - selected.geometry.x
        if (
            trim_bounds is not None
            and projection is not None
            and drag_state.mode is not _DragMode.MOVE
        ):
            selected = self._render_clip_for_key(drag_state.visual_key)
            if selected is None:
                return delta
            pixels_per_second = Fraction(projection._pixels_per_second, 1)
            if drag_state.mode is _DragMode.TRIM_START:
                requested = selected.geometry.x + delta
                bounded = min(
                    max(
                        requested,
                        trim_bounds.start_min.to_fraction()
                        * pixels_per_second,
                    ),
                    trim_bounds.start_max.to_fraction() * pixels_per_second,
                )
                return bounded - selected.geometry.x
            requested = selected.geometry.x + selected.geometry.width + delta
            bounded = max(
                requested,
                trim_bounds.end_min.to_fraction() * pixels_per_second,
            )
            if trim_bounds.end_max is not None:
                bounded = min(
                    bounded,
                    trim_bounds.end_max.to_fraction() * pixels_per_second,
                )
            return bounded - selected.geometry.x - selected.geometry.width
        minimum_width = Fraction(1, 1)
        if drag_state.mode == _DragMode.MOVE:
            return max(delta, max(-clip.geometry.x for clip in clips))
        available = min(
            max(Fraction(0, 1), clip.geometry.width - minimum_width)
            for clip in clips
        )
        if drag_state.mode == _DragMode.TRIM_START:
            return min(delta, available)
        return max(delta, -available)

    def _build_drag_overlay(
        self,
        drag_state: _DragState,
        delta: Fraction,
    ) -> _TimelineDragOverlay:
        visuals = []
        for clip in self._affected_render_clips(drag_state.visual_key):
            geometry = clip.geometry
            if drag_state.mode == _DragMode.MOVE:
                geometry = _PixelGeometry(
                    x=geometry.x + delta,
                    y=geometry.y,
                    width=geometry.width,
                    height=geometry.height,
                )
            elif drag_state.mode == _DragMode.TRIM_START:
                geometry = _PixelGeometry(
                    x=geometry.x + delta,
                    y=geometry.y,
                    width=geometry.width - delta,
                    height=geometry.height,
                )
            else:
                geometry = _PixelGeometry(
                    x=geometry.x,
                    y=geometry.y,
                    width=geometry.width + delta,
                    height=geometry.height,
                )
            visuals.append(
                _TimelineDragOverlayVisual(
                    visual_key=clip.visual_key,
                    geometry=geometry,
                    mode=drag_state.mode.value,
                    state="active",
                    z_order=_DRAG_OVERLAY_Z_ORDER,
                )
            )
        return _TimelineDragOverlay(tuple(visuals))

    def _apply_drag_overlay(self, drag_overlay: _TimelineDragOverlay) -> None:
        if not isinstance(drag_overlay, _TimelineDragOverlay):
            raise TypeError("drag_overlay must be a _TimelineDragOverlay")
        self._drag_overlay = drag_overlay
        overlays_by_key = {
            item.visual_key: item for item in drag_overlay.clips
        }
        content_origin_x, content_origin_y = self._content_origin
        timeline_left = _fraction_to_float(content_origin_x)
        timeline_top = _fraction_to_float(content_origin_y)
        for item in self._clip_items.values():
            overlay = overlays_by_key.get(item.visual_key)
            rect = (
                None
                if overlay is None
                else _clip_scene_rect(
                    overlay.geometry,
                    timeline_left=timeline_left,
                    timeline_top=timeline_top,
                )
            )
            item.set_drag_overlay(overlay, rect)
        if self._grid_item is not None:
            self._grid_item.set_drag_overlay(drag_overlay)
        self._apply_interaction_visuals()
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
    position = painter.worldTransform().map(QPointF(x, y))
    painter.save()
    painter.setWorldTransform(QTransform())
    font = QFont()
    font.setPointSize(point_size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(QPen(color))
    metrics = painter.fontMetrics()
    painter.drawText(
        QPointF(position.x(), position.y() + metrics.ascent()),
        text,
    )
    painter.restore()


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
    viewport_rect = painter.worldTransform().mapRect(rect)
    painter.save()
    painter.setWorldTransform(QTransform())
    font = QFont()
    font.setPointSize(point_size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(QPen(color))
    metrics = painter.fontMetrics()
    label = metrics.elidedText(
        text,
        Qt.TextElideMode.ElideRight,
        max(0, int(viewport_rect.width())),
    )
    painter.drawText(
        viewport_rect,
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        label,
    )
    painter.restore()


def _disable_item_mouse_events(item: QGraphicsItem) -> None:
    # TimelineScene owns selection and drag handling; rendered items stay passive.
    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)


def _fraction_to_float(value: Fraction) -> float:
    return float(value)


def _clip_scene_rect(
    geometry: _PixelGeometry,
    *,
    timeline_left: float,
    timeline_top: float,
) -> QRectF:
    return QRectF(
        timeline_left + _fraction_to_float(geometry.x),
        timeline_top + _fraction_to_float(geometry.y) + CLIP_INSET,
        max(MIN_CLIP_WIDTH, _fraction_to_float(geometry.width)),
        max(1.0, _fraction_to_float(geometry.height) - CLIP_INSET * 2),
    )


def _scene_x_to_fraction(scene_pos: QPointF) -> Fraction:
    return Fraction(str(scene_pos.x())).limit_denominator(1_000_000)


def _edge_scene_x(item: _TimelineClipItem, mode: _DragMode) -> Fraction:
    edge_x = (
        item.rect().left()
        if mode is _DragMode.TRIM_START
        else item.rect().right()
    )
    return Fraction(str(edge_x)).limit_denominator(1_000_000)


def _same_clip_lane(
    first: _TimelineClipItem,
    second: _TimelineClipItem,
) -> bool:
    first_rect = first.rect()
    second_rect = second.rect()
    return (
        abs(first_rect.top() - second_rect.top()) <= _HIT_TIE_EPSILON
        and abs(first_rect.bottom() - second_rect.bottom())
        <= _HIT_TIE_EPSILON
    )


def _drag_delta(drag_state: _DragState, scene_pos: QPointF) -> Fraction:
    return _scene_x_to_fraction(scene_pos) - drag_state.press_scene_x


def _horizontal_painter_scale(painter: QPainter) -> float:
    scale = abs(painter.worldTransform().m11())
    return scale if scale > 0 else 1.0


def _edge_grip_rect(
    rect: QRectF,
    mode: _DragMode,
    *,
    horizontal_scale: float,
    pressed: bool,
) -> QRectF:
    grip_scale = _EDGE_GRIP_PRESSED_SCALE if pressed else 1.0
    grip_width = _EDGE_GRIP_WIDTH * grip_scale / horizontal_scale
    grip_height = _EDGE_GRIP_HEIGHT * grip_scale
    edge_x = rect.left() if mode is _DragMode.TRIM_START else rect.right()
    return QRectF(
        edge_x - grip_width / 2,
        rect.center().y() - grip_height / 2,
        grip_width,
        grip_height,
    )


def _cosmetic_pen(
    color: QColor,
    width: float,
    style: Qt.PenStyle,
) -> QPen:
    pen = QPen(color, width, style)
    pen.setCosmetic(True)
    return pen


def _theme_color(tokens: _SemanticThemeTokens, theme_token: str) -> str:
    color = getattr(tokens, theme_token, None)
    if not isinstance(color, str):
        raise ValueError(f"Unknown Timeline theme token: {theme_token}")
    return color


def _playhead_line_style(temporal_token: str) -> Qt.PenStyle:
    if temporal_token == "before_eos":
        return Qt.PenStyle.SolidLine
    if temporal_token == "at_eos":
        return Qt.PenStyle.DashLine
    if temporal_token == "after_eos":
        return Qt.PenStyle.DotLine
    raise ValueError(f"Unknown playhead temporal token: {temporal_token}")


def _track_kind_label(kind: str) -> str:
    return kind.removesuffix("_track").upper()


def _selection_modifier_active(
    modifiers: Qt.KeyboardModifier,
) -> bool:
    selection_modifiers = (
        Qt.KeyboardModifier.ControlModifier
        | Qt.KeyboardModifier.ShiftModifier
        | Qt.KeyboardModifier.MetaModifier
    )
    return bool(modifiers & selection_modifiers)


__all__ = [
    "GUTTER_WIDTH",
    "MoveClipIntent",
    "TimelineScene",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
