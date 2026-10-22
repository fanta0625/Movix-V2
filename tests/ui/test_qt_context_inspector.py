"""Contextual property pages through real Workspace controls and selections."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from movix.ui.qt import WorkspaceWindow
from tests.ui.test_clip_compositing_editor_semantic import _project, _select
from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _run_splitter_drag,
)


def test_pages_are_exclusive_and_navigation_keeps_project_and_program_draft(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "properties.movix")
        )
        runtime = window._current_runtime()
        inspector = runtime.program_settings_panel.inspector
        assert inspector.current_page() == "video"
        before = session.observe()
        panels = {
            "video": preview.root.compositing_panel(),
            "keyframes": preview.root.keyframe_panel(),
            "effects": preview.root.effects_panel(),
            "color": preview.root.color_panel(),
            "audio": runtime.audio_mix_panel,
            "transitions": runtime.transition_inspection_panel,
            "captions": runtime.caption_panel,
            "text": runtime.graphics_panel,
        }
        for key, panel in panels.items():
            driver.open_inspector_page(key)
            assert QApplication.activePopupWidget() is None
            assert panel.isVisible()
            assert all(
                not other.isVisible()
                for other_key, other in panels.items() if other_key != key
            )
            assert not runtime.program_settings_panel.fields.isVisible()
        driver.open_inspector_page("program")
        field = runtime.program_settings_panel.fields.width
        driver._click_widget(field, description="Program width draft")
        QTest.keyClick(field, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(field, "2048")
        driver.open_inspector_page("effects")
        driver.open_inspector_page("program")
        assert field.text() == "2048"
        after = session.observe()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.semantic_snapshot == before.semantic_snapshot
        assert timeline.selected_clip_ids() == ("clip-v1",)
        driver.open_inspector_page("captions")
        timeline.select_clip("clip-v1")
        assert inspector.current_page() == "video"
    finally:
        _dispose_window(window, qt_application)


def test_property_page_is_isolated_between_project_tabs(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, _, session, _ = _select(
            window, qt_application, _project(tmp_path / "first.movix")
        )
        first = window._current_runtime()
        driver.open_inspector_page("effects")
        assert window.open_project(_project(tmp_path / "second.movix"))
        driver.process_events()
        second = window._current_runtime()
        driver.open_library_section("captions")
        assert second.program_settings_panel.inspector.current_page() == "captions"
        driver.select_tab(0)
        assert window._current_runtime() is first
        assert first.program_settings_panel.inspector.current_page() == "effects"
        assert not session.observe().state.is_dirty
        driver.select_tab(1)
        assert second.program_settings_panel.inspector.current_page() == "captions"
    finally:
        _dispose_window(window, qt_application)


@pytest.mark.parametrize("width", [1024, 1280, 1920])
def test_properties_keep_readable_width_during_drag_and_page_switch(
    qt_application, tmp_path: Path, width: int,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, _, session, _ = _select(
            window, qt_application, _project(tmp_path / "minimum.movix")
        )
        window.resize(width, 900)
        driver.process_events()
        runtime = window._current_runtime()
        layout = runtime.workspace_layout
        dock = layout.secondary_dock
        assert dock.minimumWidth() == 360
        before = session.observe()
        current = layout.upper_splitter.sizes()[1]
        # Ask for widths just below the limit while keeping the pane open.
        delta = current - 240
        live, accepted = _run_splitter_drag(
            layout.upper_splitter, 1, (delta // 2, delta), delta,
            layout=layout,
        )
        assert all(sizes[2] >= 360 for sizes in (*live, accepted))
        for key in (
            "program", "video", "keyframes", "effects", "color", "audio",
            "transitions", "captions", "text", "scopes",
        ):
            driver.open_inspector_page(key)
            assert dock.isVisible()
            assert dock.width() >= 360
            assert driver.layout_violations() == ()
        # Finish any AI motion before measuring the dock handle position.
        if not layout.is_ai_collapsed:
            driver._click_widget(layout.ai_toggle, description="collapse AI")
            driver.wait_for(
                lambda: layout.is_ai_collapsed and not layout._ai_geometry_active,
                description="AI rail geometry settled",
            )
        # A full collapse remains legal; the original library entry reopens it.
        current = layout.upper_splitter.sizes()[1]
        _, accepted = _run_splitter_drag(
            layout.upper_splitter, 1, (current + 20,), current + 20,
            layout=layout,
        )
        assert accepted[2] == 0
        driver.open_transition_inspection()
        assert dock.width() >= 360
        assert runtime.transition_inspection_panel.alignment.hasFocus()
        after = session.observe()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.semantic_snapshot == before.semantic_snapshot
    finally:
        _dispose_window(window, qt_application)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
@pytest.mark.parametrize("font_scale", [1.0, 1.25])
def test_effect_controls_fit_narrow_inspector(
    qt_application, qt_render_font, tmp_path: Path,
    locale: str, font_scale: float,
) -> None:
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QWidget

    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    theme = _QtSemanticThemeOwner(application=qt_application)
    translation = _QtTranslationOwner(
        application=qt_application, _locale_name=locale
    )
    original_font = QFont(qt_application.font())
    font = QFont(qt_render_font)
    font.setPointSizeF(qt_render_font.pointSizeF() * font_scale)
    qt_application.setFont(font)
    window = WorkspaceWindow()
    try:
        _, driver, _, _, preview = _select(
            window, qt_application, _project(tmp_path / "effects.movix")
        )
        window.resize(1024, 680)
        driver.process_events()
        assert window.width() >= 1200
        assert window.height() >= 720
        driver.open_inspector_page("effects")
        layout = window._current_runtime().workspace_layout
        current = layout.upper_splitter.sizes()[1]
        delta = current - 360
        _run_splitter_drag(
            layout.upper_splitter, 1, (delta,), delta, layout=layout,
        )
        panel = preview.root.effects_panel()
        for kind in ("crop", "blur", "sharpen"):
            preview.click_effect_add(kind)
            for _ in range(8):
                driver.process_events()
            page = window._current_runtime().program_settings_panel.inspector
            scroll = page.stack.currentWidget()
            assert scroll.widget().width() <= scroll.viewport().width()
            for widget in panel.findChildren(QWidget):
                if not isinstance(widget, (QAbstractButton, QLabel, QLineEdit)):
                    continue
                if not widget.isVisibleTo(panel):
                    continue
                assert widget.width() >= widget.minimumSizeHint().width(), (
                    locale, font_scale, widget.objectName(),
                    widget.width(), widget.minimumSizeHint().width(),
                )
                assert panel.rect().contains(
                    widget.mapTo(panel, widget.rect().topLeft())
                )
                assert panel.rect().contains(
                    widget.mapTo(panel, widget.rect().bottomRight())
                )
            assert panel._crop_label.isVisible() == (kind == "crop")
            assert panel._blur_label.isVisible() == (kind == "blur")
            assert panel._sharpen_label.isVisible() == (kind == "sharpen")
            rendered = panel.grab()
            assert not rendered.isNull()
            assert rendered.save(str(tmp_path / f"effects-{kind}.png"))
    finally:
        _dispose_window(window, qt_application)
        qt_application.setFont(original_font)
        translation.close()
