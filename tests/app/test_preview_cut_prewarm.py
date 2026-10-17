"""Cut-point prewarm resolution from the bounded Program execution window.

``_ProgramPreviewProjection.resolve_video_cut_prewarm`` turns the next video
contribution the window explicitly contains into the exact cut-point sample the
executor should prewarm.  These tests value-compare that target against the
canonical Program so the prewarm can never guess a neighbouring clip, fill a
gap or reuse the previous contribution's frame.
"""

from __future__ import annotations

from movix.app._program_preview import _ProgramPreviewProjection
from movix.core import Time, TimeRange, TrackKind
from movix.program import (
    ProgramEvaluationSuccess,
    compile_program_execution_window,
    evaluate_full_program,
)
from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    local_target,
    make_correlation,
    make_project,
    video_binding,
)

_BINDING = video_binding(0, 0)


def _program(project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(project, correlation=make_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _projection(project, *, source_revisions=None, window_range=None):
    program = _program(project)
    window = compile_program_execution_window(
        program,
        window_range=window_range,
        source_revisions=source_revisions,
    )
    return _ProgramPreviewProjection(program, window)


def _two_source_project(*, second_at: Time = Time.seconds(1)):
    project = make_project()
    add_asset(project, asset_id="a", video_id="v-a", video_binding=_BINDING)
    add_asset(project, asset_id="b", video_id="v-b", video_binding=_BINDING)
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="b",
        stream_id="v-b",
        clip_id="clip-b",
        at=second_at,
        duration=Time.seconds(1),
    )
    return project


def _same_file_project(*, second_revision_clip: str = "clip-a2"):
    project = make_project()
    shared = local_target("/program/media/shared.mov")
    add_asset(
        project,
        asset_id="a",
        video_id="v-a",
        semantic_media_target=shared,
        video_binding=_BINDING,
    )
    add_asset(
        project,
        asset_id="a2",
        video_id="v-a",
        semantic_media_target=shared,
        video_binding=_BINDING,
    )
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="a2",
        stream_id="v-a",
        clip_id=second_revision_clip,
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    return project


def test_cut_prewarm_is_none_across_a_gap() -> None:
    # V1 -> gap -> V2 is not a direct hard cut; the decoder must not prewarm
    # across the gap or fill it with either side's frame.
    projection = _projection(
        _two_source_project(second_at=Time.seconds(2)),
        source_revisions={"a": 1, "b": 2},
    )
    current = projection.resolve_video_request(Time.zero(), generation=1)
    assert current is not None and current.clip_id == "clip-a"
    assert projection.resolve_video_cut_prewarm(current, generation=1) is None


def test_cut_prewarm_is_none_across_a_same_source_gap() -> None:
    project = make_project()
    add_asset(project, asset_id="a", video_id="v-a", video_binding=_BINDING)
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-b",
        at=Time.seconds(2),
        duration=Time.seconds(1),
    )
    projection = _projection(project, source_revisions={"a": 1})
    current = projection.resolve_video_request(Time.zero(), generation=1)
    assert current is not None and current.clip_id == "clip-a"
    assert projection.resolve_video_cut_prewarm(current, generation=1) is None


def test_cut_prewarm_includes_a_continuing_overlay() -> None:
    project = _two_source_project()
    add_track(project, "v2", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v2",
        asset_id="b",
        stream_id="v-b",
        clip_id="clip-overlay",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    projection = _projection(project, source_revisions={"a": 1, "b": 2})
    current = projection.resolve_video_request(Time.zero(), generation=3)
    assert current is not None
    assert {layer.clip_id for layer in current.layers} == {
        "clip-a",
        "clip-overlay",
    }

    prewarm = projection.resolve_video_cut_prewarm(current, generation=3)

    assert prewarm is not None
    assert prewarm.timeline_time == Time.seconds(1)
    assert {layer.clip_id for layer in prewarm.layers} == {
        "clip-b",
        "clip-overlay",
    }


def test_cut_prewarm_targets_the_next_contribution_cut_point() -> None:
    projection = _projection(_two_source_project(), source_revisions={"a": 1, "b": 2})
    current = projection.resolve_video_request(Time.zero(), generation=7)
    assert current is not None and current.clip_id == "clip-a"

    prewarm = projection.resolve_video_cut_prewarm(current, generation=7)

    assert prewarm is not None
    assert prewarm.clip_id == "clip-b"
    assert prewarm.top_layer.asset_id == "b"
    assert prewarm.top_layer.source_revision == 2
    # The prewarm is the exact cut point: the first frame of clip-b.
    assert prewarm.timeline_time == Time.seconds(1)
    assert prewarm.generation == 7
    assert prewarm.top_layer.window_sample is not None
    assert prewarm.top_layer.window_sample.video.clip_id == "clip-b"
    assert prewarm.top_layer.window_sample.program_time == Time.seconds(1)


def test_cut_prewarm_targets_a_same_file_cut_on_the_next_frame() -> None:
    # A contiguous cut to a different contribution of the same file still needs
    # its own prewarm: the same-source lookahead is keyed on the contribution
    # (clip) identity and therefore does not cover the neighbouring clip.
    projection = _projection(
        _same_file_contiguous_project(),
        source_revisions={"a": 1},
    )
    frame = projection.edit_rate.frame_duration
    current = projection.resolve_video_request(Time.seconds(1) - frame, generation=1)
    assert current is not None and current.clip_id == "clip-a"

    prewarm = projection.resolve_video_cut_prewarm(current, generation=1)

    assert prewarm is not None
    assert prewarm.clip_id == "clip-b"
    assert prewarm.timeline_time == Time.seconds(1)


def _same_file_contiguous_project():
    project = make_project()
    add_asset(project, asset_id="a", video_id="v-a", video_binding=_BINDING)
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-b",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    return project


def test_cut_prewarm_is_none_at_eos() -> None:
    projection = _projection(_two_source_project(), source_revisions={"a": 1, "b": 2})
    current = projection.resolve_video_request(Time.seconds(1), generation=1)
    assert current is not None and current.clip_id == "clip-b"
    assert projection.resolve_video_cut_prewarm(current, generation=1) is None


def test_cut_prewarm_is_none_when_the_window_does_not_reach_the_next_contribution() -> None:
    projection = _projection(
        _two_source_project(),
        source_revisions={"a": 1, "b": 2},
        window_range=TimeRange(Time.zero(), Time(1, 2)),
    )
    current = projection.resolve_video_request(Time.zero(), generation=1)
    assert current is not None and current.clip_id == "clip-a"
    assert projection.resolve_video_cut_prewarm(current, generation=1) is None


def test_cut_prewarm_requires_the_next_media_revision() -> None:
    # Only the current asset has a revision; the next contribution must not be
    # guessed.
    projection = _projection(_two_source_project(), source_revisions={"a": 1})
    current = projection.resolve_video_request(Time.zero(), generation=1)
    assert current is not None and current.clip_id == "clip-a"
    assert projection.resolve_video_cut_prewarm(current, generation=1) is None


def test_cut_prewarm_distinguishes_a_different_media_revision_of_the_same_file() -> None:
    projection = _projection(_same_file_project(), source_revisions={"a": 1, "a2": 2})
    current = projection.resolve_video_request(Time.zero(), generation=1)
    assert current is not None and current.clip_id == "clip-a"

    prewarm = projection.resolve_video_cut_prewarm(current, generation=1)

    assert prewarm is not None
    assert prewarm.clip_id == "clip-a2"
    assert prewarm.top_layer.source_revision == 2
    assert prewarm.top_layer.media_target == current.top_layer.media_target


def test_cut_prewarm_prewarms_a_different_contribution_of_the_same_file() -> None:
    # Same file and revision but a distinct Program contribution: the target is
    # the next contribution, whose exact identity differs from the current one.
    projection = _projection(_same_file_project(), source_revisions={"a": 1, "a2": 1})
    current = projection.resolve_video_request(Time.zero(), generation=1)
    assert current is not None and current.clip_id == "clip-a"

    prewarm = projection.resolve_video_cut_prewarm(current, generation=1)

    assert prewarm is not None
    assert prewarm.clip_id == "clip-a2"
    assert prewarm.top_layer.source_revision == 1
    assert prewarm.top_layer.window_sample is not None
    assert prewarm.top_layer.window_sample.video.clip_id == "clip-a2"
