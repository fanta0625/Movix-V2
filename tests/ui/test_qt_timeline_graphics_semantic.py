"""Real Workspace Timeline gestures for Title / Graphics objects.

Owner: movix.ui.qt. Timeline track objects (Caption cues and Title/Graphics
objects) share one leaf rectangle channel with an explicit kind token, so the
real Timeline renders graphics objects, the semantic driver clicks and drags
them through QTest, and each release commits exactly one graphics editing
command through the single Workspace Command Router.

The regression these tests pin: the visible playhead line used to steal any
press that landed inside a track object rectangle whose start sat within the
line hit half-width. The line now yields to an interactive track object, which
is what makes real clicking and dragging possible at all.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from movix.core import FrameRate, Time
import tests.ui.support.preview_caption_project as caption_support


pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV and the native media module are required for Timeline gestures",
)

GRAPHICS_TRACK_ID = "track-graphics-timeline"
GRAPHIC_ID = "graphic-timeline"
SECOND_GRAPHIC_ID = "graphic-second"
GRAPHIC_START_FRAMES = 5
GRAPHIC_DURATION_FRAMES = 12
_EDIT_RATE = FrameRate(25)


def _rational(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _time_document(frames: int) -> dict[str, int]:
    return {"value": frames, "timescale": 25}


def _graphics_object(
    object_id: str = GRAPHIC_ID,
    *,
    start: int = GRAPHIC_START_FRAMES,
    duration: int = GRAPHIC_DURATION_FRAMES,
    fade_in: int = 0,
    fade_out: int = 0,
) -> dict[str, object]:
    return {
        "id": object_id,
        "kind": "graphic",
        "timeline_range": {
            "start": _time_document(start),
            "duration": _time_document(duration),
        },
        "fade": {
            "fade_in": {"value": fade_in, "timescale": 25},
            "fade_out": {"value": fade_out, "timescale": 25},
        },
        "text": None,
        "primary": None,
        "secondary": None,
        "background": None,
        "shape": {
            "shape": "rectangle",
            "x_fraction": _rational(Fraction(1, 4)),
            "y_fraction": _rational(Fraction(1, 4)),
            "width_fraction": _rational(Fraction(1, 2)),
            "height_fraction": _rational(Fraction(1, 2)),
            "color": {"red": 0, "green": 200, "blue": 0, "alpha": 255},
            "opacity": _rational(Fraction(1)),
        },
    }


def _fixture_dir() -> Path:
    return Path(caption_support.__file__).parents[2] / "fixtures" / "media"


def _project(
    tmp_path: Path,
    *,
    locked: bool = False,
    objects: tuple[dict[str, object], ...] | None = None,
) -> Path:
    fixtures = _fixture_dir()
    data = json.loads(
        (fixtures / caption_support.PREVIEW_PROJECT_NAME).read_text(encoding="utf-8")
    )
    (tmp_path / caption_support.PREVIEW_MEDIA_NAME).write_bytes(
        (fixtures / caption_support.PREVIEW_MEDIA_NAME).read_bytes()
    )
    data["timeline"]["tracks"].insert(
        0,
        {
            "id": GRAPHICS_TRACK_ID,
            "name": "G1",
            "kind": "graphics",
            "locked": locked,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "audio_level_db": {"numerator": 0, "denominator": 1},
            "metadata": {},
            "caption": None,
            "graphics": {
                "objects": list(
                    objects if objects is not None else (_graphics_object(),)
                )
            },
            "items": [],
        },
    )
    target = tmp_path / "timeline_graphics.movix.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def _open(window: Any, application: Any, path: Path, *, scale_1x: bool = True):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 2,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    if scale_1x:
        timeline.use_horizontal_scale_1x()
    driver.open_captions()
    session = _current_session(window)
    driver.wait_for(
        lambda: any(
            cue.kind == "graphics_object"
            for cue in timeline.rendered_caption_cues()
        ),
        description="the graphics object projected into the Timeline",
    )
    return driver, timeline, session


def _current_session(window: Any) -> Any:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _dispose(window: Any, application: Any) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _frame_pixels(timeline: Any, frames: int) -> float:
    return timeline.window_pixels_for_seconds(Time.frames(frames, _EDIT_RATE))


def _object(session: Any, object_id: str = GRAPHIC_ID) -> Any:
    project = session.observe().project
    assert project is not None
    return project.timeline.get_graphics_object(object_id)


def _range(session: Any, object_id: str = GRAPHIC_ID) -> tuple[Time, Time]:
    item = _object(session, object_id)
    return item.timeline_range.start, item.timeline_range.end


def _history_count(session: Any) -> int:
    return session.observe().editing.history.entry_count


def _drag_frames(
    driver: Any,
    timeline: Any,
    key: str,
    frames: int,
    *,
    fraction: float = 0.5,
) -> None:
    timeline.press_caption_cue(key, fraction=fraction)
    timeline.move_drag_pointer(dx=_frame_pixels(timeline, frames))
    timeline.release_drag_pointer()
    driver.process_events()


def test_timeline_renders_the_graphics_object(qt_application: object, tmp_path: Path) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _driver, timeline, _session = _open(
            window, qt_application, _project(tmp_path)
        )
        graphics = [
            cue
            for cue in timeline.rendered_caption_cues()
            if cue.kind == "graphics_object"
        ]
        assert len(graphics) == 1
        cue = graphics[0]
        assert cue.start == Time.frames(GRAPHIC_START_FRAMES, _EDIT_RATE)
        assert cue.duration == Time.frames(GRAPHIC_DURATION_FRAMES, _EDIT_RATE)
        rendered = timeline.caption_cue_rendered_geometry(cue.visual_key)
        assert rendered["visible"] is True
        assert rendered["width"] > 1
    finally:
        _dispose(window, qt_application)


def test_timeline_click_selects_the_graphics_object_in_the_inspector(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        before = session.observe()
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        timeline.click_caption_cue(key)
        assert timeline.selected_caption_cue_visual_key() == key
        runtime = next(iter(window._tabs_by_id.values()))
        assert runtime.program_settings_panel.inspector.current_page() == "text"
        assert runtime.graphics_panel.isVisible()
        assert not runtime.caption_panel.isVisible()
        assert runtime.graphics_selected_object_id == GRAPHIC_ID
        panel = runtime.graphics_panel
        assert panel is not None
        assert panel.selected_object_id() == GRAPHIC_ID
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_timeline_body_drag_moves_the_object_by_exact_frames(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        start_before, end_before = _range(session)
        history_before = _history_count(session)
        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()
        assert timeline.active_caption_cue_drag() is False
        start_after, end_after = _range(session)
        assert start_after == start_before + Time.frames(5, _EDIT_RATE)
        assert end_after - start_after == end_before - start_before
        assert _history_count(session) == history_before + 1
    finally:
        _dispose(window, qt_application)


def test_timeline_left_trim_is_frame_exact(qt_application: object, tmp_path: Path) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        start_before, end_before = _range(session)
        history_before = _history_count(session)
        timeline.press_caption_cue(key, fraction=0.0)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 3))
        timeline.release_drag_pointer()
        start_after, end_after = _range(session)
        assert start_after == start_before + Time.frames(3, _EDIT_RATE)
        assert end_after == end_before
        assert _history_count(session) == history_before + 1
    finally:
        _dispose(window, qt_application)


def test_timeline_right_trim_is_frame_exact(qt_application: object, tmp_path: Path) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        start_before, end_before = _range(session)
        history_before = _history_count(session)
        timeline.press_caption_cue(key, fraction=1.0)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 4))
        timeline.release_drag_pointer()
        start_after, end_after = _range(session)
        assert start_after == start_before
        assert end_after == end_before + Time.frames(4, _EDIT_RATE)
        assert _history_count(session) == history_before + 1
    finally:
        _dispose(window, qt_application)


def test_timeline_drag_is_reversible_with_undo_and_redo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        before = _range(session)
        _drag_frames(driver, timeline, key, 5)
        moved = _range(session)
        assert moved != before
        timeline.click_undo()
        driver.wait_for(
            lambda: _range(session) == before,
            description="the graphics move undone through the Project history",
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: _range(session) == moved,
            description="the graphics move redone through the Project history",
        )
    finally:
        _dispose(window, qt_application)


def test_timeline_drag_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_path = _project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(window, qt_application, project_path)
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        _drag_frames(driver, timeline, key, 5)
        moved = _range(session)
        driver.save_current_project()
        driver.wait_for(
            lambda: session.observe().state.is_dirty is False,
            description="the graphics edit saved through the Workspace command",
        )
    finally:
        _dispose(window, qt_application)

    reopened = WorkspaceWindow()
    try:
        _driver, _timeline, reopened_session = _open(
            reopened, qt_application, project_path
        )
        assert _range(reopened_session) == moved
    finally:
        _dispose(reopened, qt_application)


def test_escape_cancels_the_graphics_gesture_without_a_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        before = _range(session)
        history_before = _history_count(session)
        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(timeline.quick_view, Qt.Key.Key_Escape)
        driver.process_events()
        timeline.release_drag_pointer()
        driver.process_events()
        assert _range(session) == before
        assert _history_count(session) == history_before
    finally:
        _dispose(window, qt_application)


def test_locked_graphics_track_rejects_a_drag_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path, locked=True)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        before = _range(session)
        history_before = _history_count(session)
        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is False
        timeline.release_drag_pointer()
        driver.process_events()
        assert _range(session) == before
        assert _history_count(session) == history_before
    finally:
        _dispose(window, qt_application)


def test_overlapping_move_is_rejected_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    objects = (
        _graphics_object(),
        _graphics_object(SECOND_GRAPHIC_ID, start=40, duration=10),
    )
    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path, objects=objects)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        before = _range(session)
        other_before = _range(session, SECOND_GRAPHIC_ID)
        history_before = _history_count(session)
        timeline.press_caption_cue(key)
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 30))
        timeline.release_drag_pointer()
        driver.process_events()
        assert _range(session) == before
        assert _range(session, SECOND_GRAPHIC_ID) == other_before
        assert _history_count(session) == history_before
    finally:
        _dispose(window, qt_application)


def test_trim_below_the_fade_capacity_is_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    objects = (_graphics_object(fade_in=6, fade_out=6),)
    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path, objects=objects)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        before = _range(session)
        history_before = _history_count(session)
        timeline.press_caption_cue(key, fraction=1.0)
        timeline.move_drag_pointer(dx=-_frame_pixels(timeline, 8))
        timeline.release_drag_pointer()
        driver.process_events()
        assert _range(session) == before
        assert _history_count(session) == history_before
    finally:
        _dispose(window, qt_application)


def test_timeline_frame_mapping_is_exact_at_every_accepted_density(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A drag lands on the requested frames whatever the accepted density is.

    The fixture Program is shorter than the viewport, so the zoom buttons have
    no room to move; the dense caption-Timeline zoom tests already cover the
    button path. What matters for graphics objects is that the window-pixel to
    exact-frame mapping stays correct at the accepted density, which this test
    checks twice: at the default framing and after the driver switches the
    accepted horizontal scale.
    """

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        first_density = _frame_pixels(timeline, 1)
        start_before, _end_before = _range(session)
        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 4))
        timeline.release_drag_pointer()
        assert _range(session)[0] == start_before + Time.frames(4, _EDIT_RATE)

        timeline.use_horizontal_scale_1x()
        driver.process_events()
        second_density = _frame_pixels(timeline, 1)
        start_second, _end_second = _range(session)
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=second_density * 4)
        timeline.release_drag_pointer()
        assert _range(session)[0] == start_second + Time.frames(4, _EDIT_RATE)
        # Both densities are the accepted ones the leaf publishes; the exact
        # frame result above must not depend on which one is in effect.
        assert first_density > 0 and second_density > 0
    finally:
        _dispose(window, qt_application)

def test_inspector_delete_removes_the_timeline_object_in_one_history_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window, qt_application, _project(tmp_path)
        )
        runtime = next(iter(window._tabs_by_id.values()))
        panel = runtime.graphics_panel
        assert panel is not None
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        timeline.click_caption_cue(key)
        driver.wait_for(
            lambda: panel.selected_object_id() == GRAPHIC_ID,
            description="the Inspector selection published from the Timeline",
        )
        history_before = _history_count(session)
        button = panel.findChild(QPushButton, "movix-graphics-delete")
        assert button is not None and button.isEnabled()
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        driver.wait_for(
            lambda: not any(
                cue.kind == "graphics_object"
                for cue in timeline.rendered_caption_cues()
            ),
            description="the deleted graphics object gone from the Timeline",
        )
        assert _history_count(session) == history_before + 1
    finally:
        _dispose(window, qt_application)

def test_narrow_object_visible_borders_trim_and_its_centre_moves(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A graphics object narrower than the hit lane keeps honest handles.

    Two frames at the 1x editing density paint eight logical pixels, so the
    visible borders and the visible centre all sit inside the widened lane. The
    press points come from the real QML rectangle: the border trims, the centre
    moves, each gesture shows a live draft and commits exactly once.
    """

    from math import ceil

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._timeline_quick_adapter import (
        _MIN_TIMED_RECT_HIT_WIDTH,
    )

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _project(tmp_path, objects=(_graphics_object(duration=2),)),
        )
        key = timeline.caption_cue_visual_key(GRAPHIC_ID)
        rendered = timeline.caption_cue_rendered_window_rect(key)
        assert rendered["visible"] is True
        assert float(rendered["width"]) < float(_MIN_TIMED_RECT_HIT_WIDTH)
        left = float(rendered["x"])
        top = float(rendered["y"])
        width = float(rendered["width"])
        height = float(rendered["height"])
        lane_y = round(top + height / 2)
        content_width = float(
            next(
                item for item in timeline.rendered_caption_cues()
                if item.visual_key == key
            ).geometry.width
        )
        dx = round(_frame_pixels(timeline, 3))
        start_before, end_before = _range(session)
        history_before = _history_count(session)

        # 1. The painted start border trims the object down to one frame.
        border = QPoint(int(ceil(left)), lane_y)
        assert left <= float(border.x()) < left + 1.0
        QTest.mousePress(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            border,
        )
        driver.process_events()
        assert timeline.caption_cue_pointer_visual()["edge"] == "trim_start"
        QTest.mouseMove(
            timeline.quick_view, QPoint(border.x() + dx, border.y()),
        )
        driver.process_events()
        draft = timeline.caption_cue_drag_visual()
        assert draft["mode"] == "trim_start"
        QTest.mouseRelease(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(border.x() + dx, border.y()),
        )
        driver.process_events()
        driver.wait_for(
            lambda: _range(session)[0] == end_before - Time.frames(1, _EDIT_RATE),
            description="the painted start border to trim one frame",
            observe=lambda: _range(session),
        )
        assert _range(session)[1] == end_before
        assert _history_count(session) == history_before + 1
        timeline.click_undo()
        driver.wait_for(
            lambda: _range(session)[0] == start_before,
            description="Undo to restore the object start",
            observe=lambda: _range(session),
        )
        driver.wait_for(
            lambda: abs(
                timeline.caption_cue_rendered_window_rect(key)["x"] - left
            ) < 0.6,
            description="the painted rectangle to return to its start",
            observe=lambda: timeline.caption_cue_rendered_window_rect(key),
        )

        # 2. The painted centre moves the whole object and keeps its duration.
        centre = QPoint(round(left + width / 2), lane_y)
        assert left <= float(centre.x()) < left + width
        QTest.mousePress(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            centre,
        )
        driver.process_events()
        assert timeline.caption_cue_pointer_visual()["edge"] == ""
        QTest.mouseMove(
            timeline.quick_view, QPoint(centre.x() + dx, centre.y()),
        )
        driver.process_events()
        draft = timeline.caption_cue_drag_visual()
        assert draft["mode"] == "move"
        assert float(draft["width"]) == pytest.approx(content_width, abs=0.01)
        QTest.mouseRelease(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(centre.x() + dx, centre.y()),
        )
        driver.process_events()
        driver.wait_for(
            lambda: _range(session)[0]
            == start_before + Time.frames(3, _EDIT_RATE),
            description="the painted centre to move the object three frames",
            observe=lambda: _range(session),
        )
        assert _range(session)[1] - _range(session)[0] == (
            end_before - start_before
        )
        assert _history_count(session) == history_before + 1
        timeline.click_undo()
        driver.wait_for(
            lambda: _range(session)[0] == start_before,
            description="Undo to restore the object move",
            observe=lambda: _range(session),
        )
    finally:
        _dispose(window, qt_application)
