"""Semantic Qt tests for caption cue rectangles on the Timeline.

Every user intent here is produced through the real Workspace controls:
``WorkspaceDriver`` + ``TimelineDriver`` locate the real widgets and use
``QTest`` mouse/keyboard input, and every assertion reads the real Core
Project, the unified history or the accepted immutable render envelope.

Covered: cue display inside the Caption Track lane, click selection shared with
the Inspector list, frame-exact body move, both-edge trim, overlap rejection
with zero side effects, Escape cancel, locked-Track refusal, Undo/Redo,
Save/Reopen and zoom/scroll mapping.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._project_codec import project_to_bytes  # noqa: E402

_EDIT_RATE = FrameRate(25, 1)
_CAPTION_TRACK_ID = "track-s1"


def _flavor():
    from movix.core import MediaPathFlavor

    import os

    return (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )


def _cue(cue_id: str, text: str, start: int, end: int) -> CaptionCue:
    return CaptionCue(
        cue_id,
        text,
        TimeRange.from_start_end(
            Time.frames(start, _EDIT_RATE),
            Time.frames(end, _EDIT_RATE),
        ),
    )


def _base_project() -> Project:
    return Project.create(
        name="Caption Timeline",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-caption-timeline",
        sequence_id="sequence-caption-timeline",
        timeline_id="timeline-caption-timeline",
    )


def _write(path: Path, project: Project) -> Path:
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _caption_project(path: Path) -> Path:
    """One main Media Track plus one Caption Track with two exact cues."""

    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.add_track(
        track_id=_CAPTION_TRACK_ID,
        name="S1",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en"),
            CaptionStyle.default(font_family="Inter"),
            (
                _cue("cue-a", "First cue", 25, 75),
                _cue("cue-b", "Second cue", 100, 150),
            ),
        ),
    )
    return _write(path, project)


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _project_of(session: object) -> Project:
    project = session.observe().project
    assert project is not None
    return project


def _cue_of(session: object, cue_id: str) -> CaptionCue:
    track = _project_of(session).timeline.get_track(_CAPTION_TRACK_ID)
    assert track.caption is not None
    return track.get_caption_cue(cue_id)


def _open(window: object, application: object, path: Path):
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
    timeline.use_horizontal_scale_1x()
    driver.open_captions()
    return driver, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _frame_pixels(timeline: object, frames: int) -> float:
    """Return the accepted window-pixel width of one frame count."""

    return timeline.window_pixels_for_seconds(
        Time.frames(frames, _EDIT_RATE)
    )


def _cue_key(timeline: object, cue_id: str) -> str:
    return timeline.caption_cue_visual_key(cue_id)


def test_caption_cues_render_inside_the_caption_lane(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "cues.movix"),
        )
        cue_keys = timeline.rendered_caption_cue_keys()
        assert cue_keys == (
            _cue_key(timeline, "cue-a"),
            _cue_key(timeline, "cue-b"),
        )
        # Both cues carry the projected label text and the owning lane.
        cues = timeline.rendered_caption_cues()
        assert [cue.label for cue in cues] == ["First cue", "Second cue"]
        track_index = timeline.track_index(_CAPTION_TRACK_ID)
        track = timeline.rendered_tracks()[track_index]
        for cue in cues:
            assert cue.track_visual_key == track.visual_key
            assert track.geometry.y <= cue.geometry.y
            assert (
                cue.geometry.y + cue.geometry.height
                <= track.geometry.y + track.geometry.height
            )

        # The real QML leaf drew one rectangle per cue, inside the drawn lane.
        lane = timeline.lane_rendered_geometry(track.visual_key)
        for cue in cues:
            rendered = timeline.caption_cue_rendered_geometry(cue.visual_key)
            assert rendered["visible"] is True
            assert rendered["width"] > 1
            assert lane["y"] <= rendered["y"]
            assert rendered["y"] + rendered["height"] <= (
                lane["y"] + lane["height"]
            )

        # Nothing here changed the Project.
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_clicking_a_cue_selects_it_in_the_timeline_and_the_inspector(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "select.movix"),
        )
        before = session.observe()
        labels = driver.caption_cue_labels()
        assert len(labels) == 2

        # Timeline -> Inspector: clicking the second cue rectangle highlights
        # the same row in the caption Inspector list.
        timeline.click_caption_cue(_cue_key(timeline, "cue-b"))
        runtime = window._current_runtime()
        assert runtime.program_settings_panel.inspector.current_page() == "captions"
        assert runtime.caption_panel.isVisible()
        assert not runtime.graphics_panel.isVisible()
        assert timeline.selected_caption_cue_visual_key() == _cue_key(
            timeline, "cue-b"
        )
        driver.wait_for(
            lambda: driver.selected_caption_cue_label() == labels[1],
            description="Inspector list to follow the Timeline cue selection",
            observe=driver.selected_caption_cue_label,
        )
        assert ":selected" in timeline.caption_cue_rendered_summary()

        # Inspector -> Timeline: choosing a row in the list highlights the same
        # cue rectangle on the Timeline.
        driver.select_caption_cue(0)
        driver.wait_for(
            lambda: timeline.selected_caption_cue_visual_key()
            == _cue_key(timeline, "cue-a"),
            description="Timeline to follow the Inspector cue selection",
            observe=timeline.selected_caption_cue_visual_key,
        )
        summary = timeline.caption_cue_rendered_summary()
        assert f"{_cue_key(timeline, 'cue-a')}:selected" in summary
        assert f"{_cue_key(timeline, 'cue-b')}:idle" in summary

        # A selection is session-only: no history, dirty or revision change.
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_dragging_a_cue_body_moves_it_on_exact_frames(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "move.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        before = session.observe()
        origin_x = timeline.caption_cue_rendered_geometry(key)["x"]

        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is True
        # Five exact frames at the accepted density.
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()
        assert timeline.active_caption_cue_drag() is False

        driver.wait_for(
            lambda: _cue_of(session, "cue-a").start == Time.frames(30, _EDIT_RATE),
            description="cue body move to land on frame 30",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        moved = _cue_of(session, "cue-a")
        # The duration is preserved and both boundaries stay frame aligned.
        assert moved.timeline_range == TimeRange.from_start_end(
            Time.frames(30, _EDIT_RATE),
            Time.frames(80, _EDIT_RATE),
        )
        assert moved.text == "First cue"
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count + 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True

        # The committed rectangle really moved by five frames on screen.
        driver.wait_for(
            lambda: timeline.caption_cue_rendered_geometry(key)["x"] > origin_x,
            description="cue rectangle to follow the committed time",
            observe=lambda: timeline.caption_cue_rendered_geometry(key)["x"],
        )
        assert timeline.caption_cue_rendered_geometry(key)["x"] == (
            origin_x + _frame_pixels(timeline, 5)
        )
    finally:
        _dispose(window, qt_application)


def test_dragging_the_start_edge_trims_only_the_start(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "trim-start.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        timeline.press_caption_cue(key, fraction=0.0)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()

        driver.wait_for(
            lambda: _cue_of(session, "cue-a").start == Time.frames(30, _EDIT_RATE),
            description="cue start trim to land on frame 30",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        trimmed = _cue_of(session, "cue-a")
        # The end boundary and the text are untouched.
        assert trimmed.timeline_range == TimeRange.from_start_end(
            Time.frames(30, _EDIT_RATE),
            Time.frames(75, _EDIT_RATE),
        )
        assert trimmed.text == "First cue"
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_dragging_the_end_edge_trims_only_the_end(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "trim-end.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        timeline.press_caption_cue(key, fraction=1.0)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()

        driver.wait_for(
            lambda: _cue_of(session, "cue-a").end == Time.frames(80, _EDIT_RATE),
            description="cue end trim to land on frame 80",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        trimmed = _cue_of(session, "cue-a")
        assert trimmed.timeline_range == TimeRange.from_start_end(
            Time.frames(25, _EDIT_RATE),
            Time.frames(80, _EDIT_RATE),
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_overlapping_cue_move_is_rejected_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "overlap.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        before = session.observe()
        origin = timeline.caption_cue_rendered_geometry(key)

        # Moving the first cue to frame 100 would overlap the second cue.
        timeline.press_caption_cue(key)
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 75))
        timeline.release_drag_pointer()

        driver.wait_for(
            lambda: timeline.root._rejection_visual is not None,
            description="structured cue rejection to be shown",
            observe=lambda: timeline.root._rejection_visual,
        )
        rejection = timeline.root._rejection_visual
        assert rejection is not None
        assert "caption_overlap" in rejection["code"]
        assert rejection["visualKey"] == key

        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert _cue_of(session, "cue-a").timeline_range == TimeRange.from_start_end(
            Time.frames(25, _EDIT_RATE),
            Time.frames(75, _EDIT_RATE),
        )
        # The pre-drag geometry is still what the leaf draws.
        assert timeline.caption_cue_rendered_geometry(key) == origin
        assert timeline.last_caption_cue_request() is not None
    finally:
        _dispose(window, qt_application)


def test_escape_cancels_a_cue_drag_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "escape.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        before = session.observe()
        origin = timeline.caption_cue_rendered_geometry(key)

        timeline.press_caption_cue(key)
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 10))
        assert timeline.caption_cue_drag_visual() != {}
        timeline.cancel_drag_with_escape()

        assert timeline.active_caption_cue_drag() is False
        assert timeline.caption_cue_drag_visual() == {}
        assert timeline.last_caption_cue_request() is None
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert _cue_of(session, "cue-a").timeline_range == TimeRange.from_start_end(
            Time.frames(25, _EDIT_RATE),
            Time.frames(75, _EDIT_RATE),
        )
        assert timeline.caption_cue_rendered_geometry(key) == origin
        # The window-level Escape shortcut is restored after the gesture.
        assert window._window_chrome.titlebar._fullscreen_escape.isEnabled()
    finally:
        _dispose(window, qt_application)


def test_locked_caption_track_refuses_to_dispatch(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "locked.movix"),
        )
        timeline.toggle_track_lock(timeline.track_index(_CAPTION_TRACK_ID))
        driver.wait_for(
            lambda: timeline.track_lock_active(
                timeline.track_index(_CAPTION_TRACK_ID)
            ),
            description="caption track to be locked",
            observe=lambda: timeline.track_lock_active(
                timeline.track_index(_CAPTION_TRACK_ID)
            ),
        )
        key = _cue_key(timeline, "cue-a")
        before = session.observe()
        origin = timeline.caption_cue_rendered_geometry(key)
        # A locked Caption Track still shows its cues.
        assert key in timeline.rendered_caption_cue_keys()
        assert ":locked" in timeline.caption_cue_rendered_summary()

        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is False
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 10))
        timeline.release_drag_pointer()

        rejection = timeline.root._rejection_visual
        assert rejection is not None
        assert rejection["visualKey"] == key
        assert rejection["code"] == "caption_cue_locked"
        assert timeline.last_caption_cue_request() is None
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert _cue_of(session, "cue-a").timeline_range == TimeRange.from_start_end(
            Time.frames(25, _EDIT_RATE),
            Time.frames(75, _EDIT_RATE),
        )
        assert timeline.caption_cue_rendered_geometry(key) == origin
    finally:
        _dispose(window, qt_application)


def test_undo_and_redo_restore_the_exact_cue_boundaries(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "undo.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        origin_x = timeline.caption_cue_rendered_geometry(key)["x"]
        timeline.press_caption_cue(key)
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: _cue_of(session, "cue-a").start == Time.frames(30, _EDIT_RATE),
            description="cue move to commit",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )

        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _cue_of(session, "cue-a").start == Time.frames(25, _EDIT_RATE),
            description="Undo to restore the cue start",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        assert _cue_of(session, "cue-a").timeline_range == TimeRange.from_start_end(
            Time.frames(25, _EDIT_RATE),
            Time.frames(75, _EDIT_RATE),
        )
        driver.wait_for(
            lambda: timeline.caption_cue_rendered_geometry(key)["x"] == origin_x,
            description="Undo to restore the cue rectangle",
            observe=lambda: timeline.caption_cue_rendered_geometry(key)["x"],
        )

        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _cue_of(session, "cue-a").start == Time.frames(30, _EDIT_RATE),
            description="Redo to replay the cue move",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        assert _cue_of(session, "cue-a").timeline_range == TimeRange.from_start_end(
            Time.frames(30, _EDIT_RATE),
            Time.frames(80, _EDIT_RATE),
        )
        assert timeline.caption_cue_rendered_geometry(key)["x"] == (
            origin_x + _frame_pixels(timeline, 5)
        )
    finally:
        _dispose(window, qt_application)


def test_save_and_reopen_reproduce_the_cue_boundaries(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _caption_project(tmp_path / "save.movix")
    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(window, qt_application, path)
        key = _cue_key(timeline, "cue-a")
        timeline.press_caption_cue(key)
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: _cue_of(session, "cue-a").start == Time.frames(30, _EDIT_RATE),
            description="cue move to commit",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        saved_x = timeline.caption_cue_rendered_geometry(key)["x"]
        driver.save_current_project()
        driver.wait_for(
            lambda: session.observe().state.is_dirty is False,
            description="saved project to clear its dirty flag",
            observe=lambda: session.observe().state.is_dirty,
        )
    finally:
        _dispose(window, qt_application)

    reopened = WorkspaceWindow()
    try:
        reopened_driver, reopened_timeline, reopened_session = _open(
            reopened,
            qt_application,
            path,
        )
        # The exact boundaries survive the round trip.
        assert _cue_of(
            reopened_session, "cue-a"
        ).timeline_range == TimeRange.from_start_end(
            Time.frames(30, _EDIT_RATE),
            Time.frames(80, _EDIT_RATE),
        )
        assert _cue_of(reopened_session, "cue-a").text == "First cue"
        assert _cue_of(
            reopened_session, "cue-b"
        ).timeline_range == TimeRange.from_start_end(
            Time.frames(100, _EDIT_RATE),
            Time.frames(150, _EDIT_RATE),
        )
        # And the reopened Timeline draws the cue in the same place, with the
        # same Inspector row text.
        reopened_key = _cue_key(reopened_timeline, "cue-a")
        assert reopened_timeline.caption_cue_rendered_geometry(
            reopened_key
        )["x"] == saved_x
        assert reopened_driver.caption_cue_labels()[0].endswith("First cue")
        assert reopened_session.observe().editing.history.entry_count == 0
    finally:
        _dispose(reopened, qt_application)


def _assert_cue_rect_matches_projection(timeline: object, key: str) -> None:
    """The drawn rectangle is exactly the accepted projection at this viewport."""

    cue = next(
        item for item in timeline.rendered_caption_cues() if item.visual_key == key
    )
    scale = timeline.viewport_scale()
    rendered = timeline.caption_cue_rendered_geometry(key)
    assert rendered["x"] == pytest.approx(float(cue.geometry.x * scale))
    assert rendered["width"] == pytest.approx(float(cue.geometry.width * scale))
    assert rendered["height"] == pytest.approx(float(cue.geometry.height))
    # The adapter's own hit mapping is derived from the same projection plus the
    # accepted viewport scroll, so the hit lane can never drift from the paint.
    envelope = timeline.root._input_envelope()
    left, _top, width, _height = timeline.root._caption_cue_window_geometry(
        cue, envelope
    )
    assert float(left) == pytest.approx(
        float(
            128
            + envelope.viewport_visual.framing_inset_x
            + cue.geometry.x * scale
            - envelope.viewport_visual.pixel_scroll_x
        )
    )
    point = timeline.caption_cue_window_point(key)
    assert float(left) <= float(point.x()) <= float(left + width)


def test_zoom_and_scroll_keep_the_cue_hit_area_on_the_drawn_rectangle(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open(
            window,
            qt_application,
            _caption_project(tmp_path / "zoom.movix"),
        )
        key = _cue_key(timeline, "cue-a")
        _assert_cue_rect_matches_projection(timeline, key)

        # Zoom is a Timeline-scope command: the real cue click also hands focus
        # back to the Timeline surface before the toolbar is used.
        timeline.click_caption_cue(key)
        timeline.zoom_in_until_scale_at_least(3.0)
        assert timeline.viewport_scale() >= Fraction(3, 1)
        _assert_cue_rect_matches_projection(timeline, key)

        # Horizontal scrolling must keep the drawn rectangle, the hit lane and
        # the semantic pointer mapping in agreement.
        if timeline.horizontal_scrollbar_active():
            timeline.scroll_horizontal_steps(3)
            _assert_cue_rect_matches_projection(timeline, key)

        # A click at the projected window point still hits the cue, and a body
        # drag still commits one frame-exact move at the new density.
        timeline.click_caption_cue(key)
        assert timeline.selected_caption_cue_visual_key() == key
        before = _cue_of(session, "cue-a").timeline_range
        timeline.press_caption_cue(key)
        assert timeline.active_caption_cue_drag() is True
        timeline.move_drag_pointer(dx=_frame_pixels(timeline, 5))
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: _cue_of(session, "cue-a").timeline_range != before,
            description="zoomed cue drag to commit",
            observe=lambda: _cue_of(session, "cue-a").timeline_range,
        )
        _assert_cue_rect_matches_projection(timeline, key)

        # A real page scroll really moves the accepted offset, and the drawn
        # rectangle, the hit lane and the semantic pointer mapping stay in
        # agreement while it does.
        if timeline.horizontal_scrollbar_active():
            timeline.scroll_horizontal_page(1)
            driver.wait_for(
                lambda: timeline.viewport_offset_x() > 0,
                description="horizontal page scroll to move the viewport",
                observe=timeline.viewport_offset_x,
            )
            _assert_cue_rect_matches_projection(timeline, key)
            timeline.scroll_horizontal_page(-1)
            _assert_cue_rect_matches_projection(timeline, key)
    finally:
        _dispose(window, qt_application)


def _narrow_cue_project(path: Path) -> Path:
    """One Caption Track holding a single one-frame cue.

    One frame at 25 fps is 0.04 s, so at the 1x editing density a cue paints
    four logical pixels wide: narrower than the shared minimum pointer lane and
    therefore the exact case where the hit target is wider than the rectangle.
    """

    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.add_track(
        track_id=_CAPTION_TRACK_ID,
        name="S1",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en"),
            CaptionStyle.default(font_family="Inter"),
            (_cue("cue-narrow", "Now", 50, 51),),
        ),
    )
    return _write(path, project)


def test_sub_pixel_caption_cue_uses_the_shared_minimum_hit_lane(
    qt_application: object, tmp_path: Path,
) -> None:
    """The minimum timed-rectangle lane also serves the original cue family.

    Caption cues, Graphics objects, effect bars and transitions resolve through
    one hit loop, so the lane's bounds are proved here on a cue whose drawn
    rectangle is far narrower than the lane: a press outside the lane does not
    select it, and a press inside the lane but outside the drawn rectangle
    selects it. This is a **reachability** case only; the visible-border trim
    and visible-centre move are proved from the painted rectangle by
    ``test_short_cue_visible_borders_trim_and_its_centre_moves``.
    """

    from math import floor

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._timeline_quick_adapter import (
        _MIN_TIMED_RECT_HIT_WIDTH,
        _TIMED_RECT_GRIP_REACH,
    )

    window = WorkspaceWindow()
    try:
        path = _narrow_cue_project(tmp_path / "narrow-cue.movix")
        driver, timeline, session = _open(window, qt_application, path)
        key = _cue_key(timeline, "cue-narrow")
        baseline = session.observe()
        envelope = timeline.root._input_envelope()
        cue = next(
            item
            for item in envelope.snapshot.caption_cues
            if item.visual_key == key
        )
        left, top, width, height = (
            timeline.root._caption_cue_window_geometry(cue, envelope)
        )
        left, top, width, height = (
            float(left), float(top), float(width), float(height),
        )
        assert width < float(_MIN_TIMED_RECT_HIT_WIDTH), width
        grow = max(
            float(_TIMED_RECT_GRIP_REACH),
            (float(_MIN_TIMED_RECT_HIT_WIDTH) - width) / 2,
        )
        assert grow >= 2.0
        lane_left = left - grow

        # The lane is bounded, so a press outside it never selects the cue.
        beyond_x = floor(lane_left) - 3
        assert beyond_x < lane_left
        QTest.mouseClick(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(beyond_x, round(top + height / 2)),
        )
        driver.process_events()
        assert timeline.selected_caption_cue_visual_key() is None
        assert session.observe().state == baseline.state

        outside_x = floor(left) - 1
        assert outside_x < left
        assert lane_left <= outside_x
        QTest.mouseClick(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(round(outside_x), round(top + height / 2)),
        )
        driver.process_events()
        assert timeline.selected_caption_cue_visual_key() == key
        after = session.observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
        assert _cue_of(session, "cue-narrow").timeline_range == (
            baseline.project.timeline.get_track(_CAPTION_TRACK_ID)
            .get_caption_cue("cue-narrow").timeline_range
        )
    finally:
        _dispose(window, qt_application)


def _short_cue_project(path: Path) -> Path:
    """One Caption Track holding a single two-frame cue.

    Two frames at 25 fps are 0.08 s, so at the 1x editing density the cue paints
    eight logical pixels: narrower than the shared minimum pointer lane. Both
    visible borders and the visible centre are therefore inside the widened
    lane, which is exactly the case where a lane-derived mode used to turn the
    painted borders into body drags.
    """

    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.add_track(
        track_id=_CAPTION_TRACK_ID,
        name="S1",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en"),
            CaptionStyle.default(font_family="Inter"),
            (_cue("cue-short", "Now", 50, 52),),
        ),
    )
    return _write(path, project)


def test_short_cue_visible_borders_trim_and_its_centre_moves(
    qt_application: object, tmp_path: Path,
) -> None:
    """The painted border is a trim and the painted centre is the body.

    The cue is narrower than the widened lane, so the press points can only be
    the real QML rectangle: its left border trims, its centre moves, and each
    gesture publishes a live draft and exactly one transaction.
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
        path = _short_cue_project(tmp_path / "short-cue.movix")
        driver, timeline, session = _open(window, qt_application, path)
        key = _cue_key(timeline, "cue-short")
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
        baseline_history = (
            session.observe().editing.history.entry_count
        )

        def _drag_from(point: QPoint) -> None:
            QTest.mousePress(
                timeline.quick_view,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                point,
            )
            driver.process_events()
            QTest.mouseMove(
                timeline.quick_view, QPoint(point.x() + dx, point.y()),
            )
            driver.process_events()
            assert timeline.active_caption_cue_drag() is True
            QTest.mouseRelease(
                timeline.quick_view,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                QPoint(point.x() + dx, point.y()),
            )
            driver.process_events()

        # 1. The painted start border trims the start by three frames.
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
        QTest.mouseRelease(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            border,
        )
        driver.process_events()
        _drag_from(border)
        driver.wait_for(
            lambda: _cue_of(session, "cue-short").timeline_range.start
            == Time.frames(51, _EDIT_RATE),
            description="the painted start border to trim one frame",
            observe=lambda: _cue_of(session, "cue-short").timeline_range,
        )
        assert _cue_of(session, "cue-short").timeline_range.duration == (
            Time.frames(1, _EDIT_RATE)
        )
        assert session.observe().editing.history.entry_count == (
            baseline_history + 1
        )
        timeline.click_undo()
        driver.wait_for(
            lambda: _cue_of(session, "cue-short").timeline_range.start
            == Time.frames(50, _EDIT_RATE),
            description="Undo to restore the cue start",
            observe=lambda: _cue_of(session, "cue-short").timeline_range,
        )
        driver.wait_for(
            lambda: abs(
                timeline.caption_cue_rendered_window_rect(key)["x"] - left
            ) < 0.6,
            description="the painted rectangle to return to its start",
            observe=lambda: timeline.caption_cue_rendered_window_rect(key),
        )

        # 2. The painted centre moves the whole cue and keeps its duration.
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
        QTest.mouseRelease(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            centre,
        )
        driver.process_events()
        QTest.mousePress(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            centre,
        )
        driver.process_events()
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
            lambda: _cue_of(session, "cue-short").timeline_range.start
            == Time.frames(53, _EDIT_RATE),
            description="the painted centre to move the cue three frames",
            observe=lambda: _cue_of(session, "cue-short").timeline_range,
        )
        assert _cue_of(session, "cue-short").timeline_range.duration == (
            Time.frames(2, _EDIT_RATE)
        )
        assert session.observe().editing.history.entry_count == (
            baseline_history + 1
        )
        timeline.click_undo()
        driver.wait_for(
            lambda: _cue_of(session, "cue-short").timeline_range.start
            == Time.frames(50, _EDIT_RATE),
            description="Undo to restore the cue move",
            observe=lambda: _cue_of(session, "cue-short").timeline_range,
        )
    finally:
        _dispose(window, qt_application)
