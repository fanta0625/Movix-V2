"""Uniform grid card presentation for the Workspace Media Panel.

The view is a pure presentation consumer: it owns the equal width/equal height
card grid, one reusable card widget per Asset identity, selection/focus
presentation, the hover detail tooltip and the press/threshold drag intent. It
never probes, decodes, mutates a Project or invents a second media/selection
owner.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

try:
    from PySide6.QtCore import (
        QEvent,
        QPoint,
        QRect,
        QSize,
        Qt,
        Signal,
    )
    from PySide6.QtGui import (
        QFont,
        QFontMetrics,
        QImage,
        QIcon,
        QPainter,
        QTextLayout,
        QTextOption,
    )
    from PySide6.QtWidgets import (
        QAbstractScrollArea,
        QBoxLayout,
        QApplication,
        QFrame,
        QHBoxLayout,
        QLabel,
        QSizePolicy,
        QStyle,
        QStyleOption,
        QToolButton,
        QToolTip,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Media Panel."
        ) from error
    raise

from movix.media import RepresentativeThumbnailArtifact

from ._workspace_icons import _WorkspaceIcon, workspace_icon_pixmap


_MIN_CARD_WIDTH = 132
_CARD_SPACING = 8
_VIEW_MARGIN = 8
_CARD_PADDING = 8
_CARD_INNER_SPACING = 6
_THUMBNAIL_MIN_HEIGHT = 40
_THUMBNAIL_MAX_HEIGHT_FACTOR = 2
_THUMBNAIL_ICON_PIXELS = 28
_THUMBNAIL_RADIUS = 3
_DEFAULT_DISPLAY_ASPECT = Fraction(16, 9)
_GRID_THUMBNAIL_ASPECT = Fraction(16, 9)
_NAME_MAX_LINES = 2
_STATUS_ICON_PIXELS = 14
_SCROLL_SINGLE_STEP = 24

_CARD_OBJECT_NAME = "movix-media-asset-card"
_THUMBNAIL_OBJECT_NAME = "movix-media-asset-card-thumbnail"
_NAME_OBJECT_NAME = "movix-media-asset-card-name"
_META_OBJECT_NAME = "movix-media-asset-card-meta"
_STATUS_OBJECT_NAME = "movix-media-asset-card-status"
_STATUS_ROW_OBJECT_NAME = "movix-media-asset-card-status-row"
_STATUS_ICON_OBJECT_NAME = "movix-media-asset-card-status-icon"

_PLACEHOLDER_ICONS = {
    "video": _WorkspaceIcon.MEDIA_VIDEO,
    "audio": _WorkspaceIcon.MEDIA_AUDIO,
    "mixed": _WorkspaceIcon.MEDIA_VIDEO,
    "checking": _WorkspaceIcon.PENDING,
    "offline": _WorkspaceIcon.OFFLINE,
    "missing": _WorkspaceIcon.WARNING,
    "changed": _WorkspaceIcon.WARNING,
    "unbound": _WorkspaceIcon.LINK_BROKEN,
    "binding_mismatch": _WorkspaceIcon.WARNING,
    "decode_failure": _WorkspaceIcon.ERROR,
    "observation_failed": _WorkspaceIcon.ERROR,
    "unsupported": _WorkspaceIcon.QUESTION,
    "check_cancelled": _WorkspaceIcon.WARNING,
    "no_representative_stream": _WorkspaceIcon.QUESTION,
}
_STATUS_ICONS = {
    "checking": _WorkspaceIcon.PENDING,
    "match": _WorkspaceIcon.CHECK,
    "unverified": _WorkspaceIcon.INFO,
    "changed": _WorkspaceIcon.WARNING,
    "missing": _WorkspaceIcon.WARNING,
    "offline": _WorkspaceIcon.OFFLINE,
    "unbound": _WorkspaceIcon.LINK_BROKEN,
    "binding_mismatch": _WorkspaceIcon.WARNING,
    "decode_failure": _WorkspaceIcon.ERROR,
    "observation_failed": _WorkspaceIcon.ERROR,
    "unsupported": _WorkspaceIcon.QUESTION,
    "check_cancelled": _WorkspaceIcon.WARNING,
}
# Status and placeholder glyphs need a semantic color, but the media grid must
# not own a second color truth. The card exposes one ``mediaStatus`` property
# and the QSS owner colors it; this only maps each state to the shared glyph.
_STATUS_COLOR_PROPERTY = "mediaStatus"


@dataclass(frozen=True, slots=True)
class _MediaCardContent:
    """Frozen presentation input for one Media Panel Asset card."""

    asset_id: str
    name: str
    secondary_text: str
    status_token: str
    status_text: str
    placeholder_token: str
    thumbnail_artifact: RepresentativeThumbnailArtifact | None
    display_aspect_ratio: Fraction | None
    accessible_text: str
    tooltip: str
    is_favorite: bool = False


@dataclass(frozen=True, slots=True)
class _GridMetrics:
    """Deterministic equal-size row-major placement for one viewport width."""

    columns: int
    card_width: int
    card_height: int
    content_height: int
    origins: tuple[tuple[int, int], ...]


def _grid_metrics(
    count: int,
    card_height: int,
    available_width: int,
    *,
    min_card_width: int = _MIN_CARD_WIDTH,
    spacing: int = _CARD_SPACING,
    margin: int = _VIEW_MARGIN,
) -> _GridMetrics:
    """Place ``count`` equal cards left-to-right, top-to-bottom.

    Every card shares one width and one height, so the placement is a plain
    row-major grid: reading order equals ``Project.assets`` order and a late
    thumbnail or a status change cannot move any card.
    """

    usable = max(1, available_width - 2 * margin)
    columns = max(1, (usable + spacing) // (min_card_width + spacing))
    card_width = max(1, (usable - spacing * (columns - 1)) // columns)
    resolved_height = max(1, card_height)
    origins: list[tuple[int, int]] = []
    for index in range(count):
        row, column = divmod(index, columns)
        origins.append(
            (
                margin + column * (card_width + spacing),
                margin + row * (resolved_height + spacing),
            )
        )
    if count == 0:
        return _GridMetrics(columns, card_width, resolved_height, 0, ())
    rows = (count + columns - 1) // columns
    content_height = (
        2 * margin
        + rows * resolved_height
        + (rows - 1) * spacing
    )
    return _GridMetrics(
        columns,
        card_width,
        resolved_height,
        content_height,
        tuple(origins),
    )


def _grid_thumbnail_region_height(width: int) -> int:
    """Reserve one uniform 16:9 thumbnail region for every grid card."""

    fitted = Fraction(max(1, width), 1) / _GRID_THUMBNAIL_ASPECT
    return max(1, int(round(fitted)))


def _thumbnail_region_height(width: int, aspect_ratio: Fraction | None) -> int:
    """Reserve a thumbnail region honouring the real display aspect ratio.

    The uniform grid uses :func:`_grid_thumbnail_region_height`; this helper is
    kept for the follow-pointer drag preview, which presents the real shape of
    the dragged Asset and is not one of the grid cards.
    """

    resolved = aspect_ratio if aspect_ratio and aspect_ratio > 0 else _DEFAULT_DISPLAY_ASPECT
    fitted = Fraction(width, 1) / resolved
    height = int(round(fitted))
    maximum = max(_THUMBNAIL_MIN_HEIGHT, width * _THUMBNAIL_MAX_HEIGHT_FACTOR)
    return max(_THUMBNAIL_MIN_HEIGHT, min(height, maximum))


def _elided_lines(
    metrics: QFontMetrics,
    font: QFont,
    text: str,
    width: int,
    max_lines: int,
) -> tuple[str, ...]:
    """Wrap ``text`` into at most ``max_lines`` lines, eliding the overflow."""

    if width <= 0 or not text:
        return ("",)
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    spans: list[tuple[int, int]] = []
    while len(spans) < max_lines:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        spans.append((line.textStart(), line.textLength()))
    layout.endLayout()
    if not spans:
        return ("",)
    rendered: list[str] = []
    for index, (start, length) in enumerate(spans):
        is_last = index == len(spans) - 1
        truncated = start + length < len(text)
        segment = text[start : start + length]
        if is_last and truncated:
            segment = metrics.elidedText(
                text[start:],
                Qt.TextElideMode.ElideRight,
                width,
            )
        rendered.append(segment)
    return tuple(rendered)


def _icon_for_placeholder(widget: QWidget, placeholder: str) -> QIcon:
    kind = _PLACEHOLDER_ICONS.get(placeholder, _WorkspaceIcon.MEDIA_VIDEO)
    color = widget.palette().color(widget.foregroundRole())
    return QIcon(
        workspace_icon_pixmap(
            kind,
            color,
            icon_size=_THUMBNAIL_ICON_PIXELS,
        )
    )


def _status_pixmap(widget: QWidget, status_token: str) -> QPixmap:
    kind = _STATUS_ICONS.get(status_token, _WorkspaceIcon.INFO)
    color = widget.palette().color(widget.foregroundRole())
    return workspace_icon_pixmap(
        kind,
        color,
        icon_size=_STATUS_ICON_PIXELS,
    )


class _ElidedTextLabel(QLabel):
    """Status label that renders one elided line instead of clipping text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = ""
        self.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        )

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        """An eliding label can shrink to nothing without cutting a label."""

        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def setFullText(self, text: str) -> None:  # noqa: N802 - Qt setter naming
        self._full_text = text
        self.setAccessibleName(text)
        self.setToolTip(text)
        super().setText(text)
        self.update()

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        metrics = QFontMetrics(self.font())
        painter.setPen(
            self.palette().color(self.foregroundRole()),
        )
        painter.drawText(
            self.rect(),
            int(self.alignment()),
            metrics.elidedText(
                self._full_text,
                Qt.TextElideMode.ElideRight,
                self.width(),
            ),
        )


class _MediaThumbnailRegion(QWidget):
    """Painted representative thumbnail region with an honest placeholder.

    The artifact is owned by the Media Panel projection; the region only holds
    the reference it is currently showing. It never stores a full-size copy of
    the artifact bytes: the display image is derived straight into the fitted,
    region-sized ``QImage`` cache, which exists only while the region is on the
    display band and is dropped as soon as the card leaves it.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        object_name: str = _THUMBNAIL_OBJECT_NAME,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._artifact: RepresentativeThumbnailArtifact | None = None
        self._placeholder_token = ""
        self._display_active = True
        self._dimmed = False
        self._scaled: tuple[QSize, QImage] | None = None

    def set_content(
        self,
        *,
        artifact: RepresentativeThumbnailArtifact | None,
        placeholder_token: str,
        accessible_text: str,
        tooltip: str,
    ) -> None:
        if artifact is not self._artifact:
            self._artifact = artifact
            self._scaled = None
        self._placeholder_token = placeholder_token
        self.setAccessibleName(accessible_text)
        self.setToolTip(tooltip)
        self.update()

    def set_display_active(self, active: bool) -> None:
        """Keep or drop the derived display image for the current band."""

        if self._display_active == active:
            return
        self._display_active = active
        if not active:
            self._scaled = None

    def set_dimmed(self, dimmed: bool) -> None:
        """Dim vibrant content so the panel chrome keeps the visual lead."""

        if self._dimmed == dimmed:
            return
        self._dimmed = dimmed
        self.update()

    def release_display(self) -> None:
        """Forget the artifact and its derived image when the card is retired."""

        self._artifact = None
        self._scaled = None

    def paintEvent(self, event: object) -> None:
        del event
        option = QStyleOption()
        option.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_Widget,
            option,
            painter,
            self,
        )
        # Keep the one-pixel QSS border clear of the painted content.
        region = self.rect().adjusted(1, 1, -1, -1)
        if self._dimmed:
            painter.setOpacity(0.82)
        if self._artifact is None:
            size = min(
                _THUMBNAIL_ICON_PIXELS,
                max(8, min(region.width(), region.height()) - 4),
            )
            icon = _icon_for_placeholder(self, self._placeholder_token)
            icon.paint(
                painter,
                QRect(
                    region.center().x() - size // 2,
                    region.center().y() - size // 2,
                    size,
                    size,
                ),
            )
            return
        scaled = self._scaled_image(region.size())
        if scaled is None:
            return
        painter.drawImage(
            QRect(
                region.center().x() - scaled.width() // 2,
                region.center().y() - scaled.height() // 2,
                scaled.width(),
                scaled.height(),
            ),
            scaled,
        )

    def _scaled_image(self, size: QSize) -> QImage | None:
        if size.width() <= 0 or size.height() <= 0:
            return None
        if self._scaled is not None and self._scaled[0] == size:
            return self._scaled[1]
        scaled = self._derive_scaled(size)
        if scaled is None:
            return None
        if self._display_active:
            self._scaled = (QSize(size), scaled)
        return scaled

    def _derive_scaled(self, size: QSize) -> QImage | None:
        """Fit the owned artifact bytes without keeping a full-size copy."""

        artifact = self._artifact
        if artifact is None:
            return None
        source = QImage(
            artifact.rgb_bytes,
            artifact.width_pixels,
            artifact.height_pixels,
            artifact.width_pixels * 3,
            QImage.Format.Format_RGB888,
        )
        if source.isNull():
            return None
        scaled = source.scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        return None if scaled.isNull() else scaled


class _MediaAssetCard(QWidget):
    """One reusable Asset card owning only its presentation and press intent."""

    selection_requested = Signal(str, object)
    activation_requested = Signal(str)
    favorite_toggled = Signal(str)
    context_menu_requested = Signal(str, object)
    press_started = Signal(str)
    drag_started = Signal(str)
    drag_moved = Signal(object)
    drag_released = Signal(object)
    drag_cancelled = Signal(str)

    def __init__(self, content: _MediaCardContent, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(_CARD_OBJECT_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._content: _MediaCardContent | None = None
        self._selected = False
        self._view_focused = False
        self._tooltip_suppressed = False
        self.setProperty("mediaSelected", False)
        self.setProperty("mediaViewFocused", False)
        self._adapted_width = -1
        self._compact = False
        self._press_position: QPoint | None = None
        self._pressed = False
        self._dragging = False

        self._thumbnail = _MediaThumbnailRegion(self)
        self._name = QLabel(self)
        self._name.setObjectName(_NAME_OBJECT_NAME)
        self._name.setWordWrap(True)
        self._name.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self._name.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        self._meta = QLabel(self)
        self._meta.setObjectName(_META_OBJECT_NAME)
        self._meta.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        self._status_icon = QLabel(self)
        self._status_icon.setObjectName(_STATUS_ICON_OBJECT_NAME)
        self._status_icon.setFixedSize(_STATUS_ICON_PIXELS, _STATUS_ICON_PIXELS)
        self._status_icon.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )
        self._favorite = QToolButton(self)
        self._favorite.setObjectName("media-card-favorite")
        self._favorite.setCheckable(True)
        self._favorite.setAutoRaise(True)
        self._favorite.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._favorite.setFixedSize(_STATUS_ICON_PIXELS, _STATUS_ICON_PIXELS)
        self._favorite.clicked.connect(self._emit_favorite_toggled)
        self._status = QLabel(self)
        self._status.setObjectName(_STATUS_OBJECT_NAME)
        self._status.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        status_row = QWidget(self)
        status_row.setObjectName(_STATUS_ROW_OBJECT_NAME)
        status_layout = QHBoxLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(4)
        status_layout.addWidget(self._status_icon)
        status_layout.addWidget(self._status, 1)
        status_layout.addWidget(self._favorite)
        self._status_row = status_row

        card_layout = QVBoxLayout(self)
        card_layout.setContentsMargins(
            _CARD_PADDING,
            _CARD_PADDING,
            _CARD_PADDING,
            _CARD_PADDING,
        )
        card_layout.setSpacing(_CARD_INNER_SPACING)
        card_layout.addWidget(self._thumbnail)
        card_layout.addWidget(self._name)
        card_layout.addWidget(self._meta)
        card_layout.addWidget(self._status_row)
        self._card_layout = card_layout

    @property
    def asset_id(self) -> str:
        assert self._content is not None
        return self._content.asset_id

    @property
    def content(self) -> _MediaCardContent | None:
        return self._content

    @property
    def dragging(self) -> bool:
        return self._dragging

    def apply_content(self, content: _MediaCardContent) -> None:
        if self._content is not None and self._content.asset_id != content.asset_id:
            raise ValueError("Media Panel card identity cannot change")
        self._content = content
        self._adapted_width = -1
        self.setAccessibleName(content.accessible_text)
        self._status_icon.setProperty(
            _STATUS_COLOR_PROPERTY,
            content.status_token,
        )
        self._status_icon.style().unpolish(self._status_icon)
        self._status_icon.style().polish(self._status_icon)
        self._status_icon.ensurePolished()
        self._status_icon.setPixmap(
            _status_pixmap(self._status_icon, content.status_token)
        )
        self._thumbnail.set_content(
            artifact=content.thumbnail_artifact,
            placeholder_token=content.placeholder_token,
            accessible_text=content.accessible_text,
            tooltip=content.tooltip,
        )
        self._favorite.blockSignals(True)
        try:
            self._favorite.setChecked(content.is_favorite)
        finally:
            self._favorite.blockSignals(False)
        self._favorite.setText("★" if content.is_favorite else "☆")
        self._favorite.setToolTip(
            self.tr("Remove from favorites")
            if content.is_favorite
            else self.tr("Add to favorites")
        )
        self._favorite.setAccessibleName(
            self.tr("Favorite {name}").format(name=content.name)
        )
        self._apply_tooltip()
        needed = self.preferred_height(max(self.width(), _MIN_CARD_WIDTH))
        if self.height() != needed:
            self.setFixedHeight(needed)

    def set_tooltip_suppressed(self, suppressed: bool) -> None:
        """Hide or restore the hover detail of this card.

        A pointer drag must not leave a native tooltip on screen: it would sit
        next to the follow-pointer card and over the Timeline placement ghost.
        Clearing every visible child tooltip also stops the platform from
        popping a new one while the button stays held.
        """

        if self._tooltip_suppressed == suppressed:
            return
        self._tooltip_suppressed = suppressed
        self._apply_tooltip()

    def _emit_favorite_toggled(self) -> None:
        """Report the favorite intent without touching Project state."""

        content = self._content
        if content is not None:
            self.favorite_toggled.emit(content.asset_id)

    def _apply_tooltip(self) -> None:
        content = self._content
        if content is None:
            return
        text = "" if self._tooltip_suppressed else content.tooltip
        # Every visible sub-region carries the same Asset tooltip, so hovering
        # the thumbnail, name, summary or status row all describe this Asset.
        for widget in (
            self,
            self._name,
            self._meta,
            self._status,
            self._status_icon,
            self._status_row,
        ):
            widget.setToolTip(text)
        self._thumbnail.setToolTip(text)

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        self._adapted_width = -1
        self._thumbnail.setVisible(not compact)
        self._card_layout.setDirection(
            QBoxLayout.Direction.LeftToRight if compact
            else QBoxLayout.Direction.TopToBottom
        )
        self._adapt_to_width(self.width())

    def preferred_height(self, width: int) -> int:
        """Height of this card at ``width``, adapting its own fixed regions."""

        self._adapt_to_width(width)
        return self._card_layout.sizeHint().height()

    def set_selected(self, selected: bool) -> None:
        if self._selected == selected:
            return
        self._selected = selected
        self.setProperty("mediaSelected", selected)
        self._thumbnail.setProperty("mediaSelected", selected)
        self._repolish()

    def set_thumbnail_dimmed(self, dimmed: bool) -> None:
        """Dim this card's content while another Asset owns the selection."""

        self._thumbnail.set_dimmed(dimmed)

    def set_view_focused(self, focused: bool) -> None:
        if self._view_focused == focused:
            return
        self._view_focused = focused
        self.setProperty("mediaViewFocused", focused)
        self._repolish()

    def set_display_active(self, active: bool) -> None:
        """Keep the fitted display image only while the card is on the band."""

        self._thumbnail.set_display_active(active)

    def release_display(self) -> None:
        """Drop the artifact reference and display image for a retired card."""

        self._thumbnail.release_display()

    def abort_drag(self) -> None:
        self._press_position = None
        self._pressed = False
        self._dragging = False

    def _repolish(self) -> None:
        for widget in (self, self._thumbnail):
            style = widget.style()
            style.unpolish(widget)
            style.polish(widget)
        self.update()

    def _adapt_to_width(self, width: int) -> None:
        content = self._content
        if content is None:
            return
        if width == self._adapted_width:
            return
        self._adapted_width = width
        inner = max(1, width - 2 * _CARD_PADDING)
        metrics = QFontMetrics(self._name.font())
        line_height = metrics.lineSpacing()
        if self._compact:
            for label, text in ((self._name, content.name),
                                (self._meta, content.secondary_text),
                                (self._status, content.status_text)):
                label.setText(metrics.elidedText(
                    text, Qt.TextElideMode.ElideRight, max(1, inner // 3 - 30)
                ))
                label.setFixedHeight(line_height + 2)
            self._status_row.setFixedHeight(line_height + 2)
            return
        lines = _elided_lines(
            metrics,
            self._name.font(),
            content.name,
            inner,
            _NAME_MAX_LINES,
        )
        self._name.setText("\n".join(lines))
        # The name region is always two lines tall, so a one-line and a
        # two-line name produce the exact same card height.
        self._name.setFixedHeight(_NAME_MAX_LINES * line_height + 2)
        self._meta.setText(
            metrics.elidedText(
                content.secondary_text,
                Qt.TextElideMode.ElideRight,
                inner,
            )
        )
        self._meta.setFixedHeight(line_height + 2)
        self._status.setText(
            metrics.elidedText(
                content.status_text,
                Qt.TextElideMode.ElideRight,
                max(1, inner - _STATUS_ICON_PIXELS - 4),
            )
        )
        self._status.setFixedHeight(line_height + 2)
        self._status_row.setFixedHeight(
            max(line_height + 2, _STATUS_ICON_PIXELS + 2)
        )
        self._thumbnail.setFixedHeight(_grid_thumbnail_region_height(inner))

    def resizeEvent(self, event: object) -> None:
        self._adapt_to_width(self.width())
        super().resizeEvent(event)

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        width = max(self.width(), _MIN_CARD_WIDTH)
        height = self.height() if self.height() > 0 else _MIN_CARD_WIDTH
        return QSize(max(size.width(), width), max(size.height(), height))

    def mousePressEvent(self, event: object) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.selection_requested.emit(
            self.asset_id, event.modifiers()
        )
        self.press_started.emit(self.asset_id)
        self._press_position = event.position().toPoint()
        self._pressed = True
        self._dragging = False
        event.accept()

    def mouseMoveEvent(self, event: object) -> None:
        if (
            not self._pressed
            or self._press_position is None
            or not (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            super().mouseMoveEvent(event)
            return
        if not self._dragging:
            offset = event.position().toPoint() - self._press_position
            if offset.manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            QToolTip.hideText()
            self.drag_started.emit(self.asset_id)
        self.drag_moved.emit(event.globalPosition())
        event.accept()

    def mouseReleaseEvent(self, event: object) -> None:
        dragging = self._dragging
        self._press_position = None
        self._pressed = False
        self._dragging = False
        if not dragging:
            super().mouseReleaseEvent(event)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            self.drag_cancelled.emit("superseded")
            return
        self.drag_released.emit(event.globalPosition())
        event.accept()

    def mouseDoubleClickEvent(self, event: object) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activation_requested.emit(self.asset_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: object) -> None:
        """Ask the panel for the card menu; it owns the applicable entries."""

        self.context_menu_requested.emit(self.asset_id, event.globalPos())
        event.accept()


class _MediaGridView(QAbstractScrollArea):
    """Scrolling uniform grid of reusable Asset cards.

    The view reports which committed Asset the user pressed, where the pointer
    is and which Asset the pointer activated. Placement, media admission,
    source ranges and A/V pairing stay with the app/Timeline owners; the view
    never mutates the Project.
    """

    selection_intended = Signal(str)
    selection_set_changed = Signal(object)
    asset_activated = Signal(str)
    card_context_menu_requested = Signal(str, object)
    favorite_toggled = Signal(str)
    remove_requested = Signal(str)
    card_pressed = Signal(str)
    drag_started = Signal(str)
    drag_moved = Signal(object)
    drag_released = Signal(object)
    drag_cancelled = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-media-asset-grid")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._cards: dict[str, _MediaAssetCard] = {}
        self._order: tuple[str, ...] = ()
        self._selected_asset_id: str | None = None
        self._selected_asset_ids: tuple[str, ...] = ()
        self._pressed_selection: tuple[str, ...] = ()
        self._selection_anchor_id: str | None = None
        self._placements: dict[str, QRect] = {}
        self._content_height = 0
        self._card_height = 0
        self._columns = 1
        self._compact = False
        self._laid_out_width = -1
        self._recomputing = False
        self._drag_asset_id: str | None = None
        self._hidden = False
        bar = self.verticalScrollBar()
        bar.setSingleStep(_SCROLL_SINGLE_STEP)
        bar.setPageStep(1)
        bar.rangeChanged.connect(self._on_scroll_range_changed)
        self.viewport().installEventFilter(self)

    # -- presentation input ------------------------------------------------

    def set_contents(
        self,
        contents: tuple[_MediaCardContent, ...],
        *,
        selected_asset_id: str | None,
        selected_asset_ids: tuple[str, ...] | None = None,
    ) -> None:
        incoming = {content.asset_id: content for content in contents}
        for asset_id in tuple(self._cards):
            if asset_id not in incoming:
                card = self._cards.pop(asset_id)
                # A visible native tooltip must not outlive the card it
                # describes.
                QToolTip.hideText()
                card.release_display()
                card.hide()
                card.deleteLater()
        for content in contents:
            card = self._cards.get(content.asset_id)
            if card is None:
                card = _MediaAssetCard(content, self.viewport())
                card.selection_requested.connect(self._on_selection_requested)
                card.activation_requested.connect(self.asset_activated.emit)
                card.context_menu_requested.connect(
                    self.card_context_menu_requested.emit
                )
                card.favorite_toggled.connect(self.favorite_toggled.emit)
                card.press_started.connect(self.card_pressed.emit)
                card.drag_started.connect(self._on_card_drag_started)
                card.drag_moved.connect(self._on_card_drag_moved)
                card.drag_released.connect(self._on_card_drag_released)
                card.drag_cancelled.connect(self._on_card_drag_cancelled)
                self._cards[content.asset_id] = card
                # A child widget created under an already-visible parent stays
                # hidden until it is explicitly shown. Without this, the first
                # Asset card became visible only because the empty page handed
                # the list page its first show; every later import created a
                # card that never painted, so the Asset looked missing.
                card.show()
            card.set_compact(self._compact)
            card.apply_content(content)
        self._order = tuple(content.asset_id for content in contents)
        if (
            self._drag_asset_id is not None
            and self._drag_asset_id not in incoming
        ):
            self._cancel_active_drag("asset_removed")
        self._selected_asset_id = (
            selected_asset_id if selected_asset_id in incoming else None
        )
        requested = (
            (selected_asset_id,)
            if selected_asset_ids is None and selected_asset_id is not None
            else tuple(selected_asset_ids or ())
        )
        # A batch action only ever addresses Assets that are still visible: a
        # search, filter or bin-scope change must never leave an invisible
        # Asset selected and silently included in the next organization move.
        self._selected_asset_ids = tuple(
            asset_id
            for asset_id in dict.fromkeys(requested)
            if asset_id in incoming
        )
        if self._selected_asset_id is not None and (
            self._selected_asset_id not in self._selected_asset_ids
        ):
            if self._selected_asset_ids:
                self._selected_asset_id = self._selected_asset_ids[-1]
            else:
                self._selected_asset_id = None
        if self._selection_anchor_id not in incoming:
            self._selection_anchor_id = self._selected_asset_id
        self._sync_selection()
        self._recompute_layout()

    @property
    def selected_asset_id(self) -> str | None:
        return self._selected_asset_id

    @property
    def selected_asset_ids(self) -> tuple[str, ...]:
        """Every visible selected Asset, in click order (stable identity)."""

        return self._selected_asset_ids

    def asset_ids(self) -> tuple[str, ...]:
        return self._order

    def card(self, asset_id: str) -> _MediaAssetCard | None:
        return self._cards.get(asset_id)

    # -- geometry ----------------------------------------------------------

    def _recompute_layout(self, *, anchor: bool = True) -> None:
        if self._recomputing:
            return
        self._recomputing = True
        try:
            self._place_cards(anchor=anchor)
        finally:
            self._recomputing = False

    def _available_width(self) -> int:
        """Column width source, independent of the transient scrollbar.

        Deriving the grid width from the live viewport would feed the
        scrollbar back into the column count: showing the bar narrows the
        viewport, the narrower viewport changes the content height, and the two
        can oscillate forever. Reserving the bar extent keeps one stable width.
        """

        extent = self.verticalScrollBar().sizeHint().width()
        return max(1, self.width() - extent)

    def set_compact(self, compact: bool) -> None:
        """Change presentation while retaining cards, selection and drag owner."""

        self._compact = compact
        for card in self._cards.values():
            card.set_compact(compact)
        self._recompute_layout(anchor=False)

    def _place_cards(self, *, anchor: bool) -> None:
        width = self._available_width()
        anchor_state = (
            self._scroll_anchor()
            if anchor and self._laid_out_width == width
            else None
        )
        card_width = self._card_width_for(width)
        card_height = self._card_height_for(card_width)
        if self._compact:
            row_height = QFontMetrics(self.font()).lineSpacing() + 20
            metrics = _GridMetrics(
                1, width, row_height,
                len(self._order) * (row_height + 4),
                tuple((0, index * (row_height + 4))
                      for index in range(len(self._order))),
            )
        else:
            metrics = _grid_metrics(len(self._order), card_height, width)
        for asset_id in self._order:
            card = self._cards[asset_id]
            if card.height() != metrics.card_height:
                card.setFixedHeight(metrics.card_height)
        self._placements = {
            asset_id: QRect(
                metrics.origins[index][0],
                metrics.origins[index][1],
                metrics.card_width,
                metrics.card_height,
            )
            for index, asset_id in enumerate(self._order)
        }
        self._content_height = metrics.content_height
        self._card_height = metrics.card_height
        self._columns = metrics.columns
        self._laid_out_width = width
        bar = self.verticalScrollBar()
        bar.setPageStep(max(1, self.viewport().height()))
        bar.setRange(0, max(0, self._content_height - self.viewport().height()))
        if anchor_state is not None:
            asset_id, offset = anchor_state
            rect = self._placements.get(asset_id)
            if rect is not None:
                bar.setValue(
                    max(0, min(rect.y() - offset, bar.maximum())),
                )
        self._apply_geometry()

    def _card_width_for(self, width: int) -> int:
        return _grid_metrics(0, 0, width).card_width

    def _card_height_for(self, width: int) -> int:
        """One card height for every Asset at this width.

        Every fixed region (16:9 thumbnail, two-line name, one-line summary
        and one-line status) makes each card's natural height identical; the
        maximum is taken anyway so a late font or style change can never
        produce two different card heights in one grid.
        """

        if not self._cards:
            return 0
        return max(
            card.preferred_height(width) for card in self._cards.values()
        )

    def _apply_geometry(self) -> None:
        scroll = self.verticalScrollBar().value()
        viewport = self.viewport()
        band = self._display_band(scroll, viewport.size())
        for asset_id, rect in self._placements.items():
            card = self._cards.get(asset_id)
            if card is None:
                continue
            card.setGeometry(rect.translated(0, -scroll))
            card.set_display_active(
                not self._hidden and band.intersects(rect)
            )
        viewport.update()

    def _display_band(self, scroll: int, size: QSize) -> QRect:
        """Content-space band that keeps fitted display images in memory.

        One extra viewport of margin keeps short scrolls and resizes from
        releasing and re-deriving the same images repeatedly, while the band
        still grows with the viewport instead of with the Asset count.
        """

        height = max(1, size.height())
        return QRect(
            0,
            scroll - height,
            max(1, size.width()),
            3 * height,
        )

    def _release_display_images(self) -> None:
        for card in self._cards.values():
            card.set_display_active(False)

    def hideEvent(self, event: object) -> None:
        super().hideEvent(event)
        self._hidden = True
        QToolTip.hideText()
        # A hidden view cannot be hovered; restoring the card tooltips here
        # prevents a tab switch during a drag from leaving them suppressed.
        self._restore_tooltips()
        self._release_display_images()

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        self._hidden = False
        self._apply_geometry()

    def _scroll_anchor(self) -> tuple[str, int] | None:
        scroll = self.verticalScrollBar().value()
        for asset_id in self._order:
            rect = self._placements.get(asset_id)
            if rect is not None and rect.bottom() > scroll:
                return asset_id, rect.y() - scroll
        return None

    def _sync_selection(self) -> None:
        focused = self.hasFocus()
        has_selection = self._selected_asset_id is not None
        selected_ids = set(self._selected_asset_ids)
        for asset_id, card in self._cards.items():
            selected = asset_id in selected_ids
            card.set_view_focused(focused)
            card.set_selected(selected)
            card.set_thumbnail_dimmed(has_selection and not selected)

    def _ensure_selected_visible(self) -> None:
        if self._selected_asset_id is None:
            return
        rect = self._placements.get(self._selected_asset_id)
        if rect is None:
            return
        bar = self.verticalScrollBar()
        viewport_height = self.viewport().height()
        if rect.top() < bar.value():
            bar.setValue(rect.top())
        elif rect.bottom() > bar.value() + viewport_height:
            bar.setValue(rect.bottom() - viewport_height)
        self._apply_geometry()

    # -- Qt events ---------------------------------------------------------

    def eventFilter(self, watched: object, event: object) -> bool:
        if (
            watched is self.viewport()
            and event.type() == QEvent.Type.Resize
        ):
            if self._available_width() != self._laid_out_width:
                self._recompute_layout()
            else:
                bar = self.verticalScrollBar()
                bar.setPageStep(max(1, self.viewport().height()))
                bar.setRange(
                    0,
                    max(0, self._content_height - self.viewport().height()),
                )
                self._apply_geometry()
            return False
        return super().eventFilter(watched, event)

    def _on_scroll_range_changed(self, _minimum: int, _maximum: int) -> None:
        if self._available_width() != self._laid_out_width:
            self._recompute_layout()

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if self._available_width() != self._laid_out_width:
            self._recompute_layout()
        else:
            self._apply_geometry()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        del dx, dy
        # A tooltip anchored to the previous scroll position would point at the
        # wrong card once the content moved under the pointer.
        QToolTip.hideText()
        self._apply_geometry()

    def focusInEvent(self, event: object) -> None:
        super().focusInEvent(event)
        self._sync_selection()

    def focusOutEvent(self, event: object) -> None:
        super().focusOutEvent(event)
        self._sync_selection()

    def keyPressEvent(self, event: object) -> None:
        key = event.key()
        if key == int(Qt.Key.Key_Escape) and self._drag_asset_id is not None:
            self._cancel_active_drag("escape")
            event.accept()
            return
        if key in (
            int(Qt.Key.Key_Delete),
            int(Qt.Key.Key_Backspace),
        ):
            # Media focus must never fall through to Timeline Clip deletion.
            # The key only requests the same Media Asset removal entry (never
            # in the middle of a pointer drag), which still runs the reference
            # check and single Project transaction.
            if (
                self._drag_asset_id is None
                and self._selected_asset_id is not None
            ):
                self.remove_requested.emit(self._selected_asset_id)
            event.accept()
            return
        if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
            if self._selected_asset_id is not None:
                self.asset_activated.emit(self._selected_asset_id)
            event.accept()
            return
        if not self._order:
            super().keyPressEvent(event)
            return
        index = self._selected_index()
        columns = max(1, self._columns)
        last = len(self._order) - 1
        if key == int(Qt.Key.Key_Right):
            # Stay inside the current row instead of wrapping to the next one.
            if index < last and index % columns != columns - 1:
                index += 1
        elif key == int(Qt.Key.Key_Left):
            if index % columns != 0:
                index -= 1
        elif key == int(Qt.Key.Key_Down):
            index = min(last, index + columns)
        elif key == int(Qt.Key.Key_Up):
            index = max(0, index - columns)
        elif key == int(Qt.Key.Key_Home):
            index = 0
        elif key == int(Qt.Key.Key_End):
            index = last
        elif key == int(Qt.Key.Key_PageDown):
            index = min(last, index + self._page_step())
        elif key == int(Qt.Key.Key_PageUp):
            index = max(0, index - self._page_step())
        else:
            super().keyPressEvent(event)
            return
        self._selected_asset_id = self._order[index]
        self._selected_asset_ids = (self._selected_asset_id,)
        self._selection_anchor_id = self._selected_asset_id
        self._sync_selection()
        self._ensure_selected_visible()
        self.selection_intended.emit(self._selected_asset_id)
        self.selection_set_changed.emit(self._selected_asset_ids)
        event.accept()

    def _selected_index(self) -> int:
        if self._selected_asset_id in self._order:
            return self._order.index(self._selected_asset_id)
        return 0

    def _page_step(self) -> int:
        """One visible screen of cards, in rows times columns."""

        height = max(1, self.viewport().height())
        card_height = max(1, self._card_height)
        rows = max(1, height // card_height)
        return max(1, rows * max(1, self._columns))

    def card_at(self, position: QPoint) -> _MediaAssetCard | None:
        child = self.viewport().childAt(position)
        while child is not None and child is not self.viewport():
            if isinstance(child, _MediaAssetCard):
                return child
            child = child.parentWidget()
        return None

    # -- card intent relay -------------------------------------------------

    def _on_selection_requested(self, asset_id: str, modifiers: object) -> None:
        if asset_id not in self._cards:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        flags = int(getattr(modifiers, "value", modifiers) or 0)
        self._pressed_selection = (
            self._selected_asset_ids
            if not flags and asset_id in self._selected_asset_ids else ()
        )
        self._apply_card_selection(asset_id, modifiers)
        self._sync_selection()
        self.selection_intended.emit(asset_id)
        self.selection_set_changed.emit(self._selected_asset_ids)

    def _apply_card_selection(self, asset_id: str, modifiers: object) -> None:
        """Resolve one card press into the ordered selection set.

        A plain click replaces the selection, ``Ctrl`` toggles the pressed Asset
        and ``Shift`` extends from the previous anchor inside the current
        visible order. The pressed Asset is always the primary identity used by
        single-Asset entries such as audition and metadata editing.
        """

        flags = getattr(modifiers, "value", modifiers)
        values = int(flags or 0)
        shift = values & Qt.KeyboardModifier.ShiftModifier.value
        control = values & Qt.KeyboardModifier.ControlModifier.value
        current = list(self._selected_asset_ids)
        if shift and self._selection_anchor_id in self._order:
            anchor_index = self._order.index(self._selection_anchor_id)
            target_index = self._order.index(asset_id)
            start, end = sorted((anchor_index, target_index))
            extended = list(self._order[start : end + 1])
            if control:
                merged = list(current)
                for value in extended:
                    if value not in merged:
                        merged.append(value)
                current = merged
            else:
                current = extended
        elif control:
            if asset_id in current:
                current = [value for value in current if value != asset_id]
            else:
                current.append(asset_id)
            self._selection_anchor_id = asset_id
        else:
            current = [asset_id]
            self._selection_anchor_id = asset_id
        if asset_id in current:
            self._selected_asset_id = asset_id
        elif current:
            self._selected_asset_id = current[-1]
        else:
            self._selected_asset_id = None
            self._selection_anchor_id = None
        self._selected_asset_ids = tuple(current)

    def _on_card_drag_started(self, asset_id: str) -> None:
        if asset_id not in self._cards:
            return
        self._drag_asset_id = asset_id
        if len(self._pressed_selection) > 1:
            self._selected_asset_ids = tuple(
                value for value in self._pressed_selection
                if value in self._cards
            )
            self._selected_asset_id = asset_id
            self._sync_selection()
            self.selection_set_changed.emit(self._selected_asset_ids)
        for card in self._cards.values():
            card.set_tooltip_suppressed(True)
        QToolTip.hideText()
        self.drag_started.emit(asset_id)

    def _on_card_drag_moved(self, position: object) -> None:
        if self._drag_asset_id is None:
            return
        self.drag_moved.emit(position)

    def _on_card_drag_released(self, position: object) -> None:
        if self._drag_asset_id is None:
            return
        self._drag_asset_id = None
        self._restore_tooltips()
        self.drag_released.emit(position)

    def _on_card_drag_cancelled(self, reason: str) -> None:
        if self._drag_asset_id is None:
            return
        self._drag_asset_id = None
        self._restore_tooltips()
        self.drag_cancelled.emit(reason)

    def _cancel_active_drag(self, reason: str) -> None:
        card = self._cards.get(self._drag_asset_id or "")
        if card is not None:
            card.abort_drag()
        self._drag_asset_id = None
        self._restore_tooltips()
        self.drag_cancelled.emit(reason)

    def _restore_tooltips(self) -> None:
        for card in self._cards.values():
            card.set_tooltip_suppressed(False)


__all__: list[str] = []
