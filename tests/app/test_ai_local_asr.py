"""The on-device transcription owner: install state, stages, evidence, refusal.

Everything here runs the production path: the closed model store with a tiny
synthetic pinned model, the real Audio Stream decode of a real take, the real
voice-over evidence assembly, and only the recogniser scripted. No test
downloads a real model or speaks into a microphone.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app._ai_local_asr import (
    AiLocalAsrProjection,
    AiSpeechModelDownloadJob,
    AiSpeechModelFailure,
    AiSpeechModelReady,
    AiSpeechTranscriptionJob,
    AiSpeechTranscriptionStage,
    is_install_failure,
    local_asr_projection,
    transcription_input,
)
from movix.app._ai_voiceover import (
    AiSpeechEvidence,
    AiSpeechEvidenceFailure,
    AiTranscriptSource,
    local_asr_selection,
    resolve_voiceover_asset,
)
from movix.core import (
    AssetUserMetadata,
    AudioStream,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    VideoStream,
    ContainerStreamBinding,
)
from movix.media._speech_models import (
    SPEECH_MODEL_MANIFEST,
    SPEECH_MODEL_STORE_SCHEMA,
    SpeechModel,
    SpeechModelDownloadProgress,
    SpeechModelErrorCode,
    SpeechModelFile,
    SpeechModelState,
    inspect_speech_model,
    speech_model_directory,
)
from movix.media._speech_recognizer import (
    SpeechRecognizerOutput,
    SpeechRecognizerSegment,
    SpeechTranscriptionErrorCode,
)
from tests.core.support import local_media_target, video_baseline_for

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)

SAMPLE_RATE = 16_000
EDIT_RATE = FrameRate(25)
MODEL_ID = "whisper-test-tiny"
#: (start_seconds, duration_seconds) of each spoken burst of the take.
BURSTS = (
    (0.20, 0.60),
    (1.40, 0.90),
    (3.00, 0.40),
    (4.20, 0.70),
)
WAIT_SECONDS = 30.0


def _tiny_model() -> SpeechModel:
    payload = bytes([7]) * 32
    return SpeechModel(
        model_id=MODEL_ID,
        display_name="Tiny test model",
        repository="example/tiny",
        revision="0123456789abcdef0123456789abcdef01234567",
        description="One synthetic model",
        licence="test",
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


def _install_model(root: Path, model: SpeechModel) -> Path:
    """Publish a tiny verified model without any network at all."""

    directory = speech_model_directory(root, model)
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
    return directory


class _Scripted:
    """A recogniser that reports fixed lines for the signal it receives."""

    def __init__(
        self,
        *segments: tuple[float, float, str],
        language: str = "zh",
    ) -> None:
        self.segments = segments
        self.language = language

    def __call__(
        self,
        pcm: bytes,
        sample_rate: int,
        model_directory: Path,
        *,
        cancelled: Callable[[], bool],
    ) -> SpeechRecognizerOutput:
        return SpeechRecognizerOutput(
            language=self.language,
            language_probability=0.99,
            segments=tuple(
                SpeechRecognizerSegment(start, end, text)
                for start, end, text in self.segments
            ),
        )


def _write_take(path: Path, *, duration_seconds: str = "5.5") -> None:
    import av
    import math
    from array import array
    from fractions import Fraction

    total = int(Decimal(duration_seconds) * SAMPLE_RATE)
    samples = array("h", bytes(2 * total))
    for start, duration in BURSTS:
        first = int(Decimal(str(start)) * SAMPLE_RATE)
        last = min(total, first + int(Decimal(str(duration)) * SAMPLE_RATE))
        for index in range(first, last):
            value = 0.35 * math.sin(2 * math.pi * 220.0 * index / SAMPLE_RATE)
            samples[index] = int(value * 32_767)
    with av.open(str(path), "w") as output:
        stream = output.add_stream("pcm_s16le", rate=SAMPLE_RATE)
        stream.layout = "mono"
        frame = av.AudioFrame(format="s16", layout="mono", samples=total)
        frame.sample_rate = SAMPLE_RATE
        frame.time_base = Fraction(1, SAMPLE_RATE)
        frame.pts = 0
        frame.planes[0].update(samples.tobytes())
        output.mux(stream.encode(frame))
        output.mux(stream.encode(None))


def _audio_binding(path: Path) -> ContainerStreamBinding:
    import av

    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        return ContainerStreamBinding(
            stream.index,
            StreamKind.AUDIO,
            int(stream.id) if stream.id is not None else None,
        )


def _project(path: Path, duration: str = "5.5") -> Project:
    project = Project.create(
        name="Voice-over",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-asr",
        sequence_id="sequence-asr",
        timeline_id="timeline-asr",
    )
    project.add_asset(
        asset_id="asset-take",
        name="take.wav",
        semantic_media_target=local_media_target(path),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(duration),
            frame_rate=EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(duration),
                frame_rate=EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a",
                Time.seconds(duration),
                SAMPLE_RATE,
                binding=_audio_binding(path),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a"),
        user_metadata=AssetUserMetadata(display_name="口播"),
    )
    return project


def _voiceover(path: Path):
    return resolve_voiceover_asset(_project(path), "asset-take")


class _Collector:
    """Collect the job's reports on the worker thread and wait for the terminal."""

    def __init__(self) -> None:
        self.values: list[object] = []
        self._done = threading.Event()

    def emit(self, value: object) -> None:
        self.values.append(value)
        if not isinstance(
            value,
            (AiSpeechTranscriptionStage, SpeechModelDownloadProgress),
        ):
            self._done.set()

    def wait(self) -> None:
        assert self._done.wait(WAIT_SECONDS), "the job never reported"

    @property
    def terminal(self) -> object:
        for value in reversed(self.values):
            if isinstance(value, (AiSpeechEvidence, AiSpeechEvidenceFailure,
                                  AiSpeechModelReady, AiSpeechModelFailure)):
                return value
        raise AssertionError("no terminal value")

    @property
    def stages(self) -> list[str]:
        return [
            value.stage.value
            for value in self.values
            if isinstance(value, AiSpeechTranscriptionStage)
        ]


@pytest.fixture()
def take(tmp_path: Path) -> Path:
    path = tmp_path / "take.wav"
    _write_take(path)
    return path


# -- install state --------------------------------------------------------


def test_a_model_is_only_ready_when_it_is_published_here(
    tmp_path: Path,
) -> None:
    model = _tiny_model()
    projection = local_asr_projection(
        MODEL_ID, root=tmp_path, catalogue=(model,)
    )
    assert isinstance(projection, AiLocalAsrProjection)
    assert projection.state is SpeechModelState.MISSING
    assert not projection.ready
    assert projection.needs_install
    assert projection.download_size_bytes == model.download_size_bytes

    _install_model(tmp_path, model)
    ready = local_asr_projection(MODEL_ID, root=tmp_path, catalogue=(model,))
    assert ready.state is SpeechModelState.READY
    assert ready.ready
    assert not ready.needs_install


def test_without_the_optional_dependency_transcription_is_never_ready(
    tmp_path: Path,
) -> None:
    model = _tiny_model()
    _install_model(tmp_path, model)

    projection = local_asr_projection(
        MODEL_ID,
        root=tmp_path,
        catalogue=(model,),
        dependency_available=False,
    )

    assert projection.state is SpeechModelState.READY
    assert not projection.ready
    assert not projection.needs_install


def test_install_failures_are_not_retryable_on_the_same_input() -> None:
    assert is_install_failure(SpeechModelErrorCode.DOWNLOAD_FAILED.value)
    assert is_install_failure(
        "speech_transcription_dependency_missing"
    )
    assert not is_install_failure(
        "speech_transcription_no_speech"
    )
    with pytest.raises(TypeError):
        is_install_failure("")


# -- transcription job ----------------------------------------------------


def test_a_transcription_job_reports_stages_then_one_local_evidence(
    tmp_path: Path,
    take: Path,
) -> None:
    model = _tiny_model()
    _install_model(tmp_path, model)
    collector = _Collector()
    job = AiSpeechTranscriptionJob(
        emit=collector.emit,
        root=lambda: tmp_path,
        recognizer=_Scripted(
            (0.2, 0.8, "结论先说：这个方案能省一半时间。"),
            (1.4, 2.3, "第一个论据是导入流程。"),
        ),
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    assert job.start(
        asset=_voiceover(take),
        selection=local_asr_selection(MODEL_ID),
        edit_rate=EDIT_RATE,
    )
    collector.wait()

    assert collector.stages == [
        "decoding_audio",
        "loading_model",
        "recognizing_speech",
    ]
    evidence = collector.terminal
    assert isinstance(evidence, AiSpeechEvidence)
    assert evidence.transcript.source is AiTranscriptSource.LOCAL_ASR
    # The label is the model's name: local transcription has no file name.
    assert evidence.transcript.label == model.display_name
    assert evidence.transcript.model_id == MODEL_ID
    assert evidence.transcript.language == "zh"
    assert evidence.cue_count == 2
    # The measured pauses come from the same owner the SRT source uses.
    assert evidence.analysis.has_speech
    assert evidence.pause_count >= 1
    assert job.running is False


def test_the_evidence_payload_names_the_local_wording_without_any_path(
    tmp_path: Path,
    take: Path,
) -> None:
    from movix.app._ai_voiceover import evidence_payload, evidence_payload_text

    model = _tiny_model()
    _install_model(tmp_path, model)
    collector = _Collector()
    job = AiSpeechTranscriptionJob(
        emit=collector.emit,
        root=lambda: tmp_path,
        recognizer=_Scripted((0.2, 0.8, "结论先说")),
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    job.start(
        asset=_voiceover(take),
        selection=local_asr_selection(MODEL_ID),
        edit_rate=EDIT_RATE,
    )
    collector.wait()
    evidence = collector.terminal
    assert isinstance(evidence, AiSpeechEvidence)

    payload = evidence_payload(evidence)
    text = evidence_payload_text(evidence)
    source = payload["transcript_source"]
    assert isinstance(source, dict)
    assert source["kind"] == "local_asr"
    assert source["model"] == MODEL_ID
    assert "recognized" in str(source["writing"])
    assert "take.wav" not in text
    assert str(take) not in text
    assert "model.bin" not in text


def test_no_recognized_speech_is_a_retryable_typed_failure(
    tmp_path: Path,
    take: Path,
) -> None:
    model = _tiny_model()
    _install_model(tmp_path, model)
    collector = _Collector()
    job = AiSpeechTranscriptionJob(
        emit=collector.emit,
        root=lambda: tmp_path,
        recognizer=_Scripted((0.2, 0.8, "   ")),
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    job.start(
        asset=_voiceover(take),
        selection=local_asr_selection(MODEL_ID),
        edit_rate=EDIT_RATE,
    )
    collector.wait()

    failure = collector.terminal
    assert isinstance(failure, AiSpeechEvidenceFailure)
    assert failure.code == (
        SpeechTranscriptionErrorCode.NO_SPEECH.value
    )
    assert failure.retryable is True


def test_a_missing_model_is_a_typed_non_retryable_failure(
    tmp_path: Path,
    take: Path,
) -> None:
    model = _tiny_model()
    collector = _Collector()
    job = AiSpeechTranscriptionJob(
        emit=collector.emit,
        root=lambda: tmp_path,
        recognizer=_Scripted((0.2, 0.8, "line")),
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    job.start(
        asset=_voiceover(take),
        selection=local_asr_selection(MODEL_ID),
        edit_rate=EDIT_RATE,
    )
    collector.wait()

    failure = collector.terminal
    assert isinstance(failure, AiSpeechEvidenceFailure)
    assert failure.code == (
        SpeechTranscriptionErrorCode.MODEL_MISSING.value
    )
    assert failure.retryable is False


def test_a_missing_dependency_is_a_typed_non_retryable_failure(
    tmp_path: Path,
    take: Path,
) -> None:
    model = _tiny_model()
    _install_model(tmp_path, model)
    collector = _Collector()
    job = AiSpeechTranscriptionJob(
        emit=collector.emit,
        root=lambda: tmp_path,
        recognizer=_Scripted((0.2, 0.8, "line")),
        dependency_available=lambda: False,
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    job.start(
        asset=_voiceover(take),
        selection=local_asr_selection(MODEL_ID),
        edit_rate=EDIT_RATE,
    )
    collector.wait()

    failure = collector.terminal
    assert isinstance(failure, AiSpeechEvidenceFailure)
    assert failure.code == (
        SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value
    )
    assert failure.retryable is False


def test_a_cancelled_job_reports_nothing(
    tmp_path: Path,
    take: Path,
) -> None:
    model = _tiny_model()
    _install_model(tmp_path, model)
    started = threading.Event()

    def slow(pcm, sample_rate, model_directory, *, cancelled):
        started.set()
        while not cancelled():
            time.sleep(0.01)
        return SpeechRecognizerOutput("zh", 0.9, ())

    collector = _Collector()
    job = AiSpeechTranscriptionJob(
        emit=collector.emit,
        root=lambda: tmp_path,
        recognizer=slow,
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    job.start(
        asset=_voiceover(take),
        selection=local_asr_selection(MODEL_ID),
        edit_rate=EDIT_RATE,
    )
    assert started.wait(WAIT_SECONDS)
    job.cancel()
    assert not collector._done.wait(1.0)
    assert not any(
        isinstance(value, (AiSpeechEvidence, AiSpeechEvidenceFailure))
        for value in collector.values
    )


def test_only_a_local_selection_reaches_the_transcription_job(
    tmp_path: Path,
    take: Path,
) -> None:
    from movix.app._ai_voiceover import srt_transcript_selection

    model = _tiny_model()
    job = AiSpeechTranscriptionJob(
        emit=lambda value: None,
        root=lambda: tmp_path,
        catalogue=(model,),
        default_model_id=MODEL_ID,
    )
    with pytest.raises(ValueError):
        job.start(
            asset=_voiceover(take),
            selection=srt_transcript_selection("take.srt"),
            edit_rate=EDIT_RATE,
        )


def test_a_transcription_input_digest_covers_the_cues_not_a_path() -> None:
    from movix.media._speech_recognizer import SpeechTranscription
    from movix.core import TimeRange

    model = _tiny_model()
    transcription = SpeechTranscription(
        cues=(
            (TimeRange.from_start_end(Time(1, 2), Time(1, 1)), "第一句"),
            (TimeRange.from_start_end(Time(3, 2), Time(2, 1)), "第二句"),
        ),
        analyzed_range=TimeRange(Time.zero(), Time(3, 1)),
        model_id=MODEL_ID,
        language="zh",
        language_probability=0.99,
    )
    first = transcription_input(model, transcription)
    second = transcription_input(model, transcription)

    assert first == second
    assert first.source is AiTranscriptSource.LOCAL_ASR
    assert first.label == model.display_name
    assert "take" not in first.digest
    assert len(first.cues) == 2


# -- install job ----------------------------------------------------------


def test_a_model_download_job_publishes_and_reports_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = _tiny_model()
    payload = bytes([7]) * model.files[0].size_bytes

    class _Body:
        def read(self, size: int) -> bytes:
            nonlocal payload
            chunk, payload = payload, b""
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *_a, **_k: _Body()
    )
    collector = _Collector()
    job = AiSpeechModelDownloadJob(emit=collector.emit, root=lambda: tmp_path)
    assert job.start(model)
    collector.wait()

    ready = collector.terminal
    assert isinstance(ready, AiSpeechModelReady)
    assert ready.status.ready
    assert inspect_speech_model(model, tmp_path).ready
    assert any(
        isinstance(value, SpeechModelDownloadProgress)
        for value in collector.values
    )


def test_a_failed_download_is_reported_and_publishes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = _tiny_model()

    def refuse(*_args, **_kwargs):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    collector = _Collector()
    job = AiSpeechModelDownloadJob(emit=collector.emit, root=lambda: tmp_path)
    assert job.start(model)
    collector.wait()

    failure = collector.terminal
    assert isinstance(failure, AiSpeechModelFailure)
    assert failure.code == SpeechModelErrorCode.DOWNLOAD_FAILED.value
    assert not speech_model_directory(tmp_path, model).exists()
