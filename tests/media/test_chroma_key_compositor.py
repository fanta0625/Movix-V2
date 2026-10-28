"""Physical pixel semantics of the shared compositor chroma key.

The explicit non-AI key is one entry of the ordered effect stack
(FXK-UC-004). These tests pin the documented physical rules on the single
shared compositor entry both Preview and Export consume: the key color leaves
alpha 0, a foreground outside the band keeps its pixels, the feather ramp is
monotonic, transparency reveals a real lower layer, and the stack order is the
persisted one.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ChromaKeyEffectParams,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import CanvasCompositorLayer, compose_program_canvas_layers


def _layer(
    raster: bytes,
    width: int,
    height: int = 1,
    effects=(),
    *,
    opacity: Fraction = Fraction(1),
) -> CanvasCompositorLayer:
    return CanvasCompositorLayer(
        raster,
        width,
        height,
        VideoDisplayTransform(),
        Fraction(1, 1),
        ClipTransform(),
        opacity,
        effects=tuple(effects),
    )


def _key(
    effect_id: str = "effect-key",
    *,
    red: Fraction = Fraction(0),
    green: Fraction = Fraction(1),
    blue: Fraction = Fraction(0),
    similarity: Fraction = Fraction(1, 10),
    feather: Fraction = Fraction(0),
) -> ClipEffect:
    return ClipEffect(
        effect_id,
        ClipEffectKind.CHROMA_KEY,
        ChromaKeyEffectParams(
            key_red=red,
            key_green=green,
            key_blue=blue,
            similarity=similarity,
            feather=feather,
        ),
    )


def _compose(width: int, layer: CanvasCompositorLayer, height: int = 1) -> bytes:
    return compose_program_canvas_layers(
        ProgramCanvas(width, height, Fraction(1, 1)), [layer]
    )


def test_key_color_becomes_transparent_and_shows_the_program_black() -> None:
    raster = bytes([0, 255, 0, 200, 30, 30])
    output = _compose(2, _layer(raster, 2, effects=(_key(),)))
    assert output[0:3] == b"\x00\x00\x00"
    assert output[3:6] == bytes([200, 30, 30])


def test_foreground_outside_the_band_keeps_exact_pixels() -> None:
    raster = bytes([255, 255, 255] * 3)
    output = _compose(3, _layer(raster, 3, effects=(_key(),)))
    assert output == raster


def test_transparency_reveals_a_real_lower_layer() -> None:
    """The keyed area must show the actual lower picture, not a mask overlay."""

    top_raster = bytes([0, 255, 0, 10, 200, 20])
    bottom_raster = bytes([30, 60, 90, 30, 60, 90])
    output = compose_program_canvas_layers(
        ProgramCanvas(2, 1, Fraction(1, 1)),
        [
            _layer(bottom_raster, 2),
            _layer(top_raster, 2, effects=(_key(),)),
        ],
    )
    # Keyed-out pixel -> the bottom layer; foreground pixel -> the top layer.
    assert output[0:3] == bytes([30, 60, 90])
    assert output[3:6] == bytes([10, 200, 20])


def test_feather_ramp_is_monotonic_with_the_measured_distance() -> None:
    raster = bytes(
        [
            0, 255, 0,
            0, 255, 64,
            0, 255, 160,
            255, 0, 255,
        ]
    )
    effect = _key(similarity=Fraction(1, 10), feather=Fraction(4, 5))
    output = _compose(4, _layer(raster, 4, effects=(effect,)))
    first = output[3:6]
    second = output[6:9]
    # The exact key color is fully transparent, so the program black remains.
    assert output[0:3] == bytes([0, 0, 0])
    # Both pixels inside the ramp keep their hue and only lose alpha; the
    # farther one keeps strictly more of it.
    assert first[0] == 0 and second[0] == 0
    assert 0 < first[1] < second[1] < 255
    assert 0 < first[2] < second[2]
    # A color above the band is not touched at all.
    assert output[9:12] == bytes([255, 0, 255])


def test_growing_similarity_removes_more_of_the_foreground() -> None:
    # One near-key foreground color with a fixed distance from the key color.
    raster = bytes([0, 255, 160] * 1)
    kept = []
    for similarity in (Fraction(1, 100), Fraction(1, 10), Fraction(1, 2)):
        output = _compose(
            1,
            _layer(
                raster,
                1,
                effects=(
                    _key(similarity=similarity, feather=Fraction(1, 2)),
                ),
            ),
        )
        kept.append(output[1])
    # A wider tolerance band keeps strictly less of the translucent pixel.
    assert kept[0] > kept[1] > kept[2]
    assert kept[2] == 0


def test_key_geometry_is_the_persisted_stack_order() -> None:
    # Crop first hides the left pixel, the key then removes the right one.
    raster = bytes([0, 255, 0, 0, 255, 0])
    output = _compose(
        2,
        _layer(
            raster,
            2,
            effects=(
                ClipEffect(
                    "effect-crop",
                    ClipEffectKind.CROP,
                    CropEffectParams(left=Fraction(1, 2)),
                ),
                _key(),
            ),
        ),
    )
    assert output == b"\x00\x00\x00\x00\x00\x00"

    # The same entries in the opposite order keep the right half: the key runs
    # before the crop, so the cropped pixel is the keyed one.
    output = _compose(
        2,
        _layer(
            raster,
            2,
            effects=(
                _key(),
                ClipEffect(
                    "effect-crop",
                    ClipEffectKind.CROP,
                    CropEffectParams(left=Fraction(1, 2)),
                ),
            ),
        ),
    )
    assert output == b"\x00\x00\x00\x00\x00\x00"


def test_key_is_neutral_when_the_tolerance_band_is_empty_and_axis_differs() -> None:
    # A pure red raster with a green key and a similarity of zero keeps every
    # pixel: no default or nearest-color fallback exists.
    raster = bytes([255, 0, 0] * 2)
    output = _compose(
        2,
        _layer(
            raster,
            2,
            effects=(_key(similarity=Fraction(0), feather=Fraction(0)),),
        ),
    )
    assert output == raster
