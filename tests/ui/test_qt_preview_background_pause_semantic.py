"""Semantic Qt tests: Preview interactions pause background media decode.

While the user scrubs, drags the playhead or plays back, the physical
``FULL_SCAN`` verification, Timeline prefetch and representative thumbnails
must not advance a decode step. The pause is owned by ``movix.media``, is
reference counted across tabs and is always released by stop, tab switch and
tab close. Nothing in these paths may touch Project, history, dirty or
revision state.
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
from movix.media import (
    background_decode_is_paused,
    background_decode_pause,
    background_decode_pause_depth,
)
from tests.ui.support.semantic import WorkspaceDriver

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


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


def _prepare_project(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    for name in ("preview_25fps.mp4", "preview_project.movix.json"):
        shutil.copy2(_FIXTURES / name, target_dir / name)
    return target_dir / "preview_project.movix.json"


def _open_window(qt_application, tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_600, 900)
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


def test_playback_parks_background_decode_and_stop_releases_it(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)
        preview = driver.preview()
        assert background_decode_is_paused() is False

        preview.click_play()
        preview.wait_for_playing(True)
        driver.wait_for(
            background_decode_is_paused,
            description="playback to park background decode",
            observe=background_decode_is_paused,
        )
        preview.click_pause()
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="playback to stop",
            observe=preview.is_playing,
        )
        driver.wait_for(
            lambda: background_decode_is_paused() is False,
            description="stop to release the pause",
            observe=background_decode_is_paused,
        )
        assert background_decode_pause_depth() == 0
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_scrub_gesture_parks_background_decode_until_release(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)

        timeline.press_ruler(Time.zero())
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        driver.wait_for(
            background_decode_is_paused,
            description="scrub to park background decode",
            observe=background_decode_is_paused,
        )
        timeline.release_ruler_pointer()
        driver.wait_for(
            lambda: background_decode_is_paused() is False,
            description="scrub release to release the pause",
            observe=background_decode_is_paused,
        )
        assert background_decode_pause_depth() == 0
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_two_tabs_interacting_keep_background_decode_parked(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        second = _prepare_project(tmp_path / "second")
        assert window.open_project(second) is not None
        driver.process_events()
        tabs = tuple(window.workspace.observe().tabs)
        assert len(tabs) == 2
        runtimes = {
            tab.tab_id: window._tabs_by_id[tab.tab_id] for tab in tabs
        }
        first_runtime = runtimes[tabs[0].tab_id].preview_runtime
        second_runtime = runtimes[tabs[1].tab_id].preview_runtime
        first_runtime.start_scrub()
        second_runtime.start_scrub()
        assert background_decode_pause_depth() == 2
        first_runtime.release_scrub()
        driver.process_events()
        # One tab is still scrubbing: background work stays parked.
        assert background_decode_pause_depth() == 1
        second_runtime.release_scrub()
        driver.process_events()
        assert background_decode_pause_depth() == 0
        assert background_decode_is_paused() is False
    finally:
        _dispose(window, qt_application)


def test_closing_a_tab_while_scrubbing_always_releases_the_pause(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        preview_runtime = runtime.preview_runtime
        preview_runtime.start_scrub()
        assert background_decode_is_paused() is True
        runtime = window._current_runtime()
        assert window.close_current() is True
        driver.process_events()
        assert background_decode_pause_depth() == 0
        assert background_decode_is_paused() is False
        assert preview_runtime._scrub_pause is None
        assert preview_runtime._playback_pause is None
    finally:
        _dispose(window, qt_application)


# -- provisional media: row copy and stage badge follow the pause -----------

_VERIFYING = "Verifying media"
_PAUSED = "Preview available \u00b7 background verification paused"


def _provisional_project_path(
    tmp_path: Path,
    *,
    target_media: Path | None = None,
) -> Path:
    """One quick-indexed Asset with real baseline facts and a pending record.

    The import review path is reproduced here so the row can compare the
    observation against a real baseline; a missing ``expected_media_baseline``
    would make every provisional row "Unverified" for an unrelated reason.
    """

    from movix.core import (
        ConformPolicy,
        FrameRate,
        MediaPathFlavor,
        ProjectDocumentContext,
        Time,
        TimeRange,
        TrackKind,
    )
    from movix.core._project_codec import project_to_bytes
    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        import_probed_asset,
        local_media_target,
        observe_media_target,
        probe_local_media,
    )
    from tests.core.support import insert_media_clip, make_empty_project

    media = (_FIXTURES / "preview_25fps.mp4").resolve()
    target = local_media_target(media)
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    quick = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.NONE)
    observation = observe_media_target(
        "asset-provisional",
        target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    project = make_empty_project(
        name="Provisional media",
        project_id="project-provisional-pause",
        edit_rate=FrameRate(25, 1),
    )
    import_probed_asset(
        project,
        quick,
        asset_id="asset-provisional",
        name="Provisional",
        semantic_media_target=(
            target if target_media is None else local_media_target(target_media)
        ),
        expected_media_baseline=observation.revision_signature,
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="track-v1",
        clip_id="clip-provisional",
        asset_id="asset-provisional",
        stream_id="video-stream-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        conform=ConformPolicy.NONE,
    )
    from movix.core import create_project_semantic_snapshot

    create_project_semantic_snapshot(project)
    target_path = tmp_path / "provisional.movix"
    target_path.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS,
                str(target_path).replace("\\", "/"),
            ),
        )
    )
    return target_path


def _block_full_scan(monkeypatch: pytest.MonkeyPatch):
    from threading import Event

    import movix.media.observation_owner as owner_module
    from movix.media import CadenceProbeMode

    real = owner_module.observe_media_target
    started: list[int] = []
    release = Event()

    def blocking(asset_id, target, *, location, **kwargs):
        if kwargs.get("cadence_probe_mode") is CadenceProbeMode.FULL_SCAN:
            started.append(1)
            cancel_event = kwargs.get("cancel_event")
            while not release.is_set() and not (
                cancel_event is not None and cancel_event.is_set()
            ):
                release.wait(0.01)
        return real(
            asset_id,
            target,
            location=location,
            cadence_probe_mode=kwargs["cadence_probe_mode"],
            cancel_event=kwargs["cancel_event"],
        )

    monkeypatch.setattr(owner_module, "observe_media_target", blocking)
    return started, release


def _confirm_provisional_color(driver) -> None:
    preview = driver.preview()
    if preview.error_code() != "color_confirmation_required":
        return
    driver.timeline().select_clip("clip-provisional")
    driver.wait_for(
        lambda: preview.color_projection() is not None,
        description="Color inspector to bind the provisional Clip",
    )
    preview.click_color_control("movix-color-check-input")
    driver.wait_for(
        preview.color_confirm_enabled,
        description="input color confirmation to be offered",
    )
    preview.click_color_control("movix-color-confirm-input")


def _open_provisional_window(
    qt_application,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch | None,
    *,
    target_media: Path | None = None,
):
    from movix.ui.qt import WorkspaceWindow

    project_path = _provisional_project_path(
        tmp_path,
        target_media=target_media,
    )
    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    window.resize(1_600, 900)
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    driver.timeline().zoom_in_until_scale_at_least(16.0)
    return window, driver


def _current_runtime(window):
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window._tabs_by_id[tab.tab_id]


def _row(window, asset_id: str = "asset-provisional"):
    media_panel = _current_runtime(window).media_panel_runtime.panel
    return next(
        projection
        for projection in media_panel.projections
        if projection.asset_id == asset_id
    )


def _dispose_provisional(qt_application, window, driver) -> None:
    """Close a provisional tab without driving the whole-application exit.

    A pending background verification keeps the application exit flow waiting
    for the user, so the tab is closed through the real close button instead.
    """

    if window is None or driver is None:
        return
    state = window.workspace.observe()
    if state.tabs:
        driver.close_tab_with_discard(0)
    qt_application.processEvents()


def _wait_for_stage(driver, text: str) -> None:
    driver.wait_for(
        lambda: driver.preview().stage_status_text() == text,
        description=f"Preview stage badge {text!r}",
        observe=lambda: driver.preview().stage_status_text(),
    )


def _wait_for_preview_frame(driver) -> None:
    driver.wait_for(
        lambda: driver.preview().root.av_state is not None
        and driver.preview().root.av_state.error is None
        and driver.preview().root.av_state.visual_status.value == "frame",
        description="Preview to show a real provisional frame",
    )


def test_provisional_playback_parks_verification_without_blocking_preview(
    qt_application,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = _block_full_scan(monkeypatch)
    window = None
    driver = None
    try:
        window, driver = _open_provisional_window(
            qt_application, tmp_path, monkeypatch
        )
        driver.wait_for(
            lambda: started == [1],
            description="background full scan to start once",
            observe=lambda: tuple(started),
        )
        _confirm_provisional_color(driver)
        runtime = _current_runtime(window)
        session = _current_session(window)
        preview = driver.preview()
        _wait_for_preview_frame(driver)
        driver.wait_for(
            lambda: _row(window).status_token == "verifying",
            description="Media Panel to report running verification",
            observe=lambda: _row(window).status_text,
        )
        assert _row(window).status_text == _VERIFYING
        _wait_for_stage(driver, _VERIFYING)
        before = _project_fingerprint(session)

        preview.click_play()
        preview.wait_for_playing(True)
        driver.wait_for(
            background_decode_is_paused,
            description="playback to park background verification",
            observe=background_decode_is_paused,
        )
        assert background_decode_pause_depth() == 1
        driver.wait_for(
            lambda: _row(window).status_token == "verifying_paused",
            description="Media Panel to state the verification pause",
            observe=lambda: _row(window).status_text,
        )
        assert _row(window).status_text == _PAUSED
        _wait_for_stage(driver, _PAUSED)
        # Preview keeps its real picture and the Timeline keeps its filmstrip.
        assert preview.root.av_state.visual_status.value == "frame"
        assert preview.root.av_state.error is None
        driver.wait_for(
            lambda: bool(
                getattr(
                    runtime.timeline_resource_runtime,
                    "_filmstrip_images",
                    {},
                )
            ),
            description="Timeline filmstrip samples while paused",
        )
        assert _project_fingerprint(session) == before

        preview.click_pause()
        preview.wait_for_playing(False)
        driver.wait_for(
            lambda: background_decode_is_paused() is False,
            description="stop to release the background pause",
            observe=background_decode_is_paused,
        )
        assert background_decode_pause_depth() == 0
        driver.wait_for(
            lambda: _row(window).status_token == "verifying",
            description="Media Panel to return to running verification",
            observe=lambda: _row(window).status_text,
        )
        # The stage notice leaves after its bounded idle window, not earlier.
        _wait_for_stage(driver, _VERIFYING)
        assert _project_fingerprint(session) == before

        release.set()
        driver.wait_for(
            lambda: _row(window).status_token == "match",
            description="Media Panel to report the verified media",
            observe=lambda: _row(window).status_text,
        )
        driver.wait_for(
            lambda: preview.stage_status_text() == "Frame",
            description="Preview badge to clear the verification notice",
            observe=preview.stage_status_text,
        )
    finally:
        release.set()
        _dispose_provisional(qt_application, window, driver)


def test_scrub_parks_verification_and_submits_no_second_full_scan(
    qt_application,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = _block_full_scan(monkeypatch)
    window = None
    driver = None
    try:
        window, driver = _open_provisional_window(
            qt_application, tmp_path, monkeypatch
        )
        driver.wait_for(
            lambda: started == [1],
            description="background full scan to start once",
            observe=lambda: tuple(started),
        )
        _confirm_provisional_color(driver)
        preview = driver.preview()
        _wait_for_preview_frame(driver)
        driver.wait_for(
            lambda: _row(window).status_token == "verifying",
            description="Media Panel to report running verification",
        )
        timeline = driver.timeline()
        timeline.press_ruler(Time.zero())
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(1, 5)))
        driver.wait_for(
            background_decode_is_paused,
            description="scrub to park background verification",
            observe=background_decode_is_paused,
        )
        driver.wait_for(
            lambda: _row(window).status_token == "verifying_paused",
            description="Media Panel to state the scrub pause",
            observe=lambda: _row(window).status_text,
        )
        # Rapid pointer updates reuse the one gesture token and never restart
        # the background observation.
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(2, 5)))
        timeline.move_ruler_pointer_to(Time.seconds(Fraction(3, 5)))
        driver.process_events()
        assert background_decode_pause_depth() == 1
        assert started == [1]
        assert preview.root.av_state.visual_status.value == "frame"

        timeline.release_ruler_pointer()
        driver.wait_for(
            lambda: background_decode_is_paused() is False,
            description="scrub release to release the background pause",
            observe=background_decode_is_paused,
        )
        driver.wait_for(
            lambda: _row(window).status_token == "verifying",
            description="Media Panel to return to running verification",
        )
        assert started == [1]
    finally:
        release.set()
        _dispose_provisional(qt_application, window, driver)


def test_failed_verification_keeps_its_copy_while_background_is_paused(
    qt_application,
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing.mp4"
    window = None
    driver = None
    try:
        window, driver = _open_provisional_window(
            qt_application,
            tmp_path,
            None,
            target_media=missing,
        )
        runtime = _current_runtime(window)
        driver.wait_for(
            lambda: _row(window).status_token == "media_validation_failed",
            description="Media Panel to report the failed verification",
            observe=lambda: _row(window).status_text,
        )
        assert _row(window).status_text == "Media verification failed"
        assert driver.media_panel().recheck_enabled() is True
        # A failed verification leaves no Preview coordinator to scrub, so the
        # real process-wide pause token is taken at the media owner boundary
        # and the row is re-projected exactly as the pause signal would do.
        panel_runtime = runtime.media_panel_runtime
        token = background_decode_pause("semantic_failed_validation_pause")
        try:
            assert background_decode_is_paused() is True
            panel_runtime.refresh_media_status()
            driver.process_events()
            # The pause never overrides real evidence or its Retry.
            assert _row(window).status_token == "media_validation_failed"
            assert driver.media_panel().recheck_enabled() is True
        finally:
            token.release()
        panel_runtime.refresh_media_status()
        driver.process_events()
        assert background_decode_is_paused() is False
        assert _row(window).status_token == "media_validation_failed"
    finally:
        _dispose_provisional(qt_application, window, driver)


def test_closing_a_tab_clears_the_pause_projection_and_its_subscription(
    qt_application,
    tmp_path: Path,
) -> None:
    window, driver, _timeline = _open_window(qt_application, tmp_path)
    try:
        runtime = window._current_runtime()
        panel_runtime = runtime.media_panel_runtime
        scheduler = window._workspace.proxy_generation_scheduler
        listener = panel_runtime._proxy_status_listener
        assert listener in scheduler._listeners
        runtime.preview_runtime.start_scrub()
        driver.process_events()
        assert background_decode_pause_depth() == 1
        assert window.close_current() is True
        driver.process_events()
        assert background_decode_pause_depth() == 0
        # Closing the tab removes both the pause and the status subscription,
        # so no late delivery can repaint a hidden row.
        assert panel_runtime._closed is True
        assert listener not in scheduler._listeners
        assert panel_runtime._proxy_status == {}
    finally:
        _dispose(window, qt_application)
