"""Private linear tool icons shared by the Workspace tool buttons.

This module is the single drawing owner for Movix workspace tool, transport and
track-control icons. Every glyph is a flat, linear, 18-logical-pixel mark drawn
on one shared stroke weight and baseline so the Timeline toolbar, Timeline track
headers, Media Panel, Source Monitor and Program Monitor keep the same visual
language. The QML track header consumes these glyphs through the private
`movix-timeline-icon` image provider instead of drawing its own. It only
projects an existing button or track state; it owns no command, media or Project
state and does not replace any status or window-chrome icon.
"""

from __future__ import annotations

from enum import Enum

try:
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QIcon,
        QPainter,
        QPalette,
        QPen,
        QPixmap,
        QPolygonF,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise


_ICON_SIZE = 18
_ICON_RASTER_SCALE = 4
_ICON_STROKE_WIDTH = 1.7

# One glyph raster is a pure function of (kind, colour, logical size), so the
# same raster is reused for every button, menu entry and header cell asking
# for it. Without this memo a transport button rebuilt its icon - three
# pixmaps, three painters - on every accepted Preview state, which made a
# play/pause refresh one of the most expensive single GUI calls during
# playback. The cache is bounded by the glyph set times the palette colours
# actually in use.
_ICON_RASTER_CACHE: dict[tuple[_WorkspaceIcon, int, int], QPixmap] = {}
_ICON_RASTER_CACHE_LIMIT = 256


class _WorkspaceIcon(Enum):
    UNDO = "undo"
    REDO = "redo"
    ZOOM_OUT = "zoom_out"
    ZOOM_IN = "zoom_in"
    FIT_SEQUENCE = "fit_sequence"
    FIT_SELECTION = "fit_selection"
    SNAP = "snap"
    BLADE = "blade"
    SPLIT = "split"
    COPY = "copy"
    PASTE = "paste"
    DUPLICATE = "duplicate"
    IMPORT = "import"
    RELINK = "relink"
    REPLACE = "replace"
    TRANSITION = "transition"
    RESELECT = "reselect"
    REMOVE = "remove"
    PLAY = "play"
    PAUSE = "pause"
    STOP = "stop"
    PREV_FRAME = "prev_frame"
    NEXT_FRAME = "next_frame"
    MARK_IN = "mark_in"
    MARK_OUT = "mark_out"
    CLEAR_IN = "clear_in"
    CLEAR_OUT = "clear_out"
    RETRY = "retry"
    MUTE = "mute"
    SOLO = "solo"
    MAGNET = "magnet"
    SYNC_LOCK = "sync_lock"
    LOCK = "lock"
    UNLOCK = "unlock"
    TRACK_MENU = "track_menu"
    CHECK = "check"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    QUESTION = "question"
    PENDING = "pending"
    OFFLINE = "offline"
    LINK_BROKEN = "link_broken"
    MEDIA_VIDEO = "media_video"
    MEDIA_AUDIO = "media_audio"
    MEDIA_LIBRARY = "media_library"
    MONITOR_SOURCE = "monitor_source"
    MONITOR_PROGRAM = "monitor_program"
    TEXT = "text"
    CAPTIONS = "captions"
    EFFECTS = "effects"
    COLOR = "color"
    ASSISTANT = "assistant"
    SETTINGS = "settings"
    VIEW_LIST = "view_list"
    BIN = "bin"
    BIN_ADD = "bin_add"
    RENAME = "rename"
    BIN_MOVE = "bin_move"
    PROXY = "proxy"
    WINDOW_MINIMIZE = "window_minimize"
    WINDOW_MAXIMIZE = "window_maximize"
    WINDOW_RESTORE = "window_restore"
    WINDOW_CLOSE = "window_close"


def workspace_icon(
    kind: _WorkspaceIcon,
    palette: QPalette,
    *,
    icon_size: int = _ICON_SIZE,
) -> QIcon:
    """Return one linear icon for normal, disabled and checked/active state."""

    if not isinstance(kind, _WorkspaceIcon):
        raise TypeError("kind must be a _WorkspaceIcon")
    if not isinstance(palette, QPalette):
        raise TypeError("palette must be a QPalette")
    if icon_size <= 0:
        raise ValueError("icon_size must be positive")

    icon = QIcon()
    normal = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)
    disabled = palette.color(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.ButtonText,
    )
    active = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.Accent)
    icon.addPixmap(_raster(kind, normal, icon_size), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(_raster(kind, disabled, icon_size), QIcon.Mode.Disabled)
    icon.addPixmap(_raster(kind, active, icon_size), QIcon.Mode.Normal, QIcon.State.On)
    return icon


def workspace_icon_pixmap(
    kind: _WorkspaceIcon,
    color: QColor,
    *,
    icon_size: int = _ICON_SIZE,
) -> QPixmap:
    """Return one glyph rasterized in an explicit semantic color."""

    if not isinstance(kind, _WorkspaceIcon):
        raise TypeError("kind must be a _WorkspaceIcon")
    if not isinstance(color, QColor):
        raise TypeError("color must be a QColor")
    if icon_size <= 0:
        raise ValueError("icon_size must be positive")
    return _raster(kind, color, icon_size)


def _raster(kind: _WorkspaceIcon, color: QColor, icon_size: int) -> QPixmap:
    """Return the shared raster of one glyph, colour and logical size.

    Callers treat the result as immutable: the pixmap is shared, so it may be
    copied into an icon, a label or an image but never painted over.
    """

    cache_key = (kind, int(color.rgba()), icon_size)
    cached = _ICON_RASTER_CACHE.get(cache_key)
    if cached is not None:
        return cached
    raster_size = icon_size * _ICON_RASTER_SCALE
    pixmap = QPixmap(raster_size, raster_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    grid_scale = raster_size / float(_ICON_SIZE)
    painter.scale(grid_scale, grid_scale)
    pen = QPen(color)
    pen.setWidthF(_ICON_STROKE_WIDTH)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _draw(painter, kind)
    painter.end()
    pixmap.setDevicePixelRatio(_ICON_RASTER_SCALE)
    while len(_ICON_RASTER_CACHE) >= _ICON_RASTER_CACHE_LIMIT:
        _ICON_RASTER_CACHE.pop(next(iter(_ICON_RASTER_CACHE)))
    _ICON_RASTER_CACHE[cache_key] = pixmap
    return pixmap


def _draw(painter: QPainter, kind: _WorkspaceIcon) -> None:
    if kind in {_WorkspaceIcon.COPY, _WorkspaceIcon.DUPLICATE}:
        painter.drawRoundedRect(QRectF(2.5, 2, 9, 10), 1, 1)
        painter.drawRoundedRect(QRectF(6.5, 6, 9, 10), 1, 1)
        if kind is _WorkspaceIcon.DUPLICATE:
            painter.drawLine(QPointF(8.5, 11.0), QPointF(13.5, 11.0))
            painter.drawLine(QPointF(11.0, 8.5), QPointF(11.0, 13.5))
            painter.drawLine(QPointF(8.5, 8.0), QPointF(13.5, 8.0))
        return
    if kind is _WorkspaceIcon.PASTE:
        painter.drawRoundedRect(QRectF(3, 4, 12, 12), 1, 1)
        painter.drawRoundedRect(QRectF(6, 2, 6, 4), 1, 1)
        painter.drawLine(QPointF(6, 10), QPointF(12, 10))
        painter.drawLine(QPointF(6, 13), QPointF(11, 13))
        return
    if kind is _WorkspaceIcon.TEXT:
        painter.drawLine(QPointF(3, 3), QPointF(15, 3))
        painter.drawLine(QPointF(9, 3), QPointF(9, 15))
        painter.drawLine(QPointF(6, 15), QPointF(12, 15))
        return
    if kind is _WorkspaceIcon.CAPTIONS:
        painter.drawRoundedRect(QRectF(2, 3, 14, 12), 2, 2)
        painter.drawLine(QPointF(5, 8), QPointF(13, 8))
        painter.drawLine(QPointF(5, 11), QPointF(10, 11))
        return
    if kind is _WorkspaceIcon.EFFECTS:
        painter.drawPolygon(QPolygonF([
            QPointF(9, 2), QPointF(11, 7), QPointF(16, 9),
            QPointF(11, 11), QPointF(9, 16), QPointF(7, 11),
            QPointF(2, 9), QPointF(7, 7),
        ]))
        return
    if kind is _WorkspaceIcon.VIEW_LIST:
        for y in (4.4, 9.0, 13.6):
            painter.drawLine(QPointF(2.8, y), QPointF(15.2, y))
        return

    if kind in {_WorkspaceIcon.BIN, _WorkspaceIcon.BIN_ADD}:
        # One folder; the add variant carries a plus in its lower right.
        painter.drawLine(QPointF(2.6, 5.0), QPointF(6.6, 5.0))
        painter.drawLine(QPointF(6.6, 5.0), QPointF(8.0, 7.0))
        painter.drawLine(QPointF(8.0, 7.0), QPointF(15.4, 7.0))
        painter.drawLine(QPointF(15.4, 7.0), QPointF(15.4, 13.6))
        painter.drawLine(QPointF(15.4, 13.6), QPointF(2.6, 13.6))
        painter.drawLine(QPointF(2.6, 13.6), QPointF(2.6, 5.0))
        if kind is _WorkspaceIcon.BIN_ADD:
            painter.drawLine(QPointF(9.0, 8.8), QPointF(9.0, 12.4))
            painter.drawLine(QPointF(7.2, 10.6), QPointF(10.8, 10.6))
        return

    if kind is _WorkspaceIcon.RENAME:
        painter.drawLine(QPointF(3.0, 15.0), QPointF(4.0, 11.6))
        painter.drawLine(QPointF(4.0, 11.6), QPointF(12.2, 3.4))
        painter.drawLine(QPointF(12.2, 3.4), QPointF(14.6, 5.8))
        painter.drawLine(QPointF(14.6, 5.8), QPointF(6.4, 14.0))
        painter.drawLine(QPointF(6.4, 14.0), QPointF(3.0, 15.0))
        return

    if kind is _WorkspaceIcon.BIN_MOVE:
        painter.drawLine(QPointF(2.6, 5.2), QPointF(6.4, 5.2))
        painter.drawLine(QPointF(6.4, 5.2), QPointF(7.8, 7.0))
        painter.drawLine(QPointF(7.8, 7.0), QPointF(15.4, 7.0))
        painter.drawLine(QPointF(15.4, 7.0), QPointF(15.4, 13.6))
        painter.drawLine(QPointF(15.4, 13.6), QPointF(2.6, 13.6))
        painter.drawLine(QPointF(2.6, 13.6), QPointF(2.6, 5.2))
        painter.drawLine(QPointF(5.2, 10.3), QPointF(11.4, 10.3))
        painter.drawLine(QPointF(9.4, 8.3), QPointF(11.4, 10.3))
        painter.drawLine(QPointF(9.4, 12.3), QPointF(11.4, 10.3))
        return

    if kind is _WorkspaceIcon.PROXY:
        # A speedometer: fast-enough decoding instead of a second media state.
        painter.drawArc(QRectF(2.4, 4.6, 13.2, 11.0), 0, 180 * 16)
        painter.drawLine(QPointF(9.0, 10.0), QPointF(12.6, 6.6))
        painter.drawPoint(QPointF(9.0, 9.9))
        return

    if kind is _WorkspaceIcon.WINDOW_MINIMIZE:
        painter.drawLine(QPointF(4.5, 12.0), QPointF(13.5, 12.0))
        return

    if kind is _WorkspaceIcon.WINDOW_MAXIMIZE:
        painter.drawRect(QRectF(4.5, 4.5, 9.0, 9.0))
        return

    if kind is _WorkspaceIcon.WINDOW_RESTORE:
        # Two offset frames: the window behind and the restored one in front.
        painter.drawRect(QRectF(3.5, 6.5, 7.5, 7.5))
        painter.drawLine(QPointF(6.0, 6.5), QPointF(6.0, 4.0))
        painter.drawLine(QPointF(6.0, 4.0), QPointF(14.0, 4.0))
        painter.drawLine(QPointF(14.0, 4.0), QPointF(14.0, 12.0))
        painter.drawLine(QPointF(14.0, 12.0), QPointF(11.0, 12.0))
        return

    if kind is _WorkspaceIcon.WINDOW_CLOSE:
        painter.drawLine(QPointF(4.4, 4.4), QPointF(13.6, 13.6))
        painter.drawLine(QPointF(13.6, 4.4), QPointF(4.4, 13.6))
        return

    if kind is _WorkspaceIcon.SETTINGS:
        # A six-lug gear: the lugs stop at the ring and stay short, so the
        # glyph reads as a gear at 18 logical pixels instead of a sunburst.
        import math

        painter.drawEllipse(QRectF(3.9, 3.9, 10.2, 10.2))
        for step in range(6):
            angle = math.radians(-90.0 + step * 60.0)
            inner = QPointF(
                9.0 + 5.1 * math.cos(angle), 9.0 + 5.1 * math.sin(angle)
            )
            outer = QPointF(
                9.0 + 7.0 * math.cos(angle), 9.0 + 7.0 * math.sin(angle)
            )
            painter.drawLine(inner, outer)
        return

    if kind is _WorkspaceIcon.COLOR:
        # One disc with three separated ticks: the gap between the rim and the
        # ticks is what makes it read as a wheel instead of a target.
        painter.drawEllipse(QRectF(2.0, 2.0, 14.0, 14.0))
        painter.drawLine(QPointF(9.0, 2.0), QPointF(9.0, 4.8))
        painter.drawLine(QPointF(15.1, 11.7), QPointF(12.7, 10.3))
        painter.drawLine(QPointF(2.9, 11.7), QPointF(5.3, 10.3))
        return
    # The shared geometry always fills the 2..16 band of the 18px grid, which
    # keeps one optical centre, one left/right padding and one baseline.
    if kind in {_WorkspaceIcon.UNDO, _WorkspaceIcon.REDO}:
        # One U-turn: the arrow leaves the turn and the head sits on the open
        # end, so the direction reads before the curve does.
        is_redo = kind is _WorkspaceIcon.REDO
        if is_redo:
            painter.save()
            painter.translate(18.0, 0.0)
            painter.scale(-1.0, 1.0)
        # A left-pointing head on a curve that opens to the right: back is
        # read from the head, not from the tail.
        painter.drawArc(QRectF(3.8, 5.4, 10.4, 9.0), 0, 180 * 16)
        painter.save()
        painter.setBrush(painter.pen().color())
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(2.6, 9.9),
                    QPointF(6.0, 8.2),
                    QPointF(6.0, 11.6),
                ]
            )
        )
        painter.restore()
        if is_redo:
            painter.restore()
        return

    if kind in {_WorkspaceIcon.ZOOM_OUT, _WorkspaceIcon.ZOOM_IN}:
        painter.drawEllipse(QRectF(2.0, 2.0, 9.0, 9.0))
        painter.drawLine(QPointF(10.0, 10.0), QPointF(15.5, 15.5))
        painter.drawLine(QPointF(4.5, 6.5), QPointF(8.5, 6.5))
        if kind is _WorkspaceIcon.ZOOM_IN:
            painter.drawLine(QPointF(6.5, 4.5), QPointF(6.5, 8.5))
        return

    if kind is _WorkspaceIcon.FIT_SEQUENCE:
        _draw_frame_corners(painter)
        painter.drawLine(QPointF(4.0, 9.0), QPointF(14.0, 9.0))
        for x in (6.0, 9.0, 12.0):
            painter.drawLine(QPointF(x, 7.5), QPointF(x, 10.5))
        return

    if kind is _WorkspaceIcon.FIT_SELECTION:
        _draw_frame_corners(painter)
        painter.drawRect(QRectF(5.0, 5.0, 8.0, 8.0))
        return

    if kind is _WorkspaceIcon.SNAP:
        # Two edges meeting one guide line: snapping is alignment, so it must
        # not look like the magnet that turns magnetism on and off.
        painter.drawLine(QPointF(9.0, 2.5), QPointF(9.0, 15.5))
        painter.drawLine(QPointF(2.5, 5.0), QPointF(7.0, 5.0))
        painter.drawLine(QPointF(11.0, 11.0), QPointF(15.5, 11.0))
        painter.drawLine(QPointF(6.0, 3.2), QPointF(7.2, 5.0))
        painter.drawLine(QPointF(6.0, 6.8), QPointF(7.2, 5.0))
        painter.drawLine(QPointF(12.0, 9.2), QPointF(10.8, 11.0))
        painter.drawLine(QPointF(12.0, 12.8), QPointF(10.8, 11.0))
        return

    if kind is _WorkspaceIcon.BLADE:
        painter.drawLine(QPointF(8.2, 2.0), QPointF(8.2, 16.0))
        painter.drawLine(QPointF(4.2, 4.5), QPointF(8.2, 4.5))
        painter.drawLine(QPointF(4.2, 13.5), QPointF(8.2, 13.5))
        painter.drawLine(QPointF(11.2, 4.5), QPointF(13.7, 7.0))
        painter.drawLine(QPointF(11.2, 13.5), QPointF(13.7, 11.0))
        return

    if kind is _WorkspaceIcon.SPLIT:
        # One-shot Split: two card halves divided by the playhead line, which
        # keeps it readable next to the Blade (razor) mode glyph.
        painter.drawRoundedRect(QRectF(2.0, 4.0, 5.5, 10.0), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(10.5, 4.0, 5.5, 10.0), 1.5, 1.5)
        painter.drawLine(QPointF(9.0, 2.0), QPointF(9.0, 16.0))
        return

    if kind is _WorkspaceIcon.IMPORT:
        painter.drawLine(QPointF(9.0, 2.8), QPointF(9.0, 12.0))
        painter.drawLine(QPointF(5.0, 8.2), QPointF(9.0, 12.0))
        painter.drawLine(QPointF(13.0, 8.2), QPointF(9.0, 12.0))
        painter.drawLine(QPointF(2.8, 15.2), QPointF(15.2, 15.2))
        return

    if kind is _WorkspaceIcon.RELINK:
        painter.drawRoundedRect(QRectF(2.2, 5.6, 7.2, 6.8), 3.0, 3.0)
        painter.drawRoundedRect(QRectF(8.6, 5.6, 7.2, 6.8), 3.0, 3.0)
        return

    if kind is _WorkspaceIcon.REPLACE:
        painter.drawLine(QPointF(2.8, 5.8), QPointF(15.2, 5.8))
        painter.drawLine(QPointF(11.8, 3.0), QPointF(15.2, 5.8))
        painter.drawLine(QPointF(11.8, 8.6), QPointF(15.2, 5.8))
        painter.drawLine(QPointF(15.2, 12.2), QPointF(2.8, 12.2))
        painter.drawLine(QPointF(6.2, 9.4), QPointF(2.8, 12.2))
        painter.drawLine(QPointF(6.2, 15.0), QPointF(2.8, 12.2))
        return

    if kind is _WorkspaceIcon.TRANSITION:
        # Two clips either side of one seam: the library entry is a join, not
        # a replacement of content.
        painter.drawRoundedRect(QRectF(2.5, 4.0, 6.0, 10.0), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(9.5, 4.0, 6.0, 10.0), 1.5, 1.5)
        painter.drawLine(QPointF(9.0, 2.5), QPointF(9.0, 15.5))
        return

    if kind is _WorkspaceIcon.RESELECT:
        # Two stacked choices with one swap arrow between them: re-binding a
        # stream is choosing another source, not editing a list.
        painter.drawRoundedRect(QRectF(2.5, 3.0, 8.0, 4.5), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(7.5, 10.5, 8.0, 4.5), 1.2, 1.2)
        painter.drawLine(QPointF(10.5, 6.0), QPointF(12.5, 8.0))
        painter.drawLine(QPointF(12.5, 8.0), QPointF(10.5, 10.0))
        return

    if kind is _WorkspaceIcon.REMOVE:
        painter.drawLine(QPointF(2.6, 4.6), QPointF(15.4, 4.6))
        painter.drawLine(QPointF(6.6, 4.6), QPointF(6.6, 2.6))
        painter.drawLine(QPointF(11.4, 4.6), QPointF(11.4, 2.6))
        painter.drawLine(QPointF(6.6, 2.6), QPointF(11.4, 2.6))
        painter.drawLine(QPointF(4.4, 4.6), QPointF(5.2, 15.4))
        painter.drawLine(QPointF(13.6, 4.6), QPointF(12.8, 15.4))
        painter.drawLine(QPointF(5.2, 15.4), QPointF(12.8, 15.4))
        painter.drawLine(QPointF(7.2, 7.6), QPointF(7.5, 12.6))
        painter.drawLine(QPointF(10.8, 7.6), QPointF(10.5, 12.6))
        return

    if kind is _WorkspaceIcon.PLAY:
        # A filled mark reads heavier than a 1.7 stroke, so the transport
        # family is deliberately drawn smaller than the stroked set.
        painter.drawPolygon(
            QPolygonF(
                [QPointF(4.6, 3.4), QPointF(13.9, 9.0), QPointF(4.6, 14.6)]
            )
        )
        return

    if kind is _WorkspaceIcon.PAUSE:
        painter.drawLine(QPointF(6.6, 3.8), QPointF(6.6, 14.2))
        painter.drawLine(QPointF(11.4, 3.8), QPointF(11.4, 14.2))
        return

    if kind is _WorkspaceIcon.STOP:
        painter.drawRoundedRect(QRectF(4.4, 4.4, 9.2, 9.2), 1.6, 1.6)
        return

    if kind is _WorkspaceIcon.PREV_FRAME:
        painter.drawLine(QPointF(3.6, 3.8), QPointF(3.6, 14.2))
        painter.drawPolygon(
            QPolygonF(
                [QPointF(14.4, 4.0), QPointF(7.0, 9.0), QPointF(14.4, 14.0)]
            )
        )
        return

    if kind is _WorkspaceIcon.NEXT_FRAME:
        painter.drawLine(QPointF(14.4, 3.8), QPointF(14.4, 14.2))
        painter.drawPolygon(
            QPolygonF(
                [QPointF(3.6, 4.0), QPointF(11.0, 9.0), QPointF(3.6, 14.0)]
            )
        )
        return

    if kind is _WorkspaceIcon.MARK_IN:
        painter.drawLine(QPointF(6.8, 2.6), QPointF(2.8, 2.6))
        painter.drawLine(QPointF(2.8, 2.6), QPointF(2.8, 15.4))
        painter.drawLine(QPointF(2.8, 15.4), QPointF(6.8, 15.4))
        painter.drawPolygon(
            QPolygonF(
                [QPointF(8.2, 5.4), QPointF(15.2, 9.0), QPointF(8.2, 12.6)]
            )
        )
        return

    if kind is _WorkspaceIcon.MARK_OUT:
        painter.drawLine(QPointF(11.2, 2.6), QPointF(15.2, 2.6))
        painter.drawLine(QPointF(15.2, 2.6), QPointF(15.2, 15.4))
        painter.drawLine(QPointF(15.2, 15.4), QPointF(11.2, 15.4))
        painter.drawPolygon(
            QPolygonF(
                [QPointF(9.8, 5.4), QPointF(2.8, 9.0), QPointF(9.8, 12.6)]
            )
        )
        return

    if kind is _WorkspaceIcon.CLEAR_IN:
        painter.drawLine(QPointF(3.4, 3.0), QPointF(6.4, 3.0))
        painter.drawLine(QPointF(3.4, 3.0), QPointF(3.4, 15.0))
        painter.drawLine(QPointF(3.4, 15.0), QPointF(6.4, 15.0))
        painter.drawLine(QPointF(9.5, 6.5), QPointF(14.5, 11.5))
        painter.drawLine(QPointF(14.5, 6.5), QPointF(9.5, 11.5))
        return

    if kind is _WorkspaceIcon.CLEAR_OUT:
        painter.drawLine(QPointF(14.6, 3.0), QPointF(11.6, 3.0))
        painter.drawLine(QPointF(14.6, 3.0), QPointF(14.6, 15.0))
        painter.drawLine(QPointF(14.6, 15.0), QPointF(11.6, 15.0))
        painter.drawLine(QPointF(3.5, 6.5), QPointF(8.5, 11.5))
        painter.drawLine(QPointF(8.5, 6.5), QPointF(3.5, 11.5))
        return

    if kind is _WorkspaceIcon.RETRY:
        painter.drawArc(QRectF(2.6, 2.6, 12.8, 12.8), 120 * 16, 300 * 16)
        painter.drawLine(QPointF(13.6, 2.4), QPointF(13.9, 6.4))
        painter.drawLine(QPointF(13.9, 6.4), QPointF(9.9, 5.6))
        return

    if kind is _WorkspaceIcon.MUTE:
        painter.drawLine(QPointF(2.4, 6.8), QPointF(5.6, 6.8))
        painter.drawLine(QPointF(2.4, 11.2), QPointF(5.6, 11.2))
        painter.drawLine(QPointF(5.6, 6.8), QPointF(9.2, 2.8))
        painter.drawLine(QPointF(5.6, 11.2), QPointF(9.2, 15.2))
        painter.drawLine(QPointF(9.2, 2.8), QPointF(9.2, 15.2))
        painter.drawLine(QPointF(11.6, 6.6), QPointF(15.6, 11.4))
        painter.drawLine(QPointF(15.6, 6.6), QPointF(11.6, 11.4))
        return

    if kind is _WorkspaceIcon.SOLO:
        painter.drawArc(QRectF(2.4, 3.9, 13.2, 11.2), 0, 180 * 16)
        painter.drawLine(QPointF(2.4, 9.5), QPointF(2.4, 14.1))
        painter.drawLine(QPointF(15.6, 9.5), QPointF(15.6, 14.1))
        return

    if kind is _WorkspaceIcon.MAGNET:
        painter.drawLine(QPointF(4.0, 4.0), QPointF(4.0, 10.0))
        painter.drawLine(QPointF(14.0, 4.0), QPointF(14.0, 10.0))
        painter.drawArc(QRectF(4.0, 4.0, 10.0, 10.0), 180 * 16, 180 * 16)
        painter.drawLine(QPointF(2.4, 4.0), QPointF(5.8, 4.0))
        painter.drawLine(QPointF(12.2, 4.0), QPointF(15.6, 4.0))
        painter.drawLine(QPointF(2.4, 7.0), QPointF(5.8, 7.0))
        painter.drawLine(QPointF(12.2, 7.0), QPointF(15.6, 7.0))
        return

    if kind is _WorkspaceIcon.SYNC_LOCK:
        painter.save()
        painter.translate(9.0, 9.0)
        painter.rotate(-45.0)
        painter.translate(-9.0, -9.0)
        painter.drawRoundedRect(QRectF(2.5, 6.5, 7.0, 5.0), 2.5, 2.5)
        painter.drawRoundedRect(QRectF(8.5, 6.5, 7.0, 5.0), 2.5, 2.5)
        painter.restore()
        return

    if kind is _WorkspaceIcon.LOCK:
        painter.drawRoundedRect(QRectF(3.5, 8.0, 11.0, 7.0), 1.5, 1.5)
        painter.drawArc(QRectF(5.5, 4.0, 7.0, 8.0), 0, 180 * 16)
        painter.drawLine(QPointF(9.0, 10.5), QPointF(9.0, 12.8))
        return

    if kind is _WorkspaceIcon.UNLOCK:
        painter.drawRoundedRect(QRectF(3.5, 8.5, 11.0, 6.5), 1.5, 1.5)
        painter.save()
        painter.translate(13.0, 9.0)
        painter.rotate(35.0)
        painter.translate(-13.0, -9.0)
        painter.drawArc(QRectF(6.5, 4.0, 7.0, 8.0), 0, 180 * 16)
        painter.restore()
        painter.drawLine(QPointF(9.0, 11.0), QPointF(9.0, 13.0))
        return

    if kind is _WorkspaceIcon.TRACK_MENU:
        for y in (4.0, 9.0, 14.0):
            painter.drawEllipse(QRectF(8.0, y - 1.0, 2.0, 2.0))
        return

    if kind is _WorkspaceIcon.CHECK:
        painter.drawLine(QPointF(2.8, 9.2), QPointF(7.0, 13.4))
        painter.drawLine(QPointF(7.0, 13.4), QPointF(15.2, 4.2))
        return

    if kind is _WorkspaceIcon.INFO:
        painter.drawEllipse(QRectF(2.0, 2.0, 14.0, 14.0))
        painter.drawLine(QPointF(9.0, 7.5), QPointF(9.0, 13.0))
        painter.drawPoint(QPointF(9.0, 5.2))
        return

    if kind is _WorkspaceIcon.WARNING:
        painter.drawPolygon(
            QPolygonF(
                [QPointF(9.0, 2.7), QPointF(15.6, 15.3), QPointF(2.4, 15.3)]
            )
        )
        painter.drawLine(QPointF(9.0, 7.4), QPointF(9.0, 10.8))
        painter.drawPoint(QPointF(9.0, 13.0))
        return

    if kind is _WorkspaceIcon.ERROR:
        painter.drawEllipse(QRectF(2.0, 2.0, 14.0, 14.0))
        painter.drawLine(QPointF(6.2, 6.2), QPointF(11.8, 11.8))
        painter.drawLine(QPointF(11.8, 6.2), QPointF(6.2, 11.8))
        return

    if kind is _WorkspaceIcon.QUESTION:
        painter.drawEllipse(QRectF(2.0, 2.0, 14.0, 14.0))
        painter.drawArc(QRectF(5.8, 4.8, 6.4, 6.0), -20 * 16, -230 * 16)
        painter.drawLine(QPointF(9.0, 8.6), QPointF(9.0, 10.6))
        painter.drawPoint(QPointF(9.0, 12.7))
        return

    if kind is _WorkspaceIcon.PENDING:
        painter.drawEllipse(QRectF(2.0, 2.0, 14.0, 14.0))
        painter.drawLine(QPointF(9.0, 5.5), QPointF(9.0, 9.5))
        painter.drawLine(QPointF(9.0, 9.5), QPointF(12.0, 11.2))
        return

    if kind is _WorkspaceIcon.OFFLINE:
        painter.drawEllipse(QRectF(2.0, 2.0, 14.0, 14.0))
        painter.drawLine(QPointF(5.2, 5.2), QPointF(12.8, 12.8))
        return

    if kind is _WorkspaceIcon.LINK_BROKEN:
        painter.drawRoundedRect(QRectF(1.8, 5.8, 6.2, 6.4), 3.0, 3.0)
        painter.drawRoundedRect(QRectF(10.0, 5.8, 6.2, 6.4), 3.0, 3.0)
        return

    if kind is _WorkspaceIcon.MEDIA_VIDEO:
        painter.drawRect(QRectF(2.5, 5.0, 13.0, 8.0))
        painter.drawPolygon(
            QPolygonF(
                [QPointF(7.5, 7.3), QPointF(11.5, 9.0), QPointF(7.5, 10.7)]
            )
        )
        return

    if kind is _WorkspaceIcon.MEDIA_AUDIO:
        for x, top, bottom in (
            (3.6, 6.4, 11.6),
            (9.0, 2.8, 15.2),
            (14.4, 6.4, 11.6),
        ):
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
        return

    if kind is _WorkspaceIcon.MEDIA_LIBRARY:
        painter.drawRoundedRect(QRectF(2.5, 3.5, 13.0, 11.0), 1.8, 1.8)
        painter.drawEllipse(QRectF(5.4, 6.0, 2.2, 2.2))
        painter.drawLine(QPointF(4.6, 12.8), QPointF(8.4, 9.0))
        painter.drawLine(QPointF(8.4, 9.0), QPointF(13.6, 12.8))
        return

    if kind is _WorkspaceIcon.MONITOR_SOURCE:
        # A monitor showing one source clip.
        painter.drawRoundedRect(QRectF(2.0, 3.0, 14.0, 9.6), 1.5, 1.5)
        painter.drawLine(QPointF(9.0, 12.6), QPointF(9.0, 15.0))
        painter.drawLine(QPointF(5.5, 15.0), QPointF(12.5, 15.0))
        painter.drawRoundedRect(QRectF(5.6, 6.0, 6.8, 3.6), 1.0, 1.0)
        return

    if kind is _WorkspaceIcon.MONITOR_PROGRAM:
        # A monitor showing a cut sequence: three adjacent clips.
        painter.drawRoundedRect(QRectF(2.0, 3.0, 14.0, 9.6), 1.5, 1.5)
        painter.drawLine(QPointF(9.0, 12.6), QPointF(9.0, 15.0))
        painter.drawLine(QPointF(5.5, 15.0), QPointF(12.5, 15.0))
        for left, width in ((4.8, 2.6), (7.9, 2.6), (11.0, 2.2)):
            painter.drawRect(QRectF(left, 5.6, width, 4.4))
        return

    if kind is _WorkspaceIcon.ASSISTANT:
        # One speech surface with a small spark: the assistant entry reads as
        # "talk to Movix" without implying an online state or a chat history.
        painter.drawRoundedRect(QRectF(2.5, 3.4, 13.0, 9.5), 2.4, 2.4)
        painter.drawLine(QPointF(6.0, 12.9), QPointF(5.2, 15.4))
        painter.drawLine(QPointF(6.0, 12.9), QPointF(9.0, 12.9))
        for x in (6.2, 9.0, 11.8):
            painter.drawPoint(QPointF(x, 8.2))
        return

    raise ValueError(f"unsupported workspace icon: {kind!r}")


def _draw_frame_corners(painter: QPainter) -> None:
    painter.drawLine(QPointF(2.0, 5.0), QPointF(2.0, 2.0))
    painter.drawLine(QPointF(2.0, 2.0), QPointF(5.0, 2.0))
    painter.drawLine(QPointF(13.0, 2.0), QPointF(16.0, 2.0))
    painter.drawLine(QPointF(16.0, 2.0), QPointF(16.0, 5.0))
    painter.drawLine(QPointF(2.0, 13.0), QPointF(2.0, 16.0))
    painter.drawLine(QPointF(2.0, 16.0), QPointF(5.0, 16.0))
    painter.drawLine(QPointF(13.0, 16.0), QPointF(16.0, 16.0))
    painter.drawLine(QPointF(16.0, 16.0), QPointF(16.0, 13.0))
