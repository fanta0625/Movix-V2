from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Final

try:
    from PySide6.QtCore import QPointF, QRectF, Qt, Signal
    from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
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

from movix.core import EntityId
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    TIMELINE_GUTTER_WIDTH,
    _DRAG_OVERLAY_Z_ORDER,
    _PixelGeometry,
    _TimelineRenderClip,
    _TimelineRenderEnvelope,
    _TimelineRenderPair,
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
TRIM_HANDLE_WIDTH: Final[float] = 8.0
_PLAYHEAD_LABEL_RESERVE: Final[Fraction] = Fraction(112, 1)
_CLIP_TEXT_INSET_X: Final[float] = 8.0
_CLIP_TEXT_INSET_Y: Final[float] = 2.0
_RESOURCE_STATUS_ROW_HEIGHT: Final[float] = 12.0
_LINKED_PAIR_CUE_RESERVE_WIDTH: Final[float] = 28.0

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
        self._pair_highlighted_keys = frozenset()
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
        self._paint_ruler(painter)
        self._paint_tracks(painter)
        self._paint_linked_pairs(painter)
        painter.restore()

    def _paint_ruler(self, painter: QPainter) -> None:
        ruler = self._snapshot.ruler
        ruler_height = float(ruler.geometry.height)
        ruler_rect = QRectF(
            SCENE_MARGIN + _fraction_to_float(ruler.geometry.x),
            self._timeline_top + _fraction_to_float(ruler.geometry.y),
            _fraction_to_float(ruler.geometry.width),
            ruler_height,
        )
        tokens = self._tokens
        painter.setPen(QPen(QColor(tokens.border)))
        painter.setBrush(QBrush(QColor(_theme_color(tokens, ruler.theme_token))))
        painter.drawRect(ruler_rect)
        _paint_text(
            painter,
            ruler.label,
            x=SCENE_MARGIN + 8,
            y=self._timeline_top + 8,
            color=QColor(tokens.text_primary),
            point_size=9,
            bold=True,
        )

        content_bottom = self._timeline_top + _fraction_to_float(
            self._snapshot.content_height
        )
        for tick in self._snapshot.ticks:
            x = self._timeline_left + _fraction_to_float(tick.geometry.x)
            painter.setPen(QPen(QColor(tokens.border)))
            painter.drawLine(
                int(round(x)),
                int(round(self._timeline_top)),
                int(round(x)),
                int(round(self._timeline_top + ruler_height)),
            )
            painter.setPen(QPen(QColor(_theme_color(tokens, tick.theme_token))))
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
        for track in self._snapshot.tracks:
            y = self._timeline_top + _fraction_to_float(track.geometry.y)
            track_x = SCENE_MARGIN + _fraction_to_float(track.geometry.x)
            track_width = _fraction_to_float(track.geometry.width)
            track_height = _fraction_to_float(track.geometry.height)
            background = _theme_color(tokens, track.theme_token)
            track_rect = QRectF(
                track_x,
                y,
                track_width,
                track_height,
            )
            painter.setPen(QPen(QColor(tokens.border)))
            painter.setBrush(QBrush(QColor(background)))
            painter.drawRect(track_rect)
            painter.drawLine(
                int(round(self._timeline_left)),
                int(round(y)),
                int(round(self._timeline_left)),
                int(round(y + track_height)),
            )
            painter.drawLine(
                int(round(SCENE_MARGIN)),
                int(round(y)),
                int(round(track_x + track_width)),
                int(round(y)),
            )
            painter.drawLine(
                int(round(SCENE_MARGIN)),
                int(round(y + track_height)),
                int(round(track_x + track_width)),
                int(round(y + track_height)),
            )
            self._paint_track_label(painter, track, y)

    def _paint_track_label(
        self,
        painter: QPainter,
        track: _TimelineRenderTrack,
        y: float,
    ) -> None:
        _paint_text(
            painter,
            track.label,
            x=SCENE_MARGIN + 8,
            y=y + 10,
            color=QColor(self._tokens.text_primary),
            point_size=9,
            bold=True,
        )
        _paint_text(
            painter,
            _track_kind_label(track.visual_kind),
            x=SCENE_MARGIN + 8,
            y=y + 30,
            color=QColor(self._tokens.text_secondary),
            point_size=8,
        )

    def _paint_linked_pairs(self, painter: QPainter) -> None:
        for pair in self._snapshot.pairs:
            video_rect = self._member_rect(
                self._geometry_for_visual(pair.video_visual_key, pair.video_geometry)
            )
            audio_rect = self._member_rect(
                self._geometry_for_visual(pair.audio_visual_key, pair.audio_geometry)
            )
            pair_color = QColor(self._pair_color(pair.visual_key))
            if pair.is_adjacent:
                self._paint_combined_pair(
                    painter,
                    pair,
                    video_rect,
                    audio_rect,
                    pair_color,
                )
            else:
                self._paint_quiet_pair_marker(
                    painter,
                    video_rect,
                    audio_rect,
                    pair_color,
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
        self._pair_highlighted_keys = frozenset(
            item.pair_visual_key
            for item in self._selection_visual.pairs
            if "pair_highlight" in item.tokens
        )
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

    def _pair_color(self, pair_visual_key: str) -> str:
        if pair_visual_key in self._pair_highlighted_keys:
            return self._tokens.selection
        return self._tokens.linked_selection

    def _member_rect(self, geometry: _PixelGeometry) -> QRectF:
        return QRectF(
            self._timeline_left + _fraction_to_float(geometry.x),
            self._timeline_top
            + _fraction_to_float(geometry.y)
            + CLIP_INSET,
            max(MIN_CLIP_WIDTH, _fraction_to_float(geometry.width)),
            max(1.0, _fraction_to_float(geometry.height) - CLIP_INSET * 2),
        )

    def _paint_combined_pair(
        self,
        painter: QPainter,
        pair: _TimelineRenderPair,
        video_rect: QRectF,
        audio_rect: QRectF,
        pair_color: QColor,
    ) -> None:
        del pair
        left = min(video_rect.left(), audio_rect.left())
        right = max(video_rect.right(), audio_rect.right())
        top = min(video_rect.top(), audio_rect.top())
        bottom = max(video_rect.bottom(), audio_rect.bottom())
        outer = QRectF(left - 3, top - 3, right - left + 6, bottom - top + 6)

        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(
                pair_color,
                2,
                Qt.PenStyle.SolidLine,
            )
        )
        painter.drawRoundedRect(outer, 2, 2)

        upper, lower = sorted(
            (video_rect, audio_rect),
            key=lambda rect: rect.top(),
        )
        boundary_y = (upper.bottom() + lower.top()) / 2
        painter.setPen(
            QPen(
                pair_color,
                1,
                Qt.PenStyle.DashLine,
            )
        )
        painter.drawLine(QPointF(left, boundary_y), QPointF(right, boundary_y))
        painter.restore()

    def _paint_quiet_pair_marker(
        self,
        painter: QPainter,
        video_rect: QRectF,
        audio_rect: QRectF,
        pair_color: QColor,
    ) -> None:
        painter.save()
        painter.setPen(
            QPen(
                pair_color,
                1,
                Qt.PenStyle.SolidLine,
            )
        )
        for rect in (video_rect, audio_rect):
            x = rect.right() + 2
            painter.drawLine(QPointF(x, rect.top() + 4), QPointF(x + 4, rect.top() + 4))
            painter.drawLine(
                QPointF(x, rect.bottom() - 4),
                QPointF(x + 4, rect.bottom() - 4),
            )
        painter.restore()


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
        clip: _TimelineRenderClip,
        rect: QRectF,
        tokens: _SemanticThemeTokens,
        *,
        resource_visual: _TimelineResourceVisual | None = None,
    ) -> None:
        super().__init__()
        self._visual_key = clip.visual_key
        self._timeline_x = clip.geometry.x
        self._timeline_width = clip.geometry.width
        self._label = clip.label
        self._linked_pair_key = clip.linked_pair_key
        self._member_role = clip.member_role
        if resource_visual is not None and resource_visual.visual_key != clip.visual_key:
            raise ValueError("resource visual key must match the Clip visual key")
        self._resource_visual = resource_visual
        self._theme_token = clip.theme_token
        self._z_order = clip.z_order
        self._base_rect = QRectF(rect)
        self._rect = QRectF(rect)
        self._drag_overlay: _TimelineDragOverlayVisual | None = None
        self._selection_tokens: frozenset[str] = frozenset()
        self._tokens = tokens
        self._normal_pen = QPen()
        self._selected_pen = QPen()
        self._brush = QBrush()
        self._refresh_theme_brushes()
        self.setZValue(clip.z_order)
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
        painter.setPen(self._selected_pen if self.is_clip_selected else self._normal_pen)
        painter.setBrush(self._brush)
        painter.drawRect(self._rect)
        if self._resource_visual is not None:
            self._paint_resource_visual(painter)
        if self.is_clip_selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(self._selected_color())))
            handle_width = min(TRIM_HANDLE_WIDTH, self._rect.width() / 2)
            painter.drawRect(
                QRectF(self._rect.left(), self._rect.top(), handle_width, self._rect.height())
            )
            painter.drawRect(
                QRectF(self._rect.right() - handle_width, self._rect.top(), handle_width, self._rect.height())
            )
        title_rect, status_rect = self._text_layout()
        _paint_elided_text(
            painter,
            self._label,
            title_rect,
            color=QColor(self._tokens.text_on_accent),
            point_size=9,
            bold=True,
        )
        if status_rect is not None and self._resource_visual is not None:
            _paint_elided_text(
                painter,
                self._resource_visual.status_text,
                status_rect,
                color=QColor(self._tokens.text_secondary),
                point_size=7,
            )
        if self._linked_pair_key is not None and self._rect.width() >= 34:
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

    def _text_layout(self) -> tuple[QRectF, QRectF | None]:
        text_rect = self._rect.adjusted(
            _CLIP_TEXT_INSET_X,
            _CLIP_TEXT_INSET_Y,
            -_CLIP_TEXT_INSET_X,
            -_CLIP_TEXT_INSET_Y,
        )
        has_resource_status = (
            self._resource_visual is not None
            and self._resource_visual.placeholder_style != "none"
        )
        if not has_resource_status or text_rect.height() <= 0:
            return self._title_rect(text_rect), None

        status_height = min(
            _RESOURCE_STATUS_ROW_HEIGHT,
            text_rect.height() / 2,
        )
        title_height = text_rect.height() - status_height
        if title_height <= 0 or status_height <= 0:
            return self._title_rect(text_rect), None
        title_rect = self._title_rect(
            QRectF(
                text_rect.left(),
                text_rect.top(),
                text_rect.width(),
                title_height,
            )
        )
        status_rect = QRectF(
            text_rect.left(),
            text_rect.top() + title_height,
            text_rect.width(),
            status_height,
        )
        return title_rect, status_rect

    def _title_rect(self, text_rect: QRectF) -> QRectF:
        if self._linked_pair_key is None or self._rect.width() < 34:
            return text_rect
        title_width = max(
            0.0,
            text_rect.width() - _LINKED_PAIR_CUE_RESERVE_WIDTH,
        )
        return QRectF(
            text_rect.left(),
            text_rect.top(),
            title_width,
            text_rect.height(),
        )

    def _paint_resource_visual(self, painter: QPainter) -> None:
        visual = self._resource_visual
        if visual is None or visual.placeholder_style == "none":
            return
        resource_rect = self._rect.adjusted(2, 2, -2, -2)
        if resource_rect.width() <= 0 or resource_rect.height() <= 0:
            return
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
        painter.drawRect(resource_rect)
        painter.restore()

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
    def linked_pair_key(self) -> str | None:
        return self._linked_pair_key

    @property
    def resource_visual(self) -> _TimelineResourceVisual | None:
        return self._resource_visual

    def set_selection_visual(self, tokens: frozenset[str]) -> None:
        if not isinstance(tokens, frozenset):
            raise TypeError("tokens must be a frozenset")
        if any(type(token) is not str for token in tokens):
            raise TypeError("tokens must contain strings")
        self._selection_tokens = tokens
        self._refresh_z_order()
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
        self._normal_pen = QPen(QColor(self._tokens.border), 1)
        self._selected_pen = QPen(QColor(self._selected_color()), 3)
        self._brush = QBrush(QColor(self._fill_color()))

    def _fill_color(self) -> str:
        return _theme_color(self._tokens, self._theme_token)

    def _selected_color(self) -> str:
        if self._linked_pair_key is not None:
            return self._tokens.linked_selection
        return self._tokens.selection

    def trim_handle_at(self, scene_pos: QPointF) -> _DragMode | None:
        if not self.is_clip_selected:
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
        self._selection_visual = _TimelineSelectionVisual((), ())
        self._drag_overlay = _TimelineDragOverlay(())
        self._selected_clip_id: EntityId | None = None
        self._drag_state: _DragState | None = None
        self._last_move_intent: MoveClipIntent | None = None
        self._last_trim_start_intent: TrimClipStartIntent | None = None
        self._last_trim_end_intent: TrimClipEndIntent | None = None
        self._has_handled_left_press: bool = False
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
        if self._drag_state is not None and not envelope.drag_overlay.clips:
            self._set_drag_state(None)
        self._projection = projection
        self._render_envelope = envelope
        self._selection_visual = envelope.selection_visual
        self._drag_overlay = envelope.drag_overlay
        self._render(emit_selection=False)
        self._apply_render_selection(envelope)
        self._apply_drag_overlay(envelope.drag_overlay)
        self.render_envelope_changed.emit(envelope)
        return True

    def _revoke_render_envelope(self) -> None:
        self._render_envelope = None
        self._projection = None
        self._selection_visual = _TimelineSelectionVisual((), ())
        self._drag_overlay = _TimelineDragOverlay(())
        self._selected_clip_id = None
        self._render(emit_selection=False)

    def select_at(self, scene_pos: QPointF) -> EntityId | None:
        clip_item = self._clip_item_at(scene_pos)
        if clip_item is None:
            self.clear_clip_selection()
            return None
        clip_id = self._clip_id_for_item(clip_item)
        self.select_clip(clip_id)
        return clip_id

    def select_clip(self, clip_id: EntityId) -> None:
        try:
            self._clip_items[clip_id]
        except KeyError as error:
            raise ValueError(f"Clip is not visible in this scene: {clip_id}") from error

        projection = self._projection
        if projection is None:
            raise RuntimeError("Timeline scene has no render projection")
        selection_visual = _selection_visual(
            projection,
            selected_clip_ids=(clip_id,),
            primary_clip_id=clip_id,
        )
        if selection_visual is None:
            raise ValueError(f"Clip is not visible in this scene: {clip_id}")
        self._apply_selection_visual(selection_visual, emit_selection=True)

    def clear_clip_selection(self) -> None:
        self._clear_clip_selection(emit_selection=True)

    def _clear_clip_selection(self, *, emit_selection: bool) -> None:
        self._cancel_drag_feedback()
        self._apply_selection_visual(
            _TimelineSelectionVisual((), ()),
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
        self._request_repaint()

    def cancel_active_drag(self) -> None:
        """Cancel the current visual gesture without creating an edit intent."""

        self._cancel_drag_feedback()
        self._has_handled_left_press = False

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
        if self._selected_clip_id is None:
            return (), None
        clip_id = str(self._selected_clip_id)
        return (clip_id,), clip_id

    def handle_mouse_press(self, scene_pos: QPointF) -> bool:
        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        self._has_handled_left_press = True
        clip_item = self._clip_item_at(scene_pos)
        if clip_item is None:
            self.clear_clip_selection()
            return True

        clip_id = self._clip_id_for_item(clip_item)
        drag_mode = clip_item.trim_handle_at(scene_pos) or _DragMode.MOVE
        self.select_clip(clip_id)
        # Selection is synchronously accepted by the shell, which can publish
        # a fresh envelope and rebuild this QGraphicsScene. Never retain the
        # pre-signal QGraphicsItem after that boundary.
        clip_item = self._clip_items.get(clip_id)
        if clip_item is None:
            return True
        self._set_drag_state(
            _DragState(
                visual_key=clip_item.visual_key,
                mode=drag_mode,
                press_scene_x=_scene_x_to_fraction(scene_pos),
            )
        )
        return True

    def _clip_item_at(self, scene_pos: QPointF) -> _TimelineClipItem | None:
        for item in reversed(tuple(self._clip_items.values())):
            if item.sceneBoundingRect().contains(scene_pos):
                return item
        return None

    def _clip_id_for_item(self, item: _TimelineClipItem) -> EntityId:
        projection = self._projection
        if projection is None:
            raise RuntimeError("Timeline scene has no render projection")
        return projection._resolve_clip_id(item.visual_key)

    def handle_mouse_move(self, scene_pos: QPointF) -> bool:
        drag_state = self._drag_state
        if drag_state is None:
            return False

        delta = self._effective_drag_delta(
            drag_state,
            _drag_delta(drag_state, scene_pos),
        )
        if not self._publish_drag_overlay(
            self._build_drag_overlay(drag_state, delta)
        ):
            self.cancel_active_drag()
        return True

    def handle_mouse_release(
        self, scene_pos: QPointF
    ) -> MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | None:
        drag_state = self._drag_state
        if drag_state is None:
            self._has_handled_left_press = False
            return None

        delta = self._effective_drag_delta(
            drag_state,
            _drag_delta(drag_state, scene_pos),
        )
        self._set_drag_state(None)
        self._has_handled_left_press = False
        self._publish_drag_overlay(_TimelineDragOverlay(()))
        if delta == 0:
            return None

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

    def _render(self, *, emit_selection: bool = True) -> None:
        del emit_selection
        self.clear()
        self._clip_items.clear()
        self._grid_item = None
        self._playhead_item = None
        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        self._has_handled_left_press = False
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
        scene_height = timeline_top + content_height + SCENE_MARGIN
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
        self._add_playhead(
            snapshot.playhead,
            timeline_left=timeline_left,
            timeline_top=timeline_top,
        )
        self._apply_drag_overlay(self._drag_overlay)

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
        for clip in snapshot.clips:
            clip_id = projection._resolve_clip_id(clip.visual_key)
            item = _TimelineClipItem(
                clip,
                _clip_scene_rect(
                    clip.geometry,
                    timeline_left=timeline_left,
                    timeline_top=timeline_top,
                ),
                self._semantic_theme_tokens,
                resource_visual=resources_by_visual_key.get(
                    clip.visual_key,
                ),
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
        was_active = self._drag_state is not None
        is_active = drag_state is not None
        self._drag_state = drag_state
        if was_active != is_active:
            self.drag_active_changed.emit(is_active)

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
        pair_key = selected.linked_pair_key
        if pair_key is None:
            return (selected,)
        return tuple(
            clip
            for clip in envelope.snapshot.clips
            if clip.visual_key == visual_key or clip.linked_pair_key == pair_key
        )

    def _effective_drag_delta(
        self,
        drag_state: _DragState,
        delta: Fraction,
    ) -> Fraction:
        clips = self._affected_render_clips(drag_state.visual_key)
        if not clips:
            return delta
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
    return Fraction(round(scene_pos.x()), 1)


def _drag_delta(drag_state: _DragState, scene_pos: QPointF) -> Fraction:
    return _scene_x_to_fraction(scene_pos) - drag_state.press_scene_x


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


__all__ = [
    "GUTTER_WIDTH",
    "MoveClipIntent",
    "TimelineScene",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
