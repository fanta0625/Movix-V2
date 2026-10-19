"""Program evaluates Transform / Opacity animation per exact frame.

Owner: ``movix.program``. The animated parameter is a Clip-owned declaration;
Program is the single semantic owner and produces per-frame evaluated values,
so a segment never freezes the first frame's value across an animated range.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AnimatableParameter,
    ClipAnimation,
    ClipCompositing,
    ClipTransform,
    FrameRate,
    ParameterTrack,
    ScalarKeyframe,
    Time,
    TrackKind,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationSuccess,
    ProgramRangeRequest,
    ProgramRangeSemantics,
    ProgramInstantSemantics,
    evaluate_program_at,
    evaluate_program_range,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    make_correlation,
    make_project,
)

_RATE = FrameRate(25, 1)


def _animated_project(animation: ClipAnimation, *, duration: Time = Time(1, 1)):
    project = make_project(edit_rate=_RATE)
    add_asset(project, asset_id="asset", video_id="stream")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="asset",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=duration,
        compositing=ClipCompositing(
            transform=ClipTransform(),
            opacity=Fraction(1),
            animation=animation,
        ),
    )
    project.validate()
    return project


def _opacity_animation() -> ClipAnimation:
    return ClipAnimation(
        opacity=ParameterTrack(
            AnimatableParameter.OPACITY,
            (
                ScalarKeyframe("k0", Time.zero(), Fraction(1)),
                ScalarKeyframe("k1", Time(1, 1), Fraction(0)),
            ),
        )
    )


def test_instant_evaluates_animation_at_the_exact_frame() -> None:
    project = _animated_project(_opacity_animation())
    correlation = make_correlation(project)
    values = []
    for frame in range(0, 25, 5):
        result = evaluate_program_at(
            project, correlation=correlation, at=Time(frame, 25)
        )
        assert isinstance(result, ProgramEvaluationSuccess)
        assert isinstance(result.semantics, ProgramInstantSemantics)
        values.append(result.semantics.video_layers[0].opacity)
    assert values == [
        Fraction(1),
        Fraction(4, 5),
        Fraction(3, 5),
        Fraction(2, 5),
        Fraction(1, 5),
    ]


def test_range_does_not_freeze_the_first_frame_value() -> None:
    project = _animated_project(_opacity_animation())
    result = evaluate_program_range(
        project,
        correlation=make_correlation(project),
        request=ProgramRangeRequest(Time.zero(), Time(1, 1)),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    assert isinstance(result.semantics, ProgramRangeSemantics)
    segments = result.semantics.segments
    assert len(segments) == 25
    opacities = [
        segment.video_layers[0].opacity
        for segment in segments
        if segment.video_layers
    ]
    assert opacities[0] == Fraction(1)
    assert opacities[5] == Fraction(4, 5)
    assert opacities[-1] == Fraction(1, 25)
    assert len(set(opacities)) == 25


def test_animated_transform_produces_per_frame_transform_values() -> None:
    animation = ClipAnimation(
        position=ParameterTrack(
            AnimatableParameter.POSITION,
            (
                _position_keyframe("p0", 0, 0, 0),
                _position_keyframe("p1", 1, 100, 0),
            ),
        )
    )
    project = _animated_project(animation)
    correlation = make_correlation(project)
    transforms = []
    for frame in range(0, 25, 5):
        result = evaluate_program_at(
            project, correlation=correlation, at=Time(frame, 25)
        )
        assert isinstance(result, ProgramEvaluationSuccess)
        assert isinstance(result.semantics, ProgramInstantSemantics)
        transforms.append(result.semantics.video_layers[0].transform.position_x)
    assert transforms == [
        Fraction(0),
        Fraction(20),
        Fraction(40),
        Fraction(60),
        Fraction(80),
    ]


def _position_keyframe(keyframe_id: str, second: int, x: int, y: int):
    from movix.core import PositionKeyframe, PositionValue

    return PositionKeyframe(
        keyframe_id,
        Time(second, 1),
        PositionValue(Fraction(x), Fraction(y)),
    )


def test_animated_opacity_requests_layer_composite_evidence() -> None:
    project = _animated_project(_opacity_animation())
    result = evaluate_program_range(
        project,
        correlation=make_correlation(project),
        request=ProgramRangeRequest(Time.zero(), Time(1, 1)),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    assert isinstance(result.semantics, ProgramRangeSemantics)
    kinds = {requirement.kind for requirement in result.capability_requirements}
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in kinds
    assert ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM in kinds
