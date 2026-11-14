"""Focused regressions for Timeline hit priority and menu wheel ownership.

1. At the default ~120 second viewport a two-second Clip is only a few logical
   pixels wide, so its two fixed 14 logical-px edge lanes overlap. The card
   center must stay the body (``TE-REQ-042``/``TE-REQ-045``) instead of
   silently becoming a trim it did not ask for.
2. An open QML action menu owns the wheel so its Flickable can scroll an
   overflowing list without zooming or scrolling the Timeline underneath
   (``TE-REQ-041``/``TE-REQ-043``).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import Time, TimeRange

from tests.ui.support import WorkspaceDriver
from tests.ui.test_qt_timeline_slip_slide_semantic import (
    _current_session,
    _dispose,
    _item,
    _linked_project,
    _slide_project,
)

# Two fixed 14 logical-px edge lanes are 28 logical px together. A card
# narrower than that has overlapping lanes, which is the scenario under test.
_EDGE_LANE_PAIR_WIDTH = 28.0
_DEFAULT_DENSITY_CEILING = 0.1


def _open_at_default_density(
    window: object,
    application: object,
    path: Path,
):
    """Open a tab without touching any zoom control.

    Unlike the slip/slide helpers this keeps the shipped default viewport so a
    regression proves the real default-density behavior instead of an
    artificially zoomed one.
    """

    assert window.open_project(path) is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    return workspace, timeline, _current_session(window)


def test_default_density_narrow_clip_center_is_body(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, _session = _open_at_default_density(
            window,
            qt_application,
            _slide_project(tmp_path / "narrow-body.movix"),
        )
        assert float(timeline.viewport_scale()) < _DEFAULT_DENSITY_CEILING
        _left, width = timeline.card_window_bounds("clip-v1")
        assert width < _EDGE_LANE_PAIR_WIDTH

        # The visible card center is the only body on such a narrow card; it
        # must arm a move, never a duration edit.
        timeline.press_clip_body("clip-v1")
        assert timeline.pointer_mode() == "move"
        assert timeline.pointer_visual_key() == timeline.card_visual_key(
            "clip-v1"
        )
        assert timeline.selected_clip_ids() == ("clip-v1",)
        timeline.cancel_drag_with_escape()
        assert timeline.pointer_mode() is None
    finally:
        _dispose(window, qt_application)


def test_default_density_narrow_clip_edges_still_trim(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, _session = _open_at_default_density(
            window,
            qt_application,
            _slide_project(tmp_path / "narrow-edges.movix"),
        )
        timeline.press_clip_edge("clip-v1", "start")
        assert timeline.pointer_mode() == "trim_start"
        timeline.cancel_drag_with_escape()

        timeline.press_clip_edge("clip-v1", "end")
        assert timeline.pointer_mode() == "trim_end"
        timeline.cancel_drag_with_escape()
        assert timeline.pointer_mode() is None
    finally:
        _dispose(window, qt_application)


def test_default_density_narrow_clip_shared_seam_disambiguates(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, _session = _open_at_default_density(
            window,
            qt_application,
            _slide_project(tmp_path / "narrow-seam.movix"),
        )
        left, width = timeline.card_window_bounds("clip-v1")
        next_left, _next_width = timeline.card_window_bounds("clip-v2")
        seam = left + width
        assert next_left == pytest.approx(seam)

        # Entering the shared seam from its left side trims the left Clip end;
        # from the right side it trims the right Clip start.
        timeline.press_clip_edge("clip-v1", "end")
        assert timeline.pointer_mode() == "trim_end"
        assert timeline.pointer_visual_key() == timeline.card_visual_key(
            "clip-v1"
        )
        timeline.cancel_drag_with_escape()

        timeline.press_clip_edge("clip-v2", "start")
        assert timeline.pointer_mode() == "trim_start"
        assert timeline.pointer_visual_key() == timeline.card_visual_key(
            "clip-v2"
        )
        timeline.cancel_drag_with_escape()
    finally:
        _dispose(window, qt_application)


def test_default_density_linked_narrow_card_is_one_body(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, _session = _open_at_default_density(
            window,
            qt_application,
            _linked_project(tmp_path / "narrow-linked.movix"),
        )
        # Three linked A/V pairs stay three composite cards, one per pair.
        assert timeline.rendered_card_count() == 3
        timeline.press_clip_body("clip-v1")
        assert timeline.pointer_mode() == "move"
        assert timeline.pointer_visual_key() == timeline.card_visual_key(
            "clip-v1"
        )
        timeline.cancel_drag_with_escape()
    finally:
        _dispose(window, qt_application)


def test_default_density_narrow_clip_body_move_commits(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_at_default_density(
            window,
            qt_application,
            _slide_project(tmp_path / "narrow-move.movix"),
        )
        before = session.observe()
        duration = (
            _item(session, "clip-v1").timeline_range.end
            - _item(session, "clip-v1").timeline_range.start
        )

        # Drag the visible card body left far enough to clear the drag
        # threshold; the pointer delta is clamped to Timeline 0 by the owner.
        timeline.press_clip_body("clip-v1")
        assert timeline.pointer_mode() == "move"
        timeline.move_drag_pointer(dx=-20)
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.start
            == Time.zero(),
            description="narrow card body move to commit",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        after = session.observe()
        item = _item(session, "clip-v1")
        assert item.timeline_range.start == Time.zero()
        assert (
            item.timeline_range.end - item.timeline_range.start
        ) == duration
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        # ``TE-REQ-099``: a Track without the main Media identity has its
        # magnetic default off, so the body move keeps exact times and the
        # neighbour is neither compacted nor pushed.
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)


def _add_sequence_marker(workspace: object, timeline: object, session: object):
    timeline.open_ruler_marker_menu(content_pixels=100.0)
    timeline.click_marker_action("add_here")
    workspace.wait_for(
        lambda: len(session.observe().project.sequence.markers) == 1,
        description="one sequence marker to appear",
        observe=lambda: len(session.observe().project.sequence.markers),
    )
    return session.observe().project.sequence.markers[0]


def test_track_menu_wheel_is_owned_by_the_menu(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, _session = _open_at_default_density(
            window,
            qt_application,
            _linked_project(tmp_path / "track-menu-wheel.movix"),
        )
        timeline._open_track_menu(0)
        assert timeline.menu_is_open("track")
        scale = timeline.viewport_scale()
        scroll_x = timeline.viewport_scroll_x()

        # Ctrl+wheel over the open menu never zooms the Timeline.
        timeline.wheel_over_menu("track", 120, control=True)
        assert timeline.viewport_scale() == scale
        timeline.wheel_over_menu("track", -120, control=True)
        assert timeline.viewport_scale() == scale

        # A plain wheel is owned by the open menu: the menu keeps its accepted
        # scroll offset and the Timeline underneath never scrolls horizontally.
        timeline.wheel_over_menu("track", 120)
        assert timeline.menu_content_scroll_offset("track") == pytest.approx(
            0.0
        )
        timeline.wheel_over_menu("track", -120)
        assert timeline.menu_is_open("track")
        assert timeline.viewport_scroll_x() == scroll_x
    finally:
        _dispose(window, qt_application)


def test_marker_menu_wheel_is_owned_by_the_menu(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_at_default_density(
            window,
            qt_application,
            _linked_project(tmp_path / "marker-menu-wheel.movix"),
        )
        marker = _add_sequence_marker(workspace, timeline, session)
        timeline.open_marker_menu(marker.id)
        assert timeline.menu_is_open("marker")
        scale = timeline.viewport_scale()
        scroll_x = timeline.viewport_scroll_x()

        timeline.wheel_over_menu("marker", 120, control=True)
        assert timeline.viewport_scale() == scale
        timeline.wheel_over_menu("marker", -120)
        assert timeline.viewport_scale() == scale
        assert timeline.viewport_scroll_x() == scroll_x
    finally:
        _dispose(window, qt_application)


def test_timeline_wheel_navigation_resumes_after_menu_closes(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _workspace, timeline, _session = _open_at_default_density(
            window,
            qt_application,
            _linked_project(tmp_path / "menu-close-wheel.movix"),
        )
        scale = timeline.viewport_scale()
        timeline._open_track_menu(0)
        assert timeline.menu_is_open("track")
        timeline.wheel_over_menu("track", 120, control=True)
        assert timeline.viewport_scale() == scale

        timeline.dismiss_action_menus()
        assert timeline.menu_is_open("track") is False

        # With no menu open the real navigation semantics are unchanged.
        timeline.wheel_over_timeline(120, control=True)
        assert timeline.viewport_scale() != scale
        timeline.wheel_over_timeline(-120, control=True)
        assert timeline.viewport_scale() == scale

        scroll_x = timeline.viewport_scroll_x()
        timeline.wheel_over_timeline(-120, shift=True)
        assert timeline.viewport_scroll_x() != scroll_x
    finally:
        _dispose(window, qt_application)
