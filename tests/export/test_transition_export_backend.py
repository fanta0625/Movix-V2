"""Real Export backend renders the shared weighted transition compositor."""

from __future__ import annotations

import av
from fractions import Fraction
from pathlib import Path

from movix.core import (
    ClipCompositing,
    FrameRate,
    Time,
    TimeRange,
    Timeline,
    Transition,
    TransitionAlignment,
    TransitionKind,
)
from movix.core._clip import Clip, VideoElement
from movix.export import export_with_pyav
from tests.export.backend_support import make_backend_project, make_backend_request


def _transition_project() -> tuple[object, str]:
    project, timeline_id = make_backend_project(
        media_name="export_bt709_multistream.mp4",
        audio_index=None,
        duration=Time.frames(10, FrameRate(25)),
    )
    editor = project.edit_timeline(timeline_id)
    element = VideoElement(
        "video-right-element",
        "asset-selected",
        "video-selected",
        TimeRange(Time.frames(20, FrameRate(25)), Time.frames(10, FrameRate(25))),
        TimeRange(Time.zero(), Time.frames(10, FrameRate(25))),
    )
    editor.insert_clip("v1", Clip(
        "video-right",
        "video-right",
        TimeRange(Time.frames(10, FrameRate(25)), Time.frames(10, FrameRate(25))),
        (element,),
        primary_element_id=element.id,
        compositing=ClipCompositing(),
    ))
    transition = Transition(
        "transition-export",
        TransitionKind.CROSS_DISSOLVE,
        "v1",
        "video-left",
        5,
        TransitionAlignment.CENTER,
        right_clip_id="video-right",
    )
    timeline = project.timeline
    project._replace_timeline(Timeline(
        timeline.id,
        timeline.name,
        timeline.tracks,
        timeline.metadata,
        transitions=(transition,),
    ))
    return project, timeline_id


def test_export_renders_weighted_transition_pixels(tmp_path: Path) -> None:
    project, timeline_id = _transition_project()
    request = make_backend_request(
        project, timeline_id, tmp_path / "transition.mp4",
    )
    receipt = export_with_pyav(request)
    with av.open(receipt.target_path) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[10].reformat(format="rgb24")
    raw = bytes(rgb.planes[0])
    offset = (rgb.height // 2) * rgb.planes[0].line_size + (rgb.width // 2) * 3
    red, green, blue = raw[offset : offset + 3]
    # Frame 10 is the third transition frame (left 3/5, right 2/5). The fixture
    # is solid per frame: left source frame 10 = (106, 50, 130), right source
    # frame 20 = (196, 50, 130); the shared compositor yields about (142, 50,
    # 130) before BT.709 limited encoding.
    assert abs(red - 142) <= 16
    assert abs(green - 50) <= 16
    assert abs(blue - 130) <= 16
