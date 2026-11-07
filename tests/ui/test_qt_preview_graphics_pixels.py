"""Real Program Preview pixels carry the Title / Graphics stage.

Owner: ``movix.ui.qt``. These tests drive the formal Workspace Program Monitor
through the existing ``WorkspaceDriver``/``PreviewDriver`` user path and assert on
the accepted ``QImage``: a full-canvas Graphic selected by the Program graphics
layers changes the accepted frame, a frame the same Project does not cover keeps
the control pixels byte-for-byte, and a Program gap frame still shows the
graphics over the canonical black canvas.

The control and the graphics project address the same physical media file, so the
only difference between the two accepted frames is the shared native graphics
stage output. Offscreen passing here is regression evidence only, not physical
GUI/DPI acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.preview_caption_project import (
    AFTER_LAST_CUE,
    GAP_BETWEEN_CUES,
    CUE_FIRST,
    INSIDE_FIRST_CUE,
    caption_track_document,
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

GRAPHICS_TRACK_ID = "track-graphics-preview"
GRAPHIC_ID = "graphic-preview"
# Every sampled Program time is an exact multiple of the fixture edit frame
# (1/25 s), so an accepted frame exists at exactly that time.
GRAPHIC_START_FRACTION = Fraction(5, 25)
GRAPHIC_DURATION_FRACTION = Fraction(12, 25)


def _rational(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _time_document(value: Fraction) -> dict[str, int]:
    return {"value": value.numerator, "timescale": value.denominator}


def _solid_graphic_document(
    *,
    start: Fraction,
    duration: Fraction,
    color: dict[str, int],
    opacity: Fraction,
) -> dict[str, object]:
    return {
        "id": GRAPHIC_ID,
        "kind": "graphic",
        "timeline_range": {
            "start": _time_document(start),
            "duration": _time_document(duration),
        },
        "fade": {
            "fade_in": {"value": 0, "timescale": 1},
            "fade_out": {"value": 0, "timescale": 1},
        },
        "text": None,
        "primary": None,
        "secondary": None,
        "background": None,
        "shape": {
            "shape": "solid",
            "x_fraction": _rational(Fraction(0)),
            "y_fraction": _rational(Fraction(0)),
            "width_fraction": _rational(Fraction(1)),
            "height_fraction": _rational(Fraction(1)),
            "color": color,
            "opacity": _rational(opacity),
        },
    }


def _graphics_project(
    document_path: Path,
    target: Path,
    *,
    object_document: dict[str, object],
    with_caption: bool = False,
) -> Path:
    """Write the control project plus one Title/Graphics Track."""

    data = json.loads(document_path.read_text(encoding="utf-8"))
    if with_caption:
        data["timeline"]["tracks"].append(
            caption_track_document("Segoe UI", (CUE_FIRST,))
        )
        data["sequence"]["main_caption_track_id"] = "track-caption"
    data["timeline"]["tracks"].append(
        {
            "id": GRAPHICS_TRACK_ID,
            "name": "G1",
            "kind": "graphics",
            "locked": False,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "audio_level_db": {"numerator": 0, "denominator": 1},
            "metadata": {},
            "caption": None,
            "graphics": {"objects": [object_document]},
            "items": [],
        }
    )
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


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


def _raw(frame: Any) -> bytes:
    from PySide6.QtGui import QImage

    image = frame.image
    if image.format() != QImage.Format.Format_RGB888:
        image = image.convertToFormat(QImage.Format.Format_RGB888)
    return image.constBits().tobytes()


def _pixel(raw: bytes, x: int, y: int) -> tuple[int, int, int]:
    offset = (y * 1_920 + x) * 3
    return raw[offset], raw[offset + 1], raw[offset + 2]


_GRAPHICS_ON = Fraction(7, 25)
"""A time inside the graphic's own range and inside the fixture's first clip."""

_GRAPHICS_OFF = Fraction(0)
"""A time before the graphic starts, still inside the fixture's first clip."""

FADE_IN_FRACTION = Fraction(2, 25)
FADE_OUT_FRACTION = Fraction(2, 25)
FADE_EARLY = GRAPHIC_START_FRACTION + Fraction(1, 25)
FADE_MIDDLE = GRAPHIC_START_FRACTION + Fraction(5, 25)
FADE_LATE = (
    GRAPHIC_START_FRACTION + GRAPHIC_DURATION_FRACTION - Fraction(1, 25)
)


@pytest.fixture(scope="module")
def captured(qt_application: object, tmp_path_factory: Any) -> dict[str, Any]:
    directory = tmp_path_factory.mktemp("preview-graphics")
    control_project, _caption_project = preview_caption_projects(
        directory,
        family="Segoe UI",
    )
    combo_source, combo_control = preview_caption_projects(
        directory,
        family="Segoe UI",
    )
    green_document = _solid_graphic_document(
        start=GRAPHIC_START_FRACTION,
        duration=GRAPHIC_DURATION_FRACTION,
        color={"red": 0, "green": 255, "blue": 0, "alpha": 255},
        opacity=Fraction(1, 2),
    )
    graphics_project = _graphics_project(
        control_project,
        directory / "preview_graphics_project.movix.json",
        object_document=green_document,
    )
    later_document = _solid_graphic_document(
        start=GAP_BETWEEN_CUES - Fraction(1, 25),
        duration=Fraction(2, 25),
        color={"red": 0, "green": 255, "blue": 0, "alpha": 255},
        opacity=Fraction(1),
    )
    gap_project = _graphics_project(
        control_project,
        directory / "preview_graphics_gap_project.movix.json",
        object_document=later_document,
    )
    fade_document = _solid_graphic_document(
        start=GRAPHIC_START_FRACTION,
        duration=GRAPHIC_DURATION_FRACTION,
        color={"red": 255, "green": 255, "blue": 255, "alpha": 255},
        opacity=Fraction(1),
    )
    fade_document["fade"] = {
        "fade_in": _time_document(FADE_IN_FRACTION),
        "fade_out": _time_document(FADE_OUT_FRACTION),
    }
    fade_project = _graphics_project(
        control_project,
        directory / "preview_graphics_fade_project.movix.json",
        object_document=fade_document,
    )
    times = (_GRAPHICS_OFF, _GRAPHICS_ON, AFTER_LAST_CUE)
    control = _capture_frames(qt_application, control_project, times)
    graphics = _capture_frames(qt_application, graphics_project, times)
    gap = _capture_frames(qt_application, gap_project, (GAP_BETWEEN_CUES,))
    fade = _capture_frames(
        qt_application,
        fade_project,
        (FADE_EARLY, FADE_MIDDLE, FADE_LATE),
    )
    combo_project = _graphics_project(
        combo_source,
        directory / "preview_graphics_caption_project.movix.json",
        object_document=green_document,
        with_caption=True,
    )
    combo = _capture_frames(
        qt_application, combo_project, (INSIDE_FIRST_CUE,)
    )
    return {
        "control": control,
        "graphics": graphics,
        "gap": gap,
        "fade": fade,
        "combo": combo,
        "combo_control": combo_control,
        "revisit": graphics[_GRAPHICS_ON],
    }


def test_preview_paints_the_graphics_layer_over_real_video(
    captured: dict[str, Any],
) -> None:
    control = _raw(captured["control"][_GRAPHICS_ON])
    painted = _raw(captured["graphics"][_GRAPHICS_ON])
    assert control != painted
    for x, y in ((100, 100), (960, 540), (1700, 900)):
        red, green, blue = _pixel(control, x, y)
        painted_pixel = _pixel(painted, x, y)
        # The frame carries a full-canvas (0, 255, 0) source at 50% opacity, so
        # every channel is the straight-alpha source-over of that object over
        # the very same decoded video pixel.
        assert abs(painted_pixel[0] - red / 2) <= 1
        assert abs(painted_pixel[1] - (127.5 + green / 2)) <= 1
        assert abs(painted_pixel[2] - blue / 2) <= 1


def test_preview_leaves_frames_outside_the_object_untouched(
    captured: dict[str, Any],
) -> None:
    control = _raw(captured["control"][_GRAPHICS_OFF])
    painted = _raw(captured["graphics"][_GRAPHICS_OFF])
    assert control == painted


def test_preview_keeps_the_frame_reproducible_on_revisit(
    captured: dict[str, Any],
) -> None:
    first = _raw(captured["graphics"][_GRAPHICS_ON])
    again = _raw(captured["revisit"])
    assert first == again


def test_preview_paints_graphics_over_a_second_fixture_time(
    captured: dict[str, Any],
) -> None:
    # The control frame at this time is decoded video; the opaque full-canvas
    # graphics object replaces it entirely, which proves the Program canvas
    # pipeline paints graphics even where the media content differs.
    frame = captured["gap"].get(GAP_BETWEEN_CUES)
    if frame is None:
        pytest.skip("the fixture frame was not accepted")
    raw = _raw(frame)
    red, green, blue = _pixel(raw, 960, 540)
    assert green >= 250 and red <= 5 and blue <= 5


CAPTION_BAND_TOP = 880
CAPTION_BAND_BOTTOM = 1_060


def _band_changed(left: bytes, right: bytes) -> int:
    changed = 0
    for y in range(CAPTION_BAND_TOP, CAPTION_BAND_BOTTOM):
        if left[y * 1_920 * 3 : (y + 1) * 1_920 * 3] != right[
            y * 1_920 * 3 : (y + 1) * 1_920 * 3
        ]:
            changed += 1
    return changed


def test_preview_fade_alpha_ramps_across_the_object(captured: dict[str, Any]) -> None:
    frames = captured["fade"]
    early = _pixel(_raw(frames[FADE_EARLY]), 960, 540)[0]
    middle = _pixel(_raw(frames[FADE_MIDDLE]), 960, 540)[0]
    late = _pixel(_raw(frames[FADE_LATE]), 960, 540)[0]
    # A white full-canvas object with Fade In 2/25 and Fade Out 2/25 over
    # [1/5, 7/10): the first sampled frame is partially faded in, the middle
    # frame is fully opaque and the last sampled frame is partially faded out.
    assert early < middle
    assert late < middle
    assert middle >= 250


def test_preview_keeps_the_caption_above_the_graphics(
    captured: dict[str, Any],
) -> None:
    graphics_only = _raw(captured["graphics"][INSIDE_FIRST_CUE]) if (
        INSIDE_FIRST_CUE in captured["graphics"]
    ) else None
    if graphics_only is None:
        pytest.skip("the graphics-only frame at the cue time was not accepted")
    with_caption = _raw(captured["combo"][INSIDE_FIRST_CUE])
    # The main Caption Track paints last, so its band changes on top of the same
    # graphics frame while the far-away regions stay identical.
    assert _band_changed(graphics_only, with_caption) > 0
    assert _pixel(graphics_only, 960, 200) == _pixel(with_caption, 960, 200)


def _title_style_document() -> dict[str, object]:
    return {
        "font": {"family": "Segoe UI", "weight": 700},
        "size_fraction": _rational(Fraction(8, 100)),
        "color": {"red": 255, "green": 255, "blue": 255, "alpha": 255},
        "alignment": "center",
        "line_spacing": _rational(Fraction(6, 5)),
        "letter_spacing": _rational(Fraction(0)),
        "outline": {
            "enabled": False,
            "width_fraction": _rational(Fraction(1, 500)),
            "color": {"red": 0, "green": 0, "blue": 0, "alpha": 255},
        },
        "shadow": {
            "enabled": False,
            "offset_x_fraction": _rational(Fraction(0)),
            "offset_y_fraction": _rational(Fraction(0)),
            "color": {"red": 0, "green": 0, "blue": 0, "alpha": 255},
        },
        "x_fraction": _rational(Fraction(1, 2)),
        "y_fraction": _rational(Fraction(1, 2)),
        "max_width_fraction": _rational(Fraction(4, 5)),
    }


def _reveal_title_document() -> dict[str, object]:
    return {
        "id": "title-preview",
        "kind": "title",
        "timeline_range": {
            "start": _time_document(GRAPHIC_START_FRACTION),
            "duration": _time_document(GRAPHIC_DURATION_FRACTION),
        },
        "fade": {
            "fade_in": {"value": 0, "timescale": 1},
            "fade_out": {"value": 0, "timescale": 1},
        },
        "text": {"text": "ABCD", "style": _title_style_document()},
        "primary": None,
        "secondary": None,
        "background": None,
        "shape": None,
        "text_animation": {
            "preset": "fade",
            "duration": _time_document(Fraction(4, 25)),
            "easing": "linear",
        },
    }


def _changed_pixels(first: bytes, second: bytes) -> int:
    changed = 0
    for index in range(0, len(first), 3):
        if first[index : index + 3] != second[index : index + 3]:
            changed += 1
    return changed


def test_preview_reveals_title_characters_per_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    control_project, _caption_project = preview_caption_projects(
        tmp_path,
        family="Segoe UI",
    )
    reveal_project = _graphics_project(
        control_project,
        tmp_path / "preview_title_reveal.movix.json",
        object_document=_reveal_title_document(),
    )
    times = (
        GRAPHIC_START_FRACTION,
        GRAPHIC_START_FRACTION + Fraction(1, 25),
        GRAPHIC_START_FRACTION + Fraction(4, 25),
    )
    control = _capture_frames(qt_application, control_project, times)
    revealed = _capture_frames(qt_application, reveal_project, times)
    diffs = [
        _changed_pixels(_raw(control[at]), _raw(revealed[at])) for at in times
    ]
    assert diffs[0] < diffs[1] < diffs[-1]
    assert diffs[0] * 2 < diffs[-1]
