"""Unicut-aligned intents through the existing Workspace owners."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QSlider

from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.test_qt_timeline_split_semantic import (
    _dispose,
    _open,
    _seek_and_wait,
    _video_project_file,
)


def test_box_selection_release_cancel_and_additive(
    qt_application: object, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application,
            _video_project_file(tmp_path / "box.movix"),
        )
        timeline.select_clip("clip-v1")
        timeline.zoom_in_until_scale_at_least(1.0)
        _seek_and_wait(workspace, timeline, Time.seconds(3))
        timeline.click_split_tool()
        right_id = timeline.selected_clip_ids()[0]
        before = session.observe()
        playhead = timeline.playhead()
        timeline.box_select_clips(Time(1, 2), Time.seconds(4), cancel=True)
        assert timeline.selected_clip_ids() == (right_id,)
        assert not timeline.root.has_active_drag
        timeline.box_select_clips(Time(1, 2), Time.seconds(2), additive=True)
        assert set(timeline.selected_clip_ids()) == {"clip-v1", right_id}
        timeline.box_select_clips(Time(1, 2), Time.seconds(2))
        assert timeline.selected_clip_ids() == ("clip-v1",)
        timeline.box_select_clips(Time(1, 2), Time.seconds(4))
        assert set(timeline.selected_clip_ids()) == {"clip-v1", right_id}
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
        assert timeline.playhead() == playhead
        timeline.box_select_clips(Time.seconds(6), Time.seconds(2))
        assert set(timeline.selected_clip_ids()) == {"clip-v1", right_id}
        timeline.box_select_clips(Time.seconds(6), Time.seconds(7))
        assert timeline.selected_clip_ids() == ()
        timeline.toggle_track_lock(0)
        locked = session.observe()
        timeline.box_select_clips(Time(1, 2), Time.seconds(4))
        assert set(timeline.selected_clip_ids()) == {"clip-v1", right_id}
        timeline.click_delete_tool()
        assert session.observe().editing == locked.editing
        assert session.observe().state == locked.state
    finally:
        _dispose(window, qt_application)


def test_zoom_slider_shortcuts_and_backspace(
    qt_application: object, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application,
            _video_project_file(tmp_path / "zoom.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        slider = window.findChild(QSlider, "timeline-zoom-slider")
        assert slider is not None
        old_scale = timeline.viewport_scale()
        QTest.mouseClick(slider, Qt.MouseButton.LeftButton)
        workspace.process_events()
        assert timeline.viewport_scale() != old_scale
        assert slider.value() == round(timeline.viewport_scale() * 100)
        scale = timeline.viewport_scale()
        QTest.keyClick(
            timeline.quick_view, Qt.Key.Key_Minus,
            Qt.KeyboardModifier.ControlModifier,
        )
        workspace.process_events()
        assert timeline.viewport_scale() < scale
        assert slider.value() == round(timeline.viewport_scale() * 100)
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
        QTest.keyClick(timeline.quick_view, Qt.Key.Key_Backspace)
        workspace.process_events()
        assert session.observe().project.timeline.tracks == ()
        timeline.click_undo()
        QTest.keyClick(
            timeline.quick_view, Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.ShiftModifier,
        )
        workspace.process_events()
        assert session.observe().project.timeline.tracks == ()
    finally:
        _dispose(window, qt_application)


def test_clipboard_tools_share_target_and_history(
    qt_application: object, tmp_path: Path,
) -> None:
    from tests.ui.test_qt_clip_clipboard_semantic import (
        _open as open_clipboard,
        _project_file,
    )

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = open_clipboard(
            window, qt_application, _project_file(tmp_path / "copy.movix"),
            "v2",
        )
        timeline.select_clip("clip-1")
        baseline = session.observe()
        timeline.click_timeline_tool("timeline-copy-button")
        assert session.observe().editing == baseline.editing
        timeline.click_timeline_tool("timeline-paste-button")
        assert session.observe().editing.history.entry_count == 1
        pasted = session.observe().project.timeline.get_track("v2").items
        assert len(pasted) == 1
        timeline.click_timeline_tool("timeline-duplicate-button")
        assert session.observe().editing.history.entry_count == 2
        assert len(session.observe().project.timeline.get_track("v2").items) == 2
        timeline.click_undo()
        timeline.click_undo()
        assert session.observe().editing.history.cursor == 0
    finally:
        _dispose(window, qt_application)


def test_graphics_add_uses_accepted_program_playhead(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.core import GraphicsTrack, TrackKind
    from movix.core._project_codec import project_from_bytes, project_to_bytes
    from tests.core.support import project_document_context

    window = WorkspaceWindow()
    try:
        path = _video_project_file(tmp_path / "title.movix")
        project = project_from_bytes(
            path.read_bytes(), source_context=project_document_context(path),
        )
        project.edit_timeline(project.timeline.id).add_track(
            track_id="graphics", name="Titles", kind=TrackKind.GRAPHICS,
            graphics=GraphicsTrack(()),
        )
        path.write_bytes(project_to_bytes(
            project, target_context=project_document_context(path),
        ))
        workspace, timeline, session = _open(window, qt_application, path)
        at = _seek_and_wait(workspace, timeline, Time.seconds(3))
        workspace.open_library_tool("text", "title")
        workspace.add_library_card()
        created = tuple(
            item for item in session.observe().project.timeline.graphics_tracks[0]
            .graphics_objects
        )
        assert len(created) == 1
        assert created[0].timeline_range.start == at
        assert session.observe().editing.history.entry_count == 1
        timeline.click_undo()
        assert len(session.observe().project.timeline.graphics_tracks[0]
                   .graphics_objects) == 0
    finally:
        _dispose(window, qt_application)
