"""Program-owned transition progress, weighted layers and capabilities."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    FrameRate,
    Project,
    Time,
    Timeline,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramInputCorrelation,
    evaluate_full_program,
    evaluate_program_at,
    compile_program_execution_window,
)
from tests.app.test_transition_inspection import _cut_project


def _with_transition(project: Project, transition: Transition) -> Project:
    project._replace_timeline(
        Timeline(
            project.timeline.id,
            project.timeline.name,
            project.timeline.tracks,
            project.timeline.metadata,
            transitions=(transition,),
        )
    )
    return project


def _cross(project: Project, **kwargs: object) -> Transition:
    return Transition(
        "transition-cross",
        TransitionKind.CROSS_DISSOLVE,
        "track",
        "clip-0",
        kwargs.get("duration", 5),
        kwargs.get("alignment", TransitionAlignment.CENTER),
        right_clip_id="clip-1",
    )


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        "session",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
        create_project_semantic_snapshot(project),
    )


def test_center_dissolve_emits_exact_weighted_pair_per_frame() -> None:
    project = _cut_project()
    _with_transition(project, _cross(project))
    result = evaluate_full_program(
        project, correlation=_correlation(project)
    )
    assert result.__class__.__name__ == "ProgramEvaluationSuccess"
    segments = [
        segment for segment in result.semantics.segments
        if any(
            layer.transition_id == "transition-cross"
            for layer in segment.video_layers
        )
    ]
    assert len(segments) == 5
    expected_weights = [
        (Fraction(1), Fraction(0)),
        (Fraction(4, 5), Fraction(1, 5)),
        (Fraction(3, 5), Fraction(2, 5)),
        (Fraction(2, 5), Fraction(3, 5)),
        (Fraction(1, 5), Fraction(4, 5)),
    ]
    for segment, (left, right) in zip(segments, expected_weights):
        assert len(segment.video_layers) == 2
        assert segment.video_layers[0].clip_id == "clip-0"
        assert segment.video_layers[0].mix_weight == left
        assert segment.video_layers[1].clip_id == "clip-1"
        assert segment.video_layers[1].mix_weight == right
        assert sum(layer.mix_weight for layer in segment.video_layers) == 1

    kinds = {r.kind for r in result.capability_requirements}
    assert ProgramCapabilityKind.VIDEO_TRANSITION in kinds

    instant = evaluate_program_at(
        project, correlation=_correlation(project), at=Time.frames(50, FrameRate(25))
    )
    assert [layer.clip_id for layer in instant.semantics.video_layers] == [
        "clip-0", "clip-1",
    ]

    window = compile_program_execution_window(result)
    samples = window.video_samples_at(Time.frames(50, FrameRate(25)))
    assert len(samples) == 2
    assert samples[0].video.transition_group == samples[1].video.transition_group
    assert samples[0].video.mix_weight + samples[1].video.mix_weight == 1


def test_fade_to_color_keeps_single_clip_layer_with_weight() -> None:
    project = _cut_project()
    transition = Transition(
        "fade",
        TransitionKind.FADE_TO_COLOR,
        "track",
        "clip-0",
        5,
        color=TransitionColor(10, 20, 30),
    )
    _with_transition(project, transition)
    result = evaluate_full_program(
        project, correlation=_correlation(project)
    )
    segments = [
        segment for segment in result.semantics.segments
        if any(layer.transition_id == "fade" for layer in segment.video_layers)
    ]
    assert len(segments) == 5
    assert all(len(segment.video_layers) == 1 for segment in segments)
    weights = [segment.video_layers[0].mix_weight for segment in segments]
    assert weights == [
        Fraction(1),
        Fraction(4, 5),
        Fraction(3, 5),
        Fraction(2, 5),
        Fraction(1, 5),
    ]
    assert all(
        layer.fade_color == TransitionColor(10, 20, 30)
        for segment in segments
        for layer in segment.video_layers
    )
