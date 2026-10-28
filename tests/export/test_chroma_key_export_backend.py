"""Real offline Export consumes the explicit chroma key of the effect stack.

FXK-UC-004 requires Preview and Export to share one physical key stage. The
media-level compositor tests pin the pixels; this test proves the real PyAV
Export backend reaches the same stage: the exact key color sampled from an
unkeyed export becomes program black, while a different foreground color of
the same frame keeps its value.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av

from movix.core import (
    ChromaKeyEffectParams,
    ClipEffect,
    ClipEffectKind,
    FrameRate,
    Time,
)
from movix.export import export_with_pyav
from tests.export.backend_support import make_backend_project, make_backend_request


def _frame_rgb(path: Path, frame_index: int):
    with av.open(str(path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[frame_index].reformat(format="rgb24")
    return rgb, bytes(rgb.planes[0])


def _sample(raw: bytes, line_size: int, x: int, y: int) -> bytes:
    return raw[y * line_size + x * 3 :][:3]


def _key_effect(red: int, green: int, blue: int) -> ClipEffect:
    return ClipEffect(
        "effect-key",
        ClipEffectKind.CHROMA_KEY,
        ChromaKeyEffectParams(
            key_red=Fraction(red, 255),
            key_green=Fraction(green, 255),
            key_blue=Fraction(blue, 255),
            similarity=Fraction(1, 10),
            feather=Fraction(0),
        ),
    )


def test_export_removes_the_explicit_key_color(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=Time.frames(6, FrameRate(25)),
    )
    unkeyed_request = make_backend_request(
        project, timeline_id, tmp_path / "unkeyed.mp4"
    )
    unkeyed_receipt = export_with_pyav(unkeyed_request)
    rgb, raw = _frame_rgb(unkeyed_receipt.target_path, 3)
    row = rgb.height // 2
    # The 160x96 source is centered 1:1 on the 1920x1080 canvas, so these
    # samples sit inside the source display rectangle.
    left_x = rgb.width // 2 - 40
    right_x = rgb.width // 2 + 40
    left = _sample(raw, rgb.planes[0].line_size, left_x, row)
    right = _sample(raw, rgb.planes[0].line_size, right_x, row)

    keyed_project, keyed_timeline_id = make_backend_project(
        audio_index=None,
        duration=Time.frames(6, FrameRate(25)),
    )
    _replace_effects(
        keyed_project,
        keyed_timeline_id,
        (_key_effect(*left),),
    )
    keyed_request = make_backend_request(
        keyed_project, keyed_timeline_id, tmp_path / "keyed.mp4"
    )
    keyed_receipt = export_with_pyav(keyed_request)
    keyed_rgb, keyed_raw = _frame_rgb(keyed_receipt.target_path, 3)
    keyed_left = _sample(
        keyed_raw, keyed_rgb.planes[0].line_size, left_x, row
    )
    keyed_right = _sample(
        keyed_raw, keyed_rgb.planes[0].line_size, right_x, row
    )

    # The exact key color is fully transparent, so only the program black is
    # encoded there. The key is never silently skipped.
    assert max(keyed_left) <= 16
    assert max(left) > 16 or max(right) > 16
    if max(right) > 16 and max(left) != max(right):
        # A different foreground color of the same frame survives the key.
        assert abs(keyed_right[0] - right[0]) <= 16
        assert abs(keyed_right[1] - right[1]) <= 16
        assert abs(keyed_right[2] - right[2]) <= 16


def _replace_effects(
    project, timeline_id: str, effects: tuple[ClipEffect, ...]
) -> None:
    from movix.core._clip import Clip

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
        effects=effects,
    )
    project.edit_timeline(timeline_id)._replace_item(track, updated)
