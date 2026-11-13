"""Real Workspace horizontal-mirror control semantics.

Owner: ``movix.ui.qt``. These tests drive the real Inspector mirror checkbox
through the Workspace semantic Driver; the control only emits intent, and every
observable result comes from the real command -> editing transaction -> history
path (Effects Contract §3.1/§5/§9).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from tests.ui.test_clip_blend_mode_semantic import (  # noqa: E402
    _project,
    _select,
)


def _mirror(session: object, clip_id: str = "clip-v2") -> bool:
    clip = session.observe().project.timeline.get_clip(clip_id)
    assert clip.compositing is not None
    return clip.compositing.transform.mirror_horizontal


def test_mirror_checkbox_commits_one_entry_per_toggle(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "mirror_ui.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        baseline = session.observe()
        assert preview.mirror_horizontal() is False
        assert preview.mirror_enabled()

        preview.set_mirror_horizontal(True)
        workspace.wait_for(
            lambda: _mirror(session) is True,
            description="the mirror toggles on",
            observe=lambda: _mirror(session),
        )
        after = session.observe()
        assert after.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert after.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert after.state.is_dirty
        # The other Clip and the rest of the Transform are untouched.
        assert _mirror(session, "clip-v1") is False
        transform = (
            session.observe()
            .project.timeline.get_clip("clip-v2")
            .compositing.transform
        )
        assert transform.position_x == 0
        assert transform.scale == 1
        assert transform.rotation_degrees_cw == 0

        # The saved document carries the flag the writer always emits.
        workspace.save_current_project()
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
        stored_transform = next(
            item["compositing"]["transform"]
            for item in stored["timeline"]["tracks"][1]["items"]
        )
        assert stored_transform["mirror_horizontal"] is True

        # A second toggle restores the original picture as its own entry.
        preview.set_mirror_horizontal(False)
        workspace.wait_for(
            lambda: _mirror(session) is False,
            description="the mirror toggles off",
            observe=lambda: _mirror(session),
        )
        assert session.observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 2
        )

        timeline.click_undo()
        workspace.wait_for(
            lambda: _mirror(session) is True,
            description="Undo restores the mirror",
            observe=lambda: _mirror(session),
        )
        # The checkbox follows the accepted Project: it is not a second state
        # owner.
        assert preview.mirror_horizontal() is True
        timeline.click_redo()
        workspace.wait_for(
            lambda: _mirror(session) is False,
            description="Redo removes the mirror",
            observe=lambda: _mirror(session),
        )
        assert preview.mirror_horizontal() is False
        assert preview.mirror_feedback_text() == ""
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_locked_track_disables_mirror_and_keeps_the_project(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "mirror_locked.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        baseline = session.observe()
        timeline.toggle_track_lock(timeline.track_index("track-v2"))
        workspace.wait_for(
            lambda: (
                session.observe().project.timeline.get_track("track-v2").locked
                is True
                and not preview.mirror_enabled()
            ),
            description="a locked Track to disable the mirror control",
            observe=preview.mirror_enabled,
        )
        assert preview.mirror_feedback_text() != ""
        assert preview.mirror_horizontal() is False
        locked = session.observe()
        # Only the lock itself is one history entry; no mirror submission
        # follows it and the Project keeps its accepted value.
        assert locked.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert _mirror(session) is False
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_reopened_project_projects_the_persisted_mirror(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_qt_workspace_window import _dispose_window

    path = _project(tmp_path / "mirror_reopen.movix")
    first = WorkspaceWindow()
    try:
        workspace, _timeline, session, preview = _select(
            first, qt_application, path
        )
        preview.set_mirror_horizontal(True)
        workspace.wait_for(
            lambda: _mirror(session) is True,
            description="the mirror toggles on",
            observe=lambda: _mirror(session),
        )
        workspace.save_current_project()
        assert session.observe().state.is_dirty is False
    finally:
        _dispose_window(first, qt_application)

    second = WorkspaceWindow()
    try:
        workspace, _timeline, session, preview = _select(
            second, qt_application, path
        )
        assert _mirror(session) is True
        assert preview.mirror_horizontal() is True
        assert preview.mirror_enabled()
    finally:
        _dispose_window(second, qt_application)
