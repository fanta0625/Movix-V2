"""On-device transcription in the real Workspace: review, failure, Apply.

Only the provider and the recogniser are scripted. The take is a real MP4 this
test writes (colour ramp plus separated tone bursts), the model store is the
production store with a tiny pinned model, the pause measurement is the
production media owner, the candidate is parsed and validated locally, and the
write is the one editing transaction.

Pinned here: the review offers both transcript sources and states the model's
name and download size before anything is installed; a missing model blocks the
local source and the install action is the user's own; a transcription runs
locally, sends no audio, file name or path, and its candidate waits for the
user's explicit Apply; Apply is one transaction with one Undo and one Redo; and a
failed transcription keeps the SRT entry reachable and can be retried.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import urllib.request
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
    reason="PySide6 and PyAV are required for the decoded transcription path",
)

from movix.app._ai_provider import (  # noqa: E402
    AiChatRequest,
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import (  # noqa: E402
    FrameRate,
    LocalSemanticMediaTarget,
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
from movix.media._speech_models import (  # noqa: E402
    SPEECH_MODEL_MANIFEST,
    SPEECH_MODEL_STORE_SCHEMA,
    SpeechModel,
    SpeechModelFile,
)
from movix.media._speech_recognizer import (  # noqa: E402
    SpeechRecognizerOutput,
    SpeechRecognizerSegment,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from movix.ui.qt._workspace_assistant_ai import (  # noqa: E402
    AssistantSpeechBackend,
)
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: E402
    _project_baseline,
)
from tests.ui.test_qt_workspace_assistant_edit_task_semantic import (  # noqa: E402
    _wait_apply_settled,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_ASSET_ID = "asset-transcribe"
_VIDEO_STREAM = "stream-transcribe-v"
_AUDIO_STREAM = "stream-transcribe-a"
_CANVAS = (1_920, 1_080)
_SAMPLE_RATE = 16_000
_TAKE_SECONDS = "5.5"
_WAIT_MS = 60_000
_MODEL_ID = "whisper-test-tiny"
#: (start, duration) of each spoken burst of the take, in seconds.
_BURSTS = (
    (0.20, 0.60),
    (1.40, 0.90),
    (3.00, 0.40),
    (4.20, 0.70),
)
#: What the scripted recogniser "hears", one line per burst and in pause order.
LINES = (
    (0.2, 0.8, "结论先说：这个方案能省一半时间。"),
    (1.4, 2.3, "第一个论据是导入流程。"),
    (3.0, 3.4, "第二个论据是校验。"),
    (4.2, 4.9, "最后再说一遍结论。"),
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


def _translate(source: str) -> str:
    """The catalogue text a real user would read for this action label."""

    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.translate("_AssistantEditTaskView", source)


def _flavor() -> MediaPathFlavor:
    return (
        MediaPathFlavor.WINDOWS
        if os.name == "nt"
        else MediaPathFlavor.POSIX
    )


def _newline() -> str:
    return chr(10)


def _tiny_model() -> SpeechModel:
    payload = bytes([7]) * 32
    return SpeechModel(
        model_id=_MODEL_ID,
        display_name="Tiny test model",
        repository="example/tiny",
        revision="0123456789abcdef0123456789abcdef01234567",
        description="One synthetic model",
        licence="test licence",
        licence_url="https://example.invalid/licence",
        author="tests",
        source_page="https://example.invalid/model",
        multilingual=True,
        files=(
            SpeechModelFile(
                name="model.bin",
                url="https://example.invalid/model/model.bin",
                size_bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(),
            ),
        ),
    )


def _publish_model(root: Path, model: SpeechModel) -> None:
    directory = root / f"{model.model_id}-{model.revision[:12]}"
    directory.mkdir(parents=True)
    for item in model.files:
        (directory / item.name).write_bytes(bytes([7]) * item.size_bytes)
    (directory / SPEECH_MODEL_MANIFEST).write_text(
        json.dumps(
            {
                "schema": SPEECH_MODEL_STORE_SCHEMA,
                "model_id": model.model_id,
                "revision": model.revision,
                "files": [
                    {"name": item.name, "sha256": item.sha256}
                    for item in model.files
                ],
            }
        ),
        encoding="utf-8",
    )


class _Scripted:
    """A recogniser with the product's own signature; reports fixed lines."""

    def __init__(self, *lines: tuple[float, float, str], fail: bool = False):
        self.lines = lines
        self.fail = fail
        self.calls: list[int] = []

    def __call__(
        self,
        pcm: bytes,
        sample_rate: int,
        model_directory: Path,
        *,
        cancelled: Callable[[], bool],
    ) -> SpeechRecognizerOutput:
        self.calls.append(len(pcm))
        if self.fail:
            raise RuntimeError("scripted recogniser failure")
        return SpeechRecognizerOutput(
            language="zh",
            language_probability=0.99,
            segments=tuple(
                SpeechRecognizerSegment(start, end, text)
                for start, end, text in self.lines
            ),
        )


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
        name="Transcription",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
        project_id="project-transcribe",
    )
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
    path = directory / "transcribe.movix"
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


def _whole_request_text(request: AiChatRequest) -> str:
    return _newline().join(message.content for message in request.messages)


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
    def __init__(self, owner: _Factory) -> None:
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
        raise AssertionError("the transcription flow never probes")


def _gateway(tmp_path: Path, factory: _Factory | None = None) -> tuple[object, _Factory]:
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    resolved = factory if factory is not None else _Factory()
    gateway, _owner, _keys = make_assistant_gateway(
        tmp_path, providers=resolved, vision_model=""
    )
    return gateway, resolved


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    recognizer: _Scripted,
    install_model: bool,
    factory: _Factory | None = None,
) -> tuple[object, object, Path, WorkspaceDriver, Path, SpeechModel]:
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    model = _tiny_model()
    model_root = tmp_path / "models"
    if install_model:
        _publish_model(model_root, model)
    gateway, _factory = _gateway(tmp_path, factory)
    media = tmp_path / "transcribe.mp4"
    _write_take(media)
    source = _project_file(tmp_path, media)
    window = WorkspaceWindow(
        _assistant_ai_gateway=gateway,
        _assistant_ai_speech_backend=AssistantSpeechBackend(
            recognizer=recognizer,
            model_root=lambda: model_root,
            catalogue=(model,),
            default_model_id=_MODEL_ID,
        ),
    )
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=application)
    return application, window, source, driver, model_root, model


def _open_review(driver: WorkspaceDriver) -> None:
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
    driver.wait_for(
        lambda: driver.assistant_task_transcript_sources() != [],
        description="the transcript source control",
        timeout_ms=_WAIT_MS,
    )


def _use_local_transcription(driver: WorkspaceDriver) -> None:
    driver.select_assistant_task_transcript_source("local_asr")
    driver.wait_for(
        lambda: driver.assistant_task_transcript_rows() == (False, True),
        description="the model row instead of the SRT path row",
        timeout_ms=_WAIT_MS,
    )


def _wait_candidate_preview(driver: WorkspaceDriver) -> None:
    driver.wait_for(
        lambda: driver.assistant_candidate_button_state("apply")
        == (True, True),
        description="the presented transcription candidate",
        timeout_ms=_WAIT_MS,
    )


def _project_facts(baseline: dict) -> dict:
    return {key: value for key, value in baseline.items() if key != "playhead"}


def test_the_review_offers_both_sources_and_states_the_model_before_installing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, window, _source, driver, _root, model = _open_workspace(
        tmp_path,
        monkeypatch,
        recognizer=_Scripted(*LINES),
        install_model=False,
    )
    try:
        _open_review(driver)
        sources = driver.assistant_task_transcript_sources()
        assert [value for _label, value in sources] == [
            "srt_file",
            "local_asr",
        ]
        assert driver.assistant_task_transcript_rows() == (True, False)

        _use_local_transcription(driver)
        model_text = driver.assistant_task_transcript_model_text()
        assert model.display_name in model_text
        assert "32 bytes" in model_text
        assert model.licence in model_text
        # Nothing is downloaded by selecting the source, and a start that would
        # need a model Movix does not have yet is not offered.
        assert driver.assistant_edit_task_button_state("start") == (
            True,
            False,
        )
        visible, enabled, label = (
            driver.assistant_task_transcript_model_button_state()
        )
        assert (visible, enabled) == (True, True)
        assert label == _translate("Download model")
    finally:
        _dispose_window(window, app)


def test_installing_the_model_is_the_users_action_and_unblocks_the_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, window, _source, driver, model_root, model = _open_workspace(
        tmp_path,
        monkeypatch,
        recognizer=_Scripted(*LINES),
        install_model=False,
    )
    payload = bytes([7]) * model.files[0].size_bytes

    class _Body:
        def read(self, size: int) -> bytes:
            nonlocal payload
            chunk, payload = payload, b""
            return chunk

        def __enter__(self) -> "_Body":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *_a, **_k: _Body()
    )
    try:
        _open_review(driver)
        _use_local_transcription(driver)

        driver.click_assistant_task_transcript_model()

        driver.wait_for(
            lambda: driver.assistant_edit_task_button_state("start")
            == (True, True),
            description="a start that can use the installed model",
            timeout_ms=_WAIT_MS,
        )
        directory = model_root / f"{model.model_id}-{model.revision[:12]}"
        assert (directory / SPEECH_MODEL_MANIFEST).is_file()
        assert "installed on this device" in (
            driver.assistant_task_transcript_model_text().lower()
        )
    finally:
        _dispose_window(window, app)


def _images(request: AiChatRequest) -> list[object]:
    return [image for message in request.messages for image in message.images]


def _system_text(request: AiChatRequest) -> str:
    return _newline().join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def test_a_local_transcription_waits_for_apply_and_sends_no_media_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = _Factory()
    app, window, source, driver, _root, model = _open_workspace(
        tmp_path,
        monkeypatch,
        recognizer=_Scripted(*LINES),
        install_model=True,
        factory=factory,
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    before = _project_facts(_project_baseline(window, source))
    try:
        _open_review(driver)
        _use_local_transcription(driver)
        assert driver.assistant_edit_task_button_state("start") == (True, True)
        assert model.display_name in (
            driver.assistant_task_transcript_model_text()
        )
        # Reviewing transcribes nothing and sends nothing.
        assert factory.requests == []
        assert _project_facts(_project_baseline(window, source)) == before

        driver.click_assistant_edit_task("start")
        _wait_candidate_preview(driver)

        # The evidence was recognized locally; the request carries the closed
        # evidence payload and no audio, picture, file name or path.
        assert len(factory.requests) == 1
        request = factory.requests[0]
        assert _images(request) == []
        system = _system_text(request)
        assert "movix.ai.voiceover-evidence.v1" in system
        assert "结论先说" in system
        assert '"kind": "local_asr"' in system
        assert _MODEL_ID in system
        # The evidence block carries the recognized text and times only: the
        # take's file name, its local path and the model's own files stay here.
        # (The separately authorized Asset metadata block is not the evidence,
        # and it never carries a file name or a path either.)
        whole = _whole_request_text(request)
        assert "transcribe.mp4" not in whole
        assert str(tmp_path) not in whole
        assert "model.bin" not in whole
        # Previewing never writes the Project.
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert state.project.timeline.duration == Time.zero()
        assert _project_facts(_project_baseline(window, source)) == before

        runtime = window._current_runtime()
        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: runtime.preview_runtime.candidate_preview_active,
            description="the isolated candidate preview",
            timeout_ms=_WAIT_MS,
        )
        previewed = session.observe()
        assert previewed.editing.history.entry_count == 0
        assert previewed.project.timeline.duration == Time.zero()

        driver.click_assistant_candidate("apply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the applied transcription cut",
            timeout_ms=_WAIT_MS,
        )
        _wait_apply_settled(driver, driver.assistant_panel())
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.state.is_dirty is True
        # 4.2 s is inside a measured pause, so the claimed window is used as
        # asked: one Clip ending on the frame grid at 4.2 s.
        assert state.project.timeline.duration == Time.seconds("4.2")
        written = state.project.timeline.get_track(
            state.project.sequence.main_media_track_id
        )
        assert len(written.items) == 1
        assert written.items[0].elements[0].source_range.end == (
            Time.seconds("4.2")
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
        assert session.observe().project.timeline.duration == (
            Time.seconds("4.2")
        )
    finally:
        _dispose_window(window, app)


def test_a_failed_transcription_keeps_the_srt_entry_and_retries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recognizer = _Scripted(*LINES, fail=True)
    app, window, source, driver, _root, _model = _open_workspace(
        tmp_path,
        monkeypatch,
        recognizer=recognizer,
        install_model=True,
    )
    session = window.workspace.get_project_session(
        tab_id=window._current_runtime().tab_id,
        session_id=window._current_runtime().session_id,
    )
    before = _project_facts(_project_baseline(window, source))
    try:
        _open_review(driver)
        _use_local_transcription(driver)
        driver.click_assistant_edit_task("start")
        driver.wait_for(
            lambda: driver.assistant_edit_task_button_state("retry")
            == (True, True),
            description="the failed transcription step",
            timeout_ms=_WAIT_MS,
        )
        text = driver.assistant_edit_task_text()
        assert "not completed" in text.lower()
        # Nothing was written and nothing was sent.
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert _project_facts(_project_baseline(window, source)) == before
        # The SRT entry stays reachable after a failed local transcription.
        assert driver.assistant_task_transcript_rows() == (False, True)
        assert driver.assistant_task_transcript_sources() != []

        # Retry repeats the same frozen step; a working recogniser finishes it.
        recognizer.fail = False
        driver.click_assistant_edit_task("retry")
        _wait_candidate_preview(driver)
        assert session.observe().editing.history.entry_count == 0
        assert _project_facts(_project_baseline(window, source)) == before
    finally:
        _dispose_window(window, app)
