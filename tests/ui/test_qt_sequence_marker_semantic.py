"""Semantic Qt UI tests for the Sequence point marker closed loop."""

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
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MarkerColor,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core import Project
from movix.core._project_codec import project_to_bytes

from tests.ui.support.composite import video_clip


def _make_project_file(path: Path) -> Path:
    project = Project.create(
        name="Marker UI Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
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
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            duration=Time.seconds(5),
            name="Video Clip",
        ),
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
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


def _markers(session: object):
    return session.observe().project.sequence.markers


def test_semantic_marker_add_select_move_recolor_delete(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_project_file(tmp_path / "markers.movix")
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
            lambda: timeline.rendered_card_keys() == ("clip-00000000",),
            description="initial clip rendered",
            observe=timeline.rendered_card_keys,
        )
        timeline.use_horizontal_scale_1x()

        # 1. Add a marker through the real ruler context menu.
        timeline.open_ruler_marker_menu(content_pixels=100.0)
        timeline.click_marker_action("add_here")
        workspace.wait_for(
            lambda: len(_markers(session)) == 1,
            description="one marker added",
            observe=lambda: len(_markers(session)),
        )
        marker = _markers(session)[0]
        assert marker.time == Time.seconds(1)
        assert marker.color is MarkerColor.DEFAULT
        workspace.wait_for(
            lambda: timeline.rendered_marker_ids() == (marker.id,),
            description="marker rendered",
            observe=timeline.rendered_marker_ids,
        )

        # 2. Selection is session-only and produces no dirty/history change.
        revision_before = session.observe().state.project_revision
        history_before = session.observe().editing.history.entry_count
        timeline.click_marker(marker.id)
        assert timeline.selected_marker_id() == marker.id
        assert session.observe().state.project_revision == revision_before
        assert session.observe().editing.history.entry_count == history_before

        # 3. Drag moves the marker to an absolute frame-aligned time.
        timeline.press_marker(marker.id)
        assert timeline.marker_drag_active() is True
        timeline.move_marker_pointer(dx=400.0)
        timeline.release_marker_pointer()
        workspace.wait_for(
            lambda: _markers(session)[0].time == Time.seconds(5),
            description="marker moved to 5s",
            observe=lambda: _markers(session)[0].time,
        )

        # 4. Recolor through the marker context menu.
        timeline.open_marker_menu(marker.id)
        timeline.click_marker_action("color_green")
        workspace.wait_for(
            lambda: _markers(session)[0].color is MarkerColor.GREEN,
            description="marker recolored to green",
            observe=lambda: _markers(session)[0].color,
        )
        assert session.observe().editing.history.entry_count == 3

        # 5. Undo/redo restores the exact persisted marker sequence. The
        # dialog-driven rename action is a real path but modal QInputDialog is
        # not exercised in offscreen automation; it is covered by the app-layer
        # command test and the manual Windows smoke checklist.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _markers(session)[0].color is not MarkerColor.GREEN,
            description="recolor undone",
            observe=lambda: _markers(session)[0].color,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _markers(session)[0].color is MarkerColor.GREEN,
            description="recolor redone",
            observe=lambda: _markers(session)[0].color,
        )

        # 6. Delete through the context menu.
        timeline.open_marker_menu(marker.id)
        timeline.click_marker_action("delete")
        workspace.wait_for(
            lambda: _markers(session) == (),
            description="marker deleted",
            observe=lambda: _markers(session),
        )
        assert window.statusBar() is not None
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_drag_cancels_with_escape(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_project_file(tmp_path / "markers_cancel.movix")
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
            lambda: timeline.rendered_card_keys() == ("clip-00000000",),
            description="initial clip rendered",
            observe=timeline.rendered_card_keys,
        )
        timeline.use_horizontal_scale_1x()
        timeline.open_ruler_marker_menu(content_pixels=100.0)
        timeline.click_marker_action("add_here")
        workspace.wait_for(
            lambda: len(_markers(session)) == 1,
            description="one marker added",
            observe=lambda: len(_markers(session)),
        )
        marker = _markers(session)[0]
        revision = session.observe().state.project_revision

        timeline.press_marker(marker.id)
        timeline.move_marker_pointer(dx=300.0)
        timeline.cancel_drag_with_escape()
        assert _markers(session)[0].time == Time.seconds(1)
        assert session.observe().state.project_revision == revision
        assert session.observe().editing.history.entry_count == 1
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
