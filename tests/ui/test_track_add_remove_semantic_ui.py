"""Semantic UI driver tests for Timeline Track Add/Remove product closure."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import importlib.util

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TrackKind,
    VideoStream,
)
from movix.core._project_codec import project_to_bytes
from movix.core import Project

from tests.ui.support.composite import video_clip


def _make_test_project_file(path: Path, *, with_clip: bool = False) -> Path:
    project = Project.create(
        name="Track UI Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if with_clip:
        import os

        project.add_asset(
            asset_id="asset-s1",
            name="S1 media",
            semantic_media_target=LocalSemanticMediaTarget(
                MediaPathFlavor.WINDOWS if os.name == "nt"
                else MediaPathFlavor.POSIX,
                str((path.parent / "s1.mov").resolve()).replace("\\", "/"),
            ),
            streams=(
                VideoStream(
                    id="stream-s1",
                    duration=Time.seconds(20),
                    frame_rate=FrameRate(30, 1),
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
            ),
        )
        editor.add_track(name="S1", kind=TrackKind.MEDIA, track_id="track-s1")
        editor.insert_clip(
            "track-s1",
            video_clip(
                "clip-s1-001",
                "asset-s1",
                "stream-s1",
                duration=Time.seconds(5),
                name="Non Empty Clip",
            ),
        )
    import os
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_timeline_add_track_undo_redo_uses_real_menu_interaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_test_project_file(tmp_path / "add_track.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        # Initial tracks: V1 and A1 (count = 2)
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="initial 2 tracks rendered in timeline",
            observe=timeline.track_count,
        )
        assert not session.observe().state.is_dirty

        # 1. Add Video Track via Track 0's actions menu
        timeline.add_video_track(0)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after adding video track",
            observe=timeline.track_count,
        )
        assert session.observe().state.is_dirty
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().editing.history.cursor == 1
        current_names = [t.name for t in session.observe().project.timeline.tracks]
        assert current_names == ["V1", "A1", "M1"]

        # 2. Add Audio Track via Track 0's actions menu
        timeline.add_audio_track(0)
        workspace.wait_for(
            lambda: timeline.track_count() == 4,
            description="track count to become 4 after adding audio track",
            observe=timeline.track_count,
        )
        assert session.observe().editing.history.entry_count == 2
        assert session.observe().editing.history.cursor == 2
        current_names = [t.name for t in session.observe().project.timeline.tracks]
        assert current_names == ["V1", "A1", "M1", "M2"]

        # 3. Undo additions
        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after undo audio add",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1", "M1"]

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 2,
            description="track count to become 2 after undo video add",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1"]
        assert not session.observe().state.is_dirty

        # 4. Redo additions
        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after redo video add",
            observe=timeline.track_count,
        )
        assert session.observe().state.is_dirty

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 4,
            description="track count to become 4 after redo audio add",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1", "M1", "M2"]

        # 5. Delete empty track (Track 1 which is A1)
        timeline.delete_track(1)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="track count to become 3 after deleting A1",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "M1", "M2"]

        # Undo delete restores A1
        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 4,
            description="track count to become 4 after undo delete",
            observe=timeline.track_count,
        )
        assert [t.name for t in session.observe().project.timeline.tracks] == ["V1", "A1", "M1", "M2"]
    finally:
        _dispose(window, qt_application)


def test_semantic_timeline_delete_non_empty_track_rejected_with_feedback_and_locate_content(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_test_project_file(
        tmp_path / "non_empty_track.movix",
        with_clip=True,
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

        # Initial: V1, A1, S1 (with a non-empty Clip on S1)
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="initial 3 tracks rendered in timeline",
            observe=timeline.track_count,
        )
        initial_history_count = session.observe().editing.history.entry_count

        # Attempt to delete S1 (index 2) which is non-empty
        timeline.delete_track(2)
        qt_application.processEvents()

        # Track count must remain 3
        assert timeline.track_count() == 3
        # History must NOT change
        assert session.observe().editing.history.entry_count == initial_history_count
        # Status bar must give explicit feedback
        status_message = window.statusBar().currentMessage()
        assert "cannot be deleted" in status_message or "无法删除" in status_message

        # Content must be located: clip on S1 should be selected
        adapter = timeline.root
        assert adapter.selected_clip_id == "clip-s1-001"
    finally:
        _dispose(window, qt_application)
