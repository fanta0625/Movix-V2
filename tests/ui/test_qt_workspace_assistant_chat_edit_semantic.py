"""Direct edit through the real Workspace, Assistant panel and Timeline.

One Direct-edit Send is one strict Chat edit command: Movix freezes the local
context, sends one closed-format request, validates the answer locally and
writes the result through the one editing transaction. These tests drive the
real mode combo, draft, Send button and Timeline Undo/Redo controls, and answer
the request on the production provider seam.

Pinned here: Chat stays read-only; a Direct edit message changes the real
Timeline and produces exactly one history entry with one Undo/Redo; an answer
that names an unauthorized Clip writes nothing; a Stop before the answer writes
nothing; the pre-send disclosure names what is read, the service and the one
undoable step.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import threading

import pytest

from movix.app._ai_provider import (
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.app._ai_provider_fakes import FakeChatScript
from movix.core import Time, TrackKind, create_project_semantic_snapshot
from movix.editing import AddTrackEdit, build_edit_candidate

from tests.app.test_ai_incremental_candidate import _project, _two_clips
from tests.ui.support.assistant_ai_fakes import make_assistant_gateway
from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (
    _install_observation,  # noqa: F401
    _open_assistant,
    _request,
    _session,
)
from tests.ui.test_qt_workspace_window import _dispose_window, _settle_layout

PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)

_WAIT_MS = 20_000
_CONTEXT_MARKER = "AUTHORIZED TIMELINE CONTEXT (JSON, movix.ai.chat-edit.v1):\n"


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _project_file(tmp_path: Path) -> Path:
    """One openable Project with two committed Clips on one Media track."""

    project = _two_clips(_project())
    path = tmp_path / "chat-edit.movix"
    project.save_json(path)
    return path


def _two_track_project_file(tmp_path: Path) -> Path:
    """Two Clips on M1 plus an empty second Media track M2."""

    project = build_edit_candidate(
        _two_clips(_project()),
        (AddTrackEdit(kind=TrackKind.MEDIA, name="M2", track_id="track-2"),),
    )
    path = tmp_path / "chat-edit-two-tracks.movix"
    project.save_json(path)
    return path


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    gateway,
    project_file: Path | None = None,
):
    from movix.ui.qt import WorkspaceWindow

    _install_observation(monkeypatch)
    source = _project_file(tmp_path) if project_file is None else project_file
    app = _app()
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_600, 1_000)
    window.show()
    assert window.open_project(source) is not None
    _settle_layout(window)
    return app, window, source


def _system_text(request) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def _payload(request) -> dict[str, object]:
    system = _system_text(request)
    index = system.find(_CONTEXT_MARKER)
    if index < 0:
        raise AssertionError("the request carried no Chat edit context")
    return json.loads(system[index + len(_CONTEXT_MARKER):])


def _document(payload, operations) -> str:
    document = {
        "schema": "movix.ai.chat-edit.v1",
        "authorization_id": payload["authorization_id"],
        "target": {
            "project_id": payload["target"]["project_id"],
            "sequence_id": payload["target"]["sequence_id"],
            "timeline_id": payload["target"]["timeline_id"],
            "editing_version": payload["target"]["editing_version"],
        },
        "operations": operations,
        "assumptions": [],
        "unsupported": [],
        "warnings": [],
    }
    return (
        "Here is the edit.\n\n```json\n"
        + json.dumps(document, ensure_ascii=False)
        + "\n```"
    )


def _record(clip: dict[str, object]) -> dict[str, str]:
    return {
        "start": str(clip["record_start_seconds"]),
        "duration": str(clip["record_duration_seconds"]),
    }


class _ChatEditProvider:
    """Answer a Chat edit request from the frozen Timeline context.

    The answer is a real answer for this context: it copies the identity facts
    Movix sent and proposes one legal trim of the last Clip, so the local
    parser, the one transaction and the Program Monitor run unchanged.
    """

    def __init__(self, *, break_it: bool = False) -> None:
        self.break_it = break_it
        self.requests: list[object] = []

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.requests.append(request)
        payload = _payload(request)
        clip = payload["clips"][-1]
        record = _record(clip)
        operations = [
            {
                "id": "op-trim",
                "kind": "trim_end",
                "clip_id": (clip["clip_id"] if not self.break_it else "clip-x"),
                "track_id": clip["track_id"],
                "record_range": record,
                "new_record_end": "5",
            }
        ]
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=_document(payload, operations),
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
        raise AssertionError("the Chat edit flow never probes")


class _Providers:
    def __init__(self, *, break_it: bool = False) -> None:
        self.break_it = break_it
        self.providers: list[_ChatEditProvider] = []

    def factory(self, config, api_key) -> _ChatEditProvider:
        provider = _ChatEditProvider(break_it=self.break_it)
        self.providers.append(provider)
        return provider


class _GatedProvider(_ChatEditProvider):
    """Answer only after the test releases it, so Stop can win the race."""

    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()
        self.started = threading.Event()

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.started.set()
        self.release.wait(10)
        if is_cancelled():
            return
        super().stream(request, emit=emit, is_cancelled=is_cancelled)


class _GatedProviders:
    def __init__(self) -> None:
        self.providers: list[_GatedProvider] = []

    def factory(self, config, api_key) -> _GatedProvider:
        provider = _GatedProvider()
        self.providers.append(provider)
        return provider


def _wait_written(driver: WorkspaceDriver) -> None:
    driver.wait_for(
        lambda: driver.assistant_candidate_visible()
        and driver.assistant_candidate_texts()[0] == "Chat edit (written)",
        description="the written Chat edit",
        timeout_ms=_WAIT_MS,
    )


def _clips(window) -> dict[str, tuple[Time, Time]]:
    project = _session(window).observe().project
    return {
        clip.id: (clip.timeline_range.start, clip.timeline_range.end)
        for track in project.timeline.tracks
        for clip in track.items
    }


def test_direct_edit_writes_one_undoable_step_and_chat_stays_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    before = create_project_semantic_snapshot(session.observe().project)
    try:
        _open_assistant(driver)
        # Chat is read-only: a plain answer never parses an edit command.
        providers.use_script(FakeChatScript(deltas=("A suggestion.",)))
        driver.type_assistant_draft("Suggest an opening.")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_transcript_texts()[-1] == "A suggestion.",
            description="the plain chat answer",
            timeout_ms=_WAIT_MS,
        )
        assert "movix.ai.chat-edit.v1" not in _system_text(
            _request(providers)
        )
        assert create_project_semantic_snapshot(
            session.observe().project
        ) == before

        # Direct edit: the mode is explicit, and the disclosure names what one
        # message reads, the service and the one undoable step.
        direct = _Providers()
        gateway._provider_factory = direct.factory
        driver.select_assistant_mode("command")
        assert driver.assistant_send_text() == "Run edit"
        disclosure = driver.assistant_status_text()
        assert "Direct edit reads this tab only" in disclosure
        assert "No media, thumbnail, audio or other tab is sent" in disclosure
        assert "one undoable editing step" in disclosure

        driver.type_assistant_draft("trim the last clip to five seconds")
        driver.click_assistant_send()
        _wait_written(driver)
        title, summary, state = driver.assistant_candidate_texts()
        assert title == "Chat edit (written)"
        assert "Instruction: trim the last clip to five seconds" in summary
        assert "One editing step: AI chat edit" in summary
        assert "trim_end" in summary
        assert "Undo is available" in summary
        assert "no second Apply" in state

        after = session.observe()
        assert after.editing.history.entry_count == 1
        assert after.editing.history.next_undo.name == "AI chat edit"
        assert after.state.is_dirty is True
        assert _clips(window)["clip-2"] == (Time.seconds(3), Time.seconds(5))
        # The write goes through the normal command result: the Program Monitor
        # stays on the committed Project (no isolated candidate preview) and the
        # Timeline projection shows the written Clips. The synthetic fixture
        # media is deliberately not decodable, so the monitor reports its normal
        # typed media error instead of a preview or candidate state.
        assert driver.assistant_candidate_button("preview").isVisible() is (
            False
        )

        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _clips(window)["clip-2"] == (
                Time.seconds(3),
                Time.seconds(7),
            ),
            description="the undone Chat edit",
            timeout_ms=_WAIT_MS,
        )
        assert create_project_semantic_snapshot(
            session.observe().project
        ) == before
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _clips(window)["clip-2"] == (
                Time.seconds(3),
                Time.seconds(5),
            ),
            description="the redone Chat edit",
            timeout_ms=_WAIT_MS,
        )
        assert create_project_semantic_snapshot(
            session.observe().project
        ) != before
    finally:
        _dispose_window(window, app)


def test_an_unauthorized_answer_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    try:
        gateway._provider_factory = _Providers(break_it=True).factory
        before = create_project_semantic_snapshot(session.observe().project)
        bytes_before = source.read_bytes()
        _open_assistant(driver)
        driver.select_assistant_mode("command")
        driver.type_assistant_draft("trim the last clip to five seconds")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_candidate_visible()
            and driver.assistant_candidate_texts()[0]
            == "Chat edit not executed",
            description="the refused Chat edit",
            timeout_ms=_WAIT_MS,
        )
        state = driver.assistant_candidate_texts()[2]
        assert "no longer matches this timeline" in state
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == before
        assert after.editing.history.entry_count == 0
        assert after.state.is_dirty is False
        assert source.read_bytes() == bytes_before
    finally:
        _dispose_window(window, app)


def test_stop_before_the_answer_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    gated = _GatedProviders()
    try:
        gateway._provider_factory = gated.factory
        before = create_project_semantic_snapshot(session.observe().project)
        _open_assistant(driver)
        driver.select_assistant_mode("command")
        driver.type_assistant_draft("trim the last clip to five seconds")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: bool(gated.providers) and gated.providers[0].started.is_set(),
            description="the running Chat edit request",
            timeout_ms=_WAIT_MS,
        )
        driver.click_assistant_cancel()
        gated.providers[0].release.set()
        driver.process_events()
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == before
        assert after.editing.history.entry_count == 0
        assert driver.assistant_candidate_visible() is False
    finally:
        for provider in gated.providers:
            provider.release.set()
        _dispose_window(window, app)


class _UnsupportedProvider(_ChatEditProvider):
    """Answer a legal operation together with an unsupported request."""

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.requests.append(request)
        payload = _payload(request)
        clip = next(
            item for item in payload["clips"] if item["clip_id"] == "clip-2"
        )
        document = {
            "schema": "movix.ai.chat-edit.v1",
            "authorization_id": payload["authorization_id"],
            "target": {
                "project_id": payload["target"]["project_id"],
                "sequence_id": payload["target"]["sequence_id"],
                "timeline_id": payload["target"]["timeline_id"],
                "editing_version": payload["target"]["editing_version"],
            },
            "operations": [
                {
                    "id": "op-trim",
                    "kind": "trim_end",
                    "clip_id": "clip-2",
                    "track_id": clip["track_id"],
                    "record_range": _record(clip),
                    "new_record_end": "5",
                }
            ],
            "assumptions": [],
            "unsupported": ["add a cross dissolve between the clips"],
            "warnings": [],
        }
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=(
                    "Here is the edit.\n\n```json\n"
                    + json.dumps(document, ensure_ascii=False)
                    + "\n```"
                ),
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )


def test_a_partially_supported_answer_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _default, _keys = make_assistant_gateway(tmp_path)
    app, window, source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    try:
        gateway._provider_factory = (
            lambda config, api_key: _UnsupportedProvider()
        )
        before = session.observe()
        before_snapshot = create_project_semantic_snapshot(before.project)
        before_history = before.editing.history
        before_dirty = before.state.is_dirty
        before_revision = before.state.project_revision
        bytes_before = source.read_bytes()

        _open_assistant(driver)
        driver.select_assistant_mode("command")
        timeline = driver.timeline()
        selection_before = timeline.selected_clip_ids()

        driver.type_assistant_draft("trim the last clip and add a dissolve")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_candidate_visible()
            and driver.assistant_candidate_texts()[0]
            == "Chat edit not executed",
            description="the refused partial answer",
            timeout_ms=_WAIT_MS,
        )
        state = driver.assistant_candidate_texts()[2]
        assert "not a legal set of timeline operations" in state
        assert "This answer asked for: add a cross dissolve" in state

        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == (
            before_snapshot
        )
        assert after.editing.history == before_history
        assert after.editing.history.can_redo == before_history.can_redo
        assert after.state.is_dirty == before_dirty
        assert after.state.project_revision == before_revision
        assert timeline.selected_clip_ids() == selection_before
        assert source.read_bytes() == bytes_before
    finally:
        _dispose_window(window, app)


class _MoveProvider:
    """Answer one Direct edit with a real move of the named Clip."""

    def __init__(self) -> None:
        self.requests: list[object] = []

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.requests.append(request)
        payload = _payload(request)
        command = str(payload.get("command", ""))
        same_track = "second" in command
        clip = next(
            item
            for item in payload["clips"]
            if item["clip_id"] == ("clip-2" if same_track else "clip-1")
        )
        operation = {
            "id": "op-move",
            "kind": "move_clip",
            "clip_id": clip["clip_id"],
            "track_id": clip["track_id"],
            "record_range": _record(clip),
            "new_record_start": "4" if same_track else "1",
        }
        if not same_track:
            operation["target_track_id"] = "track-2"
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=_document(payload, [operation]),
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
        raise AssertionError("the Direct edit flow never probes")


class _MoveProviders:
    def __init__(self) -> None:
        self.providers: list[_MoveProvider] = []

    def factory(self, config, api_key) -> _MoveProvider:
        provider = _MoveProvider()
        self.providers.append(provider)
        return provider


def test_a_move_summary_matches_the_committed_track_and_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    two_tracks = _two_track_project_file(tmp_path)
    app, window, _source = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway, project_file=two_tracks
    )
    driver = WorkspaceDriver(window, application=app)
    session = _session(window)
    moves = _MoveProviders()
    try:
        gateway._provider_factory = moves.factory
        _open_assistant(driver)
        # A cross-Track move names where the Clip comes from, where it goes and
        # the exact record time; the changed-Track list carries both Tracks.
        driver.select_assistant_mode("command")
        driver.type_assistant_draft("move the first clip to track two")
        driver.click_assistant_send()
        _wait_written(driver)
        summary = driver.assistant_candidate_texts()[1]
        assert 'from Track "M1" to Track "M2"' in summary
        assert "start at 1 s" in summary
        assert "Tracks this message may change: M1, M2" in summary
        project = session.observe().project
        assert project.timeline.find_track_for_clip("clip-1").id == "track-2"
        committed = project.timeline.get_clip("clip-1")
        assert committed.timeline_range.start == Time.seconds(1)
        assert len(project.timeline.get_track("track-2").items) == 1
        assert session.observe().editing.history.entry_count == 1

        # A same-Track move keeps the single accurate Track description.
        driver.type_assistant_draft("move the second clip to four seconds")
        driver.click_assistant_send()
        driver.wait_for(
            lambda: driver.assistant_candidate_visible()
            and "start at 4 s" in driver.assistant_candidate_texts()[1],
            description="the same-Track move summary",
            timeout_ms=_WAIT_MS,
        )
        summary = driver.assistant_candidate_texts()[1]
        assert 'on Track "M1"' in summary
        assert "from Track" not in summary
        assert "start at 4 s" in summary
        assert "Tracks this message may change: M1" in summary
        project = session.observe().project
        assert project.timeline.find_track_for_clip("clip-2").id == "track-1"
        assert project.timeline.get_clip("clip-2").timeline_range.start == (
            Time.seconds(4)
        )
        assert session.observe().editing.history.entry_count == 2
    finally:
        _dispose_window(window, app)
