"""Program time-map tests: constant speed and freeze frame (``TE-UC-*``).

Owner: ``tests.program``. The Program evaluator is the single source of truth
for Preview and Export, so these tests pin the program -> source mapping of a
speed Clip, the held-frame mapping of a freeze Clip, the silence of a freeze
interval and the audio window scaling that Export and Preview both consume.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    FrameRate,
    Time,
    TimeRange,
    Timeline,
    TrackKind,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramExecutionWindow,
    compile_program_execution_window,
    evaluate_full_program,
    evaluate_program_at,
)

from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    insert_linked_av,
    insert_video,
    make_correlation,
    make_project,
)

_RATE = FrameRate(25)


def _frames(count: int) -> Time:
    return Time.frames(count, _RATE)


def _program(project):
    result = evaluate_full_program(project, correlation=make_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _window(program, *, window_range=None) -> ProgramExecutionWindow:
    return compile_program_execution_window(
        program,
        window_range=window_range,
    )


def _speed_project(speed: Fraction):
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
        duration=_frames(100),
        source_start=_frames(25),
    )
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="av",
        stream_id="a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=_frames(100),
        source_start=_frames(25),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.set_clip_speed("clip-v", speed)
    editor.set_clip_speed("clip-a", speed)
    return project


def test_speed_video_layer_maps_two_source_frames_per_program_frame() -> None:
    project = _speed_project(Fraction(2))
    program = _program(project)

    layer = program.semantics.segments[0].video_layers[0]
    assert layer.speed == 2
    assert layer.hold is False
    assert layer.timeline_range.duration == _frames(50)
    assert layer.source_range == TimeRange(_frames(25), _frames(100))

    window = _window(program)
    samples = window.video_samples_at(_frames(0))
    assert samples[0].source_time == _frames(25)
    samples = window.video_samples_at(_frames(10))
    assert samples[0].source_time == _frames(45)
    assert samples[0].sample_time == _frames(45)


def test_speed_audio_span_carries_the_same_mapping() -> None:
    project = _speed_project(Fraction(2))
    program = _program(project)

    span = program.semantics.segments[0].audio_contributions[0]
    assert span.speed == 2
    assert span.timeline_range.duration == _frames(50)
    assert span.source_range == TimeRange(_frames(25), _frames(100))

    window = _window(program)
    audio = window.audio[0].contributions[0]
    assert audio.speed == 2
    assert audio.source_range == TimeRange(_frames(25), _frames(100))


def test_half_speed_doubles_the_program_duration() -> None:
    project = _speed_project(Fraction(1, 2))
    program = _program(project)

    layer = program.semantics.segments[0].video_layers[0]
    assert layer.timeline_range.duration == _frames(200)
    assert layer.source_range == TimeRange(_frames(25), _frames(100))

    window = _window(program, window_range=TimeRange(Time.zero(), _frames(200)))
    samples = window.video_samples_at(_frames(10))
    assert samples[0].source_time == _frames(30)


def test_freeze_holds_one_source_frame_and_mutes_the_interval() -> None:
    project = make_project()
    add_asset(project, asset_id="av", video_id="v", audio_id="a")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_linked_av(
        project,
        video_track_id="v1",
        audio_track_id="v1",
        asset_id="av",
        video_stream_id="v",
        audio_stream_id="a",
        video_clip_id="clip-v",
        audio_clip_id="clip-v-a",
        link_id="link-1",
        at=Time.zero(),
        duration=_frames(100),
        source_start=_frames(25),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.create_freeze_frame(
        "clip-v",
        _frames(40),
        _frames(25),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right", "element-a-right"),
    )

    program = _program(project)
    freeze_segments = [
        segment
        for segment in program.semantics.segments
        if segment.timeline_range.start == _frames(40)
    ]
    assert len(freeze_segments) == 1
    freeze_segment = freeze_segments[0]
    layer = freeze_segment.video_layers[0]
    assert layer.hold is True
    assert layer.timeline_range == TimeRange(_frames(40), _frames(25))
    assert layer.source_range == TimeRange(_frames(65), _RATE.frame_duration)
    assert freeze_segment.audio_contributions == ()

    window = _window(program, window_range=TimeRange(_frames(40), _frames(25)))
    for offset in (0, 1, 10, 24):
        samples = window.video_samples_at(_frames(40 + offset))
        assert samples[0].source_time == _frames(65)
        assert samples[0].sample_time == _frames(65)

    # The interval after the freeze keeps its own 1x mapping.
    after = [
        segment
        for segment in program.semantics.segments
        if segment.timeline_range.start == _frames(65)
    ][0]
    assert after.video_layers[0].hold is False
    assert after.audio_contributions != ()


def test_program_eos_follows_the_ripple_inserted_freeze() -> None:
    project = make_project()
    add_asset(project, asset_id="av", video_id="v")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="av",
        stream_id="v",
        clip_id="clip-v",
        at=Time.zero(),
        duration=_frames(100),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.create_freeze_frame(
        "clip-v",
        _frames(50),
        _frames(25),
        new_clip_id="clip-freeze",
        new_element_id="element-freeze",
        right_clip_id="clip-right",
        new_right_element_ids=("element-v-right",),
    )

    program = _program(project)
    assert program.semantics.segments[-1].timeline_range.end == _frames(125)


def test_speed_audio_instant_uses_the_window_mapping() -> None:
    """One Program instant must not report an unmapped 1x audio source time."""

    project = _speed_project(Fraction(2))
    correlation = make_correlation(project)
    instant = evaluate_program_at(
        project,
        correlation=correlation,
        at=_frames(10),
    )
    audio = instant.semantics.audio_contributions[0]
    # Source window starts at 25 frames; ten Program frames at 2x play 20.
    assert audio.source_time == _frames(45)

    window = _window(
        _program(project),
        window_range=TimeRange(Time.zero(), _frames(50)),
    )
    segment = window.audio_segment_at(_frames(10))
    contribution = segment.contributions[0]
    mapped = contribution.source_range.start + Time.seconds(
        (_frames(10) - segment.timeline_range.start).to_fraction()
        * contribution.speed
    )
    assert mapped == audio.source_time


def _fade_project(speed: Fraction, *, source_frames: int = 100):
    project = make_project()
    add_asset(project, asset_id="av", video_id="v")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="av",
        stream_id="v",
        clip_id="clip-v",
        at=Time.zero(),
        duration=_frames(source_frames),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.set_clip_speed("clip-v", speed)
    timeline = project.timeline
    transition = Transition(
        "fade",
        TransitionKind.FADE_TO_COLOR,
        "v1",
        "clip-v",
        10,
        TransitionAlignment.CENTER,
        color=TransitionColor(10, 20, 30),
    )
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(transition,),
        )
    )
    return project


def test_speed_clip_maps_its_fade_transition_layers() -> None:
    """A transition-annotated layer must use the Clip time map, not 1x."""

    project = _fade_project(Fraction(2))
    program = _program(project)
    window = _window(program)

    transitioned = [
        segment
        for segment in program.semantics.segments
        if any(
            layer.transition_id == "fade" for layer in segment.video_layers
        )
    ]
    assert len(transitioned) == 10
    first = transitioned[0]
    layer = first.video_layers[0]
    # The 100-frame source window plays 50 Program frames at 2x, and the
    # centered fade covers Program frames 40..49.
    assert first.timeline_range.start == _frames(40)
    assert layer.speed == 2
    assert layer.hold is False
    assert layer.source_range == TimeRange(_frames(80), _frames(2))
    sample = window.video_samples_at(first.timeline_range.start)[0]
    assert sample.source_time == _frames(80)
    assert sample.sample_time == _frames(80)

    last = transitioned[-1]
    last_layer = last.video_layers[0]
    assert last_layer.source_range == TimeRange(_frames(98), _frames(2))
    last_sample = window.video_samples_at(last.timeline_range.start)[0]
    assert last_sample.source_time == _frames(98)
