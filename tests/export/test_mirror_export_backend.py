"""Real PyAV Export honours the Clip-owned horizontal mirror.

Owner: ``movix.export``. The offline backend decodes each layer, calls the one
shared ``movix.media`` compositor and only then encodes, so a Clip mirror has to
reach the exported pixels through exactly the same stage order the Program
Preview uses (effect stack -> mirror -> scale/rotation -> canvas).

The source fixtures are horizontally asymmetric (three vertical colour bands
plus a left-anchored frame digit and progress bar). The assertions compare the
exported, encoded frames' band means instead of re-deriving the compositor
formula, so they do not use the production function as their only oracle.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import pytest

from movix.core import (
    ClipCompositing,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    FrameRate,
    Time,
    VideoDisplayTransform,
)
from movix.export import export_with_pyav
from tests.export.backend_support import make_backend_project, make_backend_request

_DURATION = Time.frames(6, FrameRate(25))
_FIXTURE = "export_bt709_asymmetric.mp4"
_ROTATED_FIXTURE = "export_bt709_asymmetric_rotated.mp4"


def _export(
    target: Path,
    *,
    media_name: str = _FIXTURE,
    compositing: ClipCompositing | None = None,
    effects: tuple[ClipEffect, ...] = (),
    display: VideoDisplayTransform | None = None,
    duration: Time = _DURATION,
) -> Path:
    project, timeline_id = make_backend_project(
        media_name=media_name,
        audio_index=None,
        duration=duration,
        transform=display or VideoDisplayTransform(),
        compositing=compositing,
        effects=effects,
    )
    request = make_backend_request(project, timeline_id, target)
    return export_with_pyav(request).target_path


def _frame_rgb(path: Path, index: int) -> tuple[bytes, int, int, int]:
    with av.open(str(path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[index].reformat(format="rgb24")
    plane = rgb.planes[0]
    return bytes(plane), rgb.width, rgb.height, plane.line_size


def _patch_mean(
    frame: tuple[bytes, int, int, int],
    *,
    left: int,
    right: int,
    top: int,
    bottom: int,
) -> tuple[float, float, float]:
    payload, width, _height, line_size = frame
    totals = [0.0, 0.0, 0.0]
    count = 0
    for y in range(top, bottom):
        for x in range(left, right):
            offset = y * line_size + x * 3
            for channel in range(3):
                totals[channel] += payload[offset + channel]
            count += 1
    return tuple(total / count for total in totals)  # type: ignore[return-value]


def _luma(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def test_clip_mirror_swaps_the_exported_left_and_right_content(
    tmp_path: Path,
) -> None:
    """Toggling the mirror flips the exported picture and nothing else."""

    plain = _frame_rgb(_export(tmp_path / "plain.mp4"), 5)
    mirrored = _frame_rgb(
        _export(
            tmp_path / "mirrored.mp4",
            compositing=ClipCompositing(
                transform=ClipTransform(mirror_horizontal=True)
            ),
        ),
        5,
    )

    assert plain[1:3] == mirrored[1:3]
    assert plain[0] != mirrored[0]

    # The 160x96 source is shown at its original display size, centred on the
    # 1920x1080 canvas: columns 880..1039 belong to the picture. Frame 5 has a
    # strong red left band, green middle band and blue right band.
    def bands(frame: tuple[bytes, int, int, int]):
        return (
            _patch_mean(frame, left=886, right=914, top=500, bottom=510),
            _patch_mean(frame, left=940, right=980, top=500, bottom=510),
            _patch_mean(frame, left=1_006, right=1_034, top=500, bottom=510),
        )

    plain_left, plain_middle, plain_right = bands(plain)
    mirrored_left, mirrored_middle, mirrored_right = bands(mirrored)

    assert plain_left[0] > 150 and plain_left[1] < 90
    assert plain_middle[1] > 100 and plain_middle[0] < 90
    assert plain_right[2] > 90 and plain_right[0] < 90
    # Mirroring swaps the side bands and keeps the middle band in place.
    assert mirrored_left[2] > 90 and mirrored_left[0] < 90
    assert mirrored_right[0] > 150 and mirrored_right[1] < 90
    assert abs(mirrored_middle[1] - plain_middle[1]) < 30


def test_mirrored_rotated_cropped_clip_exports_the_flipped_effect_result(
    tmp_path: Path,
) -> None:
    """Effect stack -> mirror -> sampling on a source that already rotates."""

    # A quarter-turn display matrix makes the 160x96 raster a 96x160 display
    # rectangle; Crop keeps the source display right three quarters. The mirror
    # then swaps which side of the exported picture that kept window occupies.
    crop = ClipEffect(
        id="crop-mirror",
        kind=ClipEffectKind.CROP,
        params=CropEffectParams(
            left=Fraction(1, 4),
            top=Fraction(0),
            right=Fraction(0),
            bottom=Fraction(0),
        ),
    )
    rotated = VideoDisplayTransform(rotation_degrees_cw=90)
    plain = _frame_rgb(
        _export(
            tmp_path / "rotated-plain.mp4",
            media_name=_ROTATED_FIXTURE,
            effects=(crop,),
            display=rotated,
        ),
        5,
    )
    mirrored = _frame_rgb(
        _export(
            tmp_path / "rotated-mirrored.mp4",
            media_name=_ROTATED_FIXTURE,
            effects=(crop,),
            display=rotated,
            compositing=ClipCompositing(
                transform=ClipTransform(mirror_horizontal=True)
            ),
        ),
        5,
    )

    # The rotated display rectangle is 96x160, centred on the canvas:
    # x in 912..1007, y in 460..619. Crop removes display columns 0..23, so the
    # unmirrored export keeps the right side of that rectangle; the mirror moves
    # the kept content to the left.
    def side_luma(frame: tuple[bytes, int, int, int]) -> tuple[float, float]:
        left = _luma(
            _patch_mean(frame, left=916, right=936, top=500, bottom=560)
        )
        right = _luma(
            _patch_mean(frame, left=984, right=1_004, top=500, bottom=560)
        )
        return left, right

    plain_left, plain_right = side_luma(plain)
    mirrored_left, mirrored_right = side_luma(mirrored)

    assert plain_left < 20
    assert plain_right > 30
    assert mirrored_left > 30
    assert mirrored_right < 20
