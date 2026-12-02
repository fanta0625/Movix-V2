"""Local transcription: shared decode, source times, clamping, refusals.

The take is a real 16-bit WAV with known tone bursts, decoded by the production
Audio Stream execution. Only the recogniser is scripted, so the test pins the
parts the recogniser must not own: where the source range starts, what the
signal is, how a timestamp is quantised and clamped, and what a refusal is.
"""

from __future__ import annotations

import importlib.util
import math
import struct
from array import array
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media import MediaError
from movix.media._speech_evidence import SPEECH_OUTPUT_SPEC, SpeechAnalysisRequest
from movix.media._speech_recognizer import (
    MAX_TRANSCRIPTION_SOURCE,
    SPEECH_TRANSCRIPTION_POLICY,
    SPEECH_TRANSCRIPTION_PROMPT,
    SpeechRecognizerOutput,
    SpeechRecognizerSegment,
    SpeechTranscriptionErrorCode,
    transcribe_speech,
)
from movix.media.playback_audio import AudioDecodeCancelled

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)

SAMPLE_RATE = 16_000


def _write_take(path: Path, *, seconds: float = 3.0) -> None:
    """Write a mono 16-bit WAV whose signal is a known ramp of bursts."""

    import av

    total = int(seconds * SAMPLE_RATE)
    samples = array("h", bytes(2 * total))
    for index in range(total):
        position = index / SAMPLE_RATE
        amplitude = 0.4 if int(position * 2) % 2 == 0 else 0.0
        samples[index] = int(
            amplitude * 32_767 * math.sin(2 * math.pi * 220.0 * position)
        )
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


def _binding(path: Path) -> ContainerStreamBinding:
    import av

    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        return ContainerStreamBinding(
            stream.index,
            StreamKind.AUDIO,
            int(stream.id) if stream.id is not None else None,
        )


def _request(
    path: Path,
    *,
    start: Time | None = None,
    duration: Time | None = None,
) -> SpeechAnalysisRequest:
    return SpeechAnalysisRequest(
        media_path=path,
        binding=_binding(path),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=SAMPLE_RATE,
        source_range=TimeRange(
            start if start is not None else Time.zero(),
            duration if duration is not None else Time(3, 1),
        ),
        output_spec=SPEECH_OUTPUT_SPEC,
    )


class _Scripted:
    """A recogniser that reports fixed lines and records what it received."""

    def __init__(
        self,
        *segments: tuple[float, float, str],
        language: str = "zh",
        probability: float = 0.99,
    ) -> None:
        self.segments = segments
        self.language = language
        self.probability = probability
        self.calls: list[tuple[int, int, Path]] = []

    def __call__(
        self,
        pcm: bytes,
        sample_rate: int,
        model_directory: Path,
        *,
        cancelled: object,
    ) -> SpeechRecognizerOutput:
        assert callable(cancelled)
        self.calls.append((len(pcm), sample_rate, model_directory))
        return SpeechRecognizerOutput(
            language=self.language,
            language_probability=self.probability,
            segments=tuple(
                SpeechRecognizerSegment(start, end, text)
                for start, end, text in self.segments
            ),
        )


@pytest.fixture()
def model_directory(tmp_path: Path) -> Path:
    directory = tmp_path / "model"
    directory.mkdir()
    (directory / "model.bin").write_bytes(b"stub")
    return directory


def test_the_recogniser_receives_the_decoded_take_and_its_source_range(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take, seconds=3.0)
    recognizer = _Scripted((0.5, 1.0, "第一句"), (1.5, 2.0, "第二句"))

    transcription = transcribe_speech(
        _request(take),
        model_id="whisper-test",
        model_directory=model_directory,
        recognizer=recognizer,
    )

    # The recogniser gets 16 kHz mono float32 PCM: the shared decode converts and
    # downsamples, so no second decoder or resampler exists for transcription.
    pcm_bytes, sample_rate, directory = recognizer.calls[0]
    assert sample_rate == SAMPLE_RATE
    assert directory == model_directory
    assert pcm_bytes == 3 * SAMPLE_RATE * 4
    assert transcription.cues == (
        (TimeRange.from_start_end(Time(1, 2), Time(1, 1)), "第一句"),
        (TimeRange.from_start_end(Time(3, 2), Time(2, 1)), "第二句"),
    )
    assert transcription.policy == SPEECH_TRANSCRIPTION_POLICY
    assert transcription.language == "zh"
    assert transcription.model_id == "whisper-test"


def test_timestamps_are_mapped_onto_the_analyzed_source_range(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take, seconds=6.0)
    recognizer = _Scripted((0.0, 0.4, "偏移之后"))

    transcription = transcribe_speech(
        _request(take, start=Time(2, 1), duration=Time(4, 1)),
        model_id="whisper-test",
        model_directory=model_directory,
        recognizer=recognizer,
    )

    # A take analyzed from 2 s reports the cue at 2 s, never at 0 s: the
    # recogniser's own signal starts where the analyzed range starts.
    assert transcription.cues[0][0] == TimeRange.from_start_end(
        Time(2, 1), Time(12, 5)
    )
    assert transcription.analyzed_range == TimeRange(Time(2, 1), Time(4, 1))


def test_timestamps_are_quantised_clamped_and_ordered(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take, seconds=3.0)
    recognizer = _Scripted(
        (-1.0, 0.5, "negative start"),
        (0.48, 0.62, "overlaps the previous end"),
        (1.0, 1.0, "empty range"),
        (1.2, 99.0, "past the end of the take"),
        (1.5, 1.6, "   "),
    )

    transcription = transcribe_speech(
        _request(take),
        model_id="whisper-test",
        model_directory=model_directory,
        recognizer=recognizer,
    )

    ranges = [cue[0] for cue in transcription.cues]
    assert ranges[0].start == Time.zero()
    assert ranges[0].end == Time(1, 2)
    # The overlapping line starts where the previous one ends; nothing overlaps.
    for earlier, later in zip(ranges, ranges[1:]):
        assert later.start >= earlier.end
    # An instant past the take is clamped to its end, never emitted outside it.
    assert ranges[-1].end == Time(3, 1)
    assert all(
        cue[0].start >= transcription.analyzed_range.start
        and cue[0].end <= transcription.analyzed_range.end
        for cue in transcription.cues
    )
    # An empty line is dropped instead of becoming an empty cut candidate.
    assert all(cue[1].strip() for cue in transcription.cues)
    assert "empty range" not in {cue[1] for cue in transcription.cues}


def test_no_recognized_speech_is_a_typed_refusal(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take)

    with pytest.raises(MediaError) as error:
        transcribe_speech(
            _request(take),
            model_id="whisper-test",
            model_directory=model_directory,
            recognizer=_Scripted((0.5, 1.0, "   ")),
        )
    assert error.value.code == SpeechTranscriptionErrorCode.NO_SPEECH.value


def test_a_missing_model_directory_is_a_typed_refusal(
    tmp_path: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take)

    with pytest.raises(MediaError) as error:
        transcribe_speech(
            _request(take),
            model_id="whisper-test",
            model_directory=tmp_path / "absent",
            recognizer=_Scripted((0.5, 1.0, "line")),
        )
    assert error.value.code == SpeechTranscriptionErrorCode.MODEL_MISSING.value


def test_a_take_longer_than_the_bounded_range_is_refused_before_decoding(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take, seconds=1.0)
    recognizer = _Scripted((0.0, 1.0, "line"))
    request = SpeechAnalysisRequest(
        media_path=take,
        binding=_binding(take),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=SAMPLE_RATE,
        source_range=TimeRange(Time.zero(), MAX_TRANSCRIPTION_SOURCE + Time(1, 1)),
        output_spec=SPEECH_OUTPUT_SPEC,
    )

    with pytest.raises(MediaError) as error:
        transcribe_speech(
            request,
            model_id="whisper-test",
            model_directory=model_directory,
            recognizer=recognizer,
        )
    assert error.value.code == SpeechTranscriptionErrorCode.SOURCE_TOO_LONG.value
    assert recognizer.calls == []


def test_a_cancelled_decode_reports_cancellation_not_a_failure(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take)
    recognizer = _Scripted((0.0, 1.0, "line"))

    with pytest.raises(AudioDecodeCancelled):
        transcribe_speech(
            _request(take),
            model_id="whisper-test",
            model_directory=model_directory,
            recognizer=recognizer,
            cancelled=lambda: True,
        )
    assert recognizer.calls == []


def test_each_stage_is_reported_once_in_order(
    tmp_path: Path,
    model_directory: Path,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take)
    stages: list[str] = []

    transcribe_speech(
        _request(take),
        model_id="whisper-test",
        model_directory=model_directory,
        recognizer=_Scripted((0.5, 1.0, "line")),
        on_stage=lambda stage: stages.append(stage.value),
    )

    assert stages == ["decoding_audio", "loading_model", "recognizing_speech"]


def test_the_production_recogniser_needs_its_optional_dependency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    take = tmp_path / "take.wav"
    _write_take(take)
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper", None)

    with pytest.raises(MediaError) as error:
        transcribe_speech(
            _request(take),
            model_id="whisper-test",
            model_directory=tmp_path,
        )
    assert error.value.code == (
        SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value
    )


def test_the_production_recogniser_refuses_an_unloadable_model_directory(
    tmp_path: Path,
) -> None:
    """An empty directory is a real install problem, not a network fetch."""

    if importlib.util.find_spec("faster_whisper") is None:
        pytest.skip("the optional speech dependency is not installed")
    take = tmp_path / "take.wav"
    _write_take(take)

    with pytest.raises(MediaError) as error:
        transcribe_speech(
            _request(take),
            model_id="whisper-test",
            model_directory=tmp_path,
        )
    assert error.value.code == (
        SpeechTranscriptionErrorCode.MODEL_UNREADABLE.value
    )


def test_the_chinese_primer_is_part_of_the_documented_policy() -> None:
    """Whisper's Chinese default is Traditional; the primer fixes the script."""

    assert "简体中文" in SPEECH_TRANSCRIPTION_PROMPT
    assert SPEECH_TRANSCRIPTION_POLICY == "movix.media.speech-transcription.v1"
    assert struct.calcsize("f") == 4
