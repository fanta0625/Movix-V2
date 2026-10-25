"""Floating follow-pointer preview card for one Media Panel drag.

There is at most one preview per Workspace: a single hidden top-level window
that is shown while a Media Panel Asset drag is armed and released the moment
that drag ends. It must be a separate native top-level window on purpose: the
Timeline renderer is an embedded ``QQuickView`` native child window, and a
plain Qt child overlay would always paint below it. The window is
input-transparent and never accepts focus, so it cannot capture the held
pointer, change the implicit mouse grab or deactivate the Workspace (which
would cancel the drag).

The preview only presents a frozen snapshot of the existing Media Panel card
content: the representative thumbnail artifact, its real display aspect ratio
and the elided Asset name. It never probes, decodes, scales per move, mutates a
Project or becomes a second media/selection owner. The placement ghost stays
with the Timeline; this card only answers "what am I dragging".
"""

from __future__ import annotations

try:
    from PySide6.QtCore import QPoint, QSize, Qt
    from PySide6.QtGui import QFontMetrics, QGuiApplication
    from PySide6.QtWidgets import (
        QLabel,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Media Panel."
        ) from error
    raise

from ._media_panel_grid import (
    _MediaCardContent,
    _MediaThumbnailRegion,
    _elided_lines,
    _thumbnail_region_height,
)


_PREVIEW_OBJECT_NAME = "movix-media-drag-preview"
_PREVIEW_THUMBNAIL_OBJECT_NAME = "movix-media-drag-preview-thumbnail"
_PREVIEW_NAME_OBJECT_NAME = "movix-media-drag-preview-name"
_PREVIEW_WIDTH = 176
_PREVIEW_PADDING = 6
_PREVIEW_SPACING = 4
_PREVIEW_NAME_MAX_LINES = 2
_PREVIEW_CURSOR_OFFSET = 16
_PREVIEW_OPACITY = 0.92


class _MediaDragPreview(QWidget):
    """One reusable, input-transparent follow-pointer Asset preview window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            # ``ToolTip`` is a top-level popup that the platform never
            # activates, so showing the card cannot deactivate the Workspace
            # and cancel the held drag. ``Tool``/``Window`` popups still steal
            # activation on some platforms even with the no-focus hint, which
            # is exactly the ``WindowDeactivate`` this overlay must avoid.
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setObjectName(_PREVIEW_OBJECT_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowOpacity(_PREVIEW_OPACITY)

        self._thumbnail = _MediaThumbnailRegion(
            self,
            object_name=_PREVIEW_THUMBNAIL_OBJECT_NAME,
        )
        self._name = QLabel(self)
        self._name.setObjectName(_PREVIEW_NAME_OBJECT_NAME)
        self._name.setWordWrap(False)
        self._name.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            _PREVIEW_PADDING,
            _PREVIEW_PADDING,
            _PREVIEW_PADDING,
            _PREVIEW_PADDING,
        )
        layout.setSpacing(_PREVIEW_SPACING)
        layout.addWidget(self._thumbnail)
        layout.addWidget(self._name)
        self._content: _MediaCardContent | None = None
        self._library_label: str | None = None
        self.setFixedWidth(_PREVIEW_WIDTH)
        self.hide()

    @property
    def content(self) -> _MediaCardContent | None:
        """The frozen Asset snapshot currently shown, if any."""

        return self._content

    @property
    def asset_id(self) -> str | None:
        return None if self._content is None else self._content.asset_id

    @property
    def name_text(self) -> str:
        """The elided name exactly as rendered on the floating card."""

        return self._name.text()

    def begin(self, content: _MediaCardContent, position: object) -> None:
        """Freeze one Asset snapshot and show the card at ``position``."""

        self._content = content
        self._library_label = None
        self._thumbnail.show()
        self._thumbnail.set_content(
            artifact=content.thumbnail_artifact,
            placeholder_token=content.placeholder_token,
            accessible_text=content.accessible_text,
            tooltip=content.tooltip,
        )
        self._thumbnail.set_display_active(True)
        self._adapt(content)
        self._show_at(position)

    def show_at(self, position: object) -> None:
        """Restore the frozen card outside the Timeline editing canvas.

        Hiding here only toggles visibility; the frozen Asset snapshot and its
        thumbnail reference are kept so re-entering the outside region never
        re-reads the panel or swaps material.
        """

        if self._content is None and self._library_label is None:
            return
        self._show_at(position)

    def begin_library(self, label: str, position: object) -> None:
        """Reuse the Workspace drag window for a library tool, without an Asset."""
        self.release()
        self._library_label = label
        self._thumbnail.hide()
        self._name.setText(label)
        height = self._name.fontMetrics().lineSpacing() + 2
        self._name.setFixedHeight(height)
        self.setFixedSize(_PREVIEW_WIDTH, height + 2 * _PREVIEW_PADDING)
        self._show_at(position)

    def hide_preview(self) -> None:
        """Hide the card while a placement preview owns the pointer."""

        if self.isVisible():
            self.hide()

    def _show_at(self, position: object) -> None:
        self.move_to(position)
        if not self.isVisible():
            self.show()
            self.raise_()

    def move_to(self, position: object) -> None:
        """Follow the pointer with a small offset, clamped to the screen.

        The default offset is down-right of the pointer; near a screen edge the
        card flips to the opposite side so it never covers the pointer or the
        exact drop point.
        """

        if isinstance(position, QPoint):
            point = position
        elif hasattr(position, "toPoint"):
            point = position.toPoint()
        else:
            point = QPoint(position)
        x = point.x() + _PREVIEW_CURSOR_OFFSET
        y = point.y() + _PREVIEW_CURSOR_OFFSET
        screen = QGuiApplication.screenAt(point)
        if screen is not None:
            available = screen.availableGeometry()
            if x + self.width() - 1 > available.right():
                x = point.x() - _PREVIEW_CURSOR_OFFSET - self.width()
            if y + self.height() - 1 > available.bottom():
                y = point.y() - _PREVIEW_CURSOR_OFFSET - self.height()
            x = min(
                max(available.left(), x),
                max(available.left(), available.right() - self.width() + 1),
            )
            y = min(
                max(available.top(), y),
                max(available.top(), available.bottom() - self.height() + 1),
            )
        self.move(x, y)

    def release(self) -> None:
        """Hide the card and drop the frozen artifact and its display image."""

        if (self._content is None and self._library_label is None
                and not self.isVisible()):
            return
        self.hide()
        self._thumbnail.release_display()
        self._thumbnail.set_content(
            artifact=None,
            placeholder_token="",
            accessible_text="",
            tooltip="",
        )
        self._name.clear()
        self._content = None
        self._library_label = None

    def _adapt(self, content: _MediaCardContent) -> None:
        """Size the card from the real display aspect ratio and name length."""

        inner = _PREVIEW_WIDTH - 2 * _PREVIEW_PADDING
        metrics = QFontMetrics(self._name.font())
        line_height = metrics.lineSpacing()
        lines = _elided_lines(
            metrics,
            self._name.font(),
            content.name,
            inner,
            _PREVIEW_NAME_MAX_LINES,
        )
        self._name.setText("\n".join(lines))
        self._name.setFixedHeight(max(1, len(lines)) * line_height + 2)
        thumbnail_height = _thumbnail_region_height(
            inner,
            content.display_aspect_ratio,
        )
        self._thumbnail.setFixedHeight(thumbnail_height)
        self._thumbnail.setMinimumWidth(inner)
        self.setFixedSize(
            QSize(
                _PREVIEW_WIDTH,
                _PREVIEW_PADDING * 2
                + thumbnail_height
                + _PREVIEW_SPACING
                + self._name.height(),
            )
        )


__all__: list[str] = []
