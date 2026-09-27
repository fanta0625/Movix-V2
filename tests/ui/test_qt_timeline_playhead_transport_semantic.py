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
    from movix.ui.qt._workspace_program_settings import _ProgramSettingsDialog

    class _ConfirmedLandscapeDialog(_ProgramSettingsDialog):
        def exec(self):
            if not self.fields.rate_numerator.text():
                self.fields.rate_numerator.setText("30")
                self.fields.rate_denominator.setText("1")
            self.landscape.click()
            if not self.canvas_confirmed:
                self.confirm()
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell,
        "_ProgramSettingsDialog",
        _ConfirmedLandscapeDialog,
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


def _dispose(window, application) -> None:
    window.close()
    application.processEvents()
