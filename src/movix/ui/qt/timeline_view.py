from __future__ import annotations

from fractions import Fraction

try:
    from PySide6.QtCore import QEvent, Qt, Signal
    from PySide6.QtGui import QKeyEvent, QPainter, QTransform
    from PySide6.QtWidgets import QFrame, QGraphicsView, QWidget
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.core import Time, TimeRange
from movix.app import CommandId
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderEnvelope,
    _TimelineRenderProjectionOwner,
    _TimelineViewportPayload,
    _TimelineViewportVisual,
    _TimelineViewportProposal,
)

from .timeline_scene import TimelineScene


class TimelineView(QGraphicsView):
    """QGraphicsView for TimelineViewModel."""

    _WORKSPACE_PRESENTATION_SCALE = Fraction(5, 2)

    command_requested = Signal(object, object)
    selected_clip_id_changed = Signal(object)
    drag_active_changed = Signal(bool)
    viewport_proposal = Signal(object)

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pointer_capture_active = False
        self._timeline_scene = TimelineScene(parent=self)
        self._pending_render_envelope: _TimelineRenderEnvelope | None = None
        self._accepted_render_envelope: _TimelineRenderEnvelope | None = None
        self._direct_render_owner: _TimelineRenderProjectionOwner | None = None
        self._applying_viewport = False
        self._horizontal_scale = Fraction(1, 1)
        self._viewport_offset = (Fraction(0, 1), Fraction(0, 1))
        self._applied_viewport_visual: _TimelineViewportVisual | None = None
        self._workspace_content_framed = False
        self._timeline_scene.selected_clip_id_changed.connect(
            self._forward_selected_clip_id_changed
        )
        self._timeline_scene.drag_active_changed.connect(
            self._forward_drag_active_changed
        )
        self._timeline_scene.render_envelope_changed.connect(
            self._accept_scene_render_envelope
        )
        self.setScene(self._timeline_scene)
        self._configure_view()
        if view_model is not None:
            self.set_view_model(view_model)

    @property
    def timeline_scene(self) -> TimelineScene:
        return self._timeline_scene

    def set_view_model(self, view_model: TimelineViewModel) -> None:
        direct_mode = self._timeline_scene._render_owner is None
        pending_envelope = self._pending_render_envelope
        self._pending_render_envelope = None
        if pending_envelope is not None:
            if not self._timeline_scene._set_render_envelope(pending_envelope):
                raise RuntimeError("Timeline render envelope consumption was rejected")
            self._accepted_render_envelope = pending_envelope
            self._apply_viewport(pending_envelope.viewport_visual)
            if direct_mode:
                self._enable_direct_render_owner()
            return
        self._timeline_scene.set_view_model(view_model)
        envelope = self._timeline_scene._render_envelope
        if envelope is None:
            raise RuntimeError("Timeline render envelope publication was rejected")
        self._accepted_render_envelope = envelope
        self._apply_viewport(envelope.viewport_visual)
        if direct_mode:
            self._enable_direct_render_owner()

    def _set_render_owner(self, owner: _TimelineRenderProjectionOwner) -> None:
        self._timeline_scene._set_render_owner(owner)
        envelope = self._timeline_scene._render_envelope
        if envelope is not None:
            self._accepted_render_envelope = envelope
            self._apply_viewport(envelope.viewport_visual)

    def _stage_render_envelope(self, envelope: _TimelineRenderEnvelope) -> None:
        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        self._pending_render_envelope = envelope

    def _set_render_envelope(self, envelope: _TimelineRenderEnvelope) -> bool:
        self._pending_render_envelope = None
        if not self._timeline_scene._set_render_envelope(envelope):
            return False
        self._accepted_render_envelope = envelope
        self._apply_viewport(envelope.viewport_visual)
        return True

    def _revoke_render_envelope(self) -> None:
        self._pending_render_envelope = None
        self._accepted_render_envelope = None
        self._applied_viewport_visual = None
        self._timeline_scene._revoke_render_envelope()

    def reset_zoom(self) -> None:
        self._propose_horizontal_scale(Fraction(1, 1))

    def zoom_in(self) -> None:
        self._propose_horizontal_scale(self._horizontal_scale * Fraction(6, 5))

    def zoom_out(self) -> None:
        self._propose_horizontal_scale(self._horizontal_scale * Fraction(5, 6))

    def _frame_workspace_content(self) -> bool:
        """Give the first real Workspace frame a legible horizontal scale."""

        if self._workspace_content_framed:
            return True
        if (
            not self.isVisible()
            or self.viewport().width() <= 0
            or self._accepted_render_envelope is None
        ):
            return False
        self._propose_horizontal_scale(self._WORKSPACE_PRESENTATION_SCALE)
        self._workspace_content_framed = (
            self._horizontal_scale == self._WORKSPACE_PRESENTATION_SCALE
        )
        return self._workspace_content_framed

    def _reapply_render_envelope(self) -> bool:
        envelope = self._accepted_render_envelope
        if envelope is None:
            return False
        return self._set_render_envelope(envelope)

    def _request_viewport_proposal(self) -> bool:
        envelope = self._accepted_render_envelope
        payload = self._viewport_payload_from_qt()
        if envelope is None or payload is None:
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

    def _enable_direct_render_owner(self) -> None:
        owner = self._timeline_scene._render_owner
        if owner is None:
            raise RuntimeError("Direct TimelineView has no render owner")
        if self._direct_render_owner is owner:
            return
        if self._direct_render_owner is not None:
            raise RuntimeError("Direct TimelineView render owner cannot be replaced")
        self._direct_render_owner = owner
        self.viewport_proposal.connect(self._accept_direct_viewport_proposal)

    def _accept_direct_viewport_proposal(self, proposal: object) -> bool:
        owner = self._direct_render_owner
        if owner is None or not isinstance(proposal, _TimelineViewportProposal):
            return False
        envelope = owner.publish_viewport(
            proposal.payload,
            tab_id=proposal.tab_id,
            session_id=proposal.session_id,
            runtime_id=proposal.runtime_id,
            runtime_generation=proposal.runtime_generation,
            current_tab_id=proposal.tab_id,
            base_viewport_revision=proposal.base_viewport_revision,
            expected_renderer_epoch=proposal.renderer_epoch,
            expected_render_generation=proposal.render_generation,
        )
        if envelope is None:
            return False
        return self._set_render_envelope(envelope)

    def _propose_horizontal_scale(self, scale: Fraction) -> None:
        envelope = self._accepted_render_envelope
        if envelope is None:
            return
        payload = self._viewport_payload_from_qt(
            horizontal_scale=scale,
            offset=self._viewport_offset,
        )
        if payload is None:
            return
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

    def _viewport_payload_from_qt(
        self,
        *,
        horizontal_scale: Fraction | None = None,
        offset: tuple[Fraction, Fraction] | None = None,
    ) -> _TimelineViewportPayload | None:
        projection = self._timeline_scene._projection
        if projection is None:
            return None
        scale = (
            self._horizontal_scale
            if horizontal_scale is None
            else horizontal_scale
        )
        if scale <= 0:
            return None
        if offset is None:
            offset = (
                Fraction(max(0, self.horizontalScrollBar().value()), 1)
                / scale,
                Fraction(max(0, self.verticalScrollBar().value()), 1),
            )
        width = max(1, self.viewport().width())
        height = max(1, self.viewport().height())
        pixels_per_second = Fraction(projection._pixels_per_second, 1)
        content_width = Fraction(projection.snapshot.content_width)
        if content_width <= 0:
            visible_time_range = TimeRange(Time.zero(), Time.seconds(1))
        else:
            content_origin_x, _ = self._timeline_scene._content_origin
            viewport_start_x = offset[0]
            viewport_span_x = Fraction(width, 1) / scale
            content_end_x = content_origin_x + content_width
            visible_start_x = max(viewport_start_x, content_origin_x)
            visible_end_x = min(
                viewport_start_x + viewport_span_x,
                content_end_x,
            )
            if visible_end_x <= visible_start_x:
                if viewport_start_x >= content_end_x:
                    visible_end_x = content_end_x
                    visible_start_x = max(
                        content_origin_x,
                        content_end_x - viewport_span_x,
                    )
                else:
                    visible_start_x = content_origin_x
                    visible_end_x = min(
                        content_end_x,
                        content_origin_x + viewport_span_x,
                    )
            visible_start = (visible_start_x - content_origin_x) / pixels_per_second
            visible_end = (visible_end_x - content_origin_x) / pixels_per_second
            visible_time_range = TimeRange.from_start_end(
                Time.seconds(visible_start),
                Time.seconds(visible_end),
            )
        return _TimelineViewportPayload(
            horizontal_scale=scale,
            offset=offset,
            logical_viewport_size=(Fraction(width, 1), Fraction(height, 1)),
            normalized_dpr=_normalized_dpr(self.devicePixelRatioF()),
            visible_time_range=visible_time_range,
        )

    def _apply_viewport(self, visual: _TimelineViewportVisual) -> None:
        if not isinstance(visual, _TimelineViewportVisual):
            raise TypeError("visual must be a _TimelineViewportVisual")
        self._applying_viewport = True
        try:
            self._applied_viewport_visual = visual
            self._horizontal_scale = visual.scale_x
            self._viewport_offset = (
                visual.visible_scene_geometry.x,
                visual.visible_scene_geometry.y,
            )
            self.setTransform(
                QTransform.fromScale(float(visual.scale_x), 1.0),
                False,
            )
            self.horizontalScrollBar().setValue(
                round(visual.pixel_scroll_x)
            )
            self.verticalScrollBar().setValue(round(visual.pixel_scroll_y))
        finally:
            self._applying_viewport = False

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        if self._applying_viewport:
            return
        envelope = self._accepted_render_envelope
        if envelope is None:
            return
        payload = self._viewport_payload_from_qt()
        self._apply_viewport(envelope.viewport_visual)
        if payload is not None:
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

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if not self._applying_viewport:
            self._request_viewport_proposal()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self._request_viewport_proposal()

    def request_split(self, at: Time) -> bool:
        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        selected_clip_id = self._timeline_scene.selected_clip_id
        if selected_clip_id is None or self._timeline_scene.has_active_drag:
            return False
        self.command_requested.emit(CommandId.EDIT_SPLIT, at)
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() == Qt.Key.Key_Escape
            and not event.isAutoRepeat()
            and self._timeline_scene.has_active_drag
        ):
            self._timeline_scene.cancel_active_drag()
            event.accept()
            return
        selected_clip_id = self._timeline_scene.selected_clip_id
        if (
            event.key() == Qt.Key.Key_Delete
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and not event.isAutoRepeat()
            and selected_clip_id is not None
            and not self._timeline_scene.has_active_drag
        ):
            self.command_requested.emit(CommandId.EDIT_DELETE, None)
            event.accept()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._timeline_scene.clear_hover()
        super().leaveEvent(event)

    def closeEvent(self, event: object) -> None:
        self._cancel_pointer_interaction()
        super().closeEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Destroy:
            self._cancel_pointer_interaction()
        return super().event(event)

    def _forward_selected_clip_id_changed(self, clip_id: object) -> None:
        self.selected_clip_id_changed.emit(clip_id)

    def _forward_drag_active_changed(self, active: bool) -> None:
        if active:
            self._capture_pointer()
        else:
            self._release_pointer_capture()
        self.drag_active_changed.emit(active)

    def _capture_pointer(self) -> None:
        viewport = self.viewport()
        if not viewport.isVisible():
            self._pointer_capture_active = False
            return
        if QWidget.mouseGrabber() is not viewport:
            viewport.grabMouse()
        self._pointer_capture_active = QWidget.mouseGrabber() is viewport

    def _release_pointer_capture(self) -> None:
        if not getattr(self, "_pointer_capture_active", False):
            return
        viewport = self.viewport()
        if QWidget.mouseGrabber() is viewport:
            viewport.releaseMouse()
        self._pointer_capture_active = False

    def _cancel_pointer_interaction(self) -> None:
        if self._timeline_scene.has_active_drag:
            self._timeline_scene.cancel_active_drag()
        self._release_pointer_capture()

    def _accept_scene_render_envelope(self, envelope: object) -> None:
        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        self._accepted_render_envelope = envelope
        if self._applied_viewport_visual != envelope.viewport_visual:
            self._apply_viewport(envelope.viewport_visual)

    def _configure_view(self) -> None:
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setLineWidth(0)
        self.setMidLineWidth(0)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate
        )
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse
        )
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)


def _normalized_dpr(value: float) -> Fraction:
    if value <= 0:
        return Fraction(1, 1)
    return Fraction(str(value)).limit_denominator(10_000)


__all__ = [
    "TimelineView",
]
