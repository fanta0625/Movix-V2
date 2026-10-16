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
import importlib.util
from pathlib import Path
import shutil

import pytest
from PySide6.QtCore import Qt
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

    # In wide mode, both Source Monitor and Program Monitor are visible side-by-side
    assert driver.active_monitor_segment() == "both"
    assert driver.source_monitor().root.isVisible()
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
