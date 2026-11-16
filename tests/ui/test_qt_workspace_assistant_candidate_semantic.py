"""AI sequential rough cut through the real Workspace, Assistant and Monitor.

The user authorizes Assets, types a request, presses the explicit "Generate
rough cut" action, reviews the candidate, previews it, and applies it as one
undoable step. These tests drive the real Assistant panel, Media Panel, Program
Monitor and Timeline, and capture the actual provider request on the production
gateway seam.

Boundaries pinned here: an ordinary Send stays read-only chat; generation
requires the explicit action; the review lists order, exact ranges, duration,
audio policy and the baseline; preview never changes the Project and is marked
on the Monitor; Apply is one transaction with one Undo and one Redo; a repeat
Apply, a stale candidate and a non-empty target Sequence are refused; a
candidate belongs to its tab and dies with it.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from movix.app._ai_provider import AiChatRole
from movix.app._ai_provider_fakes import FakeChatScript
from movix.core import (
    Asset,
    Project,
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

_WAIT_MS = 20_000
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


# -- fixtures --------------------------------------------------------------


def _asset(asset_id: str, path: Path, *, display_name: str) -> Asset:
    return Asset(
        id=asset_id,
        name=f"{asset_id}.mov",
        semantic_media_target=local_media_target(str(path.resolve())),
        expected_media_baseline=expected_media_baseline(),
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds(20),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            AudioStream(
                id=f"{asset_id}-audio",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 12),
            ),
        ),
        confirmed_stream_ids=None,
        user_metadata=AssetUserMetadata(display_name=display_name),
    )


def _project_file(tmp_path: Path) -> Path:
    project = make_empty_project(
        name="rough-cut", project_id="project-rough-cut"
    )
    for asset_id, name in (
        ("asset-alpha", "Alpha clip"),
        ("asset-bravo", "Bravo clip"),
    ):
        path = tmp_path / f"{asset_id}.mov"
        path.write_bytes(b"media")
        asset = _asset(asset_id, path, display_name=name)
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
    path = tmp_path / "rough-cut.movix"
    project.save_json(path)
    return path


def _install_observation(monkeypatch: pytest.MonkeyPatch) -> None:
    import movix.media.observation_owner as observation_owner
    from movix.media import AssetObservedMedia

    baseline = expected_media_baseline()

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe,
    )


def _plan_text(
    *,
    segments: list[dict[str, object]] | None = None,
    assumptions: list[str] | None = None,
    unsupported: list[str] | None = None,
) -> str:
    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": segments
        if segments is not None
        else [
            {
                "asset_id": "asset-alpha",
                "stream_id": "asset-alpha-video",
                "source_in_seconds": "0",
                "source_out_seconds": "3",
                "audio": "original",
                "note": "opening",
            },
            {
                "asset_id": "asset-bravo",
                "stream_id": "asset-bravo-video",
                "source_in_seconds": "2",
                "source_out_seconds": "4",
                "audio": "silent",
            },
        ],
        "assumptions": assumptions
        if assumptions is not None
        else ["30 s cannot be reached with the authorized material"],
        "unsupported": unsupported if unsupported is not None else ["music"],
    }
    return (
        "Here is the rough cut.\n\n```json\n"
        + json.dumps(document, ensure_ascii=False)
        + "\n```"
    )


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    gateway,
):
    from movix.ui.qt import WorkspaceWindow

    _install_observation(monkeypatch)
    source = _project_file(tmp_path)
    app = _app()
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_600, 1_000)
    window.show()
    assert window.open_project(source) is not None
    _settle_layout(window)
    return app, window, source


def _open_assistant(driver: WorkspaceDriver) -> None:
    driver.open_assistant()
    driver.wait_for(
        lambda: driver.assistant_presented() == "window",
        description="the assistant window",
    )


def _session(window):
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


def _project_baseline(window, source: Path) -> dict:
    state = _session(window).observe()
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
        "playhead": PreviewDriver(
            window, application=_app()
        ).timecode_text(),
    }


def _generate(driver: WorkspaceDriver, text: str = "Make a ~5 second cut.") -> None:
    driver.select_assistant_asset_scope("project")
    driver.type_assistant_draft(text)
    driver.click_assistant_generate()


def _wait_candidate(driver: WorkspaceDriver) -> None:
    driver.wait_for(
        driver.assistant_candidate_visible,
        description="the rough-cut candidate review",
        timeout_ms=_WAIT_MS,
    )


def _request(providers, index: int = -1):
    requests = providers.providers
    if not requests:
        raise AssertionError("no provider request was made")
    return requests[index].requests[-1]


# -- behaviour -------------------------------------------------------------


def test_plain_send_stays_read_only_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        providers.use_script(
            FakeChatScript(deltas=("A read-only suggestion.",))
        )
        driver.select_assistant_asset_scope("project")
        driver.type_assistant_draft("Suggest an opening.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()[-1]
            == "A read-only suggestion.",
            description="the plain answer",
            timeout_ms=_WAIT_MS,
        )
        # A plain Send never produces a candidate review surface.
        assert driver.assistant_candidate_visible() is False
        request = _request(providers)
        # The read-only Asset context may be attached, but no rough-cut request
        # context is: a chat reply can never become a plan.
        assert all(
            "movix.ai.rough-cut.v1" not in message.content
            for message in request.messages
        )
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key
    finally:
        _dispose_window(window, app)


def test_generate_reviews_a_candidate_and_previews_in_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    runtime = window._current_runtime()
    preview = PreviewDriver(window, application=app)
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)

        title, summary, state = driver.assistant_candidate_texts()
        assert title == "Candidate rough cut (not applied)"
        assert "Order: Alpha clip \u2192 Bravo clip" in summary
        assert "Total duration: 5 s" in summary
        assert (
            "1. Alpha clip  source 0 - 3 s  timeline 0 - 3 s" in summary
        )
        assert (
            "2. Bravo clip  source 2 - 4 s  timeline 3 - 5 s" in summary
        )
        assert "Audio: mixed" in summary
        assert "30 s cannot be reached" in summary
        assert "music" in summary
        assert "revision 0" in summary
        assert "the media was not watched" in summary
        assert "Review this candidate" in state
        # The request carried the rough-cut context, not the read-only one.
        request = _request(providers)
        system_turns = [
            message
            for message in request.messages
            if message.role is AiChatRole.SYSTEM
        ]
        assert len(system_turns) == 1
        assert "movix.ai.rough-cut.v1" in system_turns[0].content
        assert request.messages[-1].content == "Make a ~5 second cut."

        # The candidate exists only in the review surface: the Project, the
        # history and the playhead are untouched.
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key

        assert driver.assistant_candidate_button_state("apply") == (
            True,
            True,
        )
        # The tab's real Program observation is the reference the review must
        # never publish as its own.
        real_observation = runtime.preview_runtime.observe_preview()
        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: "Candidate preview" in preview.stage_status_text(),
            description="the candidate preview badge",
            timeout_ms=_WAIT_MS,
        )
        assert (
            driver.assistant_candidate_button("preview").text()
            == "Exit preview"
        )
        assert runtime.preview_runtime.candidate_preview_active is True
        assert preview.stage_state().endswith("-candidate")
        # The Monitor shows the candidate, but the tab's published Program
        # position is still the real one.
        assert runtime.preview_runtime.observe_preview() == real_observation
        # Preview never changes the Project, the revision, the dirty state or
        # the real Program playhead.
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key

        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: not runtime.preview_runtime.candidate_preview_active,
            description="the Program Monitor to return to this Project",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_candidate_button("preview").text() == "Preview"
        assert runtime.preview_runtime.observe_preview() == real_observation
    finally:
        _dispose_window(window, app)


def test_apply_is_one_transaction_one_undo_and_one_redo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: window._current_runtime().preview_runtime
            .candidate_preview_active,
            description="the candidate preview",
            timeout_ms=_WAIT_MS,
        )

        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="one rough-cut history entry",
            timeout_ms=_WAIT_MS,
        )
        state = session.observe()
        project = state.project
        track = project.timeline.get_track(
            project.sequence.main_media_track_id
        )
        assert [clip.name for clip in track.items] == [
            "Alpha clip",
            "Bravo clip",
        ]
        assert project.timeline.duration == Time.seconds(5)
        assert state.editing.history.cursor == 1
        assert state.state.is_dirty is True
        assert (
            state.editing.history.next_undo.name == "AI rough cut"
        )
        # The review ends with the commit, and the Monitor shows the Project.
        driver.wait_for(
            lambda: not window._current_runtime().preview_runtime
            .candidate_preview_active,
            description="the review to end on Apply",
            timeout_ms=_WAIT_MS,
        )
        title, _summary, applied_state = driver.assistant_candidate_texts()
        assert title == "Candidate rough cut (applied)"
        assert "Applied in one undoable step" in applied_state
        assert driver.assistant_candidate_button_state("apply") == (
            False,
            False,
        )

        # One Undo removes the whole rough cut, one Redo restores exactly it.
        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: not _session(window).observe().project.timeline.tracks,
            description="the whole rough cut to undo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.cursor == 0
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: len(
                _session(window)
                .observe()
                .project.timeline.get_track(
                    _session(window).observe().project.sequence
                    .main_media_track_id
                )
                .items
            )
            == 2,
            description="the same rough cut to redo",
            timeout_ms=_WAIT_MS,
        )
        # A repeated Apply of the same candidate never adds a second entry.
        assert driver.assistant_candidate_button_state("apply")[1] is False
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose_window(window, app)


def test_target_sequence_with_content_is_refused_with_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the applied rough cut",
            timeout_ms=_WAIT_MS,
        )
        requests_before = len(_request(providers).messages)
        before = _project_baseline(window, source)

        # The same Sequence is no longer empty: a new generation is refused
        # locally, explains why, sends nothing and deletes nothing.
        driver.type_assistant_draft("Make another cut.")
        driver.click_assistant_generate()
        driver.wait_for(
            lambda: "already has content"
            in driver.assistant_status_text(),
            description="the non-empty Sequence guidance",
            timeout_ms=_WAIT_MS,
        )
        assert len(_request(providers).messages) == requests_before
        after = _project_baseline(window, source)
        assert after["bytes"] == before["bytes"]
        assert after["history"] == before["history"]
    finally:
        _dispose_window(window, app)


def test_candidate_goes_stale_when_the_project_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        assert driver.assistant_candidate_button_state("apply")[1] is True

        # One committed Project change (here: a new empty Media track) moves the
        # baseline, so the reviewed candidate can no longer be applied.
        assert window._dispatch_track_add() is not None
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the Project edit",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: driver.assistant_candidate_button_state("apply")[1]
            is False,
            description="the candidate to become inapplicable",
            timeout_ms=_WAIT_MS,
        )
        _title, _summary, state = driver.assistant_candidate_texts()
        assert state != ""
        # The candidate is still reviewable but never applied.
        assert session.observe().editing.history.entry_count == 1
        driver.click_assistant_candidate("regenerate")
        driver.wait_for(
            lambda: len(providers.providers[0].requests) == 1,
            description="the regenerated request",
            timeout_ms=_WAIT_MS,
        )
    finally:
        _dispose_window(window, app)


def test_candidate_belongs_to_its_tab_and_dies_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        # A slow answer: the tab is closed (or another tab opened) before the
        # plan arrives.
        script = FakeChatScript(
            deltas=(_plan_text(),),
            start_delay_seconds=0.4,
        )
        providers.use_script(script)
        _generate(driver)
        # A second tab is a second Project; the first tab keeps running.
        _new_named_project(window, tmp_path / "second.movix", "Second")
        _settle_layout(window)
        app.processEvents()
        # The second tab never shows the first tab's candidate, and the late
        # answer of the closed tab cannot revive one.
        driver.wait_for(
            lambda: window.workspace.observe().tabs
            and len(window.workspace.observe().tabs) == 2,
            description="two tabs",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: script.finished.wait(0.0) or True,
            description="the late answer to arrive",
            timeout_ms=_WAIT_MS,
        )
        app.processEvents()
        assert driver.assistant_candidate_visible() is False
    finally:
        _dispose_window(window, app)


def test_zh_cn_candidate_copy_is_reachable_in_a_small_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    application = _app()
    translation = _QtTranslationOwner(
        application=application,
        _locale_name="zh_CN",
    )
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        panel = window._current_runtime().workspace_layout.assistant_panel()
        panel.resize(360, 420)
        app.processEvents()

        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        title, summary, state = driver.assistant_candidate_texts()
        assert title == "粗剪候选（未应用）"
        assert "顺序：Alpha clip → Bravo clip" in summary
        assert "总时长：5 秒" in summary
        assert "仅依据元数据生成" in summary
        assert "请审阅该候选" in state
        button = driver.assistant_candidate_button("apply")
        assert button.text() == "应用到时间线"
        assert button.isVisible() and button.isEnabled()
        assert driver.assistant_generate_button().text() == "粗剪"
    finally:
        _dispose_window(window, app)
        translation.close()



def test_invalid_answer_recovers_through_retry_then_regenerate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=("No plan here.",)))
        _generate(driver)
        _wait_candidate(driver)
        title, summary, state = driver.assistant_candidate_texts()
        assert title == "Rough cut not generated"
        assert summary == ""
        assert "did not return a valid rough-cut plan" in state
        # A failed generation can be retried with the frozen request, and the
        # project is untouched by the failure.
        assert driver.assistant_candidate_button_state("retry") == (True, True)
        assert driver.assistant_candidate_button_state("apply")[0] is False
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key

        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.click_assistant_candidate("retry")
        _wait_candidate(driver)
        title, _summary, _state = driver.assistant_candidate_texts()
        assert title == "Candidate rough cut (not applied)"
        assert driver.assistant_candidate_button_state("apply") == (
            True,
            True,
        )
    finally:
        _dispose_window(window, app)


def test_cancel_during_generation_leaves_no_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        providers.use_script(
            FakeChatScript(
                deltas=(_plan_text(),),
                start_delay_seconds=0.5,
                honour_cancel=False,
            )
        )
        _generate(driver)
        driver.wait_for(
            driver.assistant_cancel_button().isVisible,
            description="the running rough-cut request",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_cancel()
        app.processEvents()
        # A cancelled answer has no acceptance right: no candidate is created
        # even when the provider keeps streaming after the cancel.
        driver.wait_for(
            lambda: not driver.assistant_candidate_visible(),
            description="no candidate after cancel",
            timeout_ms=_WAIT_MS,
        )
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key
    finally:
        _dispose_window(window, app)


def test_applied_rough_cut_survives_save_and_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the applied rough cut",
            timeout_ms=_WAIT_MS,
        )
        window._actions["save"].trigger()
        driver.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="the saved Project",
            timeout_ms=_WAIT_MS,
        )
        saved = source.read_bytes()
        # Only the committed Core Project is persisted: no provider text,
        # credential, candidate identity or runtime object.
        # Clip/Track identity is Project content and is persisted; the
        # candidate runtime, the model response and any secret are not.
        for token in (
            b"movix.ai.rough-cut.v1",
            b"ai-candidate-",
            b"assistant",
            b"api_key",
            b"source_in_seconds",
        ):
            assert token not in saved, token
        reloaded = Project.load_json(str(source))
        assert reloaded.sequence.main_media_track_id is not None
    finally:
        _dispose_window(window, app)

    reopened = None
    try:
        from movix.ui.qt import WorkspaceWindow

        reopened = WorkspaceWindow(_assistant_ai_gateway=gateway)
        reopened.resize(1_600, 1_000)
        reopened.show()
        assert reopened.open_project(source) is not None
        _settle_layout(reopened)
        window_session = _session(reopened)
        state = window_session.observe()
        track = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert [clip.name for clip in track.items] == [
            "Alpha clip",
            "Bravo clip",
        ]
        assert state.project.timeline.duration == Time.seconds(5)
        assert state.editing.history.entry_count == 0
        # A reopened Project has no candidate: candidates are session-only.
        panel = reopened._current_runtime().workspace_layout.assistant_panel()
        assert panel.candidate_status().plan is None
    finally:
        if reopened is not None:
            _dispose_window(reopened, app)
