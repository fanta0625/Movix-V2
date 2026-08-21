from __future__ import annotations

try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QKeyEvent, QPainter
    from PySide6.QtWidgets import QGraphicsView, QWidget
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.core import Time
from movix.app import CommandId
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderEnvelope,
    _TimelineRenderProjectionOwner,
)

from .timeline_scene import TimelineScene


class TimelineView(QGraphicsView):
    """QGraphicsView for TimelineViewModel."""

    command_requested = Signal(object, object)
    selected_clip_id_changed = Signal(object)
    drag_active_changed = Signal(bool)

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._timeline_scene = TimelineScene(parent=self)
        self._pending_render_envelope: _TimelineRenderEnvelope | None = None
        self._timeline_scene.selected_clip_id_changed.connect(
            self._forward_selected_clip_id_changed
        )
        self._timeline_scene.drag_active_changed.connect(
            self._forward_drag_active_changed
        )
        self.setScene(self._timeline_scene)
        self._configure_view()
        if view_model is not None:
            self.set_view_model(view_model)

    @property
    def timeline_scene(self) -> TimelineScene:
        return self._timeline_scene

    def set_view_model(self, view_model: TimelineViewModel) -> None:
        pending_envelope = self._pending_render_envelope
        self._pending_render_envelope = None
        if pending_envelope is not None:
            if not self._timeline_scene._set_render_envelope(pending_envelope):
                raise RuntimeError("Timeline render envelope consumption was rejected")
            return
        self._timeline_scene.set_view_model(view_model)

    def _set_render_owner(self, owner: _TimelineRenderProjectionOwner) -> None:
        self._timeline_scene._set_render_owner(owner)

    def _stage_render_envelope(self, envelope: _TimelineRenderEnvelope) -> None:
        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        self._pending_render_envelope = envelope

    def _set_render_envelope(self, envelope: _TimelineRenderEnvelope) -> bool:
        self._pending_render_envelope = None
        return self._timeline_scene._set_render_envelope(envelope)

    def _revoke_render_envelope(self) -> None:
        self._pending_render_envelope = None
        self._timeline_scene._revoke_render_envelope()

    def reset_zoom(self) -> None:
        self.resetTransform()

    def zoom_in(self) -> None:
        self.scale(1.2, 1.2)

    def zoom_out(self) -> None:
        self.scale(1 / 1.2, 1 / 1.2)

    def request_split(self, at: Time) -> bool:
        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        selected_clip_id = self._timeline_scene.selected_clip_id
        if selected_clip_id is None or self._timeline_scene.has_active_drag:
            return False
        self.command_requested.emit(CommandId.EDIT_SPLIT, at)
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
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

    def _forward_selected_clip_id_changed(self, clip_id: object) -> None:
        self.selected_clip_id_changed.emit(clip_id)

    def _forward_drag_active_changed(self, active: bool) -> None:
        self.drag_active_changed.emit(active)

    def _configure_view(self) -> None:
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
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


__all__ = [
    "TimelineView",
]
