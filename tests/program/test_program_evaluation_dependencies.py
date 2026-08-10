from __future__ import annotations

from movix.core import (
    ConformPolicy,
    FrameRate,
    OpaqueLegacyMediaTarget,
    StreamKind,
    Time,
    TrackKind,
    VideoDisplayTransform,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationStatus,
    ProgramEvaluationSuccess,
    ProgramResourceFact,
    ProgramSilenceReason,
    evaluate_full_program,
    evaluate_program_at,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    audio_binding,
    insert_linked_av,
    insert_video,
    make_correlation,
    make_project,
    local_target,
    video_binding,
)


def test_dependencies_only_include_scope_selected_sources_and_exact_facts() -> None:
    project = make_project()
    add_asset(
        project,
        asset_id="lower",
        semantic_media_target=local_target("/program/exact/lower.mov"),
        video_id="lower-video",
        audio_id="lower-audio",
        video_binding=video_binding(2, 20),
        audio_binding=audio_binding(3, 30),
    )
    transform = VideoDisplayTransform(
        rotation_degrees_cw=270,
        mirrored_horizontally=True,
    )
    add_asset(
        project,
        asset_id="upper",
        semantic_media_target=local_target("/program/CaseSensitive/UPPER.mov"),
        video_id="upper-video",
        audio_id="upper-unlinked-audio",
        video_rate=FrameRate(30_000, 1_001),
        video_offset=Time.seconds(2),
        transform=transform,
        video_binding=None,
    )
    add_track(project, "v-lower", TrackKind.VIDEO)
    add_track(project, "a-lower", TrackKind.AUDIO)
    add_track(project, "v-upper", TrackKind.VIDEO)
    insert_linked_av(
        project,
        video_track_id="v-lower",
        audio_track_id="a-lower",
        asset_id="lower",
        video_stream_id="lower-video",
        audio_stream_id="lower-audio",
        video_clip_id="lower-video-clip",
        audio_clip_id="lower-audio-clip",
        link_id="lower-link",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    insert_video(
        project,
        track_id="v-upper",
        asset_id="upper",
        stream_id="upper-video",
        clip_id="upper-video-clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        conform=ConformPolicy.NEAREST_FRAME,
    )

    result = evaluate_full_program(
        project,
        correlation=make_correlation(project),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    assert len(result.source_dependencies) == 1
    dependency = result.source_dependencies[0]
    assert dependency.source.asset_id == "upper"
    assert dependency.source.stream_id == "upper-video"
    assert dependency.source.kind is StreamKind.VIDEO
    assert dependency.semantic_media_target is project.get_asset(
        "upper"
    ).semantic_media_target
    assert dependency.binding is None
    assert dependency.presentation_offset == Time.seconds(2)
    assert dependency.frame_rate == FrameRate(30_000, 1_001)
    assert dependency.display_transform == transform
    assert dependency.required_facts == (
        ProgramResourceFact.MEDIA_BYTES,
        ProgramResourceFact.EXACT_STREAM_BINDING,
        ProgramResourceFact.STABLE_MEDIA_REVISION,
        ProgramResourceFact.VIDEO_PRESENTATION_TIMING,
        ProgramResourceFact.VIDEO_CODED_RASTER,
        ProgramResourceFact.VIDEO_PIXEL_ASPECT_RATIO,
    )
    assert all(
        dependency.source.asset_id != "lower"
        for dependency in result.source_dependencies
    )


def test_opaque_target_is_a_successful_exact_program_dependency() -> None:
    project = make_project()
    target = OpaqueLegacyMediaTarget("legacy://camera/clip.mov")
    add_asset(
        project,
        asset_id="opaque",
        semantic_media_target=target,
        video_id="opaque-video",
    )
    add_track(project, "v1", TrackKind.VIDEO)
    insert_video(
        project,
        track_id="v1",
        asset_id="opaque",
        stream_id="opaque-video",
        clip_id="opaque-clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )

    result = evaluate_full_program(
        project,
        correlation=make_correlation(project),
    )

    assert isinstance(result, ProgramEvaluationSuccess)
    assert result.status is ProgramEvaluationStatus.SUCCESS
    assert result.source_dependencies[0].semantic_media_target is target


def test_full_program_emits_all_nine_requirement_kinds_in_contract_order() -> None:
    project = make_project()
    add_asset(
        project,
        asset_id="linked",
        video_id="linked-video",
        audio_id="linked-audio",
    )
    add_asset(
        project,
        asset_id="video-only",
        video_id="solo-video",
    )
    add_track(project, "v1", TrackKind.VIDEO)
    add_track(project, "a1", TrackKind.AUDIO)
    insert_linked_av(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="linked",
        video_stream_id="linked-video",
        audio_stream_id="linked-audio",
        video_clip_id="linked-v",
        audio_clip_id="linked-a",
        link_id="link-1",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        stream_id="solo-video",
        clip_id="solo-v",
        at=Time.seconds(2),
        duration=Time.seconds(1),
    )

    result = evaluate_full_program(
        project,
        correlation=make_correlation(project),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    kinds = tuple(requirement.kind for requirement in result.capability_requirements)
    assert tuple(dict.fromkeys(kinds)) == tuple(ProgramCapabilityKind)
    assert kinds == tuple(
        sorted(
            kinds,
            key=lambda kind: tuple(ProgramCapabilityKind).index(kind),
        )
    )
    assert result.semantics.segments[1].audio.reason is ProgramSilenceReason.PROGRAM_GAP


def test_time_requirement_scope_never_declares_future_hard_cut() -> None:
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
    )
    correlation = make_correlation(project)

    full = evaluate_full_program(project, correlation=correlation)
    instant = evaluate_program_at(
        project,
        correlation=correlation,
        at=Time.zero(),
    )
    assert isinstance(full, ProgramEvaluationSuccess)
    assert isinstance(instant, ProgramEvaluationSuccess)
    assert ProgramCapabilityKind.VIDEO_HARD_CUT in tuple(
        requirement.kind for requirement in full.capability_requirements
    )
    assert ProgramCapabilityKind.VIDEO_HARD_CUT not in tuple(
        requirement.kind for requirement in instant.capability_requirements
    )
