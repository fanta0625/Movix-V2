"""A continuous gesture keeps feeding the monitor draft, not just its end.

Owner: ``movix.ui.qt``. The review of the first delivery proved that restarting
the coalescing window on every change starved the Program monitor for as long as
the pointer kept moving: no refresh happened until the user paused for the whole
window. These tests drive the formal Workspace controls with an unbroken stream
of real value changes, measure the gap between consecutive changes, and assert
the newest candidate is still consumed while no gap ever reached the window:

* while the opacity slider is still held down, the accepted Program frame has
  already repainted from the drafted value, with zero history;
* while the Track level slider is still held down, successive drafted gains reach
  the formal shared-mix request of the tab's coordinator (not only a UI echo),
  and the release still commits exactly once.

Offscreen passing is regression evidence only, not physical GUI/DPI or device
audio acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview",
)

from movix.ui.qt import WorkspaceWindow  # noqa: E402
from movix.ui.qt.product_shell import (  # noqa: E402
    _MONITOR_DRAFT_WINDOW_MS,
)
from tests.ui.support.capabilities import require_audio_output_device  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import (  # noqa: E402
    _CENTER,
    _LEFT,
    _OPACITY_SLIDER,
    _SAMPLE_TIME,
    _derived_project,
    _samples,
)
from tests.ui.test_qt_monitor_draft_semantic import (  # noqa: E402
    _AUDIO_TRACK_SLIDER,
    _real_audio_project,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_OVERLAY_CLIP = "clip-overlay"
# Real pointer input arrives every ~20-30 ms; the loop below never grants the
# coalescing window a quiet moment, so only a bounded window can refresh here.
_STEP_SECONDS = 0.02
_MAX_STEPS = 60
#: The production coalescing window, read from its owner so the test cannot
#: drift from the implementation.
_WINDOW_SECONDS = _MONITOR_DRAFT_WINDOW_MS / 1_000
#: Bound that still stays strictly below the coalescing window: a
#: restart-on-change scheduler needs a gap of at least the window before it can
#: ever refresh, so any observed evidence with a smaller gap proves the bounded
#: scheduler did the work.
_MAX_OBSERVED_GAP_SECONDS = _WINDOW_SECONDS * 0.8
#: Fraction of the slider range moved per iteration. It never repeats an integer
#: slider position, so every step is a real value change (no plateau that would
#: let a restart-on-change scheduler flush "in time").
_FRACTION_STEP = 0.0125


def _open_video(
    window: WorkspaceWindow,
    driver: WorkspaceDriver,
    project: Path,
):
    window.resize(1_920, 1_080)
    assert window.open_project(project) is not None
    window.show()
    driver.process_events()
    preview = driver.preview()
    preview.use_canonical_preview_raster()
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered Timeline tracks to appear",
    )
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1):
        timeline.root._propose_horizontal_scale(Fraction(1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1),
            description="1x Timeline horizontal scale",
        )
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame",
        timeout_ms=30_000,
    )
    timeline.select_clip(_OVERLAY_CLIP)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame for the selected Clip",
    )
    preview.seek_to_time(_SAMPLE_TIME)
    driver.wait_for(
        lambda: _samples(preview, (_CENTER,)) is not None
        and preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME,
        description="accepted Program frame at the sample time",
        timeout_ms=30_000,
    )
    return preview


def _session(window: WorkspaceWindow):
    runtime = window._current_runtime()
    return window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id,
    )


def test_continuous_opacity_drag_repaints_before_release(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="continuous-video.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_CENTER, _LEFT)
    try:
        preview = _open_video(window, driver, project)
        session = _session(window)
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("video")

        changed: tuple | None = None
        changed_while_dragging = False
        max_gap = 0.0
        started = time.monotonic()
        last_change_at = started
        previous_position = driver.slider_value(_OPACITY_SLIDER)
        driver.press_slider(_OPACITY_SLIDER)
        for step in range(1, _MAX_STEPS + 1):
            driver.move_slider(
                _OPACITY_SLIDER, fraction=0.9 - step * _FRACTION_STEP
            )
            now = time.monotonic()
            position = driver.slider_value(_OPACITY_SLIDER)
            if position != previous_position:
                # A real value change: a restart-on-change scheduler would
                # restart its window here.
                previous_position = position
                max_gap = max(max_gap, now - last_change_at)
                last_change_at = now
            driver.process_events()
            time.sleep(_STEP_SECONDS)
            sample = _samples(preview, points)
            if sample is not None and sample != accepted:
                changed = sample
                changed_while_dragging = (
                    driver.slider_field_state(_OPACITY_SLIDER)
                    == (True, False)
                )
                break
        observed_at = time.monotonic()
        # How long before the repaint did the control really change?
        quiet_before_repaint = observed_at - last_change_at
        elapsed = observed_at - started
        # Still held down here: the repaint must have come from the draft only.
        during = session.observe()
        assert changed is not None, (
            "a continuous drag must refresh the Program frame inside the "
            f"coalescing window; nothing changed after {elapsed:.2f}s"
        )
        assert changed_while_dragging is True, (
            "the Program frame must repaint while the slider is still held"
        )
        assert quiet_before_repaint < _MAX_OBSERVED_GAP_SECONDS, (
            "the repaint must not depend on a quiet gap: the control had not "
            f"changed for {quiet_before_repaint:.3f}s before the repaint "
            f"(window {_WINDOW_SECONDS}s)"
        )
        assert elapsed < _MAX_STEPS * _STEP_SECONDS * 2
        assert during.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert during.project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity == Fraction(1)
        assert preview.root.qt_av_frame is not None
        assert (
            preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME
        )
        driver.release_slider(_OPACITY_SLIDER, fraction=0.2)

        # Releasing still commits exactly once.
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="the release to commit exactly one transaction",
        )
        assert session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity < Fraction(1)
    finally:
        _dispose_window(window, qt_application)


def test_continuous_audio_level_drag_feeds_the_shared_mix(
    qt_application, tmp_path: Path,
) -> None:
    require_audio_output_device()
    project = _real_audio_project(tmp_path)
    window = WorkspaceWindow()
    try:
        assert window.open_project(project) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        driver = WorkspaceDriver(window, application=qt_application)
        driver.open_audio_mix()
        session = _session(window)
        before = session.observe()
        runtime = window._current_runtime()
        coordinator = runtime.preview_runtime._coordinator
        assert coordinator is not None

        # Playback is what makes the shared mix produce real demands.  A
        # listed device is not proof that a sink can be opened (a WSLg Pulse
        # connection can be listed and still refuse the stream), so the typed
        # product failure is what decides the premise.
        if driver.preview().error_code() == "audio_output_device_missing":
            pytest.skip("the audio output device cannot be opened on this host")
        driver.preview().click_play()
        driver.wait_for(
            lambda: coordinator.state.buffered_until is not None,
            description="the shared mix to prefill Program audio",
            timeout_ms=30_000,
        )

        seen_drafts: set[Fraction] = set()
        matched_requests: list[tuple[Fraction, Fraction]] = []
        generations: set[int] = set()
        dragging_samples: list[bool] = []
        max_gap = 0.0
        gap_at_evidence: float | None = None
        last_change_at = time.monotonic()
        previous_position = driver.slider_value(_AUDIO_TRACK_SLIDER)
        driver.press_slider(_AUDIO_TRACK_SLIDER)
        for step in range(1, _MAX_STEPS + 1):
            driver.move_slider(
                _AUDIO_TRACK_SLIDER, fraction=0.9 - step * _FRACTION_STEP
            )
            now = time.monotonic()
            position = driver.slider_value(_AUDIO_TRACK_SLIDER)
            if position != previous_position:
                previous_position = position
                max_gap = max(max_gap, now - last_change_at)
                last_change_at = now
            driver.process_events()
            time.sleep(_STEP_SECONDS)
            state = coordinator.state
            draft = coordinator._monitor_draft
            assert state.error is None
            dragging_samples.append(
                driver.slider_field_state(_AUDIO_TRACK_SLIDER)
                == (True, False)
            )
            if draft is None:
                continue
            if gap_at_evidence is None:
                gap_at_evidence = time.monotonic() - last_change_at
            seen_drafts.add(draft.level_adjustment_db)
            generations.add(state.generation)
            request = state.audio_request
            if request is not None and request.contributions:
                matched_requests.append(
                    (
                        draft.level_adjustment_db,
                        request.contributions[0].level_db,
                    )
                )
        # Still held down here: nothing may have been committed yet.
        during = session.observe()
        assert during.project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(0)
        assert during.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        driver.release_slider(_AUDIO_TRACK_SLIDER, fraction=0.2)

        assert any(dragging_samples), "the slider must still be held"
        assert len(seen_drafts) >= 3, seen_drafts
        assert len(generations) >= 3, generations
        assert gap_at_evidence is not None
        assert gap_at_evidence < _MAX_OBSERVED_GAP_SECONDS, (
            "the drafted gain must reach the shared mix without a quiet gap: "
            f"the control had not changed for {gap_at_evidence:.3f}s before "
            f"the first evidence (window {_WINDOW_SECONDS}s)"
        )
        matching = [
            (draft, level)
            for draft, level in matched_requests
            if level == Fraction(0) + draft
        ]
        assert len(matching) >= 3, matched_requests
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="the level release to commit exactly one entry",
        )
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db < 0
    finally:
        _dispose_window(window, qt_application)
