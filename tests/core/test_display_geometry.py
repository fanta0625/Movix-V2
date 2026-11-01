"""Core source/canvas display geometry and frame-size scale.

Owner: ``movix.core``. These tests pin the exact conversions the placement
default and the explicit fit/fill operations share with the shared compositor:
display orientation first, source pixel aspect ratio once, square-pixel canvas
display grid, and exact ``Fraction`` scales.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    Asset,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    StreamKind,
    Time,
    VideoDisplayTransform,
    VideoStream,
    canvas_display_extent,
    frame_fill_scale,
    frame_fit_scale,
    source_display_extent,
    video_source_display_extent,
)
from tests.core.support import video_baseline_for

_IDENTITY = VideoDisplayTransform()


def _canvas(
    width: int = 1_920,
    height: int = 1_080,
    par: Fraction = Fraction(1, 1),
) -> ProgramCanvas:
    return ProgramCanvas(width, height, par)


def _asset(
    *,
    width: int | None = 1_920,
    height: int | None = 1_080,
    par: Fraction | None = Fraction(1, 1),
    rotation: int = 0,
    baseline: bool = True,
    binding: bool = True,
) -> tuple[Asset, VideoStream]:
    stream = VideoStream(
        "video-stream",
        Time.seconds(4),
        frame_rate=FrameRate(25),
        display_transform=VideoDisplayTransform(rotation_degrees_cw=rotation),
        binding=(
            ContainerStreamBinding(0, StreamKind.VIDEO, 1) if binding else None
        ),
    )
    asset = Asset(
        "asset",
        "Camera",
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/media/camera.mp4"),
        (stream,),
        expected_media_baseline=(
            video_baseline_for(
                duration=Time.seconds(4),
                frame_rate=FrameRate(25),
                width=width or 1,
                height=height or 1,
                pixel_aspect_ratio=par or Fraction(1, 1),
                display_transform=VideoDisplayTransform(
                    rotation_degrees_cw=rotation
                ),
            )
            if baseline
            else None
        ),
    )
    return asset, stream


def test_square_pixels_pass_the_coded_raster_through() -> None:
    assert source_display_extent(1_920, 1_080, Fraction(1), _IDENTITY) == (
        Fraction(1_920),
        Fraction(1_080),
    )


def test_source_par_scales_the_display_axis_exactly_once() -> None:
    assert source_display_extent(1_920, 1_080, Fraction(2), _IDENTITY) == (
        Fraction(3_840),
        Fraction(1_080),
    )
    assert source_display_extent(
        720, 576, Fraction(16, 15), _IDENTITY
    ) == (Fraction(768), Fraction(576))


@pytest.mark.parametrize("rotation", [90, 270])
def test_quarter_turn_swaps_the_raster_axes(rotation: int) -> None:
    # The display transform runs first, so the PAR applies to the pre-rotation
    # horizontal axis, which is the display height after the turn.
    assert source_display_extent(
        1_920,
        1_080,
        Fraction(1),
        VideoDisplayTransform(rotation_degrees_cw=rotation),
    ) == (Fraction(1_080), Fraction(1_920))
    assert source_display_extent(
        1_920,
        1_080,
        Fraction(2),
        VideoDisplayTransform(rotation_degrees_cw=rotation),
    ) == (Fraction(1_080), Fraction(3_840))


def test_half_turn_keeps_the_raster_axes() -> None:
    assert source_display_extent(
        1_920,
        1_080,
        Fraction(1),
        VideoDisplayTransform(rotation_degrees_cw=180),
    ) == (Fraction(1_920), Fraction(1_080))


def test_canvas_display_extent_applies_the_canvas_par() -> None:
    assert canvas_display_extent(_canvas()) == (
        Fraction(1_920),
        Fraction(1_080),
    )
    assert canvas_display_extent(_canvas(par=Fraction(4, 3))) == (
        Fraction(2_560),
        Fraction(1_080),
    )


def test_fit_and_fill_scale_are_exact_for_every_aspect_relation() -> None:
    canvas = _canvas()
    # Wider than the canvas: the height ratio limits FIT to 11.25, while FILL
    # keeps the width ratio 12 and crops the overflow.
    wide = (Fraction(160), Fraction(96))
    assert frame_fit_scale(canvas, wide) == Fraction(45, 4)
    assert frame_fill_scale(canvas, wide) == Fraction(12)
    # Taller than the canvas: FIT is limited by the height, FILL by the width.
    tall = (Fraction(1_080), Fraction(1_920))
    assert frame_fit_scale(canvas, tall) == Fraction(9, 16)
    assert frame_fill_scale(canvas, tall) == Fraction(16, 9)
    # Same aspect: both are exactly 1 and nothing is fitted or cropped.
    same = (Fraction(3_840), Fraction(2_160))
    assert frame_fit_scale(canvas, same) == Fraction(1, 2)
    assert frame_fill_scale(canvas, same) == Fraction(1, 2)


def test_fit_scales_small_sources_up_and_large_sources_down() -> None:
    canvas = _canvas()
    assert frame_fit_scale(canvas, (Fraction(640), Fraction(360))) == 3
    assert frame_fit_scale(canvas, (Fraction(3_840), Fraction(2_160))) == (
        Fraction(1, 2)
    )
    # A 16:9 source in a 16:9 canvas is exactly the identity.
    assert frame_fit_scale(canvas, (Fraction(1_280), Fraction(720))) == (
        Fraction(3, 2)
    )


@pytest.mark.parametrize(
    "source",
    [(Fraction(0), Fraction(96)), (Fraction(160), Fraction(-1))],
)
def test_non_positive_source_extent_is_rejected(
    source: tuple[Fraction, Fraction],
) -> None:
    with pytest.raises(ValueError):
        frame_fit_scale(_canvas(), source)
    with pytest.raises(ValueError):
        frame_fill_scale(_canvas(), source)


def test_video_source_display_extent_uses_admitted_facts() -> None:
    asset, stream = _asset(width=1_280, height=720, par=Fraction(1))
    assert video_source_display_extent(asset, stream) == (
        Fraction(1_280),
        Fraction(720),
    )
    asset, stream = _asset(width=1_920, height=1_080, par=Fraction(2))
    assert video_source_display_extent(asset, stream) == (
        Fraction(3_840),
        Fraction(1_080),
    )
    asset, stream = _asset(width=1_920, height=1_080, rotation=90)
    assert video_source_display_extent(asset, stream) == (
        Fraction(1_080),
        Fraction(1_920),
    )


def test_video_source_display_extent_requires_a_provable_geometry() -> None:
    asset, stream = _asset(baseline=False)
    assert video_source_display_extent(asset, stream) is None
    asset, stream = _asset(binding=False)
    # A stream with no container binding cannot address an admitted physical
    # stream, so the geometry is unknown rather than guessed.
    assert video_source_display_extent(asset, stream) is None


def test_video_source_display_extent_requires_a_video_stream() -> None:
    asset, _stream = _asset()
    with pytest.raises(TypeError):
        video_source_display_extent(asset, "video-stream")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        video_source_display_extent("asset", asset.streams[0])  # type: ignore[arg-type]


def test_extent_helpers_reject_invalid_values() -> None:
    with pytest.raises(ValueError):
        source_display_extent(0, 1_080, Fraction(1), _IDENTITY)
    with pytest.raises(ValueError):
        source_display_extent(1_920, 1_080, Fraction(0), _IDENTITY)
    with pytest.raises(TypeError):
        source_display_extent(1_920, 1_080, Fraction(1), "identity")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        canvas_display_extent("canvas")  # type: ignore[arg-type]


def test_quarter_turn_and_par_combination_is_not_double_applied() -> None:
    """A rotated anamorphic source is scaled exactly once, on the right axis."""

    asset, stream = _asset(
        width=1_440, height=1_080, par=Fraction(4, 3), rotation=90
    )
    assert video_source_display_extent(asset, stream) == (
        Fraction(1_080),
        Fraction(1_920),
    )
    assert frame_fit_scale(_canvas(), (Fraction(1_080), Fraction(1_920))) == (
        Fraction(9, 16)
    )
