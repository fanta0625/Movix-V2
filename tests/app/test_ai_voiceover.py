"""Local voice-over evidence: transcript reading, pause alignment, cut windows.

The take is a generated tone-burst recording, so the measured pause boundaries
are known: the tests can therefore assert *which* pause a boundary belongs to
and refuse a cut that lands inside an utterance, instead of only asserting that
"something" happened.
"""

from __future__ import annotations

import importlib.util
import math
from array import array
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from hashlib import sha256

from movix.app._ai_voiceover import (
    CUT_SNAP_TOLERANCE,
    AiSpeechEvidence,
    AiTranscriptCue,
    AiTranscriptInput,
    AiTranscriptSource,
    AiVoiceoverError,
    AiVoiceoverErrorCode,
    _align_boundary,
    build_speech_evidence,
    cut_windows,
    evidence_payload,
    evidence_payload_text,
    frame_ceil,
    frame_floor,
    frame_round,
    normalize_source_window,
    read_transcript_cues,
    resolve_voiceover_asset,
    seconds_text,
    segment_basis,
    transcript_file_text,
)
from movix.core import (
    Asset,
    AssetUserMetadata,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    VideoStream,
)
from movix.media import MediaError
from tests.core.support import local_media_target, video_baseline_for

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)

SAMPLE_RATE = 16_000
EDIT_RATE = FrameRate(25)
#: (start_seconds, duration_seconds) of each spoken burst of the take.
BURSTS = (
    (0.20, 0.60),
    (1.40, 0.90),
    (3.00, 0.40),
    (4.20, 0.70),
)
TRANSCRIPT = """1
00:00:00,200 --> 00:00:00,800
结论先说：这个方案能省一半时间。

2
00:00:01,400 --> 00:00:02,300
第一个论据是导入流程。

3
00:00:03,000 --> 00:00:03,400
第二个论据是校验。

4
00:00:04,200 --> 00:00:04,900
最后再说一遍结论。
"""


def _srt_cue(start: str, end: str, body: str) -> str:
    """One SRT block, built without depending on the host line separator."""

    newline = chr(10)
    return newline.join(["1", f"{start} --> {end}", body, ""])


def _write_take(path: Path, *, duration_seconds: str = "5.5") -> None:
    import av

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


def _project(
    path: Path,
    *,
    with_video: bool = True,
    duration: str = "5.5",
) -> Project:
    project = Project.create(
        name="Voice-over",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-vo",
        sequence_id="sequence-vo",
        timeline_id="timeline-vo",
    )
    streams = []
    confirmed = []
    if with_video:
        streams.append(
            VideoStream(
                "stream-v",
                Time.seconds(duration),
                frame_rate=EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            )
        )
        confirmed.append("stream-v")
    streams.append(
        AudioStream(
            "stream-a1",
            Time.seconds(duration),
            SAMPLE_RATE,
            binding=_audio_binding(path),
        )
    )
    confirmed.append("stream-a1")
    project.add_asset(
        asset_id="asset-take",
        name="take.wav",
        semantic_media_target=local_media_target(path),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(duration),
            frame_rate=EDIT_RATE,
        ),
        streams=tuple(streams),
        confirmed_stream_ids=tuple(confirmed),
        user_metadata=AssetUserMetadata(display_name="口播"),
    )
    return project


@pytest.fixture()
def take(tmp_path: Path) -> Path:
    path = tmp_path / "take.wav"
    _write_take(path)
    return path


def _transcript_input(text: str, duration: Time) -> AiTranscriptInput:
    """One user-supplied SRT, as the shared transcript input of a fine cut."""

    return AiTranscriptInput(
        source=AiTranscriptSource.SRT_FILE,
        label="take.srt",
        cues=read_transcript_cues(text, media_duration=duration),
        digest=sha256(text.encode("utf-8")).hexdigest(),
    )


def _srt_input_for_test() -> AiTranscriptInput:
    """One frozen SRT input for evidence values built without audio."""

    return AiTranscriptInput(
        source=AiTranscriptSource.SRT_FILE,
        label="take.srt",
        cues=(
            (TimeRange.from_start_end(Time.zero(), Time(1, 1)), "line"),
        ),
        digest="digest",
    )


def _evidence(path: Path, text: str = TRANSCRIPT):
    project = _project(path)
    asset = resolve_voiceover_asset(project, "asset-take")
    return asset, build_speech_evidence(
        asset,
        transcript=_transcript_input(text, asset.duration),
        edit_rate=EDIT_RATE,
    )


def test_transcript_cues_come_from_the_one_srt_reader(take: Path) -> None:
    cues = read_transcript_cues(TRANSCRIPT, media_duration=Time.seconds("5.5"))

    assert len(cues) == 4
    first_range, first_text = cues[0]
    assert first_range.start == Time(200, 1_000)
    assert first_range.end == Time(800, 1_000)
    assert first_text == "结论先说：这个方案能省一半时间。"


def test_evidence_aligns_every_cue_to_the_measured_pauses(take: Path) -> None:
    asset, evidence = _evidence(take)

    assert asset.display_name == "口播"
    assert evidence.cue_count == 4
    assert evidence.analysis.has_speech
    assert evidence.pause_count == 5
    # Each cue starts and ends inside a measured pause: the transcript timings
    # and the energy gate agree, so nothing had to move.
    assert all(cue.start_basis == "pause" for cue in evidence.cues)
    assert all(cue.end_basis == "pause" for cue in evidence.cues)
    assert evidence.adjusted_cue_count == 0
    assert evidence.covered_duration < evidence.asset.duration


def test_cut_windows_are_frame_aligned_and_inside_pauses(take: Path) -> None:
    _, evidence = _evidence(take)

    windows = cut_windows(evidence.analysis, EDIT_RATE)

    assert windows
    frame = EDIT_RATE.frame_duration
    for window in windows:
        assert window.start.to_fraction() % frame.to_fraction() == 0
        assert window.end.to_fraction() % frame.to_fraction() == 0
        assert any(
            pause.start <= window.start and window.end <= pause.end
            for pause in evidence.analysis.pauses
        )


def test_a_window_inside_pauses_is_accepted_unchanged(take: Path) -> None:
    _, evidence = _evidence(take)
    # 0 s is the edge of the take and 4.2 s is the start of a measured pause, so
    # both boundaries are legal as claimed and nothing is moved.
    requested = TimeRange.from_start_end(Time.zero(), Time(21, 5))

    applied, adjustments = normalize_source_window(
        requested, evidence, EDIT_RATE, segment_index=0
    )

    assert applied == requested
    assert adjustments == ()


def test_a_small_mismatch_snaps_into_the_pause_and_is_reported(
    take: Path,
) -> None:
    _, evidence = _evidence(take)
    # 4.24 s is 40 ms after the pause that ends at 4.2 s, i.e. already in the
    # next utterance; that is inside the snap tolerance, so it must move into
    # the pause and say so.
    requested = TimeRange.from_start_end(Time(106, 25), Time(11, 2))

    applied, adjustments = normalize_source_window(
        requested, evidence, EDIT_RATE, segment_index=2
    )
    assert applied.start == Time(21, 5)
    assert applied.end == Time(11, 2)
    assert len(adjustments) == 1
    assert "measured pause" in adjustments[0]


def test_a_boundary_inside_an_utterance_is_refused(take: Path) -> None:
    _, evidence = _evidence(take)
    # 1.90 s is the middle of the second burst.
    middle = frame_round(Time(19, 10), EDIT_RATE)
    requested = TimeRange.from_start_end(
        Time.zero(),
        middle,
    )

    with pytest.raises(AiVoiceoverError) as error:
        normalize_source_window(
            requested, evidence, EDIT_RATE, segment_index=1
        )
    assert error.value.code is AiVoiceoverErrorCode.CUT_NOT_ON_PAUSE
    assert "inside speech" in (error.value.details or "")


def test_a_boundary_outside_the_take_is_refused(take: Path) -> None:
    _, evidence = _evidence(take)
    requested = TimeRange.from_start_end(Time.zero(), Time.seconds(10))

    with pytest.raises(AiVoiceoverError) as error:
        normalize_source_window(
            requested, evidence, EDIT_RATE, segment_index=3
        )
    assert error.value.code is AiVoiceoverErrorCode.CUT_OUT_OF_RANGE


def test_snap_tolerance_is_the_documented_value() -> None:
    assert CUT_SNAP_TOLERANCE == Time(3, 10)


def test_frame_helpers_agree_on_the_edit_grid() -> None:
    time = Time(1, 100)

    assert frame_floor(time, EDIT_RATE) == Time.zero()
    assert frame_ceil(time, EDIT_RATE) == Time(1, 25)
    assert frame_round(Time(1, 100), EDIT_RATE) == Time.zero()
    assert frame_round(Time(2, 100), EDIT_RATE) == Time(1, 25)


def test_a_transcript_without_timecodes_is_refused(take: Path) -> None:
    with pytest.raises(AiVoiceoverError) as error:
        read_transcript_cues(
            "1\njust text\n", media_duration=Time.seconds("5.5")
        )
    assert error.value.code is AiVoiceoverErrorCode.TRANSCRIPT_CUE_INVALID


def test_an_empty_transcript_is_refused() -> None:
    with pytest.raises(AiVoiceoverError) as error:
        read_transcript_cues("  \n", media_duration=Time.seconds("5.5"))
    assert error.value.code is AiVoiceoverErrorCode.TRANSCRIPT_EMPTY


def test_a_cue_outside_the_take_is_refused() -> None:
    text = (
        "1\n00:00:09,000 --> 00:00:11,000\nlate line\n"
    )
    with pytest.raises(AiVoiceoverError) as error:
        read_transcript_cues(text, media_duration=Time.seconds("5.5"))
    assert error.value.code is AiVoiceoverErrorCode.TRANSCRIPT_OUT_OF_MEDIA


def test_overlapping_cues_are_refused() -> None:
    text = (
        "1\n00:00:01,000 --> 00:00:02,000\nfirst\n\n"
        "2\n00:00:01,500 --> 00:00:02,500\nsecond\n"
    )
    with pytest.raises(AiVoiceoverError) as error:
        read_transcript_cues(text, media_duration=Time.seconds("5.5"))
    assert error.value.code is AiVoiceoverErrorCode.TRANSCRIPT_OVERLAP


def test_a_take_without_a_confirmed_video_stream_is_refused(
    take: Path,
) -> None:
    project = _project(take, with_video=False)

    with pytest.raises(AiVoiceoverError) as error:
        resolve_voiceover_asset(project, "asset-take")
    assert error.value.code is AiVoiceoverErrorCode.NO_VIDEO_STREAM


def test_an_unknown_asset_is_refused(take: Path) -> None:
    project = _project(take)

    with pytest.raises(AiVoiceoverError) as error:
        resolve_voiceover_asset(project, "asset-missing")
    assert error.value.code is AiVoiceoverErrorCode.NO_AUDIO_STREAM


def test_a_transcript_file_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "take.srt"
    path.write_bytes(b"\xff\xfe\x00bad")

    with pytest.raises(AiVoiceoverError) as error:
        transcript_file_text(path)
    assert error.value.code is AiVoiceoverErrorCode.TRANSCRIPT_UNREADABLE


def test_a_missing_transcript_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(AiVoiceoverError) as error:
        transcript_file_text(tmp_path / "absent.srt")
    assert error.value.code is AiVoiceoverErrorCode.TRANSCRIPT_UNREADABLE


def test_transcript_file_reports_its_name_and_text(tmp_path: Path) -> None:
    path = tmp_path / "take.srt"
    path.write_text(TRANSCRIPT, encoding="utf-8")

    name, text = transcript_file_text(path)

    assert name == "take.srt"
    # Windows writes the file with CRLF; the reader does not rewrite content, it
    # only decodes it.
    assert text.replace(chr(13) + chr(10), chr(10)) == TRANSCRIPT


def test_evidence_payload_is_closed_local_data(take: Path) -> None:
    _, evidence = _evidence(take)

    payload = evidence_payload(evidence)
    text = evidence_payload_text(evidence)

    assert payload["asset_id"] == "asset-take"
    assert payload["cue_count"] == 4
    source = payload["transcript_source"]
    assert isinstance(source, dict)
    assert source["kind"] == "srt_file"
    assert "human" in source["writing"]
    # The transcript file name and every path stay on this machine: they are
    # review facts only (AIE-REQ-253/§14.2), never provider payload.
    assert "transcript_name" not in payload
    assert "take.srt" not in text
    assert "take.wav" not in text
    assert len(text) < 60_000
    cues = payload["transcript"]
    assert isinstance(cues, list) and cues[0]["cue_index"] == 1
    pauses = payload["speech_evidence"]["pauses_seconds"]
    assert isinstance(pauses, list) and len(pauses) == evidence.pause_count


def test_segment_basis_names_the_kept_transcript_lines(take: Path) -> None:
    _, evidence = _evidence(take)

    basis = segment_basis(evidence, TimeRange(Time.zero(), Time(5, 2)))

    assert any("结论" in line for line in basis)
    assert any("论据" in line for line in basis)
    assert all(isinstance(line, str) and line for line in basis)


def test_seconds_text_never_goes_through_a_float() -> None:
    assert seconds_text(Time.seconds(1)) == "1"
    assert seconds_text(Time(1, 3)) == "1/3"
    assert seconds_text(Time(3, 2)) == "3/2"


def test_a_silent_take_reports_no_speech(tmp_path: Path) -> None:
    import av

    path = tmp_path / "silent.wav"
    total = SAMPLE_RATE * 2
    with av.open(str(path), "w") as output:
        stream = output.add_stream("pcm_s16le", rate=SAMPLE_RATE)
        stream.layout = "mono"
        frame = av.AudioFrame(format="s16", layout="mono", samples=total)
        frame.sample_rate = SAMPLE_RATE
        frame.time_base = Fraction(1, SAMPLE_RATE)
        frame.pts = 0
        frame.planes[0].update(bytes(2 * total))
        output.mux(stream.encode(frame))
        output.mux(stream.encode(None))
    project = _project(path, duration="2")
    asset = resolve_voiceover_asset(project, "asset-take")

    with pytest.raises(AiVoiceoverError) as error:
        build_speech_evidence(
            asset,
            transcript=_transcript_input(
                _srt_cue("00:00:00,200", "00:00:01,000", "only a line"),
                asset.duration,
            ),
            edit_rate=EDIT_RATE,
        )
    assert error.value.code is AiVoiceoverErrorCode.NO_SPEECH


def test_an_unreadable_media_file_is_a_typed_refusal(take: Path) -> None:
    project = _project(take)
    asset = resolve_voiceover_asset(project, "asset-take")
    take.unlink()

    with pytest.raises(AiVoiceoverError) as error:
        build_speech_evidence(
            asset,
            transcript=_transcript_input(TRANSCRIPT, asset.duration),
            edit_rate=EDIT_RATE,
        )
    assert error.value.code is AiVoiceoverErrorCode.MEDIA_UNREADABLE


def test_alignment_reports_an_utterance_basis_when_no_pause_is_close() -> None:
    from movix.media._speech_evidence import SpeechEvidenceAnalysis

    analysis = SpeechEvidenceAnalysis(
        analyzed_range=TimeRange(Time.zero(), Time.seconds(4)),
        speech=(TimeRange(Time(1, 2), Time.seconds(3)),),
        pauses=(
            TimeRange(Time.zero(), Time(1, 2)),
            TimeRange(Time.seconds(3), Time.seconds(1)),
        ),
        hop=Time(1, 50),
        threshold_dbfs=-30.0,
        noise_floor_dbfs=-60.0,
    )

    time, basis = _align_boundary(
        Time.seconds("1.8"), analysis, EDIT_RATE, is_start=False
    )

    assert basis == "utterance"
    assert time == Time.seconds("1.8")


def test_a_cue_value_refuses_an_unknown_basis() -> None:
    with pytest.raises(TypeError):
        AiTranscriptCue(
            index=1,
            source_range=TimeRange(Time.zero(), Time.seconds(1)),
            text="line",
            start_basis="guess",
            end_basis="pause",
        )


def _scripted_evidence(
    pause_start: str,
    pause_end: str,
    *,
    duration: str = "2",
) -> "AiSpeechEvidence":
    """Evidence over one measured pause, for pure cut-point arithmetic.

    Decoding is not involved: the caller states where the pause is, which is
    exactly what the tolerance rule must be judged against.
    """

    from movix.app._ai_voiceover import (
        AiSpeechEvidence,
        AiTranscriptCue,
        AiVoiceoverAsset,
    )
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media._speech_evidence import (
        SpeechAnalysisRequest,
        SpeechEvidenceAnalysis,
    )

    start = Time.seconds(pause_start)
    end = Time.seconds(pause_end)
    total = Time.seconds(duration)
    analysis = SpeechEvidenceAnalysis(
        analyzed_range=TimeRange(Time.zero(), total),
        speech=(
            TimeRange.from_start_end(Time.zero(), start),
            TimeRange.from_start_end(end, total),
        ),
        pauses=(TimeRange.from_start_end(start, end),),
        hop=Time(1, 50),
        threshold_dbfs=-30.0,
        noise_floor_dbfs=-60.0,
    )
    asset = AiVoiceoverAsset(
        asset_id="asset-take",
        display_name="take",
        video_stream_id="stream-v",
        audio_stream_id="stream-a1",
        duration=total,
        analysis_request=SpeechAnalysisRequest(
            media_path=Path("tests/fixtures/media/av_multistream.mp4"),
            binding=ContainerStreamBinding(0, StreamKind.AUDIO, 1),
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=48_000,
            source_range=TimeRange(Time.zero(), total),
        ),
    )
    return AiSpeechEvidence(
        asset=asset,
        cues=(
            AiTranscriptCue(
                index=1,
                source_range=TimeRange.from_start_end(
                    Time.zero(), Time(1, 1)
                ),
                text="line",
                start_basis="media_edge",
                end_basis="pause",
            ),
        ),
        analysis=analysis,
        transcript=_srt_input_for_test(),
    )


def test_a_frame_aligned_move_beyond_the_tolerance_is_refused() -> None:
    """25 fps repro: 0.72 s claimed, 1.04 s would be written (0.32 s move).

    The pause starts between two frames at 1.02 s, so the nearest legal cut is
    the next frame, 1.04 s. The claimed boundary is 0.30 s from the *pause* but
    0.32 s from the instant that would actually be written, and the tolerance
    governs the written boundary.
    """

    evidence = _scripted_evidence("1.02", "1.5")
    requested = TimeRange.from_start_end(Time.zero(), Time(18, 25))

    with pytest.raises(AiVoiceoverError) as error:
        normalize_source_window(
            requested, evidence, EDIT_RATE, segment_index=0
        )

    assert error.value.code is AiVoiceoverErrorCode.CUT_NOT_ON_PAUSE
    details = error.value.details or ""
    assert "18/25" in details
    assert "nearest legal cut 26/25" in details
    assert "8/25 s away" in details


def test_a_move_inside_the_tolerance_is_accepted() -> None:
    """25 fps: 0.72 s claimed, 1.00 s written, i.e. 0.28 s of real movement."""

    evidence = _scripted_evidence("1.0", "1.5")
    requested = TimeRange.from_start_end(Time.zero(), Time(18, 25))

    applied, adjustments = normalize_source_window(
        requested, evidence, EDIT_RATE, segment_index=0
    )

    assert applied.end == Time(1, 1)
    # The written boundary is inside a measured pause window, which is what the
    # contract allows; the tolerance only decides whether it may move there.
    windows = cut_windows(evidence.analysis, EDIT_RATE)
    assert any(window.start <= applied.end <= window.end for window in windows)
    assert len(adjustments) == 1
    assert "18/25 -> 1 " in adjustments[0]


def test_a_move_equal_to_the_tolerance_is_accepted() -> None:
    """50 fps: 0.72 s claimed, 1.02 s written, i.e. exactly 0.30 s."""

    evidence = _scripted_evidence("1.02", "1.6")
    requested = TimeRange.from_start_end(Time.zero(), Time(36, 50))

    applied, adjustments = normalize_source_window(
        requested, evidence, FrameRate(50), segment_index=0
    )

    assert applied.end == Time(51, 50)
    assert applied.end - requested.end == CUT_SNAP_TOLERANCE
    windows = cut_windows(evidence.analysis, FrameRate(50))
    assert any(window.start <= applied.end <= window.end for window in windows)
    assert len(adjustments) == 1


def test_cue_alignment_also_measures_the_aligned_movement() -> None:
    """The same rule applies to the evidence's own cue boundaries."""

    evidence = _scripted_evidence("1.02", "1.5")

    time, basis = _align_boundary(
        Time(18, 25), evidence.analysis, EDIT_RATE, is_start=False
    )

    assert basis == "utterance"
    assert time == Time(18, 25)
