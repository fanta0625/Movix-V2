"""Semantic Qt tests for the formal Timeline Blade / Split product closure.

Covers ``TE-REQ-058`` / ``TE-SC-009`` with the real Widgets shell, the unique
Widgets -> Qt Quick Timeline adapter and the unique ``WorkspaceCommandRouter``:
the Edit > Split product action resolves the selected single Clip or linked
composite card, splits at the frame-aligned Program playhead through one
transaction, and rejects edges, gaps, EOS and locked companions with zero side
effects on the Project, history, selection, playhead or viewport.

The Program playhead is driven through the real Preview transport slider, so
the projects reference the existing decodable ``av_sync_preview.mp4`` fixture.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    ProjectDocumentContext,
    Time,
    TimeRange,
    target_project_from_v04_bytes,
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA = "av_sync_preview.mp4"


def _flavor() -> str:
    return "windows" if os.name == "nt" else "posix"


def _seconds(value: int) -> dict[str, int]:
    return {"value": value, "timescale": 1}


def _media_item(
    clip_id: str,
    stream_id: str,
    *,
    source_start: int,
    duration: int,
    timeline_start: int,
) -> dict[str, object]:
    return {
        "type": "media",
        "id": clip_id,
        "name": "",
        "asset_id": "sync-asset",
        "stream_id": stream_id,
        "source_range": {
            "start": _seconds(source_start),
            "duration": _seconds(duration),
        },
        "timeline_range": {
            "start": _seconds(timeline_start),
            "duration": _seconds(duration),
        },
        "conform": "none",
        "muted": False,
        "metadata": {},
    }


def _write_fixture_project(
    path: Path,
    *,
    video_items: list[dict[str, object]],
    audio_items: list[dict[str, object]],
    links: list[dict[str, str]],
) -> Path:
    shutil.copy2((_FIXTURES / _MEDIA).resolve(), path.parent / _MEDIA)
    data = json.loads(
        (_FIXTURES / "av_sync_preview_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    data["timeline"]["tracks"][0]["items"] = video_items
    data["timeline"]["tracks"][1]["items"] = audio_items
    data["timeline"]["av_clip_links"] = links
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _video_project_file(path: Path, *, with_neighbor: bool = False) -> Path:
    video_items = [
        _media_item(
            "clip-v1",
            "video-stream-0",
            source_start=1,
            duration=4,
            timeline_start=1,
        )
    ]
    if with_neighbor:
        video_items.append(
            _media_item(
                "clip-v2",
                "video-stream-0",
                source_start=10,
                duration=2,
                timeline_start=7,
            )
        )
    return _write_fixture_project(
        path,
        video_items=video_items,
        audio_items=[],
        links=[],
    )


def _linked_project_file(
    path: Path,
    *,
    with_independent_audio: bool = False,
) -> Path:
    audio_items = [
        _media_item(
            "clip-a1",
            "audio-stream-1",
            source_start=1,
            duration=3,
            timeline_start=1,
        )
    ]
    if with_independent_audio:
        audio_items.append(
            _media_item(
                "clip-a2",
                "audio-stream-1",
                source_start=10,
                duration=2,
                timeline_start=7,
            )
        )
    return _write_fixture_project(
        path,
        video_items=[
            _media_item(
                "clip-v1",
                "video-stream-0",
                source_start=1,
                duration=3,
                timeline_start=1,
            )
        ],
        audio_items=audio_items,
        links=[
            {"id": "link-1", "video_clip_id": "clip-v1", "audio_clip_id": "clip-a1"}
        ],
    )


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _item(session: object, clip_id: str):
    return session.observe().project.timeline.get_item(clip_id)


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    runtime = window._current_runtime()
    workspace.wait_for(
        lambda: runtime.preview_runtime._edit_rate is not None,
        description="Preview transport to configure the edit rate",
    )
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _split_action(window: object):
    action = window._actions["split"]
    # The Split product entry is the real Edit menu action.
    edit_menu = window._window_chrome.edit_menu
    assert action in edit_menu.actions()
    return action


def _seek_and_wait(workspace, timeline, target: Time) -> Time:
    workspace.preview().seek_to_time(target)
    workspace.wait_for(
        lambda: timeline.playhead() >= target,
        description="Program playhead to reach the requested time",
        observe=timeline.playhead,
    )
    return timeline.playhead()


def test_semantic_single_clip_split_is_one_transaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "single.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        at = _seek_and_wait(workspace, timeline, Time.seconds(3))
        assert Time.seconds(1) < at < Time.seconds(5)
        scale = timeline.viewport_scale()
        assert _split_action(window).isEnabled()

        timeline.open_product_edit_menu()
        # The focus-local Edit entry stays enabled while the menu is open.
        assert _split_action(window).isEnabled()
        timeline.click_split_menu_action()

        after = session.observe()
        timeline_after = after.project.timeline
        left = timeline_after.get_item("clip-v1")
        right = next(
            item
            for item in timeline_after.get_track("v1").items
            if item.id != "clip-v1"
        )
        assert left.timeline_range == TimeRange(Time.seconds(1), at - Time.seconds(1))
        assert right.timeline_range == TimeRange(at, Time.seconds(5) - at)
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        # TE-REQ-051: the left keeps the original identity as primary and the
        # new right-side result is jointly highlighted.
        assert timeline.root._selected_clip_ids == ("clip-v1", right.id)
        tokens = timeline.selected_card_tokens()
        left_key = timeline.card_key_for_clip("clip-v1")
        right_key = timeline.card_key_for_clip(right.id)
        assert set(tokens) == {left_key, right_key}
        assert tokens[left_key] == frozenset({"selected", "primary"})
        assert tokens[right_key] == frozenset({"selected"})
        assert timeline.playhead() == at
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_split_keyboard_shortcut_uses_the_same_owner(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "shortcut.movix"),
        )
        assert _split_action(window).shortcut() == QKeySequence("Ctrl+B")

        # With no selection the focus-local command stays disabled and Ctrl+B
        # cannot guess an object.
        _seek_and_wait(workspace, timeline, Time.seconds(3))
        window.activateWindow()
        window.setFocus()
        qt_application.processEvents()
        assert _split_action(window).isEnabled() is False
        QTest.keyClick(window, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == 0

        # With a live selection the same shortcut commits exactly once through
        # the same WorkspaceCommandRouter.
        timeline.select_clip("clip-v1")
        _seek_and_wait(workspace, timeline, Time.seconds(3))
        assert _split_action(window).isEnabled()
        QTest.keyClick(window, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().editing.history.cursor == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_linked_card_split_keeps_both_sides_linked(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "linked.movix"),
        )
        assert len(timeline.rendered_card_keys()) == 1
        timeline.select_clip("clip-v1")
        at = _seek_and_wait(workspace, timeline, Time.seconds(2))
        assert Time.seconds(1) < at < Time.seconds(4)
        assert _split_action(window).isEnabled()

        timeline.split_from_product_menu()

        timeline_after = session.observe().project.timeline
        assert len(timeline_after.av_clip_links) == 2
        left_link = timeline_after.find_av_clip_link_for_clip("clip-v1")
        assert left_link is not None and left_link.id == "link-1"
        right_link = next(
            link for link in timeline_after.av_clip_links if link.id != "link-1"
        )
        video = timeline_after.get_item(right_link.video_clip_id)
        audio = timeline_after.get_item(right_link.audio_clip_id)
        assert video.timeline_range == audio.timeline_range == TimeRange(
            at,
            Time.seconds(4) - at,
        )
        assert session.observe().editing.history.entry_count == 1
        # A linked pair still projects exactly one composite card per side, and
        # both cards are selected with the original left pair as primary.
        assert len(timeline.rendered_card_keys()) == 2
        assert timeline.root._selected_clip_ids == (
            "clip-v1",
            right_link.video_clip_id,
        )
        tokens = timeline.selected_card_tokens()
        left_key = timeline.card_key_for_clip("clip-v1")
        right_key = timeline.card_key_for_clip(right_link.video_clip_id)
        assert set(tokens) == {left_key, right_key}
        assert tokens[left_key] == frozenset({"selected", "primary"})
        assert tokens[right_key] == frozenset({"selected"})
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize(
    "target",
    (
        Time.seconds(1),  # Clip left edge
        Time.seconds(5),  # Clip right edge
        Time.seconds(6),  # gap before the neighbor Clip
    ),
)
def test_semantic_split_rejects_edges_gap_and_eos(
    qt_application: object,
    tmp_path: Path,
    target: Time,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(
                tmp_path / f"reject-{target.to_fraction()}.movix".replace("/", "_"),
                with_neighbor=True,
            ),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        _seek_and_wait(workspace, timeline, target)
        action = _split_action(window)
        assert action.isEnabled() is False

        # A real user cannot commit from the disabled Edit menu entry, and
        # exits the still-open menu with Escape.
        timeline.open_product_edit_menu()
        assert action.isEnabled() is False
        timeline.click_split_menu_action()
        timeline.dismiss_product_menu()

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert after.project.timeline.get_track("v1").items == (
            before.project.timeline.get_track("v1").items
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_split_rejects_locked_companion_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(
                tmp_path / "locked.movix",
                with_independent_audio=True,
            ),
        )
        timeline.toggle_track_lock(timeline.track_index("a1"))
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_track("a1").locked is True,
            description="A1 to become locked",
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        _seek_and_wait(workspace, timeline, Time.seconds(2))

        timeline.split_from_product_menu()

        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.project.timeline.get_item("clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(3))
        )
        assert len(after.project.timeline.av_clip_links) == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_split_has_no_transient_capture_on_escape(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "capture.movix"),
        )
        timeline.select_clip("clip-v1")
        _seek_and_wait(workspace, timeline, Time.seconds(3))
        before = session.observe()

        # Split has no transient capture: Escape before the discrete command
        # leaves selection, history and Project untouched.
        QTest.keyClick(timeline.root, Qt.Key.Key_Escape)
        qt_application.processEvents()
        after_escape = session.observe()
        assert after_escape.editing.history.entry_count == 0
        assert after_escape.project.timeline.get_track("v1").items == (
            before.project.timeline.get_track("v1").items
        )
        assert timeline.root._selected_clip_ids == ("clip-v1",)

        # The same tab can still commit exactly once after Escape.
        timeline.split_from_product_menu()
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_split_is_isolated_across_tabs(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from tests.ui.support import WorkspaceDriver
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        assert window.open_project(
            _video_project_file(tmp_path / "a.movix")
        ) is not None
        assert window.open_project(
            _video_project_file(tmp_path / "b.movix")
        ) is not None
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        tabs = window.workspace.observe().tabs
        runtime_a = window._tabs_by_id[tabs[0].tab_id]
        runtime_b = window._tabs_by_id[tabs[1].tab_id]
        window.tab_widget.setCurrentWidget(runtime_a.page)
        qt_application.processEvents()
        workspace.wait_for(
            lambda: runtime_a.preview_runtime._edit_rate is not None,
            description="A Preview transport to configure the edit rate",
        )
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.visible_track_count() >= 1,
            description="A tracks to render",
        )
        timeline_a.select_clip("clip-v1")
        _seek_and_wait(workspace, timeline_a, Time.seconds(3))
        timeline_a.split_from_product_menu()
        session_a = window.workspace.get_project_session(
            tab_id=tabs[0].tab_id,
            session_id=tabs[0].session_id,
        )
        assert session_a.observe().editing.history.entry_count == 1

        window.tab_widget.setCurrentWidget(runtime_b.page)
        qt_application.processEvents()
        session_b = window.workspace.get_project_session(
            tab_id=tabs[1].tab_id,
            session_id=tabs[1].session_id,
        )
        assert session_b.observe().editing.history.entry_count == 0
        assert len(session_b.observe().project.timeline.get_track("v1").items) == 1
        assert runtime_b.render_owner.projection is not None

        # Closing the split tab after undoing to the saved baseline leaves the
        # other tab untouched and does not leak any late result.
        window.tab_widget.setCurrentWidget(runtime_a.page)
        qt_application.processEvents()
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.visible_track_count() >= 1,
            description="A tracks to render again",
        )
        timeline_a.click_undo()
        workspace.wait_for(
            lambda: session_a.observe().editing.history.cursor == 0,
            description="A split to be undone",
        )
        assert session_a.observe().state.is_dirty is False
        window.tab_widget.setCurrentWidget(runtime_b.page)
        qt_application.processEvents()
        workspace.close_tab(0)
        qt_application.processEvents()
        assert session_b.observe().editing.history.entry_count == 0
        assert len(session_b.observe().project.timeline.get_track("v1").items) == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_split_undo_redo_and_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _linked_project_file(tmp_path / "save.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.select_clip("clip-v1")
        at = _seek_and_wait(workspace, timeline, Time.seconds(2))
        timeline.split_from_product_menu()
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="split commit before save",
        )
        right_link_id = next(
            link.id
            for link in session.observe().project.timeline.av_clip_links
            if link.id != "link-1"
        )

        timeline.click_undo()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.av_clip_links) == 1,
            description="undo collapses the split",
        )
        assert session.observe().state.is_dirty is False
        timeline.click_redo()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.av_clip_links) == 2,
            description="redo restores the split",
        )

        window._actions["save"].trigger()
        qt_application.processEvents()
        assert session.observe().state.is_dirty is False

        context = ProjectDocumentContext(
            _flavor(),
            str(path.resolve()).replace("\\", "/"),
        )
        reopened = target_project_from_v04_bytes(
            path.read_bytes(),
            source_context=context,
        )
        assert reopened.timeline.get_av_clip_link(right_link_id) is not None
        left_link = reopened.timeline.find_av_clip_link_for_clip("clip-v1")
        assert left_link is not None and left_link.id == "link-1"
        assert reopened.timeline.get_item("clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), at - Time.seconds(1))
        )
    finally:
        _dispose(window, qt_application)
