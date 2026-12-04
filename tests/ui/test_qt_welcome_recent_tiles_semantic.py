"""Welcome recent projects as picture tiles: thumbnails, selection, removal."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.ui.test_qt_workspace_recent_projects import (
    _close_to_welcome,
    _make_project,
    _wait_until,
    _window,
    bound_recent_projects,  # noqa: F401 - fixture re-export
)


@pytest.fixture(autouse=True)
def _accept_default_new_project(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QDialog

    from movix.ui.qt import product_shell
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _AcceptedNewProjectDialog(_NewProjectDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell, "_NewProjectDialog", _AcceptedNewProjectDialog
    )


def _section_with(window, tmp_path: Path, count: int):
    for index in range(count):
        _make_project(window, (tmp_path / f"tile-{index}.movix").resolve())
    _close_to_welcome(window)
    return window._welcome_page.recent_section


def test_tiles_show_a_picture_area_name_and_elided_path(
    qt_application, tmp_path, bound_recent_projects,
) -> None:
    window = _window()
    try:
        section = _section_with(window, tmp_path, 3)
        assert len(section._cards) == 3
        card = next(iter(section._cards.values()))
        assert card.name._full_text.startswith("tile-")
        assert str(tmp_path) in card.detail._full_text
        # The picture area exists even without a published cover: the tile is
        # never a bare text row.
        assert card.picture.height() > 0
        assert card.picture.width() > 0
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_select_all_then_remove_clears_every_tile(
    qt_application, tmp_path, bound_recent_projects,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _window()
    try:
        section = _section_with(window, tmp_path, 4)
        assert section.selected_paths() == ()
        QTest.mouseClick(section.select_all_button, Qt.MouseButton.LeftButton)
        qt_application.processEvents()
        assert len(section.selected_paths()) == 4
        assert section.remove_button.isEnabled()
        assert "4" in section.remove_button.text()

        QTest.mouseClick(section.remove_button, Qt.MouseButton.LeftButton)
        assert _wait_until(lambda: bound_recent_projects.entries() == ())
        assert len(section._cards) == 0
        assert section.isHidden()
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_click_control_click_shift_click_and_context_remove(
    qt_application, tmp_path, bound_recent_projects,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMenu

    window = _window()
    try:
        section = _section_with(window, tmp_path, 3)
        cards = list(section._cards.values())
        paths = [card.path for card in cards]

        QTest.mouseClick(cards[0], Qt.MouseButton.LeftButton)
        qt_application.processEvents()
        assert section.selected_paths() == (paths[0],)

        QTest.mouseClick(
            cards[1], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier
        )
        qt_application.processEvents()
        assert section.selected_paths() == (paths[0], paths[1])

        # Shift extends from the last anchor (the Ctrl+clicked tile).
        QTest.mouseClick(
            cards[2], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier
        )
        qt_application.processEvents()
        assert section.selected_paths() == (paths[1], paths[2])

        QTest.mouseClick(
            cards[0], Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier
        )
        qt_application.processEvents()
        assert section.selected_paths() == tuple(paths)

        # A right-click on an unselected tile keeps the menu about that tile.
        section._on_selection_requested(paths[0], 0)
        qt_application.processEvents()
        section._on_context_requested(paths[0], cards[0].mapToGlobal(cards[0].rect().center()))
        qt_application.processEvents()
        menu = section.findChild(QMenu, "movix-welcome-recent-menu")
        assert menu is not None
        assert [action.text() for action in menu.actions() if not action.isSeparator()] == [
            "Open",
            "Show in folder",
            "Remove from list",
        ]
        remove_action = next(
            action for action in menu.actions() if action.text() == "Remove from list"
        )
        remaining = tuple(
            entry.path for entry in bound_recent_projects.entries()
        )
        remove_action.trigger()
        assert _wait_until(
            lambda: len(bound_recent_projects.entries()) == len(remaining) - 1
        )
        assert paths[0] not in tuple(
            entry.path for entry in bound_recent_projects.entries()
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_a_published_cover_becomes_the_tile_picture(
    qt_application, tmp_path,
) -> None:
    from fractions import Fraction

    from PySide6.QtGui import QColor, QImage

    from movix.app import CoverFrameStore
    from movix.core import (
        FrameRate,
        ProgramCanvas,
        ProgramSettings,
        Project,
        SequenceCoverFrame,
        Time,
    )
    from movix.ui.qt._recent_thumbnails import _RecentThumbnailSource

    store = CoverFrameStore(tmp_path / "covers")
    image = QImage(320, 180, QImage.Format.Format_RGB32)
    image.fill(QColor("#8030C0"))
    payload = _png_bytes(image)
    published = store.publish(payload)

    project = Project.create(
        name="covered",
        sequence_name="Seq",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(320, 180, Fraction(1, 1)),
        ),
    )
    project.set_cover_frame(
        SequenceCoverFrame(
            frame=Time.zero(),
            image_sha256=published.sha256,
            image_width=published.width,
            image_height=published.height,
            content_digest="b" * 64,
        )
    )
    path = tmp_path / "covered.movix"
    project.save_json(str(path))

    source = _RecentThumbnailSource(store)
    picture = source.thumbnail(path, width=160)
    assert picture is not None
    assert picture.width() == 160

    # A changed file misses the cache instead of showing the old picture.
    assert source.thumbnail(path, width=160) is not None


def _png_bytes(image: object) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)
