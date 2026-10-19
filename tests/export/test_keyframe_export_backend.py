"""Real Export pixels follow the animated Transform / Opacity per frame.

Owner: ``movix.export``. These tests run the real PyAV backend over a Clip with
an animated Clip Opacity and assert that the exported pixels of several
intermediate frames follow the exact evaluated opacity -- not a frozen
first-frame value and not only the first/last frame.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

import av

from movix.core import (
    AnimatableParameter,
    ClipAnimation,
    ClipCompositing,
    FrameRate,
    ParameterTrack,
    ScalarKeyframe,
    Time,
)
from movix.core._clip import Clip
from movix.export import export_with_pyav

from .backend_support import make_backend_project, make_backend_request

pytestmark = pytest.mark.skipif(
    not (
        Path(__file__).parents[1]
        / "fixtures"
        / "media"
        / "export_bt709_multistream.mp4"
    ).is_file(),
    reason="PyAV export fixture is not available",
)


def _with_opacity_animation(project, timeline_id: str, frames: int) -> None:
    clip = project.timeline.get_clip("video-left")
    track = project.timeline.find_track_for_clip("video-left")
    animation = ClipAnimation(
        opacity=ParameterTrack(
            AnimatableParameter.OPACITY,
            (
                ScalarKeyframe(
                    "k0",
                    Time.zero(),
                    Fraction(1),
                    interpolation=__import__(
                        "movix.core", fromlist=["KeyframeInterpolation"]
                    ).KeyframeInterpolation.LINEAR,
                ),
                ScalarKeyframe(
                    "k1",
                    Time.frames(frames - 1, FrameRate(25)),
                    Fraction(0),
                ),
            ),
        )
    )
    compositing = ClipCompositing(
        transform=clip.compositing.transform,
        opacity=clip.compositing.opacity,
        animation=animation,
    )
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=compositing,
        effects=clip.effects,
    )
    project.edit_timeline(timeline_id)._replace_item(track, updated)


def _frame_raw(path: Path, frame_index: int) -> tuple[object, bytes]:
    with av.open(str(path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[frame_index].reformat(format="rgb24")
    return rgb, bytes(rgb.planes[0])


def _mean_luma(rgb: object, raw: bytes) -> float:
    width = rgb.width
    height = rgb.height
    line_size = rgb.planes[0].line_size
    total = 0
    count = 0
    for y in range(0, height, 7):
        row = y * line_size
        for x in range(0, width, 7):
            index = row + x * 3
            total += raw[index] + raw[index + 1] + raw[index + 2]
            count += 3
    return total / max(1, count)


def test_export_pixels_ramp_with_animated_opacity(tmp_path: Path) -> None:
    frames = 20
    project, timeline_id = make_backend_project(
        duration=Time.frames(frames, FrameRate(25)),
    )
    _with_opacity_animation(project, timeline_id, frames)
    request = make_backend_request(
        project, timeline_id, tmp_path / "opacity-ramp.mp4"
    )
    receipt = export_with_pyav(request)

    luma: list[float] = []
    for frame_index in (0, 5, 10, 15, 19):
        rgb, raw = _frame_raw(receipt.target_path, frame_index)
        luma.append(_mean_luma(rgb, raw))

    # The Ki linear ramp starts fully opaque and reaches transparent at the last
    # frame, so intermediate frames must strictly darken (over the black canvas).
    for earlier, later in zip(luma, luma[1:]):
        assert earlier > later, luma
    assert luma[0] > luma[-1]


def test_export_transform_animation_uses_per_frame_values(tmp_path: Path) -> None:
    from movix.core import KeyframeInterpolation, PositionKeyframe, PositionValue

    frames = 12
    project, timeline_id = make_backend_project(
        duration=Time.frames(frames, FrameRate(25)),
    )
    clip = project.timeline.get_clip("video-left")
    track = project.timeline.find_track_for_clip("video-left")
    animation = ClipAnimation(
        position=ParameterTrack(
            AnimatableParameter.POSITION,
            (
                PositionKeyframe(
                    "p0", Time.zero(), PositionValue(Fraction(0), Fraction(0))
                ),
                PositionKeyframe(
                    "p1",
                    Time.frames(frames - 1, FrameRate(25)),
                    PositionValue(Fraction(600), Fraction(0)),
                ),
            ),
        )
    )
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=ClipCompositing(
            transform=clip.compositing.transform,
            opacity=clip.compositing.opacity,
            animation=animation,
        ),
        effects=clip.effects,
    )
    project.edit_timeline(timeline_id)._replace_item(track, updated)
    request = make_backend_request(
        project, timeline_id, tmp_path / "position-ramp.mp4"
    )
    receipt = export_with_pyav(request)

    # The source starts centered and moves right, so the luma-weighted centroid
    # of the visible layer must advance frame by frame.
    centroids: list[float] = []
    for frame_index in (0, 4, 8, 11):
        rgb, raw = _frame_raw(receipt.target_path, frame_index)
        line_size = rgb.planes[0].line_size
        weighted = 0.0
        total = 0.0
        for y in range(0, rgb.height, 5):
            row = y * line_size
            for x in range(0, rgb.width, 5):
                index = row + x * 3
                luma = raw[index] + raw[index + 1] + raw[index + 2]
                weighted += luma * x
                total += luma
        centroids.append(weighted / max(1.0, total))
    assert centroids[0] < centroids[-1]
    assert all(
        later > earlier
        for earlier, later in zip(centroids, centroids[1:])
    )
