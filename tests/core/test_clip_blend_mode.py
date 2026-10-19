"""Clip-owned blend mode: closed tokens, codec round-trip and propagation.

Owner: ``movix.core``. The blend mode stays a fixed Clip-owned value next to
Transform and Opacity; it is never an effect-stack entry and an unknown token is
rejected instead of falling back to Normal (Effects Contract §3.2/§4).
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    Clip,
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
)
from movix.core._clip import AudioElement, VideoElement
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._clip_edit import split_clip
from movix.core._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
)


def _video(element_id: str = "element-v") -> VideoElement:
    return VideoElement(
        element_id,
        "asset-1",
        "stream-v",
        TimeRange(Time.seconds(0), Time.seconds(4)),
        TimeRange(Time.seconds(0), Time.seconds(4)),
        ConformPolicy.NONE,
    )


def _clip(mode: ClipBlendMode = ClipBlendMode.NORMAL) -> Clip:
    return Clip(
        "clip-a",
        "Shot",
        TimeRange(Time.seconds(0), Time.seconds(4)),
        (_video(),),
        primary_element_id="element-v",
        compositing=ClipCompositing(
            transform=ClipTransform(position_x=Fraction(3, 2)),
            opacity=Fraction(2, 3),
            blend_mode=mode,
        ),
    )


@pytest.mark.parametrize("mode", tuple(ClipBlendMode))
def test_codec_round_trips_each_blend_token(mode: ClipBlendMode) -> None:
    source = _clip(mode)
    document = clip_document(source)
    assert document["compositing"]["blend_mode"] == mode.value  # type: ignore[index]

    restored = parse_clip(document, "clip")

    assert restored == source
    assert restored.compositing is not None
    assert restored.compositing.blend_mode is mode


@pytest.mark.parametrize("token", ["color_dodge", "NORMAL", "", None, 1])
def test_reader_rejects_unknown_or_wrong_type_blend_tokens(token: object) -> None:
    document = clip_document(_clip(ClipBlendMode.OVERLAY))
    document["compositing"]["blend_mode"] = token  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD
    assert error.value.path == "clip.compositing.blend_mode"


def test_core_rejects_a_non_token_blend_mode() -> None:
    with pytest.raises(CoreError) as error:
        ClipCompositing(blend_mode="multiply")  # type: ignore[arg-type]

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == "invalid_clip_compositing"


def test_split_copies_blend_mode_to_both_sides() -> None:
    source = _clip(ClipBlendMode.SCREEN)

    left, right = split_clip(
        source,
        Time.seconds(2),
        new_clip_id="clip-b",
        new_element_ids=("element-v-right",),
    )

    assert left.compositing is not None
    assert right.compositing is not None
    assert left.compositing.blend_mode is ClipBlendMode.SCREEN
    assert right.compositing.blend_mode is ClipBlendMode.SCREEN
    assert left.compositing.opacity == right.compositing.opacity == Fraction(2, 3)
    assert left.compositing.transform == right.compositing.transform


def test_clip_without_video_never_carries_blend_state() -> None:
    audio = AudioElement(
        "element-a",
        "asset-1",
        "stream-a",
        TimeRange(Time.seconds(0), Time.seconds(1)),
        TimeRange(Time.seconds(0), Time.seconds(1)),
        ConformPolicy.NONE,
    )
    with pytest.raises(CoreError) as error:
        Clip(
            "clip-audio",
            "Audio",
            TimeRange(Time.seconds(0), Time.seconds(1)),
            (audio,),
            primary_element_id="element-a",
            compositing=ClipCompositing(blend_mode=ClipBlendMode.MULTIPLY),
        )

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == "invalid_clip_compositing"
