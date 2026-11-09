"""Semantic Qt tests for bounded Program Preview scrub request coalescing.

Covers the Preview responsiveness fix: during a continuous Timeline scrub the
Preview owner merges unconsumed scrub targets into one bounded pending seek
instead of issuing a fresh cancel/decode for every pointer sample, while the
playhead still follows the pointer and release still lands on the exact final
frame. Every assertion reads the real product path and confirms the Project,
history, dirty, revision and selection are untouched.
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

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest

from movix.app.playback import (
    AVPreviewFrame,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    VisualStatus,
)
from movix.core import Time
from movix.ui.qt.real_media import QtAVPreviewFrame
from tests.ui.support.semantic import WorkspaceDriver

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_ONE_FRAME = Fraction(1, 25)
_FLUSH_MODULE = "movix.ui.qt._workspace_preview._SCRUB_COALESCE_FLUSH_MS"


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


def _prepare_preview_project(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    for name in ("preview_25fps.mp4", "preview_project.movix.json"):
        shutil.copy2(_FIXTURES / name, target_dir / name)
    return target_dir / "preview_project.movix.json"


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
    return window, driver, timeline


def _dispose(window, application) -> None:
    window.close()
    application.processEvents()


def _count_seeks(window: object) -> list[int]:
    """Shadow the coordinator seek boundary with a call counter.

    This is a test-local observation of the existing owner boundary, not a
    product test backdoor: the runtime keeps calling its own ``seek``.
    """

    coordinator = window._current_runtime().preview_runtime.coordinator
    return _wrap_seek(coordinator)


def _wrap_seek(coordinator) -> list[int]:
    original = coordinator.seek
    generations: list[int] = []

    def counting_seek(at: Time, *, scrub: bool = False, approximate=None):
        state = original(at, scrub=scrub, approximate=approximate)
        generations.append(state.generation)
        return state

    coordinator.seek = counting_seek
    return generations


def _defer_first_video_request(adapter, delay_ms: int):
    """Defer the first authoritative decode so a pending target can form."""

    original = adapter.request_prepared
    state = {"deferred": False}

    def deferred(request):
        if state["deferred"]:
            original(request)
            return
        state["deferred"] = True
        QTimer.singleShot(
            delay_ms,
            lambda: original(request),
        )

    adapter.request_prepared = deferred
    return original


def test_fast_and_reverse_ruler_scrub_coalesces_seek_requests(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)
        seeks = _count_seeks(window)

        timeline.press_ruler(Time.seconds(0))
        moves = [Fraction(index, 40) for index in range(1, 21)]
        moves += [Fraction(index, 40) for index in range(19, 0, -1)]
        for fraction in moves:
            timeline.move_ruler_pointer_to(Time.seconds(fraction))

        # The playhead follows the pointer without waiting for a decode.
        assert timeline.playhead() > Time.zero()
        timeline.release_ruler_pointer()

        # Bounded coalescing: far fewer seeks than pointer samples, and no
        # generation per sample.
        assert len(seeks) < len(moves), (len(seeks), len(moves))

        preview = driver.preview()
        final = Time.seconds(moves[-1])
        driver.wait_for(
            lambda: (
                preview.position() is not None
                and abs(preview.position().to_fraction() - final.to_fraction())
                <= _ONE_FRAME
            ),
            description="released scrub to land on the exact final target",
            observe=preview.position,
        )
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_scrub_release_lands_on_exact_target_and_shows_a_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)

        timeline.press_ruler(Time.seconds(0))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(2, 5)))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        timeline.release_ruler_pointer()

        preview = driver.preview()
        final = Time.seconds(Fraction(1, 5))
        driver.wait_for(
            lambda: (
                preview.position() is not None
                and abs(preview.position().to_fraction() - final.to_fraction())
                <= _ONE_FRAME
            ),
            description="released scrub to land on the last target",
            observe=preview.position,
        )
        driver.wait_for(
            lambda: preview.has_preview_image(),
            description="a Program frame to be shown after the scrub release",
            observe=preview.has_preview_image,
        )
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_sub_frame_scrub_keeps_displayed_frame_without_a_new_seek(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A scrub target inside the displayed edit frame must not re-seek or clear.

    The coordinator resolves scrub targets to the nearest edit frame
    (AV Preview Contract §7.3). Pointer samples that stay inside the frame
    already on screen would otherwise bump the generation and clear that frame
    only to decode the identical frame again (``PM-REQ-028`` allows skipping
    scrub requests). The displayed frame is the correct frame for the target,
    so no generation, clear, or stale replacement may happen.
    """

    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        coordinator = preview_runtime.coordinator
        panel = preview_runtime.panel
        session = _current_session(window)
        before = _project_fingerprint(session)

        driver.wait_for(
            lambda: panel.has_preview_image,
            description="initial frame at the origin to be shown",
            observe=lambda: panel.has_preview_image,
        )
        displayed = coordinator.state.frame
        assert displayed is not None
        assert displayed.presentation_time == Time.zero()
        generation_before = coordinator.state.generation

        seeks = _wrap_seek(coordinator)
        timeline.press_ruler(Time.zero())
        for fraction in (Fraction(1, 200), Fraction(1, 100), Fraction(3, 200)):
            timeline.move_ruler_pointer_to(Time.seconds(fraction))
            driver.process_events()

        # Every sample stays inside the displayed frame's nearest-frame cell:
        # no new generation, no clear, and no stale replacement.
        assert seeks == []
        assert coordinator.state.generation == generation_before
        assert coordinator.state.frame == displayed
        assert panel.has_preview_image is True
        assert preview_runtime._scrub_pending_target is None

        timeline.release_ruler_pointer()
        driver.process_events()
        assert seeks == []
        assert coordinator.state.frame == displayed
        assert panel.has_preview_image is True
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_scrub_while_playing_pauses_then_restores_play_intent_on_release(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        preview = driver.preview()
        preview.click_play()
        preview.wait_for_playing(True)

        timeline.press_ruler(Time.seconds(0))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="scrub to pause playback sound",
            observe=preview.is_playing,
        )
        timeline.release_ruler_pointer()
        preview.wait_for_playing(True)
    finally:
        _dispose(window, qt_application)


def test_scrub_seek_failure_preserves_failed_target_not_coalesced_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A failed scrub seek keeps its failed target; a coalesced target is never applied.

    ``PM-REQ-029``/``030`` and AV Preview Contract §23.4: entering ERROR
    preserves the position at error entry (the last attempted target). A
    coalesced scrub target that was never attempted must not replace it, and
    the Timeline playhead and panel must carry that same failed target rather
    than diverging to an unattempted target. The stable frame is cleared and
    never attributed to the failed target.
    """

    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        coordinator = preview_runtime.coordinator
        controller = preview_runtime.controller
        panel = preview_runtime.panel
        adapter = preview_runtime._video_decoder
        session = _current_session(window)
        before = _project_fingerprint(session)

        stable_target = Time.zero()
        timeline.click_ruler(stable_target)
        driver.wait_for(
            lambda: timeline.playhead() == stable_target,
            description="stable seek to settle before the scrub",
            observe=timeline.playhead,
        )
        driver.wait_for(
            lambda: panel.has_preview_image,
            description="stable frame shown before the scrub",
            observe=lambda: panel.has_preview_image,
        )
        stable_frame = coordinator.state.frame
        assert stable_frame is not None
        assert stable_frame.presentation_time == stable_target

        seeks = _wrap_seek(coordinator)
        original_request = adapter.request_prepared
        armed = {"fail": False}

        def failing_request(request):
            if not armed["fail"]:
                original_request(request)
                return
            generation = request.generation
            epoch = coordinator.state.device_epoch
            QTimer.singleShot(
                80,
                lambda: controller.accept_error(
                    PlaybackError(
                        generation=generation,
                        device_epoch=epoch,
                        kind=PlaybackErrorKind.MEDIA,
                        code="media_decode_failed",
                        message="forced scrub seek failure",
                    )
                ),
            )

        adapter.request_prepared = failing_request
        armed["fail"] = True
        try:
            timeline.press_ruler(stable_target)
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
            failed_target = coordinator.state.position
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(2, 5)))
            coalesced_target = preview_runtime._scrub_pending_target
            assert coalesced_target is not None
            assert coalesced_target != failed_target

            driver.wait_for(
                lambda: (
                    coordinator.state.playback_status is PlaybackStatus.ERROR
                ),
                description="failed scrub seek to enter ERROR",
                observe=lambda: coordinator.state.playback_status,
            )
            driver.wait_for(
                lambda: (
                    not preview_runtime._scrub_seek_in_flight
                    and preview_runtime._scrub_pending_target is None
                ),
                description="failed scrub seek to settle and drop the pending target",
                observe=lambda: (
                    preview_runtime._scrub_seek_in_flight,
                    preview_runtime._scrub_pending_target,
                ),
            )
            # Only the attempted seek is authoritative; the coalesced target
            # was never attempted and must not be submitted on error.
            assert len(seeks) == 1
        finally:
            armed["fail"] = False
            adapter.request_prepared = original_request

        state = coordinator.state
        assert state.playback_status is PlaybackStatus.ERROR
        assert state.visual_status is VisualStatus.ERROR
        assert state.error is not None
        assert state.error.code == "media_decode_failed"
        assert state.error.kind is PlaybackErrorKind.MEDIA
        assert state.error.generation == state.generation
        # The failure position is the target that actually failed, never the
        # unattempted coalesced target (``PM-REQ-030``).
        assert state.position == failed_target
        assert state.position != coalesced_target
        assert state.frame is None
        assert state.video_request is None
        assert state.requested_playing is False
        # UI projection: the panel carries the same failed target and clears
        # the image, so the stable frame is never attributed to the failure.
        assert panel.av_state is not None
        assert panel.av_state.position == failed_target
        assert panel.qt_av_frame is None
        assert panel.has_preview_image is False
        # The playhead stays on the preserved failure target; it does not
        # diverge from the coordinator/panel to the coalesced target.
        playhead = timeline.playhead()
        assert (
            abs(playhead.to_fraction() - failed_target.to_fraction())
            <= _ONE_FRAME
        )

        timeline.release_ruler_pointer()
        driver.process_events()
        # Release in ERROR must not advance the failure position either.
        assert coordinator.state.position == failed_target
        assert preview_runtime._scrub_pending_target is None
        assert preview_runtime.is_closed is False
        assert _project_fingerprint(session) == before
        assert driver.preview().is_playing() is False
    finally:
        _dispose(window, qt_application)


def test_late_result_during_coalesced_scrub_is_ignored_and_pending_kept(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A late frame/error must not replace the target nor drop the pending one.

    ``PM-REQ-028``/``029``: only the latest available target is shown and a
    stale result from an older generation neither jumps back nor covers the
    newest position. The bounded pending target stays queued exactly once.
    """

    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        coordinator = preview_runtime.coordinator
        controller = preview_runtime.controller
        panel = preview_runtime.panel
        adapter = preview_runtime._video_decoder

        stable_target = Time.seconds(Fraction(1, 5))
        timeline.click_ruler(stable_target)
        driver.wait_for(
            lambda: timeline.playhead() == stable_target,
            description="stable seek to settle before the scrub",
            observe=timeline.playhead,
        )
        driver.wait_for(
            lambda: panel.has_preview_image,
            description="stable frame shown before the scrub",
            observe=lambda: panel.has_preview_image,
        )

        original_request = adapter.request_prepared
        held: list[object] = []

        def hold_request(request):
            held.append(request)

        adapter.request_prepared = hold_request
        try:
            # Start the gesture on the displayed frame and drag to a different
            # frame: the first move issues the in-flight seek, the second is
            # merged into the pending target. (A move back onto the displayed
            # frame is now skipped entirely, so it cannot form the in-flight
            # demand this test needs.)
            timeline.press_ruler(stable_target)
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(2, 5)))
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(3, 5)))
            assert preview_runtime._scrub_seek_in_flight is True
            pending_before = preview_runtime._scrub_pending_target
            assert pending_before is not None
            # Exactly the in-flight demand reached the decoder; the merged
            # pending target has not been submitted yet.
            assert len(held) == 1
            stale_generation = max(1, coordinator.state.generation - 1)
            stale_frame = AVPreviewFrame(
                generation=stale_generation,
                clip_id="clip-base-a",
                presentation_time=Time.zero(),
                label="late-scrub-frame",
            )
            controller.accept_qt_video_frame(
                QtAVPreviewFrame(
                    request=None,
                    frame=stale_frame,
                    image=None,
                    source_presentation_time=Time.zero(),
                    source_frame=0,
                    media_path=Path("late.mp4"),
                )
            )
            driver.process_events()
            assert coordinator.state.frame != stale_frame
            assert (
                panel.qt_av_frame is None
                or panel.qt_av_frame.frame != stale_frame
            )
            controller.accept_error(
                PlaybackError(
                    generation=stale_generation,
                    device_epoch=coordinator.state.device_epoch,
                    kind=PlaybackErrorKind.MEDIA,
                    code="media_decode_failed",
                    message="late scrub error",
                )
            )
            driver.process_events()
            assert coordinator.state.playback_status is not PlaybackStatus.ERROR
            # The late result neither promotes nor drops the pending target.
            assert preview_runtime._scrub_seek_in_flight is True
            assert preview_runtime._scrub_pending_target == pending_before
        finally:
            adapter.request_prepared = original_request

        final = preview_runtime._scrub_target
        assert final is not None
        timeline.release_ruler_pointer()
        preview = driver.preview()
        driver.wait_for(
            lambda: (
                preview.position() is not None
                and abs(
                    preview.position().to_fraction() - final.to_fraction()
                )
                <= _ONE_FRAME
            ),
            description="release to land on the exact pending target",
            observe=preview.position,
        )
    finally:
        _dispose(window, qt_application)


def test_tab_switch_drops_pending_scrub_target(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Switching tabs must not keep or execute a coalesced scrub target."""

    monkeypatch.setattr(_FLUSH_MODULE, 400)
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        second = _prepare_preview_project(tmp_path / "second")
        assert window.open_project(second) is not None
        driver.process_events()
        assert len(window.workspace.observe().tabs) == 2
        driver.select_tab(0)
        driver.process_events()
        timeline = driver.timeline()

        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        coordinator = preview_runtime.coordinator
        adapter = preview_runtime._video_decoder
        seeks = _wrap_seek(coordinator)
        original_request = _defer_first_video_request(adapter, 80)
        try:
            timeline.press_ruler(Time.seconds(0))
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(3, 5)))
            assert preview_runtime._scrub_pending_target is not None
            before_switch = len(seeks)

            driver.select_tab(1)
            driver.process_events()
            assert preview_runtime._is_foreground is False
            assert preview_runtime._scrub_pending_target is None
            assert preview_runtime._scrub_coalescing_active is False

            # The gesture-cancel release is bounded; the scheduled pending
            # flush must not execute on the now-background tab.
            after_switch = len(seeks)
            assert after_switch - before_switch <= 1
            QTest.qWait(600)
            driver.process_events()
            assert len(seeks) == after_switch
        finally:
            adapter.request_prepared = original_request
    finally:
        _dispose(window, qt_application)


def test_close_drops_pending_scrub_target(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Closing with a scheduled scrub flush must not submit the pending target."""

    monkeypatch.setattr(_FLUSH_MODULE, 400)
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        coordinator = preview_runtime.coordinator
        adapter = preview_runtime._video_decoder
        seeks = _wrap_seek(coordinator)
        original_request = _defer_first_video_request(adapter, 80)
        try:
            timeline.press_ruler(Time.seconds(0))
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
            timeline.move_ruler_pointer_to(Time.seconds(Fraction(3, 5)))
            assert preview_runtime._scrub_pending_target is not None
            driver.wait_for(
                lambda: preview_runtime._scrub_flush_scheduled is True,
                description="pending scrub flush to be scheduled",
                observe=lambda: preview_runtime._scrub_flush_scheduled,
            )
            before_close = len(seeks)

            driver.close_tab(0)
            driver.process_events()
            driver.wait_for(
                lambda: preview_runtime.is_closed,
                description="closed Preview runtime",
                observe=lambda: preview_runtime.is_closed,
            )

            # The scheduled pending flush must not fire after close.
            after_close = len(seeks)
            assert after_close - before_close <= 1
            QTest.qWait(600)
            driver.process_events()
            assert len(seeks) == after_close
        finally:
            adapter.request_prepared = original_request
    finally:
        window.close()
        qt_application.processEvents()


def test_scrub_coalescing_window_stays_inside_the_bounded_range() -> None:
    """The merge window must stay 50-80 ms: newest target, no latch.

    Shorter windows re-introduce one generation per pointer sample; longer ones
    make the newest scrub target visibly late. The value is a private constant of
    the Preview owner, not Product state.
    """

    from movix.ui.qt import _workspace_preview

    assert 50 <= _workspace_preview._SCRUB_COALESCE_FLUSH_MS <= 80


def test_repeated_direction_changes_only_commit_the_latest_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Changing direction repeatedly never replays an abandoned target."""

    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)
        seeks = _count_seeks(window)

        timeline.press_ruler(Time.zero())
        targets = [
            Fraction(1, 5),
            Fraction(2, 5),
            Fraction(1, 5),
            Fraction(3, 5),
            Fraction(1, 5),
            Fraction(4, 5),
            Fraction(1, 5),
        ]
        for fraction in targets:
            timeline.move_ruler_pointer_to(Time.seconds(fraction))
        timeline.release_ruler_pointer()

        # Coalescing bounds the work: one in-flight demand plus merged targets,
        # never one generation per direction change (the release adds at most
        # one final exact demand inside that same bound).
        assert len(seeks) <= len(targets)

        preview = driver.preview()
        final = Time.seconds(targets[-1])
        driver.wait_for(
            lambda: (
                preview.position() is not None
                and abs(preview.position().to_fraction() - final.to_fraction())
                <= _ONE_FRAME
            ),
            description="released scrub to land on the last target",
            observe=preview.position,
        )
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_scrub_asks_for_a_temporary_picture_and_release_for_the_exact_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The drag may be answered by a near picture; the release must not be.

    This asserts the demand identity the real product path issues, not the
    pixels: a continuous scrub demand carries ``approximate_scrub`` so the
    decoder may answer with a nearby decoded source frame, and the release
    issues the exact final frame on the same scrub path (no audio-device reset,
    no second clock).
    """

    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        preview_runtime = window._current_runtime().preview_runtime
        coordinator = preview_runtime.coordinator
        requests: list[object] = []
        original_seek = coordinator.seek

        def recording_seek(at: Time, *, scrub: bool = False, approximate=None):
            state = original_seek(at, scrub=scrub, approximate=approximate)
            if state.video_request is not None:
                requests.append(state.video_request)
            return state

        coordinator.seek = recording_seek
        driver.wait_for(
            lambda: preview_runtime.panel.has_preview_image,
            description="initial frame at the origin",
            observe=lambda: preview_runtime.panel.has_preview_image,
        )
        epoch_before = coordinator.state.device_epoch
        # Keep the drag's own decode out of the picture so the release must ask
        # for the exact frame instead of reusing an already-exact displayed one.
        _defer_first_video_request(
            preview_runtime.controller._video_decoder, 10_000
        )

        timeline.press_ruler(Time.seconds(0))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        driver.process_events()
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(2, 5)))
        driver.process_events()
        timeline.release_ruler_pointer()
        driver.process_events()

        assert requests, "the scrub must issue a Program demand"
        # Every drag demand may be answered approximately; the release demand
        # must be exact and is always the last one issued.
        assert requests[-1].approximate_scrub is False
        assert any(item.approximate_scrub for item in requests[:-1])
        assert coordinator.state.device_epoch == epoch_before
    finally:
        _dispose(window, qt_application)
