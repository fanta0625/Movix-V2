"""The one Clip context menu on the Timeline card.

The menu reuses the window's own command actions, so its entries are the same
objects the toolbar and the Product menu project. A right-click also selects
the card it landed on, which is the gesture users read as "act on this".
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.ui.support.semantic import TimelineDriver, WorkspaceDriver
from tests.ui.test_qt_timeline_detach_semantic import _open, _project, _write
from tests.ui.test_qt_workspace_window import _dispose_window


def _open_window(qt_application: object, tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_600, 1_000)
    project = _project(tmp_path)
    path = _write(tmp_path / "clip-menu.movix", project)
    _, timeline, session = _open(window, qt_application, path)
    return window, timeline, session


def test_right_click_offers_the_general_clip_entries(
    qt_application: object, tmp_path: Path,
) -> None:
    window, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = session.observe()
        timeline.select_clip("clip-1")
        timeline.request_clip_detach_menu("clip-1")
        names = timeline.clip_context_action_names()
        # The selection-based entries come first, then the per-Element Detach
        # list of this composite Clip, then the audio/delete tail.
        assert names[:4] == (
            "movix-action-split",
            "movix-action-copy",
            "movix-action-paste",
            "movix-action-duplicate",
        )
        assert "timelineDetachAll" in names
        assert names[-2:] == ("movix-action-mute_audio", "movix-action-delete")
        # Opening a menu never edits anything.
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
    finally:
        _dispose_window(window, qt_application)


def test_right_click_selects_the_card_it_landed_on(
    qt_application: object, tmp_path: Path,
) -> None:
    window, timeline, session = _open_window(qt_application, tmp_path)
    try:
        # Nothing is selected yet: the right-click itself has to establish the
        # target the menu then acts on.
        assert timeline.selected_clip_ids() == ()
        before = session.observe()
        timeline.request_clip_detach_menu("clip-1")
        assert timeline.selected_clip_ids() == ("clip-1",)
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
    finally:
        _dispose_window(window, qt_application)


def test_a_clip_without_audio_has_no_mute_entry(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_600, 1_000)
    try:
        project = _project(tmp_path, elements=("video",))
        path = _write(tmp_path / "video-only.movix", project)
        _, timeline, _session = _open(window, qt_application, path)
        timeline.select_clip("clip-1")
        timeline.request_clip_detach_menu("clip-1")
        names = timeline.clip_context_action_names()
        assert "movix-action-mute_audio" not in names
        assert names[-1] == "movix-action-delete"
    finally:
        _dispose_window(window, qt_application)


def test_double_click_opens_the_clip_properties(
    qt_application: object, tmp_path: Path,
) -> None:
    """Double-click on a clip body is "open this for editing", like a source."""

    window, timeline, session = _open_window(qt_application, tmp_path)
    try:
        before = session.observe()
        assert timeline.selected_clip_ids() == ()
        timeline.double_click_clip_frame("clip-1")
        assert timeline.selected_clip_ids() == ("clip-1",)
        inspector = window._current_runtime().program_settings_panel.inspector
        focused = qt_application.focusWidget()
        assert focused is not None
        assert inspector.isAncestorOf(focused) or inspector is focused
        # Navigation only: no history entry, revision or dirty change.
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
    finally:
        _dispose_window(window, qt_application)
