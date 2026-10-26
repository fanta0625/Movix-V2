"""Focused tests for the v0.6 ``compositing`` closed mapping (Contract §4)."""

from __future__ import annotations

from copy import deepcopy
from fractions import Fraction

import pytest

from movix.core import (
    Clip,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    Time,
    TimeRange,
)
from movix.core._clip import AudioElement, VideoElement
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
)


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(element_id: str = "element-v") -> VideoElement:
    return VideoElement(
        element_id,
        "asset-1",
        "stream-v",
        TimeRange(_seconds(0), _seconds(4)),
        TimeRange(_seconds(0), _seconds(4)),
        ConformPolicy.NONE,
    )


def _audio(element_id: str = "element-a") -> AudioElement:
    return AudioElement(
        element_id,
        "asset-1",
        "stream-a",
        TimeRange(_seconds(0), _seconds(4)),
        TimeRange(_seconds(0), _seconds(4)),
        ConformPolicy.NONE,
    )


def _compositing() -> ClipCompositing:
    return ClipCompositing(
        transform=ClipTransform(
            position_x=Fraction(-3, 2),
            position_y=Fraction(5, 4),
            scale=Fraction(3, 2),
            rotation_degrees_cw=Fraction(45, 2),
            mirror_horizontal=True,
        ),
        opacity=Fraction(1, 3),
    )


def _video_clip() -> Clip:
    return Clip(
        "clip-a",
        "Shot",
        TimeRange(_seconds(0), _seconds(4)),
        (_video(),),
        primary_element_id="element-v",
        compositing=_compositing(),
    )


def _audio_clip() -> Clip:
    return Clip(
        "clip-a",
        "Shot",
        TimeRange(_seconds(0), _seconds(4)),
        (_audio(),),
        primary_element_id="element-a",
    )


def _expect_invalid(document: dict, path: str, code: ProjectFormatErrorCode) -> None:
    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is code
    assert error.value.path == path


def test_compositing_round_trips_all_fields_exactly() -> None:
    source = _video_clip()

    document = clip_document(source)
    restored = parse_clip(document, "clip")

    assert restored.compositing == _compositing()
    assert restored.compositing.transform.position_x == Fraction(-3, 2)
    assert restored.compositing.transform.rotation_degrees_cw == Fraction(45, 2)
    assert restored.compositing.transform.mirror_horizontal is True
    assert restored == source


def test_non_video_clip_document_has_no_compositing_field() -> None:
    document = clip_document(_audio_clip())

    assert "compositing" not in document


def test_v06_reader_rejects_missing_compositing_for_a_video_clip() -> None:
    document = clip_document(_video_clip())
    del document["compositing"]

    _expect_invalid(
        document, "clip.compositing", ProjectFormatErrorCode.MISSING_FIELD
    )


def test_v06_reader_rejects_compositing_without_a_video_element() -> None:
    document = clip_document(_audio_clip())
    document["compositing"] = clip_document(_video_clip())["compositing"]

    _expect_invalid(
        document, "clip.compositing", ProjectFormatErrorCode.INVALID_FIELD
    )


def test_v06_reader_rejects_unknown_blend_mode() -> None:
    document = clip_document(_video_clip())
    document["compositing"]["blend_mode"] = "color_dodge"  # type: ignore[index]

    _expect_invalid(
        document, "clip.compositing.blend_mode", ProjectFormatErrorCode.INVALID_FIELD
    )


def test_v06_reader_rejects_non_canonical_rational() -> None:
    document = clip_document(_video_clip())
    document["compositing"]["opacity"] = {  # type: ignore[index]
        "numerator": 2,
        "denominator": 4,
    }

    _expect_invalid(
        document, "clip.compositing.opacity", ProjectFormatErrorCode.INVALID_FIELD
    )


@pytest.mark.parametrize(
    ("path", "value"),
    (
        (
            "position_x",
            {"numerator": 100_001, "denominator": 1},
        ),
        (
            "scale",
            {"numerator": 101, "denominator": 1},
        ),
        (
            "scale",
            {"numerator": 0, "denominator": 1},
        ),
        (
            "rotation_degrees_cw",
            {"numerator": 360, "denominator": 1},
        ),
    ),
)
def test_v06_reader_rejects_out_of_range_transform_fields(
    path: str, value: dict[str, int]
) -> None:
    document = clip_document(_video_clip())
    document["compositing"]["transform"][path] = value  # type: ignore[index]

    _expect_invalid(
        document,
        f"clip.compositing.transform.{path}",
        ProjectFormatErrorCode.INVALID_FIELD,
    )


def test_v06_reader_rejects_out_of_range_opacity() -> None:
    document = clip_document(_video_clip())
    document["compositing"]["opacity"] = {  # type: ignore[index]
        "numerator": 3,
        "denominator": 2,
    }

    _expect_invalid(
        document, "clip.compositing.opacity", ProjectFormatErrorCode.INVALID_FIELD
    )


def test_v06_reader_rejects_unknown_compositing_field() -> None:
    document = clip_document(_video_clip())
    document["compositing"]["effect_stack"] = []  # type: ignore[index]

    _expect_invalid(
        document,
        "clip.compositing.effect_stack",
        ProjectFormatErrorCode.UNKNOWN_FIELD,
    )


def test_v06_reader_rejects_missing_transform_field() -> None:
    document = clip_document(_video_clip())
    del document["compositing"]["transform"]["scale"]  # type: ignore[index]

    _expect_invalid(
        document,
        "clip.compositing.transform.scale",
        ProjectFormatErrorCode.MISSING_FIELD,
    )


def test_v06_reader_rejects_non_fraction_value() -> None:
    document = clip_document(_video_clip())
    document["compositing"]["opacity"] = 0.5  # type: ignore[index]

    _expect_invalid(
        document, "clip.compositing.opacity", ProjectFormatErrorCode.INVALID_FIELD
    )


def test_writer_does_not_emit_duplicate_or_derived_fields() -> None:
    document = clip_document(_video_clip())
    compositing = document["compositing"]

    assert set(compositing) == {"transform", "opacity", "blend_mode"}
    assert set(compositing["transform"]) == {  # type: ignore[index]
        "position_x",
        "position_y",
        "scale",
        "rotation_degrees_cw",
        "mirror_horizontal",
    }
    assert compositing["transform"]["mirror_horizontal"] is True  # type: ignore[index]
    # A deep copy that only differs in a nested compositing value must not
    # round-trip to the original (canonical value equality).
    mutated = deepcopy(document)
    mutated["compositing"]["opacity"] = {"numerator": 1, "denominator": 2}  # type: ignore[index]
    assert parse_clip(mutated, "clip").compositing != _compositing()
    assert parse_clip(mutated, "clip").compositing.opacity == Fraction(1, 2)

def test_mirror_omission_reads_as_the_unmirrored_identity() -> None:
    """An additive canonical omission is one value, not a compatibility path."""

    document = clip_document(_video_clip())
    del document["compositing"]["transform"]["mirror_horizontal"]  # type: ignore[index]

    restored = parse_clip(document, "clip")

    assert restored.compositing is not None
    assert restored.compositing.transform.mirror_horizontal is False


@pytest.mark.parametrize("value", ("true", 1, None, ["no"]))
def test_reader_rejects_non_boolean_mirror(value: object) -> None:
    document = clip_document(_video_clip())
    transform = document["compositing"]["transform"]  # type: ignore[index]
    transform["mirror_horizontal"] = value

    _expect_invalid(
        document,
        "clip.compositing.transform.mirror_horizontal",
        ProjectFormatErrorCode.INVALID_FIELD,
    )
