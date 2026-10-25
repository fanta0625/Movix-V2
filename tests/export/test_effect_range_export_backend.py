"""Real export pixels respect both half-open effect interval boundaries."""

from dataclasses import replace
from pathlib import Path

from movix.core import FrameRate, Time, TimeRange
from movix.core._clip_edit import _rebuild
from movix.export import export_with_pyav
from tests.export.backend_support import (
    make_backend_project,
    make_backend_request,
)
from tests.export.test_effect_export_backend import _frame_rgb, _with_crop


def test_effect_range_changes_only_its_export_frames(tmp_path: Path) -> None:
    rate = FrameRate(25)
    project, timeline_id = make_backend_project(
        audio_index=None, duration=Time.frames(6, rate),
    )
    _with_crop(project, timeline_id)
    clip = project.timeline.get_clip("video-left")
    track = project.timeline.find_track_for_clip(clip.id)
    effect = replace(
        clip.effects[0],
        active_range=TimeRange(Time.frames(2, rate), Time.frames(2, rate)),
    )
    project.edit_timeline(timeline_id)._replace_item(
        track, _rebuild(
            clip, timeline_range=clip.timeline_range,
            elements=clip.elements, effects=(effect,),
        ),
    )
    receipt = export_with_pyav(make_backend_request(
        project, timeline_id, tmp_path / "ranged-crop.mp4",
    ))
    for index, cropped in ((1, False), (2, True), (4, False)):
        rgb, raw = _frame_rgb(receipt.target_path, index)
        row = rgb.height // 2
        x = rgb.width // 2 - 40
        pixel = raw[row * rgb.planes[0].line_size + x * 3:][:3]
        if cropped:
            assert max(pixel) <= 16
        else:
            assert max(pixel) >= 40
