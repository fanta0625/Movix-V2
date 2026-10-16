"""Program evaluation of a composite Core Project.

Positive acceptance for the element-aware evaluator: a composite Clip with
Video + two Audio Elements yields element-keyed spans, with Element identity
preserved. This suite intentionally builds the composite graph through Core
(``assemble_clip`` + ``TimelineEditor``) rather than the app session so the
Program owner's own coverage does not depend on the app/preflight cutover
batch.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)
_A2_OFFSET = Time.seconds(Fraction(5, 2))


def _seconds(value) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Program",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=Time.seconds(1),
            ),
            AudioStream(
                "stream-a1", Time.seconds(20), 48000, presentation_offset=Time.seconds(2)
            ),
            AudioStream(
                "stream-a2", Time.seconds(20), 48000, presentation_offset=_A2_OFFSET
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    return project


def _component(element_id, stream_id, kind, offset, *, at, duration):
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        kind,
        TimeRange(_seconds(at), _seconds(duration)),
        presentation_offset=offset,
        stream_duration=Time.seconds(20),
    )


def _place_composite(project: Project) -> None:
    clip = assemble_clip(
        clip_id="clip-1",
        name="Shot",
        at=_seconds(100),
        components=(
            _component(
                "element-v", "stream-v", ElementKind.VIDEO,
                Time.seconds(1), at=1, duration=4,
            ),
            _component(
                "element-a1", "stream-a1", ElementKind.AUDIO,
                Time.seconds(2), at=3, duration=4,
            ),
            _component(
                "element-a2", "stream-a2", ElementKind.AUDIO,
                _A2_OFFSET, at=3, duration=4,
            ),
        ),
        primary_element_id="element-v",
    )
    project.edit_timeline("timeline-1").insert_clip("track-1", clip)


def _correlation(project, *, revision: int = 1):
    return ProgramInputCorrelation(
        session_id="session-1",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=revision,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def _program_output(result):
    """Project Element contributions, ignoring Track/Clip/Element identity."""

    return tuple(
        (
            segment.timeline_range,
            segment.content_kind,
            tuple(
                (
                    layer.source,
                    layer.source_range,
                    layer.conform,
                )
                for layer in segment.video_layers
            ),
            tuple(
                (c.source, c.source_range) for c in segment.audio_contributions
            ),
        )
        for segment in result.semantics.segments
    )


def test_composite_project_evaluates_element_spans() -> None:
    project = _project()
    _place_composite(project)

    result = evaluate_full_program(project, correlation=_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess)
    video = [
        layer
        for segment in result.semantics.segments
        for layer in segment.video_layers
    ]
    assert {layer.element_id for layer in video} == {"element-v"}
    audio = [
        contribution
        for segment in result.semantics.segments
        for contribution in segment.audio_contributions
    ]
    assert {contribution.element_id for contribution in audio} == {
        "element-a1",
        "element-a2",
    }
    # Both Audio Elements cover the same program range, so one segment mixes two.
    assert any(
        len(segment.audio_contributions) == 2 for segment in result.semantics.segments
    )
    # Presenter/consumer identity is the real Element key, not the Clip alone.
    dependencies = result.source_dependencies
    assert {dependency.source.stream_id for dependency in dependencies} >= {
        "stream-v",
        "stream-a1",
        "stream-a2",
    }


def test_detach_preserves_program_output_and_keeps_element_identity() -> None:
    project = _project()
    _place_composite(project)
    before = evaluate_full_program(project, correlation=_correlation(project))
    assert isinstance(before, ProgramEvaluationSuccess)

    project.edit_timeline("timeline-1").detach_clip(
        "clip-1",
        ["element-a2"],
        new_clip_ids=["clip-detached"],
        new_track_ids=["track-detached"],
    )
    after = evaluate_full_program(
        project,
        correlation=_correlation(project, revision=2),
    )
    assert isinstance(after, ProgramEvaluationSuccess)

    # Detach only changes Element -> Clip -> Track ownership; the per-time video
    # and audio source mapping (the user-visible program) stays identical.
    assert _program_output(after) == _program_output(before)
    a2_spans = [
        c
        for segment in after.semantics.segments
        for c in segment.audio_contributions
        if c.element_id == "element-a2"
    ]
    assert a2_spans and all(c.clip_id == "clip-detached" for c in a2_spans)
