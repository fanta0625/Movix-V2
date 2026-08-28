"""Private Qt Quick Timeline leaf for the immutable render envelope."""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Final

try:
    from PySide6.QtCore import QEvent, QPoint, QPointF, QTimer, QUrl, Qt, Signal
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Qt Quick Timeline leaf."
        ) from error
    raise

from shiboken6 import isValid

from movix.app import CommandId
from movix.core import Time, TimeRange
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel._timeline_render_projection import (
    _PixelGeometry,
    _TimelineDragOverlay,
    _TimelineDragOverlayVisual,
    _TimelineRenderCard,
    _TimelineRenderEnvelope,
    _TimelineRenderPlayhead,
    _TimelineRenderRuler,
    _TimelineRenderTick,
    _TimelineRenderTrack,
    _TimelineRenderProjectionOwner,
    _TimelineResourceVisual,
    _TimelineSelectionVisual,
    _selection_visual,
    _TimelineViewportPayload,
    _TimelineViewportProposal,
    _TimelineViewportVisual,
)


_QML_PATH: Final[Path] = (
    Path(__file__).resolve().parent
    / "resources"
    / "timeline"
    / "timeline_leaf.qml"
)
_FRAME_WATCHDOG_MILLISECONDS: Final[int] = 1000
_RENDERER_STATES: Final[frozenset[str]] = frozenset(
    {
        "loading",
        "ready",
        "renderer_unavailable",
        "renderer_failed",
        "degraded",
        "closed",
    }
)
_RENDERER_FAILURE_CODES: Final[frozenset[str]] = frozenset(
    {
        "qml_load",
        "rhi",
        "scenegraph",
        "frame_lifecycle",
        "projection_apply",
    }
)
_RENDERER_CAPABILITIES: Final[frozenset[str]] = frozenset(
    {
        "unknown",
        "hardware_rhi",
        "software_rhi",
        "degraded",
        "unavailable",
    }
)
_EDGE_LANE_WIDTH: Final[Fraction] = Fraction(14, 1)
_EDGE_GRIP_WIDTH: Final[Fraction] = Fraction(4, 1)
_EDGE_GRIP_HEIGHT: Final[Fraction] = Fraction(30, 1)
_HIT_TIE_EPSILON: Final[Fraction] = Fraction(1, 10_000_000)
_MIN_HORIZONTAL_SCALE: Final[Fraction] = Fraction(1, 10)
_MAX_HORIZONTAL_SCALE: Final[Fraction] = Fraction(10, 1)
_WHEEL_SCROLL_STEP: Final[Fraction] = Fraction(40, 1)


class _PointerMode(str, Enum):
    MOVE = "move"
    TRIM_START = "trim_start"
    TRIM_END = "trim_end"


@dataclass(frozen=True, slots=True)
class _PointerHit:
    visual_key: str
    edge: _PointerMode | None
    edge_x: Fraction
    geometry: _PixelGeometry


@dataclass(frozen=True, slots=True)
class _SharedSeamEntry:
    seam_x: Fraction
    visual_key: str
    edge: _PointerMode


@dataclass(slots=True)
class _PointerState:
    visual_key: str
    mode: _PointerMode
    press_window_x: Fraction
    press_scale: Fraction
    base_geometry: _PixelGeometry
    feedback_active: bool


@dataclass(frozen=True, slots=True)
class _ActiveMoveBounds:
    clip_id: str
    start_min: Time
    start_max: Time | None


@dataclass(frozen=True, slots=True)
class _ActiveTrimBounds:
    clip_id: str
    start_min: Time
    start_max: Time
    end_min: Time
    end_max: Time | None


class _TimelineQuickAdapter(QWidget):
    """Consume one accepted Timeline envelope with one Qt Quick leaf."""

    render_envelope_changed = Signal(object)
    renderer_state_changed = Signal(str)
    renderer_capability_changed = Signal(str)
    move_intent_created = Signal(object)
    trim_start_intent_created = Signal(object)
    trim_end_intent_created = Signal(object)
    command_requested = Signal(object, object)
    selected_clip_id_changed = Signal(object)
    selection_changed = Signal(object)
    drag_active_changed = Signal(bool)
    viewport_proposal = Signal(object)

    def __init__(
        self,
        render_owner: _TimelineRenderProjectionOwner,
        parent: QWidget | None = None,
    ) -> None:
        if not isinstance(render_owner, _TimelineRenderProjectionOwner):
            raise TypeError(
                "render_owner must be a _TimelineRenderProjectionOwner"
            )
        super().__init__(parent)
        self._render_owner = render_owner
        self._accepted_render_envelope: _TimelineRenderEnvelope | None = None

        self._quick_view: QQuickView | None = None
        self._qml_component: QQmlComponent | None = None
        self._container: QWidget | None = None
        self._renderer_state = "loading"
        self._renderer_failure_code: str | None = None
        self._renderer_capability = "unknown"
        self._renderer_generation = 0
        self._acceptance_generation = 0
        self._acceptance_active = True
        self._closed = False
        self._frame_serial = 0
        self._pending_frame_token: tuple[int, int, int] | None = None
        self._needs_owner_envelope = False
        self._pointer_state: _PointerState | None = None
        self._selected_clip_id: str | None = None
        self._selected_clip_ids: tuple[str, ...] = ()
        self._left_press_handled = False
        self._shared_seam_entry: _SharedSeamEntry | None = None
        self._last_hit_window_x: Fraction | None = None
        self._hover_hit: _PointerHit | None = None
        self._pointer_capture_active = False
        self._pointer_capture_target: str | None = None
        self._pointer_visuals: tuple[dict[str, object], ...] = ()
        self._last_move_intent: MoveClipIntent | None = None
        self._last_trim_start_intent: TrimClipStartIntent | None = None
        self._last_trim_end_intent: TrimClipEndIntent | None = None
        self._viewport_schedule_serial = 0
        self._active_move_bounds: _ActiveMoveBounds | None = None
        self._active_trim_bounds: _ActiveTrimBounds | None = None
        self._rejection_visual: dict[str, str] | None = None
        self._workspace_content_framed = False
        self._resume_viewport_sync_pending = False

        from .semantic_theme import _default_theme_tokens

        self._semantic_theme_tokens = _default_theme_tokens()

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._build_renderer()

    @property
    def selected_clip_id(self) -> str | None:
        return self._selected_clip_id

    @property
    def has_active_drag(self) -> bool:
        return self._pointer_state is not None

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
    def _applied_viewport_visual(self) -> _TimelineViewportVisual | None:
        envelope = self._accepted_render_envelope
        return None if envelope is None else envelope.viewport_visual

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

    def _input_envelope(self) -> _TimelineRenderEnvelope | None:
        envelope = self._accepted_render_envelope
        if (
            self._closed
            or not self._acceptance_active
            or self._renderer_state not in {"ready", "degraded"}
            or envelope is None
            or not self._render_owner.accepts(envelope)
        ):
            if self._pointer_state is not None:
                self._cancel_pointer_interaction(publish_overlay=False)
            return None
        return envelope

    def handle_mouse_press(
        self,
        window_pos: QPointF,
        modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> bool:
        """Translate one QQuickWindow press into selection or drag state."""

        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        self._left_press_handled = True
        envelope = self._input_envelope()
        if envelope is None:
            self._left_press_handled = False
            return False

        position = _as_qpointf(window_pos)
        self._focus_input()
        hit = self._hit_test_at(position, envelope)
        self._hover_hit = hit
        if hit is None:
            if not self._publish_selection(()):
                self._left_press_handled = False
                return False
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True

        selected, primary = self._selection_after_press(
            hit.visual_key,
            modifiers,
            envelope,
        )
        if not self._publish_selection(selected, primary_clip_id=primary):
            self._left_press_handled = False
            return False
        envelope = self._input_envelope()
        card = None if envelope is None else self._card_for_key(
            envelope,
            hit.visual_key,
        )
        if envelope is None or card is None:
            self._left_press_handled = True
            return True
        if _quick_selection_modifier_active(modifiers):
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True

        mode = hit.edge or _PointerMode.MOVE
        self._pointer_state = _PointerState(
            visual_key=card.visual_key,
            mode=mode,
            press_window_x=_fraction_from_float(position.x()),
            press_scale=envelope.viewport_visual.scale_x,
            base_geometry=card.geometry,
            feedback_active=mode is not _PointerMode.MOVE,
        )
        self._set_pointer_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.SizeHorCursor
            if hit.edge is not None
            else Qt.CursorShape.ArrowCursor
        )
        self._capture_pointer()
        self.drag_active_changed.emit(True)
        return True

    def handle_mouse_move(self, window_pos: QPointF) -> bool:
        """Translate one QQuickWindow move into opaque drag geometry."""

        envelope = self._input_envelope()
        if envelope is None:
            return False
        position = _as_qpointf(window_pos)
        state = self._pointer_state
        if state is None:
            self.update_hover(position)
            return True

        current_x = _fraction_from_float(position.x())
        requested_screen_delta = current_x - state.press_window_x
        if (
            state.mode is _PointerMode.MOVE
            and not state.feedback_active
            and abs(float(requested_screen_delta))
            < QApplication.startDragDistance()
        ):
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True
        if not state.feedback_active:
            state.feedback_active = True
        delta = self._effective_drag_delta(
            state,
            requested_screen_delta / state.press_scale,
        )
        if not self._publish_drag_overlay(
            self._build_drag_overlay(state, delta)
        ):
            self._cancel_pointer_interaction(publish_overlay=False)
            return True
        self._set_pointer_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.SizeAllCursor
            if state.mode is _PointerMode.MOVE
            else Qt.CursorShape.SizeHorCursor
        )
        return True

    def handle_mouse_release(
        self,
        window_pos: QPointF,
    ) -> MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | None:
        """Translate one release into at most one typed edit intent."""

        state = self._pointer_state
        if state is None:
            self._left_press_handled = False
            self._clear_shared_seam_state()
            return None
        envelope = self._input_envelope()
        if envelope is None:
            self._cancel_pointer_interaction(publish_overlay=False)
            return None

        current_x = _fraction_from_float(_as_qpointf(window_pos).x())
        requested_screen_delta = current_x - state.press_window_x
        if (
            state.mode is _PointerMode.MOVE
            and not state.feedback_active
            and abs(float(requested_screen_delta))
            < QApplication.startDragDistance()
        ):
            self._finish_pointer_gesture()
            self.update_hover(_as_qpointf(window_pos))
            return None

        delta = self._effective_drag_delta(
            state,
            requested_screen_delta / state.press_scale,
        )
        intent = (
            None
            if delta == 0
            else self._create_pointer_intent(state, delta, envelope)
        )
        self._finish_pointer_gesture()
        self.update_hover(_as_qpointf(window_pos))
        if isinstance(intent, MoveClipIntent):
            self.move_intent_created.emit(intent)
        elif isinstance(intent, TrimClipStartIntent):
            self.trim_start_intent_created.emit(intent)
        elif isinstance(intent, TrimClipEndIntent):
            self.trim_end_intent_created.emit(intent)
        return intent

    def cancel_active_drag(self) -> None:
        """Cancel the current pointer gesture without creating an intent."""

        self._cancel_pointer_interaction()

    def _set_timeline_rejection_feedback(
        self,
        clip_id: str | None,
        code: str | None,
    ) -> bool:
        if not isinstance(clip_id, str) or not clip_id or not isinstance(code, str):
            return False
        if not code:
            return False
        projection = self._render_owner.projection
        envelope = self._input_envelope()
        if projection is None or envelope is None:
            return False
        try:
            primary_clip_id = projection._pointer_primary_clip_id(clip_id)
            visual_key = projection._resolve_visual_key(primary_clip_id)
        except (KeyError, TypeError):
            return False
        if self._card_for_key(envelope, visual_key) is None:
            return False
        self._rejection_visual = {"visualKey": visual_key, "code": code}
        self._publish_rejection_visual()
        return True

    def _clear_timeline_rejection_feedback(self) -> None:
        self._rejection_visual = None
        self._publish_rejection_visual()

    def _set_active_move_bounds(
        self,
        *,
        clip_id: str,
        start_min: Time,
        start_max: Time | None,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        if state.mode is not _PointerMode.MOVE:
            return True
        self._active_move_bounds = _ActiveMoveBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=start_max,
        )
        return True

    def _set_active_trim_bounds(
        self,
        *,
        clip_id: str,
        start_min: Time,
        start_max: Time,
        end_min: Time,
        end_max: Time | None,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        if state.mode is _PointerMode.MOVE:
            return True
        self._active_trim_bounds = _ActiveTrimBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=start_max,
            end_min=end_min,
            end_max=end_max,
        )
        return True

    def update_hover(self, window_pos: QPointF) -> Qt.CursorShape:
        """Update opaque pointer feedback without changing owner state."""

        if self._pointer_state is not None:
            cursor = (
                Qt.CursorShape.SizeAllCursor
                if self._pointer_state.mode is _PointerMode.MOVE
                else Qt.CursorShape.SizeHorCursor
            )
            self._set_pointer_cursor(cursor)
            return cursor
        envelope = self._input_envelope()
        if envelope is None:
            self._hover_hit = None
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return Qt.CursorShape.ArrowCursor
        self._hover_hit = self._hit_test_at(_as_qpointf(window_pos), envelope)
        cursor = (
            Qt.CursorShape.SizeHorCursor
            if self._hover_hit is not None and self._hover_hit.edge is not None
            else Qt.CursorShape.ArrowCursor
        )
        self._set_pointer_visual()
        self._set_pointer_cursor(cursor)
        return cursor

    def _selection_after_press(
        self,
        visual_key: str,
        modifiers: Qt.KeyboardModifier,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[tuple[str, ...], str | None]:
        projection = self._render_owner.projection
        if projection is None:
            return (), None
        card = self._card_for_key(envelope, visual_key)
        if card is None:
            return (), None
        primary_clip_id = str(
            projection._resolve_clip_id(card.primary_visual_key)
        )
        selected = list(self._selected_clip_ids)
        if _quick_selection_modifier_active(modifiers):
            if primary_clip_id in selected:
                selected.remove(primary_clip_id)
            else:
                selected.append(primary_clip_id)
        else:
            selected = [primary_clip_id]
        next_primary = (
            primary_clip_id
            if primary_clip_id in selected
            else (selected[-1] if selected else None)
        )
        return tuple(selected), next_primary

    def _publish_selection(
        self,
        selected_clip_ids: tuple[str, ...],
        *,
        primary_clip_id: str | None = None,
    ) -> bool:
        if not isinstance(selected_clip_ids, tuple):
            raise TypeError("selected_clip_ids must be a tuple")
        projection = self._render_owner.projection
        envelope = self._input_envelope()
        if projection is None or envelope is None:
            return False
        normalized_ids = tuple(str(value) for value in selected_clip_ids)
        selection_visual = _selection_visual(
            projection,
            selected_clip_ids=normalized_ids,
            primary_clip_id=primary_clip_id,
        )
        if selection_visual is None:
            return False
        next_primary = primary_clip_id
        if next_primary is None and normalized_ids:
            next_primary = (
                self._selected_clip_id
                if self._selected_clip_id in normalized_ids
                else normalized_ids[-1]
            )
        if not self._publish_drag_overlay(
            envelope.drag_overlay,
            selection_visual=selection_visual,
            selection_identity=(normalized_ids, next_primary),
        ):
            self._sync_selected_clip_id(envelope)
            return False
        self._selected_clip_ids = normalized_ids
        self._set_selected_clip_id(next_primary)
        self.selection_changed.emit(normalized_ids)
        return True

    def _set_selected_clip_id(self, clip_id: str | None) -> None:
        if self._selected_clip_id == clip_id:
            return
        self._selected_clip_id = clip_id
        self.selected_clip_id_changed.emit(clip_id)

    def _selection_pointer_ids(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[str, ...]:
        projection = self._render_owner.projection
        if projection is None:
            return ()
        values: list[str] = []
        for visual in envelope.selection_visual.clips:
            try:
                values.append(
                    str(projection._resolve_clip_id(visual.visual_key))
                )
            except (KeyError, TypeError):
                continue
        return tuple(values)

    def _sync_selected_clip_id(self, envelope: _TimelineRenderEnvelope) -> None:
        selected = self._selection_pointer_ids(envelope)
        self._selected_clip_ids = selected
        projection = self._render_owner.projection
        primary = next(
            (
                visual.visual_key
                for visual in envelope.selection_visual.clips
                if "primary" in visual.tokens
            ),
            None,
        )
        if projection is None or primary is None:
            self._selected_clip_id = None
            return
        try:
            self._selected_clip_id = str(projection._resolve_clip_id(primary))
        except (KeyError, TypeError):
            self._selected_clip_id = None

    def _selection_identity_payload(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[tuple[str, ...], str | None]:
        del envelope
        selected = self._selected_clip_ids
        primary = self._selected_clip_id
        if primary not in selected:
            primary = None if not selected else selected[0]
        return selected, primary

    def _card_for_key(
        self,
        envelope: _TimelineRenderEnvelope,
        visual_key: str,
    ) -> _TimelineRenderCard | None:
        return next(
            (
                card
                for card in envelope.snapshot.cards
                if card.visual_key == visual_key
            ),
            None,
        )

    def _card_window_geometry(
        self,
        card: _TimelineRenderCard,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, Fraction, Fraction, Fraction]:
        visual = envelope.viewport_visual
        scale = visual.scale_x
        return (
            card.geometry.x * scale - visual.pixel_scroll_x,
            card.geometry.y - visual.pixel_scroll_y,
            card.geometry.width * scale,
            card.geometry.height,
        )

    def _hit_test_at(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _PointerHit | None:
        current_x = _fraction_from_float(window_pos.x())
        previous_x = self._last_hit_window_x
        self._last_hit_window_x = current_x
        cards = tuple(reversed(envelope.snapshot.cards))
        body_card: _TimelineRenderCard | None = None
        edge_candidates: list[
            tuple[Fraction, _TimelineRenderCard, _PointerMode, Fraction]
        ] = []
        for card in cards:
            left, top, width, height = self._card_window_geometry(
                card,
                envelope,
            )
            local_y = _fraction_from_float(window_pos.y()) - top
            if 0 <= local_y <= height:
                if left <= current_x <= left + width:
                    body_card = card if body_card is None else body_card
                for mode, edge_x in (
                    (_PointerMode.TRIM_START, left),
                    (_PointerMode.TRIM_END, left + width),
                ):
                    distance = abs(current_x - edge_x)
                    if distance <= _EDGE_LANE_WIDTH / 2:
                        edge_candidates.append(
                            (distance, card, mode, edge_x)
                        )
        if edge_candidates:
            nearest_distance = min(item[0] for item in edge_candidates)
            nearest = tuple(
                (card, mode, edge_x)
                for distance, card, mode, edge_x in edge_candidates
                if abs(distance - nearest_distance) <= _HIT_TIE_EPSILON
            )
            seam_hit = self._shared_seam_hit(
                nearest,
                current_x=current_x,
                previous_x=previous_x,
                envelope=envelope,
            )
            if seam_hit is not None:
                return seam_hit
            if len(nearest) == 1:
                card, mode, edge_x = nearest[0]
                self._clear_shared_seam_state()
                return _PointerHit(card.visual_key, mode, edge_x, card.geometry)
        self._clear_shared_seam_state()
        if body_card is None:
            return None
        return _PointerHit(
            body_card.visual_key,
            None,
            Fraction(0),
            body_card.geometry,
        )

    def _shared_seam_hit(
        self,
        nearest: tuple[
            tuple[_TimelineRenderCard, _PointerMode, Fraction], ...
        ],
        *,
        current_x: Fraction,
        previous_x: Fraction | None,
        envelope: _TimelineRenderEnvelope,
    ) -> _PointerHit | None:
        candidates_by_seam: dict[
            Fraction,
            list[tuple[_TimelineRenderCard, _PointerMode]],
        ] = {}
        for card, mode, edge_x in nearest:
            candidates_by_seam.setdefault(edge_x, []).append((card, mode))

        shared_groups: list[
            tuple[
                Fraction,
                tuple[tuple[_TimelineRenderCard, _PointerMode], ...],
            ]
        ] = []
        for seam_x, candidates in candidates_by_seam.items():
            if len(candidates) != 2:
                continue
            cards = {card.visual_key for card, _mode in candidates}
            modes = {mode for _card, mode in candidates}
            if len(cards) != 2 or modes != {
                _PointerMode.TRIM_START,
                _PointerMode.TRIM_END,
            }:
                continue
            first = self._card_window_geometry(candidates[0][0], envelope)
            second = self._card_window_geometry(candidates[1][0], envelope)
            if first[1] != second[1] or first[3] != second[3]:
                continue
            shared_groups.append((seam_x, tuple(candidates)))
        if len(shared_groups) != 1:
            return None
        seam_x, candidates = shared_groups[0]
        if len(candidates) != len(nearest):
            return None

        if current_x < seam_x - _HIT_TIE_EPSILON:
            preferred_edge = _PointerMode.TRIM_END
            preferred_key = None
        elif current_x > seam_x + _HIT_TIE_EPSILON:
            preferred_edge = _PointerMode.TRIM_START
            preferred_key = None
        else:
            entry = self._shared_seam_entry
            if (
                entry is None
                or entry.seam_x != seam_x
                or previous_x is None
                or abs(previous_x - seam_x)
                > _EDGE_LANE_WIDTH / 2 + _HIT_TIE_EPSILON
            ):
                return None
            preferred_edge = entry.edge
            preferred_key = entry.visual_key
        selected = next(
            (
                (card, mode)
                for card, mode in candidates
                if mode is preferred_edge
                and (preferred_key is None or card.visual_key == preferred_key)
            ),
            None,
        )
        if selected is None:
            return None
        card, edge = selected
        self._shared_seam_entry = _SharedSeamEntry(
            seam_x=seam_x,
            visual_key=card.visual_key,
            edge=edge,
        )
        return _PointerHit(card.visual_key, edge, seam_x, card.geometry)

    def _clear_shared_seam_state(self) -> None:
        self._shared_seam_entry = None
        self._last_hit_window_x = None

    def _effective_drag_delta(
        self,
        state: _PointerState,
        delta: Fraction,
    ) -> Fraction:
        minimum_width = Fraction(1, 1)
        projection = self._render_owner.projection
        pixels_per_second = (
            Fraction(1, 1)
            if projection is None
            else Fraction(projection._pixels_per_second, 1)
        )
        if state.mode is _PointerMode.MOVE:
            effective = max(delta, -state.base_geometry.x)
            bounds = self._active_move_bounds
            if bounds is None:
                return effective
            current_start = state.base_geometry.x / pixels_per_second
            lower = bounds.start_min.to_fraction()
            upper = (
                None
                if bounds.start_max is None
                else bounds.start_max.to_fraction()
            )
            next_start = current_start + effective / pixels_per_second
            next_start = max(lower, next_start)
            if upper is not None:
                next_start = min(upper, next_start)
            return (next_start - current_start) * pixels_per_second
        if state.mode is _PointerMode.TRIM_START:
            effective = min(delta, state.base_geometry.width - minimum_width)
            bounds = self._active_trim_bounds
            if bounds is None:
                return effective
            current_start = state.base_geometry.x / pixels_per_second
            next_start = current_start + effective / pixels_per_second
            next_start = max(bounds.start_min.to_fraction(), next_start)
            next_start = min(bounds.start_max.to_fraction(), next_start)
            return (next_start - current_start) * pixels_per_second
        effective = max(delta, -(state.base_geometry.width - minimum_width))
        bounds = self._active_trim_bounds
        if bounds is None:
            return effective
        current_end = (
            state.base_geometry.x + state.base_geometry.width
        ) / pixels_per_second
        next_end = current_end + effective / pixels_per_second
        next_end = max(bounds.end_min.to_fraction(), next_end)
        if bounds.end_max is not None:
            next_end = min(bounds.end_max.to_fraction(), next_end)
        return (next_end - current_end) * pixels_per_second

    def _build_drag_overlay(
        self,
        state: _PointerState,
        delta: Fraction,
    ) -> _TimelineDragOverlay:
        geometry = state.base_geometry
        if state.mode is _PointerMode.MOVE:
            geometry = _PixelGeometry(
                x=geometry.x + delta,
                y=geometry.y,
                width=geometry.width,
                height=geometry.height,
            )
        elif state.mode is _PointerMode.TRIM_START:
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
        return _TimelineDragOverlay(
            (
                _TimelineDragOverlayVisual(
                    visual_key=state.visual_key,
                    geometry=geometry,
                    mode=state.mode.value,
                    state="active",
                    z_order=25,
                ),
            )
        )

    def _publish_drag_overlay(
        self,
        overlay: _TimelineDragOverlay,
        *,
        selection_visual: _TimelineSelectionVisual | None = None,
        selection_identity: tuple[tuple[str, ...], str | None] | None = None,
    ) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        next_selection = (
            envelope.selection_visual
            if selection_visual is None
            else selection_visual
        )
        accepted = self._render_owner.publish_drag_overlay(
            overlay,
            selection_visual=next_selection,
            selection_identity=(
                self._selection_identity_payload(envelope)
                if selection_identity is None
                else selection_identity
            ),
            expected_renderer_epoch=envelope.renderer_epoch,
            expected_render_generation=envelope.render_generation,
        )
        if accepted is None:
            return False
        if accepted is not envelope:
            return self._set_render_envelope(accepted)
        return True

    def _create_pointer_intent(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | None:
        projection = self._render_owner.projection
        card = self._card_for_key(envelope, state.visual_key)
        if projection is None or card is None:
            return None
        clip_id = str(projection._resolve_clip_id(state.visual_key))
        if state.mode is _PointerMode.MOVE:
            intent = MoveClipIntent(
                clip_id=clip_id,
                new_start=projection._time_for_content_x(
                    card.geometry.x + delta,
                ),
                target_track_id=None,
            )
            self._last_move_intent = intent
            return intent
        new_edge = projection._time_for_content_x(
            (
                card.geometry.x + delta
                if state.mode is _PointerMode.TRIM_START
                else card.geometry.x + card.geometry.width + delta
            )
        )
        if state.mode is _PointerMode.TRIM_START:
            intent = TrimClipStartIntent(clip_id=clip_id, new_start=new_edge)
            self._last_trim_start_intent = intent
            return intent
        intent = TrimClipEndIntent(clip_id=clip_id, new_end=new_edge)
        self._last_trim_end_intent = intent
        return intent

    def _finish_pointer_gesture(self) -> None:
        was_active = self._pointer_state is not None
        if was_active:
            self._publish_drag_overlay(_TimelineDragOverlay(()))
        self._pointer_state = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._left_press_handled = False
        self._hover_hit = None
        self._clear_shared_seam_state()
        self._set_pointer_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        if was_active:
            self.drag_active_changed.emit(False)

    def _cancel_pointer_interaction(
        self,
        *,
        publish_overlay: bool = True,
    ) -> None:
        was_active = self._pointer_state is not None
        if publish_overlay and was_active:
            self._publish_drag_overlay(_TimelineDragOverlay(()))
        self._pointer_state = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._left_press_handled = False
        self._hover_hit = None
        self._clear_shared_seam_state()
        self._set_pointer_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        if was_active:
            self.drag_active_changed.emit(False)

    def _set_pointer_visual(self) -> None:
        envelope = self._accepted_render_envelope
        hit = self._hover_hit
        if envelope is None:
            self._pointer_visuals = ()
        else:
            state = self._pointer_state
            if state is not None:
                card = self._card_for_key(envelope, state.visual_key)
                if card is None:
                    self._pointer_visuals = ()
                else:
                    self._pointer_visuals = (
                        _pointer_visual_payload(
                            card,
                            edge=(
                                state.mode
                                if state.mode is not _PointerMode.MOVE
                                else None
                            ),
                            pressed=state.mode is not _PointerMode.MOVE,
                            dragging=state.feedback_active,
                        ),
                    )
            elif hit is None:
                self._pointer_visuals = ()
            else:
                card = self._card_for_key(envelope, hit.visual_key)
                self._pointer_visuals = (
                    ()
                    if card is None
                    else (
                        _pointer_visual_payload(
                            card,
                            edge=hit.edge,
                            pressed=False,
                            dragging=False,
                        ),
                    )
                )
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty("pointerVisual", list(self._pointer_visuals))
        except RuntimeError:
            return

    def _set_pointer_cursor(self, cursor: Qt.CursorShape) -> None:
        quick_view = self._quick_view
        container = self._container
        if quick_view is not None:
            try:
                quick_view.setCursor(cursor)
            except RuntimeError:
                pass
        if container is not None:
            try:
                container.setCursor(cursor)
            except RuntimeError:
                pass

    def _focus_input(self) -> None:
        container = self._container
        if container is not None:
            try:
                container.setFocus(Qt.FocusReason.MouseFocusReason)
            except RuntimeError:
                pass
        quick_view = self._quick_view
        if quick_view is not None:
            try:
                quick_view.requestActivate()
            except RuntimeError:
                pass

    def _capture_pointer(self) -> bool:
        if self._pointer_capture_active:
            return True
        quick_view = self._quick_view
        if quick_view is not None:
            try:
                quick_view.setMouseGrabEnabled(True)
                self._pointer_capture_target = "quick_window"
                self._pointer_capture_active = True
                return True
            except (AttributeError, RuntimeError):
                pass
        container = self._container
        if container is None:
            return False
        try:
            container.grabMouse()
            self._pointer_capture_target = "container"
            self._pointer_capture_active = QWidget.mouseGrabber() is container
            return self._pointer_capture_active
        except RuntimeError:
            return False

    def _release_pointer_capture(self) -> None:
        if not self._pointer_capture_active:
            return
        target = self._pointer_capture_target
        quick_view = self._quick_view
        container = self._container
        try:
            if target == "quick_window" and quick_view is not None:
                quick_view.setMouseGrabEnabled(False)
            elif target == "container" and container is not None:
                if QWidget.mouseGrabber() is container:
                    container.releaseMouse()
        except (AttributeError, RuntimeError):
            pass
        finally:
            self._pointer_capture_target = None
            self._pointer_capture_active = False

    def _widgets_to_quick_window(self, position: QPointF) -> QPointF:
        container = self._container
        quick_view = self._quick_view
        if container is None or quick_view is None:
            return _as_qpointf(position)
        try:
            global_position = container.mapToGlobal(QPoint(0, 0))
            window_position = quick_view.mapToGlobal(QPoint(0, 0))
        except RuntimeError:
            return _as_qpointf(position)
        return QPointF(
            position.x() + global_position.x() - window_position.x(),
            position.y() + global_position.y() - window_position.y(),
        )

    def _quick_window_to_widgets(self, position: QPointF) -> QPointF:
        container = self._container
        quick_view = self._quick_view
        if container is None or quick_view is None:
            return _as_qpointf(position)
        try:
            global_position = quick_view.mapToGlobal(QPoint(0, 0))
            container_position = container.mapToGlobal(QPoint(0, 0))
        except RuntimeError:
            return _as_qpointf(position)
        return QPointF(
            position.x() + global_position.x() - container_position.x(),
            position.y() + global_position.y() - container_position.y(),
        )

    def _viewport_size(self) -> tuple[int, int]:
        quick_view = self._quick_view
        container = self._container
        width = 0 if quick_view is None else quick_view.width()
        height = 0 if quick_view is None else quick_view.height()
        if (width <= 0 or height <= 0) and container is not None:
            width = container.width()
            height = container.height()
        return max(1, int(width)), max(1, int(height))

    def _viewport_payload_from_qt(
        self,
        *,
        horizontal_scale: Fraction | None = None,
        offset: tuple[Fraction, Fraction] | None = None,
        logical_viewport_size: tuple[Fraction, Fraction] | None = None,
    ) -> _TimelineViewportPayload | None:
        envelope = self._accepted_render_envelope
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return None
        scale = (
            envelope.viewport.horizontal_scale
            if horizontal_scale is None
            else horizontal_scale
        )
        if scale <= 0:
            return None
        current_offset = envelope.viewport.offset if offset is None else offset
        if logical_viewport_size is None:
            width, height = self._viewport_size()
            size = (Fraction(width), Fraction(height))
        else:
            size = logical_viewport_size
        offset = self._clamp_viewport_offset(scale, current_offset, size)
        content_width = Fraction(projection.snapshot.content_width)
        content_height = Fraction(projection.snapshot.content_height)
        viewport_width, viewport_height = size
        if content_width <= 0:
            visible_time_range = TimeRange(Time.zero(), Time.seconds(1))
        else:
            visible_start_x = max(offset[0], Fraction(0))
            visible_end_x = min(
                offset[0] + viewport_width / scale,
                content_width,
            )
            if visible_end_x <= visible_start_x:
                visible_start_x = Fraction(0)
                visible_end_x = min(content_width, viewport_width / scale)
            pixels_per_second = Fraction(projection._pixels_per_second, 1)
            visible_time_range = TimeRange.from_start_end(
                Time.seconds(visible_start_x / pixels_per_second),
                Time.seconds(visible_end_x / pixels_per_second),
            )
        quick_view = self._quick_view
        dpr_value = 1.0 if quick_view is None else quick_view.devicePixelRatio()
        return _TimelineViewportPayload(
            horizontal_scale=scale,
            offset=offset,
            logical_viewport_size=size,
            normalized_dpr=_normalized_dpr(dpr_value),
            visible_time_range=visible_time_range,
        )

    def _clamp_viewport_offset(
        self,
        scale: Fraction,
        offset: tuple[Fraction, Fraction],
        size: tuple[Fraction, Fraction],
    ) -> tuple[Fraction, Fraction]:
        projection = self._render_owner.projection
        if projection is None:
            return offset
        width, height = size
        max_x = max(
            Fraction(0),
            Fraction(projection.snapshot.content_width) - width / scale,
        )
        max_y = max(
            Fraction(0),
            Fraction(projection.snapshot.content_height) - height,
        )
        return (
            min(max(Fraction(0), offset[0]), max_x),
            min(max(Fraction(0), offset[1]), max_y),
        )

    def _request_viewport_proposal(self) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        payload = self._viewport_payload_from_qt()
        if payload is None:
            return False
        return self._emit_viewport_proposal(payload)

    def _emit_viewport_proposal(
        self,
        payload: _TimelineViewportPayload,
    ) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        self.viewport_proposal.emit(
            _TimelineViewportProposal(
                payload=payload,
                tab_id=envelope.tab_id,
                session_id=envelope.session_id,
                runtime_id=envelope.runtime_id,
                runtime_generation=envelope.runtime_generation,
                base_viewport_revision=envelope.viewport_revision,
                renderer_epoch=envelope.renderer_epoch,
                render_generation=envelope.render_generation,
            )
        )
        return True

    def _propose_horizontal_scale(
        self,
        scale: Fraction,
        *,
        anchor_x: Fraction | None = None,
    ) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        resolved_scale = min(
            _MAX_HORIZONTAL_SCALE,
            max(_MIN_HORIZONTAL_SCALE, Fraction(scale)),
        )
        current_scale = envelope.viewport.horizontal_scale
        current_offset = envelope.viewport.offset
        width, _height = self._viewport_size()
        if anchor_x is None:
            anchor_x = Fraction(width, 2)
        scene_x = current_offset[0] + anchor_x / current_scale
        next_offset = (
            scene_x - anchor_x / resolved_scale,
            current_offset[1],
        )
        payload = self._viewport_payload_from_qt(
            horizontal_scale=resolved_scale,
            offset=next_offset,
        )
        if payload is None:
            return False
        return self._emit_viewport_proposal(payload)

    def reset_zoom(self) -> None:
        self._propose_horizontal_scale(Fraction(1, 1))

    def zoom_in(self) -> None:
        envelope = self._accepted_render_envelope
        if envelope is not None:
            self._propose_horizontal_scale(
                envelope.viewport.horizontal_scale * Fraction(6, 5)
            )

    def zoom_out(self) -> None:
        envelope = self._accepted_render_envelope
        if envelope is not None:
            self._propose_horizontal_scale(
                envelope.viewport.horizontal_scale * Fraction(5, 6)
            )

    def _frame_workspace_content(self) -> bool:
        """Give the first real Workspace frame a legible horizontal scale."""

        if self._workspace_content_framed:
            return True
        if (
            not self.isVisible()
            or self._viewport_size()[0] <= 0
            or self._accepted_render_envelope is None
        ):
            return False
        if not self._propose_horizontal_scale(Fraction(5, 2)):
            return False
        envelope = self._accepted_render_envelope
        self._workspace_content_framed = (
            envelope is not None
            and envelope.viewport.horizontal_scale == Fraction(5, 2)
        )
        return self._workspace_content_framed

    def _reapply_render_envelope(self) -> bool:
        if self._quick_view is None:
            if not self._resume_renderer():
                return False
        envelope = self._render_owner.envelope
        if envelope is None:
            return False
        return self._set_render_envelope(envelope)

    def _resume_renderer(self) -> bool:
        if self._closed:
            return False
        if self._quick_view is not None:
            return True
        if self._renderer_state != "loading":
            return False
        self._resume_viewport_sync_pending = True
        resumed = self._build_renderer()
        if not resumed:
            self._resume_viewport_sync_pending = False
        elif self.isVisible():
            QTimer.singleShot(0, self._release_resume_viewport_sync)
        return resumed

    def _release_resume_viewport_sync(self) -> None:
        try:
            if (
                not isValid(self)
                or self._closed
                or not self._resume_viewport_sync_pending
            ):
                return
        except RuntimeError:
            return
        self._resume_viewport_sync_pending = False
        self._schedule_viewport_proposal()

    def request_split(self, at: Time) -> bool:
        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        if (
            self._input_envelope() is None
            or self._selected_clip_id is None
            or self.has_active_drag
        ):
            return False
        self.command_requested.emit(CommandId.EDIT_SPLIT, at)
        return True

    def _propose_scroll(
        self,
        delta_x: Fraction,
        delta_y: Fraction,
    ) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        current = envelope.viewport
        payload = self._viewport_payload_from_qt(
            offset=(
                current.offset_x + delta_x / current.horizontal_scale,
                current.offset_y + delta_y,
            )
        )
        if payload is None:
            return False
        return self._emit_viewport_proposal(payload)

    def _handle_wheel(self, event: object, window_pos: QPointF) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        modifiers = getattr(event, "modifiers")()
        angle_delta = getattr(event, "angleDelta")()
        pixel_delta = getattr(event, "pixelDelta")()
        if modifiers & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            amount = pixel_delta.y() or angle_delta.y()
            if amount == 0:
                return True
            steps = max(1, abs(int(amount)) // 120)
            factor = Fraction(6, 5) if amount > 0 else Fraction(5, 6)
            scale = envelope.viewport.horizontal_scale
            for _ in range(steps):
                scale *= factor
            self._propose_horizontal_scale(
                scale,
                anchor_x=_fraction_from_float(window_pos.x()),
            )
            return True

        delta_x = pixel_delta.x()
        delta_y = pixel_delta.y()
        if delta_x == 0 and delta_y == 0:
            delta_x = angle_delta.x() * _WHEEL_SCROLL_STEP / 120
            delta_y = angle_delta.y() * _WHEEL_SCROLL_STEP / 120
        if modifiers & Qt.KeyboardModifier.ShiftModifier and delta_x == 0:
            delta_x, delta_y = delta_y, 0
        self._propose_scroll(-delta_x, -delta_y)
        return True

    def _schedule_viewport_proposal(self) -> None:
        if (
            self._accepted_render_envelope is None
            or self._resume_viewport_sync_pending
        ):
            return
        self._viewport_schedule_serial += 1
        token = (
            self._renderer_generation,
            self._acceptance_generation,
            self._viewport_schedule_serial,
        )
        QTimer.singleShot(
            0,
            lambda expected=token: self._emit_scheduled_viewport(expected),
        )

    def _emit_scheduled_viewport(self, token: tuple[int, int, int]) -> None:
        if not self._renderer_callback_is_current(token[0]):
            return
        if token != (
            self._renderer_generation,
            self._acceptance_generation,
            self._viewport_schedule_serial,
        ):
            return
        self._request_viewport_proposal()

    def eventFilter(self, watched: object, event: object) -> bool:
        if watched is not self._quick_view and watched is not self._container:
            return super().eventFilter(watched, event)
        event_type = event.type()
        if event_type in {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonRelease,
        }:
            position = self._event_window_position(watched, event)
            if position is None:
                return super().eventFilter(watched, event)
            if event_type is QEvent.Type.MouseButtonPress:
                if event.button() != Qt.MouseButton.LeftButton:
                    return super().eventFilter(watched, event)
                handled = self.handle_mouse_press(position, event.modifiers())
            elif event_type is QEvent.Type.MouseMove:
                handled = self.handle_mouse_move(position)
            else:
                was_handled = (
                    self._left_press_handled or self._pointer_state is not None
                )
                self.handle_mouse_release(position)
                handled = was_handled
            if handled:
                event.accept()
                return True
        elif event_type is QEvent.Type.Wheel:
            position = self._event_window_position(watched, event)
            if position is not None and self._handle_wheel(event, position):
                event.accept()
                return True
        elif event_type is QEvent.Type.KeyPress:
            if self._handle_key_press(event):
                event.accept()
                return True
        elif event_type in {
            QEvent.Type.FocusOut,
            QEvent.Type.WindowDeactivate,
        }:
            if self._pointer_state is not None or self._left_press_handled:
                self._cancel_pointer_interaction()
        elif event_type is QEvent.Type.Leave:
            if self._pointer_state is None:
                self._hover_hit = None
                self._clear_shared_seam_state()
                self._set_pointer_visual()
                self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        elif event_type in {
            QEvent.Type.Resize,
            QEvent.Type.DevicePixelRatioChange,
        }:
            self._schedule_viewport_proposal()
        return super().eventFilter(watched, event)

    def _event_window_position(
        self,
        watched: object,
        event: object,
    ) -> QPointF | None:
        position_method = getattr(event, "position", None)
        if not callable(position_method):
            return None
        position = _as_qpointf(position_method())
        if watched is self._container:
            return self._widgets_to_quick_window(position)
        return position

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        self._schedule_viewport_proposal()

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        if self._resume_viewport_sync_pending:
            QTimer.singleShot(0, self._release_resume_viewport_sync)
        self._schedule_viewport_proposal()

    def keyPressEvent(self, event: object) -> None:
        if self._handle_key_press(event):
            event.accept()
            return
        super().keyPressEvent(event)

    def _handle_key_press(self, event: object) -> bool:
        if event.isAutoRepeat():
            return False
        if (
            event.key() == Qt.Key.Key_Escape
            and (
                self._pointer_state is not None
                or self._left_press_handled
            )
        ):
            self._cancel_pointer_interaction()
            return True
        if (
            event.key() == Qt.Key.Key_Delete
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and self._selected_clip_id is not None
            and not self.has_active_drag
            and self._input_envelope() is not None
        ):
            self.command_requested.emit(CommandId.EDIT_DELETE, None)
            return True
        return False

    def _set_render_envelope(self, envelope: _TimelineRenderEnvelope) -> bool:
        """Apply an owner-accepted immutable envelope to the QML leaf."""

        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        if (
            self._closed
            or not self._acceptance_active
            or self._renderer_state not in {"ready", "degraded"}
        ):
            return False
        if not self._render_owner.accepts(envelope):
            return False
        previous = self._accepted_render_envelope
        if (
            self._pointer_state is not None
            and previous is not None
            and (
                previous.snapshot is not envelope.snapshot
                or previous.selection_visual != envelope.selection_visual
                or previous.tab_id != envelope.tab_id
                or previous.session_id != envelope.session_id
                or previous.runtime_id != envelope.runtime_id
                or previous.runtime_generation != envelope.runtime_generation
                or previous.tab_revision != envelope.tab_revision
                or previous.session_revision != envelope.session_revision
                or previous.project_revision != envelope.project_revision
                or previous.runtime_revision != envelope.runtime_revision
                or previous.renderer_epoch != envelope.renderer_epoch
                or previous.viewport_revision != envelope.viewport_revision
            )
        ):
            self._cancel_pointer_interaction(publish_overlay=False)
            if envelope.drag_overlay.clips:
                cleared = self._render_owner.publish_drag_overlay(
                    _TimelineDragOverlay(()),
                    expected_renderer_epoch=envelope.renderer_epoch,
                    expected_render_generation=envelope.render_generation,
                )
                if cleared is None:
                    return False
                envelope = cleared
        quick_view = self._quick_view
        if quick_view is None:
            return False
        try:
            root = quick_view.rootObject()
        except RuntimeError:
            return False
        if root is None:
            self._needs_owner_envelope = True
            return False

        try:
            self._set_qml_theme_tokens(root)
            projection = _qml_projection(envelope)
            root.setProperty("projection", projection)
            self._set_qml_rejection_visual(root)
        except Exception:
            self._mark_renderer_failure(
                "projection_apply",
                generation=self._renderer_generation,
            )
            return False

        self._accepted_render_envelope = envelope
        self._needs_owner_envelope = False
        if self._rejection_visual is not None and not any(
            card.visual_key == self._rejection_visual["visualKey"]
            for card in envelope.snapshot.cards
        ):
            self._rejection_visual = None
        self._sync_selected_clip_id(envelope)
        self._publish_rejection_visual()
        self._set_pointer_visual()
        self._schedule_frame_watchdog()
        self.render_envelope_changed.emit(envelope)
        return True

    def _build_renderer(self) -> bool:
        if self._closed:
            return False

        self._renderer_generation += 1
        generation = self._renderer_generation
        self._acceptance_active = True
        self._renderer_failure_code = None
        self._renderer_capability = "unknown"
        self._set_renderer_state("loading")

        if not _QML_PATH.is_file():
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            return False

        try:
            quick_view = QQuickView()
        except Exception:
            self._mark_renderer_failure(
                "rhi",
                generation=generation,
                unavailable=True,
            )
            return False

        self._quick_view = quick_view
        try:
            self._connect_renderer_signals(quick_view, generation)
        except Exception:
            self._mark_renderer_failure(
                "scenegraph",
                generation=generation,
            )
            self._teardown_renderer()
            return False
        try:
            quick_view.setObjectName("movix-timeline-quick-view")
            quick_view.setResizeMode(
                QQuickView.ResizeMode.SizeRootObjectToView
            )
            quick_view.setColor(Qt.GlobalColor.transparent)
            qml_url = QUrl.fromLocalFile(str(_QML_PATH))
            component = QQmlComponent(quick_view.engine(), quick_view)
            component.loadUrl(
                qml_url,
                QQmlComponent.CompilationMode.PreferSynchronous,
            )
            if component.status() == QQmlComponent.Status.Error:
                raise RuntimeError("Timeline QML component failed to load")
            quick_root = component.create()
            if quick_root is None:
                raise RuntimeError("Timeline QML root is unavailable")
            quick_view.setContent(qml_url, component, quick_root)
            self._qml_component = component
        except Exception:
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            self._teardown_renderer()
            return False

        if not self._acceptance_active or self._quick_view_status_is_error(
            quick_view
        ):
            if self._acceptance_active:
                self._mark_renderer_failure(
                    "qml_load",
                    generation=generation,
                    unavailable=True,
                )
            self._teardown_renderer()
            return False

        try:
            container = QWidget.createWindowContainer(quick_view, self)
            container.setObjectName("movix-timeline-quick-container")
            container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            quick_view.installEventFilter(self)
            container.installEventFilter(self)
            self._container = container
            self._layout.addWidget(container)
        except Exception:
            self._mark_renderer_failure(
                "rhi",
                generation=generation,
                unavailable=True,
            )
            self._teardown_renderer()
            return False

        self._set_renderer_state("ready")
        self._observe_renderer_capability(generation)
        quick_root = quick_view.rootObject()
        if quick_root is not None:
            self._set_qml_theme_tokens(quick_root)
        self._apply_current_owner_envelope()
        return self._renderer_state in {"ready", "degraded"}

    def _connect_renderer_signals(
        self,
        quick_view: QQuickView,
        generation: int,
    ) -> None:
        quick_view.statusChanged.connect(
            lambda status, token=generation: self._on_status_changed(
                token,
                status,
            )
        )
        quick_view.sceneGraphInitialized.connect(
            lambda token=generation: self._on_scene_graph_initialized(token)
        )
        quick_view.sceneGraphError.connect(
            lambda error, _message, token=generation: (
                self._on_scene_graph_error(token, error)
            )
        )
        quick_view.afterFrameEnd.connect(
            lambda token=generation: self._on_after_frame_end(token)
        )
        quick_view.widthChanged.connect(
            lambda _value, token=generation: self._on_renderer_resize(token)
        )
        quick_view.heightChanged.connect(
            lambda _value, token=generation: self._on_renderer_resize(token)
        )
        quick_view.destroyed.connect(
            lambda _object=None, token=generation: self._on_renderer_destroyed(
                token
            )
        )

    def _on_status_changed(self, generation: int, status: object) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        try:
            is_error = status == QQuickView.Status.Error
        except Exception:
            is_error = getattr(status, "name", "") == "Error"
        if is_error:
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            return
        if getattr(status, "name", "") == "Ready":
            if self._renderer_state == "loading":
                self._set_renderer_state("ready")
            self._apply_current_owner_envelope()

    def _on_scene_graph_initialized(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        if self._renderer_state == "loading":
            self._set_renderer_state("ready")
        self._observe_renderer_capability(generation)
        self._apply_current_owner_envelope()

    def _on_scene_graph_error(self, generation: int, error: object) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        error_name = getattr(error, "name", "")
        code = "rhi" if error_name == "ContextNotAvailable" else "scenegraph"
        self._mark_renderer_failure(code, generation=generation)

    def _on_renderer_destroyed(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._mark_renderer_failure("scenegraph", generation=generation)

    def _on_after_frame_end(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        token = self._pending_frame_token
        if token is None or token[:2] != (
            generation,
            self._acceptance_generation,
        ):
            return
        self._pending_frame_token = None

    def _on_renderer_resize(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._schedule_viewport_proposal()

    def _schedule_frame_watchdog(self) -> None:
        self._frame_serial += 1
        token = (
            self._renderer_generation,
            self._acceptance_generation,
            self._frame_serial,
        )
        self._pending_frame_token = token
        QTimer.singleShot(
            _FRAME_WATCHDOG_MILLISECONDS,
            lambda expected=token: self._on_frame_watchdog(expected),
        )

    def _on_frame_watchdog(self, token: tuple[int, int, int]) -> None:
        if not self._renderer_callback_is_current(token[0]):
            return
        if (
            self._closed
            or not self._acceptance_active
            or token != self._pending_frame_token
            or token[0] != self._renderer_generation
        ):
            return
        self._mark_renderer_failure(
            "frame_lifecycle",
            generation=token[0],
        )

    def _observe_renderer_capability(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            renderer_interface = quick_view.rendererInterface()
            graphics_api = (
                None
                if renderer_interface is None
                else renderer_interface.graphicsApi()
            )
            api_name = getattr(graphics_api, "name", "")
            if api_name == "Software":
                capability = "software_rhi"
            elif api_name in {"", "Unknown"}:
                capability = "unknown"
            else:
                capability = "hardware_rhi"
        except Exception:
            capability = "degraded"
        self._set_renderer_capability(capability)

    def _set_renderer_capability(self, capability: str) -> None:
        if capability not in _RENDERER_CAPABILITIES:
            capability = "degraded"
        self._renderer_capability = capability
        if capability == "degraded" and self._renderer_state == "ready":
            self._set_renderer_state("degraded")
        elif (
            capability != "degraded"
            and self._renderer_state == "degraded"
        ):
            self._set_renderer_state("ready")
        else:
            self._publish_renderer_state()
        self.renderer_capability_changed.emit(capability)

    def _set_renderer_state(self, state: str) -> None:
        if state not in _RENDERER_STATES:
            raise ValueError("unsupported private renderer state")
        self._renderer_state = state
        self._publish_renderer_state()
        self.renderer_state_changed.emit(state)

    def _publish_renderer_state(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is None:
                return
            root.setProperty("rendererState", self._renderer_state)
            root.setProperty("rendererCapability", self._renderer_capability)
        except Exception:
            return

    def _mark_renderer_failure(
        self,
        failure_code: str,
        *,
        generation: int,
        unavailable: bool = False,
    ) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        if failure_code not in _RENDERER_FAILURE_CODES:
            failure_code = "scenegraph"
        self._revoke_acceptance(clear_projection=True)
        self._renderer_failure_code = failure_code
        self._renderer_capability = (
            "unavailable" if unavailable else "degraded"
        )
        self._set_renderer_state(
            "renderer_unavailable" if unavailable else "renderer_failed"
        )
        QTimer.singleShot(
            0,
            lambda token=generation: self._teardown_failed_renderer(token),
        )

    def _teardown_failed_renderer(self, generation: int) -> None:
        try:
            if (
                not isValid(self)
                or self._closed
                or generation != self._renderer_generation
                or self._renderer_state
                not in {"renderer_unavailable", "renderer_failed"}
            ):
                return
        except RuntimeError:
            return
        self._teardown_renderer()

    def _apply_current_owner_envelope(self) -> bool:
        envelope = self._render_owner.envelope
        if envelope is None:
            self._needs_owner_envelope = False
            return True
        applied = self._set_render_envelope(envelope)
        if not applied and self._renderer_state in {"ready", "degraded"}:
            self._needs_owner_envelope = True
        return applied

    def _revoke_acceptance(self, *, clear_projection: bool) -> None:
        if self._acceptance_active:
            self._acceptance_generation += 1
        self._acceptance_active = False
        self._cancel_pointer_interaction(publish_overlay=False)
        self._accepted_render_envelope = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._rejection_visual = None
        self._selected_clip_ids = ()
        self._selected_clip_id = None
        self._hover_hit = None
        self._clear_shared_seam_state()
        self._pending_frame_token = None
        self._needs_owner_envelope = False
        self._resume_viewport_sync_pending = False
        self._set_pointer_visual()
        self._publish_rejection_visual()
        if clear_projection:
            self._clear_qml_projection()

    def _clear_qml_projection(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty("projection", _empty_qml_projection())
        except Exception:
            return

    def _publish_rejection_visual(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                self._set_qml_rejection_visual(root)
        except RuntimeError:
            return

    def _set_qml_rejection_visual(self, root: object) -> None:
        root.setProperty(
            "rejectionVisual",
            {} if self._rejection_visual is None else dict(self._rejection_visual),
        )

    def _semantic_theme_sink_available(self) -> bool:
        if self._closed or self._renderer_state not in {"ready", "degraded"}:
            return False
        quick_view = self._quick_view
        if quick_view is None:
            return False
        try:
            return quick_view.rootObject() is not None
        except RuntimeError:
            return False

    def _capture_semantic_theme_snapshot(self) -> object:
        from .semantic_theme import _SemanticThemeTokens

        quick_view = self._quick_view
        if quick_view is None:
            raise RuntimeError("Timeline Quick theme sink has no QQuickView")
        root = quick_view.rootObject()
        if root is None:
            raise RuntimeError("Timeline Quick theme sink has no QML root")
        return (
            self._semantic_theme_tokens,
            root.property("themeTokens"),
        )

    def _apply_semantic_theme_tokens(self, tokens: object) -> None:
        from .semantic_theme import _SemanticThemeTokens

        if not isinstance(tokens, _SemanticThemeTokens):
            raise TypeError("tokens must be _SemanticThemeTokens")
        quick_view = self._quick_view
        if quick_view is None:
            raise RuntimeError("Timeline Quick theme sink has no QQuickView")
        root = quick_view.rootObject()
        if root is None:
            raise RuntimeError("Timeline Quick theme sink has no QML root")
        self._semantic_theme_tokens = tokens
        self._set_qml_theme_tokens(root)

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        from .semantic_theme import _SemanticThemeTokens

        if (
            not isinstance(snapshot, tuple)
            or len(snapshot) != 2
            or not isinstance(snapshot[0], _SemanticThemeTokens)
            or not isinstance(snapshot[1], dict)
        ):
            raise TypeError("Timeline Quick theme snapshot is invalid")
        quick_view = self._quick_view
        if quick_view is None:
            raise RuntimeError("Timeline Quick theme sink has no QQuickView")
        root = quick_view.rootObject()
        if root is None:
            raise RuntimeError("Timeline Quick theme sink has no QML root")
        self._semantic_theme_tokens = snapshot[0]
        root.setProperty("themeTokens", dict(snapshot[1]))

    def _set_qml_theme_tokens(self, root: object) -> None:
        tokens = self._semantic_theme_tokens
        root.setProperty(
            "themeTokens",
            {field.name: getattr(tokens, field.name) for field in fields(tokens)},
        )

    def _teardown_renderer(self) -> None:
        self._pending_frame_token = None
        self._release_pointer_capture()
        self._renderer_generation += 1
        container = self._container
        quick_view = self._quick_view
        self._container = None
        self._quick_view = None
        if container is not None:
            try:
                container.removeEventFilter(self)
            except RuntimeError:
                pass
        if quick_view is not None:
            try:
                quick_view.removeEventFilter(self)
            except RuntimeError:
                pass
        if container is not None:
            try:
                self._layout.removeWidget(container)
            except RuntimeError:
                pass
            try:
                container.hide()
            except RuntimeError:
                pass
        if quick_view is not None:
            try:
                quick_view.close()
            except RuntimeError:
                pass
            try:
                quick_view.setContent(QUrl(), None, None)
            except (RuntimeError, TypeError):
                pass
        self._qml_component = None
        if container is not None:
            try:
                container.deleteLater()
            except RuntimeError:
                pass
        elif quick_view is not None:
            try:
                quick_view.deleteLater()
            except RuntimeError:
                pass

    def _suspend_renderer(self) -> None:
        if self._closed:
            return
        self._revoke_acceptance(clear_projection=True)
        self._teardown_renderer()
        self._renderer_failure_code = None
        self._renderer_capability = "unknown"
        self._set_renderer_state("loading")

    def _rebuild_renderer(self) -> bool:
        if self._closed:
            return False
        self._revoke_acceptance(clear_projection=True)
        self._teardown_renderer()
        if not self._build_renderer():
            return False
        return self._apply_current_owner_envelope()

    def _renderer_callback_is_current(self, generation: int) -> bool:
        try:
            return (
                isValid(self)
                and not self._closed
                and self._acceptance_active
                and generation == self._renderer_generation
            )
        except RuntimeError:
            return False

    def _quick_view_status_is_error(self, quick_view: QQuickView) -> bool:
        try:
            return quick_view.status() == QQuickView.Status.Error
        except Exception:
            return False

    def _close_renderer(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._revoke_acceptance(clear_projection=True)
        self._renderer_failure_code = None
        self._set_renderer_state("closed")
        self._teardown_renderer()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._close_renderer()
        event.accept()
        super().closeEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Destroy:
            self._close_renderer()
        return super().event(event)

    @property
    def _accepted_envelope(self) -> _TimelineRenderEnvelope | None:
        return self._accepted_render_envelope


def _empty_qml_projection() -> dict[str, object]:
    empty_geometry = {
        "x": 0.0,
        "y": 0.0,
        "width": 0.0,
        "height": 0.0,
    }
    empty_layer = {
        "geometry": empty_geometry.copy(),
        "label": "",
        "visualKind": "empty",
        "themeToken": "surface",
        "visualKey": "",
        "layerZ": 0,
    }
    return {
        "contentWidth": 0.0,
        "contentHeight": 0.0,
        "ruler": empty_layer.copy(),
        "tracks": [],
        "ticks": [],
        "cards": [],
        "playhead": {
            "line": empty_geometry.copy(),
            "handle": empty_geometry.copy(),
            "label": "",
            "themeToken": "playhead",
            "temporalToken": "empty",
            "layerZ": 0,
        },
        "selection": [],
        "dragOverlay": [],
        "viewport": {
            "width": 0.0,
            "height": 0.0,
            "scrollX": 0.0,
            "scrollY": 0.0,
            "scaleX": 1.0,
            "dpr": 1.0,
            "visibleScene": empty_geometry.copy(),
        },
    }


def _as_qpointf(value: object) -> QPointF:
    if isinstance(value, QPointF):
        return QPointF(value)
    if isinstance(value, QPoint):
        return QPointF(value)
    raise TypeError("pointer position must be a QPointF or QPoint")


def _fraction_from_float(value: float) -> Fraction:
    return Fraction(str(value)).limit_denominator(1_000_000)


def _pointer_visual_payload(
    card: _TimelineRenderCard,
    *,
    edge: _PointerMode | None,
    pressed: bool,
    dragging: bool,
) -> dict[str, object]:
    return {
        "visualKey": card.visual_key,
        "geometry": _qml_geometry(card.geometry),
        "edge": "" if edge is None else edge.value,
        "mode": "move" if edge is None else edge.value,
        "highlighted": True,
        "primary": True,
        "pressed": pressed,
        "dragging": dragging,
    }


def _normalized_dpr(value: float) -> Fraction:
    if value <= 0:
        return Fraction(1, 1)
    return Fraction(str(value)).limit_denominator(10_000)


def _quick_selection_modifier_active(
    modifiers: Qt.KeyboardModifier,
) -> bool:
    selection_modifiers = (
        Qt.KeyboardModifier.ControlModifier
        | Qt.KeyboardModifier.ShiftModifier
        | Qt.KeyboardModifier.MetaModifier
    )
    return bool(modifiers & selection_modifiers)


def _qml_projection(envelope: _TimelineRenderEnvelope) -> dict[str, object]:
    snapshot = envelope.snapshot
    resources_by_key = {
        visual.visual_key: visual for visual in snapshot.resource_visuals
    }
    return {
        "contentWidth": float(snapshot.content_width),
        "contentHeight": float(snapshot.content_height),
        "ruler": _qml_ruler(snapshot.ruler),
        "tracks": [_qml_track(track) for track in snapshot.tracks],
        "ticks": [_qml_tick(tick) for tick in snapshot.ticks],
        "cards": [
            _qml_card(card, resources_by_key)
            for card in snapshot.cards
        ],
        "playhead": _qml_playhead(snapshot.playhead),
        "selection": _qml_selection(envelope.selection_visual),
        "dragOverlay": _qml_drag_overlay(envelope.drag_overlay),
        "viewport": _qml_viewport(envelope.viewport_visual),
    }


def _qml_geometry(geometry: _PixelGeometry) -> dict[str, float]:
    return {
        "x": float(geometry.x),
        "y": float(geometry.y),
        "width": float(geometry.width),
        "height": float(geometry.height),
    }


def _qml_ruler(ruler: _TimelineRenderRuler) -> dict[str, object]:
    return _qml_layer(
        geometry=ruler.geometry,
        label=ruler.label,
        visual_kind=ruler.visual_kind,
        theme_token=ruler.theme_token,
        visual_key=ruler.visual_key,
        z_order=ruler.z_order,
    )


def _qml_track(track: _TimelineRenderTrack) -> dict[str, object]:
    return _qml_layer(
        geometry=track.geometry,
        label=track.label,
        visual_kind=track.visual_kind,
        theme_token=track.theme_token,
        visual_key=track.visual_key,
        z_order=track.z_order,
    )


def _qml_tick(tick: _TimelineRenderTick) -> dict[str, object]:
    return _qml_layer(
        geometry=tick.geometry,
        label=tick.label,
        visual_kind=tick.visual_kind,
        theme_token=tick.theme_token,
        visual_key=tick.visual_key,
        z_order=tick.z_order,
    )


def _qml_layer(
    *,
    geometry: _PixelGeometry,
    label: str,
    visual_kind: str,
    theme_token: str,
    visual_key: str,
    z_order: int,
) -> dict[str, object]:
    return {
        "geometry": _qml_geometry(geometry),
        "label": label,
        "visualKind": visual_kind,
        "themeToken": theme_token,
        "visualKey": visual_key,
        "layerZ": z_order,
    }


def _qml_card(
    card: _TimelineRenderCard,
    resources_by_key: dict[str, _TimelineResourceVisual],
) -> dict[str, object]:
    resource_visuals = []
    for visual_key in card.member_visual_keys:
        resource = resources_by_key.get(visual_key)
        if resource is None:
            continue
        role = (
            card.primary_role
            if visual_key == card.primary_visual_key
            else card.companion_role
            if visual_key == card.companion_visual_key
            else "member"
        )
        resource_visuals.append(
            _qml_resource_visual(
                resource,
                role=_resource_role_token(role),
            )
        )
    return {
        "geometry": _qml_geometry(card.geometry),
        "label": card.label,
        "visualKind": "linked_card" if card.companion_visual_key else "clip",
        "themeToken": card.theme_token,
        "visualKey": card.visual_key,
        "linked": card.companion_visual_key is not None,
        "resourceVisuals": resource_visuals,
        "layerZ": card.z_order,
    }


def _qml_resource_visual(
    visual: _TimelineResourceVisual,
    *,
    role: str,
) -> dict[str, object]:
    return {
        "visualKey": visual.visual_key,
        "role": role,
        "token": visual.token,
        "themeToken": _resource_theme_token(visual.token),
        "placeholderStyle": visual.placeholder_style,
        "statusText": visual.status_text,
    }


def _resource_theme_token(token: str) -> str:
    if token == "match":
        return "success"
    if token in {"pending", "unverified", "offline", "unbound"}:
        return "warning"
    if token in {"changed", "missing", "unsupported", "observation_failed"}:
        return "error"
    if token == "binding_mismatch":
        return "accent_violet"
    return "text_secondary"


def _resource_role_token(role: str | None) -> str:
    if role == "video":
        return "V"
    if role == "audio":
        return "A"
    if role == "member":
        return "M"
    raise ValueError("unsupported Timeline resource visual role")


def _qml_playhead(playhead: _TimelineRenderPlayhead) -> dict[str, object]:
    return {
        "line": _qml_geometry(playhead.line_geometry),
        "handle": _qml_geometry(playhead.handle_geometry),
        "label": playhead.label,
        "themeToken": playhead.theme_token,
        "temporalToken": playhead.temporal_token,
        "layerZ": playhead.z_order,
    }


def _qml_selection(
    selection: _TimelineSelectionVisual,
) -> list[dict[str, object]]:
    return [
        {
            "visualKey": item.visual_key,
            "tokens": sorted(item.tokens),
        }
        for item in selection.clips
    ]


def _qml_drag_overlay(
    overlay: _TimelineDragOverlay,
) -> list[dict[str, object]]:
    return [
        {
            "visualKey": item.visual_key,
            "geometry": _qml_geometry(item.geometry),
            "mode": item.mode,
            "state": item.state,
            "layerZ": item.z_order,
        }
        for item in overlay.clips
    ]


def _qml_viewport(
    viewport: _TimelineViewportVisual,
) -> dict[str, object]:
    return {
        "width": float(viewport.logical_width),
        "height": float(viewport.logical_height),
        "scrollX": float(viewport.pixel_scroll_x),
        "scrollY": float(viewport.pixel_scroll_y),
        "scaleX": float(viewport.scale_x),
        "dpr": float(viewport.dpr),
        "visibleScene": _qml_geometry(viewport.visible_scene_geometry),
    }


__all__: list[str] = []
