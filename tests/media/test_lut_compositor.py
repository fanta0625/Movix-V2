"""Creative LUT stage in the single shared Program compositor.

Owner: ``movix.media``. The LUT runs inside the one native compositor that both
Program Preview and Export call, after the Clip basic grade and before the
effect stack. Expected values are hand-computed in this file; the production
parser/encoder only carries the grid.
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest

from movix.core import (
    ClipColorAdjustments,
    ClipCreativeLut,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import (
    CanvasCompositorLayer,
    LutLibrary,
    compose_program_canvas_layers,
    parse_cube_lut,
    resolve_creative_lut,
)

#: out = (0.5 * r, g, 1 - b), affine per channel so trilinear interpolation is
#: exact. The oracle below is this formula, not the production parser.
MAPPING_ROWS = (
    "0.0 0.0 1.0",
    "0.5 0.0 1.0",
    "0.0 1.0 1.0",
    "0.5 1.0 1.0",
    "0.0 0.0 0.0",
    "0.5 0.0 0.0",
    "0.0 1.0 0.0",
    "0.5 1.0 0.0",
)
IDENTITY_ROWS = (
    "0.0 0.0 0.0",
    "1.0 0.0 0.0",
    "0.0 1.0 0.0",
    "1.0 1.0 0.0",
    "0.0 0.0 1.0",
    "1.0 0.0 1.0",
    "0.0 1.0 1.0",
    "1.0 1.0 1.0",
)


def _cube(rows) -> bytes:
    return (
        'TITLE "Mapping"\n'
        "LUT_3D_SIZE 2\n"
        + "\n".join(rows)
        + "\n"
    ).encode("utf-8")


def _library(tmp_path: Path, rows) -> tuple[LutLibrary, bytes]:
    raw = _cube(rows)
    root = tmp_path / "luts"
    root.mkdir(parents=True, exist_ok=True)
    (root / "mapping.cube").write_bytes(raw)
    return LutLibrary([root]), raw


def _reference(raw: bytes, intensity: Fraction) -> ClipCreativeLut:
    return ClipCreativeLut(
        lut_id="sha256:" + sha256(raw).hexdigest(),
        name="Mapping",
        size=2,
        intensity=intensity,
    )


def _compose(
    library: LutLibrary,
    reference: ClipCreativeLut,
    pixels: bytes,
    *,
    width: int = 1,
    height: int = 1,
    color: ClipColorAdjustments | None = None,
    effects: tuple[ClipEffect, ...] = (),
) -> list[int]:
    resolved = resolve_creative_lut(reference, library)
    layer = CanvasCompositorLayer(
        pixels,
        width,
        height,
        VideoDisplayTransform(),
        Fraction(1),
        ClipTransform(),
        Fraction(1),
        effects=effects,
        color=color or ClipColorAdjustments(),
        lut=resolved,
    )
    payload = compose_program_canvas_layers(
        ProgramCanvas(width, height, Fraction(1)), (layer,)
    )
    return list(payload)


def test_identity_lut_is_byte_exact_at_full_intensity(tmp_path: Path) -> None:
    library, raw = _library(tmp_path, IDENTITY_ROWS)
    pixels = bytes((0, 0, 0, 17, 200, 33, 255, 128, 1, 9, 250, 77))

    assert _compose(
        library, _reference(raw, Fraction(1)), pixels, width=4
    ) == list(pixels)


@pytest.mark.parametrize(
    "intensity, expected",
    (
        (Fraction(0), (200, 100, 40)),
        (Fraction(1, 2), (150, 100, 128)),
        (Fraction(1), (100, 100, 215)),
    ),
)
def test_known_mapping_and_intensity_blend(
    tmp_path: Path, intensity: Fraction, expected: tuple[int, int, int]
) -> None:
    library, raw = _library(tmp_path, MAPPING_ROWS)

    # Oracle: 0.5*200=100, g=100, 1-40/255 -> 215/255.
    assert _compose(
        library, _reference(raw, intensity), bytes((200, 100, 40))
    ) == list(expected)


def test_zero_intensity_keeps_the_raster_byte_exact(tmp_path: Path) -> None:
    """A zero intensity is the documented identity of the LUT stage."""

    library, raw = _library(tmp_path, MAPPING_ROWS)
    pixels = bytes((10, 20, 30, 40, 50, 60))

    assert _compose(
        library, _reference(raw, Fraction(0)), pixels, width=2
    ) == list(pixels)


def test_lut_runs_after_the_basic_grade(tmp_path: Path) -> None:
    library, raw = _library(tmp_path, IDENTITY_ROWS)
    grade = ClipColorAdjustments(exposure_stops=Fraction(1))
    pixels = bytes((64, 64, 64))

    graded_only = _compose(
        library, _reference(raw, Fraction(1)), pixels, color=grade
    )
    # The identity LUT must not change a graded pixel at all.
    assert graded_only == _compose(
        library,
        _reference(raw, Fraction(0)),
        pixels,
        color=grade,
    )
    # +1 stop doubles linear light through the BT.709 EOTF and back:
    #   e = 64/255 = 0.2510 > 0.081  ->  L = ((e+0.099)/1.099)^(1/0.45)
    #   L*2 = 0.14957 > 0.018       ->  e' = 1.099*L^0.45 - 0.099 = 0.37957
    #   round(0.37957*255) = 97
    encoded = 64 / 255
    linear = ((encoded + 0.099) / 1.099) ** (1 / 0.45)
    restored = 1.099 * (linear * 2) ** 0.45 - 0.099
    expected = int(restored * 255 + 0.5)
    assert expected == 97
    assert graded_only == [expected, expected, expected]


def test_lut_runs_before_the_effect_stack(tmp_path: Path) -> None:
    library, raw = _library(tmp_path, MAPPING_ROWS)
    crop = ClipEffect(
        id="crop-1",
        kind=ClipEffectKind.CROP,
        params=CropEffectParams(
            left=Fraction(1, 2),
            top=Fraction(0),
            right=Fraction(0),
            bottom=Fraction(0),
        ),
        enabled=True,
    )
    pixels = bytes((200, 100, 40, 200, 100, 40))

    composed = _compose(
        library,
        _reference(raw, Fraction(1)),
        pixels,
        width=2,
        effects=(crop,),
    )

    # Crop keeps the right half; the LUT already mapped both pixels and the
    # cropped-out left pixel stays canonical black on the canvas.
    assert composed == [0, 0, 0, 100, 100, 215]
