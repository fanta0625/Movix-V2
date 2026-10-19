"""Structural edits keep keyframe animation exact and independently owned.

Owner: ``movix.core``. Split must preserve the visible per-frame result for all
five interpolations (including a cut inside a non-linear segment), trim must
hide and reveal retained points without rewriting them, and detach/residue
results must own independent keyframe identities.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AnimatableParameter,
    AudioElement,
    Clip,
    ClipAnimation,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    KeyframeInterpolation,
    ParameterTrack,
    ScalarKeyframe,
    Time,
    TimeRange,
    VideoElement,
)
from movix.core._clip_edit import (
    split_clip,
    split_clip_residues,
    trim_clip_end,
    trim_clip_start,
)
from movix.core._detach import detach_clip_elements


def t(value: int) -> Time:
    return Time(value, 1)


def _element(element_id: str = "element-1") -> VideoElement:
    return VideoElement(
        element_id,
        "asset-1",
        "stream-1",
        TimeRange(t(0), t(100)),
        TimeRange(t(0), t(100)),
        ConformPolicy.NONE,
    )


def _clip(
    animation: ClipAnimation,
    *,
    start: int = 0,
    duration: int = 100,
) -> Clip:
    return Clip(
        "clip-1",
        "clip-1",
        TimeRange(t(start), t(duration)),
        (_element(),),
        primary_element_id="element-1",
        compositing=ClipCompositing(
            transform=ClipTransform(),
            opacity=Fraction(1),
            animation=animation,
        ),
    )


def _scalar_animation(interpolation: KeyframeInterpolation) -> ClipAnimation:
    return ClipAnimation(
        opacity=ParameterTrack(
            AnimatableParameter.OPACITY,
            (
                ScalarKeyframe("k0", t(10), Fraction(0), interpolation),
                ScalarKeyframe("k1", t(50), Fraction(1)),
            ),
        )
    )


@pytest.mark.parametrize("interpolation", tuple(KeyframeInterpolation))
def test_split_matches_every_frame_for_all_interpolations(
    interpolation: KeyframeInterpolation,
) -> None:
    animation = _scalar_animation(interpolation)
    clip = _clip(animation)
    left, right = split_clip(
        clip, t(33), new_clip_id="clip-2", new_element_ids=("element-2",)
    )
    for frame in range(0, 33):
        assert left.compositing.evaluate_opacity(
            t(frame) - left.timeline_range.start
        ) == clip.compositing.evaluate_opacity(t(frame))
    for frame in range(33, 100):
        assert right.compositing.evaluate_opacity(
            t(frame) - right.timeline_range.start
        ) == clip.compositing.evaluate_opacity(t(frame))


def test_split_assigns_independent_keyframe_identities() -> None:
    clip = _clip(_scalar_animation(KeyframeInterpolation.LINEAR))
    left, right = split_clip(
        clip, t(33), new_clip_id="clip-2", new_element_ids=("element-2",)
    )
    left_ids = {k.id for k in left.compositing.animation.opacity.keyframes}
    right_ids = {k.id for k in right.compositing.animation.opacity.keyframes}
    assert left_ids == {"k0", "k1"}
    assert left_ids.isdisjoint(right_ids)
    assert all(value.startswith("clip-2:keyframe:") for value in right_ids)


def test_trim_hides_then_reextend_reveals_the_same_points() -> None:
    animation = _scalar_animation(KeyframeInterpolation.EASE_IN)
    clip = _clip(animation)
    trimmed = trim_clip_end(clip, t(40))
    # The declaration is retained verbatim; only the visible range shrinks.
    assert trimmed.compositing == clip.compositing
    extended = trim_clip_end(trimmed, t(100))
    assert extended.compositing == clip.compositing
    assert (
        extended.compositing.animation.opacity.keyframes
        == clip.compositing.animation.opacity.keyframes
    )


def test_trim_start_keeps_the_animation_declaration() -> None:
    animation = _scalar_animation(KeyframeInterpolation.HOLD)
    clip = _clip(animation)
    trimmed = trim_clip_start(clip, t(20))
    assert trimmed.compositing == clip.compositing


def test_detached_video_result_owns_independent_identities() -> None:
    animation = _scalar_animation(KeyframeInterpolation.LINEAR)
    clip = Clip(
        "clip-1",
        "clip-1",
        TimeRange(t(0), t(100)),
        (
            _element(),
            AudioElement(
                "element-a",
                "asset-1",
                "stream-a",
                TimeRange(t(0), t(100)),
                TimeRange(t(0), t(100)),
                ConformPolicy.NONE,
            ),
        ),
        primary_element_id="element-1",
        compositing=ClipCompositing(
            transform=ClipTransform(),
            opacity=Fraction(1),
            animation=animation,
        ),
    )
    result = detach_clip_elements(
        clip,
        ["element-1"],
        new_clip_ids=["clip-2"],
    )
    assert result.remaining is not None
    detached = result.detached[0]
    assert detached.id == "clip-2"
    assert detached.compositing is not None
    assert detached.compositing.animation is not None
    ids = {k.id for k in detached.compositing.animation.opacity.keyframes}
    assert ids == {
        "clip-2:keyframe:opacity:0",
        "clip-2:keyframe:opacity:1",
    }
    assert result.remaining.compositing is None


def test_overwrite_residue_matches_the_original_frames() -> None:
    animation = _scalar_animation(KeyframeInterpolation.EASE_IN_OUT)
    clip = _clip(animation)
    left, right = split_clip_residues(
        clip,
        left_end=t(30),
        right_start=t(60),
        new_clip_id="clip-2",
        new_element_ids=("element-2",),
    )
    assert left is not None and right is not None
    for frame in range(0, 30):
        assert left.compositing.evaluate_opacity(
            t(frame) - left.timeline_range.start
        ) == clip.compositing.evaluate_opacity(t(frame))
    for frame in range(60, 100):
        assert right.compositing.evaluate_opacity(
            t(frame) - right.timeline_range.start
        ) == clip.compositing.evaluate_opacity(t(frame))
    assert right.compositing.animation.opacity.keyframes[0].time == t(10 - 60)
