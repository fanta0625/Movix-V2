"""Real burn-in export: caption pixels and font-reliability blocking."""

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
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    evaluate_caption_burn_in,
    export_with_pyav,
)

from tests.export.backend_support import make_backend_project, make_backend_request
from tests.host_fonts import family_covering, family_missing

_RATE = FrameRate(25)


def _add_caption(
    project,
    *,
    family: str | None = None,
    text: str = "Movix Caption",
    start_frames: int = 5,
    end_frames: int = 20,
    main: bool = True,
):
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="caption-track",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("zh-Hans"),
            CaptionStyle.default(font_family=family or family_covering(text)),
            (
                CaptionCue(
                    "cue-1",
                    text,
                    TimeRange(
                        Time.frames(start_frames, _RATE),
                        Time.frames(end_frames - start_frames, _RATE),
                    ),
                ),
            ),
        ),
    )
    if main:
        editor.set_main_caption_track("caption-track")


def _frames(path: Path):
    av = pytest.importorskip("av")
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        return [frame.to_rgb().to_image().tobytes() for frame in container.decode(stream)]


def _band_diff(left: bytes, right: bytes, width: int, height: int, top: int, bottom: int) -> tuple[int, int]:
    inside = 0
    outside = 0
    stride = width * 3
    for y in range(height):
        row = y * stride
        if top <= y < bottom:
            for index in range(row, row + stride):
                if left[index] != right[index]:
                    inside += 1
        else:
            for index in range(row, row + stride):
                if left[index] != right[index]:
                    outside += 1
    return inside, outside


def test_burn_in_adds_caption_pixels_and_leaves_the_rest_of_the_frame(
    tmp_path: Path,
) -> None:
    pytest.importorskip("av")
    pytest.importorskip("PIL")
    project, timeline_id = make_backend_project(
        duration=Time.seconds(1), audio_index=None
    )
    _add_caption(project)
    with_caption = tmp_path / "with-caption.mp4"
    export_with_pyav(
        make_backend_request(project, timeline_id, with_caption, job_id="job-with")
    )

    project.edit_timeline(project.timeline.id).set_main_caption_track(None)
    without_caption = tmp_path / "without-caption.mp4"
    export_with_pyav(
        make_backend_request(
            project, timeline_id, without_caption, job_id="job-without"
        )
    )

    with_frames = _frames(with_caption)
    without_frames = _frames(without_caption)
    assert len(with_frames) == len(without_frames) == 25
    width, height = 1920, 1080
    inside, outside = _band_diff(
        with_frames[10],
        without_frames[10],
        width,
        height,
        900,
        1030,
    )
    assert inside > 500, f"caption glyph pixels expected, got {inside}"
    assert outside < (width * height * 3) * 0.005, outside
    earlier, _ = _band_diff(
        with_frames[2],
        without_frames[2],
        width,
        height,
        900,
        1030,
    )
    assert earlier == 0, "caption must not appear before its cue starts"
    after, _ = _band_diff(
        with_frames[22],
        without_frames[22],
        width,
        height,
        900,
        1030,
    )
    # Lossy encoding may perturb a handful of bytes through rate control even
    # after the cue ends; residue would be on the same order as the glyph
    # pixels seen inside the cue.
    assert after < 300 and after < inside * 0.1, after


def test_burn_in_blocks_when_the_font_family_is_missing() -> None:
    project, _ = make_backend_project(duration=Time.seconds(1), audio_index=None)
    _add_caption(project, family="Movix Missing Font 12345")
    readiness = evaluate_caption_burn_in(project)
    assert not readiness.ready
    assert readiness.reason.value == "caption_burn_in_font_missing"
    assert readiness.affected_cue_ids == ("cue-1",)


def test_burn_in_blocks_missing_glyphs_for_the_selected_font() -> None:
    project, _ = make_backend_project(duration=Time.seconds(1), audio_index=None)
    _add_caption(
        project,
        family=family_missing("\U0001f600\U0001f600"),
        text="\U0001f600\U0001f600",
    )
    readiness = evaluate_caption_burn_in(project)
    assert not readiness.ready
    assert readiness.reason.value == "caption_burn_in_glyph_missing"
    assert 0x1F600 in readiness.missing_glyphs


def test_burn_in_export_fails_if_the_renderer_reports_missing_glyphs(
    tmp_path: Path,
) -> None:
    pytest.importorskip("av")
    pytest.importorskip("movix._native")
    project, timeline_id = make_backend_project(
        duration=Time.seconds(1), audio_index=None
    )
    _add_caption(
        project,
        family=family_missing("\U0001f600"),
        text="\U0001f600",
    )
    # The export plan is frozen before rendering; start from a valid plan and
    # then prove the render-time gate by exporting through the real backend.
    with pytest.raises(ExportBackendError) as raised:
        export_with_pyav(
            make_backend_request(
                project,
                timeline_id,
                tmp_path / "missing-glyph.mp4",
                job_id="job-glyph",
            )
        )
    assert (
        raised.value.code is ExportBackendErrorCode.CAPTION_FONT_UNAVAILABLE
    )
    assert not (tmp_path / "missing-glyph.mp4").exists()
