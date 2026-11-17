"""Edit mode through the real Workspace, Assistant, Media Panel and Monitor.

One Send in Edit mode opens one review; confirming it authorizes the whole loop
the review listed - generating the cut *and* writing it into the Timeline - and
nothing else. These tests drive the real panel controls and capture the actual
provider request on the production gateway seam.

Pinned here: Chat stays read-only; the review is shown before anything is sent
or written; one click on "Generate and apply" is the only confirmation, and the
Clips appear without a second Apply; unchecking the frame analysis sends no
picture and decodes nothing; the frozen authorization does not follow a later
selection change; a Sequence that already carries content routes to the
incremental format instead of being cleared; a moved baseline or changed
destination ends the task with no write; Stop and a closed assistant leave no
late candidate and no Clip.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import pytest

from movix.app._ai_edit_task import AiEditTaskPhase
from movix.app._ai_provider import (
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import Time, create_project_semantic_snapshot
from movix.app._ai_provider_fakes import FakeChatScript, provider_failure

from tests.ui.support.assistant_ai_fakes import make_assistant_gateway
from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: F401
    _assistant_ai_scope,
    _open_assistant,
    _open_workspace,
    _project_baseline,
    _request,
    _session,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_assistant_incremental_semantic import (
    _CONTEXT_MARKER,
    _trim_last_clip,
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


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _fence(document: dict[str, object]) -> str:
    return (
        "Here is the cut.\n\n```json\n"
        + json.dumps(document, ensure_ascii=False)
        + "\n```"
    )


def _plan_text(*, asset: str = "asset-alpha") -> str:
    return _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": asset,
                    "stream_id": f"{asset}-video",
                    "source_in_seconds": "0",
                    "source_out_seconds": "3",
                    "audio": "original",
                    "note": "opening",
                }
            ],
            "assumptions": ["the material is longer than the request"],
            "unsupported": [],
        }
    )


def _system_text(request) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def _user_text(request) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.USER
    )


def _images(request) -> list[object]:
    return [
        image
        for message in request.messages
        for image in message.images
    ]


def _open_edit_mode(driver: WorkspaceDriver) -> None:
    driver.select_assistant_mode("edit")


def _send_edit_request(driver: WorkspaceDriver, text: str) -> None:
    driver.type_assistant_draft(text)
    driver.click_assistant_send()
    driver.wait_for(
        driver.assistant_edit_task_visible,
        description="the edit-task review",
        timeout_ms=_WAIT_MS,
    )


def _wait_candidate(driver: WorkspaceDriver) -> None:
    driver.wait_for(
        driver.assistant_candidate_visible,
        description="the generated candidate",
        timeout_ms=_WAIT_MS,
    )


class _IncrementalAnsweringProvider:
    """Answer the incremental request from the frozen timeline context.

    The answer is a real model answer for this context: it copies the identity
    facts Movix sent and proposes one legal trim, so the local parser, the
    review and the one transaction all run unchanged.
    """

    def __init__(self) -> None:
        self.script = FakeChatScript()
        self.requests: list[object] = []

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.requests.append(request)
        system = _system_text(request)
        index = system.find(_CONTEXT_MARKER)
        if index < 0:
            raise AssertionError("the request carried no timeline context")
        payload = json.loads(system[index + len(_CONTEXT_MARKER):])
        document = _trim_last_clip(payload)
        document["authorization_id"] = payload["authorization_id"]
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=_fence(document),
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )

    def probe(self, *, timeout_seconds: float) -> None:
        raise AssertionError("the incremental flow never probes")


class _IncrementalProviders:
    """The provider factory of the incremental request."""

    def __init__(self) -> None:
        self.providers: list[_IncrementalAnsweringProvider] = []

    def factory(self, config, api_key) -> _IncrementalAnsweringProvider:
        provider = _IncrementalAnsweringProvider()
        self.providers.append(provider)
        return provider


def _wait_applied(driver: WorkspaceDriver) -> None:
    """Wait for the one confirmed loop to write its Clips."""

    driver.wait_for(
        lambda: "Written to the Timeline"
        in driver.assistant_edit_task_texts()[2],
        description="the applied edit task",
        timeout_ms=_WAIT_MS,
    )


# -- behaviour -------------------------------------------------------------


def test_chat_stays_read_only_and_edit_mode_reviews_before_sending(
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
        assert driver.assistant_mode() == "chat"
        assert driver.assistant_send_text() == "Send"
        providers.use_script(FakeChatScript(deltas=("A suggestion.",)))
        driver.select_assistant_asset_scope("project")
        driver.type_assistant_draft("Suggest an opening.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()[-1] == "A suggestion.",
            description="the plain chat answer",
            timeout_ms=_WAIT_MS,
        )
        # Chat never opens the edit-task surface and never asks for a plan.
        assert driver.assistant_edit_task_visible() is False
        assert "movix.ai.rough-cut.v1" not in _system_text(_request(providers))
        assert _images(_request(providers)) == []

        # Edit mode: Send opens one review instead of sending the text.
        requests_before = len(providers.providers)
        _open_edit_mode(driver)
        assert driver.assistant_send_text() == "Start edit"
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a five second highlight reel.")
        assert len(providers.providers) == requests_before
        title, summary, state = driver.assistant_edit_task_texts()
        assert title == "Edit task (not started)"
        assert "Target Sequence: Program" in summary
        assert "Authorized assets (2):" in summary
        assert "Target length: not set" in summary
        assert "Audio: keep the original audio" in summary
        # No image model is configured, so the review says plainly that this
        # task has no visual evidence instead of pretending it does.
        assert "Generation basis: metadata only" in summary
        assert "No image model is configured" in summary
        assert driver.assistant_edit_analysis_enabled() is False
        assert driver.assistant_edit_analysis_checked() is False
        assert "Make a five second highlight reel." in summary
        assert "Nothing has been sent yet and the Project is unchanged." in (
            state
        )
        # The one confirmation discloses the write, its atomicity and Undo.
        assert "writing the resulting Clips into this Project" in state
        assert "If any step fails, nothing is written" in state
        assert "one Undo removes the whole batch" in state
        assert driver.assistant_edit_task_button("start").text() == (
            "Generate and apply"
        )
        assert driver.assistant_edit_task_button_state("start") == (True, True)
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key
    finally:
        _dispose_window(window, app)


def test_one_confirmed_task_generates_and_applies_as_one_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    runtime = window._current_runtime()
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a five second highlight reel.")
        # The two reviewable requirements are real inputs of the request.
        driver.type_assistant_edit_duration("5")
        driver.choose_assistant_edit_audio("silent")
        assert "Target length: 5 s" in driver.assistant_edit_task_texts()[1]
        assert "Audio: silent" in driver.assistant_edit_task_texts()[1]
        assert "about 5 s" in driver.assistant_edit_task_texts()[1]
        # Nothing has been sent or written while the review is open.
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        # One click is the whole confirmation: it authorizes the generation and
        # the write, so no second Apply is ever required.
        driver.click_assistant_edit_task("start")
        _wait_applied(driver)
        # Exactly one request was sent, and it carries the frozen task.
        request = _request(providers)
        assert "movix.ai.rough-cut.v1" in _system_text(request)
        user_text = _user_text(request)
        assert "Make a five second highlight reel." in user_text
        assert "Requirements confirmed by the user in Movix:" in user_text
        assert "about 5 s" in user_text
        assert "silent" in user_text
        assert _images(request) == []

        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="one edit-task history entry",
            timeout_ms=_WAIT_MS,
        )
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.state.is_dirty is True
        # The Timeline really carries the written Clip, and the one candidate
        # surface is now its applied detail view rather than a second Apply.
        written = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert len(written.items) == 1
        assert state.project.timeline.duration == Time.seconds(3)
        assert "applied" in driver.assistant_candidate_texts()[0]
        assert driver.assistant_candidate_button_state("apply") == (
            False,
            False,
        )
        # The applied state reports what was written, on which track, for how
        # long, with which audio policy and that one Undo reverts it.
        applied_text = driver.assistant_edit_task_texts()[2]
        assert driver.assistant_edit_task_texts()[0] == "Edit task (applied)"
        assert "Generated Clips: 1" in applied_text
        assert "Total duration: 3 s" in applied_text
        assert "Audio: each clip keeps its own audio streams." in applied_text
        assert "One Undo removes the whole batch" in applied_text
        # The task never opened an isolated candidate preview.
        assert runtime.preview_runtime.candidate_preview_active is False

        # One Undo reverts the whole batch, one Redo restores it, and the
        # whole loop left exactly one history entry.
        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 0,
            description="the whole task to undo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.clips == ()
        assert session.observe().editing.history.can_undo is False
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 1,
            description="the same task to redo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.entry_count == 1
        assert len(
            session.observe().project.timeline.clips
        ) == 1
    finally:
        _dispose_window(window, app)


def test_unchecking_the_frame_authorization_sends_no_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a two second cut.")
        summary = driver.assistant_edit_task_texts()[1]
        # The one review carries the full image disclosure of the analysis
        # contract, without a second dialog for the same authorization.
        assert "Representative frames:" in summary
        assert "This request uploads low-resolution pictures." in summary
        assert "Image model: vision-test." in summary
        assert driver.assistant_edit_analysis_checked() is True
        assert driver.assistant_edit_analysis_enabled() is True
        assert window.workspace.media_thumbnail_owner.active_work_count == 0

        # Unchecking it is the explicit metadata-only choice: no frame is
        # decoded, no image is sent, and the review says there is no evidence.
        driver.click_assistant_edit_analysis()
        driver.wait_for(
            lambda: not driver.assistant_edit_analysis_checked(),
            description="the frame analysis to be withdrawn",
            timeout_ms=_WAIT_MS,
        )
        summary = driver.assistant_edit_task_texts()[1]
        assert "Representative frames:" not in summary
        assert "Generation basis: metadata only" in summary
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.click_assistant_edit_task("start")
        _wait_candidate(driver)
        requests = [
            request for provider in providers.providers
            for request in provider.requests
        ]
        assert len(requests) == 1
        assert _images(requests[0]) == []
        assert "movix.ai.visual-analysis.v1" not in _system_text(requests[0])
        assert window.workspace.media_thumbnail_owner.active_work_count == 0
    finally:
        _dispose_window(window, app)


def test_a_used_sequence_routes_to_the_incremental_format(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a three second cut.")
        assert "Candidate format: sequential rough cut" in (
            driver.assistant_edit_task_texts()[1]
        )
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.click_assistant_edit_task("start")
        _wait_applied(driver)
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the applied cut",
            timeout_ms=_WAIT_MS,
        )
        filled = _session(window).observe().project
        assert filled.timeline.get_track(
            filled.sequence.main_media_track_id
        ).items

        # The same Sequence now carries content. The confirmed task routes to
        # the existing incremental format instead of clearing, rebuilding or
        # re-ordering the Timeline, and the review says so before it starts.
        incremental = _IncrementalProviders()
        gateway._provider_factory = incremental.factory
        before = _project_baseline(window, source)
        _send_edit_request(driver, "Trim the last clip a little.")
        review = driver.assistant_edit_task_texts()[1]
        assert "Candidate format: incremental timeline edit" in review
        assert "nothing is cleared, overwritten" in review
        assert driver.assistant_edit_task_button_state("start") == (
            True,
            True,
        )
        after_review = _project_baseline(window, source)
        assert after_review["snapshot"] == before["snapshot"]
        assert after_review["history"] == before["history"]

        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 2,
            description="the applied incremental edit",
            timeout_ms=_WAIT_MS,
        )
        request = _request(incremental)
        assert "movix.ai.timeline-edit.v1" in _system_text(request)
        assert "movix.ai.rough-cut.v1" not in _system_text(request)
        assert "Trim the last clip a little." in _user_text(request)
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI timeline edit"
        # The existing content is still there: it was shortened, not replaced.
        assert len(filled.timeline.clips) == len(state.project.timeline.clips)
        _wait_applied(driver)
        applied_text = driver.assistant_edit_task_texts()[2]
        assert "Changed Clips: 1" in applied_text
        assert "Total duration: 2 s" in applied_text

        # One Undo restores the previous cut, one Redo re-applies the trim.
        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 1,
            description="the incremental edit to undo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.duration == Time.seconds(3)
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 2,
            description="the incremental edit to redo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.duration == Time.seconds(2)
    finally:
        _dispose_window(window, app)


def test_the_frozen_authorization_ignores_a_later_selection_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.media_panel().select_asset("asset-alpha")
        driver.select_assistant_asset_scope("selection")
        _send_edit_request(driver, "Cut the selected asset.")
        assert "Authorized assets (1): Alpha clip" in (
            driver.assistant_edit_task_texts()[1]
        )
        providers.use_script(
            FakeChatScript(
                deltas=(_plan_text(asset="asset-alpha"),),
                start_delay_seconds=0.4,
            )
        )
        driver.click_assistant_edit_task("start")
        # While the request runs the selection moves to another asset: the
        # frozen authorization is what the provider is asked about.
        driver.media_panel().select_asset("asset-bravo")
        _wait_candidate(driver)
        request = _request(providers)
        system = _system_text(request)
        assert "asset-alpha" in system
        assert "asset-bravo" not in system
        assert "Candidate rough cut" in driver.assistant_candidate_texts()[0]
    finally:
        _dispose_window(window, app)


def test_stop_withdraws_the_task_and_leaves_no_late_candidate(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a three second cut.")
        providers.use_script(
            FakeChatScript(
                deltas=(_plan_text(),),
                start_delay_seconds=0.5,
                honour_cancel=True,
            )
        )
        driver.click_assistant_edit_task("start")
        driver.click_assistant_cancel()
        driver.wait_for(
            lambda: "cancelled" in driver.assistant_edit_task_texts()[2].lower(),
            description="the cancelled task phase",
            timeout_ms=_WAIT_MS,
        )
        # A late answer of the withdrawn request can never become a candidate.
        driver.wait_for(
            lambda: providers.providers[-1].script.finished.is_set(),
            description="the scripted provider to finish",
            timeout_ms=_WAIT_MS,
        )
        driver.process_events()
        assert driver.assistant_candidate_visible() is False
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
    finally:
        _dispose_window(window, app)


def test_an_unparseable_answer_fails_the_step_without_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a three second cut.")
        # The model answers with prose only: no closed candidate, no write.
        providers.use_script(FakeChatScript(deltas=("I would cut it here.",)))
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task not completed",
            description="the failed generation step",
            timeout_ms=_WAIT_MS,
        )
        state_text = driver.assistant_edit_task_texts()[2]
        assert "Step that failed: candidate generation" in state_text
        # Nothing reached the Project, and the confirmed task offers its own
        # recovery entries instead of a half-written result.
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        assert session.observe().project.timeline.clips == ()
        assert driver.assistant_edit_task_button_state("start")[0] is False
        assert driver.assistant_edit_task_button_state("retry") == (
            True,
            True,
        )
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key
    finally:
        _dispose_window(window, app)


def test_the_task_stop_withdraws_a_running_step_without_writing(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a three second cut.")
        script = providers.use_script(
            FakeChatScript(
                deltas=(_plan_text(),),
                start_delay_seconds=0.5,
                honour_cancel=True,
            )
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_button_state("cancel")
            == (True, True),
            description="the stop entry while running",
            timeout_ms=_WAIT_MS,
        )
        # The review's own button is now the user's Stop: one click withdraws
        # the step that is running.
        driver.click_assistant_edit_task("cancel")
        driver.wait_for(
            lambda: "The task was cancelled"
            in driver.assistant_edit_task_texts()[2],
            description="the cancelled task",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            script.finished.is_set,
            description="the scripted provider to stop",
            timeout_ms=_WAIT_MS,
        )
        for _ in range(10):
            driver.process_events()
        assert driver.assistant_candidate_visible() is False
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        assert session.observe().project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


# -- the commit boundary of the automatic Apply ----------------------------


def _in_commit_pump(
    monkeypatch: pytest.MonkeyPatch,
    panel: object,
    action,
) -> list[bool]:
    """Run one real user action inside the Apply's own event pump.

    The composition root already commits the input method and pumps pending Qt
    events before it dispatches the Apply. This helper only controls *when*
    the already scheduled pump delivers, so the user's real control click lands
    in that window instead of racing it; the action itself is a real click on a
    real control. ``_task_applying`` is the panel's reservation of the one
    Apply, so the two conditions together identify exactly that window.
    """

    from PySide6.QtWidgets import QApplication

    original = QApplication.processEvents
    fired: list[bool] = []

    def pump(*args, **kwargs):
        # ``processEvents`` is static, so an instance call also passes the
        # application as the first argument; forward exactly what the caller
        # would have forwarded.
        forwarded = (
            args[1:] if args and isinstance(args[0], QApplication) else args
        )
        if (
            not fired
            and panel._task_applying
            and panel.ai_session.edit_task.phase
            is AiEditTaskPhase.APPLYING
        ):
            fired.append(True)
            action()
        return original(*forwarded, **kwargs)

    monkeypatch.setattr(QApplication, "processEvents", pump)
    return fired


def _apply_facts(session) -> dict[str, object]:
    """Every fact an automatic Apply must leave exactly as it was."""

    observation = session.observe()
    return {
        "project": create_project_semantic_snapshot(observation.project),
        "history": observation.editing.history,
        "dirty": observation.state.is_dirty,
        "revision": observation.state.project_revision,
        "version": observation.editing.version,
    }


def _wait_apply_settled(driver: WorkspaceDriver, panel: object) -> None:
    """Wait until the Apply really ended instead of assuming it did."""

    driver.wait_for(
        lambda: not panel._task_applying,
        description="the automatic Apply to settle",
        timeout_ms=_WAIT_MS,
    )
    for _ in range(10):
        driver.process_events()


def test_closing_the_assistant_inside_the_commit_pump_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    panel = driver.assistant_panel()
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        before = _apply_facts(session)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        fired = _in_commit_pump(
            monkeypatch, panel, driver.click_assistant_collapse
        )
        driver.click_assistant_edit_task("start")
        # The close was delivered by the Apply's own pump, so the write had to
        # re-prove its authorization afterwards.
        driver.wait_for(
            lambda: bool(fired),
            description="the close inside the commit pump",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, panel)
        assert panel.ai_session.edit_task.phase is AiEditTaskPhase.CANCELLED
        # The withdrawn write left no Clip, no history entry, no dirty flag,
        # no revision and no redo branch behind.
        assert _apply_facts(session) == before
        assert session.observe().project.timeline.clips == ()
        assert driver.assistant_presented() == "hidden"
    finally:
        _dispose_window(window, app)


def test_stop_inside_the_commit_pump_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    panel = driver.assistant_panel()
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        before = _apply_facts(session)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        fired = _in_commit_pump(
            monkeypatch,
            panel,
            lambda: driver.click_assistant_edit_task("cancel"),
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: bool(fired),
            description="the Stop inside the commit pump",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, panel)
        # The same Stop the user pressed is what the panel still shows: the
        # Apply did not resurrect the task to report a write it could not
        # make.
        assert panel.ai_session.edit_task.phase is AiEditTaskPhase.CANCELLED
        assert "The task was cancelled" in (
            driver.assistant_edit_task_texts()[2]
        )
        assert _apply_facts(session) == before
        assert session.observe().project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


def test_a_destination_change_inside_the_commit_pump_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    panel = driver.assistant_panel()
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        before = _apply_facts(session)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        fired = _in_commit_pump(
            monkeypatch, panel, lambda: _save_destination(driver)
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: bool(fired),
            description="the settings change inside the commit pump",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, panel)
        # The confirmed task belongs to the destination that was reviewed,
        # so the new one ends it instead of receiving the write.
        assert panel.ai_session.edit_task.phase is (
            AiEditTaskPhase.TARGET_CHANGED
        )
        assert "The AI service this task was confirmed for changed" in (
            driver.assistant_edit_task_texts()[2]
        )
        assert _apply_facts(session) == before
        assert session.observe().project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


def test_a_replaced_task_inside_the_commit_pump_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    panel = driver.assistant_panel()
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        before = _apply_facts(session)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        # The review's own regenerate entry re-freezes the task from the
        # current Project, so the candidate the old task produced no longer has
        # a task.
        fired = _in_commit_pump(
            monkeypatch,
            panel,
            lambda: driver.click_assistant_candidate("regenerate"),
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: bool(fired),
            description="the task replacement inside the commit pump",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, panel)
        assert panel.ai_session.edit_task.phase is AiEditTaskPhase.REVIEW
        assert driver.assistant_edit_task_texts()[0] == (
            "Edit task (not started)"
        )
        # The old candidate writes nothing for the task that replaced it.
        assert _apply_facts(session) == before
        assert session.observe().project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


def test_a_tab_change_inside_the_commit_pump_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    panel = driver.assistant_panel()
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        before = _apply_facts(session)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        fired = _in_commit_pump(
            monkeypatch,
            panel,
            lambda: _new_named_project(
                window, tmp_path / "tab-b.movix", "Tab B"
            ),
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: bool(fired),
            description="the tab change inside the commit pump",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, panel)
        # A task of a tab that is no longer current writes into no Project
        # at all, and its own tab keeps the untouched baseline.
        assert panel.ai_session.edit_task.phase is AiEditTaskPhase.STALE
        assert _apply_facts(session) == before
        assert session.observe().project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


def test_a_project_change_makes_the_task_stale_without_rebasing(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a three second cut.")
        providers.use_script(
            FakeChatScript(deltas=(_plan_text(),), start_delay_seconds=0.6)
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Generating the cut plan"
            in driver.assistant_edit_task_texts()[2],
            description="the running generation",
            timeout_ms=_WAIT_MS,
        )
        # One committed Project edit moves the frozen baseline while the
        # request is still running.
        assert window._dispatch_track_add() is not None
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the Project edit",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: "no longer matches"
            in driver.assistant_edit_task_texts()[2],
            description="the stale task phase",
            timeout_ms=_WAIT_MS,
        )
        # The late answer is never written and is not retried against the new
        # baseline: the task only reports that it no longer matches.
        assert driver.assistant_edit_task_button_state("retry")[0] is False
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert state.editing.history.next_undo.name != "AI rough cut"
        assert state.project.timeline.clips == ()

        # The recovery action is a new task frozen from the current Project,
        # not a rebase of the stale one.
        driver.reveal_assistant_edit_task("regenerate")
        driver.click_assistant_edit_task("regenerate")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task (not started)"
            or "empty video track" in driver.assistant_edit_task_text(),
            description="the new attempt after the stale task",
            timeout_ms=_WAIT_MS,
        )
        # The request text is preserved for the new attempt, and the fresh
        # resolution reports its own honest refusal (the Project now has a
        # Media track that is not the main one).
        assert driver.assistant_draft_text() == "Make a three second cut."
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose_window(window, app)


def test_an_edit_task_belongs_to_its_own_tab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a three second cut.")
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.click_assistant_edit_task("start")
        _wait_candidate(driver)

        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        # The new tab has its own Assistant: no task, no candidate and the
        # default Chat routing. The first tab's task never follows it here.
        assert driver.assistant_edit_task_visible() is False
        assert driver.assistant_candidate_visible() is False
        assert driver.assistant_mode() == "chat"
        assert driver.assistant_send_text() == "Send"
        assert driver.assistant_edit_task_texts()[0] == (
            "Edit task (not started)"
        )
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_the_edit_task_surface_is_reachable_at_the_small_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    locale: str, qt_render_font,
) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    theme = _QtSemanticThemeOwner(application=app)
    app.setFont(qt_render_font)
    translation = _QtTranslationOwner(application=app, _locale_name=locale)
    try:
        _open_assistant(driver)
        floating = driver.assistant_window()
        floating.resize(360, 420)
        driver.process_events()
        panel = window._current_runtime().workspace_layout.assistant.panel
        # The mode switch stays reachable in the header at the smallest window.
        mode = panel.mode_select
        assert mode.isVisible() and mode.isEnabled()
        assert panel.rect().contains(
            mode.mapTo(panel, mode.rect().bottomRight())
        )
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a five second highlight reel.")
        panel.grab().save(str(tmp_path / f"edit-task-{locale}.png"))
        if locale == "zh_CN":
            title, summary, _state = driver.assistant_edit_task_texts()
            assert title == "剪辑任务（尚未开始）"
            assert "目标 Sequence" in summary
            assert "生成依据" in summary
        # The review lives in the one reading area: scrolling it reaches every
        # action without squeezing the draft or Send out of the window.
        for action in ("start", "cancel"):
            driver.reveal_assistant_edit_task(action)
            button = driver.assistant_edit_task_button(action)
            assert button.isVisible() and button.isEnabled()
            top = button.mapTo(panel, QPoint(0, 0))
            bottom = button.mapTo(panel, button.rect().bottomRight())
            assert panel.rect().contains(top)
            assert panel.rect().contains(bottom)
        # The draft and Send stay usable while the review is scrolled.
        assert panel.draft.isVisible() and panel.send_button.isVisible()
        assert driver.assistant_edit_task_text() != ""

        # The same surface is reachable in the embedded narrow sidebar.
        driver.click_assistant_mode()
        driver.wait_for(
            lambda: driver.assistant_presented() == "sidebar",
            description="the embedded assistant sidebar",
            timeout_ms=_WAIT_MS,
        )
        panel = window._current_runtime().workspace_layout.assistant.panel
        driver.wait_for(
            driver.assistant_edit_task_visible,
            description="the review in the sidebar",
            timeout_ms=_WAIT_MS,
        )
        driver.reveal_assistant_edit_task("start")
        button = driver.assistant_edit_task_button("start")
        assert button.isVisible() and button.isEnabled()
        assert panel.rect().contains(
            button.mapTo(panel, button.rect().bottomRight())
        )
        assert panel.draft.isVisible() and panel.send_button.isVisible()

        # The running step keeps its one withdrawal reachable in the narrow
        # sidebar: a user can always stop before the Clips are written.
        driver.click_assistant_edit_analysis()
        driver.wait_for(
            lambda: not driver.assistant_edit_analysis_checked(),
            description="the metadata-only review",
            timeout_ms=_WAIT_MS,
        )
        providers.use_script(
            FakeChatScript(deltas=(_plan_text(),), start_delay_seconds=0.6)
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_button_state("cancel")
            == (True, True),
            description="the stop entry while running",
            timeout_ms=_WAIT_MS,
        )
        driver.reveal_assistant_edit_task("cancel")
        stop = driver.assistant_edit_task_button("cancel")
        assert panel.rect().contains(
            stop.mapTo(panel, stop.rect().bottomRight())
        )

        # The success state is reachable there too, with its own Undo advice.
        driver.wait_for(
            lambda: _session(window).observe().editing.history.entry_count
            == 1,
            description="the written batch",
            timeout_ms=_WAIT_MS,
        )
        driver.reveal_assistant_edit_task("regenerate")
        start_over = driver.assistant_edit_task_button("regenerate")
        assert start_over.isVisible()
        assert panel.rect().contains(
            start_over.mapTo(panel, start_over.rect().bottomRight())
        )
        status = panel.edit_view.state
        driver._scroll_to_widget(status, description="the applied status")
        assert panel.rect().contains(
            status.mapTo(panel, status.rect().topLeft())
        )
    finally:
        _dispose_window(window, app)
        translation.close()
        theme._restore_application_visuals()


# -- the frozen destination ------------------------------------------------


def _project_only(baseline: dict) -> dict:
    """Only this tab's Project facts: tab creation moves the workspace revision."""

    return {
        key: value
        for key, value in baseline.items()
        if key not in {"workspace_revision", "tab"}
    }


def _save_destination(
    driver: WorkspaceDriver, endpoint: str = "https://changed.example.com/v1"
) -> None:
    """Change the shared Assistant destination through the real settings."""

    driver.open_assistant_ai_settings()
    driver.type_assistant_ai_endpoint(endpoint)
    driver.type_assistant_ai_api_key("sk-test-not-a-real-key")
    driver.click_assistant_ai_save()
    driver.click_assistant_ai_back()


def test_a_settings_change_after_the_review_stops_the_task(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        summary = driver.assistant_edit_task_texts()[1]
        # The review discloses the real text destination, not only the image one.
        assert "Text request to" in summary
        assert "https://api.example.com/v1" in summary
        assert "model gpt-test." in summary

        _save_destination(driver)
        requests_before = len(providers.providers)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Nothing of the confirmed request was sent"
            in driver.assistant_edit_task_texts()[2],
            description="the changed-destination stop",
            timeout_ms=_WAIT_MS,
        )
        # The task ended before it could send anything to the new destination.
        assert len(providers.providers) == requests_before
        assert driver.assistant_candidate_visible() is False
        assert driver.assistant_edit_task_button_state("start")[0] is False
        assert _project_baseline(window, source) == before

        # A new destination only becomes usable through a new review, and that
        # review names it.
        driver.reveal_assistant_edit_task("regenerate")
        driver.click_assistant_edit_task("regenerate")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task (not started)",
            description="the new review for the new destination",
            timeout_ms=_WAIT_MS,
        )
        assert "https://changed.example.com/v1" in (
            driver.assistant_edit_task_texts()[1]
        )
    finally:
        _dispose_window(window, app)


def test_another_tab_changing_the_shared_settings_stops_the_task(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")

        # Another tab shares the one application-level destination.
        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        _open_assistant(driver)
        _save_destination(driver)
        driver.select_tab(0)
        driver.wait_for(
            lambda: driver.assistant_presented() == "window",
            description="the first tab's assistant again",
            timeout_ms=_WAIT_MS,
        )

        requests_before = len(providers.providers)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Nothing of the confirmed request was sent"
            in driver.assistant_edit_task_texts()[2],
            description="the changed-destination stop",
            timeout_ms=_WAIT_MS,
        )
        assert len(providers.providers) == requests_before
        assert driver.assistant_candidate_visible() is False
        assert _project_only(_project_baseline(window, source)) == (
            _project_only(before)
        )
    finally:
        _dispose_window(window, app)


def test_a_settings_change_before_a_retry_stops_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        providers.use_script(
            FakeChatScript(failure=provider_failure())
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task not completed",
            description="the failed generation step",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_edit_task_button_state("retry") == (
            True,
            True,
        )
        requests_before = len(providers.providers)
        _save_destination(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        driver.reveal_assistant_edit_task("retry")
        driver.click_assistant_edit_task("retry")
        driver.wait_for(
            lambda: "Nothing of the confirmed request was sent"
            in driver.assistant_edit_task_texts()[2],
            description="the retry destination stop",
            timeout_ms=_WAIT_MS,
        )
        # The frozen retry was not resent to the new destination either.
        assert len(providers.providers) == requests_before
        assert driver.assistant_candidate_visible() is False
        assert driver.assistant_edit_task_button_state("retry")[0] is False
    finally:
        _dispose_window(window, app)
def test_a_provider_that_cannot_start_ends_the_step_without_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    before = _project_baseline(window, source)
    escaped: list[BaseException] = []
    original_hook = sys.excepthook
    original_factory = gateway._provider_factory
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")

        def fail_to_start(config, api_key):
            raise RuntimeError("controlled provider startup failure")

        sys.excepthook = lambda kind, error, tb: escaped.append(error)
        gateway._provider_factory = fail_to_start
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task not completed",
            description="the failed generation step",
            timeout_ms=_WAIT_MS,
        )
        state = driver.assistant_edit_task_texts()[2]
        # The step is a typed failure of the generation stage, with its own
        # recovery entry: the task is not left spinning in "generating".
        assert "Step that failed: candidate generation" in state
        assert "The provider settings are incomplete." in state
        assert "Generating the cut plan" not in state
        assert escaped == []
        assert driver.assistant_candidate_visible() is False
        assert driver.assistant_edit_task_button_state("retry") == (
            True,
            True,
        )
        assert _project_baseline(window, source) == before
        assert session.observe().state.is_dirty is False

        # Once the provider can start again, Retry sends exactly one request.
        gateway._provider_factory = original_factory
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        requests_before = len(providers.providers)
        driver.reveal_assistant_edit_task("retry")
        driver.click_assistant_edit_task("retry")
        _wait_candidate(driver)
        assert len(providers.providers) == requests_before + 1
    finally:
        sys.excepthook = original_hook
        gateway._provider_factory = original_factory
        _dispose_window(window, app)


def test_closing_the_assistant_revokes_the_running_task(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        script = providers.use_script(
            FakeChatScript(
                deltas=(_plan_text(),),
                start_delay_seconds=0.4,
                honour_cancel=True,
            )
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Generating the cut plan"
            in driver.assistant_edit_task_texts()[2],
            description="the running generation",
            timeout_ms=_WAIT_MS,
        )
        # The one user close entry of the tab revokes the task.
        driver.click_assistant_collapse()
        driver.wait_for(
            lambda: driver.assistant_presented() == "hidden",
            description="the closed assistant",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: "The task was cancelled"
            in driver.assistant_edit_task_texts()[2],
            description="the cancelled task",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            script.finished.is_set,
            description="the scripted provider to stop",
            timeout_ms=_WAIT_MS,
        )
        for _ in range(10):
            driver.process_events()
        # No late answer became a candidate and nothing reached the Project.
        assert driver.assistant_candidate_visible() is False
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        # Re-opening the assistant shows the cancelled task, never a candidate.
        _open_assistant(driver)
        assert driver.assistant_candidate_visible() is False
        assert "The task was cancelled" in (
            driver.assistant_edit_task_texts()[2]
        )
    finally:
        _dispose_window(window, app)


def test_closing_the_floating_window_revokes_the_running_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        script = providers.use_script(
            FakeChatScript(
                deltas=(_plan_text(),),
                start_delay_seconds=0.4,
                honour_cancel=True,
            )
        )
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Generating the cut plan"
            in driver.assistant_edit_task_texts()[2],
            description="the running generation",
            timeout_ms=_WAIT_MS,
        )
        # The floating window's own close entry is the same user close.
        driver.assistant_window().close()
        driver.wait_for(
            lambda: driver.assistant_presented() == "hidden",
            description="the closed assistant window",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: "The task was cancelled"
            in driver.assistant_edit_task_texts()[2],
            description="the cancelled task",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            script.finished.is_set,
            description="the scripted provider to stop",
            timeout_ms=_WAIT_MS,
        )
        for _ in range(10):
            driver.process_events()
        assert driver.assistant_candidate_visible() is False
    finally:
        _dispose_window(window, app)


def test_moving_the_panel_between_presentations_keeps_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        providers.use_script(
            FakeChatScript(deltas=(_plan_text(),), start_delay_seconds=0.3)
        )
        driver.click_assistant_edit_task("start")
        # Moving the same panel into the sidebar is not a withdrawal.
        driver.click_assistant_mode()
        driver.wait_for(
            lambda: driver.assistant_presented() == "sidebar",
            description="the embedded assistant",
            timeout_ms=_WAIT_MS,
        )
        _wait_applied(driver)
        assert "applied" in driver.assistant_candidate_texts()[0]
    finally:
        _dispose_window(window, app)


def test_a_late_result_never_writes_after_the_tab_was_left(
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
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        script = providers.use_script(
            FakeChatScript(deltas=(_plan_text(),), start_delay_seconds=0.3)
        )
        driver.click_assistant_edit_task("start")
        # The user leaves this tab while the confirmed request is still running.
        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        driver.wait_for(
            script.finished.is_set,
            description="the provider to answer while the tab is hidden",
            timeout_ms=_WAIT_MS,
        )
        for _ in range(20):
            driver.process_events()
        # The late answer never becomes a Clip in either Project: the write of
        # a task that is not the current tab is refused, not deferred.
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().project.timeline.clips == ()
        assert session.observe().state.is_dirty is False
        driver.select_tab(0)
        driver.wait_for(
            lambda: driver.assistant_presented() == "window",
            description="the first tab's assistant again",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: "no longer matches"
            in driver.assistant_edit_task_texts()[2],
            description="the settled task after the tab returned",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.entry_count == 0
        assert driver.assistant_edit_task_button_state("retry")[0] is False
    finally:
        _dispose_window(window, app)


def test_closing_during_the_frame_step_never_sends_or_generates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(
        tmp_path, vision_model="vision-test"
    )
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    panel = driver.assistant_panel()
    started: list[object] = []

    def slow_start(plan):
        # A real decode takes time; this seam only delays its report so the
        # user's close lands inside the frames step instead of racing it.
        started.append(plan)
        return True

    monkeypatch.setattr(panel.ai_session, "start_sampling", slow_start)
    try:
        _open_assistant(driver)
        _open_edit_mode(driver)
        driver.select_assistant_asset_scope("project")
        _send_edit_request(driver, "Make a highlight reel.")
        assert driver.assistant_edit_analysis_checked() is True
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Analyzing the authorized representative frames"
            in driver.assistant_edit_task_texts()[2],
            description="the frames step",
            timeout_ms=_WAIT_MS,
        )
        assert started
        driver.click_assistant_collapse()
        driver.wait_for(
            lambda: "The task was cancelled"
            in driver.assistant_edit_task_texts()[2],
            description="the cancelled frames step",
            timeout_ms=_WAIT_MS,
        )
        # A cancelled frames step never continues into generation, and the
        # analysis request was never started.
        for _ in range(10):
            driver.process_events()
        assert providers.providers == []
        assert driver.assistant_candidate_visible() is False
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        _open_assistant(driver)
        assert "The task was cancelled" in (
            driver.assistant_edit_task_texts()[2]
        )
        assert driver.assistant_candidate_visible() is False
    finally:
        _dispose_window(window, app)
