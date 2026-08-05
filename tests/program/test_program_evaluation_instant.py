from __future__ import annotations

from fractions import Fraction

from movix.core import FrameRate, Time, TrackKind
from movix.program import (
    ProgramAudioKind,
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramInstantAudio,
    ProgramInstantSemantics,
    ProgramInstantSilence,
    ProgramSilenceReason,
    ProgramTimeState,
    evaluate_program_at,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_linked_av,
    insert_video,
    make_correlation,
    make_project,
)


def _instant(result: object) -> ProgramInstantSemantics:
    assert isinstance(result, ProgramEvaluationSuccess)
    assert isinstance(result.semantics, ProgramInstantSemantics)
    return result.semantics


def test_public_instant_evaluator_constructs_complete_time_state_matrix() -> None:
    empty = make_project()
    empty_correlation = make_correlation(empty)
    empty_at_zero = _instant(
        evaluate_program_at(
            empty,
            correlation=empty_correlation,
            at=Time.zero(),
        )
    )
    empty_after = _instant(
        evaluate_program_at(
            empty,
            correlation=empty_correlation,
            at=Time.seconds(1),
        )
    )
    assert empty_at_zero.state is ProgramTimeState.EMPTY
    assert empty_after.state is ProgramTimeState.AFTER_EOS

    project = make_project()
    add_asset(project, asset_id="video-only", video_id="video-only-stream")
    add_track(project, "v1", TrackKind.VIDEO)
    insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        stream_id="video-only-stream",
        clip_id="video-1",
        at=Time.seconds(1),
        duration=Time.seconds(2),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        stream_id="video-only-stream",
        clip_id="video-2",
        at=Time.seconds(4),
        duration=Time.seconds(1),
        source_start=Time.seconds(4),
    )
    correlation = make_correlation(project)

    values = tuple(
        _instant(
            evaluate_program_at(project, correlation=correlation, at=at)
        )
        for at in (
            Time.zero(),
            Time.seconds(1),
            Time.seconds(3),
            Time.seconds(5),
            Time.seconds(6),
        )
    )
    assert tuple(value.state for value in values) == (
        ProgramTimeState.GAP,
        ProgramTimeState.CONTENT,
        ProgramTimeState.GAP,
        ProgramTimeState.EOS,
        ProgramTimeState.AFTER_EOS,
    )
    assert values[0].content_kind is ProgramContentKind.GAP
    assert isinstance(values[0].audio, ProgramInstantSilence)
    assert values[0].audio.reason is ProgramSilenceReason.PROGRAM_GAP
    assert values[1].content_kind is ProgramContentKind.VIDEO_ONLY
    assert isinstance(values[1].audio, ProgramInstantSilence)
    assert values[1].audio.reason is ProgramSilenceReason.VIDEO_ONLY_ASSET
    for value in values[3:]:
        assert value.content_kind is None
        assert value.video is None
        assert value.audio is None


def test_instant_video_uses_absolute_frame_phase_but_audio_uses_exact_at() -> None:
    project = make_project(edit_rate=FrameRate(24, 1))
    add_asset(
        project,
        asset_id="camera",
        video_id="video",
        audio_id="audio",
        video_rate=FrameRate(24, 1),
        video_offset=Time.seconds(Fraction(1, 2)),
        audio_offset=Time.seconds(Fraction(1, 4)),
    )
    add_track(project, "v1", TrackKind.VIDEO)
    add_track(project, "a1", TrackKind.AUDIO)
    insert_linked_av(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="camera",
        video_stream_id="video",
        audio_stream_id="audio",
        video_clip_id="video-clip",
        audio_clip_id="audio-clip",
        link_id="link-1",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.seconds(1),
    )
    at = Time.seconds(Fraction(13, 24) + Fraction(1, 100))
    result = evaluate_program_at(
        project,
        correlation=make_correlation(project),
        at=at,
    )
    semantics = _instant(result)

    assert semantics.state is ProgramTimeState.CONTENT
    assert semantics.content_kind is ProgramContentKind.VIDEO_AUDIO
    assert semantics.video is not None
    assert semantics.video.frame_time == Time.frames(13, FrameRate(24, 1))
    assert semantics.video.source_time == Time.seconds(
        Fraction(1, 2) + Fraction(13, 24)
    )
    assert semantics.video.sample_time == semantics.video.source_time
    assert semantics.video.source_frame == 25
    assert isinstance(semantics.audio, ProgramInstantAudio)
    assert semantics.audio.kind is ProgramAudioKind.LINKED_ORIGINAL
    assert semantics.audio.program_time == at
    assert semantics.audio.source_time == Time.seconds(Fraction(3, 4)) + at


def test_instant_unlinked_asset_with_audio_never_guesses_audio_stream() -> None:
    project = make_project()
    add_asset(
        project,
        asset_id="camera",
        video_id="video",
        audio_id="audio-unlinked",
    )
    add_track(project, "v1", TrackKind.VIDEO)
    insert_video(
        project,
        track_id="v1",
        asset_id="camera",
        stream_id="video",
        clip_id="video-clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )

    result = evaluate_program_at(
        project,
        correlation=make_correlation(project),
        at=Time.seconds(Fraction(1, 2)),
    )
    semantics = _instant(result)

    assert semantics.content_kind is ProgramContentKind.VIDEO_ONLY
    assert isinstance(semantics.audio, ProgramInstantSilence)
    assert (
        semantics.audio.reason
        is ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED
    )
    assert tuple(
        dependency.source.stream_id for dependency in result.source_dependencies
    ) == ("video",)
