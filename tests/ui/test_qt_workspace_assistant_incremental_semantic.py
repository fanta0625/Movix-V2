"""AI incremental Timeline edit through the real Workspace and Monitor.

The user opens a Project whose Timeline already has Clips, types an edit
request, presses the explicit "Suggest edits" entry, reviews the operations,
previews them, and applies them as one undoable step. These tests drive the real
Assistant panel, Program Monitor and Timeline, and answer at the production
provider seam from the frozen context Movix actually sent.

Boundaries pinned here: an ordinary Send stays read-only chat; the incremental
entry requires a non-empty Timeline; the review states which Clips change, their
record/source ranges before and after and whether a gap appears; preview never
changes the Project and is marked on the Monitor; Apply is one transaction with
one Undo and one Redo; a Project change makes the candidate stale; and the
candidate belongs to its tab.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Callable

import pytest

from movix.app._ai_candidate_plan import format_exact_seconds
from movix.app._ai_provider import (
    AiChatRequest,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import (
    Asset,
    AssetUserMetadata,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent
from movix.editing import (
    AddTrackEdit,
    PlaceClipsEdit,
    SetMainMediaTrackEdit,
    build_edit_candidate,
)

from tests.core.support import local_media_target, make_empty_project
from tests.preflight.expected_media_support import expected_media_baseline
from tests.ui.support.semantic import PreviewDriver, WorkspaceDriver
from tests.ui.test_qt_workspace_window import _dispose_window, _settle_layout

PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)

_WAIT_MS = 20_000
_ENDPOINT = "https://api.example.com/v1"
_SCHEMA = "movix.ai.timeline-edit.v1"
_CONTEXT_MARKER = f"AUTHORIZED TIMELINE AND CLIP CONTEXT (JSON, {_SCHEMA}):\n"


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


# -- provider seam ---------------------------------------------------------


class _ContextAnsweringProvider:
    """A provider that answers from the frozen context Movix actually sent.

    This is a test double on the production provider port, not a product path:
    it copies the authorized identity facts exactly as a competent model would
    and proposes one legal operation, so the local parser, the review and the
    commit all run unchanged.
    """

    def __init__(
        self,
        answer: Callable[[dict], dict],
        requests: list,
        gate=None,
        plain: str = "A read-only suggestion.",
    ) -> None:
        import threading

        self._answer = answer
        self._requests = requests
        self._gate = gate
        self._plain = plain
        self.started = threading.Event()
        self.probe_calls = 0

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit,
        is_cancelled,
    ) -> None:
        self._requests.append(request)
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_STARTED,
                request.request_id,
                status="connecting",
            )
        )
        self.started.set()
        if self._gate is not None:
            self._gate.wait(20)
        if _CONTEXT_MARKER not in request.messages[0].content:
            # A plain message carries no timeline context: answer as a chat
            # model would, so the test proves Send stays read-only chat.
            text = self._plain
        else:
            payload = self._payload(request)
            text = "Here is the edit.\n\n```json\n" + json.dumps(
                self._answer(payload)
            ) + "\n```"
        if is_cancelled():
            return
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=text,
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )

    def probe(self):
        raise AssertionError("the incremental flow never probes")

    def _payload(self, request: AiChatRequest) -> dict:
        system = request.messages[0].content
        index = system.find(_CONTEXT_MARKER)
        if index < 0:
            raise AssertionError("the request carried no timeline context")
        return json.loads(system[index + len(_CONTEXT_MARKER):])


class _Providers:
    """One provider factory that answers from the sent context."""

    def __init__(self, answer: Callable[[dict], dict], gate=None) -> None:
        self._answer = answer
        self._gate = gate
        self.plain = "A read-only suggestion."
        self.providers: list[_ContextAnsweringProvider] = []

    def factory(self, config, api_key):
        provider = _ContextAnsweringProvider(
            self._answer, [], gate=self._gate, plain=self.plain
        )
        self.providers.append(provider)
        return provider


def _trim_last_clip(payload: dict) -> dict:
    """One legal trim: shorten the last authorized Clip by one second."""

    clip = payload["clips"][-1]
    start = _seconds(clip["record_start_seconds"])
    duration = _seconds(clip["record_duration_seconds"])
    target = start + duration - Time.seconds(1)
    return {
        "schema": _SCHEMA,
        "authorization_id": "",
        "target": {
            "project_id": payload["target"]["project_id"],
            "sequence_id": payload["target"]["sequence_id"],
            "timeline_id": payload["target"]["timeline_id"],
            "editing_version": payload["target"]["editing_version"],
        },
        "operations": [
            {
                "id": "op-1",
                "kind": "trim_end",
                "clip_id": clip["clip_id"],
                "track_id": clip["track_id"],
                "record_range": {
                    "start": clip["record_start_seconds"],
                    "duration": clip["record_duration_seconds"],
                },
                "new_record_end": format_exact_seconds(target),
                "depends_on": [],
                "note": "tighten the tail",
            }
        ],
        "assumptions": [],
        "unsupported": ["music"],
        "warnings": [],
    }


def _seconds(text: str) -> Time:
    return Time.seconds(text)


class _AnsweringFactory:
    """Wrap an answer function so it also copies the authorization id."""

    def __init__(self, answer: Callable[[dict], dict]) -> None:
        self.answer = answer

    def __call__(self, payload: dict) -> dict:
        document = self.answer(payload)
        document["authorization_id"] = payload["authorization_id"]
        return document


# -- workspace fixture -----------------------------------------------------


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


def _component(element_id: str, kind: ElementKind) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-alpha",
        "asset-alpha-video"
        if kind is ElementKind.VIDEO
        else "asset-alpha-audio",
        kind,
        TimeRange(Time.zero(), Time.seconds(2)),
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(20),
    )


def _project_file(tmp_path: Path) -> Path:
    """A Project that already has two Clips on its main Media Track."""

    project = make_empty_project(
        name="incremental", project_id="project-incremental"
    )
    path = tmp_path / "asset-alpha.mov"
    path.write_bytes(b"media")
    asset = _asset("asset-alpha", path, display_name="Alpha clip")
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
    operations = (
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
        SetMainMediaTrackEdit("track-1"),
        PlaceClipsEdit(
            components=(
                _component("el-v1", ElementKind.VIDEO),
                _component("el-a1", ElementKind.AUDIO),
            ),
            clip_id="clip-1",
            name="First",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id="el-v1",
        ),
        PlaceClipsEdit(
            components=(
                _component("el-v2", ElementKind.VIDEO),
                _component("el-a2", ElementKind.AUDIO),
            ),
            clip_id="clip-2",
            name="Second",
            track_id="track-1",
            at=Time.seconds(2),
            primary_element_id="el-v2",
        ),
    )
    project = build_edit_candidate(project, operations)
    output = tmp_path / "incremental.movix"
    project.save_json(output)
    return output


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


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    providers,
):
    from movix.app._ai_provider import AiProviderGateway
    from movix.app._ai_provider import AiProviderSettingsStore
    from movix.ui.qt import WorkspaceWindow

    from tests.ui.support.assistant_ai_fakes import (
        MemoryApiKeyStore,
        assistant_config,
    )

    _install_observation(monkeypatch)
    keys = MemoryApiKeyStore()
    gateway = AiProviderGateway(
        settings_store=AiProviderSettingsStore(tmp_path / "assistant-ai"),
        api_key_store=keys,
        provider_factory=providers.factory,
    )
    gateway.save_settings(
        assistant_config(), api_key="sk-test-not-a-real-key"
    )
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


def _baseline(window, source: Path) -> dict:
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
        "playhead": PreviewDriver(window, application=_app()).timecode_text(),
        "selection": tab,
    }


def _generate(driver: WorkspaceDriver, text: str) -> None:
    driver.select_assistant_asset_scope("project")
    driver.type_assistant_draft(text)
    driver.wait_for(
        lambda: driver.assistant_incremental_button().isEnabled(),
        description="the suggested-edits entry",
        timeout_ms=_WAIT_MS,
    )
    driver.click_assistant_incremental()


def _wait_candidate(driver: WorkspaceDriver) -> None:
    driver.wait_for(
        driver.assistant_candidate_visible,
        description="the incremental candidate review",
        timeout_ms=_WAIT_MS,
    )


def _buttons(driver: WorkspaceDriver) -> dict[str, tuple[bool, bool]]:
    return {
        action: driver.assistant_candidate_button_state(action)
        for action in ("preview", "apply", "reject", "regenerate")
    }


# -- behaviour -------------------------------------------------------------


def test_incremental_entry_requires_an_explicit_review_and_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    providers = _Providers(_AnsweringFactory(_trim_last_clip))
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    before = _baseline(window, source)
    try:
        _open_assistant(driver)
        _generate(driver, "Shorten the second clip a little.")
        _wait_candidate(driver)

        title, summary, state = driver.assistant_candidate_texts()
        assert "timeline edit" in title.lower(), (title, state)
        assert "not applied" in title.lower()
        # The review states the affected Clip and both of its ranges.
        assert "Second" in summary
        assert "record 2 - 4 s -> 2 - 3 s" in summary
        assert "source 0 - 2 s -> 0 - 1 s" in summary
        assert "stay bound" in summary
        assert "music" in summary
        # Nothing is written before the explicit Apply.
        assert _baseline(window, source) == before

        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: window._current_runtime().preview_runtime
            .candidate_preview_active,
            description="the candidate preview",
            timeout_ms=_WAIT_MS,
        )
        assert _baseline(window, source) == before

        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: not window._current_runtime().preview_runtime
            .candidate_preview_active,
            description="leaving the candidate preview",
            timeout_ms=_WAIT_MS,
        )
        assert _baseline(window, source) == before

        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: _session(window).observe().editing.history.entry_count
            == before["history"].entry_count + 1,
            description="the single applied transaction",
            timeout_ms=_WAIT_MS,
        )
        after = _session(window).observe()
        assert after.state.is_dirty is True
        assert (
            after.project.timeline.get_clip("clip-2").timeline_range
            == TimeRange(Time.seconds(2), Time.seconds(1))
        )
        assert driver.assistant_candidate_texts()[0].lower().find(
            "applied"
        ) >= 0
    finally:
        _dispose_window(window, app)


def test_apply_is_one_undo_and_one_redo_of_the_whole_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    providers = _Providers(_AnsweringFactory(_trim_last_clip))
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _generate(driver, "Shorten the second clip a little.")
        _wait_candidate(driver)
        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: _session(window).observe().editing.history.entry_count >= 1,
            description="the applied candidate",
            timeout_ms=_WAIT_MS,
        )
        applied = _session(window).observe()
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _session(window).observe().editing.history.cursor == 0,
            description="the whole candidate undone",
            timeout_ms=_WAIT_MS,
        )
        undone = _session(window).observe()
        assert (
            undone.project.timeline.get_clip("clip-2").timeline_range
            == TimeRange(Time.seconds(2), Time.seconds(2))
        )
        assert undone.state.is_dirty is False
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _session(window).observe().editing.history.cursor == 1,
            description="the whole candidate redone",
            timeout_ms=_WAIT_MS,
        )
        redone = _session(window).observe()
        assert (
            redone.project.timeline.get_clip("clip-2").timeline_range
            == TimeRange(Time.seconds(2), Time.seconds(1))
        )
        assert redone.editing.history.entry_count == (
            applied.editing.history.entry_count
        )
    finally:
        _dispose_window(window, app)


def test_locked_track_is_explained_instead_of_applied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    providers = _Providers(_AnsweringFactory(_trim_last_clip))
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    before = _baseline(window, source)
    try:
        _open_assistant(driver)
        session = _session(window)
        state = session.observe()
        session.editing.execute(
            _lock_request(state)
        )
        driver.wait_for(
            lambda: _session(window).observe().state.project_revision
            == before["revision"] + 1,
            description="the locked track",
            timeout_ms=_WAIT_MS,
        )
        locked = _baseline(window, source)
        _generate(driver, "Shorten the second clip a little.")
        driver.wait_for(
            lambda: driver.assistant_candidate_visible()
            or "locked" in driver.assistant_status_text().lower(),
            description="the locked-track refusal",
            timeout_ms=_WAIT_MS,
        )
        assert _baseline(window, source) == locked
    finally:
        _dispose_window(window, app)


def _lock_request(state):
    from movix.editing import ProjectEditRequest, SetTrackLockEdit

    return ProjectEditRequest(
        expected=state.editing.version,
        operations=(SetTrackLockEdit("track-1", True),),
        name="Lock the track",
    )


def test_a_late_answer_for_a_changed_timeline_is_stale_not_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A frozen baseline that moved on refuses the answer with zero writes."""

    import threading

    gate = threading.Event()
    providers = _Providers(_AnsweringFactory(_trim_last_clip), gate)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.select_assistant_asset_scope("project")
        driver.type_assistant_draft("Trim the second clip.")
        driver.wait_for(
            lambda: driver.assistant_incremental_button().isEnabled(),
            description="the suggested-edits entry",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_incremental()
        provider = providers.providers[-1]
        driver.wait_for(
            provider.started.is_set,
            description="the frozen request",
            timeout_ms=_WAIT_MS,
        )
        # The user edits the Project while the request is in flight.
        session = _session(window)
        state = session.observe()
        session.editing.execute(
            _trim_request(state, "clip-1", "1")
        )
        changed = _baseline(window, source)
        gate.set()
        driver.wait_for(
            lambda: driver.assistant_candidate_visible()
            and "not generated" in driver.assistant_candidate_texts()[0].lower(),
            description="the stale refusal",
            timeout_ms=_WAIT_MS,
        )
        title, summary, status_text = driver.assistant_candidate_texts()
        assert "no longer matches" in status_text.lower()
        # A stale frozen baseline is not a transport failure: Retry is hidden
        # and only Regenerate (current Project) remains.
        assert driver.assistant_candidate_button_state("retry")[0] is False
        assert driver.assistant_candidate_button_state("regenerate")[0] is True
        # The refusal itself wrote nothing: only the user's own edit is there.
        assert _baseline(window, source) == changed
    finally:
        gate.set()
        _dispose_window(window, app)


def _trim_request(state, clip_id: str, new_end: str):
    from movix.editing import ProjectEditRequest, TrimClipEndEdit

    return ProjectEditRequest(
        expected=state.editing.version,
        operations=(TrimClipEndEdit(clip_id, Time.seconds(new_end)),),
        name="Director trim",
    )


def test_pre_send_summary_states_what_suggest_edits_sends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The authorization surface never reads as "only my text is sent"."""

    providers = _Providers(_AnsweringFactory(_trim_last_clip))
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.select_assistant_asset_scope("none")
        summary = driver.assistant_asset_summary_text()
        assert "No assets are attached: Send sends only your message." in summary
        # The same surface explains the explicit timeline entry beside it.
        assert (
            "Suggest edits sends the current timeline structure, even without "
            "attached assets: 1 editable track(s), 2 clip(s)." in summary
        )
        assert (
            "Timeline fields sent: track and clip identifiers, names, kinds, "
            "lock and sync-lock state, and exact record and source ranges."
            in summary
        )
        assert "Rough cut and Suggest edits write nothing until you review" in summary
        assert f"Sent to {_ENDPOINT}." in summary
        assert (
            "No media files, thumbnails, audio or video are uploaded by Send, "
            "Rough cut or Suggest edits." in summary
        )

        # Attaching assets adds their block but never replaces the timeline
        # explanation: both are what one explicit request would carry.
        driver.media_panel().select_asset("asset-alpha")
        driver.select_assistant_asset_scope("selection")
        driver.wait_for(
            lambda: "Selected assets (1)"
            in driver.assistant_asset_scope_labels()[1],
            description="the live Media Panel selection",
        )
        attached = driver.assistant_asset_summary_text()
        assert "Assets attached: 1 (Media Panel selection)." in attached
        assert (
            "Suggest edits sends the current timeline structure, even without "
            "attached assets: 1 editable track(s), 2 clip(s)." in attached
        )
        assert (
            "No media files, thumbnails, audio or video are uploaded by Send, "
            "Rough cut or Suggest edits." in attached
        )

        # Send still only sends the identity plus the message: no candidate is
        # created and the Project does not move.
        before = _baseline(window, source)
        _generate_plain_answer(driver)
        assert driver.assistant_candidate_visible() is False
        assert _baseline(window, source) == before
    finally:
        _dispose_window(window, app)


def _generate_plain_answer(driver: WorkspaceDriver) -> None:
    driver.select_assistant_asset_scope("none")
    driver.type_assistant_draft("Suggest an opening.")
    driver.click_assistant_send()
    driver.wait_for(
        lambda: driver.assistant_transcript_texts()[-1]
        == "A read-only suggestion.",
        description="the plain answer",
        timeout_ms=_WAIT_MS,
    )


@pytest.mark.parametrize(("width", "height"), ((360, 420), (420, 620)))
@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_small_window_keeps_the_timeline_authorization_reachable(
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
    providers = _Providers(_AnsweringFactory(_trim_last_clip))
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, providers=providers
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        driver.select_assistant_asset_scope("none")
        floating = driver.assistant_window()
        floating.resize(width, height)
        driver.process_events()
        driver.wait_for(
            lambda: floating.height() >= height,
            description="the resized assistant window",
            timeout_ms=_WAIT_MS,
        )
        panel = window._current_runtime().workspace_layout.assistant.panel
        scroll = driver.assistant_asset_context_scrollable_area()
        viewport = scroll.viewport()
        label = panel.findChild(QLabel, "movix-assistant-asset-summary")
        assert label is not None and label.isVisible()

        _value, maximum = driver.assistant_asset_context_scroll_state()
        assert maximum >= 0
        assert scroll.widget().height() >= viewport.height()

        summary = driver.assistant_asset_summary_text()
        marker = (
            "1 editable track(s), 2 clip(s)"
            if locale == "en"
            else "1 条可编辑轨道、2 个片段"
        )
        assert marker in summary
        if locale == "zh_CN":
            assert "建议剪辑会发送当前时间线结构" in summary
            assert "未附带素材：Send 只发送你的消息。" in summary
        else:
            assert "Suggest edits sends the current timeline structure" in summary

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

        assert panel.draft.isVisible() and panel.draft.height() > 0
        assert driver.assistant_incremental_button().isEnabled()

        image = panel.asset_context_content.grab().toImage()
        assert image.pixelColor(2, 2).alpha() == 255
        assert image.pixelColor(2, 2).name().upper() == (
            theme.tokens.panel.upper()
        )
    finally:
        _dispose_window(window, app)
        translation.close()
        theme._restore_application_visuals()
