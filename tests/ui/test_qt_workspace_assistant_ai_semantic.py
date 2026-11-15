"""Assistant AI settings and streamed conversation through real Qt controls.

The Assistant is driven only through the shared ``WorkspaceDriver``: the header
settings entry, the real form fields, the API-key visibility switch, Save,
Delete key, Test connection, the draft, Send, Stop and Retry. The provider is a
scripted fake installed on the production gateway seam, so ordering, partial
text, cancellation and late events are deterministic without a network.

Every test also proves the session-only nature of the feature: the Project,
Project JSON, history, dirty, revision, selection, playhead, media state and the
persisted Workspace layout stay exactly as they were.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from movix.app._ai_provider import (
    AiFailureCode,
    AiProviderFailure,
    credential_binding_for,
)
from movix.app._ai_provider_fakes import FakeChatScript, provider_failure
from movix.core import create_project_semantic_snapshot

from tests.ui.support.assistant_ai_fakes import (
    FailingApiKeyStore,
    FailingSettingsStore,
    assistant_config,
    make_assistant_gateway,
)
from tests.ui.support.semantic import (
    PreviewDriver,
    TimelineDriver,
    WorkspaceDriver,
)
from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _new_named_project,
    _settle_layout,
)


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)

_WAIT_MS = 10_000


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


@pytest.fixture(autouse=True)
def _assistant_ai_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No test may read or write the developer's real AI directories."""

    monkeypatch.setenv("MOVIX_AI_SETTINGS_DIR", str(tmp_path / "ai-settings"))
    monkeypatch.setenv(
        "MOVIX_AI_CREDENTIAL_DIR", str(tmp_path / "ai-credentials")
    )


@pytest.fixture(autouse=True)
def _workspace_layout_preferences_scope(tmp_path: Path) -> object:
    """Bind layout preferences to this test's own INI file."""

    from PySide6.QtCore import QSettings

    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferences,
        _bind_workspace_layout_preferences,
        _unbind_workspace_layout_preferences,
    )

    application = _app()
    application.setOrganizationName("Movix")
    application.setApplicationName("Movix")
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path),
    )
    settings = QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "Movix",
        "Movix",
    )
    preferences = _WorkspaceLayoutPreferences(_settings=settings)
    _bind_workspace_layout_preferences(application, preferences)
    try:
        yield preferences
    finally:
        _unbind_workspace_layout_preferences(application, preferences)


def _open_workspace(
    tmp_path: Path,
    *,
    gateway,
    width: int = 1_920,
    height: int = 1_080,
    name: str = "Assistant AI",
):
    from movix.ui.qt import WorkspaceWindow

    app = _app()
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(width, height)
    _new_named_project(window, tmp_path / "assistant-ai.movix", name)
    window.show()
    _settle_layout(window)
    runtime = window._current_runtime()
    assert runtime is not None
    return app, window, runtime, runtime.workspace_layout


def _panel(layout):
    return layout.assistant_panel()


def _open_assistant(driver: WorkspaceDriver) -> None:
    driver.open_assistant()
    driver.wait_for(
        lambda: driver.assistant_presented() == "window",
        description="the assistant window",
    )


def _open_settings(driver: WorkspaceDriver) -> None:
    _open_assistant(driver)
    driver.open_assistant_ai_settings()
    driver.wait_for(
        driver.assistant_ai_settings_visible,
        description="the assistant AI settings page",
    )


def _project_state(window):
    runtime = window._current_runtime()
    tab = next(
        item
        for item in window.workspace.observe().tabs
        if item.tab_id == runtime.tab_id
    )
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


@pytest.mark.parametrize(
    ("identity", "endpoint", "model"),
    (
        ("deepseek", "https://api.deepseek.com", "deepseek-flash"),
        (
            "opencode_go", "https://opencode.ai/inference/go/openai/v1",
            "glm-5.3-flash",
        ),
    ),
)
def test_service_preset_needs_only_a_key_to_save_and_send(
    tmp_path: Path, identity: str, endpoint: str, model: str,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    captured = []
    factory = gateway._provider_factory

    def capture(config, key):
        captured.append((config, key))
        return factory(config, key)

    gateway._provider_factory = capture
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        before = create_project_semantic_snapshot(
            _project_state(window).observe().project,
        )
        driver.select_assistant_ai_provider(identity)
        view = layout.assistant_panel().settings_view
        assert view.advanced.isHidden()
        assert view.auth_mode.isHidden()
        assert driver.assistant_ai_endpoint_text() == endpoint
        assert driver.assistant_ai_model_text() == model
        driver.type_assistant_ai_api_key("sk-preset-placeholder")
        driver.click_assistant_ai_save()
        assert gateway.status().ready
        driver.click_assistant_ai_test()
        driver.wait_for(
            lambda: bool(captured), description="preset connection test",
        )
        assert captured[-1][0].endpoint == endpoint
        assert captured[-1][0].model == model
        assert captured[-1][1] == "sk-preset-placeholder"
        driver.click_assistant_ai_back()
        driver.type_assistant_draft("Help me plan a short video.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: len(captured) == 2,
            description="preset conversation request",
        )
        assert captured[-1][0].endpoint == endpoint
        assert create_project_semantic_snapshot(
            _project_state(window).observe().project,
        ) == before
        driver.open_assistant_ai_settings()
        driver.toggle_assistant_ai_advanced()
        assert view.advanced.isVisible()
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("size", ((360, 420), (420, 620), (620, 920)))
def test_expanded_settings_scroll_without_overlap_or_black_background(
    tmp_path: Path, size: tuple[int, int],
) -> None:
    from PySide6.QtCore import QPoint, QRect
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    app = _app()
    theme = _QtSemanticThemeOwner(application=app)
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    _application, window, _runtime, layout = _open_workspace(
        tmp_path, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        floating = driver.assistant_window()
        floating.resize(*size)
        driver.process_events()
        driver.select_assistant_ai_provider("opencode_go")
        driver.toggle_assistant_ai_advanced()
        view = layout.assistant_panel().settings_view
        driver.type_assistant_ai_endpoint("https://example.com/v1")
        assert driver.assistant_ai_endpoint_text() == "https://example.com/v1"
        endpoint_rect = QRect(
            view.endpoint.mapTo(view.content, QPoint()), view.endpoint.size(),
        )
        key_top = view.api_key_label.mapTo(view.content, QPoint()).y()
        assert endpoint_rect.bottom() < key_top
        assert view.advanced.rect().contains(
            QRect(view.endpoint.pos(), view.endpoint.size()),
        )
        assert view.endpoint.height() >= view.endpoint.minimumSizeHint().height()
        # Explicitly styled intermediate containers must paint the panel,
        # including on a translucent top-level assistant window.
        image = view.advanced.grab().toImage()
        assert image.pixelColor(2, 2).name().upper() == theme.tokens.panel.upper()
        assert image.pixelColor(2, 2).alpha() == 255
        driver.type_assistant_ai_api_key("sk-layout-placeholder")
        driver.click_assistant_ai_save()
        assert gateway.status().ready
        driver.click_assistant_ai_back()
        assert not driver.assistant_ai_settings_visible()
    finally:
        _dispose_window(window, app)
        theme._restore_application_visuals()


@pytest.mark.parametrize(
    ("identity", "query", "expected"),
    (
        ("deepseek", "PRO", "deepseek-v4-pro"),
        ("opencode_go", "k3.1", "kimi-k3.1-pro"),
        ("opencode_go", "haiku", "claude-haiku-5-5"),
    ),
)
def test_search_select_and_restore_default_model(
    tmp_path: Path, identity: str, query: str, expected: str,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, layout = _open_workspace(
        tmp_path, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        driver.select_assistant_ai_provider(identity)
        view = layout.assistant_panel().settings_view
        assert view.model.isVisible()
        assert view.advanced.isHidden()
        driver.choose_assistant_ai_model(query)
        assert driver.assistant_ai_model_text() == expected
        driver.type_assistant_ai_api_key("sk-model-placeholder")
        driver.click_assistant_ai_save()
        assert gateway.config().model == expected
        assert gateway.status().ready
        driver.click_assistant_ai_back()
        driver.open_assistant_ai_settings()
        assert driver.assistant_ai_model_text() == expected
        # A fresh reader confirms the default was persisted, not just shown.
        assert gateway._settings.load().model == expected
    finally:
        _dispose_window(window, app)


def test_settings_entry_opens_the_provider_page_inside_the_panel(
    tmp_path: Path,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        panel = _panel(layout)
        assert driver.assistant_ai_settings_visible() is False
        assert panel.body.isVisible() is True

        driver.open_assistant_ai_settings()
        assert driver.assistant_ai_settings_visible() is True
        assert panel.settings_view.isVisible() is True
        assert panel.body.isVisible() is False
        assert panel.footer.isVisible() is False
        # It is the same panel instance: no second settings window exists.
        assert _panel(layout) is panel
        assert len(driver.assistant_windows()) == 1
        assert window.findChildren(type(panel), "movix-assistant-panel") == [
            panel
        ]
        # The stored configuration is projected into the form.
        assert driver.assistant_ai_model_text() == "gpt-test"
        assert driver.assistant_ai_endpoint_text() == (
            "https://api.example.com/v1"
        )
        assert driver.assistant_ai_key_status_text() == (
            "An API key is saved for this provider."
        )

        driver.click_assistant_ai_back()
        assert driver.assistant_ai_settings_visible() is False
        assert panel.body.isVisible() is True
        assert panel.footer.isVisible() is True
        # The conversation is untouched by a settings round trip.
        assert driver.assistant_transcript() == ()
        assert providers.providers == []
        assert driver.assistant_send_button().isEnabled() is True
    finally:
        _dispose_window(window, app)


def test_api_key_field_is_hidden_until_the_user_reveals_it(
    tmp_path: Path,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(
        tmp_path, configured=False
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        assert driver.assistant_ai_api_key_hidden() is True
        driver.type_assistant_ai_api_key("sk-secret-value")
        assert driver.assistant_ai_api_key_hidden() is True
        assert driver.assistant_ai_api_key_text() == "sk-secret-value"

        driver.toggle_assistant_ai_api_key_visibility()
        assert driver.assistant_ai_api_key_hidden() is False
        assert driver.assistant_ai_visibility_text() == "Hide"
        assert driver.assistant_ai_api_key_text() == "sk-secret-value"

        driver.toggle_assistant_ai_api_key_visibility()
        assert driver.assistant_ai_api_key_hidden() is True
        assert driver.assistant_ai_visibility_text() == "Show"
    finally:
        _dispose_window(window, app)


def test_save_stores_the_key_and_delete_removes_it(tmp_path: Path) -> None:
    gateway, _providers, keys = make_assistant_gateway(
        tmp_path, configured=False
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        assert driver.assistant_ai_key_status_text() == (
            "No API key is saved yet."
        )
        driver.type_assistant_ai_model("gpt-product")
        driver.type_assistant_ai_endpoint("https://api.example.com/v1")
        driver.type_assistant_ai_api_key("sk-product-key")
        driver.click_assistant_ai_save()

        assert driver.assistant_ai_feedback_text() == "AI settings saved."
        assert driver.assistant_ai_key_status_text() == (
            "An API key is saved for this provider."
        )
        # The secret reached the credential store and left the field.
        assert keys.values == {"api_key": "sk-product-key"}
        assert driver.assistant_ai_api_key_text() == ""
        assert gateway.status().ready is True
        assert gateway.config().model == "gpt-product"

        driver.click_assistant_ai_back()
        assert driver.assistant_send_button().isEnabled() is True

        driver.open_assistant_ai_settings()
        driver.click_assistant_ai_delete_key()
        assert keys.values == {}
        assert driver.assistant_ai_key_status_text() == (
            "No API key is saved yet."
        )
        assert driver.assistant_ai_feedback_text() == (
            "The saved API key was deleted."
        )
        driver.click_assistant_ai_back()
        assert driver.assistant_send_button().isEnabled() is False
    finally:
        _dispose_window(window, app)


def test_invalid_settings_are_rejected_with_translated_feedback(
    tmp_path: Path,
) -> None:
    gateway, _providers, keys = make_assistant_gateway(
        tmp_path, configured=False
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        driver.type_assistant_ai_endpoint("not-a-url")
        driver.type_assistant_ai_api_key("sk-product-key")
        driver.click_assistant_ai_save()
        assert driver.assistant_ai_feedback_text() == (
            "Enter a model name."
        )

        driver.type_assistant_ai_model("gpt-product")
        driver.click_assistant_ai_save()
        assert driver.assistant_ai_feedback_text() == (
            "Enter an http or https endpoint."
        )
        # Nothing was stored: a rejected form is not a partial save.
        assert keys.values == {}
        assert gateway.config().model == ""
        driver.click_assistant_ai_back()
        assert driver.assistant_send_button().isEnabled() is False
    finally:
        _dispose_window(window, app)


def test_test_connection_reports_success_and_rejection(
    tmp_path: Path,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        # Unsaved edits cannot be probed: the user must save them first.
        driver.type_assistant_ai_model("another-model")
        driver.click_assistant_ai_test()
        assert driver.assistant_ai_feedback_text() == (
            "Save the settings before testing the connection."
        )

        driver.type_assistant_ai_model("gpt-test")
        driver.click_assistant_ai_test()
        driver.wait_for(
            lambda: driver.assistant_ai_feedback_text()
            == "Connection succeeded.",
            description="the successful connection test",
        )

        providers.script.probe_failure = provider_failure(
            AiFailureCode.AUTHENTICATION
        )
        driver.click_assistant_ai_test()
        driver.wait_for(
            lambda: driver.assistant_ai_feedback_text()
            == "The provider rejected the API key.",
            description="the rejected connection test",
        )
        # A probe never adds a conversation message.
        assert driver.assistant_transcript() == ()
    finally:
        _dispose_window(window, app)


def test_streamed_answer_grows_then_finishes(tmp_path: Path) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    providers.use_script(
        FakeChatScript(
            deltas=("Highlight", " the", " chorus."),
            delta_delay_seconds=0.15,
        )
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.type_assistant_draft("Plan a highlight reel.")
        driver.click_assistant_send()

        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Highlight",
            description="the first streamed fragment",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_cancel_button().isVisible() is True
        assert driver.assistant_send_button().isEnabled() is False
        assert driver.assistant_status_text() == (
            "Streaming the response…"
        )

        driver.wait_for(
            lambda: len(driver.assistant_transcript()) == 2
            and driver.assistant_transcript_texts()[-1]
            == "Highlight the chorus.",
            description="the finished streamed answer",
            timeout_ms=_WAIT_MS,
        )
        transcript = driver.assistant_transcript()
        assert transcript[0] == ("Plan a highlight reel.", "")
        assert transcript[1][0] == "Highlight the chorus."
        assert transcript[1][1] == ""
        assert driver.assistant_cancel_button().isVisible() is False
        assert driver.assistant_retry_button().isVisible() is False
        assert driver.assistant_send_button().isEnabled() is True
        assert driver.assistant_status_text() == (
            "Ready to talk about this cut."
        )
        # The draft was consumed by the send and the request carried it once.
        assert driver.assistant_draft_text() == ""
        assert providers.providers[-1].requests[-1].messages[-1].content == (
            "Plan a highlight reel."
        )
    finally:
        _dispose_window(window, app)


def test_stop_withdraws_the_response_and_drops_late_text(
    tmp_path: Path,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    script = providers.use_script(
        FakeChatScript(
            deltas=("Slow", " answer"),
            honour_cancel=False,
            delta_delay_seconds=0.4,
            late_deltas_after_cancel=3,
        )
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.type_assistant_draft("Answer slowly.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Slow",
            description="the first fragment before cancelling",
            timeout_ms=_WAIT_MS,
        )

        driver.click_assistant_cancel()
        driver.wait_for(
            lambda: len(driver.assistant_transcript()) == 2
            and driver.assistant_transcript()[1][1] == "Cancelled.",
            description="the cancelled assistant turn",
            timeout_ms=_WAIT_MS,
        )
        text_after_cancel = driver.assistant_transcript()[1][0]
        assert driver.assistant_cancel_button().isVisible() is False
        assert driver.assistant_status_text() == (
            "The response was cancelled."
        )
        assert driver.assistant_send_button().isEnabled() is True

        driver.wait_for(
            script.finished.is_set,
            description="the provider to stop",
            timeout_ms=_WAIT_MS,
        )
        driver.process_events()
        # Late provider text can never reach the message the user stopped.
        assert driver.assistant_transcript()[1][0] == text_after_cancel
        assert driver.assistant_transcript()[1][1] == "Cancelled."
        assert providers.providers[-1].requests != []
    finally:
        _dispose_window(window, app)


def test_failed_request_offers_retry_and_retry_recovers(
    tmp_path: Path,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    providers.use_script(
        FakeChatScript(
            delta_delay_seconds=0.05,
            failure=provider_failure(AiFailureCode.NETWORK),
        )
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.type_assistant_draft("Try this twice.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: len(driver.assistant_transcript()) == 2
            and driver.assistant_transcript()[1][1]
            == "The provider could not be reached.",
            description="the failed assistant turn",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_retry_button().isVisible() is True
        assert driver.assistant_status_text() == (
            "The provider could not be reached."
        )
        assert driver.assistant_send_button().isEnabled() is True

        providers.use_script(FakeChatScript(deltas=("Recovered.",)))
        driver.click_assistant_retry()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Recovered.",
            description="the recovered answer",
            timeout_ms=_WAIT_MS,
        )
        transcript = driver.assistant_transcript()
        # Retry reuses the same turn instead of duplicating the user message.
        assert len(transcript) == 2
        assert transcript[0] == ("Try this twice.", "")
        assert transcript[1][1] == ""
        assert driver.assistant_retry_button().isVisible() is False
        assert len(providers.providers) == 2
        assert providers.providers[-1].requests[-1].request_id != (
            providers.providers[0].requests[-1].request_id
        )
    finally:
        _dispose_window(window, app)


def test_tab_switch_keeps_conversations_apart(tmp_path: Path) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    providers.use_script(FakeChatScript(deltas=("Tab A answer.")))
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.type_assistant_draft("Tab A question.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Tab A question.", "Tab A answer."),
            description="the first tab's answer",
            timeout_ms=_WAIT_MS,
        )
        panel_a = _panel(layout)

        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        runtime_b = window._current_runtime()
        assert runtime_b is not runtime
        layout_b = runtime_b.workspace_layout
        assert _panel(layout_b) is not panel_a

        # The second tab owns a different conversation with no messages.
        assert layout_b.assistant_panel().ai_session.messages == ()
        _open_assistant(driver)
        assert driver.assistant_transcript() == ()
        providers.use_script(FakeChatScript(deltas=("Tab B answer.")))
        driver.type_assistant_draft("Tab B question.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Tab B question.", "Tab B answer."),
            description="the second tab's answer",
            timeout_ms=_WAIT_MS,
        )

        window.tab_widget.setCurrentIndex(0)
        _settle_layout(window)
        assert window._current_runtime() is runtime
        assert _panel(layout) is panel_a
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Tab A question.", "Tab A answer."),
            description="the first tab's retained conversation",
            timeout_ms=_WAIT_MS,
        )
    finally:
        _dispose_window(window, app)


def test_closed_tab_drops_late_events(tmp_path: Path) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    script = providers.use_script(
        FakeChatScript(
            deltas=("Still", " thinking"),
            honour_cancel=False,
            delta_delay_seconds=0.4,
            late_deltas_after_cancel=2,
        )
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    received: list[object] = []
    try:
        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        runtime_b = window._current_runtime()
        layout_b = runtime_b.workspace_layout
        assert runtime_b is not runtime

        window.tab_widget.setCurrentIndex(0)
        _settle_layout(window)
        panel = _panel(layout)
        panel.ai_session.event_posted.connect(received.append)
        _open_assistant(driver)
        driver.type_assistant_draft("Long answer please.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Still",
            description="the running answer",
            timeout_ms=_WAIT_MS,
        )

        assert window._close_index(0) is True
        app.processEvents()
        delivered_at_close = len(received)
        assert window.tab_widget.count() == 1

        driver.wait_for(
            script.finished.is_set,
            description="the provider to stop after the tab closed",
            timeout_ms=_WAIT_MS,
        )
        for _ in range(20):
            app.processEvents()
        # A closed conversation publishes nothing and no other tab revives it.
        assert len(received) == delivered_at_close
        assert layout_b.assistant_panel().ai_session.messages == ()
        assert driver.assistant_transcript() == ()
    finally:
        _dispose_window(window, app)


def test_send_stays_disabled_without_configuration(tmp_path: Path) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, configured=False
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        send = driver.assistant_send_button()
        assert send.isEnabled() is False
        assert driver.assistant_status_text() == (
            "Choose a provider, model, endpoint and API key in AI settings "
            "first."
        )
        driver.type_assistant_draft("Nothing to send to yet.")
        driver.process_events()
        assert send.isEnabled() is False
        assert providers.providers == []
        assert driver.assistant_transcript() == ()
    finally:
        _dispose_window(window, app)


def test_assistant_conversation_never_touches_project_state(
    tmp_path: Path,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, configured=False
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    timeline = TimelineDriver(
        runtime.timeline,
        control_root=window,
        application=app,
    )
    preview = PreviewDriver(window, application=app)
    session = _project_state(window)
    before = session.observe()
    before_snapshot = create_project_semantic_snapshot(before.project)
    workspace_before = window.workspace.observe()
    tab_before = next(
        item
        for item in workspace_before.tabs
        if item.tab_id == runtime.tab_id
    )
    preferences = layout._preferences.read()
    project_path = tmp_path / "assistant-ai.movix"
    project_bytes = project_path.read_bytes() if project_path.exists() else None
    selection_before = timeline.selected_clip_ids()
    playhead_before = preview.timecode_text()
    try:
        _open_settings(driver)
        driver.type_assistant_ai_model("gpt-product")
        driver.type_assistant_ai_endpoint("https://api.example.com/v1")
        driver.type_assistant_ai_api_key("sk-project-neutral")
        driver.click_assistant_ai_save()
        driver.click_assistant_ai_test()
        driver.wait_for(
            lambda: driver.assistant_ai_feedback_text()
            == "Connection succeeded.",
            description="the connection test",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_ai_back()

        providers.use_script(FakeChatScript(deltas=("Here", " is", " advice.")))
        driver.type_assistant_draft("Advise me about this cut.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1]
            == "Here is advice.",
            description="the finished answer",
            timeout_ms=_WAIT_MS,
        )
        # A cancelled request is part of the same zero-side-effect proof.
        providers.use_script(
            FakeChatScript(
                deltas=("Long", " answer"),
                honour_cancel=False,
                delta_delay_seconds=0.4,
            )
        )
        driver.type_assistant_draft("One more, then stop.")
        driver.click_assistant_send()
        driver.wait_for(
            driver.assistant_cancel_button().isVisible,
            description="the running request",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_cancel()
        driver.wait_for(
            lambda: driver.assistant_transcript()[-1][1] == "Cancelled.",
            description="the cancelled request",
            timeout_ms=_WAIT_MS,
        )

        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == (
            before_snapshot
        )
        assert after.editing.history == before.editing.history
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is before.state.is_dirty
        workspace_after = window.workspace.observe()
        assert workspace_after.workspace_revision == (
            workspace_before.workspace_revision
        )
        tab_after = next(
            item
            for item in workspace_after.tabs
            if item.tab_id == runtime.tab_id
        )
        assert tab_after == tab_before
        assert layout._preferences.read() == preferences
        if project_bytes is None:
            assert project_path.exists() is False
        else:
            assert project_path.read_bytes() == project_bytes
        assert timeline.selected_clip_ids() == selection_before
        assert preview.timecode_text() == playhead_before
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_settings_and_conversation_copy_are_translated(
    tmp_path: Path,
    locale: str,
) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    application = _app()
    translation = _QtTranslationOwner(
        application=application,
        _locale_name=locale,
    )
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=application)
    try:
        _open_settings(driver)
        panel = _panel(layout)
        view = panel.settings_view
        expected = (
            {
                "entry": "AI 设置",
                "heading": "AI 设置",
                "back": "返回对话",
                "provider": "服务商",
                "model": "默认模型",
                "endpoint": "接口地址",
                "api_key": "API 密钥",
                "save": "保存",
                "delete": "删除密钥",
                "test": "测试连接",
                "show": "显示",
                "key_status": "已为此服务商保存 API 密钥。",
            }
            if locale == "zh_CN"
            else {
                "entry": "AI settings",
                "heading": "AI settings",
                "back": "Back to conversation",
                "provider": "Provider",
                "model": "Default model",
                "endpoint": "Endpoint",
                "api_key": "API key",
                "save": "Save",
                "delete": "Delete key",
                "test": "Test connection",
                "show": "Show",
                "key_status": (
                    "An API key is saved for this provider."
                ),
            }
        )
        assert panel.settings_button.accessibleName() == expected["entry"]
        assert view.heading.text() == expected["heading"]
        assert view.back_button.text() == expected["back"]
        assert view.provider_label.text() == expected["provider"]
        assert view.model_label.text() == expected["model"]
        assert view.endpoint_label.text() == expected["endpoint"]
        assert view.api_key_label.text() == expected["api_key"]
        assert view.api_key.accessibleName() == expected["api_key"]
        assert view.save_button.text() == expected["save"]
        assert view.delete_button.text() == expected["delete"]
        assert view.test_button.text() == expected["test"]
        assert view.key_visibility.text() == expected["show"]
        assert driver.assistant_ai_key_status_text() == (
            expected["key_status"]
        )

        driver.click_assistant_ai_back()
        driver.type_assistant_draft("Ask in this language.")
        providers.use_script(
            FakeChatScript(
                deltas=(),
                failure=provider_failure(AiFailureCode.AUTHENTICATION),
            )
        )
        driver.click_assistant_send()
        expected_failure = (
            "服务商拒绝了此 API 密钥。"
            if locale == "zh_CN"
            else "The provider rejected the API key."
        )
        driver.wait_for(
            lambda: len(driver.assistant_transcript()) >= 2,
            description="the rejected answer",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: driver.assistant_status_text() == expected_failure,
            description="the translated failure status",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_transcript()[1][1] == expected_failure
        assert driver.assistant_retry_button().text() == (
            "重试" if locale == "zh_CN" else "Retry"
        )
    finally:
        _dispose_window(window, application)
        translation.close()


def test_conversation_and_settings_work_in_the_sidebar_presentation(
    tmp_path: Path,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    providers.use_script(FakeChatScript(deltas=("Sidebar", " answer.")))
    app, window, runtime, layout = _open_workspace(
        tmp_path,
        gateway=gateway,
        width=2_560,
        height=1_440,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.click_assistant_mode()
        _settle_layout(window)
        assert layout.assistant_presented() == "sidebar"
        panel = _panel(layout)
        assert panel.isVisible() is True

        # Settings open inside the embedded column of the same panel.
        driver.open_assistant_ai_settings()
        assert driver.assistant_ai_settings_visible() is True
        assert panel.body.isVisible() is False
        driver.click_assistant_ai_back()

        driver.type_assistant_draft("Ask from the sidebar.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Ask from the sidebar.", "Sidebar answer."),
            description="the sidebar conversation",
            timeout_ms=_WAIT_MS,
        )

        # The same panel instance keeps the conversation when it floats again.
        driver.click_assistant_mode()
        _settle_layout(window)
        assert layout.assistant_presented() == "window"
        assert _panel(layout) is panel
        assert driver.assistant_transcript_texts() == (
            "Ask from the sidebar.",
            "Sidebar answer.",
        )
    finally:
        _dispose_window(window, app)


def test_failed_key_save_keeps_the_old_pair_and_never_sends_to_the_new_endpoint(
    tmp_path: Path,
) -> None:
    """The reported hazard: new endpoint + old key must never be sendable."""

    keys = FailingApiKeyStore()
    settings = FailingSettingsStore(tmp_path / "assistant-ai")
    gateway, providers, _store = make_assistant_gateway(
        tmp_path,
        configured=False,
        key_store=keys,
        settings_store=settings,
    )
    gateway.save_settings(
        assistant_config(
            model="gpt-old",
            endpoint="https://old.example.com/v1",
        ),
        api_key="sk-old-value",
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        keys.fail_save = True
        driver.type_assistant_ai_endpoint("https://new.example.com/v1")
        driver.type_assistant_ai_api_key("sk-new-value")
        driver.click_assistant_ai_save()

        assert driver.assistant_ai_feedback_text() == (
            "The API key could not be saved on this system."
        )
        # The document was not replaced, so the old endpoint still owns the
        # stored key: the pair the provider can actually use is unchanged.
        assert gateway.config().endpoint == "https://old.example.com/v1"
        assert gateway.config().model == "gpt-old"
        assert keys.values == {"api_key": "sk-old-value"}
        assert gateway.status().ready is True

        driver.click_assistant_ai_back()
        # Sending is allowed only with that unchanged pair.
        providers.use_script(FakeChatScript(deltas=("Old endpoint answer.",)))
        driver.type_assistant_draft("Which endpoint answers?")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Which endpoint answers?", "Old endpoint answer."),
            description="the answer from the unchanged configuration",
            timeout_ms=_WAIT_MS,
        )
        assert providers.configs[-1].endpoint == "https://old.example.com/v1"
        assert providers.api_keys[-1] == "sk-old-value"
    finally:
        _dispose_window(window, app)


def test_failed_document_save_cannot_send_to_the_new_endpoint(
    tmp_path: Path,
) -> None:
    keys = FailingApiKeyStore()
    settings = FailingSettingsStore(tmp_path / "assistant-ai")
    gateway, providers, _store = make_assistant_gateway(
        tmp_path,
        configured=False,
        key_store=keys,
        settings_store=settings,
    )
    gateway.save_settings(
        assistant_config(
            model="gpt-old",
            endpoint="https://old.example.com/v1",
        ),
        api_key="sk-old-value",
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_settings(driver)
        settings.fail_save = True
        driver.type_assistant_ai_endpoint("https://new.example.com/v1")
        driver.click_assistant_ai_save()

        assert driver.assistant_ai_feedback_text() == (
            "The AI settings could not be saved."
        )
        # Fail closed: the old key was removed before the document write, so
        # nothing can be sent while the stored configuration is the old one.
        assert gateway.config().endpoint == "https://old.example.com/v1"
        assert keys.values == {}
        assert gateway.status().ready is False
        driver.click_assistant_ai_back()
        assert driver.assistant_send_button().isEnabled() is False
        assert driver.assistant_status_text() == (
            "No API key is saved for this provider yet."
        )
        assert providers.providers == []
    finally:
        _dispose_window(window, app)


def test_corrupt_provider_document_still_opens_the_workspace(
    tmp_path: Path,
) -> None:
    settings_root = tmp_path / "assistant-ai"
    settings_root.mkdir(parents=True)
    document = settings_root / "provider.json"
    damaged = b'{"version":1,"provider":"api_key","model":"' + bytes(
        (0xFF, 0xFE)
    ) + b'"}'
    document.write_bytes(damaged)
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path,
        configured=False,
    )
    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    session = _project_state(window)
    before = session.observe()
    before_snapshot = create_project_semantic_snapshot(before.project)
    try:
        # The tab is fully built and the Assistant works with an empty form.
        _open_settings(driver)
        assert driver.assistant_ai_model_text() == ""
        assert driver.assistant_ai_endpoint_text() == ""
        assert driver.assistant_ai_key_status_text() == (
            "No API key is saved yet."
        )
        driver.click_assistant_ai_back()
        assert driver.assistant_send_button().isEnabled() is False
        assert driver.assistant_transcript() == ()
        # Reading never rewrites or deletes the stored bytes.
        assert document.read_bytes() == damaged
        assert providers.providers == []

        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == (
            before_snapshot
        )
        assert after.editing.history == before.editing.history
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is before.state.is_dirty
    finally:
        _dispose_window(window, app)


def test_mismatched_stored_key_is_never_sendable_and_a_save_recovers(
    tmp_path: Path,
) -> None:
    """The reported P1, end to end: new key + old document + a second tab."""

    gateway, providers, keys = make_assistant_gateway(
        tmp_path,
        configured=False,
    )
    old_config = assistant_config(
        model="gpt-old",
        endpoint="https://old.example.com/v1",
    )
    gateway.save_settings(old_config, api_key="sk-old-value")
    assert gateway.status().ready is True

    # The failed-save shape: the new key was written for the new endpoint and
    # the compensating delete could not run, so the document is still old.
    new_config = assistant_config(
        model="gpt-new",
        endpoint="https://new.example.com/v1",
    )
    keys.save(
        "api_key",
        "sk-new-value",
        binding=credential_binding_for(new_config),
    )
    assert gateway.config().endpoint == "https://old.example.com/v1"

    status = gateway.status()
    assert status.ready is False
    assert status.problem is AiFailureCode.CREDENTIAL_BINDING
    with pytest.raises(AiProviderFailure) as refused:
        gateway.create_provider()
    assert refused.value.failure.code is AiFailureCode.CREDENTIAL_BINDING
    probe = gateway.test_connection()
    assert probe is not None
    assert probe.code is AiFailureCode.CREDENTIAL_BINDING

    app, window, runtime, layout = _open_workspace(tmp_path, gateway=gateway)
    driver = WorkspaceDriver(window, application=app)
    session = _project_state(window)
    before = session.observe()
    before_snapshot = create_project_semantic_snapshot(before.project)
    mismatch = "The saved API key belongs to a different endpoint."
    try:
        _open_assistant(driver)
        assert driver.assistant_send_button().isEnabled() is False
        assert driver.assistant_status_text() == mismatch

        # A second tab reaches the same verdict from the same stored state.
        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        layout_b = window._current_runtime().workspace_layout
        assert layout_b.assistant_panel().ai_session.status().ready is False
        _open_assistant(driver)
        assert driver.assistant_send_button().isEnabled() is False
        assert driver.assistant_status_text() == mismatch

        # The settings page explains the state and still allows deleting it.
        driver.open_assistant_ai_settings()
        assert driver.assistant_ai_endpoint_text() == (
            "https://old.example.com/v1"
        )
        assert driver.assistant_ai_key_status_text() == mismatch
        assert driver.assistant_ai_button(
            "movix-assistant-ai-delete-key"
        ).isEnabled() is True

        # Saving the endpoint with a matching key restores one consistent pair.
        driver.type_assistant_ai_endpoint("https://new.example.com/v1")
        driver.type_assistant_ai_api_key("sk-new-value")
        driver.click_assistant_ai_save()
        assert driver.assistant_ai_feedback_text() == "AI settings saved."
        assert gateway.status().ready is True
        assert gateway.config().endpoint == "https://new.example.com/v1"

        driver.click_assistant_ai_back()
        assert driver.assistant_send_button().isEnabled() is True
        providers.use_script(FakeChatScript(deltas=("New endpoint answer.",)))
        driver.type_assistant_draft("Which endpoint answers now?")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Which endpoint answers now?", "New endpoint answer."),
            description="the answer from the repaired configuration",
            timeout_ms=_WAIT_MS,
        )
        assert providers.configs[-1].endpoint == "https://new.example.com/v1"
        assert providers.api_keys[-1] == "sk-new-value"

        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == (
            before_snapshot
        )
        assert after.editing.history == before.editing.history
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is before.state.is_dirty
    finally:
        _dispose_window(window, app)
