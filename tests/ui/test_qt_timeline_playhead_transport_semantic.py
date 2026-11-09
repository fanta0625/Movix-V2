"""Semantic Qt tests for Timeline playhead / Program transport sync.

Covers ``TE-REQ-035``–``TE-REQ-040``/``TE-REQ-039A`` and the Preview
``PM-REQ-024``–``PM-REQ-032`` transport rules through the real product entry:
ruler click seek, ruler drag continuous scrub, the single observation →
router → Timeline chain, and the 75% → 35% edge follow. Every assertion reads
the accepted Program position / immutable Timeline projection and confirms
Project, history, dirty, revision and selection are untouched.
"""

from __future__ import annotations

import importlib.util
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import Time
from tests.ui.support.semantic import WorkspaceDriver

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture(autouse=True)
def _confirm_default_program_settings(monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QDialog

    from movix.ui.qt import product_shell
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _AcceptedNewProjectDialog(_NewProjectDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell,
        "_NewProjectDialog",
        _AcceptedNewProjectDialog,
    )


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _project_fingerprint(session: object):
    from movix.core import create_project_semantic_snapshot

    observation = session.observe()
    return (
        create_project_semantic_snapshot(observation.project),
        observation.editing.history,
        observation.state.project_revision,
        observation.state.is_dirty,
    )


def _open_window(qt_application, tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    project_file = tmp_path / "preview_project.movix.json"
    shutil.copy2(_FIXTURES / "preview_project.movix.json", project_file)
    shutil.copy2(_FIXTURES / "preview_25fps.mp4", tmp_path / "preview_25fps.mp4")
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    assert window.open_project(project_file) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.root._accepted_render_envelope is not None,
        description="Timeline render envelope accepted",
        timeout_ms=10_000,
    )
    timeline.zoom_in_until_scale_at_least(16.0)
    return window, driver, timeline, _current_session(window)


def _follow_trigger(owner: object, timeline: object) -> Time:
    envelope = timeline.root._accepted_render_envelope
    layout = timeline.root._scrollbar_layout
    from movix.ui.viewmodel._timeline_render_projection import (
        TIMELINE_GUTTER_WIDTH,
    )

    inset = timeline.root._viewport_framing_inset(envelope)
    canvas = (
        Fraction(layout.inner_width) - TIMELINE_GUTTER_WIDTH - 2 * inset
    )
    visible = canvas / envelope.viewport.horizontal_scale
    pps = owner.projection._pixels_per_second
    return Time.seconds(
        (envelope.viewport.offset_x + Fraction(4, 5) * visible) / pps
    )


def test_ruler_click_seeks_program_and_timeline_without_project_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        selection_before = tuple(timeline.selected_clip_ids())
        target = Time.seconds(Fraction(1, 5))
        timeline.click_ruler(target)
        driver.wait_for(
            lambda: timeline.playhead() == target,
            description="Timeline playhead to reach the ruler seek time",
            observe=timeline.playhead,
        )
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.position() == target,
            description="Program position to reach the ruler seek time",
            observe=preview.position,
        )
        assert preview.is_playing() is False
        assert tuple(timeline.selected_clip_ids()) == selection_before
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_ruler_drag_is_continuous_silent_scrub_that_keeps_paused_intent(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        timeline.press_ruler(Time.seconds(0))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        mid = timeline.playhead()
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 2)))
        timeline.release_ruler_pointer()
        after = timeline.playhead()
        assert after > mid
        assert abs(after.to_fraction() - Fraction(1, 2)) <= Fraction(1, 25)
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.position() == after,
            description="Program position to settle on the released scrub time",
            observe=preview.position,
        )
        # P0 scrub is silent and paused; releasing never starts playback.
        assert preview.is_playing() is False
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_playhead_body_drag_navigates_without_editing_clips(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        target = Time.seconds(Fraction(1, 5))
        timeline.click_ruler(target)
        driver.wait_for(
            lambda: timeline.playhead() == target,
            description="Playhead inside the clip",
        )
        before = _project_fingerprint(session)
        selection_before = tuple(timeline.selected_clip_ids())
        timeline.press_playhead_in_track()
        assert timeline.root._playhead_pointer is not None
        timeline.move_playhead_in_track_to(Time.seconds(Fraction(1, 2)))
        timeline.release_ruler_pointer()
        after = timeline.playhead()
        assert abs(after.to_fraction() - Fraction(1, 2)) <= Fraction(1, 25)
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.position() == after,
            description="Program follows body-line drag",
        )
        assert tuple(timeline.selected_clip_ids()) == selection_before
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("surface", ["ruler", "track"])
def test_playhead_drag_stops_at_content_end_and_can_return(
    qt_application: object,
    tmp_path: Path,
    surface: str,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        timeline.use_horizontal_scale_1x()
        start = Time.seconds(Fraction(1, 5))
        timeline.click_ruler(start)
        driver.wait_for(
            lambda: timeline.playhead() == start,
            description="Initial playhead position",
        )
        before = _project_fingerprint(session)
        selection = tuple(timeline.selected_clip_ids())
        end = session.observe().project.timeline.duration
        if surface == "track":
            timeline.press_playhead_in_track()
            move = timeline.move_playhead_in_track_to
        else:
            timeline.press_ruler(start)
            move = timeline.move_ruler_pointer_to
        move(end + Time.seconds(2))
        driver.wait_for(
            lambda: timeline.playhead() == end,
            description="Playhead clamped at last clip tail",
        )
        expected_x = end.to_fraction() * timeline.pixels_per_second()
        assert timeline.scrub_playhead_scene_x() == expected_x
        move(end + Time.seconds(4))
        assert timeline.playhead() == end
        assert timeline.scrub_playhead_scene_x() == expected_x
        move(end - Time.seconds(Fraction(1, 5)))
        assert timeline.scrub_playhead_scene_x() < expected_x
        move(end + Time.seconds(2))
        timeline.release_ruler_pointer()
        preview = driver.preview()
        driver.wait_for(
            lambda: timeline.playhead() == end and preview.position() == end,
            description="Released playhead and Program at content end",
        )
        assert tuple(timeline.selected_clip_ids()) == selection
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_manual_zoom_disarms_follow_but_ruler_click_rearms(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        timeline.click_ruler(Time.seconds(Fraction(1, 5)))
        driver.wait_for(
            lambda: timeline.root.playhead_follow_armed,
            description="accepted discrete seek to arm follow",
        )
        timeline.click_zoom_in()
        driver.wait_for(
            lambda: not timeline.root.playhead_follow_armed,
            description="manual zoom to disarm follow",
        )
        timeline.click_ruler(Time.seconds(Fraction(1, 5)))
        driver.wait_for(
            lambda: timeline.root.playhead_follow_armed,
            description="accepted discrete seek to re-arm follow",
        )
    finally:
        _dispose(window, qt_application)


def test_program_playback_pans_viewport_when_playhead_crosses_75_percent(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        owner = timeline.root._render_owner
        trigger = _follow_trigger(owner, timeline)
        timeline.click_ruler(trigger)
        driver.wait_for(
            lambda: timeline.playhead_window_fraction() > 0.75,
            description="playhead past the follow trigger",
            observe=timeline.playhead_window_fraction,
        )
        fraction_before = timeline.playhead_window_fraction()
        offset_before = timeline.viewport_offset_x()

        preview = driver.preview()
        driver.wait_for(
            lambda: preview.root.play_enabled,
            description="Preview Play control to become enabled",
            timeout_ms=15_000,
        )
        preview.click_play()
        driver.wait_for(
            lambda: timeline.viewport_offset_x() > offset_before,
            description="follow to pan the Timeline viewport",
            observe=timeline.viewport_offset_x,
            timeout_ms=15_000,
        )
        driver.wait_for(
            lambda: not timeline.root.playhead_follow_animating,
            description="follow pan to settle",
            timeout_ms=5_000,
        )
        # The same accepted playhead is now well left of the trigger and the
        # Project is intact. The pan tracks the advancing playhead, so the
        # settled fraction is near 35% with a small playback allowance.
        assert timeline.playhead_window_fraction() < fraction_before
        assert 0.2 < timeline.playhead_window_fraction() < 0.55
        assert timeline.viewport_offset_x() > offset_before
        assert _project_fingerprint(session) == before
        preview.click_pause()
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="Program playback to pause",
        )
    finally:
        _dispose(window, qt_application)


def test_ruler_seek_to_program_eos_and_after_eos_uses_real_state(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.app import PlaybackStatus

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        timeline.use_horizontal_scale_1x()
        before = _project_fingerprint(session)
        content_end = _current_session(window).observe().project.timeline.duration
        timeline.click_ruler(content_end)
        driver.wait_for(
            lambda: timeline.playhead() == content_end,
            description="Timeline playhead at program EOS",
            observe=timeline.playhead,
        )
        state = driver.preview().transport_state()
        assert state is not None
        assert state["playback_status"] == PlaybackStatus.ENDED.value
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_escape_cancels_ruler_scrub_without_project_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        timeline.press_ruler(Time.seconds(0))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        assert timeline.root.has_active_playhead_scrub is True
        timeline.cancel_drag_with_escape()
        assert timeline.root.has_active_playhead_scrub is False
        assert timeline.root.playhead_follow_armed is False
        assert _project_fingerprint(session) == before
        preview = driver.preview()
        assert preview.is_playing() is False
    finally:
        _dispose(window, qt_application)


def test_program_panel_scrub_disarms_follow(qt_application: object, tmp_path: Path) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        timeline.click_ruler(Time.seconds(Fraction(1, 5)))
        driver.wait_for(
            lambda: timeline.root.playhead_follow_armed,
            description="accepted discrete seek to arm follow",
        )
        preview = driver.preview()
        preview.press_playhead_slider()
        driver.wait_for(
            lambda: not timeline.root.playhead_follow_armed,
            description="Program panel scrub to disarm follow",
        )
        preview.release_playhead_slider()
    finally:
        _dispose(window, qt_application)


def test_preview_play_restores_playhead_left_of_scrolled_viewport(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        preview = driver.preview()
        preview.seek_to_time(Time.seconds(Fraction(1, 2)))
        driver.wait_for(
            lambda: timeline.playhead() > Time.zero(),
            description="Preview positioned away from start before scrub",
        )
        timeline.drag_horizontal_scrollbar(
            float(timeline.root._horizontal_scrollbar.width())
        )
        driver.wait_for(
            lambda: timeline.viewport_offset_x() > 0,
            description="Timeline manually scrolled away from start",
        )
        offset = timeline.viewport_offset_x()
        preview = driver.preview()
        preview.press_playhead_slider()
        preview.move_playhead_slider(0.0)
        preview.release_playhead_slider(0.0)
        driver.wait_for(
            lambda: timeline.playhead() == Time.zero(),
            description="Preview scrub returns Program position to start",
        )
        assert timeline.viewport_offset_x() == offset
        assert timeline.playhead_window_fraction() < 0
        driver.wait_for(
            lambda: preview.root.play_enabled,
            description="Preview ready to resume",
        )
        preview.click_play()
        driver.wait_for(
            lambda: (
                timeline.viewport_offset_x() < offset
                and 0 <= timeline.playhead_window_fraction() < 1
            ),
            description="Play restores the off-left playhead to view",
        )
        assert timeline.root.playhead_follow_armed
        assert _project_fingerprint(session) == before
        preview.click_pause()
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("initially_armed", [True, False])
def test_failed_seek_keeps_stable_playhead_and_preserves_follow_ready(
    qt_application: object,
    tmp_path: Path,
    initially_armed: bool,
) -> None:
    """A blocked/failed seek must not move the playhead or change follow-ready.

    Covers both the previously-armed and previously-disarmed session states:
    a failed seek preserves whichever follow-ready state was active before the
    intent, per ``TE-REQ-039A`` (failures do not change other session state).
    """

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        before = _project_fingerprint(session)
        if initially_armed:
            timeline.click_ruler(Time.seconds(Fraction(1, 5)))
            driver.wait_for(
                lambda: timeline.playhead() == Time.seconds(Fraction(1, 5)),
                description="accepted seek to establish a stable position",
                observe=timeline.playhead,
            )
        driver.wait_for(
            lambda: timeline.root.playhead_follow_armed is initially_armed,
            description="follow-ready to match the expected initial state",
            observe=lambda: timeline.root.playhead_follow_armed,
        )
        stable = timeline.playhead()
        # Force admission failure: the next seek is a failed/blocked seek.
        preview_runtime._set_blocked("media_missing", "File missing")
        driver.process_events()
        assert preview_runtime.is_blocked is True

        timeline.click_ruler(Time.seconds(Fraction(1, 2)))
        driver.process_events()
        # The failed target is never presented as reached on the Timeline, and
        # the prior follow-ready state is preserved unchanged.
        assert timeline.playhead() == stable
        assert timeline.root.playhead_follow_armed is initially_armed
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_timeline_gesture_catches_up_suppressed_program_position(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A Program position suppressed by a gesture is routed once it ends."""

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        timeline.use_horizontal_scale_1x()
        # Enter a real Timeline body gesture and hold it.
        timeline.press_clip_body("clip-base-a")
        assert timeline.root.has_active_drag is True
        held_playhead = timeline.playhead()
        target = Time.seconds(Fraction(3, 5))
        # The Program position changes while the gesture owns input; it must
        # not be written into the Timeline yet.
        preview_runtime._seek(target)
        driver.process_events()
        assert timeline.playhead() == held_playhead
        # Releasing catches up the latest accepted Program position.
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: timeline.playhead() == target,
            description="Timeline playhead to catch up after the gesture",
            observe=timeline.playhead,
        )
        _project_fingerprint(session)
    finally:
        _dispose(window, qt_application)


def _pixels_per_second(timeline: object) -> Fraction:
    projection = timeline.root._render_owner.projection
    assert projection is not None
    return Fraction(projection._pixels_per_second)


def test_ruler_drag_renders_exactly_one_complete_playhead(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A live drag must never show both playhead sets at once.

    The reported regression was the authoritative solid playhead and the
    pointer-feedback playhead being drawn together. During the drag exactly
    one complete set (handle, ruler stem, body line) follows the pointer;
    outside it only the authoritative set is drawn.
    """

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        assert timeline.visible_playhead_sets() == ("authoritative",)
        timeline.press_ruler(Time.seconds(0))
        for fraction in (
            Fraction(1, 4),
            Fraction(1, 2),
            Fraction(3, 4),
            Fraction(1, 2),
        ):
            timeline.move_ruler_pointer_to(Time.seconds(fraction))
            assert timeline.authoritative_playhead_visible() is False
            assert timeline.scrub_playhead_visible() is True
            assert timeline.visible_playhead_sets() == ("scrub",)
            assert _project_fingerprint(session) == before
        timeline.release_ruler_pointer()
        assert timeline.authoritative_playhead_visible() is True
        assert timeline.scrub_playhead_visible() is False
        assert timeline.visible_playhead_sets() == ("authoritative",)
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_ruler_scrub_feedback_follows_pointer_without_project_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-035``: the drag has clear live position feedback.

    Every pointer target must move the transient scrub feedback immediately,
    independent of whether a Program frame has been accepted yet, while the
    authoritative projection playhead and the Project stay untouched by the
    presentation-only position. Release still lands the Program on the exact
    final target within one edit frame.
    """

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        pps = _pixels_per_second(timeline)
        one_frame = Fraction(1, 25)
        assert timeline.scrub_playhead_scene_x() is None
        assert timeline.rendered_scrub_playhead_active() is False
        assert timeline.visible_playhead_sets() == ("authoritative",)

        targets = [Fraction(index, 20) for index in range(1, 11)]
        targets += [Fraction(index, 20) for index in range(9, 0, -1)]
        timeline.press_ruler(Time.seconds(0))
        for fraction in targets:
            timeline.move_ruler_pointer_to(Time.seconds(fraction))
            feedback = timeline.scrub_playhead_scene_x()
            assert feedback is not None
            assert (
                abs(Fraction(feedback) / pps - fraction) <= one_frame
            ), (float(Fraction(feedback) / pps), float(fraction))
            assert timeline.rendered_scrub_playhead_active() is True
            assert timeline.visible_playhead_sets() == ("scrub",)
            assert (
                abs(
                    timeline.rendered_scrub_playhead_scene_x()
                    - float(Fraction(feedback))
                )
                < 1e-6
            )
            # The presentation-only feedback never mutates the Project.
            assert _project_fingerprint(session) == before

        final = targets[-1]
        timeline.release_ruler_pointer()
        assert timeline.scrub_playhead_scene_x() is None
        assert timeline.rendered_scrub_playhead_active() is False
        assert timeline.visible_playhead_sets() == ("authoritative",)
        preview = driver.preview()
        driver.wait_for(
            lambda: (
                preview.position() is not None
                and abs(preview.position().to_fraction() - final)
                <= one_frame
            ),
            description="released scrub to land on the exact final target",
            observe=preview.position,
        )
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_escaped_scrub_feedback_clears_without_claiming_a_position(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Escape cancels the gesture and drops the transient feedback entirely."""

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        stable = _current_session(window).observe().project.timeline.duration
        timeline.click_ruler(stable)
        driver.wait_for(
            lambda: timeline.playhead() == stable,
            description="stable seek to settle before the escaped scrub",
            observe=timeline.playhead,
        )
        timeline.press_ruler(stable)
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 2)))
        assert timeline.scrub_playhead_scene_x() is not None
        assert timeline.rendered_scrub_playhead_active() is True
        assert timeline.visible_playhead_sets() == ("scrub",)
        accepted_before_escape = timeline.playhead()
        timeline.cancel_drag_with_escape()
        assert timeline.scrub_playhead_scene_x() is None
        assert timeline.rendered_scrub_playhead_active() is False
        assert timeline.visible_playhead_sets() == ("authoritative",)
        # Escape cancels the gesture without issuing another seek; it cannot
        # invent a position or leave the transient feedback behind.
        assert timeline.playhead() == accepted_before_escape
        assert timeline.root.has_active_playhead_scrub is False
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_blocked_scrub_keeps_stable_playhead_while_feedback_follows(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``PM-REQ-030``: a blocked target is never written as the accepted playhead.

    The pointer intent may still be shown as transient feedback, but neither
    the authoritative Timeline playhead nor the Project may move to a target
    that was never executed. Release clears the feedback and keeps the stable
    position.
    """

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        stable = Time.seconds(Fraction(1, 5))
        timeline.click_ruler(stable)
        driver.wait_for(
            lambda: timeline.playhead() == stable,
            description="accepted seek to establish a stable position",
            observe=timeline.playhead,
        )
        stable_playhead = timeline.playhead()
        preview_runtime._set_blocked("media_missing", "File missing")
        driver.process_events()
        assert preview_runtime.is_blocked is True
        before = _project_fingerprint(session)
        pps = _pixels_per_second(timeline)
        one_frame = Fraction(1, 25)

        timeline.press_ruler(stable)
        for fraction in (Fraction(1, 2), Fraction(3, 4), Fraction(1, 2)):
            timeline.move_ruler_pointer_to(Time.seconds(fraction))
            feedback = timeline.scrub_playhead_scene_x()
            assert feedback is not None
            assert abs(Fraction(feedback) / pps - fraction) <= one_frame
            assert timeline.visible_playhead_sets() == ("scrub",)
            # The failed/unexecuted target is never the accepted playhead.
            assert timeline.playhead() == stable_playhead
            assert _project_fingerprint(session) == before
        timeline.release_ruler_pointer()
        driver.process_events()
        assert timeline.scrub_playhead_scene_x() is None
        assert timeline.rendered_scrub_playhead_active() is False
        assert timeline.visible_playhead_sets() == ("authoritative",)
        assert timeline.playhead() == stable_playhead
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_scrub_feedback_clears_on_tab_switch(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Switching tabs suspends the old Timeline and drops the transient feedback."""

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        second = tmp_path / "second.movix.json"
        shutil.copy2(_FIXTURES / "preview_project.movix.json", second)
        shutil.copy2(
            _FIXTURES / "preview_25fps.mp4",
            tmp_path / "preview_25fps.mp4",
        )
        assert window.open_project(second) is not None
        driver.process_events()
        driver.select_tab(0)
        first_timeline = driver.timeline()
        first_timeline.press_ruler(Time.seconds(0))
        first_timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 2)))
        assert first_timeline.scrub_playhead_scene_x() is not None
        assert first_timeline.rendered_scrub_playhead_active() is True
        assert first_timeline.visible_playhead_sets() == ("scrub",)
        driver.select_tab(1)
        driver.process_events()
        # The old Timeline is suspended and its transient feedback is dropped;
        # switching back must not resurrect the pending position.
        assert first_timeline.scrub_playhead_scene_x() is None
        driver.select_tab(0)
        driver.process_events()
        restored = driver.timeline()
        assert restored.scrub_playhead_scene_x() is None
        assert restored.rendered_scrub_playhead_active() is False
        assert restored.visible_playhead_sets() == ("authoritative",)
    finally:
        _dispose(window, qt_application)


def test_advancing_playhead_classifies_each_position_once(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Program playback publishes each position from one paired read.

    The command target is a field of the projected snapshot, so deriving both
    through separate entry points read (and republished) the whole coherent
    command workspace twice for the same instant, four times per accepted
    position on the playhead path. The playhead must still advance
    continuously, must still end on the last accepted Program position, and
    every published instant must carry the target and projection it was read
    from instead of re-deriving them inside the publisher.
    """

    from movix.ui.qt.product_shell import WorkspaceWindow

    positions: list[int] = []
    paired: list[tuple[int, int]] = []
    publishes: list[tuple[bool, bool]] = []
    original_transport = WorkspaceWindow._accept_preview_transport_position
    original_pair = WorkspaceWindow._target_and_projection_for_tab
    original_publish = WorkspaceWindow._publish_timeline_render

    def counted_transport(self, observation):
        positions.append(1)
        return original_transport(self, observation)

    def counted_pair(self, tab):
        result = original_pair(self, tab)
        paired.append((1, 0 if result is None else 1))
        return result

    def counted_publish(self, runtime, tab, **kwargs):
        publishes.append(
            (
                kwargs.get("target") is not None,
                kwargs.get("projection") is not None,
            )
        )
        return original_publish(self, runtime, tab, **kwargs)

    # The Preview runtime binds the transport callback when it attaches its
    # ports, so the counter must be in place before the tab opens.
    monkeypatch.setattr(
        WorkspaceWindow, "_accept_preview_transport_position", counted_transport
    )
    monkeypatch.setattr(
        WorkspaceWindow, "_target_and_projection_for_tab", counted_pair
    )
    monkeypatch.setattr(
        WorkspaceWindow, "_publish_timeline_render", counted_publish
    )
    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = _project_fingerprint(session)
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.root.play_enabled,
            description="Preview Play control to become enabled",
            timeout_ms=15_000,
        )
        start = timeline.playhead()
        positions.clear()
        paired.clear()
        publishes.clear()
        preview.click_play()
        driver.wait_for(
            lambda: len(positions) >= 20,
            description="Program playback to publish advancing positions",
            timeout_ms=20_000,
        )
        preview.click_pause()
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="Program playback to pause",
        )
        accepted = len(positions)
        assert accepted >= 20
        # One paired read gates the position and one publishes it. A follow
        # pan may re-route the same accepted position once more after the
        # Timeline scrolls, so the bound is three per accepted position rather
        # than two; deriving the target and the projection separately would
        # take this path away entirely (no paired read at all).
        assert len(paired) <= 3 * accepted
        assert all(found for _calls, found in paired)
        assert len(paired) >= accepted
        # Every published instant carried both values it was read from.
        assert publishes
        routed = [entry for entry in publishes if entry[1]]
        assert routed
        assert all(with_target for with_target, _ in routed)
        advanced = timeline.playhead()
        assert advanced > start
        final_position = preview.position()
        assert final_position is not None
        frame = session.observe().project.sequence.program_settings.edit_rate
        assert abs((advanced - final_position).to_fraction()) <= (
            2 * frame.frame_duration.to_fraction()
        )
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def _dispose(window, application) -> None:
    window.close()
    application.processEvents()
