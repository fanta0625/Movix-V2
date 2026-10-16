"""Contract tests for the immutable bounded Program execution window.

The window is compiled by ``movix.program`` from one canonical
``ProgramEvaluationSuccess`` and consumed by Preview/Export executors.  These
tests value-compare the window against the canonical Program segments so the
window never becomes a second Program interpretation.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ConformPolicy,
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramExecutionWindow,
    compile_program_execution_window,
    evaluate_full_program,
    evaluate_program_at,
)
from movix.core import FrameRate

from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    insert_video,
    make_correlation,
    make_project,
    video_binding,
)


def _program(project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(project, correlation=make_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _video_audio_program() -> ProgramEvaluationSuccess:
    project = make_project()
    add_asset(project, asset_id="av", video_id="v", audio_id="a")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="av",
        stream_id="v",
        clip_id="clip-v",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.seconds(1),
    )
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="av",
        stream_id="a",
        clip_id="clip-a1",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    add_track(project, "a2", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a2",
        asset_id="av",
        stream_id="a",
        clip_id="clip-a2",
        at=Time(1, 2),
        duration=Time.seconds(1),
    )
    return _program(project)


def _revisions(program: ProgramEvaluationSuccess, value: int = 3) -> dict[str, int]:
    return {
        dependency.source.asset_id: value
        for dependency in program.source_dependencies
    }


def test_full_window_matches_canonical_video_and_audio_contributions() -> None:
    program = _video_audio_program()
    window = compile_program_execution_window(
        program,
        source_revisions=_revisions(program),
    )
    assert isinstance(window, ProgramExecutionWindow)
    assert window.range == TimeRange(Time.zero(), Time.seconds(2))

    dependencies = {
        dependency.source: dependency
        for dependency in program.source_dependencies
    }
    canonical_video = [
        layer
        for segment in program.semantics.segments
        for layer in segment.video_layers
    ]
    assert len(window.video) == len(canonical_video)
    for compiled, span in zip(window.video, canonical_video):
        assert compiled.track_id == span.track_id
        assert compiled.clip_id == span.clip_id
        assert compiled.element_id == span.element_id
        assert compiled.source == span.source
        assert compiled.timeline_range == span.timeline_range
        assert compiled.source_range == span.source_range
        assert compiled.conform is span.conform
        assert compiled.transform == span.transform
        assert compiled.opacity == span.opacity
        assert compiled.blend_mode == span.blend_mode
        assert compiled.binding == dependencies[span.source].binding
        assert compiled.media_target == dependencies[span.source].semantic_media_target
        assert compiled.media_revision == 3

    canonical_audio = [
        contribution
        for segment in program.semantics.segments
        for contribution in segment.audio_contributions
    ]
    compiled_audio = [
        contribution
        for segment in window.audio
        for contribution in segment.contributions
    ]
    assert len(compiled_audio) == len(canonical_audio)
    for compiled, span in zip(compiled_audio, canonical_audio):
        assert compiled.track_id == span.track_id
        assert compiled.clip_id == span.clip_id
        assert compiled.element_id == span.element_id
        assert compiled.source == span.source
        assert compiled.source_range == span.source_range
        assert compiled.binding == dependencies[span.source].binding
        assert compiled.media_revision == 3


def test_bounded_window_clips_ranges_and_adjusts_source_mapping() -> None:
    program = _video_audio_program()
    window_range = TimeRange(Time(1, 2), Time.seconds(1))
    window = compile_program_execution_window(
        program,
        window_range=window_range,
        source_revisions=_revisions(program),
    )

    assert window.range == window_range
    assert len(window.video) == 1
    video = window.video[0]
    assert video.timeline_range == window_range
    # The canonical video starts at source 1s; the clipped window starts 0.5s
    # into the timeline, so the source range must shift by the same offset.
    assert video.source_range == TimeRange(Time(3, 2), Time.seconds(1))

    # Audio segments must partition the whole window, including the a2 entry.
    assert window.audio[0].timeline_range.start == Time(1, 2)
    assert window.audio[-1].timeline_range.end == window_range.end
    starts = [segment.timeline_range.start for segment in window.audio]
    assert starts == sorted(starts)
    for left, right in zip(window.audio, window.audio[1:]):
        assert left.timeline_range.end == right.timeline_range.start

    # Every audio contribution source range duration matches its segment.
    for segment in window.audio:
        for contribution in segment.contributions:
            assert contribution.source_range.duration == (
                segment.timeline_range.duration
            )


def test_window_video_sample_resolution_uses_exact_conform_rules() -> None:
    project = make_project(edit_rate=FrameRate(25, 1))
    add_asset(project, asset_id="v", video_id="stream", duration=Time.seconds(4))
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="v",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.zero(),
        conform=ConformPolicy.NONE,
    )
    program = _program(project)
    window = compile_program_execution_window(
        program,
        source_revisions=_revisions(program),
    )

    aligned = window.video_samples_at(Time(3, 25))[0]
    assert aligned.program_time == Time(3, 25)
    assert aligned.source_time == Time(3, 25)
    assert aligned.sample_time == Time(3, 25)
    assert aligned.source_frame == 3

    # A time that does not align to the source frame rate is a structured
    # failure, not a silent rounding.
    from movix.core import CoreError

    with pytest.raises(CoreError):
        window.video_samples_at(Time(1, 2))


def test_nearest_frame_conform_resolves_the_expected_sample() -> None:
    project = make_project(edit_rate=FrameRate(25, 1))
    add_asset(project, asset_id="v", video_id="stream", duration=Time.seconds(4))
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="v",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    program = _program(project)
    window = compile_program_execution_window(
        program,
        source_revisions=_revisions(program),
    )

    # Exact half-frame ties round down; a remainder above half rounds up.
    tie = window.video_samples_at(Time(1, 2))[0]
    assert tie.source_frame == 12
    assert tie.sample_time == Time(12, 25)

    up = window.video_samples_at(Time(51, 100))[0]
    assert up.source_frame == 13
    assert up.sample_time == Time(13, 25)


def test_window_has_future_audio_covers_audio_after_the_range() -> None:
    project = make_project()
    add_asset(project, asset_id="a", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="a",
        stream_id="stream",
        clip_id="clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    program = _program(project)

    early = compile_program_execution_window(
        program,
        window_range=TimeRange(Time.zero(), Time(1, 2)),
        source_revisions=_revisions(program),
    )
    assert early.has_future_audio(Time.zero()) is True
    assert early.has_audio_after_range is True

    late = compile_program_execution_window(
        program,
        window_range=TimeRange(Time.seconds(1), Time.seconds(1)),
        source_revisions=_revisions(program),
    )
    assert late.has_future_audio(Time.seconds(1)) is True
    assert late.has_future_audio(Time.seconds(2)) is False
    assert late.has_audio_after_range is False

    # A window that ends before the audio contribution still reports future
    # audio through the program-wide flag.
    clipped = compile_program_execution_window(
        program,
        window_range=TimeRange(Time.seconds(1), Time(1, 2)),
        source_revisions=_revisions(program),
    )
    assert clipped.has_future_audio(Time(3, 2)) is True
    assert clipped.has_audio_after_range is True


def test_audio_only_gap_and_silence_segments_partition_the_window() -> None:
    project = make_project()
    add_asset(project, asset_id="a", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="a",
        stream_id="stream",
        clip_id="clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    program = _program(project)
    window = compile_program_execution_window(
        program,
        source_revisions=_revisions(program),
    )

    assert window.video == ()
    assert window.audio[0].contributions == ()
    assert window.audio_segment_at(Time(1, 2)) is not None
    assert window.audio_segment_at(Time(1, 2)).contributions == ()
    assert window.audio_segment_at(Time(3, 2)) is not None
    assert len(window.audio_segment_at(Time(3, 2)).contributions) == 1
    # Outside the compiled range there is no demand.
    assert window.video_samples_at(Time.seconds(3)) == ()


def test_empty_program_compiles_to_a_window_without_a_range() -> None:
    program = _program(make_project())
    window = compile_program_execution_window(program, source_revisions={})
    assert window.range is None
    assert window.duration == Time.zero()
    assert window.video == ()
    assert window.audio == ()
    assert window.has_future_audio(Time.zero()) is False
    with pytest.raises(ValueError):
        compile_program_execution_window(
            program,
            window_range=TimeRange(Time.zero(), Time.seconds(1)),
            source_revisions={},
        )


def test_window_rejects_ranges_outside_the_program() -> None:
    program = _video_audio_program()
    with pytest.raises(ValueError):
        compile_program_execution_window(
            program,
            window_range=TimeRange(Time.seconds(1), Time.seconds(2)),
            source_revisions=_revisions(program),
        )


def test_window_requires_full_semantics() -> None:
    project = make_project()
    add_asset(project, asset_id="a", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="a",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    instant = evaluate_program_at(
        project,
        correlation=make_correlation(project),
        at=Time.zero(),
    )
    assert isinstance(instant, ProgramEvaluationSuccess)
    with pytest.raises(ValueError):
        compile_program_execution_window(instant, source_revisions={})


def test_window_records_missing_media_revision_as_none() -> None:
    program = _video_audio_program()
    window = compile_program_execution_window(program, source_revisions={})
    assert window.video[0].media_revision is None
    assert all(
        contribution.media_revision is None
        for segment in window.audio
        for contribution in segment.contributions
    )


def test_window_uses_strict_video_binding_from_the_dependency() -> None:
    project = make_project()
    binding = video_binding(2, 7)
    add_asset(
        project,
        asset_id="v",
        video_id="stream",
        video_binding=binding,
    )
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="v",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    program = _program(project)
    window = compile_program_execution_window(
        program,
        source_revisions=_revisions(program),
    )
    assert window.video[0].binding == binding
    assert window.video[0].binding.kind is StreamKind.VIDEO
    assert window.video[0].binding.format_stream_id == 7
    assert window.video[0].binding.container_stream_index == 2

def test_window_video_sample_preserves_pure_contribution_values() -> None:
    project = make_project()
    binding = video_binding(0, 1)
    add_asset(
        project,
        asset_id="v",
        video_id="stream",
        video_binding=binding,
    )
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="v",
        stream_id="stream",
        clip_id="clip-v1",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    program = _program(project)
    window = compile_program_execution_window(
        program,
        source_revisions={"v": 10},
    )
    sample = window.video_samples_at(Time(1, 25))[0]
    assert sample.program_time == Time(1, 25)
    assert sample.source_time == Time(1, 25)
    assert sample.sample_time == Time(1, 25)
    assert sample.source_frame == 1
    video = sample.video
    assert video.clip_id == "clip-v1"
    assert video.source.asset_id == "v"
    assert video.source.stream_id == "stream"
    assert video.media_revision == 10
    assert video.binding == binding
    assert video.timeline_range.start == Time.zero()
    assert video.timeline_range.duration == Time.seconds(2)
    assert video.source_range.start == Time.zero()
    assert video.source_range.duration == Time.seconds(2)


def test_window_carries_the_exact_program_canvas_intent() -> None:
    project = make_project()
    add_asset(project, asset_id="av", video_id="v", audio_id="a")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="av",
        stream_id="v",
        clip_id="clip-v",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    program = _program(project)
    window = compile_program_execution_window(program)
    header = program.semantics.header
    assert window.canvas_intent is header.canvas_intent
    assert window.canvas_intent.canvas == header.canvas_intent.canvas
    # The empty Program branch carries the same canvas intent without a range.
    empty = make_project()
    empty_program = _program(empty)
    empty_window = compile_program_execution_window(empty_program)
    assert empty_window.range is None
    assert empty_window.canvas_intent is empty_program.semantics.header.canvas_intent
