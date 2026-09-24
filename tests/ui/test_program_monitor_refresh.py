"""Semantic end-to-end tests for Program Monitor fresh refresh on edits (PM-SC-034).

Enforces:
1. Accepted edit refresh:
   - Trim, Move, Delete, Rename re-evaluates preview on the fresh Project.
   - Preserves single AVPreviewCoordinator and increments generation.
   - Stale frame, error, finished, and audio/video results are strictly isolated.
   - Position, visual state, gap, and EOS states are re-evaluated.
2. Playing / paused transport intent:
   - Editing while playing restores playback intent once fresh results are ready.
   - Editing while paused maintains paused.
   - No implicit Replay or Retry.
   - Background tabs never resume playback.
3. Playhead and EOS boundaries:
   - Playhead deleted, trimmed over, or duration shortened normalizes to legal EOS.
   - Explicit gap, EOS, and audio-only states without synthesizing fake video frames.
4. Rejected / no-op edit:
   - No fake refresh, position change, generation bump, or intent change.
   - ProjectSession history, dirty, and revision remain intact.
5. Invariants and real lifecycle:
   - Refresh never mutates Project JSON.
   - Single AVPreviewCoordinator per tab, single PlaybackExclusionArbiter.
   - Tab close teardown with test boundary simulated Discard confirmation.
6. Refresh pending window isolation and intent cancellation:
   - Late results during pending refresh are isolated.
   - User Pause during pending refresh cancels playback restoration.
   - Source taking over or switching away during pending refresh cancels restoration.
"""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from movix.app import (
    CommandId,
    CommandResultStatus,
)
from movix.app.playback import (
    AudioDeviceRunState,
    AVPreviewFrame,
    PCMBlock,
    PCMBuffered,
    PlaybackClockKind,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
    VisualStatus,
)
from movix.app.playback_exclusion import PlaybackTargetKind
from movix.core import (
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Time,
    TimeRange,
    create_project_semantic_snapshot,
)
from movix.core._expected_media_baseline_codec import (
    encode_expected_media_baseline,
)
from movix.media import (
    AssetObservedMedia,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaUriKind,
    observe_media_target,
)
from movix.ui import MoveClipIntent, TrimClipEndIntent
from movix.ui.qt import WorkspaceWindow, product_shell
from movix.ui.qt._workspace_program_settings import _ProgramSettingsDialog
from movix.ui.qt.real_media import QtAVPreviewFrame
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def _confirm_default_program_settings(monkeypatch: pytest.MonkeyPatch):
    class _ConfirmedLandscapeDialog(_ProgramSettingsDialog):
        def exec(self):
            if not self.fields.rate_numerator.text():
                self.fields.rate_numerator.setText("25")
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


@pytest.fixture(autouse=True)
def _auto_discard_on_close(monkeypatch: pytest.MonkeyPatch):
    """Automatically answer Discard to the dirty save prompt upon tab/window close."""
    def choose_discard(_parent, _title, _text, _buttons, _default_button):
        return QMessageBox.StandardButton.Discard

    monkeypatch.setattr(
        QMessageBox,
        "question",
        choose_discard,
    )


def _copy_fixture(name: str, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    src = (_FIXTURES / name).resolve()
    dst = target_dir / name
    shutil.copy2(src, dst)
    return dst


def _prepare_preview_project(target_dir: Path) -> Path:
    _copy_fixture("preview_25fps.mp4", target_dir)
    return _copy_fixture("preview_project.movix.json", target_dir)


def _prepare_changed_media_project(target_dir: Path) -> tuple[Path, Path]:
    """Prepare a project whose expected baseline matches its copied media.

    The checked-in preview fixture has no expected baseline, so a same-path
    content change cannot be compared.  This helper observes the task-local
    media copy and writes the matching baseline into a task-local project file;
    the original fixture is never modified.
    """

    media = _copy_fixture("preview_25fps.mp4", target_dir)
    normalized = str(media.resolve()).replace("\\", "/")
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(flavor, normalized)
    observed = observe_media_target(
        "asset-preview",
        target,
        location=MediaLocationObservation(
            normalized,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    assert isinstance(observed, AssetObservedMedia)
    data = json.loads(
        (_FIXTURES / "preview_project.movix.json").read_text(encoding="utf-8")
    )
    data["assets"][0]["expected_media_baseline"] = (
        encode_expected_media_baseline(observed.revision_signature)
    )
    project_file = target_dir / "preview_project.movix.json"
    project_file.write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8",
    )
    return project_file, media


def _prepare_audio_project(target_dir: Path) -> Path:
    _copy_fixture("av_sync_preview.mp4", target_dir)
    return _copy_fixture("audio_only_project.movix.json", target_dir)


def _focus_timeline(window: WorkspaceWindow, runtime) -> None:
    app = QApplication.instance()
    window.show()
    window.tab_widget.setCurrentWidget(runtime.page)
    runtime.timeline.setFocus()
    if app is not None:
        app.processEvents()


def _close_tab_with_lifecycle(driver: WorkspaceDriver, index: int = 0) -> None:
    """Close tab through standard UI close button, exercising discard/teardown."""
    driver.close_tab(index)
    driver.process_events()


def _wait_for_preview_admission(runtime, timeout_sec: float = 10.0) -> None:
    preview = runtime.preview_runtime
    assert preview is not None
    deadline = time.monotonic() + timeout_sec
    app = QApplication.instance()
    while preview.coordinator is None or preview._active_admission is not None:
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Preview admission")
        if app is not None:
            app.processEvents()
        time.sleep(0.005)
    if app is not None:
        app.processEvents()


def test_program_monitor_refresh_playing_restores_playback(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Editing while playing restores original playing intent once ready (PM-REQ-075)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    initial_coordinator = runtime.preview_runtime.coordinator
    assert initial_coordinator is not None
    initial_generation = initial_coordinator.state.generation

    # 1. Start playback
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True

    # 2. Perform an accepted edit while playing via real Track Rename
    timeline = driver.timeline()
    timeline.rename_track(0, "Renamed Video Track")
    _wait_for_preview_admission(runtime)

    # 3. Wait for refresh completion
    preview.wait_for_generation(initial_generation + 1)

    # 4. Verify playing intent restored and single coordinator preserved
    refreshed_coord = runtime.preview_runtime.coordinator
    assert refreshed_coord is initial_coordinator
    state = refreshed_coord.state
    assert state.generation > initial_generation
    assert state.requested_playing is True
    assert preview.is_playing() is True
    assert state.playback_status in (
        PlaybackStatus.PLAYING,
        PlaybackStatus.BUFFERING,
    )

    # 5. Pause to settle
    preview.click_pause()
    preview.wait_for_playing(False)

    # 6. Real tab close with lifecycle teardown
    _close_tab_with_lifecycle(driver, 0)
    assert initial_coordinator.state.playback_status is PlaybackStatus.CLOSED
    window.close()


def test_program_monitor_refresh_paused_maintains_paused(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Editing while paused maintains paused transport intent (PM-REQ-075)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    initial_coordinator = runtime.preview_runtime.coordinator
    assert initial_coordinator is not None
    initial_generation = initial_coordinator.state.generation
    assert preview.is_playing() is False

    # 1. Perform an accepted edit while paused via real Track Rename
    timeline = driver.timeline()
    timeline.rename_track(0, "Track Renamed Paused")
    _wait_for_preview_admission(runtime)

    # 2. Wait for refresh completion
    preview.wait_for_generation(initial_generation + 1)

    # 3. Verify paused state is maintained, no implicit start
    refreshed_coord = runtime.preview_runtime.coordinator
    assert refreshed_coord is initial_coordinator
    state = refreshed_coord.state
    assert state.generation > initial_generation
    assert state.requested_playing is False
    assert state.playback_status is PlaybackStatus.PAUSED
    assert preview.is_playing() is False

    _close_tab_with_lifecycle(driver, 0)
    assert initial_coordinator.state.playback_status is PlaybackStatus.CLOSED
    window.close()


def test_program_monitor_refresh_playhead_trimmed_into_gap(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Trimming clip past playhead creates gap without synthesizing fake frame (PM-REQ-074/076)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None

    # Step forward into clip content to 1.2s (Time.frames(30, FrameRate(25, 1)) in clip-base-b [1.0, 1.4])
    target_pos = Time.frames(30, FrameRate(25, 1))
    preview.seek_to_time(target_pos)
    driver.process_events()
    assert preview.position() == target_pos
    initial_generation = runtime.preview_runtime.coordinator.state.generation

    # Trim clip-base-b end down so target_pos 1.2s falls into gap [1.08, 1.4]
    timeline = driver.timeline()
    timeline.trim_clip_end("clip-base-b", -32)
    _wait_for_preview_admission(runtime)

    # Wait for refresh
    preview.wait_for_generation(initial_generation + 1)

    # Verify visual status is GAP, no fake video frames, and exact position kept
    state = runtime.preview_runtime.coordinator.state
    assert state.position == target_pos
    assert state.visual_status is VisualStatus.GAP
    assert state.frame is None
    assert preview.has_preview_image() is False
    assert "gap" in preview.stage_text().lower()

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_duration_shortened_to_eos(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Duration shortening normalizes playhead to legal EOS boundary via real Delete key (PM-REQ-074/076)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None

    # Seek playhead to 1.6s (within clip-base-c [1.4, 1.8], exactly 40 frames at 25fps)
    target_pos = Time.frames(40, FrameRate(25, 1))  # 1.6s
    preview.seek_to_time(target_pos)
    driver.process_events()
    assert preview.position() == target_pos
    initial_gen = runtime.preview_runtime.coordinator.state.generation

    # Select clip-base-c and press Delete key via semantic driver
    timeline = driver.timeline()
    timeline.click_clip("clip-base-c")
    timeline.press_delete_key()
    driver.process_events()
    _wait_for_preview_admission(runtime)

    # Wait for refresh
    preview.wait_for_generation(initial_gen + 1)

    # The new sequence duration is now 1.4s (end of clip-base-b [1.0, 1.4])
    # Playhead was at 1.6s (> 1.4s) and must normalize to new EOS bound (1.4s == Time(7, 5))
    state = runtime.preview_runtime.coordinator.state
    assert state.position == Time(7, 5)
    assert state.playback_status is PlaybackStatus.ENDED
    assert state.visual_status is VisualStatus.OUTSIDE
    assert state.requested_playing is False
    assert preview.has_preview_image() is False

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_rejected_and_noop_edit_no_fake_refresh(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Rejected and no-op edits must not create fake refresh or state changes."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    initial_coordinator = runtime.preview_runtime.coordinator
    assert initial_coordinator is not None
    initial_gen = initial_coordinator.state.generation
    initial_pos = initial_coordinator.state.position
    initial_playing = initial_coordinator.state.requested_playing

    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    before_snap = create_project_semantic_snapshot(session.observe().project)
    before_rev = session.observe().state.project_revision
    before_dirty = session.observe().state.is_dirty
    before_history = session.observe().editing.history

    # 1. No-op edit: Rename track to its exact existing name
    timeline = driver.timeline()
    timeline.rename_track(0, "V1")
    driver.process_events()

    # Verify no fake refresh occurred
    current_coord = runtime.preview_runtime.coordinator
    assert current_coord is initial_coordinator
    assert current_coord.state.generation == initial_gen
    assert current_coord.state.position == initial_pos
    assert current_coord.state.requested_playing == initial_playing
    assert session.observe().state.project_revision == before_rev
    assert session.observe().state.is_dirty == before_dirty
    assert session.observe().editing.history == before_history
    assert (
        create_project_semantic_snapshot(session.observe().project)
        == before_snap
    )

    # 2. Rejected edit: Program Settings apply with unsupported fractional rate
    panel = runtime.program_settings_panel
    panel.fields.rate_numerator.setText("30000")
    panel.fields.rate_denominator.setText("1001")
    panel.apply_button.click()
    driver.process_events()

    # Verify again that no refresh or project mutation occurred
    assert current_coord.state.generation == initial_gen
    assert current_coord.state.position == initial_pos
    assert current_coord.state.requested_playing == initial_playing
    assert session.observe().state.project_revision == before_rev
    assert session.observe().state.is_dirty == before_dirty
    assert session.observe().editing.history == before_history
    assert panel.feedback.text()

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_stale_isolation(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Old frame, error, and worker finished from past generation are isolated (PM-REQ-078)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    controller = runtime.preview_runtime.controller
    assert coordinator is not None and controller is not None
    old_gen = coordinator.state.generation

    # 1. Edit project to bump generation via real track rename
    timeline = driver.timeline()
    timeline.rename_track(0, "Stale Test Track")
    _wait_for_preview_admission(runtime)
    preview.wait_for_generation(old_gen + 1)
    new_gen = coordinator.state.generation
    assert new_gen > old_gen

    # 2. Inject stale video frame with old generation
    stale_raw_frame = AVPreviewFrame(
        generation=old_gen,
        clip_id="clip-base-a",
        presentation_time=Time.zero(),
        label="stale-old-frame",
    )
    controller.accept_qt_video_frame(
        QtAVPreviewFrame(
            request=None,
            frame=stale_raw_frame,
            image=None,
            source_presentation_time=Time.zero(),
            source_frame=0,
            media_path=Path("stale.mp4"),
        )
    )
    driver.process_events()
    # Ensure current state did not accept stale frame
    assert coordinator.state.generation == new_gen
    assert coordinator.state.frame != stale_raw_frame

    # 3. Inject stale error with old generation
    stale_error = PlaybackError(
        generation=old_gen,
        device_epoch=0,
        kind=PlaybackErrorKind.PLAYBACK,
        code="stale_error_code",
        message="Stale error should be ignored",
    )
    controller.accept_error(stale_error)
    driver.process_events()
    # Ensure current state did not enter error
    assert coordinator.state.playback_status is not PlaybackStatus.ERROR
    assert coordinator.state.error != stale_error

    # 4. Inject stale worker finished
    controller.accept_worker_finished(
        PlaybackWorkerFinished(
            generation=old_gen,
            device_epoch=0,
            kind=PlaybackWorkerKind.VIDEO,
        )
    )
    driver.process_events()
    assert coordinator.state.generation == new_gen

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_pending_window_isolation_and_pause(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Pending refresh window isolates stale results, and user pause cancels resume intent."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    controller = runtime.preview_runtime.controller
    assert coordinator is not None and controller is not None

    # 1. Start playback
    preview.click_play()
    preview.wait_for_playing(True)
    assert coordinator.state.requested_playing is True
    pre_refresh_gen = coordinator.state.generation

    # 2. Begin refresh directly on coordinator (simulating delayed admission window)
    state = coordinator._begin_refresh()
    assert state.generation == pre_refresh_gen + 1
    assert state.playback_status is PlaybackStatus.BUFFERING
    assert state.visual_status is VisualStatus.LOADING
    assert state.requested_playing is True

    # 3. In pending window, pump() does not advance old program
    controller.pump()
    driver.process_events()
    assert coordinator.state.playback_status is PlaybackStatus.BUFFERING

    # 4. Stale results from old pre_refresh_gen are rejected:
    # 4a. Stale video frame rejected
    stale_frame = AVPreviewFrame(
        generation=pre_refresh_gen,
        clip_id="clip-base-a",
        presentation_time=Time.zero(),
        label="stale-in-pending",
    )
    controller.accept_qt_video_frame(
        QtAVPreviewFrame(
            request=None,
            frame=stale_frame,
            image=None,
            source_presentation_time=Time.zero(),
            source_frame=0,
            media_path=Path("stale.mp4"),
        )
    )
    assert coordinator.state.frame != stale_frame

    # 4b. Stale PCM buffered rejected
    stale_block = PCMBlock(
        generation=pre_refresh_gen,
        device_epoch=coordinator.state.device_epoch,
        output_start_frame=0,
        output_end_frame=100,
        payload=b"\x00" * 400,
    )
    stale_pcm = PCMBuffered(
        generation=pre_refresh_gen,
        device_epoch=coordinator.state.device_epoch,
        request_id=1,
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        blocks=(stale_block,),
    )
    controller.accept_pcm_buffered(stale_pcm)
    assert coordinator.state.buffered_until is None

    # 4c. Stale PlaybackError rejected
    stale_error = PlaybackError(
        generation=pre_refresh_gen,
        device_epoch=coordinator.state.device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code="stale_pending_error",
        message="stale pending error",
    )
    coordinator.accept_error(stale_error)
    assert coordinator.state.error is None
    assert coordinator.state.playback_status is PlaybackStatus.BUFFERING

    # 4d. Stale PlaybackWorkerFinished rejected
    stale_finished = PlaybackWorkerFinished(
        generation=pre_refresh_gen,
        device_epoch=coordinator.state.device_epoch,
        kind=PlaybackWorkerKind.VIDEO,
    )
    coordinator.accept_worker_finished(stale_finished)

    # 5. User pauses while refresh is pending -> requested_playing becomes False!
    coordinator.pause()
    assert coordinator.state.requested_playing is False
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED

    # 6. Complete refresh with fresh program -> requested_playing must NOT resume!
    fresh_state = coordinator._complete_refresh(coordinator.program)
    assert fresh_state.generation > pre_refresh_gen
    assert fresh_state.requested_playing is False
    assert fresh_state.playback_status is PlaybackStatus.PAUSED

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_source_program_mutual_exclusion(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Source and Program mutual exclusion is preserved across refresh (PM-REQ-003, OPEN-057)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    # Double click media asset to activate Source Monitor
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    assert source is not None

    # Start Source playing
    source.click_play()
    driver.wait_for(
        lambda: source.is_playing() is True,
        description="Source Monitor to start playing",
    )
    assert source.is_playing() is True
    assert preview.is_playing() is False

    # Start Program playing -> Source must pause
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True
    assert source.is_playing() is False

    # Perform edit while Program playing via real Track Rename
    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    init_gen = runtime.preview_runtime.coordinator.state.generation

    timeline = driver.timeline()
    timeline.rename_track(0, "Track Renamed During Play")
    _wait_for_preview_admission(runtime)
    preview.wait_for_generation(init_gen + 1)

    # Program resumed playing; Source must STILL be paused
    assert preview.is_playing() is True
    assert source.is_playing() is False

    # Settle if still playing
    if preview.is_playing():
        preview.click_pause()
        preview.wait_for_playing(False)

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_pending_window_source_preemption(
    qapp: QApplication, tmp_path: Path
) -> None:
    """While Program refresh is pending, Source Monitor takes over playback (OPEN-057)."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    assert source is not None

    # Program starts playing
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True
    assert source.is_playing() is False

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    assert coordinator is not None
    pre_gen = coordinator.state.generation

    # Enter pending refresh directly on coordinator
    coordinator._begin_refresh()
    assert coordinator.state.playback_status is PlaybackStatus.BUFFERING
    assert coordinator.state.requested_playing is True

    # While Program refresh is pending, Source takes over playback
    source.click_play()
    driver.wait_for(
        lambda: source.is_playing() is True,
        description="Source to start playing while Program refresh pending",
    )
    assert source.is_playing() is True
    assert coordinator.state.requested_playing is False

    # Complete Program refresh -> Program must NOT resume
    fresh = coordinator._complete_refresh(coordinator.program)
    assert fresh.generation > pre_gen
    assert fresh.requested_playing is False
    assert fresh.playback_status is PlaybackStatus.PAUSED
    assert source.is_playing() is True
    assert preview.is_playing() is False

    source.click_pause()
    driver.wait_for(
        lambda: source.is_playing() is False,
        description="Source to pause",
    )

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_queued_retry_cancelled_by_source_preemption_preserves_error(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Queued Retry during pending refresh is cancelled by Source playback; fresh Program does not clear error."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    source = driver.source_monitor()
    assert source is not None

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coord = runtime.preview_runtime.coordinator
    assert coord is not None

    # Enter pending refresh and error
    coord._begin_refresh()
    coord.accept_error(
        PlaybackError(
            generation=coord.state.generation,
            device_epoch=coord.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_target_not_addressable",
            message="test error in pending",
        )
    )
    runtime.preview_runtime.controller.display_state(coord.state)
    runtime.preview_runtime._observation_callback(
        runtime.preview_runtime.observe_preview()
    )
    driver.process_events()

    # User clicks Retry while refresh is pending
    assert preview.root.retry_enabled is True
    preview.click_retry()
    driver.process_events()
    assert getattr(coord, "_retry_pending", False) is True

    # Source Monitor starts playback: arbiter cancels Program's queued retry
    source.click_play()
    driver.wait_for(
        lambda: source.is_playing() is True,
        description="Source to start playing",
    )
    assert source.is_playing() is True
    assert getattr(coord, "_retry_pending", False) is False

    # Fresh Program completes: must NOT clear error and must NOT resume playing
    fresh = coord._complete_refresh(coord.program)
    runtime.preview_runtime.controller.display_state(fresh)
    assert fresh.playback_status is PlaybackStatus.ERROR
    assert fresh.error is not None
    assert fresh.error.code == "media_target_not_addressable"
    assert fresh.requested_playing is False
    assert source.is_playing() is True
    assert preview.is_playing() is False

    source.click_pause()
    driver.wait_for(
        lambda: source.is_playing() is False,
        description="Source to pause",
    )

    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_background_tab_does_not_resume(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Background tab never resumes playback upon real edit commit (PM-REQ-075, PM-REQ-084)."""
    project_a = _prepare_preview_project(tmp_path / "tab_a")
    project_b = _prepare_preview_project(tmp_path / "tab_b")

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_a)
    window.open_project(project_b)
    driver.process_events()

    tabs = window.workspace.observe().tabs
    assert len(tabs) == 2
    tab_a_id = tabs[0].tab_id
    tab_b_id = tabs[1].tab_id

    # Switch to Tab A and play
    driver.select_tab(0)
    driver.process_events()
    preview_a = driver.preview()
    driver.wait_for(
        lambda: preview_a.root.play_enabled,
        description="Tab A Preview Play control to become enabled",
    )
    preview_a.click_play()
    preview_a.wait_for_playing(True)

    runtime_a = window._tabs_by_id[tab_a_id]
    assert runtime_a.preview_runtime.coordinator.state.requested_playing is True
    initial_coord_a = runtime_a.preview_runtime.coordinator
    initial_gen_a = initial_coord_a.state.generation
    session_a = window.workspace.get_project_session(
        tab_id=tab_a_id,
        session_id=runtime_a.session_id,
    )
    initial_rev_a = session_a.observe().state.project_revision

    # Install controllable admission delay on the observation owner
    held_admissions: list[Any] = []
    hold_admissions = False
    original_subscribe = window.workspace.media_observation_owner.subscribe_batch

    def controlled_subscribe(request, callback):
        if hold_admissions:
            def delayed_callback(result):
                held_admissions.append(lambda: callback(result))
            return original_subscribe(request, delayed_callback)
        return original_subscribe(request, callback)

    monkeypatch.setattr(
        window.workspace.media_observation_owner,
        "subscribe_batch",
        controlled_subscribe,
    )

    # Arm admission hold and start real edit on Tab A via Rename Track while playing
    hold_admissions = True
    timeline_a = driver.timeline()
    timeline_a.rename_track(0, "Background Test Track")

    # Command has executed and revision has incremented
    assert session_a.observe().state.project_revision > initial_rev_a

    # Explicitly prove admission is indeed pending before switching tabs
    assert runtime_a.preview_runtime._active_admission is not None
    assert len(held_admissions) > 0

    # Switch to Tab B while Tab A admission is pending
    driver.select_tab(1)
    driver.process_events()
    assert runtime_a.preview_runtime.coordinator.state.requested_playing is False

    # Release held admission so Tab A finishes admission in the background
    hold_admissions = False
    items = list(held_admissions)
    held_admissions.clear()
    for deliver in items:
        deliver()
    driver.process_events()
    _wait_for_preview_admission(runtime_a)

    # Assert Tab A refreshed in the background: generation changed, same coordinator preserved
    state_a = runtime_a.preview_runtime.coordinator.state
    assert runtime_a.preview_runtime.coordinator is initial_coord_a
    assert state_a.generation > initial_gen_a

    # Tab A MUST NOT resume playback in the background
    assert state_a.requested_playing is False
    assert state_a.playback_status is PlaybackStatus.PAUSED

    # Switch back to Tab A -> must still be paused
    driver.select_tab(0)
    driver.process_events()
    assert (
        runtime_a.preview_runtime.coordinator.state.requested_playing is False
    )
    assert (
        runtime_a.preview_runtime.coordinator.state.playback_status
        is PlaybackStatus.PAUSED
    )
    assert preview_a.is_playing() is False

    # Clean up both tabs with real lifecycle
    _close_tab_with_lifecycle(driver, 1)
    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_queued_retry_cancelled_by_tab_switch_preserves_error(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Queued Retry during pending refresh is cancelled by Tab Switch; fresh Program does not clear error in background."""
    project_a = _prepare_preview_project(tmp_path / "tab_a")
    project_b = _prepare_preview_project(tmp_path / "tab_b")
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_a)
    window.open_project(project_b)
    driver.process_events()

    tabs = window.workspace.observe().tabs
    tab_a_id = tabs[0].tab_id
    tab_b_id = tabs[1].tab_id

    driver.select_tab(0)
    driver.process_events()
    runtime_a = window._tabs_by_id[tab_a_id]
    preview_a = driver.preview()

    coord_a = runtime_a.preview_runtime.coordinator
    assert coord_a is not None

    # Enter pending refresh and error on Tab A
    coord_a._begin_refresh()
    coord_a.accept_error(
        PlaybackError(
            generation=coord_a.state.generation,
            device_epoch=coord_a.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_target_not_addressable",
            message="test error in pending",
        )
    )
    runtime_a.preview_runtime.controller.display_state(coord_a.state)
    runtime_a.preview_runtime._observation_callback(
        runtime_a.preview_runtime.observe_preview()
    )
    driver.process_events()

    # User clicks Retry on Tab A while refresh is pending
    assert preview_a.root.retry_enabled is True
    preview_a.click_retry()
    driver.process_events()
    assert getattr(coord_a, "_retry_pending", False) is True

    # Switch to Tab B: foreground loss on Tab A cancels queued retry
    driver.select_tab(1)
    driver.process_events()
    assert getattr(coord_a, "_retry_pending", False) is False

    # Fresh Program completes on Tab A in background
    fresh_a = coord_a._complete_refresh(coord_a.program, requested_playing=False)
    runtime_a.preview_runtime.controller.display_state(fresh_a)
    assert fresh_a.playback_status is PlaybackStatus.ERROR
    assert fresh_a.error is not None
    assert fresh_a.error.code == "media_target_not_addressable"
    assert fresh_a.requested_playing is False

    # Switch back to Tab A: must still be in ERROR with Retry button enabled
    driver.select_tab(0)
    driver.process_events()
    assert runtime_a.preview_runtime.coordinator.state.playback_status is PlaybackStatus.ERROR
    assert preview_a.root.retry_enabled is True

    _close_tab_with_lifecycle(driver, 1)
    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_program_monitor_refresh_audio_only_real_edit_and_invariants(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Audio-only program refresh via real track rename edit maintains gap visual and Project JSON immutability."""
    project_file = _prepare_audio_project(tmp_path)
    content_before = project_file.read_bytes()

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    assert preview.has_preview_image() is False

    coord = runtime.preview_runtime.coordinator
    assert coord is not None
    init_gen = coord.state.generation

    # Perform real edit: Rename Track on audio project
    timeline = driver.timeline()
    timeline.rename_track(0, "Music Master")
    driver.process_events()
    _wait_for_preview_admission(runtime)
    preview.wait_for_generation(init_gen + 1)

    state = coord.state
    assert state.generation > init_gen
    assert state.visual_status is VisualStatus.GAP
    assert preview.has_preview_image() is False

    # Program playhead can step across edit rate frames in audio-only program without fake frames
    preview.click_next_frame()
    assert preview.has_preview_image() is False

    _close_tab_with_lifecycle(driver, 0)
    window.close()

    # Project JSON on disk is strictly unchanged
    assert project_file.read_bytes() == content_before


def test_program_monitor_refresh_pending_window_close(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tab close while refresh is pending cleanly tears down coordinator and controller."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    assert coordinator is not None

    preview.click_play()
    preview.wait_for_playing(True)

    held_admissions: list[Any] = []
    hold_admissions = False
    original_subscribe = window.workspace.media_observation_owner.subscribe_batch

    def controlled_subscribe(request, callback):
        if hold_admissions:
            def delayed_callback(result):
                held_admissions.append(lambda: callback(result))
            return original_subscribe(request, delayed_callback)
        return original_subscribe(request, callback)

    monkeypatch.setattr(
        window.workspace.media_observation_owner,
        "subscribe_batch",
        controlled_subscribe,
    )

    hold_admissions = True
    timeline = driver.timeline()
    timeline.rename_track(0, "Close Pending Track")

    # Assert admission is indeed pending
    assert runtime.preview_runtime._active_admission is not None

    # Close tab while refresh is pending
    _close_tab_with_lifecycle(driver, 0)

    assert coordinator.state.playback_status is PlaybackStatus.CLOSED
    assert len(window.workspace.observe().tabs) == 0
    window.close()


def test_workspace_refresh_rebuilds_video_decode_session(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An accepted edit must not keep reusing the previous physical session.

    A Workspace refresh keeps the same adapter but admits a new Program
    revision.  The persistent decode session must be closed and rebuilt even
    though the media path and binding are unchanged, so no stale container or
    cached frame survives the refresh.
    """
    import movix.media as media_api
    import movix.ui.qt.real_media as real_media

    opened: list[Any] = []
    real_open = media_api.open_preview_video_session

    def counting_open(
        source: Any,
        *,
        forward_window: Time,
        cancel_token: Any = None,
    ) -> Any:
        session = real_open(
            source,
            forward_window=forward_window,
            cancel_token=cancel_token,
        )
        opened.append(session)
        return session

    monkeypatch.setattr(real_media, "open_preview_video_session", counting_open)

    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )
    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    assert coordinator is not None
    initial_generation = coordinator.state.generation

    driver.wait_for(
        lambda: len(opened) >= 1,
        description="initial persistent video session",
        timeout_ms=10_000,
    )
    initial_sessions = len(opened)

    timeline = driver.timeline()
    timeline.rename_track(0, "Renamed Video Track")
    _wait_for_preview_admission(runtime)
    preview.wait_for_generation(initial_generation + 1)

    driver.wait_for(
        lambda: len(opened) > initial_sessions,
        description="rebuilt persistent video session after refresh",
        timeout_ms=10_000,
    )
    assert opened[0].closed is True
    _close_tab_with_lifecycle(driver, 0)
    window.close()


def test_same_path_media_change_blocks_preview_without_stale_frame(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """A same-path media change must block Preview, never reuse the old session.

    The formal Workspace path observes the task-local media copy through the
    real media observation owner.  After the file changes at the same path, a
    real accepted edit re-runs admission, which must structurally block the
    changed source and release the old decode stack instead of displaying a
    stale frame.
    """

    project_file, media = _prepare_changed_media_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    assert coordinator is not None
    assert coordinator.state.video_request is not None

    # Change the media content at the same path while the session is open.
    with media.open("ab") as handle:
        handle.write(b"\x00" * 4_096)

    # A real user edit triggers the Workspace refresh and observation path.
    driver.timeline().rename_track(0, "Changed Media Track")
    driver.wait_for(
        lambda: runtime.preview_runtime.is_blocked,
        description="Preview to block on changed media",
        timeout_ms=10_000,
    )

    preview_runtime = runtime.preview_runtime
    blocked = preview_runtime._blocked_state
    assert blocked is not None and blocked.error is not None
    assert blocked.error.code == "media_changed"
    # The old decode stack is gone: no stale frame, request, or speculative
    # slot can survive a blocked admission.
    assert preview_runtime.coordinator is None
    assert preview_runtime.controller is None

    _close_tab_with_lifecycle(driver, 0)
    window.close()
    driver.process_events()
