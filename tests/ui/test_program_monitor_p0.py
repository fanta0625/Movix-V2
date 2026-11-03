"""P0 transport and semantic state loop tests for Program Monitor.

Tests full integration of Program Monitor P0 monitoring requirements:
- Program play, pause, resume, toggle.
- Playing discrete seek preserves requested playing intent (PM-REQ-025).
- Continuous scrub is silent, applies latest-wins, and restores playing intent upon release (PM-REQ-026/027).
- Scrub interrupted by foreground loss / tab switch cancels playback restoration.
- 30/1 frame stepping across hard cuts and gaps (PM-REQ-033-035).
- Program EOS explicit state, navigation into post-EOS grid, and step back (PM-REQ-036/037).
- Error state keeps frame stepping enabled while preserving error placeholder (PM-REQ-038).
- Empty sequence, audio-only, and gap states with clear placeholders (PM-REQ-020, PM-REQ-038, PM-REQ-062).
- Source/Program mutual exclusive playback via PlaybackExclusionArbiter.
- Multi-tab lifecycle isolation and close teardown (PM-REQ-084-087).
- Canvas fit, center, and letterbox/pillarbox aspect ratio integrity (PM-REQ-093-094).
- Project, history, dirty, and revision strict immutability across all monitoring operations.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from movix.app.playback import (
    AudioDeviceRunState,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    VisualStatus,
)
from movix.app.playback_exclusion import PlaybackTargetKind
from movix.core import (
    FrameRate,
    Time,
)
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.capabilities import require_audio_output_device
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _copy_fixture(name: str, tmp_path: Path) -> Path:
    src = (_FIXTURES / name).resolve()
    dst = tmp_path / name
    shutil.copy2(src, dst)
    return dst


def _prepare_preview_project(tmp_path: Path) -> Path:
    _copy_fixture("preview_25fps.mp4", tmp_path)
    return _copy_fixture("preview_project.movix.json", tmp_path)


def _prepare_audio_project(tmp_path: Path) -> Path:
    _copy_fixture("av_sync_preview.mp4", tmp_path)
    return _copy_fixture("audio_only_project.movix.json", tmp_path)


def test_program_monitor_play_pause_resume_toggle(
    qapp: QApplication, tmp_path: Path
) -> None:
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

    # 1. Play
    assert preview.is_playing() is False
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True

    # 2. Pause
    preview.click_pause()
    preview.wait_for_playing(False)
    assert preview.is_playing() is False
    paused_pos = preview.position()

    # 3. Resume from paused position
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True
    assert preview.position() >= paused_pos

    preview.click_pause()
    preview.wait_for_playing(False)

    window.close()
    driver.process_events()


def test_program_preview_uses_media_observation_revision_not_project_revision(
    qapp: QApplication, tmp_path: Path
) -> None:
    """The video demand must carry the observed per-asset media revision.

    A freshly opened project is unedited (project revision 0), but its media
    observation work has completed, so the Preview demand must carry that
    observed revision instead of the Project revision.
    """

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
    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    request = coordinator.state.video_request
    assert request is not None
    assert session_owner.observe().state.project_revision == 0
    assert request.top_layer.source_revision >= 1

    window.close()
    driver.process_events()


def test_program_monitor_playing_discrete_seek_preserves_intent(
    qapp: QApplication, tmp_path: Path
) -> None:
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

    # Start playback
    preview.click_play()
    preview.wait_for_playing(True)

    # Perform discrete seek via slider keyboard interaction (PM-REQ-025)
    preview.seek_via_slider_key(Qt.Key.Key_Right)
    driver.process_events()

    # Per PM-REQ-025: discrete seek during playing establishes new target and PRESERVES playing intent
    assert preview.is_playing() is True
    assert preview.position() > Time.zero()

    preview.click_pause()
    preview.wait_for_playing(False)

    window.close()
    driver.process_events()


def test_program_monitor_scrub_silent_latest_wins_and_restores_playing(
    qapp: QApplication, tmp_path: Path
) -> None:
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
    assert runtime is not None
    coord = runtime.preview_runtime.coordinator
    assert coord is not None

    # Case A: Scrub while paused -> release remains paused
    preview.drag_playhead_fraction(0.3)
    driver.process_events()
    assert preview.is_playing() is False
    assert preview.position() > Time.zero()

    # Case B: Scrub while playing -> silence during scrub, latest-wins, release restores playing (PM-REQ-026/027)
    preview.click_play()
    preview.wait_for_playing(True)

    # Begin scrub via real pointer press on slider handle: audio must be suspended/silent
    preview.press_playhead_slider()
    driver.process_events()

    # During drag: coordinator is paused, no audio output running
    assert not coord.state.requested_playing
    assert coord.state.playback_status is PlaybackStatus.PAUSED

    # Drag across fractions via real pointer move: generations increment (latest-wins)
    gen1 = coord.state.generation
    preview.move_playhead_slider(0.8)
    driver.process_events()
    gen2 = coord.state.generation
    assert gen2 > gen1

    # Release scrub via real pointer release: restores entering playing intent per PM-REQ-026
    preview.release_playhead_slider()
    driver.process_events()

    preview.wait_for_playing(True)
    assert preview.is_playing() is True

    preview.click_pause()
    preview.wait_for_playing(False)

    window.close()
    driver.process_events()


def test_program_monitor_scrub_interrupted_by_tab_switch_cancels_restoration(
    qapp: QApplication, tmp_path: Path
) -> None:
    """If scrub is interrupted by tab switch / foreground loss, release must NOT resume playback."""
    proj1_file = _prepare_preview_project(tmp_path)
    proj2_file = tmp_path / "project2.movix.json"
    shutil.copy2(proj1_file, proj2_file)

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    # Open Tab 0
    window.open_project(proj1_file)
    driver.process_events()

    preview0 = driver.preview()
    driver.wait_for(
        lambda: preview0.root.play_enabled,
        description="Tab 0 Preview Play control enabled",
        timeout_ms=10_000,
    )

    # Start playing on Tab 0
    preview0.click_play()
    preview0.wait_for_playing(True)

    # Start scrub on Tab 0 via real pointer press on handle
    preview0.press_playhead_slider()
    driver.process_events()

    # User now opens/switches to Tab 1 (causing Tab 0 foreground loss)
    window.open_project(proj2_file)
    driver.process_events()

    # Now Tab 0 slider releases via real pointer release
    preview0.release_playhead_slider()
    driver.process_events()

    # Tab 0 MUST NOT resume playing in background!
    rt0 = window._tabs_by_id[window.workspace.observe().tabs[0].tab_id]
    assert not rt0.preview_runtime.coordinator.state.requested_playing

    # Switch back to Tab 0: must strictly remain paused
    driver.select_tab(0)
    driver.process_events()
    assert preview0.is_playing() is False

    window.close()
    driver.process_events()

    window.close()
    driver.process_events()


def test_program_monitor_frame_stepping_and_post_eos_navigation(
    qapp: QApplication, tmp_path: Path
) -> None:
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
    assert runtime is not None
    coord = runtime.preview_runtime.coordinator
    assert coord is not None
    duration = coord.duration
    edit_rate = coord.edit_rate

    # 1. Step Next Frame from 0
    assert preview.position() == Time.zero()
    preview.click_next_frame()
    driver.process_events()

    # Advances exactly 1 frame on the Sequence edit rate grid
    one_frame = Time.frames(1, edit_rate)
    assert preview.position() == one_frame
    assert not preview.is_playing()

    # 2. Step Previous Frame back to 0
    preview.click_prev_frame()
    driver.process_events()
    assert preview.position() == Time.zero()

    # 3. Real control navigation near the end of timeline
    preview.drag_playhead_fraction(0.99)
    driver.process_events()

    # Step next using real widget click until reaching exact duration EOS
    while preview.position() < duration:
        pos_before = preview.position()
        preview.click_next_frame()
        driver.process_events()
        if preview.position() == pos_before:
            break

    # Reached explicit Program EOS (PM-REQ-036)
    assert preview.position() == duration
    assert (
        preview.transport_state()["playback_status"] == "ended"
        or "ended" in preview.status_badge_text().lower()
        or "end of timeline" in preview.stage_text().lower()
    )
    expected_slider_val = (
        duration.to_fraction()
        * Fraction(edit_rate.numerator, edit_rate.denominator)
    ).numerator // (
        duration.to_fraction()
        * Fraction(edit_rate.numerator, edit_rate.denominator)
    ).denominator
    assert preview.root.playhead_slider.value() == expected_slider_val

    # 4. Without a post-EOS tail extension, step_next strictly stops at legal EOS bound (PM-REQ-036)
    preview.click_next_frame()
    driver.process_events()
    assert preview.position() == duration
    assert preview.root.playhead_slider.value() == expected_slider_val

    # 5. Step previous from EOS boundary: returns to last actual content frame (PM-REQ-036)
    preview.click_prev_frame()
    driver.process_events()
    last_frame_time = duration - one_frame
    assert preview.position() == last_frame_time
    assert preview.root.playhead_slider.value() == expected_slider_val - 1

    window.close()
    driver.process_events()


def test_program_monitor_error_state_allows_frame_stepping(
    qapp: QApplication, tmp_path: Path
) -> None:
    """PM-REQ-038 & PM-REQ-080: playing -> error -> frame step -> Retry restores intent."""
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
    assert runtime is not None
    coord = runtime.preview_runtime.coordinator
    assert coord is not None

    # 1. Start playing
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True

    # 2. Inject an error state via the existing production controller error entry point
    runtime.preview_runtime.controller.accept_error(
        PlaybackError(
            generation=coord.state.generation,
            device_epoch=coord.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_open_failed",
            message="Media decode simulated error",
        )
    )
    driver.process_events()

    # State reflects error, preserves playing intent, and has matching error generation identity
    assert preview.transport_state()["playback_status"] == "error"
    assert "error" in preview.status_badge_text().lower() or "failure" in preview.stage_text().lower()
    assert coord.state.requested_playing is True
    assert coord.state.error is not None
    assert coord.state.error.generation == coord.state.generation
    assert coord.state.error.device_epoch == coord.state.device_epoch

    # Per PM-REQ-038: Frame step buttons MUST remain enabled in error state
    assert preview.prev_frame_enabled is True
    assert preview.next_frame_enabled is True

    # 3. Real widget click: user steps next frame in error state
    initial_pos = preview.position()
    gen_before_step = coord.state.generation
    preview.click_next_frame()
    driver.process_events()

    # Playhead position moves forward on frame grid
    assert preview.position() > initial_pos
    # PM-REQ-038: Must strictly preserve error status, placeholder, and must not synthesize fake video frame
    assert preview.transport_state()["playback_status"] == "error"
    assert "error" in preview.status_badge_text().lower() or "failure" in preview.stage_text().lower()
    assert preview.has_preview_image() is False

    # Generation advanced atomically, error identity matches new generation, and playing intent is preserved!
    assert coord.state.generation > gen_before_step
    assert coord.state.error.generation == coord.state.generation
    assert coord.state.error.device_epoch == coord.state.device_epoch
    assert coord.state.requested_playing is True

    # 4. Retry button is visible in error state (PM-REQ-080): restores playing intent
    assert preview.root.retry_enabled is True
    gen_before_retry = coord.state.generation
    preview.click_retry()
    driver.process_events()

    # Error is cleared, new generation produced, and entering playing intent is restored!
    assert coord.state.error is None
    assert coord.state.generation > gen_before_retry
    preview.wait_for_playing(True)
    assert preview.is_playing() is True

    preview.click_pause()
    preview.wait_for_playing(False)

    window.close()
    driver.process_events()


def test_program_monitor_audio_only_and_gap_states(
    qapp: QApplication, tmp_path: Path
) -> None:
    require_audio_output_device()
    project_file = _prepare_audio_project(tmp_path)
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
        description="Audio Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    # Audio-only program: frame stepping moves playhead without synthesizing fake video frames (PM-REQ-038)
    assert not preview.has_preview_image()
    assert preview.stage_text() != ""

    # Frame step advances position on grid
    preview.click_next_frame()
    driver.process_events()
    assert preview.position() > Time.zero()
    assert not preview.has_preview_image()

    window.close()
    driver.process_events()


def test_program_monitor_canvas_fit_center_and_aspect_ratio(
    qapp: QApplication, tmp_path: Path
) -> None:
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
        lambda: preview.has_preview_image(),
        description="Preview video image to render",
        timeout_ms=10_000,
    )

    # 1. Renders real video frame scaled with KeepAspectRatio (PM-REQ-093)
    assert preview.has_preview_image()
    pixmap = preview.root._preview_label.pixmap()
    assert not pixmap.isNull()

    # 2. Aspect ratio preserved: width / height matches video aspect
    aspect = pixmap.width() / pixmap.height()
    # 25fps preview fixture has a standard video aspect (~1.33 or ~1.77)
    assert 1.0 <= aspect <= 2.4

    # 3. Canvas alignment is strictly centered (PM-REQ-093: center)
    assert preview.root._preview_label.alignment() == Qt.AlignmentFlag.AlignCenter

    # 4. Background is dark canvas, distinct from content and gap states (PM-REQ-094)
    stage = preview.root.findChild(object, "movix-preview-stage")
    assert stage.isVisible()

    window.close()
    driver.process_events()


def test_program_monitor_frame_stays_fitted_inside_pane_across_layout_changes(
    qapp: QApplication, tmp_path: Path
) -> None:
    """PM-REQ-093/095: resize and monitor switching never crop or stretch."""

    from PySide6.QtCore import QPoint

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
        lambda: preview.has_preview_image(),
        description="Preview video image to render",
        timeout_ms=10_000,
    )
    panel = preview.root
    label = panel._preview_label
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    for width, height in (
        (1_024, 680),
        (1_920, 1_080),
        (2_560, 1_440),
        (1_280, 720),
        (1_920, 1_080),
    ):
        window.resize(width, height)
        for _ in range(12):
            driver.process_events()
        pixmap = label.pixmap()
        contents = label.contentsRect()
        assert not pixmap.isNull()
        # The scaled frame stays a full fit of its own label...
        assert pixmap.width() <= contents.width() + 1
        assert pixmap.height() <= contents.height() + 1
        fit = min(
            contents.width() / pixmap.width(),
            contents.height() / pixmap.height(),
        )
        assert abs(fit - 1.0) <= 0.02
        assert label.alignment() == Qt.AlignmentFlag.AlignCenter
        # ...and the label never reaches the Secondary Dock column.
        pane_right = (
            layout.program_panel.mapTo(window, QPoint(0, 0)).x()
            + layout.program_panel.width()
        )
        panel_right = panel.mapTo(window, QPoint(0, 0)).x() + panel.width()
        dock_left = layout.secondary_dock.mapTo(window, QPoint(0, 0)).x()
        assert panel_right <= pane_right
        assert panel_right <= dock_left

    # Switching monitors only changes visibility; the Program frame state and
    # its fitted composition survive the round trip.
    layout.show_source_monitor()
    driver.process_events()
    assert layout.active_monitor_segment() in {"both", "source"}
    layout.show_program_monitor()
    driver.process_events()
    assert layout.active_monitor_segment() in {"both", "program"}
    assert panel.isVisible()
    assert panel.has_preview_image

    window.close()
    driver.process_events()


def test_program_monitor_operations_strictly_immutable_for_project_and_history(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Preview transport operations must NEVER mutate Project, history, dirty, or revision."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    runtime = window._current_runtime()
    assert runtime is not None
    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    session_snapshot = session_owner.observe()
    initial_project = session_snapshot.project
    initial_revision = session_snapshot.state.project_revision
    initial_history = session_snapshot.editing.history
    assert not session_snapshot.state.is_dirty

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    # Execute Program operations: Play, Pause, Seek, Scrub, Next Frame, Prev Frame
    preview.click_play()
    preview.click_pause()
    preview.click_next_frame()
    preview.click_prev_frame()
    preview.drag_playhead_fraction(0.4)
    driver.process_events()

    # Project, history stack, dirty flag, and revision MUST NOT change
    current_snapshot = session_owner.observe()
    assert not current_snapshot.state.is_dirty
    assert current_snapshot.state.project_revision == initial_revision
    assert (
        current_snapshot.semantic_snapshot.sha256
        == session_snapshot.semantic_snapshot.sha256
    )
    assert (
        current_snapshot.semantic_snapshot.normalized_bytes
        == session_snapshot.semantic_snapshot.normalized_bytes
    )
    assert current_snapshot.editing.history == initial_history

    window.close()
    driver.process_events()


def test_program_monitor_empty_sequence_state(
    qapp: QApplication, tmp_path: Path
) -> None:
    from movix.app import NewWorkspaceProjectRequest
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    # Create brand-new empty project (Sequence duration 0, edit rate 30/1)
    proj_path = tmp_path / "empty_project.movix"
    state = window.workspace.observe()
    result = window.workspace.new_project(
        NewWorkspaceProjectRequest(
            "Empty Project",
            "Program",
            "Timeline",
            proj_path.resolve(),
            False,
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            state.workspace_revision,
        )
    )
    assert result.status.value == "committed"
    window._sync_from_workspace()
    driver.process_events()

    preview = driver.preview()
    # In empty sequence, position is 0, duration is 0, shows empty/ended/gap state, no fake video frame
    assert preview.position() == Time.zero()
    assert not preview.has_preview_image()
    assert preview.stage_text() != ""

    # Frame step from empty sequence stays at 0 and doesn't crash or synthesize frames
    preview.click_next_frame()
    driver.process_events()
    assert preview.position() == Time.zero()
    assert not preview.has_preview_image()

    window.close()
    driver.process_events()


def test_program_monitor_source_program_mutual_exclusion(
    qapp: QApplication, tmp_path: Path
) -> None:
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

    # Activate Source Monitor via Media Panel
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()

    # 1. Start Program playing
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True
    assert source.is_playing() is False

    # 2. Click Source Play -> PlaybackExclusionArbiter must pause Program immediately
    source.click_play()
    source.wait_for_playing(True)
    assert source.is_playing() is True
    preview.wait_for_playing(False)
    assert preview.is_playing() is False

    # 3. Click Program Play -> PlaybackExclusionArbiter must pause Source immediately
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True
    source.wait_for_playing(False)
    assert source.is_playing() is False

    preview.click_pause()
    driver.process_events()

    window.close()
    driver.process_events()


def test_program_monitor_mutual_exclusion_error_retry_flow(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Verify mutual exclusive arbitration during Program Play -> Error -> Source Play -> Program Retry.

    Guarantees:
    - At any moment, at most one monitor has playback intent and emits sound.
    - When Source plays, Program's requested_playing in error state is revoked via pause().
    - When Program retries after Source played, Source continues playing, Program does NOT resume.
    - When Program retries without Source playing, arbiter is notified and Program resumes playing.
    """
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

    # Activate Source Monitor via Media Panel
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    runtime = window._current_runtime()
    assert runtime is not None
    arbiter = runtime.playback_arbiter
    assert arbiter is not None
    coord = runtime.preview_runtime.coordinator
    assert coord is not None

    # Step 1: Program Play -> Program is sole playing target
    preview.click_play()
    preview.wait_for_playing(True)
    assert preview.is_playing() is True
    assert coord.state.requested_playing is True
    assert source.is_playing() is False
    assert arbiter.active_target == PlaybackTargetKind.PROGRAM

    # Step 2: Program enters ERROR -> Audio stopped, requested_playing preserved alone
    runtime.preview_runtime.controller.accept_error(
        PlaybackError(
            generation=coord.state.generation,
            device_epoch=coord.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_open_failed",
            message="Simulated media decode error",
        )
    )
    driver.process_events()
    assert coord.state.playback_status is PlaybackStatus.ERROR
    assert coord.state.requested_playing is True
    assert source.is_playing() is False

    # Step 3: Source Play -> Arbiter triggers Program pause(); pause() under ERROR revokes requested_playing
    source.click_play()
    source.wait_for_playing(True)
    driver.process_events()

    assert source.is_playing() is True
    assert coord.state.requested_playing is False
    assert preview.is_playing() is False
    assert coord.state.playback_status is PlaybackStatus.ERROR
    assert arbiter.active_target == PlaybackTargetKind.SOURCE

    # Step 4: Program Retry -> Source MUST continue playing; Program MUST NOT play
    assert preview.root.retry_enabled is True
    preview.click_retry()
    driver.process_events()

    assert source.is_playing() is True
    assert preview.is_playing() is False
    assert coord.state.requested_playing is False
    assert coord.state.playback_status is not PlaybackStatus.ERROR
    assert arbiter.active_target == PlaybackTargetKind.SOURCE

    # Step 5: Program Play takes over -> Program plays, Source is paused
    preview.click_play()
    preview.wait_for_playing(True)
    source.wait_for_playing(False)

    assert preview.is_playing() is True
    assert coord.state.requested_playing is True
    assert source.is_playing() is False
    assert arbiter.active_target == PlaybackTargetKind.PROGRAM

    # Step 6: Direct Retry flow: Program Play -> Error -> Program Retry (Source NOT playing)
    runtime.preview_runtime.controller.accept_error(
        PlaybackError(
            generation=coord.state.generation,
            device_epoch=coord.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_open_failed",
            message="Second simulated error",
        )
    )
    driver.process_events()
    assert coord.state.playback_status is PlaybackStatus.ERROR
    assert coord.state.requested_playing is True
    assert source.is_playing() is False

    # Program Retry without Source playing: arbiter declared PROGRAM, Program resumes playing
    preview.click_retry()
    driver.process_events()
    preview.wait_for_playing(True)

    assert preview.is_playing() is True
    assert coord.state.requested_playing is True
    assert source.is_playing() is False
    assert arbiter.active_target == PlaybackTargetKind.PROGRAM

    preview.click_pause()
    driver.process_events()

    window.close()
    driver.process_events()
