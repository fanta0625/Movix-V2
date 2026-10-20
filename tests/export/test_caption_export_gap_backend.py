"""Burn-in over a Program gap: the caption is painted on the black canvas.

A frame with no video contribution is still a Program frame.  Export already
renders it through the shared compositor with an empty layer stack, so a visible
main-Caption-Track cue must be burned onto that canonical black canvas and must
disappear exactly when the cue ends.  This is the same semantic the Program
Preview produces for a caption-only demand.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import (
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    Clip,
    ClipCompositing,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Time,
    TimeRange,
    TrackKind,
    VideoElement,
)
from movix.core import Project
from movix.core._clip import AudioElement
from movix.media import caption_font_families, caption_missing_glyphs

from tests.export.backend_support import MEDIA_ROOT, make_backend_request

pytest.importorskip("av")
pytest.importorskip("PIL")

_RATE = FrameRate(25)
_CANVAS = (1_920, 1_080)
_CAPTION_BAND = (880, 1_060)

# Clip A covers frames [0, 15); the Program gap covers [15, 25); clip B covers
# [25, 40). The caption cue burns inside the gap only, leaving a cue-free gap
# frame before and after it.
_GAP_CUE_FRAMES = (17, 23)


def _caption_font_family() -> str:
    text = "GAP CAPTION"
    for candidate in (
        "Segoe UI",
        "Arial",
        "Microsoft YaHei",
        "Microsoft YaHei UI",
    ):
        installed = {
            family.lower(): family for family in caption_font_families()
        }.get(candidate.lower())
        if installed is None:
            continue
        if not caption_missing_glyphs(CaptionFont(installed), (text,)):
            return installed
    pytest.skip("no installed caption font covers the fixture cue text")
    raise AssertionError("unreachable")


def _video_clip(
    clip_id: str,
    *,
    start: Time,
    duration: Time,
    element_id: str,
) -> Clip:
    source = TimeRange(Time.zero(), duration)
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, duration),
        elements=(
            VideoElement(
                element_id,
                "asset-media",
                "video-selected",
                source,
                source,
            ),
        ),
        primary_element_id=element_id,
        compositing=ClipCompositing(),
    )


def _gap_project(*, with_caption: bool) -> tuple[Project, str]:
    from movix.core import (
        AudioStream,
        ContainerStreamBinding,
        ProgramCanvas,
        ProgramSettings,
        StreamKind,
        VideoStream,
        VideoDisplayTransform,
    )

    project = Project.create(
        name="Gap burn-in",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _RATE,
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
        project_id="gap-project",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
    )
    project.add_asset(
        asset_id="asset-media",
        name="Gap source",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(
                (MEDIA_ROOT / "export_bt709_multistream.mp4").resolve()
            ).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-selected",
                duration=Time.seconds(4),
                frame_rate=_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-selected",
                duration=Time.seconds(4),
                sample_rate=44_100,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 3),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("v1")
    editor.add_track(track_id="a1", name="A1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        _video_clip(
            "clip-a",
            start=Time.zero(),
            duration=Time.frames(15, _RATE),
            element_id="el-a",
        ),
    )
    editor.insert_clip(
        "v1",
        _video_clip(
            "clip-b",
            start=Time.frames(25, _RATE),
            duration=Time.frames(15, _RATE),
            element_id="el-b",
        ),
    )
    if with_caption:
        start_frame, end_frame = _GAP_CUE_FRAMES
        editor.add_track(
            track_id="caption-track",
            name="Captions",
            kind=TrackKind.CAPTION,
            caption=CaptionTrack(
                CaptionLanguage("en-US"),
                CaptionStyle.default(font_family=_caption_font_family()),
                (
                    CaptionCue(
                        "cue-gap",
                        "GAP CAPTION",
                        TimeRange(
                            Time.frames(start_frame, _RATE),
                            Time.frames(end_frame - start_frame, _RATE),
                        ),
                    ),
                ),
            ),
        )
        editor.set_main_caption_track("caption-track")
    return project, project.timeline.id


def _decode_frames(path: Path) -> list[bytes]:
    av = pytest.importorskip("av")
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        return [
            frame.to_rgb().to_image().tobytes()
            for frame in container.decode(stream)
        ]


def _band_diff(
    left: bytes,
    right: bytes,
    width: int,
    height: int,
) -> tuple[int, int]:
    """Count differing bytes inside and outside the caption band."""

    inside = 0
    outside = 0
    stride = width * 3
    top, bottom = _CAPTION_BAND
    for row in range(height):
        start = row * stride
        line = left[start : start + stride]
        other = right[start : start + stride]
        differing = sum(1 for a, b in zip(line, other) if a != b)
        if top <= row < bottom:
            inside += differing
        else:
            outside += differing
    return inside, outside


def _non_black_bytes(payload: bytes) -> int:
    """Count non-zero bytes of one Program frame.

    A gap frame is the canonical black canvas; lossy H.264 may leave a handful
    of non-zero bytes, so this counts them instead of demanding exact zeros.
    """

    return sum(1 for value in payload if value)


def test_caption_is_burned_onto_the_black_gap_frame(tmp_path: Path) -> None:
    width, height = _CANVAS
    control_project, control_timeline = _gap_project(with_caption=False)
    caption_project, caption_timeline = _gap_project(with_caption=True)
    control_path = tmp_path / "gap-control.mp4"
    caption_path = tmp_path / "gap-caption.mp4"
    from movix.export import export_with_pyav
    from movix.export.target_observation import observe_local_file

    control_request = make_backend_request(
        control_project,
        control_timeline,
        control_path,
    )
    export_with_pyav(control_request)
    caption_request = make_backend_request(
        caption_project,
        caption_timeline,
        caption_path,
    )
    export_with_pyav(caption_request)
    assert observe_local_file(caption_path).existed

    control = _decode_frames(control_path)
    caption = _decode_frames(caption_path)
    assert len(control) == len(caption)
    gap_frame = _GAP_CUE_FRAMES[0] + 1
    assert gap_frame < len(caption)

    # The gap frame of the control export is the canonical black canvas.
    assert _non_black_bytes(control[gap_frame]) < 200
    # The caption export adds pixels inside the caption band and nothing beyond
    # the small lossy-encode tolerance outside it.
    inside, outside = _band_diff(
        control[gap_frame], caption[gap_frame], width, height
    )
    assert inside > 500, f"caption glyph pixels expected, got {inside}"
    assert outside < (width * height * 3) * 0.005, outside


def test_caption_does_not_survive_the_end_of_its_gap_cue(
    tmp_path: Path,
) -> None:
    width, height = _CANVAS
    control_project, control_timeline = _gap_project(with_caption=False)
    caption_project, caption_timeline = _gap_project(with_caption=True)
    control_path = tmp_path / "gap-control2.mp4"
    caption_path = tmp_path / "gap-caption2.mp4"
    from movix.export import export_with_pyav

    export_with_pyav(
        make_backend_request(control_project, control_timeline, control_path)
    )
    export_with_pyav(
        make_backend_request(caption_project, caption_timeline, caption_path)
    )
    control = _decode_frames(control_path)
    caption = _decode_frames(caption_path)

    # The last frame inside the cue is painted ...
    inside_frame = _GAP_CUE_FRAMES[1] - 1
    assert inside_frame < len(caption)
    inside, outside = _band_diff(
        control[inside_frame], caption[inside_frame], width, height
    )
    assert inside > 500, f"caption glyph pixels expected, got {inside}"
    assert outside < (width * height * 3) * 0.005, outside

    # ... and the cue leaves no residue on the following video frame.
    after_cue = _GAP_CUE_FRAMES[1]
    assert after_cue < len(caption)
    inside, outside = _band_diff(
        control[after_cue], caption[after_cue], width, height
    )
    assert inside < (width * height * 3) * 0.005, inside
    assert outside < (width * height * 3) * 0.005, outside

    # Before the cue the gap is still the plain black canvas in both exports.
    before = _GAP_CUE_FRAMES[0] - 1
    assert before < len(caption)
    assert _non_black_bytes(control[before]) < 200
    inside, outside = _band_diff(
        control[before], caption[before], width, height
    )
    assert inside < (width * height * 3) * 0.005, inside
    assert outside < (width * height * 3) * 0.005, outside
