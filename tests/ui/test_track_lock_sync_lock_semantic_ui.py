"""Semantic UI driver tests for persistent Track Lock / Sync Lock controls."""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    target_project_to_v04_bytes,
)


def _make_lock_project_file(path: Path) -> Path:
    project = Project.create(
        name="Track Lock UI Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        name="Video Clip",
        clip_id="clip-v1",
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def _make_linked_lock_project_file(path: Path) -> Path:
    project = Project.create(
        name="Linked Lock UI Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
        video_name="Linked Video",
        audio_name="Linked Audio",
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _track(session: object, track_id: str) -> object:
    return session.observe().project.timeline.get_track(track_id)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_track_lock_toggle_persists_with_undo_redo_and_accessible_state(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_lock_project_file(tmp_path / "track_lock.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="initial 2 tracks rendered",
            observe=timeline.track_count,
        )
        initial_revision = session.observe().state.project_revision
        assert _track(session, "track-v1").locked is False
        assert _track(session, "track-v1").sync_locked is True
        assert timeline.track_lock_active(0) is False
        assert timeline.track_sync_lock_active(0) is True
        assert timeline.track_lock_accessible_name(0) == "Lock track"
        assert timeline.track_sync_lock_accessible_name(0) == (
            "Disable track sync lock"
        )

        # 1. Explicit lock toggle is one persistent Project transaction.
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-v1").locked is True,
            description="track V1 to become locked",
            observe=lambda: _track(session, "track-v1").locked,
        )
        assert session.observe().state.is_dirty is True
        assert session.observe().state.project_revision == initial_revision + 1
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().editing.history.cursor == 1
        assert timeline.track_lock_active(0) is True
        assert timeline.track_lock_accessible_name(0) == "Unlock track"
        assert "locked" in window.statusBar().currentMessage().lower()

        # 2. Undo/Redo restore the exact persisted state.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _track(session, "track-v1").locked is False,
            description="track V1 to become unlocked after undo",
            observe=lambda: _track(session, "track-v1").locked,
        )
        assert session.observe().state.is_dirty is False
        assert timeline.track_lock_active(0) is False
        assert timeline.track_lock_accessible_name(0) == "Lock track"

        timeline.click_redo()
        workspace.wait_for(
            lambda: _track(session, "track-v1").locked is True,
            description="track V1 to become locked after redo",
            observe=lambda: _track(session, "track-v1").locked,
        )
        assert session.observe().state.is_dirty is True

        # 3. Sync Lock is an independent persistent toggle with no fake
        #    Insert/ripple behaviour.
        cursor_before = session.observe().editing.history.cursor
        timeline.toggle_track_sync_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-a1").sync_locked is False,
            description="track A1 sync lock to become disabled",
            observe=lambda: _track(session, "track-a1").sync_locked,
        )
        assert _track(session, "track-v1").locked is True
        assert session.observe().editing.history.cursor == cursor_before + 1
        assert timeline.track_sync_lock_active(1) is False
        assert timeline.track_sync_lock_accessible_name(1) == (
            "Enable track sync lock"
        )
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).items == ()

        timeline.click_undo()
        workspace.wait_for(
            lambda: _track(session, "track-a1").sync_locked is True,
            description="track A1 sync lock to become enabled after undo",
            observe=lambda: _track(session, "track-a1").sync_locked,
        )
    finally:
        _dispose(window, qt_application)
def test_semantic_track_lock_blocks_clip_delete_and_locked_track_removal(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_lock_project_file(tmp_path / "track_lock_block.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="initial 2 tracks rendered",
            observe=timeline.track_count,
        )
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-v1").locked is True,
            description="track V1 to become locked",
            observe=lambda: _track(session, "track-v1").locked,
        )
        entry_count = session.observe().editing.history.entry_count

        # A locked track rejects an existing persistent clip edit atomically.
        timeline.select_clip("clip-v1")
        timeline.press_delete_key()
        qt_application.processEvents()
        assert _track(session, "track-v1").items[0].id == "clip-v1"
        assert session.observe().editing.history.entry_count == entry_count
        assert "locked" in window.statusBar().currentMessage().lower()

        # A locked empty track cannot be removed either.
        timeline.toggle_track_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-a1").locked is True,
            description="track A1 to become locked",
            observe=lambda: _track(session, "track-a1").locked,
        )
        entry_count = session.observe().editing.history.entry_count
        timeline.delete_track(1)
        qt_application.processEvents()
        assert timeline.track_count() == 2
        assert session.observe().editing.history.entry_count == entry_count
        assert "locked" in window.statusBar().currentMessage().lower()

        # Unlocking restores the normal persistent editing entry points.
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-v1").locked is False,
            description="track V1 to become unlocked",
            observe=lambda: _track(session, "track-v1").locked,
        )
        timeline.select_clip("clip-v1")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: _track(session, "track-v1").items == (),
            description="clip to be deleted from the unlocked track",
            observe=lambda: _track(session, "track-v1").items,
        )
        assert session.observe().editing.history.entry_count == entry_count + 2
    finally:
        _dispose(window, qt_application)
def test_semantic_track_lock_state_is_isolated_between_tabs(
    qt_application: object,
    tmp_path: Path,
) -> None:
    import shutil

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_a = _make_lock_project_file(tmp_path / "tab_a.movix")
    project_b = tmp_path / "tab_b.movix"
    shutil.copy2(project_a, project_b)

    window = WorkspaceWindow()
    try:
        assert window.open_project(project_a) is not None
        assert window.open_project(project_b) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="2 tracks rendered in the active tab",
            observe=timeline.track_count,
        )
        session_b = _current_session(window)

        workspace.select_tab(0)
        qt_application.processEvents()
        session_a = _current_session(window)
        assert (
            session_a.observe().state.session_id
            != session_b.observe().state.session_id
        )
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.track_count() == 2,
            description="2 tracks rendered in tab A",
            observe=timeline_a.track_count,
        )

        timeline_a.toggle_track_lock(0)
        workspace.wait_for(
            lambda: _track(session_a, "track-v1").locked is True,
            description="tab A track to become locked",
            observe=lambda: _track(session_a, "track-v1").locked,
        )

        workspace.select_tab(1)
        qt_application.processEvents()
        assert _track(session_b, "track-v1").locked is False
        assert session_b.observe().editing.history.entry_count == 0
        assert session_b.observe().state.is_dirty is False
        timeline_b = workspace.timeline()
        assert timeline_b.track_lock_active(0) is False
    finally:
        _dispose(window, qt_application)


def test_semantic_linked_audio_companion_lock_controls_and_tooltips(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_linked_lock_project_file(
        tmp_path / "linked_lock.movix"
    )
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # In a linked A/V project with only linked clips, the Audio track lane
        # is hidden (TE-REQ-026B), so exactly 1 visible track lane (V1) is rendered.
        workspace.wait_for(
            lambda: timeline.track_count() == 1,
            description="exactly 1 composite track lane rendered in timeline",
            observe=timeline.track_count,
        )

        # Check tooltips and states for both Video and companion Audio controls.
        assert "Insert/ripple" in timeline.track_sync_lock_tooltip(0)
        assert "Unlocked" in timeline.track_lock_tooltip(0)
        assert timeline.track_lock_active(0) is False
        assert timeline.track_sync_lock_active(0) is True

        # Companion Audio track (A1) controls exist directly on the composite header.
        assert timeline.track_audio_lock_active(0) is False
        assert timeline.track_audio_sync_lock_active(0) is True
        assert "Insert/ripple" in timeline.track_audio_sync_lock_tooltip(0)
        assert "Unlocked" in timeline.track_audio_lock_tooltip(0)

        # 1. Toggle Audio Lock on the composite header locks A1 in the session.
        timeline.toggle_track_audio_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-a1").locked is True,
            description="companion audio track A1 to become locked",
            observe=lambda: _track(session, "track-a1").locked,
        )
        assert _track(session, "track-v1").locked is False
        assert timeline.track_audio_lock_active(0) is True
        assert timeline.track_lock_active(0) is False
        assert "Locked" in timeline.track_audio_lock_tooltip(0)
        assert "Unlocked" in timeline.track_lock_tooltip(0)

        # 2. Deleting the linked clip while Audio companion is locked is rejected!
        initial_entries = session.observe().editing.history.entry_count
        timeline.select_clip("clip-v1")
        timeline.press_delete_key()
        qt_application.processEvents()

        # Rejected atomically because companion A1 is locked!
        assert session.observe().editing.history.entry_count == initial_entries
        assert len(_track(session, "track-v1").items) == 1
        assert "locked" in window.statusBar().currentMessage().lower()

        # 3. User unlocks Audio companion via the header button.
        timeline.toggle_track_audio_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-a1").locked is False,
            description="companion audio track A1 to become unlocked",
            observe=lambda: _track(session, "track-a1").locked,
        )
        assert timeline.track_audio_lock_active(0) is False

        # 4. Test companion Audio Sync Lock toggle while linked.
        timeline.toggle_track_audio_sync_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-a1").sync_locked is False,
            description="companion audio track A1 sync lock to become disabled",
            observe=lambda: _track(session, "track-a1").sync_locked,
        )
        assert timeline.track_audio_sync_lock_active(0) is False
        assert "Disabled" in timeline.track_audio_sync_lock_tooltip(0)

        # Undo restores A1 sync lock.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _track(session, "track-a1").sync_locked is True,
            description="companion audio track A1 sync lock restored after undo",
            observe=lambda: _track(session, "track-a1").sync_locked,
        )
        assert timeline.track_audio_sync_lock_active(0) is True

        # 5. Now delete succeeds for both linked members atomically!
        timeline.select_clip("clip-v1")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: len(_track(session, "track-v1").items) == 0,
            description="clip-v1 to be deleted after audio companion unlocked",
            observe=lambda: len(_track(session, "track-v1").items),
        )
        assert len(_track(session, "track-a1").items) == 0
        assert session.observe().editing.history.entry_count == 3
        assert session.observe().editing.history.cursor == 3

        # Selection consistency: Router interaction and render projection both agree
        tab = window._track_header_tab(window._current_runtime())
        target = window._target_for_tab(tab)
        tab_proj = window._command_router._projection.tab_projection(target)
        assert tab_proj.interaction.selection.selected_clip_ids == ()
        assert tab_proj.interaction.selection.primary_clip_id is None
        assert window._current_runtime().timeline.selected_clip_id is None
    finally:
        _dispose(window, qt_application)


def _make_topology_one_project_file(path: Path) -> Path:
    """Topology 1: One Video Track with clips on multiple hidden Audio Tracks."""
    project = Project.create(
        name="Topology 1 Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
        video_name="Video 1",
        audio_name="Audio 1",
    )
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a2",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(3),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
        video_name="Video 2",
        audio_name="Audio 2",
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def _make_topology_two_project_file(path: Path) -> Path:
    """Topology 2: One hidden Audio Track paired with multiple Video Tracks."""
    project = Project.create(
        name="Topology 2 Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1-1",
        link_id="link-1",
        video_name="Video 1",
        audio_name="Audio 1",
    )
    editor.insert_linked_av_clips(
        video_track_id="track-v2",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(3),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v2",
        audio_clip_id="clip-a1-2",
        link_id="link-2",
        video_name="Video 2",
        audio_name="Audio 2",
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def test_semantic_topology_one_multi_companion_audio_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_topology_one_project_file(
        tmp_path / "top_one.movix"
    )
    window = WorkspaceWindow()
    try:
        assert window.open_project(project_file) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # In Topology 1: Both A1 and A2 are hidden companion tracks, so exactly 1 lane (V1).
        workspace.wait_for(
            lambda: timeline.track_count() == 1,
            description="exactly 1 visible video track lane in timeline",
            observe=timeline.track_count,
        )

        # Both companion audio tracks exist on V1's header controls!
        assert timeline.track_audio_lock_active(0, companion_index=0) is False  # A1
        assert timeline.track_audio_lock_active(0, companion_index=1) is False  # A2

        # 1. Lock companion A2 via companion_index=1
        timeline.toggle_track_audio_lock(0, companion_index=1)
        workspace.wait_for(
            lambda: _track(session, "track-a2").locked is True,
            description="A2 companion audio track to become locked",
            observe=lambda: _track(session, "track-a2").locked,
        )
        assert _track(session, "track-v1").locked is False
        assert _track(session, "track-a1").locked is False
        assert timeline.track_audio_lock_active(0, companion_index=1) is True
        assert timeline.track_audio_lock_active(0, companion_index=0) is False

        # 2. Deleting clip-v2 (linked to A2) is rejected by track lock!
        entries = session.observe().editing.history.entry_count
        timeline.select_clip("clip-v2")
        timeline.press_delete_key()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == entries
        assert len(_track(session, "track-v1").items) == 2
        assert "locked" in window.statusBar().currentMessage().lower()

        # Selection remains consistent with clip-v2
        tab = window._track_header_tab(window._current_runtime())
        target = window._target_for_tab(tab)
        tab_proj = window._command_router._projection.tab_projection(target)
        assert tab_proj.interaction.selection.selected_clip_ids == ("clip-v2",)
        assert window._current_runtime().timeline.selected_clip_id == "clip-v2"

        # 3. Deleting clip-v1 (linked to A1, which is unlocked) succeeds!
        timeline.select_clip("clip-v1")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-v1" not in [i.id for i in _track(session, "track-v1").items],
            description="clip-v1 to be deleted while A1 is unlocked",
            observe=lambda: [i.id for i in _track(session, "track-v1").items],
        )
        assert "clip-a1" not in [i.id for i in _track(session, "track-a1").items]
        assert "clip-v2" in [i.id for i in _track(session, "track-v1").items]

        # 4. Once A1's clip is deleted, A2 is the sole remaining companion audio track (index 0). Unlock A2:
        timeline.toggle_track_audio_lock(0, companion_index=0)
        workspace.wait_for(
            lambda: _track(session, "track-a2").locked is False,
            description="A2 companion audio track to become unlocked",
            observe=lambda: _track(session, "track-a2").locked,
        )
        # Now clip-v2 delete succeeds!
        timeline.select_clip("clip-v2")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: len(_track(session, "track-v1").items) == 0,
            description="clip-v2 to be deleted after A2 unlocked",
            observe=lambda: len(_track(session, "track-v1").items),
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_topology_two_one_hidden_audio_track_across_multiple_video_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_topology_two_project_file(
        tmp_path / "top_two.movix"
    )
    window = WorkspaceWindow()
    try:
        assert window.open_project(project_file) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # In Topology 2: V1 and V2 are visible lanes (count = 2). A1 is hidden.
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="2 visible video tracks rendered",
            observe=timeline.track_count,
        )

        # A1 is hosted by V1 (track 0), and NOT duplicated on V2 (track 1).
        assert timeline.track_audio_lock_active(0) is False

        # 1. Lock A1 via V1's companion audio control
        timeline.toggle_track_audio_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-a1").locked is True,
            description="A1 companion track to become locked",
            observe=lambda: _track(session, "track-a1").locked,
        )
        assert _track(session, "track-v1").locked is False
        assert _track(session, "track-v2").locked is False
        assert timeline.track_audio_lock_active(0) is True

        # 2. Attempting to delete clip-v2 on V2 (linked to A1) is rejected by track lock!
        entries = session.observe().editing.history.entry_count
        timeline.select_clip("clip-v2")
        timeline.press_delete_key()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == entries
        assert len(_track(session, "track-v2").items) == 1
        assert "locked" in window.statusBar().currentMessage().lower()

        # 3. Unlock A1 on V1
        timeline.toggle_track_audio_lock(0)
        workspace.wait_for(
            lambda: _track(session, "track-a1").locked is False,
            description="A1 companion track to become unlocked",
            observe=lambda: _track(session, "track-a1").locked,
        )
        assert timeline.track_audio_lock_active(0) is False

        # 4. Now deleting clip-v2 on V2 succeeds!
        timeline.select_clip("clip-v2")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: len(_track(session, "track-v2").items) == 0,
            description="clip-v2 to be deleted after A1 unlocked",
            observe=lambda: len(_track(session, "track-v2").items),
        )
        assert "clip-a1-2" not in [i.id for i in _track(session, "track-a1").items]
    finally:
        _dispose(window, qt_application)


def _make_three_companion_project_file(path: Path) -> Path:
    """Topology with 1 Video Track and 3 hidden Audio Tracks."""
    project = Project.create(
        name="Three Companions Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    editor.add_track(name="A3", kind=TrackKind.AUDIO, track_id="track-a3")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
        video_name="Video 1",
        audio_name="Audio 1",
    )
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a2",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(3),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
        video_name="Video 2",
        audio_name="Audio 2",
    )
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a3",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(6),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v3",
        audio_clip_id="clip-a3",
        link_id="link-3",
        video_name="Video 3",
        audio_name="Audio 3",
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def _make_two_companions_with_next_video_track_project_file(path: Path) -> Path:
    """Topology with V1 having 2 companion audio tracks, followed by visible track V2."""
    project = Project.create(
        name="Companions With Next Track Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
        video_name="Video 1",
        audio_name="Audio 1",
    )
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a2",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(3),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
        video_name="Video 2",
        audio_name="Audio 2",
    )
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        name="Video on V2",
        clip_id="clip-v2-independent",
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def test_semantic_three_companion_audio_tracks_reachability_and_summary_badge(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_three_companion_project_file(
        tmp_path / "three_companions.movix"
    )
    window = WorkspaceWindow()
    try:
        assert window.open_project(project_file) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # In this topology: V1 has 3 hidden companion audio tracks (A1, A2, A3). Exactly 1 lane.
        workspace.wait_for(
            lambda: timeline.track_count() == 1,
            description="exactly 1 visible video track lane in timeline",
            observe=timeline.track_count,
        )

        # Summary badge on the header indicates 2 additional companion tracks ("+2")
        badge_text = timeline.track_audio_summary_badge_text(0)
        assert badge_text == "+2"

        # All 3 companion audio tracks are initially unlocked
        assert timeline.track_audio_lock_active(0, companion_index=0) is False  # A1
        assert timeline.track_audio_lock_active(0, companion_index=1) is False  # A2
        assert timeline.track_audio_lock_active(0, companion_index=2) is False  # A3

        # 1. Lock companion A3 via companion_index=2 (accessible via scrollable menu)
        timeline.toggle_track_audio_lock(0, companion_index=2)
        workspace.wait_for(
            lambda: _track(session, "track-a3").locked is True,
            description="companion audio track A3 to become locked",
            observe=lambda: _track(session, "track-a3").locked,
        )
        assert _track(session, "track-v1").locked is False
        assert _track(session, "track-a1").locked is False
        assert _track(session, "track-a2").locked is False
        assert timeline.track_audio_lock_active(0, companion_index=2) is True

        # 2. Deleting clip-v3 (linked to locked A3) is rejected by track lock!
        entries = session.observe().editing.history.entry_count
        timeline.select_clip("clip-v3")
        timeline.press_delete_key()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == entries
        assert len(_track(session, "track-v1").items) == 3
        assert "locked" in window.statusBar().currentMessage().lower()

        # 3. Deleting clip-v1 (linked to unlocked A1) succeeds!
        timeline.select_clip("clip-v1")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-v1" not in [i.id for i in _track(session, "track-v1").items],
            description="clip-v1 to be deleted while A1 is unlocked",
            observe=lambda: [i.id for i in _track(session, "track-v1").items],
        )

        # 4. Unlock A3 via audio_track_id="A3"
        timeline.toggle_track_audio_lock(0, audio_track_id="A3")
        workspace.wait_for(
            lambda: _track(session, "track-a3").locked is False,
            description="companion audio track A3 to become unlocked",
            observe=lambda: _track(session, "track-a3").locked,
        )
        assert timeline.track_audio_lock_active(0, audio_track_id="A3") is False

        # Now clip-v3 delete succeeds!
        timeline.select_clip("clip-v3")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-v3" not in [i.id for i in _track(session, "track-v1").items],
            description="clip-v3 to be deleted after A3 unlocked",
            observe=lambda: [i.id for i in _track(session, "track-v1").items],
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_two_companion_tracks_followed_by_visible_video_track_no_overlap(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_two_companions_with_next_video_track_project_file(
        tmp_path / "companions_next_track.movix"
    )
    window = WorkspaceWindow()
    try:
        assert window.open_project(project_file) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # V1 (hosts A1 and A2) and V2 are both visible lanes (count = 2)
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="2 visible video tracks rendered",
            observe=timeline.track_count,
        )

        v1_header = timeline._track_header(0)
        v2_header = timeline._track_header(1)

        # Check track header layout boundaries
        assert v1_header.property("y") == 0
        assert v1_header.property("height") == 64
        # V2 starts at y >= 64 + track_gap (68)
        assert v2_header.property("y") >= 68
        assert v2_header.property("height") == 64

        # Crucial invariant: Check that ALL child items of V1 header are strictly
        # bounded within its 64px height and NEVER extend past 64px into V2's space!
        def _collect(item):
            res = [item]
            for c in item.childItems():
                res.extend(_collect(c))
            return res

        for item in _collect(v1_header):
            item_bottom = item.y() + item.height()
            assert item_bottom <= 64, (
                f"V1 child {item.objectName()!r} bottom {item_bottom} overflows "
                f"track height 64 into V2 space!"
            )

        # Summary badge on V1 shows "+1" for extra companion A2
        assert timeline.track_audio_summary_badge_text(0) == "+1"
        # V2 has NO companion audio tracks, so no summary badge
        assert timeline.track_audio_summary_badge_text(1) is None

        # V2 has independent controls
        assert timeline.track_lock_active(1) is False
        timeline.toggle_track_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-v2").locked is True,
            description="V2 to become locked independently",
            observe=lambda: _track(session, "track-v2").locked,
        )
        assert _track(session, "track-v1").locked is False
        assert timeline.track_lock_active(1) is True
        assert timeline.track_lock_active(0) is False

        timeline.toggle_track_lock(1)
        workspace.wait_for(
            lambda: _track(session, "track-v2").locked is False,
            description="V2 to become unlocked",
            observe=lambda: _track(session, "track-v2").locked,
        )
    finally:
        _dispose(window, qt_application)


def test_prune_deleted_selection_failure_does_not_mutate_qt_selection(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typing import Any
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_lock_project_file(
        tmp_path / "prune_failure.movix"
    )
    window = WorkspaceWindow()
    try:
        assert window.open_project(project_file) is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        runtime = window._current_runtime()
        assert runtime is not None
        tab = window._track_header_tab(runtime)
        assert tab is not None
        # Select clip-v1
        timeline.select_clip("clip-v1")
        assert runtime.timeline.selected_clip_id == "clip-v1"

        target = window._target_for_tab(tab)
        assert target is not None
        initial_proj = window._command_router._projection.tab_projection(
            target
        )
        assert initial_proj is not None
        assert initial_proj.interaction.selection is not None
        assert initial_proj.interaction.selection.selected_clip_ids == (
            "clip-v1",
        )
        assert initial_proj.interaction.selection.primary_clip_id == "clip-v1"

        # Mock update_interaction to fail when pruning selection
        called_updates: list[dict[str, Any]] = []
        original_update = window._command_router.update_interaction

        def failing_update_interaction(**kwargs: Any) -> Any:
            if "selected_clip_ids" in kwargs:
                called_updates.append(kwargs)
                raise ValueError("simulated stale target error")
            return original_update(**kwargs)

        monkeypatch.setattr(
            window._command_router,
            "update_interaction",
            failing_update_interaction,
        )

        # Trigger real Delete workflow via semantic driver
        timeline.press_delete_key()

        # Assert simulated method was actually invoked to prune the selection!
        assert len(called_updates) == 1
        assert called_updates[0]["selected_clip_ids"] == ()
        assert called_updates[0]["primary_clip_id"] is None

        # Assert Router state remains unchanged after update_interaction failure
        target_after_prune = window._target_for_tab(tab)
        after_proj = window._command_router._projection.tab_projection(
            target_after_prune
        )
        assert after_proj is not None
        assert after_proj.interaction.selection is not None
        assert after_proj.interaction.selection.selected_clip_ids == (
            "clip-v1",
        )
        assert after_proj.interaction.selection.primary_clip_id == "clip-v1"

        # Assert Qt selection state remains unchanged after failure:
        assert runtime.timeline.selected_clip_id == "clip-v1"
    finally:
        _dispose(window, qt_application)
