"""Bound horizontal overflow for Source track and audio selection lists."""

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy, QStyle, QWidget


class _SourceControlStrip(QScrollArea):
    """Keep a dynamic list on one row without scrolling the monitor itself."""

    def __init__(self, content: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setWidget(content)
        content.installEventFilter(self)
        self.viewport().installEventFilter(self)
        self.horizontalScrollBar().rangeChanged.connect(self._sync_height)
        self._sync_height()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.minimumHeight())

    def sizeHint(self) -> QSize:
        return QSize(self.widget().sizeHint().width(), self.minimumHeight())

    def _sync_height(self, *_range: int) -> None:
        layout = self.widget().layout()
        if layout is None:
            return
        height = layout.sizeHint().height()
        if self.horizontalScrollBar().maximum() > 0:
            height += self.style().pixelMetric(
                QStyle.PixelMetric.PM_ScrollBarExtent, None, self
            )
        self.setFixedHeight(max(0, height))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self._sync_height()
        return super().eventFilter(watched, event)
