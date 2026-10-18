"""Physical pixel semantics of the shared compositor effect stack."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    BlurEffectParams,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    ProgramCanvas,
    SharpenEffectParams,
    VideoDisplayTransform,
)
from movix.media import CanvasCompositorLayer, compose_program_canvas_layers


def _canvas(width: int, height: int = 1) -> ProgramCanvas:
    return ProgramCanvas(width, height, Fraction(1, 1))


def _layer(raster: bytes, width: int, height: int = 1, effects=()):
    return CanvasCompositorLayer(
        raster,
        width,
        height,
        VideoDisplayTransform(),
        Fraction(1, 1),
        ClipTransform(),
        Fraction(1),
        effects=tuple(effects),
    )


def _compose(width: int, raster: bytes, effects=(), height: int = 1) -> bytes:
    return compose_program_canvas_layers(
        _canvas(width, height),
        [_layer(raster, width, height, effects)],
    )


def _crop(**kwargs) -> ClipEffect:
    return ClipEffect("crop", ClipEffectKind.CROP, CropEffectParams(**kwargs))


def _blur(radius=1, mask=None) -> ClipEffect:
    return ClipEffect(
        "blur",
        ClipEffectKind.BLUR,
        BlurEffectParams(Fraction(radius)),
        mask=mask,
    )


def _sharpen(amount=1) -> ClipEffect:
    return ClipEffect(
        "sharpen",
        ClipEffectKind.SHARPEN,
        SharpenEffectParams(Fraction(amount)),
    )


def test_neutral_stack_is_byte_identical() -> None:
    raster = bytes([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])
    assert _compose(4, raster, (_crop(), _blur(0), _sharpen(0))) == raster


def test_crop_turns_outside_pixels_transparent() -> None:
    raster = bytes([255, 0, 0] * 4)
    output = _compose(4, raster, (_crop(left=Fraction(1, 2)),))
    assert output[:6] == b"\x00" * 6
    assert output[6:] == bytes([255, 0, 0, 255, 0, 0])


def test_blur_softens_a_hard_edge() -> None:
    raster = bytes([0, 0, 0] * 2 + [255, 255, 255] * 2)
    output = _compose(4, raster, (_blur(1),))
    assert output != raster
    assert 0 < output[3 * 1] < 255
    assert 0 < output[3 * 2] < 255


def test_sharpen_increases_a_local_edge_contrast() -> None:
    gray = [100, 100, 100, 100, 160, 100, 100, 100, 100]
    raster = bytes(value for value in gray for _ in range(3))
    output = _compose(3, raster, (_sharpen(1),), height=3)
    center = output[(1 * 3 + 1) * 3]
    assert center > 160


def test_reorder_changes_the_physical_result() -> None:
    raster = bytes([255, 0, 0] * 3 + [0, 0, 255] * 3)
    crop_then_blur = _compose(
        6, raster, (_crop(left=Fraction(1, 2)), _blur(1))
    )
    blur_then_crop = _compose(
        6, raster, (_blur(1), _crop(left=Fraction(1, 2)))
    )
    assert crop_then_blur != blur_then_crop
    # Crop applied last keeps the cropped edge fully covered; crop first lets
    # the blur bleed transparency into that edge.
    assert blur_then_crop[3 * 3] > crop_then_blur[3 * 3]


def test_mask_restricts_a_blur_to_its_region() -> None:
    raster = bytes([0, 0, 0] * 2 + [255, 255, 255] * 2)
    mask = EffectMask(
        EffectMaskShape.RECTANGLE,
        center_x=Fraction(1, 4),
        center_y=Fraction(1, 2),
        width=Fraction(1, 2),
        height=Fraction(1),
    )
    masked = _compose(4, raster, (_blur(1, mask),))
    unmasked = _compose(4, raster, (_blur(1),))
    assert masked != unmasked
    # The right half is outside the mask, so the effect is not applied there.
    assert masked[3 * 2 :] == raster[3 * 2 :]


def test_rectangle_ellipse_feather_and_invert_are_distinct() -> None:
    values = [
        100, 40, 80, 110, 140,
        170, 200, 225, 240, 250,
        80, 120, 160, 200, 240,
        20, 60, 100, 140, 180,
        0, 50, 100, 150, 200,
    ]
    base = bytes(value for value in values for _ in range(3))
    rectangle = EffectMask(
        EffectMaskShape.RECTANGLE,
        width=Fraction(1),
        height=Fraction(1),
        feather=Fraction(0),
    )
    ellipse = EffectMask(
        EffectMaskShape.ELLIPSE,
        width=Fraction(1),
        height=Fraction(1),
        feather=Fraction(0),
    )
    feathered = EffectMask(
        EffectMaskShape.ELLIPSE,
        width=Fraction(1),
        height=Fraction(1),
        feather=Fraction(1, 2),
    )
    inverted = EffectMask(
        EffectMaskShape.ELLIPSE,
        width=Fraction(1),
        height=Fraction(1),
        feather=Fraction(0),
        invert=True,
    )
    rectangle_out = _compose(5, base, (_with_mask(rectangle),), height=5)
    ellipse_out = _compose(5, base, (_with_mask(ellipse),), height=5)
    feathered_out = _compose(5, base, (_with_mask(feathered),), height=5)
    inverted_out = _compose(5, base, (_with_mask(inverted),), height=5)
    assert rectangle_out != ellipse_out
    assert ellipse_out != feathered_out
    assert ellipse_out != inverted_out
    # The top-left pixel is inside the full rectangle but outside the inscribed
    # ellipse, so the rectangle changes it while the ellipse keeps the original.
    corner = 0
    assert rectangle_out[corner] != base[corner]
    assert ellipse_out[corner] == base[corner]
    assert inverted_out[corner] != base[corner]


def _with_mask(mask: EffectMask) -> ClipEffect:
    return ClipEffect(
        "sharpen-mask",
        ClipEffectKind.SHARPEN,
        SharpenEffectParams(Fraction(1)),
        mask=mask,
    )

def test_effect_stack_runs_after_display_transform_before_clip_transform() -> None:
    # 1x2 source: top black, bottom white. A 90 degree Core display transform
    # makes it 2x1 (left white, right black); cropping the left half therefore
    # keeps the black right half. Cropping before the display transform would
    # have removed the top (black) row and kept white.
    layer = CanvasCompositorLayer(
        bytes([0, 0, 0, 255, 255, 255]),
        1,
        2,
        VideoDisplayTransform(rotation_degrees_cw=90),
        Fraction(1, 1),
        ClipTransform(),
        Fraction(1),
        effects=(
            ClipEffect(
                "crop",
                ClipEffectKind.CROP,
                CropEffectParams(left=Fraction(1, 2)),
            ),
        ),
    )
    output = compose_program_canvas_layers(_canvas(2, 1), [layer])
    assert output == bytes(6)
