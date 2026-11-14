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
        # The video band projects the canonical layer order, so the overlay
        # Track is lane 0 and its Clip starts exactly at this Program time.
        # The body-line gesture therefore addresses the base Track lane by
        # identity, where this time is inside a Clip instead of on its edge.
        base_lane = timeline.track_index("track-v1")
        timeline.press_playhead_in_track(base_lane)
        assert timeline.root._playhead_pointer is not None
        timeline.move_playhead_in_track_to(
            Time.seconds(Fraction(1, 2)), base_lane
        )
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
            base_lane = timeline.track_index("track-v1")
            timeline.press_playhead_in_track(base_lane)

            def move(value: Time) -> None:
                timeline.move_playhead_in_track_to(value, base_lane)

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


def test_follow_pan_step_accepts_one_coherent_instant(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each follow pan step validates against one coherent command read.

    ``TE-REQ-039A`` pans with a bounded sequence of exact viewport proposals,
    so the acceptance runs at ~16 ms cadence while the playhead keeps
    advancing. Every step must still be gated on the current accepted
    tab/session/runtime/generation, the Project revision and the interaction
    state - but reading that single unchanged instant three times (the target,
    the gated projection and a re-derived target) rebuilt the whole command
    matrix three times per step. One step is one coherent read, the accepted
    envelope still carries the accepted proposal, and the Project, history,
    dirty, revision and playhead are untouched by panning.
    """

    from movix.app import workspace_commands as command_module
    from movix.ui.qt import WorkspaceWindow

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    reads: list[int] = []
    steps: list[tuple[int, bool]] = []
    original_coherent = (
        command_module._WorkspaceCommandProjectionOwner._coherent_workspace
    )
    original_accept = WorkspaceWindow._accept_timeline_viewport

    def counted_coherent(self):
        reads.append(1)
        return original_coherent(self)

    def counted_accept(self, runtime, proposal):
        before = len(reads)
        result = original_accept(self, runtime, proposal)
        steps.append((len(reads) - before, result))
        return result

    monkeypatch.setattr(
        command_module._WorkspaceCommandProjectionOwner,
        "_coherent_workspace",
        counted_coherent,
    )
    monkeypatch.setattr(
        WorkspaceWindow, "_accept_timeline_viewport", counted_accept
    )
    try:
        before = _project_fingerprint(session)
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.root.play_enabled,
            description="Preview Play control to become enabled",
            timeout_ms=15_000,
        )
        offset_before = timeline.viewport_offset_x()
        preview.click_play()
        driver.wait_for(
            lambda: len([step for step in steps if step[1]]) >= 3,
            description="three accepted follow pan steps",
            observe=lambda: len(steps),
            timeout_ms=20_000,
        )
        preview.click_pause()
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="Program playback to pause",
        )
        accepted_steps = [step for step in steps if step[1]]
        assert len(accepted_steps) >= 3
        # Every accepted pan step is one coherent command read; a rejected
        # step publishes nothing and reads the instant at most once.
        assert {reads_for_step for reads_for_step, ok in steps if ok} == {1}
        assert all(reads_for_step <= 1 for reads_for_step, _ok in steps)
        assert timeline.viewport_offset_x() > offset_before
        assert timeline.playhead() > Time.zero()
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_follow_pan_publishes_nothing_after_a_later_state_change(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A follow pan step accepted before a state change publishes nothing.

    ``TE-REQ-039A`` accepts each pan step from one coherent command read and
    then publishes it. If the command state changes in between - here a modal
    interaction opens in the same turn - the accepted step is stale: the
    published envelope and the viewport revision must stay exactly where they
    were, and Project, history and dirty must not move. The follow pan itself
    keeps its 75% → 35% behaviour; only this one step is dropped.
    """

    from movix.ui.qt import WorkspaceWindow

    window, driver, timeline, session = _open_window(qt_application, tmp_path)
    race: dict[str, object] = {}
    original_apply = WorkspaceWindow._apply_timeline_viewport_proposal

    def racing_apply(self, runtime, proposal, *, target, projection=None):
        if (
            projection is not None
            and "result" not in race
            and runtime.timeline.playhead_follow_animating
        ):
            render_owner = runtime.render_owner
            race["envelope"] = render_owner.envelope
            race["viewport_revision"] = render_owner._viewport_revision
            race["offset"] = timeline.viewport_offset_x()
            # The accepted step predates this change of the same command
            # state, so its projection must no longer be published.
            self._command_router.update_interaction(
                target=target,
                modal_active=True,
            )
            race["result"] = original_apply(
                self,
                runtime,
                proposal,
                target=target,
                projection=projection,
            )
            race["envelope_after"] = render_owner.envelope
            race["viewport_revision_after"] = render_owner._viewport_revision
            race["offset_after"] = timeline.viewport_offset_x()
            return race["result"]
        return original_apply(
            self,
            runtime,
            proposal,
            target=target,
            projection=projection,
        )

    monkeypatch.setattr(
        WorkspaceWindow,
        "_apply_timeline_viewport_proposal",
        racing_apply,
    )
    try:
        before = _project_fingerprint(session)
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.root.play_enabled,
            description="Preview Play control to become enabled",
            timeout_ms=15_000,
        )
        preview.click_play()
        driver.wait_for(
            lambda: "result" in race,
            description="one follow pan step to race a state change",
            observe=lambda: sorted(race),
            timeout_ms=20_000,
        )
        paused_router = window._command_router
        paused_router.update_interaction(
            target=paused_router.snapshot().current_target,
            modal_active=False,
        )
        preview.click_pause()
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="Program playback to pause",
        )
        # The stale step returned False and published nothing at all.
        assert race["result"] is False
        assert race["envelope_after"] is race["envelope"]
        assert race["viewport_revision_after"] == race["viewport_revision"]
        assert race["offset_after"] == race["offset"]
        assert _project_fingerprint(session) == before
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
    """Program playback publishes each position from one accepted read.

    One accepted Program position is one command-state instant: advancing the
    playhead, the command target, the Timeline envelope, the canvas selection
    and the Clip overlay all describe it. Reading a projection to compare the
    playhead, updating the interaction and reading another projection evaluated
    the whole coherent command workspace twice per position and observed every
    tab's Project three more times than any consumer needed. The playhead must
    still advance continuously, must still end on the last accepted Program
    position, and each published instant must carry the projection it was read
    from instead of re-deriving it inside the publisher.
    """

    from movix.ui.qt.product_shell import WorkspaceWindow

    positions: list[int] = []
    advances: list[tuple[bool, bool, int | None]] = []
    publishes: list[tuple[bool, bool, int | None]] = []
    original_transport = WorkspaceWindow._accept_preview_transport_position
    original_advance = WorkspaceWindow._advance_playhead_and_projection_for_tab
    original_publish = WorkspaceWindow._publish_timeline_render

    def counted_transport(self, observation):
        positions.append(1)
        return original_transport(self, observation)

    def counted_advance(self, tab, playhead):
        result = original_advance(self, tab, playhead)
        advances.append(
            (
                result is not None,
                False if result is None else result[2],
                None if result is None else id(result[1]),
            )
        )
        return result

    def counted_publish(self, runtime, tab, **kwargs):
        projection = kwargs.get("projection")
        publishes.append(
            (
                kwargs.get("target") is not None,
                projection is not None,
                None if projection is None else id(projection),
            )
        )
        return original_publish(self, runtime, tab, **kwargs)

    # The Preview runtime binds the transport callback when it attaches its
    # ports, so the counter must be in place before the tab opens.
    monkeypatch.setattr(
        WorkspaceWindow, "_accept_preview_transport_position", counted_transport
    )
    monkeypatch.setattr(
        WorkspaceWindow, "_advance_playhead_and_projection_for_tab", counted_advance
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
        advances.clear()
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
        # One advance read per accepted position, plus at most one re-route of
        # the same position when a follow pan moves the Timeline viewport.
        # Re-introducing a projection read before the advance would exceed it.
        assert len(advances) <= 2 * accepted
        assert all(found for found, _advanced, _identity in advances)
        advanced_calls = [entry for entry in advances if entry[1]]
        assert len(advanced_calls) >= accepted - 2
        # Only an advanced position publishes an envelope, every published
        # envelope carried the projection it was read from, and the envelope
        # consumed exactly that projection instead of deriving another one.
        routed = [entry for entry in publishes if entry[1]]
        assert routed
        assert all(with_target for with_target, _routed, _identity in routed)
        advanced_identities = {
            identity for _found, _advanced, identity in advanced_calls
        }
        assert advanced_identities
        assert all(identity in advanced_identities for _t, _r, identity in routed)
        assert len(routed) >= len(advanced_calls)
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


def test_accepted_position_publishes_one_coherent_instant_to_every_consumer(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Envelope, canvas selection and Clip overlay describe one instant.

    One accepted Program position is one command-state instant: the Timeline
    envelope, the canvas selection and the Clip overlay all consume the same
    projection read for it, including the Project it carries. Their published
    values must therefore agree on the Project revision and on the Clip-local
    instant derived from that position, even though they reach three panels.
    """

    from movix.app import project_session as session_module
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_qt_frame_size_pixels import (
        _CLIP_ID,
        _SAMPLE_TIME,
        _open as _open_frame_size,
        _project as _frame_size_project,
    )

    project_file = _frame_size_project(tmp_path)
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    observed_in_publish: list[int] = []
    observations: list[int] = []
    original_observe = session_module.ProjectSession.observe
    original_publish = WorkspaceWindow._publish_timeline_render

    def counted_observe(self):
        observations.append(1)
        return original_observe(self)

    def counted_publish(self, runtime, tab, **kwargs):
        if kwargs.get("projection") is None:
            return original_publish(self, runtime, tab, **kwargs)
        del observations[:]
        result = original_publish(self, runtime, tab, **kwargs)
        observed_in_publish.append(len(observations))
        return result

    monkeypatch.setattr(
        session_module.ProjectSession, "observe", counted_observe
    )
    monkeypatch.setattr(
        WorkspaceWindow, "_publish_timeline_render", counted_publish
    )
    try:
        preview = _open_frame_size(window, driver, project_file)
        preview.seek_to_time(_SAMPLE_TIME)
        driver.wait_for(
            lambda: preview.composition_projection() is not None
            and preview.composition_projection().local_time == _SAMPLE_TIME,
            description="the bound Clip editor to reach the accepted instant",
            timeout_ms=30_000,
        )
        timeline = driver.timeline()
        envelope = timeline.root._accepted_render_envelope
        assert envelope is not None
        canvas = preview.canvas_selection_projection()
        assert canvas is not None
        session = _current_session(window)
        observation = session.observe()
        revision = observation.state.project_revision
        assert envelope.project_revision == revision
        assert canvas.project_revision == revision
        project = observation.project
        assert canvas.objects
        assert [item.projection.clip_id for item in canvas.objects] == [_CLIP_ID]
        clip = project.timeline.get_clip(_CLIP_ID)
        for item in canvas.objects:
            assert item.local_time == _SAMPLE_TIME - clip.timeline_range.start
            assert item.projection.local_time == item.local_time
            assert item.projection.project_revision == revision
        composition = preview.composition_projection()
        assert composition is not None
        assert composition.clip_id == _CLIP_ID
        assert composition.project_revision == revision
        assert composition.local_time == _SAMPLE_TIME - (
            clip.timeline_range.start
        )
        # One envelope publish of an accepted position observes the session
        # zero times: the envelope, the canvas selection and the Clip overlay
        # consume the Project of the projection they were handed. Reading it
        # again for any of them shows up here as a non-zero count.
        assert observed_in_publish
        assert set(observed_in_publish) == {0}
    finally:
        _dispose(window, qt_application)


def _dispose(window, application) -> None:
    window.close()
    application.processEvents()
