"""Program Preview frames over a Program gap: the black canvas carries the cue.

A caption-only demand has no video layer.  The formal Preview path must still
produce a real Program frame: the shared compositor supplies the canonical black
canvas and the shared caption stage paints the cue, so a gap frame with a visible
main-Caption-Track cue shows caption pixels on black, a gap frame without one
stays a gap, and the fresh Program scopes measure the pixels that were painted.

The module opens one real Workspace session and records every observation, so
each test asserts on captured values instead of holding Qt objects across tests.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path
from typing import Any

import pytest

from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.preview_caption_project import (
    CAPTION_BAND_BOTTOM,
    CAPTION_BAND_TOP,
    CAPTION_TRACK_ID,
    preview_caption_projects,
)
from tests.ui.support.semantic import WorkspaceDriver

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)

# The fixture Program has clip A on [0, 3/5), a real gap on [3/5, 1) and clip B
# on [1, 7/5).  This cue covers gap frames [17, 23), so frames 15, 16 and 23, 24
# are gap frames without a cue.
GAP_CUE = ("cue-gap", "GAP CAPTION", Fraction(17, 25), Fraction(6, 25))

FRAME_INSIDE_GAP_CUE = Fraction(19, 25)
FRAME_GAP_BEFORE_CUE = Fraction(16, 25)
FRAME_GAP_AFTER_CUE = Fraction(24, 25)
FRAME_VIDEO_AFTER_GAP = Fraction(30, 25)


def _caption_font_family() -> str:
    from movix.core import CaptionFont
    from movix.media import caption_font_families, caption_missing_glyphs

    text = GAP_CUE[1]
    for candidate in ("Segoe UI", "Arial", "Calibri", "Microsoft YaHei UI"):
        installed = {
            family.lower(): family for family in caption_font_families()
        }.get(candidate.lower())
        if installed is None:
            continue
        if not caption_missing_glyphs(CaptionFont(installed), (text,)):
            return installed
    pytest.skip("no installed caption font covers the fixture cue text")
    raise AssertionError("unreachable")


def _rows(frame: Any) -> list[bytes]:
    from PySide6.QtGui import QImage

    image = frame.image
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    assert image.bytesPerLine() == image.width() * 3
    data = image.constBits().tobytes()
    stride = image.bytesPerLine()
    return [
        data[row * stride : (row + 1) * stride] for row in range(image.height())
    ]


def _band_and_outside(frame: Any) -> tuple[int, int]:
    """Count non-black bytes inside and outside the caption band."""

    inside = 0
    outside = 0
    for index, row in enumerate(_rows(frame)):
        painted = sum(1 for value in row if value)
        if CAPTION_BAND_TOP <= index < CAPTION_BAND_BOTTOM:
            inside += painted
        else:
            outside += painted
    return inside, outside


@pytest.fixture(scope="module")
def observed(qt_application: object, tmp_path_factory: Any) -> dict[str, Any]:
    directory = tmp_path_factory.mktemp("preview-black-gap")
    _, caption_project = preview_caption_projects(
        directory,
        family=_caption_font_family(),
        cues=(GAP_CUE,),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    captured: dict[str, Any] = {}
    try:
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        assert window.open_project(caption_project) is not None
        driver.process_events()
        preview = driver.preview()
        preview.show_scopes(True)
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == (1_920, 1_080),
            description="initial accepted Program frame at the fixture canvas",
            observe=preview.displayed_frame_size,
            timeout_ms=20_000,
        )

        # 1. The gap frame that carries the cue.
        inside_at = Time.seconds(FRAME_INSIDE_GAP_CUE)
        preview.seek_to_time(inside_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside_at,
            description="accepted Program frame inside the gap cue",
            timeout_ms=20_000,
        )
        gap_frame = preview.root.qt_av_frame
        captured["gap_frame"] = gap_frame
        captured["band_inside"], captured["band_outside"] = _band_and_outside(
            gap_frame
        )
        captured["scopes_inside"] = None
        driver.wait_for(
            lambda: preview.scopes_measurement() is not None,
            description="scopes measurement of the black gap caption frame",
            timeout_ms=20_000,
        )
        captured["scopes_inside"] = preview.scopes_measurement()

        # 2. A gap frame without a cue keeps the gap semantics.
        preview.seek_to_time(Time.seconds(FRAME_GAP_BEFORE_CUE))
        driver.wait_for(
            lambda: preview.root.qt_av_frame is None
            and (preview.transport_state() or {}).get("visual_status") == "gap",
            description="gap visual state before the cue",
            observe=lambda: (preview.transport_state() or {}).get(
                "visual_status"
            ),
            timeout_ms=20_000,
        )
        captured["gap_before_frame"] = preview.root.qt_av_frame

        # 3. Returning to the cue and leaving it again must not leave pixels.
        preview.seek_to_time(inside_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == inside_at,
            description="accepted Program frame inside the gap cue again",
            timeout_ms=20_000,
        )
        after_at = Time.seconds(FRAME_GAP_AFTER_CUE)
        preview.seek_to_time(after_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is None
            and (preview.transport_state() or {}).get("visual_status") == "gap",
            description="gap visual state after the cue",
            observe=lambda: (preview.transport_state() or {}).get(
                "visual_status"
            ),
            timeout_ms=20_000,
        )
        captured["gap_after_frame"] = preview.root.qt_av_frame
        # The stale caption-only frame of the previous state is refused.
        captured["stale_accepted"] = preview.root.set_av_preview_frame(
            gap_frame
        )
        driver.wait_for(
            lambda: preview.scopes_measurement() is None,
            description="scopes to drop the stale gap caption measurement",
            observe=preview.scopes_measurement,
            timeout_ms=20_000,
        )
        captured["scopes_after"] = preview.scopes_measurement()

        # 4. Real video after the gap is an ordinary decoded frame again.
        video_at = Time.seconds(FRAME_VIDEO_AFTER_GAP)
        preview.seek_to_time(video_at)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == video_at,
            description="accepted video Program frame after the gap",
            timeout_ms=20_000,
        )
        captured["video_frame"] = preview.root.qt_av_frame
        yield captured
    finally:
        # The per-test Qt boundary may already have disposed the window.
        try:
            window.close()
        except RuntimeError:
            pass
        driver.process_events()


def test_gap_frame_with_a_cue_is_a_black_canvas_with_caption_pixels(
    observed: dict[str, Any],
) -> None:
    frame = observed["gap_frame"]

    # The demand carries no video layer: the frame is the Program canvas.
    assert frame.request.has_video_layers is False
    assert frame.request.layers == ()
    assert frame.frame.clip_id == frame.request.timeline_id
    assert frame.media_path is None
    assert frame.caption is not None
    assert frame.caption.restricted is False
    assert frame.caption.track_id == CAPTION_TRACK_ID
    assert frame.caption.cue_id == GAP_CUE[0]

    inside = observed["band_inside"]
    outside = observed["band_outside"]
    assert inside > 500, f"caption glyph pixels expected, got {inside}"
    # The shared compositor produced the canonical black canvas, so nothing
    # outside the caption band may be non-black.
    assert outside == 0


def test_gap_frame_without_a_cue_stays_a_gap(
    observed: dict[str, Any],
) -> None:
    assert observed["gap_before_frame"] is None
    assert observed["gap_after_frame"] is None


def test_fresh_gap_caption_frame_feeds_the_program_scopes(
    observed: dict[str, Any],
) -> None:
    measurement = observed["scopes_inside"]
    assert measurement is not None
    assert measurement.width == 1_920
    assert measurement.height == 1_080
    histogram = measurement.luma_histogram
    # The black canvas dominates the histogram and the painted caption adds
    # bright pixels that a cue-free gap frame cannot have.
    assert histogram[0] > 0
    assert sum(histogram[200:]) > 0
    # Leaving the cue invalidates that measurement instead of reusing it.
    assert observed["scopes_after"] is None


def test_stale_gap_caption_frame_is_rejected_by_the_panel(
    observed: dict[str, Any],
) -> None:
    # The panel refuses pixels that belong to a previous state, so a late
    # caption frame can never paint over the current Program frame.
    assert observed["stale_accepted"] is False


def test_video_frame_after_the_gap_is_not_a_program_canvas_frame(
    observed: dict[str, Any],
) -> None:
    frame = observed["video_frame"]
    assert frame.request.has_video_layers is True
    assert frame.caption is None
    assert frame.media_path is not None

def test_playback_through_the_gap_paints_the_cue(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Playback over a Program gap delivers the caption frame like a seek."""

    directory = tmp_path / "playback"
    _, caption_project = preview_caption_projects(
        directory,
        family=_caption_font_family(),
        cues=(GAP_CUE,),
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        assert window.open_project(caption_project) is not None
        driver.process_events()
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.has_preview_image(),
            description="initial accepted Program frame",
            timeout_ms=20_000,
        )
        # Start one edit frame before the cue so playback crosses into the gap.
        preview.seek_to_time(Time.seconds(Fraction(16, 25)))
        driver.process_events()
        preview.click_play()
        seen: list[Any] = []

        def _caption_only_frame_seen() -> bool:
            frame = preview.root.qt_av_frame
            if (
                frame is not None
                and not frame.request.has_video_layers
                and frame.caption is not None
            ):
                seen.append(frame)
                return True
            return False

        driver.wait_for(
            _caption_only_frame_seen,
            description="a caption-only Program frame during playback",
            timeout_ms=20_000,
        )
        preview.click_pause()
        driver.process_events()
        frame = seen[0]
        assert frame.request.timeline_time >= Time.seconds(Fraction(17, 25))
        assert frame.caption.cue_id == GAP_CUE[0]
        assert frame.caption.restricted is False
        inside, outside = _band_and_outside(frame)
        assert inside > 500
        assert outside == 0
    finally:
        try:
            window.close()
        except RuntimeError:
            pass
        driver.process_events()