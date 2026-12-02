"""Local speech/pause evidence: real decode, span classification, cancellation.

The fixture is generated here instead of being committed: it is one tone-burst
recording whose burst and silence boundaries are known exactly, so the test can
assert *where* a pause is, not merely that some pause exists.
"""

from __future__ import annotations

import importlib.util
import math
import struct
from array import array
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media._speech_evidence import (
    MIN_PAUSE_RUN,
    SPEECH_EVIDENCE_POLICY,
    SPEECH_OUTPUT_SPEC,
    SpeechAnalysisRequest,
    SpeechEvidenceAnalysis,
    analyze_speech_evidence,
)

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)

SAMPLE_RATE = 16_000
TONE_HZ = 220.0
#: (start_seconds, duration_seconds) of each spoken burst of the fixture.
BURSTS = (
    (0.20, 0.60),
    (1.40, 0.90),
    (3.00, 0.40),
    (4.20, 0.70),
)


def _write_fixture(path: Path, *, duration_seconds: float = 5.5) -> None:
    """Write a mono 16-bit PCM WAV of tone bursts separated by silence."""

    import av

    total = int(duration_seconds * SAMPLE_RATE)
    samples = array("h", bytes(2 * total))
    for start, duration in BURSTS:
        first = int(start * SAMPLE_RATE)
        last = min(total, first + int(duration * SAMPLE_RATE))
        for index in range(first, last):
            value = 0.35 * math.sin(2 * math.pi * TONE_HZ * index / SAMPLE_RATE)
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


def _stream_binding(path: Path) -> ContainerStreamBinding:
    import av

    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        return ContainerStreamBinding(
            stream.index,
            StreamKind.AUDIO,
            int(stream.id) if stream.id is not None else None,
        )


def _request(path: Path, duration: Time | None = None) -> SpeechAnalysisRequest:
    total = duration or Time.seconds("5.5")
    return SpeechAnalysisRequest(
        media_path=path,
        binding=_stream_binding(path),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=SAMPLE_RATE,
        source_range=TimeRange(Time.zero(), total),
    )


@pytest.fixture()
def fixture_media(tmp_path: Path) -> Path:
    path = tmp_path / "voiceover.wav"
    _write_fixture(path)
    return path


def test_bursts_become_speech_and_gaps_become_pauses(
    fixture_media: Path,
) -> None:
    analysis = analyze_speech_evidence(_request(fixture_media))

    assert analysis.policy == SPEECH_EVIDENCE_POLICY
    assert analysis.has_speech
    assert len(analysis.speech) == len(BURSTS)
    assert len(analysis.pauses) == len(BURSTS) + 1
    # The 20 ms analysis grid bounds every boundary, and the tone is loud
    # enough that no burst is dropped by the minimum-speech rule.
    for span, (start, duration) in zip(analysis.speech, BURSTS):
        assert abs(
            span.start.to_fraction()
            - Time.seconds(Decimal(str(start))).to_fraction()
        ) <= Time(1, 20).to_fraction()
        assert abs(
            span.duration.to_fraction()
            - Time.seconds(Decimal(str(duration))).to_fraction()
        ) <= Time(1, 20).to_fraction()
    # Nothing else is claimed: the spans cover the analyzed range exactly once.
    covered = Time.zero()
    for span in analysis.speech + analysis.pauses:
        covered += span.duration
    assert covered == analysis.analyzed_range.duration


def test_every_pause_is_at_least_the_declared_minimum(
    fixture_media: Path,
) -> None:
    analysis = analyze_speech_evidence(_request(fixture_media))

    assert all(span.duration >= MIN_PAUSE_RUN for span in analysis.pauses)


def test_pause_lookup_answers_a_real_cut_question(
    fixture_media: Path,
) -> None:
    analysis = analyze_speech_evidence(_request(fixture_media))

    inside = Time.seconds("1.0")
    pause = analysis.pause_containing(inside)
    assert pause is not None
    assert pause.contains_strict(inside)
    # 1.0 s is silence; 1.5 s is inside the second burst.
    assert analysis.pause_containing(Time.seconds("1.5")) is None
    nearest = analysis.nearest_pause(Time.seconds("1.5"))
    assert nearest is not None and nearest.end <= Time.seconds("1.5")


def test_silence_only_recording_claims_no_speech(tmp_path: Path) -> None:
    path = tmp_path / "silent.wav"
    import av

    total = SAMPLE_RATE
    with av.open(str(path), "w") as output:
        stream = output.add_stream("pcm_s16le", rate=SAMPLE_RATE)
        stream.layout = "mono"
        frame = av.AudioFrame(format="s16", layout="mono", samples=total)
        frame.sample_rate = SAMPLE_RATE
        frame.time_base = Fraction(1, SAMPLE_RATE)
        frame.pts = 0
        frame.planes[0].update(struct.pack("<h", 0) * total)
        output.mux(stream.encode(frame))
        output.mux(stream.encode(None))

    analysis = analyze_speech_evidence(_request(path, Time.seconds(1)))

    assert analysis.has_speech is False
    assert analysis.speech == ()
    # A silent recording is one continuous pause; the module never invents a
    # speech boundary and never claims the file is unreadable.
    assert len(analysis.pauses) == 1
    assert analysis.pauses[0] == analysis.analyzed_range


def test_cancelled_decode_stops_without_a_result(fixture_media: Path) -> None:
    from movix.media import AudioDecodeCancelled

    with pytest.raises(AudioDecodeCancelled):
        analyze_speech_evidence(_request(fixture_media), cancelled=lambda: True)


def test_request_refuses_a_non_audio_binding(fixture_media: Path) -> None:
    from movix.media import MediaError

    with pytest.raises(MediaError):
        SpeechAnalysisRequest(
            media_path=fixture_media,
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=SAMPLE_RATE,
            source_range=TimeRange(Time.zero(), Time.seconds(1)),
        )


def test_analysis_value_refuses_a_span_outside_its_range() -> None:
    analyzed = TimeRange(Time.seconds(1), Time.seconds(2))
    with pytest.raises(ValueError):
        SpeechEvidenceAnalysis(
            analyzed_range=analyzed,
            speech=(TimeRange(Time.zero(), Time.seconds(1)),),
            pauses=(),
            hop=Time(1, 50),
            threshold_dbfs=-30.0,
            noise_floor_dbfs=-60.0,
        )


def test_output_spec_is_the_documented_analysis_grid() -> None:
    assert SPEECH_OUTPUT_SPEC.sample_rate == 16_000
    assert SPEECH_OUTPUT_SPEC.channel_count == 1
