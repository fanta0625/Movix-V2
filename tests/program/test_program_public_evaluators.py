from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from movix.core import Time, TimeRange, TrackKind, create_project_semantic_snapshot
from movix.program import (
    ProgramAudioSilence,
    ProgramAudioSpan,
    ProgramEvaluationInvalid,
    ProgramEvaluationSuccess,
    ProgramInstantAudio,
    ProgramInstantSilence,
    ProgramInvalidCode,
    ProgramRangeRequest,
    ProgramRangeSemantics,
    ProgramTimeState,
    evaluate_full_program,
    evaluate_program_at,
    evaluate_program_range,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_linked_av,
    insert_video,
    make_correlation,
    make_project,
)


def test_three_public_evaluators_share_selection_and_range_intersection() -> None:
    project = make_project()
    add_asset(project, asset_id="left", video_id="left-video")
    add_asset(project, asset_id="right", video_id="right-video")
    add_track(project, "v1", TrackKind.VIDEO)
    insert_video(
        project,
        track_id="v1",
        asset_id="left",
        stream_id="left-video",
        clip_id="left-clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="right",
        stream_id="right-video",
        clip_id="right-clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        source_start=Time.seconds(4),
    )
    correlation = make_correlation(project)
    before = create_project_semantic_snapshot(project)

    full = evaluate_full_program(project, correlation=correlation)
    instant = evaluate_program_at(
        project,
        correlation=correlation,
        at=Time.seconds(1),
    )
    request = ProgramRangeRequest(
        start=Time.seconds(Fraction(1, 2)),
        duration=Time.seconds(1),
    )
    ranged = evaluate_program_range(
        project,
        correlation=correlation,
        request=request,
    )

    assert isinstance(full, ProgramEvaluationSuccess)
    assert isinstance(instant, ProgramEvaluationSuccess)
    assert isinstance(ranged, ProgramEvaluationSuccess)
    assert isinstance(ranged.semantics, ProgramRangeSemantics)
    assert tuple(segment.video.clip_id for segment in full.semantics.segments) == (
        "left-clip",
        "right-clip",
    )
    assert instant.semantics.state is ProgramTimeState.CONTENT
    assert instant.semantics.video.clip_id == "right-clip"
    assert tuple(
        segment.video.clip_id for segment in ranged.semantics.segments
    ) == ("left-clip", "right-clip")
    assert ranged.semantics.segments[0].timeline_range == TimeRange(
        Time.seconds(Fraction(1, 2)),
        Time.seconds(Fraction(1, 2)),
    )
    assert ranged.semantics.segments[1].video.source_range.start == Time.seconds(4)
    assert create_project_semantic_snapshot(project) == before


def test_public_evaluators_preserve_fixed_failure_priority_and_no_partial_result() -> None:
    project = make_project()
    add_asset(project, asset_id="video", video_id="video-stream")
    add_track(project, "v1", TrackKind.VIDEO)
    insert_video(
        project,
        track_id="v1",
        asset_id="video",
        stream_id="video-stream",
        clip_id="video-clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    exact = make_correlation(project)
    mismatch = replace(exact, project_id="wrong-project")

    identity_result = evaluate_full_program(project, correlation=mismatch)
    query_result = evaluate_program_range(
        project,
        correlation=exact,
        request=ProgramRangeRequest(Time.zero(), Time.seconds(2)),
    )
    invalid_type = evaluate_full_program(object(), correlation=exact)  # type: ignore[arg-type]

    assert isinstance(identity_result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in identity_result.issues) == (
        ProgramInvalidCode.PROJECT_ID_MISMATCH,
    )
    assert isinstance(query_result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in query_result.issues) == (
        ProgramInvalidCode.RANGE_CROSSES_EOS,
    )
    assert isinstance(invalid_type, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in invalid_type.issues) == (
        ProgramInvalidCode.INVALID_PROJECT_TYPE,
    )
    for result in (identity_result, query_result, invalid_type):
        assert result.semantics is None
        assert result.source_dependencies == ()
        assert result.capability_requirements == ()


def test_public_evaluator_rejects_snapshot_mismatch_before_semantic_selection() -> None:
    project = make_project()
    other = make_project()
    other._id = "other-project"
    mismatch = replace(
        make_correlation(project),
        project_snapshot=create_project_semantic_snapshot(other),
    )

    result = evaluate_program_at(
        project,
        correlation=mismatch,
        at=Time.zero(),
    )

    assert isinstance(result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
    )


def test_full_range_and_instant_overlap_are_value_consistent() -> None:
    project = make_project()
    add_asset(project, asset_id="linked", video_id="linked-v", audio_id="linked-a")
    add_asset(project, asset_id="solo", video_id="solo-v")
    add_track(project, "v1", TrackKind.VIDEO)
    add_track(project, "a1", TrackKind.AUDIO)
    insert_linked_av(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="linked",
        video_stream_id="linked-v",
        audio_stream_id="linked-a",
        video_clip_id="linked-video-clip",
        audio_clip_id="linked-audio-clip",
        link_id="link-1",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="solo",
        stream_id="solo-v",
        clip_id="solo-clip",
        at=Time.seconds(2),
        duration=Time.seconds(1),
        source_start=Time.seconds(4),
    )
    correlation = make_correlation(project)
    full = evaluate_full_program(project, correlation=correlation)
    ranged = evaluate_program_range(
        project,
        correlation=correlation,
        request=ProgramRangeRequest(
            Time.seconds(Fraction(1, 2)),
            Time.seconds(2),
        ),
    )
    assert isinstance(full, ProgramEvaluationSuccess)
    assert isinstance(ranged, ProgramEvaluationSuccess)

    for at in (
        Time.seconds(Fraction(1, 2)),
        Time.seconds(Fraction(3, 2)),
        Time.seconds(2),
    ):
        instant = evaluate_program_at(
            project,
            correlation=correlation,
            at=at,
        )
        assert isinstance(instant, ProgramEvaluationSuccess)
        full_segment = next(
            segment
            for segment in full.semantics.segments
            if segment.timeline_range.contains(at)
        )
        range_segment = next(
            segment
            for segment in ranged.semantics.segments
            if segment.timeline_range.contains(at)
        )
        assert instant.semantics.content_kind is full_segment.content_kind
        assert range_segment.content_kind is full_segment.content_kind

        if full_segment.video is None:
            assert instant.semantics.video is None
            assert range_segment.video is None
        else:
            instant_video = instant.semantics.video
            range_video = range_segment.video
            assert instant_video is not None
            assert range_video is not None
            assert (
                instant_video.track_id,
                instant_video.clip_id,
                instant_video.source,
                instant_video.conform,
            ) == (
                full_segment.video.track_id,
                full_segment.video.clip_id,
                full_segment.video.source,
                full_segment.video.conform,
            )
            assert (
                range_video.track_id,
                range_video.clip_id,
                range_video.source,
                range_video.conform,
            ) == (
                full_segment.video.track_id,
                full_segment.video.clip_id,
                full_segment.video.source,
                full_segment.video.conform,
            )
            expected_source_time = (
                range_video.source_range.start
                + (instant_video.frame_time - range_video.timeline_range.start)
            )
            assert instant_video.source_time == expected_source_time

        if isinstance(full_segment.audio, ProgramAudioSpan):
            assert isinstance(range_segment.audio, ProgramAudioSpan)
            assert isinstance(instant.semantics.audio, ProgramInstantAudio)
            assert (
                instant.semantics.audio.link_id,
                instant.semantics.audio.clip_id,
                instant.semantics.audio.source,
            ) == (
                full_segment.audio.link_id,
                full_segment.audio.clip_id,
                full_segment.audio.source,
            )
            assert instant.semantics.audio.source_time == (
                range_segment.audio.source_range.start
                + (at - range_segment.audio.timeline_range.start)
            )
        else:
            assert isinstance(full_segment.audio, ProgramAudioSilence)
            assert isinstance(range_segment.audio, ProgramAudioSilence)
            assert isinstance(instant.semantics.audio, ProgramInstantSilence)
            assert instant.semantics.audio.reason is full_segment.audio.reason
            assert range_segment.audio.reason is full_segment.audio.reason
