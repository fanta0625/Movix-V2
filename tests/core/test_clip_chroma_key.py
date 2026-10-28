"""Core ownership and codec rules of the explicit non-AI chroma key.

The chroma key is a normal entry of the one ordered Clip effect stack
(Effects / Compositing Contract §3.6): Core owns the exact background color,
the tolerance band and its identity, never a pixel result. These tests pin the
closed value rules, the kind/parameter pairing and the single persistent codec
so an unsupported key can never be guessed into a legal one.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ChromaKeyEffectParams,
    Clip,
    ClipCompositing,
    ClipEffect,
    ClipEffectKind,
    ConformPolicy,
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
    default_effect_params,
)
from movix.core._clip import VideoElement
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._project_document_fields import ProjectFormatError


def _video(identifier: str = "video-1") -> VideoElement:
    return VideoElement(
        identifier,
        "asset-1",
        "video-0",
        TimeRange(Time.seconds(3), Time.seconds(2)),
        TimeRange(Time.zero(), Time.seconds(2)),
        ConformPolicy.NONE,
    )


def _clip(*effects: ClipEffect) -> Clip:
    values = (_video(),)
    return Clip(
        "clip-1",
        "Clip",
        TimeRange(Time.zero(), Time.seconds(2)),
        values,
        primary_element_id=values[0].id,
        compositing=ClipCompositing(),
        effects=effects,
    )


def _key(**kwargs) -> ClipEffect:
    return ClipEffect(
        "effect-key",
        ClipEffectKind.CHROMA_KEY,
        ChromaKeyEffectParams(**kwargs),
    )


def test_default_key_is_the_documented_green_screen_value() -> None:
    assert default_effect_params(ClipEffectKind.CHROMA_KEY) == (
        ChromaKeyEffectParams()
    )
    assert ChromaKeyEffectParams() == ChromaKeyEffectParams(
        key_red=Fraction(0),
        key_green=Fraction(1),
        key_blue=Fraction(0),
        similarity=Fraction(2, 5),
        feather=Fraction(1, 10),
    )


@pytest.mark.parametrize(
    "field_name",
    ["key_red", "key_green", "key_blue", "similarity", "feather"],
)
def test_key_parameters_are_closed_unit_fractions(field_name: str) -> None:
    ChromaKeyEffectParams(**{field_name: Fraction(0)})
    ChromaKeyEffectParams(**{field_name: Fraction(1)})
    for illegal in (Fraction(-1, 100), Fraction(101, 100)):
        with pytest.raises(CoreError) as error:
            ChromaKeyEffectParams(**{field_name: illegal})
        assert error.value.code is ErrorCode.INVALID_CLIP
    for illegal in (0.5, True, 1):
        with pytest.raises(CoreError):
            ChromaKeyEffectParams(**{field_name: illegal})


def test_key_is_a_normal_entry_of_the_single_effect_stack() -> None:
    effect = ClipEffect.default("effect-key", ClipEffectKind.CHROMA_KEY)
    assert effect.kind is ClipEffectKind.CHROMA_KEY
    assert isinstance(effect.params, ChromaKeyEffectParams)
    assert effect.enabled is True
    assert effect.mask is None
    assert effect.supports_mask is False
    # The stack keeps its order contract: the key is neither Transform,
    # Opacity, blend mode nor a second compositing owner.
    assert effect.active_at(Time.zero()) is True


def test_kind_and_parameter_type_must_match() -> None:
    with pytest.raises(CoreError):
        ClipEffect(
            "effect-key",
            ClipEffectKind.BLUR,
            ChromaKeyEffectParams(),  # type: ignore[arg-type]
        )


def test_codec_round_trips_one_key_entry() -> None:
    clip = _clip(
        _key(
            key_red=Fraction(1, 4),
            key_green=Fraction(3, 4),
            key_blue=Fraction(0),
            similarity=Fraction(1, 3),
            feather=Fraction(1, 20),
        )
    )
    document = clip_document(clip)
    params = document["effects"][0]["params"]
    assert params == {
        "key_red": {"numerator": 1, "denominator": 4},
        "key_green": {"numerator": 3, "denominator": 4},
        "key_blue": {"numerator": 0, "denominator": 1},
        "similarity": {"numerator": 1, "denominator": 3},
        "feather": {"numerator": 1, "denominator": 20},
    }
    assert parse_clip(document, "clip") == clip


@pytest.mark.parametrize(
    "mutation",
    [
        {"similarity": {"numerator": 3, "denominator": 2}},
        {"feather": {"numerator": -1, "denominator": 3}},
        {"key_green": {"numerator": 5, "denominator": 4}},
    ],
)
def test_codec_rejects_out_of_range_key_values(mutation) -> None:
    document = clip_document(_clip(_key()))
    document["effects"][0]["params"].update(mutation)
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")


def test_codec_rejects_missing_extra_and_mask_fields_on_a_key() -> None:
    document = clip_document(_clip(_key()))
    del document["effects"][0]["params"]["feather"]
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")

    document = clip_document(_clip(_key()))
    document["effects"][0]["params"]["threshold"] = {
        "numerator": 1,
        "denominator": 2,
    }
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")

    document = clip_document(_clip(_key()))
    document["effects"][0]["mask"] = {
        "shape": "rectangle",
        "center_x": {"numerator": 1, "denominator": 2},
        "center_y": {"numerator": 1, "denominator": 2},
        "width": {"numerator": 1, "denominator": 2},
        "height": {"numerator": 1, "denominator": 2},
        "feather": {"numerator": 0, "denominator": 1},
        "invert": False,
    }
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")


def test_unknown_kind_is_still_never_guessed() -> None:
    document = clip_document(_clip(_key()))
    document["effects"][0]["kind"] = "chroma-key"
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")
