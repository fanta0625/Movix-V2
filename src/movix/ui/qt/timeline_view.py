from __future__ import annotations

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QMouseEvent, QPainter
    from PySide6.QtWidgets import QGraphicsView, QWidget
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.ui.viewmodel import TimelineViewModel

from .timeline_scene import TimelineScene


class TimelineView(QGraphicsView):
    """Read-only QGraphicsView for TimelineViewModel."""

    def __init__(
        self,
        view_model: TimelineViewModel | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._timeline_scene = TimelineScene(parent=self)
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

    def mousePressEvent(self, event: QMouseEvent) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._timeline_scene.select_at(
                self.mapToScene(event.position().toPoint())
            )

    def _configure_view(self) -> None:
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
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
