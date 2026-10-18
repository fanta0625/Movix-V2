"""Real offline Export consumes the same effect stack as Program Preview."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av

from movix.core import (
    ClipEffect,
    ClipEffectKind,
    CropEffectParams,
    FrameRate,
    Time,
)
from movix.core._clip import Clip
from movix.export import export_with_pyav
from tests.export.backend_support import make_backend_project, make_backend_request


def _with_crop(project, timeline_id: str) -> None:
    clip = project.timeline.get_clip("video-left")
    track = project.timeline.find_track_for_clip("video-left")
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=(
            ClipEffect(
                "effect-crop",
                ClipEffectKind.CROP,
                CropEffectParams(left=Fraction(1, 2)),
            ),
        ),
    )
    project.edit_timeline(timeline_id)._replace_item(track, updated)


def _frame_rgb(path: Path, frame_index: int):
    with av.open(str(path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[frame_index].reformat(format="rgb24")
    return rgb, bytes(rgb.planes[0])


def test_export_renders_crop_pixels(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=Time.frames(6, FrameRate(25)),
    )
    _with_crop(project, timeline_id)
    request = make_backend_request(project, timeline_id, tmp_path / "crop.mp4")
    receipt = export_with_pyav(request)
    rgb, raw = _frame_rgb(receipt.target_path, 2)
    row = rgb.height // 2
    # The 160x96 source is centered 1:1 in the 1920x1080 canvas; sample just
    # inside its left and right halves rather than the canvas quadrants.
    left_x = rgb.width // 2 - 40
    right_x = rgb.width // 2 + 40
    left = raw[row * rgb.planes[0].line_size + left_x * 3 :][:3]
    right = raw[row * rgb.planes[0].line_size + right_x * 3 :][:3]
    # Crop keeps only the right half of the source display rectangle; the
    # cropped-away left half is transparent over the program black background.
    assert max(left) <= 16
    assert max(right) >= 40
