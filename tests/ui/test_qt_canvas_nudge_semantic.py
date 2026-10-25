"""Canvas arrow-key nudge: one gesture, one transform command, no new policy."""

from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.test_clip_compositing_editor_semantic import (
    _compositing,
    _project,
    _select,
)
from tests.ui.test_qt_workspace_window import _dispose_window


def _history_count(session: object) -> int:
    return int(session.observe().editing.history.entry_count)


def _clip_transform(session: object, clip_id: str):
    clip = session.observe().project.timeline.get_clip(clip_id)
    assert clip.compositing is not None
    return clip.compositing.transform


def test_canvas_arrow_keys_nudge_one_commit_per_gesture(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "nudge.movix")
        )
        window.resize(1_920, 1_080)
        driver.process_events()
        before = _compositing(session).transform
        origin_points = preview.composition_frame_points()
        preview.focus_composition()
        assert before.position_x == Fraction(0)

        # Two presses in one held-key gesture stay a preview only.
        preview.press_arrow("right", repeats=2)
        assert preview.is_nudging() is True
        assert _history_count(session) == 0
        moved_points = preview.composition_frame_points()
        assert moved_points != origin_points
        assert _compositing(session).transform == before

        # Resting the key commits exactly one transaction.
        driver.wait_for(
            lambda: _history_count(session) == 1,
            description="one arrow-key gesture to commit once",
        )
        assert preview.is_nudging() is False
        nudged = _compositing(session).transform
        assert nudged.position_x > before.position_x
        assert nudged.position_y == before.position_y

        # A shift press is the larger step and also commits once.
        preview.focus_composition()
        preview.press_arrow("down", shift=True)
        driver.wait_for(
            lambda: _history_count(session) == 2,
            description="one shift nudge to commit once",
        )
        dragged = _compositing(session).transform
        assert dragged.position_y > nudged.position_y
        assert (
            dragged.position_y - nudged.position_y
            > nudged.position_y - before.position_y
        )

        # One Undo restores the whole shift gesture, not one pixel of it.
        timeline.click_undo()
        assert _compositing(session).transform == nudged
        timeline.click_redo()
        assert _compositing(session).transform == dragged
    finally:
        _dispose_window(window, qt_application)


def test_canvas_arrow_keys_escape_and_stale_targets_drop_the_draft(
    qt_application, tmp_path: Path,
) -> None:
    from tests.ui.test_qt_inspector_navigation_semantic import (
        _open_two_clip_tab,
        _two_clip_project,
    )

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open_two_clip_tab(
            window, qt_application, _two_clip_project(
                tmp_path / "nudge-cancel.movix"
            )
        )
        preview = driver.preview()
        timeline.select_clip("clip-v1")
        driver.wait_for(
            preview.composition_frame_visible,
            description="composition frame for the first Clip",
        )
        before = _clip_transform(session, "clip-v1")
        preview.focus_composition()
        preview.press_arrow("left", repeats=3)
        assert preview.is_nudging() is True
        preview.escape_composition_drag()
        assert preview.is_nudging() is False
        assert _clip_transform(session, "clip-v1") == before
        assert _history_count(session) == 0

        # Switching the selected Clip drops the pending draft (target change).
        preview.press_arrow("up")
        assert preview.is_nudging() is True
        timeline.select_clip("clip-v2")
        driver.wait_for(
            lambda: preview.composition_projection() is not None
            and preview.composition_projection().clip_id == "clip-v2",
            description="the second Clip to own the monitor editor",
        )
        assert preview.is_nudging() is False
        assert _history_count(session) == 0
        assert _clip_transform(session, "clip-v1") == before
    finally:
        _dispose_window(window, qt_application)


def test_canvas_arrow_keys_keep_locked_and_timeline_focus_rules(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "nudge-locked.movix")
        )
        window.resize(1_920, 1_080)
        driver.process_events()
        before = _compositing(session).transform
        timeline.toggle_track_lock(0)
        driver.wait_for(
            lambda: session.observe().project.timeline.get_track(
                "track-v1"
            ).locked,
            description="the Track to become locked",
        )
        preview.focus_composition()
        preview.press_arrow("right")
        assert preview.is_nudging() is False
        assert _compositing(session).transform == before
        # Only the Track lock itself is a transaction; the nudge adds none.
        locked_count = _history_count(session)

        # With the Timeline focused the arrow keys keep their navigation role
        # and the canvas never sees them.
        timeline.focus_timeline()
        driver.process_events()
        QTest.keyClick(timeline.quick_view, Qt.Key.Key_Right)
        driver.process_events()
        assert preview.is_nudging() is False
        assert _compositing(session).transform == before
        assert _history_count(session) == locked_count
    finally:
        _dispose_window(window, qt_application)
