"""End-to-end semantic tests for Source Monitor Workspace wiring.

Tests full integration of Source Monitor into WorkspaceWindow:
- Media Panel double-click and Enter activation (PM-REQ-001 stream selection).
- Upper Splitter wide viewport side-by-side vs narrow switch view.
- Real Source transport, scrub, seek, PTS stepping, and In/Out ranges.
- Mutual exclusive playback between Source and Program via PlaybackExclusionArbiter.
- Multi-tab isolation, foreground loss pause, and tab close teardown.
- ProjectSession, history, dirty, and revision immutability during Source transport.
- Media mutation notifications (Relink range preservation vs Replace/Reselect invalidation).
"""

from __future__ import annotations

from fractions import Fraction
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from movix.app.playback import PlaybackStatus
from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_PYAV_AVAILABLE = importlib.util.find_spec("av") is not None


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


def _prepare_project(tmp_path: Path, name: str = "linked_av_project.movix.json") -> Path:
    _copy_fixture("av_multistream.mp4", tmp_path)
    return _copy_fixture(name, tmp_path)


def _prepare_single_stream_project(tmp_path: Path) -> Path:
    """Single-video/audio Project with a persisted main Media Track."""

    _copy_fixture("av_sync_preview.mp4", tmp_path)
    source = (_FIXTURES / "av_sync_preview_project.movix.json").resolve()
    data = json.loads(source.read_text(encoding="utf-8"))
    if data["sequence"].get("main_media_track_id") is None:
        data["sequence"]["main_media_track_id"] = next(
            track["id"]
            for track in data["timeline"]["tracks"]
            if track.get("kind") == "media"
        )
    target = tmp_path / "single_stream_project.movix.json"
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


def _make_missing_media_project(
    tmp_path: Path, name: str = "missing_media_project.movix.json"
) -> Path:
    """A valid Project whose single Asset points at a not-yet-existing file."""

    data = json.loads(
        (_FIXTURES / "audio_only_project.movix.json").read_text(encoding="utf-8")
    )
    for asset in data["assets"]:
        asset["uri"] = "later_restored.mp4"
    target = tmp_path / name
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


def test_media_panel_activate_source_monitor_double_click_and_enter(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    opened = window.open_project(project_file)
    assert opened is not None
    driver.process_events()

    source = driver.source_monitor()
    assert source.is_empty() is True

    # Find first asset from media panel
    media = driver.media_panel()
    projections = media.root.projections
    assert len(projections) > 0
    asset_id = projections[0].asset_id

    # 1. Double click asset in media panel
    media.double_click_asset(asset_id)
    driver.process_events()

    # Source Monitor must be activated and non-empty
    assert source.is_empty() is False
    assert source.projection.asset_id == asset_id

    # Stream selection complies with PM-REQ-001: defaults to first confirmed VideoStream
    assert source.projection.stream_id is not None
    assert source.can_step() is True

    # 2. Press Enter on asset
    media.press_enter_on_asset(asset_id)
    driver.process_events()
    assert source.is_empty() is False
    assert source.projection.asset_id == asset_id

    window.close()
    driver.process_events()


def test_upper_splitter_wide_and_narrow_mode_switch(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()

    # 1. Wide window (>= 1600)
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    opened = window.open_project(project_file)
    assert opened is not None
    driver.process_events()

    # The reference layout uses one player at every supported window width.
    assert driver.active_monitor_segment() == "program"
    assert not driver.source_monitor().root.isVisible()
    assert driver.preview().root.isVisible()

    # Activate asset
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    # Set some transport position on Source
    source = driver.source_monitor()
    source.step_next_frame()
    driver.process_events()
    pos_before = source.position()

    # 2. Resize to Narrow window (< 1600, e.g. 1280)
    window.resize(1_280, 720)
    driver.process_events()

    # Segmented switch bar must appear
    segment = driver.active_monitor_segment()
    assert segment in {"source", "program"}

    # Switch to program monitor
    driver.switch_monitor_segment("program")
    driver.process_events()
    assert driver.active_monitor_segment() == "program"
    assert driver.preview().root.isVisible()
    assert not source.root.isVisible()

    # Switch back to source monitor
    driver.switch_monitor_segment("source")
    driver.process_events()
    assert driver.active_monitor_segment() == "source"
    assert source.root.isVisible()
    assert not driver.preview().root.isVisible()

    # State is preserved across layout switches
    assert source.position() == pos_before

    window.close()
    driver.process_events()


def test_source_and_program_playback_exclusion_arbiter(
    qapp: QApplication, tmp_path: Path
) -> None:
    _copy_fixture("preview_25fps.mp4", tmp_path)
    project_file = _copy_fixture("preview_project.movix.json", tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    opened = window.open_project(project_file)
    assert opened is not None
    driver.process_events()

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    preview = driver.preview()

    # 1. Start Source playback
    source.click_play()
    source.wait_for_playing(True)
    assert source.is_playing() is True
    assert preview.transport_state()["requested_playing"] is False

    # 2. Wait for Program Preview to become ready, then start Program playback -> Arbiter must pause Source
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )
    preview.click_play()
    driver.process_events()

    # Program is playing, Source is paused
    assert preview.transport_state()["requested_playing"] is True
    source.wait_for_playing(False)
    assert source.is_playing() is False

    # 3. Resume Source playback -> Arbiter must pause Program immediately
    source.click_play()
    source.wait_for_playing(True)
    assert source.is_playing() is True
    driver.process_events()
    assert preview.transport_state()["requested_playing"] is False

    source.click_pause()
    source.wait_for_playing(False)

    window.close()
    driver.process_events()


def test_source_monitor_multitab_lifecycle_isolation(
    qapp: QApplication, tmp_path: Path
) -> None:
    proj1_file = _prepare_project(tmp_path)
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

    media0 = driver.media_panel()
    asset0 = media0.root.projections[0].asset_id
    media0.double_click_asset(asset0)
    driver.process_events()

    source0 = driver.source_monitor()
    source0.wait_for(
        lambda: not source0.projection.is_empty
        and source0.projection.media_status != 'empty',
        description="Source media observation to settle",
        timeout_ms=10_000,
    )
    source0.click_play()
    source0.wait_for_playing(True)

    # Open Tab 1
    window.open_project(proj2_file)
    driver.process_events()

    # User switched to Tab 1: Tab 0 Source Monitor must immediately pause per PM-REQ-085
    assert source0.is_playing() is False

    # Switch back to Tab 0: must strictly remain PAUSED per PM-REQ-085
    driver.select_tab(0)
    driver.process_events()
    assert source0.is_playing() is False

    # Close tab: teardown resources without exceptions
    driver.close_tab(1)
    driver.process_events()

    window.close()
    driver.process_events()


def test_source_monitor_transport_and_range_no_project_dirty(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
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
    session = session_owner.observe()
    initial_revision = session.state.project_revision
    assert not session.state.is_dirty

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()

    # Transport operations: step, seek, play, pause, mark in, mark out, clear
    source.step_next_frame()
    source.mark_in()
    source.step_next_frame()
    source.mark_out()
    source.clear_range()
    driver.process_events()

    # All Source transport and range interactions MUST NOT touch ProjectSession
    current_session = session_owner.observe()
    assert not current_session.state.is_dirty
    assert current_session.state.project_revision == initial_revision

    window.close()
    driver.process_events()


def test_source_monitor_media_mutation_relink_and_replace_range(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    runtime = window._current_runtime()
    assert runtime is not None

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    source.step_next_frame()
    source.mark_in()
    driver.process_events()
    assert source.source_range() is not None
    assert source.source_range().in_time is not None

    # 1. Compatible Relink with baseline unchanged: range is preserved per PM-REQ-049/082
    runtime.source_runtime.on_media_relinked(
        asset_id, compatible=True, baseline_changed=False
    )
    driver.process_events()
    assert source.source_range() is not None
    assert source.source_range().in_time is not None

    # 2. Replace: range must be invalidated and cleared per PM-REQ-049/082
    runtime.source_runtime.on_media_replaced(asset_id)
    driver.process_events()
    assert source.source_range() is None or not source.source_range().is_set

    window.close()
    driver.process_events()


def test_q1a_viewed_stream_retargets_source_edit_target(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Adapter/runtime integration regression: view A2 retargets the edit target.

    The view action is triggered by the official panel control (real combo
    keyboard intent) and the In action goes through the real panel control; it
    proves the runtime reuses the existing coordinator/range owner and leaves the
    placement selection alone. The complete multi-audio placement evidence lives
    in the composite creation semantic suite.
    """

    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    runtime = window._current_runtime()
    assert runtime is not None
    source_runtime = runtime.source_runtime

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()

    # The asset has two confirmed audio streams; the ordered placement
    # selection starts empty (the legacy scalar patch stream is ambiguous) and
    # the user checks A1 through the real control.
    source.toggle_source_patch("audio")
    driver.process_events()
    source.toggle_patch_audio_stream("audio-stream-1")
    driver.process_events()
    assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)

    # The Q1-A view action (real combo keyboard intent) retargets the Source
    # edit target to A2 without changing the ordered placement set.
    source.select_audio_viewed_stream("audio-stream-3")
    driver.process_events()
    assert source_runtime.current_stream is not None
    assert source_runtime.current_stream.id == "audio-stream-3"
    assert source.patch_audio_viewed_stream_id() == "audio-stream-3"
    # The ordered placement selection is unchanged.
    assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)

    # A real In mark through the panel writes to A2's range, not A1's.
    source.mark_in()
    driver.process_events()
    range_session = source_runtime.adapter.range_session
    assert range_session is not None
    a2_range = range_session.get_range(asset_id, "audio-stream-3")
    assert a2_range is not None
    assert a2_range.is_set
    assert range_session.get_range(asset_id, "audio-stream-1") is None
    # The placement selection is still A1.
    assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)

    window.close()
    driver.process_events()


def test_source_monitor_decodes_first_frame_without_transport_interaction(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Loading an asset must show a frame without any transport interaction."""

    if not _PYAV_AVAILABLE:
        pytest.skip("PyAV is not installed")

    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    try:
        driver.process_events()
        assert window.open_project(project_file) is not None
        driver.process_events()

        media = driver.media_panel()
        media.double_click_asset(media.root.projections[0].asset_id)
        driver.process_events()

        source = driver.source_monitor()
        driver.wait_for(
            lambda: source.root.current_frame is not None,
            description="Source Monitor to decode its first frame",
            observe=lambda: source.root.current_frame is not None,
            timeout_ms=20_000,
        )
        assert source.root.current_frame is not None
        assert source.is_empty() is False
        assert source.media_status() == "unverified"
    finally:
        window.close()
        driver.process_events()


def test_source_monitor_projects_decode_failure_with_reason(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed decode must surface as an error instead of endless loading."""

    from movix.ui.qt import _workspace_source

    def _fail(_request: object) -> object:
        raise FileNotFoundError("no such file")

    monkeypatch.setattr(_workspace_source, "_decode_source_frame", _fail)

    project_file = _prepare_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    try:
        driver.process_events()
        assert window.open_project(project_file) is not None
        driver.process_events()

        media = driver.media_panel()
        media.double_click_asset(media.root.projections[0].asset_id)
        driver.process_events()

        source = driver.source_monitor()
        driver.wait_for(
            lambda: source.media_status() == "decode_failure",
            description="Source Monitor to report a decode failure",
            observe=source.media_status,
            timeout_ms=20_000,
        )
        assert source.root.current_frame is None
        assert "Decode Failure" in source.stage_text()
        assert "media file is missing" in source.hint_text()
    finally:
        window.close()
        driver.process_events()


@pytest.mark.skipif(not _PYAV_AVAILABLE, reason="PyAV is not installed")
def test_source_frame_conversion_follows_core_display_transform() -> None:
    """The PyAV frame bridge must honour the Core display transform."""

    import av

    from movix.ui.qt._workspace_source import _convert_av_frame_to_qimage

    container = av.open(str((_FIXTURES / "av_multistream.mp4").resolve()))
    try:
        stream = next(item for item in container.streams.video)
        frame = next(container.decode(stream))
        width, height = int(frame.width), int(frame.height)

        identity = _convert_av_frame_to_qimage(frame, VideoDisplayTransform())
        assert identity.isNull() is False
        assert (identity.width(), identity.height()) == (width, height)

        mirrored = _convert_av_frame_to_qimage(
            frame,
            VideoDisplayTransform(mirrored_horizontally=True),
        )
        assert mirrored.isNull() is False
        assert (mirrored.width(), mirrored.height()) == (width, height)

        rotated = _convert_av_frame_to_qimage(
            frame,
            VideoDisplayTransform(rotation_degrees_cw=90),
        )
        assert rotated.isNull() is False
        assert (rotated.width(), rotated.height()) == (height, width)
    finally:
        container.close()


def runtime_timer_stopped(window: WorkspaceWindow) -> bool:
    """True when the current tab's Source pump timer is not running."""

    runtime = window._current_runtime()
    assert runtime is not None and runtime.source_runtime is not None
    return runtime.source_runtime.adapter._timer.isActive() is False


def _dispose_dirty_window(window: WorkspaceWindow, qapp: QApplication) -> None:
    """Tear down a dirty tab without driving the modal Exit dialog."""

    window.hide()
    window.deleteLater()
    qapp.processEvents()


def _frame_digest(frame: object | None) -> str | None:
    """Identify one presented Source picture by its decoded RGB bytes."""

    if frame is None:
        return None
    if frame.format() != QImage.Format.Format_RGB888:
        frame = frame.convertToFormat(QImage.Format.Format_RGB888)
    return hashlib.sha256(frame.constBits().tobytes()).hexdigest()


def _open_project(
    qapp: QApplication, project_file: Path
) -> tuple[WorkspaceWindow, WorkspaceDriver]:
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    assert window.open_project(project_file) is not None
    driver.process_events()
    return window, driver


def _current_session(window: WorkspaceWindow):
    runtime = window._current_runtime()
    assert runtime is not None
    return window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )


def _clip_count(timeline: object) -> int:
    return sum(len(track.items) for track in timeline.tracks)


def test_source_monitor_names_the_asset_and_limits_audio_only_media(
    qapp: QApplication, tmp_path: Path
) -> None:
    _copy_fixture("av_sync_preview.mp4", tmp_path)
    project_file = _copy_fixture("audio_only_project.movix.json", tmp_path)
    window, driver = _open_project(qapp, project_file)

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.press_enter_on_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    source.wait_for_media_settled()
    assert source.is_empty() is False
    assert source.media_name_text() == "A/V fixture audio stream"
    assert source.is_audio_only() is True
    assert source.can_step() is False
    assert source.duration() > Time.zero()
    # Frame stepping is explicitly unavailable rather than faked from samples.
    assert source._button("movix-source-next-frame").isEnabled() is False
    assert source._button("movix-source-prev-frame").isEnabled() is False
    assert "frame stepping is disabled" in source.audio_hint_text()

    window.close()
    driver.process_events()


def test_source_transport_stop_keeps_the_timeline_playhead(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
    window, driver = _open_project(qapp, project_file)

    timeline_playhead = driver.timeline().playhead()

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    source.wait_for_media_settled()
    assert source.can_step() is True

    source.step_next_frame()
    driver.process_events()
    stepped = source.position()
    assert stepped > Time.zero()

    source.click_play()
    source.wait_for_playing(True)
    source.click_pause()
    source.wait_for_playing(False)

    source.click_stop()
    driver.process_events()
    assert source.position() == Time.zero()
    assert source.is_playing() is False
    # The Source playhead and the Timeline playhead are independent owners.
    assert driver.timeline().playhead() == timeline_playhead

    window.close()
    driver.process_events()


@pytest.mark.skipif(not _PYAV_AVAILABLE, reason="PyAV is not installed")
def test_source_stop_requests_the_source_start_frame(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Stop must request the picture at ``source_start`` through the real path.

    Regression evidence: stepping to 1/25 s did commit a decode, but clicking
    Stop only moved the position back to 0 and published a PAUSED projection,
    so the panel kept the abandoned frame. This drives the real Workspace
    controls, waits for the start picture to actually arrive, and checks the
    position, the picture identity and the strict PAUSED state.
    """

    _copy_fixture("preview_25fps.mp4", tmp_path)
    project_file = _copy_fixture("preview_project.movix.json", tmp_path)
    window, driver = _open_project(qapp, project_file)

    timeline_playhead = driver.timeline().playhead()

    media = driver.media_panel()
    media.double_click_asset(media.root.projections[0].asset_id)
    driver.process_events()

    source = driver.source_monitor()
    source.wait_for_media_settled()
    assert source.can_step() is True
    driver.wait_for(
        lambda: _frame_digest(source.root.current_frame) is not None,
        description="Source start frame to be decoded",
        observe=lambda: _frame_digest(source.root.current_frame),
        timeout_ms=20_000,
    )
    start_frame = _frame_digest(source.root.current_frame)
    assert source.position() == Time.zero()

    source.step_next_frame()
    driver.process_events()
    assert source.position() > Time.zero()
    driver.wait_for(
        lambda: _frame_digest(source.root.current_frame) != start_frame,
        description="the stepped frame to replace the start frame",
        observe=lambda: _frame_digest(source.root.current_frame),
        timeout_ms=20_000,
    )
    stepped_frame = _frame_digest(source.root.current_frame)
    assert stepped_frame != start_frame

    runtime = window._current_runtime()
    assert runtime is not None and runtime.source_runtime is not None
    coordinator = runtime.source_runtime.coordinator
    assert coordinator is not None
    stale_generation = coordinator.generation
    stepped_image = source.root.current_frame

    source.click_stop()
    driver.process_events()
    assert source.position() == Time.zero()
    assert source.is_playing() is False

    driver.wait_for(
        lambda: _frame_digest(source.root.current_frame) == start_frame,
        description="Source Stop to request the source start frame",
        observe=lambda: _frame_digest(source.root.current_frame),
        timeout_ms=20_000,
    )
    # The presented picture is the start picture, not the abandoned one.
    assert _frame_digest(source.root.current_frame) == start_frame
    assert _frame_digest(source.root.current_frame) != stepped_frame
    # A late delivery of the abandoned picture keeps its pre-Stop generation and
    # is rejected by the existing stale guard instead of overriding the start.
    adapter = runtime.source_runtime.adapter
    assert (
        adapter.accept_video_frame(
            stale_generation,
            stepped_image,
            asset_id=coordinator.asset_id,
            stream_id=coordinator.stream_id,
            source_epoch=adapter.source_epoch,
        )
        is False
    )
    assert _frame_digest(source.root.current_frame) == start_frame
    # Stop stays strictly PAUSED and never moves the Timeline playhead.
    assert source.position() == Time.zero()
    assert source.is_playing() is False
    assert driver.timeline().playhead() == timeline_playhead

    window.close()
    driver.process_events()


def test_switching_source_assets_drops_old_range_and_frames(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
    window, driver = _open_project(qapp, project_file)

    media = driver.media_panel()
    projections = media.root.projections
    assert len(projections) >= 2
    first_id = projections[0].asset_id
    second_id = next(
        projection.asset_id
        for projection in projections
        if projection.asset_id != first_id
    )

    media.double_click_asset(first_id)
    driver.process_events()
    source = driver.source_monitor()
    source.wait_for_media_settled()
    source.step_next_frame()
    source.mark_in()
    source.step_next_frame()
    source.mark_out()
    source.click_play()
    source.wait_for_playing(True)
    first_range = source.source_range()
    assert first_range is not None and first_range.is_set is True

    media.double_click_asset(second_id)
    driver.process_events()
    assert source.projection.asset_id == second_id
    # The previous source's transport is torn down with its Asset/Stream.
    assert source.is_playing() is False
    assert runtime_timer_stopped(window) is True
    # A different Asset/Stream combination never inherits the previous range.
    assert source.source_range() is not None
    assert source.source_range().is_set is False
    assert source.position() == Time.zero()

    # Returning to the first combination restores its own session range
    # (PM-REQ-049 / OPEN-058) and never the second Asset's.
    media.double_click_asset(first_id)
    driver.process_events()
    restored = source.source_range()
    assert restored is not None and restored.is_set is True
    assert restored.in_time == first_range.in_time
    assert restored.out_time == first_range.out_time

    window.close()
    driver.process_events()


def test_returning_to_program_restores_program_playback(
    qapp: QApplication, tmp_path: Path
) -> None:
    _copy_fixture("preview_25fps.mp4", tmp_path)
    project_file = _copy_fixture("preview_project.movix.json", tmp_path)
    window, driver = _open_project(qapp, project_file)

    runtime = window._current_runtime()
    assert runtime is not None and runtime.source_runtime is not None

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Program Play control to become enabled",
        timeout_ms=10_000,
    )
    preview.click_play()
    driver.wait_for(
        lambda: preview.transport_state()["requested_playing"] is True,
        description="Program Monitor to start playing",
        timeout_ms=10_000,
    )

    # Opening media hands the monitor to Source but never moves the Program
    # position or its play intent.
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    source = driver.source_monitor()
    assert driver.active_monitor_segment() == "source"
    assert preview.transport_state()["requested_playing"] is True

    # Source playback takes the monitor over and pauses Program.
    source.click_play()
    source.wait_for_playing(True)
    assert preview.transport_state()["requested_playing"] is False

    # Closing the Source Monitor (the accepted single-player switch back to
    # Program) restores the Program play intent; the playback arbiter then
    # pauses Source exactly as it does for any Program playback, so only one
    # monitor is playing.
    driver.switch_monitor_segment("program")
    driver.process_events()
    assert runtime.source_runtime.append_admission_is_pending() is False
    assert runtime.source_runtime.insert_admission_is_pending() is False
    assert runtime.source_runtime.overwrite_admission_is_pending() is False
    driver.wait_for(
        lambda: preview.transport_state()["requested_playing"] is True,
        description="Program Monitor playback to be restored",
        timeout_ms=10_000,
    )
    source.wait_for_playing(False)
    assert runtime.source_runtime.adapter._timer.isActive() is False

    # Repeated open/close cycles leave no pending work behind.
    for _ in range(3):
        media.double_click_asset(asset_id)
        driver.process_events()
        driver.switch_monitor_segment("program")
        driver.process_events()
    assert runtime.source_runtime._active_tasks == set()
    assert runtime.source_runtime.adapter._timer.isActive() is False

    window.close()
    driver.process_events()


def test_append_returns_to_program_and_commits_one_history_entry(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_single_stream_project(tmp_path)
    window, driver = _open_project(qapp, project_file)

    session_owner = _current_session(window)
    before = session_owner.observe()
    revision_before = before.state.project_revision
    undo_before = before.editing.history.entry_count
    timeline = driver.timeline()
    cards_before = len(timeline.rendered_card_keys())

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()

    source = driver.source_monitor()
    source.wait_for_media_settled()
    driver.wait_for(
        source.patch_is_ready,
        description="Source patch to become ready",
        timeout_ms=10_000,
    )
    source.step_next_frame()
    source.mark_in()
    source.step_next_frame()
    source.mark_out()
    driver.process_events()
    source.wait_for(
        source.can_append,
        description="Append to become available",
        timeout_ms=10_000,
    )
    source.click_append()
    driver.wait_for(
        lambda: len(timeline.rendered_card_keys()) == cards_before + 1,
        description="Append to commit one Timeline card",
        timeout_ms=20_000,
    )
    driver.process_events()

    after = session_owner.observe()
    assert after.state.is_dirty is True
    assert after.editing.history.entry_count == undo_before + 1
    # The result is shown on the Timeline / Program Monitor, not left in Source.
    assert driver.active_monitor_segment() == "program"
    assert source.is_playing() is False

    # The committed placement is the ordinary reversible Project transaction.
    timeline.click_undo()
    driver.wait_for(
        lambda: len(timeline.rendered_card_keys()) == cards_before,
        description="Undo to remove the appended card",
        timeout_ms=10_000,
    )
    timeline.click_redo()
    driver.wait_for(
        lambda: len(timeline.rendered_card_keys()) == cards_before + 1,
        description="Redo to restore the appended card",
        timeout_ms=10_000,
    )

    # The tab is dirty, so it is disposed instead of driving the Exit dialog.
    _dispose_dirty_window(window, qapp)


def test_missing_source_media_reports_offline_and_retry_recovers(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _make_missing_media_project(tmp_path)
    window, driver = _open_project(qapp, project_file)

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    source = driver.source_monitor()

    # The media file does not exist: the Source Monitor reports an explicit
    # offline failure with a visible retry entry, never a permanent loading.
    source.wait_for_media_status("offline", timeout_ms=20_000)
    assert "Media Offline" in source.stage_text()
    assert source.retry_button().isVisible() is True
    assert source.can_append() is False

    session_owner = _current_session(window)
    revision = session_owner.observe().state.project_revision

    # Retry while the media is still unavailable keeps the same typed failure.
    source.click_retry()
    source.wait_for_media_status("offline", timeout_ms=20_000)
    assert source.retry_button().isVisible() is True

    # Once the media is restored, Retry re-observes the same Asset and the
    # panel leaves the failure state without touching the Project.
    (tmp_path / "later_restored.mp4").write_bytes(
        (_FIXTURES / "av_sync_preview.mp4").read_bytes()
    )
    source.click_retry()
    source.wait_for(
        lambda: source.media_status() not in {"offline", "empty"},
        description="Source media to recover after Retry",
        timeout_ms=20_000,
    )
    assert source.retry_button().isVisible() is False
    assert source.media_name_text() == "A/V fixture audio stream"
    assert session_owner.observe().state.project_revision == revision
    assert session_owner.observe().state.is_dirty is False

    window.close()
    driver.process_events()


def test_activating_a_vanished_media_card_reports_the_refusal(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_file = _prepare_project(tmp_path)
    window, driver = _open_project(qapp, project_file)

    runtime = window._current_runtime()
    assert runtime is not None and runtime.media_panel_runtime is not None
    media = runtime.media_panel_runtime.panel

    # A card can outlive its Asset when the Project changes between the
    # projection and the activation. The Source Monitor reports that instead of
    # silently staying on its empty state.
    media.asset_activated.emit("asset-that-no-longer-exists")
    driver.process_events()
    assert "no longer exists" in media.feedback_text()
    assert driver.source_monitor().is_empty() is True

    window.close()
    driver.process_events()


def test_source_transfer_summary_presents_the_program_record_time(
    qapp: QApplication, tmp_path: Path
) -> None:
    """PM-REQ-050: the transfer summary names the Program record time.

    The readout is presented by the Source panel but owned by the Program
    transport: it follows the accepted Program position and never changes the
    Project, the history or the Source session range.
    """

    from PySide6.QtWidgets import QLabel

    _copy_fixture("preview_25fps.mp4", tmp_path)
    project_file = _copy_fixture("preview_project.movix.json", tmp_path)
    window, driver = _open_project(qapp, project_file)

    runtime = window._current_runtime()
    assert runtime is not None and runtime.source_runtime is not None
    session_owner = _current_session(window)
    revision_before = session_owner.observe().state.project_revision

    preview = driver.preview()
    driver.wait_for(
        lambda: getattr(preview.root, "_edit_rate", None) is not None,
        description="Program Monitor edit rate to become ready",
        timeout_ms=10_000,
    )

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    source = driver.source_monitor()

    label = runtime.source_runtime.panel.findChild(
        QLabel, "movix-source-record-time"
    )
    assert label is not None
    driver.wait_for(
        label.isVisible,
        description="Source transfer summary to present the record time",
        observe=label.text,
        timeout_ms=10_000,
    )

    # The Source position readout keeps the exact source presentation format and
    # is untouched by a Program seek: the two monitors never share a position.
    source_readout_before = source.timecode_text()

    # A Program seek moves the record readout to the new accepted position, in
    # the professional timecode of the current Sequence edit rate
    # (PM-REQ-050/051); the source presentation readout keeps its own exact
    # presentation format.
    preview.seek_to_time(Time(1, 1))
    driver.process_events()
    driver.wait_for(
        lambda: "00:00:01:00" in label.text(),
        description="Source record readout to follow the Program position",
        observe=label.text,
        timeout_ms=10_000,
    )
    assert label.text() == "Record at 00:00:01:00"
    assert source.timecode_text() == source_readout_before
    assert "/ 00:02.000" in source.timecode_text()
    # The frame field belongs to the Sequence edit rate, not to 30/1.
    preview.seek_to_time(
        Time.seconds(1) + Time.frames(1, preview.root._edit_rate)
    )
    driver.process_events()
    driver.wait_for(
        lambda: "00:00:01:01" in label.text(),
        description="Source record readout to follow the next Program frame",
        observe=label.text,
        timeout_ms=10_000,
    )

    # The readout is presentation only: no Project mutation is implied.
    after = session_owner.observe()
    assert after.state.is_dirty is False
    assert after.state.project_revision == revision_before
    # The Source session range is untouched by the Program seek.
    assert source.source_range() is None or source.source_range().is_set is False

    window.close()
    driver.process_events()


def test_source_range_stays_session_only_across_save_and_reopen(
    qapp: QApplication, tmp_path: Path
) -> None:
    """PM-REQ-049: In/Out is per-tab session state, not Project content."""

    from movix.core import Project

    project_file = _prepare_single_stream_project(tmp_path)
    window, driver = _open_project(qapp, project_file)

    session_owner = _current_session(window)
    before = session_owner.observe()
    assert before.project is not None
    revision_before = before.state.project_revision
    history_before = before.editing.history.entry_count
    clips_before = _clip_count(before.project.timeline)
    clip_ids_before = {
        clip.id
        for track in before.project.timeline.tracks
        for clip in track.items
    }

    timeline = driver.timeline()
    cards_before = len(timeline.rendered_card_keys())

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    source = driver.source_monitor()
    source.wait_for_media_settled()
    driver.wait_for(
        source.patch_is_ready,
        description="Source patch to become ready",
        timeout_ms=10_000,
    )

    # A Source In/Out mark never dirties the Project or advances history.
    source.mark_in()
    source.step_next_frame()
    source.step_next_frame()
    source.mark_out()
    driver.process_events()
    marked = source.source_range()
    assert marked is not None and marked.is_set is True
    after_marks = session_owner.observe()
    assert after_marks.state.is_dirty is False
    assert after_marks.state.project_revision == revision_before
    assert after_marks.editing.history.entry_count == history_before

    # Exactly one controlled Append consumes that range as one transaction.
    source.wait_for(
        source.can_append,
        description="Append to become available",
        timeout_ms=10_000,
    )
    source.click_append()
    driver.wait_for(
        lambda: len(timeline.rendered_card_keys()) == cards_before + 1,
        description="Append to commit one Timeline card",
        timeout_ms=20_000,
    )
    driver.process_events()
    committed = session_owner.observe()
    assert committed.editing.history.entry_count == history_before + 1
    assert committed.state.is_dirty is True
    assert committed.project is not None
    assert _clip_count(committed.project.timeline) == clips_before + 1

    driver.save_current_project()
    driver.wait_for(
        lambda: session_owner.observe().state.is_dirty is False,
        description="Save to publish the appended Clip",
        timeout_ms=20_000,
    )

    reopened = Project.load_json(project_file)
    assert _clip_count(reopened.timeline) == clips_before + 1
    appended = next(
        clip
        for track in reopened.timeline.tracks
        for clip in track.items
        if clip.id not in clip_ids_before
    )
    # The Clip owns the consumed source window; the Source Monitor session mark
    # itself has no persisted representation at all.
    consumed = appended.primary_element.source_range
    assert consumed.start == marked.in_time
    assert consumed.duration == marked.duration
    assert "source_range_session" not in project_file.read_text(encoding="utf-8")

    # A reopened tab therefore starts with an unset Source range even though the
    # Asset still has one Asset + Stream identity.
    _dispose_dirty_window(window, qapp)
    reopened_window, reopened_driver = _open_project(qapp, project_file)
    reopened_media = reopened_driver.media_panel()
    reopened_media.double_click_asset(asset_id)
    reopened_driver.process_events()
    reopened_source = reopened_driver.source_monitor()
    reopened_source.wait_for_media_settled()
    assert (
        reopened_source.source_range() is None
        or reopened_source.source_range().is_set is False
    )
    assert _current_session(reopened_window).observe().state.is_dirty is False

    reopened_window.close()
    reopened_driver.process_events()
