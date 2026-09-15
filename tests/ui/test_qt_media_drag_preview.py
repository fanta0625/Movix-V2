"""Component tests for the private Media drag follow-pointer preview card.

The preview is pure presentation: one input-transparent top-level window that
shows a frozen Media Panel card snapshot while a drag is armed. These tests
cover the window contract (never grabs input or focus), the honest placeholder,
real display aspect ratio, cursor offset/clamping and immediate resource
release; the Workspace integration lives in
``test_qt_media_panel_drop_semantic.py``.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from typing import Any

import pytest

from tests.ui.test_qt_media_panel_masonry import _thumbnail_artifact


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _app() -> Any:
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _content(
    asset_id: str = "asset-1",
    *,
    name: str = "Interview Take",
    aspect: Fraction | None = Fraction(16, 9),
    artifact: object | None = None,
    placeholder_token: str = "video",
):
    from movix.ui.qt._media_panel_masonry import _MediaCardContent

    return _MediaCardContent(
        asset_id=asset_id,
        name=name,
        secondary_text="clip - Video only",
        status_token="match",
        status_text="Match",
        placeholder_token=placeholder_token,
        thumbnail_artifact=artifact,
        display_aspect_ratio=aspect,
        accessible_text=f"{name}; accessible summary",
        tooltip=f"/media/{asset_id}.mov",
    )


def _preview():
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt._media_drag_preview import _MediaDragPreview

    host = QWidget()
    host.resize(400, 300)
    host.show()
    preview = _MediaDragPreview(host)
    _app().processEvents()
    return host, preview


def test_preview_is_input_transparent_and_never_accepts_focus() -> None:
    from PySide6.QtCore import Qt

    host, preview = _preview()
    try:
        flags = preview.windowFlags()
        assert flags & Qt.WindowType.WindowTransparentForInput
        assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
        assert flags & Qt.WindowType.WindowStaysOnTopHint
        assert preview.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        assert preview.testAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating
        )
        assert preview.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert not preview.isVisible()
    finally:
        preview.deleteLater()
        host.deleteLater()
        _app().processEvents()


def test_preview_shows_frozen_content_and_releases_the_artifact() -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    host, preview = _preview()
    try:
        artifact = _thumbnail_artifact(width_pixels=32, height_pixels=18)
        content = _content(artifact=artifact, name="Take One")
        preview.begin(content, QPoint(100, 100))
        assert preview.isVisible()
        assert preview.asset_id == "asset-1"
        assert preview.content is content
        assert preview.content.thumbnail_artifact is artifact
        assert "Take One" in preview.name_text

        thumbnail = preview.findChild(
            QWidget,
            "movix-media-drag-preview-thumbnail",
        )
        assert thumbnail is not None
        preview.release()
        assert not preview.isVisible()
        assert preview.content is None
        assert preview.asset_id is None
        assert preview.name_text == ""
        assert thumbnail._artifact is None
        assert thumbnail._scaled is None
    finally:
        preview.deleteLater()
        host.deleteLater()
        _app().processEvents()


def test_preview_honours_the_display_aspect_ratio() -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    host, preview = _preview()
    try:
        preview.begin(_content(aspect=Fraction(16, 9)), QPoint(0, 0))
        thumbnail = preview.findChild(
            QWidget,
            "movix-media-drag-preview-thumbnail",
        )
        assert thumbnail is not None
        landscape_height = thumbnail.height()
        thumbnail_width = thumbnail.width()

        preview.begin(_content(aspect=Fraction(9, 16)), QPoint(0, 0))
        assert thumbnail.height() > landscape_height
        assert thumbnail.width() == thumbnail_width
    finally:
        preview.deleteLater()
        host.deleteLater()
        _app().processEvents()


def test_preview_hide_and_restore_keeps_the_frozen_snapshot() -> None:
    from PySide6.QtCore import QPoint

    host, preview = _preview()
    try:
        artifact = _thumbnail_artifact(width_pixels=32, height_pixels=18)
        content = _content(artifact=artifact, name="Region Take")
        preview.begin(content, QPoint(10, 10))
        assert preview.isVisible()

        preview.hide_preview()
        assert not preview.isVisible()
        assert preview.content is content
        assert preview.content.thumbnail_artifact is artifact

        preview.show_at(QPoint(40, 50))
        assert preview.isVisible()
        assert preview.content is content
        assert preview.pos() == QPoint(56, 66)

        preview.release()
        assert not preview.isVisible()
        assert preview.content is None
    finally:
        preview.deleteLater()
        host.deleteLater()
        _app().processEvents()


def test_preview_without_artifact_keeps_an_honest_placeholder() -> None:
    from PySide6.QtCore import QPoint

    host, preview = _preview()
    try:
        preview.begin(
            _content(
                artifact=None,
                placeholder_token="no_representative_stream",
            ),
            QPoint(0, 0),
        )
        assert preview.isVisible()
        assert preview.content is not None
        assert preview.content.thumbnail_artifact is None
        assert preview.content.placeholder_token == "no_representative_stream"
    finally:
        preview.deleteLater()
        host.deleteLater()
        _app().processEvents()


def test_preview_offsets_from_the_pointer_and_clamps_to_the_screen() -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    host, preview = _preview()
    try:
        preview.begin(_content(), QPoint(100, 100))
        assert preview.pos() == QPoint(116, 116)
        screen = QGuiApplication.primaryScreen()
        assert screen is not None
        available = screen.availableGeometry()
        corner = available.bottomRight()
        preview.move_to(corner)
        assert preview.frameGeometry().right() <= available.right()
        assert preview.frameGeometry().bottom() <= available.bottom()
        assert not preview.frameGeometry().contains(corner)
    finally:
        preview.deleteLater()
        host.deleteLater()
        _app().processEvents()
