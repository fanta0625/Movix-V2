"""Clip-local keyframe model, interpolation and codec (FXK-REQ-073+).

Owner: ``movix.core``. These tests pin the exact-time keyframe value objects,
the five fixed interpolation presets, the closed rejection of unknown tokens
and out-of-range values, and the v0.9 ``compositing.animation`` round-trip.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AnimatableParameter,
    Clip,
    ClipAnimation,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    CoreError,
    KeyframeInterpolation,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
    Time,
    TimeRange,
    VideoElement,
)
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._project_document_fields import ProjectFormatError


def t(value: int, denominator: int = 1) -> Time:
    return Time(value, denominator)


def _video_clip(compositing: ClipCompositing) -> Clip:
    element = VideoElement(
        "element-1",
        "asset-1",
        "stream-1",
        TimeRange(t(0), t(100)),
        TimeRange(t(0), t(100)),
        ConformPolicy.NONE,
    )
    return Clip(
        "clip-1",
        "clip-1",
        TimeRange(t(0), t(100)),
        (element,),
        primary_element_id="element-1",
        compositing=compositing,
    )


def _scalar_track(
    parameter: AnimatableParameter,
    values: tuple[tuple[int, Fraction], ...],
    interpolation: KeyframeInterpolation = KeyframeInterpolation.LINEAR,
) -> ParameterTrack:
    return ParameterTrack(
        parameter=parameter,
        keyframes=tuple(
            ScalarKeyframe(f"k{index}", t(frame), value, interpolation)
            for index, (frame, value) in enumerate(values)
        ),
    )


def test_scalar_keyframe_rejects_non_exact_value_and_unknown_interpolation() -> None:
    with pytest.raises(CoreError):
        ScalarKeyframe("k", t(0), 0.5)  # type: ignore[arg-type]
    with pytest.raises(CoreError):
        ScalarKeyframe("k", t(0), Fraction(1), "bogus")  # type: ignore[arg-type]


def test_track_rejects_duplicate_time_and_unsorted_points() -> None:
    with pytest.raises(CoreError):
        ParameterTrack(
            AnimatableParameter.OPACITY,
            (
                ScalarKeyframe("a", t(5), Fraction(1)),
                ScalarKeyframe("b", t(5), Fraction(0)),
            ),
        )
    with pytest.raises(CoreError):
        ParameterTrack(
            AnimatableParameter.OPACITY,
            (
                ScalarKeyframe("a", t(9), Fraction(1)),
                ScalarKeyframe("b", t(5), Fraction(0)),
            ),
        )


def test_track_rejects_wrong_keyframe_type_and_empty() -> None:
    with pytest.raises(CoreError):
        ParameterTrack(AnimatableParameter.OPACITY, ())
    with pytest.raises(CoreError):
        ParameterTrack(
            AnimatableParameter.OPACITY,
            (PositionKeyframe("p", t(0), PositionValue()),),
        )


@pytest.mark.parametrize(
    ("interpolation", "expected"),
    (
        (KeyframeInterpolation.HOLD, Fraction(0)),
        (KeyframeInterpolation.LINEAR, Fraction(1, 2)),
        (KeyframeInterpolation.EASE_IN, Fraction(3, 4)),
        (KeyframeInterpolation.EASE_OUT, Fraction(1, 4)),
        (KeyframeInterpolation.EASE_IN_OUT, Fraction(1, 2)),
    ),
)
def test_interpolation_progress_fixed_presets(
    interpolation: KeyframeInterpolation, expected: Fraction
) -> None:
    from movix.core import interpolation_progress

    assert interpolation_progress(interpolation, Fraction(1, 2)) == expected


def test_ease_in_decelerates_and_ease_out_accelerates() -> None:
    track = _scalar_track(
        AnimatableParameter.OPACITY,
        ((0, Fraction(0)), (100, Fraction(1))),
    )
    ease_in = _scalar_track(
        AnimatableParameter.OPACITY,
        ((0, Fraction(0)), (100, Fraction(1))),
        KeyframeInterpolation.EASE_IN,
    )
    ease_out = _scalar_track(
        AnimatableParameter.OPACITY,
        ((0, Fraction(0)), (100, Fraction(1))),
        KeyframeInterpolation.EASE_OUT,
    )
    comp = ClipCompositing(
        animation=ClipAnimation(opacity=ease_in)
    )
    # Ease In passes the linear midpoint early (decelerates into the next point).
    assert comp.evaluate_opacity(t(50)) > Fraction(1, 2)
    assert ClipCompositing(
        animation=ClipAnimation(opacity=ease_out)
    ).evaluate_opacity(t(50)) < Fraction(1, 2)
    assert ClipCompositing(
        animation=ClipAnimation(opacity=track)
    ).evaluate_opacity(t(50)) == Fraction(1, 2)


def test_hold_keeps_value_until_next_point_and_ends_are_held() -> None:
    track = _scalar_track(
        AnimatableParameter.OPACITY,
        ((10, Fraction(1)), (40, Fraction(0)), (80, Fraction(1))),
        KeyframeInterpolation.HOLD,
    )
    comp = ClipCompositing(animation=ClipAnimation(opacity=track))
    assert comp.evaluate_opacity(t(0)) == Fraction(1)
    assert comp.evaluate_opacity(t(39)) == Fraction(1)
    assert comp.evaluate_opacity(t(40)) == Fraction(0)
    assert comp.evaluate_opacity(t(79)) == Fraction(0)
    assert comp.evaluate_opacity(t(200)) == Fraction(1)


def test_position_track_interpolates_per_component() -> None:
    track = ParameterTrack(
        AnimatableParameter.POSITION,
        (
            PositionKeyframe("p0", t(0), PositionValue(Fraction(0), Fraction(0))),
            PositionKeyframe("p1", t(10), PositionValue(Fraction(20), Fraction(-40))),
        ),
    )
    comp = ClipCompositing(animation=ClipAnimation(position=track))
    transform = comp.evaluate_transform(t(5))
    assert transform.position_x == Fraction(10)
    assert transform.position_y == Fraction(-20)


def test_rotation_interpolates_stored_values_without_shortest_path() -> None:
    track = _scalar_track(
        AnimatableParameter.ROTATION,
        ((0, Fraction(350)), (10, Fraction(10))),
    )
    comp = ClipCompositing(animation=ClipAnimation(rotation=track))
    # Linear interpolation of the stored [0, 360) degrees; no wrap adjustment.
    assert comp.evaluate_transform(t(5)).rotation_degrees_cw == Fraction(180)


def test_animation_evaluation_preserves_the_static_horizontal_mirror() -> None:
    """Mirror is not animatable, so every evaluated frame keeps the flag."""

    track = _scalar_track(
        AnimatableParameter.SCALE,
        ((0, Fraction(1)), (10, Fraction(2))),
    )
    comp = ClipCompositing(
        transform=ClipTransform(mirror_horizontal=True),
        animation=ClipAnimation(scale=track),
    )

    frame = comp.evaluate_transform(t(5))

    assert frame.scale == Fraction(3, 2)
    assert frame.mirror_horizontal is True


def test_compositing_rejects_out_of_range_keyframes() -> None:
    with pytest.raises(CoreError):
        ClipCompositing(
            animation=ClipAnimation(
                scale=_scalar_track(
                    AnimatableParameter.SCALE, ((0, Fraction(0)),)
                )
            )
        )
    with pytest.raises(CoreError):
        ClipCompositing(
            animation=ClipAnimation(
                rotation=_scalar_track(
                    AnimatableParameter.ROTATION, ((0, Fraction(400)),)
                )
            )
        )
    with pytest.raises(CoreError):
        ClipCompositing(
            animation=ClipAnimation(
                opacity=_scalar_track(
                    AnimatableParameter.OPACITY, ((0, Fraction(2)),)
                )
            )
        )
    with pytest.raises(CoreError):
        ClipCompositing(
            animation=ClipAnimation(
                position=ParameterTrack(
                    AnimatableParameter.POSITION,
                    (
                        PositionKeyframe(
                            "p",
                            t(0),
                            PositionValue(Fraction(200_000), Fraction(0)),
                        ),
                    ),
                )
            )
        )


def test_animation_round_trips_through_v09_codec() -> None:
    animation = ClipAnimation(
        position=ParameterTrack(
            AnimatableParameter.POSITION,
            (
                PositionKeyframe(
                    "p0",
                    t(0),
                    PositionValue(Fraction(0), Fraction(0)),
                    KeyframeInterpolation.EASE_IN,
                ),
                PositionKeyframe(
                    "p1",
                    t(50),
                    PositionValue(Fraction(100), Fraction(-25)),
                ),
            ),
        ),
        opacity=_scalar_track(
            AnimatableParameter.OPACITY,
            ((0, Fraction(1)), (100, Fraction(0))),
            KeyframeInterpolation.HOLD,
        ),
    )
    clip = _video_clip(ClipCompositing(animation=animation))
    document = clip_document(clip)
    assert "animation" in document["compositing"]
    restored = parse_clip(document, "items[0]")
    assert restored.compositing == clip.compositing


def test_clip_without_animation_omits_the_field() -> None:
    clip = _video_clip(ClipCompositing())
    assert "animation" not in clip_document(clip)["compositing"]
    restored = parse_clip(clip_document(clip), "items[0]")
    assert restored.compositing.animation is None


def test_codec_rejects_unknown_interpolation_and_duplicate_times() -> None:
    document = clip_document(
        _video_clip(
            ClipCompositing(
                animation=ClipAnimation(
                    opacity=_scalar_track(
                        AnimatableParameter.OPACITY, ((0, Fraction(1)),)
                    )
                )
            )
        )
    )
    bad = dict(document)
    bad["compositing"] = dict(document["compositing"])
    bad["compositing"]["animation"] = {
        "opacity": {
            "keyframes": [
                {
                    "id": "k0",
                    "time": {"value": 0, "timescale": 1},
                    "value": {"numerator": 1, "denominator": 1},
                    "interpolation": "bogus",
                }
            ]
        }
    }
    with pytest.raises(ProjectFormatError):
        parse_clip(bad, "items[0]")

    duplicate = dict(document)
    duplicate["compositing"] = dict(document["compositing"])
    duplicate["compositing"]["animation"] = {
        "opacity": {
            "keyframes": [
                {
                    "id": "a",
                    "time": {"value": 0, "timescale": 1},
                    "value": {"numerator": 1, "denominator": 1},
                    "interpolation": "linear",
                },
                {
                    "id": "b",
                    "time": {"value": 0, "timescale": 1},
                    "value": {"numerator": 0, "denominator": 1},
                    "interpolation": "linear",
                },
            ]
        }
    }
    with pytest.raises(ProjectFormatError):
        parse_clip(duplicate, "items[0]")


def test_codec_rejects_unknown_animation_field() -> None:
    document = clip_document(
        _video_clip(
            ClipCompositing(
                animation=ClipAnimation(
                    opacity=_scalar_track(
                        AnimatableParameter.OPACITY, ((0, Fraction(1)),)
                    )
                )
            )
        )
    )
    bad = dict(document)
    bad["compositing"] = dict(document["compositing"])
    bad["compositing"]["animation"] = {"mask": {"keyframes": []}}
    with pytest.raises(ProjectFormatError):
        parse_clip(bad, "items[0]")
