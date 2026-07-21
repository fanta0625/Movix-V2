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
from movix.ui.viewmodel import TimelineViewModel
from movix.ui import DeleteClipIntent, SplitClipIntent

from .timeline_scene import TimelineScene


class TimelineView(QGraphicsView):
    """QGraphicsView for TimelineViewModel."""

    delete_intent_created = Signal(object)
    split_intent_created = Signal(object)
    selected_clip_id_changed = Signal(object)
    drag_active_changed = Signal(bool)

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._timeline_scene = TimelineScene(parent=self)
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
        self._timeline_scene.set_view_model(view_model)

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
        self.split_intent_created.emit(SplitClipIntent(selected_clip_id, at))
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        selected_clip_id = self._timeline_scene.selected_clip_id
        if (
            event.key() == Qt.Key.Key_Delete
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and selected_clip_id is not None
            and not self._timeline_scene.has_active_drag
        ):
            self.delete_intent_created.emit(DeleteClipIntent(selected_clip_id))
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
