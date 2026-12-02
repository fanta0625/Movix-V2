"""One voice-over fine cut over a real decoded take, end to end.

Only the provider is scripted. The take is a real MP4 this test writes: a
160x96 colour-ramp video with an audio track of three tone bursts separated by
known silences, plus a real SRT transcript. The pause evidence is measured by
the production media owner, the candidate is parsed and validated locally, and
the write is the one editing transaction.

Pinned here: reading the transcript and measuring the pauses happens only after
the user confirms and sends nothing; the generation request carries the
transcript text and the measured pauses and no image at all; a cut claimed in
the middle of a sentence is refused with a typed code and zero bytes written;
a legal cut is written once, with one Undo and one Redo. Offscreen passing is
regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
from array import array
from decimal import Decimal
from fractions import Fraction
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

from movix.app._ai_edit_task import AiEditTaskPhase  # noqa: E402
from movix.app._ai_provider import (  # noqa: E402
    AiChatRequest,
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import (  # noqa: E402
    FrameRate,
    LocalSemanticMediaTarget,
    create_project_semantic_snapshot,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    media_file_identity,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: F401,E402
    _assistant_ai_scope,
    _project_baseline,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_assistant_edit_task_semantic import (  # noqa: E402
    _wait_apply_settled,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_ASSET_ID = "asset-voiceover"
_VIDEO_STREAM = "stream-voiceover-v"
_AUDIO_STREAM = "stream-voiceover-a"
_CANVAS = (1_920, 1_080)
_SAMPLE_RATE = 16_000
_TAKE_SECONDS = "5.5"
_WAIT_MS = 40_000
#: (start, duration) of each spoken burst of the take, in seconds.
_BURSTS = (
    (0.20, 0.60),
    (1.40, 0.90),
    (3.00, 0.40),
    (4.20, 0.70),
)
_TRANSCRIPT = (
    "1",
    "00:00:00,200 --> 00:00:00,800",
    "结论先说：这个方案能省一半时间。",
    "",
    "2",
    "00:00:01,400 --> 00:00:02,300",
    "第一个论据是导入流程。",
    "",
    "3",
    "00:00:03,000 --> 00:00:03,400",
    "第二个论据是校验。",
    "",
    "4",
    "00:00:04,200 --> 00:00:04,900",
    "最后再说一遍结论。",
    "",
)


def _flavor() -> MediaPathFlavor:
    return (
        MediaPathFlavor.WINDOWS
        if os.name == "nt"
        else MediaPathFlavor.POSIX
    )


def _newline() -> str:
    return chr(10)


def _write_take(path: Path) -> None:
    """Write a real A/V take: a colour ramp plus separated tone bursts."""

    import av

    frame_rate = 25
    total_frames = int(Decimal(_TAKE_SECONDS) * frame_rate)
    total_samples = int(Decimal(_TAKE_SECONDS) * _SAMPLE_RATE)
    pcm = array("h", bytes(2 * total_samples))
    for start, duration in _BURSTS:
        first = int(Decimal(str(start)) * _SAMPLE_RATE)
        last = min(
            total_samples,
            first + int(Decimal(str(duration)) * _SAMPLE_RATE),
        )
        for index in range(first, last):
            value = 0.35 * math.sin(
                2 * math.pi * 220.0 * index / _SAMPLE_RATE
            )
            pcm[index] = int(value * 32_767)
    with av.open(str(path), "w") as output:
        video = output.add_stream("libx264", rate=frame_rate)
        video.width = 160
        video.height = 96
        video.pix_fmt = "yuv420p"
        audio = output.add_stream("aac", rate=_SAMPLE_RATE)
        audio.layout = "mono"
        for index in range(total_frames):
            frame = _video_frame((index * 7) % 256, index)
            frame.time_base = Fraction(1, frame_rate)
            output.mux(video.encode(frame))
        for start in range(0, total_samples, 1024):
            chunk = pcm[start : start + 1024]
            frame = av.AudioFrame(
                format="s16", layout="mono", samples=len(chunk)
            )
            frame.sample_rate = _SAMPLE_RATE
            frame.time_base = Fraction(1, _SAMPLE_RATE)
            frame.pts = start
            frame.planes[0].update(chunk.tobytes())
            output.mux(audio.encode(frame))
        output.mux(video.encode(None))
        output.mux(audio.encode(None))


def _video_frame(value: int, index: int):
    """One 160x96 YUV420p frame of a single flat colour."""

    import av

    frame = av.VideoFrame(160, 96, "yuv420p")
    for plane_index in range(len(frame.planes)):
        plane = frame.planes[plane_index]
        plane.update(bytes([value]) * int(plane.buffer_size))
    frame.pts = index
    return frame


def _project_file(directory: Path, media: Path) -> Path:
    """One real imported A/V Asset on an empty Sequence (the cut target)."""

    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Voice-over",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
        project_id="project-voiceover",
    )
    index_by_kind = {}
    for stream in probe.streams:
        index_by_kind.setdefault(stream.kind, stream.container_stream_index)
    clear = [value for value in probe.streams if value.kind is StreamKind.VIDEO]
    sound = [value for value in probe.streams if value.kind is StreamKind.AUDIO]
    assert clear and sound
    import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="口播",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={
            clear[0].container_stream_index: _VIDEO_STREAM,
            sound[0].container_stream_index: _AUDIO_STREAM,
        },
        confirmed_stream_ids=(_VIDEO_STREAM, _AUDIO_STREAM),
    )
    path = directory / "voiceover.movix"
    project.save_json(path)
    return path


def _fence(document: dict[str, object]) -> str:
    return (
        "Here it is."
        + _newline()
        + _newline()
        + "```json"
        + _newline()
        + json.dumps(document)
        + _newline()
        + "```"
    )


def _plan_text(*, out_seconds: str) -> str:
    return _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": _ASSET_ID,
                    "stream_id": _VIDEO_STREAM,
                    "source_in_seconds": "0",
                    "source_out_seconds": out_seconds,
                    "audio": "original",
                    "note": "keeps the conclusion and the first argument",
                }
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )


def _system_text(request: AiChatRequest) -> str:
    return _newline().join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def _whole_request_text(request: AiChatRequest) -> str:
    """Every character the provider actually received for this request."""

    return _newline().join(message.content for message in request.messages)


def _images(request: AiChatRequest) -> list[object]:
    return [
        image
        for message in request.messages
        for image in message.images
    ]


class _Factory:
    """One scripted provider per request, answering from the sent context."""

    def __init__(self) -> None:
        self.plan_text = _plan_text(out_seconds="4.2")
        self.providers: list["_AnsweringProvider"] = []

    def factory(self, config, api_key) -> "_AnsweringProvider":
        provider = _AnsweringProvider(self)
        self.providers.append(provider)
        return provider

    @property
    def requests(self) -> list[AiChatRequest]:
        return [
            request
            for provider in self.providers
            for request in provider.requests
        ]


class _AnsweringProvider:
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
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=self.owner.plan_text,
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


def _providers(
    tmp_path: Path,
    *,
    vision_model: str = "",
) -> tuple[object, "_Factory"]:
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    factory = _Factory()
    gateway, _owner, _keys = make_assistant_gateway(
        tmp_path, providers=factory, vision_model=vision_model
    )
    return gateway, factory


def _open_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gateway):
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    media = tmp_path / "voiceover.mp4"
    _write_take(media)
    source = _project_file(tmp_path, media)
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=application)
    return application, window, source, driver


def _transcript_file(tmp_path: Path) -> Path:
    path = tmp_path / "voiceover.srt"
    path.write_text(_newline().join(_TRANSCRIPT), encoding="utf-8")
    return path


def _project_facts(baseline: dict) -> dict:
    """Everything the review must not change, except the transport readout."""

    return {key: value for key, value in baseline.items() if key != "playhead"}


def _open_review(driver: WorkspaceDriver, transcript: Path) -> None:
    driver.open_assistant()
    driver.wait_for(
        lambda: driver.assistant_presented() == "window",
        description="the assistant window",
    )
    driver.select_assistant_mode("edit")
    driver.select_assistant_asset_scope("project")
    driver.type_assistant_draft(
        "Cut this three minute take to the conclusion and its arguments."
    )
    driver.click_assistant_send()
    driver.wait_for(
        driver.assistant_edit_task_visible,
        description="the edit-task review",
        timeout_ms=_WAIT_MS,
    )
    driver.type_assistant_task_transcript(str(transcript))
    driver.wait_for(
        lambda: "Timed transcript voiceover.srt"
        in driver.assistant_task_transcript_note(),
        description="the transcript review note",
        timeout_ms=_WAIT_MS,
    )


def _wait_candidate_preview(driver: WorkspaceDriver) -> None:
    """Wait until the presented voice-over candidate offers its own Apply."""

    driver.wait_for(
        lambda: driver.assistant_candidate_button_state("apply")
        == (True, True),
        description="the presented voice-over candidate",
        timeout_ms=_WAIT_MS,
    )


def _candidate_preview_actions(
    driver: WorkspaceDriver,
) -> tuple[bool, bool]:
    return driver.assistant_candidate_button_state("preview")


def test_a_legal_voiceover_cut_is_previewed_then_written_and_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers = _providers(tmp_path)
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    before = _project_baseline(window, source)
    try:
        _open_review(driver, transcript)
        summary = driver.assistant_edit_task_texts()[1]
        assert "Transcription basis" in summary
        assert "Cut rule" in summary
        # Reviewing decodes nothing and sends nothing.
        assert providers.requests == []
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )

        driver.click_assistant_edit_task("start")
        _wait_candidate_preview(driver)

        # The cut exists only as a candidate: the evidence was measured locally,
        # the generation request went out once, and nothing was written.
        requests = providers.requests
        assert len(requests) == 1
        request = requests[0]
        assert _images(request) == []
        system = _system_text(request)
        assert "movix.ai.voiceover-evidence.v1" in system
        assert "结论先说" in system
        assert '"voiceover_evidence"' in system
        assert '"pauses_seconds"' in system
        assert '"start_basis": "pause"' in system
        assert "legal cut boundaries" in system
        # The transcript file name and its local path stay on this machine: the
        # evidence itself is what the provider receives.
        whole = _whole_request_text(request)
        assert "voiceover.srt" not in whole
        assert str(transcript) not in whole
        assert str(transcript.parent) not in whole
        assert "voiceover.mp4" not in whole
        assert whole.strip()
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert state.project.timeline.duration == Time.zero()
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )
        assert _candidate_preview_actions(driver) == (True, True)

        runtime = window._current_runtime()
        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: runtime.preview_runtime.candidate_preview_active,
            description="the isolated candidate preview",
            timeout_ms=_WAIT_MS,
        )
        assert (
            driver.assistant_candidate_button("preview").text()
            == "Exit preview"
        )
        previewed = session.observe()
        assert previewed.editing.history.entry_count == 0
        assert previewed.state.is_dirty is False
        assert previewed.project.timeline.duration == Time.zero()
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )

        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the applied voice-over cut",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, driver.assistant_panel())
        # The write leaves the isolated preview: the Monitor shows the committed
        # Project again.
        driver.wait_for(
            lambda: not runtime.preview_runtime.candidate_preview_active,
            description="the preview to close after the Apply",
            timeout_ms=_WAIT_MS,
        )
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.state.is_dirty is True
        # 4.2 s is the start of a measured pause, so the claimed window is used
        # exactly: one Clip ending on the frame grid at 4.2 s.
        assert state.project.timeline.duration == Time.seconds("4.2")
        written = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert len(written.items) == 1
        assert written.items[0].elements[0].source_range.end == Time.seconds(
            "4.2"
        )

        window._actions["undo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 0,
            description="the whole cut to undo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.duration == Time.zero()
        window._actions["redo"].trigger()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 1,
            description="the same cut to redo",
            timeout_ms=_WAIT_MS,
        )
        assert session.observe().project.timeline.duration == Time.seconds(
            "4.2"
        )

        # Save: the written cut is ordinary Project content and nothing of the
        # evidence, the transcript or the candidate is persisted.
        window._actions["save"].trigger()
        driver.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="the saved Project",
            timeout_ms=_WAIT_MS,
        )
        saved = source.read_bytes()
        for token in (
            b"movix.ai.voiceover-evidence.v1",
            b"voiceover.srt",
            b"ai-candidate-",
        ):
            assert token not in saved, token
    finally:
        _dispose_window(window, app)

    reopened = None
    try:
        from movix.ui.qt import WorkspaceWindow

        reopened = WorkspaceWindow(_assistant_ai_gateway=gateway)
        reopened.resize(1_600, 1_000)
        reopened.show()
        assert reopened.open_project(source) is not None
        reopened_session = reopened.workspace.get_project_session(
            tab_id=reopened._current_runtime().tab_id,
            session_id=reopened._current_runtime().session_id,
        )
        driver.process_events()
        state = reopened_session.observe()
        assert state.editing.history.entry_count == 0
        assert state.project.timeline.duration == Time.seconds("4.2")
        track = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert len(track.items) == 1
        assert track.items[0].elements[0].source_range.end == Time.seconds(
            "4.2"
        )
    finally:
        if reopened is not None:
            _dispose_window(reopened, app)


def test_stopping_the_previewed_candidate_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stop at the preview: the task withdraws and the Project stays put."""

    gateway, providers = _providers(tmp_path)
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, gateway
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
        driver.click_assistant_edit_task("cancel")
        driver.wait_for(
            lambda: "cancelled"
            in driver.assistant_edit_task_texts()[2].lower(),
            description="the withdrawn task",
            timeout_ms=_WAIT_MS,
        )
        assert driver.assistant_candidate_button_state("apply")[0] is False
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert state.project.timeline.duration == Time.zero()
        assert _project_facts(_project_baseline(window, source)) == (
            _project_facts(before)
        )
    finally:
        _dispose_window(window, app)


def test_a_cut_inside_a_sentence_is_refused_with_zero_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers = _providers(tmp_path)
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    # 1.9 s is the middle of the second burst: no pause is within 0.3 s.
    providers.plan_text = _plan_text(out_seconds="1.92")
    try:
        _open_review(driver, transcript)
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task not completed",
            description="the refused candidate",
            timeout_ms=_WAIT_MS,
        )
        assert len(providers.requests) == 1
        state_text = driver.assistant_edit_task_texts()[2]
        assert "cuts in the middle of a spoken line" in state_text
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert state.project.timeline.duration == Time.zero()
    finally:
        _dispose_window(window, app)


def test_an_unreadable_transcript_fails_the_step_and_retries_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers = _providers(tmp_path)
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    try:
        _open_review(driver, transcript)
        transcript.unlink()
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_texts()[0]
            == "Edit task not completed",
            description="the refused transcript step",
            timeout_ms=_WAIT_MS,
        )
        assert providers.requests == []
        state_text = driver.assistant_edit_task_texts()[2]
        assert "reading the transcript and measuring pauses" in state_text
        assert "ai_voiceover_transcript_unreadable" in state_text
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        assert driver.assistant_edit_task_button_state("retry") == (
            True,
            True,
        )

        _transcript_file(tmp_path)
        driver.click_assistant_edit_task("retry")
        # Retry repeats only the local evidence step and then the generation;
        # the cut still waits for the user's own Apply.
        _wait_candidate_preview(driver)
        assert session.observe().editing.history.entry_count == 0
        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the written cut after the retry",
            timeout_ms=_WAIT_MS,
        )
        # Retry repeated only the local evidence step: one generation request.
        assert len(providers.requests) == 1
    finally:
        _dispose_window(window, app)


def test_a_chosen_transcript_replaces_the_frame_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One evidence strategy: a transcript disables the frame step.

    A configured image model makes representative frames available, so this is
    the realistic configuration: choosing the transcript must switch the task to
    the local evidence step instead of silently running both.
    """

    gateway, providers = _providers(tmp_path, vision_model="vision-test")
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    try:
        _open_review(driver, transcript)
        summary = driver.assistant_edit_task_texts()[1]
        assert "Transcription basis" in summary
        # The frame step is no longer offered for this task.
        assert "Image request to" not in summary
        driver.click_assistant_edit_task("start")
        _wait_candidate_preview(driver)
        requests = providers.requests
        assert len(requests) == 1
        assert _images(requests[0]) == []
        assert "movix.ai.voiceover-evidence.v1" in _system_text(requests[0])
        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the written voice-over cut",
            timeout_ms=_WAIT_MS,
        )
    finally:
        _dispose_window(window, app)


def test_a_stale_previewed_candidate_is_never_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real Project edit after the candidate exists refuses the Apply."""

    gateway, providers = _providers(tmp_path)
    app, window, source, driver = _open_workspace(
        tmp_path, monkeypatch, gateway
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    transcript = _transcript_file(tmp_path)
    try:
        _open_review(driver, transcript)
        driver.click_assistant_edit_task("start")
        _wait_candidate_preview(driver)
        # One committed Project edit through the production command path moves
        # the facts the candidate was validated against.
        assert window._dispatch_track_add() is not None
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the Project edit",
            timeout_ms=_WAIT_MS,
        )
        # The panel notices the moved baseline by itself: the candidate is no
        # longer applicable before the user could press Apply.
        driver.wait_for(
            lambda: not any(
                driver.assistant_candidate_button_state("apply")
            ),
            description="the invalidated candidate",
            timeout_ms=_WAIT_MS,
        )
        before_state = session.observe()
        # The Apply button is really unreachable, so the test does not click it:
        # that is exactly what the invalidated candidate must do.
        assert not any(driver.assistant_candidate_button_state("apply"))
        for _ in range(20):
            driver.process_events()
        state = session.observe()
        # The Apply wrote nothing: the only history entry is the user's own
        # Project edit, the Timeline still has no Clip, and the Project value is
        # exactly the value the refused Apply saw.
        assert state.editing.history.entry_count == 1
        assert state.editing.history.next_undo.name != "AI rough cut"
        assert state.project.timeline.clips == ()
        assert create_project_semantic_snapshot(state.project) == (
            create_project_semantic_snapshot(before_state.project)
        )
        assert not any(driver.assistant_candidate_button_state("apply"))
        state_text = driver.assistant_edit_task_text()
        assert "no longer matches" in state_text
        # The candidate itself carries a typed reason instead of a blank
        # "not applied" state; which reason depends on the edit that moved the
        # baseline, so the test asserts a real one is shown.
        candidate_state = driver.assistant_candidate_texts()[2]
        assert candidate_state
        assert "Review this candidate" not in candidate_state
    finally:
        _dispose_window(window, app)
