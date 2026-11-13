"""A continuous gesture keeps feeding the monitor draft, not just its end.

Owner: ``movix.ui.qt``. The review of the first delivery proved that restarting
the coalescing window on every change starved the Program monitor for as long as
the pointer kept moving: no refresh happened until the user paused for the whole
window. These tests drive the formal Workspace controls with an unbroken stream
of real value changes and assert the drafted value is still consumed *while*
the control is held — no update may depend on pausing or releasing the field:

* while the opacity slider is still held down, the accepted Program frame has
  already repainted from the drafted value, with zero history;
* while the Track level slider is still held down, the coordinator accepts
  successive drafted gains and each newly filled audio segment asks the formal
  shared mix for the gain accepted at that moment (not only a UI echo), and the
  release still commits exactly once.

The audio case reads the real acceptance time at the coordinator's
``set_monitor_draft`` entry and the real request time at the decode port instead
of treating a later test-loop read as the consumption time. The effective
contract for this gesture is liveness plus bounded coalescing (Effects Contract
§7.4, A/V Preview §27.6, referenced by ``PM-UC-001``): it forbids unbounded
postponement but sets no per-input wall-clock deadline, so these tests assert no
timing threshold and make no performance claim.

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


class _RecordingAudioDecoder:
    """Pass-through ``AudioDecoderPort`` observer of the shared mix requests.

    Every request is forwarded unchanged to the real decoder, so this is an
    observation at the existing port boundary, not a fake decoder: the PCM the
    device receives is still produced by the production native path. It records
    the exact request value *when it is issued*, because ``state.audio_request``
    is only readable while that request is still pending. Sampling that field
    from the test loop can therefore only ever catch a request by luck, which is
    not evidence about what the shared mix was asked to play.
    """

    def __init__(
        self,
        inner,
        coordinator,
        sink: list[tuple[int, Fraction | None, Fraction | None]],
    ) -> None:
        self._inner = inner
        self._coordinator = coordinator
        self._sink = sink

    def request(self, request) -> None:
        draft = self._coordinator._monitor_draft
        contributions = request.contributions
        self._sink.append(
            (
                request.request_id,
                contributions[0].level_db if contributions else None,
                None if draft is None else draft.level_adjustment_db,
            )
        )
        self._inner.request(request)

    def cancel(self, *, generation: int) -> None:
        self._inner.cancel(generation=generation)

    def close(self) -> None:
        self._inner.close()


class _RecordingDraftAcceptance:
    """Pass-through observation of the coordinator's monitor-draft acceptance.

    ``AVPreviewCoordinator.set_monitor_draft`` is the one owner entry that
    accepts a session-only draft, so recording there yields the real acceptance
    time and value of every update. The call is forwarded unchanged and only a
    call that really replaces the live draft is recorded, because the owner
    itself treats an equal draft as a no-op. Recording here instead of polling
    ``_monitor_draft`` from the test loop keeps a later observation from
    standing in for the consumption time.
    """

    def __init__(
        self,
        coordinator,
        sink: list[tuple[float, Fraction | None]],
    ) -> None:
        self._coordinator = coordinator
        self._inner = coordinator.set_monitor_draft
        self._sink = sink

    def __call__(self, draft: object | None) -> object:
        before = self._coordinator._monitor_draft
        state = self._inner(draft)
        after = self._coordinator._monitor_draft
        if after is not before:
            self._sink.append(
                (
                    time.monotonic(),
                    None
                    if after is None
                    else getattr(after, "level_adjustment_db", None),
                )
            )
        return state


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
        preview_runtime = runtime.preview_runtime
        assert preview_runtime is not None
        # Admission of the Program preview is scheduled, so the coordinator is
        # not guaranteed to exist on the turn that opened the project. Wait for
        # it instead of asserting immediately, otherwise this setup step is a
        # race that has nothing to do with the draft behaviour under test.
        driver.wait_for(
            lambda: preview_runtime.coordinator is not None,
            description="the Program preview coordinator to be admitted",
            timeout_ms=30_000,
        )
        coordinator = preview_runtime.coordinator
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
        accepted_level_db = before.project.timeline.get_track(
            "track-a1"
        ).audio_level_db
        requested_gains: list[tuple[int, Fraction | None, Fraction | None]] = []
        real_decoder = coordinator._audio_decoder
        assert real_decoder is not None, (
            "Program audio playback must open the real decode port"
        )
        coordinator._audio_decoder = _RecordingAudioDecoder(
            real_decoder, coordinator, requested_gains
        )
        accepted_drafts: list[tuple[float, Fraction | None]] = []
        coordinator.set_monitor_draft = _RecordingDraftAcceptance(
            coordinator, accepted_drafts
        )
        buffered_at_press = coordinator.state.buffered_until
        requests_at_press = len(requested_gains)

        generations: set[int] = set()
        dragging_samples: list[bool] = []
        press_at = time.monotonic()
        driver.press_slider(_AUDIO_TRACK_SLIDER)
        for step in range(1, _MAX_STEPS + 1):
            driver.move_slider(
                _AUDIO_TRACK_SLIDER, fraction=0.9 - step * _FRACTION_STEP
            )
            driver.process_events()
            time.sleep(_STEP_SECONDS)
            state = coordinator.state
            assert state.error is None
            dragging_samples.append(
                driver.slider_field_state(_AUDIO_TRACK_SLIDER)
                == (True, False)
            )
            generations.add(state.generation)
        # Still held down here: nothing may have been committed yet, and the
        # drag evidence is frozen before the release can produce a refresh.
        during = session.observe()
        assert during.project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(0)
        assert during.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        held_requests = tuple(requested_gains[requests_at_press:])
        buffered_at_hold = coordinator.state.buffered_until
        release_at = time.monotonic()
        driver.release_slider(_AUDIO_TRACK_SLIDER, fraction=0.2)

        assert any(dragging_samples), "the slider must still be held"
        assert len(generations) >= 3, generations
        # Liveness, read at real events instead of at a later loop observation:
        # the owner accepted several *distinct* drafted gains while the control
        # was still held, so no update waited for a pause or the release.
        held_acceptances = [
            (accepted_at, adjustment)
            for accepted_at, adjustment in accepted_drafts
            if press_at <= accepted_at < release_at
            and adjustment is not None
            and adjustment != 0
        ]
        assert len({adjustment for _, adjustment in held_acceptances}) >= 3, (
            accepted_drafts
        )
        # Every request the held gesture produced must state the gain the shared
        # mix was asked to play; a request that carried no effective adjustment
        # must carry the accepted level unchanged. Each request is asserted on
        # its own, so a mismatch cannot be hidden by counting only the requests
        # that happen to agree.
        drafted_requests: list[Fraction] = []
        for request_id, level_db, adjustment in held_requests:
            assert level_db is not None, held_requests
            if adjustment is None or adjustment == 0:
                # The panel clears the draft whenever the candidate equals the
                # accepted level, so this request plays the accepted gain.
                assert level_db == accepted_level_db, held_requests
                continue
            assert level_db == accepted_level_db + adjustment, (
                request_id,
                level_db,
                accepted_level_db,
                adjustment,
                held_requests,
            )
            drafted_requests.append(adjustment)
        # Coverage: the gesture produced several distinct drafted gains on the
        # shared mix, not one stale request repeated.
        assert len(drafted_requests) >= 3, held_requests
        assert len(set(drafted_requests)) >= 3, held_requests
        # The owner mints request identities monotonically, and the decode port
        # sees them in that order: adjacent ids strictly increase.
        for earlier, later in zip(held_requests, held_requests[1:]):
            assert later[0] > earlier[0], held_requests
        # The drafted gains reached the pipeline that feeds the device: the
        # accepted Program audio kept being decoded and buffered while the
        # slider was still held (both edges read at that frozen point).
        assert buffered_at_press is not None
        assert buffered_at_hold is not None
        assert buffered_at_hold > buffered_at_press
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
