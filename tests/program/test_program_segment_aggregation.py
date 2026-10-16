from __future__ import annotations

from movix.core import Time, TimeRange, TrackKind
from movix.program import (
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramRangeRequest,
    evaluate_full_program,
    evaluate_program_range,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    insert_video,
    make_correlation,
    make_project,
)


def _success(result: object) -> ProgramEvaluationSuccess:
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_full_segments_partition_gap_video_and_audio_content() -> None:
    project = make_project()
    add_asset(project, asset_id="video", video_id="video-stream")
    add_asset(project, asset_id="audio", audio_id="audio-stream")
    add_track(project, "v1", TrackKind.MEDIA)
    add_track(project, "a1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="video",
        stream_id="video-stream",
        clip_id="video-clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="audio-stream",
        clip_id="audio-clip",
        at=Time.seconds(3),
        duration=Time.seconds(1),
    )

    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    segments = result.semantics.segments
    assert tuple(segment.content_kind for segment in segments) == (
        ProgramContentKind.GAP,
        ProgramContentKind.VIDEO_ONLY,
        ProgramContentKind.GAP,
        ProgramContentKind.AUDIO_ONLY,
    )
    cursor = Time.zero()
    for segment in segments:
        assert segment.timeline_range.start == cursor
        cursor = segment.timeline_range.end
    assert cursor == result.semantics.header.eos
    assert segments[0].audio_contributions == ()
    assert segments[3].video_layers == ()
    assert len(segments[3].audio_contributions) == 1


def test_range_segments_include_audio_boundaries_and_exact_source_mapping() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="left",
        at=Time.zero(),
        duration=Time.seconds(1),
        source_start=Time.seconds(4),
    )
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="right",
        at=Time.seconds(1),
        duration=Time.seconds(2),
        source_start=Time.seconds(9),
    )
    request = ProgramRangeRequest(Time(1, 2), Time.seconds(2))
    result = _success(
        evaluate_program_range(
            project,
            correlation=make_correlation(project),
            request=request,
        )
    )
    assert tuple(segment.timeline_range for segment in result.semantics.segments) == (
        TimeRange(Time(1, 2), Time(1, 2)),
        TimeRange(Time(1, 1), Time(3, 2)),
    )
    assert result.semantics.segments[0].audio_contributions[0].source_range == (
        TimeRange(Time(9, 2), Time(1, 2))
    )
    assert result.semantics.segments[1].audio_contributions[0].source_range == (
        TimeRange(Time.seconds(9), Time(3, 2))
    )
