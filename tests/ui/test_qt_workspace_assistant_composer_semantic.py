"""Assistant reading/input balance and explicit data disclosure."""

from pathlib import Path

import pytest

from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_workspace_assistant_incremental_semantic import (
    _AnsweringFactory,
    _Providers,
    _assistant_ai_scope,
    _baseline,
    _open_workspace,
    _trim_last_clip,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_window import _dispose_window


@pytest.mark.parametrize("size", [(360, 420), (420, 620), (620, 760)])
@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_composer_keeps_reading_space_and_disclosure_reachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    size: tuple[int, int], locale: str, qt_render_font,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    app = QApplication.instance()
    theme = _QtSemanticThemeOwner(application=app)
    app.setFont(qt_render_font)
    translation = _QtTranslationOwner(application=app, _locale_name=locale)
    providers = _Providers(_AnsweringFactory(_trim_last_clip))
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        floating = driver.assistant_window()
        floating.resize(*size)
        driver.process_events()
        panel = window._current_runtime().workspace_layout.assistant.panel
        before = _baseline(window, source)
        panel.grab().save(str(tmp_path / f"composer-{locale}-{size[0]}.png"))
        assert not panel.asset_context_view.isVisible()
        assert panel.context_brief.isVisible()
        assert panel.body.height() >= 120, {
            name: getattr(panel, name).size()
            for name in ("footer", "task_bar", "asset_scope_row", "draft",
                         "context_brief", "status", "send_button")
        }
        assert panel.footer.height() < panel.height() * 0.65
        for button in (
            panel.analyze_button, panel.generate_button,
            panel.edit_button, panel.send_button, panel.context_toggle,
        ):
            top = button.mapTo(panel, QPoint(0, 0))
            bottom = button.mapTo(panel, button.rect().bottomRight())
            assert panel.rect().contains(top)
            assert panel.rect().contains(bottom)
            assert button.isVisible()
        assert panel.analyze_button.y() == panel.generate_button.y()
        assert panel.generate_button.y() == panel.edit_button.y()
        driver.show_assistant_data_permissions()
        assert panel.asset_context_view.isVisible()
        assert "timeline" in driver.assistant_asset_summary_text().lower() or (
            "时间线" in driver.assistant_asset_summary_text()
        )
        driver.scroll_assistant_asset_context_to_bottom()
        assert panel.draft.isVisible() and panel.send_button.isVisible()
        panel.context_toggle.setFocus()
        QTest.keyClick(panel.context_toggle, Qt.Key.Key_Space)
        driver.process_events()
        assert not panel.asset_context_view.isVisible()
        assert _baseline(window, source) == before
        assert not providers.providers

        driver.type_assistant_draft("Help me plan this cut.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()[-1]
            == "A read-only suggestion.",
            description="the streamed chat answer",
        )
        assert panel.transcript.isVisible()
        assert not panel.welcome.isVisible()
        assert not any(
            button.isVisible() for button in panel.suggestion_buttons
        )
        assert _baseline(window, source) == before
    finally:
        _dispose_window(window, app)
        translation.close()
        theme._restore_application_visuals()
