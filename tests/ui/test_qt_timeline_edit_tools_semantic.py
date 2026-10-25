"""Direct Timeline Split / Delete entries in the real Workspace tool area.

The two explicit edit entries are real tool-area buttons that reuse the same
``QAction``, the same ``WorkspaceCommandRouter`` and the same editing
transactions as the Product menu and the keyboard shortcuts. Activating one
establishes the Timeline command context itself, so a user who just positioned
the Program playhead in the Preview does not have to click the Timeline ruler
(which would move the playhead) first.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.core import Time  # noqa: E402

from tests.ui.test_qt_timeline_split_semantic import (  # noqa: E402
    _dispose,
    _open,
    _seek_and_wait,
    _video_project_file,
)


def _session_edit_count(session: object) -> int:
    return session.observe().editing.history.entry_count


def test_timeline_tools_split_and_delete_use_the_single_owner(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application, _video_project_file(tmp_path / "tools.movix")
        )
        runtime = window._current_runtime()
        assert runtime is not None
        split_button = timeline.timeline_tool("timeline-split-button")
        delete_button = timeline.timeline_tool("timeline-delete-button")
        # Both direct entries exist next to the existing tools and are disabled
        # while the Timeline has no selection, with the same reason the menu
        # entry reports.
        assert split_button.isEnabled() is False
        assert delete_button.isEnabled() is False
        assert "Select at least one Timeline clip first." in (
            split_button.toolTip()
        )
        assert split_button.accessibleName() == window._actions["split"].text(
        ).replace("&", "")

        timeline.select_clip("clip-v1")
        at = _seek_and_wait(workspace, timeline, Time.seconds(3))
        workspace.wait_for(
            lambda: split_button.isEnabled(),
            description="the Split tool to become enabled for the selection",
        )
        assert delete_button.isEnabled() is True
        before = session.observe()
        scale = timeline.viewport_scale()

        # Preview seek -> tool-area Split: exactly one transaction at the exact
        # accepted playhead, without moving it.
        timeline.click_split_tool()
        after = session.observe()
        assert _session_edit_count(session) == 1
        assert after.state.project_revision == (
            before.state.project_revision + 1
        )
        assert after.state.is_dirty is True
        left = after.project.timeline.get_clip("clip-v1")
        right = next(
            item
            for item in after.project.timeline.get_track("v1").items
            if item.id != "clip-v1"
        )
        assert left.timeline_range.start == Time.seconds(1)
        assert left.timeline_range.end == at
        assert right.timeline_range.start == at
        assert timeline.playhead() == at
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_blade is False
        assert timeline.blade_enabled() is False
        assert timeline.selected_clip_ids() == (right.id,)

        # Decimal delete through the same tool, then Undo / Redo.
        timeline.click_delete_tool()
        assert _session_edit_count(session) == 2
        assert tuple(
            item.id for item in session.observe().project.timeline.get_track("v1").items
        ) == ("clip-v1",)
        timeline.click_undo()
        assert {
            item.id
            for item in session.observe().project.timeline.get_track("v1").items
        } == {"clip-v1", right.id}
        timeline.click_redo()
        assert tuple(
            item.id for item in session.observe().project.timeline.get_track("v1").items
        ) == ("clip-v1",)
        timeline.click_undo()
        timeline.click_undo()
        assert {
            item.id
            for item in session.observe().project.timeline.get_track("v1").items
        } == {"clip-v1"}
        assert session.observe().editing.history.cursor == 0
    finally:
        _dispose(window, qt_application)


def test_timeline_tools_preserve_blade_mode_and_reject_at_edges(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "edges.movix"),
        )
        timeline.select_clip("clip-v1")
        # Blade is a modal tool; the one-shot Split entry is a different
        # action and never toggles it.
        timeline.toggle_blade()
        assert timeline.blade_enabled() is True
        _seek_and_wait(workspace, timeline, Time.seconds(3))
        timeline.click_split_tool()
        assert _session_edit_count(session) == 1
        assert timeline.blade_enabled() is True
        timeline.toggle_blade()
        assert timeline.blade_enabled() is False

        # A playhead exactly on a Clip boundary cannot split: the entry is
        # disabled and a forced activation keeps every fact unchanged.
        timeline.select_clip("clip-v1")
        at_start = _seek_and_wait(workspace, timeline, Time.seconds(1))
        assert at_start == Time.seconds(1)
        before = session.observe()
        split_button = timeline.timeline_tool("timeline-split-button")
        assert split_button.isEnabled() is False
        split_button.click()
        qt_application.processEvents()
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
        assert timeline.playhead() == at_start
    finally:
        _dispose(window, qt_application)


def test_timeline_tools_reject_locked_track_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "locked.movix"),
        )
        timeline.select_clip("clip-v1")
        at = _seek_and_wait(workspace, timeline, Time.seconds(3))
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_track("v1").locked,
            description="the Track to become locked",
        )
        locked = session.observe()
        split_button = timeline.timeline_tool("timeline-split-button")
        delete_button = timeline.timeline_tool("timeline-delete-button")
        # A locked Track is a domain rejection, not an entry-state guess: the
        # entry stays reachable and the owner refuses with zero side effects.
        assert split_button.isEnabled() is True
        split_button.click()
        delete_button.click()
        qt_application.processEvents()
        after = session.observe()
        assert after.editing == locked.editing
        assert after.state == locked.state
        assert after.project.timeline.get_track("v1").items[0].id == "clip-v1"
        assert timeline.playhead() == at
    finally:
        _dispose(window, qt_application)


def test_timeline_tool_activation_finishes_a_property_draft_first(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A text field's own commit boundary runs before the edit command.

    Clicking the Split entry while an Inspector field is being edited must not
    replay the pre-edit target: the field commits through its own owner, and the
    Split command is dispatched against the fresh project revision.
    """

    from PySide6.QtWidgets import QLineEdit

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import (
        _project as _compositing_project,
        _select as _compositing_select,
    )

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "draft.movix"),
        )
        preview.set_program_playhead(Time(3, 2))
        at = preview.program_playhead()
        assert Time.seconds(1) < at < Time.seconds(2)
        # A real uncommitted numeric draft: the value is typed into the real
        # field but neither Enter nor the focus-out boundary has run yet.
        preview.set_compositing_field(
            "movix-preview-opacity", "1/2", commit=False
        )
        editor = preview.root.compositing_panel().findChild(
            QLineEdit, "movix-preview-opacity"
        )
        assert editor is not None and editor.hasFocus()
        before = session.observe()
        assert before.editing.history.entry_count == 0
        assert editor.text() == "1/2"

        timeline.click_split_tool()
        session_after = session.observe()
        # One entry for the field's own boundary and one for the Split; both
        # landed on the fresh revision instead of a stale target.
        assert _session_edit_count(session) == 2
        assert session_after.state.project_revision >= (
            before.state.project_revision + 2
        )
        clip = session_after.project.timeline.get_clip("clip-v1")
        assert clip.compositing.opacity == Fraction(1, 2)
        track_ids = [
            item.id
            for item in session_after.project.timeline.get_track("track-v1").items
        ]
        assert len(track_ids) == 2
        assert preview.program_playhead() == at
        assert timeline.selected_clip_ids() == (track_ids[1],)
    finally:
        _dispose(window, qt_application)


def test_text_fields_keep_native_delete_space_and_undo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Timeline single-key commands never steal a text editor's keys."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import (
        _project as _compositing_project,
        _select as _compositing_select,
    )

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _compositing_select(
            window,
            qt_application,
            _compositing_project(tmp_path / "typing.movix"),
        )
        preview.set_program_playhead(Time(3, 2))
        at = preview.program_playhead()
        preview.set_compositing_field(
            "movix-preview-opacity", "1/2", commit=False
        )
        editor = preview.root.compositing_panel().findChild(
            QLineEdit, "movix-preview-opacity"
        )
        assert editor is not None and editor.hasFocus()
        baseline = session.observe()
        assert editor.text() == "1/2"
        # Delete, Space and Ctrl+Z are handled by the editor that owns the
        # text: the Clip is never deleted, no transport runs and the project
        # history never receives the local undo.
        QTest.keyClick(editor, Qt.Key.Key_Home)
        QTest.keyClick(editor, Qt.Key.Key_Delete)
        QTest.keyClick(editor, Qt.Key.Key_Space)
        qt_application.processEvents()
        assert editor.text() == " /2"
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        assert session.observe().project.timeline.get_track(
            "track-v1"
        ).items[0].id == "clip-v1"
        assert preview.program_playhead() == at
        QTest.keyClick(
            editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier
        )
        qt_application.processEvents()
        # The persistent project is untouched; the field performed its own
        # native undo of the typed text.
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        assert preview.root.clip_compositing_projection().opacity == 1
        assert editor.text() != " /2"
        QTest.keyClick(editor, Qt.Key.Key_End)
        QTest.keyClick(editor, Qt.Key.Key_Backspace)
        qt_application.processEvents()
        assert session.observe().editing == baseline.editing

        # The split shortcut is a focus-local command and stays inert here too.
        QTest.keyClick(
            window, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier
        )
        qt_application.processEvents()
        assert session.observe().editing == baseline.editing
    finally:
        _dispose(window, qt_application)
