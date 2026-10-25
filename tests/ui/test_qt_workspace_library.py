"""Feature discovery through the real Workspace library and Inspector."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from movix.ui.qt import WorkspaceWindow
from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner
from movix.ui.qt._translation import _QtTranslationOwner
from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _new_named_project,
)


@pytest.mark.parametrize("width", [1200, 1280, 1920])
def test_library_tabs_cards_and_inspector_are_presentation_only(
    qt_application, tmp_path: Path, width: int,
) -> None:
    """Browsing the library and its property pages never touches the Project.

    The smallest parameter is the documented 1200x720 logical-px desktop
    minimum (Desktop UI Foundation §4.4, 2026-10-22), so the narrowest
    supported library strip is covered too.
    """

    theme = _QtSemanticThemeOwner(application=qt_application)
    window = WorkspaceWindow()
    window.resize(width, 900)
    _new_named_project(window, tmp_path / 'library.movix', 'Library')
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        driver.process_events()
        runtime = window._current_runtime()
        layout = runtime.workspace_layout
        library = layout.library
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        assert layout.active_monitor_segment() == 'program'
        inspector = runtime.program_settings_panel.inspector
        assert inspector.stack.count() == 10
        assert not runtime.preview_panel.effects_panel().isVisible()
        tabs = list(library.buttons.values())
        assert len({button.y() for button in tabs}) == 1
        assert [button.x() for button in tabs] == sorted(
            button.x() for button in tabs
        )
        for section, count in (
            ('transitions', 3), ('effects', 3), ('audio', 2),
            ('text', 3), ('captions', 2), ('color', 2),
        ):
            driver.open_library_section(section)
            assert inspector.current_page() == section
            assert library.grid.count() == count
            assert library.stack.currentWidget() is library.tools
            assert driver.layout_violations() == ()
        driver.open_transition_inspection()
        assert runtime.transition_inspection_panel.alignment.hasFocus()
        driver.open_audio_mix()
        assert runtime.audio_mix_panel.track.hasFocus()
        driver.open_captions()
        assert runtime.caption_panel.track.hasFocus()
        driver.open_library_tool('text', 'title')
        driver.open_library_section('media')
        assert library.stack.currentWidget() is runtime.media_panel_runtime
        after = session.observe()
        assert after.editing == before.editing
        assert after.semantic_snapshot == before.semantic_snapshot
        assert after.state == before.state
    finally:
        _dispose_window(window, qt_application)
        theme._restore_application_visuals()


def test_library_search_and_reflow_use_real_controls(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    window.resize(1920, 1080)
    _new_named_project(window, tmp_path / 'search.movix', 'Search')
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        driver.open_library_section('transitions')
        library = window._current_runtime().workspace_layout.library
        driver._click_widget(library.search, description='search transition')
        QTest.keyClicks(library.search, 'Fade')
        driver.process_events()
        assert library.grid.count() == 2
        QTest.keyClick(library.search, Qt.Key.Key_A,
                       Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(library.search, 'no-such-transition')
        driver.process_events()
        assert library.grid.count() == 0
        QTest.keyClick(library.search, Qt.Key.Key_A,
                       Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(library.search, Qt.Key.Key_Backspace)
        driver.process_events()
        assert library.grid.count() == 3
        grid = library.grid
        for index in range(grid.count()):
            assert grid.visualItemRect(grid.item(index)).width() > 0
    finally:
        _dispose_window(window, qt_application)


def test_library_chinese_catalogue_and_card_navigation(
    qt_application, qt_render_font, tmp_path: Path,
) -> None:
    translation = _QtTranslationOwner(
        application=qt_application, _locale_name='zh_CN',
    )
    theme = _QtSemanticThemeOwner(application=qt_application)
    window = WorkspaceWindow()
    window.setFont(qt_render_font)
    window.resize(1920, 1080)
    _new_named_project(window, tmp_path / 'chinese.movix', '功能库')
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        driver.open_library_section('transitions')
        library = window._current_runtime().workspace_layout.library
        assert [button.text() for button in library.buttons.values()] == [
            '素材', '音频', '文本', '字幕', '转场', '特效', '调色',
        ]
        assert library.search.placeholderText() == '搜索功能'
        assert [library.grid.item(i).text() for i in range(3)] == [
            '交叉叠化', '从纯色淡入', '淡出至纯色',
        ]
        inspector = window._current_runtime().program_settings_panel.inspector
        assert inspector.category_button('transitions').text() == '转场'
        assert window._current_runtime().workspace_layout.dock_title.text() == '属性'
        assert window.grab().save(str(tmp_path / 'library-zh.png'))
        driver.open_library_tool('effects', 'blur')
        assert library.hint.text() == '请先在时间线上选择一个视频片段。'
    finally:
        _dispose_window(window, qt_application)
        theme._restore_application_visuals()
        translation.close()
