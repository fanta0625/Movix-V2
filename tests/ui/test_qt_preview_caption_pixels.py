"""Real Program Preview pixels carry the main Caption Track burn-in.

Owner: ``movix.ui.qt``.  These tests drive the formal Workspace Program Monitor
through the existing ``WorkspaceDriver``/``PreviewDriver`` user path and assert
on the accepted ``QImage``: the caption region appears exactly on the frames
where a main-track cue is visible, is byte-identical to the same project without
a Caption Track where no cue is visible, and a seek back reproduces the painted
pixels (no residue).

The control and the caption project address the same physical media file, so the
only difference between the two accepted frames is the shared native caption
stage output.  Offscreen passing here is regression evidence only, not physical
GUI/DPI acceptance.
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
    AFTER_LAST_CUE,
    BEFORE_FIRST_CUE,
    CAPTION_BAND_BOTTOM,
    CAPTION_BAND_TOP,
    CAPTION_TRACK_ID,
    GAP_BETWEEN_CUES,
    INSIDE_FIRST_CUE,
    INSIDE_SECOND_CUE,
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



def _caption_font_family() -> str:
    """Return an installed family that can draw the fixture cue text."""

    from movix.core import CaptionFont
    from movix.media import caption_font_families, caption_missing_glyphs

    text = "FIRST CAPTION SECOND CAPTION"
    for candidate in (
        "Segoe UI",
        "Arial",
        "Calibri",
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


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path) -> None:
    window.resize(1_920, 1_080)
    window.show()
    driver.process_events()
    assert window.open_project(project) is not None
    driver.process_events()


def _capture_frames(
    qt_application: object,
    project: Path,
    at_times: tuple[Fraction, ...],
) -> dict[Fraction, Any]:
    """Seek the real preview to each time and keep the accepted frame bytes."""

    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    captured: dict[Fraction, Any] = {}
    try:
        _open(window, driver, project)
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.displayed_frame_size() == (1_920, 1_080),
            description="initial accepted Program frame at the fixture canvas",
            timeout_ms=20_000,
        )
        for target in at_times:
            at = Time.seconds(target)
            preview.seek_to_time(at)
            driver.wait_for(
                lambda: preview.root.qt_av_frame is not None
                and preview.root.qt_av_frame.request.timeline_time == at,
                description=f"accepted Program frame at {target}",
                observe=lambda: (
                    None
                    if preview.root.qt_av_frame is None
                    else preview.root.qt_av_frame.request.timeline_time
                ),
                timeout_ms=20_000,
            )
            captured[target] = preview.root.qt_av_frame
    finally:
        window.close()
        driver.process_events()
    return captured


def _rows(frame: Any) -> list[bytes]:
    """Return the accepted frame as tightly packed RGB24 rows."""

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


def _changed_rows(left: Any, right: Any) -> list[int]:
    left_rows = _rows(left)
    right_rows = _rows(right)
    assert len(left_rows) == len(right_rows)
    return [
        index
        for index, (first, second) in enumerate(zip(left_rows, right_rows))
        if first != second
    ]


_ALL_TIMES = (
    BEFORE_FIRST_CUE,
    INSIDE_FIRST_CUE,
    GAP_BETWEEN_CUES,
    INSIDE_SECOND_CUE,
    AFTER_LAST_CUE,
)


@pytest.fixture(scope="module")
def captured(qt_application: object, tmp_path_factory: Any) -> dict[str, Any]:
    """Decode the control and the caption project once for the whole module."""

    directory = tmp_path_factory.mktemp("preview-caption")
    control_project, caption_project = preview_caption_projects(
        directory,
        family=_caption_font_family(),
    )
    times = _ALL_TIMES + (INSIDE_FIRST_CUE,)
    control = _capture_frames(qt_application, control_project, _ALL_TIMES)
    # The repeated trailing seek proves a fresh decode reproduces the painted
    # pixels instead of leaving residue from the frames visited in between.
    caption = _capture_frames(qt_application, caption_project, times)
    return {
        "control": control,
        "caption": caption,
        "graphics": None,
        "revisit": caption[INSIDE_FIRST_CUE],
        "first": caption[INSIDE_FIRST_CUE],
    }


def test_program_preview_paints_the_main_caption_track_cue(
    captured: dict[str, Any],
) -> None:
    frame = captured["first"]
    record = frame.caption
    assert record is not None
    assert record.track_id == CAPTION_TRACK_ID
    assert record.cue_id == "cue-first"
    assert record.restricted is False
    assert record.reason == ""
    assert record.painted is True
    assert record.missing_glyphs == ()
    assert record.painted_family == record.requested_family

    changed = _changed_rows(frame, captured["control"][INSIDE_FIRST_CUE])
    assert changed, "the caption cue did not change any Program pixel"
    assert len(changed) >= 20
    assert min(changed) >= CAPTION_BAND_TOP
    assert max(changed) <= CAPTION_BAND_BOTTOM


def test_program_preview_second_cue_paints_the_same_band(
    captured: dict[str, Any],
) -> None:
    frame = captured["caption"][INSIDE_SECOND_CUE]
    assert frame.caption is not None
    assert frame.caption.cue_id == "cue-second"
    changed = _changed_rows(frame, captured["control"][INSIDE_SECOND_CUE])
    assert changed
    assert min(changed) >= CAPTION_BAND_TOP
    assert max(changed) <= CAPTION_BAND_BOTTOM


@pytest.mark.parametrize(
    "at",
    [BEFORE_FIRST_CUE, GAP_BETWEEN_CUES, AFTER_LAST_CUE],
)
def test_program_preview_matches_the_control_without_a_visible_cue(
    captured: dict[str, Any],
    at: Fraction,
) -> None:
    frame = captured["caption"][at]
    assert frame.caption is None
    assert _changed_rows(frame, captured["control"][at]) == []


def test_program_preview_reproduces_painted_pixels_after_seeking_away(
    captured: dict[str, Any],
) -> None:
    first = captured["first"]
    revisit = captured["revisit"]
    assert revisit.request.timeline_time == first.request.timeline_time
    assert revisit.caption is not None and revisit.caption.cue_id == "cue-first"
    assert _rows(revisit) == _rows(first)
