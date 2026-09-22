from __future__ import annotations

from fractions import Fraction

from movix.core import (
    FrameRate,
    ProgramCanvas,
    Time,
    TimeRange,
    TrackKind,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramInstantSemantics,
    ProgramTimeState,
    evaluate_full_program,
    evaluate_program_at,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    insert_linked_av,
    insert_video,
    make_correlation,
    make_project,
)


def _success(result: object) -> ProgramEvaluationSuccess:
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _program_output(result: ProgramEvaluationSuccess):
    """Project the Element-contribution output, ignoring container identity."""

    return tuple(
        (
            segment.content_kind,
            (
                None
                if segment.video is None
                else (
                    segment.video.source,
                    segment.video.source_range,
                    segment.video.conform,
                )
            ),
            tuple(
                (contribution.source, contribution.source_range)
                for contribution in segment.audio_contributions
            ),
            segment.timeline_range,
        )
        for segment in result.semantics.segments
    )


def test_audio_only_program_is_success_with_one_exact_audio_contribution() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="audio-stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="audio-stream",
        clip_id="audio-clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.seconds(3),
    )

    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    segment = result.semantics.segments[0]
    assert segment.content_kind is ProgramContentKind.AUDIO_ONLY
    assert segment.video is None
    assert len(segment.audio_contributions) == 1
    contribution = segment.audio_contributions[0]
    assert contribution.track_id == "a1"
    assert contribution.clip_id == "audio-clip"
    assert contribution.source_range == TimeRange(Time.seconds(3), Time.seconds(2))
    assert ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM in tuple(
        requirement.kind for requirement in result.capability_requirements
    )
    assert ProgramCapabilityKind.CANONICAL_SILENCE not in tuple(
        requirement.kind for requirement in result.capability_requirements
    )


def test_multiple_audio_tracks_preserve_timeline_order_and_require_one_mix() -> None:
    project = make_project()
    add_asset(project, asset_id="first", audio_id="first-stream")
    add_asset(project, asset_id="second", audio_id="second-stream")
    add_track(project, "a-first", TrackKind.MEDIA)
    add_track(project, "a-second", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a-first",
        asset_id="first",
        stream_id="first-stream",
        clip_id="first-clip",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    insert_audio(
        project,
        track_id="a-second",
        asset_id="second",
        stream_id="second-stream",
        clip_id="second-clip",
        at=Time.zero(),
        duration=Time.seconds(2),
    )

    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    segment = result.semantics.segments[0]
    assert tuple(value.track_id for value in segment.audio_contributions) == (
        "a-first",
        "a-second",
    )
    mix = tuple(
        requirement
        for requirement in result.capability_requirements
        if requirement.kind is ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX
    )
    assert len(mix) == 1
    assert mix[0].source is None


def test_audio_boundaries_partition_and_merge_each_contribution_independently() -> None:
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
        source_start=Time.seconds(2),
    )
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="right",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        source_start=Time.seconds(7),
    )

    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    assert tuple(segment.timeline_range for segment in result.semantics.segments) == (
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.seconds(1), Time.seconds(1)),
    )
    assert tuple(
        segment.audio_contributions[0].clip_id
        for segment in result.semantics.segments
    ) == ("left", "right")


def test_linked_and_independently_placed_audio_have_equal_program_semantics() -> None:
    linked = make_project()
    add_asset(linked, asset_id="camera", video_id="video", audio_id="audio")
    add_track(linked, "v1", TrackKind.MEDIA)
    add_track(linked, "a1", TrackKind.MEDIA)
    insert_linked_av(
        linked,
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
    )

    independent = make_project()
    add_asset(independent, asset_id="camera", video_id="video", audio_id="audio")
    add_track(independent, "v1", TrackKind.MEDIA)
    add_track(independent, "a1", TrackKind.MEDIA)
    insert_video(
        independent,
        track_id="v1",
        asset_id="camera",
        stream_id="video",
        clip_id="video-clip",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    insert_audio(
        independent,
        track_id="a1",
        asset_id="camera",
        stream_id="audio",
        clip_id="audio-clip",
        at=Time.zero(),
        duration=Time.seconds(2),
    )

    linked_result = _success(
        evaluate_full_program(linked, correlation=make_correlation(linked))
    )
    independent_result = _success(
        evaluate_full_program(
            independent,
            correlation=make_correlation(independent),
        )
    )
    # The composite single-card model puts both Elements on one Media Track, so
    # the two placements differ in Track/Clip/Element identity by design. Their
    # *program output* (per-segment video/audio source mapping) must still match.
    assert _program_output(linked_result) == _program_output(independent_result)
    assert linked_result.source_dependencies == independent_result.source_dependencies
    assert linked_result.capability_requirements == independent_result.capability_requirements


def test_audio_only_instant_is_content_and_zero_contribution_is_gap() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    correlation = make_correlation(project)

    gap = _success(evaluate_program_at(project, correlation=correlation, at=Time(1, 2)))
    content = _success(
        evaluate_program_at(project, correlation=correlation, at=Time(3, 2))
    )
    assert isinstance(gap.semantics, ProgramInstantSemantics)
    assert gap.semantics.state is ProgramTimeState.GAP
    assert gap.semantics.audio_contributions == ()
    assert isinstance(content.semantics, ProgramInstantSemantics)
    assert content.semantics.state is ProgramTimeState.CONTENT
    assert content.semantics.content_kind is ProgramContentKind.AUDIO_ONLY
    assert len(content.semantics.audio_contributions) == 1
