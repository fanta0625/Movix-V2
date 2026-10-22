"""Core copy_clip: one whole composite Clip copied onto a new identity.

These tests pin the copy unit required by `OPEN-055`: the clip is copied as
one complete content snapshot (elements, Clip-owned compositing, effect stack,
Clip-local keyframes, color, name, metadata) with fresh identity for every
object that owns one, and without mutating or sharing state with the source.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AnimatableParameter,
    AudioElementMix,
    BlurEffectParams,
    ClipAnimation,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipCompositing,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    ConformPolicy,
    CoreError,
    EffectMask,
    ErrorCode,
    KeyframeInterpolation,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
    Time,
    TimeRange,
    copy_clip,
)
from movix.core._clip import AudioElement, Clip, VideoElement


def _expect_error(code: ErrorCode, call) -> None:
    with pytest.raises(CoreError) as raised:
        call()
    assert raised.value.code is code


def _source_clip() -> Clip:
    """A Clip carrying every Clip-owned value the copy must preserve."""

    video = VideoElement(
        "element-v",
        "asset-1",
        "video-0",
        TimeRange(Time.seconds(2), Time.seconds(4)),
        TimeRange(Time.zero(), Time.seconds(4)),
        ConformPolicy.NEAREST_FRAME,
    )
    audio = AudioElement(
        "element-a",
        "asset-1",
        "audio-0",
        TimeRange(Time.seconds(3), Time.seconds(2)),
        TimeRange(Time.seconds(1), Time.seconds(2)),
        muted=True,
        mix=AudioElementMix(
            level_db=Fraction(-6),
            channels=(0, 1),
        ),
    )
    animation = ClipAnimation(
        position=ParameterTrack(
            AnimatableParameter.POSITION,
            (
                PositionKeyframe(
                    "keyframe-position-0",
                    Time.zero(),
                    PositionValue(Fraction(0), Fraction(0)),
                ),
                PositionKeyframe(
                    "keyframe-position-1",
                    Time.seconds(4),
                    PositionValue(Fraction(10), Fraction(20)),
                ),
            ),
        ),
        opacity=ParameterTrack(
            AnimatableParameter.OPACITY,
            (
                ScalarKeyframe(
                    "keyframe-opacity-0",
                    Time.seconds(6),
                    Fraction(1, 2),
                    KeyframeInterpolation.EASE_IN_OUT,
                ),
            ),
        ),
    )
    effect = ClipEffect(
        "effect-1",
        ClipEffectKind.BLUR,
        BlurEffectParams(radius=Fraction(12)),
        enabled=False,
        mask=EffectMask(feather=Fraction(1, 4), invert=True),
    )
    return Clip(
        "clip-source",
        "Source Clip",
        TimeRange(Time.seconds(10), Time.seconds(4)),
        (video, audio),
        primary_element_id="element-v",
        metadata={"movix.note": "kept"},
        compositing=ClipCompositing(
            transform=ClipTransform(
                position_x=Fraction(3),
                position_y=Fraction(-4),
                scale=Fraction(3, 2),
                rotation_degrees_cw=Fraction(15),
            ),
            opacity=Fraction(3, 4),
            blend_mode=ClipBlendMode.SCREEN,
            animation=animation,
        ),
        effects=(effect,),
        color=ClipColorAdjustments(
            exposure_stops=Fraction(1, 2),
            contrast=Fraction(3, 2),
            temperature_kelvin=Fraction(5200),
            tint=Fraction(1, 8),
            saturation=Fraction(4, 5),
        ),
    )


def test_copy_clip_keeps_every_value_and_installs_new_identity() -> None:
    source = _source_clip()
    copied = copy_clip(
        source,
        new_clip_id="clip-copy",
        new_element_ids=("element-v-copy", "element-a-copy"),
        start=Time.seconds(20),
    )

    assert copied.id == "clip-copy"
    assert copied.name == "Source Clip"
    assert copied.timeline_range == TimeRange(
        Time.seconds(20), Time.seconds(4)
    )
    assert [element.id for element in copied.elements] == [
        "element-v-copy",
        "element-a-copy",
    ]
    assert copied.primary_element_id == "element-v-copy"
    assert copied.metadata == source.metadata

    source_video = source.elements[0]
    copied_video = copied.elements[0]
    assert copied_video.source_range == source_video.source_range
    assert copied_video.clip_range == source_video.clip_range
    assert copied_video.conform is ConformPolicy.NEAREST_FRAME
    assert copied_video.asset_id == source_video.asset_id
    assert copied_video.stream_id == source_video.stream_id

    source_audio = source.elements[1]
    copied_audio = copied.elements[1]
    assert copied_audio.clip_range == source_audio.clip_range
    assert copied_audio.source_range == source_audio.source_range
    assert copied_audio.muted is True
    assert copied_audio.mix.level_db == Fraction(-6)
    assert copied_audio.mix.channels == (0, 1)

    assert copied.compositing is not None
    assert copied.compositing.transform == source.compositing.transform
    assert copied.compositing.opacity == source.compositing.opacity
    assert copied.compositing.blend_mode is ClipBlendMode.SCREEN
    assert copied.color == source.color

    assert len(copied.effects) == 1
    effect = copied.effects[0]
    assert effect.kind is ClipEffectKind.BLUR
    assert effect.params == source.effects[0].params
    assert effect.enabled is False
    assert effect.mask == source.effects[0].mask
    assert effect.id != "effect-1"
    assert source.effects[0].id == "effect-1"


def test_copy_clip_reidentifies_keyframes_and_keeps_hidden_points() -> None:
    source = _source_clip()
    copied = copy_clip(
        source,
        new_clip_id="clip-copy",
        new_element_ids=("element-v-copy", "element-a-copy"),
        start=source.timeline_range.start,
    )

    source_animation = source.compositing.animation
    copied_animation = copied.compositing.animation
    assert copied_animation is not None
    source_ids = {
        keyframe.id
        for parameter in AnimatableParameter
        if source_animation.track(parameter) is not None
        for keyframe in source_animation.track(parameter).keyframes
    }
    copied_ids = {
        keyframe.id
        for parameter in AnimatableParameter
        if copied_animation.track(parameter) is not None
        for keyframe in copied_animation.track(parameter).keyframes
    }
    assert len(copied_ids) == len(source_ids)
    assert copied_ids.isdisjoint(source_ids)

    source_opacity = source_animation.track(AnimatableParameter.OPACITY)
    copied_opacity = copied_animation.track(AnimatableParameter.OPACITY)
    assert copied_opacity.parameter is source_opacity.parameter
    assert [item.time for item in copied_opacity.keyframes] == [
        item.time for item in source_opacity.keyframes
    ]
    assert [item.interpolation for item in copied_opacity.keyframes] == [
        item.interpolation for item in source_opacity.keyframes
    ]
    # The keyframe at 6s stays hidden past the 4s Clip, never re-timed.
    assert copied_opacity.keyframes[0].time == Time.seconds(6)


def test_copy_clip_requires_new_identity_and_matching_element_count() -> None:
    source = _source_clip()
    _expect_error(
        ErrorCode.DUPLICATE_ID,
        lambda: copy_clip(
            source,
            new_clip_id=source.id,
            new_element_ids=("element-v-copy", "element-a-copy"),
            start=Time.zero(),
        ),
    )
    _expect_error(
        ErrorCode.INVALID_CLIP,
        lambda: copy_clip(
            source,
            new_clip_id="clip-copy",
            new_element_ids=("element-v-copy",),
            start=Time.zero(),
        ),
    )
    _expect_error(
        ErrorCode.DUPLICATE_ID,
        lambda: copy_clip(
            source,
            new_clip_id="clip-copy",
            new_element_ids=("element-v", "element-a-copy"),
            start=Time.zero(),
        ),
    )
    _expect_error(
        ErrorCode.INVALID_TIME,
        lambda: copy_clip(
            source,
            new_clip_id="clip-copy",
            new_element_ids=("element-v-copy", "element-a-copy"),
            start=Time.seconds(-1),
        ),
    )