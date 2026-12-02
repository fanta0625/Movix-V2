"""One Edit-mode request over real decoded media, end to end.

Only the provider is scripted. The frame analysis is decoded by the production
media owner from the real 160x96 ``preview_25fps.mp4`` fixture, the candidate is
validated and written on the production Program/Monitor/editing stack, and the
write is the one editing transaction.

Pinned here: one Send in Edit mode runs the authorized frames step, generates
the cut and writes the Clips without a second confirmation; the review decodes
nothing before it is confirmed; the generation request carries the frozen
analysis and no picture; the Clips appear on the real Timeline while the
Project stayed untouched until that single moment; the committed Project is
exactly the value the presented candidate's own operation batch produces; the
write is one history entry with one Undo and one Redo; and a generation that
fails after a successful analysis keeps that analysis and retries only the
generation.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import threading
from typing import Callable

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the decoded edit-task path",
)

from movix.app._ai_provider import (  # noqa: E402
    AiChatRequest,
    AiChatRole,
    AiFailure,
    AiFailureCode,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.app._ai_candidate_plan import (  # noqa: E402
    candidate_preview_project,
)
from movix.app._ai_edit_task import AiEditTaskPhase  # noqa: E402
from movix.core import Time, create_project_semantic_snapshot  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_media_semantic import (  # noqa: E402
    _ASSET_ID,
    _STREAM_ID,
    _open_workspace,
)
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: F401
    _assistant_ai_scope,
    _project_baseline,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_assistant_edit_task_semantic import (  # noqa: E402
    _wait_apply_settled,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_WAIT_MS = 40_000
_FRAME_IDS = ("a1f1", "a1f2", "a1f3", "a1f4")


def _open_assistant(driver: WorkspaceDriver) -> None:
    driver.open_assistant()
    driver.wait_for(
        lambda: driver.assistant_presented() == "window",
        description="the assistant window",
    )


def _fence(document: dict[str, object]) -> str:
    return (
        "Here it is.\n\n```json\n"
        + json.dumps(document)
        + "\n```"
    )


def _analysis_text() -> str:
    return _fence(
        {
            "schema": "movix.ai.visual-analysis.v1",
            "assets": [
                {
                    "asset_id": _ASSET_ID,
                    "stream_id": _STREAM_ID,
                    "frames": [
                        {
                            "frame_id": frame_id,
                            "visible": f"colour ramp {frame_id}",
                        }
                        for frame_id in _FRAME_IDS
                    ],
                    "description": "A synthetic colour ramp.",
                    "tags": ["abstract"],
                    "suggested_ranges": [
                        {
                            "start_seconds": "0",
                            "end_seconds": "1",
                            "reason": "the ramp is visible here",
                        }
                    ],
                    "limits": ["four static frames only"],
                }
            ],
            "unsupported": [],
        }
    )


def _plan_text() -> str:
    return _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": _ASSET_ID,
                    "stream_id": _STREAM_ID,
                    "source_in_seconds": "0",
                    "source_out_seconds": "1",
                    "audio": "silent",
                    "note": "the analyzed opening",
                }
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )


def _system_text(request: AiChatRequest) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def _images(request: AiChatRequest) -> list[object]:
    return [
        image
        for message in request.messages
        for image in message.images
    ]


class _AnsweringProvider:
    """Answer the analysis and generation requests from their own context."""

    def __init__(self, owner: "_AnsweringProviders") -> None:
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
        system = _system_text(request)
        if "movix.ai.visual-analysis.v1" in system:
            text = self.owner.analysis_text
        elif self.owner.generation_gate is not None:
            # The candidate answer is in flight: the test decides when it is
            # delivered, so a Project commit can land exactly in that window.
            self.owner.generation_requested.set()
            assert self.owner.generation_gate.wait(120)
            text = self.owner.plan_text
        elif self.owner.fail_generation:
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_FAILED,
                    request.request_id,
                    failure=AiFailure(
                        AiFailureCode.PROVIDER, "the gateway refused"
                    ),
                )
            )
            return
        else:
            text = self.owner.plan_text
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

    def probe(self, *, timeout_seconds: float) -> None:
        raise AssertionError("the edit-task flow never probes")


class _AnsweringProviders:
    """One provider factory per request, answering from the sent context."""

    def __init__(self) -> None:
        self.analysis_text = _analysis_text()
        self.plan_text = _plan_text()
        self.fail_generation = False
        self.generation_gate: "threading.Event | None" = None
        self.generation_requested = threading.Event()
        self.providers: list[_AnsweringProvider] = []

    def factory(self, config, api_key) -> _AnsweringProvider:
        provider = _AnsweringProvider(self)
        self.providers.append(provider)
        return provider

    @property
    def requests(self) -> list[AiChatRequest]:
        return [
            request for provider in self.providers
            for request in provider.requests
        ]


def _gateway(tmp_path: Path):
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    providers = _AnsweringProviders()
    gateway, owner, keys = make_assistant_gateway(
        tmp_path, providers=providers, vision_model="vision-test"
    )
    return gateway, owner, keys


def _start_edit_task(driver: WorkspaceDriver, text: str) -> None:
    driver.select_assistant_mode("edit")
    driver.select_assistant_asset_scope("project")
    driver.type_assistant_draft(text)
    driver.click_assistant_send()
    driver.wait_for(
        driver.assistant_edit_task_visible,
        description="the edit-task review",
        timeout_ms=_WAIT_MS,
    )


def _project_facts(baseline: dict) -> dict:
    return {
        key: value for key, value in baseline.items() if key != "playhead"
    }


def test_one_request_runs_the_authorized_frames_and_the_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = _gateway(tmp_path)
    app, window, source, driver, _preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    before = _project_baseline(window, source)
    try:
        _open_assistant(driver)
        _start_edit_task(driver, "Cut the analyzed opening.")
        summary = driver.assistant_edit_task_texts()[1]
        assert "Representative frames: 4" in summary
        assert "This request uploads low-resolution pictures." in summary
        # Reviewing decodes and sends nothing.
        assert providers.requests == []
        assert window.workspace.media_thumbnail_owner.active_work_count == 0
        assert _project_baseline(window, source) == before
        before_project = session.observe().project

        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the written cut",
            timeout_ms=_WAIT_MS,
        )
        requests = providers.requests
        assert len(requests) == 2
        analysis_request, plan_request = requests
        # The first request is the authorized frames, with pictures.
        assert len(_images(analysis_request)) == 4
        assert all(
            image.media_type == "image/png"
            for image in _images(analysis_request)
        )
        assert "movix.ai.visual-analysis.v1" in _system_text(analysis_request)
        # The second is the candidate, which carries the frozen analysis and no
        # picture at all.
        assert _images(plan_request) == []
        system = _system_text(plan_request)
        assert "movix.ai.rough-cut.v1" in system
        assert "A synthetic colour ramp." in system
        assert "a1f1" in system
        candidate_text = driver.assistant_candidate_texts()
        # The one candidate surface is the applied detail of the written cut.
        assert "applied" in candidate_text[0]
        assert "Basis: 4 authorized representative frames" in candidate_text[1]
        # The task never needed a second confirmation: exactly one click wrote
        # the Clips.
        assert driver.assistant_candidate_button_state("apply") == (
            False,
            False,
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.state.is_dirty is True
        assert state.project.timeline.duration == Time.seconds(1)
        written = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert len(written.items) == 1

        # The committed Project is exactly the value the presented candidate's
        # own operation batch produces: review and write are the same batch.
        panel = driver.assistant_panel()
        plan = panel.ai_session.candidate_status.plan
        assert plan is not None
        assert create_project_semantic_snapshot(
            candidate_preview_project(plan, project=before_project)
        ) == create_project_semantic_snapshot(state.project)

        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 0,
            description="the whole task to undo",
            timeout_ms=_WAIT_MS,
        )
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 1,
            description="the same task to redo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose_window(window, app)


def test_a_failed_generation_keeps_the_analysis_and_retries_only_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = _gateway(tmp_path)
    app, window, source, driver, _preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    panel = driver.assistant_panel()
    try:
        _open_assistant(driver)
        _start_edit_task(driver, "Cut the analyzed opening.")
        providers.fail_generation = True
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: "Edit task not completed"
            == driver.assistant_edit_task_texts()[0],
            description="the failed generation step",
            timeout_ms=_WAIT_MS,
        )
        state_text = driver.assistant_edit_task_texts()[2]
        assert "Step that failed: candidate generation" in state_text
        # The analysis the user already paid for is kept.
        assert panel.analysis_status().analysis is not None
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        assert driver.assistant_edit_task_button_state("retry") == (
            True,
            True,
        )
        analysis_requests = [
            request for request in providers.requests if _images(request)
        ]
        assert len(analysis_requests) == 1

        # Retry repeats the frozen generation request: no new frames, no new
        # review, and the same authorized evidence.
        providers.fail_generation = False
        driver.click_assistant_edit_task("retry")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the written cut after the retry",
            timeout_ms=_WAIT_MS,
        )
        # Retry repeated only the generation request, and the write of the
        # confirmed loop then happened once.
        assert provider_analysis_request_count(providers) == 1
        retry_request = providers.requests[-1]
        assert _images(retry_request) == []
        assert "A synthetic colour ramp." in _system_text(retry_request)
        assert "movix.ai.rough-cut.v1" in _system_text(retry_request)
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.state.is_dirty is True
        assert state.project.timeline.duration == Time.seconds(1)
    finally:
        _dispose_window(window, app)


def provider_analysis_request_count(providers: _AnsweringProviders) -> int:
    return len([request for request in providers.requests if _images(request)])


def test_a_background_full_verification_never_stales_the_confirmed_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reported defect: the evidence commit must not block the write.

    The media is imported through the quick index, so the Asset is committed as
    ``FULL_SCAN_PENDING`` and the tab's background runtime really verifies it
    while the Edit task runs. Only the *timing* of that one commit is scripted:
    it is held at the production commit seam and published after the generation
    answer is in flight, which is exactly the window the user hit. The verified
    evidence then reaches the Project through the same single transaction, and
    the confirmed task still writes its one history entry with one Undo/Redo.
    """

    from types import SimpleNamespace

    from movix.core import MediaValidationState
    from movix.media import CadenceProbeMode
    from movix.ui.qt import product_shell as shell_module

    gateway, providers, _keys = _gateway(tmp_path)
    real_apply = shell_module.apply_media_validation_update
    held: dict[str, object] = {}

    def hold_first(session, update):
        if "update" not in held and update.streams is not None:
            held["update"] = update
            # Silence the caller without claiming a write: the test publishes
            # this exact update later through the production path.
            return SimpleNamespace(status=SimpleNamespace(value="no_op"))
        return real_apply(session, update)

    monkeypatch.setattr(
        shell_module, "apply_media_validation_update", hold_first
    )
    app, window, source, driver, _preview = _open_workspace(
        tmp_path,
        monkeypatch,
        gateway=gateway,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    runtime = window._current_runtime()
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id
    )
    assert (
        session.observe().project.get_asset(_ASSET_ID).validation.state
        is MediaValidationState.FULL_SCAN_PENDING
    )
    try:
        _open_assistant(driver)
        providers.generation_gate = threading.Event()
        _start_edit_task(driver, "Cut the analyzed opening.")
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: providers.generation_requested.is_set(),
            description="the candidate answer in flight",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: "update" in held,
            description="the finished full verification",
            timeout_ms=_WAIT_MS,
        )
        pending = session.observe()
        assert (
            pending.project.get_asset(_ASSET_ID).validation.state
            is MediaValidationState.FULL_SCAN_PENDING
        )
        assert pending.project.timeline.clips == ()
        # The verification publishes now, in the middle of the confirmed task,
        # exactly as the background runtime would.
        window._commit_media_validation_for_tab(runtime.tab_id, held["update"])
        verified = session.observe()
        assert (
            verified.project.get_asset(_ASSET_ID).validation.state
            is MediaValidationState.FULL_SCAN_READY
        )
        assert verified.editing.version.project_revision == (
            pending.editing.version.project_revision + 1
        )
        assert verified.project.timeline.clips == ()
        # The evidence commit itself is the one pre-existing history entry of
        # this tab: the confirmed cut must add exactly one more.
        evidence_entries = verified.editing.history.entry_count
        evidence_cursor = verified.editing.history.cursor
        assert evidence_cursor == evidence_entries

        assert providers.generation_gate is not None
        providers.generation_gate.set()
        panel = driver.assistant_panel()
        _wait_apply_settled(driver, panel)
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == evidence_entries + 1,
            description="the written cut after the evidence commit",
            timeout_ms=_WAIT_MS,
        )
        assert panel.ai_session.edit_task.phase is AiEditTaskPhase.APPLIED
        title, _summary, state_text = driver.assistant_edit_task_texts()
        assert title == "Edit task (applied)"
        assert "no longer matches" not in state_text
        assert "Generated Clips: 1" in state_text
        state = session.observe()
        assert state.editing.history.entry_count == evidence_entries + 1
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.state.is_dirty is True
        assert state.project.timeline.duration == Time.seconds(1)
        written = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert len(written.items) == 1
        # The verified cadence is the committed Clip's own source cadence.
        asset = state.project.get_asset(_ASSET_ID)
        assert asset.get_stream(_STREAM_ID).frame_rate is not None

        # One transaction: one Undo reverts the whole batch only, one Redo
        # restores exactly the same value.
        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor
            == evidence_cursor,
            description="the whole batch undone",
            timeout_ms=_WAIT_MS,
        )
        undone = session.observe()
        assert undone.project.timeline.clips == ()
        assert undone.project.get_asset(_ASSET_ID).validation.state is (
            MediaValidationState.FULL_SCAN_READY
        )
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor
            == evidence_cursor + 1,
            description="the same batch redone",
            timeout_ms=_WAIT_MS,
        )
        redone = session.observe()
        assert redone.editing.history.entry_count == evidence_entries + 1
        assert len(
            redone.project.timeline.get_track(
                redone.project.sequence.main_media_track_id
            ).items
        ) == 1
        assert redone.project.timeline.duration == Time.seconds(1)
    finally:
        _dispose_window(window, app)
