"""Program semantics for the four Clip blend modes.

Owner: ``movix.program``. Each ordered video layer carries its own Clip-owned
blend token; the Program never coerces it to Normal and the execution window /
capability requirements expose the same values to Preview and Export.
"""

from __future__ import annotations

from movix.core import (
    ClipBlendMode,
    ClipCompositing,
    Time,
    TrackKind,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationSuccess,
    evaluate_full_program,
    evaluate_program_at,
)
from movix.program.execution_window import compile_program_execution_window
from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    make_correlation,
    make_project,
)


def _project(
    *,
    top_mode: ClipBlendMode = ClipBlendMode.MULTIPLY,
    top_at: Time = Time.zero(),
    top_duration: Time = Time.seconds(2),
    bottom_duration: Time = Time.seconds(2),
):
    project = make_project()
    add_asset(project, asset_id="asset-v", video_id="stream-v")
    add_track(project, "track-v1", TrackKind.MEDIA)
    add_track(project, "track-v2", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="track-v1",
        asset_id="asset-v",
        stream_id="stream-v",
        clip_id="clip-bottom",
        at=Time.zero(),
        duration=bottom_duration,
    )
    insert_video(
        project,
        track_id="track-v2",
        asset_id="asset-v",
        stream_id="stream-v",
        clip_id="clip-top",
        at=top_at,
        duration=top_duration,
        compositing=ClipCompositing(blend_mode=top_mode),
    )
    return project


def _full(project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project, correlation=make_correlation(project)
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_ordered_layers_carry_their_own_blend_mode() -> None:
    project = _project(top_mode=ClipBlendMode.OVERLAY)
    program = _full(project)
    segment = program.semantics.segments[0]
    assert [layer.clip_id for layer in segment.video_layers] == [
        "clip-bottom",
        "clip-top",
    ]
    assert segment.video_layers[0].blend_mode is ClipBlendMode.NORMAL
    assert segment.video_layers[1].blend_mode is ClipBlendMode.OVERLAY


def test_instant_evaluation_keeps_the_same_blend_modes() -> None:
    project = _project(top_mode=ClipBlendMode.SCREEN)
    instant = evaluate_program_at(
        project,
        correlation=make_correlation(project),
        at=Time.seconds(1),
    )
    assert [layer.blend_mode for layer in instant.semantics.video_layers] == [
        ClipBlendMode.NORMAL,
        ClipBlendMode.SCREEN,
    ]


def test_execution_window_carries_blend_mode() -> None:
    program = _full(_project(top_mode=ClipBlendMode.MULTIPLY))
    window = compile_program_execution_window(program)
    assert [video.blend_mode for video in window.video] == [
        ClipBlendMode.NORMAL,
        ClipBlendMode.MULTIPLY,
    ]
    samples = window.video_samples_at(Time.seconds(1))
    assert [sample.video.blend_mode for sample in samples] == [
        ClipBlendMode.NORMAL,
        ClipBlendMode.MULTIPLY,
    ]


def test_segment_boundaries_follow_overlapping_layer_windows() -> None:
    project = _project(
        top_mode=ClipBlendMode.MULTIPLY,
        top_at=Time.seconds(1),
        top_duration=Time.seconds(2),
        bottom_duration=Time.seconds(4),
    )
    program = _full(project)
    segments = program.semantics.segments
    assert [segment.timeline_range.start for segment in segments] == [
        Time.zero(),
        Time.seconds(1),
        Time.seconds(3),
    ]
    assert [len(segment.video_layers) for segment in segments] == [1, 2, 1]
    assert segments[1].video_layers[1].blend_mode is ClipBlendMode.MULTIPLY


def test_non_normal_layer_requires_layer_composite_capability() -> None:
    single = make_project()
    add_asset(single, asset_id="asset-v", video_id="stream-v")
    add_track(single, "track-v1", TrackKind.MEDIA)
    insert_video(
        single,
        track_id="track-v1",
        asset_id="asset-v",
        stream_id="stream-v",
        clip_id="clip-only",
        at=Time.zero(),
        duration=Time.seconds(2),
        compositing=ClipCompositing(blend_mode=ClipBlendMode.SCREEN),
    )
    kinds = {requirement.kind for requirement in _full(single).capability_requirements}
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in kinds

    normal = make_project()
    add_asset(normal, asset_id="asset-v", video_id="stream-v")
    add_track(normal, "track-v1", TrackKind.MEDIA)
    insert_video(
        normal,
        track_id="track-v1",
        asset_id="asset-v",
        stream_id="stream-v",
        clip_id="clip-only",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    kinds = {requirement.kind for requirement in _full(normal).capability_requirements}
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE not in kinds


def test_nearby_normal_layers_do_not_hide_a_non_normal_token() -> None:
    project = _project(top_mode=ClipBlendMode.OVERLAY)
    program = _full(project)
    window = compile_program_execution_window(program)
    assert window.video_samples_at(Time.zero())[1].video.blend_mode is (
        ClipBlendMode.OVERLAY
    )
