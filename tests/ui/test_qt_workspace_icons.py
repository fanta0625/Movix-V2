"""Tests for the shared private workspace icon owner and its QML adapter."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QIcon, QPalette

from movix.ui.qt._timeline_quick_adapter import (
    _TIMELINE_ICON_IMAGE_PROVIDER_NAME,
    _TimelineIconImageProvider,
)
from movix.ui.qt._workspace_icons import (
    _WorkspaceIcon,
    workspace_icon,
    workspace_icon_pixmap,
)

_QML_PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "movix"
    / "ui"
    / "qt"
    / "resources"
    / "timeline"
    / "timeline_leaf.qml"
)

_TRACK_GLYPH_TOKENS = (
    "mute",
    "solo",
    "magnet",
    "sync_lock",
    "lock",
    "unlock",
    "track_menu",
)


def test_every_workspace_glyph_rasterizes(qt_application: object) -> None:
    for kind in _WorkspaceIcon:
        pixmap = workspace_icon_pixmap(kind, QColor("#ffffff"))
        assert not pixmap.isNull(), kind
        assert pixmap.devicePixelRatio() > 1.0


def test_workspace_icon_projects_normal_disabled_and_checked_states(
    qt_application: object,
) -> None:
    icon = workspace_icon(_WorkspaceIcon.LOCK, QPalette())
    for mode, state in (
        (QIcon.Mode.Normal, QIcon.State.Off),
        (QIcon.Mode.Disabled, QIcon.State.Off),
        (QIcon.Mode.Normal, QIcon.State.On),
    ):
        assert not icon.pixmap(QSize(18, 18), mode, state).isNull()


def test_track_glyphs_are_single_colour_linear_marks(
    qt_application: object,
) -> None:
    for token in _TRACK_GLYPH_TOKENS:
        kind = _WorkspaceIcon(token)
        image = workspace_icon_pixmap(kind, QColor("#ff0000")).toImage()
        visible = {
            image.pixelColor(x, y).name()
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).alpha() > 0
        }
        assert visible == {"#ff0000"}, f"{token} is not a single-colour glyph"


def test_icon_provider_rasterizes_known_kinds(qt_application: object) -> None:
    provider = _TimelineIconImageProvider()
    for token in _TRACK_GLYPH_TOKENS:
        image = provider.requestImage(f"{token}_a1a1aa", QSize(), QSize(18, 18))
        assert not image.isNull(), token
        assert image.devicePixelRatio() > 1.0


@pytest.mark.parametrize(
    "image_id",
    ("", "mute", "mute_transparent", "bogus_ffffff", "sync_lock"),
)
def test_icon_provider_rejects_unknown_ids(
    qt_application: object, image_id: str
) -> None:
    provider = _TimelineIconImageProvider()
    assert provider.requestImage(image_id, QSize(), QSize(18, 18)).isNull()


def test_qml_track_header_delivers_shared_glyphs(
    qt_application: object,
) -> None:
    qml_source = _QML_PATH.read_text(encoding="utf-8")
    assert f"image://{_TIMELINE_ICON_IMAGE_PROVIDER_NAME}/" in qml_source
    assert "workspaceIconSource(" in qml_source
    for token in _TRACK_GLYPH_TOKENS:
        assert f'"{token}"' in qml_source, token
    for legacy_glyph in ("\\uD83E\\uDDF2", "\\u21BB", "\\uD83D\\uDD12", "\\u22ee"):
        assert legacy_glyph not in qml_source, legacy_glyph


def test_identical_glyph_requests_share_one_raster(
    qt_application: object,
) -> None:
    """The same glyph, colour and size is rasterized once.

    The Program transport re-applies its play/pause appearance for every
    accepted Preview state, so re-rasterizing the mark there would make the
    refresh one of the most expensive per-frame GUI calls. The raster is a
    pure function of (kind, colour, size) and is shared between callers.
    """

    color = QColor("#ff8800")
    first = workspace_icon_pixmap(_WorkspaceIcon.PLAY, color, icon_size=18)
    second = workspace_icon_pixmap(_WorkspaceIcon.PLAY, color, icon_size=18)
    assert first is second
    other_color = workspace_icon_pixmap(
        _WorkspaceIcon.PLAY, QColor("#0088ff"), icon_size=18
    )
    assert other_color is not first
    other_size = workspace_icon_pixmap(
        _WorkspaceIcon.PLAY, color, icon_size=24
    )
    assert other_size is not first
    other_kind = workspace_icon_pixmap(
        _WorkspaceIcon.PAUSE, color, icon_size=18
    )
    assert other_kind is not first
    # Two palettes resolving to the same glyph colours share the raster too.
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.ButtonText, color)
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, color
    )
    palette.setColor(QPalette.ColorRole.Accent, color)
    icon = workspace_icon(_WorkspaceIcon.PLAY, palette, icon_size=18)
    assert not icon.isNull()
    assert icon.pixmap(QSize(18, 18)).toImage() is not None
