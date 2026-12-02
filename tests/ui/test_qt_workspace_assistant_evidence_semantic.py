"""The bounded read-only evidence follow-up of one voice-over task.

Only the provider is scripted. The take, the transcript and the pause
measurement are real: the follow-up round reads the transcript window and the
measured pause detail from the evidence the task already froze, and the second
generation request carries that bounded evidence and nothing else. Frames are a
*separate* category: asking for them shows a new authorization review, and
declining it reads nothing and sends no picture. A candidate revision is capped
and is a typed failure at the cap.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Callable

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the decoded voice-over path",
)

from movix.app._ai_provider import (  # noqa: E402
    AiChatRequest,
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import Time  # noqa: E402
from tests.ui.support.assistant_ai_fakes import (  # noqa: E402
    make_assistant_gateway,
)
from tests.ui.test_qt_workspace_assistant_edit_task_semantic import (  # noqa: E402
    _wait_apply_settled,
)
from tests.ui.test_qt_workspace_assistant_voiceover_semantic import (  # noqa: E402
    _ASSET_ID,
    _TRANSCRIPT,
    _WAIT_MS,
    _fence,
    _images,
    _newline,
    _open_review,
    _open_workspace,
    _plan_text,
    _project_baseline,
    _project_facts,
    _system_text,
    _transcript_file,
    _wait_candidate_preview,
    _whole_request_text,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_EVIDENCE_SCHEMA = "movix.ai.evidence-followup.v1"


def _followup(*requests: dict[str, object]) -> str:
    return _fence({"schema": _EVIDENCE_SCHEMA, "requests": list(requests)})


def _request(
    kind: str,
    *,
    start: str,
    end: str,
    stream_id: str = "stream-voiceover-a",
    reason: str = "the cut needs this part of the take",
) -> dict[str, object]:
    return {
        "kind": kind,
        "asset_id": _ASSET_ID,
        "stream_id": stream_id,
        "start_seconds": start,
        "end_seconds": end,
        "reason": reason,
    }


class _QueueProvider:
    """Answers each request from a scripted list, in order."""

    def __init__(self, owner: "_QueueFactory") -> None:
        self.owner = owner
        self.requests: list[AiChatRequest] = []

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        self.requests.append(request)
        answer = self.owner.next_answer(request)
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=answer,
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
        raise AssertionError("the voice-over flow never probes")


class _QueueFactory:
    def __init__(self, answers: list[object]) -> None:
        self.answers = list(answers)
        self.fallback = answers[-1] if answers else _plan_text(out_seconds="4.2")
        self.providers: list[_QueueProvider] = []

    def next_answer(self, request: AiChatRequest) -> str:
        answer = self.answers.pop(0) if self.answers else self.fallback
        if callable(answer):
            return answer(request)
        return str(answer)

    def factory(self, config, api_key) -> _QueueProvider:
        provider = _QueueProvider(self)
        self.providers.append(provider)
        return provider

    @property
    def requests(self) -> list[AiChatRequest]:
        return [
            request
            for provider in self.providers
            for request in provider.requests
        ]


def _gateway(tmp_path: Path, factory: _QueueFactory):
    gateway, _owner, _keys = make_assistant_gateway(
        tmp_path, providers=factory
    )
    return gateway


def _wait_requests(driver, factory: _QueueFactory, count: int) -> None:
    driver.wait_for(
        lambda: len(factory.requests) >= count,
        description=f"evidence request {count}",
        timeout_ms=_WAIT_MS,
    )


def _wait_preview_phase(driver) -> None:
    """Wait until the task is really settled on the presented candidate."""

    driver.wait_for(
        lambda: "Cut ready" in driver.assistant_edit_task_text(),
        description="the previewed candidate phase",
        timeout_ms=_WAIT_MS,
    )
    driver.wait_for(
        lambda: driver.assistant_edit_task_button_state("revise")
        == (True, True),
        description="the revision actions",
        timeout_ms=_WAIT_MS,
    )


def test_a_followup_round_adds_bounded_evidence_then_previews_and_applies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _QueueFactory(
        [
            _followup(
                _request("transcript_window", start="3", end="5.4"),
                _request("pause_detail", start="2.2", end="4.5"),
            ),
            _plan_text(out_seconds="4.2"),
        ]
    )
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, _gateway(tmp_path, factory)
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    before = _project_baseline(window, source)
    try:
        _open_review(driver, transcript)
        # The review already explains the bounded follow-up option and its
        # limits; reviewing still sends nothing.
        assert factory.requests == []
        driver.click_assistant_edit_task("start")
        _wait_requests(driver, factory, 2)

        first, second = factory.requests
        # The first request offers the closed follow-up option.
        assert _EVIDENCE_SCHEMA in _system_text(first)
        assert _images(first) == []
        # The second request carries exactly the bounded local evidence: the
        # transcript window and the measured pauses of the requested ranges.
        system = _system_text(second)
        assert _EVIDENCE_SCHEMA in system
        assert "movix.ai.transcript-window.v1" in system
        assert "movix.ai.pause-detail.v1" in system
        assert '"pauses_seconds"' in system
        assert '"rounds_used": 1' in system
        assert "第二个论据是校验" in system
        assert _images(second) == []
        whole = _whole_request_text(second)
        for token in ("voiceover.srt", str(transcript), "voiceover.mp4"):
            assert token not in whole, token

        # Nothing is written and the Project is untouched before the Apply.
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert state.project.timeline.clips == ()
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )
        assert driver.assistant_edit_task_texts()[1].endswith(
            "Evidence follow-up rounds used: 1 of 3."
        )

        _wait_candidate_preview(driver)
        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the written cut",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, driver.assistant_panel())
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.project.timeline.duration == Time.seconds("4.2")

        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 0,
            description="the whole cut to undo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.clips == ()
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 1,
            description="the same cut to redo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.duration == Time.seconds(
            "4.2"
        )
    finally:
        _dispose_window(window, app)


def test_a_frame_request_needs_a_new_authorization_and_a_refusal_is_honest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _QueueFactory(
        [
            _followup(
                _request(
                    "frames",
                    start="0.4",
                    end="1",
                    stream_id="stream-voiceover-v",
                )
            ),
            _plan_text(out_seconds="4.2"),
        ]
    )
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, _gateway(tmp_path, factory)
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    before = _project_baseline(window, source)
    try:
        _open_review(driver, transcript)
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_button_state("evidence-refuse")
            == (True, True),
            description="the new-category evidence review",
            timeout_ms=_WAIT_MS,
        )
        evidence = driver.assistant_task_evidence_text()
        assert "Low-resolution representative frames" in evidence
        assert "0.4" in evidence and "1" in evidence
        assert "New data category: image." in evidence
        assert "api.example.com" in evidence
        # Nothing was decoded or sent while the review is open.
        assert len(factory.requests) == 1
        assert _images(factory.requests[0]) == []

        driver.click_assistant_edit_task("evidence-refuse")
        _wait_requests(driver, factory, 2)
        second = factory.requests[1]
        # The refusal is a recorded fact, not a silent alternative category.
        assert _images(second) == []
        system = _system_text(second)
        assert '"refused"' in system
        assert "ai_evidence_category_not_authorized" in system
        assert '"frames_sent": 0' in system
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )

        _wait_candidate_preview(driver)
        # Stop at the preview: the withdrawn task writes nothing.
        driver.click_assistant_edit_task("cancel")
        driver.wait_for(
            lambda: "cancelled"
            in driver.assistant_edit_task_texts()[2].lower(),
            description="the withdrawn task",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        assert session.observe().project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


def test_candidate_revisions_are_structured_capped_and_write_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _QueueFactory(
        [
            _plan_text(out_seconds="4.2"),
            _plan_text(out_seconds="3.52"),
            _plan_text(out_seconds="3"),
            _plan_text(out_seconds="2.8"),
        ]
    )
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, _gateway(tmp_path, factory)
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    before = _project_baseline(window, source)
    try:
        _open_review(driver, transcript)
        driver.click_assistant_edit_task("start")
        _wait_candidate_preview(driver)
        assert driver.assistant_edit_task_button_state("revise") == (
            True,
            True,
        )
        reasons = driver.assistant_task_revision_reasons()
        assert [value for _text, value in reasons] == [
            "cut_mid_sentence",
            "pause_too_short",
            "missing_sentence_context",
            "duration_off_target",
            "user_keep_or_remove",
        ]
        playhead = _project_baseline(window, source)["playhead"]

        driver.select_assistant_task_revision_reason("cut_mid_sentence")
        driver.type_assistant_task_revision_note("keep the first argument whole")
        driver.click_assistant_edit_task("revise")
        _wait_requests(driver, factory, 2)
        revision_system = _system_text(factory.requests[1])
        assert "movix.ai.candidate-revision.v1" in revision_system
        assert "cut_mid_sentence" in revision_system
        assert "keep the first argument whole" in revision_system
        _wait_preview_phase(driver)
        _wait_candidate_preview(driver)

        # A revision is not a write: the Project and the record playhead stay.
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert state.project.timeline.clips == ()
        assert _project_baseline(window, source)["playhead"] == playhead
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )

        # Second revision is still allowed; the third is the typed cap.
        driver.select_assistant_task_revision_reason("duration_off_target")
        driver.click_assistant_edit_task("revise")
        _wait_requests(driver, factory, 3)
        _wait_preview_phase(driver)
        _wait_candidate_preview(driver)
        driver.select_assistant_task_revision_reason("missing_sentence_context")
        driver.click_assistant_edit_task("revise")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task not completed",
            description="the capped revision",
            timeout_ms=_WAIT_MS,
        )
        state_text = driver.assistant_edit_task_texts()[2]
        assert "ai_candidate_revision_limit" in state_text
        assert len(factory.requests) == 3
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.project.timeline.clips == ()
    finally:
        _dispose_window(window, app)


def test_a_project_change_during_the_evidence_review_reads_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The frozen task never reads evidence for a Project that moved."""

    factory = _QueueFactory(
        [
            _followup(
                _request(
                    "frames",
                    start="0.4",
                    end="1",
                    stream_id="stream-voiceover-v",
                )
            ),
            _plan_text(out_seconds="4.2"),
        ]
    )
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, _gateway(tmp_path, factory)
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    try:
        _open_review(driver, transcript)
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_button_state("evidence-refuse")
            == (True, True),
            description="the new-category evidence review",
            timeout_ms=_WAIT_MS,
        )
        # One committed Project edit moves the facts the task was frozen on.
        assert window._dispatch_track_add() is not None
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the Project edit",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_edit_task("evidence-allow")
        driver.wait_for(
            lambda: "no longer matches" in driver.assistant_edit_task_text(),
            description="the stale task",
            timeout_ms=_WAIT_MS,
        )
        # No evidence request was sent for the moved Project.
        assert len(factory.requests) == 1
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert state.editing.history.next_undo.name != "AI rough cut"
        assert state.project.timeline.clips == ()
        assert driver.assistant_candidate_button_state("apply")[0] is False
    finally:
        _dispose_window(window, app)
