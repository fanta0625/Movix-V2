"""Canvas edge snapping follows the accepted Program instant (Contract §3.7.4).

Owner: ``movix.ui.qt``. The single-Clip Transform editor's geometry is instant
scoped: which Crop entry participates decides the visible boundary a drag snaps
with. These tests keep one Clip selected, seek through the real Program playhead
control across that entry's persistent ``active_range`` and then drag, so a
stale Clip-local instant would snap the wrong boundary (or none at all):

* seeking out of the range makes the uncropped boundary the snap basis without
  re-selecting or reopening the Inspector, for translation and for the corner
  scale gesture;
* a seek that changes the visible window reclaims a live gesture and its guide
  with zero Project side effects, while a seek that leaves the window unchanged
  keeps the gesture and still commits exactly once;
* the programmatic evidence uses the accepted Program frame, not offscreen
  geometry alone.

The real media fixture and Program helpers are the ones
``tests.ui.test_qt_frame_size_pixels`` already owns, so the transport, media
probe and accepted-frame path are the production ones. Offscreen passing is
regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

from dataclasses import replace as dataclass_replace
from fractions import Fraction
import importlib.util
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required",
)

from movix.core import (  # noqa: E402
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    FrameRate,
    Time,
    TimeRange,
)
from movix.ui._compositing_editor import (  # noqa: E402
    visible_bounds_display,
)
from tests.ui.support import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_frame_size_pixels import (  # noqa: E402
    _CANVAS,
    _CLIP_ID,
    _SAMPLE_TIME,
    _accepted_frame,
    _close,
    _open,
    _project,
)

#: The Crop entry participates only in this Clip-local span, which must align to
#: the Sequence edit frames. The Program frames the fixture lands on
#: (``_SAMPLE_TIME``) and the ones used below all stay inside the media, so
#: every seek really produces an accepted frame.
_EDIT_RATE = FrameRate(25)
_CROP_RANGE_END = Time.frames(7, _EDIT_RATE)
_INSTANT_OUTSIDE = Time.frames(15, _EDIT_RATE)
_INSTANT_STILL_OUTSIDE = Time.frames(17, _EDIT_RATE)
#: 10x of the 160x96 fixture picture: 1600x960, so its left boundary starts 160
#: columns inside the canvas and its top/bottom stay 60 rows inside.
_SNAP_TRANSFORM = ClipTransform(
    position_x=Fraction(-120), scale=Fraction(10)
)
#: Cropped (active) left boundary; the right half of the source stays visible.
_CROPPED_LEFT = 840.0
#: Uncroped left boundary of the same picture.
_UNCROPPED_LEFT = 40.0


def _effects() -> tuple[ClipEffect, ...]:
    return (
        ClipEffect(
            id="crop-half",
            kind=ClipEffectKind.CROP,
            params=CropEffectParams(left=Fraction(1, 2)),
            active_range=TimeRange(Time.zero(), _CROP_RANGE_END),
        ),
    )


def _session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _transform(session: object) -> ClipTransform:
    clip = session.observe().project.timeline.get_clip(_CLIP_ID)
    assert clip.compositing is not None
    return clip.compositing.transform


def _current_bounds(preview: object, transform: object | None = None):
    """The visible box the bound editor projection carries right now."""

    projection = preview.composition_projection()
    assert projection is not None
    target = (
        projection
        if transform is None
        else dataclass_replace(projection, transform=transform)
    )
    bounds = visible_bounds_display(
        target, local_time=projection.local_time
    )
    assert bounds is not None
    return bounds


def _wait_for_instant(
    driver: WorkspaceDriver, preview: object, at: Time
) -> None:
    driver.wait_for(
        lambda: preview.composition_projection() is not None
        and preview.composition_projection().local_time == at,
        description=f"the bound Clip editor to follow {at!r}",
        observe=lambda: (
            None
            if preview.composition_projection() is None
            else preview.composition_projection().local_time
        ),
        timeout_ms=30_000,
    )


def _seek(driver: WorkspaceDriver, preview: object, at: Time) -> None:
    preview.seek_to_time(at)
    _wait_for_instant(driver, preview, at)


def _frame_geometry(
    preview: object,
) -> tuple[float, float, float, float, float]:
    """Return canvas/rect geometry plus the composition frame's boundaries."""

    points = preview.composition_frame_points()
    rect = preview.canvas_rect()
    assert len(points) == 4
    return (
        float(rect.left()),
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
        min(point[0] for point in points),
        max(point[1] for point in points),
    )


def _body_press_point(preview: object) -> tuple[float, float]:
    """A picture-body point clear of every Crop and frame handle.

    The fixture Clip owns one Crop entry, so the Inspector binds visual Crop
    mode to it and its eight handles stay on screen. Pressing the exact frame
    centre would hit the Crop edge handle instead of the picture body.
    """

    _left, center_x, center_y, _frame_left, _bottom = _frame_geometry(preview)
    return center_x + 40.0, center_y + 40.0


def _drag_left_edge(preview: object) -> tuple[float, float]:
    """Drag so the visible left boundary lands 5 logical px into the canvas."""

    left, _center_x, center_y, frame_left, _bottom = _frame_geometry(preview)
    press_x, press_y = _body_press_point(preview)
    dx = (left - frame_left) + 5.0
    preview.press_canvas_point(press_x, press_y)
    preview.move_canvas_pointer(press_x + dx, press_y)
    return press_x + dx, press_y


def _open_case(
    application: object, tmp_path: Path
) -> tuple[Any, WorkspaceDriver, object, object, object]:
    from movix.ui.qt import WorkspaceWindow

    project_file = _project(
        tmp_path, transform=_SNAP_TRANSFORM, effects=_effects()
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=application)
    preview = _open(window, driver, project_file)
    _accepted_frame(driver, preview)
    return window, driver, driver.timeline(), _session(window), preview


def test_seek_out_of_the_crop_range_moves_the_translation_snap_basis(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session, preview = _open_case(
        qt_application, tmp_path
    )
    try:
        # The fixture lands on a frame inside the Crop range.
        projection = preview.composition_projection()
        assert projection is not None
        assert projection.local_time == _SAMPLE_TIME
        assert _current_bounds(preview)[0] == pytest.approx(_CROPPED_LEFT)

        # Seek out of the range without touching the selection at all.
        _seek(driver, preview, _INSTANT_OUTSIDE)
        projection = preview.composition_projection()
        assert projection.clip_id == _CLIP_ID
        assert _current_bounds(preview)[0] == pytest.approx(_UNCROPPED_LEFT)
        baseline = session.observe()

        release_x, release_y = _drag_left_edge(preview)
        assert preview.canvas_snap_edges() == ("left",)
        assert len(preview.canvas_snap_guide_lines()) == 1
        preview.release_canvas_pointer(release_x, release_y)
        driver.wait_for(
            lambda: _transform(session) != _SNAP_TRANSFORM,
            description="the snapped drag to commit",
            observe=lambda: _transform(session),
        )
        committed = _transform(session)
        # The uncropped boundary is the one on the canvas edge now: the stale,
        # Crop-active basis would have been 800 display pixels away.
        assert abs(committed.position_x - Fraction(-160)) <= Fraction(1, 50)
        assert abs(_current_bounds(preview, committed)[0]) <= 0.02
        assert session.observe().state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert session.observe().editing.history.entry_count == 1
        assert preview.canvas_snap_edges() == ()
        assert preview.canvas_snap_guide_lines() == ()
    finally:
        _close(window, qt_application)


def test_seek_out_of_the_crop_range_moves_the_scale_snap_basis(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session, preview = _open_case(
        qt_application, tmp_path
    )
    try:
        _seek(driver, preview, _INSTANT_OUTSIDE)
        before = _transform(session)
        points = preview.composition_frame_points()
        left, center_x, center_y, frame_left, _bottom = _frame_geometry(preview)
        # The top-left frame corner is the one that does not coincide with a
        # Crop handle (the Crop keeps the source's left half out of frame).
        corner = points[0]
        # The factor that lands the current visible left boundary 4 logical px
        # inside the canvas while scaling about the unchanged centre.
        factor = (center_x - left - 4.0) / (center_x - frame_left)
        assert factor > 1.0
        target = (
            center_x + (corner[0] - center_x) * factor,
            center_y + (corner[1] - center_y) * factor,
        )
        preview.press_canvas_point(corner[0], corner[1])
        assert preview.is_dragging_composition() is True
        preview.move_canvas_pointer(*target)
        snapped_edges = preview.canvas_snap_edges()
        assert len(snapped_edges) == 1
        assert len(preview.canvas_snap_guide_lines()) == 1
        preview.release_canvas_pointer(*target)
        driver.wait_for(
            lambda: _transform(session) != before,
            description="the snapped scale gesture to commit",
            observe=lambda: _transform(session),
        )
        committed = _transform(session)
        assert committed.position_x == before.position_x
        assert committed.position_y == before.position_y
        assert committed.scale != before.scale
        bounds = _current_bounds(preview, committed)
        boundary = {
            "left": (bounds[0], 0.0),
            "right": (bounds[2], float(_CANVAS[0])),
            "top": (bounds[1], 0.0),
            "bottom": (bounds[3], float(_CANVAS[1])),
        }[snapped_edges[0]]
        assert abs(boundary[0] - boundary[1]) <= 0.02
    finally:
        _close(window, qt_application)


def test_an_instant_that_changes_the_window_reclaims_the_gesture(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session, preview = _open_case(
        qt_application, tmp_path
    )
    try:
        _seek(driver, preview, _INSTANT_OUTSIDE)
        baseline = session.observe()

        # 1. Seeking into the Crop range changes the visible boundary, so the
        # live gesture and its guide are dropped without a commit.
        release_x, release_y = _drag_left_edge(preview)
        assert preview.is_dragging_composition() is True
        assert preview.canvas_snap_edges() == ("left",)
        preview.seek_to_time(_SAMPLE_TIME)
        _wait_for_instant(driver, preview, _SAMPLE_TIME)
        assert preview.is_dragging_composition() is False
        assert preview.canvas_snap_edges() == ()
        assert preview.canvas_snap_guide_lines() == ()
        preview.release_canvas_pointer(release_x, release_y)
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
        assert _transform(session) == _SNAP_TRANSFORM

        # 2. A seek that leaves the visible window unchanged keeps the gesture:
        # both instants sit outside the Crop range.
        _seek(driver, preview, _INSTANT_OUTSIDE)
        release_x, release_y = _drag_left_edge(preview)
        assert preview.canvas_snap_edges() == ("left",)
        preview.seek_to_time(_INSTANT_STILL_OUTSIDE)
        _wait_for_instant(driver, preview, _INSTANT_STILL_OUTSIDE)
        assert preview.is_dragging_composition() is True
        assert preview.canvas_snap_edges() == ("left",)
        preview.release_canvas_pointer(release_x, release_y)
        driver.wait_for(
            lambda: session.observe().state.project_revision
            == baseline.state.project_revision + 1,
            description="the surviving gesture to commit once",
        )
        assert abs(
            _transform(session).position_x - Fraction(-160)
        ) <= Fraction(1, 50)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _close(window, qt_application)


def test_failed_seek_publishes_no_new_snap_instant(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session, preview = _open_case(
        qt_application, tmp_path
    )
    try:
        _seek(driver, preview, _INSTANT_OUTSIDE)
        projection = preview.composition_projection()
        stable_instant = projection.local_time
        stable_playhead = timeline.playhead()
        baseline = session.observe()
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        assert preview_runtime is not None
        # Force admission failure: the next seek cannot become an accepted
        # Program position, so it must not move the snap instant either.
        preview_runtime._set_blocked("media_missing", "File missing")
        driver.process_events()
        assert preview_runtime.is_blocked is True

        preview.seek_to_time(_SAMPLE_TIME)
        driver.process_events()
        driver.process_events()
        assert timeline.playhead() == stable_playhead
        assert preview.composition_projection().local_time == stable_instant
        assert _current_bounds(preview)[0] == pytest.approx(_UNCROPPED_LEFT)
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
        assert preview.canvas_snap_edges() == ()
    finally:
        _close(window, qt_application)
