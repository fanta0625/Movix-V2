"""Assistant Asset read scope through the real Workspace controls.

The user picks one of three read scopes (no assets, the Media Panel selection,
all project assets), sees a pre-send data summary, and pressing Send authorizes
one request with a frozen metadata snapshot. These tests drive the real Media
Panel cards, the real scope combo, the real draft and the real Send / Stop /
Retry entries, and capture the actual provider request on the production
gateway seam.

They also pin the boundaries: only authorized Asset facts leave the device, no
path or credential is part of the payload, no probe or decode is started, a
running request never widens with a later selection, retry reuses its frozen
context, withdrawing the scope never re-sends old metadata, tabs stay isolated,
and the Project/history/dirty/revision/selection/playhead and project bytes are
untouched.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from movix.app._ai_assistant_identity import ASSISTANT_IDENTITY
from movix.app._ai_provider import (
    AiChatRole,
    AiFailureCode,
)
from movix.app._ai_provider_fakes import (
    FakeChatScript,
    provider_failure,
)
from movix.core import (
    Asset,
    AssetUserMetadata,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    StreamKind,
    Time,
    VideoStream,
    create_project_semantic_snapshot,
)

from tests.core.support import local_media_target, make_empty_project
from tests.preflight.expected_media_support import expected_media_baseline
from tests.ui.support.assistant_ai_fakes import make_assistant_gateway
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

_WAIT_MS = 15_000
_ENDPOINT = "https://api.example.com/v1"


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
    monkeypatch.setenv("MOVIX_AI_SETTINGS_DIR", str(tmp_path / "ai-settings"))
    monkeypatch.setenv(
        "MOVIX_AI_CREDENTIAL_DIR", str(tmp_path / "ai-credentials")
    )


@pytest.fixture(autouse=True)
def _workspace_layout_preferences_scope(tmp_path: Path) -> object:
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


def _asset(
    asset_id: str,
    path: Path,
    *,
    display_name: str,
    tags: tuple[str, ...] = (),
    notes: str | None = None,
    baseline=None,
) -> Asset:
    return Asset(
        id=asset_id,
        name=f"{asset_id}.mov",
        semantic_media_target=local_media_target(str(path.resolve())),
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds("12.48"),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            AudioStream(
                id=f"{asset_id}-audio",
                duration=Time.seconds("12.48"),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 12),
            ),
        ),
        confirmed_stream_ids=None,
        user_metadata=AssetUserMetadata(
            display_name=display_name,
            notes=notes,
            tags=tags,
        ),
    )


def _project_file(tmp_path: Path, assets) -> Path:
    project = make_empty_project(
        name="assistant-context",
        project_id="project-assistant-context",
    )
    for asset in assets:
        project.add_asset(
            asset_id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            expected_media_baseline=asset.expected_media_baseline,
            streams=asset.streams,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            user_metadata=asset.user_metadata,
            validation=asset.validation,
        )
    path = tmp_path / "assistant-context.movix"
    project.save_json(path)
    return path


def _install_observation(
    monkeypatch: pytest.MonkeyPatch,
    baseline,
    calls: list[str],
) -> None:
    import movix.media.observation_owner as observation_owner
    from movix.media import AssetObservedMedia

    def observe(asset_id, _target, *, location, **_kwargs):
        calls.append(asset_id)
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe,
    )


def _fixture_assets(
    tmp_path: Path,
    *,
    count: int = 3,
    notes: int = 0,
    unprobed: bool = False,
):
    baseline = expected_media_baseline()
    names = ("Alpha clip", "Bravo clip", "Charlie clip", "Delta clip")
    assets = []
    planned = count + (1 if unprobed else 0)
    for index in range(planned):
        is_unprobed = unprobed and index == planned - 1
        asset_id = (
            "asset-unprobed"
            if is_unprobed
            else (
                ("asset-alpha", "asset-bravo", "asset-charlie")[index]
                if index < 3
                else f"asset-{index:02d}"
            )
        )
        path = tmp_path / f"{asset_id}.mov"
        path.write_bytes(b"media")
        if is_unprobed:
            from movix.core import MediaValidationRecord, VideoFrameRateMode

            assets.append(
                Asset(
                    id=asset_id,
                    name="unprobed.mov",
                    semantic_media_target=local_media_target(
                        str(path.resolve())
                    ),
                    streams=(
                        VideoStream(
                            id="asset-unprobed-video",
                            frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                        ),
                    ),
                    confirmed_stream_ids=None,
                    user_metadata=AssetUserMetadata(
                        display_name="Unprobed clip"
                    ),
                    validation=MediaValidationRecord.pending(),
                )
            )
            continue
        notes_text = None if notes == 0 else "n" * notes
        assets.append(
            _asset(
                asset_id,
                path,
                display_name=(
                    names[index]
                    if index < len(names)
                    else f"Clip {index}"
                ),
                tags=("beach",),
                notes=notes_text,
                baseline=baseline,
            )
        )
    return tuple(assets), baseline


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    gateway,
    count: int = 3,
    notes: int = 0,
    unprobed: bool = False,
    calls: list[str] | None = None,
):
    from movix.ui.qt import WorkspaceWindow

    if calls is None:
        calls = []
    assets, baseline = _fixture_assets(
        tmp_path, count=count, notes=notes, unprobed=unprobed
    )
    _install_observation(monkeypatch, baseline, calls)
    source = _project_file(tmp_path, assets)
    app = _app()
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_600, 1_000)
    window.show()
    assert window.open_project(source) is not None
    _settle_layout(window)
    runtime = window._current_runtime()
    assert runtime is not None
    return app, window, runtime, source, tuple(assets), calls


def _panel(layout):
    return layout.assistant_panel()


def _open_assistant(driver: WorkspaceDriver) -> None:
    driver.open_assistant()
    driver.wait_for(
        lambda: driver.assistant_presented() == "window",
        description="the assistant window",
    )


def _select_assets(driver: WorkspaceDriver, asset_ids: tuple[str, ...]) -> None:
    panel = driver.media_panel()
    panel.select_asset(asset_ids[0])
    for asset_id in asset_ids[1:]:
        panel.toggle_asset_selection(asset_id)


def _send(driver: WorkspaceDriver, text: str) -> None:
    driver.type_assistant_draft(text)
    driver.click_assistant_send()


def _request(providers, index: int = -1):
    driver_providers = providers.providers
    if not driver_providers:
        raise AssertionError("no provider request was made")
    return driver_providers[index].requests[-1]


def _system_prompt(request) -> str:
    turns = [
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    ]
    assert len(turns) <= 1
    return "" if not turns else turns[0]


def _context_payload(prompt: str) -> dict:
    marker = "AUTHORIZED ASSET CONTEXT (JSON, movix.ai.asset-context.v1):\n"
    assert marker in prompt
    return json.loads(prompt.split(marker, 1)[1])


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


def _snapshot_baseline(window, source: Path, layout) -> dict:
    session = _project_state(window)
    state = session.observe()
    workspace = window.workspace.observe()
    runtime = window._current_runtime()
    tab = next(
        item for item in workspace.tabs if item.tab_id == runtime.tab_id
    )
    return {
        "snapshot": create_project_semantic_snapshot(state.project),
        "history": state.editing.history,
        "revision": state.state.project_revision,
        "dirty": state.state.is_dirty,
        "workspace_revision": workspace.workspace_revision,
        "tab": tab,
        "bytes": source.read_bytes(),
        "selection": TimelineDriver(
            runtime.timeline, control_root=window, application=_app()
        ).selected_clip_ids(),
        "playhead": PreviewDriver(window, application=_app()).timecode_text(),
        "preferences": layout._preferences.read(),
    }


def _assert_same_baseline(window, source: Path, layout, before: dict) -> None:
    after = _snapshot_baseline(window, source, layout)
    for key, value in before.items():
        assert after[key] == value, key


def test_default_scope_keeps_plain_chat_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        assert driver.assistant_asset_scope() == "none"
        # Opening a project selects its first Asset, but the default read
        # scope stays "no assets": nothing is attached until the user says so.
        assert driver.assistant_asset_scope_labels() == (
            "No assets",
            "Selected assets (1)",
            "All project assets (3)",
        )
        summary = driver.assistant_asset_summary_text()
        assert summary.startswith(
            "No assets are attached: Send sends only your message.\n"
        )
        assert "Suggest edits" in summary
        assert f"Sent to {_ENDPOINT}." in summary

        providers.use_script(FakeChatScript(deltas=("Plain", " advice.")))
        _send(driver, "Suggest a tighter opening.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Suggest a tighter opening.", "Plain advice."),
            description="the plain answer",
            timeout_ms=_WAIT_MS,
        )
        request = _request(providers)
        assert [message.role for message in request.messages] == [
            AiChatRole.SYSTEM,
            AiChatRole.USER,
        ]
        # Plain chat still knows it is the Movix Assistant; it simply carries
        # no authorized Asset payload.
        assert _system_prompt(request) == ASSISTANT_IDENTITY
        assert request.messages[-1].content == "Suggest a tighter opening."
    finally:
        _dispose_window(window, app)


def test_selection_scope_sends_only_the_authorized_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    layout = window._current_runtime().workspace_layout
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        driver.wait_for(
            lambda: driver.assistant_asset_scope_labels()[1]
            == "Selected assets (1)",
            description="the live Media Panel selection count",
        )
        summary = driver.assistant_asset_summary_text()
        assert "Assets attached: 1 (Media Panel selection)." in summary
        assert (
            "Selected assets are the cards selected in the Media Panel, "
            "not Timeline clips."
        ) in summary
        assert (
            "Fields sent: asset identifier, display name, duration, media "
            "type, stream details, tags and notes."
        ) in summary
        assert "Unknown technical values stay unknown." in summary
        assert f"Sent to {_ENDPOINT}." in summary
        assert (
            "No media files, thumbnails, audio or video are uploaded by Send, "
            "Rough cut or Suggest edits."
        ) in summary

        before = _snapshot_baseline(window, source, layout)
        providers.use_script(
            FakeChatScript(deltas=("Use Alpha first.",))
        )
        _send(
            driver,
            "Make a 30 second cut with the selected asset.",
        )
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Use Alpha first.",
            description="the context answer",
            timeout_ms=_WAIT_MS,
        )
        prompt = _system_prompt(_request(providers))
        assert "asset-alpha" in prompt
        assert "Alpha clip" in prompt
        assert "asset-bravo" not in prompt
        assert "Bravo clip" not in prompt
        assert str(tmp_path).replace("\\", "/") not in prompt
        assert "asset-alpha.mov" not in prompt
        assert "sk-test" not in prompt
        assert _request(providers).messages[-1].content == (
            "Make a 30 second cut with the selected asset."
        )
        _assert_same_baseline(window, source, layout, before)
    finally:
        _dispose_window(window, app)


def test_project_scope_carries_every_asset_and_starts_its_own_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        providers.use_script(FakeChatScript(deltas=("Selection answer.",)))
        _send(driver, "Selection question.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1]
            == "Selection answer.",
            description="the selection answer",
            timeout_ms=_WAIT_MS,
        )

        driver.select_assistant_asset_scope("project")
        assert (
            "Assets attached: 3 (all project assets)."
            in driver.assistant_asset_summary_text()
        )
        providers.use_script(FakeChatScript(deltas=("Project answer.",)))
        _send(driver, "Project question.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Project answer.",
            description="the project answer",
            timeout_ms=_WAIT_MS,
        )

        request = _request(providers)
        prompt = _system_prompt(request)
        for asset_id in ("asset-alpha", "asset-bravo", "asset-charlie"):
            assert asset_id in prompt
        # A new authorization epoch never carries the earlier scope's turns.
        assert [message.role for message in request.messages] == [
            AiChatRole.SYSTEM,
            AiChatRole.USER,
        ]
        assert request.messages[-1].content == "Project question."
    finally:
        _dispose_window(window, app)


def test_empty_selection_is_explained_and_never_sends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    message = (
        "Select at least one asset in the Media Panel, or choose No assets."
    )
    try:
        _open_assistant(driver)
        # A ctrl+click on the one selected card is the real way to reach an
        # empty Media Panel selection.
        driver.media_panel().toggle_asset_selection("asset-alpha")
        driver.wait_for(
            lambda: driver.assistant_asset_scope_labels()[1]
            == "Selected assets (0)",
            description="the cleared Media Panel selection",
        )
        driver.select_assistant_asset_scope("selection")
        assert driver.assistant_asset_summary_text().startswith(message)

        _send(driver, "Plan with nothing selected.")
        driver.wait_for(
            lambda: driver.assistant_status_text() == message,
            description="the empty selection explanation",
        )
        assert driver.assistant_transcript() == ()
        assert driver.assistant_draft_text() == (
            "Plan with nothing selected."
        )
        assert providers.providers == []

        # Selecting a card refreshes the same summary without a new request.
        _select_assets(driver, ("asset-bravo",))
        driver.wait_for(
            lambda: driver.assistant_asset_scope_labels()[1]
            == "Selected assets (1)",
            description="the refreshed selection count",
        )
        assert (
            "Assets attached: 1 (Media Panel selection)."
            in driver.assistant_asset_summary_text()
        )
        providers.use_script(FakeChatScript(deltas=("Now it works.",)))
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Now it works.",
            description="the answer after selecting an asset",
            timeout_ms=_WAIT_MS,
        )
        assert "asset-bravo" in _system_prompt(_request(providers))
    finally:
        _dispose_window(window, app)


def test_running_request_keeps_its_frozen_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    script = providers.use_script(
        FakeChatScript(
            deltas=("Slow", " answer"),
            delta_delay_seconds=0.25,
        )
    )
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        _send(driver, "Plan with the selected asset.")
        driver.wait_for(
            lambda: providers.providers
            and providers.providers[-1].requests != (),
            description="the captured request",
            timeout_ms=_WAIT_MS,
        )
        request = _request(providers)
        prompt = _system_prompt(request)

        _select_assets(driver, ("asset-bravo",))
        driver.wait_for(
            script.finished.is_set,
            description="the frozen request to finish",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Slow answer",
            description="the finished frozen request",
            timeout_ms=_WAIT_MS,
        )

        assert _system_prompt(request) == prompt
        assert _system_prompt(_request(providers)) == prompt
        assert "asset-alpha" in prompt
        assert "asset-bravo" not in prompt
        # The summary now describes what a *new* request would attach.
        assert (
            "Assets attached: 1 (Media Panel selection)."
            in driver.assistant_asset_summary_text()
        )
        providers.use_script(FakeChatScript(deltas=("New authorization.",)))
        _send(driver, "Now use Bravo.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1]
            == "New authorization.",
            description="the answer for the new authorization",
            timeout_ms=_WAIT_MS,
        )
        refreshed = _system_prompt(_request(providers))
        assert "asset-bravo" in refreshed
        assert "asset-alpha" not in refreshed
    finally:
        _dispose_window(window, app)


def test_retry_reuses_the_original_context_and_new_send_uses_the_new_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    providers.use_script(
        FakeChatScript(
            deltas=(),
            failure=provider_failure(AiFailureCode.NETWORK),
        )
    )
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        _send(driver, "Plan with Alpha.")
        driver.wait_for(
            lambda: len(driver.assistant_transcript()) == 2
            and driver.assistant_transcript()[1][1]
            == "The provider could not be reached.",
            description="the failed context request",
            timeout_ms=_WAIT_MS,
        )
        original_prompt = _system_prompt(_request(providers))
        assert "asset-alpha" in original_prompt

        # The user changes the selection before retrying: retry still owns the
        # authorization captured with the failed request.
        _select_assets(driver, ("asset-bravo",))
        providers.use_script(FakeChatScript(deltas=("Recovered.",)))
        driver.click_assistant_retry()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Recovered.",
            description="the recovered answer",
            timeout_ms=_WAIT_MS,
        )
        retry_prompt = _system_prompt(_request(providers))
        assert retry_prompt == original_prompt
        assert "asset-bravo" not in retry_prompt
        assert len(driver.assistant_transcript()) == 2

        providers.use_script(FakeChatScript(deltas=("Fresh.",)))
        _send(driver, "Now use Bravo instead.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Fresh.",
            description="the fresh answer",
            timeout_ms=_WAIT_MS,
        )
        fresh_prompt = _system_prompt(_request(providers))
        assert "asset-bravo" in fresh_prompt
        assert "asset-alpha" not in fresh_prompt
    finally:
        _dispose_window(window, app)


def test_withdrawing_the_scope_never_resends_old_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        providers.use_script(FakeChatScript(deltas=("Context answer.",)))
        _send(driver, "Use the selected asset.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Context answer.",
            description="the context answer",
            timeout_ms=_WAIT_MS,
        )

        driver.select_assistant_asset_scope("none")
        summary = driver.assistant_asset_summary_text()
        assert summary.startswith(
            "No assets are attached: Send sends only your message.\n"
        )
        assert "Suggest edits" in summary
        assert f"Sent to {_ENDPOINT}." in summary
        providers.use_script(FakeChatScript(deltas=("Plain answer.",)))
        _send(driver, "No assets now.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Plain answer.",
            description="the plain answer",
            timeout_ms=_WAIT_MS,
        )

        request = _request(providers)
        assert [message.role for message in request.messages] == [
            AiChatRole.SYSTEM,
            AiChatRole.USER,
        ]
        assert _system_prompt(request) == ASSISTANT_IDENTITY
        assert request.messages[-1].content == "No assets now."
        joined = "\n".join(message.content for message in request.messages)
        assert "asset-alpha" not in joined
        assert "Alpha clip" not in joined
        assert "Selection question" not in joined
    finally:
        _dispose_window(window, app)


def test_cancel_and_recover_keeps_the_context_authorized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    script = providers.use_script(
        FakeChatScript(
            deltas=("Slow", " answer"),
            honour_cancel=False,
            delta_delay_seconds=0.3,
        )
    )
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        _send(driver, "Cancel this one.")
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
        driver.wait_for(
            script.finished.is_set,
            description="the provider to stop",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_retry_button().isVisible() is False
        assert driver.assistant_send_button().isEnabled() is True

        providers.use_script(FakeChatScript(deltas=("Second try.",)))
        _send(driver, "Second attempt.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Second try.",
            description="the recovered request",
            timeout_ms=_WAIT_MS,
        )
        assert "asset-alpha" in _system_prompt(_request(providers))
    finally:
        _dispose_window(window, app)


def test_over_budget_scope_is_explained_and_can_be_narrowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway, count=9, notes=3_990,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.select_assistant_asset_scope("project")
        summary = driver.assistant_asset_summary_text()
        assert "too large for one request" in summary
        assert "Narrow the scope" in summary

        _send(driver, "Plan all nine clips.")
        assert providers.providers == []
        assert driver.assistant_draft_text() == "Plan all nine clips."
        assert "too large for one request" in (
            driver.assistant_status_text()
        )

        # The narrowing entry is the scope control itself; no dialog is added.
        driver.select_assistant_asset_scope("none")
        providers.use_script(FakeChatScript(deltas=("Narrowed.",)))
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Narrowed.",
            description="the narrowed request",
            timeout_ms=_WAIT_MS,
        )
        assert _system_prompt(_request(providers)) == ASSISTANT_IDENTITY
    finally:
        _dispose_window(window, app)


def test_tabs_keep_their_own_scope_and_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        providers.use_script(FakeChatScript(deltas=("Tab A answer.",)))
        _send(driver, "Tab A question.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Tab A question.", "Tab A answer."),
            description="the first tab answer",
            timeout_ms=_WAIT_MS,
        )
        panel_a = _panel(runtime.workspace_layout)

        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        layout_b = window._current_runtime().workspace_layout
        assert _panel(layout_b) is not panel_a
        _open_assistant(driver)
        assert driver.assistant_asset_scope() == "none"
        assert driver.assistant_asset_scope_labels() == (
            "No assets",
            "Selected assets (0)",
            "All project assets (0)",
        )
        driver.select_assistant_asset_scope("project")
        assert (
            "This project has no assets to include."
            in driver.assistant_asset_summary_text()
        )
        sent_before = len(providers.providers)
        _send(driver, "Tab B question.")
        assert len(providers.providers) == sent_before
        assert driver.assistant_transcript() == ()

        window.tab_widget.setCurrentIndex(0)
        _settle_layout(window)
        assert window._current_runtime() is runtime
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            == ("Tab A question.", "Tab A answer."),
            description="the retained first tab conversation",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_asset_scope() == "selection"
        assert (
            "Assets attached: 1 (Media Panel selection)."
            in driver.assistant_asset_summary_text()
        )
    finally:
        _dispose_window(window, app)


def test_unknown_metadata_stays_unknown_and_starts_no_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway, unprobed=True,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-unprobed",))
        driver.select_assistant_asset_scope("selection")
        driver.wait_for(
            lambda: driver.assistant_asset_scope_labels()[1]
            == "Selected assets (1)",
            description="the unprobed Asset selection",
        )
        before = len(calls)
        providers.use_script(FakeChatScript(deltas=("Honest.",)))
        _send(driver, "Use this unprobed asset.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Honest.",
            description="the honest answer",
            timeout_ms=_WAIT_MS,
        )
        prompt = _system_prompt(_request(providers))
        payload = _context_payload(prompt)
        asset = payload["assets"][0]
        assert asset["asset_id"] == "asset-unprobed"
        assert asset["duration_seconds"] is None
        assert asset["duration_status"] == "unknown"
        assert asset["declared_frame_rate_unverified"] is None
        # Opening the project started no invented facts; a background
        # verification failure is reported honestly as the persisted level.
        assert asset["validation"] in {
            "full_scan_pending",
            "full_scan_failed",
        }
        stream = asset["streams"][0]
        assert stream["duration_seconds"] is None
        assert stream["frame_rate"] is None
        assert stream["frame_rate_mode"] == "unknown"
        assert stream["width_pixels"] is None
        assert stream["height_pixels"] is None
        # Reading and sending the context starts no observation of its own.
        assert len(calls) == before
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_context_copy_is_translated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    locale: str,
) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    application = _app()
    translation = _QtTranslationOwner(
        application=application,
        _locale_name=locale,
    )
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=application)
    try:
        _open_assistant(driver)
        labels = driver.assistant_asset_scope_labels()
        if locale == "zh_CN":
            assert labels == (
                "无素材",
                "所选素材（1）",
                "工程内全部素材（3）",
            )
            withdrawn_summary = driver.assistant_asset_summary_text()
            assert withdrawn_summary.startswith(
                "未附带素材：Send 只发送你的消息。\n"
            )
            assert "发送至 https://api.example.com/v1。" in withdrawn_summary
        else:
            assert labels == (
                "No assets",
                "Selected assets (1)",
                "All project assets (3)",
            )
            english_summary = driver.assistant_asset_summary_text()
            assert english_summary.startswith(
                "No assets are attached: Send sends only your message.\n"
            )
            assert f"Sent to {_ENDPOINT}." in english_summary

        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        summary = driver.assistant_asset_summary_text()
        if locale == "zh_CN":
            assert "附带素材：1（素材面板选择）。" in summary
            assert "发送至 https://api.example.com/v1。" in summary
            assert (
                "Send、粗剪和建议剪辑都不会上传媒体文件、缩略图、音频或视频。"
                in summary
            )
        else:
            assert "Assets attached: 1 (Media Panel selection)." in summary
            assert "Sent to https://api.example.com/v1." in summary
            assert (
                "No media files, thumbnails, audio or video are uploaded by "
                "Send, Rough cut or Suggest edits." in summary
            )
    finally:
        _dispose_window(window, application)
        translation.close()


def test_closing_a_context_tab_drops_late_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    script = providers.use_script(
        FakeChatScript(
            deltas=("Still", " planning"),
            honour_cancel=False,
            delta_delay_seconds=0.4,
            late_deltas_after_cancel=2,
        )
    )
    app, window, runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha",))
        driver.select_assistant_asset_scope("selection")
        _send(driver, "Plan this tab.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Still",
            description="the running contextual answer",
            timeout_ms=_WAIT_MS,
        )
        assert "asset-alpha" in _system_prompt(_request(providers))

        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        layout_b = window._current_runtime().workspace_layout
        assert window._close_index(0) is True
        app.processEvents()
        provider_count = len(providers.providers)
        assert window.tab_widget.count() == 1

        driver.wait_for(
            script.finished.is_set,
            description="the provider to stop after the context tab closed",
            timeout_ms=_WAIT_MS,
        )
        for _ in range(20):
            app.processEvents()
        # The closed tab's frozen context and its late text reach no UI and no
        # other provider request.
        assert len(providers.providers) == provider_count
        assert _panel(layout_b).ai_session.messages == ()
        assert driver.assistant_transcript() == ()
    finally:
        _dispose_window(window, app)




def _fail_with_context(
    driver: WorkspaceDriver,
    providers,
    *,
    scope: str,
    text: str = "Plan this cut.",
) -> str:
    """Send one request, fail it, and return the frozen system prompt."""

    providers.use_script(
        FakeChatScript(
            deltas=(),
            failure=provider_failure(AiFailureCode.NETWORK),
        )
    )
    driver.select_assistant_asset_scope(scope)
    _send(driver, text)
    driver.wait_for(
        lambda: driver.assistant_retry_button().isVisible(),
        description="the failed request and its Retry entry",
        timeout_ms=_WAIT_MS,
    )
    return _system_prompt(_request(providers))


def test_retry_summary_explains_the_frozen_scope_after_withdrawing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    layout = window._current_runtime().workspace_layout
    before = _snapshot_baseline(window, source, layout)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha", "asset-bravo"))
        original = _fail_with_context(driver, providers, scope="selection")
        assert "asset-alpha" in original and "asset-bravo" in original

        summary = driver.assistant_asset_summary_text()
        assert (
            "Retry resends the previous request; attached assets: 2 "
            "(Media Panel selection)." in summary
        )
        assert f"Retry sends to {_ENDPOINT}." in summary
        assert (
            "Retry fields: asset identifier, display name, duration, media "
            "type, stream details, tags and notes." in summary
        )
        assert (
            "Retry reuses that request's authorization; it does not use the "
            "current asset scope." in summary
        )
        assert "The current scope applies to new messages only." in summary
        assert "Assets attached: 2 (Media Panel selection)." in summary

        # Withdrawing the scope changes only the new-message explanation: it
        # must never relabel the frozen Retry request as message-only.
        driver.select_assistant_asset_scope("none")
        summary = driver.assistant_asset_summary_text()
        assert "No assets are attached: Send sends only your message." in summary
        assert (
            "Retry resends the previous request; attached assets: 2 "
            "(Media Panel selection)." in summary
        )
        assert (
            "Retry resends the previous request with no attached assets."
            not in summary
        )

        providers.use_script(FakeChatScript(deltas=("Recovered.",)))
        driver.click_assistant_retry()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Recovered.",
            description="the retried answer",
            timeout_ms=_WAIT_MS,
        )
        # The actual request is the one the summary explained.
        assert _system_prompt(_request(providers)) == original
        assert "Retry sends to" not in driver.assistant_asset_summary_text()
        _assert_same_baseline(window, source, layout, before)
    finally:
        _dispose_window(window, app)


def test_retry_summary_keeps_the_original_scope_while_current_scope_differs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        original = _fail_with_context(driver, providers, scope="project")
        for asset_id in ("asset-alpha", "asset-bravo", "asset-charlie"):
            assert asset_id in original

        _select_assets(driver, ("asset-bravo",))
        driver.select_assistant_asset_scope("selection")
        summary = driver.assistant_asset_summary_text()
        assert (
            "Retry resends the previous request; attached assets: 3 "
            "(all project assets)." in summary
        )
        assert "Assets attached: 1 (Media Panel selection)." in summary
        assert "The current scope applies to new messages only." in summary

        providers.use_script(FakeChatScript(deltas=("Recovered.",)))
        driver.click_assistant_retry()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Recovered.",
            description="the retried answer",
            timeout_ms=_WAIT_MS,
        )
        assert _system_prompt(_request(providers)) == original
        assert "asset-alpha" in original
        assert "asset-charlie" in original
    finally:
        _dispose_window(window, app)


def test_retry_of_a_message_only_failure_sends_no_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        assert _fail_with_context(
            driver, providers, scope="none"
        ) == ASSISTANT_IDENTITY

        driver.select_assistant_asset_scope("project")
        summary = driver.assistant_asset_summary_text()
        assert (
            "Retry resends the previous request with no attached assets."
            in summary
        )
        assert f"Retry sends to {_ENDPOINT}." in summary
        assert "Retry fields:" not in summary
        assert "Assets attached: 3 (all project assets)." in summary

        providers.use_script(FakeChatScript(deltas=("Recovered.",)))
        driver.click_assistant_retry()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Recovered.",
            description="the retried plain answer",
            timeout_ms=_WAIT_MS,
        )
        request = _request(providers)
        assert _system_prompt(request) == ASSISTANT_IDENTITY
        assert all(
            "asset-alpha" not in message.content
            for message in request.messages
        )
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize(
    ("width", "height"),
    ((360, 420), (420, 620)),
)
@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_small_window_keeps_the_whole_authorization_reachable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    height: int,
    locale: str,
) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QLabel

    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _app()
    theme = _QtSemanticThemeOwner(application=application)
    translation = _QtTranslationOwner(
        application=application,
        _locale_name=locale,
    )
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=application)
    try:
        _open_assistant(driver)
        # The largest authorization explanation: a failed project-scope request
        # plus the current-scope block below it.
        _fail_with_context(driver, providers, scope="project")
        floating = driver.assistant_window()
        floating.resize(width, height)
        driver.process_events()
        driver.wait_for(
            lambda: floating.height() >= height,
            description="the resized assistant window",
            timeout_ms=_WAIT_MS,
        )

        panel = _panel(window._current_runtime().workspace_layout)
        scroll = driver.assistant_asset_context_scrollable_area()
        viewport = scroll.viewport()
        label = panel.findChild(QLabel, "movix-assistant-asset-summary")
        assert label is not None and label.isVisible()
        assert panel.asset_scope.isVisible()

        # The explanation overflows into its own scroll entry instead of being
        # clipped, and the scroll area itself is a real visible region.
        _value, maximum = driver.assistant_asset_context_scroll_state()
        assert maximum > 0
        assert scroll.isVisible() and viewport.height() > 0
        assert scroll.widget().height() > viewport.height()

        summary = driver.assistant_asset_summary_text()
        markers = (
            (
                "Retry reuses that request's authorization",
                "The current scope applies to new messages only.",
                "Assets attached: 3",
            )
            if locale == "en"
            else (
                "重试沿用原请求的授权",
                "当前范围仅用于新消息。",
                "附带素材：3",
            )
        )
        for marker in markers:
            assert marker in summary

        driver.scroll_assistant_asset_context_to_bottom()
        bottom = label.mapTo(viewport, QPoint(0, label.height())).y()
        assert bottom > 0
        assert bottom <= viewport.height() + 2

        # Scope stays beside the input, outside the scrollable disclosure.
        combo_bottom = panel.asset_scope.mapTo(
            panel, QPoint(0, panel.asset_scope.height())
        ).y()
        assert panel.asset_scope.isVisible()
        assert 0 <= combo_bottom <= panel.height()

        # Draft, actions and the reply entry stay reachable at every size.
        assert panel.draft.isVisible() and panel.draft.height() > 0
        assert panel.body.isVisible() and panel.body.height() >= 40
        send = driver.assistant_send_button()
        assert send.isVisible() and send.isEnabled()
        assert driver.assistant_retry_button().isVisible()

        # The official theme paints the scroll content, not a black band.
        image = panel.asset_context_content.grab().toImage()
        assert image.pixelColor(2, 2).alpha() == 255
        assert image.pixelColor(2, 2).name().upper() == (
            theme.tokens.panel.upper()
        )
    finally:
        _dispose_window(window, application)
        translation.close()
        theme._restore_application_visuals()


def test_new_send_and_stop_remove_the_retry_explanation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _runtime, _source, _assets, _calls = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _select_assets(driver, ("asset-alpha", "asset-bravo"))
        _fail_with_context(driver, providers, scope="selection")
        assert "Retry resends" in driver.assistant_asset_summary_text()

        # A new Send is a new request, not a retry: the pending retry
        # explanation must disappear instead of describing the new request.
        driver.select_assistant_asset_scope("none")
        providers.use_script(FakeChatScript(deltas=("Fresh.",)))
        _send(driver, "Fresh request.")
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()
            and driver.assistant_transcript_texts()[-1] == "Fresh.",
            description="the fresh answer",
            timeout_ms=_WAIT_MS,
        )
        summary = driver.assistant_asset_summary_text()
        assert "Retry resends" not in summary
        assert "Retry sends to" not in summary
        assert "No assets are attached: Send sends only your message." in summary

        # Stop also ends the retry authorization: no stale explanation remains.
        providers.use_script(
            FakeChatScript(
                deltas=(),
                failure=provider_failure(AiFailureCode.NETWORK),
            )
        )
        _send(driver, "Fail once more.")
        driver.wait_for(
            lambda: driver.assistant_retry_button().isVisible(),
            description="the second failure",
            timeout_ms=_WAIT_MS,
        )
        assert "Retry resends" in driver.assistant_asset_summary_text()

        providers.use_script(
            FakeChatScript(
                deltas=("Slow", " answer"),
                honour_cancel=False,
                delta_delay_seconds=0.3,
            )
        )
        driver.click_assistant_retry()
        driver.wait_for(
            driver.assistant_cancel_button().isVisible,
            description="the running retry",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_cancel()
        driver.wait_for(
            lambda: driver.assistant_transcript()[-1][1] == "Cancelled.",
            description="the cancelled retry",
            timeout_ms=_WAIT_MS,
        )
        summary = driver.assistant_asset_summary_text()
        assert "Retry resends" not in summary
        assert "Retry sends to" not in summary
    finally:
        _dispose_window(window, app)
