"""Shared graphics stage compositing of one real animation sticker frame."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from movix.core import (
    AnimationPlayback,
    AnimationResource,
    AnimationStickerObject,
    FrameRate,
    GraphicsFade,
    ProgramCanvas,
    Time,
    TimeRange,
)
from movix.media import (
    AnimationResourceResolver,
    GraphicsObjectPaint,
    GraphicsPaint,
    local_media_target,
    paint_graphics_on_canvas,
    probe_animation_target,
    render_animation_sticker,
)

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "media" / "animation"


def _resource() -> AnimationResource:
    path = _FIXTURE / "mover.json"
    probe = probe_animation_target(local_media_target(path.resolve()))
    return AnimationResource(
        "animation-1",
        "mover",
        local_media_target(path.resolve()),
        probe.content_sha256,
        probe.width,
        probe.height,
        probe.frame_count,
        probe.frame_rate,
    )


def _sticker(*, opacity: Fraction = Fraction(1)) -> AnimationStickerObject:
    return AnimationStickerObject(
        "sticker-1",
        TimeRange(Time.zero(), Time.seconds(4)),
        GraphicsFade(),
        "animation-1",
        AnimationPlayback(speed=Fraction(1), loop=True),
        Fraction(0),
        Fraction(0),
        Fraction(1, 2),
        opacity,
    )


def _canvas() -> ProgramCanvas:
    return ProgramCanvas(320, 180, Fraction(1))


def _paint(sticker, at: Time = Time.zero()) -> GraphicsPaint:
    resolution = AnimationResourceResolver().resolve(_resource())
    raster = render_animation_sticker(
        resolution,
        sticker=sticker,
        at=at,
        canvas=_canvas(),
    )
    return GraphicsPaint(
        objects=(
            GraphicsObjectPaint(
                graphic=sticker,
                opacity=sticker.opacity,
                sticker=raster,
            ),
        )
    )


def _pixel(canvas: bytes, width: int, x: int, y: int) -> tuple[int, int, int]:
    offset = (y * width + x) * 3
    return canvas[offset], canvas[offset + 1], canvas[offset + 2]


def test_sticker_draws_scaled_and_transparent_areas_keep_background() -> None:
    canvas = _canvas()
    background = bytes([10, 20, 30]) * (320 * 180)
    painted, report = paint_graphics_on_canvas(
        background, canvas, _paint(_sticker())
    )
    assert report.painted_objects == 1
    # The base layer covers the left 160x160 display rectangle. At frame 0 the
    # moving 16px square is centred on (8, 8), so its left/top edge is 0 and it
    # scales by 2.5 into the display raster.
    assert _pixel(painted, 320, 10, 10) == (0, 255, 0)
    assert _pixel(painted, 320, 150, 150) == (255, 0, 0)
    # Outside the sticker rectangle the original background is untouched.
    assert _pixel(painted, 320, 300, 170) == (10, 20, 30)


def test_sticker_frame_follows_program_time() -> None:
    sticker = _sticker()
    early, _ = paint_graphics_on_canvas(
        bytes([0, 0, 0]) * (320 * 180), _canvas(), _paint(sticker, Time.zero())
    )
    later, _ = paint_graphics_on_canvas(
        bytes([0, 0, 0]) * (320 * 180),
        _canvas(),
        _paint(sticker, Time.seconds(1)),
    )
    # At frame 30 the square centre is at x=24 source -> 60 display, so the
    # display x=60 is green while the frame-0 position at x=10 is now red.
    assert _pixel(early, 320, 10, 10) == (0, 255, 0)
    assert _pixel(later, 320, 10, 10) == (255, 0, 0)
    assert _pixel(later, 320, 60, 20) == (0, 255, 0)
    assert _pixel(early, 320, 60, 20) == (255, 0, 0)


def test_zero_opacity_leaves_background_untouched() -> None:
    background = bytes([1, 2, 3]) * (320 * 180)
    painted, _ = paint_graphics_on_canvas(
        background, _canvas(), _paint(_sticker(opacity=Fraction(0)))
    )
    assert painted == background
